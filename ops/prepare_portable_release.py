"""Reproduce the Edition 1 Portable presentation from its verified pre-publication transport."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import sys
import re
import shutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from edition_dates import EDITION_ID, PUBLICATION_DATE, SNAPSHOT_ISSUED, public_dates
from edition_credits import responsibilities
from portable_viewer import presentation_date_expression
from ops.package_static_pages import package
from ops.prepare_pages import extract, prepare_record_footer, presentation_description

PREVIOUS_ZIP = "29c1bfd2050386d79e74a190a460457ef6ae16cd65bfb31e1a8dfe98fe112456"
PREVIOUS_VIEWER = "3cfdcdbd4cc0e0f028d25305fb873a860e2e9b28fdad94e4e7a4fca18111bc80"
RELEASE = {"edition": {"id": EDITION_ID, "number": 1, "issued": PUBLICATION_DATE},
           "version_doi": "10.5281/zenodo.24567547"}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def write(path, data):
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode() + b"\n"
    path.write_bytes(raw)
    return {"bytes": len(raw), "sha256": digest(raw)}


def reader_html(path):
    text = path.read_text(encoding="utf-8")
    before = 'new Date(index.edition.issued + "T00:00:00Z")'
    if text.count(before) != 1:
        raise ValueError(f"Unrecognised release date expression in {path.name}")
    path.write_text(text.replace(before, 'new Date(' + presentation_date_expression() + ' + "T00:00:00Z")'), encoding="utf-8")


def api_metadata(version):
    """Update the public static API descriptions and their manifest entries."""
    directory = version / "representations"
    manifest = read(directory / "manifest.json")
    release = read(directory / "release.json")
    changes = {"release.json": release}
    description = read(directory / release["edition_description"])
    editions = read(directory / release["editions"])
    changes[release["edition_description"]] = description
    changes[release["editions"]] = editions
    openapi = read(directory / release["api"])
    openapi["components"]["schemas"]["EditionResponsibilities"] = read(ROOT / "web/api-schemas.json")["EditionResponsibilities"]
    changes[release["api"]] = openapi
    description["responsibilities"] = responsibilities()
    for edition in [release["edition"], description["edition"], *editions["editions"]]:
        edition.update(public_dates(edition))
    for name, value in changes.items():
        path = directory / name
        before = path.read_bytes()
        if manifest["files"][name] != {"sha256": digest(before), "bytes": len(before)}:
            raise ValueError("Invalid prior static API metadata: " + name)
        manifest["files"][name] = write(path, value)
    write(directory / "manifest.json", manifest)


def release_presentation(site):
    register = read(site / "editions.json")
    row, = register["editions"]
    if (row["id"], row["number"], row["issued"]) != (EDITION_ID, 1, SNAPSHOT_ISSUED):
        raise ValueError("Unexpected archived Portable edition")
    row["issued"] = PUBLICATION_DATE
    write(site / "editions.json", register)
    version = site / "version/1"
    reader_html(version / "record.html")
    prepare_record_footer(version)
    for name in ("catalogue.mjs", "record-site.mjs"):
        shutil.copyfile(ROOT / "static-site" / name, version / name)
    for directory in ("documentation", "guides"):
        for path in (version / directory).rglob("*.html"):
            text = path.read_text(encoding="utf-8")
            replaced = (text.replace("20 November 2026", "1 December 2026")
                        .replace("20. November 2026", "1. Dezember 2026")
                        .replace("The catalogue is reviewed every six months.", "Further data editions are planned annually.")
                        .replace("Der Bestand wird halbjährlich geprüft.", "Weitere Datenausgaben sind jährlich vorgesehen."))
            if text != replaced:
                path.write_text(replaced, encoding="utf-8")
    api_metadata(version)
    presentation_description(version, RELEASE, published=False)


def prepare(original, standalone, checksums, destination):
    destination = destination.resolve()
    if destination.exists():
        raise FileExistsError("Choose a new release overlay directory")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".openmxp-date-", dir=destination.parent) as tmp:
        tmp = Path(tmp)
        site, staged = tmp / "site", tmp / "files"
        site.mkdir()
        staged.mkdir()
        with original.open("rb") as stream:
            extract(stream, site, {"bytes": original.stat().st_size, "sha256": PREVIOUS_ZIP})
        release_presentation(site)
        report = package(site, staged / original.name)
        viewer = staged / "record.html"
        previous = standalone.read_bytes()
        if digest(previous) != PREVIOUS_VIEWER:
            raise ValueError("The supplied standalone viewer differs from the verified original")
        viewer.write_bytes(previous)
        reader_html(viewer)
        rows = checksums.read_text(encoding="utf-8").splitlines()
        expected = PREVIOUS_VIEWER + "  record.html"
        if rows.count(expected) != 1 or len(rows) != 4 or any(not re.fullmatch(r"[a-f0-9]{64}  [\w.-]+", row) for row in rows):
            raise ValueError("Unexpected Portable checksum list")
        rows[rows.index(expected)] = digest(viewer.read_bytes()) + "  record.html"
        (staged / "portable-SHA256SUMS").write_text("\n".join(rows) + "\n", encoding="utf-8")
        staged.rename(destination)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original_zip", type=Path)
    parser.add_argument("standalone_viewer", type=Path)
    parser.add_argument("original_checksums", type=Path)
    parser.add_argument("new_overlay", type=Path)
    args = parser.parse_args()
    print(json.dumps(prepare(args.original_zip, args.standalone_viewer, args.original_checksums, args.new_overlay), indent=2))
