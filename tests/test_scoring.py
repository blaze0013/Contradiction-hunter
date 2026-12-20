"""Exact scoring formula and stable evidence identifiers."""
import pytest
from src.models import Hypothesis, JudgeResponse, QuantityValue, TimeValue
from src.scoring import score, make_flag, rank_and_dedupe
from tests.test_comparators import fact


@pytest.mark.parametrize("strength,verdict,hedges,low,rules,expected", [
    ("hard", "inconsistent", 0, False, 1, .85), ("soft", "uncertain", 2, True, 1, .05),
    ("hard", "inconsistent", 1, True, 2, .70), ("soft", "inconsistent", 0, False, 1, .60)])
def test_formula(strength, verdict, hedges, low, rules, expected):
    a = fact(hedged=hedges >= 1, extraction_confidence=.5 if low else .9)
    b = fact("S2", hedged=hedges >= 2)
    h = Hypothesis(type="time", rule="test", normalized_a="a", normalized_b="b", strength=strength)
    assert score(a, b, h, verdict, rules) == expected


def test_stable_id_and_dedupe():
    a, b = fact(), fact("S2")
    h = Hypothesis(type="time", rule="test", normalized_a="a", normalized_b="b")
    j = JudgeResponse(verdict="inconsistent", explanation="Needs review.", severity_hint="high")
    x, y = make_flag(a, b, h, j), make_flag(b, a, h, j)
    assert x.id == y.id
    assert len(rank_and_dedupe([x, y])) == 1


@pytest.mark.parametrize("hedged,approximate,verdict,expected", [
    (False, False, "inconsistent", .85), (True, False, "inconsistent", .75),
    (False, True, "inconsistent", .60), (True, True, "inconsistent", .50),
    (False, False, "uncertain", .60), (True, True, "uncertain", .25)])
def test_quantity_uncertainty_affects_score(hedged, approximate, verdict, expected):
    a = fact(quantity=QuantityValue(raw="two people", approximate=approximate), hedged=hedged)
    b = fact("S2", quantity=QuantityValue(raw="one person"))
    hypothesis = Hypothesis(type="quantity", rule="test", normalized_a="", normalized_b="", strength="hard")
    assert score(a, b, hypothesis, verdict) == expected


def test_time_window_uses_soft_base():
    a, b = fact(time=TimeValue(raw="around 9 PM")), fact("S2", time=TimeValue(raw="11 PM"))
    hypothesis = Hypothesis(type="time", rule="test", normalized_a="", normalized_b="", strength="hard")
    assert score(a, b, hypothesis, "inconsistent") == .60
