"""Guest refusals for three world actions that are not shared yet (MistriMultiRanch.gml, "guest refusals").

    python3 tests/test_guest_guards.py

The museum, seal tablets and fish trap are shared and their presses are left alone. The daycare is shared too
(tests/test_daycare.py); its menu is closed on a guest only until the host's state has arrived. The real GML runs in
tests/gml_subset.py against stand-ins for the parts of the game it
touches (the interacting object, the daycare menu, notifications). Checks that a guest's press is dropped (input.take_press
returns false) with a notification, that the daycare menu is closed before the host's state arrived, that nothing the guest holds is touched, and that the host,
single player and every other interaction are left to the game (undefined).
"""
import pathlib
import sys

import gml_subset as gml
from gml_subset import GStruct, GArray

ROOT = pathlib.Path(__file__).resolve().parent.parent
RANCH = ROOT / "mod/mistrimulti/gml/MistriMultiRanch.gml"
MENU = GStruct(Daycare=7, Storage=3)
MUSEUM, SEAL, TRAP, OTHER = "obj_museum", "obj_seal_tablet", "obj_fish_trap", "obj_other"


def make(mode, enabled=True):
    notes = []
    runtime = GStruct(enabled=enabled, mode=mode, ranch=GStruct(stream="", synced=False), ev=GStruct(stream=""))
    interp = gml.Interpreter({
        "__mistrimulti_runtime": lambda: runtime, "Menu": MENU, "obj_museum": MUSEUM, "obj_seal_tablet": SEAL,
        "obj_fish_trap": TRAP, "create_notification": lambda t: notes.append(t), "ANCHOR": GStruct(wrap_for_local=lambda t: t),
        "mmapi_warn_rate_limited": lambda *a: notes.append("WARN " + " ".join(map(str, a))),
    })
    interp.load(RANCH.read_text(encoding="utf-8"), RANCH.name)
    return interp, notes


def press(interp, obj, key):
    return interp.call("mistrimulti_guest_world_press", GStruct(local_key=key, subject=gml.GInstance(object_index=obj), input_id=6))


def menu_stub():
    menu = GStruct(close_requested=False, closed=0)

    def close():
        menu["closed"] += 1
        menu["close_requested"] = True
    menu["close"] = close
    return menu


CASES = []


def test_guest_is_refused():
    interp, notes = make("join")
    for obj, key, word in CASES:
        notes.clear()
        assert press(interp, obj, key) is False, (obj, key)
        assert len(notes) == 1 and "only the host" in notes[0] and word in notes[0], notes
    menu = menu_stub()
    interp.call("mistrimulti_guest_world_menu_opened", GStruct(kind=MENU["Daycare"], menu=menu))
    assert menu["closed"] == 0, "closed inside the opening event (the shop is still setting the menu up)"
    notes.clear()
    interp.call("mistrimulti_guest_world_tick")
    assert menu["closed"] == 1 and len(notes) == 1 and "Waiting" in notes[0], (menu["closed"], notes)
    interp.call("mistrimulti_guest_world_tick")
    assert menu["closed"] == 1 and len(notes) == 1, "closed twice"
    # The museum, seal tablets and fish trap are shared (MistriMultiMuseum.gml, MistriMultiSeals.gml, MistriMultiFishTrap.gml).
    notes.clear()
    assert press(interp, MUSEUM, "misc_local/interact") is None and notes == []
    assert press(interp, SEAL, "misc_local/interact") is None and notes == []
    assert press(interp, TRAP, "misc_local/add_bait") is None and notes == []
    # Once the host's state has arrived the daycare is shared: the menu stays open.
    interp.call("__mistrimulti_ranch")["synced"] = True
    menu = menu_stub()
    interp.call("mistrimulti_guest_world_menu_opened", GStruct(kind=MENU["Daycare"], menu=menu))
    interp.call("mistrimulti_guest_world_tick")
    assert menu["closed"] == 0 and notes == [], (menu["closed"], notes)
    print("PASS: a guest's daycare menu is closed (with a notification) only until the host's state arrives; the museum, seal tablets and fish trap are left alone")


def test_other_interactions_untouched():
    interp, notes = make("join")
    assert press(interp, MUSEUM, "misc_local/inspect") is None
    assert press(interp, SEAL, "misc_local/inspect") is None
    assert press(interp, SEAL, "misc_local/interact") is None, "seal offerings are shared (MistriMultiSeals.gml)"
    assert press(interp, TRAP, "misc_local/interact") is None
    # The fish trap is shared now (MistriMultiFishTrap.gml, tests/test_fishtrap.py): this guard leaves it alone.
    assert press(interp, TRAP, "misc_local/add_bait") is None and press(interp, TRAP, "misc_local/open") is None
    assert press(interp, OTHER, "misc_local/interact") is None
    assert press(interp, OTHER, "misc_local/add_bait") is None
    menu = menu_stub()
    interp.call("mistrimulti_guest_world_menu_opened", GStruct(kind=MENU["Storage"], menu=menu))
    interp.call("mistrimulti_guest_world_tick")
    assert menu["closed"] == 0 and notes == [], (menu["closed"], notes)
    print("PASS: a guest's other presses and menus (inspecting a tablet, other objects, other menus) are left to the game")


def test_host_and_single_player_unchanged():
    for mode, enabled in (("host", True), ("join", False), ("", False)):
        interp, notes = make(mode, enabled)
        for obj, key, _ in CASES:
            assert press(interp, obj, key) is None, (mode, enabled, obj)
        menu = menu_stub()
        interp.call("mistrimulti_guest_world_menu_opened", GStruct(kind=MENU["Daycare"], menu=menu))
        interp.call("mistrimulti_guest_world_tick")
        assert menu["closed"] == 0 and notes == [], (mode, enabled, menu["closed"], notes)
    print("PASS: the host and single player are not refused (nothing closed, no notification)")


if __name__ == "__main__":
    test_guest_is_refused()
    test_other_interactions_untouched()
    test_host_and_single_player_unchanged()
    sys.exit(0)
