"""Shared applicability guards for conservative comparisons."""
import re
from datetime import datetime
from rapidfuzz.fuzz import token_set_ratio, token_sort_ratio
from src.models import Fact

_EVENT_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\bradio\s*check\b", "radio_check"),
    (r"\b(?:loading[- ]bay\s+crash|crash)\b", "loading_bay_crash"),
    (r"\blast\s+round\b", "last_round"),
    (r"\bparcel\s+trolley\b", "parcel_trolley"),
    (r"\b(?:depot\s+queue|queue)\b", "depot_queue"),
    (r"\bside\s+gate\b", "side_gate"),
    (r"\b(?:delivery\s+van|van)\b", "delivery_van"),
    (r"\b(?:dock\s+lamp|visitor)\b", "dock_visitor"),
)


def event_tag(fact: Fact) -> str | None:
    """Map differently phrased descriptions of the same named event/object to a shared tag."""
    text = f"{fact.subject} {fact.predicate} {fact.object or ''}".replace("_", " ").replace("-", " ").lower()
    for pattern, tag in _EVENT_PATTERNS:
        if re.search(pattern, text):
            return tag
    return None


def _norm_predicate(predicate: str) -> str:
    return predicate.replace("_", " ").replace("-", " ").strip().lower()


def effective_kind(fact: Fact) -> str:
    """Return explicit kind, or infer one for legacy/test Fact instances."""
    if fact.kind:
        return fact.kind
    if fact.predicate in ("before", "after") or (fact.before_event and fact.after_event):
        return "sequence"
    if fact.quantity is not None:
        return "headcount"
    if fact.attributes or (fact.attribute_name and fact.attribute_value):
        return "appearance"
    if fact.polarity == "negated":
        return "presence"
    return "event"


def same_entity(a: Fact, b: Fact) -> bool:
    """Match normalized entity (or subject) by exact equality or fuzzy token similarity."""
    ea = (a.entity or a.subject).strip().lower()
    eb = (b.entity or b.subject).strip().lower()
    return bool(ea and eb and (ea == eb or token_sort_ratio(ea, eb) >= 75))


def within_minutes(a: Fact, b: Fact, minutes: int = 30) -> bool:
    """Return True if time is unknown on either side or windows are within `minutes`."""
    wa, wb = window(a), window(b)
    if not wa or not wb:
        return True
    gap = (max(wa[0], wb[0]) - min(wa[1], wb[1])).total_seconds() / 60
    return gap <= minutes


def same_event(a: Fact, b: Fact) -> bool:
    """Match by shared event tag or by matching subject with fuzzy predicate similarity."""
    tag_a, tag_b = event_tag(a), event_tag(b)
    if tag_a and tag_a == tag_b:
        return True
    if a.subject != b.subject:
        return False
    if a.object != b.object and a.object is not None and b.object is not None:
        return False
    pa, pb = _norm_predicate(a.predicate), _norm_predicate(b.predicate)
    return max(token_sort_ratio(pa, pb), token_set_ratio(pa, pb)) >= 70


def window(fact: Fact) -> tuple[datetime, datetime] | None:
    """Return a valid normalized window, or unknown."""
    if not fact.time or not fact.time.start or not fact.time.end:
        return None
    try:
        start, end = datetime.fromisoformat(fact.time.start), datetime.fromisoformat(fact.time.end)
        return (start, end) if start <= end else None
    except ValueError:
        return None


def overlap(a: Fact, b: Fact) -> bool:
    """Unknown times do not establish simultaneity."""
    wa, wb = window(a), window(b)
    return bool(wa and wb and max(wa[0], wb[0]) <= min(wa[1], wb[1]))


def same_place(a: Fact, b: Fact) -> bool:
    """Require a known matching canonical place."""
    return bool(a.location and b.location and a.location.canonical
                and a.location.canonical == b.location.canonical)
