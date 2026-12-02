"""Vocabulary, downloads, source documentation and citation guidance."""

from editions import data_cache, vocabulary_module
import edition_description
from guides import guidance
import json
from catalogue import ORIGIN, part, page_link, folded, integer, search_filters, selected_concepts
from views import (
    citation_metadata,
    display_date,
    page,
    link,
    esc,
    tr,
    pager,
    citation_panel,
    edition_label,
)


SCHEMES = {
    "cataloguing-level": ("Cataloguing level", "Erschließungsgrad"),
    "confession": ("Religious affiliation", "Konfession"),
    "contribution-role": ("Contribution", "Mitwirkung"),
    "forename-type": ("Given name type", "Art des Vornamens"),
    "language-script": ("Language or script", "Sprache oder Schrift"),
    "media-format": ("Media format", "Medienformat"),
    "music-occupation": ("Musical occupation", "Musikberuf"),
    "nationality": ("Nationality", "Nationalität"),
    "object-property": ("Object property", "Objektmerkmal"),
    "organization-name-type": (
        "Institutional name type",
        "Namensart bei Institutionen",
    ),
    "other-occupation": ("Other occupation or status", "Sonstige Tätigkeit oder Stand"),
    "place-name-type": ("Place name type", "Art des Ortsnamens"),
    "place-role": ("Place role", "Ortsbezug"),
    "relationship-role": ("Relationship role", "Rolle in einer Beziehung"),
    "relationship-type": ("Relationship type", "Beziehungsart"),
    "sector": ("Field of activity", "Tätigkeitsbereich"),
    "sex-classification": ("Sex as catalogued", "Geschlechtsangabe im Katalog"),
    "surname-type": ("Family name type", "Art des Familiennamens"),
    "work-form": ("Work form", "Werkform"),
}
FILES = {
    "README.txt": ("Guide to the release", "Hinweise zur Datenausgabe"),
    "catalogue-csv.zip": (
        "Tables for spreadsheets and statistics",
        "Tabellen für Tabellenkalkulation und Statistik",
    ),
    "catalogue.jsonl.gz": (
        "Complete records and their relationships",
        "Vollständige Einträge mit Beziehungen",
    ),
    "catalogue.sqlite.gz": (
        "Database for offline research",
        "Datenbank für die Offline-Recherche",
    ),
    "dataset.json": (
        "Description of the base catalogue export (JSON)",
        "Beschreibung des ursprünglichen Katalogexports (JSON)",
    ),
    "evidence.jsonl.gz": (
        "References to the original source rows",
        "Nachweise der ursprünglichen Quellzeilen",
    ),
    "external-concordance.csv.gz": (
        "Links to MODAVIS and earlier Zenodo deposits (CSV)",
        "Verweise auf MODAVIS und frühere Zenodo-Veröffentlichungen (CSV)",
    ),
    "external-concordance.json": (
        "Source and provenance of the external links (JSON)",
        "Externe Verweise mit Herkunftsnachweisen (JSON)",
    ),
    "relationships.nt.gz": (
        "Knowledge graph (RDF N-Triples)",
        "Wissensgraph (RDF N-Triples)",
    ),
    "static-mirror-kit.zip": (
        "Tools for rebuilding the static website",
        "Werkzeuge zum Erzeugen der statischen Website",
    ),
    "vocabulary.json": (
        "Bilingual controlled vocabulary",
        "Zweisprachiges kontrolliertes Vokabular",
    ),
}
DATA_ACCESS_STYLE = '<link rel="stylesheet" href="/web/data-access.css">'


def scheme_name(lang, key):
    return tr(lang, *SCHEMES[key]) if key in SCHEMES else key


@data_cache("vocabulary")
def registry():
    return {c["id"]: c for c in vocabulary_module().list_concepts()}


@data_cache("vocabulary", size=8)
def term_index(lang):
    entries = []
    for concept in registry().values():
        values = [
            *concept["labels"].values(),
            *(
                alias
                for aliases in concept.get("aliases", {}).values()
                for alias in aliases
            ),
            concept["scheme"],
            str(concept.get("code") or ""),
        ]
        label = (
            concept["labels"].get(lang)
            or concept["labels"].get("de")
            or concept.get("code")
            or ""
        )
        entries.append(
            (concept, label, tuple(folded(v) for v in dict.fromkeys(values)))
        )
    return sorted(entries, key=lambda entry: folded(entry[1]))


