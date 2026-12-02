"""Public reference chapters about the model, research and release criteria."""


def model(d):
    d.heading("Einträge und Originalkennungen", "Records and original identifiers")
    d.paragraph(
        "Die Originalkennung verknüpft die Angaben eines Eintrags. Bei einer Kennung wie 4013925 bleiben Ziffernfolgen Zeichenketten. Bei Personenkennungen sind Schreibweise, Groß- und Kleinschreibung und gegebenenfalls Leerzeichen Teil des überlieferten Werts. Für URL-Pfadsegmente kodiert die Anwendung Sonderzeichen. Exakte Abfragen und Zitate verwenden die überlieferte Kennung.",
        "The original identifier connects the assertions that belong to a record. An identifier such as 4013925 remains a string. For person identifiers the preserved spelling, case and any significant spaces are part of the value. The application encodes special characters in URL path segments. Exact lookups and citations use the preserved identifier.",
    )
    d.table((("Element", "Element"), ("Bedeutung und Grenzen", "Meaning and limits")), (
        (("Eintragstyp", "Record type"), ("Person, Ort, Institution, Objekt/Werk, Ereignis, Ressource/Medium, Klang oder generische Kennung. Typ und Status sind getrennte Merkmale.", "Person, place, organisation, object or work, event, resource or medium, sound, or generic identifier. Type and record status are separate properties.")),
        (("Angabe", "Statement"), ("Ein Name, ein Titel, eine Datierung, eine Eigenschaft oder eine Klassifikation. Je nach Quelle gehören Wortlaut, Reihenfolge, Einheit oder Vokabularbegriff zur Angabe.", "A name, title, date, property or classification. Depending on the source, a statement may retain its wording, sequence, unit or vocabulary concept.")),
        (("Beziehung", "Relationship"), ("Die beiden Endpunkte in Quellreihenfolge, die Beziehungsart und gegebenenfalls die Richtung und Rolle aus Sicht des geöffneten Eintrags.", "The two endpoints in source order, the relationship type and, where recorded, the direction and role from the perspective of the record being viewed.")),
        (("Externe Kennung", "External identifier"), ("Namensraum, Wert und gegebenenfalls Zieladresse, Quellcode und Nachweis. Dieselbe Zeichenfolge kann in verschiedenen Namensräumen Verschiedenes bezeichnen.", "Scheme, value and, where present, target URL, source code and evidence. The same string may denote different things in different schemes.")),
        (("Quellennachweis", "Evidence reference"), ("Ein Verweis auf die überlieferte Exportzeile oder die dokumentierte Ortsantwort. Mehrere Aussagen können dieselbe Quelle heranziehen.", "A reference to the preserved export row or documented place response. Multiple assertions can draw on the same source.")),
    ))
    d.heading("Kinoorgel als Objekt, Scan als Ressource", "The cinema organ as an object, the scan as a resource")
    d.paragraph(
        "Der Kinoorgel-Eintrag 4013925 führt die überlieferten Titel „Kinoorgel“ und „Orgel“. In Datenausgabe 1 bleiben Originalkennung, Titelreihenfolge, Werkform und Quellenverweise nachvollziehbar. Die Werkform 3.1. verbindet den Eintrag mit dem Begriff „Musikinstrument“. Ein Inventareintrag, ein darauf bezogener Scan und das physische Objekt können jeweils eigene Kennungen und jeweils eigene Beziehungen haben.",
        "Record 4013925 retains the recorded titles “Kinoorgel” and “Orgel”. Data Edition 1 preserves the original identifier, title order, work form and evidence links. Work-form code 3.1. connects the record to the concept “musical instrument”. An inventory entry, a scan referring to it, and the physical object can each have their own identifier and relationships.",
    )
    d.paragraph(
        "Beim Hupfeld-Beispiel führt der Rückseitenscan 5429020 über den Inventareintrag 5020359 zur Notenrolle 4039020. Eine zusätzlich begründete redaktionelle Zuordnung steht als eigene Anmerkung zur Verfügung. Der Datensatz des Scans weist auch die Verfügbarkeit der Bilddatei aus.",
        "In the Hupfeld example, reverse-side scan 5429020 connects to piano roll 4039020 through inventory entry 5020359. A separate editorial annotation records the additional interpretation and its evidence. The scan record also states whether the image file is available.",
    )
    d.links(
        ("/{lang}/id/4013925", "Kinoorgel 4013925", "Cinema organ 4013925"),
        ("/{lang}/evidence/479143819378992b71440e12-6674", "Quellennachweis zum Titel „Kinoorgel“", "Source reference for the title “Kinoorgel”"),
        ("/{lang}/id/5429020", "Hupfeld-Rückseitenscan 5429020", "Hupfeld reverse-side scan 5429020"),
        ("/api/v1/annotations/2026-11-22-hupfeld-9020", "Redaktionelle Zuordnung zum Hupfeld-Scan (JSON)", "Editorial interpretation of the Hupfeld scan (JSON)"),
    )
    d.heading("Beziehungen, Quellen und Unsicherheit", "Relationships, evidence and uncertainty")
    d.paragraph(
        "Die Beziehung von Johann Heinrich Silbermann (s4164) zu Georg Markus Stein (s3186) ist als Ausbildungsbeziehung überliefert. In der API bleiben die beiden Quellendpunkte und die Eintragsansicht unterscheidbar. Ein Wechsel zum anderen Eintrag ändert die Sicht auf die Beziehung. Eine Beziehungskette im Forschungsgraphen bezeichnet miteinander verknüpfte Nachweise, etwa zwei Beziehungen über eine vermittelnde Person.",
        "The relationship between Johann Heinrich Silbermann (s4164) and Georg Markus Stein (s3186) is recorded as one of training. The API distinguishes the source endpoints from the viewpoint of the current record. Opening the other record changes that viewpoint. A path in the research graph represents connected evidence, for example two relationships through a person.",
    )
    d.paragraph(
        "Datierungen können als belegter Wortlaut mit ausgewerteten Jahresgrenzen vorliegen. Die Grenzen dienen der Suche. Ein nachgewiesenes „um 1752“ lässt sich damit zeitlich eingrenzen und bleibt als ungefähre Datierung erkennbar. Leere Angaben zeigen fehlende veröffentlichte Werte. Der Nachweis dokumentiert die Herkunft einer Angabe, deren sachliche Beurteilung gegebenenfalls weitere Quellen erfordert.",
        "Dates may retain a source expression and interpreted year bounds. The bounds support search. A documented “um 1752” can therefore be searched within a range while preserving its approximate meaning. Empty fields indicate the absence of a published value. Evidence identifies where a claim was recorded. Evaluating the claim may require further sources.",
    )
    d.links(
        ("/api/v1/entities/s4164/relationships", "Beziehungen zu Johann Heinrich Silbermann (JSON)", "Johann Heinrich Silbermann’s relationships (JSON)"),
        ("/{lang}/evidence/6a65fa28ae977afe23c1c322-19527", "Ausbildungsbeziehung zur Quellzeile verfolgen", "Trace the training relationship to its source row"),
    )


