"""Edition-scoped geographic comparisons of recorded biographical roles."""

from collections import defaultdict
import csv
from html import escape
from io import StringIO
import json
import re

from activity_selection import _coordinate_points, _records, _relationships, date_bounds, profile_section
from catalogue import exact_place_name as _exact_name
from catalogue import folded, integer, opened, page_link, part, place_name_index, search_filters
from editions import data_cache, edition_path, pin_html, pin_json
from research_selection import TooLarge, spreadsheet
import snapshot_access as places
from views import evidence_links, link, pager, tr

LIMIT = 6000
ROLES = {
    "1.": ("Birthplace", "Geburtsort", "#236379"),
    "3.": ("Place of activity", "Wirkungsort", "#675797"),
    "3.1.": ("Principal place of activity", "Hauptwirkungsort", "#936625"),
    "9.": ("Place of death", "Sterbeort", "#435657"),
}
DATED_ROLES = {"1.": {"birth"}, "9.": {"death"}, "3.": {"first_mention", "last_mention"},
               "3.1.": {"first_mention", "last_mention"}}
TUBA = "/vocab/music-occupation/02.01.09."
PERIODS = ("period_a", "period_b", "period_c")
REGIONS = {
    "bavaria": ((8.9, 47.2, 13.9, 50.7), "Bavaria and surroundings", "Bayern und Umgebung"),
    "central-europe": ((3.0, 44.0, 25.0, 56.0), "Central Europe", "Mitteleuropa"),
}
PATH = "/api/v1/geography"
PAGE = "/search/geography"
PAGE_SIZE = 40
FIELDS = ("teacher", "depth", "generation", "person", "geo_place", "geo_role", "binding", "region", *PERIODS)


def title(lang):
    return tr(lang, "Geography of people", "Geografie der Personen")


def start_link(lang, edition, filters):
    if filters.get("type") not in (None, "Person"):
        return ""
    path = edition_path(edition.selector, "/" + lang + PAGE)
    return link(page_link(path, {"type": "Person", **filters}), tr(lang, "Map these results", "Treffer auf der Karte erkunden"))


def _form_values(query):
    filters = search_filters(query)
    if filters.get("type") not in (None, "Person"):
        raise ValueError("Geography requires person records")
    filters["type"] = "Person"
    if set(filters) == {"type"} and not any(query.get(key) for key in ("type", "teacher", "person")):
        filters["concepts"] = TUBA
    return filters


def normalize(query):
    filters = _form_values(query)
    for key in ("teacher", "person", "geo_place"):
        value = query.get(key, "")
        if len(value) > 250 or any(ord(char) < 32 for char in value):
            raise ValueError("Use exact original identifiers")
        if value:
            filters[key] = value
    if any(query.get(key) for key in ("generation", "depth")) and not filters.get("teacher"):
        raise ValueError("A generation requires a starting teacher")
    if filters.get("teacher"):
        depth = integer(query, "depth", 3, 1, 10)
        filters["depth"] = str(depth)
        if query.get("generation"):
            filters["generation"] = str(integer(query, "generation", 1, 1, depth))
    if role := query.get("geo_role"):
        values = role.split(",")
        if len(values) > len(ROLES) or not set(values).issubset(ROLES):
            raise ValueError("Unknown place role")
        filters["geo_role"] = ",".join(key for key in ROLES if key in values)
    mode = query.get("binding", "all")
    if mode not in ("all", "linked"):
        raise ValueError("Unknown place matching method")
    filters["binding"] = mode
    if region := query.get("region"):
        if region not in REGIONS:
            raise ValueError("Unknown map region")
        filters["region"] = region
    for key in PERIODS:
        if value := query.get(key):
            match = re.fullmatch(r"([1-9][0-9]{0,3})-([1-9][0-9]{0,3})", value)
            if not match or int(match[1]) > int(match[2]):
                raise ValueError("Enter a period as first-last, such as 1840-1870")
            filters[key] = value
    return filters


def _place_names(path):
    return place_name_index(path)[1]


