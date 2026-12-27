function __mistrimulti_runtime() {
    if (global[$ "__mistrimulti"] == undefined) {
        global.__mistrimulti = {
            registered: false, initialized: false, enabled: false,
            ticks: 0, id: 0, epoch: "", mode: "off", bridge: "",
            peers: array_create(8, undefined), ev: undefined,
            peer_epoch: array_create(8, ""),
            mask: 0, last_mask: 0, look_signature: "", watches: [],
            terrain_cursor: -1, snapshot_pending: false,
            dirty_world: false, apply_depth: 0, last_frame: "",
            warning: "", clock: undefined, room: "", status: undefined,
            status_heartbeat: -1, status_seen_at: 0,
            character_owner: undefined, character_pending: false,
            character_ready_ticks: 0, character_menu: undefined,
            character_preset: undefined, character_loaded: false,
            character_phase: "", character_ask: undefined, character_entry: "load",
        };
    }
    return global.__mistrimulti;
}

// The mod's data folder (control.json, bridges, menu, worlds). mmapi_mod_data_dir follows the game's CONFIG_DIRECTORY, which
// the multiplayer save space moves to <config>/multiplayer, so the folder is read once at load, before any switch, and kept.
function mistrimulti_data_dir() {
    if (global[$ "__mistrimulti_data_dir"] == undefined) global.__mistrimulti_data_dir = mmapi_mod_data_dir("mistrimulti");
    return global.__mistrimulti_data_dir;
}

// A diagnostic line for the real-game tests, at most 30 per key and session, so the log stays small.
function mistrimulti_trace(key, text, limit = 30) {
    if (global[$ "__mistrimulti_trace"] == undefined) global.__mistrimulti_trace = {};
    var n = global.__mistrimulti_trace[$ key] ?? 0;
    if (n >= limit) return;
    global.__mistrimulti_trace[$ key] = n + 1;
    try { mmapi_log_info("mistrimulti", "trace " + key + ": " + text); mmapi_log_flush("mistrimulti"); } catch (e) {}
}

function __mistrimulti_init_stop(reason) {
    try { mmapi_log_warn("mistrimulti", "Multiplayer not started: " + reason); mmapi_log_flush("mistrimulti"); } catch (e) {}
}

