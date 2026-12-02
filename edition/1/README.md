# Data Edition 1 · archive access

The official issue and publication date of Data Edition 1 is **1 December 2026**. Its Leipzig musiXplora source-data cutoff is **13 July 2026**. Later reconciliation and archival processing are documented separately. Further data editions are expected annually. The [edition registration](edition.json) supplies the date used in citations. The native ZIP manifest, Portable range index and frozen component snapshot retain 20 November 2026 as the original technical snapshot date.

The reserved version DOI is `10.5281/zenodo.24567547`. Zenodo record `24567547` holds the version for this edition. The examples below give its planned **public** URLs. Before publication, use the reviewed local files. The release includes the masked base edition `ed-3d4263b7e07af35d2133` and Navigator supplement `nl-5d29b6614a613e13fed8`. Retain both identifiers when documenting an installation.

| Purpose | File in the deposit | How it is used |
|---|---|---|
| Entry point for the deposit | [`ro-crate-metadata.json`](ro-crate-metadata.json) | HDM 1.0.0 root descriptor with formats, fixity and component rights. The [bilingual reader’s guide](START-HERE.md) gives the shortest route to a record. |
| Interoperable record lookup | `hdm-collection-index.jsonl.gz` | Collection Index 1.0.0, derived from the native locator. Match namespace and exact key. The index covers the native JSON for every item. The separately deposited RDF representations are described in the HDM root. |
| Inventory of the release | `EDITION-1-FILES.json` | One entry per payload, with byte length, SHA-256 and provider checksum. The inventory excludes itself and the HDM root. This repository includes a byte-identical [copy](files.json). The [inventory schema](../schemas/deposition-v2.schema.json) describes the format. The downloader [pins both descriptors](descriptor-pins.json) and checks filenames across all three file lists. |
| Exact original ID → individual JSON | `record-locations.jsonl.gz` | Each line gives the case-sensitive ID, entity type, ZIP, literal member path, decoded length and SHA-256. [Locator row schema](record-location.schema.json) |
| Files containing the individual JSONs | `native-manifest.json` | 31 numbered ZIPs at the Zenodo record root. Portable stores the same ZIPs in its edition's `native/` directory. |
| Byte ranges for Portable readers | `index.json` and `records.zip` | Identify compressed blocks for records or evidence. The static viewer can also read detached blocks on its own origin. |
| Individual deposited RDF examples | `edition-snapshot.json` | Names the component ZIP and graph members and gives their checksums. Use the [deposited snapshot](edition-snapshot.json) for Zenodo URLs. A viewer build can carry its own snapshot and component ZIP. |
| Navigator supplement | `navigator-supplement-nl-5d29b6614a613e13fed8.json` | Describes native JSON, CSV and Web Annotation JSON-LD distributions. Join the supplemental records to their Leipzig records by exact ID. [Worked examples](../../ops/reconciliation/EDITION-1-NAVIGATOR.md) |
| Complete static distribution | `openMusiXplora-Portable-GitHub-Pages-Datenausgabe-1-nl-5d29b6614a613e13fed8.zip` | Contains the site at its root. Extract with the [Portable setup command](../../GITHUB_PAGES.md). |

The base export contains 220,042 identifiers. With the additional 962 place records in the separate place snapshot, the individual record files cover 221,004 identifiers. The 72,488 Navigator assignments enrich records already in this total. The base `README.txt` and `SHA256SUMS` describe the original distribution. The edition-wide inventory also covers the later supplement and the final Portable ZIP.

The [HDM implementation and reproduction guide](HDM.md) describes the representations, keys, checksum scopes and validation procedure.

## Three links for the Kinoorgel

The edition record DOI identifies the whole deposition. A complete distribution is retrieved using the record ID and filename. An individual ZIP member adds the literal path inside its containing ZIP. ID `4013925` is an object. Its full native JSON has 465,842 uncompressed bytes and SHA-256 `a286b17d1d48de759d2226769af97750e7f2bf563cbfc81d2a06071cb66e24e8`.

```text
Release inventory
https://zenodo.org/api/records/24567547/files/EDITION-1-FILES.json/content

Kinoorgel · original JSON
https://zenodo.org/records/24567547/files/records-0011.zip/container/records/e1/4013925.json

Kinoorgel · CIDOC CRM Turtle
https://zenodo.org/records/24567547/files/edition-components-ca168f919cebe1332368be0db43299026b460a434f60fea476398d8681bb116a.zip/container/data/cidoc-crm/4013925.ttl
```

The same component ZIP contains `data/modon/4013925.jsonld` (MODAVIS-ON/OMARO). The preserved directory name is `modon`. The deposited native JSON covers every original ID. Other individual graph files can be generated with the supplied exporters. Ordinary HTML links can open verified Zenodo members from any static page. Reading them from JavaScript also depends on the provider's CORS headers. Portable serves its essential files from the same origin.

## Retrieve a different ID

The following commands run from the repository root after publication. Add `--from-dir /path/to/edition-files` to the downloader for an offline copy. Preserve the case, punctuation, and spaces in the identifier. For example, `'c0132 '` includes a trailing space.

```sh
python3 ops/edition_download.py get record-locations.jsonl.gz --output-dir edition-files
python3 -m openmxp_cli archive locate edition-files/record-locations.jsonl.gz 4013925 \
  --sha256 220b97bdd1093b0e8af55387e80e6822f8747337fb5ef9fda59849c18f46f1ba --zenodo-record 24567547
```

The result identifies the ZIP and provides its member URL. If direct member delivery is unavailable, download that ZIP with `ops/edition_download.py get`. With it and the locator in the same directory, extract and verify the individual file with the following command.

```sh
python3 -m openmxp_cli archive member edition-files/record-locations.jsonl.gz 4013925 \
  --directory edition-files --sha256 220b97bdd1093b0e8af55387e80e6822f8747337fb5ef9fda59849c18f46f1ba \
  --output kinoorgel.json
```

Use the [Zenodo plan](zenodo-plan.json) with the post-publication verifier to qualify actual public URLs. Keep the public release inventory and its digest with the deployment receipt. No custom resolver is required for these links.
