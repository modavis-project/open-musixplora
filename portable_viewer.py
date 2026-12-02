"""Generate the standalone edition viewer with its trusted index fingerprint."""

from html import escape
from pathlib import Path
from urllib.parse import urlsplit
import json
import re

from catalogue import SCANS_WITHOUT_FILES
from views import COLLECTIONS_DE, WORDS


FIELD_LABELS = {
    **WORDS,
    "name": ("Name", "Name"),
    "recorded_name": ("Recorded name", "Überlieferter Name"),
    "given": ("Given name", "Vorname"),
    "family": ("Family name", "Familienname"),
    "fact": ("Description and properties", "Beschreibung und Merkmale"),
    "date": ("Date", "Datierung"),
    "classification": ("Classification", "Klassifikation"),
    "component": ("Part of the statement", "Bestandteil der Angabe"),
    "role": ("Role", "Rolle"),
    "closure_or_end": ("Closure or end", "Schließung oder Ende"),
    "start_in_source": ("Start as recorded", "Überlieferter Beginn"),
    "end_in_source": ("End as recorded", "Überliefertes Ende"),
    "code": ("Code", "Code"),
    "scheme": ("Identifier scheme", "Kennungssystem"),
    "status": ("Status", "Status"),
    "label": ("Label", "Bezeichnung"),
    "source_statuses": ("Status in the source", "Status in der Quelle"),
    "source_language_code": ("Source language code", "Sprachcode der Quelle"),
    "source_qualifier": ("Source qualifier", "Zusatz in der Quelle"),
    "source_title_code": ("Source title code", "Titelcode der Quelle"),
    "source_note": ("Source note", "Anmerkung in der Quelle"),
    "source_label": ("Source label", "Bezeichnung in der Quelle"),
    "source_direction_code": ("Direction code in the source", "Richtungscode in der Quelle"),
    "source_term": ("Term as recorded", "Überlieferter Begriff"),
    "term_status": ("Terminology status", "Status der Terminologie"),
    "event": ("Related event", "Zugehöriges Ereignis"),
    "format": ("Format", "Format"),
    "urls": ("Links", "Verweise"),
    "unit": ("Unit", "Einheit"),
    "record_status": ("Catalogue status", "Katalogstatus"),
    "catalogue_type": ("Catalogue type", "Katalogtyp"),
    "catalogue_status": ("Catalogue status", "Katalogstatus"),
    "catalogue_match": ("Match to a catalogue identifier", "Entsprechung zu einer Katalogkennung"),
    "id": ("Identifier", "Kennung"),
    "labels": ("Recorded labels", "Überlieferte Bezeichnungen"),
    "kind": ("Record type", "Art der Angabe"),
    "display": ("Display name", "Anzeigename"),
    "language_variant": ("Name in another language", "Namensform in einer anderen Sprache"),
    "recorded_at": ("Response retrieved at (UTC)", "Abrufzeitpunkt (UTC)"),
    "snapshot_written_at": ("Snapshot stored at (UTC)", "Speicherzeitpunkt der Momentaufnahme (UTC)"),
    "source_catalogue_version": ("Version reported by the Leipzig catalogue", "Versionsangabe des Leipziger Katalogs"),
    "source_preferred_forms": ("Preferred forms in the source", "Vorzugsformen in der Quelle"),
    "source_public_flag": ("Public status in the source", "Öffentlichkeitsstatus in der Quelle"),
    "source_url": ("Source address", "Quellenadresse"),
    "payload_sha256": ("Archived response (SHA-256)", "Archivierte Antwort (SHA-256)"),
    "source_latitude": ("Latitude as recorded", "Breitengrad in der Quelle"),
    "source_longitude": ("Longitude as recorded", "Längengrad in der Quelle"),
    "source_marker": ("Source marker", "Kennzeichen in der Quelle"),
    "source_display_label": ("Display label in the source", "Anzeigebezeichnung in der Quelle"),
    "source_code": ("Code in the source", "Code in der Quelle"),
    "source": ("Source", "Quelle"),
    "member": ("Entry as recorded", "Eintrag in der Quelle"),
    "place_id": ("Place identifier", "Ortskennung"),
    "path_number": ("Hierarchy number", "Nummer der Hierarchie"),
    "list": ("Position relative to the named place", "Lage zum genannten Ort"),
    "before": ("Broader places", "Übergeordnete Orte"),
    "after": ("Narrower places", "Untergeordnete Orte"),
    "source_category": ("Category in the source", "Kategorie in der Quelle"),
    "version": ("Version", "Version"),
    "category": ("Category", "Kategorie"),
    "subject": ("Subject", "Ausgangseintrag"),
    "object": ("Object", "Zieleintrag"),
    "direction": ("Direction in the catalogue", "Richtung im Katalog"),
    "year": ("Year", "Jahr"),
    "month": ("Month", "Monat"),
    "day": ("Day", "Tag"),
    "unknown": ("Undetermined", "Unbestimmt"),
    "exact": ("Exact", "Genau"),
    "master": ("Catalogue entry", "Katalogeintrag"),
    "snapshot_reference": ("Documented in the Leipzig place retrieval", "Im Leipziger Ortsabruf belegt"),
    "unresolved": ("Unresolved identifier", "Nicht aufgelöste Kennung"),
}