function mistrimulti_initialize() {
    var r = __mistrimulti_runtime();
    r.initialized = true;
    r.boot_stage = "control";
    mmapi_log_info("mistrimulti", "Data directory: " + mistrimulti_data_dir());
    mmapi_log_flush("mistrimulti");
    var control = mistrimulti_data_dir() + "/control.json";
    if (!file_exists(control)) { __mistrimulti_init_stop("control.json not found at " + control); return; }
    var cfg = try_read_json_file(control);
    if (!is_struct(cfg) || cfg[$ "enabled"] != true) { __mistrimulti_init_stop("control.json is unreadable or not enabled"); return; }
    if (cfg[$ "mode"] != "host" && cfg[$ "mode"] != "join") { __mistrimulti_init_stop("control.json has no valid mode"); return; }
    if (!is_real(cfg[$ "id"]) || cfg.id < 0 || cfg.id > 7 || floor(cfg.id) != cfg.id) { __mistrimulti_init_stop("control.json has an invalid player id"); return; }
    if ((cfg.mode == "host") != (cfg.id == 0)) { __mistrimulti_init_stop("mode " + string(cfg.mode) + " does not match player id " + string(cfg.id)); return; }
    if (!is_string(cfg[$ "epoch"]) || !is_string(cfg[$ "bridge"])) { __mistrimulti_init_stop("control.json has no epoch or bridge"); return; }
    // Bridge paths are confined to this mod's own data folder.
    var native_root = mistrimulti_data_dir() + "/bridge_";
    var root = string_replace_all(native_root, "\\", "/");
    var bridge = string_replace_all(cfg.bridge, "\\", "/");
    if (string_lower(bridge) != string_lower(root + string(cfg.id))) { __mistrimulti_init_stop("bridge path [" + bridge + "] differs from the expected [" + root + string(cfg.id) + "]"); return; }
    r.boot_stage = "bridge directory";
    mistrimulti_forget_session_peers();
    r.id = cfg.id;
    r.epoch = cfg.epoch;
    r.mode = cfg.mode;
    r.bridge = native_root + string(cfg.id);
    directory_create(r.bridge);
    // How the player entered this world (MistriMultiSaveSpace.gml): New Game asks for a new character, Load Game continues one.
    r.character_entry = __mistrimulti_savespace()[$ "entry"] == "new" ? "new" : "load";
    mistrimulti_identity_initialize(cfg);
    mistrimulti_trust_initialize();
    mistrimulti_player_data_initialize();
    mistrimulti_events_initialize();
    mistrimulti_register_events();
    r.enabled = true;
    r.boot_stage = "ready";
    // Register diagnostics only when the MMAPI debug agent is enabled.
    var debug_cfg = mmapi_config_load("mmapi");
    global.__mistrimulti_debug_on = debug_cfg[$ "debug_enabled"] == true;
    if (global.__mistrimulti_debug_on) {
        mmapi_debug_register_fn("mistrimulti.inspect", mistrimulti_debug_inspect, { mod_name: "mistrimulti" });
        mmapi_debug_register_fn("mistrimulti.tile", mistrimulti_debug_tile, { mod_name: "mistrimulti" });
        mmapi_debug_register_fn("mistrimulti.apply", mistrimulti_apply_terrain, { mod_name: "mistrimulti" });
        mmapi_debug_register_fn("mistrimulti.guard", mistrimulti_save_guard, { mod_name: "mistrimulti" });
        mmapi_debug_register_fn("mistrimulti.watch", mistrimulti_tool_targets, { mod_name: "mistrimulti" });
        mmapi_debug_register_fn("mistrimulti.player_data", mistrimulti_debug_player_data, { mod_name: "mistrimulti" });
        mmapi_debug_register_fn("mistrimulti.checkpoint", mistrimulti_player_checkpoint, { mod_name: "mistrimulti" });
        mmapi_debug_register_fn("mistrimulti.player_store", mistrimulti_player_store, { mod_name: "mistrimulti" });
        mmapi_debug_register_fn("mistrimulti.player_load", mistrimulti_player_load, { mod_name: "mistrimulti" });
        mmapi_debug_register_fn("mistrimulti.player_restore", mistrimulti_player_restore, { mod_name: "mistrimulti" });
        mmapi_debug_register_fn("mistrimulti.events", mistrimulti_events_debug, { mod_name: "mistrimulti" });
        mmapi_debug_register_fn("mistrimulti.progress", mistrimulti_debug_progress, { mod_name: "mistrimulti" });
        mmapi_debug_register_fn("mistrimulti.farm", mistrimulti_farm_debug, { mod_name: "mistrimulti" });
        mmapi_debug_register_fn("mistrimulti.character", mistrimulti_debug_character, { mod_name: "mistrimulti" });
        mmapi_debug_register_fn("mistrimulti.containers", mistrimulti_containers_debug, { mod_name: "mistrimulti" });
        mmapi_debug_register_fn("mistrimulti.drops", mistrimulti_drops_debug, { mod_name: "mistrimulti" });
        mmapi_debug_register_fn("mistrimulti.ranch", mistrimulti_ranch_debug, { mod_name: "mistrimulti" });
        mmapi_debug_register_fn("mistrimulti.fishtrap", mistrimulti_fishtrap_debug, { mod_name: "mistrimulti" });
        mmapi_debug_register_fn("mistrimulti.museum", mistrimulti_museum_debug, { mod_name: "mistrimulti" });
        mmapi_debug_register_fn("mistrimulti.guestsave", mistrimulti_guestsave_debug, { mod_name: "mistrimulti" });
        mmapi_debug_register_fn("mistrimulti.import_character", mistrimulti_guestsave_import, { mod_name: "mistrimulti" });
        mmapi_debug_register_fn("mistrimulti.wallet", mistrimulti_wallet_debug, { mod_name: "mistrimulti" });
        mmapi_debug_register_fn("mistrimulti.renown", mistrimulti_renown_debug, { mod_name: "mistrimulti" });
        mmapi_debug_register_fn("mistrimulti.dungeon", mistrimulti_dungeon_debug, { mod_name: "mistrimulti" });
        mmapi_debug_register_fn("mistrimulti.story", mistrimulti_story_debug, { mod_name: "mistrimulti" });
        mmapi_debug_register_fn("mistrimulti.seals", mistrimulti_seals_debug, { mod_name: "mistrimulti" });
        mmapi_debug_register_fn("mistrimulti.requests", mistrimulti_requests_debug, { mod_name: "mistrimulti" });
        mmapi_debug_register_fn("mistrimulti.trust", mistrimulti_trust_debug, { mod_name: "mistrimulti" });
        mmapi_debug_register_fn("mistrimulti.unlock_mines", mistrimulti_devtools_unlock_mines, { mod_name: "mistrimulti" });
    }
    mmapi_log_info("mistrimulti", "MistriaMulti 0.4.18 loaded: " + r.mode);
    mmapi_log_flush("mistrimulti");
}

