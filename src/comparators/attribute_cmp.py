"""Entity attribute conflicts with a small explicit synonym table."""
from src.models import Fact, Hypothesis
from src.comparators.common import same_entity, same_event, same_place, within_minutes

SYNONYMS = {"grey": "gray", "scarlet": "red", "crimson": "red", "shut": "closed"}


def compare(a: Fact, b: Fact, **kwargs) -> Hypothesis | None:
    """Compare matching properties in matching temporal/event contexts."""
    same_attr_kind = (a.kind in ("appearance", "state") and b.kind in ("appearance", "state") and same_entity(a, b))
    if not (same_attr_kind or same_event(a, b)) or a.polarity != b.polarity:
        return None
    if not within_minutes(a, b, 30):
        return None
    conflicts = []
    for key in sorted(a.attributes.keys() & b.attributes.keys()):
        va, vb = a.attributes[key].lower(), b.attributes[key].lower()
        if SYNONYMS.get(va, va) != SYNONYMS.get(vb, vb):
            conflicts.append((key, va, vb))
    if not conflicts and a.attribute_name and b.attribute_name and a.attribute_value and b.attribute_value:
        if a.attribute_name.split("_")[-1] == b.attribute_name.split("_")[-1]:
            va, vb = a.attribute_value.lower(), b.attribute_value.lower()
            if SYNONYMS.get(va, va) != SYNONYMS.get(vb, vb):
                conflicts.append((a.attribute_name, va, vb))
    if conflicts:
        return Hypothesis(type="attribute", rule="attribute_values_differ",
                          normalized_a="; ".join(f"{k}={va}" for k, va, vb in conflicts),
                          normalized_b="; ".join(f"{k}={vb}" for k, va, vb in conflicts))
    return None
