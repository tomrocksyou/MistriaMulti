import json
import re
import sys
from pathlib import Path

import gml_subset as gml
from gml_subset import GArray, GStruct
import test_guestchar as G
import test_progress as P
from test_progress import ALICE, no_errors

ROOT = Path(__file__).resolve().parent.parent
GML_DIR = ROOT / "mod/mistrimulti/gml"

PRELUDE = "#macro STORY_ENABLED global.story_enabled\n"

SCENES = {
    "prologue": dict(),
    "day_zero": dict(mana=12),
    "farm_introduction": dict(items=[("hoe", 1), ("watering_can", 1), ("turnip_seeds", 15)], baths=1, tutorial=0, spell=2),
    "adeline_quest_board": dict(items=[("board_letter", 1)]),
    "dragon_day2": dict(items=[("dragon_scale", 1)]),
    "story_only": dict(items=[("story_gift", 1)], story_mode=True),
    "post_water_seal": dict(items=[("seal_shard", 1)], spell=5, mana=16),
}
SCENES["unusual_tree"] = dict(items=[("worn_axe", 1), ("tree_sap", 2)])
TOOLS = ("hoe", "watering_can", "worn_axe")
FIRST_DAY = ["prologue", "day_zero", "farm_introduction"]

FRESH = """
function mistrimulti_player_fresh() {
    var r = __mistrimulti_runtime();
    r.kit_owed = true;
    ARI.bag = { lunch: 1 };
    ARI.free_baths = 0;
    ARI.gold = 0;
    for (var i = 0; i < NpcId.LEN; i++) {
        NPCS[i].heart_points = 0;
        T2R.write(npc_id_to_string(i) + "_status", "undefined");
    }
    mistrimulti_progress_core_ready();
}

function mistrimulti_player_capture() {
    var r = __mistrimulti_runtime();
    var relations = [];
    for (var i = 0; i < NpcId.LEN; i++) {
        array_push(relations, { hearts: NPCS[i].heart_points, status: T2R.read(npc_id_to_string(i) + "_status") ?? "undefined" });
    }
    return { v: 1, uid: r.uid, world: r.world_key, day: string(CALENDAR.time), gold: ARI.gold, relations: relations,
        bag: clone_value(ARI.bag), baths: ARI.free_baths,
        character: { name: string(ARI.name), look: ARI.animation_assets().serialize() } };
}

function mistrimulti_player_restore(data) {
    var r = __mistrimulti_runtime();
    if (!mistrimulti_player_valid(data, r.uid, r.world_key)) return false;
    ARI.gold = data.gold;
    ARI.name = data.character.name;
    ARI.bag = clone_value(data.bag);
    ARI.free_baths = data.baths;
    for (var i = 0; i < NpcId.LEN; i++) {
        NPCS[i].heart_points = data.relations[i].hearts;
        T2R.write(npc_id_to_string(i) + "_status", data.relations[i].status);
    }
    r.character_owner = ARI;
    r.character_pending = false;
    r.character_phase = "done";
    r.character_loaded = true;
    mistrimulti_progress_core_ready();
    return true;
}
"""


ITEMS = sorted({name for d in SCENES.values() for name, _n in d.get("items", [])})

FIRST_ITEM = 1000