// The runtime outlives a world session (title screen, then another world in the same game process). What was heard from the
// helper before must not count now: an old host frame would be taken for the host, and the real one for a restarted host.
function mistrimulti_forget_session_peers() {
    var r = __mistrimulti_runtime();
    mistrimulti_remove_ghosts();
    r.peers = array_create(8, undefined);
    r.peer_epoch = array_create(8, "");
    r.mask = 0;
    r.last_mask = 0;
    r.status = undefined;
    r.status_heartbeat = -1;
    r.status_seen_at = 0;
}

// Every synced feature registers its event kinds here (see docs/EVENT-LAYER.md).
function mistrimulti_register_events() {
    mistrimulti_event_register("look", { on_event: mistrimulti_look_event, on_peer: mistrimulti_look_peer });
    mistrimulti_terrain_register_events();
    mistrimulti_hearts_register_events();
    mistrimulti_farm_register_events();
    mistrimulti_player_register_events();
    mistrimulti_clock_register_events();
    mistrimulti_containers_register_events();
    mistrimulti_drops_register_events();
    mistrimulti_ranch_register_events();
    mistrimulti_fishtrap_register_events();
    mistrimulti_museum_register_events();
    mistrimulti_dungeon_register_events();
    mistrimulti_progress_register_events();
    mistrimulti_wallet_register_events();
    mistrimulti_renown_register_events();
    mistrimulti_story_register_events();
    mistrimulti_seals_register_events();
    mistrimulti_requests_register_events();
}

function mistrimulti_room_key() {
    if (!instance_exists(obj_ari) || GRID == undefined) return "";
    // The inside of a building is named by the building's place, not by the game's own grid number (MistriMultiBuildings.gml).
    return location_id_to_string(CURRENT_LOCATION_ID) + ":" + mistrimulti_room_part(GRID) + mistrimulti_dg_room_suffix();
}

