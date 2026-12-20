"""Paired source evidence and transparent comparison details."""
import streamlit as st
from src.models import Case, Contradiction
from app.components.highlight import highlight
from src.formatting import normalized_values, flag_summary


def render_comparison(flag: Contradiction, case: Case) -> None:
    """Render verified source spans side by side with normalized values."""
    statements = {s.id: s for s in case.statements}
    for column, fact, value in zip(st.columns(2), (flag.fact_a, flag.fact_b), normalized_values(flag)):
        with column:
            statement = statements[fact.statement_id]
            st.subheader(f"{statement.id} · {statement.speaker}")
            st.caption(statement.role)
            st.markdown(highlight(statement.text, [fact]), unsafe_allow_html=True)
            st.caption("Normalized value")
            st.text(value)
    st.caption(f"Rule: {flag.rule_triggered} · Judge: {flag.judge_verdict}")
    st.write(flag_summary(flag.judge_explanation))
    st.markdown("**Possible innocent explanations**")
    for explanation in flag.possible_innocent_explanations:
        st.write("• " + explanation)
    st.progress(flag.confidence, text=f"Review confidence {flag.confidence:.0%} · possible inconsistency, needs human review")
