#!/bin/sh
HOST=${LAPTOP:?set LAPTOP to the address of the other computer}
KEY=${LAPTOP_KEY:-$HOME/.ssh/asmen_laptop}
SSH="ssh -i $KEY -o BatchMode=yes -o LogLevel=ERROR $HOST"
SCP="scp -q -i $KEY -o BatchMode=yes -o LogLevel=ERROR"
HERE=$(dirname "$0")
rps() { enc=$(printf '%s' "$1" | python -c "import sys,base64;print(base64.b64encode(sys.stdin.read().encode('utf-16-le')).decode())"); $SSH "powershell -NoProfile -NonInteractive -EncodedCommand $enc" 2>&1 | grep -v '^#< CLIXML\|^<Objs'; }
run_task() {
  rps 'Remove-Item C:\mmtest\done.txt,C:\mmtest\error.txt -EA 0; schtasks /run /tn MMInput | Out-Null
$t=0; while(-not (Test-Path C:\mmtest\done.txt) -and -not (Test-Path C:\mmtest\error.txt) -and $t -lt 300){ Start-Sleep -Milliseconds 100; $t++ }
if(Test-Path C:\mmtest\error.txt){ "ERROR: " + (Get-Content C:\mmtest\error.txt -Raw) } elseif(-not (Test-Path C:\mmtest\done.txt)) { "TIMEOUT" }'
}
case "$1" in
setup)
  rps 'New-Item -ItemType Directory -Force C:\mmtest | Out-Null'
  $SCP "$HERE/mminput.ps1" "$HOST:C:/mmtest/mminput.ps1"
  rps 'schtasks /create /f /tn MMInput /sc once /st 23:59 /it /rl LIMITED /tr "powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File C:\mmtest\mminput.ps1" | Out-String' ;;
do)
  shift; tmp=$(mktemp); for l in "$@"; do printf '%s\r\n' "$l"; done > "$tmp"
  $SCP "$tmp" "$HOST:C:/mmtest/cmd.txt"; rm -f "$tmp"; run_task ;;
shot)
  out=${2:-shot.png}; printf 'shot C:\\mmtest\\shot.png\r\n' > /tmp/mmshot.txt
  $SCP /tmp/mmshot.txt "$HOST:C:/mmtest/cmd.txt"; run_task; $SCP "$HOST:C:/mmtest/shot.png" "$out" && echo "$out" ;;
ps) rps "$2" ;;
esac
