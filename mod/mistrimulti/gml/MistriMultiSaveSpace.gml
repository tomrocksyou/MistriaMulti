// Save folders

function __mistrimulti_savespace() {
    if (global[$ "__mistrimulti_savespace"] == undefined) {
        global.__mistrimulti_savespace = {
            solo_dir: undefined, active: false, title_menu: undefined,
            orig_enter_game: undefined, orig_transition_to: undefined, choosing: false, error: "", entry: "",
            choose_popup: undefined, new_world: false,
        };
    }
    return global.__mistrimulti_savespace;
}

function mistrimulti_savespace_armed() {
    var control = mistrimulti_data_dir() + "/control.json";
    if (!file_exists(control)) return false;
    var cfg = try_read_json_file(control);
    return is_struct(cfg) && cfg[$ "enabled"] == true && (cfg[$ "mode"] == "host" || cfg[$ "mode"] == "join");
}

function mistrimulti_savespace_mode() {
    var kept = __mistrimulti_savespace();
    if (kept.active && is_string(kept[$ "mode"]) && kept.mode != "") return kept.mode;
    var control = mistrimulti_data_dir() + "/control.json";
    if (!file_exists(control)) return "";
    var cfg = try_read_json_file(control);
    if (!is_struct(cfg) || cfg[$ "enabled"] != true) return "";
    return is_string(cfg[$ "mode"]) ? cfg.mode : "";
}

function mistrimulti_savespace_rebuild_menu() {
    Setup.load_menu_data = List();
    var saves = Setup.save_manager.get_saves_ordered();
    for (var i = 0; i < array_length(saves); i++) {
        var path = saves[i];
        var load_bundle = Setup.save_manager.manifest.get(path);
        var loader = load_bundle.loader;
        var fail = false;
        var header = loader.load_file("header");
        if (header == undefined) {
            fail = true;
        } else {
            try {
                var info = loader.load_file("info");
                if (version_is_ahead(string_to_version("0.11.6"), info.version)) zero_eleven_six_hair_patch(header.preset);
                header.preset = player_animation_assets_deserialize(header.preset);
                header.load_bundle = load_bundle;
                header.path = path;
                header.farm_name = string(header.farm_name) + (__mistrimulti_savespace().active ? "  [Multi]" : "  [Single]");
                if (__mistrimulti_savespace().active && mistrimulti_savespace_mode() == "join") mistrimulti_charcache_apply(header, load_bundle[$ "game_ident"]);
                Setup.load_menu_data.push(header);
            } catch (e) { fail = true; }
        }
        if (fail) {
            loader.mark_invalid();
            Setup.save_manager.manifest.remove(path);
        }
    }
}

function mistrimulti_savespace_set(multiplayer) {
    var s = __mistrimulti_savespace();
    if (s.solo_dir == undefined) s.solo_dir = CONFIG_DIRECTORY;
    vault_close_all_vaults();
    if (s.active) mistrimulti_savespace_settings_home();
    else if (multiplayer && file_exists(s.solo_dir + "/multiplayer/settings.json")) {
        file_rename(s.solo_dir + "/multiplayer/settings.json", s.solo_dir + "/multiplayer/settings.old.json");
    }
    CONFIG_DIRECTORY = multiplayer ? s.solo_dir + "/multiplayer" : s.solo_dir;
    Setup.save_manager = new SaveManager();
    s.active = multiplayer;
    mistrimulti_savespace_rebuild_menu();
    mmapi_log_info("mistrimulti", (multiplayer ? "Multiplayer" : "Singleplayer") + " save space: " + CONFIG_DIRECTORY);
    mmapi_log_flush("mistrimulti");
}

// The game reads its settings only from the solo folder
function mistrimulti_savespace_settings_home() {
    var s = __mistrimulti_savespace();
    if (!s.active || s.solo_dir == undefined) return;
    var path = s.solo_dir + "/multiplayer/settings.json";
    if (file_exists(path)) file_rename(path, s.solo_dir + "/settings.json");
}

