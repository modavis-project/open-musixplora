"""Bounded display samples and complete one-hop counts from public relationships."""

from catalogue import FAMILIES, decoded, opened

SAMPLE_LIMIT = 12
DIRECTIONS = ("incoming", "outgoing")


def add_group(groups, family, entry, row):
    target = entry["id"]
    group = groups.setdefault(family, {"ids": set(), "statements": 0, "examples": []})
    group["statements"] += 1
    if target in group["ids"]:
        return
    group["ids"].add(target)
    if len(group["examples"]) < SAMPLE_LIMIT:
        group["examples"].append({
            "entry": {key: entry[key] for key in ("id", "label", "url") if key in entry},
            **{
                key: row[key]
                for key in ("type", "direction", "controlled_term", "source_term",
                            "term_status", "role_term", "role", "source_role", "label")
                if key in row
            },
        })


def present(groups):
    return [
        {
            "type": family,
            "entries": len(groups[family]["ids"]),
            "statements": groups[family]["statements"],
            "examples": groups[family]["examples"],
        }
        for family in FAMILIES
        if family in groups
    ]


def summarize(items, identifier):
    groups = {}
    directions = {direction: {} for direction in DIRECTIONS}
    for row in items:
        subject, obj = row["subject"], row["object"]
        if subject.get("id") == identifier:
            entry = obj
        elif obj.get("id") == identifier:
            entry = subject
        else:
            continue
        target = entry.get("id")
        if not target or target == identifier:
            continue
        family = entry.get("type")
        if family not in FAMILIES:
            family = "Entity"
        add_group(groups, family, entry, row)
        direction = row.get("direction")
        if direction in directions:
            add_group(directions[direction], family, entry, row)
    return {
        "groups": present(groups),
        "directions": {direction: present(values) for direction, values in directions.items()},
        "sample_limit": SAMPLE_LIMIT,
    }


def archive_overview(catalogue, identifier):
    with opened(catalogue.db) as db:
        rows = db.execute(
            "select body from items where entity_id=? and kind='relationships' order by seq",
            (identifier,),
        )
        return summarize((decoded(row[0]) for row in rows), identifier)
