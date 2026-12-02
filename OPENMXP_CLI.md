# openmxp-cli

`openmxp-cli` is the terminal interface for openMusiXplora. Use it to query a specific data edition, retrieve an individual file from an archive, rehearse a Portable website, or prepare an application update. It requires Python 3.11 or later and has no third-party runtime dependencies.

## Installation and interactive console

From the openMusiXplora source checkout:

```sh
python3 -m openmxp_cli
# For a local installation in an isolated environment
pipx install .
openmxp-cli
```

The console starts in the current data edition. Use `menu` to view the workflows, `edition 1` to select Datenausgabe 1, and `profile local` to work with a server listening on loopback port 5487. `find` offers record type and combined filters before opening a numbered result. `inspect` selects a representation for a known ID. `fetch` retrieves a record or source reference from a Portable archive. `setup` guides local previews and update planning. Other commands accept the same options as the batch interface. Tab completes commands and options where terminal completion is available.

Set `OPENMXP_BASE_URL` or pass `--base-url` to use a different HTTPS origin or loopback preview. To run setup commands from an installed copy, set `OPENMXP_PROJECT_ROOT` to the application checkout or specify `static --project-root PATH` or `server --project-root PATH` before the subcommand. Data and the web application are supplied separately from the CLI installation.

Run `openmxp-cli endpoints` for the public API, the reserved Zenodo record, and the authentication methods. The catalogue is public. Zenodo draft reads use `ZENODO_API_KEY` and require `--draft`. VPS diagnostics and staging use the local `ssh modavis` configuration. The CLI contains no publish, activate, or W3ID submission command.

## Find and retrieve specific data

```sh
openmxp-cli --edition 1 search Busoni --type Person --param has=identifiers
openmxp-cli --edition 1 record b2834 --section relationships --output busoni-relations.json
openmxp-cli --edition 1 record 4013925 --complete --output kinoorgel-profile.json
openmxp-cli --edition 1 record 4013925 --format cidoc-crm --output kinoorgel.ttl
openmxp-cli --edition 1 record 4013925 --format modon --output kinoorgel.jsonld
openmxp-cli --edition 1 vocab relationship-type 7 --format jsonld --output relationship-7.jsonld
openmxp-cli --edition 1 query people --param scheme=GND --param value=118505521
openmxp-cli --edition 1 download README.txt --output edition-readme.txt
```

The format selector `modon` uses the application's existing URL for the MODAVIS Ontology Network and OMARO representation. `schema` retrieves the API contract and `description` gives the selected edition's sources, coverage and rights. `places` queries the supplementary place retrieval and `assertions` retrieves documented links between two original IDs. Identifiers keep their case, punctuation and spaces. Quote IDs with spaces. JSON is emitted to stdout unless redirected or saved with `--output`. The CLI refuses to overwrite existing files.

`record --complete` assembles the profile, relationships, statements, identifiers and evidence from paginated API responses. The result includes the data edition fingerprint and a `complete` flag. Inspect each collection's `next` field after a bounded retrieval. For an edition's exact archived record bytes, use the archive commands.

```sh
openmxp-cli archive get /path/to/index.json 4013925 --raw --output kinoorgel-archived.json
openmxp-cli archive locate /path/to/record-locations.jsonl.gz 4013925 --sha256 "$LOCATOR_SHA256"
openmxp-cli archive member /path/to/record-locations.jsonl.gz 4013925 \
  --sha256 "$LOCATOR_SHA256" --directory /path/to/native --output kinoorgel-native.json
openmxp-cli archive component /path/to/edition-snapshot.json data/cidoc-crm/4013925.ttl \
  --sha256 "$SNAPSHOT_SHA256" --output kinoorgel-archived.ttl
openmxp-cli archive zenodo-files --draft
```

For Edition 1, the Kinoorgel's original ID is `4013925`. Its locator identifies `records-0011.zip` and member `records/e1/4013925.json`. The CLI verifies the uncompressed bytes against the locator. Obtain the expected locator, snapshot and Portable index SHA-256 values from the corresponding verified edition receipt. A remote index requires an independently known digest. Portable supports HTTP range reads or companion static blocks via `--detached`. For Portable range archives, use `--full-download-limit BYTES` to allow a complete ZIP download. See the [archive formats and Zenodo handover](ops/ZENODO_DIRECT_ACCESS_HANDOVER.md).

