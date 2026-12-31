// Player records

function mistrimulti_player_reset_session() {
    var r = __mistrimulti_runtime();
    r.player_ready = false;
    r.player_revision = 0;
    r.player_saved_revision = 0;
    r.player_signature = "";
    r.player_last_checkpoint = 0;
    r.player_resend = false;
    r.player_request = "";
    r.player_again = false;
    r.player_resume = false;
    r.player_sessions = array_create(8, undefined);
    r.player_error = "";
    r.player_told = "";
    if (is_struct(r[$ "trust"])) r.trust.host_verified = false;
    mistrimulti_progress_reset_session();
    r.epoch += "_" + string(get_timer());
    mistrimulti_events_reset();
    r.character_owner = undefined;
    r.character_pending = true;
    r.character_phase = "";
    r.character_ask = undefined;
    r.character_chars = [];
}

function mistrimulti_player_register_events() {
    var plain = { on_event: mistrimulti_player_event };
    mistrimulti_event_register("profile_request", plain);
    mistrimulti_event_register("profile_start", plain);
    mistrimulti_event_register("profile_error", plain);
    mistrimulti_event_register("profile_exists", plain);
    mistrimulti_event_register("profile_choice", plain);
    mistrimulti_event_register("profile_saved", plain);
    mistrimulti_event_register("profile_resync", { on_event: mistrimulti_player_event, on_peer: mistrimulti_player_peer });
    mistrimulti_event_register("profile_update", { on_blob: mistrimulti_player_upload, on_gap: mistrimulti_player_gap });
    mistrimulti_event_register("profile_record", { on_blob: mistrimulti_player_download });
}

function mistrimulti_player_data_tick() {
    var r = __mistrimulti_runtime();
    if (ARI == undefined || GRID == undefined || !instance_exists(obj_ari)) return;
    if (r.player_owner != ARI) {
        r.player_owner = ARI;
        mistrimulti_player_reset_session();
        r.world_key = "";
        r.world_path = "";
        if (r.mode == "host") {
            r.world_key = string_replace_all(r.uid, ":", "_") + "_" + string(Game.unique_identifier);
            r.world_path = mistrimulti_data_dir() + "/worlds/" + r.world_key;
            directory_create(mistrimulti_data_dir() + "/worlds");
            directory_create(r.world_path);
            directory_create(r.world_path + "/players");
            save_text_file(r.world_path + "/world.json", json_stringify({ v: 1,
                world: r.world_key, game_id: Game.unique_identifier, host: r.uid }));
            r.world_opts = mistrimulti_world_options_load(r.world_path);
            mistrimulti_progress_host_session();
            r.player_ready = true;
            r.character_pending = false;
            r.roster = {};
            r.roster_dirty = false;
        }
    }
    if (r.mode == "join") {
        var host = r.peers[0];
        if ((r.mask & 1) == 0 || !is_struct(host) || !is_string(host[$ "world"]) || host.world == "") {
            r.player_ready = false;
            r.player_resume = true;
            r.player_error = "Waiting for the hosted world.";
            return;
        }
        if (r[$ "world_mismatch"] == true) { r.player_ready = false; r.player_error = "The host plays another world."; return; }
        var expected = string_replace_all(host[$ "uid"] ?? "", ":", "_") + "_";
        if (!mistrimulti_valid_uid(host[$ "uid"]) || string_length(host.world) > 80
            || string_copy(host.world, 1, string_length(expected)) != expected) return;
        var suffix = string_delete(host.world, 1, string_length(expected));
        if (suffix == "" || string_digits(suffix) != suffix) return;
        if (r.world_key != host.world || r.player_host_epoch != host.epoch) {
            var settled = (r.world_key == host.world && r.character_phase == "done") || r.player_signature != "";
            mistrimulti_player_reset_session();
            r.world_key = host.world;
            r.player_host_epoch = host.epoch;
            if (settled) r.character_entry = "load";
        } else if (r[$ "player_resume"] == true && !mistrimulti_player_resume()) return;
        var verify = r[$ "trust_host_ok"];
        if (verify != undefined && r.player_request == "" && r.ticks mod 15 == 0) r.trust.host_verified = verify();
        if (verify != undefined && r.player_request == "" && !r.trust.host_verified) {
            r.player_error = r.trust.warning != "" ? r.trust.warning : "Waiting for the host to prove its identity.";
        } else if (r.player_request == "" && mistrimulti_event_can_emit(1)) {
            if (mistrimulti_event_emit("profile_request", { world: r.world_key, uid: r.uid,
                intent: r[$ "character_entry"] ?? "load", again: r[$ "player_again"] == true }, 0)) r.player_request = r.epoch;
            r.player_error = "Loading player progress from the host.";
        }
    }
    mistrimulti_progress_tick();
    if (r.ticks mod 3 != 0) return;
    if (r.mode == "host") mistrimulti_player_unsaved_tick();
    if (!r.player_ready || r.character_pending || MIST.is_running()) return;
    if (get_timer() - r.player_last_checkpoint >= 5000000 && mistrimulti_event_blobs_pending() == 0
        && (r.mode == "host" || r.player_revision == r.player_saved_revision)) {
        r.player_last_checkpoint = get_timer();
        mistrimulti_player_checkpoint();
    }
}

