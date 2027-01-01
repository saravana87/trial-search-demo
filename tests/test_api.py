"""The web API. The model and the database are test doubles here (tests/doubles.py); the rules are real."""
import gc
import html
import json
import re
import threading
import time
from contextlib import contextmanager

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from app import config, main
from app.ollama import Unavailable
from tests.doubles import TRIALS, FakeModel, source

ABOUT = {
    "facts": {"studies": "764", "passages": "3972", "registry_data_timestamp": "2026-12-08T10:00:05"},
    "statuses": [["RECRUITING", 613]], "phases": [["PHASE3", 265]],
    "states": [["Maharashtra", 333]], "cities": [["Mumbai", 185]],
}


def found(**changes):
    return {"question": "Who can join the yoga trial?", "topic": "Who can join the yoga trial?",
            "filters": {"status": None, "phase": None, "state": None, "city": None, "trial_ids": []},
            "read_from_question": {"status": None, "phase": None, "state": None, "city": None, "trial_ids": []},
            "matching_trials": 764, "how": "both", "best_similarity": 0.7, "nothing_found": False,
            "full_list": {"asked": False, "is_the_answer": False, "count": 1, "words": ["yoga"], "not_found": [],
                          "not_used": [], "other_names": [], "trials": [TRIALS["NCT00000001"]]},
            "sources": [source(1)], "trials": [TRIALS["NCT00000001"]], **changes}


RESULT = {}        # what the canned search returns; a test may put another result in
PASSAGES = ("how", "best_similarity", "nothing_found", "sources", "trials")      # the second half of it


@pytest.fixture
def site(monkeypatch):
    """The app with a fake model and a canned search result. Returns (client, model, what search was asked)."""
    model, asked = FakeModel(), []
    RESULT["value"] = found()

    @contextmanager
    def no_database():
        yield None

    def canned_read(db, question, cities, chosen=None):
        asked.append({"question": question, "cities": cities, "chosen": chosen})
        return {key: value for key, value in RESULT["value"].items() if key not in PASSAGES}

    def canned_passages(db, embed, found):
        return {key: RESULT["value"][key] for key in PASSAGES}

    monkeypatch.setattr(main, "MODEL", model)
    monkeypatch.setattr(main.store, "connect", no_database)
    monkeypatch.setattr(main.search, "read", canned_read)
    monkeypatch.setattr(main.search, "passages", canned_passages)
    monkeypatch.setattr(main, "_about", lambda: ABOUT)
    monkeypatch.setattr(config, "MODEL_ENABLED", True)
    monkeypatch.setattr(main, "_one_at_a_time", threading.Semaphore(1))
    main._asks.clear()
    main._places.update(day="", answers_today=0, waiting=0)
    main._woken.update(at=None)
    return TestClient(main.app), model, asked


def lines(response):
    return [json.loads(line) for line in response.text.splitlines()]


def test_an_answer_comes_as_search_then_text_then_the_checks(site):
    client, model, _ = site
    events = lines(client.post("/api/ask", json={"question": "Who can join the yoga trial?"}))
    assert [event["type"] for event in events] == ["read", "search", "text", "done"]
    assert events[1]["sources"][0]["n"] == 1
    assert events[-1]["answer"] == "Men aged 18 to 65 can join [1]." and events[-1]["checks"]["passed"]
    assert len(model.asked) == 1


def test_the_full_list_comes_first_and_the_model_is_asked_to_describe_it(site):
    client, model, _ = site
    RESULT["value"] = found(full_list={**found()["full_list"], "asked": True, "is_the_answer": True})
    sent = lines(client.post("/api/ask", json={"question": "Which trials test yoga?"}))
    assert sent[0]["type"] == "read" and sent[0]["full_list"]["count"] == 1
    assert model.asked[0][0]["content"] == main.answer.LIST_RULES


def test_the_full_list_comes_even_when_the_search_model_is_away(site, monkeypatch):
    client, model, _ = site

    def no_search_model(*_):
        raise Unavailable("the search model is switched off")

    monkeypatch.setattr(main.search, "passages", no_search_model)
    sent = lines(client.post("/api/ask", json={"question": "Which trials test yoga?"}))
    assert sent[0]["full_list"]["trials"] and sent[-1] == {"type": "done", "answer": None, "why": "search_unavailable"}
    assert model.asked == []


def test_an_answer_that_fails_the_checks_is_sent_with_its_problems(site):
    client, model, _ = site
    model.pieces = ("NCT99999999 cures diabetes.",)
    done = lines(client.post("/api/ask", json={"question": "Who can join the yoga trial?"}))[-1]
    assert done["answer"] and not done["checks"]["passed"] and len(done["checks"]["problems"]) == 2


