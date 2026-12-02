"""Refresh the static API representations actually present in a staged Edition 1 site."""

import json
import os
from pathlib import Path
import tempfile

import navigator_links as nl
from ops.export_api_snapshot import json_bytes, record_dir


def replace_bytes(path, payload):
    """Replace the directory entry, leaving any hard-linked source edition intact."""
    if path.read_bytes() != payload:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
            handle.write(payload)
            pending = Path(handle.name)
        try:
            pending.chmod(0o644)
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)


def revise_snapshot(directory, config, binding, records):
    snapshot = config.get("apiSnapshot")
    if not snapshot:
        return
    if snapshot.get("manifest") != "representations/manifest.json":
        raise ValueError("Unexpected Portable API snapshot path")
    path = directory / snapshot["manifest"]
    package = json.loads(path.read_bytes())
    if (package["fingerprint"] != nl.EDITION or package["edition"] != 1
            or package["format"] != "openMusiXplora-static-api/1"):
        raise ValueError("Unexpected Portable API edition")
    for entry in package["entities"]:
        key = entry["id"]
        subdir = record_dir(key)
        paths = [subdir + "/record.json", subdir + "/native.jsonld"]
        if [entry["json"], entry["jsonld"]] != paths:
            raise ValueError("Portable API snapshot path differs from its record ID")
        values = []
        for name in paths:
            content = (path.parent / name).read_bytes()
            if package["files"][name] != {"sha256": nl.sha(content), "bytes": len(content)}:
                raise ValueError("Portable API snapshot checksum mismatch: " + name)
            values.append(json.loads(content))
        profile, node = values
        if profile["id"] != key or profile["type"] != entry["type"] or profile["catalogue_edition"] != nl.EDITION:
            raise ValueError("Incorrect Portable API record binding")
        previous = profile.pop("navigator_links", {})
        items = records.get(key, [])
        if not previous and not items:
            continue
        if previous:
            contributed = {}
            nl.add_jsonld(contributed, {"navigator_links": previous})
            for prop, objects in contributed.items():
                current = node.get(prop, [])
                retained = [value for value in (current if isinstance(current, list) else [current]) if value not in objects]
                if retained:
                    node[prop] = retained
                else:
                    node.pop(prop, None)
        profile["links"].pop("navigator_crosswalk", None)
        if items:
            if any(row["source_type"] != entry["type"] for row in items):
                raise ValueError("Incorrect record type for the Portable API supplement")
            profile["navigator_links"] = {"version": binding["version"], "items": items}
            profile["links"]["navigator_crosswalk"] = os.path.relpath(
                directory / binding["directory"] / binding["file"], path.parent / subdir)
            nl.add_jsonld(node, profile)
        for name, value in zip(paths, (profile, node)):
            payload = json_bytes(value)
            replace_bytes(path.parent / name, payload)
            package["files"][name] = {"sha256": nl.sha(payload), "bytes": len(payload)}
    payload = json_bytes(package)
    if path.read_bytes() == payload:
        return
    replace_bytes(path, payload)
    alias_tree = path.parent / "by-id"
    if alias_tree.exists():
        # These are generated copies of the API snapshot in this private staging tree.
        import shutil
        from ops.api_aliases import aliases
        shutil.rmtree(alias_tree)
        aliases(directory, path, alias_tree, nl.INDEX, build=True)
