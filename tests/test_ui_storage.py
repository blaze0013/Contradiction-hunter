"""Review persistence, escaped highlighting and Streamlit interaction smoke test."""
from src.config import ROOT, Settings
from src.storage import Review, save_review, apply_reviews, reset_reviews
from src.pipeline import load_case, run_pipeline
from app.components.highlight import highlight
from tests.test_comparators import fact


def test_highlight_escapes_and_checks_offsets():
    text = '<script>alert("synthetic")</script>'
    f = fact(quote=text, char_start=0, char_end=len(text))
    rendered = highlight(text, [f])
    assert "<script>" not in rendered and "&lt;script&gt;" in rendered
    assert "<mark " in rendered
    f.char_end -= 1
    assert "<mark " not in highlight(text, [f])


def test_review_persistence(tmp_path):
    case = load_case(ROOT / "data/cases/harbor_street/case.json")
    result = run_pipeline(case, Settings(offline=True, cache_path=tmp_path / "cache.sqlite"), output_dir=None)
    flag = result.flags[0]
    path = tmp_path / "reviews.sqlite"
    save_review(case.id, flag.id, Review(status="follow_up", note="Check the fictional clock."), path)
    loaded = apply_reviews(result, path)
    assert loaded.flags[0].review_status == "follow_up"
    assert loaded.flags[0].reviewer_note == "Check the fictional clock."
    assert result.flags[0].review_status == "pending"
    save_review("another_fictional_case", flag.id, Review(status="dismissed"), path)
    reset_reviews(case.id, path)
    reset = apply_reviews(result, path)
    assert all(f.review_status == "pending" for f in reset.flags)
    assert reset.flags[0].reviewer_note == "Check the fictional clock."
    other = result.model_copy(deep=True)
    other.case.id = "another_fictional_case"
    assert apply_reviews(other, path).flags[0].review_status == "dismissed"


def test_streamlit_offline_analysis(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest
    import src.storage as storage
    import app.components.evaluation as evaluation_ui
    original_ablation = evaluation_ui.evaluate_modes
    ablation_calls = []
    def tracked_ablation(*args, **kwargs):
        ablation_calls.append(1)
        return original_ablation(*args, **kwargs)
    monkeypatch.setattr(evaluation_ui, "evaluate_modes", tracked_ablation)
    original_apply = storage.apply_reviews
    original_save = storage.save_review
    monkeypatch.setattr(storage, "apply_reviews", lambda result: original_apply(result, tmp_path / "reviews.sqlite"))
    monkeypatch.setattr(storage, "save_review", lambda case, flag, review: original_save(case, flag, review, tmp_path / "reviews.sqlite"))
    monkeypatch.setenv("CACHE_PATH", str(tmp_path / "llm.sqlite"))
    app = AppTest.from_file(str(ROOT / "app/streamlit_app.py"), default_timeout=30).run()
    assert not app.exception
    app.button(key="run_analysis").click().run()
    assert not app.exception
    assert len(app.tabs) == 7
    report_columns = app.tabs[5].get("column")
    assert len(report_columns) == 3
    assert all(len(column.get("download_button")) == 1 for column in report_columns)
    decoys, ablation = app.tabs[6].dataframe
    assert any(caption.value == "Offline fixtures, not live model results" for caption in app.tabs[6].caption)
    assert list(decoys.value["Flagged? (should be No)"]) == ["✓ Correctly ignored"] * 3
    assert list(ablation.value.index) == ["llm_only", "rules_only", "hybrid"]
    assert list(ablation.value.columns) == ["precision", "recall", "F1", "decoy false positives"]
    assert ablation.value["recall"].tolist() == [1., 1., 1.]
    assert app.selectbox(key="timeline_flag").value is None
    timed_flag = next(f for f in app.session_state["result"].flags if f.type == "time")
    app.selectbox(key="timeline_flag").select(timed_flag.id).run()
    assert not app.exception
    assert app.selectbox(key="timeline_flag").value == timed_flag.id
    sequence = next(f for f in app.session_state["result"].flags if f.type == "sequence")
    app.selectbox(key="timeline_flag").select(sequence.id).run()
    assert any("no connector" in message.value for message in app.info)
    app.selectbox(key="timeline_flag").select(None).run()
    assert not app.exception
    app.button(key="review_follow_up").click().run()
    assert not app.exception
    assert any(f.review_status == "follow_up" for f in original_apply(app.session_state["result"], tmp_path / "reviews.sqlite").flags)
    app.button(key="next").click().run()
    assert not app.exception
    assert len(ablation_calls) == 1  # Reviews and selection changes reuse the completed table.