function mistrimulti_savespace_try_set(multiplayer) {
    var s = __mistrimulti_savespace();
    try { mistrimulti_savespace_set(multiplayer); return true; }
    catch (e) {
        s.error = string(e);
        mmapi_log_error("mistrimulti", "Save space switch failed: " + s.error);
        try { if (s.solo_dir != undefined) { CONFIG_DIRECTORY = s.solo_dir; mistrimulti_savespace_set(false); } }
        catch (e2) { mmapi_log_error("mistrimulti", "Save space restore failed: " + string(e2)); }
        s.active = false;
        return false;
    }
}

function mistrimulti_widen_choices(mcp, labels = undefined) {
    try {
        if (is_array(labels)) {
            var need = 0;
            for (var j = 0; j < array_length(labels); j++) need = max(need, ANCHOR.width_for_text_container(labels[j], 18) + 16);
            need = min(need, 380);
            if (need > mcp.popup.backplate.get_width()) {
                mcp.popup.backplate.set_width(need);
                mcp.popup.header.set_width(need);
            }
        }
        var w = mcp.popup.backplate.get_width() - 16;
        if (!is_real(w) || w <= 97) return;
        for (var i = 0; i < mcp.buttons.count(); i++) mcp.buttons.get(i).set_width(w);
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_widen", "mistrimulti", "Could not widen the popup buttons: " + string(e));
    }
}

function mistrimulti_savespace_popup(title_key, body_key) {
    var popup = popup_creator(title_key, body_key);
    popup.create_button("misc_local/cancel");
    popup.spawn();
}

function mistrimulti_savespace_choosing_live() {
    var s = __mistrimulti_savespace();
    if (!s.choosing) return false;
    var p = s.choose_popup;
    if (p != undefined && p[$ "close_requested"] != true) return true;
    if (p == undefined && mistrimulti_menu_flow_alive()) return true;
    s.choosing = false;
    s.choose_popup = undefined;
    try { mistrimulti_menu_reset(true); }
    catch (e) { mmapi_log_error("mistrimulti", "Menu reset failed: " + string(e)); }
    mmapi_log_info("mistrimulti", "The Singleplayer / Multiplayer choice was closed without an answer: New Game works again.");
    return false;
}

function mistrimulti_savespace_choose(kind, arg) {
    var s = __mistrimulti_savespace();
    if (is_struct(s[$ "later"]) || mistrimulti_savespace_choosing_live()) return;
    s.choosing = true;
    try {
        var mcp = new MultipleChoicePopup("mistrimulti/choose_mode");
        s.choose_popup = mcp.popup;
        mcp.option("mistrimulti/singleplayer", mistrimulti_savespace_chosen, [kind, false, arg]);
        mcp.option("mistrimulti/multiplayer", mistrimulti_savespace_chosen, [kind, true, arg]);
        mistrimulti_widen_choices(mcp);
    } catch (e) {
        s.choosing = false;
        s.choose_popup = undefined;
        mmapi_log_error("mistrimulti", "The Singleplayer / Multiplayer question failed: " + string(e));
        if (kind == "new") s.orig_enter_game(arg);
        else s.orig_transition_to(Menu.Load);
    }
}

function mistrimulti_savespace_chosen(kind, multiplayer, arg) {
    var s = __mistrimulti_savespace();
    s.choosing = false;
    s.choose_popup = undefined;
    if (multiplayer && !mistrimulti_game_supported()) { mistrimulti_savespace_popup("mistrimulti/offline_title", "mistrimulti/offline_version_body"); return; }
    if (multiplayer) {
        try { mistrimulti_menu_begin(kind, arg); }
        catch (e) {
            s.choosing = false;
            mmapi_log_error("mistrimulti", "Multiplayer menu failed: " + string(e));
            mistrimulti_savespace_popup("mistrimulti/offline_title", "mistrimulti/menu_failed_body");
        }
        return;
    }
    mistrimulti_menu_leave_multiplayer();
    if (!mistrimulti_savespace_try_set(false)) return;
    if (kind == "new") s.orig_enter_game(arg);
    else s.orig_transition_to(Menu.Load);
}

