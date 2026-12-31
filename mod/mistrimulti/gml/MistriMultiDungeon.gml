// Mines

#macro MISTRIMULTI_DG_ERRORS 40
#macro MISTRIMULTI_DG_SLICE 50
#macro MISTRIMULTI_DG_NODES 800
#macro MISTRIMULTI_DG_MONSTERS 200
#macro MISTRIMULTI_DG_RETRY 30
#macro MISTRIMULTI_DG_SNAP_WAIT 1200
#macro MISTRIMULTI_DG_FOUNDING 600
#macro MISTRIMULTI_DG_EMPTY 300
#macro MISTRIMULTI_DG_OFFLINE 100
#macro MISTRIMULTI_DG_SCAN 10
#macro MISTRIMULTI_DG_BACKLOG 24
#macro MISTRIMULTI_DG_DAMAGE 5000
#macro MISTRIMULTI_DG_PENDING 300
#macro MISTRIMULTI_DG_PRESS 20
#macro MISTRIMULTI_DG_HOLD 300
#macro MISTRIMULTI_DG_STREAM 40
#macro MISTRIMULTI_DG_STREAM_TICKS 6
#macro MISTRIMULTI_DG_SILENT 240
#macro MISTRIMULTI_DG_STALE 120
#macro MISTRIMULTI_DG_SNAP_DIST 96
#macro MISTRIMULTI_DG_SHOTS 16
#macro MISTRIMULTI_DG_SHOT_NAMES 8
#macro MISTRIMULTI_DG_GHOSTS 64
#macro MISTRIMULTI_DG_SHOT_STALE 24
#macro MISTRIMULTI_DG_SHOT_ERRORS 3
#macro MISTRIMULTI_DG_ARENA true

// Registration

function mistrimulti_dungeon_register_events() {
    mistrimulti_event_register("dg_act", { on_request: mistrimulti_dg_request, on_result: mistrimulti_dg_result,
        on_reply: mistrimulti_dg_reply });
    mistrimulti_event_register("dg_run", { on_event: mistrimulti_dg_run_event, on_peer: mistrimulti_dg_peer,
        on_gap: mistrimulti_dg_gap });
    mistrimulti_event_register("dg_snap", { on_event: mistrimulti_dg_snap_event });
}

function mistrimulti_dungeon_register_hooks() {
    mmapi_on("game.new_day", mistrimulti_dg_new_day);
    mmapi_on("dungeon.runner_created", mistrimulti_dg_runner_created);
    mmapi_on("dungeon.room_build_begin", mistrimulti_dg_build_begin);
    mmapi_on("dungeon.floor_built", mistrimulti_dg_floor_built);
    mmapi_guard("dungeon.ladder_spawn", mistrimulti_dg_ladder_guard);
    mmapi_filter("combat.damage", mistrimulti_dg_damage);
    mmapi_on("monster.step_end", mistrimulti_dg_monster_step);
    mmapi_filter("tool.targets", mistrimulti_dg_tool_targets);
    mmapi_override("object.interact", mistrimulti_dg_interact);
    mmapi_guard("object.chest_open_guard", mistrimulti_dg_chest_guard);
}

// State

function mistrimulti_dg_state() {
    var r = __mistrimulti_runtime();
    var d = r[$ "dg"];
    var stream = is_struct(r[$ "ev"]) ? r.ev.stream : -1;
    if (!is_struct(d) || d.stream != stream) {
        if (is_struct(d) && is_struct(d[$ "pg"])) {
            try { mistrimulti_dg_shots_clear(d); } catch (e) {}
        }
        d = { stream: stream, errors: 0,
            run: 0, seed: 0, used: false, empty_at: 0, dirty: false, floors: {}, at: array_create(8, undefined), snaps: [],
            my_run: 0, my_seed: 0, f: -1, st: "off", key: "", rid: "", asked: 0, retry: 0, build_at: 0, rejoin: false, held_at: -100000,
            offline: 0, up: undefined, rx: undefined, pend: [], gq: [], lad: undefined, reconciling: false, spawning: false,
            mons: {}, ikeys: {}, hp: {}, want: {}, give: {}, nodes: {}, bypass: 0, swing: {}, swing_at: -100, press: {}, scan_at: 0,
            mnames: undefined, hits: 0, lost: 0,
            sp: -1,
            back: -1, kept: undefined,
            ar: false,
            au: -1, fol: {}, fseq: -1, fau: -1, seen: array_create(8, undefined), out: [], out_at: 0, cnt: 0, cur: 0,
            adds: {}, born: 0, gone: {},
            pout: [], pnames: [], pq: 0, pid: 0, pout_at: 0, pg: {}, pn: 0, pseen: array_create(8, -1), perr: 0 };
        r.dg = d;
    }
    return d;
}

function mistrimulti_dg_ok(d) {
    return d.errors < MISTRIMULTI_DG_ERRORS;
}

function mistrimulti_dg_fail(d, e) {
    d.errors++;
    mmapi_warn_rate_limited("mistrimulti_dungeon", "mistrimulti", "A mines update failed: " + string(e));
}

function mistrimulti_dg_fresh(d) {
    var was = !mistrimulti_dg_ok(d);
    d.errors = 0;
    d.perr = 0;
    return was;
}

function mistrimulti_dg_online(r) {
    return r.enabled && (r.mode == "host" || (r.mask & 1) != 0);
}

function mistrimulti_dg_int(v, lo, hi) {
    return is_real(v) && v == floor(v) && v >= lo && v <= hi;
}

function mistrimulti_dg_cell_key(x, y) {
    return string(x) + "," + string(y);
}

function mistrimulti_dg_floor_key(run, f) {
    return string(run) + ":" + string(f);
}

function mistrimulti_dg_hash(seed, text) {
    return __mistrimulti_ev_hash(MISTRIMULTI_EV_FNV_OFFSET, string(seed) + ":" + text);
}

function mistrimulti_dg_in_dungeon() {
    return ARI != undefined && GRID != undefined && CURRENT_LOCATION_ID == LocationId.Dungeon && DUNGEON_RUNNER != undefined;
}

function mistrimulti_dg_room_suffix() {
    if (CURRENT_LOCATION_ID != LocationId.Dungeon) return "";
    var r = __mistrimulti_runtime();
    var d = r[$ "dg"];
    if (is_struct(d) && d.f >= 0 && d.my_run != 0) return ":r" + string(d.my_run) + "f" + string(d.f);
    return ":p" + string(r.id);
}

function mistrimulti_dg_syncable(node) {
    if (node.object_id == ObjectId.DigSiteDestroyed) return false;
    if (node == mistrimulti_dg_reward_chest()) return false;
    return mistrimulti_dg_category_ok(object_id_to_object_category(node.object_id));
}

function mistrimulti_dg_category_ok(cat) {
    return cat == ObjectCategory.Rock || cat == ObjectCategory.DigSite || cat == ObjectCategory.Breakable || cat == ObjectCategory.Crop;
}

// Engine adapters

function mistrimulti_dg_reward_chest() {
    var chest = undefined;
    with (obj_dungeon_ladder_down) chest = self[$ "linked_chest"];
    return chest;
}

function mistrimulti_dg_node_list() {
    var out = [];
    with (obj_node_renderer) {
        array_push(out, self.node);
    }
    return out;
}

function mistrimulti_dg_monster_list() {
    var out = [];
    with (par_monster) {
        array_push(out, id);
    }
    return out;
}

function mistrimulti_dg_projectile_list() {
    var out = [];
    var held = {};
    with (obj_monster_spirit) {
        var belt = self[$ "projectiles"];
        if (is_array(belt)) for (var i = 0; i < array_length(belt); i++) if (belt[i] != undefined) held[$ string(belt[i])] = true;
    }
    with (obj_monster_spirit_projectile) if (!struct_exists(held, string(id))) array_push(out, id);
    with (obj_monster_enchantern_projectile) array_push(out, id);
    with (obj_monster_clod_projectile) array_push(out, id);
    with (obj_monster_clod_bomb) array_push(out, id);
    with (obj_monster_bat_sonic_attack) array_push(out, id);
    return out;
}

function mistrimulti_dg_ghost_new(xx, yy, sprite) {
    return instance_create_depth(xx, yy, get_instance_depth(yy), obj_sprite_renderer, { sprite_index: sprite });
}

function mistrimulti_dg_ghost_free(inst) {
    instance_destroy(inst);
}

function mistrimulti_dg_ghost_move(inst, xx, yy, ang) {
    inst.x = xx;
    inst.y = yy;
    inst.image_angle = ang;
    inst.depth = get_instance_depth(yy);
}

function mistrimulti_dg_monster_key(mon) {
    var p = mon.original_spawn_pos;
    return mistrimulti_dg_cell_key(round(p.x), round(p.y));
}

function mistrimulti_dg_monster_names(d) {
    if (d.mnames == undefined) {
        d.mnames = {};
        for (var i = 0; i < MonsterId.LEN; i++) d.mnames[$ monster_id_to_string(i)] = i;
    }
    return d.mnames;
}

function mistrimulti_dg_node_at(node) {
    var ni = GRID.try_node_index_for_cell(node.top_left_x, node.top_left_y);
    return ni != undefined && GRID.node_parent[ni] == node;
}

// The run

function mistrimulti_dg_new_run(d) {
    if (mistrimulti_dg_fresh(d)) mistrimulti_dg_unsync(d);
    d.run = irandom_range(1, 2147483000);
    d.seed = irandom_range(1, 2147483000);
    d.used = false;
    d.floors = {};
    d.snaps = [];
    d.at = array_create(8, undefined);
    d.dirty = true;
}

function mistrimulti_dg_run_event(player, data, ctx) {
    var r = __mistrimulti_runtime();
    var d = mistrimulti_dg_state();
    if (r.mode != "join" || player != 0 || !is_struct(data)) return true;
    if (mistrimulti_dg_int(data[$ "run"], 1, 2147483647) && mistrimulti_dg_int(data[$ "seed"], 1, 2147483647)) {
        if (data.run != d.run && mistrimulti_dg_fresh(d)) mistrimulti_dg_unsync(d);
        d.run = data.run;
        d.seed = data.seed;
        if (d.st == "live" && d.my_run != d.run) mistrimulti_dg_rejoin(d, true);
    }
    return true;
}

function mistrimulti_dg_new_day(ctx) {
    var r = __mistrimulti_runtime();
    var d = mistrimulti_dg_state();
    var was = mistrimulti_dg_fresh(d);
    if (was) mistrimulti_dg_unsync(d);
    if (r.mode != "host") return;
    for (var i = 1; i < 8 && !was; i++) if (d.at[i] != undefined) return;
    mistrimulti_dg_new_run(d);
}

function mistrimulti_dg_peer(slot, joined, stream) {
    var r = __mistrimulti_runtime();
    var d = mistrimulti_dg_state();
    if (r.mode == "host") {
        if (slot > 0 && slot < 8 && !joined) {
            d.at[slot] = undefined;
            for (var i = array_length(d.snaps) - 1; i >= 0; i--) if (d.snaps[i].slot == slot) array_delete(d.snaps, i, 1);
        } else if (slot > 0 && slot < 8) {
            if (d.run != 0 && !mistrimulti_event_emit("dg_run", { run: d.run, seed: d.seed }, slot)) d.dirty = true;
        }
    } else if (slot == 0 && joined) {
        mistrimulti_dg_rejoin(d, true);
        mistrimulti_dg_special_send(d, true);
    }
}

function mistrimulti_dg_gap(slot, base, expected) {
    if (slot == 0 && __mistrimulti_runtime().mode == "join") mistrimulti_dg_rejoin(mistrimulti_dg_state(), true);
}

function mistrimulti_dg_rejoin(d, restart) {
    if (d.f < 0 || d.st == "off") return;
    d.st = "build";
    d.build_at = -100;
    d.held_at = __mistrimulti_runtime().ticks;
    d.rejoin = restart;
    mistrimulti_dg_shots_clear(d);
    d.up = undefined;
    d.rx = undefined;
    d.pend = [];
}

