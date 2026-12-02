"""Qualify the actual catalogue, downloads and Portable carriers against the private receipt."""

import argparse
from collections import defaultdict
import gzip
import hashlib
import json
from pathlib import Path
import re
import sys
import tarfile
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from build_record_files import member_path
from catalogue import decoded, opened
from ops.prepare_birth_privacy import PUBLIC_COUNT, birth_fact, birth_link, birth_place
from portable_records import PortableRecords
from static_editions_reader import StaticEdition


def require(condition, message):
    if not condition:
        raise ValueError(message)


def evidence_ids(receipt):
    return {
        key for row in receipt["people"] for key in row.get("source_rows_withheld", ())
    }


def read_json(path):
    return json.loads(path.read_bytes())


def assert_profile(profile):
    require(
        not any(row.get("type") == "birth" for row in profile.get("dates", ()))
        and not any(birth_place(row) for row in profile.get("places", ())),
        "A selected public profile still asserts birth information",
    )


def assert_record(body):
    assert_profile(body["profile"])
    require(
        not any(birth_fact(row) for row in body["statements"])
        and not any(birth_link(row) for row in body["relationships"]),
        "A selected record still exposes a birth statement or relation",
    )


def search_bytes(hidden, links):
    groups = defaultdict(list)
    for key in sorted(hidden):
        prefix, number = key.encode().rsplit(b"-", 1)
        groups[prefix].append(re.escape(number))
    alternatives = [
        re.escape(prefix) + rb"-(?:" + b"|".join(numbers) + rb")(?![0-9])"
        for prefix, numbers in groups.items()
    ]
    url_prefix = b"https://zenodo.org/api/records/"
    if links:
        if not all(uri.encode().startswith(url_prefix) for uri in links):
            raise ValueError("Unexpected legacy raw member URI")
        suffixes = [re.escape(uri.encode().removeprefix(url_prefix)) for uri in sorted(links)]
        alternatives.append(re.escape(url_prefix) + rb"(?:" + b"|".join(suffixes) + rb")")
    return re.compile(b"|".join(alternatives))


def scan(source, forbidden, label):
    require(not any(forbidden.search(line) for line in source), "Withheld material in " + label)


def release_check(root, source, receipt):
    ids = {row["id"] for row in receipt["people"] if row["id"]}
    hidden = evidence_ids(receipt)
    require(len(ids) == receipt["matched"], "Review receipt ID count differs")
    old_links = read_json(source / "downloads" / "external-concordance.json")["records"]
    links = {
        row["uri"] for i in ids for row in old_links.get(i, ()) if row["scheme"] == "zenodo-json"
    }
    forbidden = search_bytes(hidden, links)
    with opened(root / "catalogue.sqlite") as db, opened(source / "catalogue.sqlite") as prior:
        meta = dict(db.execute("select key,value from meta"))
        require(
            meta["release"] == receipt["release"] and int(meta[PUBLIC_COUNT]) == len(ids),
            "Candidate release or public mask total differs from the receipt",
        )
        require(
            db.execute("select count(*) from entities").fetchone()[0]
            == prior.execute("select count(*) from entities").fetchone()[0],
            "Candidate original identity count differs",
        )
        for i in ids:
            record = {"profile": decoded(db.execute(
                "select profile from entities where id=? and type='Person'", (i,)
            ).fetchone()[0])}
            for section in ("relationships", "identifiers", "statements", "evidence"):
                record[section] = [decoded(row[0]) for row in db.execute(
                    "select body from items where entity_id=? and kind=? order by seq",
                    (i, section),
                )]
            assert_record(record)
            require(not forbidden.search(json.dumps(record).encode()), "Selected database record retains a hidden source reference")
            for field in ("relationships", "identifiers"):
                before = prior.execute(
                    "select count(*) from items where entity_id=? and kind=?", (i, field)
                ).fetchone()[0]
                require(len(record[field]) == before, "Unrelated public catalogue data changed")
        require(not any(db.execute(
            "select id from evidence_records where id=?", (key,)
        ).fetchone() for key in hidden), "A withheld source hash remains referenceable")
    snapshot = read_json(root / "public-data" / "place-snapshot.json")
    require(not any(
        member["id"] in ids for place in snapshot["places"].values()
        for group in place["role_groups"] if group["source_code"] == "1."
        for member in group["members"]
    ), "Inverse birth association escaped into the place supplement")
    companion = next(
        path for component in ("downloads", "companion")
        if (path := root / component / "external-concordance.json").is_file()
    )
    require(not forbidden.search(companion.read_bytes()), "Concordance contains a legacy person download")
    return ids, hidden, forbidden


