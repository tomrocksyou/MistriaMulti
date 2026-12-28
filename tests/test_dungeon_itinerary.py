"""The shared mines itinerary does not depend on the order the game listed its rooms in (MistriMultiDungeon.gml,
mistrimulti_dg_canon_ranges).

    python3 tests/test_dungeon_itinerary.py

The game builds DUNGEON.level_ranges (each floor's candidate rooms) from struct_get_names of a fiddle table, and that order
differs between game processes. Found in the real game: with the same run seed the PC and the laptop walked different rooms,
so the host refused every floor of the guest ("off") and nothing in the mines was shared. The real GML runs in
tests/gml_subset.py: two games whose lists hold the same rooms in different orders must end with identical lists, sorted by
room name, and a shuffle seeded the same way must then pick the same rooms. Missing or odd data is left alone.
"""
import pathlib
import random

import gml_subset as gml
from gml_subset import GStruct, GArray

ROOT = pathlib.Path(__file__).resolve().parent.parent
DUNGEON = ROOT / "mod/mistrimulti/gml/MistriMultiDungeon.gml"
EVENTS = ROOT / "mod/mistrimulti/gml/MistriMultiEvents.gml"
ROOMS = ["rm_mines_upper_snake", "rm_mines_upper_amoeba", "rm_mines_upper_muscle", "rm_mines_upper_boomerang",
         "rm_mines_upper_crossroad", "rm_mines_upper_floor1"]


def make(ranges):
    dg = None if ranges is None else GStruct(level_ranges=GArray([GArray(list(r)) for r in ranges]))
    interp = gml.Interpreter({"asset_to_string": lambda rm: rm, "DUNGEON": dg})
    interp.load(EVENTS.read_text(encoding="utf-8"), EVENTS.name)  # mistrimulti_text_before
    interp.load(DUNGEON.read_text(encoding="utf-8"), DUNGEON.name)
    interp.dg = dg
    return interp


def lists(interp):
    return [list(r) for r in interp.dg["level_ranges"]]


def shuffle_pick(lst, seed):
    rng = random.Random(seed)
    a = list(lst)
    for i in range(len(a) - 1):
        j = rng.randint(i, len(a) - 1)
        a[i], a[j] = a[j], a[i]
    return a[0]


def test_orders_converge():
    rng = random.Random(7)
    base = [rng.sample(ROOMS, k) for k in (1, 3, 5, 6, 2, 4)]
    host = make(base)
    guest = make([list(reversed(r)) for r in base])
    host.call("mistrimulti_dg_canon_ranges")
    guest.call("mistrimulti_dg_canon_ranges")
    assert lists(host) == lists(guest), (lists(host), lists(guest))
    assert all(r == sorted(r) for r in lists(host)), lists(host)
    assert [sorted(r) for r in base] == lists(host), "rooms were added or lost"
    for seed in range(50):
        assert [shuffle_pick(r, seed) for r in lists(host)] == [shuffle_pick(r, seed) for r in lists(guest)]
    print("PASS: rooms listed in different orders end up identical and sorted, so the same seed picks the same rooms")


def test_idempotent_and_safe():
    interp = make([ROOMS[::-1], ROOMS])
    interp.call("mistrimulti_dg_canon_ranges")
    once = lists(interp)
    interp.call("mistrimulti_dg_canon_ranges")
    assert lists(interp) == once
    make(None).call("mistrimulti_dg_canon_ranges")  # no DUNGEON struct yet
    odd = make([[], ["b", "a"]])
    odd.dg["level_ranges"].insert(1, 5)
    odd.call("mistrimulti_dg_canon_ranges")
    assert list(odd.dg["level_ranges"][2]) == ["a", "b"]
    print("PASS: sorting twice changes nothing; a missing DUNGEON, an empty list or a non-list entry is left alone")


def test_text_before():
    """The runtime cannot order strings (`"a" < "b"` throws there and in the harness): the mod's own comparison is Python's."""
    interp = make(None)
    words = ["", "a", "A", "b", "ab", "abc", "abd", "rm_mines_upper_snake", "rm_mines_upper_staple", "0", "10", "9", "é", "_"]
    for a in words:
        for b in words:
            assert interp.call("mistrimulti_text_before", a, b) == (a < b), (a, b)
    try:
        gml.Interpreter({}).binary("<", "a", "b", 1)
    except gml.GmlError:
        pass
    else:
        raise AssertionError("the harness orders strings, which the game cannot")
    print("PASS: names are ordered by character code without the runtime's own string comparison")


if __name__ == "__main__":
    test_text_before()
    test_orders_converge()
    test_idempotent_and_safe()
    print("all dungeon itinerary tests passed")
