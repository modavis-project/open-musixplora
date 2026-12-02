# Operating openMusiXplora

The service has two read-only catalogue replicas on one Docker host. Nginx Proxy Manager sends normal requests to the primary and retries eligible reads on the mirror after a connection failure, timeout or gateway error. Both replicas read the same immutable release. A host or disk failure affects both. The separate static edition and offline downloads provide recovery on other infrastructure.

## Staging a release

Build and verify the edition on separate storage. The release root contains `catalogue.sqlite`, `discovery.sqlite` and `downloads/` with the public release files, manifest and checksums.

Run `python3 ops/check_w3id.py` locally to exercise the proposed identifiers against Apache. The resolver proposal is under `w3id/musixplora`. Only after separate authorization would its two files be placed under `ids/musixplora/` in the upstream W3ID repository. The independent static target has a separate procedure for generating the alternate configuration and rehearsing the switch and rollback. [Static target and rollback](STATIC_FALLBACK.md)

The VPS alias is `modavis`. The operational directory is `~/deployments/open-musixplora`. Install the matching operator tools in its `ops/` subdirectory before using them. Capture a baseline of the running containers before first activation, for example:

```sh
umask 077
mkdir -p ~/deployments/open-musixplora/receipts
cd ~/deployments/open-musixplora
docker inspect --format '{{.Name}} {{.State.StartedAt}} {{.RestartCount}}' $(docker ps -q) | sort > receipts/neighbors-before.txt
```

Use `python3 ops/stage.py --build-only` to verify the runtime image without a data transfer. To transfer an independently accepted database early, use `python3 ops/stage.py --prestage-database /path/to/catalogue.sqlite`. The final release reuses that verified file via a hard link. When a public catalogue database is already in transit, `--prestage-immutable /path/to/release` transfers the independently approved data packages under separate checksums. `--prestage-files /path/to/release` accepts all files from a final verified manifest. Both commands keep unrelated staging directories and source documents outside the transfer.

After the release has been approved for deployment, run `python3 ops/stage.py --release-dir /path/to/approved/release` from the checkout. It checks available capacity, preserves 8 GiB on this shared host, transfers the approved files to an isolated staging directory and verifies each SHA-256 digest remotely. A content manifest names each immutable deployment directory. The build context includes application source, the reviewed vocabulary and frontend assets. The catalogue is bind-mounted once, read-only, into both replicas.

The command prints a deployment slot, project, build directory and Compose environment receipt. Archival versions can coexist without reusing container names or addresses. Reserve enough space to retain each cited edition alongside its successors. Never prune unrelated images, volumes, build caches or historical services to make room.

### Running candidates and retaining rollback

Keep the serving primary and mirror running. Use the local preview and tests for
ordinary development. Run builds and full archive verification off the VPS when
possible. Reserve a running candidate pair for a VPS integration or cutover
test, and record who owns it and when that test ends. Pass `--no-start` with
`--release-dir` or `--reuse-bundle` to stage a candidate and run its isolated
runtime check without starting persistent replicas. The receipt includes the
build directory, environment file and project name for a later integration
test. Use `docker compose up --no-deps --no-build --no-recreate --wait primary mirror`
with those receipt values when a VPS test is ready to start.

Test one candidate at a time. The existing `ops/probe.sh` checks both replicas
over the Docker network and exercises failover through a temporary loopback
proxy. Public routing remains in place until activation. When a test ends
without activation, stop its two containers once their dependencies have been
checked. For an activated candidate, verify the public routes and let existing
connections to the previous pair drain before retiring it.

Before stopping a pair, check the effective Nginx configuration, Docker service
aliases, published ports, and any private preview dependencies. Coordinate with
any concurrent staging or route switch. Use `docker compose stop primary mirror`
from the build directory, with the exact `--env-file` and `-p` values from that
slot's receipt. Verify the public services after stopping the pair. Retain the
containers, image, Compose environment, read-only edition files, and a copy of
the exact prior proxy include. A stopped pair still provides an on-demand
rollback and consumes no recurring health-check CPU.

Keep one verified stopped rollback pair available on the VPS. At the next
maintenance review, reconcile other stopped test slots against the release
receipts and independent recovery copy before authorizing any removal.
Keep the published edition files and their manifests for as long as their
numbered URLs are supported.