class KitNode(G.CharNode):
    extra_files = G.CharNode.extra_files + ("MistriMultiStory.gml",)
    prelude = (PRELUDE,)
    history = FIRST_DAY

    def builtins(self):
        b = super().builtins()
        e = self.engine
        self.give_fails = False
        self.gives = 0
        self.popups = []
        self.scenes = {name: self.scene(name, d) for name, d in SCENES.items()}
        e.ari.update(bag=GStruct({"hoe_of_the_host": 1}), free_baths=0, mana_max=10, learn_spell=lambda s: e.calls.append(("spell", s)),
                     set_mana=lambda v: e.calls.append(("mana", v)))
        for name in self.history:
            e.mist["scene_history"]["insert"](name)
            e.facts["cutscene_seen_" + name] = 1.0
        b.update({
            "ITEM_PROTOTYPES": GArray(list(b["ITEM_PROTOTYPES"]) + [None] * (FIRST_ITEM - len(b["ITEM_PROTOTYPES"]))
                                      + [GStruct(tool_type=1 if name in TOOLS else None) for name in ITEMS]),
            "CUTSCENES": GStruct(contains_key=lambda n: n in self.scenes, get=lambda n: self.scenes[n]),
            "mist_give_items_after_scene": self.give, "player_wake_position": lambda: GStruct(location_id=1),
            "await_popup": lambda fn, args: self.popups.append(list(args)), "spawn_tutorial": lambda t: None,
            "create_notification": lambda *a: None,
        })
        return b

    def scene(self, name, d):
        items = GArray(GStruct(item_id=FIRST_ITEM + ITEMS.index(n), quantity=q) for n, q in d.get("items", []))
        return GStruct(given_items=items, baths=d.get("baths", 0), spell_to_unlock=d.get("spell"), mana_to_set=d.get("mana"),
                       post_scene_tutorial=d.get("tutorial"), requires_story_mode=d.get("story_mode", False))

    def give(self, items, position):
        self.gives += 1
        if self.give_fails:
            self.give_fails -= 1
            raise gml.GmlError("the pockets are full")
        bag = self.engine.ari["bag"]
        for item in items:
            name = ITEMS[int(item["item_id"]) - FIRST_ITEM]
            bag[name] = bag.get(name, 0) + item["quantity"]

    def setup(self):
        super().setup()
        self.interp.globals["story_enabled"] = True
        self.interp.load(FRESH, "kit stand-ins")

    @property
    def bag(self):
        return dict(self.engine.ari["bag"])

    @property
    def ledger(self):
        text = self.engine.facts.get("mm_kit")
        return None if text is None else json.loads(text)

    def pump(self):
        self.interp.call("__mistrimulti_story_kit_pump", self.rt)


KIT = {"lunch": 1, "hoe": 1, "watering_can": 1, "turnip_seeds": 15}


def make_world(seed, history=None, guests=1, **faults):
    P.FILESYSTEMS.clear()
    P.ENGINES.clear()
    P.UIDS.clear()
    P.UIDS[1], P.UIDS[2], P.UIDS[3] = ALICE, P.BOB, P.CAROL
    node = type("Node", (KitNode,), {"history": history if history is not None else FIRST_DAY})
    world = G.World(seed, {i: node for i in range(guests + 1)}, **faults)
    for game in world.games.values():
        game.feature = G.CharDriver(game)
    return world


def join(seed, entry="new", name="Alice the first", history=None, **faults):
    world = make_world(seed, history, **faults)
    host, alice = world.games[0].node, world.games[1].node
    alice.rt["character_entry"] = entry
    G.run_until(world, lambda: alice.rt["player_ready"], 30000, "the guest's records are in")
    G.finish(world, alice, name)
    return world, host, alice


def restart(world, entry):
    return G.restart(world, 1, entry)


def stored_kit(host):
    record = G.host_file(host, ".progress.json")
    return record["data"]["sections"]["story_rewards"].get("kit")


# Tests

def test_new_guest_gets_the_kit():
    world, host, alice = join(1)
    assert alice.bag == {**KIT} and alice.engine.ari["free_baths"] == 1, ("tools, seeds, the scene's bath", alice.bag)
    assert "hoe_of_the_host" not in alice.bag, "the host's own items are not the guest's"
    assert "board_letter" not in alice.bag and "dragon_scale" not in alice.bag, "scenes the first day did not run, and the later story, are not part of it"
    assert alice.ledger == FIRST_DAY, alice.ledger
    assert ("spell", 2) in alice.engine.calls and ("mana", 12) in alice.engine.calls, alice.engine.calls
    assert alice.gives == 1
    assert G.host_file(host, ".json")["data"]["bag"] == KIT, "the inventory reaches the host's record"
    assert stored_kit(host) == FIRST_DAY, "and the ledger reaches the host's progress record"
    assert host.bag == {"hoe_of_the_host": 1} and host.gives == 0, "the host is not touched"
    no_errors(world)
    print("PASS: a new guest character in a started world gets the first tools, seeds and the scene's bath, spell and mana, once")


def test_tutorial_after_the_editor():
    world = make_world(2)
    alice = world.games[1].node
    alice.rt["character_entry"] = "new"
    G.run_until(world, lambda: alice.rt["player_ready"], 30000, "ready")
    G.run_until(world, lambda: alice.editor is not None, 30000, "the editor")
    alice.pump()
    assert alice.popups == [] and list(alice.rt["kit_tutorials"]) == [0], "the popup waits for the editor"
    G.finish(world, alice, "Alice")
    alice.pump()
    assert [list(p) for p in alice.popups] == [[0]] and list(alice.rt["kit_tutorials"]) == []
    alice.pump()
    assert [list(p) for p in alice.popups] == [[0]], "shown once"
    alice.rt["kit_tutorials"] = [0]
    alice.engine.ari["tutorials_seen"][0] = True
    alice.pump()
    assert [list(p) for p in alice.popups] == [[0]]
    print("PASS: the scene's tutorial popup comes once, after the editor, and not when it was seen")


