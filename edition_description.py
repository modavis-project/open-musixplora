"""Public description of a composite openMusiXplora edition and its distributions."""

from functools import lru_cache
from html import escape
import json
from pathlib import Path

from catalogue import ORIGIN, opened, part
from editions import selected, vocabulary_module
from legal_notices import footer as legal_links
from views import display_date
import snapshot_access

from edition_credits import responsibilities, credits_html, credits_schema
from edition_dates import dataset_date_fields, public_dates

RIGHTS = {
    "catalogue": {
        "en": "Public redistribution of the catalogue metadata and descriptive text has been cleared for openMusiXplora. Individual works and third-party files remain subject to their own rights statements. The edition carries no general Creative Commons licence.",
        "de": "Für openMusiXplora ist die öffentliche Weitergabe der Katalogmetadaten und der beschreibenden Texte freigegeben. Für einzelne Werke und Dateien Dritter gelten die jeweiligen Rechteangaben. Für die Datenausgabe als Ganzes wurde keine Creative-Commons-Lizenz erteilt.",
    },
    "concordance": {
        "en": "The concordance identifies its source datasets and their individual terms of reuse.",
        "de": "Die Konkordanz weist die verwendeten Datenbestände und deren jeweilige Nutzungsbedingungen aus.",
    },
    "package": {
        "en": "The conditions attached to each included dataset, work or software component apply.",
        "de": "Es gelten die jeweiligen Nutzungsbedingungen der enthaltenen Daten, Werke und Software.",
    },
}
FORMATS = {
    ".json": "application/json",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".zip": "application/zip",
    ".gz": "application/gzip",
}
PAYLOADS = {
    ".nt.gz": "application/n-triples",
    ".csv.gz": "text/csv",
    ".jsonl.gz": "application/x-ndjson",
    ".sqlite.gz": "application/vnd.sqlite3",
    ".tar.gz": "application/x-tar",
}


@lru_cache(maxsize=8)
def _evidence_totals(db_path, catalogue_manifest_sha256):
    # A legacy descriptor may lack the distinct count. Only verified manifest digests
    # select a cached total; other editions read the count from their own database.
    if catalogue_manifest_sha256 == "88cc499e9d98c9cc27d24c3b59c5130b641886c3b388f50f80ba7e6c71a5526c":
        return 2_387_222
    if catalogue_manifest_sha256 == "b813f1af8749643cd290a6f2e4a12411e73e3e0ee3186f1951adea94bcafe395":
        return 2_387_263
    with opened(db_path) as db:
        return db.execute("SELECT count(*) FROM evidence_records").fetchone()[0]


def _distribution(row, component, url, rights):
    name = row["name"]
    data = {
        "name": name,
        "component": component,
        "bytes": row["bytes"],
        "sha256": row["sha256"],
        "url": url,
        "media_type": FORMATS.get(Path(name).suffix, "application/octet-stream"),
        "rights": rights,
    }
    if name == "ro-crate-metadata.json":
        data["media_type"] = "application/ld+json"
    for suffix, payload in PAYLOADS.items():
        if name.endswith(suffix):
            data["payload_media_type"] = payload
            break
    return data


