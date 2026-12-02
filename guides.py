"""Bilingual research guides. The worked examples refer to numbered data edition 1."""
from html import escape
from pathlib import Path
import json
from urllib.parse import quote, urlencode

from catalogue import ORIGIN
from legal_notices import export_static as export_legal_notices, footer as legal_links

PAGES = {
    '': ('Forschung und Datenzugang', 'Research and data access'),
    'api-records': ('API: suchen, lesen und zitieren', 'API: finding, reading and citing records'),
    'api-relationships': ('API: Beziehungen und Quellen auswerten', 'API: working with relationships and sources'),
    'objects-and-media': ('Notenrollen und historische Scans', 'Piano rolls and historical scans'),
    'places-and-sources': ('Ortsdaten und Überlieferung', 'Places and source coverage'),
    'linked-data': ('Aussagen im Wissensgraphen prüfen', 'Tracing assertions in the knowledge graph'),
    'offline-data': ('Mit den Forschungsdaten lokal arbeiten', 'Working with the data offline'),
    'research-selections': ('Forschungsauswahlen prüfen und zitieren', 'Checking and citing research selections'),
    'digital-music-cultures': ('Instrumente und ihre Spuren', 'Instruments and Their Traces'),
}

INTRO = {
    '': ('Anleitungen für die Arbeit mit dem Leipziger Forschungsdatenbestand. Alle Beispiele beziehen sich auf Datenausgabe 1 vom 20. November 2026.',
         'Guides to the Leipzig research catalogue. All worked examples use data edition 1, issued on 20 November 2026.'),
    'api-records': ('Eine Person anhand ihrer Originalkennung finden und eine bestimmte Datenausgabe zitieren.',
                    'Identify a person by their original identifier and cite a specific data edition.'),
    'api-relationships': ('Ausbildungsbeziehungen untersuchen und vom einzelnen Eintrag zum Quellennachweis gelangen.',
                          'Investigate teaching relationships and follow an individual assertion to its source.'),
    'objects-and-media': ('An der Hupfeld-Notenrolle 9020 lassen sich drei Fragen trennen: Welches Objekt ist beschrieben? Welche Einträge sind verknüpft? Welche Bilddatei ist überliefert?',
                         'Hupfeld piano roll 9020 raises three questions. Which object does the catalogue describe? Which entries are linked? Which image files survive in the edition?'),
    'places-and-sources': ('Am Beispiel des Universitätsarchivs Leipzig untersuchen, wie ein Ort eine Institution belegt.',
                          'Use the Leipzig University Archives to trace how a place record attests to an institution.'),
    'linked-data': ('Einen Beleg im JSON-LD-Graphen finden und die Bedeutung einer Ontologiezuordnung prüfen.',
                    'Find a source in the JSON-LD graph and examine what an ontology mapping represents.'),
    'offline-data': ('Einen vollständigen Datensatz als JSON auslesen, die Überlieferung zuordnen und Dateien prüfen.',
                     'Read a complete record as JSON, identify its source and verify the files.'),
    'research-selections': ('Beispiele für kombinierte Filter zu Herstellung, Klassifikationen und technischen Angaben. Die Abfragen lassen sich in der Online-Oberfläche direkt aufrufen.',
                            'Worked examples show how to combine filters for manufacture, classifications, and technical details. Each query opens directly in the online interface.'),
    'digital-music-cultures': ('Eine Kinoorgel, zwei gelochte Pappplatten und die Namen einer Erhu. Eine Spurensuche im Leipziger Musikinstrumentenmuseum.',
                               'A cinema organ, two perforated discs and the names of an erhu. An essay on reading and listening to the Leipzig collection.'),
}

API = ORIGIN + '/version/1/api/v1/'

# These are the exact examples displayed on the guide pages and exercised by the guide tests.
SEARCH_CODE = '''import json
from urllib.parse import urlencode
from urllib.request import urlopen

api = "https://musixplora.modavis.org/version/1/api/v1/"
query = urlencode({"q": "Johann Heinrich Silbermann", "type": "Person", "limit": 3})
with urlopen(api + "entities?" + query, timeout=20) as response:
    hits = json.load(response)["items"]
for hit in hits:
    print(hit["id"], hit["label"])
'''
RECORD_CODE = '''curl -fsS 'https://musixplora.modavis.org/version/1/api/v1/entities/s4164' | python3 -m json.tool'''
RELATION_CODE = '''import json
from urllib.parse import urljoin
from urllib.request import urlopen

origin = "https://musixplora.modavis.org"
url = origin + "/version/1/api/v1/entities/s4164/relationships?limit=3"
while url:
    with urlopen(url, timeout=20) as response:
        page = json.load(response)
    for row in page["items"]:
        term = row.get("controlled_term", {})
        if term.get("id") == "/vocab/relationship-type/6":
            print(row["subject"]["id"], row["object"]["id"], row.get("source_role", ""))
    url = urljoin(origin, page["next"]) if page.get("next") else None
'''
MEDIA_CODE = '''import json
from urllib.request import urlopen

api = "https://musixplora.modavis.org/version/1/api/v1/entities/"
for key in ("5419020", "5429020"):
    with urlopen(api + key, timeout=20) as response:
        record = json.load(response)
    print(key, record["media_availability"]["file_in_release"])
'''
PLACE_CODE = '''import json
from urllib.request import urlopen

url = "https://musixplora.modavis.org/version/1/api/v1/entities/3000401/relationships"
with urlopen(url, timeout=20) as response:
    relation = json.load(response)["items"][0]
print(relation["subject"]["label"], relation["controlled_term"]["labels"]["de"],
      relation["object"]["label"], sep=" | ")
print(relation["evidence"][0])
'''
BASE_CODE = '''import gzip
import json

with gzip.open("catalogue.jsonl.gz", "rt", encoding="utf-8") as source:
    for line in source:
        record = json.loads(line)
        if record["profile"]["id"] == "s4164":
            print(record["profile"]["label"], len(record["relationships"]))
            break
'''
OFFLINE_CODE = '''import json
from zipfile import ZipFile

with ZipFile("records-0030.zip") as archive:
    with archive.open("records/1b/s4164.json") as source:
        record = json.load(source)
print(record["profile"]["label"], len(record["relationships"]))
'''


# Historic publication DOIs independently identified in the surviving project documentation.
HISTORIC_DOIS = {'r1297': '10.5281/zenodo.11600707', 'k0688': '10.5281/zenodo.11594734'}

# The online citation page and the script-free Portable guide use the same instructions.
CITATION_GUIDANCE = {
    'citation': (
        'Nennen Sie den Titel des Eintrags, die ursprüngliche musiXplora-Kennung, Nummer und Datum der Datenausgabe sowie den Link zu dieser Datenausgabe. Unter „Diesen Eintrag zitieren“ finden Sie die Zitierangabe und eine RIS-Datei für Literaturverwaltungsprogramme.',
        'Give the record title, original musiXplora identifier, edition number, issue date and edition-specific link. “Cite this record” provides the citation and a RIS file for reference managers.'),
    'annotations': (
        'Eine redaktionelle Anmerkung kann nach dem Ausgabedatum entstanden sein. Nennen Sie zusätzlich ihre Kennung, die angegebene Urheberschaft und ihr Datum. Für eine reproduzierbare Auswertung halten Sie auch den im Editionsmanifest ausgewiesenen Stand der Anmerkungen und die SHA-256-Prüfsumme der verwendeten Datei fest.',
        'An editorial annotation may postdate the catalogue edition. Cite its identifier, attributed author and date alongside the record. To reproduce an analysis, also record the annotation snapshot identified in the edition inventory and the SHA-256 checksum of the file used.'),
    'evidence': (
        'Über „Quellennachweis“ bei einem Namen, einer Datierung oder einer Beziehung gelangen Sie zur Herkunft der Angabe. Für den Leipziger Export nennt der Nachweis die Sammlung und die Zeile, gezählt ab null, sowie die Prüfsummen von Datei und Zeile. Für eine archivierte Ortsabfrage nennt er den Ort und das Abrufdatum. Zur historischen Einordnung können zusätzlich die dort genannte Literatur oder Archivalien erforderlich sein.',
        'Open the source reference beside a name, date or relationship to trace the assertion. For the Leipzig export the reference identifies the collection, the row (counted from zero), and checksums for the file and row. For an archived place response it identifies the place and retrieval date. Interpreting the historical claim may also require the cited literature or archival material.'),
}

def guidance(kind, lang):
    return CITATION_GUIDANCE[kind][lang == 'en']


ESSAY_KEY = 'digital-music-cultures'
ESSAY_SLUGS = {'de': 'instrumente-und-ihre-spuren', 'en': 'instruments-and-their-traces'}


def public_slug(lang, key):
    return ESSAY_SLUGS[lang] if key == ESSAY_KEY else key


