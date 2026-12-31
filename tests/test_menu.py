import json
import os
from pathlib import Path
import sys
import time

import gml_subset as gml
from hud_fake import FakeAnchor, ALIGN, LAYERS
from hud_fake import FakeAnchor, ALIGN, LAYERS
from gml_subset import GStruct, GArray

ROOT = Path(__file__).resolve().parent.parent
GML_DIR = ROOT / "mod/mistrimulti/gml"
FILES = ("MistriMultiSaveSpace.gml", "MistriMultiStatus.gml", "MistriMultiMenu.gml", "MistriMultiHudText.gml", "MistriMultiUpdateUI.gml",
         "MistriMultiIdentity.gml", "MistriMultiInvite.gml")
MOD = "mod"
FRAME_US = 16667


class NoPopup(AssertionError):
    pass


class Popup:

    def __init__(self, env, kind, title, body=None):
        self.env, self.kind, self.title, self.body = env, kind, title, body
        self.buttons = []
        self.closed = False
        self.input_cb = None
        self.struct = GStruct(close_requested=False, close=self.close, create_button=self.create_button,
                              spawn=self.spawn, option=self.option, popup=None)
        self.struct["popup"] = self.struct
        self.nodes = []
        self.struct["buttons"] = GStruct(count=lambda: len(self.buttons), get=lambda i: self.nodes[int(i)] if self.nodes else GStruct(set_width=lambda w: None))
        self.struct["body"] = GStruct(set_width=lambda w: None)
        self.struct["backplate"] = self.struct["header"] = self.plate = GStruct(w=180)
        self.plate["get_width"] = lambda: self.plate["w"]
        self.plate["set_width"] = lambda w: self.plate.update(w=w)
        self.plate["set_height"] = lambda h: self.plate.update(h=h)
        self.struct["pilot"] = GStruct()
        env.screens.append(self)

    def close(self):
        if self.closed:
            self.env.errors.append("popup closed twice")
        self.closed = True
        self.struct["close_requested"] = True

    def create_button(self, label, cb=None, args=None, sound=None, input_id=None, auto_position=True):
        self.buttons.append((label, cb, list(args) if args else []))
        glyph = GStruct(control="point", input=input_id)
        glyph["board_set"] = lambda name, value: glyph.update(control=value) if name == "specific_control" else None
        self.glyph = glyph
        node = GStruct(glyph_node=glyph, w=60, x=0, text_label=GStruct(add_x=lambda v: None), get_height=lambda: 20)
        node["get_width"], node["set_width"], node["set_x"] = lambda: node["w"], lambda w: node.update(w=w), lambda x: node.update(x=x)
        self.nodes.append(node)
        return node

    def text_box(self, start, width, limit):
        box = GStruct(text=start, max_width=width, max_characters=None)
        if limit is not None:
            box.update(max_width=None, max_characters=limit)

        def set_max_width(w):
            box.update(max_width=w, max_characters=None)
            return box
        box["set_max_width"] = set_max_width
        box["allow_line_breaks"] = lambda *a: box
        box["set_text"] = lambda t: box.update(text=t)
        self.struct["name_input"] = self.box = box

    def spawn(self):
        return self.struct

    def option(self, label, cb, args):
        self.buttons.append((label, cb, list(args) if args else []))
        return self.struct

    def text(self, key):
        return self.env.local(key)


class Env:
    def __init__(self, disk=None, clock=None):
        self.disk = disk
        self.files = {}
        self.char_limit = None
        self.escape = False
        self.us = 5_000_000
        self.clock = clock
        self.screens, self.notes, self.logs, self.errors, self.entered = [], [], [], [], []
        self.launcher = None
        b = {
            "get_timer": self.get_timer, "mmapi_mod_data_dir": lambda name: MOD if disk is None else str(disk),
            "mistrimulti_data_dir": lambda: MOD if disk is None else str(disk),
            "file_exists": self.file_exists, "try_read_json_file": self.read_json, "save_text_file": self.save,
            "file_rename": self.rename, "file_delete": self.delete, "spr_pixel": "spr_pixel", "make_color_rgb": lambda r, g, b: r + g * 256 + b * 65536,
            "create_scroller": self.create_scroller, "clamp": lambda v, lo, hi: max(lo, min(hi, v)), "COMMON_LUT": "lut",
            "MultipleChoicePopup": self.mcp, "popup_creator": self.popup_creator,
            "text_input_popup": self.text_input, "create_notification": self.notes.append,
            "Align": ALIGN, "AnchorLayer": LAYERS, "obj_ari": "obj_ari",
            "mmapi_log_info": lambda mod, text: self.logs.append(("info", text)),
            "mmapi_log_error": lambda mod, text: self.logs.append(("error", text)),
            "mmapi_log_flush": lambda mod: None, "mmapi_warn_rate_limited": lambda k, m, t: self.logs.append(("warn", t)),
            "string_lower": str.lower, "string_pos": lambda needle, hay: hay.find(needle) + 1,
            "version_to_string": lambda v: v, "GAME_VERSION": "1.0.6", "instance_exists": lambda o: True, "Setup": GStruct(),
            "Menu": GStruct(Load=3), "string_width": lambda t: len(t) * 6, "string_height": lambda t: 12,
            "NORMAL_MINSPEC_WIDTH": 480, "NORMAL_MINSPEC_HEIGHT": 270,
            "mistrimulti_savespace_enter": lambda kind, arg: self.entered.append((kind, arg)),
            "InputId": GStruct(MenuBack=9, Interact=6, SecondaryInteract=7), "vk_escape": 27, "keyboard_check_pressed": lambda key: key == 27 and self.escape,
            "Game": GStruct(unique_identifier=123456), "LoadStateId": GStruct(New=1, Load=2),
        }
        self.interp = gml.Interpreter(b)
        self.anchor = FakeAnchor(self.interp)
        for name in FILES:
            self.interp.load((GML_DIR / name).read_text(encoding="utf-8"), name)
        self.real_enter = self.interp.functions["mistrimulti_savespace_enter"]
        self.interp.functions["mistrimulti_savespace_enter"] = lambda kind, arg: self.entered.append((kind, arg))
        self.interp.functions["mistrimulti_savespace_popup"] = self.savespace_popup
        sp = self.interp.call("__mistrimulti_savespace")
        self.title_calls = []
        sp["orig_enter_game"] = lambda arg: self.title_calls.append(("enter_game", arg))
        sp["orig_transition_to"] = lambda target: self.title_calls.append(("transition_to", target))
        self.rt = GStruct(room_settled=True, enabled=False, mode="off", mask=0, peers=GArray([None] * 8))
        self.interp.functions["__mistrimulti_runtime"] = lambda: self.rt
        self.interp.functions["mistrimulti_trace"] = lambda key, text, limit=30: self.logs.append(("trace", text))

    def path(self, path):
        return path if self.disk is None else path

    def get_timer(self):
        return time.monotonic_ns() // 1000 if self.disk is not None else self.us

    def file_exists(self, path):
        return path in self.files if self.disk is None else os.path.exists(path)

    def read_json(self, path):
        try:
            text = self.files[path] if self.disk is None else Path(path).read_text()
            return gml.from_json(json.loads(text))
        except (KeyError, ValueError, OSError):
            return None

    def save(self, path, text):
        if self.disk is None:
            self.files[path] = text
        else:
            Path(path).write_text(text)

    def rename(self, old, new):
        if self.disk is None:
            self.files[new] = self.files.pop(old)
        else:
            os.replace(old, new)

    def delete(self, path):
        if self.disk is None:
            del self.files[path]
        else:
            os.remove(path)

    def local(self, key):
        out = self.interp.call("mistrimulti_local_missing", None, GStruct(key=key, fallback=key))
        return key if out is None else out

    def mcp(self, title):
        return Popup(self, "choice", title).struct

    def popup_creator(self, title, body=None):
        return Popup(self, "popup", title, body).struct

    def create_scroller(self, root):
        """The game's Scroller: rows overlap by one pixel, the content starts at -1"""
        inner = GStruct(y=-1)
        inner["get_y"] = lambda: inner["y"]
        s = GStruct(rows=[], root=inner, view_height=root["size"][1], outline=GStruct(enable=lambda: None), subscribe_to_pilot=lambda pilot: None)

        def new_element(height):
            row = GStruct(h=height, y=len(s["rows"]) * (height - 1), bbox=(0, 0, 0, -1), label="", tap=None, piloted=False)
            text = GStruct()
            text["set_align"] = text["set_x"] = lambda *a: text
            row["text_label"] = text
            row["get_y"] = lambda: row["y"]
            row["add_text_label"] = lambda key: (row.update(label=key), row)[1]
            row["set_tap_callback"] = lambda cb, args: (row.update(tap=(cb, list(args))), row)[1]
            row["add_to_pilot"] = lambda pilot, newline=False: row.update(piloted=newline)
            row["set_bbox_offset"] = lambda *box: row.update(bbox=box)
            s["rows"].append(row)
            return row
        s["new_element"] = new_element
        self.scroller = s
        return s

    def tap_row(self, i):
        cb, args = self.scroller["rows"][i]["tap"]
        self.interp.call_value(cb, args, 0)

    def text_input(self, title, start, width, cb, args):
        p = Popup(self, "input", title)
        p.input_cb, p.input_args = cb, list(args)
        p.text_box(start, width, self.char_limit)
        p.buttons.append(("misc_local/confirm", None, []))
        return p.struct

    def savespace_popup(self, title, body):
        Popup(self, "popup", title, body)

    def open_screens(self):
        return [s for s in self.screens if not s.closed]

    def top(self):
        shown = self.open_screens()
        if not shown:
            raise NoPopup("no popup on screen")
        return shown[-1]

    def screen_text(self):
        t = self.top()
        label = [self.local(b[0]) for b in t.buttons]
        return self.local(t.title), (self.local(t.body) if t.body else ""), label

    def tap(self, label_part):
        t = self.top()
        for label, cb, args in t.buttons:
            if label_part.lower() in self.local(label).lower():
                if t.kind == "choice":
                    t.close()
                elif t.kind in ("popup", "input"):
                    t.close()
                self.interp.call_value(cb, args, 0)
                if t.kind == "input":
                    self.submit(t)
                return
        raise AssertionError(f"no button {label_part!r} in {self.screen_text()}")

    def type(self, text):
        t = self.top()
        assert t.kind == "input", t.kind
        t.box["text"] = text if t.box["max_characters"] is None else text[:t.box["max_characters"]]
        t.close()
        self.submit(t)

    def submit(self, t):
        if t.box["text"].strip() != "":
            self.interp.call_value(t.input_cb, [t.box["text"].strip()] + t.input_args, 0)

    def dismiss_input(self):
        t = self.top()
        assert t.kind == "input"
        self.tap("Back")

    def frames(self, n=1):
        for _ in range(n):
            self.us += FRAME_US
            if self.launcher is not None:
                self.launcher.frame(self)
            self.interp.call("mistrimulti_menu_tick")
            self.interp.call("mistrimulti_savespace_tick")
            self.interp.call("mistrimulti_badge_tick")
            if self.errors:
                raise AssertionError(self.errors)

    def until(self, cond, limit=1500):
        for _ in range(limit):
            self.frames()
            try:
                if cond():
                    return
            except NoPopup:
                pass
        raise AssertionError("never happened: " + str(self.screen_text() if self.open_screens() else "no popup"))

    def wait_for(self, cond, secs):
        end = time.monotonic() + secs
        while time.monotonic() < end:
            self.frames(1)
            time.sleep(0.03)
            try:
                if cond():
                    return True
            except NoPopup:
                pass
        return False

    def errors_logged(self):
        return [t for k, t in self.logs if k == "error"]

    def begin(self, kind="new", arg="state"):
        self.interp.call("mistrimulti_menu_begin", kind, arg)

    def new_game(self):
        self.interp.call("mistrimulti_title_enter_game", GStruct(type=1))

    def load_game(self):
        self.interp.call("mistrimulti_title_transition_to", 3)


class FakeLauncher:

    def __init__(self, env):
        self.env = env
        self.hb, self.seq, self.state, self.err, self.session = 100, 0, "idle", 0, "none"
        self.scan, self.helper = 0, 1
        self.addrs = ["100.64.0.5", "192.168.1.20"]
        self.hosts = []
        self.hw = self.hf = self.dw = 0
        self.queue = []
        self.cmds = []
        self.alive = True
        self.frame_no = 0
        self.script = {}
        self.pending_scan = False
        self.consume_every = 1

    def publish(self):
        self.hb += 1
        doc = {"v": 1, "hb": self.hb, "seq": self.seq, "state": self.state, "err": self.err, "session": self.session,
               "helper": self.helper, "scan": self.scan, "port": 7777, "hw": self.hw, "hf": self.hf, "dw": self.dw, "addrs": self.addrs if self.session == "host" else [],
               "hosts": self.hosts, "steam": getattr(self, "steam", 0)}
        self.env.files[f"{MOD}/menu/status.json"] = json.dumps(doc)

    def frame(self, env):
        self.frame_no += 1
        if not self.alive:
            return
        path = f"{MOD}/menu/cmd.txt"
        if path in env.files and self.frame_no % self.consume_every == 0:
            text = env.files.pop(path)
            cmd = dict(line.split("=", 1) for line in text.split("\n") if "=" in line)
            if int(cmd["seq"]) == self.seq:
                return
            self.cmds.append(cmd)
            self.seq = int(cmd["seq"])
            self.queue = list(self.script.get(cmd["cmd"], []))
            self.pending_scan = cmd["cmd"] == "scan"
            if cmd["cmd"] == "stop":
                self.state, self.err, self.session = "idle", 0, "none"
            self.step()
        elif self.frame_no % 30 == 0:
            if self.queue:
                self.step()
            else:
                self.publish()

    def step(self):
        if self.queue:
            self.state, self.err, self.session = self.queue.pop(0)
        if self.pending_scan and self.state != "scanning":
            self.scan += 1
            self.pending_scan = False
        self.publish()


def make(launcher=True, **kw):
    env = Env()
    env.launcher = FakeLauncher(env)
    env.launcher.script["scan"] = [("idle", 0, "none")]
    env.launcher.publish()
    for k, v in kw.items():
        setattr(env.launcher, k, v)
    return env


def labels(env):
    return env.screen_text()[2]


def settle(env, n=40):
    env.frames(n)


def test_unavailable_launcher():
    env = make()
    env.files.pop(f"{MOD}/menu/status.json")
    env.begin()
    title, body, _ = env.screen_text()
    assert "offline" in title.lower() and "start the game from Steam" in body, (title, body)
    env.screens.clear()
    env.files[f"{MOD}/menu/status.json"] = "{ not json"
    env.begin()
    assert "not running" in env.screen_text()[1]
    env2 = make(helper=0)
    env2.launcher.publish()
    env2.begin()
    assert "helper program is missing" in env2.screen_text()[1], env2.screen_text()
    env3 = make()
    env3.frames(10)
    env3.launcher.alive = False
    env3.frames(60 * 6)
    env3.screens.clear()
    env3.begin()
    assert "stopped answering" in env3.screen_text()[1], env3.screen_text()
    env4 = make(state="stopped")
    env4.launcher.publish()
    env4.begin()
    assert "stopped answering" in env4.screen_text()[1]
    print("PASS: menu: an absent, unreadable, stopped or helper-less launcher is explained in plain words, nothing else starts")


