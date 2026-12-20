"""Affirmation versus denial of the same event at the same place and time."""
from src.models import Case, Fact, Hypothesis
from src.comparators.common import same_entity, same_event, overlap, same_place, within_minutes
from src.comparators.location_cmp import related

_GENERIC_PRESENCE = {
    "someone", "anyone", "anybody", "nobody", "no one",
    "other people", "visitor", "dock visitor", "people", "person",
}


def is_generic_presence(fact: Fact) -> bool:
    """Return True if the fact's entity/subject is a generic person/presence placeholder."""
    ent = (fact.entity or fact.subject).strip().lower()
    return ent in _GENERIC_PRESENCE


def _places_compatible(a: Fact, b: Fact, case: Case | None) -> bool:
    if same_place(a, b):
        return True
    if case and a.location and b.location and a.location.canonical and b.location.canonical:
        return related(a.location.canonical, b.location.canonical, case.location_parents)
    return False


def compare(a: Fact, b: Fact, case: Case | None = None, **kwargs) -> Hypothesis | None:
    """Flag opposing polarity only when temporal and spatial/entity context agree."""
    is_presence = (
        a.kind == "presence" and b.kind == "presence"
        and within_minutes(a, b, 30)
        and (_places_compatible(a, b, case) or (is_generic_presence(a) and is_generic_presence(b)) or same_entity(a, b))
    )
    if (is_presence or (same_event(a, b) and overlap(a, b) and same_place(a, b))) and a.polarity != b.polarity:
        return Hypothesis(type="presence", rule="opposing_presence_polarity",
                          normalized_a=a.polarity, normalized_b=b.polarity)
    return None
