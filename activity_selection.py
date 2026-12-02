"""Edition-pinned selection of documented places of activity and event participation."""

from collections import Counter, defaultdict
import csv
from datetime import date
from html import escape
from io import StringIO
import json
from math import isfinite
import re
from unicodedata import normalize as unicode_normalize

from catalogue import decoded, folded, integer, opened, page_link, part
from editions import data_cache, edition_path, pin_html, pin_url, vocabulary_module
from object_history import SITE_ROLES
from research_selection import RECORD_LIMIT, TooLarge, spreadsheet
from scholarship import assertion_basis
import snapshot_access as places
from views import citation_panel, evidence_links, link, pager, tr

OCCUPATION = "/vocab/music-occupation/18.05.02."
ACTIVITY_ROLES = frozenset(("3.", "3.1."))
DATE_STATES = {"bounded": ("Date with two published bounds", "Datierung mit zwei veröffentlichten Grenzen"),
               "partial": ("Date without two usable bounds", "Datierung ohne zwei nutzbare Grenzen"),
               "undated": ("No date attached to the row", "Der Zeile ist keine Datierung zugeordnet")}
LAYERS = {"catalogue": ("Leipzig export · place of activity", "Leipziger Export · Wirkungsort"),
          "july": ("July 2026 place retrieval", "Ortsabruf vom Juli 2026"),
          "events": ("Leipzig export · event participation", "Leipziger Export · Ereignisbeteiligung"),
          "editorial": ("Editorial assertion", "Redaktionelle Aussage")}
PAGE_SIZE = 25


def date_bounds(statement):
    try:
        first = date.fromisoformat(statement.get("earliest", ""))
        last = date.fromisoformat(statement.get("latest", ""))
    except (TypeError, ValueError):
        return None
    return (first, last) if first <= last else None


def date_state(statements):
    if any(date_bounds(statement) for statement in statements):
        return "bounded"
    if any(any(statement.get(key) for key in ("earliest", "latest", "value", "source_value"))
           for statement in statements):
        return "partial"
    return "undated"


def _occupations():
    return {x["id"]: x["labels"] for x in vocabulary_module().list_concepts()
            if x["scheme"] in ("music-occupation", "other-occupation")}


def normalize(query):
    occupation = query.get("occupation") or OCCUPATION
    if occupation not in _occupations():
        raise ValueError("Select a published occupation concept")
    filters = {"occupation": occupation}
    for key in ("person", "place"):
        value = query.get(key, "")
        if not isinstance(value, str) or len(value) > 250 or re.search(r"[\x00-\x1f\x7f]", value):
            raise ValueError("Enter a place or a case-sensitive original person identifier")
        if value:
            filters[key] = value
    for key, options in (("layer", LAYERS), ("date_status", DATE_STATES)):
        if value := query.get(key):
            if value not in options:
                raise ValueError("Choose a supported source or date status")
            filters[key] = value
    for name in ("year_from", "year_to"):
        if query.get(name) not in (None, ""):
            filters[name] = str(integer(query, name, 1, 1, 9999))
    mode = query.get("date_match") or "within"
    if mode not in ("within", "overlap") or int(filters.get("year_from", 1)) > int(filters.get("year_to", 9999)):
        raise ValueError("Choose a valid year range and date match")
    if "year_from" in filters or "year_to" in filters:
        filters["date_match"] = mode
    return filters


def _matches(row, query):
    if query.get("layer") and row["layer"] != query["layer"]:
        return False
    if query.get("date_status") and row["date_status"] != query["date_status"]:
        return False
    if query.get("place") and query["place"] != row.get("place_id") and folded(query["place"]) != folded(row["place_label"]):
        return False
    if "date_match" not in query:
        return True
    first = int(query.get("year_from", 1))
    last = int(query.get("year_to", 9999))
    for claim in row["dates"]:
        if claim.get("type") != "start_in_source" or not (bounds := date_bounds(claim)):
            continue
        low, high = (day.year for day in bounds)
        if query["date_match"] == "within" and first <= low <= high <= last:
            return True
        if query["date_match"] == "overlap" and low <= last and first <= high:
            return True
    return False


