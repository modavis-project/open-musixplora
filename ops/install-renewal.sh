#!/bin/sh
# Preserve all existing entries and install the user's dedicated daily job.
set -eu
cd "$(dirname "$0")"
dir=$(pwd -P)
case "$dir" in *[!a-zA-Z0-9_./-]*) echo "Unsupported cron working path" >&2; exit 1;; esac
flockfile="$dir/.renewal-cron.lock"
exec 9>"$flockfile"
flock -x 9
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
read_cron() {
    if ! crontab -l > "$1" 2>"$tmp/error"; then
        grep -qi 'no crontab' "$tmp/error" || return 1
        : > "$1"
    fi
}
read_cron "$tmp/before"
line="39 4 * * * /bin/sh $dir/renew.sh # open-musixplora-tls"
if grep -Fxq "$line" "$tmp/before"; then exit 0; fi
if grep -Fq ' # open-musixplora-tls' "$tmp/before"; then
    echo "A different openMusiXplora renewal job exists" >&2; exit 1
fi
cat "$tmp/before" > "$tmp/new"
printf '\n%s\n' "$line" >> "$tmp/new"
read_cron "$tmp/current"
cmp -s "$tmp/current" "$tmp/before" || { echo "Concurrent crontab change" >&2; exit 1; }
crontab "$tmp/new"
