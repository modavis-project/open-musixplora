"""Reconcile the public Edition 1 person projections against the canonical POD actor table.

The public crosswalk accepts a unique native identifier or a unique, uncontested
authority identifier corroborated by a full name. All softer evidence is for review.
Run with --source catalogue.jsonl.gz --pod public-core.sqlite --output NEW_DIRECTORY.
"""
import argparse
from collections import Counter, defaultdict
from contextlib import closing, ExitStack
from dataclasses import dataclass, field
from difflib import SequenceMatcher
import gzip
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import tempfile
import unicodedata
from urllib.parse import quote

RELEASE = "mxp-ccf2f87a37d1fe24"
EDITION = "ed-3d4263b7e07af35d2133"
NATIVE = "musixplora"
STRONG = frozenset({"gnd", "wikidata", "viaf", "isni"})
SCHEMES = {"q": "wikidata", "wd": "wikidata", "d-nb": "gnd", "pnd": "gnd",
           "lc": "lccn", "lccn": "lccn", "cerl": "cerl", "musa": "musa"}
POD_ID = re.compile(r"MDVS:ENTY:[0-9A-Z]{4}-[0-9A-Z]{4}-[0-9A-Z]")
ROW_SHA = re.compile(r"[a-f0-9]{64}")
AUTH_PATTERNS = {"gnd": r"[0-9]{4,11}-?[0-9X]", "wikidata": r"Q[1-9][0-9]*",
                 "viaf": r"[1-9][0-9]*", "isni": r"[0-9]{15}[0-9X]",
                 "cerl": r"cnp[0-9]+", "musa": r"[0-9]+", "lccn": r"[a-z]{1,3}[0-9]+"}
EVIDENCE = re.compile(r"(?:/version/1)?/api/v1/evidence/([0-9a-f]{24}-[0-9]+)")
MASTER = "master"
URL_BASE = "https://musixplora.modavis.org/version/1"
LIMIT = 5


def normalized_name(text):
    folded = unicodedata.normalize("NFKD", text.casefold())
    folded = "".join(ch for ch in folded if not unicodedata.combining(ch))
    return " ".join(re.findall(r"[^\W_]+", folded, re.UNICODE))


def full_name(text):
    words = text.split()
    return len(words) >= 2 and sum(len(word) > 1 for word in words) >= 2


def name_forms(label, rows):
    """Keep family and given parts paired. Never use a surname by itself to merge."""
    values = {label} if label else set()
    parts = defaultdict(list)
    for row in rows:
        if isinstance(row, str):
            values.add(row)
            continue
        value = row.get("value")
        if not isinstance(value, str) or not value.strip():
            continue
        if row.get("component") in ("given_name", "family_name"):
            parts[row["component"]].append(value)
        else:
            values.add(value)
    # Large variant lists are attested, but a cross-product is only a blocking
    # device. Use the primary partner for the long tail.
    families = list(dict.fromkeys(parts["family_name"]))
    for i, given in enumerate(dict.fromkeys(parts["given_name"])):
        for j, family in enumerate(families):
            if i == 0 or j == 0 or (i < 6 and j < 6):
                values.add(given + " " + family)
    variants = set()
    for value in values:
        if value.count(",") == 1:
            surname, given = value.split(",")
            variants.add(normalized_name(given + " " + surname))
        variants.add(normalized_name(value))
    return {name for name in variants if full_name(name) and len(name) <= 200}


def key_for(scheme, value):
    if not isinstance(scheme, str) or not isinstance(value, (str, int)):
        return None
    scheme = scheme.casefold().split(":")[-1].removeprefix("mxp_")
    scheme = SCHEMES.get(scheme, scheme)
    value = str(value).strip()
    if scheme == "wikidata":
        value = "Q" + value.upper().removeprefix("Q")
    elif scheme == "isni":
        value = value.replace(" ", "").replace("-", "").upper()
    elif scheme == "gnd":
        value = value.upper()
    elif scheme == "lccn":
        value = value.replace(" ", "").casefold()
    pattern = AUTH_PATTERNS.get(scheme)
    return (scheme, value) if pattern and re.fullmatch(pattern, value) else None


