"""Verify an already published Zenodo version and its actual portable distribution via GET."""
from email.utils import parsedate_to_datetime
import errno
import hashlib
from http.client import IncompleteRead
import json
import re
import sys
from pathlib import Path
import socket
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from edition_dates import same_registration

if __package__:
    from .retain_edition import component_fingerprints
else:
    from retain_edition import component_fingerprints

SHA = re.compile("[0-9a-f]{64}")
FILES = {"index": "index.json", "archive": "records.zip"}
PLAN_FORMAT = "openMusiXplora-zenodo-plan/1"
NATIVE_BINDING_FORMAT = "openMusiXplora-zenodo-binding/1"
RECORD_LAYOUT = "record"
NATIVE_LAYOUT = "native-zip-members"


def record_url(record_id):
    if not isinstance(record_id, str) or not re.fullmatch("[1-9][0-9]{0,19}", record_id):
        raise ValueError("Expected a numbered Zenodo version record")
    return "https://zenodo.org/api/records/" + record_id


def file_name(name):
    """A single provider filename, independent of its URL encoding."""
    if (
        not isinstance(name, str) or not name or name in {".", ".."}
        or name != name.strip() or "/" in name or "\\" in name
        or any(ord(char) < 32 or ord(char) == 127 for char in name)
        or len(name.encode("utf-8")) > 255
    ):
        raise ValueError("Expected a single Zenodo filename")
    return name


def version_doi(record_id):
    record_url(record_id)
    return "10.5281/zenodo." + record_id


def version_metadata(record_id, doi):
    endpoint = record_url(record_id)
    if doi != version_doi(record_id):
        raise ValueError("Supply a version DOI matching the Zenodo record ID")
    metadata = json.loads(small(endpoint, 16 << 20))
    if (
        not isinstance(metadata, dict) or str(metadata.get("id")) != record_id or metadata.get("status") != "published"
        or metadata.get("doi") != doi or metadata.get("conceptdoi") == doi
    ):
        raise ValueError("Expected a published, version-specific Zenodo record")
    return metadata


def content_url(record_id, name):
    return record_url(record_id) + "/files/" + quote(file_name(name), safe="") + "/content"


def member_url(record_id, name, member):
    record_url(record_id)
    return (
        "https://zenodo.org/records/" + record_id + "/files/" + quote(file_name(name), safe="")
        + "/container/" + quote(member, safe="/")
    )


def archive_names(names, local_names, *, identity_allowed=False):
    """Resolve an explicit one-to-one mapping from verified local ZIPs."""
    if identity_allowed and names == "same-names":
        names = {name: name for name in local_names}
    if not isinstance(names, dict) or not names or set(names) != set(local_names):
        raise ValueError("Supply a remote filename for every verified local ZIP")
    selected = {local: file_name(name) for local, name in names.items()}
    if any(not name.lower().endswith(".zip") for name in selected.values()):
        raise ValueError("Each remote archive must be a ZIP")
    if len(set(selected.values())) != len(selected):
        raise ValueError("Remote ZIP filenames must be distinct")
    return selected


def validate_plan(plan, edition, local_names):
    if (not isinstance(plan, dict) or plan.get("format") != PLAN_FORMAT
            or plan.get("edition") != {"number": edition["number"], "id": edition["id"]}):
        raise ValueError("The Zenodo plan must describe the exact numbered data edition")
    record_id = plan.get("record_id")
    doi = plan.get("version_doi")
    layout = plan.get("archive_layout")
    if record_id is None or doi is None or layout is None:
        raise ValueError("The Zenodo plan is pending. Fill in the version record ID, DOI and archive layout after publication")
    if doi != version_doi(record_id):
        raise ValueError("Supply a version DOI matching the Zenodo record ID")
    if not isinstance(layout, dict) or layout.get("mode") not in (RECORD_LAYOUT, NATIVE_LAYOUT):
        raise ValueError("Choose the record or native-zip-members layout")
    fields = {"mode", "portable_index"}
    if layout["mode"] == NATIVE_LAYOUT:
        fields |= {"native_manifest", "archives"}
    if set(layout) != fields:
        raise ValueError("Supply exactly the fields required by the selected Zenodo layout")
    index = file_name(layout.get("portable_index"))
    result = {"mode": layout["mode"], "portable_index": index}
    if layout["mode"] == NATIVE_LAYOUT:
        inventory = file_name(layout.get("native_manifest"))
        archives = archive_names(layout.get("archives"), local_names, identity_allowed=True)
        if index == inventory or index in archives.values() or inventory in archives.values():
            raise ValueError("The index, inventory and archives require distinct Zenodo filenames")
        result.update(native_manifest=inventory, archives=archives)
    return record_id, doi, result


