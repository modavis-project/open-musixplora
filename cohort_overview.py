"""Compare published biographical evidence within an edition-pinned selection."""

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from datetime import date
from html import escape
import json
import re

from activity_selection import profile_section
from catalogue import decoded, integer, opened, page_link, part, search_filters
from editions import data_cache, edition_path, pin_html, pin_url, vocabulary_module
import snapshot_access as places
from views import evidence_links, link, pager, tr


PATH = "/search/cohort"
API_PATH = "/api/v1/cohort-overview"
COHORT_LIMIT = 12_000
PAGE_SIZE = 24
DIMENSIONS = {
    "music_occupation": ("Musical occupations", "Musikberufe"),
    "other_occupation": ("Other occupations", "Weitere Berufe"),
    "sector": ("Areas of work", "Sparten"),
    "sex_classification": ("Sex as recorded", "Geschlechtsangabe in der Quelle"),
    "confession": ("Denominations as recorded", "Konfessionsangabe in der Quelle"),
    "institution": ("Institutional affiliations", "Institutionelle Zugehörigkeiten"),
}
DATES = {
    "birth": ("Birth", "Geburt"),
    "death": ("Death", "Tod"),
    "first_mention": ("First attestation", "Erste Erwähnung"),
    "last_mention": ("Last attestation", "Letzte Erwähnung"),
}
SPANS = {"lifetime": ("birth", "death"), "documented_activity": ("first_mention", "last_mention")}
AFFILIATIONS = {"15", "31", "32", "33"}
ANNIVERSARY_EVENTS = {"birth": ("Births", "Geburten"), "death": ("Deaths", "Sterbefälle")}
COHORT_FILTERS = ("institution", "group", "value", "anniversary", "anniversary_event")


def title(lang):
    return tr(lang, "Biographical overview", "Biografischer Überblick")


def address(lang, edition, filters=None):
    return page_link(edition_path(edition.selector, "/" + lang + PATH), filters or {})


def search_link(lang, edition, filters):
    if filters.get("type") not in (None, "", "Person"):
        return ""
    return link(address(lang, edition, filters), title(lang))


def _filters(params):
    if params.get("type") not in (None, "", "Person"):
        raise ValueError("Biographical overviews require the Person record type")
    query = search_filters({**params, "type": "Person"})
    for key in ("institution", "group", "value"):
        value = params.get(key)
        if value:
            if not isinstance(value, str) or len(value) > 250 or any(ord(c) < 32 for c in value):
                raise ValueError("Invalid biographical grouping")
            query[key] = value
    if bool(query.get("group")) != bool(query.get("value")) or query.get("group", "sector") not in DIMENSIONS:
        raise ValueError("Supply a valid group and a value")
    day, event = params.get("anniversary", ""), params.get("anniversary_event", "")
    if day:
        if not isinstance(day, str) or not re.fullmatch(r"[0-9]{2}-[0-9]{2}", day) or not _date("2000-" + day):
            raise ValueError("Supply a valid month and day as MM-DD")
        query["anniversary"] = day
    if event:
        if not day or event not in ANNIVERSARY_EVENTS:
            raise ValueError("Supply a valid anniversary event and month-day")
        query["anniversary_event"] = event
    return query


def _affiliation(row, organization):
    term = row.get("controlled_term") or {}
    if row.get("type") != "relationship" or term.get("scheme") != "musixplora:relationship-type":
        return None
    if str(term.get("code", "")) not in AFFILIATIONS:
        return None
    left, right = row.get("subject") or {}, row.get("object") or {}
    person = right if left.get("id") == organization else left if right.get("id") == organization else {}
    return person.get("id") if person.get("type") == "Person" and person.get("url") else None


@data_cache("public_data", size=3)
def _affiliation_index(cat, fingerprint):
    institutions = {}
    for_person = defaultdict(set)
    with opened(cat.db) as db:
        for key, label, blob in db.execute(
            "SELECT e.id,e.label,i.body FROM entities e JOIN items i ON e.id=i.entity_id "
            "WHERE e.type='Organization' AND i.kind='relationships' ORDER BY e.id,i.seq"
        ):
            row = decoded(blob)
            if person := _affiliation(row, key):
                institutions[key] = label
                for_person[person].add(key)
    return institutions, for_person


