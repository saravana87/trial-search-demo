"""Merging the two searches and picking the sources. The database is replaced by a test double here."""
import pytest

from app import search
from app.filters import Filters
from tests.doubles import TRIALS, passage


class FakeStore:
    """Test double for app/store.py: returns canned rows and remembers what it was asked."""

    def __init__(self, close=(), wordy=(), newest=(), matching=5, words_together=False, in_use=(), listed=()):
        self.close, self.wordy, self.newest, self.matching = list(close), list(wordy), list(newest), matching
        self.words_together = words_together
        self.in_use, self.listed = set(in_use), list(listed)     # words some trial names, and the full list
        self.calls = []

    def count_trials(self, db, filters):
        self.calls.append(("count", filters))
        return self.matching

    def by_meaning(self, db, vector, filters, limit):
        self.calls.append(("meaning", filters))
        return self.close

    def by_words(self, db, text, filters, limit):
        self.calls.append(("words", text))
        return self.wordy

    def newest_overviews(self, db, filters, limit):
        self.calls.append(("newest", filters))
        return self.newest

    def all_words_in_one_passage(self, db, text, filters):
        return self.words_together

    def named_by_any(self, db, queries):
        return [query in self.in_use for query in queries]

    def full_list(self, db, query, filters):
        self.calls.append(("full list", query, filters))
        return self.listed

    def trials(self, db, nct_ids):
        return {nct_id: TRIALS[nct_id] for nct_id in nct_ids}


@pytest.fixture
def use(monkeypatch):
    def install(**rows):
        fake = FakeStore(**rows)
        monkeypatch.setattr(search, "store", fake)
        return fake
    return install


def embed(text):
    return (0.1, 0.2)


def test_a_passage_that_both_searches_like_comes_first():
    a, b, c = passage(1, "NCT00000001"), passage(2, "NCT00000001"), passage(3, "NCT00000002")
    assert [p["id"] for p in search.merge([[a, b, c], [c, a]])] == [1, 3, 2]


def test_one_trial_cannot_fill_the_whole_source_list():
    ranked = [passage(n, "NCT00000001") for n in range(1, 6)] + [passage(9, "NCT00000002")]
    picked = search.pick_sources(ranked, total=6, per_trial=2)
    assert [p["id"] for p in picked] == [1, 2, 9]


def test_sources_are_numbered_and_carry_the_trial_facts(use):
    use(close=[passage(1, "NCT00000002", similarity=0.71)], wordy=[passage(1, "NCT00000002", rank=0.2)])
    found = search.search(None, embed, "trials for type 2 diabetes", [])
    assert found["sources"][0]["n"] == 1
    assert found["sources"][0]["heading"] == ("NCT00000002 | Drug X in type 2 diabetes | Phase 3 | Not yet recruiting"
                                              " | Inclusion criteria")
    assert found["best_similarity"] == 0.71 and not found["nothing_found"]


def test_filters_read_from_the_question_reach_the_database(use):
    fake = use(close=[passage(1, "NCT00000002", similarity=0.7)])
    found = search.search(None, embed, "phase 3 diabetes trials in Mumbai", ["Mumbai"])
    assert ("meaning", Filters(phase="PHASE3", city="Mumbai")) in fake.calls
    assert ("words", "diabetes trials in") in fake.calls
    assert found["filters"]["phase"] == "PHASE3" and found["topic"] == "diabetes trials in"


def test_filters_picked_by_hand_replace_the_ones_read_from_the_question(use):
    fake = use(close=[passage(1, "NCT00000002", similarity=0.7)])
    found = search.search(None, embed, "phase 3 diabetes trials in Mumbai", ["Mumbai"], chosen=Filters(state="Kerala"))
    assert ("meaning", Filters(state="Kerala")) in fake.calls
    assert found["read_from_question"]["phase"] == "PHASE3" and found["filters"]["phase"] is None


def test_a_question_with_only_filters_lists_the_newest_trials_without_asking_the_search_model(use):
    fake = use(newest=[passage(5, "NCT00000002", section="overview")])
    asked = []
    found = search.search(None, lambda text: asked.append(text), "phase 3 trials in Mumbai", ["Mumbai"])
    assert found["how"] == "filters only" and [s["id"] for s in found["sources"]] == [5]
    assert asked == [] and not any(call[0] in ("meaning", "words") for call in fake.calls)


def test_no_rows_means_nothing_found(use):
    use(matching=0)
    found = search.search(None, embed, "trials for something rare", [])
    assert found["nothing_found"] and found["sources"] == [] and found["matching_trials"] == 0


