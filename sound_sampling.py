"""Project sound coverage from the public record and its linked Sound entries."""

from bisect import bisect_left
from collections import defaultdict
from functools import lru_cache
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from catalogue import decoded, folded, opened

FORMAT = "openMusiXplora/sound-sampling/1"
COVERAGE_FORMAT = "openMusiXplora/sound-coverage/1"
COVERAGE_FILE = "sound-coverage.json"
VISUALIZATION_DATA = Path(__file__).with_name("web") / "visualization-data"
KINOORGEL = "4013925"

RECORDING_FIELDS = (
    "fundamental_frequency_hz",
    "duration_seconds",
    "recording_date",
    "file_format",
    "sample_rate_hz",
    "bit_depth",
    "channels",
)


def evidence(rows):
    return list(dict.fromkeys(
        path.rsplit("/", 1)[-1] for row in rows for path in row.get("evidence", [])
    ))


def linked_sound(instrument, relationships):
    links = defaultdict(list)
    for row in relationships:
        if target := sound_endpoint(instrument, row):
            links[target].append(row)
    return links


def sound_endpoint(instrument, row):
    subject, obj = row.get("subject", {}), row.get("object", {})
    target = obj if subject.get("id") == instrument else subject if obj.get("id") == instrument else {}
    return target.get("id") if target.get("type") == "Sound" else None


def unique_midi(rows, field):
    values = {str(row[field]) for row in rows if row.get(field) is not None}
    if len(values) == 1:
        value = next(iter(values))
        if value.isascii() and value.isdecimal() and len(value) <= 3 and int(value) <= 127:
            return int(value)
    return None


def sample_data(identifier, profile, connections):
    by_kind = defaultdict(list)
    for row in profile.get("facts", []):
        by_kind[row["type"]].append(row)
    sound = by_kind["sound"]
    modulators = by_kind["sound_modulator"]
    midi = unique_midi(sound, "midi_note_number")
    if midi is None or not modulators or any(not row.get("value") for row in modulators):
        return None
    configuration = tuple(sorted(
        {(str(row.get("position", "")), row["value"]) for row in modulators},
        key=lambda item: (int(item[0]) if item[0].isascii() and item[0].isdecimal() else 65536, item),
    ))
    recordings = []
    for row in by_kind["recording"]:
        recording = {key: row[key] for key in RECORDING_FIELDS if row.get(key) is not None}
        recording["evidence"] = evidence([row])
        recordings.append(recording)
    quality = [
        {"text": row["value"], "evidence": evidence([row])}
        for row in by_kind["recording_quality_note"] if row.get("value")
    ]
    return configuration, {
        "id": identifier,
        "midi_note": midi,
        "midi_velocity": unique_midi(sound, "midi_velocity"),
        "recordings": recordings,
        "quality_notes": quality,
        "evidence": {
            "instrument_link": evidence(connections),
            "sound": evidence(sound),
            "configuration": evidence(modulators),
        },
    }


def matrix(instrument, edition, links, profiles):
    configurations = defaultdict(list)
    unplotted = []
    for ident, connections in sorted(links.items()):
        data = sample_data(ident, profiles.get(ident, {}), connections)
        if data is None:
            unplotted.append({"id": ident, "has_record": ident in profiles})
            continue
        configuration, sample = data
        configurations[configuration].append(sample)
    groups = [
        {
            "modulators": [{"position": position, "label": label} for position, label in config],
            "samples": sorted(samples, key=lambda row: (row["midi_note"], row["id"])),
        }
        for config, samples in sorted(
            configurations.items(),
            key=lambda item: tuple((folded(label), label, position) for position, label in item[0]),
        )
    ]
    return {
        "format": FORMAT,
        "edition": edition,
        "instrument": instrument,
        "linked_records": len(links),
        "midi_notes": sorted({s["midi_note"] for g in groups for s in g["samples"]}),
        "configurations": groups,
        "unplotted": unplotted,
    }


@lru_cache(maxsize=8)
def from_catalogue(cat, instrument, edition_id):
    """Compute the projection in one read-only database connection."""
    with opened(cat.db) as db:
        exists = db.execute("select 1 from entities where id=? and type='Object'", (instrument,)).fetchone()
        if exists is None:
            raise KeyError(instrument)
        rows = db.execute(
            "select body from items where entity_id=? and kind='relationships' order by seq",
            (instrument,),
        )
        links = linked_sound(instrument, (decoded(row[0]) for row in rows))
        profiles = _profiles(db, links)
    result = matrix(instrument, edition_id, links, profiles)
    if not result["configurations"]:
        raise KeyError(instrument)
    return result


def _profiles(db, identifiers):
    profiles = {}
    ids = list(identifiers)
    for offset in range(0, len(ids), 900):
        batch = ids[offset : offset + 900]
        slots = ",".join("?" for _ in batch)
        profiles.update(
            (ident, decoded(profile))
            for ident, profile in db.execute(
                f"select id, profile from entities where type='Sound' and id in ({slots})", batch
            )
        )
    return profiles


