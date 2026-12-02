"""Bilingual handbook chapters on identifiers, edition archives and recovery."""


def identifiers(d):
    d.heading("Eine Originalkennung, mehrere Darstellungen", "One original identifier, several representations")
    d.paragraph(
        "Die Leipziger Kinoorgel hat die Inventarnummer MIMUL 3925. Im Katalog trägt ihr Eintrag die musiXplora-Kennung 4013925. Dieselbe Kennung führt zur deutschen und englischen Ansicht, zum API-Datensatz und zu den Graphdateien. Groß- und Kleinschreibung sowie Leerzeichen gehören zur Kennung. In einer URL wird ein Leerzeichen als %20 geschrieben.",
        "The Leipzig cinema organ bears the inventory number MIMUL 3925. Its original musiXplora catalogue ID is 4013925. The same ID leads to the German and English pages, the API record and the graph files. Case and spaces are significant. A space in a URL is written as %20.",
    )
    d.table(
        [("Adresse auf dem Katalogserver", "Path on the catalogue server"), ("Verwendung", "Use")],
        [
            ("/id/4013925", ("Eintrag in der aktuellen Datenausgabe", "Record in the current data edition")),
            ("/version/1/id/4013925", ("Zitieradresse für Datenausgabe 1 vom 1. Dezember 2026", "Citation for data edition 1, issued on 1 December 2026")),
            ("/version/1/id/4013925/json", ("JSON mit Verweisen auf Beziehungen, Kennungen, Aussagen und Quellennachweise", "JSON with links to relationships, identifiers, statements and source references")),
            ("/version/1/id/4013925/modon", ("openMusiXplora-Austauschgraph mit MODAVIS-ON und OMARO in JSON-LD", "openMusiXplora exchange graph using MODAVIS-ON and OMARO in JSON-LD")),
            ("/version/1/id/4013925/cidoc-crm", ("Abbildung in CIDOC CRM als Turtle-Datei", "CIDOC CRM mapping in a Turtle file")),
        ],
    )
    d.heading("Einen Datenstand zitieren", "Citing a particular edition")
    d.paragraph(
        "Für ein Zitat übernimmt man den Titel, die Originalkennung, die Nummer und das Datum der Datenausgabe sowie die nummerierte Adresse. Weitere Datenausgaben sind jährlich vorgesehen. Ändern sich die Forschungsdaten, erhält die nächste Datenausgabe eine eigene Nummer. Eine neue Verpackung derselben Daten lässt sich anhand ihres Dateiverzeichnisses und der Prüfsummen unterscheiden. Frühere nummerierte Adressen behalten ihre Bedeutung.",
        "A citation gives the title, original ID, edition number, issue date and numbered URL. Further data editions are expected annually. A change to the research data receives a new edition number. A repackaging of the same data can be identified by its file manifest and checksums. Earlier numbered URLs continue to identify their original edition.",
    )
    d.links(("/version/1/id/4013925", "Kinoorgel in Datenausgabe 1", "Cinema organ in data edition 1"),
            ("/{lang}/citation", "Zitierhinweise", "Citation guidance"),
            ("/api/v1/editions", "Verzeichnis der Datenausgaben (JSON)", "Edition register (JSON)"))
    d.heading("Wie die geplante W3ID-Weiterleitung funktioniert", "How the proposed W3ID redirect works")
    d.paragraph(
        "Für die ursprünglichen Kennungen ist der Namensraum w3id.org/musixplora vorgesehen. Die Regeln sind vorbereitet. Für Zitate stehen bereits die nummerierten Adressen auf musixplora.modavis.org zur Verfügung. Das folgende Beispiel zeigt den vorgesehenen Ablauf nach der Registrierung.",
        "The proposed namespace for the original identifiers is w3id.org/musixplora. Its redirect rules have been prepared. Numbered URLs on musixplora.modavis.org are already available for citations. The example shows what would happen after registration.",
    )
    d.steps(
        ("Der Browser fordert https://w3id.org/musixplora/version/1/id/4013925 an. W3ID antwortet mit HTTP 303 und der Zieladresse im Feld Location.",
         "The browser requests https://w3id.org/musixplora/version/1/id/4013925. W3ID responds with HTTP 303 and the destination URL in its Location header."),
        ("Der Browser ruft die Zieladresse auf. Der Katalog liefert die Ansicht in der gewünschten Sprache. Accept: application/json liefert das API-Profil des Eintrags. Accept: application/ld+json ohne Profilparameter liefert die kompakte Beschreibung mit Schema.org. Die Endungen /modon und /cidoc-crm führen zu den jeweiligen Graphdateien.",
         "The browser follows the redirect. The catalogue serves the requested language. Accept: application/json selects the API record profile. Accept: application/ld+json without a profile parameter selects the compact Schema.org description. The /modon and /cidoc-crm suffixes lead to the respective graph files."),
        ("Bei einem Serverwechsel kann das Projekt die Regeln auf einen geprüften Spiegel umstellen. Originalkennung, Datenausgabe und gewünschtes Format bleiben dabei erhalten.",
         "If the host changes, the project can point the rules at a verified mirror. The original ID, edition and requested format are preserved."),
    )
    d.links(("https://w3id.org/", "Weiterleitungsdienst w3id.org", "The w3id.org redirection service"))


