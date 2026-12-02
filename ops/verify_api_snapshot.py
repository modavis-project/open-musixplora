"""Capture numbered API evidence, then qualify a static HTTP origin independently.

The capture and verify commands are separate processes. Both accept loopback origins
only. Verification needs the saved reference and a static server. RDFLib is used to
compare the native JSON-LD graphs after expansion (no remote context loading).

Example (eight edition-1 cases): capture when the numbered source is available.
Then serve the complete Portable directory with its catalogue origin blocked.

    python ops/verify_api_snapshot.py capture reference.json --edition 1 --source http://127.0.0.1:5523
    python ops/verify_api_snapshot.py verify reference.json --exact-selection --all-files \
        --static http://127.0.0.1:5524/portable/version/1/representations/
"""
import argparse
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import socket
from unittest.mock import patch
from urllib.parse import parse_qs, quote, unquote, urljoin, urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler

ORIGIN = 'https://musixplora.modavis.org'
SECTIONS = ('relationships', 'identifiers', 'statements', 'evidence')
EDITION_ONE_EXAMPLES = ('4013925', '4039020', '5020359', '5429020', 'B2817', 'b2817', 'c0132 ', 'f0394')


def require(test, message):
    if not test:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def json_digest(obj):
    return digest(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode())


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError(f'Unexpected HTTP redirect from {req.full_url} to {newurl}')


class LocalHTTP:
    def __init__(self, base, *, source_alias=False):
        self.base = base.rstrip('/') + '/'
        parsed = urlsplit(self.base)
        require(parsed.scheme == 'http' and parsed.hostname in ('localhost', '127.0.0.1', '::1') and
                not parsed.username and not parsed.password and not parsed.query and not parsed.fragment,
                'Supply a local HTTP origin or static edition directory')
        self.origin = (parsed.scheme, parsed.netloc)
        self.source_alias = source_alias
        self.inventory = None
        self.checked_files = set()
        self.requests = 0
        self.opener = build_opener(ProxyHandler({}), NoRedirect())

    def url(self, current, link):
        if self.source_alias and link.startswith(ORIGIN + '/'):
            link = link[len(ORIGIN):]
        url = urljoin(current, link)
        p = urlsplit(url)
        require((p.scheme, p.netloc) == self.origin, f'Non-local access attempted from {current}: {link}')
        return url

    @lru_cache(maxsize=4096)
    def read(self, url):
        self.url(self.base, url)
        self.requests += 1
        with self.opener.open(url, timeout=60) as response:
            require(response.status == 200, f'HTTP {response.status} at {url}')
            body = response.read()
            if self.inventory is not None and url.startswith(self.base):
                name = url[len(self.base):]
                if name != 'manifest.json':
                    require(name in self.inventory, f'File missing from the inventory: {name}')
                    promised = self.inventory[name]
                    require(len(body) == promised['bytes'] and digest(body) == promised['sha256'],
                            f'Static file differs from its advertised bytes: {name}')
                    self.checked_files.add(name)
            return body, response.headers.get_content_type()

    def doc(self, url):
        raw, media = self.read(url)
        require(media in ('application/json', 'application/ld+json'), f'Expected JSON at {url}, received {media}')
        return json.loads(raw)


def portable_content(value):
    """Keep source fields and values. Compare navigation and evidence by following them separately."""
    if isinstance(value, dict):
        return {k: portable_content(v) for k, v in value.items() if k not in (
            'url', 'href', 'next', 'links', 'source_url', 'evidence', 'place_url', 'replacement')}
    if isinstance(value, list):
        return [portable_content(item) for item in value]
    if isinstance(value, str) and value.startswith(('/vocab/', '/version/', '/api/', '/id/')):
        return ORIGIN + value
    return value


def walk_values(value, field):
    if isinstance(value, dict):
        for key, item in value.items():
            if key == field:
                yield from (item if isinstance(item, list) else (item,))
            else:
                yield from walk_values(item, field)
    elif isinstance(value, list):
        for item in value:
            yield from walk_values(item, field)


