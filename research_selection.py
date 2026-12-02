"""Reproducible, edition-pinned results without storing a user's query."""

import csv
from hashlib import sha256
from io import StringIO
import json

from catalogue import ORIGIN, page_link, part
from editions import edition_path, pin_json
from views import citation_panel, esc, link, tr

RECORD_LIMIT = 20_000
EVENT_LIMIT = 5_000
FORMATS = ("json", "csv", "manifest")


class TooLarge(ValueError):
    def __init__(self, limit):
        super().__init__(f"The selection exceeds the export limit of {limit:,} rows")
        self.limit = limit


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def addresses(edition, kind, filters):
    route = edition_path(edition.selector, "/api/v1/research-selection/" + kind)
    return {fmt: page_link(route, filters, format=fmt) for fmt in FORMATS}


def page_path(lang, kind):
    stem = "/search/events" if kind == "events" else "/search"
    return f"/{lang}{stem}/selection"


def record_items(rows, edition):
    return [{
        "id": row["id"],
        "type": row["type"],
        "label": row["label"],
        "record_status": row["record_status"],
        "url": ORIGIN + edition_path(edition.selector, "/id/" + part(row["id"])),
    } for row in rows]


def spreadsheet(value):
    if isinstance(value, (dict, list)):
        value = canonical(value).decode("utf-8")
    if isinstance(value, str) and (
        value.startswith(("\t", "\r", "\n")) or value.lstrip().startswith(("=", "+", "-", "@"))
    ):
        return "'" + value
    return value


def csv_bytes(rows, kind):
    primary = ("id", "type", "label", "record_status", "url") if kind == "records" else (
        "id", "label", "url",
    )
    extra = sorted({key for row in rows for key in row if key not in primary})
    fields = (*primary, *extra)
    target = StringIO(newline="")
    writer = csv.DictWriter(target, fields, lineterminator="\r\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({key: spreadsheet(value) for key, value in row.items()})
    return target.getvalue().encode("utf-8")


def bundle(edition, kind, filters, rows):
    public = pin_json(rows, edition.selector)
    ordered = sorted(public, key=lambda row: (
        str(row.get("id") or row.get("event_id") or ""), canonical(row)
    ))
    csv_file = csv_bytes(ordered, kind)
    manifest = {
        "schema": "openMusiXplora-research-selection/1",
        "selection_type": kind,
        "data_edition": {"number": edition.number, "fingerprint": edition.id,
                         "issued": edition.issued, "version_doi": edition.version_doi},
        "filters": filters,
        "sort": "case-sensitive original ID, then canonical JSON object",
        "row_count": len(ordered),
        "result_sha256": sha256(canonical(ordered)).hexdigest(),
        "result_canonicalization": "UTF-8 JSON items array, keys sorted, no insignificant whitespace, no final newline",
        "csv": {"sha256": sha256(csv_file).hexdigest(), "content_type": "text/csv",
                "spreadsheet_protection": "Formula-shaped text has a leading apostrophe. JSON retains the original values."},
        "links": addresses(edition, kind, filters),
    }
    return manifest, ordered, csv_file


def controls(lang, edition, filters, *, events=False, compare=False, within_limit=True):
    t = lambda en, de: tr(lang, en, de)
    kind = "events" if events else "records"
    cite = page_link(edition_path(edition.selector, page_path(lang, kind)), filters)
    result = '<div class="research-result-links">'
    if within_limit:
        result += link(cite, t("Cite or export selection", "Auswahl zitieren oder exportieren"))
    else:
        result += '<span class="meta">' + t("Refine the search to export up to 20,000 records.",
                                          "Grenzen Sie die Suche für den Export auf höchstens 20.000 Einträge ein.") + "</span>"
    if compare:
        compare_path = edition_path(edition.selector, f"/{lang}/compare")
        result += (
            f'<span hidden data-pick-controls data-compare-path="{esc(compare_path)}">'
            '<button type="button" data-pick-toggle aria-pressed="false">'
            + t("Select records to compare", "Einträge zum Vergleich auswählen") + "</button>"
            '<a data-pick-compare hidden>' + t("Compare selected records", "Ausgewählte Einträge vergleichen") + "</a>"
            '<span data-pick-status role="status" class="meta"></span></span>'
        )
    return result + "</div>"


def title(lang):
    return tr(lang, "Cite or export selection", "Auswahl zitieren oder exportieren")


def overview(lang, kind, manifest):
    t = lambda en, de: tr(lang, en, de)
    metadata = manifest["data_edition"]
    details = manifest["filters"]
    links = manifest["links"]
    from urllib.parse import urlencode

    # Use the same canonical query in the citation and the human-readable return link.
    path = page_path(lang, kind).removeprefix("/" + lang)
    query = "?" + urlencode(details) if details else ""
    cited_path = "/" + lang + path + query
    selector = str(metadata["number"]) if metadata["number"] is not None else metadata["fingerprint"]
    view = edition_path(selector, "/" + lang + path.removesuffix("/selection") + query)
    count = str(manifest["row_count"])
    subject = t("Research selection", "Forschungsauswahl")
    source = t("Result SHA-256", "SHA-256 der Ergebnismenge") + " " + manifest["result_sha256"]
    return (
        "<h1>" + title(lang) + "</h1><p class=\"meta\">"
        + esc(t(f"{count} rows · Data edition {selector}", f"{count} Zeilen · Datenausgabe {selector}"))
        + '</p><p>' + link(view, t("Return to the selected results", "Zurück zur ausgewählten Ergebnismenge")) + "</p>"
        + citation_panel(lang, subject, cited_path, t("Citation", "Zitierangabe"), source=source)
        + '<h2>' + t("Download the selection", "Auswahl herunterladen") + '</h2><ul class="rows">'
        + "<li>" + link(links["csv"], "CSV") + "<small>"
        + t("Tabular data for spreadsheets and analysis", "Tabellendaten für Auswertung und Tabellenkalkulation")
        + "</small></li><li>" + link(links["json"], "JSON") + "<small>"
        + t("Structured rows with the export manifest", "Strukturierte Zeilen mit Exportmanifest")
        + "</small></li><li>" + link(links["manifest"], t("Export manifest (JSON)", "Exportmanifest (JSON)")) + "<small>"
        + t("Exact query, order, data edition and checksums", "Abfrage, Sortierung, Datenausgabe und Prüfsummen")
        + "</small></li></ul><p class=\"meta research-digest\"><span>" + t("Result SHA-256", "SHA-256 der Ergebnismenge")
        + "</span> <code>" + esc(manifest["result_sha256"]) + "</code></p>"
    )