def vocabulary_suggestions(lang, query, limit=4):
    """Offer a controlled concept explicitly, alongside ordinary record matches."""
    needle = folded(query.get("q", "").strip())
    if len(needle) < 2 or query.get("field") not in (None, "", "concept"):
        return []
    base = search_filters(query)
    active = set(selected_concepts(base))
    base = {key: value for key, value in base.items() if key not in ("q", "field", "exact", "concepts")}
    options = []
    for concept, label, values in term_index(lang):
        rank = min(
            (0 if value == needle else 1 if value.startswith(needle) else 2
             for value in values if needle in value),
            default=3,
        )
        if rank == 3:
            continue
        identifier = concept["id"]
        selected = active | {identifier}
        if len(selected) <= 6:
            options.append((rank, folded(label), identifier, label, concept, selected))
    items = []
    for _, _, identifier, label, concept, selected in sorted(options)[:limit]:
        items.append({
            "id": identifier,
            "label": label,
            "type_label": scheme_name(lang, concept["scheme"]),
            "href": page_link("/" + lang + "/search", base, concepts=",".join(sorted(selected))),
        })
    return items


def term_results(lang, p):
    t = lambda a, b: tr(lang, a, b)
    q = p.get("q", "").strip()
    if len(q) > 160:
        raise ValueError("Invalid search")
    needle = folded(q)
    scheme = p.get("scheme", "")
    cursor = integer(p, "cursor", 0, 0, 100000)
    matches = [
        (concept, label)
        for concept, label, values in term_index(lang)
        if (not scheme or scheme == concept["scheme"])
        and (not needle or any(needle in value for value in values))
    ]
    total = len(matches)
    count_label = t("concept", "Begriff") if total == 1 else t("concepts", "Begriffe")
    body = f'<div id="vocab-results"><p class="meta" data-vocab-count>{total} {count_label}</p>'
    batch = matches[cursor : cursor + 40]
    if batch:
        body += (
            '<ul class="rows">'
            + "".join(
                "<li>"
                + link("/" + lang + c["id"], label)
                + "<small>"
                + esc(scheme_name(lang, c["scheme"]))
                + " · "
                + esc(c.get("code") or t("no original code", "ohne Originalcode"))
                + "</small></li>"
                for c, label in batch
            )
            + "</ul>"
        )
    return (
        body
        + pager(lang, "/" + lang + "/vocab", p, cursor, 40, total > cursor + 40)
        + "</div>"
    )


def term_page(lang, path, p):
    t = lambda a, b: tr(lang, a, b)
    if path == "/vocab":
        q = p.get("q", "").strip()
        scheme = p.get("scheme", "")
        schemes = sorted({c["scheme"] for c in registry().values()})
        body = (
            "<h1>"
            + t("Controlled vocabulary", "Kontrolliertes Vokabular")
            + "</h1><p>"
            + t(
                "English and German catalogue terms, with original codes and recorded variants. Historical titles are searchable in the catalogue.",
                "Englische und deutsche Katalogbegriffe mit Originalcodes und überlieferten Varianten. Historische Bezeichnungen sind über die Katalogsuche zugänglich.",
            )
            + "</p>"
        )
        body += (
            '<form class="form" data-vocab-search action="/'
            + lang
            + '/vocab" method="get"><label>'
            + t("Find a term", "Begriff suchen")
            + '<input type="search" name="q" maxlength="160" autocomplete="off" aria-controls="vocab-results" value="'
            + esc(q)
            + '"></label><label>'
            + t("Vocabulary", "Vokabular")
            + '<select name="scheme" aria-controls="vocab-results"><option value="">'
            + t("All vocabularies", "Alle Vokabulare")
            + "</option>"
            + "".join(
                "<option"
                + (" selected" if k == scheme else "")
                + ' value="'
                + esc(k)
                + '">'
                + esc(scheme_name(lang, k))
                + "</option>"
                for k in schemes
            )
            + "</select></label><button>"
            + t("Search", "Suchen")
            + "</button></form>"
            + term_results(lang, p)
        )
        return page(lang, t("Vocabulary", "Vokabular"), body, path, p)
    c = registry().get(path)
    if c is None:
        raise KeyError(path)
    label = c["labels"].get(lang) or c["labels"].get("de") or c["id"]
    data = [
        (t("Vocabulary", "Vokabular"), scheme_name(lang, c["scheme"])),
        (t("Original code", "Originalcode"), c.get("code") or "—"),
        (
            "English",
            c["labels"].get("en") or t("Translation pending", "Übersetzung ausstehend"),
        ),
        ("Deutsch", c["labels"].get("de", "")),
    ]
    for k, v in c.get("aliases", {}).items():
        if v:
            data.append((t("Variants", "Varianten") + " (" + k + ")", ", ".join(v)))
    rdf = page_link("/api/v1" + path, {"format": "jsonld"})
    body = (
        '<p class="crumb">'
        + link("/" + lang + "/vocab", t("Vocabulary", "Vokabular"))
        + "</p><h1>"
        + esc(label)
        + '</h1><dl class="facts">'
        + "".join("<dt>" + esc(k) + "</dt><dd>" + esc(v) + "</dd>" for k, v in data)
        + "</dl><p>"
        + link(
            page_link("/" + lang + "/search", {"concept": c["id"]}),
            t("Find catalogue records", "Katalogeinträge suchen"),
        )
        + " · "
        + link("/api/v1" + path, t("API vocabulary record (JSON)", "Begriffseintrag der API (JSON)"))
        + " · "
        + link(rdf, t("Vocabulary graph (JSON-LD)", "Vokabulargraph (JSON-LD)"))
        + '</p><p class="meta">'
        + t(
            "The graph describes the concept in SKOS and includes SKOS-XL labels for source wording where available.",
            "Der Graph beschreibt den Begriff in SKOS. Soweit vorhanden, enthält er SKOS-XL-Bezeichnungen für den überlieferten Wortlaut.",
        )
        + "</p>"
    )
    body += citation_panel(
        lang, label, path, t("Cite this term", "Diesen Begriff zitieren")
    )
    metadata = citation_metadata(label, path)
    metadata += '<link rel="alternate" type="application/ld+json" href="' + esc(rdf) + '">'
    return page(lang, label, body, path, metadata=metadata)


