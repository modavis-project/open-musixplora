"""Reconcile public Edition 1 places with the administrative pages actually built by Navigator.

The POD records buildings and organ sites; its administrative nodes describe their context.
A city therefore links to the relevant Navigator area, never to an organ site's identifier.
"""
import argparse
import base64
from collections import Counter, defaultdict
from dataclasses import dataclass, field
import gzip
import json
import math
from pathlib import Path
import re
import sqlite3
import unicodedata
from urllib.parse import quote

ROLES = ("country", "region", "county", "municipality", "town", "district", "locality")
MUNICIPAL = frozenset(("municipality", "town"))
LOCAL = frozenset(("locality", "town"))
ORIGIN = "https://navigator.modavis.org"
RX_AREA = re.compile(r"locadmin:([a-f0-9]{48})")
AGS_AREA = re.compile(r"locadmin:statistikportal:([0-9]{8}):municipality")
LOCATION_PID = re.compile(r"https?://w3id\.org/modavis/location/([A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9])/?")
SWR = frozenset(("region", "county"))
TYPES = {
    "country": {"staat", "bundesstaat usa"},
    "region": {"land", "bundesland", "bundesstaat", "region", "région", "kanton", "oblast", "woiwodschaft", "autonome region"},
    "county": {"kreis", "landkreis", "county", "département", "bezirk", "komitat", "kleingebiet", "grafschaft", "okres", "district"},
    "municipality": {"gemeinde", "stadt", "markt", "marktgemeinde", "großgemeinde", "ortsgemeinde", "kleinstadt", "stadtgemeinde", "landgemeinde", "kommune", "markt flecken", "marktflecken", "flecken", "einwohnergemeinde", "kreisstadt", "einheitsgemeinde", "mittelstadt"},
    "locality": {"dorf", "ort", "ortschaft"},
    "district": {"ortsteil", "stadtteil", "ortsbezirk", "katastralgemeinde"},
}
# Only the final recorded administrative level of these national hierarchies denotes a municipality.
# The levels are counted from the ISO country component (X.A.FR.26.21.675. has three).
LEAF_DEPTH = {"AT": 3, "BE": 4, "CH": 3, "CZ": 3, "FR": 3, "HU": 3,
              "IT": 3, "LU": 2, "NL": 2, "SE": 2, "SK": 4}
# Administrative scopes vary by jurisdiction.
PROVINCE = {"IT": "county", "BE": "region", "NL": "region", "SE": "county", "ES": "county"}
NOUN = r"(?:arrondissement administratif|arrondissement|distretto|landkreis|kreis|bezirk|district|county|département|departement|provincia|provinz|provincie|province|region|regione|région|kanton|canton|cantone|gemeinde|stadt|markt|kommune|okres|kraj|oblast|woiwodschaft|komitat|megye|vármegye|kistérség|län)"
QUALIFIED = re.compile(r"\s*\((" + NOUN + r")\)$", re.I)
PREFIX = re.compile(r"^" + NOUN + r"\s+(?:(?:de la|de l’|de l'|du|des|de|di|della|of|von)\s+)?", re.I)
SUFFIX = re.compile(r"\s+(?:county|län|komitat|vármegye|megye|kraj)$", re.I)
MULTILINGUAL = {
    # These are composite labels of one feature in the POD. A slash in a source label
    # commonly separates the settlement and its river or district (e.g. Frankfurt/Oder).
    ("country", "Schweiz/Suisse/Svizzera/Svizra"), ("country", "België / Belgique / Belgien"),
    ("region", "Bern/Berne"), ("region", "Fribourg/Freiburg"),
    ("region", "Graubünden/Grigioni/Grischun"), ("region", "Valais/Wallis"),
}
COUNTY_LEVELS = {
    "HU": "https://www.ksh.gov.hu/regionalatlas_administrative_units",
    "SE": "https://www.scb.se/en/finding-statistics/regional-statistics/regional-divisions/counties-and-municipalities/",
    "LU": "https://statistiques.public.lu/en/donnees/themes/statistiques-niveau-geographique.html",
}