def template_json(value):
    return json.dumps(value, ensure_ascii=True).replace("<", "\\u003c")


def presentation_date_expression():
    """JS expression for the edition date in a self-contained, offline viewer."""
    from edition_dates import EDITION_ID, PUBLICATION_DATE
    return (f'(index.edition.id === {template_json(EDITION_ID)} && index.edition.number === 1'
            f' ? {template_json(PUBLICATION_DATE)} : index.edition.issued)')


def render(index_sha256: str, archive_url: str | None = None, *, static_site=False) -> str:
    if not re.fullmatch(r"[0-9a-f]{64}", index_sha256):
        raise ValueError("Provide the edition index SHA-256 in lowercase hexadecimal")
    if archive_url is not None:
        parsed = urlsplit(archive_url)
        loopback = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        if (
            not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.fragment
            or parsed.port == 0
            or not parsed.path.strip("/")
            or any(ord(c) <= 32 or ord(c) == 127 or c == chr(92) for c in archive_url)
            or not (parsed.scheme == "https" or (loopback and parsed.scheme == "http"))
        ):
            raise ValueError(
                "Use a version-specific HTTPS file URL or a loopback HTTP file URL"
            )
    from legal_notices import footer

    template = Path(__file__).with_name("web") / "portable-record.html"
    html = template.read_text(encoding="utf-8")
    legal = "".join(footer(lang, static=static_site,
                           prefix="" if static_site else "https://musixplora.modavis.org")
                    for lang in ("de", "en"))
    return (
        html.replace("__INDEX_SHA256__", index_sha256)
        .replace("__PUBLIC_EDITION_DATE__", presentation_date_expression())
        .replace("__RECORD_READER__", (Path(__file__).parent / "static-site/record-reader.mjs")
                 .read_text(encoding="utf-8").replace("export function ", "function ", 1))
        .replace("__COLLECTIONS__", template_json(COLLECTIONS_DE))
        .replace("__FIELD_LABELS__", template_json(FIELD_LABELS))
        .replace("__SCANS_WITHOUT_FILES__", template_json(SCANS_WITHOUT_FILES))
        .replace("__ARCHIVE_URL__", escape(archive_url or "", quote=True))
        .replace("__LEGAL_LINKS__", legal)
        .replace("__STATIC_HEAD__", (
            '<meta name="openmusixplora-static" content="1"><link rel="stylesheet" href="record-site.css">'
            '<link rel="stylesheet" href="record-visualization.css"><link rel="stylesheet" href="record-chronology.css">'
        ) if static_site else "")
    )


if __name__ == "__main__":
    import argparse
    import sys

    parser = argparse.ArgumentParser(
        description="Write a static record viewer for a previously built edition to stdout."
    )
    parser.add_argument("index_sha256", help="Trusted edition index SHA-256 digest")
    parser.add_argument(
        "--archive-url", help="Version-specific HTTPS archive file, or HTTP on loopback"
    )
    args = parser.parse_args()
    try:
        sys.stdout.buffer.write(
            render(args.index_sha256, args.archive_url).encode("utf-8")
        )
    except ValueError as error:
        parser.error(str(error))
