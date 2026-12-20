"""Table-driven positive, negative, tolerance and decoy comparator checks."""
import pytest
from src.config import ROOT, Settings
from src.models import Case, Fact, TimeValue, QuantityValue, LocationValue
from src.normalize import normalize_fact, normalize_time, normalize_quantity
from src.comparators import time_cmp, quantity_cmp, location_cmp, attribute_cmp, presence_cmp, sequence_cmp
from src.candidates import candidate_pairs

CASE = Case.model_validate_json((ROOT / "data/cases/harbor_street/case.json").read_text())


def fact(sid="S1", **kwargs):
    defaults = dict(id=sid + "-F01", statement_id=sid, speaker="Fictional guard", subject="van", predicate="observed",
                    quote="Synthetic quote.", char_start=0, char_end=16)
    defaults.update(kwargs)
    return normalize_fact(Fact(**defaults), CASE)


@pytest.mark.parametrize("ta,tb,expected", [("around 9 PM", "9:10 PM", False), ("9 PM", "9:15 PM", False),
    ("9 PM", "9:16 PM", True), ("late evening", "10 PM", False), ("just after midnight", "12:15 AM", False),
    ("8:30 PM to 9:30 PM", "9 PM", False), ("unknown", "9 PM", False)])
def test_time(ta, tb, expected):
    a, b = fact(time=TimeValue(raw=ta)), fact("S2", time=TimeValue(raw=tb))
    assert bool(time_cmp.compare(a, b, Settings())) == expected


@pytest.mark.parametrize("qa,qb,expected", [("two people", "one person", True), ("a few people", "3 people", False),
    ("a few people", "5 people", False), ("a few people", "6 people", True), ("about 4 cars", "5 cars", False),
    ("about 4 cars", "6 cars", True), ("2 cars", "2 people", False), ("dozens of people", "30 people", False),
    ("dozens of people", "3 people", True)])
def test_quantity(qa, qb, expected):
    a, b = fact(quantity=QuantityValue(raw=qa)), fact("S2", quantity=QuantityValue(raw=qb))
    assert bool(quantity_cmp.compare(a, b, Settings())) == expected


@pytest.mark.parametrize("la,lb,expected", [("warehouse", "loading dock", False), ("warehouse", "depot", True),
    ("warehouse", "the warehouse", False), ("unknown place", "depot", False)])
def test_location(la, lb, expected):
    a, b = fact(location=LocationValue(raw=la), time=TimeValue(raw="9 PM")), fact("S2", location=LocationValue(raw=lb), time=TimeValue(raw="9 PM"))
    assert bool(location_cmp.compare(a, b, CASE)) == expected


@pytest.mark.parametrize("va,vb,expected", [("red", "blue", True), ("grey", "gray", False), ("scarlet", "red", False)])
def test_attributes(va, vb, expected):
    assert bool(attribute_cmp.compare(fact(attributes={"color": va}), fact("S2", attributes={"color": vb}))) == expected


@pytest.mark.parametrize("polarity,time,place,expected", [("negated", "9 PM", "warehouse", True),
    ("affirmed", "9 PM", "warehouse", False), ("negated", "10 PM", "warehouse", False),
    ("negated", "9 PM", "depot", False)])
def test_presence(polarity, time, place, expected):
    a = fact(time=TimeValue(raw="9 PM"), location=LocationValue(raw="warehouse"))
    b = fact("S2", polarity=polarity, time=TimeValue(raw=time), location=LocationValue(raw=place))
    assert bool(presence_cmp.compare(a, b)) == expected


@pytest.mark.parametrize("subject,predicate,obj,expected", [("departure", "before", "round", True),
    ("round", "before", "departure", False), ("round", "after", "departure", True),
    ("other event", "before", "round", False)])
def test_sequence(subject, predicate, obj, expected):
    a = fact(subject="round", predicate="before", object="departure")
    b = fact("S2", subject=subject, predicate=predicate, object=obj)
    assert bool(sequence_cmp.compare(a, b)) == expected
    if expected:
        assert candidate_pairs([a, b])