function mistrimulti_savespace_enter(kind, arg) {
    var s = __mistrimulti_savespace();
    s.new_world = false;
    s.old_save = false;
    global.__mistrimulti_new_world_options = undefined;
    s.mode = "";
    var mode_before = mistrimulti_savespace_mode();
    if (!mistrimulti_savespace_try_set(true)) {
        mistrimulti_menu_send("stop", undefined);
        mistrimulti_savespace_popup("mistrimulti/offline_title", "mistrimulti/menu_failed_body");
        return;
    }
    s.mode = mode_before;
    s.entry = kind;
    if (kind == "new") mistrimulti_savespace_enter_multiplayer(arg);
    else s.orig_transition_to(Menu.Load);
}

function mistrimulti_savespace_newest_world() {
    var paths = Setup.save_manager.get_saves_ordered();
    if (array_length(paths) == 0) return undefined;
    return Setup.save_manager.manifest.get(paths[0]);
}

function mistrimulti_savespace_host_world(besides = "") {
    var joined = {};
    try {
        var path = mistrimulti_data_dir() + "/characters/worlds.json";
        var index = file_exists(path) ? try_read_json_file(path) : undefined;
        if (is_struct(index) && is_struct(index[$ "worlds"])) joined = index.worlds;
    } catch (e) { mmapi_log_error("mistrimulti", "The list of joined worlds cannot be read: " + string(e)); }
    var hosted = mistrimulti_savespace_hosted_prefix();
    var paths = Setup.save_manager.get_saves_ordered();
    for (var i = 0; i < array_length(paths); i++) {
        var bundle = Setup.save_manager.manifest.get(paths[i]);
        var ident = string(bundle[$ "game_ident"]);
        if (ident == besides) continue;
        var key = joined[$ ident];
        if (is_string(key) && key != "" && (hosted == "" || !file_exists(hosted + ident + "/world.json"))) continue;
        return bundle;
    }
    return undefined;
}

function mistrimulti_savespace_hosted_prefix() {
    try {
        var dir = mistrimulti_data_dir();
        var cfg = file_exists(dir + "/control.json") ? try_read_json_file(dir + "/control.json") : undefined;
        var uid = is_struct(cfg) ? cfg[$ "uid"] : undefined;
        if (!mistrimulti_valid_uid(uid)) {
            var saved = file_exists(dir + "/local_identity.json") ? try_read_json_file(dir + "/local_identity.json") : undefined;
            uid = is_struct(saved) ? saved[$ "uid"] : undefined;
        }
        if (mistrimulti_valid_uid(uid)) return dir + "/worlds/" + string_replace_all(uid, ":", "_") + "_";
    } catch (e) { mmapi_log_error("mistrimulti", "The worlds this player hosted cannot be told apart: " + string(e)); }
    return "";
}

function mistrimulti_savespace_joined_world() {
    var id = __mistrimulti_savespace()[$ "joined_world"];
    if (is_real(id) && id > 0) {
        var paths = Setup.save_manager.get_saves_ordered();
        for (var i = 0; i < array_length(paths); i++) {
            var bundle = Setup.save_manager.manifest.get(paths[i]);
            if (string(bundle[$ "game_ident"]) == string(id)) return bundle;
        }
    }
    return mistrimulti_savespace_newest_world();
}

