"""Edition-pinned selection and analysis of public event statements."""

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
from functools import lru_cache
from hashlib import file_digest
from html import escape
import json
import os
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from catalogue import decoded, integer, opened, page_link, part
from editions import edition_path, vocabulary_module

FORMAT = "openMusiXplora-event-cohorts/1"
FILE = "event-cohorts.sqlite"
RECEIPT = "event-cohorts.json"
DEFAULT = Path(__file__).with_name("web") / "visualization-data"
EXPORT_LIMIT = 5000
MAP_LIMIT = 250
ACTORS = frozenset(("Person", "Organization"))
OBJECT_LINKS = frozenset(("catalogue_link", "contribution", "property_event_context"))
SCHEME = "musixplora:contribution-role"
SQL = """
CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE claims(
    event TEXT NOT NULL, position INTEGER NOT NULL, action TEXT NOT NULL,
    start_low INTEGER, start_high INTEGER,
    PRIMARY KEY(event, position)
) WITHOUT ROWID;
CREATE INDEX claims_by_action ON claims(action, event);
CREATE TABLE participants(
    event TEXT NOT NULL, position INTEGER NOT NULL, actor TEXT NOT NULL, role TEXT NOT NULL,
    PRIMARY KEY(event, position)
) WITHOUT ROWID;
CREATE INDEX participants_by_actor ON participants(actor, role, event);
CREATE INDEX participants_by_role ON participants(role, event);
"""


def _original_year(value):
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return int(value[:4]) or None
    return None


def _start_bounds(claim):
    date = next((d for d in claim.get("dates", ()) if d.get("type") == "start_in_source"), {})
    lower = _original_year(date.get("earliest"))
    upper = _original_year(date.get("latest"))
    if lower is None or upper is None or lower > upper:
        return None, None
    return lower, upper


def _role(row, forms):
    term = row.get("controlled_term") or {}
    return (str(term["code"]) if term.get("scheme") == SCHEME and term.get("code")
            and forms.intersection(term.get("matched_as", ())) else "")


def _target(row, event):
    source, target = row["subject"], row["object"]
    if source.get("id") == event:
        return target
    if target.get("id") == event:
        return source
    return {}


def _assertions(db, identifier):
    return ((pos, decoded(blob)) for pos, blob in db.execute(
        "SELECT seq,body FROM items WHERE entity_id=? AND kind='relationships' ORDER BY seq", (identifier,)
    ))


def _populate(source, destination, edition):
    with opened(source) as catalog:
        version_row = catalog.execute("SELECT value FROM meta WHERE key='release'").fetchone()
        if version_row is None:
            raise ValueError("The source must be a published catalogue projection")
        version = version_row[0]
        con = sqlite3.connect(destination)
        try:
            con.executescript(SQL)
            con.executemany("INSERT INTO metadata VALUES (?,?)", (
                ("format", FORMAT), ("edition", edition), ("catalogue", version)
            ))
            count = 0
            for event, blob in catalog.execute(
                "SELECT id, profile FROM entities WHERE type='Event' AND status='master' ORDER BY id"
            ):
                facts = [
                    (event, ordinal, _role(fact, {"action"}), *_start_bounds(fact))
                    for ordinal, fact in enumerate(decoded(blob).get("facts", ()))
                    if fact.get("type") == "event_statement"
                ]
                if not facts:
                    continue
                count += 1
                con.executemany("INSERT INTO claims VALUES (?,?,?,?,?)", facts)
                participants = []
                for pos, assertion in _assertions(catalog, event):
                    target = _target(assertion, event)
                    if assertion.get("type") != "contribution" or target.get("type") not in ACTORS:
                        continue
                    role = _role(assertion, {"actor", "actor_feminine"})
                    # The source contains a few actor links carrying an action-form label.
                    # The exact actor-filter contract uses documented actor-role forms.
                    if role:
                        participants.append((event, pos, target["id"], role))
                con.executemany("INSERT INTO participants VALUES (?,?,?,?)", participants)
            con.commit()
            con.execute("PRAGMA optimize")
            return {"catalogue": version, "events": count}
        finally:
            con.close()


def build(source, output, edition):
    if not re.fullmatch(r"ed-[a-f0-9]{20}", edition):
        raise ValueError("Expected an immutable data-edition identifier")
    binding = Path(source).with_name("edition.json")
    if binding.is_file() and json.loads(binding.read_text(encoding="utf-8"))["id"] != edition:
        raise ValueError("The supplied catalogue belongs to another edition")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    if (output / FILE).exists() or (output / RECEIPT).exists():
        raise ValueError("Use a directory without an existing event cohort index")
    with TemporaryDirectory(dir=output) as temp:
        staging = Path(temp)
        info = _populate(source, staging / FILE, edition)
        with (staging / FILE).open("rb") as stream:
            sha = file_digest(stream, "sha256").hexdigest()
        descriptor = {"format": FORMAT, "edition": edition, "file": FILE, "sha256": sha,
                      "bytes": (staging / FILE).stat().st_size, **info}
        (staging / RECEIPT).write_text(json.dumps(descriptor, indent=2) + "\n", encoding="utf-8")
        from derived_index_files import install_pair
        install_pair(staging, output, FILE, RECEIPT)
    return descriptor


