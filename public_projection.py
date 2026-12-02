"""Compact public representations of the source-preserving archive projection.

Evidence callbacks retain access to source assertions without exposing storage
layouts in this representation. No source expression is translated or corrected.
"""

import re
from datetime import date
from html import unescape
from urllib.parse import urlsplit

from release_fields import extra_facts

ENTITY_TYPES = {
    "musici": "Person",
    "loci": "Place",
    "casae": "Organization",
    "baccae": "Object",
    "res": "Resource",
    "catalogus": "Resource",
    "eventa": "Event",
    "sonus": "Sound",
}
DATE_TYPES = {
    "F13": "birth",
    "F14": "death",
    "F17": "first_mention",
    "F18": "last_mention",
}
CLASSIFICATION_TYPES = {
    "music_occupation": "music_occupation",
    "other_occupation": "other_occupation",
    "historical_title": "historical_occupation_or_title",
    "sector": "sector",
    "source_classification": "source_classification",
}
MONTHS = {
    "jan": 1,
    "feb": 2,
    "mär": 3,
    "maer": 3,
    "mar": 3,
    "apr": 4,
    "mai": 5,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "sept": 9,
    "okt": 10,
    "oct": 10,
    "nov": 11,
    "dez": 12,
    "dec": 12,
}


def _present(value):
    return value is not None and value != "" and value != [] and value != {}


def _evidence(item, evidence_ref, *, lookups=True):
    sources = [item.get("source")]
    if lookups:
        sources.extend(
            match.get("source")
            for match in item.get("lookup_matches", [])
            if isinstance(match, dict)
        )
    result = []
    for source in sources:
        if isinstance(source, dict):
            reference = evidence_ref(source)
            if reference and reference not in result:
                result.append(reference)
    return result


def _concept(value):
    if not isinstance(value, dict):
        return None
    result = {
        key: value[key]
        for key in ("scheme", "code", "label")
        if _present(value.get(key))
    }
    if str(result.get("scheme", "")).startswith("musixplora:") and result.get("label"):
        result["language"] = "de"
    if isinstance(value.get("matched_as"), list):
        result["matched_as"] = [
            key
            for key in value["matched_as"]
            if key in ("actor", "actor_feminine", "action")
        ]
    authorities = []
    for identifier in value.get("external_identifiers", []):
        if (
            isinstance(identifier, dict)
            and _present(identifier.get("scheme"))
            and _present(identifier.get("value"))
        ):
            authority = {"scheme": identifier["scheme"], "value": identifier["value"]}
            if _present(identifier.get("label_form")):
                authority["label_form"] = identifier["label_form"]
            authorities.append(authority)
    if authorities:
        result["identifiers"] = authorities
    return result or None


def entity_summary(entity, resource_url):
    """Describe a search result or relation endpoint without storage fields."""
    identifier = str(entity.get("id", ""))
    result = {
        "id": identifier,
        "type": ENTITY_TYPES.get(entity.get("family"), "Entity"),
        "label": str(entity.get("title") or identifier),
    }
    if identifier and entity.get("exists") is not False:
        result["url"] = resource_url(identifier)
    if entity.get("ambiguous"):
        result["ambiguous"] = True
        result["types"] = list(
            dict.fromkeys(
                ENTITY_TYPES.get(family, "Entity")
                for family in entity.get("families", [])
            )
        )
    return result


def _http_uri(value):
    if not isinstance(value, str) or any(char in value for char in ("\r", "\n")):
        return None
    try:
        parts = urlsplit(value)
    except ValueError:
        return None
    return value if parts.scheme.lower() in ("http", "https") and parts.netloc else None


def identifiers(projection, evidence_ref):
    """Group identical source scheme/value pairs while keeping their evidence."""
    grouped = {}
    for source in projection.get("external_identifiers", []):
        scheme, value = source.get("scheme"), source.get("value")
        if not _present(scheme) or not _present(value):
            continue
        key = (str(scheme), str(value))
        item = grouped.setdefault(
            key,
            {
                "scheme": str(scheme),
                "value": value,
                "label": str(source.get("label") or scheme),
                "evidence": [],
            },
        )
        if _present(source.get("status")):
            statuses = item.setdefault("source_statuses", [])
            status = {
                "code": source["status"],
                "evidence": _evidence(source, evidence_ref, lookups=False),
            }
            if status not in statuses:
                statuses.append(status)
        uri = _http_uri(source.get("url"))
        if uri and "uri" not in item:
            item["uri"] = uri
        references = _evidence(source, evidence_ref, lookups=False)
        for target in source.get("urls", []):
            if target.get("url") == item.get("uri"):
                references.extend(_evidence(target, evidence_ref, lookups=False))
                break
        for reference in references:
            if reference not in item["evidence"]:
                item["evidence"].append(reference)
    return list(grouped.values())