function mistrimulti_savespace_version_ok(info) {
    var v = is_struct(info) ? info[$ "version"] : undefined;
    var mine = mistrimulti_game_version_text();
    if (!is_struct(v) || mine == "") return true;
    var pre = v[$ "pre"];
    var theirs = string(v[$ "major"]) + "." + string(v[$ "minor"]) + "." + string(v[$ "patch"]) + ((is_real(pre) || is_int64(pre)) ? "-pre" + string(pre) : "");
    if (theirs == mine) return true;
    mmapi_log_info("mistrimulti", "The host's world was saved by game version " + theirs + " and this game is " + mine + ": not entered.");
    mistrimulti_menu_leave_multiplayer();
    mistrimulti_savespace_popup("mistrimulti/version_title", mistrimulti_menu_t("The host's world was saved by Fields of Mistria " + theirs
        + " and this game is " + mine + ". Both players need the same game version: update the older one (Steam), then join again."));
    return false;
}

function mistrimulti_savespace_hosts_save(load_state) {
    var id = __mistrimulti_savespace()[$ "joined_world"];
    if (!is_real(id) || id <= 0) return true;
    var world = mistrimulti_savespace_joined_world();
    if (!is_struct(world) || string(world[$ "game_ident"]) != string(id)) return true;
    if (string(load_state[$ "game_ident"]) == string(id) && load_state.loader[$ "save_path"] == world.loader[$ "save_path"]) return true;
    var header = world.loader.load_file("header");
    var farm = is_struct(header) && is_string(header[$ "farm_name"]) && header.farm_name != "" ? "\"" + header.farm_name + "\"" : "the host's farm";
    mmapi_log_info("mistrimulti", "Load menu: " + string(load_state.loader[$ "save_path"]) + " is not the save just downloaded (" + string(world.loader[$ "save_path"]) + "): not entered.");
    mistrimulti_savespace_popup("mistrimulti/not_hosts_save_title", mistrimulti_menu_t("This save is not the host's world as it is now. Choose the newest save of "
        + farm + " in the list: it was just downloaded from the host."));
    return false;
}

function mistrimulti_savespace_enter_multiplayer(new_state) {
    var s = __mistrimulti_savespace();
    var world = undefined;
    if (mistrimulti_savespace_mode() == "join") {
        world = mistrimulti_savespace_joined_world();
        if (world == undefined) {
            mistrimulti_savespace_try_set(false);
            mistrimulti_menu_send("stop", undefined);
            mistrimulti_savespace_popup("mistrimulti/no_world_title", "mistrimulti/no_world_body");
            return;
        }
        if (!mistrimulti_savespace_version_ok(world[$ "info"])) { mistrimulti_savespace_try_set(false); return; }
        s.orig_enter_game(LoadState.Load(world));
        return;
    }
    world = mistrimulti_savespace_host_world();
    if (world == undefined) { mistrimulti_world_options_ask(new_state); return; }
    var mcp = new MultipleChoicePopup("mistrimulti/host_world");
    mcp.option("mistrimulti/continue_world", mistrimulti_savespace_host_choice, [true, new_state]);
    if (mistrimulti_savespace_host_world(string(world[$ "game_ident"])) != undefined) mcp.option("mistrimulti/another_world", mistrimulti_savespace_another_world, []);
    mcp.option("mistrimulti/new_world", mistrimulti_savespace_host_choice, [false, new_state]);
    mistrimulti_widen_choices(mcp);
}

function mistrimulti_savespace_host_choice(continue_world, new_state) {
    var s = __mistrimulti_savespace();
    var world = mistrimulti_savespace_host_world();
    if (continue_world && world != undefined) s.orig_enter_game(LoadState.Load(world));
    else mistrimulti_savespace_later(mistrimulti_world_options_ask, new_state);
}

function mistrimulti_savespace_another_world() {
    mistrimulti_savespace_later(mistrimulti_savespace_world_list, undefined);
}

function mistrimulti_savespace_world_list(unused) {
    try { __mistrimulti_savespace().orig_transition_to(Menu.Load); }
    catch (e) { mmapi_log_error("mistrimulti", "The list of worlds could not open: " + string(e)); }
}

// New world options

