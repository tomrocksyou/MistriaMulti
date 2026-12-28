"""Other players' characters (MistriMultiPeers.gml): odd animation numbers must not make the ghost restart its animation every frame,
and the ghost plays its animation the way the other game plays it (standing still in a menu).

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
    ghost = GStruct(par=None, remote_modifier=-1, target_x=0, target_y=0, z=0, shadow=GStruct(alpha=1.0))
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
SPRITES = {"spr_ui_item_crop_turnip": 101, "spr_seed_bag": 102, "obj_ari": 3,      # what try_string_to_asset finds
           "spr_horse_run_base": 201, "spr_horse_run_top": 202, "spr_horse_saddle": 203, "spr_horse_lut": 204, "spr_horse_shadow": 205}


class Renderable(GStruct):
    """What create_renderable gives an object: one sprite drawn at its own place and depth (obj_ari's mount layers)."""
    def __init__(self, animation=None):
        super().__init__(animation=animation, animation_frame=0, speed=1.0, x=0, y=0, x_scale=1, depth=0, depth_sub_offset=0, alpha=1.0,
                         draw_kind="normal", lut=None, teleported=0)
        self["set_lut"] = lambda texture, index: self.update(lut=texture)
        self["set_draw_kind"] = lambda kind, u, v, index: self.update(draw_kind=(kind, u, v, index))
        self["teleport"] = lambda: self.update(teleported=self["teleported"] + 1)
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
                "PlayerAnimationRuntime": lambda: par.s, "Cardinal": GStruct(South=0, West=3), "AnimationName": GStruct(Idle=0, LEN=20),
                "create_default_player_animation_assets": lambda: look, "fiddle_deserialize_vec2": lambda v: GStruct(x=-40, y=-70),
                "fiddle_get": lambda key: GStruct(par=GStruct(offset=None)), "spr_npc_shadow": "spr_npc_shadow",
                "point_distance": lambda x1, y1, x2, y2: ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5,
                "lerp": lambda a, b, t: a + (b - a) * t, "get_instance_depth": lambda y: -y, "clamp": lambda v, a, b: max(a, min(b, v)),
                "mmapi_warn_rate_limited": lambda key, mod, text: warnings.append(text), "mistrimulti_trace": lambda *a: None,
                "PLAYER_ANIMATION_DATABASE": GStruct(modifiers=GArray([None] * 7 + [GStruct()] + [None] * 12)),
                "__mistrimulti_runtime": lambda: rt, "mistrimulti_room_key": lambda: "farm", "instance_exists": lambda o: True,
                "try_string_to_asset": lambda name: SPRITES.get(name), "abs": abs,
                "DrawKind": GStruct(Normal="normal", Animal="animal"), "sprite_get_uvs": lambda sprite, index: GArray([0.25, 0.5, 0.75, 1.0])}
    interp = gml.Interpreter(builtins)
    interp.warnings = warnings
    for node in interp.load(SRC, "MistriMultiPeers.gml"):
        if node[0] != "function": interp.exec(node, {})
    ghost = GStruct(x=peer["x"], y=peer["y"], depth=0, create_renderable=lambda *a: Renderable(*a))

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
    body = ""
    for name in ("mistrimulti_local_pose", "mistrimulti_sprite_name"):
        part = BOOT[BOOT.index("function " + name + "("):]
        body += part[:part.index("\n}\n") + 3]
    interp = gml.Interpreter({"non_cutscene_pause": lambda: state["pause"], "Menu": GStruct(Textbox=7),
                              "ANCHOR": GStruct(get_menu=lambda kind: state["textbox"] if kind == 7 else None),
                              "AnimationSlot": GStruct(BaseArmLeft=1), "PlayerAnimationEndBehavior": GStruct(Normal=0, Loop=1, HoldLastFrame=2),
                              "ARI": GStruct(end_of_day_sequence=False), "round": lambda v: int(v + 0.5)})
    interp.load(body, "MistriMultiBoot.gml")
    ari = GStruct(par_anim_spd=FRAME, par=GStruct(slots=GArray([None, GStruct(base=GStruct(end_behavior=1)), None]), held_sprite=None,
                                                  alpha=1.0), is_mounted=lambda: False)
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


