"""Run grounded extraction, normalization, comparison and ranked human-review flags."""
import argparse
import time
from collections import Counter
from itertools import combinations
from pathlib import Path
from typing import Callable, Literal
from src.config import ROOT, Settings, get_settings, DISCLAIMER
from src.models import Case, Fact, GroundTruth, RunResult, JudgeResponse, Hypothesis, PairAssessment
from src.llm_client import LLMClient, LLMError
from src.extract import extract_statement
from src.normalize import normalize_fact
from src.candidates import candidate_pairs
from src.comparators import compare_pair
from src.judge import judge_pair
from src.scoring import make_flag, rank_and_dedupe

Mode = Literal["hybrid", "rules_only", "llm_only"]


def load_case(path: Path) -> Case:
    """Load and validate a fictional case file."""
    return Case.model_validate_json(path.read_text(encoding="utf-8"))


def run_pipeline(case: Case, settings: Settings | None = None, mode: Mode = "hybrid",
                 progress: Callable[[str], None] | None = None, output_dir: Path | None = ROOT / "outputs",
                 client: LLMClient | None = None) -> RunResult:
    """Execute all stages; fail explicitly if any required LLM response is unavailable."""
    started = time.perf_counter()
    settings = settings or get_settings()
    if client is None:
        client = LLMClient(settings, progress=progress)
    elif progress is not None:
        client.set_progress(progress)
    before = client.stats.copy()
    update = progress or (lambda stage: None)
    update("Extracting grounded facts")
    facts = [fact for statement in case.statements for fact in extract_statement(statement, client)]
    update("Normalizing times, quantities and aliases")
    facts = [normalize_fact(fact, case) for fact in facts]
    update("Pairing and comparing claims")
    pairs = ([(a, b) for a, b in combinations(facts, 2) if a.statement_id != b.statement_id]
             if mode == "llm_only" else candidate_pairs(facts, case))
    flags = []
    update("Reviewing proposals" if mode != "rules_only" else "Scoring deterministic proposals")
    for a, b in pairs:
        if mode == "llm_only":
            judgment = judge_pair(a, b, case, None, client)
            assert isinstance(judgment, PairAssessment)
            if judgment.verdict == "compatible":
                continue
            hypothesis = Hypothesis(type=judgment.type, rule="llm_only_pair_assessment",
                                    normalized_a=judgment.normalized_a, normalized_b=judgment.normalized_b, strength="soft")
            flags.append(make_flag(a, b, hypothesis, judgment))
            continue
        hypotheses = compare_pair(a, b, case, settings)
        for hypothesis in hypotheses:
            if mode == "rules_only":
                judgment = JudgeResponse(verdict="uncertain", explanation="Deterministic proposal; no LLM review performed. Possible inconsistency, needs human review.",
                                         possible_innocent_explanations=["Different viewpoints or estimates may explain the accounts."], severity_hint="low")
            else:
                judgment = judge_pair(a, b, case, hypothesis, client)
            if judgment.verdict != "compatible":
                flags.append(make_flag(a, b, hypothesis, judgment, len(hypotheses)))
    update("Ranking and saving results")
    result = RunResult(case=case, facts=facts, flags=rank_and_dedupe(flags), mode=mode, offline=settings.offline,
                       latency_seconds=time.perf_counter() - started,
                       llm_calls={k: client.stats[k] - before[k] for k in before},
                       warnings=["Offline golden responses are hand-authored synthetic fixtures, not measured model outputs."] if client.stats["golden"] > before["golden"] else [])
    if output_dir:
        output_dir.mkdir(parents=True, exist_ok=True)
        # Case IDs never become path components; arbitrary uploaded IDs cannot escape outputs.
        (output_dir / f"latest_{mode}.json").write_text(result.model_dump_json(indent=2), encoding="utf-8")
    return result


def _match_truth_fact(facts: list[Fact], statement_id: str, quote: str) -> Fact | None:
    from rapidfuzz.fuzz import token_set_ratio
    candidates = [f for f in facts if f.statement_id == statement_id]
    for f in candidates:
        if quote in f.quote or f.quote in quote:
            return f
    best = max(candidates, key=lambda f: token_set_ratio(f.quote, quote), default=None)
    return best if best and token_set_ratio(best.quote, quote) >= 70 else None


