"""Verified record and evidence retrieval from Portable and Zenodo."""

from argparse import ArgumentTypeError
from contextlib import contextmanager
import errno
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
from urllib.error import HTTPError
from urllib.parse import quote, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen
from zipfile import BadZipFile, ZipFile
import zlib

from portable_records import MAX_INDEX, MAX_MEMBER, PortableRecords, remote
from static_editions_reader import StaticEdition


ZENODO_API = "https://zenodo.org/api/records/"
ZENODO_SITE = "https://zenodo.org/records/"
EDITION_1_RECORD = "24567547"
FILE_LIMIT = 32 << 20
LOCATOR_LINE_LIMIT = 64 << 10
LOCATOR_DECOMPRESSED_LIMIT = 512 << 20
COPY_SIZE = 1 << 20


def sha256_value(value):
    if not re.fullmatch(r"[A-Fa-f0-9]{64}", value):
        raise ArgumentTypeError("Expected a SHA-256 digest of 64 hexadecimal characters")
    return value.lower()


def record_id(value):
    if not re.fullmatch(r"[1-9][0-9]{0,19}", value):
        raise ArgumentTypeError("Expected a numeric Zenodo version record ID")
    return value


def byte_count(value):
    try:
        count = int(value)
    except ValueError:
        raise ArgumentTypeError("Expected an integer byte count") from None
    if count < 0:
        raise ArgumentTypeError("Byte count must be nonnegative")
    return count


def _validate_source(value):
    if value is None or not remote(value):
        return
    parts = urlsplit(value)
    if not parts.hostname or parts.username is not None or parts.password is not None or parts.fragment:
        raise ValueError("Archive URLs require a host and must omit credentials and fragments")


class NoRedirect(HTTPRedirectHandler):
    """Keep authenticated requests on their original Zenodo endpoint."""

    def redirect_request(self, request, file_pointer, code, message, headers, new_url):
        return None


def _zenodo_collection(number, draft):
    return ZENODO_API + number + ("/draft" if draft else "") + "/files"


def _zenodo_request(url, *, draft=False):
    headers = {"Accept-Encoding": "identity", "User-Agent": "openmxp-cli (+https://musixplora.modavis.org)"}
    if draft:
        if not url.startswith(ZENODO_API):
            raise ValueError("Draft credentials can only be sent to the Zenodo records API")
        token = os.environ.get("ZENODO_API_KEY", "").strip()
        if not token or not re.fullmatch(r"[!-~]+", token):
            raise ValueError("Set ZENODO_API_KEY to access Zenodo drafts")
        headers["Authorization"] = "Bearer " + token
        return build_opener(NoRedirect()).open(Request(url, headers=headers), timeout=45)
    return urlopen(Request(url, headers=headers), timeout=45)


def _identity(stream):
    if stream.headers.get("Content-Encoding", "identity").lower() != "identity":
        raise ValueError("The response uses unexpected content coding")


def _verify_bytes(payload, pin, message):
    if hashlib.sha256(payload).hexdigest() != pin:
        raise ValueError(message)


def _json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()


@contextmanager
def _output_file(destination):
    """Publish completed, verified output without replacing an existing file."""
    target = Path(destination)
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"Output already exists: {target}")
    with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".openmxp-", delete=False) as staged:
        temporary = Path(staged.name)
        try:
            yield staged
            staged.flush()
            os.fsync(staged.fileno())
            staged.close()
            try:
                os.link(temporary, target)
            except OSError as failure:
                if failure.errno not in (errno.EPERM, errno.EOPNOTSUPP, errno.ENOSYS):
                    raise
                # FAT/exFAT and other filesystems without hard links still get exclusive output.
                with temporary.open("rb") as source, target.open("xb") as output:
                    try:
                        shutil.copyfileobj(source, output, COPY_SIZE)
                        output.flush()
                    except BaseException:
                        try:
                            if os.path.samestat(os.fstat(output.fileno()), target.lstat()):
                                target.unlink()
                        except FileNotFoundError:
                            pass
                        raise
        finally:
            staged.close()
            temporary.unlink(missing_ok=True)


def _write(payload, destination=None):
    if destination is None:
        print(payload.decode("utf-8"), end="")
    else:
        with _output_file(destination) as stream:
            stream.write(payload)


def _write_raw(payload, destination=None):
    if destination is None:
        sys.stdout.buffer.write(payload)
    else:
        _write(payload, destination)