function mistrimulti_tick() {
    var r = __mistrimulti_runtime();
    if (r[$ "tick_seen"] == undefined) {
        r.tick_seen = true;
        try { mmapi_log_warn("mistrimulti", "Mod tick is running."); mmapi_log_flush("mistrimulti"); } catch (e) {}
    }
    // The Host / Join menu and the badge's watchdog work on the title screen too, before any multiplayer world exists.
    try { mistrimulti_menu_tick(); mistrimulti_badge_watchdog(); mistrimulti_badge_tick(); mistrimulti_updateui_tick(); mistrimulti_savespace_tick(); }
    catch (e) { mmapi_warn_rate_limited("mistrimulti_menu_tick", "mistrimulti", "Multiplayer menu tick failed: " + string(e)); }
    // Multiplayer starts only after the player picked the multiplayer save space.
    if (!r.initialized && !__mistrimulti_savespace().active) return;
    if (!r.initialized) {
        try { mistrimulti_initialize(); }
        catch (e) {
            r.enabled = false;
            r.warning = "Startup failed at " + r.boot_stage;
            mmapi_log_error("mistrimulti", r.warning + ": " + string(e));
            mmapi_log_flush("mistrimulti");
        }
    }
    if (!r.enabled) return;
    r.ticks++;

    if (r.ticks mod 60 == 1) {
        mistrimulti_flush_roster();
        var status_path = r.bridge + "/status.json";
        var st = file_exists(status_path) ? try_read_json_file(status_path) : undefined;
        if (is_struct(st) && st[$ "running"] == true && is_real(st[$ "mask"]) && is_real(st[$ "heartbeat"])) {
            r.status = st;
            if (st.heartbeat != r.status_heartbeat) {
                r.status_heartbeat = st.heartbeat;
                r.status_seen_at = get_timer();
            }
            r.mask = get_timer() - r.status_seen_at < 3000000 ? clamp(floor(st.mask), 0, 255) : 0;
        } else if (is_struct(st) || get_timer() - r.status_seen_at >= 3000000) {
            // A stopped helper says so. A file that could not be read this once (the helper replaces it every second) is
            // not a disconnect: only three seconds of that are, like a heartbeat that stopped.
            r.mask = 0;
        }
    }
    if (r.ticks mod 900 == 1) {
        try {
            var st_text = is_struct(r.status) ? json_stringify(r.status) : "none";
            mmapi_log_warn("mistrimulti", "status: mode=" + r.mode + " id=" + string(r.id) + " mask=" + string(r.mask)
                + " player_ready=" + string(r.player_ready) + " pending=" + string(r.character_pending)
                + " helper=" + st_text);
            mmapi_log_flush("mistrimulti");
        } catch (e) {}
    }
    mistrimulti_player_data_tick();
    mistrimulti_character_tick();
    mistrimulti_guestsave_tick();
    mistrimulti_drops_frame(); // every frame: the game's item pickup is checked against the host's claims
    mistrimulti_dungeon_step(); // every frame: other players' monster projectiles move smoothly (MistriMultiDungeon.gml)
    mistrimulti_map_tick(); // keeps the other players' markers moving while the map menu is open
    try { mistrimulti_swing_watch(); } // every frame: a pause of one frame between two swings is seen
    catch (e) { mmapi_warn_rate_limited("mistrimulti_swing", "mistrimulti", "Swing count failed: " + string(e)); }
    if (r.ticks mod 3 != 0) return; // 20 Hz bridge; actors animate at the game frame rate.
    // A room change is settled once the location and the engine room stayed the same for a second: nothing is created
    // (other players, shared items, farm nodes) while the game is still tearing down the old room or building the new one.
    var room_now = "";
    try { room_now = instance_exists(obj_ari) && GRID != undefined ? mistrimulti_room_key() : ""; } catch (e) {}
    try { room_now += "@" + string(room); } catch (e) {}    // the engine room, if the mod runtime exposes it
    if (r[$ "room_seen"] != room_now) {
        mistrimulti_trace("room", "tick " + string(r.ticks) + " [" + string(r[$ "room_seen"]) + "] -> [" + room_now + "] ari " + string(instance_exists(obj_ari)), 500);
        r.room_seen = room_now;
        r.room_seen_at = r.ticks;
    }
    if (r[$ "room_was_settled"] != (r.ticks - r.room_seen_at >= 60)) {
        r.room_was_settled = r.ticks - r.room_seen_at >= 60;
        if (r.room_was_settled) mistrimulti_trace("room", "tick " + string(r.ticks) + " settled in [" + room_now + "]", 500);
    }
    r.room_settled = r.ticks - r.room_seen_at >= 60;
    if (ARI != undefined && GRID != undefined) mistrimulti_read_peers();
    mistrimulti_events_tick();
    var active = mistrimulti_local_active();
    if (active) {
        mistrimulti_watch_changes();
        mistrimulti_terrain_resync();
        if (r.ticks mod 60 == 0 || r.mask != r.last_mask) mistrimulti_update_look();
        if (r.mode == "host" && (r.mask & ~r.last_mask) != 0) r.snapshot_pending = true;
        r.last_mask = r.mask;
        mistrimulti_stream_terrain();
        mistrimulti_containers_tick();
        mistrimulti_drops_tick();
        mistrimulti_ranch_tick();
        mistrimulti_fishtrap_tick();
        mistrimulti_museum_tick();
        mistrimulti_dungeon_tick();
        mistrimulti_farm_tick();
        mistrimulti_wallet_tick();
        mistrimulti_renown_tick();
        mistrimulti_hearts_tick();
        mistrimulti_story_tick();
        mistrimulti_seals_tick();
        mistrimulti_requests_tick();
    } else {
        mistrimulti_remove_ghosts();
    }
    var frame = { v: 2, epoch: r.epoch, id: r.id, uid: r.uid, active: active, world: r.world_key };
    if (r.mode == "host" && is_struct(r[$ "world_opts"])) frame.o = r.world_opts;   // world options for the guests
    if (active) {
        var ari = instance_find(obj_ari, 0);
        frame.room = mistrimulti_room_key();
        frame.x = round(ari.x * 10) / 10;
        frame.y = round(ari.y * 10) / 10;
        frame.z = round(ari.z * 10) / 10;
        frame.c = ari.cardinal;
        frame.ba = ari.par.base_animation() ?? AnimationName.Idle;
        frame.att = mistrimulti_attachment_name(ari.par.attachment);
        frame.ma = mistrimulti_local_modifier(ari);
        frame.mn = r[$ "swing_n"] ?? 0;
        try { mistrimulti_local_pose(ari, frame); }
        catch (e) { mmapi_warn_rate_limited("mistrimulti_pose", "mistrimulti", "Pose failed: " + string(e)); }
        frame.name = string(ARI.name);
        mistrimulti_dungeon_frame(frame);
    }
    // The event layer adds as many queued events as fit within the helper's 16 KB frame. A game takes
    // part in events only while a world is loaded: on the title screen it would never acknowledge them.
    var in_world = ARI != undefined;
    var text = in_world ? mistrimulti_events_encode(frame) : json_stringify(frame);
    if (string_byte_length(text) > 16384) {
        r.warning = "A multiplayer update is too large.";
        return;
    }
    if (!mistrimulti_event_can_emit(1)) r.warning = "Multiplayer updates are waiting for a player.";
    else if (r.warning == "Multiplayer updates are waiting for a player.") r.warning = "";
    var reliable = in_world && mistrimulti_events_reliable();
    var framed = (reliable ? "1\n" : "0\n") + text;
    if (framed == r.last_frame) return;
    try {
        save_text_file(r.bridge + "/tx.tmp", framed);
        file_rename(r.bridge + "/tx.tmp", r.bridge + "/tx.frame");
        r.last_frame = framed;
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_tx", "mistrimulti", "Bridge write will retry.");
    }
}

