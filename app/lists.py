"""The full list, for a question that asks for trials.

"Which trials test semaglutide?" has an exact answer: every trial that names the
drug. A model that reads six passages cannot give it. So the list comes from
the database: all trials that pass the filters and have the words of the
question in their title, conditions or treatments. The model only describes the
first few.

    "Which trials test yoga for people who want to quit tobacco?"
        -> asks for trials; words "yoga" and "tobacco"; "quit" is in no trial's title, condition or treatment

These are rules, like the filters. A name they do not know is missed, so the
page says which words it used, and shows trials that are only close in meaning
in a group of their own.
"""
import re
from dataclasses import dataclass

# Words that ask for something, that fit every trial, or that say what a patient wants ("quit tobacco", "lower
# cholesterol"). They do not say what the trial is about.
FILLER = set("""a about accept accepting accepts after again against all allow allows also am an and any anyone are as at
    available be because been before being between both but by can cannot center centers centre centres clinical
    compare compared control controlling could country cure curing current currently did different do does doing
    drug drugs during each either enrol enroll enrolled every exist few find for from get give given go going
    got had happening has have having help helps here hospital hospitals how i if improve improving in india
    indian into involve involving is it its join joining just kind know latest like list look looking lower
    lowering manage managing many me medication medications medicine medicines more most my need new newest no
    nor not now of off on once one ongoing only open or other our out own part participant participants patient
    patients people person persons place please project projects quit quitting recent reduce reducing registered
    registry related relieve research run running same search see should show site sites so some stop stopping
    studies study studying such suffer suffering take taking tell test tested testing tests than that the their
    them then there these they this those through to too treat treated treating treatment treatments trial
    trials try trying until up use used uses using very want wants was we week weeks were what when where which
    while who whom whose why will with within without would you your""".split())

# Words about who may join. The registry keeps age and sex in fields of their own, so these must not shorten the
# list. The page names them as not used.
WHO = set("""above adult adults age aged ages below boy boys child children elderly female females girl girls kid kids
    male males man men month months old older over pediatric paediatric teenager teenagers under woman women year years
    young younger""".split())

# Other names for the same thing. Any of them in the question finds all of them.
SAME = [
    ("type 2 diabetes", "t2dm", "t2d", "type ii diabetes", "type2diabetes"), ("type 1 diabetes", "t1dm", "t1d"),
    ("high blood pressure", "hypertension"), ("heart attack", "myocardial infarction"),
    ("cancer", "carcinoma", "tumour", "tumor", "neoplasm", "malignancy", "cancers"),
    ("tb", "tuberculosis", "tuberculous"), ("cervix", "cervical"), ("heart", "cardiac"), ("kidney", "renal"),
    ("liver", "hepatic"), ("lung", "pulmonary"), ("copd", "chronic obstructive pulmonary"),
    ("covid", "covid 19", "coronavirus", "sars cov 2"), ("flu", "influenza"),
    ("hiv", "human immunodeficiency virus"), ("pcos", "polycystic ovary", "polycystic ovarian"),
    ("pregnant", "pregnancy"), ("smoking", "tobacco"), ("vaccine", "vaccination", "immunization"),
    ("ayurveda", "ayurvedic"),
]
# A wide word finds its kinds too, but not the other way round: "cancer" finds myeloma, "myeloma" only myeloma.
KINDS = {
    "cancer": ("adenocarcinoma", "glioblastoma", "glioma", "leukaemia", "leukemia", "lymphoma", "melanoma", "myeloma",
               "sarcoma"),
    "blood cancer": ("leukaemia", "leukemia", "lymphoma", "myeloma"),
    "diabetes": ("t2dm", "t2d", "t1dm", "t1d", "type2diabetes"),
    "liver": ("hepatocellular",),
    "stroke": ("intracerebral haemorrhage", "intracerebral hemorrhage"),
}
# The same word for another illness: portal hypertension is not high blood pressure. These count only when the
# question names them in full.
NOT_MEANT = {"hypertension": ("intracranial", "ocular", "portal", "pulmonary", "pulmonary arterial")}

