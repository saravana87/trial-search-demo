"""Ask the registry's own search which trials it lists for each search case.

These lists are the reference the demo's search is measured against. I did not
write them and the demo's code plays no part in them. They are only valid for
the same registry data as the snapshot, so this script refuses to run when the
registry has moved on.

Run:  python -m evals.registry
"""
import json
import time
from pathlib import Path

import httpx

from pipeline.fetch import API, SNAPSHOT, WHICH

HERE = Path(__file__).parent


def main():
    about = json.loads((SNAPSHOT / "about.json").read_text(encoding="utf-8"))
    cases = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))["search"]
    answers = {}
    with httpx.Client(timeout=60, headers={"User-Agent": "trial-search-demo (python-httpx)"}) as client:
        now = client.get(API + "/version").json()["dataTimestamp"]
        if now != about["registry_data_timestamp"]:
            raise SystemExit(f"The registry now has data of {now}, the snapshot is of "
                             f"{about['registry_data_timestamp']}. Fetch the snapshot again first.")
        for case in cases:
            time.sleep(2.5)                                    # the registry limits how fast one may ask
            params = {**WHICH, **case["registry"], "fields": "NCTId", "pageSize": 1000}
            response = client.get(API + "/studies", params=params)
            response.raise_for_status()
            ids = sorted(s["protocolSection"]["identificationModule"]["nctId"] for s in response.json()["studies"])
            answers[case["name"]] = ids
            print(f"  {case['name']}: {len(ids)} trials")
    out = {"registry_data_timestamp": now, "which": WHICH, "answers": answers}
    (HERE / "registry_answers.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