def downloads(lang, cat, registry):
    from editions import current

    t = lambda a, b: tr(lang, a, b)
    edition = current()
    man = cat.manifest()
    description = edition_description.describe(cat, edition)
    places = json.loads(
        (edition.public_data / "place-snapshot-manifest.json").read_bytes()
    )
    title = t("Data releases", "Datenausgaben")
    dataset = t("musiXplora catalogue", "musiXplora-Katalog")
    body = (
        '<div class="data-access"><div class="access-intro"><h1>'
        + title
        + '</h1><p class="access-lead">'
        + t(
            "Download the Leipzig data for analysis and offline use. Each file has a recorded size and SHA-256 checksum.",
            "Der Leipziger Datenbestand steht zur Auswertung und Offline-Nutzung bereit. Für jede Datei sind die Größe und die SHA-256-Prüfsumme angegeben.",
        )
        + "</p>"
        + citation_panel(
            lang,
            dataset,
            "/downloads",
            t("Cite this edition", "Diese Datenausgabe zitieren"),
        )
        + "</div>"
        + '<nav class="access-jumps" aria-label="' + t("On this page", "Auf dieser Seite") + '">'
        + link("#files", t("Download files", "Dateien herunterladen"))
        + link("#place-data", t("Supplementary place data", "Ergänzende Ortsdaten"))
        + link("#editions", t("Edition history", "Verzeichnis der Datenausgaben"))
        + link("#coverage", t("Coverage and credits", "Umfang und Mitwirkende"))
        + "</nav>"
        + '<section class="access-section" id="files"><div class="access-section-head"><h2>'
        + t("Files from the Leipzig data export", "Dateien zum Leipziger Datenexport")
        + '</h2><div class="access-links">'
        + link("/downloads/manifest.json", t("File manifest (JSON)", "Dateiverzeichnis (JSON)"))
        + link("/downloads/SHA256SUMS", t("SHA-256 checksums", "SHA-256-Prüfsummen"))
        + '</div></div><ul class="access-files">'
    )
    for f in man.get("files", []):
        label = FILES.get(
            f["name"],
            ("Historical static distribution of the base export", "Historische statische Fassung des ursprünglichen Datenexports")
            if f["name"].startswith("static-mxp-")
            else (f["name"], f["name"]),
        )
        size = f["bytes"]
        if size >= 1 << 30:
            shown_size = f"{size / (1 << 30):.2f} GiB"
        elif size >= 1 << 20:
            shown_size = f"{size / (1 << 20):.1f} MiB"
        else:
            shown_size = f"{size / (1 << 10):.1f} KiB"
        body += (
            '<li><div>'
            + link("/downloads/" + part(f["name"]), t(*label))
            + "<small><code>" + esc(f["name"]) + "</code></small></div>"
            + '<div class="access-file-spec"><span>'
            + esc(f.get("format", ""))
            + "</span><span>"
            + esc(shown_size.replace(".", ",") if lang == "de" else shown_size)
            + "</span></div></li>"
        )
    body += (
        '</ul><p class="meta">'
        + t("Data export identifier", "Kennung des Datenexports")
        + " <code>" + esc(cat.release) + "</code></p></section>"
    )
    body += (
        '<section class="access-section" id="place-data"><h2>'
        + t("Supplementary place data", "Ergänzende Ortsdaten")
        + '</h2><div class="access-links">'
        + link(
            "/" + lang + "/place-snapshot",
            t("Browse the retrieved places", "Die abgerufenen Orte im Überblick"),
        )
        + link("/downloads/place-snapshot.json", t("Place data (JSON)", "Ortsdaten (JSON)"))
        + link(
            "/downloads/place-snapshot.zip",
            t("Static site supplement (ZIP)", "Ergänzung zur statischen Website (ZIP)"),
        )
        + link("/downloads/place-snapshot-manifest.json", t("Checksums", "Prüfsummen"))
        + '</div><p class="meta">'
        + t("Place data identifier", "Kennung der Ortsdaten")
        + " <code>" + esc(places["version"]) + "</code></p></section>"
    )
    import navigator_links
    if info := navigator_links.installed(edition.id):
        body += ('<section class="access-section"><h2>MODAVIS Navigator</h2><p>'
                 + t("Links to people, places and geographic areas in the MODAVIS Pipe Organ Dataset.",
                     "Verweise auf Personen, Orte und Bezugsräume im MODAVIS Pipe Organ Dataset.")
                 + '</p><div class="access-links">'
                 + link(navigator_links.API + "/" + info["file"], t("Download assignments (JSON)", "Zuordnungen herunterladen (JSON)"))
                 + link(navigator_links.API, t("Version and checksum", "Version und Prüfsumme"))
                 + "</div></section>")
    if edition.package_revisions:
        body += (
            '<section class="access-section"><h2>'
            + t("Revised download files", "Überarbeitete Download-Dateien")
            + "</h2><p>"
            + t(
                "These files contain the same catalogue data in a revised package. Existing citations keep their edition number.",
                "Diese Dateien enthalten denselben Datenbestand in überarbeiteter Form. Für die Zitation gilt weiterhin dieselbe Datenausgabe.",
            )
            + '</p><ul class="rows">'
        )
        for revision in reversed(edition.descriptor()["package_revisions"]):
            body += (
                "<li>"
                + esc(display_date(lang, revision["issued"]))
                + " · "
                + esc(revision["note"][lang])
                + "<small>"
                + link(
                    revision["manifest"],
                    t("Catalogue files and checksums", "Katalogdateien und Prüfsummen"),
                )
                + " · "
                + link(
                    revision["place_manifest"],
                    t("Place files and checksums", "Ortsdaten und Prüfsummen"),
                )
                + "</small></li>"
            )
        body += "</ul></section>"
    body += (
        '<section class="access-section" id="editions"><h2>'
        + t("Edition history", "Verzeichnis der Datenausgaben")
        + '</h2><p>' + t(
            "Further data editions are expected annually. Changes to the research data receive a new edition number. A review without changes is recorded with its date and outcome.",
            "Weitere Datenausgaben sind jährlich vorgesehen. Änderungen an den Forschungsdaten erhalten eine neue Ausgabenummer. Bleibt der Datenstand unverändert, verzeichnet die Editionsgeschichte Datum und Ergebnis der Prüfung."
        ) + '</p><ul class="rows">'
    )
    for item in sorted(
        registry.editions.values(), key=lambda e: e.number or 0, reverse=True
    ):
        label = edition_label(lang, item, is_current=item.id == registry.active.id)
        body += (
            "<li>"
            + link("/version/" + item.selector + "/" + lang + "/downloads", label)
            + (
                "<p>" + esc(item.note[lang]) + "</p>"
                if getattr(item, "note", {}).get(lang)
                else ""
            )
            + "</li>"
        )
    body += "</ul>"
    reviews = getattr(registry, "reviews", [])
    if reviews:
        body += (
            "<h3>"
            + t(
                "Reviews with no changes to the data",
                "Prüfungen ohne Änderung des Datenbestands",
            )
            + '</h3><ul class="rows">'
        )
        for review in sorted(reviews, key=lambda row: row["date"], reverse=True):
            reviewed = registry.editions[review["edition"]]
            body += (
                "<li>"
                + esc(display_date(lang, review["date"]))
                + " · "
                + link(
                    "/version/" + reviewed.selector + "/" + lang + "/downloads",
                    edition_label(lang, reviewed),
                )
                + "<p>"
                + esc(review["note"][lang])
                + "</p></li>"
            )
        body += "</ul>"
    body += "</section>"
    if edition.version_doi or edition.deposit:
        body += '<section class="access-section" id="archive"><h2>Zenodo</h2>'
    if doi := edition.version_doi:
        body += "<p>" + link("https://doi.org/" + doi, t("Archived edition", "Archivierte Datenausgabe")) + "</p>"
    if edition.deposit:
        body += '<ul class="rows">'
        for role, label in (("index", t("Record index", "Datensatzverzeichnis")),
                            ("archive", t("Catalogue records and source references (ZIP)", "Katalogeinträge und Quellennachweise (ZIP)")),
                            ("deposit_guide", t("How to use the deposit", "Wegweiser zu den Archivdateien")),
                            ("deposit_manifest", t("Heritage Deposit Manifest (RO-Crate JSON-LD)", "Heritage Deposit Manifest (RO-Crate, JSON-LD)")),
                            ("collection_index", t("HDM Collection Index (JSONL, gzip)", "HDM Collection Index (JSONL, gzip)"))):
            if role not in edition.deposit["files"]:
                continue
            item = edition.deposit["files"][role]
            body += ("<li>" + link(item["url"], label) + "<small>SHA-256 <code>" + esc(item["sha256"]) + "</code></small></li>")
        body += "</ul>"
    if edition.version_doi or edition.deposit:
        body += "</section>"
    metadata = edition_description.schema_org(description, lang)
    body += (
        edition_description.summary_html(description, lang)
        + '</div><script type="application/ld+json">'
        + json.dumps(metadata, ensure_ascii=False).replace("<", "\\u003c")
        + "</script>"
    )
    return page(
        lang,
        title,
        body,
        "/downloads",
        metadata=DATA_ACCESS_STYLE + citation_metadata(dataset, "/downloads"),
    )


