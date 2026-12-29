"""Mutation check for MistriMultiRequests.gml: each mutation must make at least one request board test fail.

    python3 tests/mutate_request_board.py

Breaks one rule of the GML at a time (no held filter, no ledger, no undo of a refused claim, list rewritten under an open menu, ...),
runs the tests that should notice, and restores the file. Exit status 1 if a mutation goes unnoticed.
"""
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
RB = ROOT / "mod/mistrimulti/gml/MistriMultiRequests.gml"

MUTATIONS = [
    ("an open board claims again after every answer", "        if (at >= 0) array_delete(b.shown, at, 1);\n", "", ["test_open_board_claims_once"]),
    ("the rebuild keeps requests players hold", "        if (held[$ q] == true || __mistrimulti_rb_index(out, q) >= 0",
     "        if (__mistrimulti_rb_index(out, q) >= 0", ["test_one_board_for_everyone", "test_accept_takes_it_off_every_board_and_pays_once",
                                                       "test_guest_drops_with_a_request"]),
    ("stored records are not read for the held set", "        if (members[m] == r.uid) continue;", "        continue;",
     ["test_one_board_for_everyone", "test_guest_drops_with_a_request"]),
    ("the ledger is not written", "    ledger[$ q] = uid;\n    T2R.write", "    T2R.write", ["test_accept_takes_it_off_every_board_and_pays_once", "test_host_restart"]),
    ("the ledger is not saved in the world fact", "    T2R.write(MISTRIMULTI_RB_FACT, json_stringify(ledger));", "",
     ["test_accept_takes_it_off_every_board_and_pays_once", "test_host_restart"]),
    ("a claim of a request not on the board is granted", "    var granted = at >= 0 || ledger[$ q] == uid;", "    var granted = true;",
     ["test_two_accept_at_once", "test_stale_menu_never_breaks_the_list"]),
    ("a replayed claim of one's own request is refused", "    var granted = at >= 0 || ledger[$ q] == uid;", "    var granted = at >= 0;",
     ["test_host_restart"]),
    ("a granted request stays on the board", "        array_delete(b.board, at, 1);\n        b.v++;\n        __mistrimulti_rb_ledger_set",
     "        b.v++;\n        __mistrimulti_rb_ledger_set", ["test_accept_takes_it_off_every_board_and_pays_once"]),
    ("the revision is not raised on a take", "        array_delete(b.board, at, 1);\n        b.v++;", "        array_delete(b.board, at, 1);",
     ["test_accept_takes_it_off_every_board_and_pays_once", "test_two_accept_at_once"]),
    ("the taker's record is not edited", "            __mistrimulti_rb_record_take(uid, q);\n", "", ["test_accept_takes_it_off_every_board_and_pays_once", "test_guest_drops_with_a_request"]),
    ("a refused claim is not given back", "    QUEST_LOG.active.remove(q);\n", "", ["test_two_accept_at_once", "test_stale_menu_never_breaks_the_list"]),
    ("no notification on a refusal", "    __mistrimulti_rb_notify(\"Another player took this request first.\");", "", ["test_two_accept_at_once"]),
    ("the list is rewritten under an open menu", "        if (!menu) {\n            var show", "        if (true) {\n            var show",
     ["test_stale_menu_never_breaks_the_list"]),
    ("no claim is ever sent", "        b.pending[$ q] = \"\";\n    }", "    }", ["test_accept_takes_it_off_every_board_and_pays_once", "test_two_accept_at_once"]),
    ("a lost answer is not claimed again", "            else if (b.pending[$ q] == ctx.id) b.pending[$ q] = \"\";", "",
     ["test_host_restart", "test_random_play_under_faults"]),
    ("an older state replaces a newer one", "    if (data.s == b.src && data.v <= b.v) return false;", "",
     ["test_hostile_claims", "test_two_accept_at_once"]),
    ("a state from a guest is accepted", "    if (__mistrimulti_runtime().mode != \"join\" || from != 0) return true;\n    try { __mistrimulti_rb_take_state(__mistrimulti_rb(), data); }",
     "    if (__mistrimulti_runtime().mode != \"join\") return true;\n    try { __mistrimulti_rb_take_state(__mistrimulti_rb(), data); }", ["test_hostile_claims"]),
    ("a board is not size checked", "    if (!is_array(arr) || array_length(arr) > MISTRIMULTI_RB_MAX) return false;", "    if (!is_array(arr)) return false;",
     ["test_hostile_claims"]),
    # A joining guest gets the board twice over (the host's snapshot and the guest's own ask): both are taken away.
    ("no board for a joining guest", [("    if (r.mode == \"host\") b.snaps[slot] = joined && slot != 0;\n    else if (slot == 0 && joined) b.resync = true;",
     "    if (r.mode == \"host\") b.snaps[slot] = false;")], None, ["test_one_board_for_everyone", "test_guest_drops_with_a_request"]),
    ("a guest keeps its own rebuilt board", "            if (!__mistrimulti_rb_same(__mistrimulti_rb_names(REQUEST_BOARD), show)) __mistrimulti_rb_write(REQUEST_BOARD, show);",
     "            if (r.mode == \"host\" && !__mistrimulti_rb_same(__mistrimulti_rb_names(REQUEST_BOARD), show)) __mistrimulti_rb_write(REQUEST_BOARD, show);",
     ["test_one_board_for_everyone"]),
    ("the host does not adopt its rebuilt board", "            if (REQUEST_BOARD != b.list && !menu) {", "            if (false) {",
     ["test_one_board_for_everyone", "test_crown_chain_for_the_world"]),
    ("the crown chain follows the host only", "        if (held[$ CROWN_QUESTS[i].quest] == true) { last = i; break; }",
     "        if (QUEST_LOG.active.contains_key(CROWN_QUESTS[i].quest) || QUEST_LOG.completed.contains(CROWN_QUESTS[i].quest)) { last = i; break; }",
     ["test_crown_chain_for_the_world"]),
    ("a guest's crown take does not hold the world's chain", "            if (__mistrimulti_rb_crown(q)) ARI.crown_cooldown = 7;", "",
     ["test_crown_chain_for_the_world"]),
    ("a story quest is claimed", "    return __mistrimulti_rb_name(q) && mistrimulti_progress_quest_personal(q) && !__mistrimulti_rb_heart(q);",
     "    return __mistrimulti_rb_name(q) && !__mistrimulti_rb_heart(q);", ["test_story_quest_on_the_board", "test_hostile_claims"]),
    ("a heart request is claimed", "    return __mistrimulti_rb_name(q) && mistrimulti_progress_quest_personal(q) && !__mistrimulti_rb_heart(q);",
     "    return __mistrimulti_rb_name(q) && mistrimulti_progress_quest_personal(q);", ["test_heart_requests_are_personal"]),
    ("the host's heart requests enter the world's board", "        if (__mistrimulti_rb_heart(q)) continue;    // the host's own", "        // (",
     ["test_heart_requests_are_personal"]),
    ("a player's own heart requests are not shown", "    var own = __mistrimulti_rb_own_hearts(b);", "    var own = [];",
     ["test_heart_requests_are_personal"]),
    ("the random pool is not filtered", "        for (var i = 0; i < array_length(names); i++) if (held[$ names[i]] != true) array_push(kept, names[i]);",
     "        for (var i = 0; i < array_length(names); i++) array_push(kept, names[i]);", ["test_random_play_under_faults", "test_one_board_for_everyone"]),
    ("a request taken in another player's name", "    var uid = mistrimulti_peer_uid(from);",
     "    var uid = from == r.id ? r.uid : (is_struct(r.peers[from]) ? r.peers[from][$ \"uid\"] : undefined);",
     ["test_claim_needs_the_bound_install", "test_claim_in_another_players_name"]),
    ("the day's pick reads the host's quest log only", "        __mistrimulti_rb_lend(b, done);\n        return value;", "        return value;",
     ["test_follow_up_request_after_another_players_request"]),
    ("the other players' done requests stay in the host's quest log after the pick",
     "    try { __mistrimulti_rb_unlend(b); }", "    try { }", ["test_follow_up_request_after_another_players_request"]),
    ("the pick hook acts in solo play", "    if (!is_struct(b) || !is_array(b[$ \"lent\"]) || array_length(b.lent) == 0) return;\n",
     "    b = __mistrimulti_rb();\n", ["test_solo_game_is_left_alone"]),
]

original = RB.read_text(encoding="utf-8")
bad = 0
caught_count = 0
try:
    for name, old, new, tests in MUTATIONS:
        pairs = old if isinstance(old, list) else [(old, new)]
        if any(a not in original for a, _b in pairs):
            print("MISSING PATTERN:", name)
            bad += 1
            continue
        text = original
        for a, b in pairs:
            text = text.replace(a, b, 1)
        RB.write_text(text, encoding="utf-8")
        out = subprocess.run([sys.executable, "test_request_board.py"] + tests, cwd=ROOT / "tests", capture_output=True, text=True,
                             timeout=3600)
        caught = out.returncode != 0
        caught_count += caught
        print(("caught " if caught else "NOT CAUGHT ") + name, flush=True)
        bad += 0 if caught else 1
        RB.write_text(original, encoding="utf-8")
finally:
    RB.write_text(original, encoding="utf-8")
print(f"{caught_count}/{len(MUTATIONS)} mutations caught")
sys.exit(1 if bad else 0)
