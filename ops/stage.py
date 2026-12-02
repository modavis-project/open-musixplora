"""Stage a reviewed edition on the modavis VPS and start its two private replicas.

The public virtual host is activated separately. Transfer only the nominated
release directory. Immutable destinations are addressed by a content manifest.
"""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
from datetime import date
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
REMOTE = os.environ.get("OPENMXP_VPS_ROOT", "/srv/open-musixplora")
if not re.fullmatch(r"(?:/[a-zA-Z0-9_-][a-zA-Z0-9_.-]*)+", REMOTE):
    raise ValueError("OPENMXP_VPS_ROOT must be an absolute deployment directory")
HOST = os.environ.get("OPENMXP_SSH_HOST", "modavis")
GIB = 1024**3
FLOOR = 8*GIB
MIB = 1024**2
STANDARD_BUILD_HEADROOM = 250*MIB
SNAPSHOT_FILES = ("place-snapshot.json", "place-snapshot.zip", "place-snapshot-manifest.json")


def ssh(command, *, input=None):
    return subprocess.run(["ssh", "-o", "BatchMode=yes", HOST, command], input=input, text=True,
                          check=True, stdout=subprocess.PIPE).stdout


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(8*1024**2), b""):
            sha.update(block)
    return sha.hexdigest()


def inventory(base, files):
    manifest = []
    for f in sorted(files):
        if f.is_symlink() or not f.is_file():
            raise ValueError(f"Expected a regular release file: {f}")
        name = str(f.relative_to(base))
        if not re.fullmatch(r"[A-Za-z0-9._+@/-]+", name) or any(part.startswith(".") for part in Path(name).parts):
            if name != ".dockerignore":
                raise ValueError(f"Unexpected deployment file name: {name!r}")
        manifest.append((name, f.stat().st_size, digest(f)))
    if not manifest:
        raise ValueError("An empty directory cannot be staged")
    checksum = "".join(f"{sha}  {name}\n" for name, _, sha in manifest)
    return manifest, checksum, hashlib.sha256(checksum.encode()).hexdigest()[:20]


def regular_tree(base):
    files = []
    for f in base.rglob("*"):
        if f.is_symlink() or not (f.is_file() or f.is_dir()):
            raise ValueError(f"Special release entry: {f}")
        if f.is_file():
            files.append(f)
    return files


def transfer(arguments):
    """Monitor the shared VPS headroom while copying into an isolated destination."""
    process = subprocess.Popen(["rsync", *arguments])
    try:
        while process.poll() is None:
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                available = int(ssh(f"df -B1 --output=avail {REMOTE} | tail -1").strip())
                if available < FLOOR:
                    process.terminate()
                    raise SystemExit(f"Transfer paused: {available/GIB:.2f} GiB remain on the VPS.")
        if process.returncode:
            raise subprocess.CalledProcessError(process.returncode, process.args)
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=10)


