import hashlib
import json
from pathlib import Path
import tempfile
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import urlopen
import unittest

from ops.apache_loopback import apache
from ops.check_static_fallback import hit
from ops.render_static_fallback import API_NAMES, NORMAL, prepare, render
from materialize_graph_files import build_files
import test_materialize_graph_files as fixture_module


def sample_api(root, identifier, number, fingerprint):
    api = root / "api"
    api.mkdir()
    snapshot = api / "manifest.json"
    digest = hashlib.sha256(identifier.encode()).hexdigest()
    entry = {"id": identifier}
    inventory = {}
    for kind, name in API_NAMES.items():
        rel = f"entities/{digest[:2]}/{digest}/{name}"
        path = api / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({"id": identifier, "catalogue_edition": fingerprint}).encode()
        path.write_bytes(payload)
        entry[kind] = rel
        inventory[rel] = {"bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}
    snapshot.write_text(json.dumps({"format": "openMusiXplora-static-api/1", "edition": number,
                        "fingerprint": fingerprint, "entities": [entry], "files": inventory}))
    return snapshot, entry


class StaticFallbackTests(unittest.TestCase):
    def test_numbered_machine_routes_require_verified_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            root.chmod(0o755)
            fixture = fixture_module.DirectStaticGraphFilesTests()
            fixture.root = root
            pin = fixture.edition([" c0132 ", "A+&", "example"])
            (root / "index.html").touch()
            (root / "record.html").touch()
            snapshot, entry = sample_api(root, " c0132 ", 3, "fixture-graphs")
            api = snapshot.parent
            dest = root / "data"
            build_files(root, dest, pin)
            config = root / "config"
            ns = root / "www/musixplora"
            ns.mkdir(parents=True)
            static = root / "www/project/version/3"
            static.mkdir(parents=True)
            (static / "data").symlink_to(dest, target_is_directory=True)
            with apache(root) as port:
                base = f"http://127.0.0.1:{port}/project/version/3/"
                prepare(config, root, pin, base, snapshot, "api/", graph_tree=dest)
                self.assertEqual((config / "primary.htaccess").read_bytes(), NORMAL.read_bytes())
                (ns / ".htaccess").write_bytes((config / "portable.htaccess").read_bytes())
                status, location, _ = hit(port, "version/3/id/A%2B%26/cidoc-crm", "text/html")
                self.assertEqual(status, 303)
                self.assertEqual(location.lower(), (base + "data/cidoc-crm/A%2b%26.ttl").lower())
                with urlopen(location) as response:
                    self.assertEqual(response.read(), (dest / "cidoc-crm/A+&.ttl").read_bytes())
                status, missing, _ = hit(port, "version/3/id/absent", "text/turtle")
                self.assertEqual(status, 303)
                with self.assertRaises(HTTPError) as error:
                    urlopen(missing)
                self.assertEqual(error.exception.code, 404)
                error.exception.close()
                status, location, _ = hit(port, "version/3/id/A%2B%26", "application/json")
                self.assertEqual((status, location), (404, None))
                status, location, _ = hit(port, "version/3/id/A%2B%26", "application/ld+json")
                self.assertEqual((status, location), (404, None))
                status, location, _ = hit(port, "version/3/id/A%2B%26", "text/html")
                self.assertEqual(parse_qs(urlsplit(location).query), {"id": ["A+&"]})
                status, location, _ = hit(port, "version/3/id/%20c0132%20/json", "text/html")
                self.assertEqual((status, location), (303, base + "api/" + entry["json"]))
                status, location, _ = hit(port, "id/%20c0132%20/json", "application/json")
                self.assertEqual((status, location), (404, None))
            (dest / "cidoc-crm" / "A+&.ttl").write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "differs"):
                prepare(root / "not-eligible", root, pin, base, snapshot, "api/", graph_tree=dest)
            (api / entry["modon"]).write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "differs"):
                prepare(root / "bad-snapshot", root, pin, base, snapshot, "api/")


    def test_two_issued_editions_can_use_different_static_hosts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            root.chmod(0o755)
            configs = []
            for number in (3, 4):
                source = root / str(number)
                source.mkdir()
                fixture = fixture_module.DirectStaticGraphFilesTests()
                fixture.root = source
                fingerprint = "fixture-" + str(number)
                pin = fixture.edition(["ID"], number=number, fingerprint=fingerprint)
                (source / "index.html").touch()
                (source / "record.html").touch()
                snapshot, _ = sample_api(source, "ID", number, fingerprint)
                configs.append({"source": source, "pin": pin, "snapshot": snapshot, "snapshot_path": "api/",
                                "base": f"https://host{number}.example.org/version/{number}/"})
            namespace = root / "www/musixplora"
            namespace.mkdir(parents=True)
            (namespace / ".htaccess").write_text(render(**configs[1], current=True, additional_editions=[configs[0]]))
            with apache(root) as port:
                for path, host in (("version/3/id/ID", "host3"), ("version/4/id/ID", "host4"), ("id/ID", "host4")):
                    status, url, _ = hit(port, path, "application/json")
                    self.assertEqual(status, 303)
                    self.assertEqual(urlsplit(url).hostname, host + ".example.org")
                self.assertEqual(hit(port, "version/5/id/ID", "application/json")[0], 404)
            with self.assertRaisesRegex(ValueError, "distinct numbered"):
                render(**configs[1], current=True, additional_editions=[configs[1]])