def edition_one_archive_files(d):
    d.paragraph(
        "Die einzelnen JSON-Dateien der Datenausgabe 1 lassen sich direkt aus den 31 Eintragsarchiven auf Zenodo abrufen. Das Dateiverzeichnis nennt für jede Originalkennung den ZIP-Namen und den genauen Pfad. Für die Kinoorgel lautet dieser Pfad records/e1/4013925.json im Archiv records-0011.zip.",
        "Zenodo serves individual JSON files from the 31 record archives in Edition 1. The record index gives the ZIP filename and exact member path for each original ID. The cinema organ is stored at records/e1/4013925.json in records-0011.zip.",
    )
    d.paragraph(
        "Die beiden RDF-Dateien zur Kinoorgel stehen hier in den archivierten Fassungen bereit. Portable und der Katalogserver liefern die geprüften Dateien aus. Auf Zenodo sind beide im vollständigen Komponentenarchiv abrufbar. Dessen Dateiname steht in edition-snapshot.json unter componentBundle.path.",
        "The two RDF files for the cinema organ are available here as archived. Portable and the catalogue server serve the verified files. On Zenodo, download the complete component ZIP to obtain both. Its filename is recorded in edition-snapshot.json under componentBundle.path.",
    )
    d.links(("https://zenodo.org/records/24567547/files/records-0011.zip/container/records/e1/4013925.json",
             "Kinoorgel als Archiv-JSON auf Zenodo", "Archival JSON for the cinema organ on Zenodo"),
            ("/version/1/data/modon/4013925.jsonld", "MODAVIS-ON und OMARO (JSON-LD)", "MODAVIS-ON and OMARO (JSON-LD)"),
            ("https://zenodo.org/api/records/24567547/files/edition-components-ca168f919cebe1332368be0db43299026b460a434f60fea476398d8681bb116a.zip/content",
             "Komponentenarchiv auf Zenodo (ZIP)", "Component ZIP on Zenodo"))


def portable_access(d):
    d.paragraph(
        "Der Browser lädt die benötigten komprimierten Datenblöcke aus dem Verzeichnis blocks/ mit einer gewöhnlichen HTTP-GET-Anfrage. Er prüft die entpackten Daten anhand der SHA-256-Prüfsumme in index.json. Dieser Zugriff funktioniert auf GitHub Pages und auf einem lokalen Webserver. Für die dynamische REST-API ist ein laufender Katalogserver erforderlich.",
        "The browser fetches each required compressed block from the blocks/ directory with an ordinary HTTP GET request. It checks the decompressed bytes against the SHA-256 digest in index.json. This works on GitHub Pages and on a local web server. The dynamic REST API requires a running catalogue server.",
    )
    if d.selector == "1":
        d.links((f"https://modavis-project.github.io/open-musixplora/version/1/record.html?lang={d.lang}&id=4013925",
                 "Die Kinoorgel in openMusiXplora Portable auf GitHub Pages", "The cinema organ in openMusiXplora Portable on GitHub Pages"))


