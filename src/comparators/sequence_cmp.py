"""Detect reversed explicit event order or sequence-vs-timestamp conflicts."""
from datetime import timedelta
from rapidfuzz.fuzz import token_sort_ratio
from src.config import Settings
from src.models import Fact, Hypothesis
from src.comparators.common import window


def order(fact: Fact) -> tuple[str, str] | None:
    """Normalize before/after relations to an ordered pair of named events."""
    if fact.polarity != "affirmed":
        return None
    if fact.before_event and fact.after_event:
        return fact.before_event, fact.after_event
    if not fact.object:
        return None
    if fact.predicate == "before":
        return fact.subject, fact.object
    if fact.predicate == "after":
        return fact.object, fact.subject
    return None


def _match_label(a: str, b: str) -> bool:
    la, lb = a.strip().lower(), b.strip().lower()
    return la == lb or token_sort_ratio(la, lb) >= 75


def compare(a: Fact, b: Fact, settings: Settings | None = None, **kwargs) -> Hypothesis | None:
    """Flag opposite ordering or sequence contradicted by event timestamps."""
    oa, ob = order(a), order(b)
    if oa and ob and oa[0] != oa[1]:
        if (_match_label(oa[0], ob[1]) and _match_label(oa[1], ob[0])):
            return Hypothesis(type="sequence", rule="event_order_reversed",
                              normalized_a=" before ".join(oa), normalized_b=" before ".join(ob))
    tol = settings.time_tolerance_minutes if settings else 15
    for seq_fact, timed_fact in ((a, b), (b, a)):
        seq = order(seq_fact)
        w_seq, w_timed = window(seq_fact), window(timed_fact)
        if not seq or not w_seq or not w_timed or timed_fact.kind == "sequence":
            continue
        timed_entity = (timed_fact.entity or timed_fact.subject).strip().lower()
        if _match_label(seq[1], timed_entity) and w_timed[1] < w_seq[0] - timedelta(minutes=tol):
            return Hypothesis(type="sequence", rule="sequence_contradicts_timestamps",
                              normalized_a=f"{seq[0]} ({w_seq[0].isoformat()}) before {seq[1]}",
                              normalized_b=f"{timed_entity} at {w_timed[1].isoformat()}")
    return None
