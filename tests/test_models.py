"""Synthetic fixture and schema checks."""
import json
from src.config import ROOT, Settings
from src.models import Case, GroundTruth


def test_case_and_ground_truth() -> None:
    folder = ROOT / "data/cases/harbor_street"
    case = Case.model_validate_json((folder / "case.json").read_text())
    truth = GroundTruth.model_validate_json((folder / "ground_truth.json").read_text())
    assert len(case.statements) == 4
    assert len(truth.contradictions) == 8
    assert len(truth.decoys) == 3
    statements = {s.id: s.text for s in case.statements}
    for item in truth.contradictions + truth.decoys:
        assert item.quote_a in statements[item.statement_a]
        assert item.quote_b in statements[item.statement_b]


def test_secret_is_not_serialized() -> None:
    settings = Settings(api_key="synthetic-test-placeholder")
    assert "api_key" not in settings.model_dump()
    assert "synthetic-test-placeholder" not in repr(settings)