def archives(d):
    d.heading("Welche Datei brauche ich?", "Which file do I need?")
    d.table(
        [("Vorhaben", "Task"), ("Datei oder Format", "File or format")],
        [
            (("Viele Einträge auswerten", "Analyse many records"), ("catalogue.jsonl.gz enthält den Katalogexport zeilenweise. place-snapshot.json ergänzt die separat überlieferten Ortsdaten.", "catalogue.jsonl.gz contains the base export, one JSON record per line. place-snapshot.json supplies the separately preserved place data.")),
            (("Tabellen auswerten", "Query tabular data"), ("catalogue-csv.zip enthält CSV-Tabellen. catalogue.sqlite.gz lässt sich entpackt mit SQL abfragen.", "catalogue-csv.zip contains CSV tables. Uncompress catalogue.sqlite.gz to query the database with SQL.")),
            (("Beziehungen oder Begriffe untersuchen", "Study relationships or vocabulary"), ("relationships.nt.gz enthält Beziehungen als RDF-Tripel. vocabulary.json verzeichnet die kontrollierten Begriffe und ihre Sprachfassungen.", "relationships.nt.gz contains relationship data as RDF triples. vocabulary.json lists controlled terms and their language forms.")),
            (("Einen einzelnen Eintrag nachnutzen", "Reuse one entry"), ("Das Archiv-JSON enthält das Profil und die zugehörigen Sammlungen. Der Einzelindex nennt den genauen Speicherort.", "The archival JSON contains the profile and its collections. The record index gives the exact file location.")),
        ],
    )
    d.links(("/{lang}/downloads", "Dateien und Prüfsummen der Datenausgabe", "Edition files and checksums"),
            ("/api/v1/edition-description", "Umfang, Herkunft und Nutzungsbedingungen (JSON)", "Coverage, provenance and terms of use (JSON)"))
    d.heading("Die Kinoorgel im Archiv finden", "Finding the cinema organ in the archive")
    d.paragraph(
        "Im Paket für Datenausgabe 1 enthält record-locations.jsonl.gz je Originalkennung einen Eintrag mit Datensatztyp, ZIP-Datei, Pfad im ZIP, Dateigröße und SHA-256-Prüfsumme. Die JSON-Dateien verteilen sich auf 31 ZIP-Archive. Hier ein Auszug aus dem Verzeichnis.",
        "In the data edition 1 package, record-locations.jsonl.gz lists each original ID with its record type, ZIP filename, path inside the ZIP, file size and SHA-256 checksum. The JSON files are distributed across 31 ZIP archives. This is an excerpt from the index.",
    )
    d.code('{"id":"4013925", "type":"Object", "archive":"records-0011.zip",\n'
           ' "member":"records/e1/4013925.json", "bytes":465842,\n'
           ' "sha256":"a286b17d1d48de759d2226769af97750e7f2bf563cbfc81d2a06071cb66e24e8"}')
    d.paragraph(
        "Man entpackt die angegebene Datei und vergleicht ihre SHA-256-Prüfsumme mit dem Eintrag im Verzeichnis. Die zugehörige CIDOC-CRM-Datei liegt unter data/cidoc-crm/4013925.ttl in einem separaten ZIP. Dessen Namen nennt edition-snapshot.json im Feld componentBundle.path.",
        "Extract the named file and compare its SHA-256 checksum with the index entry. The CIDOC CRM file has the path data/cidoc-crm/4013925.ttl inside a separate ZIP. The componentBundle.path field in edition-snapshot.json gives that ZIP’s filename.",
    )
    d.heading("Hinterlegung auf Zenodo", "Archiving the edition on Zenodo")
    if d.data.get("version_doi"):
        doi = d.data["version_doi"]
        d.links(("https://doi.org/" + doi, "Datenausgabe auf Zenodo", "Data edition on Zenodo"))
    elif d.selector == "1":
        d.paragraph(
            "Datenausgabe 1 ist bei Zenodo unter dem Versions-DOI 10.5281/zenodo.24567547 veröffentlicht. Einzelne Einträge lassen sich über ihre nummerierte Eintragsadresse zitieren. Das Dateiverzeichnis EDITION-1-FILES.json führt die Bestandteile der Hinterlegung und ihre Prüfsummen auf.",
            "Zenodo has published Edition 1 under the version DOI 10.5281/zenodo.24567547. Cite individual records using their numbered URLs. EDITION-1-FILES.json lists the deposit files and their checksums.",
        )
    else:
        d.paragraph(
            "Für diese Datenausgabe verzeichnet der Katalog bislang keinen öffentlichen Versions-DOI. Verwenden Sie die nummerierte Katalogadresse für Zitate.",
            "The catalogue does not yet list a public version DOI for this edition. Use the numbered catalogue URL for citations.",
        )
    if d.selector == "1":
        d.paragraph(
            "Die Eintragsarchive bewahren den Leipziger Datenstand. Die Zuordnungen zu MODAVIS Navigator liegen als eigene, versionierte Ergänzung in JSON, CSV und Web Annotation JSON-LD vor. Um beides zusammenzuführen, verwendet man die ursprüngliche musiXplora-Kennung genau in ihrer überlieferten Schreibweise. EDITION-1-NAVIGATOR.md erläutert die Zuordnung am Beispiel der Orgelbauer.",
            "The record archives preserve the Leipzig data. The MODAVIS Navigator links form a separately versioned component in JSON, CSV and Web Annotation JSON-LD. To combine them, use the original musiXplora identifier exactly as recorded. EDITION-1-NAVIGATOR.md illustrates this join with organ-builder records.",
        )
    if d.selector == "1":
        edition_one_archive_files(d)
    else:
        d.paragraph(
            "Ein Direktlink auf eine Datei in einem veröffentlichten ZIP setzt die Nummer der Zenodo-Version, den ZIP-Namen und den genauen Dateipfad voraus. Die Einzeldateiauslieferung ist je Archiv zu prüfen.",
            "A direct link to a file inside a published ZIP requires the Zenodo version record number, ZIP filename and exact member path. Check member delivery separately for each archive.",
        )
    d.code("https://zenodo.org/records/{version_record}/files/{zip}/container/{member}")
    d.paragraph(
        "Ein geplanter projektübergreifender Dienst soll auch einen Versions-DOI und einen Dateipfad annehmen. Anhand des zugehörigen Verzeichnisses kann er die Datei im richtigen Archiv ermitteln. Ein unabhängiger Spiegel dieses Dienstes ist vorgesehen.",
        "A proposed service shared by several projects would also accept a version DOI and a file path. It would use the corresponding manifest to locate the file in the correct archive. An independent mirror of this service is planned.",
    )
    d.links(("/version/1/data/cidoc-crm/4013925.ttl", "Kinoorgel als Turtle-Datei", "Cinema organ in Turtle"),
            ("https://help.zenodo.org/docs/deposit/manage-versions/", "Versionierung bei Zenodo", "Zenodo versioning"))


