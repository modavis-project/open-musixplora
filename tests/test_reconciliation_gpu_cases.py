import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from ops.reconciliation import adjudication, gpu_discovery, person_gap_audit


class GpuEvidenceCases(unittest.TestCase):
    def test_same_city_and_venue_name_has_independent_shortlists(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.executescript("""
            CREATE TABLE actor (mdvs_id, label, actor_type);
            CREATE TABLE actor_name (actor_mdvs_id, name_mdvs_id);
            CREATE TABLE structured_name (name_mdvs_id, display_name);
            CREATE TABLE actor_alias (canonical_mdvs_id, alias_label);
            CREATE TABLE actor_external_identifier (actor_mdvs_id, scheme_code, identifier_value);
            CREATE TABLE place_detail (mdvs_id, preferred_name, administrative_nodes_json);
        """)
        node = {"nodeId":"locadmin:example", "preferredName":"Leipzig", "role":"municipality"}
        db.execute("INSERT INTO place_detail VALUES (?, ?, ?)", ("MDVS:LOCN:example", "Leipzig", json.dumps([node])))
        labels, _, _, _ = gpu_discovery.read_targets(db)
        self.assertEqual(labels["Place"]["leipzig"], {"locadmin:example"})
        self.assertEqual(labels["Venue"]["leipzig"], {"MDVS:LOCN:example"})

    def test_only_new_private_evidence_reaches_model_without_answer_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp) / "runs/gpu-1"
            run.mkdir(parents=True)
            signals = {"agrees_with_attested_full_name":True, "public_instrument_craft":True,
                       "named_events_at_activity_place":["https://navigator.modavis.org/events/example"]}
            lead = {"source_id":"A","source_label":"Musician","target_id":"hidden-id","target_label":"Maker",
                    "signals":signals,"cpu_scope":"new-pair"}
            existing = {**lead, "source_id":"B", "cpu_scope":"in-cpu-review-shortlist"}
            with patch.dict("os.environ", {"SLURM_JOB_ID":"1"}), patch.object(person_gap_audit,"audit") as audit, \
                    patch.object(person_gap_audit, "rows", return_value=iter([existing, lead])):
                cases = list(adjudication.new_person_cases(run))
            self.assertTrue(audit.call_args.kwargs["before_inference"])
            self.assertEqual([c["case"] for c in cases], ["gpu-Person-A"])
            self.assertNotIn("expected", cases[0])
            prompt, choices = adjudication.variant(cases[0], False)
            self.assertNotIn("hidden-id", prompt)
            self.assertIn("events/example", prompt)
            self.assertEqual(choices, {"A":"hidden-id", "X":None})