def describe(cat, edition):
    """Derive counts and checksums from the requested edition, including for historical URLs."""
    if cat.release != edition.base:
        raise ValueError("The catalogue and edition belong to different releases")
    with selected(edition):
        places = json.loads((edition.public_data / "place-snapshot-manifest.json").read_bytes())
        supplements = len(snapshot_access.extra_index(cat))
        vocab_count = len(vocabulary_module().list_concepts())
    base_count = sum(cat.statuses.values())
    manifest = cat.manifest()
    coverage = {
        "original_ids": base_count + supplements,
        "base_ids": base_count,
        "base_record_status": dict(cat.statuses),
        "supplement_only_ids": supplements,
        "vocabulary_concepts": vocab_count,
    }
    if edition.original_ids is not None and edition.original_ids != coverage["original_ids"]:
        raise ValueError("Published original-ID count differs from the composite edition")
    base_file = edition.root / "downloads" / "dataset.json"
    base = json.loads(base_file.read_bytes()) if base_file.is_file() else {}
    if base.get("version", edition.base) != edition.base:
        raise ValueError("Base descriptor belongs to another edition")
    distinct = base.get("counts", {}).get("distinct_evidence_rows")
    if type(distinct) is not int or distinct < 0:
        distinct = _evidence_totals(cat.db, edition.fingerprints["catalogue_manifest_sha256"])
    coverage["base_distinct_evidence_rows"] = distinct
    if "evidence" in base.get("counts", {}):
        coverage["base_evidence_occurrences"] = base["counts"]["evidence"]
    return _compose(
        edition.descriptor(),
        base,
        places,
        coverage,
        manifest,
        cat.concordance,
        edition.version_doi,
        edition.deposit,
    )


def static_description(edition_index, discovery_index, staged_edition_folder, *, version_doi=None):
    """Build identical metadata from pinned static components, without a database or HTTP."""
    from hashlib import sha256

    folder = Path(staged_edition_folder)
    counts = edition_index["counts"]
    e = edition_index["edition"]
    if (
        discovery_index["edition"]["id"] != e["id"]
        or discovery_index["total"] != counts["records"]
        or sum((counts["base_entities"], counts["snapshot_only_entities"])) != counts["records"]
    ):
        raise ValueError("Static search and preserved record index disagree")

    def load(name):
        return json.loads((folder / name).read_bytes())

    manifest_bytes = (folder / "manifest.json").read_bytes()
    place_bytes = (folder / "place-snapshot-manifest.json").read_bytes()
    pins = e["source_fingerprints"]
    if (
        sha256(manifest_bytes).hexdigest() != pins["catalogue_manifest_sha256"]
        or sha256(place_bytes).hexdigest() != pins["place_manifest_sha256"]
    ):
        raise ValueError("Static data manifests disagree with the preserved edition")
    manifest, places, base = json.loads(manifest_bytes), json.loads(place_bytes), load("dataset.json")
    if (
        manifest["release"] != e["catalogue"]
        or base["version"] != e["catalogue"]
        or places["version"] != e["place_snapshot"]
        or counts["base_entities"] != base["counts"]["entities"]
    ):
        raise ValueError("Static components belong to different editions")
    stored = base["coverage"]["public"]
    status = {k: stored[k] for k in ("master", "reference_only", "historical_notice") if stored.get(k)}
    if sum(status.values()) != counts["base_entities"]:
        raise ValueError("Base identifier counts are incomplete")
    coverage = {
        "original_ids": counts["records"],
        "base_ids": counts["base_entities"],
        "base_record_status": status,
        "supplement_only_ids": counts["snapshot_only_entities"],
        "base_distinct_evidence_rows": counts["evidence"],
        "base_evidence_occurrences": counts["base_evidence_references"],
        "vocabulary_concepts": discovery_index["vocabularyCount"],
    }
    descriptor = {**e, "original_ids": counts["records"], "checksums": pins}
    return _compose(descriptor, base, places, coverage, manifest, load("external-concordance.json"), version_doi)


