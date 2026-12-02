"""Generate the offline add-on for the separately retained July 2026 place responses."""

import argparse
import csv
import html
import io
import json
import os
import posixpath
import sqlite3
import tempfile
import zipfile
from collections import defaultdict
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

from catalogue import part
from static_mirror import archive_metadata, citation_html, component_citation, install_archive, key_for


BASE_STATUS = {"master", "reference_only"}
CSS = """html{color:#15272d;background:#fbfaf6;font:100%/1.55 system-ui,sans-serif}body{margin:0 auto;max-width:65rem;padding:1.4rem}a{color:#165566;text-underline-offset:.14em}a:focus-visible,summary:focus-visible{outline:3px solid #9d521e;outline-offset:2px}header{border-bottom:2px solid #165566;padding-bottom:1rem}nav a{margin-right:1rem}section[lang]{margin:2.2rem 0}h1,h2,h3{line-height:1.2}h1{font-size:1.9rem}h2{margin-top:2rem}li{margin-block:.25rem}dt{font-weight:650}dd{margin:0 0 .65rem}code{font-size:.9em;overflow-wrap:anywhere}small{color:#405158}details{margin:.5rem 0}summary{cursor:pointer;font-weight:600}p,li,dd{overflow-wrap:anywhere}"""
WORDS = {
    "title": ("Place records from July 2026", "Ortsdaten vom Juli 2026"),
    "collection": (
        "Supplement to the musiXplora catalogue",
        "Ergänzung zum musiXplora-Katalog",
    ),
    "places": ("Places", "Orte"),
    "references": ("Additional referenced entries", "Zusätzlich belegte Kennungen"),
    "json": ("Download JSON", "JSON herunterladen"),
    "idmap": (
        "Original identifiers and file paths (TSV)",
        "Originalkennungen und Dateipfade (TSV)",
    ),
    "id": ("Original identifier", "Originalkennung"),
    "version": ("Supplement version", "Version der Ergänzung"),
    "base": ("Catalogue record", "Katalogeintrag"),
    "versions": ("Catalogue export version", "Version des Katalogexports"),
    "names": ("Recorded names", "Überlieferte Namen"),
    "types": ("Place designations", "Ortsbezeichnungen"),
    "coord": ("Coordinates", "Koordinaten"),
    "ids": ("External identifiers", "Externe Kennungen"),
    "hierarchy": (
        "Places in the recorded hierarchy",
        "Orte in der überlieferten Hierarchie",
    ),
    "before": ("Before this place", "Vor diesem Ort"),
    "after": ("After this place", "Nach diesem Ort"),
    "groups": ("Entries associated with the place", "Mit dem Ort verknüpfte Einträge"),
    "links": ("External references", "Externe Verweise"),
    "source": ("Recorded API address", "Überlieferte API-Adresse"),
    "captured": ("Recorded on", "Erfasst am"),
    "display": ("Display name", "Anzeigename"),
    "variant": ("Name variant", "Namensvariante"),
    "district": ("District designation", "Verwaltungsbezeichnung"),
    "no_target": (
        "Source entry without a target address",
        "Quelleneintrag ohne Zieladresse",
    ),
    "language_variant": ("Language variant", "Sprachvariante"),
    "rights": (
        "The catalogue metadata and descriptive text are cleared for redistribution. Linked material retains its own rights. This supplement contains no media files.",
        "Die Katalogmetadaten und Beschreibungstexte sind zur Weitergabe freigegeben. Für verlinkte Inhalte gelten die jeweiligen Rechte. Diese Ergänzung enthält keine Mediendateien.",
    ),
    "source_note": (
        "Source: public musiXplora place API (resultLoci), retrieved by MODAVIS on 13 July 2026.",
        "Quelle: öffentliche Orts-API von musiXplora (resultLoci), abgerufen durch MODAVIS am 13. Juli 2026.",
    ),
    "membership": ("Place and role in the source", "Ort und Rollenangabe der Quelle"),
    "source_type": ("Entity type in the source", "Entitätstyp der Quelle"),
    "ref_info": (
        "This identifier occurs in a place response from July 2026. Its label and links below come from that response. The earlier catalogue export contains no separate record for it.",
        "Diese Kennung ist in einer Ortsauskunft vom Juli 2026 belegt. Die Bezeichnung und die nachstehenden Verknüpfungen stammen aus dieser Auskunft. Im früheren Katalogexport ist zu dieser Kennung kein eigener Eintrag überliefert.",
    ),
    "coverage": (
        "The entries preserve names, identifiers and associations as reported by the musiXplora place API in July 2026. The accompanying JSON contains the source details and the terms of reuse.",
        "Die Einträge dokumentieren Namen, Kennungen und Verknüpfungen aus der musiXplora-Orts-API vom Juli 2026. Die zugehörigen JSON-Daten enthalten die Quellenangaben und Hinweise zur Nachnutzung.",
    ),
    "snapshot": ("All places in this supplement", "Alle Orte dieser Ergänzung"),
    "forms": ("Names recorded in the source", "Namensangaben der Quelle"),
    "cite": ("Cite this record", "Zitierempfehlung"),
    "component": ("July 2026 place data, version", "Ortsdaten vom Juli 2026, Version"),
    "evidence": ("Reading the source", "Hinweise zur Quelle"),
    "checksum": ("Response checksum (SHA-256)", "Prüfsumme der Antwort (SHA-256)"),
    "fixity": (
        "Each place record comes from a response to the Leipzig place API. Its date and checksum identify the retained response. The checksum covers its JSON content with sorted keys and compact formatting. Each role group records how the API associated a person or another entry with that place. Cite the place ID and role alongside the supplement version when referring to an association.",
        "Jeder Ortseintrag beruht auf einer Antwort der Leipziger Orts-API. Abrufdatum und Prüfsumme kennzeichnen die überlieferte Antwort. Die Prüfsumme bezieht sich auf deren JSON-Inhalt mit sortierten Schlüsseln und kompakter Formatierung. Die Rollengruppen geben an, in welchem Zusammenhang die API eine Person oder einen anderen Eintrag dem Ort zuordnet. Geben Sie beim Zitieren einer solchen Zuordnung neben der Version der Ortsdaten auch die Ortskennung und die Rolle an.",
    ),
}


