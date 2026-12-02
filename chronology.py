"""Pass published date statements to the shared record chronology."""

from html import escape
import json


def html(dates, lang):
    if sum(bool(row.get("earliest") and row.get("latest")) for row in dates) < 2:
        return ""
    fields = ("type", "precision", "source_role", "source_value", "value", "earliest", "latest")
    rows = [{key: row[key] for key in fields if key in row} for row in dates]
    data = escape(json.dumps(rows, ensure_ascii=False, separators=(",", ":")), quote=True)
    return (
        '<div data-chronology="' + data + '" hidden></div>'
        '<script type="module" src="/web/record-chronology.mjs"></script>'
    )
