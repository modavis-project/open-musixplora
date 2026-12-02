"""Bounded catalogue requests and checksummed downloads."""

import hashlib
import ipaddress
import json
from pathlib import Path
import re
import shutil
from urllib.parse import quote, urlencode, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

LIVE = "https://musixplora.modavis.org"
LOCAL = "http://127.0.0.1:5487"
MAX_REPLY = 64 << 20
EDITION = re.compile(r"(?:[1-9][0-9]*|ed-[0-9a-f]{20})")
FINGERPRINT = re.compile(r"ed-[0-9a-f]{20}")


def part(value):
    if not value or value in (".", "..") or any(c in "/\\" or ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError("Supply an exact identifier without slashes or control characters.")
    return quote(value, safe="")


def origin_key(url):
    parsed = urlsplit(url)
    return parsed.scheme, parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80)


def base_url(raw):
    if any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in raw):
        raise ValueError("Use an origin without whitespace or control characters.")
    parsed = urlsplit(raw)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Use an HTTPS origin or a local HTTP preview origin.")
    if parsed.path.rstrip("/") or parsed.query or parsed.fragment or "\\" in raw:
        raise ValueError("The catalogue base URL must be an origin, without a path, query or fragment.")
    if parsed.scheme == "http":
        try:
            loopback = ipaddress.ip_address(parsed.hostname).is_loopback
        except ValueError:
            loopback = parsed.hostname == "localhost"
        if not loopback:
            raise ValueError("Plain HTTP is supported for loopback previews only.")
    origin_key(raw)
    return raw.rstrip("/")


class SameOriginRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urlsplit(newurl)
        if origin_key(req.full_url) != origin_key(newurl) or parsed.username or parsed.password:
            raise ValueError("The catalogue redirected to a different origin. Select it explicitly.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Client:
    def __init__(self, origin, edition="current", timeout=20):
        self.origin = base_url(origin)
        self.edition = None if edition == "current" else edition
        if self.edition and not EDITION.fullmatch(self.edition):
            raise ValueError("Use current, a positive edition number, or an ed-… fingerprint.")
        self.timeout = timeout
        self.fingerprint = self.edition if self.edition and FINGERPRINT.fullmatch(self.edition) else None
        self.opener = build_opener(SameOriginRedirect())

    def path(self, endpoint, query=None):
        if not endpoint.startswith("/") or endpoint.startswith("//"):
            raise ValueError("Use a catalogue endpoint path.")
        selector = self.edition or self.fingerprint
        prefix = f"/version/{selector}" if selector else ""
        return prefix + endpoint + ("?" + urlencode(query) if query else "")

    def target(self, path):
        url = urljoin(self.origin + "/", path)
        parsed = urlsplit(url)
        if (origin_key(url) != origin_key(self.origin) or parsed.username or parsed.password
                or parsed.fragment or "\\" in path or any(ord(c) < 32 for c in path)):
            raise ValueError("The catalogue returned a link outside its configured origin.")
        return url

    def open(self, path, accept="application/json"):
        request = Request(self.target(path), headers={
            "Accept": accept, "Accept-Encoding": "identity", "User-Agent": "openmxp-cli/0.1",
        })
        response = self.opener.open(request, timeout=self.timeout)
        found = response.headers.get("X-Catalogue-Edition")
        if found and FINGERPRINT.fullmatch(found):
            if self.fingerprint and self.fingerprint != found:
                response.close()
                raise ValueError("The data edition changed during this request sequence.")
            self.fingerprint = found
        if response.headers.get("Content-Encoding", "identity").lower() != "identity":
            response.close()
            raise ValueError("The endpoint returned an unexpected content encoding.")
        return response

    def read(self, path, accept="application/json", *, limit=MAX_REPLY):
        with self.open(path, accept) as response:
            if response.headers.get_content_type() != accept:
                raise ValueError(f"The endpoint returned {response.headers.get_content_type()} instead of {accept}.")
            length = response.headers.get("Content-Length", "")
            raw = response.read(limit + 1)
        if len(raw) > limit:
            raise ValueError("The response exceeds the CLI size limit. Request a smaller selection.")
        if length.isascii() and length.isdigit() and len(raw) != int(length):
            raise ValueError("The endpoint ended before the declared response size.")
        return raw

    def json(self, path):
        result = json.loads(self.read(path))
        if not isinstance(result, dict):
            raise ValueError("The catalogue returned an unexpected JSON document.")
        return result

    def pages(self, path, max_pages):
        initial = endpoint_path(path)
        first = None
        rows = []
        seen = set()
        remaining = MAX_REPLY
        for _ in range(max_pages):
            url = self.target(path)
            if url in seen or endpoint_path(url) != initial:
                raise ValueError("The catalogue returned an invalid continuation link.")
            seen.add(url)
            raw = self.read(path, limit=remaining)
            remaining -= len(raw)
            payload = json.loads(raw)
            if not isinstance(payload, dict):
                raise ValueError("The catalogue returned an unexpected JSON document.")
            first = payload if first is None else first
            page_rows = payload.get("items")
            if not isinstance(page_rows, list):
                if max_pages == 1:
                    return payload
                raise ValueError("The selected response has no item list to paginate.")
            rows.extend(page_rows)
            path = payload.get("next")
            if not path:
                break
            if not isinstance(path, str):
                raise ValueError("The catalogue returned an invalid continuation link.")
        result = {**first, "items": rows}
        if path:
            result["next"] = path
        else:
            result.pop("next", None)
        return result


def endpoint_path(address):
    path = urlsplit(address).path
    return re.sub(r"^/version/(?:[1-9][0-9]*|ed-[0-9a-f]{20})(?=/)", "", path)


def download(client, route, destination, size, digest):
    if type(size) is not int or size < 0 or not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("The download entry has no valid size and SHA-256.")
    destination = Path(destination)
    if shutil.disk_usage(destination.parent).free < size:
        raise ValueError("The destination does not have enough free space for this file.")
    checksum = hashlib.sha256()
    with client.open(route, "*/*") as response:
        with destination.open("xb") as target:
            try:
                remaining = size
                while remaining:
                    chunk = response.read(min(1 << 20, remaining))
                    if not chunk:
                        raise ValueError("The download ended before the declared size.")
                    target.write(chunk)
                    checksum.update(chunk)
                    remaining -= len(chunk)
                if response.read(1) or checksum.hexdigest() != digest:
                    raise ValueError("The download did not match the manifest size and SHA-256.")
                target.flush()
            except BaseException:
                target.close()
                destination.unlink()
                raise
    return {"path": str(destination), "bytes": size, "sha256": digest, "edition": client.fingerprint}
