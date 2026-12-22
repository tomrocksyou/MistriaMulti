"""The player record's validation (MistriMultiPlayerData.gml mistrimulti_player_valid): skills, perks, spells, stats,
inventory and relations, the parts of a guest's character the host stores and every game restores.

    python3 tests/test_player_record.py

The real function runs in tests/gml_subset.py; only the engine's tables (enums, item prototypes, Inventory) are faked, and
the character check (MistriMultiCharacter.gml, tested elsewhere) is stubbed to accept. Until now this function was only
exercised by the opt-in live test tests/test_player_data.py.
"""
import copy
from pathlib import Path
from types import SimpleNamespace

import gml_subset as gml
from gml_subset import GArray, GStruct

GML = Path(__file__).resolve().parent.parent / "mod/mistrimulti/gml/MistriMultiPlayerData.gml"
SKILLS, PERKS, SPELLS, NPCS, ARMOR, ITEMS = 3, 4, 2, 2, 2, 5
MAX_XP = [100, 200, 300]
UID, WORLD = "local:alice", "w1"


def interp():
    it = gml.Interpreter({
        "Skill": GStruct(LEN=SKILLS), "Perk": GStruct(LEN=PERKS), "Spell": GStruct(LEN=SPELLS), "NpcId": GStruct(LEN=NPCS),
        "ArmorSlot": GStruct(LEN=ARMOR), "ItemId": GStruct(LEN=ITEMS), "MAX_SKILL_LEVEL_COSTS": GArray(MAX_XP),
        "ITEM_PROTOTYPES": GArray([GStruct(max_stack=99) for _ in range(ITEMS)]),
        "try_string_to_item_id": lambda s: {"hoe": 0, "turnip": 1}.get(s),
        "Inventory": lambda *a: GStruct(deserialize=lambda slots: None), "is_nullish": lambda v: v is None, "string_pos": lambda sub, s: s.find(sub) + 1, "real": lambda v: float(v),
    })
    it.load("function mistrimulti_valid_character(c) { return is_struct(c); }\n", "stub")
    it.load(GML.read_text(), GML.name)
    return it


def slot(item=None, count=0):
    return {"required_tags": [], "item": None if item is None else {"item_id": item}, "count": count}


def record():
    stats = {f: 10 for f in ["gold", "essence", "renown", "mana_current", "mana_max", "health_current", "base_health",
                             "stamina_current", "base_stamina", "free_baths"]}
    return {"v": 1, "uid": UID, "world": WORLD, "day": "5", "character": {"v": 1, "uid": UID}, "stats": stats,
            "inventory": [slot("hoe", 1), slot("turnip", 15)] + [slot() for _ in range(8)],
            "armor": [slot() for _ in range(ARMOR)], "xp": [0, 200, 300], "perks": [True, False, False, True],
            "spells": [True, False],
            "relations": [{"hearts": 0, "status": "undefined", "gift": False, "talk": True, "spoken": 0, "gifts": ["1"],
                           "preferences": [0]} for _ in range(NPCS)]}


def valid(it, rec):
    return it.call("mistrimulti_player_valid", gml.from_json(rec), UID, WORLD)


def test_valid_record():
    it = interp()
    assert valid(it, record()) is True
    print("PASS: a well-formed record (skills at their cap, perks, spells, stats, inventory, relations) is accepted")


