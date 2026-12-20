"""Transparent confidence scoring, neutral severity and deterministic deduplication."""
import hashlib
from src.models import Fact, Hypothesis, JudgeResponse, Contradiction
from src.formatting import flag_summary, normalized_values


def score(a: Fact, b: Fact, hypothesis: Hypothesis, verdict: str, independent_rules: int = 1) -> float:
    """Apply section 7's exact formula and clamp to 0.05–0.95."""
    approximate = any(
        (hypothesis.type == "quantity" and fact.quantity is not None and fact.quantity.approximate)
        or (hypothesis.type == "time" and fact.time is not None
            and fact.time.precision in {"hour", "part_of_day", "day"})
        for fact in (a, b)
    )
    value = 0.45 if hypothesis.strength == "soft" or approximate else 0.70
    value += 0.15 if verdict == "inconsistent" else -0.10 if verdict == "uncertain" else 0
    value -= 0.10 * (int(a.hedged) + int(b.hedged))
    if min(a.extraction_confidence, b.extraction_confidence) < 0.6:
        value -= 0.10
    if independent_rules >= 2:
        value += 0.05
    return round(max(0.05, min(0.95, value)), 3)


def make_flag(a: Fact, b: Fact, hypothesis: Hypothesis, judgment: JudgeResponse,
              independent_rules: int = 1) -> Contradiction:
    """Create a stable evidence-based flag; never treat confidence as proof."""
    confidence = score(a, b, hypothesis, judgment.verdict, independent_rules)
    central = hypothesis.type.value in {"time", "location", "presence"}
    severity = "high" if central and confidence >= 0.7 else "medium" if confidence >= 0.45 else "low"
    if judgment.verdict == "uncertain":
        severity = "low"
    evidence = sorted((f"{a.statement_id}:{a.quote}", f"{b.statement_id}:{b.quote}"))
    identity = "|".join(evidence + [hypothesis.type.value])
    identifier = "C-" + hashlib.sha256(identity.encode()).hexdigest()[:16]
    flag = Contradiction(id=identifier, type=hypothesis.type, fact_a=a, fact_b=b,
                         rule_triggered=hypothesis.rule, normalized_a=hypothesis.normalized_a,
                         normalized_b=hypothesis.normalized_b, judge_verdict=judgment.verdict,
                         judge_explanation=flag_summary(judgment.explanation),
                         possible_innocent_explanations=judgment.possible_innocent_explanations,
                         confidence=confidence, severity=severity)
    flag.normalized_a, flag.normalized_b = normalized_values(flag)
    return flag


def rank_and_dedupe(flags: list[Contradiction]) -> list[Contradiction]:
    """Keep the strongest flag for each unordered evidence pair; rank by severity."""
    ranks = {"high": 0, "medium": 1, "low": 2}
    ordered = sorted(flags, key=lambda f: (ranks[f.severity], -f.confidence, f.id))
    seen = set()
    result = []
    for flag in ordered:
        key = tuple(sorted((f"{f.statement_id}:" + " ".join(f.quote.lower().split()) for f in (flag.fact_a, flag.fact_b))))
        if key not in seen:
            seen.add(key)
            result.append(flag)
    return result
