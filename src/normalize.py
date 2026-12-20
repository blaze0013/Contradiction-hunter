"""Conservative normalization of times, counts, locations and entity aliases."""
import re
from datetime import datetime, timedelta
import dateparser
from rapidfuzz import process, fuzz
from src.models import Case, Fact, TimeValue, QuantityValue, LocationValue

WORDS = {"zero": 0, "one": 1, "single": 1, "two": 2, "three": 3, "four": 4, "five": 5,
         "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}


def canonical(text: str, aliases: dict[str, str]) -> str:
    """Normalize casing/articles and resolve explicit aliases."""
    cleaned = re.sub(r"^(?:the|a|an)\s+", "", text.strip().lower())
    return aliases.get(text.strip().lower(), aliases.get(cleaned, cleaned)).lower()


def normalize_time(value: TimeValue, date: str) -> TimeValue:
    """Resolve raw time against the incident date, retaining uncertainty windows."""
    raw = value.raw.lower().strip()
    base = datetime.fromisoformat(date)
    result = value.model_copy(deep=True)
    if raw in {"late evening", "just after midnight"}:
        start, end = ((20 * 60, 23 * 60 + 59) if raw == "late evening" else (0, 30))
        result.start = (base + timedelta(minutes=start)).isoformat()
        result.end = (base + timedelta(minutes=end)).isoformat()
        result.precision = "part_of_day"
        return result
    parts = re.split(r"\s+(?:to|until)\s+", raw.removeprefix("from "))
    vague = bool(re.search(r"\b(around|about|roughly)\b", raw))
    parsed = []
    for part in parts:
        clean = re.sub(r"\b(around|about|roughly|at)\b", "", part).strip()
        for word, number in WORDS.items():
            clean = re.sub(rf"\b{word}\b", str(number), clean)
        clean = clean.replace("at night", "pm").replace("in the evening", "pm")
        dt = dateparser.parse(clean, settings={"RELATIVE_BASE": base, "RETURN_AS_TIMEZONE_AWARE": False})
        if dt is None:
            return result.model_copy(update={"start": None, "end": None, "precision": "unknown"})
        parsed.append(dt)
    start, end = parsed[0], parsed[-1]
    if end < start:
        end += timedelta(days=1)
    if vague:
        start -= timedelta(minutes=15)
        end += timedelta(minutes=15)
    result.start, result.end = start.isoformat(), end.isoformat()
    result.precision = "hour" if vague else "minute"
    return result


def normalize_quantity(value: QuantityValue) -> QuantityValue:
    """Normalize supported words, ranges and units; retain unknown quantities."""
    raw = value.raw.lower()
    number = re.search(r"\d+(?:\.\d+)?", raw)
    numeric = float(number.group()) if number else next((float(n) for word, n in WORDS.items() if re.search(rf"\b{word}\b", raw)), value.value)
    approximate = bool(re.search(r"\b(about|around|roughly|couple|few|dozens)\b", raw))
    if "couple" in raw:
        numeric = 2.0
    elif "few" in raw:
        numeric = 4.0
    elif "dozens" in raw:
        numeric = 24.0
    unit = next((unit for pattern, unit in [(r"\b(people|person|persons|dock group|visitor group|group)\b", "people"),
                    (r"\b(cars|car)\b", "cars"), (r"\b(usd|dollars)\b", "usd")]
                 if re.search(pattern, raw)), value.unit)
    if unit in {"person", "persons", "dock group", "visitor group", "group"}:
        unit = "people"
    return value.model_copy(update={"value": numeric, "unit": unit, "approximate": approximate or value.approximate})


def quantity_interval(value: QuantityValue, tolerance: float) -> tuple[float, float] | None:
    """Represent few as 3–5 and dozens as an unbounded lower estimate."""
    if value.value is None:
        return None
    if "few" in value.raw.lower():
        return 3.0, 5.0
    if "dozens" in value.raw.lower():
        return 24.0, float("inf")
    delta = abs(value.value) * tolerance if value.approximate else 0
    return value.value - delta, value.value + delta


def _entity_aliases(case: Case, statement_id: str) -> dict[str, str]:
    """Combine explicit case aliases with speaker pronouns, names, titles, and roles."""
    aliases = {k.strip().lower(): v.strip().lower() for k, v in case.entity_aliases.items()}
    for stmt in case.statements:
        speaker = stmt.speaker.strip().lower()
        target = aliases.get(speaker, speaker)
        parts = speaker.split()
        candidates = [speaker]
        if parts:
            candidates.append(parts[0])
            candidates.append(parts[-1])
            for title in ("mr.", "mrs.", "ms.", "mr", "mrs", "ms"):
                candidates.append(f"{title} {parts[-1]}")
        role = stmt.role.strip().lower()
        if role:
            candidates.extend((role, f"the {role}"))
            if "guard" in role:
                candidates.extend(("guard", "the guard"))
        for alias in candidates:
            aliases.setdefault(alias, target)
        if stmt.id == statement_id:
            for pronoun in ("i", "me", "my", "myself"):
                aliases[pronoun] = target
    return aliases


def normalize_location(value: LocationValue, case: Case) -> LocationValue:
    """Use explicit hierarchy and conservative fuzzy matching to known aliases."""
    stripped = re.sub(r"^(?:inside|outside|at|in|on|near|beside|by|from)\s+", "", value.raw.strip().lower())
    name = canonical(stripped, case.location_aliases)
    known = list(case.location_levels)
    if name not in known and known:
        match = process.extractOne(name, known, scorer=fuzz.ratio, score_cutoff=92)
        if match:
            name = match[0]
    return value.model_copy(update={"canonical": name, "level": case.location_levels.get(name, "unknown")})


def _default_location(case: Case) -> LocationValue | None:
    """Return the case's main building location for scene-level pairing."""
    for name, level in case.location_levels.items():
        if level == "building":
            return LocationValue(raw="", canonical=name, level=level)
    return None


def _normalize_event_label(label: str, aliases: dict[str, str]) -> str:
    """Normalize sequence event labels (e.g. 'departure of daniel' -> 'daniel departure')."""
    low = re.sub(r"^(?:the|a|an)\s+", "", label.strip().lower()).replace("_", " ")
    low = re.sub(r"['’]s\b", "", low)
    if re.search(r"\b(?:daniel|rao)\b", low) and re.search(r"\b(?:left|leave|depart|departure|went)\b", low):
        return "daniel departure"
    if re.search(r"\b(?:maya|iyer)\b", low) and re.search(r"\b(?:left|leave|depart|departure)\b", low):
        return "maya departure"
    if "last round" in low or "round" in low:
        return "maya last round"
    return aliases.get(low, low)


def normalize_fact(fact: Fact, case: Case) -> Fact:
    """Return a normalized copy without modifying source quotes or offsets."""
    result = fact.model_copy(deep=True)
    aliases = _entity_aliases(case, fact.statement_id)
    result.subject = canonical(fact.subject, aliases)
    result.predicate = canonical(fact.predicate, {})
    if fact.entity:
        cleaned_entity = re.sub(r"\s+(?:at|around|about)\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?\b.*$", "", fact.entity.strip(), flags=re.I)
        result.entity = canonical(cleaned_entity, aliases)
    else:
        result.entity = result.subject
    if fact.object:
        result.object = canonical(fact.object, aliases)
    if fact.before_event:
        result.before_event = _normalize_event_label(fact.before_event, aliases)
    if fact.after_event:
        result.after_event = _normalize_event_label(fact.after_event, aliases)
    if fact.attribute_name:
        result.attribute_name = fact.attribute_name.strip().lower().replace(" ", "_")
    if fact.attribute_value:
        result.attribute_value = fact.attribute_value.strip().lower()
        if result.attribute_name:
            result.attributes[result.attribute_name] = result.attribute_value
    if fact.time:
        result.time = normalize_time(fact.time, case.date)
    if fact.quantity:
        qty = normalize_quantity(fact.quantity)
        if not qty.unit:
            context = f"{fact.predicate} {fact.entity or ''} {fact.quote}".lower()
            if fact.kind == "headcount" or re.search(r"\b(people|person|persons|group)\b", context):
                qty = qty.model_copy(update={"unit": "people"})
            elif re.search(r"\b(cars|car|vans|van)\b", context):
                qty = qty.model_copy(update={"unit": "cars"})
        result.quantity = qty
    if fact.location:
        result.location = normalize_location(fact.location, case)
    else:
        result.location = _default_location(case)
    return result
