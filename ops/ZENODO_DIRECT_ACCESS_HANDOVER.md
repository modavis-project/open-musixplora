# openMusiXplora handover — Zenodo files, manifests and DOI-based access

Technical handover · 2 December 2026

Static pages can link directly to verified native JSON members inside the published Zenodo ZIPs. For that route, Zenodo serves the member and the static host serves the link. A shared DOI-based resolver would add a stable address for the same member across repository or mirror changes. Both access paths use the same edition-specific file inventory.

## 1. Release state and identifiers

| Item | Edition 1 |
| --- | --- |
| Official issue and publication date | **Data Edition 1, 1 December 2026** |
| Cutoff for the Leipzig musiXplora source data | **13 July 2026** |
| Expected publication frequency | Annual |
| Edition fingerprint | `ed-3d4263b7e07af35d2133` |
| Working citation for the Kinoorgel | [Edition 1, original ID 4013925](https://musixplora.modavis.org/version/1/id/4013925) |
| Zenodo version record | [24567547](https://zenodo.org/records/24567547), published Data Edition 1 |
| Version DOI | [10.5281/zenodo.24567547](https://doi.org/10.5281/zenodo.24567547) |
| Edition 1 preservation layout | 66 source, Navigator and Portable files, a bilingual reader’s guide, the HDM Collection Index, the edition-wide inventory and the HDM root. The [external descriptor pins](../edition/1/descriptor-pins.json) authenticate the two top-level descriptors. |
| Public verification, 2 December 2026 | The DOI and record resolve anonymously. At least one native JSON member was retrieved and checked in each of the 31 ZIPs. W3ID registration is pending. |

The release-wide `EDITION-1-FILES.json` inventories the source data, viewer and Navigator supplement. `EDITION-1-NAVIGATOR.md` supplies the exact filenames, an offline lookup and the two-ID example of Dom François Bédos de Celles. The supplement is part of Edition 1. Its revision is `nl-5d29b6614a613e13fed8`. [Deposited release guide](reconciliation/EDITION-1-NAVIGATOR.md)

The version DOI identifies Data Edition 1. The [concept DOI](https://doi.org/10.5281/zenodo.24567546) identifies the edition series. Cite the specific version DOI together with the original ID when referring to a record. Record the representation and checksum when the exact file matters. [Edition file inventory](../edition/1/files.json) · [Zenodo DOI reservation](https://help.zenodo.org/docs/deposit/describe-records/reserve-doi/) · [Zenodo versioning](https://help.zenodo.org/docs/deposit/manage-versions/)

## 2. Choose the access path

```text
Original ID + data edition
  ├─ Numbered catalogue citation ──► live or independent static record page
  ├─ Exact record locator ──────────► Zenodo ZIP member URL ──► original file bytes
  └─ Portable index ────────────────► compressed block ──► exact record or evidence row

Version DOI ────────────────────────► Zenodo edition landing page
Version DOI + logical file path ─────► proposed shared resolver ──► verified member or mirror
```

Use the following metadata together. Several files are called manifests because each inventories a different part of the release.

| File | Purpose |
| --- | --- |
| [`ro-crate-metadata.json`](../edition/1/ro-crate-metadata.json) | HDM 1.0.0 root. Discover the Collection Index, file fixity, component rights and separate RDF representations here. It hashes the legacy inventory, which explicitly excludes the root and itself. |
| `hdm-collection-index.jsonl.gz` | Portable, schema-defined Collection Index 1.0.0. Look up the namespace and exact string key, then verify the decoded ZIP member. Readers can fall back to downloading the full archive. [Reader’s guide](../edition/1/START-HERE.md) |
| `manifest.json` and `SHA256SUMS` | Inventory and fixity for the base catalogue distributions, including the bulk dumps. The separate place capture has its own manifest. |
| `record-locations.jsonl.gz` and `record-location.schema.json` | Exact lookup by original ID. Every row gives `id`, `type`, logical ZIP filename `archive`, literal `member`, and the length and SHA-256 of the uncompressed member. |
| `native-manifest.json` | Inventory of the 31 numbered JSON ZIP shards. Gives the edition, source index digest and each shard's ID bounds, record count, byte length and archive SHA-256. A shard range narrows the search. Use the locator to confirm that an ID exists. |
| `edition-snapshot.json` | Binds the edition to the locator and schema via `recordLocations`. `componentBundle` gives the path, length and SHA-256 of the component ZIP. `components` gives the exact paths and hashes for its graph examples, contexts, exporters and other files. Portable also retains the snapshot under `edition-snapshots/{sha256}.json`. |
| `index.json` and `records.zip` | Separate Portable layout. The index describes compressed byte positions, key ranges and decoded size and digest for blocks containing records or evidence. |
| Zenodo binding receipt | Post-publication mapping from the exact edition and manifest digests to the verified Zenodo record ID, version DOI and actual remote archive names. Feed this receipt to the static builder. |

For IDs, compare the original strings exactly. Uppercase, punctuation and trailing spaces are significant. The member path uses the low byte of FNV-1a over UTF-8 as its directory bucket and a reversible filename encoding where needed. The ZIP shard is assigned by the edition's build. Use the existing member-path implementation and the exact locator row. Encode the ZIP name as one URL segment and the member path segment by segment, keeping the directory separators. [Locator and snapshot builder](../edition_artifacts.py) · [Browser URL builder](../web/native-record-links.js)

## 3. Worked example — Kinoorgel, original ID `4013925`

The corrected Edition 1 locator gives this JSON row. The digest is for the **uncompressed member bytes**, including the final newline.

```json
{"id":"4013925","type":"Object","archive":"records-0011.zip","member":"records/e1/4013925.json","bytes":465842,"sha256":"a286b17d1d48de759d2226769af97750e7f2bf563cbfc81d2a06071cb66e24e8"}
```

This URL downloads the verified JSON directly from the published ZIP.

```text
https://zenodo.org/records/24567547/files/records-0011.zip/container/records/e1/4013925.json
```

A program can verify the same member locally from the downloaded archive and locator. Run this in a directory containing the top-level Zenodo files.

```python
from gzip import open as gzip_open
from hashlib import sha256
import json
from zipfile import ZipFile

with gzip_open("record-locations.jsonl.gz", "rt", encoding="utf-8") as index:
    entry = next(row for row in map(json.loads, index) if row["id"] == "4013925")
with ZipFile(entry["archive"]) as archive:
    raw = archive.read(entry["member"])
if len(raw) != entry["bytes"] or sha256(raw).hexdigest() != entry["sha256"]:
    raise ValueError("Archive member does not match the edition inventory")
record = json.loads(raw)
if record["profile"]["id"] != entry["id"]:
    raise ValueError("Archive member contains a different original identifier")
print(record["profile"]["label"])
```

The JSON contains the profile and complete relationship, identifier, statement and evidence collections. The [live API profile](https://musixplora.modavis.org/version/1/api/v1/entities/4013925) links to paginated collections. Compare the archived file to its own digest.

Zenodo returned HTTP 500 for both individual Kinoorgel RDF member URLs during release verification on 2 December 2026. The complete [component ZIP on Zenodo](https://zenodo.org/api/records/24567547/files/edition-components-ca168f919cebe1332368be0db43299026b460a434f60fea476398d8681bb116a.zip/content) downloads anonymously. The server and Portable serve the exact extracted files, checked against the edition snapshot. The public CLI can also recover either file from this ZIP. [Download links for both representations](../edition/1/README.md#retrieve-the-kinoorgel-in-three-formats)

| Representation | Member path | Decoded bytes | SHA-256 |
| --- | --- | ---: | --- |
| CIDOC CRM Turtle | `data/cidoc-crm/4013925.ttl` | 1,342,690 | `abb7d5253a5e9f8256c26f8c9d187be66773bed70ec4a56237470446f3ce8742` |
| openMusiXplora exchange graph (JSON-LD), using MODAVIS-ON and OMARO | `data/modon/4013925.jsonld` | 1,500,438 | `b1649d169bca5adbea87d0bf99c38a4645fd4f329228dfbf7f286b8694d66a73` |

The native ZIPs cover all original IDs in JSON. The component ZIP supplies the deposited RDF examples. For other entities, use the numbered live graph routes or generate the graphs offline with the pinned Portable release and `graph-export.pyz`. A resolver can advertise an RDF file only when the exact file has an approved, verified location. The bulk `relationships.nt.gz` remains available separately. [Graph representations and recovery](REPRESENTATIONS.md)

## 4. Static hosting and fallback

- **Direct link.** On the Portable record page, a verified binding enables **Download JSON from Zenodo**. This is an ordinary link and works from a plain static host. For an in-page read, check CORS on the actual response. Check `Content-Disposition` to determine whether the browser will download or display the file. The native JSON member for the Kinoorgel can be opened as an ordinary link. Portable reads the same data from its own origin for its in-page display. [Kinoorgel JSON on Zenodo](https://zenodo.org/records/24567547/files/records-0011.zip/container/records/e1/4013925.json)
- **Indexed Portable access.** The Portable viewer can serve detached compressed blocks from its own host. A client can also fetch a block from `records.zip` using a pinned `index.json`. For the audited Kinoorgel block, `Range: bytes=28928299-28985785` selected 57,487 compressed bytes. Authenticate the index using an independently held SHA-256. Check a `206` response, `Content-Range` where exposed, the lengths, decoded block digest and exact ID. The browser may be unable to read `Content-Range` across origins even when it can read the body. The Python reader or a same-origin mirror can check that header directly. [Portable record reader](../PORTABLE_RECORDS.md) · [HTTP range semantics](https://www.rfc-editor.org/rfc/rfc9110.html#section-14)
- **Complete shard or offline recovery.** Keep a link to the named ZIP and its locator so the reader can extract the member with an ordinary ZIP tool and verify it offline. This remains usable if a provider disables member extraction, blocks cross-origin reads or changes its route. A verified independent static mirror can also serve the exact loose JSON or graph file.

## 5. Proposed shared DOI and file resolver

The resolver is a project-operated service. It would accept a **published version DOI** and a **logical path from that version's inventory**. For openMusiXplora, the logical path can initially equal the member path, such as `records/e1/4013925.json` or `data/cidoc-crm/4013925.ttl`. The provider adapter supplies the physical ZIP filename, member address and verified alternatives. This keeps provider details out of the shared request URL.

```text
https://<resolver-host>/v1/file?doi=10.5281%2Fzenodo.24567547&path=records%2Fe1%2F4013925.json
```

The hostname and route are a proposal. DOI.org resolves the DOI to the edition landing page. DOI content negotiation can supply bibliographic metadata. A file request uses the project resolver address. A future W3ID rule can point a numbered original-ID route to an appropriate representation after verification. [DataCite content negotiation](https://support.datacite.org/docs/datacite-content-resolver) · [W3ID service](https://w3id.org/)

1. **Register the release.** Build an indexed registry from the verified DOI binding, typed locator and component inventory. Store the version DOI, record ID, edition or release identity, manifest digest, logical path, media type, decoded length and SHA-256. Each registered path has a known provider target and optional independently reachable byte-identical mirrors.
2. **Resolve the path.** Parse the DOI and decode the path once. Match the normalized DOI and exact case-sensitive path against the registry. Reject traversal, absolute paths and external URLs as inputs. Use the manifest to select the ZIP and member. Unknown versions or files return `404`, malformed requests return `400`, and temporary unavailability of all verified targets returns `503`.
3. **Return a verified destination.** Start with a `303 See Other` to the qualified Zenodo member or mirror, with a short redirect cache lifetime so a target can be changed. The ZIP member must already have passed release checks. Monitor representative **GET** requests for response type, length and digest. An optional file-description response can return the DOI, path, type, bytes, digest and resolved target for machine verification.
4. **Add byte delivery only when needed.** If downstream clients require guaranteed MIME or cross-origin reads, serve a separately exposed byte endpoint from a verified mirror or bounded cache. Check the bytes before serving, send the declared media type and implement the intended CORS policy. Read only from registered targets with bounded sizes, timeouts and concurrency. An ordinary static site can host the registry, links and immutable files. Arbitrary DOI and path resolution with an HTTP redirect needs a route handler or pre-generated routes on a host that supports redirects.
5. **Mirror and version the contract.** Retain the registry and its checksum on independent origins. Keep the path and digest stable within the registered release. Use a new Zenodo version for changed release bytes, including a repackaging with new hashes. If a target changes, qualify its replacement against the existing digest before switching. Preserve earlier DOI bindings and keep the recorded edition and digest visible during an outage. [Zenodo versioning](https://help.zenodo.org/docs/deposit/manage-versions/) · [Zenodo file management](https://help.zenodo.org/docs/deposit/manage-files/)

This follows the VAO pattern of identifying a representation, locating its carrier and checking the retrieved bytes. A future VAO adapter could use the same resolver interface with VAO's own carrier and member manifest. Each project retains its release and validation rules. [VAO dynamic delivery profile](https://github.com/modavis-project/vao-standard/blob/v0.6.0/Docs/VAO_DYNAMIC_DELIVERY_PROFILE_0.6.0.md) · [VAO Zenodo profile](https://github.com/modavis-project/vao-standard/blob/v0.6.0/Docs/VAO_ZENODO_PROFILE_0.6.0.md)

## 6. Operator handover

Run these from the core repository. Use the retained public-projection edition and a separate build directory with enough space.

**Before publication.** Inventory the reviewed candidate and compare it with the existing draft. Check exact filenames, sizes, hashes and access settings. Record the approved edition snapshot and index digests independently. Where the files have changed since the draft audit, repeat qualification of the final bytes.

The Navigator supplement has its own version and refers to the same frozen Edition 1 and Portable index. Three ordinary deposit files provide native JSON, CSV and Web Annotation JSON-LD. Each file uses gzip compression and can be downloaded directly. The small public manifest gives the SHA-256 and length of each compressed file, the SHA-256 of the native JSON after decompression, the POD version and source attribution. Its filename includes the supplement version. Keep the existing catalogue checksum list and the internal build receipt in their respective roles.

To regenerate the standalone manifest locally from the sealed candidate, set `navigator_downloads` to the directory containing the three compressed files and their original `SHA256SUMS`, and `navigator_receipt` to the package’s `links-receipt.json`. Set `navigator_manifest` to `navigator-supplement-<version>.json` in that downloads directory, using the `version` from the receipt. For Edition 1, match the version to `navigator_link_revision` in the [edition file inventory](../edition/1/files.json). Generate to a temporary file before placing the manifest beside the three verified files.

```sh
python3 ops/prepare_zenodo.py "$navigator_downloads" \
  --navigator-inventory "$navigator_receipt" > "$work_dir/navigator-manifest.verified.json" &&
cp "$work_dir/navigator-manifest.verified.json" \
  "$navigator_manifest"
```

Include the manifest explicitly when preparing the complete deposit worksheet for this candidate.

```sh
python3 ops/prepare_zenodo.py "$edition_dir" \
  --portable-index "$portable_dir/index.json" \
  --record-files "$native_dir/native-manifest.json" \
  --edition-snapshot "$site_edition_dir/edition-snapshot.json" \
  --navigator-manifest "$navigator_manifest" \
  --inventory-only > "$work_dir/deposit-worksheet.json"
```

**Checking a published edition.** Confirm the public record, its version DOI and anonymous file visibility. Verify the exact index, native manifest and all native ZIP hashes against the reviewed local files. The native verifier also reads one member per shard through the public endpoint. Independently compare the public locator, schema, snapshot and component bundle with the retained inventory. Check the Kinoorgel JSON and the two graph examples explicitly, including response headers and decoded SHA-256. Include `B2817` and `b2817` as distinct IDs, `c0132 ` with its trailing space, an unknown ID, a full-ZIP download and the fallback without Zenodo in the site acceptance. Use the corrected Edition 1 fingerprint and current file inventory. The [Edition 1 plan](../edition/1/zenodo-plan.json) gives the version record number, version DOI and expected archive layout. The verifier checks these against anonymous public responses before enabling the links.

```sh
python3 ops/verify_native_deposit.py "$native_dir/native-manifest.json" \
  "$portable_dir/index.json" --index-sha256 "$reviewed_index_sha256" \
  --record-id 24567547 > "$work_dir/native-binding.json"
```

Use `--record-id` when the published filenames match the local inventory. For a custom layout, use `--plan`. This example shows the plan with the expected names. Replace `"same-names"` with an object mapping every local ZIP filename to its actual deposited filename when the names differ.

```json
{
  "format": "openMusiXplora-zenodo-plan/1",
  "edition": {"number": 1, "id": "ed-3d4263b7e07af35d2133"},
  "record_id": "24567547",
  "version_doi": "10.5281/zenodo.24567547",
  "archive_layout": {
    "mode": "native-zip-members",
    "portable_index": "index.json",
    "native_manifest": "native-manifest.json",
    "archives": "same-names"
  }
}
```

The `record` mode takes `mode` and `portable_index` as its layout fields. It supports a record-level entry with local Portable access when native member delivery cannot be qualified. After success, add `--zenodo-binding "$work_dir/native-binding.json"` to the normal [static build](../build_static_site.py) command. Keep the receipt with the approved release.

**Per-record links in the server.** After binding the version DOI to the server edition, install the archive-member lookup in its writable data directory. This operator command contacts the public record once during preparation, streams each native ZIP to verify its checksum, and checks a member per ZIP. It also checks the deposited component ZIP and its two Kinoorgel graph members. A failed qualification leaves any previous index in place. After restoring on another host, the same command can reconstruct the index.

~~~sh
python3 ops/bind_server_members.py "$edition_archive/ed-3d4263b7e07af35d2133"
~~~

The bilingual **Data formats / Datenformate** section links to each verified file. The API returns `archived_representations` with its format, media type, URL, uncompressed byte count and SHA-256. The `delivery` field identifies a verified `zenodo-member` or `edition-copy`. The `archive_url` and `member_path` fields locate the original bytes on Zenodo in either case. For the Kinoorgel, use `/version/1/api/v1/entities/4013925`. For an ordinary record the archived representation is its native JSON. A local indexed lookup preserves original spelling and whitespace and makes no network request. A draft or record-level DOI alone does not enable these links.

**Application citations.** Separately, `ops/publication.py bind-zenodo` verifies the public index and streams the composite `records.zip` to confirm its digest, then updates the local edition register. Run it on the approved register under the deployment procedure. It binds one Zenodo deposit per scholarly edition. Additional archive package DOIs would need a separate registry entry and, to expose them in the application, an extension of the edition register. Independently verify the remaining bulk files against the release worksheet. [Native binding verifier](verify_native_deposit.py) · [Application register](publication.py)

```sh
python3 ops/publication.py bind-zenodo "$edition_archive" ed-3d4263b7e07af35d2133 \
  --record-id 24567547 --version-doi 10.5281/zenodo.24567547 \
  --index-sha256 "$reviewed_index_sha256"
```
