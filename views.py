"""Bilingual, server-rendered catalogue pages."""

import html
import re
from datetime import date
from itertools import groupby
from urllib.parse import quote, urlencode, urlsplit
from catalogue import FAMILIES, ORIGIN, SECTIONS, page_link, part, selected_concepts
import legal_notices
import navigator_links

MAIN_OPEN = '<main class="wrap" id="main" tabindex="-1">'


def esc(value):
    return html.escape(str(value), quote=True)


def tr(lang, en, de):
    return de if lang == "de" else en


def link(url, label, attrs=""):
    return '<a href="' + esc(url) + '"' + attrs + ">" + esc(label) + "</a>"


def entity_link(lang, record):
    if not record.get("url"):
        return esc(record.get("label") or record.get("id", ""))
    return link(
        "/" + lang + "/id/" + part(record["id"]), record.get("label") or record["id"]
    )


FAMILY_HEADINGS = {
    "Person": ("People", "Personen"),
    "Place": ("Places", "Orte"),
    "Organization": ("Organisations", "Institutionen"),
    "Object": ("Objects", "Objekte"),
    "Event": ("Events", "Ereignisse"),
    "Resource": ("Resources", "Ressourcen"),
    "Sound": ("Sound recordings", "Klangaufnahmen"),
    "Entity": ("Other entries", "Weitere Einträge"),
}


WORDS = {
    "Person": ("Person", "Person"),
    "Place": ("Place", "Ort"),
    "Organization": ("Organisation", "Institution"),
    "Object": ("Object", "Objekt"),
    "Event": ("Event", "Ereignis"),
    "Resource": ("Resource", "Ressource"),
    "Sound": ("Sound recording", "Klangaufnahme"),
    "Entity": ("Entry", "Eintrag"),
    "names": ("Names", "Namen"),
    "dates": ("Dates", "Datierungen"),
    "classifications": ("Classifications", "Klassifikationen"),
    "places": ("Places", "Orte"),
    "facts": ("Description and properties", "Beschreibung und Merkmale"),
    "relationships": ("Relationships", "Beziehungen"),
    "identifiers": ("External identifiers", "Externe Kennungen"),
    "statements": ("Catalogue statements", "Katalogangaben"),
    "evidence": ("Source references", "Quellennachweise"),
    "family_name": ("Family name", "Familienname"),
    "given_name": ("Given name", "Vorname"),
    "name": ("Name", "Name"),
    "birth": ("Birth", "Geburt"),
    "death": ("Death", "Tod"),
    "first_mention": ("First mention", "Erste Erwähnung"),
    "last_mention": ("Last mention", "Letzte Erwähnung"),
    "creation_or_foundation": ("Creation or foundation", "Entstehung oder Gründung"),
    "historical_occupation_or_title": (
        "Historical title or occupation",
        "Historische Amts- oder Berufsbezeichnung",
    ),
    "music_occupation": ("Musical occupation", "Musikberuf"),
    "other_occupation": ("Other occupation or status", "Weitere Tätigkeit oder Stand"),
    "sector": ("Field of activity", "Tätigkeitsbereich"),
    "sex_classification": ("Sex as catalogued", "Geschlechtsangabe im Katalog"),
    "nationality": ("Nationality as catalogued", "Nationalitätsangabe im Katalog"),
    "confession": (
        "Religious affiliation as catalogued",
        "Konfessionsangabe im Katalog",
    ),
    "catalogue_link": ("Catalogue link", "Katalogverknüpfung"),
    "contribution": ("Contribution", "Mitwirkung"),
    "relationship": ("Relationship", "Beziehung"),
    "title": ("Title", "Titel"),
    "description": ("Description", "Beschreibung"),
    "property": ("Property", "Merkmal"),
    "license_statement": ("Licence", "Lizenz"),
    "attribution_statement": ("Credit", "Urheberangabe"),
    "source_row": ("Source row", "Quellzeile"),
    "reference_only": ("Referenced entry", "Nur als Verweis überliefert"),
    "cataloguing_level": ("Cataloguing level", "Erschließungsgrad"),
    "media_format": ("Media format", "Medienformat"),
    "object_type": ("Object type", "Objekttyp"),
    "place": ("Place", "Ort"),
    "event_statement": ("Event", "Ereignis"),
    "historical": ("Historical wording", "Historischer Wortlaut"),
    "type": ("Type", "Typ"),
    "value": ("Value", "Wert"),
}


WORDS.update(
    {
        "media_reference": ("Media reference", "Medienverweis"),
        "external_reference": ("External reference", "Externer Verweis"),
        "format_statement": ("Format", "Format"),
        "bibliographic_statement": ("Bibliographic details", "Bibliografische Angaben"),
        "coordinates": ("Coordinates", "Koordinaten"),
        "latitude": ("Latitude", "Breitengrad"),
        "longitude": ("Longitude", "Längengrad"),
        "organization_activity": (
            "Institutional activity",
            "Tätigkeit der Institution",
        ),
        "place_type": ("Type of place", "Ortstyp"),
        "chronology": ("Chronology", "Chronik"),
        "catalogue_description": ("Catalogue description", "Katalogbeschreibung"),
        "source_reference_note": ("Source note", "Quellenhinweis"),
        "citation": ("Citation", "Quellenangabe"),
        "bibliographic_record": ("Bibliographic record", "Bibliografischer Nachweis"),
        "catalogue_description": ("Catalogue description", "Katalogbeschreibung"),
        "historical_catalogue_check": (
            "Historical catalogue check",
            "Historischer Prüfnachweis",
        ),
        "condition_statement": ("Condition", "Erhaltungszustand"),
        "article_reference": ("Article reference", "Artikelnachweis"),
        "sound": ("Sound parameters", "Klangparameter"),
        "sound_modulator": ("Sound modulator", "Klangmodulator"),
        "recording": ("Recording", "Aufnahme"),
        "recording_quality_note": ("Recording note", "Anmerkung zur Aufnahme"),
        "source_file_hash": ("File checksum", "Dateiprüfsumme"),
        "source_version": ("Source version", "Quellversion"),
        "recording_type": ("Recording type", "Aufnahmeart"),
        "processing_status": ("Processing status", "Bearbeitungsstand"),
        "file_format": ("File format", "Dateiformat"),
        "sample_rate_hz": ("Sampling frequency (Hz)", "Abtastfrequenz (Hz)"),
        "bit_depth": ("Bit depth", "Bittiefe"),
        "channels": ("Channels", "Kanäle"),
        "recording_date": ("Recording date", "Aufnahmedatum"),
        "license": ("Licence", "Lizenz"),
        "rights_holder": ("Rights holder", "Rechteinhaber"),
        "duration_seconds": ("Duration (s)", "Dauer (s)"),
        "fundamental_frequency_hz": (
            "Fundamental frequency (Hz)",
            "Grundfrequenz (Hz)",
        ),
        "deviation_cents": ("Pitch deviation (cents)", "Tonhöhenabweichung (Cent)"),
        "rms": ("Root mean square", "Effektivwert"),
        "peak": ("Peak level", "Spitzenpegel"),
        "loudness": ("Loudness", "Lautheit"),
        "midi_note_number": ("MIDI note number", "MIDI-Notennummer"),
        "midi_velocity": ("MIDI velocity", "MIDI-Anschlagstärke"),
        "tone_id": ("Tone identifier", "Tonkennung"),
        "primary_variant": ("Primary variant", "Primärvariante"),
        "secondary_variant": ("Secondary variant", "Sekundärvariante"),
        "tertiary_variant": ("Tertiary variant", "Tertiärvariante"),
        "variant_definition": ("Variant description", "Variantenbeschreibung"),
        "recording_protocol": ("Recording protocol", "Aufnahmeprotokoll"),
        "analysis_protocol": ("Analysis protocol", "Analyseprotokoll"),
        "processing_protocol": ("Processing protocol", "Bearbeitungsprotokoll"),
        "language_or_script": ("Language or script", "Sprache oder Schrift"),
        "position": ("Source order", "Reihenfolge in der Quelle"),
        "roles": ("Roles", "Rollen"),
        "source_role": ("Recorded role", "Überlieferte Rolle"),
        "source_level": ("Source level", "Quellstufe"),
        "place_label": ("Place", "Ort"),
        "dates": ("Dates", "Datierungen"),
        "source_value": ("Original wording", "Quellenwortlaut"),
        "earliest": ("Earliest date", "Frühestes Datum"),
        "latest": ("Latest date", "Spätestes Datum"),
        "precision": ("Precision", "Genauigkeit"),
        "uri": ("Link", "Verweis"),
        "titles": ("Titles", "Titel"),
        "authors": ("Authors", "Verfasser"),
        "source_date": ("Source date", "Quelldatum"),
        "source_redirect": ("Historical redirect", "Historische Weiterleitung"),
        "shared_media": ("Shared media", "Gemeinsam verzeichnete Medien"),
        "editorial_note": ("Editorial note", "Redaktionelle Anmerkung"),
        "property_event_context": (
            "Event associated with this property",
            "Ereignis zu diesem Merkmal",
        ),
        "credit": ("Credit", "Urheberangabe"),
        "language_code": ("Source language code", "Sprachcode der Quelle"),
    }
)