def stage(base, files, remote_parent, expected=None, *, headroom=STANDARD_BUILD_HEADROOM):
    rows, checksum, key = inventory(base, files)
    for name, size, sha in rows:
        if expected and name in expected and expected[name] != sha:
            raise SystemExit(f"Checksum differs from the approved download manifest for {name}")
    directory = f"{REMOTE}/{remote_parent}/{key}"
    partial = directory + ".partial"
    verification = f"cd {directory}; sha256sum --quiet -c '{REMOTE}/receipts/{remote_parent}-{key}.sha256'"
    if ssh(f"if test -d {directory}; then echo present; fi").strip():
        ssh(verification)
        return directory, key
    ssh(f"mkdir -p {REMOTE}/{remote_parent} {REMOTE}/receipts {partial}")
    # A database transferred earlier can be hard-linked into the final release.
    # The prior file's own receipt is checked before the release check below.
    remaining = []
    for name, size, sha in rows:
        if remote_parent == "releases":
            blob = f"{REMOTE}/blobs/{sha}"
            if ssh(f"if test -f {blob}; then echo present; fi").strip():
                ssh(f"mkdir -p {partial}/{Path(name).parent}; if test ! -e {partial}/{name}; then ln {blob} {partial}/{name}; fi")
                continue
        remaining.append((name, size, sha))
    # Reserve the full remaining transfer and image layer budget. A retry may
    # need a temporary copy of an existing file while rsync verifies its delta.
    available = int(ssh(f"df -B1 --output=avail {REMOTE} | tail -1").strip())
    pending_size = sum(size for _, size, _ in remaining)
    if available - pending_size - headroom < FLOOR:
        raise SystemExit(f"Storage hold: free {available/GIB:.2f} GiB, transfer {pending_size/GIB:.2f} GiB, reserve {FLOOR/GIB:.0f} GiB.")
    if remaining:
        with tempfile.NamedTemporaryFile("w") as paths:
            for name, _, _ in remaining:
                paths.write(name + "\n")
            paths.flush()
            transfer(["-rlt", "--checksum", "--inplace", "--files-from", paths.name, str(base)+"/", f"{HOST}:{partial}/"])
    receipt = f"{REMOTE}/receipts/{remote_parent}-{key}.sha256"
    # Verify remotely before upgrading the partial directory to its immutable name.
    ssh(f"umask 077; cat > {receipt}.pending", input=checksum)
    ssh(f"set -eu; cd {partial}; sha256sum --quiet -c {receipt}.pending; "
        f"find . -type d -exec chmod 755 '{{}}' +; find . -type f -exec chmod 644 '{{}}' +; "
        f"test $(df -B1 --output=avail {REMOTE} | tail -1) -ge {FLOOR}; "
        f"mv {receipt}.pending {receipt}; mv {partial} {directory}")
    return directory, key


def stage_database(path):
    if path.name not in ("catalogue.sqlite", "discovery.sqlite") or not path.is_file() or path.is_symlink():
        raise SystemExit("Only verified catalogue.sqlite or discovery.sqlite files may be pre-staged.")
    sha = digest(path)
    target = f"{REMOTE}/blobs/{sha}"
    ssh(f"umask 077; mkdir -p {REMOTE}/blobs")
    if not ssh(f"if test -f {target}; then echo present; fi").strip():
        available = int(ssh(f"df -B1 --output=avail {REMOTE} | tail -1").strip())
        if available - path.stat().st_size - 250*1024**2 < FLOOR:
            raise SystemExit("Storage hold: database transfer would exceed the shared VPS budget.")
        transfer(["-rt","--checksum","--inplace",str(path),f"{HOST}:{target}.partial"])
        ssh(f"set -eu; cd {REMOTE}/blobs; echo '{sha}  {sha}.partial' | sha256sum --quiet -c -; "
            f"chmod 644 {sha}.partial; mv {sha}.partial {sha}")
    ssh(f"cd {REMOTE}/blobs; echo '{sha}  {sha}' | sha256sum --quiet -c -")
    print(f"Verified database blob {path.name} {sha}")