def source_uri(identifier):
    return URL_BASE + "/id/" + quote(identifier, safe="")


def source_evidence(row):
    return sorted({URL_BASE + "/api/v1/evidence/" + match.group(1)
                   for entry in row.get("evidence", []) if isinstance(entry, str)
                   and (match := EVIDENCE.fullmatch(entry))})


@dataclass
class Source:
    id: str
    label: str
    status: str
    names: set
    keys: dict
    dates: dict
    work_places: set
    organ_maker: bool


def source_person(document):
    profile = document.get("profile", document)
    if profile.get("type") != "Person":
        return None
    if profile.get("dataset_version", RELEASE) != RELEASE or profile.get("catalogue_edition", EDITION) != EDITION:
        raise ValueError("Wrong source edition")
    identifier, label = profile["id"], profile["label"]
    statements = defaultdict(list)
    for row in document.get("statements", []):
        statements[row.get("category")].append(row)
    keys = defaultdict(set)
    for row in document.get("identifiers", profile.get("authorities", profile.get("identifiers", []))):
        key = key_for(row.get("scheme"), row.get("value"))
        if key:
            keys[key].update(source_evidence(row))
    dates = defaultdict(list)
    for row in statements["date"] or profile.get("dates", []):
        start, end = row.get("earliest", ""), row.get("latest", "")
        if row.get("type") in ("birth", "death") and isinstance(start, str) and isinstance(end, str):
            if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", start) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", end) and start <= end:
                dates[row["type"]].append((int(start[:4]), int(end[:4])))
    places = {normalized_name(row["label"]) for row in statements["place"] or profile.get("places", [])
              if isinstance(row.get("label"), str) and (row.get("controlled_term", {}).get("id") == "/vocab/place-role/3."
              or row.get("role") == "place of activity")}
    maker = bool(profile.get("organMaker")) or any(
        row.get("controlled_term", {}).get("id") == "/vocab/music-occupation/18.05.02."
        for row in statements["classification"] or profile.get("classifications", []))
    names = name_forms(label if label != identifier else "", statements["name"] or profile.get("names", []))
    return Source(identifier, label, profile.get("record_status", profile.get("status", "")), names, dict(keys), dict(dates), places, maker)


@dataclass
class Target:
    id: str
    label: str
    names: set = field(default_factory=set)
    keys: dict = field(default_factory=lambda: defaultdict(set))
    native: dict = field(default_factory=lambda: defaultdict(set))
    dates: dict = field(default_factory=lambda: defaultdict(list))
    events: list = field(default_factory=list)