function mistrimulti_dg_runner_created(ctx) {
    var r = __mistrimulti_runtime();
    var d = mistrimulti_dg_state();
    mistrimulti_dg_leave(d);
    mistrimulti_dg_unsync(d);
    d.my_run = 0;
    if (!mistrimulti_dg_ok(d) || !mistrimulti_dg_online(r) || d.run == 0) return;
    var seen = undefined;
    try {
        var runner = ctx[$ "runner"];
        if (runner == undefined) return;
        var count = runner.itinerary.count();
        mistrimulti_dg_canon_ranges();
        random_set_seed(mistrimulti_dg_hash(d.seed, "itinerary"));
        seen = ARI.has_seen_arena_level_today;
        ARI.has_seen_arena_level_today = false;
        var itinerary = create_dungeon_itinerary(count);
        ARI.has_seen_arena_level_today = seen;
        seen = undefined;
        randomize();
        runner.itinerary = itinerary;
        d.my_run = d.run;
        d.my_seed = d.seed;
        mistrimulti_event_request("dg_act", { o: "here", run: d.my_run, seed: d.my_seed, f: 0, sp: true, rj: true });
    } catch (e) {
        if (seen != undefined) ARI.has_seen_arena_level_today = seen;
        randomize();
        mistrimulti_dg_fail(d, e);
    }
}

function mistrimulti_dg_canon_ranges() {
    var dg = DUNGEON;
    if (!is_struct(dg) || !is_array(dg[$ "level_ranges"])) return;
    var ranges = dg.level_ranges;
    for (var i = 0; i < array_length(ranges); i++) {
        var a = ranges[i];
        if (!is_array(a)) continue;
        var n = array_length(a);
        var names = array_create(n);
        for (var k = 0; k < n; k++) names[k] = string(asset_to_string(a[k]));
        for (var j = 1; j < n; j++) {
            var v = a[j];
            var nm = names[j];
            var p = j - 1;
            while (p >= 0 && mistrimulti_text_before(nm, names[p])) {
                a[p + 1] = a[p];
                names[p + 1] = names[p];
                p--;
            }
            a[p + 1] = v;
            names[p + 1] = nm;
        }
    }
}

function mistrimulti_dg_build_begin(ctx) {
    var r = __mistrimulti_runtime();
    var d = mistrimulti_dg_state();
    mistrimulti_dg_leave(d);
    mistrimulti_dg_unsync(d);
    d.ar = false;
    if (mistrimulti_dg_ok(d)) {
        try {
            var lv = ctx[$ "level"];
            d.ar = is_struct(lv) && lv[$ "impl"] == DungeonImpl.Enemy && ARI.has_seen_arena_level_today == true;
        } catch (e) {
            mistrimulti_dg_fail(d, e);
        }
    }
    if (!mistrimulti_dg_ok(d) || d.my_run == 0 || !mistrimulti_dg_online(r)) return;
    try {
        var level = ctx[$ "level"];
        var flr = ctx[$ "floor"];
        if (!is_struct(level) || !mistrimulti_dg_int(flr, 0, 1000)) return;
        if (is_special_dungeon_room(room())) {
            mistrimulti_dg_special_enter(d, flr);
            return;
        }
        if (level[$ "is_side_room"] == true || (level[$ "impl"] == DungeonImpl.Enemy && !MISTRIMULTI_DG_ARENA)) {
            mistrimulti_dg_special_enter(d, flr);
            return;
        }
        d.f = flr;
        d.st = "build";
        d.key = mistrimulti_dg_floor_key(d.my_run, flr);
        d.build_at = -100;
        d.held_at = r.ticks;
        random_set_seed(mistrimulti_dg_hash(d.my_seed, "floor:" + string(flr)));
    } catch (e) {
        mistrimulti_dg_fail(d, e);
    }
}

function mistrimulti_dg_special_enter(d, flr) {
    d.sp = flr;
    mistrimulti_dg_special_send(d, false);
}

function mistrimulti_dg_special_send(d, restart) {
    if (d.sp < 0 || d.my_run == 0) return;
    mistrimulti_event_request("dg_act", { o: "here", run: d.my_run, seed: d.my_seed, f: d.sp, sp: true, rj: restart });
}

function mistrimulti_dg_floor_built(ctx) {
    var r = __mistrimulti_runtime();
    var d = mistrimulti_dg_state();
    if (d.f < 0 || d.st != "build") return;
    randomize();
    d.build_at = r.ticks;
}

function mistrimulti_dg_leave(d) {
    if ((d.f < 0 && d.sp < 0) || d.my_run == 0) return true;
    return mistrimulti_event_request("dg_act", { o: "here", run: d.my_run, f: -1 }) != undefined;
}

function mistrimulti_dg_unsync(d) {
    d.f = -1;
    d.sp = -1;
    d.au = -1;
    mistrimulti_dg_shots_clear(d);
    d.adds = {};
    d.gone = {};
    d.fol = {};
    d.fseq = -1;
    d.out = [];
    d.st = "off";
    d.key = "";
    d.up = undefined;
    d.rx = undefined;
    d.pend = [];
    d.gq = [];
    d.lad = undefined;
    d.reconciling = false;
    d.spawning = false;
    d.mons = {};
    d.ikeys = {};
    d.hp = {};
    d.want = {};
    d.give = {};
    d.nodes = {};
    d.swing = {};
    d.rejoin = false;
    d.offline = 0;
    d.retry = 0;
    d.back = -1;
    d.kept = undefined;
}

function mistrimulti_dg_go_offline(d) {
    var f = d.f;
    mistrimulti_dg_unsync(d);
    d.back = f;
    if (mistrimulti_dg_in_dungeon()) d.kept = mistrimulti_dg_room_held();
}

function mistrimulti_dg_room_held() {
    var held = { nodes: {}, mons: {} };
    var nodes = mistrimulti_dg_node_list();
    for (var i = 0; i < array_length(nodes); i++) {
        var n = nodes[i];
        if (!mistrimulti_dg_syncable(n)) continue;
        var key = mistrimulti_dg_cell_key(n.top_left_x, n.top_left_y);
        if (!struct_exists(held.nodes, key)) held.nodes[$ key] = [n, object_id_to_string(n.object_id)];
    }
    var mons = mistrimulti_dg_monster_list();
    for (var j = 0; j < array_length(mons); j++) {
        var m = mons[j];
        if (m.hit_points <= 0) continue;
        var mkey = mistrimulti_dg_monster_key(m);
        if (!struct_exists(held.mons, mkey)) held.mons[$ mkey] = [m, monster_id_to_string(m.monster_id)];
    }
    return held;
}

function mistrimulti_dg_chest_opened(n) {
    if (n.prototype[$ "chest"] == undefined) return false;
    if (n[$ "is_open"] == true) return true;
    var rd = n[$ "renderer"];
    return rd != undefined && instance_exists(rd) && rd.sprite_index == n.prototype.chest.opening_sprite && rd.image_speed != 0;
}

function mistrimulti_dg_resume(d) {
    var f = d.back;
    d.back = -1;
    if (!mistrimulti_dg_in_dungeon() || d.my_run == 0) {
        d.kept = undefined;
        return;
    }
    d.f = f;
    d.st = "build";
    d.key = mistrimulti_dg_floor_key(d.my_run, f);
    d.build_at = -100;
    d.held_at = __mistrimulti_runtime().ticks;
    d.retry = 0;
    d.rejoin = true;
}

// Tick

function mistrimulti_dungeon_tick() {
    var r = __mistrimulti_runtime();
    var d = mistrimulti_dg_state();
    if (!r.enabled || !mistrimulti_dg_ok(d)) return;
    try {
        if (r.mode == "host") mistrimulti_dg_host_tick(r, d);
        mistrimulti_dg_client_tick(r, d);
    } catch (e) {
        mistrimulti_dg_fail(d, e);
    }
}

function mistrimulti_dg_client_tick(r, d) {
    if (d.f < 0) {
        if (d.back >= 0 && mistrimulti_dg_online(r)) mistrimulti_dg_resume(d);
        if (d.sp >= 0 && (DUNGEON_RUNNER == undefined || ARI == undefined) && mistrimulti_dg_leave(d)) mistrimulti_dg_unsync(d);
        return;
    }
    if (!mistrimulti_dg_in_dungeon()) {
        if (mistrimulti_dg_leave(d)) mistrimulti_dg_unsync(d);
        return;
    }
    if (!mistrimulti_dg_online(r)) {
        d.offline++;
        if (d.offline > MISTRIMULTI_DG_OFFLINE) mistrimulti_dg_go_offline(d);
        return;
    }
    d.offline = 0;
    if (d.st == "build") {
        if (r.ticks - d.build_at >= 3 && r.ticks >= d.retry) mistrimulti_dg_ask(r, d);
    } else if (d.st == "ask" || d.st == "snap") {
        if (r.ticks - d.asked > MISTRIMULTI_DG_SNAP_WAIT) {
            d.st = "build";
            d.retry = r.ticks;
        }
    } else if (d.st == "wait") {
        if (r.ticks >= d.retry) d.st = "build";
    } else if (d.st == "found") {
        mistrimulti_dg_upload(d);
    } else if (d.st == "live") {
        mistrimulti_dg_report_gone(r, d);
        mistrimulti_dg_stream_tick(r, d);
    }
}

function mistrimulti_dg_room_name() {
    var name = asset_to_string(room());
    return is_string(name) && string_length(name) <= 64 ? name : "";
}

function mistrimulti_dg_ask(r, d) {
    var rid = mistrimulti_event_request("dg_act", { o: "here", run: d.my_run, seed: d.my_seed, f: d.f, rj: d.rejoin,
        rm: mistrimulti_dg_room_name() });
    if (rid == undefined) return;
    d.st = "ask";
    d.rid = rid;
    d.asked = r.ticks;
    d.rx = undefined;
    d.pend = [];
}

// Host

function mistrimulti_dg_host_tick(r, d) {
    if (d.run == 0) mistrimulti_dg_new_run(d);
    var anyone = false;
    for (var i = 0; i < 8; i++) if (d.at[i] != undefined) anyone = true;
    if (anyone) d.empty_at = r.ticks;
    else if (d.used && r.ticks - d.empty_at > MISTRIMULTI_DG_EMPTY) mistrimulti_dg_new_run(d);
    if (d.dirty && mistrimulti_event_emit("dg_run", { run: d.run, seed: d.seed })) d.dirty = false;
    var keys = struct_get_names(d.floors);
    for (var k = 0; k < array_length(keys); k++) {
        var fl = d.floors[$ keys[k]];
        if (fl.st == "founding" && r.ticks - fl.since > MISTRIMULTI_DG_FOUNDING) struct_remove(d.floors, keys[k]);
    }
    var sent = 0;
    while (array_length(d.snaps) > 0 && sent < 2 && mistrimulti_event_backlog() < MISTRIMULTI_DG_BACKLOG) {
        var job = d.snaps[0];
        if (!mistrimulti_event_emit("dg_snap", job.slices[job.i], job.slot)) break;
        sent++;
        job.i++;
        if (job.i >= array_length(job.slices)) array_delete(d.snaps, 0, 1);
    }
}

function mistrimulti_dg_copy(rec) {
    var out = [];
    for (var i = 0; i < array_length(rec); i++) array_push(out, rec[i]);
    return out;
}

