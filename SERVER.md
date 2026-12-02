# Running the Edition 1 server

The server provides bilingual HTML, paginated API responses, combined database searches, evidence, linked-data exports and visualizations. It reads a local copy of the public edition. The application does not need Zenodo, a network database or a Navigator service to answer a catalogue request.

## Prepare the data once

Use Python 3.11 or later with SQLite FTS5 on Linux or macOS. The container uses Python 3.13. Choose a new directory on a volume with enough space for the compressed distributions, the 2.44 GB decoded SQLite catalogue and the generated search and visualization indexes. The verified Edition 1 installation occupies 5.38 GB. Preparation also needs temporary space for its indexes. With the default reserve of 8 GiB, the installer requires about 14.8 GiB free before the bulk transfer. For a small production VPS, build on a separate machine and transfer the completed `server-data` directory to the host before starting the container.

While the Zenodo record is private, use a flat directory of verified Edition 1 deposit files supplied by the release owner. Run from the repository root.

```sh
python3 ops/prepare_server.py /path/to/server-data --from-dir /path/to/edition-1-files
```

Once the record is published, omit `--from-dir` to retrieve the inputs anonymously from Zenodo record `24567547`. The installer pins the record inventory, verifies the size and SHA-256 of every input, and checks the uncompressed SQLite database against its own digest. Its edition descriptor and aggregate privacy indicator must agree with the released edition. The base manifest identifies the downloadable catalogue distributions. The installer also retrieves the numbered edition descriptor, place snapshot and vocabulary, plus the Navigator supplement manifest and its gzip JSON. An offline input directory may contain all 67 deposited files. The server requires only this subset. [Edition 1 inventory](edition/1/files.json)

The installer reconstructs the numbered edition register, restores all Navigator assignments, and builds the full-text, relationship, event, structured-search and sound-coverage indexes. It prepares the output beside the destination and renames it into place after verification. An existing installation remains intact on retry. For the public archive binding, use the verification step below after publication.

## Start a single host

```sh
export OPENMXP_DATA_DIR=/path/to/server-data
docker compose -f compose.server.yaml up --build -d --wait
python3 ops/check_server_edition.py --origin http://127.0.0.1:5487 --research-indexes
```

The HTTP listener binds to loopback. `OPENMXP_PORT` changes port 5487. Configure the site's HTTPS reverse proxy to forward requests to this listener. The container runs as UID 10001, mounts the edition read-only and uses a small temporary filesystem. Its health check requires the final Edition 1 Navigator revision. The check command reads the numbered JSON, both language versions, an original ID with a trailing space, a linked place, a person with a separate Navigator profile and a person with a register entry only. It also checks the publicly documented aggregate of 22 masked person records.

For deployment behind the existing two-replica reverse proxy, use the [operator guide](ops/README.md) and its separate Compose file. `OPENMXP_SSH_HOST` selects the SSH alias and `OPENMXP_VPS_ROOT` selects the absolute remote directory. When using `ops/stage.py`, set `OPENMXP_NAVIGATOR_LINKS` to the prepared `navigator-links` folder and pass the retained edition's `public-data` and the generated `visualization-data` to the build. Check both replicas before changing the public route.

## Run directly with Python

```sh
export OPENMXP_DATA_DIR=/path/to/server-data
export OPENMXP_NAVIGATOR_LINKS="$OPENMXP_DATA_DIR/navigator-links"
export OPENMXP_VISUALIZATION_DATA="$OPENMXP_DATA_DIR/visualization-data"
export OPENMXP_REQUIRE_EDITION_ONE=1
python3 server.py --host 127.0.0.1 --port 5487 \
  --archives "$OPENMXP_DATA_DIR/editions" \
  --release "$OPENMXP_DATA_DIR/editions/ed-3d4263b7e07af35d2133"
```

For example, `/version/1/en/id/b3875` opens the Bédos de Celles record in the first edition. `/version/1/api/v1/entities/b3875` includes its original MODAVIS identifier and verified Navigator person profile. `/version/1/api/v1/edition-description` gives the coverage and checksum references.

## Bind the published Zenodo DOI

When the record is public, verify the release from the host where the prepared archive is writable, then restart or allow the edition register to refresh. This command makes public HTTP reads and updates the **local** register. `bind-zenodo` checks the version DOI, public index, complete archive and edition identity before enabling the citation binding.

```sh
python3 ops/publication.py bind-zenodo "$OPENMXP_DATA_DIR/editions" ed-3d4263b7e07af35d2133 \
  --record-id 24567547 --version-doi 10.5281/zenodo.24567547 \
  --index-sha256 5d7a352d0e4f387febc55802e4ab87fab92fbda9fe62a7fbe99d3fb9eba5d4cd
```

Then enable verified individual JSON downloads and graph copies for the existing installation. The binder tests a native JSON member in each of the 31 archives. It retrieves both Kinoorgel graphs from the complete Zenodo component ZIP and verifies their decoded lengths and SHA-256 values. The numbered server RDF URLs serve these archived bytes. The record page and API also give the source ZIP and exact member path. Direct Zenodo RDF member delivery can be tested explicitly with `--direct-rdf-members`.

```sh
python3 ops/bind_server_members.py "$OPENMXP_DATA_DIR/editions/ed-3d4263b7e07af35d2133"
```

A new installation after publication can perform both checks during preparation by adding `--bind-zenodo`. This option requires public network access, including when `--from-dir` supplies the main input files. The numbered openMusiXplora URLs work before this step. [Archive verification and member URLs](ops/ZENODO_DIRECT_ACCESS_HANDOVER.md)
