import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import textwrap

ROOT = Path(__file__).resolve().parent.parent
FAKE_GH = r'''#!/bin/sh
echo "$*" >> "$GH_DIR/calls"
case "$1 $2" in
"release list") cat "$GH_DIR/published" ;;
"release edit") case "$*" in *--draft=false*) echo "$3" >> "$GH_DIR/published" ;; esac
    case "$*" in *" --latest") echo "$3" > "$GH_DIR/latest" ;; esac ;;
esac
'''


def publish_step():
    lines = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8").splitlines()
    at = next(i for i, line in enumerate(lines) if "name: Publish" in line)
    at = next(i for i in range(at, len(lines)) if lines[i].strip() == "run: |") + 1
    return textwrap.dedent("\n".join(line for line in lines[at:] if line.startswith(" " * 10)))


def publish(tag, published, latest):
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        (t / "bin").mkdir()
        (t / "bin/gh").write_text(FAKE_GH, newline="\n")
        (t / "bin/gh").chmod(0o755)
        (t / "published").write_text("".join(p + "\n" for p in published), newline="\n")
        (t / "latest").write_text(latest + "\n", newline="\n")
        env = dict(os.environ, GH_DIR=t.as_posix(), GITHUB_REF_NAME=tag, PATH=str(t / "bin") + os.pathsep + os.environ["PATH"])
        res = subprocess.run([shutil.which("bash"), "-e", "-c", publish_step()], env=env, cwd=t, capture_output=True, text=True)
        assert res.returncode == 0, res.stderr
        return (t / "latest").read_text().strip(), (t / "calls").read_text()


def test_latest():
    old = ["v0.4.7", "v0.4.8"]
    for tag, published, latest, want in (("v0.4.9", old, "v0.4.8", "v0.4.9"), ("v0.5.0", old + ["v0.4.9"], "v0.4.9", "v0.5.0"),
                                         ("v0.4.9", old + ["v0.5.0"], "v0.5.0", "v0.5.0"), ("v0.4.9", old + ["v0.4.27"], "v0.4.27", "v0.4.27"),
                                         ("v0.10.0", old + ["v0.9.0"], "v0.9.0", "v0.10.0"), ("v0.1.0", [], "", "v0.1.0")):
        got, calls = publish(tag, published, latest)
        assert got == want, (tag, published, got, calls)
        assert "dist/mistrimulti-start.dll" in calls, calls
    print("release: only the highest version is marked as the latest, the start file is uploaded")


def test_list():
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        names = ["MistriMulti.exe", "MistriMultiLauncher.exe", "mistrimulti-helper.exe", "mistrimulti-steam-id.exe"]
        for n in names:
            (t / n).write_bytes(n.encode())
        run = lambda: subprocess.run([shutil.which("sh"), "scripts/make-release.sh", "--bin", t.as_posix(), (t / "latest.txt").as_posix()],
                                     cwd=ROOT, capture_output=True, text=True)
        assert run().returncode != 0, "a release without the start file"
        (t / "mistrimulti-start.dll").write_bytes(b"start")
        res = run()
        assert res.returncode == 0, res.stderr
        lines = (t / "latest.txt").read_text().splitlines()
        assert lines.count(f"#start-dll {hashlib.sha256(b'start').hexdigest()} mistrimulti-start.dll") == 1, lines[:4]
        listed = [line for line in lines[1:-1] if not line.startswith("#")]
        assert not any("mistrimulti-start" in line for line in listed) and lines[-1] == f"end {len(listed)}", "older updaters must be able to read the list"
    print("release: the start file is only named in a comment line")


test_latest()
test_list()
print("PASS")