def external_link(url, label=None):
    if isinstance(url, str):
        try:
            address = urlsplit(url)
            if (
                address.scheme in ("https", "http")
                and address.netloc
                and not address.username
                and not address.password
            ):
                return link(url, label or url)
        except ValueError:
            pass
    return esc(label or url or "")


def word(lang, key):
    if key in WORDS:
        return tr(lang, *WORDS[key])
    return key.replace("_", " ").capitalize()


def term_html(lang, term):
    labels = term.get("labels", {})
    value = (
        labels.get(lang)
        or labels.get("de")
        or term.get("label")
        or term.get("code", "")
    )
    href = term.get("id", "")
    if href.startswith("/vocab/"):
        return link("/" + lang + href, value)
    return esc(value)


def page(lang, title, body, path="", query=None, *, metadata="", alternate_path=None):
    t = lambda en, de: tr(lang, en, de)
    prefix = "/" + lang
    other = "en" if lang == "de" else "de"
    alternate_path = alternate_path or path or "/"
    suffix = ("?" + urlencode(query)) if query else ""
    nav = [
        ("", t("Dataset", "Datenbestand")),
        ("/vocab", t("Vocabulary", "Vokabular")),
        ("/downloads", t("Downloads", "Datenausgaben")),
        ("/api", "API"),
        ("/guides", t("Research guides", "Leitfäden")),
        ("/visualizations", t("Visualizations", "Visualisierungen")),
        ("/citation", t("Cite", "Zitieren")),
        (t("/documentation", "/dokumentation"), t("Documentation", "Dokumentation")),
    ]
    links = []
    for destination, label in nav:
        current = ""
        if path == destination:
            current = ' aria-current="page"'
        elif (destination and path.startswith(destination + "/")) or (
            destination == "/visualizations" and path == "/person-evidence"
        ) or (
            not destination and (path in ("/search", "/compare") or path.startswith(("/search/", "/id/")))
        ):
            current = ' aria-current="location"'
        links.append(link(prefix + (destination or "/"), label, current))
    links = "".join(links)
    navigation_label = t("Main navigation", "Hauptnavigation")
    language_href = "/" + other + alternate_path + suffix
    language_name = "Deutsch" if other == "de" else "English"
    language_meta = f' lang="{other}" hreflang="{other}"'
    navigation = (
        f'<nav class="site-navigation" aria-label="{navigation_label}">{links}</nav>'
        + link(language_href, language_name, ' class="switch"' + language_meta)
        + '<details class="site-menu"><summary>' + t("Menu", "Menü") + "</summary>"
        + f'<nav aria-label="{navigation_label}">{links}</nav></details>'
    )
    alt = "".join(
        '<link rel="alternate" hreflang="'
        + k
        + '" href="'
        + esc(ORIGIN + "/" + k + (alternate_path if k == other else (path or "/")) + suffix)
        + '">'
        for k in ("en", "de")
    )
    return (
        '<!doctype html><html lang="'
        + lang
        + '"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        + "<title>"
        + esc(title)
        + ' · openMusiXplora</title><link rel="stylesheet" href="/web/site.css?v=6">'
        + (
            '<script defer src="/web/search.js?v=2"></script>'
            if path in ("", "/search", "/vocab")
            else ""
        )
        + (
            '<script defer src="/web/citation.js"></script>'
            if "data-citation-text" in body
            else ""
        )
        + (
            '<link rel="stylesheet" href="/web/record-visualization.css">'
            '<script type="module" src="/web/record-visualization.mjs"></script>'
            if "data-relationship-overview=" in body
            else ""
        )
        + (
            '<link rel="stylesheet" href="/web/record-chronology.css">'
            if "data-chronology=" in body
            else ""
        )
        + (
            '<link rel="stylesheet" href="/web/object-history.css"><link rel="stylesheet" href="/web/evidence-map.css">'
            '<script type="module" src="/web/object-history.mjs"></script>'
            if "data-object-history=" in body
            else ""
        )
        + (
            '<link rel="stylesheet" href="/web/sound-sampling.css">'
            '<script type="module" src="/web/sound-sampling.mjs"></script>'
            if "data-sound-sampling=" in body
            else ""
        )
        + (
            '<link rel="stylesheet" href="/web/research-controls.css">'
            '<script defer src="/web/research-controls.js"></script>'
            if "data-pick-controls" in body
            else ""
        )
        + (
            '<link rel="stylesheet" href="/web/advanced-search.css">'
            '<script defer src="/web/advanced-search.js"></script>'
            if "data-advanced-search" in body
            else ""
        )
        + alt
        + metadata
        + '<link rel="canonical" href="'
        + esc(ORIGIN + prefix + (path or "/") + suffix)
        + '"></head><body>'
        + '<a class="skip" href="#main">'
        + t("Skip to content", "Zum Inhalt")
        + '</a><header><div class="wrap bar"><a class="brand" href="'
        + prefix
        + '/"><span class="mark" aria-hidden="true"><i></i><i></i><i></i><i></i></span>openMusiXplora</a>'
        + navigation
        + '</div></header>'
        + MAIN_OPEN
        + body
        + '</main><footer><div class="wrap"><p>openMusiXplora · MODAVIS</p>'
        + '<nav aria-label="' + t("Site information", "Informationen zum Angebot") + '">'
        + link(prefix + "/about", t("About and image credits", "Über das Projekt und Bildnachweis"))
        + legal_notices.footer(lang)
        + '</nav>'
        + "</div></footer></body></html>"
    )


def search_form(lang, params=None, full=False, counts=None, *, label=None):
    p = params or {}
    t = lambda a, b: tr(lang, a, b)
    out = (
        '<form class="form" data-catalogue-search action="/'
        + lang
        + '/search" method="get"><div class="query search-field"><label>'
        + esc(label or t("Search the catalogue", "Katalog durchsuchen"))
        + '<input type="search" name="q" autocomplete="off" maxlength="200" value="'
        + esc(p.get("q", ""))
        + '" placeholder="'
        + t("Name, title or ID", "Name, Titel, Kennung")
        + '"></label><div class="search-suggestions" data-suggestions hidden></div></div>'
    )
    passthrough = ("concept", "concepts", "wording", "sampling", "match", "exact", "release", "supplement")
    if full and p:
        from advanced_search import ADVANCED_FIELDS
        passthrough += ADVANCED_FIELDS
    for key in passthrough:
        if p.get(key):
            out += (
                '<input type="hidden" name="' + key + '" value="' + esc(p[key]) + '">'
            )
    if full:
        fields = {
            "": t("All fields", "Alle Felder"),
            "name": t("Name or title", "Name oder Titel"),
            "concept": t("Controlled term", "Kontrollierter Begriff"),
            "historical": t("Historical wording", "Historischer Wortlaut"),
            "identifier": t("Exact identifier", "Exakte Kennung"),
        }
        for k, label, choices in [
            ("field", t("Search in", "Suchfeld"), fields),
            (
                "type",
                t("Record type", "Eintragstyp"),
                {
                    "": t("All types", "Alle Typen") + (" · " + search_count(lang, sum(counts.values())) if counts else ""),
                    **{
                        family: word(lang, family) + (" · " + search_count(lang, counts.get(family, 0)) if counts else "")
                        for family in FAMILIES
                    },
                },
            ),
        ]:
            out += (
                "<label>"
                + label
                + '<select name="'
                + k
                + '">'
                + "".join(
                    '<option value="'
                    + esc(v)
                    + '"'
                    + (" selected" if p.get(k, "") == v else "")
                    + ">"
                    + esc(n)
                    + "</option>"
                    for v, n in choices.items()
                )
                + "</select></label>"
            )
    return out + "<button>" + t("Search", "Suchen") + "</button></form>"


