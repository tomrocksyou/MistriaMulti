"""The start file next to the game: Windows' calls still work, the launcher starts with the game and ends with it."""
import ctypes
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time


def run(build):
    build = Path(build).resolve()
    ours, real = ctypes.WinDLL(str(build / "mistrimulti-start.dll")), ctypes.WinDLL(r"C:\Windows\System32\version.dll")
    for name in ("GetFileVersionInfoSizeW", "GetFileVersionInfoSizeA"):
        path = r"C:\Windows\System32\user32.dll"
        path = path if name.endswith("W") else path.encode()
        a, b = getattr(ours, name)(path, None), getattr(real, name)(path, None)
        assert a == b != 0, (name, a, b)
    text = [ctypes.create_unicode_buffer(200) for _ in range(2)]
    assert ours.VerLanguageNameW(0x409, text[0], 200) == real.VerLanguageNameW(0x409, text[1], 200) and text[0].value == text[1].value != ""
    print("PASS: calls give the same answers as Windows' own file")

    script = "import ctypes,sys,time\nk=ctypes.WinDLL('kernel32');k.LoadLibraryW.restype=ctypes.c_void_p\nfor _ in range(50): k.FreeLibrary(ctypes.c_void_p(k.LoadLibraryW(sys.argv[1])))\ntime.sleep(.3)"
    assert subprocess.run([sys.executable, "-c", script, str(build / "mistrimulti-start.dll")]).returncode == 0
    print("PASS: a program that loads and drops the start file at once keeps running")

    with tempfile.TemporaryDirectory(prefix="mm starter ", ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        game, tools, data = tmp / "Fields of Mistria", tmp / "Mistria tools", tmp / "local"
        for d in (game, tools, data):
            d.mkdir()
        (data / "FieldsOfMistria" / "mod_data" / "mistrimulti").mkdir(parents=True)
        for name in ("FieldsOfMistria.exe", "other.exe"):
            shutil.copy(build / "versiongame.exe", game / name)
        shutil.copy(build / "mistrimulti-start.dll", game / "version.dll")
        for name in ("MistriMultiLauncher.exe", "mistrimulti-helper.exe"):
            shutil.copy(build / name, tools)
        env = dict(os.environ, LOCALAPPDATA=str(data))
        env.pop("MISTRIMULTI_LAUNCHER", None)
        folder, status = game / "mistrimulti-folder.txt", data / "FieldsOfMistria/mod_data/mistrimulti/menu/status.json"

        def play(exe="FieldsOfMistria.exe", args=(), before=(), **extra):
            shutil.rmtree(status.parent, ignore_errors=True)
            process = subprocess.Popen([*before, str(game / exe), *args], env=dict(env, **extra), cwd=game)
            states, end = set(), time.time() + 20
            while process.poll() is None and time.time() < end:
                try:
                    states.add(json.loads(status.read_text())["state"])
                except (OSError, ValueError, KeyError):
                    pass
                time.sleep(.05)
            code = process.wait(5)
            time.sleep(1)
            last = json.loads(status.read_text())["state"] if status.exists() else None
            return code, states, last

        assert play() == (7, set(), None)
        print("PASS: without the folder note the game just starts")
        for encoding, line in (("utf-16", str(tools)), ("utf-16-le", str(tools) + "\\\r\n")):
            folder.write_bytes(line.encode(encoding))
            code, states, last = play()
            assert code == 7 and states and last == "stopped", (code, states, last)
        print("PASS: the launcher starts with the game and ends with it:", sorted(states))
        control = status.parent.parent / "control.json"
        (control.parent / "local_identity.json").unlink()
        shutil.copy(build / "noisyid.exe", tools / "mistrimulti-steam-id.exe")
        (game / "steam_api64.dll").write_bytes(b"x")
        assert play()[0] == 7 and json.loads(control.read_text())["uid"] == "steam:76561190000000009", control.read_text()
        (tools / "mistrimulti-steam-id.exe").unlink()
        print("PASS: the Steam identity is found behind lines that Steam prints first")

        first = subprocess.Popen([str(game / "FieldsOfMistria.exe")], env=env, cwd=game)
        time.sleep(2.5)
        second = subprocess.Popen([str(game / "FieldsOfMistria.exe")], env=env, cwd=game)
        epochs, first_epoch = set(), json.loads(control.read_text())["epoch"]
        while second.poll() is None:
            try:
                now = json.loads(control.read_text())["epoch"]
                state = json.loads(status.read_text())["state"]
                if first.poll() is not None and now != first_epoch:
                    epochs.add((now, state))
                elif first.poll() is None:
                    assert now == first_epoch, "the second launcher did not wait"
            except (OSError, ValueError):
                pass
            time.sleep(.05)
        assert len({e for e, _ in epochs}) == 1 and "idle" in {st for _, st in epochs}, epochs
        time.sleep(1)
        print("PASS: a quick restart waits for the old launcher, then takes over")

        assert play("other.exe") == (7, set(), None)
        assert play(args=["--mistrimulti-direct"]) == (7, set(), None)
        assert play(MISTRIMULTI_LAUNCHER="1") == (7, set(), None)
        print("PASS: other programs, the direct flag and a launcher that is already there start nothing")
        code, states, last = play(before=[str(tools / "MistriMultiLauncher.exe"), "--steam"])
        assert code == 7 and states and last == "stopped", (code, states, last)
        print("PASS: the Steam line still works with the start file in place")
        shutil.copy(build / "fakesteam.exe", tools / "mistrimulti-steam-id.exe")
        waits, lobby = tools / "steam_wait.txt", "109775245551234567"
        for before, args, wanted in (((), ["+connect_lobby", lobby], lobby), ((), [], "0"), ((), ["--mistrimulti-direct", "+connect_lobby", lobby], None),
                                     ([str(tools / "MistriMultiLauncher.exe"), "--steam"], ["+connect_lobby", lobby], lobby)):
            waits.unlink(missing_ok=True)
            assert play(args=args, before=before)[0] == 7, ("the game did not start", args)
            got = waits.read_text("utf-16-le").split('"')[4].split()[0] if waits.exists() else None
            assert got == wanted, (args, got)
        (tools / "mistrimulti-steam-id.exe").unlink()
        print("PASS: an accepted Steam invite starts the game, and its number reaches the Steam program")
        for bad in (str(tmp / "gone"), "", 'x" & calc "', "z" * 3000):
            folder.write_bytes(bad.encode("utf-16"))
            assert play() == (7, set(), None), bad[:20]
        print("PASS: a moved folder or a broken note never stops the game")


if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else "build")
    print("ALL PASS")