def lineage(cat, seed, depth):
    """Follow explicit teacher-to-student directions with shortest generation depths."""
    root = cat.entity(seed)
    if root["type"] != "Person":
        raise ValueError("The starting record must be a person")
    by_student = {}
    seen = {seed}
    frontier = [seed]
    with opened(cat.db) as db:
        for generation in range(1, depth + 1):
            next_generation = defaultdict(list)
            for teacher, _, row in _relationships(db, frontier):
                subject, student = row.get("subject", {}), row.get("object", {})
                term = row.get("controlled_term") or {}
                if (row.get("type") == "relationship" and row.get("direction") == "outgoing"
                        and subject.get("id") == teacher and student.get("type") == "Person"
                        and student.get("url") and student["id"] not in seen
                        and str(term.get("code")) == "6" and term.get("scheme") == "musixplora:relationship-type"):
                    next_generation[student["id"]].append({"teacher": teacher, "evidence": row.get("evidence", [])})
            if not next_generation:
                break
            if len(seen) + len(next_generation) > LIMIT:
                raise TooLarge(LIMIT)
            for student, parents in next_generation.items():
                by_student[student] = {"generation": generation, "parents": parents}
            frontier = list(next_generation)
            seen.update(frontier)
    return root["label"], by_student


def _selection(cat, filters, students, sampling_ids):
    criteria = {key: value for key, value in filters.items() if key not in {*FIELDS, "format"}}
    ids = set(students) if students is not None else None
    if person := filters.get("person"):
        ids = {person}
        if students is not None:
            ids &= students.keys()
    rows, more = places.search_people(cat, criteria, LIMIT, sampling_ids=sampling_ids, record_ids=ids)
    if more:
        raise TooLarge(LIMIT)
    return {row["id"]: row for row in rows}


def _date_scope(db, profile):
    statements = [(row["type"], [day.year for day in bounds], row.get("source_value") or row.get("value"), row.get("evidence", []))
                  for row in profile_section(db, profile["id"], profile, "dates")
                  if row.get("type") in {"birth", "death", "first_mention", "last_mention"} and (bounds := date_bounds(row))]
    return [{"kind": kind, "years": years, "wording": value, "evidence": evidence}
            for kind, years, value, evidence in statements]


def _eligible(role, dates, period):
    if not period:
        return True
    start, end = map(int, period.split("-"))
    ranges = [row["years"] for row in dates if row["kind"] in DATED_ROLES[role]]
    if any(low <= end and high >= start for low, high in ranges):
        return True
    if role in ("3.", "3.1."):
        first = [row["years"] for row in dates if row["kind"] == "first_mention"]
        last = [row["years"] for row in dates if row["kind"] == "last_mention"]
        if len(first) == len(last) == 1 and first[0][1] <= last[0][0]:
            return first[0][0] <= end and last[0][1] >= start
    return False


def _coordinate_index(db, ids):
    positions = {}
    for key, profile in _records(db, ids, "Place"):
        points = list(_coordinate_points(row for row in profile_section(db, key, profile, "facts")
                                         if row.get("type") == "coordinates"))
        unique = {(point["lat"], point["lon"]) for point in points}
        if len(unique) == 1:
            lat, lon = unique.pop()
            positions[key] = {"label": profile["label"], "lat": lat, "lon": lon,
                              "evidence": sorted({ref for point in points for ref in point["evidence"]})}
    return positions


@data_cache("public_data", size=4)
def _collect(cat, fingerprint, serialized, sampling_ids):
    filters = dict(serialized)
    teacher_label, students = None, None
    if seed := filters.get("teacher"):
        teacher_label, students = lineage(cat, seed, int(filters["depth"]))
        if generation := filters.get("generation"):
            students = {key: row for key, row in students.items() if row["generation"] == int(generation)}
    people = _selection(cat, filters, students, sampling_ids)
    names = _place_names(cat.db) if people and filters["binding"] == "all" else {}
    snapshot = places.snapshot()["places"]
    mapped_ids, rows, dates = set(), [], {}
    role_filter = set(filters["geo_role"].split(",")) if filters.get("geo_role") else set(ROLES)

    def add(key, role, label, evidence, binding, place=None):
        if role not in role_filter or not label:
            return
        if filters.get("geo_place") and place != filters["geo_place"]:
            return
        if place:
            mapped_ids.add(place)
        rows.append({"person": key, "label": people[key]["label"], "role": role, "place": place,
                     "source_label": label, "binding": binding, "evidence": evidence,
                     "lineage": (students or {}).get(key)})

    with opened(cat.db) as db:
        for key, profile in _records(db, people, "Person"):
            dates[key] = _date_scope(db, profile)
            if filters["binding"] == "all":
                for row in profile_section(db, key, profile, "places"):
                    term = row.get("controlled_term") or {}
                    if term.get("scheme") != "musixplora:place-role":
                        continue
                    label = row.get("label") or ""
                    place = names.get(_exact_name(label))
                    add(key, term.get("code"), label, row.get("evidence", []),
                        "unique_label" if place else "unmatched_label", place)
        for key in people:
            for row in places.attestations(key):
                add(key, row["role"]["source_code"], row["place_label"], [row["place_url"]],
                    "place_retrieval", row["place_id"])
        coords = _coordinate_index(db, mapped_ids)
    for key in mapped_ids & snapshot.keys():
        item = snapshot[key]
        points = list(_coordinate_points((point for point in item["coordinates"] if point.get("source_id") == key),
                                         [places.API + "/places/" + part(key)]))
        distinct = {(point["lat"], point["lon"]) for point in points}
        if len(distinct) == 1:
            lat, lon = distinct.pop()
            coords.setdefault(key, {"label": item["label"], "lat": lat, "lon": lon,
                                    "evidence": sorted({ref for point in points for ref in point["evidence"]})})
    for row in rows:
        row["coordinate"] = coords.get(row["place"])
        row["date_evidence"] = [date for date in dates.get(row["person"], []) if date["kind"] in DATED_ROLES[row["role"]]]
    rows.sort(key=lambda row: (folded(row["source_label"]), folded(row["label"]), row["person"], row["role"]))
    return len(people), teacher_label, rows


