"""Documentation of the retained inputs and the public edition."""

from views import display_date


def number(d, value):
    formatted = f"{value:,}"
    return formatted.replace(",", ".") if d.lang == "de" else formatted


def sources(d):
    components = d.data["components"]
    catalogue = components["base_catalogue"]
    places = components["place_retrieval"]

    d.heading("Der Leipziger Datenbestand", "The Leipzig collection")
    d.paragraph(
        "Die Grundlage ist der erhaltene Tabellenexport des musiXplora-Katalogs des "
        "Musikinstrumentenmuseums der Universität Leipzig. Die Tabellen liegen als JSON vor. "
        "Sie enthalten unter anderem Originalkennungen, Namen und Titel, Katalogangaben, "
        "Beziehungen, Verweise auf Normdaten und Vokabular.",
        "The principal source is the retained table export of the musiXplora catalogue "
        "at the Museum of Musical Instruments, Leipzig University. The JSON tables contain "
        "original identifiers, names and titles, catalogue statements, relationships, "
        "authority references and vocabulary.",
    )
    if catalogue.get("retrieved_at"):
        when = catalogue["retrieved_at"][:10]
        d.paragraph(
            f"Der Katalogexport wurde am {display_date('de', when)} abgerufen.",
            f"The catalogue export was retrieved on {display_date('en', when)}.",
        )
    else:
        d.paragraph(
            "Das Abrufdatum dieses Tabellenexports ist unbekannt. Die getrennt überlieferte "
            "SQL-Sicherung vom 5. Oktober 2026 bestätigt einzelne Werte. Beispielsweise führt "
            "sie „Kinoorgel“ und „Orgel“ in dieser Reihenfolge unter der Kennung 4013925. "
            "Das Datum der Sicherung bezeichnet den SQL-Export.",
            "The retrieval date of the table export is unknown. A separately retained SQL backup "
            "dated 5 October 2026 corroborates selected values. For example, it records "
            "“Kinoorgel” and “Orgel” in that order under identifier 4013925. The date of the "
            "backup refers to the SQL export.",
        )
    d.links(
        ("/{lang}/id/4013925", "Katalogeintrag der Kinoorgel", "Kinoorgel catalogue record"),
        ("/{lang}/downloads", "Herkunft und Mitwirkende", "Source and contributors"),
    )

    d.heading("Ergänzender Abruf von Ortsdaten", "Supplementary place retrieval")
    if places.get("retrieved_at"):
        when = places["retrieved_at"][:10]
        d.paragraph(
            f"Die ergänzenden Antworten der Leipziger Orts-API stammen vom "
            f"{display_date('de', when)}. Die Antwort zu einem Ort kann Namen, Koordinaten, "
            "Verwaltungsbezüge und nach Rollen geordnete Verweise auf Personen oder andere "
            "Einträge enthalten.",
            f"The supplementary responses from the Leipzig place API were retrieved on "
            f"{display_date('en', when)}. A place response can contain names, coordinates, "
            "administrative relationships and role-specific references to people or other entries.",
        )
    d.paragraph(
        "Für diese Quelle lassen sich Abruf, Ortskennung und Prüfsumme getrennt nachweisen. "
        "Eine Verknüpfung über die Originalkennung kann einen Katalogeintrag ergänzen oder "
        "auf einen Eintrag führen, dessen Kennung allein durch den Ortsabruf belegt ist.",
        "The retrieval, place identifier and checksum can be cited separately for this source. "
        "A link through the original identifier can supplement a catalogue entry or lead to an "
        "entry whose identifier is attested only by the place retrieval.",
    )
    d.paragraph(
        "Die Eintragsseiten und die JSON-API zeigen den überlieferten Ortsnamen. "
        "Wenn der Ortsabruf oder eine Beziehung im Export die Zuordnung belegt, führt der Name zum Ortseintrag. "
        "Eine Übereinstimmung mit einem eindeutigen Ortsnamen wird als Namenszuordnung gekennzeichnet. "
        "Mehrdeutige und nicht zuordenbare Angaben bleiben als Quelltext erhalten.",
        "The record pages and the JSON API show the recorded place name. "
        "When the place retrieval or a relationship in the export establishes a link, the name opens the place record. "
        "A unique exact name match is marked as a match by name. "
        "Ambiguous and unmatched wording remains available as source text.",
    )
    d.links(
        ("/{lang}/place-snapshot", "Ortsdaten und ihre Herkunft", "Place data and their source"),
        (places["manifest"], "Dateimanifest des Ortsabrufs (JSON)", "Place retrieval manifest (JSON)"),
    )

    d.heading("Vokabular und externe Kennungen", "Vocabulary and external identifiers")
    d.paragraph(
        "Die Leipziger Vokabulare erklären, was Codes im Export bedeuten. Die Datenausgabe "
        "liefert diese Begriffe mit Originalwortlaut, Code und den verfügbaren deutschen und "
        "englischen Benennungen. Historische Titel und Amtsbezeichnungen bleiben im Wortlaut erhalten.",
        "The Leipzig vocabularies explain the codes in the export. The edition supplies these concepts "
        "with source wording, codes and available German and English labels. Historical titles "
        "and occupational designations retain their recorded wording.",
    )
    if concordance := components.get("external_concordance"):
        d.paragraph(
            "Eine getrennte Konkordanz dokumentiert ergänzende Verweise auf externe Datenbestände. "
            "Jeder Verweis hat einen eigenen Herkunftsnachweis und die Nutzungsbedingungen des "
            "jeweiligen Bestands gelten weiterhin.",
            "A separate concordance documents additional links to external datasets. Each link "
            "has its own source attribution and the reuse terms of the relevant dataset continue to apply.",
        )
        references = [
            (source["uri"], source["title"], source["title"])
            for source in concordance.get("sources", {}).values()
            if source.get("uri") and source.get("title")
        ]
        if references:
            d.links(*references)
    d.links(
        ("/{lang}/vocab", "Vokabular durchsuchen", "Search the vocabulary"),
        (d.data["url"], "Beschreibung der Datenausgabe (JSON)", "Data edition description (JSON)"),
    )