def _opposite(assertion, identifier):
    source, target = assertion["subject"], assertion["object"]
    if source["id"] == identifier:
        return target
    return source if target["id"] == identifier else {}


def _term_code(row, scheme):
    term = row.get("controlled_term") or {}
    return str(term.get("code", "")) if term.get("scheme") == "musixplora:" + scheme else ""


def _is_editorial(row):
    basis = assertion_basis(row)
    return basis["origin"] == "editorial_contribution" or "editorial_contribution" in basis.get("sources", ())


def _urls(edition, lang, kind, identifier):
    return edition_path(edition, "/" + lang + "/" + kind + "/" + part(identifier))


def _source_urls(edition, values):
    return [pin_url(value, edition) for value in dict.fromkeys(values)]


def _coordinate_points(rows, evidence=()):
    for point in rows:
        lat, lon = point.get("latitude"), point.get("longitude")
        if all(type(n) in (int, float) and isfinite(n) and abs(n) <= edge for n, edge in ((lat, 90), (lon, 180))):
            yield {"lat": lat, "lon": lon, "evidence": list(point.get("evidence", evidence))}


def _records(db, identifiers, family):
    if identifiers:
        for ident, blob in db.execute(
            "SELECT id,profile FROM entities WHERE type=? AND id IN (SELECT value FROM json_each(?)) ORDER BY id",
            (family, json.dumps(list(identifiers))),
        ):
            yield ident, decoded(blob)


def _relationships(db, identifiers):
    if identifiers:
        for ident, position, blob in db.execute(
            "SELECT entity_id,seq,body FROM items WHERE kind='relationships' "
            "AND entity_id IN (SELECT value FROM json_each(?)) ORDER BY entity_id,seq",
            (json.dumps(list(identifiers)),),
        ):
            yield ident, position, decoded(blob)


def profile_section(db, identifier, profile, section):
    items = profile.get(section, [])
    if profile.get(section + "_count", len(items)) <= len(items):
        return items
    records = db.execute("SELECT body FROM items WHERE entity_id=? AND kind='statements' ORDER BY seq", (identifier,))
    return [{key: value for key, value in statement.items() if key != "category"}
            for (blob,) in records if (statement := decoded(blob)).get("category") == section.removesuffix("s")]


def _direct(db, people, include):
    if "catalogue" in include or "editorial" in include:
        for ident, profile in _records(db, people, "Person"):
            for position, statement in enumerate(profile_section(db, ident, profile, "places")):
                if _term_code(statement, "place-role") in ACTIVITY_ROLES and (label := statement.get("label")):
                    yield {"person": ident, "place_label": label, "role": statement["controlled_term"],
                           "layer": "editorial" if _is_editorial(statement) else "catalogue",
                           "kind": "activity_place_statement", "position": position, "dates": [],
                           "evidence": statement.get("evidence", [])}
    if "july" in include:
        snapshot = places.snapshot()["places"]
        for ident in sorted(people):
            for position, assertion in enumerate(places.attestations(ident)):
                role = assertion["role"]
                if role["source_code"] not in ACTIVITY_ROLES:
                    continue
                place_id = assertion["place_id"]
                evidence = [assertion["place_url"]]
                coords = (point for point in snapshot[place_id].get("coordinates", ()) if point.get("source_id") == place_id)
                yield {"person": ident, "place_id": place_id, "place_label": assertion["place_label"],
                       "role": {"id": role["concept_id"], "code": role["source_code"], "labels": role["labels"]},
                       "layer": "july", "kind": "place_retrieval_membership", "position": position,
                       "dates": [], "evidence": evidence, "coordinates": list(_coordinate_points(coords, evidence))}