def test_host_flow():
    env = make()
    env.launcher.script["host"] = [("idle", 0, "none")] * 3 + [("hosting", 0, "host")]
    env.frames(5)
    env.begin("new", "STATE")
    title, _, opts = env.screen_text()
    assert title == "Multiplayer" and opts == ["Host a game", "Join a game", "Cancel"], (title, opts)
    env.tap("Host a game")
    env.frames(30)
    assert env.screen_text()[0] == "Host a game" and "Start hosting" in labels(env)[0], env.screen_text()
    assert env.launcher.cmds == []
    env.tap("Start hosting")
    env.frames(40)
    assert env.screen_text()[0] == "Multiplayer" and "Starting" in env.screen_text()[1], env.screen_text()
    assert env.launcher.cmds and env.launcher.cmds[0]["cmd"] == "host" and "password" not in env.launcher.cmds[0], env.launcher.cmds
    env.until(lambda: env.screen_text()[0] == "You are hosting")
    body = env.screen_text()[1]
    assert "Tailscale: 100.64.0.5" in body and "This network: 192.168.1.20" in body, body
    assert labels(env) == ["Stop hosting", "Start playing"]
    env.tap("Start playing")
    env.frames(5)
    assert env.entered == [("new", "STATE")], env.entered
    assert env.interp.call("__mistrimulti_menu")["flow"] is None
    assert not env.open_screens()
    print("PASS: menu: Host a game -> Start hosting -> addresses to give to friends -> Start playing enters the multiplayer world")


def test_host_password_and_cancel():
    env = make()
    env.launcher.script["host"] = [("hosting", 0, "host")]
    env.begin()
    env.tap("Host a game")
    env.frames(30)
    env.tap("Set a password")
    env.frames(30)
    assert env.top().kind == "input" and "password" in env.local(env.top().title)
    env.type("pa$$w0rd!")
    env.frames(30)
    assert env.screen_text()[0] == "Host a game" and "Change the password" in labels(env)[1]
    env.tap("Start hosting")
    env.until(lambda: env.screen_text()[0] == "You are hosting")
    assert env.launcher.cmds[-1]["password"] == "pa$$w0rd!", env.launcher.cmds[-1]
    env.tap("Stop hosting")
    env.frames(5)
    assert env.launcher.cmds[-1]["cmd"] == "stop" and env.launcher.session == "none" and not env.entered
    for bad in ("two words", "ab\ncmd=join", "x" * 65, "é1"):
        env2 = make()
        env2.begin()
        env2.tap("Host a game")
        env2.frames(30)
        env2.tap("Set a password")
        env2.frames(30)
        env2.type(bad)
        env2.frames(30)
        assert "cannot be used" in env2.screen_text()[1], (bad, env2.screen_text())
        assert env2.launcher.cmds == []
    env3 = make()
    env3.begin()
    env3.tap("Host a game")
    env3.frames(30)
    env3.tap("Back")
    env3.frames(30)
    assert env3.screen_text()[2] == ["Host a game", "Join a game", "Cancel"]
    env3.tap("Cancel")
    env3.frames(30)
    assert not env3.open_screens() and env3.launcher.cmds == [], "cancel before any command must not send one"
    print("PASS: menu: host password (valid ones sent, invalid or injecting ones refused), Stop hosting, Back and Cancel")


def hosts(*items):
    out = []
    for ip, name, flags in items:
        out.append({"ip": ip, "port": 7777, "flags": flags, "name": name})
    return out


def test_join_flow():
    env = make()
    env.launcher.hosts = hosts(("100.64.0.9", "DECK", 0), ("192.168.1.30", "PC", 2))
    env.launcher.script["scan"] = [("scanning", 0, "none"), ("scanning", 0, "none"), ("idle", 0, "none")]
    env.launcher.script["join"] = [("joining", 0, "join"), ("downloading", 0, "join"), ("ready", 0, "join")]
    env.begin("load", None)
    env.tap("Join a game")
    env.frames(30)
    assert "Looking for hosts" in env.screen_text()[1]
    env.until(lambda: env.screen_text()[0].startswith("Join a game"))
    title, _, opts = env.screen_text()
    assert title == "Join a game: pick a host", title
    assert opts == ["DECK  100.64.0.9", "PC  192.168.1.30  [password]", "Type an address", "Refresh", "Cancel"], opts
    env.tap("DECK")
    env.frames(14)
    assert "Connecting to 100.64.0.9" in env.screen_text()[1], env.screen_text()
    join = env.launcher.cmds[-1]
    assert join == {"seq": join["seq"], "cmd": "join", "host": "100.64.0.9", "port": "7777"}, join
    env.until(lambda: not env.open_screens() and env.entered)
    assert env.entered == [("load", None)]
    assert any("downloaded" in t for k, t in env.logs)
    print("PASS: menu: Join a game scans, lists the hosts found, joins the picked one and enters the world after the download")


def test_hosting_waits_for_steam():
    for steam, wanted in ((0, "Give one of these"), (1, "Give one of these"), (2, "Invite a Steam friend")):
        env = make()
        env.launcher.steam = steam
        env.begin("load", None)
        env.launcher.script["host"] = [("hosting", 0, "host")]
        env.tap("Host a game")
        env.frames(30)
        env.tap("Start hosting")
        env.until(lambda: env.screen_text()[0] == "You are hosting")
        assert wanted in env.screen_text()[1], (steam, env.screen_text())
        assert labels(env) == ["Stop hosting"] + ["Invite"] * (steam == 2) + ["Start playing"], (steam, labels(env))
        assert not [t for k, t in env.logs if k in ("error", "warn")], env.logs
    print("PASS: menu: the hosting screen says Steam friends can join only once the game is open to them")


def test_join_through_steam():
    env = make()
    env.launcher.hosts = hosts(("127.77.0.1", "Anna", 2), ("192.168.1.30", "PC", 0))
    env.launcher.hosts[0]["steam"] = "76561190000000001"
    env.launcher.script["scan"] = [("idle", 0, "none")]
    env.launcher.script["join"] = [("joining", 0, "join"), ("ready", 0, "join")]
    env.begin("load", None)
    env.tap("Join a game")
    env.until(lambda: env.screen_text()[0].startswith("Join a game"))
    assert env.screen_text()[2][:2] == ["Anna  (Steam)  [password]", "PC  192.168.1.30"], env.screen_text()
    env.tap("Anna")
    env.until(lambda: env.open_screens() and env.top().kind == "input")
    env.type("secret")
    env.until(lambda: env.launcher.cmds[-1]["cmd"] == "join")
    join = env.launcher.cmds[-1]
    assert join["steam"] == "76561190000000001" and join["password"] == "secret" and join["host"] == "127.77.0.1", join
    env.until(lambda: env.entered)
    env.launcher.script["join"] = [("ready", 0, "join")]
    env.begin("load", None)
    env.tap("Join a game")
    env.until(lambda: env.screen_text()[0].startswith("Join a game"))
    env.tap("PC")
    env.until(lambda: env.launcher.cmds[-1]["cmd"] == "join")
    assert "steam" not in env.launcher.cmds[-1], env.launcher.cmds[-1]
    for bad in (5, "", "123", "7656119000000000x", "765611900000000011"):
        assert not env.interp.call("mistrimulti_menu_valid_steam", bad), bad
    print("PASS: menu: a Steam friend is listed by name, joined by Steam ID with the password, and a host on the network is joined without it")


def test_a_second_join_reads_the_new_slot():
    env = make()
    env.launcher.hosts = hosts(("192.168.1.30", "PC", 0))
    env.launcher.script["scan"] = [("idle", 0, "none")]
    env.launcher.script["join"] = [("joining", 0, "join"), ("ready", 0, "join")]
    for round_ in range(2):
        env.rt["initialized"] = True
        env.rt["enabled"] = True
        env.begin("load", None)
        env.tap("Join a game")
        env.until(lambda: env.screen_text()[0].startswith("Join a game"))
        env.tap("PC")
        env.frames(14)
        assert env.launcher.cmds[-1]["cmd"] == "join"
        assert env.rt["initialized"] is False and env.rt["enabled"] is False, (round_, env.rt)
        env.until(lambda: not env.open_screens() and env.entered)
        env.entered.clear()
        env.interp.call("mistrimulti_menu_title_entered")
        env.frames(5)
    rt = env.rt
    rt["initialized"] = True
    rt["enabled"] = True
    env.interp.call("mistrimulti_menu_send", "join", GStruct(host="10.0.0.2", port="7777"))
    assert rt["initialized"] is False and rt["enabled"] is False
    rt["initialized"] = True
    rt["enabled"] = True
    env.interp.call("mistrimulti_menu_send", "host", GStruct(name="x"))
    assert rt["initialized"] is False and rt["enabled"] is False
    rt["initialized"] = True
    rt["enabled"] = True
    env.interp.call("mistrimulti_menu_send", "stop", None)
    env.interp.call("mistrimulti_menu_send", "scan", None)
    assert rt["initialized"] is True and rt["enabled"] is True
    print("PASS: menu: a new host or join makes the mod read its new player slot, so a second join from the title works")


def test_join_password_and_room():
    env = make()
    env.launcher.hosts = hosts(("192.168.1.30", "PC", 2 | 1))
    env.launcher.script["join"] = [("joining", 0, "join"), ("ready", 0, "join")]
    env.begin()
    env.tap("Join a game")
    env.until(lambda: env.screen_text()[0].startswith("Join a game"))
    env.tap("PC")
    env.frames(30)
    assert env.top().kind == "input" and "room code" in env.local(env.top().title)
    env.type("zzzz")
    env.frames(30)
    assert "not valid" in env.screen_text()[1] and not [c for c in env.launcher.cmds if c["cmd"] == "join"]
    env.tap("Try again")
    env.frames(30)
    assert env.top().kind == "input"
    env.type("ABCDEF12")
    env.frames(30)
    assert "password" in env.local(env.top().title), "a host with both flags asks for the room code, then the password"
    env.type("tops3cret")
    env.until(lambda: env.entered)
    join = [c for c in env.launcher.cmds if c["cmd"] == "join"][-1]
    assert join["room"] == "abcdef12" and join["password"] == "tops3cret" and join["host"] == "192.168.1.30", join
    print("PASS: menu: a host that needs a room code and a password gets both, validated, lowercase room")


def test_typed_address_and_errors():
    env = make()
    env.launcher.script["join"] = [("error", 26, "none")]
    env.begin()
    env.tap("Join a game")
    env.until(lambda: env.screen_text()[0].startswith("Join a game"))
    assert env.screen_text()[0] == "Join a game: no host found", env.screen_text()
    env.tap("Type an address")
    env.frames(30)
    assert env.top().kind == "input"
    env.type("999.1.1.1")
    env.frames(30)
    assert "not valid" in env.screen_text()[1] and not [c for c in env.launcher.cmds if c["cmd"] == "join"]
    env.tap("Try again")
    env.frames(30)
    env.type("100.101.102.103")
    env.until(lambda: "needs a password" in env.screen_text()[1])
    join = [c for c in env.launcher.cmds if c["cmd"] == "join"][-1]
    assert join["host"] == "100.101.102.103" and join["port"] == "7777" and "password" not in join, join
    env.launcher.script["join"] = [("error", 21, "none")]
    env.tap("Try again")
    env.frames(30)
    assert env.top().kind == "input" and "password" in env.local(env.top().title)
    env.type("wrong")
    env.until(lambda: "Wrong password" in env.screen_text()[1])
    assert [c for c in env.launcher.cmds if c["cmd"] == "join"][-1]["password"] == "wrong"
    env.tap("Try again")
    env.frames(30)
    n = len([c for c in env.launcher.cmds if c["cmd"] == "join"])
    env.type("two words")
    env.frames(30)
    assert "cannot be used" in env.screen_text()[1] and len([c for c in env.launcher.cmds if c["cmd"] == "join"]) == n
    env.launcher.script["join"] = [("joining", 0, "join"), ("ready", 0, "join")]
    env.tap("Try again")
    env.frames(30)
    env.type("right-one")
    env.until(lambda: env.entered)
    seqs = [c["seq"] for c in env.launcher.cmds]
    assert len(set(seqs)) == len(seqs) and len(seqs) >= 4, seqs
    for code in (1, 2, 3, 4, 5, 6, 7, 8, 9, 21, 22, 23, 24, 26, 41, 42, 43, 44, 45, 46, 47, 99):
        text = env.interp.call("mistrimulti_menu_error_text", code)
        assert len(text) > 20 and "None" not in text, (code, text)
    assert "sleep in bed" in env.interp.call("mistrimulti_menu_error_text", 42)
    assert "port" in env.interp.call("mistrimulti_menu_error_text", 41)
    print("PASS: menu: typed addresses are validated, a missing or wrong password is asked for again, every error has plain words")


def test_typed_address_with_leading_zeros():
    import socket
    for typed, plain in (("192.168.001.020", "192.168.1.20"), ("100.064.000.007", "100.64.0.7"), (" 010.0.0.08 ", "10.0.0.8")):
        env = make()
        env.launcher.script["join"] = [("joining", 0, "join"), ("ready", 0, "join")]
        env.begin()
        env.tap("Join a game")
        env.until(lambda: env.screen_text()[0].startswith("Join a game"))
        env.tap("Type an address")
        env.frames(30)
        env.type(typed)
        env.until(lambda: env.entered)
        host = [c for c in env.launcher.cmds if c["cmd"] == "join"][-1]["host"]
        assert host == plain, (typed, host)
        assert socket.inet_ntoa(socket.inet_aton(host)) == host, host
    print("PASS: menu: a zero-padded typed address is sent as plain decimal, so the handshake and the world download reach the same host")


class JoinAnswers(dict):

    def __init__(self, script, answers):
        super().__init__(script)
        self.answers = answers

    def get(self, key, default=None):
        if key == "join" and self.answers:
            return self.answers.pop(0)
        return dict.get(self, key, default)


def test_slot_in_use_is_retried_without_starting_over():
    env = make()
    env.launcher.hosts = hosts(("192.168.1.30", "PC", 2))
    env.launcher.script = JoinAnswers(env.launcher.script, [[("error", 23, "none")], [("error", 23, "none")],
                                                            [("joining", 0, "join"), ("ready", 0, "join")]])
    env.begin()
    env.tap("Join a game")
    env.until(lambda: env.screen_text()[0].startswith("Join a game"))
    env.tap("PC")
    env.frames(30)
    env.type("tops3cret")
    asked = []
    for _ in range(1500):
        env.frames()
        if env.entered:
            break
        top = env.open_screens()[-1] if env.open_screens() else None
        if top is not None and (top.kind == "input" or "is full" in env.local(top.body or "")):
            asked.append(env.screen_text())
            break
    assert env.entered and not asked, ("the guest had to start over after error 23", asked)
    joins = [c for c in env.launcher.cmds if c["cmd"] == "join"]
    assert len(joins) == 3 and all(j["host"] == "192.168.1.30" and j["password"] == "tops3cret" for j in joins), joins
    assert [c["cmd"] for c in env.launcher.cmds].count("scan") == 1, env.launcher.cmds
    env = make()
    env.launcher.hosts = hosts(("192.168.1.30", "PC", 2))
    env.launcher.script = JoinAnswers(env.launcher.script, [[("error", 23, "none")]] * 20)
    env.begin()
    env.tap("Join a game")
    env.until(lambda: env.screen_text()[0].startswith("Join a game"))
    env.tap("PC")
    env.frames(30)
    env.type("tops3cret")
    env.until(lambda: "is full" in env.screen_text()[1], 4000)
    n = len([c for c in env.launcher.cmds if c["cmd"] == "join"])
    assert 2 <= n <= 8, n
    env.tap("Try again")
    env.frames(30)
    last = env.launcher.cmds[-1]
    assert last["cmd"] == "join" and last["host"] == "192.168.1.30" and last["password"] == "tops3cret", env.launcher.cmds[-3:]
    print("PASS: menu: a player number in use on the host is tried again by itself; Try again rejoins the same host with the same password")


