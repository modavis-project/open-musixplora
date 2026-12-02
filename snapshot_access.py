"""Web and API access to the separately dated Leipzig place responses."""

from collections import defaultdict
from editions import current, data_cache, data_path, pin_url
import json
from pathlib import Path

from catalogue import (
    FAMILIES, SECTIONS, STATUSES, exact_place_name, folded, has_selection, opened, page_link, part,
    place_name_index, public_id, search_filters, structured_filters,
)
import object_history
import place_visualization
from views import (
    citation_metadata,
    history_notice,
    navigator_panel,
    record_reference,
    citation_panel,
    esc,
    link,
    page,
    pager,
    record_citation,
    record_formats,
    relationship_overview_mount,
    tr,
    word,
)

ROOT = Path(__file__).resolve().parent / "public-data"
API = "/api/v1/place-snapshot"
DOWNLOADS = frozenset(
    ("place-snapshot.json", "place-snapshot.zip", "place-snapshot-manifest.json")
)


@data_cache("public_data")
def snapshot():
    return json.loads(
        (data_path("public_data") / "place-snapshot.json").read_text(encoding="utf-8")
    )


def groups(place):
    return place["role_groups"]


@data_cache("public_data")
def member_index():
    by_id = defaultdict(list)
    references = {}
    for place_id, place in snapshot()["places"].items():
        for group in groups(place):
            for position, member in enumerate(group["members"]):
                ident = member["id"]
                by_id[ident].append((place_id, group, position))
                if member["catalogue_status"] == "unresolved":
                    references.setdefault(ident, member)
    return by_id, references


@data_cache("public_data")
def hierarchy_index():
    """Index occurrences in the supplied lists, keeping their order and context."""
    found = defaultdict(list)
    for ident, place in snapshot()["places"].items():
        for path_number, chain in enumerate(place["hierarchies"], 1):
            for side in ("before", "after"):
                for position, node in enumerate(chain[side], 1):
                    if ident != node["id"]:
                        found[node["id"]].append(
                            {
                                "place_id": ident,
                                "place_label": place["label"],
                                "list": side,
                                "path_number": path_number,
                                "position": position,
                            }
                        )
    return found


def entity_linkage(ident):
    if ident in snapshot()["places"]:
        return "places"
    if ident in member_index()[0] or ident in hierarchy_index():
        return "entities"
    return None


def summary(member):
    ident = member["id"]
    return {
        "id": ident,
        "type": member.get("type") or "Entity",
        "label": member.get("label") or ident,
        "record_status": "snapshot_reference",
        "url": public_id(ident),
    }


def record(cat, ident, version=None):
    try:
        if version == snapshot()["version"]:
            raise KeyError(ident)
        doc = cat.entity(ident)
    except KeyError:
        if version == cat.release:
            raise
        member = member_index()[1].get(ident)
        if member is None:
            raise
        doc = summary(member)
        doc["dataset_version"] = snapshot()["version"]
        doc["links"] = {
            **{k: "/api/v1/entities/" + part(ident) + "/" + k for k in SECTIONS},
            "self": "/api/v1/entities/" + part(ident),
            "html": public_id(ident),
        }
        for kind, items in reference_collections(ident).items():
            doc[kind + "_count"] = len(items)
    section = entity_linkage(ident)
    if section:
        doc["links"]["place_snapshot"] = API + "/" + section + "/" + part(ident)
        doc["place_snapshot_version"] = snapshot()["version"]
    return doc


def place_query(row):
    """Identify a place-bearing assertion by its original wording and source role."""
    if row.get("type") == "event_statement":
        kind, role, wording = "event", "", row.get("place_label")
    elif row.get("category") == "place" or (not row.get("type") and "role" in row and "label" in row):
        kind, role, wording = "place", (row.get("controlled_term") or {}).get("code") or "", row.get("label")
    else:
        return None
    return (kind, role, wording) if isinstance(wording, str) and wording.strip() else None