@lru_cache(maxsize=8)
def _verified(directory, edition):
    if not re.fullmatch(r"ed-[a-f0-9]{20}", edition):
        raise ValueError("Unexpected data edition")
    receipt = directory / edition / RECEIPT
    if not receipt.is_file():
        return None
    info = json.loads(receipt.read_text(encoding="utf-8"))
    index = receipt.with_name(FILE)
    if (info.get("format") != FORMAT or info.get("edition") != edition or info.get("file") != FILE
            or not index.is_file() or index.stat().st_size != info.get("bytes")):
        raise ValueError("The event index differs from its edition descriptor")
    with index.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != info.get("sha256"):
            raise ValueError("The event index differs from its recorded checksum")
    with opened(index) as con:
        meta = dict(con.execute("SELECT key,value FROM metadata"))
        if meta != {"format": FORMAT, "edition": edition, "catalogue": info.get("catalogue")}:
            raise ValueError("The event index has an inconsistent edition binding")
    return index


def installed(edition):
    return _verified(Path(os.environ.get("OPENMXP_VISUALIZATION_DATA", DEFAULT)), edition)


def normalize(query):
    """Canonical filters, suitable for an edition-specific citation or export."""
    out = {}
    for field in ("action", "role"):
        value = query.get(field, "")
        if value:
            if not isinstance(value, str) or not re.fullmatch(r"(?:[0-9]{2}\.){1,5}", value):
                raise ValueError("Select a documented event or participant role code")
            out[field] = value
    actor = query.get("actor", "")
    if actor:
        if (not isinstance(actor, str) or not 1 <= len(actor) <= 250
                or any(ord(char) < 32 or ord(char) == 127 for char in actor)):
            raise ValueError("Choose an actor by original identifier")
        out["actor"] = actor
    if name := query.get("object_q", "").strip():
        if len(name) > 200 or not any(char.isalnum() for char in name) or any(ord(char) < 32 for char in name):
            raise ValueError("Enter one or more words from an object title")
        out["object_q"] = name
    start = query.get("year_from")
    end = query.get("year_to")
    for key, value in (("year_from", start), ("year_to", end)):
        if value is not None and value != "":
            if not re.fullmatch(r"[0-9]{1,4}", str(value)) or not 1 <= int(value) <= 9999:
                raise ValueError("Choose a year from 1 to 9999")
            out[key] = int(value)
    if out.get("year_from", 1) > out.get("year_to", 9999):
        raise ValueError("The first year must be no later than the last year")
    mode = query.get("date_match") or "within"
    if mode not in ("within", "overlap", "unbounded"):
        raise ValueError("Choose a supported date match")
    if mode == "unbounded":
        if "year_from" in out or "year_to" in out:
            raise ValueError("Omit the year range when selecting events without complete bounds")
        out["date_match"] = mode
    elif "year_from" in out or "year_to" in out:
        out["date_match"] = mode
    return out


@dataclass(frozen=True)
class Event:
    id: str
    positions: tuple
    bounds: tuple


def _linked_object_events(cat, name):
    from activity_selection import _relationships

    objects, more = cat.search({"q": name, "field": "name", "type": "Object"}, 0, 2000, grouped=True)
    if more:
        raise ExportLimit(2000)
    events = set()
    with opened(cat.db) as db:
        for identifier, _, row in _relationships(db, [item["id"] for item in objects]):
            if row.get("type") not in OBJECT_LINKS:
                continue
            target = _target(row, identifier)
            if target.get("type") == "Event" and target.get("url"):
                events.add(target["id"])
    return events


def _scope(index, edition, filters, cat=None):
    clauses, args = [], []
    if "action" in filters:
        clauses.append("c.action = ?")
        args.append(filters["action"])
    actor = filters.get("actor")
    role = filters.get("role")
    if actor or role:
        predicates = []
        if actor:
            predicates.append("p.actor = ?")
            args.append(actor)
        if role:
            predicates.append("p.role = ?")
            args.append(role)
        clauses.append("c.event IN (SELECT p.event FROM participants p WHERE "
                       + " AND ".join(predicates) + ")")
    if name := filters.get("object_q"):
        clauses.append("c.event IN (SELECT value FROM json_each(?))")
        args.append(json.dumps(sorted(_linked_object_events(cat, name))))
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    with opened(index) as con:
        binding = dict(con.execute("SELECT key,value FROM metadata"))
        if binding["edition"] != edition.id or binding["catalogue"] != edition.base:
            raise ValueError("The event index belongs to another catalogue edition")
        rows = con.execute("SELECT c.event,c.position,c.start_low,c.start_high FROM claims c"
                           + where + " ORDER BY c.event,c.position", args)
        events = {}
        for event, position, lower, upper in rows:
            facts, bounds = events.setdefault(event, ([], []))
            facts.append(position)
            if lower is not None and upper is not None:
                bounds.append((lower, upper))
    return [Event(event, tuple(positions), tuple(bounds)) for event, (positions, bounds) in events.items()]


