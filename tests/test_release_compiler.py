import sqlite3
import unittest

import build_release as compiler
import public_projection as projection
import release_fields
from vocabulary_release import bind_vocabulary


class ReleaseCompilerTests(unittest.TestCase):
    def test_historical_value_stays_exact(self):
        value = "Serenissimi Electoris Bavariae &amp; c. Musicalis Componista"
        found = compiler.sanitize(
            {"type": "historical_occupation_or_title", "value": value}
        )
        self.assertEqual(found["value"], value)
        self.assertEqual(
            compiler.collect_usage([found], []),
            [("historical_occupation_or_title", value)],
        )

    def test_only_public_external_urls(self):
        self.assertEqual(
            release_fields.safe_url("https://d-nb.info/gnd/123"),
            "https://d-nb.info/gnd/123",
        )
        for url in (
            "http://127.0.0.1/test",
            "file:///tmp/x",
            "https://test.example/data?access_token=key",
            "https://user:pass@example.com/",
        ):
            self.assertIsNone(release_fields.safe_url(url))

    def test_extracted_coordinates_and_bibliography(self):
        facts = release_fields.extra_facts(
            "loci_master",
            {
                "F81": "51.339696",
                "F84": "12.373075",
                "F79": "Stadt",
                "F550": '<a href="https://www.leipzig.de/">Leipzig</a>',
            },
            ["E"],
        )
        self.assertEqual(facts[0]["latitude"], 51.339696)
        self.assertEqual(facts[-1]["uri"], "https://www.leipzig.de/")
        self.assertEqual(
            release_fields.extra_facts("bibtex", {"Bibtex": "@misc{x}"}, [])[0][
                "value"
            ],
            "@misc{x}",
        )

    def test_media_access_levels(self):
        for level in ("4", "404"):
            self.assertEqual(
                release_fields.extra_facts(
                    "bild", {"Nutzerlevel": level, "Link": "https://example.org/x"}, []
                ),
                [],
            )
        allowed = release_fields.extra_facts(
            "bild",
            {
                "Nutzerlevel": "0",
                "Link": "https://example.org/x",
                "Credits": "museum",
                "Source": "editor",
            },
            [],
        )
        self.assertEqual(
            allowed,
            [
                {
                    "type": "media_reference",
                    "uri": "https://example.org/x",
                    "credit": "museum",
                    "evidence": [],
                }
            ],
        )

    def test_sanitized_sound_metadata(self):
        original = {
            "sonus_id": "7009162",
            "filepath": "/private/example",
            "format": "PCM-WAV",
            "samplerate": "192000",
            "license": "CC BY-SA 4.0",
            "protocol_id_recording": "Protocol-ID",
        }
        row = release_fields.extra_facts("sonus_version", original, [])[0]
        self.assertEqual(row["sample_rate_hz"], "192000")
        self.assertNotIn("filepath", row)
        self.assertNotIn("recording_protocol", row)

    def test_status_qualifiers_preserved_on_identifiers(self):
        projected = {
            "external_identifiers": [
                {
                    "scheme": "GND",
                    "value": "1234",
                    "status": status,
                    "source": {"row": r},
                }
                for r, status in enumerate(["A", "U"])
            ]
        }
        items = projection.identifiers(projected, lambda s: "proof-" + str(s["row"]))
        self.assertEqual(len(items), 1)
        self.assertEqual(
            items[0]["source_statuses"],
            [
                {"code": "A", "evidence": ["proof-0"]},
                {"code": "U", "evidence": ["proof-1"]},
            ],
        )

    def test_uncoded_dictionary_concept_and_language_aliases(self):
        db = sqlite3.connect(":memory:")
        try:
            db.executescript(compiler.SCHEMA)
            db.execute(
                "insert into term_usage values(?,?,?)",
                ("person", "concept-source:music-occupation", "Musiker"),
            )
            bind_vocabulary(db)
            self.assertTrue(
                db.execute(
                    "select 1 from term_usage where entity_id=? and term=?",
                    ("person", "musician"),
                ).fetchone()
            )
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