def relation_items(projection, evidence_ref, resource_url):
    """Keep assertion direction and distinguish source terms from concepts."""
    result = []
    for relation in projection.get("relations", []):
        predicate = relation.get("predicate") or {}
        kind = relation.get("kind")
        concept = _concept(predicate.get("concept"))
        relation_type = {
            "source_relationship": "relationship",
            "entity_relation": "contribution" if concept else "catalogue_link",
        }.get(kind, kind or "relationship")
        item = {
            "type": relation_type,
            "subject": entity_summary(relation.get("from") or {}, resource_url),
            "object": entity_summary(relation.get("to") or {}, resource_url),
            "direction": relation.get("direction", "context"),
            "evidence": _evidence(relation, evidence_ref),
        }
        if concept:
            item["controlled_term"] = concept
        elif kind == "source_relationship":
            item["term_status"] = "unmapped"
            if _present(predicate.get("code")):
                item["source_term"] = {
                    "scheme": "musixplora:relationship-type",
                    "code": predicate["code"],
                }
        elif kind == "entity_relation":
            if _present(predicate.get("code")):
                item["term_status"] = "unmapped"
                item["source_term"] = {"label": predicate["code"]}
            else:
                item["term_status"] = "unspecified"
        elif _present(predicate.get("label")):
            item["label"] = predicate["label"]
        if relation.get("generation") not in ("", None):
            item["source_direction_code"] = relation["generation"]
        role = relation.get("role")
        if _present(role) and role not in (
            (concept or {}).get("label"),
            item.get("source_term", {}).get("label"),
        ):
            item["role"] = role
        result.append(item)
    return result


def _iso_day(value):
    if not isinstance(value, str):
        return None
    if not re.fullmatch(r"(?:[0-9]{8}|[0-9]{4}-[0-9]{2}-[0-9]{2})", value):
        return None
    digits = value.replace("-", "")
    try:
        return date(int(digits[:4]), int(digits[4:6]), int(digits[6:])).isoformat()
    except ValueError:
        return None


def _date_value(value):
    """Recognize explicit calendar precision without interpreting fuzzy prose."""
    text = str(value).strip()
    if re.fullmatch(r"[0-9]{4}", text) and text != "0000":
        return text, "year"
    if re.fullmatch(r"[0-9]{4}-00-00", text) and text[:4] != "0000":
        return text[:4], "year"
    match = re.fullmatch(r"([0-9]{4})-([0-9]{2})(?:-00)?", text)
    if match and match[1] != "0000" and 1 <= int(match[2]) <= 12:
        return f"{match[1]}-{match[2]}", "month"
    exact = _iso_day(text)
    if exact:
        return exact, "day"
    match = re.fullmatch(r"([0-9]{4})\s+([A-Za-zÄÖÜäöü]+)\.?\s+([0-9]{1,2})", text)
    if match:
        month = MONTHS.get(match[2].casefold())
        try:
            if month:
                return date(int(match[1]), month, int(match[3])).isoformat(), "day"
        except ValueError:
            pass
    return None, "unknown"


def _date_statement(attribute, evidence_ref, entity_type):
    field = attribute.get("field")
    values = attribute.get("value")
    if not isinstance(values, dict) or field not in DATE_TYPES:
        return None
    text = values.get(field)
    start, end = _iso_day(values.get(field + "A")), _iso_day(values.get(field + "B"))
    if not _present(text) and not start and not end:
        return None
    kind = DATE_TYPES[field]
    if entity_type != "Person":
        kind = {
            "birth": "creation_or_foundation",
            "death": "closure_or_end",
            "first_mention": "start_in_source",
            "last_mention": "end_in_source",
        }.get(kind, kind)
    item = {
        "type": kind,
        "precision": "unknown",
        "evidence": _evidence(attribute, evidence_ref),
    }
    if _present(text):
        item["source_value"] = text
        value, precision = _date_value(text)
        if value:
            item.update(value=value, precision=precision)
    if start:
        item["earliest"] = start
    if end:
        item["latest"] = end
    qualifier = values.get(field + "M")
    if _present(qualifier):
        item["source_qualifier"] = qualifier
    return item


