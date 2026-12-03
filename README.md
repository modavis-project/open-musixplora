# openMusiXplora

openMusiXplora provides access to the Leipzig musiXplora research data in German and English. The same original identifier selects a record on the application server, in the static edition and in the deposited JSON files.

| | Server | Portable |
|---|---|---|
| Best suited to | Combined database searches, paginated API requests, linked-data exports and visualizations | Browsing, searching, citing and downloading records on a static host, including GitHub Pages |
| Data access | Local SQLite database and research indexes | Same-origin static files and client-side indexes |
| Edition 1 coverage | 221,004 original identifiers, source evidence, vocabulary and verified Navigator links | The same identifiers, evidence, vocabulary and Navigator links. Complete native JSON is available for every record. |
| Setup | [Run the server](SERVER.md) | [Stage and serve Portable](GITHUB_PAGES.md) |

[Live catalogue](https://musixplora.modavis.org/) · [Portable on GitHub Pages](https://modavis-project.github.io/open-musixplora/) · [Data Edition 1 on Zenodo](https://doi.org/10.5281/zenodo.24567547)

## Local installation

Run these commands from the repository root with Python 3.11 or later. Each setup uses a fresh destination on a volume with sufficient space. For the server, supply a directory containing the reviewed files under their Zenodo filenames. For Portable, the final Pages ZIP is sufficient.

Download the required files from Zenodo with `python3 ops/edition_download.py cache-inputs portable --output-dir /path/to/edition-files`, or substitute `server`. The command runs without credentials, verifies the files against the edition inventory and resumes an interrupted download.

**Portable**

```sh
python3 ops/prepare_pages.py dist/portable --from-dir /path/to/edition-files
python3 ops/github_pages.py serve dist/portable --project open-musixplora --port 5522
```

Open [the Portable preview](http://127.0.0.1:5522/open-musixplora/) or [the Kinoorgel record](http://127.0.0.1:5522/open-musixplora/version/1/record.html?lang=en&id=4013925). A different Pages repository name can be supplied as the project prefix. The Edition 1 ZIP unpacks to about 923 MB. With the current viewer and its place links, the staged site uses about 960 MB before filesystem overhead. Its core record views, search and downloads work without the VPS.

**Server**

```sh
export OPENMXP_DATA_DIR=/absolute/path/to/server-data
python3 ops/prepare_server.py "$OPENMXP_DATA_DIR" --from-dir /path/to/edition-files
docker compose -f compose.server.yaml up --build -d
```

Open [the English record](http://127.0.0.1:5487/version/1/en/id/b3875) or [its API response](http://127.0.0.1:5487/version/1/api/v1/entities/b3875). For Dom François Bédos de Celles, the response distinguishes the original MODAVIS register identifier from the independently verified Navigator profile. The standalone Compose configuration binds to loopback. Existing VPS installations using the two-replica configuration have a separate [staging and rollback procedure](ops/README.md).

## Versioned files on Zenodo

The official release date of Edition 1 is **1 December 2026**. The cutoff for the original Leipzig musiXplora data is **13 July 2026**. Subsequent data editions are expected annually. Cite the complete edition using version DOI `10.5281/zenodo.24567547`. For an individual record, include its original identifier and numbered openMusiXplora address. [Kinoorgel, Edition 1](https://musixplora.modavis.org/version/1/id/4013925)

```sh
python3 ops/edition_download.py list
python3 ops/edition_download.py describe catalogue.sqlite.gz
# Check the public archive and download the record locator.
python3 ops/edition_download.py check-public
python3 ops/edition_download.py get record-locations.jsonl.gz --output-dir edition-files
```

Start with the [bilingual deposit guide](edition/1/START-HERE.md) and the [HDM root descriptor](edition/1/ro-crate-metadata.json). The HDM Collection Index locates 221,004 native JSON records by exact identifier across 31 ZIPs. The [file inventory](edition/1/files.json) gives the checksums of the distributions. The two top-level descriptors are [pinned separately](edition/1/descriptor-pins.json). The [archive access guide](edition/1/README.md) shows how to derive individual URLs and reproduce the lookup offline. The server and Portable setup guides explain how to enable verified archive links.

## Working with the data

- Use `python3 -m openmxp_cli` for the interactive client, or `python3 -m openmxp_cli --help` for scriptable commands. [CLI guide](OPENMXP_CLI.md)
- Follow the edition's [Navigator crosswalk guide](ops/reconciliation/EDITION-1-NAVIGATOR.md) to join archived record JSON with the verified person and place links on the exact original musiXplora identifier.
- See the [representation guide](ops/REPRESENTATIONS.md) for native JSON, CIDOC CRM, MODAVIS-ON/OMARO, SKOS and bulk RDF. Portable includes deposited graph examples and offline exporters for other records.
- Embed a selected Edition 1 relationship graph in an article or project page. [Graph builder](https://modavis-project.github.io/open-musixplora/embeds/) · [Embedding guide](https://modavis-project.github.io/open-musixplora/embeds/guide.html) · [Technical notes](EMBEDDING.md)
- Run `python3 -m unittest discover -s tests` for the source tests. Some integration checks require optional software or separately staged data.
- The [system documentation](https://musixplora.modavis.org/en/documentation) describes the source and research use. Rights and attribution apply per component. Bundled illustrations and recordings have [individual credits and terms](web/MEDIA-CREDITS.md).

## Citation and rights

Dominik Ukolov (Digital Humanities, Friedrich-Schiller-University Jena) is the creator of openMusiXplora. Josef Focht edited the original musiXplora at the Musikinstrumentenmuseum der Universität Leipzig. The project-owned software is available under Apache-2.0. Research data, photographs and sound recordings carry their own terms. [Citation](CITATION.cff) · [Rights and attribution](RIGHTS.md) · [Leipzig source-project credits](edition/1/ro-crate-metadata.json)
