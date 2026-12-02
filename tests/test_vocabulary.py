"""Regression checks for English access and archival wording."""
import unittest
from copy import deepcopy
from urllib.parse import unquote

from vocabulary import enrich, list_concepts


def term(scheme, code, label):
    return {"scheme": "musixplora:" + scheme, "code": code, "label": label}


class VocabularyTests(unittest.TestCase):
    def test_all_concepts_have_unique_resolvable_ids(self):
        records = list_concepts()
        self.assertEqual(1467, len(records))
        self.assertEqual(len(records), len({row["id"] for row in records}))
        for row in records:
            prefix, group, scheme, key = row["id"].split("/")
            self.assertEqual((prefix, group, scheme), ("", "vocab", row["scheme"]))
            self.assertTrue(unquote(key))
            self.assertTrue(row["labels"]["de"])
            available = row["translation_status"] == "available"
            self.assertEqual(available, bool(row["labels"].get("en")))

    def test_real_historical_occupation_is_verbatim(self):
        original = [
            {"type": "historical_occupation_or_title", "value": value}
            for value in ("Churfürstlicher Rath", "Concert-Meister", "Musicus",
                          "suonador da camera di violoncello")
        ]
        profile = {"id": "a0003", "classifications": deepcopy(original)}
        profile["classifications"].append({"type": "music_occupation", "value": "Komponist",
                                           "controlled_term": term("music-occupation", "12.01.01.", "Komponist")})
        result = enrich(profile)
        self.assertIs(result, profile)
        self.assertEqual(original, result["classifications"][:4])
        occupation = result["classifications"][-1]
        self.assertEqual(occupation["value"], "Komponist")
        concept = occupation["controlled_term"]
        self.assertEqual(concept["label"], "composer")
        self.assertEqual(concept["language"], "en")
        self.assertEqual(concept["source_label"], "Komponist")
        self.assertEqual(concept["labels"], {"de": "Komponist", "en": "composer"})
        self.assertEqual(concept["id"], "/vocab/music-occupation/12.01.01.")

    def test_scheme_specific_codes_and_original_code_absence(self):
        obj = enrich(term("work-form", "3.1.", "Musikinstrument"))
        media = enrich(term("media-format", "3.1.", "Lochplatte"))
        self.assertNotEqual(obj["id"], media["id"])
        self.assertEqual(obj["label"], "musical instrument")
        self.assertEqual(media["label"], "perforated disc")
        musician = enrich({"scheme":"musixplora:music-occupation", "label":"Musiker"})
        self.assertNotIn("code", musician)
        self.assertTrue(musician["id"].endswith("/uncoded-01"))
        self.assertEqual(musician["label"], "musician")

    def test_one_contribution_preserves_distinct_forms(self):
        actor = enrich(term("contribution-role", "03.06.02.", "Gutachter"))
        action = enrich(term("contribution-role", "03.06.02.", "Begutachtung"))
        self.assertEqual(actor["id"], action["id"])
        self.assertEqual(actor["label"], "appraiser")
        self.assertEqual(action["label"], "appraisal")
        repeated = deepcopy(action)
        self.assertEqual(enrich(repeated), action)
        female = enrich(term("contribution-role", "01.01.", "Komponistin"))
        self.assertEqual(female["label"], "composer")
        self.assertEqual(female["labels"]["de"], "Komponistin")

    def test_step_from_bach_to_hildebrandt_preserves_direction(self):
        edge = {"direction": "outgoing", "role": "Netzwerk", "subject": {"id":"b1316"},
                "object": {"id":"h2962"}, "controlled_term": term("relationship-type", "8", "Persönlicher Umkreis")}
        enrich(edge)
        self.assertEqual(edge["role"], "network")
        self.assertEqual(edge["source_role"], "Netzwerk")
        self.assertEqual(edge["role_term"]["id"], "/vocab/relationship-role/8~0")
        self.assertEqual(edge["controlled_term"]["label"], "personal circle")
        self.assertEqual(edge["direction"], "outgoing")
        self.assertEqual(edge["object"]["id"], "h2962")
        self.assertEqual(edge, enrich(deepcopy(edge)))

    def test_pending_or_undefined_terms_are_never_substituted(self):
        for scheme, code, original in (("music-occupation","20.04.01.","Spielgraf"),("media-format","2.0.","Zahlmedien")):
            item = enrich(term(scheme, code, original))
            self.assertEqual(item["label"], original)
            self.assertEqual(item["language"], "de")
            self.assertEqual(item["translation_status"], "pending")
            self.assertNotIn("en", item["labels"])
        unknown = {"term_status": "unmapped", "source_term": {"scheme": "musixplora:relationship-type", "code":"22"}}
        self.assertEqual(unknown, enrich(deepcopy(unknown)))

    def test_reused_crosswalks_are_scoped_to_catalogue_concepts(self):
        records = list_concepts()
        reviewed = {row["labels"]["de"]:row["mappings"][0] for row in records if "mappings" in row}
        self.assertEqual(len(reviewed), 7)
        self.assertEqual(reviewed["Orgelbauer"]["concept"], "occupation.organ_builder")
        self.assertEqual(reviewed["Hof"]["relation"], "contextual")
        self.assertNotIn("Concert-Meister", reviewed)


if __name__ == "__main__":
    unittest.main()