def _match(bounds, first, last):
    if not bounds:
        return "unbounded"
    if first is None and last is None:
        return "bounded"
    first, last = first or 1, last or 9999
    if any(first <= lower <= upper <= last for lower, upper in bounds):
        return "within"
    if any(lower <= last and first <= upper for lower, upper in bounds):
        return "overlap_only"
    return "outside"


def _select(events, filters):
    start, end = filters.get("year_from"), filters.get("year_to")
    mode = filters.get("date_match")
    included = {
        "within": ("within",), "overlap": ("within", "overlap_only"),
        "unbounded": ("unbounded",), None: ("bounded", "unbounded"),
    }[mode]
    counts, selected = Counter(), []
    for event in events:
        state = _match(event.bounds, start, end)
        counts[state] += 1
        if state in included:
            selected.append((event, state))
    coverage = {"cohort": len(events), "bounded": len(events) - counts["unbounded"],
                "unbounded": counts["unbounded"]}
    if start is not None or end is not None:
        coverage.update({state: counts[state] for state in ("within", "overlap_only", "outside")})
    return coverage, selected


def _timeline(events):
    ranges = [bound for event in events for bound in event.bounds]
    if not ranges:
        return []
    first = min(lower for lower, _ in ranges)
    last = max(upper for _, upper in ranges)
    steps = (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000)
    width = next(step for step in steps if (last - first) / step <= 13)
    origin = first // width * width
    intervals = [{"year_from": max(1, year), "year_to": min(9999, year + width - 1),
                  "within": 0, "overlap_only": 0} for year in range(origin, last + 1, width)]
    for event in events:
        within, overlaps = set(), set()
        for earliest, latest in event.bounds:
            lo, hi = (earliest - origin) // width, (latest - origin) // width
            if lo == hi:
                within.add(lo)
            else:
                overlaps.update(range(lo, hi + 1))
        for index in within:
            intervals[index]["within"] += 1
        for index in overlaps - within:
            intervals[index]["overlap_only"] += 1
    return intervals


def _ref(edition, path):
    return edition_path(edition.selector, path)


def _evidence(edition, item):
    out = []
    for reference in item.get("evidence", ()):
        if re.fullmatch(r"/api/v1/evidence/[0-9a-z-]+", reference):
            out.append(_ref(edition, reference))
    return out


def _record(edition, item):
    identifier = item["id"]
    return {"id": identifier, "type": item["type"], "label": item["label"],
            "url": _ref(edition, "/id/" + part(identifier)) if item.get("url") else None}


def _rows(cat, edition, selection):
    items = []
    with opened(cat.db) as con:
        for event, state in selection:
            profile = con.execute("SELECT profile,label FROM entities WHERE id=?", (event.id,)).fetchone()
            if profile is None:
                raise ValueError("Selected event is absent from its edition")
            raw = decoded(profile["profile"])
            claims = []
            for position in event.positions:
                claim = raw["facts"][position]
                claims.append({
                    "action": claim.get("controlled_term"), "original_action": claim.get("source_role"),
                    "original_place": claim.get("place_label"),
                    "dates": [{key: date[key] for key in ("type", "precision", "source_value", "value", "earliest", "latest")
                               if key in date} for date in claim.get("dates", ())],
                    "evidence": _evidence(edition, claim),
                })
            actors, objects = [], []
            for _, relation in _assertions(con, event.id):
                target = _target(relation, event.id)
                if (target.get("type") in ACTORS and relation.get("type") == "contribution"
                        and _role(relation, {"actor", "actor_feminine"})):
                    actors.append({"record": _record(edition, target), "role": relation["controlled_term"],
                                   "evidence": _evidence(edition, relation)})
                elif target.get("type") == "Object" and relation.get("type") in OBJECT_LINKS:
                    objects.append({"record": _record(edition, target), "link_type": relation["type"],
                                    "evidence": _evidence(edition, relation)})
            items.append({"id": event.id, "label": profile["label"], "match": state,
                          "url": _ref(edition, "/id/" + part(event.id)),
                          "statements": claims, "participants": actors, "linked_objects": objects})
    return vocabulary_module().enrich(items)


def _metadata(edition):
    return {"id": edition.id, "number": edition.number, "catalogue": edition.base}


