"""Exercise the prepared rules with real loopback Apache and HTTP requests."""
import http.client
from pathlib import Path
import shutil
import tempfile

try:
    from .apache_loopback import apache
except ImportError:  # Direct CLI invocation
    from apache_loopback import apache


def check():
    host = "https://musixplora.modavis.org"
    cases = [
        ("/musixplora/", "*/*", 302, host + "/"),
        ("/musixplora/id/a0003", "text/html", 303, host + "/id/a0003"),
        ("/musixplora/id/%20p2190", "*/*", 303, host + "/id/%20p2190"),
        ("/musixplora/id/c0132%20/json", "*/*", 303, host + "/api/v1/entities/c0132%20"),
        ("/musixplora/id/n0612%7Cn", "application/json", 303, host + "/api/v1/entities/n0612%7Cn"),
        ("/musixplora/id/%3Cb%3EStum", "text/html", 303, host + "/id/%3Cb%3EStum"),
        ("/musixplora/id/a0003?to=https://example.com", "application/json;q=0", 303, host + "/id/a0003"),
        ("/musixplora/id/a0003", "application/ld+json", 303, host + "/api/v1/entities/a0003.jsonld"),
        ("/musixplora/id/a0003", "application/json;q=0.9", 303, host + "/api/v1/entities/a0003"),
        ("/musixplora/vocab/music-occupation/18.05.02.", "text/html", 303, host + "/vocab/music-occupation/18.05.02."),
        ("/musixplora/vocab/music-occupation/18.05.02.", "application/json", 303, host + "/api/v1/vocab/music-occupation/18.05.02."),
        ("/musixplora/vocab/music-occupation/18.05.02./json", "*/*", 303, host + "/api/v1/vocab/music-occupation/18.05.02."),
        ("/musixplora/version/1/id/a0003", "text/html", 303, host + "/version/1/id/a0003"),
        ("/musixplora/version/1/id/%20p2190", "application/json", 303, host + "/version/1/id/%20p2190"),
        ("/musixplora/version/2/id/c0132%20/json", "*/*", 303, host + "/version/2/api/v1/entities/c0132%20"),
        ("/musixplora/version/1/downloads", "*/*", 303, host + "/version/1/downloads"),
        ("/musixplora/version/01/id/a0003", "*/*", 404, None),
        ("/musixplora/id/a0003/extra", "*/*", 404, None),
    ]
    for name, suffix in (("modon", ".jsonld"), ("cidoc-crm", ".ttl")):
        for prefix, identifier in (("version/2/", "4013925"), ("version/1/", "c0132%20"), ("", "%20p2190")):
            cases.append(("/musixplora/" + prefix + "id/" + identifier + "/" + name, "*/*", 303,
                          host + "/" + prefix + "data/" + name + "/" + identifier + suffix))
    with tempfile.TemporaryDirectory(prefix="mxp-w3id-") as tmp:
        base = Path(tmp)
        base.chmod(0o755)
        namespace = base / "www" / "musixplora"
        namespace.mkdir(parents=True)
        shutil.copyfile(Path(__file__).resolve().parents[1] / "w3id/musixplora/.htaccess",
                        namespace / ".htaccess")
        with apache(base) as port:
            for path, media_type, expected, target in cases:
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=4)
                connection.request("GET", path, headers={"Accept": media_type})
                response = connection.getresponse()
                actual = (response.status, response.getheader("Location"))
                assert actual == (expected, target), (path, media_type, actual, (expected, target))
                if target:
                    assert "accept" in (response.getheader("Vary") or "").lower(), path
                connection.close()
    print(f"Verified {len(cases)} local Apache redirect cases.")


if __name__ == "__main__":
    check()
