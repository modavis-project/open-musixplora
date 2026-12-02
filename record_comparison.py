"""Compare public record statements using the same renderers as the record page."""

from collections import defaultdict
import json

from catalogue import page_link, part
import editions
import scholarship
import snapshot_access
from views import displayed, evidence_links, esc, link, tr, word

KEYS = ("id1", "id2", "id3", "id4")

GROUPS = (
    ("properties", "Technical details", "Technische Angaben"),
    ("dates", "Dates", "Datierungen"),
    ("classifications", "Classifications", "Klassifikationen"),
    ("places", "Places", "Orte"),
    ("identifiers", "External identifiers", "Externe Kennungen"),
    ("names", "Names", "Namen"),
    ("facts", "Other recorded information", "Weitere Angaben"),
)
ORDER = {"MAN": 0, "REG": 1, "TAS": 2}


def href(lang, edition, identifiers=()):
    return page_link(editions.edition_path(edition.selector, f"/{lang}/compare"),
                     dict(zip(KEYS, identifiers)))


def identifiers(query):
    selected = [query[key] for key in KEYS if key in query and query[key]]
    if any(len(value) > 250 for value in selected):
        raise ValueError("Invalid original identifier")
    return tuple(dict.fromkeys(selected))


def open_records(cat, edition, keys):
    vocabulary = editions.vocabulary_module()
    records, missing = [], []
    for key in keys:
        try:
            profile = snapshot_access.record(cat, key)
        except KeyError:
            missing.append(key)
            continue
        records.append(vocabulary.enrich(profile))
    return records, missing


def fields(lang, document):
    sections = defaultdict(dict)
    for source in ("dates", "classifications", "places", "identifiers", "names", "facts"):
        for row in document.get(source, ()):
            typ = row.get("type", "")
            term = row.get("controlled_term") or {}
            group = "properties" if typ == "property" else source
            label, value = displayed(lang, row)
            if not value:
                continue
            if source == "identifiers":
                field = (row.get("scheme", ""),)
            elif typ == "property":
                field = (term.get("scheme", ""), term.get("code") or row.get("code") or label)
            elif source in ("places", "classifications"):
                field = (term.get("scheme", "") or typ, term.get("code", "") if source == "places" else "")
            else:
                field = (typ, row.get("component", ""))
            active = sections[group].setdefault(field, {"title": label, "values": []})
            active["values"].append((value, row))
    return sections


def values_html(lang, values, categories):
    merged = {}
    for value, row in values:
        merged.setdefault(value, set()).update(row.get("evidence", ()))
    return '<ul class="compare-values">' + "".join(
        "<li>" + value + evidence_links(lang, {"evidence": sorted(sources)}, categories) + "</li>"
        for value, sources in merged.items()
    ) + "</ul>"


def record_url(lang, selector, ident):
    return editions.edition_path(selector, "/" + lang + "/id/" + part(ident))


def table(lang, edition, records, categories):
    t = lambda en, de: tr(lang, en, de)
    data = [fields(lang, row) for row in records]
    blocks = []
    for group, en, de in GROUPS:
        keys = {key for doc in data for key in doc.get(group, {})}
        if not keys:
            continue
        rows = []
        for key in sorted(keys, key=lambda k: (ORDER.get(k[-1], 3), tuple(str(part) for part in k))):
            cells = [doc.get(group, {}).get(key) for doc in data]
            title = next(cell["title"] for cell in cells if cell is not None)
            values = [cell["values"] if cell else [] for cell in cells]
            comparable = [frozenset(value for value, _ in portion) for portion in values]
            shared = all(column == comparable[0] for column in comparable)
            flag = ' data-equal' if shared else ''
            empty = '<span class="meta">' + t("No published value", "Keine veröffentlichte Angabe") + "</span>"
            rows.append(f"<tr{flag}><th scope=\"row\">{title}</th>" + "".join(
                "<td>" + (values_html(lang, cell, categories) if cell else empty) + "</td>" for cell in values
            ) + "</tr>")
        heading = (
            '<thead><tr><th scope="col">' + t("Field", "Angabe") + "</th>"
            + "".join('<th scope="col">' + esc(doc["label"]) + '<small>' + esc(doc["id"]) + "</small></th>" for doc in records)
            + "</tr></thead>"
        )
        heading_id = "compare-" + group
        default = "" if blocks else " open"
        blocks.append(
            f'<details class="compare-group"{default}><summary id="{heading_id}">{t(en, de)}</summary>'
            f'<div class="compare-scroll" role="region" aria-labelledby="{heading_id}" tabindex="0">'
            '<table class="compare-table">' + heading + "<tbody>" + "".join(rows) + "</tbody></table></div>"
            '<p class="compare-equal-note meta" hidden>' + t("The published values shown here are the same.",
                                                              "Die hier angezeigten Angaben stimmen überein.") + "</p></details>"
        )
    if not blocks:
        return '<p class="notice">' + t("These entries have no comparable published fields of these types.",
                                       "Für diese Einträge sind keine vergleichbaren Angaben dieser Art veröffentlicht.") + "</p>"
    return (
        '<label class="compare-difference" hidden><input type="checkbox" data-differences> '
        + t("Show differing values only", "Nur abweichende Angaben anzeigen")
        + "</label>" + "".join(blocks)
    )


