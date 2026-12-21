#!/bin/sh
# Testing only: copy this PC's modded assets.zip and the mistrimulti + dev kit mod folders to the second test computer,
# stop the game there and start it again through the launcher task (lap.sh setup; C:\mmtest\launch.cmd).
HOST=${LAPTOP:-192.168.68.118}
KEY=${LAPTOP_KEY:-$HOME/.ssh/asmen_laptop}
GAME=${GAME_DIR:-D:/SteamLibrary/steamapps/common/Fields of Mistria}
O="-i $KEY -o BatchMode=yes -o LogLevel=ERROR"
HERE=$(dirname "$0")
sh "$HERE/lap.sh" ps 'Get-Process FieldsOfMistria,MistriMultiLauncher,mistrimulti-helper -EA 0 | Stop-Process -Force'
scp -q $O "$GAME/assets.zip" "$HOST:$GAME/assets.zip" || exit 1
tmp=$(mktemp)
tar -C "$GAME/mods" -cf "$tmp" mistrimulti mistrimulti_devkit && scp -q $O "$tmp" "$HOST:C:/mmtest/mods.tar"; rm -f "$tmp"
sh "$HERE/lap.sh" ps "tar -C '$GAME/mods' -xf C:\\mmtest\\mods.tar; (Get-FileHash '$GAME/assets.zip').Hash"
powershell -NoProfile -c "(Get-FileHash '$GAME/assets.zip').Hash"
[ "$1" = "--start" ] && sh "$HERE/lap.sh" ps 'schtasks /run /tn MMLaunch | Out-Null; "started"'
