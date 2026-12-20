"""Extract atomic claims and strictly verify their exact source quotes."""
import argparse
import json
import logging
import re
from pathlib import Path
from dataclasses import asdict
from src.config import ROOT, get_settings
from src.llm_client import LLMClient, LLMError
from src.models import Case, Statement, ExtractedClaim, Fact, TimeValue, LocationValue, QuantityValue
from src.segment import segment

logger = logging.getLogger(__name__)


def extraction_request(statement: Statement) -> tuple[str, str]:
    """Build the reproducible prompt, including the validated response schema."""
    system = (ROOT / "prompts/extract_facts.md").read_text(encoding="utf-8")
    user = json.dumps({"statement_id": statement.id, "speaker": statement.speaker,
                       "role": statement.role, "sentences": [asdict(s) for s in segment(statement.text)],
                       "item_schema": ExtractedClaim.model_json_schema()}, ensure_ascii=False, sort_keys=True)
    return system, user


def ground_claim(claim: ExtractedClaim, statement: Statement, index: int) -> Fact | None:
    """Drop any quote that is not an exact, case-sensitive source substring."""
    start = statement.text.find(claim.quote)
    if start < 0:
        logger.warning("Dropped ungrounded claim from %s", statement.id)
        return None
    hedged = claim.hedged or bool(re.search(r"\b(i think|maybe|around|about|roughly|not sure|a few)\b", claim.quote, re.I))
    entity = (claim.entity or claim.subject).strip()
    subject = (claim.subject or entity).strip()
    predicate = (claim.predicate or claim.kind).strip()
    attributes = dict(claim.attributes)
    if claim.attribute_name and claim.attribute_value:
        attributes[claim.attribute_name] = claim.attribute_value
    quantity = None
    if claim.quantity_raw or claim.quantity_value is not None:
        quantity = QuantityValue(
            raw=claim.quantity_raw or str(claim.quantity_value),
            value=claim.quantity_value,
            unit=claim.quantity_unit,
            approximate=claim.quantity_approximate,
        )
    before_event = claim.before_event
    after_event = claim.after_event
    if not before_event and not after_event and claim.object:
        if predicate == "before":
            before_event, after_event = subject, claim.object
        elif predicate == "after":
            before_event, after_event = claim.object, subject
    return Fact(id=f"{statement.id}-F{index:02d}", statement_id=statement.id,
                speaker=statement.speaker, kind=claim.kind, entity=entity or None,
                subject=subject, predicate=predicate,
                object=claim.object, attribute_name=claim.attribute_name,
                attribute_value=claim.attribute_value,
                before_event=before_event, after_event=after_event,
                time=TimeValue(raw=claim.time_raw) if claim.time_raw else None,
                location=LocationValue(raw=claim.location_raw) if claim.location_raw else None,
                quantity=quantity,
                attributes=attributes, polarity=claim.polarity, hedged=hedged,
                quote=claim.quote, char_start=start, char_end=start + len(claim.quote),
                extraction_confidence=claim.extraction_confidence)


def extract_statement(statement: Statement, client: LLMClient) -> list[Fact]:
    """Extract and ground claims; malformed JSON raises a safe, actionable error."""
    system, user = extraction_request(statement)
    claims = client.chat_json(system, user, list[ExtractedClaim], max_tokens=3000)
    return [fact for i, claim in enumerate(claims, 1) if (fact := ground_claim(claim, statement, i))]


def main() -> None:
    """Print grounded fictional facts per statement from a case file."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=Path)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    settings = get_settings()
    if args.offline:
        settings.offline = True
    case = Case.model_validate_json(args.case.read_text(encoding="utf-8"))
    client = LLMClient(settings)
    try:
        for statement in case.statements:
            facts = extract_statement(statement, client)
            print(f"{statement.id}: {len(facts)} grounded facts")
            for fact in facts:
                print(f"  {fact.id}: {fact.quote}")
    except LLMError as error:
        parser.exit(2, str(error) + "\n")


if __name__ == "__main__":
    main()
