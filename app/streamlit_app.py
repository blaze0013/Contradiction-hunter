"""Streamlit review interface for fictional statement consistency checks."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st
from src.config import ROOT, DISCLAIMER, get_settings
from src.pipeline import load_case, run_pipeline
from src.llm_client import LLMError
from src.diagnostics import report_error
from src.models import GroundTruth
from src.storage import apply_reviews, save_review, Review
from src.evaluate import evaluate_result
from src.report import markdown_report, html_report
from src.formatting import flag_summary, format_result
from app.components.highlight import highlight, highlight_legend
from app.components.side_by_side import render_comparison
from app.components.timeline import render_timeline
from app.components.evaluation import decoy_rows, render_ablation


def main() -> None:
    """Display case analysis, grounded evidence and persistent human review."""
    st.set_page_config(page_title="Contradiction Hunter", page_icon="🔎", layout="wide")
    st.markdown("<style>" + (ROOT / "app/components/styles.css").read_text(encoding="utf-8") + "</style>", unsafe_allow_html=True)
    st.title("Contradiction Hunter")
    st.caption("Cross-statement fact checking · Fictional case workspace")
    st.warning(DISCLAIMER)
    folders = sorted((ROOT / "data/cases").glob("*/case.json"))
    path = st.sidebar.selectbox("Case", folders, format_func=lambda p: p.parent.name.replace("_", " ").title())
    case = load_case(path)
    offline = st.sidebar.toggle("Offline demo mode", value=True, key="offline")
    try:
        settings = get_settings()
    except Exception as error:
        st.error(report_error(error))
        return
    settings.offline = offline
    settings.time_tolerance_minutes = st.sidebar.slider("Time tolerance (minutes)", 0, 60, 15)
    settings.quantity_tolerance = st.sidebar.slider("Approximate quantity tolerance (%)", 0, 50, 25) / 100
    signature = (str(path), offline, settings.time_tolerance_minutes, settings.quantity_tolerance)
    if st.sidebar.button("Run analysis", type="primary", key="run_analysis"):
        try:
            with st.status("Analyzing fictional statements", expanded=True) as status:
                result = run_pipeline(case, settings, progress=lambda stage: st.write(stage))
                st.session_state["result"] = result
                st.session_state["run_signature"] = signature
                st.session_state.pop("ablation_metrics", None)
                st.session_state.pop("ablation_error", None)
                if result.facts and not result.flags:
                    status.update(label="No inconsistencies flagged — review extracted facts", state="complete", expanded=False)
                else:
                    status.update(label="Analysis complete · human review required", state="complete", expanded=False)
        except Exception as error:
            st.error("Analysis could not finish. " + report_error(error, settings))
    if "result" not in st.session_state:
        st.info("Select Run analysis to explore the fictional Harbor Street case. Offline demo mode needs no API access.")
        st.write(case.summary)
        return
    if st.session_state.get("run_signature") != signature:
        st.info("Controls changed. Run analysis again to apply the new case or tolerances.")
        return
    result = apply_reviews(st.session_state["result"])
    for warning in result.warnings:
        st.caption(warning)
    if result.facts and not result.flags:
        st.warning("Extracted facts exist, but zero possible inconsistencies were flagged. Review extracted facts or check normalization and aliases.")
    types = st.sidebar.multiselect("Type", sorted({f.type.value for f in result.flags}))
    severities = st.sidebar.multiselect("Severity", ["high", "medium", "low"])
    threshold = st.sidebar.slider("Minimum review confidence", 0.0, 1.0, 0.0)
    statuses = st.sidebar.multiselect("Review status", ["pending", "confirmed", "dismissed", "follow_up"])
    visible = [f for f in result.flags if (not types or f.type.value in types)
               and (not severities or f.severity in severities) and f.confidence >= threshold
               and (not statuses or f.review_status in statuses)]
    overview, statements, flags, compare, timeline, report, evaluation = st.tabs(
        ["Overview", "Statements", "Flags", "Compare", "Timeline", "Report", "Evaluation"])
    with overview:
        st.header(case.title)
        st.write(case.summary)
        reviewed = sum(f.review_status != "pending" for f in result.flags)
        for column, label, value in zip(st.columns(4), ["Statements", "Grounded facts", "Possible inconsistencies", "Reviewed"],
                                       [len(case.statements), len(result.facts), len(result.flags), f"{reviewed / len(result.flags):.0%}" if result.flags else "0%"]):
            column.metric(label, value)
        st.write(" · ".join(f"{level.title()}: {sum(f.severity == level for f in result.flags)}" for level in ("high", "medium", "low")))
        st.caption("Review confidence prioritizes leads. It is not a probability of wrongdoing.")
    with statements:
        st.markdown(highlight_legend(), unsafe_allow_html=True)
        st.caption("Hover over a highlight for the extracted claim and normalized values. Overlapping claims share a tooltip; color follows the most specific claim type.")
        for statement in case.statements:
            st.subheader(f"{statement.id} · {statement.speaker}")
            st.caption(statement.role)
            st.markdown(highlight(statement.text, [f for f in result.facts if f.statement_id == statement.id]), unsafe_allow_html=True)
    with flags:
        st.subheader(f"{len(visible)} flags match your filters")
        if not visible:
            st.info("No flags match these filters.")
        for flag in visible:
            with st.container(border=True):
                st.markdown(f"**{flag.type.value.title()} · {flag.severity.upper()} · {flag.review_status}**")
                st.write(flag_summary(flag.judge_explanation))
                st.progress(flag.confidence, text=f"{flag.confidence:.0%} · possible inconsistency, needs human review")
    with compare:
        if visible:
            identifiers = [f.id for f in visible]
            if st.session_state.get("selected_flag") not in identifiers:
                st.session_state["selected_flag"] = identifiers[0]
            previous, following = st.columns(2)
            current = identifiers.index(st.session_state["selected_flag"])
            if previous.button("Previous flag", key="previous"):
                st.session_state["selected_flag"] = identifiers[(current - 1) % len(identifiers)]
            if following.button("Next flag", key="next"):
                st.session_state["selected_flag"] = identifiers[(current + 1) % len(identifiers)]
            selected = st.selectbox("Select flag", identifiers, key="selected_flag", format_func=lambda identifier: next(f"{f.type.value.title()} · {f.fact_a.statement_id} / {f.fact_b.statement_id} · {f.id}" for f in visible if f.id == identifier))
            flag = next(f for f in visible if f.id == selected)
            render_comparison(flag, case)
            st.caption("Confirm means retain this possible inconsistency for review; it does not establish wrongdoing.")
            note = st.text_area("Reviewer note", value=flag.reviewer_note, key=f"note_{selected}")
            for column, label, status_value in zip(st.columns(3), ["Confirm", "Dismiss", "Needs follow-up"], ["confirmed", "dismissed", "follow_up"]):
                if column.button(label, key=f"review_{status_value}"):
                    save_review(case.id, flag.id, Review(status=status_value, note=note))
                    st.rerun()
        else:
            st.info("No flags available for comparison.")
    with timeline:
        render_timeline(result)
    with report:
        st.subheader("Review report")
        st.caption(DISCLAIMER)
        json_column, markdown_column, html_column = st.columns(3)
        json_column.download_button("Download JSON", format_result(result).model_dump_json(indent=2), "contradiction_review.json", "application/json")
        markdown_column.download_button("Download Markdown", markdown_report(result), "contradiction_review.md", "text/markdown")
        html_column.download_button("Download HTML", html_report(result), "contradiction_review.html", "text/html")
        with st.expander("Report preview", expanded=True):
            st.markdown(markdown_report(result), unsafe_allow_html=True)
    with evaluation:
        truth_path = path.parent / "ground_truth.json"
        if truth_path.exists():
            truth = GroundTruth.model_validate_json(truth_path.read_text(encoding="utf-8"))
            metrics = evaluate_result(result, truth)
            st.caption(metrics.provenance)
            for column, label, value in zip(st.columns(4), ["Precision", "Recall", "F1", "Decoy false positives"],
                                           [f"{metrics.precision:.0%}", f"{metrics.recall:.0%}", f"{metrics.f1:.0%}", metrics.decoy_false_positives]):
                column.metric(label, value)
            st.dataframe(decoy_rows(metrics), hide_index=True, width="stretch")
            st.caption(f"Grounding: {metrics.grounding_rate:.0%} · Latency: {metrics.latency_seconds:.2f}s · Calls: {metrics.llm_calls}")
            render_ablation(result, truth, settings)
        else:
            st.info("No planted ground truth exists for this fictional case.")


if __name__ == "__main__":
    main()