def test_cancel_and_timeouts():
    env = make()
    env.launcher.script["join"] = [("joining", 0, "join")] + [("joining", 0, "join")] * 40
    env.launcher.hosts = hosts(("100.64.0.9", "DECK", 0))
    env.begin()
    env.tap("Join a game")
    env.until(lambda: env.screen_text()[0].startswith("Join a game"))
    env.tap("DECK")
    env.frames(60)
    assert "Connecting" in env.screen_text()[1]
    env.tap("Cancel")
    env.frames(30)
    assert env.launcher.cmds[-1]["cmd"] == "stop" and not env.open_screens() and not env.entered
    env = make()
    env.begin()
    env.tap("Join a game")
    env.launcher.alive = False
    env.until(lambda: env.open_screens() and "launcher on this computer stopped answering" in env.screen_text()[1], 2000)
    env = make()
    env.launcher.hosts = hosts(("100.64.0.9", "DECK", 0))
    env.launcher.script["join"] = [("downloading", 0, "join")] * 400
    env.begin()
    env.tap("Join a game")
    env.until(lambda: env.screen_text()[0].startswith("Join a game"))
    env.tap("DECK")
    env.frames(60)
    env.until(lambda: "Downloading" in env.screen_text()[1])
    env.until(lambda: "did not answer" in env.screen_text()[1], 8000)
    env = make()
    env.begin()
    env.tap("Join a game")
    env.until(lambda: env.screen_text()[0].startswith("Join a game"))
    env.tap("Type an address")
    env.frames(30)
    env.dismiss_input()
    env.frames(60)
    assert env.screen_text()[0].startswith("Join a game"), env.screen_text()
    env.launcher.script["scan"] = [("scanning", 0, "none")] * 50
    env.tap("Refresh")
    env.frames(20)
    env.top().close()
    env.frames(30)
    assert not env.open_screens() and env.launcher.cmds[-1]["cmd"] == "stop"
    print("PASS: menu: Cancel and Escape stop the session, a silent launcher or a stuck download ends with a message, a cancelled text box goes back")


def test_commands_are_queued_in_order():
    env = make()
    env.launcher.consume_every = 25
    env.launcher.script["host"] = [("hosting", 0, "host")]
    first = env.interp.call("mistrimulti_menu_send", "host", GStruct(password="abc"))
    second = env.interp.call("mistrimulti_menu_send", "stop", None)
    third = env.interp.call("mistrimulti_menu_send", "scan", None)
    assert first < second < third
    env.frames(200)
    assert [c["cmd"] for c in env.launcher.cmds] == ["host", "stop", "scan"], env.launcher.cmds
    assert env.launcher.cmds[0]["password"] == "abc" and [int(c["seq"]) for c in env.launcher.cmds] == [first, second, third]
    assert len(env.interp.call("__mistrimulti_menu")["outbox"]) == 0
    print("PASS: menu: commands are written one at a time in order; a stop right after a join cannot replace it")


def test_refresh_and_scan_failure():
    env = make()
    env.launcher.script["scan"] = [("error", 7, "none")]
    env.begin()
    env.tap("Join a game")
    env.until(lambda: env.screen_text()[0].startswith("Join a game") or env.screen_text()[0].startswith("Searching"))
    assert "Searching is not available" in env.screen_text()[0], env.screen_text()
    assert "Type an address" in labels(env)
    env.launcher.script["scan"] = [("idle", 0, "none")]
    env.launcher.hosts = hosts(("100.64.0.9", "DECK", 0))
    env.tap("Refresh")
    env.until(lambda: env.screen_text()[0] == "Join a game: pick a host")
    print("PASS: menu: a failed scan still offers Type an address; Refresh scans again")


def test_hostile_status_file():
    env = make()
    doc = {"v": 1, "hb": 5, "seq": 1, "state": "idle", "err": 0, "session": "none", "helper": 1, "scan": 1, "port": 7777,
           "addrs": ["100.64.0.5", "not an ip", 7, "1.2.3.4.5", "999.1.1.1", "<script>"],
           "hosts": [{"ip": "10.0.0.1", "port": 7777, "flags": 2, "name": "x" * 100}, {"ip": "bad", "port": 7777, "flags": 0, "name": "a"},
                     {"ip": "10.0.0.2", "port": 99999, "flags": 0, "name": "b"}, {"ip": "10.0.0.3", "port": "7777", "flags": 0},
                     "text", {"ip": "10.0.0.4", "port": 7777, "flags": 0, "name": 5}]}
    env.files[f"{MOD}/menu/status.json"] = json.dumps(doc)
    st = env.interp.call("mistrimulti_menu_clean", gml.from_json(doc))
    assert list(st["addrs"]) == ["100.64.0.5"], st["addrs"]
    assert [h["ip"] for h in st["hosts"]] == ["10.0.0.1", "10.0.0.4"] and len(st["hosts"][0]["name"]) == 31, st["hosts"]
    assert st["hosts"][1]["name"] == ""
    for bad in (None, 5, "x", GArray(), GStruct(v=2, hb=1, seq=1, state="idle", err=0), GStruct(v=1, hb="1", seq=1, state="idle", err=0)):
        assert env.interp.call("mistrimulti_menu_clean", bad) is None
    assert env.interp.call("mistrimulti_menu_valid_ip", "1.2.3.4") and not env.interp.call("mistrimulti_menu_valid_ip", "1.2.3")
    assert not env.interp.call("mistrimulti_menu_valid_ip", "1..3.4") and not env.interp.call("mistrimulti_menu_valid_ip", "01.2.3.4.")
    assert env.interp.call("mistrimulti_menu_valid_room", "aBcdEF12") and not env.interp.call("mistrimulti_menu_valid_room", "abcdeg12")
    print("PASS: menu: a hostile or damaged status.json is cleaned field by field; addresses, rooms and passwords are validated")


def test_title_entered_stops_sessions():
    env = make()
    env.launcher.script["host"] = [("hosting", 0, "host")]
    env.begin()
    env.tap("Host a game")
    env.frames(30)
    env.tap("Start hosting")
    env.until(lambda: env.screen_text()[0] == "You are hosting")
    env.tap("Start playing")
    env.frames(5)
    assert env.launcher.session == "host"
    n = len(env.launcher.cmds)
    env.interp.call("mistrimulti_badge_tick")
    env.interp.call("mistrimulti_menu_title_entered")
    env.frames(5)
    assert env.launcher.cmds[n]["cmd"] == "stop" and env.launcher.session == "none"
    n = len(env.launcher.cmds)
    env.interp.call("mistrimulti_menu_title_entered")
    env.frames(5)
    assert len(env.launcher.cmds) == n
    print("PASS: menu: returning to the title screen stops a running host or join, and sends nothing when idle")


def test_title_entered_stops_a_busy_host():
    env = make()
    env.launcher.script["host"] = [("hosting", 0, "host")]
    env.begin()
    env.tap("Host a game")
    env.frames(30)
    env.tap("Start hosting")
    env.until(lambda: env.screen_text()[0] == "You are hosting")
    env.tap("Start playing")
    env.frames(5)
    assert env.launcher.session == "host"
    n = len(env.launcher.cmds)
    env.launcher.alive = False
    env.frames(60 * 6)
    env.interp.call("mistrimulti_menu_title_entered")
    env.frames(5)
    env.launcher.alive = True
    env.until(lambda: len(env.launcher.cmds) > n, 300)
    assert env.launcher.cmds[n]["cmd"] == "stop" and env.launcher.session == "none", env.launcher.cmds[n:]
    print("PASS: menu: a host that quits to the title while its launcher is busy sending the world still stops hosting")


def test_texts_and_keys():
    env = make()
    for i in range(200):
        env.interp.call("mistrimulti_menu_t", f"line {i}")
    st = env.interp.call("__mistrimulti_menu")
    assert len(st["texts"]) <= 81, len(st["texts"])
    key = env.interp.call("mistrimulti_menu_t", "hello")
    assert env.local(key) == "hello"
    assert env.local("mistrimulti/multiplayer") == "Multiplayer" and env.local("misc_local/cancel") == "misc_local/cancel"
    for key in ("mistrimulti/singleplayer", "mistrimulti/multiplayer", "mistrimulti/continue_world", "mistrimulti/new_world",
                "mistrimulti/opt_hearts_own", "mistrimulti/opt_hearts_shared", "mistrimulti/opt_build_all", "mistrimulti/opt_build_host",
                "mistrimulti/opt_marriage_separate", "mistrimulti/opt_marriage_one"):
        assert 0 < len(env.local(key)) <= 18, (key, env.local(key))
    assert env.local("mistrimulti/continue_world") == "Continue world" and env.local("mistrimulti/new_world") == "New world"
    print("PASS: menu: dynamic texts get their own keys, are bounded, other keys are left to the game, and the popup button labels are short")


def test_failure_never_reaches_the_game():
    env = make()
    env.begin()
    def boom(*a):
        raise gml.GmlError("popup failed")
    env.interp.builtins["MultipleChoicePopup"] = boom
    env.tap("Host a game")
    env.frames(30)
    assert env.errors_logged() and not env.interp.call("__mistrimulti_menu").get("flow")
    assert env.launcher.cmds[-1]["cmd"] == "stop"
    env.logs.clear()
    env = make()
    env.begin()
    env.interp.builtins["save_text_file"] = boom
    env.tap("Host a game")
    env.frames(30)
    env.tap("Start hosting")
    env.frames(30)
    assert env.errors_logged(), env.logs
    print("PASS: menu: popup or file failures are logged and reset the flow; the game is never given an exception")


def badge(env):
    env.interp.call("mistrimulti_netstatus_refresh")
    return env.interp.call("mistrimulti_status_text")


def shown(env):
    nodes = [n for n in env.anchor.nodes if not n["freed"] and not n["stale"] and n["alpha"] == 1 and n["z"] == 900 and n["layer"] == LAYERS["Popup"]]
    assert len(nodes) <= 1, nodes
    return (nodes[0]["text"], nodes[0]["color"]) if nodes else None


GREEN, AMBER, RED = 40 + 200 * 256 + 70 * 65536, 230 + 170 * 256 + 20 * 65536, 220 + 60 * 256 + 50 * 65536


def test_badge():
    env = make()
    env.frames(5)
    b = badge(env)
    assert b["text"].startswith("Multiplayer: Idle") and b["level"] == "idle", b
    t, c = shown(env)
    assert t.startswith("Multiplayer: Idle") and c == AMBER, (t, c)
    assert "helper not running" not in t
    env.files.pop(f"{MOD}/menu/status.json")
    b = badge(env)
    assert b["text"].startswith("Multiplayer off: start from Steam") and b["level"] == "offline", b
    env.interp.call("mistrimulti_badge_tick")
    t, c = shown(env)
    assert t.startswith("Multiplayer off: start from Steam") and c == RED, (t, c)
    assert any("Badge: Multiplayer off: start from Steam" in t and "does not exist" in t for k, t in env.logs), env.logs
    assert any("on screen for the first time" in t for k, t in env.logs)
    env.launcher.publish()
    assert badge(env)["level"] == "idle"
    env.launcher.helper = 0
    env.launcher.publish()
    assert badge(env)["text"] == "Multiplayer off: helper is missing"
    env.launcher.helper = 1
    env.launcher.publish()
    env.files[f"{MOD}/control.json"] = json.dumps({"enabled": True, "mode": "host", "id": 0, "bridge": MOD + "/bridge_0"})
    b = badge(env)
    assert b["text"] == "Multiplayer: Starting..." and not b["online"] and b["level"] == "idle", b
    for i in range(3):
        env.files[f"{MOD}/bridge_0/status.json"] = json.dumps({"running": True, "heartbeat": 1000 + i})
        env.frames(1)
        b = badge(env)
    assert b["text"] == "Multiplayer: Online (hosting)" and b["online"] and b["level"] == "online", b
    env.interp.call("mistrimulti_badge_tick")
    assert shown(env) == ("Multiplayer: Online (hosting)", GREEN), shown(env)
    env.us += 4_000_000
    env.launcher.publish()
    b = badge(env)
    assert b["text"] == "Multiplayer: Offline - helper stopped" and b["why"], b
    env.files[f"{MOD}/control.json"] = json.dumps({"enabled": True, "mode": "join", "id": 2, "bridge": MOD + "/bridge_2"})
    for i, mask in enumerate((0b101, 0b100)):
        env.files[f"{MOD}/bridge_2/status.json"] = json.dumps({"running": True, "heartbeat": 2000 + i, "mask": mask})
        env.frames(1)
        b = badge(env)
        if mask & 1:
            assert b["text"] == "Multiplayer: Online (joined)" and b["online"], b
    assert b["text"] == "Multiplayer: Waiting for the host..." and not b["online"] and b["level"] == "idle", b
    env.files[f"{MOD}/control.json"] = json.dumps({"enabled": False, "mode": "idle", "id": 0, "bridge": ""})
    env.launcher.publish()
    assert badge(env)["level"] == "idle" and badge(env)["text"] == "Multiplayer: Idle - ready"
    env.us += 5_000_000
    assert badge(env)["text"] == "Multiplayer: Offline - launcher stopped"
    env.launcher.state = "stopped"
    env.launcher.publish()
    assert badge(env)["text"] == "Multiplayer: Offline - launcher stopped"
    env.interp.builtins["GAME_VERSION"] = "9.9.9"
    assert "mod needs an update" in badge(env)["text"]
    print("PASS: menu: the badge says Offline (with the reason), Idle or Online in red / amber / green, and logs every change of its text with the reason")


def world_runtime(env, mode, beat, mask):
    env.rt.update(enabled=True, mode=mode, status=GStruct(running=True, mask=mask, heartbeat=beat), status_heartbeat=beat,
                  status_seen_at=env.us, mask=mask)


def test_badge_in_world():
    env = make()
    env.launcher.publish()
    world_runtime(env, "host", 7, 0b11)
    env.frames(70)
    assert shown(env)[0] == "Multiplayer: Online (hosting)" and shown(env)[1] == GREEN, shown(env)
    world_runtime(env, "join", 8, 0b11)
    env.frames(70)
    assert shown(env) == ("Multiplayer: Online (joined)", GREEN), shown(env)
    assert any("Badge: Multiplayer: Online (joined)" in t and "heartbeat 8" in t and "mask 3" in t for k, t in env.logs), env.logs
    world_runtime(env, "join", 9, 0b10)
    env.frames(70)
    assert shown(env) == ("Multiplayer: Joining the host...", AMBER), shown(env)
    world_runtime(env, "join", 9, 0b11)
    env.us += 4_000_000
    env.frames(70)
    assert shown(env) == ("Multiplayer: Offline - connection lost", RED), shown(env)
    world_runtime(env, "host", 12, 0b01)
    env.frames(70)
    assert shown(env)[0] == "Multiplayer: Online (hosting)"
    env.rt.update(status=None, status_seen_at=0, status_heartbeat=-1)
    env.frames(70)
    assert shown(env)[0] == "Multiplayer: Connecting..."
    texts = [t for k, t in env.logs if t.startswith("Badge: ")]
    assert len(texts) >= 6 and all("(" in t and "[" in t for t in texts), texts
    env = make()
    env.rt.update(enabled=False)
    env.interp.builtins["instance_exists"] = lambda o: o != "obj_ari"
    env.frames(3)
    main = [n for n in env.anchor.nodes if n["z"] == 900][0]
    assert main["pos"][1] <= -14, main["pos"]
    env.interp.builtins["instance_exists"] = lambda o: True
    env.frames(3)
    main = [n for n in env.anchor.nodes if n["z"] == 900 and not n["freed"]][0]
    back = [n for n in env.anchor.nodes if n["z"] == 901 and not n["freed"]][0]
    assert main["pos"][1] == -32 and back["pos"] == (main["pos"][0] + 1, main["pos"][1] + 1), (main["pos"], back["pos"])
    print("PASS: menu: in a world the badge reads the event layer's heartbeat and peer mask (Online hosting / joined), is never stale, "
          "and sits above the title screen's copyright line and, in a world, above the toolbar")


