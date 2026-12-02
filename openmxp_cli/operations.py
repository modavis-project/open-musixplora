"""Local Portable and server workflows backed by the project's release tools."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from urllib.error import HTTPError

from .client import Client


VPS_ROOT = os.environ.get("OPENMXP_VPS_ROOT", "/srv/open-musixplora")
VPS_ORIGIN = "https://musixplora.modavis.org"
GIB = 1024**3
VPS_RESERVE = 8 * GIB
VPS_PATH = re.compile(r"(?:/[A-Za-z0-9_-][A-Za-z0-9_.-]*)+")

STATIC_PLAN = """openMusiXplora Portable on GitHub Pages

1. Use static restore to prepare Edition 1 from its verified ZIP or the public Zenodo record.
   To rebuild from retained source data, use static init.
2. Rehearse the project subpath using static serve.
3. Check the site with static check. Use static package for full reconstruction
   checks and a transport ZIP. Allow working space outside the publication tree.
4. For an authorized publication, use the manual Pages workflow or a separate publication branch.
   Keep .nojekyll and .gitattributes at the publication root.
5. After publication, run static check again with --base-url ending in /.
"""

SERVER_PLAN = f"""openMusiXplora application update

Public origin  {VPS_ORIGIN}
SSH alias      modavis
VPS directory  {VPS_ROOT}

1. Verify the local release and run the normal application checks off-host.
   For a code-only update, record the live slot and edition, then identify its
   verified bundle and existing runtime image from the deployment receipt.
2. Plan a candidate with server stage --reuse-bundle. Set --expected-edition
   and point --public-data to the exact reviewed snapshot for that edition.
   Reuse the verified runtime with --runtime-base and --delta-from when available.
3. Coordinate the VPS test and run server preflight first. The stage
   wrapper preserves the VPS's 8 GiB reserve and always passes --no-start.
4. During the authorized integration test, start only the candidate pair.
   Use ops/probe.sh on both replicas and run the route test before switching.
   Keep the live pair and its exact proxy configuration available for rollback.
5. After a separately authorized switch, verify health, citations, archive
   links and neighbouring services. Retire the former pair after connections
   drain. Keep its receipts, images and data for rollback.
"""

PREFLIGHT_SCRIPT = """
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys


def docker(*args):
    return subprocess.check_output(
        ["docker", *args], text=True, timeout=4, stderr=subprocess.DEVNULL
    ).strip()


def filesystem(path):
    if not Path(path).is_absolute():
        raise ValueError("Could not determine the filesystem path")
    return {"path": str(path), "free_bytes": shutil.disk_usage(path).free}


def cpu_pressure():
    source = Path("/proc/pressure/cpu")
    if not source.exists():
        return None
    some = next((line for line in source.read_text().splitlines() if line.startswith("some ")), "")
    return {key: float(value) for key, value in (field.split("=") for field in some.split()[1:])
            if key in ("avg10", "avg60", "avg300")} or None


def replicas():
    pattern = re.compile(r"open-musixplora-([a-f0-9]{16})-(primary|mirror)-1")
    lines = docker("ps", "--filter", f"name=^/{pattern.pattern}$",
                   "--format", "{{.Names}}\t{{.Status}}").splitlines()
    result = []
    for line in lines:
        name, status = line.split("\t", 1)
        if match := pattern.fullmatch(name):
            slot, role = match.groups()
            result.append({"name": name, "slot": slot, "role": role, "status": status})
    return sorted(result, key=lambda row: (row["slot"], row["role"] != "primary"))