function mistrimulti_world_options_ask(new_state) {
    mistrimulti_world_options_pending(mistrimulti_world_options_default());
    var mcp = new MultipleChoicePopup("mistrimulti/opt_hearts_title");
    mcp.option("mistrimulti/opt_hearts_own", mistrimulti_world_options_hearts, ["own", new_state]);
    mcp.option("mistrimulti/opt_hearts_shared", mistrimulti_world_options_hearts, ["shared", new_state]);
    mistrimulti_widen_choices(mcp);
}

function mistrimulti_world_options_hearts(choice, new_state) {
    var opts = mistrimulti_world_options_pending() ?? mistrimulti_world_options_default();
    opts.hearts = choice;
    mistrimulti_world_options_pending(opts);
    mistrimulti_savespace_later(mistrimulti_world_options_ask_marriage, new_state);
}

function mistrimulti_world_options_ask_marriage(new_state) {
    var mcp = new MultipleChoicePopup("mistrimulti/opt_marriage_title");
    mcp.option("mistrimulti/opt_marriage_separate", mistrimulti_world_options_marriage, ["separate", new_state]);
    mcp.option("mistrimulti/opt_marriage_one", mistrimulti_world_options_marriage, ["one", new_state]);
    mistrimulti_widen_choices(mcp);
}

function mistrimulti_world_options_marriage(choice, new_state) {
    var opts = mistrimulti_world_options_pending() ?? mistrimulti_world_options_default();
    opts.marriage = choice;
    mistrimulti_world_options_pending(opts);
    mistrimulti_savespace_later(mistrimulti_world_options_ask_build, new_state);
}

function mistrimulti_world_options_ask_build(new_state) {
    var mcp = new MultipleChoicePopup("mistrimulti/opt_build_title");
    mcp.option("mistrimulti/opt_build_all", mistrimulti_world_options_build, ["all", new_state]);
    mcp.option("mistrimulti/opt_build_host", mistrimulti_world_options_build, ["host", new_state]);
    mistrimulti_widen_choices(mcp);
}

function mistrimulti_world_options_build(choice, new_state) {
    var s = __mistrimulti_savespace();
    var opts = mistrimulti_world_options_pending() ?? mistrimulti_world_options_default();
    s.new_world = true;
    opts.build = choice;
    mistrimulti_world_options_pending(opts);
    mmapi_log_info("mistrimulti", "New world options: " + json_stringify(opts));
    s.orig_enter_game(new_state);
}

function mistrimulti_savespace_later(fn, arg) {
    __mistrimulti_savespace().later = { fn: fn, arg: arg, frames: 12 };
}

function mistrimulti_savespace_tick() {
    var s = __mistrimulti_savespace();
    if (s.choosing) mistrimulti_savespace_choosing_live();
    s.settings_wait = (s[$ "settings_wait"] ?? 0) + 1;
    if (s.settings_wait >= 60) {
        s.settings_wait = 0;
        try { mistrimulti_savespace_settings_home(); }
        catch (e) { mmapi_warn_rate_limited("mistrimulti_settings_home", "mistrimulti", "The settings could not be kept: " + string(e)); }
    }
    try { mistrimulti_title_mp_button_tick(); }
    catch (e) { mmapi_warn_rate_limited("mistrimulti_title_mp", "mistrimulti", "Title Multiplayer button failed: " + string(e)); }
    var l = s[$ "later"];
    if (!is_struct(l)) {
        try { mistrimulti_savespace_back_to_title(s); }
        catch (e) { mmapi_warn_rate_limited("mistrimulti_back_to_title", "mistrimulti", "Leaving multiplayer on the title screen failed: " + string(e)); }
        return;
    }
    l.frames--;
    if (l.frames > 0) return;
    s.later = undefined;
    try { l.fn(l.arg); }
    catch (e) { mmapi_log_error("mistrimulti", "New world popup failed: " + string(e)); s.orig_enter_game(l.arg); }
}