def pod_targets(db):
    targets, native = {}, defaultdict(set)
    blocked_keys = defaultdict(set)
    for rid, label, uri in db.execute("select mdvs_id,label,canonical_uri from actor where lower(actor_type)='person'"):
        if not POD_ID.fullmatch(rid) or uri != "https://w3id.org/modavis/entity/" + rid.split(":")[-1]:
            raise ValueError("Unrecognised canonical person URI: " + rid)
        targets[rid] = Target(rid, label, name_forms(label, []))
    sql = """select a.actor_mdvs_id,n.display_name,n.given_name,n.middle_names,n.family_name
             from actor_name a join structured_name n using(name_mdvs_id)"""
    for rid, display, given, middle, family in db.execute(sql):
        if rid in targets:
            values = [display or "", " ".join(x for x in (given, middle, family) if x),
                      " ".join(x for x in (given, family) if x)]
            targets[rid].names.update(name_forms("", values))
    for rid, alias in db.execute("select canonical_mdvs_id,alias_label from actor_alias where alias_label is not null"):
        if rid in targets:
            targets[rid].names.update(name_forms(alias, []))
    # Count owners across ALL POD actor types. A person's identifier reused by a
    # workshop, family or unresolved actor must prevent a new authority-only link.
    for rid, scheme, value, assertion, row_hash in db.execute("""
        select actor_mdvs_id,scheme_code,identifier_value,identifier_mdvs_id,row_sha256
        from actor_external_identifier"""):
        if scheme == "extidtype:musixplora":
            native[value].add(rid)
            if rid in targets:
                if not ROW_SHA.fullmatch(row_hash or ""):
                    raise ValueError("Invalid POD native-identifier evidence checksum")
                targets[rid].native[value].add(assertion)
        elif key := key_for(scheme, value):
            blocked_keys[key].add(rid)
            if rid in targets:
                targets[rid].keys[key].add(assertion)
    for rid, code, lo, hi in db.execute("""select actor_mdvs_id,anchor_code,start_year,end_year
        from actor_temporal_assertion where anchor_code in ('anchetype:birth','anchetype:death')"""):
        if rid in targets and isinstance(lo, int) and isinstance(hi, int) and 1 <= lo <= hi <= 2200:
            targets[rid].dates[code.split(":")[-1]].append((lo, hi))
    # Only explicit participation at an event; sharing the same organ cannot
    # attribute another event to the person. The organ label supplies review
    # context only. A present-day location can differ from its historical site.
    rows = db.execute("""select e.event_id,e.source_key,e.date_values_json,c.participants_json,o.label
        from documented_event_context c join documented_event e using(event_id)
        join organ o on o.mdvs_id=e.organ_mdvs_id where c.participants_json <> '[]'""")
    for event_id, origin, dates_json, participants_json, organ_label in rows:
        if not origin or "musixplora" in origin.casefold():
            continue
        actors = {p.get("targetId") for p in json.loads(participants_json) if isinstance(p, dict)}
        if not actors.intersection(targets.keys()):
            continue
        years = [r["startYear"] for r in json.loads(dates_json)
                 if isinstance(r, dict) and isinstance(r.get("startYear"), int)
                 and 500 <= r["startYear"] <= 2200]
        if years:
            parts = frozenset(normalized_name(part) for part in organ_label.split(","))
            for rid in actors:
                if rid in targets:
                    targets[rid].events.append((event_id, origin, min(years), max(years), parts))
    return targets, native, blocked_keys


def conflicts(source, target):
    reasons = []
    for scheme in sorted(STRONG):
        left = {value for kind, value in source.keys if kind == scheme}
        right = {value for kind, value in target.keys if kind == scheme}
        if left and right and left != right:
            reasons.append("different-or-additional-" + scheme)
    for kind in ("birth", "death"):
        left, right = source.dates.get(kind), target.dates.get(kind)
        if left and right and all(b < c or d < a for a, b in left for c, d in right):
            reasons.append("disjoint-" + kind + "-years")
    return reasons


def event_context(source, target):
    # Return only cited events and agreement signals to the review model; personal
    # chronological and geographical biographical assertions never enter a packet.
    start = min((int(a) for a, _ in source.dates.get("birth", [])), default=None)
    end = max((int(b) for _, b in source.dates.get("death", [])), default=None)
    selected = []
    for event_id, origin, lo, hi, places in target.events:
        in_range = start is not None and end is not None and start <= lo <= hi <= end
        shared_place = bool(source.work_places & places)
        if in_range or shared_place:
            selected.append((shared_place, in_range, event_id, origin))
    selected.sort(key=lambda t: (-sum(t[:2]), -int(t[0]), t[2]))
    return [{"ref": "https://navigator.modavis.org/events/" + quote(event_id, safe=""),
             "source": origin, "within_source_lifespan": dates, "organ_label_contains_activity_place": place}
            for place, dates, event_id, origin in selected[:2]]


def signatures(name):
    words = name.split()
    if len(words) < 2:
        return set()
    # Full-name approximate comparisons are blocked by a surname with at most
    # one character deleted plus first initial. They can only produce review rows.
    first, last = words[0], words[-1]
    if len(last) < 3 or len(last) > 35:
        return set()
    return {(first[0], last), *((first[0], last[:i] + last[i+1:]) for i in range(len(last)))}


