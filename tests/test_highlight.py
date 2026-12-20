"""Type colors and safely escaped detail tooltips, including overlapping claims."""
from html import unescape
import re
import pytest
from app.components.highlight import highlight, fact_type, highlight_legend
from src.models import TimeValue, QuantityValue, LocationValue
from tests.test_comparators import fact


@pytest.mark.parametrize("fields,kind", [
    ({"time": TimeValue(raw="9 PM")}, "time"),
    ({"predicate": "located", "time": TimeValue(raw="9 PM"), "location": LocationValue(raw="warehouse")}, "place"),
    ({"time": TimeValue(raw="9 PM"), "quantity": QuantityValue(raw="two people")}, "quantity"),
    ({"time": TimeValue(raw="9 PM"), "attributes": {"color": "red"}}, "attribute"),
    ({"predicate": "before", "object": "round"}, "sequence-presence"),
    ({"predicate": "present", "time": TimeValue(raw="9 PM")}, "sequence-presence")])
def test_color_is_about_claim_not_timestamp(fields, kind):
    claim = fact(**fields)
    assert fact_type(claim) == kind
    assert f'class="fact-{kind}"' in highlight(claim.quote, [claim])
    assert f'class="fact-{kind}"' in highlight_legend()


def test_tooltip_details_and_escaping():
    claim = fact(subject='Fictional "<guard>"', predicate="counted", time=TimeValue(raw="9 PM"),
                 location=LocationValue(raw="warehouse"), quantity=QuantityValue(raw="about 3 people"), hedged=True)
    rendered = highlight(claim.quote, [claim])
    assert "<guard>" not in rendered
    assert "&quot;&lt;guard&gt;&quot;" in rendered
    for detail in ("Predicate: counted", "Time: 9:00 PM (exact)", "Place: harbor street warehouse",
                   "Quantity: ~3 people (approximate)", "Hedged: Yes"):
        assert detail in rendered


def test_overlapping_claims_preserve_all_text_and_tooltips():
    text = "Synthetic quote. Extra detail."
    first = fact()
    second = fact("S2", quote="quote. Extra", char_start=10, char_end=22, predicate="before", object="departure")
    # Use a verified span rather than trusting hand-entered offsets.
    second.char_start = text.index(second.quote)
    second.char_end = second.char_start + len(second.quote)
    rendered = highlight(text, [first, second])
    assert "Fact: S1-F01" in rendered and "Fact: S2-F01" in rendered
    assert unescape(re.sub(r"<[^>]+>", "", rendered)) == text