def word(key, lang):
    return WORDS[key][int(lang == "de")]


def esc(s):
    return html.escape(str(s), quote=True)


def href(url, label):
    return '<a href="' + esc(url) + '">' + esc(label) + "</a>"


def local(origin, target, label, lang=None):
    url = posixpath.relpath(target, posixpath.dirname(origin))
    return href(url + ("#" + lang if lang else ""), label)


def external(url):
    if not isinstance(url, str):
        return False
    try:
        parsed = urlsplit(url)
        return (
            parsed.scheme in ("https", "http")
            and bool(parsed.hostname)
            and parsed.username is None
            and parsed.password is None
        )
    except ValueError:
        return False


def compact(d):
    return (
        json.dumps(d, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode()


def label(x, lang, default=""):
    if isinstance(x, str):
        return x
    if isinstance(x, dict):
        return x.get(lang) or x.get("de") or x.get("en") or default
    if isinstance(x, list):
        return " / ".join(dict.fromkeys(str(t) for t in x if t)) or default
    return default


def entity_path(identifier):
    return "id/" + key_for(identifier) + "/index.html"


def place_path(identifier):
    return "place-snapshot/places/" + key_for(identifier) + "/index.html"


def record_citation(record, version, *, place=False, lang="en"):
    identifier = record["id"]
    if place:
        return component_citation(record["label"], identifier, version,
                                  "/place-snapshot/places/" + part(identifier),
                                  place_path(identifier))
    title = next(iter(record["labels"]), identifier)
    return component_citation(title, identifier, version, "/id/" + part(identifier), entity_path(identifier))


def source_guide(page, lang):
    return local(page, "place-snapshot/evidence.html", word("evidence", lang), lang)


def dl(items):
    return (
        "<dl>"
        + "".join("<dt>" + esc(k) + "</dt><dd>" + v + "</dd>" for k, v in items if v)
        + "</dl>"
    )


def listing(items):
    return "<ul>" + "".join("<li>" + x + "</li>" for x in items) + "</ul>"


def heading(name, body):
    return "<h3>" + esc(name) + "</h3>" + body if body else ""


def layout(origin, title, body, citation=None):
    return (
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        + (archive_metadata(citation, "Leipzig API retrieval, 13 July 2026") if citation else "")
        + '<title>'
        + esc(title)
        + ' · openMusiXplora</title><link rel="stylesheet" href="'
        + esc(posixpath.relpath("place-snapshot/style.css", posixpath.dirname(origin)))
        + '"><header><b>openMusiXplora</b><nav aria-label="Language / Sprache"><a lang="en" href="#en">English</a><a lang="de" href="#de">Deutsch</a></nav></header><main>'
        + "".join(
            '<section id="'
            + lang
            + '" lang="'
            + lang
            + '">'
            + body(lang)
            + "</section>"
            for lang in ("en", "de")
        )
        + "</main></html>"
    ).encode()


def source_data(snapshot):
    places = snapshot["places"]
    members = defaultdict(list)
    known = set()
    for pid, p in places.items():
        if p["id"] != pid:
            raise ValueError("Original place identifier mismatch")
        if p.get("catalogue_status") in BASE_STATUS:
            known.add(pid)
        for h in p.get("hierarchies", []):
            for row in h["before"] + h["after"]:
                if row.get("catalogue_status") in BASE_STATUS:
                    known.add(row["id"])
        for group in p.get("role_groups", []):
            for row in group["members"]:
                mid = row["id"]
                st = row["catalogue_status"]
                if st in BASE_STATUS:
                    known.add(mid)
                elif st == "unresolved":
                    members[mid].append(
                        {
                            "place_id": pid,
                            "place_label": p["label"],
                            "role_code": group["source_code"],
                            "role_labels": group["labels"],
                            "label": row["label"],
                            "source_display_label": row.get("source_display_label"),
                            "source_url": p.get("source_url"),
                            "source_recorded_at": p.get("recorded_at"),
                            "source_type": row.get("type")
                            or row.get("source_type")
                            or row.get("family")
                            or None,
                        }
                    )
    if known & members.keys():
        raise ValueError("Contradictory membership status on a source identifier")
    refs = {}
    for mid, occ in members.items():
        refs[mid] = {
            "id": mid,
            "record_status": "snapshot_reference",
            "type": "Entity",
            "version": snapshot["version"],
            "catalogue_release": snapshot["catalogue_release"],
            "source_types": sorted({o["source_type"] for o in occ if o["source_type"]}),
            "labels": list(dict.fromkeys(o["label"] for o in occ if o["label"])),
            "memberships": occ,
        }
    return places, refs, known


def member_link(origin, record, lang, places, refs, known):
    identifier = record["id"]
    name = record.get("label") or label(record.get("labels"), lang, identifier)
    if identifier in places:
        target = place_path(identifier)
    elif identifier in refs or identifier in known:
        target = entity_path(identifier)
    else:
        return esc(name) + " <code>" + esc(identifier) + "</code>"
    return local(origin, target, name, lang) + " <code>" + esc(identifier) + "</code>"


def place_html(p, snapshot, places, refs, known):
    pid = p["id"]
    path = place_path(pid)

    def body(lang):
        w = lambda k: word(k, lang)
        lead = local(path, "place-snapshot/index.html", w("snapshot"), lang)
        fact = [
            (w("id"), "<code>" + esc(pid) + "</code>"),
            (w("captured"), esc(p.get("recorded_at") or "")),
        ]
        if external(p.get("source_url")):
            fact.append((w("source"), href(p["source_url"], p["source_url"])))
        if pid in known:
            fact.append((w("base"), local(path, entity_path(pid), p["label"], lang)))
        if p.get("payload_sha256"):
            fact.append((w("checksum"), "<code>" + esc(p["payload_sha256"]) + "</code>"))
        rows = [
            lead,
            "<h1>" + esc(p["label"]) + "</h1>",
            '<nav>' + href("#"+lang+"-citation", w("cite")) + " · " + source_guide(path, lang) + '</nav>',
            dl(fact),
            local(path, posixpath.dirname(path) + "/data.json", w("json")),
            citation_html(lang, record_citation(p, snapshot["version"], place=True, lang=lang), w("component")),
        ]
        names = [
            esc(r["value"])
            + " <small>"
            + esc(
                " · ".join(
                    str(v)
                    for v in (
                        word(r["kind"], lang)
                        if r.get("kind") in WORDS
                        else r.get("kind"),
                        r.get("language_code"),
                    )
                    if v
                )
            )
            + "</small>"
            for r in p.get("names", [])
        ]
        if names:
            rows.append(heading(w("names"), listing(names)))
        if p.get("place_types"):
            rows.append(
                heading(w("types"), listing([esc(v) for v in p["place_types"]]))
            )
        coords = [
            esc(str(c.get("latitude")) + ", " + str(c.get("longitude")))
            + " <small>"
            + esc(label(c.get("labels"), lang, c.get("source_role") or ""))
            + "</small>"
            for c in p.get("coordinates", [])
            if c.get("latitude") is not None and c.get("longitude") is not None
        ]
        if coords:
            rows.append(heading(w("coord"), listing(coords)))
        ids = [
            esc(i["scheme"])
            + " · "
            + (
                href(i["uri"], i["value"])
                if external(i.get("uri"))
                else esc(i["value"])
            )
            for i in p.get("identifiers", [])
        ]
        if ids:
            rows.append(heading(w("ids"), listing(ids)))
        for h in p.get("hierarchies", []):
            entries = [
                (
                    w(k),
                    " › ".join(
                        member_link(path, r, lang, places, refs, known)
                        for r in h.get(k, [])
                    ),
                )
                for k in ("before", "after")
                if h.get(k)
            ]
            if entries:
                rows.append(heading(w("hierarchy"), dl(entries)))
        groups = []
        for g in p.get("role_groups", []):
            if g["members"]:
                groups.append(
                    "<details><summary>"
                    + esc(label(g.get("labels"), lang, str(g["source_code"])))
                    + " ("
                    + str(len(g["members"]))
                    + ")</summary>"
                    + listing(
                        [
                            member_link(path, r, lang, places, refs, known)
                            for r in g["members"]
                        ]
                    )
                    + "</details>"
                )
        if groups:
            rows.append(heading(w("groups"), "".join(groups)))
        links = [
            href(r["uri"], r.get("label") or r["uri"])
            for r in p.get("links", [])
            if external(r.get("uri"))
        ]
        for item in p.get("link_placeholders", []):
            links.append(
                esc(item.get("label") or item.get("category") or "")
                + " <small>("
                + esc(w("no_target"))
                + ")</small>"
            )
        if links:
            rows.append(heading(w("links"), listing(links)))
        return "".join(rows)

    return layout(path, p["label"], body, record_citation(p, snapshot["version"], place=True))


def ref_html(ref):
    pid = ref["id"]
    path = entity_path(pid)
    title = next(iter(ref["labels"]), pid)

    def body(lang):
        w = lambda k: word(k, lang)
        info = dl(
            [
                (w("id"), "<code>" + esc(pid) + "</code>"),
                (w("source_type"), esc(" / ".join(ref["source_types"]))),
                (w("version"), esc(ref["version"])),
            ]
        )
        roles = [
            local(path, place_path(m["place_id"]), m["place_label"], lang)
            + " · "
            + esc(label(m["role_labels"], lang, m["role_code"]))
            for m in ref["memberships"]
        ]
        return (
            local(path, "place-snapshot/index.html", w("snapshot"), lang)
            + "<h1>"
            + esc(title)
            + "</h1><p>"
            + esc(w("ref_info"))
            + "</p>"
            + '<nav>' + href("#"+lang+"-citation", w("cite")) + " · " + source_guide(path, lang) + '</nav>'
            + citation_html(lang, record_citation(ref, ref["version"]), w("component"))
            + info
            + heading(w("forms"), listing([esc(s) for s in ref["labels"]]))
            + heading(w("membership"), listing(roles))
            + local(path, posixpath.dirname(path) + "/data.json", w("json"))
        )

    return layout(path, title, body, record_citation(ref, ref["version"]))


def contents(snapshot):
    places, refs, known = source_data(snapshot)
    entries = {
        "place-snapshot/style.css": CSS.encode(),
        "place-snapshot/snapshot.json": compact(snapshot),
    }
    index = "place-snapshot/index.html"
    ref_index = "place-snapshot/references.html"
    guide = "place-snapshot/evidence.html"

    def guide_text(lang):
        return (
            "<h1>" + esc(word("evidence", lang)) + "</h1><p>"
            + esc(word("source_note", lang)) + "</p><p>" + esc(word("fixity", lang)) + "</p>"
            + local(guide, index, word("snapshot", lang), lang)
        )

    entries[guide] = layout(guide, word("evidence", "en"), guide_text)

    def start(lang):
        w = lambda k: word(k, lang)
        ordered = sorted(
            places.values(), key=lambda p: (p["label"].casefold(), p["id"])
        )
        return (
            "<h1>"
            + esc(w("title"))
            + "</h1><p>"
            + esc(w("coverage"))
            + "</p><p>"
            + esc(w("source_note"))
            + "</p><p>"
            + esc(w("rights"))
            + "</p>"
            + dl(
                [
                    (w("version"), esc(snapshot["version"])),
                    (w("versions"), esc(snapshot["catalogue_release"])),
                ]
            )
            + heading(
                w("places"),
                listing(
                    [
                        local(index, place_path(p["id"]), p["label"], lang)
                        + " <code>"
                        + esc(p["id"])
                        + "</code>"
                        for p in ordered
                    ]
                ),
            )
            + listing(
                [
                    local(
                        index,
                        ref_index,
                        w("references") + " (" + str(len(refs)) + ")",
                        lang,
                    ),
                    local(index, "place-snapshot/id-map.tsv", w("idmap")),
                    local(index, "place-snapshot/snapshot.json", w("json")),
                    source_guide(index, lang),
                ]
            )
        )

    entries[index] = layout(index, word("title", "en"), start)

    def ref_list(lang):
        return (
            "<h1>"
            + esc(word("references", lang))
            + "</h1>"
            + local(ref_index, index, word("snapshot", lang), lang)
            + listing(
                [
                    local(
                        ref_index, entity_path(mid), next(iter(r["labels"]), mid), lang
                    )
                    + " <code>"
                    + esc(mid)
                    + "</code>"
                    for mid, r in sorted(refs.items())
                ]
            )
        )

    entries[ref_index] = layout(ref_index, word("references", "en"), ref_list)
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, delimiter="\t", lineterminator="\n")
    writer.writerow(["original_id", "kind", "path_at_mirror_root"])
    for pid, p in sorted(places.items()):
        name = place_path(pid)
        entries[name] = place_html(p, snapshot, places, refs, known)
        entries[posixpath.dirname(name) + "/data.json"] = compact({
            **p, "citation": record_citation(p, snapshot["version"], place=True),
        })
        writer.writerow([pid, "place_snapshot", name])
    for mid, r in sorted(refs.items()):
        name = entity_path(mid)
        entries[name] = ref_html(r)
        entries[posixpath.dirname(name) + "/data.json"] = compact({
            **r, "citation": record_citation(r, snapshot["version"]),
        })
        writer.writerow([mid, "snapshot_reference", name])
    entries["place-snapshot/id-map.tsv"] = buf.getvalue().encode()
    if len({n.casefold() for n in entries}) != len(entries):
        raise ValueError("Case-insensitive filename collision")
    return entries


def build_archive(snapshot: dict, target: Path):
    target = Path(target)
    if target.exists():
        raise FileExistsError(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    entries = contents(snapshot)
    with tempfile.NamedTemporaryFile(
        dir=target.parent, prefix="." + target.name + ".", delete=False
    ) as stage:
        temp = Path(stage.name)
    try:
        with zipfile.ZipFile(temp, "w", compression=zipfile.ZIP_DEFLATED) as z:
            for name, body in sorted(entries.items()):
                info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                z.writestr(
                    info, body, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6
                )
        temp.chmod(0o644)
        install_archive(temp, target)
    finally:
        temp.unlink(missing_ok=True)


class LinkParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag in ("a", "link") and dict(attrs).get("href"):
            self.links.append(dict(attrs)["href"])


def verify_archive(snapshot, target, catalogue):
    places, refs, known = source_data(snapshot)
    db = sqlite3.connect(
        Path(catalogue).resolve().as_uri() + "?mode=ro&immutable=1", uri=True
    )
    try:
        base = {row[0] for row in db.execute("select id from entities")}
    finally:
        db.close()
    if refs.keys() & base or known - base:
        raise ValueError("Snapshot link status conflicts with the sealed catalogue")
    base_paths = {entity_path(i) for i in base}
    links = 0
    with zipfile.ZipFile(target) as z:
        members = set(z.namelist())
        if z.testzip() or members & base_paths:
            raise ValueError("Corrupted archive or base filename collision")
        for n in members:
            if n.endswith(".html"):
                p = LinkParser()
                p.feed(z.read(n).decode())
                for u in p.links:
                    parts = urlsplit(u)
                    if parts.scheme:
                        if not external(u):
                            raise ValueError("Invalid external link")
                    elif parts.path:
                        dest = posixpath.normpath(
                            posixpath.join(posixpath.dirname(n), parts.path)
                        )
                        if dest not in members and dest not in base_paths:
                            raise ValueError(
                                "Broken portable link: " + n + " -> " + dest
                            )
                    links += 1
    return {
        "places": len(places),
        "supplementary_reference_ids": len(refs),
        "files": len(members),
        "checked_links": links,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--catalogue", type=Path)
    opt = parser.parse_args()
    snapshot = json.loads(opt.snapshot.read_text())
    build_archive(snapshot, opt.target)
    if opt.catalogue:
        print(json.dumps(verify_archive(snapshot, opt.target, opt.catalogue)))
