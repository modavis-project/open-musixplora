"""Follow a citation through a real origin, including the evidence and download it identifies."""
import argparse
from hashlib import sha256
from html.parser import HTMLParser
import json
from urllib.error import HTTPError
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen


class Page(HTMLParser):
    def __init__(self, data):
        super().__init__()
        self.links = []
        self.text = []
        self.metadata = {}
        self.cite_as = []
        self.feed(data.decode("utf-8"))

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "a":
            self.links.append(values.get("href", ""))
        elif tag == "meta" and "name" in values:
            self.metadata[values["name"]] = values.get("content", "")
        elif tag == "link" and values.get("rel") == "cite-as":
            self.cite_as.append(values.get("href", ""))

    def handle_data(self, data):
        self.text.append(data)


def check(origin, expected):
    checks = []

    def read(path, *, method="GET", status=200, headers=None):
        parsed = urlsplit(path)
        if parsed.netloc and parsed.netloc != "musixplora.modavis.org":
            raise ValueError("Expected a catalogue URL")
        target = parsed.path + ("?" + parsed.query if parsed.query else "")
        request = Request(origin.rstrip("/") + target, method=method, headers=headers or {})
        try:
            response = urlopen(request, timeout=15)
        except HTTPError as error:
            response = error
        with response:
            assert response.status == status, (target, status, response.status)
            checks.append([method, target, response.status])
            return response.read(), response.headers

    def get(path):
        return json.loads(read(path)[0])

    editions = get("/api/v1/editions")
    assert editions["current"] == expected
    edition = next(e for e in editions["editions"] if e["id"] == expected)
    assert edition["number"] >= 1 and edition["issued"]
    prefix = "/version/" + str(edition["number"])
    legacy = "/version/" + expected
    assert edition["url"] == prefix + "/api/v1/release"
    profile = get("/api/v1/entities/a0003")
    citation = profile["links"]["citation"]
    assert urlsplit(citation).path == prefix + "/id/a0003"
    resolved, response = read(citation, headers={"Accept": "application/json"})
    record = json.loads(resolved)
    assert response["X-Catalogue-Edition"] == expected and response["Content-Location"].startswith(prefix)
    assert record["id"] == "a0003" and record["catalogue_edition"] == expected
    for kind, headers in (("html", {"Accept": "text/html", "Accept-Language": "de"}),
                          ("json", {"Accept": "application/json"}),
                          ("jsonld", {"Accept": "application/ld+json"})):
        old_data, old_headers = read(legacy + "/id/a0003", headers=headers)
        new_data, new_headers = read(citation, headers=headers)
        assert old_data == new_data and old_headers["X-Catalogue-Edition"] == expected, kind
        for meta in (old_headers, new_headers):
            assert '<' + citation + '>; rel="cite-as"' in meta["Link"], kind
        assert old_headers["Content-Location"] == new_headers["Content-Location"], kind
        assert old_headers["Content-Location"].startswith(prefix + "/"), kind
    for key in ("relationships", "identifiers", "statements", "evidence"):
        link = record["links"][key]
        assert link.startswith(prefix + "/api/"), (key, link)
        section = get(link + "?limit=1")
        assert len(section["items"]) == 1
        if section.get("next"):
            assert section["next"].startswith(prefix)
            get(section["next"])
        if key == "evidence":
            evidence = section["items"][0]["href"]
            assert evidence.startswith(prefix + "/api/v1/evidence/")
            source = get(evidence)
            assert len(source["source_sha256"]) == len(source["source_row_sha256"]) == 64
    for lang in ("de", "en"):
        path = prefix + "/" + lang
        html = Page(read(path + "/id/a0003")[0])
        assert html.cite_as == [citation] and html.metadata["citation_public_url"] == citation
        assert html.metadata["DC.type"] == "Dataset" and html.metadata["DC.title"] == profile["label"]
        assert html.metadata["z.identifier"] == "a0003" and "DC.creator" not in html.metadata
        assert html.metadata["DC.date"] == edition["issued"]
        assert html.metadata["z.versionNumber"] == str(edition["number"])
        assert citation in "".join(html.text) and path + "/citation" in html.links
        ris = unquote(next(url for url in html.links if url.startswith("data:application/x-research-info-systems")))
        assert "UR  - " + citation + "\r\n" in ris
        assert "NV  - a0003\r\n" in ris and "\r\nAU  - " not in ris
        assert legacy not in "".join(html.text) and legacy not in ris
        if lang == "de":
            assert f"Aktuelle Datenausgabe: {edition['number']} (" in "".join(html.text)
            assert "Sie lesen Ausgabe" not in "".join(html.text)
        assert all("/contribute" not in url for url in html.links)
        source_detail = evidence.replace("/api/v1/evidence/", "/" + lang + "/evidence/")
        details = Page(read(source_detail)[0])
        assert evidence in details.links and source["source_row_sha256"] in "".join(details.text)
        guidance = Page(read(path + "/citation")[0])
        assert any("/evidence/" in u for u in guidance.links)
        assert any("/place-snapshot/places/" in u for u in guidance.links)
        read("/" + lang + "/contribute", status=404)
        read(path + "/contribute", status=404)
        read("/" + lang + "/contribute", method="POST", status=405)
    for identifier in ("3000401", "c0132%20", "%20p2190", "%3Cb%3EStum"):
        current = get("/api/v1/entities/" + identifier)
        data = json.loads(read(current["links"]["citation"], headers={"Accept": "application/json"})[0])
        assert current["id"] == data["id"] and data["links"]["citation"] == current["links"]["citation"]
    release = get(edition["url"])
    for filename in ("dataset.json", "place-snapshot.json"):
        file = next(f for f in release["distributions"] if f["name"] == filename)
        assert urlsplit(file["url"]).path == prefix + "/downloads/" + filename
        data, headers = read(file["url"])
        assert headers["X-Catalogue-Edition"] == expected
        assert len(data) == file["bytes"] and sha256(data).hexdigest() == file["sha256"]
    read("/version/ed-ffffffffffffffffffff/id/a0003", status=404)
    read("/version/0/id/a0003", status=404)
    read("/version/0" + str(edition["number"]) + "/id/a0003", status=404)
    return {"origin": origin, "edition": expected, "number": edition["number"],
            "issued": edition["issued"], "checks": len(checks), "requests": checks}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True)
    parser.add_argument("--edition", required=True)
    settings = parser.parse_args()
    print(json.dumps(check(settings.origin, settings.edition), indent=2))
