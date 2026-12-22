"""Mutation check for joining mid-day: each mutation switches off one system's join path; a test of
tests/test_midday_join.py must then fail.

    python3 tests/mutate_midday_join.py

Restores every file afterwards. Exit status 1 if a mutation goes unnoticed.
"""
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
GML = ROOT / "mod/mistrimulti/gml"

ADD = '    ok = __mistrimulti_ranch_send("ranch_struct", { bld: rc.bnew, add: __mistrimulti_ranch_live_ledger(rc) }, slot) && ok;\n'
DELS = """    var part = [];
    for (var g = 0; g < array_length(rc.gone); g++) {
        array_push(part, rc.gone[g]);
        if (array_length(part) < MISTRIMULTI_RANCH_GONE_PART && g < array_length(rc.gone) - 1) continue;
        ok = __mistrimulti_ranch_send("ranch_struct", { del: part }, slot) && ok;
        part = [];
    }
"""
ORDER_OLD = DELS + ADD
ORDER_NEW = ADD + DELS

MUTATIONS = [
    ("ranch: removals not replayed to a joiner", "MistriMultiRanch.gml",
     "    for (var g = 0; g < array_length(rc.gone); g++) {", "    for (var g = 0; g < 0; g++) {",
     ["test_ranch_furniture_and_animals"]),
    ("ranch: pickaxe of the host not watched", "MistriMultiRanch.gml",
     "            if (!known && array_length(rc.picks) < 64) array_push(", "            if (false) array_push(",
     ["test_ranch_furniture_and_animals"]),
    ("ranch: ledger removals not kept", "MistriMultiRanch.gml",
     "        __mistrimulti_ranch_gone_add(rc, del);\n", "\n", ["test_ranch_ledger_removal_reaches_a_later_save"]),
    ("ranch: removals after the additions", "MistriMultiRanch.gml", ORDER_OLD, ORDER_NEW, ["test_ranch_furniture_and_animals"]),
    ("ranch: no snapshot for a joiner", "MistriMultiRanch.gml",
     "    if (r.enabled && r.mode == \"host\" && joined) __mistrimulti_ranch_want_snapshot(",
     "    if (false) __mistrimulti_ranch_want_snapshot(", ["test_ranch_furniture_and_animals"]),
    ("mines: refused run send forgotten", "MistriMultiDungeon.gml",
     "{ run: d.run, seed: d.seed }, slot)) d.dirty = true;", "{ run: d.run, seed: d.seed }, slot)) d.dirty = false;",
     ["test_mines_run_survives_a_full_queue_at_join"]),
    ("mines: no run for a joiner", "MistriMultiDungeon.gml",
     "            if (joined && d.run != 0 && !mistrimulti_event_emit(", "            if (false && !mistrimulti_event_emit(",
     ["test_mines_run_on_join"]),
    ("gold: no snapshot for a joiner, no resync by the guest", "MistriMultiWallet.gml",
     "    if (r.mode == \"host\") w.snaps[slot] = joined && slot != 0;\n    else if (slot == 0 && joined) w.resync = true;",
     "    if (r.mode == \"host\") w.snaps[slot] = false;",
     ["test_gold"]),
    ("chests: no snapshot for a joiner", "MistriMultiContainers.gml",
     "        ct.snaps[slot] = joined ? { stream: stream, order: undefined, pos: 0, from: 0 } : undefined;",
     "        ct.snaps[slot] = undefined;", ["test_chests_and_bins"]),
    ("items on the ground: no snapshot for a joiner", "MistriMultiDrops.gml",
     "        dr.snaps[slot] = joined ? {", "        dr.snaps[slot] = false ? {", ["test_items_on_the_ground"]),
    ("items on the ground: the joiner's first snapshot cleared by on_peer", "MistriMultiDrops.gml",
     '    } else if (slot == 0 && joined && dr[$ "hs"] != stream) {', "    } else if (slot == 0 && joined) {",
     ["test_items_on_the_ground"]),
    ("farm: no digests", "MistriMultiFarm.gml",
     "function mistrimulti_farm_queue_digest(f, slot) {\n", "function mistrimulti_farm_queue_digest(f, slot) {\n    return;\n", ["test_farm"]),
    ("story: no snapshot sent", "MistriMultiStory.gml",
     "    while (array_length(st.snaps) > 0) {", "    while (false) {", ["test_story"]),
]

originals = {p: p.read_bytes() for p in GML.glob("*.gml")}   # bytes: line endings stay as they are
bad = 0
try:
    for name, file, old, new, tests in MUTATIONS:
        path = GML / file
        raw = originals[path]
        text = raw.decode("utf-8")
        if "\r\n" in text:
            old, new = old.replace("\n", "\r\n"), new.replace("\n", "\r\n")
        if text.count(old) != 1:
            print("MISSING PATTERN:", name)
            bad += 1
            continue
        path.write_bytes(text.replace(old, new, 1).encode("utf-8"))
        try:
            out = subprocess.run([sys.executable, "test_midday_join.py"] + tests, cwd=ROOT / "tests", capture_output=True,
                                 text=True, timeout=900)
            caught = out.returncode != 0
        except subprocess.TimeoutExpired:
            caught = True
        finally:
            path.write_bytes(raw)
        print(("caught " if caught else "NOT CAUGHT ") + name)
        bad += 0 if caught else 1
finally:
    for p, text in originals.items():
        p.write_bytes(text)
print(f"score: {len(MUTATIONS) - bad}/{len(MUTATIONS)}")
sys.exit(1 if bad else 0)