def guide_key(slug):
    key = ESSAY_KEY if slug in ESSAY_SLUGS.values() else slug
    if key not in PAGES:
        raise KeyError(slug)
    return key


def guide_path(lang, key):
    slug = public_slug(lang, key)
    return '/guides' + ('/' + slug if slug else '')


def title(lang, slug=''):
    if lang not in ('en', 'de'):
        raise ValueError('Unknown guide language')
    return PAGES[slug][lang == 'en']


ORGAN_SAMPLES = ('tibia-clausa-8.opus', 'still-gedeckt-16.opus')
PROFILE_ASSETS = ('cultures.css', 'kinoorgel-recordings.json', *ORGAN_SAMPLES)


def organ_audio(guide, filename):
    if filename not in ORGAN_SAMPLES:
        raise ValueError('Unknown cinema organ sample')
    return ('../../' if guide.static else '/web/') + filename


class Guide:
    def __init__(self, lang, static, edition_number):
        self.lang = lang
        self.static = static
        self.edition_number = edition_number
        self.parts = []

    def t(self, de, en):
        return en if self.lang == 'en' else de

    def heading(self, de, en):
        self.parts.append('<h2>' + escape(self.t(de, en)) + '</h2>')

    def paragraph(self, de, en):
        self.parts.append('<p>' + escape(self.t(de, en)) + '</p>')

    def code(self, snippet):
        self.parts.append('<pre><code>' + escape(snippet.strip()) + '</code></pre>')

    def steps(self, *steps):
        self.parts.append('<ol>' + ''.join('<li>' + escape(self.t(*step)) + '</li>' for step in steps) + '</ol>')

    def address(self, kind, key):
        if kind == 'guide':
            if key not in PAGES:
                raise KeyError(key)
            if self.static:
                return (public_slug(self.lang, key) or 'index') + '.html'
            return '/' + self.lang + guide_path(self.lang, key)
        if kind == 'place-collection':
            if self.static and self.edition_number == 1:
                return '../../place-snapshot.zip'
            return (ORIGIN if self.static else '') + '/version/1/' + self.lang + '/place-snapshot'
        if kind == 'external':
            return key
        if kind == 'api':
            return (ORIGIN if self.static else '') + '/version/1/api/v1/' + key
        if self.static:
            # The root register can resolve a previous edition in a separate static project.
            root = '../../' if self.edition_number == 1 else '../../../../'
            query = {'lang': self.lang}
            if self.edition_number != 1:
                query['edition'] = 1
            if kind in ('entity', 'evidence'):
                query['id' if kind == 'entity' else 'evidence'] = key
                return root + 'record.html?' + urlencode(query)
            if kind in ('edition', 'citation'):
                query['view'] = 'edition'
                if kind == 'citation' and self.edition_number == 1:
                    return '../../citation-' + self.lang + '.html#citation'
                return root + 'index.html?' + urlencode(query) + ('#downloads' if kind == 'edition' else '#citation')
        if kind == 'entity':
            return '/version/1/' + self.lang + '/id/' + quote(key, safe='')
        if kind == 'evidence':
            return '/version/1/' + self.lang + '/evidence/' + quote(key, safe='')
        if kind in ('edition', 'citation'):
            return '/version/1/' + self.lang + ('/downloads' if kind == 'edition' else '/citation')
        raise KeyError(kind)

    def anchor(self, kind, key, text):
        return '<a href="' + escape(self.address(kind, key), quote=True) + '">' + escape(text) + '</a>'

    def references(self, *items):
        links = []
        for kind, key, de, en in items:
            text = self.t(de, en)
            if self.static and kind == 'api':
                text += self.t(' (Online-API)', ' (online API)')
            links.append('<li>' + self.anchor(kind, key, text) + '</li>')
        self.parts.append('<ul>' + ''.join(links) + '</ul>')


def index(g):
    for section, slugs in [
        (('API und Datenformate', 'API and data formats'), ('api-records', 'api-relationships', 'linked-data', 'offline-data')),
        (('Fallstudien', 'Case studies'), ('research-selections', 'objects-and-media', 'places-and-sources', 'digital-music-cultures')),
    ]:
        g.heading(*section)
        g.parts.append('<dl>')
        for slug in slugs:
            name = g.anchor('guide', slug, title(g.lang, slug))
            g.parts.append('<dt>' + name + '</dt><dd>' + escape(g.t(*INTRO[slug])) + '</dd>')
        g.parts.append('</dl>')


def records(g):
    g.heading('Die Suche eingrenzen', 'Narrow the search')
    g.paragraph('Die Abfrage sucht nach Johann Heinrich Silbermann und beschränkt die Treffer auf Personeneinträge. Mit der Originalkennung lässt sich derselbe Eintrag auch dann wiederfinden, wenn mehrere Personen denselben Namen tragen. Das Beispiel benötigt Python 3.',
                'The query searches for Johann Heinrich Silbermann and restricts the results to person records. The original identifier distinguishes people who share a name. This example runs with Python 3.')
    g.code(SEARCH_CODE)
    g.paragraph('Datenausgabe 1 liefert „s4164 Johann Heinrich Silbermann“.',
                'Edition 1 returns “s4164 Johann Heinrich Silbermann”.')
    g.heading('Einen Eintrag herunterladen', 'Retrieve an individual record')
    g.code(RECORD_CODE)
    g.paragraph('Im JSON stehen unter id die originale Kennung und unter label die Ansetzungsform. record_status gibt an, wie der Eintrag überliefert ist. Bei Johann Heinrich Silbermann steht dort master. links enthält die Adressen der Beziehungen, Kennungen, Katalogangaben und Quellennachweise. Groß- und Kleinschreibung sowie Leerzeichen können Bestandteil einer Kennung sein. In einer URL wird ein Leerzeichen im Pfad als %20 geschrieben.',
                'In the JSON, id is the original identifier and label is the catalogue heading. The record_status field describes how the entry survives. Johann Heinrich Silbermann has status master. The links object gives the addresses of the relationships, identifiers, statements and source references. Case and spaces can be significant in an original identifier. Encode a space in a URL path as %20.')
    g.heading('Den Forschungsstand zitierbar machen', 'Cite the edition used')
    g.paragraph('Geben Sie Eintragstitel, Originalkennung, Nummer und Datum der Datenausgabe sowie die Adresse unter links.citation an. Unter „Diesen Eintrag zitieren“ steht die vollständige Angabe auch im RIS-Format bereit. Für eine Auswertung halten Sie zusätzlich Suchparameter und Auswahlkriterien fest.',
                'Include the record title, original identifier, edition number and date, and the address in links.citation. “Cite this record” also provides a RIS file. For an analysis, document the query parameters and your selection criteria.')
    g.references(('entity', 's4164', 'Personeneintrag Johann Heinrich Silbermann', 'Person record for Johann Heinrich Silbermann'),
                 ('citation', '', 'Zitierweise der Datenausgabe', 'Citing the edition'),
                 ('external', ORIGIN + '/openapi.json', 'OpenAPI-Beschreibung des Onlinedienstes', 'OpenAPI description of the online service'))


def relationships(g):
    g.heading('Wer steht mit wem in Beziehung?', 'Who is linked to whom?')
    g.paragraph('Zu Johann Heinrich Silbermann sind neun Beziehungen verzeichnet. Eine davon führt zu Georg Markus Stein (s3186), den die Quelle in der Schülerrolle nennt. Lesen Sie bei jeder Beziehung beide Endpunkte, die angegebene Rolle und den Beleg zusammen.',
                'Johann Heinrich Silbermann has nine recorded relationships. One links to Georg Markus Stein (s3186), whom the source names as a pupil. Read the two endpoints, the recorded role and the source reference together.')
    g.heading('Alle Ergebnisseiten auswerten', 'Read all result pages')
    g.paragraph('Das folgende Python-Beispiel folgt next bis zur letzten Seite. Der Filter verwendet die dauerhafte Vokabularkennung der Beziehungsart „Ausbildung“. Jede ausgegebene Zeile nennt die beiden Kennungen in der überlieferten Richtung und die Rollenbezeichnung der Quelle.',
                'The Python example follows next to the last page. It filters by the vocabulary identifier for training. Each output row gives the two original identifiers in source order and the recorded role, where present.')
    g.code(RELATION_CODE)
    g.heading('Was lässt sich belegen?', 'What does the reference establish?')
    g.paragraph('evidence enthält die Adressen der herangezogenen Nachweise. Eine Zeilenangabe bezeichnet die Position im erhaltenen Export. Über die Prüfsummen lässt sich feststellen, welche Datei und welche Fassung der Zeile vorlagen. Für die historische Bewertung eines Ausbildungsverhältnisses sind die vom Katalog genannten Quellen und weitere Zeugnisse heranzuziehen.',
                'The evidence array links to the references behind each assertion. A row number locates a statement within the surviving export. The checksums identify the source file and the version of that row. Assessing a historical teaching relationship requires examining the sources cited in the catalogue and any further testimony.')
    g.references(('entity', 's4164', 'Johann Heinrich Silbermann', 'Johann Heinrich Silbermann'), ('entity', 's3186', 'Georg Markus Stein', 'Georg Markus Stein'),
                 ('evidence', '6a65fa28ae977afe23c1c322-19527', 'Quellzeile zur Beziehung Silbermann–Stein', 'Source row for the Silbermann–Stein relationship'),
                 ('api', 'entities/s4164/relationships?limit=3', 'Die ersten drei Beziehungen als JSON', 'First three relationships as JSON'))