def test_a_best_match_below_the_floor_means_nothing_found(use, monkeypatch):
    monkeypatch.setattr(search, "MIN_SIMILARITY", 0.5)
    use(close=[passage(1, "NCT00000001", similarity=0.31)], wordy=[passage(1, "NCT00000001", rank=0.1)])
    found = search.search(None, embed, "what is the capital of France", [])
    assert found["nothing_found"] and found["sources"] == [] and found["best_similarity"] == 0.31


def test_a_low_score_is_not_nothing_when_the_words_are_in_a_passage(use, monkeypatch):
    monkeypatch.setattr(search, "MIN_SIMILARITY", 0.5)
    use(close=[passage(1, "NCT00000002", similarity=0.45)], words_together=True)      # a rare drug name, say
    found = search.search(None, embed, "drug x", [])
    assert not found["nothing_found"] and len(found["sources"]) == 1


def test_the_threshold_does_not_apply_to_trials_named_by_id(use, monkeypatch):
    monkeypatch.setattr(search, "MIN_SIMILARITY", 0.5)
    use(close=[passage(1, "NCT00000001", similarity=0.3)])
    found = search.search(None, embed, "compare who can join NCT00000001 and NCT00000002", [])
    assert not found["nothing_found"] and found["filters"]["trial_ids"] == ("NCT00000001", "NCT00000002")


def test_trials_named_by_id_limit_the_search_and_may_fill_more_of_the_list(use):
    rows = [passage(n, "NCT00000001", similarity=0.6) for n in range(1, 6)]
    fake = use(close=rows)
    found = search.search(None, embed, "who can join NCT00000001", [], chosen=Filters(state="Karnataka"))
    assert ("meaning", Filters(state="Karnataka", trial_ids=("NCT00000001",))) in fake.calls
    assert len(found["sources"]) == 5


# ---- The full list ----

def overview(passage_id, nct_id):
    return passage(passage_id, nct_id, section="overview")


def test_a_question_for_trials_gets_every_trial_and_the_model_reads_their_overviews(use):
    fake = use(close=[passage(7, "NCT00000001", similarity=0.6)], in_use=["yoga"], listed=["NCT00000002", "NCT00000001"],
               newest=[overview(1, "NCT00000002"), overview(2, "NCT00000001")])
    found = search.search(None, embed, "Which recruiting trials test yoga?", [])
    full = found["full_list"]
    assert ("full list", "yoga", Filters(status="RECRUITING")) in fake.calls
    assert full["is_the_answer"] and full["count"] == 2 and found["how"] == "full list"
    assert [trial["nct_id"] for trial in full["trials"]] == ["NCT00000002", "NCT00000001"]
    assert [source["id"] for source in found["sources"]] == [1, 2, 7]       # the overviews first, then what else fits


def test_a_word_no_trial_has_is_reported_and_there_is_no_list_without_it(use):
    use(close=[passage(1, "NCT00000001", similarity=0.6)], in_use=["(vaccine | vaccination | immunization)"],
        listed=["NCT00000001"])
    full = search.search(None, embed, "Are there any Ebola vaccine trials?", [])["full_list"]
    assert full["asked"] and not full["is_the_answer"] and full["not_found"] == ["ebola"]


def test_a_list_is_the_answer_even_when_the_closest_passage_is_far_away(use):
    use(close=[passage(1, "NCT00000001", similarity=0.3)], in_use=["dengue"], listed=["NCT00000001"],
        newest=[overview(2, "NCT00000001")])
    found = search.search(None, embed, "Which dengue trial has a site in Chennai?", ["Chennai"])
    assert not found["nothing_found"] and found["full_list"]["count"] == 1


def test_another_question_keeps_its_passages_and_is_told_how_many_trials_there_are(use):
    use(close=[passage(1, "NCT00000001", similarity=0.6)], in_use=["yoga"], listed=["NCT00000002", "NCT00000001"])
    found = search.search(None, embed, "Who cannot join the trials for yoga?", [])
    assert [source["id"] for source in found["sources"]] == [1] and found["how"] == "both"
    assert found["full_list"]["count"] == 2 and not found["full_list"]["is_the_answer"]


def test_words_about_age_are_not_used_and_do_not_shorten_the_list(use):
    fake = use(close=[], in_use=["yoga"], listed=["NCT00000001"], newest=[overview(1, "NCT00000001")])
    full = search.search(None, embed, "Which yoga trials accept children under 12?", [])["full_list"]
    assert ("full list", "yoga", Filters()) in fake.calls and full["not_used"] == ["children under 12"]


def test_trials_named_by_id_are_not_a_request_for_a_list(use):
    use(close=[passage(1, "NCT00000001", similarity=0.6)], in_use=["yoga"], listed=["NCT00000001"])
    found = search.search(None, embed, "yoga trials NCT00000001 and NCT00000002", [])
    assert not found["full_list"]["asked"]