def fold(name):
    value = unicodedata.normalize("NFKD", str(name).strip().casefold())
    return " ".join(re.sub(r"[^\w]+", " ", "".join(c for c in value if not unicodedata.combining(c))).split())


def keys(name, role=None):
    if not name or not str(name).strip():
        return set()
    name = str(name).strip()
    values = {name, QUALIFIED.sub("", name)}
    if role == "country":
        # Long/short official country names visible in the two published datasets.
        values.update({"Česko": ("Česká republika",), "Lëtzebuerg": ("Luxembourg", "Luxemburg")}.get(name, ()))
    if (role, name) in MULTILINGUAL:
        values.update(s.strip() for s in name.split("/"))
    if role in SWR:
        values.update(SUFFIX.sub("", PREFIX.sub("", v)) for v in tuple(values))
    return {f for v in values if (f := fold(v)) and not f.isdecimal()}


def public_evidence(row):
    return [s.rsplit("/", 1)[-1] for s in row.get("evidence", [])
            if isinstance(s, str) and re.fullmatch(r"[a-f0-9]{24}-\d+", s.rsplit("/", 1)[-1])]


def distance(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat1-lat2)/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin((lon1-lon2)/2)**2
    return 12742 * math.asin(math.sqrt(min(1., h)))


def point(lat, lon):
    if isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
        if math.isfinite(lat) and math.isfinite(lon) and abs(lat) <= 90 and abs(lon) <= 180 and (lat or lon):
            return float(lat), float(lon)
    return None


@dataclass
class Source:
    id: str
    label: str
    status: str
    names: tuple
    primary_names: tuple
    types: tuple
    path: tuple
    path_evidence: tuple
    coordinate: object
    coordinate_evidence: tuple
    original_pids: tuple
    snapshot_parents: tuple = ()

    @property
    def country(self):
        return self.path[2] if len(self.path) >= 3 else None

    def roles(self):
        types = {s.strip().casefold() for t in self.types for s in t.split(",")}
        roles = {role for role, labels in TYPES.items() if types & labels}
        if "provinz" in types and self.country in PROVINCE:
            roles.add(PROVINCE[self.country])
        if "municipality" in roles:
            roles.update(MUNICIPAL)
        if "locality" in roles:
            roles.update(LOCAL)
        # A recorded district as a name qualifier can contradict its source type (e.g. Tábor
        # (Okres) was also classified as Stadt). Defer the decision when those scopes clash.
        qualifiers = set()
        for name in self.primary_names:
            m = QUALIFIED.search(name)
            word = (m[1] if m else name.split(" ", 1)[0]).casefold()
            if word in ("landkreis", "kreis", "okres", "département", "departement", "county"):
                qualifiers.add("county")
            elif word in ("regione", "région", "bundesland", "kanton", "kraj", "region"):
                qualifiers.add("region")
            elif word in ("province", "provincia", "provinz", "provincie") and self.country in PROVINCE:
                qualifiers.add(PROVINCE[self.country])
        if self.country == "HU" and "kleingebiet" in types:
            # Historical statistical microregions do not identify counties or later járások.
            return set()
        if qualifiers and roles and not roles & qualifiers:
            if self.country != "DE" or "county" not in roles or len("".join(self.path[3:])) != 5:
                return set()
        if not roles:
            roles.update(qualifiers)
            for name in self.primary_names:
                folded = name.casefold()
                if self.country == "SK" and folded.endswith(" kraj") and len(self.path) in (4, 5):
                    roles.add("region")
                if self.country == "CH" and len(self.path) == 5 and folded.startswith(
                        ("bezirk ", "district ", "distretto ", "arrondissement ", "wahlkreis ")):
                    roles.add("county")
                if self.country == "LU" and len(self.path) == 4 and folded.startswith("canton "):
                    roles.add("county")
        if not roles and not types and self.path[:2] == ("X", "A") and self.path[-1].isdigit():
            if self.country == "DE":
                # A German municipal key is eight digits. The edition represents administrative
                # subdivisions in three to five components depending on the federal state.
                if len("".join(self.path[3:])) == 8 and len(self.path[-1]) == 3:
                    roles.update(MUNICIPAL)
            elif LEAF_DEPTH.get(self.country, -1) == len(self.path) - 3:
                if self.country not in ("CZ","SK") or len(self.path[-1]) == 6:
                    roles.update(MUNICIPAL)
        return roles

    def evidence(self):
        return f"https://musixplora.modavis.org/version/1/api/v1/entities/{quote(self.id, safe='')}"


