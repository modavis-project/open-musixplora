"""Render the edition-bound relationship board for Server and Portable."""

from html import escape
import json
from pathlib import Path
from string import Template
from urllib.parse import urlencode

WEB = Path(__file__).with_name("web")
ASSETS = (
    "graph-board.mjs", "graph-board-data.mjs", "graph-board-shell.css",
    "node-board.mjs", "node-board.css",
)
LABELS = {
    "board_title": ("Relationship canvas", "Knotenansicht"),
    "maximize": ("Fill window", "Fenster füllen"), "close_name": ("Close canvas", "Graphen schließen"),
    "close": ("Close", "Schließen"), "loading": ("Loading connections…", "Die Verbindungen werden geladen …"),
    "view": ("View", "Ansicht"), "graph": ("Graph", "Graph"), "records": ("Records", "Einträge"),
    "evidence": ("Evidence", "Nachweise"), "filters": ("Find and filter records", "Einträge suchen und filtern"),
    "search": ("Name or original ID", "Name oder Originalkennung"), "example": ("e.g. Andrein or a0268", "z. B. Andrein oder a0268"),
    "type": ("Record type", "Eintragsart"), "any_type": ("All record types", "Alle Eintragsarten"),
    "direction": ("Direction", "Richtung"), "any_direction": ("Either direction", "Beide Richtungen"),
    "outgoing": ("From the starting record", "Vom Ausgangseintrag aus"),
    "incoming": ("Towards the starting record", "Zum Ausgangseintrag hin"),
    "roles": ("Roles and references", "Rollen und Verweise"), "clear": ("Reset filters", "Filter zurücksetzen"),
    "list_label": ("Matching records. Use the arrow keys to navigate.", "Gefundene Einträge. Mit den Pfeiltasten durch die Liste wechseln."),
    "empty": ("No records match these filters.", "Keine Einträge entsprechen den Filtern."),
    "graphic": ("Graph view", "Grafische Ansicht"), "camera": ("Zoom and position", "Maßstab und Position"),
    "zoom_in": ("Zoom in", "Vergrößern"), "zoom_out": ("Zoom out", "Verkleinern"),
    "start_title": ("Return to the initial position and zoom", "Zum Ausgangspunkt und Startmaßstab zurückkehren"),
    "start": ("Start view", "Startansicht"), "fit_title": ("Fit all filtered cards in the viewport", "Alle gefilterten Karten in den Ausschnitt einpassen"),
    "fit": ("Fit cards", "Alle Karten"), "reset_arrangement": ("Reset arrangement", "Anordnung zurücksetzen"),
    "reset_title": ("Restore moved cards", "Verschobene Karten zurücksetzen"),
    "root_wires_title": ("Show connections to the starting record", "Verbindungen zum Ausgangseintrag einblenden"),
    "root_wires": ("Direct links", "Direkte Verbindungen"), "wires": ("Connections", "Verbindungslinien"),
    "cross_title": ("Show connections between visible records", "Verbindungen zwischen den sichtbaren Einträgen einblenden"),
    "cross": ("Cross-links", "Querverbindungen"),
    "canvas": ("Graph. Arrow keys pan. Shift and an arrow key move the selected card. Plus and minus zoom. Home resets the view.",
               "Graph. Pfeiltasten verschieben die Ansicht. Umschalt- und Pfeiltasten verschieben die gewählte Karte. Plus und Minus zoomen. Mit Pos1 zur Startansicht."),
    "empty_canvas": ("No connections under these filters", "Keine Verbindungen unter diesen Filtern"),
    "jump": ("Jump to a region", "Zu einem Bereich springen"),
    "pan_help": ("Drag cards · scroll to zoom", "Karten ziehen · Scrollen zum Zoomen"),
    "inspector": ("Relationships and evidence", "Beziehungen und Nachweise"),
    "back": ("Back to the relationship graph", "Zurück zum Beziehungsgraphen"),
    "open": ("Open node canvas", "Knotenansicht öffnen"),
    "intro": ("Drag cards, explore roles and open the underlying evidence.",
              "Verschieben Sie Karten, erkunden Sie Rollen und öffnen Sie die zugehörigen Quellennachweise."),
}


def title(lang):
    return LABELS["board_title"][lang == "de"]


def head(prefix=""):
    return ('<link rel="stylesheet" href="' + prefix + 'graph-board-shell.css">'
            '<link rel="stylesheet" href="' + prefix + 'node-board.css">'
            '<script type="module" src="' + prefix + 'graph-board.mjs"></script>')


def content(lang, descriptor, selector, *, record_pin="", query=None, local=False):
    terms = {key: values[lang == "de"] for key, values in LABELS.items()}
    terms["edition_label"] = ("Datenausgabe " if lang == "de" else "Data Edition ") + str(selector)
    shell = Template((WEB / "graph-board-shell.html").read_text(encoding="utf-8")).substitute(
        {key: escape(str(value), quote=True) for key, value in terms.items()})
    descriptor = descriptor or {}
    fields = {
        "topology": json.dumps(descriptor, ensure_ascii=False, separators=(",", ":")),
        "edition": descriptor.get("edition", ""), "selector": selector,
        "record-pin": record_pin, "local-source": "neighborhood.json" if local else "",
    }
    dataset = " ".join(f'data-{key}="{escape(str(value), quote=True)}"' for key, value in fields.items())
    path = (f"graph-{lang}.html" if record_pin else
            f"/version/{selector}/{lang}/visualizations/graph")
    if query:
        path += "?" + urlencode(query)
    return (f'<section class="graph-board-host" id="graph-board" {dataset}>'
            f'<p class="crumb"><a id="graph-board-back" href="{escape(path, quote=True)}">{terms["back"]}</a></p>'
            f'<h1>{terms["board_title"]}</h1><p>{terms["intro"]}</p>'
            f'<button type="button" class="primary" id="open" aria-haspopup="dialog">{terms["open"]}</button>'
            '<p id="board-error" role="status" hidden></p>' + shell + '</section>')