result = {"load": os.getloadavg(), "online_cpus": os.cpu_count(), "errors": {}}
for label, lookup in (
    ("deployment", lambda: filesystem(sys.argv[1])),
    ("docker", lambda: filesystem(docker("info", "--format", "{{.DockerRootDir}}"))),
    ("cpu_pressure", cpu_pressure), ("replicas", replicas),
):
    try:
        result[label] = lookup()
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        result["errors"][label] = str(exc)
print(json.dumps(result))
"""


def _pattern(expression, label):
    def parse(value):
        if not re.fullmatch(expression, value):
            raise argparse.ArgumentTypeError(label)
        return value

    return parse


_edition = _pattern(r"ed-[0-9a-f]{20}", "expected an ed- edition fingerprint")
_pin = _pattern(r"[0-9a-f]{64}", "expected a 64-character lowercase SHA-256")
_digest = _pattern(r"[0-9a-f]{20}", "expected a 20-character lowercase digest")


def _port(value):
    port = int(value)
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("expected a port between 1 and 65535")
    return port


def _ssh_timeout(value):
    seconds = int(value)
    if not 1 <= seconds <= 30:
        raise argparse.ArgumentTypeError("expected an SSH timeout between 1 and 30 seconds")
    return seconds


def _vps_path(value):
    if not VPS_PATH.fullmatch(value):
        raise argparse.ArgumentTypeError("expected an absolute deployment path")
    return value


def _project_root(source=None):
    configured = source or os.environ.get("OPENMXP_PROJECT_ROOT")
    if configured:
        choices = [Path(configured).expanduser().resolve()]
    else:
        current = Path.cwd()
        choices = [current, *current.parents, Path(__file__).resolve().parents[1]]
    for path in choices:
        if (path / "server.py").is_file() and (path / "ops/github_pages.py").is_file():
            return path
    raise ValueError("This action needs an openMusiXplora source checkout. Set --project-root or OPENMXP_PROJECT_ROOT.")


def _run(project_root, *arguments, env=None):
    environment = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", **(env or {})}
    return subprocess.run(
        [sys.executable, *map(str, arguments)], cwd=project_root, env=environment, check=False
    ).returncode


def _path(value):
    return Path(value).expanduser().absolute()


def _new_output(value, *inputs):
    path = _path(value)
    if path.exists() or path.is_symlink():
        raise ValueError(f"Choose a new output path: {path}")
    if any(path.resolve().is_relative_to(source.resolve()) for source in inputs):
        raise ValueError(f"Choose an output path outside the input directories: {path}")
    return path


def _add_flags(command, args, *options):
    for option in options:
        value = getattr(args, option)
        if value is not None:
            command.extend(("--" + option.replace("_", "-"), _path(value) if isinstance(value, Path) else value))
    return command


def _static_plan(args, client=None):
    print(STATIC_PLAN, end="")
    return 0


def _restore(args, client=None):
    project = _project_root(args.project_root)
    command = [args.restore_script, _new_output(args.output)]
    _add_flags(command, args, "from_dir", "archive", "reserve_gib")
    if args.bind_links:
        command.append(args.bind_flag)
    return _run(project, *command)


def _github_pages(args, client=None):
    project = _project_root(args.project_root)
    site = _path(args.site)
    command = ["ops/github_pages.py", args.pages_action, site]
    if args.pages_action == "serve":
        _add_flags(command, args, "project", "port")
    else:
        command.extend(("--edition-id", args.edition_id, "--index-sha256", args.index_sha256))
        _add_flags(command, args, "navigator_revision")
        if args.pages_action == "package":
            command.append(_new_output(args.output, project, site))
            _add_flags(command, args, "scratch")
        else:
            if not args.base_url and (args.record or args.evidence):
                raise ValueError("--record and --evidence require --base-url.")
            _add_flags(command, args, "base_url", "record", "evidence")
    return _run(project, *command)


def _build_command(args, downloads, discovery, site):
    command = ["build_static_site.py", downloads, discovery, site, "--index-sha256", args.index_sha256]
    _add_flags(command, args, "visualization_data", "previous_edition_directory", "zenodo_binding")
    if args.published:
        command.append("--published")
    return command


def _static_build(args, client=None):
    project = _project_root(args.project_root)
    downloads = _path(args.downloads)
    discovery = _path(args.discovery)
    site = _new_output(args.site, project, downloads, discovery)
    return _run(project, *_build_command(args, downloads, discovery, site))


def _manifest_size(path):
    return sum(entry["bytes"] for entry in json.loads(path.read_bytes())["files"])


def _scratch_estimate(edition, portable, pin):
    """Estimate staging peak from the pinned inputs, including loose filesystem blocks."""
    with (portable / "index.json").open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != pin:
            raise ValueError("Portable index differs from the independent SHA-256 pin.")
        stream.seek(0)
        index = json.load(stream)
    registration = json.loads((edition / "edition.json").read_bytes())
    fields = ("id", "number", "issued")
    if any(index["edition"][key] != registration[key] for key in fields):
        raise ValueError("Portable index belongs to a different numbered edition.")
    catalogue = _manifest_size(edition / "downloads/manifest.json")
    supplement = _manifest_size(edition / "public-data/place-snapshot-manifest.json")
    return catalogue + supplement, index


def _static_init(args, client=None):
    project = _project_root(args.project_root)
    edition = _path(args.edition)
    portable = _path(args.portable)
    site = _new_output(args.site, project, edition, portable)
    scratch = _path(args.scratch)
    if any(scratch.resolve().is_relative_to(source.resolve()) for source in (project, edition, portable)):
        raise ValueError("Choose scratch storage outside the source and edition inputs.")
    if not scratch.is_dir():
        raise ValueError(f"Scratch directory does not exist: {scratch}")
    if not site.parent.is_dir():
        raise ValueError(f"Create the output's parent directory first: {site.parent}")

    staged_bytes, index = _scratch_estimate(edition, portable, args.index_sha256)
    allocation_block = os.statvfs(scratch).f_frsize if hasattr(os, "statvfs") else 4096
    record_bytes = sum(block["bytes"] for block in index["blocks"]["records"])
    count = index["counts"]["records"]
    # Both unpacked JSON and native ZIPs exist during staging. Include a
    # filesystem block per loose file, ZIP metadata and search/asset headroom.
    estimated = staged_bytes + index["archive"]["bytes"] + 2 * record_bytes
    estimated += count * (allocation_block + 512) + 256 * 1024**2
    site_allowance = 990_000_000
    free = shutil.disk_usage(scratch).free
    output_free = shutil.disk_usage(site.parent).free
    same_device = scratch.stat().st_dev == site.parent.stat().st_dev
    scratch_target = estimated + (site_allowance if same_device else 0)
    enough = free >= scratch_target and (same_device or output_free >= site_allowance)
    print(f"Edition {index['edition']['number']} ({index['edition']['id']})", flush=True)
    print(f"Scratch  {scratch} · {free/GIB:.2f} GiB free, allow about {scratch_target/GIB:.2f} GiB", flush=True)
    print(f"Output   {site} · {output_free/GIB:.2f} GiB free on its filesystem", flush=True)
    if not same_device:
        print(f"         Allow {site_allowance/GIB:.2f} GiB for the compact site.", flush=True)
    print("Build sequence  search index → native files → checked staged downloads → compact site", flush=True)
    if not args.execute:
        print("Run again with --execute when the working storage is ready." if enough
              else "Select a larger working volume before running with --execute.")
        return 0
    if not enough:
        raise ValueError("Insufficient working space for this edition. Select a larger scratch or output volume.")
    with tempfile.TemporaryDirectory(prefix="openmxp-portable-", dir=scratch) as work:
        build = Path(work)
        commands = (
            ("static_search.py", edition, build / "search"),
            ("build_record_files.py", "build", portable / "index.json", build / "native",
             "--index-sha256", args.index_sha256, "--loose"),
            ("build_record_files.py", "stage-downloads", edition, portable, build / "native",
             build / "downloads", "--move-native"),
            _build_command(args, build / "downloads", build / "search", site),
        )
        for command in commands:
            if code := _run(project, *command):
                return code
    return 0


def _server_plan(args, client=None):
    print(SERVER_PLAN, end="")
    return 0


def _public_health(timeout):
    client = Client(VPS_ORIGIN, timeout=timeout)
    try:
        health = json.loads(client.read("/healthz", limit=8192))
        if not isinstance(health, dict) or health.get("status") != "ok":
            raise ValueError("The health endpoint returned an unexpected response.")
        return {"status": "ok", "release": health.get("release"), "edition": client.fingerprint}
    except HTTPError as exc:
        return {"error": f"HTTP {exc.code}"}
    except (OSError, ValueError) as exc:
        return {"error": str(exc)}


def _host_preflight(directory, timeout):
    try:
        response = subprocess.run(
            ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ClearAllForwardings=yes",
             "-o", "ForwardAgent=no", "-o", f"ConnectTimeout={timeout}", "-o", "ConnectionAttempts=1",
             "modavis", shlex.join(("python3", "-I", "-", directory))],
            input=PREFLIGHT_SCRIPT, text=True, capture_output=True, check=False, timeout=timeout + 10,
        )
        if response.returncode:
            return {"error": response.stderr.strip()[-512:] or f"SSH exited with status {response.returncode}."}
        report = json.loads(response.stdout)
        if not isinstance(report, dict) or not {"load", "online_cpus", "errors"} <= report.keys():
            raise ValueError("The SSH probe returned an unexpected response.")
        return report
    except subprocess.TimeoutExpired:
        return {"error": "SSH preflight timed out."}
    except (OSError, ValueError) as exc:
        return {"error": str(exc)}


def _show_preflight(report):
    health, host = report["health"], report["host"]
    if "error" in health:
        print(f"Public health  {health['error']}")
    else:
        print(f"Public health  OK · {health.get('edition') or 'edition header unavailable'} · {health.get('release') or 'release unavailable'}")
    if "error" in host:
        print(f"SSH modavis    {host['error']}")
        return
    load = " / ".join(f"{average:.2f}" for average in host["load"])
    print(f"Host load      {load} (1 / 5 / 15 min) · {host['online_cpus']} online CPUs")
    if pressure := host.get("cpu_pressure"):
        load = " / ".join(f"{pressure.get(window, 0):.2f}%" for window in ("avg10", "avg60", "avg300"))
        print(f"CPU pressure   {load} waiting (10 / 60 / 300 sec)")
    else:
        print("CPU pressure   unavailable")
    for key in ("deployment", "docker"):
        if storage := host.get(key):
            free = storage["free_bytes"] / GIB
            headroom = (storage["free_bytes"] - report["reserve_bytes"]) / GIB
            print(f"{key.title():13}  {free:.2f} GiB free · {headroom:+.2f} GiB vs reserve · {storage['path']}")
    if replicas := host.get("replicas"):
        print("Running openMusiXplora replicas")
        for replica in replicas:
            print(f"  {replica['name']}  {replica['status']}")
    elif "replicas" in host:
        print("Running openMusiXplora replicas  none")
    for source, error in host["errors"].items():
        print(f"  {source} unavailable · {error}")


def _server_preflight(args, client=None):
    health = _public_health(getattr(args, "timeout", 8))
    host = _host_preflight(args.vps_root, args.ssh_timeout)
    report = {"origin": VPS_ORIGIN, "health": health, "ssh_alias": "modavis",
              "host": host, "reserve_bytes": VPS_RESERVE}
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        _show_preflight(report)
    reserve_ok = all(host.get(source, {}).get("free_bytes", 0) >= VPS_RESERVE for source in ("deployment", "docker"))
    return 0 if health.get("status") == "ok" and not host.get("errors") and reserve_ok and host.get("replicas") else 1


def _server_check(args, client=None):
    project = _project_root(args.project_root)
    release = _path(args.release)
    code = _run(project, "-c", """
