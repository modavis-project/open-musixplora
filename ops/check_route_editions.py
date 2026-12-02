"""Verify the edition contract on one running replica before routing public traffic to it."""
import json
from pathlib import Path
from urllib.request import urlopen


def read(path):
    with urlopen("http://127.0.0.1:8080" + path, timeout=20) as response:
        return json.load(response)


def check():
    journal = json.loads(Path("/editions/published.json").read_bytes())
    directory = read("/api/v1/editions")
    expected = {e["number"]: key for key, e in journal["editions"].items()}
    observed = {e["number"]: e["id"] for e in directory["editions"]}
    if (directory.get("publication_model") != "explicit" or observed != expected
            or directory["current"] != journal["current"]
            or directory["component_aliases"] != journal["component_aliases"]
            or directory.get("reviews") != journal["reviews"]):
        raise ValueError("Target runtime cannot serve the complete current publication register")
    for item in directory["editions"]:
        entry = journal["editions"][item["id"]]
        if any(item.get(key) != entry.get(key) for key in ("issued", "semantic_id", "original_ids", "note", "deposit")):
            raise ValueError("Target runtime changes public metadata for edition " + str(item["number"]))
        revisions = item.get("package_revisions", [])
        if [r["id"] for r in revisions] != [r["id"] for r in entry["package_revisions"]]:
            raise ValueError("Target runtime cannot resolve a published package revision")
    for number, ident in expected.items():
        for selector in (str(number), ident):
            edition = read("/version/" + selector + "/api/v1/release")["edition"]
            if (edition["id"], edition["number"]) != (ident, number):
                raise ValueError("Lost public edition " + selector)
    if read("/api/v1/release")["edition"]["id"] != journal["current"]:
        raise ValueError("Default edition differs from published selection")
    print(f"Confirmed current selection and all {len(expected)} published editions.")


if __name__ == "__main__":
    check()