def _institution(cat, identifier):
    if not identifier:
        return None, {}
    institution = cat.entity(identifier)
    if institution.get("type") != "Organization":
        raise KeyError(identifier)
    with opened(cat.db) as db:
        rows = db.execute(
            "SELECT body FROM items WHERE entity_id=? AND kind='relationships' ORDER BY seq",
            (identifier,),
        )
        evidence = defaultdict(set)
        for (blob,) in rows:
            row = decoded(blob)
            if member := _affiliation(row, identifier):
                evidence[member].update(row.get("evidence", ()))
    return {"id": identifier, "label": institution["label"]}, evidence


def _profile_rows(db, ids):
    packed = json.dumps(ids, ensure_ascii=False)
    for identifier, blob in db.execute(
        "SELECT id,profile FROM entities WHERE type='Person' AND id IN (SELECT value FROM json_each(?))",
        (packed,),
    ):
        yield identifier, decoded(blob)


def _current_dates(db, identifier, profile):
    return [
        {key: row[key] for key in ("type", "precision", "source_value", "source_role", "source_qualifier",
                                  "value", "earliest", "latest", "evidence")
         if key in row}
        for row in profile_section(db, identifier, profile, "dates")
        if row.get("type") in DATES
    ]


def _date(value):
    if isinstance(value, str) and len(value) == 10:
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None


def _exact_anniversary(row):
    value = row.get("value")
    if (row.get("precision") == "day" and not row.get("source_qualifier")
            and row.get("earliest") == value == row.get("latest") and _date(value)):
        return value


@data_cache("public_data", size=2)
def _anniversary_index(cat, fingerprint):
    index = defaultdict(set)
    with opened(cat.db) as db:
        for identifier, blob in db.execute("SELECT id,profile FROM entities WHERE type='Person'"):
            claims = defaultdict(set)
            for row in profile_section(db, identifier, decoded(blob), "dates"):
                if row.get("type") in ANNIVERSARY_EVENTS:
                    claims[row["type"]].add(_exact_anniversary(row))
            for event, dates in claims.items():
                if len(dates) == 1 and (day := next(iter(dates))):
                    index[day[5:], event].add(identifier)
    return index


def _span(rows, first, last):
    starts = {(_date(row.get("earliest")), _date(row.get("latest"))) for row in rows if row["type"] == first}
    ends = {(_date(row.get("earliest")), _date(row.get("latest"))) for row in rows if row["type"] == last}
    if len(starts) != 1 or len(ends) != 1:
        return None
    start, end = starts.pop(), ends.pop()
    if None in start + end or not start[0] <= start[1] <= end[0] <= end[1]:
        return None
    return {"start": [point.isoformat() for point in start], "end": [point.isoformat() for point in end]}


def _values(db, identifier, profile, institution_labels, affiliations, vocab, registered_labels):
    simultaneous = defaultdict(dict)
    for row in profile_section(db, identifier, profile, "classifications"):
        field = row.get("type")
        if field not in DIMENSIONS or field == "institution":
            continue
        enriched = vocab.enrich(dict(row))
        concept = enriched.get("controlled_term") or {}
        label = row.get("value") or concept.get("source_label") or row.get("label") or row.get("code")
        if label:
            key = concept.get("id") or str(label)
            labels = registered_labels.get(key) or concept.get("labels") or {}
            simultaneous[field][key] = {lang: labels.get(lang) or str(label) for lang in ("en", "de")}
    for institution in affiliations.get(identifier, ()):
        label = institution_labels[institution]
        simultaneous["institution"][institution] = {"en": label, "de": label}
    return simultaneous


def _search(cat, query, sampling_ids, members):
    filters = {key: val for key, val in query.items() if key not in COHORT_FILTERS}
    hits, more = places.search_people(cat, filters, COHORT_LIMIT, sampling_ids=sampling_ids, record_ids=members)
    if members is not None:
        return hits, more, None if more else len(hits)
    if more:
        _, _, summary = places.search(cat, filters, 0, 1, grouped=True, metrics=True, sampling_ids=sampling_ids)
        return hits, True, summary["total"]
    return hits, False, len(hits)