def test_later_day_and_other_worlds():
    world, host, alice = join(3, history=FIRST_DAY + ["adeline_quest_board", "dragon_day2"])
    assert alice.bag == {**KIT, "board_letter": 1} and "dragon_scale" not in alice.bag, alice.bag
    assert alice.ledger == FIRST_DAY + ["adeline_quest_board"]
    world, host, alice = join(4, history=[])
    assert alice.bag == {"lunch": 1} and alice.ledger == [], (alice.bag, alice.ledger)
    assert stored_kit(host) == [], "the ledger says the kit was settled, with nothing in it"
    alice = restart(world, "load")
    G.run_until(world, lambda: alice.rt["player_ready"], 30000, "back")
    world.run(2000)
    assert alice.bag == {"lunch": 1} and alice.gives == 0
    world = make_world(5, history=FIRST_DAY + ["adeline_quest_board"])
    alice = world.games[1].node
    alice.scenes["adeline_quest_board"]["requires_story_mode"] = True
    alice.interp.globals["story_enabled"] = False
    alice.rt["character_entry"] = "new"
    G.run_until(world, lambda: alice.rt["player_ready"], 30000, "ready")
    assert alice.ledger == FIRST_DAY and "board_letter" not in alice.bag
    print("PASS: the kit is the first-day scenes only, on any day; a host that is not there yet owes nothing; the story mode is respected")


def test_story_spells_of_the_past_are_the_new_characters():
    world, host, alice = join(9, history=FIRST_DAY + ["dragon_day2", "post_water_seal"])
    calls = alice.engine.calls
    assert ("spell", 5) in calls and alice.engine.ari["mana_max"] == 16, ("the story's spell and mana", calls, alice.engine.ari["mana_max"])
    assert "seal_shard" not in alice.bag and "dragon_scale" not in alice.bag, ("the later scenes' items are not owed", alice.bag)
    assert ("spell", 5) not in host.engine.calls, "the host is not touched"
    no_errors(world)
    print("PASS: a new character in a world past a dragon seal has the spells and mana the story gave (not its items)")


def test_tools_of_the_past_are_the_new_characters():
    history = FIRST_DAY + ["dragon_day2", "unusual_tree"]
    world, host, alice = join(15, history=history)
    assert alice.bag == {**KIT, "worn_axe": 1}, ("the axe, not the sap or the scale, and no second hoe", alice.bag)
    assert alice.ledger == FIRST_DAY, "the ledger names the first-day scenes only"
    assert host.bag == {"hoe_of_the_host": 1} and host.gives == 0, "the host is not touched"
    alice.engine.ari["bag"].pop("worn_axe")
    world.run(9000)
    alice = restart(world, "load")
    G.run_until(world, lambda: alice.rt["player_ready"], 30000, "back")
    world.run(3000)
    assert "worn_axe" not in alice.bag and alice.gives == 0, alice.bag
    no_errors(world)
    world, host, alice = join(16)
    assert "worn_axe" not in alice.bag, alice.bag
    world = make_world(17, history=FIRST_DAY + ["unusual_tree", "post_water_seal"])
    alice = world.games[1].node
    give = alice.give
    def no_axe(items, position):
        if any(ITEMS[int(i["item_id"]) - FIRST_ITEM] == "worn_axe" for i in items):
            raise gml.GmlError("no axe")
        give(items, position)
    alice.interp.builtins["mist_give_items_after_scene"] = no_axe
    alice.rt["character_entry"] = "new"
    G.run_until(world, lambda: alice.rt["player_ready"], 30000, "ready")
    assert alice.bag == KIT and ("spell", 5) in alice.engine.calls, (alice.bag, alice.engine.calls)
    assert any("unusual_tree" in str(w) for w in world.games[1].warnings), world.games[1].warnings
    print("PASS: a new character in a world past the story scene that gives the axe has the axe, once, and nothing else of that scene")


