"""Small edition-bound index of published date and technical statements."""

import argparse
from datetime import date
from functools import lru_cache
from hashlib import file_digest
import json
import os
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory

from catalogue import decoded, opened

FORMAT = "openMusiXplora-structured-search/1"
FILE = "structured-search.sqlite"
RECEIPT = "structured-search.json"
DEFAULT = Path(__file__).with_name("web") / "visualization-data"
BASES = {
    "birth": ("Person", 1),
    "death": ("Person", 2),
    "first_mention": ("Person", 3),
    "event_start": ("Event", 4),
    "manufacture": ("Object", 5),
}
PROPERTIES = {"keys": "TAS", "manuals": "MAN", "registers": "REG"}
PROPERTY_SCHEME = "musixplora:object-property"
EVENT_SCHEME = "musixplora:contribution-role"
EVENT_LINKS = frozenset(("catalogue_link", "contribution", "property_event_context"))
FILTER_KEYS = ("date_basis", "year_from", "year_to", "date_match",
               *(key + suffix for key in PROPERTIES for suffix in ("_min", "_max")))
SCHEMA = """
CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE bounds(
   basis INTEGER NOT NULL, record TEXT NOT NULL, low INTEGER NOT NULL, high INTEGER NOT NULL,
   PRIMARY KEY(basis, low, high, record)
) WITHOUT ROWID;
CREATE TABLE numbers(
   property TEXT NOT NULL, value INTEGER NOT NULL, record TEXT NOT NULL,
   PRIMARY KEY(property, value, record)
) WITHOUT ROWID;
"""


def _number(query, name, minimum, maximum):
    raw = query.get(name)
    if raw is None or raw == "":
        return None
    text = str(raw)
    if not re.fullmatch("[0-9]{1,4}", text) or not minimum <= int(text) <= maximum:
        raise ValueError(f"{name} must be an integer from {minimum} to {maximum}")
    return int(text)


def filters(params):
    """Validate and canonicalize just the structured part of a search query."""
    out = {}
    basis = params.get("date_basis", "")
    first = _number(params, "year_from", 1, 9999)
    last = _number(params, "year_to", 1, 9999)
    mode = params.get("date_match") or ("within" if first is not None or last is not None else "bounded")
    if mode not in ("within", "overlap", "bounded", "unbounded"):
        raise ValueError("Unknown date matching rule")
    dated_range = first is not None or last is not None
    if not basis and (dated_range or mode == "unbounded"):
        raise ValueError("Choose which recorded date to search")
    if basis:
        if basis not in BASES:
            raise ValueError("Unknown date basis")
        if dated_range and mode in ("bounded", "unbounded"):
            raise ValueError("Choose within or overlap for a year range")
        if first is not None and last is not None and first > last:
            raise ValueError("The first year must be no later than the last year")
        out["date_basis"] = basis
        out["date_match"] = mode if dated_range or mode == "unbounded" else "bounded"
        for key, number in (("year_from", first), ("year_to", last)):
            if number is not None:
                out[key] = str(number)

    for key in PROPERTIES:
        low = _number(params, key + "_min", 0, 9999)
        high = _number(params, key + "_max", 0, 9999)
        if low is not None and high is not None and low > high:
            raise ValueError(f"The minimum {key} must not exceed the maximum")
        for suffix, number in (("_min", low), ("_max", high)):
            if number is not None:
                out[key + suffix] = str(number)
    return out


def conditions(params, alias="c"):
    """Return trusted SQL predicates for a discovery cards row and bound arguments."""
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", alias):
        raise ValueError("Invalid discovery table alias")
    params = filters(params)
    predicates, args = [], []
    if "date_basis" in params:
        family, basis = BASES[params["date_basis"]]
        mode = params["date_match"]
        columns = ("low", "high") if mode == "within" else ("high", "low")
        predicates.append(f"{alias}.type=?")
        args.append(family)
        subquery = "select record from structured.bounds where basis=?"
        args.append(basis)
        if "year_from" in params:
            subquery += f" and {columns[0]}>=?"
            args.append(int(params["year_from"]))
        if "year_to" in params:
            subquery += f" and {columns[1]}<=?"
            args.append(int(params["year_to"]))
        operation = "not in" if mode == "unbounded" else "in"
        predicates.append(f"{alias}.id {operation} ({subquery})")

    for name, property_code in PROPERTIES.items():
        low, high = params.get(name + "_min"), params.get(name + "_max")
        if low is None and high is None:
            continue
        subquery = "select record from structured.numbers where property=?"
        args.append(property_code)
        if low is not None:
            subquery += " and value>=?"
            args.append(int(low))
        if high is not None:
            subquery += " and value<=?"
            args.append(int(high))
        predicates.append(f"{alias}.id in ({subquery})")
    return predicates, args


def _year(value):
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            return date.fromisoformat(value).year
        except ValueError:
            pass
    return None


def _bound(statement):
    low, high = _year(statement.get("earliest")), _year(statement.get("latest"))
    return (low, high) if low is not None and high is not None and low <= high else None


def _event_bounds(fact):
    return [bounds for statement in fact.get("dates", ())
            if statement.get("type") == "start_in_source" and (bounds := _bound(statement))]


def _is_manufacture(fact):
    term = fact.get("controlled_term") or {}
    return (term.get("scheme") == EVENT_SCHEME and term.get("code") == "04."
            and "action" in term.get("matched_as", ()))


def _linked_objects(source, event):
    rows = source.execute("SELECT body FROM items WHERE entity_id=? AND kind='relationships'", (event,))
    for (blob,) in rows:
        row = decoded(blob)
        if row.get("type") not in EVENT_LINKS:
            continue
        first, second = row.get("subject", {}), row.get("object", {})
        if first.get("id") == event and second.get("type") == "Object" and second.get("id"):
            yield second["id"]
        elif second.get("id") == event and first.get("type") == "Object" and first.get("id"):
            yield first["id"]