def compare(source, target, direct, source_keys, target_keys, matching_names):
    shared = set(source.keys).intersection(target.keys)
    reasons = conflicts(source, target)
    if set(target.native) - {source.id}:
        reasons.append("target-has-different-musixplora-id")
    for key in sorted(shared):
        if key[0] in STRONG and (len(source_keys[key]) != 1 or len(target_keys[key]) != 1):
            reasons.append("reused-" + key[0])
    strong = {k for k in shared if k[0] in STRONG}
    # Two distinct strong values leading to different people must be reviewed,
    # even when only one person happens to have the same normalized full name.
    if any(target_keys.get(key, set()) - {target.id} for key in source.keys if key[0] in STRONG):
        reasons.append("authority-points-to-another-actor")
    anchors = [source_uri(source.id)]
    if direct:
        anchors.extend(sorted(target.native[source.id]))
    for key in ([] if direct else sorted(shared)):
        scheme, value = key
        anchors.append(scheme.upper() + ":" + value)
        anchors.extend(sorted(target.keys[key]))
        anchors.extend(sorted(source.keys[key])[:1])
    method = None
    if direct and not (set(target.native) - {source.id}):
        method = "pod-original-identifier"
    elif matching_names and strong and not reasons and source.status == MASTER:
        # Distinct source records may point at different authority schemes on
        # the same actor. Requiring a unique reverse claimant catches this
        # cross-scheme collision even when each individual identifier is unique.
        claimants = set().union(*(source_keys.get(k, set()) for k in target.keys if k[0] in STRONG))
        if claimants == {source.id}:
            method = "unique-authority-and-full-name"
        else:
            reasons.append("different-source-claims-target")
    return method, list(dict.fromkeys(anchors)), sorted(set(reasons))


def candidates_for(source, targets, native, all_target_keys, source_keys, name_index, spelling_index):
    ids = set(native.get(source.id, ()))
    for key in source.keys:
        ids.update(all_target_keys.get(key, ()))
    for name in source.names:
        ids.update(name_index.get(name, ()))
    direct_targets = native.get(source.id, set())
    fuzzy_score = {}
    if source.status == MASTER and not bool(direct_targets):
        for name in sorted(source.names):
            spellings = set().union(*(spelling_index.get(sig, ()) for sig in signatures(name)))
            for spelling in spellings:
                if spelling != name and abs(len(name) - len(spelling)) <= 3:
                    score = SequenceMatcher(None, name, spelling, autojunk=False).ratio()
                    if score >= 0.88:
                        fuzzy_score[spelling] = max(score, fuzzy_score.get(spelling, 0))
        # Narrower names and spellings may suggest alternatives but cannot create
        # a public equivalence. Do not silently truncate the number of proposals.
        for spelling in fuzzy_score:
            ids.update(name_index[spelling])
    results = []
    for tid in sorted(ids.intersection(targets)):
        target = targets[tid]
        exact = bool(source.names.intersection(target.names))
        direct = direct_targets == {tid}
        method, evidence, reasons = compare(source, target, direct, source_keys, all_target_keys, exact)
        if direct_targets and not direct:
            method = None
            reasons.append("native-id-has-competing-target")
        if source.status != MASTER:
            method = None
            reasons.append("source-is-not-a-master-record")
        context = event_context(source, target) if not method else []
        shared = sorted(set(source.keys).intersection(target.keys))
        approximate_score = max((fuzzy_score.get(n, 0) for n in target.names), default=0)
        score = (int(bool(method)), int(direct), sum(key[0] in STRONG for key in shared),
                 len(shared), int(exact), int(bool(context)), approximate_score)
        signals = []
        if exact:
            signals.append("matched-full-name")
        elif approximate_score:
            signals.append("approximate-full-name")
        if source.organ_maker:
            signals.append("source-occupation-organ-builder")
        if direct:
            signals.append("explicit-original-id")
        elif source.id in target.native:
            signals.append("contested-original-id")
        if any(key[0] in STRONG for key in shared):
            signals.append("shared-authority-identifier")
        results.append((score, {"target_id":tid,"target_label":target.label,"method":method,
                                "evidence":evidence,"signals":signals,"conflicts":sorted(set(reasons)),
                                "matched_name_forms":sorted(source.names & target.names)[:3],
                                "target_uri":"https://w3id.org/modavis/entity/" + tid.split(":")[-1],
                                "documented_events":context}))
    results.sort(key=lambda pair: (tuple(-v for v in pair[0]), pair[1]["target_id"]))
    return [candidate for _, candidate in results]