def test_rejoin_gets_nothing():
    world, host, alice = join(6)
    alice.engine.ari["bag"]["turnip_seeds"] = 9
    world.run(9000)
    before = G.host_file(host, ".json")
    for entry in ("load", "load", "new"):
        alice = restart(world, entry)
        if entry == "new":
            G.run_until(world, lambda: alice.question() is not None, 30000, "the question")
            alice.question().tap("Keep mine")
        G.run_until(world, lambda: alice.rt["player_ready"], 30000, "ready")
        world.run(3000)
        assert alice.bag == {**KIT, "turnip_seeds": 9} and alice.gives == 0 and alice.engine.ari["free_baths"] == 1, (entry, alice.bag)
        assert alice.ledger == FIRST_DAY, 1
        assert len(alice.rt["kit_tutorials"]) == 0, 2
        assert alice.popups == [], (entry, alice.ledger, alice.rt["kit_tutorials"], alice.popups)
        assert alice.rt["kit_owed"] is False
    no_errors(world)
    print("PASS: Load Game, a second join and 'Keep mine' restore the record and give nothing again")


def test_new_character_gets_the_kit_again():
    world, host, alice = join(7)
    alice.engine.ari["bag"]["turnip_seeds"] = 0
    del alice.engine.ari["bag"]["hoe"]
    world.run(9000)
    alice = restart(world, "new")
    G.run_until(world, lambda: alice.question() is not None, 30000, "the question")
    alice.question().tap("New character")
    G.run_until(world, lambda: alice.editor is not None, 30000, "the editor")
    assert alice.bag == KIT and alice.ledger == FIRST_DAY and alice.engine.ari["free_baths"] == 1, alice.bag
    G.finish(world, alice, "Alice the second")
    assert G.host_file(host, ".json")["data"]["bag"] == KIT and stored_kit(host) == FIRST_DAY
    old = G.slots(host)[1]["core"]
    assert old["data"]["bag"] == {"lunch": 1, "watering_can": 1, "turnip_seeds": 0}, "the old character is kept aside"
    alice = restart(world, "load")
    G.run_until(world, lambda: alice.rt["player_ready"], 30000, "back")
    world.run(2000)
    assert alice.bag == KIT and alice.gives == 0
    no_errors(world)
    print("PASS: a guest who picks 'New character' gets the kit again; the character that replaces it is not given a third")


def test_records_without_a_kit_are_left_alone():
    world, host, alice = join(8)
    path = "data/worlds/" + P.WORLD + "/players/" + ALICE.replace(":", "_") + ".progress.json"
    record = json.loads(host.fs.files[path])
    del record["data"]["sections"]["story_rewards"]["kit"]
    host.fs.files[path] = json.dumps(record)
    world.run(9000)
    alice = restart(world, "load")
    G.run_until(world, lambda: alice.rt["player_ready"], 30000, "back")
    world.run(3000)
    assert alice.gives == 0 and alice.bag == KIT and alice.ledger is None, alice.ledger
    world, host, alice = join(9)
    for suffix in ("", ".bak", ".tmp"):
        host.fs.files.pop("data/worlds/" + P.WORLD + "/players/" + ALICE.replace(":", "_") + ".progress.json" + suffix, None)
    alice.engine.ari["bag"].pop("hoe")
    world.run(9000)
    alice = restart(world, "load")
    G.run_until(world, lambda: alice.rt["player_ready"], 30000, "back")
    world.run(3000)
    assert alice.gives == 0 and "hoe" not in alice.bag and alice.rt["kit_owed"] is False and alice.ledger is None, (alice.bag, alice.ledger)
    print("PASS: a record from before the kit, or a core record without progress, is an old character: nothing is given")


