// Singleplayer / multiplayer save spaces.
//
// Solo saves live in <config>/saves. Multiplayer worlds live in <config>/multiplayer/saves.
// The game finds saves through one global (CONFIG_DIRECTORY), so switching spaces = pointing it at
// the other folder and rebuilding Setup's save list. The title screen always starts in the solo space.
// New Game and Load Game ask "Singleplayer or Multiplayer?" first. Multiplayer then shows "Host a game / Join a game"
// (MistriMultiMenu.gml), which asks the launcher (started by Steam) to host or join; nothing has to be set up beforehand.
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

// "host", "join" or "" from control.json (written by the launcher for this session)
function mistrimulti_savespace_mode() {
    var kept = __mistrimulti_savespace();
    if (kept.active && is_string(kept[$ "mode"]) && kept.mode != "") return kept.mode;   // read before the save folder switch
    var control = mistrimulti_data_dir() + "/control.json";
    if (!file_exists(control)) return "";
    var cfg = try_read_json_file(control);
    if (!is_struct(cfg) || cfg[$ "enabled"] != true) return "";
    return is_string(cfg[$ "mode"]) ? cfg.mode : "";
}

// Rebuilds Setup.load_menu_data from the current save manager. Mirrors the list Setup's create
// builds for the Load menu, because the game built it before this code could redirect the folder.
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
                // A guest sees its own character of the world in the list, not the host's that the downloaded save holds.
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

// Points the game at the multiplayer or the solo save folder and refreshes its save list.
function mistrimulti_savespace_set(multiplayer) {
    var s = __mistrimulti_savespace();
    if (s.solo_dir == undefined) s.solo_dir = CONFIG_DIRECTORY;
    vault_close_all_vaults();
    CONFIG_DIRECTORY = multiplayer ? s.solo_dir + "/multiplayer" : s.solo_dir;
    Setup.save_manager = new SaveManager();
    s.active = multiplayer;
    mistrimulti_savespace_rebuild_menu();
    mmapi_log_info("mistrimulti", (multiplayer ? "Multiplayer" : "Singleplayer") + " save space: " + CONFIG_DIRECTORY);
    mmapi_log_flush("mistrimulti");
}

// Switches space; on failure puts the solo folder back so solo saves are never exposed to a session.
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

// The game's choice buttons are 97 px wide, too narrow for long labels (keep them under about 18 characters): use the popup's width.
// labels (optional): the longest of these texts decides how wide the popup gets (a character's row is longer than the game's 180 px).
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

// Text arguments are local keys; pass literal text through mistrimulti_menu_t().
function mistrimulti_savespace_popup(title_key, body_key) {
    var popup = popup_creator(title_key, body_key);
    popup.create_button("misc_local/cancel");
    popup.spawn();
}

// True while the Singleplayer / Multiplayer question or the Host / Join flow is really on screen. The flag alone is never trusted: a popup
// the game closes by itself (Escape, a click outside it) never calls a button, so a flag nobody clears would leave New Game dead until
// the game is restarted. A flag without a live popup or flow is cleared here (and a flow left without anything on screen is reset).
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

// kind: "new" continues entering a new game, "load" opens the Load menu.
function mistrimulti_savespace_choose(kind, arg) {
    var s = __mistrimulti_savespace();
    if (mistrimulti_savespace_choosing_live()) return;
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
        // Host a game / Join a game; the flow calls mistrimulti_savespace_enter when the player starts playing.
        try { mistrimulti_menu_begin(kind, arg); }
        catch (e) {
            s.choosing = false;
            mmapi_log_error("mistrimulti", "Multiplayer menu failed: " + string(e));
            mistrimulti_savespace_popup("mistrimulti/offline_title", "mistrimulti/menu_failed_body");
        }
        return;
    }
    mistrimulti_menu_leave_multiplayer();   // a session left from backing out after "Start playing" must not go on
    if (!mistrimulti_savespace_try_set(false)) return;
    if (kind == "new") s.orig_enter_game(arg);
    else s.orig_transition_to(Menu.Load);
}

