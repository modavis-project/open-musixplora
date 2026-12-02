import unittest
from portable_viewer import render


class PortableViewerTests(unittest.TestCase):
    def test_binds_index_and_localises_evidence_without_remote_dependencies(self):
        html = render("f" * 64)
        self.assertIn('"' + "f" * 64 + '"', html)
        self.assertNotIn("__INDEX_SHA256__", html)
        self.assertNotIn("__COLLECTIONS__", html)
        self.assertNotIn("<script src=", html)
        self.assertIn("Personeneintrag", html)
        self.assertIn("portable_records.py", html)
        self.assertIn("Content-Range", html)

    def test_explicit_mirror_binding_and_local_default(self):
        from html.parser import HTMLParser

        values = []

        class Meta(HTMLParser):
            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if tag == "meta" and attrs.get("name") == "openmusixplora-archive-url":
                    values.append(attrs["content"])

        remote = "https://zenodo.org/api/records/123/files/records.zip/content"
        Meta().feed(render("a" * 64))
        Meta().feed(render("a" * 64, remote))
        self.assertEqual(values, ["", remote])
        for url in (
            "http://example.org/archive.zip",
            "https://example.org",
            "https://a:b@example.org/a.zip",
            "//example.org/a.zip",
            "https://example.org/a.zip#fragment",
            " https://example.org/a.zip",
        ):
            with self.assertRaises(ValueError):
                render("a" * 64, url)

    def test_rejects_unset_or_ill_formed_fingerprint(self):
        for value in ("", "F" * 64, "z" * 64):
            with self.assertRaises(ValueError):
                render(value)
