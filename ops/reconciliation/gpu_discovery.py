"""Generate private name-similarity leads and blinded controls from public edition data.

Retrieval compares all eligible preferred source names against personal names,
POD location labels and Navigator area labels. Scores can never authorize a link.
"""
import argparse
import collections
import functools
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import time
import unicodedata
import zlib

DIM = 2048
ROLES = {"country", "region", "county", "municipality", "town", "district", "locality"}
SCHEMES = {"gnd": "gnd", "viaf": "viaf", "q": "wikidata", "wikidata": "wikidata", "isni": "isni"}
SOURCE_SHA = "07b7c33c996c10bc32e4c42086cd6fab2912acb5cc4c6a8b7a78214ae25ee927"
POD_SHA = "fba89816c5a02c268b559d2b356c712b01e0fd890a11973b8f8e39989506c67e"


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def fingerprint(value):
    return hashlib.sha256(compact(value).encode()).hexdigest()


def fold(label):
    letters = unicodedata.normalize("NFKD", label.casefold())
    words = re.findall(r"[^\W_]+", "".join(c for c in letters if not unicodedata.combining(c)))
    return " ".join(words)[:256]


@functools.lru_cache(maxsize=131072)
def bucket(token):
    return zlib.crc32(token.encode("utf-8")) % DIM


def features(label):
    counts = collections.Counter()
    for word in label.split():
        counts[bucket("=" + word)] += 2
        text = "^" + word + "$"
        for size in (2, 3, 4):
            for i in range(len(text) - size + 1):
                counts[bucket(text[i:i + size])] += 1
    return counts


def matrix(labels, device, weights=None):
    import numpy as np
    import torch

    # Transfer bounded chunks rather than materialising a dense host-side corpus.
    weights_tensor = None if weights is None else torch.from_numpy(weights).to(device)
    result = torch.empty((len(labels), DIM), device=device, dtype=torch.float16)
    document_frequency = np.zeros(DIM, dtype=np.int64)
    for start in range(0, len(labels), 2048):
        chunk = labels[start:start + 2048]
        array = np.zeros((len(chunk), DIM), dtype=np.float32)
        for i, label in enumerate(chunk):
            for idx, count in features(label).items():
                array[i, idx] = 1.0 + math.log(count)
        if weights is None:
            document_frequency += np.count_nonzero(array, axis=0)
        data = torch.from_numpy(array).to(device)
        if weights_tensor is not None:
            data = torch.nn.functional.normalize(data * weights_tensor, dim=1)
        result[start:start + len(chunk)] = data.half()
    if weights is None:
        weights = (1 + np.log((len(labels) + 1) / (document_frequency + 1))).astype(np.float32)
        scale = torch.from_numpy(weights).to(device)
        for start in range(0, len(labels), 2048):
            part = result[start:start + 2048]
            part.copy_(torch.nn.functional.normalize(part.float() * scale, dim=1).half())
    return result, weights


def authority_values(items):
    values = set()
    for key, value in items:
        scheme = SCHEMES.get(str(key).lower().removeprefix("extidtype:"))
        if scheme and value:
            values.add(scheme + ":" + str(value).strip().upper().replace(" ", ""))
    return sorted(values)


def read_sources(path):
    grouped = {"Person": [], "Place": []}
    counts = collections.Counter()
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            profile = row["profile"]
            kind = profile["type"]
            if kind not in grouped:
                continue
            counts[kind] += 1
            label = profile.get("label") or ""
            if profile.get("record_status") != "master" or label == profile["id"] or len(fold(label)) < 3:
                continue
            authorities = authority_values((i.get("scheme"), i.get("value")) for i in row["identifiers"])
            grouped[kind].append((profile["id"], label, authorities))
    return grouped, counts