def test_badge_on_screen_is_robust():
    env = make()
    env.frames(5)
    assert shown(env) is not None
    mains = [n for n in env.anchor.nodes if n["z"] == 900]
    backs = [n for n in env.anchor.nodes if n["z"] == 901]
    assert len(mains) == len(backs) == 1 and backs[0]["text"] == mains[0]["text"] and backs[0]["color"] == 0
    assert mains[0]["align"] == (ALIGN["RightIn"], ALIGN["BottomIn"]) and mains[0]["pos"][0] < 0 and mains[0]["pos"][1] < 0
    before = len(env.anchor.nodes)
    env.frames(300)
    assert len(env.anchor.nodes) == before
    for free in (True, False):
        env.anchor.rebuild(free=free)
        env.frames(2)
        t = shown(env)
        assert t is not None and t[0].startswith("Multiplayer: Idle"), (free, t)
    env.anchor.rebuild()
    env.rt["room_settled"] = False
    env.frames(5)
    assert shown(env) is None
    env.interp.builtins["instance_exists"] = lambda o: o != "obj_ari"
    env.frames(2)
    assert shown(env) is not None
    env.interp.builtins["instance_exists"] = lambda o: True
    env.anchor.rebuild()
    env.frames(2)
    assert shown(env) is None
    env.rt["room_settled"] = True
    env.frames(2)
    assert shown(env) is not None
    env.interp.builtins["instance_exists"] = lambda o: False
    env.frames(2)
    assert shown(env) is None
    env.interp.builtins["instance_exists"] = lambda o: True
    env.frames(2)
    assert shown(env) is not None
    env = make()
    env.anchor.broken = True
    env.frames(5)
    assert shown(env) is None and not env.errors
    assert any(k == "warn" and "On-screen text 'badge' failed" in t for k, t in env.logs), env.logs
    env.anchor.broken = False
    env.frames(2)
    assert shown(env) is not None
    env = make()
    env.interp.builtins["ANCHOR"] = GStruct()
    env.frames(5)
    assert shown(env) is None
    env.interp.builtins["ANCHOR"] = env.anchor.struct
    del env.interp.builtins["AnchorLayer"]
    env.frames(5)
    assert shown(env) is None
    env = make()

    def boom(*a):
        raise gml.GmlError("no text")
    env.interp.builtins["try_read_json_file"] = boom
    env.interp.call("mistrimulti_badge_tick")
    t = shown(env)
    assert t is not None and t[0] == "Multiplayer: Offline - status unavailable", t
    env = make()
    for _ in range(901):
        env.interp.call("mistrimulti_badge_watchdog")
    assert any("ui.draw_gui hook has not fired" in t for k, t in env.logs)
    env = make()
    env.interp.call("mistrimulti_draw_status", 1)
    for _ in range(901):
        env.interp.call("mistrimulti_badge_watchdog")
    assert not any("ui.draw_gui hook has not fired" in t for k, t in env.logs)
    print("PASS: menu: the badge is a coloured ANCHOR text node with an outline copy; rebuilt after ANCHOR is rebuilt, held during room "
          "changes, hidden outside title / multiplayer worlds, never throws, and the watchdog reports a silent draw hook")


def sp_mp_question(env):
    env.new_game()
    assert env.screen_text()[0] == "Singleplayer or Multiplayer?", env.screen_text()


def at_choose(env):
    sp_mp_question(env)
    env.tap("Multiplayer")
    assert env.screen_text()[0] == "Multiplayer" and labels(env) == ["Host a game", "Join a game", "Cancel"], env.screen_text()


def at_host(env):
    at_choose(env)
    env.tap("Host a game")
    env.frames(30)
    assert env.screen_text()[0] == "Host a game", env.screen_text()


def at_wait_host(env):
    env.launcher.script["host"] = [("idle", 0, "none")] * 400
    at_host(env)
    env.tap("Start hosting")
    env.frames(40)
    assert "Starting" in env.screen_text()[1], env.screen_text()


def at_hosting(env):
    env.launcher.script["host"] = [("hosting", 0, "host")]
    at_host(env)
    env.tap("Start hosting")
    env.until(lambda: env.screen_text()[0] == "You are hosting")


def at_join_list(env):
    env.launcher.hosts = hosts(("100.64.0.9", "DECK", 0), ("192.168.1.30", "PC", 2), ("10.0.0.7", "ROOM", 1))
    at_choose(env)
    env.tap("Join a game")
    env.until(lambda: env.screen_text()[0].startswith("Join a game: pick"))


def at_wait_scan(env):
    env.launcher.script["scan"] = [("scanning", 0, "none")] * 400
    at_choose(env)
    env.tap("Join a game")
    env.frames(40)
    assert "Looking for hosts" in env.screen_text()[1], env.screen_text()


def at_wait_join(env):
    env.launcher.script["join"] = [("joining", 0, "join")] * 400
    at_join_list(env)
    env.tap("DECK")
    env.frames(40)
    assert "Connecting" in env.screen_text()[1], env.screen_text()


def at_downloading(env):
    env.launcher.script["join"] = [("joining", 0, "join"), ("downloading", 0, "join")] + [("downloading", 0, "join")] * 400
    at_join_list(env)
    env.tap("DECK")
    env.until(lambda: "Downloading" in env.screen_text()[1])


def at_error(code):
    def go(env):
        env.launcher.script["join"] = [("error", code, "none")]
        at_join_list(env)
        env.tap("DECK")
        env.until(lambda: env.screen_text()[1] == env.interp.call("mistrimulti_menu_error_text", code))
    return go


def at_text_box(kind):
    def go(env):
        if kind == "host_pass":
            at_host(env)
            env.tap("Set a password")
        elif kind == "ip":
            at_join_list(env)
            env.tap("Type an address")
        elif kind == "password":
            at_join_list(env)
            env.tap("PC")
        else:
            at_join_list(env)
            env.tap("ROOM")
        env.frames(30)
        assert env.top().kind == "input", env.screen_text()
    return go


def at_world_mismatch(env):
    env.launcher.script["join"] = [("joining", 0, "join"), ("ready", 0, "join")]
    env.launcher.hw, env.launcher.dw, env.launcher.hf = 7, 9, 3
    at_join_list(env)
    env.tap("DECK")
    env.until(lambda: "different world" in env.screen_text()[1])


def check_fresh(env, name, stopped):
    env.frames(60)
    sp = env.interp.call("__mistrimulti_savespace")
    assert not env.open_screens(), (name, [env.screen_text()])
    assert env.interp.call("__mistrimulti_menu")["flow"] is None, name
    assert sp["choosing"] is False, (name, "the choosing flag is still set")
    assert env.launcher.session == "none" and env.launcher.state in ("idle", "error"), (name, env.launcher.session, env.launcher.state)
    if stopped:
        assert any(c["cmd"] == "stop" for c in env.launcher.cmds[-2:]), (name, "no stop was sent", env.launcher.cmds[-3:])
    assert not env.entered, name
    env.new_game()
    assert env.screen_text()[0] == "Singleplayer or Multiplayer?", (name, "New Game does nothing", env.open_screens())
    env.tap("Multiplayer")
    assert env.screen_text()[0] == "Multiplayer", name
    env.tap("Cancel")
    env.frames(30)
    assert not env.open_screens() and sp["choosing"] is False, name
    env.load_game()
    assert env.screen_text()[0] == "Singleplayer or Multiplayer?", (name, "Load Game does nothing")
    env.top().close()
    env.frames(30)
    assert sp["choosing"] is False, name


def test_every_cancel_path_resets_and_can_restart():
    screens = [
        ("question", sp_mp_question, [("escape", False)]),
        ("choose", at_choose, [("Cancel", False), ("escape", False)]),
        ("host", at_host, [("escape", False), ("Back,Cancel", False)]),
        ("wait for the host to start", at_wait_host, [("Cancel", True), ("escape", True)]),
        ("hosting", at_hosting, [("Stop hosting", True), ("escape", True)]),
        ("host list", at_join_list, [("Cancel", False), ("escape", False)]),
        ("looking for hosts", at_wait_scan, [("Cancel", True), ("escape", True)]),
        ("connecting", at_wait_join, [("Cancel", True), ("escape", True)]),
        ("downloading", at_downloading, [("Cancel", True), ("escape", True)]),
        ("wrong password", at_error(21), [("Close", True), ("escape", True)]),
        ("host unreachable", at_error(4), [("Close", True), ("escape", True)]),
        ("world not saved yet", at_error(48), [("Close", True), ("escape", True)]),
        ("world changed", at_world_mismatch, [("Close", True), ("escape", True)]),
        ("password box", at_text_box("password"), [("dismiss,Cancel", False), ("dismiss,escape", False)]),
        ("room box", at_text_box("room"), [("dismiss,Cancel", False), ("dismiss,escape", False)]),
        ("address box", at_text_box("ip"), [("dismiss,Cancel", False), ("dismiss,escape", False)]),
        ("host password box", at_text_box("host_pass"), [("dismiss,escape", False), ("dismiss,Back,Cancel", False)]),
    ]
    walked = 0
    for name, reach, leaves in screens:
        for leave, stopped in leaves:
            env = make()
            env.rt.update()
            label = f"{name} / {leave}"
            reach(env)
            for step in leave.split(","):
                if step == "escape":
                    env.top().close()
                elif step == "dismiss":
                    env.dismiss_input()
                    env.frames(60)
                    assert env.open_screens(), (label, "no screen after closing the text box")
                else:
                    env.tap(step)
                env.frames(30)
            check_fresh(env, label, stopped)
            walked += 1
    env = make()
    at_error(21)(env)
    env.tap("Try again")
    env.frames(30)
    assert env.top().kind == "input"
    env.dismiss_input()
    env.frames(60)
    env.top().close()
    check_fresh(env, "password retry dismissed", False)
    for _ in range(3):
        env.launcher.script["host"] = [("hosting", 0, "host")]
        at_hosting(env)
        env.tap("Stop hosting")
        check_fresh(env, "repeated host", True)
        walked += 1
    print(f"PASS: menu: {walked + 1} ways out of every host / join screen (Cancel, Close, Back, Escape, a closed text box) leave nothing behind, "
          "stop the session where one was started, and New Game and Load Game work again")


def test_stuck_flags_heal_themselves():
    env = make()
    sp_mp_question(env)
    env.top().close()
    assert env.interp.call("__mistrimulti_savespace")["choosing"] is True
    env.new_game()
    assert env.screen_text()[0] == "Singleplayer or Multiplayer?", "New Game must work right after Escape"
    env = make()
    env.interp.call("__mistrimulti_savespace")["choosing"] = True
    env.frames(3)
    env.new_game()
    assert env.screen_text()[0] == "Singleplayer or Multiplayer?"
    env = make()
    env.launcher.script["host"] = [("hosting", 0, "host")]
    at_hosting(env)
    env.top().close()
    env.new_game()
    assert env.screen_text()[0] == "Singleplayer or Multiplayer?" and env.interp.call("__mistrimulti_menu")["flow"] is None
    env.frames(30)
    assert env.launcher.cmds[-1]["cmd"] == "stop" and env.launcher.session == "none", "the session of the dead flow is stopped"
    env = make()
    env.begin()
    env.interp.call("__mistrimulti_menu")["flow"]["popup"] = None
    env.frames(5)
    assert env.interp.call("__mistrimulti_menu")["flow"] is None and env.interp.call("__mistrimulti_savespace")["choosing"] is False
    env = make()
    env.begin()
    env.interp.call("__mistrimulti_savespace")["choosing"] = False
    env.interp.call("__mistrimulti_menu")["flow"]["popup"] = None
    env.frames(150)
    assert env.interp.call("__mistrimulti_menu")["flow"] is not None
    env.frames(60)
    assert env.interp.call("__mistrimulti_menu")["flow"] is None and env.launcher.cmds[-1]["cmd"] == "stop"
    env = make()
    env.launcher.script["host"] = [("hosting", 0, "host")]
    at_hosting(env)
    first = env.top()
    env.begin()
    env.frames(30)
    assert first.closed and env.screen_text()[0] == "Multiplayer" and env.launcher.cmds[-1]["cmd"] == "stop", env.launcher.cmds[-2:]
    env = make()
    env.launcher.state, env.launcher.session = "hosting", "host"
    env.launcher.publish()
    env.frames(70)
    env.begin()
    env.tap("Cancel")
    env.frames(30)
    assert env.launcher.cmds[-1]["cmd"] == "stop" and env.launcher.session == "none", env.launcher.cmds
    env = make()

    def boom(*a):
        raise gml.GmlError("popup failed")
    env.interp.builtins["MultipleChoicePopup"] = boom
    env.new_game()
    assert env.interp.call("__mistrimulti_savespace")["choosing"] is False and env.title_calls == [("enter_game", env.title_calls[0][1])]
    print("PASS: menu: a stale choosing flag, a flow whose popup was closed by the game and a flow with nothing on screen all heal; New Game works")


def test_text_box_back_and_escape():
    for way in ("Back", "escape"):
        for kind, home in (("ip", "Join a game: pick a host"), ("host_pass", "Host a game")):
            env = make()
            at_text_box(kind)(env)
            box = env.top()
            assert box.glyph["control"] is None and box.glyph["input"] == 9, "the controller's back button works in the box"
            box.box["text"] = "half typed"
            if way == "Back":
                env.tap("Back")
            else:
                env.escape = True
                env.frames(1)
                env.escape = False
                assert box.closed
                env.submit(box)
            env.frames(60)
            assert env.screen_text()[0] == home, (way, kind, env.screen_text())
            assert env.interp.call("__mistrimulti_menu")["flow"]["pass"] == ""
    print("PASS: menu: Back and Escape leave a text box without using what was typed")


def test_host_password_can_be_removed():
    env = make()
    at_text_box("host_pass")(env)
    env.type("oops")
    env.frames(30)
    assert labels(env) == ["Start hosting", "Change the password", "Remove the password", "Back"], labels(env)
    env.tap("Remove")
    env.frames(30)
    assert labels(env) == ["Start hosting", "Set a password (optional)", "Back"], labels(env)
    env.launcher.script["host"] = [("hosting", 0, "host")]
    env.tap("Start hosting")
    env.until(lambda: env.screen_text()[0] == "You are hosting")
    assert "password" not in env.launcher.cmds[-1], env.launcher.cmds[-1]
    print("PASS: menu: a host password can be removed again")


def test_long_text_fits_the_box_in_every_language():
    env = make()
    env.char_limit = 6
    env.launcher.script["join"] = [("joining", 0, "join")] * 400
    at_text_box("ip")(env)
    env.type("100.101.102.103")
    env.frames(40)
    assert env.launcher.cmds[-1].get("host") == "100.101.102.103", (env.launcher.cmds[-1], env.screen_text())
    print("PASS: menu: an address can be typed in a language whose text boxes are short")


def test_unanswered_typed_address_is_kept():
    env = make()
    at_text_box("ip")(env)
    env.launcher.script["join"] = [("error", 4, "none")]
    env.type("100.101.102.103")
    env.until(lambda: "did not answer" in env.screen_text()[1])
    env.tap("Try again")
    env.frames(30)
    assert env.top().kind == "input" and env.top().box["text"] == "100.101.102.103", env.screen_text()
    sent = len(env.launcher.cmds)
    env.type(env.top().box["text"])
    env.until(lambda: len(env.launcher.cmds) > sent)
    assert env.launcher.cmds[-1]["cmd"] == "join" and env.launcher.cmds[-1]["host"] == "100.101.102.103", env.launcher.cmds[-1]
    env = make()
    at_error(4)(env)
    sent = len(env.launcher.cmds)
    env.tap("Try again")
    env.until(lambda: len(env.launcher.cmds) > sent)
    assert env.launcher.cmds[-1]["cmd"] == "scan", "a host from the list is searched again"
    print("PASS: menu: Try again after an unanswered typed address shows it again, ready to correct or send")


def test_host_rows_widen_the_list():
    env = make()
    env.anchor.struct["width_for_text_container"] = lambda text, pad=8: 6 * len(text) + pad
    env.launcher.hosts = hosts(("192.168.178.101", "DESKTOP-4F7K2QX", 2))
    at_choose(env)
    env.tap("Join a game")
    env.until(lambda: env.screen_text()[0].startswith("Join a game: pick"))
    assert env.top().plate["w"] - 16 >= 6 * len(labels(env)[0]), (env.top().plate["w"], labels(env)[0])
    print("PASS: menu: the host list is as wide as its longest row")


