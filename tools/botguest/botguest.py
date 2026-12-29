"""Headless bot guests for load-testing a hosted MistriaMulti world (TESTING ONLY).

    python tools/botguest/botguest.py --host 192.168.68.114 --count 3 --seconds 120
    python tools/botguest/botguest.py --host 127.0.0.1 --count 1 --seconds 60 --name Bot
"""
import argparse
import atexit
import collections
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))

from event_model import EventLayer, Runtime, Struct
import mmauth

ON_WINDOWS = os.name == "nt"
DEFAULT_HELPER = ROOT / "dist" / "windows" / ("mistrimulti-helper.exe" if ON_WINDOWS else "mistrimulti-helper-linux")
DEFAULT_KEYS = ROOT / "build" / "botguest" / "keys"
DEFAULT_ROOM = "4d495354"
MAX_GUESTS = 7
REJECTS = {1: "wrong or missing password / authentication failed", 2: "this install is banned by the host",
           3: "slot busy: another install holds it, or this bot's key is still live on another slot (wait 10 s)", 4: "the host cannot store another identity (key store full)",
           5: "rate limited", 6: "the host needs a password and none was sent"}
WALK_BA, IDLE_BA = 2, 0
FACING = {"east": 0, "north": 1, "west": 2, "south": 3}

PRINT_LOCK = threading.Lock()


def say(text):
    with PRINT_LOCK:
        print(text, flush=True)


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def free_udp_port():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("0.0.0.0", 0))
        return sock.getsockname()[1]


# Process hygiene

class KillOnClose:

    def __init__(self):
        self.job = None
        if not ON_WINDOWS:
            return
        try:
            import ctypes
            from ctypes import wintypes

            class Basic(ctypes.Structure):
                _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                            ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                            ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                            ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                            ("SchedulingClass", wintypes.DWORD)]

            class Extended(ctypes.Structure):
                _fields_ = [("Basic", Basic), ("Io", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t),
                            ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                            ("PeakJobMemoryUsed", ctypes.c_size_t)]

            k = ctypes.windll.kernel32
            k.CreateJobObjectW.restype = wintypes.HANDLE
            job = k.CreateJobObjectW(None, None)
            info = Extended()
            info.Basic.LimitFlags = 0x2000
            if job and k.SetInformationJobObject(wintypes.HANDLE(job), 9, ctypes.byref(info), ctypes.sizeof(info)):
                self.job = job
                self.k = k
                self.wintypes = wintypes
        except Exception:
            self.job = None

    def add(self, process):
        if self.job is not None:
            try:
                self.k.AssignProcessToJobObject(self.wintypes.HANDLE(self.job), self.wintypes.HANDLE(int(process._handle)))
            except Exception:
                pass


JOB = KillOnClose()


# The event layer with counters

class CountingLayer(EventLayer):

    def __init__(self, runtime, timer, log, on_item):
        super().__init__(runtime, timer, log)
        self.on_item = on_item

    def _ev_deliver(self, sender, q, rx):
        ok = super()._ev_deliver(sender, q, rx)
        if ok:
            self.on_item(sender, q)
        return ok


class SlotPool:

    def __init__(self, preferred=None):
        self.lock = threading.Lock()
        self.order = list(preferred) if preferred else list(range(MAX_GUESTS, 0, -1))
        self.taken = set()
        self.busy = set()

    def take(self):
        with self.lock:
            for slot in self.order:
                if slot not in self.taken and slot not in self.busy:
                    self.taken.add(slot)
                    return slot
            return None

    def release(self, slot, busy=False):
        with self.lock:
            self.taken.discard(slot)
            if busy:
                self.busy.add(slot)


# One bot