def link_references(cat, ident, rows, *, relationships=None, place_index=None, place_attestations=None):
    """Add navigational matches from either the server indexes or the same archived inputs."""
    biographic, event_sites = None, None
    linked = []
    for row in rows:
        query = place_query(row)
        if query is None:
            linked.append(row)
            continue
        kind, role, wording = query
        name = exact_place_name(wording)
        labels, names = place_index if place_index is not None else place_name_index(cat.db)
        if kind == "event":
            if event_sites is None:
                event_sites = defaultdict(lambda: defaultdict(list))

                def sites(relations):
                    for relation in relations:
                        target = object_history._related(relation, ident)
                        key = target.get("id")
                        if key in labels and object_history._site(target, relation):
                            event_sites[exact_place_name(target.get("label") or labels[key])][key].extend(
                                relation.get("evidence", ())
                            )

                if relationships is None:
                    with opened(cat.db) as db:
                        sites(object_history._relationships(db, ident))
                else:
                    sites(relationships)
            candidates = event_sites.get(name, {})
            binding = "catalogue_relationship"
        else:
            if biographic is None:
                biographic = defaultdict(lambda: defaultdict(list))
                for item in (attestations(ident) if place_attestations is None else place_attestations):
                    place_id = item["place_id"]
                    if place_id in labels:
                        key = exact_place_name(item["place_label"]), item["role"]["source_code"]
                        biographic[key][place_id].append(item["place_url"])
            candidates = biographic.get((name, role), {})
            binding = "source_attested"
        if len(candidates) == 1:
            place_id, evidence = next(iter(candidates.items()))
        elif not candidates:
            place_id, evidence, binding = names.get(name), (), "exact_name"
        else:
            place_id = None
        if place_id:
            ref = {"id": place_id, "type": "Place", "label": labels[place_id],
                   "url": public_id(place_id), "binding": binding}
            if evidence:
                ref["evidence"] = list(dict.fromkeys(evidence))
            row = {**row, "place": ref}
        linked.append(row)
    return linked


def linked_profile(cat, doc):
    for key in ("places", "facts"):
        if key in doc:
            doc[key] = link_references(cat, doc["id"], doc[key])
    return doc


@data_cache("public_data")
def extra_index(cat):
    references = member_index()[1]
    if cat.release == snapshot()["catalogue_release"]:
        return references
    with opened(cat.db) as db:
        present = set()
        keys = list(references)
        for start in range(0, len(keys), 400):
            batch = keys[start : start + 400]
            present.update(
                row[0]
                for row in db.execute(
                    "select id from entities where id in ("
                    + ",".join("?" for _ in batch)
                    + ")",
                    batch,
                )
            )
    return {k: v for k, v in references.items() if k not in present}


@data_cache("public_data")
def extra_search_entries(cat):
    return [
        (folded(ident), folded(member.get("label", "")), summary(member))
        for ident, member in extra_index(cat).items()
    ]


def advanced_search_options(cat):
    """Return available authority schemes and places from their exact data sources."""
    places = [
        {"id": ident, "label": place.get("label") or ident,
         "roles": [{"code": group["source_code"], "labels": group["labels"]} for group in groups(place)]}
        for ident, place in snapshot()["places"].items()
    ]
    return {
        "statuses": STATUSES,
        "identifier_schemes": cat.identifier_schemes,
        "presence": SECTIONS,
        "places": sorted(places, key=lambda place: (folded(place["label"]), place["id"])),
    }


@data_cache("public_data", size=96)
def _place_members(place_id, role):
    """Return exact original IDs from the requested place role, across both parts."""
    if not place_id:
        return ()
    return tuple(sorted({
        member["id"] for group in snapshot()["places"].get(place_id, {}).get("role_groups", ())
        if not role or group["source_code"] == role
        for member in group["members"]
    }))


