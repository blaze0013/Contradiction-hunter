"""Human rendering preserves actual bounds, uncertainty, units and dates."""
import pytest
from src.models import TimeValue, QuantityValue, LocationValue
from src.formatting import format_time, format_normalized_value, flag_summary
from tests.test_comparators import fact


@pytest.mark.parametrize("raw,start,end,precision,expected", [
    ("around 10:20 PM", "2026-12-16T22:05:00", "2026-12-16T22:35:00", "hour", "10:20 PM (window 10:05-10:35 PM)"),
    ("10:20 PM", "2026-12-16T22:20:00", "2026-12-16T22:20:00", "minute", "10:20 PM (exact)"),
    ("around noon", "2026-12-16T11:45:00", "2026-12-16T12:15:00", "hour", "12:00 PM (window 11:45 AM-12:15 PM)"),
    ("unknown", None, None, "unknown", "unknown (time unresolved)"),
    ("bad", "not-a-date", "not-a-date", "unknown", "bad (time unresolved)")])
def test_time_labels(raw, start, end, precision, expected):
    assert format_time(TimeValue(raw=raw, start=start, end=end, precision=precision)) == expected


def test_midnight_retains_dates():
    label = format_time(TimeValue(raw="overnight", start="2026-12-16T23:45:00", end="2026-12-17T00:15:00"))
    assert "16 Dec 2026, 11:45 PM" in label and "17 Dec 2026, 12:15 AM" in label


@pytest.mark.parametrize("raw,expected", [("two people", "2 people (exact)"),
    ("about 3 people", "~3 people (approximate)"), ("a few people", "~3-5 people (approximate)"),
    ("dozens of people", "~24+ people (approximate)")])
def test_quantity_labels(raw, expected):
    assert format_normalized_value(fact(quantity=QuantityValue(raw=raw)), "quantity") == expected


def test_location_and_summary():
    assert format_normalized_value(fact(location=LocationValue(raw="the warehouse")), "location") == "harbor street warehouse"
    assert flag_summary("The times differ. Possible inconsistency, needs human review.") == "The times differ."