def _reader(args):
    _validate_source(args.index)
    _validate_source(args.archive)
    source = args.index
    local_index = not remote(source)
    directory = local_index and Path(source).is_dir()
    if not local_index:
        url = urlsplit(source)
        directory = not url.query and (url.path.endswith("/") or bool(re.search(r"/version/[1-9][0-9]*$", url.path)))
    local_blocks = (local_index and Path(source).name == "index.json" and (Path(source).parent / "blocks").is_dir())
    if args.detached or directory or (local_blocks and not (args.archive or args.full_download_limit)):
        if args.archive or args.full_download_limit:
            raise ValueError("Static blocks use an edition directory with no separate ZIP or full download")
        if directory:
            base = source
        elif local_index and Path(source).name == "index.json":
            base = Path(source).parent
        elif not local_index and source.endswith("/index.json"):
            base = source.removesuffix("index.json")
        else:
            raise ValueError("Static blocks require an edition directory or its index.json")
        return StaticEdition(base, index_sha256=args.index_sha256)
    return PortableRecords(args.index, index_sha256=args.index_sha256, archive=args.archive,
                           full_download_limit=args.full_download_limit)


def _portable_get(args, client=None):
    try:
        with _reader(args) as reader:
            if args.raw:
                _write_raw(reader.get_bytes(args.identifier, args.kind), args.output)
            else:
                result = (reader.receipt(args.identifier, args.kind) if args.receipt
                          else reader.get(args.identifier, args.kind))
                _write(_json_bytes(result), args.output)
    except zlib.error as error:
        raise ValueError("Invalid Portable archive compression") from error
    return 0


def _portable_manifest(args, client=None):
    with _reader(args) as reader:
        if args.full:
            result = reader.index
        else:
            result = {key: reader.index[key] for key in ("format", "edition", "counts", "archive")}
            result["index_sha256"] = reader.index_sha256
        _write(_json_bytes(result), args.output)
    return 0


def _descriptor_bytes(source, pin, label):
    _validate_source(source)
    if remote(source):
        if not pin:
            raise ValueError(f"An HTTP {label} requires its independently recorded SHA-256")
        with urlopen(Request(source, headers={"Accept-Encoding": "identity"}), timeout=45) as stream:
            _identity(stream)
            raw = stream.read(MAX_INDEX + 1)
    else:
        with Path(source).open("rb") as stream:
            raw = stream.read(MAX_INDEX + 1)
    if len(raw) > MAX_INDEX:
        raise ValueError(f"The {label} exceeds the supported size")
    if pin:
        _verify_bytes(raw, pin, f"The {label} differs from its SHA-256")
    return raw


def _location(source, identifier, pin):
    raw = _descriptor_bytes(source, pin, "record locator")
    previous = ""
    total = 0
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
            while line := stream.readline(LOCATOR_LINE_LIMIT + 1):
                total += len(line)
                if len(line) > LOCATOR_LINE_LIMIT or total > LOCATOR_DECOMPRESSED_LIMIT:
                    raise ValueError("Record locator exceeds the decompression bounds")
                row = json.loads(line)
                key = row.get("id") if isinstance(row, dict) else None
                if not isinstance(key, str) or key <= previous:
                    raise ValueError("Record locator does not contain ordered original IDs")
                if key == identifier:
                    return _validate_location(row), hashlib.sha256(raw).hexdigest()
                if key > identifier:
                    break
                previous = key
    except (EOFError, gzip.BadGzipFile, zlib.error) as error:
        raise ValueError("Invalid compressed record locator") from error
    raise KeyError(identifier)


def _validate_location(row):
    archive, member, size, pin = (row.get(key) for key in ("archive", "member", "bytes", "sha256"))
    if not isinstance(archive, str) or not re.fullmatch(r"records-[0-9]{4}\.zip", archive):
        raise ValueError("Record locator does not name a native ZIP shard")
    parts = member.split("/") if isinstance(member, str) else []
    if (len(parts) < 3 or parts[0] != "records" or not re.fullmatch(r"[0-9a-f]{2}", parts[1])
            or not parts[-1].endswith(".json") or any(
                part in ("", ".", "..") or "\\" in part or any(ord(char) < 32 or ord(char) == 127 for char in part)
                for part in parts
            )):
        raise ValueError("Record locator contains an invalid native ZIP member path")
    if (type(size) is not int or not 0 < size <= MAX_MEMBER or not isinstance(pin, str)
            or not re.fullmatch("[a-f0-9]{64}", pin)):
        raise ValueError("Record locator contains an invalid native ZIP member length or SHA-256")
    if not isinstance(row.get("type"), str) or not row["type"]:
        raise ValueError("Record locator does not give the catalogue family")
    return {key: row[key] for key in ("id", "type", "archive", "member", "bytes", "sha256")}