def api(d):
    d.heading("Einstieg und Medienformate", "Getting started and media formats")
    d.paragraph(
        "Die OpenAPI-Beschreibung dokumentiert den lesenden HTTP-Zugang. Nummerierte Pfade binden Anfragen an eine Datenausgabe. Die Kopfzeilen X-Catalogue-Edition und X-Dataset-Version geben die konkrete Ausgabe und den beantwortenden Datenbestand an. Die aktuelle Ausgabe lässt sich über das Editionsregister bestimmen. In Skripten halten Sie die Nummer der verwendeten Ausgabe fest.",
        "The OpenAPI description documents read-only HTTP access. Numbered paths pin requests to an edition. The X-Catalogue-Edition and X-Dataset-Version headers identify the concrete edition and data component that answered. The edition register identifies the current edition. Record the edition number when using the API in scripts.",
    )
    d.code(f'''base='https://musixplora.modavis.org/version/{d.selector}'
curl -fsS "$base/api/v1/entities/4013925"
curl -fsS "$base/api/v1/entities/4013925/relationships?limit=25"
curl -fsS "$base/api/v1/entities/4013925/ontology?limit=25"''')
    d.table((("Pfad nach der Ausgabenummer", "Path after the edition number"), ("Funktion", "Purpose")), (
        ("/api/v1/entities", ("Suche, Typen, Filter und Seitenwechsel.", "Search, record types, filters and pagination.")),
        ("/api/v1/entities/{id}", ("Eintragsprofil, kleine Auswahl zentraler Angaben, Zählwerte und Links zu den vollständigen Sammlungen.", "Record profile, a small selection of key statements, counts and links to the full collections.")),
        ("/api/v1/entities/{id}/{collection}", ("relationships, statements, identifiers oder evidence. Folgen Sie next bis zur letzten Seite.", "relationships, statements, identifiers or evidence. Follow next until the last page.")),
        ("/api/v1/entities/{id}.jsonld", ("Kompakte Eintragsbeschreibung mit Schema.org in JSON-LD. Dieselbe Darstellung liefert die Eintrags-API bei Accept: application/ld+json.", "Compact Schema.org record description in JSON-LD. The record API returns the same representation with Accept: application/ld+json.")),
        ("/api/v1/entities/{id}/ontology", ("Austauschgraph in JSON-LD mit seitenweisem Abruf der Beziehungen. Folgen Sie hydra:next bis zur letzten Seite.", "JSON-LD exchange graph with paginated relationships. Follow hydra:next until the last page.")),
        ("/api/v1/person-matches", ("Personenvorschläge mit Belegen zur Namensform oder zum exakten Kennungspaar.", "Person candidates with evidence for the recorded name form or exact authority pair.")),
        ("/api/v1/selection-coverage", ("Abdeckung der veröffentlichten Angaben für die gewählten Suchfilter.", "Coverage of published data for the selected search filters.")),
        ("/api/v1/activity-selection", ("Belegte Tätigkeiten mit Quellen, Datierungsgrenzen und CSV-Export.", "Evidence-linked activities with sources, date bounds and CSV export.")),
        ("/api/v1/vocab/{scheme}/{key}", ("Kontrollierter Begriff mit Originalcode, Benennungen und Varianten.", "Controlled concept with source notation, labels and variants.")),
        ("/api/v1/evidence/{id}", ("Maschinenlesbare Herkunft einer Exportzeile.", "Machine-readable provenance for an export row.")),
        ("/api/v1/place-snapshot/places", ("Orte und Rollen aus dem gesonderten Ortsabruf.", "Places and roles from the separate place retrieval.")),
        ("/data/modon/{id}.jsonld", ("Austauschgraph mit allen nach dem openMusiXplora-Profil abgebildeten Aussagen in einer JSON-LD-Datei.", "Exchange graph with all assertions mapped by the openMusiXplora profile in one JSON-LD file.")),
        ("/data/cidoc-crm/{id}.ttl", ("Alle in CIDOC CRM abgebildeten Aussagen zum Eintrag in einer Turtle-Datei.", "All assertions mapped to CIDOC CRM for the record in one Turtle file.")),
    ))
    d.heading("Suche, Filter und reproduzierbare Auswahlen", "Search, filters and reproducible selections")
    d.paragraph(
        "Die Oberfläche gruppiert Treffer nach Eintragsart und beginnt mit Personen. Beim Durchblättern erscheinen eigenständige Einträge vor bloßen Verweisen derselben Art. Eine exakte Originalkennung bleibt auch bei einem Verweis direkt auffindbar. Namenssuche, Kennungssuche, kontrollierte Konzepte und historische Wortlaute sind eigene Suchwege.",
        "The interface groups results by record type, with people first. Browsing lists independent records before reference-only records of the same type. An exact original identifier still retrieves a reference-only record. Names, identifiers, controlled concepts and historical wording provide separate search paths.",
    )
    d.paragraph(
        "Erweiterte Filter lassen sich kombinieren. Dazu gehören Eintragsstatus, Kennungssystem, vorhandene Nachweise, dokumentierte Ortsrolle, Datierungsfeld und Instrumentenmaße. Konzepte verschiedener Vokabulare wirken gemeinsam. Innerhalb eines Vokabulars sind ausgewählte Begriffe standardmäßig Alternativen. Mit match=all lässt sich jedes ausgewählte Konzept verlangen. Ortsrollen stammen aus dem gesonderten Juli-Abruf.",
        "Advanced filters can be combined. They include record status, identifier scheme, presence of evidence, documented place roles, date field and instrument measurements. Concepts from different vocabularies are combined. By default, selected concepts within one vocabulary are alternatives. Use match=all to require every selected concept. Place roles come from the separate July retrieval.",
    )
    d.paragraph(
        "Die Auswahl für das Spinett kombiniert das Jahr 1571 für den Beginn eines verknüpften Herstellungsereignisses, genau 50 Tasten und genau ein Manual. Datenausgabe 1 liefert dabei den Eintrag 4010033. Der Export verwendet dieselben Filter und liefert CSV oder JSON. Das Manifest nennt Ausgabenummer, Filter, Trefferzahl, Sortierung und Prüfsummen. Damit lässt sich eine Auswahl auch außerhalb der Oberfläche prüfen.",
        "The spinet selection combines 1571 as the recorded start of a linked manufacture event with exactly 50 keys and one manual. In Data Edition 1 this returns record 4010033. The export applies the same filters and returns CSV or JSON. Its manifest records the edition, filters, count, ordering and checksums, so the selection can be checked outside the interface.",
    )
    d.paragraph(
        "Bei /person-matches führt das Paar scheme=GND und value=138453039 zum Nachweis, der genau diese Kombination enthält. Der allgemeine Filter identifier_scheme in /entities prüft, ob ein Eintrag eine Kennung dieses Systems enthält. Für den Abgleich mit einer Normdatei eignet sich die Paarabfrage. Mit name lassen sich belegte Namensformen nach vereinheitlichter Schreibung vergleichen. Mit id gehen die Angaben einer Person als Ausgangspunkt in die Suche ein.",
        "At /person-matches, the pair scheme=GND and value=138453039 leads to the assertion containing that combination. The general identifier_scheme filter at /entities checks whether a record has an identifier in that scheme. Use the pair lookup to match an authority reference. Use name to compare recorded name forms after normalising their spelling, or id to start with the evidence attached to an existing person record.",
    )
    d.links(
        ("/openapi.json", "OpenAPI-Spezifikation", "OpenAPI specification"),
        ("/api/v1/entities/4013925/ontology?limit=25", "Austauschgraph der Kinoorgel seitenweise abrufen (JSON-LD)", "Retrieve the cinema organ exchange graph page by page (JSON-LD)"),
        ("/api/v1/editions", "Editionsregister (JSON)", "Edition register (JSON)"),
        ("/{lang}/guides/research-selections", "Geprüfte kombinierte Abfragen", "Verified combined queries"),
        ("/{lang}/guides/api-relationships", "Beziehungen und Seitenwechsel in Python", "Relationships and pagination in Python"),
        ("/version/1/api/v1/person-matches?scheme=GND&value=138453039", "GND-Kennung mit Nachweisen abfragen (JSON)", "Look up a GND identifier with evidence (JSON)"),
    )
    d.heading("Fehler und Abruf großer Auswahlen", "Errors and large selections")
    d.paragraph(
        "Eine unbekannte Kennung liefert 404. Änderungen an einem Abfrageparameter können 400 ergeben. Für eine zu große Auswahl bittet der Export mit 422 um eine engere Abfrage. Ein ausgelasteter Graph- oder Exportdienst meldet 503 mit Retry-After. Berücksichtigen Sie die Wartezeit und wählen Sie für umfangreiche Analysen die Downloads. Paginierte Sammlungen sind der Einstieg für Einzelfälle. Prüfen Sie bei maschinellen Abrufen den Antworttyp und die zurückgegebene Datenausgabe.",
        "An unknown identifier returns 404. Invalid query parameters can return 400. A selection exceeding its export limit returns 422 and calls for tighter filters. A busy graph or export worker returns 503 with Retry-After. Respect that delay and use the downloads for large analyses. Paginated collections are the entry point for individual records. Check the response media type and edition in automated requests.",
    )


