"""Qualify a verified v1 source candidate through the v2 projection on a new file."""

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path
from build_release import SourceArchive, key_value
from release_supplement import apply, bind_release


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def upgrade(base, target, index, source):
    if target.exists() or target.parent == base.parent:
        raise ValueError("Choose an unused successor path in a separate directory")
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".building")
    if partial.exists():
        raise FileExistsError("Another successor or recovery candidate already exists")
    old_hash = digest(base)
    if sys.platform == "darwin":
        subprocess.run(["cp", "-c", str(base), str(partial)], check=True)
    else:
        shutil.copyfile(base, partial)
    try:
        if digest(partial) != old_hash:
            raise ValueError("Predecessor copy checksum mismatch")
        with ExitStack() as stack:
            arc = SourceArchive(stack, source, index)
            out = sqlite3.connect(partial)
            stack.callback(out.close)
            out.executescript(
                "pragma journal_mode=OFF;pragma synchronous=OFF;pragma temp_store=MEMORY;pragma cache_size=-65536;"
            )
            meta = dict(out.execute("select key,value from meta"))
            if (
                meta["release"] != "mxp-857799783ec1863b"
                or meta["source_snapshot"] != arc.snapshot
            ):
                raise ValueError(
                    "Unsupported predecessor or changed source bytes. Run a fresh compilation."
                )
            incr = apply(out, arc)
            coverage = json.loads(meta["coverage"])
            for key, addition in incr.items():
                new = int(meta[key]) + addition
                key_value(out, key, new)
                coverage["public"][key] = new
            key_value(out, "coverage", coverage)
            version = bind_release(out, arc.snapshot, meta["vocabulary_hash"])
            out.commit()
            if out.execute("pragma quick_check").fetchone()[0] != "ok":
                raise ValueError("Successor integrity failure")
        if digest(base) != old_hash:
            raise ValueError("Predecessor changed during qualification")
        with partial.open("rb") as f:
            os.fsync(f.fileno())
        os.replace(partial, target)
        print(
            json.dumps(
                {
                    "base_release": meta["release"],
                    "base_sha256": old_hash,
                    "release": version,
                    "sha256": digest(target),
                    "increment": incr,
                },
                sort_keys=True,
            )
        )
    finally:
        partial.unlink(missing_ok=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for k in ("base", "target", "index", "source"):
        p.add_argument("--" + k, required=True, type=Path)
    o = p.parse_args()
    upgrade(o.base.resolve(), o.target.resolve(), o.index.resolve(), o.source.resolve())