def result(cat, edition, params, *, sampling_ids=()):
    filters = normalize(params)
    # Coordinate and lineage work is shared while comparing periods or drilling into a result page.
    map_filters = tuple(sorted((key, value) for key, value in filters.items() if key not in (*PERIODS, "region")))
    total, teacher, rows = _collect(cat, edition.id, map_filters, tuple(sorted(sampling_ids)))
    outside, unresolved = 0, 0
    if region := filters.get("region"):
        west, south, east, north = REGIONS[region][0]
        inside = []
        for row in rows:
            point = row["coordinate"]
            if not point:
                unresolved += 1
            elif south <= point["lat"] <= north and west <= point["lon"] <= east:
                inside.append(row)
            else:
                outside += 1
        rows = inside
    groups = [(key, filters[key]) for key in PERIODS if key in filters] or [("all", None)]
    selected = []
    for key, period in groups:
        members = [row for row in rows if _eligible(row["role"], row["date_evidence"], period)]
        selected.append({"key": key, "period": period, "items": members, "counts": {
            "people_with_observations": len({row["person"] for row in members}),
            "observations": len(members),
            "mapped_observations": sum(row["coordinate"] is not None for row in members),
        }})
    return pin_json({"schema": "openMusiXplora-geography/1", "edition": edition.id, "filters": filters,
                     "teacher_label": teacher, "selected_people": total, "groups": selected,
                     "region_exclusions": {"outside": outside, "unlocated": unresolved}}, edition.selector)


def csv_file(data):
    columns = ("period", "person", "label", "role", "place", "source_label", "binding", "coordinate",
               "evidence", "date_evidence", "lineage")
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, columns)
    writer.writeheader()
    for group in data["groups"]:
        for row in group["items"]:
            writer.writerow({key: spreadsheet(value) for key, value in {"period": group["period"], **row}.items()})
    return stream.getvalue().encode("utf-8")