def docs(lang, cat):
    from editions import current, edition_path

    t = lambda a, b: tr(lang, a, b)
    title = t("Catalogue API", "API für den Datenbestand")
    edition = current()

    def example_url(path):
        return edition_path(edition.selector, path) if edition else path

    sections = (
        (t("Find records", "Einträge finden"), (
            ("/api/v1/entities?q=composer&field=concept",
             t("Search by the concept “composer”", "Nach dem Begriff „composer“ suchen")),
            ("/api/v1/entities?q=Concert-Meister&field=historical",
             t("Search by historical wording", "Nach historischem Wortlaut suchen")),
            ("/api/v1/person-matches?scheme=GND&value=119038935",
             t("Look up a GND identifier", "Eine GND-Kennung nachschlagen")),
        )),
        (t("Trace relationships and sources", "Beziehungen und Quellen verfolgen"), (
            ("/api/v1/entities/6033359/relationships",
             t("Participants in a production event", "Beteiligte an einem Herstellungsereignis")),
            ("/api/v1/entities/h2962/identifiers",
             t("Identifiers in other catalogues", "Kennungen in anderen Katalogen")),
            ("/api/v1/activity-selection?person=s4164",
             t("Places and dates associated with an organ builder", "Orte und Datierungen zu einem Orgelbauer")),
            ("/api/v1/place-snapshot/places/1002679",
             t("Leipzig in the July 2026 API retrieval", "Leipzig im API-Abruf vom Juli 2026")),
        )),
        (t("Find vocabulary and edition metadata", "Vokabular und Angaben zur Datenausgabe"), (
            ("/api/v1/vocab/music-occupation/12.01.01.",
             t("Vocabulary concept", "Vokabularbegriff")),
            ("/api/v1/release", t("Edition metadata", "Angaben zur Datenausgabe")),
        )),
    )
    example_path = example_url("/api/v1/entities/a0003")
    body = (
        '<div class="data-access"><div class="access-intro access-api-head"><div><h1>'
        + title
        + '</h1><p class="access-lead">'
        + t(
            "Search the data and retrieve records, relationships and linked data with HTTPS GET requests.",
            "Durchsuchen Sie den Datenbestand und rufen Sie Einträge, Beziehungen und verknüpfte Daten per HTTPS-GET ab.",
        )
        + '</p><p class="meta">'
        + t(
            "Each record retains its original musiXplora identifier. No account or API key is required.",
            "Jeder Eintrag behält seine ursprüngliche musiXplora-Kennung. Ein Konto oder API-Schlüssel ist nicht erforderlich.",
        )
        + '</p><div class="access-links">'
        + link("/openapi.json", "OpenAPI (JSON)")
        + '</div></div><div class="access-request"><h2>'
        + t("Person profile", "Personeneintrag")
        + '</h2><p>Evaristo Felice Dall’Abaco</p><p class="access-request-path">'
        + "<code><strong>GET</strong> "
        + esc(example_path)
        + "</code></p>"
        + link(example_path, t("Open JSON response", "JSON-Antwort öffnen"))
        + '</div></div><nav class="access-jumps" aria-label="' + t("On this page", "Auf dieser Seite") + '">'
        + link("#examples", t("Example requests", "Beispielabfragen"))
        + link("#formats", t("Response formats", "Antwortformate"))
        + link("#pagination", t("Pagination and citation", "Seitennavigation und Zitation"))
        + '</nav><section class="access-section" id="examples"><h2>'
        + t("Example requests", "Beispielabfragen")
        + '</h2><div class="access-example-groups">'
    )
    for heading, examples in sections:
        body += "<section><h3>" + esc(heading) + '</h3><ul class="access-endpoints">'
        body += "".join(
            "<li>" + link(route, label) + "<code>" + esc(route) + "</code></li>"
            for route, label in ((example_url(path), label) for path, label in examples)
        )
        body += "</ul></section>"
    body += (
        '</div></section><section class="access-section" id="formats"><h2>'
        + t("Response formats", "Antwortformate")
        + '</h2><dl class="access-formats"><div><dt>'
        + link(example_path, "JSON")
        + "</dt><dd>"
        + t("The record profile and links to its collections.",
            "Das Eintragsprofil mit Links zu den zugehörigen Daten.")
        + "</dd></div><div><dt>"
        + link(example_path + ".jsonld", "JSON-LD")
        + "</dt><dd>"
        + t("The record description in the Schema.org vocabulary.",
            "Die Beschreibung des Eintrags im Schema.org-Vokabular.")
        + "</dd></div><div><dt>"
        + t("Exchange graph", "Austauschgraph")
        + "</dt><dd>"
        + t(
            "The <code>/ontology</code> endpoint returns MODAVIS-ON and OMARO terms with paginated relationships.",
            "Der Endpunkt <code>/ontology</code> liefert den Graphen mit Begriffen aus MODAVIS-ON und OMARO. Die Beziehungen werden seitenweise ausgegeben.",
        )
        + "</dd></div></dl><p>"
        + t(
            "A successful lookup returns <code>HTTP 200</code>. An unknown identifier returns <code>HTTP 404</code>.",
            "Eine erfolgreiche Abfrage liefert <code>HTTP 200</code>, eine unbekannte Kennung <code>HTTP 404</code>.",
        )
        + '</p></section><section class="access-section" id="pagination"><h2>'
        + t("Pagination and citation", "Seitennavigation und Zitation")
        + "</h2><p>"
        + t(
            "Set <code>limit</code> (1–100) and follow the <code>next</code> link in the response. Cite a record using its edition-specific address. Its relationships and sources are available in the same edition.",
            "Mit <code>limit</code> (1–100) legen Sie die Seitengröße fest. Der Link <code>next</code> führt zur Folgeseite. Zitieren Sie einen Eintrag über seine versionsgebundene Adresse. Die Beziehungen und Quellen sind in derselben Datenausgabe abrufbar.",
        )
        + '</p><div class="access-links">'
        + link(
            "/" + lang + "/citation",
            t("Citations and source references", "Zitierweise und Quellennachweise"),
        )
        + link(
            "/" + lang + "/guides/api-records",
            t("Look up Johann Heinrich Silbermann", "Den Eintrag zu Johann Heinrich Silbermann abfragen"),
        )
        + link(
            "/" + lang + "/guides/api-relationships",
            t("Read all pages of relationships", "Alle Ergebnisseiten einer Beziehungsabfrage auslesen"),
        )
        + "</div></section></div>"
    )
    return page(lang, title, body, "/api", metadata=DATA_ACCESS_STYLE)


