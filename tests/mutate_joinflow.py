import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
GML = ROOT / "mod/mistrimulti/gml"
M, V, G, P = "MistriMultiMenu.gml", "MistriMultiSaveSpace.gml", "MistriMultiGuestSave.gml", "MistriMultiPlayerSync.gml"
WALK = ["test_every_cancel_path_resets_and_can_restart"]
HEAL = ["test_stuck_flags_heal_themselves"]
CHECK = ["test_world_check_before_entering"]

MENU_MUTATIONS = [
    ("backing out to the title keeps multiplayer on", V, "    mistrimulti_menu_leave_multiplayer();\n    mistrimulti_savespace_try_set(false);\n}", "}", ["test_back_on_the_title_ends_multiplayer"]),
    ("a host still choosing is sent out", V, "    if (ANCHOR.popup_is_open() || LOAD_SEQUENCE.is_active()) return;", "    if (LOAD_SEQUENCE.is_active()) return;", ["test_back_on_the_title_ends_multiplayer"]),
    ("a loading host is sent out", V, "    if (ANCHOR.popup_is_open() || LOAD_SEQUENCE.is_active()) return;", "    if (ANCHOR.popup_is_open()) return;", ["test_back_on_the_title_ends_multiplayer"]),
    ("a host in its world is sent out", V, " || menu.close_requested ||", " ||", ["test_back_on_the_title_ends_multiplayer"]),
    ("a host in the load menu is sent out", V, " || menu.menu_target != Menu.Title || menu.top_menu != undefined) return;", ") return;", ["test_back_on_the_title_ends_multiplayer"]),
    ("Back submits the text box", M, "    popup.name_input.set_text(\"\");\n", "", ["test_text_box_back_and_escape"]),
    ("Escape does not leave the text box", M, "keyboard_check_pressed(vk_escape)", "false", ["test_text_box_back_and_escape"]),
    ("the text box keeps the short limit", M, "        f.input.name_input.set_max_width(110).allow_line_breaks(false);\n", "", ["test_long_text_fits_the_box_in_every_language"]),
    ("a removed password is still used", M, "        f.pass = \"\";\n        mistrimulti_menu_show_later(\"host\", false);", "        mistrimulti_menu_show_later(\"host\", false);", ["test_host_password_can_be_removed"]),
    ("Try again forgets the typed address", M, "if (f.err == 4 && f.typed)", "if (false)", ["test_unanswered_typed_address_is_kept"]),
    ("long host rows do not widen the list", M, "mistrimulti_widen_choices(mcp, labels);", "mistrimulti_widen_choices(mcp);", ["test_host_rows_widen_the_list"]),
    ("Escape / click outside a popup is not a Cancel", M, 'if (f.stage != "input" && f.popup != undefined && f.popup[$ "close_requested"] == true) {', "if (false) {", WALK + HEAL + ["test_mutation_probe_cancel"],
     (V, "    if (s.choosing) mistrimulti_savespace_choosing_live();\n", "")),
    ("reset leaves the choosing flag set", M, "    m.flow = undefined;\n    __mistrimulti_savespace().choosing = false;\n    if (f != undefined) {", "    m.flow = undefined;\n    if (f != undefined) {", WALK,
     (V, "    s.choosing = false;\n    s.choose_popup = undefined;\n    try { mistrimulti_menu_reset(true); }", "    try { mistrimulti_menu_reset(true); }")),
    ("a cancel never stops the session", M, "    if (f != undefined && f.stage != \"choose\" && f.stage != \"host\" && f.stage != \"list\" && f.stage != \"input\") return true;", "    if (false) return true;", WALK),
    ("a cancel ignores a running session the stage does not show", M, "    return st.session != \"none\" || st.state == \"hosting\" || st.state == \"joining\" || st.state == \"downloading\" || st.state == \"ready\";", "    return false;", HEAL),
    ("a flow with nothing on screen is never reset", M, "if (f.idle > 180) {", "if (f.idle > 180000000) {", HEAL),
    ("beginning again leaves the old flow open", M, '    if (m.flow != undefined) mistrimulti_menu_reset(true);', '', HEAL),
    ("a dead flow counts as alive", M, "    if (f.popup != undefined && f.popup[$ \"close_requested\"] != true) return true;\n    if (f.input", "    if (f.popup != undefined) return true;\n    if (f.input", HEAL),
    ("the guest enters whatever world arrived", M, "if (st.hw != 0 && st.dw != 0 && st.hw != st.dw) {", "if (false) {", CHECK),
    ("a mismatch is not retryable", M, "if ((f.err == 48 || f.err == 49 || f.err == 23) && f.role == \"join\" && mistrimulti_menu_valid_ip(f.ip))", "if (false)", CHECK),
    ("a slot in use makes the guest start over", M, "if (st.err == 23 && f.slot_tries < 6) {", "if (false) {", ["test_slot_in_use_is_retried_without_starting_over"]),
    ("Try again after a slot in use searches again", M, "f.err == 49 || f.err == 23)", "f.err == 49)", ["test_slot_in_use_is_retried_without_starting_over"]),
    ("a zero-padded address is sent as typed", M, "            text = mistrimulti_menu_plain_ip(text);\n", "", ["test_typed_address_with_leading_zeros"]),
    ("a guest's silent launcher is blamed on the host", M, "mistrimulti_menu_fail(f.stage == \"wait_host\" ? 8 : 9); }", "mistrimulti_menu_fail(f.stage == \"wait_host\" ? 8 : 4); }", ["test_guest_silent_launcher_is_not_blamed_on_the_host"]),
    ("Continue world takes a friend's world", V, "        if (is_string(key) && key != \"\" && (hosted == \"\" || !file_exists(hosted + ident + \"/world.json\"))) continue;\n", "",
     ["test_continue_world_is_never_a_friends_world"]),
    ("Continue world skips a world this player hosted", V, " && (hosted == \"\" || !file_exists(hosted + ident + \"/world.json\"))", "",
     ["test_continue_world_keeps_a_world_this_player_hosted"]),
    ("any hosted world counts as this player's", V, "    var hosted = mistrimulti_savespace_hosted_prefix();", "    var hosted = mistrimulti_data_dir() + \"/worlds/steam_76561198000000002_\";",
     ["test_continue_world_keeps_a_world_this_player_hosted"]),
    ("the launcher's identity is ignored for hosted worlds", V, "        var uid = is_struct(cfg) ? cfg[$ \"uid\"] : undefined;", "        var uid = undefined;",
     ["test_continue_world_keeps_a_world_this_player_hosted"]),
    ("Start playing keeps the role of the session that was left", V, "    s.mode = \"\";\n    var mode_before", "    var mode_before", ["test_switching_role_without_the_title_screen"]),
    ("unsaved world words changed", M, "has not saved it yet. Ask them to sleep or save once, then press Join again.", "has not saved it.", CHECK),
    ("the host list does not mark an unsaved world", M, "if ((h.flags & 4) != 0 && (h.flags & 8) == 0) text +=", "if (false) text +=", CHECK),
    ("a host never tells its launcher the world", M, "    if (m.published != key && get_timer() >= m.publish_at) {", "    if (false) {", ["test_host_publishes_its_world"]),
    ("the world note is rewritten every frame", M, "            m.published = key;\n", "", ["test_host_publishes_its_world"]),
    ("the note carries the wrong id", M, "\"id=\" + key + \"\\n\"", "\"id=\" + string(floor(id) + 1) + \"\\n\"", ["test_host_publishes_its_world"]),
    ("a guest cannot see another world", M, "    if (string(Game.unique_identifier) != theirs) {", "    if (false) {", ["test_guest_notices_another_world"]),
    ("a busy launcher is not told to stop at the title", M, 'if (m.status != undefined && m.status.state != "stopped" && m.status.session != "none") {', 'if (m.status != undefined && m.alive && m.status.session != "none") {', ["test_title_entered_stops_a_busy_host"]),
    ("Singleplayer leaves the session running", V, '    mistrimulti_menu_leave_multiplayer();\n    if (!mistrimulti_savespace_try_set(false)) return;', '    if (!mistrimulti_savespace_try_set(false)) return;', ["test_singleplayer_ends_the_session"]),
    ("Singleplayer leaves the runtime on", V, "    rt.enabled = false;\n    rt.initialized = false;\n    rt.mode = \"off\";", "", ["test_singleplayer_ends_the_session"]),
    ("the guest loads the first world listed", V, "        world = mistrimulti_savespace_joined_world();\n", "", ["test_the_downloaded_world_is_the_one_loaded"]),
    ("an abandoned New world keeps its options", V, "    global.__mistrimulti_new_world_options = undefined;\n", "", ["test_abandoned_new_world_options"]),
    ("an abandoned New world keeps its early save", V, '    s.new_world = false;\n    global.__mistrimulti_new_world_options = undefined;', '    global.__mistrimulti_new_world_options = undefined;', ["test_abandoned_new_world_options"]),
    ("a new world is not saved early", M, "    if (__mistrimulti_savespace()[$ \"new_world\"] != true || m.save_tried) return;", "    return;", ["test_new_world_is_saved_early"]),
    ("a continued world is saved too", M, "    if (__mistrimulti_savespace()[$ \"new_world\"] != true || m.save_tried) return;", "    if (m.save_tried) return;", ["test_new_world_is_saved_early"]),
    ("the early save ignores a running scene", M, " || MIST.is_running() ||", " ||", ["test_new_world_is_saved_early"]),
    ("the early save runs away from home", M, " || !is_home_location(CURRENT_LOCATION_ID)) {", ") {", ["test_new_world_is_saved_early"]),
    ("the early save repeats", M, "    m.save_tried = true;\n    mistrimulti_menu_log(\"saving", "    mistrimulti_menu_log(\"saving", ["test_new_world_is_saved_early"]),
    ("a failed early save leaves the screen black", M, "        done = true;\n    } catch (e) {\n        mmapi_log_error(\"mistrimulti\", \"Saving the new world failed: \" + string(e));\n    }", "        done = true;\n    } catch (e) {\n        throw e;\n    }", ["test_new_world_is_saved_early"]),
    ("the host is not told", M, "\"MistriaMulti: your new world is saved. Friends can join now.\"", "\"Saved.\"", ["test_new_world_is_saved_early"]),
    ("the early save does not wait for the world note", M, "    if (m.published == key) mistrimulti_menu_early_save(r, m);", "    mistrimulti_menu_early_save(r, m);", ["test_new_world_is_saved_early"]),
    ("a stale flag survives the title screen", V, "    s.choosing = false;\n    s.choose_popup = undefined;\n    s.new_world = false;", "    s.new_world = false;", ["test_title_entered_forgets_the_world_state"]),
    ("a new world is not marked for the early save", V, '    s.new_world = true;', '', ["test_only_a_new_world_is_marked"]),
    ("a continued world is marked as new", V, "    if (continue_world && world != undefined) s.orig_enter_game(LoadState.Load(world));",
     "    if (continue_world && world != undefined) { s.new_world = true; s.orig_enter_game(LoadState.Load(world)); }", ["test_only_a_new_world_is_marked"]),
    ("choosing is trusted without a live popup", V, "    if (p != undefined && p[$ \"close_requested\"] != true) return true;\n    if (p == undefined && mistrimulti_menu_flow_alive()) return true;", "    return true;", HEAL + WALK),
]

