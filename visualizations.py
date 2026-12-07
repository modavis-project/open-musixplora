"""Bilingual entry point for the data edition's visualizations."""

from html import escape
from urllib.parse import urlencode

import graph_board
import relationship_graph


def title(lang):
    return "Visualisierungen" if lang == "de" else "Visualizations"


def _tool_links(links):
    return '<ul class="visualization-links">' + "".join(
        f'<li><a href="{escape(url, quote=True)}">{escape(label)}</a></li>'
        for url, label in links
    ) + "</ul>"


def _server_content(lang, *, graph_enabled, event_enabled, person_url):
    def t(en, de):
        return de if lang == "de" else en

    prefix = "/" + lang
    graph = prefix + "/visualizations/graph"
    organ = prefix + "/id/4013925"
    places = prefix + "/place-snapshot"
    main_url = graph if graph_enabled else organ + "#relationship-overview"
    main_label = t("Open the relationship graph", "Beziehungsgraph öffnen") if graph_enabled else t(
        "View the Kinoorgel’s relationships", "Beziehungen der Kinoorgel ansehen"
    )
    introduction = t(
        "Follow documented connections, map places of activity or compare records and their sources.",
        "Verfolgen Sie dokumentierte Beziehungen, erkunden Sie Wirkungsorte auf der Karte oder vergleichen Sie Einträge und ihre Quellen.",
    )
    people_tools = [(person_url, t("Evidence in person records", "Quellen zu Personeneinträgen"))] if person_url else []
    people_tools.extend([
        (prefix + "/search/cohort", t("Biographical overview", "Biografischer Überblick")),
        (prefix + "/compare", t("Compare records", "Einträge vergleichen")),
    ])
    date_tools = [(prefix + "/search/events", t("Event search and timeline", "Ereignissuche und Zeitleiste"))] if event_enabled else []
    date_tools.extend([
        (organ + "#object-history", t("Object history · Kinoorgel", "Objektgeschichte · Kinoorgel")),
        (organ + "#sound-sampling", t("Sound-sampling matrix · Kinoorgel", "Aufnahmematrix · Kinoorgel")),
        (prefix + "/id/s4164#chronology", t("Chronology · Johann Heinrich Silbermann", "Chronologie · Johann Heinrich Silbermann")),
    ])
    cards = (
        (t("People and sources", "Personen und Quellen"),
         t("Compare dates, names and the evidence behind them.",
           "Vergleichen Sie Datierungen, Namen und die zugehörigen Quellen."), people_tools),
        (t("Places and activities", "Orte und Wirkungsräume"),
         t("Explore documented place associations and the roles recorded for them.",
           "Erkunden Sie überlieferte Ortsbezüge und die dazu dokumentierten Rollen."),
         [(prefix + "/search/geography", t("Geography of people", "Geografie der Personen")),
          (prefix + "/search/activity", t("Places of activity · organ builders", "Wirkungsorte von Orgelbauern")),
          (places + "#compare-places", t("Compare place associations", "Ortsbezüge vergleichen")),
          (places + "#place-map", t("Map the recovered place records", "Karte der erhaltenen Ortseinträge"))]),
        (t("Dates and recordings", "Datierungen und Aufnahmen"),
         t("Trace an instrument’s history and check which sounds were recorded.",
           "Verfolgen Sie die Geschichte eines Instruments und prüfen Sie, welche Klänge aufgenommen wurden."), date_tools),
    )
    tools = "".join(
        f'<section><h2>{heading}</h2><p>{description}</p>{_tool_links(links)}</section>'
        for heading, description, links in cards
    )
    example = ""
    if graph_enabled:
        example = _tool_links([
            (graph + "?focus=s4066&target=s3186", t("Example · Silbermann and Stein", "Beispiel · Silbermann und Stein")),
            (organ + "#relationship-overview", t("Relationship overview · Kinoorgel", "Beziehungsübersicht · Kinoorgel")),
        ])
    return (
        '<div class="server-visualizations"><div class="visualizations-hero">'
        f'<div><h1>{title(lang)}</h1><p>{introduction}</p></div>'
        f'<section aria-labelledby="visualization-relationships"><h2 id="visualization-relationships">'
        + t("Relationships", "Beziehungen") + '</h2>'
        f'<a class="button" href="{escape(main_url, quote=True)}">{main_label}</a>{example}'
        '</section></div><div class="visualization-grid">' + tools + '</div></div>'
    )