def operations(d):
    d.heading("Katalogserver und statischer Zugang", "The catalogue server and static access")
    d.paragraph(
        "Der öffentlich erreichbare Katalogserver bietet die Suche, frei kombinierbare Filter und eine REST-API mit seitenweisem Abruf. Seine beiden Anwendungsinstanzen nutzen denselben Datenträger. Ein unabhängiger öffentlicher Spiegel auf einem zweiten Host ist vorgesehen. Die Wiederherstellung aus einer getrennt aufbewahrten Kopie wurde lokal erprobt.",
        "The public catalogue server provides search, combinable filters and a paginated REST API. Its two application instances share a disk. An independent public mirror on a second host is planned. Recovery from a separately held copy has been tested locally.",
    )
    d.paragraph(
        "openMusiXplora Portable lässt sich auf einem gewöhnlichen Webserver für statische Dateien betreiben. Für die Kinoorgel öffnet der Browser die folgende Datei und lädt den passenden Datenblock. Darin stehen auch technische Angaben, Beziehungen und Belegverweise. Für einen Abruf ohne Netz können die Archive lokal entpackt und durchsucht werden.",
        "openMusiXplora Portable can run on an ordinary static file host. To display the cinema organ, the browser opens the following file and loads the relevant data block. The record includes technical details, relationships and source references. For offline access the archives can be extracted and searched locally.",
    )
    d.code("version/1/record.html?lang=" + d.lang + "&id=4013925")
    portable_access(d)
    d.paragraph(
        "Portable enthält RDF-Downloads für ausgewählte Beispiele. Aus dem entpackten Paket lassen sich für jede Originalkennung lokal beide Graphdateien erzeugen. Die Anleitung zu Linked Data führt die Befehle am Beispiel der Hupfeld-Notenrolle vor.",
        "Portable bundles RDF downloads for selected examples. The extracted package can generate both graph files locally for every original identifier. The linked data guide demonstrates the commands on the Hupfeld piano roll.",
    )
    d.heading("Wiederherstellung bei einem Ausfall", "Restoring service after an outage")
    d.steps(
        ("Datenausgabe und Dateiverzeichnis aus einer getrennt aufbewahrten Kopie bestimmen. Die archivierten Dateien anhand unabhängig aufbewahrter SHA-256-Werte und Größen prüfen.",
         "Identify the edition and its inventory from a separately held copy. Check the archived files against independently retained SHA-256 checksums and sizes."),
        ("Für den Katalogbetrieb die Datenbank wiederherstellen und den Suchindex aufbauen. Für einen statischen Spiegel die Dateien der nummerierten Ausgaben unter ihren geprüften Pfaden bereitstellen.",
         "Restore the database and rebuild the search index to run the catalogue. For a static mirror, place the numbered editions’ files at their verified paths."),
        ("Beide Sprachfassungen, Originalkennungen, Belegverweise und Ausgabeformate von außen prüfen. Auch Kennungen mit abweichender Großschreibung oder einem abschließenden Leerzeichen testen. Erst nach erfolgreicher Prüfung die Weiterleitung umstellen.",
         "From outside the host, test both languages, original IDs, evidence links and response formats. Include IDs differing only in case and an ID ending in a space. Switch the redirect after these checks pass."),
    )
    d.links(("/version/1/{lang}/guides/offline-data", "Anleitung zur lokalen Auswertung", "Guide to working with the data offline"),
            ("/version/1/{lang}/guides/linked-data", "RDF-Dateien lokal erzeugen", "Generate RDF files offline"),
            ("/version/1/downloads/manifest.json", "Dateiverzeichnis des Katalogexports", "File manifest for the base catalogue"))


PAGES = {
    "kennungen": ("Originalkennungen und Zitieradressen", "Original identifiers and citations",
                  "Einen Datenstand zitieren und die geplante Weiterleitung über W3ID nachvollziehen.",
                  "Cite an edition and follow the proposed W3ID redirect.", identifiers),
    "archive": ("Archivdateien und Zenodo", "Archive files and Zenodo",
                "Die passende Datei wählen und einen einzelnen Katalogeintrag im Archiv finden.",
                "Choose a file format and locate an individual catalogue record in the archive.", archives),
    "betrieb": ("Spiegelung und Wiederherstellung", "Mirroring and recovery",
                 "Den statischen Zugang nutzen und eine geprüfte Datenausgabe wiederherstellen.",
                 "Use static access and restore a verified data edition.", operations),
}
