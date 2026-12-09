"""Reading filters out of a question, with rules."""
import json

import pytest

from app import config, filters

CITIES = ["Chennai", "Mumbai", "Navi Mumbai", "New Delhi", "Bengaluru", "Madurai", "Pune", "Hyderabad"]
CASES = json.loads((config.ROOT / "evals" / "cases.json").read_text(encoding="utf-8"))["filters"]


@pytest.mark.parametrize("case", CASES, ids=[case["question"][:40] for case in CASES])
def test_the_eval_questions_are_read_as_expected(case):
    read, _ = filters.read(case["question"], CITIES)
    expected = {"status": None, "phase": None, "state": None, "city": None, "trial_ids": [], **case["expect"]}
    assert {**read.as_dict(), "trial_ids": list(read.trial_ids)} == expected


def test_the_topic_is_what_is_left_of_the_question():
    read, topic = filters.read("recruiting phase 2 diabetes studies in Chennai", CITIES)
    assert topic == "diabetes studies in" and filters.has_topic(topic)


def test_a_question_with_only_filters_has_no_topic():
    _, topic = filters.read("Show me phase 2 trials in Chennai that are not yet recruiting", CITIES)
    assert not filters.has_topic(topic)


def test_not_yet_recruiting_is_not_read_as_recruiting():
    assert filters.read("trials not yet recruiting")[0].status == "NOT_YET_RECRUITING"
    assert filters.read("trials that are recruiting")[0].status == "RECRUITING"


def test_a_short_place_name_inside_another_word_is_not_a_place():
    read, topic = filters.read("what is the goal of the trial")          # "goa" is inside "goal"
    assert read.state is None and "goal" in topic


def test_a_city_that_is_not_in_the_data_is_left_in_the_topic():
    read, topic = filters.read("trials in Timbuktu", CITIES)
    assert read.city is None and "Timbuktu" in topic


def test_nothing_is_invented_for_a_plain_question():
    read, topic = filters.read("Which trials test yoga for people who want to quit tobacco?", CITIES)
    assert read == filters.Filters() and topic.startswith("Which trials test yoga")