def _form(lang, path, filters):
    t = lambda en, de: tr(lang, en, de)
    excluded = {*FIELDS, "q"}
    hidden = "".join(f'<input type="hidden" name="{escape(key)}" value="{escape(value)}">'
                     for key, value in filters.items() if key not in excluded or key == "geo_place")

    def field(key, text, *, hint="", length=250, attributes=""):
        placeholder = f' placeholder="{escape(hint)}"' if hint else ""
        return (f'<label>{text}<input name="{key}" value="{escape(filters.get(key, ""))}" maxlength="{length}"'
                f'{placeholder}{attributes}></label>')

    def select(key, label, choices):
        options = "".join(f'<option value="{escape(value)}"{" selected" if filters.get(key, "") == value else ""}>'
                          f'{escape(text)}</option>' for value, text in choices)
        return f'<label>{label}<select name="{key}">{options}</select></label>'

    role_options = [
        ("", t("All four roles", "Alle vier Rollen")),
        *((code, t(*role[:2])) for code, role in ROLES.items()),
        ("3.,3.1.", t("Both activity roles", "Beide Wirkungsortrollen")),
    ]
    role_value = filters.get("geo_role", "")
    if role_value not in dict(role_options):
        role_options.append((role_value, " / ".join(t(*ROLES[code][:2]) for code in role_value.split(","))))
    id_attributes = ' autocapitalize="none" spellcheck="false"'
    periods_open = " open" if any(key in filters for key in PERIODS) else ""
    teaching_open = " open" if "teacher" in filters else ""
    periods_title = t("Compare periods", "Zeiträume vergleichen")
    teaching_title = t("Follow teaching links", "Ausbildungswege verfolgen")
    return (
        f'<form action="{escape(path)}" class="geography-form" method="get" aria-labelledby="geography-filter-title">{hidden}'
        f'<h2 id="geography-filter-title">{t("Map filters", "Kartenfilter")}</h2>'
        '<fieldset class="geography-fields">'
        f'<legend class="visually-hidden">{t("People and places", "Personen und Orte")}</legend>'
        + field("q", t("Search terms", "Suchbegriffe"), length=200, attributes=' type="search"')
        + field("person", t("Original person ID", "Originalkennung der Person"), attributes=id_attributes)
        + select("geo_role", t("Place role", "Ortsrolle"), role_options)
        + select("binding", t("Place identification", "Ortszuordnung"), [
            ("all", t("Include name matches", "Mit Namensabgleich")),
            ("linked", t("Linked places only", "Nur verknüpfte Orte")),
        ])
        + select("region", t("Map extent", "Kartenausschnitt"), [
            ("", t("All places", "Alle Orte")),
            *((key, t(*values[1:])) for key, values in REGIONS.items()),
        ])
        + '</fieldset>'
        f'<details class="geography-filter-group" id="geography-periods"{periods_open}><summary>{periods_title}</summary>'
        '<p class="meta">' + t("Enter years as a range, for example 1840-1870.",
                              "Geben Sie den Jahresbereich mit einem Bindestrich ein, zum Beispiel 1840-1870.") + '</p>'
        f'<fieldset class="geography-fields"><legend class="visually-hidden">{periods_title}</legend>'
        + field("period_a", t("First period", "Erster Zeitraum"), hint="1840-1870", length=9)
        + field("period_b", t("Second period", "Zweiter Zeitraum"), hint="1900-1930", length=9)
        + field("period_c", t("Third period", "Dritter Zeitraum"), length=9)
        + '</fieldset></details>'
        f'<details class="geography-filter-group" id="geography-teaching"{teaching_open}><summary>{teaching_title}</summary>'
        '<p class="meta">' + t("Start from a teacher’s original ID. By default, the search follows three generations.",
                              "Geben Sie die Originalkennung einer Lehrperson ein. Standardmäßig umfasst die Suche drei Generationen.") + '</p>'
        f'<fieldset class="geography-fields"><legend class="visually-hidden">{teaching_title}</legend>'
        + field("teacher", t("Teacher’s original ID", "Originalkennung der Lehrperson"), hint="h3098", attributes=id_attributes)
        + field("depth", t("Maximum generations", "Höchstzahl der Generationen"), length=2, attributes=' inputmode="numeric"')
        + field("generation", t("Generation to show", "Anzuzeigende Generation"), length=2, attributes=' inputmode="numeric"')
        + '</fieldset></details>'
        '<div class="geography-actions"><button type="submit">' + t("Apply filters", "Filter anwenden") + '</button>'
        + link(path, t("Reset", "Zurücksetzen")) + '</div></form>'
    )


def _points(rows, path, filters, lang, selector):
    points = {}
    role_people = defaultdict(set)
    for row in rows:
        point, ident = row["coordinate"], row["place"]
        if point is None:
            continue
        place = points.setdefault(ident, {"id": ident, "label": point["label"], "lat": point["lat"], "lon": point["lon"],
                                           "href": edition_path(selector, "/" + lang + "/id/" + part(ident)),
                                           "results": page_link(path, filters, geo_place=ident), "roles": {}})
        role_people[ident, row["role"]].add(row["person"])
        place["roles"][row["role"]] = len(role_people[ident, row["role"]])
    for point in points.values():
        point["note"] = " · ".join(f"{tr(lang, *ROLES[code][:2])} {point['roles'][code]}" for code in ROLES if code in point["roles"])
        point["segments"] = [{"count": point["roles"][code], "color": ROLES[code][2]}
                             for code in ROLES if code in point["roles"]]
    return sorted(points.values(), key=lambda point: (folded(point["label"]), point["id"]))


