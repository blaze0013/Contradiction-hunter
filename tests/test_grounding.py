"""Exact grounding takes priority over permissive architecture suggestions."""
import pytest
from src.extract import ground_claim, extract_statement
from src.models import ExtractedClaim, Statement
from src.segment import segment


@pytest.mark.parametrize("quote,accepted", [("The gate was open.", True), ("the gate was open.", False),
    ("The gate  was open.", False), ("The gate was opened.", False), ("Invented evidence", False)])
def test_exact_grounding(quote: str, accepted: bool) -> None:
    statement = Statement(id="S1", speaker="Fictional guard", role="guard", text="At night. The gate was open.")
    fact = ground_claim(ExtractedClaim(subject="gate", predicate="state", quote=quote), statement, 1)
    assert (fact is not None) == accepted
    if fact:
        assert statement.text[fact.char_start:fact.char_end] == fact.quote


def test_fake_extraction_and_offsets() -> None:
    statement = Statement(id="S1", speaker="Fictional guard", role="guard", text="Maybe it was red. It stopped.")
    class FakeClient:
        def chat_json(self, system, user, schema, **_):
            return [ExtractedClaim(subject="van", predicate="color", quote="Maybe it was red."),
                    ExtractedClaim(subject="van", predicate="color", quote="It was blue.")]
    facts = extract_statement(statement, FakeClient())
    assert len(facts) == 1 and facts[0].hedged
    for sentence in segment(statement.text):
        assert statement.text[sentence.start:sentence.end] == sentence.text
