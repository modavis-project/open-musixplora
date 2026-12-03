"""Verify the relationship-graph embed overlay at a nested Pages project path."""

import re
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import urljoin, urlsplit

import guides
import portable_graph_embeds
import visualizations


class GraphEmbedOverlayTests(unittest.TestCase):
    def test_project_relative_discovery_and_public_files(self):
        project = "https://example.test/a/catalogue/"
        with TemporaryDirectory() as work:
            root = Path(work)
            version = root / "version/1"
            version.mkdir(parents=True)
            catalogue = version / "catalogue.mjs"
            catalogue.write_bytes((portable_graph_embeds.SOURCE.parent / "static-site/catalogue.mjs").read_bytes())
            guides.export_static(version, preview=False)
            visualizations.export_static(version, 1, preview=False)
            index = version / "index.json"
            index.write_bytes(b'{"archive": "preserve bytes"}\n')

            portable_graph_embeds.install(root, version)
            portable_graph_embeds.install(root, version)

            embeds = root / "embeds"
            self.assertEqual({item.relative_to(embeds).as_posix() for item in embeds.rglob("*") if item.is_file()},
                             set(portable_graph_embeds.FILES))
            for name in portable_graph_embeds.FILES:
                self.assertEqual((embeds / name).read_bytes(), (portable_graph_embeds.SOURCE / name).read_bytes())
            self.assertEqual(catalogue.read_text().count(portable_graph_embeds.HOME_LINK), 1)
            self.assertEqual(index.read_bytes(), b'{"archive": "preserve bytes"}\n')

            for lang in ("en", "de"):
                for page in (version / f"visualizations-{lang}.html", version / "guides" / lang / "index.html"):
                    address = project + page.relative_to(root).as_posix()
                    section = page.read_text().split('<section id="graph-embeds"', 1)[1].split("</section>", 1)[0]
                    hrefs = [urljoin(address, value) for value in re.findall(r'href="([^"]+)"', section)]
                    self.assertEqual(hrefs, [project + f"embeds/?lang={lang}",
                                             project + "embeds/guide.html" + ("#de" if lang == "de" else "")])
                    for href in hrefs:
                        asset = root / urlsplit(href).path.removeprefix(urlsplit(project).path)
                        self.assertTrue(asset.exists(), href)
