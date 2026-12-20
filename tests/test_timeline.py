"""Timeline evidence, legend, time placement and connector selection regressions."""
import pytest
from html import unescape
from src.config import ROOT, Settings
from src.pipeline import load_case, run_pipeline
from src.comparators.common import window
from app.components.timeline import timeline_figure, RED, TEAL


@pytest.fixture
def result(tmp_path):
    return run_pipeline(load_case(ROOT / "data/cases/harbor_street/case.json"),
                        Settings(offline=True, cache_path=tmp_path / "cache.sqlite"), output_dir=None)


def test_timeline_hover_labels_and_legend(result):
    figure = timeline_figure(result)
    assert figure.layout.title.text == "Night of 16 Dec 2026 (fictional)"
    assert [t.name for t in figure.data if t.meta["kind"] == "legend"] == ["Stated fact", "In a flag", "Uncertainty window"]
    facts = {f.id: f for f in result.facts}
    flagged = {f.id for flag in result.flags for f in (flag.fact_a, flag.fact_b)}
    markers = [t for t in figure.data if t.meta["kind"] == "fact"]
    assert len(markers) == sum(window(f) is not None for f in result.facts)
    for trace in markers:
        fact = facts[trace.meta["fact_id"]]
        assert trace.customdata[0][0] == fact.speaker
        assert "datetime.datetime" not in trace.customdata[0][2]
        assert all(field in trace.hovertemplate for field in ("Speaker", "Quote", "Normalized time", "Fact type"))
        assert trace.marker.color == (RED if fact.id in flagged else TEAL)
        assert not trace.text and trace.mode == "markers"
        assert unescape(trace.customdata[0][4]) == fact.subject
        assert "%{customdata[4]}" in trace.hovertemplate
        start, end = window(fact)
        assert start <= trace.x[0] <= end
    assert any(t.meta["kind"] == "uncertainty_window" for t in figure.data)


def test_selector_only_labels_and_connects_selected_flag(result):
    all_flags = timeline_figure(result)
    connections = [t for t in all_flags.data if t.meta["kind"] == "connector"]
    assert len(connections) == 7  # Sequence claims have no absolute time.
    selected_id = connections[0].meta["flag_id"]
    selected = timeline_figure(result, selected_id)
    links = [t for t in selected.data if t.meta["kind"] == "connector"]
    assert len(links) == 1 and links[0].meta["flag_id"] == selected_id
    assert links[0].opacity == 1 and links[0].line.width <= 1.5
    assert list(links[0].x) == list(connections[0].x)
    flag = next(f for f in result.flags if f.id == selected_id)
    labelled = {t.meta["fact_id"] for t in selected.data if t.meta["kind"] == "fact" and t.text}
    assert labelled == {flag.fact_a.id, flag.fact_b.id}
    assert [t.meta["fact_id"] for t in selected.data if t.meta["kind"] == "fact"] == [t.meta["fact_id"] for t in all_flags.data if t.meta["kind"] == "fact"]
    sequence = next(f for f in result.flags if f.type == "sequence")
    assert not any(t.meta["kind"] == "connector" for t in timeline_figure(result, sequence.id).data)


def test_connectors_are_straight_between_fact_markers(result):
    figure = timeline_figure(result)
    markers = {t.meta["fact_id"]: (t.x[0], t.y[0]) for t in figure.data if t.meta["kind"] == "fact"}
    flags = {f.id: f for f in result.flags}
    for trace in figure.data:
        if trace.meta["kind"] == "connector":
            flag = flags[trace.meta["flag_id"]]
            assert trace.line.shape == "linear"
            assert list(zip(trace.x, trace.y)) == [markers[flag.fact_a.id], markers[flag.fact_b.id]]


def test_empty_timeline_is_valid(result):
    result.facts = []
    result.flags = []
    assert len(timeline_figure(result).data) == 3
