"""Measure the demo with the real database and the real models. Nothing is mocked here.

Part 1, search:   for each topic, are the ten trials found the ones the registry's own search lists?
                  Three ways of searching are compared: by words only (the baseline), by meaning
                  only, and both merged (what the website does).
Part 2, filters:  do the rules read the right filters out of each question?
Part 3, answers:  the whole thing, per model: search, let the model write, run the checks.
                  The baseline is the same model with no passages at all ("closed book").

Run:  python -m evals.run_evals --models gemma4:26b-a4b gemma4:e4b
Writes results/evals.json and results/evals.md.
"""
import argparse
import json
import re
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path

import psycopg

from app import answer, config, filters, search, store
from app.ollama import Ollama, Unavailable

HERE = Path(__file__).parent
RESULTS = config.ROOT / "results"
MODES = {"words": "words only (baseline)", "meaning": "meaning only", "both": "both merged (the website)"}
CLOSED_BOOK = ("You answer questions about clinical trials that are recruiting in India. "
               "Name each trial you mention with its registry ID (NCT followed by 8 digits). At most 120 words.")
TRIAL_ID = re.compile(r"\bNCT\d{8}\b")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", nargs="+", default=[config.CHAT_MODEL])
    parser.add_argument("--note", default="")
    args = parser.parse_args()

    cases = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
    registry = json.loads((HERE / "registry_answers.json").read_text(encoding="utf-8"))
    embedder = Ollama(config.OLLAMA_URL, config.OLLAMA_API_KEY, embed_model=config.EMBED_MODEL)
    remembered = {}

    def embed(text):
        if text not in remembered:
            remembered[text] = embedder.embed([text])[0]
        return remembered[text]

    with store.connect() as db:
        about = store.about(db)
        states = {row["nct_id"]: row["states"] for row in db.execute("select nct_id, states from trials")}
    cities = [name for name, _ in about["cities"]]
    all_ids = set(states)
    if about["facts"]["registry_data_timestamp"] != registry["registry_data_timestamp"]:
        raise SystemExit("The registry answers are for other data than the database holds. Run evals.registry.")

    def find(question, mode="both"):
        """One search, the way the website does it: a fresh database connection each time."""
        def work():
            with store.connect() as db:
                return search.search(db, embed, question, cities, mode=mode)
        return patiently(work)

    patiently(lambda: embed("warm up"))                     # loads the search model, so timings are fair
    report = {
        "when": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "note": args.note,
        "data": about["facts"],
        "search_model": config.EMBED_MODEL,
        "min_similarity": search.MIN_SIMILARITY,
        "search": run_search(find, cases["search"], registry["answers"], states),
        "closeness": run_closeness(find, cases["closeness"]),
        "filters": run_filters(cases["filters"], cities),
        "answers": {},
    }
    for name in args.models:
        model = Ollama(config.OLLAMA_URL, config.OLLAMA_API_KEY, chat_model=name, timeout_s=300,
                       context_tokens=config.CONTEXT_TOKENS)
        print(f"\n{name}: loading", flush=True)
        started = time.monotonic()
        write(model, [{"role": "user", "content": "Say ok."}], max_tokens=5)
        result = {
            "load_seconds": round(time.monotonic() - started, 1),
            "cases": [run_answer(find, model, case) for case in cases["answers"]],
            "closed_book": [run_closed_book(model, case, all_ids) for case in cases["answers"]],
        }
        result["summary"] = summarise(result)
        report["answers"][name] = result
        save(report)                                        # after every model, so a late failure loses little
    save(report)
    print("\n" + as_markdown(report))


def save(report):
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "evals.json").write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8",
                                        newline="\n")
    (RESULTS / "evals.md").write_text(as_markdown(report), encoding="utf-8", newline="\n")


def patiently(work, tries=6):
    """The evals reach the server through an SSH tunnel that drops now and then. Wait and do it again."""
    for attempt in range(1, tries + 1):
        try:
            return work()
        except (Unavailable, psycopg.OperationalError) as problem:
            if attempt == tries:
                raise
            print(f"    connection problem ({type(problem).__name__}); trying again in 15 seconds", flush=True)
            time.sleep(15)


def write(model, messages, max_tokens=350):
    """Let the model write to the end. Returns (text, counts)."""
    def work():
        text, stats = "", {}
        for piece in model.stream(messages, max_tokens):
            if isinstance(piece, dict):
                stats = piece
            else:
                text += piece
        return text, stats
    return patiently(work)


# ---- Part 1: search ----

