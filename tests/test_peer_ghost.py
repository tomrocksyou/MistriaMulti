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


if __name__ == "__main__":
    test_odd_animation_numbers_do_not_restart_every_frame()