def _compose(source_edition, base, places, coverage, manifest, concordance, version_doi=None, deposit=None):
    base_counts = base.get("counts", {})
    for key in ("relationships", "identifiers", "statements"):
        if type(base_counts.get(key)) is int:
            coverage["base_" + key] = base_counts[key]
    if masked := base.get("coverage", {}).get("privacy_masked_person_records"):
        coverage = {**coverage, "privacy_masked_person_records": masked}
    masked_people = base.get("coverage", {}).get("public", {}).get("privacy_masked_person_records")
    if type(masked_people) is int and 0 <= masked_people <= coverage["base_ids"]:
        coverage = {**coverage, "privacy_masked_person_records": masked_people}
    descriptor = {
        key: source_edition[key]
        for key in ("id", "number", "issued", "catalogue", "place_snapshot", "checksums")
    }
    descriptor.update(public_dates(source_edition))
    descriptor["original_ids"] = coverage["original_ids"]
    prefix = ORIGIN + "/version/" + part(descriptor["number"] or descriptor["id"])
    base_component = {
        "id": descriptor["catalogue"],
        "name": "musiXplora",
        "source_snapshot": base.get("source_snapshot"),
        "retrieved_at": base.get("source_retrieval_date"),
        "manifest": prefix + "/downloads/manifest.json",
    }
    if base:
        base_component["description"] = prefix + "/downloads/dataset.json"
    place_component = {
        "id": descriptor["place_snapshot"],
        "retrieved_at": places.get("retrieved_at"),
        "counts": places.get("counts", {}),
        "manifest": prefix + "/downloads/place-snapshot-manifest.json",
    }
    components = {
        "base_catalogue": base_component,
        "place_retrieval": place_component,
        "edition_vocabulary": {
            "sha256": descriptor["checksums"]["vocabulary_sha256"],
            "concepts": coverage["vocabulary_concepts"],
            "url": prefix + "/api/v1/vocab",
        },
    }
    files = []
    for row in manifest["files"]:
        name = row["name"]
        component, rights = "base_catalogue", "catalogue"
        if name.startswith("external-concordance."):
            component, rights = "external_concordance", "concordance"
        elif name.startswith("static-"):
            rights = "package"
        files.append(_distribution(row, component, prefix + "/downloads/" + part(name), rights))
    if any(row["component"] == "external_concordance" for row in files):
        fields = ("title", "version", "doi", "uri", "creators", "license", "rights_uri", "rights_note")
        components["external_concordance"] = {
            "id": concordance["version"],
            "sources": {
                k: {field: source[field] for field in fields if field in source}
                for k, source in concordance["sources"].items()
            },
        }
    for row in places["files"]:
        files.append(
            _distribution(row, "place_retrieval", prefix + "/downloads/" + part(row["name"]), "catalogue")
        )
    if deposit:
        for row in deposit["files"].values():
            files.append(_distribution(row, "complete_edition", row["url"], "package"))
    result = {
        "format": "openMusiXplora-edition-description/1",
        "edition": descriptor,
        "url": prefix + "/api/v1/edition-description",
        "landing_page": prefix + "/downloads",
        "coverage": coverage,
        "components": components,
        "rights_statements": RIGHTS,
        "responsibilities": responsibilities(),
        "distributions": files,
    }
    if version_doi:
        result["version_doi"] = version_doi
    return result


def schema_org(description, lang):
    d = description
    ed = d["edition"]
    base = d["components"]["base_catalogue"]
    src = d["responsibilities"]["source_catalogue"]
    pub = d["responsibilities"]["edition_publisher"]
    contact = d["responsibilities"]["project_contact"]
    result = {
        "@context": "https://schema.org",
        "@type": "Dataset",
        "@id": d["landing_page"],
        "name": "openMusiXplora",
        "identifier": ed["id"],
        "version": str(ed["number"] or ed["id"]),
        "url": d["landing_page"],
        "inLanguage": ["de", "en"],
        "description": (
            "Edition des Leipziger musiXplora-Katalogexports mit ergänzend überlieferten Ortsdaten und kontrolliertem Vokabular."
            if lang == "de"
            else "Edition of the Leipzig musiXplora catalogue export, supplementary place data and controlled vocabulary."
        ),
        "creator": credits_schema()["creator"],
        "publisher": {
            "@type": "Organization",
            "name": pub["name"],
            "url": pub["url"],
            "contactPoint": {
                "@type": "ContactPoint",
                "name": contact["name"],
                "url": contact["url"],
                "email": contact["email"],
                "contactType": "MODAVIS project enquiries",
            },
        },
        "isBasedOn": [
            {
                "@type": "Dataset",
                "name": src["name"],
                "identifier": base["id"],
                "creator": {"@type": "Organization", "name": src["institution"]},
                "url": src["source"],
                **credits_schema()["source"],
            },
            {
                "@type": "Dataset",
                "identifier": ed["place_snapshot"],
                "url": d["components"]["place_retrieval"]["manifest"],
            },
        ],
        "usageInfo": d["landing_page"] + "#rights",
        "distribution": [],
    }
    result.update(dataset_date_fields(ed, lang))
    if d.get("version_doi"):
        result["identifier"] = [ed["id"], d["version_doi"]]
    for f in d["distributions"]:
        result["distribution"].append(
            {
                "@type": "DataDownload",
                "name": f["name"],
                "contentUrl": f["url"],
                "contentSize": str(f["bytes"]) + " B",
                "encodingFormat": f["media_type"],
                "sha256": f["sha256"],
                "usageInfo": d["landing_page"] + "#rights-" + f["rights"],
            }
        )
    return result