def page(lang, edition, keys, records, missing, categories, eligible_sound):
    t = lambda en, de: tr(lang, en, de)
    path = href(lang, edition)
    body = (
        '<section class="comparison" data-comparison><h1>' + t("Compare records", "Einträge vergleichen")
        + "</h1><p class=\"meta\">" + esc(t("Data edition", "Datenausgabe")) + " " + esc(edition.selector) + "</p>"
    )
    form = "".join(
        '<label>' + t("Original ID", "Originalkennung") + " " + str(position)
        + '<input type="text" name="' + field + '" maxlength="250" value="'
        + esc(keys[position - 1] if position <= len(keys) else "") + '"></label>'
        for position, field in enumerate(KEYS, start=1)
    )
    first_open = " open" if len(records) < 2 or missing else ""
    body += (
        f'<details class="compare-choose"{first_open}><summary>' + t("Choose two to four records", "Zwei bis vier Einträge auswählen")
        + '</summary><form method="get" action="' + esc(path) + '">' + form
        + '<button type="submit">' + t("Compare", "Vergleichen") + "</button></form>"
        + '<p class="meta">' + t("You can also select records in the search results.",
                                  "Sie können Einträge auch in der Trefferliste auswählen.")
        + " " + link(editions.edition_path(edition.selector, f"/{lang}/search"), t("Search the catalogue", "Katalog durchsuchen"))
        + "</p></details>"
    )
    if missing:
        body += '<p role="status" class="notice">' + t("Original IDs absent from this data edition",
                                                       "Originalkennungen außerhalb dieser Datenausgabe")
        body += " · " + esc(", ".join(missing)) + "</p>"
    if len(records) < 2:
        return body + "</section>"
    ids = [record["id"] for record in records]
    body += '<ul class="compare-records">' + "".join(
        "<li>" + link(record_url(lang, edition.selector, record["id"]), record["label"])
        + '<span class="meta">' + esc(word(lang, record["type"])) + " · " + esc(record["id"])
        + "</span></li>" for record in records
    ) + "</ul>"
    body += table(lang, edition, records, categories)
    interpretations = [
        note for note in scholarship.edition_notes(edition.id)
        if note["subject"] in ids and note["object"] in ids
    ]
    if interpretations:
        body += "<details><summary>" + t("Editorial interpretations", "Redaktionelle Einordnungen") + "</summary>"
        body += "".join(
            "<p>" + esc(note["labels"][lang]) + " "
            + link(record_url(lang, edition.selector, note["subject"]),
                   t("Read interpretation and sources", "Einordnung und Nachweise lesen")) + "</p>"
            for note in interpretations
        )
        body += "</details>"
    pair = [record for record in records if record["id"] in eligible_sound]
    if len(pair) == 2:
        api_base = editions.edition_path(edition.selector, "/api/v1/entities/")
        payload = [{"id": entry["id"], "label": entry["label"],
                    "url": api_base + part(entry["id"]) + "/sound-sampling"} for entry in pair]
        body += (
            '<div data-sound-compare="' + esc(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
            + '" data-sound-edition="' + esc(edition.id) + '" data-sound-record-base="'
            + esc(editions.edition_path(edition.selector, "/" + lang + "/id/")) + '" data-sound-evidence-base="'
            + esc(editions.edition_path(edition.selector, "/" + lang + "/evidence/")) + '"></div>'
        )
    return body + "</section>"
