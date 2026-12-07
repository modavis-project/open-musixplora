"""Serve edition-scoped graph topology and drill-downs into public assertions."""

from collections import defaultdict, deque
from functools import lru_cache
from hashlib import file_digest
from html import escape
import json
import os
from pathlib import Path
import re
from shutil import copyfile

from catalogue import FAMILIES, decoded, opened

DEFAULT = Path(__file__).with_name("web") / "visualization-data"
TOPOLOGY = "relationship-topology.bin.gz"
DESCRIPTOR = "relationship-topology.json"
BOARD_LIMIT = 500
BOARD_SCAN_LIMIT = 2048
BOARD_TYPED = frozenset(("relationship", "contribution", "property_event_context"))
BOARD_MODES = {"typed": BOARD_TYPED, "catalogue": BOARD_TYPED | {"catalogue_link"}}
BOARD_FIELDS = ("type", "subject", "object", "role", "source_role", "role_term",
                "controlled_term", "source_term", "role_bearer", "source_direction_code", "evidence")


@lru_cache(maxsize=16)
def topology(directory, edition):
    if not re.fullmatch(r"ed-[a-f0-9]{20}", edition):
        raise ValueError("Invalid data edition for graph")
    source = Path(directory) / edition
    receipt = source / DESCRIPTOR
    if not receipt.is_file():
        return None
    value = json.loads(receipt.read_bytes())
    archive = source / TOPOLOGY
    if (value.get("format") != "openMusiXplora-relationship-topology/1"
            or value.get("edition") != edition or value.get("path") != TOPOLOGY
            or not re.fullmatch(r"[a-f0-9]{64}", value.get("sha256", ""))
            or not archive.is_file() or archive.stat().st_size != value.get("bytes")):
        raise ValueError("Graph topology differs from its edition descriptor")
    with archive.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != value["sha256"]:
            raise ValueError("Graph topology checksum differs from its edition descriptor")
    return archive, value


def installed(edition):
    return topology(Path(os.environ.get("OPENMXP_VISUALIZATION_DATA", DEFAULT)), edition)


def copy_topology(directory, edition, destination):
    bound = topology(directory, edition)
    if bound is None:
        raise ValueError("No topology prepared for the selected edition")
    archive, value = bound
    copyfile(archive, destination / TOPOLOGY)
    (destination / DESCRIPTOR).write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    return value


def _labels(db, ids):
    markers = ",".join("?" for _ in ids)
    return [dict(row) for row in db.execute(
        f"select id,label,type,status as record_status from entities where id in ({markers})", ids
    )]


def labels(catalogue, raw):
    ids = json.loads(raw)
    if (not isinstance(ids, list) or not 1 <= len(ids) <= 18
            or any(not isinstance(key, str) or not 1 <= len(key) <= 250 for key in ids)):
        raise ValueError("Specify up to 18 original identifiers")
    with opened(catalogue.db) as db:
        return _labels(db, ids)


def board(catalogue, identifier, *, cursor=0, limit=BOARD_LIMIT, mode="catalogue", direction="either", family=""):
    """Return one bounded page of the start record's archived projections."""
    if not isinstance(identifier, str) or not 1 <= len(identifier) <= 250:
        raise ValueError("Specify one original identifier")
    if type(cursor) is not int or not 0 <= cursor <= 999_999_999:
        raise ValueError("Invalid relationship cursor")
    if type(limit) is not int or not 1 <= limit <= BOARD_LIMIT:
        raise ValueError(f"Specify a limit between 1 and {BOARD_LIMIT}")
    if (mode not in BOARD_MODES or direction not in ("either", "forward", "reverse")
            or family and family not in FAMILIES):
        raise ValueError("Invalid scope for the node canvas")

    next_cursor = None
    candidates = []
    with opened(catalogue.db) as db:
        focus = _labels(db, (identifier,))
        if not focus:
            raise KeyError(identifier)
        for index, (seq, body) in enumerate(db.execute(
            """select seq,body from items where entity_id=? and kind='relationships' and seq>=?
               order by seq limit ?""", (identifier, cursor, BOARD_SCAN_LIMIT + 1)
        )):
            if index == BOARD_SCAN_LIMIT:
                next_cursor = seq
                break
            row = decoded(body)
            if row["type"] not in BOARD_MODES[mode]:
                continue
            a, b = row["subject"]["id"], row["object"]["id"]
            if a == identifier and b != identifier and direction != "reverse":
                candidates.append((seq, b, "outgoing", row))
            elif b == identifier and a != identifier and direction != "forward":
                candidates.append((seq, a, "incoming", row))

        ids = list(dict.fromkeys(peer for _, peer, _, _ in candidates))
        cards = {
            entry["id"]: entry
            for start in range(0, len(ids), BOARD_LIMIT)
            for entry in _labels(db, ids[start:start + BOARD_LIMIT])
            if not family or entry["type"] == family
        }

    records = {}
    for seq, peer, orientation, row in candidates:
        if peer not in cards:
            continue
        if peer not in records:
            if len(records) == limit:
                next_cursor = seq
                break
            records[peer] = {**cards[peer], "assertions": []}
        projection = {field: row[field] for field in BOARD_FIELDS if field in row}
        records[peer]["assertions"].append({**projection, "direction": orientation})
    return {"focus": focus[0], "records": list(records.values()), "cursor": cursor,
            "next_cursor": next_cursor, "complete": cursor == 0 and next_cursor is None}