def _events(db, people):
    contributions = defaultdict(list)
    for ident, position, assertion in _relationships(db, people):
        target = _opposite(assertion, ident)
        term = assertion.get("controlled_term") or {}
        if (assertion.get("type") == "contribution" and target.get("type") == "Event" and target.get("url")
                and _term_code(assertion, "contribution-role")
                and any(form in ("actor", "actor_feminine") for form in term.get("matched_as", ()))):
            contributions[target["id"]].append((ident, position, assertion))
    venues = defaultdict(list)
    place_ids = set()
    for event, position, assertion in _relationships(db, contributions):
        target = _opposite(assertion, event)
        if (assertion.get("type") == "contribution" and target.get("type") == "Place" and target.get("url")
                and _term_code(assertion, "contribution-role") in SITE_ROLES):
            venues[event].append((position, assertion, target))
            place_ids.add(target["id"])
    coordinates = {ident: list(_coordinate_points(fact for fact in profile_section(db, ident, profile, "facts")
                                                    if fact.get("type") == "coordinates"))
                   for ident, profile in _records(db, sorted(place_ids), "Place")}
    for event, profile in _records(db, contributions, "Event"):
        facts = [fact for fact in profile_section(db, event, profile, "facts") if fact.get("type") == "event_statement"]
        for person, actor_position, participation in contributions[event]:
            base = {"person": person, "event": event, "event_label": profile.get("label") or event,
                    "role": participation["controlled_term"], "participation_position": actor_position}
            actor_evidence = participation.get("evidence", [])
            for position, fact in enumerate(facts):
                if label := fact.get("place_label"):
                    yield {**base, "kind": "event_place_statement", "position": position, "place_label": label,
                           "action": fact.get("controlled_term"), "dates": fact.get("dates", []),
                           "layer": "editorial" if any(map(_is_editorial, (participation, fact))) else "events",
                           "evidence": [*actor_evidence, *fact.get("evidence", [])]}
            for position, assertion, target in venues[event]:
                # Use the sole event claim only when it has no place literal or has compatible wording.
                # Several claims, conflicting labels and vocabularies stay without a cross-assertion date.
                fact = facts[0] if len(facts) == 1 else {}
                label = target.get("label") or target["id"]
                if fact.get("place_label") and unicode_normalize("NFC", fact["place_label"].strip().casefold()) != unicode_normalize("NFC", label.strip().casefold()):
                    fact = {}
                yield {**base, "kind": "event_place_link", "position": position,
                       "place_id": target["id"], "place_label": label,
                       "place_role": assertion["controlled_term"], "action": fact.get("controlled_term"),
                       "dates": fact.get("dates", []), "coordinates": coordinates.get(target["id"], []),
                       "layer": "editorial" if any(map(_is_editorial, (participation, assertion, fact))) else "events",
                       "evidence": [*actor_evidence, *assertion.get("evidence", []), *fact.get("evidence", [])]}


def _pin(edition, row):
    row["evidence"] = _source_urls(edition, row["evidence"])
    row["dates"] = [{**claim, "evidence": _source_urls(edition, claim.get("evidence", []))} for claim in row["dates"]]
    row["coordinates"] = [{**point, "evidence": _source_urls(edition, point["evidence"])}
                          for point in row.get("coordinates", ())]
    row["url"] = edition_path(edition, "/id/" + part(row["person"]))
    for key, url in (("event", "event_url"), ("place_id", "place_url")):
        if key in row:
            row[url] = edition_path(edition, "/id/" + part(row[key]))
    return row


def _people(cat, filters):
    occupation = filters["occupation"]
    if person := filters.get("person"):
        with opened(cat.index) as db:
            return dict(db.execute(
                "SELECT c.id,c.label FROM cards c JOIN membership m ON m.n=c.n "
                "WHERE c.id=? AND c.type='Person' AND c.status='master' AND m.concept=?", (person, occupation)
            ))
    found, more = cat.search({"type": "Person", "status": "master", "concept": occupation}, 0, RECORD_LIMIT, grouped=True)
    if more:
        raise TooLarge(RECORD_LIMIT)
    return {row["id"]: row["label"] for row in found}


