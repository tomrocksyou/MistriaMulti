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
    // A new world session: nothing queued for the previous one may be delivered to it.
    mistrimulti_events_reset();
    r.character_owner = undefined;
    r.character_pending = true;
    r.character_phase = "";
    r.character_ask = undefined;
    r.character_chars = [];
}

// Event kinds. Handshakes are small targeted events; whole player records travel as blobs, so a
// partial upload can never replace the last saved record.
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
            // Restore the loaded save's committed records and rebuild the romance registry before anyone is admitted.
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
            // Paused, not forgotten: the host session stays remembered, so a brief drop of the same session resumes below.
            r.player_ready = false;
            r.player_resume = true;
            r.player_error = "Waiting for the hosted world.";
            return;
        }
        if (r[$ "world_mismatch"] == true) { r.player_ready = false; r.player_error = "The host plays another world."; return; }   // MistriMultiMenu.gml
        var expected = string_replace_all(host[$ "uid"] ?? "", ":", "_") + "_";
        if (!mistrimulti_valid_uid(host[$ "uid"]) || string_length(host.world) > 80
            || string_copy(host.world, 1, string_length(expected)) != expected) return;
        var suffix = string_delete(host.world, 1, string_length(expected));
        if (suffix == "" || string_digits(suffix) != suffix) return;
        if (r.world_key != host.world || r.player_host_epoch != host.epoch) {
            // A new host session of the same world starts over, but a guest whose character is already in this world continues
            // it (also after the host was lost for a moment): the question of New Game was answered and is never asked again mid-play.
            var settled = (r.world_key == host.world && r.character_phase == "done") || r.player_signature != "";
            mistrimulti_player_reset_session();
            r.world_key = host.world;
            r.player_host_epoch = host.epoch;
            if (settled) r.character_entry = "load";
        } else if (r[$ "player_resume"] == true && !mistrimulti_player_resume()) return;
        // Never hand a character to a host whose identity changed since this guest last joined it (F7 accepts).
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
    if (!r.player_ready || r.character_pending || MIST.is_running()) return;
    if (get_timer() - r.player_last_checkpoint >= 5000000 && mistrimulti_event_blobs_pending() == 0) {
        r.player_last_checkpoint = get_timer();
        mistrimulti_player_checkpoint();
    }
}

// The host dropped events this guest never received: the host had already given up on it (its answers may be among them).
function mistrimulti_player_gap(slot, base, expected) {
    var r = __mistrimulti_runtime();
    if (r.mode == "join" && slot == 0) r.player_resume = true;
}

