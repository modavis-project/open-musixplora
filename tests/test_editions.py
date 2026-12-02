"""Exercise an original citation before and after a second edition becomes current."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from datetime import date
from dataclasses import replace
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
import shutil
import tempfile
import threading
import unittest

from build_release import SCHEMA, pack
from catalogue import Catalogue, ORIGIN
from discovery import build
from editions import Edition, LiveRegistry, Registry, sha256
from ops.publication import bootstrap, publish, review, select
from server import Handler


class Quiet(Handler):
    def log_message(self, *args):
        pass


@contextmanager
def running(catalogue, registry):
    with ThreadingHTTPServer(("127.0.0.1", 0), Quiet) as httpd:
        httpd.catalogue = catalogue
        httpd.editions = registry
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()

        def request(path, *, method="GET", accept="application/json", extra=None):
            with closing(
                HTTPConnection("127.0.0.1", httpd.server_port, timeout=5)
            ) as conn:
                conn.request(
                    method,
                    path.removeprefix(ORIGIN),
                    headers={"Accept": accept, **(extra or {})},
                )
                response = conn.getresponse()
                return response.status, response.headers, response.read()

        try:
            yield request
        finally:
            httpd.shutdown()
            thread.join()


def write_json(path, obj):
    path.write_text(json.dumps(obj), encoding="utf-8")


def bundle(directory, generation, new_id=None):
    root = directory / ("candidate-" + str(generation))
    root.mkdir()
    downloads = root / "downloads"
    downloads.mkdir()
    base = "mxp-" + str(generation) * 16
    snapshot = "ps-" + str(generation) * 20
    label = "Example spelling " + str(generation)
    data = root / "public-data"
    data.mkdir()
    profile = {
        "id": "A b",
        "label": label,
        "type": "Person",
        "relationships_count": 0,
        "evidence_count": 1,
        "statements_count": 2,
        "identifiers_count": 0,
    }
    with closing(sqlite3.connect(root / "catalogue.sqlite")) as db, db:
        db.executescript(SCHEMA)
        db.execute(
            "CREATE TABLE vocabulary(id TEXT PRIMARY KEY,scheme TEXT,code TEXT,body BLOB NOT NULL)"
        )
        db.execute("insert into meta values ('release',?)", (base,))
        db.execute(
            "insert into entities values (?, ?, ?, 'master', ?)",
            ("A b", "Person", label, pack(profile)),
        )
        if new_id:
            added = {**profile, "id": new_id, "label": new_id}
            db.execute(
                "insert into entities values (?, 'Person', ?, 'master', ?)",
                (new_id, new_id, pack(added)),
            )
        row = {
            "id": "aa-0",
            "href": "/api/v1/evidence/aa-0",
            "collection": label,
            "source_row": 0,
        }
        db.execute("insert into items values ('A b','evidence',0,?)", (pack(row),))
        for n in (0, 1):
            statement = {
                "type": "name",
                "value": "/id/unchanged",
                "evidence": ["/api/v1/evidence/aa-0"],
            }
            db.execute(
                "insert into items values ('A b','statements',?,?)",
                (n, pack(statement)),
            )
        db.execute(
            "insert into evidence_catalogue values ('aa',?,?,1)",
            (label, str(generation) * 64),
        )
        db.execute(
            "insert into evidence_records values ('aa-0',?)", (str(generation) * 64,)
        )
    build(root)
    (downloads / "example.txt").write_text(label)

    def entry(folder, name):
        f = folder / name
        return {"name": name, "bytes": f.stat().st_size, "sha256": sha256(f)}

    write_json(
        downloads / "manifest.json",
        {"release": base, "files": [entry(downloads, "example.txt")]},
    )
    write_json(
        data / "place-snapshot.json",
        {"version": snapshot, "catalogue_release": base, "places": {}},
    )
    write_json(
        data / "place-snapshot-manifest.json",
        {
            "version": snapshot,
            "catalogue_release": base,
            "files": [entry(data, "place-snapshot.json")],
        },
    )
    write_json(
        root / "vocabulary-data.json",
        [
            {
                "id": "/vocab/test/1",
                "scheme": "test",
                "code": "1",
                "labels": {"en": label, "de": "Probe"},
            }
        ],
    )
    desc = Edition.read(root)
    write_json(
        root / "edition.json",
        {
            "id": desc.id,
            "number": generation,
            "issued": date(2026, 11, generation).isoformat(),
        },
    )
    final = root.rename(directory / desc.id)
    return final


NOTE = {"en": "Updated records.", "de": "Aktualisierte Datensätze."}


def staged(folder):
    archive = folder.parent
    candidate = archive / ".staged" / folder.name
    candidate.parent.mkdir(exist_ok=True)
    desc = json.loads((folder / "edition.json").read_bytes())
    folder.rename(candidate)
    (candidate / "edition.json").unlink()
    write_json(
        candidate / "candidate.json", {"id": candidate.name, "issued": desc["issued"]}
    )
    return candidate


class EditionTests(unittest.TestCase):
    def test_essay_redirects_and_language_switch_preserve_editions(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp)
            original = bundle(archive, 1)
            catalogue = Catalogue(original)
            bootstrap(archive, original.name)
            registry = Registry(catalogue, archive)
            with running(catalogue, registry) as request:
                for lang, slug, other, translation in (
                    ('de', 'instrumente-und-ihre-spuren', 'en', 'instruments-and-their-traces'),
                    ('en', 'instruments-and-their-traces', 'de', 'instrumente-und-ihre-spuren'),
                ):
                    base = '/' + lang + '/guides/'
                    alias = base + 'digital-music-cultures'
                    for prefix in ('', '/version/1'):
                        status, headers, _ = request(prefix + alias + '?source=bookmark')
                        self.assertEqual((status, headers['Location']), (308, prefix + base + slug + '?source=bookmark'))
                        status, headers, markup = request(prefix + base + slug)
                        self.assertEqual(status, 200)
                        self.assertEqual(headers['Content-Language'], lang)
                        self.assertIn(f'<link rel="canonical" href="{ORIGIN}{prefix}{base}{slug}">'.encode(), markup)
                        switch = prefix + '/' + other + '/guides/' + translation
                        self.assertIn(b'<span id="oldenburg" aria-hidden="true"></span><section', markup)
                        self.assertNotIn(b'href="#oldenburg"', markup)
                        self.assertIn(f'<a href="{switch}" class="switch"'.encode(), markup)
                        self.assertIn(f'hreflang="{other}" href="{ORIGIN}{switch}"'.encode(), markup)
                    status, headers, _ = request(alias + '?release=' + original.name)
                    self.assertEqual(status, 308)
                    self.assertEqual(headers['Location'], '/version/1' + base + slug + '?release=' + original.name)
                    status, headers, _ = request('/version/1/guides/digital-music-cultures', extra={'Accept-Language': lang})
                    self.assertEqual((status, headers['Location']), (302, '/version/1' + base + slug))
                    self.assertEqual(headers['Vary'], 'Accept-Language')

    def test_numbered_citation_after_successor(self):
        with tempfile.TemporaryDirectory() as tmp:
            archives = Path(tmp)
            original = bundle(archives, 1)
            first = Catalogue(original)
            bootstrap(archives, original.name)
            old = Registry(first, archives)
            with running(first, old) as request:
                status, _, raw = request("/api/v1/entities/A%20b")
                self.assertEqual(status, 200)
                citation = json.loads(raw)["links"]["citation"]
                self.assertEqual(citation, ORIGIN + "/version/1/id/A%20b")
            successor = bundle(archives, 2)
            staged(successor)
            publish(archives, successor.name, NOTE)
            second = Catalogue(successor)
            new = Registry(second, archives)
            with running(second, new) as request:

                def read(path):
                    status, _, raw = request(path)
                    self.assertEqual(status, 200, path)
                    return json.loads(raw)

                status, headers, _ = request(citation)
                self.assertEqual(status, 303)
                self.assertIn("<" + citation + '>; rel="cite-as"', headers["Link"])
                for representation in (
                    "/de/id/A%20b",
                    "/en/id/A%20b/statements",
                    "/api/v1/entities/A%20b",
                    "/api/v1/entities/A%20b.jsonld",
                ):
                    path = "/version/1" + representation
                    status, meta, raw = request(path)
                    self.assertEqual(status, 200, path)
                    self.assertIn("<" + citation + '>; rel="cite-as"', meta["Link"])
                    if representation.startswith(("/de/", "/en/")):
                        self.assertIn(
                            ('<link rel="cite-as" href="' + citation + '">').encode(),
                            raw,
                        )
                    unchanged, cached, _ = request(
                        path, extra={"If-None-Match": meta["ETag"]}
                    )
                    self.assertEqual(unchanged, 304)
                    self.assertEqual(cached["Link"], meta["Link"])
                for neutral, resource in (
                    ("/evidence/aa-0", "/api/v1/evidence/aa-0"),
                    ("/downloads", "/api/v1/release"),
                    ("/place-snapshot", "/api/v1/place-snapshot"),
                ):
                    code, redirected, _ = request("/version/1" + neutral)
                    self.assertEqual(code, 303)
                    self.assertEqual(redirected["Location"], "/version/1" + resource)
                    ref = "<" + ORIGIN + "/version/1" + neutral + '>; rel="cite-as"'
                    self.assertIn(ref, redirected["Link"])
                    self.assertIn(ref, request("/version/1" + resource)[1]["Link"])
                error, fields, _ = request("/version/1/api/v1/entities/missing")
                self.assertEqual(error, 404)
                self.assertNotIn("cite-as", fields.get("Link", ""))
                prefix = "/version/1"
                fingerprint = "/version/" + old.active.id
                self.assertEqual(headers["Location"], prefix + "/api/v1/entities/A%20b")
                for path in (
                    fingerprint + "/id/A%20b",
                    "/id/A%20b?release=1",
                    "/id/A%20b?release=" + old.active.id,
                    "/vocab/test/1?release=" + old.active.id,
                    "/citation?release=" + old.active.id,
                ):
                    self.assertTrue(
                        request(path)[1]["Location"].startswith(prefix + "/"), path
                    )
                doc = read(headers["Location"])
                self.assertEqual(doc["label"], "Example spelling 1")
                self.assertEqual(doc["catalogue_edition"], old.active.id)
                self.assertEqual(doc["links"]["citation"], citation)
                for source in (prefix, fingerprint):
                    status, old_headers, raw = request(
                        source + "/api/v1/entities/A%20b"
                    )
                    self.assertEqual(status, 200)
                    self.assertEqual(json.loads(raw), doc)
                    self.assertEqual(old_headers["X-Catalogue-Edition"], old.active.id)
                    self.assertEqual(
                        old_headers["Content-Location"],
                        prefix + "/api/v1/entities/A%20b",
                    )
                self.assertEqual(
                    read(fingerprint + "/openapi.json")["servers"],
                    [{"url": ORIGIN + prefix}],
                )
                self.assertEqual(
                    read("/openapi.json")["servers"][1]["variables"]["edition"][
                        "default"
                    ],
                    "2",
                )
                self.assertEqual(
                    read("/api/v1/entities/A%20b")["links"]["citation"],
                    ORIGIN + "/version/2/id/A%20b",
                )
                self.assertEqual(
                    read("/api/v1/entities/A%20b")["label"], "Example spelling 2"
                )
                self.assertEqual(
                    read("/api/v1/entities/A%20b?release=" + first.release)["links"][
                        "evidence"
                    ],
                    doc["links"]["evidence"],
                )
                self.assertEqual(
                    read("/version/" + first.release + "/api/v1/entities/A%20b")[
                        "links"
                    ]["citation"],
                    citation,
                )
                self.assertEqual(read(doc["links"]["release"])["edition"]["number"], 1)
                self.assertEqual(
                    read(doc["links"]["release"])["edition"]["issued"], "2026-11-01"
                )
                sources = read(doc["links"]["evidence"])["items"]
                self.assertEqual(sources[0]["href"], prefix + "/api/v1/evidence/aa-0")
                self.assertEqual(
                    read(sources[0]["href"])["source_row_sha256"], "1" * 64
                )
                page = read(doc["links"]["statements"] + "?limit=1")
                self.assertTrue(page["next"].startswith(prefix))
                self.assertEqual(
                    read(page["next"])["items"][0]["value"], "/id/unchanged"
                )
                self.assertEqual(
                    read(prefix + "/api/v1/vocab/test/1")["labels"]["en"],
                    "Example spelling 1",
                )
                self.assertEqual(
                    read(prefix + "/api/v1/place-snapshot")["version"],
                    old.active.supplement,
                )
                item = read(prefix + "/api/v1/release")["distributions"][0]
                self.assertEqual(request(item["url"])[2], b"Example spelling 1")
                ld = read(prefix + "/api/v1/entities/A%20b.jsonld")
                self.assertEqual(ld["@id"], ORIGIN + "/id/A%20b")
                self.assertEqual(ld["schema:mainEntityOfPage"]["@id"], citation)
                self.assertIn(prefix, ld["collection"][0])
                # The current and retained editions have separate request-local data indexes.
                urls = [prefix + "/api/v1/vocab/test/1", "/api/v1/vocab/test/1"] * 4
                with ThreadPoolExecutor(4) as pool:
                    self.assertEqual(
                        [d["labels"]["en"] for d in pool.map(read, urls)],
                        ["Example spelling 1", "Example spelling 2"] * 4,
                    )
                for path in [
                    "/version/0/id/A%20b",
                    "/version/01/id/A%20b",
                    "/version/3/id/A%20b",
                    "/version/1/api/v1/entities/A%20b?release=2",
                    "/version/unknown/api/v1/entities/A%20b",
                    "/version//api/v1/entities/A%20b",
                    "/version/unknown/id/A%20b",
                    "/version/unknown/de/id/A%20b",
                    "/version/unknown/en/id/A%20b",
                    "/api/v1/entities/A%20b?release=",
                    "/de/id/A%20b?release=unknown",
                    prefix + "/api/v1/entities/A%20b?release=" + second.release,
                ]:
                    self.assertEqual(request(path)[0], 404)
                for lang in ("en", "de"):
                    status, headers, html = request(prefix + "/" + lang + "/id/A%20b")
                    self.assertEqual(status, 200)
                    self.assertEqual(
                        headers["Content-Location"], prefix + "/" + lang + "/id/A%20b"
                    )
                    self.assertIn(
                        (prefix + "/" + lang + "/id/A%20b/evidence").encode(), html
                    )
                    archived = (
                        "Archivierte Datenausgabe: 1 (1. November 2026)"
                        if lang == "de" else "Archived edition: 1 (1 November 2026)"
                    )
                    self.assertIn(archived.encode(), html)
                    self.assertIn(f'href="/{lang}/id/A%20b" data-current'.encode(), html)
                    current = request("/version/2/" + lang + "/id/A%20b")[2]
                    label = "Aktuelle Datenausgabe: 2" if lang == "de" else "Current edition: 2"
                    self.assertIn(f'<div class="edition-context"><span>{label}'.encode(), current)
                    source_page = request(prefix + "/" + lang + "/evidence/aa-0")
                    self.assertEqual(source_page[0], 200)
                    self.assertIn(("1" * 64).encode(), source_page[2])
                self.assertEqual(request("/en/contribute")[0], 404)
                self.assertEqual(request("/en/contribute", method="POST")[0], 405)
                register = read("/api/v1/editions")
                self.assertEqual(register["current"], new.active.id)
                self.assertEqual(
                    [(e["number"], e["url"], e["html"]) for e in register["editions"]],
                    [
                        (2, "/version/2/api/v1/release", "/version/2/downloads"),
                        (1, "/version/1/api/v1/release", "/version/1/downloads"),
                    ],
                )

    def test_bilingual_history_distinguishes_data_files_and_quarterly_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp)
            root = bundle(archive, 1)
            cat = Catalogue(root)
            bootstrap(archive, root.name)
            registry = Registry(cat, archive)
            package_id = "ed-" + "b" * 20
            revision = {
                "id": package_id,
                "issued": "2026-11-02",
                "note": {"de": "Neue Kompression", "en": "New compression"},
            }
            item = replace(
                registry.active,
                note={"de": "Erster Datenstand", "en": "Initial dataset"},
                package_revisions=(revision,),
            )
            registry.active = registry.editions[item.id] = item
            registry.reviews = [
                {
                    "edition": item.id,
                    "date": "2027-02-01",
                    "result": "unchanged",
                    "note": {"en": "No new material", "de": "Keine neuen Quellen"},
                }
            ]
            with running(cat, registry) as request:
                for lang, names in (
                    (
                        "de",
                        (
                            "Erster Datenstand",
                            "Neue Kompression",
                            "Keine neuen Quellen",
                            "1. Februar 2027",
                        ),
                    ),
                    (
                        "en",
                        (
                            "Initial dataset",
                            "New compression",
                            "No new material",
                            "1 February 2027",
                        ),
                    ),
                ):
                    status, _, page = request("/version/1/" + lang + "/downloads")
                    self.assertEqual(status, 200)
                    for text in names:
                        self.assertIn(text.encode(), page)
                    self.assertIn(
                        (
                            "/version/1/packages/"
                            + package_id
                            + "/downloads/manifest.json"
                        ).encode(),
                        page,
                    )
                    self.assertIn(b'<meta name="z.versionNumber" content="1">', page)

    def test_registration_required_for_a_public_number(self):
        with tempfile.TemporaryDirectory() as tmp:
            archives = Path(tmp)
            original = bundle(archives, 1)
            catalogue = Catalogue(original)
            unregistered = Registry(catalogue)
            with running(catalogue, unregistered) as request:
                citation = json.loads(request("/api/v1/entities/A%20b")[2])["links"][
                    "citation"
                ]
                self.assertEqual(
                    citation, ORIGIN + "/version/" + original.name + "/id/A%20b"
                )
                self.assertEqual(request("/version/1/id/A%20b")[0], 404)
                self.assertEqual(request(citation)[0], 303)
            successor = bundle(archives, 2)
            # No directory, including one with a legacy descriptor, self-publishes.
            with self.assertRaises(FileNotFoundError):
                Registry(Catalogue(successor), archives)
            for broken in (
                {"1": successor.name},
                {"9": original.name},
                {"01": original.name},
                [],
            ):
                write_json(archives / "numbers.json", broken)
                with self.assertRaisesRegex(ValueError, "Lost or rebound"):
                    bootstrap(archives, original.name)
            write_json(archives / "numbers.json", {"1": original.name})
            bootstrap(archives, original.name)
            registry = Registry(Catalogue(successor), archives)
            self.assertEqual(registry.resolve("1").id, original.name)
            for key in ("2", successor.name):
                with self.assertRaises(KeyError):
                    registry.resolve(key)

    def test_shared_component_requires_first_registration(self):
        with tempfile.TemporaryDirectory() as tmp:
            archives = Path(tmp)
            original = bundle(archives, 1)
            successor = bundle(archives, 2)
            # Same base files, newer place/vocabulary version.
            for name in ("manifest.json", "example.txt"):
                (successor / "downloads" / name).write_bytes(
                    (original / "downloads" / name).read_bytes()
                )
            for name in ("catalogue.sqlite", "discovery.sqlite"):
                (successor / name).write_bytes((original / name).read_bytes())
            desc = Edition.read(successor)
            write_json(
                successor / "edition.json",
                {"id": desc.id, "number": 2, "issued": "2026-11-02"},
            )
            successor = successor.rename(archives / desc.id)
            current = Catalogue(successor)
            write_json(archives / "aliases.json", {desc.base: original.name})
            bootstrap(archives, successor.name, [original.name])
            registry = Registry(current, archives)
            self.assertEqual(registry.active.id, successor.name)
            self.assertEqual(registry.resolve(desc.base).id, original.name)

    def test_live_replicas_staging_publication_and_default_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            archives = Path(tmp)
            first = bundle(archives, 1)
            bootstrap(archives, first.name)
            cat = Catalogue(first)
            with (
                running(cat, LiveRegistry(cat, archives)) as primary,
                running(cat, LiveRegistry(cat, archives)) as mirror,
            ):
                second = staged(bundle(archives, 2, new_id="new-2"))
                for get in (primary, mirror):
                    self.assertEqual(
                        json.loads(get("/api/v1/editions")[2])["current"], first.name
                    )
                    self.assertEqual(get("/version/2/id/new-2")[0], 404)
                    self.assertEqual(
                        get("/version/" + second.name + "/id/new-2")[0], 404
                    )
                    self.assertEqual(get("/id/new-2")[0], 404)
                publish(archives, second.name, NOTE)
                for get in (primary, mirror):
                    self.assertEqual(
                        json.loads(get("/api/v1/release")[2])["edition"]["id"],
                        second.name,
                    )
                    self.assertEqual(get("/version/2/id/new-2")[0], 303)
                select(archives, first.name)
                review(archives, "2027-02-20", NOTE)
                for get in (primary, mirror):
                    register = json.loads(get("/api/v1/editions")[2])
                    self.assertEqual(register["current"], first.name)
                    self.assertEqual(register["reviews"][0]["note"], NOTE)
                    self.assertEqual(
                        [x["number"] for x in register["editions"]], [2, 1]
                    )
                    self.assertEqual(get("/version/1/id/new-2")[0], 404)
                    for path in (
                        "/id/new-2",
                        "/de/id/new-2",
                        "/api/v1/entities/new-2",
                        "/api/v1/entities/new-2.jsonld",
                        "/api/v1/entities/new-2/evidence",
                    ):
                        status, headers, _ = get(path)
                        self.assertEqual(status, 302, path)
                        self.assertEqual(headers["Location"], "/version/2" + path)
                    self.assertEqual(get("/api/v1/entities/never-issued")[0], 404)

                # Repackaging edition 1 after edition 2 added an ID keeps both original packages.
                staged_package = archives / ".staged" / "repacked"
                shutil.copytree(first, staged_package)
                (staged_package / "edition.json").unlink()
                manifest_path = staged_package / "downloads/manifest.json"
                manifest = json.loads(manifest_path.read_bytes())
                entry = manifest["files"][0]
                data_file = staged_package / "downloads" / entry["name"]
                data_file.write_text("alternate delivery")
                entry.update(bytes=data_file.stat().st_size, sha256=sha256(data_file))
                write_json(manifest_path, manifest)
                ident = Edition.read(staged_package).id
                staged_package = staged_package.rename(staged_package.with_name(ident))
                write_json(staged_package / "candidate.json", {"id": ident})
                publish(archives, ident, NOTE)
                for get in (primary, mirror):
                    register = json.loads(get("/api/v1/editions")[2])
                    self.assertEqual(len(register["editions"]), 2)
                    pkg = register["editions"][1]["package_revisions"][0]
                    self.assertEqual(pkg["id"], ident)
                    self.assertEqual(json.loads(get(pkg["manifest"])[2]), manifest)
                    self.assertEqual(
                        get(pkg["manifest"].replace("manifest.json", "example.txt"))[2],
                        b"alternate delivery",
                    )
                    self.assertEqual(
                        get("/version/1/downloads/example.txt")[2],
                        b"Example spelling 1",
                    )
                    self.assertEqual(
                        get("/packages/" + ident + "/downloads/manifest.json")[0], 404
                    )
                    self.assertEqual(
                        get(
                            "/version/2/packages/" + ident + "/downloads/manifest.json"
                        )[0],
                        404,
                    )