// The player chose to start playing (the launcher hosts, or the host's world was downloaded): switch to the multiplayer saves.
function mistrimulti_savespace_enter(kind, arg) {
    var s = __mistrimulti_savespace();
    s.new_world = false;                                   // nothing of a New world that was abandoned carries over
    global.__mistrimulti_new_world_options = undefined;
    // The role of THIS session, from control.json: a session that was left without the title screen (Escape on Continue world, Back
    // out of the Load menu) kept the multiplayer space on and its own role, and the player may now have taken the other one.
    s.mode = "";
    var mode_before = mistrimulti_savespace_mode();   // kept for the session
    if (!mistrimulti_savespace_try_set(true)) {
        mistrimulti_menu_send("stop", undefined);
        mistrimulti_savespace_popup("mistrimulti/offline_title", "mistrimulti/menu_failed_body");
        return;
    }
    s.mode = mode_before;
    s.entry = kind;   // "new" (New Game > Multiplayer) or "load" (Load Game > Multiplayer): the character logic reads it for the session
    if (kind == "new") mistrimulti_savespace_enter_multiplayer(arg);
    else s.orig_transition_to(Menu.Load);
}

// The newest world in the multiplayer folder (the host's downloaded world for a guest), or undefined.
function mistrimulti_savespace_newest_world() {
    var paths = Setup.save_manager.get_saves_ordered();
    if (array_length(paths) == 0) return undefined;
    return Setup.save_manager.manifest.get(paths[0]);
}

// The newest world of this player's own, for Continue world, or undefined. The folder also holds the worlds of friends this player
// joined (the launcher downloads a host's world there, and the game lists saves by last_played), so the newest save can be a friend's
// world, whose save holds the friend's character. Those are the game ids the guest side remembered in characters/worlds.json
// (MistriMultiCharPicker.gml); they are skipped, except a world this install hosted itself: its own world, which a friend who had
// downloaded it once hosted while this player joined as a guest. A damaged list skips nothing (the newest world, as before).
function mistrimulti_savespace_host_world() {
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
        var key = joined[$ ident];
        if (is_string(key) && key != "" && (hosted == "" || !file_exists(hosted + ident + "/world.json"))) continue;
        return bundle;
    }
    return undefined;
}

// The worlds this install hosted have worlds/<its identity>_<game id>/world.json (MistriMultiPlayerSync.gml writes it each time it
// hosts one). Returns that path up to the game id, or "" when the identity is not known yet. The identity is the one the session
// will use (MistriMultiIdentity.gml): the launcher's in control.json, else the local one this install kept; nothing is created here.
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

// The downloaded world of this join (its game id, told by the launcher), or the newest one when nothing was told. A guest keeps
// the worlds of every host it has played with, and the newest of those need not be the one just downloaded.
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

// A guest plays the host's world only with the host's game version. The save says which version wrote it (info.version: the
// host's game when it saved, or when it loaded and patched it). The game refuses a save of a newer version with its "Invalid
// Save" popup, which names no reason, and patches one of an older version in place and plays it, after which the two games
// differ (items, villagers, what each side accepts in a record). So the guest is told in plain words and the join ends.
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

// Load Game > Multiplayer as a guest. The game's Load menu lists every multiplayer save as its own entry (each journal save has its
// own file, Interact.gml; Setup.gml lists them all): older downloads of the host's world and other hosts' worlds too. Only the save
// just downloaded (the newest save of the world the launcher reported, as New Game's join enters it) is the host's world as it is
// now: another world was left 2 s later with words about a new world, an older copy was played days behind the host. The player is
// told which save to pick and stays in the Load menu. Nothing reported (an older launcher): any save, as before.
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

// New Game -> Multiplayer. A guest enters the host's world (downloaded by the manager or at game start).
// A host with an earlier multiplayer world of its own chooses between continuing it and starting a new one.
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
    mcp.option("mistrimulti/new_world", mistrimulti_savespace_host_choice, [false, new_state]);
    mistrimulti_widen_choices(mcp);
}

