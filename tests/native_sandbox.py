"""Native test runs on Windows: one fixed folder, ports on 127.0.0.1 only, one run at a time.

Windows Defender Firewall asks the owner about every new program path that opens a port on all addresses. So on Windows the
tests that start MistriMultiLauncher.exe, mistrimulti-helper.exe or MistriMulti.exe (test_launcher, test_updater, test_world,
test_transport, test_trust, test_packet_faults, test_event_bridge):

- set MISTRIMULTI_TEST_LOOPBACK=1 for every program they start. The helper, the launcher's discovery answer and world server,
  and the manager's scan socket then bind 127.0.0.1 only, which Windows never asks about. Off by default: a player's launch never
  sets it, and the programs bind all addresses as before;
- run those programs from one fixed folder, C:\\mmtest\\lchtest\\bin (MISTRIMULTI_TEST_ROOT replaces C:\\mmtest), the same path
  for every run, worktree and checkout, so even a program that did open a port on all addresses would be asked about once, not
  once per run. The folder is emptied for every sandbox;
- hold C:\\mmtest\\run.lock for the whole run: the folder is shared, and so are fixed ports such as 7775 and 7776. A second run
  waits; a lock left by a process that is gone is taken over.

Wine and Linux runs are unchanged: no override, a temporary folder per sandbox.
"""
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
    """The environment entries that make the Windows programs bind 127.0.0.1 only (none on Wine and Linux)."""
    return {LOOPBACK_VAR: "1"} if ON_WINDOWS else {}


def prepare():
    """Windows: the override for every program this process starts, and the run lock. Nothing elsewhere."""
    if ON_WINDOWS:
        os.environ.update(loopback())
        claim()


def _alive(pid):
    import ctypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    handle = kernel32.OpenProcess(0x1000, False, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ctypes.get_last_error() == 5                      # access denied: it exists
    code = ctypes.c_ulong()
    ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
    kernel32.CloseHandle(handle)
    return bool(ok) and code.value == 259                        # STILL_ACTIVE


def _holder(path):
    """The process holding the lock, or None when the lock is stale (its process is gone)."""
    try:
        text = path.read_text().strip()
        age = time.time() - path.stat().st_mtime
    except OSError:
        return 0                                                 # just released, or being written: look again
    if not text.isdigit():
        return None if age > 30 else 0
    pid = int(text)
    return pid if pid != os.getpid() and _alive(pid) else None     # (our own number: left by an earlier process)


def claim():
    """Wait for, then hold until this process exits, the one native test run at a time (Windows only)."""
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
    """Empties `path` (the fixed sandbox by default) and returns it. Windows only."""
    claim()
    for _ in range(100):           # a program of the last sandbox may hold a file for a moment after it exits
        shutil.rmtree(path, ignore_errors=True)
        if not path.exists():
            break
        time.sleep(0.1)
    else:
        raise RuntimeError(f"cannot empty {path}: is a program still running from it?")
    path.mkdir(parents=True)
    return path


def stage(*programs):
    """Windows: copies the programs into the fixed BIN folder (emptied first) and returns their paths there.
    Wine and Linux: returns them unchanged."""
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
