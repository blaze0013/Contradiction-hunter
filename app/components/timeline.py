"""Readable speaker lanes, grounded tooltips and selectable conflict connectors."""
from datetime import datetime, timedelta
from html import escape
from textwrap import wrap
import plotly.graph_objects as go
from src.models import Fact, RunResult
from src.comparators.common import window
from src.formatting import format_time

TEAL = "#6bd4c4"
RED = "#f78383"


def _fact_type(fact: Fact, flagged_types: dict[str, set[str]]) -> str:
    if fact.id in flagged_types:
        return ", ".join(sorted(flagged_types[fact.id])).title()
    if fact.quantity:
        return "Quantity"
    if fact.attributes:
        return "Attribute"
    if fact.predicate == "present":
        return "Presence"
    return "Location" if fact.location else "Time"


def _positions(facts: list[Fact], speakers: list[str]) -> dict[str, float]:
    """Separate nearby facts vertically without changing their stated times."""
    positions = {}
    for lane, speaker in enumerate(speakers):
        occupied: list[list[tuple[datetime, datetime]]] = []
        timed = sorted((f for f in facts if f.speaker == speaker and window(f)),
                       key=lambda f: (window(f)[0], f.id))
        for fact in timed:
            start, end = window(fact)
            padded = (start - timedelta(minutes=8), end + timedelta(minutes=8))
            slot = next((i for i, spans in enumerate(occupied)
                         if all(padded[1] < a or padded[0] > b for a, b in spans)), len(occupied))
            if slot == len(occupied):
                occupied.append([])
            occupied[slot].append(padded)
            offset = 0 if slot == 0 else ((slot + 1) // 2) * .22 * (1 if slot % 2 else -1)
            positions[fact.id] = lane * 2 + offset
    return positions


def _tooltip(fact: Fact, kind: str) -> list[str]:
    quote = "<br>".join(escape(line) for line in wrap(fact.quote, 72))
    return [escape(fact.speaker), quote, escape(format_time(fact.time, include_date=True)), escape(kind), escape(fact.subject)]


def timeline_figure(result: RunResult, selected_flag_id: str | None = None) -> go.Figure:
    """Keep labels in hover by default; select a flag to label its facts and isolate its link."""
    figure = go.Figure()
    speakers = list(dict.fromkeys(s.speaker for s in result.case.statements))
    positions = _positions(result.facts, speakers)
    flagged_types: dict[str, set[str]] = {}
    for flag in result.flags:
        for fact in (flag.fact_a, flag.fact_b):
            flagged_types.setdefault(fact.id, set()).add(flag.type.value)
    selected_facts = {fact.id for flag in result.flags if flag.id == selected_flag_id
                      for fact in (flag.fact_a, flag.fact_b)}
    origin = datetime.fromisoformat(result.case.date)
    centers = {f.id: window(f)[0] + (window(f)[1] - window(f)[0]) / 2
               for f in result.facts if f.id in positions}
    for flag in result.flags:
        a, b = flag.fact_a.id, flag.fact_b.id
        if a not in centers or b not in centers:
            continue
        if selected_flag_id is not None and flag.id != selected_flag_id:
            continue
        figure.add_trace(go.Scatter(
            x=[centers[a], centers[b]], y=[positions[a], positions[b]],
            mode="lines", line={"color": RED, "width": 1.5 if selected_flag_id else .8, "shape": "linear"},
            opacity=1 if selected_flag_id else .55, showlegend=False,
            name=f"{flag.type.value.title()} · {flag.id}",
            meta={"kind": "connector", "flag_id": flag.id},
            hovertemplate=escape(flag.type.value.title()) + " · possible inconsistency, needs human review<extra></extra>"))
    for fact in result.facts:
        if fact.id not in positions:
            continue
        start, end = window(fact)
        flagged = fact.id in flagged_types
        color = RED if flagged else TEAL
        y = positions[fact.id]
        tooltip = _tooltip(fact, _fact_type(fact, flagged_types))
        hover = ("<b>Fact:</b> %{customdata[4]}<br><b>Speaker:</b> %{customdata[0]}<br><b>Quote:</b> %{customdata[1]}"
                 "<br><b>Normalized time:</b> %{customdata[2]}<br><b>Fact type:</b> %{customdata[3]}<extra></extra>")
        if start != end:
            uncertain = fact.time.precision in {"hour", "part_of_day", "day"}
            figure.add_trace(go.Scatter(x=[start, end], y=[y, y], mode="lines",
                line={"color": color, "width": 12 if uncertain else 3}, opacity=.35 if uncertain else .8,
                customdata=[tooltip, tooltip], hovertemplate=hover, showlegend=False,
                meta={"kind": "uncertainty_window" if uncertain else "duration", "fact_id": fact.id}))
        label = fact.subject if len(fact.subject) <= 24 else fact.subject[:21] + "…"
        show_label = fact.id in selected_facts
        figure.add_trace(go.Scatter(x=[centers[fact.id]], y=[y],
            mode="markers+text" if show_label else "markers", marker={"size": 9, "color": color},
            text=[escape(label)] if show_label else None, textposition="top center", textfont={"size": 10, "color": color},
            customdata=[tooltip], hovertemplate=hover, showlegend=False, cliponaxis=False,
            meta={"kind": "fact", "fact_id": fact.id}, name=fact.id))
    for name, color, mode in (("Stated fact", TEAL, "markers"), ("In a flag", RED, "markers"),
                               ("Uncertainty window", "#bac9dc", "lines")):
        figure.add_trace(go.Scatter(x=[None], y=[None], mode=mode, name=name,
            marker={"size": 9, "color": color}, line={"width": 12, "color": color},
            opacity=.4 if mode == "lines" else 1, hoverinfo="skip", meta={"kind": "legend"}))
    figure.update_layout(template="plotly_dark", height=max(560, len(speakers) * 130),
        title=f"Night of {origin.day} {origin:%b %Y} (fictional)",
        margin={"l": 30, "r": 50, "t": 100, "b": 60}, hovermode="closest",
        legend={"orientation": "h", "y": 1.12, "x": 0, "itemclick": False, "itemdoubleclick": False},
        xaxis={"title": "Incident time · local to the fictional case", "tickformat": "%I:%M %p"},
        yaxis={"title": None, "tickmode": "array", "tickvals": [i * 2 for i in range(len(speakers))],
               "ticktext": speakers, "range": [-.8, max(1, len(speakers) - 1) * 2 + .9]},
        uirevision=result.case.id)
    return figure


def render_timeline(result: RunResult) -> None:
    """Render a flag selector and explain flags that cannot have a timed connector."""
    import streamlit as st
    options = [None] + [flag.id for flag in result.flags]
    labels = {flag.id: f"{flag.type.value.title()} · {flag.fact_a.statement_id} / {flag.fact_b.statement_id} · {flag.id}"
              for flag in result.flags}
    if st.session_state.get("timeline_flag") not in options:
        st.session_state["timeline_flag"] = None
    selected = st.selectbox("Highlight flag connector", options, key="timeline_flag",
                            format_func=lambda value: "All flags" if value is None else labels[value])
    st.plotly_chart(timeline_figure(result, selected), width="stretch")
    if selected:
        flag = next(f for f in result.flags if f.id == selected)
        if not window(flag.fact_a) or not window(flag.fact_b):
            st.info("This flag has no connector because one or both facts lack a normalized time. See Compare for its evidence.")
    st.caption("Red facts belong to a possible inconsistency, needs human review. "
               "Hover for fact labels; select a flag to show its labels and connector only. "
               "Connectors are visual links, not event paths. Nearby facts are separated within speaker lanes; "
               "facts with unknown times are omitted.")