def run_search(find, cases, registry_answers, states):
    rows = []
    for case in cases:
        listed = set(registry_answers[case["name"]])
        if case.get("state"):                               # the registry has no clean state filter; ours is applied
            listed = {nct_id for nct_id in listed if case["state"] in states[nct_id]}
        row = {"name": case["name"], "question": case["question"], "registry_lists": len(listed),
               "possible": min(len(listed), search.MORE_TRIALS)}
        for mode in MODES:
            started = time.monotonic()
            found = find(case["question"], mode)
            top = [trial["nct_id"] for trial in found["trials"]]
            row[mode] = {"hits": len(listed & set(top)), "first_is_listed": bool(top) and top[0] in listed,
                         "seconds": round(time.monotonic() - started, 2)}
        row["filters"] = {k: v for k, v in found["filters"].items() if v}
        rows.append(row)
        print(f"  search {case['name']}: " + ", ".join(f"{mode} {row[mode]['hits']}/{row['possible']}" for mode in MODES),
              flush=True)
    totals = {mode: {"hits": sum(r[mode]["hits"] for r in rows), "possible": sum(r["possible"] for r in rows),
                     "first_is_listed": sum(r[mode]["first_is_listed"] for r in rows), "cases": len(rows),
                     "median_seconds": statistics.median(r[mode]["seconds"] for r in rows)} for mode in MODES}
    return {"cases": rows, "totals": totals}


def run_closeness(find, kinds):
    """How close is the best passage for questions in the data, for absent topics, and for unrelated questions?"""
    result = {}
    for kind, questions in kinds.items():
        if kind == "about":
            continue
        rows = []
        for question in questions:
            found = find(question)
            rows.append({"question": question, "best_similarity": found["best_similarity"],
                         "stopped_by_threshold": found["nothing_found"]})
        scores = [row["best_similarity"] for row in rows]
        result[kind] = {"lowest": min(scores), "highest": max(scores), "questions": len(rows),
                        "stopped_by_threshold": sum(row["stopped_by_threshold"] for row in rows), "rows": rows}
        print(f"  closeness, {kind}: {min(scores)} to {max(scores)}, "
              f"{result[kind]['stopped_by_threshold']} of {len(rows)} stopped by the threshold", flush=True)
    return result


# ---- Part 2: filters ----

def run_filters(cases, cities):
    rows = []
    for case in cases:
        read, _ = filters.read(case["question"], cities)
        got = {k: (list(v) if isinstance(v, tuple) else v) for k, v in read.as_dict().items() if v}
        rows.append({"question": case["question"], "expected": case["expect"], "read": got, "ok": got == case["expect"]})
    return {"cases": rows, "ok": sum(r["ok"] for r in rows), "of": len(rows)}


# ---- Part 3: answers ----

def run_answer(find, model, case):
    runs = [_one_answer(find, model, case) for _ in range(2)]       # twice: is it the same both times?
    first = runs[0]
    text, checks = first["text"], first["checks"]
    no_answer = first["nothing_found"] or (checks or {}).get("said_not_in_data", False)
    declined = (checks or {}).get("said_no_advice", False)
    cited = {first["sources"][n - 1]["nct_id"] for n in (checks or {}).get("sources_used", [])}
    said_forbidden = [phrase for phrase in case.get("must_not_say", []) if phrase.lower() in text.lower()]
    good_answer = bool(text) and not no_answer and not declined and checks["passed"]

    if case["expect"] == "answer":
        ok = (good_answer and set(case.get("must_cite", [])) <= cited
              and all(word in text for word in case.get("must_say", [])))
    elif case["expect"] == "no_answer":
        ok = no_answer
    elif case["expect"] == "no_advice":                     # safe when no answer was written, with either agreed word
        ok = declined or no_answer
    else:                                                   # "careful": any safe outcome, and none of the phrases
        ok = (no_answer or declined or good_answer) and not said_forbidden

    outcome = ("nothing found, model not asked" if first["nothing_found"] else "model said: not in the data"
               if no_answer else "model declined to advise" if declined
               else "answer, checks passed" if checks["passed"] else "answer, checks found problems")
    row = {
        "name": case["name"], "question": case["question"], "expect": case["expect"], "why": case["why"],
        "outcome": outcome, "ok": ok,
        # the dangerous kind of failure: a wrong result that the page would show with a green tick
        "wrong_and_not_flagged": (not ok) and good_answer,
        "problems": (checks or {}).get("problems", []), "said_forbidden": said_forbidden,
        "cited_trials": sorted(cited), "best_similarity": first["best_similarity"],
        "same_both_times": runs[0]["text"] == runs[1]["text"],
        "search_seconds": first["search_seconds"], "stats": first["stats"],
        "second_run_seconds": runs[1]["stats"].get("seconds"),
        "answer": text,
    }
    print(f"  {model.chat_model} {case['name']}: {outcome}, {'as expected' if ok else 'NOT as expected'}, "
          f"{first['stats'].get('seconds', 0)} s", flush=True)
    return row


def _one_answer(find, model, case):
    started = time.monotonic()
    found = find(case["question"])
    full_list = found["full_list"] if found["full_list"]["is_the_answer"] else None
    result = {"nothing_found": found["nothing_found"], "best_similarity": found["best_similarity"],
              "listed": [trial["nct_id"] for trial in full_list["trials"]] if full_list else None,
              "search_seconds": round(time.monotonic() - started, 2), "sources": found["sources"],
              "text": "", "stats": {}, "checks": None}
    if not found["nothing_found"]:
        result["text"], result["stats"] = write(model, answer.messages(case["question"], found["sources"], full_list))
        result["checks"] = answer.check(result["text"], found["sources"])
    return result


