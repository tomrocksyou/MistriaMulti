"""Offline test of the bot guests (tools/botguest/botguest.py) against a real host helper on loopback.

    python tests/test_botguest.py [--helper dist/windows/mistrimulti-helper.exe] [--bots 3]

The host is the real assembly helper in `host` mode on 127.0.0.1 with a Python game on top (the event-layer reference model,
driven like MistriMultiBoot.gml), answering the bots' requests the way the mod's handlers do (wallet_tx, renown_tx, chest_open,
sleep) and serving the world download (TCP, mmauth.WorldHost) on a free port. The bots run through the real command line in a
subprocess. Checked: every bot is admitted (host mask), its frames are valid for the mod's read_peers and it moves, every
request kind is answered, the world arrives, and each bot leaves cleanly (inactive frame, helper gone, bridge removed, slot
expired on the host).
"""
import argparse
import collections
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

from event_model import EventLayer, Runtime, Struct  # noqa: E402
import mmauth  # noqa: E402

ON_WINDOWS = os.name == "nt"
ROOM = "a1b2c3d4"
WORLD = b"fake save " * 5000


def free_port(kind=socket.SOCK_DGRAM):
    with socket.socket(socket.AF_INET, kind) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def pid_alive(pid):
    if ON_WINDOWS:
        import ctypes
        k = ctypes.windll.kernel32
        handle = k.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        code = ctypes.c_ulong()
        k.GetExitCodeProcess(handle, ctypes.byref(code))
        k.CloseHandle(handle)
        return code.value == 259     # STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


class HostGame(threading.Thread):
    """The host's game: the reference event layer plus request handlers shaped like the mod's."""

    def __init__(self, bridge):
        super().__init__(daemon=True)
        self.bridge = bridge
        self.done = threading.Event()
        self.lock = threading.Lock()
        self.epoch = uuid.uuid4().hex
        self.uid = "local:" + uuid.uuid4().hex
        self.runtime = Runtime(0, self.epoch)
        t0 = time.monotonic()
        self.layer = EventLayer(self.runtime, lambda: int((time.monotonic() - t0) * 1e6) + 1)
        self.layer.mistrimulti_events_initialize()
        self.requests = collections.defaultdict(collections.Counter)   # slot -> kind -> count
        self.frames = collections.defaultdict(list)                       # slot -> frames seen (deduplicated)
        self.invalid = collections.Counter()
        self.joined, self.left = set(), set()
        self.ever_mask = 0
        self.votes = {}
        L = self.layer
        L.mistrimulti_event_register("wallet_tx", Struct(on_request=self.wallet))
        L.mistrimulti_event_register("renown_tx", Struct(on_request=self.renown))
        L.mistrimulti_event_register("chest_open", Struct(on_request=self.chest_open))
        L.mistrimulti_event_register("sleep", Struct(on_request=self.sleep))
        L.mistrimulti_event_register("look", Struct(on_peer=self.on_peer))
        self.frame = {"v": 2, "id": 0, "epoch": self.epoch, "uid": self.uid, "active": True,
                      "world": self.uid.replace(":", "_") + "_123456", "room": "farm:undefined", "x": 600.0, "y": 500.0,
                      "z": 0, "c": 3, "ba": 0, "att": -1, "ma": -1, "name": "TestHost"}
        self.heartbeat, self.heartbeat_at = None, 0.0

    # Handlers (MistriMultiWallet/Renown/Containers/Clock.gml return the same shapes).
    def wallet(self, sender, data, ctx):
        self.requests[sender]["wallet_tx"] += 1
        return {"ok": data == {"d": 0}, "g": 1234, "s": 0}

    def renown(self, sender, data, ctx):
        self.requests[sender]["renown_tx"] += 1
        return {"ok": data == {"d": 0}, "p": 77}

    def chest_open(self, sender, data, ctx):
        self.requests[sender]["chest_open"] += 1
        if data.get("k") != "chest:1":
            return {"ok": False, "k": data.get("k")}
        self.layer.mistrimulti_event_emit("chest_snap", {"k": "chest:1", "n": 30, "s": [[0, -1, 0]], "v": 1, "e": True}, sender)
        return {"ok": True, "k": "chest:1", "v": 1}

    def sleep(self, sender, data, ctx):
        self.requests[sender]["sleep"] += 1
        self.votes[sender] = data.get("s")
        return {"d": 5, "n": sum(1 for v in self.votes.values() if v != "awake"), "m": 1 + len(self.votes), "a": 4}

    def on_peer(self, slot, joined, stream):
        (self.joined if joined else self.left).add(slot)
        if joined:
            # What the mod sends a guest that just arrived: the clock, the vote and a chest slice (targeted).
            self.layer.mistrimulti_event_emit("clock", {"d": 5, "t": 30000, "r": 1, "m": 1200}, slot)
            self.layer.mistrimulti_event_emit("sleep_vote", {"d": 5, "n": 0, "m": 2, "a": 4}, slot)
            self.layer.mistrimulti_event_emit("chest_snap", {"k": "chest:1", "n": 30, "s": [], "v": 1, "e": True}, slot)

    def valid_for_mod(self, p):
        """mistrimulti_read_peers' checks for an active frame."""
        if p.get("active") is not True:
            return True
        return isinstance(p.get("room"), str) and isinstance(p.get("x"), (int, float)) and isinstance(p.get("y"), (int, float)) \
            and isinstance(p.get("c"), int) and 0 <= p["c"] < 4 and isinstance(p.get("ba"), int) and p["ba"] >= 0 \
            and abs(p["x"]) <= 100000 and abs(p["y"]) <= 100000 and isinstance(p.get("epoch"), str)

    def run(self):
        last, parsed = None, {}
        while not self.done.wait(0.05):
            with self.lock:
                r = self.runtime
                r.ticks += 3
                if r.ticks % 60 == 3:
                    st = read_json(self.bridge / "status.json")
                    if isinstance(st, dict) and st.get("running"):
                        if st.get("heartbeat") != self.heartbeat:
                            self.heartbeat, self.heartbeat_at = st.get("heartbeat"), time.monotonic()
                        r.mask = st.get("mask", 0) if time.monotonic() - self.heartbeat_at < 3 else 0
                        self.ever_mask |= r.mask
                for i in range(1, 8):
                    if not r.mask & (1 << i):
                        continue
                    path = self.bridge / f"rx_{i}.json"
                    try:
                        stamp = path.stat().st_mtime_ns
                    except OSError:
                        continue
                    if parsed.get(i, (None,))[0] != stamp:
                        p = read_json(path)
                        if not isinstance(p, dict):
                            continue
                        parsed[i] = (stamp, p)
                        if p.get("v") == 2 and p.get("id") == i:
                            seen = {k: p.get(k) for k in ("active", "room", "x", "y", "c", "ba", "world", "name")}
                            if not self.frames[i] or self.frames[i][-1] != seen:
                                self.frames[i].append(seen)
                            if not self.valid_for_mod(p):
                                self.invalid[i] += 1
                    p = parsed[i][1]
                    if p.get("v") != 2 or p.get("id") != i or not self.valid_for_mod(p):
                        continue       # the mod skips such a frame entirely, events included
                    r.peers[i] = p
                    self.layer.mistrimulti_events_receive(i, p)
                self.layer.mistrimulti_events_tick()
                text = self.layer.mistrimulti_events_encode(dict(self.frame))
                framed = ("1\n" if self.layer.mistrimulti_events_reliable() else "0\n") + text
                if framed != last:
                    try:
                        (self.bridge / "tx.tmp").write_bytes(framed.encode())
                        os.replace(self.bridge / "tx.tmp", self.bridge / "tx.frame")
                        last = framed
                    except OSError:
                        pass


