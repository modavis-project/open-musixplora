# Edition-scoped linked data

The openMusiXplora exchange profile 1.0.0 defines how to map catalogue records. It uses version 0.1.0 of the MODAVIS Ontology Network (MODAVIS-ON) and version 0.1.0 of OMARO. Data Edition 1 identifies the input data. The catalogue and openMusiXplora Portable use the same mapping. [Exchange profile 1.0.0](https://musixplora.modavis.org/api/v1/ontology-profile/1.0.0) · [English research guide](https://musixplora.modavis.org/version/1/en/guides/linked-data) · [German research guide](https://musixplora.modavis.org/version/1/de/guides/linked-data)

| What the source contains | What the graph records |
| --- | --- |
| Original ID, including case and significant spaces | MODAVIS resource and identifier with the original value. A known person, place or organisation also receives the corresponding MODAVIS class. |
| A relationship row | A first-class catalogue relationship with its endpoints, recorded role or category where available, and edition-specific sources. A missing endpoint retains the original literal. |
| A classification | Catalogue classification with the attested wording, a controlled term where identifiable, and its documentary evidence. |
| A German controlled term | An OMARO label assertion, SKOS-XL label and label profile when the German source form agrees with the preferred label. The attribution is to the Leipzig catalogue. The review status is unreviewed. |
| An actor or action form of a contribution role | A reference to the concept. The occurrence retains its source form, such as *Hersteller* or *Herstellung*. These words describe different uses of the same controlled concept. |
| Documentary evidence | An OMARO evidence occurrence identifies the edition-specific source with the evidential role *documents*. A MODAVIS source resource provides its URI. |
| A dated editorial interpretation | A Web Annotation with its author, date, bilingual text, targets, intermediary record where present, and documentation. |

For example, the relationship from front-scan entry `5419020` to piano roll `4039020` cites export row `d80b9317f24bf9aa08f50d60-138216`. Its historical relationship type is unspecified. The separately authored association of reverse-scan entry `5429020` with the same roll cites four sources, including inventory record `5020359`. [Piano roll graph](https://musixplora.modavis.org/version/1/api/v1/entities/4039020/ontology) · [Editorial annotation](https://musixplora.modavis.org/version/1/api/v1/annotations/2026-11-22-hupfeld-9020)

The MODAVIS 0.1.0 assertion shape specifically requires a musical instrument, the builder relation and an assertion status. An ordinary museum object or a person named in its record supplies insufficient grounds for that assertion. Similarly, Hornbostel–Sachs classification in OMARO requires an evidenced classification system and code. The profile retains the evidence available for the native catalogue category. The full public JSON also contains the external identifiers, descriptions, source-specific fields and historical titles. [MODAVIS Ontology Network release](https://github.com/modavis-project/modavis-ontology-network/releases/tag/0.1.0) · [OMARO release](https://github.com/modavis-project/omaro/releases/tag/v0.1.0)

## Checking a release

The catalogue server and the portable converter use Python's standard library. The independent SHACL check was exercised with RDFLib 7.6.0 and pySHACL 0.30.1. Obtain the two official Git repositories with all release tags. The validator reads shape and ontology files from the pinned commit objects and records their commit IDs. It accepts local JSON-LD files or the URLs for eleven edition 1 examples.

```sh
python3 ops/validate_ontology_profile.py \
  --modavis path/to/modavis-ontology-network \
  --omaro path/to/omaro \
  --edition-one-sample http://127.0.0.1:5487
```

Use a loopback catalogue that serves the corrected edition. Confirm that `/version/1/api/v1/release` responds with `X-Catalogue-Edition: ed-3d4263b7e07af35d2133`. The sample covers persons, a place, organisations, two scan records, a piano roll and its editorial annotation, including two original IDs that differ only in case. The validator merges the eleven graphs and applies both official SHACL releases. It then removes an identifier value, an evidence role and an assertion's source record in three separate copies. Each damaged graph must produce a violation.

The corpus check generates a graph for each original ID, streaming the record and evidence blocks from the portable archive alongside its checksummed index. It checks the source and target references, classifications, documentary evidence and German source labels. The results count occurrences in record views. A relationship may occur in the views of both participants.

```sh
python3 ops/qualify_ontology_corpus.py path/to/archive/portable/index.json \
  --index-sha256 5d7a352d0e4f387febc55802e4ab87fab92fbda9fe62a7fbe99d3fb9eba5d4cd
```

Keep the archived `records.zip` next to `index.json` for this command. The digest applies to Data Edition 1 with fingerprint `ed-3d4263b7e07af35d2133`. Check each edition against its independently recorded index digest. The SHACL sample assesses the exchange graph according to its stated scope. Separate checks cover native record preservation and bulk distributions.

### Data Edition 1 qualification on 30 November 2026

The structural check examined 221,004 records. It reconciled 722,022 relationship occurrences, 354,293 classifications, 1,529,080 evidence occurrences and 386,765 source-label assertions. It verified 678,488 distinct referenced evidence rows, 18 source places and 629 distinct German preferred labels. Three unresolved endpoint occurrences retain their source literals. The updated checker uses the same full statement and identifier collections as the RDF exporter. It checks 337 classifications beyond those included in the compact record profiles.

Eleven numbered API responses identified `ed-3d4263b7e07af35d2133` in the edition header. The merged exchange graphs contained 3,723 distinct RDF triples and passed the pinned MODAVIS Ontology Network and OMARO shape sets with zero violations. Each of the three deliberately damaged graphs triggered one violation.

Both direct Kinoorgel graphs contained all 863 mapped relationships and matched the bytes generated offline from Portable. The exchange graph contained 13,083 RDF triples and passed both pinned shape sets. The CIDOC CRM graph contained 12,127 RDF triples and was parsed as Turtle.

## Downloadable record graphs

Each numbered edition offers two file representations. For the Kinoorgel (original ID `4013925`), their paths are:

| Representation | Canonical path in edition 1 |
| --- | --- |
| openMusiXplora exchange graph (JSON-LD), using MODAVIS-ON and OMARO | `/version/1/data/modon/4013925.jsonld` |
| openMusiXplora mapping to CIDOC CRM 7.1.3 (Turtle) | `/version/1/data/cidoc-crm/4013925.ttl` |

Each file contains all assertions mapped by its profile for that entry, with edition-specific evidence. The JSON-LD file includes its context and the Turtle file declares its namespaces. The archival record bundle supplies the full public descriptive text, technical metadata, identifiers and evidence inventory. Plain `Accept: application/ld+json` selects the basic catalogue description using Schema.org. For the exchange graph, use the explicit `/modon` suffix or request JSON-LD with the profile URI. The `/api/v1/entities/{id}/ontology` endpoint serves the exchange graph in pages through `hydra:next`. Both the direct mapped graphs and the archival bundle can be read offline.

The original ID, with its exact spelling, identifies the subject at `https://musixplora.modavis.org/id/4013925`. The numbered Turtle file is a separate `E31 Document`. Its `P70 documents` link leads to the subject. For the Kinoorgel, the catalogue gives the category *Musikinstrument* (work form `3.1.`) and the Leipzig museum inventory number *MIMUL 3925*. This combination supports `E22 Human-Made Object`. The file cites the evidence for both criteria. An object entry with evidence for only one criterion keeps the general class `E1 CRM Entity`. The exchange graph retains the classification’s catalogue wording and vocabulary IRI. [CIDOC CRM 7.1.3](https://cidoc-crm.org/html/cidoc_crm_v7.1.3.html)

The Turtle file represents catalogue assignments using `E13 Attribute Assignment`. Its `P140 assigned attribute to` points to the recorded subject, and `P141 assigned` to the recorded object, where available. An unresolved endpoint retains its original text. The source proposition preserves the role, direction code, vocabulary term and documentary references. For a classification with an identified concept, `E17 Type Assignment` records the subject and the assigned type. Editorial annotations retain their authorship, dates, targets and evidence. A general catalogue association provides no basis for a specific claim about manufacture, ownership or depiction.

A downloaded Portable edition can generate the same files from its verified blocks. Run the converter in the directory containing the software, substituting the local edition directory as needed.

```sh
python3 graph_distributions.py /path/to/version/1 modon 4013925 > 4013925.jsonld
python3 graph_distributions.py /path/to/version/1 cidoc-crm 4013925 > 4013925.ttl
```

Use `--index-sha256` to check the edition against an independently obtained index digest. Quote identifiers with spaces. `export_records()` also reads an entire edition sequentially and yields one pair of original ID and file content at a time. This supports future archive production without storing the whole edition in memory. A previewed future edition number in a presentation illustrates the URL pattern. Published files always bind to the data and editorial annotations of an actual numbered edition.

The earlier test package qualification parsed both RDF distributions of six records with RDFLib. The Kinoorgel example had all 863 source relationships in both mappings. The museum record (`3000335`) had 39,985 relationships and its two files measured approximately 69 MB and 62 MB. This illustrates the operating cost of generating graphs for records with many relationships.

### Preparing a full static host

A host which accepts generic redirects to the direct graph paths needs both ordinary files for **every** original ID. The compact GitHub Pages build includes direct RDF downloads for selected records and an offline converter for every record. Publishing direct graph files for all records requires a separate build on a host with sufficient storage. Use a fresh destination on a case-sensitive volume and an independently recorded SHA-256 value for the source edition’s `index.json`.

```sh
python3 materialize_graph_files.py build /edition/version/1 /staging/data \
  --index-sha256 "$INDEX_SHA256" --min-free-gib 35
python3 materialize_graph_files.py verify /edition/version/1 /staging/data \
  --index-sha256 "$INDEX_SHA256"
```

The reserve applies to the selected output volume. The builder reads one record at a time. It writes the files under `modon/` and `cidoc-crm/` with the original ID as the literal filename stem. Public links percent-encode the ID. The coverage manifest binds the source index and the separately dated editorial inventory by SHA-256. These values can also be checked against the frozen edition snapshot. Each `graph-files.ndjson.gz` inventory row gives the ID, byte length and SHA-256 of both representations. Verification checks the exact order and count of source IDs and compares every hosted file with a fresh projection of the pinned source. A complete tree becomes visible only after verification succeeds. An existing output directory, a filename collision or insufficient space stops the build. Once a host serves the verified tree under `/version/1/data/`, test its case-sensitive paths, percent-decoding, content types and responses before selecting it as a target for generic graph redirects.
