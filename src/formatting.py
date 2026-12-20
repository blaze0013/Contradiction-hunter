"""Human-readable normalized evidence shared by the UI and report exports."""
import re
from datetime import datetime
from src.models import Fact, TimeValue, Contradiction, RunResult


def _clock(value: datetime, meridiem: bool = True) -> str:
    text = f"{value.hour % 12 or 12}:{value.minute:02d}"
    return text + (" AM" if value.hour < 12 else " PM") if meridiem else text


def format_time(value: TimeValue, include_date: bool = False) -> str:
    """Format actual normalized bounds; never add an unstored tolerance window."""
    try:
        start = datetime.fromisoformat(value.start or "")
        end = datetime.fromisoformat(value.end or "")
        if end < start:
            raise ValueError("Reversed time window")
    except (ValueError, TypeError):
        return f"{value.raw} (time unresolved)"
    dated = include_date or start.date() != end.date()
    def label(moment: datetime) -> str:
        return f"{moment:%d %b %Y}, {_clock(moment)}" if dated else _clock(moment)
    if start == end:
        return f"{label(start)} (exact)"
    bounds = (f"{label(start)} - {label(end)}" if dated else
              f"{_clock(start, start.hour // 12 != end.hour // 12)}-{_clock(end)}")
    if value.precision == "hour":
        return f"{label(start + (end - start) / 2)} (window {bounds})"
    return f"{value.raw} (window {bounds})"


def format_normalized_value(fact: Fact, kind: str, fallback: str = "", include_date: bool = False) -> str:
    """Use typed facts instead of parsing Python repr strings or evaluating code."""
    if kind == "time" and fact.time:
        return format_time(fact.time, include_date)
    if kind == "quantity" and fact.quantity:
        quantity = fact.quantity
        if quantity.value is None:
            return f"{quantity.raw} (quantity unresolved)"
        number = f"{quantity.value:g}"
        if "few" in quantity.raw.lower():
            number = "3-5"
        elif "dozens" in quantity.raw.lower():
            number = "24+"
        amount = f"{'~' if quantity.approximate else ''}{number} {quantity.unit or ''}".strip()
        return f"{amount} ({'approximate' if quantity.approximate else 'exact'})"
    if kind == "location" and fact.location:
        return fact.location.canonical or f"{fact.location.raw} (location unresolved)"
    if kind == "attribute" and fact.attributes:
        return "; ".join(f"{key.replace('_', ' ').capitalize()}: {value}" for key, value in sorted(fact.attributes.items()))
    if kind == "sequence" and fact.object:
        return f"{fact.subject} {fact.predicate} {fact.object}"
    if kind == "presence":
        return "Affirmed" if fact.polarity == "affirmed" else "Denied"
    return fallback or "Not available"


def normalized_values(flag: Contradiction) -> tuple[str, str]:
    """Format both sides, retaining dates when claims refer to different days."""
    a, b = flag.fact_a, flag.fact_b
    dated = bool(a.time and b.time and a.time.start and b.time.start
                 and a.time.start[:10] != b.time.start[:10])
    return (format_normalized_value(a, flag.type, flag.normalized_a, dated),
            format_normalized_value(b, flag.type, flag.normalized_b, dated))


def flag_summary(text: str) -> str:
    """Remove the repeated review reminder; the confidence line carries it."""
    return re.sub(r"\bpossible inconsistency,\s*needs human review\.?", "", text, flags=re.I).strip()


def format_result(result: RunResult) -> RunResult:
    """Return an export copy with human values and concise flag summaries."""
    formatted = result.model_copy(deep=True)
    for flag in formatted.flags:
        flag.normalized_a, flag.normalized_b = normalized_values(flag)
        flag.judge_explanation = flag_summary(flag.judge_explanation)
    return formatted
