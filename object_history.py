"""Return bounded views of the events explicitly linked to an object."""

from collections import defaultdict
from copy import deepcopy
from functools import lru_cache
from html import escape
from math import isfinite

from catalogue import decoded, opened, part
from editions import pin_url, vocabulary_module

PAGE_SIZE = 16
# These are event-context place roles. A generic Place link carries no venue claim.
SITE_ROLES = frozenset(("21.03.", "21.05.", "21.06.", "21.07.", "21.08.", "21.09.", "21.10."))


def _related(row, identifier):
    subject, target = row["subject"], row["object"]
    if subject.get("id") == identifier:
        return target
    if target.get("id") == identifier:
        return subject
    return {}


def _relationships(db, identifier):
    return (decoded(row[0]) for row in db.execute(
        "select body from items where entity_id=? and kind='relationships' order by seq", (identifier,)))


@lru_cache(maxsize=96)
def _object_events(path, identifier):
    with opened(path) as db:
        row = db.execute("select type from entities where id=?", (identifier,)).fetchone()
        if row is None or row[0] != "Object":
            return {}
        events = defaultdict(list)
        for relation in _relationships(db, identifier):
            other = _related(relation, identifier)
            if (other.get("type") == "Event" and other.get("url")
                    and relation["type"] not in ("shared_media", "source_redirect")):
                events[other["id"]].append(relation)
    return dict(events)


def has_events(cat, identifier):
    return bool(_object_events(cat.db, identifier))


def _site(other, relation):
    term = relation.get("controlled_term") or {}
    return (other.get("type") == "Place" and other.get("url")
            and relation["type"] == "contribution"
            and term.get("scheme") == "musixplora:contribution-role"
            and term.get("code") in SITE_ROLES)


def payload(cat, identifier, cursor=0):
    from snapshot_access import link_references

    linked = _object_events(cat.db, identifier)
    keys = list(linked)[cursor:cursor + PAGE_SIZE]
    events = []
    with opened(cat.db) as db:
        for key in keys:
            row = db.execute("select profile from entities where id=? and type='Event'", (key,)).fetchone()
            if row is None:
                raise KeyError(key)
            profile = decoded(row[0])
            actors, places = [], []
            relationships = list(_relationships(db, key))
            for relationship in relationships:
                other = _related(relationship, key)
                if other.get("type") in ("Person", "Organization"):
                    actors.append(relationship)
                elif _site(other, relationship):
                    place = db.execute("select profile from entities where id=? and type='Place'", (other["id"],)).fetchone()
                    if place is None:
                        continue
                    for coords in decoded(place[0]).get("facts", ()):
                        lat, lon = coords.get("latitude"), coords.get("longitude")
                        if (coords.get("type") == "coordinates" and type(lat) in (int, float)
                                and type(lon) in (int, float) and isfinite(lat) and isfinite(lon)
                                and -90 <= lat <= 90 and -180 <= lon <= 180):
                            places.append({"id": other["id"], "label": other.get("label") or other["id"],
                                           "lat": lat, "lon": lon,
                                           "role": relationship.get("controlled_term"),
                                           "evidence": sorted(set((*relationship.get("evidence", ()), *coords.get("evidence", ()))))})
            events.append({"id": key, "label": profile.get("label") or key,
                           "facts": link_references(cat, key, [
                               fact for fact in profile.get("facts", ()) if fact.get("type") == "event_statement"
                           ], relationships=relationships),
                           "links": deepcopy(linked[key]), "actors": actors, "places": places})
    end = cursor + len(keys)
    return vocabulary_module().enrich({
        "events": events, "total": len(linked), "next": end if end < len(linked) else None,
    })


def mount(lang, identifier, edition):
    def scoped(url):
        return escape(pin_url(url, edition.selector) if edition else url, quote=True)

    return (f'<div data-object-history="{scoped("/api/v1/entities/" + part(identifier) + "/object-history")}" '
            f'data-record-base="{scoped("/" + lang + "/id/")}" '
            f'data-evidence-base="{scoped("/" + lang + "/evidence/")}"></div>')
