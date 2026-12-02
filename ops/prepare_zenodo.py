"""Prepare an offline deposit worksheet from verified downloads or a numbered edition."""

import argparse
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from build_portable_records import registered_edition
from portable_records import PortableRecords
from edition_dates import public_dates, same_registration
from edition_description import RIGHTS, describe, responsibilities
from catalogue import Catalogue

ORIGIN = "https://musixplora.modavis.org"


def file_entry(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("A regular file is required: " + str(path))
    with path.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    return {"filename": path.name, "bytes": path.stat().st_size, "sha256": checksum}


def listed_file(folder, name):
    if not isinstance(name, str) or not name or Path(name).name != name:
        raise ValueError("Invalid distribution filename")
    return file_entry(folder / name)


def checksums(path):
    # Reject ambiguous inventory lines and unexpected directory names.
    file_entry(path)
    result = {}
    for line in path.read_text(encoding="ascii").splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  ([^/]+)", line)
        if not match or match[2] in result:
            raise ValueError("Invalid checksum list: " + path.name)
        result[match[2]] = match[1]
    return result


def verified_entries(manifest_path, *, checksum_list=None):
    descriptor = file_entry(manifest_path)
    manifest = json.loads(manifest_path.read_bytes())
    files = [descriptor]
    seen = {manifest_path.name}
    for row in manifest["files"]:
        item = listed_file(manifest_path.parent, row["name"])
        if item["filename"] in seen or any(item[key] != row[key] for key in ("bytes", "sha256")):
            raise ValueError("Invalid or changed distribution: " + item["filename"])
        seen.add(item["filename"])
        files.append(item)
    if checksum_list:
        expected = checksums(checksum_list)
        if expected != {item["filename"]: item["sha256"] for item in files}:
            raise ValueError("Checksum list differs from the verified inventory")
        files.append(file_entry(checksum_list))
    return manifest, files


class ViewerBinding(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == "meta" and fields.get("name") == "openmusixplora-archive-url":
            self.urls.append(fields.get("content"))


def portable_entries(index_path, edition, archive_url):
    path = Path(index_path)
    if path.is_symlink() or path.name != "index.json":
        raise ValueError("Expected the portable index.json")
    with PortableRecords(path) as reader:
        metadata = reader.index["edition"]
        if (not same_registration(metadata, edition.descriptor()) or metadata.get("catalogue") != edition.base
                or metadata.get("place_snapshot") != edition.supplement
                or metadata.get("source_fingerprints") != edition.fingerprints):
            raise ValueError("Portable index belongs to a different data edition")
        archive = reader.index["archive"]
    expected = checksums(path.parent / "portable-SHA256SUMS")
    files = [listed_file(path.parent, name) for name in (path.name, archive["name"], "portable_records.py", "record.html")]
    if expected != {f["filename"]: f["sha256"] for f in files}:
        raise ValueError("Portable file does not match its checksum manifest")
    if any(archive[key] != files[1][key] for key in ("sha256", "bytes")):
        raise ValueError("Portable archive does not match the pinned index")
    binding = ViewerBinding()
    binding.feed((path.parent / "record.html").read_text(encoding="utf-8"))
    if len(binding.urls) != 1 or not isinstance(binding.urls[0], str):
        raise ValueError("Missing or ambiguous archive binding in the browser viewer")
    configured = binding.urls[0] or None
    if configured:
        location = urlsplit(configured)
        if location.scheme != "https" or not location.hostname or location.username is not None or location.password is not None:
            raise ValueError("A public archive binding requires an HTTPS file URL without credentials")
    if archive_url is not None and configured != archive_url:
        raise ValueError("The worksheet URL differs from the archive file bound to the viewer")
    return files + [file_entry(path.parent / "portable-SHA256SUMS")], configured


def snapshot_entries(path, native_path, portable_index, files):
    """Verify the publication supplement against the already checked edition inventory."""
    import gzip
    import zipfile
    from collections import Counter
    from build_record_files import member_path
    from edition_artifacts import LOCATIONS, SCHEMA, SNAPSHOT

    if path.name != SNAPSHOT:
        raise ValueError('Expected edition-snapshot.json')
    metadata = file_entry(path)
    snapshot = json.loads(path.read_bytes())
    native = json.loads(native_path.read_bytes())
    if snapshot.get('format') != 'openMusiXplora-edition-snapshot/1' or snapshot['edition'] != native['edition']:
        raise ValueError('Snapshot belongs to another data edition')
    entries = {entry['filename']: entry for entry in files}
    bundle = snapshot['componentBundle']
    bundle_path = path.parent / bundle['path']
    if not re.fullmatch(r'edition-components-[a-f0-9]{64}\.zip', bundle['path']):
        raise ValueError('Invalid component bundle filename')
    bundle_entry = listed_file(path.parent, bundle['path'])
    if (bundle['path'] != 'edition-components-' + bundle_entry['sha256'] + '.zip' or
            any(bundle[key] != bundle_entry[key] for key in ('sha256', 'bytes'))):
        raise ValueError('Component bundle checksum failed')
    locator = snapshot['recordLocations']
    reference = snapshot['components']
    if (locator['path'] != LOCATIONS or locator['schema'] != SCHEMA or locator['rows'] != native['records'] or
            reference['index.json']['sha256'] != native['source_index_sha256'] or
            entries[portable_index.name]['sha256'] != native['source_index_sha256'] or
            reference[LOCATIONS]['sha256'] != locator['sha256']):
        raise ValueError('Record locator, edition index and ZIP inventory disagree')
    additions = [metadata, bundle_entry, listed_file(path.parent, LOCATIONS), listed_file(path.parent, SCHEMA)]
    entries.update({entry['filename']: entry for entry in additions})
    for entry in additions[2:]:
        if any(entry[key] != reference[entry['filename']][key] for key in ('bytes', 'sha256')):
            raise ValueError(f"Deposit component differs from the snapshot: {entry['filename']}")
    with zipfile.ZipFile(bundle_path) as archive:
        packed = archive.namelist()
        if (len(packed) != len(set(packed)) or not set(packed).issubset(reference) or
                not {SCHEMA, 'editorial-annotations.json', 'graph-profiles.json',
                     'contexts/catalogue.jsonld', 'contexts/modon-omaro.jsonld'}.issubset(packed)):
            raise ValueError('Unexpected component bundle inventory')
        for name, item in reference.items():
            if item['path'] != name:
                raise ValueError('Ambiguous component path')
            if name in packed:
                raw = archive.read(name)
                if len(raw) != item['bytes'] or hashlib.sha256(raw).hexdigest() != item['sha256']:
                    raise ValueError(f'Archived component differs from the snapshot: {name}')
            else:
                filename = native_path.name if name == 'native/native-manifest.json' else name
                if filename not in entries or any(entries[filename][key] != item[key] for key in ('bytes', 'sha256')):
                    raise ValueError(f'Deposit component differs from the snapshot: {name}')
        for note in snapshot['annotations']:
            if note['path'] not in packed or reference[note['path']]['sha256'] != note['sha256']:
                raise ValueError('Annotated revision is absent from the component bundle')
    types = Counter()
    with gzip.open(path.parent / LOCATIONS, 'rt', encoding='utf-8') as lines:
        for shard in native['shards']:
            with zipfile.ZipFile(native_path.parent / shard['name']) as archive:
                for member in archive.infolist():
                    raw = archive.read(member)
                    profile = json.loads(raw)['profile']
                    expected = {'id': profile['id'], 'type': profile['type'], 'archive': shard['name'],
                                'member': member_path(profile['id']), 'bytes': len(raw),
                                'sha256': hashlib.sha256(raw).hexdigest()}
                    line = next(lines, None)
                    if member.filename != expected['member'] or line is None or json.loads(line) != expected:
                        raise ValueError('Record locator differs from the individually verified JSON files')
                    types[profile['type']] += 1
        if next(lines, None) is not None or dict(types) != locator['types']:
            raise ValueError('Incorrect record locator coverage')
    # Retain previously citable, content-addressed metadata revisions in flat deposits.
    revision_dir = path.parent / 'edition-snapshots'
    for revision in sorted(revision_dir.glob('*.json')):
        item = file_entry(revision)
        values = json.loads(revision.read_bytes())
        if (revision.stem != item['sha256'] or values['edition'] != snapshot['edition'] or
                values['format'] != snapshot['format']):
            raise ValueError('Invalid archived snapshot revision')
        if item['sha256'] == metadata['sha256']:
            continue
        previous = values['componentBundle']
        if previous['path'] != f"edition-components-{previous['sha256']}.zip":
            raise ValueError('Invalid archived component bundle name')
        bundle_item = listed_file(path.parent, previous['path'])
        if any(bundle_item[k] != previous[k] for k in ('bytes', 'sha256')):
            raise ValueError('Archived component bundle differs from the snapshot')
        additions.append(item)
        if all(entry['filename'] != bundle_item['filename'] for entry in additions):
            additions.append(bundle_item)
    return additions



def navigator_inventory(folder, version, content_hash):
    """Verify the complete compressed native crosswalk and both lossless projections."""
    import csv
    import gzip
    from collections import Counter
    import navigator_links as nl
    from ops.reconciliation.distributions import CTX, annotation, csv_fields, csv_record

    if not isinstance(content_hash, str) or not re.fullmatch(r"[a-f0-9]{64}", content_hash) or version != 'nl-' + content_hash[:20]:
        raise ValueError('Navigator version differs from its native content hash')
    files = []
    for suffix, media in (('json', 'application/json'), ('csv', 'text/csv'), ('jsonld', 'application/ld+json')):
        item = listed_file(folder, f'{version}.{suffix}.gz')
        files.append({'name': item['filename'], 'bytes': item['bytes'], 'sha256': item['sha256'],
                      'content_encoding': 'gzip', 'decoded_media_type': media})
    with gzip.open(folder / files[0]['name'], 'rb') as raw:
        data = raw.read()
    if nl.sha(data) != content_hash:
        raise ValueError('Compressed Navigator JSON does not contain the sealed native bytes')
    native = json.loads(data)
    del data
    edition = {'id': nl.EDITION, 'number': 1, 'portable_index_sha256': nl.INDEX}
    if native['schema'] != nl.SCHEMA or native['edition'] != edition or native['pod'] != nl.POD:
        raise ValueError('Unexpected edition, portable index, POD version or schema in Navigator supplement')
    records = native['records']
    if len(records) != native['linked_records']:
        raise ValueError('Incorrect linked record count')
    with gzip.open(folder / files[2]['name'], 'rt', encoding='utf-8') as stream:
        graph = json.load(stream)
    if set(graph) != {'@context', '@graph'} or graph['@context'] != CTX:
        raise ValueError('Unexpected Navigator JSON-LD context or graph')
    expected = ((sid, item) for sid in sorted(records) for item in records[sid])
    counts = Counter()
    with gzip.open(folder / files[1]['name'], 'rt', encoding='utf-8', newline='') as stream:
        reader = csv.DictReader(stream)
        fields = csv_fields(records)
        if reader.fieldnames != list(fields):
            raise ValueError('Unexpected Navigator CSV header')
        for (sid, row), tabular, linked in zip(expected, reader, graph['@graph'], strict=True):
            if tabular != csv_record(sid, row, fields) or linked != annotation(sid, row):
                raise ValueError('Navigator distributions disagree for original ID ' + sid)
            counts[row['source_type'] + '/' + row['relation']] += 1
    if counts != native['counts']:
        raise ValueError('Incorrect Navigator relationship counts')
    return {'format': 'openMusiXplora-navigator-supplement/1', 'version': version,
            'native_schema': native['schema'], 'native_sha256': content_hash,
            'edition': edition, 'pod': native['pod'], 'additional_source': native.get('additional_source'),
            **({'register_sources': native['register_sources']} if 'register_sources' in native else {}),
            'linked_records': len(records), 'assertions': sum(counts.values()), 'counts': dict(counts),
            'relation_definitions': native['relation_definitions'], 'files': files}


def sealed_navigator_inventory(folder, receipt_path):
    """Prepare the public manifest from the sealed package receipt and its three download files."""
    file_entry(receipt_path)
    receipt = json.loads(receipt_path.read_bytes())
    inventory = navigator_inventory(folder, receipt['version'], receipt['sha256'])
    if receipt.get('register_sources') != inventory.get('register_sources'):
        raise ValueError('Navigator register sources differ from the sealed package receipt')
    if any(receipt[key] != inventory[key] for key in ('edition', 'pod', 'linked_records', 'counts')):
        raise ValueError('Navigator files differ from their sealed package receipt')
    if checksums(folder / 'SHA256SUMS') != {item['name']: item['sha256'] for item in inventory['files']}:
        raise ValueError('Navigator downloads differ from the sealed compressed file checksums')
    return inventory


def navigator_entries(path, edition, portable_index):
    file_entry(path)
    info = json.loads(path.read_bytes())
    manifest_name = f"navigator-supplement-{info['version']}.json"
    if path.name != manifest_name or edition is None or info['edition']['id'] != edition.id or info['edition']['number'] != edition.number:
        raise ValueError('The Navigator manifest requires its matching registered data edition')
    if portable_index and file_entry(Path(portable_index))['sha256'] != info['edition']['portable_index_sha256']:
        raise ValueError('Navigator supplement belongs to a different portable index')
    verified = navigator_inventory(path.parent, info['version'], info['native_sha256'])
    if info != verified:
        raise ValueError('Navigator supplement manifest differs from the verified distributions')
    files = [file_entry(path)] + [{'filename': item['name'], 'bytes': item['bytes'], 'sha256': item['sha256']}
                                  for item in info['files']]
    return {'version': info['version'], 'manifest': path.name, 'manifest_sha256': files[0]['sha256'],
            'edition_id': edition.id, 'native_sha256': info['native_sha256'], 'pod': info['pod'],
            **({'register_sources': info['register_sources']} if 'register_sources' in info else {}),
            'linked_records': info['linked_records'], 'assertions': info['assertions']}, files

def prepare(directory, creators, supplement=None, portable_index=None, *, archive_url=None, inventory_only=False,
            native_manifest=None, edition_snapshot=None, navigator_manifest=None):
    root = Path(directory).resolve()
    edition = None
    if (root / "edition.json").exists():
        edition = registered_edition(root)
        expected = edition.public_data / "place-snapshot-manifest.json"
        if supplement and Path(supplement).resolve() != expected:
            raise ValueError("Use the place manifest retained with this edition")
        supplement = expected
        downloads = root / "downloads"
    else:
        downloads = root
    if (not creators and not inventory_only) or any(not isinstance(name, str) or not name.strip() for name in creators):
        raise ValueError("A confirmed creator is required")
    manifest, files = verified_entries(downloads / "manifest.json", checksum_list=downloads / "SHA256SUMS")
    worksheet = {
        "release": edition.id if edition else manifest["release"],
        "resource_type": "Dataset",
        "title": "openMusiXplora – Leipzig musiXplora research catalogue",
        "creators": creators,
        "version": str(edition.number) if edition else manifest["release"],
        "description": "Catalogue metadata, descriptive statements, original identifiers, source references, vocabulary and external concordances. The distribution includes tabular data, linked data and a static catalogue.",
        "languages": ["German", "English"],
        "keywords": ["musicology", "organology", "musical instruments", "historical terminology", "musiXplora"],
        "related_url": (ORIGIN + f"/version/{edition.number}/downloads" if edition else ORIGIN + "/en/downloads"),
        "rights_note": RIGHTS["catalogue"]["en"],
        "upload_files": files,
        "deposit_instructions": "Use one dataset record version for the complete data edition. For subsequent editions use New version on the existing record. After publication record the version DOI, record ID, immutable file identifiers and SHA-256 values for that edition.",
    }
    if inventory_only:
        worksheet["status"] = "local_inventory"
        worksheet["pending_metadata"] = [] if creators else ["creators"]
    if supplement:
        supplement = Path(supplement)
        additional, supplemental_files = verified_entries(supplement)
        if (additional["catalogue_release"] != manifest["release"]
                or {f["filename"] for f in supplemental_files[1:]} != {"place-snapshot.json", "place-snapshot.zip"}):
            raise ValueError("Unexpected place supplement or different base catalogue")
        files.extend(supplemental_files)
        worksheet["supplement_version"] = additional["version"]
        worksheet["description"] += " The separate Leipzig place retrieval preserves the original IDs in role groups and place hierarchies."
    if edition:
        files.extend([file_entry(edition.root / "edition.json"), file_entry(edition.vocabulary)])
        worksheet["edition_description_url"] = ORIGIN + f"/version/{edition.number}/api/v1/edition-description"
        worksheet["responsibilities"] = responsibilities()
        if (root / "catalogue.sqlite").is_file() and (root / "discovery.sqlite").is_file():
            description = describe(Catalogue(root), edition)
            worksheet["coverage"] = description["coverage"]
            worksheet["rights_statements"] = description["rights_statements"]
            worksheet["responsibilities"] = description["responsibilities"]
            worksheet["rights_note"] = description["rights_statements"]["catalogue"]["en"]
        dates = public_dates(edition.descriptor())
        worksheet["publication_date"] = dates["issued"]
        if "source_data_cutoff" in dates:
            worksheet["source_data_cutoff"] = dates["source_data_cutoff"]
            worksheet["expected_frequency"] = dates["expected_frequency"]
            worksheet["dates"] = [
                {"type": {"id": "issued"}, "date": dates["issued"], "description": "Official release of Data Edition 1."},
                {"type": {"id": "other"}, "date": dates["source_data_cutoff"], "description": "Cutoff for Leipzig musiXplora source data."},
            ]
        worksheet["catalogue_release"] = manifest["release"]
        worksheet["edition"] = {"number": edition.number, **dates, "fingerprint": edition.id,
                                "catalogue": edition.base, "place_snapshot": edition.supplement,
                                "source_fingerprints": edition.fingerprints}
    if archive_url is not None and not portable_index:
        raise ValueError("The browser archive URL requires a portable index")
    if portable_index:
        if not edition:
            raise ValueError("A portable ZIP must be attached to a registered composite edition")
        portable_files, binding = portable_entries(portable_index, edition, archive_url)
        files.extend(portable_files)
        if binding:
            worksheet["portable_archive_url"] = binding
        worksheet["description"] += " The indexed ZIP supports integrity-checked retrieval by original identifier."
    if native_manifest is not None:
        from build_record_files import MANIFEST, verify

        path = Path(native_manifest)
        if edition is None or portable_index is None or path.name != MANIFEST or path.is_symlink():
            raise ValueError("Native record files require their numbered edition, portable index and native-manifest.json")
        count = verify(path, Path(portable_index))
        native = json.loads(path.read_bytes())
        files.append(file_entry(path))
        files.extend({"filename": row["name"], "bytes": row["bytes"], "sha256": row["sha256"]}
                     for row in native["shards"])
        worksheet["individual_json_records"] = {"count": count, "manifest": path.name, "zip_files": len(native["shards"])}
        worksheet["description"] += " Individual JSON files can also be retrieved from the member ZIPs by original ID."
    if edition_snapshot is not None:
        if native_manifest is None or portable_index is None:
            raise ValueError('The edition snapshot requires the native ZIP inventory and portable index')
        additions = snapshot_entries(Path(edition_snapshot), Path(native_manifest), Path(portable_index), files)
        files.extend(additions)
        worksheet['edition_snapshot'] = {'filename': additions[0]['filename'], 'sha256': additions[0]['sha256']}
        worksheet['individual_json_records']['locations'] = 'record-locations.jsonl.gz'
    if navigator_manifest is not None:
        metadata, additions = navigator_entries(Path(navigator_manifest), edition, portable_index)
        files.extend(additions)
        worksheet["navigator_supplement"] = metadata
        worksheet["description"] += " The separately versioned Navigator supplement links original identifiers to people and geographic areas in MODAVIS. It includes native JSON, CSV and Web Annotation JSON-LD."
    if len({f["filename"] for f in files}) != len(files):
        raise ValueError("Two distributions use the same repository filename")
    return worksheet


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path, help="Retained numbered edition, or a historical base downloads directory")
    p.add_argument("--place-manifest", type=Path, help="Include the matching place supplement with historical base downloads")
    p.add_argument("--portable-index", type=Path, help="Include a verified portable record package in a numbered edition")
    p.add_argument("--record-files", type=Path, help="Include the native-manifest.json and ZIP shards for individually downloadable records")
    p.add_argument("--edition-snapshot", type=Path, help="Include the frozen components, typed per-record locator and schema")
    p.add_argument("--inventory-only", action="store_true", help="Prepare a local file inventory while creator attribution is pending")
    p.add_argument("--creator", action="append", default=[], help="Confirmed deposit creator; repeat for multiple creators")
    p.add_argument("--archive-url", help="Require this exact, immutable archive URL in the included browser viewer")
    tools = p.add_mutually_exclusive_group()
    tools.add_argument("--navigator-manifest", type=Path, help="Add a verified navigator-supplement-nl-*.json and its three compressed files to the numbered edition")
    tools.add_argument("--navigator-inventory", type=Path, metavar="SEALED_RECEIPT", help="Print only the verified Navigator supplement manifest. DIRECTORY must contain the three downloads and their SHA256SUMS")
    args = p.parse_args()
    if args.navigator_inventory:
        if any((args.place_manifest, args.portable_index, args.record_files, args.edition_snapshot, args.creator, args.archive_url)):
            p.error("The standalone Navigator inventory takes only the downloads directory and its sealed receipt")
        print(json.dumps(sealed_navigator_inventory(args.directory, args.navigator_inventory), indent=2, ensure_ascii=False))
        sys.exit(0)
    print(json.dumps(prepare(args.directory, args.creator, args.place_manifest, args.portable_index, archive_url=args.archive_url, inventory_only=args.inventory_only, native_manifest=args.record_files, edition_snapshot=args.edition_snapshot, navigator_manifest=args.navigator_manifest),
                     indent=2, ensure_ascii=False))
