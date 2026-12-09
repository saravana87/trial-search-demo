"""Tests against the REAL database and the REAL models. No stand-ins in this file.

They need the database and the model server to be reachable, so they only run
when asked for:   RUN_REAL_TESTS=1 python -m pytest -v
"""
import json
import os

import psycopg
import pytest

from app import answer, config, search, store
from app.filters import Filters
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


def test_real_search_model_gives_1024_numbers():
    assert len(embed("knee pain")) == 1024


def _ask(db, question):
    found = search.search(db, embed, question, [])
    if found["nothing_found"]:
        return found, "", None
    text = "".join(piece for piece in MODEL.stream(answer.messages(question, found["sources"])) if isinstance(piece, str))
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

