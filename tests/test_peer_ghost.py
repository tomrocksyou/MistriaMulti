"""Other players' characters (MistriMultiPeers.gml): odd animation numbers must not make the ghost restart its animation every frame.

    python3 tests/test_peer_ghost.py
"""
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


if __name__ == "__main__":
    test_odd_animation_numbers_do_not_restart_every_frame()
    test_two_identical_swings_both_play()
    test_swing_counter_of_the_local_player()