def _date_rows(source, record, family, profile):
    if family == "Person":
        for statement in profile.get("dates", ()):
            kind = statement.get("type")
            if kind in ("birth", "death", "first_mention") and (bounds := _bound(statement)):
                yield BASES[kind][1], record, *bounds
    elif family == "Event":
        manufacture = set()
        for fact in profile.get("facts", ()):
            if fact.get("type") != "event_statement":
                continue
            for low, high in _event_bounds(fact):
                yield BASES["event_start"][1], record, low, high
                if _is_manufacture(fact):
                    manufacture.add((low, high))
        if manufacture:
            for identifier in _linked_objects(source, record):
                for low, high in manufacture:
                    yield BASES["manufacture"][1], identifier, low, high


def _technical_rows(record, profile):
    for fact in profile.get("facts", ()):
        term = fact.get("controlled_term") or {}
        code, value = term.get("code"), fact.get("value")
        if (fact.get("type") == "property" and term.get("scheme") == PROPERTY_SCHEME
                and code in PROPERTIES.values()
                and re.fullmatch("[0-9]{1,4}", str(value).strip())):
            yield code, int(value), record


def _validate_edition(edition):
    if not re.fullmatch(r"ed-[a-f0-9]{20}", edition):
        raise ValueError("An immutable edition fingerprint is required")


def _populate(source, destination, edition):
    with opened(source) as db:
        version_row = db.execute("SELECT value FROM meta WHERE key='release'").fetchone()
        if version_row is None:
            raise ValueError("The source must be a public catalogue projection")
        catalogue = version_row[0]
        out = sqlite3.connect(destination)
        try:
            out.executescript(SCHEMA)
            out.executemany("INSERT INTO metadata VALUES (?,?)", (
                ("format", FORMAT), ("edition", edition), ("catalogue", catalogue)
            ))
            for record, family, blob in db.execute(
                "SELECT id,type,profile FROM entities WHERE status='master' "
                "AND type IN ('Person','Object','Event') ORDER BY id"
            ):
                profile = decoded(blob)
                if family == "Object":
                    out.executemany("INSERT OR IGNORE INTO numbers VALUES (?,?,?)",
                                    _technical_rows(record, profile))
                else:
                    out.executemany("INSERT OR IGNORE INTO bounds VALUES (?,?,?,?)",
                                    _date_rows(db, record, family, profile))
            out.commit()
            out.execute("VACUUM")
            return {"catalogue": catalogue,
                    "dated_records": dict(out.execute("SELECT basis,count(DISTINCT record) FROM bounds GROUP BY basis")),
                    "technical_records": dict(out.execute("SELECT property,count(DISTINCT record) FROM numbers GROUP BY property"))}
        finally:
            out.close()


def build(source, destination, edition):
    """Build index and receipt from the reviewed public catalogue SQLite database."""
    _validate_edition(edition)
    binding = Path(source).with_name("edition.json")
    if binding.is_file() and json.loads(binding.read_text(encoding="utf-8"))["id"] != edition:
        raise ValueError("The supplied catalogue belongs to another edition")
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    if (destination / FILE).exists() or (destination / RECEIPT).exists():
        raise ValueError("Use a directory without an existing structured search index")
    with TemporaryDirectory(dir=destination) as temp:
        root = Path(temp)
        info = _populate(source, root / FILE, edition)
        with (root / FILE).open("rb") as stream:
            sha = file_digest(stream, "sha256").hexdigest()
        # Convert table codes before serialization so receipt inspection gives stable labels.
        raw_counts = info.pop("dated_records")
        descriptor = {"format": FORMAT, "edition": edition, "file": FILE,
                      "bytes": (root / FILE).stat().st_size, "sha256": sha,
                      **info, "dated_records": {name: raw_counts.get(code, 0)
                                               for name, (_, code) in BASES.items()}}
        (root / RECEIPT).write_text(json.dumps(descriptor, indent=2) + "\n", encoding="utf-8")
        from derived_index_files import install_pair
        install_pair(root, destination, FILE, RECEIPT)
    return descriptor


@lru_cache(maxsize=8)
def _verified(directory, edition, catalogue):
    _validate_edition(edition)
    receipt = directory / edition / RECEIPT
    if not receipt.is_file():
        return None
    data = json.loads(receipt.read_text(encoding="utf-8"))
    index = receipt.with_name(FILE)
    if (data.get("format") != FORMAT or data.get("edition") != edition
            or data.get("catalogue") != catalogue or data.get("file") != FILE
            or not index.is_file() or index.stat().st_size != data.get("bytes")):
        raise ValueError("The structured search index differs from its edition descriptor")
    with index.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != data.get("sha256"):
            raise ValueError("The structured search index differs from its recorded checksum")
    with opened(index) as db:
        meta = dict(db.execute("SELECT key,value FROM metadata"))
        if meta != {"format": FORMAT, "edition": edition, "catalogue": catalogue}:
            raise ValueError("The structured search index has an inconsistent edition binding")
    return index


def installed(edition, catalogue):
    return _verified(Path(os.environ.get("OPENMXP_VISUALIZATION_DATA", DEFAULT)), edition, catalogue)


def attach(db, index):
    db.execute("ATTACH DATABASE ? AS structured", (Path(index).resolve().as_uri() + "?mode=ro&immutable=1",))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--edition", required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.database, args.output, args.edition), indent=2))


if __name__ == "__main__":
    main()
