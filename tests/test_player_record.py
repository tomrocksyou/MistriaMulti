"""The player record's validation (MistriMultiPlayerData.gml mistrimulti_player_valid): skills, perks, spells, stats,
inventory and relations, the parts of a guest's character the host stores and every game restores.

    python3 tests/test_player_record.py

The real function runs in tests/gml_subset.py; only the engine's tables (enums, item prototypes, Inventory) are faked, and
the character check (MistriMultiCharacter.gml, tested elsewhere) is stubbed to accept. Until now this function was only
exercised by the opt-in live test tests/test_player_data.py.
"""
import copy
from pathlib import Path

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


if __name__ == "__main__":
    test_valid_record()
    test_refused_records()
