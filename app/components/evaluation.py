"""Readable decoy outcomes and session-cached baseline comparisons."""
import pandas as pd
import streamlit as st
from src.config import Settings
from src.evaluate import BASELINE_MODES, Metrics, evaluate_modes
from src.llm_client import LLMError
from src.diagnostics import report_error
from src.models import GroundTruth, RunResult


def decoy_rows(metrics: Metrics) -> list[dict[str, str]]:
    """Present explicit outcomes instead of boolean checkbox cells."""
    return [{"id": str(row["id"]), "description": str(row["description"]),
             "Flagged? (should be No)": "✗ False positive" if row["flagged"] else "✓ Correctly ignored"}
            for row in metrics.decoys]


def render_ablation(result: RunResult, truth: GroundTruth, settings: Settings) -> None:
    """Run offline baselines once per analysis; keep live all-pairs runs explicit."""
    st.subheader("Ablation comparison")
    if settings.offline:
        st.caption("Offline fixtures, not live model results")
    else:
        st.caption("Run ablation compares all cross-statement fact pairs in llm_only mode and may make additional API calls.")
    run = st.button("Run ablation", key="run_ablation")
    auto_run = settings.offline and "ablation_metrics" not in st.session_state and "ablation_error" not in st.session_state
    if run or auto_run:
        st.session_state.pop("ablation_metrics", None)
        st.session_state.pop("ablation_error", None)
        try:
            with st.spinner("Evaluating llm_only, rules_only and hybrid…"):
                st.session_state["ablation_metrics"] = evaluate_modes(result.case, truth, settings)
        except Exception as error:
            st.session_state["ablation_error"] = "Ablation could not finish. " + report_error(error, settings)
    if "ablation_error" in st.session_state:
        st.error(st.session_state["ablation_error"])
    table = st.session_state.get("ablation_metrics", {})
    rows = []
    for mode in BASELINE_MODES:
        metrics = table.get(mode)
        rows.append({"Mode": mode, "precision": metrics.precision if metrics else None,
                     "recall": metrics.recall if metrics else None,
                     "F1": metrics.f1 if metrics else None,
                     "decoy false positives": metrics.decoy_false_positives if metrics else None})
    st.dataframe(pd.DataFrame(rows).set_index("Mode"), width="stretch",
                 column_config={name: st.column_config.NumberColumn(name, format="%.2f")
                                for name in ("precision", "recall", "F1")})
    if table:
        for provenance in dict.fromkeys(metrics.provenance for metrics in table.values()):
            st.caption(provenance)
    elif "ablation_error" not in st.session_state:
        st.info("Select Run ablation to populate the baseline comparison.")