def validate_binding(binding):
    rid = binding["record_id"]
    endpoint = record_url(rid)
    if binding["version_doi"] != "10.5281/zenodo." + rid or binding["record_url"] != "https://zenodo.org/records/" + rid:
        raise ValueError("Version DOI or landing page disagrees with the Zenodo record")
    names = dict(FILES)
    preservation = {"deposit_manifest": "ro-crate-metadata.json", "collection_index": "hdm-collection-index.jsonl.gz",
                    "deposit_guide": "START-HERE.md"}
    if preservation.keys() & binding["files"].keys():
        names.update(preservation)
    if set(binding["files"]) != set(names):
        raise ValueError("Unexpected or incomplete Zenodo file binding")
    for role, name in names.items():
        file = binding["files"][role]
        if (file["name"] != name or file["url"] != endpoint + "/files/" + name + "/content"
                or type(file["bytes"]) is not int or file["bytes"] < 1 or not SHA.fullmatch(file["sha256"])):
            raise ValueError("Invalid Zenodo version file binding")


def get(url):
    request = Request(url, headers={"User-Agent": "openMusiXplora/1.0 (+https://musixplora.modavis.org)",
                                     "Accept-Encoding": "identity"})
    return urlopen(request, timeout=60)


class ShortRead(ValueError):
    """The transport ended before the advertised number of bytes arrived."""


def retry_read(read):
    """Restart an idempotent read from byte zero with bounded backoff."""
    transient = {408, 429, 500, 502, 503, 504}
    connection_errors = {errno.ECONNRESET, errno.ECONNABORTED, errno.ECONNREFUSED,
                         errno.ETIMEDOUT, errno.EPIPE, socket.EAI_AGAIN}
    for attempt in range(4):
        try:
            return read()
        except (HTTPError, URLError, OSError, IncompleteRead, ShortRead) as exc:
            delay = 2 ** attempt
            if isinstance(exc, HTTPError):
                if exc.code not in transient or attempt == 3:
                    raise
                headers = exc.headers or {}
                retry_after = headers.get("Retry-After")
                try:
                    if retry_after is not None:
                        if retry_after.strip().isdecimal():
                            delay = max(delay, int(retry_after))
                        else:
                            delay = max(delay, parsedate_to_datetime(retry_after).timestamp() - time.time())
                    elif exc.code == 429 and headers.get("X-RateLimit-Reset"):
                        delay = max(delay, float(headers["X-RateLimit-Reset"]) - time.time())
                except (TypeError, ValueError, OverflowError):
                    pass
                if delay > 60:
                    raise
                exc.close()
            else:
                cause = exc.reason if isinstance(exc, URLError) else exc
                if (attempt == 3 or not (isinstance(cause, (TimeoutError, ConnectionError, IncompleteRead, ShortRead))
                        or getattr(cause, "errno", None) in connection_errors)):
                    raise
            time.sleep(delay)


def small(url, limit):
    def read():
        with get(url) as response:
            data = response.read(limit + 1)
            advertised = getattr(response, "headers", {}).get("Content-Length")
            if advertised and advertised.isdecimal() and len(data) < min(int(advertised), limit + 1):
                raise ShortRead("Incomplete Zenodo metadata or index")
        if len(data) > limit:
            raise ValueError("Zenodo metadata or index exceeds its size bound")
        return data
    return retry_read(read)