function mistrimulti_dg_slices(d, fl) {
    var all = [];
    var names = struct_get_names(fl.nodes);
    for (var i = 0; i < array_length(names); i++) array_push(all, [0, mistrimulti_dg_copy(fl.nodes[$ names[i]])]);
    var mnames = struct_get_names(fl.mons);
    for (var j = 0; j < array_length(mnames); j++) array_push(all, [1, mistrimulti_dg_copy(fl.mons[$ mnames[j]])]);
    var count = max(1, ceil(array_length(all) / MISTRIMULTI_DG_SLICE));
    var out = [];
    for (var s = 0; s < count; s++) {
        var slice = { run: d.run, f: fl.f, i: s, n: count, nd: [], mo: [] };
        if (s == 0) {
            slice.h = { need: fl.need, rv: fl.rev };
            if (fl.lad != undefined) slice.h.lad = fl.lad;
        }
        for (var e = s * MISTRIMULTI_DG_SLICE; e < min(array_length(all), (s + 1) * MISTRIMULTI_DG_SLICE); e++) {
            if (all[e][0] == 0) array_push(slice.nd, all[e][1]);
            else array_push(slice.mo, all[e][1]);
        }
        array_push(out, slice);
    }
    return out;
}

// Record validation

function mistrimulti_dg_node_rec(v) {
    if (!is_array(v) || array_length(v) != 5 || !is_string(v[0]) || string_length(v[0]) > 64) return false;
    if (!mistrimulti_dg_int(v[1], 0, 4000) || !mistrimulti_dg_int(v[2], 0, 4000) || !mistrimulti_dg_int(v[3], 0, 100000)) return false;
    if (!is_real(v[4]) || (v[4] != 0 && v[4] != 1)) return false;
    var oid = try_string_to_object_id(v[0]);
    return oid != undefined && oid != ObjectId.DigSiteDestroyed && mistrimulti_dg_category_ok(object_id_to_object_category(oid));
}

function mistrimulti_dg_mon_rec(d, v) {
    if (!is_array(v) || (array_length(v) != 4 && array_length(v) != 5) || !is_string(v[0]) || string_length(v[0]) > 64) return false;
    if (array_length(v) == 5 && !mistrimulti_dg_int(v[4], 0, 1)) return false;
    if (!mistrimulti_dg_int(v[1], 0, 40000) || !mistrimulti_dg_int(v[2], 0, 40000) || !mistrimulti_dg_int(v[3], 1, 100000)) return false;
    return struct_exists(mistrimulti_dg_monster_names(d), v[0]);
}

function mistrimulti_dg_header_ok(h) {
    if (!is_struct(h) || !mistrimulti_dg_int(h[$ "need"], 0, 1000000) || !mistrimulti_dg_int(h[$ "rv"], 0, 2147483647)) return false;
    var lad = h[$ "lad"];
    return lad == undefined || (is_array(lad) && array_length(lad) == 2 && mistrimulti_dg_int(lad[0], 0, 4000) && mistrimulti_dg_int(lad[1], 0, 4000));
}

function mistrimulti_dg_slice_ok(d, s) {
    if (!is_struct(s) || !is_array(s[$ "nd"]) || !is_array(s[$ "mo"])) return false;
    if (!mistrimulti_dg_int(s[$ "i"], 0, 100) || !mistrimulti_dg_int(s[$ "n"], 1, 101) || s.i >= s.n) return false;
    if (array_length(s.nd) + array_length(s.mo) > MISTRIMULTI_DG_SLICE) return false;
    if (s.i == 0 && !mistrimulti_dg_header_ok(s[$ "h"])) return false;
    for (var i = 0; i < array_length(s.nd); i++) if (!mistrimulti_dg_node_rec(s.nd[i])) return false;
    for (var j = 0; j < array_length(s.mo); j++) if (!mistrimulti_dg_mon_rec(d, s.mo[j])) return false;
    return true;
}

function mistrimulti_dg_slice_add(s, nodes, mons) {
    for (var i = 0; i < array_length(s.nd); i++) nodes[$ mistrimulti_dg_cell_key(s.nd[i][1], s.nd[i][2])] = s.nd[i];
    for (var j = 0; j < array_length(s.mo); j++) mons[$ mistrimulti_dg_cell_key(s.mo[j][1], s.mo[j][2])] = s.mo[j];
    return array_length(struct_get_names(nodes)) <= MISTRIMULTI_DG_NODES && array_length(struct_get_names(mons)) <= MISTRIMULTI_DG_MONSTERS;
}

// Host

function mistrimulti_dg_request(from, data, ctx) {
    var r = __mistrimulti_runtime();
    var d = mistrimulti_dg_state();
    var refuse = { ok: false };
    if (r.mode != "host" || !is_struct(data) || !is_string(data[$ "o"]) || !mistrimulti_dg_int(from, 0, 7)) return refuse;
    if (!mistrimulti_dg_ok(d)) return { ok: false, o: data.o, off: true };
    if (from > 0 && !(is_struct(r.peers[from]) && (r.peers[from][$ "active"] == true || data.o == "here"))) return refuse;
    var res = refuse;
    try {
        var o = data.o;
        if (o == "here") res = mistrimulti_dg_op_here(r, d, from, data);
        else {
            var fl = mistrimulti_dg_floor_of(d, from, data);
            if (fl == undefined) res = { ok: false, o: o, gone: 1 };
            else if (o == "man") res = mistrimulti_dg_op_man(r, d, from, fl, data);
            else if (fl.st != "ready") res = { ok: false, o: o };
            else if (o == "hit") res = mistrimulti_dg_op_hit(d, from, fl, data);
            else if (o == "pick" || o == "dig" || o == "use") res = mistrimulti_dg_op_node(d, from, fl, data);
            else if (o == "gone") res = mistrimulti_dg_op_gone(d, from, fl, data);
            else if (o == "lad") res = mistrimulti_dg_op_lad(d, from, fl, data);
            else if (o == "add") res = mistrimulti_dg_op_add(d, from, fl, data);
            if (from > 0 && res[$ "ok"] == true && o != "man") {
                // the record is already changed: an error in this game's room must not refuse the guest
                try { mistrimulti_dg_apply(d, res); } catch (e) { mistrimulti_dg_fail(d, e); }
            }
        }
    } catch (e) {
        mistrimulti_dg_fail(d, e);
        res = refuse;
    }
    return res;
}

function mistrimulti_dg_floor_of(d, from, data) {
    var at = d.at[from];
    if (at == undefined || !mistrimulti_dg_int(data[$ "run"], 1, 2147483647) || !mistrimulti_dg_int(data[$ "f"], 0, 1000)) return undefined;
    if (data.run != d.run || data.f != at.f || at.run != d.run) return undefined;
    return d.floors[$ mistrimulti_dg_floor_key(d.run, at.f)];
}

function mistrimulti_dg_op_here(r, d, from, data) {
    var f = data[$ "f"];
    if (is_real(f) && f == -1) {
        d.at[from] = undefined;
        return { ok: true, o: "here", st: "left" };
    }
    if (!mistrimulti_dg_int(f, 0, 1000) || !mistrimulti_dg_int(data[$ "run"], 1, 2147483647)) return { ok: false, o: "here", st: "off" };
    if (data.run != d.run) {
        if (typeof(data[$ "rj"]) == "bool" && data.rj && !d.used && mistrimulti_dg_int(data[$ "seed"], 1, 2147483647)) {
            d.run = data.run;
            d.seed = data.seed;
            d.floors = {};
            d.dirty = true;
        } else {
            return { ok: false, o: "here", st: "stale", run: d.run, f: f };
        }
    }
    d.used = true;
    d.empty_at = r.ticks;
    if (typeof(data[$ "sp"]) == "bool" && data.sp) {
        d.at[from] = { run: d.run, f: f, sp: true };
        return { ok: true, o: "here", run: d.run, f: f, st: "special" };
    }
    var key = mistrimulti_dg_floor_key(d.run, f);
    var fl = d.floors[$ key];
    var room_name = is_string(data[$ "rm"]) && string_length(data.rm) <= 64 ? data.rm : "";
    if (fl != undefined && fl.rm != room_name) {
        d.at[from] = undefined;
        return { ok: false, o: "here", st: "off", f: f };
    }
    d.at[from] = { run: d.run, f: f };
    var res = { ok: true, o: "here", run: d.run, f: f };
    if (fl == undefined || (fl.st == "founding" && (fl.founder == from || r.ticks - fl.since > MISTRIMULTI_DG_FOUNDING))) {
        d.floors[$ key] = { f: f, rm: room_name, st: "founding", founder: from, since: r.ticks, next: 0, count: 0, nodes: {}, mons: {}, gone: {}, need: 0, lad: undefined, rev: 0 };
        res.st = "found";
    } else if (fl.st == "founding") {
        res.st = "wait";
    } else {
        res.st = "snap";
        res.v = fl.rev;
        if (from > 0) {
            var slices = mistrimulti_dg_slices(d, fl);
            for (var i = array_length(d.snaps) - 1; i >= 0; i--) if (d.snaps[i].slot == from) array_delete(d.snaps, i, 1);
            array_push(d.snaps, { slot: from, slices: slices, i: 0 });
            res.n = array_length(slices);
        }
    }
    return res;
}

function mistrimulti_dg_op_man(r, d, from, fl, data) {
    var res = { ok: false, o: "man", run: d.run, f: fl.f };
    if (fl.st != "founding" || fl.founder != from || !mistrimulti_dg_slice_ok(d, data) || data.i != fl.next) return res;
    if (data.i == 0) {
        fl.need = data.h.need;
        fl.lad = data.h[$ "lad"];
        fl.count = data.n;
    } else if (data.n != fl.count) {
        return res;
    }
    if (!mistrimulti_dg_slice_add(data, fl.nodes, fl.mons)) {
        struct_remove(d.floors, mistrimulti_dg_floor_key(d.run, fl.f));
        return res;
    }
    fl.next++;
    fl.since = r.ticks;
    res.ok = true;
    if (fl.next >= data.n) {
        fl.st = "ready";
        res.done = true;
    }
    return res;
}

function mistrimulti_dg_op_hit(d, from, fl, data) {
    var res = { ok: false, o: "hit", run: d.run, f: fl.f };
    if (!is_string(data[$ "m"]) || !mistrimulti_dg_int(data[$ "d"], 1, MISTRIMULTI_DG_DAMAGE)) return res;
    res.m = data.m;
    var mon = fl.mons[$ data.m];
    res.ok = true;
    if (mon == undefined) {
        res.dead = 1;
        res.k = -1;
        res.v = fl.rev;
        return res;
    }
    mon[3] = mon[3] - data.d;
    fl.rev++;
    res.v = fl.rev;
    if (mon[3] <= 0) {
        struct_remove(fl.mons, data.m);
        fl.gone[$ data.m] = true;
        res.dead = 1;
        res.k = from;
    } else {
        res.hp = mon[3];
    }
    return res;
}

function mistrimulti_dg_op_node(d, from, fl, data) {
    var o = data.o;
    var res = { ok: false, o: o, run: d.run, f: fl.f };
    if (!mistrimulti_dg_int(data[$ "x"], 0, 4000) || !mistrimulti_dg_int(data[$ "y"], 0, 4000)) return res;
    res.x = data.x;
    res.y = data.y;
    var key = mistrimulti_dg_cell_key(data.x, data.y);
    var rec = fl.nodes[$ key];
    if (rec == undefined) {
        res.g = 1;
        res.v = fl.rev;
        return res;
    }
    var oid = try_string_to_object_id(rec[0]);
    var cat = object_id_to_object_category(oid);
    res.hp = rec[3];
    res.v = fl.rev;
    if (o == "use") {
        if (cat == ObjectCategory.Crop) {
            struct_remove(fl.nodes, key);
            res.g = 1;
        } else if (cat == ObjectCategory.Breakable && NODE_PROTOTYPES[oid].chest != undefined) {
            res.op = 1;
            if (rec[4] == 1) return res;
            rec[4] = 1;
        } else {
            return res;
        }
    } else {
        var itemid = is_string(data[$ "i"]) ? try_string_to_item_id(data.i) : undefined;
        var proto = itemid == undefined ? undefined : ITEM_PROTOTYPES[itemid];
        var wanted = o == "pick" ? ToolType.PickAxe : ToolType.Shovel;
        if (proto == undefined || proto.tool_type != wanted) return res;
        res.i = data.i;
        res.c = mistrimulti_dg_int(data[$ "c"], 0, 1) && data.c == 1 ? 1 : 0;
        var modifier = res.c == 1 ? -1 : 0;
        if (o == "pick" && cat == ObjectCategory.Rock) {
            if (proto.quality != QualityId.LEN - 1 && proto.quality + modifier < NODE_PROTOTYPES[oid].minimum_quality) return res;
            res.p = rec[3];
            rec[3] = rec[3] - min(proto.damage + modifier, rec[3]);
            res.hp = rec[3];
            if (rec[3] <= 0) {
                struct_remove(fl.nodes, key);
                res.g = 1;
            }
        } else if (oid == ObjectId.DigSite) {
            struct_remove(fl.nodes, key);
            res.g = 1;
        } else {
            return res;
        }
    }
    fl.rev++;
    res.v = fl.rev;
    res.ok = true;
    res.by = from;
    return res;
}