function mistrimulti_savespace_host_choice(continue_world, new_state) {
    var s = __mistrimulti_savespace();
    var world = mistrimulti_savespace_host_world();
    if (continue_world && world != undefined) s.orig_enter_game(LoadState.Load(world));
    else mistrimulti_savespace_later(mistrimulti_world_options_ask, new_state);   // after this popup has closed
}

// ---- New world options (MistriMultiHearts.gml stores and applies them) ------------------------------------------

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
    mistrimulti_savespace_later(mistrimulti_world_options_ask_build, new_state);   // after this popup has closed
}

// Who may place, move and pick up furniture and buildings (MistriMultiRanch.gml; the host can change it later with SHIFT+F6).
function mistrimulti_world_options_ask_build(new_state) {
    var mcp = new MultipleChoicePopup("mistrimulti/opt_build_title");
    mcp.option("mistrimulti/opt_build_all", mistrimulti_world_options_build, ["all", new_state]);
    mcp.option("mistrimulti/opt_build_host", mistrimulti_world_options_build, ["host", new_state]);
    mistrimulti_widen_choices(mcp);
}

function mistrimulti_world_options_build(choice, new_state) {
    var s = __mistrimulti_savespace();
    var opts = mistrimulti_world_options_pending() ?? mistrimulti_world_options_default();
    s.new_world = true;   // the host starts a NEW world: MistriMultiMenu.gml saves it early so friends can join it
    opts.build = choice;
    mistrimulti_world_options_pending(opts);
    mmapi_log_info("mistrimulti", "New world options: " + json_stringify(opts));
    s.orig_enter_game(new_state);
}

// Runs fn(arg) a few frames later, once the popup that asked for it has finished closing.
function mistrimulti_savespace_later(fn, arg) {
    __mistrimulti_savespace().later = { fn: fn, arg: arg, frames: 12 };
}

// Every mod tick (the title screen too).
function mistrimulti_savespace_tick() {
    var s = __mistrimulti_savespace();
    if (s.choosing) mistrimulti_savespace_choosing_live();
    try { mistrimulti_title_mp_button_tick(); }
    catch (e) { mmapi_warn_rate_limited("mistrimulti_title_mp", "mistrimulti", "Title Multiplayer button failed: " + string(e)); }
    var l = s[$ "later"];
    if (!is_struct(l)) return;
    l.frames--;
    if (l.frames > 0) return;
    s.later = undefined;
    try { l.fn(l.arg); }
    catch (e) { mmapi_log_error("mistrimulti", "New world popup failed: " + string(e)); s.orig_enter_game(l.arg); }
}

// ---- The title screen's own Multiplayer button ---------------------------------------------------------------------
// The game builds its title buttons in one closure, so the button is added once they have all faded in: a copy of the game's
// button between Load Game (or New Game) and Settings, with the column spaced a little tighter so seven buttons take the
// room of six. Pressing it runs New Game's own button (so the game's checks and the new character's defaults stay the game's)
// and then goes straight to Host a game / Join a game, without the Singleplayer or Multiplayer question.

#macro MISTRIMULTI_TITLE_GAP 2

function mistrimulti_title_button_key(node) {
    var label = node[$ "text_label"];
    return is_struct(label) && is_string(label[$ "local_key"]) ? label.local_key : "";
}

// The title's buttons in order, or undefined while the menu is not ready (still fading in, or another screen).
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
    if (mistrimulti_savespace_choosing_live()) return;
    var cb = b.event_callbacks.tap;
    s.direct_mp = true;
    try { function_execute_alt(cb.func, cb.arg_array); }
    catch (e) { mmapi_log_error("mistrimulti", "Multiplayer button failed: " + string(e)); }
    s.direct_mp = false;   // New Game refused (save slots full): it showed its own popup
}