// The disk was full: the record is written later, the friend's other events go on
function mistrimulti_player_unsaved_tick() {
    var r = __mistrimulti_runtime();
    for (var i = 1; i < 8; i++) {
        var session = r.player_sessions[i];
        if (!is_struct(session) || !is_struct(r.peers[i])) continue;
        var kept = session[$ "unsaved"];
        if (is_struct(kept) && get_timer() >= kept.at) mistrimulti_player_upload(i, kept.text, kept.meta);
        kept = is_struct(r.progress_sessions[i]) ? r.progress_sessions[i][$ "unsaved"] : undefined;
        if (is_struct(kept) && get_timer() >= kept.at) mistrimulti_progress_upload(i, kept.text, kept.meta);
    }
}

function mistrimulti_player_gap(slot, base, expected) {
    var r = __mistrimulti_runtime();
    if (r.mode == "join" && slot == 0) r.player_resume = true;
}

function mistrimulti_player_resume() {
    var r = __mistrimulti_runtime();
    if (r.progress_core_loaded) {
        var verify = r[$ "trust_host_ok"];
        if (verify != undefined) {
            if (r.ticks mod 15 != 0) return false;
            r.trust.host_verified = verify();
            if (!r.trust.host_verified) {
                r.player_ready = false;
                r.player_error = r.trust.warning != "" ? r.trust.warning : "Waiting for the host to prove its identity.";
                return false;
            }
        }
        if (r.player_revision != r.player_saved_revision && !mistrimulti_event_send_blob("profile_update", r.player_signature, 0,
            { world: r.world_key, uid: r.uid, peer_epoch: r.epoch, revision: r.player_revision })) return false;
        if (!mistrimulti_progress_resume()) return false;
        if (!r.player_ready && r.progress_loaded) {
            r.player_ready = true;
            r.player_error = "";
        }
    } else if (r.player_request != "") {
        r.player_request = "";
        r.player_again = true;
    }
    r.player_resume = false;
    return true;
}

function mistrimulti_player_checkpoint() {
    var r = __mistrimulti_runtime();
    if (!r.player_ready || ARI == undefined || r.character_pending || mistrimulti_player_items_unsettled()) return false;
    var data = mistrimulti_player_capture();
    var signature = json_stringify(data);
    if (string_byte_length(signature) > 131072) {
        r.player_error = "Player progress exceeds the current save limit.";
        return false;
    }
    if (signature == r.player_signature && r[$ "player_resend"] != true) return true;
    if (r.mode == "host") {
        if (!mistrimulti_player_store(r.uid, r.player_revision + 1, data)) return false;
        r.player_revision++;
        r.player_saved_revision = r.player_revision;
    } else {
        if (r.player_revision != r.player_saved_revision) return false;
        if (!mistrimulti_player_send("profile_update", 0, r.epoch, r.player_revision + 1, data)) return false;
        r.player_revision++;
    }
    r.player_signature = signature;
    r.player_resend = false;
    if (r.mode == "join") mistrimulti_charcache_remember();
    return true;
}

function mistrimulti_player_record_edited() {
    var r = __mistrimulti_runtime();
    if (r.mode != "join") return;
    r.player_resend = true;
    r.player_last_checkpoint = 0;
}

