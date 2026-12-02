"""Prove supplemental PID resolution and the complete cursor chain for every place role."""

from collections import defaultdict
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import threading
import unittest
from urllib.parse import parse_qs, quote, urlencode, urlsplit

from catalogue import Catalogue, ORIGIN, public_id
from editions import Registry, selected
import snapshot_access
from server import Handler


class LocalHandler(Handler):
    def log_message(self, fmt, *args):
        pass


@unittest.skipUnless(
    os.environ.get("MXP_CATALOGUE_SQLITE"), "Requires the two sealed catalogue indexes"
)
class SnapshotAccessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalogue = Catalogue(Path(os.environ["MXP_CATALOGUE_SQLITE"]).parent)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), LocalHandler)
        cls.server.catalogue = cls.catalogue
        cls.server.editions = Registry(cls.catalogue, os.environ.get("OPENMXP_ARCHIVES"))
        with selected(cls.server.editions.active):
            cls.data = snapshot_access.snapshot()
        cls.server.trust_proxy = False
        cls.server.public_origin = "http://127.0.0.1:" + str(cls.server.server_port)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.missing = defaultdict(list)
        for place_id, place in cls.data["places"].items():
            for group in place["role_groups"]:
                for member in group["members"]:
                    if member["catalogue_status"] == "unresolved":
                        cls.missing[member["id"]].append(
                            (place_id, group["source_code"], member)
                        )

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join()
        cls.server.server_close()

    def request(self, path, accept="application/json", language="en"):
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            connection.request(
                "GET", path, headers={"Accept": accept, "Accept-Language": language}
            )
            response = connection.getresponse()
            body = response.read()
            return response.status, response.headers, body
        finally:
            connection.close()

    def application_json(self, path):
        status, headers, body = self.request(path)
        self.assertEqual(status, 200, path)
        self.assertEqual(headers.get_content_type(), "application/json", path)
        return json.loads(body)

    def test_bidirectional_place_access_and_provenance(self):
        root = "/version/1"
        person = "/api/v1/entities/b2834"
        profile = self.application_json(root + person)
        references = [row["place"] for row in profile["places"]]
        self.assertEqual(len(references), 9)
        self.assertEqual(sum(row["binding"] == "source_attested" for row in references), 4)
        self.assertEqual(references[0]["id"], "1010179")
        self.assertEqual(references[0]["binding"], "exact_name")
        self.assertNotIn("evidence", references[0])
        self.assertEqual(references[1]["evidence"], [root + "/api/v1/place-snapshot/places/1002533"])
        statements = self.application_json(root + person + "/statements?limit=100")
        self.assertEqual([row["place"] for row in statements["items"] if row["category"] == "place"], references)
        status, _, page = self.request(root + "/de/id/b2834", accept="text/html")
        self.assertEqual(status, 200)
        for ident in {row["id"] for row in references}:
            target = root + "/de/id/" + ident
            self.assertIn(f'href="{target}"'.encode(), page)
            self.assertEqual(self.request(target, accept="text/html")[0], 200)

        profile = self.application_json(root + "/api/v1/entities/a0003")
        mons = next(row for row in profile["places"] if row["label"] == "Mons")
        self.assertNotIn("place", mons)

    def test_event_place_dates_and_property_event(self):
        root = "/version/1"
        status, _, page = self.request(root + "/de/id/6003060/statements", accept="text/html")
        self.assertEqual(status, 200)
        self.assertIn(b'href="/version/1/de/id/1002683">Erfurt</a>', page)
        self.assertIn("1965 – 1966".encode(), page)
        original = self.application_json(root + "/api/v1/entities/6003059")
        self.assertTrue(any(
            row.get("place_label") == "Dresden, Leipzig" and "place" not in row
            for row in original["facts"]
        ))
        status, _, page = self.request(root + "/de/id/4010004/statements?limit=100", accept="text/html")
        self.assertEqual(status, 200)
        self.assertIn(b'href="/version/1/de/id/6016036">', page)
        self.assertEqual(self.request(root + "/de/id/6016036", accept="text/html")[0], 200)

    def test_every_attested_original_id_and_reverse_link(self):
        self.assertEqual(962, len(self.missing))
        edition = self.application_json("/api/v1/release")["edition"]
        self.assertEqual(edition["catalogue"], self.catalogue.release)
        self.assertEqual(edition["place_snapshot"], self.data["version"])
        self.assertRegex(edition["id"], r"^ed-[0-9a-f]{20}$")
        selector = str(edition["number"] or edition["id"])
        seen = 0
        for ident, assertions in self.missing.items():
            with self.subTest(identifier=ident), selected(self.server.editions.active):
                record = snapshot_access.record(self.catalogue, ident)
                self.assertEqual(record["id"], ident)
                self.assertEqual(record["url"], public_id(ident))
                self.assertEqual(record["type"], "Entity")
                self.assertEqual(record["record_status"], "snapshot_reference")
                self.assertIn(record["label"], {m["label"] for _, _, m in assertions})
                self.assertEqual(record["dataset_version"], self.data["version"])
                citation = ORIGIN + "/version/" + selector + "/id/" + quote(ident, safe="")
                expected = {
                    **record, "catalogue_edition": edition["id"],
                    "links": {**record["links"], "citation": citation},
                }
                if edition["number"] is not None:
                    expected["links"]["ontology"] = ORIGIN + "/version/" + selector + record["links"]["self"] + "/ontology"
                    graph_root = ORIGIN + "/version/" + selector + "/data/"
                    encoded_id = quote(ident, safe="")
                    expected["links"]["modon"] = graph_root + "modon/" + encoded_id + ".jsonld"
                    expected["links"]["cidoc-crm"] = graph_root + "cidoc-crm/" + encoded_id + ".ttl"
                self.assertEqual(self.application_json(record["links"]["self"]), expected)
                reverse = self.application_json(record["links"]["place_snapshot"])
                self.assertEqual(reverse["id"], ident)
                self.assertEqual(reverse["version"], self.data["version"])
                self.assertEqual(
                    [
                        (r["place_id"], r["role"]["source_code"], r["member"])
                        for r in reverse["items"]
                    ],
                    assertions,
                )
                seen += len(reverse["items"])
        self.assertEqual(seen, 1423)

    def test_complete_cursors_from_24_place_responses(self):
        version = self.data["version"]
        total = 0
        group_count = 0
        page_count = 0
        for place_id, place in self.data["places"].items():
            exposed = self.application_json(
                "/api/v1/place-snapshot/places/" + quote(place_id, safe="")
            )
            for group, expected in zip(
                exposed["role_groups"], place["role_groups"], strict=True
            ):
                code = expected["source_code"]
                self.assertEqual(group["source_code"], code)
                self.assertEqual(group["count"], len(expected["members"]))
                members = []
                url = group["members_url"] + "&limit=100"
                visited = set()
                while url:
                    self.assertNotIn(url, visited)
                    visited.add(url)
                    params = parse_qs(urlsplit(url).query)
                    self.assertEqual(params["group"], [code])
                    result = self.application_json(url)
                    self.assertEqual(result["version"], version)
                    self.assertEqual(result["group"]["source_code"], code)
                    self.assertEqual(result["total"], group["count"])
                    members.extend(result["items"])
                    url = result.get("next")
                    if url:
                        next_query = parse_qs(urlsplit(url).query)
                        self.assertEqual(next_query["version"], [version])
                        self.assertEqual(next_query["cursor"], [str(len(members))])
                self.assertEqual(members, expected["members"])
                total += len(members)
                group_count += 1
                page_count += len(visited)
        stored_groups = [
            group for place in self.data["places"].values() for group in place["role_groups"]
        ]
        self.assertEqual(total, self.data["counts"]["distinct_role_memberships"])
        self.assertEqual(group_count, len(stored_groups))
        self.assertEqual(
            page_count,
            sum(max(1, (len(group["members"]) + 99) // 100) for group in stored_groups),
        )

    def test_canonical_place_shows_dated_source_membership_groups(self):
        edition = self.application_json("/api/v1/release")["edition"]
        version = "/version/" + str(edition["number"] or edition["id"])
        ident = "1002679"
        role = "3."
        for prefix, lang, title in (
            ("", "de", "Überlieferte Ortsbezüge"),
            (version, "en", "Recorded place associations"),
        ):
            with self.subTest(language=lang):
                home = prefix + "/" + lang
                status, _, body = self.request(home + "/id/" + ident, "text/html")
                self.assertEqual(status, 200)
                page = body.decode()
                self.assertIn("<h1>Leipzig</h1>", page)
                self.assertIn(title, page)
                snapshot = home + "/place-snapshot/places/" + ident
                self.assertIn('href="' + snapshot + '"', page)
                members = snapshot + "/members?group=" + role
                self.assertIn('href="' + members + '"', page)
                self.assertEqual(self.request(members, "text/html")[0], 200)

    def test_native_resolver_negotiation_and_denials(self):
        sample = ["3031400", "r2601", "d1589"]
        for ident in sample:
            self.assertIn(ident, self.missing)
            for route in ("/id/", "/resolve/", "/mxp/"):
                for media, destination in [
                    ("text/html", "/de/id/" + ident),
                    ("application/json", "/api/v1/entities/" + ident),
                    ("application/ld+json", "/api/v1/entities/" + ident + ".jsonld"),
                ]:
                    status, headers, _ = self.request(route + ident, media, "de")
                    self.assertEqual((status, headers["Location"]), (303, destination))
                    status, headers, body = self.request(destination, media, "de")
                    self.assertEqual(status, 200)
                    self.assertEqual(headers["X-Dataset-Version"], self.data["version"])
                    self.assertEqual(headers.get_content_type(), media)
                    if media == "text/html":
                        self.assertEqual(headers["Content-Language"], "de")
                        self.assertIn(ident, body.decode())
                    elif media == "application/ld+json":
                        linked = json.loads(body)
                        self.assertEqual(linked["@id"], public_id(ident))
                        self.assertEqual(linked["@type"], "schema:Thing")
                        self.assertTrue(
                            linked["source"]["@id"].endswith("/entities/" + ident)
                        )
            for language in ("de", "en"):
                self.assertEqual(
                    self.request("/" + language + "/id/" + ident, "text/html")[0], 200
                )
            path = "/api/v1/entities/" + ident
            query = urlencode({"release": self.data["version"]})
            self.assertEqual(self.application_json(path + "?" + query)["id"], ident)
            self.assertEqual(self.request(path + "?release=undefined")[0], 404)
            self.assertEqual(
                self.request(path + "?release=" + self.catalogue.release)[0], 404
            )
            status, headers, _ = self.request(
                "/id/" + ident + "?" + query, "application/json"
            )
            self.assertEqual(
                (status, headers["Location"], headers["X-Dataset-Version"]),
                (303, path + "?" + query, self.data["version"]),
            )
            result = self.application_json(
                path + "/relationships?" + query + "&limit=1"
            )
            self.assertEqual(result["dataset_version"], self.data["version"])
            self.assertEqual(result["items"][0]["subject"]["id"], ident)
            self.assertTrue(result["items"][0]["evidence"])
        total = sum(self.catalogue.counts.values())
        last_base = self.application_json(
            "/api/v1/entities?limit=2&cursor=" + str(total - 1)
        )
        self.assertIn(last_base["items"][1]["id"], self.missing)
        next_page = self.application_json(last_base["next"])
        self.assertTrue(all(r["id"] in self.missing for r in next_page["items"]))
        sealed = self.application_json(
            "/api/v1/entities?cursor="
            + str(total)
            + "&release="
            + self.catalogue.release
        )
        self.assertEqual(sealed["items"], [])
        for path in [
            "/id/unknown-mxp-xyz",
            "/api/v1/entities/unknown-mxp-xyz",
            "/api/v1/place-snapshot/places/1002679/members?group=missing",
            "/api/v1/place-snapshot/places/1002679/members?group=3.&version=missing",
        ]:
            self.assertEqual(self.request(path)[0], 404, path)