function mistrimulti_dg_op_gone(d, from, fl, data) {
    var m = data[$ "m"];
    if (m != undefined) {
        if (!is_string(m) || string_length(m) > 32) return { ok: false, o: "gone" };
        if (fl.mons[$ m] != undefined) {
            struct_remove(fl.mons, m);
            fl.gone[$ m] = true;
            fl.rev++;
        }
        return { ok: true, o: "gone", run: d.run, f: fl.f, m: m, dead: 1, k: -1, v: fl.rev, by: from };
    }
    var res = { ok: true, o: "gone", run: d.run, f: fl.f, g: 1, by: from };
    if (!mistrimulti_dg_int(data[$ "x"], 0, 4000) || !mistrimulti_dg_int(data[$ "y"], 0, 4000)) return { ok: false, o: "gone" };
    res.x = data.x;
    res.y = data.y;
    var key = mistrimulti_dg_cell_key(data.x, data.y);
    if (fl.nodes[$ key] != undefined) {
        struct_remove(fl.nodes, key);
        fl.rev++;
    }
    res.v = fl.rev;
    return res;
}

function mistrimulti_dg_op_lad(d, from, fl, data) {
    var res = { ok: false, o: "lad", run: d.run, f: fl.f };
    if (!mistrimulti_dg_int(data[$ "x"], 0, 4000) || !mistrimulti_dg_int(data[$ "y"], 0, 4000)) return res;
    res.ok = true;
    if (fl.lad == undefined) {
        fl.lad = [data.x, data.y];
        fl.rev++;
    }
    res.x = fl.lad[0];
    res.y = fl.lad[1];
    res.v = fl.rev;
    return res;
}

function mistrimulti_dg_op_add(d, from, fl, data) {
    var res = { ok: false, o: "add", run: d.run, f: fl.f };
    if (!mistrimulti_dg_int(data[$ "x"], 0, 40000) || !mistrimulti_dg_int(data[$ "y"], 0, 40000) || !mistrimulti_dg_int(data[$ "hp"], 1, 100000)) return res;
    if (!is_string(data[$ "n"]) || string_length(data.n) > 64 || !struct_exists(mistrimulti_dg_monster_names(d), data.n)) return res;
    var key = mistrimulti_dg_cell_key(data.x, data.y);
    res.m = key;
    if (struct_exists(fl.mons, key) || struct_exists(fl.gone, key) || array_length(struct_get_names(fl.mons)) >= MISTRIMULTI_DG_MONSTERS) return res;
    fl.mons[$ key] = [data.n, data.x, data.y, data.hp, 1];
    fl.rev++;
    res.ok = true;
    res.v = fl.rev;
    res.x = data.x;
    res.y = data.y;
    res.n = data.n;
    res.hp = data.hp;
    res.k = from;
    return res;
}

// Guests

function mistrimulti_dg_mutation(o) {
    return o == "hit" || o == "pick" || o == "dig" || o == "use" || o == "gone" || o == "lad" || o == "add";
}

function mistrimulti_dg_result(from, res, ctx) {
    var r = __mistrimulti_runtime();
    var d = mistrimulti_dg_state();
    if (r.mode != "join" || from != 0 || !is_struct(res) || ctx.mine || !mistrimulti_dg_ok(d)) return true;
    if (!mistrimulti_dg_mutation(res[$ "o"]) || res[$ "ok"] != true || d.f < 0 || res[$ "f"] != d.f || res[$ "run"] != d.my_run) return true;
    try {
        if (d.st == "ask" || d.st == "snap") {
            if (array_length(d.pend) < MISTRIMULTI_DG_PENDING) array_push(d.pend, res);
        } else if (d.st == "live") {
            mistrimulti_dg_apply(d, res);
        }
    } catch (e) {
        mistrimulti_dg_fail(d, e);
    }
    return true;
}

function mistrimulti_dg_reply(from, res, ctx) {
    var r = __mistrimulti_runtime();
    var d = mistrimulti_dg_state();
    if (!mistrimulti_dg_ok(d)) return;
    try {
        if (!is_struct(res)) {
            d.lost++;
            if (d.f >= 0 && (d.st == "ask" || d.st == "found")) {
                d.st = "build";
                d.retry = r.ticks + MISTRIMULTI_DG_RETRY;
            } else if (d.f >= 0 && d.st == "live") {
                mistrimulti_dg_rejoin(d, true);
            }
            return;
        }
        if (res[$ "off"] == true) {
            if (d.f >= 0) mistrimulti_dg_unsync(d);
            return;
        }
        var o = res[$ "o"];
        var added = d.adds[$ string(ctx.id)];
        if (added != undefined) {
            struct_remove(d.adds, string(ctx.id));
            if (res[$ "ok"] != true) mistrimulti_dg_untrack(d, added);
        }
        if (o == "here") mistrimulti_dg_reply_here(r, d, res);
        else if (o == "man") mistrimulti_dg_reply_man(r, d, res);
        else if (res[$ "run"] == d.my_run && res[$ "f"] == d.f && d.st == "live") {
            if (o == "pick" || o == "dig" || o == "use") mistrimulti_dg_perform(d, res);
            else if (mistrimulti_dg_mutation(o) && res[$ "ok"] == true) mistrimulti_dg_apply(d, res);
        }
        if (res[$ "gone"] == 1 && (d.st == "live" || d.st == "found")) {
            mistrimulti_dg_rejoin(d, true);
        }
    } catch (e) {
        mistrimulti_dg_fail(d, e);
    }
}

function mistrimulti_dg_reply_here(r, d, res) {
    if (d.st != "ask" || res[$ "f"] != d.f) return;
    var st = res[$ "st"];
    if (st == "found") {
        d.rejoin = false;
        d.kept = undefined;
        var cap = mistrimulti_dg_capture(d);
        if (cap == undefined) {
            mistrimulti_dg_unsync(d);
        } else if (r.mode == "host") {
            var fl = d.floors[$ mistrimulti_dg_floor_key(d.run, d.f)];
            if (fl == undefined || fl.st != "founding") {
                d.st = "build";
                return;
            }
            fl.need = cap.need;
            fl.lad = cap.lad;
            for (var i = 0; i < array_length(cap.nd); i++) fl.nodes[$ mistrimulti_dg_cell_key(cap.nd[i][1], cap.nd[i][2])] = cap.nd[i];
            for (var j = 0; j < array_length(cap.mo); j++) fl.mons[$ mistrimulti_dg_cell_key(cap.mo[j][1], cap.mo[j][2])] = cap.mo[j];
            fl.st = "ready";
            d.lad = cap.lad;
            d.st = "live";
        } else {
            d.up = { slices: cap.slices, sent: 0, acked: 0 };
            d.lad = cap.lad;
            d.st = "found";
        }
    } else if (st == "snap") {
        d.rejoin = false;
        if (r.mode == "host") {
            var own = d.floors[$ mistrimulti_dg_floor_key(d.run, d.f)];
            if (own != undefined) mistrimulti_dg_enter_live(d, own.nodes, own.mons, { need: own.need, lad: own.lad, rv: own.rev });
        } else {
            d.st = "snap";
            d.asked = r.ticks;
            d.rx = { next: 0, nodes: {}, mons: {}, h: undefined };
        }
    } else if (st == "wait") {
        d.st = "wait";
        d.retry = r.ticks + MISTRIMULTI_DG_RETRY;
    } else if (st == "stale" || st == "off") {
        mistrimulti_dg_unsync(d);
    } else {
        d.st = "build";
        d.retry = r.ticks + MISTRIMULTI_DG_RETRY;
    }
}

function mistrimulti_dg_reply_man(r, d, res) {
    if (d.st != "found" || res[$ "f"] != d.f) return;
    if (res[$ "ok"] != true) {
        d.st = "build";
        d.retry = r.ticks + MISTRIMULTI_DG_RETRY;
        d.up = undefined;
        return;
    }
    if (res[$ "done"] == true) {
        d.up = undefined;
        d.st = "live";
    }
}

function mistrimulti_dg_upload(d) {
    var up = d.up;
    if (up == undefined) {
        d.st = "build";
        return;
    }
    var sent = 0;
    while (up.sent < array_length(up.slices) && sent < 4 && mistrimulti_event_backlog() < MISTRIMULTI_DG_BACKLOG) {
        var slice = up.slices[up.sent];
        slice.o = "man";
        slice.run = d.my_run;
        slice.f = d.f;
        if (mistrimulti_event_request("dg_act", slice) == undefined) break;
        up.sent++;
        sent++;
    }
}

function mistrimulti_dg_snap_event(player, data, ctx) {
    var r = __mistrimulti_runtime();
    var d = mistrimulti_dg_state();
    if (r.mode != "join" || player != 0 || !mistrimulti_dg_ok(d) || d.st != "snap" || d.rx == undefined || !is_struct(data)) return true;
    try {
        if (!mistrimulti_dg_slice_ok(d, data) || !mistrimulti_dg_int(data[$ "run"], 1, 2147483647) || !mistrimulti_dg_int(data[$ "f"], 0, 1000)) return true;
        if (data.run != d.my_run || data.f != d.f || data.i != d.rx.next) return true;
        if (data.i == 0) d.rx.h = data.h;
        if (!mistrimulti_dg_slice_add(data, d.rx.nodes, d.rx.mons)) {
            mistrimulti_dg_unsync(d);
            return true;
        }
        d.rx.next++;
        if (d.rx.next >= data.n) {
            var rx = d.rx;
            d.rx = undefined;
            mistrimulti_dg_enter_live(d, rx.nodes, rx.mons, rx.h);
        }
    } catch (e) {
        mistrimulti_dg_fail(d, e);
    }
    return true;
}

// Capturing and reconciling a floor

function mistrimulti_dg_capture(d) {
    var nd = [];
    var mo = [];
    d.nodes = {};
    d.mons = {};
    d.ikeys = {};
    d.hp = {};
    d.want = {};
    d.give = {};
    var nodes = mistrimulti_dg_node_list();
    for (var i = 0; i < array_length(nodes); i++) {
        var n = nodes[i];
        if (!mistrimulti_dg_syncable(n)) continue;
        var key = mistrimulti_dg_cell_key(n.top_left_x, n.top_left_y);
        if (struct_exists(d.nodes, key)) continue;
        d.nodes[$ key] = n;
        array_push(nd, [object_id_to_string(n.object_id), n.top_left_x, n.top_left_y, round(n[$ "hitpoints"] ?? 0), n[$ "is_open"] == true ? 1 : 0]);
    }
    var mons = mistrimulti_dg_monster_list();
    for (var j = 0; j < array_length(mons); j++) {
        var m = mons[j];
        if (m.hit_points <= 0) continue;
        var mkey = mistrimulti_dg_monster_key(m);
        if (struct_exists(d.mons, mkey)) continue;
        d.mons[$ mkey] = m;
        d.ikeys[$ string(m)] = mkey;
        d.hp[$ mkey] = m.hit_points;
        var mr = [monster_id_to_string(m.monster_id), round(m.original_spawn_pos.x), round(m.original_spawn_pos.y), max(1, ceil(m.hit_points))];
        if (m.skip_destroy_logic == true) array_push(mr, 1);
        array_push(mo, mr);
    }
    if (array_length(nd) > MISTRIMULTI_DG_NODES || array_length(mo) > MISTRIMULTI_DG_MONSTERS) return undefined;
    var lad = undefined;
    if (instance_exists(obj_dungeon_ladder_down)) lad = [obj_dungeon_ladder_down.x div 8, obj_dungeon_ladder_down.y div 8];
    var cap = { nd: nd, mo: mo, need: max(0, round(DUNGEON_RUNNER.ladder_score_needed)), lad: lad, slices: [] };
    var fake = { f: d.f, nodes: {}, mons: {}, need: cap.need, lad: lad, rev: 0 };
    for (var a = 0; a < array_length(nd); a++) fake.nodes[$ mistrimulti_dg_cell_key(nd[a][1], nd[a][2])] = nd[a];
    for (var b = 0; b < array_length(mo); b++) fake.mons[$ mistrimulti_dg_cell_key(mo[b][1], mo[b][2])] = mo[b];
    cap.slices = mistrimulti_dg_slices({ run: d.my_run }, fake);
    return cap;
}