def read_targets(db):
    from collections import defaultdict
    labels = {kind: defaultdict(set) for kind in ("Person", "Place", "Venue")}
    titles = {}
    external = defaultdict(list)
    keys = defaultdict(list)

    def add(kind, label, identifier):
        normalized = fold(label or "")
        if len(normalized) >= 3:
            labels[kind][normalized].add(identifier)

    for identifier, label in db.execute("select mdvs_id,label from actor where lower(actor_type)='person'"):
        titles[identifier] = label
        add("Person", label, identifier)
    for identifier, label in db.execute("""select n.actor_mdvs_id, s.display_name from actor_name n
                    join structured_name s on s.name_mdvs_id=n.name_mdvs_id
                    union all select canonical_mdvs_id,alias_label from actor_alias"""):
        if identifier in titles:
            add("Person", label, identifier)
    for identifier, scheme, value in db.execute("select actor_mdvs_id,scheme_code,identifier_value from actor_external_identifier"):
        if identifier not in titles:
            continue
        if scheme == "extidtype:musixplora":
            keys[identifier].append(value)
        external[identifier].append((scheme, value))
    for identifier, title, raw in db.execute("select mdvs_id,preferred_name,administrative_nodes_json from place_detail"):
        titles[identifier] = title
        add("Venue", title, identifier)
        for node in json.loads(raw):
            if node.get("role") not in ROLES or not node.get("preferredName") or not node.get("nodeId"):
                continue
            nid, name = node["nodeId"], node["preferredName"]
            titles.setdefault(nid, name)
            add("Place", name, nid)
    return labels, titles, {k: authority_values(v) for k, v in external.items()}, keys


def gpu_leads(kind, sources, target, titles, fp):
    import torch
    names = sorted(target)
    target_vectors, weights = matrix(names, "cuda")
    n = 0
    ambiguous_names = 0
    known = {}
    for start in range(0, len(sources), 512):
        batch = sources[start:start + 512]
        vectors, _ = matrix([fold(s[1]) for s in batch], "cuda", weights)
        values, indices = torch.topk(vectors @ target_vectors.T, min(5, len(names)), dim=1)
        for src, scores, positions in zip(batch, values.tolist(), indices.tolist()):
            rows = []
            seen = set()
            truncated = False
            for score, j in zip(scores, positions):
                if score < 0.69:
                    break
                ids = sorted(target[names[j]])
                if len(ids) > 5:
                    truncated = True
                for identifier in ids[:5]:
                    if identifier in seen:
                        continue
                    seen.add(identifier)
                    rows.append({"target_id": identifier, "target_label": titles[identifier],
                                 "matched_name": names[j], "lexical_score": round(score, 4),
                                 "name_multiplicity": len(ids)})
            if rows:
                n += 1
                ambiguous_names += int(truncated or len(rows) > 5)
                entry = {"source_id": src[0], "source_type": "Place" if kind == "Venue" else kind,
                         "target_space": kind, "source_label": src[1],
                         "candidates": rows[:5], "truncated": truncated or len(rows) > 5,
                         "status": "private-name-leads"}
                fp.write(compact(entry) + "\n")
                if kind in {"Person", "Place"}:
                    known[src[0]] = [i["target_id"] for i in rows[:5]]
    return {"sources_searched": len(sources), "target_names": len(names), "with_leads": n,
            "shortlist_truncated": ambiguous_names}, known


def build_controls(sources, targets, authorities, source_keys, retrieval):
    # Source IDs are stripped from prompts except in deliberately explicit identifier controls.
    source = {s[0]: s for s in sources["Person"]}
    reverse = collections.defaultdict(set)
    for target, keys in source_keys.items():
        for key in keys:
            reverse[key].add(target)
    controls = []
    evaluated = {}
    eligible = [(key, next(iter(ids))) for key, ids in reverse.items() if len(ids) == 1 and key in source]
    for key, correct in sorted(eligible, key=lambda x: fingerprint(x)):
        family = set(fold(targets[correct]).split()[-1:])
        if not family:
            continue
        other = next((i for i in retrieval.get(key, []) if i != correct and key not in source_keys.get(i, [])
                      and family & set(fold(targets[i]).split())), None)
        if not other:
            continue
        _, name, src_auth = source[key]
        def candidate(i, mode):
            facts = []
            if mode != "names-only":
                facts.extend("authority " + a for a in authorities.get(i, []))
                facts.extend("original musiXplora ID " + s for s in source_keys.get(i, []))
            return {"key": i, "label": targets[i], "kind": "Person", "facts": facts}
        modes = ("documented", "names-only", "correct-target-absent")
        mode = modes[len(controls) % len(modes)]
        ids = [other] if mode == "correct-target-absent" else [correct, other]
        facts = [] if mode == "names-only" else ["original musiXplora ID " + key] + ["authority " + a for a in src_auth]
        if mode == "documented" and any(set(src_auth) & set(authorities.get(i, [])) for i in ids if i != correct):
            continue
        controls.append({"case": "person-" + str(len(controls)), "category": mode, "source": {"kind": "Person", "label": name, "facts": facts},
                         "candidates": [candidate(i,mode) for i in ids], "expected": correct if mode == "documented" else None})
        if len(controls) == 45:
            break
    evaluated["unique_source_anchors_retrieved_at_5"] = sum(v in retrieval.get(k, []) for k,v in eligible)
    evaluated["unique_source_anchors_searched"] = len(eligible)
    return controls, evaluated


