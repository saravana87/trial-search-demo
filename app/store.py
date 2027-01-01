"""Every SQL statement of the website is in this file. All of them only read.

The tables are made by pipeline/load.py. The website connects with a database
login that has no right to change anything, so even a mistake here could not
alter the data.
"""
import psycopg
from psycopg.rows import dict_row

from . import config

PASSAGE = "p.id, p.nct_id, p.section, p.part, p.body"
# What a trial names: its title, conditions and treatments, as word stems. Two things need care:
#   - "Obesity without type 2 diabetes" is not about diabetes, so the title is cut at "without". "With or without
#     drug X" is about drug X, so there it is not.
#   - Postgres reads "Placebo/dapagliflozin" as one word and "BMS-986454" as a word and a negative number, so both
#     signs become spaces.
NAMES = r"""to_tsvector('english', translate(
    regexp_replace(regexp_replace(t.title, '\mwith\s*(or|and|,|/)\s*without\M', ' ', 'gi'), '\mwithout\M.*', '', 'i')
    || ' ; ' || array_to_string(t.conditions, ' ; ') || ' ; ' || array_to_string(t.interventions, ' ; '), '/-', '  '))"""


def connect():
    return psycopg.connect(config.DATABASE_URL, connect_timeout=5, row_factory=dict_row)


def _where(filters):
    """The filters as SQL conditions on the trials table (t). Values always travel as parameters."""
    conditions, values = ["true"], []
    if filters.status:
        conditions.append("t.status = %s")
        values.append(filters.status)
    if filters.phase:
        conditions.append("%s = any(t.phases)")
        values.append(filters.phase)
    if filters.state:
        conditions.append("%s = any(t.states)")
        values.append(filters.state)
    if filters.city:
        conditions.append("%s = any(t.cities)")
        values.append(filters.city)
    if filters.trial_ids:
        conditions.append("t.nct_id = any(%s)")
        values.append(list(filters.trial_ids))
    return " and ".join(conditions), values


def count_trials(db, filters):
    where, values = _where(filters)
    return db.execute(f"select count(*) as n from trials t where {where}", values).fetchone()["n"]


def by_meaning(db, vector, filters, limit):
    """Passages closest in meaning to the question. <=> is pgvector's cosine distance."""
    where, values = _where(filters)
    numbers = "[" + ",".join(f"{x:.6f}" for x in vector) + "]"
    return db.execute(
        f"select {PASSAGE}, 1 - (p.embedding <=> %s::vector) as similarity"
        f" from passages p join trials t using (nct_id) where {where}"
        " order by p.embedding <=> %s::vector limit %s", [numbers, *values, numbers, limit]).fetchall()


def by_words(db, text, filters, limit):
    """Passages that share words with the question (Postgres full-text search, any of the words)."""
    where, values = _where(filters)
    return db.execute(
        "with q as (select replace(plainto_tsquery('english', %s)::text, '&', '|')::tsquery as query)"
        f" select {PASSAGE}, ts_rank(p.words, q.query) as rank"
        f" from q, passages p join trials t using (nct_id) where {where} and p.words @@ q.query"
        " order by rank desc, p.id limit %s", [text, *values, limit]).fetchall()


def all_words_in_one_passage(db, text, filters):
    """True when at least one passage holds every word of the text (word stems; filler words do not count)."""
    where, values = _where(filters)
    return db.execute(
        "select exists(select 1 from passages p join trials t using (nct_id)"
        f" where {where} and p.words @@ plainto_tsquery('english', %s)) as found", [*values, text]).fetchone()["found"]


def newest_overviews(db, filters, limit):
    """For a pure filter question: the overview passage of the most recently registered trials."""
    where, values = _where(filters)
    return db.execute(
        f"select {PASSAGE} from passages p join trials t using (nct_id)"
        f" where {where} and p.section = 'overview' order by p.nct_id desc limit %s", [*values, limit]).fetchall()


def named_by_any(db, queries):
    """For each word query: does any trial name it in its title, conditions or treatments?"""
    checks = ", ".join("bool_or(n.names @@ to_tsquery('english', %s))" for _ in queries)
    return db.execute(f"select array[{checks}] as found from (select {NAMES} as names from trials t) as n",
                      list(queries)).fetchone()["found"]


def full_list(db, query, filters):
    """The IDs of ALL trials that pass the filters and name the words, newest first. No query: the filters decide."""
    where, values = _where(filters)
    if query:
        where, values = f"{where} and {NAMES} @@ to_tsquery('english', %s)", [*values, query]
    return [row["nct_id"] for row in db.execute(f"select t.nct_id from trials t where {where} order by t.nct_id desc", values)]


def trials(db, nct_ids):
    rows = db.execute("select nct_id, title, status, study_type, phases, conditions, sponsor, states, cities"
                      " from trials where nct_id = any(%s)", [list(nct_ids)]).fetchall()
    return {row["nct_id"]: row for row in rows}


def about(db):
    """Where the data came from and what can be filtered on, with counts."""
    facts = {row["key"]: row["value"] for row in db.execute("select key, value from about")}

    def counts(sql):
        return [[row["name"], row["n"]] for row in db.execute(sql)]

    return {
        "facts": facts,
        "statuses": counts("select status as name, count(*) as n from trials group by 1 order by 2 desc"),
        "phases": counts("select phase as name, count(*) as n from trials, unnest(phases) as phase"
                         " where phase <> 'NA' group by 1 order by 1"),
        "states": counts("select state as name, count(*) as n from trials, unnest(states) as state"
                         " group by 1 order by 1"),
        "cities": counts("select city as name, count(*) as n from trials, unnest(cities) as city"
                         " group by 1 having count(*) >= 3 order by 1"),
    }