def at_title(env):
    title = GStruct(type=1, menu_target=1, top_menu=None, close_requested=False)
    env.interp.builtins["Menu"] = GStruct(Title=1, Load=3)
    env.loading = False
    env.interp.builtins["LOAD_SEQUENCE"] = GStruct(is_active=lambda: env.loading)
    env.anchor.struct["popup_is_open"] = lambda: bool(env.open_screens())
    env.interp.functions["mistrimulti_title_mp_button_tick"] = lambda: None
    sp = env.interp.call("__mistrimulti_savespace")
    sp["title_menu"] = title
    return title


def host_until_playing(env, kind):
    env.files[f"{MOD}/control.json"] = json.dumps({"enabled": True, "mode": "host"})
    env.launcher.script["host"] = [("hosting", 0, "host")]
    env.begin(kind, "STATE")
    env.tap("Host a game")
    env.frames(20)
    env.tap("Start hosting")
    env.until(lambda: env.screen_text()[0] == "You are hosting")
    env.tap("Start playing")


def test_back_on_the_title_ends_multiplayer():
    def gone(env, sp, where):
        env.frames(60)
        assert sp["active"] is False, (where, "Continue would open a multiplayer world")
        assert env.launcher.cmds[-1]["cmd"] == "stop" and env.launcher.session == "none", (where, env.launcher.cmds)
        assert env.rt["enabled"] is False
        sent = len(env.launcher.cmds)
        env.frames(200)
        assert len(env.launcher.cmds) == sent, (where, "stop is sent once")

    def kept(env, sp, where, frames=300):
        env.frames(frames)
        assert sp["active"] is True and env.launcher.session == "host", (where, "a host who is still choosing was sent out")

    steps = ["Multiplayer world", "Hearts with villagers", "Marrying a villager", "Furniture and buildings"]
    picks = ["New world", "Own", "Separate", "Everyone"]
    for leave_at in range(len(steps) + 1):
        env = make()
        env.interp.load((GML_DIR / "MistriMultiHearts.gml").read_text(encoding="utf-8"), "MistriMultiHearts.gml")
        at_title(env)
        sp = real_space(env, [7])
        host_until_playing(env, "new")
        for i, step in enumerate(steps):
            kept(env, sp, step)
            assert env.screen_text()[0] == step, env.screen_text()
            if i == leave_at:
                env.top().close()
                gone(env, sp, step)
                break
            if i == len(steps) - 1:
                env.loading = True
            env.tap(picks[i])
        else:
            assert env.title_calls == [("enter_game", "STATE")], env.title_calls
            kept(env, sp, "loading")
            sp["title_menu"]["close_requested"] = True
            env.loading = False
            kept(env, sp, "in the world")
    env = make()
    title = at_title(env)
    sp = real_space(env, [7])
    sp["orig_transition_to"] = lambda target: title.update(menu_target=target)
    host_until_playing(env, "load")
    kept(env, sp, "the load menu opens", 30)
    title["top_menu"] = GStruct()
    kept(env, sp, "in the load menu")
    title["menu_target"] = 1
    kept(env, sp, "the load menu closes", 10)
    title["top_menu"] = None
    gone(env, sp, "back from the load menu")
    print("PASS: menu: backing out to the title ends the session and brings the solo saves back; choosing and loading are left alone")


def test_mutation_probe_cancel():
    env = make()
    at_hosting(env)
    env.top().close()
    env.frames(5)
    assert env.interp.call("__mistrimulti_menu")["flow"] is None and env.launcher.cmds[-1]["cmd"] == "stop"
    print("PASS: menu: Escape on the hosting screen stops hosting at once")


def test_world_check_before_entering():
    for hw, hf, dw in ((7, 3, 7), (0, 0, 9), (0, 0, 0), (9, 1, 0)):
        env = make()
        env.launcher.hw, env.launcher.hf, env.launcher.dw = hw, hf, dw
        env.launcher.hosts = hosts(("100.64.0.9", "DECK", 0))
        env.launcher.script["join"] = [("joining", 0, "join"), ("ready", 0, "join")]
        env.begin("new", "S")
        env.tap("Join a game")
        env.until(lambda: env.screen_text()[0].startswith("Join a game"))
        env.tap("DECK")
        env.until(lambda: env.entered)
        assert env.entered == [("new", "S")], (hw, hf, dw)
    env = make()
    env.launcher.hw, env.launcher.hf, env.launcher.dw = 31337, 3, 7
    env.launcher.hosts = hosts(("100.64.0.9", "DECK", 0))
    env.launcher.script["join"] = [("joining", 0, "join"), ("ready", 0, "join")]
    env.begin("new", "S")
    env.tap("Join a game")
    env.until(lambda: env.screen_text()[0].startswith("Join a game"))
    env.tap("DECK")
    env.until(lambda: "different world" in env.screen_text()[1])
    assert not env.entered and env.launcher.session == "none", (env.entered, env.launcher.session)
    assert any("host plays world 31337" in t for k, t in env.logs)
    joins = len([c for c in env.launcher.cmds if c["cmd"] == "join"])
    env.launcher.hw, env.launcher.dw = 31337, 31337
    env.launcher.script["join"] = [("joining", 0, "join"), ("ready", 0, "join")]
    env.tap("Try again")
    env.until(lambda: env.entered)
    assert len([c for c in env.launcher.cmds if c["cmd"] == "join"]) == joins + 1
    assert [c for c in env.launcher.cmds if c["cmd"] == "join"][-1]["host"] == "100.64.0.9"
    text = env.interp.call("mistrimulti_menu_error_text", 48)
    assert text == "The host has started a new world but has not saved it yet. Ask them to sleep or save once, then press Join again.", text
    env = make()
    env.launcher.hosts = hosts(("100.64.0.9", "DECK", 0))
    env.launcher.script["join"] = [("joining", 0, "join"), ("error", 48, "none")]
    env.begin("new", "S")
    env.tap("Join a game")
    env.until(lambda: env.screen_text()[0].startswith("Join a game"))
    env.tap("DECK")
    env.until(lambda: "not saved it yet" in env.screen_text()[1])
    assert labels(env) == ["Close", "Try again"] and not env.entered
    env.launcher.script["join"] = [("joining", 0, "join"), ("ready", 0, "join")]
    env.launcher.hw = env.launcher.dw = 5
    env.tap("Try again")
    env.until(lambda: env.entered)
    env = make()
    env.launcher.hosts = hosts(("10.0.0.1", "SAVED", 12), ("10.0.0.2", "FRESH", 4), ("10.0.0.3", "OLD", 0), ("10.0.0.4", "PW", 6))
    env.begin()
    env.tap("Join a game")
    env.until(lambda: env.screen_text()[0].startswith("Join a game"))
    opts = labels(env)
    assert opts[:4] == ["SAVED  10.0.0.1", "FRESH  10.0.0.2  [new world, not saved]", "OLD  10.0.0.3", "PW  10.0.0.4  [password]  [new world, not saved]"], opts
    print("PASS: menu: a guest enters only when the downloaded world is the world the host plays; an unsaved host world and a world that "
          "changed are explained in plain words and can be retried")


def host_game(env, id=123456):
    env.interp.builtins["Game"]["unique_identifier"] = id
    env.rt.update(enabled=True, mode="host", player_ready=True, world_key="host_uid_" + str(id), mask=1, peers=GArray([None] * 8))


def test_host_publishes_its_world():
    env = make()
    env.files.pop(f"{MOD}/menu/world.txt", None)
    env.rt.update(enabled=True, mode="host", player_ready=False, world_key="")
    env.frames(5)
    assert f"{MOD}/menu/world.txt" not in env.files, "nothing is published before the world is loaded"
    host_game(env, 123456)
    env.frames(2)
    assert env.files[f"{MOD}/menu/world.txt"] == "id=123456\n", env.files.get(f"{MOD}/menu/world.txt")
    assert f"{MOD}/menu/world.tmp" not in env.files, "written with a temporary file and renamed"
    writes = []
    real = env.save
    env.interp.builtins["save_text_file"] = lambda path, text: (writes.append(path), real(path, text))[1]
    env.frames(300)
    assert writes == [], writes
    env.interp.call("mistrimulti_menu_title_entered")
    host_game(env, 777)
    env.frames(2)
    assert env.files[f"{MOD}/menu/world.txt"] == "id=777\n"
    env.interp.call("mistrimulti_menu_title_entered")
    host_game(env, 888)
    state = {"fail": True}

    def flaky(path, text):
        if state["fail"]:
            raise gml.GmlError("disk full")
        return real(path, text)
    env.interp.builtins["save_text_file"] = flaky
    env.frames(10)
    assert env.files[f"{MOD}/menu/world.txt"] == "id=777\n"
    state["fail"] = False
    env.frames(200)
    assert env.files[f"{MOD}/menu/world.txt"] == "id=888\n"
    for bad in (0, -5, 2147483648, "12", None):
        env2 = make()
        host_game(env2, 5)
        env2.interp.builtins["Game"]["unique_identifier"] = bad
        env2.frames(5)
        assert f"{MOD}/menu/world.txt" not in env2.files, bad
    env3 = make()
    host_game(env3, 5)
    env3.rt["mode"] = "join"
    env3.frames(5)
    assert f"{MOD}/menu/world.txt" not in env3.files
    print("PASS: menu: a host tells its launcher which world it plays (once per world, retried when the write fails, never a bad id, never a guest)")


def test_guest_notices_another_world():
    env = make()
    env.interp.builtins["Game"]["unique_identifier"] = 7
    env.rt.update(enabled=True, mode="join", mask=1, peers=GArray([GStruct(world="hostuid_9", epoch="e")] + [None] * 7))
    env.frames(3)
    assert env.rt["world_mismatch"] is True, "the host plays world 9, this game loaded world 7"
    env.rt["peers"][0] = GStruct(world="hostuid_7", epoch="e")
    env.frames(3)
    assert env.rt["world_mismatch"] is False
    for peer in (GStruct(world="", epoch="e"), GStruct(world="nounderscore", epoch="e"), GStruct(world="x_12ab", epoch="e"), None):
        env.rt["peers"][0] = peer
        env.frames(3)
        assert env.rt["world_mismatch"] is False, peer
    env.rt["peers"][0] = GStruct(world="hostuid_9", epoch="e")
    env.rt["mask"] = 0
    env.frames(3)
    assert env.rt["world_mismatch"] is False
    env.rt["mask"] = 1
    env.rt["enabled"] = False
    env.frames(3)
    assert env.rt["world_mismatch"] is False
    assert env.interp.call("mistrimulti_world_key_id", "steam_76561_0123_4242") == "4242"
    assert env.interp.call("mistrimulti_world_key_id", "none") == "" and env.interp.call("mistrimulti_world_key_id", 5) == ""
    print("PASS: menu: a guest notices that the host plays another world than the downloaded one (and nothing else)")


class SaveWorld:

    def __init__(self, env):
        self.env = env
        self.fsm_state = "Default"
        self.saves, self.states, self.sequences = [], [], []
        self.open_popup = False
        self.save_fails = False
        self.running_scene = False
        self.at_home = True
        self.loading = False
        me = self
        fsm = GStruct(current_state_id=lambda: me.fsm_state, change_state=lambda s: (me.states.append(s), me.__setattr__("fsm_state", s))[0])
        b = env.interp.builtins
        b.update(ARI=GStruct(save_position=None), obj_ari=GStruct(fsm=fsm, x=10, y=20), CURRENT_LOCATION_ID=3,
                 PlayerState=GStruct(Default="Default", Dummy="Dummy"), FADE_SPEED_TRANSITION=30,
                 CLOCK=GStruct(time_stopped=True), MIST=GStruct(is_running=lambda: me.running_scene),
                 LOAD_SEQUENCE=GStruct(is_active=lambda: me.loading, start=lambda key, fn, args, fade: me.sequences.append((key, fn))),
                 LocationPosition=lambda loc, pos: GStruct(loc=loc, pos=pos), Vec2=lambda x, y: (x, y),
                 is_home_location=lambda loc: me.at_home,
                 exact_save_path=lambda ident, manual, other=None: f"saves/game-{ident}-autosave.sav", save_game=self.save)
        env.anchor.struct["popup_is_open"] = lambda: me.open_popup

    def save(self, path):
        if self.save_fails:
            raise gml.GmlError("save failed")
        self.saves.append(path)
        self.env.files[path] = "saved"


def test_new_world_is_saved_early():
    env = make()
    w = SaveWorld(env)
    sp = env.interp.call("__mistrimulti_savespace")
    host_game(env, 4242)
    env.frames(200)
    assert w.sequences == [] and w.saves == []
    sp["new_world"] = True
    for blocker, set_it, clear_it in (("scene", lambda: setattr(w, "running_scene", True), lambda: setattr(w, "running_scene", False)),
                                      ("popup", lambda: setattr(w, "open_popup", True), lambda: setattr(w, "open_popup", False)),
                                      ("loading", lambda: setattr(w, "loading", True), lambda: setattr(w, "loading", False)),
                                      ("away from home", lambda: setattr(w, "at_home", False), lambda: setattr(w, "at_home", True)),
                                      ("not in control", lambda: setattr(w, "fsm_state", "Cutscene"), lambda: setattr(w, "fsm_state", "Default"))):
        set_it()
        env.frames(200)
        assert w.sequences == [], blocker
        clear_it()
    env.frames(70)
    assert len(w.sequences) == 1 and w.sequences[0][0] == "misc_local/saving", w.sequences
    assert w.states == ["Dummy"], "the player is held still while the game saves"
    env.frames(300)
    assert len(w.sequences) == 1, "one attempt only"
    env.interp.call_value(w.sequences[0][1], [], 0)
    assert w.saves == ["saves/game-4242-autosave.sav"], w.saves
    assert w.states == ["Dummy", "Default"] and env.notes[-1] == "MistriaMulti: your world is saved. Friends can join now."
    assert env.interp.builtins["ARI"]["save_position"] is not None
    env.frames(400)
    assert len(w.sequences) == 1 and len(w.saves) == 1, "the player is in control again: still only one save"
    env2 = make()
    w2 = SaveWorld(env2)
    w2.save_fails = True
    env2.interp.call("__mistrimulti_savespace")["new_world"] = True
    host_game(env2, 55)
    env2.frames(80)
    result = env2.interp.call_value(w2.sequences[0][1], [], 0)
    assert result is True and w2.states[-1] == "Default" and "could not be saved" in env2.notes[-1], (result, env2.notes)
    quiet = make()
    wq = SaveWorld(quiet)
    quiet.interp.builtins["save_game"] = lambda path: None
    quiet.interp.call("__mistrimulti_savespace")["new_world"] = True
    host_game(quiet, 56)
    quiet.frames(80)
    quiet.interp.call_value(wq.sequences[0][1], [], 0)
    assert "could not be saved" in quiet.notes[-1], ("a failed save the game only shows in its own popup", quiet.notes)
    env3 = make()
    w3 = SaveWorld(env3)
    env3.interp.call("__mistrimulti_savespace")["new_world"] = True
    host_game(env3, 66)
    env3.interp.builtins["save_text_file"] = lambda p, t: (_ for _ in ()).throw(gml.GmlError("no disk"))
    env3.frames(200)
    assert w3.sequences == [], "the world note comes first"
    env3.rt["mode"] = "join"
    env3.frames(200)
    assert w3.sequences == []
    env4 = make()
    w4 = SaveWorld(env4)
    w4.running_scene = True
    env4.interp.call("__mistrimulti_savespace")["new_world"] = True
    host_game(env4, 77)
    env4.frames(60 * 100)
    assert env4.notes == [], "not before two minutes"
    env4.frames(60 * 40)
    assert len(env4.notes) == 1 and "not saved yet" in env4.notes[0] and "Sleep or save" in env4.notes[0], env4.notes
    env4.frames(60 * 60)
    assert len(env4.notes) == 1
    print("PASS: menu: a NEW host world is saved once, as soon as the player is in control at home, through the game's own save; the host is told "
          "in plain words; a continued world, a guest or a busy player is left alone")


