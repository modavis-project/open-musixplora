#!/bin/sh
# Compare the original, running unrelated containers to the pre-deploy census.
set -eu
cd "$(dirname "$0")/.."
baseline=${1:?supply the before-deployment container census}
test -s "$baseline"
current=$(mktemp)
trap 'rm -f "$current"' EXIT
docker inspect --format '{{.Name}} {{.State.StartedAt}} {{.RestartCount}}' $(docker ps -q) | sort > "$current"
if ! comm -23 "$baseline" "$current" | awk 'NF {print; n++} END {exit n > 0}'; then
    echo "An original running container changed; inspect before proceeding" >&2
    exit 1
fi
echo "All $(wc -l < "$baseline" | tr -d ' ') original containers have the same start times and restart counters."
