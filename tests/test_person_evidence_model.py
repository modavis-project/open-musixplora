"""Exercise the static person workbench's edition and comparison contracts."""

from pathlib import Path
import shutil
import subprocess
import unittest


MODEL = (Path(__file__).resolve().parents[1] / "web/person-evidence-model.mjs").as_uri()


@unittest.skipUnless(shutil.which("node"), "Node is required to test the ES module")
class PersonEvidenceModelTests(unittest.TestCase):
    def run_js(self, body):
        script = f"""
        import assert from 'node:assert/strict';
        import {{loadEdition, loadPersonEvidence, comparePersonEvidence, loadPersonMatches}} from {MODEL!r};
        const origin = 'https://example.test';
        const edition = {{number: 1, fingerprint: 'ed-00000000000000000001',
            catalogue: 'mxp-0000000000000001', placeSnapshot: 'ps-00000000000000000001'}};
        const api = '/version/1/api/v1/';
        const entity = api + 'entities/';
        const profile = id => ({{id, type: 'Person', catalogue_edition: edition.fingerprint,
            dataset_version: edition.catalogue}});
        const response = body => new Response(JSON.stringify(body), {{
            headers: {{'X-Catalogue-Edition': edition.fingerprint}}
        }});
        {body}
        """
        subprocess.run(["node", "--input-type=module", "-e", script], check=True)

    def test_edition_and_pagination_preserve_exact_id_and_bound_results(self):
        self.run_js("""
        const id = 'id-A ';
        const collection = entity + 'id-A%20/relationships';
        const continuation = collection + '?limit=100&cursor=100&release=' + edition.catalogue;
        let recorded = [];
        const fetcher = async (url, options) => {
            assert.equal(options.redirect, 'error');
            assert.equal(options.headers.Accept, 'application/json');
            const u = new URL(url);
            assert.equal(u.origin, origin);
            recorded.push(u.pathname + u.search);
            if (u.pathname === api + 'edition-description') {
                return response({edition: {number: 1, id: edition.fingerprint,
                    catalogue: edition.catalogue, place_snapshot: edition.placeSnapshot}});
            }
            if (u.pathname === entity + 'id-A%20') return response({...profile(id), relationships_count: 101});
            assert.equal(u.pathname, collection);
            const first = !u.searchParams.has('cursor');
            return response({
                dataset_version: edition.catalogue,
                items: Array.from({length: first ? 100 : 1}, (_, seq) => ({seq})),
                ...(first ? {next: continuation} : {}),
            });
        };
        const selected = await loadEdition(fetcher, origin, 1);
        assert.equal(selected.placeSnapshot, edition.placeSnapshot);
        const bounded = await loadPersonEvidence(fetcher, origin, selected, id, {maxPages: 1, sections: ['relationships']});
        assert.deepEqual(recorded, [api + 'edition-description', entity + 'id-A%20', collection + '?limit=100']);
        assert.equal(bounded.relationships.items.length, 100);
        assert.equal(bounded.relationships.complete, false);
        assert.equal(bounded.relationships.next, origin + continuation);
        assert.equal(bounded.identifiers.loaded, false);
        const full = await loadPersonEvidence(fetcher, origin, selected, id, {sections: ['relationships']});
        assert.equal(full.relationships.complete, true);
        assert.equal(full.relationships.items.length, 101);
        assert.equal(full.relationships.total, 101);
        """)

    def test_different_editions_or_external_continuations_are_rejected(self):
        self.run_js("""
        const start = entity + 'aaa/identifiers';
        const redirects = [
            'https://external.example' + start + '?release=' + edition.catalogue,
            entity + 'bbb/identifiers?release=' + edition.catalogue,
            start + '?release=mxp-0000000000000002',
        ];
        for (const next of redirects) {
            let requests = 0;
            const fetcher = async () => ++requests === 1 ? response(profile('aaa')) :
                response({items: [], dataset_version: edition.catalogue, next});
            await assert.rejects(
                loadPersonEvidence(fetcher, origin, edition, 'aaa', {sections: ['identifiers']}),
                { code: 'inconsistent' }
            );
            assert.equal(requests, 2);
        }
        await assert.rejects(
            loadPersonEvidence(async () => response({...profile('aaa'), type: 'Place'}), origin, edition, 'aaa'),
            { code: 'type' }
        );
        await assert.rejects(
            loadPersonEvidence(async () => response({...profile('AAA')}), origin, edition, 'aaa'),
            { code: 'inconsistent' }
        );
        """)

    def test_alignment_preserves_assertion_provenance_and_avoids_literal_matches(self):
        self.run_js("""
        const collection = (items, complete = true) => ({items, complete});
        const endpoint = id => ({id, url: entity + encodeURIComponent(id)});
        const source = api + 'evidence/first';
        const authority = (scheme, value) => ({scheme, value, source_statuses: [{code: 'A', evidence: [source]}]});
        const connection = (subject, object, direction, source_role) =>
            ({subject, object, direction, source_role, evidence: [source]});
        const left = {id: 'a', edition,
            identifiers: collection([authority('GND', '001'), authority('X', '002')]),
            relationships: collection([
                connection(endpoint('a'), endpoint('c '), 'outgoing', 'Recorded role one'),
                connection(endpoint('a'), endpoint('X'), 'outgoing', 'Case-sensitive'),
                connection(endpoint('a'), {id: 'unresolved'}, 'outgoing', 'Literal'),
            ])
        };
        const right = {id: 'b', edition,
            identifiers: collection([authority('GND', '001'), authority('x', '002')]),
            relationships: collection([
                connection(endpoint('c '), endpoint('b'), 'incoming', 'Recorded role two'),
                connection(endpoint('b'), endpoint('c'), 'outgoing', 'No trailing space'),
                connection(endpoint('b'), endpoint('x'), 'outgoing', 'Different case'),
                connection(endpoint('b'), {id: 'unresolved'}, 'outgoing', 'Literal'),
            ], false)
        };
        const result = comparePersonEvidence(left, right);
        assert.deepEqual(result.sharedIdentifiers.map(({scheme, value}) => [scheme, value]), [['GND', '001']]);
        assert.equal(result.sharedIdentifiers[0].left[0].source_statuses[0].evidence[0], source);
        assert.deepEqual(result.sharedConnections.map(({id}) => id), ['c ']);
        assert.equal(result.sharedConnections[0].left[0].relationship.source_role, 'Recorded role one');
        assert.equal(result.sharedConnections[0].right[0].relationship.direction, 'incoming');
        assert.deepEqual(result.complete, {identifiers: true, relationships: false});
        """)

    def test_match_requests_keep_the_selected_edition_and_exact_query(self):
        self.run_js("""
        const criteria = {scheme: 'MIMO', value: '0000604'};
        const match = profile('k1159');
        match.matches = [{kind: 'authority', scheme: 'MIMO', value: '0000604'}];
        const endpoint = api + 'person-matches';
        const data = {format: 'openMusiXplora-person-matches/1', edition: edition.fingerprint,
            edition_number: 1, criteria, total: 1, items: [match], next: null};
        const fetcher = async url => {
            assert.equal(url, origin + endpoint + '?scheme=MIMO&value=0000604&limit=8');
            return response(data);
        };
        assert.equal((await loadPersonMatches(fetcher, origin, edition, criteria)).items[0].id, 'k1159');
        for (const next of [
            endpoint + '?scheme=MIMO&value=604&cursor=1',
            'https://external.example' + endpoint + '?scheme=MIMO&value=0000604&cursor=1',
        ]) {
            await assert.rejects(loadPersonMatches(fetcher, origin, edition, criteria, {next}),
                {code: 'inconsistent'});
        }
        const wrongCriteria = {scheme: 'GND', value: '0000604'};
        await assert.rejects(
            loadPersonMatches(async () => response({...data, criteria: wrongCriteria}), origin, edition, criteria),
            {code: 'inconsistent'},
        );
        """)