// Guest: the same host session is back after a drop. Everything of this session is still in place, but what was on its way when
// the connection was cut may be lost, and nobody else sends it again: an upload or its "saved" answer (without it this guest
// would never upload again), or the host's answer to the handshake. False: not finished, called again.
function mistrimulti_player_resume() {
    var r = __mistrimulti_runtime();
    if (r.progress_core_loaded) {
        // As at the first contact: no character goes to a host whose identity changed.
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
        // The same revision with the same content: the host stores it, or only acknowledges it when it already has it.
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

// Guest: the host changed this player's stored record when it applied a move of theirs (a chest move, a drop: the crash safety
// of docs/SYNC-CONTAINERS.md). A checkpoint taken after the move but before the host applied it had the change already, so the
// host now counts it twice, and an unchanged inventory is never sent again: send the record once more, even if it is the same.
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
    // The uid is only a claim: the record belongs to the install the helper verified (MistriMultiTrust.gml).
    var admit = r[$ "trust_admit"];
    if (admit != undefined) {
        var verdict = admit(player, data.uid, peer[$ "name"], data);
        if (!verdict.ok) return mistrimulti_event_emit("profile_error", { peer_epoch: peer.epoch, message: verdict.message }, player);
    }
    for (var i = 1; i < 8; i++) {
        var existing = r.player_sessions[i];
        // Only while that slot still holds the game the session was made for: a game that vanished (crash, no goodbye frame)
        // leaves its session behind, and once someone else took the slot the player must be able to come back elsewhere.
        var occupant = r.peers[i];
        if (i != player && (r.mask & (1 << i)) != 0 && is_struct(existing) && existing.uid == data.uid
            && is_struct(occupant) && occupant[$ "epoch"] == existing.epoch && occupant[$ "uid"] == existing.uid) {
            return mistrimulti_event_emit("profile_error", { peer_epoch: peer.epoch, message: "This player identity is already connected." }, player);
        }
    }
    var session = r.player_sessions[player];
    // Answered already. After a drop the guest may ask again (the answer was lost): it gets the same answer, as far as it had come.
    // It asks again by itself (again: true), or because the host sent profile_resync after the host had dropped it.
    var prior = is_struct(session) && session.epoch == peer.epoch && session.uid == data.uid ? session : undefined;
    if (prior != undefined && data[$ "again"] != true && session[$ "dropped"] == undefined) return true;
    var saved = mistrimulti_player_load(data.uid);
    if (saved == undefined && (file_exists(mistrimulti_player_path(data.uid)) || file_exists(mistrimulti_player_path(data.uid) + ".bak"))) {
        return mistrimulti_event_emit("profile_error", { peer_epoch: peer.epoch, message: "The host player record needs recovery." }, player);
    }
    // "New Game > Multiplayer > Join" means a new character. The record of this identity in this world is not replaced
    // silently: the guest is asked first, and nothing on the host changes before it answers (mistrimulti_player_choice).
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

// profile_choice (guest -> host): the guest with a record in this world, joining through New Game, keeps it or starts over.
function mistrimulti_player_choice(player, data) {
    var r = __mistrimulti_runtime();
    var peer = r.peers[player];
    if (r.mode != "host" || !r.player_ready || player == 0 || !is_struct(peer)) return true;
    var session = r.player_sessions[player];
    if (data[$ "world"] != r.world_key || data[$ "uid"] != peer[$ "uid"] || !is_real(data[$ "keep"]) || data.keep < 0 || data.keep > 2) return true;
    if (!is_struct(session) || session.epoch != peer[$ "epoch"] || session.uid != data.uid || session.asking != true) return true;
    // As for an upload: the uid and epoch are only claims (every frame shows them), the slot may have changed hands since the
    // question was asked. The install the identity is bound to is the one that was asked, so its own answer always passes.
    var bound = r[$ "trust_bound"];
    if (bound != undefined && !bound(player, data.uid)) return true;
    var saved = mistrimulti_player_load(data.uid);
    if (data.keep == 2) {
        // An earlier character of this world becomes the current one (once: a send that is retried must not swap back).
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
        // The record was readable when the guest was asked. One that cannot be read now is never "start over".
        if (saved == undefined) return mistrimulti_event_emit("profile_error", { peer_epoch: peer.epoch, message: "The host player record needs recovery." }, player);
        if (!mistrimulti_player_send("profile_record", player, peer.epoch, saved.revision, saved.data)) return false;
    } else {
        // Start over. The old records stay where they are (the new ones replace them with the first upload and the old
        // ones then stay as .bak) and are copied aside as well: a crash in the editor loses nothing.
        mistrimulti_player_keep_replaced(data.uid);
        if (!mistrimulti_event_emit("profile_start", { peer_epoch: peer.epoch, uid: data.uid, world: r.world_key }, player)) return false;
        session.revision = 0;
        session.replaced = true;
    }
    session.asking = false;
    return true;
}

// The old character goes into the history of this identity in this world (MistriMultiCharPicker.gml); the current records stay.
function mistrimulti_player_keep_replaced(uid) {
    mistrimulti_history_demote(uid);
}

// Host: while a guest was not a participant, the answers queued for it were retired. When the same guest session is back,
// it is told to ask again for whatever it still misses.
function mistrimulti_player_peer(slot, joined, stream) {
    var r = __mistrimulti_runtime();
    if (r.mode != "host") return;
    var session = r.player_sessions[slot];
    if (!is_struct(session)) return;
    if (!joined) {
        session.dropped = stream;
        var progress = r.progress_sessions[slot];   // its progress request is answered again as well
        if (is_struct(progress)) progress.dropped = true;
    }
    // Only the same game session coming back; a guest that re-entered its world is a new stream and asks by itself.
    else if (session[$ "dropped"] == stream && r.peers[slot][$ "epoch"] == session.epoch) {
        mistrimulti_event_emit("profile_resync", { peer_epoch: session.epoch }, slot);
    } else session.dropped = undefined;
}

// Guest: the host had dropped this game; an answer of the record handshake may be gone.
function mistrimulti_player_resync() {
    var r = __mistrimulti_runtime();
    if (r.player_request == "" && r.player_signature == "") return true;   // nothing asked yet
    if (!mistrimulti_progress_resync()) return false;
    if (r.player_signature != "" || (r[$ "character_phase"] == "edit" && r[$ "progress_core_loaded"] == true)) {
        // The character is here. Losing the host switched player_ready off; an upload may still wait for its answer.
        if (r[$ "progress_core_loaded"] == true && r[$ "progress_loaded"] == true) r.player_ready = true;
        if (r.player_revision == r.player_saved_revision) return true;
        return mistrimulti_player_send("profile_update", 0, r.epoch, r.player_revision, json_parse(r.player_signature));
    }
    if (r[$ "character_phase"] == "ask") return true;
    // The answer to the choice (the chosen record, or the start of a new character) may be what was lost: ask from the start.
    if (r[$ "character_phase"] == "keep" || r[$ "character_phase"] == "edit") {
        r.character_phase = "";
        r.character_ask = undefined;
    }
    return mistrimulti_event_emit("profile_request", { world: r.world_key, uid: r.uid,
        intent: r[$ "character_entry"] ?? "load" }, 0);
}

// Guest: a refusal of the host, on screen once per session and text (the F8 status line keeps showing it).
function mistrimulti_player_tell(text) {
    var r = __mistrimulti_runtime();
    if (r[$ "player_told"] == text) return;
    r.player_told = text;
    mmapi_log_warn("mistrimulti", "The host refused the character: " + text);
    try { create_notification(ANCHOR.wrap_for_local("Multiplayer: " + text)); } catch (e) { }
}

// profile_request (guest -> host) and the host's answers (targeted at one guest by the event layer).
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
            if (r.progress_core_loaded) return true;    // the second answer to a question asked twice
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
            // Refused: no character, nobody sees this player. Say why on screen (an "already connected" is retried first,
            // MistriMultiGuestSave.gml tells it if that does not help).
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

// A complete record (the event layer delivers blobs whole or not at all). Returning false retries later.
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
        // An upload is stored only while the slot still belongs to the install this record is bound to.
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
            // The romance registry learns the record (romance is per player: nothing is taken away, `taken` stays empty).
            var taken = mistrimulti_romance_arbitrate(uid, profile);
            if (!mistrimulti_player_store(uid, revision, profile)) return false;
            session.revision = revision;
            if (array_length(taken) > 0) mistrimulti_event_emit("romance_revoke", { peer_epoch: epoch, npcs: taken }, player);
            return mistrimulti_event_emit("profile_saved", { peer_epoch: epoch, world: r.world_key, revision: session.revision }, player);
        }
        if (MIST.is_running() || ARI == undefined) return false;
        // A guest who chose a new character (or has none here) is in the editor: a record must not replace it.
        if (r[$ "character_phase"] == "edit") {
            mmapi_log_warn("mistrimulti", "A saved character arrived while the new character is being made; it is ignored.");
            return true;
        }
        if (r.progress_core_loaded) return true;    // the second answer to a question asked twice: never go back to it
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