def stage_application_delta(base, code, source, reference, image_digest, local_base_guard):
    """Install only changed, checksummed files over a verified local runtime."""
    if not re.fullmatch(r"[a-f0-9]{20}", source):
        raise ValueError("Expected a verified full application build-context identifier")
    app_dir = f"{REMOTE}/builds/{source}"
    original_receipt = f"{REMOTE}/receipts/builds-{source}.sha256"
    original = ssh(f"set -eu; test -d {app_dir}; test ! -L {app_dir}; cd {app_dir}; "
                   f"sha256sum --quiet -c {original_receipt}; cat {original_receipt}")
    if hashlib.sha256(original.encode()).hexdigest()[:20] != source:
        raise ValueError("Base context differs from its retained build receipt")
    old = {}
    for line in original.splitlines():
        sha, separator, name = line.partition("  ")
        if (not separator or not re.fullmatch(r"[a-f0-9]{64}", sha)
                or not re.fullmatch(r"[A-Za-z0-9._+@/-]+", name) or name.startswith("/")
                or ".." in Path(name).parts or name in old):
            raise ValueError("Invalid base context receipt")
        old[name] = sha
    rows, _, _ = inventory(base, code)
    new = {name: sha for name, _, sha in rows}
    if set(old) - set(new):
        raise ValueError("Removing a deployed file requires a complete application rebuild")
    builds_only = {"Dockerfile", ".dockerignore", "compose.yaml"}
    unchanged = {"editions.py", "compose.yaml", "vocabulary-data.json",
                 *("public-data/" + name for name in SNAPSHOT_FILES)}
    if any(old.get(name) != new.get(name) for name in unchanged):
        raise ValueError("Runtime deltas require unchanged Compose, edition logic and packaged sources")
    expected = {name: sha for name, sha in old.items() if name not in builds_only}
    verify = "\n".join((
        "from hashlib import file_digest",
        "from pathlib import Path",
        "base = Path('/app')",
        f"expected = {expected!r}",
        "for path, checksum in expected.items():",
        "    with (base / path).open('rb') as stream:",
        "        if file_digest(stream, 'sha256').hexdigest() != checksum:",
        "            raise SystemExit('Installed runtime differs from its context: ' + path)",
        "",
    ))
    ssh(f"set -eu; {local_base_guard} "
        f"docker run --rm -i --network none --read-only --cap-drop ALL --memory 128m "
        f"--security-opt no-new-privileges --entrypoint python {reference} -", input=verify)
    updated = [(name, size) for name, size, sha in rows if name not in builds_only and old.get(name) != sha]
    if not updated:
        raise ValueError("No application files differ from the verified local runtime")
    headroom = max(32*MIB, 4 * sum(size for _, size in updated))
    with tempfile.TemporaryDirectory(prefix="openmxp-app-overlay-") as folder:
        overlay = Path(folder)
        for name, _ in updated:
            path = overlay / name
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(base / name, path)
        (overlay / "Dockerfile").write_text(f"FROM {reference}\nCOPY . /app/\n", encoding="utf-8")
        (overlay / ".dockerignore").write_text("Dockerfile\n.dockerignore\n", encoding="utf-8")
        directory, digest_key = stage(overlay, regular_tree(overlay), "app-overlays", headroom=headroom)
    tag = hashlib.sha256((digest_key + "\n" + image_digest).encode()).hexdigest()[:20]
    ssh(f"set -eu; cd {directory}; {local_base_guard} "
        "docker_storage=$(docker info --format '{{.DockerRootDir}}'); "
        f'test $(df -B1 --output=avail "$docker_storage" | tail -1) -ge {FLOOR + headroom}; '
        f"docker build --pull=false --label org.opencontainers.image.title=openMusiXplora "
        f"--tag open-musixplora:{tag} . >&2; "
        f'test $(df -B1 --output=avail "$docker_storage" | tail -1) -ge {FLOOR}')
    return app_dir, tag, directory


def public_snapshot_files(directory):
    paths = [directory / name for name in SNAPSHOT_FILES]
    inventory(directory, paths)
    manifest = json.loads(paths[-1].read_bytes())
    members = manifest["files"]
    if len(members) != 2 or {item["name"] for item in members} != set(SNAPSHOT_FILES[:-1]):
        raise ValueError("Unexpected public place-snapshot manifest inventory")
    for item in members:
        path = directory / item["name"]
        if path.stat().st_size != item["bytes"] or digest(path) != item["sha256"]:
            raise ValueError(f"Public place-snapshot checksum mismatch for {path.name}")
    return paths