// The modifier animation the local player shows (a tool swing), or -1.
function mistrimulti_local_modifier(ari) {
    for (var i = 0; i < array_length(ari.par.slots); i++) {
        var ma = ari.par.slots[i].modifier.animation_name;
        if (ma != undefined) return ma;
    }
    return -1;
}

// How the local player's character is played, for the others to play it the same way. fz: 1 while its animation stands still:
// the game stops it in a pausing menu or a window without focus (obj_ari step_begin, but not in a textbox), and during a tool
// charge or the fishing windup (par_anim_spd 0). bh: 1 while its base animation stays on its last frame instead of starting over
// (set_base_hold_on_last_frame: the cast rod while waiting for a bite, fainting, a charged hoe). hs: what it holds in its hands
// (par.held_sprite: an item over its head, the seed bag while sowing, bait), by the name of the game's sprite. mt: the mount it
// rides, as obj_ari's mount_per_frame draws it: the sprites of its four layers, the LUT and its column, the frame, the shadow and
// how far the rider sits from its usual place. al: how visible it is, when not fully: blinking after a hit, the teleport
// (par.alpha), 0 once its end of day began (obj_ari draws nothing then).
function mistrimulti_local_pose(ari, frame) {
    frame.fz = ari.par_anim_spd == 0 || (non_cutscene_pause() && ANCHOR.get_menu(Menu.Textbox) == undefined) ? 1 : 0;
    frame.bh = ari.par.slots[AnimationSlot.BaseArmLeft].base.end_behavior == PlayerAnimationEndBehavior.HoldLastFrame ? 1 : 0;
    var alpha = ARI.end_of_day_sequence == true ? 0 : round(ari.par.alpha * 20) / 20;
    if (alpha != 1) frame.al = alpha;
    if (ari.is_mounted()) {
        var sprites = ARI.mount.active_sprites();
        frame.mt = [mistrimulti_sprite_name(sprites.base_sprite), mistrimulti_sprite_name(sprites.base_cosmetic),
            mistrimulti_sprite_name(sprites.top_sprite), mistrimulti_sprite_name(sprites.top_cosmetic),
            mistrimulti_sprite_name(sprites.lut == undefined ? undefined : sprites.lut_texture), real(sprites.lut_index ?? 0),
            ari.mount_main.animation_frame, mistrimulti_sprite_name(sprites.shadow),
            ari.par_offset.x - ari.default_par_offset.x, ari.par_offset.y - ari.default_par_offset.y];
    }
    var held = ari.par[$ "held_sprite"];
    if (held == undefined) return;
    var name = mistrimulti_sprite_name(held.sprite_index);
    if (name != "") frame.hs = [name, held.image_index, held.x_offset, held.y_offset, held.flipped_x_offset, held.flips ? 1 : 0];
}

// The name of one of the game's sprites ("spr_..."), as the others look it up; "" for none.
function mistrimulti_sprite_name(sprite) {
    if (sprite == undefined) return "";
    var name = asset_to_string(sprite);
    return is_string(name) && string_length(name) <= 64 && string_copy(name, 1, 4) == "spr_" ? name : "";
}

// Every frame: counts the local player's swings (a modifier that starts), sent as "mn" so the others replay two identical swings.
function mistrimulti_swing_watch() {
    var r = __mistrimulti_runtime();
    if (!instance_exists(obj_ari)) return;
    var ma = mistrimulti_local_modifier(instance_find(obj_ari, 0));
    var last = r[$ "swing_last"] ?? -1;
    if (ma != -1 && ma != last) r.swing_n = ((r[$ "swing_n"] ?? 0) + 1) mod 1000000;
    r.swing_last = ma;
}