def area_controls(path, source_places, retrieval):
    """Measure geographical name retrieval against known same-level areas, independently of passage ranking."""
    eligible = {row[0] for row in source_places}
    expected = {}
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            if row["source_id"] in eligible and row["relation"] == "geographic-context":
                expected[row["source_id"]] = row["target_id"]
    return {"same_level_anchors_searched": len(expected),
            "same_level_anchors_retrieved_at_5": sum(target in retrieval.get(key, []) for key, target in expected.items())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "pod", "output"):
        parser.add_argument("--"+name, type=Path, required=True)
    opts = parser.parse_args()
    import torch
    if not torch.cuda.is_available():
        raise RuntimeError("Run on a GPU allocation")
    t0 = time.monotonic()
    with opts.source.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != SOURCE_SHA:
            raise ValueError("Unexpected public catalogue bytes")
    with opts.pod.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != POD_SHA:
            raise ValueError("Unexpected decoded POD bytes")
    with sqlite3.connect(opts.pod.resolve().as_uri() + "?mode=ro&immutable=1", uri=True) as db:
        labels, titles, authorities, keys = read_targets(db)
    sources, counts = read_sources(opts.source)
    print("Source populations", counts, flush=True)
    report = {"source_counts": dict(counts), "algorithm": "character 2–4-gram and whole-word hashed TF-IDF cosine; top 5 names; minimum 0.69",
              "candidate_spaces": {"Person":"canonical personal actors","Place":"administrative areas",
                                   "Venue":"separate private site leads for the same eligible source places"},
              "dimensions": DIM, "matrix_dtype": "float16", "gpu": torch.cuda.get_device_name(), "job": os.environ.get("SLURM_JOB_ID"),
              "input_sha256": {"public_core": POD_SHA, "catalogue": SOURCE_SHA}}
    with gzip.open(opts.output / "lexical-leads.jsonl.gz","xt",encoding="utf-8") as fp:
        for kind in ("Person","Place"):
            report[kind], found = gpu_leads(kind,sources[kind],labels[kind],titles,fp)
            print(kind,report[kind], flush=True)
            if kind == "Person":
                controls, report["controls"] = build_controls(sources,titles,authorities,keys,found)
            else:
                # The initial sealed release is the fixed evaluation control.
                # Later documentary revisions must not alter this benchmark.
                baseline = opts.output.parent / "edition-1-navigator" / "accepted.jsonl"
                with baseline.open("rb") as control:
                    check = hashlib.file_digest(control, "sha256").hexdigest()
                if check != "7a1a6f54e452255222063dd31c4b69e3d4b99abc170d5bfcc1f160443bfa9f0b":
                    raise ValueError("Unexpected known-area control")
                report["controls"].update(area_controls(baseline, sources["Place"], found))
    # A town and an organ building often have the same normalized place name.
    # A venue must never push a qualifying administrative area out of the
    # shortlist that a researcher uses to find the town's Navigator page.
    with gzip.open(opts.output / "venue-leads.jsonl.gz", "xt", encoding="utf-8") as fp:
        report["Venue"], _ = gpu_leads("Venue", sources["Place"], labels["Venue"], titles, fp)
    with (opts.output / "cases.jsonl").open("x",encoding="utf-8") as fp:
        for case in controls:
            fp.write(compact(case)+"\n")
        for filename in ("place_controls.jsonl","historical-controls.jsonl"):
            fixed = Path(__file__).with_name(filename)
            for line in fixed.read_text(encoding="utf-8").splitlines():
                fp.write(compact(json.loads(line))+"\n")
    report["elapsed_seconds"] = round(time.monotonic()-t0,2)
    report["code_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    (opts.output / "retrieval.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")


if __name__ == "__main__":
    main()
