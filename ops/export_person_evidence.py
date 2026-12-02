"""Create the small edition-bound web bundle and its optional proxy configuration."""

import argparse
from hashlib import sha256
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from editions import pin_html
from ops.export_documentation import read_description
import person_evidence


def export(edition, destination):
    website = destination / "website"
    website.mkdir(parents=True)
    number = edition["number"]
    for lang in ("de", "en"):
        body = person_evidence.render(lang, number, edition["id"])
        (website / f"{lang}.html").write_text(pin_html(body, str(number)), encoding="utf-8")
    for name in person_evidence.ASSETS:
        (website / name).write_bytes((ROOT / "web" / name).read_bytes())
    manifest = "".join(f"{sha256(path.read_bytes()).hexdigest()}  {path.name}\n"
                       for path in sorted(website.iterdir()))
    (destination / "website-SHA256SUMS").write_text(manifest, encoding="ascii")
    return sha256(manifest.encode("ascii")).hexdigest()[:20]


def configuration(original, edition, package):
    number = edition["number"]
    root = f"/data/open-musixplora-research/{package}"
    before = "    location / {\n        proxy_http_version 1.1;"
    navigation = "$openmxp_documentation_link</nav></div></header><main"
    if original.count(before) != 1 or original.count(navigation) != 1 or "$openmxp_person_evidence_link" in original:
        raise ValueError("Expected the active openMusiXplora proxy template with documentation navigation")
    shortcut = f"""map $uri $openmxp_person_evidence_link {{
    default "";
    ~^/(?:version/{number}/)?de/(?:compare|visualizations)/?$ '<a href="/version/{number}/de/person-evidence">Personenquellen</a>';
    ~^/(?:version/{number}/)?en/(?:compare|visualizations)/?$ '<a href="/version/{number}/en/person-evidence">Person evidence</a>';
}}

"""
    locations = f"""    location ~ ^/(?:version/{number}/)?(?<openmxp_person_lang>de|en)/person-evidence/?$ {{
        alias {root}/$openmxp_person_lang.html;
        default_type text/html;
        charset utf-8;
        add_header Cache-Control "public, max-age=300";
        add_header X-Catalogue-Edition "{edition['id']}";
        add_header X-Content-Type-Options nosniff always;
        add_header Strict-Transport-Security "max-age=31536000" always;
        add_header Referrer-Policy strict-origin-when-cross-origin always;
        add_header Content-Security-Policy "default-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'" always;
    }}
"""
    for name in person_evidence.ASSETS:
        kind = "text/css" if name.endswith(".css") else "text/javascript"
        locations += f"""    location = /web/person-evidence/{name} {{
        alias {root}/{name};
        types {{ }}
        default_type {kind};
        charset utf-8;
    }}
"""
    return (shortcut + original.replace(before, locations + before)
            .replace(navigation, "$openmxp_documentation_link$openmxp_person_evidence_link</nav></div></header><main"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("description", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--vhost", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a fresh output directory")
    edition = read_description(args.description)["edition"]
    digest = export(edition, args.output)
    if args.vhost:
        content = configuration(args.vhost.read_text(encoding="utf-8"), edition, digest)
        (args.output / "nginx-person-evidence.conf").write_text(content, encoding="utf-8")
    print(digest)


if __name__ == "__main__":
    main()
