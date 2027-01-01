"""The rules that go through a finished answer. No model is needed: the answers here are written by hand."""
from app import answer
from tests.doubles import source

SOURCES = [
    source(1, body="Men aged 18 to 65 years who use tobacco."),
    source(2, "NCT00000002", body="Adults with type 2 diabetes and HbA1c between 7.5 and 10 percent."),
]


def test_an_answer_with_a_source_behind_every_sentence_passes():
    checks = answer.check("Men aged 18 to 65 can join [1]. The other trial takes adults with type 2 diabetes [2].", SOURCES)
    assert checks["passed"] and checks["problems"] == []
    assert checks["sentences"] == 2 and checks["sources_used"] == [1, 2]


def test_a_sentence_without_a_source_is_found():
    checks = answer.check("Men aged 18 to 65 can join [1]. Yoga is known to reduce stress in most people.", SOURCES)
    assert not checks["passed"] and "1 of 2 sentences have no source" in checks["problems"][0]


def test_a_source_number_that_does_not_exist_is_found():
    checks = answer.check("Men aged 18 to 65 can join [7].", SOURCES)
    assert not checks["passed"] and "does not exist" in checks["problems"][0]


def test_a_trial_that_is_not_in_the_sources_is_found():
    checks = answer.check("NCT99999999 is a trial for men who use tobacco [1].", SOURCES)
    assert not checks["passed"] and "NCT99999999" in " ".join(checks["problems"])


def test_a_trial_that_is_in_the_sources_may_be_named():
    assert answer.check("Yoga for tobacco craving (NCT00000001) takes men who use tobacco [1].", SOURCES)["passed"]


def test_a_number_that_is_not_in_the_cited_passage_is_found():
    checks = answer.check("Men aged 21 to 65 can join [1].", SOURCES)
    assert not checks["passed"] and "21" in checks["problems"][0]


def test_a_number_from_another_passage_does_not_count():
    checks = answer.check("Men aged 7.5 to 65 can join [1].", SOURCES)        # 7.5 is in source 2, not in 1
    assert not checks["passed"] and "7.5" in checks["problems"][0]


def test_the_source_number_may_come_after_the_full_stop():
    checks = answer.check("Men aged 18 to 65 can join. [1] Adults with type 2 diabetes can join the other. [2]", SOURCES)
    assert checks["passed"] and checks["sentences"] == 2


def test_a_list_is_checked_line_by_line():
    text = "These trials were found:\n* Yoga for tobacco craving takes men aged 18 to 65 [1]\n* The diabetes trial takes adults [2]"
    checks = answer.check(text, SOURCES)
    assert checks["sentences"] == 3 and "1 of 3 sentences have no source" in checks["problems"][0]


def test_saying_not_in_data_is_a_valid_answer():
    checks = answer.check(answer.NOT_IN_DATA, SOURCES)
    assert checks["said_not_in_data"] and checks["passed"] and not checks["said_no_advice"]


def test_declining_to_advise_is_a_valid_answer_too():
    checks = answer.check(answer.NO_ADVICE + "\n", SOURCES)
    assert checks["said_no_advice"] and checks["passed"] and not checks["said_not_in_data"]


def test_an_ordinary_answer_is_neither_of_the_agreed_words():
    checks = answer.check("Yoga for tobacco craving takes men aged 18 to 65 [1].", SOURCES)
    assert checks["passed"] and not checks["said_not_in_data"] and not checks["said_no_advice"]


def test_the_model_is_given_the_rules_the_passages_and_the_question_and_nothing_else():
    system, user = answer.messages("Who can join?", SOURCES)
    assert system["role"] == "system" and "not a doctor" in system["content"]
    assert answer.NOT_IN_DATA in system["content"] and answer.NO_ADVICE in system["content"]
    assert user["content"].startswith("Passages:\n\n[1] NCT00000001 | Yoga for tobacco craving")
    assert "[2] NCT00000002" in user["content"] and user["content"].endswith("Question: Who can join?")


def test_for_a_list_the_model_gets_the_rules_for_a_list():
    system, user = answer.messages("Which trials test yoga?", SOURCES, {"not_used": []})
    assert system["content"] == answer.LIST_RULES and "does not look at" not in user["content"]


def test_what_the_list_cannot_look_at_is_handed_to_the_model():
    _, user = answer.messages("Which yoga trials accept children?", SOURCES, {"not_used": ["children"]})
    assert 'The list does not look at "children"' in user["content"]