def home(lang, cat):
    from editions import current
    from snapshot_access import extra_index

    t = lambda en, de: tr(lang, en, de)
    prefix = "/" + lang
    extra = len(extra_index(cat))
    counts = dict(cat.counts)
    base = sum(counts.values())
    counts["Entity"] = counts.get("Entity", 0) + extra
    number = lambda value: search_count(lang, value)
    arrow = '<span class="landing-arrow" aria-hidden="true">→</span>'
    queries = "".join(
        link(page_link(prefix + "/search", {"q": query}), query)
        for query in ("Silbermann", "Leipzig", "Kinoorgel")
    )
    families = "".join(
        '<li><a href="' + esc(page_link(prefix + "/search", {"type": typ})) + '">'
        + '<span class="landing-family-name">' + esc(t(*FAMILY_HEADINGS[typ])) + "</span>"
        + '<span class="landing-count">' + number(count) + "</span>" + arrow + "</a></li>"
        for typ in FAMILIES
        if (count := counts.get(typ))
    )
    examples = (
        ("s4164", "Person", "Johann Heinrich Silbermann",
         t("Trace teaching relationships", "Ausbildungsbeziehungen nachvollziehen"),
         t("Find the source references for his teachers and pupils.",
           "Quellennachweise zu seinen Lehrern und Schülern prüfen."), "/relationships"),
        ("4013925", "Object", t("Leipzig cinema organ", "Leipziger Kinoorgel"),
         t("Compare organ sounds", "Orgelklänge vergleichen"),
         t("Listen to the same key played with two different stops.",
           "Dieselbe Taste mit zwei unterschiedlichen Registern hören."), "#record-media"),
        ("4039020", "Object", t("Hupfeld piano roll 9020", "Hupfeld-Notenrolle 9020"),
         t("Check an attribution", "Eine Zuordnung prüfen"),
         t("Follow the evidence linking the reverse scan to the roll.",
           "Den Nachweisen zur Zuordnung des Rückseitenscans folgen."), "#record-media"),
    )
    featured = "".join(
        f'<li><a href="{esc(prefix + "/id/" + part(key) + anchor)}">'
        f'<h3 class="landing-item-title">{esc(task)}</h3>'
        f'<span class="landing-item-name">{esc(title)}</span>'
        f'<span class="landing-item-meta">{esc(word(lang, family))} · <bdi>{esc(key)}</bdi></span>'
        f'<span class="landing-item-note">{esc(note)}</span>{arrow}</a></li>'
        for key, family, title, task, note, anchor in examples
    )
    research = (
        (page_link("/search/geography", {"concept": "/vocab/music-occupation/02.01.09.", "geo_role": "3.",
                    "region": "bavaria", "period_a": "1840-1870", "period_b": "1875-1900", "period_c": "1900-1930"}),
         t("Compare places of activity", "Wirkungsorte vergleichen")),
        ("/person-evidence", t("Compare person records", "Personeneinträge vergleichen")),
        ("/guides", t("Open the research guides", "Forschungsleitfäden öffnen")),
    )
    tools = "".join(
        f'<li>{link(prefix + url, title)}</li>' for url, title in research
    )
    edition = current()
    edition_title = t("Data edition", "Datenausgabe")
    if edition and edition.number:
        edition_title += " " + str(edition.number)
    issue_date = (
        f' · <time datetime="{esc(edition.issued)}">{esc(display_date(lang, edition.issued))}</time>'
        if edition and edition.issued else ""
    )
    provenance = esc(t(f"{number(base)} from the retained export", f"{number(base)} aus dem erhaltenen Export"))
    if extra:
        provenance += " · " + link(
            prefix + "/place-snapshot",
            t(f"{number(extra)} from the Leipzig place retrieval", f"{number(extra)} aus dem Leipziger Ortsabruf"),
        )
    archive_links = (
        link(prefix + "/downloads", t("Download the data", "Daten herunterladen")),
        link(prefix + "/api", t("Use the API", "API verwenden")),
        link(prefix + "/citation", t("Cite the data", "Daten zitieren")),
    )
    total = t("original identifiers", "Originalkennungen")
    title = t("The Leipzig musiXplora dataset", "Der Leipziger musiXplora-Datenbestand")
    body = f"""
    <div class="landing">
      <section class="landing-hero" aria-labelledby="landing-title">
        <div class="landing-intro">
          <h1 id="landing-title">{esc(title)}</h1>
          <p class="landing-lede">{t(
              "People, instruments, places and sources in music history, with documented relationships and references.",
              "Personen, Instrumente, Orte und Quellen der Musikgeschichte mit dokumentierten Beziehungen und Nachweisen.",
          )}</p>
          {search_form(lang, label=t("Search the dataset", "Bestand durchsuchen"))}
          <div class="landing-queries"><span>{t("Try", "Suchbeispiele")}</span>{queries}</div>
          <nav class="landing-shortcuts" aria-label="{t('Quick access', 'Direktzugang')}">
            {link("#landing-browse", t("Browse by type", "Nach Eintragstyp"))}
            {link("#landing-edition", t("Data access", "Datenzugang"))}
          </nav>
        </div>
        <figure class="landing-art">
          <picture>
            <source srcset="/web/ariston-4020101.webp" type="image/webp">
            <img src="/web/ariston-4020101.jpg" width="1438" height="1440" fetchpriority="high"
                 alt="{t('Perforated cardboard disc with concentric tracks and a printed label', 'Gelochte Pappplatte mit konzentrischen Spuren und bedrucktem Etikett')}">
          </picture>
          <figcaption>
            <strong>{link(prefix + "/id/4020101", "Loreley Ich weiss nicht")}</strong>
            <span>{t("Ariston cardboard disc", "Ariston-Pappplatte")} · {link(prefix + "/about#photo", "DISKOS · CC BY-SA 4.0")}</span>
          </figcaption>
        </figure>
      </section>
      <section class="landing-browse" aria-labelledby="landing-browse">
        <div class="landing-heading">
          <h2 id="landing-browse">{t("Browse by record type", "Bestand nach Eintragstyp")}</h2>
          <p><strong>{number(base + extra)}</strong> {total}</p>
        </div>
        <ul class="landing-families">{families}</ul>
      </section>
      <section class="landing-research" aria-labelledby="landing-records">
        <h2 id="landing-records">{t("Research examples", "Recherchebeispiele")}</h2>
        <ul class="landing-featured">{featured}</ul>
        <nav aria-label="{t('More research tools', 'Weitere Recherchewerkzeuge')}">
          <ul class="landing-tools">{tools}</ul>
        </nav>
      </section>
      <section class="landing-edition" aria-labelledby="landing-edition">
        <div>
          <h2 id="landing-edition">{t("Data access", "Datenzugang")}</h2>
          <p>{esc(edition_title)}{issue_date}</p><p>{provenance}</p>
        </div>
        <nav aria-label="{t('Data edition resources', 'Zugänge zur Datenausgabe')}">{''.join(archive_links)}</nav>
      </section>
    </div>"""
    return page(lang, title, body,
                metadata='<link rel="stylesheet" href="/web/landing.css?v=4">')


def pager(lang, path, p, cursor, limit, more):
    links = []
    if cursor:
        links.append(
            link(
                page_link(path, p, cursor=max(0, cursor - limit)),
                tr(lang, "Previous page", "Vorherige Seite"),
            )
        )
    if more:
        links.append(
            link(
                page_link(path, p, cursor=cursor + limit),
                tr(lang, "Next page", "Nächste Seite"),
            )
        )
    return '<nav class="pager">' + "".join(links) + "</nav>" if links else ""


def search_count(lang, count):
    result = format(count, ",")
    return result.replace(",", ".") if lang == "de" else result


