"""Catalogue, ontology and distribution commands."""

import argparse
import json
import re
import sys
from pathlib import Path

from .archives import EDITION_1_RECORD
from .client import Client, LIVE, LOCAL, part, download

ENTITIES = "/api/v1/entities"
EDITIONS = "/api/v1/editions"
TYPES = ("Person", "Place", "Organization", "Object", "Event", "Resource", "Sound", "Entity")
SECTIONS = ("relationships", "statements", "identifiers", "evidence")
RESEARCH = {
    "events": "/api/v1/event-cohorts",
    "people": "/api/v1/person-matches",
    "fields": "/api/v1/field-search",
    "coverage": "/api/v1/selection-coverage",
    "activity": "/api/v1/activity-selection",
    "geography": "/api/v1/geography",
    "cohort": "/api/v1/cohort-overview",
    "export-records": "/api/v1/research-selection/records",
    "export-events": "/api/v1/research-selection/events",
    "labels": "/api/v1/graph/records",
}
RECORD_EXTRAS = ("object-history", "annotations", "sound-sampling", "relationship-overview")


def bounded_integer(minimum, maximum):
    def validate(text):
        try:
            value = int(text)
        except ValueError as exc:
            raise argparse.ArgumentTypeError(f"Use an integer between {minimum} and {maximum}.") from exc
        if not minimum <= value <= maximum:
            raise argparse.ArgumentTypeError(f"Use an integer between {minimum} and {maximum}.")
        return value
    return validate


def parameters(pairs):
    result = {}
    for pair in pairs:
        name, equals, value = pair.partition("=")
        if not equals or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,48}", name) or name in result:
            raise ValueError("Use distinct query parameters of the form KEY=VALUE.")
        if name.lower() in {"access_token", "api_key", "apikey", "token", "authorization", "password", "secret"}:
            raise ValueError("Credentials belong in their authentication environment, not in query parameters.")
        result[name] = value
    return result


