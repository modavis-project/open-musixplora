"""Emit the private row-count and field-disposition inventory for a retained source index."""

import argparse
import json
import sqlite3
from collections import Counter
from pathlib import Path
from build_release import CATEGORIES, GROUP_NAMES

FIELDS = {
    "person": "F41 F13 F13A F13B F13M F14 F14A F14B F14M F17 F17A F17B F18 F18A F18B F24",
    "loci_master": "F41 F72 F79 F81 F84 F510 F520 F530 F540 F550 F560 F887 F889",
    "casae_master": "F41 F41Z F13 F13A F13B F14 F14A F14B F17 F17A F17B F18 F18A F18B F520 F53 F54 F55 F56 F61 F88",
    "baccae_master": "F41 Werkform Zustand",
    "catalogus_master": "F41 Medienformat Erschließungsgrad",
    "res_master": "F41",
    "ereignis": "F41 Art Ort Level F17 F17A F17B F18 F18A F18B",
    "sonus_master": "F41 ton_id midi_nn midi_velocity variant_primary variant_secondary variant_tertiary variant_definition",
    "sonus_version": "sonus_id file_hash type status version_count format samplerate bitdepth channels recording_date license license_giver duration f0 cent_to_equal rms peak loudness protocol_id_analysis protocol_id_recording protocol_id_processing",
    "sonus_modulatoren": "F41 modulator order",
    "sonus_comment": "version_hash comment",
    "beziehung": "F41X F41Y R G",
    "relation": "maior minor Art",
    "properties": "BACCAE EVENTA NC Property Unit Value",
    "geteilteDaten": "maior minor",
    "resolver": "F41 redirectTarget",
    "konkordanz": "F41 F45 Referenz Status",
    "konkordanzBMLO": "F41 F45 Referenz Status",
    "loci_name": "F41 F32 F32A F32B F32V",
    "casae_name": "F41 F11 F11A F11Y",
    "name": "F41 F11 F11A F11B",
    "vorname": "F41 F12 F12A F12B",
    "catalogus_titel": "F41 Titel Art NC",
    "baccae_titel": "F41 F21 F21A",
    "res_titel": "F41 F21 F21A F21B F21C F21D",
    "berufswd": "F41 F35 F35A",
    "berufhis": "F41 F34 F34A",
    "berufnmu": "F41 F36 F36A",
    "casae_gewerbeswd": "F41 F35 F35A",
    "casae_gewerbenmu": "F41 F36 F36A",
    "sparte": "F41 F33 F33A",
    "konfession": "F41 F23 F23A",
    "nation": "F41 F22 F22A",
    "ort": "F41 C F32",
    "quelle": "F41 F51",
    "casae_quelle": "F41 F51",
    "bibtex": "F41 Bibtex",
    "ybeacon": "F41 Katalog URL",
    "bild": "F41 Credits Link Nutzerlevel",
    "artikel": "F41 F71",
    "fehlanzeige": "F41 Fehlanzeige",
}
for table in (
    "casae_definition",
    "baccae_definition",
    "catalogus_definition",
    "eventa_definition",
    "res_definition",
):
    FIELDS[table] = "F41 Beschreibung Quelle"
PRIVATE_KEYS = {
    "changed_by",
    "changed_on",
    "Pfad",
    "filepath",
    "F39",
    "F40",
    "F40A",
    "F73",
    "F74",
    "F74A",
    "last_check",
    "Source",
    "F99A",
}


def disposition(table, scope):
    if scope == "restricted":
        return "restricted_administration_test_or_log"
    if table in CATEGORIES:
        return "public_projection"
    if table in GROUP_NAMES:
        return "public_dictionary_or_link_configuration"
    if table.startswith("xfast_"):
        return "legacy_search_index_rebuilt_from_public_records"
    if table == "mim_database":
        return "incomplete_export_header"
    if table.startswith("TASTEN_"):
        return "unlinked_working_inventory_and_storage_records"
    if table == "baccae_bilder":
        return "unlinked_file_register_and_visibility_flags"
    if table in ("BEACON_Katalog", "wikimedia_crawl"):
        return "historical_crawl_configuration_or_log"
    return "empty_or_auxiliary_source_preserved"


def report(index):
    db = sqlite3.connect(index.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        groups = Counter()
        files = []
        for name, rows, cs, vis, sha in db.execute(
            "select table_name,row_count,columns_json,visibility,sha256 from source_file order by table_name"
        ):
            kind = disposition(name, vis)
            groups[kind] += rows
            entry = {"source": name, "rows": rows, "sha256": sha, "disposition": kind}
            if name in CATEGORIES:
                fields = set(FIELDS.get(name, "").split())
                available = set(json.loads(cs))
                entry["interpreted_or_access_control"] = sorted(available & fields)
                entry["operations_or_path_fields_omitted"] = sorted(
                    (available - fields) & PRIVATE_KEYS
                )
                entry["preserved_without_full_public_interpretation"] = sorted(
                    available - fields - PRIVATE_KEYS
                )
            files.append(entry)
        return {
            "source_files": len(files),
            "source_rows": sum(groups.values()),
            "rows_by_disposition": dict(sorted(groups.items())),
            "sources": files,
        }
    finally:
        db.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("index", type=Path)
    args = p.parse_args()
    print(json.dumps(report(args.index), ensure_ascii=False, indent=2))
