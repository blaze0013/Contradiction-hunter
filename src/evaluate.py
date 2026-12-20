"""One-to-one evaluation against synthetic annotations, with honest fixture provenance."""
import argparse
import json
from pathlib import Path
from statistics import mean
from collections.abc import Sequence
from pydantic import BaseModel
from src.config import Settings, get_settings
from src.models import Case, Contradiction, TruthItem, GroundTruth, RunResult
from src.pipeline import Mode, load_case, run_pipeline
from src.llm_client import LLMError

BASELINE_MODES: tuple[Mode, ...] = ("llm_only", "rules_only", "hybrid")


class Metrics(BaseModel):
    precision: float
    recall: float
    f1: float
    true_positives: int
    false_positives: int
    false_negatives: int
    decoy_false_positives: int
    grounding_rate: float
    latency_seconds: float
    llm_calls: dict[str, int]
    decoys: list[dict[str, str | bool]]
    provenance: str


def quote_overlap(a: str, b: str) -> bool:
    """Require overlapping exact quote spans, allowing a shorter quoted excerpt."""
    return bool(a and b and (a in b or b in a))


def matches(flag: Contradiction, item: TruthItem, require_type: bool = True) -> bool:
    """Match type, statement identity, and BOTH evidence excerpts in either direction."""
    if require_type and flag.type != item.type:
        return False
    for a, b in ((flag.fact_a, flag.fact_b), (flag.fact_b, flag.fact_a)):
        if (a.statement_id == item.statement_a and b.statement_id == item.statement_b
                and quote_overlap(a.quote, item.quote_a) and quote_overlap(b.quote, item.quote_b)):
            return True
    return False


def matched_count(flags: list[Contradiction], items: list[TruthItem]) -> int:
    """Maximum one-to-one matching prevents duplicate flags from inflating recall."""
    assigned: dict[int, int] = {}
    def augment(index: int, seen: set[int]) -> bool:
        for truth_index, item in enumerate(items):
            if truth_index in seen or not matches(flags[index], item):
                continue
            seen.add(truth_index)
            if truth_index not in assigned or augment(assigned[truth_index], seen):
                assigned[truth_index] = index
                return True
        return False
    return sum(augment(index, set()) for index in range(len(flags)))


def evaluate_result(result: RunResult, truth: GroundTruth) -> Metrics:
    """Compute detection and grounding metrics without changing predictions."""
    tp = matched_count(result.flags, truth.contradictions)
    fp, fn = len(result.flags) - tp, len(truth.contradictions) - tp
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    decoys = [{"id": item.id, "description": item.description,
               "flagged": any(matches(flag, item, require_type=False) for flag in result.flags)} for item in truth.decoys]
    sources = {s.id: s.text for s in result.case.statements}
    grounded = sum(sources.get(f.statement_id, "")[f.char_start:f.char_end] == f.quote for f in result.facts)
    return Metrics(precision=precision, recall=recall, f1=2 * precision * recall / (precision + recall) if precision + recall else 0,
                   true_positives=tp, false_positives=fp, false_negatives=fn,
                   decoy_false_positives=sum(bool(row["flagged"]) for row in decoys),
                   grounding_rate=grounded / len(result.facts) if result.facts else 0,
                   latency_seconds=result.latency_seconds, llm_calls=result.llm_calls, decoys=decoys,
                   provenance="Hand-authored golden fixture regression; not measured model performance." if result.llm_calls.get("golden") else "Provider/cache run on a small synthetic case; not a generalization benchmark.")


def evaluate_modes(case: Case, truth: GroundTruth, settings: Settings,
                   modes: Sequence[Mode] = BASELINE_MODES, repeats: int = 1) -> dict[str, Metrics]:
    """Evaluate actual pipeline modes without overwriting saved analysis or reviews."""
    if repeats < 1:
        raise ValueError("repeats must be positive")
    table = {}
    for mode in modes:
        results = [run_pipeline(case, settings, mode, output_dir=None) for _ in range(repeats)]
        metrics = evaluate_result(results[-1], truth)
        metrics.latency_seconds = mean(r.latency_seconds for r in results)
        metrics.llm_calls = {key: sum(r.llm_calls[key] for r in results) for key in results[0].llm_calls}
        table[mode] = metrics
    return table


def main() -> None:
    """Print metrics and optional baseline ablation with mean latency across repeats."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--ablation", action="store_true")
    parser.add_argument("--repeats", type=int, default=1)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    settings = get_settings()
    if args.offline:
        settings.offline = True
    try:
        case = load_case(args.folder / "case.json")
        truth = GroundTruth.model_validate_json((args.folder / "ground_truth.json").read_text(encoding="utf-8"))
        table = evaluate_modes(case, truth, settings, BASELINE_MODES if args.ablation else ("hybrid",), args.repeats)
        print(json.dumps({mode: metrics.model_dump() for mode, metrics in table.items()}, indent=2))
    except (LLMError, ValueError, OSError) as error:
        parser.exit(2, f"Evaluation could not finish: {error}\n")


if __name__ == "__main__":
    main()