function mistrimulti_dg_enter_live(d, nodes, mons, header) {
    if (!mistrimulti_dg_in_dungeon()) return;
    d.reconciling = true;
    d.bypass++;
    try {
        mistrimulti_dg_reconcile(d, nodes, mons, header);
    } catch (e) {
        mistrimulti_dg_fail(d, e);
    }
    d.bypass--;
    d.reconciling = false;
    d.st = "live";
    if (d.lad == undefined && DUNGEON_RUNNER != undefined && instance_exists(obj_ari)) DUNGEON_RUNNER.check_ladder_score(obj_ari.x div 8, obj_ari.y div 8);
    var pend = d.pend;
    d.pend = [];
    for (var i = 0; i < array_length(pend); i++) {
        if (is_real(pend[i][$ "v"]) && pend[i].v > header.rv) mistrimulti_dg_apply(d, pend[i]);
    }
}

function mistrimulti_dg_reconcile(d, nodes, mons, header) {
    var runner = DUNGEON_RUNNER;
    if (header.need > 0) runner.ladder_score_needed = header.need;
    d.lad = header[$ "lad"];
    var kept = d.kept;
    d.kept = undefined;
    d.nodes = {};
    var local = mistrimulti_dg_node_list();
    for (var i = 0; i < array_length(local); i++) {
        var n = local[i];
        if (!mistrimulti_dg_syncable(n)) continue;
        var key = mistrimulti_dg_cell_key(n.top_left_x, n.top_left_y);
        var rec = nodes[$ key];
        if (struct_exists(d.nodes, key)) continue;
        if (rec == undefined || rec[0] != object_id_to_string(n.object_id)) {
            if (mistrimulti_dg_node_at(n)) erase_object_node_by_parent(GRID, n);
        } else {
            d.nodes[$ key] = n;
            mistrimulti_dg_node_state(n, rec[3], rec[4]);
            var had = kept == undefined ? undefined : kept.nodes[$ key];
            if (had != undefined && had[0] == n && rec[4] == 0 && mistrimulti_dg_chest_opened(n)) array_push(d.gq, { o: "use", x: rec[1], y: rec[2] });
        }
    }
    var keys = struct_get_names(nodes);
    for (var k = 0; k < array_length(keys); k++) {
        if (struct_exists(d.nodes, keys[k])) continue;
        var want = nodes[$ keys[k]];
        var was = kept == undefined ? undefined : kept.nodes[$ keys[k]];
        if (was != undefined && was[1] == want[0] && !mistrimulti_dg_node_at(was[0])) {
            array_push(d.gq, { o: "gone", x: want[1], y: want[2] });
            continue;
        }
        var oid = try_string_to_object_id(want[0]);
        var built = undefined;
        if (oid != undefined) {
            if (object_id_to_object_category(oid) == ObjectCategory.Crop) built = GRID.write_node(want[1], want[2], oid, CropFlag.FORAGEABLE | CropFlag.SPAWN_GROWN);
            else built = GRID.write_node(want[1], want[2], oid);
        }
        if (built != undefined) {
            d.nodes[$ keys[k]] = built;
            mistrimulti_dg_node_state(built, want[3], want[4]);
        }
    }
    d.mons = {};
    d.ikeys = {};
    d.hp = {};
    d.want = {};
    d.give = {};
    var names = mistrimulti_dg_monster_names(d);
    var here = mistrimulti_dg_monster_list();
    for (var a = 0; a < array_length(here); a++) {
        var m = here[a];
        var mkey = mistrimulti_dg_monster_key(m);
        var mrec = mons[$ mkey];
        var dying = kept == undefined ? undefined : kept.mons[$ mkey];
        if (dying != undefined && dying[0] == m && m.hit_points <= 0) continue;
        if (mrec == undefined || struct_exists(d.mons, mkey) || names[$ mrec[0]] != m.monster_id) {
            if (instance_exists(m)) mistrimulti_dg_silent_kill(d, m);
        } else {
            mistrimulti_dg_track(d, mkey, m, mrec[3]);
            if (array_length(mrec) > 4 && mrec[4] == 1) mistrimulti_dg_child(m);
        }
    }
    var mk = struct_get_names(mons);
    for (var b = 0; b < array_length(mk); b++) {
        if (struct_exists(d.mons, mk[b])) continue;
        var mr = mons[$ mk[b]];
        var slain = kept == undefined ? undefined : kept.mons[$ mk[b]];
        if (slain != undefined && slain[1] == mr[0] && (!instance_exists(slain[0]) || slain[0].hit_points <= 0)) {
            array_push(d.gq, { o: "gone", m: mk[b] });
            continue;
        }
        var lower = mons[$ mistrimulti_dg_cell_key(mr[1], mr[2] + 8)];
        if (names[$ mr[0]] == MonsterId.RockStack && lower != undefined && lower[0] == mr[0] && !struct_exists(d.mons, mistrimulti_dg_cell_key(mr[1], mr[2] + 8))) {
            mk[b] = mistrimulti_dg_cell_key(mr[1], mr[2] + 8);
            mr = lower;
        }
        var spawned = spawn_monster(mr[1], mr[2], names[$ mr[0]]);
        if (spawned != undefined && instance_exists(spawned)) {
            mistrimulti_dg_track(d, mk[b], spawned, mr[3]);
            var half = names[$ mr[0]] == MonsterId.RockStack ? spawned[$ "homie"] : undefined;
            if (half != undefined && instance_exists(half)) {
                var hk = mistrimulti_dg_monster_key(half);
                if (mons[$ hk] != undefined && !struct_exists(d.mons, hk)) {
                    mistrimulti_dg_track(d, hk, half, mons[$ hk][3]);
                } else {
                    half.skip_destroy_logic = true;
                    instance_destroy(half);
                }
            }
            if (array_length(mr) > 4 && mr[4] == 1) mistrimulti_dg_child(spawned);
        }
    }
    if (d.lad != undefined && !instance_exists(obj_dungeon_ladder_down)) {
        d.spawning = true;
        runner.spawn_ladder(d.lad[0], d.lad[1]);
        d.spawning = false;
    }
}

function mistrimulti_dg_track(d, key, mon, hp) {
    d.mons[$ key] = mon;
    d.ikeys[$ string(mon)] = key;
    mon.hit_points = max(1, hp);
    d.hp[$ key] = mon.hit_points;
}

function mistrimulti_dg_node_state(n, hp, open) {
    if (n[$ "hitpoints"] != undefined && hp > 0) n.hitpoints = hp;
    if (open == 1) mistrimulti_dg_open_chest(n);
}

function mistrimulti_dg_open_chest(n) {
    if (n[$ "is_open"] == true || n.prototype[$ "chest"] == undefined) return;
    var rd = n[$ "renderer"];
    if (rd != undefined && instance_exists(rd) && rd.sprite_index == n.prototype.chest.opening_sprite && rd.image_speed != 0) return;
    n.is_open = true;
    if (rd != undefined && instance_exists(rd)) {
        rd.set_sprite(n.prototype.chest.open_sprite);
        rd.image_speed = 0;
    }
}

// A mimic never loses health: it leaves once it has been fed or has bitten
function mistrimulti_dg_mimic_used(mon) {
    return mistrimulti_is_instance_of(mon, obj_monster_mimic) && mon.fsm.current_state_id() != MimicState.Idle;
}

// A griffin statue rolls in every game: only the one that leads the floor breaks rocks and pots with it
function mistrimulti_dg_tarball(ball) {
    var d = mistrimulti_dg_state();
    if (d.st != "live" || d.au < 0 || d.au == __mistrimulti_runtime().id || ball[$ "parent_id"] == undefined) return;
    if (!instance_exists(ball.parent_id) || !mistrimulti_is_instance_of(ball.parent_id, obj_monster_statue)) return;
    ball.can_pick_grid_objects = false;
    ball.can_destroy_grid_objects = false;
}

function mistrimulti_dg_silent_kill(d, mon) {
    if (mistrimulti_dg_mimic_used(mon)) return;
    var counted = mon.skip_destroy_logic != true && !mistrimulti_is_instance_of(mon, obj_monster_mimic);
    var cx = mon.x div 8;
    var cy = mon.y div 8;
    var px = mon.x;
    var py = mon.y;
    var dp = mon.depth;
    mon.skip_destroy_logic = true;
    // The game ends a flying rock stack's state by looking at the next one: without it the destroy fails half way
    if (mistrimulti_is_instance_of(mon, obj_monster_rock_stack)) mon.fsm.change_state(RockStackState.Dying);
    instance_destroy(mon);
    create_animation_effect(px, py, dp - 1, spr_fx_small_monster_death_poof);
    if (counted) DUNGEON_RUNNER.on_monster_destroy(cx, cy);
}

// Applying a result to this game's room

function mistrimulti_dg_apply(d, res) {
    if (d.f < 0 || d.st != "live" || res[$ "f"] != d.f || res[$ "run"] != d.my_run) return;
    if (!mistrimulti_dg_in_dungeon()) return;
    var o = res[$ "o"];
    if (o == "hit" || (o == "gone" && res[$ "m"] != undefined)) mistrimulti_dg_apply_hit(d, res);
    else if (o == "pick" || o == "dig" || o == "use" || o == "gone") mistrimulti_dg_apply_node(d, res);
    else if (o == "lad") mistrimulti_dg_apply_ladder(d, res);
    else if (o == "add") mistrimulti_dg_apply_add(d, res);
}

function mistrimulti_dg_apply_hit(d, res) {
    var r = __mistrimulti_runtime();
    var key = res[$ "m"];
    if (!is_string(key)) return;
    var mon = d.mons[$ key];
    if (mon == undefined) return;
    if (res[$ "dead"] == 1) {
        d.gone[$ key] = true;
        struct_remove(d.mons, key);
        struct_remove(d.ikeys, string(mon));
        struct_remove(d.hp, key);
        if (!instance_exists(mon)) return;
        if (res[$ "k"] == r.id) mon.hit_points = 0;
        else mistrimulti_dg_silent_kill(d, mon);
    } else if (is_real(res[$ "hp"]) && instance_exists(mon)) {
        mon.hit_points = max(1, res.hp);
        d.hp[$ key] = mon.hit_points;
    }
}

function mistrimulti_dg_apply_add(d, res) {
    var key = res[$ "m"];
    if (!is_string(key) || struct_exists(d.mons, key)) return;
    if (!mistrimulti_dg_int(res[$ "x"], 0, 40000) || !mistrimulti_dg_int(res[$ "y"], 0, 40000) || !mistrimulti_dg_int(res[$ "hp"], 1, 100000)) return;
    if (key != mistrimulti_dg_cell_key(res.x, res.y) || !is_string(res[$ "n"])) return;
    var mid = mistrimulti_dg_monster_names(d)[$ res.n];
    if (mid == undefined || array_length(struct_get_names(d.mons)) >= MISTRIMULTI_DG_MONSTERS) return;
    var mon = spawn_monster(res.x, res.y, mid);
    if (mon == undefined) return;
    mistrimulti_dg_child(mon);
    mistrimulti_dg_track(d, key, mon, res.hp);
}

