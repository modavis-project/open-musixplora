"""Edition-scoped exploration of claims and references in person records."""

from urllib.parse import urlencode

from editions import edition_path
from views import esc, link, page, tr

PATH = "/person-evidence"
ASSETS = ("person-evidence.css", "person-evidence.mjs", "person-evidence-model.mjs",
          "person-evidence-summary.mjs", "record-visualization.mjs")


def title(lang):
    return tr(lang, "Evidence in person records", "Quellen zu Personeneinträgen")


def address(lang, number, **identifiers):
    path = edition_path(str(number), f"/{lang}{PATH}") if number else f"/{lang}{PATH}"
    return path + ("?" + urlencode(identifiers) if identifiers else "")


def render(lang, number, fingerprint):
    t = lambda en, de: tr(lang, en, de)
    if not number:
        raise KeyError("A numbered data edition is required")
    path = address(lang, number)
    source_path = edition_path(str(number), f"/{lang}/search")
    example = address(lang, number, a="s4223", b="s4224")
    second_example = address(lang, number, a="k1159", b="c0534")
    methods = (
        '<details class="pe-method"><summary>' + t("Method and references", "Methode und Literatur") + '</summary>'
        '<p>' + t(
            "An identifier match requires the same scheme and value in one recorded assertion. Name matching compares complete recorded forms or display labels, with Unicode normalization and case and spacing ignored. A candidate is a starting point for checking the sources. A shared connection requires the same original target identifier.",
            "Eine Kennung stimmt überein, wenn Kennungssystem und Wert gemeinsam in derselben Angabe vorkommen. Die Namenssuche vergleicht vollständige überlieferte Namensformen oder Anzeigenamen. Unicode-Schreibweisen, Groß- und Kleinschreibung sowie Leerzeichen werden vereinheitlicht. Ein Treffer dient als Ausgangspunkt für die Prüfung der Quellen. Ein gemeinsamer Bezug setzt dieselbe Originalkennung des Zieleintrags voraus.",
        ) + '</p><p>' + t(
            "The display reads up to three pages per collection from the numbered API. Expand a row for its evidence. The JSON download records the selected identifiers, the loaded rows and whether each collection was read in full.",
            "Die Ansicht ruft bis zu drei Seiten je Sammlung über die nummerierte API ab. Die Quellennachweise lassen sich bei jeder Angabe öffnen. Der JSON-Download enthält die gewählten Kennungen, die abgerufenen Zeilen und Angaben zur Vollständigkeit des Abrufs.",
        ) + '</p><ul><li>'
        + link("https://ceur-ws.org/Vol-4212/paper1.pdf", "Chen et al. · Linking Historical Persons to Archival Documents (SemDH 2026)")
        + '</li><li>'
        + link("https://ceur-ws.org/Vol-4313/dds-paper4.pdf", "Tietz et al. · From Queries to Narratives (DDS 2026)")
        + '</li><li>'
        + link("https://ceur-ws.org/Vol-4320/paper11.pdf", "Rantala et al. · Exploring Medieval Religious Material Culture (SWODCH 2026)")
        + '</li><li>'
        + link("https://ceur-ws.org/Vol-4314/ReDH7.pdf", "Vecchio et al. · Who Gets Linked? (ReDH 2026)")
        + '</li></ul></details>'
    )
    body = (
        f'<div class="person-evidence" data-person-evidence data-edition="{esc(number)}" data-fingerprint="{esc(fingerprint)}">'
        '<p class="crumb">' + link(source_path + "?type=Person", t("People in the catalogue", "Personen im Katalog")) + '</p>'
        f'<h1>{title(lang)}</h1>'
        '<p class="meta">' + t("Data edition", "Datenausgabe") + f' {esc(number)}</p><p>' + t(
            "Trace names, dates, identifiers and relationships to their sources. Compare two entries to find shared identifiers and documented connections.",
            "Verfolgen Sie Namen, Datierungen, Kennungen und Beziehungen bis zu ihren Quellen. Eine Gegenüberstellung zeigt gemeinsame Kennungen und überlieferte Bezüge zweier Einträge.",
        ) + '</p>'
        f'<form method="get" action="{esc(path)}" class="form pe-form">'
        '<label for="pe-a">' + t("First original ID", "Erste Originalkennung") + '<input id="pe-a" name="a" type="text" maxlength="250" required autocapitalize="none" spellcheck="false"></label>'
        '<label for="pe-b">' + t("Second original ID (optional)", "Zweite Originalkennung (optional)") + '<input id="pe-b" name="b" type="text" maxlength="250" autocapitalize="none" spellcheck="false"></label>'
        '<button type="submit">' + t("Show evidence", "Nachweise anzeigen") + '</button></form>'
        '<p class="pe-examples">' + t("Examples", "Beispiele") + ' · '
        + link(example, t("Johann Daniel Silbermann (two entries)", "Johann Daniel Silbermann (zwei Einträge)"))
        + ' · ' + link(second_example, "Stephan Cuntz / Georg Cuntz") + '</p>'
        '<details class="pe-finder" hidden><summary>' + t("Find person records", "Personeneinträge suchen") + '</summary>'
        '<p class="pe-meta">' + t("Search the published Leipzig catalogue export by a recorded name or an exact external identifier.",
                                   "Durchsuchen Sie den veröffentlichten Leipziger Datenexport nach einem überlieferten Namen oder einer exakten externen Kennung.")
        + ' ' + link(source_path + "?type=Person", t("Open general person search", "Allgemeine Personensuche öffnen")) + '</p>'
        '<form class="form" data-pe-search>'
        '<label class="query">' + t("Recorded name", "Überlieferter Name") + '<input name="name" type="search" required maxlength="200"></label>'
        '<button type="submit">' + t("Find by name", "Nach Namen suchen") + '</button></form>'
        '<form class="form" data-pe-search>'
        '<label>' + t("Identifier scheme", "Kennungssystem") + '<input name="scheme" type="text" required maxlength="160" placeholder="GND" autocapitalize="none" spellcheck="false"></label>'
        '<label>' + t("Identifier value", "Kennungswert") + '<input name="value" type="text" required maxlength="300" autocapitalize="none" spellcheck="false"></label>'
        '<button type="submit">' + t("Find exact identifier", "Exakte Kennung suchen") + '</button></form>'
        '<div data-pe-matches></div></details>'
        '<p data-pe-status aria-live="polite"></p><div data-pe-results></div>'
        '<noscript><p class="notice">' + t("The evidence view uses JavaScript. The catalogue and its source links can also be opened directly.", "Die Nachweisansicht verwendet JavaScript. Die Katalogeinträge und ihre Quellennachweise sind auch direkt erreichbar.") + '</p></noscript>'
        + methods + '</div>'
    )
    metadata = ('<link rel="stylesheet" href="/web/person-evidence/person-evidence.css">'
                '<script type="module" src="/web/person-evidence/person-evidence.mjs"></script>')
    return page(lang, title(lang), body, PATH, metadata=metadata)