def search_refinement(lang, p, summary):
    """Compact, server-rendered filter links that work with or without JavaScript."""
    from resources import registry, scheme_name

    t = lambda a, b: tr(lang, a, b)
    path = "/" + lang + "/search"
    base = {key: value for key, value in p.items() if key not in ("cursor", "concept", "concepts")}
    active = set(selected_concepts(p))
    registry = registry()

    def label(identifier):
        terms = registry.get(identifier, {}).get("labels", {})
        return terms.get(lang) or terms.get("de") or identifier.rsplit("/", 1)[-1]

    def change(concepts=active, **overrides):
        return page_link(path, base, concepts=",".join(sorted(concepts)), **overrides)

    def chip(title, href):
        name = t("Remove filter: ", "Filter entfernen: ") + title
        return '<li>' + link(href, title + " ×", ' aria-label="' + esc(name) + '"') + '</li>'

    chips = [
        chip(label(identifier), change(active - {identifier}))
        for identifier in sorted(active)
    ]
    if current_wording := p.get("wording"):
        chips.append(chip(current_wording, change(wording=None)))
    if p.get("sampling"):
        chips.append(chip(t("Sampling metadata available", "Metadaten zu Klangaufnahmen vorhanden"), change(sampling=None)))
    active_html = (
        '<ul class="search-active" aria-label="' + t("Selected filters", "Ausgewählte Filter") + '">'
        + "".join(chips) + '</ul>' if chips else ""
    )

    def option(title, count, href):
        text = esc(title) + ' <span class="search-facet-count">' + search_count(lang, count) + '</span>'
        tagged = '<a href="' + esc(href) + '">' + text + '</a>' if href else text
        return "<li>" + tagged + "</li>"

    groups = []
    for scheme, choices in summary["concepts"].items():
        rows = []
        for item in choices:
            identifier = item["id"]
            remaining = active - {identifier} if identifier in active else active | {identifier}
            text = label(identifier) + (" ✓" if identifier in active else "")
            rows.append(option(text, item["count"], change(remaining) if len(remaining) <= 6 else None))
        groups.append(
            "<section><h3>" + esc(scheme_name(lang, scheme)) + "</h3><ul>" + "".join(rows) + "</ul></section>"
        )
    if summary["wording"]:
        groups.append(
            "<section><h3>" + t("Historical wording", "Historischer Wortlaut") + "</h3><ul>"
            + "".join(
                option(item["literal"] + (" ✓" if item["literal"] == current_wording else ""), item["count"],
                       change(wording=None if item["literal"] == current_wording else item["literal"]))
                for item in summary["wording"]
            )
            + "</ul></section>"
        )
    if not p.get("sampling") and summary.get("sampling"):
        groups.append(
            "<section><h3>" + t("Sound recordings", "Klangaufnahmen") + "</h3><ul>"
            + option(t("Sampling metadata available", "Metadaten zu Klangaufnahmen vorhanden"),
                     summary["sampling"], change(sampling="1"))
            + "</ul></section>"
        )
    if not groups:
        return active_html
    guidance = ""
    if summary["concepts"]:
        all_terms = p.get("match") == "all"
        meaning = (t("All selected concepts must match.", "Alle ausgewählten Begriffe müssen zutreffen.")
                   if all_terms else
                   t("Terms within one vocabulary are alternatives. Different vocabularies are combined.",
                     "Begriffe innerhalb eines Vokabulars sind Alternativen. Verschiedene Vokabulare werden kombiniert."))
        guidance = '<p class="meta">' + meaning
        if len({identifier.split("/")[2] for identifier in active}) < len(active):
            toggle = (t("Allow alternatives", "Alternativen zulassen") if all_terms else
                      t("Match all selected concepts", "Alle ausgewählten Begriffe verlangen"))
            guidance += " " + link(change(match=None if all_terms else "all"), toggle)
        guidance += "</p>"
    return (
        active_html + '<details class="search-refine"' + (" open" if chips else "") + '><summary>'
        + t("Refine results", "Treffer eingrenzen") + '</summary>' + guidance
        + '<div class="search-facets">' + "".join(groups) + "</div></details>"
    )


def search(lang, p, rows, cursor, limit, more, *, summary=None, extras="", advanced=None):
    from advanced_search import render as advanced_filters, status_label

    t = lambda a, b: tr(lang, a, b)
    content = (
        "<h1>" + t("Catalogue search", "Katalogsuche") + "</h1>"
        + search_form(lang, p, True, summary["types"] if summary is not None else None)
    )
    if summary is not None:
        content += search_refinement(lang, p, summary)
        if advanced:
            content += advanced_filters(lang, p, advanced)
        total = summary["total"]
        content += '<p class="search-total meta" data-search-count="' + str(total) + '"><strong>'
        content += search_count(lang, total) + " " + (
            t("result", "Treffer") if total == 1 else t("results", "Treffer")
        ) + "</strong>"
        if rows and (cursor or len(rows) < total):
            content += " · " + t("Showing ", "Angezeigt ") + search_count(lang, cursor + 1)
            content += "–" + search_count(lang, cursor + len(rows))
        content += "</p>"
    if extras:
        content += (
            '<details class="search-research-actions" data-search-research><summary>'
            + t("Research tools", "Recherchewerkzeuge") + "</summary>"
            + '<div class="search-research-body">' + extras + "</div></details>"
        )
    for family, records in groupby(rows, key=lambda row: row["type"]):
        heading = tr(lang, *FAMILY_HEADINGS[family])
        if summary is not None:
            heading += " · " + search_count(lang, summary["types"][family])
        items = []
        for record in records:
            status = record.get("record_status", "master")
            original = record["id"]
            record_label = record["label"]
            classification = esc(word(lang, family))
            if status != "master":
                classification = '<span class="search-record-status">' + esc(status_label(lang, status)) + "</span>"
            items.append(
                '<li data-record-id="' + esc(original) + '" data-record-label="' + esc(record_label)
                + '" data-record-type="' + esc(family) + '" data-record-status="' + esc(status) + '">'
                + entity_link(lang, record)
                + "<small>" + classification
                + (" · " + esc(original) if original != record_label else "") + "</small></li>"
            )
        lines = "".join(items)
        content += (
            '<section class="result-group" aria-labelledby="group-' + esc(family) + '">'
            + '<h2 id="group-' + esc(family) + '">' + esc(heading) + '</h2><ul class="rows">'
            + lines + "</ul></section>"
        )
    if not rows:
        content += "<p>" + t("No matching records.", "Keine passenden Einträge.") + "</p>"
    return page(
        lang, t("Search", "Suche"),
        content + pager(lang, "/" + lang + "/search", p, cursor, limit, more),
        "/search", p,
    )


def simple(lang, v):
    if isinstance(v, dict):
        if "id" in v and "type" in v and "label" in v:
            return entity_link(lang, v)
        return " · ".join(
            esc(word(lang, k)) + ": " + simple(lang, x)
            for k, x in v.items()
            if k not in ("evidence", "controlled_term") and x is not None
        )
    if isinstance(v, list):
        return " · ".join(simple(lang, x) for x in v)
    if isinstance(v, str) and v.startswith(("https://", "http://")):
        return external_link(v)
    return esc(v)


def edition_label(lang, edition, is_current=None):
    if is_current is None:
        prefix = tr(lang, "edition ", "Datenausgabe ")
    elif is_current:
        prefix = tr(lang, "Current edition: ", "Aktuelle Datenausgabe: ")
    else:
        prefix = tr(lang, "Archived edition: ", "Archivierte Datenausgabe: ")
    label = prefix + str(edition.number or edition.id)
    if edition.issued:
        label += " (" + display_date(lang, edition.issued) + ")"
    return label


def display_date(lang, value):
    issued = date.fromisoformat(value)
    months = tr(
        lang,
        "January February March April May June July August September October November December",
        "Januar Februar März April Mai Juni Juli August September Oktober November Dezember",
    )
    day = str(issued.day) + ("." if lang == "de" else "")
    return f"{day} {months.split()[issued.month - 1]} {issued.year}"


def edition_context(lang, edition, path, query, is_current):
    label = edition_label(lang, edition, is_current)
    body = "<span>" + esc(label) + "</span>"
    if not is_current:
        params = {
            key: value
            for key, value in query.items()
            if key not in {"release", "supplement", "version"}
        }
        body += " " + link(
            page_link(path, params),
            tr(lang, "Open the current edition", "Aktuelle Datenausgabe öffnen"),
            " data-current",
        )
    return '<div class="edition-context">' + body + "</div>"


def ris_link(lang, title, url, edition, ident, source):
    fields = [
        ("TY", "DATA"),
        ("TI", title),
        ("PB", "openMusiXplora"),
        ("ET", str(edition.number or edition.id)),
    ]
    if urlsplit(url).path.endswith("/downloads"):
        fields.append(("AU", "Ukolov, Dominik"))
    else:
        fields.append(("N1", tr(lang, "Data edition prepared by Dominik Ukolov.", "Datenausgabe bearbeitet von Dominik Ukolov.")))
    if edition.issued:
        fields.extend(
            [("PY", edition.issued[:4]), ("DA", edition.issued.replace("-", "/") + "/")]
        )
    if ident:
        fields.append(("NV", ident))
    if source:
        fields.append(("N1", source))
    if doi := edition.version_doi:
        if urlsplit(url).path.endswith("/downloads"):
            fields.append(("DO", doi))
        else:
            fields.append(("N1", tr(lang, "Data edition DOI", "DOI der Datenausgabe") + " " + doi))
    fields.append(("UR", url))
    # One physical line per field, including when the source label spans multiple lines.
    records = [
        tag + "  - " + re.sub(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]+", " ", value)
        for tag, value in fields
    ]
    records.append("ER  -")
    data = "data:application/x-research-info-systems;charset=utf-8," + quote(
        "\r\n".join(records) + "\r\n", safe=""
    )
    tail = ident or urlsplit(url).path.rsplit("/", 1)[-1]
    name = re.sub("[^A-Za-z0-9_-]+", "-", tail).strip("-")[:48] or "record"
    return link(
        data,
        tr(lang, "Download RIS", "RIS-Datei herunterladen"),
        ' download="openMusiXplora-'
        + esc(name)
        + "-v"
        + esc(edition.selector)
        + '.ris"',
    )


