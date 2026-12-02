"""Read-only acceptance checks for the scholarship interface on a public or private replica."""
import argparse
from html.parser import HTMLParser
import json
from urllib.error import HTTPError
from urllib.parse import unquote, urlsplit
from urllib.request import urlopen


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs = []
        self.languages = []
        self.words = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'a' and attrs.get('href'):
            self.hrefs.append(attrs['href'])
        if tag == 'html':
            self.languages.append(attrs.get('lang'))

    def handle_data(self, data):
        self.words.append(data)


def check(origin):
    verified = []
    prefix = '/version/1'
    def get(path, *, media='application/json', status=200):
        try:
            stream = urlopen(origin.rstrip('/') + path, timeout=30)
        except HTTPError as error:
            stream = error
        with stream:
            assert stream.status == status, (path,stream.status)
            assert stream.headers.get_content_type() == media, (path,stream.headers.get('Content-Type'))
            body = stream.read(3 << 20)
        verified.append(path)
        if media == 'text/html':
            doc = Page()
            doc.feed(body.decode())
            return doc
        return json.loads(body)

    doc = get(prefix + '/api/v1/edition-description')
    coverage = doc['coverage']
    assert coverage['original_ids'] == 221004 and coverage['base_ids'] == 220042 and coverage['supplement_only_ids'] == 962
    assert coverage['base_distinct_evidence_rows'] == 2387263 and coverage['base_evidence_occurrences'] == 2745911
    assert doc['edition']['number'] == 1 and doc['rights_statements'] and doc['responsibilities']['project_contact']
    assert all(row['bytes'] and len(row['sha256']) == 64 and row['component'] for row in doc['distributions'])
    assert get(prefix + '/api/v1/release')['edition_description'] == doc['url']
    base = prefix + '/api/v1/entities/'
    relationships = get(base + '4039020/relationships?limit=100')['items']
    match = [r for r in relationships if r['subject']['id'] == '5419020' and r['object']['id'] == '4039020']
    assert len(match)==1 and match[0]['term_status'] == 'unspecified' and match[0]['basis']['origin']=='leipzig_catalogue_export'
    assert all(r['subject']['id']!='5429020' and r['object']['id']!='5429020' for r in relationships)
    note, = get(base+'5429020/annotations')['items']
    assert note['kind']=='editorial_interpretation' and note['subject']=='5429020' and note['object']=='4039020'
    assert get(urlsplit(note['id']).path)==note
    for href in note['evidence']:
        assert len(get(href)['source_row_sha256'])==64
    assert get(base+'f0394/annotations')['items']==[]
    assert get(base+'3000401/relationships')['items'][0]['basis']['origin']=='leipzig_place_retrieval'
    profile = get(prefix+'/api/v1/ontology-profile')
    assert get(urlsplit(profile['id']).path)['id']==profile['id']
    schema = get('/schema', media='application/ld+json')['@graph']
    terms = {node['@id'].rsplit('/', 1)[-1] for node in schema}
    assert {'via', 'unresolvedObject', 'roleConceptWording', 'sourceDirectionCode', 'roleBearer'} <= terms
    assert get('/schema/via', media='application/ld+json')['@graph'][0]['rdfs:comment']['@value']
    first = get(base+'f0394/ontology?limit=1',media='application/ld+json')['@graph']
    page, = [n for n in first if 'hydra:next' in n]
    next_url = urlsplit(page['hydra:next']['@id'])
    second = get(next_url.path+'?'+next_url.query,media='application/ld+json')['@graph']
    assert any(n['@id']==next_url.geturl() for n in second)
    def identifiers(graph):
        return {node.get('core:identifierValue') for node in graph}
    for key in ('B2817','b2817','c0132%20'):
        assert unquote(key) in identifiers(get(base+key+'/ontology',media='application/ld+json')['@graph'])
    source_graph = get(base + 'a0002/ontology?limit=12', media='application/ld+json')
    assert 'a0002' in identifiers(source_graph['@graph'])
    graph_keys = {key[4:] for node in source_graph['@graph'] for key in node if key.startswith('mxp:')}
    assert graph_keys <= terms, graph_keys - terms
    for lang in ('de','en'):
        home = get(prefix+'/'+lang+'/guides',media='text/html')
        assert home.languages==[lang]
        pages = sorted(set(h for h in home.hrefs if h.startswith(prefix+'/'+lang+'/guides/')))
        assert len(pages)>=7, pages
        for path in pages:
            guide = get(path,media='text/html')
            assert guide.languages==[lang]
        record = get(prefix+'/'+lang+'/id/4039020',media='text/html')
        assert ('Redaktionelle Einordnung' if lang=='de' else 'Editorial interpretation') in record.words
        assert any('5429020' in h for h in record.hrefs)
    get(prefix+'/en/guides/unknown',media='text/html',status=404)
    get(prefix+'/api/v1/annotations/missing',status=404)
    return {'verified_requests':len(verified),'origin':origin,'edition':doc['edition']['id'],'profile':profile['id'],'paths':verified}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--origin',default='https://musixplora.modavis.org')
    args=parser.parse_args()
    print(json.dumps(check(args.origin),indent=2))