def research(d):
    d.heading("Vom Eintrag zur Forschungsfrage", "From a record to a research question")
    d.paragraph(
        "Die Visualisierungen erschließen ausgewählte, belegte Zusammenhänge. Zur Kinoorgel 4013925 lässt sich die Objektgeschichte mit dokumentierten Ereignissen und technischen Angaben prüfen. Der Beziehungsgraph zeigt die Umgebung eines Eintrags oder Wege zwischen zwei Kennungen. Die Verteilungsgrafiken helfen, Teilbestände und die Dichte dokumentierter Beziehungen einzuordnen. Jede Darstellung verwendet die für den Datenstand verfügbaren Nachweise.",
        "The visualisations open up selected relationships with evidence. The history of cinema organ 4013925 can be examined through documented events and technical data. The relationship graph displays a record’s neighbourhood or paths between two identifiers. Distribution views help put subsets and the density of recorded relationships in context. Each view uses the evidence available for that edition.",
    )
    d.table((("Frage", "Question"), ("Zugang", "Route"), ("Worauf bei der Auswertung zu achten ist", "Interpretation")), (
        (("Wie hängen zwei Einträge zusammen?", "How are two records connected?"), ("Beziehungsgraph und Vergleich", "Relationship graph and comparison"), ("Pfad, Beziehungsart, Rolle und Nachweis gemeinsam lesen. Pfade sind Hinweise auf dokumentierte Verbindungen.", "Read path, type, role and evidence together. A path describes documented links.")),
        (("Welche Herstellungsvorgänge fallen in einen Zeitraum?", "Which manufacture events fall within a period?"), ("Ereignissuche mit Rolle und Datierung", "Event search by role and date"), ("Das Ereignis verbindet Beteiligten, Rolle und Datum. Überlappende Grenzen können unsichere Datierungen enthalten.", "The event joins participant, role and date. Overlapping bounds can include uncertain dates.")),
        (("Wo sind Personen oder Institutionen dokumentiert?", "Where are people and organisations documented?"), ("Ortsabruf und Belegkarte", "Place retrieval and evidence map"), ("Die Karte zeigt die überlieferten 24 Ortsantworten und die dort dokumentierten Ortsrollen.", "The map represents the 24 preserved place responses and their documented roles.")),
        (("Welche Tonaufnahmen sind zugeordnet?", "Which recordings are associated with the record?"), ("Klangstichproben und Klangvergleich", "Audio sampling and comparison"), ("Technische Angaben, Register, Tonhöhe und Aufnahmeversion prüfen. Externe Medien benötigen einen erreichbaren Anbieter.", "Check technical metadata, stop, pitch and recording version. External media also need a reachable provider.")),
    ))
    d.paragraph(
        "Für einen nachvollziehbaren Arbeitsgang wird zuerst der Untersuchungsbestand bestimmt. Anschließend werden Beziehungsart, Zeitraum und Quelle geprüft. Die nummerierte Abfrage und die verwendete Auswahl werden gemeinsam mit ihren Prüfsummen gespeichert. Für eine Publikation empfiehlt sich zusätzlich die Angabe der Originalkennungen der besprochenen Einträge.",
        "A reproducible workflow starts by defining the study set, then checking relationship type, date range and provenance. Save the edition-pinned query and the selection together with their checksums. A publication can also cite the original identifiers of the records discussed.",
    )
    d.heading("Quellenabdeckung und nachvollziehbare Graphen", "Evidence coverage and reproducible graphs")
    d.paragraph(
        "In der Suche lässt sich die Abdeckung der gewählten Treffer prüfen. Die Tätigkeitsrecherche zeigt, wie viele Beobachtungen zeitlich eingegrenzt werden können. Die Karte verwendet die verortbaren Beobachtungen derselben Auswahl. Die Tabelle und CSV-Datei enthalten auch Beobachtungen ohne Koordinaten. Datierungsgrenzen gelten für die jeweils ausgewiesene Angabe.",
        "Search can show the evidence coverage of the selected results. Activity research reports how many observations have usable date bounds. The map uses the observations in the same selection that have documented locations. The table and CSV also retain observations without coordinates. Date bounds apply to the statement identified in each row.",
    )
    d.paragraph(
        "Der Beziehungsgraph kann den angezeigten Ausschnitt mit Knoten, Beziehungen, Nachweisen und einem Manifest exportieren. Das Manifest dokumentiert Datenausgabe, Filter und Auswahlregeln. In der Weiterverarbeitung sollten getrennt überlieferte Aussagen und ihre Richtung erhalten bleiben. Ein Pfad lässt sich über seine einzelnen Aussagen und Nachweise beurteilen.",
        "The relationship graph can export the displayed selection with its nodes, relationships, evidence and manifest. The manifest documents the data edition, filters and selection rules. Preserve separately recorded assertions and their direction when reusing the files. A path can be assessed through its individual assertions and sources.",
    )
    d.links(
        ("/{lang}/visualizations", "Übersicht der Visualisierungen", "Visualisations"),
        ("/{lang}/visualizations/graph?focus=4013925", "Beziehungsgraph zur Kinoorgel", "Cinema organ relationship graph"),
        ("/{lang}/guides/research-selections", "Fallstudien zu Forschungsauswahlen", "Research selection case studies"),
        ("/{lang}/guides/objects-and-media", "Objekt, Digitalisat und Nachweis", "Object, digitisation and evidence"),
        ("/{lang}/guides/offline-data", "Daten lokal auswerten", "Analyse data offline"),
        ("/{lang}/search/activity", "Tätigkeitsorte im Orgelbau und ihre Datierung", "Organ builders’ places of activity and their dates"),
        ("/version/1/{lang}/person-evidence?a=s4223&b=s4224", "Zwei Einträge zu Johann Daniel Silbermann prüfen", "Compare two Johann Daniel Silbermann entries"),
    )
    d.heading("Medien und technische Metadaten", "Media and technical metadata")
    d.paragraph(
        "Identifizieren Sie das beschriebene Objekt, den Medien- oder Ressourceneintrag und den konkreten Dateinachweis getrennt. Eine Beschreibung einer Notenrolle kann auf MIDI-Daten, Bilder oder einen Scan verweisen. Das weist eine dokumentierte Zuordnung nach. Prüfen Sie anschließend Verfügbarkeit, Rechteangaben und Eignung des Dateiformats. Wenn ein Anbieter ein IIIF-Manifest bereitstellt, kann dieses als externer Nachweis verlinkt und mit einem kompatiblen Viewer geöffnet werden.",
        "Distinguish the described object, the media or resource record and the specific file reference. A piano-roll description can point to MIDI, images or a scan. This establishes a documented association. Then check availability, attached rights and suitability of the file format. Where a provider offers a IIIF manifest, it can be linked as an external reference and opened in a compatible viewer.",
    )
    d.links(("https://iiif.io/api/presentation/3.0/", "IIIF Presentation API 3.0", "IIIF Presentation API 3.0"))


