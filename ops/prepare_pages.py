"""Stage the pinned Edition 1 GitHub Pages site in a new directory."""

import argparse
import hashlib
from io import BytesIO
import json
import re
from pathlib import Path, PurePosixPath
import shutil
import stat
import sys
import tempfile
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import edition_credits
import portable_graph_embeds
from documentation import Chapter
from documentation_access import edition_one_archive_files, portable_access
from portable_documentation import resolver
from edition_dates import dataset_date_fields, public_dates
from build_static_site import deposit_status
from ops import edition_download, zenodo_binding
from ops.github_pages import FILE_LIMIT, SITE_LIMIT, check
from ops.verify_native_deposit import check_archive, exact_file, remote_files
from static_editions_reader import StaticEdition
from portable_place_links import write_portable_place_links

INVENTORY = ROOT / "edition/1/files.json"
DEPOSIT_SNAPSHOT = INVENTORY.with_name("edition-snapshot.json")


def extract(stream, directory, entry):
    """Verify the same file handle used for extraction and allow only regular site files."""
    stream.seek(0, 2)
    if stream.tell() != entry["bytes"]:
        raise ValueError("Portable ZIP size differs from the release inventory")
    stream.seek(0)
    if hashlib.file_digest(stream, "sha256").hexdigest() != entry["sha256"]:
        raise ValueError("Portable ZIP SHA-256 differs from the release inventory")
    stream.seek(0)
    with ZipFile(stream) as archive:
        members = archive.infolist()
        names = set()
        total = sum(member.file_size for member in members)
        if total > SITE_LIMIT or total > shutil.disk_usage(directory).free:
            raise ValueError("Extracted site exceeds the GitHub Pages limit or the destination's free space")
        for member in members:
            name = member.filename
            path = PurePosixPath(name)
            if (not path.parts or path.is_absolute() or path.as_posix() != name
                    or "\\" in name or ".." in path.parts or name in names
                    or any(part.startswith(".") for part in path.parts) and name not in {".nojekyll", ".gitattributes"}
                    or member.file_size > FILE_LIMIT or not stat.S_ISREG(member.external_attr >> 16)):
                raise ValueError("Unexpected file in Portable ZIP: " + name)
            names.add(name)
            target = directory.joinpath(*path.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(member) as source, target.open("xb") as output:
                shutil.copyfileobj(source, output, 1 << 20)


def prepare_record_footer(version):
    """The Pages package contains block files. The standalone reader uses a combined ZIP."""
    record = version / "record.html"
    html = record.read_text(encoding="utf-8")
    start = html.index('<details id="offline">')
    end = html.index("</details>", start)
    footer = html[start:end]
    replacements = {
        '<a id="archive-file" href="records.zip">records.zip': '<a id="archive-file" href="guides/en/offline-data.html" lang="en">Offline data guide',
        '<a href="portable_records.py">portable_records.py': '<a href="static_editions_reader.py">static_editions_reader.py</a><a href="portable_records.py">portable_records.py',
        '<a href="portable-SHA256SUMS">SHA-256': '<a href="guides/de/offline-data.html" lang="de">Anleitung zur Offline-Nutzung',
    }
    for old, new in replacements.items():
        if footer.count(new) == 1:
            continue
        if footer.count(old) != 1:
            raise ValueError("Unexpected offline links in the frozen record viewer")
        footer = footer.replace(old, new)
    for guide in ("guides/de/offline-data.html", "guides/en/offline-data.html"):
        if not (version / guide).is_file():
            raise ValueError(f"Portable offline guide is missing: {guide}")
    html = html[:start] + footer + html[end:]
    start = html.index("<noscript")
    end = html.index(">", html.index("</noscript", start)) + 1
    note = """<noscript>Zur Recherche ohne JavaScript siehe die
        <a href="guides/de/offline-data.html" lang="de">Anleitung zur Offline-Nutzung</a>.
        For access without JavaScript, see the <a href="guides/en/offline-data.html" lang="en">offline data guide</a>.</noscript>"""
    record.write_text(html[:start] + note + html[end:], encoding="utf-8")


def prepare_place_links(version, index_hash):
    """Update only the deployed record viewer and its derived place-navigation files."""
    settings_path = version / "site.json"
    settings = json.loads(settings_path.read_bytes())
    if settings["indexSha256"] != index_hash:
        raise ValueError("Portable place references require the edition's pinned index")
    settings["placeLinks"] = write_portable_place_links(version, index_hash)
    shutil.copyfile(ROOT / "static-site/place-links.mjs", version / "place-links.mjs")
    viewer = version / "record.html"
    html = viewer.read_text(encoding="utf-8")
    template = (ROOT / "web/portable-record.html").read_text(encoding="utf-8")
    start, end = "      async function openRecord() {", "      setup();"
    for text in (html, template):
        if text.count(start) != 1 or text.count(end) != 1:
            raise ValueError("Unrecognised record viewer")
    a, b = html.index(start), html.index(end, html.index(start))
    current = template[template.index(start):template.index(end, template.index(start))]
    viewer.write_text(html[:a] + current + html[b:], encoding="utf-8")
    settings_path.write_text(json.dumps(settings, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


def presentation_description(version, release, *, published):
    """Credit the current presentation alongside the unchanged, checksummed edition description."""
    archived = version / "edition-description.json"
    description = json.loads(archived.read_bytes())
    description["responsibilities"] = edition_credits.responsibilities()
    if description.get("edition"):
        description["edition"].update(public_dates(description["edition"]))
    dates = description.get("edition", {})
    if published:
        description["version_doi"] = release["version_doi"]
    current = version / "edition-description-current.json"
    current.write_text(json.dumps(description, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    binding = edition_credits.credits_schema()
    for lang in ("de", "en"):
        page = version / f"edition-description-{lang}.html"
        html = page.read_text(encoding="utf-8")
        start = html.index('<section id="credits">')
        end = html.index("</section>", start) + len("</section>")
        # The public identifiers remain canonical in JSON. The local HTML links open Portable.
        credits = edition_credits.credits_html(lang).replace('href="' + edition_credits.PERSON_URL,
                                                             f'href="./record.html?lang={lang}&amp;id=')
        html = (html[:start] + credits + html[end:]).replace('href="./edition-description.json"',
                                                             f'href="./{current.name}"')
        start = html.index('<script type="application/ld+json">') + len('<script type="application/ld+json">')
        end = html.index("</script>", start)
        dataset = json.loads(html[start:end])
        dataset["creator"] = binding["creator"]
        source, = [item for item in dataset["isBasedOn"] if item.get("name") == "musiXplora"]
        source.update(binding["source"])
        if dates.get("source_data_cutoff"):
            dataset.update(dataset_date_fields(dates, lang))
            text = ('<p id="edition-dates">' + (
                "Offizielles Erscheinungsdatum: 1. Dezember 2026. Stichtag des musiXplora-Datenbestands: 13. Juli 2026. Weitere Datenausgaben sind jährlich vorgesehen."
                if lang == "de" else "Official release date: 1 December 2026. Source data cutoff for musiXplora: 13 July 2026. Further data editions are planned annually.")
                + "</p>")
            if 'id="edition-dates"' not in html:
                end_heading = html.index("</h1>") + len("</h1>")
                html = html[:end_heading] + text + html[end_heading:]
                start = html.index('<script type="application/ld+json">') + len('<script type="application/ld+json">')
                end = html.index("</script>", start)
        if published:
            dataset["identifier"] = [release["edition"]["id"], release["version_doi"]]
        structured = json.dumps(dataset, ensure_ascii=False).replace("<", "\\u003c")
        page.write_text(html[:start] + structured + html[end:], encoding="utf-8")
    settings_path = version / "site.json"
    settings = json.loads(settings_path.read_bytes())
    settings["editionDescription"] = current.name
    if settings.get("edition"):
        settings["edition"].update(public_dates(settings["edition"]))
    settings["downloads"] = [row for row in settings["downloads"] if row["href"] != current.name]
    for row in settings["downloads"]:
        if row["href"] == archived.name:
            row["title"] = {"en": "Technical snapshot description (JSON)", "de": "Beschreibung des technischen Datenstands (JSON)"}
    raw = current.read_bytes()
    settings["downloads"].insert(0, {"href": current.name, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
                                     "title": {"en": "Edition description and credits (JSON)",
                                               "de": "Beschreibung und Mitwirkende der Datenausgabe (JSON)"}})
    settings_path.write_text(json.dumps(settings, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


def local_deposit_metadata(version):
    """Offer verified copies of the release documentation while the record is private."""
    settings_path = version / "site.json"
    settings = json.loads(settings_path.read_bytes())
    directory = version / "deposit-metadata"
    directory.mkdir()
    for name, de, en in (("START-HERE.md", "Wegweiser zu den Archivdateien (Markdown)", "Deposit guide (Markdown)"),
                         ("ro-crate-metadata.json", "HDM-Beschreibung (RO-Crate, JSON-LD)", "HDM root descriptor (RO-Crate JSON-LD)")):
        row = edition_download.entry(name)
        source = edition_download.verify_file(INVENTORY.with_name(name), row)
        shutil.copyfile(source, directory / name)
        settings["downloads"].append({"href": f"deposit-metadata/{name}", "bytes": row["bytes"], "sha256": row["sha256"],
                                     "title": {"de": de, "en": en},
                                     "description": {"de": "Lokale Kopie. Die Dateipfade beziehen sich auf die Zenodo-Hinterlegung.",
                                                     "en": "Local copy. File paths refer to the layout of the Zenodo deposit."}})
    settings_path.write_text(json.dumps(settings, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


def publication_notes(version, release):
    """Update the deployment copy of the pre-publication prose in both languages."""
    doi = release["version_doi"]
    doi_link = f'<a href="https://doi.org/{doi}">{doi}</a>'
    for lang, archive, operations, handbook in (("de", "archive", "betrieb", "handbuch"),
                                               ("en", "archives", "operations", "handbook")):
        folder = version / "documentation" / lang
        d = Chapter(lang, release, resolve=resolver(folder, release["edition"]["number"], lang))
        before_doi = d.t(f"Für Datenausgabe 1 ist bei Zenodo der Versions-DOI {doi} reserviert.",
                         f"Zenodo has reserved the version DOI {doi} for Edition 1.")
        after_doi = d.t(f"Datenausgabe 1 ist bei Zenodo unter dem Versions-DOI {doi_link} veröffentlicht. Einzelne Einträge lassen sich über ihre nummerierte Eintragsadresse zitieren. EDITION-1-FILES.json verzeichnet die Archivdateien und ihre Prüfsummen.",
                        f"Zenodo has published Edition 1 under the version DOI {doi_link}. Cite individual records using their numbered URLs. EDITION-1-FILES.json lists the deposit files and their checksums.")
        edition_one_archive_files(d)
        archive_html = "".join(d.parts)
        d.parts.clear()
        portable_access(d)
        notes = (
            ((archive, handbook), before_doi, "<p>" + after_doi + "</p>"),
            ((archive, handbook), d.t("Nach der Veröffentlichung kann eine statische Seite",
                                     "After publication, a static page"), archive_html),
            ((operations, handbook), d.t("Für GitHub Pages liegt ein lokal geprüftes Paket vor.",
                                        "The GitHub Pages package has been verified locally."), "".join(d.parts)),
        )
        for articles, opening, replacement in notes:
            pattern = re.compile(r"<p>" + re.escape(opening) + r"[^<]*</p>")
            for article in articles:
                page = folder / (article + ".html")
                html, count = pattern.subn(lambda _: replacement, page.read_text(encoding="utf-8"))
                if count != 1:
                    raise ValueError(f"Expected one frozen documentation paragraph beginning {opening!r} in {page}")
                page.write_text(html, encoding="utf-8")


def preservation_links(record, remote, files):
    root_name = "ro-crate-metadata.json"
    root = INVENTORY.with_name(root_name).read_bytes()
    if hashlib.sha256(root).hexdigest() != edition_download.entry(root_name)["sha256"]:
        raise ValueError("HDM root differs from its independent release pin")
    exact_file(record, remote, root_name, root, "HDM root")
    nodes = {node["@id"]: node for node in json.loads(root)["@graph"]}
    components = (("hdm-collection-index.jsonl.gz", "HDM Collection Index (JSONL, gzip)", "HDM Collection Index (JSONL, gzip)"),
                  ("START-HERE.md", "Deposit guide (Markdown)", "Wegweiser zu den Archivdateien (Markdown)"))
    links = [{"href": zenodo_binding.content_url(record, root_name),
              "title": {"en": "HDM root descriptor (RO-Crate JSON-LD)", "de": "HDM-Beschreibung (RO-Crate, JSON-LD)"}}]
    for name, en, de in components:
        row = files[name]
        node = nodes[name]
        url = zenodo_binding.content_url(record, name)
        if (node.get("sha256") != row["sha256"] or node.get("contentSize") != str(row["bytes"])
                or remote.get(name) != row["bytes"] or zenodo_binding.file_digest_at(url, row["bytes"]) != row["sha256"]):
            raise ValueError("Published HDM component differs from the verified release: " + name)
        links.append({"href": url, "bytes": row["bytes"], "sha256": row["sha256"], "title": {"en": en, "de": de}})
    return links


def attach_public_links(site, release, files):
    """Qualify the published record, all native ZIPs, a member per ZIP and both named graph examples."""
    number = release["edition"]["number"]
    version = site / "version" / str(number)
    settings_path = version / "site.json"
    settings = json.loads(settings_path.read_bytes())
    record = str(release["record_id"])
    metadata = zenodo_binding.version_metadata(record, release["version_doi"])
    if issued := release["edition"].get("issued"):
        if metadata.get("metadata", {}).get("publication_date") != issued:
            raise ValueError("The published Zenodo date differs from the official edition date")
    remote = remote_files(metadata)
    exact_file(record, remote, "EDITION-1-FILES.json", INVENTORY.read_bytes(), "release inventory")
    for name, local in (("index.json", version / "index.json"),
                        ("native-manifest.json", version / "native/native-manifest.json"),
                        ("edition-snapshot.json", DEPOSIT_SNAPSHOT)):
        raw = local.read_bytes()
        if hashlib.sha256(raw).hexdigest() != files[name]["sha256"]:
            raise ValueError("Packaged component differs from the release inventory: " + name)
        exact_file(record, remote, name, raw, name)
    snapshot = json.loads(DEPOSIT_SNAPSHOT.read_bytes())
    local_snapshot = json.loads((version / "edition-snapshot.json").read_bytes())
    manifest = json.loads((version / "native/native-manifest.json").read_bytes())
    locator = snapshot["recordLocations"]
    if (snapshot["edition"] != local_snapshot["edition"] or manifest["edition"] != snapshot["edition"]
            or snapshot["edition"]["id"] != release["edition"]["id"]
            or snapshot["edition"]["number"] != number
            or manifest["source_index_sha256"] != files["index.json"]["sha256"]
            or locator != local_snapshot["recordLocations"]
            or locator["sha256"] != files[locator["path"]]["sha256"]):
        raise ValueError("Edition or record locator differs between the deposit and Portable")
    archives = {}
    with StaticEdition(version, files["index.json"]["sha256"]) as reader:
        for row in manifest["shards"]:
            name = row["name"]
            if row["sha256"] != files[name]["sha256"] or row["bytes"] != files[name]["bytes"] or row["bytes"] != remote.get(name):
                raise ValueError("Native ZIP differs from the release inventory: " + name)
            check_archive(record, name, row, reader)
            archives[name] = name
    # Each package inventories its own components. The hosting ZIP on Zenodo is
    # selected from the deposited snapshot, even when Portable bundles the same graph.
    bundle = snapshot["componentBundle"]["path"]
    if files[bundle]["sha256"] != snapshot["componentBundle"]["sha256"] or remote.get(bundle) != files[bundle]["bytes"]:
        raise ValueError("Edition component bundle differs from the release inventory")
    extra = [{"href": zenodo_binding.content_url(record, "EDITION-1-FILES.json"),
              "title": {"en": "Zenodo file inventory (JSON)", "de": "Dateiverzeichnis der Zenodo-Datenausgabe (JSON)"}}]
    hdm_links = preservation_links(record, remote, files)
    extra.extend(hdm_links)
    # Zenodo serves the component ZIP, but its per-member routes can return HTTP 500.
    # The Portable edition includes both graphs at their original paths.
    bundle_url = zenodo_binding.content_url(record, bundle)
    bundle_info = files[bundle]
    content = zenodo_binding.small(bundle_url, bundle_info["bytes"])
    if len(content) != bundle_info["bytes"] or hashlib.sha256(content).hexdigest() != bundle_info["sha256"]:
        raise ValueError("Published component archive differs from the release inventory: " + bundle)
    extra.append({"href": bundle_url, "bytes": len(content), "sha256": bundle_info["sha256"],
                  "title": {"en": "Edition component archive on Zenodo (ZIP)",
                            "de": "Komponentenarchiv der Datenausgabe auf Zenodo (ZIP)"}})
    graph_members = []
    with ZipFile(BytesIO(content)) as archive:
        for path, label in (("data/cidoc-crm/4013925.ttl", "CIDOC CRM · Turtle"),
                            ("data/modon/4013925.jsonld", "MODAVIS-ON / OMARO · JSON-LD")):
            descriptor = snapshot["components"][path]
            if archive.getinfo(path).file_size != descriptor["bytes"]:
                raise ValueError("Incorrect graph size in the component archive: " + path)
            data = archive.read(path)
            if hashlib.sha256(data).hexdigest() != descriptor["sha256"] or (version / path).read_bytes() != data:
                raise ValueError("Published graph member and Portable file must match the edition snapshot: " + path)
            graph_members.append({"path": path, "href": path, "bytes": len(data), "sha256": descriptor["sha256"]})
            extra.append({"href": path, "bytes": len(data), "sha256": descriptor["sha256"],
                          "title": {"en": "Kinoorgel 4013925 · " + label, "de": "Kinoorgel 4013925 · " + label},
                          "description": {"en": "Path in the Zenodo component archive: " + path,
                                          "de": "Pfad im Komponentenarchiv auf Zenodo: " + path}})
    settings["native"].update(mode="zenodo", recordId=record, archiveNames=archives)
    settings["zenodo"] = deposit_status(settings["native"])
    publication_notes(version, release)
    publication = {"edition": release["edition"], "status": "published", "record_id": record,
                   "version_doi": release["version_doi"],
                   "record_url": settings["zenodo"]["recordUrl"], "edition_description": "edition-description-current.json",
                   "archived_edition_description": "edition-description.json",
                   "file_inventory": extra[0]["href"], "hdm_root": hdm_links[0]["href"],
                   "collection_index": hdm_links[1]["href"], "deposit_guide": hdm_links[2]["href"]}
    publication["rdf_examples"] = {"archive": bundle, "archive_url": bundle_url, "members": graph_members}
    if publication_date := metadata.get("metadata", {}).get("publication_date"):
        publication["publication_date"] = publication_date
    (version / "publication.json").write_text(json.dumps(publication, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    extra.insert(0, {"href": "publication.json", "title": {"en": "Publication details (JSON)",
                                                            "de": "Angaben zur Veröffentlichung (JSON)"}})
    settings["downloads"].extend(extra)
    settings_path.write_text(json.dumps(settings, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


def stage(output, archive=None, *, from_dir=None, public_links=False):
    release = json.loads(INVENTORY.read_bytes())
    files = edition_download.inventory()
    revision = release["navigator_link_revision"]
    name = f"openMusiXplora-Portable-GitHub-Pages-Datenausgabe-{release['edition']['number']}-{revision}.zip"
    if from_dir is not None:
        if archive is not None:
            raise ValueError("Choose either --archive or --from-dir")
        archive = from_dir / name
    output = output.absolute()
    if output.exists() or output.is_symlink():
        raise FileExistsError("Choose a new site directory: " + str(output))
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".openmxp-pages-", dir=output.parent) as temp:
        work = Path(temp)
        source = archive if archive is not None else edition_download.fetch(name, work)
        tree = work / "site"
        tree.mkdir()
        with source.open("rb") as stream:
            extract(stream, tree, files[name])
        version = tree / "version" / str(release["edition"]["number"])
        prepare_record_footer(version)
        prepare_place_links(version, files["index.json"]["sha256"])
        if public_links:
            attach_public_links(tree, release, files)
        else:
            local_deposit_metadata(tree / "version" / str(release["edition"]["number"]))
        presentation_description(tree / "version" / str(release["edition"]["number"]), release, published=public_links)
        portable_graph_embeds.install(tree, version)
        result = check(tree, release["edition"]["id"], files["index.json"]["sha256"], navigator_revision=revision)
        tree.rename(output)
    return {**result, "transport_sha256": files[name]["sha256"], "navigator_revision": revision,
            "zenodo_member_links": public_links, "site": str(output)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New directory for only the static publication tree")
    local = parser.add_mutually_exclusive_group()
    local.add_argument("--archive", type=Path, help="Existing full edition ZIP; otherwise download the published file")
    local.add_argument("--from-dir", type=Path, help="Directory holding the Portable ZIP under its deposited filename")
    parser.add_argument("--public-links", action="store_true", help="Verify anonymous Zenodo access and enable archive links")
    args = parser.parse_args()
    try:
        print(json.dumps(stage(args.output, args.archive, from_dir=args.from_dir, public_links=args.public_links), indent=2))
    except (OSError, ValueError, KeyError, BadZipFile) as exc:
        parser.exit(1, f"{exc}\n")