def visualization_files(directory, edition, catalogue=None, count=None):
    """Use the runtime's validators and copy only the reviewed sidecar formats."""
    from catalogue import PRESENCE_FILE, published_presence
    import event_cohorts
    import relationship_graph
    import sound_sampling
    import structured_search

    if not re.fullmatch(r"ed-[a-f0-9]{20}", edition or ""):
        raise ValueError("Expected a data edition for visualization sidecars")
    folder = directory / edition
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("Expected a regular sidecar directory for the selected edition")
    pairs = ((relationship_graph.DESCRIPTOR, relationship_graph.TOPOLOGY),
             (event_cohorts.RECEIPT, event_cohorts.FILE),
             (structured_search.RECEIPT, structured_search.FILE))
    singles = (PRESENCE_FILE, sound_sampling.COVERAGE_FILE)
    allowlist = set(singles).union(*(set(pair) for pair in pairs))
    files = {path.name: path for path in folder.iterdir()}
    if not files or set(files) - allowlist:
        raise ValueError("Unexpected visualization sidecar inventory")
    inventory(folder, files.values())
    if any((receipt in files) != (payload in files) for receipt, payload in pairs):
        raise ValueError("Visualization sidecar descriptor and payload must be supplied together")
    descriptors = {name: json.loads(files[name].read_bytes())
                   for name in (*singles, event_cohorts.RECEIPT, structured_search.RECEIPT) if name in files}
    base_releases = {descriptor.get("catalogue") for descriptor in descriptors.values()}
    if catalogue is not None:
        base_releases.add(catalogue)
    if len(base_releases) > 1 or any(not re.fullmatch(r"mxp-[a-f0-9]{16}", base or "") for base in base_releases):
        raise ValueError("Visualization sidecars do not match the catalogue release")
    base = next(iter(base_releases), None)
    topology = relationship_graph.topology(directory, edition)
    if topology and count is not None and topology[1].get("records") != count:
        raise ValueError("Graph topology count does not match the catalogue release")
    event_cohorts._verified(directory, edition)
    structured_search._verified(directory, edition, base)
    sound_sampling.load_coverage(directory, edition, base)
    if PRESENCE_FILE in files:
        if count is None:
            count = descriptors[PRESENCE_FILE]["records"]
        published_presence(directory, edition, base, count)
    return files.values()


@contextmanager
def application_context(public_data=None, visualization_data=None, edition=None, catalogue=None, count=None):
    code = [ROOT / name for name in ("server.py","catalogue.py","views.py","resources.py","editions.py",
                                      "public_identifiers.py","scholarship.py","edition_credits.py","edition_dates.py","edition_description.py","ontology_profile.py","graph_distributions.py","guides.py","legal_notices.py","graph.py","negotiation.py","vocabulary.py","snapshot_access.py",
                                      "place_visualization.py","visualizations.py","chronology.py","relationship_overview.py",
                                      "relationship_graph.py","object_history.py","sound_sampling.py",
                                      "event_cohorts.py","record_comparison.py","research_selection.py",
                                      "advanced_search.py","structured_search.py","vocabulary_rdf.py",
                                      "documentation.py","documentation_core.py","documentation_data.py","documentation_access.py",
                                      "person_evidence.py", "person_matching.py", "selection_coverage.py", "activity_selection.py",
                                      "geo_cohorts.py", "cohort_overview.py", "field_search.py", "navigator_links.py",
                                      "portable_records.py", "static_editions_reader.py", "archived_members.py", "derived_index_files.py")]
    code += [ROOT / n for n in ("Dockerfile", ".dockerignore", "compose.yaml", "vocabulary-data.json")]
    code += regular_tree(ROOT / "web")
    import navigator_links
    folder = navigator_links.folder(navigator_links.EDITION)
    inputs = {path.relative_to(ROOT): path for path in code}
    if edition is None or edition == navigator_links.EDITION:
        bundle = navigator_links.read(folder, navigator_links.EDITION)
        if not bundle or bundle[0]["sha256"] != navigator_links.RELEASE_SHA256:
            raise ValueError("Set OPENMXP_NAVIGATOR_LINKS to the prepared Edition 1 supplement directory")
        info = bundle[0]
        relative = Path("public-data/navigator-links") / navigator_links.EDITION
        for name in ("manifest.json", info["file"], *(bucket + ".json.gz" for bucket in sorted(info["shards"]))):
            inputs[relative / name] = folder / name
    public_data = public_data or ROOT / "public-data"
    inputs.update({Path("public-data") / path.name: path for path in public_snapshot_files(public_data)})
    if visualization_data is not None:
        paths = visualization_files(visualization_data, edition, catalogue, count)
        inputs.update({Path("web/visualization-data") / edition / path.name: path for path in paths})
    with tempfile.TemporaryDirectory(prefix="openmxp-build-context-") as folder:
        context = Path(folder)
        for name, source in inputs.items():
            target = context / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        yield context, [context / name for name in inputs]


