"""Exact and approximate count conflicts for the same counted group."""
from src.models import Case, Fact, Hypothesis
from src.config import Settings
from src.normalize import quantity_interval
from src.comparators.common import same_event, within_minutes
from src.comparators.location_cmp import related

_PEOPLE_UNITS = {"people", "person", "persons", "dock group", "visitor group", "group"}


def _norm_unit(unit: str | None) -> str | None:
    if not unit:
        return None
    low = unit.strip().lower()
    return "people" if low in _PEOPLE_UNITS else low


def compare(a: Fact, b: Fact, settings: Settings, case: Case | None = None, **kwargs) -> Hypothesis | None:
    """Compare intervals for matching units, headcount/event context, and compatible time/place."""
    qa, qb = a.quantity, b.quantity
    is_headcount = a.kind == "headcount" and b.kind == "headcount"
    if not (is_headcount or same_event(a, b)) or not qa or not qb:
        return None
    ua, ub = _norm_unit(qa.unit), _norm_unit(qb.unit)
    if (ua and ub and ua != ub) or (not is_headcount and (not ua or ua != ub)):
        return None
    if a.polarity != b.polarity or not within_minutes(a, b, 15):
        return None
    if is_headcount and a.location and b.location and a.location.canonical != b.location.canonical:
        return None
    if case and a.location and b.location and a.location.raw and b.location.raw:
        if a.location.canonical and b.location.canonical and not related(a.location.canonical, b.location.canonical, case.location_parents):
            return None
    ia, ib = quantity_interval(qa, settings.quantity_tolerance), quantity_interval(qb, settings.quantity_tolerance)
    unit_label = ua or ub or "count"
    if ia and ib and max(ia[0], ib[0]) > min(ia[1], ib[1]):
        return Hypothesis(type="quantity", rule="quantity_intervals_disjoint", normalized_a=f"{ia} {unit_label}",
                          normalized_b=f"{ib} {unit_label}", strength="soft" if qa.approximate or qb.approximate else "hard")
    return None
