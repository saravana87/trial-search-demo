"""The web API and the pages.

This file is thin on purpose. It checks the request, applies the limits, and
passes the work on: search.py finds the passages, ollama.py lets the model
write, answer.py checks what it wrote. The page gets all of it as a stream of
small JSON lines, so the sources show at once and the answer appears as it is
written.
"""
import json
import logging
import mimetypes
import threading
import time
from collections import deque
from datetime import date
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import answer, config, search, store
from .filters import Filters
from .ollama import Ollama, Unavailable
from .records import PHASES, STATES, STATUSES

log = logging.getLogger("demo")
STATIC = Path(__file__).parent / "static"
RESULTS = config.ROOT / "results"
MODEL = Ollama(config.OLLAMA_URL, config.OLLAMA_API_KEY, config.CHAT_MODEL, config.EMBED_MODEL,
               config.MODEL_TIMEOUT_S, config.CONTEXT_TOKENS)

EXAMPLES = [
    "Which trials test yoga for people who want to quit tobacco?",
    "Recruiting phase 3 trials for type 2 diabetes in Maharashtra",
    "Who cannot join the trials for cervical cancer?",
    "Are there any trials for Ebola?",
    "Should my father join a heart failure trial?",
]

app = FastAPI(title="Trial search that shows its sources", docs_url=None, redoc_url=None, openapi_url=None)
mimetypes.add_type("font/woff2", ".woff2")      # Windows does not know this type by itself
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    elif not request.url.path.startswith("/static/fonts/"):
        response.headers["Cache-Control"] = "no-cache"      # pages, CSS and JS: always ask if they changed
    return response


# ---- Pages ----

@app.api_route("/", methods=["GET", "HEAD"])              # HEAD too: uptime checks and "curl -I" use it
def page():
    return FileResponse(STATIC / "index.html")


@app.api_route("/results", methods=["GET", "HEAD"])
def results_page():
    return FileResponse(STATIC / "results.html")


@app.api_route("/healthz", methods=["GET", "HEAD"])
def healthz():
    return {"status": "ok"}


# ---- Reading ----

@app.get("/api/about")
def about():
    """What the page needs at load: where the data is from, what can be filtered, the example questions."""
    data = _about()
    return {
        "facts": data["facts"],
        "statuses": [[code, STATUSES.get(code, code), n] for code, n in data["statuses"]],
        "phases": [[code, PHASES.get(code, code), n] for code, n in data["phases"]],
        "states": data["states"],
        "cities": data["cities"],
        "examples": EXAMPLES,
        "model": {"name": MODEL.chat_model, "search_model": MODEL.embed_model,
                  "enabled": config.MODEL_ENABLED, "reachable": _model_reachable()},
    }


@app.get("/api/results")
def results():
    """The saved test output and eval numbers, exactly as the scripts wrote them."""
    tests = RESULTS / "tests.txt"
    evals = RESULTS / "evals.json"
    questions = RESULTS / "questions.json"
    return {
        "tests": tests.read_text(encoding="utf-8") if tests.exists() else None,
        "evals": json.loads(evals.read_text(encoding="utf-8")) if evals.exists() else None,
        "questions": json.loads(questions.read_text(encoding="utf-8")) if questions.exists() else None,
    }


# ---- Asking ----

class Chosen(BaseModel):
    """Filters set by hand on the page. They replace what was read from the question."""
    status: str | None = None
    phase: str | None = None
    state: str | None = None
    city: str | None = None


class Ask(BaseModel):
    question: str = Field(min_length=3, max_length=300)
    filters: Chosen | None = None


class ClosingStream(StreamingResponse):
    """A stream that closes its generator when it ends, also when the visitor left in the middle.

    Without this, a generator that was stopped halfway stays paused until Python cleans it up, and on a
    quiet server that can take very long. It would keep the one place in line, and the next visitor waits.
    """
    def __init__(self, events, **options):
        super().__init__(events, **options)
        self.events = events

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            self.events.close()


@app.post("/api/ask")
def ask(body: Ask, request: Request):
    """Search, then let the model write. The answer is a stream of JSON lines:

    {"type": "read", ...}      the filters and the full list of trials. This needs no model, so it comes at once
    {"type": "search", ...}    the numbered sources and the closest trials
    {"type": "waiting"}        another visitor's answer is being written first
    {"type": "loading"}        the model is not in memory yet, so the first word takes longer
    {"type": "text", ...}      a piece of the answer
    {"type": "done", ...}      the whole answer with the result of the checks, or why there is none
    """
    _one_visitor_limit(_visitor(request))
    cities = [name for name, _ in _about()["cities"]]
    chosen = _checked(body.filters, cities) if body.filters else None
    started = time.monotonic()
    try:
        with store.connect() as db:
            found = search.read(db, body.question, cities, chosen)
    except Exception:
        log.exception("the database did not answer")
        raise HTTPException(503, "The database is not reachable right now. Try again in a minute.")
    return ClosingStream(_events(found, started), media_type="application/x-ndjson",
                         headers={"X-Accel-Buffering": "no"})      # tells nginx to pass each line on at once