def file_digest_at(url, size):
    def read():
        digest = hashlib.sha256()
        remaining = size
        with get(url) as stream:
            while remaining:
                data = stream.read(min(remaining, 1 << 20))
                if not data:
                    raise ShortRead("Incomplete Zenodo file")
                remaining -= len(data)
                digest.update(data)
            if stream.read(1):
                raise ValueError("Zenodo returned more bytes than the recorded file size")
        return digest.hexdigest()
    return retry_read(read)


def verify(root, entry, rid, version_doi, index_sha256):
    endpoint = record_url(rid)
    if version_doi != "10.5281/zenodo." + rid or not SHA.fullmatch(index_sha256):
        raise ValueError("Supply a version DOI matching the record ID and the reviewed index SHA-256")
    details = json.loads(small(endpoint, 8 << 20))
    if (str(details["id"]) != rid or details.get("status") != "published" or details.get("doi") != version_doi
            or details.get("conceptdoi") == version_doi):
        raise ValueError("Zenodo does not identify this record as the published version DOI")
    files = {}
    for role, name in FILES.items():
        matched = [f for f in details["files"] if f["key"] == name]
        url = endpoint + "/files/" + name + "/content"
        if len(matched) != 1 or matched[0]["links"].get("self") != url:
            raise ValueError("Missing or mismatched version-specific Zenodo file: " + name)
        file = matched[0]
        if type(file["size"]) is not int or file["size"] <= 0:
            raise ValueError("Invalid Zenodo file size")
        files[role] = {"name": name, "url": url, "bytes": file["size"]}
        if file.get("id"):
            files[role]["file_id"] = file["id"]
    index_file, archive = files["index"], files["archive"]
    raw = small(index_file["url"], min(index_file["bytes"], 32 << 20))
    index_file["sha256"] = hashlib.sha256(raw).hexdigest()
    if index_file["sha256"] != index_sha256 or len(raw) != index_file["bytes"]:
        raise ValueError("Published index differs from its reviewed SHA-256 or recorded length")
    index = json.loads(raw)
    expected = {"catalogue": json.loads((root / "downloads/manifest.json").read_bytes())["release"],
                "place_snapshot": json.loads((root / "public-data/place-snapshot-manifest.json").read_bytes())["version"],
                "source_fingerprints": component_fingerprints(root)}
    if (index.get("format") != "openMusiXplora-portable-records/1"
            or not same_registration(index["edition"], {"id": root.name, **entry})
            or any(index["edition"].get(k) != v for k, v in expected.items())
            or index["counts"]["records"] != entry["original_ids"]):
        raise ValueError("The published portable index belongs to a different catalogue edition")
    pin = index["archive"]
    if (pin.get("name") != archive["name"] or pin.get("bytes") != archive["bytes"]
            or not SHA.fullmatch(pin["sha256"])):
        raise ValueError("The Zenodo archive does not match its index descriptor")
    archive["sha256"] = file_digest_at(archive["url"], archive["bytes"])
    if archive["sha256"] != pin["sha256"]:
        raise ValueError("Published ZIP differs from the verified index SHA-256")
    if rid == "24567547":
        if __package__:
            from . import edition_download as release
        else:
            import edition_download as release
        release.check_public()
        published = {item["key"]: item for item in details["files"]}
        for role, name in (("deposit_manifest", release.HDM_NAME),
                           ("collection_index", "hdm-collection-index.jsonl.gz"),
                           ("deposit_guide", "START-HERE.md")):
            pin = release.entry(name)
            url = content_url(rid, name)
            item = published.get(name, {})
            if (item.get("size") != pin["bytes"] or item.get("links", {}).get("self") != url
                    or file_digest_at(url, pin["bytes"]) != pin["sha256"]):
                raise ValueError(f"Published preservation file differs from its release pin: {name}")
            files[role] = {"name": name, "bytes": pin["bytes"], "sha256": pin["sha256"], "url": url}
    result = {"record_id": rid, "version_doi": version_doi, "record_url": "https://zenodo.org/records/" + rid,
              "files": files}
    validate_binding(result)
    return result