def write_jsonl(stream, row):
    stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n")


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def run(pod, source_path, output):
    if output.exists():
        raise FileExistsError(output)
    opener = gzip.open if source_path.name.endswith(".gz") else open
    sources, source_keys = {}, defaultdict(set)
    with opener(source_path, "rt", encoding="utf-8") as stream:
        for line in stream:
            src = source_person(json.loads(line))
            if src:
                if src.id in sources:
                    raise ValueError("Duplicate original person ID: " + src.id)
                sources[src.id] = src
                for key in src.keys:
                    source_keys[key].add(src.id)
    if not sources:
        raise ValueError("No person records in public input")
    with closing(sqlite3.connect(pod.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        targets, native, target_keys = pod_targets(db)
    if not targets:
        raise ValueError("POD contains no canonical persons")
    name_index, spelling_index = defaultdict(set), defaultdict(set)
    for target in targets.values():
        for name in target.names:
            name_index[name].add(target.id)
    for name in name_index:
        for sig in signatures(name):
            spelling_index[sig].add(name)
    counts, maker_counts, warnings = Counter(), Counter(), Counter()
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "rows"
        stage.mkdir()
        with ExitStack() as stack:
            files = {f:stack.enter_context((stage / (f+".jsonl")).open("w", encoding="utf-8"))
                     for f in ("accepted", "review", "outcomes")}
            for src in sorted(sources.values(), key=lambda s:s.id):
                rows = candidates_for(src, targets, native, target_keys, source_keys, name_index, spelling_index)
                choices = [r for r in rows if r["method"]]
                if len(choices) == 1:
                    candidate = choices[0]
                    outcome = candidate["method"]
                    warnings.update(candidate["conflicts"])
                    write_jsonl(files["accepted"], {"source_id": src.id, "source_type":"Person",
                                "target_id":candidate["target_id"], "target_label":candidate["target_label"],
                                "relation":"identity","method":outcome,"evidence":candidate["evidence"]})
                elif rows:
                    outcome = "review"
                    for row in rows:
                        row.pop("method")
                    write_jsonl(files["review"], {"source_id":src.id,"source_type":"Person","source_label":src.label,
                                "source_status":src.status, "candidate_count":len(rows),"candidates":rows[:LIMIT]})
                elif native.get(src.id):
                    outcome = "native-id-on-non-person-actor"
                else:
                    outcome = "no-candidate"
                write_jsonl(files["outcomes"], {"source_id":src.id,"source_type":"Person","outcome":outcome,
                            "candidate_count":len(rows),"organ_maker":src.organ_maker, "source_status":src.status})
                counts[outcome] += 1
                if src.organ_maker:
                    maker_counts[outcome] += 1
        receipt = {"schema":"openmxp-person-reconciliation/1","edition":EDITION,"source_component":RELEASE,
                   "source_persons":len(sources),"pod_persons":len(targets),"outcomes":dict(counts),
                   "organ_maker_outcomes":dict(maker_counts),"existing_link_authority_warnings":dict(warnings),
                   "source_sha256":sha256(source_path),"worker_sha256":sha256(__file__),
                   "output_sha256":{p.name:sha256(p) for p in sorted(stage.glob("*.jsonl"))}}
        (stage/"receipt.json").write_text(json.dumps(receipt,sort_keys=True,indent=2)+"\n", encoding="utf-8")
        stage.rename(output)
    print(json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--pod", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    run(args.pod, args.source, args.output)
