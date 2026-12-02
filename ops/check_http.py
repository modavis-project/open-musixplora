"""Verify an openMusiXplora origin after a release switch, without writing data."""
import argparse
import json
import re
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--origin", default="https://musixplora.modavis.org")
    origin = args.parse_args().origin.rstrip("/")
    reports = []

    def get(path, *, status=200, accept="*/*"):
        request = Request(origin + path, headers={"Accept":accept,"User-Agent":"openMusiXplora-release-check/1"})
        started = time.monotonic()
        try:
            response = urlopen(request, timeout=25)
        except HTTPError as error:
            response = error
        with response:
            assert response.status == status, (path, response.status, status)
            value = response.read(2*1024**2)
            assert len(value) < 2*1024**2, ("Unexpectedly large response", path)
            reports.append({"path":path,"http":response.status,"duration_ms":round((time.monotonic()-started)*1000)})
            if "json" in response.headers.get("Content-Type", ""):
                return json.loads(value)
            return value.decode("utf-8")

    health = get("/healthz")
    assert health["status"] == "ok"
    edition = health["release"]
    contract = get("/openapi.json")
    assert len(contract["components"]["schemas"]) >= 18
    for identifier in ("a0003", "4039020", "h2962", "1002679"):
        data = get("/api/v1/entities/" + identifier)
        assert data["id"] == identifier and data["dataset_version"] == edition
    for lang in ("en","de"):
        html = get(f"/{lang}/id/a0003")
        assert re.search(fr'<html\s+lang=["\']{lang}["\']', html, re.I)
        assert "Dall" in html
    # These non-standard identifiers really occur in the preserved catalogue.
    for encoded, original in (("%20p2190"," p2190"),("c0132%20","c0132 "),("%3Cb%3EStum","<b>Stum")):
        assert get("/api/v1/entities/"+encoded)["id"] == original
    edges = get("/api/v1/entities/b1316/relationships?limit=1")
    assert len(edges["items"]) == 1 and edges["dataset_version"] == edition
    assert get("/api/v1/entities/a0003.jsonld")["@context"]
    manifest = get("/downloads/manifest.json")
    largest = max(manifest["files"], key=lambda f:f["bytes"])
    request = Request(origin + "/downloads/" + largest["name"], headers={"Range":"bytes=0-63"})
    with urlopen(request, timeout=10) as partial:
        assert partial.status == 206
        assert partial.getheader("Content-Range") == f"bytes 0-63/{largest['bytes']}"
        assert len(partial.read(65)) == 64
    reports.append({"path":largest["name"],"http":206,"bytes":64})
    assert "Sitemap:" in get("/robots.txt")
    assert "<" in get("/sitemap.xml")
    get("/en/id/unknown-openmusixplora-check-74829",status=404)
    get("/api/v1/entities/unknown-openmusixplora-check-74829",status=404)
    print(json.dumps({"origin":origin,"edition":edition,"checks":reports},indent=2))


if __name__ == "__main__":
    main()
