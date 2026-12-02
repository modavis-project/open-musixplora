#!/bin/sh
# Check both candidate replicas and their read-only data mounts before switching.
set -eu
cd "$(dirname "$0")/.."
slot=${1:?expected deployment slot}
bundle=${2:?expected installed bundle}
base_sha=${3:?base manifest hash}
json_sha=${4:?snapshot JSON hash}
zip_sha=${5:?snapshot ZIP hash}
manifest_sha=${6:?snapshot manifest hash}
case "$slot$bundle" in *[!0-9a-f]*) exit 2;; esac
[ "${#slot}" -eq 16 ] && [ "${#bundle}" -eq 20 ] || exit 2
project=open-musixplora-$slot
for role in primary mirror; do
    name="$project-$role-1"
    test "$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' "$name")" = "$project"
    test "$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/submissions"}}present{{end}}{{end}}' "$name")" = ""
    editions=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/editions"}}{{.Source}} {{.RW}}{{end}}{{end}}' "$name")
    test "$editions" = "$(pwd -P)/editions false"
    release=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/release"}}{{.Source}} {{.RW}}{{end}}{{end}}' "$name")
    test "$release" = "$(pwd -P)/releases/$bundle false"
    origin="http://open-musixplora-$slot-$role:8080"
    docker exec -i npm-app-1 /opt/certbot/bin/python3 - --origin "$origin" \
        --base-manifest-sha "$base_sha" --json-sha "$json_sha" --zip-sha "$zip_sha" \
        --manifest-sha "$manifest_sha" < ops/check_place_snapshot.py > "receipts/place-$role-$slot.json"
    docker exec -i npm-app-1 /opt/certbot/bin/python3 - --origin "$origin" \
        < ops/check_http.py > "receipts/base-$role-$slot.json"
done
echo "Both replicas passed catalogue and snapshot checks with read-only data mounts."