For a deposited graph, add `--zenodo-record 24567547` to the `archive component` command above. If Zenodo cannot serve the individual member, the CLI retrieves the snapshot’s named component ZIP (285,055 bytes in Edition 1). This fallback accepts a ZIP of at most 32 MiB and checks its length and SHA-256 before opening it. The CLI then verifies the exact member path, decoded length and SHA-256 before writing the output.

Edition 1 has Zenodo draft record `24567547` and reserved version DOI `10.5281/zenodo.24567547`. Anonymous Zenodo member access depends on publication and verification against that version's final archive names and manifest. Local and Portable archive access can be used before then.

## Set up openMusiXplora Portable

Restore the complete Edition 1 GitHub Pages site from the reviewed local ZIP and open the project preview. In the interactive console select `setup` → `6`.

```sh
openmxp-cli static restore dist/portable --from-dir /path/to/edition-1-files
# Alternatively, supply the ZIP directly
openmxp-cli static restore dist/portable-copy --archive /path/to/final-portable.zip
openmxp-cli static serve dist/portable
```

Open [the Portable preview](http://127.0.0.1:5522/open-musixplora/). After the edition is public, `openmxp-cli static restore dist/portable-public --public-links` retrieves the fixed version from Zenodo and verifies the direct archive links. Each restore uses a new destination directory. The edition fingerprint, original ZIP checksum and supplement revision come from this checkout.

For a source rebuild or additional verification:

```sh
openmxp-cli static plan
openmxp-cli static init /path/to/sealed-edition /path/to/portable-archives /path/to/new-site \
  --scratch /path/to/working-volume --index-sha256 "$INDEX_SHA256"
openmxp-cli static serve /path/to/site --port 5522
openmxp-cli static check /path/to/site --edition-id ed-3d4263b7e07af35d2133 \
  --index-sha256 "$INDEX_SHA256" --navigator-revision nl-5d29b6614a613e13fed8 \
  --base-url http://127.0.0.1:5522/open-musixplora/ \
  --record 4013925
```

`static init` estimates peak working space and prints the build plan. Add `--execute` to build. If verified staged downloads and discovery files are already available, use `static build`. Use `static package` for a verified transport ZIP. Publish the qualifying files through the GitHub Pages workflow documented in the [Portable hosting guide](GITHUB_PAGES.md). The published site is subject to GitHub's 1 GB limit. Test the extracted site size and verify the project subpath over HTTP. [GitHub Pages limits](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits)

## Set up a local server and prepare a VPS update

Use the reviewed local deposit files to restore the complete server data directory. In the interactive console select `setup` → `7`.

```sh
openmxp-cli server restore /path/to/new-server-data --from-dir /path/to/edition-1-files
```

After publication, omit `--from-dir` to retrieve the pinned Zenodo files anonymously. Add `--bind-zenodo` to qualify archive links. The [server setup guide](SERVER.md) explains how to start Compose or the Python server with the resulting edition registry, visualization indexes and Navigator supplement.

```sh
openmxp-cli server check-release /path/to/retained-release --full
openmxp-cli server preview /path/to/retained-release --registry /path/to/editions
openmxp-cli --profile local --edition 1 status
openmxp-cli server preflight
openmxp-cli server plan-update
openmxp-cli server stage --reuse-bundle "$BUNDLE_DIGEST" \
  --expected-edition ed-3d4263b7e07af35d2133 --public-data /path/to/reviewed-place-snapshot
```

Run the preview and its checks in separate terminals. The supplied registry selects numbered URLs. Standalone preview mode is available without it. Full release verification reads all distributions and reconstructs the SQLite data, so allow adequate working space.

`server preflight` reads public service health, the running openMusiXplora replicas, CPU load and pressure, and free disk space over SSH. Review CPU pressure separately before starting a build. `server stage` reports its command by default. With `--execute`, it stages and checks a candidate via SSH with the existing `--no-start` deployment option. The production route remains with the active pair while the candidate is prepared.

For an application-only rollout, retain the sealed data edition. Verify the operator's bundle and build receipts, run the tests off-host, and reuse the existing VPS bundle. If the corresponding receipts are available, pass `--runtime-base` and `--delta-from` to reduce rebuild and transfer work. Wait for adequate CPU headroom before staging on the VPS. The shared disk must retain at least 8 GiB free. During the separately authorized rollout, probe both candidate replicas and the test route before switching. Check the numbered JSON, HTML, ontology and citation links and the neighbouring services. Keep the previous routing receipt and bundle available for rollback. Stop the displaced pair after draining it. [Operations runbook](ops/README.md)
