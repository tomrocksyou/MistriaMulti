"""Other players' characters (MistriMultiPeers.gml): odd animation numbers must not make the ghost restart its animation every frame.

    python3 tests/test_peer_ghost.py
"""
import json
import re
from pathlib import Path

import gml_subset as gml
from gml_subset import GArray, GStruct

ROOT = Path(__file__).resolve().parent.parent
SRC = (ROOT / "mod/mistrimulti/gml/MistriMultiPeers.gml").read_text(encoding="utf-8")
FUNCS = SRC[SRC.index("function mistrimulti_hide_peer"):]
MODIFIER, BASE = 7, 2   # animation 7 is a modifier (tool swing), 2 a base animation (walk)


class Par:
    """The game's PlayerAnimationRuntime, reduced to the slots: set_animation puts a modifier on the modifier slot."""
    def __init__(self):
        self.base, self.mod, self.cardinal, self.resets = 0, None, 0, 0

    def set_animation(self, a):
        self.resets += 1
        if a == MODIFIER: self.mod = a
        else: self.base = a


def make(peer):
    par = Par()
    ghost = GStruct(par=None, remote_modifier=-1, target_x=0, target_y=0, z=0)
    ghost["par"] = GStruct(cardinal=0, base_animation=lambda: par.base, set_cardinal=lambda c: None,
                           set_animation=par.set_animation, unset_all_modifiers=lambda: setattr(par, "mod", None),
                           set_attachment=lambda a: None, remove_attachment=lambda: None)
    peer["ghost"] = ghost
    rt = GStruct(peers=GArray([peer] + [None] * 7))
    builtins = {"__mistrimulti_runtime": lambda: rt, "mistrimulti_room_key": lambda: "farm", "instance_exists": lambda o: True,
                "AnimationName": GStruct(LEN=20), "PLAYER_ANIMATION_DATABASE": GStruct(modifiers=GArray([None] * 7 + [GStruct()] + [None] * 12)),
                "clamp": lambda v, a, b: max(a, min(b, v)), "mistrimulti_trace": lambda *a: None}
    interp = gml.Interpreter(builtins)
    interp.load(FUNCS, "MistriMultiPeers.gml")
    return interp, par


def test_odd_animation_numbers_do_not_restart_every_frame():
    for ba, ma in ((MODIFIER, -1), (BASE, BASE)):
        interp, par = make(GStruct(room="farm", x=1, y=1, c=0, ba=ba, ma=ma))
        for _ in range(5): interp.call("mistrimulti_update_peer", 0)
        assert par.resets <= 2, (ba, ma, par.resets)
    interp, par = make(GStruct(room="farm", x=1, y=1, c=0, ba=BASE, ma=MODIFIER))
    for _ in range(5): interp.call("mistrimulti_update_peer", 0)
    assert par.base == BASE and par.mod == MODIFIER and par.resets == 2, vars(par)
    print("PASS: a base animation number that is a modifier (or the reverse) is ignored instead of restarting the ghost's animation every frame")


def test_two_identical_swings_both_play():
    """Two swings of the same tool one after the other: frames go out at 20 Hz and only the newest one is read, so the short
    pause between the swings is usually never seen and both frames say "swing". The ghost must still play the second swing."""
    peer = GStruct(room="farm", x=1, y=1, c=0, ba=BASE, ma=MODIFIER, mn=1)
    interp, par = make(peer)
    interp.call("mistrimulti_update_peer", 0)
    swings = par.resets
    interp.call("mistrimulti_update_peer", 0)                      # the same frame read again: nothing restarts
    assert par.resets == swings, (par.resets, swings)
    peer["mn"] = 2                                                  # the next frame: a new swing has started meanwhile
    interp.call("mistrimulti_update_peer", 0)
    assert par.resets == swings + 1 and par.mod == MODIFIER, ("the second swing was not played", vars(par))
    print("PASS: a second identical swing restarts the ghost's swing")


def test_swing_counter_of_the_local_player():
    """The sending side counts the swings it sees at the game's frame rate (a pause of one frame is enough)."""
    src = (ROOT / "mod/mistrimulti/gml/MistriMultiBoot.gml").read_text(encoding="utf-8")
    start = src.index("function mistrimulti_local_modifier")
    end = src.index("function mistrimulti_swing_watch")
    body = src[start:src.index("\n}\n", end) + 3]
    slots = [GStruct(modifier=GStruct(animation_name=None))]
    ari = GStruct(par=GStruct(slots=GArray(slots)))
    rt = GStruct(swing_n=0, swing_last=-1)
    interp = gml.Interpreter({"__mistrimulti_runtime": lambda: rt, "instance_find": lambda o, i: ari, "instance_exists": lambda o: True,
                              "obj_ari": "obj_ari"})
    interp.load(body, "MistriMultiBoot.gml")
    for name in (None, MODIFIER, MODIFIER, None, MODIFIER, MODIFIER, MODIFIER, None, None, MODIFIER):
        slots[0]["modifier"]["animation_name"] = name
        interp.call("mistrimulti_swing_watch")
    assert rt["swing_n"] == 3, rt["swing_n"]
    print("PASS: the local player's swings are counted at the frame rate")


