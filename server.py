#!/usr/bin/env python3
"""Read-only catalogue of current and retained data editions."""

import argparse
import hashlib
import json
import mimetypes
import os
import re
import sqlite3
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import BoundedSemaphore
from urllib.parse import parse_qsl, unquote, urlsplit
from catalogue import ORIGIN, SECTIONS, Catalogue, integer, page_link, part, opened, search_filters
import editions
from negotiation import representation
import graph
import graph_board
import graph_distributions
import navigator_links
import archived_members
import geo_cohorts
import cohort_overview
import edition_description
import documentation
import field_search
import guides
import legal_notices
import ontology_profile
import object_history
import event_cohorts
import person_evidence
import person_matching
import record_comparison
import research_selection
import relationship_graph
import selection_coverage
import sound_sampling
import structured_search
import relationship_overview
import scholarship
import resources
import snapshot_access as places
import views
import visualizations
import vocabulary_rdf

WEB = Path(__file__).resolve().parent / "web"
API = "/api/v1/entities"


GRAPH_WORKER = BoundedSemaphore(1)
SELECTION_WORKERS = BoundedSemaphore(2)
GRAPH_FORMATS = {"modon": (".jsonld", "application/ld+json"), "cidoc-crm": (".ttl", "text/turtle")}


def negotiated_graph(accept):
    media = representation(accept, ("text/html", "application/json", "application/ld+json", "text/turtle"))
    if media == "text/turtle":
        return "cidoc-crm"
    if media == "application/ld+json":
        # A plain JSON-LD request continues to select the native representation.
        offers = []
        for raw in accept.split(","):
            parts = [item.strip() for item in raw.split(";")]
            if parts[0].lower() != media:
                continue
            params = dict((k.strip().lower(), v.strip().strip('"')) for k, sep, v in
                          (item.partition("=") for item in parts[1:]) if sep)
            try:
                quality = float(params.get("q", 1))
            except ValueError:
                continue
            if 0 < quality <= 1:
                offers.append((quality, params.get("profile")))
        if offers and max(offers, key=lambda pair: pair[0])[1] == ontology_profile.PROFILE:
            return "modon"
    return None


def graph_path(kind, identifier):
    return "/data/" + kind + "/" + part(identifier) + GRAPH_FORMATS[kind][0]


class ResponseDone(Exception):
    pass


class SelectionBusy(Exception):
    pass


