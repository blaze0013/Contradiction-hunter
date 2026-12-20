"""Natural first-person fixture preserves the planted items and exact grounding."""
import json
import re
from src.config import ROOT, Settings
from src.models import GroundTruth, ExtractedClaim
from src.pipeline import load_case, run_pipeline
from src.evaluate import evaluate_result, evaluate_modes
from src.segment import segment


def test_natural_case_word_counts_and_ground_truth():
    folder = ROOT / "data/cases/harbor_street_natural"
    case = load_case(folder / "case.json")
    original = load_case(ROOT / "data/cases/harbor_street/case.json")
    truth = GroundTruth.model_validate_json((folder / "ground_truth.json").read_text(encoding="utf-8"))
    original_truth = GroundTruth.model_validate_json((ROOT / "data/cases/harbor_street/ground_truth.json").read_text(encoding="utf-8"))
    assert len(case.statements) == 4
    assert case.id != original.id
    assert case.fictional
    for new, old in zip(case.statements, original.statements):
        assert 100 <= len(new.text.split()) <= 150
        assert re.search(r"\bI\b", new.text)
        assert new.text != old.text
    assert all(cue in " ".join(s.text for s in case.statements).lower() for cue in ("i think", "around", "maybe"))
    sources = {s.id: s.text for s in case.statements}
    for group in ("contradictions", "decoys"):
        items, originals = getattr(truth, group), getattr(original_truth, group)
        assert [(i.id, i.type, i.statement_a, i.statement_b) for i in items] == [(i.id, i.type, i.statement_a, i.statement_b) for i in originals]
        for item in items:
            assert item.quote_a in sources[item.statement_a]
            assert item.quote_b in sources[item.statement_b]


def test_natural_offline_pipeline_and_baselines(tmp_path):
    folder = ROOT / "data/cases/harbor_street_natural"
    case = load_case(folder / "case.json")
    truth = GroundTruth.model_validate_json((folder / "ground_truth.json").read_text(encoding="utf-8"))
    settings = Settings(offline=True, cache_path=tmp_path / "cache.sqlite")
    result = run_pipeline(case, settings, output_dir=None)
    assert len(result.flags) == 8
    assert any(f.hedged for f in result.facts)
    sources = {s.id: s.text for s in case.statements}
    assert all(sources[f.statement_id][f.char_start:f.char_end] == f.quote for f in result.facts)
    for metrics in evaluate_modes(case, truth, settings).values():
        assert metrics.precision == metrics.recall == metrics.f1 == 1
        assert metrics.decoy_false_positives == 0
        assert metrics.llm_calls["fresh"] == 0
    authored = json.loads((ROOT / "data/golden/harbor_street_natural/authored_claims.json").read_text(encoding="utf-8"))
    for statement in case.statements:
        sentences = segment(statement.text)
        for raw in authored["claims"][statement.id]:
            claim = ExtractedClaim.model_validate(raw)
            assert claim.quote in sentences[claim.sentence_idx].text
