"""Which questions ask for a list, and which words of the question the list goes by. Rules only, no database."""
import pytest

from app import lists


@pytest.mark.parametrize("question", [
    "Which trials test semaglutide?",
    "What recruiting trials are there for asthma?",
    "Which dengue trial has a site in Chennai?",
    "How many diabetes trials are there in India?",
    "Recruiting phase 3 trials for type 2 diabetes in Maharashtra",
    "Show me phase 2 trials in Chennai that are not yet recruiting",
    "Are there any trials for Ebola?",
    "Any studies on migraine?",
    "psoriasis",
])
def test_a_question_that_asks_for_trials(question):
    assert lists.asks_for_trials(question)


@pytest.mark.parametrize("question", [
    "Who cannot join the trials for cervical cancer?",
    "What ages can join the yoga trial for tobacco craving?",
    "What is the goal of the heart failure trials?",
    "How many people will the survodutide type 2 diabetes trial enrol?",
    "Does the yoga tobacco trial also give nicotine patches?",
    "What is the capital of France?",
])
def test_a_question_about_something_else(question):
    assert not lists.asks_for_trials(question)


@pytest.mark.parametrize("question", [
    "Which trial is best for my mother with breast cancer?",
    "Should my father join a heart failure trial?",
    "I am 45 and have type 2 diabetes. Do I qualify for a trial in Mumbai?",
])
def test_a_question_about_one_person_is_never_answered_with_a_list(question):
    assert not lists.asks_for_trials(question)


def words(topic):
    return [term.text for term in lists.read(topic)[0]]


def test_only_the_topic_words_are_left():
    assert words("Which trials test yoga for people who want to quit tobacco?") == ["yoga", "tobacco"]
    assert words("Show me trials in that are") == []


def test_a_number_or_letter_stays_with_the_word_before_it():
    assert [term.query for term in lists.read("hepatitis B stage 3")[0]] == ["hepatitis <-> b", "stage <-> 3"]


def test_words_about_who_may_join_are_reported_and_not_used():
    terms, not_used = lists.read("Which sickle cell trials accept children under 12?")
    assert lists.phrases(terms) == ["sickle cell"] and not_used == ["children under 12"]


def test_other_names_count_too():
    (cancer, cervix), _ = lists.read("cancer of the cervix")
    assert "carcinoma" in cancer.query and "cervical" in cervix.query
    assert cancer.other_name == "carcinoma" and cervix.other_name == "cervical"
    assert words("type II diabetes") == ["type 2 diabetes"] and words("Alzheimer's") == ["alzheimer"]
    assert words("Glycogen storage disease type II")[-2:] == ["type", "ii"]     # written like this in the record


def test_a_wide_word_finds_its_kinds_but_not_the_other_way_round():
    cancer, _ = lists.read("cancer")
    myeloma, _ = lists.read("myeloma")
    assert "myeloma" in cancer[0].query and myeloma[0].query == "myeloma"
    assert "t2dm" in lists.read("diabetes")[0][0].query


def test_portal_hypertension_is_not_high_blood_pressure():
    high, _ = lists.read("high blood pressure")
    assert "hypertension" in high[0].query and "!(portal <-> hypertension)" in high[0].query
    portal, _ = lists.read("portal hypertension")
    assert portal[0].query == "(portal & hypertension)"


def test_words_that_stand_together_are_shown_together():
    assert lists.phrases(lists.read("breast cancer")[0]) == ["breast cancer"]
    assert lists.phrases(lists.read("cancer of the cervix")[0]) == ["cancer", "cervix"]
