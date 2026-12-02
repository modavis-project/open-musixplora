"""Indexed lookup of a read-only openMusiXplora release."""

from base64 import b64decode
from hashlib import sha256
import json
import os
import re
import sqlite3
import unicodedata
import zlib
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlencode

from public_identifiers import ORIGIN, part, public_id
FAMILIES = (
    "Person",
    "Place",
    "Organization",
    "Object",
    "Event",
    "Resource",
    "Sound",
    "Entity",
)
SECTIONS = ("relationships", "identifiers", "statements", "evidence")
PRESENCE_FORMAT = "openMusiXplora-search-presence/1"
PRESENCE_FILE = "search-presence.json"
PRESENCE_BITS = {kind: 1 << offset for offset, kind in enumerate(SECTIONS)}
STATUSES = ("master", "reference_only", "snapshot_reference")
SORTS = ("relevance", "name", "id")
STATUS_ORDER_SQL = "case c.status when 'master' then 0 when 'reference_only' then 1 else 2 end"
ADVANCED_KEYS = ("status", "identifier_scheme", "has", "place", "place_role")
STRUCTURED_KEYS = ("date_basis", "year_from", "year_to", "date_match", "keys_min", "keys_max",
                   "manuals_min", "manuals_max", "registers_min", "registers_max")
SCANS_WITHOUT_FILES = ("5419020", "5429020")
# Use the same family order as the archive navigation, before applying pagination.
FAMILY_ORDER_SQL = (
    "case c.type "
    + " ".join(f"when '{kind}' then {i}" for i, kind in enumerate(FAMILIES))
    + f" else {len(FAMILIES)} end"
)


# Facets refer to source-controlled schemes. Their results are distinct records.
FACET_SCHEMES = {
    "Person": ("music-occupation", "sector"),
    "Place": ("place-name-type",),
    "Organization": ("place-role",),
    "Object": ("work-form",),
    "Event": ("contribution-role",),
    "Resource": ("media-format", "cataloguing-level"),
}
CONCEPT_PATTERN = re.compile(r"/vocab/[a-z][a-z0-9-]*(?:/[^/,\s]{1,150})?")


def selected_concepts(params):
    values = params.get("concepts", "").split(",") if params.get("concepts") else []
    if params.get("concept"):
        values.append(params["concept"])
    if len(set(values)) > 6 or any(not CONCEPT_PATTERN.fullmatch(value) for value in values):
        raise ValueError("Supply at most six controlled concept identifiers")
    return tuple(sorted(set(values)))


def structured_filters(params):
    if any(params.get(key) for key in STRUCTURED_KEYS):
        from structured_search import filters
        return filters(params)
    return {}


def search_filters(params):
    """Validate record filters and canonicalize equivalent selections."""
    raw = params.get("q", "")
    field = params.get("field", "")
    family = params.get("type", "")
    wording = params.get("wording", "")
    sampling = params.get("sampling", "")
    match = params.get("match", "")
    status = params.get("status", "")
    scheme = params.get("identifier_scheme", "")
    place = params.get("place", "")
    role = params.get("place_role", "")
    sort = params.get("sort", "")
    required = set(params.get("has", "").split(",")) if params.get("has") else set()
    options = {kind: params.get("has_" + kind, "") for kind in SECTIONS}
    required.update(kind for kind, value in options.items() if value == "1")
    if (any(value not in ("", "1") for value in options.values()) or len(raw) > 200 or family and family not in FAMILIES
            or field not in ("", "name", "concept", "historical", "identifier")
            or len(wording) > 200 or sampling not in ("", "1") or match not in ("", "all")
            or status not in ("", *STATUSES) or sort not in ("", *SORTS)
            or not required.issubset(SECTIONS)
            or len(scheme) > 160 or len(place) > 250
            or any(ord(char) < 32 or ord(char) == 127 for char in scheme + place)
            or role and (not place or not re.fullmatch(r"(?:[0-9]{1,3}\.){1,6}", role))):
        raise ValueError("Invalid search")
    keys = ("q", "field", "type", "wording", "sampling", "release", "supplement", *ADVANCED_KEYS)
    result = {key: params[key] for key in keys if params.get(key)}
    if required:
        result["has"] = ",".join(sorted(required))
    if sort and sort != "relevance":
        result["sort"] = sort
    result.update(structured_filters(params))
    if params.get("exact") == "1":
        result["exact"] = "1"
    concepts = selected_concepts(params)
    if concepts:
        result["concepts"] = ",".join(concepts)
        if match == "all" and len({identifier.split("/")[2] for identifier in concepts}) < len(concepts):
            result["match"] = match
    return result


