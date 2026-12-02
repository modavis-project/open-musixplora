#!/bin/sh
# Run on the assigned VPS from this directory; touches one dedicated include.
set -eu
cd "$(dirname "$0")"
action=${1:?use test, activate, or remove}
case "$action" in test|activate|remove) ;; *) exit 2 ;; esac
slot=${2:?supply the 16-hex-digit deployment slot from the staging receipt}
case "$slot" in *[!0-9a-f]*) exit 2;; esac
[ "${#slot}" -eq 16 ] || exit 2
if [ "$action" != remove ]; then
    # Hold the same register stable from both replica checks to the edge switch.
    exec 8<../editions/.retain.lock
    flock -s 8
    for role in primary mirror; do
        docker exec -i "open-musixplora-$slot-$role-1" python - < check_route_editions.py
    done
fi
proxy=npm-app-1
test -s nginx.conf
# Send only the app's vhost to a unique temporary location inside the proxy.
candidate=$(docker exec "$proxy" mktemp /tmp/open-musixplora-route.XXXXXXXX)
trap 'docker exec "$proxy" rm -f "$candidate" >/dev/null' EXIT
sed "s/DEPLOYMENT_SLOT/$slot/g" nginx.conf | docker exec -i "$proxy" sh -c 'cat > "$1"' _ "$candidate"
docker exec -i "$proxy" sh -se -- "$action" "$candidate" <<'INNER'
action=$1
candidate=$2
custom=/data/nginx/custom
main=$custom/http.conf
route=$custom/open-musixplora.inc
marker="include $route;"
test -f "$main" && test ! -L "$main"
exec 9>/tmp/open-musixplora-route.lock
flock -x 9
testroot=$(mktemp -d /tmp/open-musixplora-test.XXXXXXXX)
trap 'rm -rf "$testroot"' EXIT
cat > "$testroot/nginx.conf" <<CONFIG
user npm;
include /etc/nginx/modules/*.conf;
pid $testroot/test.pid;
error_log stderr warn;
events {}
http {
    include $candidate;
}
CONFIG
nginx -t -q -c "$testroot/nginx.conf"
[ "$action" != test ] || exit 0

before=$(sha256sum "$main" | cut -d ' ' -f1)
cp -p "$main" "$testroot/main.before"
if [ -f "$route" ]; then
    test ! -L "$route"
    cp -p "$route" "$testroot/route.before"
fi
active=$(grep -Fxc "$marker" "$main" || true)
case "$active" in 0|1) ;; *) echo "Conflicting include entries" >&2; exit 1;; esac
if [ "$action" = activate ]; then
    if [ "$active" -eq 1 ] && cmp -s "$candidate" "$route"; then
        echo "Route already active"
        exit 0
    fi
    if [ "$active" -eq 0 ] && [ -e "$route" ] && ! cmp -s "$candidate" "$route"; then
        echo "A different detached include exists; inspect it first" >&2
        exit 1
    fi
    cp "$candidate" "$route.next"
    chmod 0644 "$route.next"
    mv "$route.next" "$route"
    if [ "$active" -eq 0 ]; then
        test "$(sha256sum "$main" | cut -d ' ' -f1)" = "$before"
        printf '\n%s\n' "$marker" >> "$main"
    fi
else
    [ "$active" -eq 1 ] || { echo "Route already inactive"; exit 0; }
    cmp -s "$candidate" "$route" || { echo "Installed route differs; inspect it first" >&2; exit 1; }
    cp -p "$main" "$main.open-musixplora-next"
    awk -v wanted="$marker" '$0 != wanted' "$main" > "$main.open-musixplora-next"
    test "$(sha256sum "$main" | cut -d ' ' -f1)" = "$before"
    mv "$main.open-musixplora-next" "$main"
fi
after=$(sha256sum "$main" | cut -d ' ' -f1)
if ! nginx -t -q || ! nginx -s reload; then
    if [ "$(sha256sum "$main" | cut -d ' ' -f1)" = "$after" ]; then
        cp -p "$testroot/main.before" "$main"
    fi
    if [ -e "$testroot/route.before" ]; then
        cp -p "$testroot/route.before" "$route"
    else
        rm -f "$route"
    fi
    exit 1
fi
if [ "$action" = remove ]; then rm "$route"; fi
echo "Dedicated route $action succeeded"
INNER