// This game takes part in the world: its room settled, its character exists and is finished (a guest still in the character
// editor or loading its records is not). The other players' characters are shown only then.
function mistrimulti_local_active() {
    var r = __mistrimulti_runtime();
    return r.room_settled == true && instance_exists(obj_ari) && ARI != undefined && GRID != undefined && r.player_ready && !r.character_pending;
}

// NaN is a number to a JSON reader and to is_real, and what a comparison makes of it is the runtime's choice (with IEEE rules it
// is never below nor above a range, so "refuse when below or above" lets it through): a number from another game that is
// checked against a range is first refused when it is NaN, the one value that is not equal to itself.
function mistrimulti_nan(v) {
    return is_real(v) && v != v;
}

function mistrimulti_read_peers() {
    var r = __mistrimulti_runtime();
    for (var i = 0; i < 8; i++) {
        if (i == r.id) continue;
        if ((r.mask & (1 << i)) == 0) {
            mistrimulti_hide_peer(i);
            r.peer_epoch[i] = "";
            continue;
        }
        var path = r.bridge + "/rx_" + string(i) + ".json";
        if (!file_exists(path)) continue;
        var p = try_read_json_file(path);
        if (!is_struct(p)) { mistrimulti_hide_peer(i); continue; }
        if (p[$ "v"] != 2 || p[$ "id"] != i || !is_string(p[$ "epoch"])) continue;
        if (p[$ "active"] == true) {
            if (!is_string(p[$ "room"]) || !is_real(p[$ "x"]) || !is_real(p[$ "y"]) || !is_real(p[$ "c"]) || !is_real(p[$ "ba"])) continue;
            if (mistrimulti_nan(p.x) || mistrimulti_nan(p.y) || mistrimulti_nan(p.c) || mistrimulti_nan(p.ba)) continue;
            if (p.c < 0 || p.c >= Cardinal.LEN || p.ba < 0 || p.ba >= AnimationName.LEN) continue;
            if (abs(p.x) > 100000 || abs(p.y) > 100000) continue;
        }
        var old = r.peers[i];
        if (r.peer_epoch[i] != p.epoch) {
            mistrimulti_hide_peer(i);
            r.peer_epoch[i] = p.epoch;
            old = undefined;
        }
        // This game's own fields (the instance shown for the player, the look its validated events gave), never the sender's: a
        // frame that brought its own "ghost" (an instance id anyone can guess) would have this game move or destroy that instance
        // (or every instance of an object), and its own "look" would skip mistrimulti_valid_look.
        p.ghost = is_struct(old) ? old[$ "ghost"] : undefined;
        p.look = is_struct(old) ? old[$ "look"] : undefined;
        var remember = !is_struct(old) || old[$ "name"] != p[$ "name"] || old[$ "uid"] != p[$ "uid"];
        r.peers[i] = p;
        // Delivers this peer's new events, in order, to the registered handlers.
        mistrimulti_events_receive(i, p);
        if (remember) mistrimulti_remember_peer(i);
        if (p[$ "active"] == true && mistrimulti_local_active()) mistrimulti_update_peer(i); else mistrimulti_hide_peer(i);
    }
}

function mistrimulti_look_event(player, look, ctx) {
    var r = __mistrimulti_runtime();
    var peer = r.peers[player];
    if (!is_struct(peer) || !mistrimulti_valid_look(look)) return true;
    peer.look = look;
    var ghost = peer[$ "ghost"];
    if (ghost != undefined && instance_exists(ghost)) mistrimulti_apply_peer_look(ghost, look);
    mistrimulti_remember_peer(player);
    return true;
}

// A game that just joined missed earlier appearance events: send ours again (within a second).
function mistrimulti_look_peer(slot, joined, stream) {
    if (joined) __mistrimulti_runtime().look_signature = "";
}

function mistrimulti_update_look() {
    var r = __mistrimulti_runtime();
    var look = ARI.animation_assets().serialize();
    var signature = json_stringify(look);
    if (signature != r.look_signature || r.mask != r.last_mask) {
        if (mistrimulti_event_emit("look", look)) r.look_signature = signature;
    }
}

