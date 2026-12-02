"""Loss-preserving display projection for the retained musiXplora source tables.

This module performs no I/O and does not change source rows.  Source table names,
zero-based row positions, exact IDs (including whitespace), and original values
remain available on every projected item.  Labels are source dictionary labels,
not invented identity assertions or automatic translations.

Contract
--------
project_entity(entity, refs, lookup, vocabulary=None) -> dict
  entity: {id, family, title}; lookup(id) -> the same shape or None.
  refs: [{table, row, field? or fields?, data: original row dict}].
  vocabulary: build_vocabulary({table: [original row dict, ...]}) or a callback
      (table, code, field=None) -> dict, list[dict], string, or None.
  Outputs: relations, external_identifiers, attributes.

All relationships retain original orientation.  ``role`` describes the other
endpoint from the selected entity's viewpoint; ``generation`` is always the
original G value.  R, not G, selects synbeziehung.  The table also connects
institutions, objects, resources and events, so it does not imply personhood.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any
from urllib.parse import quote, urlsplit


def table_name(value: Any) -> str:
    return str(value).removesuffix(".json").removeprefix("mim_table_")


# These are documented lookup columns, not guesses based on column prefixes.
VOCABULARY_KEYS = {
    "synbeziehung": ("R",),
    "target": ("Referenz",),
    "verbund": ("Katalog",),
    "synname": ("F11B",),
    "synvorname": ("F12B",),
    "synort": ("C",),
    "synsparte": ("F33", "C"),
    "synberufswd": ("F35", "C"),
    "synberufnmu": ("F36", "C"),
    "synkonfession": ("F23",),
    "syngeschlecht": ("F24",),
    "synproperties": ("Kürzel",),
    "synsprache": ("F320V",),
    "loci_synbezeichnung": ("F32B",),
    "synnation": ("F22",),
    "casae_synbezeichnung": ("F11Y",),
    "synwerkform": ("C", "Gattung"),
    "synmedienformat": ("C", "Medienformat_deutsch"),
    "synerschließung": ("Erschließungsgrad",),
    "synanteil": ("C", "Akteur", "Akteur-w", "Aktion"),
}


def build_vocabulary(tables: Mapping[str, Iterable[Mapping]]) -> dict:
    """Index small source dictionaries once; keep ambiguity and row evidence.

    Accepts bare table names, mim_table_* names or filenames. Do not pass the
    large entity tables here. Missing dictionaries leave original codes visible.
    """
    indexed = {}
    for supplied_name, rows in tables.items():
        name = table_name(supplied_name)
        keys = VOCABULARY_KEYS.get(name)
        if not keys:
            continue
        # Some original dictionaries are exported as a table wrapper.
        if isinstance(rows, Mapping):
            rows = rows.get("data", [])
        records = list(rows)
        columns = {key: {} for key in keys}
        for pos, row in enumerate(records):
            if not isinstance(row, Mapping):
                continue
            for key in keys:
                if row.get(key) is None:
                    continue
                value = str(row[key])
                item = {
                    "data": dict(row),
                    "source": {
                        "table": str(supplied_name),
                        "row": pos,
                        "fields": [key],
                    },
                }
                columns[key].setdefault(value, []).append(item)
        indexed[name] = {"keys": columns, "primary": keys[0]}
    return indexed


def _vocab(vocabulary, table, code, field=None) -> list[dict]:
    if vocabulary is None or code is None:
        return []
    if callable(vocabulary):
        value = vocabulary(table, str(code), field)
        values = value if isinstance(value, list) else [value]
        result = []
        for item in values:
            if isinstance(item, str):
                result.append({"data": {"label": item}})
            elif isinstance(item, Mapping):
                result.append(
                    dict(item)
                    if isinstance(item.get("data"), Mapping)
                    else {"data": dict(item)}
                )
        return result
    block = vocabulary.get(table_name(table), {})
    if isinstance(block, Mapping) and "keys" in block:
        key = field or block.get("primary")
        return list(block["keys"].get(key, {}).get(str(code), []))
    return []


def _first(vocabulary, table, code, field=None) -> dict:
    values = _vocab(vocabulary, table, code, field)
    # Multiple differing rows are kept in lookup_matches; first is a display aid.
    return values[0]["data"] if values else {}


def _concept(matches, scheme, code_field, label_field, *, label=None):
    """Describe one exact source-dictionary term; never mint an ontology URI.

    Codes are meaningful only together with their source-scoped scheme. Authority
    identifiers describe the dictionary concept, not the entity using that term.
    Ambiguous dictionary matches retain their evidence but yield no concept.
    """
    rows = []
    for match in matches:
        row = match["data"]
        if row not in rows:
            rows.append(row)
    if len(rows) != 1 or rows[0].get(code_field) is None:
        return None
    row = rows[0]
    result = {
        "scheme": "musixplora:" + scheme,
        "code": row[code_field],
        "label": label if label is not None else row.get(label_field),
    }
    identifiers = [
        {
            "scheme": "SWD" if field == "SWDW" else field,
            "value": row[field],
            **({"label_form": "feminine"} if field == "SWDW" else {}),
        }
        for field in ("GND", "SWD", "SWDW")
        if row.get(field)
    ]
    if identifiers:
        result["external_identifiers"] = identifiers
    return result


def _contribution_concept(vocabulary, value):
    if value in (None, ""):
        return None, []
    matches, matched_as = [], []
    for field, kind in (
        ("Akteur", "actor"),
        ("Akteur-w", "actor_feminine"),
        ("Aktion", "action"),
    ):
        found = _vocab(vocabulary, "synanteil", value, field)
        if found:
            matches.extend(found)
            matched_as.append(kind)
    concept = _concept(matches, "contribution-role", "C", "Akteur", label=value)
    if concept:
        row = matches[0]["data"]
        concept["matched_as"] = matched_as
        concept["labels"] = {
            "actor": row.get("Akteur"),
            "actor_feminine": row.get("Akteur-w"),
            "action": row.get("Aktion"),
        }
    return concept, matches


def _source(ref, fields=None):
    selected = ref.get("fields", ref.get("field", []))
    if isinstance(selected, str):
        selected = [selected]
    return {
        "table": ref["table"],
        "row": ref["row"],
        "fields": list(fields if fields is not None else selected or []),
    }


def _endpoint(identifier, lookup):
    value = "" if identifier is None else str(identifier)
    found = lookup(value) if value else None
    return {
        "id": value,
        "title": str(found.get("title") or value) if found else value,
        "family": str(found.get("family") or "unknown") if found else "unknown",
        "exists": bool(found),
    }


def _orientation(current_id, left, right):
    if current_id == left == right:
        return "self"
    if current_id == left:
        return "outgoing"
    if current_id == right:
        return "incoming"
    return "context"


def _opposite_generation(value):
    try:
        return str(-int(str(value)))
    except (ValueError, TypeError):
        return None


def _http_url(template, identifier):
    """Expand evidenced templates, without evaluating formatting or fetching."""
    if not isinstance(template, str):
        return None
    encoded = quote(str(identifier), safe="")
    if "{ID}" in template:
        value = template.replace("{ID}", encoded)
    elif "%s" in template:
        value = template.replace("%s", encoded)
    else:
        return None
    if any(c in value for c in ("{", "}", "\r", "\n")):
        return None
    try:
        parts = urlsplit(value)
    except ValueError:
        return None
    return value if parts.scheme.lower() in ("http", "https") and parts.netloc else None


def _external(ref, vocabulary):
    data = ref["data"]
    scheme = str(data.get("Referenz") or "")
    value = data.get("F45")
    catalog = _first(vocabulary, "verbund", scheme)
    urls = []
    for match in _vocab(vocabulary, "target", scheme):
        target = match["data"]
        url = _http_url(target.get("Target"), value) if value is not None else None
        if not url:
            continue
        code = str(target.get("Katalog") or "")
        label = _first(vocabulary, "verbund", code).get("Bezeichnung") or code
        urls.append(
            {
                "url": url,
                "catalog": code,
                "label": label,
                "template": target.get("Target"),
                "sort": target.get("Sort"),
                "source_offline_flag": target.get("Offline"),
                "source": match.get("source"),
                "raw": target,
            }
        )
    # Direct authority URL first, followed by explicitly configured cross-catalog links.
    urls.sort(
        key=lambda item: (
            item["catalog"] != scheme,
            str(item.get("sort") or ""),
            item["catalog"],
            item["url"],
        )
    )
    direct = next((item["url"] for item in urls if item["catalog"] == scheme), None)
    return {
        "scheme": scheme,
        "value": value,
        "label": catalog.get("Bezeichnung") or scheme,
        "url": direct,
        "urls": urls,
        "status": data.get("Status"),
        "source": _source(ref, ["F41", "Referenz", "F45", "Status"]),
        "raw": data,
    }


def project_entity(
    entity: Mapping, refs: Iterable[Mapping], lookup: Callable, vocabulary=None
) -> dict:
    """Return typed navigation and source-preserving display values."""
    current_id = str(entity["id"])
    result = {"relations": [], "external_identifiers": [], "attributes": []}
    seen = set()

    def attribute(
        ref, kind, field, label, value, fields=None, matches=None, concept=None
    ):
        item = {
            "kind": kind,
            "field": field,
            "label": label,
            "value": value,
            "source": _source(ref, fields or [field]),
            "raw": ref["data"],
        }
        if matches:
            item["lookup_matches"] = matches
        if concept:
            item["concept"] = concept
        result["attributes"].append(item)

    def relation(
        ref,
        kind,
        left,
        right,
        code,
        label,
        fields,
        role="",
        generation=None,
        matches=None,
        concept=None,
    ):
        # Empty or malformed endpoints remain in original rows and attributes.
        if left in (None, "") or right in (None, ""):
            return False
        left, right = str(left), str(right)
        item = {
            "kind": kind,
            "from": _endpoint(left, lookup),
            "to": _endpoint(right, lookup),
            "predicate": {"code": code, "label": label},
            "direction": _orientation(current_id, left, right),
            "role": role or "",
            "generation": generation,
            "source": _source(ref, fields),
            "raw": ref["data"],
        }
        if matches:
            item["lookup_matches"] = matches
        if concept:
            item["predicate"]["concept"] = concept
        result["relations"].append(item)
        return True

    for original_ref in refs:
        ref = dict(original_ref)
        data = ref.get("data")
        if not isinstance(data, Mapping):
            continue
        # A row can be indexed under both endpoints. Do not duplicate it in one view.
        marker = (str(ref.get("table")), ref.get("row"))
        if marker in seen:
            continue
        seen.add(marker)
        name = table_name(ref["table"])
        if name == "beziehung":
            code, generation = data.get("R"), data.get("G")
            matches = _vocab(vocabulary, "synbeziehung", code)
            definition = matches[0]["data"] if matches else {}
            viewpoint = (
                str(generation)
                if current_id == str(data.get("F41X"))
                else _opposite_generation(generation)
                if current_id == str(data.get("F41Y"))
                else None
            )
            label = (
                definition.get("Beziehung")
                or definition.get("label")
                or f"Beziehungscode {code}"
            )
            role = definition.get(viewpoint, "") if viewpoint is not None else ""
            if relation(
                ref,
                "source_relationship",
                data.get("F41X"),
                data.get("F41Y"),
                code,
                label,
                ["F41X", "F41Y", "R", "G"],
                role,
                generation,
                matches,
                _concept(matches, "relationship-type", "R", "Beziehung"),
            ):
                continue
        elif name == "relation":
            role = data.get("Art")
            concept, matches = _contribution_concept(vocabulary, role)
            if relation(
                ref,
                "entity_relation",
                data.get("maior"),
                data.get("minor"),
                role,
                role or "Quellenverknüpfung ohne Rollenangabe",
                ["maior", "minor", "Art"],
                role,
                matches=matches,
                concept=concept,
            ):
                continue
        elif name in ("konkordanz", "konkordanzBMLO"):
            result["external_identifiers"].append(_external(ref, vocabulary))
            continue
        elif name == "ybeacon":
            source_url = data.get("URL")
            try:
                parsed = urlsplit(str(source_url or ""))
                url = (
                    source_url
                    if parsed.scheme in ("http", "https") and parsed.netloc
                    else None
                )
            except ValueError:
                url = None
            catalog = _first(vocabulary, "verbund", data.get("Katalog"))
            attribute(
                ref,
                "external_backlink",
                "URL",
                catalog.get("Bezeichnung")
                or data.get("Katalog")
                or "External backlink",
                {
                    "url": url,
                    "source_url": source_url,
                    "catalog": data.get("Katalog"),
                    "source_hit_flag": data.get("Treffer"),
                },
                list(data),
            )
            continue
        elif name == "resolver":
            relation(
                ref,
                "source_redirect",
                data.get("F41"),
                data.get("redirectTarget"),
                "redirectTarget",
                "Weiterleitung im Quellbestand",
                ["F41", "redirectTarget", "cleaned"],
            )
        elif name == "geteilteDaten":
            relation(
                ref,
                "shared_media",
                data.get("maior"),
                data.get("minor"),
                data.get("Typ"),
                "Verknüpfte Mediendaten",
                [key for key in ("maior", "minor", "Typ", "Pfad") if key in data],
            )
        elif name == "properties":
            code = data.get("Property")
            matches = _vocab(vocabulary, "synproperties", code)
            definition = matches[0]["data"] if matches else {}
            label = (
                definition.get("Feldbezeichner")
                or definition.get("Verdiken")
                or code
                or "Property"
            )
            attribute(
                ref,
                "property",
                "Property",
                label,
                {
                    "code": code,
                    "value": data.get("Value"),
                    "unit": data.get("Unit"),
                    "event_id": data.get("EVENTA"),
                    "position": data.get("NC"),
                },
                ["BACCAE", "Property", "Value", "Unit", "EVENTA", "NC"],
                matches,
                _concept(
                    matches, "object-property", "Kürzel", "Feldbezeichner", label=label
                ),
            )
            relation(
                ref,
                "property_event_context",
                data.get("BACCAE"),
                data.get("EVENTA"),
                "EVENTA",
                "Property event context",
                ["BACCAE", "EVENTA", "Property"],
            )
            continue
        elif name == "ort":
            matches = _vocab(vocabulary, "synort", data.get("C"))
            definition = matches[0]["data"] if matches else {}
            attribute(
                ref,
                "place_statement",
                "F32",
                definition.get("F32X") or "Place statement",
                {"place_label": data.get("F32"), "role_code": data.get("C")},
                ["F41", "C", "F32"],
                matches,
                _concept(matches, "place-role", "C", "F32X"),
            )
            # F32 is a label. No ID or coordinate is inferred by matching its name.
            continue
        elif name in ("berufhis", "berufswd", "berufnmu", "sparte"):
            field, kind, title, dictionary = {
                "berufhis": (
                    "F34",
                    "historical_title",
                    "Historical occupation or title",
                    None,
                ),
                "berufswd": (
                    "F35",
                    "music_occupation",
                    "Music occupation",
                    "synberufswd",
                ),
                "berufnmu": (
                    "F36",
                    "other_occupation",
                    "Non-music occupation or status",
                    "synberufnmu",
                ),
                "sparte": ("F33", "sector", "Sector", "synsparte"),
            }[name]
            matches = (
                _vocab(vocabulary, dictionary, data.get(field)) if dictionary else []
            )
            scheme = {
                "berufswd": "music-occupation",
                "berufnmu": "other-occupation",
                "sparte": "sector",
            }.get(name)
            attribute(
                ref,
                kind,
                field,
                title,
                data.get(field),
                [key for key in ("F41", field, field + "A") if key in data],
                matches,
                _concept(matches, scheme, "C", field) if scheme else None,
            )
            continue
        elif name in ("name", "vorname"):
            field = "F11" if name == "name" else "F12"
            matches = _vocab(
                vocabulary,
                "synname" if name == "name" else "synvorname",
                data.get(field + "B"),
            )
            attribute(
                ref,
                "name",
                field,
                "Surname" if name == "name" else "Forename",
                {
                    "text": data.get(field),
                    "position": data.get(field + "A"),
                    "type_code": data.get(field + "B"),
                },
                list(data),
                matches,
                _concept(
                    matches,
                    "surname-type" if name == "name" else "forename-type",
                    field + "B",
                    field + "X",
                ),
            )
            continue
        elif name in ("loci_name", "casae_name"):
            field, type_field, dictionary, label_field, scheme = {
                "loci_name": (
                    "F32",
                    "F32B",
                    "loci_synbezeichnung",
                    "Bezeichnung",
                    "place-name-type",
                ),
                "casae_name": (
                    "F11",
                    "F11Y",
                    "casae_synbezeichnung",
                    "F11X",
                    "organization-name-type",
                ),
            }[name]
            matches = _vocab(vocabulary, dictionary, data.get(type_field))
            attribute(
                ref,
                "name",
                field,
                "Place name" if name == "loci_name" else "Organization name",
                {
                    "text": data.get(field),
                    "position": data.get(field + "A"),
                    "type_code": data.get(type_field),
                },
                list(data),
                matches,
                _concept(matches, scheme, type_field, label_field),
            )
            continue
        elif name == "konfession":
            matches = _vocab(vocabulary, "synkonfession", data.get("F23"))
            definition = matches[0]["data"] if matches else {}
            attribute(
                ref,
                "source_classification",
                "F23",
                "Confession in source",
                {"code": data.get("F23"), "label": definition.get("F23X")},
                list(data),
                matches,
                _concept(matches, "confession", "F23", "F23X"),
            )
            continue
        elif name == "nation":
            matches = _vocab(vocabulary, "synnation", data.get("F22"))
            definition = matches[0]["data"] if matches else {}
            attribute(
                ref,
                "source_classification",
                "F22",
                "Nationality in source",
                {
                    "code": data.get("F22"),
                    "label": definition.get("F22X"),
                    "position": data.get("F22A"),
                },
                list(data),
                matches,
                _concept(matches, "nationality", "F22", "F22X"),
            )
            continue
        elif name == "ereignis":
            concept, matches = _contribution_concept(vocabulary, data.get("Art"))
            attribute(
                ref,
                "event_statement",
                "Art",
                data.get("Art") or "Event statement",
                {
                    key: data.get(key)
                    for key in (
                        "Art",
                        "Level",
                        "Ort",
                        "F17",
                        "F17A",
                        "F17B",
                        "F18",
                        "F18A",
                        "F18B",
                    )
                },
                list(data),
                matches,
                concept,
            )
            continue
        elif name in ("person", "casae_master"):
            if name == "person" and "F24" in data:
                matches = _vocab(vocabulary, "syngeschlecht", data.get("F24"))
                definition = matches[0]["data"] if matches else {}
                attribute(
                    ref,
                    "source_classification",
                    "F24",
                    "Sex classification in source",
                    {"code": data.get("F24"), "label": definition.get("F24X")},
                    ["F41", "F24"],
                    matches,
                    _concept(matches, "sex-classification", "F24", "F24X"),
                )
            for field, label in (
                ("F13", "Birth" if name == "person" else "Creation or foundation"),
                ("F14", "Death" if name == "person" else "Closure or end"),
                ("F17", "First mention" if name == "person" else "Start in source"),
                ("F18", "Last mention" if name == "person" else "End in source"),
            ):
                fields = [
                    key
                    for key in (field, field + "A", field + "B", field + "M")
                    if key in data
                ]
                if any(data.get(key) not in (None, "") for key in fields):
                    attribute(
                        ref,
                        "source_date",
                        field,
                        label,
                        {key: data.get(key) for key in fields},
                        fields,
                    )
            # Keep the whole master as well, including unmapped fields and nulls.

        # Retain the original record too: these assertions interpret only the
        # evidenced source field, not every other field of its master/title row.
        for (
            table,
            field,
            dictionary,
            lookup_field,
            code_field,
            label_field,
            scheme,
            label,
        ) in (
            (
                "baccae_master",
                "Werkform",
                "synwerkform",
                "Gattung",
                "C",
                "Gattung",
                "work-form",
                "Object type in source",
            ),
            (
                "catalogus_master",
                "Medienformat",
                "synmedienformat",
                "Medienformat_deutsch",
                "C",
                "Medienformat_deutsch",
                "media-format",
                "Media format in source",
            ),
            (
                "catalogus_master",
                "Erschließungsgrad",
                "synerschließung",
                "Erschließungsgrad",
                "Erschließungsgrad",
                "Bedeutung",
                "cataloguing-level",
                "Cataloguing level in source",
            ),
            (
                "res_titel",
                "F21C",
                "synsprache",
                "F320V",
                "F320V",
                "Sprache_Schrift",
                "language-script",
                "Title language or script in source",
            ),
        ):
            if name == table and field in data:
                matches = _vocab(vocabulary, dictionary, data.get(field), lookup_field)
                concept = _concept(matches, scheme, code_field, label_field)
                attribute(
                    ref,
                    "source_classification",
                    field,
                    label,
                    {
                        "source_value": data.get(field),
                        "label": concept.get("label") if concept else None,
                    },
                    ["F41", field],
                    matches,
                    concept,
                )

        attribute(ref, "source_record", "data", name, data, list(data))
    return result


# Descriptive alias for callers that prefer a projection-specific function name.
project_semantics = project_entity