def media(g):
    g.heading('Vorderseite und Rückseite vergleichen', 'Compare the front and reverse')
    g.paragraph('Die Notenrolle trägt die Kennung 4039020. Die beiden Ressourceneinträge 5419020 und 5429020 führen den Titel „MIMUL Vorspann 4039020“. In ihren Titelangaben werden Scans der Vorder- beziehungsweise Rückseite genannt.',
                'The piano roll has ID 4039020. Resource records 5419020 and 5429020 both carry the title “MIMUL Vorspann 4039020”. Their title statements describe scans of the front and reverse respectively.')
    g.steps(('Beim Eintrag 5419020 ist eine direkte Beziehung zur Notenrolle verzeichnet. Die Art der Beziehung bleibt im Export unbestimmt.',
             'Record 5419020 has a direct link to the piano roll. The source leaves the relationship type unspecified.'),
            ('Der Eintrag 5429020 nennt die Kennung der Rolle im Titel. Seine sieben Beziehungen führen zu anderen Katalogeinträgen, darunter gemeinsam verzeichnete Dokumentations- und Digitalisierungsvorgänge. Diese Übereinstimmungen sind Anhaltspunkte für die Zuordnung.',
             'Record 5429020 names the roll in its title. Its seven relationships lead to other records, including documentation and digitisation events shared with the roll. These agreements provide grounds for an attribution.'))
    g.heading('Zugang zu den Bilddateien prüfen', 'Check whether the images are available')
    g.code(MEDIA_CODE)
    g.paragraph('Beide Abfragen liefern False. Die Datenausgabe überliefert die Beschreibungen. Wer die Scans abdrucken oder ausstellen möchte, muss die Dateien, Urheberschaft und Nutzungsrechte gesondert klären.',
                'Both queries print False. The edition preserves the descriptions. Anyone wishing to reproduce or exhibit the scans must separately establish where the files are held, who made them and what uses are permitted.')
    g.references(('entity', '4039020', 'Hupfeld-Notenrolle 9020', 'Hupfeld piano roll 9020'),
                 ('entity', '5419020', 'Ressourceneintrag zur Vorderseite', 'Resource record for the front'),
                 ('entity', '5429020', 'Ressourceneintrag zur Rückseite', 'Resource record for the reverse'),
                 ('api', 'entities/5429020/relationships', 'Die sieben Beziehungen der Rückseite', 'Seven relationships recorded for the reverse'))


GRAPH_QUERY = """PREFIX mxp:   <https://musixplora.modavis.org/schema/>
PREFIX omaro: <https://w3id.org/modavis/omaro#>
PREFIX dct:   <http://purl.org/dc/terms/>
SELECT DISTINCT ?row WHERE {
  ?link a mxp:Relationship ;
        mxp:subject <https://musixplora.modavis.org/id/5419020> ;
        mxp:object <https://musixplora.modavis.org/id/4039020> ;
        omaro:hasEvidence/dct:source ?row .
}"""


def linked_data(g):
    g.heading('Austauschgraph zur Notenrolle', 'Piano roll exchange graph')
    g.paragraph('Der openMusiXplora-Austauschgraph verwendet Begriffe des MODAVIS Ontology Network (MODAVIS-ON) und von OMARO. Er bildet die belegte Beziehung zwischen Notenrolle und Scan ab und hält den Quellennachweis fest.',
                'The openMusiXplora exchange graph uses terms from the MODAVIS Ontology Network (MODAVIS-ON) and OMARO. It represents the documented relationship between the piano roll and the scan, with a reference to the source.')
    if g.static:
        g.paragraph('Portable enthält RDF-Dateien für ausgewählte Einträge. Führen Sie die Befehle im Verzeichnis der entpackten Datenausgabe aus, in dem index.json liegt. Der erste Befehl erzeugt den Austauschgraphen für die nachfolgende Abfrage, der zweite die Abbildung in CIDOC CRM. Beide Befehle lassen sich mit jeder Originalkennung der Datenausgabe ausführen.',
                    'Portable bundles RDF files for selected records. Run the commands in the extracted data edition directory containing index.json. The first command generates the exchange graph for the query below. The second generates the CIDOC CRM mapping. Either command accepts any original identifier in the edition.')
        g.code('python3 graph-export.pyz . modon 4039020 > roll.jsonld\n'
               'python3 graph-export.pyz . cidoc-crm 4039020 > roll.ttl')
        if g.edition_number == 1:
            g.parts.append('<p><a href="../../samples/4039020.profile.jsonld">' + g.t('Austauschgraph zur Notenrolle (JSON-LD)', 'Piano roll exchange graph (JSON-LD)') + '</a></p>')
    else:
        g.paragraph('Laden Sie den Austauschgraphen zur Hupfeld-Notenrolle als eine Datei herunter. Er enthält alle Aussagen zu diesem Eintrag, die das Austauschprofil abbildet. Für den seitenweisen Abruf siehe die API-Dokumentation.',
                    'Download the Hupfeld piano roll exchange graph as a single file. It contains all assertions about the record that the exchange profile maps. The API documentation describes paginated retrieval.')
        g.code("curl -fsS 'https://musixplora.modavis.org/version/1/data/modon/4039020.jsonld' -o roll.jsonld")
        doc_path = '/en/documentation/api' if g.lang == 'en' else '/de/dokumentation/api'
        g.references(('external', '/version/1' + doc_path, 'API-Dokumentation', 'API documentation'))
    g.heading('Den Quellennachweis abfragen', 'Query the source reference')
    g.paragraph('Öffnen Sie die JSON-LD-Datei in einer RDF-Anwendung mit SPARQL-Unterstützung. Die Abfrage sucht genau die überlieferte Verbindung zwischen dem Eintrag zur Vorderseite und der Notenrolle. Der Pfad über hasEvidence und source führt zur referenzierten Exportzeile.',
                'Load the JSON-LD file in an RDF tool that supports SPARQL. The query selects the documented link from the front scan record to the roll. The path through hasEvidence and source retrieves the referenced export row.')
    g.code(GRAPH_QUERY)
    g.paragraph('Das Ergebnis verweist auf die Quellzeile mit der Kennung d80b9317f24bf9aa08f50d60-138216. Die Verbindung ist im Leipziger Export belegt. Eine genauere Bestimmung der Beziehungsart bleibt offen. Entsprechend kennzeichnet OMARO im Austauschprofil etwa die Herkunft einer Vokabularbezeichnung. Eine instrumentenkundliche Klassifikation nach Hornbostel–Sachs erfordert einen eigenen Beleg.',
                'The result identifies source row d80b9317f24bf9aa08f50d60-138216. The Leipzig export documents the connection and leaves its precise type unspecified. The profile likewise uses OMARO to identify the provenance of a vocabulary label. A Hornbostel–Sachs instrument classification requires its own evidence.')
    g.references(('evidence', 'd80b9317f24bf9aa08f50d60-138216', 'Quellzeile zur Verknüpfung', 'Source row for the link'),
                 ('external', 'https://github.com/modavis-project/modavis-ontology-network/releases/tag/0.1.0', 'MODAVIS Ontology Network 0.1.0', 'MODAVIS Ontology Network 0.1.0'),
                 ('external', 'https://github.com/modavis-project/omaro/releases/tag/v0.1.0', 'OMARO 0.1.0', 'OMARO 0.1.0'))
    profile_url = '../../ontology-profile.json' if g.static else '/api/v1/ontology-profile/1.0.0'
    profile_label = g.t('Beschreibung des Austauschprofils (JSON)', 'Exchange profile description (JSON)')
    g.parts.append('<p><a href="' + profile_url + '">' + profile_label + '</a></p>')