def linked_data(d):
    d.heading("Vokabulare und überlieferter Wortlaut", "Vocabularies and source wording")
    d.paragraph(
        "Eine Klassifikation verweist auf einen kontrollierten Begriff mit eigener Adresse. SKOS beschreibt Begriff, Vokabular und Originalcode. Die Beziehungsart 7 heißt auf Deutsch „Arbeitsumfeld“ und auf Englisch „work environment“. Der Vokabulargraph enthält SKOS-XL-Ressourcen für überlieferte Benennungen, soweit diese vorliegen. Bei der Abbildung solcher Benennungen im Austauschgraphen dokumentiert OMARO die Zuschreibung an die Leipziger Quelle und den Prüfstatus.",
        "A classification points to a controlled concept with its own address. SKOS describes the concept, scheme and original notation. Relationship type 7 has the German and English labels “Arbeitsumfeld” and “work environment”. The vocabulary graph includes SKOS-XL resources where source labels are available. When the exchange graph maps such labels, OMARO records their attribution to the Leipzig source and their review status.",
    )
    d.paragraph(
        "Die deutschsprachige Benennung ist ein Beleg aus der Quelle. Die englische Benennung dient dem mehrsprachigen Zugang. Historische, teils mehrsprachige Ausdrücke im Feld F34 bleiben im Wortlaut erhalten. Aus einer Nummerierung wie 3.1. wird keine Begriffshierarchie abgeleitet. Externe Normkennungen und dokumentierte Zuordnungen werden mit ihrem eigenen Status modelliert.",
        "The German label records wording found in the source. The English label supports multilingual access. Historical expressions in field F34, which may already be multilingual, retain their original wording. A notation such as 3.1. alone cannot establish a hierarchy. External identifiers and documented mappings retain their own status.",
    )
    d.links(
        ("/{lang}/vocab/relationship-type/7", "Arbeitsumfeld, Beziehungsart 7", "Work environment, relationship type 7"),
        ("/data/modon/k1159.jsonld", "SKOS und SKOS-XL im Graphen zu Stephan Cuntz", "SKOS and SKOS-XL in Stephan Cuntz’s graph"),
        ("https://www.w3.org/TR/skos-reference/", "W3C-Spezifikation für SKOS und SKOS-XL", "W3C specification for SKOS and SKOS-XL"),
    )
    d.heading("Eintragsdaten und Graphdateien", "Record data and graph files")
    d.paragraph(
        "Datenausgabe 1 bezeichnet den Stand der Eintragsdaten. Das openMusiXplora-Austauschprofil 1.0.0 legt deren Abbildung für den Austauschgraphen fest. Es verwendet Begriffe des MODAVIS Ontology Network (MODAVIS-ON) 0.1.0 und von OMARO 0.1.0. Indem diese Zuordnungen versioniert werden, lässt sich ein Graph auch nach einer späteren Änderung der Ontologien einordnen.",
        "Data Edition 1 identifies the snapshot of the record data. The openMusiXplora exchange profile 1.0.0 defines how those data are mapped into the exchange graph. It uses terms from the MODAVIS Ontology Network (MODAVIS-ON) 0.1.0 and OMARO 0.1.0. These pinned mappings allow a graph to be interpreted after either ontology changes.",
    )
    d.paragraph(
        "Das Archiv-JSON enthält das Eintragsprofil, Beziehungen, Kennungen, Aussagen und Quellennachweise. Die RDF-Dateien enthalten alle Aussagen, die das jeweilige Profil abbildet. Der Austauschgraph in JSON-LD unterscheidet Gegenstand, Beschreibung, Aussage, Nachweis und redaktionelle Einordnung. Die Turtle-Datei nutzt CIDOC CRM 7.1.3. Bei der Kinoorgel beschreibt E22 Human-Made Object das Instrument, während E17 die belegte Zuweisung eines Typs modelliert.",
        "The archival JSON contains the record profile, relationships, identifiers, statements and source references. The RDF files contain all assertions mapped by their respective profiles. The JSON-LD exchange graph distinguishes the subject, its description, assertions, evidence and editorial interpretation. The Turtle file uses CIDOC CRM 7.1.3. For the cinema organ, E22 Human-Made Object describes the instrument and E17 models the evidenced assignment of a type.",
    )
    d.links(
        ("/api/v1/ontology-profile/1.0.0", "openMusiXplora-Austauschprofil 1.0.0", "openMusiXplora exchange profile 1.0.0"),
        ("/data/modon/4013925.jsonld", "Austauschgraph der Kinoorgel (JSON-LD)", "Cinema organ exchange graph (JSON-LD)"),
        ("/data/cidoc-crm/4013925.ttl", "Kinoorgel als CIDOC CRM in Turtle", "Cinema organ as CIDOC CRM Turtle"),
        ("https://github.com/modavis-project/modavis-ontology-network/releases/tag/0.1.0", "MODAVIS Ontology Network 0.1.0", "MODAVIS Ontology Network 0.1.0"),
        ("https://github.com/modavis-project/omaro/releases/tag/v0.1.0", "OMARO 0.1.0", "OMARO 0.1.0"),
        ("https://cidoc-crm.org/html/cidoc_crm_v7.1.3.html", "CIDOC CRM 7.1.3", "CIDOC CRM 7.1.3"),
    )
    d.heading("Personen in MODAVIS Navigator", "People in MODAVIS Navigator")
    d.paragraph(
        "Die MODAVIS-Kennung verweist auf den Registereintrag einer Person. Ein Personenprofil in Navigator erschließt zusätzlich die dort dokumentierte Orgeltätigkeit. Datenausgabe 1 weist für alle 2.196 Personen mit dem kontrollierten Berufsbegriff „Orgelbauer“ eine ursprüngliche MODAVIS-Kennung nach. Hinzu kommen Michael Hechenberger und Matthias Schautz, deren historische Berufsangaben im Feld F34 den Orgelbau ausdrücklich nennen.",
        "The MODAVIS identifier opens a person's entry in the identifier register. A Navigator person profile also provides access to documented organ-building activity. Edition 1 records the original MODAVIS identifiers of all 2,196 people with the controlled occupation “Orgelbauer”. Two further people, Michael Hechenberger and Matthias Schautz, have historical occupation statements in field F34 that explicitly identify them as organ builders.",
    )
    d.paragraph(
        "Für 811 dieser 2.198 Personen ist ein Personenprofil belegt. Bei 792 stimmt dessen Kennung mit der ursprünglichen MODAVIS-Kennung überein. Bei 19 führt das belegte Profil eine zweite Kennung. Für die übrigen 1.387 Personen verweist openMusiXplora auf den Registereintrag. Der Eintrag von Joseph Allgeyer ist ein Beispiel dafür.",
        "Of these 2,198 people, 811 have a verified person profile. In 792 cases the profile uses the original MODAVIS identifier. In 19 cases the documented profile has a second identifier. For the other 1,387 people, including Joseph Allgeyer, openMusiXplora links to the register entry.",
    )
    d.paragraph(
        "Bei Dom François Bédos de Celles führt die ursprüngliche Kennung 456H-7DSA-A zum Registereintrag. Das Personenprofil über seine Tätigkeit als Orgelbauer führt die Kennung JWV0-52K9-9. Die API verzeichnet die ursprüngliche Kennung und ihren W3ID im Feld navigator_links.items. Das optionale Objekt person_profile enthält den Link zum Personenprofil, dessen Kennung und die Belege für die Zuordnung.",
        "For Dom François Bédos de Celles, the original identifier 456H-7DSA-A opens the register entry. The profile documenting his organ-building activity uses JWV0-52K9-9. In the API, navigator_links.items gives the original identifier and its W3ID. The optional person_profile object supplies the profile URL, its identifier and the evidence for the match.",
    )
    d.links(
        ("/version/1/{lang}/id/a0792", "Joseph Allgeyer in Datenausgabe 1", "Joseph Allgeyer in Edition 1"),
        ("/version/1/{lang}/id/b3875", "Bédos de Celles in Datenausgabe 1", "Bédos de Celles in Edition 1"),
        ("https://w3id.org/modavis/entity/456H-7DSA-A", "Bédos de Celles im MODAVIS-Kennungsregister", "Bédos de Celles in the MODAVIS identifier register"),
        ("https://navigator.modavis.org/people/JWV0-52K9-9", "Personenprofil und Orgeln von Bédos de Celles", "Person profile and organ records for Bédos de Celles"),
    )
    d.heading("Weitere Verknüpfungen", "Other external links")
    d.paragraph(
        "NFDI4Culture, NFDI4Objects und MIMO sind mögliche Partner für fallbezogene Nachnutzung. Ein Pilot kann prüfen, ob Originalkennungen, Profilzuordnungen und Nachweise in einer Zielanwendung korrekt ankommen. Eine in openMusiXplora dokumentierte Normdatenzuordnung bleibt als Aussage des Datenbestands nachvollziehbar.",
        "NFDI4Culture, NFDI4Objects and MIMO are potential partners for specific reuse cases. A pilot can check whether original identifiers, profile mappings and evidence reach a target service correctly. A recorded authority match remains traceable as a claim of this dataset.",
    )
    d.links(
        ("https://navigator.modavis.org/people/28S1-FV1N-N", "Stephan Cuntz im MODAVIS Navigator", "Stephan Cuntz in MODAVIS Navigator"),
        ("/version/1/{lang}/id/k1159", "Stephan Cuntz in openMusiXplora, Datenausgabe 1", "Stephan Cuntz in openMusiXplora, Edition 1"),
        ("/api/v1/concordance", "Konkordanz und ihre Quellen", "Concordance and its sources"),
    )
    d.heading("Abgleich mit RISM Online", "Matching with RISM Online")
    d.paragraph(
        "Die Einträge zu Johann Christian Bach und Johann Sebastian Bach veranschaulichen den Abgleich über getrennt vergebene Kennungen. RISM Online führt zu seinen Personeneinträgen 2530 und 2539 jeweils eine GND-Kennung. Die Werte 118505521 und 11850553X führen über die Paarabfrage zu b1310 und b1316 in Datenausgabe 1. Übernehmen Sie für ein Zitat links.citation aus dem openMusiXplora-Eintrag und dokumentieren Sie den Beleg für die Kennung. Der RISM-Verweis bleibt separat zitierbar.",
        "The records for Johann Christian Bach and Johann Sebastian Bach illustrate a match across independently assigned identifiers. RISM Online lists a GND identifier for each of its person records, 2530 and 2539. The values 118505521 and 11850553X lead through the pair lookup to b1310 and b1316 in Edition 1. Use links.citation from the openMusiXplora record and retain the supporting identifier evidence. The RISM resource remains independently citable.",
    )
    d.code('''base='https://musixplora.modavis.org/version/1'
curl -fsS 'https://navigator.modavis.org/api/entities/people/28S1-FV1N-N?view=summary'
curl -fsS "$base/api/v1/entities/k1159"
curl -fsS -H 'Accept: application/ld+json' 'https://rism.online/people/2530'
curl -fsS "$base/api/v1/person-matches?scheme=GND&value=118505521"
curl -fsS "$base/api/v1/entities/b1310/identifiers"''')
    d.links(
        ("https://rism.online/people/2530", "Johann Christian Bach in RISM Online", "Johann Christian Bach in RISM Online"),
        ("https://rism.online/people/2539", "Johann Sebastian Bach in RISM Online", "Johann Sebastian Bach in RISM Online"),
        ("/version/1/{lang}/id/b1310", "Johann Christian Bach in Datenausgabe 1", "Johann Christian Bach in Edition 1"),
        ("/version/1/{lang}/id/b1316", "Johann Sebastian Bach in Datenausgabe 1", "Johann Sebastian Bach in Edition 1"),
    )


