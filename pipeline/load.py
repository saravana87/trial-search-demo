"""Step 2 of 2: load the snapshot into Postgres.

Reads snapshot/trials.jsonl, cleans each study (app/records.py), asks the model
server for the search numbers of every passage (its "embedding"), and replaces
the tables in one transaction, so the website never sees a half-loaded state.

Embeddings are slow on a CPU (about four passages a second), so they are kept
in a local cache file. A second run only asks for passages whose text changed.

Run:  python -m pipeline.load
"""
import array
import hashlib
import json
import sqlite3
import time
from datetime import datetime, timezone

import psycopg

from app import config, records
from app.ollama import Ollama, Unavailable

SNAPSHOT = config.ROOT / "snapshot"
CACHE = config.ROOT / ".cache" / "embeddings.sqlite"
BATCH = 16

SCHEMA = """
drop table if exists passages, trials, about;

create table trials (
    nct_id          text primary key,
    title           text not null,
    status          text not null,
    study_type      text not null,
    phases          text[] not null,
    conditions      text[] not null,
    interventions   text[] not null,
    sponsor         text not null,
    sex             text not null,
    min_age         text not null,
    max_age         text not null,
    enrollment      integer,
    start_date      text not null,
    states          text[] not null,
    cities          text[] not null,
    other_countries integer not null
);

create table passages (
    id        integer primary key,
    nct_id    text not null references trials,
    section   text not null,
    part      integer not null,
    body      text not null,
    embedding vector(1024) not null,
    words     tsvector generated always as (to_tsvector('english', body)) stored
);
create index passages_words on passages using gin (words);

create table about (key text primary key, value text not null);
"""
TRIAL_COLUMNS = ["nct_id", "title", "status", "study_type", "phases", "conditions", "interventions", "sponsor",
                 "sex", "min_age", "max_age", "enrollment", "start_date", "states", "cities", "other_countries"]


def embedding_text(row, passage):
    """What the search numbers are made from: the passage with its trial's title on top, for context."""
    return f"{row['title']}\n{records.SECTIONS[passage['section']]}: {passage['body']}"


def embed_all(texts, model):
    """Embeddings for all texts, from the cache where possible."""
    CACHE.parent.mkdir(exist_ok=True)
    cache = sqlite3.connect(CACHE)
    cache.execute("create table if not exists embeddings (key text primary key, numbers blob not null)")
    keys = [hashlib.sha256(f"{model.embed_model}\n{text}".encode()).hexdigest() for text in texts]
    known = {key for (key,) in cache.execute("select key from embeddings")}
    missing = [(key, text) for key, text in dict(zip(keys, texts)).items() if key not in known]
    print(f"{len(texts)} passages, {len(missing)} need an embedding from the model server")
    started = time.monotonic()
    for start in range(0, len(missing), BATCH):
        batch = missing[start:start + BATCH]
        vectors = embed_patiently(model, [text for _, text in batch])
        cache.executemany("insert or replace into embeddings values (?, ?)",
                          [(key, array.array("f", vector).tobytes()) for (key, _), vector in zip(batch, vectors)])
        cache.commit()
        done = start + len(batch)
        if (start // BATCH) % 10 == 9 or done == len(missing):
            rate = done / (time.monotonic() - started)
            print(f"  {done} of {len(missing)}, {rate:.1f} a second, about {(len(missing) - done) / rate / 60:.0f} min left",
                  flush=True)
    found = dict(cache.execute("select key, numbers from embeddings"))
    return [array.array("f", found[key]).tolist() for key in keys]


def embed_patiently(model, texts, tries=6):
    """A long run over a network connection will see it drop now and then. Wait and ask again."""
    for attempt in range(1, tries + 1):
        try:
            return model.embed(texts)
        except Unavailable as problem:
            if attempt == tries:
                raise
            print(f"  {problem}; trying again in 15 seconds", flush=True)
            time.sleep(15)


def main():
    about = json.loads((SNAPSHOT / "about.json").read_text(encoding="utf-8"))
    studies = [json.loads(line) for line in open(SNAPSHOT / "trials.jsonl", encoding="utf-8")]
    city_states = records.learn_city_states(studies)
    rows = [records.trial_row(study, city_states) for study in studies]
    passages = [(row, passage) for study, row in zip(studies, rows) for passage in records.passages_of(study, row)]

    model = Ollama(config.OLLAMA_URL, config.OLLAMA_API_KEY, embed_model=config.EMBED_MODEL,
                   timeout_s=config.MODEL_TIMEOUT_S)
    vectors = embed_all([embedding_text(row, passage) for row, passage in passages], model)

    facts = {
        "studies": len(rows),
        "passages": len(passages),
        "registry_data_timestamp": about["registry_data_timestamp"],
        "downloaded_at": about["downloaded_at"],
        "embed_model": config.EMBED_MODEL,
        "loaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    with psycopg.connect(config.INGEST_DATABASE_URL) as db:           # one transaction: all or nothing
        db.execute(SCHEMA)
        with db.cursor().copy(f"copy trials ({', '.join(TRIAL_COLUMNS)}) from stdin") as copy:
            for row in rows:
                copy.write_row([row[column] for column in TRIAL_COLUMNS])
        with db.cursor().copy("copy passages (id, nct_id, section, part, body, embedding) from stdin") as copy:
            for number, ((row, passage), vector) in enumerate(zip(passages, vectors), start=1):
                numbers = "[" + ",".join(f"{x:.6f}" for x in vector) + "]"
                copy.write_row([number, row["nct_id"], passage["section"], passage["part"], passage["body"], numbers])
        db.cursor().executemany("insert into about values (%s, %s)", [(k, str(v)) for k, v in facts.items()])
    print(f"loaded {len(rows)} trials and {len(passages)} passages")


if __name__ == "__main__":
    main()
