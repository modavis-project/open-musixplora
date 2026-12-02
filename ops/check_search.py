"""Read-only HTTPS smoke tests for catalogue results and live vocabulary search."""

import argparse
from hashlib import sha256
from html.parser import HTMLParser
import json
from time import monotonic
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class Page(HTMLParser):
    def __init__(self, body):
        super().__init__()
        self.groups = []
        self.links = []
        self.scripts = []
        self.text = []
        self.feed(body.decode())

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "h2" and values.get("id", "").startswith("group-"):
            self.groups.append(values["id"][len("group-"):])
        if tag == "a" and "href" in values:
            self.links.append(values["href"])
        if tag == "script" and "src" in values:
            self.scripts.append(values["src"])

    def handle_data(self, data):
        self.text.append(data)


def check(origin, asset_hash):
    checks = []

    def read(path, kind):
        start = monotonic()
        req = Request(origin + path, headers={"User-Agent": "openMusiXplora-search-check/1"})
        with urlopen(req, timeout=15) as r:
            assert r.status == 200, (path, r.status)
            mime = r.headers.get_content_type()
            assert kind in mime, (path, mime)
            body = r.read(1024 * 1024)
            assert len(body) < 1024 * 1024, path
        checks.append({"path": path, "ms": round(1000 * (monotonic() - start))})
        return body

    def page(path):
        return Page(read(path, "html"))

    for lang in ("de", "en"):
        result = page(f"/{lang}/search?q=Silbermann")
        assert result.groups and result.groups[0] == "Person", result.groups
        assert len(result.groups) == len(set(result.groups)), result.groups
        entries = [p for p in result.links if p.startswith(f"/{lang}/id/")]
        original_ids = {p.rsplit("/", 1)[-1] for p in entries[:6]}
        assert original_ids == {"s4066", "s4164", "s4221", "s4222", "s4223", "s4224"}, entries[:6]
        script = next(url for url in result.scripts if url.split("?", 1)[0] == "/web/search.js")
        asset = read(script, "javascript")
        assert sha256(asset).hexdigest() == asset_hash, script
        matching = json.loads(read(f"/{lang}/search/suggestions?q=Silbermann&type=Person", "json"))["items"]
        assert matching and all(s["type_label"] == "Person" for s in matching), matching
        assert {s["id"] for s in matching} == original_ids, matching
        assert all(s["href"] == f"/{lang}/id/" + s["id"] for s in matching), matching

    metadata = page("/de/search?q=5001156")
    assert "Ressource · 5001156" in " ".join(metadata.text), metadata.text
    filtered = page("/de/search?q=Silbermann&type=Resource")
    assert filtered.groups == ["Resource"], filtered.groups
    plain = json.loads(read("/api/v1/entities?q=Silbermann&limit=2", "json"))
    next_page = json.loads(read(plain["next"], "json"))
    first = plain["items"] + next_page["items"]
    assert [r["type"] for r in first[:3]] == ["Person"] * 3, first
    assert len({r["id"] for r in first}) == len(first), first
    q = "?" + urlencode({"q": "Orgelbau", "scheme": "music-occupation"})
    vocab = page("/de/vocab" + q)
    fragment = page("/de/vocab/results" + q)
    term = "/de/vocab/music-occupation/18.05.02."
    assert term in fragment.links and term in vocab.links
    assert all(u in vocab.links for u in fragment.links), fragment.links
    assert "/de/vocab/" not in " ".join(page("/de/vocab/results?q=zzzzzzzzzzzzz").links)
    return {"origin": origin, "checks": checks, "http_checks": len(checks),
            "first_person_ids": [r["id"] for r in first[:3]], "script_sha256": asset_hash}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True)
    parser.add_argument("--asset-sha256", required=True)
    options = parser.parse_args()
    print(json.dumps(check(options.origin.rstrip("/"), options.asset_sha256), indent=2))