def summary_html(d, lang, *, json_link=None):
    """Reusable edition summary, with entirely local content when embedded in static pages."""

    def t(en, de):
        return de if lang == "de" else en

    def number(value):
        return f"{value:,}".replace(",", "." if lang == "de" else ",")

    def link(href, label):
        return '<a href="' + escape(href, quote=True) + '">' + escape(label) + "</a>"

    c = d["coverage"]
    statuses = c["base_record_status"]
    p = d["components"]["place_retrieval"]
    fields = [
        (
            t("Original identifiers in this edition", "Originalkennungen dieser Datenausgabe"),
            c["original_ids"],
        ),
        (t("Identifiers in the catalogue export", "Kennungen im Katalogexport"), c["base_ids"]),
        (t("Of these, master records", "Davon mit eigenem Stammdatensatz"), statuses.get("master", 0)),
        (
            t("Of these, known only from references", "Davon ausschließlich durch Verweise belegt"),
            statuses.get("reference_only", 0),
        ),
        (
            t("Additional IDs in the place retrieval", "Zusätzliche Kennungen aus dem Ortsdatenabruf"),
            c["supplement_only_ids"],
        ),
        (t("Place records in the retrieval", "Ortseinträge im Abruf"), p["counts"].get("places")),
        (
            t("Controlled vocabulary concepts", "Begriffe im kontrollierten Vokabular"),
            c["vocabulary_concepts"],
        ),
        (
            t(
                "Source-row references in the export, including repeat occurrences",
                "Verweise auf Quellzeilen im Export, einschließlich Mehrfachverweisen",
            ),
            c.get("base_evidence_occurrences"),
        ),
        (
            t(
                "Distinct source rows referenced in the export",
                "Verschiedene referenzierte Quellzeilen des Exports",
            ),
            c["base_distinct_evidence_rows"],
        ),
    ]
    if statuses.get("historical_notice"):
        fields.insert(4, (t("Of these, notices for earlier identifiers", "Davon Hinweise zu früheren Kennungen"), statuses["historical_notice"]))
    if "privacy_masked_person_records" in c:
        fields.append((
            t("Person records with birth information withheld", "Personeneinträge mit ausgeblendeten Geburtsangaben"),
            c["privacy_masked_person_records"],
        ))
    base_time = d["components"]["base_catalogue"]["retrieved_at"]
    timing = (
        t(
            "Recorded retrieval date of the catalogue export: ",
            "Dokumentiertes Abrufdatum des Katalogexports: ",
        )
        + str(base_time)
        + "."
        if base_time
        else t(
            "The retrieval date of the original export is unknown.",
            "Das Abrufdatum des ursprünglichen Katalogexports ist unbekannt.",
        )
    )
    if p["retrieved_at"]:
        timing += (
            t(" The supplementary place data were retrieved on ", " Die ergänzenden Ortsdaten wurden am ")
            + display_date(lang, p["retrieved_at"][:10])
            + t(".", " abgerufen.")
        )
    dates = d["edition"]
    if dates.get("source_data_cutoff"):
        timing = (
            t("Release date: ", "Veröffentlichungsdatum: ") + display_date(lang, dates["issued"])
            + t(". The cutoff for the Leipzig musiXplora source data was ", ". Stichtag der Leipziger musiXplora-Quelldaten ist der ")
            + display_date(lang, dates["source_data_cutoff"]) + ". " + timing
        )
    if dates.get("expected_frequency") == "annual":
        timing += t(" Further data editions are expected annually.", " Weitere Datenausgaben sind jährlich vorgesehen.")
    terms = "".join(
        '<p id="rights-' + key + '">' + escape(value[lang]) + "</p>"
        for key, value in d["rights_statements"].items()
    )
    return "".join(
        (
            '<section id="coverage"><h2>',
            t("Scope of the edition", "Umfang der Datenausgabe"),
            "</h2><p>",
            timing,
            '</p><dl class="facts">',
            "".join(
                "<dt>" + label + "</dt><dd>" + number(value) + "</dd>"
                for label, value in fields
                if value is not None
            ),
            "</dl><p>",
            link(
                json_link or d["url"],
                t("Composite edition description (JSON)", "Beschreibung der gesamten Datenausgabe (JSON)"),
            ),
            '</p></section>',
            credits_html(lang),
            '<section id="rights"><h2>',
            t("Terms of reuse", "Nutzungsbedingungen"),
            "</h2>",
            terms,
            "</section>",
        )
    )