def about(lang, cat):
    t = lambda a, b: tr(lang, a, b)
    roles = edition_description.responsibilities()
    contact = roles["project_contact"]
    title = t("About the project", "Über das Projekt")
    body = ("<h1>" + title + "</h1><p>"
        + t("The Museum of Musical Instruments of Leipzig University documents the original musiXplora research project and its contributors. MODAVIS maintains openMusiXplora, through which the preserved catalogue can be searched and cited.",
            "Das Musikinstrumentenmuseum der Universität Leipzig dokumentiert das ursprüngliche Forschungsprojekt musiXplora und dessen Mitwirkende. MODAVIS betreut openMusiXplora und erschließt den erhaltenen Katalog für Recherche und Zitation.")
        + " " + link(roles["source_catalogue"]["source"], t("Leipzig project directory", "Leipziger Projektverzeichnis"))
        + "</p><h2>" + t("Editorial contact", "Redaktioneller Kontakt") + "</h2><p>"
        + esc(contact["name"]) + " · " + link("mailto:" + contact["email"], contact["email"])
        + " · " + link(contact["url"], t("Project contact", "Projektkontakt")) + "</p><h2>"
        + t("Data edition", "Datenausgabe") + '</h2><ul class="rows">'
        + "".join("<li>" + link("/" + lang + "/downloads#" + fragment, t(en, de)) + "</li>" for fragment, en, de in (
            ("coverage", "Sources and coverage", "Quellen und Umfang"),
            ("credits", "Contributors and responsibilities", "Mitwirkende und Verantwortlichkeiten"),
            ("rights", "Terms of reuse", "Nutzungsbedingungen")))
        + "<li>" + link("/" + lang + "/citation", t("Citations and source references", "Zitieren und Quellennachweise lesen"))
        + '</li></ul><h2 id="photo">' + t("Homepage photograph", "Fotografie auf der Startseite") + "</h2><p>"
        + link("/" + lang + "/id/4020101", "Loreley Ich weiss nicht") + " · "
        + t("Ariston cardboard disc, MIMUL 4059-1", "Ariston-Pappplatte, MIMUL 4059-1") + "</p><p>"
        + t("Photograph from the DISKOS project at the DIGITAL ORGANOLOGY Research Centre, Museum of Musical Instruments at Leipzig University (2023). The homepage uses a resized copy.",
            "Fotografie aus dem DISKOS-Projekt der Forschungsstelle DIGITAL ORGANOLOGY am Musikinstrumentenmuseum der Universität Leipzig (2023). Die Startseite zeigt eine verkleinerte Fassung.")
        + "</p><p>"
        + link("/" + lang + "/id/5070081", t("Photograph record", "Eintrag zur Fotografie")) + " · "
        + link("https://github.com/digital-organology/hmsm/blob/efaef689d9958f6496e52692671f1afa942094f7/assets/5070081_11.JPG",
               t("Original photograph", "Originalfotografie")) + " · "
        + link("https://creativecommons.org/licenses/by-sa/4.0/", "CC BY-SA 4.0") + "</p>")
    return page(lang, title, body, "/about")