def _search_extras(cat, params, *, ignore_type=False, place_ids=()):
    if params.get("release") == cat.release and not params.get("supplement"):
        return [], []
    term = folded(params.get("q", "").strip())
    typ = "" if ignore_type else params.get("type", "")
    field = params.get("field", "")
    status = params.get("status", "")
    required = set(params.get("has", "").split(",")) if params.get("has") else set()
    extras_supported = (
        status in ("", "snapshot_reference")
        and not any(params.get(key) for key in ("concepts", "wording", "sampling", "identifier_scheme"))
        and not structured_filters(params)
        and "identifiers" not in required
        and (not term or field in ("", "name", "identifier"))
    )
    extra = []
    if extras_supported:
        eligible = set(place_ids) if params.get("place") else None
        for identifier, name, item in extra_search_entries(cat):
            if typ and item["type"] != typ or eligible is not None and item["id"] not in eligible:
                continue
            if term and not ((field != "name" and term == identifier) or (field != "identifier" and term in name)):
                continue
            if "statements" in required and not reference_collections(item["id"])["statements"]:
                continue
            extra.append(item)
    authority_ids = []
    if term and field in ("", "identifier") and typ in ("", "Place"):
        for ident, place in snapshot()["places"].items():
            if any(
                not ref["catalogue_match"]
                and term in (folded(ref["value"]), folded(ref.get("uri", "")))
                for ref in place.get("identifiers", ())
            ):
                authority_ids.append(ident)
    return extra, authority_ids


@data_cache("public_data", size=80)
def _search_metrics(cat, normalized, sampling_ids):
    params = dict(normalized)
    place_ids = _place_members(params.get("place"), params.get("place_role"))
    extra, authority_ids = _search_extras(cat, params, ignore_type=True, place_ids=place_ids)
    return cat.search_metrics(params, additional=extra, authority_ids=authority_ids, sampling_ids=sampling_ids,
                              place_ids=place_ids)


def search(cat, params, cursor, limit, *, grouped=False, suggestions=False, metrics=False, sampling_ids=()):
    params = search_filters(params)
    rows, more = _search_page(cat, params, cursor, limit, grouped=grouped, suggestions=suggestions, sampling_ids=sampling_ids)
    if metrics:
        return rows, more, _search_metrics(cat, tuple(sorted(params.items())), tuple(sorted(sampling_ids)))
    return rows, more


def search_people(cat, params, limit, *, sampling_ids=(), record_ids=None):
    """Apply catalogue filters to a specific set of base person records."""
    params = {**params, "type": "Person"}
    if record_ids is None:
        return search(cat, params, 0, limit, grouped=True, sampling_ids=sampling_ids)
    place_ids = _place_members(params.get("place"), params.get("place_role"))
    return cat.search(params, 0, limit, grouped=True, sampling_ids=sampling_ids,
                      place_ids=place_ids, record_ids=record_ids)


def _search_page(cat, params, cursor, limit, *, grouped=False, suggestions=False, sampling_ids=()):
    term = params.get("q", "").strip()
    typ = params.get("type", "")
    sealed = params.get("release") == cat.release and not params.get("supplement")
    browse = not term and not has_selection(params)
    if grouped and browse and not typ:
        # HTML browses by family so a deep page need not sort the entire edition.
        extras_by_type = defaultdict(int)
        if not sealed:
            for _, _, extra in extra_search_entries(cat):
                extras_by_type[extra["type"]] += 1
        page = []
        for family in FAMILIES:
            count = cat.counts.get(family, 0) + extras_by_type[family]
            if cursor >= count:
                cursor -= count
                continue
            batch, _ = _search_page(cat, {**params, "type": family}, cursor, limit + 1 - len(page), grouped=True)
            page.extend(batch)
            if len(page) > limit:
                break
            cursor = 0
        return page[:limit], len(page) > limit

    place_ids = _place_members(params.get("place"), params.get("place_role"))
    if sealed:
        return cat.search(params, cursor, limit, sampling_ids=sampling_ids, place_ids=place_ids,
                          suggestions=suggestions, grouped=grouped)
    if browse and not grouped and not params.get("sort") and typ in ("", "Entity"):
        # The API's original unfiltered sequence keeps the base and supplement separate.
        extras = sorted(
            (item for _, _, item in extra_search_entries(cat) if not typ or item["type"] == typ),
            key=lambda item: item["id"],
        )
        base_total = cat.counts.get("Entity", 0) if typ else sum(cat.counts.values())
        rows, more = cat.search(params, cursor, limit) if cursor < base_total else ([], False)
        start = max(0, cursor - base_total)
        rows.extend(extras[start : start + limit - len(rows)])
        return rows, more or cursor + limit < base_total + len(extras)

    extra, authority_ids = _search_extras(cat, params, place_ids=place_ids)
    return cat.search(
        params, cursor, limit, additional=extra, authority_ids=authority_ids,
        sampling_ids=sampling_ids, place_ids=place_ids, suggestions=suggestions, grouped=grouped,
    )