def test_ghost_rides_its_players_mount():
    """A player on the horse (or the giant chicken): the game draws the mount in four layers around the rider (obj_ari
    mount_per_frame: mount_main and mount_cosmetics behind, mount_top and mount_top_cosmetics in front, coloured by the variant's
    LUT), raises the rider onto its back (par_offset + the animation's player_offsets) and gives it the mount's shadow. The ghost
    played the riding animation on the ground with no mount under it."""
    mount = GArray(["spr_horse_run_base", "spr_horse_saddle", "spr_horse_run_top", "", "spr_horse_lut", 3, 2, "spr_horse_shadow", 2, -9])
    peer = GStruct(room="farm", x=100, y=50, z=0, c=3, ba=BASE, ma=-1, mt=mount)
    interp, ghost, par, step = make_ghost(peer)
    interp.call("mistrimulti_update_peer", 0)
    step()
    layers = [ghost.get(k) for k in ("mount_main", "mount_cosmetics", "mount_top", "mount_top_cosmetics")]
    assert all(isinstance(l, Renderable) for l in layers), "the ghost rides an invisible mount"
    main, cosmetics, top, top_cosmetics = layers
    assert (main["animation"], cosmetics["animation"], top["animation"], top_cosmetics["animation"]) == (201, 203, 202, None)
    assert main["animation_frame"] == 2 and top["animation_frame"] == 2 and cosmetics["animation_frame"] == 2
    assert all(l["speed"] == 0 for l in layers) and all(l["teleported"] == 1 for l in layers)   # the frames are the rider's game's
    assert main["lut"] == 204 and main["draw_kind"] == ("animal", 0.25, 0.5, 3) and top["draw_kind"] == ("animal", 0.25, 0.5, 3)
    assert [l["depth_sub_offset"] for l in layers[:3]] == [65, 64, -64], [l["depth_sub_offset"] for l in layers]
    assert all(l["x_scale"] == -1 for l in layers[:3])                         # facing west
    assert ghost["shadow"]["animation"] == 205
    assert (ghost["par_offset"]["x"], ghost["par_offset"]["y"]) == (-38, -79), ghost["par_offset"]
    peer["x"] = 110
    for _ in range(40): step()
    assert all(l["x"] == ghost["x"] and l["y"] == ghost["y"] and l["depth"] == ghost["depth"] for l in layers[:3]), \
        "the mount stays behind while its rider moves"
    del peer["mt"]                                                  # got off
    interp.call("mistrimulti_update_peer", 0)
    assert all(l["animation"] is None for l in layers), [l["animation"] for l in layers]
    assert ghost["shadow"]["animation"] == "spr_npc_shadow" and (ghost["par_offset"]["x"], ghost["par_offset"]["y"]) == (-40, -70)
    for hostile in (GArray(["obj_ari", "", "", "", "", 0, 0, "", 0, 0]), GArray(["spr_horse_run_base"]), "spr_horse_run_base",
                    GArray(["spr_horse_run_base", "", "", "", "", 0, 1e9, "", 0, 0])):
        peer["mt"] = hostile
        interp.call("mistrimulti_update_peer", 0)
        assert all(l["animation"] is None for l in layers) and not interp.warnings, (hostile, interp.warnings)
    print("PASS: the ghost of a rider has its mount under it (four layers, the LUT, the shadow, the raised rider), gone when it gets off")


def test_local_pose_sends_the_mount():
    interp, ari = local_pose({"pause": False, "textbox": None})
    names = {201: "spr_horse_run_base", 202: "spr_horse_run_top", 203: "spr_horse_saddle", 204: "spr_horse_lut", 205: "spr_horse_shadow"}
    sprites = GStruct(base_sprite=201, top_sprite=202, base_cosmetic=203, top_cosmetic=None, lut=204, lut_texture=204, lut_index="3",
                      shadow=205)
    mounted = {"on": False}
    interp.builtins.update({"asset_to_string": lambda sprite: names.get(sprite, ""), "real": float,
                            "ARI": GStruct(mount=GStruct(active_sprites=lambda: sprites), end_of_day_sequence=False)})
    ari.update(is_mounted=lambda: mounted["on"], mount_main=GStruct(animation_frame=2),
               par_offset=GStruct(x=-38, y=-79), default_par_offset=GStruct(x=-40, y=-70))
    frame = GStruct()
    interp.call("mistrimulti_local_pose", ari, frame)
    assert "mt" not in frame, frame
    mounted["on"] = True
    interp.call("mistrimulti_local_pose", ari, frame)
    assert list(frame["mt"]) == ["spr_horse_run_base", "spr_horse_saddle", "spr_horse_run_top", "", "spr_horse_lut", 3, 2,
                                 "spr_horse_shadow", 2, -9], frame["mt"]
    print("PASS: a game sends the mount its character rides (sprites by name, LUT, frame, shadow, the rider's offset)")


