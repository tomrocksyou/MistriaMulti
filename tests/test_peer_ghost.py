"""Other players' characters (MistriMultiPeers.gml): odd animation numbers must not make the ghost restart its animation every frame,
and the ghost plays its animation the way the other game plays it (standing still in a menu).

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


FRAME = 0.016666667     # the game's FRAME_TIME: one step of an animation at the normal speed
SPRITES = {"spr_ui_item_crop_turnip": 101, "spr_seed_bag": 102, "obj_ari": 3}     # what try_string_to_asset finds
BOOT = (ROOT / "mod/mistrimulti/gml/MistriMultiBoot.gml").read_text(encoding="utf-8")


class FullPar:
    """The game's PlayerAnimationRuntime as the ghost uses it (PlayerAnimationRuntime.gml): t is how far its animation went."""
    def __init__(self):
        self.base, self.mod, self.t, self.hold, self.held = 0, None, 0.0, False, None
        self.s = GStruct(cardinal=0, alpha=1.0, base_animation=lambda: self.base, set_cardinal=self.set_cardinal,
                         set_animation=self.set_animation, unset_all_modifiers=lambda: setattr(self, "mod", None),
                         set_attachment=lambda a: None, remove_attachment=lambda: None, animate=self.animate,
                         remove_asset=lambda name: None, set_base_hold_on_last_frame=lambda: setattr(self, "hold", True),
                         set_base_loop=lambda: setattr(self, "hold", False), set_held_sprite=self.set_held_sprite,
                         remove_held_sprite=lambda: setattr(self, "held", None))

    def set_held_sprite(self, sprite, image_index=0, x_offset=None, y_offset=None, flipped_x_offset=None, flips=False):
        self.held = (sprite, image_index, x_offset, y_offset, flipped_x_offset, flips)

    def set_cardinal(self, c):
        self.s["cardinal"] = c

    def set_animation(self, a):
        if a == MODIFIER: self.mod = a
        else: self.base, self.t = a, 0.0

    def animate(self, spd=FRAME):
        self.t += spd


def make_ghost(peer):
    """The ghost object as the game makes it (its create event), shown for `peer`, and a function that runs its step event."""
    events = {}
    warnings = []
    par = FullPar()
    look = GStruct(serialize=lambda: GStruct(assets=GArray()), apply_to_par=lambda p: None)
    builtins = {"object_create": lambda name, parent, ev: events.update(ev) or "obj_mistrimulti_peer",
                "PlayerAnimationRuntime": lambda: par.s, "Cardinal": GStruct(South=0), "AnimationName": GStruct(Idle=0, LEN=20),
                "create_default_player_animation_assets": lambda: look, "fiddle_deserialize_vec2": lambda v: GStruct(x=0, y=0),
                "fiddle_get": lambda key: GStruct(par=GStruct(offset=None)), "spr_npc_shadow": "spr_npc_shadow",
                "point_distance": lambda x1, y1, x2, y2: ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5,
                "lerp": lambda a, b, t: a + (b - a) * t, "get_instance_depth": lambda y: -y, "clamp": lambda v, a, b: max(a, min(b, v)),
                "mmapi_warn_rate_limited": lambda key, mod, text: warnings.append(text), "mistrimulti_trace": lambda *a: None,
                "PLAYER_ANIMATION_DATABASE": GStruct(modifiers=GArray([None] * 7 + [GStruct()] + [None] * 12)),
                "__mistrimulti_runtime": lambda: rt, "mistrimulti_room_key": lambda: "farm", "instance_exists": lambda o: True,
                "try_string_to_asset": lambda name: SPRITES.get(name), "abs": abs}
    interp = gml.Interpreter(builtins)
    interp.warnings = warnings
    for node in interp.load(SRC, "MistriMultiPeers.gml"):
        if node[0] != "function": interp.exec(node, {})
    ghost = GStruct(x=peer["x"], y=peer["y"], depth=0, create_renderable=lambda *a: GStruct(x=0, y=0, depth=0, alpha=1.0))

    def run(event):
        fn = events[event]
        fn.bound = ghost
        interp.invoke(fn, [])
        assert not warnings, warnings

    run("create")
    peer["ghost"] = ghost
    rt = GStruct(peers=GArray([peer] + [None] * 7))
    return interp, ghost, par, lambda: run("step")