function mistrimulti_save_guard(ctx) {
    var r = __mistrimulti_runtime();
    // A guest never saves (its character lives on the host) and nobody saves into the solo folder: MistriMultiGuestSave.gml.
    if (mistrimulti_guestsave_blocks(ctx)) return false;
    if (r.enabled && r.mode == "host") {
        mistrimulti_drops_before_save();
        mistrimulti_player_checkpoint();
        mistrimulti_player_checkpoint();
        mistrimulti_progress_flush_request();
    }
    return undefined;
}

function mistrimulti_new_day(ctx) {
    var r = __mistrimulti_runtime();
    if (r.enabled && r.mode == "host") {
        r.snapshot_pending = true;
        // The host saves at the end of the day: have every guest send its latest state first.
        mistrimulti_progress_flush_request();
    }
}

function mistrimulti_room_changed(ctx) {
    var r = __mistrimulti_runtime();
    r.watches = [];
    if (r.enabled && r.mode == "host") r.snapshot_pending = true;
}

function mistrimulti_show_status() {
    var r = __mistrimulti_runtime();
    if (!r.enabled) {
        // No multiplayer session yet: say what the badge says and why (the same words are in the log).
        var n = __mistrimulti_netstatus();
        mistrimulti_netstatus_refresh();
        var shown = mistrimulti_status_text().text;
        var reason = n.why != "" ? n.why : __mistrimulti_menu().why;
        create_notification(ANCHOR.wrap_for_local(shown + (reason != "" ? " (" + reason + ")" : "") + mistrimulti_update_note()));
        return;
    }
    var count = 0;
    for (var i = 0; i < 8; i++) if ((r.mask & (1 << i)) != 0) count++;
    var text = "MistriaMulti: " + r.mode + " | " + string(count) + " connected";
    if (r.warning != "") text += " | " + r.warning;
    if (r.player_error != "") text += " | " + r.player_error;
    if (r.mode == "join" && r.player_revision > r.player_saved_revision) text += " | Saving player progress";
    var trust = mistrimulti_trust_status_text();
    if (trust != "") text += " | " + trust;
    var build = mistrimulti_build_status_text();
    if (build != "") text += " | " + build;
    text += mistrimulti_update_note();
    create_notification(ANCHOR.wrap_for_local(text));
}

function mistrimulti_debug_tile(x, y) {
    var farm = GRIDS[LocationId.Farm];
    var tile = mistrimulti_terrain_tile(farm, x, y);
    return { tile: tile, occupied: farm.node_object_id[farm.node_index_for_cell(x, y)] != undefined };
}

function mistrimulti_debug_inspect() {
    var r = __mistrimulti_runtime();
    var ghosts = [];
    for (var i = 0; i < 8; i++) {
        var p = r.peers[i];
        if (!is_struct(p)) continue;
        var ghost = p[$ "ghost"];
        if (ghost != undefined && instance_exists(ghost)) {
            array_push(ghosts, { id: i, x: ghost.x, y: ghost.y, c: ghost.par.cardinal,
                ba: ghost.par.base_animation(), draws: ghost.draw_count,
                opacity: ghost.par.alpha, opacity_min: ghost.opacity_min,
                opacity_max: ghost.opacity_max, look: ghost.applied_look });
        }
    }
    var farm = GRIDS[LocationId.Farm];
    return { ghosts: ghosts, room: mistrimulti_room_key(), events: mistrimulti_events_debug(), dims: farm.dims,
        dirt: GroundKind.Dirt, soil: GroundKind.Soil,
        farm_id: LocationId.Farm, terrain_ground: TerrainKind.Ground,
        object_kind: string(global.__mistrimulti_peer_object) };
}

// The game's mod runtime calls a function given to mmapi_register as a one-off installer, not every frame (in the real
// game mistrimulti_tick never ran that way, on the title screen or in a world). ui.draw_gui does fire every frame, on the
// title screen and in a world, so it drives the whole mod: menu, startup, character and every sync feature.
function mistrimulti_installer() {
    var r = __mistrimulti_runtime();
    if (r[$ "installer_seen"] != undefined) return;
    r.installer_seen = true;
    try { mmapi_log_info("mistrimulti", "Installer called (the mod runs from the draw hook)."); mmapi_log_flush("mistrimulti"); } catch (e) {}
}