import json
import sys
from catalogue import Catalogue
from editions import Registry

catalogue = Catalogue(sys.argv[1])
active = Registry(catalogue).active
if sys.argv[2] and active.id != sys.argv[2]:
    raise SystemExit(f"Expected edition {sys.argv[2]}, found {active.id}")
print(json.dumps({
    "catalogue": catalogue.release, "edition": active.id,
    "counts": catalogue.counts, "validation": "preview inputs"
}, indent=2))
""", release, args.expected_edition or "")
    if code or not args.full:
        return code
    return _run(project, "verify_distribution.py", "--release", release)


def _server_preview(args, client=None):
    project = _project_root(args.project_root)
    command = ["server.py", "--release", _path(args.release), "--host", "127.0.0.1", "--port", args.port]
    if args.registry is None:
        command.append("--preview")
    else:
        command.extend(("--archives", _path(args.registry)))
    return _run(project, *command)


def _server_stage(args, client=None):
    project = _project_root(args.project_root)
    if args.runtime_base and not args.reuse_bundle:
        raise ValueError("--runtime-base requires --reuse-bundle.")
    if args.delta_from and not args.runtime_base:
        raise ValueError("--delta-from requires --runtime-base and --reuse-bundle.")
    if not VPS_PATH.fullmatch(args.vps_root):
        raise ValueError("--vps-root must be an absolute deployment path.")

    command = ["ops/stage.py", "--no-start", "--expected-edition", args.expected_edition]
    _add_flags(command, args, "release_dir", "reuse_bundle", "public_data",
               "visualization_data", "runtime_base", "delta_from")
    environment = {"OPENMXP_VPS_ROOT": args.vps_root}
    rendered = [f"OPENMXP_VPS_ROOT={args.vps_root}",
                shlex.join([sys.executable, str(project / command[0]), *map(str, command[1:])])]
    print(f"Source checkout  {project}", flush=True)
    print(" ".join(rendered), flush=True)
    if not args.execute:
        print("Stage and run the isolated VPS runtime check with --execute.")
        return 0
    return _run(project, *command, env=environment)


def _release_pin(parser):
    parser.add_argument("--index-sha256", type=_pin, required=True, help="independently recorded Portable index SHA-256")


def _build_flags(parser):
    _release_pin(parser)
    parser.add_argument("--visualization-data", type=Path, help="reviewed edition visualization indexes")
    parser.add_argument("--previous-edition-directory", type=Path, help="retained citation paths for editorial revisions")
    parser.add_argument("--zenodo-binding", type=Path, help="local binding from the verified published-deposit check")
    parser.add_argument("--published", action="store_true", help="prepare a publishable site without a preview banner")


def _restore_parser(actions, *, portable):
    script = "ops/prepare_pages.py" if portable else "ops/prepare_server.py"
    flag = "--public-links" if portable else "--bind-zenodo"
    command = actions.add_parser("restore", help="restore the qualified Edition 1 files into a new local directory")
    command.set_defaults(handler=_restore, restore_script=script, bind_flag=flag, archive=None, reserve_gib=None)
    command.add_argument("output", type=Path, help="new directory for the static site or server data")
    sources = command.add_mutually_exclusive_group() if portable else command
    sources.add_argument("--from-dir", type=Path, help="flat local directory of verified Edition 1 files")
    if portable:
        sources.add_argument("--archive", type=Path, help="full Portable GitHub Pages ZIP")
    else:
        command.add_argument("--reserve-gib", type=int, help="free space to retain after restoring server data")
    command.add_argument(flag, dest="bind_links", action="store_true", help="verify and activate public Zenodo links")


def add_parser(subparsers):
    """Register the static and server operation groups for the main CLI."""
    static = subparsers.add_parser("static", help="prepare, check and serve openMusiXplora Portable")
    static.add_argument("--project-root", type=Path, help="openMusiXplora source checkout")
    static.set_defaults(handler=_static_plan)
    actions = static.add_subparsers()
    actions.add_parser("plan", help="show the GitHub Pages preparation steps")
    _restore_parser(actions, portable=True)
    for action, help_text in (
        ("serve", "serve a local site below a GitHub Pages project path"),
        ("check", "verify a Pages-ready tree and optionally check delivery"),
        ("package", "fully qualify the site and write a transport ZIP"),
    ):
        reader = actions.add_parser(action, help=help_text)
        reader.set_defaults(handler=_github_pages, pages_action=action)
        reader.add_argument("site", type=Path)
        if action == "serve":
            reader.add_argument("--project", default="open-musixplora", help="use an empty value for an origin-root rehearsal")
            reader.add_argument("--port", type=_port, default=5522)
            continue
        reader.add_argument("--edition-id", type=_edition, required=True)
        _release_pin(reader)
        reader.add_argument("--navigator-revision", help="require the specified Navigator supplement revision")
        if action == "check":
            reader.add_argument("--base-url", help="hosted or loopback project URL ending in /")
            reader.add_argument("--record", help="original record ID to verify over HTTP")
            reader.add_argument("--evidence", help="source reference ID to verify over HTTP")
        else:
            reader.add_argument("output", type=Path, help="new ZIP outside the site tree")
            reader.add_argument("--scratch", type=Path, help="working directory for archive reconstruction")

    build = actions.add_parser("build", help="assemble a compact site from verified staged inputs")
    build.set_defaults(handler=_static_build)
    build.add_argument("downloads", type=Path, help="directory from build_record_files.py stage-downloads")
    build.add_argument("discovery", type=Path, help="directory from static_search.py")
    build.add_argument("site", type=Path, help="new site directory")
    _build_flags(build)

    initialize = actions.add_parser("init", help="plan or run a build from a retained numbered edition")
    initialize.set_defaults(handler=_static_init)
    initialize.add_argument("edition", type=Path, help="sealed, numbered edition directory")
    initialize.add_argument("portable", type=Path, help="reviewed portable archive and index directory")
    initialize.add_argument("site", type=Path, help="new site directory")
    initialize.add_argument("--scratch", type=Path, required=True, help="existing large working directory")
    initialize.add_argument("--execute", action="store_true", help="run the local build after its storage check")
    _build_flags(initialize)

    server = subparsers.add_parser("server", help="check local server data and plan a VPS update")
    server.add_argument("--project-root", type=Path, help="openMusiXplora source checkout")
    server.set_defaults(handler=_server_plan)
    actions = server.add_subparsers()
    actions.add_parser("plan-update", help="show the application-update and rollback sequence")
    _restore_parser(actions, portable=False)

    preflight = actions.add_parser("preflight", help="read live health, VPS headroom and running catalogue replicas")
    preflight.set_defaults(handler=_server_preflight)
    preflight.add_argument("--vps-root", type=_vps_path, default=VPS_ROOT, help="openMusiXplora deployment directory")
    preflight.add_argument("--ssh-timeout", type=_ssh_timeout, default=8, metavar="SECONDS", help="SSH connection timeout")
    preflight.add_argument("--json", action="store_true", help="print measurements and errors as JSON")

    check = actions.add_parser("check-release", help="check the read-only server preview inputs")
    check.set_defaults(handler=_server_check)
    check.add_argument("release", type=Path)
    check.add_argument("--expected-edition", type=_edition, help="require an independently recorded edition fingerprint")
    check.add_argument("--full", action="store_true", help="also verify hashes, distributions and restored SQLite bytes")

    preview = actions.add_parser("preview", aliases=["setup"], help="run the server locally on loopback")
    preview.set_defaults(handler=_server_preview)
    preview.add_argument("release", type=Path)
    preview.add_argument("--port", type=_port, default=5487)
    preview.add_argument("--registry", type=Path, help="use this read-only edition register for numbered routes")

    stage = actions.add_parser("stage", help="plan or stage an isolated VPS candidate without serving it")
    stage.set_defaults(handler=_server_stage)
    mode = stage.add_mutually_exclusive_group(required=True)
    mode.add_argument("--reuse-bundle", type=_digest, help="verify and reuse a VPS bundle from its receipt")
    mode.add_argument("--release-dir", type=Path, help="approved release to stage")
    stage.add_argument("--expected-edition", type=_edition, required=True)
    stage.add_argument("--public-data", type=Path, required=True, help="exact reviewed place snapshot directory")
    stage.add_argument("--visualization-data", type=Path, help="checked sidecars for this edition")
    stage.add_argument("--runtime-base", type=_digest, help="20-character suffix of a verified open-musixplora image tag")
    stage.add_argument("--delta-from", type=_digest, help="verified prior build context digest")
    stage.add_argument("--vps-root", default=VPS_ROOT, help="openMusiXplora deployment directory")
    stage.add_argument("--execute", action="store_true", help="authenticate using ssh modavis and stage only")