def test_ghost_of_a_player_in_a_menu_stands_still():
    """A player who opens a pausing menu (inventory, map) or whose window loses focus while walking: the game stops that
    character's animation where it is (obj_ari step_begin: par_anim_spd * !non_cutscene_pause(); the step returns before the
    player's state machine runs), so it stays on one frame of the walk. The other players must not see it walk on the spot.
    The same for a tool charge and the fishing windup (par_anim_spd 0)."""
    peer = GStruct(room="farm", x=1, y=1, c=0, ba=BASE, ma=-1, fz=1)
    interp, ghost, par, step = make_ghost(peer)
    interp.call("mistrimulti_update_peer", 0)
    for _ in range(30): step()
    assert par.base == BASE and par.t == 0, ("the ghost walks on the spot while its player is in a menu", par.base, par.t)
    peer["fz"] = 0                                                  # the menu closed: the walk goes on
    interp.call("mistrimulti_update_peer", 0)
    for _ in range(30): step()
    assert abs(par.t - 30 * FRAME) < 1e-9, par.t
    print("PASS: the ghost of a player in a menu (or a window without focus) stands still instead of walking on the spot")


def local_pose(state):
    """mistrimulti_local_pose (MistriMultiBoot.gml) with the game state in `state`, and the local character it reads."""
    body = BOOT[BOOT.index("function mistrimulti_local_pose"):]
    body = body[:body.index("\n}\n") + 3]
    interp = gml.Interpreter({"non_cutscene_pause": lambda: state["pause"], "Menu": GStruct(Textbox=7),
                              "ANCHOR": GStruct(get_menu=lambda kind: state["textbox"] if kind == 7 else None),
                              "AnimationSlot": GStruct(BaseArmLeft=1), "PlayerAnimationEndBehavior": GStruct(Normal=0, Loop=1, HoldLastFrame=2)})
    interp.load(body, "MistriMultiBoot.gml")
    ari = GStruct(par_anim_spd=FRAME, par=GStruct(slots=GArray([None, GStruct(base=GStruct(end_behavior=1)), None]), held_sprite=None))
    return interp, ari


def test_local_pose_sends_a_standing_animation():
    """What this game sends about its own character: fz 1 exactly when the game stops its animation."""
    state = {"pause": False, "textbox": None}
    interp, ari = local_pose(state)
    cases = ((False, None, FRAME, 0), (True, None, FRAME, 1), (True, GStruct(), FRAME, 0), (False, None, 0, 1))
    for pause, textbox, spd, frozen in cases:
        state.update(pause=pause, textbox=textbox)
        ari["par_anim_spd"] = spd
        frame = GStruct()
        interp.call("mistrimulti_local_pose", ari, frame)
        assert frame["fz"] == frozen, (pause, textbox, spd, frame)
    print("PASS: a game sends fz 1 while its character's animation stands still (pausing menu, no focus, par_anim_spd 0), not in a textbox")


def test_ghost_holds_the_last_frame_like_its_player():
    """Casting the rod and waiting for a bite, fainting (2 am, no health), a charged hoe, the celebration before a teleport: the game
    keeps the character on the last frame of the animation (set_base_hold_on_last_frame: FishingState.Cast, AnimateAndThen with
    hold_animation_forever, the ChargeHoe tool) until the state ends (set_base_loop). The ghost must hold it as well instead of
    casting the rod, or fainting, over and over."""
    peer = GStruct(room="farm", x=1, y=1, c=0, ba=BASE, ma=-1, bh=1)
    interp, ghost, par, step = make_ghost(peer)
    interp.call("mistrimulti_update_peer", 0)
    assert par.hold, "the ghost starts its player's held animation over and over"
    peer["bh"] = 0
    interp.call("mistrimulti_update_peer", 0)
    assert not par.hold, "the ghost keeps holding the last frame after its player went on"
    print("PASS: the ghost holds the last frame of an animation while its player does (fishing, fainting, a charged hoe)")