// The draw hook fires once per drawn frame, and the game draws as fast as it can (300+ FPS seen), while every timing in
// the mod counts 60 ticks a second. So the tick runs on a 60 Hz clock: at most two catch-up ticks per drawn frame, and
// a long stall (loading, a slow frame) is skipped instead of replayed.
#macro MISTRIMULTI_TICK_US 16667
function mistrimulti_draw_gui(resize) {
    var r = __mistrimulti_runtime();
    var now = get_timer();
    if (r[$ "next_tick_at"] == undefined || now - r.next_tick_at > 250000) r.next_tick_at = now;
    var runs = 0;
    while (now >= r.next_tick_at && runs < 2) {
        r.next_tick_at += MISTRIMULTI_TICK_US;
        runs++;
        try { mistrimulti_tick(); }
        catch (e) { mmapi_warn_rate_limited("mistrimulti_tick", "mistrimulti", "Mod tick failed: " + string(e)); }
    }
    mistrimulti_draw_status(resize);
}

function mistrimulti_register() {
    var r = __mistrimulti_runtime();
    if (r.registered) return;
    r.registered = true;
    mistrimulti_data_dir();
    mmapi_register(mistrimulti_installer);
    mmapi_filter("tool.targets", mistrimulti_tool_targets);
    mistrimulti_farm_register_hooks();
    mmapi_guard("game.save_guard", mistrimulti_save_guard);
    mmapi_on("game.new_day", mistrimulti_new_day);
    mmapi_on("game.new_day", mistrimulti_drops_new_day);
    mmapi_on("game.new_day", mistrimulti_story_new_day);
    mmapi_override("object.interact", mistrimulti_containers_interact);
    mmapi_on("dungeon.treasure_chest", mistrimulti_drops_treasure);
    mmapi_on("resource.node_picked", mistrimulti_drops_rock);
    mmapi_on("game.room_changed", mistrimulti_room_changed);
    mmapi_on("save.game_saving", mistrimulti_progress_game_saving);
    mmapi_on("save.game_loaded", mistrimulti_progress_game_loaded);
    mmapi_on("save.game_loaded", mistrimulti_drops_game_loaded);
    mmapi_on("save.game_saving", mistrimulti_wallet_game_saving);
    mmapi_on("save.game_loaded", mistrimulti_wallet_game_loaded);
    mmapi_filter("player.gold_delta", mistrimulti_wallet_gold_delta);
    mmapi_on("save.game_saving", mistrimulti_renown_game_saving);
    mmapi_on("save.game_loaded", mistrimulti_renown_game_loaded);
    mmapi_filter("player.renown_delta", mistrimulti_renown_delta);
    mmapi_filter("npc.heart_points", mistrimulti_hearts_filter);
    mmapi_guard("dialogue.romance_prompt_guard", mistrimulti_romance_prompt_guard);
    mmapi_on("game.title_entered", mistrimulti_title_entered);
    mmapi_on("ui.menu_opened", mistrimulti_menu_opened);
    mmapi_on("ui.menu_opened", mistrimulti_map_opened);
    mmapi_on("ui.draw_gui", mistrimulti_draw_gui);
    mmapi_filter("local.missing", mistrimulti_local_missing);
    mistrimulti_clock_register_hooks();
    mistrimulti_guestsave_register_hooks();
    mmapi_hotkey_register(mmapi_hotkey_vk_from_name("F8"), mistrimulti_show_status);
    mmapi_hotkey_register(mmapi_hotkey_vk_from_name("F9"), mistrimulti_drops_give_hotkey);
    // Host: approve / refuse a player identity that needs approval. Guest: accept a changed host identity.
    mmapi_hotkey_register(mmapi_hotkey_vk_from_name("F7"), mistrimulti_trust_hotkey_approve);
    mmapi_hotkey_register_binding(mmapi_hotkey_binding_from_name("SHIFT+F7"), mistrimulti_trust_hotkey_refuse);
    // Developer command, host only (docs/DEVTOOLS.md): unlock the mines.
    var unlock_binding = mmapi_hotkey_binding_from_name("CONTROL+F6");
    if (unlock_binding != undefined) mmapi_hotkey_register_binding(unlock_binding, mistrimulti_devtools_hotkey_unlock_mines);
    // Host: who may place, move and pick up furniture and buildings (docs/SYNC-FURNITURE.md).
    var build_binding = mmapi_hotkey_binding_from_name("SHIFT+F6");
    if (build_binding != undefined) mmapi_hotkey_register_binding(build_binding, mistrimulti_build_hotkey);
    mistrimulti_ranch_register_hooks();
    mmapi_guard("input.take_press", mistrimulti_fishtrap_take_press);
    mistrimulti_museum_register_hooks();
    mistrimulti_dungeon_register_hooks();
    mistrimulti_seals_register_hooks();
    mistrimulti_requests_register_hooks();
}

mmapi_mod_declare("mistrimulti", "0.4.18");
mistrimulti_register();
