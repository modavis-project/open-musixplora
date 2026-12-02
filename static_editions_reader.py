"""Read verified record and evidence JSON from an ordinary static directory or HTTPS site."""
import argparse
import hashlib
from pathlib import Path
import re
import sys
import tempfile
import os
from urllib.parse import urljoin
from urllib.request import urlopen

from portable_records import PortableRecords, digest, remote

MEMBER = re.compile(r"(?:records|evidence)/[0-9]{6}\.jsonl|metadata/[a-zA-Z0-9_.-]+")


def asset(base, name):
    return urljoin(str(base).rstrip("/") + "/", name) if remote(base) else Path(base) / name


def read(source, limit):
    stream = urlopen(source, timeout=30) if remote(source) else Path(source).open("rb")
    with stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Static file exceeds its size bound")
    return data


class StaticEdition(PortableRecords):
    def __init__(self, base, index_sha256=None):
        self.base = base
        super().__init__(asset(base, "index.json"), index_sha256=index_sha256)

    def compressed(self, entry):
        self._check_bounds(entry)
        name = entry["member"]
        if not MEMBER.fullmatch(name):
            raise ValueError("Invalid block filename")
        data = read(asset(self.base, "blocks/" + name + ".deflate"), entry["compressed_bytes"])
        if len(data) != entry["compressed_bytes"]:
            raise ValueError("Incomplete static block")
        return data

    def _range(self, start, length):
        raise RuntimeError("Static editions use individual compressed files")

    def member(self, entry):
        import zlib
        compressed = self.compressed(entry)
        decoder = zlib.decompressobj(-15)
        data = decoder.decompress(compressed, entry["bytes"] + 1)
        if (not decoder.eof or decoder.unused_data or decoder.unconsumed_tail or
                len(data) != entry["bytes"] or digest(data) != entry["sha256"]):
            raise ValueError("Record block failed its size or SHA-256 check")
        return data

    def restore_zip(self, destination):
        """Reassemble the byte-exact original ZIP including all local headers and its central directory."""
        destination = Path(destination)
        if destination.exists():
            raise FileExistsError(destination)
        entries = sorted([*self.index["blocks"]["records"], *self.index["blocks"]["evidence"],
                          *self.index["metadata"].values()], key=lambda item: item["offset"])
        archive = self.index["archive"]
        gap_size = archive["bytes"] - sum(e["compressed_bytes"] for e in entries)
        if not 0 <= gap_size <= 32 * 1024**2:
            raise ValueError("Invalid ZIP structure size")
        gaps = read(asset(self.base, "blocks/zip-structure.bin"), gap_size)
        position = gap_at = 0
        with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as out:
            temp = Path(out.name)
        try:
            sha = hashlib.sha256()
            with temp.open("wb") as stream:
                def write(chunk):
                    stream.write(chunk)
                    sha.update(chunk)
                for entry in entries:
                    gap = entry["offset"] - position
                    if gap < 0 or gap_at + gap > len(gaps):
                        raise ValueError("Overlapping ZIP extents")
                    write(gaps[gap_at:gap_at+gap])
                    write(self.compressed(entry))
                    gap_at += gap
                    position = entry["offset"] + entry["compressed_bytes"]
                write(gaps[gap_at:])
            if temp.stat().st_size != archive["bytes"] or sha.hexdigest() != archive["sha256"]:
                raise ValueError("Reassembled ZIP differs from the recorded edition")
            os.link(temp, destination)
        finally:
            temp.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("edition", help="Edition directory, e.g. ./version/1, or its HTTPS URL")
    parser.add_argument("id", nargs="?")
    parser.add_argument("--evidence", action="store_true")
    parser.add_argument("--index-sha256", help="Independently recorded index digest, required for HTTPS")
    parser.add_argument("--restore-zip", type=Path, help="Reconstruct the original portable ZIP in a new file")
    args = parser.parse_args()
    if (args.id is None) == (args.restore_zip is None):
        parser.error("Supply one exact ID or --restore-zip")
    try:
        with StaticEdition(args.edition, args.index_sha256) as reader:
            if args.restore_zip:
                reader.restore_zip(args.restore_zip)
            else:
                sys.stdout.buffer.write(reader.get_bytes(args.id, "evidence" if args.evidence else "records"))
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"{exc}\n")