def test_refused_records():
    it = interp()
    def bad(label, change):
        rec = copy.deepcopy(record())
        change(rec)
        assert valid(it, rec) is False, label
    bad("another uid", lambda r: r.update(uid="local:bob"))
    bad("another world", lambda r: r.update(world="w2"))
    bad("xp over a skill's cap", lambda r: r["xp"].__setitem__(0, MAX_XP[0] + 1))
    bad("negative xp", lambda r: r["xp"].__setitem__(1, -1))
    bad("too few skills", lambda r: r["xp"].pop())
    bad("xp not a number", lambda r: r["xp"].__setitem__(2, "300"))
    bad("too many perks", lambda r: r["perks"].append(False))
    bad("perk not a bool", lambda r: r["perks"].__setitem__(0, 1))
    bad("too few spells", lambda r: r["spells"].pop())
    bad("gold over the limit", lambda r: r["stats"].__setitem__("gold", 1000000001))
    bad("stat missing", lambda r: r["stats"].pop("renown"))
    bad("stack over max", lambda r: r["inventory"].__setitem__(1, slot("turnip", 100)))
    bad("unknown item", lambda r: r["inventory"].__setitem__(1, slot("sword", 1)))
    bad("empty slot with a count", lambda r: r["inventory"].__setitem__(2, slot(None, 3)))
    bad("fractional count", lambda r: r["inventory"].__setitem__(1, slot("turnip", 1.5)))
    bad("inventory too small", lambda r: r.update(inventory=r["inventory"][:9]))
    bad("armor wrong size", lambda r: r["armor"].append(slot()))
    bad("relations wrong size", lambda r: r["relations"].pop())
    bad("unknown romance status", lambda r: r["relations"][0].update(status="married"))
    bad("partial status name", lambda r: r["relations"][0].update(status="dat"))
    bad("hearts over the limit", lambda r: r["relations"][0].update(hearts=1000001))
    bad("gift item out of range", lambda r: r["relations"][1].update(gifts=[str(ITEMS)]))
    bad("gift flag not a bool", lambda r: r["relations"][0].update(gift=0))
    print("PASS: records with skills over their cap, wrong perk or spell tables, bad stats, inventory, armor or relations are refused")


# ---- an item held by a menu is not in ARI.inventory: no record may be taken then ---------------------------------------------

SYNC = GML.with_name("MistriMultiPlayerSync.gml")
PROGRESS = GML.with_name("MistriMultiProgress.gml")


class Bag:
    """An engine Inventory: only what the snapshot and the menus need."""
    def __init__(self, *names):
        self.names = list(names)
        self.struct = GStruct(serialize=lambda: gml.from_json([slot(n, 1) for n in self.names] + [slot() for _ in range(10 - len(self.names))]),
                              is_empty=lambda: not self.names)


def holding_game():
    """A guest with a hoe and a stone lantern, running the real checkpoint functions. Returns (interp, state)."""
    st = SimpleNamespace(sent=[], menus=[], ledger=None, bag=Bag("hoe", "lantern"), rewards=Bag("ring"))
    it = interp()
    rt = GStruct(mode="join", player_ready=True, character_pending=False, player_revision=0, player_saved_revision=0,
                 player_signature="", uid=UID, world_key=WORLD, epoch="e", player_error="", progress_loaded=True,
                 progress_revision=0, progress_saved_revision=0, progress_locked=GStruct(), progress_sigs=GStruct())
    st.rt = rt
    ari = GStruct(name="A", birthday=1, pronouns=GStruct(), inventory=st.bag.struct, armor=Bag().struct, skill_xp=GArray([0] * SKILLS),
                  perks=GArray([False] * PERKS), spells_learned=GArray([False] * SPELLS),
                  animation_assets=lambda: GStruct(serialize=lambda: GStruct()))
    keys = GStruct(keys=lambda: GArray([]))
    npc = GStruct(heart_points=0, gift_flag=False, talk_flag=False, times_spoken_today=0, gifts_given=keys, known_gift_preferences=keys)
    listing = lambda items: GStruct(count=lambda: len(items), get=lambda i: items[int(i)])
    it.builtins.update({
        "ARI": ari, "NPCS": GArray([npc] * NPCS), "T2R": GStruct(read=lambda k: None), "CALENDAR": GStruct(time=5),
        "npc_id_to_string": str, "ANCHOR": GStruct(open_menus=listing(st.menus)), "obj_museum": "obj_museum",
        "instance_exists": lambda o: st.ledger is not None, "instance_find": lambda o, n: st.ledger,
        "string_byte_length": lambda s: len(s.encode()), "clone_value": copy.deepcopy,
    })
    it.load(SYNC.read_text(), SYNC.name)
    it.load(PROGRESS.read_text(), PROGRESS.name)
    it.load("""
        function __mistrimulti_runtime() { return RT; }
        function mistrimulti_charcache_remember() {}
        function mistrimulti_player_send(kind, target, peer_epoch, revision, data) { SENT(json_stringify(data)); return true; }
        function mistrimulti_progress_sections() { return ["misc"]; }
        function mistrimulti_progress_capture_section(name) { return { renown_rewards: REWARDS.serialize() }; }
        function mistrimulti_progress_send(kind, target, peer_epoch, revision, data) { SENT(json_stringify(data)); return true; }
    """, "stub")
    it.builtins.update({"RT": rt, "SENT": st.sent.append, "REWARDS": st.rewards.struct})
    return it, st


