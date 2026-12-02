"""Edition-scoped queries over recorded person names and place wording."""

from bisect import bisect_left
from collections import defaultdict
from fnmatch import translate
from functools import lru_cache
import re
from threading import Lock

from activity_selection import profile_section
from catalogue import decoded, integer, opened, page_link, part
from editions import edition_path, pin_json, pin_html
from person_matching import normalized_name
from views import esc, evidence_links, link, pager, page as document, search_count, tr


FIELDS = {
    "name": ("Recorded name or display label", "Namensform oder Anzeigename"),
    "given_name": ("Given name", "Vorname"),
    "family_name": ("Family name", "Nachname"),
    "place": ("Recorded place wording", "Überlieferte Ortsbezeichnung"),
    "birth_place": ("Place of birth as recorded", "Geburtsort im Datenbestand"),
    "death_place": ("Place of death as recorded", "Sterbeort im Datenbestand"),
    "activity_place": ("Place of activity as recorded", "Wirkungsort im Datenbestand"),
}
OPERATORS = {
    "and": ("AND", "UND"),
    "or": ("OR", "ODER"),
    "not": ("AND NOT", "UND NICHT"),
}
PLACE_ROLES = {
    "1.": "birth_place",
    "9.": "death_place",
    "3.": "activity_place",
    "3.1.": "activity_place",
}
EXAMPLE = {
    "field1": "family_name", "value1": "Silber*",
    "op2": "and", "field2": "given_name", "value2": "Johann*",
    "op3": "and", "field3": "activity_place", "value3": "Straßburg",
}
WEB_PATH = "/search/fields"
API_PATH = "/api/v1/field-search"
FORMAT = "openMusiXplora-field-search/1"
_WILDCARDS = "*%_"
_BUILD_LOCK = Lock()


def clauses(params):
    result = []
    for n in range(1, 4):
        value = params.get(f"value{n}", "").strip()
        if not value:
            continue
        field = params.get(f"field{n}", "")
        op = "and" if n == 1 else params.get(f"op{n}", "and")
        if field not in FIELDS or op not in OPERATORS or (not result and n != 1):
            raise ValueError("Invalid field condition")
        if (len(value) > 120 or any(ord(char) < 32 or ord(char) == 127 for char in value)
                or sum(value.count(mark) for mark in _WILDCARDS) > 4
                or not any(char.isalnum() for char in value)):
            raise ValueError("Use wording with up to four wildcards per field")
        result.append({"line": n, "field": field, "value": value, "operator": op})
    return result


def _pattern(value):
    normalized = normalized_name(value)
    if not any(mark in normalized for mark in _WILDCARDS):
        return normalized, None
    prefix = re.split(r"[\*%_]", normalized, maxsplit=1)[0]
    # Only documented wildcards are active. fnmatch translates consecutive
    # searches into bounded regex segments and treats all other symbols literally.
    literal = {"?": "[?]", "[": "[[]", "%": "*", "_": "?"}
    glob = "".join(literal.get(char, char) for char in normalized)
    return prefix, re.compile(translate(glob)).fullmatch


def _values(db, identifier, profile):
    names = profile_section(db, identifier, profile, "names")
    for name in names:
        value = name.get("value")
        if isinstance(value, str) and value:
            yield "name", value, name
            if name.get("component") in ("given_name", "family_name"):
                yield name["component"], value, name
    label = profile.get("label")
    if label and label != identifier and not any(item.get("value") == label for item in names):
        yield "name", label, {"basis": "catalogue_display_name"}
    for place in profile_section(db, identifier, profile, "places"):
        value = place.get("label")
        if isinstance(value, str) and value:
            yield "place", value, place
            term = place.get("controlled_term") or {}
            role = PLACE_ROLES.get(term.get("code"))
            if term.get("scheme") == "musixplora:place-role" and role:
                yield role, value, place


@lru_cache(maxsize=2)
def _make_index(path):
    by_field = {field: defaultdict(list) for field in FIELDS}
    with opened(path) as db:
        rows = db.execute("select id,profile from entities where type='Person'")
        for identifier, blob in rows:
            for field, value, _ in _values(db, identifier, decoded(blob)):
                by_field[field][normalized_name(value)].append(identifier)
    return by_field, {field: sorted(values) for field, values in by_field.items()}


