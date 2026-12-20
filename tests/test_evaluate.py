"""Ensure metrics penalize duplicates and incorrect evidence matches."""
from src.config import ROOT, Settings
from src.models import GroundTruth
from src.pipeline import run_pipeline, load_case
from src.evaluate import evaluate_result, evaluate_modes, matches
from app.components.evaluation import decoy_rows


def test_metrics_and_duplicate_penalty(tmp_path):
    folder = ROOT / "data/cases/harbor_street"
    truth = GroundTruth.model_validate_json((folder / "ground_truth.json").read_text())
    result = run_pipeline(load_case(folder / "case.json"), Settings(offline=True, cache_path=tmp_path / "cache.sqlite"), output_dir=None)
    metrics = evaluate_result(result, truth)
    assert metrics.precision == metrics.recall == metrics.f1 == metrics.grounding_rate == 1
    assert metrics.decoy_false_positives == 0
    result.flags.append(result.flags[0].model_copy())
    duplicate = evaluate_result(result, truth)
    assert duplicate.true_positives == 8 and duplicate.false_positives == 1
    assert duplicate.recall == 1
    wrong = result.flags[0].model_copy(deep=True)
    wrong.fact_b.quote = "An unrelated synthetic quote."
    assert not any(matches(wrong, item) for item in truth.contradictions)
    # A compatible pair is a decoy false positive even if misclassified as another type.
    decoy = truth.decoys[0]
    decoy_flag = result.flags[0].model_copy(deep=True)
    decoy_flag.fact_a = next(f for f in result.facts if f.statement_id == decoy.statement_a and f.quote == decoy.quote_a)
    decoy_flag.fact_b = next(f for f in result.facts if f.statement_id == decoy.statement_b and f.quote == decoy.quote_b)
    decoy_flag.type = "attribute"
    result.flags.append(decoy_flag)
    final_metrics = evaluate_result(result, truth)
    assert final_metrics.decoy_false_positives == 1
    display = decoy_rows(final_metrics)
    assert display[0]["Flagged? (should be No)"] == "✗ False positive"
    assert display[1]["Flagged? (should be No)"] == "✓ Correctly ignored"
    assert all("flagged" not in row for row in display)
    assert final_metrics.decoys[0]["flagged"] is True


def test_baselines(tmp_path):
    case = load_case(ROOT / "data/cases/harbor_street/case.json")
    for mode, calls in (("rules_only", 4), ("llm_only", 217)):
        result = run_pipeline(case, Settings(offline=True, cache_path=tmp_path / "cache.sqlite"), mode, output_dir=None)
        assert len(result.flags) == 8
        assert result.llm_calls["golden"] == calls


def test_shared_ablation_uses_each_baseline(tmp_path, monkeypatch):
    import src.evaluate as evaluation
    folder = ROOT / "data/cases/harbor_street"
    case = load_case(folder / "case.json")
    truth = GroundTruth.model_validate_json((folder / "ground_truth.json").read_text())
    calls = []
    original = evaluation.run_pipeline
    def tracked(case, settings, mode, output_dir):
        assert output_dir is None
        calls.append(mode)
        result = original(case, settings, mode, output_dir=None)
        # Different predictions must produce different table metrics, not copied hybrid scores.
        if mode == "llm_only":
            result.flags = result.flags[:4]
        return result
    monkeypatch.setattr(evaluation, "run_pipeline", tracked)
    metrics = evaluate_modes(case, truth, Settings(offline=True, cache_path=tmp_path / "cache.sqlite"))
    assert calls == ["llm_only", "rules_only", "hybrid"]
    assert metrics["llm_only"].recall == .5
    assert metrics["rules_only"].recall == metrics["hybrid"].recall == 1
