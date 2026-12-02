"""Private evidence triage for GPU person leads excluded from the Edition 1 supplement."""

import argparse
import gzip
import json
import sqlite3
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import quote

if __package__:
    from . import people
else:
    import people

BASELINE = "7a1a6f54e452255222063dd31c4b69e3d4b99abc170d5bfcc1f160443bfa9f0b"
GROUPS = (
    "shared-authority",
    "dated-event-and-activity-place",
    "work-at-activity-place",
    "attested-name-and-organ-work",
)


def rows(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            yield json.loads(line)


def attribution(source, target, works):
    start = min((a for a, _ in source.dates.get("birth", [])), default=None)
    end = max((b for _, b in source.dates.get("death", [])), default=None)
    dates_and_place, outside = [], []
    for event, origin, lo, hi, places in target.events:
        ref = "https://navigator.modavis.org/events/" + quote(event, safe="")
        if (start is not None and hi < start) or (end is not None and lo > end):
            outside.append(ref)
        elif (
            start is not None
            and end is not None
            and start <= lo <= hi <= end
            and places & source.work_places
        ):
            dates_and_place.append(ref)
    nearby = [url for url, places in works if places & source.work_places]
    return sorted(set(dates_and_place)), sorted(set(nearby)), sorted(set(outside))


def inspect_pair(source, target, works, source_keys, target_keys, craft):
    shared = source.keys.keys() & target.keys.keys()
    same_name = bool(source.names & target.names)
    reasons = people.conflicts(source, target)
    if target.native and set(target.native) != {source.id}:
        reasons.append("target-records-another-original-id")
    if any(
        target_keys.get(key, set()) - {target.id}
        for key in source.keys
        if key[0] in people.STRONG
    ):
        reasons.append("source-authority-points-to-another-target")
    if any(
        source_keys.get(key, set()) - {source.id}
        for key in target.keys
        if key[0] in people.STRONG
    ):
        reasons.append("target-authority-points-to-another-source")
    events, nearby, outside = attribution(source, target, works)
    if outside:
        reasons.append("named-event-outside-source-lifespan")
    keys = [k + ":" + v for k, v in sorted(shared) if k in people.STRONG]
    if reasons:
        group = "conflict"
    elif keys:
        group = GROUPS[0]
    elif events:
        group = GROUPS[1]
    elif nearby:
        group = GROUPS[2]
    elif same_name and craft and works:
        group = GROUPS[3]
    else:
        group = "lexical-only"
    return group, {
        "agrees_with_attested_full_name": same_name,
        "public_instrument_craft": craft,
        "authorities": keys,
        "named_events_at_activity_place": events[:3],
        "org_at_activity_place": nearby[:3],
        "target_instruments": sorted({url for url, _ in works})[:2],
        "conflicts": sorted(set(reasons)),
        "conflicting_named_events": outside[:2],
    }


def audit(root, job, out, held, limit, *, before_inference=False):
    gpu = root / "runs" / ("gpu-" + job)
    leads = gpu / "lexical-leads.jsonl.gz"
    assembled = root / "runs/edition-1-navigator/accepted.jsonl"
    if people.sha256(assembled) != BASELINE:
        raise ValueError("This audit requires the exact 1,209-person draft supplement")
    baseline = {
        r["source_id"]: r["target_id"]
        for r in rows(assembled)
        if r["source_type"] == "Person"
    }
    reverse = set(baseline.values())
    if len(baseline) != 1209 or len(reverse) != 1209:
        raise ValueError("The reference person concordance must be one-to-one")
    receipt = json.loads((gpu / "retrieval.json").read_text())
    if str(receipt["job"]) != job or receipt["input_sha256"] != {
        "public_core": "fba89816c5a02c268b559d2b356c712b01e0fd890a11973b8f8e39989506c67e",
        "catalogue": "07b7c33c996c10bc32e4c42086cd6fab2912acb5cc4c6a8b7a78214ae25ee927",
    }:
        raise ValueError("Unexpected public retrieval inputs or job number")
    excluded = {(r["source_id"], r["target_id"]) for r in rows(held)}
    unresolved = {
        r["source_id"]: {c["target_id"] for c in r["candidates"]}
        for r in rows(root / "runs/people/review.jsonl")
    }
    outcomes = {
        r["source_id"]: r["outcome"] for r in rows(root / "runs/people/outcomes.jsonl")
    }
    votes = defaultdict(list)
    if not before_inference:
        for r in rows(gpu / "triage.jsonl"):
            for prefix in ("queue-Person-", "gpu-Person-"):
                if r["case"].startswith(prefix):
                    votes[r["case"][len(prefix):]].append(r["selected"])
                    break
    sources, crafts, source_keys = {}, set(), defaultdict(set)
    for doc in rows(root / "inputs/catalogue.jsonl.gz"):
        s = people.source_person(doc)
        if s:
            sources[s.id] = s
            for key in s.keys:
                source_keys[key].add(s.id)
            if s.organ_maker or any(
                r.get("source_label")
                in {
                    "Tasteninstrumentenhersteller",
                    "Klavierbauer",
                    "Cembalobauer",
                    "Hersteller mechanischer Musikinstrumente",
                    "Orgelbauer",
                }
                for r in doc["profile"].get("classifications", [])
            ):
                crafts.add(s.id)
    db_path = (root / "inputs/pod.sqlite").resolve().as_uri() + "?mode=ro&immutable=1"
    with sqlite3.connect(db_path, uri=True) as db:
        targets, _, target_keys = people.pod_targets(db)
        works = defaultdict(list)
        for tid, oid, label in db.execute(
            "select b.actor_mdvs_id, o.mdvs_id, o.label from organ_builder b join organ o on b.organ_mdvs_id=o.mdvs_id"
        ):
            if tid in targets:
                # Drop the object label and the trailing country. Locality overlap is a review clue.
                parts = {people.normalized_name(p) for p in label.split(",")[1:-1]}
                works[tid].append(
                    (
                        "https://navigator.modavis.org/organs/" + oid.split(":")[-1],
                        parts,
                    )
                )
    counts, pair_scopes = Counter(), Counter()
    candidates = defaultdict(list)
    withheld = []
    examples = defaultdict(list)
    example_total = Counter()
    src_leads = set()
    known_hits = set()
    for r in rows(leads):
        if r["source_type"] != "Person":
            continue
        sid = r["source_id"]
        if sid in src_leads:
            raise ValueError("Duplicate GPU person entry " + sid)
        src_leads.add(sid)
        s = sources[sid]
        for c in r["candidates"]:
            tid = c["target_id"]
            if sid in baseline:
                if baseline[sid] == tid:
                    counts["baseline-pair-retrieved"] += 1
                    known_hits.add(sid)
                else:
                    counts["alternative-for-linked-source"] += 1
                continue
            if tid in reverse:
                counts["target-already-linked-to-another-source"] += 1
                continue
            if (sid, tid) in excluded:
                counts["previously-withheld-pair"] += 1
                continue
            target = targets[tid]
            scope = (
                "in-cpu-review-shortlist"
                if tid in unresolved.get(sid, ())
                else "source-had-no-cpu-candidate"
                if outcomes[sid] == "no-candidate"
                else "outside-cpu-review-shortlist"
            )
            group, signals = inspect_pair(
                s, target, works[tid], source_keys, target_keys, sid in crafts
            )
            counts[group] += 1
            pair_scopes[scope + "/" + group] += 1
            vals = votes.get(sid, ())
            row = {
                "source_id": sid,
                "source_label": s.label,
                "source_page": people.source_uri(sid),
                "target_id": tid,
                "target_label": target.label,
                "target_page": "https://w3id.org/modavis/entity/" + tid.split(":")[-1],
                "cpu_scope": scope,
                "category": group,
                "lexical_score": c["lexical_score"],
                "matched_name": c["matched_name"],
                "multiplicity": c["name_multiplicity"],
                "gpu_truncated": r["truncated"],
                "signals": signals,
                "model_votes": {
                    "evaluations": len(vals),
                    "selected_this_target": vals.count(tid),
                    "abstentions": vals.count(None),
                },
            }
            if group in GROUPS:
                candidates[group].append(row)
            elif group == "conflict" and (
                signals["authorities"] or signals["agrees_with_attested_full_name"]
            ):
                example_total[group] += 1
                if len(withheld) < limit:
                    withheld.append(row)
            elif (
                group == "lexical-only"
                and scope != "in-cpu-review-shortlist"
                and signals["agrees_with_attested_full_name"]
            ):
                example_total[group] += 1
                if len(examples[group]) < limit:
                    examples[group].append(row)
    if len(src_leads) != receipt["Person"]["with_leads"]:
        raise ValueError("GPU output count differs from retrieval receipt")
    ranked = []
    for category in GROUPS:
        candidates[category].sort(
            key=lambda r: (
                r["cpu_scope"] == "in-cpu-review-shortlist",
                not r["signals"]["agrees_with_attested_full_name"],
                r["gpu_truncated"],
                r["multiplicity"],
                -r["lexical_score"],
                r["source_id"],
                r["target_id"],
            )
        )
        ranked.extend(candidates[category][:limit])
    stats = {
        "edition": people.EDITION,
        "baseline_people": len(baseline),
        "baseline_sha256": BASELINE,
        "baseline_pairs_retrieved": len(known_hits),
        "baseline_pairs_not_in_gpu_leads": len(baseline) - len(known_hits),
        "gpu_job": job,
        "gpu_persons_with_leads": len(src_leads),
        "all_gpu_persons_searched": receipt["Person"]["sources_searched"],
        "candidate_pairs": dict(sorted(counts.items())),
        "cpu_packet_scope_counts": dict(sorted(pair_scopes.items())),
        "sample_total_eligible": dict(example_total),
        "sample_policy": "First in GPU source order, diagnostic examples only",
        "rank_policy": "Independent evidence class, unseen CPU shortlist first, name attestation, truncation, multiplicity, lexical score. No acceptance or exclusion by score.",
        "top_per_evidence_class": limit,
        "top_rows": len(ranked),
        "public_writes": 0,
        "authority_resolution": "private-review-only",
        "sha256": {
            p.name: people.sha256(p)
            for p in (
                leads,
                held,
                Path(__file__),
                Path(people.__file__),
                gpu / "retrieval.json",
                *([] if before_inference else [gpu / "triage.jsonl"]),
            )
        },
    }
    if out.exists():
        raise FileExistsError(out)
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        stage = Path(temp) / "audit"
        stage.mkdir(mode=0o700)
        for filename, records in [
            ("review-leads.jsonl", ranked),
            ("held-examples.jsonl", withheld),
            ("name-only-examples.jsonl", examples["lexical-only"]),
        ]:
            with (stage / filename).open("x") as stream:
                for item in records:
                    people.write_jsonl(stream, item)
        (stage / "summary.json").write_text(
            json.dumps(stats, indent=2, sort_keys=True) + "\n"
        )
        stage.rename(out)
    print(json.dumps(stats, sort_keys=True))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--gpu-job", required=True)
    p.add_argument("--held", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--limit", type=int, default=20, choices=range(1, 101), metavar="N")
    args = p.parse_args()
    if not args.gpu_job.isdecimal():
        p.error("Use the numerical Slurm job ID")
    audit(args.root, args.gpu_job, args.output, args.held, args.limit)