def stage_image(runtime_base=None, delta_from=None, **overrides):
    with application_context(**overrides) as (base, code):
        return build_image(base, code, runtime_base, delta_from)


def build_image(base, code, runtime_base, delta_from):
    headroom = STANDARD_BUILD_HEADROOM
    base_arg = ""
    local_base_guard = ""
    if runtime_base:
        if not re.fullmatch(r"[a-f0-9]{20}", runtime_base):
            raise ValueError("Select the existing open-musixplora image tag from a deployment receipt")
        reference = f"open-musixplora:{runtime_base}"
        template = "'{{.Id}} {{.Config.User}} {{index .Config.Labels \"org.opencontainers.image.title\"}}'"
        image_digest, user, title = ssh(f"docker image inspect {reference} --format {template}").split()
        if not re.fullmatch(r"sha256:[a-f0-9]{64}", image_digest) or (user, title) != ("10001:10001", "openMusiXplora"):
            raise ValueError("The application build base must be a local openMusiXplora runtime")
        # All runtime layers are already installed. Allow for a new context,
        # intermediate copies and the derived image while preserving FLOOR.
        headroom = max(64*MIB, 3 * sum(path.stat().st_size for path in code))
        base_arg = f"--pull=false --build-arg OPENMXP_BASE={reference} "
        format_id = "'{{.Id}}'"
        local_base_guard = f'test "$(docker image inspect {reference} --format {format_id})" = {image_digest};'
        if delta_from:
            return stage_application_delta(base, code, delta_from, reference, image_digest, local_base_guard)
    app_dir, source_tag = stage(base, code, "builds", headroom=headroom)
    tag = (hashlib.sha256((source_tag + "\n" + image_digest).encode()).hexdigest()[:20]
           if runtime_base else source_tag)
    ssh(f"set -eu; cd {app_dir}; "
        "docker_storage=$(docker info --format '{{.DockerRootDir}}'); "
        'test -n "$docker_storage"; '
        f'test $(df -B1 --output=avail "$docker_storage" | tail -1) -ge {FLOOR + headroom}; '
        + local_base_guard
        + f"docker build {base_arg}--label org.opencontainers.image.title=openMusiXplora "
          f"--tag open-musixplora:{tag} . >&2; "
          f'test $(df -B1 --output=avail "$docker_storage" | tail -1) -ge {FLOOR}')
    return app_dir, tag, None


