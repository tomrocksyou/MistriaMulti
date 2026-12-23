"""The game's int64 values reach the mod's validators unchanged (GameMaker's is_real is false for an int64), running the real GML.

    python3 tests/test_int64_values.py [test_name ...]

Where the values come from (decompiled game): Ari.deserialize_stats sets `mana_current = int64(...)` and `mana_max = int64(...)`
on every load, the character editor sets a birthday from `days(...)` (Time.gml: int64), and MistriMultiPlayerData's own restore
writes `int64(...)` into both. The host checks its own live capture with mistrimulti_player_valid before it stores it
(mistrimulti_player_checkpoint -> mistrimulti_player_store), so an int64 there must not read as "not a number".
Soil and water (MistriMultiTerrain.gml) on the farm use the mod's own `LocationId.Farm`; that literal is modelled as an int64
here, like the game's compiled enum literals (whether MOMI compiles mod literals the same way is for the in-game probe).
"""
import pathlib
import sys

import gml_subset as gml
from gml_subset import GStruct, GArray, Int64

ROOT = pathlib.Path(__file__).resolve().parent.parent
GML = ROOT / "mod/mistrimulti/gml"

NPCS = 3
SKILLS = 2
ITEMS = {"seaweed": 1, "fish_bait_common": 2}


def node(files, extra=None):
    b = {
        "NpcId": GStruct(LEN=NPCS), "Skill": GStruct(LEN=SKILLS), "Perk": GStruct(LEN=2), "Spell": GStruct(LEN=2),
        "ArmorSlot": GStruct(LEN=1), "ItemId": GStruct(LEN=10), "MAX_SKILL_LEVEL_COSTS": GArray([5000, 5000]),
        "ITEM_PROTOTYPES": GArray([GStruct(max_stack=99) for _ in range(10)]),
        "try_string_to_item_id": lambda s: ITEMS.get(s), "is_nullish": lambda v: v is None,
        "string_pos": lambda sub, s: s.find(sub) + 1, "Inventory": lambda: GStruct(deserialize=lambda slots: None),
        "spr_player_base_lut": 1, "sprite_get_width": lambda s: 16, "years": lambda n: Int64(n * 4 * 28 * 24 * 3600),
        "PLAYER_ANIMATION_DATABASE": GStruct(player_assets=GStruct(get=lambda n: GStruct(lut_sprite=None))),
    }
    if extra:
        b.update(extra)
    it = gml.Interpreter(b)
    for f in files:
        it.load((GML / f).read_text(encoding="utf-8"), f)
    return it


def player_record(mana=16, birthday=86400 * 3):
    slots = lambda n: GArray([GStruct(required_tags=GArray(), count=0, item=None) for _ in range(n)])
    return GStruct(
        v=1, uid="u1", world="w1", day="5000",
        character=GStruct(v=1, uid="u1", name="Ari", birthday=birthday, pronouns=GStruct(),
                          look=GStruct(assets=GArray([GStruct(name="hair", lut_index=2)]), skin_tone=3, eyes=1)),
        stats=GStruct(gold=100, essence=5, renown=0, mana_current=mana, mana_max=mana, health_current=100, base_health=100,
                      stamina_current=100, base_stamina=100, free_baths=0),
        inventory=slots(10), armor=slots(1), xp=GArray([0, 10]), perks=GArray([False, False]), spells=GArray([False, False]),
        relations=GArray([GStruct(hearts=0, status="undefined", gift=False, talk=False, spoken=0, gifts=GArray(), preferences=GArray())
                          for _ in range(NPCS)]))


def test_player_int64_stats():
    it = node(["MistriMultiCharacter.gml", "MistriMultiPlayerData.gml"])
    assert it.call("mistrimulti_player_valid", player_record(), "u1", "w1") is True, "the plain record must be valid"
    assert it.call("mistrimulti_player_valid", player_record(mana=Int64(16)), "u1", "w1") is True, \
        "a host's capture after a load (mana is an int64) was refused, so its record is never stored"
    assert it.call("mistrimulti_player_valid", player_record(birthday=Int64(86400 * 3)), "u1", "w1") is True, \
        "a character with the editor's int64 birthday was refused"
    for bad in ("16", True, None, -1, Int64(-1)):
        assert it.call("mistrimulti_player_valid", player_record(mana=bad), "u1", "w1") is False, bad
    for bad in ("3", True, Int64(-1), Int64(86400 * 4 * 28 * 24)):
        assert it.call("mistrimulti_player_valid", player_record(birthday=bad), "u1", "w1") is False, bad
    print("PASS: the host's own capture holds the game's int64 mana and birthday and is still valid")


def test_terrain_farm_literal():
    farm = GStruct(dyn_index=None)
    farm_id = Int64(0)
    it = node(["MistriMultiTerrain.gml"], {"GRIDS": GArray([farm, GStruct(dyn_index=None)]), "LocationId": GStruct(Farm=farm_id),
                                           "mistrimulti_grid_by_ref": lambda ref: "building:" + ref})
    assert it.call("mistrimulti_terrain_grid", None) is farm, "a message without a place (the farm) found no grid"
    assert it.call("mistrimulti_terrain_grid", farm_id) is farm
    assert it.call("mistrimulti_terrain_grid", 0) is farm
    assert it.call("mistrimulti_terrain_grid", 1) is None and it.call("mistrimulti_terrain_grid", True) is None
    assert it.call("mistrimulti_terrain_grid", "b72_52") == "building:b72_52"
    print("PASS: soil and water find the farm when LocationId.Farm is an int64")


TESTS = [test_player_int64_stats, test_terrain_farm_literal]

if __name__ == "__main__":
    wanted = set(sys.argv[1:])
    for t in TESTS:
        if not wanted or t.__name__ in wanted:
            t()
    print("all int64 value tests passed")