@data_cache("public_data", size=4)
def _overview(cat, fingerprint, filters, sampling_ids):
    query = dict(filters)
    institution, affiliations_by_member = _institution(cat, query.get("institution"))
    members = set(affiliations_by_member) if institution else None
    if day := query.get("anniversary"):
        index = _anniversary_index(cat, fingerprint)
        events = [query["anniversary_event"]] if "anniversary_event" in query else ANNIVERSARY_EVENTS
        matches = set().union(*(index.get((day, event), ()) for event in events))
        members = matches if members is None else members & matches
    candidates, exceeds, total = _search(cat, query, sampling_ids, members)
    if exceeds:
        return institution, total, True, [], None, None, None, {}
    institution_labels, affiliations = _affiliation_index(cat, fingerprint) if candidates else ({}, {})
    vocab = vocabulary_module()
    registered_labels = {concept["id"]: concept["labels"] for concept in vocab.list_concepts()}
    counters = {scheme: Counter() for scheme in DIMENSIONS}
    descriptions = defaultdict(dict)
    coverage = dict.fromkeys(("dates", "lifetime", "documented_activity"), 0)
    boundaries = {kind: ([], []) for kind in SPANS}
    earliest, latest, accepted = None, None, set()
    choice, value = query.get("group"), query.get("value")
    with opened(cat.db) as db:
        for ident, profile in _profile_rows(db, [row["id"] for row in candidates]):
            values = _values(db, ident, profile, institution_labels, affiliations, vocab, registered_labels)
            if choice and value not in values.get(choice, {}):
                continue
            accepted.add(ident)
            for scheme, terms in values.items():
                counters[scheme].update(terms.keys())
                descriptions[scheme].update(terms)
            dates = _current_dates(db, ident, profile)
            years = [point.year for row in dates for key in ("earliest", "latest") if (point := _date(row.get(key)))]
            if years:
                coverage["dates"] += 1
                earliest = min(earliest, min(years)) if earliest is not None else min(years)
                latest = max(latest, max(years)) if latest is not None else max(years)
            for kind, (first, last) in SPANS.items():
                if span := _span(dates, first, last):
                    boundaries[kind][0].append(int(span["start"][0][:4]))
                    boundaries[kind][1].append(int(span["end"][1][:4]))
                    coverage[kind] += 1
    rows = [row for row in candidates if row["id"] in accepted or (not choice and row["record_status"] == "snapshot_reference")]
    groups = {
        scheme: [
            {"value": key, "labels": descriptions[scheme][key], "count": count}
            for key, count in sorted(counter.items(), key=lambda pair: (-pair[1], pair[0]))[:12]
        ]
        for scheme, counter in counters.items()
    }
    for starts, ends in boundaries.values():
        starts.sort()
        ends.sort()
    extent = [earliest, latest] if earliest else None
    return institution, len(rows), False, rows, groups, coverage, extent, boundaries