def release_files(release):
    """Only two ready databases and the public manifest's explicitly listed files."""
    databases = [release / name for name in ("catalogue.sqlite", "discovery.sqlite")]
    folder = release / "downloads"
    manifest = folder / "manifest.json"
    sums = folder / "SHA256SUMS"
    if not all(f.is_file() and not f.is_symlink() for f in [*databases, manifest, sums]):
        raise SystemExit("Missing verified catalogue, discovery database or download manifest.")
    entries = json.loads(manifest.read_text())["files"]
    names = set()
    expected = {}
    files = []
    for item in entries:
        name = item["name"]
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]*", name) or name in names or name in {"SHA256SUMS","manifest.json"}:
            raise SystemExit(f"Invalid download file name {name!r}")
        names.add(name)
        if not re.fullmatch(r"[0-9a-f]{64}", item["sha256"]):
            raise SystemExit(f"Invalid checksum for {name!r}")
        path = folder / name
        if not path.is_file() or path.is_symlink() or path.stat().st_size != item["bytes"]:
            raise SystemExit(f"Size or file type mismatch for {name}")
        files.append(path)
        expected[name] = item["sha256"]
    expected["manifest.json"] = digest(manifest)
    recorded = {}
    for line in sums.read_text("ascii").splitlines():
        sha, separator, name = line.partition("  ")
        if not separator or name in recorded:
            raise SystemExit("Invalid SHA256SUMS")
        recorded[name] = sha
    if recorded != expected:
        raise SystemExit("Manifest and SHA256SUMS disagree.")
    expected = {"downloads/"+name:sha for name, sha in expected.items()}
    return [*databases, *files, manifest, sums], expected


def stage_packages(release, immutable_only=False):
    """Transfer manifest-listed files and discovery while the larger DB is in flight."""
    files, expected = release_files(release)
    rows, _, key = inventory(release, files)
    by_name = {name:(size,sha) for name,size,sha in rows}
    if any(by_name[name][1] != wanted for name,wanted in expected.items()):
        raise SystemExit("Download checksum mismatch before upload")
    blobs = f"{REMOTE}/blobs"
    ssh(f"umask 077; mkdir -p {blobs}")
    catalogue_size, catalogue_sha = by_name["catalogue.sqlite"]
    present = ssh(f"find {blobs} -maxdepth 1 -type f -name '*{catalogue_sha}*' -printf '%s\n'")
    remaining_database = max(0,catalogue_size - max([0, *map(int,present.split())]))
    seen = set(ssh(f"find {blobs} -maxdepth 1 -type f -printf '%f\n'").splitlines())
    pending = [(name,size,sha) for name,size,sha in rows if name != "catalogue.sqlite" and sha not in seen]
    if immutable_only:
        frozen = {"discovery.sqlite", "catalogue-csv.zip", "catalogue.sqlite.gz", "catalogue.jsonl.gz",
                  "evidence.jsonl.gz","external-concordance.json","vocabulary.json","dataset.json"}
        pending = [row for row in pending if Path(row[0]).name in frozen]
    available = int(ssh(f"df -B1 --output=avail {REMOTE} | tail -1").strip())
    needed = sum(size for _,size,_ in pending)
    if available - needed - remaining_database - 250*1024**2 < FLOOR:
        raise SystemExit("Storage hold: concurrent database and bundle transfers would exceed the VPS budget.")
    print(f"Pre-staging {len(pending)} files, {needed:,} bytes; concurrent DB remainder {remaining_database:,} bytes.", flush=True)
    for name, _, sha in pending:
        partial = f"{blobs}/.{sha}.upload"
        transfer(["-rt","--checksum","--inplace",str(release / name),f"{HOST}:{partial}"])
        ssh(f"set -eu; cd {blobs}; echo '{sha}  .{sha}.upload' | sha256sum --quiet -c -; "
            f"chmod 644 .{sha}.upload; mv .{sha}.upload {sha}")
        print(f"Verified {name}", flush=True)
    print(f"Verified requested non-catalogue files for bundle {key}.", flush=True)