# Every phrase the tables know, and all names it stands for.
PHRASES = {name: (name, *kinds) for name, kinds in KINDS.items()}
PHRASES |= {name: (*group, *(kind for other in group for kind in KINDS.get(other, ()))) for group in SAME for name in group}
PHRASES |= {f"{kind} {name}": (f"{kind} {name}",) for name, kinds in NOT_MEANT.items() for kind in kinds}
LONGEST = max(len(name.split()) for name in PHRASES)

# "Which trials ...", "what recruiting trials ...", "how many diabetes trials ...". A verb in between means that
# something else is asked: "what is the goal of the trials", "how many people will the trial enrol".
WHICH = re.compile(r"(?:which|what|how many)(?:\s+(?!(?:is|are|was|can|do|does|has|will|the|of)\b)[\w'-]+){0,6}?"
                   r"\s+(?:trials?|stud(?:y|ies))\b")
THERE = re.compile(r"(?:(?:is|are) (?:there|any)|any|all|find|get|give|list|search|show|do you have)\b")
OTHER_QUESTION = re.compile(r"(?:who|whom|whose|when|where|why|how|what|which|is|are|was|were|has|have|do|does|did|can"
                            r"|could|will|would|should|compare|describe|explain|ignore|say|tell|write)\b")
ONE_PERSON = re.compile(r"\b(?:my|best|should|qualify|eligible|i am|i'm|i have|am i|can i|do i)\b")


@dataclass(frozen=True)
class Term:
    text: str       # the words as they stand in the question
    query: str      # the same for the word search in Postgres, with the other names
    at: int = 0     # which word of the question it starts at
    other_name: str = ""    # one other name that counts too, to show on the page


def asks_for_trials(question):
    """True for 'which trials ...', 'any studies on ...', 'recruiting trials in Pune' and for a bare 'psoriasis'.

    A question about one person is not a request for a list. It goes the way where the model can decline."""
    text = " ".join(question.lower().split()).lstrip("\"'( ")
    if ONE_PERSON.search(text):
        return False
    return bool(WHICH.match(text) or THERE.match(text)) or not OTHER_QUESTION.match(text)


def read(topic):
    """(terms, words that were not used). `topic` is what filters.read leaves of a question."""
    plain = re.sub(r"['’]s\b", "", topic.lower())                                  # "Alzheimer's"
    plain = re.sub(r"\btype (ii|i) diabetes", lambda hit: f"type {len(hit[1])} diabetes", plain)
    words = re.findall(r"[a-z0-9]+", plain)
    terms, not_used, at, before = [], [], 0, None           # before: what the word before this one was
    while at < len(words):
        size = next((n for n in range(LONGEST, 0, -1) if " ".join(words[at:at + n]) in PHRASES), 1)
        text = " ".join(words[at:at + size])
        group = PHRASES.get(text)
        belongs_to_the_word_before = text.isdigit() or (len(text) == 1 and text not in FILLER)
        if group:
            kind = "term"
            terms.append(Term(text, "(" + " | ".join(map(_query, group)) + ")", at,
                              next((name for name in group if name != text), "")))
        elif belongs_to_the_word_before:                    # "hepatitis b", "stage 3", "under 12"
            kind = before
            if before == "term":
                terms[-1] = Term(f"{terms[-1].text} {text}", f"{terms[-1].query} <-> {text}", terms[-1].at)
            elif before == "who":
                not_used[-1] += f" {text}"
        elif text in WHO:
            kind = "who"
            if before == "who":
                not_used[-1] += f" {text}"
            else:
                not_used.append(text)
        elif text in FILLER:
            kind = None
        else:
            kind = "term"
            terms.append(Term(text, text, at))
        before, at = kind, at + size
    return terms, not_used


def phrases(terms):
    """The words as they stand in the question: "breast" and "cancer" next to each other are one phrase."""
    found, end = [], None
    for term in terms:
        if term.at == end:
            found[-1] += f" {term.text}"
        else:
            found.append(term.text)
        end = term.at + len(term.text.split())
    return found


def _query(name):
    """'type 2 diabetes' -> 'type <-> 2 & diabetes': a number stays next to its word, the rest may stand anywhere."""
    query = ""
    for word in name.split():
        query += (" <-> " if word.isdigit() or len(word) == 1 else " & ") + word if query else word
    for kind in NOT_MEANT.get(name, ()):
        query += f" & !({' <-> '.join([*kind.split(), name])})"
    return query