function mistrimulti_dg_child(mon) {
    mon.skip_destroy_logic = true;
    mon.mmdg_b = true;
}

function mistrimulti_dg_untrack(d, key) {
    var mon = d.mons[$ key];
    struct_remove(d.mons, key);
    struct_remove(d.hp, key);
    struct_remove(d.want, key);
    struct_remove(d.give, key);
    if (mon != undefined) struct_remove(d.ikeys, string(mon));
}

function mistrimulti_dg_birth(d, mon) {
    mon.mmdg_b = true;
    if (mon.hit_points <= 0 || array_length(struct_get_names(d.mons)) >= MISTRIMULTI_DG_MONSTERS) return;
    var bx = clamp(round(mon.x), 0, 39900);
    var by = clamp(round(mon.y), 0, 40000);
    if (bx mod 8 == 0) bx++;
    var key = mistrimulti_dg_cell_key(bx, by);
    var tries = 0;
    while (struct_exists(d.mons, key) || struct_exists(d.gone, key) || bx mod 8 == 0) {
        tries++;
        if (tries > 64) return;
        bx++;
        key = mistrimulti_dg_cell_key(bx, by);
    }
    var p = mon.original_spawn_pos;
    p.x = bx;
    p.y = by;
    var hp = max(1, ceil(mon.hit_points));
    mistrimulti_dg_track(d, key, mon, hp);
    var rid = mistrimulti_event_request("dg_act", { o: "add", run: d.my_run, f: d.f, x: bx, y: by, n: monster_id_to_string(mon.monster_id), hp: hp });
    if (rid == undefined) {
        mistrimulti_dg_untrack(d, key);
        return;
    }
    d.adds[$ string(rid)] = key;
    d.born++;
}

function mistrimulti_dg_apply_node(d, res) {
    if (!mistrimulti_dg_int(res[$ "x"], 0, 4000) || !mistrimulti_dg_int(res[$ "y"], 0, 4000)) return;
    var key = mistrimulti_dg_cell_key(res.x, res.y);
    var n = d.nodes[$ key];
    if (n == undefined) return;
    if (res[$ "g"] == 1) {
        struct_remove(d.nodes, key);
        if (mistrimulti_dg_node_at(n)) {
            var was = n.object_id;
            var tx = n.top_left_x;
            var ty = n.top_left_y;
            erase_object_node_by_parent(GRID, n);
            if (was == ObjectId.DigSite) GRID.write_node(tx, ty, ObjectId.DigSiteDestroyed);
        }
    } else {
        if (is_real(res[$ "hp"]) && n[$ "hitpoints"] != undefined && res.hp > 0) n.hitpoints = res.hp;
        if (res[$ "op"] == 1) mistrimulti_dg_open_chest(n);
    }
}

function mistrimulti_dg_apply_ladder(d, res) {
    if (!mistrimulti_dg_int(res[$ "x"], 0, 4000) || !mistrimulti_dg_int(res[$ "y"], 0, 4000)) return;
    d.lad = [res.x, res.y];
    if (!instance_exists(obj_dungeon_ladder_down) && DUNGEON_RUNNER != undefined) {
        d.spawning = true;
        DUNGEON_RUNNER.spawn_ladder(res.x, res.y);
        d.spawning = false;
    }
}

function mistrimulti_dg_ladder_guard(ctx) {
    var d = mistrimulti_dg_state();
    if (d.f < 0 || d.spawning) return undefined;
    if (d.reconciling) return false;
    if (d.lad != undefined) return false;
    if (d.st == "live") {
        d.lad = [ctx.x, ctx.y];
        mistrimulti_event_request("dg_act", { o: "lad", run: d.my_run, f: d.f, x: ctx.x, y: ctx.y });
    }
    return undefined;
}

// Monsters

function mistrimulti_dg_report(d, key, amount) {
    d.hits++;
    if (mistrimulti_event_request("dg_act", { o: "hit", run: d.my_run, f: d.f, m: key, d: min(ceil(amount), MISTRIMULTI_DG_DAMAGE) }) == undefined) d.lost++;
}

// One swing is one tarball for every monster it touches: the cap for one must not weaken the blow for the next
function mistrimulti_dg_full_blow(tarball) {
    if (tarball[$ "mmdg_full"] != undefined && tarball.damage == tarball[$ "mmdg_cap"]) tarball.damage = tarball.mmdg_full;
    tarball.mmdg_full = undefined;
}

function mistrimulti_dg_capped(tarball, damage) {
    if (damage == tarball.damage) return;
    tarball.mmdg_full = tarball.damage;
    tarball.mmdg_cap = damage;
    tarball.damage = damage;
}

function mistrimulti_dg_damage(tarball, receiver) {
    var d = mistrimulti_dg_state();
    mistrimulti_dg_full_blow(tarball);
    if (mistrimulti_dg_holding(__mistrimulti_runtime(), d)) {
        try {
            var held = receiver.parent_id;
            var hhp = held != undefined && instance_exists(held) ? held[$ "hit_points"] : undefined;
            if ((is_real(hhp) || is_int64(hhp)) && is_real(tarball.damage)) mistrimulti_dg_capped(tarball, max(0, min(tarball.damage, hhp - 1)));
        } catch (e) {
            mistrimulti_dg_fail(d, e);
        }
        return undefined;
    }
    if (d.f < 0 || d.st != "live" || !mistrimulti_dg_ok(d)) return undefined;
    try {
        var mon = receiver.parent_id;
        if (mon == undefined) return undefined;
        var key = d.ikeys[$ string(mon)];
        if (key == undefined || !instance_exists(mon)) return undefined;
        var amount = tarball.damage;
        if (!is_real(amount) || amount <= 0) return undefined;
        d.want[$ key] = (d.want[$ key] ?? 0) + amount;
        mistrimulti_dg_capped(tarball, max(0, min(amount, mon.hit_points >= 2 ? mon.hit_points - 1 : mon.hit_points / 4)));
        d.give[$ key] = (d.give[$ key] ?? 0) + tarball.damage;
    } catch (e) {
        mistrimulti_dg_fail(d, e);
    }
    return undefined;
}

function mistrimulti_dg_monster_step(mon) {
    var r = __mistrimulti_runtime();
    var d = r[$ "dg"];
    if (!is_struct(d) || d.f < 0 || d.st != "live") return;
    try {
        var key = d.ikeys[$ string(mon)];
        if (key == undefined) {
            if (mon.skip_destroy_logic == true && mon[$ "mmdg_b"] == undefined && !d.reconciling) mistrimulti_dg_birth(d, mon);
            return;
        }
        if (mistrimulti_dg_mimic_used(mon)) {
            if (array_length(d.gq) < 64) {
                array_push(d.gq, { o: "gone", m: key });
                mistrimulti_dg_untrack(d, key);
            }
            return;
        }
        if (d.au >= 0 && d.au != r.id) mistrimulti_dg_follow(r, d, mon, key);
        var wanted = d.want[$ key] ?? 0;
        var given = d.give[$ key] ?? 0;
        if (wanted != 0) {
            d.want[$ key] = 0;
            d.give[$ key] = 0;
        }
        var expected = d.hp[$ key];
        var now = mon.hit_points;
        if (now >= expected) return;
        var took = expected - now;
        mistrimulti_dg_report(d, key, abs(took - given) < 0.01 ? max(took, wanted) : took);
        if (now < 1) mon.hit_points = 1;
        d.hp[$ key] = mon.hit_points;
    } catch (e) {
        mistrimulti_dg_fail(d, e);
    }
}

// Monsters

function mistrimulti_dg_elect(r, d) {
    var best = d.st == "live" && !game_paused() ? r.id : -1;
    for (var i = 0; i < 8; i++) {
        if (i == r.id || (r.mask & (1 << i)) == 0 || (best >= 0 && i > best)) continue;
        var p = r.peers[i];
        var dm = is_struct(p) ? p[$ "dm"] : undefined;
        if (!is_struct(dm) || p[$ "active"] != true || dm[$ "k"] != d.key || !is_real(dm[$ "t"]) || dm[$ "z"] == 1) continue;
        var seen = d.seen[i];
        if (seen == undefined || seen.t != dm.t || seen.k != d.key) {
            seen = { t: dm.t, k: d.key, at: r.ticks };
            d.seen[i] = seen;
        }
        if (r.ticks - seen.at > MISTRIMULTI_DG_SILENT) continue;
        best = i;
    }
    return best;
}

function mistrimulti_dg_stream_tick(r, d) {
    var au = mistrimulti_dg_elect(r, d);
    if (au != d.au) {
        d.au = au;
        d.fol = {};
        d.fseq = -1;
        d.out = [];
        mistrimulti_trace("dgauth", "floor " + d.key + " authority " + string(au) + " (me " + string(r.id) + ")", 40);
    }
    if (au == r.id) {
        if (r.ticks - d.out_at >= MISTRIMULTI_DG_STREAM_TICKS) mistrimulti_dg_stream_build(r, d);
    } else {
        if (r.ticks - d.out_at >= 60) {
            d.out_at = r.ticks;
            d.cnt++;
        }
        if (au >= 0) mistrimulti_dg_follow_read(r, d, au);
    }
    if (d.perr >= MISTRIMULTI_DG_SHOT_ERRORS) return;
    try {
        if (r.ticks - d.pout_at >= MISTRIMULTI_DG_STREAM_TICKS) mistrimulti_dg_shots_build(r, d);
        mistrimulti_dg_shots_read(r, d);
    } catch (e) {
        mistrimulti_dg_shot_fault(d, e);
    }
}

function mistrimulti_dg_shot_fault(d, e) {
    d.perr++;
    mistrimulti_trace("dgshot", "monster projectiles: " + string(e), 5);
    if (d.perr >= MISTRIMULTI_DG_SHOT_ERRORS) {
        try { mistrimulti_dg_shots_clear(d); } catch (e2) {}
    }
}

function mistrimulti_dungeon_frame(frame) {
    var r = __mistrimulti_runtime();
    var d = r[$ "dg"];
    if (!is_struct(d) || d.f < 0 || d.st != "live" || d.key == "" || !mistrimulti_dg_ok(d)) return;
    var dm = { t: d.cnt, k: d.key, q: d.pq };
    if (game_paused()) dm.z = 1;
    if (d.au == r.id) {
        dm.a = 1;
        dm.m = d.out;
    }
    if (array_length(d.pout) > 0) {
        dm.p = d.pout;
        dm.pn = d.pnames;
    }
    frame.dm = dm;
}

function mistrimulti_dg_stream_build(r, d) {
    d.out_at = r.ticks;
    d.cnt++;
    var keys = struct_get_names(d.mons);
    var n = array_length(keys);
    var take = min(n, MISTRIMULTI_DG_STREAM);
    if (d.cur >= n) d.cur = 0;
    var out = [];
    for (var i = 0; i < take; i++) {
        var mon = d.mons[$ keys[(d.cur + i) mod n]];
        if (!instance_exists(mon) || mon.hit_points <= 0) continue;
        var p = mon.original_spawn_pos;
        var dir = ((round(mon.dir) mod 360) + 360) mod 360;
        var st = mon[$ "fsm"] != undefined ? mon.fsm.current_state_id() : 0;
        array_push(out, [round(p.x), round(p.y), clamp(round(mon.x), 0, 40000), clamp(round(mon.y), 0, 40000), dir,
            is_real(st) || is_int64(st) ? clamp(floor(real(st)), 0, 63) : 0, clamp(floor(mon.image_index), 0, 1000),
            mon.sprite_index == spr_nothing ? 1 : 0, clamp(round(mon[$ "z"] ?? 0), -200, 200)]);
    }
    d.cur = n > 0 ? (d.cur + take) mod n : 0;
    d.out = out;
}