def _matched(field, prefix, matcher, index):
    lookup, terms = index
    values = lookup[field]
    if matcher is None:
        return set(values.get(prefix, ()))
    options = terms[field]
    ids = set()
    for position in range(bisect_left(options, prefix), len(options)):
        word = options[position]
        if not word.startswith(prefix):
            break
        if matcher(word):
            ids.update(values[word])
    return ids


def _query_params(conditions):
    params = {}
    for cond in conditions:
        n = cond["line"]
        params.update({f"field{n}": cond["field"], f"value{n}": cond["value"]})
        if n > 1:
            params[f"op{n}"] = cond["operator"]
    return params


def result(cat, edition, params):
    conditions = clauses(params)
    cursor = integer(params, "cursor", 0, 0, 10000000)
    limit = integer(params, "limit", 25, 1, 100)
    if edition.base != cat.release:
        raise KeyError("Catalogue component")
    scope = edition.selector
    matched = set()
    patterns = [(cond, *_pattern(cond["value"])) for cond in conditions]
    if patterns:
        with _BUILD_LOCK:
            index = _make_index(cat.db)
        first, prefix, matcher = patterns[0]
        matched = _matched(first["field"], prefix, matcher, index)
        for cond, prefix, matcher in patterns[1:]:
            found = _matched(cond["field"], prefix, matcher, index)
            if cond["operator"] == "or":
                matched.update(found)
            elif cond["operator"] == "not":
                matched.difference_update(found)
            else:
                matched.intersection_update(found)
    items = []
    with opened(cat.db) as db:
        for ident in sorted(matched)[cursor:cursor + limit]:
            label, status, blob = db.execute(
                "select label,status,profile from entities where id=?", (ident,),
            ).fetchone()
            values = tuple(_values(db, ident, decoded(blob)))
            matches = []
            for cond, prefix, matcher in patterns:
                if cond["operator"] == "not":
                    continue
                sources = [
                    {**row, "value": literal}
                    for field, literal, row in values
                    if field == cond["field"] and (matcher(normalized_name(literal)) if matcher else normalized_name(literal) == prefix)
                ]
                if sources:
                    matches.append({"line": cond["line"], "field": cond["field"], "assertions": sources})
            items.append({
                "id": ident, "type": "Person", "label": label, "record_status": status,
                "url": edition_path(scope, "/id/" + part(ident)), "matches": matches,
            })
    next_page = None
    if cursor + limit < len(matched):
        next_page = page_link(edition_path(scope, API_PATH), _query_params(conditions), cursor=cursor + limit, limit=limit)
    return pin_json({
        "format": FORMAT, "edition": edition.id, "edition_number": edition.number,
        "dataset_version": cat.release, "scope": "recorded_person_fields",
        "clauses": conditions, "cursor": cursor, "limit": limit, "total": len(matched),
        "items": items, "next": next_page,
    }, scope)


def _select(name, label, options, value, lang):
    html = "".join(
        f'<option value="{key}"{" selected" if key == value else ""}>{esc(tr(lang, *term))}</option>'
        for key, term in options.items()
    )
    return f'<label>{esc(label)}<select name="{name}">{html}</select></label>'


def _form(lang, path, params):
    t = lambda en, de: tr(lang, en, de)
    fields = []
    for n, default in ((1, "family_name"), (2, "given_name"), (3, "place")):
        field = _select(f"field{n}", t("Field", "Quellfeld"), FIELDS, params.get(f"field{n}", default), lang)
        optional = " required" if n == 1 else ""
        placeholder = (' placeholder="Silber*"' if n == 1 else "")
        label = t("Search pattern", "Suchmuster") if n == 1 else t("Optional pattern", "Optionales Suchmuster")
        value = (f'<label>{label}<input name="value{n}" maxlength="120"'
                 f' value="{esc(params.get(f"value{n}", ""))}"{placeholder}{optional}></label>')
        op = "" if n == 1 else _select(f"op{n}", t("Combine with", "Verknüpfung"), OPERATORS, params.get(f"op{n}", "and"), lang)
        fields.append(f'<div class="field-condition{" field-first" if n == 1 else ""}">{op}{field}{value}</div>')
    return (
        f'<form class="field-query" action="{esc(path)}" method="get">{"".join(fields)}'
        f'<div class="field-actions"><button>{t("Search", "Suchen")}</button>'
        f'{link(page_link(path, EXAMPLE), t("Try the Silbermann example", "Beispiel Silbermann aufrufen"))}</div></form>'
    )