def _event_places(db, edition, event, filters, find_place):
    from geo_cohorts import _exact_name
    from object_history import _site

    profile = db.execute("SELECT profile,label FROM entities WHERE id=?", (event.id,)).fetchone()
    if profile is None:
        raise ValueError("Selected event is absent from its edition")
    facts = decoded(profile["profile"])["facts"]
    sole_statement = sum(fact.get("type") == "event_statement" for fact in facts) == 1
    sites = {}
    for _, assertion in _assertions(db, event.id):
        target = _target(assertion, event.id)
        if _site(target, assertion):
            site = sites.setdefault(target["id"], {"label": target["label"], "evidence": []})
            site["evidence"].extend(_evidence(edition, assertion))
    included = {"within": ("within",), "overlap": ("within", "overlap_only")}.get(filters.get("date_match"))
    for position in event.positions:
        claim = facts[position]
        low, high = _start_bounds(claim)
        bounds = ((low, high),) if low is not None else ()
        if included and _match(bounds, filters.get("year_from"), filters.get("year_to")) not in included:
            continue
        original = str(claim.get("place_label") or "")
        wording = _exact_name(original)
        linked = [key for key, site in sites.items() if wording and _exact_name(site["label"]) == wording]
        if not wording and sole_statement and len(sites) == 1:
            linked = list(sites)
        record = {"event": event.id, "event_label": profile["label"], "original_place": original,
                  "evidence": _evidence(edition, claim)}
        if len(linked) == 1:
            place = linked[0]
            yield {**record, "place": place, "place_label": sites[place]["label"], "binding": "linked",
                   "evidence": list(dict.fromkeys((*record["evidence"], *sites[place]["evidence"])))}
        elif not linked and wording and (place := find_place(wording)):
            yield {**record, "place": place, "binding": "derived"}
        else:
            yield {**record, "binding": "unresolved" if wording or sites else "unrecorded"}


def _geography(cat, edition, matches, filters):
    from geo_cohorts import _coordinate_index, _place_names

    if len(matches) > MAP_LIMIT:
        return {"limit": MAP_LIMIT}
    place_names = None

    def find_place(wording):
        nonlocal place_names
        if place_names is None:
            place_names = _place_names(cat.db)
        return place_names.get(wording)

    with opened(cat.db) as db:
        rows = [row for event, _ in matches for row in _event_places(db, edition, event, filters, find_place)]
        coordinates = _coordinate_index(db, {row["place"] for row in rows if "place" in row})
    mapped_events = set()
    for row in rows:
        if coordinate := coordinates.get(row.get("place")):
            row["coordinate"] = {**coordinate, "evidence": _evidence(edition, coordinate)}
            mapped_events.add(row["event"])
    return {"items": rows, "mapped_events": len(mapped_events), "total_events": len(matches)}


def result(index, cat, edition, query, *, geography=False):
    filters = normalize(query)
    events = _scope(index, edition, filters, cat)
    counts, matches = _select(events, filters)
    cursor = integer(query, "cursor", 0, 0, 10000000)
    limit = integer(query, "limit", 25, 1, 100)
    data = {
        "edition": _metadata(edition), "query": filters, "total": len(matches),
        "coverage": counts, "timeline": _timeline(events),
        "items": _rows(cat, edition, matches[cursor:cursor + limit]),
        "cursor": cursor, "limit": limit, "next_cursor": cursor + limit if cursor + limit < len(matches) else None,
        "method": {"count": "distinct events", "date_basis": "normalized start bounds",
                   "date_precision": "year", "order": "original ID"},
    }
    if geography and filters.get("object_q"):
        data["geography"] = _geography(cat, edition, matches, filters)
    return data


class ExportLimit(ValueError):
    def __init__(self, limit):
        self.limit = limit
        super().__init__(f"Refine the selection to at most {limit:,} events")


def export(index, cat, edition, query, max_rows=EXPORT_LIMIT):
    filters = normalize(query)
    coverage, matches = _select(_scope(index, edition, filters, cat), filters)
    if len(matches) > max_rows:
        raise ExportLimit(max_rows)
    return {"edition": _metadata(edition), "query": filters, "total": len(matches), "coverage": coverage,
            "items": _rows(cat, edition, matches),
            "method": {"count": "distinct events", "date_basis": "normalized start bounds",
                       "date_precision": "year", "order": "original ID"}}


def title(lang):
    return "Ereignisse nach Zeitraum" if lang == "de" else "Explore events by date"


@lru_cache(maxsize=8)
def _available(index):
    with opened(index) as con:
        return (
            tuple(row[0] for row in con.execute("SELECT DISTINCT action FROM claims WHERE action <> ''")),
            tuple(row[0] for row in con.execute("SELECT DISTINCT role FROM participants")),
        )


