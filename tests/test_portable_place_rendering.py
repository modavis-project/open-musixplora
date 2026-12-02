"""Integrity and presentation checks for place links added to a frozen Portable record."""
from pathlib import Path
import shutil
import subprocess
import unittest


@unittest.skipUnless(shutil.which("node"), "Node.js is required for the Portable viewer tests")
class PortablePlaceRenderingTests(unittest.TestCase):
    def test_presentation_bindings_and_checksum_failures(self):
        subprocess.run(["node", "--input-type=module", "-e", """
            import assert from 'node:assert/strict';
            import {createHash} from 'node:crypto';
            import {presentedRecord} from './static-site/place-links.mjs';
            const hash = data => createHash('sha256').update(data).digest('hex');
            const id = 'B2817 ', role = '3.', label = 'Example';
            const place = {id:'123', type:'Place', label, url:'/id/123', binding:'source_attested', evidence:['source']};
            const eventPlace = {...place, binding:'catalogue_relationship'};
            const historic = {...place, id:'0123'};
            const row = {label,role:'place of activity',controlled_term:{code:role}};
            const event = {type:'event_statement',place_label:label};
            const record = {profile:{id,places:[row, {...row,place:historic}], facts:[event]},
                statements:[{...row,category:'place'}, event, {...row,label:'Unresolved'}]};
            const original = JSON.stringify(record);
            const key = hash(id).slice(0, 2), pin = 'a'.repeat(64);
            const bytes = JSON.stringify({[id]:[['place',role,label,place],['event','',label,eventPlace]]});
            const shard = {path:'place-links/'+key+'.json',bytes:Buffer.byteLength(bytes),sha256:hash(bytes)};
            const site = {placeLinks:{format:'openMusiXplora-portable-place-links/1',source_index_sha256:pin,
                                     shards:{[key]:shard}}};
            let count = 0;
            globalThis.fetch = async url => {
                if (url.pathname.endsWith('/site.json')) return {ok:true,json:async()=>site};
                assert(url.pathname.endsWith('/'+shard.path)); count++;
                return new Response(bytes);
            };
            const linked = await presentedRecord(record,pin);
            assert.deepEqual(linked.profile.places[0].place,place);
            assert.deepEqual(linked.profile.places[1].place,historic);
            assert.deepEqual(linked.profile.facts[0].place,eventPlace);
            assert.deepEqual(linked.statements[0].place,place);
            assert.deepEqual(linked.statements[1].place,eventPlace);
            assert.equal(linked.statements[2].place,undefined);
            assert.equal(JSON.stringify(record),original);
            assert.equal(count,1);
            await assert.rejects(presentedRecord(record,'c'.repeat(64)),/edition index/);
            shard.sha256='b'.repeat(64);
            await assert.rejects(presentedRecord(record,pin),/differ/);
            shard.path='../wrong.json';
            await assert.rejects(presentedRecord(record,pin),/Invalid/);
            assert.equal(count,2);
            assert.equal(JSON.stringify(record),original);
        """], cwd=Path(__file__).resolve().parents[1], check=True)
