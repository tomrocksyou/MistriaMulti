"""Mutation check for the guest character flow: each mutation must make at least one tests/test_guestchar.py test fail.

    python3 tests/mutate_guestchar.py

Breaks one rule of the GML at a time (an editor that starts from the host's character, a record that replaces the editor, a question
that is never asked, a lost backup, ...), runs the tests that should notice, and restores the files. Exit status 1 if a mutation
goes unnoticed.
"""
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
C = "MistriMultiCharacter.gml"
S = "MistriMultiPlayerSync.gml"
P = "MistriMultiProgress.gml"
B = "MistriMultiBoot.gml"
V = "MistriMultiSaveSpace.gml"
K = "MistriMultiCharPicker.gml"

MUTATIONS = [
    ("the popup does not know how long its rows are", K, "mistrimulti_widen_choices(mcp, labels);", "mistrimulti_widen_choices(mcp);", ["test_picker_lists_own_characters"]),
    ("a record's names are ordered with the runtime's own < (0.4.18 to 0.4.20)", K, "mistrimulti_text_before(names[j], names[j - 1])", "names[j] < names[j - 1]",
     ["test_new_game_into_a_world_with_a_character_asks"]),
    ("the editor starts from the host's character", C, "preset = create_default_player_animation_assets();", "preset = ARI.animation_assets().clone();",
     ["test_new_world_starts_fresh"]),
    ("the name of the host's character is kept", C, "        ARI.name = mistrimulti_character_default_name();\n", "", ["test_new_world_starts_fresh"]),
    ("the host never asks", S, '''var asking = saved != undefined && data[$ "intent"] == "new";''', '''var asking = false;''',
     ["test_new_game_into_a_world_with_a_character_asks"]),
    ("the guest never says it entered through New Game", S, '''
                intent: r[$ "character_entry"] ?? "load", again:''', ''' again:''', ["test_new_game_into_a_world_with_a_character_asks"]),
    ("New character restores the old record", S, "    } else if (data.keep == 1) {", "    } else if (saved != undefined) {",
     ["test_new_game_into_a_world_with_a_character_asks"]),
    ("the replaced records are not copied aside", S, "        mistrimulti_player_keep_replaced(data.uid);\n", "", ["test_new_game_into_a_world_with_a_character_asks"]),
    ("the new character gets the old progress", P, 'var replaced = core[$ "replaced"] == true;', "var replaced = false;",
     ["test_new_game_into_a_world_with_a_character_asks"]),
    ("the new character's first upload is refused", S, "        session.revision = 0;\n        session.replaced = true;", "        session.replaced = true;",
     ["test_new_game_into_a_world_with_a_character_asks"]),
    ("the answer is never sent", C, 'ask.sent = mistrimulti_event_emit("profile_choice", { world: r.world_key, uid: r.uid, keep: ask.choice, gen: ask.gen }, 0);',
     "ask.sent = true;", ["test_new_game_into_a_world_with_a_character_asks"]),
    ("a choice nobody asked for is accepted", S, "|| session.asking != true) return true;", ") return true;", ["test_forged_choices_are_ignored"]),
    ("a record replaces the new character in the editor", S, '''        if (r[$ "character_phase"] == "edit") {''', '''        if (false) {''', ["test_record_during_editing_is_ignored"]),
    ("a question closed without an answer is never repeated", C, "        if (ask.gone < 60) return;", "        return;",
     ["test_question_closed_without_answer_is_asked_again"]),
    ("an answer to an old question is accepted", C, "    if (!is_struct(ask) || ask.epoch != epoch || epoch != r.epoch) {", "    if (!is_struct(ask)) {",
     ["test_question_closed_without_answer_is_asked_again"]),
    ("a closed editor lets the guest in", C, "        r.character_menu = undefined;\n        r.character_ready_ticks = 0;\n        return;",
     "        r.character_pending = false;\n        return;", ["test_editor_closed_without_continue_opens_again"]),
    ("an invisible editor stays invisible", C, "r.character_open_ticks >= 180)", "r.character_open_ticks >= 1800000)",
     ["test_invisible_editor_is_shown_and_logged"]),
    ("a failed completion lets the guest in", C, '''    } catch (e) {
        mistrimulti_character_log("completing failed''', '''    } catch (e) {
        r.character_pending = false;
        mistrimulti_character_log("completing failed''', ["test_failures_are_logged_and_retried"]),
    ("a failed open is retried every tick", C, "        r.character_ready_ticks = -300;", "        r.character_ready_ticks = 30;", ["test_failures_are_logged_and_retried"]),
    ("the open failure is not logged", C, '''catch (e) { mistrimulti_character_log("could not be opened (" + string(e) + "); trying again in 5 seconds."); }''',
     '''catch (e) { var skipped = 1; }''', ["test_failures_are_logged_and_retried"]),
    ("the entry path is not recorded", V, "    s.entry = kind;", "", ["test_entry_path"]),
    ("the entry path is not forgotten", V, '    s.mode = "";\n    s.entry = "";', '    s.mode = "";', ["test_entry_path"]),
    ("the ghost thrash is back", B, 'if (p[$ "active"] == true && mistrimulti_local_active()) mistrimulti_update_peer(i);',
     'if (p[$ "active"] == true && r[$ "room_settled"] == true) mistrimulti_update_peer(i);', ["test_no_ghosts_while_the_guest_is_not_playing"]),
    ("a host that drops out is forgotten (the 0.4.17 question mid-play)", S,
     '            r.player_ready = false;\n            r.player_resume = true;\n',
     '            r.player_ready = false;\n            r.player_resume = true;\n            r.player_host_epoch = "";\n',
     ["test_brief_dropout_resumes_silently"]),
    ("the same host session never resumes after a drop", S, "            r.player_ready = true;\n            r.player_error = \"\";", "            r.player_error = \"\";",
     ["test_brief_dropout_resumes_silently"]),
    ("an unacknowledged character upload is not sent again after a drop", S, "if (r.player_revision != r.player_saved_revision && !mistrimulti_event_send_blob(",
     "if (false && !mistrimulti_event_send_blob(", ["test_saving_goes_on_when_the_drop_hides_an_answer"]),
    ("an unacknowledged progress upload is not sent again after a drop", P,
     "        return true;\n    }\n    if (r.progress_revision == r.progress_saved_revision) return true;", "        return true;\n    }\n    return true;",
     ["test_saving_goes_on_when_the_drop_hides_an_answer"]),
    ("a drop only the host noticed is ignored", S, "on_gap: mistrimulti_player_gap", "on_gap: undefined", ["test_drop_only_the_host_noticed"]),
    ("a lost first answer is not asked for again", S, "        r.player_again = true;\n", "", ["test_dropout_during_the_handshake"]),
    ("a lost progress answer is not asked for again", P, "            r.progress_again = true;\n", "", ["test_dropout_during_the_handshake"]),
    ("a new character asked for again is the old one", S, "fresh = saved == undefined || (prior.replaced && prior.revision == 0);", "fresh = saved == undefined;",
     ["test_dropout_during_the_handshake"]),
    ("an answered question is asked again after a drop", S, "asking = saved != undefined && prior.asking;", "", ["test_dropout_during_the_handshake"]),
    ("the second answer takes a playing guest back", S, "        if (r.progress_core_loaded) return true;    // the second answer to a question asked twice: never go back to it\n", "",
     ["test_second_answer_changes_nothing"]),
    ("the second answer sends a playing guest to the editor", S, "            if (r.progress_core_loaded) return true;    // the second answer to a question asked twice\n", "",
     ["test_second_answer_changes_nothing"]),
    ("a changed host identity is not noticed after a drop", S, "            if (!r.trust.host_verified) {\n                r.player_ready = false;", "            if (false) {\n                r.player_ready = false;",
     ["test_resume_checks_the_hosts_identity"]),
    ("a new host session asks a settled guest again", S, '            if (settled) r.character_entry = "load";\n', "",
     ["test_dropout_then_host_restart_does_not_ask_again", "test_guest_loses_the_host_for_a_moment"]),
    ("a lost answer to 'New character' is never asked for again", S, 'if (r[$ "character_phase"] == "ask") return true;',
     'if (r[$ "character_phase"] == "ask" || r[$ "character_phase"] == "edit") return true;',
     ["test_new_character_answer_survives_a_drop"]),
    ("the new events are not registered", S, '    mistrimulti_event_register("profile_choice", plain);\n', "", ["test_wiring"]),
    # The choice between a player's characters in a world, and the Load Game list (MistriMultiCharPicker.gml).
    ("a sixth generation is kept", K, "    return 5;", "    return 6;", ["test_history_keeps_five_generations"]),
    ("a full history rotates out the newest generation", K, "slot = items[array_length(items) - 1].slot;", "slot = items[0].slot;",
     ["test_history_keeps_five_generations"]),
    ("the list is not newest first", K, "items[j].seq > items[j - 1].seq", "items[j].seq < items[j - 1].seq", ["test_history_keeps_five_generations"]),
    ("a character is stored again every time it is replaced", K, "if (slot < 0 && items[i].sig == sig) return true;", "",
     ["test_unfinished_new_character_is_not_listed_twice"]),
    ("two characters with one name, day and revisions are one", K, '\n        + ":" + mistrimulti_history_canon(core.data);', ";",
     ["test_same_name_same_day_is_another_character"]),
    ("the commit does not note the history", P, ", hist: mistrimulti_history_top(uids[i]) };", " };",
     ["test_host_reload_keeps_characters_changed_after_the_save"]),
    ("a reload overwrites the character that became current after the save", P,
     "if (is_real(hist) && mistrimulti_history_top(uids[i]) != hist) {", "if (false) {", ["test_host_reload_keeps_characters_changed_after_the_save"]),
    ("a reload of the same save parks the current character again", P, "                entry.hist = mistrimulti_history_top(uids[i]);\n", "",
     ["test_host_reload_keeps_characters_changed_after_the_save"]),
    ("the unfinished copy of the current character is offered", K, "            if (items[i].sig == sig) continue;\n", "",
     ["test_unfinished_new_character_is_not_listed_twice"]),
    ("a swap loses the former current character", K, "try { parked = mistrimulti_history_park(uid, core, progress, slot); } catch (e) {}", "parked = true;",
     ["test_pick_an_earlier_character_swaps"]),
    ("a swap that fails halfway leaves the other character's progress", K, "            mistrimulti_player_store(uid, core.revision, core.data);\n", "",
     ["test_pick_keeps_everything_when_writes_fail"]),
    ("a swap is repeated when its answer is sent again", S, "        if (!session.swapped) {", "        if (true) {", ["test_swap_is_not_repeated_when_the_answer_is_retried"]),
    ("a choice number beyond 2 starts over", S, "|| data.keep < 0 || data.keep > 2) return true;", "|| data.keep < 0) return true;", ["test_forged_generation_choices"]),
    ("Keep mine never lists the characters", K, "if (array_length(list) < 2 || !is_struct(ask)", "if (true || !is_struct(ask)", ["test_picker_lists_own_characters"]),
    ("the list has no New character", K, '    mcp.option(mistrimulti_menu_t("New character"), mistrimulti_character_chosen, [0, ask.epoch, 0]);\n', "",
     ["test_picker_lists_own_characters"]),
    ("the current character's row means an earlier one", K, "[list[i].id == 0 ? 1 : 2, ask.epoch, list[i].id]", "[2, ask.epoch, list[i].id]",
     ["test_pick_the_current_character"]),
    ("the chosen character number is not sent", C, "keep: ask.choice, gen: ask.gen }", "keep: ask.choice }", ["test_pick_an_earlier_character_swaps"]),
    ("a refused choice is not asked again", S, "            mistrimulti_charpicker_failed(r);\n", "", ["test_pick_keeps_everything_when_writes_fail"]),
    ("the character of 0.4.5 is not imported", K, "    if (!file_exists(core_path)) return;", "    return;", ["test_character_of_version_045_is_in_the_history"]),
    ("the imported files are not renamed", K, "    file_rename(core_path, core_path + \".imported\");\n", "", ["test_character_of_version_045_is_in_the_history"]),
    ("the host's Load Game list shows the guest's character", V, 'mistrimulti_savespace_mode() == "join") mistrimulti_charcache_apply', "mistrimulti_savespace_mode() != \"\") mistrimulti_charcache_apply",
     ["test_load_list_shows_the_guests_own_character"]),
    ("the world is mapped under the wrong number", K, "worlds[$ entry.game] = r.world_key;", 'worlds[$ "0"] = r.world_key;', ["test_load_list_shows_the_guests_own_character"]),
    ("a cached name of any length is shown", K, " || string_length(entry.name) > 64) return;", ") return;", ["test_load_list_never_breaks_a_save"]),
    ("the cache is rewritten at every checkpoint", K, '        if (r[$ "charcache_sig"] == signature) return;\n', "", ["test_character_cache_follows_the_character"]),
    ("the cache is not written after a restore", S, "        mistrimulti_charcache_remember();\n        return true;", "        return true;", ["test_character_cache_follows_the_character"]),
]

