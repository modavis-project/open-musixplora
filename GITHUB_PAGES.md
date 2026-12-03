# openMusiXplora Portable on GitHub Pages

Portable serves Edition 1 from ordinary static files. Both languages, catalogue search, record details, evidence, technical metadata, vocabulary and record-specific JSON downloads work on the Pages origin. Following an external media, authority or Navigator link opens the named provider. The VPS adds live API queries and database-backed research tools. Portable supplies complete native JSON for every original ID, the bulk relationship graph, selected individual RDF files and offline exporters for other records.

## Stage the reviewed edition locally

Use Python 3.11 or later. Allow about 850 MB for the transport ZIP and a further 960 MB for the staged site, plus filesystem overhead. Its public edition metadata, German and English guides and record citations use the official release date of 1 December 2026. The edition description records the source-data cutoff of 13 July 2026 and the expected annual schedule. The edition page links to `edition-description-current.json`, which also distinguishes the creator of openMusiXplora from the editor and contributors of the Leipzig source. The public-link mode also adds publication details. Use a new directory on a volume with enough space. The repository includes the [edition file inventory](edition/1/files.json). The staging command reads its checksums and checks the Navigator revision, edition, Portable index, publication mode and site size.

```sh
python3 ops/prepare_pages.py dist/portable --archive /path/to/openMusiXplora-Portable-GitHub-Pages-Datenausgabe-1-nl-5d29b6614a613e13fed8.zip
python3 ops/github_pages.py serve dist/portable --project open-musixplora --port 5522
```

