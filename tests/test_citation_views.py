"""Citation and provenance essentials remain usable as ordinary bilingual HTML."""

from html import unescape
import re
from html.parser import HTMLParser
from urllib.parse import unquote_to_bytes
from types import SimpleNamespace
import unittest

import editions
import resources
import views


class CitationViewsTests(unittest.TestCase):
    def setUp(self):
        self.edition = SimpleNamespace(
            id="ed-" + "3" * 20, number=2, selector="2", issued="2026-11-20", version_doi=None
        )
        self.enterContext(editions.selected(self.edition))
        self.key = "01328f3caffc69210baf3084-1"

    def test_citation_contains_original_identifier_date_and_edition_specific_url_without_script(
        self,
    ):
        record = {
            "id": " p2190",
            "label": "A & B",
            "type": "Entity",
            "links": {},
            "record_status": "reference_only",
        }
        html = views.record("de", record)
        self.assertIn("<summary>Diesen Eintrag zitieren</summary>", html)
        self.assertIn("Datenausgabe 2 (20. November 2026)", html)
        self.assertIn('href="/version/2/id/%20p2190"', html)
        self.assertIn("A &amp; B", html)
        self.assertLess(
            html.index("Diesen Eintrag zitieren"), html.index('class="tabs"')
        )
        self.assertIn('type="button" hidden data-copy-citation', html)
        self.assertNotIn("/contribute", html)

    def test_record_exposes_dataset_metadata_without_attributing_subject_as_author(
        self,
    ):
        class Head(HTMLParser):
            def handle_starttag(reader, tag, attrs):
                values = dict(attrs)
                if tag == "meta" and "name" in values:
                    fields[values["name"]] = values["content"]
                if tag == "link" and values.get("rel") == "cite-as":
                    targets.append(values["href"])

        doc = dict(
            id="A %",
            label="Éléonore & Co.",
            type="Person",
            links={},
            record_status="master",
        )
        for lang in ("de", "en"):
            fields, targets = {}, []
            Head().feed(views.record(lang, doc))
            self.assertEqual(targets, [editions.citation_url("/id/A%20%25")])
            self.assertEqual(fields["DC.type"], "Dataset")
            self.assertEqual(fields["DC.title"], doc["label"])
            self.assertEqual(fields["DC.date"], self.edition.issued)
            self.assertEqual(fields["z.identifier"], doc["id"])
            self.assertEqual(fields["z.versionNumber"], "2")
            self.assertEqual(fields["citation_public_url"], targets[0])
            self.assertNotIn("DC.creator", fields)
            self.assertIn('name="DC.creator" content="Ukolov, Dominik"',
                          views.dataset_metadata("openMusiXplora", "https://example.org/version/1/downloads", "1"))
            self.assertNotIn('rel="cite-as"', resources.citation_guide(lang, None))

    def test_evidence_groups_source_rows_with_localised_labels(self):
        token = self.key.split("-")[0]
        href = "/api/v1/evidence/" + self.key
        row = dict(evidence=[href, href, "/api/v1/evidence/" + token + "-2"])
        categories = {token: "Person record"}
        for lang, expected in (
            ("en", "Person record · Row 1"),
            ("de", "Personeneintrag · Zeile 1"),
        ):
            markup = views.evidence_links(lang, row, categories)
            self.assertIn(expected + "</a>", markup)
            self.assertIn("(2)</summary>", markup)
            self.assertNotIn(">" + self.key + "</a>", markup)
            self.assertEqual(markup.count(expected + "</a>"), 1)
        items = [
            dict(href=href, id=self.key, collection="Person record", source_row=1),
            dict(
                href=href + "1",
                id=self.key + "1",
                collection="Person record",
                source_row=11,
            ),
        ]
        doc = dict(
            id="a0003",
            label="Dall’Abaco",
            type="Person",
            links={},
            record_status="master",
        )
        overview = views.section(
            "de", doc, "evidence", items, {}, 0, 25, False, categories
        )
        self.assertEqual(overview.count("<h2>Personeneintrag</h2>"), 1)
        self.assertIn(">Zeile 11</a>", overview)

    def test_history_notice_identifies_superseded_record_in_both_languages(self):
        entry = {
            "id": "Old",
            "type": "Person",
            "label": "Old name",
            "links": {},
            "record_status": "historical_notice",
            "catalogue_history": {
                "status": "merged",
                "reason": {"en": "Same person & spelling", "de": "Namensform <A>"},
                "previous": "/version/1/id/Old",
                "replacement": "/id/New",
            },
        }
        for lang, phrase in (
            ("de", "Namensform &lt;A&gt;"),
            ("en", "Same person &amp; spelling"),
        ):
            markup = views.record(lang, entry)
            self.assertIn(phrase, markup)
            self.assertIn('href="/version/1/id/Old"', markup)
            self.assertIn('href="/id/New"', markup)
        entry["catalogue_history"]["replacement"] = "javascript:invalid"
        self.assertNotIn("javascript:", views.history_notice("en", entry))

    def test_july_source_citation_keeps_retrieval_date_separate_from_edition_date(self):
        record = {
            "id": "3000401",
            "label": "Universitätsarchiv Leipzig",
            "record_status": "snapshot_reference",
        }
        citation = views.record_citation("en", record)
        self.assertIn("Leipzig API retrieval, 13 July 2026", citation)
        self.assertIn("edition 2 (20 November 2026)", citation)
        self.assertIn(editions.citation_url("/id/3000401"), citation)
        markup = views.evidence_links(
            "de", {"evidence": ["/api/v1/place-snapshot/places/1002679"]}
        )
        self.assertIn('href="/de/place-snapshot/places/1002679"', markup)

    def test_references_lead_to_plain_language_source_details_and_the_underlying_data(
        self,
    ):
        href = "/api/v1/evidence/" + self.key
        self.assertIn(
            'href="/de/evidence/' + self.key + '"',
            views.evidence_links("de", {"evidence": [href]}),
        )
        row = {
            "id": self.key,
            "collection": "Person record",
            "source_row": 1,
            "source_sha256": "1" * 64,
            "source_row_sha256": "2" * 64,
        }
        detail = views.evidence_detail("de", row)
        for item in (
            "Personeneintrag · Zeile 1",
            "beginnt bei null",
            row["source_row_sha256"],
            row["source_sha256"],
            href,
            "/de/citation#evidence",
            editions.citation_url("/evidence/" + self.key),
        ):
            self.assertIn(item, detail)

    def test_downloadable_ris_is_utf8_and_keeps_the_edition_and_original_id(self):
        markup = views.citation_panel(
            "de", "Éléonore\nAU  - Spurious", "/id/a0003", "Zitieren", "a0003"
        )
        href, name = re.search(
            r'<a href="(data:[^"]+)" download="([^"]+)">', markup
        ).groups()
        mime, encoded = unescape(href).split(",", 1)
        self.assertEqual(mime, "data:application/x-research-info-systems;charset=utf-8")
        self.assertEqual(name, "openMusiXplora-a0003-v2.ris")
        lines = unquote_to_bytes(encoded).decode("utf-8").split("\r\n")
        self.assertEqual(lines[0], "TY  - DATA")
        self.assertIn("TI  - Éléonore AU  - Spurious", lines)
        self.assertFalse(any(line.startswith("AU  -") for line in lines))
        for field in (
            "ET  - 2",
            "DA  - 2026/11/20/",
            "PY  - 2026",
            "NV  - a0003",
            "UR  - " + editions.citation_url("/id/a0003"),
        ):
            self.assertIn(field, lines)
        self.assertEqual(lines[-2:], ["ER  -", ""])

    def test_guide_and_latest_link(self):
        for lang, current_label, archived_label, date in (
            (
                "de",
                "Aktuelle Datenausgabe",
                "Archivierte Datenausgabe",
                "20. November 2026",
            ),
            ("en", "Current edition", "Archived edition", "20 November 2026"),
        ):
            with self.subTest(lang=lang):
                guide = resources.citation_guide(lang, None)
                self.assertIn('id="evidence"', guide)
                self.assertIn('href="/' + lang + '/id/3000401"', guide)
                self.assertIn('href="/id/a0003" data-current', guide)
                self.assertIn(
                    'href="/version/2/id/a0003">/version/2/id/a0003</a>', guide
                )
                self.assertNotIn(self.edition.id, guide)
                path = "/" + lang + "/search"
                query = {"q": "Silbermann", "cursor": "25", "release": "retired"}
                current = views.edition_context(
                    lang, self.edition, path, query, is_current=True
                )
                self.assertIn(f"{current_label}: 2 ({date})", current)
                self.assertNotIn("<a ", current)
                context = views.edition_context(
                    lang, self.edition, path, query, is_current=False
                )
                self.assertIn(f"{archived_label}: 2 ({date})", context)
                self.assertIn(
                    'href="/' + lang + '/search?q=Silbermann&cursor=25" data-current',
                    unescape(context),
                )
                self.assertNotIn("retired", context)