def _labels(lang, values, form):
    vocabulary = {str(term["code"]): term for term in vocabulary_module().list_concepts()
                  if term["scheme"] == "contribution-role"}
    pairs = []
    for value in values:
        term = vocabulary.get(value) or {}
        labels = next((entry["labels"] for entry in term.get("forms", ()) if entry["type"] == form),
                      term.get("labels", {}))
        pairs.append((value, labels.get(lang) or labels.get("de") or value))
    return sorted(pairs, key=lambda row: row[1].casefold())


def _options(values, selected):
    if selected and all(code != selected for code, _ in values):
        values = (*values, (selected, selected))
    return "".join(
        f'<option value="{escape(value)}"' + (' selected' if value == selected else '')
        + f'>{escape(label)}</option>' for value, label in values
    )


def _number(value, lang):
    n = f"{value:,}"
    return n.replace(",", ".") if lang == "de" else n


def _evidence_page(reference, edition, lang):
    key = urlsplit(reference).path.rsplit("/", 1)[-1]
    return _ref(edition, f"/{lang}/evidence/" + part(key))


def _evidence_markup(references, edition, lang):
    if not references:
        return ""
    labels = ("Quellennachweis", "Nachweis") if lang == "de" else ("Source evidence", "Source")
    links = []
    for i, reference in enumerate(references, start=1):
        key = urlsplit(reference).path.rsplit("/", 1)[-1]
        href = _evidence_page(reference, edition, lang)
        links.append(f'<a href="{escape(href)}" aria-label="{labels[0]} {i} · {escape(key)}">{labels[1]} {i}</a>')
    return '<span class="event-evidence">' + " · ".join(links) + "</span>"


def _record_markup(record, edition, lang):
    label = escape(record["label"])
    if record["url"] is None:
        return label
    href = _ref(edition, f"/{lang}/id/" + part(record["id"]))
    return f'<a href="{escape(href)}">{label}</a>'


def _statement_value(term, lang, fallback):
    term = term or {}
    return term.get("labels", {}).get(lang) or term.get("label") or fallback or ""


def _start_label(statement, lang):
    values = {}
    for date in statement["dates"]:
        if date.get("source_value"):
            values[date["type"]] = date["source_value"]
        elif date.get("value"):
            values[date["type"]] = date["value"]
    start, end = values.get("start_in_source"), values.get("end_in_source")
    if start and end:
        return f"{start} – {end}"
    if start:
        return start
    if end:
        return ("Ende " if lang == "de" else "End ") + end
    return "Ohne überliefertes Datum" if lang == "de" else "No recorded date"


def _detail(edition, lang, item, filters):
    def t(en, de):
        return de if lang == "de" else en
    event_link = _ref(edition, f"/{lang}/id/" + part(item["id"]))
    relations = []
    for entry in item["participants"]:
        role = _statement_value(entry["role"], lang, "")
        label = escape(role) + " · " + _record_markup(entry["record"], edition, lang)
        evidence = _evidence_markup(entry["evidence"], edition, lang)
        matches = (
            (filters.get("actor") or filters.get("role"))
            and (not filters.get("actor") or filters["actor"] == entry["record"]["id"])
            and (not filters.get("role") or filters["role"] == entry["role"].get("code"))
        )
        if matches:
            label = '<strong>' + label + "</strong>"
            relations.insert(0, f"<li>{label} {evidence}</li>")
        else:
            relations.append(f"<li>{label} {evidence}</li>")
    object_links = {
        "catalogue_link": t("General source link", "Allgemeiner Quellenverweis"),
        "contribution": t("Object contribution", "Objektbeitrag"),
        "property_event_context": t("Event context of an object property", "Ereigniskontext eines Objektmerkmals"),
    }
    for entry in item["linked_objects"]:
        label = _record_markup(entry["record"], edition, lang)
        kind = object_links[entry["link_type"]]
        evidence = _evidence_markup(entry["evidence"], edition, lang)
        relations.append(f"<li>{kind} · {label} {evidence}</li>")
    statements = []
    for claim in item["statements"]:
        action = _statement_value(claim["action"], lang, claim["original_action"])
        location = " · " + claim["original_place"] if claim["original_place"] else ""
        label = escape(_start_label(claim, lang) + (" · " + action if action else "") + location)
        mark = ""
        if item["match"] == "overlap_only":
            mark = '<small class="event-overlap">' + t("Partial overlap", "Teilweise Überschneidung") + "</small>"
        start = next((date for date in claim["dates"] if date.get("type") == "start_in_source"), {})
        lower, upper = start.get("earliest"), start.get("latest")
        evidence = _evidence_markup(claim["evidence"], edition, lang)
        statements.append(f"<p>{label}{mark} {evidence}</p>")
        if lower or upper:
            ends = ("ab " if lang == "de" else "from ") + lower if lower else ""
            if upper:
                ends += ((" bis " if lang == "de" else " to ") if ends else ("bis " if lang == "de" else "through ")) + upper
            if lower != upper:
                statements.append(f'<small>{t("Normalized start bounds", "Normalisierte Grenzen des Beginns")} · {escape(ends)}</small>')
    related = ""
    if relations:
        label = t("Participants and linked objects", "Beteiligte und verknüpfte Objekte")
        related = f'<details class="event-row-evidence"><summary>{label}</summary><ul>{"".join(relations)}</ul></details>'
    return (f'<li><article><h3><a href="{escape(event_link)}">{escape(item["label"])}</a>'
            f' <small>{escape(item["id"])}</small></h3>{"".join(statements)}{related}</article></li>')


