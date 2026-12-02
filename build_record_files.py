"""Create individual JSON files and Zenodo-compatible member ZIPs for one data edition."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import zipfile

from portable_records import PortableRecords
from release_stream import digest
from static_mirror import key_for


FORMAT = "openMusiXplora-record-files/1"
SHARD_COUNT = 8192
SHARD_BYTES = 128 * 1024**2
MANIFEST = "native-manifest.json"


def member_path(identifier):
    """Store exact UTF-8 IDs on both case-sensitive and case-insensitive filesystems."""
    if not isinstance(identifier, str) or not identifier:
        raise ValueError("A nonempty original identifier is required")
    bucket = 0x811c9dc5
    for byte in identifier.encode("utf-8"):
        bucket = ((bucket ^ byte) * 0x01000193) & 0xffffffff
    key = key_for(identifier)
    # The longest edition 1 identifier has seven characters. Chunk long future
    # keys so no file name exceeds the filesystem component length limit.
    if len(key) > 220:
        key = "/".join("~" + key[i:i + 220] for i in range(0, len(key), 220))
    return f"records/{bucket & 255:02x}/{key}.json"


def source_profiles(reader):
    previous = None
    for block in reader.index["blocks"]["records"]:
        plain = reader.member(block)
        if not plain.endswith(b"\n"):
            raise ValueError("Unterminated source record")
        lines = plain[:-1].split(b"\n")
        if len(lines) != block["count"]:
            raise ValueError("Incorrect record count in source block")
        for n, line in enumerate(lines):
            data = json.loads(line)
            identifier = data["profile"]["id"]
            if previous is not None and previous >= identifier:
                raise ValueError(f"Duplicate or unsorted original ID {identifier!r}")
            if ((n == 0 and identifier != block["first"])
                    or (n == len(lines) - 1 and identifier != block["last"])):
                raise ValueError("Incorrect source block bounds")
            previous = identifier
            yield data["profile"], line + b"\n"


def source_rows(reader):
    for profile, raw in source_profiles(reader):
        yield profile["id"], raw


def update_content_hash(checksum, raw):
    checksum.update(len(raw).to_bytes(8, "big"))
    checksum.update(raw)


def write_shards(rows, folder, loose, count_limit, byte_limit):
    from itertools import chain
    stream = iter(rows)
    first = next(stream, None)
    shards = []
    while first is not None:
        path = folder / f"records-{len(shards) + 1:04d}.zip"
        first_id = first[0]
        count = size = 0
        content = hashlib.sha256()
        with zipfile.ZipFile(path, "x", compression=zipfile.ZIP_DEFLATED) as archive:
            for identifier, raw in chain((first,), stream):
                if count and (count >= count_limit or size + len(raw) > byte_limit):
                    first = (identifier, raw)
                    break
                entry = member_path(identifier)
                info = zipfile.ZipInfo(entry, date_time=(1980, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                archive.writestr(info, raw, compress_type=zipfile.ZIP_DEFLATED, compresslevel=4)
                if loose:
                    target = folder / entry
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with target.open("xb") as file:
                        file.write(raw)
                update_content_hash(content,raw)
                count += 1
                size += len(raw)
                last = identifier
            else:
                first = None
        shards.append({"name": path.name, "first": first_id, "last": last, "count": count,
                       "bytes": path.stat().st_size, "sha256": digest(path), "uncompressed_bytes": size,
                       "records_sha256": content.hexdigest()})
        print(f"{path.name}  {count:,} JSON files", flush=True)
    return shards


def build(index_path, destination, *, index_sha256, loose=False, count_limit=SHARD_COUNT, byte_limit=SHARD_BYTES):
    destination = Path(destination)
    if destination.exists():
        raise FileExistsError(destination)
    if not 0 < count_limit <= SHARD_COUNT or not 0 < byte_limit <= SHARD_BYTES:
        raise ValueError("Invalid native ZIP shard limit")
    with PortableRecords(index_path, index_sha256=index_sha256) as reader:
        if digest(reader.source) != reader.index["archive"]["sha256"]:
            raise ValueError("Portable source archive differs from its recorded SHA-256")
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".native-json-") as tmp:
            folder = Path(tmp) / "bundle"
            folder.mkdir()
            shards = write_shards(source_rows(reader), folder, loose, count_limit, byte_limit)
            count = sum(shard["count"] for shard in shards)
            if count != reader.index["counts"]["records"]:
                raise ValueError("Native files omit original IDs")
            manifest = {"format": FORMAT, "edition": reader.index["edition"], "source_index_sha256": reader.index_sha256,
                        "records": count, "shards": shards}
            (folder / MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            if destination.exists():
                raise FileExistsError(destination)
            folder.rename(destination)
    return manifest


def verify(manifest_path, index_path, *, loose=False):
    """Replay each published source row against its actual ZIP member and optional loose file."""
    folder = Path(manifest_path).parent
    manifest = json.loads(Path(manifest_path).read_bytes())
    if manifest["format"] != FORMAT or not re.fullmatch("[0-9a-f]{64}", manifest["source_index_sha256"]):
        raise ValueError("Unknown native file manifest")
    with PortableRecords(index_path, index_sha256=manifest["source_index_sha256"]) as reader:
        if reader.index["edition"] != manifest["edition"]:
            raise ValueError("Native files belong to another edition")
        entries = source_rows(reader)
        total = 0
        for i, shard in enumerate(manifest["shards"], start=1):
            if shard["name"] != f"records-{i:04d}.zip":
                raise ValueError("Invalid native shard name")
            path = folder / shard["name"]
            if path.is_symlink() or path.stat().st_size != shard["bytes"] or digest(path) != shard["sha256"]:
                raise ValueError("Native shard checksum or size mismatch")
            content = hashlib.sha256()
            uncompressed = 0
            with zipfile.ZipFile(path) as archive:
                members = archive.infolist()
                if len(members) != shard["count"] or not 0 < len(members) <= SHARD_COUNT:
                    raise ValueError("Native shard count differs from manifest")
                for pos, info in enumerate(members):
                    row = next(entries,None)
                    if row is None:
                        raise ValueError("Unexpected extra native record")
                    identifier, raw = row
                    if ((pos == 0 and identifier != shard["first"]) or (pos == len(members)-1 and identifier != shard["last"])
                            or member_path(identifier) != info.filename or info.file_size != len(raw) or archive.read(info) != raw):
                        raise ValueError("Native ZIP member differs from source record")
                    if loose:
                        local = folder / info.filename
                        if local.is_symlink() or not local.is_file() or local.stat().st_size != len(raw) or local.read_bytes() != raw:
                            raise ValueError(f"Loose JSON differs from the source record for {identifier!r}")
                    update_content_hash(content,raw)
                    uncompressed += len(raw)
            if uncompressed != shard["uncompressed_bytes"] or content.hexdigest() != shard["records_sha256"]:
                raise ValueError("Native shard content checksum mismatch")
            total += len(members)
        if total != manifest["records"] or total != reader.index["counts"]["records"] or next(entries,None) is not None:
            raise ValueError("Incomplete record inventory")
    if loose:
        visited = 0
        for directory, children, names in os.walk(folder / "records"):
            parent = Path(directory)
            if any((parent / child).is_symlink() for child in children + names):
                raise ValueError("Symbolic links are not valid native JSON files")
            visited += len(names)
        if visited != total:
            raise ValueError("Unexpected file in the native JSON tree")
    return total


def stage_downloads(edition_dir, portable_dir, native_dir, destination, *, move_native=False):
    """Assemble the three static public directories using their verified inventories."""
    from build_portable_records import registered_edition
    from ops.prepare_zenodo import portable_entries, verified_entries

    edition_dir, portable_dir, native_dir = map(Path, (edition_dir, portable_dir, native_dir))
    destination = Path(destination)
    if destination.exists():
        raise FileExistsError(destination)
    for source in (edition_dir, portable_dir, native_dir):
        if destination.resolve().is_relative_to(source.resolve()):
            raise ValueError("Choose a destination outside the input directories")
    edition = registered_edition(edition_dir)
    downloads = edition_dir / "downloads"
    base, core = verified_entries(downloads / "manifest.json", checksum_list=downloads / "SHA256SUMS")
    places, overlay = verified_entries(edition.public_data / "place-snapshot-manifest.json")
    if base["release"] != edition.base or places["catalogue_release"] != edition.base or places["version"] != edition.supplement:
        raise ValueError("Edition distributions differ from the selected numbered edition")
    index = portable_dir / "index.json"
    portable, _ = portable_entries(index, edition, archive_url=None)
    verify(native_dir / MANIFEST, index, loose=True)
    inventory = json.loads((native_dir / MANIFEST).read_bytes())
    names = {MANIFEST, "records", *(item["name"] for item in inventory["shards"])}
    if any(p.is_symlink() for p in native_dir.iterdir()) or {p.name for p in native_dir.iterdir()} != names:
        raise ValueError("Unexpected files in the native distribution")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if move_native and native_dir.stat().st_dev != destination.parent.stat().st_dev:
        raise ValueError("Move the native tree only within its filesystem; otherwise omit --move-native")
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".static-downloads-") as tmp:
        stage = Path(tmp) / "downloads"
        stage.mkdir()
        for subdir, source, entries in (("edition",downloads,core), ("edition",edition.public_data,overlay),
                                       ("portable",portable_dir,portable)):
            dest = stage / subdir
            dest.mkdir(exist_ok=True)
            for item in entries:
                target = dest / item["filename"]
                if target.exists():
                    raise ValueError("Duplicate public file name")
                shutil.copyfile(source / target.name, target)
                if digest(target) != item["sha256"] or target.stat().st_size != item["bytes"]:
                    raise ValueError("Copied file differs from the public inventory: " + target.name)
        if move_native:
            native_dir.rename(stage / "native")
        else:
            shutil.copytree(native_dir, stage / "native")
        try:
            if destination.exists():
                raise FileExistsError(destination)
            stage.rename(destination)
        except BaseException:
            if move_native:
                (stage / "native").rename(native_dir)
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    b = commands.add_parser("build")
    b.add_argument("index", type=Path)
    b.add_argument("destination", type=Path)
    b.add_argument("--index-sha256", required=True)
    v = commands.add_parser("verify")
    v.add_argument("index", type=Path)
    v.add_argument("manifest", type=Path)
    st = commands.add_parser("stage-downloads", help="Assemble edition/, portable/ and native/ for static hosting")
    st.add_argument("edition", type=Path)
    st.add_argument("portable", type=Path)
    st.add_argument("native", type=Path)
    st.add_argument("destination", type=Path)
    st.add_argument("--move-native", action="store_true", help="Move the verified working native directory into the showcase")
    for command in (b,v):
        command.add_argument("--loose", action="store_true", help="Include or verify unpacked JSON files")
    args = parser.parse_args()
    if args.command == "build":
        built = build(args.index,args.destination,index_sha256=args.index_sha256,loose=args.loose)
        print(f"Built {built['records']:,} records in {len(built['shards'])} ZIPs")
    elif args.command == "verify":
        print(f"Verified {verify(args.manifest,args.index,loose=args.loose):,} original records")
    else:
        stage_downloads(args.edition,args.portable,args.native,args.destination,move_native=args.move_native)
        print(f"Prepared static downloads at {args.destination}")