def release(d):
    d.heading("Prüfungen vor einer neuen Datenausgabe", "Checks before a new data edition")
    d.steps(
        ("Quellen, Versionen und Prüfsummen der Eingaben feststellen. Abweichungen und zusätzliche Abrufe in einem Prüfprotokoll erfassen.", "Identify the sources, versions and input checksums. Record changes and supplementary retrievals in a review record."),
        ("Die öffentliche Projektion in einem eigenen Kandidaten erstellen. Den Umfang einschließlich Quellennachweisen, IDs, Vokabular und Ausnahmen prüfen.", "Build the public projection in a separate candidate. Verify scope, evidence, identifiers, vocabulary and exceptions."),
        ("Datenschutz und Rechte an der abgeleiteten Auslieferung prüfen. Stichproben über HTML, API, Linked Data, Suche und Dateidownloads hinweg wiederholen.", "Review privacy and rights in the derived distribution. Repeat representative checks across HTML, API, linked data, search and downloads."),
        ("Archivindex, Paketlisten, Dateiprüfsummen und Wiederherstellung prüfen. Manifest und aufgelöste ZIP-Pfade an repräsentativen Einträgen vergleichen.", "Check the archive index, package inventories, file checksums and recovery. Compare manifests and resolved ZIP paths for representative records."),
        ("Nummer, Ausgabedatum und konkrete Dateien gemeinsam dokumentieren. Öffentliche DOI- und W3ID-Ziele nach ihrer Freischaltung prüfen und erst dann in den Datenstand aufnehmen.", "Record the edition number, date and exact files together. Verify public DOI and W3ID targets after activation before binding them to the edition."),
    )
    d.heading("Datenpflege nach der Freigabe", "Maintaining the data after release")
    d.paragraph(
        "Korrekturen beginnen mit der ursprünglichen Kennung und dem betroffenen Beleg. Der bisherige Datenstand bleibt zitierbar. Eine redaktionelle Anmerkung kann die überlieferte Angabe mit eigener Urheberschaft und eigener Datierung einordnen. Korrekturen an den Katalogdaten werden in einer neuen Datenausgabe sichtbar. Für Zusammenführungen und zurückgenommene Einträge ist die frühere Kennung weiterhin adressierbar.",
        "A correction begins with the original identifier and affected evidence. The earlier edition remains citable. An editorial annotation can contextualise a source assertion with its own attribution and date. Corrections to the catalogue appear in a new data edition. Former identifiers remain addressable when records are merged or withdrawn.",
    )
    d.paragraph(
        "Neue Beiträge benötigen Eintragsart, Herkunft und Rechteangabe sowie eine Entscheidung darüber, welche Aussagen und Medien öffentlich bereitgestellt werden können. Für einen künftigen Import ist eine getrennte Prüfung mit dokumentierter Freigabe vorgesehen. Das veröffentlichte Angebot und seine Forschungsendpunkte sind lesend. Der Projektkontakt ist in den Anbieter- und Datenschutzhinweisen aufgeführt.",
        "New contributions need a record type, provenance and rights information, plus a decision about which assertions and media can be public. A future import would use a separate review and documented approval. The public site and research endpoints provide read-only access. The project contact is listed in the legal and privacy notices.",
    )
    d.heading("Einordnung des Freigabestands", "Release status")
    d.paragraph(
        "Die nummerierten Internetadressen und die API der registrierten Datenausgabe sind vom Archivdepot und vom künftigen Namensraum für persistente Adressen getrennt. Eine geprüfte Testbereitstellung stellt überprüfbare Inhalte bereit. Für die unabhängige Verfügbarkeit gehören die bestätigte Archivfreigabe, die anschließende DOI-Bindung, der externe Portable-Host und der W3ID-Auflösungstest zu eigenen Abnahmepunkten.",
        "The registered edition’s numbered web addresses and API are separate from the repository deposit and future persistent namespace. A verified deployment provides testable contents. Independent availability has separate acceptance points for repository release and DOI binding, an external Portable host, and verification of W3ID resolution.",
    )
    d.links(
        ("/api/v1/edition-description", "Prüfbare Metadaten zur Datenausgabe", "Verifiable edition metadata"),
        ("/{lang}/documentation/archive", "Archive und Einzelabruf", "Archives and individual file retrieval"),
        ("/{lang}/documentation/betrieb", "Betrieb und Wiederherstellung", "Operation and recovery"),
    )