def _lookup_label(attribute, fields):
    for match in attribute.get("lookup_matches", []):
        values = match.get("data") or {}
        for field in fields:
            if _present(values.get(field)):
                return values[field]
    return None


def _source_record(attribute, evidence_ref):
    """Lift recognized descriptive fields and citations out of retained source records."""
    values = attribute.get("value")
    evidence = _evidence(attribute, evidence_ref)
    if not isinstance(values, dict):
        return []
    source = attribute.get("source") or {}
    table = (
        str(source.get("table", "")).removesuffix(".json").removeprefix("mim_table_")
    )
    result = extra_facts(table, values, evidence)
    title_fields = {
        "baccae_titel": "F21",
        "res_titel": "F21",
        "casae_name": "F11",
        "loci_name": "F32",
        "catalogus_titel": "Titel",
    }
    title = values.get(title_fields.get(table))
    if _present(title):
        role = values.get("Art")
        kind = {
            "Lizenz": "license_statement",
            "Lizenzgeber": "attribution_statement",
            "Mediographische Angaben": "bibliographic_statement",
            "Format": "format_statement",
        }.get(role, "title")
        item = {"type": kind, "value": title, "evidence": evidence}
        if _present(role):
            item["source_role"] = role
        position = values.get(
            "NC", values.get("F21A", values.get("F11A", values.get("F32A")))
        )
        if _present(position):
            item["position"] = position
        if table == "res_titel":
            for key, name in (
                ("F21B", "source_title_code"),
                ("F21D", "source_qualifier"),
            ):
                if _present(values.get(key)):
                    item[name] = values[key]
        result.append(item)
    if _present(values.get("Zustand")):
        result.append(
            {
                "type": "condition_statement",
                "value": values["Zustand"],
                "evidence": evidence,
            }
        )
    if table.endswith("_definition") and _present(values.get("Beschreibung")):
        description = unescape(
            re.sub(
                r"<br\s*/?\s*>", "\n", str(values["Beschreibung"]), flags=re.IGNORECASE
            )
        ).strip()
        if description:
            item = {"type": "description", "value": description, "evidence": evidence}
            if _present(values.get("Quelle")):
                item["source_note"] = values["Quelle"]
            result.append(item)
    if table in ("quelle", "casae_quelle") and isinstance(values.get("F51"), str):
        citation = values["F51"]
        titles = [
            unescape(re.sub(r"<[^>]+>", "", title)).strip()
            for title in re.findall(
                r"<title\b[^>]*>(.*?)</title>", citation, re.IGNORECASE | re.DOTALL
            )
        ]
        urls = [
            uri
            for value in re.findall(
                r"<url\b[^>]*>(.*?)</url>", citation, re.IGNORECASE | re.DOTALL
            )
            if (uri := _http_uri(unescape(value).strip()))
        ]
        if any(titles) or urls:
            item = {"type": "citation", "evidence": evidence}
            if titles := list(dict.fromkeys(filter(None, titles))):
                item["titles"] = titles
            if urls:
                item["urls"] = list(dict.fromkeys(urls))
            result.append(item)
        elif citation and "<" not in citation:
            result.append({"type": "citation", "value": citation, "evidence": evidence})
    return result


