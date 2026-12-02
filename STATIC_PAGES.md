# openMusiXplora Portable

openMusiXplora Portable contains the bilingual catalogue, search index, vocabulary, records, source references and data downloads for a numbered data edition. The browser reads ordinary files from the same site. A local copy works while the catalogue VPS, Leipzig and Zenodo are offline. External authority and media links still depend on their owners when a visitor chooses to follow them. [GitHub Pages preparation](GITHUB_PAGES.md) · [Codeberg Pages publishing and verification](CODEBERG_PAGES.md)

## Open a copy

Extract the compact site into a directory, then start an ordinary file server in that directory.

```sh
python3 -m http.server 8000 --bind 127.0.0.1
```

Open `http://127.0.0.1:8000/`. On a public static host use HTTPS. Search and individual record display use JavaScript, Web Crypto and browser support for DEFLATE. For access with JavaScript disabled, `version/1/native/index.html` lists the downloadable ZIPs. The Python reader works with local files or a static HTTP origin. The site also works below a project path. Copy its contents, including `.nojekyll`, with their directory structure intact.

The expanded local demonstration keeps the site in `Showcase/portable` and the 221,004 individual JSON files and complete downloads in the sibling `Showcase/downloads` directory. Serve their common parent `Showcase`. On the demonstration SSD, double-click **Start openMusiXplora Portable.command** on macOS. The preview opens at [the local Portable catalogue](http://127.0.0.1:5521/portable/). To start it from this repository, run `python3 ops/serve_static_showcase.py /path/to/Showcase --entry portable --port 5521 --reuse --open`. The launcher listens on loopback.

## Try data edition 1

| Relative address | What to show |
| --- | --- |
| `index.html?lang=de&view=search&q=Silbermann&family=Person` | Find entries for people named Silbermann, including Johann Heinrich Silbermann (s4164). |
| `record.html?edition=1&lang=de&id=s4164` | Johann Heinrich Silbermann. Inspect the directed relationships, expand a source reference, open the JSON or export the citation as RIS. |
| `record.html?edition=1&lang=en&id=4039020` | Hupfeld piano roll 9020. Follow a linked catalogue entry to inspect how manufacture, performances and documentation are recorded. The historical scan records survive even where the image files are unavailable. |
| `record.html?edition=1&lang=en&id=1002679` | Leipzig. Geographic hierarchy and role groups from the independently preserved July 2026 place retrieval. |
| `record.html?edition=1&lang=en&id=7000010` | Open **Catalogue statements** to inspect the recording format, sample rate, bit depth, licence, signal measurements and source evidence. The original audio is outside this archival record. |
| `index.html?lang=en&view=vocabulary&q=Orgel` | Live vocabulary matches. Select a concept and follow it to the catalogue records that use it. |
| `version/1/guides/en/index.html` or `version/1/guides/de/index.html` | Seven guides with original records, historical sources and worked examples. The local record and source links work offline. |
| `version/1/edition-description-en.html` or `version/1/edition-description-de.html` | Source coverage, attribution, rights and distribution checksums for the composite edition. |

The edition banner shows the simulated catalogue address in the local preview. Internal browsing stays within the static site. An edition citation carries the original ID, issue date, edition number and established catalogue address. Each edition also has an actual static entry point such as `version/1/record.html?lang=en&id=s4164`. A bookmark to that file works on a simple static server without rewrite rules. For a current-edition bookmark leave `edition` out of the root `record.html` link. Original IDs preserve case, spaces and punctuation. Construct query strings with `URLSearchParams` or an equivalent URL encoder.

The record pages display all four public record collections with their source references. Open a section to read its first 15 entries, then use **Show more** to reveal the rest. Public technical fields, source wording and evidence are readable in the browser and remain in the checksummed JSON downloads. Reference-only records explain which source retains the original identifier.

## Retrieve the data

| Distribution | Individual JSON | Bulk access |
| --- | --- | --- |
| Expanded static showcase | A normal HTTP link to a real JSON file for each original ID. For Johann Heinrich Silbermann the local file is `downloads/native/records/1b/s4164.json`. | Original catalogue tables, JSON Lines, SQLite, RDF, place supplement, source references and native ZIPs. |
| Compact static site | The browser downloads one indexed block, verifies it, then offers the original JSON bytes to view or save. The edition 1 examples also have plain `.json` links. | All 221,004 original IDs in 31 named-member ZIPs, including entries known only from references. The independent source-reference blocks cover 2,387,222 locators. The vocabulary and RDF relationship graph are available as ordinary downloads. |
| Published Zenodo edition | The native ZIP layout provides a direct HTTPS link to the JSON for each original ID. For example, `s4164` is at `records/1b/s4164.json` inside `records-0030.zip`. Other archive layouts can provide a version DOI and keep the individual downloads on the static site. | One versioned deposit holds the edition’s archives and manifests. A version DOI identifies the dataset and the original IDs identify its items. |

The compact site retrieves the SHA-256-pinned `version/1/index.json` and the relevant `blocks/…deflate` file by ordinary HTTP GET. Range request support is optional. For programmatic search import `search` from `version/1/search.mjs`. For programmatic record and evidence access, download the two Python reader files. Run these examples inside the extracted `version/1` directory.

```sh
python3 static_editions_reader.py . s4164 > s4164.json
python3 static_editions_reader.py --evidence . 6a65fa28ae977afe23c1c322-19527
python3 static_editions_reader.py . --restore-zip reconstructed-records.zip
```

An HTTP lookup accepts an edition directory URL instead of `.` and requires `--index-sha256` with the independently recorded index digest. Programmatic clients can also call `StaticEdition.get_bytes(id)` or `.get(id, 'evidence')`. The static host serves files over GET and HEAD. The dynamic service’s paginated REST endpoints and HTTP content negotiation are separate interfaces. A query URL on the static site returns an HTML viewer. Select **Open JSON** there to inspect the data.

The edition directory also contains `ontology-profile.json`, examples in `samples/*.profile.jsonld`, and the same exchange-profile mapping used by the online API. To export the graph for a particular record offline, run `python3 ontology-export.pyz . --id 4039020 > roll.jsonld` inside `version/1`. Use `--all` to stream one graph per record as JSON Lines. The record viewer links dated editorial interpretations to individual files under `annotations/`. For example, `annotations/2026-11-22-hupfeld-9020.json` identifies the evidence for the proposed association between the scan and the piano roll.

## Rebuild and qualify

Use the numbered edition from the retention register and its matching portable package. Supply the independently obtained SHA-256 of the portable index. Choose new output directories on a volume with enough space for the loose JSON files and dumps. Scripts use the Python standard library; `static_search.py` needs SQLite with FTS support for the edition source. The following commands are local.

```sh
python3 static_search.py "$edition_dir" "$build_dir/search"
python3 build_record_files.py build "$portable_dir/index.json" "$build_dir/native" --index-sha256 "$index_sha256" --loose
python3 build_record_files.py stage-downloads "$edition_dir" "$portable_dir" "$build_dir/native" "$build_dir/Showcase/downloads"
python3 build_static_site.py "$build_dir/Showcase/downloads" "$build_dir/search" "$build_dir/Pages" --index-sha256 "$index_sha256" --showcase "$build_dir/Showcase/portable"
python3 ops/qualify_static_site.py "$build_dir/Pages" --edition 1 --index-sha256 "$index_sha256" --scratch "$build_dir"
python3 ops/package_static_pages.py "$build_dir/Pages" "$build_dir/openMusiXplora-Portable.zip"
python3 ops/serve_static_showcase.py "$build_dir/Showcase" --entry portable --port 5521 --open
```

`build_record_files.py verify "$portable_dir/index.json" "$build_dir/native/native-manifest.json" --loose` compares every native ZIP member and every loose JSON file against the edition. `qualify_static_site.py` verifies the detached blocks and downloads, reconstructs the original ZIP byte for byte and compares each named JSON file against that reconstruction. It also checks the edition description and linked-data examples. The compact build budget is 990 MB total and 100 MB per file. Confirm the target host's deployment limits separately. [Codeberg deployment preflight](CODEBERG_PAGES.md) · [GitHub Pages limits](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits)

## Later editions and persistent links

Each changed catalogue edition receives a new number. Further data editions are expected annually. Issue a new number when the research data change. A static release preserves its own viewer, pinned data, vocabulary and search index. Keep the prior edition accessible before changing the current-edition register. For hosts with per-site size limits, an older edition may occupy a second static project on the same origin. Its register entry can specify a site-root path such as `"projectPath": "/open-musixplora-edition-1/"`. Build the current gateway from the reviewed multi-edition register using `python3 static_routes.py register.json /path/to/current/site`. Its current entry stays within that site. Test a current link and a numbered historical link after relocation.

The explicit query gateway `resolve.html?edition=1&id=s4164` resolves an original ID on a plain host. The optional `404.html` adapter also understands compatible catalogue paths on hosts with custom error documents. Such an alias initially receives HTTP 404 and uses browser JavaScript to navigate. Use direct query-file URLs for links that must return HTTP 200 on their first request. The planned W3ID rule can direct human-facing requests to this query gateway. A future explicit JSON representation can target the verified Zenodo member or a versioned loose-file mirror. W3ID registration and changes to the former Leipzig domain are separate operator actions.

## Prepare a future deposit

Copy [the per-edition Zenodo plan](ops/zenodo-deposit.example.json) for each
numbered data edition. The plan has placeholders for the version-specific record ID,
version DOI and archive layout. Leave them empty while the deposit is pending.
Data Edition 1 is published under version DOI [10.5281/zenodo.24567547](https://doi.org/10.5281/zenodo.24567547). Portable serves its local files independently of the deposit. Its Navigator supplement uses local shards independently of Zenodo. [Edition 1 deposit guide](ops/reconciliation/EDITION-1-NAVIGATOR.md)
The version DOI, original identifier and locator identify an individual record in this edition.

```sh
python3 ops/prepare_zenodo.py "$edition_dir" --portable-index "$portable_dir/index.json" --record-files "$build_dir/Showcase/downloads/native/native-manifest.json" --inventory-only > worksheet.json
```

After publication, fill in the record number and its **version DOI**. Use the exact
edition number and fingerprint from the reviewed catalogue index. Select the layout
that describes the published files:

- `record` binds the edition to Zenodo and makes the landing page and DOI available.
  Supply the deposited filename of the exact checksummed Portable index. This works
  with arbitrary archive layouts and leaves single-record downloads on the static site.
  Use an archive layout of the form `{"mode": "record", "portable_index": "publication-index.json"}`.
- `native-zip-members` additionally provides direct links to named JSON files on Zenodo.
  Include the exact Portable index, native manifest and reviewed native ZIP bytes in
  the deposit. Set `portable_index` and `native_manifest` to the uploaded filenames.
  Set `archives` to `"same-names"` if the local ZIP names were kept. For renamed
  copies, supply a mapping from each local manifest filename to its deposited filename,
  for example `{"records-0001.zip": "musiXplora edition 1 - 01.zip", "...": "..."}`
  with every actual shard listed. If the ZIP member paths or formats change, use
  `record` until a direct-member adapter has been verified for that layout.

```sh
python3 ops/verify_native_deposit.py \
  "$build_dir/Showcase/downloads/native/native-manifest.json" \
  "$portable_dir/index.json" --index-sha256 "$index_sha256" \
  --plan edition-1-zenodo-plan.json > native-binding.json
```

The command only reads the published record. It checks the edition identity and the
exact index bytes. For native ZIPs it also verifies the local inventory against the
frozen edition, checks every published ZIP by SHA-256 and retrieves a named JSON
file from every ZIP to verify the member URLs. Pass the resulting receipt to
`build_static_site.py --zenodo-binding native-binding.json`. The DOI enters the edition
description and record citations, including RIS. Direct member links appear only with
a verified native ZIP layout. Local verified downloads remain available on the site.

At the next annual review, issue a new numbered edition if the research
data changed. Prepare a fresh Zenodo version and plan for that edition. Keep the
previous version URLs, index files, archive checksums and citations accessible.