originals = {}
# After a drop two paths repair what was lost, each on its own: the guest resumes by itself (mistrimulti_player_resume), and the
# host tells it to ask again (profile_resync). A mutation of one is only noticed while the other is switched off.
# A host that remembers the drop also answers a repeated request that does not say "again": HOST_FORGETS switches that off as
# well as the profile_resync that depends on it.
NO_RESYNC = (S, 'mistrimulti_event_emit("profile_resync", { peer_epoch: session.epoch }, slot);', "")
NO_RESUME = (S, 'if (r[$ "player_resume"] == true && !mistrimulti_player_resume()) return;', "if (false) return;")
HOST_FORGETS = (S, "    if (!joined) {\n        session.dropped = stream;", "    if (false) {\n        session.dropped = stream;")
ALONE = {
    'the same host session never resumes after a drop': NO_RESYNC,
    'an unacknowledged character upload is not sent again after a drop': NO_RESYNC,
    'an unacknowledged progress upload is not sent again after a drop': NO_RESYNC,
    'a drop only the host noticed is ignored': NO_RESYNC,
    'a lost first answer is not asked for again': HOST_FORGETS,
    'a lost progress answer is not asked for again': HOST_FORGETS,
    "a lost answer to 'New character' is never asked for again": NO_RESUME,
}