def trace(http, first):
    url, seen = first, set()
    while url:
        require(url not in seen, f'Pagination cycle at {url}')
        seen.add(url)
        page = http.doc(url)
        yield url, page
        url = http.url(url, page['next']) if page.get('next') else None


def evidence_id(http, page, href, *, capture):
    if capture:
        return unquote(urlsplit(href).path.rsplit('/', 1)[-1])
    return http.doc(http.url(page, href))['id']


def source_key(row):
    return row.get('id') or row.get('place_id')


def content_with_sources(http, location, row, capture):
    evidence = [evidence_id(http, location, href, capture=capture) for href in walk_values(row, 'evidence')
                if isinstance(href, str)]
    return [portable_content(row), evidence]


def check_relationship_targets(http, location, rows):
    """An endpoint can lead to an exported JSON record or the Portable record viewer."""
    for row in rows:
        for field in ('subject', 'object'):
            item = row.get(field)
            if not isinstance(item, dict) or not item.get('url') or not item.get('id'):
                continue
            url = http.url(location, item['url'])
            if urlsplit(url).path.endswith('/record.html'):
                require(parse_qs(urlsplit(url).query).get('id') == [item['id']] and
                        http.read(url)[1] == 'text/html', 'Wrong related HTML record: ' + item['id'])
            else:
                require(http.doc(url)['id'] == item['id'], 'Wrong related JSON record: ' + item['id'])


def collect(http, profile_url, doc, capture):
    result = {}
    for section in SECTIONS:
        first = http.url(profile_url, doc['links'][section] + ('?limit=100' if capture else ''))
        rows, evidence_files, pages = [], {}, 0
        for location, page in trace(http, first):
            pages += 1
            if section == 'relationships' and not capture and page['items']:
                check_relationship_targets(http, location, (page['items'][0], page['items'][-1]))
            for row in page['items']:
                rows.append(content_with_sources(http, location, row, capture))
                if section == 'evidence':
                    resource = http.doc(http.url(location, row['href']))
                    require(source_key(resource) == row['id'], f'Evidence ID mismatch at {location}: {row["id"]}')
                    evidence_files[row['id']] = json_digest(portable_content(resource))
        require(len(rows) == doc[section + '_count'], f'Incomplete {doc["id"]} {section}')
        result[section] = {'count': len(rows), 'orderedContent': json_digest(rows), 'pages': pages}
        if evidence_files:
            result[section]['evidenceContent'] = json_digest(evidence_files)
    return result


def annotation_records(http, url, profile, capture):
    if 'editorial_annotations' not in profile['links']:
        return []
    endpoint = http.url(url, profile['links']['editorial_annotations'])
    collection = http.doc(endpoint)
    require(collection['original_id'] == profile['id'], f'Incorrect annotation subject: {endpoint}')
    return [content_with_sources(http, endpoint, note, capture) for note in collection['items']]


def capture_reference(origin, edition, ids):
    http = LocalHTTP(origin, source_alias=True)
    root = http.url(http.base, f'/version/{edition}/')
    context_url = http.url(root, 'context.jsonld')
    context = http.doc(context_url)
    release = http.doc(http.url(root, 'api/v1/release'))['edition']
    require(release['number'] == edition, 'Source edition differs')
    records = {}
    for identifier in ids:
        resource = http.url(root, 'api/v1/entities/' + quote(identifier, safe=''))
        doc = http.doc(resource)
        native = http.doc(resource + '.jsonld')
        require(native['@context'] == ORIGIN + urlsplit(context_url).path, 'Unexpected source context binding')
        records[identifier] = {'profile': json_digest(portable_content(doc)), 'links': sorted(doc['links']),
            'type': doc['type'], 'label': doc['label'], 'native': native, 'collections': collect(http, resource, doc, True),
            'annotations': annotation_records(http, resource, doc, True)}
    return {'edition': edition, 'fingerprint': release['id'], 'context': context, 'records': records}