def test_when_nothing_is_found_the_model_is_not_asked(site):
    client, model, _ = site
    RESULT["value"] = found(nothing_found=True, sources=[], trials=[])
    events = lines(client.post("/api/ask", json={"question": "Are there trials for Ebola?"}))
    assert events[-1] == {"type": "done", "answer": None, "why": "nothing_found"}
    assert model.asked == []


def test_with_the_model_switched_off_the_sources_still_come(site, monkeypatch):
    client, model, _ = site
    monkeypatch.setattr(config, "MODEL_ENABLED", False)
    events = lines(client.post("/api/ask", json={"question": "Who can join the yoga trial?"}))
    assert events[1]["sources"] and events[-1]["why"] == "model_off" and model.asked == []


def test_when_the_model_does_not_answer_nothing_is_made_up(site):
    client, model, _ = site
    model.fail = True
    done = lines(client.post("/api/ask", json={"question": "Who can join the yoga trial?"}))[-1]
    assert done == {"type": "done", "answer": None, "why": "model_unavailable"}
    assert main._places["waiting"] == 0                     # the place in line was given back


def test_when_the_line_is_full_no_answer_is_written(site):
    client, model, _ = site
    main._places.update(day=main.date.today().isoformat(), waiting=config.MAX_WAITING)
    done = lines(client.post("/api/ask", json={"question": "Who can join the yoga trial?"}))[-1]
    assert done["why"] == "busy" and model.asked == []


def test_the_daily_limit_stops_written_answers(site):
    client, model, _ = site
    main._places.update(day=main.date.today().isoformat(), answers_today=config.ANSWERS_PER_DAY)
    done = lines(client.post("/api/ask", json={"question": "Who can join the yoga trial?"}))[-1]
    assert done["why"] == "daily_limit" and model.asked == []


def test_one_visitor_cannot_ask_without_end(site):
    client, _, _ = site
    codes = [client.post("/api/ask", json={"question": "Who can join the yoga trial?"}).status_code
             for _ in range(config.ASKS_PER_MINUTE + 1)]
    assert codes == [200] * config.ASKS_PER_MINUTE + [429]


def test_filters_picked_by_hand_are_passed_on(site):
    client, _, asked = site
    client.post("/api/ask", json={"question": "diabetes", "filters": {"phase": "PHASE3", "state": "Maharashtra"}})
    assert asked[0]["chosen"] == main.Filters(phase="PHASE3", state="Maharashtra")


@pytest.mark.parametrize("filters", [{"phase": "PHASE9"}, {"state": "Atlantis"}, {"city": "x' or '1'='1"},
                                     {"status": "ANY"}])
def test_a_filter_value_that_does_not_exist_is_refused(site, filters):
    client, model, asked = site
    response = client.post("/api/ask", json={"question": "diabetes", "filters": filters})
    assert response.status_code == 422 and asked == [] and model.asked == []


@pytest.mark.parametrize("question", ["", "ab", "x" * 301])
def test_a_question_that_is_too_short_or_too_long_is_refused(site, question):
    client, _, asked = site
    assert client.post("/api/ask", json={"question": question}).status_code == 422 and asked == []


def test_the_page_gets_the_filter_lists_and_the_data_facts(site):
    client, _, _ = site
    about = client.get("/api/about").json()
    assert about["facts"]["studies"] == "764" and about["phases"] == [["PHASE3", "Phase 3", 265]]
    assert about["model"] == {"name": "fake-chat", "search_model": "fake-embed", "enabled": True, "reachable": True}
    assert len(about["examples"]) >= 4


def test_pages_are_rechecked_and_api_answers_are_never_stored(site):
    client, _, _ = site
    page, api = client.get("/"), client.get("/api/about")
    assert page.headers["cache-control"] == "no-cache" and api.headers["cache-control"] == "no-store"
    assert "default-src 'self'" in page.headers["content-security-policy"]
    assert client.get("/healthz").json() == {"status": "ok"}


def test_the_pages_answer_head_requests_too(site):
    client, _, _ = site
    for path in ("/", "/results", "/healthz"):
        assert client.head(path).status_code == 200, path


def test_the_scores_on_the_results_page_are_the_scores_in_the_saved_file(site):
    """The numbers and the misses are written into the page by hand. They have to agree with the saved answers."""
    client, _, _ = site
    page = client.get("/results").text
    questions = client.get("/api/results").json()["questions"]["questions"]
    for when in ("before", "after"):
        for mark in ("right", "short", "missed"):
            written = {int(number) for number in re.findall(rf'data-{when}="{mark}">(\d+)<', page)}
            assert written == {sum(q[when]["mark"] == mark for q in questions)}, (when, mark)
    misses = {q["question"] for q in questions if q["before"]["mark"] != "right"}
    still_open = [q for q in questions if q["after"]["mark"] != "right"]
    assert {html.unescape(text) for text in re.findall(r"<q>(.+?)</q>", page)} == misses
    assert f"{len(misses)} misses" in page and f"solved {len(misses) - len(still_open)} of the {len(misses)}" in page
    assert f"{len(still_open)} are still open" in page and f"</span> of {len(questions)}</b>" in page