def checkpoints(it, st):
    """Both checkpoints, each with no upload in flight; returns what they sent."""
    before = len(st.sent)
    st.rt["player_saved_revision"] = st.rt["player_revision"]
    st.rt["progress_saved_revision"] = st.rt["progress_revision"]
    it.call("mistrimulti_player_checkpoint")
    it.call("mistrimulti_progress_checkpoint")
    return st.sent[before:]


def storage_menu(left, hand):
    side = GStruct(hand=hand.struct)
    return GStruct(left=left.struct, left_menu=side, right_menu=side)


def test_no_record_while_a_menu_holds_items():
    cases = {
        "the museum's Donate basket": lambda st, held: (storage_menu(held, Bag()), True),
        "the cursor in a chest, shipping bin or machine menu": lambda st, held: (storage_menu(Bag(), held), False),
        "the cursor in the backpack": lambda st, held: (GStruct(inventory=GStruct(hand=held.struct)), False),
        "the cursor in the renown chest": lambda st, held: (GStruct(inventory_ui=GStruct(hand=held.struct)), False),
    }
    for label, make in cases.items():
        it, st = holding_game()
        assert len(checkpoints(it, st)) == 2, "the first records are taken with no menu open"
        held = Bag()
        menu, is_basket = make(st, held)
        st.menus.append(menu)
        if is_basket:
            st.ledger = GStruct(menu_inst=menu)
        # The item leaves the backpack (or the reward inventory) for the menu.
        st.bag.names.remove("lantern")
        st.rewards.names.remove("ring")
        held.names.append("lantern")
        sent = checkpoints(it, st)
        assert sent == [], label + ": a record was taken without the item: " + str(sent)
        assert st.rt["player_revision"] == 1 and st.rt["progress_revision"] == 1, label
        # Put back: the next checkpoint records as usual.
        held.names.clear()
        st.bag.names.append("turnip")
        st.menus.clear()
        assert len(checkpoints(it, st)) == 2, label + ": records resume"
    print("PASS: no character record is taken while the museum basket or a menu's cursor holds an item")


def test_menus_holding_nothing_do_not_stop_records():
    it, st = holding_game()
    chest = storage_menu(Bag("turnip"), Bag())            # a chest with things in it: they are the chest's
    st.menus.extend([chest, GStruct(inventory=Bag("x").struct)])   # a menu whose `inventory` is no InventoryMenu
    st.ledger = GStruct(menu_inst=storage_menu(Bag("lantern"), Bag()))   # a basket that is not open any more
    assert len(checkpoints(it, st)) == 2
    print("PASS: an empty cursor, a chest's contents and a closed donation menu do not stop the records")


if __name__ == "__main__":
    test_valid_record()
    test_refused_records()
    test_no_record_while_a_menu_holds_items()
    test_menus_holding_nothing_do_not_stop_records()