def suggestions(cat, query, limit=6):
    """Short, person-first record suggestions using names, native and authority IDs."""
    if len(query.get("q", "").strip()) < 2:
        return []
    rows, _ = search(cat, query, 0, limit, suggestions=True)
    return rows


def group_info(group):
    return {k: v for k, v in group.items() if k != "members"}


def member_page(ident, code, params, cursor, limit):
    place = snapshot()["places"][ident]
    group = next((g for g in groups(place) if g["source_code"] == code), None)
    if group is None:
        raise KeyError(code)
    items = group["members"]
    path = API + "/places/" + part(ident) + "/members"
    result = {
        "version": snapshot()["version"],
        "place": ident,
        "group": group_info(group),
        "total": len(items),
        "items": items[cursor : cursor + limit],
    }
    if cursor + limit < len(items):
        result["next"] = page_link(
            path,
            params,
            cursor=cursor + limit,
            limit=limit,
            version=snapshot()["version"],
        )
    return result


def place_doc(ident):
    place = snapshot()["places"][ident]
    path = API + "/places/" + part(ident)
    result = {k: v for k, v in place.items() if k != "role_groups"}
    result["version"] = snapshot()["version"]
    result["role_groups"] = [
        {
            **group_info(g),
            "count": len(g["members"]),
            "members_url": page_link(path + "/members", {"group": g["source_code"]}),
        }
        for g in groups(place)
    ]
    return result


def attestations(ident):
    rows = member_index()[0].get(ident, ())
    places = snapshot()["places"]
    return [
        {
            "place_id": place_id,
            "place_label": places[place_id]["label"],
            "place_url": API + "/places/" + part(place_id),
            "role": group_info(group),
            "member": group["members"][position],
        }
        for place_id, group, position in rows
    ]


def reference_collections(ident):
    member = member_index()[1][ident]
    subject = {
        k: v for k, v in summary(member).items() if k in ("id", "label", "type", "url")
    }
    claims, names, evidence = [], [], {}
    for row in attestations(ident):
        place_id = row["place_id"]
        source = row["place_url"]
        role = row["role"]
        evidence[place_id] = {
            "id": "resultLoci-" + place_id,
            "href": source,
            "collection": "Leipzig place API, 13 July 2026",
        }
        if checksum := snapshot()["places"][place_id].get("payload_sha256"):
            evidence[place_id]["payload_sha256"] = checksum
        term = {
            "scheme": "musixplora:place-role",
            "code": role["source_code"],
            "id": role["concept_id"],
            "labels": role["labels"],
            "label": role["labels"]["de"],
        }
        claims.append(
            {
                "type": "place_role_attestation",
                "subject": subject,
                "object": {
                    "id": place_id,
                    "label": row["place_label"],
                    "type": "Place",
                    "url": public_id(place_id),
                },
                "direction": "outgoing",
                "controlled_term": term,
                "evidence": [source],
            }
        )
        for key in ("label", "source_display_label"):
            val = row["member"].get(key)
            item = {
                "category": "name",
                "type": "recorded_name",
                "value": val,
                "evidence": [source],
            }
            if val and item not in names:
                names.append(item)
    return {
        "relationships": claims,
        "statements": names,
        "evidence": list(evidence.values()),
        "identifiers": [],
    }