def sources(path, snapshot):
    parents = {}
    if snapshot:
        doc = json.loads(Path(snapshot).read_bytes())
        for ident, detail in doc["places"].items():
            ancestry = set()
            for chain in detail.get("hierarchies", []):
                before = [node["id"] for node in chain["before"]]
                if before.count(ident) == 1:
                    ancestry.update(before[:before.index(ident)])
            parents[ident] = tuple(sorted(ancestry))
    result = {}
    op = gzip.open if str(path).endswith(".gz") else open
    with op(path, "rb") as stream:
        for line in stream:
            doc = json.loads(line)
            p = doc.get("profile", doc)
            if p["type"] != "Place":
                continue
            ident = p["id"]
            if ident in result:
                raise ValueError(f"Duplicate Place record {ident}")
            primary = [p.get("label", "")] + [n["value"] for n in p.get("names", [])
                      if n.get("controlled_term", {}).get("code") in ("n", "b")]
            primary = [n for n in primary if isinstance(n, str) and n.strip()]
            names = primary + [n["value"] for n in p.get("names", [])
                      if n.get("controlled_term", {}).get("code") == "x"]
            identifiers = doc.get("identifiers", p.get("identifiers", []))
            raw = {r["value"] for r in identifiers if r["scheme"] == "STAT"}
            paths = {tuple(r["value"].strip(".").split(".")) for r in identifiers if r["scheme"] == "STAT_Dot"}
            # Exclude multiple or disagreeing geopolitical codes rather than projecting one arbitrarily.
            parts = next(iter(paths)) if len(paths) == 1 else ()
            if raw != {"".join(parts)} or not (len(parts) >= 3 and parts[0] == "X" and
                    re.fullmatch("[A-Z]{2}", parts[2]) and all(p and p.isalnum() for p in parts)):
                parts = ()
            pe = tuple(s for r in identifiers if parts and r["scheme"] == "STAT_Dot" for s in public_evidence(r))
            facts = p.get("facts", [])
            coordinates = {pt for f in facts if f.get("type") == "coordinates" and
                           (pt := point(f.get("latitude"), f.get("longitude"))) is not None}
            coord = next(iter(coordinates)) if len(coordinates) == 1 else None
            ce = tuple(s for f in facts if f.get("type") == "coordinates" for s in public_evidence(f))
            locs = set()
            for row in identifiers:
                if row["scheme"].casefold() not in ("modavis", "mdvs"):
                    continue
                for field_name in ("uri", "value"):
                    m = LOCATION_PID.fullmatch(str(row.get(field_name, "")))
                    if m:
                        locs.add("MDVS:LOCN:" + m[1])
            result[ident] = Source(ident, p.get("label") or ident, p.get("status", ""), tuple(dict.fromkeys(names)),
                tuple(dict.fromkeys(primary)), tuple(f["value"] for f in facts if f.get("type") == "place_type" and isinstance(f.get("value"), str)),
                parts, pe, coord, ce, tuple(sorted(locs)), parents.get(ident, ()))
    return result


@dataclass
class Area:
    id: str
    name: str
    role: str
    hierarchy: dict
    country_codes: set = field(default_factory=set)
    points: dict = field(default_factory=dict)
    witness: str = ""
    county_nodes: dict = field(default_factory=dict)

    def url(self):
        if AGS_AREA.fullmatch(self.id):
            return ORIGIN + "/areas/" + quote(self.id, safe="")
        slug = unicodedata.normalize("NFKC", self.name).casefold()
        slug = re.sub(r"[\W_]+", "-", slug).strip("-")[:64].rstrip("-") or "area"
        token = base64.urlsafe_b64encode(bytes.fromhex(RX_AREA.fullmatch(self.id)[1])).decode("ascii")
        return ORIGIN + "/areas/" + quote(slug + "~" + token, safe="-~")

    def comparable(self, role):
        return keys(self.hierarchy.get(role), role)