def content(lang, *, portable=False, graph_enabled=False, event_enabled=False, person_url=None):
    if not portable:
        return _server_content(lang, graph_enabled=graph_enabled, event_enabled=event_enabled, person_url=person_url)

    def t(en, de):
        return de if lang == "de" else en

    def record(key, anchor):
        return "record.html?" + urlencode({"lang": lang, "id": key}) + "#" + anchor

    places = f"place-visualization-{lang}.html"
    graph = f"graph-{lang}.html"
    graph_example = [(graph + "?focus=s4066&target=s3186", t("Relationship graph · Silbermann and Stein",
                      "Beziehungsgraph · Silbermann und Stein"))] if graph_enabled else []
    cards = (
        (t("Relationships", "Beziehungen"),
         t("Explore connections between people, institutions and objects, with links to their source statements.",
           "Erkunden Sie Verbindungen zwischen Personen, Institutionen und Objekten. Die Ansichten führen zu den jeweiligen Quellenaussagen."),
         [*graph_example, (record("4013925", "relationship-overview"),
                           t("Relationship overview · Kinoorgel", "Beziehungsübersicht · Kinoorgel"))]),
        (t("Dates and recordings", "Datierungen und Aufnahmen"),
         t("Trace the history of an instrument, inspect recording coverage or compare biographical dates.",
           "Verfolgen Sie die Geschichte eines Instruments, prüfen Sie die Abdeckung der Klangaufnahmen oder vergleichen Sie biografische Datierungen."),
         [(record("4013925", "object-history"), t("Object history · Kinoorgel", "Objektgeschichte · Kinoorgel")),
          (record("4013925", "sound-sampling"), t("Sound-sampling matrix · Kinoorgel", "Aufnahmematrix · Kinoorgel")),
          (record("s4164", "chronology"), t("Chronology · Johann Heinrich Silbermann", "Chronologie · Johann Heinrich Silbermann"))]),
        (t("Places", "Orte"),
         t("Compare the roles recorded in the July 2026 place retrieval, or locate the places it documents with coordinates.",
           "Vergleichen Sie die Rollen aus dem Ortsabruf vom Juli 2026 oder sehen Sie nach, welche Orte mit Koordinaten belegt sind."),
         [(places + "#compare-places", t("Compare place associations", "Ortsbezüge vergleichen")),
          (places + "#place-map", t("Map the recovered place records", "Karte der erhaltenen Ortseinträge"))]),
    )
    article = []
    for heading, text, links in cards:
        article.append(f'<section><h2>{heading}</h2><p>{text}</p>{_tool_links(links)}</section>')
    return f'<h1>{title(lang)}</h1><div class="visualization-grid">{"".join(article)}</div>'


def portable_page(lang, name, title_text, body, edition, *, preview, head="", graph=False):
    other = "en" if lang == "de" else "de"
    switch = "English" if other == "en" else "Deutsch"
    home = "Zum Datenbestand" if lang == "de" else "Browse the collection"
    skip = "Zum Inhalt" if lang == "de" else "Skip to content"
    legal = "Impressum" if lang == "de" else "Legal notice"
    privacy = "Datenschutz" if lang == "de" else "Privacy notice"
    strip = ""
    if preview:
        state = "Lokale Vorschau" if lang == "de" else "Local preview"
        strip = (f'<div class="location"><div class="frame location-inner"><span>{state}</span>'
                 f'<span>https://musixplora.modavis.org/version/{edition}/{name}-{lang}.html</span></div></div>')
    link_class = "language graph-language" if graph else "language"
    return f"""<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title_text} · openMusiXplora Portable</title>
<link rel="stylesheet" href="catalogue.css">{head}</head>
<body><a class="skip" href="#main">{skip}</a>{strip}
<header class="masthead"><div class="frame mast-inner">
<a class="brand" href="index.html?lang={lang}"><span class="mark" aria-hidden="true"><i></i><i></i><i></i><i></i></span>openMusiXplora Portable</a>
<a class="{link_class}" href="{name}-{other}.html" hreflang="{other}" lang="{other}">{switch}</a>
</div></header><main class="frame" id="main">{body}
<p><a href="index.html?lang={lang}">{home}</a></p></main>
<footer class="foot"><div class="frame foot-inner">
<a href="index.html?lang={lang}">openMusiXplora Portable</a>
<nav><a href="imprint-{lang}.html">{legal}</a><a href="privacy-{lang}.html">{privacy}</a></nav>
</div></footer></body></html>
"""


def export_static(destination, edition, *, preview, descriptor=None, record_pin=None):
    for lang in ("en", "de"):
        hub = portable_page(lang, "visualizations", title(lang), content(lang, portable=True, graph_enabled=bool(descriptor)),
                            edition, preview=preview, head='<link rel="stylesheet" href="visualizations.css">')
        (destination / f"visualizations-{lang}.html").write_text(hub, encoding="utf-8")
        if descriptor:
            body = (f'<p><a href="visualizations-{lang}.html">{title(lang)}</a></p>'
                    + relationship_graph.content(lang, descriptor, selector=edition, record_pin=record_pin))
            page = portable_page(lang, "graph", relationship_graph.title(lang), body, edition, preview=preview,
                                 head='<link rel="stylesheet" href="relationship-graph.css">'
                                      '<script type="module" src="relationship-graph.mjs"></script>', graph=True)
            (destination / f"graph-{lang}.html").write_text(page, encoding="utf-8")
    if descriptor:
        export_node_board(destination, edition, descriptor, record_pin, preview=preview)


def export_node_board(destination, edition, descriptor, record_pin, *, preview=False):
    for asset in graph_board.ASSETS:
        (destination / asset).write_bytes((graph_board.WEB / asset).read_bytes())
    for lang in ("en", "de"):
        page = portable_page(lang, "graph-board", graph_board.title(lang),
            graph_board.content(lang, descriptor, edition, record_pin=record_pin),
            edition, preview=preview, head=graph_board.head(), graph=True)
        (destination / f"graph-board-{lang}.html").write_text(page, encoding="utf-8")
