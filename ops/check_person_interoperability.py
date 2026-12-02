"""Verify three reviewed person handoffs using the numbered public APIs."""

import argparse
import json
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen


ORIGIN = "https://musixplora.modavis.org"
EDITION = 1
NAVIGATOR_ACTOR = "28S1-FV1N-N"
NAVIGATOR_API = f"https://navigator.modavis.org/api/entities/people/{NAVIGATOR_ACTOR}?view=summary"
CASES = (
    ("navigator", "k1159", "119038935", NAVIGATOR_API),
    ("rism", "b1310", "118505521", "https://rism.online/people/2530"),
    ("rism", "b1316", "11850553X", "https://rism.online/people/2539"),
)


def fetch(url, media_type="application/json"):
    request = Request(url, headers={"Accept": media_type, "User-Agent": "openMusiXplora interoperability check"})
    with urlopen(request, timeout=15) as response:
        return json.load(response)


def require(condition, explanation):
    if not condition:
        raise ValueError(explanation)


def navigator_id(payload):
    actor = payload["actor"]
    require(actor["mdvsId"] == "MDVS:ENTY:" + NAVIGATOR_ACTOR, "Navigator returned a different actor")
    evidence_ids = {row["value"] for row in actor["profile"]["identifiers"]
                    if row.get("scheme") == "extidtype:musixplora"
                    or (row.get("schemeLabel") or "").casefold() == "musixplora"}
    require(len(evidence_ids) == 1, "Navigator has no unambiguous original musiXplora ID")
    return evidence_ids.pop()


def rism_gnd(payload, source_url, value):
    require(payload["id"] == source_url and payload["type"] == "rism:Person",
            "RISM returned a different resource")
    expected_url = "https://d-nb.info/gnd/" + value
    require(any(entry.get("url") == expected_url and entry.get("value") == value
                for entry in payload["externalAuthorities"]["items"]),
            "RISM does not report this exact GND identifier")


def check_case(origin, edition, case, *, reference=False, get=fetch):
    partner, original_id, authority_value, source_url = case
    base = f"{origin}/version/{EDITION}/api/v1/"
    require(edition["number"] == EDITION, "Wrong data edition")
    if partner == "navigator":
        require(navigator_id(get(source_url)) == original_id, "Navigator lists a different original ID")
    else:
        rism_gnd(get(source_url, "application/ld+json"), source_url, authority_value)

    matches = None
    params = urlencode({"scheme": "GND", "value": authority_value})
    if partner == "rism" and not reference:
        matches = base + "person-matches?" + params
        result = get(matches)
        require(result["edition"] == edition["id"], "Authority lookup returned a different data edition")
        require(result["total"] == 1 and len(result["items"]) == 1, "Authority lookup is ambiguous or empty")
        item = result["items"][0]
        require(item["id"] == original_id, "Authority lookup returned a different original ID")
        require(any(reason.get("kind") == "authority" and reason.get("scheme") == "GND"
                    and reason.get("value") == authority_value
                    and any(row.get("evidence") for row in reason["assertions"])
                    for reason in item["matches"]), "Authority lookup omitted its supporting evidence")

    record = base + "entities/" + quote(original_id, safe="")
    payload = get(record)
    require(payload["id"] == original_id and payload["type"] == "Person", "Wrong type or original ID")
    require(payload["dataset_version"] == edition["catalogue"], "Wrong source component")
    citation = payload["links"]["citation"]
    require(urlsplit(citation).path == f"/version/{EDITION}/id/{quote(original_id, safe='')}",
            "Citation is missing its edition or original ID")
    assertions = get(record + "/identifiers?limit=100")["items"]
    evidence = sorted({href for item in assertions if item.get("scheme") == "GND"
                       and item.get("value") == authority_value for href in item.get("evidence", [])})
    require(evidence and all(urlsplit(href).path.startswith(f"/version/{EDITION}/api/v1/evidence/")
                             for href in evidence), "Missing or unpinned identifier evidence")
    sample = get(origin + urlsplit(evidence[0]).path)
    require(bool(sample.get("sha256") or sample.get("file_sha256") or sample.get("source_row") is not None),
            "Evidence did not resolve to a source row")
    return {
        "partner": partner, "partner_record": source_url, "id": original_id, "label": payload["label"],
        "edition": edition["id"], "citation": citation, "api": record, "lookup": matches, "evidence": evidence,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", default=ORIGIN, help="Catalogue origin serving Edition 1")
    parser.add_argument("--partner", choices=("all", "navigator", "rism"), default="all")
    parser.add_argument("--reference", action="store_true",
                        help="Check existing numbered records on an older service without person-matches")
    args = parser.parse_args()
    origin = args.origin.rstrip("/")
    edition = fetch(f"{origin}/version/{EDITION}/api/v1/release")["edition"]
    results, failures = [], []
    for case in CASES:
        if args.partner not in ("all", case[0]):
            continue
        try:
            results.append(check_case(origin, edition, case, reference=args.reference))
        except (OSError, KeyError, TypeError, ValueError) as error:
            failures.append({"partner": case[0], "id": case[1], "error": str(error)})
    print(json.dumps({"verified": results, "errors": failures}, ensure_ascii=False, indent=2))
    raise SystemExit(bool(failures))


if __name__ == "__main__":
    main()
