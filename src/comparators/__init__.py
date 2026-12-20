"""Deterministic conflict proposal registry."""
from src.comparators import time_cmp, location_cmp, quantity_cmp, sequence_cmp, attribute_cmp, presence_cmp
from src.config import Settings
from src.models import Case, Fact, Hypothesis

COMPARATORS = (time_cmp.compare, location_cmp.compare, quantity_cmp.compare,
               sequence_cmp.compare, attribute_cmp.compare, presence_cmp.compare)


def compare_pair(a: Fact, b: Fact, case: Case, settings: Settings) -> list[Hypothesis]:
    """Run each comparator; never compare facts from the same statement."""
    if a.statement_id == b.statement_id:
        return []
    return [h for compare in COMPARATORS if (h := compare(a, b, case=case, settings=settings))]