function mistrimulti_title_mp_button_tick() {
    var s = __mistrimulti_savespace();
    var menu = s[$ "title_menu"];
    if (!is_struct(menu) || menu[$ "mm_mp_button"] != undefined) return;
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
    mmapi_log_info("mistrimulti", "Title: Multiplayer button added");
}

// Wrapper installed over TitleMenu.enter_game. New Game asks first; Continue / Load keep the current space.
function mistrimulti_title_enter_game(load_state) {
    var s = __mistrimulti_savespace();
    try {
        if (load_state.type == LoadStateId.New && s[$ "direct_mp"] == true) {
            s.direct_mp = false;
            if (!mistrimulti_savespace_choosing_live()) { s.choosing = false; mistrimulti_savespace_chosen("new", true, load_state); }
            return;
        }
        if (load_state.type == LoadStateId.New) { mistrimulti_savespace_choose("new", load_state); return; }
        // Load Game > Multiplayer as a guest: only the save just downloaded from the host, then the version check of New Game's join
        // (the Load menu stays, so the space does too).
        if (load_state.type == LoadStateId.Load && s.active && mistrimulti_savespace_mode() == "join" && !mistrimulti_savespace_hosts_save(load_state)) return;
        if (load_state.type == LoadStateId.Load && s.active && mistrimulti_savespace_mode() == "join"
            && !mistrimulti_savespace_version_ok(load_state.loader.load_file("info"))) return;
    } catch (e) { mmapi_log_error("mistrimulti", "enter_game wrapper failed: " + string(e)); }
    s.orig_enter_game(load_state);
}

// Wrapper installed over TitleMenu.transition_to. Opening the Load menu asks which worlds to list.
function mistrimulti_title_transition_to(target) {
    var s = __mistrimulti_savespace();
    try {
        if (target == Menu.Load && !mistrimulti_savespace_choosing_live()) { mistrimulti_savespace_choose("load", undefined); return; }
    } catch (e) { mmapi_log_error("mistrimulti", "transition_to wrapper failed: " + string(e)); }
    s.orig_transition_to(target);
}

// Fires right after the title menu spawns, before its buttons are built.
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

// Every title entry starts in the solo space; a session that just ended is torn down here.
function mistrimulti_title_entered(ctx) {
    var s = __mistrimulti_savespace();
    s.choosing = false;
    s.choose_popup = undefined;
    s.new_world = false;
    s.joined_world = 0;
    s.mode = "";
    s.entry = "";
    var rt = __mistrimulti_runtime();
    rt.enabled = false;
    rt.initialized = false;
    try { mistrimulti_menu_title_entered(); }      // stops a host / join that is still running, closes menu screens
    catch (e) { mmapi_log_error("mistrimulti", "Menu reset failed: " + string(e)); }
    if (s.active) { mistrimulti_savespace_try_set(false); return; }
    try { mistrimulti_savespace_rebuild_menu(); }   // tag the solo list with [Single]
    catch (e) { mmapi_log_error("mistrimulti", "Could not label the solo save list: " + string(e)); }
}

function mistrimulti_local_missing(value, ctx) {
    switch (ctx.key) {
        case "mistrimulti/choose_mode": return "Singleplayer or Multiplayer?";
        case "mistrimulti/singleplayer": return "Singleplayer";
        case "mistrimulti/multiplayer": return "Multiplayer";
        case "mistrimulti/host_world": return "Multiplayer world";
        case "mistrimulti/continue_world": return "Continue world";
        case "mistrimulti/new_world": return "New world";
        case "mistrimulti/opt_hearts_title": return "Hearts with villagers";
        case "mistrimulti/opt_hearts_own": return "Own (Recommended)";
        case "mistrimulti/opt_hearts_shared": return "Shared";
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
    if (is_string(ctx.key) && string_copy(ctx.key, 1, 14) == "mistrimulti/t/") return mistrimulti_menu_text_for_key(ctx.key);   // texts made by MistriMultiMenu.gml
    return undefined;
}
