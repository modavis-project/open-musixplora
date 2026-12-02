import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from urllib.error import HTTPError
from urllib.parse import urljoin, quote
from urllib.request import urlopen

from materialize_graph_files import build_files
from ops.api_aliases import aliases, json_bytes, NAMES
from ops.apache_loopback import apache
from ops.check_static_fallback import hit
from ops.render_static_fallback import MAX_LITERAL_IDS, render
from public_identifiers import public_id
import test_materialize_graph_files as fixture_module


class CompleteApiAliasesTests(unittest.TestCase):
    def test_compact_rules_exact_coverage_and_working_links_at_new_locations(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            root.chmod(0o755)
            site = root / "www/static/version/3"
            site.mkdir(parents=True)
            ids = sorted([" c+& ", "A"] + [f"p{n:04}" for n in range(MAX_LITERAL_IDS)])
            fixture = fixture_module.DirectStaticGraphFilesTests()
            fixture.root = site
            pin = fixture.edition(ids)
            (site / "index.html").touch()
            (site / "record.html").touch()
            api = site / "api"
            members = {}

            def store(name, value):
                path = api / name
                path.parent.mkdir(parents=True, exist_ok=True)
                data = json_bytes(value)
                path.write_bytes(data)
                members[name] = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}

            store("resources/aa/term.json", {"value": "documented"})
            rows = []
            for ident in ids:
                key = hashlib.sha256(ident.encode()).hexdigest()
                directory = f"entities/{key[:2]}/{key}/"
                row = {"id": ident}
                note = "../../../resources/aa/term.json"
                profile = {"id": ident, "catalogue_edition": "fixture-graphs",
                           "links": {"self": "record.json", "relationships": "relationships-1.json",
                                     "html": "../../../../record.html?id=" + quote(ident, safe="")},
                           "classifications": [{"controlled_term": {"id": "https://example.org/term",
                                                   "url": note}, "evidence": [note], "value": "record.json"}]}
                store(directory + "relationships-1.json", {"items": []})
                for kind, filename in NAMES.items():
                    row[kind] = directory + filename
                    value = profile if kind == "json" else {"@id": public_id(ident), "@context": {"x": "https://example.org/"}}
                    store(row[kind], value)
                rows.append(row)
            manifest = api / "manifest.json"
            def update(entries):
                manifest.write_bytes(json_bytes({"format": "openMusiXplora-static-api/1", "edition": 3,
                    "fingerprint": "fixture-graphs", "entities": entries, "files": members}))
            update(rows)
            alias = api / "by-id"
            graphs = site / "data"
            with self.assertRaisesRegex(ValueError, "too large"):
                render(site, pin, "https://example.org/version/3/", manifest, "api/")
            coverage = aliases(site, manifest, alias, pin, build=True)
            self.assertEqual(coverage, aliases(site, manifest, alias, pin))
            self.assertEqual(coverage["records"], len(ids))
            build_files(site, graphs, pin)
            workspace = root / "www/musixplora"
            workspace.mkdir()
            with apache(root) as port:
                base = f"http://127.0.0.1:{port}/static/version/3/"
                rules = render(site, pin, base, manifest, "api/", graph_tree=graphs, alias_tree=alias)
                self.assertNotIn("p0000", rules)
                self.assertLess(len(rules.splitlines()), 55)
                (workspace / ".htaccess").write_text(rules)
                pid = "version/3/id/" + quote(ids[0], safe="")
                for accept in ["application/json", "application/ld+json"]:
                    status, target, _ = hit(port, pid, accept)
                    self.assertEqual(status, 303)
                    with urlopen(target) as response:
                        body = json.load(response)
                    if accept == "application/ld+json":
                        self.assertEqual(body["@id"], public_id(ids[0]))
                        self.assertEqual((alias/"jsonld"/(ids[0]+".jsonld")).read_bytes(), (api/rows[0]["jsonld"]).read_bytes())
                    else:
                        self.assertEqual(body["id"], ids[0])
                        claim = body["classifications"][0]
                        self.assertEqual(claim["value"], "record.json")
                        self.assertEqual(claim["controlled_term"]["id"], "https://example.org/term")
                        for path in (claim["evidence"][0], claim["controlled_term"]["url"]):
                            with urlopen(urljoin(target, path)) as term:
                                self.assertEqual(json.load(term), {"value": "documented"})
                        with urlopen(urljoin(target, body["links"]["relationships"])) as page:
                            self.assertEqual(json.load(page), {"items": []})
                        self.assertEqual(urljoin(target, body["links"]["html"]), base + "record.html?id=" + quote(ids[0], safe=""))
                for k in ("json", "jsonld", "modon", "cidoc-crm"):
                    status, target, _ = hit(port, "version/3/id/absent/" + k, "*/*")
                    self.assertEqual(status, 303)
                    with self.assertRaises(HTTPError) as err:
                        urlopen(target)
                    self.assertEqual(err.exception.code, 404)
                    err.exception.close()
            (alias / "json" / "A.json").write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "differs"):
                render(site, pin, "https://example.org/version/3/", manifest, "api/", graph_tree=graphs, alias_tree=alias)
            update(list(reversed(rows)))
            with self.assertRaisesRegex(ValueError, "source order"):
                aliases(site, manifest, root / "wrong-order", pin, build=True)
            self.assertFalse((root / "wrong-order").exists())