class Bot(threading.Thread):
    def __init__(self, index, options, pool):
        super().__init__(name=f"bot{index}", daemon=True)
        self.index, self.o, self.pool = index, options, pool
        self.label = f"{options.name}{index}"
        self.stop_event = threading.Event()
        self.lock = threading.Lock()
        self.slot = None
        self.process = None
        self.bridge = None
        self.state = "starting"
        self.last_error = "-"
        self.reject = 0
        self.started_at = time.monotonic()
        self.connected_at = None
        self.counts = collections.Counter()
        self.replies = collections.Counter()
        self.sent = collections.Counter()
        self.pending = {}
        self.latencies = []
        self.chests = []
        self.day = None
        self.vote = None
        self.sleep_state = None
        self.world = None
        self.positions = 0
        self.log_file = None
        self.helper_pids = []
        key_dir = Path(options.keys_dir)
        key_dir.mkdir(parents=True, exist_ok=True)
        self.key_path = key_dir / f"{self.label}.key"
        uid_path = key_dir / f"{self.label}.uid"
        if uid_path.exists():
            self.uid = uid_path.read_text().strip()
        else:
            self.uid = "local:" + uuid.uuid4().hex
            uid_path.write_text(self.uid)

    def log(self, text):
        line = f"{time.strftime('%H:%M:%S')} [{self.label} s{self.slot}] {text}"
        if self.log_file is not None:
            try:
                self.log_file.write(line + "\n")
                self.log_file.flush()
            except OSError:
                pass
        return line

    def note(self, text):
        say(self.log(text))

    def error(self, text):
        self.last_error = text
        self.note("ERROR " + text)

    def start_helper(self):
        port = free_udp_port()
        args = [str(self.o.helper), "join", str(port), str(self.slot), self.o.room, str(self.bridge),
                self.o.host, str(self.o.port)]
        kwargs = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "stdin": subprocess.DEVNULL}
        if ON_WINDOWS:
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        for name in ("status.json", "auth_0.json", "rx_0.json", "stop.flag", "world_0.key"):
            (self.bridge / name).unlink(missing_ok=True)
        self.process = subprocess.Popen(args, **kwargs)
        JOB.add(self.process)
        self.helper_pids.append(self.process.pid)
        self.note(f"helper pid {self.process.pid} join slot {self.slot} local UDP {port} -> {self.o.host}:{self.o.port}")

    def stop_helper(self):
        process, self.process = self.process, None
        if process is None:
            return
        try:
            (self.bridge / "stop.flag").write_text("stop")
        except OSError:
            pass
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)

    def reset_game(self):
        self.epoch = uuid.uuid4().hex
        self.runtime = Runtime(self.slot, self.epoch)
        t0 = time.monotonic()
        self.layer = CountingLayer(self.runtime, lambda: int((time.monotonic() - t0) * 1e6) + 1,
                                   lambda key, text: self.error(f"event layer: {text}"), self.on_item)
        self.layer.mistrimulti_events_initialize()
        reply = Struct(on_reply=self.on_reply)
        for kind in ("wallet_tx", "renown_tx", "chest_open", "sleep"):
            self.layer.mistrimulti_event_register(kind, reply)
        self.layer.mistrimulti_event_register("chest_snap", Struct(on_event=self.on_chest))
        self.layer.mistrimulti_event_register("chest_state", Struct(on_event=self.on_chest))
        self.layer.mistrimulti_event_register("clock", Struct(on_event=self.on_clock))
        self.layer.mistrimulti_event_register("sleep_vote", Struct(on_event=self.on_vote))
        self.heartbeat, self.heartbeat_at = None, 0.0
        self.parsed = {}
        self.last_frame = None
        self.status = {}
        self.host = None
        self.anchor = None
        self.walk_t0 = time.monotonic()

    def on_item(self, sender, q):
        t, ts = q.get("t"), q.get("ts")
        if (isinstance(t, (int, float)) and t != self.slot) or (isinstance(ts, str) and ts != self.runtime.ev.stream):
            return
        kind = q.get("k")
        self.counts[kind] += 1
        if self.log_file is not None:
            self.log(f"event from {sender}: {kind} seq {q.get('s')} {len(json.dumps(q.get('d'), separators=(',', ':')))} B")

    def on_chest(self, sender, data, ctx):
        if isinstance(data, dict) and isinstance(data.get("k"), str) and data["k"] not in self.chests and len(self.chests) < 64:
            self.chests.append(data["k"])

    def on_clock(self, sender, data, ctx):
        if isinstance(data, dict) and isinstance(data.get("d"), int):
            self.day = data["d"]

    def on_vote(self, sender, data, ctx):
        if isinstance(data, dict):
            self.vote = data
            if isinstance(data.get("d"), int):
                self.day = data["d"]

    def on_reply(self, sender, result, ctx):
        rid = ctx["id"]
        kind, at = self.pending.pop(rid, (ctx["kind"], None))
        if ctx.get("lost"):
            self.replies["lost"] += 1
            self.note(f"reply {kind} {rid}: LOST (the host restarted before answering)")
            return
        if ctx.get("expired"):
            self.replies["expired"] += 1
            self.note(f"reply {kind} {rid}: applied earlier, result no longer kept")
            return
        self.replies[kind] += 1
        ms = (time.monotonic() - at) * 1000 if at is not None else -1
        if at is not None:
            self.latencies.append(ms)
        if kind == "sleep" and isinstance(result, dict):
            self.vote = result
        if not (isinstance(result, dict) and result.get("ok", True) is not False):
            self.last_error = f"{kind} refused: {json.dumps(result)[:80]}"
        self.note(f"reply {kind} in {ms:.0f} ms: {json.dumps(result, separators=(',', ':'))[:160]}")

    def request(self, kind, data):
        rid = self.layer.mistrimulti_event_request(kind, data)
        if rid is None:
            return False
        self.sent[kind] += 1
        self.pending[rid] = (kind, time.monotonic())
        return True

    def read_status(self):
        status = read_json(self.bridge / "status.json")
        r = self.runtime
        if isinstance(status, dict) and status.get("running") is True:
            self.status = status
            if status.get("heartbeat") != self.heartbeat:
                self.heartbeat, self.heartbeat_at = status.get("heartbeat"), time.monotonic()
            r.mask = int(status.get("mask", 0)) if time.monotonic() - self.heartbeat_at < 3 else 0
        else:
            r.mask = 0

    def read_peers(self):
        r = self.runtime
        for i in range(8):
            if i == self.slot or not r.mask & (1 << i):
                continue
            path = self.bridge / f"rx_{i}.json"
            try:
                stamp = path.stat().st_mtime_ns
            except OSError:
                continue
            cached = self.parsed.get(i)
            if cached is None or cached[0] != stamp:
                frame = read_json(path)
                if not isinstance(frame, dict):
                    continue
                cached = (stamp, frame)
                self.parsed[i] = cached
            frame = cached[1]
            if frame.get("v") != 2 or frame.get("id") != i:
                continue
            r.peers[i] = frame
            if i == 0:
                self.host = frame
            self.layer.mistrimulti_events_receive(i, frame)

    def where(self):
        host = self.host or {}
        room = self.o.room_key or (host.get("room") if host.get("active") and isinstance(host.get("room"), str) else None) \
            or "farm:undefined"
        if self.anchor is None or self.anchor[0] != room:
            if self.o.anchor is not None:
                ax, ay = self.o.anchor
            elif host.get("room") == room and isinstance(host.get("x"), (int, float)) and isinstance(host.get("y"), (int, float)):
                ax, ay = host["x"], host["y"]
            else:
                ax, ay = 800.0, 600.0
            self.anchor = (room, ax + 24 + 28 * (self.index - 1), ay + 8)
            self.walk_t0 = time.monotonic()
        _, ax, ay = self.anchor
        side, speed, pause = self.o.loop, self.o.speed, 1.0
        leg = side / speed
        t = (time.monotonic() - self.walk_t0) % (4 * (leg + pause))
        legs = [(1, 0, "east"), (0, 1, "south"), (-1, 0, "west"), (0, -1, "north")]
        x, y = ax, ay
        for dx, dy, facing in legs:
            if t < leg:
                return room, x + dx * speed * t, y + dy * speed * t, FACING[facing], WALK_BA
            x, y = x + dx * side, y + dy * side
            if t < leg + pause:
                return room, x, y, FACING[facing], IDLE_BA
            t -= leg + pause
        return room, ax, ay, FACING["south"], IDLE_BA

    def frame(self, leaving):
        host_world = self.host.get("world") if isinstance(self.host, dict) else None
        if leaving or not isinstance(host_world, str) or host_world == "":
            return {"v": 2, "epoch": self.epoch, "id": self.slot, "uid": self.uid, "active": False,
                    "world": "" if leaving else (host_world or "")}, False
        room, x, y, c, ba = self.where()
        return {"v": 2, "epoch": self.epoch, "id": self.slot, "uid": self.uid, "active": True, "world": host_world,
                "room": room, "x": round(x, 1), "y": round(y, 1), "z": 0, "c": c, "ba": ba, "att": -1, "ma": -1,
                "name": self.label}, True

    def write_frame(self, frame, in_world):
        if in_world:
            text = self.layer.mistrimulti_events_encode(frame)
            reliable = self.layer.mistrimulti_events_reliable()
        else:
            text = json.dumps(frame, separators=(",", ":"))
            reliable = False
        framed = ("1\n" if reliable else "0\n") + text
        if framed == self.last_frame:
            return
        try:
            temp = self.bridge / "tx.tmp"
            temp.write_bytes(framed.encode("utf-8"))
            os.replace(temp, self.bridge / "tx.frame")
            self.last_frame = framed
            if in_world:
                self.positions += 1
        except OSError:
            pass

    def tick(self, leaving=False):
        r = self.runtime
        r.ticks += 3
        if r.ticks % 60 == 3:
            self.read_status()
        try:
            self.read_peers()
        except (OSError, ValueError) as error:
            self.last_error = f"bridge read: {error}"
        frame, in_world = self.frame(leaving)
        if in_world:
            self.layer.mistrimulti_events_tick()
        self.write_frame(frame, in_world)

    def host_ready(self):
        return bool(self.runtime.mask & 1) and self.layer._ev_stream_of(0) != "" \
            and self.runtime.ev.host_stream == self.layer._ev_stream_of(0)

    def make_requests(self, now):
        if not self.host_ready():
            return
        if self.o.sleep and self.day is not None:
            vote = self.vote if isinstance(self.vote, dict) and self.vote.get("d") == self.day else None
            want = "bed" if vote is not None and isinstance(vote.get("n"), int) and vote["n"] >= 1 else "awake"
            if self.sleep_state != (self.day, want) and self.request("sleep", {"d": self.day, "s": want}):
                self.sleep_state = (self.day, want)
        if self.o.no_requests or now < self.next_request:
            return
        self.next_request = now + self.o.request_every
        choices = [("wallet_tx", {"d": 0}), ("renown_tx", {"d": 0})]
        if self.chests:
            choices.append(("chest_open", {"k": self.chests[self.request_n % len(self.chests)]}))
        kind, data = choices[self.request_n % len(choices)]
        self.request_n += 1
        if not self.request(kind, data):
            self.last_error = f"{kind}: the event layer refused the request (queue full or host stream unknown)"

    def download_world(self):
        try:
            deadline = time.monotonic() + 10
            key = b""
            while time.monotonic() < deadline and not self.stop_event.is_set():
                try:
                    key = (self.bridge / f"world_{self.slot}.key").read_bytes()
                except OSError:
                    key = b""
                if len(key) == 32 and any(key):
                    break
                time.sleep(0.2)
            if len(key) != 32 or not any(key):
                self.error("world download: no world key from the helper")
                return
            started = time.monotonic()
            header, body, ok = mmauth.world_download((self.o.host, self.o.world_port), key, self.slot, timeout=30)
            if header is None:
                self.error("world download: the host refused or hung up (menu code 47)")
                return
            status = header[5]
            name = header[48:112].rstrip(b"\0").decode("ascii", "replace")
            if not ok:
                self.error("world download: the reply's tag is wrong")
            elif status != 0:
                self.error(f"world download: host status {status} ({ {1: 'no world yet', 2: 'cannot send', 3: 'refused', 4: 'world not saved'}.get(status, '?') })")
            else:
                good = hashlib.sha256(body).digest() == header[12:44]
                self.world = f"{name} {len(body)} B sha256 {'ok' if good else 'MISMATCH'}"
                self.note(f"world downloaded in {time.monotonic() - started:.1f} s: {self.world} (discarded)")
                if not good:
                    self.last_error = "world download: checksum mismatch"
        except OSError as error:
            self.error(f"world download: {error}")

    def join_host(self):
        while not self.stop_event.is_set():
            self.slot = self.pool.take()
            if self.slot is None:
                self.error("no free player slot left (the host takes at most 7 guests)")
                return False
            self.reset_game()
            self.start_helper()
            self.state = "joining"
            deadline = time.monotonic() + self.o.join_timeout
            busy = False
            while time.monotonic() < deadline and not self.stop_event.is_set():
                time.sleep(0.05)
                self.tick()
                code = self.process.poll()
                if code is not None:
                    self.error(f"the helper exited with code {code} (3: its UDP port could not be bound)")
                    break
                auth = read_json(self.bridge / "auth_0.json") or {}
                reject = auth.get("reject") or self.status.get("reject") or 0
                if reject:
                    self.reject = reject
                    if reject == 3:
                        self.note(f"slot {self.slot} is busy on the host (reject 3); trying another")
                        busy = True
                        break
                    self.error(f"the host refused the join: reject {reject} ({REJECTS.get(reject, 'unknown')})")
                    self.stop_helper()
                    self.pool.release(self.slot)
                    return False
                if auth.get("state") == 2 or self.status.get("auth") == 2:
                    self.state = "connected"
                    self.connected_at = time.monotonic()
                    self.note(f"connected: the host proved itself (fingerprint {str(auth.get('fp'))[:8]}), slot {self.slot}")
                    return True
            else:
                if not self.stop_event.is_set():
                    self.error(f"no WELCOME from the host within {self.o.join_timeout} s on slot {self.slot}")
            self.stop_helper()
            self.pool.release(self.slot, busy=busy)
            if not busy:
                return False
        return False

    def status_line(self):
        r = self.runtime if hasattr(self, "runtime") else None
        mask = r.mask if r is not None else 0
        up = time.monotonic() - self.started_at
        replied = sum(v for k, v in self.replies.items() if k not in ("lost", "expired"))
        out = (r.ev.next - 1) if r is not None and r.ev is not None else 0
        lat = f" avg {sum(self.latencies) / len(self.latencies):.0f} ms" if self.latencies else ""
        frame = json.loads(self.last_frame[2:]) if self.last_frame else {}
        pos = f"{frame.get('room')} ({frame.get('x')},{frame.get('y')})" if frame.get("active") else "inactive"
        return (f"[{self.label} s{self.slot}] {self.state} up {up:.0f}s host={'yes' if mask & 1 else 'no'} "
                f"mask={mask:08b} ev_in={sum(self.counts.values())} ev_out={out} req={sum(self.sent.values())}/"
                f"{replied}{lat} lost={self.replies['lost']} frames={self.positions} at {pos} last_err={self.last_error}")

    def run(self):
        try:
            self.bridge = Path(tempfile.mkdtemp(prefix=f"mm-bot-{self.label}-"))
            (self.bridge / "auth.cfg").write_text(f"key={self.key_path}\n" +
                                                 (f"pass={self.o.password}\n" if self.o.password else ""))
            if self.o.log_dir:
                Path(self.o.log_dir).mkdir(parents=True, exist_ok=True)
                self.log_file = open(Path(self.o.log_dir) / f"{self.label}.log", "a", encoding="utf-8")
            self.note(f"bridge {self.bridge}, uid {self.uid}")
            if not self.join_host():
                self.state = "failed"
                return
            if self.o.world:
                threading.Thread(target=self.download_world, daemon=True).start()
            self.next_request = time.monotonic() + 2 + 0.5 * self.index
            self.request_n = 0
            lost_host_at = None
            while not self.stop_event.is_set():
                started = time.monotonic()
                self.tick()
                self.make_requests(started)
                if self.process.poll() is not None:
                    self.error(f"the helper exited with code {self.process.returncode}")
                    break
                if self.runtime.mask & 1:
                    lost_host_at = None
                elif lost_host_at is None:
                    lost_host_at = started
                elif started - lost_host_at > 2 and self.last_error != "the host is not connected":
                    self.last_error = "the host is not connected"
                time.sleep(max(0.0, 0.05 - (time.monotonic() - started)))
        except Exception as error:
            self.error(f"crashed: {error!r}")
        finally:
            self.leave()

    def leave(self):
        if self.process is not None and self.process.poll() is None and hasattr(self, "runtime"):
            self.state = "leaving"
            end = time.monotonic() + 1.0
            while time.monotonic() < end:
                self.tick(leaving=True)
                time.sleep(0.05)
        self.stop_helper()
        if self.slot is not None:
            self.pool.release(self.slot)
        if self.bridge is not None:
            shutil.rmtree(self.bridge, ignore_errors=True)
        if self.state != "failed":
            self.state = "left"
        self.note(f"left; bridge removed: {not self.bridge.exists() if self.bridge else True}; helper pids {self.helper_pids}")
        if self.log_file is not None:
            self.log_file.close()
            self.log_file = None

    def summary(self):
        replied = {k: v for k, v in self.replies.items()}
        return (f"[{self.label} s{self.slot}] {self.state}: events in {dict(self.counts.most_common())}; requests sent "
                f"{dict(self.sent)}; replies {replied}; unanswered {len(self.pending)}; world {self.world or '-'}; "
                f"last_err {self.last_error}")


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--host", default="127.0.0.1", help="host IPv4 address (e.g. 192.168.68.114 or 127.0.0.1)")
    p.add_argument("--port", type=int, default=7777, help="host game port (UDP), default 7777")
    p.add_argument("--room", default=DEFAULT_ROOM, help="room code, 8 hex digits (default 4d495354)")
    p.add_argument("--password", default="", help="room password, if the host set one")
    p.add_argument("--count", type=int, default=1, help=f"number of bots, 1..{MAX_GUESTS}")
    p.add_argument("--name", default="Bot", help="name prefix; bot N is called <prefix>N (also its identity file)")
    p.add_argument("--seconds", type=float, default=60, help="run time after joining, then leave")
    p.add_argument("--no-requests", action="store_true", help="only walk; send no wallet/renown/chest requests")
    p.add_argument("--no-sleep", dest="sleep", action="store_false",
                   help="do not take part in the sleep vote (then a bot holds up the host's day until 2 am)")
    p.add_argument("--no-world", dest="world", action="store_false", help="skip the world download (TCP)")
    p.add_argument("--world-port", type=int, default=7775, help="host world download port (TCP), default 7775")
    p.add_argument("--request-every", type=float, default=4.0, help="seconds between requests per bot (default 4)")
    p.add_argument("--status-every", type=float, default=5.0, help="seconds between status lines (default 5)")
    p.add_argument("--slots", default="", help="comma-separated slots to try, in order (default 7,6,...,1)")
    p.add_argument("--room-key", default="", help="fixed room key (default: follow the host's room)")
    p.add_argument("--anchor", default="", help="fixed X,Y to walk around (default: where the host stood)")
    p.add_argument("--loop", type=float, default=48.0, help="side of the walking square in pixels")
    p.add_argument("--speed", type=float, default=40.0, help="walking speed in pixels per second")
    p.add_argument("--join-timeout", type=float, default=15.0, help="seconds to wait for the host's WELCOME")
    p.add_argument("--helper", type=Path, default=DEFAULT_HELPER, help="the helper program")
    p.add_argument("--keys-dir", type=Path, default=DEFAULT_KEYS, help="where bot identities (install keys) are kept")
    p.add_argument("--log-dir", default="", help="also write every event and reply to <dir>/<name>.log")
    o = p.parse_args(argv)
    if not 1 <= o.count <= MAX_GUESTS:
        p.error(f"--count must be 1..{MAX_GUESTS}: the host takes at most {MAX_GUESTS} guests (slots 1-7)")
    try:
        socket.inet_aton(o.host)
        assert o.host.count(".") == 3
    except (OSError, AssertionError):
        p.error("--host must be an IPv4 address (the helper is IPv4 only)")
    if len(o.room) != 8 or any(ch not in "0123456789abcdefABCDEF" for ch in o.room):
        p.error("--room must be 8 hex digits")
    if o.password and (len(o.password) > 64 or any(not 33 <= ord(ch) <= 126 for ch in o.password)):
        p.error("--password: 1..64 printable ASCII characters, no spaces")
    o.slots = [int(s) for s in o.slots.split(",") if s.strip()] if o.slots else None
    if o.slots and any(not 1 <= s <= MAX_GUESTS for s in o.slots):
        p.error("--slots: numbers 1..7")
    o.anchor = tuple(float(v) for v in o.anchor.split(",")) if o.anchor else None
    o.room_key = o.room_key or None
    o.helper = o.helper.resolve()
    if not o.helper.exists():
        p.error(f"helper not found: {o.helper}")
    return o


