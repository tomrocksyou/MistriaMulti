"""Without a multiplayer session every hook of the mod must leave the game alone."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gml_subset as gml
from gml_subset import GArray, GStruct

GML = Path(__file__).resolve().parents[1] / "mod" / "mistrimulti" / "gml"
SOURCES = {p.name: p.read_text(encoding="utf-8") for p in sorted(GML.glob("*.gml"))}
ENUMS = set(re.findall(r"\b([A-Z][a-z][A-Za-z]*)\.[A-Z]\w*", "\n".join(SOURCES.values())))
TELLS = ("F8", "CONTROL+F6")  # keys that only show a text
PLACES = {"Farm": 3, "Dungeon": 9}


class Enum(GStruct):
    def __init__(self, name):
        super().__init__()
        self.name = name

    def __contains__(self, key):
        return True

    def __getitem__(self, key):
        if key == "LEN":
            return 500
        return PLACES.get(key, f"{self.name}.{key}") if self.name == "LocationId" else f"{self.name}.{key}"


class Game(GStruct):
    """A thing of the game: writing to it is noted."""
    writes = []

    def __setitem__(self, key, value):
        self.writes.append(key)
        super().__setitem__(key, value)

    def pop(self, key, *rest):
        self.writes.append("-" + key)
        return super().pop(key, *rest)


class Names(dict):
    """Everything the mod asks the game for; what is not here is noted."""
    missing = []

    def __contains__(self, key):
        if not super().__contains__(key):
            self.missing.append(key)
            return False
        return True


def game_list(items=()):
    items = list(items)

    def change(*a):
        Game.writes.append("list")
    return Game(count=lambda: len(items), get=lambda i: items[int(i)], push=change, clear=change, set=change, is_empty=lambda: not items)


class Solo:
    def __init__(self):
        self.interp = gml.Interpreter()
        self.hooks, self.keys, self.warnings, self.calls = [], [], [], []
        self.files, self.time, self.on_title, self.setup = {}, 1000000, True, GStruct()
        b = self.interp.builtins = Names(self.interp.builtins)
        b.update({name: Enum(name) for name in ENUMS})
        for kind in ("on", "filter", "guard", "override"):
            b["mmapi_" + kind] = lambda hook, fn, opts=None, kind=kind: self.hooks.append((kind, hook, fn))
        quiet = lambda *a: None
        for name in ("mmapi_register", "mmapi_mod_declare", "mmapi_log_info", "mmapi_log_warn", "mmapi_log_flush", "mmapi_debug_register_fn",
                     "directory_create", "vault_close_all_vaults"):
            b[name] = quiet
        b["mmapi_log_error"] = lambda who, text: self.warnings.append(text)
        b["mmapi_warn_rate_limited"] = lambda key, who, text: self.warnings.append(text)
        b["mmapi_mod_data_dir"] = lambda name: "C:/data"
        b["mmapi_config_load"] = lambda name: GStruct()
        b["mmapi_hotkey_vk_from_name"] = b["mmapi_hotkey_binding_from_name"] = lambda name: name
        b["mmapi_hotkey_register"] = b["mmapi_hotkey_register_binding"] = lambda key, fn: self.keys.append((key, fn))
        b.update(round=round, abs=abs, string_lower=str.lower, clamp=lambda v, low, high: min(max(v, low), high), is_bool=lambda v: isinstance(v, bool),
                 string_pos=lambda part, text: text.find(part) + 1, string_upper=str.upper, frac=lambda v: v % 1)
        b["object_create"] = lambda *a: "peer"
        for name in ("random_set_seed", "randomize", "irandom_range", "create_notification", "instance_create_layer", "instance_destroy",
                     "keyboard_check_pressed", "game_restart"):
            b[name] = self.call(name)
        b["save_text_file"] = lambda path, text: self.write(path, text)
        b["file_rename"] = lambda old, new: self.write(new, self.files.pop(old))
        b["file_delete"] = lambda path: self.files.pop(path, None)
        b["file_exists"] = lambda path: path in self.files
        b["try_read_json_file"] = lambda path: gml.from_json(self.files[path]) if path in self.files else None
        b["get_timer"] = lambda: self.time
        b.update(obj_ari="obj_ari", obj_museum="obj_museum", Setup=self.setup, room=1, vk_escape=27, self_id=None,
                 CONFIG_DIRECTORY="C:/fom", LETTERS=None, QUESTS=None)
        b["instance_exists"] = lambda what: self.on_title if what is self.setup else not self.on_title if what == "obj_ari" else False
        b["instance_find"] = lambda what, n: self.ari_inst
        b.update(total_days=lambda: 5, List=lambda *a: game_list(), EmptyList=lambda *a: game_list())
        self.ari_inst = Game(x=40, y=50, cell_select=Game(x=5, y=5))
        b["ANCHOR"] = Game(open_menus=game_list(), get_menu=lambda kind: None, popup_is_open=lambda: False, screen_canvas=Game(),
                           wrap_for_local=lambda text: text)
        b["LOAD_SEQUENCE"] = Game(is_active=lambda: False)
        self.world()
        b["SaveManager"] = lambda *a: GStruct()
        tops = []
        for name, text in SOURCES.items():
            tops += [node for node in self.interp.load(text, name) if node[0] != "function"]
        for node in tops:
            self.interp.exec(node, {})
        self.interp.functions["mistrimulti_savespace_rebuild_menu"] = quiet
        b["location_id_to_string"] = lambda i: next((k.lower() for k, v in PLACES.items() if v == i), "room" + str(i))
        self.rt = self.interp.call("__mistrimulti_runtime")

    def call(self, name):
        def fn(*a):
            self.calls.append(name)
            return 1
        return fn

    def write(self, path, text):
        self.calls.append("write " + path)
        self.files[path] = text

    def world(self):
        """A singleplayer world that was just loaded."""
        b = self.interp.builtins
        ari = Game(name="Solo", end_of_day_status=None, end_of_day_sequence=False, used_object_today=Game(), get_gold=lambda: 500,
                   has_seen_arena_level_today=True, inventory=Game(), held_item=lambda: None)
        farm = Game(node_object_id=GArray(), node_parent=GArray(), dyn_index=None, lost_items=game_list(), location_id=PLACES["Farm"])
        b.update(ARI=ari, GRID=farm, GRIDS=GArray([farm] * 12), CURRENT_LOCATION_ID=PLACES["Farm"],
                 CALENDAR=Game(time=86400), CLOCK=Game(time=100, side_buffer=0), QUEST_LOG=Game(active=Game(contains_key=lambda key: True)),
                 GAME_STATS=Game(), TALLIES=Game(), STORAGE_NODES=game_list(), FISH_TRAP_TIMESTAMP=None,
                 Game=Game(unique_identifier=42))

    # The calls the game makes

    def node(self, object_id, **more):
        proto = Game(more.pop("proto", {}))
        return Game(object_id="ObjectId." + object_id, prototype=proto, top_left_x=4, top_left_y=4, parent_grid=self.interp.builtins["GRID"],
                    renderer=Game(x=32, y=32), **more)

    def subjects(self, hook):
        b = self.interp.builtins
        item = lambda use: Game(item_id=7, infusion=None, prototype=Game(use="ItemUse." + use, tool_type="ToolType.PickAxe", quality=1, object=3))
        nodes = [self.node("BigBell"), self.node("CaldarusDragonswornStatue"), self.node("Chair", proto={"restoration": Game()}),
                 self.node("StableCraftingTable", blueprint_id=1), self.node("TesseraeTree"), self.node("BabyCradle"), self.node("Chair"),
                 self.node("Bed", proto={"bed_kind": 1}), self.node("Chest", inventory=Game(total_items=lambda: 0)),
                 self.node("Chest", proto={"chest": Game()}), self.node("Crop")]
        mon = Game(hit_points=20, skip_destroy_logic=True)
        runner = Game(itinerary=game_list([1, 2]))
        level = Game(impl="DungeonImpl.Enemy", is_side_room=False)
        return {
            "tool.targets": [(game_list([Game(x=4, y=4)]), Game(x=4, y=4, range_pattern=1, cardinal=0, item=Game(item_id=1, prototype=Game(tool_type="ToolType." + t, quality=1))))
                             for t in ("PickAxe", "Axe", "Shovel", "Hoe", "WateringCan")],
            "items.use_guard": [(item(u),) for u in ("PlaceObject", "Blueprint", "Flooring", "Wallpaper", "PlaceTile")],
            "object.interact": [(n,) for n in nodes],
            "game.new_day": [(Game(total_days=5),)],
            "game.save_guard": [(Game(save_path="C:/fom/saves/game-42.sav"),)],
            "crafting.pay_component_costs": [(Game(item_id=3, quantity=1, context=0),)],
            "dungeon.treasure_chest": [(Game(x=32, y=32, node=nodes[9]),)],
            "resource.node_picked": [(Game(result="rock", destroyed=True, burn=False, effect_override=None, node=nodes[6], x=4, y=4),)],
            "game.room_changed": [(Game(previous=1, current=2),)],
            "save.game_saving": [(Game(save_path="C:/fom/saves/game-42.sav"),)],
            "save.game_loaded": [(Game(save_path="C:/fom/saves/game-42.sav"),)],
            "player.gold_delta": [(v, Game(player=b["ARI"])) for v in (100, -50)],
            "player.renown_delta": [(10, Game(player=b["ARI"]))],
            "renown.level_gained": [(Game(old_level=1, new_level=2),)],
            "npc.heart_points": [(20, Game(id=4))],
            "dialogue.romance_prompt_guard": [(Game(npc_id=4, speaker=None, path="x"),)],
            "game.title_entered": [],
            "ui.menu_opened": [(Game(menu=Game(end_sequence=1, adopt_animal_to_building=1, select_location=1), kind="Menu." + k),)
                               for k in ("Map", "Eod", "Adoption", "Settings", "Crafting", "Storage", "Museum")],
            "ui.draw_gui": [(1,)] * 3,
            "local.missing": [(None, Game(key="misc_local/unknown", language=0))],
            "local.get": [("Saved!", "misc_local/save_complete"), ("Chair", "x/name")],
            "clock.time_advance": [(v, Game(time=100, side_buffer=0)) for v in (0, 10)],
            "game.clock_tick": [(Game(time=100, side_buffer=0),)] * 4,
            "player.pass_out": [(Game(faint=True),)],
            "animal.production_gate": [(v, Game(animal=Game(), stable=Game(), production=Game(), is_happy=True)) for v in (True, False)],
            "animal.product_drops": [(Game(normal_products=game_list([1]), golden_products=game_list()), Game(stable=Game(building=Game())))],
            "input.take_press": [(Game(subject=n, input_id=1, local_key="misc_local/" + k, interaction=Game()),)
                                 for n in nodes[:1] for k in ("interact", "propose", "add_bait", "open", "feed", "pet", "name_plate", "pick_up")],
            "furniture.place_guard": [(Game(grid=b["GRID"], x=4, y=4, proto=Game(object_id=3), stack_count=0, rotation=0),)],
            "combat.tarball_grid": [(Game(can_pick_grid_objects=True, can_chop_grid_objects=True, x=1, y=1), None)],
            "dungeon.runner_created": [(Game(runner=runner),)],
            "dungeon.room_build_begin": [(Game(level=level, floor=3, runner=runner),)],
            "dungeon.floor_built": [(Game(level=level, floor=3, runner=runner),)],
            "dungeon.ladder_spawn": [(Game(runner=runner, x=5, y=5),)] * 2,
            "combat.damage": [(Game(damage=9), Game(parent_id=mon))],
            "monster.step_end": [(mon,)],
            "object.chest_open_guard": [(Game(node=nodes[9], x=4, y=4, source=s),) for s in ("interact", "slash")],
            "request_board.fetch_pool": [(Game(random_pool=game_list(["a"])), None)],
            "request_board.fetch_pool_ready": [(Game(),)],
        }[hook]

    def frames(self, label, count=1200):
        self.warnings.clear(), self.calls.clear(), Game.writes.clear(), Names.missing.clear()
        draws = [fn for _, hook, fn in self.hooks if hook == "ui.draw_gui"]
        for _ in range(count):
            self.time += 16667
            for fn in draws:
                self.interp.invoke(fn, [1])
        assert self.interp.call("__mistrimulti_menu")["frames"] >= count - 5, "the frames did not run"
        got = {k: v[:6] for k, v in (("warns", self.warnings), ("calls", self.calls), ("writes", Game.writes), ("misses", sorted(set(Names.missing)))) if v}
        assert not got, f"{label}, frames: {got}"

    def check(self, label, skip=()):
        """Runs every hook and key once; anything that reaches the game is a fault."""
        faults, runs = [], 0
        for kind, hook, fn in self.hooks + [("key", key, fn) for key, fn in self.keys if key not in skip]:
            for args in [()] if kind == "key" else self.subjects(hook):
                before = args[0] if args else None
                self.warnings.clear(), self.calls.clear(), Game.writes.clear(), Names.missing.clear()
                try:
                    out = self.interp.invoke(fn, list(args)[:len(fn.params)])
                except gml.GmlError as error:
                    out = None
                    faults.append(f"{hook} {fn.name}: stops with {error}")
                runs += 1
                allowed = {"mmdg_full"} if hook == "combat.damage" else set()
                if kind == "filter" and out is not None and out is not before and out != before or kind == "guard" and out is False or kind == "override" and out is not None:
                    faults.append(f"{hook} {fn.name}: answers {out}")
                for what, got in (("warns", self.warnings), ("calls", self.calls), ("writes", [w for w in Game.writes if w not in allowed]), ("misses", Names.missing)):
                    if got:
                        faults.append(f"{hook} {fn.name}: {what} {got[:4]}")
        assert not faults, label + ":\n  " + "\n  ".join(dict.fromkeys(faults))
        return runs


def test_never_in_multiplayer():
    solo = Solo()
    solo.on_title = False
    runs = solo.check("never in multiplayer", skip=TELLS)
    names = {hook for _, hook, _ in solo.hooks}
    print(f"PASS: {len(solo.hooks)} handlers on {len(names)} hooks and the keys, {runs} calls: a game without multiplayer is left alone")

    solo.frames("never in multiplayer")
    print("PASS: 20 s of frames in a game without multiplayer: nothing written, shown or changed")


def leave_a_session(mode):
    """A multiplayer game in the middle of everything, left for the title screen."""
    solo = Solo()
    slot = 0 if mode == "host" else 1
    call = solo.interp.call
    solo.interp.builtins["irandom_range"] = lambda a, b: 12345
    solo.files["C:/data/control.json"] = {"enabled": True, "mode": mode, "id": slot, "epoch": "epoch0001", "bridge": f"C:/data/bridge_{slot}",
                                          "uid": "local:" + "0" * 32}
    space = call("__mistrimulti_savespace")
    space.update(active=True, solo_dir="C:/fom", mode=mode)
    solo.interp.builtins["CONFIG_DIRECTORY"] = "C:/fom/multiplayer"
    call("mistrimulti_initialize")
    rt = solo.rt
    assert rt["enabled"] is True and rt["mode"] == mode, (rt.get("warning"), solo.warnings)
    solo.on_title = False
    rt.update(mask=3, player_ready=True, room_settled=True, player_owner=solo.interp.builtins["ARI"], world_path="C:/data/w", world_key="w_42")
    made = []
    for name in sorted(solo.interp.functions):
        if re.fullmatch(r"__mistrimulti_(ranch|dr|clock|ct|story|wallet|renown|seals|museum|ft|rb|marry|hearts|guestsave)|mistrimulti_(dg|farm)_state", name):
            call(name)
            made.append(name)
    assert len(made) >= 12, made
    old = solo.node("BigBell")
    rt["ranch"].update(synced=True, busy="r1", busy_until=10 ** 9, applying=1, talk=old, use=GStruct(t=0, item=None))
    rt.update(site_box=old, laid=GArray([1]), watches=GArray([1]), laid_today=GArray([1]), map_menu=old)
    rt["dg"].update(f=4, st="live", my_run=77, my_seed=5, run=77, seed=5, au=0, held_at=0)
    rt["dr"].update(seed=99, reseed=1)
    rt["clock"].update(others=2, holding=True, eod_day=1, hold=lambda: None)
    if isinstance(rt.get("guestsave"), dict):
        rt["guestsave"]["in_session"] = True
    solo.on_title = True
    for _, hook, fn in solo.hooks:
        if hook == "game.title_entered":
            solo.interp.invoke(fn, [Game(from_game=True)])
    assert solo.interp.builtins["CONFIG_DIRECTORY"] == "C:/fom" and space["active"] is False, "the solo saves are not back"
    solo.world()
    solo.on_title = False
    solo.interp.builtins["irandom_range"] = solo.call("irandom_range")
    return solo


def test_after_leaving():
    for mode in ("host", "join"):
        solo = leave_a_session(mode)
        solo.hooks.reverse()
        solo.check("a solo game after leaving as " + mode, skip=TELLS)
        solo.hooks.reverse()
        solo.check("a solo game after leaving as " + mode, skip=TELLS)
        solo.frames("a solo game after leaving as " + mode)
    print("PASS: a solo game loaded after leaving a multiplayer world (as host, as guest) is left alone, with everything half done in it")


def test_quest_page():
    """The journal's page is wrapped in every game: alone it must show the same page."""
    solo = Solo()
    solo.on_title = False
    for context in ("Journal", "RequestBoard", "TaliChallengeBoard"):
        shown = []
        menu = GStruct(context="QuestLogContext." + context, setup_right_page=shown.append)
        for _, hook, fn in solo.hooks:
            if hook == "ui.menu_opened":
                solo.interp.invoke(fn, [Game(menu=menu, kind="Menu.QuestLog")])
        solo.interp.invoke(menu["setup_right_page"], ["a_quest"])
        assert shown == ["a_quest"], (context, shown)
    assert not solo.warnings, solo.warnings
    print("PASS: the quest page opens as in the game itself")


if __name__ == "__main__":
    failed = 0
    for test in [test_never_in_multiplayer, test_after_leaving, test_quest_page]:
        try:
            test()
        except Exception as error:
            failed += 1
            if "-v" in sys.argv:
                raise
            print(f"FAIL: {test.__name__}: {type(error).__name__}: {error}")
    print(f"{failed} FAILED" if failed else "ALL PASS")
    sys.exit(1 if failed else 0)
