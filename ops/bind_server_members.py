"""Verify the public Zenodo member routes and atomically install the server's local index."""
import argparse
from contextlib import closing
import gzip
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from archived_members import DATABASE, SCHEMA_VERSION
from build_record_files import member_path
from ops import edition_download as release, zenodo_binding as zenodo
from ops.verify_native_deposit import check_archive_bytes


def verify_member(record_id, archive, member, size, digest):
    url = zenodo.member_url(record_id, archive, member)
    data = zenodo.small(url, size)
    if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Published member differs from the release: {archive}/{member}")


def build_index(database, locator, manifest, snapshot, deposit, files, *, rdf_from_bundle=True):
    """Inputs have been checked against the pinned inventory. Qualify actual remote bytes."""
    edition = snapshot["edition"]["id"]
    index_sha = files["index.json"]["sha256"]
    if (manifest["edition"]["id"] != edition or manifest["source_index_sha256"] != index_sha
            or snapshot["recordLocations"]["sha256"] != files["record-locations.jsonl.gz"]["sha256"]
            or deposit["files"]["index"]["sha256"] != index_sha):
        raise ValueError("Locator, deposit and catalogue bindings disagree")
    shards = {row["name"]: row for row in manifest["shards"]}
    witnesses = {row["first"]: name for name, row in shards.items()}
    record = deposit["record_id"]
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("""CREATE TABLE binding(schema_version INTEGER, edition TEXT, record_id TEXT,
                                          version_doi TEXT, index_sha256 TEXT)""")
        db.execute("""CREATE TABLE members(id TEXT COLLATE BINARY, representation TEXT,
                    archive TEXT, member TEXT, bytes INTEGER, sha256 TEXT,
                    PRIMARY KEY(id, representation)) WITHOUT ROWID""")
        for name, shard in shards.items():
            entry = files[name]
            if shard["bytes"] != entry["bytes"] or shard["sha256"] != entry["sha256"]:
                raise ValueError("Unrecognised shard in release: " + name)
            check_archive_bytes(record, name, entry)
        count = 0
        with gzip.open(locator, "rt", encoding="utf-8") as lines:
            for line in lines:
                row = json.loads(line)
                identifier, archive, member = row["id"], row["archive"], row["member"]
                if archive not in shards or member != member_path(identifier):
                    raise ValueError("Inconsistent original identifier or native ZIP in locator")
                db.execute("INSERT INTO members VALUES (?, 'native-json', ?, ?, ?, ?)",
                           (identifier, archive, member, row["bytes"], row["sha256"]))
                if witnesses.get(identifier) == archive:
                    verify_member(record, archive, member, row["bytes"], row["sha256"])
                    del witnesses[identifier]
                count += 1
        if witnesses or count != manifest["records"] or count != snapshot["recordLocations"]["rows"]:
            raise ValueError("Incomplete record locator or unverified shard")
        bundle = snapshot["componentBundle"]
        archive = bundle["path"]
        if any(bundle[k] != files[archive][k] for k in ("bytes", "sha256")):
            raise ValueError("Component bundle differs from release inventory")
        if rdf_from_bundle:
            # This small bundle carries both individual RDF files and their context.
            payload = zenodo.small(zenodo.content_url(record, archive), bundle["bytes"])
            if len(payload) != bundle["bytes"] or hashlib.sha256(payload).hexdigest() != bundle["sha256"]:
                raise ValueError("Published component archive differs from the release inventory")
            db.execute("""CREATE TABLE graph_copies(id TEXT COLLATE BINARY, representation TEXT,
                          archive TEXT, member TEXT, bytes INTEGER, sha256 TEXT, content BLOB,
                          PRIMARY KEY(id, representation)) WITHOUT ROWID""")
        else:
            check_archive_bytes(record, archive, files[archive])
        for kind, suffix in (("cidoc-crm", "ttl"), ("modon", "jsonld")):
            identifier = "4013925"
            path = f"data/{kind}/{identifier}.{suffix}"
            item = snapshot["components"][path]
            values = (identifier, kind, archive, path, item["bytes"], item["sha256"])
            if rdf_from_bundle:
                with ZipFile(BytesIO(payload)) as zipped:
                    if zipped.getinfo(path).file_size != item["bytes"]:
                        raise ValueError("Incorrect archived graph size: " + path)
                    body = zipped.read(path)
                if hashlib.sha256(body).hexdigest() != item["sha256"]:
                    raise ValueError("Incorrect archived graph checksum: " + path)
                db.execute("INSERT INTO graph_copies VALUES (?, ?, ?, ?, ?, ?, ?)", (*values, body))
            else:
                verify_member(record, archive, path, item["bytes"], item["sha256"])
                db.execute("INSERT INTO members VALUES (?, ?, ?, ?, ?, ?)", values)
        db.execute("INSERT INTO binding VALUES (?, ?, ?, ?, ?)",
                   (SCHEMA_VERSION, edition, record, deposit["version_doi"], index_sha))
    return count


def install(edition_dir, *, rdf_from_bundle=True):
    release_doc = json.loads(release.INVENTORY_FILE.read_bytes())
    files = release.inventory()
    edition = release_doc["edition"]["id"]
    state = json.loads((edition_dir.parent / "published.json").read_bytes())
    if (edition_dir.name != edition or not (deposit := state["editions"].get(edition, {}).get("deposit"))
            or deposit["record_id"] != release.RECORD_ID or deposit["version_doi"] != release.VERSION_DOI):
        raise ValueError("Bind the published edition to its verified Zenodo version first")
    zenodo.validate_binding(deposit)
    release.check_public()
    with tempfile.TemporaryDirectory(dir=edition_dir, prefix=".zenodo-members-") as work:
        work = Path(work)
        manifest = json.loads(release.fetch("native-manifest.json", work).read_bytes())
        snapshot = json.loads(release.fetch("edition-snapshot.json", work).read_bytes())
        if snapshot["edition"]["id"] != edition:
            raise ValueError("Unexpected edition in the deposited component inventory")
        locator = release.fetch("record-locations.jsonl.gz", work)
        candidate = work / DATABASE
        count = build_index(candidate, locator, manifest, snapshot, deposit, files, rdf_from_bundle=rdf_from_bundle)
        candidate.chmod(0o644)
        candidate.replace(edition_dir / DATABASE)
    return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("edition_directory", type=Path, help="Numbered server edition directory under editions/")
    parser.add_argument("--direct-rdf-members", action="store_true",
                        help="Require working Zenodo member links for RDF instead of serving verified ZIP contents locally")
    args = parser.parse_args()
    try:
        print(f"Installed verified Zenodo member links for {install(args.edition_directory, rdf_from_bundle=not args.direct_rdf_members)} records")
    except (OSError, sqlite3.Error, ValueError, KeyError) as error:
        parser.exit(1, str(error) + "\n")