def emit(value, output=None):
    raw = value if isinstance(value, bytes) else (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if output is None or output == "-":
        sys.stdout.flush()
        if hasattr(sys.stdout, "buffer"):
            sys.stdout.buffer.write(raw)
        else:
            sys.stdout.write(raw.decode("utf-8"))
    else:
        write_exclusive(output, raw)


def write_exclusive(output, raw):
    path = Path(output)
    with path.open("xb") as file:
        try:
            file.write(raw)
        except BaseException:
            file.close()
            path.unlink()
            raise


def status(args, client):
    health = client.json(client.path("/healthz"))
    editions = Client(client.origin, timeout=client.timeout).json(EDITIONS)
    emit({"origin": client.origin, "health": health, "current": editions.get("current"),
          "selection": client.fingerprint, "editions": [
              {**{k: row.get(k) for k in ("number", "id", "issued")},
               **{k: row[k] for k in ("source_data_cutoff", "expected_frequency") if k in row}} for row in editions.get("editions", [])
          ]})
    return 0 if health.get("status") == "ok" else 1


def endpoints(args, client):
    emit({
        "live": LIVE,
        "local_preview": LOCAL,
        "selected_origin": client.origin,
        "api": LIVE + "/openapi.json",
        "documentation": LIVE + "/en/documentation",
        "data_editions": LIVE + EDITIONS,
        "distribution_manifest": LIVE + "/downloads/manifest.json",
        "static_preview": "http://127.0.0.1:5522/open-musixplora-portable/",
        "prepared_w3id_namespace": "https://w3id.org/musixplora/",
        "reserved_zenodo_record": {"id": int(EDITION_1_RECORD), "doi": "10.5281/zenodo." + EDITION_1_RECORD},
        "authentication": {"catalogue": "public", "zenodo_draft": "ZENODO_API_KEY with --draft", "vps": "SSH alias modavis"},
    })


def catalogue_document(args, client):
    if args.endpoint == EDITIONS:
        client = Client(client.origin, timeout=client.timeout)
    emit(client.json(client.path(args.endpoint)), args.output)


def search(args, client):
    filters = parameters(args.param)
    filters.update({"limit": args.limit})
    if args.query is not None:
        filters["q"] = args.query
    if args.type:
        filters["type"] = args.type
    payload = client.pages(client.path(ENTITIES, filters), args.pages)
    if args.json or args.output or not sys.stdout.isatty():
        return emit(payload, args.output)
    for row in payload["items"]:
        label = "".join(c if c.isprintable() else " " for c in row.get("label", ""))
        print(f"{row.get('type', ''):<13} {row.get('id', ''):<10} {label}")
    print(f"{len(payload['items'])} shown" + (f" of {payload['total']}" if "total" in payload else ""))
    if payload.get("next"):
        print("More results are available. Increase --pages or refine the query.")


def record(args, client):
    key = part(args.id)
    path = ENTITIES + "/" + key
    if args.cursor and args.section != "object-history":
        raise ValueError("--cursor applies to the object-history section.")
    if args.format != "json" and (args.section or args.complete):
        raise ValueError("Record sections and complete profiles use JSON.")
    if args.format in ("modon", "cidoc-crm"):
        if client.edition is None:
            client.json(client.path("/api/v1/release"))
            if client.fingerprint is None:
                raise ValueError("Choose a numbered edition for a graph file.")
        suffix, media = (".jsonld", "application/ld+json") if args.format == "modon" else (".ttl", "text/turtle")
        endpoint = f"/data/{args.format}/{key}{suffix}"
        return emit(client.read(client.path(endpoint), media), args.output)
    if args.format == "html":
        return emit(client.read(client.path(f"/{args.lang}/id/{key}"), "text/html"), args.output)
    if args.format == "jsonld":
        return emit(client.read(client.path(path + ".jsonld"), "application/ld+json"), args.output)
    if args.section:
        endpoint = path + "/" + args.section
        if args.section in SECTIONS:
            payload = client.pages(client.path(endpoint, {"limit": args.limit}), args.pages)
        else:
            payload = client.json(client.path(endpoint, {"cursor": args.cursor} if args.cursor else None))
        return emit(payload, args.output)
    profile = client.json(client.path(path))
    if not args.complete:
        return emit(profile, args.output)
    collections = {key: client.pages(client.path(path + "/" + key, {"limit": args.limit}), args.pages)
                   for key in SECTIONS}
    emit({"profile": profile, "sections": collections, "complete": all(
        not value.get("next") for value in collections.values()
    ), "edition": client.fingerprint}, args.output)


def evidence(args, client):
    emit(client.json(client.path("/api/v1/evidence/" + part(args.id))), args.output)


def graph_assertions(args, client):
    path = f"{ENTITIES}/{part(args.id)}/graph-assertions"
    emit(client.json(client.path(path, {"other": args.other})), args.output)


def vocabulary(args, client):
    if bool(args.scheme) != bool(args.code):
        raise ValueError("Supply both a vocabulary scheme and a code, or neither.")
    endpoint = "/api/v1/vocab"
    if args.scheme:
        endpoint += "/" + part(args.scheme) + "/" + part(args.code)
    elif args.format != "json":
        raise ValueError("Choose one concept for a SKOS/SKOS-XL graph.")
    if args.format == "jsonld":
        return emit(client.read(client.path(endpoint, {"format": "jsonld"}), "application/ld+json"), args.output)
    emit(client.json(client.path(endpoint)), args.output)


def places(args, client):
    endpoint = "/api/v1/place-snapshot"
    query = None
    if args.id:
        endpoint += ("/entities/" if args.entity else "/places/") + part(args.id)
    if args.role:
        if not args.id or args.entity:
            raise ValueError("Choose a place identifier to list members of a role.")
        endpoint += "/members"
        query = {"group": args.role, "limit": args.limit}
    if args.entity and not args.id:
        raise ValueError("Choose an entity identifier to list attestations.")
    payload = client.pages(client.path(endpoint, query), args.pages) if query else client.json(client.path(endpoint))
    emit(payload, args.output)


def query(args, client):
    filters = parameters(args.param)
    path = client.path(RESEARCH[args.endpoint], filters)
    if filters.get("format") == "csv":
        if args.pages != 1:
            raise ValueError("CSV exports use one response.")
        return emit(client.read(path, "text/csv"), args.output)
    emit(client.pages(path, args.pages), args.output)


def distributions(args, client):
    manifest = client.json(client.path("/downloads/manifest.json"))
    items = {item["name"]: item for item in manifest["files"]}
    if args.name is None:
        return emit({"edition": client.fingerprint, "files": manifest["files"]})
    if args.name not in items:
        raise ValueError("The file is absent from this edition’s download manifest. Run download to list available files.")
    entry = items[args.name]
    path = client.path("/downloads/" + part(args.name))
    if not args.output:
        return emit({**entry, "url": client.target(path), "edition": client.fingerprint})
    if args.output == "-":
        raise ValueError("Choose a new file path for a checksum-verified download.")
    emit(download(client, path, args.output, entry["bytes"], entry["sha256"]))


def output_flag(parser):
    parser.add_argument("-o", "--output", metavar="PATH", help="write to a new file; use - for stdout")


def paging(parser, limit=50, pages=1):
    parser.add_argument("--limit", type=bounded_integer(1, 100), default=limit)
    parser.add_argument("--pages", type=bounded_integer(1, 100), default=pages)


def add_parser(subparsers):
    subparsers.add_parser("status", help="check the server and the edition register").set_defaults(handler=status)
    subparsers.add_parser("endpoints", help="show public and authenticated service endpoints").set_defaults(handler=endpoints)
    for command, target, description in (
        ("editions", EDITIONS, "list numbered editions and their archive bindings"),
        ("release", "/api/v1/release", "inspect the selected edition and checksums"),
        ("description", "/api/v1/edition-description", "inspect the sources, coverage and rights of the selected edition"),
        ("schema", "/openapi.json", "retrieve the OpenAPI contract"),
        ("concordance", "/api/v1/concordance", "inspect the external concordance"),
    ):
        parser = subparsers.add_parser(command, help=description)
        output_flag(parser)
        parser.set_defaults(endpoint=target, handler=catalogue_document)
    p = subparsers.add_parser("search", help="search or browse catalogue records")
    p.add_argument("query", nargs="?")
    p.add_argument("--type", choices=TYPES)
    p.add_argument("--param", action="append", default=[], metavar="KEY=VALUE")
    p.add_argument("--json", action="store_true")
    paging(p)
    output_flag(p)
    p.set_defaults(handler=search)
    p = subparsers.add_parser("record", help="inspect one original ID and choose a representation")
    p.add_argument("id")
    select = p.add_mutually_exclusive_group()
    select.add_argument("--section", choices=SECTIONS + RECORD_EXTRAS)
    select.add_argument("--complete", action="store_true", help="combine profile and the four numbered statement collections")
    p.add_argument("--format", choices=("json", "jsonld", "modon", "cidoc-crm", "html"), default="json")
    p.add_argument("--lang", choices=("de", "en"), default="en")
    p.add_argument("--cursor", type=bounded_integer(0, 1_000_000), default=0,
                   help="offset for an object-history section")
    paging(p, limit=100, pages=20)
    output_flag(p)
    p.set_defaults(handler=record)
    p = subparsers.add_parser("evidence", help="retrieve an individual source reference")
    p.add_argument("id")
    output_flag(p)
    p.set_defaults(handler=evidence)
    p = subparsers.add_parser("assertions", help="retrieve the recorded assertions connecting two original IDs")
    p.add_argument("id")
    p.add_argument("other")
    output_flag(p)
    p.set_defaults(handler=graph_assertions)
    p = subparsers.add_parser("vocab", help="browse terms or retrieve one term as SKOS/SKOS-XL")
    p.add_argument("scheme", nargs="?")
    p.add_argument("code", nargs="?")
    p.add_argument("--format", choices=("json", "jsonld"), default="json")
    output_flag(p)
    p.set_defaults(handler=vocabulary)
    p = subparsers.add_parser("places", help="browse the dated place retrieval and membership evidence")
    p.add_argument("id", nargs="?")
    kind = p.add_mutually_exclusive_group()
    kind.add_argument("--entity", action="store_true")
    kind.add_argument("--role", metavar="CODE")
    paging(p)
    output_flag(p)
    p.set_defaults(handler=places)
    p = subparsers.add_parser("query", help="call a research endpoint with its named parameters")
    p.add_argument("endpoint", choices=tuple(RESEARCH))
    p.add_argument("--param", action="append", default=[], metavar="KEY=VALUE")
    p.add_argument("--pages", type=bounded_integer(1, 100), default=1)
    output_flag(p)
    p.set_defaults(handler=query)
    p = subparsers.add_parser("download", help="list release files or download one checked against SHA-256")
    p.add_argument("name", nargs="?")
    p.add_argument("-o", "--output", metavar="PATH", help="save and verify this file without overwriting")
    p.set_defaults(handler=distributions)
