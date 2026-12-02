"""Package adjudicated Edition 1 assignments for the server, Portable, and deposit staging."""

import argparse
import gzip
import json
from pathlib import Path
import shutil
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import navigator_links as nl

LOCATOR_SHA256 = "220b97bdd1093b0e8af55387e80e6822f8747337fb5ef9fda59849c18f46f1ba"


def audit_sources(doc, locator):
    if nl.sha(locator.read_bytes()) != LOCATOR_SHA256:
        raise ValueError("Locator does not belong to corrected Edition 1")
    outstanding = {key: items[0]["source_type"] for key, items in doc["records"].items()}
    with gzip.open(locator, "rb") as stream:
        for line in stream:
            record = json.loads(line)
            if record["id"] in outstanding and outstanding.pop(record["id"]) != record["type"]:
                raise ValueError("Wrong Edition 1 source type for " + record["id"])
    if outstanding:
        raise ValueError(f"{len(outstanding)} original IDs are absent from this edition")


def package(paths, locator, output):
    if output.exists():
        raise FileExistsError("Choose a fresh candidate directory")
    def rows():
        for path in paths:
            with path.open(encoding="utf-8") as fh:
                for line in fh:
                    yield json.loads(line)
    doc = nl.document(rows())
    audit_sources(doc, locator)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".navigator-candidate-", dir=output.parent) as temp:
        dest = Path(temp) / "candidate"
        server = dest / "server" / nl.EDITION
        info = nl.save(doc, server)
        nl.read(server, nl.EDITION)
        version = dest / "portable/version/1"
        version.mkdir(parents=True)
        binding = nl.export_binding(version, nl.EDITION, nl.INDEX, (info, doc["records"]), source=server)
        shutil.copyfile(ROOT / "static-site/record-site.mjs", version / "record-site.mjs")
        script = (ROOT / "static-site/navigator-links.mjs").read_text(encoding="utf-8")
        marker = "const overlayBinding = null;"
        if script.count(marker) != 1:
            raise ValueError("Missing edition binding hook in Portable reader")
        script = script.replace(marker, "const overlayBinding = " + json.dumps(binding, sort_keys=True) + ";")
        (version / "navigator-links.mjs").write_text(script, encoding="utf-8")
        archive = dest / (
            "openMusiXplora-Portable-Edition-1-" + info["version"] + ".zip")
        with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as z:
            for path in sorted((dest / "portable").rglob("*")):
                if path.is_file():
                    name = path.relative_to(dest / "portable").as_posix()
                    entry = zipfile.ZipInfo(name, date_time=(1980,1,1,0,0,0))
                    entry.compress_type = zipfile.ZIP_DEFLATED
                    entry.external_attr = 0o100644 << 16
                    z.writestr(entry, path.read_bytes())
        with zipfile.ZipFile(archive) as z:
            for name in z.namelist():
                if z.read(name) != (dest / "portable" / name).read_bytes():
                    raise ValueError("Portable overlay member differs after compression")
        receipt = {**info, "source_locator_sha256":LOCATOR_SHA256,
                   "portable_overlay":archive.name, "portable_overlay_sha256":nl.sha(archive.read_bytes()),
                   "server_directory":str(server.relative_to(dest)), "deposit_file":info["file"],
                   "inputs":[{"name":path.name,"sha256":nl.sha(path.read_bytes())} for path in paths]}
        (dest / "receipt.json").write_bytes(nl.encoded(receipt))
        dest.rename(output)
    return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--accepted", required=True, action="append", type=Path, help="Adjudicated public JSON Lines only")
    parser.add_argument("--locator", required=True, type=Path, help="Corrected Edition 1 record-locations.jsonl.gz")
    parser.add_argument("--output", required=True, type=Path, help="New candidate directory")
    args = parser.parse_args()
    print(json.dumps(package(args.accepted, args.locator, args.output), indent=2))
