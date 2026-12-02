"""Check the frozen July snapshot; optional source replay uses two read-only databases."""

from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import unittest

from place_snapshot import DEFAULT, load_snapshot

EDITION = Path(__file__).resolve().parents[1] / "edition" / "1"
RELEASE_SNAPSHOT = Path(os.environ.get("OPENMXP_PLACE_SNAPSHOT", DEFAULT))


JULY_CATALOGUE_SQLITE = os.environ.get("MXP_JULY_CATALOGUE_SQLITE") or os.environ.get(
    "MXP_CATALOGUE_SQLITE"
)


def as_strings(value):
    return value if isinstance(value, list) else [value] if value else []


class PlaceSnapshotTests(unittest.TestCase):
    def test_place_snapshot_manifest_matches_edition_file_inventory(self):
        inventory = json.loads((EDITION / "files.json").read_bytes())["source_edition_files"]
        expected = {item["filename"]: item for item in inventory}
        payload = (EDITION / "place-snapshot-manifest.json").read_bytes()
        self.assertEqual(hashlib.sha256(payload).hexdigest(), expected["place-snapshot-manifest.json"]["sha256"])
        manifest = json.loads(payload)
        self.assertEqual(manifest["counts"]["places"], 24)
        self.assertEqual(manifest["counts"]["unresolved_member_ids"], 962)
        for file in manifest["files"]:
            self.assertEqual(file["sha256"], expected[file["name"]]["sha256"])
            self.assertEqual(file["bytes"], expected[file["name"]]["bytes"])

    @unittest.skipUnless(RELEASE_SNAPSHOT.is_file(), "set OPENMXP_PLACE_SNAPSHOT to the verified edition file")
    def test_reference_only_and_source_marker(self):
        manifest = json.loads((EDITION / "place-snapshot-manifest.json").read_bytes())
        snapshot = next(f for f in manifest["files"] if f["name"] == "place-snapshot.json")
        self.assertEqual(hashlib.sha256(RELEASE_SNAPSHOT.read_bytes()).hexdigest(), snapshot["sha256"])
        data = load_snapshot(RELEASE_SNAPSHOT)
        places = data["places"]
        self.assertEqual(len(places), 24)
        self.assertEqual(
            {k for k, v in places.items() if v["source_public_flag"] is False},
            {"1005620", "1058811", "1016349"},
        )
        authorities = [
            (p["id"], a["scheme"], a["value"])
            for p in places.values()
            for a in p["identifiers"]
            if not a["catalogue_match"]
        ]
        self.assertCountEqual(
            authorities,
            [("1002679", "VIAF", "155929994"), ("1070169", "VIAF", "131423591")],
        )
        unknown = Counter()
        types = Counter()
        for ident, place in places.items():
            self.assertEqual(ident, place["id"])
            for role in place["role_groups"]:
                self.assertEqual(set(role["labels"]), {"de", "en"})
                for member in role["members"]:
                    status = member["catalogue_status"]
                    types[status] += 1
                    if status == "unresolved":
                        unknown[member["id"]] += 1
                        self.assertNotIn("catalogue_type", member)
        self.assertEqual(len(unknown), 962)
        self.assertEqual(
            types, {"unresolved": 1423, "reference_only": 22, "master": 23228}
        )
        self.assertEqual(sum(len(p["link_placeholders"]) for p in places.values()), 26)

    @unittest.skipUnless(
        os.environ.get("MXP_JULY_SQLITE") and JULY_CATALOGUE_SQLITE and os.environ.get("MXP_HISTORICAL_PLACE_SNAPSHOT"),
        "Provide the two archival inputs to replay every member, path, and field",
    )
    def test_every_source_entry_in_order(self):
        data = load_snapshot(os.environ["MXP_HISTORICAL_PLACE_SNAPSHOT"])
        source = Path(os.environ["MXP_JULY_SQLITE"])
        release = Path(JULY_CATALOGUE_SQLITE)
        with source.open("rb") as fh:
            self.assertEqual(
                hashlib.file_digest(fh, "sha256").hexdigest(),
                data["provenance"]["source_sqlite_sha256"],
            )
        with (
            sqlite3.connect(
                source.resolve().as_uri() + "?mode=ro&immutable=1", uri=True
            ) as db,
            sqlite3.connect(
                release.resolve().as_uri() + "?mode=ro&immutable=1", uri=True
            ) as catalogue,
        ):
            catalogue_info = {
                i: (s, t)
                for i, s, t in catalogue.execute("select id,status,type from entities")
            }
            edition = catalogue.execute(
                "select value from meta where key='release'"
            ).fetchone()[0]
            self.assertEqual(data["catalogue_release"], edition)
            rows = db.execute(
                "select mxp_id,retrieved_at,transformed_json from entities"
            ).fetchall()
            self.assertEqual({r[0] for r in rows}, set(data["places"]))
            for ident, stamp, body in rows:
                normalized = json.loads(body)
                raw = normalized["extensions"]["musixplora"]["raw_rows"][0]["row"]
                p = data["places"][ident]
                with self.subTest(mxp_id=ident):
                    self.assertEqual(raw["mxpId"], p["id"])
                    self.assertEqual(p["source_public_flag"], raw["public"])
                    self.assertIsInstance(p["source_public_flag"], bool)
                    self.assertEqual(
                        p["recorded_at"], normalized["source"]["retrieved_at"]
                    )
                    self.assertEqual(p["snapshot_written_at"], stamp)
                    self.assertEqual(
                        p["source_catalogue_version"], raw["version"] or None
                    )
                    encoded = json.dumps(
                        raw, ensure_ascii=False, separators=(",", ":"), sort_keys=True
                    ).encode()
                    self.assertEqual(
                        p["payload_sha256"], hashlib.sha256(encoded).hexdigest()
                    )
                    name = raw["names"]
                    name_data = name["nameData"]
                    expected_names = [
                        (s, "display", None) for s in as_strings(name["displayName"])
                    ]
                    expected_names.extend(
                        (s, "language_variant", lang or None)
                        for s, lang in name_data["languages"]
                    )
                    expected_names.extend(
                        (s, "variant", None) for s in name_data["additional"]
                    )
                    expected_names.extend(
                        (s, "district", None) for s in name_data["districts"]
                    )
                    self.assertEqual(
                        expected_names,
                        [
                            (n["value"], n["kind"], n.get("language_code"))
                            for n in p["names"]
                        ],
                    )
                    alternate = name["internalName"]
                    self.assertEqual(
                        p.get("source_catalogue_name"),
                        alternate if alternate and alternate != p["label"] else None,
                    )
                    self.assertEqual(
                        p["source_preferred_forms"],
                        [s for row in raw["ids"]["Vorzugsansetzung"] for s in row if s],
                    )
                    self.assertEqual(
                        p["place_types"], [r[0] for r in raw["type"] if r[0]]
                    )
                    for x, y in zip(raw["mapPlaces"], p["coordinates"], strict=True):
                        self.assertEqual(
                            [as_strings(x[0]), *x[1:]],
                            [
                                y["labels"],
                                y["source_latitude"],
                                y["source_longitude"],
                                y["source_role"],
                                y["source_id"],
                                y["source_marker"],
                            ],
                        )
                        self.assertEqual(
                            (float(x[1]), float(x[2]))
                            if x[1] and x[2]
                            else (None, None),
                            (y.get("latitude"), y.get("longitude")),
                        )
                    source_ids = [
                        (scheme, r[0], r[1])
                        for scheme, rs in raw["ids"].items()
                        if scheme not in {"ID", "Vorzugsansetzung"}
                        for r in rs
                        if r[0]
                    ]
                    self.assertEqual(
                        source_ids,
                        [
                            (a["scheme"], a["value"], a.get("uri"))
                            for a in p["identifiers"]
                        ],
                    )
                    sealed_ids = set(
                        catalogue.execute(
                            "select scheme,value from authority where entity_id=?",
                            (ident,),
                        )
                    )
                    for a in p["identifiers"]:
                        self.assertEqual(
                            a["catalogue_match"],
                            (a["scheme"], a["value"]) in sealed_ids,
                        )
                    for old, new in zip(
                        raw["hierarchies"], p["hierarchies"], strict=True
                    ):
                        for side in ("before", "after"):
                            self.assertEqual(
                                [(x, as_strings(labels)) for x, labels in old[side]],
                                [(r["id"], r["labels"]) for r in new[side]],
                            )
                            for r in new[side]:
                                self.assertEqual(
                                    r["catalogue_status"], catalogue_info[r["id"]][0]
                                )
                    groups = raw["events"] or {}
                    self.assertEqual(
                        list(groups), [g["source_code"] for g in p["role_groups"]]
                    )
                    for group in p["role_groups"]:
                        code = group["source_code"]
                        self.assertEqual(
                            groups[code],
                            [
                                [m["label"], m["id"], m["source_display_label"]]
                                for m in group["members"]
                            ],
                        )
                        for m in group["members"]:
                            self.assertEqual(
                                (m["catalogue_status"], m.get("catalogue_type")),
                                catalogue_info.get(m["id"], ("unresolved", None)),
                            )
                    source_urls = [
                        (cat, site["displayName"], url)
                        for cat, gs in raw["links"]
                        for g in gs
                        for site in g
                        for url in site["target"]
                    ]
                    self.assertEqual(
                        [r for r in source_urls if r[2]],
                        [
                            (a["category"], a["label"], a.get("source_uri", a["uri"]))
                            for a in p["links"]
                        ],
                    )
                    self.assertEqual(
                        [r[:2] for r in source_urls if not r[2]],
                        [(a["category"], a["label"]) for a in p["link_placeholders"]],
                    )
                    self.assertEqual([], raw["images"] + raw["audios"] + raw["videos"])
