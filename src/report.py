"""Export neutral review reports with evidence and persisted reviewer notes."""
import argparse
import re
from pathlib import Path
from html import escape
from jinja2 import Environment, BaseLoader
from src.config import DISCLAIMER
from src.models import RunResult, Contradiction
from src.storage import apply_reviews
from src.formatting import format_result


def _md(text: str) -> str:
    return re.sub(r"([\\`*_{}\[\]()#+.!|>~-])", r"\\\1", escape(text)).replace("\n", " ")


def flag_heading(flag: Contradiction, number: int) -> str:
    """Name a report flag by its numbered type and the two fictional speakers."""
    return f"Flag {number}: {flag.type.value.title()} conflict ({flag.fact_a.speaker} vs {flag.fact_b.speaker})"


def markdown_report(result: RunResult) -> str:
    """Render a Markdown report; reviewer confirmation never establishes wrongdoing."""
    result = format_result(result)
    lines = [f"# {_md(result.case.title)}", "", DISCLAIMER, "", _md(result.case.summary), "",
             f"Mode: {result.mode}. Facts: {len(result.facts)}. Possible inconsistencies: {len(result.flags)}.", "",
             "Review confirmation means retaining a lead for follow-up, not establishing wrongdoing.", ""]
    for warning in result.warnings:
        lines.extend([_md(warning), ""])
    for number, flag in enumerate(result.flags, 1):
        lines.extend([f"## {_md(flag_heading(flag, number))}", "",
            f'<small style="color: #808080;">ID: {escape(flag.id)}</small>', "",
            f"Severity: {flag.severity}; status: {flag.review_status}.", "",
            f"Review confidence: {flag.confidence:.0%} — possible inconsistency, needs human review.", "",
            f"**{_md(flag.fact_a.speaker)} ({_md(flag.fact_a.statement_id)})**", f"> {_md(flag.fact_a.quote)}", "",
            f"**{_md(flag.fact_b.speaker)} ({_md(flag.fact_b.statement_id)})**", f"> {_md(flag.fact_b.quote)}", "",
            f"Rule: {_md(flag.rule_triggered)}", "", f"Normalized A: {_md(flag.normalized_a)}", "",
            f"Normalized B: {_md(flag.normalized_b)}", "", _md(flag.judge_explanation), "",
            "Possible innocent explanations: " + "; ".join(_md(x) for x in flag.possible_innocent_explanations), "",
            "Reviewer note: " + _md(flag.reviewer_note or "None recorded."), ""])
    return "\n".join(lines)


HTML_TEMPLATE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{{ result.case.title }}</title>
<style>body{font:16px/1.6 system-ui;max-width:1100px;margin:3rem auto;padding:0 1rem;color:#182231}
.banner{background:#fff0ca;padding:1rem;border-radius:8px}article{border:1px solid #b6c3d2;padding:1.5rem;margin:2rem 0;border-radius:10px}
.quotes{display:grid;grid-template-columns:1fr 1fr;gap:1rem}blockquote{background:#eef3f8;padding:1rem;margin:0;white-space:pre-wrap}
.flag-id{font-size:.8rem;color:#808080}
dt{font-weight:700}dd{overflow-wrap:anywhere}@media(max-width:650px){.quotes{grid-template-columns:1fr}}</style></head><body>
<h1>{{ result.case.title }}</h1><p class="banner">{{ disclaimer }}</p><p>{{ result.case.summary }}</p>
<p>Review confirmation retains a lead for follow-up; it does not establish wrongdoing.</p>
{% for warning in result.warnings %}<p>{{ warning }}</p>{% endfor %}
{% for flag in result.flags %}<article><h2>{{ flag_heading(flag, loop.index) }}</h2>
<p class="flag-id"><small>ID: {{ flag.id }}</small></p><p>Severity: {{ flag.severity }}</p>
<p>Review confidence: {{ '%.0f'|format(flag.confidence * 100) }}% — possible inconsistency, needs human review.</p><div class="quotes">
{% for fact in [flag.fact_a,flag.fact_b] %}<section><h3>{{ fact.speaker }} ({{ fact.statement_id }})</h3><blockquote>{{ fact.quote }}</blockquote></section>{% endfor %}</div>
<dl><dt>Rule</dt><dd>{{ flag.rule_triggered }}</dd><dt>Normalized A</dt><dd>{{ flag.normalized_a }}</dd><dt>Normalized B</dt><dd>{{ flag.normalized_b }}</dd></dl>
<p>{{ flag.judge_explanation }}</p><h3>Possible innocent explanations</h3><ul>{% for item in flag.possible_innocent_explanations %}<li>{{ item }}</li>{% endfor %}</ul>
<p>Review status: {{ flag.review_status }}</p><p>Reviewer note: {{ flag.reviewer_note or 'None recorded.' }}</p></article>{% endfor %}
<footer>{{ disclaimer }}</footer></body></html>"""


def html_report(result: RunResult) -> str:
    """Render an HTML report with automatic escaping for all dynamic content."""
    environment = Environment(loader=BaseLoader(), autoescape=True)
    return environment.from_string(HTML_TEMPLATE).render(result=format_result(result), disclaimer=DISCLAIMER, flag_heading=flag_heading)


def main() -> None:
    """Export a saved run, applying current reviewer decisions before rendering."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--output-dir", type=Path, default=Path("outputs/report"))
    args = parser.parse_args()
    result = format_result(apply_reviews(RunResult.model_validate_json(args.run.read_text(encoding="utf-8"))))
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for suffix, content in (("md", markdown_report(result)), ("html", html_report(result)), ("json", result.model_dump_json(indent=2))):
        (args.output_dir / f"review.{suffix}").write_text(content, encoding="utf-8")
    print(f"Saved Markdown, HTML and JSON reports to {args.output_dir}")


if __name__ == "__main__":
    main()