def _table(lang, selector, path, filters, observations, categories):
    t = lambda en, de: tr(lang, en, de)
    how = {"place_retrieval": t("Linked in the July retrieval", "Im Juli-Abruf verknüpft"),
           "unique_label": t("Matched by unique catalogue label", "Über eindeutige Katalogbezeichnung zugeordnet"),
           "unmatched_label": t("Unresolved place wording", "Ortsangabe ohne Zuordnung")}
    parts = []
    date_labels = {"birth": t("birth", "Geburt"), "death": t("death", "Tod"),
                   "first_mention": t("first mention", "erste Erwähnung"), "last_mention": t("last mention", "letzte Erwähnung")}
    for row in observations:
        person = link(edition_path(selector, "/" + lang + "/id/" + part(row["person"])), row["label"])
        place = escape(row["source_label"])
        if row["place"]:
            place = link(edition_path(selector, "/" + lang + "/id/" + part(row["place"])), row["source_label"])
        pivot = link(page_link(path, {key: val for key, val in filters.items() if key != "geo_place"}, person=row["person"]),
                     t("Show places", "Orte anzeigen"))
        refs = list(row["evidence"])
        if row["coordinate"]:
            refs.extend(row["coordinate"]["evidence"])
        if row["lineage"]:
            refs.extend(ref for parent in row["lineage"]["parents"] for ref in parent["evidence"])
        refs.extend(ref for date in row["date_evidence"] for ref in date["evidence"])
        links = evidence_links(lang, {"evidence": [re.sub(r"^/version/[^/]+(?=/)", "", ref)
                                                  for ref in dict.fromkeys(refs)]}, categories)
        sources = pin_html(links, selector)
        desc = how[row["binding"]]
        if row["lineage"]:
            desc += f" · {t('Generation', 'Generation')} {row['lineage']['generation']}"
        dating = " · ".join(f'{date_labels[date["kind"]]} {date["wording"]}'
                            for date in row["date_evidence"] if date.get("wording"))
        dating = "<small>" + escape(dating) + "</small>" if dating else ""
        parts.append(f"<tr><td>{person}<small>{pivot}</small></td><td>{place}</td>"
                     f"<td>{t(*ROLES[row['role']][:2])}{dating}</td><td>{desc}{sources}</td></tr>")
    headers = "".join(f'<th scope="col">{value}</th>' for value in
                      (t("Person", "Person"), t("Place", "Ort"), t("Place role", "Ortsrolle"), t("Evidence", "Nachweise")))
    return ('<div class="activity-table" tabindex="0"><table><thead><tr>' + headers + '</tr></thead><tbody>'
            + "".join(parts) + "</tbody></table></div>")


