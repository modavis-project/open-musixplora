"""Rehearse a Portable Apache switch and its rollback against local static HTTP files."""
import argparse
import hashlib
import http.client
import json
from pathlib import Path
import tempfile
from urllib.error import HTTPError
from urllib.parse import parse_qs, quote, urlsplit
from urllib.request import urlopen

try:
    from .apache_loopback import apache
    from .render_static_fallback import NORMAL, PROFILE, render
except ImportError:
    from apache_loopback import apache
    from render_static_fallback import NORMAL, PROFILE, render


def hit(port, path, accept):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=6)
    try:
        conn.request("GET", "/musixplora/" + path, headers={"Accept": accept})
        reply = conn.getresponse()
        reply.read()
        return reply.status, reply.getheader("Location"), reply.getheader("Vary", "")
    finally:
        conn.close()


def rehearse(source, pin, base, manifest, api_path, graph_tree=None, alias_tree=None):
    if urlsplit(base).hostname not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("The fallback rehearsal uses a local static HTTP origin")
    from ops.api_aliases import ALIASES, manifest_items
    from materialize_graph_files import _hash
    rules = render(source, pin, base, manifest, api_path, current=True, graph_tree=graph_tree, alias_tree=alias_tree)
    edition = None
    sample = []
    count = 0
    preferred = {"4013925", "4039020", "B2817", "b2817", "c0132 ", "f0394"}
    for group, key, value in manifest_items(manifest):
        if group == "meta" and key == "edition":
            edition = value
        if group == "entity":
            count += 1
            if not alias_tree or len(sample) < 8 or value["id"] in preferred:
                sample.append(value)
    api_base = base + api_path
    checked = 0
    fetched = set()
    with tempfile.TemporaryDirectory(prefix="mxp-fallback-") as directory:
        root = Path(directory)
        root.chmod(0o755)
        namespace = root / "www/musixplora"
        namespace.mkdir(parents=True)
        htaccess = namespace / ".htaccess"
        htaccess.write_text(rules)
        with apache(root) as port:
            def expect(path, accept, status, target=None):
                nonlocal checked
                got, url, vary = hit(port, path, accept)
                if got != status or (target is not None and target != url) or (status >= 400 and url is not None):
                    raise ValueError(f"{path} ({accept}): expected {status} {target}, got {got} {url}")
                if status == 303 and "accept" not in vary.lower():
                    raise ValueError("Missing Vary: Accept on negotiated redirect")
                checked += 1
                return url

            for item in sample:
                key = quote(item["id"], safe="")
                for prefix in ("", f"version/{edition}/"):
                    plain = prefix + "id/" + key
                    url = expect(plain + "?id=other", "text/html", 303)
                    if url.split("?", 1)[0] != base + "record.html" or parse_qs(urlsplit(url).query) != {"id": [item["id"]]}:
                        raise ValueError("Browser redirect changed the original ID")
                    for kind, accept, expected_type in [
                        ("json", "application/json", "application/json"),
                        ("jsonld", "application/ld+json", "application/ld+json"),
                        ("modon", f'application/ld+json;profile="{PROFILE}"', "application/ld+json"),
                        ("cidoc-crm", "text/turtle", "text/turtle")]:
                        if alias_tree or (graph_tree and kind in ("modon", "cidoc-crm")):
                            target = None  # Apache may use lower-case hex in a percent-encoded original ID.
                        else:
                            target = api_base + item[kind]
                        url = expect(plain, accept, 303, target)
                        explicit = expect(plain + "/" + kind + "?to=ignored", "*/*", 303, url)
                        if explicit not in fetched:
                            with urlopen(explicit, timeout=30) as response:
                                raw = response.read()
                                if response.status != 200 or response.headers.get_content_type() != expected_type:
                                    raise ValueError(f"Incorrect response type for {explicit}: {response.headers.get('Content-Type')}")
                            original = (alias_tree / kind / (item["id"] + "." + ALIASES[kind])
                                        if alias_tree and kind in ALIASES else manifest.parent / item[kind])
                            if hashlib.sha256(raw).hexdigest() != _hash(original) or len(raw) != original.stat().st_size:
                                raise ValueError("Response differs from the local inventory: " + explicit)
                            fetched.add(explicit)
            missing = "__nonexistent-rehearsal-id__"
            if alias_tree:
                target = expect(f"id/{missing}", "application/json", 303)
                try:
                    with urlopen(target, timeout=15):
                        raise ValueError("Unknown direct API alias returned a successful response")
                except HTTPError as exc:
                    exc.close()
                    if exc.code != 404:
                        raise
            else:
                expect(f"id/{missing}", "application/json", 404)
            expect("id/" + key, 'application/ld+json;profile="https://example.invalid/unknown"', 406)
            expect(f"version/{edition + 1}/id/{key}", "text/html", 404)
            expect(f"version/0{edition}/id/{key}", "application/json", 404)
            expect("id/" + key, "application/json;q=0", 406)
            htaccess.write_bytes(NORMAL.read_bytes())
            expect("id/4013925/cidoc-crm", "*/*", 303, "https://musixplora.modavis.org/data/cidoc-crm/4013925.ttl")
    return {"edition": edition, "entities": count, "sampledEntities": len(sample), "apacheRequests": checked,
            "staticFilesFetchedAndVerified": len(fetched), "graphCoverage":
            "complete tree" if graph_tree else "selected API snapshot", "primaryRestored": True,
            "apiManifestSha256": _hash(manifest)}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("snapshot", type=Path)
    p.add_argument("--static-edition-url", required=True)
    p.add_argument("--snapshot-path", required=True)
    p.add_argument("--index-sha256", required=True)
    p.add_argument("--complete-graphs", type=Path)
    p.add_argument("--complete-api-aliases", type=Path)
    args = p.parse_args()
    try:
        print(json.dumps(rehearse(args.source, args.index_sha256, args.static_edition_url, args.snapshot,
                                  args.snapshot_path, args.complete_graphs, args.complete_api_aliases), indent=2))
    except (OSError, ValueError, KeyError) as exc:
        p.exit(1, str(exc) + "\n")