class WorldServer(threading.Thread):
    """The host launcher's world server (TCP), keyed by the host helper's world_<slot>.key files."""

    def __init__(self, bridge):
        super().__init__(daemon=True)
        self.bridge = bridge
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.sock.settimeout(0.5)
        self.port = self.sock.getsockname()[1]
        self.served = []
        self.done = threading.Event()

    def key_for(self, slot):
        try:
            key = (self.bridge / f"world_{slot}.key").read_bytes()
        except OSError:
            return None
        return key if len(key) == 32 and any(key) else None

    def run(self):
        while not self.done.is_set():
            try:
                conn, _ = self.sock.accept()
            except OSError:
                continue
            with conn:
                conn.settimeout(5)
                try:
                    host = mmauth.WorldHost(conn, self.key_for)
                    if host.handshake():
                        host.reply(mmauth.world_header(0, WORLD, name=b"game-123456-autosave.sav"))
                        conn.sendall(WORLD)
                        self.served.append(host.slot)
                    else:
                        host.refuse()
                except OSError:
                    pass
        self.sock.close()


def wait(check, seconds, what):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return
        time.sleep(0.1)
    raise AssertionError(f"timed out: {what}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--helper", type=Path, default=ROOT / "dist" / "windows" / "mistrimulti-helper.exe")
    parser.add_argument("--bots", type=int, default=3)
    parser.add_argument("--seconds", type=float, default=25)
    args = parser.parse_args()
    assert 1 <= args.bots <= 7
    helper = args.helper.resolve()
    tmp = tempfile.TemporaryDirectory(prefix="mm-bottest-")
    root = Path(tmp.name)
    bridge = root / "host_bridge"
    bridge.mkdir()
    (bridge / "auth.cfg").write_text(f"key={root / 'host.key'}\nkeys={root / 'trust_keys.txt'}\n")
    port = free_port()
    kwargs = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if ON_WINDOWS:
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    host_helper = subprocess.Popen([str(helper), "host", str(port), "0", ROOM, str(bridge)], **kwargs)
    game = HostGame(bridge)
    world = WorldServer(bridge)
    game.start()
    world.start()
    bots = None
    lines = []
    results = []
    try:
        command = [sys.executable, str(ROOT / "tools" / "botguest" / "botguest.py"), "--host", "127.0.0.1",
                   "--port", str(port), "--room", ROOM, "--count", str(args.bots), "--name", "TestBot",
                   "--seconds", str(args.seconds), "--world-port", str(world.port), "--helper", str(helper),
                   "--keys-dir", str(root / "keys"), "--request-every", "2", "--status-every", "5"]
        bots = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        reader = threading.Thread(target=lambda: [lines.append(line.rstrip()) or print("  bot|", line.rstrip(), flush=True)
                                                  for line in bots.stdout], daemon=True)
        reader.start()
        want = sum(1 << s for s in range(8 - args.bots, 8))     # slots 7, 6, ... are tried first
        wait(lambda: game.runtime.mask & want == want, 30, f"the host sees {args.bots} bots")
        results.append(f"host helper admitted {args.bots} bots (mask {game.runtime.mask:08b})")
        slots = [s for s in range(1, 8) if want & (1 << s)]
        wait(lambda: all(len({(f['x'], f['y']) for f in game.frames[s] if f['active']}) >= 5
                         and {f['ba'] for f in game.frames[s] if f['active']} >= {0, 2} for s in slots), 20,
             "every bot walks and pauses")
        assert not game.invalid, f"frames the mod would skip: {dict(game.invalid)}"
        for s in slots:
            active = [f for f in game.frames[s] if f["active"]]
            assert all(f["room"] == "farm:undefined" and f["world"] == game.frame["world"] for f in active), active[:3]
            assert {f["ba"] for f in active} >= {0, 2}, {f["ba"] for f in active}
        results.append("every bot is active in the host's room and world, walks (positions, facing, walk/idle) "
                       "with frames that pass the mod's read_peers checks")
        kinds = {"wallet_tx", "renown_tx", "chest_open", "sleep"}
        wait(lambda: all(kinds <= set(game.requests[s]) for s in slots), 20, "every request kind from every bot")
        wait(lambda: len(set(world.served)) == args.bots, 20, "every bot downloaded the world")
        results.append(f"host answered requests {{slot: kinds}} = { {s: dict(game.requests[s]) for s in slots} }; "
                       f"world served to slots {sorted(set(world.served))}")
        assert game.joined >= set(slots), game.joined
        code = bots.wait(timeout=args.seconds + 60)
        reader.join(timeout=5)
        text = "\n".join(lines)
        assert code == 0, f"bot exit code {code}"
        for i in range(1, args.bots + 1):
            assert re.search(rf"\[TestBot{i} s\d\] reply wallet_tx in \d+ ms: .*\"g\":1234", text), f"bot {i} wallet reply"
            assert re.search(rf"\[TestBot{i} s\d\] reply chest_open in \d+ ms: .*\"ok\":true", text), f"bot {i} chest reply"
            assert re.search(rf"\[TestBot{i} s\d\] world downloaded .* {len(WORLD)} B sha256 ok", text), f"bot {i} world"
        assert "ERROR" not in text, [line for line in lines if "ERROR" in line]
        summaries = [line for line in lines if "unanswered" in line]
        assert len(summaries) == args.bots and all("unanswered 0" in line for line in summaries), summaries
        results.append("every bot logged its replies (wallet, renown, chest, sleep) with none unanswered and no errors")
        # Leaving: the last frame each bot sent was inactive and without a world; helpers gone; bridges removed.
        for s in slots:
            last = game.frames[s][-1]
            assert last["active"] is False and last["world"] == "", last
        pids = [int(p) for m in re.findall(r"helper pids \[([\d, ]+)\]", text) for p in m.split(",")]
        assert len(pids) >= args.bots and not any(pid_alive(pid) for pid in pids), pids
        bridges = re.findall(r"bridge (\S+), uid", text)
        assert len(bridges) == args.bots and not any(Path(b).exists() for b in bridges), bridges
        wait(lambda: game.runtime.mask & want == 0, 20, "the host expires the bots' slots")
        assert game.left >= set(slots), game.left
        results.append("each bot left like a quitting guest: inactive frame first, helper stopped, bridge folder removed; "
                       "the host saw every slot leave")
    finally:
        if bots is not None and bots.poll() is None:
            bots.kill()          # a failed run: the job object ends its helpers; remove what it could not clean up
            time.sleep(1)
            for path in re.findall(r"bridge (\S+), uid", "\n".join(lines)):
                shutil.rmtree(path, ignore_errors=True)
        game.done.set()
        world.done.set()
        (bridge / "stop.flag").write_text("stop")
        try:
            host_helper.wait(timeout=10)
        except subprocess.TimeoutExpired:
            host_helper.kill()
        game.join(timeout=2)
        world.join(timeout=2)
        tmp.cleanup()
    for line in results:
        print("PASS:", line)


if __name__ == "__main__":
    main()
