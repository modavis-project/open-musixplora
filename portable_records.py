"""Read one original identifier or evidence locator from a verified edition ZIP.

The reader uses Python's standard library. Supply the independently recorded
SHA-256 of the sidecar when reading an index over HTTP.
"""
import argparse
from bisect import bisect_left
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.request import Request, urlopen
import zlib

FORMAT = "openMusiXplora-portable-records/1"
MAX_INDEX = 32 << 20
MAX_MEMBER = 256 << 20


def remote(source):
    return str(source).startswith(("https://", "http://"))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def _sha(value):
    return isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value)


def _positive(value):
    return type(value) is int and value > 0


def _fetch(url, **headers):
    return urlopen(Request(url, headers={"Accept-Encoding": "identity", **headers}), timeout=45)


def _plain(response):
    if response.headers.get("Content-Encoding", "identity").lower() != "identity":
        raise ValueError("Content coding would invalidate archive offsets")


def sibling_archive(index, name):
    if not remote(index):
        return Path(index).parent / name
    parts = urlsplit(str(index))
    # InvenioRDM exposes a file as .../files/<name>/content.
    match = re.fullmatch(r"(.*/files/)[^/]+/content", parts.path)
    if match:
        return urlunsplit((parts.scheme, parts.netloc, match[1] + name + "/content", "", ""))
    return urljoin(str(index), name)