def _results(lang, cat, edition, result, path):
    t = lambda en, de: tr(lang, en, de)
    total = search_count(lang, result["total"])
    heading = t(f"{total} matching person records", f"{total} passende Personeneinträge")
    if not result["items"]:
        return f'<section aria-label="{esc(heading)}"><p class="notice">{t("No matching person records on this page.", "Keine passenden Personeneinträge auf dieser Seite.")}</p></section>'
    rows = []
    for item in result["items"]:
        assertions = []
        for match in item["matches"]:
            field = t(*FIELDS[match["field"]])
            for row in match["assertions"]:
                evidence = [re.sub(r"^/version/[^/]+", "", value) for value in row.get("evidence", ())]
                refs = evidence_links(lang, {"evidence": evidence}, cat.evidence_categories)
                role = " · " + esc(row["source_role"]) if row.get("source_role") else ""
                if row.get("basis") == "catalogue_display_name":
                    role = " · " + t("Catalogue display name", "Anzeigename im Datenbestand")
                assertions.append(f'<li><span>{esc(field)}</span> <bdi>{esc(row["value"])}</bdi>{role}{refs}</li>')
        record_url = edition_path(edition.selector, "/" + lang + "/id/" + part(item["id"]))
        record = link(record_url, item["label"])
        rows.append(f'<li><h3>{record}</h3><p class="meta"><bdi>{esc(item["id"])}</bdi></p>'
                    f'<ul class="field-assertions">{"".join(assertions)}</ul></li>')
    query = _query_params(result["clauses"])
    api = page_link(edition_path(edition.selector, API_PATH), query, cursor=result["cursor"], limit=result["limit"])
    navigation = pager(lang, path, {**query, "limit": result["limit"]}, result["cursor"], result["limit"], result["next"])
    return (f'<section class="field-results"><h2>{esc(heading)}</h2><p>{link(api, t("Results as JSON", "Ergebnisse als JSON"))}</p>'
            f'<ul class="field-items">{"".join(rows)}</ul>{navigation}</section>')


def page(lang, cat, edition, params):
    t = lambda en, de: tr(lang, en, de)
    title = t("Search recorded fields", "Suche in Quellfeldern")
    path = edition_path(edition.selector, "/" + lang + WEB_PATH)
    selection = result(cat, edition, params)
    results = _results(lang, cat, edition, selection, path) if selection["clauses"] else ""
    introduction = t("Combine recorded names and place wording for the same person.",
                     "Kombinieren Sie überlieferte Namensformen und Ortsbezeichnungen eines Personeneintrags.")
    instructions = t("Conditions apply in order. * and % match any number of characters, _ matches one. "
                     "Use up to four wildcards per field. Search ignores letter case.",
                     "Die Bedingungen werden der Reihe nach angewendet. * oder % stehen für eine beliebige "
                     "Anzahl von Zeichen, _ für ein einzelnes Zeichen. Pro Feld sind bis zu vier Platzhalter "
                     "möglich. Groß- und Kleinschreibung sind bei der Suche gleichwertig.")
    content = (
        f'<article class="field-search"><h1>{title}</h1>'
        f'<p>{introduction}</p><p class="meta">{instructions}</p>'
        f'{_form(lang, path, params)}{results}'
        f'<p class="field-back">{link(edition_path(edition.selector, "/" + lang + "/search"), t("Back to catalogue search", "Zur allgemeinen Suche"))}</p></article>'
    )
    return document(lang, title, pin_html(content, edition.selector), WEB_PATH, query=params,
                    metadata='<link rel="stylesheet" href="/web/field-search.css">')
