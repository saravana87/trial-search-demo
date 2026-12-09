"""Read the filters out of a question. This is done with rules, not with a model.

A phase, a status and a place are exact things with a short list of allowed
values. Code can find them in a few microseconds and never invents one. What is
left of the question (the "topic") goes to the search by meaning.

    "recruiting phase 2 diabetes studies in Chennai"
        -> status RECRUITING, phase PHASE2, city Chennai, topic "diabetes studies in"

A registry ID in the question (NCT and 8 digits) is exact too: it limits the
search to that trial. This is how two named trials can be compared.
"""
import re
from dataclasses import asdict, dataclass

from .records import CITY_OTHER_NAMES, STATE_OTHER_NAMES, STATES

# "phase 2", "Phase II", "phase-3". For "phase 2/3" the first number counts and the rest is swallowed.
PHASE = re.compile(r"\bphase[\s-]*(1|2|3|4|iv|iii|ii|i|one|two|three|four)(?:\s*(?:/|and|or)\s*(?:[1-4]|iv|i{1,3}))?\b",
                   re.I)
PHASE_NUMBER = {"1": 1, "i": 1, "one": 1, "2": 2, "ii": 2, "two": 2, "3": 3, "iii": 3, "three": 3,
                "4": 4, "iv": 4, "four": 4}
NOT_YET = re.compile(r"\bnot\s+(?:yet\s+)?(?:recruiting|enrolling|open|started)(?:\s+yet)?\b|\bupcoming\b"
                     r"|\bopening\s+soon\b|\babout\s+to\s+(?:start|open)\b", re.I)
TRIAL_ID = re.compile(r"NCT[0-9]{8}", re.I)
RECRUITING = re.compile(r"\b(?:currently\s+|actively\s+|now\s+)?(?:recruiting|enrolling)\b|\bopen\s+now\b", re.I)

# Words that say nothing about the topic. If only these are left, the question is a pure filter question.
EMPTY_WORDS = set("""a an and any are at can clinical do for find from give have i in india indian is list me
    of on or please research show studies study tell that the there these those to trial trials we what which
    with you""".split())


@dataclass(frozen=True)
class Filters:
    status: str | None = None       # RECRUITING or NOT_YET_RECRUITING
    phase: str | None = None        # PHASE1 .. PHASE4
    state: str | None = None        # official state name
    city: str | None = None         # as cleaned in records.py
    trial_ids: tuple = ()           # registry IDs named in the question

    def as_dict(self):
        return asdict(self)


def read(question, cities=()):
    """(filters, topic). `cities` is the list of city names that exist in the data."""
    text = " ".join(question.split())
    found = {}

    named = tuple(dict.fromkeys(hit.upper() for hit in TRIAL_ID.findall(text)))
    if named:
        found["trial_ids"] = named
        text = TRIAL_ID.sub(" ", text)

    text, hit = _take(NOT_YET, text)
    if hit:
        found["status"] = "NOT_YET_RECRUITING"
    else:
        text, hit = _take(RECRUITING, text)
        if hit:
            found["status"] = "RECRUITING"

    text, hit = _take(PHASE, text)
    if hit:
        found["phase"] = f"PHASE{PHASE_NUMBER[hit.group(1).lower()]}"

    for spelling, state in _state_spellings():
        text, hit = _take(_whole_words(spelling), text)
        if hit:
            found["state"] = state
            break

    for spelling in sorted({*cities, *CITY_OTHER_NAMES}, key=len, reverse=True):
        text, hit = _take(_whole_words(spelling), text)
        if hit:
            found["city"] = CITY_OTHER_NAMES.get(spelling, spelling)
            break

    return Filters(**found), " ".join(text.split())


def has_topic(topic):
    """False when nothing but filler is left, as in 'show me trials in'."""
    return any(word not in EMPTY_WORDS for word in re.findall(r"[a-z0-9]+", topic.lower()))


def _take(pattern, text):
    """Cut the first match out of the text."""
    hit = pattern.search(text)
    return (text[:hit.start()] + " " + text[hit.end():], hit) if hit else (text, None)


def _whole_words(name):
    """'Tamil Nadu' also matches 'tamilnadu' and 'TAMIL  NADU', but 'Goa' does not match 'goal'."""
    return re.compile(r"\b" + r"\s*".join(map(re.escape, name.split())) + r"\b", re.I)


def _state_spellings():
    """Longest first, so 'New Delhi' is taken whole and 'Delhi' does not leave 'New' behind."""
    spellings = {state: state for state in STATES}
    spellings.update({other.title(): state for other, state in STATE_OTHER_NAMES.items() if "." not in other})
    spellings["New Delhi"] = "Delhi"
    return sorted(spellings.items(), key=lambda pair: len(pair[0]), reverse=True)