def citation_panel(lang, title, path, heading, ident=None, source=None):
    from editions import citation_url, current

    url = citation_url(path)
    edition = current()
    fields = [title]
    if ident:
        fields.append("musiXplora " + ident)
    if source:
        fields.append(source)
    if urlsplit(url).path.endswith("/downloads"):
        citation = "Ukolov, Dominik. " + ". ".join(fields) + ". " + edition_label(lang, edition) + ". "
    else:
        citation = (". ".join(fields) + ". In: openMusiXplora, " + edition_label(lang, edition) + ". "
                    + tr(lang, "Data edition prepared by Dominik Ukolov. ", "Datenausgabe bearbeitet von Dominik Ukolov. "))
    return (
        '<details class="citation" id="citation"><summary>'
        + esc(heading)
        + '</summary><div class="citation-body"><p data-citation-text>'
        + esc(citation)
        + link(url.removeprefix(ORIGIN), url)
        + (". " + tr(lang, "Data edition DOI", "DOI der Datenausgabe") + " "
           + link("https://doi.org/" + edition.version_doi, edition.version_doi) if edition.version_doi else "")
        + '</p><div class="citation-actions"><button type="button" hidden data-copy-citation>'
        + tr(lang, "Copy citation", "Zitierangabe kopieren")
        + "</button>"
        + ris_link(lang, title, url, edition, ident, source)
        + link(
            "/" + lang + "/citation",
            tr(
                lang,
                "About citations and editions",
                "Hinweise zu Zitation und Datenausgaben",
            ),
        )
        + '</div><span role="status" data-copy-status></span></div></details>'
    )


def citation_metadata(title, path, ident=None, source=None):
    """Metadata for the cited dataset or record, shared by both reading languages."""
    from editions import current, citation_url

    edition = current()
    url = citation_url(path)
    return dataset_metadata(
        title, url, str(edition.number or edition.id), edition.issued, ident, source
    )


def dataset_metadata(title, url, version, issued=None, ident=None, source=None):
    fields = {
        "DC.type": "Dataset",
        "DC.creator": "Ukolov, Dominik" if urlsplit(url).path.endswith("/downloads") else None,
        "DC.title": title,
        "DC.publisher": "openMusiXplora",
        "DC.date": issued,
        "DC.identifier": url,
        "DC.source": source,
        "z.versionNumber": version,
        "z.extra": source,
        "z.identifier": ident,
        "z.repository": "openMusiXplora",
        "citation_public_url": url,
    }
    return (
        '<link rel="cite-as" href="'
        + esc(url)
        + '">'
        + "".join(
            '<meta name="' + name + '" content="' + esc(value) + '">'
            for name, value in fields.items()
            if value
        )
    )


def record_reference(lang, doc):
    source = None
    if doc["record_status"] == "snapshot_reference":
        source = tr(
            lang,
            "Leipzig API retrieval, 13 July 2026",
            "Abruf der Leipziger API vom 13. Juli 2026",
        )
    return dict(
        title=doc["label"],
        path="/id/" + part(doc["id"]),
        ident=doc["id"],
        source=source,
    )


def record_citation(lang, doc):
    return citation_panel(
        lang,
        **record_reference(lang, doc),
        heading=tr(lang, "Cite this record", "Diesen Eintrag zitieren"),
    )


def history_notice(lang, doc):
    entry = doc.get("catalogue_history")
    if not entry:
        return ""
    status = {
        "withdrawn": tr(
            lang, "Withdrawn catalogue record", "Zurückgezogener Katalogeintrag"
        ),
        "merged": tr(
            lang,
            "Merged catalogue record",
            "Mit einem anderen Eintrag zusammengeführter Katalogeintrag",
        ),
    }[entry["status"]]
    links = []
    if re.fullmatch(r"/version/[A-Za-z0-9-]+/id/[^/?#]+", entry.get("previous", "")):
        links.append(
            link(entry["previous"], tr(lang, "Previous record", "Frühere Fassung"))
        )
    if re.fullmatch(r"/id/[^/?#]+", entry.get("replacement", "")):
        links.append(
            link(entry["replacement"], tr(lang, "Successor record", "Nachfolgeeintrag"))
        )
    return (
        '<aside class="notice"><strong>'
        + esc(status)
        + "</strong><p>"
        + esc(entry["reason"][lang])
        + "</p>"
        + " · ".join(links)
        + "</aside>"
    )


def source_html_url(lang, href):
    if href.startswith("/api/v1/evidence/") or href.startswith(
        "/api/v1/place-snapshot/places/"
    ):
        return "/" + lang + href.removeprefix("/api/v1")
    return None


def evidence_links(lang, row, categories=None):
    references = {}
    for href in row.get("evidence", []):
        if not isinstance(href, str) or not (url := source_html_url(lang, href)):
            continue
        key = href.rsplit("/", 1)[-1]
        if "/place-snapshot/" in href:
            label = tr(lang, "Place response · ", "Ortsabfrage · ") + (
                categories or {}
            ).get(href, key)
        elif re.fullmatch(r"[0-9a-f]+-[0-9]+", key):
            token, number = key.split("-")
            category = (categories or {}).get(token)
            label = (
                (collection_label(lang, category) + " · " if category else "")
                + tr(lang, "Row ", "Zeile ")
                + number
            )
        else:
            label = (
                collection_label(lang, "Editorial contribution")
                if key.startswith("editorial-")
                else tr(lang, "Catalogue source", "Katalogquelle")
            )
        references[url] = link(url, label)
    if not references:
        return ""
    title = (
        tr(lang, "Source reference", "Quellennachweis")
        if len(references) == 1
        else tr(lang, "Source references", "Quellennachweise")
        + " ("
        + str(len(references))
        + ")"
    )
    return (
        ' <details class="sources"><summary>'
        + title
        + "</summary>"
        + " · ".join(references.values())
        + "</details>"
    )


def displayed(lang, a):
    ct = a.get("controlled_term") or {}
    typ = (
        a.get("type") or a.get("component") or a.get("category") or a.get("role") or ""
    )
    label = word(lang, typ)
    if a.get("scheme") and "value" in a:
        u = a.get("uri", "")
        return esc(a.get("label") or a["scheme"]), link(u, a["value"]) if urlsplit(
            u
        ).scheme in ("http", "https") else esc(a["value"])
    if typ in ("external_reference", "media_reference") and a.get("uri"):
        result = external_link(a["uri"], a.get("label") or a["uri"])
        if a.get("credit"):
            result += " · " + esc(a["credit"])
        return esc(label), result
    if typ == "citation" and a.get("urls"):
        values = [esc(v) for v in a.get("titles", [])]
        values.extend(external_link(u) for u in a["urls"])
        return esc(label), " · ".join(values)
    if typ == "event_statement":
        role = term_html(lang, ct) if ct else esc(a.get("source_role", ""))
        if ct and a.get("source_role") and a["source_role"] not in ct.get("labels", {}).values():
            role += " <small>(" + esc(a["source_role"]) + ")</small>"
        details = [role]
        if a.get("place_label"):
            details.append(geographic_reference(lang, a["place_label"], a.get("place")))
        dates = [esc(row.get("source_value") or row.get("value") or "") for row in a.get("dates", ())]
        if dates := [value for value in dates if value]:
            details.append(" – ".join(dates))
        if level := a.get("source_level"):
            details.append(esc(word(lang, "source_level")) + " " + esc(level))
        return esc(label), " · ".join(value for value in details if value)
    if typ == "property" and a.get("label"):
        label = ct.get("labels", {}).get(lang) or a.get("source_label") or a["label"]
    chosen = a.get("value", a.get("source_value", a.get("label", a.get("code"))))
    if a.get("place") and a.get("label"):
        result = geographic_reference(lang, a["label"], a["place"])
    elif a.get("component"):
        result = esc(chosen or "")
        if ct:
            result += " <small>(" + term_html(lang, ct) + ")</small>"
    elif (
        ct
        and typ not in ("property", "historical_occupation_or_title")
        and not (a.get("role") and "label" in a)
    ):
        result = term_html(lang, ct)
    elif chosen not in (None, ""):
        result = simple(lang, chosen)
    else:
        result = simple(
            lang,
            {
                k: v
                for k, v in a.items()
                if k not in ("type", "category", "evidence", "controlled_term", "event")
            },
        )
    if a.get("unit"):
        result += " " + esc(a["unit"])
    if a.get("source_value") and a.get("source_value") != chosen:
        result += " <small>(" + esc(a["source_value"]) + ")</small>"
    if a.get("role") and a.get("label") and ct:
        label = ct.get("labels", {}).get(lang, ct.get("label", label))
    if typ == "property" and isinstance(a.get("event"), str):
        match = re.fullmatch(r"/(?:version/[A-Za-z0-9-]+/)?api/v1/entities/([^/?#]+)", a["event"])
        if match:
            destination = "/" + lang + "/id/" + match.group(1)
            context = link(destination, tr(lang, "Related event", "Zugehöriges Ereignis"))
            result = result + " · " + context if result else context
    return esc(label), result