def read_peers_source():
    """mistrimulti_read_peers and the NaN check before it (MistriMultiBoot.gml)."""
    src = (ROOT / "mod/mistrimulti/gml/MistriMultiBoot.gml").read_text(encoding="utf-8")
    start = src.index("function mistrimulti_nan")
    return src[start:src.index("\n}\n", src.index("function mistrimulti_read_peers")) + 3]


def test_a_frame_never_names_the_character_instance_or_its_look():
    """A player's frame is the other game's JSON, read from rx_<slot>.json. The character instance this game made for that player
    (`ghost`) and the look learned from its validated "look" events are this game's own fields of the same struct: a frame that
    carries them must not set them. Found by reading mistrimulti_read_peers: on a player's first frame (or a new epoch) the
    frame's own fields were kept, so a hostile guest naming a number as its `ghost` had mistrimulti_hide_peer destroy that
    instance (an instance id, or an object index: every instance of that object, the host's own player included), and a
    malformed `look` made the game's player_animation_assets_deserialize throw inside the bridge tick, which then skipped
    every later player, the event layer and every feature (each tick, with a new epoch in every frame)."""
    body = read_peers_source()
    alive = {}                       # this game's instances: numbers (ids, object indexes) or the ghosts it made
    destroyed = []
    received = []

    def key(x):
        return ("n", x) if isinstance(x, (int, float)) and not isinstance(x, bool) else ("o", id(x))

    def instance_exists(x):
        return x is not None and key(x) in alive

    def instance_destroy(x):
        alive.pop(key(x), None)
        destroyed.append(x)

    def instance_create_depth(x, y, depth, kind):
        ghost = GStruct(target_x=x, target_y=y, z=0, remote_modifier=-1, remote_swing=0, applied_look=GStruct(assets=GArray()))
        ghost["par"] = GStruct(cardinal=0, base_animation=lambda: 0, set_cardinal=lambda c: None, set_animation=lambda a: None,
                               unset_all_modifiers=lambda: None, set_attachment=lambda a: None, remove_attachment=lambda: None,
                               remove_asset=lambda name: None)
        alive[key(ghost)] = ghost
        return ghost

    def deserialize(look):
        """PlayerAnimationAssets.gml: the game reads `deserialize_struct.assets` (an error when it is missing) and each name."""
        assets = look.get("assets") if isinstance(look, dict) else None
        if not isinstance(assets, list):
            raise gml.GmlError("player_animation_assets_deserialize: variable assets not set before reading it")
        return GStruct(assets=GArray(assets), apply_to_par=lambda par: None)

    frames = {}
    rt = GStruct(id=0, mode="host", mask=0b110, bridge="b", peers=GArray([None] * 8), peer_epoch=GArray([""] * 8))
    builtins = {"__mistrimulti_runtime": lambda: rt, "file_exists": lambda p: p in frames,
                "try_read_json_file": lambda p: gml.from_json(frames[p]), "Cardinal": GStruct(LEN=4), "AnimationName": GStruct(LEN=20),
                "mistrimulti_events_receive": lambda slot, p: received.append(slot), "mistrimulti_remember_peer": lambda slot: None,
                "mistrimulti_local_active": lambda: True, "mistrimulti_room_key": lambda: "farm:0",
                "instance_exists": instance_exists, "instance_destroy": instance_destroy, "instance_create_depth": instance_create_depth,
                "get_instance_depth": lambda y: -y, "try_string_to_asset": lambda name: name, "clamp": lambda v, a, b: max(a, min(b, v)),
                "PLAYER_ANIMATION_DATABASE": GStruct(modifiers=GArray([None] * 20)), "player_animation_assets_deserialize": deserialize,
                "mistrimulti_trace": lambda *a: None, "mmapi_warn_rate_limited": lambda *a: None, "abs": abs}
    interp = gml.Interpreter(builtins)
    interp.load(body, "MistriMultiBoot.gml")
    interp.load(FUNCS, "MistriMultiPeers.gml")
    interp.globals["__mistrimulti_peer_object"] = "obj_mistrimulti_peer"
    host_player, an_object = 100001, 7          # the host's own player instance; an object index (all its instances)
    alive[key(host_player)] = "obj_ari"
    alive[key(an_object)] = "obj_npc"
    friend = {"v": 2, "id": 2, "epoch": "f1", "active": True, "room": "town:0", "x": 5, "y": 5, "c": 0, "ba": 0}
    frames["b/rx_2.json"] = friend
    for n, named in enumerate((host_player, an_object)):
        frames["b/rx_1.json"] = {"v": 2, "id": 1, "epoch": "h%d" % n, "active": False, "ghost": named}
        interp.call("mistrimulti_read_peers")
        frames["b/rx_1.json"] = {"v": 2, "id": 1, "epoch": "h%d" % n, "active": True, "room": "town:0", "x": 5, "y": 5, "c": 0,
                                 "ba": 0, "ghost": named}
        interp.call("mistrimulti_read_peers")
    assert instance_exists(host_player) and instance_exists(an_object), ("a frame had instances destroyed", destroyed)
    # A malformed look in every frame, with a new epoch each time, while that player stands in this game's room.
    received.clear()
    for n in range(5):
        frames["b/rx_1.json"] = {"v": 2, "id": 1, "epoch": "x%d" % n, "active": True, "room": "farm:0", "x": 5, "y": 5, "c": 0,
                                 "ba": 0, "look": {"skin_tone": 0}}
        try:
            interp.call("mistrimulti_read_peers")
        except gml.GmlError as e:
            raise AssertionError("a frame's look stopped the bridge tick: " + str(e))
    assert received.count(2) == 5, ("the next player was not read every tick", received)
    print("PASS: a frame cannot name the instance shown for its player (nothing is destroyed) nor its look (the tick goes on)")