def json_bytes(v):
    return json.dumps(
        v, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode()


def parameters(query):
    fields = parse_qsl(
        query, max_num_fields=48, keep_blank_values=True, errors="strict"
    )
    result = dict(fields)
    if len(result) != len(fields) or any(
        len(v) > 600 or len(k) > 50 for k, v in fields
    ):
        raise ValueError("Invalid parameters")
    if any(result.get(k) == "" for k in ("release", "supplement", "version")):
        raise KeyError("Empty edition selector")
    return {k: v for k, v in result.items() if v}


from functools import lru_cache


@lru_cache(maxsize=1)
def openapi():
    def getter(description, params=None):
        return {
            "get": {
                "summary": description,
                "parameters": params or [],
                "responses": {
                    "200": {"description": "Catalogue response"},
                    "400": {"description": "Invalid parameters"},
                    "404": {"description": "Unknown resource or release"},
                },
            }
        }

    def param(name, loc="query", type_="string"):
        return {
            "name": name,
            "in": loc,
            "required": loc == "path",
            "schema": {"type": type_},
        }

    paging = [
        param("cursor", type_="integer"),
        param("limit", type_="integer"),
        param("release"),
    ]
    search_advanced = [
        *(param(key) for key in ("status", "identifier_scheme", "has", "place", "place_role", "sort", "date_basis", "date_match")),
        *(param(key, type_="integer") for key in ("year_from", "year_to", "keys_min", "keys_max",
                                                 "manuals_min", "manuals_max", "registers_min", "registers_max")),
    ]
    paths = {
        "/api/v1/edition-description": getter("Composite edition, source coverage, responsibilities, reuse and distribution checksums"),
        "/api/v1/ontology-profile/1.0.0": getter("Version 1.0.0 of the MODAVIS and OMARO exchange profile"),
        "/api/v1/ontology-profile": getter("Documented MODAVIS and OMARO exchange profile and validation scope"),
        "/api/v1/annotation-versions/{sha256}.json": getter("Exact bytes of a dated annotation, addressed by SHA-256", [param("sha256", "path")]),
        "/api/v1/annotations/{key}": getter("Dated editorial interpretation with supporting evidence", [param("key", "path")]),
        API + "/{id}/annotations": getter("Editorial interpretations about this original ID", [param("id", "path")]),
        "/api/v1/event-cohorts": getter("Linked event search with date coverage and edition-pinned evidence",
                                       [param("action"), param("actor"), param("role"), param("object_q"), param("year_from", type_="integer"),
                                        param("year_to", type_="integer"), param("date_match"), param("geography"), *paging]),
        "/api/v1/person-matches": getter(
            "Evidence for person candidates by recorded name, exact authority pair or original ID",
            [param("name"), param("scheme"), param("value"), param("id"), *paging],
        ),
        "/api/v1/selection-coverage": getter(
            "Published evidence coverage across the filtered catalogue selection",
            [param("q"), param("type"), param("field"), param("exact"), param("concept"), param("concepts"),
             param("wording"), param("sampling"), param("match"), param("release"), param("supplement"), *search_advanced],
        ),
        "/api/v1/activity-selection": getter(
            "Source-linked activity observations and their documented date coverage",
            [param("occupation"), param("person"), param("place"), param("layer"), param("date_status"),
             param("year_from", type_="integer"), param("year_to", type_="integer"), param("date_match"), param("format")],
        ),
        geo_cohorts.PATH: getter(
            "Compare source-linked geographic roles across selected people or teaching generations",
            [param("q"), param("concepts"), *search_advanced,
             *(param(key) for key in geo_cohorts.FIELDS), param("format")],
        ),
        cohort_overview.API_PATH: getter(
            "Biographical date evidence and classifications in a person selection",
            [param("q"), param("concepts"), param("institution"), param("group"), param("value"),
             param("compare_group"), param("compare_a"), param("compare_b"),
             param("anniversary"), param("anniversary_event"),
             *search_advanced, *paging],
        ),
        "/api/v1/field-search": getter(
            "Boolean search over recorded person name and place fields",
            [*(param(key) for key in ("field1", "value1", "op2", "field2", "value2", "op3", "field3", "value3")),
             *paging],
        ),
        "/api/v1/research-selection/records": getter("Reproducible record selection in CSV, JSON or an export manifest",
                                   [param("q"), param("type"), param("field"), param("exact"), param("concept"), param("concepts"),
                                    param("wording"), param("sampling"), param("match"), param("release"), param("supplement"),
                                    *search_advanced, param("format")]),
        "/api/v1/research-selection/events": getter("Reproducible event selection with sources in CSV, JSON or a manifest",
                                   [param("action"), param("actor"), param("role"), param("object_q"), param("year_from", type_="integer"),
                                    param("year_to", type_="integer"), param("date_match"), param("format")]),
        "/api/v1/graph/records": getter("Labels and types for a JSON array of original identifiers", [param("ids")]),
        "/api/v1/graph/roles": getter("Role previews from up to two endpoint projections", [param("groups")]),
        "/api/v1/graph/board": getter("Bounded direct-neighbor previews for the relationship canvas",
            [param("id"), param("mode"), param("direction"), param("family"), *paging]),
        API + "/{id}/graph-assertions": getter("Evidence-bearing statements from both endpoint views of two original identifiers",
                                               [param("id", "path"), param("other")]),
        API + "/{id}/object-history": getter("Linked event statements and documented participants and places",
                                             [param("id", "path"), param("cursor", type_="integer")]),
        API + "/{id}/sound-sampling": getter("Published note and configuration sampling coverage",
                                             [param("id", "path")]),
        API + "/{id}/relationship-overview": getter("Directly related entries by type, with complete counts and examples", [param("id", "path"), param("release")]),
        API + "/{id}/ontology": getter(
            "Paginated openMusiXplora exchange graph (JSON-LD), using MODAVIS-ON and OMARO",
            [param("id", "path"), *paging],
        ),
        API: getter(
            "Search or browse all original identifiers",
            [
                param("q"),
                param("field"),
                param("exact"),
                param("concept"),
                param("concepts"),
                param("wording"),
                param("sampling"),
                param("match"),
                param("type"),
                param("supplement"),
                *search_advanced,
                *paging,
            ],
        ),
        API + "/{id}": getter(
            "Catalogue record summary", [param("id", "path"), param("release"), {**param("format"), "schema": {"enum": ["json"]}}]
        ),
        API + "/{id}.jsonld": getter(
            "Basic record description using Schema.org in JSON-LD", [param("id", "path")]
        ),
        "/api/v1/release": getter(
            "Selected catalogue edition, components and checksummed distributions"
        ),
        "/api/v1/editions": getter(
            "Published data editions, change notes, package revisions, review history and legacy selectors"
        ),
        "/api/v1/evidence/{id}": getter("Source row reference", [param("id", "path")]),
        "/api/v1/vocab": getter("Controlled vocabulary"),
        "/api/v1/vocab/{scheme}/{key}": getter(
            "Bilingual concept as JSON or SKOS JSON-LD",
            [param("scheme", "path"), param("key", "path"),
             {**param("format"), "schema": {"type": "string", "enum": ["json", "jsonld"]}}]
        ),
    }
    for name in ("records", "events"):
        responses = paths["/api/v1/research-selection/" + name]["get"]["responses"]
        responses["200"]["content"] = {"application/json": {}, "text/csv": {}}
        responses["422"] = {"description": "The selection exceeds the limit. Apply more filters."}
    paths["/api/v1/person-matches"]["get"]["description"] = (
        "Supply name, id, or scheme and value. Names use normalised recorded forms; authority pairs are case-sensitive. "
        "Matches carry supporting assertions for review."
    )
    paths["/api/v1/selection-coverage"]["get"]["description"] = (
        "Uses the catalogue search filters and includes all result pages. Above the coverage limit, "
        "only the size of the selection is returned."
    )
    paths["/api/v1/activity-selection"]["get"]["description"] = (
        "Defaults to the organ builder occupation. Year filters apply to usable bounds of the recorded event start. "
        "CSV and JSON represent the same selection."
    )
    paths["/api/v1/activity-selection"]["get"]["responses"]["422"] = {
        "description": "The activity selection exceeds the limit. Apply more filters."
    }
    for key in ("activity-selection", "selection-coverage"):
        paths["/api/v1/" + key]["get"]["responses"]["503"] = {"description": "The worker is busy. See Retry-After."}
    package = getter("Download a registered package revision for a numbered edition",
                     [param("edition", "path"), param("package", "path"), param("name", "path")])
    package["servers"] = [{"url": ORIGIN}]
    package["get"]["description"] = ("Use the manifest or place_manifest link from edition.package_revisions. "
                                      "A file listed by that manifest is available alongside it.")
    package["get"]["responses"].update({
        "200": {"description": "Complete verified distribution file or its manifest"},
        "206": {"description": "Requested byte range of the distribution file"},
        "416": {"description": "Unsatisfiable byte range"},
    })
    paths["/version/{edition}/packages/{package}/downloads/{name}"] = package
    for name, (suffix, media_type) in GRAPH_FORMATS.items():
        operation = getter("Complete edition-scoped " + name + " graph, including all recorded relationships",
                           [param("id", "path")])
        operation["get"]["responses"]["200"]["content"] = {media_type: {}}
        paths["/data/" + name + "/{id}" + suffix] = operation
    for k in SECTIONS:
        paths[API + "/{id}/" + k] = getter(
            k.capitalize(), [param("id", "path"), *paging]
        )
    paths[navigator_links.API] = getter("Edition-specific Navigator reconciliation supplement and SHA-256 checksum")
    paths[navigator_links.API + "/{file}"] = getter(
        "Download the checksummed JSON crosswalk or one declared gzip lookup shard", [param("file", "path")])
    paths["/api/v1/concordance"] = getter(
        "Sources and version of the external concordance"
    )
    for suffix, description, params in [
        ("", "July 2026 Leipzig place retrieval and its provenance", []),
        (
            "/places/{id}",
            "Place description, hierarchies and membership groups",
            [param("id", "path")],
        ),
        (
            "/places/{id}/members",
            "Recorded members of one place role group",
            [param("id", "path"), param("group"), *paging[:2]],
        ),
        (
            "/entities/{id}",
            "Place attestations for an original member ID",
            [param("id", "path")],
        ),
    ]:
        paths[places.API + suffix] = getter(description, [*params, param("version")])
    responses = {
        places.API: "PlaceSnapshot",
        places.API + "/places/{id}": "PlaceResponse",
        places.API + "/places/{id}/members": "PlaceMembers",
        places.API + "/entities/{id}": "PlaceAttestations",
        API: "Results",
        API + "/{id}": "Record",
        API + "/{id}.jsonld": "LinkedData",
        API + "/{id}/relationships": "Relationships",
        API + "/{id}/identifiers": "Identifiers",
        API + "/{id}/statements": "Statements",
        API + "/{id}/evidence": "Sources",
        "/api/v1/evidence/{id}": "Evidence",
        "/api/v1/release": "Release",
        "/api/v1/editions": "Editions",
        "/api/v1/vocab": "Vocabulary",
        "/api/v1/vocab/{scheme}/{key}": "Concept",
        "/api/v1/concordance": "Concordance",
        "/api/v1/person-matches": "PersonMatches",
        "/api/v1/selection-coverage": "SelectionCoverage",
        "/api/v1/activity-selection": "ActivitySelection",
    }
    responses.update({"/api/v1/ontology-profile/1.0.0": "OntologyProfile", "/api/v1/edition-description": "EditionDescription", "/api/v1/ontology-profile": "OntologyProfile",
                      "/api/v1/annotation-versions/{sha256}.json": "EditorialAnnotation", "/api/v1/annotations/{key}": "EditorialAnnotation", API + "/{id}/annotations": "AnnotationCollection",
                      API + "/{id}/ontology": "ExchangeGraph"})
    for endpoint, name in responses.items():
        kind = "application/ld+json" if name in ("LinkedData", "ExchangeGraph") else "application/json"
        paths[endpoint]["get"]["responses"]["200"]["content"] = {
            kind: {"schema": {"$ref": "#/components/schemas/" + name}}
        }
        if name == "Concept":
            paths[endpoint]["get"]["responses"]["200"]["content"]["application/ld+json"] = {
                "schema": {"$ref": "#/components/schemas/ExchangeGraph"}
            }
        if name == "ActivitySelection":
            paths[endpoint]["get"]["responses"]["200"]["content"]["text/csv"] = {
                "schema": {"type": "string"}
            }
        if endpoint.startswith(API + "/{id}"):
            paths[endpoint]["get"]["responses"]["302"] = {
                "description": "The default was rolled back and this original ID first appeared in a later edition.",
                "headers": {"Location": {"schema": {"type": "string", "format": "uri-reference"}}},
            }
    return {
        "openapi": "3.1.0",
        "components": {"schemas": json.loads((WEB / "api-schemas.json").read_text())},
        "info": {
            "title": "openMusiXplora",
            "version": "1.4.0",
            "description": "Unprefixed requests read the current catalogue. For a citable view, "
            "use the /version/{edition} server with a registered number from GET /api/v1/editions. "
            "Edition-specific entity responses link to the same edition of their evidence and collections.",
        },
        "servers": [
            {"url": ORIGIN},
            {
                "url": ORIGIN + "/version/{edition}",
                "variables": {
                    "edition": {
                        "default": "1",
                        "description": "Registered data edition number or content fingerprint",
                    }
                },
            },
        ],
        "paths": paths,
    }


def citation_target(segments, query):
    """Return the language-neutral resource cited by a successful representation."""
    api = segments[:2] == ["api", "v1"]
    parts = segments[2:] if api else (segments[1:] if segments[:1] in (["en"], ["de"]) else segments)
    if not parts:
        return None
    kind = parts[0]
    if kind in (("entities",) if api else ("id", "mxp", "resolve")) and len(parts) in (2, 3):
        identifier = parts[1].removesuffix(".jsonld") if api and len(parts) == 2 else parts[1]
        return "/id/" + part(identifier)
    if (kind == "vocab" and len(parts) == 3) or (kind == "evidence" and len(parts) == 2):
        return "/" + "/".join(part(piece) for piece in parts)
    if kind == "place-snapshot":
        path = "/" + "/".join(part(piece) for piece in parts)
        return page_link(path, {"group": query["group"]} if len(parts) == 4 and "group" in query else {})
    if parts == (["release"] if api else ["downloads"]):
        return "/downloads"
    return None


class Handler(BaseHTTPRequestHandler):
    server_version = "openMusiXplora"

    def log_request(self, code="-", size="-"):
        # This public read service keeps no routine access log.
        return

    def log_message(self, fmt, *args):
        # Protocol errors may contain the request URL or untrusted input.
        print("HTTP protocol diagnostic", file=sys.stderr)

    def setup(self):
        super().setup()
        self.connection.settimeout(25)

    def edition_links(self, status):
        if not getattr(self, "edition", None):
            return {}
        links = []
        if status in (200, 206, 304):
            links.append('</api/v1/editions>; rel="version-history"')
        if status in (200, 303, 304) and getattr(self, "citation_uri", None):
            links.append('<' + self.citation_uri + '>; rel="cite-as"')
        return {"Link": ", ".join(links)} if links else {}

    def headers_out(self, status, typ, length, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(length))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self'; style-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        )
        self.send_header(
            "X-Dataset-Version",
            getattr(self, "response_version", self.server.catalogue.release),
        )
        edition = getattr(self, "edition", None)
        if edition is not None:
            self.send_header("X-Catalogue-Edition", edition.id)
            if edition.issued:
                self.send_header("X-Catalogue-Edition-Date", edition.issued)
            if status in (200, 206):
                if self.pinned:
                    self.send_header("Content-Location", self.content_location)
        for key, value in self.edition_links(status).items():
            self.send_header(key, value)
        for k, v in (extra or {}).items():
            self.send_header(k, str(v))
        self.end_headers()

    def reply(self, v, status=200, typ="text/html; charset=utf-8", extra=None):
        if (
            isinstance(v, str)
            and typ.startswith("text/html")
            and getattr(self, "pinned", False)
            and getattr(self, "edition", None)
        ):
            main = views.MAIN_OPEN
            if status == 200 and main in v and hasattr(self, "page_language"):
                context = views.edition_context(
                    self.page_language,
                    self.edition,
                    self.logical_path,
                    self.latest_query,
                    is_current=self.is_current_edition,
                )
                v = v.replace(main, main + context, 1)
            v = editions.pin_html(v, self.edition.selector)
        data = v.encode() if isinstance(v, str) else v
        headers = {
            "Cache-Control": "public, max-age=300" if status == 200 else "no-store",
            **(extra or {}),
        }
        if status == 200:
            tag = '"' + hashlib.sha256(data).hexdigest()[:28] + '"'
            headers["ETag"] = tag
            if self.headers.get("If-None-Match") == tag:
                self.send_response(304)
                for k, v in {**headers, **self.edition_links(304)}.items():
                    self.send_header(k, v)
                self.end_headers()
                return
        self.headers_out(status, typ, len(data), headers)
        if self.command != "HEAD":
            self.wfile.write(data)

    def js(self, v, status=200, typ="application/json; charset=utf-8", extra=None, *, pin=True):
        if pin and getattr(self, "pinned", False) and getattr(self, "edition", None):
            v = editions.pin_json(
                v,
                self.edition.selector,
                linked_data=typ.startswith("application/ld+json"),
            )
        self.reply(
            json_bytes(v),
            status,
            typ,
            {"Access-Control-Allow-Origin": "*", **(extra or {})},
        )

    def redirect(self, url, status=302, vary=None):
        if getattr(self, "pinned", False) and getattr(self, "edition", None):
            # Existing resolver clients follow component query pins verbatim. Other
            # negotiated or translated destinations need the full catalogue edition.
            target_pin = parameters(urlsplit(url).query).get("release")
            if self.version_prefix or target_pin not in (
                self.edition.base,
                self.edition.supplement,
            ):
                url = editions.pin_url(url, self.edition.selector)
        self.reply(
            "", status, extra={"Location": url, **({"Vary": vary} if vary else {})}
        )

    def file(self, f, typ=None, attachment=False, *, extra=None):
        if not f.is_file():
            raise KeyError(f.name)
        size = f.stat().st_size
        lo = 0
        hi = size - 1
        status = 200
        headers = {"Accept-Ranges": "bytes", "Cache-Control": "public, max-age=300", **(extra or {})}
        if attachment:
            headers["Content-Disposition"] = 'attachment; filename="' + f.name + '"'
        if rg := self.headers.get("Range"):
            m = re.fullmatch(r"bytes=(\d{0,18})-(\d{0,18})", rg)
            if not m or not any(m.groups()):
                self.headers_out(
                    416, "text/plain", 0, {"Content-Range": f"bytes */{size}"}
                )
                return
            a, b = m.groups()
            if a:
                lo = int(a)
                hi = min(hi, int(b)) if b else hi
            else:
                lo = max(0, size - int(b))
            if lo > hi or lo >= size:
                self.headers_out(
                    416, "text/plain", 0, {"Content-Range": f"bytes */{size}"}
                )
                return
            status = 206
            headers["Content-Range"] = f"bytes {lo}-{hi}/{size}"
        self.headers_out(
            status,
            typ
            or (
                "application/gzip"
                if f.suffix == ".gz"
                else mimetypes.guess_type(f.name)[0]
            )
            or "application/octet-stream",
            hi - lo + 1,
            headers,
        )
        if self.command != "HEAD":
            with f.open("rb") as stream:
                stream.seek(lo)
                remain = hi - lo + 1
                while remain:
                    chunk = stream.read(min(256 * 1024, remain))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remain -= len(chunk)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            self.dispatch()
        except (KeyError, FileNotFoundError):
            self.problem(
                404, "Unknown record or resource", "Eintrag oder Ressource unbekannt"
            )
        except (ValueError, UnicodeError):
            self.problem(400, "Invalid request", "Ungültige Anfrage")
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        except Exception as e:
            print("Request failed:", type(e).__name__, file=sys.stderr)
            self.problem(500, "Request failed", "Anfrage fehlgeschlagen")

    def problem(self, code, en, de):
        logical_path = getattr(self, "logical_path", self.path)
        if logical_path.startswith(("/api/", "/downloads/")):
            self.js({"error": en, "status": code}, code)
            return
        lang = "de" if logical_path.startswith("/de/") else "en"
        title = views.tr(lang, en, de)
        self.reply(views.page(lang, title, "<h1>" + views.esc(title) + "</h1>"), code)

    def language(self):
        prefs = []
        for token in self.headers.get("Accept-Language", "").split(","):
            tag, _, quality = token.strip().partition(";")
            if tag.split("-")[0] not in ("en", "de"):
                continue
            try:
                q = float(quality.removeprefix("q=")) if quality else 1
            except ValueError:
                continue
            if 0 < q <= 1:
                prefs.append((q, tag.split("-")[0]))
        return max(prefs, key=lambda v: v[0])[1] if prefs else "en"

    def dispatch(self):
        self.citation_uri = None
        raw = urlsplit(self.path)
        if len(self.path) > 3000 or re.search(r"%(?![0-9a-fA-F]{2})", raw.path):
            raise ValueError()
        # Decode each segment exactly once. Original identifiers may contain spaces or punctuation.
        seg = [unquote(p, errors="strict") for p in raw.path.rstrip("/").split("/")[1:]]
        if any(
            "/" in p or "\\" in p or len(p) > 250 or any(ord(c) < 32 for c in p)
            for p in seg
        ):
            raise ValueError()
        query = parameters(raw.query)
        registry = getattr(self.server, "editions", None) or editions.standalone(
            self.server.catalogue
        )
        registry = registry.snapshot()
        requested = query.get("release")
        package_owner = None
        # Historical component selectors from a repackaging refer to the same
        # scholarly edition as their normalized catalogue and place versions.
        if registry.managed and requested in registry.aliases:
            owner = registry.resolve(requested)
            for package in owner.package_revisions:
                if requested in (package.get("catalogue"), package.get("place_snapshot")):
                    if query.get("supplement") == package.get("place_snapshot"):
                        query["supplement"] = owner.supplement
                    if requested not in (owner.base, owner.supplement):
                        package_owner = owner
                    requested = owner.base if requested == package.get("catalogue") else owner.supplement
                    query["release"] = requested
                    break
        path_version = None
        if seg[:1] == ["version"]:
            if len(seg) < 2:
                raise KeyError("version")
            path_version = seg[1]
            seg = seg[2:]
            encoded = raw.path.split("/", 3)
            raw = raw._replace(path="/" + encoded[3] if len(encoded) == 4 else "/")
        self.logical_path = raw.path
        self.latest_query = {
            k: v
            for k, v in query.items()
            if k not in ("release", "version", "supplement")
        }
        self.version_prefix = path_version is not None
        self.pinned = bool(path_version or requested)
        if path_version is not None:
            edition = registry.resolve(path_version)
            if package_owner and package_owner.id != edition.id:
                raise KeyError(requested)
            if requested and requested not in (
                edition.selector,
                edition.id,
                edition.base,
                edition.supplement,
            ):
                raise KeyError(requested)
        elif requested:
            edition = package_owner or registry.resolve(requested)
            # Earlier API cursors can identify a combination of two source components.
            if "supplement" in query and query["supplement"] != edition.supplement:
                paired = registry.resolve(query["supplement"])
                if paired.base != requested or paired.supplement != query["supplement"]:
                    raise KeyError(requested)
                edition = paired
        elif "version" in query and seg[:3] == ["api", "v1", "place-snapshot"]:
            edition = registry.resolve(query["version"])
            self.pinned = True
        else:
            edition = registry.active
        if requested in (edition.id, edition.selector):
            del query["release"]
        self.edition = edition
        self.is_current_edition = edition.id == registry.active.id
        self.content_location = editions.edition_path(
            edition.selector, page_link(raw.path, query)
        )
        cat = registry.catalogues[edition.id]
        with editions.selected(edition):
            try:
                return self.route(raw, seg, query, cat, registry)
            except KeyError:
                # A deliberate rollback changes the default, but newer original IDs
                # still resolve to the most recently published edition containing them.
                target = citation_target(seg, query)
                if self.pinned or not registry.managed or not target or not target.startswith("/id/"):
                    raise
                newer = sorted((e for e in registry.editions.values() if e.number > edition.number),
                               key=lambda e: e.number, reverse=True)
                if not newer:
                    raise
                identifier = unquote(target[4:])
                try:
                    places.record(cat, identifier)
                except KeyError:
                    for candidate in newer:
                        with editions.selected(candidate):
                            try:
                                doc = places.record(registry.catalogues[candidate.id], identifier)
                            except KeyError:
                                continue
                            self.edition = candidate
                            self.response_version = doc["dataset_version"]
                            self.citation_uri = editions.citation_url(target)
                            return self.redirect(editions.edition_path(candidate.selector, page_link(raw.path, query)), 302)
                raise

    def graph_distribution(self, seg, query, cat):
        kind = seg[1]
        suffix, media_type = GRAPH_FORMATS[kind]
        if self.edition.number is None or not seg[2].endswith(suffix):
            raise KeyError(seg)
        identifier = seg[2][:-len(suffix)]
        doc = places.record(cat, identifier, query.get("release"))
        self.citation_uri = editions.citation_url("/id/" + part(identifier))
        self.response_version = doc["dataset_version"]
        archived_members.attach(doc, self.edition)
        for representation in doc.get("archived_representations", ()):
            if representation["format"] == kind and representation.get("delivery") == "edition-copy":
                body = archived_members.graph_copy(self.edition, identifier, kind, representation["sha256"])
                return self.reply(body, typ=media_type, extra={"Access-Control-Allow-Origin": "*"})
        vocab = editions.vocabulary_module()
        def entire_collection(section):
            result = []
            while True:
                rows, more = places.collection(cat, doc, section, len(result), 1000)
                result.extend(vocab.enrich(rows))
                if not more:
                    return result

        body = graph_distributions.graph_file(
            kind, vocab.enrich(doc), entire_collection("relationships"), self.edition.number,
            statements=entire_collection("statements"), identifiers=entire_collection("identifiers"),
            editorial_notes=scholarship.notes_for(self.edition.id, identifier))
        return self.reply(body, typ=media_type, extra={"Access-Control-Allow-Origin": "*"})

    def route(self, raw, seg, query, cat, registry):
        path = "/" + "/".join(seg)
        self.response_version = cat.release
        if seg[:1] in (["de"], ["en"]) and len(seg) > 1 and raw.path.endswith("/"):
            target = raw.path.rstrip("/") + ("?" + raw.query if raw.query else "")
            return self.redirect(target, 308)
        if len(seg) == 2 and seg[0] in legal_notices.PATHS:
            lang = seg[0]
            for topic, slug in legal_notices.PATHS[lang].items():
                if seg[1] == slug:
                    other = "de" if lang == "en" else "en"
                    title, body = legal_notices.render(lang, topic)
                    return self.reply(views.page(
                        lang, title, body, "/" + slug,
                        alternate_path="/" + legal_notices.PATHS[other][topic],
                    ), extra={"Content-Language": lang})
        citation_path = citation_target(seg, query)
        if citation_path:
            self.citation_uri = editions.citation_url(citation_path)
        place_route = seg[:2] in (
            ["de", "place-snapshot"],
            ["en", "place-snapshot"],
        ) or seg[:3] == ["api", "v1", "place-snapshot"]
        if (
            "release" in query
            and query["release"] != cat.release
            and not place_route
            and path != "/api/v1/release"
        ):
            expected = query["release"]
            if expected != places.snapshot()["version"]:
                raise KeyError(expected)
            prefixes = (
                ["api", "v1", "entities"],
                ["en", "id"],
                ["de", "id"],
                ["id"],
                ["mxp"],
                ["resolve"],
            )
            tail = next(
                (
                    seg[len(prefix) :]
                    for prefix in prefixes
                    if seg[: len(prefix)] == prefix
                ),
                [],
            )
            if (
                not 1 <= len(tail) <= 2
                or tail[0].removesuffix(".jsonld") not in places.member_index()[1]
            ):
                raise KeyError(expected)
            self.response_version = expected
        if place_route:
            self.response_version = places.snapshot()["version"]
        if (
            "supplement" in query
            and query["supplement"] != places.snapshot()["version"]
        ):
            raise KeyError(query["supplement"])
        if path == "/healthz":
            try:
                with opened(cat.db) as db, opened(cat.index) as search:
                    good = (
                        db.execute(
                            "select value from meta where key='release'"
                        ).fetchone()[0]
                        == search.execute(
                            "select value from version where key='release'"
                        ).fetchone()[0]
                        == cat.release
                    )
                if not good:
                    raise ValueError()
            except (sqlite3.Error, OSError, ValueError, TypeError):
                return self.js({"status": "unavailable"}, 503)
            return self.js({"status": "ok", "release": cat.release})
        if path == "/openapi.json":
            spec = openapi()
            if self.pinned:
                spec = {
                    **spec,
                    "servers": [{"url": ORIGIN + "/version/" + self.edition.selector}],
                }
            else:
                latest, route = spec["servers"]
                route = {
                    **route,
                    "variables": {
                        "edition": {
                            "default": self.edition.selector,
                            "description": "Registered data edition number or content fingerprint",
                        }
                    },
                }
                spec = {**spec, "servers": [latest, route]}
            return self.js(spec)
        if path == "/context.jsonld":
            return self.js({"@context": graph.CONTEXT}, typ="application/ld+json")
        if path == "/robots.txt":
            return self.reply(
                "User-agent: *\nAllow: /\nDisallow: /api/\nSitemap: "
                + ORIGIN
                + "/sitemap.xml\n",
                typ="text/plain",
            )
        if path == "/sitemap.xml":
            with opened(cat.index) as db:
                highest = db.execute("select max(n) from cards").fetchone()[0]
            body = "".join(
                "<sitemap><loc>"
                + ORIGIN
                + "/sitemaps/"
                + str(i)
                + ".xml</loc></sitemap>"
                for i in range((highest + 19999) // 20000)
            )
            body += (
                "<sitemap><loc>"
                + ORIGIN
                + "/sitemaps/place-snapshot.xml</loc></sitemap>"
            )
            return self.reply(
                '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                + body
                + "</sitemapindex>",
                typ="application/xml",
            )
        if path == "/sitemaps/place-snapshot.xml":
            routes = [
                "/place-snapshot",
                *(
                    "/place-snapshot/places/" + part(i)
                    for i in places.snapshot()["places"]
                ),
                *("/id/" + part(i) for i in sorted(places.member_index()[1])),
            ]
            urls = "".join(
                "<url><loc>" + ORIGIN + "/" + lang + route + "</loc></url>"
                for route in routes
                for lang in ("en", "de")
            )
            return self.reply(
                '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                + urls
                + "</urlset>",
                typ="application/xml",
            )
        if len(seg) == 3 and seg[:2] == ["web", "person-evidence"] and seg[2] in person_evidence.ASSETS:
            media_type = "text/javascript; charset=utf-8" if seg[2].endswith(".mjs") else None
            return self.file(WEB / seg[2], typ=media_type)
        if (
            len(seg) == 2
            and seg[0] == "sitemaps"
            and re.fullmatch(r"\d{1,3}\.xml", seg[1])
        ):
            offset = int(seg[1][:-4]) * 20000
            with opened(cat.index) as db:
                ids = [
                    r[0]
                    for r in db.execute(
                        "select id from cards where n>? order by n limit 20000",
                        (offset,),
                    )
                ]
            if not ids:
                raise KeyError(path)
            urls = "".join(
                "<url><loc>" + ORIGIN + "/" + l + "/id/" + part(i) + "</loc></url>"
                for i in ids
                for l in ("en", "de")
            )
            return self.reply(
                '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                + urls
                + "</urlset>",
                typ="application/xml",
            )
        if seg[:1] == ["schema"]:
            fields = {
                "Classification": "A classification assigned by the source catalogue.",
                "Relationship": "A relationship recorded between two archive entities.",
                "subject": "The first recorded endpoint of a catalogue assertion.",
                "object": "The second recorded endpoint of a catalogue assertion.",
                "concept": "A concept in a source-scoped catalogue vocabulary.",
                "recordStatus": "Whether an original record survives or is known from references.",
                "relationshipType": "The kind of association recorded by the catalogue.",
                "sourceRole": "The original role wording.",
                "release": "The catalogue release containing this assertion.",
                "sourceText": "The wording retained from the catalogue.",
                "classificationType": "The field to which a classification belongs.",
                "collection": "A paginated set of related assertions or identifiers.",
                "termStatus": "Whether original terminology was resolved.",
                "classification": "A classification recorded for this catalogue entity.",
                "catalogueHistoryStatus": "The editorial history status of this original identifier.",
                "roleConcept": "The vocabulary concept associated with a participant's recorded role.",
                "roleBearer": "The catalogue entity to which the source assigns this role.",
                "conceptForm": "The vocabulary form matched by the original relationship wording.",
                "conceptWording": "The wording in the source for this form of the relationship concept.",
                "roleConceptForm": "The vocabulary form matched by the original role wording.",
                "roleConceptWording": "The wording in the source for this form of the role concept.",
                "sourceDirectionCode": "The direction code recorded in the source catalogue.",
                "unresolvedSubject": "The recorded subject identifier for which no entity could be resolved.",
                "unresolvedObject": "The recorded object identifier for which no entity could be resolved.",
                "unresolvedRoleBearer": "The recorded role-bearer identifier for which no entity could be resolved.",
                "via": "An intermediate catalogue entity cited in support of an editorial interpretation.",
            }
            if len(seg) > 2 or len(seg) == 2 and seg[1] not in fields:
                raise KeyError(path)
            terms = fields if len(seg) == 1 else {seg[1]: fields[seg[1]]}
            return self.js(
                {
                    "@context": {"rdfs": "http://www.w3.org/2000/01/rdf-schema#"},
                    "@graph": [
                        {
                            "@id": ORIGIN + "/schema/" + k,
                            "rdfs:label": k,
                            "rdfs:comment": {"@value": v, "@language": "en"},
                        }
                        for k, v in terms.items()
                    ],
                },
                typ="application/ld+json",
            )
        if (
            len(seg) == 2
            and seg[0] == "web"
            and seg[1] in (
                "site.css", "landing.css", "ariston-4020101.jpg", "ariston-4020101.webp", "naumburg.jpg", "naumburg.webp",
                "search.js", "citation.js", "visualizations.css",
                "place-visualization.css", "place-visualization.js", "record-chronology.css",
                "record-chronology.mjs", "record-visualization.css", "record-visualization.mjs",
                "relationship-graph.mjs", "relationship-graph.css", "graph-topology.mjs", "graph-export.mjs",
                "object-history.mjs", "object-history.css", "evidence-map.mjs", "evidence-map.css",
                "map-land.mjs", "sound-sampling.mjs", "sound-sampling.css", "sound-comparison.mjs", "sound-comparison.css",
                "event-cohorts.js", "event-cohorts.css", "research-controls.js", "research-controls.css",
                "advanced-search.js", "advanced-search.css", "documentation.css", "data-access.css", "geography.css",
                "selection-coverage.js", "selection-coverage.css", "cohort-overview.css", "cohort-overview.mjs", "field-search.css",
                *guides.PROFILE_ASSETS, *graph_board.ASSETS,
            )
        ):
            media_type = None
            if seg[1] in guides.ORGAN_SAMPLES:
                media_type = "audio/ogg"
            elif seg[1].endswith(".mjs"):
                media_type = "text/javascript; charset=utf-8"
            return self.file(WEB / seg[1], typ=media_type)
        if seg == ["visualizations", relationship_graph.TOPOLOGY]:
            bound = relationship_graph.installed(self.edition.id)
            if bound is None:
                raise KeyError(path)
            return self.file(bound[0], typ="application/gzip")
        if len(seg) == 4 and seg[0] == "packages" and seg[2] == "downloads":
            package_id, name = seg[1], seg[3]
            if not self.version_prefix or not any(p["id"] == package_id for p in self.edition.package_revisions):
                raise KeyError(package_id)
            folder = registry.archives / ".packages" / package_id
            if name in places.DOWNLOADS:
                file = folder / "public-data" / name
            else:
                manifest = json.loads((folder / "downloads" / "manifest.json").read_bytes())
                if name not in {"manifest.json", "SHA256SUMS", *(f["name"] for f in manifest["files"])}:
                    raise KeyError(name)
                file = folder / "downloads" / name
            return self.file(file, attachment=name.endswith((".gz", ".zip")))
        if len(seg) == 2 and seg[0] == "downloads" and seg[1] in places.DOWNLOADS:
            return self.file(
                self.edition.public_data / seg[1], attachment=seg[1].endswith(".zip")
            )
        if len(seg) == 2 and seg[0] == "downloads":
            allowed = {
                "manifest.json",
                "SHA256SUMS",
                *[f["name"] for f in cat.manifest().get("files", [])],
            }
            if seg[1] not in allowed:
                raise KeyError(path)
            return self.file(
                cat.root / "downloads" / seg[1],
                attachment=seg[1] not in ("manifest.json", "README.txt"),
            )
        if len(seg) == 3 and seg[0] == "data" and seg[1] in GRAPH_FORMATS:
            if not GRAPH_WORKER.acquire(blocking=False):
                return self.js({"error": "Graph export in progress. Please retry."}, 503, extra={"Retry-After": "3"})
            try:
                return self.graph_distribution(seg, query, cat)
            finally:
                GRAPH_WORKER.release()
        if seg[:2] == ["api", "v1"]:
            return self.api(seg[2:], query, cat, registry)
        if seg[:1] in (["id"], ["mxp"], ["resolve"]) and len(seg) in (2, 3):
            i = seg[1]
            if len(seg) == 3 and seg[2] in GRAPH_FORMATS and self.edition.number is not None:
                places.record(cat, i, query.get("release"))
                return self.redirect(editions.edition_path(self.edition.selector, graph_path(seg[2], i)), 303)
            if len(seg) == 3 and seg[2] != "json":
                raise KeyError(path)
            resolved = places.record(cat, i, query.get("release"))
            self.response_version = resolved["dataset_version"]
            pin = {"release": query["release"]} if "release" in query else {}
            accept = representation(
                self.headers.get("Accept", ""),
                ("text/html", "application/json", "application/ld+json"),
            )
            if len(seg) == 2 and self.edition.number is not None:
                kind = negotiated_graph(self.headers.get("Accept", ""))
                if kind:
                    return self.redirect(editions.edition_path(self.edition.selector, graph_path(kind, i)), 303, "Accept")
            if len(seg) == 3 or accept in ("application/json", "application/ld+json"):
                if len(seg) == 3 and accept == "application/ld+json":
                    pin["format"] = "json"
                suffix = (
                    ".jsonld"
                    if accept == "application/ld+json" and len(seg) == 2
                    else ""
                )
                return self.redirect(
                    page_link(API + "/" + part(i) + suffix, pin),
                    303,
                    "Accept, Accept-Language",
                )
            return self.redirect(
                page_link("/" + self.language() + "/id/" + part(i), pin),
                303,
                "Accept, Accept-Language",
            )
        if seg[:1] in (["vocab"], ["evidence"], ["place-snapshot"], ["downloads"]) and citation_path:
            if seg[0] == "vocab" and citation_path not in resources.registry():
                raise KeyError(path)
            if seg[0] == "evidence":
                cat.evidence(seg[1])
            if seg[0] == "place-snapshot":
                places.api(seg[1:], query, 0, 1)
            api_path = "/api/v1/release" if seg == ["downloads"] else "/api/v1" + raw.path
            choices = ("text/html", "application/json")
            if seg[0] == "vocab":
                choices += ("application/ld+json",)
            typ = representation(self.headers.get("Accept", ""), choices)
            target = "/" + self.language() + raw.path
            if typ != "text/html":
                target = api_path
                if typ == "application/ld+json":
                    query = {**query, "format": "jsonld"}
            return self.redirect(page_link(target, query), 303, "Accept, Accept-Language")
        if seg[:1] in (["documentation"], ["dokumentation"]):
            lang = self.language() if seg[0] == "documentation" else "de"
            key = documentation.key_for(seg[1]) if len(seg) == 2 else ""
            if len(seg) > 2:
                raise KeyError(path)
            return self.redirect("/" + lang + documentation.path(lang, key), 302, "Accept-Language")
        if not seg or seg[0] not in ("en", "de"):
            if path not in (
                "/",
                "/search",
                "/about",
                "/api",
                "/downloads",
                "/citation",
                "/visualizations",
            ) and seg[:1] not in (["vocab"], ["place-snapshot"], ["evidence"], ["guides"]):
                raise KeyError(path)
            lang = self.language()
            target = raw.path
            if seg[:1] == ["guides"] and len(seg) == 2:
                target = guides.guide_path(lang, guides.guide_key(seg[1]))
            return self.redirect("/" + lang + target + ("?" + raw.query if raw.query else ""), 302, "Accept-Language")
        lang = self.page_language = seg[0]
        parts = seg[1:]
        section = "/" + "/".join(parts)
        cursor = integer(query, "cursor", 0, 0, 10000000)
        limit = integer(query, "limit", 25, 1, 100)
        if not parts:
            body = views.home(lang, cat)
        elif parts == ["search"]:
            coverage = tuple(sound_sampling.coverage(cat, self.edition.id))
            rows, more, summary = places.search(cat, query, cursor, limit, grouped=True, metrics=True, sampling_ids=coverage)
            filters = search_filters(query)
            extras = ""
            if rows:
                extras = research_selection.controls(
                    lang, self.edition, filters, compare=True,
                    within_limit=summary["total"] <= research_selection.RECORD_LIMIT,
                )
            extras += selection_coverage.mount(lang, self.edition, filters, total=summary["total"])
            exploration = []
            if event_cohorts.installed(self.edition.id):
                exploration.append(views.link(
                    editions.edition_path(self.edition.selector, "/" + lang + "/search/events"),
                    views.tr(lang, "Explore documented events", "Dokumentierte Ereignisse erkunden"),
                ))
            exploration.extend(filter(None, (
                geo_cohorts.start_link(lang, self.edition, filters),
                cohort_overview.search_link(lang, self.edition, filters),
            )))
            if filters.get("type") in (None, "Person"):
                exploration.append(views.link(
                    editions.edition_path(self.edition.selector, "/" + lang + "/search/fields"),
                    views.tr(lang, "Search recorded names and places", "Überlieferte Namen und Orte durchsuchen"),
                ))
            if exploration:
                extras += '<ul class="search-exploration">' + "".join(
                    "<li>" + tool + "</li>" for tool in exploration
                ) + "</ul>"
            options = places.advanced_search_options(cat)
            options["structured"] = structured_search.installed(self.edition.id, cat.release) is not None
            view_query = {**filters, **{key: query[key] for key in ("cursor", "limit") if key in query}}
            body = views.search(lang, view_query, rows, cursor, limit, more,
                                summary=summary, extras=extras, advanced=options)
        elif parts == ["search", "fields"]:
            if not SELECTION_WORKERS.acquire(blocking=False):
                return self.problem(503, "Field search is busy. Please retry.", "Die Quellfeldsuche ist ausgelastet.")
            try:
                body = field_search.page(lang, cat, self.edition, query)
            finally:
                SELECTION_WORKERS.release()
        elif parts == ["search", "cohort"]:
            title = cohort_overview.title(lang)
            if not SELECTION_WORKERS.acquire(blocking=False):
                return self.problem(503, "Biographical overview is busy. Please retry.", "Der biografische Überblick ist ausgelastet.")
            try:
                content = cohort_overview.page(
                    lang, cat, self.edition, query, sampling_ids=tuple(sound_sampling.coverage(cat, self.edition.id))
                )
            finally:
                SELECTION_WORKERS.release()
            body = views.page(lang, title, content, section, query=query)
        elif parts == ["search", "geography"]:
            title = geo_cohorts.title(lang)
            if not SELECTION_WORKERS.acquire(blocking=False):
                return self.problem(503, "Geography is busy. Please retry.", "Die Geografierecherche ist ausgelastet.")
            try:
                content = geo_cohorts.page(
                    lang, cat, self.edition, query, sampling_ids=tuple(sound_sampling.coverage(cat, self.edition.id))
                )
            finally:
                SELECTION_WORKERS.release()
            body = views.page(lang, title, content, section, query=query,
                              metadata='<link rel="stylesheet" href="/web/selection-coverage.css">'
                                       '<link rel="stylesheet" href="/web/evidence-map.css">'
                                       '<link rel="stylesheet" href="/web/geography.css">'
                                       '<script type="module" src="/web/evidence-map.mjs"></script>')
        elif parts == ["search", "activity"]:
            title = selection_coverage.activity_title(lang)
            if not SELECTION_WORKERS.acquire(blocking=False):
                message = views.tr(lang, "Activity selection is busy. Please retry.",
                                   "Die Recherche ist ausgelastet. Bitte versuchen Sie es erneut.")
                busy = views.page(lang, title, f'<h1>{title}</h1><p>{message}</p>', section, query=query)
                return self.reply(busy, 503, extra={"Retry-After": "2", "Content-Language": lang})
            try:
                content = selection_coverage.activity_page(lang, cat, self.edition, query)
            finally:
                SELECTION_WORKERS.release()
            body = views.page(lang, title, content, section, query=query)
        elif parts == ["search", "events"]:
            index = event_cohorts.installed(self.edition.id)
            if not index:
                raise KeyError(section)
            path = editions.edition_path(self.edition.selector, "/" + lang + section)
            export_path = editions.edition_path(self.edition.selector, research_selection.page_path(lang, "events"))
            if not SELECTION_WORKERS.acquire(blocking=False):
                return self.problem(503, "Event search is busy. Please retry.", "Die Ereignissuche ist ausgelastet.")
            try:
                event_body = event_cohorts.page(index, cat, self.edition, lang, query, path, export_path=export_path)
            except event_cohorts.ExportLimit:
                return self.problem(422, "Refine the linked object title to at most 2,000 matches.",
                                    "Grenzen Sie die verknüpften Objekttitel auf höchstens 2.000 Treffer ein.")
            finally:
                SELECTION_WORKERS.release()
            assets = ('<link rel="stylesheet" href="/web/event-cohorts.css">'
                      '<script defer src="/web/event-cohorts.js"></script>')
            if query.get("object_q"):
                assets += '<link rel="stylesheet" href="/web/evidence-map.css"><script type="module" src="/web/evidence-map.mjs"></script>'
            body = views.page(lang, views.tr(lang, "Event search", "Ereignissuche"), event_body, section,
                              query=query, metadata=assets)
        elif parts in (["search", "selection"], ["search", "events", "selection"]):
            kind = "events" if len(parts) == 3 else "records"
            try:
                manifest, _, _ = self.research_bundle(kind, query, cat)
            except SelectionBusy:
                return self.reply(views.page(lang, research_selection.title(lang),
                    '<p class="notice">' + views.tr(lang, "Selection export is busy. Please try again in a moment.",
                    "Der Export ist ausgelastet. Bitte versuchen Sie es gleich erneut.") + "</p>", section, query),
                    503, extra={"Retry-After": "2", "Content-Language": lang})
            except research_selection.TooLarge as error:
                message = views.tr(lang, f"Refine the search to export up to {error.limit:,} results.",
                                    ("Grenzen Sie die Suche ein. Je Export sind bis zu "
                                     + format(error.limit, ",").replace(",", ".") + " Ergebnisse möglich."))
                back = editions.edition_path(self.edition.selector, "/" + lang + section.removesuffix("/selection"))
                content = "<h1>" + research_selection.title(lang) + '</h1><p class="notice">' + views.esc(message) + "</p>"
                content += views.link(page_link(back, query), views.tr(lang, "Return to search", "Zurück zur Suche"))
                return self.reply(views.page(lang, research_selection.title(lang), content, section, query=query),
                                  422, extra={"Content-Language": lang})
            body = views.page(lang, research_selection.title(lang), research_selection.overview(lang, kind, manifest),
                              section, query=manifest["filters"],
                              metadata='<link rel="stylesheet" href="/web/research-controls.css">')
        elif parts == ["compare"]:
            keys = record_comparison.identifiers(query)
            records, missing = record_comparison.open_records(cat, self.edition, keys)
            coverage = sound_sampling.coverage(cat, self.edition.id)
            content = record_comparison.page(lang, self.edition, keys, records, missing, cat.evidence_categories, coverage)
            assets = '<link rel="stylesheet" href="/web/research-controls.css"><script defer src="/web/research-controls.js"></script>'
            if "data-sound-compare=" in content:
                assets += '<link rel="stylesheet" href="/web/sound-comparison.css">'
                assets += '<script type="module" src="/web/sound-comparison.mjs"></script>'
            body = views.page(lang, views.tr(lang, "Compare records", "Einträge vergleichen"), content, section,
                              query=dict(zip(record_comparison.KEYS, keys)), metadata=assets)
        elif parts == ["search", "suggestions"]:
            items = []
            for row in places.suggestions(cat, query, limit=6):
                pin = {}
                if query.get("release"):
                    pin["release"] = (
                        query.get("supplement")
                        if row["record_status"] == "snapshot_reference"
                        else query["release"]
                    )
                items.append(
                    {
                        "id": row["id"],
                        "label": row["label"],
                        "type_label": views.word(lang, row["type"]),
                        "href": page_link("/" + lang + "/id/" + part(row["id"]), pin),
                    }
                )
            concepts = resources.vocabulary_suggestions(lang, query, limit=4)
            return self.js({"items": items, "concepts": concepts}, extra={"Content-Language": lang})
        elif parts[0] == "id" and len(parts) in (2, 3):
            doc = editions.vocabulary_module().enrich(
                places.record(cat, parts[1], query.get("release"))
            )
            self.response_version = doc["dataset_version"]
            navigator_links.attach(doc, self.edition.id)
            archived_members.attach(doc, self.edition)
            doc["editorial_notes"] = scholarship.notes_for(self.edition.id, parts[1])
            if len(parts) == 2 and doc["record_status"] == "snapshot_reference":
                body = places.reference_html(lang, doc)
            elif len(parts) == 2:
                rel, _ = cat.items(parts[1], "relationships", 0, 5)
                graphs = relationship_graph.installed(self.edition.id) is not None
                research = ""
                identifier = doc["id"]
                if doc["type"] == "Person" and self.edition.number:
                    research += '<p>' + views.link(
                        person_evidence.address(lang, self.edition.number, a=identifier),
                        person_evidence.title(lang),
                    ) + '</p>'
                if doc["type"] == "Organization":
                    research += '<p>' + views.link(
                        cohort_overview.address(lang, self.edition, {"institution": identifier}),
                        views.tr(lang, "Biographical overview of affiliated people", "Biografischer Überblick der zugehörigen Personen"),
                    ) + '</p>'
                if doc["type"] == "Object" and object_history.has_events(cat, identifier):
                    research += object_history.mount(lang, identifier, self.edition)
                if identifier in sound_sampling.coverage(cat, self.edition.id):
                    scoped = lambda address: views.esc(editions.pin_url(address, self.edition.selector))
                    research += (
                        f'<div data-sound-sampling="{scoped(API + "/" + part(identifier) + "/sound-sampling")}" '
                        f'data-sound-instrument="{views.esc(identifier)}" data-sound-edition="{self.edition.id}" '
                        f'data-sound-record-base="{scoped("/" + lang + "/id/")}" '
                        f'data-sound-evidence-base="{scoped("/" + lang + "/evidence/")}" '
                        f'data-sound-compare-url="{views.esc(record_comparison.href(lang, self.edition, [identifier]))}"></div>'
                    )
                memberships = places.place_memberships_html(lang, identifier) if doc["type"] == "Place" else ""
                body = views.record(lang, places.linked_profile(cat, doc), editions.vocabulary_module().enrich(rel),
                                    cat.evidence_categories, graph_enabled=graphs, research=research,
                                    place_memberships=memberships)
            elif parts[2] in SECTIONS:
                items, more = places.collection(cat, doc, parts[2], cursor, limit)
                if parts[2] == "statements":
                    items = places.link_references(cat, doc["id"], items)
                categories = cat.evidence_categories
                if doc["record_status"] == "snapshot_reference":
                    categories = {places.API + "/places/" + part(key): place["label"]
                                  for key, place in places.snapshot()["places"].items()}
                body = views.section(
                    lang,
                    doc,
                    parts[2],
                    editions.vocabulary_module().enrich(items),
                    query,
                    cursor,
                    limit,
                    more,
                    categories,
                )
            else:
                raise KeyError(path)
        elif parts[0] == "place-snapshot":
            body = places.html(lang, parts[1:], query, cursor, limit)
        elif parts == ["vocab", "results"]:
            body = resources.term_results(lang, query)
        elif parts[0] == "vocab":
            body = resources.term_page(lang, "/" + "/".join(part(value) for value in seg[1:]), query)
        elif parts[:1] in (["documentation"], ["dokumentation"]) and len(parts) <= 2:
            key = documentation.key_for(parts[1]) if len(parts) == 2 else ""
            canonical = documentation.path(lang, key)
            if section != canonical:
                return self.redirect("/" + lang + canonical, 308)
            description = edition_description.describe(cat, self.edition)
            description["coverage"]["base_type_counts"] = dict(cat.counts)
            body = documentation.render(lang, key, description)
        elif parts == ["api"]:
            body = resources.docs(lang, cat)
        elif parts == ["downloads"]:
            body = resources.downloads(lang, cat, registry)
        elif parts == ["person-evidence"]:
            body = person_evidence.render(lang, self.edition.number, self.edition.id)
        elif parts[:1] == ["guides"] and len(parts) <= 2:
            key = guides.guide_key(parts[1] if len(parts) == 2 else "")
            canonical = guides.guide_path(lang, key)
            if section != canonical:
                return self.redirect("/" + lang + canonical + ("?" + raw.query if raw.query else ""), 308)
            other = "en" if lang == "de" else "de"
            metadata = ('<link rel="stylesheet" href="/web/cultures.css">' if key == guides.ESSAY_KEY else "")
            body = views.page(lang, guides.title(lang, key), guides.render(lang, key), canonical,
                              metadata=metadata, alternate_path=guides.guide_path(other, key))
        elif parts == ["visualizations"]:
            content = visualizations.content(
                lang, graph_enabled=relationship_graph.installed(self.edition.id) is not None,
                event_enabled=event_cohorts.installed(self.edition.id) is not None,
                person_url=person_evidence.address(lang, self.edition.number) if self.edition.number else None)
            body = views.page(lang, visualizations.title(lang), content, section,
                metadata='<link rel="stylesheet" href="/web/visualizations.css">')
        elif parts == ["visualizations", "graph"]:
            bound = relationship_graph.installed(self.edition.id)
            selector = self.edition.selector
            descriptor = {**bound[1], "path": editions.edition_path(selector, "/visualizations/" + relationship_graph.TOPOLOGY)} if bound else None
            fields = {key: query[key] for key in ("focus", "target", "links", "family", "direction", "offset") if key in query}
            back = '<p class="crumb">' + views.link("/" + lang + "/visualizations", visualizations.title(lang)) + '</p>'
            body = views.page(lang, relationship_graph.title(lang),
                              back + relationship_graph.content(lang, descriptor, selector=selector),
                              section, query=fields,
                              metadata='<link rel="stylesheet" href="/web/relationship-graph.css">'
                                       '<script type="module" src="/web/relationship-graph.mjs"></script>')
        elif parts == ["visualizations", "graph-board"]:
            bound = relationship_graph.installed(self.edition.id)
            if not bound:
                raise KeyError(path)
            selector = self.edition.selector
            descriptor = {**bound[1], "path": editions.edition_path(selector, "/visualizations/" + relationship_graph.TOPOLOGY)}
            fields = {key: query[key] for key in ("focus", "links", "family", "direction") if key in query}
            body = views.page(lang, graph_board.title(lang), graph_board.content(lang, descriptor, selector, query=fields),
                              section, query=fields, metadata=graph_board.head("/web/"))
        elif parts == ["about"]:
            body = resources.about(lang, cat)
        elif parts == ["citation"]:
            body = resources.citation_guide(lang, cat)
        elif len(parts) == 2 and parts[0] == "evidence":
            body = views.evidence_detail(lang, cat.evidence(parts[1]))
        else:
            raise KeyError(path)
        return self.reply(body, extra={"Content-Language": lang})

    def research_bundle(self, kind, query, cat):
        if not SELECTION_WORKERS.acquire(blocking=False):
            raise SelectionBusy()
        try:
            if kind == "records":
                filters = search_filters(query)
                limit = research_selection.RECORD_LIMIT
                rows, more = places.search(
                    cat, filters, 0, limit + 1, grouped=True,
                    sampling_ids=tuple(sound_sampling.coverage(cat, self.edition.id)),
                )
                if more or len(rows) > limit:
                    raise research_selection.TooLarge(limit)
                items = research_selection.record_items(rows, self.edition)
            elif kind == "events":
                index = event_cohorts.installed(self.edition.id)
                if not index:
                    raise KeyError("Event index")
                filters = event_cohorts.normalize(query)
                try:
                    event_selection = event_cohorts.export(
                        index, cat, self.edition, filters, max_rows=research_selection.EVENT_LIMIT
                    )
                except event_cohorts.ExportLimit as error:
                    raise research_selection.TooLarge(error.limit) from error
                items = event_selection["items"]
            else:
                raise KeyError(kind)
            return research_selection.bundle(self.edition, kind, filters, items)
        finally:
            SELECTION_WORKERS.release()

    def api(self, parts, p, cat, registry):
        cursor = integer(p, "cursor", 0, 0, 10000000)
        if parts == ["graph", "board"]:
            payload = relationship_graph.board(cat, p.get("id", ""), cursor=cursor,
                limit=integer(p, "limit", relationship_graph.BOARD_LIMIT, 1, relationship_graph.BOARD_LIMIT),
                mode=p.get("mode", "catalogue"), direction=p.get("direction", "either"), family=p.get("family", ""))
            return self.js(editions.vocabulary_module().enrich({**payload, "edition": self.edition.id}))
        limit = integer(p, "limit", 25, 1, 100)
        if parts == ["person-matches"]:
            return self.js(person_matching.lookup(cat, self.edition, p), pin=False)
        if parts == ["field-search"]:
            if not SELECTION_WORKERS.acquire(blocking=False):
                return self.js({"error": "Field search is busy. Please retry."}, 503, extra={"Retry-After": "2"})
            try:
                return self.js(field_search.result(cat, self.edition, p), pin=False)
            finally:
                SELECTION_WORKERS.release()
        if parts == ["cohort-overview"]:
            if not SELECTION_WORKERS.acquire(blocking=False):
                return self.js({"error": "Biographical overview is busy. Please retry."}, 503, extra={"Retry-After": "2"})
            try:
                result = cohort_overview.result(
                    cat, self.edition, p, sampling_ids=tuple(sound_sampling.coverage(cat, self.edition.id))
                )
                return self.js(result, pin=False)
            finally:
                SELECTION_WORKERS.release()
        if parts == ["geography"]:
            form = p.get("format", "json")
            if form not in ("json", "csv"):
                raise ValueError("Expected JSON or CSV")
            if not SELECTION_WORKERS.acquire(blocking=False):
                return self.js({"error": "Geography is busy. Please retry."}, 503, extra={"Retry-After": "2"})
            try:
                try:
                    result = geo_cohorts.result(
                        cat, self.edition, p, sampling_ids=tuple(sound_sampling.coverage(cat, self.edition.id))
                    )
                except research_selection.TooLarge as error:
                    return self.js({"error": str(error), "limit": error.limit}, 422)
                if form == "csv":
                    return self.reply(geo_cohorts.csv_file(result), typ="text/csv; charset=utf-8", extra={
                        "Access-Control-Allow-Origin": "*",
                        "Content-Disposition": f'attachment; filename="openMusiXplora-geography-v{self.edition.selector}.csv"',
                    })
                return self.js(result, pin=False)
            finally:
                SELECTION_WORKERS.release()
        if parts == ["selection-coverage"]:
            if not SELECTION_WORKERS.acquire(blocking=False):
                return self.js({"error": "Selection coverage is busy. Please retry."}, 503, extra={"Retry-After": "2"})
            try:
                coverage = selection_coverage.catalogue(
                    cat, self.edition, p, sampling_ids=tuple(sound_sampling.coverage(cat, self.edition.id)),
                )
                return self.js(coverage, pin=False)
            finally:
                SELECTION_WORKERS.release()
        if parts == ["activity-selection"]:
            form = p.get("format", "json")
            if form not in ("json", "csv"):
                raise ValueError("Expected JSON or CSV")
            if not SELECTION_WORKERS.acquire(blocking=False):
                return self.js({"error": "Activity selection is busy. Please retry."}, 503, extra={"Retry-After": "2"})
            try:
                try:
                    result = selection_coverage.activity_result(cat, self.edition, p)
                except research_selection.TooLarge as error:
                    return self.js({"error": str(error), "limit": error.limit}, 422)
                if form == "csv":
                    return self.reply(selection_coverage.activity_csv(result), typ="text/csv; charset=utf-8", extra={
                        "Access-Control-Allow-Origin": "*",
                        "Content-Disposition": f'attachment; filename="openMusiXplora-activity-v{self.edition.selector}.csv"',
                    })
                return self.js(result, pin=False)
            finally:
                SELECTION_WORKERS.release()
        if parts == ["event-cohorts"]:
            index = event_cohorts.installed(self.edition.id)
            if not index:
                raise KeyError("Event index")
            geography = p.get("geography", "")
            if geography not in ("", "0", "1"):
                raise ValueError("Set geography to 1 to include event places")
            if not SELECTION_WORKERS.acquire(blocking=False):
                return self.js({"error": "Event search is busy. Please retry."}, 503, extra={"Retry-After": "2"})
            try:
                return self.js(event_cohorts.result(index, cat, self.edition, p, geography=geography == "1"), pin=False)
            except event_cohorts.ExportLimit as error:
                return self.js({"error": "Refine the linked object title.", "limit": error.limit}, 422)
            finally:
                SELECTION_WORKERS.release()
        if len(parts) == 2 and parts[0] == "research-selection":
            kind = parts[1]
            fmt = p.get("format", "json")
            if fmt not in research_selection.FORMATS:
                raise ValueError("Expected CSV, JSON or manifest")
            try:
                manifest, items, csv_file = self.research_bundle(kind, p, cat)
            except research_selection.TooLarge as error:
                return self.js({"error": str(error), "limit": error.limit}, 422)
            except SelectionBusy:
                return self.js({"error": "Selection export is busy. Please retry."}, 503, extra={"Retry-After": "2"})
            headers = {"Link": '<' + manifest["links"]["manifest"] + '>; rel="describedby"'}
            if fmt == "csv":
                headers["Content-Disposition"] = f'attachment; filename="openMusiXplora-{kind}-v{self.edition.selector}.csv"'
                headers["Access-Control-Allow-Origin"] = "*"
                return self.reply(csv_file, typ="text/csv; charset=utf-8", extra=headers)
            data = manifest if fmt == "manifest" else {"manifest": manifest, "items": items}
            return self.js(data, extra=headers, pin=False)
        if parts[:1] == ["place-snapshot"]:
            result = places.api(parts[1:], p, cursor, limit)
            if result.get("next"):
                result["next"] = editions.pin_url(result["next"], self.edition.selector)
            return self.js(
                result, extra={"X-Supplement-Version": places.snapshot()["version"]}
            )
        if parts[:1] == ["navigator-links"]:
            info = navigator_links.installed(self.edition.id)
            if not info:
                raise KeyError("No Navigator supplement for this edition")
            if len(parts) == 1:
                return self.js({**info, "downloads": editions.citation_url(navigator_links.API + "/" + info["file"])})
            if len(parts) == 2 and parts[1] == info["file"]:
                return self.file(navigator_links.folder(self.edition.id) / info["file"],
                                 "application/json; charset=utf-8", attachment=True,
                                 extra={"Access-Control-Allow-Origin": "*", "Cache-Control": "public, max-age=31536000, immutable"})
            if len(parts) == 2 and (bucket := re.fullmatch(r"([0-9a-f]{2})\.json\.gz", parts[1])) and bucket[1] in info["shards"]:
                return self.file(navigator_links.folder(self.edition.id) / parts[1], "application/gzip",
                                 extra={"Access-Control-Allow-Origin": "*"})
            raise KeyError("Unknown Navigator supplement")
        if parts == ["concordance"]:
            c = cat.concordance
            return self.js(
                {
                    "version": c.get("version"),
                    "sources": c.get("sources", {}),
                    "linked_original_ids": len(c["records"]),
                    "downloads": "/downloads/manifest.json",
                }
            )
        if parts == ["editions"]:
            return self.js(
                {
                    "current": registry.active.id,
                    "editions": [
                        e.descriptor()
                        for e in sorted(
                            registry.editions.values(),
                            key=lambda e: e.number or 0,
                            reverse=True,
                        )
                    ],
                    "component_aliases": registry.aliases,
                    "publication_model": "explicit" if registry.managed else "standalone",
                    "reviews": registry.reviews,
                }
            )
        if parts == ["edition-description"]:
            return self.js(edition_description.describe(cat, self.edition))
        if parts in (["ontology-profile"], ["ontology-profile", "1.0.0"]):
            return self.js(ontology_profile.descriptor())
        if len(parts) == 2 and parts[0] == "annotation-versions" and parts[1].endswith(".json"):
            raw = scholarship.annotation_bytes(self.edition.id, parts[1][:-5])
            return self.reply(raw, typ="application/json; charset=utf-8", extra={
                "Access-Control-Allow-Origin": "*", "Cache-Control": "public, max-age=31536000, immutable"})
        if len(parts) == 2 and parts[0] == "annotations":
            note = scholarship.annotation(self.edition.id, parts[1])
            frozen = editions.citation_url("/api/v1/" + scholarship.frozen_path(note))
            return self.js(note, extra={"Link": '<' + frozen + '>; rel="alternate"; type="application/json"'})
        if parts == ["release"]:
            description = edition_description.describe(cat, self.edition)
            distributions = description["distributions"]
            return self.js(
                {
                    "system": "openMusiXplora",
                    "edition_description": editions.citation_url("/api/v1/edition-description"),
                    "edition": self.edition.descriptor(),
                    "editions": "/api/v1/editions",
                    "distributions": distributions,
                    "release": cat.release,
                    "counts": cat.counts,
                    "record_status": cat.statuses,
                    "source_snapshot": cat.meta.get("source_snapshot"),
                    "downloads": "/downloads/manifest.json",
                    "api": "/openapi.json",
                    "vocabulary": "/api/v1/vocab",
                    "citation_base": editions.citation_url("/id/"),
                    "concordance": "/api/v1/concordance",
                    "place_snapshot": places.API,
                }
            )
        if parts[:1] == ["evidence"] and len(parts) == 2:
            return self.js(cat.evidence(parts[1]))
        if parts[:1] == ["vocab"]:
            if len(parts) == 1:
                return self.js(
                    {
                        "dataset_version": cat.release,
                        "items": list(resources.registry().values()),
                    }
                )
            term = resources.registry().get("/" + "/".join(part(value) for value in parts))
            if not term:
                raise KeyError(parts)
            fmt = p.get("format")
            if fmt not in (None, "json", "jsonld"):
                raise ValueError("Vocabulary format must be json or jsonld")
            headers = {"Vary": "Accept"}
            media = representation(self.headers.get("Accept", ""), ("application/json", "application/ld+json"))
            if fmt == "jsonld" or (fmt is None and media == "application/ld+json"):
                result = vocabulary_rdf.concept_graph(term, self.edition.selector)
                return self.js(result, typ="application/ld+json", extra=headers, pin=False)
            return self.js({"dataset_version": cat.release, **term}, extra=headers)
        if parts == ["graph", "records"]:
            return self.js({"items": relationship_graph.labels(cat, p.get("ids", "[]")), "edition": self.edition.id})
        if parts == ["graph", "roles"]:
            payload = {**relationship_graph.roles(cat, p.get("groups", "[]")), "edition": self.edition.id}
            return self.js(editions.vocabulary_module().enrich(payload))
        if parts[:1] != ["entities"] or len(parts) > 3:
            raise KeyError(parts)
        if len(parts) == 3 and parts[2] == "graph-assertions":
            other = p.get("other", "")
            if not other or len(other) > 250 or parts[1] == other:
                raise ValueError("Supply a distinct comparison identifier")
            payload = relationship_graph.assertions(cat, parts[1], other)
            for item in payload["items"]:
                item["basis"] = scholarship.assertion_basis(item)
                if mirror := item.get("other_projection"):
                    mirror["basis"] = scholarship.assertion_basis(mirror)
            return self.js({**editions.vocabulary_module().enrich(payload), "edition": self.edition.id})
        if len(parts) == 3 and parts[2] == "object-history":
            return self.js(object_history.payload(cat, parts[1], cursor))
        if len(parts) == 3 and parts[2] == "sound-sampling":
            return self.js(sound_sampling.from_catalogue(cat, parts[1], self.edition.id))
        if len(parts) == 3 and parts[2] == "relationship-overview":
            identifier = parts[1]
            doc = places.record(cat, identifier, p.get("release"))
            self.response_version = doc["dataset_version"]
            if doc["record_status"] == "snapshot_reference":
                rows = places.reference_collections(identifier)["relationships"]
                result = relationship_overview.summarize(rows, identifier)
            else:
                result = relationship_overview.archive_overview(cat, identifier)
            terms = editions.vocabulary_module()
            return self.js({**terms.enrich(result), "dataset_version": self.response_version})
        if len(parts) == 3 and parts[2] in ("ontology", "annotations"):
            identifier, kind = parts[1:]
            doc = places.record(cat, identifier, p.get("release"))
            notes = scholarship.notes_for(self.edition.id, identifier)
            if kind == "annotations":
                return self.js({"original_id": identifier, "edition": self.edition.selector, "items": notes})
            if self.edition.number is None:
                raise KeyError("The exchange profile requires a numbered edition")
            terms = editions.vocabulary_module()
            rows, more = places.collection(cat, doc, "relationships", cursor, limit)
            next_url = None
            if more:
                next_url = editions.citation_url(page_link(API + "/" + part(identifier) + "/ontology", p, cursor=cursor + limit, limit=limit))
            result = ontology_profile.record_graph(terms.enrich(doc), terms.enrich(rows), self.edition.selector,
                                                   next_url=next_url, editorial_notes=notes,
                                                   page_url=editions.citation_url(page_link(API + "/" + part(identifier) + "/ontology", p)))
            return self.js(result, typ="application/ld+json", pin=False)
        if len(parts) == 1:
            rows, more, summary = places.search(
                cat, p, cursor, limit, metrics=True,
                sampling_ids=tuple(sound_sampling.coverage(cat, self.edition.id)),
            )
            url = API
        elif len(parts) == 2:
            i = parts[1]
            ld = i.endswith(".jsonld")
            if ld:
                i = i[:-7]
            d = editions.vocabulary_module().enrich(
                places.record(cat, i, p.get("release"))
            )
            self.response_version = d["dataset_version"]
            navigator_links.attach(d, self.edition.id)
            archived_members.attach(d, self.edition)
            if (
                ld
                or (p.get("format") != "json" and representation(
                    self.headers.get("Accept", ""),
                    ("application/json", "application/ld+json"),
                ) == "application/ld+json")
            ):
                if d["record_status"] == "snapshot_reference":
                    node = {
                        "@id": d["url"],
                        "@type": "schema:" + graph.TYPES.get(d["type"], d["type"]),
                        "identifier": i,
                        "name": d["label"],
                        "recordStatus": d["record_status"],
                        "release": editions.citation_url("/api/v1/release"),
                        "source": {"@id": ORIGIN + d["links"]["place_snapshot"]},
                        "collection": [ORIGIN + d["links"][name] for name in SECTIONS],
                    }
                else:
                    node = graph.profile_node(d)
                    if "place_snapshot" in d["links"]:
                        node["http://www.w3.org/2000/01/rdf-schema#seeAlso"] = {
                            "@id": ORIGIN + d["links"]["place_snapshot"]
                        }
                navigator_links.add_jsonld(node, d)
                node["schema:mainEntityOfPage"] = {
                    "@id": editions.citation_url("/id/" + part(i))
                }
                return self.js(
                    {"@context": ORIGIN + "/context.jsonld", **node},
                    typ="application/ld+json",
                    extra={"Vary": "Accept"},
                )
            if self.edition.number is not None:
                for kind in GRAPH_FORMATS:
                    d["links"][kind] = editions.citation_url(graph_path(kind, i))
                d["links"]["ontology"] = editions.citation_url(API + "/" + part(i) + "/ontology")
                if self.edition.number == 1 and i == "4013925":
                    d["links"]["listening_samples"] = editions.citation_url("/web/kinoorgel-recordings.json")
            if scholarship.notes_for(self.edition.id, i):
                d["links"]["editorial_annotations"] = editions.citation_url(API + "/" + part(i) + "/annotations")
            d["catalogue_edition"] = self.edition.id
            d["links"]["citation"] = editions.citation_url("/id/" + part(i))
            return self.js(places.linked_profile(cat, d), extra={"Vary": "Accept"})
        else:
            i, kind = parts[1:]
            doc = places.record(cat, i, p.get("release"))
            self.response_version = doc["dataset_version"]
            rows, more = places.collection(cat, doc, kind, cursor, limit)
            url = API + "/" + part(i) + "/" + kind
            if kind == "statements":
                rows = places.link_references(cat, i, rows)
            rows = editions.vocabulary_module().enrich(rows)
            if kind in ("relationships", "statements"):
                rows = [{**row, "basis": scholarship.assertion_basis(row)} for row in rows]
        data = {"items": rows, "dataset_version": self.response_version}
        if len(parts) == 1:
            data["total"] = summary["total"]
            data["facets"] = summary
        combined = len(parts) == 1 and ("release" not in p or "supplement" in p)
        if combined:
            data["supplement_version"] = places.snapshot()["version"]
        if more:
            data["next"] = page_link(
                url,
                p,
                cursor=cursor + limit,
                limit=limit,
                release=self.response_version,
                **({"supplement": places.snapshot()["version"]} if combined else {}),
            )
            data["next"] = editions.pin_url(data["next"], self.edition.selector)
        return self.js(data)

    def do_POST(self):
        self.reply("", 405, extra={"Allow": "GET, HEAD"})


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", default=5487, type=int)
    p.add_argument("--release", type=Path, required=True)
    p.add_argument("--archives", type=Path, default=os.environ.get("OPENMXP_ARCHIVES"))
    p.add_argument("--preview", action="store_true", help="Inspect the staged release on loopback before publishing")
    a = p.parse_args()
    if a.preview and a.host not in ("localhost", "127.0.0.1"):
        p.error("--preview requires a loopback listener")
    cat = Catalogue(a.release)
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    srv.catalogue = cat
    srv.editions = (editions.LiveRegistry(cat, a.archives) if a.archives and not a.preview
                    else editions.Registry(cat))
    if os.getenv("OPENMXP_REQUIRE_EDITION_ONE") == "1":
        registry = srv.editions.snapshot()
        selected = registry.resolve("1")
        supplement = navigator_links.installed(selected.id)
        if (selected.id != navigator_links.EDITION or not supplement
                or supplement["sha256"] != navigator_links.RELEASE_SHA256):
            p.error("The numbered Edition 1 server requires its verified Navigator supplement")
    print("openMusiXplora", cat.release, a.host, a.port, flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
