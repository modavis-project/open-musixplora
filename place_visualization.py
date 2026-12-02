"""Compare the recorded roles in the edition's retained place responses."""

from collections import defaultdict
from html import escape
import json
from math import isfinite
from pathlib import Path
from shutil import copyfile
from urllib.parse import quote, urlencode
from zipfile import ZipFile

from catalogue import folded


ASSETS = ("place-visualization.css", "place-visualization.js", "evidence-map.css", "evidence-map.mjs", "map-land.mjs")
WEB = Path(__file__).resolve().parent / "web"


def title(lang):
    return "Ortsbezüge vergleichen" if lang == "de" else "Compare place associations"


def compare(snapshot):
    """Count source rows per place and exact role, retaining no member details."""
    labels, counts = {}, defaultdict(dict)
    for ident, place in snapshot["places"].items():
        for group in place["role_groups"]:
            if not group["members"]:
                continue
            code = group["source_code"]
            labels.setdefault(code, group["labels"])
            counts[code][ident] = counts[code].get(ident, 0) + len(group["members"])
    for code in sorted(counts, key=lambda code: (-sum(counts[code].values()), code)):
        rows = [
            (ident, snapshot["places"][ident]["label"], count)
            for ident, count in counts[code].items()
        ]
        yield code, labels[code], sorted(rows, key=lambda row: (-row[2], folded(row[1]), row[0]))


def _number(value, lang):
    formatted = f"{value:,}"
    return formatted.replace(",", ".") if lang == "de" else formatted


def place_map(snapshot, lang, href):
    points = []
    for identifier, place in snapshot["places"].items():
        for row in place.get("coordinates", ()):
            lat, lon = row.get("latitude"), row.get("longitude")
            if (row.get("source_id") == identifier and isinstance(lat, (int, float))
                    and isinstance(lon, (int, float)) and isfinite(lat) and isfinite(lon)
                    and -90 <= lat <= 90 and -180 <= lon <= 180):
                points.append({"id": identifier, "label": place["label"], "lat": lat, "lon": lon, "href": href(identifier)})
    if not points:
        return ""
    points.sort(key=lambda point: (folded(point["label"]), point["id"]))
    mapped = len({point["id"] for point in points})
    total = len(snapshot["places"])
    title = "Überlieferte Orte auf der Karte" if lang == "de" else "Map of the retained places"
    coverage = (f"Für {mapped} von {total} Orten sind Koordinaten überliefert" if lang == "de"
                else f"{mapped} of {total} places have recorded coordinates")
    details = escape(json.dumps(points, ensure_ascii=False, allow_nan=False, separators=(",", ":")), quote=True)
    return (
        f'<details id="place-map" lang="{lang}" class="place-viz__panel" data-place-map="{details}" '
        f'data-map-label="{escape(coverage)}"><summary>{title}</summary>'
        f'<div data-map-render><p>{coverage}.</p></div></details>'
    )


def render(snapshot, lang, place_href, *, heading="h2", map_href=None):
    """Render independent, accessible role comparisons from the public supplement."""
    options, panels = [], []
    all_places = len(snapshot["places"])
    for index, (code, labels, rows) in enumerate(compare(snapshot)):
        role = labels.get(lang) or labels.get("en") or labels.get("de") or code
        role = escape(role[:1].upper() + role[1:])
        value = escape(code)
        total = sum(count for _, _, count in rows)
        entries = _number(total, lang)
        places_with_entries = len(rows)
        if lang == "de":
            noun = "Zuordnung" if total == 1 else "Zuordnungen"
            description = f"{entries} {noun} für {places_with_entries} von {all_places} Orten"
            place_column, count_column = "Ort", "Erfasste Zuordnungen"
        else:
            noun = "association" if total == 1 else "associations"
            description = f"{entries} {noun} across {places_with_entries} of {all_places} places"
            place_column, count_column = "Place", "Recorded associations"
        options.append(f'<option value="{value}">{role}</option>')
        maximum = rows[0][2]
        bars = "".join(
            '<tr><th scope="row"><a href="' + escape(place_href(ident, code)) + '">'
            + escape(label)
            + f'</a></th><td><div class="place-viz__bar"><meter min="0" max="{maximum}" value="{count}" aria-hidden="true"></meter>'
            + f'<span>{_number(count, lang)}</span></div></td></tr>'
            for ident, label, count in rows
        )
        opened = " open" if index == 0 else ""
        panels.append(
            f'<details class="place-viz__panel" data-place-role="{value}"{opened}><summary>{role}</summary>'
            f'<table><caption>{description}</caption><thead><tr><th scope="col">{place_column}</th>'
            f'<th scope="col">{count_column}</th></tr></thead><tbody>{bars}</tbody></table></details>'
        )
    if not panels:
        return ""
    if lang == "de":
        intro = f"Die überlieferten Antworten der Leipziger musiXplora-API zeigen, in welchem Zusammenhang Einträge mit {all_places} Orten stehen."
        control = "Rolle in der Quelle"
        method = (
            "Gezählt werden Zuordnungen zur gewählten Rolle. Ein Eintrag kann an mehreren Orten "
            "oder in mehreren Rollen vorkommen. Angezeigt werden Orte mit Treffern im überlieferten "
            "Ausschnitt. Der längste Balken entspricht dem höchsten Wert der gewählten Rolle."
        )
    else:
        intro = f"The retained responses from the Leipzig musiXplora API document how entries are associated with {all_places} places."
        control = "Role in the source"
        method = (
            "The chart counts associations for the selected role. An entry may appear at several "
            "places or under several roles. It shows places with matches in the retained responses. "
            "The longest bar represents the largest count for the selected role."
        )
    return (
        '<section class="place-viz" id="compare-places" aria-labelledby="place-visualization-title">'
        + f'<{heading} id="place-visualization-title">{title(lang)}</{heading}><p>{intro}</p>'
        + f'<label class="place-viz__control" hidden>{control}<select aria-describedby="place-viz-note">'
        + "".join(options) + '</select></label>'
        + f'<p class="place-viz__note" id="place-viz-note">{method}</p>'
        + "".join(panels) + (place_map(snapshot, lang, map_href) if map_href else "") + '</section>'
    )