def write_static(description, version_dir, *, preview=True):
    """Write an offline-readable copy of the authoritative version-pinned description."""
    dest = Path(version_dir)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "edition-description.json").write_text(
        json.dumps(description, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    for lang, label in (("de", "Beschreibung der Datenausgabe"), ("en", "Edition description")):
        title = label + " · openMusiXplora Portable"
        body = summary_html(description, lang, json_link="./edition-description.json")
        if doi := description.get("version_doi"):
            archive_label = "DOI der Datenausgabe" if lang == "de" else "Data edition DOI"
            body = (
                '<p><a href="https://doi.org/' + escape(doi, quote=True) + '">'
                + archive_label + ' · ' + escape(doi) + '</a></p>' + body
            )
        edition = description["edition"]
        shown = str(edition["number"] or edition["id"])
        bar = ""
        if preview:
            simulated = ORIGIN + "/version/" + part(shown) + "/" + lang + "/downloads"
            bar = (
                '<div class="location"><div class="frame location-inner"><span>'
                + ("Lokale Vorschau" if lang == "de" else "Local preview")
                + " · openMusiXplora Portable</span><span>"
                + ("Simulierte URL" if lang == "de" else "Simulated URL")
                + " · "
                + escape(simulated)
                + "</span></div></div>"
            )
        ld = json.dumps(schema_org(description, lang), ensure_ascii=False).replace("<", "\\u003c")
        (dest / ("edition-description-" + lang + ".html")).write_text(
            '<!doctype html><html lang="'
            + lang
            + '"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'
            + title
            + '</title><link rel="stylesheet" href="./catalogue.css"><body>'
            + bar
            + '<main class="frame"><p><a href="./index.html?view=edition&amp;lang='
            + lang
            + '">openMusiXplora Portable · '
            + ("Datenausgabe" if lang == "de" else "Data edition")
            + " "
            + escape(str(description["edition"]["number"] or description["edition"]["id"]))
            + "</a></p><h1>"
            + label
            + "</h1>"
            + body
            + '</main><footer class="foot"><nav class="frame foot-inner">'
            + legal_links(lang, static=True)
            + '</nav></footer><script type="application/ld+json">'
            + ld
            + "</script></body></html>",
            encoding="utf-8",
        )