def _member_url(number, archive, member):
    return ZENODO_SITE + number + "/files/" + quote(archive, safe="") + "/container/" + quote(member, safe="/")


def _zip_member(path, member, size):
    try:
        with ZipFile(path) as archive:
            item = archive.getinfo(member)
            if (sum(entry.filename == member for entry in archive.infolist()) != 1
                    or item.is_dir() or stat.S_ISLNK(item.external_attr >> 16) or item.flag_bits & 1):
                raise ValueError("Expected one regular, unencrypted ZIP member at the specified path")
            if item.file_size != size:
                raise ValueError("ZIP member length does not match its inventory")
            with archive.open(item) as source:
                return source.read(size + 1)
    except (BadZipFile, zlib.error) as error:
        raise ValueError("Invalid ZIP archive") from error


def _zenodo_member(number, archive, member, size):
    with _zenodo_request(_member_url(number, archive, member)) as stream:
        _identity(stream)
        return stream.read(size + 1)


def _native_locate(args, client=None):
    row, digest = _location(args.locator, args.identifier, args.sha256)
    result = {**row, "locator_sha256": digest}
    if args.zenodo_record:
        result["zenodo_url"] = _member_url(args.zenodo_record, row["archive"], row["member"])
    _write(_json_bytes(result), args.output)
    return 0


def _native_member(args, client=None):
    row, _ = _location(args.locator, args.identifier, args.sha256)
    size = row["bytes"]
    if args.zenodo_record:
        if not args.sha256:
            raise ValueError("Supply an independently recorded locator SHA-256 for Zenodo member retrieval")
        raw = _zenodo_member(args.zenodo_record, row["archive"], row["member"], size)
    else:
        directory = args.directory
        if directory is None:
            if remote(args.locator):
                raise ValueError("Choose a local ZIP directory or a Zenodo version record")
            directory = Path(args.locator).parent / "native"
        raw = _zip_member(directory / row["archive"], row["member"], size)
    if len(raw) != size:
        raise ValueError("Native ZIP member length does not match the locator")
    _verify_bytes(raw, row["sha256"], "Native ZIP member differs from its SHA-256")
    if json.loads(raw)["profile"]["id"] != args.identifier:
        raise ValueError("Verified ZIP member has a different original identifier")
    _write_raw(raw, args.output)
    return 0


def _component_path(path):
    if not re.fullmatch(r"[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)*", path) or any(
            part in (".", "..") for part in path.split("/")):
        raise ArgumentTypeError("Expected an exact relative component path within the edition")
    return path


def _component_bundle(snapshot):
    bundle = snapshot["componentBundle"]
    name = bundle["path"]
    if not isinstance(name, str) or not re.fullmatch(r"edition-components-[a-f0-9]{64}\.zip", name):
        raise ValueError("The snapshot does not name a valid component ZIP")
    return name


def _zenodo_component(number, snapshot, member, size):
    name = _component_bundle(snapshot)
    try:
        return _zenodo_member(number, name, member, size)
    except HTTPError as error:
        if error.code not in (404, 405, 410, 500, 501, 502, 503, 504):
            raise
        error.close()

    bundle = snapshot["componentBundle"]
    expected_size = bundle.get("bytes")
    if type(expected_size) is not int or not 0 < expected_size <= FILE_LIMIT:
        raise ValueError("Whole component ZIP retrieval requires a known size of at most 32 MiB")
    pin = bundle.get("sha256")
    if not isinstance(pin, str) or name != f"edition-components-{pin}.zip":
        raise ValueError("Component ZIP filename and snapshot SHA-256 disagree")
    with open_zenodo_file(number, name) as source:
        _identity(source)
        raw = source.read(expected_size + 1)
    if len(raw) != expected_size:
        raise ValueError("Downloaded component ZIP length does not match the snapshot")
    _verify_bytes(raw, pin, "Downloaded component ZIP differs from its SHA-256")
    return _zip_member(io.BytesIO(raw), member, size)


