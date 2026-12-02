"""Keep the website, API and portable edition consistent across data editions."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path
import tempfile
import unittest
from dataclasses import replace
from hashlib import sha256

from catalogue import Catalogue
from edition_description import (
    _evidence_totals,
    describe,
    schema_org,
    static_description,
    summary_html,
    write_static,
)
from test_editions import bundle
from editions import Edition


class EditionDescriptionTests(unittest.TestCase):
    def test_verified_edition_one_count_avoids_a_cold_table_scan(self):
        release = Path(__file__).resolve().parents[1] / "edition" / "1"
        files = {f["filename"]: f for f in json.loads((release / "files.json").read_bytes())["source_edition_files"]}
        dataset = (release / "dataset.json").read_bytes()
        self.assertEqual(sha256(dataset).hexdigest(), files["dataset.json"]["sha256"])
        expected = json.loads(dataset)["counts"]["distinct_evidence_rows"]
        pin = files["manifest.json"]["sha256"]
        self.assertEqual(_evidence_totals("/unmounted/catalogue.sqlite", pin), expected)

    def test_bundled_concordance_is_the_privacy_reviewed_distribution(self):
        repository = Path(__file__).resolve().parents[1]
        inventory = json.loads((repository / "edition/1/files.json").read_bytes())
        artifact = next(f for f in inventory["source_edition_files"] if f["filename"] == "external-concordance.json")
        data = (repository / "web/concordance.json").read_bytes()
        self.assertEqual(len(data), artifact["bytes"])
        self.assertEqual(sha256(data).hexdigest(), artifact["sha256"])

    def test_public_dates_distinguish_edition_from_its_frozen_snapshot(self):
        from edition_dates import EDITION_ID, PUBLICATION_DATE, SOURCE_DATA_CUTOFF, SNAPSHOT_ISSUED
        from edition_dates import dataset_date_fields, public_dates, same_registration
        old = {"id": EDITION_ID, "number": 1, "issued": SNAPSHOT_ISSUED}
        official = {**old, "issued": PUBLICATION_DATE}
        self.assertTrue(same_registration(old, official))
        self.assertTrue(same_registration(official, old))
        self.assertEqual(public_dates(old), {"issued": PUBLICATION_DATE, "source_data_cutoff": SOURCE_DATA_CUTOFF,
                                            "expected_frequency": "annual"})
        fields = dataset_date_fields(old, "de")
        self.assertEqual(fields["datePublished"], PUBLICATION_DATE)
        self.assertEqual(fields["additionalProperty"]["value"], SOURCE_DATA_CUTOFF)
        self.assertIn("jährlich", fields["isPartOf"]["description"])
        self.assertNotIn("temporalCoverage", fields)
        with self.assertRaises(ValueError):
            same_registration(old, {**old, "issued": "2026-11-21"})
        other = {"id": "ed-other", "number": 2, "issued": "2028-04-04"}
        self.assertEqual(public_dates(other), {"issued": other["issued"]})
        self.assertFalse(same_registration(other, {**other, "issued": "2028-04-05"}))

    def test_composite_counts_and_offline_equivalence(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            root = bundle(work, 1)
            path = root / "downloads"
            for filename, table in (("catalogue.sqlite", "entities"), ("discovery.sqlite", "cards")):
                with closing(sqlite3.connect(root / filename)) as db, db:
                    db.execute(f"UPDATE {table} SET status='historical_notice'")
            dataset = {
                "version": Edition.read(root).base,
                "source_snapshot": "old",
                "counts": {"entities": 1, "evidence": 2},
                "coverage": {"public": {"historical_notice": 1}},
                "source_retrieval_date": None,
            }
            (path / "dataset.json").write_text(json.dumps(dataset))
            new_manifest = json.loads((path / "manifest.json").read_text())
            contents = (path / "dataset.json").read_bytes()
            new_manifest["files"].append(
                {"name": "dataset.json", "bytes": len(contents), "sha256": sha256(contents).hexdigest()}
            )
            (path / "manifest.json").write_text(json.dumps(new_manifest))
            edition = replace(Edition.read(root), number=1, issued="2026-11-20", original_ids=1)
            cat = Catalogue(root)
            d = describe(cat, edition)
            self.assertEqual(d["coverage"]["base_evidence_occurrences"], 2)
            self.assertEqual(d["coverage"]["base_distinct_evidence_rows"], 1)
            self.assertEqual(d["coverage"]["original_ids"], 1)
            self.assertEqual(d["coverage"]["base_record_status"], {"historical_notice": 1})
            self.assertIn("Hinweise zu früheren Kennungen", summary_html(d, "de"))
            self.assertEqual(d["distributions"][0]["media_type"], "text/plain")
            self.assertIn("/version/1/", d["distributions"][0]["url"])
            staging = work / "staging"
            staging.mkdir()
            for name in ("dataset.json", "manifest.json"):
                (staging / name).write_bytes((path / name).read_bytes())
            (staging / "place-snapshot-manifest.json").write_bytes(
                (edition.public_data / "place-snapshot-manifest.json").read_bytes()
            )
            (staging / "external-concordance.json").write_text("{}")
            index = {
                "edition": {
                    "id": edition.id,
                    "number": 1,
                    "issued": edition.issued,
                    "catalogue": edition.base,
                    "place_snapshot": edition.supplement,
                    "source_fingerprints": edition.fingerprints,
                },
                "counts": {
                    "records": 1,
                    "base_entities": 1,
                    "snapshot_only_entities": 0,
                    "evidence": 1,
                    "base_evidence_references": 2,
                },
            }
            search = {"edition": {"id": edition.id}, "total": 1, "vocabularyCount": 1}
            self.assertEqual(d, static_description(index, search, staging))
            with self.assertRaisesRegex(ValueError, "disagree"):
                static_description(index, {**search, "total": 0}, staging)
            (staging / "manifest.json").write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "manifests"):
                static_description(index, search, staging)
            with self.assertRaisesRegex(ValueError, "original-ID"):
                describe(cat, replace(edition, original_ids=4))
            metadata = schema_org(d, "en")
            self.assertEqual(metadata["creator"]["@id"], "https://orcid.org/0000-0002-7904-3892")
            self.assertEqual(metadata["isBasedOn"][0]["editor"]["name"], "Josef Focht")
            self.assertEqual(len(metadata["isBasedOn"][0]["contributor"]), 51)
            self.assertIn("Digital Humanities, Friedrich-Schiller-University Jena", summary_html(d, "en"))
            self.assertNotIn("license", schema_org(d, "en"))
            self.assertEqual(
                schema_org(d, "en")["distribution"][0]["sha256"], d["distributions"][0]["sha256"]
            )
            self.assertIn("source-row references", summary_html(d, "en").lower())
            self.assertIn("Creative-Commons-Lizenz", d["rights_statements"]["catalogue"]["de"])
            write_static(d, work / "static")
            self.assertEqual(d, json.loads((work / "static/edition-description.json").read_bytes()))
            de = (work / "static/edition-description-de.html").read_text()
            self.assertIn("Originalkennungen", de)
            self.assertIn("openMusiXplora Portable", de)
            self.assertIn('href="./edition-description.json"', de)
            self.assertIn("Simulierte URL", de)
            write_static(d, work / "static", preview=False)
            self.assertNotIn("Simulierte URL", (work / "static/edition-description-de.html").read_text())

    def test_descriptor_follows_each_historical_edition(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            for i in (1, 2):
                root = bundle(work, i, new_id="added" if i == 2 else None)
                d = describe(Catalogue(root), replace(Edition.read(root), number=i, issued="2026-11-20"))
                self.assertEqual(d["coverage"]["original_ids"], i)
                self.assertIn(f"/version/{i}/", d["landing_page"])
                self.assertTrue(all(f"/version/{i}/" in row["url"] for row in d["distributions"]))