def places(g):
    g.heading('Zwei Überlieferungszusammenhänge', 'Two sources for place information')
    g.paragraph('Der erhaltene Datenexport und der Abruf von 24 Ortseinträgen am 13. Juli 2026 bilden unterschiedliche Quellen. Die Kennung 3000401 für das Universitätsarchiv Leipzig ist in der späteren Ortsabfrage belegt. Ihr Status snapshot_reference bezeichnet diese Überlieferungsform. Der Katalog führt den Eintrag unter der allgemeinen Klasse Entity.',
                'The surviving export and the retrieval of 24 place records on 13 July 2026 are distinct sources. ID 3000401 for the Leipzig University Archives is attested in the later place retrieval. Its status snapshot_reference identifies this form of attestation. The catalogue assigns it the generic class Entity.')
    g.references(('place-collection', '', 'Quellensammlung vom 13. Juli 2026' + (' (ZIP, 24 Ortsabfragen)' if g.static and g.edition_number == 1 else ''), 'Source collection of 13 July 2026' + (' (ZIP, 24 place responses)' if g.static and g.edition_number == 1 else '')))
    g.heading('Die Ortszuordnung nachvollziehen', 'Trace the location assertion')
    g.code(PLACE_CODE)
    g.paragraph('Die erste Zeile lautet „Universitätsarchiv Leipzig | Standort | Leipzig“. Die zweite führt zur archivierten Antwort für den Ort 1002679. Dort enthält die Gruppe „Standort“ 167 Einträge. Weitere Gruppen haben andere Rollen. Für eine Karte legen Sie vorab fest, welche Rolle zählen soll, und halten mehrfach vorkommende Kennungen fest.',
                'The first line reads “Universitätsarchiv Leipzig | Standort | Leipzig”. The second points to the preserved response for place 1002679. Its location group contains 167 entries. Other groups express different roles. For a map, define which role you will count and keep track of identifiers that occur more than once.')
    g.paragraph('Das Abrufdatum belegt den Zustand der Ortsabfrage. Eine Datierung des historischen Standortes erfordert einen eigenen Nachweis. Aus den 24 erhaltenen Antworten lassen sich keine Häufigkeiten für alle Orte des Leipziger Katalogs ableiten.',
                'The retrieval date documents the state of the place service. Dating a historical location requires separate evidence. The 24 surviving responses do not establish how often a role occurs across all places in the Leipzig catalogue.')
    g.references(('entity', '3000401', 'Universitätsarchiv Leipzig', 'Leipzig University Archives'),
                 ('entity', '1002679', 'Ortseintrag Leipzig', 'Leipzig place record'),
                 ('api', 'place-snapshot/places/1002679', 'Ortsabfrage mit Beleggruppen und Prüfsumme', 'Place response with role groups and checksum'))


def offline(g):
    g.heading('Die passende Datei wählen', 'Choose a distribution')
    g.paragraph('Für tabellarische Auswertungen enthält catalogue-csv.zip Tabellen des Basiskatalogs. catalogue.jsonl.gz enthält dessen Datensätze im Format JSON Lines. Die Ortsabfrage vom Juli ist als eigener Download beschrieben. Vermerken Sie bei einer Auswertung, welche Bestandteile der Datenausgabe Sie kombiniert haben.',
                'For tabular analysis, catalogue-csv.zip contains tables from the base catalogue. catalogue.jsonl.gz supplies its records in JSON Lines format. The July place retrieval has its own download. Document which components of the edition you combined for an analysis.')
    g.heading('Einen Datensatz im Basisexport auswählen', 'Select a record from the base export')
    g.paragraph('Laden Sie catalogue.jsonl.gz von der Downloadseite des Onlinekatalogs herunter. Legen Sie die Datei im Arbeitsverzeichnis ab. Das Beispiel liest den Export zeilenweise bis zur Kennung s4164.',
                'Download catalogue.jsonl.gz from the online catalogue’s downloads page. Place it in your working directory. This example reads the export one line at a time until it reaches ID s4164.')
    g.code(BASE_CODE)
    g.paragraph('Das Programm gibt „Johann Heinrich Silbermann 9“ aus. Für dieselbe Abfrage in openMusiXplora Portable genügt eines der ZIP-Archive.',
                'The program prints “Johann Heinrich Silbermann 9”. In openMusiXplora Portable the same query needs only one of the ZIP archives.')
    g.heading('Eine einzelne JSON-Datei aus dem Archiv lesen', 'Read one JSON file from an archive')
    g.paragraph('openMusiXplora Portable enthält 31 ZIP-Dateien mit einzelnen JSON-Datensätzen. Im Eintrag zu Johann Heinrich Silbermann nennt der Abschnitt „JSON-Datei im Archiv der Datenausgabe“ den Archivnamen und den genauen Pfad. Laden Sie records-0030.zip herunter und führen Sie das Python-Beispiel im selben Verzeichnis aus.',
                'openMusiXplora Portable contains 31 ZIP files with individually named JSON records. In Johann Heinrich Silbermann’s record, “JSON file in the edition archive” gives the archive name and exact member path. Download records-0030.zip and run the Python example in the same directory.')
    g.code(OFFLINE_CODE)
    g.paragraph('Die Ausgabe lautet „Johann Heinrich Silbermann 9“. profile enthält die Kurzbeschreibung. relationships enthält die vollständige Liste der Beziehungen. Die Online-API liefert diese Liste in mehreren Ergebnisseiten.',
                'The result is “Johann Heinrich Silbermann 9”. The profile field contains the record summary and relationships contains the complete relationship list. The online API returns that list in pages.')
    g.heading('Im vollständigen Portable-Verzeichnis nachschlagen', 'Look up a record in the full Portable edition')
    g.paragraph('Öffnen Sie das heruntergeladene Verzeichnis der Datenausgabe, in dem index.json, die beiden Python-Leseprogramme und der Ordner blocks liegen. Dieser Befehl gibt den vollständigen Datensatz aus. Das Leseprogramm prüft den gelesenen Datenblock anhand der im Index gespeicherten Prüfsumme.',
                'In the downloaded edition, open the directory containing index.json, both Python readers and the blocks folder. This command prints the complete record. The reader verifies the selected block against the checksum in the index.')
    g.code('python3 static_editions_reader.py . s4164')
    g.heading('Den Dateistand festhalten', 'Verify the version used')
    g.paragraph('Vergleichen Sie die SHA-256-Prüfsumme der heruntergeladenen Datei mit derjenigen im Dateiverzeichnis derselben Datenausgabe. Geben Sie in einer Publikation Datenausgabe, Dateinamen und Prüfsumme an. Kennzeichnen Sie eigene Normalisierungen oder ergänzte Zuordnungen in der abgeleiteten Tabelle.',
                'Compare the downloaded file’s SHA-256 checksum with the inventory for the same edition. Report the edition, filename and checksum in a publication. In a derived table, identify any normalisation or attributions you added.')
    g.references(('edition', '', 'Datenausgabe und Downloads', 'Data edition and downloads'), ('entity', 's4164', 'Datensatz zu Johann Heinrich Silbermann', 'Johann Heinrich Silbermann’s record'))
    if g.static and g.edition_number == 1:
        g.parts.append('<p><a href="../../native/index.html">' + g.t('Dateiverzeichnis der 31 ZIP-Archive', 'Inventory of the 31 ZIP files') + '</a></p>')