@data_cache("public_data", size=6)
def _selection(cat, fingerprint, edition, normalized):
    filters = dict(normalized)
    people = _people(cat, filters)
    include = {filters["layer"]} if "layer" in filters else set(LAYERS)
    rows = []
    with opened(cat.db) as db:
        sources = [_direct(db, people, include)]
        if include.intersection(("events", "editorial")):
            sources.append(_events(db, people))
        for source in sources:
            for row in source:
                row["date_status"] = date_state(row["dates"])
                if _matches(row, filters):
                    if len(rows) == RECORD_LIMIT:
                        raise TooLarge(RECORD_LIMIT)
                    row.update(id=row["person"], label=people[row["person"]])
                    rows.append(_pin(edition, row))
    rows.sort(key=lambda row: (row["person"], tuple(LAYERS).index(row["layer"]), row.get("event", ""),
                               row["kind"], row.get("participation_position", -1), row["position"]))
    vocabulary_module().enrich(rows)
    covered = Counter(row["date_status"] for row in rows)
    layers = Counter(row["layer"] for row in rows)
    counts = {"rows": len(rows), "selected_people": len(people),
              "people_with_matching_rows": len({row["person"] for row in rows}),
              "mapped_rows": sum(bool(row["coordinates"]) for row in rows),
              "dates": {key: covered[key] for key in DATE_STATES}, "layers": {key: layers[key] for key in LAYERS}}
    return {"filters": filters, "coverage": counts, "items": rows}


def result(cat, edition, query):
    normalized = normalize(query)
    selection = _selection(cat, edition.id, edition.selector, tuple(sorted(normalized.items())))
    route = edition_path(edition.selector, "/api/v1/activity-selection")
    return {"schema": "openMusiXplora-activity-selection/1",
            "data_edition": {"number": edition.number, "fingerprint": edition.id},
            "links": {fmt: page_link(route, normalized, format=fmt) for fmt in ("json", "csv")}, **selection}


CSV_COLUMNS = ("id", "label", "url", "layer", "kind", "place_id", "place_url", "place_label", "event", "event_url",
               "event_label", "participation_position", "position", "role", "action", "place_role", "date_status",
               "dates", "coordinates", "evidence")


def csv_file(result):
    # Keep the full schema even for an empty selection, with the same order as the table.
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, CSV_COLUMNS)
    writer.writeheader()
    writer.writerows({key: spreadsheet(row.get(key, "")) for key in CSV_COLUMNS} for row in result["items"])
    return stream.getvalue().encode("utf-8")


def title(lang):
    return tr(lang, "Places of activity", "Wirkungsorte")


def _form(lang, path, filters):
    def t(en, de):
        return tr(lang, en, de)

    def select(key, label, options):
        values = []
        for value, text in options:
            selected = " selected" if value == filters.get(key, "") else ""
            values.append(f'<option value="{escape(value)}"{selected}>{escape(text)}</option>')
        return f'<label>{label}<select name="{key}">{"".join(values)}</select></label>'

    def field(key, label, kind):
        rules = ' min="1" max="9999" inputmode="numeric"' if kind == "number" else ' maxlength="250"'
        return (f'<label>{label}<input type="{kind}" name="{key}"{rules} '
                f'value="{escape(filters.get(key, ""), quote=True)}"></label>')

    occupations = [(key, names.get(lang) or names.get("de") or key) for key, names in _occupations().items()]
    occupations.sort(key=lambda pair: (pair[0] != OCCUPATION, folded(pair[1]), pair[0]))
    return (f'<form method="get" action="{path}" class="activity-form">'
            + select("occupation", t("Recorded occupation", "Überlieferter Beruf"), occupations)
            + field("person", t("Person’s original ID", "Originalkennung der Person"), "text")
            + field("place", t("Place wording or original ID", "Ortsbezeichnung oder Originalkennung"), "text")
            + select("layer", t("Source", "Überlieferung"), [("", t("All sources", "Alle Quellen")),
                     *((key, t(*label)) for key, label in LAYERS.items())])
            + select("date_status", t("Date availability", "Datierungsstand"), [("", t("All dates", "Alle Datierungsstände")),
                     *((key, t(*label)) for key, label in DATE_STATES.items())])
            + select("date_match", t("Match year range to event starts", "Jahresbereich mit dem Ereignisbeginn abgleichen"), [
                ("within", t("Both bounds within the range", "Beide Grenzen im Zeitraum")),
                ("overlap", t("Bounds overlap the range", "Datierungsgrenzen überschneiden sich mit dem Zeitraum"))])
            + field("year_from", t("First year", "Erstes Jahr"), "number")
            + field("year_to", t("Last year", "Letztes Jahr"), "number")
            + '<div class="activity-apply"><button type="submit">' + t("Apply filters", "Filter anwenden")
            + '</button> ' + link(path, t("Reset", "Zurücksetzen")) + '</div></form>')