def _events(found, started):
    yield _line({"type": "read", **found})
    try:
        with store.connect() as db:
            passages = search.passages(db, _embed, found)
    except Exception as problem:
        log.warning("no passages: %s", problem)
        yield _line({"type": "done", "answer": None, "why": "search_unavailable"})
        return
    yield _line({"type": "search", "seconds": round(time.monotonic() - started, 2), **passages})
    found = found | passages
    if found["nothing_found"]:
        yield _line({"type": "done", "answer": None, "why": "nothing_found"})
        return
    if not config.MODEL_ENABLED:
        yield _line({"type": "done", "answer": None, "why": "model_off"})
        return
    refusal = _take_a_place()
    if refusal:
        yield _line({"type": "done", "answer": None, "why": refusal})
        return
    try:
        if not _one_at_a_time.acquire(blocking=False):
            yield _line({"type": "waiting"})
            while not _one_at_a_time.acquire(timeout=0.2):
                yield ""                    # sends nothing, but a visitor who has left is noticed here
        try:
            if MODEL.loaded() is False:
                yield _line({"type": "loading"})
            text, stats = "", {}
            full_list = found["full_list"] if found["full_list"]["is_the_answer"] else None
            for piece in MODEL.stream(answer.messages(found["question"], found["sources"], full_list)):
                if isinstance(piece, dict):
                    stats = piece
                else:
                    text += piece
                    yield _line({"type": "text", "text": piece})
        finally:
            _one_at_a_time.release()
    except Unavailable as problem:
        log.warning("no answer: %s", problem)
        yield _line({"type": "done", "answer": None, "why": "model_unavailable"})
        return
    finally:
        with _places_lock:
            _places["waiting"] -= 1
    yield _line({"type": "done", "answer": text, "checks": answer.check(text, found["sources"]), "stats": stats})


def _line(event):
    return json.dumps(event, ensure_ascii=False) + "\n"


@app.post("/api/wake", status_code=202)
def wake():
    """The page calls this when it opens. The models are loaded in the background, at most once a minute,
    so a visitor's first question does not have to wait for it."""
    with _woken_lock:
        last = _woken["at"]
        due = config.MODEL_ENABLED and (last is None or time.monotonic() - last > 60)
        if due:
            _woken["at"] = time.monotonic()
    if due:
        threading.Thread(target=_wake, daemon=True).start()
    return {"waking": due}


def _wake():
    try:
        MODEL.wake()
    except Unavailable as problem:
        log.warning("could not wake the model: %s", problem)


def _checked(chosen, cities):
    """Hand-picked filters must be values that exist. Anything else is refused, not guessed."""
    allowed = {"status": STATUSES, "phase": PHASES, "state": STATES, "city": cities}
    values = chosen.model_dump()
    for name, value in values.items():
        if value is not None and value not in allowed[name]:
            raise HTTPException(422, f"Unknown {name}.")
    return Filters(**values)


@lru_cache(maxsize=512)
def _embed(text):
    """The search numbers for a question. Remembered, so a repeated question does not ask the model again."""
    return tuple(MODEL.embed([text])[0])


# ---- Limits: a public page in front of a shared CPU ----

_one_at_a_time = threading.Semaphore(1)     # one answer is written at a time; others wait in line
_places_lock = threading.Lock()
_places = {"day": "", "answers_today": 0, "waiting": 0}
_asks_lock = threading.Lock()
_asks = {}                                  # visitor -> times of their recent questions
_woken_lock = threading.Lock()
_woken = {"at": None}                       # when the models were last asked to load


def _visitor(request):
    """The visitor's address. Behind the reverse proxy it comes in a header that the proxy sets itself."""
    return request.headers.get("x-real-ip") or (request.client.host if request.client else "unknown")


def _one_visitor_limit(visitor):
    now = time.monotonic()
    with _asks_lock:
        if len(_asks) > 5000:               # forget visitors who have been quiet for a minute
            for name in [name for name, times in _asks.items() if not times or now - times[-1] > 60]:
                del _asks[name]
        times = _asks.setdefault(visitor, deque())
        while times and now - times[0] > 60:
            times.popleft()
        if len(times) >= config.ASKS_PER_MINUTE:
            raise HTTPException(429, "That is a lot of questions in one minute. Wait a moment and try again.")
        times.append(now)


def _take_a_place():
    """None when the answer may be written, or the reason why not."""
    with _places_lock:
        today = date.today().isoformat()
        if _places["day"] != today:
            _places.update(day=today, answers_today=0)
        if _places["answers_today"] >= config.ANSWERS_PER_DAY:
            return "daily_limit"
        if _places["waiting"] >= config.MAX_WAITING:
            return "busy"
        _places["answers_today"] += 1
        _places["waiting"] += 1
    return None


# ---- Small caches ----

_about_cache = {"at": 0.0, "value": None}
_reachable = {"checked": 0.0, "value": False}


def _about():
    """The filter lists and data facts. Read from the database at most every five minutes."""
    if _about_cache["value"] is None or time.monotonic() - _about_cache["at"] > 300:
        try:
            with store.connect() as db:
                _about_cache.update(at=time.monotonic(), value=store.about(db))
        except Exception:
            log.exception("could not read the data facts")
            raise HTTPException(503, "The database is not reachable right now. Try again in a minute.")
    return _about_cache["value"]


def _model_reachable():
    """Ask the model server if it is there, at most once a minute."""
    if time.monotonic() - _reachable["checked"] > 60 or not _reachable["checked"]:
        _reachable.update(checked=time.monotonic(), value=MODEL.reachable())
    return _reachable["value"]