## Publishing a data edition

For the first public issue of Datenausgabe 1, use the approved privacy-reviewed
edition and its dedicated register. The earlier issue was served for rehearsal.
Its files belong in private recovery and its register and slots are unsuitable
as public rollback targets. A recovery of the public edition must preserve the
privacy-reviewed catalogue, place supplement, concordance and manifests as a set.

The public number identifies the research content, including the catalogue records, evidence, vocabulary, external concordance and July place supplement. The package fingerprint `ed-…` binds the distribution manifests and vocabulary file. On both replicas, `editions/published.json` specifies the published numbers and the edition currently used for unversioned requests. The processes load a new register after its atomic replacement.

1. **Prepare and inspect.** Run `python3 ops/stage.py --release-dir /path/to/release` or `--reuse-bundle BUNDLE_DIGEST` for an application update. New data stays under `editions/.staged/ed-…/`. Staging checks response headers and content for an original ID, its HTML page, JSON, release metadata and the health endpoint through a loopback listener inside the proposed image. The receipt records the fingerprint and the verification result. For interactive inspection, use `python3 server.py --preview --release /path/to/retained/candidate` in a checkout with access to the retained directory.
2. **Test the serving software.** When a register exists, the staging command also starts the proposed replica pair. The pair initially serves the already published data. Test it before switching the route. If the new data needs a new reader, switch to the tested, compatible software first. A first installation produces the candidate receipt before starting a pair. Publish the initial edition and rerun staging to start the pair.
3. **Publish the reviewed data.** On the VPS, run the command below from the deployment root. Use the fingerprint from the receipt, the actual issue date and a brief factual change note in both languages. The register compares the normalized data with earlier editions and checks continuity of original IDs. Both replicas pick up the result on their next requests.

```sh
python3 ops/publication.py publish editions "$candidate" \
    --issued "$publication_date" --note-de "$german_change_note" --note-en "$english_change_note"
```

Changed scholarly data receives the next permanent number and becomes current. An independently issued correction follows the same rule. A new packaging of the same data is recorded under its original number. Its manifest and files have distinct URLs under `/version/{number}/packages/{fingerprint}/downloads/`. The original downloads keep their bytes. A repeat of the same fingerprint reuses its original registration. Staging or updating only the application leaves the selected edition intact.

Further data editions are expected annually. Review the data before assigning a new edition number. When the review finds no changes, record the actual review date and its outcome. This adds an entry to the edition history and retains the current number.

```sh
python3 ops/publication.py review editions --issued "$review_date" \
    --note-de "$german_review_note" --note-en "$english_review_note"
```

**Migration of an existing number register.** Import only editions that were already public. Set the first argument after the directory to the published default and supply any other issued fingerprints after it. For a legacy installation, use the fingerprint of its verified public default. It checks the retained number and component aliases against their original bindings.

```sh
python3 ops/publication.py bootstrap editions "$published_edition_fingerprint"
```

**Storage.** Builds, releases and retained editions belong on the same filesystem so each immutable file can be hard-linked into its edition. Place changed inputs in new files. To use an additional mounted volume, create a dedicated deployment directory on it, check the mount using `findmnt -T /path/to/deployment`, and point `OPENMXP_VPS_ROOT` to that absolute directory when running the staging command. For a migration, restore the complete verified history, including `editions/published.json`, the descriptors, component aliases, number bindings, package revisions, receipts and corresponding files, before switching the public route. Compare all numbered URLs and manifests on the new mount. The installer checks free space on the chosen data filesystem and on the Docker host. Preserve an independent copy on separate storage.

## Switching the public route

The first certificate is issued via the proxy's existing HTTP challenge path. With DNS in place and the default HTTP host serving `/.well-known/acme-challenge/`, the certificate command is:

```sh
docker exec npm-app-1 /opt/certbot/bin/certbot certonly --non-interactive --webroot \
    --webroot-path /data/letsencrypt-acme-challenge --cert-name open-musixplora \
    --domain musixplora.modavis.org --keep-until-expiring --agree-tos --key-type ecdsa
```

On the VPS, set `slot` to the staging receipt. The first two commands test the staged pair and dedicated virtual host. The third changes the public route.