// Backed out to the bare title screen: Continue must open a solo save again
function mistrimulti_savespace_back_to_title(s) {
    var menu = s.title_menu;
    if (!s.active || s.choosing || !is_struct(menu) || menu.close_requested || menu.menu_target != Menu.Title || menu.top_menu != undefined) return;
    if (ANCHOR.popup_is_open() || LOAD_SEQUENCE.is_active()) return;
    mmapi_log_info("mistrimulti", "Back on the title screen: multiplayer ended");
    mistrimulti_menu_leave_multiplayer();
    mistrimulti_savespace_try_set(false);
}

// The title screen's own Multiplayer button

#macro MISTRIMULTI_TITLE_GAP 2

function mistrimulti_title_button_key(node) {
    var label = node[$ "text_label"];
    return is_struct(label) && is_string(label[$ "local_key"]) ? label.local_key : "";
}

function mistrimulti_title_buttons(menu) {
    var root = menu[$ "button_root"];
    if (!is_struct(root) || !is_array(root[$ "children"])) return undefined;
    var kids = root.children;
    var out = [];
    for (var i = 0; i < array_length(kids); i++) {
        var k = kids[i];
        if (mistrimulti_title_button_key(k) == "") continue;
        if (k[$ "alpha"] != 1 || k[$ "unlocked"] != true && mistrimulti_title_button_key(k) != "misc_local/continue") return undefined;
        array_push(out, k);
    }
    return array_length(out) >= 3 ? out : undefined;
}

function mistrimulti_title_mp_pressed() {
    var s = __mistrimulti_savespace();
    var b = s[$ "title_new_button"];
    if (!is_struct(b)) return;
    if (is_struct(s[$ "later"]) || mistrimulti_savespace_choosing_live()) return;
    var cb = b.event_callbacks.tap;
    s.direct_mp = true;
    try { function_execute_alt(cb.func, cb.arg_array); }
    catch (e) { mmapi_log_error("mistrimulti", "Multiplayer button failed: " + string(e)); }
    s.direct_mp = false;
}

// Continue unlocks itself every frame, so it took clicks through popups
function mistrimulti_title_guard_continue(menu) {
    if (menu[$ "mm_continue_guard"] == true) return;
    var root = menu[$ "button_root"];
    if (!is_struct(root) || !is_array(root[$ "children"])) return;
    for (var i = 0; i < array_length(root.children); i++) {
        var b = root.children[i];
        if (mistrimulti_title_button_key(b) != "misc_local/continue") continue;
        var think = b.event_callbacks.think;
        if (!is_struct(think)) return;
        b.set_think_callback(function(b, root, func, args) {
            function_execute_alt(func, args);
            if (!root.safe_unlocked) b.set_unlocked(false);
        }, [b, root, think.func, think.arg_array], true);
    }
    menu.mm_continue_guard = true;
}

