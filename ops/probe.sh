#!/bin/sh
# Reach both blue/green candidate replicas from the existing NPM network;
# then exercise Nginx failover in a separate, short-lived loopback process.
set -eu
slot=${1:?supply the slot from the staging receipt}
case "$slot" in *[!0-9a-f]*) exit 2;; esac
[ "${#slot}" -eq 16 ] || exit 2
docker exec -i npm-app-1 sh -se -- "$slot" "${2:-}" "${3:-}" <<'INNER'
slot=$1
expected_manifest=$2
expected_release=$3
primary=open-musixplora-$slot-primary
mirror=open-musixplora-$slot-mirror
tmp=$(mktemp -d /tmp/open-musixplora-failover.XXXXXXXX)
cleanup() {
    if [ -f "$tmp/probe.pid" ]; then
        nginx -c "$tmp/nginx.conf" -s quit
    fi
    rm -rf "$tmp"
}
trap cleanup EXIT
for service in "$primary" "$mirror"; do
    curl -fsS --retry 3 --retry-all-errors --retry-delay 1 --max-time 8 "http://$service:8080/healthz" -o "$tmp/$service.health"
    curl -fsS --retry 3 --retry-all-errors --retry-delay 1 --max-time 8 "http://$service:8080/api/v1/entities/a0003" -o "$tmp/$service.json"
    curl -fsS --max-time 8 "http://$service:8080/openapi.json" -o "$tmp/$service.schema"
    curl -fsS --max-time 8 "http://$service:8080/downloads/manifest.json" -o "$tmp/$service.manifest"
    if [ -n "$expected_manifest" ]; then
        test "$(sha256sum "$tmp/$service.manifest" | cut -d ' ' -f1)" = "$expected_manifest"
    fi
    python3 - "$tmp/$service" "$expected_release" <<'PYTHON'
import json, sys
base, expected = sys.argv[1:]
with open(base + ".health") as f: health = json.load(f)
with open(base + ".json") as f: entity = json.load(f)
with open(base + ".schema") as f: schema = json.load(f)
with open(base + ".manifest") as f: manifest = json.load(f)
assert health["status"] == "ok"
assert health["release"] == entity["dataset_version"] == manifest["release"]
assert not expected or expected == health["release"]
assert len(schema["components"]["schemas"]) >= 18
PYTHON
done
cmp "$tmp/$primary.json" "$tmp/$mirror.json"
python3 -c "import json,sys; assert json.load(open(sys.argv[1]))['id'] == 'a0003'" "$tmp/$primary.json"
# A separate daemon listens only on a temporary Unix socket. Its primary
# points to a missing local socket, so the real mirror must serve this read.
cat > "$tmp/nginx.conf" <<CONF
user npm;
pid $tmp/probe.pid;
error_log $tmp/probe.log;
events {}
http {
    access_log off;
    upstream candidate {
        server unix:$tmp/no-primary.sock max_fails=1 fail_timeout=10s;
        server $mirror:8080 backup;
    }
    server {
        listen unix:$tmp/reader.sock;
        location / {
            proxy_next_upstream error timeout invalid_header http_500 http_502 http_503 http_504;
            proxy_next_upstream_tries 2;
            proxy_pass http://candidate;
        }
    }
}
CONF
nginx -t -q -c "$tmp/nginx.conf"
nginx -c "$tmp/nginx.conf"
curl -fsS --max-time 10 --unix-socket "$tmp/reader.sock" http://localhost/api/v1/entities/a0003 -o "$tmp/failover.json"
cmp "$tmp/$mirror.json" "$tmp/failover.json"
echo "Both replicas and a failed-primary Nginx read returned matching entity data."
INNER
