#!/bin/sh
set -eu
[ $# -eq 3 ] || { echo "usage: make-player-packages.sh <windows bin dir> <linux bin dir> <out dir>" >&2; exit 2; }
project=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
winbin=$1
linbin=$2
mkdir -p "$3"
out=$(CDPATH= cd -- "$3" && pwd)
version=$(sed -n 's/^version = "\(.*\)"/\1/p' "$project/mod/mistrimulti/manifest.toml" | head -n 1)
[ -n "$version" ] || { echo "no version in manifest.toml" >&2; exit 1; }
name=MistriaMulti
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT

common() {    # $1: staging folder
    mkdir -p "$1/mod"
    cp -R "$project/mod/mistrimulti" "$1/mod/"
    cp "$project/LICENSE" "$project/CONTACT.md" "$1/"
}

plain() {    # the page without its web marks
    sed -E -e '/^<\/?details>$/d' -e 's/<[^>]*summary>//g; s/<\/?b>//g' \
        -e 's/\[([^]]*)\]\((https?:[^)]*)\)/\1 (\2)/g; s/\*\*//g; s/`//g; s/^#+ //' "$1" | cat -s
}

w=$stage/win/$name
mkdir -p "$w/scripts"
common "$w"
for f in MistriMulti.exe MistriMultiLauncher.exe mistrimulti-helper.exe mistrimulti-steam-id.exe mistrimulti-start.dll; do
    [ -f "$winbin/$f" ] || { echo "missing $winbin/$f" >&2; exit 1; }
    cp "$winbin/$f" "$w/"
done
cp "$project/Install-Mod.bat" "$w/"
cp "$project/scripts/Install-Mod.ps1" "$project/scripts/Find-Game.ps1" "$w/scripts/"
plain "$project/README.md" | sed 's/$/\r/' > "$w/HOW-TO-PLAY.txt"
rm -f "$out/MistriaMulti-$version-Windows.zip"
(cd "$stage/win" && zip -q -r -X "$out/MistriaMulti-$version-Windows.zip" "$name")

l=$stage/lin/$name
mkdir -p "$l"
common "$l"
for f in mistrimulti-launcher mistrimulti-manager mistrimulti-helper-linux mistrimulti-steam-id-linux; do
    [ -f "$linbin/$f" ] || { echo "missing $linbin/$f" >&2; exit 1; }
    cp "$linbin/$f" "$l/"
    chmod 755 "$l/$f"
done
cp "$project/install.sh" "$l/"
chmod 755 "$l/install.sh"
plain "$project/README.md" > "$l/HOW-TO-PLAY.txt"
tar -C "$stage/lin" -czf "$out/MistriaMulti-$version-Linux.tar.gz" "$name"

echo "$out/MistriaMulti-$version-Windows.zip"
echo "$out/MistriaMulti-$version-Linux.tar.gz"