def assertions(catalogue, first, second):
    """Join both public perspectives, keeping statements known only at one endpoint."""
    docs = [catalogue.entity(key) for key in (first, second)]
    ordered = sorted(docs, key=lambda row: (row.get("relationships_count", 0), row["id"]))
    collections = {document["id"]: [] for document in ordered}
    with opened(catalogue.db) as db:
        rows = db.execute(
            """select entity_id,body from items where entity_id in (?,?) and kind='relationships'
               order by entity_id collate binary, seq""", (first, second)
        )
        for perspective, body in rows:
            row = decoded(body)
            if {row.get("subject", {}).get("id"), row.get("object", {}).get("id")} == {first, second}:
                collections[perspective].append({**row, "perspective": perspective})

    preferred, other = collections
    items = collections[preferred].copy()
    available = defaultdict(deque)
    for row in items:
        if key := source_assertion(row):
            available[key].append(row)
    for row in collections[other]:
        key = source_assertion(row)
        if key and (mirrors := available.get(key)):
            mirrors.popleft()["other_projection"] = row
        else:
            items.append(row)
    return {"perspective": preferred if collections[preferred] or not items else other, "items": items}


def roles(catalogue, raw):
    """Read the selected pairs from at most two endpoint projections."""
    groups = json.loads(raw)
    if (not isinstance(groups, list) or not 1 <= len(groups) <= 2
            or any(not isinstance(group, list) or not 2 <= len(group) <= 25
                   or any(not isinstance(key, str) or not 1 <= len(key) <= 250 for key in group)
                   for group in groups)):
        raise ValueError("Supply up to two endpoint selections of up to 24 neighbors each")
    result = []
    event_terms = {}
    with opened(catalogue.db) as db:
        for key, *neighbors in groups:
            targets = set(neighbors) - {key}
            statements = []
            counts = defaultdict(int)
            complete = True
            for index, entry in enumerate(db.execute(
                """select body from items where entity_id=? and kind='relationships'
                   order by seq limit 4097""", (key,)
            )):
                if index == 4096:
                    complete = False
                    break
                row = decoded(entry[0])
                a, b = row["subject"]["id"], row["object"]["id"]
                other = b if a == key else a if b == key else None
                if other not in targets:
                    continue
                counts[other] += 1
                if counts[other] <= 6:
                    statements.append({field: row[field] for field in (
                        "type", "subject", "object", "role", "source_role", "controlled_term",
                        "source_term", "role_term", "evidence",
                    ) if field in row})
            result.append({"id": key, "items": statements, "complete": complete,
                           "truncated": [other for other, count in counts.items() if count > 6]})
        ids = sorted({identifier for group in groups for identifier in group})
        markers = ",".join("?" for _ in ids)
        for key, profile in db.execute(
            f"select id,profile from entities where type='Event' and id in ({markers})", ids
        ):
            for fact in decoded(profile).get("facts", ()):
                if fact.get("type") == "event_statement" and fact.get("controlled_term"):
                    event_terms[key] = {"term": fact["controlled_term"], "evidence": fact.get("evidence", [])}
                    break
    return {"groups": result, "events": event_terms}


def source_assertion(row):
    # Public projection places its source-row reference before supporting vocabulary lookups.
    evidence = row.get("evidence") or ()
    if evidence and isinstance(evidence[0], str) and "/api/v1/evidence/" in evidence[0]:
        return row["subject"]["id"], row["object"]["id"], row["type"], evidence[0]
    return None