def test_failures_are_contained():
    world = make_world(10, history=FIRST_DAY + ["adeline_quest_board"])
    alice = world.games[1].node
    alice.give_fails = 1
    alice.rt["character_entry"] = "new"
    G.run_until(world, lambda: alice.rt["player_ready"], 30000, "ready")
    assert alice.bag == {"lunch": 1, "board_letter": 1} and alice.ledger == FIRST_DAY + ["adeline_quest_board"] and alice.gives == 2, alice.bag
    assert any("could not be given" in str(w) for w in world.games[1].warnings), world.games[1].warnings
    G.finish(world, alice, "Alice")
    world.run(9000)
    assert alice.gives == 2 and alice.bag == {"lunch": 1, "board_letter": 1}, "never retried (it might have been half given)"
    world = make_world(14, history=FIRST_DAY + ["adeline_quest_board"])
    alice = world.games[1].node
    alice.engine.ari["learn_spell"] = lambda s: (_ for _ in ()).throw(gml.GmlError("no such spell"))
    alice.rt["character_entry"] = "new"
    G.run_until(world, lambda: alice.rt["player_ready"], 30000, "ready")
    assert alice.bag == {**KIT, "board_letter": 1}, alice.bag
    assert any("starter kit of scene farm_introduction could not be given" in str(w) for w in world.games[1].warnings)
    alice.rt["kit_owed"] = True
    alice.interp.call("mistrimulti_story_kit_grant")
    assert alice.gives == 2
    world = make_world(11)
    alice = world.games[1].node
    alice.scenes.pop("farm_introduction")
    alice.rt["character_entry"] = "new"
    G.run_until(world, lambda: alice.rt["player_ready"], 30000, "ready")
    assert alice.ledger == ["prologue", "day_zero"] and alice.bag == {"lunch": 1}
    world = make_world(12)
    alice = world.games[1].node
    alice.interp.builtins["CUTSCENES"] = GStruct(contains_key=lambda n: (_ for _ in ()).throw(gml.GmlError("no table")), get=None)
    alice.rt["character_entry"] = "new"
    G.run_until(world, lambda: alice.rt["player_ready"], 30000, "ready")
    assert alice.rt["kit_owed"] is False and alice.bag == {"lunch": 1}
    assert any("starter kit could not be given" in str(w) for w in world.games[1].warnings)
    no_errors(world)
    print("PASS: a failing gift, an unknown scene and unreadable data are contained and never retried")


def test_record_validation():
    world = make_world(13)
    node = world.games[1].node

    def valid(value):
        return node.call("mistrimulti_progress_section_valid", "story_rewards", node.data({"init": True, "paid": {}, **value}))
    assert valid({}) and valid({"kit": []}) and valid({"kit": ["farm_introduction", "day_zero"]})
    assert not valid({"kit": "farm_introduction"}) and not valid({"kit": {"a": 1}}) and not valid({"kit": [1]})
    assert not valid({"kit": ["x"] * 17}) and not valid({"kit": ["x" * 97]}) and not valid({"kit": [""]})
    print("PASS: the kit ledger in a record is validated (list of at most 16 names)")


def test_wiring():
    data = (GML_DIR / "MistriMultiPlayerData.gml").read_text()
    fresh = data[data.index("function mistrimulti_player_fresh()"):]
    fresh = fresh[:fresh.index("\n}\n")]
    assert "r.kit_owed = true;" in fresh, "a new character raises the flag"
    assert "kit_owed" not in data[:data.index("function mistrimulti_player_fresh()")] and "kit_owed" not in data[data.index("function mistrimulti_player_fresh()") + len(fresh):], \
        "only a new character raises it (not a restore)"
    story = (GML_DIR / "MistriMultiStory.gml").read_text()
    tick = story[story.index("function mistrimulti_story_tick()"):]
    tick = tick[:tick.index("\n}\n")]
    assert 'if (r.mode == "join") __mistrimulti_story_kit_pump(r);' in tick
    progress = (GML_DIR / "MistriMultiProgress.gml").read_text()
    fresh = progress[progress.index("function mistrimulti_progress_fresh()"):]
    fresh = fresh[:fresh.index("\n}\n")]
    assert fresh.index("mistrimulti_progress_restore(") < fresh.index("mistrimulti_story_kit_grant()"), "the kit comes after the defaults wipe the ledger"
    assert 'r[$ "kit_owed"] == true' in fresh and "r.kit_owed = false;" in fresh
    reset = progress[progress.index("function mistrimulti_progress_reset_session()"):]
    assert "r.kit_owed = false;" in reset[:reset.index("\n}\n")], "a new session starts without the flag"
    assert 'T2R.write("mm_kit", is_array(v[$ "kit"])' in progress, "a restored record replaces the ledger (an old one has none)"
    assert "mistrimulti_story_kit_scenes" in story and '"farm_introduction"' in story
    manifest = (ROOT / "mod/mistrimulti/manifest.toml").read_text()
    assert "await_popup" not in manifest and "spawn_tutorial" not in manifest, "no new hook is needed"
    print("PASS: wiring: the flag, the order in the progress start, the pump in the story tick, the ledger in the record")


def main():
    tests = [value for name, value in sorted(globals().items()) if name.startswith("test_")]
    only = sys.argv[1:]
    for test in tests:
        if not only or test.__name__ in only:
            test()
    print("ALL PASS")


if __name__ == "__main__":
    main()
