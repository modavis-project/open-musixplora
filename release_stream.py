"""Read a sealed public catalogue in ID order using two sequential cursors."""
import hashlib
import json
from itertools import groupby
from pathlib import Path
from catalogue import SECTIONS, decoded, part, public_id
from vocabulary import enrich


def compact(obj):
    return json.dumps(obj,ensure_ascii=False,separators=(",",":"),allow_nan=False)


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def describe(db):
    metadata = dict(db.execute("select key,value from meta"))
    if not metadata.get("release"):
        raise ValueError("A sealed release database is required")
    return metadata


def records(db,release):
    groups = groupby(db.execute("select entity_id,kind,seq,body from items order by entity_id,kind,seq"), lambda r:r[0])
    current = next(groups,None)
    for identifier,status,raw in db.execute("select id,status,profile from entities order by id"):
        profile = enrich(decoded(raw))
        base = "/api/v1/entities/"+part(identifier)
        profile.update(dataset_version=release,record_status=status,url=public_id(identifier),
                       links={"self":base,"html":public_id(identifier),"release":"/api/v1/release",
                              **{s:base+"/"+s for s in SECTIONS}})
        sections = {s:[] for s in SECTIONS}
        if current is not None and current[0] < identifier:
            raise ValueError("A collection references a missing entity")
        if current is not None and current[0] == identifier:
            for _,kind,seq,body in current[1]:
                if seq != len(sections[kind]):
                    raise ValueError(f"Non-contiguous sequence for {identifier!r}/{kind}")
                sections[kind].append(enrich(decoded(body)))
            current=next(groups,None)
        yield profile,sections
    if current is not None:
        raise ValueError("Orphaned collection at end of catalogue")