def geographic_reference(lang, wording, place):
    if not place:
        return esc(wording)
    anchor = entity_link(lang, {**place, "label": wording})
    if place["binding"] == "exact_name":
        anchor += " <small>(" + tr(lang, "matched by name", "über Ortsnamen zugeordnet") + ")</small>"
    return anchor + evidence_links(lang, place)


def relationship_overview_mount(lang, identifier):
    from editions import current, pin_url

    edition = current()
    scope = lambda url: pin_url(url, edition.selector) if edition else url
    record_base = "/" + lang + "/id/"
    values = {
        "overview": scope("/api/v1/entities/" + part(identifier) + "/relationship-overview"),
        "record-base": scope(record_base),
        "all": scope(record_base + part(identifier) + "/relationships"),
    }
    return '<div id="relationship-overview"' + "".join(
        ' data-relationship-' + name + '="' + esc(url) + '"' for name, url in values.items()
    ) + '></div>'


def record_formats(lang, ident, archived=()):
    from editions import current
    from graph_distributions import file_url

    t = lambda en, de: tr(lang, en, de)
    api = "/api/v1/entities/" + part(ident)
    formats = [
        (api, t("API record summary (JSON)", "Eintragsprofil der API (JSON)")),
        (api + ".jsonld", t("Record description in JSON-LD (Schema.org)", "Eintragsbeschreibung in JSON-LD (Schema.org)")),
    ]
    copies = {item["format"]: item for item in archived if item.get("delivery") == "edition-copy"}
    edition = current()
    if edition and edition.number:
        formats.extend(
            (file_url(kind, ident, edition.number).removeprefix(ORIGIN), label)
            for kind, label in (
                ("modon", t("Exchange graph using MODAVIS-ON and OMARO (JSON-LD)",
                            "Austauschgraph mit MODAVIS-ON und OMARO (JSON-LD)")),
                ("cidoc-crm", t("CIDOC CRM graph (Turtle)", "CIDOC-CRM-Graph (Turtle)")),
            ) if kind not in copies
        )
    if archived:
        labels = {
            "native-json": t("Archived record on Zenodo (JSON)", "Archivierter Datensatz auf Zenodo (JSON)"),
            "cidoc-crm": t("Archived CIDOC CRM graph on Zenodo (Turtle)", "Archivierter CIDOC-CRM-Graph auf Zenodo (Turtle)"),
            "modon": t("Archived MODAVIS-ON / OMARO graph on Zenodo (JSON-LD)",
                       "Archivierter MODAVIS-ON-/OMARO-Graph auf Zenodo (JSON-LD)"),
        }
        formats.extend((item["url"], labels[item["format"]]) for item in archived if item["format"] not in copies)
    local_links = []
    for kind, item in copies.items():
        name = "CIDOC CRM (Turtle)" if kind == "cidoc-crm" else "MODAVIS-ON / OMARO (JSON-LD)"
        label = name + t(" · copy from the data edition", " · Kopie aus der Datenausgabe")
        local_links.append("<li>" + link(item["url"], label) + " · "
                           + link(item["archive_url"], t("Zenodo ZIP", "ZIP-Datei auf Zenodo"))
                           + " · <code>" + esc(item["member_path"]) + "</code></li>")
    return (
        '<details class="record-formats"><summary>' + t("Data formats", "Datenformate") + "</summary><ul>"
        + "".join("<li>" + link(url, label) + "</li>" for url, label in formats)
        + "".join(local_links) + "</ul></details>"
    )


def navigator_evidence_label(url):
    address = urlsplit(url)
    authority = {"d-nb.info": "GND", "www.wikidata.org": "Wikidata", "viaf.org": "VIAF"}
    if navigator_links.EXTERNAL_AUTHORITY.fullmatch(url):
        return authority[address.hostname] + " " + address.path.rsplit("/", 1)[-1]
    return address.hostname.removeprefix("www.")


def navigator_panel(lang, doc):
    refs = doc.get("external_concordance", {}).get("items", [])
    items = navigator_links.display_items(doc, refs)
    if not items:
        return ""
    t = lambda en, de: tr(lang, en, de)
    rows = []
    for item in items:
        labels = {"identity": t("Open in MODAVIS Navigator", "Im MODAVIS Navigator öffnen"),
                  "geographic-context": t("Geographic context in Navigator", "Räumlicher Zusammenhang im Navigator"),
                  "enclosing-area": t("Organs in the surrounding administrative area", "Orgelbestand im übergeordneten Verwaltungsgebiet")}
        actor = item.get("person_profile")
        if actor or item.get("method") == navigator_links.LEDGER_METHOD:
            identifier = t("MODAVIS identifier", "MODAVIS-Kennung")
            entry = link(item["w3id"], identifier + " · " + item["target_id"])
            if actor:
                title = t("Person and organ records", "Person und Orgelnachweise")
                entry += "<p>" + link(actor["navigator_url"], title + " · " + actor["target_label"])
                if actor["target_id"] != item["target_id"]:
                    entry += " · " + link(actor["w3id"], t("Profile identifier", "Kennung des Profils") + " · " + actor["target_id"])
                entry += "</p>"
        else:
            entry = link(item["navigator_url"], labels[item["relation"]] + " · " + item["target_label"])
            if item.get("w3id"):
                entry += " · " + link(item["w3id"], "W3ID " + item["target_id"])
        if alternate := item.get("additional_area_views"):
            more = t("Further organ records for this city", "Weitere Orgelnachweise für diese Stadt")
            for number, area in enumerate(alternate, 1):
                suffix = f" ({number}/{len(alternate)})" if len(alternate) > 1 else ""
                entry += "<p>" + link(area["navigator_url"], more + suffix) + "</p>"
        if q := item.get("qualification"):
            entry += ('<p class="navigator-qualification">' + esc(q["note"][lang]) + " "
                      + link(q["authority"], "GND") + " · "
                      + link(q["assessment"], t("POD attribution assessment", "Werkzuschreibungen im POD")) + "</p>")
        if notes := item.get("authority_qualifications"):
            entry += "<details><summary>" + t("Notes on external identifiers", "Hinweise zu externen Identifikatoren") + "</summary><ul>"
            for note in notes:
                urls = dict.fromkeys([note["authority"], *note["references"]])
                sources = " · ".join(link(url, navigator_evidence_label(url)) for url in urls)
                entry += "<li>" + esc(note["note"][lang]) + " " + sources + "</li>"
            entry += "</ul></details>"
        rows.append("<li>" + entry + "</li>")
    return '<section class="record-navigator"><h2>MODAVIS Navigator</h2><ul class="rows">' + "".join(rows) + "</ul></section>"