def _daterange(first, last, lang):
    if first == last:
        return str(first)
    return f"{first}–{last}"


def _chart(data, lang, path):
    if not data["timeline"]:
        return ""
    def t(en, de):
        return de if lang == "de" else en
    num = lambda n: _number(n, lang)
    maximum = max(1, max(row["within"] for row in data["timeline"]))
    rows = []
    query = data["query"]
    for row in data["timeline"]:
        first, last = row["year_from"], row["year_to"]
        period = _daterange(first, last, lang)
        href = page_link(path, {**query, "year_from": first, "year_to": last,
                                "date_match": "within" if query.get("date_match") == "unbounded"
                                else query.get("date_match", "within")})
        active = query.get("year_from") == first and query.get("year_to") == last
        pressed = ' aria-current="true"' if active else ""
        rows.append(
            f'<li><a href="{escape(href)}"{pressed}><span>{period}</span>'
            f'<meter min="0" max="{maximum}" value="{row["within"]}" aria-hidden="true"></meter>'
            f'<span>{num(row["within"])} <small>{t("within", "enthalten")}</small></span>'
            f'<span>+{num(row["overlap_only"])} <small>{t("partial", "teilweise")}</small></span></a></li>'
        )
    hint = t(
        "The bars count events whose start bounds lie wholly within each period. Partial overlaps can appear in several periods.",
        "Die Balken zählen Ereignisse, deren Startgrenzen vollständig im jeweiligen Zeitraum liegen. Teilweise Überschneidungen können in mehreren Zeiträumen erscheinen.",
    )
    return (f'<details class="event-timeline"><summary>{t("Filter by period", "Nach Zeitraum filtern")}</summary>'
            f'<p>{hint}</p><ul>{"".join(rows)}</ul></details>')


def _event_map(geography, edition, lang):
    def t(en, de):
        return de if lang == "de" else en

    if "limit" in geography:
        max_events = _number(geography["limit"], lang)
        message = t(f"Narrow the selection to {max_events} events or fewer to view their places.",
                    f"Grenzen Sie die Auswahl auf höchstens {max_events} Ereignisse ein, um die Orte anzuzeigen.")
        return f'<p class="meta">{message}</p>'
    if not geography["items"]:
        return ""

    counts = (_number(geography["mapped_events"], lang), _number(geography["total_events"], lang))
    status = t(f"{counts[0]} of {counts[1]} events on the map", f"{counts[0]} von {counts[1]} Ereignissen auf der Karte")
    method = t("The map uses place names from matching statements and documented place links. Matches to a unique name are marked as inferred. "
               "Coordinates come from the published place records.",
               "Die Karte verwendet Ortsangaben aus den passenden Aussagen und belegte Ortsverknüpfungen. Zuordnungen über einen eindeutigen Ortsnamen sind als abgeleitet gekennzeichnet. "
               "Die Koordinaten stammen aus den veröffentlichten Ortseinträgen.")
    binding = {
        "derived": t("Inferred from a unique place name", "Aus einem eindeutigen Ortsnamen abgeleitet"),
        "linked": t("Linked place record", "Verknüpfter Ortseintrag"),
        "unresolved": t("No unambiguous place identified", "Keine eindeutige Ortszuordnung"),
        "unrecorded": t("No place recorded", "Kein Ort angegeben"),
    }
    points, rows = {}, []
    for row in geography["items"]:
        event_url = _ref(edition, f"/{lang}/id/" + part(row["event"]))
        event = f'<a href="{escape(event_url)}">{escape(row["event_label"])}</a>'
        evidence = _evidence_markup(row["evidence"], edition, lang)
        wording = row["original_place"] or row.get("place_label", "")
        place_label = escape(wording)
        label = binding[row["binding"]]
        coordinate_evidence = ""
        if place := row.get("place"):
            place_url = _ref(edition, f"/{lang}/id/" + part(place))
            place_label = f'<a href="{escape(place_url)}">{place_label}</a>'
            if coordinate := row.get("coordinate"):
                point = points.setdefault(place, {"label": coordinate["label"], "lat": coordinate["lat"],
                                                  "lon": coordinate["lon"], "href": place_url,
                                                  "events": set(), "bindings": set(),
                                                  "sources": [_evidence_page(ref, edition, lang)
                                                              for ref in coordinate["evidence"]]})
                point["events"].add(row["event"])
                point["bindings"].add(row["binding"])
                if coordinate["evidence"]:
                    coord_label = t("Coordinate evidence", "Koordinatennachweise")
                    coordinate_evidence = " · " + coord_label + " " + _evidence_markup(coordinate["evidence"], edition, lang)
            else:
                label += " · " + t("No unique published coordinates", "Keine eindeutigen veröffentlichten Koordinaten")
        if place_label:
            place_label += " · "
        rows.append(f"<li>{event} · {place_label}{label} {evidence}{coordinate_evidence}</li>")

    attributes, map_container = "", ""
    locations = f'<ul>{"".join(rows)}</ul>'
    if points:
        markers = sorted(points.values(), key=lambda point: point["label"].casefold())
        for point in markers:
            count = len(point.pop("events"))
            point["note"] = f"{_number(count, lang)} " + (t("event", "Ereignis") if count == 1 else t("events", "Ereignisse"))
            bindings = point.pop("bindings")
            if "derived" in bindings:
                point["note"] += " · " + (binding["derived"] if len(bindings) == 1 else t(
                    "Includes inferred place matches", "Enthält abgeleitete Ortszuordnungen"))
        payload = escape(json.dumps(markers, ensure_ascii=False, separators=(",", ":")))
        attributes = f' lang="{lang}" data-place-map="{payload}" data-map-label="{escape(status)}"'
        map_container = '<div data-map-render></div>'
        locations = (f'<details><summary>{t("Place statements and evidence", "Ortsangaben und Nachweise")} '
                     f'· {_number(len(rows), lang)}</summary>{locations}</details>')
    return (f'<details class="event-row-evidence"{attributes}><summary>{t("Event places", "Ereignisorte")} · {status}</summary>'
            f'<p class="meta">{method}</p>{map_container}{locations}</details>')


