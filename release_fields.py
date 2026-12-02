"""Additional public catalogue fields and display-safe source literals."""

import html
import ipaddress
import re
from html.parser import HTMLParser
from urllib.parse import parse_qsl, urlsplit

# No data from system accounts, editorial logs, raw image paths or internal storage.
PRIVATE_PATH = re.compile(
    r"(?i)(?:file://|(?:^|[\s\"'(=])/(?:users|volumes|srv|var|home|mnt|private|tmp|www|opt|media|data|usr|etc)/|\b[a-z]:[\\/]|(?:^|\s)\\\\[^\s]+|\b(?:localhost|127\.0\.0\.1)\b|https?://[^/\s]+@[^/\s]+|[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,})"
)
TAG = re.compile(r"</?[a-zA-Z][^<>]{0,2048}>")
BR = re.compile(r"<(?:br\s*/?|/p|/par|/title)>", re.IGNORECASE)


def text_value(value):
    if not isinstance(value, str):
        return value
    if PRIVATE_PATH.search(value):
        return None
    if "<" in value or "&" in value:
        value = html.unescape(TAG.sub("", BR.sub("\n", value)))
    return value if not PRIVATE_PATH.search(value) else None


def safe_url(url):
    if not isinstance(url, str) or PRIVATE_PATH.search(url):
        return None
    try:
        parts = urlsplit(url.strip())
        host = parts.hostname or ""
        try:
            if not ipaddress.ip_address(host).is_global:
                return None
        except ValueError:
            pass
        if any(
            k.casefold()
            in {"password", "token", "access_token", "secret", "api_key", "apikey"}
            for k, _ in parse_qsl(parts.query)
        ):
            return None
        if (
            parts.scheme in ("https", "http")
            and "." in host
            and not parts.username
            and not parts.password
            and not any(ch.isspace() for ch in url)
            and not host.endswith((".internal", ".local", ".localhost"))
        ):
            return url.strip()
    except ValueError:
        pass
    return None


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() == "a" and (url := safe_url(dict(attrs).get("href"))):
            self.links.append(url)


def links(value):
    if not isinstance(value, str) or not value:
        return []
    if direct := safe_url(value):
        return [direct]
    parser = Links()
    try:
        parser.feed(value)
    except (ValueError, AssertionError):
        pass
    return list(dict.fromkeys(parser.links))


def populated(row, fields):
    return {
        name: row[key] for key, name in fields.items() if row.get(key) not in ("", None)
    }


def extra_facts(table, row, evidence):
    def fact(kind, **fields):
        return {"type": kind, "evidence": evidence, **fields}

    facts = []
    if table == "loci_master":
        if row.get("F81") and row.get("F84"):
            try:
                latitude, longitude = float(row["F81"]), float(row["F84"])
                if -90 <= latitude <= 90 and -180 <= longitude <= 180:
                    facts.append(
                        fact("coordinates", latitude=latitude, longitude=longitude)
                    )
            except ValueError:
                pass
        if row.get("F79"):
            facts.append(fact("place_type", value=row["F79"]))
        for key in ("F510", "F520", "F530", "F540", "F550", "F560"):
            for url in links(row.get(key)):
                facts.append(fact("external_reference", uri=url))
    elif table in ("casae_gewerbeswd", "casae_gewerbenmu"):
        field = "F35" if table == "casae_gewerbeswd" else "F36"
        if value := row.get(field):
            facts.append(
                fact(
                    "organization_activity",
                    value=value,
                    **populated(row, {field + "A": "position"}),
                )
            )
    elif table == "casae_master":
        for key in ("F520", "F53", "F54", "F55", "F56", "F88"):
            for url in links(row.get(key)):
                facts.append(fact("external_reference", uri=url))
            if key in ("F520", "F53") and row.get(key):
                facts.append(fact("citation", value=row[key]))
    elif table == "bild" and str(row.get("Nutzerlevel")) == "0":
        if url := safe_url(row.get("Link")):
            facts.append(
                fact(
                    "media_reference", uri=url, **populated(row, {"Credits": "credit"})
                )
            )
    elif table == "sonus_master":
        technical = populated(
            row,
            {
                "midi_nn": "midi_note_number",
                "midi_velocity": "midi_velocity",
                "ton_id": "tone_id",
                "variant_primary": "primary_variant",
                "variant_secondary": "secondary_variant",
                "variant_tertiary": "tertiary_variant",
                "variant_definition": "variant_definition",
            },
        )
        if technical:
            facts.append(fact("sound", **technical))
    elif table == "sonus_modulatoren":
        if row.get("modulator"):
            facts.append(
                fact(
                    "sound_modulator",
                    value=row["modulator"],
                    **populated(row, {"order": "position"}),
                )
            )
    elif table == "sonus_version":
        technical = populated(
            row,
            {
                "file_hash": "source_file_hash",
                "version_count": "source_version",
                "type": "recording_type",
                "status": "processing_status",
                "format": "file_format",
                "samplerate": "sample_rate_hz",
                "bitdepth": "bit_depth",
                "channels": "channels",
                "recording_date": "recording_date",
                "license": "license",
                "license_giver": "rights_holder",
                "duration": "duration_seconds",
                "f0": "fundamental_frequency_hz",
                "cent_to_equal": "deviation_cents",
                "rms": "rms",
                "peak": "peak",
                "loudness": "loudness",
            },
        )
        for key in ("recording", "processing", "analysis"):
            value = row.get("protocol_id_" + key)
            if value and value != "Protocol-ID":
                technical[key + "_protocol"] = value
        if technical:
            facts.append(fact("recording", **technical))
    elif table == "sonus_comment":
        if row.get("comment"):
            facts.append(
                fact(
                    "recording_quality_note",
                    value=row["comment"],
                    source_file_hash=row["version_hash"],
                )
            )
    elif table == "fehlanzeige":
        if row.get("Fehlanzeige"):
            facts.append(fact("historical_catalogue_check", value=row["Fehlanzeige"]))
    elif table == "bibtex":
        if row.get("Bibtex"):
            facts.append(
                fact("bibliographic_record", format="BibTeX", value=row["Bibtex"])
            )
    elif table == "artikel" and row.get("F71"):
        # Rights for article texts are not established. Only release bibliographic metadata.
        fragment = str(row["F71"])
        titles = re.findall(
            r"<(?:title|lemma)\b[^>]*>([^<]+)</", fragment, re.IGNORECASE
        )
        authors = re.findall(
            r'<person\s+type=["\']author["\'][^>]*>([^<]+)</person',
            fragment,
            re.IGNORECASE,
        )
        version = re.search(
            r'<version\b[^>]*date=["\']([^"\']+)', fragment, re.IGNORECASE
        )
        if titles or authors:
            presentation = {}
            if titles:
                presentation["titles"] = titles
            if authors:
                presentation["authors"] = authors
            if version:
                presentation["source_date"] = version[1]
            facts.append(fact("article_reference", **presentation))
    return facts
