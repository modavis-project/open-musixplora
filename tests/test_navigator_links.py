"""Preserve original IDs, semantics and edition boundaries in the Navigator crosswalk."""

from copy import deepcopy
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import navigator_links as nl
import views
from ops.reconciliation.distributions import annotation, csv_fields, csv_record, CSV_FIELDS

PERSON = {"source_id":"k1159","source_type":"Person","target_id":"MDVS:ENTY:28S1-FV1N-N",
          "target_label":"Stephan Cuntz","relation":"identity","method":"pod-original-id",
          "evidence":["MDVS:ATTR:K2GY-D40P-P"]}
AREA = {"source_id":"1002679","source_type":"Place","target_id":"locadmin:62ba0a92bf0b734b6cc4e9911a143e016edb2dcfb4788795",
        "target_label":"Leipzig","relation":"geographic-context","method":"place-name-admin-hierarchy",
        "evidence":["/version/1/id/1002679"]}
LEIPZIG = "https://navigator.modavis.org/areas/leipzig~YroKkr8Lc0tsxOmRGhQ-AW7bLc-0eIeV"

class NavigatorLinksTest(unittest.TestCase):
    def test_original_identifier_and_verified_actor_profiles(self):
        original = {**PERSON, "source_id":"b3875", "target_id":"MDVS:ENTY:456H-7DSA-A",
                    "target_label":"François Bédos de Celles", "method":"pod-source-person-ledger"}
        actor = {"target_id":"MDVS:ENTY:JWV0-52K9-9", "target_label":"Bédos de Celles, Dom François",
                 "navigator_url":"https://navigator.modavis.org/people/JWV0-52K9-9",
                 "w3id":"https://w3id.org/modavis/entity/JWV0-52K9-9",
                 "method":"documented-instrument-and-actor", "evidence":["https://navigator.modavis.org/organs/J040-HH2Y-Y"]}
        register = nl.accepted(original)
        row = nl.accepted({**original, "person_profile":actor})
        for item, has_profile in ((register,False), (row,True)):
            profile = {"id":"b3875", "type":"Person", "label":"Dom François Bédos de Celles", "links":{}, "navigator_links":{"items":[item]}}
            for lang, label in (("en","Person and organ records"), ("de","Person und Orgelnachweise")):
                html = views.navigator_panel(lang, profile)
                self.assertEqual(html.count('href="' + item["w3id"] + '"'), 1)
                self.assertEqual(label in html, has_profile)
                self.assertEqual(actor["navigator_url"] in html, has_profile)
                self.assertEqual(actor["w3id"] in html, has_profile)
            node = {}
            nl.add_jsonld(node, profile)
            self.assertEqual(node["schema:sameAs"], [{"@id":register["w3id"]}])
            self.assertEqual(node.get("http://www.w3.org/2000/01/rdf-schema#seeAlso",[]), [{"@id":actor["navigator_url"]}] if has_profile else [])
            ann = annotation("b3875", item)
            self.assertEqual(ann["oa:hasBody"]["oa:hasSource"], {"@id":register["w3id"]})
            self.assertEqual(bool(ann.get("dcterms:relation")), has_profile)
            fields = csv_fields({"b3875":[item]})
            self.assertEqual("person_profile_json" in fields, has_profile)
            if has_profile:
                self.assertEqual(json.loads(csv_record("b3875",item,fields)["person_profile_json"]),actor)
                linked, = ann["dcterms:relation"]
                self.assertEqual(linked["oa:hasSource"], {"@id":actor["w3id"]})
                self.assertEqual(linked["foaf:page"], {"@id":actor["navigator_url"]})
                self.assertEqual(linked["dcterms:source"], [{"@id":actor["evidence"][0]}])
                self.assertEqual(nl.display_items(profile,[{"scheme":"modavis-actor","value":actor["target_id"],"uri":actor["w3id"]}]), [item])
        for bad in ({"navigator_url":row["navigator_url"]},{"w3id":row["w3id"]},{"method":"pod-original-identifier"},
                    {"evidence":[]},{"target_id":AREA["target_id"]},{"unexpected":True}):
            with self.assertRaises(ValueError):
                nl.accepted({**original,"person_profile":{**actor,**bad}})
        with self.assertRaises(ValueError):
            nl.accepted({**AREA,"person_profile":actor})

    def test_portable_api_snapshot_rebinding_is_idempotent_and_preserves_input(self):
        from ops.reconciliation.portable_snapshot import revise_snapshot
        from ops.export_api_snapshot import json_bytes, record_dir
        import os
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            key = PERSON["source_id"]
            directory = root / "representations"
            prefix = record_dir(key)
            (directory/prefix).mkdir(parents=True)
            row = nl.accepted(PERSON)
            person = {"id":key,"type":"Person","catalogue_edition":nl.EDITION,"links":{"navigator_crosswalk":"old.json"},
                      "navigator_links":{"version":"old","items":[row]}}
            new = {**row,"target_id":"MDVS:ENTY:456H-7DSA-A","method":nl.LEDGER_METHOD,**nl.addresses("MDVS:ENTY:456H-7DSA-A",""),
                   "person_profile":{"target_id":row["target_id"],"target_label":row["target_label"],"w3id":row["w3id"],
                                     "navigator_url":"https://navigator.modavis.org/people/28S1-FV1N-N",
                                     "method":"documented-work-and-biography","evidence":row["evidence"]}}
            node = {"schema:sameAs":[{"@id":"https://example.org/authority"}, {"@id":row["w3id"]}]}
            files = {}
            for file, value in (("record.json",person),("native.jsonld",node)):
                name = prefix + "/" + file
                data = json_bytes(value)
                (directory/name).write_bytes(data)
                files[name] = {"sha256":nl.sha(data),"bytes":len(data)}
            prior = root/"frozen-record.json"
            os.link(directory/prefix/"record.json", prior)
            manifest = {"format":"openMusiXplora-static-api/1","edition":1,"fingerprint":nl.EDITION,"files":files,
                        "entities":[{"id":key,"type":"Person","json":prefix+"/record.json","jsonld":prefix+"/native.jsonld"}]}
            (directory/"manifest.json").write_bytes(json_bytes(manifest))
            config = {"apiSnapshot":{"manifest":"representations/manifest.json"}}
            binding = {"version":"nl-test","directory":"navigator-links/nl-test/","file":"crosswalk.json"}
            revise_snapshot(root,config,binding,{key:[new]})
            report = (directory/"manifest.json").read_bytes()
            updated = json.loads((directory/prefix/"record.json").read_bytes())
            self.assertEqual(updated["navigator_links"], {"version":"nl-test","items":[new]})
            self.assertEqual((directory/prefix/updated["links"]["navigator_crosswalk"]).resolve(),
                             (root/"navigator-links/nl-test/crosswalk.json").resolve())
            actual = json.loads((directory/prefix/"native.jsonld").read_bytes())
            self.assertEqual(actual["schema:sameAs"], [{"@id":"https://example.org/authority"},{"@id":new["w3id"]}])
            self.assertEqual(actual["http://www.w3.org/2000/01/rdf-schema#seeAlso"], [{"@id":new["person_profile"]["navigator_url"]}])
            self.assertEqual(prior.read_bytes(), json_bytes(person))
            revise_snapshot(root,config,binding,{key:[new]})
            self.assertEqual((directory/"manifest.json").read_bytes(), report)

    def test_inherited_date_qualification_survives_all_distributions(self):
        source = {**PERSON, "method":"pod-original-identifier"}
        note = {"code":"authority-date-discrepancy", "event":"birth", "catalogue_year":1854, "authority_year":1880,
                "authority":"https://d-nb.info/gnd/136785360",
                "assessment":"https://navigator.modavis.org/api/workbench/occurrences?actor=28S1-FV1N-N&status=authority_conflict",
                "note":{"de":"Abweichendes Geburtsjahr.", "en":"The birth years differ."}}
        doc = nl.document([{**source, "qualification":note}, AREA])
        row = doc["records"]["k1159"][0]
        fields = csv_fields(doc["records"])
        self.assertEqual(csv_fields(nl.document([source])["records"]), CSV_FIELDS)
        self.assertEqual(json.loads(csv_record("k1159",row,fields)["qualification_json"]), note)
        self.assertEqual(csv_record("1002679",doc["records"]["1002679"][0],fields)["qualification_json"], "")
        self.assertEqual(annotation("k1159",row)["rdf:value"]["@value"], note)
        profile = {"id":"k1159", "type":"Person", "links":{}}
        with TemporaryDirectory() as tmp, patch.dict("os.environ",{"OPENMXP_NAVIGATOR_LINKS":tmp}):
            root = Path(tmp)/nl.EDITION
            nl.save(doc,root)
            self.assertEqual(nl.read(root,nl.EDITION)[1],doc["records"])
            nl.attach(profile,nl.EDITION)
        for lang in ("de","en"):
            self.assertIn(note["note"][lang], views.navigator_panel(lang,profile))
        for changes in ({"authority":"javascript:x"},{"assessment":note["assessment"].replace("28S1", "28S0")},{"authority_year":1854}):
            with self.assertRaises(ValueError):
                nl.accepted({**source, "qualification":{**note, **changes}})

    def test_external_notes_preserve_authority_scope_and_evidence(self):
        source = {**PERSON, "method": "pod-original-identifier"}
        note = {"code": "authority-reference-scope", "authority": "https://www.wikidata.org/entity/Q1788786",
                "scope": "organization", "references": ["https://example.org/workshop"],
                "note": {"de": "Der Eintrag bezeichnet die Firma.", "en": "The entry identifies the firm."}}
        source["authority_qualifications"] = [note]
        doc = nl.document([source, AREA])
        row = doc["records"]["k1159"][0]
        fields = csv_fields(doc["records"])
        self.assertNotIn("qualification_json", fields)
        self.assertEqual(json.loads(csv_record("k1159", row, fields)["authority_qualifications_json"]), [note])
        self.assertEqual(csv_record("1002679", doc["records"]["1002679"][0], fields)["authority_qualifications_json"], "")
        body, = annotation("k1159", row)["dcterms:relation"]
        self.assertEqual(body["dcterms:subject"]["@id"], note["authority"])
        self.assertEqual(body["rdf:value"]["@value"], note)
        for lang in ("de", "en"):
            html = views.navigator_panel(lang, {"navigator_links": {"items": [row]}})
            self.assertIn(note["note"][lang], html)
            self.assertIn("Wikidata Q1788786", html)
            self.assertIn('href="https://example.org/workshop"', html)
        bad_scope = {**note, "scope":"chronology"}
        bad_reference = {**note, "references":["javascript:void(0)"]}
        for invalid in ([note, note], [bad_scope], [bad_reference], []):
            with self.assertRaises(ValueError):
                nl.accepted({**source, "authority_qualifications": invalid})
        with self.assertRaises(ValueError):
            nl.accepted({**AREA, "authority_qualifications": [note]})

    def test_disjoint_new_haven_area_views_preserve_one_city_assignment(self):
        primary = "https://navigator.modavis.org/areas/new-haven~d9dOy4Os-_bfkXskP3wbJQD7H-vYGM36"
        other = {"target_id": "locadmin:7d878dcca3cd653358eac681980fd81916fda8c4202d6637",
                 "target_label": "New Haven",
                 "navigator_url": "https://navigator.modavis.org/areas/new-haven~fYeNzKPNZTNY6saBmA_YGRb9qMQgLWY3"}
        city = {"source_id": "1079327", "source_type": "Place", "target_label": "New Haven",
                "target_id": "locadmin:77d74ecb83acfbf6df917b243f7c1b2500fb1febd818cdfa",
                "relation": "geographic-context", "method": "place-us-census-verified-area-views",
                "evidence": ["https://musixplora.modavis.org/version/1/api/v1/entities/1079327"],
                "additional_area_views": [other]}
        doc = nl.document([city, PERSON])
        self.assertEqual(doc["counts"], {"Place/geographic-context": 1, "Person/identity": 1})
        row, = doc["records"]["1079327"]
        self.assertEqual(row["navigator_url"], primary)
        fields = csv_fields(doc["records"])
        self.assertEqual(json.loads(csv_record("1079327", row, fields)["additional_area_views_json"]), [other])
        self.assertEqual(csv_record("k1159", doc["records"]["k1159"][0], fields)["additional_area_views_json"], "")
        graph = annotation("1079327", row)
        self.assertEqual(graph["oa:hasBody"]["oa:hasSource"], {"@id": primary})
        related, = graph["dcterms:relation"]
        self.assertEqual(related, {"@type": "oa:SpecificResource", "oa:hasSource": {"@id": other["navigator_url"]},
                                   "dcterms:identifier": other["target_id"], "rdfs:label": "New Haven"})
        profile = {"id": "1079327", "type": "Place", "links": {}}
        with TemporaryDirectory() as tmp, patch.dict("os.environ", {"OPENMXP_NAVIGATOR_LINKS": tmp}):
            root = Path(tmp)/nl.EDITION
            nl.save(doc, root)
            self.assertEqual(nl.read(root, nl.EDITION)[1], doc["records"])
            nl.attach(profile, nl.EDITION)
        node = {}
        nl.add_jsonld(node, profile)
        self.assertEqual(node, {"http://www.w3.org/2000/01/rdf-schema#seeAlso":
                               [{"@id": primary}, {"@id": other["navigator_url"]}]})
        for lang, title in (("en", "Further organ records for this city"), ("de", "Weitere Orgelnachweise für diese Stadt")):
            html = views.navigator_panel(lang, profile)
            self.assertIn(f'href="{other["navigator_url"]}"', html)
            self.assertIn(title, html)
        invalid_views = ([], [other]*5, [other, other], [{"target_id": city["target_id"], "target_label": "New Haven", "navigator_url": primary}],
                         [{**other, "target_label": "Other city"}], [{**other, "target_id": PERSON["target_id"]}],
                         [{**other, "navigator_url": primary}], [{**other, "navigator_url": "https://example.org/new-haven"}],
                         [{**other, "w3id": "https://w3id.org/modavis/"}])
        for invalid in invalid_views:
            with self.assertRaises(ValueError):
                nl.accepted({**city, "additional_area_views": invalid})
        for changes in ({"source_type": "Person"}, {"relation": "enclosing-area"}, {"method": "place-us-census-boundary"}):
            with self.assertRaises(ValueError):
                nl.accepted({**city, **changes})

    def test_routes_semantics_and_source_conflicts(self):
        self.assertEqual(nl.accepted(AREA)["navigator_url"], LEIPZIG)
        self.assertNotIn("w3id", nl.accepted(AREA))
        self.assertEqual(nl.accepted(PERSON)["w3id"], "https://w3id.org/modavis/entity/28S1-FV1N-N")
        self.assertEqual(nl.accepted({**AREA, "relation":"enclosing-area"})["navigator_url"], LEIPZIG)
        self.assertIn("c0132 ", nl.document([{**PERSON, "source_id":"c0132 "}])["records"])
        for bad in [{**AREA,"relation":"identity"},{**AREA,"navigator_url":"https://elsewhere.org/"},
                    {**PERSON,"target_id":"MDVS:ENTY:../../elsewhere"},{**PERSON,"source_type":"Place"},
                    {**PERSON,"evidence":[]},{**AREA,"birthplace":"private"}]:
            with self.assertRaises(ValueError):
                nl.document([bad])
        with self.assertRaises(ValueError):
            nl.document([PERSON,{**PERSON,"target_id":"MDVS:ENTY:88BM-G2FN-N"}])

    def test_official_membership_requires_own_level_parent_and_no_existing_child_link(self):
        from ops.reconciliation.assemble import register_links
        method = "place-official-czech-district-"
        parent_url = "https://musixplora.modavis.org/version/1/id/1002679"
        child_url = "https://musixplora.modavis.org/version/1/id/1000001"
        register = "https://csu.gov.cz/official-register"
        parent = {**AREA, "method": method + "register", "evidence":[parent_url, register, "POD witness"]}
        child = {**AREA, "source_id":"1000001", "relation":"enclosing-area", "method":method + "membership",
                 "evidence":[child_url, parent_url, register, "POD witness"]}
        with TemporaryDirectory() as tmp:
            inp = Path(tmp)/"register.jsonl"
            def assemble(rows, state):
                inp.write_text("".join(json.dumps(r) + chr(10) for r in rows))
                return register_links(state, [inp], set())
            state = {}
            self.assertEqual(assemble([child, parent], state), {"new_place":1, "new_enclosing":1})
            self.assertEqual(state["1000001"]["relation"], "enclosing-area")
            for rows, base in (([child], {}), ([child], state.copy()),
                               ([{**child, "evidence":[child_url, register, "POD witness"]}, parent], {})):
                with self.assertRaises(ValueError):
                    assemble(rows, base)

    def test_api_portable_and_rdf_agree(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            doc = nl.document([AREA,PERSON])
            info = nl.save(doc, root / nl.EDITION)
            with patch.dict("os.environ",{"OPENMXP_NAVIGATOR_LINKS":tmp}):
                profile = {"id":"1002679","type":"Place","label":"Leipzig","links":{}}
                nl.attach(profile,nl.EDITION)
                self.assertEqual(profile["links"]["navigator_crosswalk"], nl.API + "/" + info["file"])
                value = profile["navigator_links"]["items"][0]
                self.assertEqual(value["navigator_url"], LEIPZIG)
                node = {"http://www.w3.org/2000/01/rdf-schema#seeAlso":{"@id":"https://example.org/stored"}}
                nl.add_jsonld(node,profile)
                self.assertNotIn("schema:sameAs",node)
                self.assertEqual(len(next(iter(node.values()))),2)
                self.assertIn('href="' + LEIPZIG + '"', views.navigator_panel('de',profile))
                self.assertNotIn("W3ID",views.navigator_panel('de',profile))
                self.assertIsNone(nl.installed("ed-00000000000000000000"))
                static = root/"portable"
                binding = nl.export_portable(static,nl.EDITION,nl.INDEX)
                folder = static/binding["directory"]
                shard = nl.sha(b"1002679")[:2]
                raw = (folder/(shard+".json.gz")).read_bytes()
                self.assertEqual(json.loads(gzip.decompress(raw))["1002679"],[value])
                self.assertEqual(nl.sha(raw),binding["shards"][shard])
                self.assertEqual(nl.sha((folder/info["file"]).read_bytes()),info["sha256"])
                with self.assertRaises(ValueError):
                    nl.export_portable(static,nl.EDITION,"0"*64)
            malformed = deepcopy(info)
            malformed["edition"]["id"] = "other"
            (root/nl.EDITION/"manifest.json").write_text(json.dumps(malformed))
            with self.assertRaises(ValueError):
                nl.read(root/nl.EDITION,nl.EDITION)

    def test_server_uses_a_bounded_verified_lookup(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            info = nl.save(nl.document([PERSON, AREA]), root/nl.EDITION)
            with patch.dict("os.environ",{"OPENMXP_NAVIGATOR_LINKS":tmp}), patch.object(nl,"read",side_effect=AssertionError("bulk parse on request")):
                from concurrent.futures import ThreadPoolExecutor
                nl._cached_shard.cache_clear()
                def request(_):
                    profile = {"id":"k1159","type":"Person","links":{}}
                    nl.attach(profile,nl.EDITION)
                    return profile["navigator_links"]["items"][0]["w3id"]
                with ThreadPoolExecutor(max_workers=8) as pool:
                    self.assertEqual(len(set(pool.map(request,range(16)))),1)
                self.assertEqual(nl._cached_shard.cache_info().misses,1)
                self.assertEqual(nl._cached_shard.cache_info().maxsize,12)
                key=nl.sha(b"1002679")[:2]
                (root/nl.EDITION/(key+".json.gz")).write_bytes(b"bad")
                with self.assertRaisesRegex(ValueError,"checksum"):
                    nl.attach({"id":"1002679","type":"Place","links":{}},nl.EDITION)

    def test_rendered_person_has_names_and_a_single_navigator_destination(self):
        import editions
        from types import SimpleNamespace
        item = nl.accepted(PERSON)
        profile = {"id":"k1159","type":"Person","record_status":"master","links":{},"label":"Stephan Cuntz",
                   "names":[{"type":"name","value":"Stephan Cuntz"}],"navigator_links":{"items":[item]},
                   "external_concordance":{"items":[{"scheme":"modavis-actor","uri":item["w3id"],"value":item["target_id"]}]}}
        edition = SimpleNamespace(id=nl.EDITION,number=1,selector="1",issued="2026-11-20",version_doi=None)
        with editions.selected(edition):
            markup=views.record("de",profile)
        for key in ("w3id","navigator_url"):
            self.assertEqual(markup.count('href="'+item[key]+'"'),1)
        self.assertIn('Stephan Cuntz',markup)

    def test_legacy_and_companion_show_one_target(self):
        item=nl.accepted(PERSON)
        profile={"label":"Stephan Cuntz","navigator_links":{"items":[item]}}
        refs=[{"scheme":"modavis-actor","value":item["target_id"],"uri":item["w3id"]}]
        self.assertEqual(nl.display_items(profile,refs),[item])
        self.assertEqual(nl.legacy_links(profile,refs)[0]["navigator_url"],item["navigator_url"])
        self.assertEqual(nl.legacy_links(profile,[{**refs[0],"uri":"javascript:alert(1)"}]),[])