def _component(args, client=None):
    if args.zenodo_record and not args.sha256:
        raise ValueError("Supply an independently recorded snapshot SHA-256 for Zenodo member retrieval")
    snapshot = json.loads(_descriptor_bytes(args.snapshot, args.sha256, "edition snapshot"))
    if snapshot["format"] != "openMusiXplora-edition-snapshot/1":
        raise ValueError("Unknown edition snapshot format")
    entry = snapshot["components"][args.path]
    size, pin = entry["bytes"], entry["sha256"]
    if (entry["path"] != args.path or type(size) is not int or not 0 < size <= MAX_MEMBER
            or not isinstance(pin, str) or not re.fullmatch(r"[a-f0-9]{64}", pin)):
        raise ValueError("Invalid component path, length or SHA-256 in the snapshot")
    if args.zenodo_record:
        raw = _zenodo_component(args.zenodo_record, snapshot, args.path, size)
    elif args.archive:
        raw = _zip_member(args.archive, args.path, size)
    elif remote(args.snapshot):
        relative = "../" + args.path if "/edition-snapshots/" in urlsplit(args.snapshot).path else args.path
        asset = urljoin(args.snapshot, relative)
        with urlopen(Request(asset, headers={"Accept-Encoding": "identity"}), timeout=45) as stream:
            _identity(stream)
            raw = stream.read(size + 1)
    else:
        root = Path(args.snapshot).parent
        if root.name == "edition-snapshots":
            root = root.parent
        asset = root / args.path
        if asset.is_file():
            with asset.open("rb") as stream:
                raw = stream.read(size + 1)
        else:
            raw = _zip_member(root / _component_bundle(snapshot), args.path, size)
    if len(raw) != size:
        raise ValueError("Component length does not match the snapshot")
    _verify_bytes(raw, pin, "The component differs from its SHA-256")
    _write_raw(raw, args.output)
    return 0


def _zenodo_files(args, client=None):
    endpoint = _zenodo_collection(args.record_id, args.draft)
    with _zenodo_request(endpoint, draft=args.draft) as stream:
        _identity(stream)
        raw = stream.read(MAX_INDEX + 1)
    if len(raw) > MAX_INDEX:
        raise ValueError("The Zenodo file listing exceeds the supported size")
    entries = json.loads(raw)["entries"]
    files = [{key: entry[key] for key in ("key", "size", "checksum", "mimetype", "status") if key in entry}
             for entry in entries]
    _write(_json_bytes({"record_id": args.record_id, "draft": args.draft, "files": files}), args.output)
    return 0


def _file_name(name):
    if (not name or name in (".", "..") or name.strip() != name or "/" in name or "\\" in name
            or len(name.encode("utf-8")) > 255 or any(ord(char) < 32 or ord(char) == 127 for char in name)):
        raise ArgumentTypeError("Expected one Zenodo filename, with no path")
    return name


def open_zenodo_file(record, name, *, draft=False):
    endpoint = _zenodo_collection(record_id(record), draft) + "/" + quote(_file_name(name), safe="") + "/content"
    return _zenodo_request(endpoint, draft=draft)


def _zenodo_file(args, client=None):
    if not args.max_bytes:
        raise ValueError("The download limit must be greater than zero")
    digest = hashlib.sha256()
    total = 0
    with _output_file(args.output) as destination, open_zenodo_file(args.record_id, args.filename, draft=args.draft) as source:
        _identity(source)
        if source.headers.get("Content-Length", "").isdigit() and int(source.headers["Content-Length"]) > args.max_bytes:
            raise ValueError("The requested file exceeds --max-bytes")
        while chunk := source.read(min(COPY_SIZE, args.max_bytes - total + 1)):
            total += len(chunk)
            if total > args.max_bytes:
                raise ValueError("The requested file exceeds --max-bytes")
            digest.update(chunk)
            destination.write(chunk)
        if digest.hexdigest() != args.sha256:
            raise ValueError("Downloaded file differs from its SHA-256")
    print(f"Saved {total:,} verified bytes to {args.output}", file=sys.stderr)
    return 0


def _portable_arguments(command):
    command.add_argument("index", help="Portable index.json or edition directory, local or HTTP(S)")
    command.add_argument("--index-sha256", type=sha256_value, help="Required when reading an HTTP index")
    source = command.add_mutually_exclusive_group()
    source.add_argument("--archive", help="Local file or mirror URL for the exact same ZIP")
    source.add_argument("--detached", action="store_true", help="Read static blocks instead of a ZIP")
    command.add_argument("--full-download-limit", type=byte_count, default=0, metavar="BYTES",
                         help="Allow a verified whole ZIP download if HTTP ranges are unavailable")
    command.add_argument("--output", type=Path, help="Save to a new output file")