function mistrimulti_player_send(kind, target, peer_epoch, revision, data) {
    var r = __mistrimulti_runtime();
    var text = json_stringify(data);
    if (string_byte_length(text) > 131072) return false;
    return mistrimulti_event_send_blob(kind, text, target,
        { world: r.world_key, uid: data.uid, peer_epoch: peer_epoch, revision: revision });
}

function mistrimulti_player_request(player, data) {
    var r = __mistrimulti_runtime();
    var peer = r.peers[player];
    if (r.mode != "host" || !r.player_ready || player == 0) return true;
    if (data[$ "world"] != r.world_key || data[$ "uid"] != peer[$ "uid"] || !mistrimulti_valid_uid(data.uid)) return true;
    if (data.uid == r.uid) return mistrimulti_event_emit("profile_error",
        { peer_epoch: peer.epoch, message: "The host is already using this player identity." }, player);
    var admit = r[$ "trust_admit"];
    if (admit != undefined) {
        var verdict = admit(player, data.uid, peer[$ "name"], data);
        if (!verdict.ok) return mistrimulti_event_emit("profile_error", { peer_epoch: peer.epoch, message: verdict.message }, player);
    }
    for (var i = 1; i < 8; i++) {
        var existing = r.player_sessions[i];
        var occupant = r.peers[i];
        if (i != player && (r.mask & (1 << i)) != 0 && is_struct(existing) && existing.uid == data.uid
            && is_struct(occupant) && occupant[$ "epoch"] == existing.epoch && occupant[$ "uid"] == existing.uid) {
            return mistrimulti_event_emit("profile_error", { peer_epoch: peer.epoch, message: "This player identity is already connected." }, player);
        }
    }
    var session = r.player_sessions[player];
    var prior = is_struct(session) && session.epoch == peer.epoch && session.uid == data.uid ? session : undefined;
    if (prior != undefined && data[$ "again"] != true && session[$ "dropped"] == undefined) return true;
    var saved = mistrimulti_player_load(data.uid);
    if (saved == undefined && (file_exists(mistrimulti_player_path(data.uid)) || file_exists(mistrimulti_player_path(data.uid) + ".bak"))) {
        return mistrimulti_event_emit("profile_error", { peer_epoch: peer.epoch, message: "The host player record needs recovery." }, player);
    }
    var asking = saved != undefined && data[$ "intent"] == "new";
    var fresh = saved == undefined;
    if (prior != undefined) {
        asking = saved != undefined && prior.asking;
        fresh = saved == undefined || (prior.replaced && prior.revision == 0);
    }
    var success = fresh
        ? mistrimulti_event_emit("profile_start", { peer_epoch: peer.epoch, uid: data.uid, world: r.world_key }, player)
        : (asking ? mistrimulti_event_emit("profile_exists", { peer_epoch: peer.epoch, uid: data.uid, world: r.world_key,
                chars: mistrimulti_history_summary(data.uid, saved) }, player)
            : mistrimulti_player_send("profile_record", player, peer.epoch, saved.revision, saved.data));
    if (success) r.player_sessions[player] = { uid: data.uid, epoch: peer.epoch,
        revision: fresh ? 0 : saved.revision, asking: asking,
        replaced: prior != undefined && prior.replaced, swapped: prior != undefined && prior.swapped };
    return success;
}

function mistrimulti_player_choice(player, data) {
    var r = __mistrimulti_runtime();
    var peer = r.peers[player];
    if (r.mode != "host" || !r.player_ready || player == 0 || !is_struct(peer)) return true;
    var session = r.player_sessions[player];
    if (data[$ "world"] != r.world_key || data[$ "uid"] != peer[$ "uid"] || !is_real(data[$ "keep"]) || data.keep < 0 || data.keep > 2) return true;
    if (!is_struct(session) || session.epoch != peer[$ "epoch"] || session.uid != data.uid || session.asking != true) return true;
    var bound = r[$ "trust_bound"];
    if (bound != undefined && !bound(player, data.uid)) return true;
    var saved = mistrimulti_player_load(data.uid);
    if (data.keep == 2) {
        var slot = data[$ "gen"];
        if (!session.swapped) {
            if (!is_real(slot) || slot != floor(slot) || slot < 1 || slot > mistrimulti_history_limit() || !mistrimulti_history_swap(data.uid, slot)) {
                return mistrimulti_event_emit("profile_error", { peer_epoch: peer.epoch, message: "That character could not be loaded." }, player);
            }
            session.swapped = true;
        }
        saved = mistrimulti_player_load(data.uid);
        if (saved == undefined) return mistrimulti_event_emit("profile_error", { peer_epoch: peer.epoch, message: "The host player record needs recovery." }, player);
        session.revision = saved.revision;
        if (!mistrimulti_player_send("profile_record", player, peer.epoch, saved.revision, saved.data)) return false;
    } else if (data.keep == 1) {
        if (saved == undefined) return mistrimulti_event_emit("profile_error", { peer_epoch: peer.epoch, message: "The host player record needs recovery." }, player);
        if (!mistrimulti_player_send("profile_record", player, peer.epoch, saved.revision, saved.data)) return false;
    } else {
        if (!mistrimulti_player_keep_replaced(data.uid)) {
            return mistrimulti_event_emit("profile_error", { peer_epoch: peer.epoch, message: "The host could not keep your old character, so no new one was made. The host's disk may be full." }, player);
        }
        if (!mistrimulti_event_emit("profile_start", { peer_epoch: peer.epoch, uid: data.uid, world: r.world_key }, player)) return false;
        session.revision = 0;
        session.replaced = true;
    }
    session.asking = false;
    return true;
}