Open [the project preview](http://127.0.0.1:5522/open-musixplora/). For example, [the Bédos record](http://127.0.0.1:5522/open-musixplora/version/1/record.html?lang=en&id=b3875) includes separate links for his original MODAVIS identifier and his detailed Navigator profile. Use the actual publishing repository name after `--project` to rehearse a different prefix. Use `--project ''` to rehearse a custom domain hosted at the origin root.

With a local copy of the archived Zenodo files, use `--from-dir /path/to/edition-files` in place of `--archive`. The command stages the exact reviewed edition. A predecessor ZIP, a small overlay, a partial download or a package without the edition's Navigator revision fails verification. In local mode the edition page offers verified local copies of the deposit guide and HDM root, alongside its own data and individual JSON downloads. Paths within the copied descriptor refer to the Zenodo deposit layout. To check a ZIP by hand, read its filename, byte count and SHA-256 directly from the pinned inventory in this checkout. This command works offline.

```sh
python3 ops/edition_download.py describe openMusiXplora-Portable-GitHub-Pages-Datenausgabe-1-nl-5d29b6614a613e13fed8.zip
```

Compare the printed `sha256` with the digest of the local ZIP (`shasum -a 256` on macOS or `sha256sum` on Linux). The staging command performs the same check automatically.

### Place references in the viewer

The local staging command also prepares the links from an entry to its places. For example, on [Busoni’s record](https://modavis-project.github.io/open-musixplora/version/1/record.html?lang=en&id=b2834), “Leipzig” under places of activity opens [place 1002679](https://modavis-project.github.io/open-musixplora/version/1/record.html?lang=en&id=1002679). The viewer uses the place references preserved with the edition. It labels a unique match inferred from a name and leaves ambiguous names as plain text.

In Edition 1, the place lookup covers 73,579 records. It contains 20,414 references supported by the Leipzig place retrieval, 19 supported by an explicit catalogue relationship, and 192,973 matched by a unique place name. These counts distinguish references by record, role and original wording. The lookup occupies about 36.3 MB across 256 files. A viewer needs at most one such file per record.

To reproduce this navigation offline, stage the published ZIP with `ops/prepare_pages.py --archive` as shown above. Extracting the ZIP directly opens the viewer preserved at the time of deposit. Staging adds navigation to the displayed records. Native JSON downloads retain their deposited bytes and checksums.

## Embedded relationship graphs

The Portable staging command adds the graph builder, widget and bilingual embedding guide at the project-relative `embeds/` path. Its presets use selected Data Edition 1 assertions and source references. The staged graph files are served from the Pages origin. The archived Portable ZIP preserves the data edition as deposited on Zenodo. [Graph builder](https://modavis-project.github.io/open-musixplora/embeds/) · [Public embedding guide](https://modavis-project.github.io/open-musixplora/embeds/guide.html) · [Technical notes](EMBEDDING.md)

## Public archive links

Zenodo record `24567547` is published under version DOI `10.5281/zenodo.24567547`. This command downloads the pinned archive anonymously, verifies the record and enables archive links in the deployed copy.

```sh
python3 ops/prepare_pages.py dist/portable-public --public-links
```

`--archive` may also be combined with `--public-links`. The command checks the public release inventory, Portable index, native manifest and independently pinned HDM root. It reads the published HDM Collection Index and deposit guide and checks their lengths and SHA-256 digests against both the release inventory and the HDM root. The staging command checks all 31 native ZIPs and one direct JSON download per ZIP. It also downloads the edition component ZIP from Zenodo, verifies its checksum and compares the two Kinoorgel RDF files with their archived members. Record pages then link to their native JSON on Zenodo. The edition page serves the matching Turtle and JSON-LD files on the Pages site and links to the complete component ZIP. The archive URL and both member paths are recorded in `version/1/publication.json` under `rdf_examples`. If public member delivery cannot be verified, staging fails and leaves the destination available for a new attempt. Staging without `--public-links` retains same-origin downloads. These checks only read the Zenodo record.

The Kinoorgel example has original ID `4013925`. Its verified access plan is:

```text
ZIP file      records-0011.zip
Member        records/e1/4013925.json
Public URL    https://zenodo.org/records/24567547/files/records-0011.zip/container/records/e1/4013925.json
```

An ordinary link opens the member in Zenodo. Portable reads its own data independently of Zenodo, including on a browser that blocks cross-origin requests. The deployment adds the verified links to `version/1/site.json`, describes publication in `version/1/publication.json` and updates the German and English archive articles and handbooks. The archived edition description and source ZIP retain their original bytes. Without JavaScript, the offline section on the record page links to the two static guides. Public reads retry temporary network failures from the beginning of the affected file, up to four attempts. A provider-requested wait over one minute stops the run, which can be repeated after that interval.

## Publish to GitHub Pages

The [Portable workflow](.github/workflows/portable-pages.yml) runs only when manually requested. Its source is this code repository, and its deployment artifact contains only the staged static tree. Select **Settings → Pages → Source → GitHub Actions** on the repository that will host the site. Pages from a private repository requires an eligible GitHub plan. A public site can also be hosted in a separate publication repository while the application repository remains private. [GitHub Pages availability and limits](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits)

1. Select **Actions → Prepare openMusiXplora Portable → Run workflow** on the default branch. The default prepares a downloadable Pages artifact with public links verified. This is a rehearsal.
2. For the authorized rollout, select **Publish the verified site** when starting the workflow. Only the deployment job has Pages write permission. Its archive includes `.nojekyll`, the custom 404, edition register and versioned site.
3. As an alternative for a separate publication repository, place the **contents** of the verified site directory on its `gh-pages` branch and select **Deploy from a branch → gh-pages → /(root)**. Preserve hidden files including `.nojekyll` and `.gitattributes`. Keep the transport ZIP and code outside the publishing tree. The working link convention is `version/1/record.html?lang=en&id=4013925` under any project prefix. [GitHub Pages deployment methods](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages)

### Independent static repository

To keep the application and its Git history private, prepare the first commit in a fresh directory *outside* any existing checkout. Use the same verified tree as the workflow. The following commands operate locally.

```sh
python3 ops/prepare_pages.py /path/to/portable-site --public-links
mkdir /path/to/portable-publication
cp -R /path/to/portable-site/. /path/to/portable-publication/
git -C /path/to/portable-publication init --initial-branch=gh-pages
git -C /path/to/portable-publication add --all
git -C /path/to/portable-publication diff --cached --stat
```

The staged tree starts at `index.html` and includes `.nojekyll`, `404.html` and `version/1/`. It contains no application checkout or tokens. Review the tree and create its initial commit when publication is authorized. Use a separate, empty GitHub repository for that commit and configure Pages to serve the root of `gh-pages`. The URLs will use the separate repository name. This route needs no GitHub credentials in the staging command.

### Resolver targets

Use physical files for redirects. The published target for the Kinoorgel is the [Edition 1 record on GitHub Pages](https://modavis-project.github.io/open-musixplora/version/1/record.html?lang=en&id=4013925). This target returns HTTP 200 on a static host. The server-style convenience path `/version/1/en/id/4013925` can display a record via the custom 404 page, but its HTTP status remains 404. Machine clients need the specific JSON, JSON-LD or Turtle file. The compact Pages tree contains selected RDF files. A complete machine-format mirror requires materializing and qualifying its format files, or routing each supported format to a separately verified provider. See the [resolver fallback guide](ops/STATIC_FALLBACK.md).

After rollout, compare the live HTTPS site to the locally staged deployment copy. Set `BASE` to the URL reported by GitHub, including its trailing slash.

```sh
python3 ops/github_pages.py check dist/portable-public \
  --edition-id ed-3d4263b7e07af35d2133 \
  --index-sha256 5d7a352d0e4f387febc55802e4ab87fab92fbda9fe62a7fbe99d3fb9eba5d4cd \
  --navigator-revision nl-5d29b6614a613e13fed8 \
  --base-url "$BASE" --record 'c0132 ' --evidence 6a65fa28ae977afe23c1c322-19527
```

The trailing space in that original ID is significant. The check covers the nested prefix, HTTP content types, the custom 404 and byte identity of the selected record and source reference. GitHub limits a published site to 1 GB. Check the combined size before adding another complete edition under the same project URL. The [static build guide](STATIC_PAGES.md) describes rebuilding and the edition register.