bad = 0
try:
    for name, which, old, new, tests in MUTATIONS:
        path = ROOT / "mod/mistrimulti/gml" / which
        originals.setdefault(path, path.read_text())
        text = originals[path]
        if old not in text:
            print("MISSING PATTERN:", name)
            bad += 1
            continue
        if name not in ALONE:
            path.write_text(text.replace(old, new, 1))
        else:
            other, a, b = ALONE[name]
            side = ROOT / "mod/mistrimulti/gml" / other
            originals.setdefault(side, side.read_text())
            now = side.read_text()
            assert a in now, (name, a)
            side.write_text(now.replace(a, b, 1))
            # The other path alone switched off must pass, or the mutation itself was not what the test noticed.
            if subprocess.run([sys.executable, "test_guestchar.py"] + tests, cwd=ROOT / "tests", capture_output=True, timeout=900).returncode:
                print("FAILS WITHOUT THE MUTATION:", name, flush=True)
                bad += 1
            now = path.read_text()
            assert old in now, (name, old)
            path.write_text(now.replace(old, new, 1))
        out = subprocess.run([sys.executable, "test_guestchar.py"] + tests, cwd=ROOT / "tests", capture_output=True, text=True, timeout=900)
        path.write_text(text)
        if name in ALONE:
            side.write_text(originals[side])
        caught = out.returncode != 0
        print(("caught " if caught else "NOT CAUGHT ") + name, flush=True)
        bad += 0 if caught else 1
finally:
    for path, text in originals.items():
        path.write_text(text)
sys.exit(1 if bad else 0)