def _label(lang, term):
    labels = term.get("labels", {})
    return labels.get(lang) or labels.get("de") or term.get("label") or term.get("code", "")


def _unpin(path):
    return re.sub(r"^/version/[^/]+(?=/)", "", path)


def _row(lang, edition, row, categories):
    t = lambda en, de: tr(lang, en, de)
    person = link(_urls(edition, lang, "id", row["person"]), row["label"])
    place = (link(_urls(edition, lang, "id", row["place_id"]), row["place_label"])
             if row.get("place_id") else escape(row["place_label"]))
    if row.get("event"):
        participant = escape(_label(lang, row["role"]))
        person += '<small>' + link(_urls(edition, lang, "id", row["event"]), row["event_label"]) + " · " + participant + "</small>"
        if row.get("place_role"):
            place += '<small>' + escape(_label(lang, row["place_role"])) + '</small>'
    else:
        place += '<small>' + escape(_label(lang, row["role"])) + '</small>'
    status = t(*DATE_STATES[row["date_status"]])
    date_lines = []
    for day in row["dates"]:
        wording = str(day.get("source_value") or day.get("value") or "")
        qualifier = day.get("source_qualifier")
        if qualifier:
            wording += (" · " if wording else "") + str(qualifier)
        bounds = " – ".join(str(day.get(key) or "…") for key in ("earliest", "latest"))
        if wording or day.get("earliest") or day.get("latest"):
            label = t("Start", "Beginn") if day.get("type") == "start_in_source" else t("End", "Ende")
            date_lines.append(escape(label + " " + (wording or bounds)))
            if wording and (day.get("earliest") or day.get("latest")):
                date_lines.append(f'<small>{escape(bounds)}</small>')
    dates = ("<br>".join(date_lines) + f"<small>{status}</small>") if date_lines else status
    refs = pin_html(evidence_links(lang, {"evidence": [_unpin(key) for key in row["evidence"]]}, categories), edition)
    return f'<tr><td>{person}</td><td>{place}</td><td>{dates}</td><td>{t(*LAYERS[row["layer"]])}{refs}</td></tr>'


def _map_payload(lang, edition, path, filters, rows):
    points = {}
    for row in rows:
        for point in row["coordinates"]:
            key = (row["place_id"], point["lat"], point["lon"])
            match = points.setdefault(key, {"lat": point["lat"], "lon": point["lon"], "label": row["place_label"],
                                           "href": _urls(edition, lang, "id", row["place_id"]), "sources": [],
                                           "results": page_link(path, filters, place=row["place_id"])})
            match["sources"] = list(dict.fromkeys((*match["sources"], *point["evidence"])))
    return list(points.values())