def cultures(g):
    """A bilingual collection essay with listening examples and links to the underlying sources."""
    t = g.t
    written = g.parts.append
    person = g.anchor('entity', 'u0183', 'Dominik Ukolov')
    written('<article class="guide research-guide culture-profile"><header class="profile-intro">')
    written('<h1>' + escape(title(g.lang, 'digital-music-cultures')) + '</h1>')
    written('<p class="profile-author">' + t('Von ', 'By ') + person + '</p>')
    written('<p class="profile-lead">' + escape(t(
        'Auf einer gelochten Pappplatte steht der Name eines Walzers. Ob die zugehörige Datei auch diesen Walzer enthält, ist eine andere Frage. In der Leipziger Musikinstrumentensammlung lohnt es sich, genau hinzuhören und hinzusehen. Schon ein einzelner Orgelton oder ein Name im Inventar kann eine Geschichte erzählen.',
        'A perforated cardboard disc bears the name of a waltz. Whether the digital file linked to it holds that same waltz is another question. The Leipzig instrument collection rewards listening as much as looking. A single organ note or a name in an inventory can carry a history of its own.')) + '</p>')
    topics = [('kinoorgel', 'Die Kinoorgel', 'The cinema organ'), ('platten', 'Die Pappplatten', 'The discs'),
              ('erhu', 'Die Erhu', 'The erhu'), ('werkstatt', 'Für die Vitrine', 'For the display case')]
    written('<nav class="profile-nav" aria-label="' + t('In diesem Beitrag', 'In this essay') + '">' +
            ''.join('<a href="#' + fragment + '">' + escape(t(de, en)) + '</a>' for fragment, de, en in topics) + '</nav></header>')

    def section(fragment, de, en):
        written('<section class="profile-section" aria-labelledby="' + fragment + '"><h2 id="' + fragment + '">' + escape(t(de, en)) + '</h2>')

    section('kinoorgel', 'Eine Taste, zwei Tonhöhen', 'One key, two pitches')
    g.paragraph(
        'Hören Sie die beiden Aufnahmen der Leipziger Kinoorgel nacheinander an. In beiden Fällen wird die Taste für das eingestrichene c gedrückt. Beim Wechsel vom Achtfuß- zum Sechzehnfußregister sinkt der Ton um eine Oktave. Wer den Klang am historischen Spieltisch oder an seinem digitalen Modell nachvollziehen möchte, muss also auch die Registerstellung kennen.',
        'Listen to the two recordings of the Leipzig cinema organ in turn. The key is middle C both times. Changing from the eight-foot to the sixteen-foot stop lowers the pitch by an octave. To reconstruct what a listener heard, whether at the instrument or through its digital model, one detail matters. Which stop was drawn?')
    written('<figure class="source-pair organ-console"><figcaption>' +
            t('Hörvergleich an der Leipziger Kinoorgel', 'Listen to the Leipzig cinema organ') +
            '</figcaption><div class="source-grid">')
    for stop, filename, de, en in [
        ('Tibia clausa 8′', 'tibia-clausa-8.opus',
         'Zu hören ist das eingestrichene c (MIDI 60).',
         'Middle C sounds at its original pitch (MIDI 60).'),
        ('Still gedeckt 16′', 'still-gedeckt-16.opus',
         'Dieselbe Taste lässt das kleine c erklingen, eine Oktave tiefer (MIDI 48).',
         'The same key produces the C an octave lower (MIDI 48).'),
    ]:
        url = escape(organ_audio(g, filename), quote=True)
        label = escape(t('Kinoorgel, Taste 60, Register ', 'Cinema organ, key 60, stop ') + stop, quote=True)
        written('<div class="source-entry"><small>' + t('Gespielte Taste · c′ (MIDI 60)', 'Key pressed · middle C (MIDI 60)') +
                '</small><strong lang="de">' + stop + '</strong><p>' + t(de, en) +
                '</p><audio controls preload="metadata" aria-label="' + label + '" src="' + url + '"></audio>' +
                '<a href="' + url + '" download>' + t('Aufnahme herunterladen', 'Download recording') +
                ' · Opus, 8 s</a></div>')
    written('</div></figure>')
    audio_release = g.anchor('external', 'https://doi.org/10.5281/zenodo.22147176', t('Tonaufnahmen', 'Recordings'))
    licence = g.anchor('external', 'https://creativecommons.org/licenses/by-sa/4.0/', 'CC BY-SA 4.0')
    written('<p class="profile-credit">' + t(
        'Aufgenommen und produziert von Dominik Ukolov am Musikinstrumentenmuseum der Universität Leipzig (TASTEN/DISKOS). Die beiden unveränderten Aufnahmen sind den Registern im Klangmodell zugeordnet.',
        'Recorded and produced by Dominik Ukolov at the Museum of Musical Instruments, Leipzig University (TASTEN/DISKOS). The two unmodified recordings are the ones assigned to these stops in the digital model.') +
        ' ' + audio_release + ' · ' + licence + ' · <a href="' +
        ('../../' if g.static else '/web/') + 'kinoorgel-recordings.json">' +
        t('Nachweis der beiden Aufnahmen (JSON)', 'Sources for both recordings (JSON)') + '</a></p>')
    g.paragraph(
        'Das digitale Klangmodell der Kinoorgel, ein Virtual Acoustic Object, hält fest, welche Aufnahme zu welcher Taste und welchem Register gehört. Bei einer Vorführung mit Drumcomputer und Pads kommen die Spielimpulse von einem anderen Gerät. Welche Pfeife anspricht, hängt weiterhin vom Register ab.',
        'The organ’s digital sound model, a Virtual Acoustic Object, records which sample belongs to each key and stop. When the organ is triggered by a drum machine and pads, a different device supplies the pulses. The choice of stop still determines which pipe responds.')
    g.references(('entity', '4013925', 'Die Kinoorgel im Leipziger Katalog', 'The cinema organ in the Leipzig catalogue'),
                 ('entity', '5001223', 'Zur Digitalisierung der Leipziger Kinoorgel (2020)', 'Study of the digitisation of the Leipzig cinema organ (2020)'),
                 ('external', 'https://doi.org/10.5281/zenodo.22658924', 'Register und Tonzuordnungen im Forschungsdatensatz', 'Stops and sounding pitches in the research dataset'),
                 ('external', 'https://fdhl.info/Veranstaltung/2-donnerstag-um-3-kinoorgel-musikinstrumentenmuseum-leipzig/', 'Zur Vorführung mit Drumcomputer und Pads', 'Museum event on playing the organ with a drum machine and pads'))
    written('</section>')

    section('platten', 'Was steht auf der Platte?', 'What does the disc say?')
    g.paragraph(
        'Zwei gelochte Pappplatten in Leipzig tragen den Titel „An der schönen blauen Donau“. Die eine ist für ein Spielwerk der Marke Ariston eingerichtet, die andere für ein Modell der Marke Orpheus. Zur Orpheus-Platte gibt es einen MIDI-Eintrag. Dessen Titel weicht von der Aufschrift ab.',
        'Two perforated cardboard discs in Leipzig bear the title “An der schönen blauen Donau” (The Blue Danube). One was made for an Ariston player, the other for an Orpheus. The catalogue links the Orpheus disc to a MIDI record. Its title sits uneasily alongside the inscription on the disc.')
    written('<figure class="source-pair"><figcaption>' + t('Die Orpheus-Platte in zwei Quellen', 'The Orpheus disc in two sources') + '</figcaption><div class="source-grid">')
    for label, value, ident in [
        (t('Aufschrift der Pappplatte', 'Inscription on the disc'), 'An der schönen blauen Donau', '4020187'),
        (t('Titel im MIDI-Eintrag', 'Title in the MIDI record'), 'Der erste Liebestraum', '5505107'),
    ]:
        written('<div class="source-entry"><small>' + label + '</small><strong lang="de">' + value + '</strong>' +
                g.anchor('entity', ident, t('Katalogeintrag ', 'Catalogue record ') + ident) + '</div>')
    written('</div></figure><details class="source-reading"><summary>' + t('Was belegt der Verweis?', 'What does the link establish?') + '</summary>')
    g.paragraph(
        'Der MIDI-Eintrag nennt die Kennung der Orpheus-Platte. Er beschreibt auch das Verfahren, mit dem die Lochung über einen mechanischen Vorsetzer an einem MIDI-Keyboard abgetastet wurde. Der Verweis ist also belegt. Ob die gespeicherte Notenfolge zum Donauwalzer gehört, müsste ein Vergleich mit der Lochung zeigen.',
        'The MIDI record gives the identifier of the Orpheus disc. It also describes reading the perforations with a mechanical attachment fitted to a MIDI keyboard. That establishes the catalogue link. To find out whether the file contains the waltz, one would need to compare its sequence of notes with the pattern of holes.')
    g.references(('evidence', '479143819378992b71440e12-9306', 'Quellenzeile zur Aufschrift', 'Source row for the inscription'),
                 ('evidence', '00e909f6e4b010e0fdee2f0f-177454', 'Quellenzeile zum MIDI-Titel', 'Source row for the MIDI title'),
                 ('evidence', 'd80b9317f24bf9aa08f50d60-152242', 'Quellenzeile zum Verweis zwischen beiden Einträgen', 'Source row connecting the two records'))
    written('</details>')
    g.paragraph(
        'Bei der Ariston-Platte vermerkt der Katalog einen kleinen Riss. Das kann musikalisch folgenreich sein. Reißt der Steg zwischen zwei aufeinanderfolgenden Löchern derselben Spur, können zwei kurze Töne zu einem langen verschmelzen. In der Leipziger DISKOS-Studie blieben solche Schäden bei der Übertragung in MIDI erhalten. Im spielbaren Modell des Ariston lässt sich das Gehäuse durchsichtig machen. So kann man sehen, wie die Mechanik auf die abgetasteten Löcher reagiert.',
        'The catalogue notes a small crack in the Ariston disc. Damage can have a musical consequence. If the strip between two successive holes in the same track tears, two short notes can run together into one long note. The Leipzig DISKOS study retained such damage when converting perforations to MIDI. In the playable Ariston model, visitors can make the casing transparent and watch the mechanism respond to the perforations.')
    g.references(('entity', '4020103', 'Ariston-Platte mit dem Donauwalzer und Vermerk zum Riss', 'Ariston disc with the Blue Danube and the note about the crack'),
                 ('external', 'https://pure.kb.dk/ws/portalfiles/portal/119112815/Proceedings.pdf#page=120',
                  'Zur Rekonstruktion des Ariston. Studie von Dominik Ukolov, David Fuhry, Franziska Bühl und Germán Camilo Salazar Lozada (2025, S. 120–124)',
                  'Reconstructing the Ariston. Study by Dominik Ukolov, David Fuhry, Franziska Bühl and Germán Camilo Salazar Lozada (2025, pp. 120–124)'))
    written('</section>')

    section('erhu', 'Drei Namen für eine Erhu', 'Three names for an erhu')
    g.paragraph(
        'Der Leipziger Eintrag mit der Inventarnummer 2377 führt „Erhu“, „Erh-hsien“ und „Streichlaute“ nebeneinander auf. Wer nur die letzte Bezeichnung liest, erfährt etwas über die Spielweise. Wer nach „Erhu“ sucht, findet im internationalen Instrumentenvokabular MIMO unter anderem die chinesische Bezeichnung 二胡.',
        'The Leipzig record for inventory number 2377 lists “Erhu”, “Erh-hsien” and “Streichlaute” side by side. The last term, literally “bowed lute”, tells the reader something about how the instrument is played. Looking up “erhu” in the international MIMO instrument vocabulary also brings up the Chinese name 二胡.')
    g.paragraph(
        'Im Vokabular von OMARO lässt sich nachsehen, aus welcher Quelle eine Benennung stammt und ob sie fachlich geprüft wurde. 二胡 ist dort als Angabe aus MIMO ausgewiesen. Welche Bezeichnung eine Musikerin beim Stimmen, Unterrichten oder Auftreten verwendet, wäre eine Frage an sie selbst. Mit ihrem Einverständnis könnte diese Antwort neben der des Museums stehen, in ihrer Sprache und mit eigener Quellenangabe.',
        'OMARO records the source of a term and whether it has been reviewed. Here 二胡 is attributed to MIMO. Which name a musician uses while tuning, teaching or performing is a question for the player. With their agreement, that answer could sit alongside the museum’s description, in the language in which it was given and with its own attribution.')
    concept = 'https://modavis-project.github.io/omaro/?' + urlencode({'lang': g.lang, 'concept': 'http://www.mimo-db.eu/InstrumentsKeywords/3134'})
    g.references(('entity', '4012377', 'Die drei Titel im Leipziger Objekteintrag', 'The three titles in the Leipzig object record'),
                 ('external', concept, 'Den mehrsprachigen Begriff in OMARO vergleichen', 'Compare the multilingual term in OMARO'),
                 ('evidence', '7f229c77d4655c38fd3e751f-2373', 'Leipziger Beleg für die Klassifikation „Musikinstrument“', 'Leipzig source for the classification “Musikinstrument”'),
                 ('api', 'entities/4012377/ontology?limit=1', 'Dieselbe Klassifikation im Wissensgraphen (JSON-LD)', 'The same classification in the knowledge graph (JSON-LD)'),
                 ('external', 'https://github.com/modavis-project/omaro/blob/v0.1.0/MULTIPERSPECTIVITY.md', 'Wie OMARO unterschiedliche Benennungen dokumentiert', 'How OMARO documents alternative names'))
    written('</section>')
    # Old reading-list links point to this section of the essay.
    written('<span id="oldenburg" aria-hidden="true"></span>')
    section('werkstatt', 'Ein Text für die Vitrine', 'A label for the display case')
    g.paragraph(
        'Stellen Sie sich vor, die Orpheus-Platte läge vor Ihnen in einer Vitrine. Für die Beschriftung haben Sie vierzig Wörter. Welchen Titel setzen Sie an die erste Stelle? Wie machen Sie den zweiten Titel verständlich, ohne schon über die Musik in der Datei zu urteilen?',
        'Imagine the Orpheus disc in a display case. You have forty words for its label. Which title would you put first? How would you explain the second title while leaving open the question of what the file actually plays?')
    written('<details class="source-reading"><summary>' + t('Eine mögliche Beschriftung', 'One possible label') + '</summary>')
    g.paragraph(
        '„An der schönen blauen Donau“ steht auf dieser gelochten Pappplatte für ein Orpheus-Spielwerk. Im verknüpften MIDI-Eintrag steht „Der erste Liebestraum“. Wie die unterschiedlichen Titel zustande kamen, bleibt offen.',
        'This perforated disc for an Orpheus player bears the title “An der schönen blauen Donau” (The Blue Danube). The linked MIDI record calls the piece “Der erste Liebestraum”. How the two titles came to differ remains open.')
    written('</details>')
    written('</section><footer class="profile-footer">' + g.anchor('edition', '', t(
        'openMusiXplora · Datenausgabe 1 vom 20. November 2026',
        'openMusiXplora · Data edition 1, 20 November 2026')) + '</footer></article>')