def test_unrelated_and_unknown_context():
    a, b = fact(time=TimeValue(raw="9 PM")), fact("S2", subject="other", time=TimeValue(raw="11 PM"))
    assert not time_cmp.compare(a, b, Settings())
    assert not candidate_pairs([a, b])
    assert not presence_cmp.compare(fact(), fact("S2", polarity="negated"))


def test_case_date_not_date_given():
    t = normalize_time(TimeValue(raw="around nine at night"), CASE.date)
    assert t.start == "2026-12-16T20:45:00"
    assert t.end == "2026-12-16T21:15:00"


def test_live_style_pronouns_aliases_and_event_matching():
    natural_case = Case.model_validate_json(
        (ROOT / "data/cases/harbor_street_natural/case.json").read_text(encoding="utf-8")
    )
    assert "—" in natural_case.title and "?" not in natural_case.title
    f_pronoun = normalize_fact(
        Fact(id="S1-F01", statement_id="S1", speaker="Maya Iyer", subject="I",
             predicate="did_routine_radio_check", time=TimeValue(raw="around 9 PM"),
             quote="Around 9 PM, I did the routine radio check.", char_start=0, char_end=42),
        natural_case,
    )
    f_alias = normalize_fact(
        Fact(id="S2-F01", statement_id="S2", speaker="Daniel Rao", subject="Ms. Iyer",
             predicate="routine_radio_check", time=TimeValue(raw="9:35 PM"),
             quote="The routine radio check was at 9:35 PM.", char_start=0, char_end=37),
        natural_case,
    )
    assert f_pronoun.subject == "maya iyer"
    assert f_alias.subject == "maya iyer"
    assert candidate_pairs([f_pronoun, f_alias])
    hyp = time_cmp.compare(f_pronoun, f_alias, Settings())
    assert hyp is not None and hyp.rule == "time_window_no_overlap"

    f_guard = normalize_fact(
        Fact(id="S1-F02", statement_id="S1", speaker="Maya Iyer", subject="the guard",
             predicate="noticed_parcel_trolley", location=LocationValue(raw="inside the warehouse"),
             time=TimeValue(raw="8:45 PM"), quote="At 8:45 PM, I noticed the parcel trolley inside the warehouse.",
             char_start=0, char_end=60),
        natural_case,
    )
    f_dock = normalize_fact(
        Fact(id="S2-F02", statement_id="S2", speaker="Daniel Rao", subject="daniel",
             predicate="saw_parcel_trolley", location=LocationValue(raw="loading dock"),
             time=TimeValue(raw="8:45 PM"), quote="At 8:45 PM, I saw the parcel trolley at the loading dock.",
             char_start=0, char_end=57),
        natural_case,
    )
    assert f_guard.subject == "maya iyer"
    assert f_guard.location and f_guard.location.canonical == "harbor street warehouse"
    assert candidate_pairs([f_guard, f_dock])


