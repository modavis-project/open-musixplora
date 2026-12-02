"""All compatibility routes select real edition files underneath the static project."""
import json
import os
from pathlib import Path
from shutil import which
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from static_routes import FORMAT, generate


def edition(number):
    return {"number": number, "id": "ed-" + str(number) * 20, "issued": "2026-11-20"}


class GatewayTests(unittest.TestCase):
    def test_inconsistent_register_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            for invalid in ([], [edition(1), edition(1)], [dict(edition(1), number="1")],
                            [dict(edition(1), issued="2026-11-31")], [dict(edition(1), id="arbitrary")]):
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    generate(temp, invalid)
            with self.assertRaises(ValueError):
                generate(temp, edition(1), current=2)
            self.assertEqual(list(Path(temp).iterdir()), [])

    @unittest.skipUnless(which("node"), "Node is needed to exercise the browser route adapter")
    def test_nested_project_and_edition_pins(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            register = generate(root, [edition(1), edition(2)])
            self.assertEqual(register, json.loads((root / "editions.json").read_text()))
            for name in ("index.html", "record.html", "resolve.html", "404.html"):
                self.assertNotIn("__", (root / name).read_text())
            script = r"""
                import assert from 'node:assert/strict';
                import {readFileSync} from 'node:fs';
                import {resolveStatic} from './routes.mjs';
                const register = JSON.parse(readFileSync('editions.json'));
                const base = new URL('https://host.test/an/arbitrary/project/');
                const resolve = address => resolveStatic(new URL(address, base), base, register);
                const check = (address, target) => assert.equal(resolve(address).href, new URL(target,base).href);
                check('', 'version/2/index.html');
                check('record.html', 'version/2/record.html');
                check('mxp/f0394', 'version/2/record.html?id=f0394');
                check('version/1/resolve/B2817', 'version/1/record.html?id=B2817');
                check('record.html?edition=1&lang=en&id=c0132%20','version/1/record.html?lang=en&id=c0132+');
                check('resolve.html?lang=de&evidence=ab%2Fc%26d','version/2/record.html?lang=de&evidence=ab%2Fc%26d');
                check('version/ed-' + '1'.repeat(20) + '/de/id/%20p2190','version/1/record.html?lang=de&id=+p2190');
                check('en/id/c0132%20','version/2/record.html?lang=en&id=c0132+');
                check('version/1/evidence/ref.20','version/1/record.html?evidence=ref.20');
                check('de/search?q=Silbermann&type=Person','version/2/index.html?lang=de&view=search&q=Silbermann&family=Person');
                check('version/1/de/vocab/family/001','version/1/index.html?lang=de&view=vocabulary&concept=%2Fvocab%2Ffamily%2F001');
                check('vocab?q=instrument','version/2/index.html?view=vocabulary&q=instrument');
                check('citation','version/2/index.html?view=edition#citation');
                check('index.html?view=edition#downloads','version/2/index.html?view=edition#downloads');
                check('record.html?id=https%3A%2F%2Fexternal.test%2F','version/2/record.html?id=https%3A%2F%2Fexternal.test%2F');
                for(const bad of ['version/3/id/abc','version/1/fr/id/abc','version/01/id/abc','version/1/id/a?edition=2',
                    'index.html?lang=xx','record.html?edition=','resolve.html?id=&evidence=abc','record.html?edition=2&edition=1',
                    'version/1/id/a%2Fb','version/1/api/v1/records/a','citation?release=old','https://external.test/id/a',
                    '/outside/id/a','en/id/a?lang=de','404.html', 'id/a/anything','unknown', 'id/%zz']) {
                    assert.throws(()=>resolve(bad),bad);
                }
            """
            subprocess.run(["node", "--input-type=module", "-e", script], cwd=root, check=True)

    def test_quarterly_archive_register_installed_last(self):
        previous = dict(edition(1), projectPath="/open-musixplora-edition-1/")
        latest = dict(edition(2), issued="2027-02-20")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "site"
            register = generate(root, edition(1))
            install_order = []
            replace = os.replace

            def fail_before_commit(source, target):
                install_order.append(target.name)
                if target.name == "404.html":
                    raise OSError("Interrupted copy")
                replace(source, target)

            with patch("static_routes.os.replace", side_effect=fail_before_commit), self.assertRaises(OSError):
                generate(root, [previous, latest])
            self.assertNotIn("editions.json", install_order)
            self.assertEqual(json.loads((root / "editions.json").read_text()), register)
            config = {"current": 2, "editions": [previous, latest]}
            operator = root.parent / "operator.json"
            operator.write_text(json.dumps(config))
            script = Path(__file__).resolve().parents[1] / "static_routes.py"
            subprocess.run([sys.executable, script, operator, root], check=True)
            self.assertEqual(json.loads((root / "editions.json").read_text()), {**config, "format": FORMAT})
            self.assertIn('href="./version/2/index.html"', (root / "index.html").read_text())

    def test_archive_project_path_is_a_local_directory(self):
        invalid = ["//other.test/", "https://example.test/a/", "/../other/", "/a/./b/",
                   "/a/..%2f", "/a/%2e%2e/a/", "/a//b/", "/a/?q=1", "/a/#fragment",
                   "/a\\other/", "relative/project/", "/missing-trailing-slash", "/a/\n", None]
        with tempfile.TemporaryDirectory() as temp:
            for path in invalid:
                with self.subTest(path=path), self.assertRaises(ValueError):
                    generate(temp, [dict(edition(1), projectPath=path), edition(2)])
            with self.assertRaises(ValueError):
                generate(temp, dict(edition(1), projectPath="/archived/"))
            self.assertEqual(list(Path(temp).iterdir()), [])

    @unittest.skipUnless(which("node"), "Node is needed to exercise the browser route adapter")
    def test_new_and_archived_editions_resolve_to_their_own_files(self):
        with tempfile.TemporaryDirectory() as temp:
            host = Path(temp)
            main = host / "open-musixplora"
            archive_path = "/museum/open-musixplora-edition-1/"
            first = dict(edition(1), projectPath=archive_path)
            second = dict(edition(2), issued="2027-02-20")
            generate(main, [first, second], current=2)
            for project, row in ((host / archive_path.strip("/"), first), (main, second)):
                dest = project / "version" / str(row["number"])
                dest.mkdir(parents=True)
                for file in ("index.html", "record.html"):
                    (dest / file).write_text(row["issued"])
            script = r"""
                import assert from 'node:assert/strict';
                import {readFileSync} from 'node:fs';
                import {join} from 'node:path';
                import {resolveStatic} from './routes.mjs';
                const register = JSON.parse(readFileSync('editions.json'));
                const site = new URL('http://host.test/open-musixplora/');
                const old = register.editions[0], current = register.editions[1];
                function resolve(address, reg=register) { return resolveStatic(new URL(address, site),site,reg); }
                for(const url of ['record.html?edition=1&id=c0132%20','version/1/en/id/c0132%20',
                        'version/'+old.id+'/record.html?id=c0132%20',
                        'record.html?edition=1&id=c0132%20&projectPath=https://untrusted.test/']) {
                    const target=resolve(url);
                    assert.equal(target.origin,site.origin);
                    assert.equal(target.pathname,old.projectPath+'version/1/record.html');
                    assert.equal(target.searchParams.get('id'),'c0132 ');
                    assert.equal(readFileSync(join('..',target.pathname),'utf8'),'2026-11-20');
                }
                const now=resolve('index.html?projectPath=/elsewhere/');
                assert.equal(now.pathname,site.pathname+'version/2/index.html');
                assert.equal(readFileSync(join('..',now.pathname),'utf8'),'2027-02-20');
                for(const path of ['//example.test/', 'https://example.test/a/','/archive/../elsewhere/',
                        '/a/%2f/','/a/./b/','/a/\\elsewhere/','/a//b/','/a/#frag','/a/?q=1','/a/\n',null]) {
                    assert.throws(()=>resolve('record.html?edition=1&id=x',{
                         ...register, editions:[{...old,projectPath:path},current]}));
                }
                assert.throws(()=>resolve('index.html',{...register,editions:[old,{...current,projectPath:'/elsewhere/'}]}));
            """
            subprocess.run(["node", "--input-type=module", "-e", script], cwd=main, check=True)