def processing(d):
    d.heading("Vom Tabellenexport zum Katalogeintrag", "From tables to catalogue records")
    d.steps(
        (
            "Die Verarbeitung erfasst die Originaldateien, ihre Prüfsummen und die Positionen "
            "der Zeilen im unveränderten Export. So lässt sich die Herkunft einer veröffentlichten "
            "Angabe später nachvollziehen.",
            "Processing records the original files, their checksums and the positions of rows "
            "in the preserved export. This lets researchers trace the source of a published statement.",
        ),
        (
            "Über die exakte Originalkennung verknüpft die Verarbeitung Titel oder Namen mit "
            "Klassifikationen, Beziehungen und weiteren Angaben. Die überlieferte Groß- und "
            "Kleinschreibung und bedeutungstragende Leerzeichen bleiben erhalten.",
            "Processing uses the exact original identifier to link titles or names to "
            "classifications, relationships and other statements. It preserves the recorded "
            "capitalization and significant spaces.",
        ),
        (
            "Die Veröffentlichung übernimmt die dafür ausgewählten Katalogangaben. Sie kennzeichnet "
            "Einträge, für die lediglich eine Verweiskennung überliefert ist. Bei vorhandenen "
            "Datumsgrenzen und Rollen bleiben die ursprüngliche Angabe und ihre strukturierte "
            "Darstellung unterscheidbar.",
            "The public edition includes the catalogue data selected for distribution. It marks entries known only "
            "through a reference. Where date bounds and roles are available, the original statement "
            "and its structured representation remain distinguishable.",
        ),
        (
            "Aus dieser Datenausgabe entstehen Suche, Katalogansicht und maschinenlesbare "
            "Darstellungen. Die Dateimanifeste halten den Stand und die Prüfsummen der "
            "angebotenen Dateien fest.",
            "Search, catalogue pages and machine-readable representations are built from this "
            "edition. The file manifests record the data version and the checksums of the "
            "files offered for download.",
        ),
    )

    d.heading("Titel, Code und Rolle am Beispiel der Kinoorgel", "Titles, codes and roles in the Kinoorgel record")
    d.paragraph(
        "Der Eintrag 4013925 führt „Kinoorgel“ und „Orgel“ in überlieferter Reihenfolge. "
        "Die Werkform „Musikinstrument“ ist mit dem Vokabularbegriff 3.1. verknüpft. "
        "Die Beziehung zur Prätoriusorgel trägt den Leipziger Typcode 7 für „Arbeitsumfeld“. "
        "Aus Sicht der Kinoorgel lautet die erfasste Rolle „VorgängerInnen“. "
        "Der englische Eintrag nennt sie „predecessors“.",
        "Record 4013925 retains “Kinoorgel” and “Orgel” in the order in which they were recorded. "
        "Its work form, “Musikinstrument”, links to vocabulary concept 3.1. "
        "The relationship to the Prätoriusorgel has Leipzig type code 7, “work environment”. "
        "From the Kinoorgel’s perspective the recorded role is “VorgängerInnen”, "
        "shown as “predecessors” in English.",
    )
    d.links(
        ("/{lang}/id/4013925/relationships", "Katalogbeziehungen der Kinoorgel", "Kinoorgel catalogue relationships"),
        ("/{lang}/vocab/work-form/3.1.", "Vokabularbegriff Musikinstrument", "Musical instrument vocabulary concept"),
        ("/{lang}/vocab/relationship-type/7", "Beziehungstyp Arbeitsumfeld", "Work environment relationship type"),
    )

    d.heading("Quellennachweise und redaktionelle Einordnungen", "Source references and editorial interpretations")
    d.paragraph(
        "Ein Quellennachweis nennt die Quellensammlung, die ab null gezählte Position "
        "und die SHA-256-Prüfsummen der gesicherten Datei und der Zeile. Die Prüfsummen "
        "erlauben einen Abgleich mit dem erhaltenen Export. Der Nachweis belegt, welche Aussage "
        "der Katalog überliefert.",
        "A source reference identifies the source collection, the zero-based row position "
        "and SHA-256 checksums of the preserved file and row. These checksums allow comparison "
        "with the preserved export. The reference documents the statement retained by the catalogue.",
    )
    d.paragraph(
        "Spätere redaktionelle Einordnungen tragen ein eigenes Datum und eigene Belege. "
        "Der Rückseitenscan 5429020 zur Hupfeld-Notenrolle ist ein Beispiel. "
        "Seine Einordnung dokumentiert, aus welchen Katalogangaben die Zuordnung abgeleitet wurde.",
        "Later editorial interpretations carry their own dates and evidence. "
        "The reverse-side scan 5429020 associated with a Hupfeld piano roll is one example. "
        "Its annotation documents the catalogue statements used to infer the association.",
    )
    d.links(
        ("/{lang}/evidence/6a65fa28ae977afe23c1c322-21519", "Beleg der Kinoorgel-Beziehung", "Source reference for the Kinoorgel relationship"),
        ("/{lang}/id/5429020", "Redaktionelle Einordnung zum Rückseitenscan", "Editorial interpretation of the reverse-side scan"),
        ("/{lang}/citation", "Einträge und Aussagen zitieren", "Cite records and statements"),
    )