PAGES = {
    "modell": ("Datenmodell und Felder", "Data model and fields",
               "Einträge, Aussagen, Beziehungen, Kennungen und ihre Nachweise.",
               "Records, statements, relationships, identifiers and their provenance.", model),
    "api": ("API und Suche", "API and search",
            "Nummerierte Schnittstellen, kombinierbare Filter und reproduzierbare Exporte.",
            "Versioned endpoints, combinable filters and reproducible exports.", api),
    "forschung": ("Forschung und Visualisierungen", "Research and visualisations",
                  "Beziehungsnetze, Ereignisse, Orte und technische Angaben untersuchen.",
                  "Investigate relationship networks, events, places and technical metadata.", research),
    "vernetzung": ("Linked Data und Nachnutzung", "Linked data and reuse",
                   "SKOS und SKOS-XL, Austauschgraph mit MODAVIS-ON und OMARO, CIDOC CRM.",
                   "SKOS and SKOS-XL, the MODAVIS-ON and OMARO exchange graph, and CIDOC CRM.", linked_data),
    "freigabe": ("Freigabe und Datenpflege", "Release and maintenance",
                 "Prüfschritte, Nachträge und Voraussetzungen für die dauerhafte Bereitstellung.",
                 "Review steps, amendments and prerequisites for independent access.", release),
}
