// World options

#macro MISTRIMULTI_HEARTS_MAX_ADD 5000

function mistrimulti_world_options_default() {
    return { v: 1, hearts: "own", build: "all", marriage: "separate" };
}

function mistrimulti_marry_valid(value) {
    return is_string(value) && (value == "separate" || value == "one");
}

function mistrimulti_world_options_clean(o) {
    var out = mistrimulti_world_options_default();
    if (is_struct(o) && (o[$ "hearts"] == "own" || o[$ "hearts"] == "shared")) out.hearts = o.hearts;
    if (is_struct(o) && is_string(o[$ "build"]) && (o.build == "all" || o.build == "host")) out.build = o.build;
    if (is_struct(o) && mistrimulti_marry_valid(o[$ "marriage"])) out.marriage = o.marriage;
    return out;
}

function mistrimulti_world_options_set(name, value) {
    var r = __mistrimulti_runtime();
    if (r.mode != "host" || r.world_path == "") return false;
    var opts = mistrimulti_world_options_clean(r[$ "world_opts"]);
    opts[$ name] = value;
    opts = mistrimulti_world_options_clean(opts);
    r.world_opts = opts;
    save_text_file(r.world_path + "/options.json", json_stringify(opts));
    mmapi_log_info("mistrimulti", "World options: " + json_stringify(opts));
    return true;
}

function mistrimulti_world_options_pending(set = undefined) {
    if (set != undefined) global.__mistrimulti_new_world_options = set;
    return global[$ "__mistrimulti_new_world_options"];
}

function mistrimulti_world_options_load(world_path) {
    var path = world_path + "/options.json";
    var opts;
    if (file_exists(path)) {
        opts = mistrimulti_world_options_clean(try_read_json_file(path));
    } else {
        opts = mistrimulti_world_options_clean(mistrimulti_world_options_pending());
        save_text_file(path, json_stringify(opts));
    }
    global.__mistrimulti_new_world_options = undefined;
    mmapi_log_info("mistrimulti", "World options: " + json_stringify(opts));
    return opts;
}

function mistrimulti_world_options() {
    var r = __mistrimulti_runtime();
    if (r.mode == "host") return is_struct(r[$ "world_opts"]) ? r.world_opts : mistrimulti_world_options_default();
    var host = r.peers[0];
    return mistrimulti_world_options_clean(is_struct(host) ? host[$ "o"] : undefined);
}

function mistrimulti_hearts_shared() {
    return mistrimulti_world_options().hearts == "shared";
}

// Events

function mistrimulti_hearts_register_events() {
    mistrimulti_event_register("hearts", { on_event: mistrimulti_hearts_event, on_peer: mistrimulti_hearts_peer });
    mistrimulti_event_register("heart_add", { on_request: mistrimulti_hearts_request });
}

function __mistrimulti_hearts() {
    var r = __mistrimulti_runtime();
    if (!is_struct(r[$ "hearts"])) r.hearts = { sig: "", dirty: true };
    return r.hearts;
}

function mistrimulti_hearts_filter(value, npc) {
    var r = __mistrimulti_runtime();
    if (!r.enabled || r.mode != "join" || !is_real(value) || value <= 0) return undefined;
    try {
        if (!mistrimulti_hearts_shared()) return undefined;
        var amount = min(value, MISTRIMULTI_HEARTS_MAX_ADD);
        if ((r.mask & 1) == 0 || mistrimulti_event_request("heart_add", { n: npc.id, a: amount }) == undefined) {
            var h = __mistrimulti_hearts();
            if (h[$ "key"] != __mistrimulti_hearts_session()) return undefined;
            if (!is_array(h[$ "owed"])) h.owed = [];
            array_push(h.owed, { k: h.key, n: npc.id, a: amount });
        }
        return 0;
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_hearts", "mistrimulti", "Shared hearts failed: " + string(e));
        return undefined;
    }
}

