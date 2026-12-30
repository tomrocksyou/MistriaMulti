import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
GML = ROOT / "mod/mistrimulti/gml"
DROPS, CHESTS = "MistriMultiDrops.gml", "MistriMultiContainers.gml"

MUTATIONS = [
    ("door: a quick step is not noticed", DROPS,
     "                __mistrimulti_dr_untrack(dr, rec);\n                dr.room = -2;\n                continue;\n", "                continue;\n",
     ["test_a_quick_step_through_a_door_keeps_one_copy"]),
    ("door: the items are not laid out again", DROPS,
     "                dr.room = -2;\n                continue;\n", "                continue;\n",
     ["test_items_on_the_ground_after_a_scene_in_the_same_room"]),
    ("door: an item claimed on the way out stays as a lost item", DROPS,
     "    if (rec != undefined && !instance_exists(inst)) __mistrimulti_dr_unlost(rec);\n", "",
     ["test_two_players_hopping_through_doors_lose_nothing"]),
    ("door: a refused drop is forgotten", DROPS,
     "            }\n            __mistrimulti_dr_give_back(rec);\n", "            }\n",
     ["test_a_refused_drop_comes_back_after_leaving_the_room"]),
    ("scene: shared items laid out while it runs", DROPS,
     " || __mistrimulti_dr_scene()) return;\n    dr.room = room;", ") return;\n    dr.room = room;",
     ["test_items_on_the_ground_after_a_scene_in_the_same_room"]),
    ("scene: an item thrown just before stays private", DROPS,
     "(!scene_drop || __mistrimulti_dr_was_new(dr, inst))", "!scene_drop",
     ["test_items_on_the_ground_after_a_scene_in_the_same_room"]),
    ("scene: its own items are shared", DROPS,
     "(!scene_drop || __mistrimulti_dr_was_new(dr, inst))", "true",
     ["test_items_on_the_ground_after_a_scene_in_the_same_room", "test_items_a_scene_drops_stay_with_each_viewer"]),
    ("join: the first item list clears an early drop", DROPS,
     "        __mistrimulti_dr_clear(dr, true);\n        dr.hs = stream;\n", "        __mistrimulti_dr_clear(dr, true);\n",
     ["test_a_drop_before_the_first_item_list_is_not_doubled"]),
    ("full: refused for good", DROPS,
     "                rec.state = \"new\";\n                rec.rid = \"\";\n                rec.born = __mistrimulti_runtime().ticks;\n", "",
     ["test_items_over_the_limit_are_shared_when_there_is_room"]),
    ("full: asked again and again", DROPS,
     "(rec[$ \"full\"] != true || array_length(dr.ids) < MISTRIMULTI_DR_TABLE)", "true",
     ["test_items_over_the_limit_are_shared_when_there_is_room"]),
    ("chest: a move into a broken chest is not undone", CHESTS,
     "                for (var g = 0; g < array_length(part.slots); g++) __mistrimulti_ct_unflow(part.exp[g], part.pre[g], acc);\n", "",
     ["test_a_chest_broken_while_a_guest_uses_it"]),
    ("chest: a new chest answers for the broken one", CHESTS,
     "        if (c != part.c) {", "        if (!is_struct(c)) {", ["test_a_chest_broken_while_a_guest_uses_it"]),
    ("chest: one replaced in a tick is not noticed", CHESTS,
     " && !__mistrimulti_ct_replaced(ct, nodes)", "", ["test_a_chest_replaced_in_one_tick_is_noticed"]),
]

bad = 0
for name, file, old, new, tests in MUTATIONS:
    path = GML / file
    raw = path.read_bytes()
    text = raw.decode("utf-8")
    if "\r\n" in text:
        old, new = old.replace("\n", "\r\n"), new.replace("\n", "\r\n")
    if text.count(old) != 1:
        print("MISSING PATTERN:", name)
        bad += 1
        continue
    try:
        path.write_bytes(text.replace(old, new, 1).encode("utf-8"))
        out = subprocess.run([sys.executable, "test_containers.py"] + tests, cwd=ROOT / "tests", capture_output=True,
                             text=True, timeout=900)
    finally:
        path.write_bytes(raw)
    caught = out.returncode != 0
    print(("caught " if caught else "NOT CAUGHT ") + name + " | " + (out.stderr.strip().splitlines() or [""])[-1][:120], flush=True)
    bad += 0 if caught else 1
print(f"{len(MUTATIONS) - bad}/{len(MUTATIONS)} mutations caught")
sys.exit(1 if bad else 0)
