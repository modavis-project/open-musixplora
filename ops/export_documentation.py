"""Render checked data-edition documentation without copying a catalogue bundle."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import documentation
from catalogue import ORIGIN
from editions import pin_html


def read_description(file):
    data = json.loads(file.read_bytes())
    if data.get("format") != "openMusiXplora-edition-description/1":
        raise ValueError("Expected an edition descriptor")
    edition = data["edition"]
    if type(edition["number"]) is not int or edition["number"] < 1 or not re.fullmatch(r"ed-[0-9a-f]{20}", edition["id"]):
        raise ValueError("The static portal requires an issued edition and its fingerprint")
    if data["url"] != f"{ORIGIN}/version/{edition['number']}/api/v1/edition-description":
        raise ValueError("Wrong canonical edition descriptor")
    return data


def add_base_statistics(data, release_file, dataset_file):
    release = json.loads(release_file.read_bytes())
    dataset = json.loads(dataset_file.read_bytes())
    edition = data["edition"]
    coverage = data["coverage"]
    if (release["edition"]["id"] != edition["id"]
            or release["release"] != edition["catalogue"]
            or dataset["version"] != edition["catalogue"]
            or release["record_status"] != coverage["base_record_status"]
            or sum(release["counts"].values()) != coverage["base_ids"]
            or dataset["counts"]["entities"] != coverage["base_ids"]):
        raise ValueError("Base statistics do not match the selected edition")
    coverage["base_type_counts"] = release["counts"]
    for key in ("relationships", "identifiers", "statements"):
        coverage["base_" + key] = dataset["counts"][key]


def export(data, destination):
    """
    Create a small directory of inert files to serve on the existing catalogue origin.
    Keep the files, checksums and the standalone reading copies independently verifiable.
    """
    website = destination / "website"
    website.mkdir(parents=True)
    css = (ROOT / "web/documentation.css").read_text()
    common = (ROOT / "web/site.css").read_text()
    (website / "documentation.css").write_text(css)
    number = data["edition"]["number"]
    for lang in ("de", "en"):
        for key in ("", *documentation.PAGES, "handbuch"):
            page = documentation.render(lang, key, data)
            page = pin_html(page, str(number))
            target = website / (lang + documentation.path(lang, key) + ".html")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(page, encoding="utf-8")
        handbook = pin_html(documentation.render(lang, "handbuch", data, external=True), str(number))
        handbook = re.sub(r'href="(/(?!/)[^"]*)"', lambda m: 'href="' + ORIGIN + m[1] + '"', handbook)
        handbook = re.sub(r'<link rel="stylesheet" href="[^"]+">', '', handbook)
        handbook = handbook.replace("</head>", "<style>" + common + "\n" + css + "</style></head>")
        (destination / f"openMusiXplora-Handbuch-{number}-{lang}.html").write_text(handbook, encoding="utf-8")
    files = sorted(f for f in website.rglob("*") if f.is_file())
    manifest = "".join(f"{sha256(f.read_bytes()).hexdigest()}  {f.relative_to(website)}\n" for f in files)
    (destination / "website-SHA256SUMS").write_text(manifest)
    return sha256(manifest.encode()).hexdigest()[:20]


def edge_config(data, destination, original, package):
    """Add an edition-bounded documentation location and a navigation link to the dedicated vhost."""
    if not re.fullmatch(r"[0-9a-f]{20}", package):
        raise ValueError("Invalid documentation artefact fingerprint")
    e = data["edition"]
    number = e["number"]
    root = "/data/open-musixplora-docs/" + package
    routes = f"""    location = /dokumentation {{ return 302 /de/dokumentation; }}
    location = /documentation {{ return 302 /en/documentation; }}
    location ~ ^/(?:version/{number}/)?(?<openmxp_documentation_path>de/dokumentation(?:/[a-z-]+)?|en/documentation(?:/[a-z-]+)?)/?$ {{
        default_type text/html;
        charset utf-8;
        alias {root}/$openmxp_documentation_path.html;
        add_header Cache-Control "public, max-age=300";
        add_header X-Catalogue-Edition "{e['id']}";
        add_header X-Dataset-Version "{e['catalogue']}";
        add_header X-Content-Type-Options nosniff always;
        add_header Strict-Transport-Security "max-age=31536000" always;
        add_header Referrer-Policy strict-origin-when-cross-origin always;
        add_header Content-Security-Policy "default-src 'self'; style-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'" always;
    }}
    location = /web/documentation.css {{
        default_type text/css;
        charset utf-8;
        alias {root}/documentation.css;
    }}
"""
    # This navigation bridge is needed only while the installed application predates
    # the native documentation routes. An application rollout removes the bridge.
    maps = f"""map $uri $openmxp_documentation_link {{
    default "";
    ~^/de(?:/|$) '<a href="/de/dokumentation">Dokumentation</a>';
    ~^/en(?:/|$) '<a href="/en/documentation">Documentation</a>';
    ~^/version/{number}/de(?:/|$) '<a href="/version/{number}/de/dokumentation">Dokumentation</a>';
    ~^/version/{number}/en(?:/|$) '<a href="/version/{number}/en/documentation">Documentation</a>';
}}
map $openmxp_documentation_link $openmxp_documentation_if_none_match {{
    "" $http_if_none_match;
    default "";
}}
map $openmxp_documentation_link $openmxp_documentation_if_modified_since {{
    "" $http_if_modified_since;
    default "";
}}

"""
    marker = "    gzip_types application/json application/ld+json application/xml text/css text/javascript;\n"
    well_known = "        proxy_set_header X-Forwarded-Proto https;\n"
    if original.count(marker) != 1 or original.count(well_known) != 1 or "sub_filter " in original:
        raise ValueError("Unexpected openMusiXplora vhost source")
    injection = """        proxy_set_header If-None-Match $openmxp_documentation_if_none_match;
        proxy_set_header If-Modified-Since $openmxp_documentation_if_modified_since;
        sub_filter '</nav></div></header><main' '$openmxp_documentation_link</nav></div></header><main';
"""
    template = maps + original.replace(marker, marker + routes).replace(well_known, well_known + injection)
    (destination / "nginx-documentation.conf").write_text(template, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("description", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--vhost", type=Path, help="Generate a deployment candidate based on this dedicated vhost template")
    parser.add_argument("--base-statistics", nargs=2, type=Path, metavar=("RELEASE_JSON", "DATASET_JSON"))
    args = parser.parse_args()
    data = read_description(args.description)
    if args.base_statistics:
        add_base_statistics(data, *args.base_statistics)
    if args.destination.exists():
        raise SystemExit("Supply a new output directory")
    package = export(data, args.destination)
    if args.vhost:
        edge_config(data, args.destination, args.vhost.read_text(), package)
    print(package)


if __name__ == "__main__":
    main()