def research_selections(g):
    base = (ORIGIN if g.static else '') + '/version/1/' + g.lang
    welte = urlencode({'action': '04.', 'actor': '3030172', 'role': '04.',
                        'year_from': 1930, 'year_to': 1935, 'date_match': 'overlap'})
    people = urlencode({'type': 'Person', 'match': 'all', 'concepts': ','.join((
        '/vocab/music-occupation/12.01.01.', '/vocab/sector/03.06.', '/vocab/sector/08.04.'
    ))})

    g.heading('Herstellung bei Gebrüder Welte', 'Manufacture by Gebrüder Welte')
    g.paragraph(
        'Wählen Sie „Herstellung“ als Ereignis und „Hersteller“ als Rolle von Gebrüder Welte. Für 1930 bis 1935 enthält Datenausgabe 1 einen vollständig im Zeitraum liegenden Beginn und 326 nur teilweise überlappende Datierungen. Bei 325 davon lautet die Quellenangabe „nach 1904“. Die Zeitgrenzen im Datenbestand lassen sich jeweils mit der Originalangabe vergleichen.',
        'Choose manufacture as the event action and manufacturer as the role of Gebrüder Welte. For 1930–1935, Edition 1 has one recorded start within the period and 326 whose date bounds only overlap it. For 325 of the latter, the source wording is “nach 1904”. Open an event to compare its date bounds with the original wording.')
    g.references(('external', base + '/search/events?' + welte,
                  'Ereignisse auf der Zeitleiste prüfen', 'Check the events on the timeline'),
                 ('entity', '6015862', 'Herstellung der Kinoorgel, 1931', 'Manufacture of the Kinoorgel, 1931'))

    g.heading('Klassifikationen kombinieren', 'Combine recorded classifications')
    g.paragraph(
        'Die Auswahl „Komponist“, „Oper“ und „Hof“ umfasst 472 Personeneinträge, wenn alle drei Klassifikationen verlangt werden. Das gemeinsame Vorkommen im Eintrag belegt unabhängig voneinander erfasste Klassifikationen.',
        'Requiring all three classifications, composer, opera, and court, returns 472 person records. The selection reflects which classifications were recorded for each person.')
    g.references(('external', base + '/search?' + people, 'Die drei Klassifikationen kombinieren', 'Run the three-classification search'))

    activity = urlencode({'occupation': '/vocab/music-occupation/18.05.02.', 'person': 's4164'})
    dated_activity = activity + '&layer=events&year_from=1760&year_to=1760&date_match=within'
    g.heading('Wo waren Orgelbauer tätig?', 'Where were organ builders active?')
    g.paragraph(
        'Die Auswahl beginnt beim kontrollierten Berufsbegriff „Orgelbauer“. Für Johann Heinrich Silbermann nennt der Leipziger Export Straßburg als Wirkungsort ohne Datierung. Ein separater Eintrag zur Herstellung eines Spinetts nennt ebenfalls Straßburg, führt Silbermann als Hersteller und gibt 1760 als Beginn sowie 1775 als Ende an. Die beiden Aussagen bleiben mit ihren jeweiligen Nachweisen erhalten.',
        'The search starts from the controlled occupation “organ builder”. The Leipzig export lists Straßburg as a place of activity for Johann Heinrich Silbermann, with no associated date. A separate spinet manufacture record also names Straßburg, identifies Silbermann as the manufacturer, and gives 1760 as its start and 1775 as its end. Both statements retain their own source references.')
    g.paragraph(
        'Entfernen Sie die Personenkennung, um nach weiteren Orgelbauern zu suchen. Grenzen Sie die Auswahl nach Quelle und Datierung ein. Die Karte zeigt die Ergebnisse mit überlieferten Koordinaten. Die Tabelle und der CSV-Export enthalten auch Zeilen, in denen nur eine Ortsbezeichnung vorliegt.',
        'Clear the person identifier to search for other organ builders. Narrow the selection by source and date. The map displays results with recorded coordinates. The table and CSV also include rows that give only a place name.')
    g.references(
        ('external', base + '/search/activity?' + activity, 'Silbermanns Wirkungs- und Ereignisorte prüfen (online)',
         'Inspect Silbermann’s recorded places and event locations (online)'),
        ('external', base + '/search/activity?' + dated_activity, 'Nur Ereignisse mit Beginn im Jahr 1760 auswählen (online)',
         'Select only events with a recorded start in 1760 (online)'),
        ('entity', '6012425', 'Herstellungsereignis zum Spinett 4010061', 'Manufacture event for spinet 4010061'))

    tuba = urlencode({'concept': '/vocab/music-occupation/02.01.09.', 'geo_role': '3.',
                     'region': 'bavaria', 'period_a': '1840-1870', 'period_b': '1875-1900', 'period_c': '1900-1930'})
    g.heading('Wirkungsorte über drei Zeiträume vergleichen', 'Compare places of activity across three periods')
    g.paragraph(
        'Vergleichen Sie für den Beruf „Tubist“ die Wirkungsorte in Bayern und Umgebung. Die drei Karten verwenden denselben Ausschnitt. Wählen Sie einen Ort aus, um die zugehörigen Personen und Nachweise zu prüfen. Die Datierungen gelten für die Erwähnung der Person. Für den Wirkungsort kann eine eigene Datierung fehlen.',
        'Compare recorded places of activity for tuba players in Bavaria and the surrounding region. The three maps use the same extent. Select a place to inspect the people and their sources. The dates refer to attestations of the person. The place of activity may lack its own date.')
    g.references(
        ('external', base + '/search/geography?' + tuba, 'Wirkungsorte vergleichen (online)', 'Compare places of activity (online)'),
        ('api', 'geography?' + tuba + '&format=csv', 'Auswahl als CSV exportieren (online)', 'Export the selection as CSV (online)'))

    institution = 'institution=3020001'
    g.heading('Biografien im Umfeld einer Institution untersuchen', 'Explore biographies associated with an institution')
    g.paragraph(
        'Öffnen Sie den biografischen Überblick zur Bayerischen Staatsoper. Gruppieren Sie die Einträge nach Musikberufen oder vergleichen Sie zwei Gruppen auf derselben Zeitachse. Die Nachweise zur institutionellen Verbindung stehen neben den biografischen Angaben.',
        "Open the biographical overview of Bayerische Staatsoper. Browse by recorded music occupations or compare two groups on the same time axis. The source for the institution link is displayed alongside each person's biographical evidence.")
    g.references(
        ('external', base + '/search/cohort?' + institution, 'Biografischen Überblick öffnen (online)', 'Open the biographical overview (online)'),
        ('entity', '3020001', 'Eintrag der Bayerischen Staatsoper', 'Bayerische Staatsoper record'))

    spinet = urlencode({'type': 'Object', 'date_basis': 'manufacture', 'year_from': 1571, 'year_to': 1571,
                       'date_match': 'within', 'keys_min': 50, 'keys_max': 50, 'manuals_min': 1, 'manuals_max': 1})
    g.heading('Nach Datierung und Bauweise suchen', 'Search by date and construction')
    g.paragraph(
        'Öffnen Sie „Erweiterte Filter“ und wählen Sie den Beginn eines verknüpften Herstellungsereignisses aus. Geben Sie 1571 als erstes und letztes Jahr ein und wählen Sie „Vollständig im Zeitraum“. Setzen Sie für die Tastenzahl beide Grenzen auf 50 und für die Manualzahl beide auf 1. In Datenausgabe 1 erfüllt das Spinett 4010033 alle Bedingungen.',
        'Open Advanced filters and choose the start of a linked manufacture event. Enter 1571 as both the first and last year and choose “Wholly within the range”. Set both key limits to 50 and both manual limits to 1. Spinet 4010033 meets all these conditions in Edition 1.')
    g.references(('external', base + '/search?' + spinet, 'Datierung und Bauweise kombinieren',
                  'Combine date and construction filters'),
                 ('api', 'entities?' + spinet, 'Treffer der Abfrage als JSON', 'Query results as JSON'))

    g.heading('Zwei Spinette vergleichen', 'Compare two spinets')
    g.paragraph(
        'Die Einträge 4010033 und 4010040 nennen jeweils ein Manual und ein Register. Die Zahl der Tasten unterscheidet sich. Öffnen Sie die Quellennachweise zu den Angaben 50 und 45.',
        'Records 4010033 and 4010040 each list one manual and one register. Open the source references for the two recorded key counts, 50 and 45.')
    g.references(('external', base + '/compare?id1=4010033&id2=4010040', 'Spinette mit Nachweisen vergleichen', 'Compare the spinets and their sources'))

    g.heading('Eine Auswahl zitieren oder herunterladen', 'Cite or download a selection')
    g.paragraph(
        'Über „Auswahl zitieren oder exportieren“ erhalten Sie einen Link zur Abfrage in der verwendeten Datenausgabe sowie CSV und JSON. Das Manifest nennt die Filter, die Sortierung und die Prüfsummen. JSON enthält die Originalwerte und bei Ereignissen auch die einzelnen Quellennachweise.',
        '“Cite or export selection” provides the query link for the edition used, along with CSV and JSON. The manifest records the filters, ordering, and checksums. JSON retains the original values and includes the source references for event selections.')
    g.code("""import hashlib
import json
from urllib.parse import urlencode
from urllib.request import urlopen

params = urlencode({"action": "04.", "actor": "3030172", "role": "04."})
url = "https://musixplora.modavis.org/version/1/api/v1/research-selection/events?" + params
with urlopen(url, timeout=20) as response:
    selection = json.load(response)
items = selection["items"]
canonical = json.dumps(items, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
assert hashlib.sha256(canonical.encode("utf-8")).hexdigest() == selection["manifest"]["result_sha256"]
print(len(items), "events")""")


