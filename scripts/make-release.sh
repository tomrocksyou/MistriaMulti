#!/bin/sh
set -eu
project=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$project"
bindir=
out=release/latest.txt
linuxtar=
if [ "${1:-}" = "--bin" ]; then
    [ $# -eq 3 ] || [ $# -eq 4 ] || { echo "usage: make-release.sh [--bin <dir> <outfile> [<Linux tar.gz>]]" >&2; exit 2; }
    bindir=$2
    out=$3
    linuxtar=${4:-}
elif [ $# -ne 0 ]; then
    echo "usage: make-release.sh [--bin <dir> <outfile>]" >&2
    exit 2
fi
version=$(sed -n 's/^version = "\(.*\)"/\1/p' mod/mistrimulti/manifest.toml | head -n 1)
[ -n "$version" ] || { echo "no version in manifest.toml" >&2; exit 1; }
case $version in
    *[!0-9.]* | .* | *. | *..*) echo "version '$version' must be digits and dots (like 0.2.0)" >&2; exit 1 ;;
esac
tools="MistriMulti.exe MistriMultiLauncher.exe mistrimulti-helper.exe mistrimulti-steam-id.exe"
start=mistrimulti-start.dll
body=$(mktemp)
trap 'rm -f "$body"' EXIT
find mod/mistrimulti -type f | LC_ALL=C sort | while read -r f; do
    printf '%s %s\n' "$(sha256sum "$f" | cut -d' ' -f1)" "$f"
done > "$body"
if [ -n "$bindir" ]; then
    for t in $tools; do
        [ -f "$bindir/$t" ] || { echo "missing $bindir/$t" >&2; exit 1; }
        printf '%s bin/%s\n' "$(sha256sum "$bindir/$t" | cut -d' ' -f1)" "$t" >> "$body"
    done
    [ -f "$bindir/$start" ] || { echo "missing $bindir/$start" >&2; exit 1; }
fi
count=$(wc -l < "$body" | tr -d ' ')
mkdir -p "$(dirname -- "$out")"
{
    printf 'version %s\n' "$version"
    if [ -n "$linuxtar" ]; then
        [ "$(basename "$linuxtar")" = "MistriaMulti-$version-Linux.tar.gz" ] || { echo "$linuxtar must be named MistriaMulti-$version-Linux.tar.gz" >&2; exit 1; }
        printf '#linux-tar %s %s\n' "$(sha256sum "$linuxtar" | cut -d' ' -f1)" "$(basename "$linuxtar")"
    fi
    if [ -n "$bindir" ]; then printf '#start-dll %s %s\n' "$(sha256sum "$bindir/$start" | cut -d' ' -f1)" "$start"; fi
    cat "$body"
    printf 'end %s\n' "$count"
} > "$out"
echo "$out written for version $version ($count files)"
