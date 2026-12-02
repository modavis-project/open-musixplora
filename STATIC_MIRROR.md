# A complete, portable static mirror

Use this kit with the matching release’s `catalogue.sqlite.gz`. It produces a deterministic, gzip-compressed tar archive of UTF-8 HTML, JSON, CSS and an optional identifier lookup script. A Python service, a database server and persistent computing resources are unnecessary on the destination host. The generator requires Python 3.11 or later and its standard library.

Extract the kit to a working directory with sufficient disk space. Keep the original database download and its checksum for verification. From that directory, run:

```sh
gzip -dc /path/to/catalogue.sqlite.gz > catalogue.sqlite
python3 static_mirror.py catalogue.sqlite musixplora-static.tar.gz
mkdir mirror
tar -xzf musixplora-static.tar.gz -C mirror
python3 -m http.server 8000 --bind 127.0.0.1 --directory mirror
```

Open `http://127.0.0.1:8000/` to verify the extracted archive. Deployment consists of copying its ordinary files to a suitable static host. The tar file is generated in one pass. It does not write hundreds of thousands of intermediate loose files. An extracted mirror requires substantially more disk space and filesystem entries than its tar download. The target file must be new. Output is published locally by a single rename, after the tar and database readers finish successfully.

Each original identifier has a record, including IDs retained only in catalogue references. Lower-case portable IDs such as `b1316` have a direct `id/b1316/index.html` page. Both languages have their own HTML section, using the anchors `#en` and `#de`. The complete linked catalogue list, vocabulary index, evidence, all record pages and all pagination work with JavaScript disabled. Only the optional text-box identifier lookup uses a local script.

The generated `id-map.tsv` lists all original IDs and static targets. `exceptional-routes.json` records the exact legacy paths whose spelling cannot be used portably as a filename on a case-insensitive host. This includes IDs that differ only in case and IDs with leading or trailing whitespace. Their filenames use the original UTF-8 bytes encoded as hexadecimal. To serve canonical original-ID URLs directly from a static mirror, apply those exceptions in the external resolver before the ordinary rule, preserving case and whitespace. A static host without rewrite support can receive `lookup.html?id={percent-encoded-original-ID}`. The HTML catalogue and the tab-separated map also lead directly to every exceptional record without JavaScript.

Each entity’s `data.json` contains its compact profile and the first page of all four collections. A JSON Pointer such as `data.json#/collections/relationships` selects the collection. Follow its relative `next` value for additional pages. All page sizes default to 100. The parallel HTML pages have ordinary hyperlinks between pages. Canonical record and vocabulary IDs retain their original semantics. `local_json` and `local_evidence` links identify the corresponding portable representations. The static evidence references use JSON Pointers into checksummed source-row groups. The archive includes the release identifier, row numbers and source checksums. It does not copy externally linked scans, recordings or administrative data.

Historic F34 wording remains verbatim. English wording is supplied through separate vocabulary labels. Catalogue metadata and descriptive text are cleared for public bulk redistribution. Third-party media, embedded third-party works and restricted administrative material are excluded. Rights and attribution stored on individual resources apply to them. No blanket Creative Commons licence has been assigned.

## Supplementary concordance

The full distribution also provides a separately versioned external concordance. The kit includes `external-concordance.json` when this supplement is available. Lookup keys in its `records` object are the original, case-sensitive musiXplora IDs. Each linked target cites its own source. The file's `sources` object identifies the historical Zenodo dataset and the MODAVIS Pipe Organ Dataset, with origin, authorship, terms and verification details. The ready-made archive includes the companion JSON. Member records display labelled links to the corresponding external resources. You can read the source notes and data offline. Keep its version with any derived links. The canonical release snapshot and its rendered static archive remain independently verifiable.

The two catalogue entries for scans of music roll 4039020, with original IDs 5419020 and 5429020, describe the scan material. The image files themselves are unavailable in this edition.

## Citing a static copy

The public catalogue assigns a permanent number to each registered data edition. Edition 1 was issued on 1 December 2026. It contains the base catalogue export and the supplementary places. The cutoff for the Leipzig source data is 13 July 2026. Its version-specific link for Johann Heinrich Silbermann is `/version/1/id/s4164`. Each downloadable distribution also has its own source version. Record that version, the original musiXplora identifier and the file path inside the archive when citing a static copy. To identify the archive byte for byte, include its SHA-256 from the manifest distributed with it.

For example, Johann Heinrich Silbermann is recorded in the catalogue export as `s4164`. His page is `id/s4164/index.html` in the archive. The supplementary place record for Leipzig is `place-snapshot/places/1002679/index.html` in the July ZIP. A citation to a particular membership gives the place identifier and the role as well. An entry linked only by the concordance also needs the concordance version.

Newly generated record pages display a citation in both languages. In `data.json`, the `citation` object identifies the source version and file path. The generator builds the files before the combined edition is registered. Its online link uses the source version as an alias for the first registered edition containing that version. This keeps a standalone archive reproducible when successive reviews produce changes at different intervals. A citation copied from the online catalogue identifies the particular combined edition consulted. The static catalogue’s `evidence.html` guide explains row references and checksums. The ZIP has a separate guide at `place-snapshot/evidence.html` for the recorded API responses. Use a fresh output path for each archive and keep previously published files and their manifests together.

## Storage for the verified edition

The complete static archive for edition `mxp-027e0b8cab6e552c` occupies 793,709,018 bytes compressed. It contains 493,431 files in 220,111 directories. Their contents total 6,742,478,522 bytes (6.28 GiB). With each file rounded separately to 4 KiB blocks, file allocation is approximately 7,687,942,144 bytes (7.16 GiB). Allow additional space for directories, filesystem metadata and any retained tarball. A 10 GiB free-space allowance for extraction and the tarball is a practical starting point on a 4 KiB filesystem. Check the target host’s file-count limits and available inodes first. This sealed archive predates the addition of citation panels and the evidence guide. Its matching generator is the kit listed in its own checksum manifest.
