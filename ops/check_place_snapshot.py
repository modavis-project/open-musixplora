"""Verify an additive place snapshot at a private or public openMusiXplora origin."""
import argparse
import hashlib
import http.client
import json
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True)
    for kind in ("json", "zip", "manifest", "base-manifest"):
        parser.add_argument(f"--{kind}-sha", required=True)
    args = parser.parse_args()
    origin = args.origin.rstrip("/")
    checks = []

    def read(path, accept="*/*", status=200):
        if not path.startswith("/") or path.startswith("//"):
            raise ValueError("Expected an origin-relative path.")
        req = Request(origin + path, headers={"Accept":accept,"User-Agent":"openMusiXplora-snapshot-check/1"})
        try:
            response = urlopen(req,timeout=30)
        except HTTPError as error:
            response = error
        with response:
            assert response.status == status, (path,response.status,status)
            data = response.read()
        checks.append(path)
        return data

    def parsed(path):
        return json.loads(read(path))

    expected = {
        "place-snapshot.json":args.json_sha,
        "place-snapshot.zip":args.zip_sha,
        "place-snapshot-manifest.json":args.manifest_sha,
        "manifest.json":args.base_manifest_sha,
    }
    snapshot = None
    for name, sha in expected.items():
        data = read("/downloads/" + name)
        assert hashlib.sha256(data).hexdigest() == sha, name
        if name == "place-snapshot.json":
            snapshot = json.loads(data)
        if name == "manifest.json":
            base_version = json.loads(data)["release"]

    places = snapshot["places"]
    members = {m["id"]:m for p in places.values() for g in p["role_groups"] for m in g["members"]}
    missing = sorted(k for k,m in members.items() if m["catalogue_status"] == "unresolved")
    assert missing and len(places) == snapshot["counts"]["places"]
    extra = missing[0]
    api = "/api/v1/place-snapshot"
    version = snapshot["version"]
    index = parsed(api)
    assert index["version"] == version and {p["id"] for p in index["places"]} == set(places)
    place_api = api + "/places/1002679"
    assert parsed("/api/v1/entities/1002679")["links"]["place_snapshot"] == place_api
    assert parsed(place_api)["id"] == "1002679"
    page = parsed(place_api + "/members?group=7.&limit=1")
    assert page["version"] == version and len(page["items"]) == 1 and page["group"]["source_code"] == "7."
    assert len(parsed(page["next"])["items"]) == 1

    for lang, path in (("en","/en/place-snapshot"),("de","/de/place-snapshot/places/1002679")):
        assert f'<html lang="{lang}"'.encode() in read(path), path
    item = quote(extra, safe="")
    view = parsed("/api/v1/entities/"+item)
    assert view["id"] == extra and view["record_status"] == "snapshot_reference"
    assert view["dataset_version"] == version
    assert parsed(view["links"]["place_snapshot"])
    assert json.loads(read("/api/v1/entities/"+item+".jsonld"))["@id"].endswith("/id/"+item)
    assert b"<html " in read("/id/"+item, "text/html")

    # The resolver must retain a snapshot-only pin through its actual 303.
    assert "r2601" in missing
    target = "/api/v1/entities/r2601"
    pin = "?release=" + version
    subject = "/id/r2601" + pin
    remote = urlsplit(origin)
    connection = (http.client.HTTPSConnection if remote.scheme == "https" else http.client.HTTPConnection)(
        remote.netloc,timeout=15)
    try:
        connection.request("GET",subject,headers={"Accept":"application/json"})
        redirect = connection.getresponse()
        assert (redirect.status,redirect.getheader("Location"),redirect.getheader("X-Dataset-Version")) == (
            303,target + pin,version)
    finally:
        connection.close()
    checks.append(subject)
    assert parsed(target + pin)["id"] == "r2601"
    parsed(target + "/relationships" + pin)
    read(target + "?release=" + base_version,status=404)
    read(target + "?release=unknown",status=404)
    tail = "/api/v1/entities?cursor=220042&limit=1"
    assert parsed(tail)["items"][0]["id"] in missing
    assert not parsed(tail + "&release=" + base_version)["items"]

    pool = parsed("/api/v1/entities?type=Place&limit=100")["items"]
    outside = next(p["id"] for p in pool if p["id"] not in places and p["id"] not in members)
    other = parsed("/api/v1/entities/"+quote(outside, safe=""))
    assert other["dataset_version"] == base_version and "place_snapshot" not in other["links"]
    print(json.dumps({"origin":origin,"snapshot":version,"base_release":base_version,"places":len(places),
                      "extra_ids":len(missing),"sample_extra_id":extra,"sample_outside_id":outside,
                      "http_checks":len(checks),"download_checksums":expected},indent=2))


if __name__ == "__main__":
    main()