class PortableRecords:
    def __init__(self, index, *, index_sha256=None, archive=None, full_download_limit=0):
        self.full_download_limit = full_download_limit
        self.cache = None
        if remote(index):
            if not _sha(index_sha256):
                raise ValueError("An HTTP index requires its independently recorded SHA-256")
            with _fetch(index) as response:
                _plain(response)
                data = response.read(MAX_INDEX + 1)
        else:
            with Path(index).open("rb") as file:
                data = file.read(MAX_INDEX + 1)
        if len(data) > MAX_INDEX or (index_sha256 is not None and digest(data) != index_sha256):
            raise ValueError("Invalid index length or SHA-256")
        self.index_sha256 = digest(data)
        self.index = json.loads(data)
        if self.index["format"] != FORMAT:
            raise ValueError("Unknown portable record format")
        carrier = self.index["archive"]
        name = carrier["name"]
        if (not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*\.zip", name)
                or not _positive(carrier["bytes"]) or not _sha(carrier["sha256"])):
            raise ValueError("Invalid archive descriptor")
        self.source = archive or sibling_archive(index, name)
        self.ends = {}
        for kind in ("records", "evidence"):
            blocks = self.index["blocks"][kind]
            ends = []
            for block in blocks:
                first, last = block["first"], block["last"]
                if (not isinstance(first, str) or not isinstance(last, str)
                        or first > last or (ends and first <= ends[-1])
                        or not _positive(block["count"])):
                    raise ValueError("Unordered index blocks")
                self._check_bounds(block)
                ends.append(last)
            if sum(row["count"] for row in blocks) != self.index["counts"][kind]:
                raise ValueError("Index count mismatch")
            self.ends[kind] = ends

    def _check_bounds(self, block):
        start, length, size = block["offset"], block["compressed_bytes"], block["bytes"]
        if (type(start) is not int or start < 0 or not _positive(length) or not _positive(size)
                or length > MAX_MEMBER or size > MAX_MEMBER
                or start + length > self.index["archive"]["bytes"] or not _sha(block["sha256"])):
            raise ValueError("Invalid member extent or SHA-256")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        if self.cache is not None:
            self.cache.close()
            self.cache = None

    def _whole(self, response):
        size = self.index["archive"]["bytes"]
        if size > self.full_download_limit:
            raise ValueError(f"Ranges unavailable. The full archive is {size} bytes; "
                             "set --full-download-limit to an accepted byte budget, or supply a local ZIP.")
        _plain(response)
        remaining = size
        sha = hashlib.sha256()
        tmp = tempfile.TemporaryFile()
        try:
            while remaining:
                chunk = response.read(min(remaining, 1 << 20))
                if not chunk:
                    raise ValueError("Truncated full archive")
                remaining -= len(chunk)
                sha.update(chunk)
                tmp.write(chunk)
            if response.read(1) or sha.hexdigest() != self.index["archive"]["sha256"]:
                raise ValueError("Full archive failed SHA-256 or length verification")
            self.cache = tmp
        except BaseException:
            tmp.close()
            raise

    def _range(self, start, length):
        size = self.index["archive"]["bytes"]
        if not remote(self.source):
            with Path(self.source).open("rb") as f:
                if f.seek(0, 2) != size:
                    raise ValueError("Wrong archive length")
                f.seek(start)
                return f.read(length)
        if self.cache is None:
            end = start + length - 1
            try:
                response = _fetch(self.source, Range=f"bytes={start}-{end}")
            except HTTPError as exc:
                if exc.code not in (400, 405, 416, 501):
                    raise
                exc.close()
                if self.full_download_limit < size:
                    raise ValueError(f"Range rejected; full archive requires {size} bytes") from exc
                response = _fetch(self.source)
            with response:
                _plain(response)
                if response.status == 206:
                    if response.headers.get("Content-Range") != f"bytes {start}-{end}/{size}":
                        raise ValueError("Unexpected Content-Range")
                    data = response.read(length + 1)
                    if len(data) != length:
                        raise ValueError("Incomplete or oversized byte range")
                    return data
                if response.status != 200:
                    raise ValueError(f"Unexpected archive status {response.status}")
                self._whole(response)
        self.cache.seek(start)
        return self.cache.read(length)

    def member(self, entry):
        self._check_bounds(entry)
        data = self._range(entry["offset"], entry["compressed_bytes"])
        decoder = zlib.decompressobj(-15)  # ZIP method 8 is raw DEFLATE.
        plain = decoder.decompress(data, entry["bytes"] + 1)
        if (not decoder.eof or decoder.unconsumed_tail or decoder.unused_data
                or len(plain) != entry["bytes"] or digest(plain) != entry["sha256"]):
            raise ValueError("ZIP member failed SHA-256, size or compression verification")
        return plain

    def _locate(self, ident, kind):
        if kind not in self.ends:
            raise ValueError("Unknown lookup collection")
        blocks = self.index["blocks"][kind]
        pos = bisect_left(self.ends[kind], ident)
        if pos < len(blocks) and blocks[pos]["first"] <= ident:
            for line in self.member(blocks[pos]).split(b"\n"):
                if line:
                    row = json.loads(line)
                    key = row["profile"]["id"] if kind == "records" else row["evidence_id"]
                    if key == ident:
                        return blocks[pos], line + b"\n"
        raise KeyError(ident)

    def get_bytes(self, ident, kind="records"):
        return self._locate(ident, kind)[1]

    def receipt(self, ident, kind="records"):
        block, data = self._locate(ident, kind)
        return {"edition": self.index["edition"], "collection": kind, "id": ident,
                "representation": {"media_type": "application/json", "bytes": len(data), "sha256": digest(data)},
                "index_sha256": self.index_sha256, "archive": self.index["archive"],
                "block": {key: block[key] for key in ("member", "offset", "compressed_bytes", "bytes", "sha256")}}

    def get(self, ident, kind="records"):
        return json.loads(self.get_bytes(ident, kind))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("index", help="Local index.json or HTTP(S) URL")
    p.add_argument("id", help="Exact original ID, including case and significant whitespace")
    p.add_argument("--kind", choices=["records", "evidence"], default="records")
    p.add_argument("--archive", help="Alternate local file or mirror URL for the exact same archive")
    p.add_argument("--index-sha256")
    p.add_argument("--full-download-limit", default=0, type=int, metavar="BYTES")
    output = p.add_mutually_exclusive_group()
    output.add_argument("--receipt", action="store_true", help="Print the verified record digest, edition and exact ZIP member extent")
    output.add_argument("--raw", action="store_true", help="Write the exact verified UTF-8 JSON line, including its newline")
    args = p.parse_args()
    try:
        with PortableRecords(args.index, index_sha256=args.index_sha256, archive=args.archive,
                             full_download_limit=args.full_download_limit) as reader:
            if args.raw:
                sys.stdout.buffer.write(reader.get_bytes(args.id, args.kind))
            else:
                result = reader.receipt(args.id, args.kind) if args.receipt else reader.get(args.id, args.kind)
                print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, KeyError, ValueError, zlib.error) as exc:
        p.exit(1, f"{type(exc).__name__}: {exc}\n")


if __name__ == "__main__":
    main()
