"""Bilingual, edition-aware documentation and a self-contained reading copy."""

from html import escape

from catalogue import ORIGIN
from editions import edition_path
from views import page

from documentation_access import PAGES as ACCESS
from documentation_core import PAGES as CORE
from documentation_data import PAGES as DATA

ROOT = {"de": "/dokumentation", "en": "/documentation"}
ENGLISH = {
    "quellen": "sources", "aufbereitung": "processing", "bestand": "coverage",
    "modell": "data-model", "api": "api-and-search", "forschung": "research",
    "vernetzung": "linked-data", "kennungen": "identifiers", "archive": "archives",
    "betrieb": "operations", "freigabe": "release-method", "handbuch": "handbook",
}
GROUPS = (
    ("Daten und Methode", "Data and methods", ("quellen", "aufbereitung", "bestand", "modell")),
    ("Recherche und Austausch", "Research and exchange", ("api", "forschung", "vernetzung")),
    ("Erhalt und Veröffentlichung", "Preservation and release", ("kennungen", "archive", "betrieb", "freigabe")),
)
PAGES = {**DATA, **CORE, **ACCESS}


def path(lang, key=""):
    return ROOT[lang] + ("/" + (ENGLISH[key] if lang == "en" else key) if key else "")


def key_for(slug):
    key = next((key for key, alias in ENGLISH.items() if alias == slug), slug)
    if key and key != "handbuch" and key not in PAGES:
        raise KeyError(slug)
    return key


def _language(lang, value):
    return value if isinstance(value, str) else value[lang == "en"]


def _link(href, text, attrs=""):
    return f'<a href="{escape(href, quote=True)}"{attrs}>{escape(text)}</a>'


def _title(lang, key):
    if key in ("", "handbuch"):
        return _language(lang, ("Systemdokumentation", "System documentation"))
    return _language(lang, PAGES[key][:2])


class Chapter:
    def __init__(self, lang, data, *, external=False, resolve=None):
        self.lang = lang
        self.data = data
        self.selector = str(data["edition"]["number"] or data["edition"]["id"])
        self.external = external
        self.resolve = resolve
        self.parts = []

    def t(self, de, en):
        return en if self.lang == "en" else de

    def address(self, href):
        return self.destination(href)[0]

    def destination(self, href):
        href = href.replace("{lang}", self.lang)
        for stem in (f"/{self.lang}/documentation", f"/{self.lang}/dokumentation"):
            if href == stem or href.startswith(stem + "/"):
                key = key_for(href[len(stem):].lstrip("/"))
                href = f"/{self.lang}" + path(self.lang, key)
                break
        if href.startswith("/") and not href.startswith("//"):
            current = ("/de/datenschutz", "/de/impressum", "/en/privacy", "/en/imprint", "/openapi.json")
            href = href if href in current or href.startswith("/version/") else edition_path(self.selector, href)
            if self.external:
                href = ORIGIN + href
        return self.resolve(href) if self.resolve else (href, False)

    def heading(self, de, en):
        self.parts.append("<h2>" + escape(self.t(de, en)) + "</h2>")

    def paragraph(self, de, en):
        self.parts.append("<p>" + escape(self.t(de, en)) + "</p>")

    def code(self, snippet):
        self.parts.append("<pre><code>" + escape(snippet.strip()) + "</code></pre>")

    def _list(self, tag, items):
        content = "".join("<li>" + escape(_language(self.lang, item)) + "</li>" for item in items)
        self.parts.append(f"<{tag}>{content}</{tag}>")

    def steps(self, *pairs):
        self._list("ol", pairs)

    def bullets(self, *pairs):
        self._list("ul", pairs)

    def links(self, *triples):
        refs = []
        for url, de, en in triples:
            address, on_live_service = self.destination(url)
            label = self.t(de, en)
            if on_live_service:
                label += self.t(" (Online-Dienst)", " (live service)")
            refs.append("<li>" + _link(address, label) + "</li>")
        self.parts.append('<ul class="doc-links">' + "".join(refs) + "</ul>")

    def table(self, headers, rows):
        head = "".join(f'<th scope="col">{escape(_language(self.lang, cell))}</th>' for cell in headers)
        body = "".join("<tr>" + "".join(f"<td>{escape(_language(self.lang, str(cell) if not isinstance(cell, (tuple, list)) else cell))}</td>"
                                       for cell in row) + "</tr>" for row in rows)
        self.parts.append(f'<div class="doc-table"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>')


def _toc(d, active):
    groups = []
    for de, en, keys in GROUPS:
        items = []
        for key in keys:
            href = d.address(f"/{d.lang}" + path(d.lang, key))
            current = ' aria-current="page"' if key == active else ""
            items.append("<li>" + _link(href, _title(d.lang, key), current) + "</li>")
        groups.append(f'<section><h2>{escape(d.t(de, en))}</h2><ul>{"".join(items)}</ul></section>')
    return "".join(groups)


def _edition_line(d):
    e = d.data["edition"]
    issued = e.get("issued")
    if issued:
        from views import display_date
        issued = display_date(d.lang, issued)
    identifier = str(e["number"] or e["id"])
    return escape(d.t("Datenausgabe ", "Data edition ") + identifier + (f" ({issued})" if issued else ""))


def _catalogue(d):
    return _link(d.address(f"/{d.lang}/id/4013925"),
                 d.t("Kinoorgel 4013925", "Cinema organ 4013925"))


