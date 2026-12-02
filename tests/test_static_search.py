"""Build a static discovery index and exercise its browser module without any API."""
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import unittest

from build_release import pack
from discovery import build as build_discovery
from editions import Edition, sha256
from static_search import build
from test_editions import bundle


class StaticSearchTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node is needed to run the browser search module")
    def test_browse_search_and_vocabulary_from_static_files(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            edition = bundle(base, 1)
            with closing(sqlite3.connect(edition / "catalogue.sqlite")) as db, db:
                for ident, family, name in (("F ", "Person", "Gottfried Silbermann"), ("f","Person","Andreas Silbermann"),
                                            ("500","Resource","Silbermann, 1997")):
                    profile = {"id":ident,"type":family,"label":name}
                    db.execute("insert into entities values(?,?,?,'master',?)",(ident,family,name,pack(profile)))
                db.execute("insert into entity_names values('F ','Gottfried Doppelname')")
                db.execute("insert into authority values('F ','GND','998877-X')")
                db.execute("insert into term_usage values('F ','music-occupation','/vocab/test/1')")
                db.execute("insert into term_usage values('F ','F34','Clavierist')")
            build_discovery(edition)
            # July-only identifiers must participate directly in browsing and typing.
            place = edition / "public-data/place-snapshot.json"
            supplement = json.loads(place.read_bytes())
            supplement["places"]["500"] = {"role_groups":[{"members":[{"catalogue_status":"unresolved","id":"J ",
                                             "label":"Universitätsarchiv Sonderstadt"}]}]}
            place.write_text(json.dumps(supplement))
            manifest = place.with_name("place-snapshot-manifest.json")
            overlay = json.loads(manifest.read_bytes())
            overlay["files"][0].update(bytes=place.stat().st_size,sha256=sha256(place))
            manifest.write_text(json.dumps(overlay))
            descriptor = edition / "edition.json"
            data = json.loads(descriptor.read_bytes())
            data["id"] = Edition.read(edition).id
            descriptor.write_text(json.dumps(data))
            edition = edition.rename(base / data["id"])
            output = base / "site"
            output.mkdir()
            module = Path(__file__).resolve().parents[1] / "static-site/search.mjs"
            shutil.copyfile(module, output / "search.mjs")
            info = build(edition, output / "discovery")
            self.assertEqual(info["total"], 5)
            with self.assertRaises(ValueError):
                build(edition, output / "discovery")
            script = """
                import assert from 'node:assert/strict';
                import {readFile} from 'node:fs/promises';
                globalThis.fetch = async url => new Response(await readFile(url));
                const {search,searchInfo,vocabulary} = await import('./search.mjs');
                const ids = r => r.items.map(x=>x.id);
                assert.equal((await searchInfo()).counts.Person, 3);
                for (const q of ['Si', 'Sil', 'Silbermann']) {
                    const r=await search(q);
                    assert.deepEqual(ids(r), ['F ', 'f', '500']);
                    assert.equal(r.counts.Resource, 1);
                    assert.deepEqual(ids(await search(q,{offset:2,limit:1})), ['500']);
                }
                for (const q of ['Doppelname', 'GND:998877-X', 'Gottfried Silbermann', 'Clavierist']) {
                    assert.equal((await search(q)).items[0].id,'F ');
                }
                assert.equal((await search('F ')).items[0].id,'F ');
                assert.equal((await search('f')).items[0].id,'f');
                assert.deepEqual(ids(await search('universitatsarchiv sonderstadt')),['J ']);
                assert.deepEqual(ids(await search('',{concept:'/vocab/test/1'})),['F ']);
                assert.deepEqual(ids(await search('',{family:'Resource'})),['500']);
                assert.equal((await search('no-such-record')).total,0);
                assert.equal((await vocabulary())[0].id,'/vocab/test/1');
                assert.equal((await search('',{offset:4,limit:1})).items[0].record_status,'snapshot_reference');
            """
            subprocess.run(["node","--input-type=module","-e",script], cwd=output,check=True)