def citation_guide(lang, cat):
    from editions import citation_url, current
    from scholarship import edition_notes, frozen_path

    example_path = citation_url("/id/a0003").removeprefix(ORIGIN)
    t = lambda en, de: tr(lang, en, de)
    title = t("Citing the data edition", "Die Datenausgabe zitieren")
    note_files = []
    for note in edition_notes(current().id) if current() else ():
        path = citation_url("/api/v1/" + frozen_path(note)).removeprefix(ORIGIN)
        note_files.append(link(path, t("Annotation", "Anmerkung") + " " + note["id"].rsplit("/", 1)[-1] + " (SHA-256)"))
    body = (
        '<article class="guide"><h1>'
        + title
        + "</h1><p>"
        + t("Dominik Ukolov prepared Data Edition 1 of openMusiXplora. Josef Focht edited the original Leipzig musiXplora. ",
            "Dominik Ukolov hat die Datenausgabe 1 von openMusiXplora erarbeitet. Josef Focht ist der Herausgeber des ursprünglichen Leipziger musiXplora. ")
        + esc(guidance('citation', lang))
        + "</p><h2>"
        + t("Example", "Beispiel")
        + "</h2><p>"
        + link("/" + lang + "/id/a0003", "Evaristo Felice Dall’Abaco")
        + t(
            " has the original musiXplora identifier a0003.",
            " hat die ursprüngliche musiXplora-Kennung a0003.",
        )
        + "</p>"
        + citation_panel(
            lang,
            "Evaristo Felice Dall’Abaco",
            "/id/a0003",
            t("Citation for Dall’Abaco", "Zitierangabe für Dall’Abaco"),
            "a0003",
        )
        + "<h2>"
        + t(
            "Which edition does the link open?",
            "Zu welcher Datenausgabe führt der Link?",
        )
        + "</h2><p>"
        + t(
            "The original identifier stays with the record. The address ",
            "Die ursprüngliche Kennung bleibt dem Eintrag zugeordnet. Die Adresse ",
        )
        + link("/id/a0003", "/id/a0003", " data-current")
        + t(
            " opens the current edition. The citation link ",
            " führt stets zur aktuellen Datenausgabe. Der Zitierlink ",
        )
        + link(example_path, example_path)
        + t(
            " continues to open the same edition after an update.",
            " führt auch nach einer Aktualisierung zur zitierten Datenausgabe.",
        )
        + "</p><p>"
        + t(
            "For an analysis based on a download, cite the edition and name the file you used. Its SHA-256 checksum is listed with the ",
            "Bei einer Auswertung heruntergeladener Daten geben Sie die Nummer der Datenausgabe und den Dateinamen an. Die SHA-256-Prüfsumme finden Sie bei den ",
        )
        + link(
            "/" + lang + "/downloads", t("download files", "Dateien der Datenausgabe")
        )
        + ".</p>"
        + "<p>"
        + link(
            "/" + lang + "/downloads#editions",
            t("View the edition history", "Verzeichnis der Datenausgaben"),
        )
        + "</p>"
        + "<p>"
        + t(
            "Zotero can read the citation directly from a record page. Other reference managers can import the RIS file under “Cite this record”. The citation describes the catalogue entry. A person named in the entry is its subject.",
            "Zotero kann die Zitierangabe direkt von der Seite eines Katalogeintrags übernehmen. Für andere Literaturverwaltungsprogramme steht unter „Diesen Eintrag zitieren“ eine RIS-Datei bereit. Zitiert wird der Katalogeintrag. Bei einem Personeneintrag ist die verzeichnete Person Gegenstand der Beschreibung.",
        )
        + "</p>"
        + '<h2 id="annotations">' + t("Editorial annotations", "Redaktionelle Anmerkungen") + '</h2><p>'
        + esc(guidance('annotations', lang)) + '</p>'
        + (('<p>' + ' · '.join(note_files) + '</p>') if note_files else '')
        + '<h2 id="evidence">'
        + t("How to read source references", "Quellennachweise lesen")
        + "</h2><p>"
        + esc(guidance('evidence', lang))
        + "</p><h3>"
        + t("A row in the Leipzig export", "Eine Zeile im Leipziger Export")
        + "</h3><p>"
        + t(
            "For example, the birth date recorded for Dall’Abaco, 12 July 1675, links to ",
            "Das für Dall’Abaco verzeichnete Geburtsdatum, der 12. Juli 1675, verweist beispielsweise auf ",
        )
        + link(
            "/" + lang + "/evidence/01328f3caffc69210baf3084-1",
            t("row 1 of the person records", "Zeile 1 der Personeneinträge"),
        )
        + t(
            ". The reference gives the row position (counted from zero) and two SHA-256 checksums. They allow comparison with a copy of the file and the row.",
            ". Der Nachweis enthält die Zeilennummer (gezählt ab null) und zwei SHA-256-Prüfsummen. Mit ihnen lassen sich Kopien der Datei und der betreffenden Zeile mit dem erhaltenen Export vergleichen.",
        )
        + "</p><h3>"
        + t(
            "An identifier preserved in a reference",
            "Eine nur durch Verweis belegte Kennung",
        )
        + "</h3><p>"
        + t(
            "Some original identifiers survive only in other records. For example, the export preserves ",
            "Manche Originalkennungen sind nur durch Verweise überliefert. So enthält der Export für die Kennung ",
        )
        + link("/" + lang + "/id/080350/relationships", "080350")
        + t(
            " as an earlier identifier that pointed to ",
            " eine frühere Weiterleitung auf den Eintrag ",
        )
        + link("/" + lang + "/id/5080346", "Patent DRP 61904")
        + t(
            ". The source reference documents that redirect.",
            ". Der Quellennachweis dokumentiert diese Weiterleitung.",
        )
        + "</p><h3>"
        + t("A response from the Leipzig API", "Eine Antwort der Leipziger API")
        + "</h3><p>"
        + t(
            "On 13 July 2026, data for 24 places were retrieved separately. For example, the ",
            "Am 13. Juli 2026 wurden Angaben zu 24 Orten getrennt vom Katalogexport über die API abgerufen. So nennt die ",
        )
        + link(
            "/" + lang + "/place-snapshot/places/1002679",
            t("Leipzig place response", "API-Antwort zu Leipzig"),
        )
        + t(" lists the ", " das ")
        + link("/" + lang + "/id/3000401", "Universitätsarchiv Leipzig")
        + t(
            " under “location”. This records how the Leipzig API grouped the institution on that date. A reference to this response identifies the place and the retrieval date.",
            " unter „Standort“. Damit ist belegt, wie die Leipziger API die Institution zum Zeitpunkt des Abrufs zuordnete. Der Nachweis verweist auf den Ort und das Abrufdatum.",
        )
        + "</p></article>"
    )
    return page(lang, title, body, "/citation")