def targets(db_path, pid_requests):
    db = sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    by_id, conflicted, location_pids = {}, set(), {}
    sql = """select d.mdvs_id,d.preferred_name,d.latitude,d.longitude,d.provider_hierarchy_json,
        d.administrative_nodes_json,d.containment_relations_json,coalesce(c.precision,d.coordinate_state)
        from place_detail d left join coordinate_interpretation c
        on c.subject_kind='place' and c.subject_id=d.mdvs_id order by d.mdvs_id"""
    try:
        for pid, pname, lat, lon, provider, nodes, relations, precision in db.execute(sql):
            if pid in pid_requests:
                location_pids[pid] = pname
            if nodes in (None, "[]"):
                continue
            contained = {r.get("parentNodeId") for r in json.loads(relations) if
                         r.get("relationKind") == "place_administrative_containment"}
            cc = {r["value"].upper() for r in json.loads(provider) if r.get("role") == "country_code"
                  and re.fullmatch(r"[A-Za-z]{2}", str(r.get("value", "")))}
            coord = point(lat, lon) if precision == "exact_venue" else None
            listed = json.loads(nodes)
            county_nodes = {n["nodeId"] for n in listed if n.get("role") == "county" and n.get("nodeId") in contained}
            for n in listed:
                aid = n.get("nodeId", "")
                official = AGS_AREA.fullmatch(aid)
                if (official and n.get("provider") == "statistikportal" and n.get("role") == "municipality"
                        and n.get("providerIdentifier") == official[1] and n.get("preferredName")
                        and n.get("sourceUrl") == "https://www.statistikportal.de/de/gemeindeverzeichnis/" + official[1]):
                    if aid in by_id and by_id[aid].name != n["preferredName"]:
                        conflicted.add(aid)
                    else:
                        by_id[aid] = Area(aid, n["preferredName"], "municipality", {}, {"DE"}, witness=pid)
                    continue
                if aid not in contained or not RX_AREA.fullmatch(aid) or n.get("role") not in ROLES:
                    continue
                title, role, hierarchy = n.get("preferredName"), n["role"], n.get("hierarchy", {})
                if not title or not isinstance(hierarchy, dict):
                    continue
                area = by_id.get(aid)
                if area is None:
                    area = Area(aid, title, role, hierarchy, witness=pid)
                    by_id[aid] = area
                if (area.name, area.role, area.hierarchy) != (title, role, hierarchy):
                    conflicted.add(aid)
                    continue
                area.country_codes.update(cc)
                if role in MUNICIPAL:
                    for cid in county_nodes:
                        area.county_nodes.setdefault(cid, pid)
                if coord is not None and role in (*MUNICIPAL, "district", "locality"):
                    area.points.setdefault(coord, pid)
    finally:
        db.close()
    for aid in conflicted:
        by_id.pop(aid, None)
    return by_id, location_pids


def ancestor_records(s, all_sources, by_path):
    found = {i for i in s.snapshot_parents if i in all_sources}
    for size in range(3, len(s.path)):
        items = by_path[s.path[:size]]
        if len(items) == 1:
            found.add(items[0])
    return [all_sources[k] for k in sorted(found) if all_sources[k].status == "master"]


def parent_match(source, area):
    for role in source.roles() & {"region", "county", "municipality", "town"}:
        possible = area.comparable(role)
        if possible and any(keys(n, role) & possible for n in source.names):
            return role
    return None


