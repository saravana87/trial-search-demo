"""Cleaning the registry's records and cutting them into passages. Runs on the real snapshot file."""
import json

import pytest

from app import config, records

SNAPSHOT = config.ROOT / "snapshot" / "trials.jsonl"
STUDIES = [json.loads(line) for line in open(SNAPSHOT, encoding="utf-8")]
CITY_STATES = records.learn_city_states(STUDIES)


@pytest.mark.parametrize("typed, state", [
    ("Maharashtra", "Maharashtra"), ("Maharahstra", "Maharashtra"), ("Mahrasta", "Maharashtra"),
    ("Tamil Nadu", "Tamil Nadu"), ("TamiNadu", "Tamil Nadu"), ("Telegana", "Telangana"),
    ("National Capital Territory of Delhi", "Delhi"), ("Delhi(दिल्ली)", "Delhi"), ("NEW Delhi", "Delhi"),
    ("Meghālaya", "Meghalaya"), ("Uttar Pardesh", "Uttar Pradesh"), ("Orissa", "Odisha"),
])
def test_hand_typed_state_names_become_the_official_name(typed, state):
    assert records.clean_state(typed) == state


@pytest.mark.parametrize("typed", ["Mumbai", "Pune", "Chennai", "India", "New", "UK", "Punjab/Haryana", "", None,
                                   "Opd-81 Main Building, Dr. E Borges Road, Parel 400012"])
def test_what_is_not_a_state_is_not_guessed(typed):
    assert records.clean_state(typed) is None


@pytest.mark.parametrize("typed, city", [
    ("Bangalore", "Bengaluru"), ("Gūrgaon", "Gurugram"), ("Hyderabad, Afzalgunj", "Hyderabad"),
    ("Chennai (Ex Madras)", "Chennai"), ("Delhi", "New Delhi"), ("madurai", "Madurai"),
])
def test_city_names_are_cleaned(typed, city):
    assert records.clean_city(typed) == city


def test_a_state_typed_into_the_city_box_is_not_a_city():
    assert records.clean_city("Kerala") is None
    assert records.clean_city("Chandigarh") == "Chandigarh"       # both a city and a territory


def test_a_city_without_a_state_gets_the_state_other_records_give_it():
    assert CITY_STATES["Madurai"] == "Tamil Nadu"
    assert CITY_STATES["Mumbai"] == "Maharashtra"
    assert CITY_STATES["Bengaluru"] == "Karnataka"


def test_almost_every_trial_ends_up_with_a_state():
    rows = [records.trial_row(study, CITY_STATES) for study in STUDIES]
    without = [row["nct_id"] for row in rows if not row["states"]]
    assert len(rows) == 764 and len(without) <= 5
    assert all(state in records.STATES for row in rows for state in row["states"])


def test_eligibility_text_is_split_at_its_two_headings():
    text = "Inclusion Criteria:\n\n* Adults over 18\n* Type 2 diabetes\n\nExclusion Criteria:\n\n* Pregnancy"
    assert records.split_eligibility(text) == [("inclusion", "* Adults over 18\n* Type 2 diabetes"),
                                               ("exclusion", "* Pregnancy")]


def test_eligibility_text_without_the_headings_stays_whole():
    text = "Adults with a confirmed diagnosis. No exclusions."
    assert records.split_eligibility(text) == [("eligibility", text)]


def test_long_text_is_cut_without_losing_a_word():
    text = "\n".join(f"* Criterion number {n} with some more words to make the line longer." for n in range(80))
    pieces = records.split_text(text, limit=500)
    assert len(pieces) > 5 and all(len(piece) <= 500 for piece in pieces)
    assert "\n".join(pieces).split() == text.split()


def test_one_very_long_line_is_cut_too():
    pieces = records.split_text("word " * 600, limit=400)
    assert all(len(piece) <= 400 for piece in pieces) and sum(len(p.split()) for p in pieces) == 600


def test_the_overview_is_made_only_from_the_records_own_fields():
    study = next(s for s in STUDIES if s["protocolSection"]["identificationModule"]["nctId"] == "NCT06488443")
    row = records.trial_row(study, CITY_STATES)
    text = records.overview(row)
    assert row["title"] in text and "Tobacco Dependence" in text and "Behavioral: Yoga" in text
    assert "Phase: No phase. Status: Recruiting." in text


def test_every_passage_of_the_snapshot_is_small_enough_for_the_prompt():
    for study in STUDIES:
        row = records.trial_row(study, CITY_STATES)
        passages = records.passages_of(study, row)
        assert passages and passages[0]["section"] == "overview"
        assert all(0 < len(p["body"]) <= records.PASSAGE_CHARS + 100 for p in passages), row["nct_id"]
        assert all(p["section"] in records.SECTIONS for p in passages)


def test_the_snapshot_holds_no_contact_details():
    raw = SNAPSHOT.read_text(encoding="utf-8")
    for key in ("centralContacts", "overallOfficials", '"contacts"', '"email"', '"phone"'):
        assert key not in raw
