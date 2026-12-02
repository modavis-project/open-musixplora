# Einzelne Datensätze aus einer archivierten Datenausgabe abrufen

Die Original-ID bezeichnet den Katalogeintrag. Die Nummer der Datenausgabe legt fest, welchen Stand man zitiert. Für Johann Heinrich Silbermann lautet die Zitieradresse [openMusiXplora, Datenausgabe 1, s4164](https://musixplora.modavis.org/version/1/id/s4164). Die [JSON-Schnittstelle desselben Datenstands](https://musixplora.modavis.org/version/1/api/v1/entities/s4164) liefert das Profil und Verweise auf seine Teilbestände. Das Archivpaket bietet einen zweiten Zugang. Es enthält den vollständigen öffentlichen Datensatz mit seinen Beziehungen, Identifikatoren, Aussagen und Belegverweisen in einer einzigen JSON-Zeile.

## Dateiaufbau und Prüfung

Das Paket besteht aus einer gewöhnlichen ZIP-Datei, dem Suchindex `index.json`, einer Prüfsummenliste, einer Browseransicht und einem eigenständig verwendbaren Python-Leseprogramm. Der Index ordnet die Original-IDs sortierten Blöcken zu. Zu jedem Block hält er den Dateipfad im ZIP, die Position des komprimierten Inhalts, seine Länge, die entpackte Größe und die SHA-256-Prüfsumme des entpackten Inhalts fest. Ein Block umfasst gewöhnlich bis zu einem MiB entpackte Daten. Ein einzelner größerer Datensatz bleibt vollständig in seinem Block. Jede JSON-Zeile enthält genau einen Eintrag. Großschreibung, Leerzeichen und Satzzeichen der ID sind bedeutungstragend.

1. Das Leseprogramm lädt den Index und prüft ihn gegen die für diese Datenausgabe festgehaltene SHA-256-Prüfsumme.
2. Für die gesuchte ID ermittelt es den passenden Block. Eine HTTP-Anfrage mit `Range` fordert nur die zugehörigen komprimierten Bytes an.
3. Das Programm prüft die zurückgemeldeten Bytepositionen, entpackt den Block und prüft Größe und SHA-256. Erst danach gibt es die Zeile mit der exakt übereinstimmenden ID aus.

Die vorhandenen Gzip-Gesamtexporte eignen sich für vollständige Downloads. Für einen Einzelabruf müsste ein Leser den fortlaufenden Datenstrom bis zum betreffenden Eintrag entpacken oder zusätzlich einen Gzip-Suchindex erhalten. Eine JSON-Datei je Original-ID innerhalb eines ZIP wäre ebenfalls möglich. Das ZIP-Verzeichnis für die Datensätze hätte dann 221.004 Einträge, und wiederholte Feldnamen würden für jeden Eintrag gesondert komprimiert. Die gewählte Gruppierung benötigt dafür 2.419 ZIP-Einträge. Dafür lädt ein Einzelabruf auch die benachbarten Zeilen seines Blocks.

Das ZIP lässt sich mit jedem üblichen ZIP-Programm entpacken. Die Datensätze und Belegnachweise stehen dann unter `records/` und `evidence/` als UTF-8-JSONL zur Verfügung. Unter `metadata/` liegen unter anderem die Vokabulare, die vollständigen ergänzenden Ortsdaten, die externe Konkordanz und die Herkunftsangaben. In den Einträgen bleiben die Provenienzen der Quellen getrennt nachvollziehbar. Die Medien selbst unterliegen den jeweiligen Nutzungsrechten. Das Paket überliefert die öffentlich freigegebenen Metadaten und Medienverweise.

## Erprobung mit Datenausgabe 1

Das geprüfte Paket umfasst 221.004 Original-IDs, davon 220.042 aus dem Katalogexport und weitere 962 aus dem Ortsdatenabruf vom 13. Juli 2026. Die 2.745.870 Belegverweise im Katalogexport beziehen sich auf 2.387.222 verschiedene Belegdatensätze. Der Index ist 687.952 Byte, die ZIP-Datei 294.204.393 Byte groß. Ein einziger Abruf des Index reicht aus, um die komprimierten Blöcke der folgenden drei Datensätze zu finden.

| Original-ID | Eintrag | Komprimierter Archivblock |
| --- | --- | ---: |
| `s4164` | Johann Heinrich Silbermann, mit neun Beziehungen, zehn Identifikatoreinträgen, 22 Aussagen und 41 Belegverweisen | 91.612 Byte |
| `1002679` | Leipzig, einschließlich der gesondert überlieferten Ortsdaten und Mitgliederlisten | 103.934 Byte |
| `3000401` | Universitätsarchiv Leipzig, als Referenz im Ortsdatenabruf überliefert | 30.385 Byte |

Für Johann Heinrich Silbermann nennt das Verzeichnis den Bytebereich `162941921–163033532` im 294.204.393 Byte großen Archiv. Bei einer erfolgreichen Teilanfrage antwortet der Server mit `206 Partial Content`. Der Datensatz enthält unter anderem den Beleg `6a65fa28ae977afe23c1c322-19527`. Dieser Beleg lässt sich mit derselben Technik abrufen. Er liefert die Quellenkategorie, die ursprüngliche Zeilennummer sowie die Prüfsummen der Quelldatei und der Quellenzeile. Ein Beleg aus dem ergänzenden Ortsdatenabruf verweist auf den jeweiligen Ort und die Prüfsumme der überlieferten Antwortdaten.

```sh
python3 portable_records.py index.json s4164
python3 portable_records.py index.json s4164 --receipt
python3 portable_records.py index.json 6a65fa28ae977afe23c1c322-19527 --kind evidence
python3 portable_records.py index.json 'c0132 ' --raw
```

Mit `--raw` erhält man die geprüfte JSON-Zeile bytegetreu samt abschließendem Zeilenumbruch. Der lesefreundlich eingerückte Standardmodus enthält dieselben Daten. Mit `--receipt` erhält man einen maschinenlesbaren Nachweis mit Datenausgabe, Original-ID, Prüfsumme der einzelnen JSON-Zeile, Prüfsummen von Index und ZIP sowie Dateipfad und Byteposition des verifizierten Blocks. Für einen Abruf über HTTPS gibt man die URL von `index.json` und deren unabhängig festgehaltene Prüfsumme mit `--index-sha256` an. Mit `--archive` lässt sich eine identische lokale Kopie oder ein Spiegelserver auswählen. Wenn der Server keine Teilanfragen unterstützt, nennt das Programm die Größe des vollständigen Downloads. Er kann mit `--full-download-limit` in Byte freigegeben werden. Das Programm prüft dann das gesamte ZIP.

Die aktuelle Portable-Oberfläche verknüpft Ortsangaben mit den Ortseinträgen der Datenausgabe. So führt „Leipzig“ im Eintrag zu Busoni zum Tätigkeitsort mit der Kennung `1002679`. Beruht die Verknüpfung allein auf einem eindeutigen Ortsnamen, kennzeichnet die Oberfläche dies als Namensabgleich. Mehrdeutige Angaben bleiben als Text erhalten. Beim lokalen Aufbau mit dem [Portable-Installationsskript](GITHUB_PAGES.md#stage-the-reviewed-edition-locally) entstehen dieselben Verweise. Die Prüfsummen der archivierten Eintragsdateien gelten weiterhin.

## Anwendung auf W3ID und Zenodo

Der Versions-DOI identifiziert genau eine Datenausgabe. Für Datenausgabe 1 lautet er [10.5281/zenodo.24567547](https://doi.org/10.5281/zenodo.24567547). Jede weitere Datenausgabe erhält eine eigene Version auf Zenodo. Die Prüfsummen von Suchindex und ZIP werden auch in einer unabhängig aufbewahrten Beschreibung der Datenausgabe festgehalten. Für eine neue Datenausgabe werden die neuen Dateipositionen aus dem archivierten ZIP ermittelt. Werden ausschließlich Verpackung oder Kompression geändert, erhält diese technische Fassung eine neue Prüfsumme und eine eigene Zuordnung. Die zitierte Fassung bleibt erhalten.

Die vorbereitete W3ID-Weiterleitung führt die Original-ID zur HTML-Darstellung oder zum JSON-Endpunkt. Für diesen regulären Zugang genügen Weiterleitungen und der bestehende Katalogdienst bzw. ein vorbereiteter statischer Spiegel. Ein Versions-DOI öffnet die Zenodo-Seite für die gesamte Datenausgabe. Beim Lesen des blockweise gepackten Portable-Archivs wertet ein Programm den Index aus, entpackt den benötigten Block und wählt den Datensatz aus. In den 31 Eintragsarchiven auf Zenodo liegt dagegen jeder Datensatz als eigene JSON-Datei vor. Das mitgelieferte Leseprogramm und die statische Browseransicht übernehmen diese Schritte. Bei gemeinsamer Bereitstellung der Dateien auf einem Webserver mit Unterstützung für Teilanfragen öffnet etwa `record.html?id=s4164` den Datensatz von Johann Heinrich Silbermann. Die Prüfsumme des Index ist in der mitgelieferten Browseransicht fest hinterlegt. Für einen extern gehosteten Archivbestand lässt sich die absolute URL einer bestimmten ZIP-Dateiversion bei der Erstellung in der Browseransicht hinterlegen. Die betreffende Domain muss den Lesezugriff mit CORS zulassen. Ist `Content-Range` lesbar, prüft die Ansicht zusätzlich die vom Server angegebenen Positionen. Blendet der Browser den Header bei einem domänenübergreifenden Abruf aus, verlangt die Ansicht weiterhin Status 206, die erwartete komprimierte Länge, die richtige entpackte Größe, die geprüfte SHA-256 des Blocks und die genaue Original-ID. Damit ist die Identität des Inhalts überprüfbar. Die vom Server gemeldeten Positionen lassen sich in diesem Fall nicht eigens bestätigen. Als eigenständige JSON-Datei ist der Datensatz über die API oder seinen Direktlink auf Zenodo abrufbar. Suchanfragen über viele Einträge sind weiterhin Aufgabe der indexierten Katalog-API bzw. einer lokalen Datenbank.

Das Vorbild aus dem Standard für *Virtual Acoustic Objects* unterscheidet ein logisches Objekt, eine konkrete digitale Repräsentation und die Datei, in der sie überliefert wird. Der VAO-Standard verankert die konkrete Dateifassung und verlangt eine Prüfung der entpackten Repräsentation. openMusiXplora übernimmt dieses Vorgehen für die Ausgabenbindung und Integritätsprüfung. Die hier verwendete Verpackung bündelt mehrere JSON-Zeilen pro komprimiertem ZIP-Mitglied. Das hält auch bei über 220.000 Original-IDs den Suchindex klein. Eine Prüfsumme des Blocks und die exakte ID-Prüfung sichern den einzelnen Abruf. [VAO Dynamic Delivery 0.6.0](https://github.com/modavis-project/vao-standard/blob/v0.6.0/Docs/VAO_DYNAMIC_DELIVERY_PROFILE_0.6.0.md) · [VAO Zenodo Profile 0.6.0](https://github.com/modavis-project/vao-standard/blob/v0.6.0/Docs/VAO_ZENODO_PROFILE_0.6.0.md)

Am 20. November 2026 lieferte Zenodo bei einer Leseprobe am bereits veröffentlichten VAO-Standardarchiv genau die angeforderten 16 Byte mit Status 206. Beim Zugriff von der Katalogdomain aus erlaubte Zenodo das Lesen der Datei, gab den Antwort-Header `Content-Range` aber nicht für Browser-JavaScript frei. Auch Chrome konnte die angeforderten 16 Byte unmittelbar von Zenodo lesen. In einem gesonderten Test mit zwei verschiedenen Webadressen wurde der vollständige Abruf eines openMusiXplora-Datensatzes mit ausgeblendetem Antwort-Header geprüft. Der domänenübergreifende Modus prüft in diesem Fall den gelieferten Inhalt. Die vollständige Prüfung einschließlich der gemeldeten Positionen steht bei einer bytegleichen Kopie auf demselben statischen Webhost sowie im Python-Leseprogramm zur Verfügung. Bei einer späteren Hinterlegung sind Teilanfragen, CORS-Header, Dateigröße, Indexprüfsumme und einzelne Original-IDs an der konkreten Datei erneut zu prüfen. [Veröffentlichter VAO-Standard](https://doi.org/10.5281/zenodo.23287792) · [HTTP-Teilanfragen nach RFC 9110](https://www.rfc-editor.org/rfc/rfc9110.html#section-14)

## Erstellung und lokale Hinterlegungsvorbereitung

```sh
python3 build_portable_records.py /pfad/zur/archivierten-datenausgabe /ziel/datenausgabe-1
python3 ops/prepare_zenodo.py /pfad/zur/archivierten-datenausgabe \
  --portable-index /ziel/datenausgabe-1/index.json --creator 'Bestätigte Urheberangabe'
```

Das erste Kommando prüft die verwendeten Ausgabedateien und schreibt das Paket in ein neues Verzeichnis. Mit `--archive-url` lässt sich bei der Erstellung die HTTPS-Datei einer festgelegten Archivversion hinterlegen. Ohne diese Angabe erwartet die Browseransicht das ZIP im selben Verzeichnis. Die URL muss sich auf genau die Bytes beziehen, deren Prüfsumme im Index steht. Das zweite erstellt lokal eine Metadaten- und Dateiliste für die registrierte Datenausgabe einschließlich Hauptbestand, Ortsdaten, Vokabular und optionalem ZIP. Zur Versionsbindung gehören die geprüfte Ausgabenkennung, das Ausgabedatum, die versionsgebundene Zitieradresse und beide Komponentenkennungen. Für die frühere, alleinstehende Katalogdistribution akzeptiert das Werkzeug weiterhin ein Verzeichnis `downloads/`. Mit `--inventory-only` lässt sich die vollständige Dateiliste bereits vor der Bestätigung der Urheberschaft prüfen. Es erfolgt keine Übermittlung an Zenodo.

Für einen später eingerichteten statischen Spiegel kann man die Browseransicht gesondert erzeugen. Dazu übernimmt man die bereits geprüfte Indexdatei und trägt die unveränderliche ZIP-Dateiadresse der betreffenden Datenausgabe ein. Index und ZIP behalten ihre Prüfsummen. Die neu erzeugte HTML-Datei erhält eine eigene Prüfsumme.

```sh
python3 portable_viewer.py "$INDEX_SHA256" --archive-url "$VERSIONIERTE_ZIP_URL" > /ziel/spiegel/record.html
```

Nach der Veröffentlichung auf Zenodo lässt sich der Versions-DOI im Verzeichnis der Datenausgaben hinterlegen. Das Werkzeug prüft die veröffentlichte Indexdatei und das vollständige ZIP-Archiv. Es speichert den Versions-DOI, die Zenodo-Datensatznummer sowie die versionsgebundenen Dateiadressen und SHA-256-Prüfsummen bei der jeweiligen Datenausgabe. Auch nach einer späteren Veröffentlichung verweisen ihre Zitierangaben weiterhin auf dieselbe Zenodo-Version. [Betriebsanleitung](ops/README.md)

## Einzelindex und zitierbare redaktionelle Fassungen

`record-locations.jsonl.gz` enthält pro Originalkennung eine JSON-Zeile. Sie nennt die Eintragsart, die ZIP-Datei, den Pfad im Archiv, die Länge der entpackten Datei und deren SHA-256-Prüfsumme. Groß- und Kleinschreibung sowie Leerzeichen gehören zur Kennung. Das Schema steht in `record-location.schema.json`. Für die Kinoorgel enthält Datenausgabe 1 beispielsweise diesen Eintrag:

```json
{"id":"4013925","type":"Object","archive":"records-0011.zip","member":"records/e1/4013925.json","bytes":465842,"sha256":"a286b17d1d48de759d2226769af97750e7f2bf563cbfc81d2a06071cb66e24e8"}
```

Dieses Beispiel liest die Datei aus einer lokalen Portable-Datenausgabe und prüft die entpackten Bytes. Das Skript wird im Verzeichnis der Datenausgabe ausgeführt.

```python
import gzip, hashlib, json, zipfile
from pathlib import Path

with gzip.open("record-locations.jsonl.gz", "rt", encoding="utf-8") as lines:
    row = next(r for r in map(json.loads, lines) if r["id"] == "4013925")
with zipfile.ZipFile(Path("native") / row["archive"]) as archive:
    raw = archive.read(row["member"])
assert len(raw) == row["bytes"] and hashlib.sha256(raw).hexdigest() == row["sha256"]
print(json.loads(raw)["profile"]["label"])
```

Für Datenausgabe 1 setzt sich der Direktlink aus der Nummer des Zenodo-Versionsdatensatzes (24567547), dem ZIP-Namen aus dem Verzeichnis und dem Pfad innerhalb des ZIPs zusammen. Für die Kinoorgel ergibt das `records-0011.zip` und `records/e1/4013925.json`. Für jedes der 31 Eintragsarchive wurde der Abruf mindestens einer Einzeldatei ohne Anmeldung geprüft. Jede weitere Datenausgabe erhält ein eigenes Verzeichnis mit eigenen Prüfsummen. [Archiv-JSON der Kinoorgel](https://zenodo.org/records/24567547/files/records-0011.zip/container/records/e1/4013925.json)

Die beiden archivierten RDF-Beispiele zur Kinoorgel liegen im Komponentenarchiv unter `data/cidoc-crm/4013925.ttl` und `data/modon/4013925.jsonld`. Über den Katalogserver und Portable lassen sie sich einzeln abrufen. Für den Bezug direkt von Zenodo lädt man das vollständige Komponentenarchiv und entnimmt die benannte Datei. Die CLI kann den Abruf und die Prüfung von Dateigröße und SHA-256 übernehmen. [Komponentenarchiv auf Zenodo](https://zenodo.org/api/records/24567547/files/edition-components-ca168f919cebe1332368be0db43299026b460a434f60fea476398d8681bb116a.zip/content) · [CLI-Anleitung](OPENMXP_CLI.md)

`edition-snapshot.json` verzeichnet die Datenkomponenten, den Einzelindex, die JSON-LD-Kontexte, die Austauschprofile, die Konvertierungsprogramme und die redaktionellen Anmerkungen. Der Stichtag für die Leipziger musiXplora-Quelldaten ist der 13. Juli 2026. Der technische Datenstand vom 20. November und die Hupfeld-Anmerkung vom 22. November gehören zur Datenausgabe 1 mit dem offiziellen Veröffentlichungsdatum 1. Dezember 2026. Weitere Datenausgaben sind jährlich vorgesehen. Für einen präzisen Verweis auf die Anmerkung dienen ihre datierte URI und die SHA-256-Prüfsumme der Fassung. Die dauerhaft adressierbaren Kopien liegen unter `annotation-versions/{SHA-256}.json` und `edition-snapshots/{SHA-256}.json`. Das in jedem Snapshot genannte ZIP bewahrt die zugehörigen Begleitdateien gemeinsam mit den Fassungen der Anmerkungen.

`python3 graph-export.pyz . cidoc-crm 4013925` gibt die Abbildung auf CIDOC CRM im Format Turtle aus. Der Parameter `modon` liefert den openMusiXplora-Austauschgraphen im Format JSON-LD. Dieser verwendet Begriffe aus dem MODAVIS Ontology Network (MODAVIS-ON) und aus OMARO. Beide Befehle stehen für alle Einträge zur Verfügung und lesen die lokalen Datenblöcke. `graph-profiles.json` nennt Dateipfade und Prüfsummen der mitgelieferten Beispiele.

Beim erneuten Aufbau derselben Ausgabe übernimmt `build_static_site.py --previous-edition-directory /pfad/zur/bisherigen/ausgabe` frühere Fassungen und ihre Begleitdateien. Für die lokale Zenodo-Dateiliste ergänzt man beim Aufruf von `ops/prepare_zenodo.py` die Optionen `--portable-index`, `--record-files` und `--edition-snapshot` mit den jeweiligen Dateien. Das Werkzeug überprüft auch sämtliche Zeilen des Einzelindex anhand der tatsächlichen ZIP-Inhalte.