def child_evidence(records, areas, by_path):
    """Three distinct municipality names identify a county across a changed regional hierarchy.

    Match each child independently of its parent's name. Both sources must have just one
    municipality of that name in the country. POD co-containment identifies the county.
    """
    source_names, target_names = defaultdict(set), defaultdict(set)
    for src in records.values():
        if src.status == "master" and src.country and src.roles() & MUNICIPAL:
            for n in src.primary_names:
                for key in keys(n, "municipality"):
                    source_names[(src.country, key)].add(src.id)
    for area in areas.values():
        if area.role in MUNICIPAL and len(area.country_codes) == 1 and len(area.county_nodes) == 1:
            for key in keys(area.name, area.role):
                target_names[(next(iter(area.country_codes)), key)].add(area.id)
    preliminary = defaultdict(set)
    for (cc, name), ids in source_names.items():
        targets = target_names.get((cc, name), set())
        if len(ids) != 1 or len(targets) != 1 or len(name) < 4:
            continue
        preliminary[next(iter(ids))].add((next(iter(targets)), name))
    votes = defaultdict(dict)
    for sid, pairs in preliminary.items():
        if len({tid for tid, _ in pairs}) != 1:
            continue
        tid, name = sorted(pairs)[0]
        src = records[sid]
        cc = src.country
        parents = by_path.get(src.path[:-1], ())
        if len(parents) != 1:
            continue
        parent = records[parents[0]]
        if "county" not in parent.roles():
            continue
        town = areas[tid]
        county_id = next(iter(town.county_nodes))
        county = areas.get(county_id)
        if not county or county.country_codes != {cc} or not any(
            keys(n, "county") & keys(county.name, "county") for n in parent.primary_names):
            continue
        votes[(parent.id, county.id)][src.id] = (name, town.id, town.county_nodes[county_id])
    accepted = {}
    for pair, by_source in votes.items():
        evidence, used = [], set()
        for sid, (name, tid, witness) in sorted(by_source.items()):
            if tid in used or name in used:
                continue
            used.update([tid, name])
            evidence.extend([records[sid].evidence(), witness, tid])
            if len(evidence) == 9:
                accepted[pair] = evidence
                break
    return accepted


def first_order_county(src, area):
    # The named legal unit and both scopes must agree; the catalogue's local hierarchy
    # digits do not generally represent modern national codes (notably in Sweden).
    if src.path[:2] != ("X", "A") or len(src.path) != 4 or area.role != "county":
        return False
    label = area.name.casefold()
    names = [name.casefold() for name in src.primary_names]
    return ((src.country == "HU" and label.endswith((" vármegye", " megye"))
             and any("komitat" in n for n in names))
            or (src.country == "SE" and label.endswith(" län") and any(" län" in n for n in names))
            or (src.country == "LU" and label.startswith("canton ") and any(n.startswith("canton ") for n in names)))