def record(lang, d, relations=None, categories=None, *, graph_enabled=False, research="", place_memberships=""):
    import chronology
    from scholarship import annotation_html
    from editions import current
    from guides import HISTORIC_DOIS, record_media
    t = lambda a, b: tr(lang, a, b)
    ident = d["id"]
    path = "/id/" + part(ident)
    body = (
        '<article class="record"><p class="crumb">'
        + link("/" + lang + "/search", t("Catalogue", "Katalog"))
        + " / "
        + esc(word(lang, d["type"]))
        + '</p><div class="rec-head"><h1>'
        + esc(d["label"])
        + '</h1><div class="meta">'
        + esc(word(lang, d["type"]))
        + " · musiXplora "
        + esc(ident)
        + "</div>"
        + (
            '<p class="record-graph-link">' + link(
                page_link("/" + lang + "/visualizations/graph", {"focus": ident}),
                t("Explore relationships", "Beziehungen erkunden"),
            ) + "</p>" if graph_enabled and relations else ""
        )
        + record_citation(lang, d)
        + "</div>"
        + history_notice(lang, d)
    )
    if d.get("media_availability", {}).get("file_in_release") is False:
        note = (
            t(
                "The catalogue describes this recording. This edition contains its metadata only.",
                "Der Katalog beschreibt diese Aufnahme. Die Datenausgabe enthält die zugehörigen Metadaten.",
            )
            if d["type"] == "Sound"
            else t(
                "This record describes a piano-roll scan. The image file is missing from the surviving export.",
                "Der Katalogeintrag beschreibt den Scan einer Notenrolle. Die Bilddatei fehlt im erhaltenen Export.",
            )
        )
        body += '<p class="notice">' + note + "</p>"
    if d["record_status"] == "reference_only":
        body += (
            '<p class="notice">'
            + t(
                "This identifier occurs in another record. A separate catalogue entry has not survived in this export.",
                "Diese Kennung ist durch einen Verweis belegt. Ein eigener Katalogeintrag ist im erhaltenen Export nicht überliefert.",
            )
            + "</p>"
        )
    body += (
        '<nav class="tabs" aria-label="' + t("Record sections", "Abschnitte des Eintrags") + '">'
        + "".join(link("/" + lang + path + "/" + s, word(lang, s)) for s in SECTIONS)
        + "</nav>"
        + record_formats(lang, ident, d.get("archived_representations", ()))
    )
    edition = current()
    if edition and edition.number:
        body += record_media(lang, ident, edition.number)
    body += navigator_panel(lang, d)
    body += annotation_html(lang, d.get("editorial_notes", []))
    body += chronology.html(d.get("dates", []), lang)
    for key in ("names", "dates", "classifications", "places", "facts", "identifiers"):
        if not d.get(key):
            continue
        body += "<h2>" + word(lang, key) + '</h2><dl class="facts">'
        for row in d[key]:
            k, v = displayed(lang, row)
            body += (
                "<dt>"
                + k
                + "</dt><dd>"
                + v
                + evidence_links(lang, row, categories)
                + "</dd>"
            )
        body += "</dl>"
        if d.get(key + "_count", 0) > len(d[key]):
            body += link(
                "/"
                + lang
                + path
                + "/"
                + ("identifiers" if key == "identifiers" else "statements"),
                t("See all entries", "Alle Angaben anzeigen"),
            )
    body += place_memberships
    if (related := d["links"].get("place_snapshot")) and not place_memberships:
        body += (
            "<h2>"
            + t("Leipzig API retrieval", "Abruf der Leipziger API")
            + "</h2><p>"
            + link(
                "/" + lang + related.removeprefix("/api/v1"),
                t(
                    "Place associations recorded on 13 July 2026",
                    "Ortsbezüge aus dem Abruf vom 13. Juli 2026",
                ),
            )
            + "</p>"
        )
    if d["type"] == "Place" and d["record_status"] == "master" and not any(c in d["label"] for c in "*%_"):
        name_search = page_link("/" + lang + "/search/fields", {"field1": "place", "value1": d["label"]})
        body += "<p>" + link(
            name_search,
            t("Find people whose records use this place name", "Personeneinträge mit dieser Ortsbezeichnung suchen"),
        ) + "</p>"
    references = d.get("external_concordance", {}).get("items", [])
    linked_targets = navigator_links.target_ids(navigator_links.display_items(d, references))
    references = [row for row in references if row.get("scheme") != "modavis-actor" or row.get("value") not in linked_targets]
    historic_doi = HISTORIC_DOIS.get(ident)
    if references or historic_doi:
        body += "<h2>" + t("Related catalogue records and historical deposits",
                            "Verknüpfte Katalogeinträge und historische Veröffentlichungen") + '</h2><ul class="rows">'
        for ref in references:
            if ref["scheme"] == "zenodo-json":
                deposit = re.fullmatch(r"https://zenodo\.org/api/records/([1-9][0-9]*)/files/[^/?#]+/content", ref["uri"])
                publication = None
                if deposit:
                    if historic_doi == "10.5281/zenodo." + deposit.group(1):
                        publication = "https://doi.org/" + historic_doi
                        historic_doi = None
                    else:
                        publication = "https://zenodo.org/records/" + deposit.group(1)
                body += "<li>" + t("Earlier musiXplora publication on Zenodo", "Frühere musiXplora-Veröffentlichung auf Zenodo")
                body += "<small>" + ((link(publication, t("Publication", "Veröffentlichung")) + " · ") if publication else "")
                body += link(ref["uri"], t("Download JSON", "JSON herunterladen"))
                body += " · " + t("Source: musiXplora Zenodo dictionary", "Quelle: musiXplora-Verzeichnis auf Zenodo") + "</small></li>"
            else:
                body += "<li>" + link(ref["uri"], ("MODAVIS · " if ref["scheme"] == "modavis-actor" else "") + ref["value"]) + "</li>"
        if historic_doi:
            body += "<li>" + link("https://doi.org/" + historic_doi, t("Earlier publication on Zenodo", "Frühere Veröffentlichung auf Zenodo")) + "</li>"
        body += "</ul>"
    if relations:
        body += (
            "<h2>"
            + word(lang, "relationships")
            + "</h2>"
            + relationship_overview_mount(lang, ident)
            + relation_list(lang, relations, categories)
            + link(
                "/" + lang + path + "/relationships",
                t("All relationships", "Alle Beziehungen"),
            )
        )
    if research:
        body += '<div class="record-research">' + research + "</div>"
    body += "</article>"
    return page(
        lang,
        d["label"],
        body,
        path,
        metadata=citation_metadata(**record_reference(lang, d)),
    )


def relation_list(lang, items, categories=None):
    out = []
    for item in items:
        ct = item.get("role_term") or item.get("controlled_term")
        role = (
            term_html(lang, ct)
            if ct
            else esc(
                (item.get("source_term") or {}).get("label")
                or item.get("role")
                or word(lang, item["type"])
            )
        )
        subject = entity_link(lang, item["subject"])
        obj = entity_link(lang, item["object"])
        row = (
            subject
            + ' <span aria-hidden="true">›</span><span class="visually-hidden"> '
            + tr(lang, "to", "zu")
            + " </span> "
            + obj
        )
        kind = item.get("controlled_term")
        descriptor = term_html(lang, kind) if kind else role
        if item.get("role_term"):
            counterpart = subject if item.get("direction") == "incoming" else obj
            descriptor += (
                " · "
                + tr(lang, "Role of", "Rolle von")
                + " "
                + counterpart
                + ": "
                + role
            )
        if item.get("term_status") == "unspecified":
            descriptor = tr(lang, "Catalogue link · relationship type unspecified", "Katalogverweis · Beziehungsart nicht angegeben")
        row += "<small>" + descriptor + "</small>"
        if item.get("role") and not item.get("role_term"):
            row += " <small>" + esc(item["role"]) + "</small>"
        out.append("<li>" + row + evidence_links(lang, item, categories) + "</li>")
    return '<ul class="rows">' + "".join(out) + "</ul>"