def has_selection(params):
    return any(params.get(key) for key in ("concept", "concepts", "wording", "sampling",
                                                *ADVANCED_KEYS, *STRUCTURED_KEYS))


def decoded(blob):
    return json.loads(zlib.decompress(blob))


@lru_cache(maxsize=4)
def published_presence(directory, edition, catalogue, count):
    """Read flags keyed by the unchanged, ID-ordered discovery card ordinals."""
    path = directory / edition / PRESENCE_FILE
    if not path.is_file():
        return None
    d = json.loads(path.read_bytes())
    if (d["format"] != PRESENCE_FORMAT or d["edition"] != edition
            or d["catalogue"] != catalogue or d["records"] != count):
        raise ValueError("Presence data belongs to another data edition")
    flags = zlib.decompress(b64decode(d["flags"], validate=True))
    if len(flags) != count + 1 or sha256(flags).hexdigest() != d["sha256"]:
        raise ValueError("Invalid search presence flags")
    return flags


def folded(text):
    return "".join(
        c
        for c in unicodedata.normalize("NFKD", text.casefold())
        if not unicodedata.combining(c)
    )


def page_link(path, params, **changes):
    args = {**params, **changes}
    query = urlencode({k: v for k, v in args.items() if v is not None and v != ""})
    return path + ("?" + query if query else "")


def integer(params, name, default, low, high):
    text = str(params.get(name, default))
    if not re.fullmatch(r"[0-9]{1,9}", text) or not low <= int(text) <= high:
        raise ValueError("Invalid " + name)
    return int(text)


@contextmanager
def opened(path):
    db = sqlite3.connect(
        Path(path).resolve().as_uri() + "?mode=ro&immutable=1", uri=True, timeout=4
    )
    db.row_factory = sqlite3.Row
    db.execute("pragma query_only=ON")
    try:
        yield db
    finally:
        db.close()


def exact_place_name(value):
    return unicodedata.normalize("NFC", " ".join(value.split()).casefold())


def index_master_place_names(places):
    """Keep ambiguous normalized labels unresolved, even if they occur more than twice."""
    labels, names = {}, {}
    for identifier, label in places:
        labels[identifier] = label
        if name := exact_place_name(label):
            names[name] = identifier if name not in names else None
    return labels, names


@lru_cache(maxsize=4)
def place_name_index(path):
    with opened(path) as db:
        return index_master_place_names(db.execute(
            "select id,label from entities where type='Place' and status='master'"
        ))