def coverage(d):
    count = d.data["coverage"]
    statuses = count["base_record_status"]
    places = d.data["components"]["place_retrieval"]["counts"]
    d.heading("Kennungen, Einträge und Nachweise", "Identifiers, records and source references")
    d.paragraph(
        "Die Zahlen beziehen sich auf die hier ausgewählte Datenausgabe. Eine Originalkennung "
        "kann für einen eigenständigen Katalogeintrag oder für eine nur durch Verweise belegte "
        "Kennung stehen. Ein einzelner Eintrag kann mehrere Quellennachweise enthalten. "
        "Dieselbe Quellzeile kann mehrere Angaben stützen.",
        "These figures describe the selected data edition. An original identifier can identify "
        "an independent catalogue record or an entry known only through a reference. "
        "One record can have several source references. The same source row can support "
        "several statements.",
    )
    rows = [
        ("Originalkennungen insgesamt", "Total original identifiers", count["original_ids"]),
        ("Eigenständige Einträge im Katalogexport", "Independent records in the catalogue export", statuses.get("master", 0)),
        ("Nur als Verweis überlieferte Kennungen im Katalogexport", "Reference-only identifiers in the catalogue export", statuses.get("reference_only", 0)),
        ("Zusätzliche Kennungen aus dem Ortsabruf", "Additional identifiers from the place retrieval", count["supplement_only_ids"]),
        ("Orte im ergänzenden Abruf", "Places in the supplementary retrieval", places.get("places")),
        ("Begriffe im kontrollierten Vokabular", "Controlled vocabulary concepts", count["vocabulary_concepts"]),
        ("Beziehungen im Katalogexport", "Relationships in the catalogue export", count.get("base_relationships")),
        ("Kennungsangaben im Katalogexport", "Identifier assertions in the catalogue export", count.get("base_identifiers")),
        ("Feldangaben im Katalogexport", "Field statements in the catalogue export", count.get("base_statements")),
        ("Verschiedene referenzierte Quellzeilen des Katalogexports", "Distinct referenced source rows in the catalogue export", count.get("base_distinct_evidence_rows")),
        ("Verweise auf Quellzeilen einschließlich Mehrfachverweisen", "Source-row references, including repeated references", count.get("base_evidence_occurrences")),
    ]
    if "historical_notice" in statuses:
        rows.insert(3, ("Hinweise zu früheren Kennungen", "Notices about earlier identifiers", statuses["historical_notice"]))
    d.table(
        (("Kennzahl", "Measure"), ("Anzahl", "Count")),
        [((de, en), number(d, value)) for de, en, value in rows if type(value) is int],
    )
    d.paragraph(
        "Die Bezugsgröße ist die Originalkennung in den erhaltenen Quellen. "
        "Ein Abgleich historischer Personen oder Instrumente über mehrere Einträge hinweg "
        "ist eine eigene Forschungsaufgabe. Der ergänzende Ortsabruf hat einen eigenen, "
        "begrenzten Umfang.",
        "These figures count original identifiers in the retained sources. Establishing identities "
        "for historical people or instruments across multiple records is a separate research task. "
        "The supplementary place retrieval has a defined scope of its own.",
    )

    d.heading("Eintragsarten", "Record types")
    if breakdown := count.get("base_type_counts"):
        type_names = {
            "Person": ("Person", "Person"),
            "Place": ("Ort", "Place"),
            "Object": ("Objekt", "Object"),
            "Organization": ("Organisation", "Organization"),
            "Event": ("Ereignis", "Event"),
            "Resource": ("Ressource", "Resource"),
            "Sound": ("Klang", "Sound"),
            "Entity": ("Sonstiger Eintrag", "Other record"),
        }
        d.table(
            (("Art im Leipziger Katalogexport", "Type in the Leipzig catalogue export"), ("Kennungen", "Identifiers")),
            [(type_names.get(kind, (kind, kind)), number(d, value)) for kind, value in breakdown.items()],
        )
    d.bullets(
        (
            "Personen und Organisationen können Namen, Datierungen, Tätigkeiten, Ortsbezüge "
            "und externe Kennungen enthalten.",
            "People and organizations can have names, dates, activities, place associations "
            "and external identifiers.",
        ),
        (
            "Objekte und Ereignisse können Titel, Eigenschaften, Zeitangaben und dokumentierte "
            "Beteiligungen enthalten.",
            "Objects and events can have titles, properties, dates and documented participation.",
        ),
        (
            "Orte, Ressourcen und Klangdaten können Benennungen, Beschreibungen, Verweise auf "
            "Medien und technische Angaben enthalten.",
            "Places, resources and sound records can have names, descriptions, media references "
            "and technical details.",
        ),
    )
    d.paragraph(
        "Welche Felder vorhanden sind, hängt von der überlieferten Erschließung ab. "
        "Eine leere Angabe steht für eine Lücke in diesem Datenstand.",
        "Available fields depend on what the retained catalogue documents. "
        "An empty field indicates a gap in this edition.",
    )

    d.heading("Auswahl der veröffentlichten Daten", "Selection of public data")
    d.paragraph(
        "Die Datenausgabe umfasst die zur Weitergabe freigegebenen Katalogmetadaten und "
        "beschreibenden Texte. Verwaltungsdaten, Konten, Protokolle und interne Speicherpfade "
        "gehören zum geschützten Archivbestand. Der Zugang zu einzelnen dokumentierten Bildern "
        "und Aufnahmen richtet sich nach Verfügbarkeit und den jeweiligen Rechteangaben.",
        "The edition contains the catalogue metadata and descriptive text cleared for redistribution. "
        "Administrative data, accounts, logs and internal storage paths are held in restricted preservation. "
        "Access to individual images and recordings described in the catalogue depends on "
        "availability and their specific rights statements.",
    )
    if type(masked := count.get("privacy_masked_person_records")) is int and masked > 0:
        mask = number(d, masked)
        d.paragraph(
            f"In {mask} Personeneinträgen wurden Geburtsangaben für die Veröffentlichung "
            "ausgeblendet. Die Einträge bleiben mit ihrer Originalkennung und den übrigen "
            "freigegebenen Angaben auffindbar. Die Zählung bezieht sich auf Einträge.",
            f"Birth information was withheld from {mask} person records for publication. "
            "These entries remain discoverable under their original identifiers with the other "
            "public information. The count refers to catalogue records.",
        )
    d.links(
        ("/{lang}/downloads", "Datenausgabe, Dateimanifeste und Nutzungsbedingungen", "Data edition, file manifests and terms of reuse"),
        (d.data["url"], "Bestandsangaben als JSON", "Coverage as JSON"),
    )


PAGES = {
    "quellen": (
        "Quellen und Herkunft",
        "Sources and provenance",
        "Der Leipziger Katalogexport, der ergänzende Ortsabruf und die Konkordanz.",
        "The Leipzig catalogue export, the supplementary place retrieval and the concordance.",
        sources,
    ),
    "aufbereitung": (
        "Aufbereitung und Nachweise",
        "Processing and evidence",
        "Wie Einträge, Vokabular und Quellennachweise aus den erhaltenen Daten entstehen.",
        "How records, vocabulary and source references are prepared from the preserved data.",
        processing,
    ),
    "bestand": (
        "Bestand und Auswahl",
        "Coverage and selection",
        "Kennzahlen der Datenausgabe und der Umfang der veröffentlichten Daten.",
        "Edition statistics and the scope of the public data.",
        coverage,
    ),
}
