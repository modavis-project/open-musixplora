"""Retain the public files of a verified deployment on the same filesystem.

ops/stage.py verifies the release/build receipts before calling this program.
Hard links give each edition its own paths without a second copy of the data.
Staging never issues a public number. ops/publication.py owns that decision.
"""
from datetime import date
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def component_fingerprints(folder):
    files = {"catalogue_manifest_sha256": folder / "downloads/manifest.json",
             "place_manifest_sha256": folder / "public-data/place-snapshot-manifest.json",
             "vocabulary_sha256": folder / "vocabulary-data.json"}
    return {name: checksum(path) for name, path in files.items()}


def listed(folder, manifest):
    for entry in manifest["files"]:
        name = entry["name"]
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._+-]*", name):
            raise ValueError(f"Invalid public filename {name!r}")
        path = folder / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size != entry["bytes"]:
            raise ValueError(f"Invalid release file {path}")
        yield path


def write_bindings(path, bindings):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(bindings, stream, sort_keys=True, indent=2)
            stream.write("\n")
            os.fchmod(stream.fileno(), 0o644)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def retain(release, build, archive, edition, issued=None):
    if not re.fullmatch(r"ed-[0-9a-f]{20}", edition):
        raise ValueError("Invalid edition identifier")
    downloads = release / "downloads"
    snapshot = build / "public-data"
    base_manifest = downloads / "manifest.json"
    place_manifest = snapshot / "place-snapshot-manifest.json"
    base = json.loads(base_manifest.read_bytes())
    july = json.loads(place_manifest.read_bytes())
    # These are the two historically published selectors accepted by ?release=.
    aliases = [base["release"], july["version"]]
    if not all(re.fullmatch(r"(?:mxp|ps)-[a-f0-9]{16,64}", key) for key in aliases):
        raise ValueError("Invalid legacy version")
    files = {"catalogue.sqlite": release / "catalogue.sqlite",
             "discovery.sqlite": release / "discovery.sqlite",
             "vocabulary-data.json": build / "vocabulary-data.json"}
    for path in [base_manifest, downloads / "SHA256SUMS", *listed(downloads, base)]:
        files["downloads/" + path.name] = path
    snapshot_files = list(listed(snapshot, july))
    if {p.name for p in snapshot_files} != {"place-snapshot.json", "place-snapshot.zip"}:
        raise ValueError("Unexpected place distribution")
    for path, metadata in zip(snapshot_files, july["files"]):
        if checksum(path) != metadata["sha256"]:
            raise ValueError(f"Place distribution checksum mismatch for {path}")
    for path in [place_manifest, *snapshot_files]:
        files["public-data/" + path.name] = path
    if any(p.is_symlink() or not p.is_file() for p in files.values()):
        raise ValueError("Only public regular files from the verified release are accepted")

    if issued is not None and date.fromisoformat(issued).isoformat() != issued:
        raise ValueError("Edition date must use YYYY-MM-DD")

    archive.mkdir(mode=0o755, parents=True, exist_ok=True)
    archive.chmod(0o755)
    destination = archive / edition
    with (archive / ".retain.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        # Only a publication commit may move files out of the private staging area.
        pending = archive / ".staged"
        pending.mkdir(exist_ok=True)
        pending.chmod(0o755)
        for candidate in (destination, archive / ".packages" / edition, pending / edition):
            if candidate.is_dir():
                destination = candidate
                break
        else:
            destination = pending / edition
        if destination.exists():
            entries = {str(p.relative_to(destination)) for p in destination.rglob("*") if p.is_file()}
            if entries - {"edition.json", "candidate.json"} != set(files):
                raise ValueError("Retained edition inventory differs")
            for metadata in ("edition.json", "candidate.json"):
                if issued and (destination / metadata).exists():
                    recorded = json.loads((destination / metadata).read_bytes()).get("issued")
                    if recorded is not None and recorded != issued:
                        raise ValueError("An existing edition has a different issue date")
            for name, source in files.items():
                existing = destination / name
                if existing.is_symlink() or (not existing.samefile(source) and checksum(existing) != checksum(source)):
                    raise ValueError(f"Retained file differs for {edition}/{name}")
        else:
            with tempfile.TemporaryDirectory(dir=pending, prefix=".preparing-") as tmp:
                candidate = Path(tmp) / edition
                for name, source in files.items():
                    target = candidate / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    os.link(source, target)
                write_bindings(candidate / "candidate.json", {"id": edition, "issued": issued})
                for directory in (candidate, candidate / "public-data", candidate / "downloads"):
                    directory.chmod(0o755)
                candidate.rename(destination)
    return destination


if __name__ == "__main__":
    release_path, build_path, archive_path, edition_id, *date_argument = sys.argv[1:]
    print(retain(Path(release_path), Path(build_path), Path(archive_path), edition_id, *date_argument))
