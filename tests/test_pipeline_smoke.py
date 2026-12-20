"""Offline end-to-end checks without network or ground-truth access in the pipeline."""
from src.config import ROOT, Settings
from src.pipeline import run_pipeline, load_case
from src.llm_client import LLMClient


def test_offline_pipeline(tmp_path, monkeypatch):
    monkeypatch.setattr(LLMClient, "_request", lambda *args: (_ for _ in ()).throw(AssertionError("Network forbidden")))
    case = load_case(ROOT / "data/cases/harbor_street/case.json")
    result = run_pipeline(case, Settings(offline=True, cache_path=tmp_path / "cache.sqlite"), output_dir=tmp_path / "outputs")
    assert len(result.facts) == 25
    assert len(result.flags) == 8
    sources = {s.id: s.text for s in case.statements}
    assert all(sources[f.statement_id][f.char_start:f.char_end] == f.quote for f in result.facts)
    assert result.llm_calls["fresh"] == 0
    assert {flag.confidence for flag in result.flags} == {.60, .85}
    assert all(flag.review_status == "pending" for flag in result.flags)
    assert (tmp_path / "outputs/latest_hybrid.json").exists()


def test_ui_warns_when_facts_exist_but_zero_flags(monkeypatch):
    from streamlit.testing.v1 import AppTest
    import src.pipeline as pipeline

    case = load_case(ROOT / "data/cases/harbor_street/case.json")
    result = run_pipeline(case, Settings(offline=True), output_dir=None)
    zero_flag_result = result.model_copy(update={"flags": []})
    monkeypatch.setattr(pipeline, "run_pipeline", lambda *args, **kwargs: zero_flag_result)

    app = AppTest.from_file(str(ROOT / "app/streamlit_app.py"), default_timeout=30).run()
    app.button(key="run_analysis").click().run()
    assert not app.exception
    assert any("zero possible inconsistencies" in w.value.lower() for w in app.warning)