```sh
cd ~/deployments/open-musixplora
sh ops/probe.sh "$slot"
sh ops/route.sh test "$slot"
sh ops/route.sh activate "$slot"
sh ops/install-renewal.sh
sh ops/neighbors.sh receipts/neighbors-before.txt
curl -fsS https://musixplora.modavis.org/healthz
python3 ops/check_http.py --origin https://musixplora.modavis.org
```

The proxy change is confined to an owned include. Changes to the main include file are limited to the openMusiXplora entry. The helper validates the configuration before a graceful reload and restores the prior files on failure. The renewal job checks only this certificate. All other services keep their existing containers, networks, ports and routes.

To roll back the selected data, run `python3 ops/publication.py select editions PUBLISHED_FINGERPRINT`. Both replicas serve that default and retain every published numbered URL. A floating request for an original ID introduced later redirects to the most recent edition that contains it. A request expressly pinned to an edition that predates the ID returns HTTP 404. Check the default and both old and new citations after the selection.

For an application rollback, run `sh ops/route.sh test PREVIOUS_SLOT`, then `sh ops/route.sh activate PREVIOUS_SLOT` for a compatible pair. Both commands verify the live register, current default and every published number and fingerprint on each target replica. Keep a tested compatible image and its deployment receipts. A dated deployment receipt establishes what was running on that date. For a first-deployment rollback, `sh ops/route.sh remove CURRENT_SLOT` detaches this virtual host.

If the previous pair is stopped, start its existing containers first. Use
`docker compose start --wait --wait-timeout 90 primary mirror` with its recorded
build directory, environment file and project name. Run `ops/probe.sh` before
switching traffic. If the previous route had extra configuration, restore its
saved include through the same configuration test and graceful reload, rather
than regenerating it from a different template.

## Independent copies

For the combined edition, follow the [openMusiXplora Portable build and hosting guide](../STATIC_PAGES.md). The older `static-<release>.tar.gz` archive preserves the original catalogue export. It remains available from the [distribution directory](https://musixplora.modavis.org/en/downloads) with its SHA-256 checksum. Extract it under a plain web server's document root to serve its bilingual HTML, JSON, source evidence and pagination files.

To rebuild the same archive, download `static-mirror-kit.zip` and `catalogue.sqlite.gz` from the same release. Verify their checksums, extract the kit and decompress the SQLite file in a dedicated working directory. Run `python3 static_mirror.py catalogue.sqlite mirror.tar.gz` from the extracted kit. The [static hosting guide](../STATIC_MIRROR.md) documents the directory structure and exceptional original IDs.

One Zenodo record version can hold a complete data edition with its rights information and checksums. After the authorized Zenodo publication, associate its issued version DOI with the corresponding scholarly edition. Take the index checksum from the independently verified local package. Run the following read-only Zenodo check against the authoritative local edition register.

```sh
python3 ops/publication.py bind-zenodo editions "$edition_fingerprint" \
    --record-id "$zenodo_version_record_id" --version-doi "$zenodo_version_doi" \
    --index-sha256 "$reviewed_index_sha256"
```

The command checks the public version record, the actual index and its source fingerprints against the retained catalogue, and the entire published ZIP against the index. It reads the ZIP as a stream. Only the verified identifiers, sizes, hashes and version-specific URLs enter `published.json`. A repeated registration is idempotent. A different DOI cannot replace an existing binding. Both replicas display the deposit in the edition API, its downloads page and its citation panels. For an installation still using the single `OPENMXP_ZENODO_DOI` / `OPENMXP_ZENODO_RELEASE` environment pair, that DOI remains visible for its matching edition until a permanent binding is recorded. Restore the register to recover all previously attached DOIs offline.

## Inspecting a deployment in Portainer

Use the operator’s deployment receipt to identify the active slot and the matching Compose project. Check the health and edition version on each replica after any switch.

In Portainer, open the VPS Docker environment and select **Containers**. Filter by the Compose project in the receipt to inspect the primary and mirror, their health, logs and resource usage. This project is created with Docker Compose. Use its recorded Compose environment for upgrades and the route helper for rollback. The proxy, Portainer and unrelated applications have separate projects and lifecycles. The [Portainer Docker stack guide](https://docs.portainer.io/user/docker/stacks) describes how Compose services are grouped.
