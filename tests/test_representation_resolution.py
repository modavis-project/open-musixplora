"""Identifiers, edition graph profiles and explicitly selected JSON media."""
import http.client
import shutil
import tempfile
import unittest
from pathlib import Path

from ops.apache_loopback import apache
from ontology_profile import PROFILE
from server import negotiated_graph


class ResolutionTests(unittest.TestCase):
    def test_weighted_graph_formats(self):
        self.assertEqual(negotiated_graph("text/turtle"), "cidoc-crm")
        self.assertIsNone(negotiated_graph("text/turtle;q=0, text/html"))
        self.assertEqual(negotiated_graph('application/ld+json;profile="' + PROFILE + '"'), "modon")
        self.assertIsNone(negotiated_graph("application/ld+json"))
        self.assertIsNone(negotiated_graph('application/ld+json;profile="' + PROFILE + '";q=0.2, application/ld+json;q=0.8'))

    @unittest.skipUnless(shutil.which("httpd") or shutil.which("apache2"), "Local Apache is required")
    def test_explicit_json_with_linked_data_accept(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            base.chmod(0o755)
            rules = base / "www/musixplora/.htaccess"
            rules.parent.mkdir(parents=True)
            shutil.copyfile(root / "w3id/musixplora/.htaccess", rules)
            with apache(base) as port:
                for prefix in ("", "version/1/"):
                    conn = http.client.HTTPConnection("localhost", port, timeout=5)
                    try:
                        conn.request("GET", "/musixplora/" + prefix + "id/c0132%20/json?unused=1",
                                     headers={"Accept": "application/ld+json"})
                        r = conn.getresponse()
                        self.assertEqual(r.status, 303)
                        self.assertEqual(r.getheader("Location"),
                                         "https://musixplora.modavis.org/" + prefix + "api/v1/entities/c0132%20?format=json")
                    finally:
                        conn.close()
