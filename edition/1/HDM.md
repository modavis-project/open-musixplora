# Archive structure and reproducible retrieval

The version DOI `10.5281/zenodo.24567547` identifies Data Edition 1. Its top-level `ro-crate-metadata.json` describes the deposited files, their rights and their relationships. A copy of the descriptor and an independent file containing its SHA-256 are distributed with this repository. [Edition archive guide](README.md) · [Descriptor pins](descriptor-pins.json)

The root identifies Dominik Ukolov (Digital Humanities, Friedrich-Schiller-University Jena) as the creator of this preservation edition. The graph node `#leipzig-musixplora` credits Josef Focht as editor of the original project and 51 people as contributors. The names come from the Leipzig editorial register (F39) and the project directory entry for musiXplora. The node for the 2022 directory entry records its own list of twelve team members under `mentions`. Verified authority and musiXplora identifiers link to the corresponding people. [Leipzig project directory](https://fdhl.info/dh-projekte/)

## Release dates and source coverage

Data Edition 1 has one official issue and publication date, **1 December 2026**. The HDM root records it in `datePublished` and `dct:issued`. The cutoff for the original Leipzig musiXplora source data is **13 July 2026**. In the HDM graph, the root and edition link to a `PropertyValue` with `propertyID` equal to `source_data_cutoff`. The edition series records its expected annual frequency in `dct:accrualPeriodicity`, using the [EU annual frequency term](http://publications.europa.eu/resource/authority/frequency/ANNUAL).

The file inventory records the same values in `edition.issued`, `source_data_cutoff` and `expected_frequency`. The frozen native manifest, range index and component snapshot retain 20 November 2026 as their internal snapshot date. Those original values are used to verify the preserved components. Individual evidence, annotations and external concordances retain their own dates.

## Start with the descriptor

1. Obtain the descriptor for the exact version. Its public file endpoint is `https://zenodo.org/api/records/24567547/files/ro-crate-metadata.json/content`. Check its SHA-256 against a trusted copy of `descriptor-pins.json`.
2. In `@graph`, find `./`. Its `hasPart` lists every top-level file except the descriptor. Its `mainEntity` leads to the native JSON representation. The other representations have type `hdm:Representation`, a subject in `about`, and a deposited entry file in `mainEntity`.
3. Follow the native representation to `hdm-collection-index.jsonl.gz`. Check its **stored** byte length and SHA-256 against the `File` node before decompressing. The index node's `about` lists the 31 permitted ZIPs. Its `conformsTo` identifies Collection Index 1.0.0. A native ZIP has `hdm:inventory` set to `opaque` because the secondary index enumerates its members.
4. Read the UTF-8 NDJSON in order, keyed by `(namespace, id)`. The namespace is `https://musixplora.modavis.org/id/`. It identifies the original musiXplora naming scheme. Match the ID literally. Decode the gzip once. Verify the complete carrier against its descriptor hash, extract the member under its exact decoded name, then verify the **uncompressed** length and SHA-256 against the row. This works offline using normal gzip, ZIP and SHA-256 implementations.

The native locator retains the source class in `type`, for example `Object`. The Collection Index row schema defines six fields for a whole ZIP member. For type filtering, join the two indexes on the exact identifier. The Portable range index `index.json` continues to address compressed blocks for its own reader. `EDITION-1-FILES.json` describes file distributions. These indexes have different lookup keys and serve different readers.

### Kinoorgel, object 4013925

```json
{
  "namespace": "https://musixplora.modavis.org/id/",
  "id": "4013925",
  "carrier": "records-0011.zip",
  "member": "records/e1/4013925.json",
  "memberBytes": "465842",
  "memberSha256": "a286b17d1d48de759d2226769af97750e7f2bf563cbfc81d2a06071cb66e24e8"
}
```

The edition-specific HTML and API use the same source ID. To cite an archived file, give the version DOI, identifier, representation and member path. The published native JSON can also be downloaded directly from Zenodo using the archive name and member path recorded for that ID. The [archive guide](README.md#retrieve-the-kinoorgel-in-three-formats) gives the checked routes for native JSON and the two deposited RDF examples. Encode the carrier as one URL segment and each literal member-path segment separately. [Kinoorgel edition page](https://musixplora.modavis.org/version/1/en/id/4013925) · [Edition API](https://musixplora.modavis.org/version/1/api/v1/entities/4013925)

## Linked Data and rights

| Representation | Deposited entry |
| --- | --- |
| Relationships across the source catalogue | `relationships.nt.gz`, gzip-compressed RDF N-Triples |
| MODAVIS Navigator reconciliation | `nl-5d29b6614a613e13fed8.jsonld.gz`, gzip-compressed Web Annotation JSON-LD |
| Kinoorgel in CIDOC CRM | `data/cidoc-crm/4013925.ttl` in the component ZIP |
| Kinoorgel in MODAVIS-ON / OMARO | `data/modon/4013925.jsonld` in the same component ZIP |
| Vocabulary in Portable | `vocabulary.json` lists terms. Portable contains 1,467 individual SKOS / SKOS-XL JSON-LD files under `version/1/vocabulary-graphs/`. |
| Sample profiles in Portable | Ten `version/1/samples/*.profile.jsonld` files, including `4013925.profile.jsonld` |

The component ZIP is `edition-components-ca168f919cebe1332368be0db43299026b460a434f60fea476398d8681bb116a.zip`. HDM inventories each of its members. Each Kinoorgel representation has its own entry node with `hdm:memberPath`, parent ZIP, media type, decoded size and digest. JSON-LD contexts, graph profiles and exporters are also preserved there. Additional entity graphs can be produced using these exporters. The edition contains native JSON for every indexed ID.

The Portable ZIP is checksummed as a single file. To locate a vocabulary graph inside it, hash the exact relative `id` value from `vocabulary.json` as UTF-8 and append `.jsonld`. For `/vocab/relationship-type/7`, the member is `version/1/vocabulary-graphs/65ec069d586480f2b9dfad9fe4bade42e0f1f7967baf1a4df127f836c2379673.jsonld`. These members are covered by the Portable ZIP checksum. The HDM Collection Index convention here applies to native records only.

The root points to the edition's component-specific terms. Catalogue metadata and descriptive text are cleared for redistribution. Source works, geographic authorities, credited images and audio retain their individual terms. The concordance and Navigator rights nodes lead to source credits and the deposited manifests. Project-owned software is licensed under Apache-2.0. [Media credits](../../web/MEDIA-CREDITS.md) · [Navigator supplement](../../ops/reconciliation/EDITION-1-NAVIGATOR.md)

## Rebuild and verify

Use Python 3.11 or later. The optional dependency pins the reference implementation to the commit of release v1.0.2. The contracts are HDM profile 1.0.0 and Collection Index 1.0.0. Their schemas, contexts and SHACL shapes are bundled with that implementation. The web server and Portable have no runtime dependency on HDM. [HDM specification](https://modavis-project.github.io/heritage-deposit-manifest/1.0/) · [Collection Index specification](https://modavis-project.github.io/heritage-deposit-manifest/collection-index/1.0/) · [Reference release](https://doi.org/10.5281/zenodo.24748435)

From the repository root, provide a read-only directory containing the exact 66 payloads listed in the first two groups of the current inventory, or the complete 70-file deposit. The output must be a new sibling directory. The operation reads the original files, verifies their hashes and produces a complete candidate. Allow space for a second copy if hard links are unavailable.

```sh
python3 -m venv .venv-hdm
. .venv-hdm/bin/activate
python -m pip install -r ops/requirements-hdm.txt
python -m ops.prepare_hdm /path/to/edition-files /path/to/new-candidate \
  --inventory edition/1/files.json --start-here edition/1/START-HERE.md \
  --publication-date 2026-12-01
hdm verify /path/to/new-candidate
hdm collection verify /path/to/new-candidate hdm-collection-index.jsonl.gz
hdm collection lookup /path/to/new-candidate hdm-collection-index.jsonl.gz \
  https://musixplora.modavis.org/id/ 4013925 --output /path/to/kinoorgel.json
```

`--publication-date` defaults to the official release date of Edition 1. The build also verifies the date in the deposited `edition.json`. Use the Edition 1 component files that match the checksums in this repository's current `edition/1/files.json`.

The producer validates the native locator, counts by carrier and record family, each source checksum, the complete component ZIP and SHACL. The standalone collection verification reads all 221,004 native members. For edge-case coverage, repeat `lookup` with `B2817`, `b2817` and `'c0132 '` and verify distinct bytes. A missing ID must fail. `B2817` resolves to `records/3f/~4232383137.json` in `records-0022.zip`. Lowercase `b2817` resolves to `records/9f/b2817.json` in `records-0023.zip`. The trailing-space key in that second ZIP resolves to `records/40/~633031333220.json`.

The order of generation prevents circular hashes. First freeze the carriers and native locator, then write the compressed HDM Collection Index. Next write inventory revision 2, including the index and `START-HERE.md` under `preservation_files`. The inventory explicitly excludes itself and the HDM root. Finally write the HDM root covering every payload, including that inventory. Record the descriptor digest outside the deposit in `edition/1/descriptor-pins.json`. Check the published Zenodo listing and bytes independently before enabling member links. The reserved DOI and Edition 1 citation routes are independent of this inventory revision.