function mistrimulti_dg_stream_ok(e) {
    if (!is_array(e) || array_length(e) != 9) return false;
    return mistrimulti_dg_int(e[0], 0, 40000) && mistrimulti_dg_int(e[1], 0, 40000) && mistrimulti_dg_int(e[2], 0, 40000)
        && mistrimulti_dg_int(e[3], 0, 40000) && mistrimulti_dg_int(e[4], 0, 359) && mistrimulti_dg_int(e[5], 0, 63)
        && mistrimulti_dg_int(e[6], 0, 1000) && mistrimulti_dg_int(e[7], 0, 1) && mistrimulti_dg_int(e[8], -200, 200);
}

function mistrimulti_dg_follow_read(r, d, au) {
    var p = r.peers[au];
    var dm = is_struct(p) ? p[$ "dm"] : undefined;
    if (!is_struct(dm) || dm[$ "a"] != 1 || dm[$ "k"] != d.key || !is_array(dm[$ "m"]) || !is_real(dm[$ "t"])) return;
    if (dm.t == d.fseq || array_length(dm.m) > MISTRIMULTI_DG_STREAM) return;
    d.fseq = dm.t;
    for (var i = 0; i < array_length(dm.m); i++) {
        if (mistrimulti_dg_stream_ok(dm.m[i])) mistrimulti_dg_follow_set(r, d, dm.m[i]);
    }
}

function mistrimulti_dg_follow_set(r, d, e) {
    var key = mistrimulti_dg_cell_key(e[0], e[1]);
    var mon = d.mons[$ key];
    if (mon == undefined || !instance_exists(mon)) return;
    var f = d.fol[$ key];
    if (f == undefined) f = { at: r.ticks - MISTRIMULTI_DG_STREAM_TICKS, ss: false };
    f.fx = mon.x;
    f.fy = mon.y;
    f.dur = clamp(r.ticks - f.at, 3, 12);
    f.tx = e[2];
    f.ty = e[3];
    if (abs(f.tx - f.fx) + abs(f.ty - f.fy) > MISTRIMULTI_DG_SNAP_DIST) {
        f.fx = f.tx;
        f.fy = f.ty;
    }
    f.t0 = r.ticks;
    f.at = r.ticks;
    f.dir = e[4];
    f.s = e[5];
    f.i = e[6];
    f.h = e[7];
    f.z = e[8];
    f.fix = true;
    d.fol[$ key] = f;
}

function mistrimulti_dg_in_flight(mon) {
    if (mistrimulti_is_instance_of(mon, obj_monster_clod)) return mon.fsm.current_state_id() == RockclodState.Flying;
    if (mistrimulti_is_instance_of(mon, obj_monster_rock_stack)) return mon.fsm.current_state_id() == RockStackState.Launching;
    return false;
}

function mistrimulti_dg_follow(r, d, mon, key) {
    var f = d.fol[$ key];
    if (f == undefined || r.ticks - f.at > MISTRIMULTI_DG_STALE) return;
    if (mon.aggro && mistrimulti_dg_in_flight(mon)) return;
    var a = clamp((r.ticks - f.t0) / f.dur, 0, 1);
    mon.x = f.fx + (f.tx - f.fx) * a;
    mon.y = f.fy + (f.ty - f.fy) * a;
    if (mon.aggro || f.ss) return;
    try {
        mon.dir = f.dir;
        if (f.h == 1) {
            mon.sprite_index = spr_nothing;
        } else {
            var sprite = mon.config.sprite_catalogue[f.s][mon.get_cardinal()];
            if (mon.sprite_index != sprite) {
                mon.set_state_sprite(false, f.s);
                f.fix = true;
            }
        }
        if (f.fix) {
            mon.image_index = f.i;
            f.fix = false;
        }
        mon.image_xscale = mon.calculate_flipper();
        mon.draw_y_offset += f.z - (mon[$ "z"] ?? 0);
    } catch (e) {
        f.ss = true;
        mistrimulti_trace("dgsprite", "a monster's state " + string(f.s) + " has no sprite here: " + string(e), 10);
    }
}

// Monster projectiles

function mistrimulti_dg_shot_name_ok(name) {
    if (!is_string(name) || string_length(name) > 64) return false;
    return string_copy(name, 1, 12) == "spr_monster_" || string_copy(name, 1, 15) == "spr_fx_monster_";
}

function mistrimulti_dg_shots_build(r, d) {
    d.pout_at = r.ticks;
    d.pq = (d.pq + 1) mod 1000000;
    var list = mistrimulti_dg_projectile_list();
    var out = [];
    var names = [];
    var index = {};
    for (var i = 0; i < array_length(list) && array_length(out) < MISTRIMULTI_DG_SHOTS; i++) {
        var s = list[i];
        if (!instance_exists(s)) continue;
        var name = "";
        try { name = asset_to_string(s.sprite_index); } catch (e) { name = ""; }
        if (!mistrimulti_dg_shot_name_ok(name)) continue;
        var ni = index[$ name];
        if (ni == undefined) {
            if (array_length(names) >= MISTRIMULTI_DG_SHOT_NAMES) continue;
            ni = array_length(names);
            array_push(names, name);
            index[$ name] = ni;
        }
        if (s[$ "mmdg_p"] == undefined) {
            d.pid = (d.pid mod 999999) + 1;
            s.mmdg_p = d.pid;
        }
        array_push(out, [s.mmdg_p, clamp(round(s.x), 0, 40000), clamp(round(s.y), 0, 40000), ((round(s.image_angle) mod 360) + 360) mod 360, ni]);
    }
    d.pout = out;
    d.pnames = names;
}

function mistrimulti_dg_shot_ok(e, names) {
    if (!is_array(e) || array_length(e) != 5) return false;
    return mistrimulti_dg_int(e[0], 1, 1000000) && mistrimulti_dg_int(e[1], 0, 40000) && mistrimulti_dg_int(e[2], 0, 40000)
        && mistrimulti_dg_int(e[3], 0, 359) && mistrimulti_dg_int(e[4], 0, names - 1);
}

function mistrimulti_dg_shots_read(r, d) {
    for (var i = 0; i < 8; i++) {
        if (i == r.id || (r.mask & (1 << i)) == 0) continue;
        var p = r.peers[i];
        var dm = is_struct(p) ? p[$ "dm"] : undefined;
        if (!is_struct(dm) || p[$ "active"] != true || dm[$ "k"] != d.key || !mistrimulti_dg_int(dm[$ "q"], 0, 999999) || dm.q == d.pseen[i]) continue;
        d.pseen[i] = dm.q;
        var list = dm[$ "p"] ?? [];
        var names = dm[$ "pn"] ?? [];
        var live = {};
        if (is_array(list) && is_array(names) && array_length(list) <= MISTRIMULTI_DG_SHOTS && array_length(names) <= MISTRIMULTI_DG_SHOT_NAMES) {
            var sprites = array_create(array_length(names), undefined);
            for (var j = 0; j < array_length(names); j++) {
                if (mistrimulti_dg_shot_name_ok(names[j])) sprites[j] = try_string_to_asset(names[j]);
            }
            for (var k = 0; k < array_length(list); k++) {
                var e = list[k];
                if (!mistrimulti_dg_shot_ok(e, array_length(names)) || sprites[e[4]] == undefined) continue;
                var key = string(i) + ":" + string(e[0]);
                live[$ key] = true;
                mistrimulti_dg_shot_set(r, d, i, key, e, sprites[e[4]]);
            }
        }
        var keys = struct_get_names(d.pg);
        for (var g = 0; g < array_length(keys); g++) {
            if (d.pg[$ keys[g]].s == i && !struct_exists(live, keys[g])) mistrimulti_dg_shot_free(d, keys[g]);
        }
    }
    var every = struct_get_names(d.pg);
    for (var a = 0; a < array_length(every); a++) {
        if (r.ticks - d.pg[$ every[a]].at > MISTRIMULTI_DG_SHOT_STALE) mistrimulti_dg_shot_free(d, every[a]);
    }
}

function mistrimulti_dg_shot_set(r, d, slot, key, e, sprite) {
    var g = d.pg[$ key];
    if (g == undefined) {
        if (d.pn >= MISTRIMULTI_DG_GHOSTS) return;
        var inst = mistrimulti_dg_ghost_new(e[1], e[2], sprite);
        if (inst == undefined) return;
        d.pg[$ key] = { g: inst, s: slot, x0: e[1], y0: e[2], vx: 0, vy: 0, ox: 0, oy: 0, t0: r.ticks, at: r.ticks, ang: e[3] };
        d.pn++;
        mistrimulti_dg_ghost_move(inst, e[1], e[2], e[3]);
        return;
    }
    var dt = max(3, r.ticks - g.t0);
    var at = mistrimulti_dg_shot_pos(r, g);
    g.vx = clamp((e[1] - g.x0) / dt, -16, 16);
    g.vy = clamp((e[2] - g.y0) / dt, -16, 16);
    g.ox = at[0] - e[1];
    g.oy = at[1] - e[2];
    if (abs(g.ox) + abs(g.oy) > MISTRIMULTI_DG_SNAP_DIST) {
        g.ox = 0;
        g.oy = 0;
    }
    g.x0 = e[1];
    g.y0 = e[2];
    g.t0 = r.ticks;
    g.at = r.ticks;
    g.ang = e[3];
    if (instance_exists(g.g) && g.g.sprite_index != sprite) g.g.sprite_index = sprite;
}

function mistrimulti_dg_shot_pos(r, g) {
    var t = r.ticks - g.t0;
    var ahead = min(t, 12);
    var fade = max(0, 1 - t / 6);
    return [g.x0 + g.vx * ahead + g.ox * fade, g.y0 + g.vy * ahead + g.oy * fade];
}

function mistrimulti_dg_shot_free(d, key) {
    var g = d.pg[$ key];
    struct_remove(d.pg, key);
    d.pn = max(0, d.pn - 1);
    if (g != undefined && instance_exists(g.g)) mistrimulti_dg_ghost_free(g.g);
}

function mistrimulti_dg_shots_clear(d) {
    var keys = struct_get_names(d.pg);
    for (var i = 0; i < array_length(keys); i++) mistrimulti_dg_shot_free(d, keys[i]);
    d.pg = {};
    d.pn = 0;
    d.pseen = array_create(8, -1);
    d.pout = [];
    d.pnames = [];
}

function mistrimulti_dg_lost_step(r, d) {
    if (!r.enabled || r.mode != "join" || d.f < 0 || mistrimulti_dg_online(r)) { d.lost_at = -1; return; }
    var now = get_timer();
    if ((d[$ "lost_at"] ?? -1) < 0) { d.lost_at = now; return; }
    if (now - d.lost_at <= MISTRIMULTI_DG_OFFLINE * 50000) return;
    d.lost_at = -1;
    try { mistrimulti_dg_go_offline(d); }
    catch (e) { mistrimulti_dg_fail(d, e); }
}

function mistrimulti_dg_arena_step(d) {
    try {
        if (!mistrimulti_dg_in_dungeon()) return;
        var chest = mistrimulti_dg_reward_chest();
        if (chest == undefined || chest[$ "is_open"] == true || chest[$ "is_locked"] != false) return;
        chest.is_open = true;
        var rd = chest[$ "renderer"];
        if (rd != undefined && instance_exists(rd)) {
            rd.set_sprite(chest.prototype.chest.open_sprite);
            rd.image_speed = 0;
        }
    } catch (e) {
        mistrimulti_dg_fail(d, e);
    }
}

