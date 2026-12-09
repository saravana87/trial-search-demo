"""Find the passages for a question.

Three steps:
  1. filters.py reads the exact filters (phase, status, place) out of the question
  2. the database returns the best passages twice: by meaning and by shared words
  3. the two lists are merged, and the best few passages become the numbered sources

The model is not involved here. It only gets the numbered sources afterwards.
"""
from dataclasses import replace

from . import filters as filter_rules
from . import store
from .records import PHASES, SECTIONS, STATUSES

CANDIDATES = 40         # passages taken from each of the two searches
SOURCES = 6             # passages given to the model
PER_TRIAL = 2           # at most this many of them from one trial
MORE_TRIALS = 10        # trials listed on the page in total
MIN_SIMILARITY = 0.50   # below this best match the answer is "nothing found"; set from the evals, see DECISIONS.md


def search(db, embed, question, cities, chosen=None, mode="both"):
    """Everything the page and the model need. `chosen` are filters picked by hand; they replace the read ones.

    `mode` exists for the evals: "meaning", "words" or "both".
    """
    read, topic = filter_rules.read(question, cities)
    filters = replace(chosen, trial_ids=read.trial_ids) if chosen is not None else read
    matching = store.count_trials(db, filters)

    best_similarity = None
    if not filter_rules.has_topic(topic):
        ranked = store.newest_overviews(db, filters, CANDIDATES)       # nothing to rank by: newest first
        how = "filters only"
    else:
        lists = []
        if mode in ("meaning", "both"):
            close = store.by_meaning(db, embed(topic), filters, CANDIDATES)
            best_similarity = round(close[0]["similarity"], 3) if close else None
            lists.append(close)
        if mode in ("words", "both"):
            lists.append(store.by_words(db, topic, filters, CANDIDATES))
        ranked = merge(lists)
        how = mode

    # "Nothing found" by the threshold: the closest passage is far from the question, and no passage holds
    # the question's words together either (a rare drug name scores low by meaning but matches by word).
    # It does not apply when the question names its trials: then the visitor has already chosen them.
    weak = (best_similarity is not None and best_similarity < MIN_SIMILARITY and not filters.trial_ids
            and not store.all_words_in_one_passage(db, topic, filters))

    named = len(filters.trial_ids)       # with one or two named trials, each may fill more of the list
    sources = pick_sources(ranked, per_trial=max(PER_TRIAL, SOURCES // named) if named else PER_TRIAL)
    trial_order = list(dict.fromkeys(p["nct_id"] for p in ranked))[:MORE_TRIALS]
    facts = store.trials(db, trial_order)
    for number, source in enumerate(sources, start=1):
        source["n"] = number
        source["heading"] = heading(facts[source["nct_id"]], source)

    return {
        "question": question,
        "topic": topic,
        "filters": filters.as_dict(),
        "read_from_question": read.as_dict(),
        "matching_trials": matching,
        "how": how,
        "best_similarity": best_similarity,
        "nothing_found": not sources or weak,
        "sources": [] if weak else sources,
        "trials": [facts[nct_id] for nct_id in trial_order],
    }


def merge(lists, k=60):
    """Reciprocal rank fusion: a passage scores 1/(k + its place) in each list it is in, and the scores add up.

    A passage that both searches like ends up on top. The absolute scores of the
    two searches cannot be compared, their places can.
    """
    score, passage = {}, {}
    for ranked in lists:
        for place, row in enumerate(ranked, start=1):
            score[row["id"]] = score.get(row["id"], 0.0) + 1.0 / (k + place)
            passage.setdefault(row["id"], row)
    order = sorted(score, key=lambda passage_id: (-score[passage_id], passage_id))
    return [passage[passage_id] for passage_id in order]


def pick_sources(ranked, total=SOURCES, per_trial=PER_TRIAL):
    """The best passages, but no more than a few from one trial, so one long record cannot fill the list."""
    taken, per = [], {}
    for row in ranked:
        if per.get(row["nct_id"], 0) < per_trial:
            per[row["nct_id"]] = per.get(row["nct_id"], 0) + 1
            taken.append({"id": row["id"], "nct_id": row["nct_id"], "section": row["section"],
                          "part": row["part"], "body": row["body"]})
        if len(taken) == total:
            break
    return taken


def heading(trial, source):
    """The line above a passage, for the model and the page: which trial, its key facts, which section."""
    phase = " and ".join(PHASES.get(p, p) for p in trial["phases"]) or "No phase"
    return (f"{trial['nct_id']} | {trial['title']} | {phase} | {STATUSES.get(trial['status'], trial['status'])}"
            f" | {SECTIONS[source['section']]}")