def collection(cat, doc, kind, cursor, limit):
    if doc["record_status"] != "snapshot_reference":
        return cat.items(doc["id"], kind, cursor, limit)
    items = reference_collections(doc["id"])[kind]
    return items[cursor : cursor + limit], cursor + limit < len(items)


def index_doc():
    data = snapshot()
    return {
        **{k: v for k, v in data.items() if k != "places"},
        "places": [
            {
                "id": ident,
                "label": place["label"],
                "url": API + "/places/" + part(ident),
            }
            for ident, place in data["places"].items()
        ],
        "downloads": "/downloads/place-snapshot-manifest.json",
    }


def api(parts, params, cursor, limit):
    version = snapshot()["version"]
    if params.get("version", version) != version:
        raise KeyError(params["version"])
    if not parts:
        return index_doc()
    if len(parts) == 2 and parts[0] == "places":
        return place_doc(parts[1])
    if len(parts) == 3 and parts[0] == "places" and parts[2] == "members":
        return member_page(parts[1], params.get("group"), params, cursor, limit)
    if len(parts) == 2 and parts[0] == "entities":
        rows = attestations(parts[1])
        hierarchies = hierarchy_index().get(parts[1], [])
        if not rows and not hierarchies:
            raise KeyError(parts[1])
        return {
            "id": parts[1],
            "version": version,
            "items": rows,
            "hierarchy_occurrences": hierarchies,
        }
    raise KeyError(parts)


def _member_groups_html(lang, ident, role_groups):
    path = "/" + lang + "/place-snapshot/places/" + part(ident) + "/members"
    return '<ul class="rows">' + "".join(
        "<li>"
        + link(page_link(path, {"group": group["source_code"]}), role_label(group, lang))
        + "<small>" + str(group["count"]) + "</small></li>"
        for group in role_groups
    ) + "</ul>"


def place_memberships_html(lang, ident):
    """Show the dated source membership lists on the canonical place page."""
    if ident not in snapshot()["places"]:
        return ""
    role_groups = place_doc(ident)["role_groups"]
    if not role_groups:
        return ""
    title = tr(lang, "Recorded place associations", "Überlieferte Ortsbezüge")
    intro = tr(
        lang,
        "These lists show the associations by role recorded in the Leipzig musiXplora API retrieval of 13 July 2026.",
        "Die Listen zeigen die nach Ortsrollen gegliederten Zuordnungen aus dem Abruf der Leipziger musiXplora-API vom 13. Juli 2026.",
    )
    return (
        '<section aria-labelledby="place-associations"><h2 id="place-associations">'
        + esc(title) + "</h2><p>" + esc(intro) + "</p>"
        + _member_groups_html(lang, ident, role_groups)
        + "<p>"
        + link(
            "/" + lang + "/place-snapshot/places/" + part(ident),
            tr(lang, "Open the source record and place hierarchies", "Quellendatensatz und Ortshierarchien öffnen"),
        )
        + "</p></section>"
    )


