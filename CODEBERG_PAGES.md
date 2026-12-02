# Hosting openMusiXplora Portable on Codeberg Pages

The deployment unit is the contents of the compact Portable ZIP, with `index.html`, `editions.json` and `version/` at the project root. The site searches and renders a numbered edition with files served by Pages. Keep the browser's index, record blocks, evidence blocks, vocabulary and guides on the same static origin. A visitor can retrieve a record without reaching the catalogue VPS or Zenodo. The locally expanded Showcase also includes loose JSON and large bulk exports. The compact site is the prepared Pages distribution. [Portable build guide](STATIC_PAGES.md)

## Confirm capacity and eligibility

Measure the exact extracted directory that will be served. Report its logical size, file count and largest file when discussing capacity. The ZIP transfer size and Git's storage consumption are separate measurements.

```sh
python3 ops/check_codeberg_pages.py "$pages_dir"
```

The first Portable package from November 2026 contained about 820 MB in 4,470 files before HTTP compression. Codeberg asks maintainers to request resources before exceeding 750 MiB of Git storage. The hosted Pages deployment limit is a separate setting. The upstream git-pages configuration documents a default of 128M for a single site and configurable limits for the site manifest and update timeout. Confirm the limits that apply on Codeberg to the intended deployment method and edition size. Confirm that the documented reuse terms for the catalogue and the included media satisfy Codeberg's public licensing policy. [Codeberg storage and licensing](https://docs.codeberg.org/getting-started/faq/) · [git-pages server limits](https://git-pages.org/running-a-server/#site-size-limits)

After Codeberg confirms the site limit, apply it to each candidate.

```sh
python3 ops/check_codeberg_pages.py "$pages_dir" --max-site-bytes "$confirmed_site_limit_bytes"
```

## Prepare the deployment

1. Assemble and qualify a compact candidate using `build_static_site.py --published`. This produces a build without the demonstration banner. Verify the edition index against the digest in the independent release receipt and verify the distribution ZIP against its SHA-256.
2. Use a separate public publication repository or approved publishing workflow containing only the reviewed static output. On Codeberg's current git-pages service, the webhook method reads the `pages` branch of a public project. The documented Forgejo Action can deploy the generated directory directly. When using Actions, keep the archive and its sources outside Git history and make deployment a deliberate step after review.
3. Retain the project path as part of the site base. A repository called `open-musixplora` can serve `https://<owner>.codeberg.page/open-musixplora/` with all generated files in their original relative locations. A custom domain can serve the same tree and has separate DNS and authorization settings. [Codeberg Pages](https://docs.codeberg.org/codeberg-pages/) · [Forgejo Actions publishing](https://docs.codeberg.org/codeberg-pages/forgejo-actions/) · [Custom domains](https://docs.codeberg.org/codeberg-pages/using-custom-domain/)

A versioned link such as `version/1/record.html?lang=en&id=s4164` returns HTTP 200 and opens that exact entry. For a link that accepts either an edition number or the current edition, use `resolve.html?edition=1&id=s4164`. The optional compatibility route `version/1/en/id/s4164` uses the supplied `404.html` and first returns HTTP 404. Reserve that compatibility behavior for browser navigation. Use the explicit file URL when sharing records or configuring a resolver. Encode original IDs with a URL library so case and significant whitespace remain intact.

Codeberg supports optional `_redirects` and `_headers` files. Its redirect paths include the project prefix. Leave routing to the generated file URLs and error document unless a host-specific rule has been tested against exact IDs. A broad rewrite can intercept data files or report missing records as successfully served. [Codeberg redirects, headers and error pages](https://docs.codeberg.org/codeberg-pages/advanced-usage/)

## Verify delivery

First serve the local candidate under a project subpath using an ordinary HTTP file server. After future publication, repeat the check with the final Codeberg URL and include `--check-404` to verify the error document. This reads files and compares a live JSON record to its local bytes using the independently recorded index digest.

```sh
python3 ops/check_codeberg_pages.py "$pages_dir" \
  --base-url "$static_base_url_ending_in_slash" \
  --index-sha256 "$edition_index_sha256" \
  --record s4164
```

Open the site in a current browser and check search, a record with a significant space in its ID, technical metadata and a source link while allowing requests only to the Pages origin. Check browser JSON downloads, citations and the bundled audio. Open a second language, a guide and one numbered record link from each retained edition. Codeberg documents the `/.git-pages/manifest.json` diagnostic for failures in its deployment or static rules. [Codeberg troubleshooting](https://docs.codeberg.org/codeberg-pages/troubleshooting/)

## Retain numbered editions

Further data editions are expected annually. Issue a numbered edition when the research data change. Record the date and outcome of an unchanged review in the register. Its edition number, archive manifest and source index identify the reviewed snapshot. Keep its numbered link, for example `/open-musixplora/version/1/record.html`, working when the current edition changes. When a single Pages project cannot hold the accumulated sizes, retain older trees in dedicated projects on the same Pages origin. The main project's [edition register](STATIC_PAGES.md#later-editions-and-persistent-links) can point to these same-origin project paths. Preserve previously shared full file URLs by keeping that version at its original location or by installing and testing explicit redirects. Use a smaller catalogue gateway as the long-term entry point where practical.

Public HTTPS URLs for published editions, record citations and the future version-specific Zenodo deposits can be checked independently. The Codeberg browser data does not depend on the shape or future identifier of the Zenodo deposit.
