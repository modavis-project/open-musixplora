import tempfile
import json
from pathlib import Path
import sqlite3
import unittest
import zipfile

from place_snapshot_static import build_archive, verify_archive


def sample():
    return {
        "version": "ps-example",
        "catalogue_release": "mxp-example",
        "places": {
            "1001": {
                "id": "1001",
                "label": "A & B",
                "catalogue_status": "master",
                "coordinates": [{"source_latitude": "", "source_longitude": ""}],
                "link_placeholders": [{"label": "Missing site"}],
                "role_groups": [
                    {
                        "source_code": "1",
                        "labels": {"de": "Geburtsort", "en": "Place of birth"},
                        "members": [
                            {
                                "id": "a0004",
                                "label": "Person",
                                "catalogue_status": "reference_only",
                            },
                            {
                                "id": "p A",
                                "label": "<Tea>",
                                "catalogue_status": "unresolved",
                                "source_display_label": "<Tea>",
                            },
                        ],
                    }
                ],
            }
        },
    }


class StaticPlaceSnapshotTests(unittest.TestCase):
    def test_exact_native_ids_offline_bilingual_closure_and_reproducibility(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            db_path = root / "base.sqlite"
            db = sqlite3.connect(db_path)
            db.execute("create table entities(id text primary key)")
            db.executemany("insert into entities values(?)", [("1001",), ("a0004",)])
            db.commit()
            db.close()
            output = root / "snapshot.zip"
            other = root / "copy.zip"
            build_archive(sample(), output)
            build_archive(sample(), other)
            with self.assertRaises(FileExistsError):
                build_archive(sample(), output)
            self.assertEqual(output.read_bytes(), other.read_bytes())
            self.assertEqual(
                verify_archive(sample(), output, db_path)[
                    "supplementary_reference_ids"
                ],
                1,
            )
            with zipfile.ZipFile(output) as z:
                self.assertNotIn("id/a0004/index.html", z.namelist())
                page = z.read("id/~702041/index.html").decode()
                self.assertIn("&lt;Tea&gt;", page)
                self.assertIn('lang="de"', page)
                self.assertIn('href="#de-citation"', page)
                record = json.loads(z.read("id/~702041/data.json"))
                self.assertEqual(record["citation"]["source_version"], "ps-example")
                self.assertTrue(record["citation"]["source_url"].endswith("/version/ps-example/id/p%20A"))
                place = json.loads(z.read("place-snapshot/places/1001/data.json"))
                self.assertTrue(place["citation"]["source_url"].endswith("/version/ps-example/place-snapshot/places/1001"))
                self.assertIn("Prüfsumme", z.read("place-snapshot/evidence.html").decode())
                self.assertIn(
                    "../../../",
                    z.read("place-snapshot/places/1001/index.html").decode(),
                )
                self.assertNotIn(
                    "None, None",
                    z.read("place-snapshot/places/1001/index.html").decode(),
                )
                self.assertIn(
                    "Quelleneintrag ohne Zieladresse",
                    z.read("place-snapshot/places/1001/index.html").decode(),
                )
                self.assertIn(
                    "snapshot_reference", z.read("id/~702041/data.json").decode()
                )


if __name__ == "__main__":
    unittest.main()