def decide(src, possible, parents, children):
    roles = src.roles()
    eligible, packets = [], []
    for area in possible:
        close, witness = None, None
        if src.coordinate and area.points:
            close, witness = min((distance(src.coordinate, coord), pid) for coord, pid in area.points.items())
        matched = {p.id: role for p in parents if (role := parent_match(p, area))}
        country_ok = bool(src.country and area.country_codes == {src.country})
        compatible = area.role in roles
        pkt = {"target_id": area.id, "target_label": area.name, "target_role": area.role,
               "country_codes": sorted(area.country_codes), "hierarchy": area.hierarchy,
               "matched_ancestor_ids": sorted(matched), "evidence": [area.id, area.witness]}
        if close is not None:
            pkt["nearest_member_km"] = round(close, 3)
        official = AGS_AREA.fullmatch(area.id)
        if official:
            if (src.country == "DE" and src.roles() & MUNICIPAL and "".join(src.path[3:]) == official[1]
                    and len(src.path[-1]) == 3 and any(keys(n) & keys(area.name) for n in src.names)):
                return {"source_id": src.id, "source_type": "Place", "target_id": area.id, "target_label": area.name,
                        "relation": "geographic-context", "method": "place-official-municipality-code",
                        "navigator_url": area.url(), "evidence":[src.evidence(), *src.path_evidence[:1], area.witness,
                            "https://www.statistikportal.de/de/gemeindeverzeichnis/" + official[1]]}, []
            continue
        if not country_ok or not compatible:
            continue
        packets.append(pkt)
        # Compare roles strictly: country cannot support an arbitrary namesake city. For local
        # features, a close independently contained POD member may corroborate a match; the
        # witness is a site, never treated as the coordinate of the area itself.
        method, evidence = None, [src.evidence(), *src.path_evidence[:1], area.witness]
        if area.role == "country" and len(src.path) == 3:
            method = "place-country-name-code"
        elif area.role == "region" and len(src.path) > 3:
            method = "place-region-name-country"
        elif first_order_county(src, area):
            method = "place-named-national-county"
            evidence.append(COUNTY_LEVELS[src.country])
        elif area.role == "county" and "region" in matched.values():
            method = "place-county-name-region"
        elif area.role == "county" and (src.id, area.id) in children:
            method = "place-county-three-member-municipalities"
            evidence.extend(children[(src.id, area.id)])
        elif area.role not in ("country", "region", "county"):
            # A distant spatial conflict blocks hierarchy-only approval for local features.
            if close is not None and close > 25:
                continue
            matched_fine = set(matched.values()) & {"county", "municipality", "town"}
            if matched_fine or ("region" in matched.values() and not area.hierarchy.get("county")):
                method = "place-name-admin-hierarchy"
            elif close is not None and close <= 2:
                method = "place-name-country-nearby-site"
                evidence.extend([*src.coordinate_evidence[:1], witness])
        # Source language variants include documented misassignments (e.g. Munich for
        # Münchberg). A translated alias alone cannot select a municipal/area page.
        primary = any(keys(n, area.role) & keys(area.name, area.role) for n in src.primary_names)
        if not primary and area.role != "country":
            if close is None or close > 2:
                method = None
            elif method:
                evidence.extend([*src.coordinate_evidence[:1], witness])
        if method:
            evidence.extend(p.evidence() for p in parents if p.id in matched)
            eligible.append((area, method, list(dict.fromkeys(evidence))))
    # A homonymous target in the same country and same roles can remain in another region or
    # county. Only use a unique qualifying target. An exact shared parent cannot break a tie.
    if len(eligible) != 1:
        return None, packets
    area, method, evidence = eligible[0]
    return {"source_id": src.id, "source_type": "Place", "target_id": area.id, "target_label": area.name,
            "relation": "geographic-context", "method": method, "navigator_url": area.url(), "evidence": evidence}, packets


