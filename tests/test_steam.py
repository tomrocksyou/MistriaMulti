"""The Steam program: its lines when a connection ends, and invites. test_steam.py mistrimulti-steam-id.exe fakesteamapi.dll"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

GOODBYE = "4 1000 "
CASES = [
    ("a guest leaves", "host", "1 0 3 0 " + GOODBYE, "Anna left."),
    ("a guest leaves while joining", "host", "1 0 " + GOODBYE, "Anna left."),
    ("a guest is lost", "host", "1 0 3 0 5 4001 ", "Anna: the connection ended (Steam code 4001)"),
    ("the host stops", "join", "1 0 3 0 " + GOODBYE, "Anna stopped hosting."),
    ("the host refuses", "join", "1 0 " + GOODBYE, "The host turned you away: be friends on Steam, or wait for a free place."),
    ("the host is lost", "join", "1 0 3 0 4 4001 ", "Anna: the connection ended (Steam code 4001)"),
]


def last_line(program, library, folder, mode, events):
    log = Path(folder) / "steam.log"
    log.unlink(missing_ok=True)
    env = dict(os.environ, FAKE_STEAM=events)
    run = subprocess.Popen([program, mode, library, "5", "q", str(log), str(os.getpid())], env=env, creationflags=0x08000000)
    try:
        time.sleep(1.5)
        if run.poll() == 3:
            return None
        assert run.poll() is None, f"the Steam program stopped with code {run.poll()}"
    finally:
        run.kill()
        run.wait()
    return re.sub(r"^\[[\d:]+\] ", "", log.read_text(encoding="utf-8").splitlines()[-1])


FRIENDS = 76561190000000011


def code(steam):
    """friend_code in steam/lobby.inc"""
    m = 2**64 - 1
    x = steam ^ 0x4D69737472694D75
    x = (x ^ x >> 30) * 0xBF58476D1CE4E5B9 & m
    x = (x ^ x >> 27) * 0x94D049BB133111EB & m
    x ^= x >> 31
    return f"{x >> 32:08x}{x & 0xFFFFFFFF:08x}"


def wait_file(path, seconds=5):
    end = time.time() + seconds
    while time.time() < end:
        if path.exists():
            text = path.read_text(encoding="utf-8")
            path.unlink()
            return json.loads(text)
        time.sleep(.02)
    return None


def start(program, args, **env):
    return subprocess.Popen([program, *args], env=dict(os.environ, **env), creationflags=0x08000000, stdout=subprocess.PIPE)


def host_invites(program, library, folder):
    folder = Path(folder) / "mod data"
    menu = folder / "menu"
    menu.mkdir(parents=True)
    (menu / "invite.txt").write_text(str(FRIENDS))
    run = start(program, ["host", library, "5", "q", str(folder / "steam.log"), str(os.getpid())], FAKE_STEAM="513 0 ")

    def ask(text):
        (menu / "ask.tmp").write_text(text)
        os.replace(menu / "ask.tmp", menu / "invite.txt")
        end = time.time() + 5
        while (menu / "invite.txt").exists() and time.time() < end:
            time.sleep(.02)
        assert not (menu / "invite.txt").exists(), "a request was not picked up"
    try:
        time.sleep(1)
        if run.poll() == 3:
            return "skipped"
        ask("0")
        friends = wait_file(menu / "friends.json")
        assert friends == {"v": 1, "friends": [{"id": str(FRIENDS + 2), "s": 2, "name": "Cleo"}, {"id": str(FRIENDS + 1), "s": 1, "name": "Bo_b é_"},
                                               {"id": str(FRIENDS), "s": 0, "name": "Anna"}]}, friends
        ask(str(FRIENDS + 1))
        ask("rubbish")
        assert wait_file(menu / "friends.json") is not None
    finally:
        run.kill()
        out = run.communicate()[0]
    assert out.count(b"invite\n") == 1, "an old request was used, or an invite was lost"
    assert "Invited Bo_b é_." in (folder / "steam.log").read_text(encoding="utf-8")


def friend_accepts(program, library, folder):
    answer = Path(folder) / "invited.json"
    nobody = {"v": 1, "id": "0", "flags": 0, "name": ""}
    cleo = {"v": 1, "id": str(FRIENDS + 2), "flags": 0, "name": "Cleo"}
    for name, lobby, events, who, password, wanted in (
            ("the game was started by an invite", "77", "505 155 ", code(FRIENDS + 2), "0", cleo),
            ("an invite while the game runs", "0", "333 77 505 155 ", code(FRIENDS + 2), "1", dict(cleo, flags=2)),
            ("the host has stopped", "0", "333 77 505 154 ", code(FRIENDS + 2), "0", nobody),
            ("a game of a stranger", "77", "505 155 ", code(5), "0", nobody),
            ("a lobby of another kind", "77", "505 155 ", "", "", nobody),
            ("news about another lobby", "0", "505 155 ", code(FRIENDS + 2), "0", None)):
        run = start(program, ["wait", library, lobby, str(answer), str(os.getpid())], FAKE_STEAM=events, FAKE_WHO=who, FAKE_PASSWORD=password)
        try:
            got = wait_file(answer, 5 if wanted else 1.5)
            assert got == wanted, (name, got)
            assert run.poll() is None, f"{name}: the program ended"
        finally:
            run.kill()
            run.communicate()
    game = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1)"])
    run = start(program, ["wait", library, "0", str(answer), str(game.pid)], FAKE_STEAM="")
    assert run.wait(8) == 0 and game.poll() is not None, "the program did not end with the game"
    run.communicate()


def main():
    program, library = (str(Path(a).resolve()) for a in sys.argv[1:3])
    bad = 0
    with tempfile.TemporaryDirectory() as folder:
        for name, mode, events, wanted in CASES:
            got = last_line(program, library, folder, mode, events)
            if got is None:
                print(f"skipped: {name} (another copy uses the port)")
                continue
            print("ok  " if got == wanted else "FAIL", name, "" if got == wanted else f"- got: {got}")
            bad += got != wanted
        for check in (host_invites, friend_accepts):
            try:
                print(check(program, library, folder) or "ok  ", check.__name__)
            except AssertionError as e:
                print("FAIL", check.__name__, "-", e)
                bad += 1
    raise SystemExit(1 if bad else 0)


if __name__ == "__main__":
    main()