function mistrimulti_title_mp_button_tick() {
    var s = __mistrimulti_savespace();
    var menu = s[$ "title_menu"];
    if (!is_struct(menu)) return;
    mistrimulti_title_guard_continue(menu);
    if (menu[$ "mm_mp_button"] != undefined) return;
    var list = mistrimulti_title_buttons(menu);
    if (list == undefined) return;
    var at = -1;
    var ref = undefined;
    for (var i = 0; i < array_length(list); i++) {
        var key = mistrimulti_title_button_key(list[i]);
        if (key == "misc_local/new_game") { ref = list[i]; if (at < 0) at = i + 1; }
        if (key == "misc_local/load_game") at = i + 1;
    }
    if (ref == undefined || at < 0) { menu.mm_mp_button = false; return; }
    s.title_new_button = ref;
    var root = menu.button_root;
    var h = ref.get_height();
    var b = ANCHOR.nine_slice(root)
        .set_size(ref.width, h)
        .set_align(Align.Center, Align.TopIn)
        .add_to_pilot(menu.pilot, true)
        .set_sprites_from_key("spr_ui_main_menu_button")
        .set_locked_sprite(spr_ui_main_menu_button_main)
        .set_tap_callback(mistrimulti_title_mp_pressed)
        .add_text_label("mistrimulti/multiplayer", COMMON_LUT, CommonLutIndex.BlackOnBeige)
        .add_hover_outline(spr_ui_main_menu_button_hover_outline);
    b.text_label.add_y(-1);
    b.set_think_callback(function(b, ref) {
        if (b.width != ref.width) { b.set_width(ref.width); b.hover_outline.set_size(ref.width + 4, b.height + 4); }
    }, [b, ref]);
    b.set_alpha(1);
    array_insert(list, at, b);
    for (var i = 0; i < array_length(list); i++) list[i].set_y(i * (h + MISTRIMULTI_TITLE_GAP));
    root.set_height(array_length(list) * (h + MISTRIMULTI_TITLE_GAP) - MISTRIMULTI_TITLE_GAP);
    menu.mm_mp_button = b;
    var rows = menu.pilot.map;
    var row = rows[array_length(rows) - 1];
    array_delete(rows, array_length(rows) - 1, 1);
    array_insert(rows, at, row);
    if (menu.pilot.position.y >= at) menu.pilot.position.y++;
    mmapi_log_info("mistrimulti", "Title: Multiplayer button added");
}

function mistrimulti_title_enter_game(load_state) {
    var s = __mistrimulti_savespace();
    try {
        if (load_state.type == LoadStateId.New && s[$ "direct_mp"] == true) {
            s.direct_mp = false;
            if (!mistrimulti_savespace_choosing_live()) { s.choosing = false; mistrimulti_savespace_chosen("new", true, load_state); }
            return;
        }
        if (load_state.type == LoadStateId.New) { mistrimulti_savespace_choose("new", load_state); return; }
        if (load_state.type == LoadStateId.Load && (is_struct(s[$ "later"]) || mistrimulti_savespace_choosing_live())) return;
        if (load_state.type == LoadStateId.Load && s.active && mistrimulti_savespace_mode() == "join" && !mistrimulti_savespace_hosts_save(load_state)) return;
        if (load_state.type == LoadStateId.Load && s.active && mistrimulti_savespace_mode() == "join"
            && !mistrimulti_savespace_version_ok(load_state.loader.load_file("info"))) return;
        s.old_save = load_state.type == LoadStateId.Load && s.active && mistrimulti_savespace_mode() == "host" && mistrimulti_savespace_is_older(load_state);
    } catch (e) { mmapi_log_error("mistrimulti", "enter_game wrapper failed: " + string(e)); }
    s.orig_enter_game(load_state);
}

function mistrimulti_title_transition_to(target) {
    var s = __mistrimulti_savespace();
    try {
        if (target == Menu.Load) { mistrimulti_savespace_choose("load", undefined); return; }
    } catch (e) { mmapi_log_error("mistrimulti", "transition_to wrapper failed: " + string(e)); }
    s.orig_transition_to(target);
}

function mistrimulti_menu_opened(ctx) {
    if (ctx.kind != Menu.Title) return;
    var s = __mistrimulti_savespace();
    try {
        var menu = ctx.menu;
        s.title_menu = menu;
        s.orig_enter_game = menu.enter_game;
        s.orig_transition_to = menu.transition_to;
        menu.enter_game = mistrimulti_title_enter_game;
        menu.transition_to = mistrimulti_title_transition_to;
    } catch (e) {
        s.error = string(e);
        mmapi_log_error("mistrimulti", "Title menu wrap failed (solo behaviour unchanged): " + s.error);
    }
    mmapi_log_flush("mistrimulti");
}

