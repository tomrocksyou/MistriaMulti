"""Mutation check for MistriMultiSeals.gml: each mutation must make at least one seal test fail.

    python3 tests/mutate_seals.py

Breaks one rule of the GML at a time (charging twice, no refund, taking more than the tablet needs, forgetting the ledger, two
players finishing a tablet, ...), runs the tests that should notice, and restores the file. Exit status 1 if a mutation goes
unnoticed.
"""
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
GML = ROOT / "mod/mistrimulti/gml/MistriMultiSeals.gml"

MUTATIONS = [
    ("a real instance refused by a type test first (0.4.19)", "return mistrimulti_is_instance_of(subject, obj_seal_tablet);",
     "return is_struct(subject) && subject.object_index == obj_seal_tablet;", ["test_guest_offer_applied_once"]),
    ("charge one too many", "if (take > 0) ARI.inventory.remove(id, take);", "if (take > 0) ARI.inventory.remove(id, take + 1);",
     ["test_guest_offer_applied_once"]),
    ("no refund when a restarted host takes less", "            __mistrimulti_seals_give(deserialize_live_item(it), -diff);\n", "",
     ["test_host_restart_rolls_back"]),
    ("host takes more than the tablet needs", "min(data.it[i].n, want - inv.item_id_quantity(id))", "data.it[i].n",
     ["test_more_than_needed_and_refusals"]),
    ("offer asked again is applied again", "    if (is_struct(e)) {", "    if (false) {", ["test_host_restart_from_saved_ledger"]),
    ("ledger not committed with the save", "day: string(CALENDAR.time), led: led });", "day: string(CALENDAR.time), led: [] });",
     ["test_host_restart_from_saved_ledger"]),
    ("two players finish one tablet", "    if (holder >= 0 && holder != from) return false;\n", "",
     ["test_race_for_the_last_slot", "test_completion_once_and_handover"]),
    ("host offers into a tablet another player finishes", "    if (holder > 0) {", "    if (false) {",
     ["test_completion_once_and_handover"]),
    ("guest's stored record not edited", "        mistrimulti_ct_record_apply(from, flows);\n", "",
     ["test_guest_offer_applied_once", "test_guest_game_dies_mid_request"]),
    ("guest keeps the game's own offering", "            tablet.complete_donation = method(tablet, mistrimulti_seals_donation);\n", "",
     ["test_guest_offer_applied_once"]),
    ("paid offers not checked with a new host", "    for (var i = 0; i < array_length(sl.offers); i++) sl.offers[i].ask = true;\n", "",
     ["test_host_restart_rolls_back"]),
    ("no snapshot to a joining guest", "    array_push(sl.snaps, slot);\n", "", ["test_join_sees_host_tablets_and_host_vanilla"]),
    ("tablets accepted from a guest", "!__mistrimulti_seals_on(\"join\") || from != 0 ||", "!__mistrimulti_seals_on(\"join\") ||",
     ["test_hostile_requests"]),
    ("donation stage not checked", "if (s == Seal.Ruins || !__mistrimulti_seals_at_stage(info)) {", "if (s == Seal.Ruins) {",
     ["test_more_than_needed_and_refusals"]),
    ("guest not held before the host's tablets", "if (r.mode == \"join\" && !__mistrimulti_seals().synced) {", "if (false) {",
     ["test_guest_held_until_synced"]),
    ("guests never mirror the host", "    if (sl.known == \"\") return;\n    var want", "    return;\n    var want",
     ["test_guest_offer_applied_once"]),
    ("an offer in another player's name", "    var uid = mistrimulti_peer_uid(from);",
     "    var uid = is_struct(r.peers[from]) ? r.peers[from][$ \"uid\"] : undefined;",
     ["test_offer_needs_the_bound_install", "test_offer_key_is_not_taken_under_another_identity"]),
    ("offer asked while a record is on its way", "    if (r[$ \"player_revision\"] != r[$ \"player_saved_revision\"]) return false;\n", "",
     ["test_offer_waits_for_the_last_record"]),
]

raw = GML.read_bytes()
original = raw.decode("utf-8").replace("\r\n", "\n")      # patterns are written with \n; a CRLF checkout keeps CRLF
eol = "\r\n" if b"\r\n" in raw else "\n"
bad = 0
try:
    for name, old, new, tests in MUTATIONS:
        if old not in original:
            print("MISSING PATTERN:", name)
            bad += 1
            continue
        GML.write_bytes(original.replace(old, new, 1).replace("\n", eol).encode("utf-8"))
        out = subprocess.run([sys.executable, "test_seals.py"] + tests, cwd=ROOT / "tests", capture_output=True, text=True, timeout=900)
        caught = out.returncode != 0
        print(("caught " if caught else "NOT CAUGHT ") + name)
        bad += 0 if caught else 1
finally:
    GML.write_bytes(raw)
print(f"{len(MUTATIONS) - bad}/{len(MUTATIONS)} mutations caught")
sys.exit(1 if bad else 0)
