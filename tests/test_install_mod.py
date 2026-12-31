"""Install-Mod.ps1 on pretend game folders: what it adds, what it leaves alone, and that it always says what to do next."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
NEXT, STARTS = "Now open MOMI", "Multiplayer now starts together with the game."


def main(start_file):
    ours = Path(start_file).read_bytes()
    with tempfile.TemporaryDirectory(prefix="mm install ") as tmp:
        package = Path(tmp) / "My [mods] \u00e9t\u00e9" / "MistriaMulti"
        (package / "scripts").mkdir(parents=True)
        (package / "mod").mkdir()
        shutil.copytree(ROOT / "mod" / "mistrimulti", package / "mod" / "mistrimulti")
        for name in ("LICENSE", "CONTACT.md"):
            shutil.copy(ROOT / name, package)
        for name in ("Install-Mod.ps1", "Find-Game.ps1"):
            shutil.copy(ROOT / "scripts" / name, package / "scripts")
        start = package / "mistrimulti-start.dll"
        start.write_bytes(ours)
        programs = ("MistriMulti.exe", "MistriMultiLauncher.exe", "mistrimulti-helper.exe", "mistrimulti-steam-id.exe")
        for name in programs:
            (package / name).write_bytes(b"new " + name.encode())
        steam = Path(tmp) / "Steam [x]"
        config = steam / "userdata" / "1" / "config" / "localconfig.vdf"

        def steam_line(folder):
            config.parent.mkdir(parents=True, exist_ok=True)
            line = f'"{folder}\\MistriMultiLauncher.exe" --steam %command%'.replace("\\", "\\\\").replace('"', '\\"')
            config.write_text('"apps"\n{\n"10"\n{\n"LaunchOptions"\t\t"-novid \\"a\\""\n}\n"2142790"\n{\n"LaunchOptions"\t\t"' + line + '"\n}\n}\n', encoding="utf-8")

        count = 0

        def game(existing=None):
            nonlocal count
            count += 1
            folder = Path(tmp) / f"game {count}"
            folder.mkdir()
            (folder / "Maybe.toml").touch()
            if existing is not None:
                (folder / "version.dll").write_bytes(existing)
            return folder

        def install(folder, *extra, cwd=None, target=None, running=""):
            r = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
                                "function Get-Process { " + running + " }; & $env:MM_SCRIPT -GameDirectory $env:MM_GAME -SteamDirectory $env:MM_STEAM " + " ".join(extra)], capture_output=True, text=True, errors="replace",
                               cwd=cwd, env=dict(__import__("os").environ, MM_SCRIPT=str(package / "scripts" / "Install-Mod.ps1").replace("[", "`[").replace("]", "`]"), MM_GAME=target or str(folder), MM_STEAM=str(steam)))
            return r.returncode, r.stdout + r.stderr

        def good(folder, out):
            assert out[0] == 0 and STARTS in out[1] and NEXT in out[1], out
            assert (folder / "version.dll").read_bytes() == ours
            assert (folder / "mistrimulti-folder.txt").read_text("utf-16") == str(package)
            assert not (folder / "version.dll.new").exists()
            files = [p.relative_to(package / "mod") for p in (package / "mod").rglob("*") if p.is_file()]
            assert files and all((folder / "mods" / f).is_file() for f in files)

        for name, existing in (("new", None), ("again", ours), ("empty leftover", b"")):
            folder = game(existing)
            good(folder, install(folder))
            print("PASS: install,", name)
        folder = game()
        code, out = install(folder, running="'game'")
        assert code != 0 and "Close the game" in out and sorted(p.name for p in folder.iterdir()) == ["Maybe.toml"], out
        assert "CategoryInfo" not in out and "run this again" in out, out
        print("PASS: nothing changes while the game runs")
        find = package / "scripts" / "Find-Game.ps1"
        kept = find.read_bytes()
        find.write_text("function Find-MistriMultiGame([string]$d) { if ($d) { return $d }; throw 'Game not found.' }")

        def ask(answer):
            script = str(package / "scripts" / "Install-Mod.ps1").replace("[", "`[").replace("]", "`]")
            r = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
                                "function Get-Process { }; function Read-Host($t) { Write-Host $t; $env:MM_ANSWER }; & $env:MM_SCRIPT -SteamDirectory $env:MM_STEAM"],
                               capture_output=True, text=True, errors="replace",
                               env=dict(__import__("os").environ, MM_SCRIPT=script, MM_ANSWER=answer, MM_STEAM=str(steam)))
            return r.returncode, r.stdout + r.stderr
        folder = game()
        out = ask(f' "{folder}" ')
        good(folder, out)
        assert "Browse local files" in out[1], out
        for wrong in ("", str(package), "Z:\\nothing here"):
            code, out = ask(wrong)
            assert code != 0 and "Not installed" in out and "CategoryInfo" not in out, out
        find.write_bytes(kept)
        print("PASS: a game that is not found is asked for, and a wrong answer gets a plain message")
        missing = next(c for c in "QRSTUVWXYZ" if not Path(c + ":\\").exists())
        library = Path(tmp) / "\u0418\u0433\u0440\u044b f\u00fcr"
        there = library / "steamapps" / "common" / "Fields of Mistria"
        there.mkdir(parents=True)
        (there / "Maybe.toml").touch()
        root = Path(tmp) / "root"
        (root / "steamapps").mkdir(parents=True)
        (root / "steamapps" / "libraryfolders.vdf").write_text('"path"\t\t"' + missing + ':\\\\Games"\n"path"\t\t"' + str(library).replace("\\", "\\\\") + '"\n', encoding="utf-8")
        r = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
                            "function Get-ItemProperty { @{ SteamPath = $env:MM_ROOT } }; . $env:MM_FIND; ${env:ProgramFiles(x86)} = $env:MM_ROOT; (Find-MistriMultiGame '') -eq $env:MM_THERE"],
                           capture_output=True, text=True, errors="replace",
                           env=dict(__import__("os").environ, MM_ROOT=str(root), MM_FIND=str(ROOT / "scripts" / "Find-Game.ps1"), MM_THERE=str(there)))
        assert r.stdout.strip() == "True", r.stdout + r.stderr
        print("PASS: a Steam library in a folder with special letters is found, also after a library on a missing drive")
        folder = game()
        (folder / "mods").write_text("a file in the way")
        code, out = install(folder)
        assert code != 0 and "Not installed" in out and "CategoryInfo" not in out, out
        print("PASS: a folder that cannot be written gets a plain message")
        folder = game()
        good(folder, install(folder, cwd=folder, target="."))
        print("PASS: a relative game folder")
        folder = game()
        install(folder)
        manifest = folder / "mods" / "mistrimulti" / "manifest.toml"
        old = manifest.read_text(encoding="utf-8")
        import re
        manifest.write_text(re.sub(r'(?m)^version = ".*"', 'version = "99.10.0"', old), encoding="utf-8")
        code, out = install(folder)
        assert code == 0 and "already has a newer" in out and STARTS in out and "99.10.0" in manifest.read_text(encoding="utf-8"), out
        manifest.write_text(re.sub(r'(?m)^version = ".*"', 'version = "0.4.6"', old), encoding="utf-8")
        gone = manifest.parent / "gml" / "MistriMultiGone.gml"
        gone.write_text("old")
        good(folder, install(folder))
        assert manifest.read_text(encoding="utf-8") == old and not gone.exists()
        print("PASS: a newer mod stays, an older one is replaced without leftovers")
        folder = game()
        (folder / "mods" / "mistrimulti" / "gml").mkdir(parents=True)
        good(folder, install(folder))
        print("PASS: an install that was cut off halfway can be repeated")
        (package / "mistrimulti-helper.exe").unlink()
        folder = game()
        out = install(folder)
        good(folder, out)
        assert "mistrimulti-helper.exe is missing" in out[1] and "antivirus" in out[1] and "Launcher.exe is missing" not in out[1], out
        (package / "mistrimulti-helper.exe").write_bytes(b"new mistrimulti-helper.exe")
        print("PASS: a program the antivirus took away is named")
        folder = game(b"MZ someone else's file")
        code, out = install(folder)
        assert code == 0 and "Another mod uses version.dll" in out and NEXT in out and (folder / "version.dll").read_bytes() == b"MZ someone else's file"
        install(folder, "-RemoveStart")
        assert (folder / "version.dll").exists()
        print("PASS: another mod's version.dll is left alone")
        folder = game(ours)
        with open(folder / "version.dll", "rb"):
            code, out = install(folder)
        assert code == 0 and "Could not set up the automatic start" in out and NEXT in out, out
        print("PASS: a file in use gives a plain message")
        folder = game(ours)
        code, out = install(folder, "-RemoveStart")
        assert code == 0 and "no longer starts" in out and sorted(p.name for p in folder.iterdir()) == ["Maybe.toml"], out
        print("PASS: remove takes away only the start file")
        old = Path(tmp) / "old [one] caf\u00e9" / "MistriaMulti"
        old.mkdir(parents=True)
        (old / "MistriMultiLauncher.exe").write_bytes(b"old")
        steam_line(old)
        folder = game()
        out = install(folder)
        good(folder, out)
        assert "were updated too" in out[1] and all((old / n).read_bytes() == b"new " + n.encode() for n in programs), out
        assert (old / "mistrimulti-start.dll").read_bytes() == ours
        print("PASS: the folder an old Steam line starts is updated too")
        steam_line(package)
        out = install(folder)
        good(folder, out)
        assert "Launch Options" not in out[1], out
        steam_line(Path(tmp) / "gone")
        out = install(folder)
        good(folder, out)
        assert "IMPORTANT" in out[1] and not (Path(tmp) / "gone").exists(), out
        steam_line(old)
        import ctypes
        kernel = ctypes.WinDLL("kernel32")
        kernel.CreateFileW.restype = ctypes.c_void_p
        held = kernel.CreateFileW(str(old / "MistriMultiLauncher.exe"), 0x80000000, 0, None, 3, 0, None)
        out = install(folder)
        kernel.CloseHandle(ctypes.c_void_p(held))
        good(folder, out)
        assert "Could not update the old" in out[1], out
        print("PASS: an old Steam line without its folder, or a folder in use, gets a plain message")
        config.unlink()
        start.unlink()
        folder = game()
        code, out = install(folder)
        assert code == 0 and "is missing" in out and NEXT in out and not (folder / "version.dll").exists(), out
        print("PASS: a package without the start file says so")


if __name__ == "__main__":
    main(sys.argv[1])
    print("ALL PASS")