def reuse_bundle(key):
    """Verify the installed bundle in place. No release file is transferred or copied."""
    if not re.fullmatch(r"[0-9a-f]{20}", key):
        raise SystemExit("Expected the 20-character bundle digest from a deployment receipt.")
    directory = f"{REMOTE}/releases/{key}"
    manifest = f"{REMOTE}/receipts/releases-{key}.sha256"
    ssh(f"set -eu; test -d {directory}; test ! -L {directory}; test -s {manifest}; "
        f'test "$(sha256sum {manifest} | cut -c1-20)" = {key}; '
        f"cd {directory}; sha256sum --quiet -c {manifest}; "
        f"test $(df -B1 --output=avail {REMOTE} | tail -1) -ge {FLOOR}")
    return directory, key


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--release-dir", type=Path)
    mode.add_argument("--reuse-bundle", metavar="BUNDLE_DIGEST",
                      help="Verify an installed release in place and stage a read-only runtime")
    mode.add_argument("--prestage-database", type=Path)
    mode.add_argument("--prestage-files", type=Path)
    mode.add_argument("--prestage-immutable", type=Path)
    mode.add_argument("--build-only", action="store_true")
    parser.add_argument("--no-start", action="store_true",
                        help="Stage and check the release without starting persistent replicas")
    parser.add_argument("--issued", type=date.fromisoformat,
                        help="Proposed issue date for the reviewed candidate; publication assigns the date and number")
    parser.add_argument("--runtime-base", metavar="APP_TAG",
                        help="Reuse a verified local openMusiXplora runtime for a code-only bundle update")
    parser.add_argument("--delta-from", metavar="BUILD_CONTEXT",
                        help="Send only additions and changes to the verified full runtime context")
    parser.add_argument("--public-data", type=Path, metavar="DIRECTORY",
                        help="Use a verified release's place-snapshot files instead of the checkout sample")
    parser.add_argument("--visualization-data", type=Path, metavar="DIRECTORY",
                        help="Install reviewed sidecars from the selected edition's subdirectory")
    parser.add_argument("--expected-edition", metavar="EDITION_ID",
                        help="Require the staged deployment to use this exact data edition")
    args = parser.parse_args()
    if args.no_start and not (args.release_dir or args.reuse_bundle):
        parser.error("--no-start requires --release-dir or --reuse-bundle")
    if args.delta_from and not args.runtime_base:
        parser.error("--delta-from requires --runtime-base and --reuse-bundle")
    if args.runtime_base and not args.reuse_bundle:
        parser.error("--runtime-base requires --reuse-bundle")
    if (args.public_data or args.visualization_data or args.expected_edition) and not (
            args.release_dir or args.reuse_bundle or args.build_only):
        parser.error("Application context options require an application build")
    if args.expected_edition is not None and not re.fullmatch(r"ed-[a-f0-9]{20}", args.expected_edition):
        parser.error("--expected-edition requires an exact data edition ID")
    if not args.expected_edition and (args.visualization_data or (args.public_data and not args.build_only)):
        parser.error("Specify the expected edition when installing reviewed deployment assets")
    overrides = {"public_data": args.public_data, "visualization_data": args.visualization_data,
                 "edition": args.expected_edition}
    if "OPENMXP_VPS_ROOT" in os.environ:
        ssh(f"test -d {REMOTE}")
    ssh(f"umask 077; mkdir -p {REMOTE}/receipts")
    if args.prestage_files or args.prestage_immutable:
        locks = [".asset-stage.lock"]
    elif args.build_only:
        locks = [".image-stage.lock"]
    elif args.release_dir or args.reuse_bundle:
        locks = [".stage.lock", ".asset-stage.lock", ".image-stage.lock"]
    else:
        locks = [".stage.lock"]
    flocks = " ".join(f"flock -n {REMOTE}/{lock}" for lock in locks)
    lock = subprocess.Popen(["ssh", "-o", "BatchMode=yes", HOST,
                             f"{flocks} sh -c 'echo locked; cat >/dev/null'"],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        if lock.stdout.readline().strip() != "locked":
            raise SystemExit("Another openMusiXplora stage is running.")
        if args.prestage_files or args.prestage_immutable:
            target = args.prestage_files or args.prestage_immutable
            stage_packages(target.resolve(strict=True), bool(args.prestage_immutable))
            return
        if args.build_only:
            print("Verified runtime build", *stage_image(**overrides)[:2])
            return
        if args.prestage_database:
            stage_database(args.prestage_database)
            return
        if args.reuse_bundle:
            release_dir, release_key = reuse_bundle(args.reuse_bundle)
        else:
            release = args.release_dir.resolve(strict=True)
            files, expected = release_files(release)
            release_dir, release_key = stage(release, files, "releases", expected)
        if args.visualization_data:
            manifest = json.loads(ssh(f"cat {release_dir}/downloads/manifest.json"))
            dataset = json.loads(ssh(f"cat {release_dir}/downloads/dataset.json"))
            overrides.update(catalogue=manifest["release"], count=dataset["counts"]["entities"])
        app_dir, tag, overlay = stage_image(args.runtime_base, args.delta_from, **overrides)
        archive = f"{REMOTE}/editions"
        edition = ssh(f"cd {app_dir}; python3 editions.py --release {release_dir} "
                      f"--public-data {app_dir}/public-data --vocabulary {app_dir}/vocabulary-data.json").strip()
        if not re.fullmatch(r"ed-[0-9a-f]{20}", edition):
            raise SystemExit("Cannot identify the reviewed edition.")
        if args.expected_edition and edition != args.expected_edition:
            raise SystemExit(f"Staged edition {edition} differs from the expected {args.expected_edition}.")
        date_arg = f" {args.issued.isoformat()}" if args.issued else ""
        retained = ssh(f"python3 - {release_dir} {app_dir} {archive} {edition}{date_arg}",
                       input=(ROOT / "ops" / "retain_edition.py").read_text()).strip()
        if retained not in {f"{archive}/{edition}", f"{archive}/.staged/{edition}", f"{archive}/.packages/{edition}"}:
            raise ValueError("Unexpected candidate directory")
        inside = "/editions" + retained[len(archive):]
        ssh(f"docker run --rm -i --network none --read-only --memory 768m --cpus 1.5 "
            f"--tmpfs /tmp:size=32m,mode=1777 --security-opt no-new-privileges --cap-drop ALL -v {archive}:/editions:ro "
            f"open-musixplora:{tag} python - {inside} {edition}",
            input=(ROOT / "ops" / "check_candidate.py").read_text())
        slot = tag[:8] + release_key[:8]
        project = "open-musixplora-" + slot
        candidate = (f"APP_BUILD_TAG={tag}\nRELEASE_DIR={release_dir}\nDEPLOYMENT_SLOT={slot}\n"
                     f"EDITIONS_DIR={archive}\n")
        envpath = f"{REMOTE}/receipts/{tag}-{release_key}-{slot}.env"
        ssh(f"umask 077; cat > {envpath}", input=candidate)
        receipt = {"build": tag, "bundle": release_key, "slot": slot, "project": project,
                   "compose_dir": app_dir, "candidate_env": envpath, "release_dir": release_dir,
                   "edition": edition, "editions_dir": archive, "retained": retained,
                   "private_candidate_checks": "passed"}
        if overlay:
            receipt["application_overlay"] = overlay
        if args.no_start:
            print(json.dumps({**receipt, "replicas": "not started"}, indent=2))
            return
        if not ssh(f"if test -s {archive}/published.json; then echo registered; fi").strip():
            print(json.dumps({**receipt, "replicas": "pending initial publication or register migration"}, indent=2))
            return
        command = (f"set -eu; cd {app_dir}; "
                   f"docker compose --env-file {envpath} -p {project} config -q; ")
        for name in ("primary","mirror"):
            command += (f"docker compose --env-file {envpath} -p {project} up --wait --wait-timeout 90 "
                        f"--no-deps --no-build {name} >&2; ")
        ssh(command)
        print(json.dumps({**receipt, "replicas": "healthy"}, indent=2))
    finally:
        lock.stdin.close()
        lock.wait(timeout=12)


if __name__ == "__main__":
    main()
