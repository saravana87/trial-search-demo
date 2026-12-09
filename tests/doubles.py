"""Test doubles. These stand in for the model server and the database in tests ONLY.

Nothing here is used by the website or by the evals. The evals and the tests
marked "real" talk to the real model and the real database.
"""
from app.ollama import Unavailable

TRIALS = {
    "NCT00000001": {"nct_id": "NCT00000001", "title": "Yoga for tobacco craving", "status": "RECRUITING",
                    "study_type": "INTERVENTIONAL", "phases": ["NA"], "conditions": ["Tobacco Dependence"],
                    "sponsor": "A University", "states": ["Karnataka"], "cities": ["Bengaluru"]},
    "NCT00000002": {"nct_id": "NCT00000002", "title": "Drug X in type 2 diabetes", "status": "NOT_YET_RECRUITING",
                    "study_type": "INTERVENTIONAL", "phases": ["PHASE3"], "conditions": ["Type 2 Diabetes"],
                    "sponsor": "A Company", "states": ["Maharashtra"], "cities": ["Mumbai", "Pune"]},
}


def passage(passage_id, nct_id, section="inclusion", body="Men aged 18 to 65 years.", **extra):
    return {"id": passage_id, "nct_id": nct_id, "section": section, "part": 1, "body": body, **extra}


def source(n, nct_id="NCT00000001", section="inclusion", body="Men aged 18 to 65 years who use tobacco."):
    """A numbered source as search.py hands it to the model and the page."""
    heading = f"{nct_id} | {TRIALS[nct_id]['title']} | No phase | Recruiting | Inclusion criteria"
    return {"n": n, "id": 100 + n, "nct_id": nct_id, "section": section, "part": 1, "body": body, "heading": heading}


class FakeModel:
    """Says what the test tells it to say. Counts how often it was asked."""
    chat_model, embed_model = "fake-chat", "fake-embed"

    def __init__(self, pieces=("Men aged 18 to 65 can join [1].",), fail=False, in_memory=True):
        self.pieces, self.fail, self.asked, self.embedded = pieces, fail, [], []
        self.in_memory, self.woken = in_memory, 0

    def embed(self, texts):
        self.embedded += texts
        return [[0.1] * 4 for _ in texts]

    def stream(self, messages, max_tokens=350):
        self.asked.append(messages)
        if self.fail:
            raise Unavailable("the fake model is switched off")
        yield from self.pieces
        yield {"model": self.chat_model, "prompt_tokens": 10, "output_tokens": 5, "seconds": 0.01,
               "seconds_to_first_word": 0.01}

    def reachable(self):
        return not self.fail

    def wake(self):
        self.woken += 1
        if self.fail:
            raise Unavailable("the fake model is switched off")
        self.in_memory = True

    def loaded(self):
        return self.in_memory