class Catalogue:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.db = self.root / "catalogue.sqlite"
        self.index = self.root / "discovery.sqlite"
        with opened(self.db) as db:
            self.meta = dict(db.execute("select key,value from meta"))
        with opened(self.index) as db:
            self.counts = dict(
                db.execute("select type,count(*) from cards group by type")
            )
            self.statuses = dict(
                db.execute("select status,count(*) from cards group by status")
            )
            self.release = db.execute(
                "select value from version where key='release'"
            ).fetchone()[0]
            if self.release != self.meta["release"]:
                raise RuntimeError(
                    "Search data and catalogue belong to different releases"
                )

    @property
    @lru_cache(maxsize=4)
    def evidence_categories(self):
        with opened(self.db) as db:
            return dict(db.execute("select token,category from evidence_catalogue"))

    @property
    @lru_cache(maxsize=2)
    def concordance(self):
        path = self.root / "downloads" / "external-concordance.json"
        if not path.is_file():
            return {"version": None, "sources": {}, "records": {}}
        return json.loads(path.read_text(encoding="utf-8"))

    @property
    @lru_cache(maxsize=2)
    def concordance_search(self):
        results = {}
        for ident, records in self.concordance["records"].items():
            for item in records:
                for val in (item.get("value"), item.get("uri")):
                    if val:
                        results.setdefault(folded(val), set()).add(ident)
        return results

    def entity(self, identifier):
        with opened(self.db) as db:
            row = db.execute(
                "select profile,status from entities where id=?", (identifier,)
            ).fetchone()
        if row is None:
            raise KeyError(identifier)
        doc = decoded(row["profile"])
        return self.profile(doc, row["status"])

    def profile(self, doc, status):
        base = "/api/v1/entities/" + part(doc["id"])
        doc["record_status"] = status
        doc["dataset_version"] = self.release
        doc["url"] = public_id(doc["id"])
        doc["links"] = {
            **{k: base + "/" + k for k in SECTIONS},
            "self": base,
            "html": doc["url"],
            "release": "/api/v1/release",
        }
        if doc["id"] in SCANS_WITHOUT_FILES or doc["type"] == "Sound":
            doc["media_availability"] = {"catalogued": True, "file_in_release": False}
        references = self.concordance["records"].get(doc["id"])
        if references:
            doc["external_concordance"] = {
                "version": self.concordance["version"],
                "items": references,
            }
            doc["links"]["concordance"] = "/api/v1/concordance"
        return doc

    def items(self, identifier, kind, cursor, limit):
        if kind not in SECTIONS:
            raise KeyError(kind)
        with opened(self.db) as db:
            row = db.execute(
                "select 1 from entities where id=?", (identifier,)
            ).fetchone()
            if row is None:
                raise KeyError(identifier)
            rows = list(
                db.execute(
                    "select body from items where entity_id=? and kind=? and seq>=? order by seq limit ?",
                    (identifier, kind, cursor, limit + 1),
                )
            )
        return [decoded(r[0]) for r in rows[:limit]], len(rows) > limit

    def evidence(self, key):
        if re.fullmatch(r"editorial-[0-9a-f]{24}", key) and "editorial" in self.meta:
            with opened(self.db) as db:
                r = db.execute(
                    "select citation,parent_release,proposal from editorial_evidence where id=?",
                    (key,),
                ).fetchone()
            if not r:
                raise KeyError(key)
            return {
                "id": key,
                "collection": "Editorial contribution",
                "citation": r[0],
                "parent_release": r[1],
                "proposal": r[2],
                "dataset_version": self.release,
            }
        m = re.fullmatch(r"([a-f0-9]+)-([0-9]{1,9})", key)
        if m is None:
            raise KeyError(key)
        with opened(self.db) as db:
            row = db.execute(
                "select category,source_sha256,row_count from evidence_catalogue where token=?",
                (m[1],),
            ).fetchone()
            pos = db.execute(
                "select row_sha256 from evidence_records where id=?", (key,)
            ).fetchone()
            if row is None or int(m[2]) >= row[2] or not pos:
                raise KeyError(key)
        return {
            "id": key,
            "collection": row[0],
            "source_sha256": row[1],
            "source_row": int(m[2]),
            "source_row_sha256": pos[0],
            "row_numbering": "zero_based",
            "dataset_version": self.release,
        }

    @property
    @lru_cache(maxsize=4)
    def identifier_schemes(self):
        with opened(self.db) as db:
            return tuple(row[0] for row in db.execute(
                "select distinct scheme from authority where scheme is not null and scheme<>'' "
                "order by scheme collate nocase,scheme"
            ))

    def _search_presence(self):
        from editions import current
        edition = current()
        directory = Path(os.environ.get("OPENMXP_VISUALIZATION_DATA",
                                       Path(__file__).with_name("web") / "visualization-data"))
        return published_presence(directory, edition.id, self.release, sum(self.counts.values())) if edition else None

    @contextmanager
    def _search_connection(self, params):
        with opened(self.index) as db:
            flags = self._search_presence() if params.get("has") else None
            if params.get("identifier_scheme") or params.get("has") and flags is None:
                db.execute("attach database ? as public_catalogue",
                           (self.db.as_uri() + "?mode=ro&immutable=1",))
            if flags:
                db.create_function("mxp_has", 2, lambda n, mask: (flags[n] & mask) == mask, deterministic=True)
            if structured_filters(params):
                from editions import current
                import structured_search
                edition = current()
                index = structured_search.installed(edition.id, self.release) if edition else None
                if not index:
                    raise ValueError("Structured filters are unavailable for this data edition")
                structured_search.attach(db, index)
            yield db

    def _search_selection(self, params, *, authority_ids=(), sampling_ids=(), place_ids=(), record_ids=None, suggestions=False,
                          omit_scheme=None, ignore_type=False, ignore_wording=False):
        raw_term = params.get("q", "")
        term = raw_term.strip()
        field = params.get("field", "")
        words = re.findall(r"[^\W_]+", folded(term), re.U)[:12]
        phrase = " AND ".join('"' + word + '"*' for word in words)
        clauses, candidates, args, outer_args = [], [], [], []
        combined = {}
        for concept in selected_concepts(params):
            scheme = concept.split("/")[2]
            if params.get("match") == "all":
                combined[concept] = [concept]
            elif scheme != omit_scheme:
                combined.setdefault(scheme, []).append(concept)
        for concepts in combined.values():
            placeholders = ",".join("?" for _ in concepts)
            candidates.append(f"select n from membership where concept in ({placeholders})")
            args.extend(concepts)
        if params.get("wording") and not ignore_wording:
            candidates.append("select n from historical where literal=?")
            args.append(params["wording"])
        if term:
            matches = []
            if field == "historical" and params.get("exact") == "1":
                matches.append("select n from historical where literal=?")
                args.append(term)
            elif field != "identifier" and phrase:
                column = {"name": "names", "concept": "terms", "historical": "history"}.get(field)
                if not field and suggestions:
                    column = "names"
                expr = (column + " : (" + phrase + ")") if column else phrase
                matches.append("select rowid as n from ft where ft match ?")
                args.append(expr)
            if field in ("", "identifier"):
                matches.append("select n from exact where key in (?,?)")
                args.extend((folded(term), folded(raw_term)))
                mapped = set(self.concordance_search.get(folded(term), ())).union(authority_ids)
                if mapped:
                    marks = ",".join("?" for _ in mapped)
                    matches.append(f"select n from cards where id in ({marks})")
                    args.extend(sorted(mapped))
            # Keep text alternatives together before intersection with other filters.
            if len(matches) > 1:
                candidates.append("select n from (" + " union ".join(matches) + ")")
            elif matches:
                candidates.append(matches[0])
            else:
                clauses.append("0")

        # Use one materialized membership list. Multiple IN subqueries over
        # cards_type can make SQLite repeatedly scan the same concept postings.
        if candidates:
            clauses.insert(0, "c.n in (" + " intersect ".join(candidates) + ")")
        if params.get("sampling") == "1":
            if sampling_ids:
                marks = ",".join("?" for _ in sampling_ids)
                clauses.append(f"c.id in ({marks})")
                outer_args.extend(sampling_ids)
            else:
                clauses.append("0")
        if params.get("type") and not ignore_type:
            clauses.append("c.type=?")
            outer_args.append(params["type"])
        if params.get("status"):
            clauses.append("c.status=?")
            outer_args.append(params["status"])
        if params.get("identifier_scheme"):
            clauses.append("c.id in (select entity_id from public_catalogue.authority where scheme=?)")
            outer_args.append(params["identifier_scheme"])
        if params.get("has"):
            required = params["has"].split(",")
            if self._search_presence():
                clauses.append("mxp_has(c.n,?)")
                outer_args.append(sum(PRESENCE_BITS[kind] for kind in required))
            else:
                for kind in required:
                    clauses.append("exists(select 1 from public_catalogue.items i where i.entity_id=c.id and i.kind=?)")
                    outer_args.append(kind)
        if params.get("place"):
            clauses.append("c.id in (select value from json_each(?))")
            outer_args.append(json.dumps(place_ids, ensure_ascii=False))
        if record_ids is not None:
            clauses.append("c.id in (select value from json_each(?))")
            outer_args.append(json.dumps(sorted(record_ids), ensure_ascii=False))
        if structured_filters(params):
            from structured_search import conditions
            attached_clauses, attached_args = conditions(params, alias="c")
            clauses.extend(attached_clauses)
            outer_args.extend(attached_args)
        args.extend(outer_args)
        return (" where " + " and ".join(clauses) if clauses else ""), args

    def search(self, params, cursor, limit, *, additional=(), authority_ids=(), sampling_ids=(), place_ids=(), record_ids=None,
               suggestions=False, grouped=False):
        """Search both components and keep exact original IDs addressable."""
        params = search_filters(params)
        raw_term = params.get("q", "")
        term = raw_term.strip()
        scope, args = self._search_selection(params, authority_ids=authority_ids, sampling_ids=sampling_ids,
                                             place_ids=place_ids, record_ids=record_ids, suggestions=suggestions)
        sql = "select c.n,c.id,c.type,c.label,c.status from cards c" + scope
        if additional:
            sql += """
                union all
                select null, json_extract(value,'$.id'),json_extract(value,'$.type'),
                       json_extract(value,'$.label'),json_extract(value,'$.record_status')
                from json_each(?)"""
            args.append(json.dumps(additional, ensure_ascii=False))
            sql = "select * from (" + sql + ") c"
        sort = params.get("sort")
        if term or has_selection(params) or sort or grouped:
            order = [FAMILY_ORDER_SQL] if not params.get("type") else []
            if sort == "name":
                order.append("c.label collate nocase")
            elif not sort:
                if term:
                    rank = """case when c.id=? then -1 when c.label=? collate nocase then 0
                                   when instr(' '||lower(c.label)||' ',' '||lower(?)||' ') then 1
                                   when instr(' '||lower(c.label),' '||lower(?)) then 2"""
                    args.extend((raw_term, term, term, term))
                    if not suggestions and not params.get("field"):
                        words = re.findall(r"[^\W_]+", folded(term), re.U)[:12]
                        if words:
                            rank += " when c.n is null or c.n in (select rowid from ft where ft match ?) then 3"
                            args.append("names : (" + " AND ".join('"' + word + '"*' for word in words) + ")")
                    order.append(rank + " else 4 end")
                order.append(STATUS_ORDER_SQL)
            order.append("c.id collate binary")
        else:
            # Preserve the original unqualified API enumeration.
            order = ["c.n"]
        sql += " order by " + ",".join(order) + " limit ? offset ?"
        args.extend((limit + 1, cursor))
        with self._search_connection(params) as db:
            rows = list(db.execute(sql, args))
        return [
            {"id": row["id"], "type": row["type"], "label": row["label"],
             "record_status": row["status"], "url": public_id(row["id"])}
            for row in rows[:limit]
        ], len(rows) > limit

    def search_metrics(self, params, *, additional=(), authority_ids=(), sampling_ids=(), place_ids=()):
        """Counts use the same selection as the page and omit each facet's own filter."""
        params = search_filters(params)
        family = params.get("type", "")
        query = {"authority_ids": authority_ids, "sampling_ids": sampling_ids, "place_ids": place_ids}
        scope, args = self._search_selection(params, ignore_type=True, **query)
        concepts = selected_concepts(params)
        schemes = FACET_SCHEMES.get(family, ())
        if concepts:
            selected_schemes = tuple(concept.split("/")[2] for concept in concepts)
            schemes = tuple(dict.fromkeys((*schemes, *selected_schemes)))[:6]
        facets = {}
        wording = []
        sampling_count = None
        with self._search_connection(params) as db:
            counts = dict(db.execute("select c.type,count(*) from cards c" + scope + " group by c.type", args)) \
                if scope else dict(self.counts)
            for scheme in schemes:
                scope, args = self._search_selection(params, omit_scheme=scheme, **query)
                rows = db.execute(
                    "select concept,count(*) as quantity from membership where concept glob ? "
                    "and n in (select c.n from cards c" + scope + ") "
                    "group by concept order by quantity desc,concept limit 8",
                    ("/vocab/" + scheme + "/*", *args),
                )
                options = [{"id": identifier, "count": count} for identifier, count in rows]
                if options:
                    facets[scheme] = options
            if family == "Person" or "music-occupation" in schemes or params.get("wording"):
                scope, args = self._search_selection(params, ignore_wording=True, **query)
                wording = [
                    {"literal": literal, "count": count}
                    for literal, count in db.execute(
                        "select literal,count(*) as quantity from historical "
                        "where n in (select c.n from cards c" + scope + ") "
                        "group by literal order by quantity desc,literal limit 8", args,
                    )
                ]
            if family in ("", "Object") and sampling_ids:
                scope, args = self._search_selection({**params, "sampling": "1"}, **query)
                sampling_count = db.execute("select count(*) from cards c" + scope, args).fetchone()[0]
        for row in additional:
            counts[row["type"]] = counts.get(row["type"], 0) + 1
        counts = {candidate: counts.get(candidate, 0) for candidate in FAMILIES}
        return {
            "total": counts.get(family, 0) if family else sum(counts.values()),
            "types": counts,
            "concepts": facets,
            "wording": wording,
            "sampling": sampling_count,
        }

    @lru_cache(maxsize=1)
    def manifest(self):
        path = self.root / "downloads" / "manifest.json"
        return (
            json.loads(path.read_text())
            if path.is_file()
            else {"release": self.release, "files": []}
        )