def _index(d):
    modules = []
    for de, en, keys in GROUPS:
        cards = []
        for key in keys:
            label, intro = _title(d.lang, key), _language(d.lang, PAGES[key][2:4])
            href = d.address(f"/{d.lang}" + path(d.lang, key))
            cards.append("<li>" + _link(href, label) + f"<p>{escape(intro)}</p></li>")
        modules.append(f'<section><h2>{escape(d.t(de, en))}</h2><ul>{"".join(cards)}</ul></section>')
    cover = d.t(
        "Wie der Leipziger musiXplora-Datenbestand erhalten, aufbereitet und als zitierbare Datenausgabe bereitgestellt wird.",
        "How the Leipzig musiXplora data is preserved, transformed and made available as a citable edition.",
    )
    lineage = d.t(
        "Der Weg eines Eintrags",
        "The path of a record",
    )
    steps = (
        (("Quelle", "Source"), ("Erhaltener Leipziger Export und gesonderter Ortsabruf.", "Preserved Leipzig export and separate place retrieval.")),
        (("Datenmodell", "Data model"), ("Originalkennungen verbinden Aussagen, Beziehungen und Nachweise.", "Original identifiers connect assertions, relationships and evidence.")),
        (("Datenausgabe", "Data edition"), ("Nummerierte Webseiten, API und Dateien geben denselben Datenstand wieder.", "Numbered pages, APIs and files represent the same edition.")),
    )
    flow = "".join(f"<li><strong>{escape(d.t(*label))}</strong><span>{escape(d.t(*copy))}</span></li>" for label, copy in steps)
    handbook = _link(d.address(f"/{d.lang}" + path(d.lang, "handbuch")),
                     d.t("Gesamtes Handbuch lesen und drucken", "Read and print the complete handbook"), ' class="doc-primary"')
    record = _catalogue(d)
    return (
        f'<div class="doc-intro"><h1>{escape(_title(d.lang, ""))}</h1><p>{escape(cover)}</p>'
        f'<p class="doc-edition">{_edition_line(d)}</p><p class="doc-actions">{handbook}</p></div>'
        f'<section class="doc-flow-section" aria-labelledby="doc-flow"><h2 id="doc-flow">{lineage}</h2>'
        f'<ol class="doc-flow">{flow}</ol><p>{escape(d.t("Beispiel im Datenbestand", "Worked example in the catalogue"))} · {record}</p></section>'
        f'<div class="doc-groups">{"".join(modules)}</div>'
    )


def _chapter(d, key):
    PAGES[key][4](d)
    intro = _language(d.lang, PAGES[key][2:4])
    chapters = [k for _, _, keys in GROUPS for k in keys]
    idx = chapters.index(key)
    routes = []
    for other, label in ((chapters[idx - 1] if idx else "", d.t("Zurück", "Previous")),
                         (chapters[idx + 1] if idx + 1 < len(chapters) else "", d.t("Weiter", "Next"))):
        routes.append(_link(d.address(f"/{d.lang}" + path(d.lang, other)), label + " · " + _title(d.lang, other)))
    sidebar = _toc(d, key)
    section_title = escape(d.t("Systemdokumentation", "System documentation"))
    chapter_navigation = f'<nav aria-label="{section_title}">{sidebar}</nav>'
    return (
        f'<p class="crumb">{_link(d.address(f"/{d.lang}" + path(d.lang)), section_title)}</p>'
        f'<div class="doc-layout"><aside>{chapter_navigation}</aside>'
        f'<details class="doc-chapters"><summary>{escape(d.t("Kapitelübersicht", "Documentation chapters"))}</summary>'
        f'{chapter_navigation}</details>'
        f'<article class="doc-article"><h1>{escape(_title(d.lang, key))}</h1>'
        f'<p class="doc-lead">{escape(intro)}</p>{"".join(d.parts)}'
        f'<nav class="doc-next" aria-label="{escape(d.t("Weitere Kapitel", "Other chapters"))}">{"".join(routes)}</nav></article></div>'
    )


def _book(d):
    keys = [key for _, _, group in GROUPS for key in group]
    contents = "".join("<li>" + _link("#" + key, _title(d.lang, key)) + "</li>" for key in keys)
    docs = []
    for key in keys:
        c = Chapter(d.lang, d.data, external=d.external, resolve=d.resolve)
        PAGES[key][4](c)
        docs.append(f'<section class="doc-book-chapter" id="{key}"><h2>{escape(_title(d.lang, key))}</h2>'
                    f'<p class="doc-lead">{escape(_language(d.lang, PAGES[key][2:4]))}</p>'
                    + "".join(c.parts).replace("<h2>", "<h3>").replace("</h2>", "</h3>") + "</section>")
    return (f'<div class="doc-book"><h1>{escape(_title(d.lang, "handbuch"))}</h1>'
            f'<p class="doc-edition">{_edition_line(d)}</p>'
            f'<nav class="doc-book-index" aria-label="{escape(d.t("Inhaltsverzeichnis", "Contents"))}"><ol>{contents}</ol></nav>'
            + "".join(docs) + "</div>")


def content(d, key):
    body = _book(d) if key == "handbuch" else _chapter(d, key) if key else _index(d)
    return '<div class="doc-portal">' + body + "</div>"


def render(lang, key, data, *, external=False):
    d = Chapter(lang, data, external=external)
    return page(lang, _title(lang, key), content(d, key),
                path(lang, key), alternate_path=path("en" if lang == "de" else "de", key),
                metadata='<link rel="stylesheet" href="/web/documentation.css?v=2">')
