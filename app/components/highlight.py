"""HTML-safe highlighting of verified source spans."""
from html import escape
from src.models import Fact
from src.formatting import format_normalized_value

FACT_TYPES = (("time", "Time"), ("place", "Place"), ("quantity", "Quantity"),
              ("attribute", "Attribute"), ("sequence-presence", "Sequence / presence"))


def fact_type(fact: Fact) -> str:
    """Choose the claim's main type rather than treating every timestamp as a time claim."""
    if fact.quantity:
        return "quantity"
    if fact.attributes:
        return "attribute"
    if fact.predicate.lower() in {"before", "after", "present", "presence"} or fact.polarity == "negated":
        return "sequence-presence"
    if fact.location and (not fact.time or fact.predicate.lower() in {"located", "parked", "was parked", "location", "was at", "is at"}):
        return "place"
    return "time" if fact.time else "sequence-presence"


def highlight_legend() -> str:
    """Return the same type colors used by verified source highlights."""
    return '<div class="fact-legend" aria-label="Fact type legend">' + " ".join(
        f'<mark class="fact-{kind}">{label}</mark>' for kind, label in FACT_TYPES) + '</div>'


def _tooltip(fact: Fact) -> str:
    values = [f"Fact: {fact.id}", f"Subject: {fact.subject}", f"Predicate: {fact.predicate}"]
    if fact.object:
        values.append(f"Object: {fact.object}")
    for kind, label, present in (("time", "Time", fact.time), ("location", "Place", fact.location),
                                 ("quantity", "Quantity", fact.quantity)):
        values.append(f"{label}: {format_normalized_value(fact, kind) if present else 'Not stated'}")
    values.append(f"Hedged: {'Yes' if fact.hedged else 'No'}")
    return "\n".join(values)


def highlight(text: str, facts: list[Fact]) -> str:
    """Escape all source text and highlight only offsets matching exact quotes."""
    valid = [fact for fact in facts if 0 <= fact.char_start < fact.char_end <= len(text)
             and text[fact.char_start:fact.char_end] == fact.quote]
    boundaries = sorted({0, len(text)} | {position for fact in valid for position in (fact.char_start, fact.char_end)})
    result = []
    priority = {kind: index for index, kind in enumerate(("quantity", "attribute", "sequence-presence", "place", "time"))}
    for start, end in zip(boundaries, boundaries[1:]):
        active = sorted((f for f in valid if f.char_start <= start and f.char_end >= end),
                        key=lambda f: (priority[fact_type(f)], f.id))
        content = escape(text[start:end])
        if active:
            tooltip = escape("\n\n".join(_tooltip(f) for f in active), quote=True).replace("\n", "&#10;")
            result.append(f'<mark class="fact-{fact_type(active[0])}" tabindex="0" title="{tooltip}" aria-label="{tooltip}">{content}</mark>')
        else:
            result.append(content)
    return '<div class="source-text">' + "".join(result) + "</div>"
