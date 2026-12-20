"""Time conflicts for the same event or departure-vs-presence, with tolerance."""
from datetime import timedelta
from src.models import Fact, Hypothesis
from src.config import Settings
from src.comparators.common import same_entity, same_event, window


def compare(a: Fact, b: Fact, settings: Settings, **kwargs) -> Hypothesis | None:
    """Flag disjoint event windows or presence after departure beyond tolerance."""
    wa, wb = window(a), window(b)
    if not wa or not wb or a.polarity != b.polarity:
        return None
    if {a.kind, b.kind} in ({"departure", "presence"}, {"departure", "event"}) and same_entity(a, b):
        dep_w, pres_w = (wa, wb) if a.kind == "departure" else (wb, wa)
        if pres_w[0] > dep_w[1] + timedelta(minutes=settings.time_tolerance_minutes):
            return Hypothesis(type="time", rule="presence_after_departure", normalized_a=str(wa), normalized_b=str(wb),
                              strength="soft" if a.hedged or b.hedged else "hard")
        return None
    same_kind_entity = (a.kind in ("departure", "arrival", "event") and a.kind == b.kind and same_entity(a, b))
    if not (same_kind_entity or same_event(a, b)):
        return None
    gap = (max(wa[0], wb[0]) - min(wa[1], wb[1])).total_seconds() / 60
    if gap > settings.time_tolerance_minutes:
        return Hypothesis(type="time", rule="time_window_no_overlap", normalized_a=str(wa), normalized_b=str(wb),
                          strength="soft" if a.hedged or b.hedged else "hard")
    return None
