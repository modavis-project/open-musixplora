"""Find person records with an inspectable match on a published assertion."""

from collections import defaultdict
from functools import lru_cache
import re
import unicodedata

from catalogue import decoded, integer, opened, page_link
from editions import edition_path, pin_json
from public_identifiers import part
from scholarship import assertion_basis

PATH = "/api/v1/person-matches"
FORMAT = "openMusiXplora-person-matches/1"
NAME_MODES = ("catalogue_label", "recorded_name")
DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def normalized_name(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


@lru_cache(maxsize=2)
def _names(path):
    """Reuse the published name index, including spellings beyond the profile preview."""
    index = defaultdict(set)
    with opened(path) as db:
        for identifier, name in db.execute(
            """
            select id,label from entities where type='Person' and id<>label
            union all
            select e.id,n.name from entities e join entity_names n on n.entity_id=e.id
            where e.type='Person' and n.name<>e.id collate binary
            """
        ):
            if name and (key := normalized_name(name)):
                index[key].add(identifier)
    return index


def _authority_matches(db, scheme, value):
    # The first value predicate can use the existing NOCASE index. The binary
    # predicates protect significant case, punctuation and leading zeroes.
    return db.execute(
        """
        select a.entity_id from authority a join entities e on e.id=a.entity_id
        where a.value=? collate nocase and a.value=? collate binary
              and a.scheme=? collate binary and e.type='Person'
        """,
        (value, value, scheme),
    )


def _record(db, identifier):
    record = db.execute(
        "select id,label,status from entities where id=? and type='Person'", (identifier,)
    ).fetchone()
    if record is None:
        raise KeyError(identifier)
    document = {"id": record["id"], "label": record["label"], "record_status": record["status"]}
    names, dates, assertions = [], [], defaultdict(list)
    for kind, blob in db.execute(
        "select kind,body from items where entity_id=? and kind in ('identifiers','statements') order by kind,seq",
        (identifier,),
    ):
        row = decoded(blob)
        if kind == "identifiers":
            if row.get("scheme") and row.get("value"):
                assertions[row["scheme"], row["value"]].append({**row, "basis": assertion_basis(row)})
        elif row.get("category") == "name" and isinstance(row.get("value"), str):
            names.append({**row, "basis": assertion_basis(row)})
        elif row.get("category") == "date" and row.get("type") in ("birth", "death"):
            dates.append({**row, "basis": assertion_basis(row)})
    return document, names, dates, assertions


def _label_support(label, names, key):
    direct = [row for row in names if normalized_name(row["value"]) == key]
    if direct:
        return direct
    # A displayed label may combine given and family components. Only attach
    # components which can reproduce the label as a whole, keeping their wording.
    for given in (row for row in names if row.get("component") == "given_name"):
        for family in (row for row in names if row.get("component") == "family_name"):
            if normalized_name(given["value"] + " " + family["value"]) == normalized_name(label):
                return [given, family]
    return []


def _name_reason(document, names, key):
    if document["label"] != document["id"] and normalized_name(document["label"]) == key:
        return {"kind": "catalogue_label", "value": document["label"],
                "assertions": _label_support(document["label"], names, key)}
    matches = [row for row in names if normalized_name(row["value"]) == key]
    if matches:
        return {"kind": "recorded_name", "value": matches[0]["value"], "assertions": matches}


def _conflicts(anchor_dates, dates):
    """Report only disjoint recorded closed date ranges. Missing bounds stay unknown."""
    conflicts = []
    for kind in ("birth", "death"):
        left, right = ([row for row in rows if row["type"] == kind] for rows in (anchor_dates, dates))
        if not left or not right:
            continue
        if any(not all(isinstance(row.get(field), str) and DAY.fullmatch(row[field])
                       for field in ("earliest", "latest")) or row["earliest"] > row["latest"]
               for row in left + right):
            continue
        if all(first["latest"] < second["earliest"] or second["latest"] < first["earliest"]
               for first in left for second in right):
            conflicts.append(kind)
    return conflicts


def _criteria(params):
    criteria = {key: params[key] for key in ("id", "name", "scheme", "value") if params.get(key)}
    limits = {"id": 250, "name": 200, "scheme": 160, "value": 300}
    if (criteria.keys() not in ({"id"}, {"name"}, {"scheme", "value"})
            or any(len(value) > limits[key] or not value.strip()
                   or any(ord(c) < 32 or ord(c) == 127 for c in value)
                   for key, value in criteria.items())):
        raise ValueError("Supply a name, an exact scheme and value, or an original person identifier")
    return criteria


def lookup(catalogue, edition, params):
    criteria = _criteria(params)
    cursor = integer(params, "cursor", 0, 0, 10_000_000)
    limit = integer(params, "limit", 10, 1, 100)
    if (edition.base != catalogue.release
            or params.get("release", catalogue.release) not in (catalogue.release, edition.id, edition.selector)):
        raise KeyError("Catalogue component")
    anchor_id, name = criteria.get("id"), criteria.get("name")
    origin = None
    scope = edition.selector
    path = edition_path(scope, PATH)
    with opened(catalogue.db) as db:
        pairs = ()
        if anchor_id:
            origin = _record(db, anchor_id)
            document, _names_used, _dates, assertions = origin
            name = document["label"] if document["label"] != anchor_id else None
            pairs = assertions.keys()
        elif "scheme" in criteria:
            pairs = ((criteria["scheme"], criteria["value"]),)
        key = normalized_name(name) if name else ""
        by_name = _names(catalogue.db).get(key, ()) if key else ()
        by_authority = defaultdict(list)
        for scheme, value in pairs:
            for (identifier,) in _authority_matches(db, scheme, value):
                by_authority[identifier].append((scheme, value))
        candidates = set(by_name).union(by_authority)
        candidates.discard(anchor_id)
        ranked = sorted(candidates, key=lambda id_: (-len(by_authority.get(id_, ())), id_))
        results = []
        for identifier in ranked[cursor:cursor + limit]:
            document, names, dates, assertions = _record(db, identifier)
            reasons = []
            for scheme, value in sorted(by_authority.get(identifier, ())):
                rows = assertions.get((scheme, value))
                if rows:
                    reason = {"kind": "authority", "scheme": scheme, "value": value, "assertions": rows}
                    if origin:
                        reason["anchor_assertions"] = origin[3][scheme, value]
                    reasons.append(reason)
            if key and (reason := _name_reason(document, names, key)):
                if origin and (original_name := _name_reason(origin[0], origin[1], key)):
                    reason["anchor_assertions"] = original_name["assertions"]
                reasons.append(reason)
            compare = edition_path(scope, "/en/person-evidence")
            results.append({
                **document, "type": "Person", "matches": reasons, "dates": dates,
                "date_conflicts": _conflicts(origin[2], dates) if origin else [],
                "links": {
                    "record": edition_path(scope, "/id/" + part(identifier)),
                    "api": edition_path(scope, "/api/v1/entities/" + part(identifier)),
                    "compare": page_link(compare, {"a": anchor_id or identifier, "b": identifier if origin else None}),
                },
            })
    response = {
        "format": FORMAT, "edition": edition.id, "edition_number": edition.number,
        "dataset_version": catalogue.release, "criteria": criteria,
        "scope": "catalogue_export", "total": len(ranked), "items": results,
        "next": page_link(path, criteria, cursor=cursor + limit, limit=limit)
        if cursor + limit < len(ranked) else None,
    }
    return pin_json(response, scope)
