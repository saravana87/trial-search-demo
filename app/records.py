"""Turn one study, as the registry sent it, into what the demo stores.

Two things come out of a study:
  - one row of facts for the filters (status, phase, places, ...)
  - a handful of passages of text, which is what gets searched and quoted

The registry's place names are typed by hand, so they are cleaned here.
"Maharashtra" alone is spelled nine ways in the snapshot.
"""
import difflib
import re
import unicodedata
from collections import Counter

STATES = [
    "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat", "Haryana",
    "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh", "Maharashtra", "Manipur",
    "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana",
    "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal",
    # union territories
    "Andaman and Nicobar Islands", "Chandigarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi",
    "Jammu and Kashmir", "Ladakh", "Lakshadweep", "Puducherry",
]
STATE_OTHER_NAMES = {"orissa": "Odisha", "pondicherry": "Puducherry", "u.p.": "Uttar Pradesh"}
CITY_OTHER_NAMES = {
    "Bangalore": "Bengaluru", "Gurgaon": "Gurugram", "Mysore": "Mysuru", "Belgaum": "Belagavi",
    "Bombay": "Mumbai", "Calcutta": "Kolkata", "Madras": "Chennai", "Cochin": "Kochi", "Baroda": "Vadodara",
    "Trivandrum": "Thiruvananthapuram", "Pondicherry": "Puducherry", "Delhi": "New Delhi",
}
PHASES = {"EARLY_PHASE1": "Early Phase 1", "PHASE1": "Phase 1", "PHASE2": "Phase 2", "PHASE3": "Phase 3",
          "PHASE4": "Phase 4", "NA": "No phase"}
STATUSES = {"RECRUITING": "Recruiting", "NOT_YET_RECRUITING": "Not yet recruiting"}
SECTIONS = {"overview": "Overview", "summary": "Summary", "inclusion": "Inclusion criteria",
            "exclusion": "Exclusion criteria", "eligibility": "Eligibility criteria"}
PASSAGE_CHARS = 1100        # about 250 words, so six passages fit in one model prompt


# ---- Place names ----

def plain(text):
    """Without accents and extra spaces: 'Gūrgaon ' becomes 'Gurgaon'."""
    without_accents = "".join(c for c in unicodedata.normalize("NFKD", text or "") if not unicodedata.combining(c))
    return " ".join(without_accents.split())


def clean_state(raw):
    """The official state name for a hand-typed one, or None when it is not a state."""
    name = plain(re.sub(r"\(.*?\)", "", raw or "")).strip(" ,.")
    if not name:
        return None
    if name.lower() in STATE_OTHER_NAMES:
        return STATE_OTHER_NAMES[name.lower()]
    if "delhi" in name.lower():
        return "Delhi"
    for state in STATES:
        if state.lower() == name.lower():
            return state
    close = difflib.get_close_matches(name.title(), STATES, n=1, cutoff=0.75)     # catches typing mistakes
    return close[0] if close else None


def clean_city(raw):
    """'Hyderabad, Afzalgunj' and 'Bangalore' become 'Hyderabad' and 'Bengaluru'. Typing mistakes stay as
    they are: guessing would merge real cities with close names, such as Mangalore and Bangalore."""
    name = plain(re.sub(r"\(.*?\)", "", raw or "")).split(",")[0].strip(" .").title()
    name = CITY_OTHER_NAMES.get(name, name)
    if not name or (name in STATES and name not in ("Chandigarh", "Puducherry")):
        return None                 # empty, or a state typed into the city box
    return name


def india_sites(study):
    module = study["protocolSection"].get("contactsLocationsModule", {})
    return [site for site in module.get("locations", []) if site.get("country") == "India"]


def learn_city_states(studies):
    """Many sites give a city but no state. Learn each city's state from the sites that give both."""
    votes = {}
    for study in studies:
        for site in india_sites(study):
            city, state = clean_city(site.get("city")), clean_state(site.get("state"))
            if city and state:
                votes.setdefault(city, Counter())[state] += 1
    return {city: counts.most_common(1)[0][0] for city, counts in votes.items()}


# ---- The row of facts ----

