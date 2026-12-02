"""Verify a published Zenodo edition using only reads, then print its local binding."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build_record_files import MANIFEST, member_path, verify as verify_local_inventory
from ops import zenodo_binding as zenodo
from portable_records import PortableRecords, digest


def canonical_plan(edition, record_id):
    return {
        "format": zenodo.PLAN_FORMAT,
        "edition": {"number": edition["number"], "id": edition["id"]},
        "record_id": record_id,
        "version_doi": zenodo.version_doi(record_id),
        "archive_layout": {
            "mode": zenodo.NATIVE_LAYOUT,
            "portable_index": "index.json",
            "native_manifest": MANIFEST,
            "archives": "same-names",
        },
    }


def remote_files(metadata):
    files = {}
    for row in metadata.get("files", ()):
        name = zenodo.file_name(row.get("key"))
        size = row.get("size")
        if name in files or type(size) is not int or size <= 0:
            raise ValueError("Invalid or duplicate entry in the Zenodo file listing: " + name)
        files[name] = size
    return files


def exact_file(record_id, files, name, expected, role):
    if files.get(name) != len(expected):
        raise ValueError(f"Missing or mismatched published {role}: {name}")
    remote = zenodo.small(zenodo.content_url(record_id, name), len(expected))
    if remote != expected:
        raise ValueError(f"Published {role} differs from the pinned edition")


def check_archive_bytes(record_id, name, row):
    if not zenodo.SHA.fullmatch(row["sha256"]):
        raise ValueError("Invalid verified local ZIP checksum")
    checksum = zenodo.file_digest_at(zenodo.content_url(record_id, name), row["bytes"])
    if checksum != row["sha256"]:
        raise ValueError("Published ZIP differs from local inventory: " + name)


def check_archive(record_id, name, row, reader):
    check_archive_bytes(record_id, name, row)
    key = row["first"]
    original = reader.get_bytes(key)
    address = zenodo.member_url(record_id, name, member_path(key))
    if zenodo.small(address, len(original)) != original:
        raise ValueError("Published individual JSON differs from the catalogue: " + key)


def verify(manifest_file, index_file, pin, record_id=None, *, plan=None):
    if (record_id is None) == (plan is None):
        raise ValueError("Supply either a Zenodo plan or a numbered version record ID")
    if not isinstance(pin, str) or not zenodo.SHA.fullmatch(pin):
        raise ValueError("Supply the independently reviewed index SHA-256")
    with PortableRecords(index_file, index_sha256=pin) as reader:
        edition = reader.index["edition"]
        manifest_bytes = manifest_file.read_bytes()
        inventory = json.loads(manifest_bytes)
        if (
            inventory["format"] != "openMusiXplora-record-files/1"
            or inventory["edition"] != edition
            or inventory["source_index_sha256"] != reader.index_sha256
            or inventory["records"] != reader.index["counts"]["records"]
        ):
            raise ValueError("Inventory belongs to a different edition")
        if plan is None:
            plan = canonical_plan(edition, record_id)
        record_id, doi, layout = zenodo.validate_plan(
            plan, edition, [row["name"] for row in inventory["shards"]]
        )
        files = remote_files(zenodo.version_metadata(record_id, doi))
        exact_file(record_id, files, layout["portable_index"], index_file.read_bytes(), "portable index")
        if layout["mode"] == zenodo.NATIVE_LAYOUT:
            exact_file(record_id, files, layout["native_manifest"], manifest_bytes, "native inventory")
            verify_local_inventory(manifest_file, index_file)
            for row in inventory["shards"]:
                name = layout["archives"][row["name"]]
                if files.get(name) != row["bytes"]:
                    raise ValueError("Missing or mismatched native shard: " + name)
                check_archive(record_id, name, row, reader)
        return {
            "format": zenodo.NATIVE_BINDING_FORMAT,
            "edition": edition["id"],
            "edition_number": edition["number"],
            "record_id": record_id,
            "version_doi": doi,
            "source_index_sha256": reader.index_sha256,
            "native_manifest_sha256": digest(manifest_bytes),
            "archive_layout": layout,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("native_manifest", type=Path)
    parser.add_argument("portable_index", type=Path)
    parser.add_argument("--index-sha256", required=True)
    selector = parser.add_mutually_exclusive_group(required=True)
    selector.add_argument("--record-id", help="Use the current native ZIP layout and filenames")
    selector.add_argument("--plan", type=Path, help="Use this edition's completed deposit plan")
    args = parser.parse_args()
    try:
        plan = json.loads(args.plan.read_bytes()) if args.plan else None
        proof = verify(args.native_manifest, args.portable_index, args.index_sha256, args.record_id, plan=plan)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(proof, ensure_ascii=False, indent=2))