GUEST_MUTATIONS = [
    ("the guest stays in the wrong world", G, 'if (state != "closed" && r[$ "world_mismatch"] == true) state = "wrongworld";', "", "test_guestsave.py", ["test_wrong_world_is_left"]),
    ("a vanished game's slot no longer counts as connected", P, 'occupant[$ "epoch"] == existing.epoch', 'occupant[$ "epoch"] != existing.epoch', "test_guestsave.py",
     ["test_returning_through_another_slot_retries"]),
    ("the guest hands its character to the wrong world", P, '        if (r[$ "world_mismatch"] == true) { r.player_ready = false; r.player_error = "The host plays another world."; return; }', "", "test_guestsave.py", ["test_wrong_world_gets_no_character"]),
    ("wrong-world words missing", G, 'case "mistrimulti/guest_wrong_body": return "The host is playing a different world', 'case "mistrimulti/guest_wrong_body_x": return "The host is playing a different world', "test_guestsave.py", ["test_wrong_world_is_left"]),
]

ASM_MUTATIONS = [
    ("the server ignores the host's world note", "linux/launcher.asm", "    cmp dword [wh_id], 0\n    je .anyworld\n    mov rcx, r13\n    call wf_name_id\n    cmp eax, [wh_id]\n    jne .each\n.anyworld:", "", "test_world_info"),
    ("an unsaved world gets someone else's save", "linux/launcher.asm", "    cmp dword [wh_id], 0\n    je .sendhdr\n    mov byte [wf_hdr+5], 4", "    jmp .sendhdr\n    mov byte [wf_hdr+5], 4", "test_world_info"),
    ("the world info is added after signing", "linux/launcher.asm", "    call wh_fill_hdr\n    call wa_sign_header\n    lea rcx, [wf_hdr]\n    mov edx, 144\n    call wf_send_all\n    test eax, eax\n    jz .free", "    call wa_sign_header\n    call wh_fill_hdr\n    lea rcx, [wf_hdr]\n    mov edx, 144\n    call wf_send_all\n    test eax, eax\n    jz .free", "test_world_info"),
    ("the discovery answer says nothing about the world", "linux/launcher.asm", "    call wh_disc_flags\n    mov rcx, [disc_sock]", "    mov rcx, [disc_sock]", "test_world_info"),
    ("a stop leaves the world note behind", "linux/menu.inc", "FN sess_stop\n    call wh_forget\n", "FN sess_stop\n", "test_menu_world_note_and_join"),
    ("the guest does not report the world info", "linux/menu.inc", "    mov eax, [wf_host_id]\n    mov [sv_hw], eax", "    xor eax, eax\n    mov [sv_hw], eax", "test_menu_world_note_and_join"),
    ("the guest client ignores status 4", "linux/net.inc", "    cmp eax, 4\n    je .unsaved\n", "", "test_menu_world_note_and_join"),
    ("a download stops the launcher's heartbeat", "linux/menu.inc", "    lea rax, [sv_status_tick]\n    mov [wf_tick], rax\n", "", "test_menu_download_keeps_heartbeat"),
    ("the download client never calls the heartbeat", "linux/net.inc", '    mov rax, [wf_tick]\n    test rax, rax\n    jz .wait\n    call rax\n.wait:', ".wait:", "test_menu_download_keeps_heartbeat"),
    ("a rejoin takes a new slot", "linux/menu.inc", "    cmp dword [sv_slot_busy], 0\n    je .slot\n.pick:", "    jmp .pick\n.pick:", "test_menu_rejoin_at_once"),
    ("a slot another player holds is tried again", "linux/menu.inc", "    mov dword [sv_slot_busy], 1\n", "", "test_menu_rejoin_at_once"),
    ("the world server queues few guests", "linux/launcher.asm", '    mov edx, 8', "    mov edx, 4              ; one connection is served at a time", "test_world_server_queue"),
    ("a note id of zero filter accepts any digits", "common/textutil.inc", "    cmp rax, 0x7fffffff\n    ja .no\n    inc ecx\n    cmp ecx, 12\n    jb .l\n.e: test ecx, ecx", "    inc ecx\n    cmp ecx, 12\n    jb .l\n.e: test ecx, ecx", "test_world_info"),
]