// Nothing of a session may reach a solo save loaded next
function mistrimulti_session_over() {
    var rt = __mistrimulti_runtime();
    rt.enabled = false;
    rt.initialized = false;
    rt.mode = "off";
    rt.player_owner = undefined;
    rt.laid_today = undefined;
    rt.laid = undefined;
    rt.chores = false;
    rt.dg = undefined;
    try { mistrimulti_wallet_letter_purses(); }
    catch (e) { mmapi_log_error("mistrimulti", "Letter gold could not be put back: " + string(e)); }
    try { if (is_struct(rt[$ "story"]) && is_struct(rt.story[$ "view"])) __mistrimulti_story_view_disarm(rt.story); }
    catch (e) { mmapi_log_error("mistrimulti", "Story scenes could not be put back: " + string(e)); }
}

function mistrimulti_title_entered(ctx) {
    var s = __mistrimulti_savespace();
    s.choosing = false;
    s.choose_popup = undefined;
    s.new_world = false;
    s.old_save = false;
    s.joined_world = 0;
    s.mode = "";
    s.entry = "";
    mistrimulti_session_over();
    try { mistrimulti_menu_title_entered(!is_struct(ctx) || ctx[$ "from_game"] != false); }
    catch (e) { mmapi_log_error("mistrimulti", "Menu reset failed: " + string(e)); }
    if (s.active) { mistrimulti_savespace_try_set(false); return; }
    try { mistrimulti_savespace_rebuild_menu(); }
    catch (e) { mmapi_log_error("mistrimulti", "Could not label the solo save list: " + string(e)); }
}

function mistrimulti_local_missing(value, ctx) {
    switch (ctx.key) {
        case "mistrimulti/choose_mode": return "Singleplayer or Multiplayer?";
        case "mistrimulti/singleplayer": return "Singleplayer";
        case "mistrimulti/multiplayer": return "Multiplayer";
        case "mistrimulti/host_world": return "Multiplayer world";
        case "mistrimulti/continue_world": return "Continue world";
        case "mistrimulti/another_world": return "Another world";
        case "mistrimulti/new_world": return "New world";
        case "mistrimulti/opt_hearts_title": return "Hearts with villagers";
        case "mistrimulti/opt_hearts_own": return "Own (Recommended)";
        case "mistrimulti/opt_hearts_shared": return "Shared";
        case "mistrimulti/opt_marriage_title": return "Marrying a villager";
        case "mistrimulti/opt_marriage_separate": return "Separate";
        case "mistrimulti/opt_marriage_one": return "One per villager";
        case "mistrimulti/opt_build_title": return "Furniture and buildings";
        case "mistrimulti/opt_build_all": return "Everyone";
        case "mistrimulti/opt_build_host": return "Host only";
        case "mistrimulti/no_world_title": return "No world to join yet";
        case "mistrimulti/version_title": return "Different game versions";
        case "mistrimulti/not_hosts_save_title": return "Not the host's world";
        case "mistrimulti/no_world_body": return "The host's world was not found on this computer. Choose Multiplayer and Join a game again.";
        case "mistrimulti/offline_title": return "Multiplayer is offline";
        case "mistrimulti/offline_version_body": return "The game was updated and MistriaMulti has not been updated for it yet.";
        case "mistrimulti/menu_failed_body": return "The multiplayer menu could not start. Singleplayer is not affected. Details are in the MistriaMulti log.";
    }
    if (is_string(ctx.key) && string_copy(ctx.key, 1, 14) == "mistrimulti/t/") return mistrimulti_menu_text_for_key(ctx.key);
    return undefined;
}

// Friends download the newest save of the world: an older one the host opened is saved again under a new name first
function mistrimulti_savespace_is_older(load_state) {
    var paths = Setup.save_manager.get_saves_ordered();
    for (var i = 0; i < array_length(paths); i++) {
        var bundle = Setup.save_manager.manifest.get(paths[i]);
        if (string(bundle[$ "game_ident"]) == string(load_state[$ "game_ident"])) return bundle.loader[$ "save_path"] != load_state.loader[$ "save_path"];
    }
    return false;
}