def test_only_a_new_world_is_marked():
    env = make()
    env.interp.functions["mistrimulti_world_options_default"] = lambda: GStruct(hearts="own")
    env.interp.functions["mistrimulti_world_options_pending"] = lambda *a: GStruct(hearts="own")
    sp = env.interp.call("__mistrimulti_savespace")
    env.interp.functions["mistrimulti_savespace_host_world"] = lambda: GStruct(path="old")
    env.interp.builtins["LoadState"] = GStruct(Load=lambda w: ("load", w["path"]))
    env.interp.call("mistrimulti_savespace_host_choice", True, "STATE")
    assert sp["new_world"] is False and env.title_calls == [("enter_game", ("load", "old"))], (sp["new_world"], env.title_calls)
    env.interp.call("mistrimulti_world_options_hearts", "own", "STATE")
    assert sp["new_world"] is False and sp["later"]["fn"].name == "mistrimulti_world_options_ask_marriage"
    env.interp.call("mistrimulti_world_options_marriage", "separate", "STATE")
    assert sp["new_world"] is False and sp["later"]["fn"].name == "mistrimulti_world_options_ask_build"
    env.interp.call("mistrimulti_world_options_build", "host", "STATE")
    assert sp["new_world"] is True and env.title_calls[-1] == ("enter_game", "STATE")
    print("PASS: menu: only a NEW host world is marked for the early save; Continue world is not")


def test_title_entered_forgets_the_world_state():
    env = make()
    w = SaveWorld(env)
    env.interp.call("__mistrimulti_savespace")["new_world"] = True
    host_game(env, 1)
    env.frames(80)
    assert len(w.sequences) == 1
    sp = env.interp.call("__mistrimulti_savespace")
    sp["choosing"] = True
    env.interp.call("mistrimulti_title_entered", GStruct())
    assert sp["new_world"] is False and sp["choosing"] is False
    m = env.interp.call("__mistrimulti_menu")
    assert m["published"] == "" and m["save_tried"] is False
    print("PASS: menu: the title screen clears the published-world and early-save state")