def _periods(extent, boundaries):
    if not extent or not boundaries:
        return []
    first, last = extent
    step = next(size for size in (1, 2, 5, 10, 20, 25, 50, 100, 200, 500, 1_000, 2_000)
                if last // size - first // size < 10)
    rows = []
    for period in range(first // step * step, last + 1, step):
        start, end = max(period, first), min(period + step - 1, last)
        rows.append({"from": start, "to": end, **{
            kind: bisect_right(starts, end) - bisect_left(ends, start)
            for kind, (starts, ends) in boundaries.items()
        }})
    return rows


def _result(cat, edition, filters, offset, limit, sampling_ids, period_extent=None):
    selector = edition.selector
    institution, total, exceeds, rows, groups, coverage, extent, boundaries = _overview(
        cat, edition.id, tuple(sorted(filters.items())), tuple(sorted(sampling_ids)),
    )
    with opened(cat.db) as db:
        current = rows[offset:offset + limit]
        by_id = dict(_profile_rows(db, [row["id"] for row in current]))
        institution, member_evidence = _institution(cat, institution["id"]) if institution else (None, {})
        items = []
        for item in current:
            identifier = item["id"]
            dates = _current_dates(db, identifier, by_id[identifier]) if identifier in by_id else []
            spans = {kind: _span(dates, first, last) for kind, (first, last) in SPANS.items()}
            dates = [{**row, "evidence": [pin_url(url, selector) for url in row.get("evidence") or []]} for row in dates]
            items.append({
                **item, "url": edition_path(selector, "/id/" + part(identifier)),
                "dates": dates, "spans": spans,
                "affiliation_evidence": [pin_url(url, selector) for url in sorted(member_evidence.get(identifier, ()))],
            })
    return {
        "schema": "openMusiXplora-biographical-overview/1",
        "data_edition": edition.id,
        "selection": filters, "institution": institution,
        "total": total, "exceeds_limit": exceeds, "cohort_limit": COHORT_LIMIT,
        "groups": groups, "coverage": coverage, "year_extent": extent, "items": items,
        "periods": _periods(period_extent or extent, boundaries),
        "cursor": offset, "limit": limit,
    }


def result(cat, edition, params, *, sampling_ids=()):
    filters = _filters(params)
    offset = integer(params, "cursor", 0, 0, COHORT_LIMIT)
    limit = integer(params, "limit", PAGE_SIZE, 1, 80)
    selection = _result(cat, edition, filters, offset, limit, sampling_ids)
    compare = {key: params[key] for key in ("compare_group", "compare_a", "compare_b") if params.get(key)}
    if compare:
        if (len(compare) != 3 or compare["compare_group"] not in DIMENSIONS
                or compare["compare_a"] == compare["compare_b"] or "group" in filters):
            raise ValueError("Choose two distinct values from the same cohort category")
        cohorts = []
        group = compare["compare_group"]
        for key in ("compare_a", "compare_b"):
            value = compare[key]
            scoped = _filters({**filters, "group": group, "value": value})
            info = _result(cat, edition, scoped, offset, limit, sampling_ids, selection["year_extent"])
            labels = next((row["labels"] for row in (info["groups"] or {}).get(group, [])
                          if row["value"] == value), {"en": value, "de": value})
            cohorts.append({**{field: info[field] for field in ("items", "total", "coverage", "periods")}, "labels": labels})
        left, right = cohorts
        selection["selection"].update(compare)
        selection["comparison"] = {"group": group, "cohorts": [left, right]}
    selection["next"] = page_link(edition_path(edition.selector, API_PATH), selection["selection"],
                                  cursor=offset + limit, limit=limit) if _more(selection) else None
    return selection


def _more(data):
    total = max(part["total"] or 0 for part in data.get("comparison", {}).get("cohorts", [data]))
    return total > data["cursor"] + data["limit"]


def _count(lang, value):
    label = f"{value:,}"
    return label.replace(",", ".") if lang == "de" else label


def _history_record(lang, selector, item, categories, institution):
    url = edition_path(selector, "/" + lang + "/id/" + part(item["id"]))
    out = '<tr><th scope="row">' + link(url, item["label"]) + "</th>"
    for kind, labels in DATES.items():
        claims = []
        for row in item["dates"]:
            if row["type"] != kind:
                continue
            value = row.get("source_value") or row.get("value") or tr(lang, "Date recorded", "Datierung vorhanden")
            qualifier = row.get("source_qualifier")
            claims.append(escape(f"{value} ({qualifier})" if qualifier else str(value))
                          + _evidence(lang, selector, row["evidence"], categories))
        out += '<td data-kind="' + kind + '" aria-label="' + escape(tr(lang, *labels)) + '">' + (
            "<ul><li>" + "</li><li>".join(claims) + "</li></ul>" if claims else "—"
        ) + "</td>"
    if institution:
        out += "<td>" + (_evidence(lang, selector, item["affiliation_evidence"], categories) or "—") + "</td>"
    return out + "</tr>"


def _evidence(lang, selector, refs, categories):
    source = [url.removeprefix("/version/" + selector) for url in refs]
    return pin_html(evidence_links(lang, {"evidence": source}, categories), selector)


def _groups(lang, data, target, filters):
    base = {key: value for key, value in filters.items() if not key.startswith("compare_")}
    sections = []
    for kind, labels in DIMENSIONS.items():
        if not (rows := data["groups"][kind]):
            continue
        out = []
        for row in rows:
            ref = page_link(target, base, group=kind, value=row["value"])
            number = _count(lang, row["count"])
            out.append("<li>" + link(ref, row["labels"][lang]) +
                       f'<meter value="{row["count"]}" max="{data["total"]}" aria-label="{number}"></meter>'
                       f'<span>{number}</span></li>')
        comparison = _compare_form(lang, target, base, kind, rows) if len(rows) > 1 and "group" not in base else ""
        sections.append("<section><h3>" + tr(lang, *labels) + "</h3><ol>" + "".join(out) + "</ol>" +
                        comparison + "</section>")
    return '<div class="cohort-groups">' + "".join(sections) + "</div>" if sections else ""


def _period_table(lang, periods, maximum):
    t = lambda en, de: tr(lang, en, de)
    lines = []
    for row in periods:
        start, end = row["from"], row["to"]
        period = str(start) if start == end else f"{start}–{end}"
        cells = []
        for kind in SPANS:
            count = row[kind]
            cells.append(f'<td class="{kind}"><meter aria-hidden="true" value="{count}" max="{maximum}"></meter>'
                         f'<span>{_count(lang, count)}</span></td>')
        lines.append(f'<tr><th scope="row">{period}</th>' + "".join(cells) + "</tr>")
    return ('<table class="cohort-periods"><thead><tr><th scope="col">' + t("Period", "Zeitraum") +
            '</th><th scope="col">' + t("Lifetime", "Lebensspanne") + '</th><th scope="col">' +
            t("Between attestations", "Zwischen Erwähnungen") + '</th></tr></thead><tbody>' +
            "".join(lines) + '</tbody></table>')


def _period_panel(lang, partitions):
    t = lambda en, de: tr(lang, en, de)
    maximum = max((row[kind] for _, cohort in partitions for row in cohort["periods"] for kind in SPANS), default=0)
    if not maximum:
        return ""
    charts = []
    for label, cohort in partitions:
        heading = f"<h3>{escape(label)}</h3>" if label else ""
        charts.append("<div>" + heading + _period_table(lang, cohort["periods"], maximum) + "</div>")
    return ('<details class="cohort-distributions" open><summary>' +
            t("Possible overlap by period", "Mögliche zeitliche Überschneidung") + "</summary><p>" + t(
                "Counts cover the whole selection. A person counts once per period if two usable endpoints allow an overlap. A person can count in several periods.",
                "Die Zahlen beziehen sich auf die gesamte Auswahl. Eine Person zählt pro Zeitraum einmal, wenn zwei auswertbare Datierungsgrenzen eine Überschneidung zulassen. Eine Person kann in mehreren Zeiträumen zählen.",
            ) + '</p><div class="cohort-period-grid">' + "".join(charts) + "</div></details>")


def _anniversary_form(lang, target, filters):
    t = lambda en, de: tr(lang, en, de)
    inherited = {key: value for key, value in filters.items() if key not in ("anniversary", "anniversary_event")}
    hidden = "".join(f'<input type="hidden" name="{escape(key)}" value="{escape(value)}">'
                     for key, value in inherited.items())
    day = filters.get("anniversary", "")
    reset = link(page_link(target, inherited), t("Clear anniversary", "Jahrestagsfilter zurücksetzen")) if day else ""
    options = {"": ("Births and deaths", "Geburten und Sterbefälle"), **ANNIVERSARY_EVENTS}
    event = filters.get("anniversary_event", "")
    labels = "".join(f'<option value="{kind}"{" selected" if kind == event else ""}>{tr(lang, *labels)}</option>'
                     for kind, labels in options.items())
    return ('<details class="cohort-distributions cohort-anniversary"' + (' open' if day else '') + '><summary>' +
            t("Find anniversaries", "Jahrestage finden") + '</summary><p id="cohort-anniversary-help">' + t(
                "Enter a month and day, such as 03-17. The search uses exact published birth and death dates.",
                "Geben Sie Monat und Tag ein, etwa 03-17. Die Suche berücksichtigt veröffentlichte Geburts- und Sterbedaten, die taggenau vorliegen.",
            ) + f'</p><form action="{escape(target)}">' + hidden + '<label>' + t("Month and day", "Monat und Tag") +
            f'<input name="anniversary" value="{escape(day)}" required pattern="[0-9]{{2}}-[0-9]{{2}}" '
            'placeholder="03-17" autocomplete="off" aria-describedby="cohort-anniversary-help"></label><label>' +
            t("Event", "Ereignis") + '<select name="anniversary_event">' + labels + '</select></label>' +
            '<button type="submit">' + t("Find dates", "Daten finden") + '</button>' + reset + '</form></details>')


def _compare_form(lang, target, filters, kind, rows):
    t = lambda en, de: tr(lang, en, de)
    hidden = "".join(f'<input type="hidden" name="{escape(key)}" value="{escape(value)}">'
                     for key, value in {**filters, "compare_group": kind}.items())
    selects = []
    for index, (key, label) in enumerate((("compare_a", t("First group", "Erste Gruppe")),
                                         ("compare_b", t("Second group", "Zweite Gruppe")))):
        options = []
        for position, row in enumerate(rows):
            selected = " selected" if position == index else ""
            options.append(f'<option value="{escape(row["value"])}"{selected}>{escape(row["labels"][lang])}</option>')
        selects.append(f'<label>{label}<select name="{key}">' + "".join(options) + "</select></label>")
    return ('<details class="cohort-compare"><summary>' + t("Compare two groups", "Zwei Gruppen vergleichen") +
            f'</summary><form action="{escape(target)}">{hidden}' + "".join(selects) +
            '<button type="submit">' + t("Compare", "Vergleichen") + "</button></form></details>")


def _chart_and_table(lang, edition, data, items, cat):
    t = lambda en, de: tr(lang, en, de)
    if not items:
        return "<p>" + t("No people on this page.", "Keine Personen auf dieser Seite.") + "</p>"
    selector = edition.selector
    chart = {
        "extent": data["year_extent"], "items": [
            {"label": row["label"], "spans": row["spans"], "dates": row["dates"],
             "url": edition_path(selector, "/" + lang + "/id/" + part(row["id"]))}
            for row in items
        ],
    }
    payload = escape(json.dumps(chart, ensure_ascii=False, separators=(",", ":")), quote=True)
    headings = [t("Person", "Person"), *(tr(lang, *labels) for labels in DATES.values())]
    if data["institution"]:
        headings.append(t("Affiliation evidence", "Nachweis der Zugehörigkeit"))
    categories = cat.evidence_categories
    return (f'<div data-cohort-timeline="{payload}" hidden></div>'
            '<div class="cohort-table-wrap" tabindex="0" role="region" aria-label="' +
            t("Dated evidence by person", "Datierungen nach Personen") + '"><table class="cohort-table"><thead><tr>' +
            "".join(f'<th scope="col">{label}</th>' for label in headings) + "</tr></thead><tbody>" +
            "".join(_history_record(lang, selector, row, categories, data["institution"]) for row in items) +
            "</tbody></table></div>")


def page(lang, cat, edition, params, *, sampling_ids=()):
    t = lambda en, de: tr(lang, en, de)
    data = result(cat, edition, params, sampling_ids=sampling_ids)
    filters = data["selection"]
    selector = edition.selector
    target = edition_path(selector, "/" + lang + PATH)
    search = edition_path(selector, "/" + lang + "/search")
    target_json = page_link(edition_path(selector, API_PATH), filters, cursor=data["cursor"], limit=data["limit"])
    institution = data["institution"]
    out = ['<link rel="stylesheet" href="/web/cohort-overview.css">',
           '<section class="cohort-overview"><h1>' + title(lang) + "</h1>"]
    if institution:
        out.append('<p class="cohort-institution">' + link(
            edition_path(selector, "/" + lang + "/id/" + part(institution["id"])), institution["label"]) + "</p>")
        out.append("<p>" + t(
            "People with a recorded personnel, teaching, study or office relationship to this institution. The dates below describe their biographies.",
            "Personen mit einer belegten Personal-, Lehr-, Studien- oder Amtsbeziehung zu dieser Institution. Die Datierungen beziehen sich auf ihre Biografien.",
        ) + "</p>")
    catalogue_filters = {key: val for key, val in filters.items() if key not in COHORT_FILTERS
                         and not key.startswith("compare_")}
    tools = [link(page_link(search, catalogue_filters), t("Change catalogue filters", "Suchfilter ändern")),
             link(target_json, t("View selection as JSON", "Auswahl als JSON ansehen"))]
    if filters.get("group"):
        tools.append(link(page_link(target, filters, group=None, value=None), t("Clear group filter", "Gruppenfilter zurücksetzen")))
    if data.get("comparison"):
        tools.append(link(page_link(target, filters, compare_group=None, compare_a=None, compare_b=None),
                          t("Clear comparison", "Vergleich zurücksetzen")))
    out.append('<p class="cohort-actions">' + " · ".join(tools) + "</p>")
    out.append(_anniversary_form(lang, target, filters))
    if data["exceeds_limit"]:
        total = f"{_count(lang, data['total'])} · " if data["total"] is not None else ""
        out.append('<p class="notice">' + total + t(
            f"Narrow the selection to {_count(lang, COHORT_LIMIT)} people to compare classifications and dates.",
            f"Grenzen Sie die Auswahl auf höchstens {_count(lang, COHORT_LIMIT)} Personen ein, um Klassifikationen und Datierungen zu vergleichen.",
        ) + "</p>")
        examples = (
            ({"concept": "/vocab/music-occupation/02.01.09."}, t("Tuba players", "Tubistinnen und Tubisten")),
            ({"concept": "/vocab/music-occupation/02.03.04."}, t("Double bass players", "Kontrabassistinnen und Kontrabassisten")),
            ({"institution": "3020001"}, "Bayerische Staatsoper"),
        )
        out.append("<p>" + " · ".join(link(page_link(target, query), label) for query, label in examples) + "</p></section>")
        return "".join(out)
    total = _count(lang, data["total"])
    summary = data["coverage"] or {}
    out.append('<dl class="cohort-summary">' + "".join(
        f'<div><dt>{label}</dt><dd>{_count(lang, number)}</dd></div>' for label, number in (
            (t("People in this selection", "Personen in dieser Auswahl"), data["total"]),
            (t("People with usable date bounds", "Personen mit nutzbaren Datierungsgrenzen"), summary.get("dates", 0)),
            (t("People with a usable span between attestations", "Personen mit auswertbarem Zeitraum zwischen Erwähnungen"),
             summary.get("documented_activity", 0)),
        )) + "</dl>")
    if not data["total"]:
        return "".join(out) + "<p>" + t("No people on this page.", "Keine Personen auf dieser Seite.") + "</p></section>"
    groups = _groups(lang, data, target, filters)
    if groups:
        out.append('<details class="cohort-distributions"><summary>' +
                   t("Distribution of recorded classifications", "Verteilung der überlieferten Klassifikationen") +
                   "</summary><p>" + t(
                       "Up to twelve groups per category. Each person is counted once per group and may belong to several groups.",
                       "Bis zu zwölf Gruppen je Kategorie. Personen zählen einmal pro Gruppe und können mehreren Gruppen angehören.",
                   ) + "</p>" + groups + "</details>")
    comparison = data.get("comparison")
    partitions = [(cohort["labels"][lang], cohort) for cohort in comparison["cohorts"]] if comparison else [(None, data)]
    out.append(_period_panel(lang, partitions))
    out.append("<h2>" + t("Life and attestations", "Lebensdaten und Erwähnungen") + "</h2><p>" + t(
        "Shaded spans join the published endpoints when both are usable and non-conflicting. The span between attestations does not prove continuous activity. Where an endpoint is missing, the chart shows the surviving date evidence on its own.",
        "Die Balken verbinden die veröffentlichten Grenzen, sofern beide nutzbar und widerspruchsfrei sind. Der Zeitraum zwischen zwei Erwähnungen belegt keine durchgehende Tätigkeit. Fehlt eine Grenze, zeigt die Grafik die übrigen Datierungen einzeln.",
    ) + "</p>")
    out.append('<script type="module" src="/web/cohort-overview.mjs"></script>')
    if comparison:
        out.append("<p>" + t(
            "Both groups share the same time axis. A person with both classifications can appear in both groups.",
            "Beide Gruppen verwenden dieselbe Zeitachse. Eine Person mit beiden Klassifikationen kann in beiden Gruppen erscheinen.",
        ) + "</p>")
        out.append('<div data-cohort-zoom></div>')
        for cohort in comparison["cohorts"]:
            out.append("<h3>" + escape(cohort["labels"][lang]) + " · " + _count(lang, cohort["total"]) + "</h3>")
            out.append(_chart_and_table(lang, edition, data, cohort["items"], cat))
    else:
        out.append(_chart_and_table(lang, edition, data, data["items"], cat))
    if data["cursor"] or _more(data):
        pager_filters = filters if data["limit"] == PAGE_SIZE else {**filters, "limit": data["limit"]}
        out.append(pager(lang, target, pager_filters, data["cursor"], data["limit"], _more(data)))
    out.append("<p class=\"meta\">" + t(
        f"Selection of {total} people · The chart and table show this page.",
        f"Auswahl mit {total} Personen · Grafik und Tabelle zeigen dieselbe Seite.",
    ) + "</p></section>")
    return "".join(out)
