"""Build reproducible offline requests from explicitly hand-authored demo claims."""
import json
import argparse
from src.config import ROOT
from src.extract import extraction_request
from src.llm_client import cache_key
from src.models import Case, ExtractedClaim
from pydantic import TypeAdapter
from src.extract import ground_claim
from src.normalize import normalize_fact
from src.candidates import candidate_pairs
from src.comparators import compare_pair
from src.judge import judge_request
from src.models import JudgeResponse, PairAssessment
from itertools import combinations
from src.config import Settings


def main() -> None:
    """Validate synthetic claims and save request-keyed golden responses."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=["harbor_street", "harbor_street_natural"], default="harbor_street")
    args = parser.parse_args()
    folder = ROOT / "data/golden"
    authored_folder = folder if args.case == "harbor_street" else folder / args.case
    authored = json.loads((authored_folder / "authored_claims.json").read_text(encoding="utf-8"))
    case = Case.model_validate_json((ROOT / "data/cases" / args.case / "case.json").read_text(encoding="utf-8"))
    adapter = TypeAdapter(list[ExtractedClaim])
    facts = []
    for statement in case.statements:
        claims = adapter.validate_python(authored["claims"][statement.id])
        assert all(c.quote in statement.text for c in claims)
        system, user = extraction_request(statement)
        path = folder / (cache_key("golden-v1", system, user) + ".json")
        path.write_bytes(adapter.dump_json(claims, indent=2))
        facts.extend(normalize_fact(ground_claim(c, statement, i), case) for i, c in enumerate(claims, 1))
    authored_judgments = json.loads((authored_folder / "authored_judgments.json").read_text(encoding="utf-8"))["pairs"]
    annotations = {tuple(sorted((item["a"], item["b"]))): item for item in authored_judgments}
    count = 0
    for a, b in candidate_pairs(facts):
        for hypothesis in compare_pair(a, b, case, Settings()):
            annotation = annotations.get(tuple(sorted((a.id, b.id))))
            judgment = JudgeResponse(
                verdict=annotation.get("verdict", "inconsistent") if annotation else "compatible",
                explanation=annotation["explanation"] if annotation else "These claims can describe compatible observations.",
                possible_innocent_explanations=annotation["alternatives"] if annotation else [],
                severity_hint="medium")
            system, user = judge_request(a, b, case, hypothesis)
            (folder / (cache_key("golden-v1", system, user) + ".json")).write_text(judgment.model_dump_json(indent=2), encoding="utf-8")
            count += 1
    baseline_count = 0
    for a, b in combinations(facts, 2):
        if a.statement_id == b.statement_id:
            continue
        annotation = annotations.get(tuple(sorted((a.id, b.id))))
        judgment = PairAssessment(verdict=annotation.get("verdict", "inconsistent") if annotation else "compatible",
            explanation=annotation["explanation"] if annotation else "No incompatible claim annotated for this synthetic pair.",
            possible_innocent_explanations=annotation["alternatives"] if annotation else [], severity_hint="medium",
            type=annotation["type"] if annotation else None,
            normalized_a=a.model_dump_json(exclude={"quote"}), normalized_b=b.model_dump_json(exclude={"quote"}))
        system, user = judge_request(a, b, case, None)
        (folder / (cache_key("golden-v1", system, user) + ".json")).write_text(judgment.model_dump_json(indent=2), encoding="utf-8")
        baseline_count += 1
    print(f"Saved four extraction, {count} judge and {baseline_count} all-pairs fixtures (all hand-authored).")


if __name__ == "__main__":
    main()
