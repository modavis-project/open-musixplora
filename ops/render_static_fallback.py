"""Prepare a reversible Apache W3ID target switch for an independent static edition."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from graph_distributions import CRM_SPECIFICATION, file_url
from materialize_graph_files import verify_files
from ontology_profile import PROFILE
from static_editions_reader import StaticEdition
from ops.api_aliases import ALIASES, NAMES, aliases, snapshot_audit

NORMAL = Path(__file__).resolve().parents[1] / "w3id/musixplora/.htaccess"
API_NAMES = NAMES
MAX_LITERAL_IDS = 64
QUALITY = r"(?:\s*;\s*q=(?:1(?:\.0{0,3})?|0?\.(?=[0-9]{0,2}[1-9])[0-9]{1,3}))?"


def _base(url, edition):
    parsed = urlsplit(url)
    if (parsed.username or parsed.password or parsed.query or parsed.fragment
        or not re.fullmatch(r"(?:(?:[a-zA-Z0-9-]+\.)*[a-zA-Z0-9-]+|\[::1\])(?::[0-9]+)?", parsed.netloc)
        or (parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost", "::1")))
        or not re.fullmatch(r"/(?:[a-zA-Z0-9_][a-zA-Z0-9_.-]*/)*", parsed.path)
        or not parsed.path.endswith(f"/version/{edition}/")):
        raise ValueError("Expected an HTTPS static edition directory ending in /version/N/ (loopback HTTP allowed)")
    return url


def _path_segment(text):
    # Apache matches the decoded UTF-8 path. Hex escapes also protect regex and configuration syntax.
    if not isinstance(text, str) or not text or "/" in text or "\\" in text or any(ord(c) < 32 for c in text):
        raise ValueError("Original identifier cannot be matched as one Apache path segment")
    return "".join(chr(c) if c in b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
                   else "\\x" + format(c, "02x") for c in text.encode())


def _edition_rules(source, pin, base, snapshot, snapshot_path, *, current=False, graph_tree=None, alias_tree=None):
    with StaticEdition(source, pin) as reader:
        edition = reader.index["edition"]
    number = edition["number"]
    base = _base(base, number)
    if not re.fullmatch(r"(?:[a-zA-Z0-9][a-zA-Z0-9._-]*/)+", snapshot_path):
        raise ValueError("The API path must be a relative directory ending in a slash")
    if not all((source / name).is_file() for name in ("index.html", "record.html")):
        raise ValueError("The Portable catalogue and record pages are missing")
    if alias_tree:
        if not graph_tree:
            raise ValueError("The complete generic fallback needs qualified API aliases and a qualified RDF tree")
        native = aliases(source, snapshot, alias_tree, pin)
        snapshot_sha = native["apiSnapshotSha256"]
        entries = []
    else:
        entries, snapshot_sha, _ = snapshot_audit(snapshot, number, edition["id"], selection_limit=MAX_LITERAL_IDS)
    complete = verify_files(source, graph_tree, pin) if graph_tree else None
    if not re.fullmatch(r"[0-9a-f]{64}", pin):
        raise ValueError("An independently recorded index SHA-256 is required")
    prefix = f"(?:version/{number}/)?" if current else f"version/{number}/"
    entity = "^" + prefix + "id/[^/]+/?$"
    entity_path = "^" + prefix + "id/([^/]+)"
    lines = [f"# Portable fallback for edition {number}; source index {pin}",
             "# Verified API inventory " + snapshot_sha, "RewriteEngine On",
             "<IfModule mod_headers.c>", "Header always merge Vary Accept", "</IfModule>"]
    if current:
        lines.append("RewriteRule ^$ " + base + "index.html [R=302,L,QSD]")
    lines.append("RewriteRule ^" + prefix + "downloads/?$ " + base + "index.html?view=edition#downloads [R=303,L,NE,QSD]")
    # Explicit suffixes are deterministic, including with a browser's default Accept header.
    for kind in API_NAMES:
        lines.append(f"RewriteRule ^{prefix}id/[^/]+/{kind}/?$ - [E=MXP_FORMAT:{kind}]")
    types = {"modon": r'application/ld\+json\s*;\s*profile=\x22?' + re.escape(PROFILE) + r'\x22?',
             "cidoc-crm": r'text/turtle(?:\s*;\s*profile=\x22?' + re.escape(CRM_SPECIFICATION) + r'\x22?)?',
             "jsonld": r'application/ld\+json', "json": r'application/json'}
    for kind, media in types.items():
        lines.extend([f'RewriteCond %{{HTTP_ACCEPT}} "^\\s*{media}{QUALITY}\\s*$" [NC]',
                      f"RewriteRule {entity} - [E=MXP_FORMAT:{kind}]"])
    for kind in API_NAMES:
        if alias_tree and kind in ALIASES:
            target = base + snapshot_path + "by-id/" + kind + "/$1." + ALIASES[kind]
        elif complete and kind in ("modon", "cidoc-crm"):
            target = base + file_url(kind, "EXACTID", number).split(f"/version/{number}/", 1)[1].replace("EXACTID", "$1")
        else:
            target = None
        if target:
            lines.extend([f"RewriteCond %{{ENV:MXP_FORMAT}} ={kind}",
                          f"RewriteRule {entity_path}(?:/{kind})?/?$ {target} [R=303,L,NE,B,BNP,QSD]"])
            continue
        for item in entries:
            target = base + snapshot_path + item[kind]
            ident = _path_segment(item["id"])
            lines.extend([f"RewriteCond %{{ENV:MXP_FORMAT}} ={kind}",
                          f"RewriteRule ^{prefix}id/{ident}(?:/{kind})?/?$ {target} [R=303,L,NE,QSD]"])
    lines.extend(["RewriteCond %{ENV:MXP_FORMAT} !^$", "RewriteRule ^ - [R=404,L]"])
    # Keep a machine client's unsupported request from silently receiving a browser page.
    # A single media range supports q values. Complex machine preferences can use explicit suffixes.
    html = r'(?:^\s*$|^\s*\*/\*\s*$|^\s*text/html' + QUALITY + r'\s*(?:,.*)?$)'
    for pattern, dest in [(entity_path + "/?$", "record.html?id=$1"),
                          ("^" + prefix + "vocab/([^/]+)/([^/]+)/?$", "index.html?view=vocabulary&concept=/vocab/$1/$2")]:
        lines.extend([r'RewriteCond %{HTTP_ACCEPT} "!application/(?:ld\+)?json|text/turtle" [NC]',
                      f'RewriteCond %{{HTTP_ACCEPT}} "{html}" [NC]',
                      f"RewriteRule {pattern} {base}{dest} [R=303,L,NE,B,BNP,QSD]"])
    lines.extend([f"RewriteRule {entity} - [R=406,L]",
                  "RewriteRule ^" + prefix + "vocab/[^/]+/[^/]+/?$ - [R=406,L]"])
    return number, lines


def render(source, pin, base, snapshot, snapshot_path, *, current=False, graph_tree=None, alias_tree=None, additional_editions=()):
    number, lines = _edition_rules(source, pin, base, snapshot, snapshot_path,
                                  current=current, graph_tree=graph_tree, alias_tree=alias_tree)
    known = {number}
    for spec in additional_editions:
        number, rules = _edition_rules(**spec)
        if spec.get("current") or number in known:
            raise ValueError("Additional fallbacks must select distinct numbered editions")
        known.add(number)
        lines.extend(rules)
    lines.append("RewriteRule ^ - [R=404,L]")
    return "\n".join(lines) + "\n"


def extra_spec(path):
    specs = json.loads(path.read_bytes())
    if set(specs) - {"source", "indexSha256", "editionURL", "snapshot", "snapshotPath", "completeGraphs", "completeApiAliases"}:
        raise ValueError("Unexpected field in additional edition configuration")
    return {"source": path.parent / specs["source"], "pin": specs["indexSha256"], "base": specs["editionURL"],
            "snapshot": path.parent / specs["snapshot"], "snapshot_path": specs["snapshotPath"],
            "graph_tree": path.parent / specs["completeGraphs"] if specs.get("completeGraphs") else None,
            "alias_tree": path.parent / specs["completeApiAliases"] if specs.get("completeApiAliases") else None}


def prepare(output, *args, **kwargs):
    rules = render(*args, **kwargs)
    if os.path.lexists(output):
        raise FileExistsError(output)
    with TemporaryDirectory(dir=output.parent, prefix=".resolver-build-") as temp:
        stage = Path(temp) / "configuration"
        stage.mkdir()
        (stage / "portable.htaccess").write_text(rules, encoding="ascii")
        (stage / "primary.htaccess").write_bytes(NORMAL.read_bytes())
        if os.path.lexists(output):
            raise FileExistsError(output)
        stage.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Verified Portable version/N directory")
    parser.add_argument("snapshot", type=Path, help="Selected API snapshot manifest.json")
    parser.add_argument("output", type=Path, help="New output directory for both configurations")
    parser.add_argument("--index-sha256", required=True)
    parser.add_argument("--edition-url", required=True, help="Static HTTPS URL ending in /version/N/")
    parser.add_argument("--snapshot-path", required=True, help="Relative path of the API snapshot on that host")
    parser.add_argument("--additional-edition", action="append", type=Path, default=[],
                        help="JSON configuration for another retained numbered static edition (repeatable)")
    parser.add_argument("--current", action="store_true", help="Also serve the unnumbered identifiers with this edition")
    parser.add_argument("--complete-graphs", type=Path, help="Fully materialized tree that will be served under data/")
    parser.add_argument("--complete-api-aliases", type=Path, help="Complete static API by-id/ tree, requires --complete-graphs")
    opts = parser.parse_args()
    try:
        prepare(opts.output, opts.source, opts.index_sha256, opts.edition_url, opts.snapshot, opts.snapshot_path,
                current=opts.current, graph_tree=opts.complete_graphs, alias_tree=opts.complete_api_aliases,
                additional_editions=[extra_spec(path) for path in opts.additional_edition])
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, str(exc) + "\n")