def html(lang, parts, params, cursor, limit):
    t = lambda en, de: tr(lang, en, de)
    title = t("Places in the Leipzig API", "Orte in der Leipziger API")
    path = "/place-snapshot" + "".join("/" + part(p) for p in parts)
    base = "/" + lang + "/place-snapshot"
    body = '<p class="crumb">' + link(base, title) + "</p>" if parts else ""
    doc = api(parts, params, cursor, limit)
    visualization_assets = ""
    if not parts:
        edition = current()

        def map_href(identifier):
            url = base + "/places/" + part(identifier)
            return pin_url(url, edition.selector) if edition else url

        chart = place_visualization.render(
            snapshot(), lang,
            lambda ident, role: page_link(
                base + "/places/" + part(ident) + "/members", {"group": role}
            ),
            map_href=map_href,
        )
        if chart:
            visualization_assets = (
                '<link rel="stylesheet" href="/web/place-visualization.css">'
                '<link rel="stylesheet" href="/web/evidence-map.css">'
                '<script type="module" src="/web/evidence-map.mjs"></script>'
                '<script defer src="/web/place-visualization.js"></script>'
            )
        body += (
            "<h1>"
            + title
            + "</h1><p>"
            + t(
                "The responses from the Leipzig musiXplora API were retrieved on 13 July 2026. The place pages show the recorded names, hierarchies and associations.",
                "Die Antworten der Leipziger musiXplora-API wurden am 13. Juli 2026 abgerufen. Die Ortsseiten zeigen die überlieferten Namen, Ortshierarchien und Zuordnungen.",
            )
            + "</p>"
            + chart
            + "<h2>" + t("All places in the retained responses", "Alle Orte im überlieferten Ausschnitt")
            + '</h2><ul class="rows">'
            + "".join(
                "<li>"
                + link(base + "/places/" + part(row["id"]), row["label"])
                + "<small>"
                + esc(row["id"])
                + "</small></li>"
                for row in sorted(doc["places"], key=lambda row: folded(row["label"]))
            )
            + "</ul>"
        )
    elif parts[0] == "entities":
        rows = doc["items"]
        title = (rows[0]["member"].get("label") if rows else None) or parts[1]
        body += (
            "<h1>"
            + esc(title)
            + "</h1><p>"
            + t(
                "Place associations recorded on 13 July 2026.",
                "Am 13. Juli 2026 überlieferte Ortsbezüge.",
            )
            + '</p><ul class="rows">'
        )
        for row in rows:
            body += "<li>" + link(
                base + "/places/" + part(row["place_id"]), row["place_label"]
            )
            body += " · " + esc(role_label(row["role"], lang)) + "</li>"
        body += "</ul>"
        if doc["hierarchy_occurrences"]:
            body += (
                "<h2>"
                + t(
                    "Recorded in these place hierarchies",
                    "In den Ortshierarchien dieser Einträge belegt",
                )
                + "</h2><ul>"
            )
            for row in doc["hierarchy_occurrences"]:
                body += (
                    "<li>"
                    + link(
                        base + "/places/" + part(row["place_id"]), row["place_label"]
                    )
                    + "</li>"
                )
            body += "</ul>"
    elif len(parts) == 2:
        title = doc["label"]
        body += (
            "<h1>"
            + esc(title)
            + "</h1><p>"
            + link(
                "/" + lang + "/id/" + part(parts[1]),
                t("Original catalogue entry", "Eintrag im ursprünglichen Katalog"),
            )
            + " · "
            + t("13 July 2026", "13. Juli 2026")
            + "</p>"
        )
        if parts[1] in hierarchy_index() or parts[1] in member_index()[0]:
            body += (
                "<p>"
                + link(
                    base + "/entities/" + part(parts[1]),
                    t(
                        "Mentions in other place responses",
                        "Nennungen in weiteren Ortsangaben",
                    ),
                )
                + "</p>"
            )
        for chain in doc["hierarchies"]:
            for key, label in (
                ("before", t("Place hierarchy", "Ortshierarchie")),
                ("after", t("Subordinate places", "Untergeordnete Orte")),
            ):
                if chain[key]:
                    body += (
                        "<h2>"
                        + label
                        + "</h2><ol>"
                        + "".join(
                            "<li>" + place_link(lang, node) + "</li>"
                            for node in chain[key]
                        )
                        + "</ol>"
                    )
        if doc["role_groups"]:
            body += (
                "<h2>" + t("Recorded associations by role", "Überlieferte Zuordnungen nach Ortsrolle") + "</h2>"
                + _member_groups_html(lang, parts[1], doc["role_groups"])
            )
        if doc.get("identifiers"):
            body += (
                "<h2>"
                + t("Identifiers in the response", "Kennungen in der API-Antwort")
                + "</h2><ul>"
            )
            for value in doc["identifiers"]:
                entry = (
                    link(value["uri"], value["value"])
                    if value.get("uri", "").startswith(("https://", "http://"))
                    else esc(value["value"])
                )
                body += "<li>" + esc(value["scheme"]) + " · " + entry + "</li>"
            body += "</ul>"
    else:
        title = role_label(doc["group"], lang)
        place = snapshot()["places"][parts[1]]
        body += (
            "<h1>"
            + esc(title)
            + "</h1><p>"
            + link(base + "/places/" + part(parts[1]), place["label"])
            + " · "
            + str(doc["total"])
            + '</p><ul class="rows">'
        )
        for member in doc["items"]:
            body += (
                "<li>"
                + link(
                    "/" + lang + "/id/" + part(member["id"]),
                    member.get("label") or member["id"],
                )
                + "<small>"
                + esc(member["id"])
                + "</small></li>"
            )
        body += "</ul>" + pager(
            lang, "/" + lang + path, params, cursor, limit, bool(doc.get("next"))
        )
    citation_path = page_link(
        path, {"group": params.get("group")} if len(parts) == 3 else {}
    )
    if len(parts) == 3:
        title_for_citation = place["label"] + " · " + title
    else:
        title_for_citation = title
    source = t(
        "Leipzig API retrieval, 13 July 2026",
        "Abruf der Leipziger API vom 13. Juli 2026",
    )
    body += citation_panel(
        lang,
        title_for_citation,
        citation_path,
        t("Cite these place data", "Diese Ortsangaben zitieren"),
        source=source,
    )
    body += (
        "<p>"
        + link(
            "/" + lang + "/citation#evidence",
            t("How to read source references", "Quellennachweise lesen"),
        )
        + "</p>"
    )
    body += (
        "<p>"
        + link(page_link(API + path[len("/place-snapshot") :], params), "JSON")
        + " · "
        + link(
            "/downloads/place-snapshot-manifest.json",
            t("Files and checksums", "Dateien und Prüfsummen"),
        )
        + "</p>"
    )
    return page(
        lang,
        title,
        body,
        path,
        params,
        metadata=citation_metadata(title_for_citation, citation_path, source=source) + visualization_assets,
    )


