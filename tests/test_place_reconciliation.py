"""Regression cases for Edition 1 to Navigator geographic links."""
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from ops.reconciliation.places import run


class ReconcilePlaces(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.sql = self.root / "sample.sqlite"
        self.db = sqlite3.connect(self.sql)
        self.addCleanup(self.db.close)
        self.db.executescript("""
            create table place_detail(mdvs_id text,preferred_name text,latitude real,longitude real,
                provider_hierarchy_json text,administrative_nodes_json text,containment_relations_json text,
                coordinate_state text);
            create table coordinate_interpretation(subject_kind text,subject_id text,precision text);
        """)
        self.records = []
        self.add_source("de", "Deutschland", "X.A.DE.", "Staat")
        self.add_source("region", "Sachsen", "X.A.DE.14.", "Bundesland")
        self.add_source("county", "Kreis Dresden", "X.A.DE.14.6.27.", "Kreis")
        self.nodes = 0

    def add_source(self, ident, name, dotted, kind, coord=None, aliases=(), links=()):
        facts = [{"type":"place_type", "value":kind}] if kind else []
        if coord:
            facts.append({"type":"coordinates", "latitude":coord[0], "longitude":coord[1]})
        facts.extend({"type":"external_reference", "uri":link} for link in links)
        self.records.append({"profile":{"type":"Place", "id":ident, "status":"master", "label":name,
            "facts":facts, "names":[{"value":v, "controlled_term":{"code":r}} for r,v in aliases]},
            "identifiers":[{"scheme":"STAT","value":dotted.replace(".", "")},{"scheme":"STAT_Dot","value":dotted}]})

    def add_node(self, role, label, parents, *, country="DE", coords=(51.3,12.37), precision="exact_venue",
                 contained=True, witness=None):
        self.nodes += 1
        aid = "locadmin:" + ("%048x" % self.nodes)
        pid = witness or "MDVS:LOCN:0000-{:04d}-0".format(self.nodes)
        hierarchy = {"country":"Deutschland", **parents, role:label}
        node = {"nodeId":aid,"preferredName":label,"role":role,"hierarchy":hierarchy}
        relation = {"parentNodeId":aid,"relationKind":"place_administrative_containment"}
        self.db.execute("insert into place_detail values(?,?,?,?,?,?,?,?)",(pid, "Kirche "+label, *coords,
            json.dumps([{"role":"country_code","value":country}]), json.dumps([node]),
            json.dumps([relation] if contained else []), precision))
        return aid

    def evaluate(self):
        self.db.commit()
        cat = self.root/"places.jsonl"
        cat.write_text("\n".join(json.dumps(r) for r in self.records))
        out = self.root/"outputs"
        summary = run(cat, self.sql, out)
        output = [json.loads(line) for line in (out/"places-accepted.jsonl").read_text().splitlines()]
        self.assertEqual(len(self.records),sum(summary["dispositions"].values()))
        return {r["source_id"]:r for r in output}

    def test_scoped_area_exact_hierarchy_and_distinct_parent(self):
        self.add_source("town","Dorfstadt","X.A.DE.14.6.27.1.","Stadt")
        self.add_source("other","NurimArchiv","X.A.DE.14.6.27.2.","Gemeinde")
        aid = self.add_node("municipality", "Dorfstadt", {"region":"Sachsen","county":"Landkreis Dresden"})
        parent_id = self.add_node("county", "Landkreis Dresden", {"region":"Sachsen"})
        self.add_node("municipality", "Dorfstadt", {"region":"Hessen","county":"Kreis Kassel"})
        res = self.evaluate()
        self.assertEqual((res["town"]["target_id"],res["town"]["relation"]),(aid,"geographic-context"))
        self.assertEqual((res["other"]["target_id"],res["other"]["relation"]),(parent_id,"enclosing-area"))
        self.assertIn("https://musixplora.modavis.org/version/1/api/v1/entities/county",res["other"]["evidence"])
        self.assertNotIn("w3id",res["town"]["navigator_url"])

    def test_scope_and_namesake_guards(self):
        self.add_source("one","Inn", "X.A.DE.14.6.27.1.", "Stadt", aliases=[("h","Alias"),("t","Village")])
        self.add_node("municipality","Inn",{"region":"Sachsen"},country="US")
        self.add_node("district","Inn",{"region":"Sachsen"})
        self.add_node("municipality","Alias",{"region":"Sachsen"})
        self.add_node("municipality","Village",{"region":"Sachsen"})
        self.add_node("municipality","Inn",{"region":"Sachsen"},contained=False)
        self.assertNotIn("one",self.evaluate())

    def test_rejects_centroids_and_untyped_external_links(self):
        self.add_source("one","Dorfstadt","X.A.DE.14.6.27.1.","Stadt",coord=(51.3,12.37),
            links=["https://w3id.org/modavis/location/1234-5678-9"])
        self.add_node("municipality","Dorfstadt",{"region":"Anderes Land","county":"Anderer Kreis"},
            precision="settlement_centroid",witness="MDVS:LOCN:1234-5678-9")
        self.assertNotIn("one",self.evaluate())

    def test_statistical_key_only_identifies_issued_municipality(self):
        ident = "locadmin:statistikportal:09677166:municipality"
        self.add_source("neustadt","Neustadt am Main","X.A.DE.09.6.77.166.","Gemeinde",
                        aliases=[("x","Neustadt a.Main")])
        self.add_source("wrong","Neustadt a.Main","X.A.DE.09.6.77.165.","Gemeinde")
        self.add_source("countykey","Main-Spessart","X.A.DE.09.6.77.","Kreis")
        core = {"provider":"statistikportal","sourceUrl":"https://www.statistikportal.de/de/gemeindeverzeichnis/09677166"}
        nodes = [{**core,"preferredName":"Neustadt a.Main","providerIdentifier":"09677166",
                  "role":"municipality","nodeId":ident},
                 {**core,"preferredName":"Main-Spessart","role":"county","nodeId":ident.replace("municipality","county")}]
        self.db.execute("insert into place_detail values(?,?,?,?,?,?,?,?)",
                        ("MDVS:LOCN:0000-R880-0","Kirche",None,None,"[]",json.dumps(nodes),"[]",None))
        out = self.evaluate()
        self.assertEqual(out["neustadt"]["method"],"place-official-municipality-code")
        self.assertIn("locadmin%3Astatistikportal%3A",out["neustadt"]["navigator_url"])
        self.assertNotIn("wrong",out)
        self.assertNotIn("countykey",out)

    def test_variant_and_scope_contradiction_do_not_select_another_municipality(self):
        self.add_source("town","Münchberg","X.A.DE.14.6.27.1.","Stadt",aliases=[("x","Munich")])
        self.add_node("municipality","Munich",{"region":"Sachsen","county":"Kreis Dresden"})
        self.add_source("county-town","Tábor (Okres)","X.A.DE.14.6.27.2.","Stadt")
        self.add_node("municipality","Tábor",{"region":"Sachsen","county":"Kreis Dresden"})
        self.assertFalse(self.evaluate())

    def test_independent_child_evidence_can_identify_a_county_across_region_renaming(self):
        self.add_source("fr","France","X.A.FR.","Staat")
        self.add_source("department","Ancien (Département)","X.A.FR.09.48.","Département")
        cid = self.add_node("county","Ancien",{"region":"New regional grouping"},country="FR")
        raw = self.db.execute("select administrative_nodes_json from place_detail").fetchone()[0]
        county_node = json.loads(raw)[0]
        for n,name in enumerate(("Fontaine", "Aiguille", "Les Chênes"), 1):
            self.add_source("commune"+str(n),name,"X.A.FR.09.48." + str(110+n) + ".","Gemeinde")
            aid = self.add_node("municipality", name, {"region":"New regional grouping","county":"Ancien"},country="FR")
            rid, raw = self.db.execute("select rowid, administrative_nodes_json from place_detail order by rowid desc limit 1").fetchone()
            nodes = json.loads(raw) + [county_node]
            contains = [{"parentNodeId":a,"relationKind":"place_administrative_containment"} for a in (aid,cid)]
            self.db.execute("update place_detail set administrative_nodes_json=?,containment_relations_json=? where rowid=?",
                            (json.dumps(nodes),json.dumps(contains),rid))
        result = self.evaluate()
        self.assertEqual(result["department"]["method"],"place-county-three-member-municipalities")
        self.assertEqual(result["department"]["target_id"],cid)

    def test_hungarian_county_without_equating_historical_microregion_and_modern_district(self):
        self.add_source("hungary","Magyarország","X.A.HU.","Staat")
        self.add_source("hu-county","Komitat Bács-Kiskun","X.A.HU.33.","Komitat")
        self.add_source("former","Kistérség Kalocsa","X.A.HU.33.04.","Kleingebiet")
        self.add_source("town","Archive village","X.A.HU.33.04.12345.","Gemeinde")
        aid = self.add_node("county","Bács-Kiskun vármegye",{},country="HU")
        self.add_node("district","Kalocsa",{"county":"Bács-Kiskun vármegye"},country="HU")
        out = self.evaluate()
        self.assertEqual(out["hu-county"]["method"],"place-named-national-county")
        self.assertEqual(out["former"]["relation"],"enclosing-area")
        self.assertEqual(out["town"]["method"],"place-recorded-ancestor-area")
        self.assertEqual(out["town"]["target_id"],aid)
        self.assertIn("https://musixplora.modavis.org/version/1/api/v1/entities/former",out["town"]["evidence"])

    def test_three_levels_do_not_make_a_name_only_country_level_fallback(self):
        self.add_source("missing","Missingplace","X.A.DE.14.6.27.199.","Gemeinde")
        self.add_node("region","Sachsen",{})
        self.add_node("country","Deutschland",{})
        self.assertNotIn("missing",self.evaluate())

    def test_region_hannover_is_a_county_in_its_source_classification_and_geopolitical_key(self):
        self.add_source("ns","Niedersachsen","X.A.DE.03.","Bundesland")
        self.add_source("rh","Region Hannover","X.A.DE.03.241.","Kreis",aliases=[("n","Hannover (Region)")])
        cid=self.add_node("county","Region Hannover",{"region":"Niedersachsen"})
        self.assertEqual(self.evaluate()["rh"]["target_id"],cid)

    def test_source_collision_abstains(self):
        for suffix in ["1","2"]:
            self.add_source("town"+suffix,"Dorfstadt","X.A.DE.14.6.27."+suffix+".","Stadt")
        self.add_node("municipality","Dorfstadt",{"region":"Sachsen","county":"Landkreis Dresden"})
        self.assertFalse(self.evaluate())


if __name__ == "__main__":
    unittest.main()
