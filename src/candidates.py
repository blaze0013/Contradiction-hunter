"""Candidate pairing without LLM calls or unrelated-topic comparisons."""
from itertools import combinations
from rapidfuzz.fuzz import token_sort_ratio
from src.models import Case, Fact
from src.comparators.common import effective_kind, same_entity, same_event, same_place, within_minutes, window
from src.comparators.location_cmp import related
from src.comparators.presence_cmp import is_generic_presence
from src.comparators.quantity_cmp import _norm_unit
from src.comparators.sequence_cmp import order, _match_label


def _same_attribute(a: Fact, b: Fact) -> bool:
    if a.attributes.keys() & b.attributes.keys():
        return True
    if a.attribute_name and b.attribute_name:
        return a.attribute_name.split("_")[-1] == b.attribute_name.split("_")[-1]
    return False


def _seq_matches_timed(seq_fact: Fact, timed_fact: Fact) -> bool:
    seq = order(seq_fact)
    if not seq or not window(seq_fact) or not window(timed_fact):
        return False
    ent = (timed_fact.entity or timed_fact.subject).strip().lower()
    return any(_match_label(s, ent) for s in seq)


def candidate_pairs(facts: list[Fact], case: Case | None = None) -> list[tuple[Fact, Fact]]:
    """Pair cross-statement facts by kind/cross-kind rules, entity/place/attribute, and time."""
    pairs = []
    for a, b in combinations(facts, 2):
        if a.statement_id == b.statement_id:
            continue
        ka, kb = effective_kind(a), effective_kind(b)
        if ka == "sequence" and kb == "sequence":
            oa, ob = order(a), order(b)
            if oa and ob and any(_match_label(x, y) for x in oa for y in ob):
                pairs.append((a, b))
            continue
        if {ka, kb} in ({"departure", "presence"}, {"departure", "event"}) and same_entity(a, b):
            pairs.append((a, b))
            continue
        if (ka == "sequence" and kb in ("departure", "arrival", "event") and _seq_matches_timed(a, b)) or (
            kb == "sequence" and ka in ("departure", "arrival", "event") and _seq_matches_timed(b, a)
        ):
            pairs.append((a, b))
            continue
        if same_event(a, b):
            pairs.append((a, b))
            continue
        if ka == "headcount" and kb == "headcount":
            ua = _norm_unit(a.quantity.unit) if a.quantity else None
            ub = _norm_unit(b.quantity.unit) if b.quantity else None
            if ua and ub and ua == ub and same_place(a, b) and within_minutes(a, b, 15):
                pairs.append((a, b))
            continue
        if ka == "presence" and kb == "presence" and a.polarity != b.polarity and within_minutes(a, b, 30):
            shared_parent = bool(
                case and a.location and b.location and a.location.canonical and b.location.canonical
                and related(a.location.canonical, b.location.canonical, case.location_parents)
            )
            if same_place(a, b) or shared_parent or (is_generic_presence(a) and is_generic_presence(b)):
                pairs.append((a, b))
                continue
        if ka in ("appearance", "state") and kb in ("appearance", "state"):
            if _same_attribute(a, b) and same_entity(a, b) and within_minutes(a, b, 30):
                pairs.append((a, b))
            continue
        if ka != kb:
            continue
        if not (same_entity(a, b) or same_place(a, b)):
            continue
        if ka in ("departure", "arrival", "event") and same_entity(a, b):
            pairs.append((a, b))
        elif within_minutes(a, b, 30):
            pairs.append((a, b))
    return pairs