def summarize_coverage(database, edition):
    """Find every object with a usable MIDI note and recorded configuration."""
    with opened(database) as db:
        catalogue, = db.execute("select value from meta where key='release'").fetchone()
        links = defaultdict(set)
        labels = {}
        object_rows = db.execute(
            "select e.id, e.label, i.body from entities e join items i on i.entity_id=e.id "
            "where e.type='Object' and i.kind='relationships' order by e.id, i.seq"
        )
        for instrument, label, body in object_rows:
            if identifier := sound_endpoint(instrument, decoded(body)):
                links[instrument].add(identifier)
                labels[instrument] = label
        sound_profiles = _profiles(db, {ident for linked in links.values() for ident in linked})

    eligible = []
    for instrument, linked in links.items():
        data = matrix(instrument, edition, {identifier: [] for identifier in linked}, sound_profiles)
        if data["configurations"]:
            eligible.append(_coverage_row(instrument, labels[instrument], data))
    return {"format": COVERAGE_FORMAT, "edition": edition, "catalogue": catalogue, "instruments": eligible}


def _coverage_row(instrument, label, data):
    return {
        "id": instrument,
        "label": label,
        "linked_records": data["linked_records"],
        "plotted_records": data["linked_records"] - len(data["unplotted"]),
        "midi_notes": len(data["midi_notes"]),
        "configurations": len(data["configurations"]),
    }


@lru_cache(maxsize=16)
def load_coverage(directory, edition, catalogue):
    """Read the reviewed sidecar only for an exactly matching public projection."""
    if not re.fullmatch(r"ed-[a-f0-9]{20}", edition):
        return {}
    source = Path(directory) / edition / COVERAGE_FILE
    if not source.is_file():
        return {}
    value = json.loads(source.read_bytes())
    if (value.get("format") != COVERAGE_FORMAT or value.get("edition") != edition
            or value.get("catalogue") != catalogue):
        raise ValueError("Sound coverage belongs to a different data edition")
    instruments = {}
    for row in value["instruments"]:
        ident = row["id"]
        if (not isinstance(ident, str) or not ident or ident in instruments
                or not isinstance(row["label"], str)
                or any(type(row[k]) is not int or row[k] <= 0
                       for k in ("linked_records", "plotted_records", "midi_notes", "configurations"))
                or row["plotted_records"] > row["linked_records"] or row["midi_notes"] > 128):
            raise ValueError("Invalid instrument coverage in edition sidecar")
        instruments[ident] = row
    return instruments


def coverage(cat, edition):
    index = load_coverage(Path(os.environ.get("OPENMXP_VISUALIZATION_DATA", VISUALIZATION_DATA)), edition, cat.release)
    return index or _legacy_coverage(cat, edition)


@lru_cache(maxsize=8)
def _legacy_coverage(cat, edition):
    """Keep the existing exhibit available in standalone builds without the sidecar."""
    try:
        data = from_catalogue(cat, KINOORGEL, edition)
        label = cat.entity(KINOORGEL)["label"]
    except KeyError:
        return {}
    return {KINOORGEL: _coverage_row(KINOORGEL, label, data)}


def portable_profiles(reader, identifiers):
    """Read each required verified archive block once, even for consecutive Sound IDs."""
    blocks = reader.index["blocks"]["records"]
    ends = reader.ends["records"]
    needed = defaultdict(set)
    for ident in identifiers:
        pos = bisect_left(ends, ident)
        if pos < len(blocks) and blocks[pos]["first"] <= ident:
            needed[pos].add(ident)
    profiles = {}
    for pos, ids in needed.items():
        for line in reader.member(blocks[pos]).splitlines():
            if not line:
                continue
            profile = json.loads(line)["profile"]
            if profile["id"] in ids:
                profiles[profile["id"]] = profile
    return profiles


def from_portable(reader, instrument):
    edition = reader.index["edition"]["id"]
    links = linked_sound(instrument, reader.get(instrument)["relationships"])
    return matrix(instrument, edition, links, portable_profiles(reader, links))


def export_static(dest, reader, *, instruments=None):
    if instruments is None:
        # Preserve the Kinoorgel exhibit for older static packages built without a sidecar.
        instruments = (KINOORGEL,)
    descriptors = {}
    for instrument in instruments:
        try:
            data = from_portable(reader, instrument)
        except KeyError:
            continue
        if not data["configurations"]:
            continue
        suffix = instrument if re.fullmatch(r"[A-Za-z0-9_-]+", instrument) else hashlib.sha256(instrument.encode()).hexdigest()
        name = f"sound-sampling-{suffix}.json.gz"
        json_bytes = (json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
        content = gzip.compress(json_bytes, mtime=0)
        (dest / name).write_bytes(content)
        descriptors[instrument] = {
            "href": name,
            "bytes": len(content),
            "sha256": hashlib.sha256(content).hexdigest(),
        }
    return descriptors


if __name__ == "__main__":
    from argparse import ArgumentParser

    parser = ArgumentParser(description="Build a MIDI coverage index from the reviewed public catalogue")
    parser.add_argument("database", type=Path)
    parser.add_argument("directory", type=Path, help="Parent directory for edition-specific visualization sidecars")
    parser.add_argument("--edition", required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"ed-[a-f0-9]{20}", args.edition):
        parser.error("Supply the edition's full fingerprint")
    register = args.database.with_name("edition.json")
    if json.loads(register.read_bytes())["id"] != args.edition:
        parser.error("Database directory belongs to a different edition")
    projected = summarize_coverage(args.database, args.edition)
    target = args.directory / args.edition
    target.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target, delete=False) as temporary:
        temporary.write((json.dumps(projected, ensure_ascii=False, indent=2) + "\n").encode())
    staged = Path(temporary.name)
    staged.chmod(0o644)
    staged.replace(target / COVERAGE_FILE)
    print(f"Wrote {len(projected['instruments'])} entries to {target / COVERAGE_FILE}")