def page(lang, cat, edition, params, *, sampling_ids=()):
    t = lambda en, de: tr(lang, en, de)
    selector = edition.selector
    path = edition_path(selector, "/" + lang + PAGE)
    filters = normalize(params)
    links = [
        link(page_link(path, {"teacher": "h3098", "geo_role": "3.,3.1."}),
             t("Prague School · teaching links", "Prager Schule · Ausbildungswege")),
        link(page_link(path, {"concept": TUBA, "geo_role": "3.", "region": "bavaria", "period_a": "1840-1870",
                              "period_b": "1875-1900", "period_c": "1900-1930"}),
             t("Tuba players · compare three periods", "Tuba · Vergleich dreier Zeiträume")),
    ]
    search = edition_path(selector, "/" + lang + "/search")
    search = page_link(search, {key: value for key, value in filters.items() if key not in FIELDS})
    intro = ('<div class="geography"><div class="geography-intro"><p class="crumb">'
             + link(search, t("Edit catalogue filters", "Filter für den Datenbestand ändern"))
             + f'</p><h1>{title(lang)}</h1><p>'
             + t("Compare documented places across a selection of people.",
                 "Vergleichen Sie die überlieferten Ortsbezüge ausgewählter Personen.")
             + '</p></div><nav class="geography-examples" aria-label="' + t("Examples", "Beispiele") + '">'
             + f'<span>{t("Examples", "Beispiele")}</span>{"".join(links)}</nav>'
             + _form(lang, path, filters))
    try:
        data = result(cat, edition, params, sampling_ids=sampling_ids)
    except TooLarge:
        return intro + f'<p class="notice">{t("Narrow the selection to 6,000 people or fewer.", "Grenzen Sie die Auswahl auf höchstens 6.000 Personen ein.")}</p></div>'
    root = (f'<p class="meta"><strong>{escape(data["teacher_label"])}</strong> · '
            f'{t("Shortest documented teaching paths", "Kürzeste belegte Ausbildungswege")}</p>') if data["teacher_label"] else ""
    direct = edition_path(selector, PATH)
    downloads = (link(page_link(direct, filters, format="csv"), t("Download CSV", "CSV herunterladen"))
                 + link(page_link(direct, filters), t("Open JSON", "JSON öffnen")))
    method = t("A period qualifies the person's documented dates. An activity place may itself be undated. A name match is a proposed location based on a unique catalogue label. The map counts people per place and role.",
               "Der Zeitraum bezieht sich auf die überlieferten Datierungen der Person. Ein Wirkungsort kann undatiert sein. Ein Namensabgleich ordnet den Ortswortlaut anhand einer eindeutigen Katalogbezeichnung zu. Die Karte zählt Personen je Ort und Ortsrolle.")
    legend = "".join(f'<li><span data-role="{code}">{t(*role[:2])}</span></li>' for code, role in ROLES.items())
    sets = [(group, _points(group["items"], path, filters, lang, selector)) for group in data["groups"]]
    reference = [[p["lat"], p["lon"]] for _, points in sets for p in points]
    if region := filters.get("region"):
        west, south, east, north = REGIONS[region][0]
        reference = [[south, west], [north, east]]
        omissions = data["region_exclusions"]
        method += " " + t(f"The map omits {omissions['outside']} observations outside the extent and {omissions['unlocated']} without coordinates.",
                          f"{omissions['outside']} Ortsangaben liegen außerhalb des Ausschnitts. Für {omissions['unlocated']} weitere fehlen Koordinaten.")
    extent = escape(json.dumps(reference, separators=(",", ":")))
    panels = []
    cursor = integer(params, "cursor", 0, 0, 500000)
    active = params.get("panel", sets[0][0]["key"])
    if active not in {group["key"] for group, _ in sets}:
        active = sets[0][0]["key"]
    for group, points in sets:
        key, counts = group["key"], group["counts"]
        name = group["period"] or t("All periods", "Alle Zeiträume")
        show = cursor if key == active else 0
        status = t(f'{counts["mapped_observations"]:,} of {counts["observations"]:,} observations on the map',
                   f'{counts["mapped_observations"]:,} von {counts["observations"]:,} Ortsangaben auf der Karte'.replace(",", "."))
        subset = group["items"][show:show + PAGE_SIZE]
        if points:
            payload = escape(json.dumps(points, ensure_ascii=False, separators=(",", ":")))
            geo = (f'<details open lang="{lang}" data-place-map="{payload}" data-map-extent="{extent}" '
                   f'data-map-label="{escape(status)}"><summary>{t("Map and place selection", "Karte und Ortsauswahl")}</summary>'
                   '<div data-map-render></div></details>')
        else:
            geo = ""
        data_table = (_table(lang, selector, path, filters, subset, cat.evidence_categories)
                      if subset else f'<p>{t("No observations match.", "Keine passenden Beobachtungen.")}</p>')
        navigation = pager(lang, path, {**filters, "panel": key}, show, PAGE_SIZE, show + PAGE_SIZE < len(group["items"]))
        panels.append(f'<section class="geo-panel"><h3>{escape(name)}</h3><p class="meta">{status}</p>{geo}{data_table}{navigation}</section>')
    count = f'{data["selected_people"]:,}'
    if lang == "de":
        count = count.replace(",", ".")
    selected = (t("person selected", "ausgewählte Person") if data["selected_people"] == 1
                else t("people selected", "ausgewählte Personen"))
    return (intro + '<section class="geography-results" aria-labelledby="geography-results-title">'
            + '<div class="geography-results-heading"><div>'
            + f'<h2 id="geography-results-title">{t("Map and documented places", "Karte und belegte Orte")}</h2>'
            + f'<p class="meta"><strong>{count}</strong> {selected}</p>' + root + '</div>'
            + f'<div class="geography-actions geography-exports">{downloads}</div></div>'
            + f'<p class="meta">{method}</p><ul class="geo-legend">{legend}</ul>'
            + f'<div class="geo-panels">{"".join(panels)}</div></section></div>')
