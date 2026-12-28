"""Mutation check for MistriMultiFishTrap.gml: each mutation must make at least one fish trap test fail.

    python3 tests/mutate_fishtrap.py

Breaks one rule of the GML at a time (pay twice, pay on a refusal, give the yield twice, open an unready trap, skip the record,
...), runs the tests that should notice, and restores the file. Exit status 1 if a mutation goes unnoticed.
"""
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
GML = ROOT / "mod/mistrimulti/gml/MistriMultiFishTrap.gml"

MUTATIONS = [
    ("a real instance refused by a type test first (0.4.19)", "return mistrimulti_is_instance_of(subject, obj_fish_trap);",
     "return is_struct(subject) && subject.object_index == obj_fish_trap;", ["test_guest_baits_host_applies_once"]),
    ("int64 bait refused", '''    if (!__mistrimulti_ft_number(item_id)) return undefined;''', '''    if (!is_real(item_id)) return undefined;''',
     ["test_int64_item_ids"]),
    ("int64 refused", '''    return typeof(v) == "number" || typeof(v) == "int64";''', '''    return is_real(v);''',
     ["test_int64_item_ids", "test_int64_clock"]),
    ("int64 type not accepted", '''    return typeof(v) == "number" || typeof(v) == "int64";''', '''    return typeof(v) == "number";''',
     ["test_int64_item_ids", "test_int64_clock"]),
    ("press not vetoed", '''        __mistrimulti_ft_warn("A fish trap press failed: " + string(e));
    }
    return false;''', '''        __mistrimulti_ft_warn("A fish trap press failed: " + string(e));
    }
    return undefined;''', ["test_guest_baits_host_applies_once"]),
    ("bait paid twice", '''            if (have >= 1) ARI.inventory.remove(p.it, 1);''',
     '''            if (have >= 2) ARI.inventory.remove(p.it, 2);''', ["test_guest_baits_host_applies_once"]),
    ("bait paid on refusal", '''        if (result[$ "ok"] != true) {
            var why = result[$ "why"];''', '''        if (result[$ "ok"] != true) {
            if (p.a == "bait") ARI.inventory.remove(p.it, 1);
            var why = result[$ "why"];''', ["test_refusal_costs_nothing"]),
    ("trap baited twice", '''        if (FISH_TRAP_TIMESTAMP != undefined) return { ok: false, why: "baited", a: a, s: __mistrimulti_ft_state() };''',
     '''''', ["test_refusal_costs_nothing", "test_two_players_race"]),
    ("trap not emptied", '''        FISH_TRAP_TIMESTAMP = undefined;
        FISH_TRAP_RARITY = undefined;
        __mistrimulti_ft_record(from, y, 1);''', '''        __mistrimulti_ft_record(from, y, 1);''', ["test_open_by_guest_and_by_host", "test_two_players_race"]),
    ("no readiness check", '''        if (CALENDAR.time - ts < days(1)) return''', '''        if (false) return''', ["test_hostile_requests_and_state"]),
    ("yield given twice", '''    for (var i = 0; i < array_length(y); i++) ARI.give_item(y[i][0], y[i][1]);''',
     '''    for (var i = 0; i < array_length(y); i++) ARI.give_item(y[i][0], y[i][1] * 2);''', ["test_open_by_guest_and_by_host"]),
    ("record not edited", '''        mistrimulti_ct_record_apply(player, flows);''', '''        flows = [];''', ["test_guest_baits_host_applies_once"]),
    ("parcel claimable twice", '''        struct_remove(ft.parcels, uid);
        return { ok: true, a: a, y: parcel.y };''', '''        return { ok: true, a: a, y: parcel.y };''', ["test_expired_answer_is_claimed"]),
    ("expired open not claimed", '''            else if (p.a == "open") ask = { a: "claim", w: ctx.id };''',
     '''            else if (false) ask = { a: "claim", w: ctx.id };''', ["test_expired_answer_is_claimed"]),
    ("expired bait not asked about", '''            if (p.a == "bait") ask = { a: "paid", w: ctx.id };''',
     '''            if (false) ask = { a: "paid", w: ctx.id };''', ["test_expired_bait_answer_pays_only_a_yes"]),
    ("taken bait not remembered", '''        ft.baits[$ uid] = { w: ctx.id, it: data.it };''', '''''', ["test_expired_bait_answer_pays_only_a_yes"]),
    ("any remembered bait counts as paid", '''        if (!is_struct(bait) || !is_string(data[$ "w"]) || bait.w != data.w) return { ok: false, why: "gone", a: a };''',
     '''        if (!is_struct(bait)) return { ok: false, why: "gone", a: a };''', ["test_expired_bait_answer_pays_only_a_yes"]),
    ("bait paid twice when asked twice", '''        struct_remove(ft.baits, uid);''', '''''', ["test_expired_bait_answer_pays_only_a_yes"]),
    ("lost request settled as paid", '''            if (ctx[$ "expired"] != true) return true;''', '''            if (false) return true;''', ["test_host_restart"]),
    ("state not published on change", '''            var changed = !is_struct(ft.pub) || ft.pub.t != s.t || ft.pub.r != s.r;''',
     '''            var changed = !is_struct(ft.pub);''', ["test_open_by_guest_and_by_host"]),
    ("snapshot not sent to joiner", '''    if (r.mode == "host" && slot > 0 && slot < 8) __mistrimulti_ft().snaps[slot] = joined;''',
     '''    if (false) __mistrimulti_ft().snaps[slot] = joined;''', ["test_waiting_for_host"]),
    ("requester applies the state of its own answer", '''        if (ctx[$ "mine"] != true && is_struct(result) && result[$ "s"] != undefined)''',
     '''        if (is_struct(result) && result[$ "s"] != undefined)''', ["test_old_answer_after_outage"]),
    ("guest state from anyone", '''    if (__mistrimulti_runtime().mode != "join" || from != 0) return true;''',
     '''    if (__mistrimulti_runtime().mode != "join") return true;''', ["test_hostile_requests_and_state"]),
    ("any item is bait", '''    if (item_id == ItemId.FishBaitRare) return "rare";
    return undefined;''', '''    if (item_id == ItemId.FishBaitRare) return "rare";
    return "common";''', ["test_hostile_requests_and_state"]),
    ("host's press vetoed", '''    if (!__mistrimulti_ft_on("join")) return undefined;''',
     '''    if (!__mistrimulti_ft_on("join") && !__mistrimulti_ft_on("host")) return undefined;''', ["test_host_and_single_player_untouched"]),
    ("wrong rarity rolled", '''        if (data[$ "water_type"] != "ocean" || FISH[i].rarity != rarity) continue;''',
     '''        if (data[$ "water_type"] != "ocean") continue;''', ["test_open_by_guest_and_by_host", "test_lossy_rounds"]),
    ("a parcel for whoever claims the uid", '''    var uid = mistrimulti_peer_uid(from);''', '''    var uid = is_struct(peer) ? peer[$ "uid"] : undefined;''',
     ["test_parcel_needs_the_bound_install", "test_parcel_is_not_claimed_under_another_identity"]),
]

original = GML.read_bytes()
text = original.decode("utf-8")
crlf = "\r\n" in text
text = text.replace("\r\n", "\n")
bad = 0
try:
    for name, old, new, tests in MUTATIONS:
        if text.count(old) != 1:
            print("MISSING PATTERN:", name)
            bad += 1
            continue
        mutated = text.replace(old, new, 1)
        GML.write_bytes((mutated.replace("\n", "\r\n") if crlf else mutated).encode("utf-8"))
        out = subprocess.run([sys.executable, "test_fishtrap.py"] + tests, cwd=ROOT / "tests", capture_output=True, text=True, timeout=900)
        caught = out.returncode != 0
        print(("caught " if caught else "NOT CAUGHT ") + name)
        bad += 0 if caught else 1
finally:
    GML.write_bytes(original)
print(f"{len(MUTATIONS) - bad}/{len(MUTATIONS)} mutations caught")
sys.exit(1 if bad else 0)
