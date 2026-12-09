"""Step 1 of 2: download the snapshot from ClinicalTrials.gov.

The registry has a public API that needs no key. This script asks for every
study that has a site in India and is recruiting or about to, and saves the
answer as it came, one study per line, in snapshot/trials.jsonl.

Names, phone numbers and emails of study contacts are in the registry too.
They are not asked for, so they are never on this machine.

Run:  python -m pipeline.fetch
"""
import json
from datetime import datetime, timezone
from pathlib import Path

import httpx

API = "https://clinicaltrials.gov/api/v2"
SNAPSHOT = Path(__file__).resolve().parent.parent / "snapshot"

# Which studies. The same two settings are used again when the evals ask the registry for its own answers.
WHICH = {
    "query.locn": "AREA[LocationCountry]India",
    "filter.overallStatus": "RECRUITING|NOT_YET_RECRUITING",
}

# Which parts of each study. Nothing about contact people.
FIELDS = [
    "NCTId", "BriefTitle", "OfficialTitle", "OverallStatus", "StudyType", "Phase",
    "Condition", "Keyword", "InterventionType", "InterventionName",
    "BriefSummary", "EligibilityCriteria", "Sex", "MinimumAge", "MaximumAge",
    "PrimaryOutcomeMeasure", "EnrollmentCount", "StartDate", "LastUpdatePostDate",
    "LeadSponsorName", "LocationCity", "LocationState", "LocationCountry",
]


def ask(client, path, params=None):
    response = client.get(API + path, params=params)
    response.raise_for_status()
    return response.json()


def main():
    with httpx.Client(timeout=60, headers={"User-Agent": "trial-search-demo (python-httpx)"}) as client:
        version = ask(client, "/version")
        studies, token = [], None
        while True:
            params = {**WHICH, "fields": ",".join(FIELDS), "pageSize": 200, "countTotal": "true"}
            if token:
                params["pageToken"] = token
            page = ask(client, "/studies", params)
            studies += page["studies"]
            token = page.get("nextPageToken")
            print(f"  {len(studies)} studies so far")
            if not token:
                break

    studies.sort(key=lambda s: s["protocolSection"]["identificationModule"]["nctId"])
    SNAPSHOT.mkdir(exist_ok=True)
    with open(SNAPSHOT / "trials.jsonl", "w", encoding="utf-8", newline="\n") as out:
        for study in studies:
            out.write(json.dumps(study, ensure_ascii=False, separators=(",", ":")) + "\n")
    about = {
        "source": "ClinicalTrials.gov, public API v2",
        "which": WHICH,
        "fields": FIELDS,
        "studies": len(studies),
        "registry_data_timestamp": version["dataTimestamp"],
        "registry_api_version": version["apiVersion"],
        "downloaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    (SNAPSHOT / "about.json").write_text(json.dumps(about, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"saved {len(studies)} studies, registry data of {version['dataTimestamp']}")


if __name__ == "__main__":
    main()
