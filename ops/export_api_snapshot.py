"""Export numbered API responses and their evidence to ordinary static files.

Run against a local read-only catalogue. Publish the finished directory beside
record.html in the same Portable edition. The edition file stays unmodified.
"""
import argparse
import gzip
from html import escape
import hashlib
import re
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote, unquote, urlsplit
from urllib.request import urlopen
from uuid import uuid4

ORIGIN = "https://musixplora.modavis.org"
SECTIONS = ("relationships", "identifiers", "statements", "evidence")


def key(text):
    return hashlib.sha256(text.encode()).hexdigest()


def record_dir(identifier):
    digest = key(identifier)
    return "entities/" + digest[:2] + "/" + digest


def json_bytes(doc):
    return (json.dumps(doc, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n").encode()


class Snapshot:
    def __init__(self, source, edition, root, identifiers, *, preview=False, navigator_binding=None):
        self.preview = preview
        self.navigator_binding = navigator_binding
        self.source = source.rstrip("/")
        self.version = f"/version/{edition}"
        self.root = root
        self.ids = set(identifiers)
        self.resources = {}
        self.inventory = {}
        self.context = self.fetch(self.version + "/context.jsonld")["@context"]
        self.release = self.fetch(self.version + "/api/v1/release")

    def request(self, path):
        if not path.startswith(self.version + "/") or path.startswith("//"):
            raise ValueError("Unexpected source edition in " + path)
        with urlopen(self.source + path, timeout=180) as response:
            return response.read()

    def fetch(self, path):
        return json.loads(self.request(path))

    def write(self, path, body):
        dest = self.root / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(body)
        self.inventory[path] = {"bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()}

    def relative(self, dest, current):
        return os.path.relpath(dest, os.path.dirname(current) or ".")

    def shared(self, path):
        if path not in self.resources:
            digest = key(path)
            self.resources[path] = "resources/" + digest[:2] + "/" + digest + ".json"
        return self.resources[path]

    def link(self, value, current, field):
        if value.startswith(ORIGIN + "/"):
            path = value[len(ORIGIN):]
        elif value.startswith("/") and not value.startswith("//"):
            path = value
        else:
            return value
        short = path.removeprefix(self.version) if path.startswith(self.version + "/") else path
        route = urlsplit(short)
        pieces = [unquote(p) for p in route.path.strip("/").split("/")]
        if field in ("citation", "id", "@id", "concept_id", "citation_base", "attributed_to") or (field == "url" and pieces[:1] == ["id"]):
            return ORIGIN + path
        if pieces == ["api", "v1", "release"] and field == "url":
            return self.relative("release.json", current)
        if pieces[:1] == ["id"] and len(pieces) == 2:
            return self.relative("../record.html", current) + "?id=" + quote(pieces[1], safe="")
        if pieces[:3] == ["api", "v1", "entities"] and len(pieces) >= 4:
            ident = pieces[3]
            if ident not in self.ids:
                return self.relative("../record.html", current) + "?id=" + quote(ident, safe="")
            if len(pieces) == 4:
                return self.relative(record_dir(ident) + "/record.json", current)
            if len(pieces) == 5 and pieces[4] in (*SECTIONS, "ontology"):
                name = pieces[4] + ("-1.jsonld" if pieces[4] == "ontology" else "-1.json")
                return self.relative(record_dir(ident) + "/" + name, current)
        if (len(pieces) == 4 and pieces[:3] == ["api", "v1", "navigator-links"]
                and re.fullmatch(r"navigator-links-[0-9a-f]{64}\.json", pieces[3])):
            binding = self.navigator_binding
            if (binding and pieces[3] == binding.get("file")
                    and binding.get("directory") == "navigator-links/nl-" + pieces[3].removeprefix("navigator-links-")[:20] + "/"):
                return self.relative("../" + binding["directory"] + pieces[3], current)
            return self.relative(self.shared(self.version + short), current)
        if pieces[:1] == ["data"] and len(pieces) == 3 and pieces[1] in ("modon", "cidoc-crm"):
            suffix = ".ttl" if pieces[1] == "cidoc-crm" else ".jsonld"
            ident = pieces[2].removesuffix(suffix)
            return self.relative(record_dir(ident) + "/" + pieces[1] + suffix, current)
        if pieces == ["downloads"] and not route.query:
            return self.relative("../index.html", current) + "?view=edition"
        if pieces == ["openapi.json"] or pieces in (["downloads", "manifest.json"], ["downloads", "place-snapshot-manifest.json"]):
            return self.relative(self.shared(self.version + short), current)
        if pieces == ["api", "v1", "release"] and not route.query:
            return self.relative("release.json", current)
        if pieces == ["web", "kinoorgel-recordings.json"]:
            return self.relative("../kinoorgel-recordings.json", current)
        if pieces[:1] == ["vocab"]:
            short = "/api/v1" + short
            pieces = ["api", "v1", *pieces]
        if pieces[:2] == ["api", "v1"] and len(pieces) > 2 and pieces[2] in (
              "place-snapshot", "vocab", "evidence", "annotations", "entities", "editions", "concordance", "edition-description"):
            return self.relative(self.shared(self.version + short), current)
        return ORIGIN + path

    def localize(self, value, current, field=""):
        if isinstance(value, dict):
            return {k: self.localize(v, current, k) for k, v in value.items()}
        if isinstance(value, list):
            return [self.localize(v, current, field) for v in value]
        if isinstance(value, str) and (value.startswith(("/version/", "/api/v1/", "/vocab/", "/downloads/")) or field in ("id", "@id", "url", "href", "next", "evidence", "citation", "self",
                "release", "html", "place_snapshot", "editorial_annotations", "listening_samples", *SECTIONS,
                "ontology", "modon", "cidoc-crm", "attributed_to", "replacement", "source_url", "edition_description", "place_url", "concordance")):
            return self.link(value, current, field)
        return value

    def entity(self, ident):
        api = self.version + "/api/v1/entities/" + quote(ident, safe="")
        directory = record_dir(ident) + "/"
        profile = self.fetch(api)
        if profile["id"] != ident or profile["catalogue_edition"] != self.release["edition"]["id"]:
            raise ValueError("Source edition or original ID changed during export")
        path = directory + "record.json"
        self.write(path, json_bytes(self.localize(profile, path)))
        native = self.fetch(api + ".jsonld")
        if native["@context"] != ORIGIN + self.version + "/context.jsonld":
            raise ValueError("Unexpected native JSON-LD context")
        self.write(directory + "native.jsonld", json_bytes({**native, "@context": self.context}))
        for section in (*SECTIONS, "ontology"):
            next_page = api + "/" + section + "?limit=100"
            number = 0
            count = 0
            visited = set()
            while next_page:
                if next_page in visited:
                    raise ValueError("Repeated pagination cursor: " + next_page)
                visited.add(next_page)
                number += 1
                page = self.fetch(next_page)
                name = lambda n: section + "-" + str(n) + (".jsonld" if section == "ontology" else ".json")
                path = directory + name(number)
                if section == "ontology":
                    next_page = None
                    for node in page["@graph"]:
                        if "hydra:next" in node:
                            next_page = node["hydra:next"]["@id"].removeprefix(ORIGIN)
                            node["hydra:next"] = {"@id": name(number + 1)}
                else:
                    count += len(page["items"])
                    next_page = page.pop("next", None)
                    page = self.localize(page, path)
                    if next_page:
                        page["next"] = name(number + 1)
                self.write(path, json_bytes(page))
            if section != "ontology" and count != profile[section + "_count"]:
                raise ValueError(f"{ident}: incomplete {section}, got {count}")
        for kind, suffix in (("modon", ".jsonld"), ("cidoc-crm", ".ttl")):
            self.write(directory + kind + suffix, self.request(self.version + "/data/" + kind + "/" +
                                                               quote(ident, safe="") + suffix))
        return {"id": ident, "type": profile["type"], "label": profile["label"], "json": directory + "record.json",
                "jsonld": directory + "native.jsonld", "modon": directory + "modon.jsonld",
                "cidoc-crm": directory + "cidoc-crm.ttl"}

    def build(self):
        self.write("context.jsonld", json_bytes({"@context": self.context}))
        self.write("release.json", json_bytes(self.localize(self.release, "release.json")))
        entries = [self.entity(ident) for ident in sorted(self.ids)]
        # Resource processing can discover more evidence, terms and place-response pages.
        seen = set()
        while todo := self.resources.keys() - seen:
            for url in sorted(todo):
                path = self.resources[url]
                if match := re.fullmatch(re.escape(self.version) + r"/api/v1/navigator-links/navigator-links-([0-9a-f]{64})\.json", url):
                    raw = self.request(url)
                    if hashlib.sha256(raw).hexdigest() != match[1]:
                        raise ValueError("Navigator crosswalk differs from its referenced fingerprint")
                    self.write(path, raw)
                else:
                    self.write(path, json_bytes(self.localize(self.fetch(url), path)))
            seen.update(todo)
        manifest = {"format": "openMusiXplora-static-api/1", "edition": self.release["edition"]["number"],
                    "fingerprint": self.release["edition"]["id"], "entities": entries,
                    "contextMap": {ORIGIN + self.version + "/context.jsonld": "context.jsonld"},
                    "files": self.inventory}
        self.write("manifest.json", json_bytes(manifest))
        write_indexes(self.root, manifest, preview=self.preview)


def write_indexes(root, manifest, *, preview=False):
    entries = manifest["entities"]
    for lang in ("de", "en"):
        de = lang == "de"
        title = "API-Dateien der Datenausgabe" if de else "Data edition API files"
        intro = ("Die JSON-Datei enthält die Katalogfelder und Verweise auf Beziehungen, Identifikatoren, Aussagen und Belege."
                 if de else "Each JSON file contains catalogue fields and links to relationships, identifiers, statements and evidence.")
        labels = (
            ("json", "Eintragsprofil (JSON)" if de else "Record summary (JSON)"),
            ("jsonld", "Eintragsbeschreibung in JSON-LD (Schema.org)" if de else "Record description in JSON-LD (Schema.org)"),
            ("modon", "Austauschgraph mit MODAVIS-ON und OMARO (JSON-LD)" if de else "Exchange graph using MODAVIS-ON and OMARO (JSON-LD)"),
            ("cidoc-crm", "CIDOC-CRM-Graph (Turtle)" if de else "CIDOC CRM graph (Turtle)"),
        )
        rows = []
        for row in entries[:50]:
            links = " · ".join('<a href="' + escape(row[k], quote=True) + '">' + label + "</a>"
                              for k, label in labels)
            rows.append("<tr><th scope='row'>" + escape(row["label"]) + " <small>" + escape(row["id"]) +
                        "</small></th><td>" + links + "</td></tr>")
        banner = ""
        if preview:
            label = "Lokale Vorschau" if de else "Local preview"
            caption = "Simulierte URL" if de else "Simulated URL"
            url = f'{ORIGIN}/version/{manifest["edition"]}/representations/index-{lang}.html'
            banner = (f'<div class="location"><div class="frame location-inner"><span>{label} · openMusiXplora Portable</span>'
                      f'<span>{caption} · {url}</span></div></div>')
        summary = ("Datensätze in dieser Dateisammlung" if de else "Records in this file collection")
        code = ("Dateiverzeichnis und Prüfsummen (JSON)" if de else "File inventory and checksums (JSON)")
        catalogue = "Zum Katalog" if de else "Catalogue"
        index = (f'<!doctype html><html lang="{lang}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                 f'<title>{title} {manifest["edition"]}</title><link rel="stylesheet" href="../catalogue.css">{banner}<main class="frame">'
                 f'<p><a href="../index.html?lang={lang}">{catalogue}</a> · <a href="index-{"en" if de else "de"}.html" hreflang="{"en" if de else "de"}">{"English" if de else "Deutsch"}</a></p>'
                 f'<h1>{title} {manifest["edition"]}</h1><p>{intro}</p><p>{summary}: {len(entries):,}.</p>'
                 f'<table><tbody>{"".join(rows)}</tbody></table><p><a href="manifest.json">{code}</a></p></main></html>')
        (root / ("index-" + lang + ".html")).write_text(index, encoding="utf8")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path, help="A new directory inside the Portable edition")
    p.add_argument("--source", required=True, help="Local origin of the catalogue API")
    p.add_argument("--edition", type=int, required=True)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--id", action="append")
    group.add_argument("--locations", type=Path, help="Verified edition record-locations.jsonl.gz for a complete build")
    p.add_argument("--snapshot-sha256", help="Reviewed edition-snapshot.json SHA-256 (required for a full build)")
    p.add_argument("--attach", action="store_true", help="Advertise the finished export in its sibling Portable site.json")
    a = p.parse_args()
    if a.output.exists() or a.edition < 1 or urlsplit(a.source).hostname not in ("localhost", "127.0.0.1", "::1"):
        p.error("Use an unused output directory, a numbered edition and a loopback API")
    ids = a.id
    frozen = None
    site_path = a.output.parent / "site.json"
    if a.attach:
        config = json.loads(site_path.read_bytes())
        if config["edition"]["number"] != a.edition or a.output.name != "representations":
            p.error("Attach the representations directory inside the matching Portable edition")
    if a.locations:
        snapshot_bytes = (a.locations.parent / "edition-snapshot.json").read_bytes()
        if hashlib.sha256(snapshot_bytes).hexdigest() != a.snapshot_sha256:
            p.error("The frozen snapshot must match the supplied SHA-256")
        frozen = json.loads(snapshot_bytes)
        expected = frozen["components"]["record-locations.jsonl.gz"]["sha256"]
        with a.locations.open("rb") as src:
            if hashlib.file_digest(src, "sha256").hexdigest() != expected or frozen["edition"]["number"] != a.edition:
                p.error("The typed location index or its edition does not match the frozen snapshot")
        with gzip.open(a.locations, "rt", encoding="utf8") as f:
            ids = [json.loads(line)["id"] for line in f]
    if not ids or len(ids) != len(set(ids)) or not all(ids):
        p.error("The ID selection must be nonempty and contain unique exact IDs")
    with TemporaryDirectory(dir=a.output.parent, prefix=".api-build-") as tmp:
        stage = Path(tmp) / "snapshot"
        stage.mkdir()
        writer = Snapshot(a.source, a.edition, stage, ids,
                          preview=site_path.exists() and json.loads(site_path.read_bytes()).get("preview", False),
                          navigator_binding=config.get("navigatorLinks") if a.attach else None)
        release = writer.release["edition"]
        if (frozen and (frozen["edition"]["id"] != release["id"] or len(ids) != release["original_ids"])) or (
                a.attach and config["edition"]["id"] != release["id"]):
            p.error("The API, Portable edition and requested index must agree")
        writer.build()
        stage.rename(a.output)
    if a.attach:
        config = json.loads(site_path.read_bytes())
        config["apiSnapshot"] = {"complete": bool(frozen), "ids": [] if frozen else ids,
                                 "manifest": "representations/manifest.json"}
        pending = site_path.with_name(".site-" + uuid4().hex + ".json")
        pending.write_bytes(json_bytes(config))
        pending.replace(site_path)


if __name__ == "__main__":
    main()
