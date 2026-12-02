# Independent static target and rollback

The primary rules in `w3id/musixplora/.htaccess` are the W3ID proposal. An operator can prepare an alternative for a particular Portable edition and host using the checked API snapshot. Both configurations are generated into a new, separate directory. Use the verified index digest of the edition and the intended URL of its static files. The example assumes the static site stores the snapshot under `representations/`.

```sh
python3 ops/render_static_fallback.py /archive/version/1 \
  /archive/version/1/representations/manifest.json /staging/target-switch \
  --index-sha256 "$INDEX_SHA256" --edition-url "$STATIC_EDITION_URL" \
  --snapshot-path representations/ --current
```

The alternative sends browsers to `record.html?id=…` in the selected edition. It redirects machine clients to checked static files for entries listed in the API manifest. Explicit suffixes select `/json`, `/jsonld`, `/modon` or `/cidoc-crm`. Clients can also send a single positive-weight media range. Plain JSON-LD selects the basic catalogue description using Schema.org. To select the openMusiXplora exchange graph, send `Accept: application/ld+json; profile="https://musixplora.modavis.org/api/v1/ontology-profile/1.0.0"`. Turtle selects the CIDOC CRM representation. An unsupported media choice receives 406. Explicit suffixes also work with compound Accept headers. The `--current` flag additionally resolves unnumbered IDs against the same edition.

For a prepared folder containing both RDF formats for every original ID, add `--complete-graphs /staging/data`. The generator first regenerates and verifies the complete direct-file inventory. Only then can it use generic static graph paths. Ordinary JSON and native JSON-LD continue to select the exact entries in the API snapshot. Keep a compact selection when preparing per-entry Apache rules. An unrepresented machine request receives a missing-resource response. Unknown editions receive 404. Browser vocabulary entries open the static vocabulary viewer.

The generated `portable.htaccess` selects static targets. The companion `primary.htaccess` is the byte-exact primary proposal, ready for a return to the original target. Applying either configuration is a separate W3ID maintenance action. Rehearse a switch and rollback locally with the static edition already served on loopback. The test follows the redirects and checks response media types, lengths and SHA-256 values, case-sensitive IDs and significant spaces.

```sh
python3 ops/check_static_fallback.py /archive/version/1 \
  /archive/version/1/representations/manifest.json \
  --static-edition-url http://127.0.0.1:5524/portable/version/1/ \
  --snapshot-path representations/ --index-sha256 "$INDEX_SHA256"
```

When a later data edition takes over the unnumbered aliases, keep every older issued edition in the generated configuration. Supply one `--additional-edition previous.json` argument per retained edition. Each JSON file names that edition’s local source directory, pinned index, API manifest and static host. Relative filenames are resolved from the configuration file. The generator rejects duplicate edition numbers. Only the main edition can serve the unnumbered aliases.

```json
{
  "source": "./archive/version/1",
  "indexSha256": "5d7a352d0e4f387febc55802e4ab87fab92fbda9fe62a7fbe99d3fb9eba5d4cd",
  "editionURL": "https://archive.example.org/version/1/",
  "snapshot": "./archive/version/1/representations/manifest.json",
  "snapshotPath": "representations/"
}
```

The domain in this example is a placeholder. The optional `completeGraphs` field selects a checked `data/` tree for that edition. A loopback test exercises different target hosts for two synthetic numbered editions and checks that only the newer one handles unnumbered IDs.

### Complete machine access with a fixed-size Apache configuration

The per-entry configuration accepts up to 64 IDs per edition. For a full release, first export the API snapshot with every original ID in the ordered, verified locator. The aliases below expose native JSON and native JSON-LD under `representations/by-id/json/{encodedId}.json` and `representations/by-id/jsonld/{encodedId}.jsonld`. Use a case-sensitive volume. The snapshot retains the full collection pages and evidence resources at their existing hashed paths.

```sh
python3 ops/api_aliases.py build /archive/version/1 \
  /archive/version/1/representations/manifest.json /staging/by-id --index-sha256 "$INDEX_SHA256" --min-free-gib 35
python3 ops/api_aliases.py verify /archive/version/1 \
  /archive/version/1/representations/manifest.json /staging/by-id --index-sha256 "$INDEX_SHA256"
```

The builder streams the API manifest and compares every original ID with the pinned Portable record blocks. It recalculates JSON navigation links relative to each alias, including links to classification terms, relationship pages, evidence and the record viewer. Absolute identifiers and native JSON-LD retain their original values. The alias inventory records individual file hashes, the source index hash and the API snapshot hash. Exclusive filenames detect collisions and a failed build leaves the destination untouched.

Stage the verified `by-id/` directory inside the API snapshot and the complete graph directory at `version/N/data/`. Supply both `--complete-api-aliases /staging/by-id` and `--complete-graphs /staging/data` to the fallback generator or rehearsal. This produces one generic target rule per representation. Every alias and RDF file must pass its coverage check before the rules can be generated. Missing IDs terminate at a static 404. For additional numbered editions configure `completeApiAliases` and `completeGraphs` in the corresponding edition specification.
