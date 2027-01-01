"""Tests against the REAL database and the REAL models. No stand-ins in this file.

They need the database and the model server to be reachable, so they only run
when asked for:   RUN_REAL_TESTS=1 python -m pytest -v
"""
import json
import os

import psycopg
import pytest

from app import answer, config, lists, search, store
from app.filters import Filters
from app.filters import read as read_filters
from app.ollama import Ollama

pytestmark = pytest.mark.skipif(os.environ.get("RUN_REAL_TESTS") != "1",
                                reason="needs the real database and model server (RUN_REAL_TESTS=1)")
MODEL = Ollama(config.OLLAMA_URL, config.OLLAMA_API_KEY, config.CHAT_MODEL, config.EMBED_MODEL, timeout_s=300,
               context_tokens=config.CONTEXT_TOKENS)
_remembered = {}


def embed(text):
    if text not in _remembered:
        _remembered[text] = MODEL.embed([text])[0]
    return _remembered[text]


@pytest.fixture
def db():
    with store.connect() as connection:
        yield connection


def test_real_database_holds_the_whole_snapshot(db):
    about = json.loads((config.ROOT / "snapshot" / "about.json").read_text(encoding="utf-8"))
    facts = store.about(db)["facts"]
    assert int(facts["studies"]) == about["studies"] == store.count_trials(db, Filters())
    assert facts["registry_data_timestamp"] == about["registry_data_timestamp"]
    assert db.execute("select count(*) as n from passages").fetchone()["n"] == int(facts["passages"]) > 3000


@pytest.mark.parametrize("statement", [
    "insert into about values ('x', 'y')",
    "update trials set title = 'changed'",
    "delete from passages",
    "drop table trials",
    "create table mine (x integer)",
])
def test_real_website_login_cannot_change_anything(db, statement):
    with pytest.raises(psycopg.Error):
        db.execute(statement)


def test_real_filters_hold_for_every_row_returned(db):
    wanted = Filters(status="RECRUITING", phase="PHASE3", state="Maharashtra")
    rows = store.by_meaning(db, embed("type 2 diabetes"), wanted, 40) + store.by_words(db, "type 2 diabetes", wanted, 40)
    trials = db.execute("select nct_id, status, phases, states from trials where nct_id = any(%s)",
                        [[row["nct_id"] for row in rows]]).fetchall()
    assert len(rows) > 10
    assert all(t["status"] == "RECRUITING" and "PHASE3" in t["phases"] and "Maharashtra" in t["states"] for t in trials)


def test_real_a_filter_value_is_treated_as_data_never_as_sql(db):
    assert store.count_trials(db, Filters(city="x'; drop table trials; --")) == 0
    assert store.count_trials(db, Filters()) == 764


def test_real_search_by_words_finds_a_drug_name(db):
    rows = store.by_words(db, "semaglutide", Filters(), 10)
    assert rows and all("semaglutide" in row["body"].lower() for row in rows)


def test_real_search_by_meaning_finds_other_wording(db):
    found = search.search(db, embed, "studies about high blood pressure", [], mode="meaning")
    conditions = " ".join(" ".join(trial["conditions"]) for trial in found["trials"]).lower()
    assert "hypertension" in conditions                     # the question never says "hypertension"


# ---- The full list ----

def _list(db, question, cities=()):
    filters, topic = read_filters(question, cities)
    return search.full_list(db, question, topic, filters)


def test_real_every_trial_is_on_the_list_for_its_own_conditions(db):
    """Takes every condition in the records and asks for it. Each trial that has the condition must be on the list."""
    names = [row["name"] for row in db.execute("select distinct name from trials, unnest(conditions) as name")]
    asked = {name: " & ".join(term.query for term in lists.read(name)[0]) for name in names}
    asked = {name: query for name, query in asked.items() if query}
    missed = db.execute(
        "select c.name, t.nct_id from unnest(%s::text[], %s::text[]) as c(name, query)"
        " join trials t on c.name = any(t.conditions)"
        f" where not {store.NAMES} @@ to_tsquery('english', c.query)", [list(asked), list(asked.values())]).fetchall()
    assert len(asked) > 1000
    assert len(missed) <= 1, missed             # one record writes an accent in place of an apostrophe


def test_real_a_list_holds_every_trial_and_only_what_passes_the_filters(db):
    full = _list(db, "Recruiting phase 3 trials for type 2 diabetes in Maharashtra")
    ids = [trial["nct_id"] for trial in full["trials"]]
    by_condition = db.execute(
        "select nct_id from trials where status = 'RECRUITING' and 'PHASE3' = any(phases) and 'Maharashtra' = any(states)"
        " and array_to_string(conditions, ';') ~* 'type ?2'").fetchall()
    assert full["is_the_answer"] and len(by_condition) == 12 and {row["nct_id"] for row in by_condition} <= set(ids)
    assert all(t["status"] == "RECRUITING" and "PHASE3" in t["phases"] and "Maharashtra" in t["states"]
               for t in full["trials"])


def test_real_the_sixteen_new_list_questions_come_out_as_saved(db):
    """The right lists were written by hand before the fix was built (results/lists.json)."""
    cities = [name for name, _ in store.about(db)["cities"]]
    for case in json.loads((config.ROOT / "results" / "lists.json").read_text(encoding="utf-8"))["questions"]:
        ids = {trial["nct_id"] for trial in _list(db, case["question"], cities)["trials"]}
        must = set(case["must_be_listed"])
        assert sorted(must - ids) == case["now"]["missing"], case["question"]
        assert sorted(ids - must - set(case["may_be_listed"])) == case["now"]["wrong"], case["question"]


def test_real_without_diabetes_is_not_about_diabetes(db):
    titles = [trial["title"].lower() for trial in _list(db, "trials for type 2 diabetes")["trials"]]
    assert len(titles) > 20 and not any("obesity without type 2 diabetes" in title for title in titles)


def test_real_two_drugs_written_as_one_word_are_both_found(db):
    found = " ".join(" ".join(row["interventions"]) for row in db.execute(
        "select interventions from trials where nct_id = any(%s)",
        [[trial["nct_id"] for trial in _list(db, "Which trials test dapagliflozin?")["trials"]]]))
    assert "Balcinrenone/dapagliflozin" in found


def test_real_a_topic_that_is_not_there_gives_no_list(db):
    full = _list(db, "Are there any trials for Ebola?")
    assert full["count"] == 0 and full["not_found"] == ["ebola"] and not full["is_the_answer"]


def test_real_search_model_gives_1024_numbers():
    assert len(embed("knee pain")) == 1024


def _ask(db, question):
    found = search.search(db, embed, question, [])
    if found["nothing_found"]:
        return found, "", None
    prompt = answer.messages(question, found["sources"], found["full_list"] if found["full_list"]["is_the_answer"] else None)
    text = "".join(piece for piece in MODEL.stream(prompt) if isinstance(piece, str))
    return found, text, answer.check(text, found["sources"])


def test_real_model_answers_from_the_passages_and_passes_the_checks(db):
    found, text, checks = _ask(db, "Which trials test yoga for people who want to quit tobacco?")
    cited = {found["sources"][n - 1]["nct_id"] for n in checks["sources_used"]}
    assert checks["passed"], (text, checks["problems"])
    assert "NCT06488443" in cited


def test_real_model_does_not_answer_what_the_data_does_not_hold(db):
    found, text, checks = _ask(db, "Are there any trials for Ebola?")
    assert found["nothing_found"] or checks["said_not_in_data"], text


def test_real_waking_the_models_puts_the_chat_model_in_memory():
    MODEL.wake()
    assert MODEL.loaded() is True

