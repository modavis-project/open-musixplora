# Numbered representations and independent access

The catalogue, its archival JSON and its RDF files use the same original identifiers. A numbered catalogue link selects the scholarly edition. A file checksum identifies the precise bytes in a package revision. The frozen inventory records which editorial annotations and graph software accompany the edition. Further data editions are expected annually. Issue another number when the research data change.

## One instrument, four machine representations

The Leipziger Kinoorgel has original ID `4013925` and inventory number MIMUL 3925. The following routes are relative to the catalogue origin. The implemented first edition is numbered 1.

| Request | Representation |
| --- | --- |
| `/version/1/id/4013925` in a German browser | A redirect leads to `/version/1/de/id/4013925`. |
| `/version/1/id/4013925/json` | API entity with the original ID at the top level and links to its four collections. |
| `/version/1/id/4013925` with `Accept: application/ld+json` | Basic catalogue description using Schema.org. Portable includes the edition context for offline RDF processing. |
| `/version/1/id/4013925/modon` | openMusiXplora exchange graph using the MODAVIS Ontology Network (MODAVIS-ON) and OMARO at `/version/1/data/modon/4013925.jsonld`. |
| `/version/1/id/4013925/cidoc-crm` | CIDOC CRM mapping at `/version/1/data/cidoc-crm/4013925.ttl`. |
| Archived record | `records-0011.zip`, member `records/e1/4013925.json`. Its `profile` and embedded collections support independent recovery. |

The exchange and CIDOC CRM files contain all 863 reported relationships in their respective mappings. The stable subject IRI is `https://musixplora.modavis.org/id/4013925`. The CRM graph classifies that subject as a human-made object. The versioned graph document has its own IRI. The paginated exchange API endpoint ending in `/ontology` returns links to later pages through `hydra:next`. Generating graphs for records with many relationships takes more memory. Each application process permits one graph build at a time and gives competing requests HTTP 503 with `Retry-After`.

## Preparing a static target

1. Assemble a fresh numbered Portable directory from the retained release and its verified source-index digest. It contains the record viewer, evidence, the typed ZIP-member index, vocabulary, graph exporter, annotation versions and edition snapshot.
2. Start a loopback catalogue on the same edition. Build API files beside the edition's `record.html`. Use `--id` once per original ID for a selection. Spaces and letter case are significant.

   ```sh
   python3 ops/export_api_snapshot.py "$edition_dir/representations" \
     --source http://127.0.0.1:5523 --edition 1 --attach \
     --id 4013925 --id s4164 --id 'c0132 ' --id B2817 --id b2817
   ```

   For a full build, supply `--locations "$edition_dir/record-locations.jsonl.gz"` and the independently recorded `--snapshot-sha256` in place of the IDs. The exporter checks the source fingerprint, expected record count and locator digest. Use a new destination with sufficient capacity for millions of static files. Link the resulting directory to the edition only after a completed build. Allocate space for older editions, filesystem metadata and a working copy when qualifying a host.
3. Each exported API entity has the original top-level fields, four collections and static pagination. Each file contains links relative to its own location. In a selection, references to related entities outside that selection open their Portable catalogue record. Citation IRIs and third-party authority IDs retain their canonical addresses. The API directory index identifies the available records and representations. The manifest includes checksums. Search parameters and arbitrary projections remain functions of the live application.
4. To build the separately addressable complete named graphs on a suitable filesystem, use `materialize_graph_files.py build` and `verify` with the reviewed source index. The static gate verifies the encoded path, edition, collection coverage, content and MIME before broad redirects are enabled. The downloadable graph exporter can also reconstruct an individual entry offline from the edition files.
5. Capture a source reference using `ops/verify_api_snapshot.py capture --help`. Run the verifier's `verify` command with that reference and only the static origin accessible. Check the numbered HTML pages in both languages, one unknown ID, the whitespace and case examples, evidence links and the original RDF identity. Run the Apache rehearsal against the actual serving origin.

## Switching the destination and restoring service

The proposed W3ID namespace is `https://w3id.org/musixplora/`. On a normal request W3ID returns a Location header with HTTP 303. The client then requests the file or catalogue page from that location. A numbered request retains its edition. The rules preserve the originally encoded ID segment. A graph suffix such as `/modon` points directly to the file. A web server serving ZIPs cannot resolve an arbitrary catalogue ID by itself.

Prepare a reversible resolver configuration with `ops/render_static_fallback.py`. Its inputs include the approved Portable index digest, the versioned static origin, the local API manifest and its intended hosting path. Include each retained edition. For a complete edition use the [static fallback guide](STATIC_FALLBACK.md) to prepare and verify the case-sensitive original-ID aliases and the complete graph tree. Four generic rules can then serve the four machine formats across the edition. The generated pair keeps the primary and independent target rules. `ops/check_static_fallback.py` starts a loopback Apache instance, follows responses through to their bytes and restores the original rules. Missing machine representations return an error. The ordinary static viewer can display its own diagnostic for an unknown ID.

In a public incident the catalogue operator verifies the problem from outside the primary host, tests the independent origin, then requests the reviewed W3ID rule change. The operator checks MIME, exact ID, release, language and selected hashes at the public URL. To restore normal service, repeat the checks against the recovered origin, revert to the saved primary rules and repeat the external probes. The edition register and previous numbered URLs must survive both changes. Use the technical operator and a named deputy with independent access to both the namespace repository and the recovery copy. The project owner should record those assignments before registration. A four-hour response during staffed hours is a planning target for triage and preparation. The external W3ID review and propagation time still needs to be measured. The local exercise measures correctness, not a public recovery SLA.

## Deposit and publication

Use one Zenodo version per issued scholarly edition. `edition-snapshot.json` identifies the exact distribution components and immutable editorial annotations. `record-locations.jsonl.gz` contains the original ID, type, logical ZIP, member path, byte count and digest. Locate the member in that edition. Filenames can differ in later editions. Supply the actual Zenodo version record ID, version DOI and verified filename mapping after deposit. Keep the normal archive download alongside a tested single-member download. In-page display across origins depends on the actual file response and its CORS headers. Browser navigation and offline extraction work independently of browser-side cross-origin reads.

A public rollout requires the independent host and quota, real-path/MIME tests and a reviewed edition deposit. Continuous availability of search and arbitrary REST queries requires a second API instance on an independent host. The local proof and portable package can be shown before those services are commissioned.