def test_ghost_is_as_visible_as_its_player():
    """The game does not always draw its player fully: blinking after a hit (obj_ari iframe_can_invisible: par.alpha from the
    hurtbox's ibounds), gone in the teleport (ari_teleport_to_room: par.alpha 0), and not at all once its end of day began
    (obj_ari draw returns while ARI.end_of_day_sequence: a player who fainted in the mines waits there for the others). The ghost
    was always drawn fully, so a fainted player stayed in the mines in everyone else's game until the day ended."""
    peer = GStruct(room="farm", x=1, y=1, c=0, ba=BASE, ma=-1, al=0)
    interp, ghost, par, step = make_ghost(peer)
    interp.call("mistrimulti_update_peer", 0)
    assert par.s["alpha"] == 0 and ghost["shadow"]["alpha"] == 0, ("the other player is drawn though its game hides it", par.s["alpha"])
    peer["al"] = 0.35
    interp.call("mistrimulti_update_peer", 0)
    assert par.s["alpha"] == 0.35 and ghost["shadow"]["alpha"] == 0.35
    del peer["al"]
    interp.call("mistrimulti_update_peer", 0)
    assert par.s["alpha"] == 1 and ghost["shadow"]["alpha"] == 1
    for hostile, alpha in ((7, 1), (-3, 0), ("0", 1)):
        peer["al"] = hostile
        interp.call("mistrimulti_update_peer", 0)
        assert par.s["alpha"] == alpha and not interp.warnings, (hostile, par.s["alpha"], interp.warnings)
    print("PASS: the ghost is drawn as fully as its own game draws it (blinking after a hit, the teleport, the end of the day)")


def test_local_pose_sends_how_visible_the_player_is():
    interp, ari = local_pose({"pause": False, "textbox": None})
    game = GStruct(end_of_day_sequence=False, mount=None)
    interp.builtins.update({"ARI": game, "round": lambda v: int(v + 0.5)})
    ari["par"]["alpha"] = 1.0
    for alpha, eod, sent in ((1.0, False, None), (0.3, False, 0.3), (0.0, False, 0), (1.0, True, 0)):
        ari["par"]["alpha"] = alpha
        game["end_of_day_sequence"] = eod
        frame = GStruct()
        interp.call("mistrimulti_local_pose", ari, frame)
        assert frame.get("al") == sent, (alpha, eod, frame)
    print("PASS: a game sends how visible its character is (al), nothing while it is drawn fully")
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
        ghost = gml.GInstance(target_x=x, target_y=y, z=0, remote_modifier=-1, remote_swing=0, applied_look=GStruct(assets=GArray()),
                        shadow=GStruct(x=x, y=y, depth=0, alpha=1.0, animation="spr_npc_shadow"))   # its create event's shadow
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
        ghost = gml.GInstance(target_x=x, target_y=y, z=0, remote_modifier=-1, remote_swing=0,
                        shadow=GStruct(x=x, y=y, depth=0, alpha=1.0, animation="spr_npc_shadow"))   # its create event's shadow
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
    test_ghost_of_a_player_in_a_menu_stands_still()
    test_local_pose_sends_a_standing_animation()
    test_ghost_holds_the_last_frame_like_its_player()
    test_local_pose_sends_a_held_animation()
    test_ghost_holds_what_its_player_holds()
    test_local_pose_sends_what_the_player_holds()
    test_ghost_rides_its_players_mount()
    test_local_pose_sends_the_mount()
    test_ghost_is_as_visible_as_its_player()
    test_local_pose_sends_how_visible_the_player_is()
    test_a_frame_never_names_the_character_instance_or_its_look()
    test_a_frame_with_a_number_that_is_not_a_number_is_ignored()