def page(index, cat, edition, lang, query, path, export_path=None):
    """HTML with native form and accessible chart links. JavaScript enhances actor lookup."""
    data = result(index, cat, edition, query, geography=True)
    current = data["query"]
    def t(en, de):
        return de if lang == "de" else en
    num = lambda n: _number(n, lang)
    actions, roles = _available(index)
    role_any = t("Any participant role", "Alle Beteiligtenrollen")
    action_any = t("Any action", "Alle Handlungen")
    action_select = _options([("", action_any), *_labels(lang, actions, "action")], current.get("action", ""))
    role_select = _options([("", role_any), *_labels(lang, roles, "actor")], current.get("role", ""))
    date_select = _options([
        ("within", t("Wholly within range", "Vollständig im Zeitraum")),
        ("overlap", t("Include partial overlaps", "Teilweise Überschneidungen einschließen")),
        ("unbounded", t("Start without complete bounds", "Beginn ohne vollständige Datierungsgrenzen")),
    ], current.get("date_match", "within"))
    actor = current.get("actor", "")
    actor_note = ""
    if actor:
        with opened(cat.db) as db:
            row = db.execute("SELECT type,label FROM entities WHERE id=?", (actor,)).fetchone()
        if row is not None and row["type"] in ACTORS:
            href = _ref(edition, f"/{lang}/id/" + part(actor))
            actor_note = f'<small class="event-selected-actor"><a href="{escape(href)}">{escape(row["label"])}</a></small>'
    scope = data["coverage"]
    initial = f'{num(scope["cohort"])} ' + t("events before date filtering", "Ereignisse vor dem Datumsfilter")
    unbounded = f'{num(scope["unbounded"])} ' + t("without complete start bounds", "ohne vollständige Datierung des Beginns")
    counts = [initial, unbounded]
    if "within" in scope:
        counts.extend([
            f'{num(scope["within"])} ' + t("wholly within the range", "vollständig im Zeitraum"),
            f'{num(scope["overlap_only"])} ' + t("overlap only", "mit teilweiser Überschneidung"),
            f'{num(scope["outside"])} ' + t("outside the range", "außerhalb des Zeitraums"),
        ])
    bounds_year = '<input type="number" min="1" max="9999" step="1" inputmode="numeric"'
    search_url = _ref(edition, "/api/v1/entities")
    search_page = _ref(edition, f"/{lang}/search")
    welte = page_link(path, {"action": "04.", "actor": "3030172", "role": "04.",
                            "year_from": 1930, "year_to": 1935, "date_match": "within"})
    viola = page_link(path, {"object_q": "Viola d’amore", "action": "04.", "year_from": 1701, "year_to": 1741})
    result_title = f'{num(data["total"])} ' + (t("event", "Ereignis") if data["total"] == 1 else t("events", "Ereignisse"))
    selection = ""
    if export_path and data["total"] <= EXPORT_LIMIT:
        url = page_link(export_path, current)
        selection = f'<p><a href="{escape(url)}">{t("Cite or export selection", "Auswahl zitieren oder exportieren")}</a></p>'
    elif export_path:
        hint = t("Refine the selection to 5,000 events or fewer for export.",
                 "Grenzen Sie die Auswahl für einen Export auf höchstens 5.000 Ereignisse ein.")
        selection = f'<p class="meta">{hint}</p>'
    rows = "".join(_detail(edition, lang, item, current) for item in data["items"])
    if not rows:
        rows_markup = f'<p>{t("No events match these filters.", "Keine Ereignisse entsprechen diesen Filtern.")}</p>'
    else:
        rows_markup = f'<ol class="event-cohort-rows">{rows}</ol>'
    pages = []
    if data["cursor"] > 0:
        url = page_link(path, current, cursor=max(0, data["cursor"] - data["limit"]), limit=data["limit"])
        pages.append(f'<a rel="prev" href="{escape(url)}">{t("Previous", "Zurück")}</a>')
    if data["next_cursor"] is not None:
        url = page_link(path, current, cursor=data["next_cursor"], limit=data["limit"])
        pages.append(f'<a rel="next" href="{escape(url)}">{t("Next", "Weiter")}</a>')
    navigation = " · ".join(pages)
    chart = _chart(data, lang, path)
    event_map = _event_map(data["geography"], edition, lang) if "geography" in data else ""
    other_hint = t(
        "Filter recorded events by action, participant or linked object title. The date filters use the earliest and latest years for the start given in the source.",
        "Filtern Sie die überlieferten Ereignisse nach Handlung, Beteiligten oder dem Titel eines verknüpften Objekts. Die Datumsfilter beziehen sich auf das früheste und späteste mögliche Jahr des Beginns laut Quelle.",
    )
    return f"""
<section class="event-cohort" data-event-cohort data-search-api="{escape(search_url)}" lang="{lang}">
  <p class="meta"><a href="{escape(search_page)}">{t("Collection search", "Suche im Datenbestand")}</a></p>
  <h1>{title(lang)}</h1>
  <p class="event-intro">{other_hint}</p>
  <p><a href="{escape(welte)}">{t("Gebrüder Welte, 1930–1935", "Gebrüder Welte, 1930–1935")}</a> ·
     <a href="{escape(viola)}">{t("Viola d’amore manufacture, 1701–1741", "Bau von Violen d’amore, 1701–1741")}</a></p>
  <form method="get" action="{escape(path)}" class="event-filters">
    <div class="event-fields">
      <label>{t("Action", "Handlung")}<select name="action">{action_select}</select></label>
      <div class="event-actor-control">
        <label for="event-cohort-actor">{t("Participant", "Beteiligte")}</label>
        <input type="search" id="event-cohort-actor" name="actor" value="{escape(actor)}" autocomplete="off"
         maxlength="250" placeholder="{t("Name or original ID", "Name oder Originalkennung")}"
         aria-describedby="event-cohort-actor-help">
        <small id="event-cohort-actor-help">{t("Choose a search suggestion or enter the original ID.", "Wählen Sie einen Suchvorschlag oder geben Sie die Originalkennung ein.")}</small>
        <span class="event-actor-updates" aria-live="polite"></span>{actor_note}
        <ul class="event-actor-suggestions" hidden></ul>
      </div>
      <label>{t("Participant role", "Rolle der Beteiligten")}<select name="role">{role_select}</select></label>
      <label>{t("Linked object title", "Titel eines verknüpften Objekts")}
        <input type="search" name="object_q" maxlength="200" value="{escape(current.get('object_q', ''))}">
      </label>
    </div>
    <div class="event-fields event-dates">
      <label>{t("First year", "Erstes Jahr")}{bounds_year} name="year_from" value="{current.get("year_from", "")}"></label>
      <label>{t("Last year", "Letztes Jahr")}{bounds_year} name="year_to" value="{current.get("year_to", "")}"></label>
      <label>{t("Start date match", "Abgleich des Beginns")}<select name="date_match">{date_select}</select></label>
    </div>
    <div class="event-actions"><button type="submit">{t("Apply filters", "Filter anwenden")}</button>
    <a href="{escape(path)}">{t("Clear filters", "Filter zurücksetzen")}</a></div>
  </form>
  <p class="event-coverage meta">{" · ".join(counts)}</p>
  {chart}
  <h2>{result_title}</h2>
  {event_map}
  {selection}
  {rows_markup}
  <p class="event-pages">{navigation}</p>
</section>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--edition", required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.database, args.output, args.edition), indent=2))


if __name__ == "__main__":
    main()