def _locator_arguments(command):
    command.add_argument("locator", help="record-locations.jsonl.gz file or URL")
    command.add_argument("identifier", metavar="ID", help="Exact original ID")
    command.add_argument("--sha256", type=sha256_value, help="Locator SHA-256 from the verified edition snapshot")
    command.add_argument("--output", type=Path, help="Save to a new output file")


def _native_record_argument(command):
    command.add_argument("--zenodo-record", metavar="RECORD_ID", nargs="?", const=EDITION_1_RECORD, type=record_id,
                         help="Use a Zenodo version record. This flag alone selects the reserved Edition 1 record.")


def add_parser(subparsers):
    archive = subparsers.add_parser("archive", help="Read verified dataset files, records or evidence")
    commands = archive.add_subparsers(dest="archive_action", required=True)

    get = commands.add_parser("get", help="Read an exact record or evidence row from a Portable archive")
    _portable_arguments(get)
    get.add_argument("identifier", metavar="ID", help="Exact original ID or evidence locator")
    get.add_argument("--kind", choices=("records", "evidence"), default="records")
    format_options = get.add_mutually_exclusive_group()
    format_options.add_argument("--raw", action="store_true", help="Return the original verified JSON bytes")
    format_options.add_argument("--receipt", action="store_true", help="Return the member extent and SHA-256")
    get.set_defaults(handler=_portable_get)

    manifest = commands.add_parser("manifest", help="Inspect a Portable manifest without retrieving the ZIP")
    _portable_arguments(manifest)
    manifest.add_argument("--full", action="store_true", help="Include all block and component descriptors")
    manifest.set_defaults(handler=_portable_manifest)

    locate = commands.add_parser("locate", help="Find the exact native ZIP shard, member and checksum for one ID")
    _locator_arguments(locate)
    _native_record_argument(locate)
    locate.set_defaults(handler=_native_locate)

    member = commands.add_parser("member", help="Retrieve one exact native JSON file and verify its bytes")
    _locator_arguments(member)
    storage = member.add_mutually_exclusive_group()
    storage.add_argument("--directory", type=Path, help="Directory with native ZIPs; defaults to native/ next to the locator")
    _native_record_argument(storage)
    member.set_defaults(handler=_native_member)

    component = commands.add_parser("component", help="Retrieve a verified RDF file or other edition snapshot component")
    component.add_argument("snapshot", help="Local edition-snapshot.json or its HTTP(S) URL")
    component.add_argument("path", type=_component_path, help="Exact relative component path from the snapshot")
    component.add_argument("--sha256", type=sha256_value, help="Independently recorded snapshot SHA-256")
    component.add_argument("--output", type=Path, help="Save to a new output file")
    component_source = component.add_mutually_exclusive_group()
    component_source.add_argument("--archive", type=Path, help="Local component ZIP")
    _native_record_argument(component_source)
    component.set_defaults(handler=_component)

    listing = commands.add_parser("zenodo-files", help="List files on a Zenodo version record or its private draft")
    listing.add_argument("record_id", nargs="?", type=record_id, default=EDITION_1_RECORD)
    listing.add_argument("--draft", action="store_true", help="Read the private draft using ZENODO_API_KEY")
    listing.add_argument("--output", type=Path, help="Save the inventory to a new file")
    listing.set_defaults(handler=_zenodo_files)

    download = commands.add_parser("zenodo-file", help="Download one version-specific Zenodo file with a SHA-256 check")
    download.add_argument("filename", type=_file_name, help="Exact filename from the file inventory")
    download.add_argument("--record-id", type=record_id, default=EDITION_1_RECORD)
    download.add_argument("--draft", action="store_true", help="Read a draft file using ZENODO_API_KEY")
    download.add_argument("--sha256", type=sha256_value, required=True, help="Independently verified file checksum")
    download.add_argument("--max-bytes", type=byte_count, default=FILE_LIMIT,
                          help="Explicit byte budget for the download, 32 MiB by default")
    download.add_argument("--output", type=Path, required=True, help="Save to a new output file")
    download.set_defaults(handler=_zenodo_file)