def run(cmd, env=None, cwd=None):
    return subprocess.run(cmd, cwd=cwd or ROOT / "tests", capture_output=True, text=True, timeout=1800, env=env)


originals = {}
bad = 0


def mutate(path, old, new):
    originals.setdefault(path, path.read_text())
    text = originals[path]
    if old not in text:
        return False
    path.write_text(text.replace(old, new, 1))
    return True


def restore(path):
    path.write_text(originals[path])


try:
    for name, which, old, new, tests, *more in MENU_MUTATIONS:
        path = GML / which
        if not mutate(path, old, new) or any(not mutate(GML / w2, o2, n2) for w2, o2, n2 in more):
            print("MISSING PATTERN:", name)
            bad += 1
            continue
        out = run([sys.executable, "test_menu.py"], env=dict(os.environ, ONLY=",".join(tests)))
        restore(path)
        for w2, _, _ in more:
            restore(GML / w2)
        print(("caught " if out.returncode != 0 else "NOT CAUGHT ") + name, flush=True)
        bad += 0 if out.returncode != 0 else 1
    for name, which, old, new, script, tests in GUEST_MUTATIONS:
        path = GML / which
        if not mutate(path, old, new):
            print("MISSING PATTERN:", name)
            bad += 1
            continue
        out = run([sys.executable, script] + tests)
        restore(path)
        print(("caught " if out.returncode != 0 else "NOT CAUGHT ") + name, flush=True)
        bad += 0 if out.returncode != 0 else 1
    if "--asm" in sys.argv:
        for name, which, old, new, test in ASM_MUTATIONS:
            path = ROOT / which
            if not mutate(path, old, new):
                print("MISSING PATTERN:", name)
                bad += 1
                continue
            build = subprocess.run(["sh", "scripts/build-linux.sh"], cwd=ROOT, capture_output=True, text=True)
            if build.returncode != 0:
                restore(path)
                print("BUILD FAILED:", name, build.stderr[-300:])
                bad += 1
                continue
            args = [sys.executable, "-I", "test_launcher_linux.py"] + [str(ROOT / "build" / n) for n in
                    ("mistrimulti-launcher", "mistrimulti-helper-linux", "fakegame-linux", "mistrimulti-manager")]
            out = run(args, env=dict(os.environ, ONLY=test))
            restore(path)
            print(("caught " if out.returncode != 0 else "NOT CAUGHT ") + name, flush=True)
            bad += 0 if out.returncode != 0 else 1
finally:
    for path, text in originals.items():
        path.write_text(text)
    if "--asm" in sys.argv:
        subprocess.run(["sh", "scripts/build-linux.sh"], cwd=ROOT, capture_output=True)
sys.exit(1 if bad else 0)