def title(lang):
    return "Beziehungen im Graphen" if lang == "de" else "Relationship graph"


def content(lang, descriptor, *, selector, record_pin=None):
    def t(en, de):
        return de if lang == "de" else en

    def e(value):
        return escape(str(value), quote=True)

    title_html = f"<h1>{title(lang)}</h1>"
    if not descriptor:
        return title_html + '<p class="notice">' + t(
            "The graph index is unavailable for this data edition.",
            "Für diese Datenausgabe ist das Graphverzeichnis nicht verfügbar.",
        ) + "</p>"
    path = f"graph-{lang}.html" if record_pin else f"/version/{selector}/{lang}/visualizations/graph"
    config = e(json.dumps(descriptor, ensure_ascii=False, separators=(",", ":")))
    demo = path + "?focus=s4066&amp;target=s3186"
    intro = t(
        "Explore the direct links of a record or find connections between two records.",
        "Erkunden Sie die direkten Verknüpfungen eines Eintrags oder suchen Sie nach Verbindungen zwischen zwei Einträgen.",
    )
    example = t("Example: Silbermann and Stein", "Beispiel: Silbermann und Stein")
    empty = t("Enter a name or original ID.", "Geben Sie einen Namen oder eine Originalkennung ein.")
    return title_html + f"""
<div class="mxp-graph" id="relationship-graph" data-topology="{config}"
     data-edition="{e(descriptor['edition'])}" data-selector="{e(selector)}" data-record-pin="{e(record_pin or '')}">
  <p class="graph-intro">{intro} <a href="{demo}">{example}</a></p>
  <form action="{path}" method="get" class="graph-form">
    <div class="graph-field">
      <label for="graph-focus">{t('Start record', 'Ausgangseintrag')}</label>
      <input id="graph-focus" name="focus" type="search" required maxlength="250" autocomplete="off"
             placeholder="{empty}" aria-describedby="graph-hint">
      <ul class="graph-suggestions" aria-label="{t('Suggestions for the start record', 'Vorschläge für den Ausgangseintrag')}" hidden></ul>
    </div>
    <div class="graph-field">
      <label for="graph-target">{t('Compare with (optional)', 'Vergleichseintrag (optional)')}</label>
      <input id="graph-target" name="target" type="search" maxlength="250" autocomplete="off" placeholder="{empty}">
      <ul class="graph-suggestions" aria-label="{t('Suggestions for the comparison record', 'Vorschläge für den Vergleichseintrag')}" hidden></ul>
    </div>
    <button type="submit">{t('Explore', 'Erkunden')}</button>
  </form>
  <p class="meta" id="graph-hint">{t('The graph covers the preserved base export. It shows source statements and up to one intermediary per path.',
    'Der Graph umfasst den erhaltenen Grundexport. Er zeigt Quellenaussagen und höchstens einen Zwischeneintrag pro Pfad.')}</p>
  <div class="graph-output" hidden>
    <details class="graph-filters">
      <summary>{t('Filters', 'Filter')}</summary>
      <div class="graph-filter-fields">
        <label>{t('Links', 'Verknüpfungen')} <select name="links">
          <option value="typed">{t('Documented roles and contexts', 'Dokumentierte Rollen und Kontexte')}</option>
          <option value="catalogue">{t('Include generic references', 'Allgemeine Verweise einbeziehen')}</option>
        </select></label>
        <label>{t('Direction', 'Richtung')} <select name="direction">
          <option value="either">{t('Either direction', 'Beide Richtungen')}</option>
          <option value="forward">{t('From the start record', 'Vom Ausgangseintrag aus')}</option>
          <option value="reverse">{t('Towards the start record', 'Zum Ausgangseintrag hin')}</option>
        </select></label>
        <label>{t('Record type', 'Eintragsart')} <select name="family">
          <option value="">{t('All record types', 'Alle Eintragsarten')}</option>
        </select></label>
      </div>
    </details>
    <p role="status" class="graph-status"></p>
    <div class="graph-result"></div>
    <div class="graph-inspector" hidden></div>
    <div class="graph-interpretation"></div>
  </div>
  <noscript><p>{t('The graph requires JavaScript. The record pages provide the underlying statements and evidence.',
    'Der Graph benötigt JavaScript. Die Eintragsseiten enthalten die zugehörigen Quellenaussagen und -nachweise.')}</p></noscript>
</div>"""
