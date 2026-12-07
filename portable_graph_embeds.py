"""Install the public relationship-graph tools beside the archived Portable edition."""

import json
from pathlib import Path
import shutil

import visualizations


SOURCE = Path(__file__).with_name("embeds")
GRAPH_ASSETS = {
    "web": ("relationship-graph.mjs", "relationship-graph.css"),
    "static-site": ("record-site.mjs", "record-site.css", "record-reader.mjs"),
}
FILES = (
    "index.html", "studio.js", "studio.css", "guide.html", "guide.css", "DATA-SOURCES.md",
    "widget/graph.html", "widget/graph.css", "widget/graph.js", "widget/data.js",
    "widget/source-manifest.json",
)
HOME_LINK = (
    '    ["../../embeds/?lang=" + lang, '
    't("Build a graph embed", "Graphen zum Einbetten erstellen")],\n'
)


def update(page, before, after):
    source = page.read_text(encoding="utf-8")
    if source.count(after) == 1:
        return
    if source.count(before) != 1 or after in source:
        raise ValueError(f"Unexpected Portable discovery markup in {page}")
    page.write_text(source.replace(before, after), encoding="utf-8")


def install(root, version):
    """Copy the maintained widget and add relative links from the new deployment."""
    for relative in FILES:
        destination = root / "embeds" / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SOURCE / relative, destination)

    marker = "  const research = [\n"
    update(version / "catalogue.mjs", marker, marker + HOME_LINK)
    if all((version / f"graph-{lang}.html").is_file() for lang in ("en", "de")):
        for directory, names in GRAPH_ASSETS.items():
            for name in names:
                shutil.copyfile(SOURCE.parent / directory / name, version / name)
        path = version / "site.json"
        settings = json.loads(path.read_bytes())
        settings["relationshipGraph"] = True
        path.write_text(json.dumps(settings, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        topology = version / "relationship-topology.json"
        if topology.is_file():
            descriptor = json.loads(topology.read_bytes())
            if descriptor["edition"] != settings["edition"]["id"]:
                raise ValueError("The canvas topology does not belong to the staged edition")
            visualizations.export_node_board(version, settings["edition"]["number"], descriptor, settings["indexSha256"])
    for lang in ("en", "de"):
        labels = (("Graph embeds", "Build an embed", "Read the embedding guide") if lang == "en" else
                  ("Graphen einbetten", "Einbettung erstellen", "Anleitung zum Einbetten lesen"))
        pages = [
            (version / f"visualizations-{lang}.html", "../../embeds/"),
            (version / "guides" / lang / "index.html", "../../../../embeds/"),
        ]
        if (graph := version / f"graph-{lang}.html").is_file():
            pages.append((graph, "../../embeds/"))
        for page, relative in pages:
            guide_fragment = "#de" if lang == "de" else ""
            panel = (f'<section id="graph-embeds" aria-labelledby="graph-embeds-title">'
                     f'<h2 id="graph-embeds-title">{labels[0]}</h2>'
                     f'<ul><li><a href="{relative}?lang={lang}">{labels[1]}</a></li>'
                     f'<li><a href="{relative}guide.html{guide_fragment}">{labels[2]}</a></li></ul></section>\n')
            update(page, "</main>", panel + "</main>")
