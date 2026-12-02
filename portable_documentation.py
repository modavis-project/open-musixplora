"""Publish the bilingual edition handbook inside a plain static site."""

from html import escape
import json
from pathlib import Path
import re
from urllib.parse import unquote, urlencode, urlsplit

import documentation
import guides
from catalogue import ORIGIN
from legal_notices import footer


EDITION_ROOT = "../../"
SOURCE = Path(__file__).resolve().parent


def filename(lang, key=""):
    return documentation.path(lang, key).rsplit("/", 1)[-1] + ".html" if key else "index.html"


def catalogue_url(lang, **params):
    return "index.html?" + urlencode({"lang": lang, **params})


def local_target(path, query, lang):
    """Translate a public route to its static counterpart where one is defined."""
    body = path.strip("/").split("/")
    if len(body) == 1 and body[0] in documentation.ROOT:
        lang, section = body[0], [""]
    elif body[0] in documentation.ROOT:
        lang, *section = body
    else:
        section = body
    relative = {
        "": catalogue_url(lang),
        "citation": f"citation-{lang}.html",
        "datenschutz": "privacy-de.html",
        "impressum": "imprint-de.html",
        "imprint": "imprint-en.html",
        "privacy": "privacy-en.html",
        "downloads": catalogue_url(lang, view="edition") + "#downloads",
        "place-snapshot": f"place-visualization-{lang}.html",
        "visualizations": f"visualizations-{lang}.html",
        "visualizations/graph": f"graph-{lang}.html" + ("?" + query if query else ""),
        "api/v1/edition-description": "edition-description.json",
        "api/v1/editions": "../../editions.json",
        "api/v1/ontology-profile/1.0.0": "ontology-profile.json",
    }.get("/".join(section))
    kind, *parts = section
    if kind in ("documentation", "dokumentation") and len(parts) <= 1:
        key = documentation.key_for(parts[0]) if parts else ""
        return f"../{lang}/{filename(lang, key)}", True
    if kind in ("id", "evidence") and parts and (len(parts) == 1 or parts[1:] == ["relationships"]):
        param = {"id" if kind == "id" else "evidence": unquote(parts[0])}
        relative = "record.html?" + urlencode({"lang": lang, **param})
        if len(parts) == 2:
            relative += "#catalogue-relationships"
    if kind == "vocab":
        concept = "/" + "/".join(unquote(bit) for bit in section) if parts else None
        relative = catalogue_url(lang, view="vocabulary", **({"concept": concept} if concept else {}))
    if kind == "guides" and len(parts) <= 1:
        key = guides.guide_key(parts[0]) if parts else ""
        relative = f"guides/{lang}/{guides.public_slug(lang, key) or 'index'}.html"
    if section[:3] == ["api", "v1", "annotations"] and len(section) == 4:
        relative = f"annotations/{section[3]}.json"
    if kind == "data" and len(section) == 3 and section[1] in ("modon", "cidoc-crm"):
        relative = "/".join(section)
    return (EDITION_ROOT + relative, relative == "../../editions.json") if relative else (None, False)


def resolver(folder, number, lang):
    def resolve(href):
        url = urlsplit(href)
        if url.netloc and (url.scheme + "://" + url.netloc != ORIGIN):
            return href, False
        if not url.path.startswith("/"):
            return href, False
        path = url.path
        version = re.match(r"^/version/(\d+)(?=/|$)", path)
        if version:
            if int(version[1]) != number:
                return ORIGIN + url._replace(scheme="", netloc="").geturl(), True
            path = path[version.end():]
        href, always_local = local_target(path, url.query, lang)
        if href and (always_local or (folder / urlsplit(href).path).is_file()):
            return href, False
        return ORIGIN + url._replace(scheme="", netloc="").geturl(), True
    return resolve


def export_static(directory, *, preview=False):
    desc = json.loads((directory / "edition-description.json").read_bytes())
    number = desc["edition"]["number"]
    root = directory / "documentation"
    root.mkdir()
    css = (SOURCE / "web/documentation.css").read_text(encoding="utf-8")
    css += ("\n.doc-portal{--pale:var(--wash);padding-block-end:2rem}"
            "\n.doc-portable-notice{margin:1rem 0 0;color:var(--muted);font-size:.92rem}"
            "\n@media print{.location,.doc-portable-notice{display:none}main.frame{width:auto}}\n")
    (root / "documentation.css").write_text(css, encoding="utf-8")
    for lang, other in (("de", "en"), ("en", "de")):
        folder = root / lang
        folder.mkdir()
        resolve = resolver(folder, number, lang)
        for key in ("", *documentation.PAGES, "handbuch"):
            d = documentation.Chapter(lang, desc, resolve=resolve)
            title = documentation._title(lang, key)
            label = d.t("English", "Deutsch")
            note = d.t(
                "Diese Ausgabe enthält die Dokumentation und ihre lokalen Beispiele. "
                "Verweise mit dem Zusatz „Online-Dienst“ öffnen die dynamische Website.",
                "This edition includes the documentation and its local examples. "
                "Links marked “live service” open the online application.",
            )
            banner = ""
            if preview:
                simulated = ORIGIN + f"/version/{number}/{lang}" + documentation.path(lang, key)
                banner = (
                    '<div class="location"><div class="frame location-inner">'
                    f'<span>{d.t("Lokale Vorschau", "Local preview")}</span>'
                    f'<span>{d.t("Simulierte URL", "Simulated URL")} · {escape(simulated)}</span>'
                    '</div></div>'
                )
            alternate = "../" + other + "/" + filename(other, key)
            page = (
                f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width,initial-scale=1">'
                f'<title>{escape(title)} · openMusiXplora Portable</title>'
                '<link rel="stylesheet" href="../../catalogue.css">'
                '<link rel="stylesheet" href="../documentation.css">'
                f'<link rel="alternate" hreflang="{other}" href="{alternate}"></head><body>{banner}'
                f'<a class="skip" href="#main">{d.t("Zum Inhalt", "Skip to content")}</a>'
                '<header class="masthead"><div class="frame mast-inner">'
                f'<a class="brand" href="../../{catalogue_url(lang)}">openMusiXplora Portable</a>'
                f'<a class="language" href="{alternate}" lang="{other}" hreflang="{other}">{label}</a>'
                '</div></header><main class="frame" id="main">'
                f'<p class="doc-portable-notice">{escape(note)}</p>{documentation.content(d, key)}</main>'
                f'<footer class="foot"><nav class="frame foot-inner">{footer(lang, static=True, prefix=EDITION_ROOT)}</nav></footer>'
                '</body></html>'
            )
            (folder / filename(lang, key)).write_text(page, encoding="utf-8")