def debug_pipeline(case: Case, settings: Settings | None = None, case_path: Path | None = None) -> None:
    """Print per-stage counts, 10 sample facts, and ground-truth coverage using cached extraction only."""
    settings = settings or get_settings()
    client = LLMClient(settings)
    client._request = lambda *args, **kwargs: (_ for _ in ()).throw(
        LLMError("Debug mode uses cached replies only; no new API calls allowed.")
    )
    facts = [fact for statement in case.statements for fact in extract_statement(statement, client)]
    facts = [normalize_fact(fact, case) for fact in facts]
    pairs = candidate_pairs(facts, case)
    pair_keys = {tuple(sorted((a.id, b.id))) for a, b in pairs}
    pair_hypotheses = [(a, b, h) for a, b in pairs for h in compare_pair(a, b, case, settings)]
    by_rule = Counter(h.rule for _, _, h in pair_hypotheses)
    print(f"facts: {len(facts)}")
    print(f"facts with parsed time: {sum(1 for f in facts if f.time and f.time.start and f.time.end)}")
    print(f"facts with parsed quantity: {sum(1 for f in facts if f.quantity and f.quantity.value is not None)}")
    print(f"facts with canonical location: {sum(1 for f in facts if f.location and f.location.canonical)}")
    print(f"candidate pairs: {len(pairs)}")
    print(f"hypotheses per comparator: {dict(by_rule)}")
    print(f"judge calls: 0 (cached fresh={client.stats['fresh']}, cached={client.stats['cached']})")
    print(f"final flags: 0 (debug dry-run)")
    print("\nSample facts (up to 10):")
    for fact in facts[:10]:
        time_str = f"{fact.time.raw} -> {fact.time.start}..{fact.time.end}" if fact.time else "-"
        loc_str = f"{fact.location.raw} -> {fact.location.canonical}" if fact.location else "-"
        qty_str = f"{fact.quantity.raw} -> {fact.quantity.value} ({fact.quantity.unit})" if fact.quantity else "-"
        print(f"  {fact.id} | kind={fact.kind} | entity={fact.entity!r} | subj={fact.subject!r} | pred={fact.predicate!r} | time={time_str} | loc={loc_str} | qty={qty_str}")
    gt_path = (case_path.parent / "ground_truth.json") if case_path else (ROOT / "data/cases" / case.id / "ground_truth.json")
    if gt_path.is_file():
        truth = GroundTruth.model_validate_json(gt_path.read_text(encoding="utf-8"))
        matched_keys: set[tuple[str, str]] = set()
        planted_found = 0
        decoys_flagged = 0
        print("\nGround-truth coverage:")
        for item in truth.contradictions + truth.decoys:
            fa = _match_truth_fact(facts, item.statement_a, item.quote_a)
            fb = _match_truth_fact(facts, item.statement_b, item.quote_b)
            if not fa or not fb:
                print(f"  {item.id} ({item.type.value}): {fa.id if fa else 'MISSING'} vs {fb.id if fb else 'MISSING'} | paired=False | fired=[] | reason=missing extracted fact")
                continue
            key = tuple(sorted((fa.id, fb.id)))
            matched_keys.add(key)
            paired = key in pair_keys
            fired = [h.rule for h in compare_pair(fa, fb, case, settings)]
            if fired:
                if item in truth.contradictions:
                    planted_found += 1
                else:
                    decoys_flagged += 1
            reason = "ok" if fired else ("not paired" if not paired else "no comparator")
            print(f"  {item.id} ({item.type.value}): {fa.id} vs {fb.id} | paired={paired} | fired={fired} | reason={reason}")
        unmatched = [(a, b, h) for a, b, h in pair_hypotheses if tuple(sorted((a.id, b.id))) not in matched_keys]
        print(f"\nUnmatched hypotheses ({len(unmatched)}):")
        for a, b, h in unmatched:
            print(f"  {a.id} vs {b.id} [{h.rule}]: {a.quote!r} | {b.quote!r}")
        print(f"\nTotals: planted found {planted_found}/{len(truth.contradictions)}, "
              f"decoys flagged {decoys_flagged}/{len(truth.decoys)}, unmatched hypotheses {len(unmatched)}")


def main() -> None:
    """Run a case from the CLI and print ranked flags with both source quotes."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=Path)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--debug", action="store_true", help="Print per-stage counts and sample facts using cached extraction replies only.")
    parser.add_argument("--mode", choices=["hybrid", "rules_only", "llm_only"], default="hybrid")
    args = parser.parse_args()
    settings = get_settings()
    if args.offline:
        settings.offline = True
    try:
        if args.debug:
            debug_pipeline(load_case(args.case), settings, args.case)
            return
        result = run_pipeline(load_case(args.case), settings, args.mode)
    except (LLMError, ValueError, OSError) as error:
        parser.exit(2, f"Analysis could not finish: {error}\n")
    print(DISCLAIMER)
    print("TYPE       SEVERITY CONFIDENCE  QUOTES")
    for flag in result.flags:
        print(f"{flag.type.value:10} {flag.severity:8} {flag.confidence:.2f}  {flag.fact_a.quote}\n{'':28}{flag.fact_b.quote}")
    print(f"Facts: {len(result.facts)}; flags: {len(result.flags)}; calls: {result.llm_calls}")


if __name__ == "__main__":
    main()