def e2e(launcher, helper, fake):
    import tempfile
    import shutil
    import subprocess

    def sandbox():
        root = Path(tempfile.mkdtemp(prefix="menutest-"))
        for d in ("bin", "game", "home"):
            (root / d).mkdir()
        shutil.copy(launcher, root / "bin" / "mistrimulti-launcher")
        shutil.copy(helper, root / "bin" / "mistrimulti-helper-linux")
        shutil.copy(fake, root / "game" / "FieldsOfMistria")
        for f in list((root / "bin").iterdir()) + list((root / "game").iterdir()):
            f.chmod(0o755)
        mod = root / "data" / "mod_data" / "mistrimulti"
        (root / "data" / "saves").mkdir(parents=True)
        mod.mkdir(parents=True)
        return root, mod

    def start(root, extra_env=None):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("XDG_", "STEAM_", "MISTRIMULTI_", "MM_"))}
        env.update(HOME=str(root / "home"), MISTRIMULTI_DATA_DIR=str(root / "data"))
        env.update(extra_env or {})
        return subprocess.Popen([str(root / "bin" / "mistrimulti-launcher"), "--steam", str(root / "game" / "FieldsOfMistria"), "--slow"],
                                cwd=root / "game", env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    host_root, host_mod = sandbox()
    guest_root, guest_mod = sandbox()
    (host_root / "data" / "multiplayer" / "saves").mkdir(parents=True)
    (host_root / "data" / "multiplayer" / "saves" / "game-7-autosave.sav").write_bytes(b"THE HOSTS WORLD" * 400)
    procs = []
    try:
        procs.append(start(host_root))
        procs.append(start(guest_root, {"MISTRIMULTI_SCAN_EXTRA": "127.0.0.1"}))
        for mod in (host_mod, guest_mod):
            end = time.monotonic() + 15
            while not (mod / "menu" / "status.json").exists() and time.monotonic() < end:
                time.sleep(0.1)
            assert (mod / "menu" / "status.json").exists(), "launcher did not publish a status"
        h = Env(disk=host_mod)
        h.begin("new", "S")
        h.tap("Host a game")
        h.frames(20)
        h.tap("Set a password")
        h.frames(20)
        h.type("tops3cret")
        h.frames(20)
        h.tap("Start hosting")
        assert h.wait_for(lambda: h.screen_text()[0] == "You are hosting", 20), "host screen never appeared"
        h.tap("Start playing")
        h.frames(5)
        assert h.entered == [("new", "S")]
        assert json.loads((host_mod / "control.json").read_text())["mode"] == "host"
        g = Env(disk=guest_mod)
        g.begin("new", "G")
        g.tap("Join a game")
        assert g.wait_for(lambda: g.screen_text()[0].startswith("Join a game"), 30), "no host list"
        title, _, opts = g.screen_text()
        assert title == "Join a game: pick a host" and "[password]" in opts[0] and "127.0.0.1" in opts[0], (title, opts)
        g.tap("127.0.0.1")
        g.frames(20)
        assert g.top().kind == "input"
        g.type("not-the-password")
        assert g.wait_for(lambda: "Wrong password" in g.screen_text()[1], 40), "no wrong-password message"
        g.tap("Try again")
        g.frames(20)
        g.type("tops3cret")
        g.wait_for(lambda: bool(g.entered), 40)
        assert g.entered == [("new", "G")], (g.entered, g.screen_text() if g.open_screens() else "")
        world = guest_root / "data" / "multiplayer" / "saves" / "game-7-autosave.sav"
        assert world.read_bytes() == b"THE HOSTS WORLD" * 400, "world not downloaded"
        ctl = json.loads((guest_mod / "control.json").read_text())
        assert ctl["enabled"] is True and ctl["mode"] == "join" and 1 <= ctl["id"] <= 7, ctl
        g.frames(70)
        g.interp.call("mistrimulti_menu_title_entered")
        g.frames(20)
        end = time.monotonic() + 15
        while time.monotonic() < end and json.loads((guest_mod / "control.json").read_text())["enabled"]:
            g.frames(1); time.sleep(0.05)
        assert json.loads((guest_mod / "control.json").read_text())["enabled"] is False
        h.interp.call("mistrimulti_netstatus_refresh")
        h.frames(1)
        time.sleep(1.2)
        h.interp.call("mistrimulti_netstatus_refresh")
        h.us = h.get_timer()
        text = h.interp.call("mistrimulti_status_text")["text"]
        assert text.startswith("Multiplayer: Online"), text
        print("PASS: menu end to end: the GML menu hosts with a password, a second player scans, is refused with a wrong password, "
              "joins with the right one, downloads the world and leaves; the real launcher, helper and badge agree")
    finally:
        for p in procs:
            p.terminate()
        for p in procs:
            try:
                p.communicate(timeout=30)
            except Exception:
                p.kill()
        shutil.rmtree(host_root, ignore_errors=True)
        shutil.rmtree(guest_root, ignore_errors=True)


def e2e_world(launcher, helper, fake):
    import tempfile
    import shutil
    import subprocess

    def sandbox():
        root = Path(tempfile.mkdtemp(prefix="menuworld-"))
        for d in ("bin", "game", "home"):
            (root / d).mkdir()
        shutil.copy(launcher, root / "bin" / "mistrimulti-launcher")
        shutil.copy(helper, root / "bin" / "mistrimulti-helper-linux")
        (root / "game" / "FieldsOfMistria").write_text("#!/bin/sh\nsleep 120\n")
        for f in list((root / "bin").iterdir()) + list((root / "game").iterdir()):
            f.chmod(0o755)
        mod = root / "data" / "mod_data" / "mistrimulti"
        (root / "data" / "saves").mkdir(parents=True)
        mod.mkdir(parents=True)
        return root, mod

    def start(root, extra_env=None):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("XDG_", "STEAM_", "MISTRIMULTI_", "MM_"))}
        env.update(HOME=str(root / "home"), MISTRIMULTI_DATA_DIR=str(root / "data"))
        env.update(extra_env or {})
        return subprocess.Popen([str(root / "bin" / "mistrimulti-launcher"), "--steam", str(root / "game" / "FieldsOfMistria")],
                                cwd=root / "game", env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    host_root, host_mod = sandbox()
    guest_root, guest_mod = sandbox()
    saves = host_root / "data" / "multiplayer" / "saves"
    saves.mkdir(parents=True)
    (saves / "game-7-autosave.sav").write_bytes(b"WORLD SEVEN " * 300)
    (saves / "game-8-autosave.sav").write_bytes(b"WORLD EIGHT " * 300)
    os.utime(saves / "game-7-autosave.sav", (1_700_000_000, 1_700_000_000))
    os.utime(saves / "game-8-autosave.sav", (1_700_000_900, 1_700_000_900))
    procs = []
    try:
        procs.append(start(host_root))
        procs.append(start(guest_root, {"MISTRIMULTI_SCAN_EXTRA": "127.0.0.1"}))
        for mod in (host_mod, guest_mod):
            end = time.monotonic() + 15
            while not (mod / "menu" / "status.json").exists() and time.monotonic() < end:
                time.sleep(0.1)
            assert (mod / "menu" / "status.json").exists(), "launcher did not publish a status"
        h = Env(disk=host_mod)
        h.begin("new", "S")
        h.tap("Host a game")
        h.frames(20)
        h.tap("Start hosting")
        assert h.wait_for(lambda: h.screen_text()[0] == "You are hosting", 20), "host screen never appeared"
        h.tap("Start playing")
        h.frames(5)
        host_game(h, 7)
        assert h.wait_for(lambda: (host_mod / "menu" / "world.txt").exists(), 5), "the host mod did not publish its world"
        assert (host_mod / "menu" / "world.txt").read_text() == "id=7\n"

        def join(env_guest, saved=True):
            env_guest.begin("new", "G")
            env_guest.tap("Join a game")
            assert env_guest.wait_for(lambda: env_guest.screen_text()[0].startswith("Join a game"), 30), "no host list"
            title, _, opts = env_guest.screen_text()
            assert title == "Join a game: pick a host" and ("[new world" not in opts[0]) == saved, (title, opts)
            env_guest.tap("127.0.0.1")
            env_guest.wait_for(lambda: bool(env_guest.entered) or "Try again" in str(env_guest.screen_text()[2]), 40)

        g = Env(disk=guest_mod)
        join(g)
        assert g.entered == [("new", "G")], (g.entered, g.screen_text() if g.open_screens() else "")
        saved = guest_root / "data" / "multiplayer" / "saves"
        assert (saved / "game-7-autosave.sav").read_bytes() == b"WORLD SEVEN " * 300 and not (saved / "game-8-autosave.sav").exists(), \
            "the guest must get the world the host plays, not the newest save"
        g.interp.call("mistrimulti_menu_title_entered")
        g.frames(30)
        time.sleep(2)
        host_game(h, 99)
        assert h.wait_for(lambda: (host_mod / "menu" / "world.txt").read_text() == "id=99\n", 5)
        g2 = Env(disk=guest_mod)
        end = time.monotonic() + 40
        while time.monotonic() < end:
            g2.screens.clear()
            join(g2, saved=False)
            if g2.open_screens() and "not saved it yet" in g2.screen_text()[1]:
                break
            if g2.open_screens() and "is full" in g2.screen_text()[1]:
                g2.tap("Close")
                time.sleep(2)
        assert not g2.entered and g2.open_screens(), g2.entered
        body = g2.screen_text()[1]
        assert body == "The host has started a new world but has not saved it yet. Ask them to sleep or save once, then press Join again.", body
        assert not (saved / "game-99-autosave.sav").exists()
        (saves / "game-99-autosave.sav").write_bytes(b"BRAND NEW WORLD " * 100)
        for _ in range(12):
            if g2.entered:
                break
            if g2.open_screens() and g2.screen_text()[0].startswith("Join a game"):
                g2.tap("127.0.0.1")
            elif g2.open_screens() and "Try again" in g2.screen_text()[2]:
                g2.tap("Try again")
            g2.wait_for(lambda: bool(g2.entered) or (g2.open_screens() and ("Try again" in g2.screen_text()[2] or g2.screen_text()[0].startswith("Join a game"))), 40)
            time.sleep(1.5)
        assert g2.entered == [("new", "G")], (g2.entered, g2.screen_text() if g2.open_screens() else "")
        assert (saved / "game-99-autosave.sav").read_bytes() == b"BRAND NEW WORLD " * 100
        print("PASS: menu end to end (world): the host mod names its world, the real launcher serves that world and not the newest save, "
              "an unsaved new world is refused with the plain words, and the guest enters once the host has saved it")
    finally:
        for p in procs:
            p.terminate()
        for p in procs:
            try:
                p.communicate(timeout=30)
            except Exception:
                p.kill()
        shutil.rmtree(host_root, ignore_errors=True)
        shutil.rmtree(guest_root, ignore_errors=True)


def test_host_silent_launcher_is_not_blamed_on_a_host():
    for silent in ("slow", "dead"):
        env = make()
        env.begin()
        env.tap("Host a game")
        env.frames(30)
        if silent == "slow":
            env.launcher.consume_every = 10 ** 9
        else:
            env.launcher.alive = False
        env.tap("Start hosting")
        env.until(lambda: env.open_screens() and env.screen_text()[0] == "Multiplayer" and "Starting" not in env.screen_text()[1], 2000)
        body = env.screen_text()[1]
        assert "host did not answer" not in body and "launcher" in body.lower(), (silent, body)
    print("PASS: menu: a launcher that does not answer Start hosting says so, instead of 'The host did not answer'")


def test_guest_silent_launcher_is_not_blamed_on_the_host():
    for stage in ("scan", "join"):
        for silent in ("slow", "dead"):
            env = make()
            env.launcher.hosts = hosts(("100.64.0.9", "DECK", 0))
            env.begin()

            def go_silent():
                if silent == "slow":
                    env.launcher.consume_every = 10 ** 9
                else:
                    env.launcher.alive = False
            if stage == "scan":
                go_silent()
                env.tap("Join a game")
                waiting = "Looking for hosts"
            else:
                env.tap("Join a game")
                env.until(lambda: env.screen_text()[0].startswith("Join a game"))
                go_silent()
                env.tap("DECK")
                waiting = "Connecting"
            env.until(lambda: env.open_screens() and env.screen_text()[0] == "Multiplayer" and waiting not in env.screen_text()[1], 2000)
            body = env.screen_text()[1]
            assert "host did not answer" not in body and "launcher" in body.lower(), (stage, silent, body)
    print("PASS: menu: a launcher that does not answer a guest's search or join says so, instead of 'The host did not answer'")


def real_space(env, worlds):
    sp = env.interp.call("__mistrimulti_savespace")
    env.interp.functions["mistrimulti_savespace_enter"] = env.real_enter

    def try_set(multiplayer):
        sp["active"] = multiplayer
        return True
    env.interp.functions["mistrimulti_savespace_try_set"] = try_set
    nodes = {f"game-{w}-autosave.sav": GStruct(path=f"game-{w}-autosave.sav", game_ident=w) for w in worlds}
    env.interp.builtins["Setup"] = GStruct(save_manager=GStruct(get_saves_ordered=lambda: GArray(list(nodes)),
                                                                manifest=GStruct(get=lambda path: nodes[path])))
    env.interp.builtins["LoadState"] = GStruct(Load=lambda w: ("load", w["game_ident"]))
    return sp


def test_singleplayer_ends_the_session():
    for kind in ("new", "load"):
        env = make()
        sp = real_space(env, [7])
        env.files[f"{MOD}/control.json"] = json.dumps({"enabled": True, "mode": "host"})
        env.launcher.script["host"] = [("hosting", 0, "host")]
        env.begin(kind, "STATE")
        env.tap("Host a game")
        env.frames(20)
        env.tap("Start hosting")
        env.until(lambda: env.screen_text()[0] == "You are hosting")
        env.tap("Start playing")
        env.frames(5)
        if kind == "new":
            assert env.screen_text()[0] == "Multiplayer world", env.screen_text()
            env.top().close()
        assert env.launcher.session == "host"
        env.rt.update(enabled=True, initialized=True, mode="host")
        if kind == "new":
            env.new_game()
        else:
            env.load_game()
        env.tap("Singleplayer")
        env.frames(40)
        assert sp["active"] is False
        assert env.launcher.cmds[-1]["cmd"] == "stop" and env.launcher.session == "none", (kind, env.launcher.cmds)
        assert env.rt["enabled"] is False and env.rt["initialized"] is False, "no multiplayer runtime in a solo world"
    env = make()
    real_space(env, [])
    sp_mp_question(env)
    env.tap("Singleplayer")
    env.frames(40)
    assert env.launcher.cmds == [], env.launcher.cmds
    print("PASS: menu: choosing Singleplayer after backing out stops hosting and the multiplayer runtime")


def test_the_downloaded_world_is_the_one_loaded():
    for dw in (222, 111):
        env = make()
        real_space(env, [111, 222])
        env.files[f"{MOD}/control.json"] = json.dumps({"enabled": True, "mode": "join"})
        env.launcher.hosts = hosts(("100.64.0.9", "B", 0))
        env.launcher.script["join"] = [("joining", 0, "join"), ("ready", 0, "join")]
        env.launcher.hw = env.launcher.dw = dw
        env.begin("new", "STATE")
        env.tap("Join a game")
        env.until(lambda: env.screen_text()[0].startswith("Join a game"))
        env.tap("100.64.0.9")
        env.until(lambda: env.title_calls)
        assert env.title_calls == [("enter_game", ("load", dw))], (dw, env.title_calls)
    env = make()
    real_space(env, [111, 222])
    env.files[f"{MOD}/control.json"] = json.dumps({"enabled": True, "mode": "join"})
    env.interp.call("mistrimulti_savespace_enter", "new", "STATE")
    assert env.title_calls == [("enter_game", ("load", 111))], env.title_calls
    print("PASS: menu: a guest with several hosts' worlds enters the one that was just downloaded")


def test_continue_world_is_the_hosts_own():
    env = make()
    real_space(env, [222, 111])
    env.files[f"{MOD}/control.json"] = json.dumps({"enabled": True, "mode": "host"})
    env.files[f"{MOD}/characters/worlds.json"] = json.dumps({"v": 1, "worlds": {"222": "steam_76561190000000002_222"}})
    env.interp.call("mistrimulti_savespace_enter", "new", "STATE")
    assert env.screen_text()[0] == "Multiplayer world", env.screen_text()
    env.tap("Continue world")
    assert env.title_calls == [("enter_game", ("load", 111))], env.title_calls
    env = make()
    env.interp.load((GML_DIR / "MistriMultiHearts.gml").read_text(encoding="utf-8"), "MistriMultiHearts.gml")
    real_space(env, [222])
    env.files[f"{MOD}/control.json"] = json.dumps({"enabled": True, "mode": "host"})
    env.files[f"{MOD}/characters/worlds.json"] = json.dumps({"v": 1, "worlds": {"222": "steam_76561190000000002_222"}})
    env.interp.call("mistrimulti_savespace_enter", "new", "STATE")
    assert env.screen_text()[0] == "Hearts with villagers" and env.title_calls == [], (env.screen_text(), env.title_calls)
    env = make()
    real_space(env, [222, 111])
    env.files[f"{MOD}/control.json"] = json.dumps({"enabled": True, "mode": "host"})
    env.files[f"{MOD}/characters/worlds.json"] = "{broken"
    env.interp.call("mistrimulti_savespace_enter", "new", "STATE")
    env.tap("Continue world")
    assert env.title_calls == [("enter_game", ("load", 222))], env.title_calls
    print("PASS: menu: Continue world continues the host's own world, never a friend's world downloaded to join it")


def test_another_world():
    def ask(worlds, joined):
        env = make()
        real_space(env, worlds)
        env.files[f"{MOD}/control.json"] = json.dumps({"enabled": True, "mode": "host"})
        env.files[f"{MOD}/characters/worlds.json"] = json.dumps({"v": 1, "worlds": joined})
        env.interp.call("mistrimulti_savespace_enter", "new", "STATE")
        return env
    env = ask([333, 111], {})
    assert env.screen_text()[2] == ["Continue world", "Another world", "New world"], env.screen_text()
    env.tap("Another world")
    env.frames(20)
    assert env.title_calls == [("transition_to", 3)], env.title_calls
    for worlds, joined in (([111], {}), ([111, 222], {"222": "steam_76561190000000002_222"})):
        env = ask(worlds, joined)
        assert env.screen_text()[2] == ["Continue world", "New world"], env.screen_text()
    print("PASS: menu: a host with several worlds of their own can open an older one")


def versioned_space(env, version, mode):
    sp = real_space(env, [111])
    bundle = env.interp.builtins["Setup"]["save_manager"]["manifest"]["get"]("game-111-autosave.sav")
    major, minor, patch = version
    bundle["info"] = GStruct(version=GStruct(major=major, minor=minor, patch=patch))
    env.files[f"{MOD}/control.json"] = json.dumps({"enabled": True, "mode": mode})
    env.launcher.script[mode] = [("ready" if mode == "join" else "hosting", 0, mode)]
    env.interp.call("mistrimulti_menu_send", mode, GStruct(host="100.64.0.9") if mode == "join" else None)
    env.frames(40)
    assert env.launcher.session == mode
    return sp, bundle


def test_guest_with_another_game_version_is_told():
    for version in ((1, 0, 9), (1, 0, 5)):
        env = make()
        sp, bundle = versioned_space(env, version, "join")
        env.interp.call("mistrimulti_savespace_enter", "new", "STATE")
        assert env.title_calls == [], ("the game was not asked to load another version's world", version, env.title_calls)
        title, body, _ = env.screen_text()
        shown = "%d.%d.%d" % version
        assert shown in body and "1.0.6" in body and "same game version" in body, (title, body)
        env.frames(40)
        assert env.launcher.cmds[-1]["cmd"] == "stop" and env.launcher.session == "none", env.launcher.cmds
        assert sp["active"] is False, "back in the solo save space"
        env = make()
        sp, bundle = versioned_space(env, version, "join")
        env.interp.call("mistrimulti_savespace_enter", "load", None)
        state = GStruct(type=2, game_ident=111, loader=GStruct(load_file=lambda name: bundle["info"] if name == "info" else None))
        env.interp.call("mistrimulti_title_enter_game", state)
        assert env.title_calls == [("transition_to", 3)], env.title_calls
        assert shown in env.screen_text()[1], env.screen_text()
        env.frames(40)
        assert env.launcher.session == "none", env.launcher.cmds
    env = make()
    versioned_space(env, (1, 0, 6), "join")
    env.interp.call("mistrimulti_savespace_enter", "new", "STATE")
    assert env.title_calls == [("enter_game", ("load", 111))], env.title_calls
    env = make()
    sp, bundle = versioned_space(env, (1, 0, 5), "host")
    sp["active"] = True
    state = GStruct(type=2, game_ident=111, loader=GStruct(load_file=lambda name: bundle["info"] if name == "info" else None))
    env.interp.call("mistrimulti_title_enter_game", state)
    assert env.title_calls == [("enter_game", state)], env.title_calls
    print("PASS: menu: a guest whose game version differs from the host's world is told so in plain words and the join ends")


def test_guest_load_menu_enters_only_the_downloaded_world():
    env = make()
    sp = real_space(env, [])
    order = ["game-111-autosave.sav", "game-222-autosave.sav", "game-111-5555.sav"]
    bundles = {}
    for path in order:
        ident = int(path.split("-")[1])
        loader = GStruct(save_path=path, load_file=lambda name, f=("Sunny" if ident == 111 else "Other"):
                         GStruct(farm_name=f) if name == "header" else (GStruct(version="1.0.6") if name == "info" else None))
        bundles[path] = GStruct(game_ident=ident, loader=loader, info=GStruct())
    env.interp.builtins["Setup"] = GStruct(save_manager=GStruct(get_saves_ordered=lambda: GArray(order),
                                                                manifest=GStruct(get=lambda path: bundles[path])))
    env.files[f"{MOD}/control.json"] = json.dumps({"enabled": True, "mode": "join"})
    env.interp.call("mistrimulti_savespace_enter", "load", None)
    sp["joined_world"] = 111

    def tap(path):
        b = bundles[path]
        env.interp.call("mistrimulti_title_enter_game", GStruct(type=2, game_ident=b["game_ident"], loader=b["loader"]))
    for wrong in ("game-222-autosave.sav", "game-111-5555.sav"):
        tap(wrong)
        assert env.title_calls == [("transition_to", 3)], (wrong, env.title_calls)
        title, body, _ = env.screen_text()
        assert "Sunny" in body, (wrong, title, body)
        env.top().close()
    tap("game-111-autosave.sav")
    assert env.title_calls[-1][0] == "enter_game" and env.title_calls[-1][1]["loader"]["save_path"] == "game-111-autosave.sav", env.title_calls
    sp["joined_world"] = 0
    tap("game-222-autosave.sav")
    assert env.title_calls[-1][1]["game_ident"] == 222, env.title_calls
    print("PASS: menu: a guest's Load menu enters only the world just downloaded from the host, and names it otherwise")


def test_switching_role_without_the_title_screen():
    for kind in ("new", "load"):
        env = make()
        env.interp.load((GML_DIR / "MistriMultiHearts.gml").read_text(encoding="utf-8"), "MistriMultiHearts.gml")
        real_space(env, [111, 222])
        env.files[f"{MOD}/control.json"] = json.dumps({"enabled": True, "mode": "host"})
        env.launcher.script["host"] = [("hosting", 0, "host")]
        env.begin(kind, "STATE")
        env.tap("Host a game")
        env.frames(20)
        env.tap("Start hosting")
        env.until(lambda: env.screen_text()[0] == "You are hosting")
        env.tap("Start playing")
        env.frames(5)
        if kind == "new":
            assert env.screen_text()[0] == "Multiplayer world", env.screen_text()
            env.top().close()
        env.title_calls.clear()
        env.launcher.hosts = hosts(("100.64.0.9", "FRIEND", 0))
        env.launcher.script["join"] = [("joining", 0, "join"), ("ready", 0, "join")]
        env.launcher.hw = env.launcher.dw = 222
        sp_mp_question(env)
        env.tap("Multiplayer")
        env.tap("Join a game")
        env.until(lambda: env.screen_text()[0].startswith("Join a game"))
        env.files[f"{MOD}/control.json"] = json.dumps({"enabled": True, "mode": "join"})
        env.tap("FRIEND")
        env.until(lambda: env.title_calls or (env.open_screens() and env.screen_text()[0] == "Multiplayer world"))
        assert env.title_calls == [("enter_game", ("load", 222))], (kind, "a guest was treated as the host", env.title_calls,
                                                                     env.screen_text() if env.open_screens() else None)
        env = make()
        env.interp.load((GML_DIR / "MistriMultiHearts.gml").read_text(encoding="utf-8"), "MistriMultiHearts.gml")
        real_space(env, [222, 111])
        env.files[f"{MOD}/control.json"] = json.dumps({"enabled": True, "mode": "join"})
        env.files[f"{MOD}/characters/worlds.json"] = json.dumps({"v": 1, "worlds": {"222": "steam_76561198000000002_222"}})
        env.launcher.hosts = hosts(("100.64.0.9", "FRIEND", 0))
        env.launcher.script["join"] = [("joining", 0, "join"), ("ready", 0, "join")]
        env.launcher.hw = env.launcher.dw = 222
        env.begin("load", None)
        env.tap("Join a game")
        env.until(lambda: env.screen_text()[0].startswith("Join a game"))
        env.tap("FRIEND")
        env.until(lambda: env.title_calls)
        assert env.title_calls == [("transition_to", 3)], env.title_calls
        env.title_calls.clear()
        env.launcher.script["host"] = [("hosting", 0, "host")]
        sp_mp_question(env)
        env.tap("Multiplayer")
        env.tap("Host a game")
        env.frames(20)
        env.files[f"{MOD}/control.json"] = json.dumps({"enabled": True, "mode": "host"})
        env.tap("Start hosting")
        env.until(lambda: env.screen_text()[0] == "You are hosting")
        env.tap("Start playing")
        env.frames(5)
        assert env.title_calls == [] and env.screen_text()[0] == "Multiplayer world", (kind, "a host was treated as a guest", env.title_calls)
        env.tap("Continue world")
        assert env.title_calls == [("enter_game", ("load", 111))], env.title_calls
    print("PASS: menu: after backing out without the title screen, the role taken next is the launcher's new one (guest enters, host chooses)")


def test_continue_world_is_never_a_friends_world():
    friend = json.dumps({"v": 1, "worlds": {"222": "steam_76561198000000002_222"}})
    env = make()
    env.interp.load((GML_DIR / "MistriMultiHearts.gml").read_text(encoding="utf-8"), "MistriMultiHearts.gml")
    real_space(env, [222, 111])
    env.files[f"{MOD}/control.json"] = json.dumps({"enabled": True, "mode": "host"})
    env.files[f"{MOD}/characters/worlds.json"] = friend
    env.interp.call("mistrimulti_savespace_enter", "new", "STATE")
    assert env.screen_text()[0] == "Multiplayer world", env.screen_text()
    env.tap("Continue world")
    assert env.title_calls == [("enter_game", ("load", 111))], ("Continue world must continue the host's own world", env.title_calls)
    env = make()
    env.interp.load((GML_DIR / "MistriMultiHearts.gml").read_text(encoding="utf-8"), "MistriMultiHearts.gml")
    real_space(env, [222])
    env.files[f"{MOD}/control.json"] = json.dumps({"enabled": True, "mode": "host"})
    env.files[f"{MOD}/characters/worlds.json"] = friend
    env.interp.call("mistrimulti_savespace_enter", "new", "STATE")
    assert env.screen_text()[0] == "Hearts with villagers" and env.title_calls == [], (env.screen_text(), env.title_calls)
    env = make()
    real_space(env, [222, 111])
    env.files[f"{MOD}/control.json"] = json.dumps({"enabled": True, "mode": "join"})
    env.files[f"{MOD}/characters/worlds.json"] = friend
    env.interp.call("__mistrimulti_savespace")["joined_world"] = 222
    env.interp.call("mistrimulti_savespace_enter", "new", "STATE")
    assert env.title_calls == [("enter_game", ("load", 222))], env.title_calls
    print("PASS: menu: Continue world continues the host's own world, never a friend's world downloaded as a guest")


def test_continue_world_keeps_a_world_this_player_hosted():
    friend_hosted = json.dumps({"v": 1, "worlds": {"111": "steam_76561198000000002_111", "222": "steam_76561198000000002_222"}})
    for uid, folder in (("steam:76561198000000001", "steam_76561198000000001"), (None, "local_" + "e" * 32)):
        control = {"enabled": True, "mode": "host"}
        if uid:
            control["uid"] = uid
        for worlds, expect in (([111], 111), ([222, 111], 111)):
            env = make()
            env.interp.load((GML_DIR / "MistriMultiHearts.gml").read_text(encoding="utf-8"), "MistriMultiHearts.gml")
            real_space(env, worlds)
            env.files[f"{MOD}/control.json"] = json.dumps(control)
            env.files[f"{MOD}/local_identity.json"] = json.dumps({"uid": "local:" + "e" * 32})
            env.files[f"{MOD}/characters/worlds.json"] = friend_hosted
            env.files[f"{MOD}/worlds/{folder}_111/world.json"] = json.dumps({"v": 1, "world": f"{folder}_111", "game_id": 111})
            env.interp.call("mistrimulti_savespace_enter", "new", "STATE")
            assert env.screen_text()[0] == "Multiplayer world", (uid, worlds, env.screen_text())
            env.tap("Continue world")
            assert env.title_calls == [("enter_game", ("load", expect))], (uid, worlds, env.title_calls)
    env = make()
    env.interp.load((GML_DIR / "MistriMultiHearts.gml").read_text(encoding="utf-8"), "MistriMultiHearts.gml")
    real_space(env, [111])
    env.files[f"{MOD}/control.json"] = json.dumps({"enabled": True, "mode": "host", "uid": "steam:76561198000000001"})
    env.files[f"{MOD}/characters/worlds.json"] = friend_hosted
    env.files[f"{MOD}/worlds/steam_76561198000000002_111/world.json"] = "{}"
    env.interp.call("mistrimulti_savespace_enter", "new", "STATE")
    assert env.screen_text()[0] == "Hearts with villagers" and env.title_calls == [], (env.screen_text(), env.title_calls)
    print("PASS: menu: Continue world offers this player's own world even after it joined a friend who hosted it")


def test_abandoned_new_world_options():
    for leave in ("back", "title"):
        env = make()
        env.interp.load((GML_DIR / "MistriMultiHearts.gml").read_text(encoding="utf-8"), "MistriMultiHearts.gml")
        sp = real_space(env, [])
        env.files[f"{MOD}/control.json"] = json.dumps({"enabled": True, "mode": "host"})

        def abandon():
            env.interp.call("mistrimulti_savespace_enter", "new", "STATE")
            env.tap("Shared")
            env.frames(20)
            assert env.screen_text()[0] == "Marrying a villager"
            env.tap("One per villager")
            env.frames(20)
            env.tap("Host only")
            if leave == "title":
                env.interp.call("mistrimulti_title_entered", GStruct())

        def hosted(folder):
            o = env.interp.call("mistrimulti_world_options_load", folder)
            return o["hearts"], o["marriage"], o["build"]
        abandon()
        env.interp.call("mistrimulti_savespace_enter", "new", "STATE")
        env.tap("Own")
        env.frames(20)
        env.tap("Separate")
        env.frames(20)
        env.tap("Everyone")
        assert hosted(f"{MOD}/worlds/a") == ("own", "separate", "all")
        for kind in ("new", "load"):
            abandon()
            real_space(env, [7])
            env.interp.call("mistrimulti_savespace_enter", kind, "STATE")
            if kind == "new":
                env.tap("Continue world")
            assert sp["new_world"] is False, (leave, kind)
            assert hosted(f"{MOD}/worlds/{kind}") == ("own", "separate", "all"), (leave, kind)
            real_space(env, [])
        if leave == "back":
            abandon()
            assert hosted(f"{MOD}/worlds/b") == ("shared", "one", "host"), "the choices reach the world they were made for"
    print("PASS: menu: the options of an abandoned New world never reach another world")


STEAM_ID = 76561190000000011


class Friends:
    """The Steam program next to the launcher: answers the menu's requests"""

    def __init__(self, env, names, answers=True):
        self.env, self.names, self.answers, self.asked = env, names, answers, []
        step = env.launcher.frame

        def frame(e):
            step(e)
            text = e.files.pop(f"{MOD}/menu/invite.txt", None)
            if text is not None:
                self.asked.append(text)
                if text == "0" and self.answers:
                    e.files[f"{MOD}/menu/friends.json"] = json.dumps({"v": 1, "friends": self.names})
        env.launcher.frame = frame


def friend(i, state, name=None):
    return {"id": str(STEAM_ID + i), "s": state, "name": name or f"Friend {i}"}


def invite_list(env, names, answers=True):
    env.launcher.steam = 2
    at_hosting(env)
    steam = Friends(env, names, answers)
    env.tap("Invite")
    env.until(lambda: "Back" in labels(env))
    return steam


def rows(env):
    state = lambda r: next(n["key"] for n in env.anchor.nodes if n["parent"] is r)
    return [(env.local(r["label"]), state(r).strip()) for r in env.scroller["rows"]]


def clickable(env, i):
    """The part of a row that takes clicks, measured from the top of the list"""
    r = env.scroller["rows"][i]
    left, top, right, bottom = r["bbox"]
    y = r["y"] + env.scroller["root"]["y"]
    return y + top, y + r["h"] + bottom


def test_invite_button():
    env = make()
    env.files[f"{MOD}/menu/friends.json"] = json.dumps({"v": 1, "friends": [friend(50, 2, "Old list")]})
    steam = invite_list(env, [friend(0, 2, "Anna"), friend(1, 1), friend(2, 1), friend(3, 1), friend(4, 0), friend(5, 0), {"id": "12", "s": 1, "name": "bad"}, 7])
    assert env.screen_text()[0] == "Invite a Steam friend" and labels(env) == ["Back"], env.screen_text()
    assert rows(env) == [("Anna", "in this game"), ("Friend 1", "online"), ("Friend 2", "online"), ("Friend 3", "online"), ("Friend 4", "offline"), ("Friend 5", "offline")], rows(env)
    shown = env.top()
    env.tap_row(2)
    env.frames(5)
    env.tap_row(0)
    env.frames(300)
    assert steam.asked == ["0", str(STEAM_ID + 2), str(STEAM_ID)], steam.asked
    assert env.top() is shown and [s for _, s in rows(env)] == ["invited", "online", "invited", "online", "offline", "offline"], "the list stays open for more invites"
    env.tap("Back")
    env.frames(30)
    assert env.screen_text()[0] == "You are hosting"
    env.tap("Invite")
    env.until(lambda: "Back" in labels(env))
    env.top().close()
    env.frames(30)
    assert env.screen_text()[0] == "You are hosting", "Escape on the friends list"
    env.tap_row(0)
    env.frames(5)
    assert len(steam.asked) == 4, "a late click after the list closed invites nobody"
    assert [c["cmd"] for c in env.launcher.cmds if c["cmd"] == "stop"] == [], "the invite screens stopped the game"
    env.tap("Start playing")
    env.frames(5)
    assert env.entered == [("new", "state")] or env.entered, env.entered
    env = make()
    steam = invite_list(env, [friend(0, 1), friend(1, 1)])
    env.tap_row(0)
    env.tap_row(1)  # before the Steam program read the first one
    env.frames(5)
    assert steam.asked == ["0", str(STEAM_ID)] and [s for _, s in rows(env)] == ["invited", "online"], (steam.asked, rows(env))
    env.tap_row(1)
    env.frames(5)
    assert steam.asked[-1] == str(STEAM_ID + 1) and [s for _, s in rows(env)] == ["invited", "invited"], (steam.asked, rows(env))
    env = make()
    invite_list(env, [friend(0, 0), friend(1, 0)])
    assert rows(env) == [("Friend 0", ""), ("Friend 1", "")], "a player who is offline on Steam sees everyone as offline"
    for names, answers, wanted in (([], True, "No Steam friends found"), ([], False, "Steam did not answer")):
        env = make()
        invite_list(env, names, answers)
        assert env.screen_text()[0] == wanted and labels(env) == ["Back"], env.screen_text()
        env.tap("Back")
        env.frames(30)
        assert env.screen_text()[0] == "You are hosting"
    print("PASS: menu: Invite lists Steam friends, sends several invites from one list and goes back to the hosting screen without stopping the game")


def test_invite_list_scrolls():
    env = make()
    steam = invite_list(env, [friend(i, 1, "W" * 31 if i == 7 else None) for i in range(60)])
    s, plate = env.scroller, env.top().plate
    assert len(s["rows"]) == 60 and plate["h"] <= 270 and plate["w"] <= 396, (plate["h"], plate["w"])
    view, last = s["view_height"], s["rows"][-1]
    for y in list(range(0, 400, 15)) + [int(last["y"] + last["h"] - view), 0]:
        s["root"]["y"] = -1 - y
        env.frames(1)
        for i in range(60):
            top, bottom = clickable(env, i)
            assert bottom <= top or (top >= 0 and bottom <= view), ("a hidden part of a row takes clicks", y, i, top, bottom)
            row_top = s["rows"][i]["y"] - 1 - y
            if row_top >= 0 and row_top + s["rows"][i]["h"] <= view:
                assert bottom - top == s["rows"][i]["h"] - 1, ("a visible row lost a part", y, i)
    env.tap_row(59)
    assert env.files[f"{MOD}/menu/invite.txt"] == str(STEAM_ID + 59)
    env.frames(200)
    assert steam.asked[-1] == str(STEAM_ID + 59) and "Back" in labels(env) and not env.errors_logged(), env.errors_logged()
    print("PASS: menu: 60 Steam friends scroll in one list, and only the visible part of a row takes clicks")


def invited(env, steam=STEAM_ID, flags=0, name="Anna"):
    env.files[f"{MOD}/menu/invited.json"] = json.dumps({"v": 1, "id": str(steam), "flags": flags, "name": name})


def on_title(env, yes=True):
    setup = env.interp.builtins["Setup"]
    env.interp.builtins["instance_exists"] = lambda o: (o is setup) == yes
    env.interp.functions["mistrimulti_game_supported"] = lambda: True


def joins(env):
    return [c for c in env.launcher.cmds if c["cmd"] == "join"]


def test_accepted_invite():
    def fresh(yes=True):
        env = make()
        at_title(env)
        on_title(env, yes)
        env.launcher.script["join"] = [("joining", 0, "join"), ("ready", 0, "join")]
        return env
    env = fresh()
    invited(env)
    env.until(lambda: env.entered)
    assert [(c["host"], c["steam"], c.get("password")) for c in joins(env)] == [("127.77.0.1", str(STEAM_ID), None)], env.launcher.cmds
    assert f"{MOD}/menu/invited.json" not in env.files and env.interp.call("__mistrimulti_menu")["joined_steam"] == str(STEAM_ID)

    env = fresh()
    invited(env, flags=2)
    env.until(lambda: env.top().kind == "input")
    assert "password" in env.local(env.top().title)
    env.type("secret")
    env.until(lambda: env.entered)
    assert joins(env)[0]["password"] == "secret"

    env = fresh()
    invited(env, steam=0, name="")
    env.until(lambda: "not open any more" in env.screen_text()[1])
    env.top().close()
    env.frames(60)
    assert not env.open_screens() and not joins(env)

    for reach in (sp_mp_question, at_choose, at_host, at_join_list, at_text_box("ip")):
        env = fresh()
        reach(env)
        env.launcher.script["join"] = [("joining", 0, "join"), ("ready", 0, "join")]
        invited(env)
        env.until(lambda: env.entered)
        assert len(joins(env)) == 1 and not env.open_screens(), reach

    env = fresh()
    at_hosting(env)
    invited(env)
    env.frames(400)
    assert env.screen_text()[0] == "You are hosting" and not joins(env), "an accepted invite closed the player's own game"
    env.tap("Stop hosting")
    env.until(lambda: env.entered)
    assert len(joins(env)) == 1

    env = fresh(False)
    invited(env)
    env.frames(200)
    assert len(env.notes) == 1 and "Anna" in env.notes[0] and not joins(env), env.notes
    on_title(env)
    env.until(lambda: env.entered)

    env = fresh(False)
    invited(env, steam=0)
    env.frames(200)
    assert len(env.notes) == 1 and "no longer open" in env.notes[0]
    on_title(env)
    env.frames(200)
    assert not env.open_screens() and not joins(env)

    env = fresh(False)
    env.rt.update(enabled=True, mode="join")
    env.interp.call("__mistrimulti_menu")["joined_steam"] = str(STEAM_ID)
    invited(env)
    env.frames(200)
    assert not env.notes, "an invite to the game being played"

    env = fresh(False)
    invited(env)
    env.frames(100)
    env.us += 601_000_000
    on_title(env)
    env.frames(200)
    assert not joins(env), "an old invite was used"

    for text in ("", "[]", '{"v":1}', '{"v":1,"id":5,"flags":0}', '{"v":1,"id":"5","flags":"x"}'):
        env = fresh()
        env.files[f"{MOD}/menu/invited.json"] = text
        env.frames(100)
        assert not env.open_screens() and not joins(env) and not env.errors_logged(), text
    print("PASS: menu: an accepted Steam invite joins that friend from every title screen, waits while the player hosts or is in a world, and expires")


def test_an_older_save_is_saved_again_first():
    for pick, older in (("game-111-autosave.sav", False), ("game-111-5.sav", True)):
        env = make()
        world = SaveWorld(env)
        real_space(env, [])
        order = ["game-111-autosave.sav", "game-111-5.sav"]
        bundles = {p: GStruct(game_ident=111, loader=GStruct(save_path=p, load_file=lambda n: GStruct()), info=GStruct()) for p in order}
        env.interp.builtins["Setup"] = GStruct(save_manager=GStruct(get_saves_ordered=lambda: GArray(order), manifest=GStruct(get=lambda p: bundles[p])))
        env.interp.builtins.update(exact_save_path=lambda i, manual, other=None: f"game-{i}-{'new' if manual else 'autosave'}.sav",
                                   irandom=lambda n: 7, I32_MAX=2 ** 31 - 1)
        env.files[f"{MOD}/control.json"] = json.dumps({"enabled": True, "mode": "host"})
        env.interp.call("mistrimulti_savespace_enter", "load", None)
        env.interp.call("mistrimulti_title_enter_game", GStruct(type=2, game_ident=111, loader=bundles[pick]["loader"]))
        host_game(env, 111)
        env.frames(300)
        for s in world.sequences:
            env.interp.call_value(s[1], [], 0)
        assert world.saves == (["game-111-new.sav"] if older else []), (pick, world.saves)
        assert not env.errors_logged(), env.errors_logged()
    print("PASS: an older save the host opens is saved under a new name, so friends get that world and nothing is overwritten")


ALL = [test_an_older_save_is_saved_again_first, test_invite_button, test_invite_list_scrolls, test_accepted_invite, test_text_box_back_and_escape, test_host_password_can_be_removed, test_long_text_fits_the_box_in_every_language,
       test_unanswered_typed_address_is_kept, test_host_rows_widen_the_list, test_back_on_the_title_ends_multiplayer,
       test_unavailable_launcher, test_host_flow, test_host_password_and_cancel, test_join_flow, test_hosting_waits_for_steam, test_join_through_steam, test_a_second_join_reads_the_new_slot, test_join_password_and_room,
       test_typed_address_and_errors, test_typed_address_with_leading_zeros,
       test_slot_in_use_is_retried_without_starting_over, test_cancel_and_timeouts, test_commands_are_queued_in_order, test_refresh_and_scan_failure, test_hostile_status_file,
       test_title_entered_stops_sessions, test_title_entered_stops_a_busy_host, test_texts_and_keys, test_failure_never_reaches_the_game, test_badge,
       test_badge_in_world, test_badge_on_screen_is_robust, test_every_cancel_path_resets_and_can_restart, test_stuck_flags_heal_themselves,
       test_mutation_probe_cancel, test_world_check_before_entering, test_host_publishes_its_world, test_guest_notices_another_world,
       test_new_world_is_saved_early, test_only_a_new_world_is_marked, test_title_entered_forgets_the_world_state,
       test_host_silent_launcher_is_not_blamed_on_a_host, test_singleplayer_ends_the_session,
       test_the_downloaded_world_is_the_one_loaded, test_continue_world_is_the_hosts_own, test_guest_with_another_game_version_is_told,
       test_guest_load_menu_enters_only_the_downloaded_world,
       test_guest_silent_launcher_is_not_blamed_on_the_host, test_switching_role_without_the_title_screen, test_continue_world_is_never_a_friends_world,
       test_continue_world_keeps_a_world_this_player_hosted, test_another_world, test_abandoned_new_world_options]

if __name__ == "__main__":
    only = [n for n in os.environ.get("ONLY", "").split(",") if n]
    for fn in ALL:
        if not only or fn.__name__ in only:
            fn()
    if len(sys.argv) >= 4 and (not only or "e2e" in only):
        e2e(*(Path(a).resolve() for a in sys.argv[1:4]))
    if len(sys.argv) >= 4 and (not only or "e2e_world" in only):
        e2e_world(*(Path(a).resolve() for a in sys.argv[1:4]))
    print("PASS")