def main(argv=None):
    o = parse_args(argv)
    pool = SlotPool(o.slots)
    bots = [Bot(i + 1, o, pool) for i in range(o.count)]

    def stop_all():
        for bot in bots:
            bot.stop_event.set()
        for bot in bots:
            bot.join(timeout=15)
    atexit.register(stop_all)
    say(f"{o.count} bot(s) -> {o.host}:{o.port} room {o.room}{' with password' if o.password else ''}, "
        f"{o.seconds:.0f} s, requests {'off' if o.no_requests else 'every %.0f s' % o.request_every}")
    for bot in bots:
        bot.start()
        time.sleep(0.3)
    try:
        while any(bot.is_alive() and bot.state in ("starting", "joining") for bot in bots):
            time.sleep(0.2)
        end = time.monotonic() + o.seconds
        next_status = time.monotonic() + o.status_every
        while time.monotonic() < end and any(bot.is_alive() for bot in bots):
            time.sleep(0.2)
            if time.monotonic() >= next_status:
                next_status += o.status_every
                for bot in bots:
                    say(bot.status_line())
    except KeyboardInterrupt:
        say("interrupted: leaving")
    stop_all()
    for bot in bots:
        say(bot.status_line())
    for bot in bots:
        say(bot.summary())
    connected = sum(1 for bot in bots if bot.connected_at is not None)
    failed = [bot for bot in bots if bot.state == "failed"]
    say(f"done: {connected}/{len(bots)} connected, {len(failed)} failed")
    return 0 if connected == len(bots) else 1


if __name__ == "__main__":
    sys.exit(main())
