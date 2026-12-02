"""Summarize the published records selected by the catalogue search."""

from collections import Counter
from html import escape
import json

from activity_selection import (DATE_STATES, date_state, profile_section, csv_file as activity_csv, page as activity_page,
                                result as activity_result, title as activity_title)
from catalogue import SECTIONS, decoded, opened, page_link, search_filters
from editions import data_cache, edition_path
from research_selection import RECORD_LIMIT
import snapshot_access as places


def record_date_state(db, identifier, profile):
    facts = profile_section(db, identifier, profile, "facts") if profile.get("type") == "Event" else []
    event_dates = [day for fact in facts if fact.get("type") == "event_statement"
                   for day in fact.get("dates", ())]
    return date_state([*profile_section(db, identifier, profile, "dates"), *event_dates])


def _coverage(cat, rows):
    coverage = {
        "record_statuses": dict(Counter(row["record_status"] for row in rows)),
        "records_with": dict.fromkeys(SECTIONS, 0),
        "profile_dates": dict.fromkeys(DATE_STATES, 0),
    }
    sections, dates = coverage["records_with"], coverage["profile_dates"]
    references = [row["id"] for row in rows if row["record_status"] == "snapshot_reference"]
    for key in references:
        for section, items in places.reference_collections(key).items():
            sections[section] += int(bool(items))
        dates["undated"] += 1
    ids = json.dumps([row["id"] for row in rows if row["record_status"] != "snapshot_reference"])
    with opened(cat.db) as db:
        for section, total in db.execute(
            "SELECT kind, count(DISTINCT entity_id) FROM items "
            "WHERE entity_id IN (SELECT value FROM json_each(?)) GROUP BY kind", (ids,)
        ):
            if section in sections:
                sections[section] += total
        profiles = db.execute("SELECT id,profile FROM entities WHERE id IN (SELECT value FROM json_each(?))", (ids,))
        for identifier, blob in profiles:
            dates[record_date_state(db, identifier, decoded(blob))] += 1
    return coverage


@data_cache("public_data", size=24)
def _catalogue(cat, fingerprint, filters, sampling_ids):
    query = dict(filters)
    rows, more = places.search(cat, query, 0, RECORD_LIMIT, grouped=True, sampling_ids=sampling_ids)
    if more:
        _, _, metrics = places.search(cat, query, 0, 1, grouped=True, metrics=True, sampling_ids=sampling_ids)
        return {"record_total": metrics["total"], "coverage_limit": RECORD_LIMIT, "coverage": None}
    return {"record_total": len(rows), "coverage_limit": RECORD_LIMIT, "coverage": _coverage(cat, rows)}


def catalogue(cat, edition, params, *, sampling_ids=()):
    filters = search_filters(params)
    return {"schema": "openMusiXplora-catalogue-coverage/1", "data_edition": edition.id,
            "filters": filters,
            **_catalogue(cat, edition.id, tuple(sorted(filters.items())), tuple(sorted(sampling_ids)))}


def mount(lang, edition, filters, *, total):
    def t(en, de):
        return de if lang == "de" else en

    url = escape(page_link(edition_path(edition.selector, "/api/v1/selection-coverage"), filters), quote=True)
    label = t("Coverage of these results", "Überlieferung in dieser Auswahl")
    guide = edition_path(edition.selector, "/" + lang + "/search/activity")
    body = f'<p><a href="{guide}">{t("Research example: places of activity", "Forschungsbeispiel zu Wirkungsorten")}</a></p>'
    note = t("Totals cover the selected records on all result pages.",
             "Die Angaben beziehen sich auf alle Ergebnisseiten dieser Auswahl.")
    if total > RECORD_LIMIT:
        note = t("Narrow the search to 20,000 records or fewer to inspect its coverage.",
                 "Grenzen Sie die Suche auf höchstens 20.000 Einträge ein, um die Überlieferung zu prüfen.")
    else:
        body += (f'<div role="status" data-coverage-results></div><p><a href="{url}">'
                 + t("View coverage as JSON", "Überlieferungsstatistik als JSON abrufen") + "</a></p>")
    return (f'<details class="selection-coverage" data-selection-coverage="{url}"><summary>{label}</summary>'
            f'<p class="meta">{note}</p>{body}</details>'
            '<link rel="stylesheet" href="/web/selection-coverage.css">'
            '<script defer src="/web/selection-coverage.js"></script>')