function mistrimulti_dungeon_step() {
    var r = __mistrimulti_runtime();
    var d = r[$ "dg"];
    if (!is_struct(d)) return;
    mistrimulti_dg_lost_step(r, d);
    if (d.ar && mistrimulti_dg_ok(d)) mistrimulti_dg_arena_step(d);
    if (d.pn == 0 || d.perr >= MISTRIMULTI_DG_SHOT_ERRORS) return;
    try {
        var keys = struct_get_names(d.pg);
        for (var i = 0; i < array_length(keys); i++) {
            var g = d.pg[$ keys[i]];
            if (!instance_exists(g.g)) {
                struct_remove(d.pg, keys[i]);
                d.pn = max(0, d.pn - 1);
                continue;
            }
            var at = mistrimulti_dg_shot_pos(r, g);
            mistrimulti_dg_ghost_move(g.g, at[0], at[1], g.ang);
        }
    } catch (e) {
        mistrimulti_dg_shot_fault(d, e);
    }
}

// Nodes

function mistrimulti_dg_gate(d) {
    var r = __mistrimulti_runtime();
    return r.enabled && mistrimulti_dg_ok(d) && d.f >= 0 && d.st == "live" && d.bypass == 0;
}

function mistrimulti_dg_holding(r, d) {
    return r.enabled && mistrimulti_dg_ok(d) && d.f >= 0 && d.st != "live" && d.st != "off" && d.bypass == 0
        && r.ticks - d.held_at < (d.st == "snap" ? 3 : 1) * MISTRIMULTI_DG_HOLD; // the host has answered: its floor is on the way
}

function mistrimulti_dg_held_cell(tool, x, y) {
    if (tool == ToolType.PickAxe) {
        for (var xx = 0; xx < 2; xx++) {
            for (var yy = 0; yy < 2; yy++) {
                var ci = GRID.try_node_index_for_cell(x + xx, y + yy);
                if (ci == undefined || GRID.node_object_id[ci] == undefined) continue;
                var pn = GRID.node_parent[ci];
                return mistrimulti_dg_syncable(pn) && (object_id_to_object_category(pn.object_id) == ObjectCategory.Rock || pn.object_id == ObjectId.DigSite);
            }
        }
    } else if (tool == ToolType.Shovel) {
        var si = GRID.try_node_index_for_cell((x div 2) * 2, (y div 2) * 2);
        return si != undefined && GRID.node_object_id[si] == ObjectId.DigSite;
    }
    return false;
}

function mistrimulti_dg_swing(d, tool, x, y) {
    if (tool == ToolType.PickAxe) {
        for (var xx = 0; xx < 2; xx++) {
            for (var yy = 0; yy < 2; yy++) {
                var ci = GRID.try_node_index_for_cell(x + xx, y + yy);
                if (ci == undefined || GRID.node_object_id[ci] == undefined) continue;
                var pn = GRID.node_parent[ci];
                var cat = object_id_to_object_category(pn.object_id);
                if (d.nodes[$ mistrimulti_dg_cell_key(pn.top_left_x, pn.top_left_y)] == pn && (cat == ObjectCategory.Rock || pn.object_id == ObjectId.DigSite))
                    return ["pick", pn.top_left_x, pn.top_left_y];
                return undefined;
            }
        }
    } else if (tool == ToolType.Shovel) {
        var si = GRID.try_node_index_for_cell((x div 2) * 2, (y div 2) * 2);
        if (si != undefined && GRID.node_object_id[si] == ObjectId.DigSite) {
            var sn = GRID.node_parent[si];
            if (d.nodes[$ mistrimulti_dg_cell_key(sn.top_left_x, sn.top_left_y)] == sn) return ["dig", sn.top_left_x, sn.top_left_y];
        }
    }
    return undefined;
}

function mistrimulti_dg_tool_targets(value, ctx) {
    var r = __mistrimulti_runtime();
    var d = mistrimulti_dg_state();
    if (!mistrimulti_dg_gate(d)) {
        if (!mistrimulti_dg_holding(r, d)) return undefined;
        try {
            var htool = ctx.item.prototype.tool_type;
            if (htool != ToolType.PickAxe && htool != ToolType.Shovel) return undefined;
            var hkeep = List();
            var held = false;
            for (var h = 0; h < value.count(); h++) {
                var hcell = value.get(h);
                if (mistrimulti_dg_held_cell(htool, hcell.x, hcell.y)) held = true;
                else hkeep.push(hcell);
            }
            return held ? hkeep : undefined;
        } catch (e) {
            mistrimulti_dg_fail(d, e);
            return undefined;
        }
    }
    try {
        var tool = ctx.item.prototype.tool_type;
        if (tool != ToolType.PickAxe && tool != ToolType.Shovel) return undefined;
        if (r.ticks - d.swing_at > 3) d.swing = {};
        d.swing_at = r.ticks;
        var released = quality_to_range_pattern(ctx.item.prototype.quality) == RangePattern.One || !INPUT.check(InputId.UseToolCharged);
        var keep = List();
        var taken = false;
        for (var i = 0; i < value.count(); i++) {
            var cell = value.get(i);
            var hit = mistrimulti_dg_swing(d, tool, cell.x, cell.y);
            if (hit == undefined) {
                keep.push(cell);
                continue;
            }
            taken = true;
            var key = hit[0] + ":" + mistrimulti_dg_cell_key(hit[1], hit[2]);
            if (released && !struct_exists(d.swing, key)) {
                var data = { o: hit[0], run: d.my_run, f: d.f, x: hit[1], y: hit[2], i: item_id_to_string(ctx.item.item_id), c: ctx.range_pattern == RangePattern.One ? 0 : 1 };
                if (mistrimulti_event_request("dg_act", data) != undefined) d.swing[$ key] = true;
            }
        }
        return taken ? keep : undefined;
    } catch (e) {
        mistrimulti_dg_fail(d, e);
        return undefined;
    }
}

function mistrimulti_dg_interact(node) {
    var r = __mistrimulti_runtime();
    var d = mistrimulti_dg_state();
    if (!mistrimulti_dg_gate(d)) {
        if (!mistrimulti_dg_holding(r, d)) return undefined;
        try {
            var wcat = object_id_to_object_category(node.object_id);
            if (((wcat == ObjectCategory.Breakable && node.prototype[$ "chest"] != undefined) || wcat == ObjectCategory.Crop)
                && mistrimulti_dg_syncable(node)) return true;
        } catch (e) {
            mistrimulti_dg_fail(d, e);
        }
        return undefined;
    }
    try {
        var cat = object_id_to_object_category(node.object_id);
        var chest = cat == ObjectCategory.Breakable && node.prototype[$ "chest"] != undefined;
        if (!chest && cat != ObjectCategory.Crop) return undefined;
        var key = mistrimulti_dg_cell_key(node.top_left_x, node.top_left_y);
        if (d.nodes[$ key] != node || !can_interact(node)) return undefined;
        var last = d.press[$ key];
        if (last == undefined || r.ticks - last >= MISTRIMULTI_DG_PRESS) {
            if (mistrimulti_event_request("dg_act", { o: "use", run: d.my_run, f: d.f, x: node.top_left_x, y: node.top_left_y }) != undefined) d.press[$ key] = r.ticks;
        }
        return true;
    } catch (e) {
        mistrimulti_dg_fail(d, e);
        return undefined;
    }
}

function mistrimulti_dg_chest_guard(ctx) {
    if (ctx[$ "source"] != "slash") return undefined;
    if (mistrimulti_dg_interact(ctx.node) == true) return false;
    return undefined;
}

function mistrimulti_dg_new_doppel() {
    return new TangoDoppel();
}

function mistrimulti_dg_perform(d, res) {
    d.bypass++;
    try {
        var key = mistrimulti_dg_cell_key(res[$ "x"], res[$ "y"]);
        var n = d.nodes[$ key];
        if (res[$ "ok"] == true && n != undefined && mistrimulti_dg_node_at(n)) {
            if (is_real(res[$ "p"]) && n[$ "hitpoints"] != undefined) n.hitpoints = res.p;
            mistrimulti_dg_run(res, n);
            if (!mistrimulti_dg_node_at(n)) struct_remove(d.nodes, key);
        }
        mistrimulti_dg_apply_node(d, res);
    } catch (e) {
        mistrimulti_dg_fail(d, e);
    }
    d.bypass--;
}

function mistrimulti_dg_run(res, n) {
    var x = res.x;
    var y = res.y;
    if (res.o == "use") {
        interact(n);
        return;
    }
    var itemid = is_string(res[$ "i"]) ? try_string_to_item_id(res.i) : undefined;
    if (itemid == undefined) return;
    var proto = ITEM_PROTOTYPES[itemid];
    var modifier = res[$ "c"] == 1 ? -1 : 0;
    var doppel = mistrimulti_dg_new_doppel();
    if (res.o == "pick") {
        var picked = pick_node(GRID, x, y, proto, modifier, undefined, doppel);
        if (picked != PickResult.Nothing) {
            if (picked != PickResult.Furniture) {
                ARI.gain_essence(proto.quality + 1, 8 * (x + 1), 8 * (y + 1));
                ARI.modify_stamina(proto.stamina_cost);
            }
            if (picked == PickResult.DigSite) ARI.gain_xp(Skill.Archaeology, XpValue.break_dig_spot);
        }
    } else if (res.o == "dig") {
        var dug = shovel_node(GRID, x, y, doppel);
        if (has_flag(dug, ShovelResult.GIVE_ESSENCE)) {
            ARI.gain_essence(proto.quality + 1, 8 * (x + 1), 8 * (y + 1));
            ARI.modify_stamina(proto.stamina_cost);
        }
        if (has_flag(dug, ShovelResult.GAIN_DIG_SITE_EXPERIENCE)) ARI.gain_xp(Skill.Archaeology, XpValue.break_dig_spot);
    }
    doppel.resolve();
}

function mistrimulti_dg_report_gone(r, d) {
    if (r.ticks - d.scan_at >= MISTRIMULTI_DG_SCAN) {
        d.scan_at = r.ticks;
        var keys = struct_get_names(d.nodes);
        for (var i = 0; i < array_length(keys); i++) {
            var n = d.nodes[$ keys[i]];
            if (!mistrimulti_dg_node_at(n) && array_length(d.gq) < 64) {
                array_push(d.gq, { o: "gone", x: n.top_left_x, y: n.top_left_y });
                struct_remove(d.nodes, keys[i]);
            }
        }
        var miss = {};
        var mk = struct_get_names(d.mons);
        for (var m = 0; m < array_length(mk) && array_length(d.gq) < 64; m++) {
            if (instance_exists(d.mons[$ mk[m]])) continue;
            miss[$ mk[m]] = true;
            if (d[$ "miss"] == undefined || d.miss[$ mk[m]] != true) continue;
            array_push(d.gq, { o: "gone", m: mk[m] });
            d.gone[$ mk[m]] = true;
            mistrimulti_dg_untrack(d, mk[m]);
        }
        d.miss = miss;
    }
    while (array_length(d.gq) > 0 && mistrimulti_event_backlog() < MISTRIMULTI_DG_BACKLOG) {
        var c = d.gq[0];
        c.run = d.my_run;
        c.f = d.f;
        if (mistrimulti_event_request("dg_act", c) == undefined) break;
        array_delete(d.gq, 0, 1);
    }
}

// Hooks that are not about nodes or monsters

function mistrimulti_dungeon_debug() {
    var d = mistrimulti_dg_state();
    var floors = {};
    var keys = struct_get_names(d.floors);
    for (var i = 0; i < array_length(keys); i++) {
        var fl = d.floors[$ keys[i]];
        floors[$ keys[i]] = { st: fl.st, nodes: array_length(struct_get_names(fl.nodes)), mons: array_length(struct_get_names(fl.mons)), rev: fl.rev };
    }
    return { run: d.run, my_run: d.my_run, f: d.f, sp: d.sp, au: d.au, fol: array_length(struct_get_names(d.fol)), st: d.st, errors: d.errors, hits: d.hits, lost: d.lost,
        shots: array_length(d.pout), ghosts: d.pn, born: d.born,
        mons: array_length(struct_get_names(d.mons)), nodes: array_length(struct_get_names(d.nodes)), pend: array_length(d.pend), floors: floors };
}