CONTENT = {'research-selections': research_selections, '': index, 'api-records': records, 'api-relationships': relationships, 'objects-and-media': media,
           'places-and-sources': places, 'linked-data': linked_data, 'offline-data': offline, 'digital-music-cultures': cultures}


def render(lang, slug='', *, static=False, edition_number=1):
    """Render guide content for the catalogue shell or a static document."""
    heading = title(lang, slug)
    g = Guide(lang, static, edition_number)
    if slug:
        g.parts.append('<p>' + g.anchor('guide', '', title(lang)) + '</p>')
    if slug == 'digital-music-cultures':
        cultures(g)
        return ''.join(g.parts).replace('二胡', '<span lang="zh">二胡</span>')
    g.parts.append('<article class="guide research-guide"><h1>' + escape(heading) + '</h1>')
    g.paragraph(*INTRO[slug])
    if slug:
        g.paragraph('Beispiele aus Datenausgabe 1 vom 20. November 2026.', 'Examples from data edition 1, issued on 20 November 2026.')
    if static and slug in ('api-records', 'api-relationships', 'objects-and-media', 'places-and-sources'):
        g.paragraph('Die Katalogeinträge sind in openMusiXplora Portable verfügbar. Die Codebeispiele für die Online-API benötigen eine Internetverbindung.',
                    'The catalogue records are available in openMusiXplora Portable. The online API examples require an Internet connection.')
    CONTENT[slug](g)
    g.parts.append('</article>')
    return ''.join(g.parts)


def record_media(lang, identifier, edition_number, *, static=False):
    """Separately attributed material and original catalogue media for reviewed records."""
    if edition_number != 1 or identifier not in ('4013925', '4039020'):
        return ''
    t = lambda de, en: en if lang == 'en' else de
    def link(href, label):
        return '<a href="' + escape(href, quote=True) + '">' + escape(label) + '</a>'
    def entity(key):
        return ('record.html?' + urlencode({'lang': lang, 'id': key}) if static else
                '/version/1/' + lang + '/id/' + key)
    if identifier == '4039020':
        guide = ('./guides/' + lang + '/objects-and-media.html' if static else '/version/1/' + lang + '/guides/objects-and-media')
        return ('<section id="record-media"><h2>' + t('Scans zur Notenrolle', 'Scans of the piano roll') + '</h2><p>' +
                t('Der Katalog verknüpft den ', 'The catalogue links the ') + link(entity('5419020'), t('Scan der Vorderseite (5419020)', 'front scan (5419020)')) +
                t(' mit der Notenrolle. Die Zuordnung des ', ' to the roll. The association of the ') +
                link(entity('5429020'), t('Scans der Rückseite (5429020)', 'reverse scan (5429020)')) +
                t(' beruht auf der datierten redaktionellen Einordnung. Für beide Scans sind die Katalogangaben überliefert. Die Bilddateien fehlen im erhaltenen Export.',
                  ' rests on the dated editorial interpretation. Catalogue descriptions survive for both scans. The image files are missing from the preserved export.') +
                '</p><p>' + link(guide, t('Quellen zur Zuordnung', 'Sources for the attribution')) + '</p></section>')
    from views import display_date
    prefix = './' if static else '/web/'
    meta = json.loads((Path(__file__).with_name('web') / 'kinoorgel-recordings.json').read_bytes())
    def audio(sample):
        label = sample['register']
        url = escape(prefix + sample['file'], quote=True)
        return ('<li><strong>' + escape(label) + '</strong> · MIDI ' + str(sample['played_midi_note']) + ' → ' + str(sample['sounding_midi_note']) +
                '<br><audio controls preload="none" aria-label="' + escape(label, quote=True) + '" src="' + url + '"></audio> ' +
                '<a download href="' + url + '">' + t('Aufnahme herunterladen', 'Download recording') + ' (Opus)</a></li>')
    credit = meta['attribution']
    date = escape(display_date(lang, meta['availability']['checked_on']))
    return ('<section id="record-media"><h2>' + t('Hörbeispiele zur Kinoorgel', 'Listening samples from the cinema organ') + '</h2><p>' +
            t('Die beiden Hörbeispiele stammen aus dem Klangmodell zu diesem Instrument. In beiden Aufnahmen wird dieselbe Taste gespielt. Angegeben sind jeweils die MIDI-Nummer der Taste und die des klingenden Tons.',
              'Both recordings come from the sound model of this instrument. The same key is played in each. The MIDI numbers identify the key pressed and the pitch heard.') + '</p><ul>' +
            ''.join(audio(item) for item in meta['samples']) + '</ul><p>' +
            t('Aufnahme und Produktion', 'Recording and production') + ' · ' + escape(credit['recording_and_production']) +
            ' · ' + escape(credit['institution']) + ' (TASTEN/DISKOS). ' + link(meta['source_audio']['doi'], t('Originalveröffentlichung', 'Source publication')) +
            ' · ' + link(credit['license_url'], credit['license']) + '</p><p>' +
            t('Beide Hördateien liegen lokal vor. Dateigröße und SHA-256-Prüfsumme wurden am ' + date + ' geprüft.',
              'Both listening files are included locally. Their sizes and SHA-256 checksums were verified on ' + date + '.') + ' ' +
            link(prefix + 'kinoorgel-recordings.json', t('Herkunft, Dateipfade und Prüfsummen (JSON)', 'Sources, file paths and checksums (JSON)')) + '</p></section>')


