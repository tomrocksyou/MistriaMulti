import atexit
import os
from pathlib import Path
import shutil
import time

ON_WINDOWS = os.name == "nt"
LOOPBACK_VAR = "MISTRIMULTI_TEST_LOOPBACK"
ROOT = Path(os.environ.get("MISTRIMULTI_TEST_ROOT") or r"C:\mmtest")
SANDBOX = ROOT / "lchtest"
BIN = SANDBOX / "bin"
_held = None


def loopback():
    return {LOOPBACK_VAR: "1"} if ON_WINDOWS else {}


def prepare():
    if ON_WINDOWS:
        os.environ.update(loopback())
        claim()


def _alive(pid):
    import ctypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    handle = kernel32.OpenProcess(0x1000, False, pid)
    if not handle:
        return ctypes.get_last_error() == 5
    code = ctypes.c_ulong()
    ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
    kernel32.CloseHandle(handle)
    return bool(ok) and code.value == 259


def _holder(path):
    try:
        text = path.read_text().strip()
        age = time.time() - path.stat().st_mtime
    except OSError:
        return 0
    if not text.isdigit():
        return None if age > 30 else 0
    pid = int(text)
    return pid if pid != os.getpid() and _alive(pid) else None


def claim():
    global _held
    if not ON_WINDOWS or _held is not None:
        return
    ROOT.mkdir(parents=True, exist_ok=True)
    path = ROOT / "run.lock"
    said = False
    while True:
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            holder = _holder(path)
            if holder is None:
                try:
                    path.unlink()
                except OSError:
                    pass
                continue
            if holder and not said:
                print(f"waiting for the native test run of process {holder} ({path})", flush=True)
                said = True
            time.sleep(2)
            continue
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        break
    _held = path
    atexit.register(_release)


def _release():
    try:
        if _held.read_text().strip() == str(os.getpid()):
            _held.unlink()
    except OSError:
        pass


def fresh(path=SANDBOX):
    claim()
    for _ in range(100):
        shutil.rmtree(path, ignore_errors=True)
        if not path.exists():
            break
        time.sleep(0.1)
    else:
        raise RuntimeError(f"cannot empty {path}: is a program still running from it?")
    path.mkdir(parents=True)
    return path


def stage(*programs):
    programs = [Path(p).resolve() for p in programs]
    if not ON_WINDOWS:
        return programs
    prepare()
    fresh()
    BIN.mkdir()
    staged = []
    for program in programs:
        target = BIN / program.name
        shutil.copy(program, target)
        staged.append(target)
    return staged