def _static_page(snapshot, lang, edition_number, preview):
    german = lang == "de"
    other = "en" if german else "de"
    filename = f"place-visualization-{lang}.html"
    home = f"index.html?lang={lang}"
    edition = f"{home}&amp;view=edition"
    if preview:
        state = "Lokale Vorschau" if german else "Local preview"
        address = "Simulierte URL" if german else "Simulated URL"
        strip = (
            '<div class="location"><div class="frame location-inner">'
            f'<span>{state}</span><span>{address} · https://musixplora.modavis.org/version/{edition_number}/{filename}</span>'
            '</div></div>'
        )
    else:
        strip = ""

    def place_href(ident, role):
        query = urlencode({"lang": lang, "id": ident})
        return f"record.html?{query}#place-role-{quote(role, safe='')}"

    body = render(snapshot, lang, place_href, heading="h1",
                  map_href=lambda ident: "record.html?" + urlencode({"lang": lang, "id": ident}) + "#place-source")
    download = "Überlieferte Ortsdaten herunterladen (ZIP)" if german else "Download the retained place responses (ZIP)"
    cite = "Datenausgabe und Quellenangaben" if german else "Data edition and sources"
    return (
        f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{title(lang)} · openMusiXplora Portable</title>'
        f'<link rel="alternate" hreflang="{other}" href="place-visualization-{other}.html">'
        '<link rel="stylesheet" href="catalogue.css"><link rel="stylesheet" href="place-visualization.css">'
        '<link rel="stylesheet" href="evidence-map.css"><script type="module" src="evidence-map.mjs"></script>'
        '<script defer src="place-visualization.js"></script></head><body>'
        '<a class="skip" href="#main">' + ('Zum Inhalt' if german else 'Skip to content') + '</a>'
        + f'{strip}<header class="masthead"><div class="frame mast-inner">'
        f'<a class="brand" href="{home}"><span class="mark" aria-hidden="true"><i></i><i></i><i></i><i></i></span>openMusiXplora Portable</a>'
        f'<a class="language" lang="{other}" href="place-visualization-{other}.html">'
        + ('English' if german else 'Deutsch') + '</a></div></header><main class="frame" id="main" tabindex="-1">'
        + body + f'<p><a href="place-snapshot.zip" download>{download}</a> · <a href="{edition}">{cite}</a></p>'
        + f'</main><footer class="foot"><div class="frame foot-inner"><a href="{home}">openMusiXplora Portable</a>'
        + f'<nav><a href="imprint-{lang}.html">' + ('Impressum' if german else 'Legal notice') + '</a>'
        + f'<a href="privacy-{lang}.html">' + ('Datenschutz' if german else 'Privacy notice') + '</a></nav></div></footer></body></html>'
    )


def export_static(directory, *, preview=True):
    """Build Portable pages from the exact place ZIP already selected by its edition."""
    edition_number = int(directory.name)
    with ZipFile(directory / "place-snapshot.zip") as archive:
        snapshot = json.loads(archive.read("place-snapshot/snapshot.json"))
    for filename in ASSETS:
        copyfile(WEB / filename, directory / filename)
    for lang in ("de", "en"):
        (directory / f"place-visualization-{lang}.html").write_text(
            _static_page(snapshot, lang, edition_number, preview), encoding="utf-8"
        )
