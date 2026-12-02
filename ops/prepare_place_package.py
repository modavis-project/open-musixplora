"""Write fixity metadata for the independently released July 2026 place files."""

import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile


def prepare(directory):
    snapshot_path = directory / "place-snapshot.json"
    raw = snapshot_path.read_bytes()
    snapshot = json.loads(raw)
    archive = directory / "place-snapshot.zip"
    with ZipFile(archive) as z:
        embedded = [
            n
            for n in z.namelist()
            if n.endswith("place-snapshot.json") or n == "place-snapshot/snapshot.json"
        ]
        if len(embedded) != 1 or z.read(embedded[0]) != raw:
            raise ValueError("Static edition and structured snapshot differ")
    files = []
    for path in (snapshot_path, archive):
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        files.append(
            {
                "name": path.name,
                "bytes": path.stat().st_size,
                "sha256": digest,
                "url": "/downloads/" + path.name,
            }
        )
    manifest = {
        "version": snapshot["version"],
        "catalogue_release": snapshot["catalogue_release"],
        "retrieved_at": snapshot["retrieved_at"],
        "counts": snapshot["counts"],
        "files": files,
    }
    (directory / "place-snapshot-manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    prepare(parser.parse_args().directory)