def write_jsonl(path, rows):
    with path.open("x", encoding="utf-8") as file:
        for row in rows:
            file.write(json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n")


def run(source, pod, output, snapshot=None):
    records = sources(source, snapshot)
    pid_requests = {pid for rec in records.values() for pid in rec.original_pids}
    areas, location_pids = targets(pod, pid_requests)
    by_name, by_path = defaultdict(set), defaultdict(list)
    for rec in records.values():
        if rec.path and rec.status == "master":
            by_path[rec.path].append(rec.id)
    for area in areas.values():
        for key in keys(area.name, area.role):
            by_name[key].add(area.id)
    support = child_evidence(records, areas, by_path)
    direct, review, reverse = {}, {}, defaultdict(list)
    dispositions = {}
    for src in records.values():
        if src.status != "master":
            dispositions[src.id] = "reference-only"
            continue
        if len(src.original_pids) == 1 and src.original_pids[0] in location_pids:
            pid = src.original_pids[0]
            direct[src.id] = {"source_id":src.id, "source_type":"Place", "target_id":pid,
                "target_label": location_pids[pid], "relation":"identity", "method":"explicit-modavis-location-pid",
                "evidence":[src.evidence(), pid]}
            reverse[pid].append(src.id)
            continue
        candidates = set()
        for role in src.roles() or {None}:
            for name in src.names:
                for key in keys(name, role):
                    candidates.update(by_name.get(key, ()))
        if not candidates:
            dispositions[src.id] = "no-name-candidate"
            continue
        parents = ancestor_records(src, records, by_path)
        row, queue = decide(src, [areas[k] for k in sorted(candidates)], parents, support)
        if row:
            direct[src.id] = row
            reverse[row["target_id"]].append(src.id)
        dispositions[src.id] = "review" if queue else "no-compatible-geographic-candidate"
        if queue:
            review[src.id] = {"source_id": src.id, "source_label": src.label, "source_type": "Place",
                "source_roles": sorted(src.roles()), "source_country": src.country,
                "source_ancestors": [{"id": a.id, "label": a.label, "roles": sorted(a.roles())} for a in parents],
                "source_evidence": [src.evidence(), *src.path_evidence[:1]], "candidate_count": len(queue),
                "candidates": queue[:6]}
    conflicts = {i for ids in reverse.values() if len(ids) > 1 for i in ids}
    for i in conflicts:
        direct.pop(i, None)
        if i in review:
            review[i]["reason"] = "multiple-source-places-for-one-target"
    links = direct.copy()
    for src in records.values():
        if src.id in links or src.status != "master" or len(src.path) < 5:
            continue
        chain = []
        # Every intervening node must be a unique, explicitly named public master with the
        # exact geopolitical path. A historical Hungarian kistérség can thus lead to its
        # recorded county without identifying it with any present-day district.
        for depth in range(len(src.path) - 1, 3, -1):
            ids = by_path.get(src.path[:depth], ())
            if len(ids) != 1:
                break
            parent = records[ids[0]]
            if parent.label == parent.id or not keys(parent.label):
                break
            chain.extend([parent.evidence(), *parent.path_evidence[:1]])
            parent_link = direct.get(parent.id)
            if not parent_link or parent_link["relation"] != "geographic-context":
                continue
            area = areas[parent_link["target_id"]]
            if area.role not in ("county", "municipality", "town"):
                break
            links[src.id] = {"source_id": src.id, "source_type":"Place", "target_id": area.id,
                "target_label":area.name, "relation":"enclosing-area",
                "method":"place-recorded-parent-area" if depth == len(src.path) - 1 else "place-recorded-ancestor-area",
                "navigator_url":area.url(), "evidence": list(dict.fromkeys([src.evidence(), *src.path_evidence[:1],
                    *chain, *parent_link["evidence"]]))}
            break
    out = Path(output)
    out.mkdir(exist_ok=True, parents=True)
    write_jsonl(out/"places-accepted.jsonl", (links[i] for i in sorted(links)))
    write_jsonl(out/"places-review.jsonl", (review[i] for i in sorted(review.keys()-direct.keys())))
    for ident, row in links.items():
        dispositions[ident] = row["relation"]
    if set(dispositions) != set(records):
        raise ValueError("Incomplete place disposition register")
    write_jsonl(out/"places-dispositions.jsonl",
                ({"source_id": i, "disposition": dispositions[i]} for i in sorted(records)))
    summary = {"dispositions": dict(Counter(dispositions.values())), "total": len(records), "status": dict(Counter(r.status for r in records.values())),
        "targets": len(areas), "direct": len(direct), "linked":len(links), "unlinked":len(records)-len(links),
        "relations": dict(Counter(r["relation"] for r in links.values())),
        "methods": dict(Counter(r["method"] for r in links.values())),
        "direct_review_packets":len(review.keys()-direct.keys()), "source_collisions":len(conflicts)}
    with (out/"places-summary.json").open("x",encoding="utf-8") as file:
        json.dump(summary, file, ensure_ascii=False, indent=2)
        file.write("\n")
    return summary


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", required=True, help="published catalogue.jsonl.gz or filtered Place JSONL")
    cli.add_argument("--pod", required=True, help="immutable published POD public core SQLite")
    cli.add_argument("--snapshot", help="Edition 1 place-snapshot.json")
    cli.add_argument("--output", required=True, help="folder for new outputs")
    args = cli.parse_args()
    print(json.dumps(run(args.source, args.pod, args.output, args.snapshot)))