def record_media_panels(edition_number, *, static=False):
    return {key: {lang: record_media(lang, key, edition_number, static=static) for lang in ('de', 'en')}
            for key in ('4013925', '4039020')} if edition_number == 1 else {}


def export_static(edition_dir, edition_number=1, *, preview=False, brand='openMusiXplora Portable'):
    """Write script-free, project-relative guide pages underneath the static edition directory."""
    edition_dir = Path(edition_dir)
    edition_dir.mkdir(parents=True, exist_ok=True)
    export_legal_notices(edition_dir)
    web_assets = Path(__file__).with_name('web')
    for name in PROFILE_ASSETS:
        (edition_dir / name).write_bytes((web_assets / name).read_bytes())
    for lang in ('de', 'en'):
        folder = edition_dir / 'guides' / lang
        folder.mkdir(parents=True, exist_ok=True)
        other = 'de' if lang == 'en' else 'en'
        for slug in PAGES:
            name = (public_slug(lang, slug) or 'index') + '.html'
            other_name = (public_slug(other, slug) or 'index') + '.html'
            label = 'English' if other == 'en' else 'Deutsch'
            banner = ''
            if preview:
                url = ORIGIN + '/' + lang + guide_path(lang, slug)
                banner = '<div class="location"><div class="frame location-inner"><span>' + ('Lokale Vorschau' if lang == 'de' else 'Local preview') + '</span><span>' + ('Simulierte URL' if lang == 'de' else 'Simulated URL') + ' · ' + escape(url) + '</span></div></div>'
            profile_css = '<link rel="stylesheet" href="../../cultures.css">' if slug == 'digital-music-cultures' else ''
            html = ('<!doctype html><html lang="' + lang + '"><head><meta charset="utf-8">'
                    '<meta name="viewport" content="width=device-width,initial-scale=1"><title>' + escape(title(lang, slug)) + ' · ' + escape(brand) +
                    '</title><link rel="stylesheet" href="../../catalogue.css"><style>main{padding-block:2rem 3rem}.research-guide{max-width:76ch}.research-guide pre{max-width:100%;overflow:auto;padding:1rem;background:#edf4f2}.research-guide li+li,.research-guide dd{margin-bottom:.65em}</style>' + profile_css + '</head><body>' + banner +
                    '<a class="skip" href="#main">' + ('Zum Inhalt' if lang == 'de' else 'Skip to content') + '</a><header class="masthead"><div class="frame mast-inner"><a class="brand" href="../../index.html?lang=' + lang + '">' + escape(brand) + '</a>' +
                    '<a href="../' + other + '/' + other_name + '" lang="' + other + '" hreflang="' + other + '">' + label + '</a></div></header><main class="frame" id="main">' +
                    render(lang, slug, static=True, edition_number=edition_number) + '</main>'
                    '<footer class="foot"><nav class="frame foot-inner">'
                    + legal_links(lang, static=True, prefix="../../") + '</nav></footer></body></html>')
            (folder / name).write_text(html, encoding='utf-8')
            if slug == ESSAY_KEY:
                alias = essay_alias(lang, name, other_name, banner, brand)
                (folder / (ESSAY_KEY + '.html')).write_text(alias, encoding='utf-8')
        (edition_dir / ('citation-' + lang + '.html')).write_text(portable_citation(lang, brand, edition_number, preview), encoding='utf-8')
    return edition_dir / 'guides'


def essay_alias(lang, name, other_name, banner, brand):
    other, label = ('en', 'English') if lang == 'de' else ('de', 'Deutsch')
    chapters = [('kinoorgel', 'Kinoorgel', 'Cinema organ'), ('platten', 'Pappplatten', 'Perforated discs'),
                ('erhu', 'Erhu', 'Erhu'), ('werkstatt', 'Vitrinentext', 'Display label')]
    links = ''.join('<li id="' + ident + '"><a href="' + name + '#' + ident + '">' +
                    (en if lang == 'en' else de) + '</a></li>' for ident, de, en in chapters)
    return ('<!doctype html><html lang="' + lang + '"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>' + escape(title(lang, ESSAY_KEY)) + ' · ' + escape(brand) + '</title><link rel="stylesheet" href="../../catalogue.css">'
            '<link rel="canonical" href="' + name + '"><script>location.replace(document.querySelector(\'link[rel=canonical]\').href + location.search + location.hash)</script>'
            '</head><body>' + banner + '<main class="frame"><h1><a href="' + name + '">' + escape(title(lang, ESSAY_KEY)) +
            '</a></h1><p>' + ('Direkt zum Kapitel' if lang == 'de' else 'Go to a chapter') + '</p><ul>' + links +
            '</ul><span id="oldenburg"></span><a href="../' + other + '/' + other_name + '" hreflang="' + other + '">' + label + '</a> · ' + escape(brand) + '</main>'
            '<footer class="foot"><nav class="frame foot-inner">'
            + legal_links(lang, static=True, prefix="../../") + '</nav></footer></body></html>')


def portable_citation(lang, brand, edition_number, preview):
    t = lambda de, en: en if lang == 'en' else de
    def anchor(href, label):
        return '<a href="' + escape(href, quote=True) + '">' + escape(label) + '</a>'
    record = 'record.html?lang=' + lang + '&id='
    title = t('Zitieren und Quellennachweise lesen', 'Citations and source references')
    other, language = ('en', 'English') if lang == 'de' else ('de', 'Deutsch')
    banner = ('<div class="location"><div class="frame location-inner">' + t('Lokale Vorschau · Simulierte URL', 'Local preview · Simulated URL') +
              ' · ' + ORIGIN + '/version/' + str(edition_number) + '/' + lang + '/citation</div></div>') if preview else ''
    return ('<!doctype html><html lang="' + lang + '"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>' + title + ' · ' + escape(brand) + '</title><link rel="stylesheet" href="catalogue.css"></head><body>' + banner +
            '<header class="masthead"><div class="frame mast-inner">' + anchor('index.html?lang=' + lang, brand) +
            '<a href="citation-' + other + '.html" lang="' + other + '" hreflang="' + other + '">' + language + '</a></div></header>'
            '<main class="frame doc"><h1>' + title + '</h1><h2 id="citation">' + t('Katalogeinträge', 'Catalogue records') + '</h2><p>' +
            escape(guidance('citation', lang)) + '</p><p>' + anchor(record + 'a0003', 'Evaristo Felice Dall’Abaco (a0003)') +
            '</p><h2 id="annotations">' + t('Redaktionelle Anmerkungen', 'Editorial annotations') + '</h2><p>' +
            escape(guidance('annotations', lang)) + '</p><p>' + anchor('edition-snapshot.json', t('Editionsmanifest mit Datierungen, Dateipfaden und Prüfsummen (JSON)', 'Edition inventory with dates, file paths and checksums (JSON)')) +
            '</p><h2 id="evidence">' + t('Quellennachweise lesen', 'Reading source references') + '</h2><p>' +
            escape(guidance('evidence', lang)) + '</p><p>' + anchor('record.html?lang=' + lang + '&evidence=01328f3caffc69210baf3084-1',
            t('Beispielbeleg zum Geburtsdatum von Dall’Abaco', 'Source for Dall’Abaco’s date of birth')) + '</p></main>'
            '<footer class="foot"><nav class="frame foot-inner">'
            + legal_links(lang, static=True) + '</nav></footer></body></html>')