def test_a_frame_with_a_number_that_is_not_a_number_is_ignored():
    """JSON readers take NaN as a number (Python's does; GameMaker's json_parse is assumed to, as the json-c it is built on),
    is_real is true for it and every comparison with it is false, so the frame checks written as "refuse when below or above"
    (`p.c < 0 || p.c >= Cardinal.LEN`, `abs(p.x) > 100000`) let it through. Found by reading mistrimulti_read_peers: a guest
    sending NaN as its base animation made mistrimulti_update_peer index the modifier table with it inside the bridge tick,
    which then skipped every later player, the event layer and every feature (each tick, while it stood in this game's room);
    NaN as its position became the position the host checks reach with, and the gift and drop pickup refuses only a player
    "farther than" its reach, which NaN never is (it picked up drops anywhere in the room)."""
    body = read_peers_source()
    received = []

    def instance_create_depth(x, y, depth, kind):
        ghost = GStruct(target_x=x, target_y=y, z=0, remote_modifier=-1, remote_swing=0)
        ghost["par"] = GStruct(cardinal=0, base_animation=lambda: 0, set_cardinal=lambda c: None, set_animation=lambda a: None,
                               unset_all_modifiers=lambda: None, set_attachment=lambda a: None, remove_attachment=lambda: None)
        return ghost

    frames = {}
    rt = GStruct(id=0, mode="host", mask=0b110, bridge="b", peers=GArray([None] * 8), peer_epoch=GArray([""] * 8))
    builtins = {"__mistrimulti_runtime": lambda: rt, "file_exists": lambda p: p in frames,
                "try_read_json_file": lambda p: gml.from_json(json.loads(frames[p])), "Cardinal": GStruct(LEN=4),
                "AnimationName": GStruct(LEN=20), "mistrimulti_events_receive": lambda slot, p: received.append(slot),
                "mistrimulti_remember_peer": lambda slot: None, "mistrimulti_local_active": lambda: True,
                "mistrimulti_room_key": lambda: "farm:0", "instance_exists": lambda x: isinstance(x, dict),
                "instance_destroy": lambda x: None, "instance_create_depth": instance_create_depth, "get_instance_depth": lambda y: -y,
                "try_string_to_asset": lambda name: name, "clamp": lambda v, a, b: max(a, min(b, v)),
                "PLAYER_ANIMATION_DATABASE": GStruct(modifiers=GArray([None] * 20)), "mistrimulti_trace": lambda *a: None,
                "mmapi_warn_rate_limited": lambda *a: None, "abs": abs}
    interp = gml.Interpreter(builtins)
    interp.load(body, "MistriMultiBoot.gml")
    interp.load(FUNCS, "MistriMultiPeers.gml")
    interp.globals["__mistrimulti_peer_object"] = "obj_mistrimulti_peer"
    frames["b/rx_2.json"] = '{"v": 2, "id": 2, "epoch": "f1", "active": true, "room": "town:0", "x": 5, "y": 5, "c": 0, "ba": 0}'
    good = '{"v": 2, "id": 1, "epoch": "e1", "active": true, "room": "farm:0", "x": 40, "y": 50, "c": 1, "ba": 2}'
    frames["b/rx_1.json"] = good
    interp.call("mistrimulti_read_peers")
    for field in ("ba", "c", "x", "y"):
        received.clear()
        for n in range(3):
            frames["b/rx_1.json"] = good.replace('"%s": ' % field, '"%s": NaN, "was_%s": ' % (field, field)).replace("e1", "n%d" % n)
            try:
                interp.call("mistrimulti_read_peers")
            except gml.GmlError as e:
                raise AssertionError("NaN as the frame's %s stopped the bridge tick: %s" % (field, e))
            peer = rt["peers"][1]
            assert peer["x"] == 40 and peer["y"] == 50 and peer["c"] == 1 and peer["ba"] == 2, \
                ("a frame with NaN as its %s was taken as the player's" % field, dict(peer))
        assert received.count(2) == 3, ("the next player was not read every tick", field, received)
    print("PASS: a frame with NaN as a number (animation, direction, position) is ignored and the tick goes on")


if __name__ == "__main__":
    test_odd_animation_numbers_do_not_restart_every_frame()
    test_two_identical_swings_both_play()
    test_swing_counter_of_the_local_player()
    test_a_frame_never_names_the_character_instance_or_its_look()
    test_a_frame_with_a_number_that_is_not_a_number_is_ignored()
