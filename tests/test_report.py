"""Neutral report framing, exact source evidence and safe reviewer-note rendering."""
from src.config import ROOT, Settings, DISCLAIMER
from src.pipeline import load_case, run_pipeline
from src.report import markdown_report, html_report
from html import escape
import re


def test_report_content_and_escaping(tmp_path):
    result = run_pipeline(load_case(ROOT / "data/cases/harbor_street/case.json"),
                          Settings(offline=True, cache_path=tmp_path / "cache.sqlite"), output_dir=None)
    result.flags[0].reviewer_note = '<script>alert("synthetic")</script>'
    result.flags[0].review_status = "follow_up"
    md, html = markdown_report(result), html_report(result)
    assert DISCLAIMER in md and DISCLAIMER in html
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert "<script>" not in md
    assert "follow_up" in html and "Possible innocent explanations" in md
    assert all(flag.rule_triggered in html for flag in result.flags)
    assert "datetime.datetime" not in html and "datetime.datetime" not in md
    assert "2 people (exact)" in html
    assert "10:20 PM (exact)" in html
    assert all("possible inconsistency, needs human review" not in f.judge_explanation.lower() for f in result.flags)
    assert {f.confidence for f in result.flags} == {.60, .85}
    headings = re.findall(r"<h2>(.*?)</h2>", html)
    for number, (flag, heading) in enumerate(zip(result.flags, headings), 1):
        expected = f"Flag {number}: {flag.type.value.title()} conflict ({flag.fact_a.speaker} vs {flag.fact_b.speaker})"
        assert heading == escape(expected)
        assert flag.id not in heading
        assert f'<small>ID: {flag.id}</small>' in html
        assert f'<small style="color: #808080;">ID: {flag.id}</small>' in md
    assert len(headings) == len(result.flags)
    assert "## Flag 1:" in md
    # HTML metadata is enabled in the preview, so all dynamic text must stay escaped.
    result.flags[0].id = '<img src="synthetic" onerror="alert(1)">'
    result.flags[0].fact_a.speaker = "<script>synthetic</script>"
    result.flags[0].fact_a.statement_id = "<script>synthetic</script>"
    for exported in (markdown_report(result), html_report(result)):
        assert "<script>" not in exported and "<img " not in exported
