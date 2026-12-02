"""Read-only catalogue editions, independent of the current deployment slot."""

import argparse
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from datetime import date
from functools import lru_cache, wraps
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import threading

from catalogue import Catalogue, ORIGIN
from edition_dates import public_dates, same_registration

HERE = Path(__file__).resolve().parent
DEFAULTS = {
    "public_data": HERE / "public-data",
    "vocabulary": HERE / "vocabulary-data.json",
}
_SELECTED = ContextVar("catalogue_edition", default=None)


def current():
    return _SELECTED.get()


@contextmanager
def selected(edition):
    token = _SELECTED.set(edition)
    try:
        yield edition
    finally:
        _SELECTED.reset(token)


def data_path(component):
    edition = current()
    return getattr(edition, component) if edition else DEFAULTS[component]


def data_cache(component, size=4):
    """Key shared read-only indexes by the selected component, including parallel requests."""

    def decorate(fn):
        @lru_cache(maxsize=size)
        def cached(_component_path, *args):
            return fn(*args)

        @wraps(fn)
        def wrapper(*args):
            return cached(data_path(component), *args)

        return wrapper

    return decorate


@data_cache("vocabulary")
def vocabulary_module():
    """Keep the checksum-bound enrichment program and its private index for each edition."""
    import vocabulary

    data = data_path("vocabulary")
    if data == DEFAULTS["vocabulary"]:
        return vocabulary
    # The preserved program locates its JSON registry beside __file__. Give each
    # edition a fresh module namespace so the original @cache stays isolated.
    # Only the installed, trusted Python source is loaded from disk.
    spec = importlib.util.spec_from_file_location(
        "edition_vocabulary", vocabulary.__file__
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.__file__ = str(data.with_name("vocabulary.py"))
    return module


def edition_path(selector, path):
    return "/version/" + selector + path


def citation_url(path):
    return ORIGIN + edition_path(current().selector, path)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@dataclass(frozen=True)
class Edition:
    id: str
    root: Path
    public_data: Path
    vocabulary: Path
    base: str
    supplement: str
    fingerprints: dict
    number: int | None = None
    issued: str | None = None
    note: dict = field(default_factory=dict)
    package_revisions: tuple = ()
    original_ids: int | None = None
    semantic_id: str | None = None
    deposit: dict | None = None

    @property
    def version_doi(self):
        if self.deposit:
            return self.deposit["version_doi"]
        doi = os.getenv("OPENMXP_ZENODO_DOI", "")
        if os.getenv("OPENMXP_ZENODO_RELEASE") == self.id and re.fullmatch(r"10\.5281/zenodo\.[1-9][0-9]*", doi):
            return doi
        return None

    @property
    def selector(self):
        """The immutable public number, or the fingerprint of an unregistered build."""
        return str(self.number) if self.number is not None else self.id

    @classmethod
    def read(cls, root, public_data=None, vocabulary=None, *, packaged=False):
        root = Path(root).resolve()

        def component(value, name, default):
            if value is not None:
                return Path(value).resolve()
            local = root / name
            return local if local.exists() or not packaged else default

        public_data = component(public_data, "public-data", DEFAULTS["public_data"])
        vocabulary = component(
            vocabulary, "vocabulary-data.json", DEFAULTS["vocabulary"]
        )
        base_path = root / "downloads" / "manifest.json"
        supplement_path = public_data / "place-snapshot-manifest.json"
        base = json.loads(base_path.read_bytes())["release"]
        supplement_manifest = json.loads(supplement_path.read_bytes())
        supplement = supplement_manifest["version"]
        for f in supplement_manifest["files"]:
            if f["name"] not in ("place-snapshot.json", "place-snapshot.zip"):
                raise ValueError("Unknown place snapshot distribution")
            file = public_data / f["name"]
            if file.stat().st_size != f["bytes"] or sha256(file) != f["sha256"]:
                raise ValueError("Changed place snapshot distribution: " + f["name"])
        fingerprints = {
            "catalogue_manifest_sha256": sha256(base_path),
            "place_manifest_sha256": sha256(supplement_path),
            "vocabulary_sha256": sha256(vocabulary),
        }
        seed = json.dumps(fingerprints, separators=(",", ":"), sort_keys=True).encode(
            "ascii"
        )
        ident = "ed-" + hashlib.sha256(seed).hexdigest()[:20]
        return cls(ident, root, public_data, vocabulary, base, supplement, fingerprints)

    def descriptor(self):
        return {
            "id": self.id,
            "number": self.number,
            **public_dates({"id": self.id, "number": self.number, "issued": self.issued}),
            "catalogue": self.base,
            "place_snapshot": self.supplement,
            "checksums": self.fingerprints,
            "note": self.note,
            "original_ids": self.original_ids,
            "semantic_id": self.semantic_id,
            **({"deposit": self.deposit} if self.deposit else {}),
            "package_revisions": [
                {**item, "manifest": edition_path(self.selector, "/packages/" + item["id"] + "/downloads/manifest.json"),
                 "place_manifest": edition_path(self.selector, "/packages/" + item["id"] + "/downloads/place-snapshot-manifest.json")}
                for item in self.package_revisions
            ],
            "url": edition_path(self.selector, "/api/v1/release"),
            "html": edition_path(self.selector, "/downloads"),
        }


class Registry:
    def __init__(self, catalogue, archives=None, *, state=None, previous=None):
        self.reviews = []
        self.managed = False
        if archives is not None:
            archives = Path(archives)
            if state is None:
                state = json.loads((archives / "published.json").read_bytes())
            self._published(archives, state, previous)
            return
        # A standalone preview has no public edition number or historical aliases.
        self.active = Edition.read(catalogue.root, packaged=True)
        self.editions = {self.active.id: self.active}
        self.catalogues = {self.active.id: catalogue}
        self.numbers = {}
        self.aliases = {self.active.base: self.active.id, self.active.supplement: self.active.id}

    def _published(self, archives, state, previous):
        # The publication register is authoritative. Staging directories and crash
        # remnants are never inferred to be public merely because they are on disk.
        self.managed = True
        if state["schema"] != 1 or state["current"] not in state["editions"]:
            raise ValueError("Invalid publication register")
        self.editions, self.catalogues, self.numbers = {}, {}, {}
        self.archives = archives
        for key, registration in state["editions"].items():
            if not re.fullmatch(r"ed-[0-9a-f]{20}", key):
                raise ValueError("Invalid published fingerprint")
            root = archives / key
            descriptor = json.loads((root / "edition.json").read_bytes())
            number, issued = registration["number"], registration["issued"]
            if (not same_registration(descriptor, {"id": key, "number": number, "issued": issued})
                    or type(number) is not int or number < 1 or str(number) in self.numbers
                    or date.fromisoformat(issued).isoformat() != issued):
                raise ValueError("Published edition number or date disagrees with its retained descriptor")
            issued = public_dates(descriptor)["issued"]
            if previous and key in previous.editions:
                item, cat = previous.editions[key], previous.catalogues[key]
                if (item.number != number or item.issued != issued
                        or (item.deposit and item.deposit != registration.get("deposit"))):
                    raise ValueError("A previous publication has been rebound")
            else:
                item = Edition.read(root)
                cat = Catalogue(root)
                if item.id != key or cat.release != item.base:
                    raise ValueError("Retained data differs from publication register: " + key)
            self.editions[key] = replace(item, number=number, issued=issued, note=registration["note"],
                                         package_revisions=tuple(registration["package_revisions"]),
                                         original_ids=registration["original_ids"], semantic_id=registration["semantic_id"],
                                         deposit=registration.get("deposit"))
            self.catalogues[key] = cat
            self.numbers[str(number)] = key
        self.aliases = state["component_aliases"]
        if any(target not in self.editions for target in self.aliases.values()):
            raise ValueError("Published component points to an unavailable edition")
        if previous and (previous.numbers.items() - self.numbers.items() or
                         previous.aliases.items() - self.aliases.items()):
            raise ValueError("Publication register lost an issued identifier")
        self.active = self.editions[state["current"]]
        self.reviews = state["reviews"]

    def snapshot(self):
        return self

    def resolve(self, key):
        return self.editions[self.numbers.get(key, self.aliases.get(key, key))]


class LiveRegistry:
    """One complete registry snapshot per request, refreshed on atomic file replacement."""

    def __init__(self, catalogue, archives):
        self.catalogue = catalogue
        self.archives = Path(archives)
        self.journal = self.archives / "published.json"
        self._lock = threading.Lock()
        self._identity = None
        self._registry = None
        self.snapshot()

    def snapshot(self):
        stat = self.journal.stat()
        identity = (stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_size)
        if identity == self._identity:
            return self._registry
        with self._lock:
            # Capture state and its identity from the same opened inode; later
            # atomically committed versions will be noticed on the next request.
            with self.journal.open("rb") as stream:
                stat = os.fstat(stream.fileno())
                identity = (stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_size)
                if identity != self._identity:
                    state = json.load(stream)
                    snapshot = Registry(self.catalogue, self.archives, state=state, previous=self._registry)
                    self._registry = snapshot
                    self._identity = identity
            return self._registry


@lru_cache(maxsize=2)
def standalone(catalogue):
    return Registry(catalogue)


# Generated page attributes and API links have root-relative or deployment HTTPS URLs.
# Only catalogue resources are scoped. External identifiers and source text stay verbatim.
_SCOPED = re.compile(
    r"^/(?:en|de|id|mxp|resolve|data|downloads|api|vocab|place-snapshot|citation|evidence)(?:/|\?|#|$)|^/(?:context\.jsonld|openapi\.json)(?:\?|$)"
)
_ATTR = re.compile(r'(?P<attr>\s(?:href|action)=")(?P<url>[^"<>]*)"')


def pin_url(url, ident):
    absolute = url.startswith(ORIGIN + "/")
    suffix = url[len(ORIGIN) :] if absolute else url
    if not _SCOPED.match(suffix):
        return url
    return (ORIGIN if absolute else "") + edition_path(ident, suffix)


def pin_html(html, ident):
    return _ATTR.sub(
        lambda m: (
            m[0]
            if html.startswith(" data-current", m.end())
            else m["attr"] + pin_url(m["url"], ident) + '"'
        ),
        html,
    )


_URL_FIELDS = frozenset(
    {
        "url",
        "href",
        "@context",
        "next",
        "evidence",
        "release",
        "downloads",
        "api",
        "vocabulary",
        "citation_base",
        "concordance",
        "place_snapshot",
        "replacement",
        "members_url",
        "place_url",
        "event",
        "contentUrl",
    }
)


def pin_json(value, ident, field="", in_links=False, linked_data=False):
    if isinstance(value, dict):
        scoped = {
            k: pin_json(v, ident, k, field == "links", linked_data)
            for k, v in value.items()
        }
        if (
            isinstance(value.get("id"), str)
            and value["id"].startswith("/vocab/")
            and "scheme" in value
        ):
            # Keep the concept identifier across editions alongside its edition-specific description.
            scoped["url"] = pin_url(value["id"], ident)
        return scoped
    if isinstance(value, list):
        return [pin_json(v, ident, field, in_links, linked_data) for v in value]
    if isinstance(value, str):
        if in_links or field in _URL_FIELDS:
            return pin_url(value, ident)
        if linked_data:
            if field in ("collection", "source"):
                return pin_url(value, ident)
            if field == "@id" and value.startswith(ORIGIN + "/api/"):
                return pin_url(value, ident)
    return value


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Calculate the edition ID from a sealed distribution"
    )
    parser.add_argument("--release", required=True, type=Path)
    parser.add_argument("--public-data", type=Path)
    parser.add_argument("--vocabulary", type=Path)
    args = parser.parse_args()
    print(
        Edition.read(args.release, args.public_data, args.vocabulary, packaged=True).id
    )
