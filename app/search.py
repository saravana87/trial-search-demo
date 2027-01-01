"""Find the trials and the passages for a question.

Four steps:
  1. filters.py reads the exact filters (phase, status, place) out of the question
  2. lists.py reads the topic words, and the database gives ALL trials that name them
  3. the database returns the best passages twice: by meaning and by shared words
  4. the two lists are merged, and the best few passages become the numbered sources

When the question asks for trials, the list of step 2 is the answer, and the
sources come from the first trials on it. For any other question the sources
are the closest passages, and the page says how many trials it did not read.

The model is not involved here. It only gets the numbered sources afterwards.
"""
from dataclasses import replace

from . import filters as filter_rules
from . import lists, store
from .records import PHASES, SECTIONS, STATUSES

CANDIDATES = 40         # passages taken from each of the two searches
SOURCES = 6             # passages given to the model
PER_TRIAL = 2           # at most this many of them from one trial
MORE_TRIALS = 10        # the closest trials by both searches, shown next to the answer
LISTED = 100            # trials of a full list that are sent to the page; the count is always the real one
MIN_SIMILARITY = 0.50   # below this best match the answer is "nothing found"; set from the evals, see DECISIONS.md


def search(db, embed, question, cities, chosen=None, mode="both"):
    """Both halves in one call, for the evals and the tests. The website sends the first half to the page at once."""
    found = read(db, question, cities, chosen)
    return found | passages(db, embed, found, mode)


def read(db, question, cities, chosen=None):
    """First half: what the rules and the database know without any model. The filters and the full list.

    `chosen` are filters picked by hand; they replace the read ones."""
    from_question, topic = filter_rules.read(question, cities)
    filters = replace(chosen, trial_ids=from_question.trial_ids) if chosen is not None else from_question
    return {
        "question": question,
        "topic": topic,
        "filters": filters.as_dict(),
        "read_from_question": from_question.as_dict(),
        "matching_trials": store.count_trials(db, filters),
        "full_list": full_list(db, question, topic, filters),
    }


def passages(db, embed, found, mode="both"):
    """Second half: the numbered sources for the model, and the closest trials. This asks the search model.

    `mode` exists for the evals: "meaning", "words" or "both"."""
    topic, full, filters = found["topic"], found["full_list"], filter_rules.Filters(**found["filters"])
    ranked, best_similarity, how = rank(db, embed, topic, filters, mode)

    if full["is_the_answer"]:
        sources, how = from_the_list(db, full, ranked, filters), "full list"
    else:
        named = len(filters.trial_ids)       # with one or two named trials, each may fill more of the sources
        sources = pick_sources(ranked, per_trial=max(PER_TRIAL, SOURCES // named) if named else PER_TRIAL)
        # "Nothing found" by the threshold: the closest passage is far from the question, and no passage holds
        # the question's words together either (a rare drug name scores low by meaning but matches by word).
        # It does not apply when the question names its trials: then the visitor has already chosen them.
        if (best_similarity is not None and best_similarity < MIN_SIMILARITY and not named
                and not store.all_words_in_one_passage(db, topic, filters)):
            sources = []

    closest = list(dict.fromkeys(p["nct_id"] for p in ranked))[:MORE_TRIALS]
    facts = {trial["nct_id"]: trial for trial in full["trials"]} | store.trials(db, closest)
    for number, source in enumerate(sources, start=1):
        source["n"] = number
        source["heading"] = heading(facts[source["nct_id"]], source)

    return {
        "how": how,
        "best_similarity": best_similarity,
        "nothing_found": not sources,
        "sources": sources,
        "trials": [facts[nct_id] for nct_id in closest],
    }


def full_list(db, question, topic, filters):
    """Every trial that passes the filters and names the topic, with the words that rests on.

    It is the answer only when the question asks for trials and every word of the topic was found. A word that no
    trial has in its title, conditions or treatments ("Ebola") is reported, never quietly left out."""
    terms, not_used = lists.read(topic)
    found = store.named_by_any(db, [term.query for term in terms]) if terms else []
    known = [term for term, is_known in zip(terms, found) if is_known]
    only_filters = not terms and not not_used and filters != filter_rules.Filters()
    ids = store.full_list(db, " & ".join(term.query for term in known), filters) if known or only_filters else []
    facts = store.trials(db, ids[:LISTED])
    asked = lists.asks_for_trials(question) and not filters.trial_ids
    return {
        "asked": asked,
        "is_the_answer": asked and bool(ids) and len(known) == len(terms),
        "count": len(ids),
        "words": lists.phrases(known),
        "not_found": lists.phrases([term for term in terms if term not in known]),
        "not_used": not_used,
        "other_names": [[term.text, term.other_name] for term in known if term.other_name],
        "trials": [facts[nct_id] for nct_id in ids[:LISTED]],
    }


def rank(db, embed, topic, filters, mode):
    """(passages, best first; how close the best one is; how they were found)"""
    if not filter_rules.has_topic(topic):
        return store.newest_overviews(db, filters, CANDIDATES), None, "filters only"     # nothing to rank by: newest first
    best_similarity, rankings = None, []
    if mode in ("meaning", "both"):
        close = store.by_meaning(db, embed(topic), filters, CANDIDATES)
        best_similarity = round(close[0]["similarity"], 3) if close else None
        rankings.append(close)
    if mode in ("words", "both"):
        rankings.append(store.by_words(db, topic, filters, CANDIDATES))
    return merge(rankings), best_similarity, mode


def from_the_list(db, full, ranked, filters):
    """The sources for a list: the overview of its first trials, and what else of them ranks high if there is room."""
    first = [trial["nct_id"] for trial in full["trials"][:SOURCES]]
    overviews = store.newest_overviews(db, replace(filters, trial_ids=tuple(first)), SOURCES)
    more = [p for p in ranked if p["nct_id"] in first and p["section"] != "overview"]
    return pick_sources(overviews + more, per_trial=max(PER_TRIAL, SOURCES // len(first)))


def merge(rankings, k=60):
    """Reciprocal rank fusion: a passage scores 1/(k + its place) in each list it is in, and the scores add up.

    A passage that both searches like ends up on top. The absolute scores of the
    two searches cannot be compared, their places can.
    """
    score, passage = {}, {}
    for ranked in rankings:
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