def test_new_schema_kind_entity_headcount_appearance_state_sequence():
    from src.extract import ground_claim
    from src.comparators import compare_pair
    from src.models import ExtractedClaim, Statement

    natural_case = Case.model_validate_json(
        (ROOT / "data/cases/harbor_street_natural/case.json").read_text(encoding="utf-8")
    )
    s1 = Statement(id="S1", speaker="Maya Iyer", role="security guard",
                   text="When I checked the dock at 9:10 PM, I counted two people. The visitor wore a red jacket. I finished my last round before Daniel left.")
    s2 = Statement(id="S2", speaker="Daniel Rao", role="night-shift supervisor",
                   text="At 9:10 PM, I could see just one person in the dock group. The person near the lamp had a dark jacket. Maya had not started her last round when I went.")

    hc1 = normalize_fact(ground_claim(ExtractedClaim(
        kind="headcount", entity="dock group", quantity_raw="two people", quantity_value=2, quantity_unit="people",
        time_raw="9:10 PM", location_raw="dock", quote="When I checked the dock at 9:10 PM, I counted two people.",
    ), s1, 1), natural_case)
    hc2 = normalize_fact(ground_claim(ExtractedClaim(
        kind="headcount", entity="dock group", quantity_raw="just one person", quantity_value=1, quantity_unit="people",
        time_raw="9:10 PM", location_raw="loading dock", quote="At 9:10 PM, I could see just one person in the dock group.",
    ), s2, 1), natural_case)
    assert candidate_pairs([hc1, hc2])
    assert any(h.rule == "quantity_intervals_disjoint" for h in compare_pair(hc1, hc2, natural_case, Settings()))

    ap1 = normalize_fact(ground_claim(ExtractedClaim(
        kind="appearance", entity="visitor", attribute_name="jacket_color", attribute_value="red",
        time_raw="9:10 PM", quote="The visitor wore a red jacket.",
    ), s1, 2), natural_case)
    ap2 = normalize_fact(ground_claim(ExtractedClaim(
        kind="appearance", entity="person near the lamp", attribute_name="jacket_color", attribute_value="dark",
        time_raw="9:10 PM", quote="The person near the lamp had a dark jacket.",
    ), s2, 2), natural_case)
    assert ap1.entity == "dock visitor" and ap2.entity == "dock visitor"
    assert candidate_pairs([ap1, ap2])
    assert any(h.rule == "attribute_values_differ" for h in compare_pair(ap1, ap2, natural_case, Settings()))

    sq1 = normalize_fact(ground_claim(ExtractedClaim(
        kind="sequence", entity="maya last round", before_event="maya last round", after_event="daniel departure",
        quote="I finished my last round before Daniel left.",
    ), s1, 3), natural_case)
    sq2 = normalize_fact(ground_claim(ExtractedClaim(
        kind="sequence", entity="daniel departure", before_event="daniel departure", after_event="maya last round",
        quote="Maya had not started her last round when I went.",
    ), s2, 3), natural_case)
    assert candidate_pairs([sq1, sq2])
    assert any(h.rule == "event_order_reversed" for h in compare_pair(sq1, sq2, natural_case, Settings()))