def section(lang, d, kind, items, p, cursor, limit, more, categories=None):
    path = "/id/" + part(d["id"]) + "/" + kind
    body = (
        '<p class="crumb">'
        + entity_link(lang, d)
        + "</p><h1>"
        + word(lang, kind)
        + "</h1>"
        + record_citation(lang, d)
    )
    if kind == "relationships":
        from scholarship import annotation_html
        body += annotation_html(lang, d.get("editorial_notes", []))
        body += '<p class="meta">' + tr(lang, 'The following links retain the direction recorded in the source.', 'Die folgenden Verweise folgen der in der Quelle überlieferten Richtung.') + '</p>'
    if kind == "evidence":
        body += evidence_intro(lang, d)
    if not items:
        body += (
            "<p>"
            + tr(
                lang,
                "No entries on this page.",
                "Auf dieser Seite liegen keine Angaben vor.",
            )
            + "</p>"
        )
    elif kind == "relationships":
        body += relation_list(lang, items, categories)
    elif kind == "evidence":
        groups = {}
        for row in items:
            title = collection_label(lang, row["collection"])
            url = source_html_url(lang, row["href"])
            if "source_row" in row:
                label = tr(lang, "Row ", "Zeile ") + str(row["source_row"])
            elif "/place-snapshot/" in row["href"]:
                title = tr(
                    lang,
                    "Leipzig place API, 13 July 2026",
                    "Ortsabfragen der Leipziger API vom 13. Juli 2026",
                )
                label = (categories or {}).get(row["href"], row["id"])
            else:
                label = row.get("citation") or row["id"]
            groups.setdefault(title, []).append(link(url, label) if url else esc(label))
        for title, links in groups.items():
            body += "<h2>" + esc(title) + '</h2><ul class="evidence-rows">'
            body += "".join("<li>" + item + "</li>" for item in links) + "</ul>"
    else:
        body += (
            '<dl class="facts">'
            + "".join(
                "<dt>"
                + k
                + "</dt><dd>"
                + v
                + evidence_links(lang, r, categories)
                + "</dd>"
                for r in items
                for k, v in [displayed(lang, r)]
            )
            + "</dl>"
        )
    return page(
        lang,
        word(lang, kind),
        body + pager(lang, "/" + lang + path, p, cursor, limit, more),
        path,
        p,
        metadata=citation_metadata(**record_reference(lang, d)),
    )


COLLECTIONS_DE = {
    "Article metadata": "Artikeldaten",
    "Authority catalogue directory": "Verzeichnis der Normdatenquellen",
    "Authority concordance": "Zuordnung von Normkennungen",
    "Authority link configuration": "Verknüpfung mit Normdatenquellen",
    "Bibliographic metadata": "Bibliografische Angaben",
    "Catalogue association": "Zuordnung im Katalog",
    "Catalogue relationship": "Beziehung im Katalog",
    "Cataloguing vocabulary": "Vokabular zur Erschließung",
    "Contribution vocabulary": "Vokabular zur Mitwirkung",
    "Event description": "Ereignisbeschreibung",
    "Event record": "Ereigniseintrag",
    "External catalogue backlink": "Rückverweis aus einem anderen Katalog",
    "Family name": "Familienname",
    "Family name vocabulary": "Vokabular zu Familiennamen",
    "Given name": "Vorname",
    "Given name vocabulary": "Vokabular zu Vornamen",
    "Historical authority concordance": "Historische Zuordnung von Normkennungen",
    "Historical designation": "Historische Bezeichnung",
    "Historical redirection": "Historische Weiterleitung",
    "Image reference": "Bildverweis",
    "Language": "Sprache",
    "Language vocabulary": "Sprachvokabular",
    "Media catalogue record": "Medieneintrag",
    "Media description": "Medienbeschreibung",
    "Media format vocabulary": "Vokabular zu Medienformaten",
    "Media title or attribution": "Medientitel oder Urheberangabe",
    "Music occupation": "Musikberuf",
    "Music occupation vocabulary": "Vokabular der Musikberufe",
    "Nationality in the catalogue": "Nationalitätsangabe im Katalog",
    "Nationality vocabulary": "Vokabular zu Nationalitätsangaben",
    "Object description": "Objektbeschreibung",
    "Object property": "Objektmerkmal",
    "Object property vocabulary": "Vokabular zu Objektmerkmalen",
    "Object record": "Objekteintrag",
    "Object title": "Objekttitel",
    "Occupation vocabulary": "Berufsvokabular",
    "Organization description": "Beschreibung einer Institution",
    "Organization name": "Name einer Institution",
    "Organization name vocabulary": "Vokabular zu Institutionsnamen",
    "Organization record": "Institutionseintrag",
    "Organization source citation": "Quellenangabe zu einer Institution",
    "Organizational activity": "Tätigkeit einer Institution",
    "Other occupation": "Weitere Tätigkeit",
    "Other organizational activity": "Weitere Tätigkeit einer Institution",
    "Person record": "Personeneintrag",
    "Place name": "Ortsname",
    "Place name vocabulary": "Vokabular zu Ortsnamen",
    "Place record": "Ortseintrag",
    "Place role vocabulary": "Vokabular zu Ortsbezügen",
    "Place statement": "Angabe zu einem Ort",
    "Recorded catalogue check": "Prüfvermerk im Katalog",
    "Recording quality note": "Angabe zur Aufnahmequalität",
    "Recording version": "Fassung einer Aufnahme",
    "Relationship vocabulary": "Vokabular zu Beziehungen",
    "Religious affiliation in the catalogue": "Konfessionsangabe im Katalog",
    "Religious affiliation vocabulary": "Vokabular zu Konfessionsangaben",
    "Resource description": "Ressourcenbeschreibung",
    "Resource record": "Ressourceneintrag",
    "Resource title": "Ressourcentitel",
    "Sector": "Tätigkeitsbereich",
    "Sector vocabulary": "Vokabular zu Tätigkeitsbereichen",
    "Sex classification vocabulary": "Vokabular zu Geschlechtsangaben",
    "Shared media association": "Zuordnung gemeinsam verzeichneter Medien",
    "Sound modulator": "Klangmodulator",
    "Sound record": "Eintrag zu einer Klangaufnahme",
    "Source citation": "Quellenangabe",
    "Work form vocabulary": "Vokabular zu Werkformen",
}


def collection_label(lang, collection):
    return COLLECTIONS_DE.get(collection, collection) if lang == "de" else collection


def evidence_intro(lang, doc):
    if doc["record_status"] == "snapshot_reference":
        explanation = tr(
            lang,
            "These links lead to the place responses retrieved from the Leipzig API on 13 July 2026. Each response lists the name or identifier under its recorded connection to the place.",
            "Die Verweise führen zu den am 13. Juli 2026 abgerufenen Ortsangaben der Leipziger API. In jeder dieser Antworten steht der Name oder die Kennung unter dem jeweils verzeichneten Ortsbezug.",
        )
    else:
        explanation = tr(
            lang,
            "Each reference identifies a row in the surviving Leipzig export. To see which rows support a particular name, date or relationship, open its source reference beside the catalogue statement.",
            "Jeder Nachweis bezeichnet eine Zeile im erhaltenen Leipziger Export. Welche Zeilen einem Namen, einer Datierung oder einer Beziehung zugrunde liegen, zeigt der Quellenverweis direkt bei der jeweiligen Angabe.",
        )
    return (
        "<p>"
        + explanation
        + "</p><p>"
        + link(
            "/" + lang + "/citation#evidence",
            tr(lang, "How to read source references", "Quellennachweise lesen"),
        )
        + "</p>"
    )


def evidence_detail(lang, row):
    t = lambda en, de: tr(lang, en, de)
    key = row["id"]
    path = "/evidence/" + part(key)
    label = collection_label(lang, row["collection"])
    if "source_row" in row:
        label += " · " + t("row ", "Zeile ") + str(row["source_row"])
    body = (
        '<p class="crumb">'
        + link(
            "/" + lang + "/citation#evidence",
            t("Source references", "Quellennachweise"),
        )
        + "</p><h1>"
        + esc(label)
        + '</h1><p class="meta">'
        + esc(key)
        + "</p>"
        + citation_panel(
            lang,
            label,
            path,
            t("Cite this source reference", "Diesen Quellennachweis zitieren"),
            source=key,
        )
    )
    if "source_row" in row:
        body += (
            "<p>"
            + t(
                "This reference locates one row in a file from the Leipzig export. Row numbering starts at zero. The two SHA-256 checksums identify the source file and the bytes of the individual row.",
                "Der Nachweis bezeichnet eine Zeile in einer Datei des Leipziger Exports. Die Zählung beginnt bei null. Die beiden SHA-256-Prüfsummen kennzeichnen die Quelldatei und die gespeicherten Daten der einzelnen Zeile.",
            )
            + '</p><dl class="facts">'
            + "<dt>"
            + t("Source file (SHA-256)", "Quelldatei (SHA-256)")
            + "</dt><dd><code>"
            + esc(row["source_sha256"])
            + "</code></dd>"
            + "<dt>"
            + t("Source row (SHA-256)", "Quellzeile (SHA-256)")
            + "</dt><dd><code>"
            + esc(row["source_row_sha256"])
            + "</code></dd></dl>"
        )
    elif row.get("citation"):
        body += "<p>" + esc(row["citation"]) + "</p>"
    body += (
        "<p>"
        + link(
            "/api/v1" + path, t("Source reference as JSON", "Quellennachweis als JSON")
        )
        + "</p>"
    )
    return page(
        lang, label, body, path, metadata=citation_metadata(label, path, source=key)
    )
