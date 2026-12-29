#!/bin/sh
set -eu
project=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
mkdir -p "$project/build"
sh "$project/scripts/winlibs.sh" "$project/build/winlibs"
cd "$project/build"
nasm -f win64 -I ../helper/include/ -I ../common/ -I ../launcher/ ../launcher/launcher.asm -o launcher.obj
lld-link /nologo /machine:x64 /subsystem:windows /entry:start /nodefaultlib /incremental:no \
    /out:MistriMultiLauncher.exe launcher.obj /libpath:winlibs kernel32.lib user32.lib shell32.lib ole32.lib ws2_32.lib bcrypt.lib
nasm -f win64 ../tests/fakegame/fakegame.asm -o fakegame.obj
lld-link /nologo /machine:x64 /subsystem:console /entry:start /nodefaultlib /out:fakegame.exe fakegame.obj \
    /libpath:winlibs kernel32.lib
echo "Launcher built: build/MistriMultiLauncher.exe"
nasm -f win64 ../tests/fakegame/fakeupdate.asm -o fakeupdate.obj
lld-link /nologo /machine:x64 /subsystem:console /entry:start /nodefaultlib /out:fakeupdate.exe fakeupdate.obj \
    /libpath:winlibs kernel32.lib shell32.lib
echo "Test update program built: build/fakeupdate.exe"
nasm -f win64 ../tests/fakegame/fakecurl.asm -o fakecurl.obj
lld-link /nologo /machine:x64 /subsystem:console /entry:start /nodefaultlib /out:fakecurl.exe fakecurl.obj \
    /libpath:winlibs kernel32.lib
echo "Test curl built: build/fakecurl.exe"
nasm -f win64 -I ../helper/include/ ../tests/fakegame/fakesteam.asm -o fakesteam.obj
lld-link /nologo /machine:x64 /subsystem:console /entry:fake_main /nodefaultlib /out:fakesteam.exe fakesteam.obj \
    /libpath:winlibs kernel32.lib shell32.lib user32.lib
echo "Test Steam program built: build/fakesteam.exe"