def test_live_style_g1_through_g8_and_decoys_d1_through_d3():
    from src.extract import ground_claim
    from src.comparators import compare_pair
    from src.models import ExtractedClaim, Statement

    case = Case.model_validate_json(
        (ROOT / "data/cases/harbor_street_natural/case.json").read_text(encoding="utf-8")
    )
    s1 = case.statements[0]
    s2 = case.statements[1]
    s3 = case.statements[2]
    s4 = case.statements[3]
    settings = Settings()

    def make(stmt: Statement, idx: int, **kwargs) -> Fact:
        return normalize_fact(ground_claim(ExtractedClaim(**kwargs), stmt, idx), case)

    # G1: departure(Maya at 10:30 PM) vs presence(Maya at 11 PM)
    g1a = make(s1, 1, kind="departure", entity="I", time_raw="10:30 PM",
               quote="I finally left for home at 10:30 PM and never went back that night.")
    g1b = make(s2, 1, kind="presence", entity="Maya", time_raw="11 PM",
               quote="I checked the camera again from home: Maya was still there at 11 PM, and I watched her final departure at 11:15 PM.")
    assert candidate_pairs([g1a, g1b])
    assert any(h.rule == "presence_after_departure" for h in compare_pair(g1a, g1b, case, settings))

    # G2: headcount(two people) vs headcount(just one person in dock group)
    g2a = make(s1, 2, kind="headcount", entity="people", quantity_raw="two people", quantity_value=2,
               quantity_unit="people", time_raw="9:10 PM", location_raw="dock",
               quote="When I checked the dock at 9:10 PM, I counted two people.")
    g2b = make(s2, 2, kind="headcount", entity="dock group", quantity_raw="just one person", quantity_value=1,
               quantity_unit="person", time_raw="9:10 PM", location_raw="loading dock",
               quote="At 9:10 PM, I could see just one person in the dock group.")
    assert candidate_pairs([g2a, g2b])
    assert any(h.rule == "quantity_intervals_disjoint" for h in compare_pair(g2a, g2b, case, settings))

    # G3: appearance(visitor red jacket) vs appearance(person near the lamp dark jacket)
    g3a = make(s1, 3, kind="appearance", entity="visitor", attribute_name="jacket_color", attribute_value="red",
               time_raw="9:10 PM", hedged=True,
               quote="I think the visitor beside the dock lamp at 9:10 PM wore a red jacket.")
    g3b = make(s2, 3, kind="appearance", entity="person near the lamp", attribute_name="jacket_color", attribute_value="dark",
               time_raw="9:10 PM", hedged=True,
               quote="The visitor beside the dock lamp at 9:10 PM had a dark jacket, I think.")
    assert candidate_pairs([g3a, g3b])
    assert any(h.rule == "attribute_values_differ" for h in compare_pair(g3a, g3b, case, settings))

    # G4: state(side gate locked) vs state(side gate open)
    g4a = make(s1, 4, kind="state", entity="side gate", attribute_name="gate_state", attribute_value="locked",
               time_raw="10:45 PM",
               quote="From home, I checked the remote camera at 10:45 PM and saw the side gate locked.")
    g4b = make(s3, 4, kind="state", entity="the side gate", attribute_name="gate_state", attribute_value="open",
               time_raw="10:45 PM",
               quote="When I looked out at 10:45 PM, the side gate was open.")
    assert candidate_pairs([g4a, g4b])
    assert any(h.rule == "attribute_values_differ" for h in compare_pair(g4a, g4b, case, settings))

    # G5: event(loading-bay crash at 10:20 PM vs 10:45 PM)
    g5a = make(s1, 5, kind="event", entity="loading-bay crash", time_raw="10:20 PM",
               quote="The single loading-bay crash came at 10:20 PM, while I was still working.")
    g5b = make(s3, 5, kind="event", entity="the loading-bay crash", time_raw="10:45 PM",
               quote="The single loading-bay crash startled me at 10:45 PM; I looked straight at the kitchen clock.")
    assert candidate_pairs([g5a, g5b])
    assert any(h.rule == "time_window_no_overlap" for h in compare_pair(g5a, g5b, case, settings))

    # G6: appearance(delivery van blue vs the van white)
    g6a = make(s3, 6, kind="appearance", entity="delivery van", attribute_name="van_color", attribute_value="blue",
               time_raw="9:00 PM", hedged=True,
               quote="At 9:00 PM, I saw Karan's delivery van on Harbor Street; I recognized its triangle marking, and I think it was blue.")
    g6b = make(s4, 6, kind="appearance", entity="the van", attribute_name="van_color", attribute_value="white",
               time_raw="9:00 PM",
               quote="At 9:00 PM, my white delivery van was parked on Harbor Street with its triangle marking visible.")
    assert candidate_pairs([g6a, g6b])
    assert any(h.rule == "attribute_values_differ" for h in compare_pair(g6a, g6b, case, settings))

    # G7: presence(affirmed at loading dock 9:10 PM) vs presence(negated at loading dock 9:10 PM)
    g7a = make(s2, 7, kind="presence", entity="someone", polarity="affirmed", time_raw="9:10 PM", location_raw="loading dock",
               quote="There was definitely someone at the loading dock at 9:10 PM.")
    g7b = make(s4, 7, kind="presence", entity="nobody", polarity="negated", time_raw="9:10 PM", location_raw="loading dock",
               quote="At 9:10 PM, I saw nobody at the loading dock, even though I had a clear view.")
    assert candidate_pairs([g7a, g7b])
    assert any(h.rule == "opposing_presence_polarity" for h in compare_pair(g7a, g7b, case, settings))

    # G8: sequence(last round before daniel departure) vs timestamps (round 9:30 PM vs departure 9:00 PM)
    g8a = make(s1, 8, kind="sequence", entity="last round", before_event="last round", after_event="daniel departure",
               time_raw="9:30 PM",
               quote="I finished my last round at 9:00 PM, before Daniel left.")
    g8b = make(s2, 8, kind="departure", entity="daniel departure", time_raw="9:00 PM",
               quote="I left at 9:15 PM; Maya had not started her last round when I went.")
    assert candidate_pairs([g8a, g8b])
    assert any(h.rule == "sequence_contradicts_timestamps" for h in compare_pair(g8a, g8b, case, settings))

    # D1: around 9 PM vs 9:10 PM (compatible)
    d1a = make(s1, 9, kind="event", entity="radio check", time_raw="Around 9 PM",
               quote="Around 9 PM, I did the routine radio check.")
    d1b = make(s2, 9, kind="event", entity="radio check", time_raw="9:10 PM",
               quote="The routine radio check was at 9:10 PM, according to my log.")
    assert not compare_pair(d1a, d1b, case, settings)

    # D2: inside the warehouse vs loading dock (hierarchy compatible)
    d2a = make(s1, 10, kind="presence", entity="parcel trolley", time_raw="8:45 PM", location_raw="inside the warehouse",
               quote="At 8:45 PM, I noticed the parcel trolley inside the warehouse.")
    d2b = make(s2, 10, kind="presence", entity="parcel trolley", time_raw="8:45 PM", location_raw="loading dock",
               quote="Earlier, at 8:45 PM, I saw the parcel trolley at the loading dock.")
    assert not compare_pair(d2a, d2b, case, settings)

    # D3: a few people vs three people (compatible)
    d3a = make(s1, 11, kind="headcount", entity="depot queue", quantity_raw="a few people", quantity_value=4,
               quantity_unit="people", quantity_approximate=True, time_raw="8:50 PM", location_raw="depot",
               quote="At 8:50 PM, the depot camera showed a few people in its queue.")
    d3b = make(s2, 11, kind="headcount", entity="depot queue", quantity_raw="three people", quantity_value=3,
               quantity_unit="people", time_raw="8:50 PM", location_raw="depot",
               quote="At 8:50 PM, I counted three people in the depot queue on the monitor.")
    assert not compare_pair(d3a, d3b, case, settings)

    # Additional G1 (departure vs event), G7 (generic entity + parent location), G8 (normalized sequence labels)
    g1_evt = make(s2, 12, kind="event", entity="Maya", time_raw="11:15 PM",
                  quote="I checked the camera again from home: Maya was still there at 11 PM, and I watched her final departure at 11:15 PM.")
    assert candidate_pairs([g1a, g1_evt], case)
    assert any(h.rule == "presence_after_departure" for h in compare_pair(g1a, g1_evt, case, settings))

    g7_parent_a = make(s2, 13, kind="presence", entity="someone", polarity="affirmed", time_raw="9:10 PM", location_raw="loading dock",
                       quote="There was definitely someone at the loading dock at 9:10 PM.")
    g7_parent_b = make(s4, 13, kind="presence", entity="anybody", polarity="negated", time_raw="9:10 PM", location_raw="warehouse",
                       quote="At 9:10 PM, I saw nobody at the loading dock, even though I had a clear view.")
    assert candidate_pairs([g7_parent_a, g7_parent_b], case)
    assert any(h.rule == "opposing_presence_polarity" for h in compare_pair(g7_parent_a, g7_parent_b, case, settings))

    g8_seq_a = make(s1, 14, kind="sequence", entity="maya last round", before_event="Maya's last round", after_event="departure of daniel",
                    quote="I finished my last round at 9:00 PM, before Daniel left.")
    g8_seq_b = make(s2, 14, kind="sequence", entity="daniel departure", before_event="daniel left", after_event="last round",
                    quote="I left at 9:15 PM; Maya had not started her last round when I went.")
    assert candidate_pairs([g8_seq_a, g8_seq_b], case)
    assert any(h.rule == "event_order_reversed" for h in compare_pair(g8_seq_a, g8_seq_b, case, settings))