def trial_row(study, city_states):
    p = study["protocolSection"]
    ident, design, eligibility = p["identificationModule"], p.get("designModule", {}), p.get("eligibilityModule", {})
    sites = india_sites(study)
    cities = sorted({clean_city(s.get("city")) for s in sites} - {None})
    states = sorted({clean_state(s.get("state")) or city_states.get(clean_city(s.get("city"))) for s in sites} - {None})
    all_countries = {s.get("country") for s in p.get("contactsLocationsModule", {}).get("locations", [])}
    interventions = p.get("armsInterventionsModule", {}).get("interventions", [])
    return {
        "nct_id": ident["nctId"],
        "title": ident.get("briefTitle") or ident.get("officialTitle") or ident["nctId"],
        "status": p["statusModule"]["overallStatus"],
        "study_type": design.get("studyType", ""),
        "phases": design.get("phases", []),
        "conditions": p.get("conditionsModule", {}).get("conditions", []),
        "interventions": [f"{i.get('type', 'OTHER').replace('_', ' ').capitalize()}: {i.get('name', '')}"
                          for i in interventions],
        "outcomes": [o.get("measure", "") for o in p.get("outcomesModule", {}).get("primaryOutcomes", [])],
        "sponsor": p.get("sponsorCollaboratorsModule", {}).get("leadSponsor", {}).get("name", ""),
        "sex": eligibility.get("sex", "ALL"),
        "min_age": eligibility.get("minimumAge", ""),
        "max_age": eligibility.get("maximumAge", ""),
        "enrollment": design.get("enrollmentInfo", {}).get("count"),
        "start_date": p["statusModule"].get("startDateStruct", {}).get("date", ""),
        "states": states,
        "cities": cities,
        "other_countries": len(all_countries - {"India", None}),
    }


# ---- The passages ----

def passages_of(study, row):
    """The texts that get searched and quoted: [{"section", "part", "body"}, ...]."""
    p = study["protocolSection"]
    found = [("overview", overview(row))]
    found += [("summary", piece) for piece in split_text(p.get("descriptionModule", {}).get("briefSummary", ""))]
    for section, text in split_eligibility(p.get("eligibilityModule", {}).get("eligibilityCriteria", "")):
        found += [(section, piece) for piece in split_text(text)]
    parts = Counter()
    passages = []
    for section, body in found:
        if not re.search(r"\w", body):
            continue                # a few records hold only a dash
        parts[section] += 1
        passages.append({"section": section, "part": parts[section], "body": body})
    return passages


def overview(row):
    """A short text put together here from the record's own fields, so the facts can be quoted too."""
    who = {"ALL": "all sexes", "FEMALE": "women only", "MALE": "men only"}.get(row["sex"], row["sex"].lower())
    ages = " to ".join(a for a in (row["min_age"], row["max_age"]) if a)
    if ages and not row["max_age"]:
        ages += " and older"
    elif ages and not row["min_age"]:
        ages = "up to " + ages
    cities = ", ".join(row["cities"][:8]) + (f" and {len(row['cities']) - 8} more" if len(row["cities"]) > 8 else "")
    lines = [
        row["title"],
        "Conditions: " + _cut("; ".join(row["conditions"]), 300) if row["conditions"] else "",
        "Interventions: " + _cut("; ".join(row["interventions"]), 300) if row["interventions"] else "",
        "Primary outcomes: " + _cut("; ".join(row["outcomes"]), 300) if row["outcomes"] else "",
        "Phase: " + (" and ".join(PHASES.get(ph, ph) for ph in row["phases"]) or "None (observational study)")
        + ". Status: " + STATUSES.get(row["status"], row["status"])
        + ". Study type: " + row["study_type"].capitalize() + ".",
        f"Open to: {who}" + (f", aged {ages}." if ages else "."),
        (f"Sites in India: {cities}. " if cities else "") + (f"Sponsor: {row['sponsor']}." if row["sponsor"] else ""),
    ]
    return "\n".join(line for line in lines if line)


EXCLUSION_HEADING = re.compile(r"(?im)^\W*(?:key |main |major |participant )?exclusion criteria\b[^\n]*$")
INCLUSION_HEADING = re.compile(r"(?i)^\W*(?:key |main |major |participant )?inclusion criteria\b[^\n]*\n")


def split_eligibility(text):
    """Most records write 'Inclusion Criteria:' then 'Exclusion Criteria:'. A few do not; those stay whole."""
    text = (text or "").strip()
    heading = EXCLUSION_HEADING.search(text)
    if not text:
        return []
    if not heading or not INCLUSION_HEADING.match(text):
        return [("eligibility", text)]
    inclusion = INCLUSION_HEADING.sub("", text[:heading.start()], count=1).strip()
    exclusion = text[heading.end():].strip()
    return [(name, part) for name, part in (("inclusion", inclusion), ("exclusion", exclusion)) if part]


def split_text(text, limit=PASSAGE_CHARS):
    """Cut a long text into pieces of at most `limit` characters, at line ends where possible."""
    pieces, current = [], ""
    for block in _blocks((text or "").strip(), limit):
        if current and len(current) + 1 + len(block) > limit:
            pieces.append(current)
            current = block
        else:
            current = f"{current}\n{block}" if current else block
    return pieces + ([current] if current else [])


def _blocks(text, limit):
    """Lines of the text; a line that is itself too long is cut at a sentence end, or else at a space."""
    for line in (line.strip() for line in text.splitlines()):
        while len(line) > limit:
            sentence_end, space = line.rfind(". ", limit // 2, limit), line.rfind(" ", 0, limit)
            cut = sentence_end + 1 if sentence_end > 0 else space if space > 0 else limit
            yield line[:cut].strip()
            line = line[cut:].strip()
        if line:
            yield line


def _cut(text, limit):
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " ..."
