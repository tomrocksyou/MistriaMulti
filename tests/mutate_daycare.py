"""Mutation check for the daycare part of MistriMultiRanch.gml: each mutation must make at least one daycare test fail.

    python3 tests/mutate_daycare.py

Breaks one rule of the daycare sharing at a time (no size check, no undo on a refusal, the undecided move overwritten, records
applied under an open daycare menu, ...),
runs the tests of tests/test_daycare.py that should notice, and restores the file. Exit status 1 if a mutation goes unnoticed
or its pattern is missing. Do not run tests at the same time: the GML file is rewritten in place while this runs.
"""
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
GML = ROOT / "mod/mistrimulti/gml/MistriMultiRanch.gml"

MUTATIONS = [
    ("a refused move is asked again and again while the menu is open",
     """    if (data.a == "move" && rc.turned[$ key] == data.b) return "";\n""", "", ["test_both_menus_open_refused_once"]),
    ("a refused place stays refused after the menu closed", "    rc.turned = {};\n    var held", "    var held", ["test_both_menus_open_refused_once"]),
    ("barn record leaves the guest's daycare animal alone",
     '''    if (a == undefined) a = __mistrimulti_ranch_dc_leave(rc, stable, rec.i);\n''', "",
     ["test_deposit_and_withdraw", "test_records_while_undecided"]),
    ("a deposit is not reported", '''    __mistrimulti_ranch_watch_daycare(rc, seen);\n''', "", ["test_deposit_and_withdraw"]),
    ("no size check on a withdrawal",
     '''    if (to.prototype.permitted_animal_size != a.prototype.core.size || to.stable.availability() < 1 || !__mistrimulti_ranch_free_stall(to.stable)) return __mistrimulti_ranch_no("no_room");
    rc.applying++;
    __mistrimulti_ranch_dc_take(a);''',
     '''    if (to.stable.availability() < 1 || !__mistrimulti_ranch_free_stall(to.stable)) return __mistrimulti_ranch_no("no_room");
    rc.applying++;
    __mistrimulti_ranch_dc_take(a);''', ["test_refusals_leave_the_guest_as_it_was"]),
    ("an expecting animal accepted", '''        if (a.is_incubating) return __mistrimulti_ranch_no("pregnant");
        if (DAYCARE.count()''', '''        if (DAYCARE.count()''', ["test_refusals_leave_the_guest_as_it_was"]),
    ("no undo on a refusal", '''        else __mistrimulti_ranch_settle(rc, a);
    }
    var text''', '''    }
    var text''', ["test_refusals_leave_the_guest_as_it_was"]),
    ("the host's records applied under a guest's open daycare menu",
     '''    if (rc.releasing || (array_length(rc.held) == 0 && !__mistrimulti_ranch_dc_menu_open())) return false;''',
     '''    return false;''', ["test_list_changed_under_an_open_menu"]),
    ("a refused move put back under the open daycare menu",
     '''        if (__mistrimulti_ranch_hold(rc, "settle", a.idx)) rc.turned[$ p.key] = p.d.b;''',
     '''        if (false) {}''', ["test_list_changed_under_an_open_menu"]),
    ("a host with its daycare menu open moves animals for guests",
     '''    if (here == d.b) return { ok: true };
    if (__mistrimulti_ranch_dc_menu_open()) return __mistrimulti_ranch_no("busy");''', '''    if (here == d.b) return { ok: true };''',
     ["test_list_changed_under_an_open_menu"]),
    ("the first asker does not win", '''    if (here == "" || (is_string(d[$ "f"]) && d.f != here)) return''', '''    if (here == "") return''',
     ["test_race_for_one_animal"]),
    ("barn record before the world record on a deposit", '''        __mistrimulti_ranch_publish_world(rc);
        __mistrimulti_ranch_publish(rc, from, -1, 0);''', '''        __mistrimulti_ranch_publish(rc, from, -1, 0);
        __mistrimulti_ranch_publish_world(rc);''', ["test_deposit_and_withdraw"]),
    ("breeding partner left pointing at the daycare",
     '''        if (mate != undefined && mate.breeding_with == a.idx) mate.breeding_with = undefined;\n''', "",
     ["test_deposit_and_withdraw"]),
    ("an undecided move overwritten by the daycare record",
     '''            if (__mistrimulti_ranch_asking(rc, "move:" + key) || struct_exists(rc.inflight, "sell:" + key)) {''',
     '''            if (struct_exists(rc.inflight, "sell:" + key)) {''', ["test_records_while_undecided"]),
    ("an undecided move dropped by a barn record",
     ''' && !__mistrimulti_ranch_asking(rc, "move:" + string(here[j].idx))) array_push(extra, here[j]);''',
     ''') array_push(extra, here[j]);''', ["test_records_while_undecided"]),
    ("the daycare menu closed after sync", '''ctx.kind != Menu.Daycare || __mistrimulti_ranch().synced) return;''',
     '''ctx.kind != Menu.Daycare) return;''', ["test_host_and_single_player_unchanged"]),
    ("daycare record not validated", '''    if (!__mistrimulti_ranch_daycare_valid(rec[$ "dy"])) return false;\n''', "", ["test_hostile_daycare"]),
    ("a daycare animal the host does not have is kept", '''                __mistrimulti_ranch_dc_take(b);
                struct_remove(rc.known, bkey);''', '''                struct_remove(rc.known, bkey);''', ["test_join_and_host_changes"]),
    ("the daycare is left out of the world record", '''    rec.dy = __mistrimulti_ranch_daycare_record();''', '''    rec.dy = [];''',
     ["test_join_and_host_changes"]),
]

original = GML.read_bytes()
text = original.decode("utf-8")
bad = 0
try:
    for name, old, new, tests in MUTATIONS:
        if "\r\n" in text:      # a Windows checkout
            old, new = old.replace("\n", "\r\n"), new.replace("\n", "\r\n")
        if text.count(old) != 1:
            print("MISSING PATTERN:" if old not in text else "PATTERN NOT UNIQUE:", name)
            bad += 1
            continue
        GML.write_bytes(text.replace(old, new, 1).encode("utf-8"))
        out = subprocess.run([sys.executable, "test_daycare.py"] + tests, cwd=ROOT / "tests", capture_output=True, text=True, timeout=1800)
        caught = out.returncode != 0
        print(("caught " if caught else "NOT CAUGHT ") + name, flush=True)
        bad += 0 if caught else 1
finally:
    GML.write_bytes(original)
print(f"{len(MUTATIONS) - bad} of {len(MUTATIONS)} mutations caught")
sys.exit(1 if bad else 0)