function mistrimulti_hearts_request(player, data, ctx) {
    var r = __mistrimulti_runtime();
    var peer = mistrimulti_peer_seen(player);
    if (player == r.id || !is_struct(peer) || peer[$ "active"] != true || !mistrimulti_hearts_shared() || !is_struct(data)) return { ok: false };
    var n = data[$ "n"];
    var a = data[$ "a"];
    var s = data[$ "s"];
    if (!is_real(n) || n != floor(n) || n < 0 || n >= NpcId.LEN) return { ok: false };
    var npc = NPCS[n];
    var old = npc.heart_level();
    if (s != undefined) {
        if (!is_real(s) || s != s || s <= 0 || s > 100000000) return { ok: false };
        s = min(s, npc_heart_level_to_points(10));
        if (s <= npc.heart_points) return { ok: true };
        npc.heart_points = s;
    } else {
        if (!is_real(a) || a != a || a <= 0 || a > MISTRIMULTI_HEARTS_MAX_ADD) return { ok: false };
        if (old >= 10) return { ok: true };
        npc.heart_points += a;
    }
    npc.report_hearts();
    __mistrimulti_hearts_gained(n, npc, old);
    __mistrimulti_hearts().dirty = true;
    return { ok: true };
}

function __mistrimulti_hearts_gained(i, npc, old) {
    try {
        if (npc.heart_level() > old) {
            ANCHOR.get_menu(Menu.Dingaling).create_heart_dingaling(i, old);
            refresh_achievements([Requirement.ReachedHeartLevel]);
        }
        T2R.write_most_liked_npc();
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_hearts", "mistrimulti", "Shared hearts failed: " + string(e));
    }
}

function mistrimulti_hearts_peer(slot, joined, stream) {
    if (joined) __mistrimulti_hearts().dirty = true;
}

function mistrimulti_hearts_event(player, data, ctx) {
    var r = __mistrimulti_runtime();
    if (player != 0 || r.mode != "join" || !is_struct(data) || !mistrimulti_hearts_shared()) return true;
    var p = data[$ "p"];
    if (!is_array(p) || array_length(p) != NpcId.LEN) return true;
    for (var i = 0; i < NpcId.LEN; i++) if (!is_real(p[i]) || p[i] < 0 || p[i] > 100000000) return true;
    __mistrimulti_hearts_send_raises();
    var h = __mistrimulti_hearts();
    h.base = p;
    h.key = __mistrimulti_hearts_session();
    for (var i = 0; i < NpcId.LEN; i++) {
        var npc = NPCS[i];
        if (npc.heart_points == p[i]) continue;
        var old = npc.heart_level();
        npc.heart_points = p[i];
        npc.report_hearts();
        __mistrimulti_hearts_gained(i, npc, old);
    }
    return true;
}

function __mistrimulti_hearts_session() {
    var ev = __mistrimulti_runtime().ev;
    return ev.stream + "|" + ev.host_stream;
}

function __mistrimulti_hearts_send_raises() {
    var h = __mistrimulti_hearts();
    if (h[$ "key"] != __mistrimulti_hearts_session()) return;
    while (is_array(h[$ "owed"]) && array_length(h.owed) > 0) {
        var o = h.owed[0];
        if (o.k == h.key && mistrimulti_event_request("heart_add", { n: o.n, a: o.a }) == undefined) break;
        array_delete(h.owed, 0, 1);
    }
    for (var i = 0; i < NpcId.LEN; i++) {
        var points = NPCS[i].heart_points;
        if (points <= h.base[i]) continue;
        if (mistrimulti_event_request("heart_add", { n: i, s: points }) != undefined) h.base[i] = points;
    }
}

function mistrimulti_hearts_tick() {
    var r = __mistrimulti_runtime();
    if (r.mask == 0 || !mistrimulti_hearts_shared()) return;
    try {
        if (r.mode != "host") {
            if ((r.mask & 1) != 0) __mistrimulti_hearts_send_raises();
            return;
        }
        var h = __mistrimulti_hearts();
        var p = array_create(NpcId.LEN, 0);
        for (var i = 0; i < NpcId.LEN; i++) p[i] = NPCS[i].heart_points;
        var sig = json_stringify(p);
        if (sig == h.sig && !h.dirty) return;
        if (mistrimulti_event_emit("hearts", { p: p })) { h.sig = sig; h.dirty = false; }
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_hearts", "mistrimulti", "Shared hearts failed: " + string(e));
    }
}
