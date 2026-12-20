"""Hierarchy-aware simultaneous location comparisons."""
from src.models import Fact, Hypothesis, Case
from src.comparators.common import overlap


def related(a: str, b: str, parents: dict[str, str]) -> bool:
    """Check both ancestry directions, guarding malformed hierarchy cycles."""
    for child, target in ((a, b), (b, a)):
        seen = set()
        while child in parents and child not in seen:
            seen.add(child)
            child = parents[child]
            if child == target:
                return True
    return a == b


def compare(a: Fact, b: Fact, case: Case, **kwargs) -> Hypothesis | None:
    """Flag the same subject simultaneously in distinct places at equal levels."""
    la, lb = a.location, b.location
    if a.subject != b.subject or not overlap(a, b) or not la or not lb:
        return None
    if not la.raw or not lb.raw:
        return None
    if a.polarity != "affirmed" or b.polarity != "affirmed":
        return None
    if not la.canonical or not lb.canonical or la.level == "unknown" or la.level != lb.level:
        return None
    if not related(la.canonical, lb.canonical, case.location_parents):
        return Hypothesis(type="location", rule="simultaneous_distinct_locations",
                          normalized_a=la.canonical, normalized_b=lb.canonical)
    return None