def test_the_new_list_questions_on_the_results_page_are_the_ones_in_the_saved_file(site):
    client, _, _ = site
    saved = json.loads((config.ROOT / "results" / "lists.json").read_text(encoding="utf-8"))
    page = " ".join(client.get("/results").text.split())
    assert saved["first_try"] == sum(q["first_try"]["ok"] for q in saved["questions"])
    assert saved["now"] == sum(q["now"]["ok"] for q in saved["questions"])
    assert f"{len(saved['questions'])} new list questions" in page
    assert f"got {saved['first_try']} of them right at the first try, and {saved['now']} after" in page


# ---- A model that was taken out of memory ----

def wait_for(condition):
    """Some work is done in the background. Give it a moment."""
    deadline = time.monotonic() + 5
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.01)
    return condition()


def test_opening_the_page_loads_the_model_once_and_not_again_within_a_minute(site):
    client, model, _ = site
    model.in_memory = False
    first = client.post("/api/wake")
    assert first.status_code == 202 and first.json() == {"waking": True}
    assert wait_for(lambda: model.in_memory)
    assert client.post("/api/wake").json() == {"waking": False}
    assert model.woken == 1


def test_wake_does_nothing_when_written_answers_are_switched_off(site, monkeypatch):
    client, model, _ = site
    monkeypatch.setattr(config, "MODEL_ENABLED", False)
    assert client.post("/api/wake").json() == {"waking": False}
    assert model.woken == 0


def test_wake_that_cannot_reach_the_model_is_not_an_error_for_the_page(site):
    client, model, _ = site
    model.fail = True
    assert client.post("/api/wake").status_code == 202
    assert wait_for(lambda: model.woken == 1)


def test_the_page_is_told_when_the_model_has_to_be_loaded_first(site):
    client, model, _ = site
    model.in_memory = False
    events = lines(client.post("/api/ask", json={"question": "Who can join the yoga trial?"}))
    assert [event["type"] for event in events] == ["read", "search", "loading", "text", "done"]


def test_no_loading_line_when_the_model_server_does_not_say(site):
    client, model, _ = site
    model.in_memory = None
    events = lines(client.post("/api/ask", json={"question": "Who can join the yoga trial?"}))
    assert [event["type"] for event in events] == ["read", "search", "text", "done"]


# ---- Waiting in line, and leaving ----

@pytest.fixture
def address(site):
    """The same app behind a real web server, because only a real connection can be closed halfway.
    Python's own clean-up is off meanwhile. It would free a forgotten place by luck and hide the problem."""
    server = uvicorn.Server(uvicorn.Config(main.app, port=0, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    assert wait_for(lambda: server.started)
    gc.disable()
    yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    gc.enable()
    server.should_exit = True


def ask_and_leave(address, kind):
    """A visitor who closes the page when the first line of this kind has come."""
    with httpx.stream("POST", f"{address}/api/ask", json={"question": "Who can join the yoga trial?"}) as response:
        next(line for line in response.iter_lines() if json.loads(line)["type"] == kind)


def test_a_visitor_who_waits_in_line_gets_an_answer_too(site):
    client, _, _ = site
    main._one_at_a_time.acquire()                                # another visitor's answer is being written
    threading.Timer(0.5, main._one_at_a_time.release).start()    # and is finished half a second later
    events = lines(client.post("/api/ask", json={"question": "Who can join the yoga trial?"}))
    assert [event["type"] for event in events] == ["read", "search", "waiting", "text", "done"]


def test_a_visitor_who_leaves_in_the_middle_of_an_answer_does_not_hold_up_the_next(site, address):
    client, model, _ = site
    model.pieces = (time.sleep(0.01) or "and so on " for _ in range(1000))      # ten seconds of writing
    ask_and_leave(address, "text")
    assert wait_for(lambda: main._places["waiting"] == 0)                       # the place in line was given back
    model.pieces = ("Men aged 18 to 65 can join [1].",)
    events = lines(client.post("/api/ask", json={"question": "Who can join the yoga trial?"}))
    assert [event["type"] for event in events] == ["read", "search", "text", "done"]    # no "waiting"


def test_a_visitor_who_leaves_the_line_gives_the_place_back_and_the_model_is_not_asked(site, address):
    _, model, _ = site
    with main._one_at_a_time:                                    # another visitor's answer is being written
        ask_and_leave(address, "waiting")
        assert wait_for(lambda: main._places["waiting"] == 0)
    assert model.asked == []