def page(lang, cat, edition, query):
    def t(en, de):
        return tr(lang, en, de)

    path = edition_path(edition.selector, "/" + lang + "/search/activity")
    query_filters = normalize(query)
    page_title = t("Where were organ builders active?", "Wo waren Orgelbauer tätig?") if query_filters["occupation"] == OCCUPATION else title(lang)
    intro = (f'<h1>{page_title}</h1><p>' + t(
        "Compare recorded places of activity and places named for events involving people with the selected occupation.",
        "Vergleichen Sie überlieferte Wirkungsorte mit Ortsangaben zu Ereignissen, an denen Personen mit dem gewählten Beruf beteiligt waren.")
        + '</p>' + _form(lang, path, query_filters))
    styles = '<link rel="stylesheet" href="/web/selection-coverage.css">'
    try:
        data = result(cat, edition, query)
    except TooLarge:
        return intro + styles + '<p class="notice">' + t("Narrow the selection to at most 20,000 rows or person records.",
                                                "Grenzen Sie die Auswahl auf höchstens 20.000 Zeilen oder Personeneinträge ein.") + '</p>'
    counts, rows, filters = data["coverage"], data["items"], data["filters"]
    cursor = integer(query, "cursor", 0, 0, 10000000)
    local = lambda n: f"{n:,}".replace(",", ".") if lang == "de" else f"{n:,}"
    heading = t("Coverage of this selection", "Überlieferung in dieser Auswahl")
    date_status = "".join(f'<div><dt>{t(*labels)}</dt><dd>{local(counts["dates"][key])}</dd></div>'
                          for key, labels in DATE_STATES.items())
    layers = "".join(f'<div><dt>{t(*labels)}</dt><dd>{local(counts["layers"][key])}</dd></div>'
                     for key, labels in LAYERS.items() if counts["layers"][key])
    text = t(f"{local(counts['people_with_matching_rows'])} of {local(counts['selected_people'])} selected people have matching rows.",
             f"Zu {local(counts['people_with_matching_rows'])} von {local(counts['selected_people'])} ausgewählten Personen gibt es passende Zeilen.")
    method = t("One row records a place statement, a July place membership or a person’s role and a place associated with the same event. Parallel statements are counted separately. Check the role before using an event location as a place of activity.",
               "Eine Zeile entspricht einer Ortsangabe, einer Zuordnung aus dem Juli-Abruf oder der Verbindung einer Personenrolle mit einer Ortsangabe zum selben Ereignis. Parallele Aussagen zählen einzeln. Prüfen Sie die Rolle, wenn Sie einen Ereignisort als Wirkungsort auswerten.")
    cov = (f'<section class="activity-coverage"><h2>{heading}</h2><p>{local(counts["rows"])} '
           + (t("row", "Zeile") if counts["rows"] == 1 else t("rows", "Zeilen"))
           + f' · {text}</p><dl class="activity-counts">{date_status}{layers}</dl>'
           + f'<p class="meta">{method}</p></section>')
    map_caption = t(f"Rows with recorded coordinates · {local(counts['mapped_rows'])} of {local(counts['rows'])}. The table and CSV include every selected row.",
                    f"Zeilen mit überlieferten Koordinaten · {local(counts['mapped_rows'])} von {local(counts['rows'])}. Tabelle und CSV enthalten alle ausgewählten Zeilen.")
    map_data = escape(json.dumps(_map_payload(lang, edition.selector, path, filters, rows), ensure_ascii=False), quote=True)
    if counts["mapped_rows"]:
        map_box = (f'<details data-place-map="{map_data}" id="place-map" lang="{lang}" data-map-label="{map_caption}">'
                   + '<summary>' + t("Map of recorded coordinates", "Karte der überlieferten Koordinaten") + '</summary>'
                   + f'<p class="meta">{map_caption}</p><div data-map-render></div></details>')
    else:
        map_box = '<p class="meta">' + map_caption + '</p>'
    selected = rows[cursor:cursor + PAGE_SIZE]
    headers = "".join(f'<th scope="col">{t(en, de)}</th>' for en, de in (
        ("Person", "Person"), ("Place", "Ort"), ("Recorded dates", "Überlieferte Datierungen"), ("Source", "Quelle")))
    lines = "".join(_row(lang, edition.selector, row, cat.evidence_categories) for row in selected)
    table = (f'<div class="activity-table" tabindex="0" aria-label="{t("Activity and event places", "Wirkungs- und Ereignisorte")}">'
             f'<table><thead><tr>{headers}</tr></thead><tbody>{lines}</tbody></table></div>' if selected
             else '<p>' + t("No rows match these filters.", "Keine Zeile erfüllt diese Filter.") + '</p>')
    downloads = '<p class="activity-links">' + link(data["links"]["csv"], t("Download CSV", "CSV herunterladen"))
    downloads += ' · ' + link(data["links"]["json"], t("View JSON", "JSON ansehen")) + '</p>'
    citation = citation_panel(lang, t("Selected activity and event places", "Ausgewählte Wirkungs- und Ereignisorte"),
                              page_link("/" + lang + "/search/activity", filters), t("Cite the selection", "Auswahl zitieren"))
    more = cursor + PAGE_SIZE < len(rows)
    return (intro + cov + downloads + citation + map_box + table + pager(lang, path, filters, cursor, PAGE_SIZE, more) + styles
            + '<link rel="stylesheet" href="/web/evidence-map.css">'
              '<script type="module" src="/web/evidence-map.mjs"></script>')