def test_local_pose_sends_a_held_animation():
    interp, ari = local_pose({"pause": False, "textbox": None})
    base = ari["par"]["slots"][1]["base"]
    for behavior, held in ((1, 0), (2, 1), (1, 0)):
        base["end_behavior"] = behavior
        frame = GStruct()
        interp.call("mistrimulti_local_pose", ari, frame)
        assert frame["bh"] == held, (behavior, frame)
    print("PASS: a game sends bh 1 while its character's base animation holds its last frame")


def test_ghost_holds_what_its_player_holds():
    """An item with hold_over_head selected (a crop, a fish), the seed bag while sowing, bait before a throw, an item a cutscene
    hands over: the game shows it in the character's hands (par.set_held_sprite, drawn in the HeldItem slot: Ari.gml
    check_for_held_items, AriFsm.gml Sow and Fishing, Std.gml ari_hold_item). The ghost raises its arms (the Pickup modifier)
    but its hands stayed empty."""
    held = GArray(["spr_ui_item_crop_turnip", 0, 8, 16, 8, 0])
    peer = GStruct(room="farm", x=1, y=1, c=0, ba=BASE, ma=MODIFIER, hs=held)
    interp, ghost, par, step = make_ghost(peer)
    interp.call("mistrimulti_update_peer", 0)
    assert par.held == (101, 0, 8, 16, 8, False), ("the ghost's hands are empty", par.held)
    peer["hs"] = GArray(["spr_seed_bag", 2, 4, 6, 10, 1])
    interp.call("mistrimulti_update_peer", 0)
    assert par.held == (102, 2, 4, 6, 10, True), par.held
    del peer["hs"]                                                  # put away
    interp.call("mistrimulti_update_peer", 0)
    assert par.held is None, par.held
    # Only the game's own sprites, with sane numbers.
    for hostile in (GArray(["obj_ari", 0, 0, 0, 0, 0]), GArray(["spr_missing", 0, 0, 0, 0, 0]), GArray(["spr_seed_bag", 0, 0]),
                    GArray(["spr_seed_bag", "x", 0, 0, 0, 0]), GArray(["spr_seed_bag", 0, 1e9, 0, 0, 0]), "spr_seed_bag",
                    GArray(["spr_" + "x" * 80, 0, 0, 0, 0, 0])):
        peer["hs"] = hostile
        interp.call("mistrimulti_update_peer", 0)
        assert par.held is None and not interp.warnings, (hostile, par.held, interp.warnings)
    print("PASS: the ghost holds what its player holds (an item over the head, the seed bag, bait); nothing for a hostile frame")


def test_local_pose_sends_what_the_player_holds():
    interp, ari = local_pose({"pause": False, "textbox": None})
    interp.builtins["asset_to_string"] = lambda sprite: {101: "spr_ui_item_crop_turnip", 7: "surface_7"}.get(sprite, "")
    ari["par"]["held_sprite"] = None
    frame = GStruct()
    interp.call("mistrimulti_local_pose", ari, frame)
    assert "hs" not in frame, frame
    ari["par"]["held_sprite"] = GStruct(sprite_index=101, image_index=0, x_offset=8, flipped_x_offset=8, y_offset=16, flips=False)
    interp.call("mistrimulti_local_pose", ari, frame)
    assert list(frame["hs"]) == ["spr_ui_item_crop_turnip", 0, 8, 16, 8, 0], frame
    ari["par"]["held_sprite"]["sprite_index"] = 7                  # not one of the game's named sprites: not sent
    frame = GStruct()
    interp.call("mistrimulti_local_pose", ari, frame)
    assert "hs" not in frame, frame
    print("PASS: a game sends the sprite its character holds, by name")


if __name__ == "__main__":
    test_odd_animation_numbers_do_not_restart_every_frame()
    test_two_identical_swings_both_play()
    test_swing_counter_of_the_local_player()
    test_ghost_of_a_player_in_a_menu_stands_still()
    test_local_pose_sends_a_standing_animation()
    test_ghost_holds_the_last_frame_like_its_player()
    test_local_pose_sends_a_held_animation()
    test_ghost_holds_what_its_player_holds()
    test_local_pose_sends_what_the_player_holds()
