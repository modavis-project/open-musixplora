import gzip
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from ops.reconciliation.people import key_for, run, source_person


class PersonReconciliation(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.pod = self.directory / "pod.sqlite"
        self.db = sqlite3.connect(self.pod)
        self.addCleanup(self.db.close)
        self.db.executescript("""
            create table actor(mdvs_id, label, canonical_uri, actor_type);
            create table structured_name(name_mdvs_id,display_name,given_name,middle_names,family_name);
            create table actor_name(actor_mdvs_id,name_mdvs_id);
            create table actor_alias(canonical_mdvs_id,alias_label);
            create table actor_external_identifier(actor_mdvs_id,scheme_code,identifier_value,identifier_mdvs_id,row_sha256);
            create table actor_temporal_assertion(actor_mdvs_id,anchor_code,start_year,end_year);
            create table documented_event(event_id,organ_mdvs_id,source_key,date_values_json);
            create table documented_event_context(event_id,participants_json);
            create table organ(mdvs_id,label);
        """)

    def target(self, n, label, keys=(), kind="person"):
        suffix = f"0000-000{n}-0"
        tid = "MDVS:ENTY:" + suffix
        self.db.execute("insert into actor values(?,?,?,?)", (tid,label,"https://w3id.org/modavis/entity/"+suffix,kind))
        for i,(scheme,value) in enumerate(keys):
            self.db.execute("insert into actor_external_identifier values(?,?,?,?,?)",
                            (tid,"extidtype:"+scheme,value,f"MDVS:ATTR:1000-00{n}{i}-0","0"*64))
        return tid

    def source(self, id_, label, keys=(), statements=(), status="master"):
        return {"profile":{"id":id_,"label":label,"type":"Person","dataset_version":"mxp-ccf2f87a37d1fe24",
                           "record_status":status},"statements":statements,
                "identifiers":[{"scheme":s,"value":v,"evidence":["/api/v1/evidence/"+"0"*24+"-1"]} for s,v in keys]}

    def execute(self, rows):
        self.db.commit()
        path = self.directory / "people.jsonl.gz"
        out = self.directory / "results"
        with gzip.open(path,"wt") as stream:
            for row in rows:
                stream.write(json.dumps(row)+"\n")
        run(self.pod,path,out)
        return [[json.loads(line) for line in (out / (name+".jsonl")).read_text().splitlines()]
                for name in ("accepted","review","outcomes")]

    def test_native_authority_and_unresolved_names(self):
        self.target(0, "Stephan Cuntz", [("musixplora","k1159"),("gnd","119038935")])
        self.target(1, "Second Actor", [("wikidata","Q1234")])
        self.target(2, "Third Actor")
        accepted,review,outcomes = self.execute([
            self.source("k1159","Stephan Cuntz",[("GND","119038935")]),
            self.source("K1159","Second Actor",[("Q","1234")]),
            self.source("other","Third Actor"),self.source("missing","Nobody Present")])
        pub = {r["source_id"]:r for r in accepted}
        self.assertEqual(pub["K1159"]["method"],"unique-authority-and-full-name")
        self.assertEqual(pub["k1159"]["method"],"pod-original-identifier")
        self.assertNotIn("GND:119038935",pub["k1159"]["evidence"])
        self.assertEqual([r["source_id"] for r in review],["other"])
        self.assertEqual(len(outcomes),4)

    def test_reused_cross_scheme_and_type_conflicts(self):
        self.target(1, "Michael Smith", [("gnd","119038935"),("viaf","1345")])
        self.target(2, "Adam Cuntz", [("wikidata","Q123")])
        self.target(3, "Company Cuntz", [("wikidata","Q123"),("musixplora","firma")], "Organization")
        accepted,review,outcomes = self.execute([
            self.source("a","Michael Smith",[("GND","119038935")]),
            self.source("b","Michael Smith",[("VIAF","1345")]),
            self.source("c","Adam Cuntz",[("Q","123")]),self.source("firma","Company Cuntz")])
        self.assertEqual(accepted,[])
        self.assertEqual(len(review),3)
        self.assertEqual(next(r for r in outcomes if r["source_id"]=="firma")["outcome"],"native-id-on-non-person-actor")
        self.assertIn("different-source-claims-target",review[0]["candidates"][0]["conflicts"])
        self.assertIn("reused-wikidata",review[2]["candidates"][0]["conflicts"])

    def test_contested_native_and_unattributed_events(self):
        p = self.target(0,"Konrad Weber",[("musixplora","K1")])
        self.target(1,"Konrad Weber",[("musixplora","K1")])
        q = self.target(2,"Johann Meyer")
        self.db.execute("insert into actor_alias values(?,?)",(q,"Hans Meyer"))
        self.db.execute("insert into organ values('o','City Church, Leipzig, Germany')")
        for eid,key,actor in [("attested","src:orgbase",q),("someone-else","src:orgbase",p),("derived","src:musixplora",q)]:
            self.db.execute("insert into documented_event values(?,?,?,?)",(eid,"o",key,'[{"startYear":1630}]'))
            self.db.execute("insert into documented_event_context values(?,?)",(eid,json.dumps([{"targetId":actor}])))
        accepted,review,_ = self.execute([self.source("K1","Konrad Weber"),
                self.source("h","Hans Meyer",statements=[{"category":"place","label":"Leipzig","role":"place of activity"}])])
        self.assertEqual(accepted,[])
        self.assertTrue(all("native-id-has-competing-target" in c["conflicts"] for c in review[0]["candidates"]))
        row = review[1]["candidates"][0]
        self.assertEqual([e["ref"].rsplit("/",1)[1] for e in row["documented_events"]],["attested"])

    def test_fuzzy_and_conflicting_life_dates_never_create_public_link(self):
        p = self.target(1,"Stephan Cuntz",[("gnd","119038935")])
        self.db.execute("insert into actor_temporal_assertion values(?,?,?,?)",(p,"anchetype:death",1660,1660))
        _,review,_ = self.execute([self.source("a","Stephan Cuntz",[("GND","119038935")],
                                [{"category":"date","type":"death","earliest":"1629-11-09","latest":"1629-11-09"}]),
                                  self.source("b","Stefan Cuntz")])
        self.assertIn("disjoint-death-years",review[0]["candidates"][0]["conflicts"])
        self.assertIn("approximate-full-name",review[1]["candidates"][0]["signals"])
        self.assertNotIn("1660",json.dumps(review))
        self.assertNotIn("1629-11-09",json.dumps(review))

    def test_pins_and_names(self):
        self.assertEqual(key_for("Q","24718646"), ("wikidata","Q24718646"))
        self.assertEqual(key_for("extidtype:mxp_cerl","cnp00545640"), ("cerl","cnp00545640"))
        self.assertIsNone(key_for("GND","119038935 approx"))
        source = self.source("a","Stephan Cuntz",statements=[
            {"category":"name","component":"given_name","value":"Stephan"},
            {"category":"name","component":"family_name","value":"Kuntsch"}])
        self.assertIn("stephan kuntsch",source_person(source).names)
        source["profile"]["dataset_version"]="older"
        with self.assertRaises(ValueError):
            source_person(source)


if __name__ == "__main__":
    unittest.main()