def role_label(group, lang):
    return (
        group.get("labels", {}).get(lang)
        or group.get("source_label")
        or group["source_code"]
    )


def place_link(lang, node):
    label = " / ".join(node.get("labels") or []) or node["id"]
    return link("/" + lang + "/id/" + part(node["id"]), label)


def reference_html(lang, doc):
    ident = doc["id"]
    path = "/id/" + part(ident)
    t = lambda en, de: tr(lang, en, de)
    body = (
        "<h1>"
        + esc(doc["label"])
        + '</h1><p class="meta">musiXplora '
        + esc(ident)
        + "</p>"
        + record_citation(lang, doc)
        + navigator_panel(lang, doc)
        + history_notice(lang, doc)
        + '<nav class="tabs">'
        + "".join(
            link("/" + lang + path + "/" + section, word(lang, section))
            for section in SECTIONS
        )
        + "</nav>"
        + record_formats(lang, ident, doc.get("archived_representations", ()))
        + "<p>"
        + t(
            "This identifier is attested in the Leipzig API retrieval of 13 July 2026. Its name and place associations survive in that response.",
            "Diese Kennung ist durch den Abruf der Leipziger API vom 13. Juli 2026 belegt. Die Antwort überliefert den Namen und die zugehörigen Ortsbezüge.",
        )
        + "</p>"
        + relationship_overview_mount(lang, ident)
        + "<ul>"
    )
    for row in attestations(ident):
        body += (
            "<li>"
            + link(
                "/" + lang + "/place-snapshot/places/" + part(row["place_id"]),
                row["place_label"],
            )
            + " · "
            + esc(role_label(row["role"], lang))
            + "</li>"
        )
    body += "</ul>"
    return page(
        lang,
        doc["label"],
        body,
        path,
        metadata=citation_metadata(**record_reference(lang, doc)),
    )