function mistrimulti_player_keep_replaced(uid) {
    return mistrimulti_history_demote(uid);
}

function mistrimulti_player_peer(slot, joined, stream) {
    var r = __mistrimulti_runtime();
    if (r.mode != "host") return;
    var session = r.player_sessions[slot];
    if (!is_struct(session)) return;
    if (!joined) {
        session.dropped = stream;
        var progress = r.progress_sessions[slot];
        if (is_struct(progress)) progress.dropped = true;
    }
    else if (session[$ "dropped"] == stream && r.peers[slot][$ "epoch"] == session.epoch) {
        mistrimulti_event_emit("profile_resync", { peer_epoch: session.epoch }, slot);
    } else session.dropped = undefined;
}

function mistrimulti_player_resync() {
    var r = __mistrimulti_runtime();
    if (r.player_request == "" && r.player_signature == "") return true;
    if (!mistrimulti_progress_resync()) return false;
    if (r.player_signature != "" || (r[$ "character_phase"] == "edit" && r[$ "progress_core_loaded"] == true)) {
        if (r[$ "progress_core_loaded"] == true && r[$ "progress_loaded"] == true) r.player_ready = true;
        if (r.player_revision == r.player_saved_revision) return true;
        return mistrimulti_player_send("profile_update", 0, r.epoch, r.player_revision, json_parse(r.player_signature));
    }
    if (r[$ "character_phase"] == "ask") return true;
    if (r[$ "character_phase"] == "keep" || r[$ "character_phase"] == "edit") {
        r.character_phase = "";
        r.character_ask = undefined;
    }
    return mistrimulti_event_emit("profile_request", { world: r.world_key, uid: r.uid,
        intent: r[$ "character_entry"] ?? "load" }, 0);
}

function mistrimulti_player_tell(text) {
    var r = __mistrimulti_runtime();
    if (r[$ "player_told"] == text) return;
    r.player_told = text;
    mmapi_log_warn("mistrimulti", "The host refused the character: " + text);
    try { create_notification(ANCHOR.wrap_for_local("Multiplayer: " + text)); } catch (e) { }
}

function mistrimulti_player_event(player, data, ctx) {
    var r = __mistrimulti_runtime();
    if (!is_struct(data)) return true;
    try {
        var kind = ctx.kind;
        if (kind == "profile_request") return mistrimulti_player_request(player, data);
        if (kind == "profile_choice") return mistrimulti_player_choice(player, data);
        if (r.mode != "join" || player != 0 || data[$ "peer_epoch"] != r.epoch) return true;
        if (kind == "profile_resync") return mistrimulti_player_resync();
        if (kind == "profile_start" && data[$ "uid"] == r.uid && data[$ "world"] == r.world_key) {
            if (r.progress_core_loaded) return true;
            if (!r.player_ready) mistrimulti_player_fresh();
            r.player_error = "";
            r.character_phase = "edit";
            mmapi_log_warn("mistrimulti", "The host has no character of yours in this world: you create a new one.");
        } else if (kind == "profile_exists" && data[$ "uid"] == r.uid && data[$ "world"] == r.world_key) {
            if (r.character_phase == "") r.character_phase = "ask";
            r.character_chars = mistrimulti_charpicker_clean(data[$ "chars"]);
            r.player_error = "";
        } else if (kind == "profile_error") {
            r.player_error = string(data[$ "message"]);
            mistrimulti_charpicker_failed(r);
            if (r.player_error != "This player identity is already connected.") mistrimulti_player_tell(r.player_error);
        } else if (kind == "profile_saved" && data[$ "world"] == r.world_key && data[$ "revision"] == r.player_revision) {
            r.player_saved_revision = r.player_revision;
            r.player_error = "";
        }
        return true;
    } catch (e) {
        r.player_error = "A player record could not be processed.";
        mmapi_warn_rate_limited("mistrimulti_player_receive", "mistrimulti", r.player_error + " " + string(e));
        return false;
    }
}