def check_downloads(root, ids, forbidden):
    downloads = root / "downloads"
    expected = read_json(downloads / "dataset.json")["coverage"][PUBLIC_COUNT]
    require(expected == len(ids), "Public dataset description reports another masking total")
    matched = set()
    with gzip.open(downloads / "catalogue.jsonl.gz", "rb") as stream:
        for line in stream:
            require(not forbidden.search(line), "A hidden source locator or historic person JSON remains in catalogue JSONL")
            if not any(b'"id":"' + i.encode() + b'"' in line[:180] for i in ids):
                continue
            record = json.loads(line)
            if record["profile"]["id"] in ids:
                assert_record(record)
                matched.add(record["profile"]["id"])
    require(matched == ids, "The download does not preserve all selected original IDs")
    for name in ("evidence.jsonl.gz", "relationships.nt.gz", "external-concordance.csv.gz"):
        with gzip.open(downloads / name, "rb") as stream:
            scan(stream, forbidden, name)
    with ZipFile(downloads / "catalogue-csv.zip") as archive:
        for entry in archive.infolist():
            with archive.open(entry) as content:
                scan(content, forbidden, entry.filename)
    with ZipFile(downloads / "static-mirror-kit.zip") as archive:
        require(
            not forbidden.search(archive.read("external-concordance.json")),
            "The standalone renderer includes its old unfiltered concordance",
        )
    with (root / "catalogue.sqlite").open("rb") as db, gzip.open(downloads / "catalogue.sqlite.gz", "rb") as stream:
        require(
            hashlib.file_digest(db, "sha256").digest() == hashlib.file_digest(stream, "sha256").digest(),
            "Compressed SQLite does not match the qualified public database",
        )


def check_portable(directory, ids, hidden, forbidden):
    archive = (StaticEdition(directory) if (directory / "blocks").is_dir()
               else PortableRecords(directory / "index.json"))
    with archive as reader:
        for i in ids:
            body = reader.get_bytes(i)
            assert_record(json.loads(body))
            require(not forbidden.search(body), "Portable record exposes a withheld source locator")
        for item in hidden:
            try:
                reader.get_bytes(item, "evidence")
            except KeyError:
                continue
            raise ValueError("Portable evidence index still exposes a withheld locator")
    native = directory / "native"
    if not (native / "native-manifest.json").exists():
        return
    manifest = read_json(native / "native-manifest.json")
    mappings = defaultdict(dict)
    for name in ids:
        matched = [s["name"] for s in manifest["shards"] if s["first"] <= name <= s["last"]]
        require(len(matched) == 1, "Native shard ranges do not uniquely identify a selected record")
        mappings[matched[0]][name] = member_path(name)
    for filename, entries in mappings.items():
        with ZipFile(native / filename) as archive:
            for path in entries.values():
                body = archive.read(path)
                assert_record(json.loads(body))
                require(not forbidden.search(body), "A native ZIP member exposes a withheld locator")


def check_static_mirror(path, ids, hidden, forbidden):
    matched = set()
    with tarfile.open(path, "r|gz") as archive:
        for entry in archive:
            name = entry.name
            if not entry.isfile():
                continue
            require(
                Path(name).stem not in hidden,
                "A withheld evidence file is directly reachable in the static mirror",
            )
            if name == "external-concordance.json":
                scan(archive.extractfile(entry), forbidden, name)
                continue
            parts = name.split("/")
            if len(parts) != 3 or parts[0] != "id" or parts[1] not in ids:
                continue
            body = archive.extractfile(entry).read()
            require(not forbidden.search(body), "The static record exposes a withheld source locator")
            if parts[2] == "data.json":
                assert_profile(json.loads(body)["profile"])
                matched.add(parts[1])
            elif parts[2].startswith("statements") and parts[2].endswith(".json"):
                require(
                    not any(birth_fact(item) for item in json.loads(body)["items"]),
                    "A static assertion page still exposes a masked birth fact",
                )
    require(matched == ids, "The static archive does not preserve all targeted IDs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--portable", type=Path, help="Directory containing index.json and optionally native/")
    parser.add_argument("--legacy-static", type=Path, help="Whole-site static TAR distribution")
    parser.add_argument("--downloads", action="store_true", help="Inspect the entire public bulk distribution")
    args = parser.parse_args()
    ids, hidden, forbidden = release_check(args.release, args.source, read_json(args.receipt))
    if args.downloads:
        check_downloads(args.release, ids, forbidden)
    if args.portable:
        check_portable(args.portable, ids, hidden, forbidden)
    if args.legacy_static:
        check_static_mirror(args.legacy_static, ids, hidden, forbidden)
    print(json.dumps({
        PUBLIC_COUNT: len(ids),
        "downloads_checked": args.downloads,
        "portable_checked": bool(args.portable),
        "legacy_static_checked": bool(args.legacy_static),
    }))
