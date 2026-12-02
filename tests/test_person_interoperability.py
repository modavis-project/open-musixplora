"""Verify the Navigator and RISM handoff without depending on public uptime."""

from contextlib import closing
import json
import sqlite3
from tempfile import TemporaryDirectory
from pathlib import Path
import unittest

from build_release import pack
from catalogue import Catalogue
from discovery import build
from editions import Registry
from ops.check_person_interoperability import CASES, NAVIGATOR_ACTOR, check_case
from ops.publication import bootstrap
from test_editions import bundle, running


class InteroperabilityTests(unittest.TestCase):
    def test_reviewed_examples_keep_origins_and_citations(self):
        with TemporaryDirectory() as temporary:
            archive = Path(temporary)
            folder = bundle(archive, 1)
            with closing(sqlite3.connect(folder / "catalogue.sqlite")) as db, db:
                for _, identifier, authority_value, _ in CASES:
                    profile = {"id": identifier, "label": identifier, "type": "Person",
                               "relationships_count": 0, "identifiers_count": 1, "statements_count": 0,
                               "evidence_count": 1}
                    db.execute("INSERT INTO entities VALUES (?, 'Person', ?, 'master', ?)",
                               (identifier, identifier, pack(profile)))
                    db.execute("INSERT INTO authority VALUES (?, 'GND', ?)", (identifier, authority_value))
                    db.execute("INSERT INTO items VALUES (?, 'identifiers', 0, ?)", (identifier, pack({
                        "scheme": "GND", "value": authority_value, "evidence": ["/api/v1/evidence/aa-0"],
                    })))
            (folder / "discovery.sqlite").unlink()
            build(folder)
            catalogue = Catalogue(folder)
            bootstrap(archive, folder.name)
            with running(catalogue, Registry(catalogue, archive)) as request:
                edition = json.loads(request("/version/1/api/v1/release")[2])["edition"]
                result = self.run_cases(request, edition)
            self.assertEqual([item["id"] for item in result], ["k1159", "b1310", "b1316"])
            self.assertTrue(all(item["edition"] == folder.name for item in result))

    def run_cases(self, request, edition):
        result = []
        for case in CASES:
            partner, identifier, authority_value, source_url = case

            def get(url, media_type="application/json"):
                if url != source_url:
                    status, _, payload = request(url.removeprefix("http://test.local"))
                    self.assertEqual(status, 200, (url, payload))
                    return json.loads(payload)
                if partner == "navigator":
                    return {"actor": {"mdvsId": "MDVS:ENTY:" + NAVIGATOR_ACTOR, "profile": {"identifiers": [
                        {"scheme": "extidtype:musixplora", "value": identifier},
                        {"scheme": "extidtype:test", "value": "independent-id"},
                    ]}}}
                self.assertEqual(media_type, "application/ld+json")
                return {"id": source_url, "type": "rism:Person", "externalAuthorities": {"items": [
                    {"url": "https://d-nb.info/gnd/" + authority_value, "value": authority_value},
                ]}}

            checked = check_case("http://test.local", edition, case, get=get)
            self.assertTrue(checked["citation"].endswith("/version/1/id/" + identifier))
            self.assertEqual(checked["evidence"], ["/version/1/api/v1/evidence/aa-0"])
            result.append(checked)
        return result
