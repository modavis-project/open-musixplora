# openMusiXplora · Datenausgabe 1 / Data Edition 1

**Versions-DOI / Version DOI** `10.5281/zenodo.24567547` · **Zenodo** `24567547`

## Deutsch

Offizielles Erscheinungsdatum der Datenausgabe 1 ist der **1. Dezember 2026**. Stichtag für den übernommenen Leipziger musiXplora-Datenbestand ist der **13. Juli 2026**. Weitere Datenausgaben sind jährlich vorgesehen. Der 20. November 2026 in den technischen Verzeichnissen bezeichnet den früheren internen Datenstand.

Datenausgabe und Software: Dominik Ukolov (Digital Humanities, Friedrich-Schiller-University Jena). Herausgeber des ursprünglichen musiXplora am Musikinstrumentenmuseum der Universität Leipzig: Josef Focht. Der HDM-Datensatz zum ursprünglichen musiXplora nennt 51 weitere Mitwirkende. Die Namen sind im Leipziger Bearbeiterverzeichnis (F39) oder im Projektverzeichnis für musiXplora belegt.

Für die gesamte Datenausgabe zitieren Sie die Versions-DOI. Für einen einzelnen Eintrag geben Sie zusätzlich die originale musiXplora-Kennung an. Die Datenausgabe umfasst 221.004 einzeln abrufbare JSON-Datensätze in 31 ZIP-Dateien. Der zusätzliche Abgleich mit MODAVIS Navigator ist als eigene Komponente dokumentiert. Bei 22 Personen wurden Angaben zu Geburtsdatum und Geburtsort im öffentlichen Datenbestand geschützt.

1. Beginnen Sie mit `ro-crate-metadata.json`. Die Datei beschreibt die Bestandteile der Datenausgabe, ihre Formate, Rechte und Prüfsummen nach dem Heritage Deposit Manifest (HDM), Profil 1.0.0.
2. Entpacken Sie `hdm-collection-index.jsonl.gz`. Der Collection Index 1.0.0 enthält pro Zeile einen JSON-Eintrag. Suchen Sie nach der exakten Kennung im angegebenen Namensraum. Groß- und Kleinschreibung sowie Leerzeichen sind Bestandteil der Kennung.
3. Laden Sie die angegebene ZIP-Datei und öffnen Sie darin den verzeichneten Pfad. Prüfen Sie Länge und SHA-256 der entpackten Datei. Dieser Weg funktioniert auch dann, wenn ein Repositorium keine einzelnen ZIP-Einträge ausliefert.

**Beispiel Kinoorgel.** Kennung `4013925`, ZIP-Datei `records-0011.zip`, Pfad `records/e1/4013925.json`, entpackte Größe 465.842 Byte. Die gesondert hinterlegten RDF-Beispiele für dieses Objekt stehen im Komponentenarchiv unter `data/cidoc-crm/4013925.ttl` und `data/modon/4013925.jsonld`. Den Namen des Komponentenarchivs nennt `edition-snapshot.json`.

Die nativen Verzeichnisse `record-locations.jsonl.gz` und `index.json` bleiben für bestehende Anwendungen und Portable verfügbar. Das Dateiverzeichnis `EDITION-1-FILES.json` nennt seinen Prüfumfang ausdrücklich. Beachten Sie die Rechteangaben der einzelnen Bestandteile. Verweise auf externe Medien erteilen keine Nutzungsrechte an diesen Medien.

## English

The official release date of Data Edition 1 is **1 December 2026**. The cutoff for the original Leipzig musiXplora source data is **13 July 2026**. Further data editions are expected annually. The date 20 November 2026 in the technical indexes identifies an earlier internal snapshot.

Data edition and software: Dominik Ukolov (Digital Humanities, Friedrich-Schiller-University Jena). Josef Focht edited the original musiXplora at the Musikinstrumentenmuseum der Universität Leipzig. The HDM description of the original musiXplora credits 51 other contributors. Their names are documented in the Leipzig editorial register (F39) or in the project directory entry for musiXplora.

Cite the version DOI for the edition and include the original musiXplora identifier when citing one item. The edition contains 221,004 individual JSON records in 31 ZIP files. The MODAVIS Navigator reconciliation is documented in a separate supplement. Birth date and birthplace information was protected in the public data for 22 people.

1. Start with `ro-crate-metadata.json`. This Heritage Deposit Manifest (HDM profile 1.0.0) describes the components, formats, rights and checksums of the edition.
2. Decompress `hdm-collection-index.jsonl.gz`. Each line is a Collection Index 1.0.0 JSON entry. Look up the exact identifier in its declared namespace, preserving case and whitespace.
3. Download the named ZIP and extract the exact member path. Check the decoded byte length and SHA-256. This also works when a repository only serves complete ZIP files.

**Kinoorgel example.** Object `4013925` is stored in `records-0011.zip` at `records/e1/4013925.json`. It decodes to 465,842 bytes with SHA-256 `a286b17d1d48de759d2226769af97750e7f2bf563cbfc81d2a06071cb66e24e8`. Two separately deposited RDF examples describe the same object. Their paths are `data/cidoc-crm/4013925.ttl` and `data/modon/4013925.jsonld` in the component archive identified by `edition-snapshot.json`.

The native locator (`record-locations.jsonl.gz`) and Portable range index (`index.json`) remain available to existing readers. The legacy file inventory (`EDITION-1-FILES.json`) declares its checksum scope. Consult the rights statement for each component. Links to externally hosted media confer no licence to reuse those media.

[HDM profile](https://modavis-project.github.io/heritage-deposit-manifest/1.0/) · [Collection Index](https://modavis-project.github.io/heritage-deposit-manifest/collection-index/1.0/) · [Reference software v1.0.2](https://doi.org/10.5281/zenodo.24748435)