def expanded(document, base):
    from rdflib import Graph
    def reject_remote(value):
        if isinstance(value, dict):
            for k, item in value.items():
                if k == '@context':
                    terms = item if isinstance(item, list) else [item]
                    require(all(isinstance(t, dict) for t in terms), 'Unresolved JSON-LD context')
                require(k != '@import', 'Remote context imports are not permitted in standalone JSON-LD')
                reject_remote(item)
        elif isinstance(value, list):
            for item in value:
                reject_remote(item)
    reject_remote(document)
    with patch.object(socket.socket, 'connect', side_effect=AssertionError('RDF parsing tried to open a network connection')):
        return Graph().parse(data=json.dumps(document), format='json-ld', publicID=base)


def local_representation(http, current, href, media):
    url = http.url(current, href)
    raw, returned = http.read(url)
    require(returned == media, f'Expected {media} at {url}, received {returned}')
    return raw


def verify(root, reference, *, exact_ids, all_files=False, manifest_sha256=None):
    from rdflib.compare import isomorphic
    http = LocalHTTP(root)
    inventory_url = http.url(http.base, 'manifest.json')
    actual_sha256 = digest(http.read(inventory_url)[0])
    if manifest_sha256:
        require(actual_sha256 == manifest_sha256, 'The served manifest differs from the supplied SHA-256')
    manifest = http.doc(inventory_url)
    require(manifest['fingerprint'] == reference['fingerprint'] and manifest['edition'] == reference['edition'],
            'Snapshot edition differs from the independent reference')
    http.inventory = manifest['files']
    entries = {row['id']: row for row in manifest['entities']}
    require(len(entries) == len(manifest['entities']), 'Duplicate exact ID in manifest')
    if exact_ids:
        require(set(entries) == set(reference['records']), 'The manifest selection differs from the captured identifiers')
    edition = http.url(http.base, '../')
    release_url = http.url(http.base, 'release.json')
    release = http.doc(release_url)
    require(release['edition']['id'] == manifest['fingerprint'], 'Release metadata and manifest disagree')
    for name in ('edition_description', 'editions', 'api', 'vocabulary', 'concordance', 'place_snapshot', 'downloads'):
        http.doc(http.url(release_url, release[name]))
    report = {}
    for identifier, expected in reference['records'].items():
        row = entries[identifier]
        profile_url = http.url(http.base, row['json'])
        doc = http.doc(profile_url)
        require((doc['id'], doc['type'], doc['label'], doc['catalogue_edition']) ==
                (identifier, expected['type'], expected['label'], reference['fingerprint']), 'Incorrect profile: ' + identifier)
        require(set(doc['links']) == set(expected['links']), f'{identifier}: navigation fields differ from reference')
        require(json_digest(portable_content(doc)) == expected['profile'], 'Profile fields differ: ' + identifier)
        require(http.url(profile_url, doc['links']['self']) == profile_url, 'Broken self reference')
        html = http.url(profile_url, doc['links']['html'])
        require(parse_qs(urlsplit(html).query).get('id') == [identifier] and
                http.read(html)[1] == 'text/html', 'Wrong HTML viewer link: ' + identifier)
        for field in ('release', 'place_snapshot', 'concordance'):
            if field in doc['links']:
                linked_url = http.url(profile_url, doc['links'][field])
                linked = http.doc(linked_url)
                if field == 'place_snapshot':
                    for place in {v for v in walk_values(linked, 'place_url') if isinstance(v, str)}:
                        http.doc(http.url(linked_url, place))
        for kind, media in [('modon','application/ld+json'), ('cidoc-crm','text/turtle')]:
            target = http.url(profile_url, doc['links'][kind])
            require(target == http.url(http.base, row[kind]), 'Graph URL differs from manifest: ' + identifier)
            local_representation(http, profile_url, doc['links'][kind], media)
        ontology_page = http.url(profile_url, doc['links']['ontology'])
        visited = set()
        while ontology_page:
            require(ontology_page not in visited, 'Cycle in ontology links: ' + identifier)
            visited.add(ontology_page)
            graph = http.doc(ontology_page)['@graph']
            more = [node['hydra:next']['@id'] for node in graph if 'hydra:next' in node]
            require(len(more) <= 1, 'Ambiguous ontology continuation: ' + identifier)
            ontology_page = http.url(ontology_page, more[0]) if more else None
        if 'listening_samples' in doc['links']:
            samples_url = http.url(profile_url, doc['links']['listening_samples'])
            samples = http.doc(samples_url)
            require(samples['instrument']['original_id'] == identifier, 'Samples belong to another instrument')
            for item in samples['samples']:
                audio = http.read(http.url(samples_url, item['file']))[0]
                require(len(audio) == item['bytes'] and digest(audio) == item['sha256'], 'Audio bytes differ')
        collections = collect(http, profile_url, doc, False)
        require(collections == expected['collections'], f'{identifier}: collection or source content differs from reference')
        annotations = annotation_records(http, profile_url, doc, False)
        require(annotations == expected['annotations'], 'Annotation differs for ' + identifier)
        if annotations:
            frozen = http.doc(http.url(edition, 'edition-snapshot.json'))['annotations']
            for content, source_ids in annotations:
                archived = next(item for item in frozen if item['id'] == content['id'])
                raw = http.read(http.url(edition, archived['path']))[0]
                require(digest(raw) == archived['sha256'] and portable_content(json.loads(raw)) == content and
                        [unquote(urlsplit(s).path.rsplit('/', 1)[-1]) for s in json.loads(raw)['evidence']] == source_ids,
                        'Content-addressed source annotation differs from API')
        native_url = http.url(http.base, row['jsonld'])
        native = http.doc(native_url)
        context_link = manifest['contextMap'][expected['native']['@context']]
        require(http.doc(http.url(http.base, context_link)) == reference['context'], 'Context bytes decode differently')
        expected_doc = dict(expected['native'], **{'@context': reference['context']['@context']})
        prior = expanded(expected_doc, ORIGIN + f'/version/{manifest["edition"]}/api/v1/entities/' + quote(identifier,safe='') + '.jsonld')
        actual = expanded(native, native_url)
        require(isomorphic(prior, actual), 'Native RDF differs from numbered catalogue: ' + identifier)
        report[identifier] = {'nativeRdfTriples': len(actual), 'annotations': len(annotations),
                              'collections': {k:v['count'] for k,v in collections.items()}}
    if all_files:
        for name in http.inventory.keys() - http.checked_files:
            http.read(http.url(http.base, name))
        require(http.checked_files == http.inventory.keys(), 'Inventory contains files outside the static snapshot')
    return {'edition': manifest['edition'], 'fingerprint': manifest['fingerprint'], 'records': report,
            'manifestSha256': actual_sha256, 'verifiedFileChecksums': len(http.checked_files), 'localHttpRequests': http.requests}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    capture = sub.add_parser('capture')
    capture.add_argument('reference', type=Path)
    capture.add_argument('--source', required=True)
    capture.add_argument('--edition', type=int, required=True)
    capture.add_argument('--id', action='append')
    audit = sub.add_parser('verify')
    audit.add_argument('reference', type=Path)
    audit.add_argument('--static', required=True, help='URL of the representations directory')
    audit.add_argument('--exact-selection', action='store_true')
    audit.add_argument('--manifest-sha256', help='Trusted digest of the reviewed snapshot manifest')
    audit.add_argument('--all-files', action='store_true', help='Also verify every registered file over HTTP')
    args = parser.parse_args()
    if args.action == 'capture':
        ids = args.id or (EDITION_ONE_EXAMPLES if args.edition == 1 else ())
        require(ids and len(ids) == len(set(ids)), 'Choose unique edition example IDs')
        data = capture_reference(args.source, args.edition, ids)
        with args.reference.open('x', encoding='utf8') as out:
            json.dump(data, out, ensure_ascii=False, indent=2)
            out.write('\n')
    else:
        print(json.dumps(verify(args.static, json.loads(args.reference.read_bytes()), exact_ids=args.exact_selection, all_files=args.all_files, manifest_sha256=args.manifest_sha256),
                         ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