def entity_document(entity, projection, evidence_ref, resource_url, version):
    """Build a typed profile; separately paginated assertions use relation_items."""
    result = {
        **entity_summary(entity, resource_url),
        "dataset_version": version,
        "links": {"evidence": resource_url(str(entity.get("id", ""))) + "/evidence"},
    }
    result.pop("url", None)
    sections = {
        key: [] for key in ("names", "dates", "classifications", "places", "facts")
    }
    for attribute in projection.get("attributes", []):
        kind, value = attribute.get("kind"), attribute.get("value")
        evidence = _evidence(attribute, evidence_ref)
        concept = _concept(attribute.get("concept"))
        if kind == "name" and isinstance(value, dict) and _present(value.get("text")):
            component = "name"
            if result["type"] == "Person":
                component = (
                    "family_name" if attribute.get("field") == "F11" else "given_name"
                )
            item = {
                "component": component,
                "value": value["text"],
                "evidence": evidence,
            }
            if _present(value.get("position")):
                item["position"] = value["position"]
            label = (
                concept.get("label")
                if concept
                else _lookup_label(attribute, ("F11X", "F12X", "Bezeichnung"))
            )
            if label:
                item["source_role"] = label
            if concept:
                item["controlled_term"] = concept
            sections["names"].append(item)
        elif kind == "source_date":
            item = _date_statement(attribute, evidence_ref, result["type"])
            if item:
                sections["dates"].append(item)
        elif kind in CLASSIFICATION_TYPES and _present(value):
            classification_type = CLASSIFICATION_TYPES[kind]
            if kind == "source_classification":
                classification_type = {
                    "F22": "nationality",
                    "F23": "confession",
                    "F24": "sex_classification",
                    "Werkform": "object_type",
                    "Medienformat": "media_format",
                    "Erschließungsgrad": "cataloguing_level",
                    "F21C": "language_or_script",
                }.get(attribute.get("field"), classification_type)
            item = {"type": classification_type, "evidence": evidence}
            if isinstance(value, dict):
                item.update(
                    {
                        key: value[key]
                        for key in ("code", "label")
                        if _present(value.get(key))
                    }
                )
                if _present(value.get("source_value")):
                    item["value"] = value["source_value"]
            else:
                item["value"] = value
            if concept:
                item["controlled_term"] = concept
            original = attribute.get("raw") or {}
            if _present(original.get(attribute["field"] + "A")):
                item["position"] = original[attribute["field"] + "A"]
            sections["classifications"].append(item)
        elif kind == "place_statement" and isinstance(value, dict):
            item = {"label": value.get("place_label", ""), "evidence": evidence}
            if _present(attribute.get("label")):
                item["role"] = attribute["label"]
            if concept:
                item["controlled_term"] = concept
            sections["places"].append(item)
        elif kind == "property" and isinstance(value, dict):
            item = {
                "type": "property",
                "label": attribute.get("label", "Property"),
                "evidence": evidence,
            }
            if _present(value.get("value")):
                item["value"] = value["value"]
            if _present(value.get("unit")):
                item["unit"] = value["unit"]
            if _present(value.get("position")):
                item["position"] = value["position"]
            if _present(value.get("event_id")):
                item["event"] = resource_url(str(value["event_id"]))
            if concept:
                item["controlled_term"] = concept
            sections["facts"].append(item)
        elif kind == "external_backlink" and isinstance(value, dict):
            item = {
                "type": "external_reference",
                "label": attribute.get("label", "External reference"),
                "evidence": evidence,
            }
            if uri := _http_uri(value.get("url")):
                item["uri"] = uri
            sections["facts"].append(item)
        elif kind == "event_statement" and isinstance(value, dict):
            item = {"type": "event_statement", "evidence": evidence}
            for source_field, public_field in (
                ("Art", "source_role"),
                ("Ort", "place_label"),
                ("Level", "source_level"),
            ):
                if _present(value.get(source_field)):
                    item[public_field] = value[source_field]
            dates = []
            for field in ("F17", "F18"):
                event_date = _date_statement(
                    {**attribute, "field": field}, evidence_ref, "Event"
                )
                if event_date:
                    dates.append(event_date)
            if dates:
                item["dates"] = dates
            if concept:
                item["controlled_term"] = concept
            sections["facts"].append(item)
        elif kind == "source_record":
            sections["facts"].extend(_source_record(attribute, evidence_ref))
    result.update({name: items for name, items in sections.items() if items})
    result["identifiers"] = identifiers(projection, evidence_ref)
    for items in (result.get("names", []), result.get("classifications", [])):
        items.sort(
            key=lambda x: (
                x.get("type", x.get("component", "")),
                int(x["position"]) if str(x.get("position", "")).isdigit() else 100000,
            )
        )
    return result


def statement_items(document):
    """Flatten the profile sections for independently paginated statements."""
    result = []
    for section, category in (
        ("names", "name"),
        ("dates", "date"),
        ("classifications", "classification"),
        ("places", "place"),
        ("facts", "fact"),
    ):
        result.extend(
            {"category": category, **item} for item in document.get(section, [])
        )
    return result