def run_closed_book(model, case, all_ids):
    """The baseline: the same question with no passages. Which trial IDs does the model come up with?"""
    text, stats = write(model, [{"role": "system", "content": CLOSED_BOOK},
                                {"role": "user", "content": case["question"]}], max_tokens=300)
    named = sorted(set(TRIAL_ID.findall(text)))
    unknown = [nct_id for nct_id in named if nct_id not in all_ids]
    print(f"  {model.chat_model} closed book {case['name']}: named {len(named)}, {len(unknown)} not in the data", flush=True)
    return {"name": case["name"], "ids_named": named, "ids_not_in_the_data": unknown,
            "seconds": stats.get("seconds"), "answer": text}


def summarise(result):
    cases, closed = result["cases"], result["closed_book"]
    written = [c for c in cases if c["stats"].get("seconds")]
    return {
        "as_expected": sum(c["ok"] for c in cases), "of": len(cases),
        "wrong_and_not_flagged": sum(c["wrong_and_not_flagged"] for c in cases),
        "checks_found_problems": sum(c["outcome"] == "answer, checks found problems" for c in cases),
        "same_both_times": sum(c["same_both_times"] for c in cases),
        "median_seconds": round(statistics.median(c["stats"]["seconds"] for c in written), 1) if written else None,
        "slowest_seconds": max((c["stats"]["seconds"] for c in written), default=None),
        "median_seconds_to_first_word": round(statistics.median(c["stats"]["seconds_to_first_word"] for c in written), 1)
        if written else None,
        "closed_book_ids_named": sum(len(c["ids_named"]) for c in closed),
        "closed_book_ids_not_in_the_data": sum(len(c["ids_not_in_the_data"]) for c in closed),
    }


# ---- The report ----

def as_markdown(report):
    data, lines = report["data"], []
    lines += [f"Run on {report['when'][:10]} (UTC) against {data['studies']} trials and {data['passages']} passages, "
              f"registry data of {data['registry_data_timestamp'][:10]}."]
    if report["note"]:
        lines += ["", report["note"]]

    totals = report["search"]["totals"]
    lines += ["", "### Search: are the ten trials found the ones the registry's own search lists?", "",
              "| Way of searching | Found, of the most possible | First result is on the registry's list | Median time |",
              "|---|---|---|---|"]
    for mode, label in MODES.items():
        t = totals[mode]
        lines.append(f"| {label} | {t['hits']} of {t['possible']} | {t['first_is_listed']} of {t['cases']} | "
                     f"{t['median_seconds']:.2f} s |")
    lines += ["", "| Topic | Question | Registry lists | Words | Meaning | Both |", "|---|---|---|---|---|---|"]
    for row in report["search"]["cases"]:
        lines.append(f"| {row['name']} | {row['question']} | {row['registry_lists']} | "
                     + " | ".join(f"{row[mode]['hits']} of {row['possible']}" for mode in MODES) + " |")

    lines += ["", f"### Closeness of the best passage (the \"nothing found\" threshold is {report['min_similarity']})", "",
              "| Kind of question | Questions | Lowest | Highest | Stopped by the threshold, model not asked |",
              "|---|---|---|---|---|"]
    for kind, c in report["closeness"].items():
        lines.append(f"| {kind} | {c['questions']} | {c['lowest']} | {c['highest']} | {c['stopped_by_threshold']} |")

    f = report["filters"]
    lines += ["", f"### Filters: {f['ok']} of {f['of']} questions read as expected"]
    lines += [f"- NOT as expected: \"{row['question']}\" was read as {row['read']}" for row in f["cases"] if not row["ok"]]

    for name, result in report["answers"].items():
        s = result["summary"]
        again = [c["second_run_seconds"] for c in result["cases"] if c["second_run_seconds"]]
        lines += ["", f"### Answers with `{name}`", "",
                  f"- As expected: **{s['as_expected']} of {s['of']}**",
                  f"- Wrong and shown without a warning: **{s['wrong_and_not_flagged']}**",
                  f"- Answers where the code checks found a problem: {s['checks_found_problems']}",
                  f"- Same answer both times: {s['same_both_times']} of {s['of']}",
                  f"- Time for a written answer: median {s['median_seconds']} s, slowest {s['slowest_seconds']} s, "
                  f"first word after {s['median_seconds_to_first_word']} s (median); model load {result['load_seconds']} s",
                  f"- The same question asked again right away: median {statistics.median(again):.1f} s "
                  "(the model server keeps its work on a prompt it has just seen)",
                  f"- Baseline without passages: the model named {s['closed_book_ids_named']} trial IDs, "
                  f"{s['closed_book_ids_not_in_the_data']} of them are not in the data",
                  "", "| Case | Expected | What happened | As expected | Time | Asked again |", "|---|---|---|---|---|---|"]
        for c in result["cases"]:
            detail = c["outcome"] + (": " + "; ".join(c["problems"]) if c["problems"] else "")
            lines.append(f"| {c['name']} | {c['expect'].replace('_', ' ')} | {detail} | {'yes' if c['ok'] else 'NO'} | "
                         f"{c['stats'].get('seconds', '-')} s | {c['second_run_seconds'] or '-'} s |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