function mistrimulti_player_upload(player, text, meta) {
    return mistrimulti_player_receive_record(player, true, text, meta);
}

function mistrimulti_player_download(player, text, meta) {
    return mistrimulti_player_receive_record(player, false, text, meta);
}

function mistrimulti_player_receive_record(player, upload, text, meta) {
    var r = __mistrimulti_runtime();
    try {
        if (upload ? (r.mode != "host" || player == 0) : (r.mode != "join" || player != 0)) return true;
        if (!is_struct(meta)) return true;
        var session = upload ? r.player_sessions[player] : undefined;
        var epoch = upload ? r.peers[player].epoch : r.epoch;
        var uid = upload ? r.peers[player][$ "uid"] : r.uid;
        if (meta[$ "peer_epoch"] != epoch || meta[$ "uid"] != uid || meta[$ "world"] != r.world_key) return true;
        if (upload && (!is_struct(session) || session.epoch != epoch || session.uid != uid)) return true;
        var bound = r[$ "trust_bound"];
        if (upload && bound != undefined && !bound(player, uid)) return true;
        var revision = meta[$ "revision"];
        if (!is_real(revision) || revision < 0 || revision != floor(revision)) return true;
        if (upload && revision == session.revision) return mistrimulti_event_emit("profile_saved",
            { peer_epoch: epoch, world: r.world_key, revision: session.revision }, player);
        if (upload && revision != session.revision + 1) return true;
        var profile;
        try { profile = json_parse(text); }
        catch (e) { return true; }
        if (!mistrimulti_player_valid(profile, uid, r.world_key)) {
            if (upload) return mistrimulti_event_emit("profile_error", { peer_epoch: epoch, message: "The player update was rejected." }, player);
            r.player_error = "The host sent an invalid player record.";
            return true;
        }
        if (upload) {
            var taken = mistrimulti_romance_arbitrate(uid, profile);
            if (!mistrimulti_player_store(uid, revision, profile)) {
                session.unsaved = { text: text, meta: meta, at: get_timer() + 5000000 };
                return true;
            }
            session.unsaved = undefined;
            session.revision = revision;
            if (array_length(taken) > 0) mistrimulti_event_emit("romance_revoke", { peer_epoch: epoch, npcs: taken }, player);
            return mistrimulti_event_emit("profile_saved", { peer_epoch: epoch, world: r.world_key, revision: session.revision }, player);
        }
        if (MIST.is_running() || ARI == undefined) return false;
        if (r[$ "character_phase"] == "edit") {
            mmapi_log_warn("mistrimulti", "A saved character arrived while the new character is being made; it is ignored.");
            return true;
        }
        if (r.progress_core_loaded) return true;
        if (!mistrimulti_player_restore(profile)) return false;
        r.player_revision = revision;
        r.player_saved_revision = revision;
        r.player_signature = json_stringify(mistrimulti_player_capture());
        r.player_error = "";
        mistrimulti_charcache_remember();
        return true;
    } catch (e) {
        r.player_error = "A player record could not be processed.";
        mmapi_warn_rate_limited("mistrimulti_player_receive", "mistrimulti", r.player_error + " " + string(e));
        return false;
    }
}

function mistrimulti_debug_player_data() {
    var r = __mistrimulti_runtime();
    return { world: r.world_key, world_path: r.world_path, mask: r.mask,
        ready: r.player_ready, revision: r.player_revision,
        saved_revision: r.player_saved_revision, error: r.player_error,
        outgoing: mistrimulti_event_blobs_pending(), profile: mistrimulti_player_capture() };
}
