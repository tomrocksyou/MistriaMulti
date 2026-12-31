// Items on the ground

#macro MISTRIMULTI_DR_TABLE 256
#macro MISTRIMULTI_DR_GROUPS 6
#macro MISTRIMULTI_DR_COUNT 999
#macro MISTRIMULTI_DR_PUBLISH_TICKS 120
#macro MISTRIMULTI_DR_PENDING 8
#macro MISTRIMULTI_DR_STREAM_EVENTS 2
#macro MISTRIMULTI_DR_PER_EVENT 2
#macro MISTRIMULTI_DR_RETRY_TICKS 120
#macro MISTRIMULTI_DR_REACH 200
#macro MISTRIMULTI_DR_GIVE_REACH 96
#macro MISTRIMULTI_DR_PARCELS 64
#macro MISTRIMULTI_DR_ADOPT_TICKS 60
#macro MISTRIMULTI_DR_ADOPT_PARTS 8

function mistrimulti_drops_register_events() {
    mistrimulti_event_register("item_drop", { on_request: mistrimulti_drops_drop_request, on_result: mistrimulti_drops_drop_result,
        on_reply: mistrimulti_drops_drop_reply });
    mistrimulti_event_register("item_claim", { on_request: mistrimulti_drops_claim_request, on_result: mistrimulti_drops_claim_result,
        on_reply: mistrimulti_drops_claim_reply });
    mistrimulti_event_register("item_snap", { on_event: mistrimulti_drops_snap_event });
    mistrimulti_event_register("item_day", { on_event: mistrimulti_drops_day_event, on_peer: mistrimulti_drops_peer });
}

// State

function __mistrimulti_dr() {
    var r = __mistrimulti_runtime();
    var dr = r[$ "dr"];
    if (!is_struct(dr) || dr.stream != r.ev.stream) {
        dr = { stream: r.ev.stream, table: {}, ids: [], next: 1, recs: {}, bound: {}, rids: {}, claims: {}, gives: {}, pending: 0, parcels: {},
            snaps: array_create(8, undefined), room: -1, seed: 0, reseed: 0, respawn: 0, day: false, scene_until: -1, moved: 0, stored: [], kept: [] };
        if (r.mode == "host") dr.seed = irandom_range(1, 2147483000);
        r.dr = dr;
    }
    return dr;
}

function __mistrimulti_dr_room() {
    if (!instance_exists(obj_ari) || GRID == undefined || ARI == undefined || CURRENT_LOCATION_ID == LocationId.Dungeon) return -1;
    if (GRID.dyn_index == undefined) return CURRENT_LOCATION_ID;
    var ref = mistrimulti_grid_ref(GRID);
    return is_string(ref) ? ref : -1;
}

function __mistrimulti_dr_shared(loc) {
    return is_string(loc) || (is_real(loc) && loc >= 0);
}

function __mistrimulti_dr_same(a, b) {
    return is_string(a) == is_string(b) && a == b;
}

function __mistrimulti_dr_grid(loc) {
    if (is_string(loc)) return mistrimulti_grid_by_ref(loc);
    return is_real(loc) && loc >= 0 && loc < LocationId.LEN ? GRIDS[loc] : undefined;
}

function __mistrimulti_dr_instances() {
    var list = [];
    with (obj_item) array_push(list, id);
    return list;
}

function __mistrimulti_dr_track(dr, inst, state) {
    var rec = { inst: inst, state: state, wid: 0, born: __mistrimulti_runtime().ticks, rid: "", claim: "", retry: 0, origin: true,
        items: inst.items, loc: __mistrimulti_dr_room(), gone: false, thrown: inst.thrown_by_ari == true };
    dr.recs[$ string(inst)] = rec;
    return rec;
}

// A story gift on the floor is for everybody to see and for the host to save, also right after a scene of this player
function mistrimulti_drops_share_new(before) {
    if (__mistrimulti_runtime().mode != "join" || __mistrimulti_dr_scene() || !__mistrimulti_dr_shared(__mistrimulti_dr_room())) return;
    var dr = __mistrimulti_dr();
    var list = __mistrimulti_dr_instances();
    for (var i = 0; i < array_length(list); i++) {
        if (dr.recs[$ string(list[i])] != undefined) continue;
        var old = false;
        for (var j = 0; j < array_length(before); j++) if (before[j] == list[i]) old = true;
        if (!old) __mistrimulti_dr_track(dr, list[i], "new");
    }
}

function __mistrimulti_dr_untrack(dr, rec) {
    if (rec.wid != 0 && dr.bound[$ string(rec.wid)] == rec.inst) struct_remove(dr.bound, string(rec.wid));
    struct_remove(dr.recs, string(rec.inst));
    if (rec.wid != 0) __mistrimulti_dr_unlost(rec);
    else if (rec.state == "pub") {
        rec.gone = true;
        rec.back = __mistrimulti_dr_unlost(rec);
    }
    else if (rec.state == "new" && __mistrimulti_runtime().mode == "join" && !__mistrimulti_dr_same(__mistrimulti_dr_room(), rec.loc)) {
        rec.back = __mistrimulti_dr_unlost(rec);
        if (rec.back != undefined) {
            rec.gone = true;
            __mistrimulti_dr_publish_left(dr, rec);
        }
    }
}

function __mistrimulti_dr_publish_left(dr, rec) {
    var groups = __mistrimulti_dr_groups({ items: rec.items });
    var rid = groups == undefined ? undefined : mistrimulti_event_request("item_drop", { loc: rec.loc, x: round(rec.back.x), y: round(rec.back.y), g: groups, f: "", inv: rec.thrown });
    if (rid == undefined) {
        __mistrimulti_dr_give_back(rec);
        return;
    }
    rec.state = "pub";
    rec.rid = rid;
    dr.rids[$ rid] = rec;
    dr.pending++;
}

function __mistrimulti_dr_unlost(rec) {
    if (!__mistrimulti_dr_shared(rec.loc) || rec.items == undefined) return undefined;
    var grid = __mistrimulti_dr_grid(rec.loc);
    if (grid == undefined) return undefined;
    var found = undefined;
    var lost = grid.lost_items;
    for (var i = lost.count() - 1; i >= 0; i--) {
        var e = lost.get(i);
        if (is_struct(e) && e[$ "items"] == rec.items) {
            mistrimulti_trace("item", "shared item " + string(rec.wid) + " left with the room: not kept as a lost item", 200);
            found = e;
            lost.remove(i);
        }
    }
    return found;
}

function __mistrimulti_dr_give_back(rec) {
    var e = rec[$ "back"];
    if (e == undefined) return;
    rec.back = undefined;
    if (__mistrimulti_dr_same(__mistrimulti_dr_room(), rec.loc)) {
        var inst = instance_create_layer(e.x, e.y, "Instances", obj_item);
        inst.setup(e.items);
        inst.final_x = e.x;
        inst.final_y = e.y;
        inst.v_counter = 60;
        return;
    }
    // out of that room: back in the bag, a guest's own pile there is gone when it leaves
    var groups = __mistrimulti_runtime().mode == "join" ? __mistrimulti_dr_groups({ items: e.items }) : undefined;
    if (groups != undefined) {
        for (var i = 0; i < array_length(groups); i++) __mistrimulti_ct_player_give(groups[i][0], groups[i][1]);
        mistrimulti_player_record_edited();
        return;
    }
    var grid = __mistrimulti_dr_grid(rec.loc);
    if (grid != undefined) grid.lost_items.push(e);
}

// Entries

function __mistrimulti_dr_entry(e) {
    if (!is_struct(e) || !is_real(e[$ "id"]) || e.id != floor(e.id) || e.id < 1) return undefined;
    var loc = e[$ "loc"];
    if (is_string(loc)) {
        if (string_length(loc) < 4 || string_length(loc) > 16 || string_char_at(loc, 1) != "b") return undefined;
    } else if (!is_real(loc) || loc != floor(loc) || loc < 0 || loc > 255) return undefined;
    if (!is_real(e[$ "x"]) || !is_real(e[$ "y"]) || abs(e.x) > 100000 || abs(e.y) > 100000) return undefined;
    var g = e[$ "g"];
    if (!is_array(g) || array_length(g) < 1 || array_length(g) > MISTRIMULTI_DR_GROUPS) return undefined;
    var groups = [];
    var kind = "";
    var total = 0;
    for (var i = 0; i < array_length(g); i++) {
        var pair = g[i];
        if (!is_array(pair) || array_length(pair) != 2 || !is_real(pair[1]) || pair[1] != floor(pair[1]) || pair[1] < 1) return undefined;
        var it = __mistrimulti_ct_clean(pair[0]);
        if (it == undefined || (kind != "" && it.item_id != kind)) return undefined;
        kind = it.item_id;
        total += pair[1];
        if (total > MISTRIMULTI_DR_COUNT) return undefined;
        array_push(groups, [__mistrimulti_ct_wire(it), pair[1]]);
    }
    var by = e[$ "by"];
    var f = e[$ "f"];
    return { id: e.id, loc: e.loc, x: e.x, y: e.y, g: groups,
        by: is_real(by) && by >= 0 && by < 8 ? by : 0, f: is_string(f) && string_length(f) <= 80 ? f : "" };
}

function __mistrimulti_dr_units(e) {
    var units = [];
    for (var i = 0; i < array_length(e.g); i++) {
        for (var k = 0; k < e.g[i][1]; k++) {
            var live = __mistrimulti_ct_live(e.g[i][0]);
            if (live != undefined) array_push(units, live);
        }
    }
    return units;
}

function __mistrimulti_dr_groups(inst) {
    var groups = [];
    var kind = -1;
    if (inst.items.count() < 1 || inst.items.count() > MISTRIMULTI_DR_COUNT) return undefined;
    for (var i = 0; i < inst.items.count(); i++) {
        var live = inst.items.get(i);
        var it = __mistrimulti_ct_norm(live.serialize());
        if (kind != -1 && live.item_id != kind) return undefined;
        kind = live.item_id;
        var last = array_length(groups) - 1;
        if (last >= 0 && __mistrimulti_ct_item_eq(groups[last][0], it)) {
            groups[last][1] += 1;
        } else {
            if (array_length(groups) >= MISTRIMULTI_DR_GROUPS) return undefined;
            array_push(groups, [it, 1]);
        }
    }
    for (var w = 0; w < array_length(groups); w++) groups[w][0] = __mistrimulti_ct_wire(groups[w][0]);
    return groups;
}

function __mistrimulti_dr_put(dr, e) {
    var key = string(e.id);
    if (!struct_exists(dr.table, key)) array_push(dr.ids, key);
    dr.table[$ key] = e;
}

function __mistrimulti_dr_remove(dr, id) {
    var key = string(id);
    struct_remove(dr.table, key);
    for (var i = 0; i < array_length(dr.ids); i++) {
        if (dr.ids[i] == key) {
            array_delete(dr.ids, i, 1);
            break;
        }
    }
    var inst = dr.bound[$ key];
    struct_remove(dr.bound, key);
    if (inst == undefined) return;
    var rec = dr.recs[$ string(inst)];
    if (rec != undefined && !instance_exists(inst)) __mistrimulti_dr_unlost(rec);
    struct_remove(dr.recs, string(inst));
    mistrimulti_trace("item", "remove shared item " + key + " instance " + string(inst), 200);
    if (instance_exists(inst)) instance_destroy(inst);
}

// The game notes a recipe as owned as soon as its scroll lies there; only who takes it may keep that note
function __mistrimulti_dr_setup(inst, list) {
    var first = list.first();
    var recipe = first.item_id == ItemId.RecipeScroll || first.item_id == ItemId.CraftingScroll ? first[$ "inner_item"] : undefined;
    var had = recipe == undefined ? undefined : ARI.recipes_created[recipe];
    inst.setup(list);
    if (recipe != undefined) ARI.recipes_created[recipe] = had;
}

function __mistrimulti_dr_spawn(dr, e) {
    if (!__mistrimulti_dr_same(__mistrimulti_dr_room(), e.loc)) return;
    var known = dr.bound[$ string(e.id)];
    if (known != undefined && instance_exists(known)) return;
    var units = __mistrimulti_dr_units(e);
    if (array_length(units) == 0) return;
    if (array_length(units) > units[0].prototype.max_stack) return;
    mistrimulti_trace("item", "spawn shared item " + string(e.id) + " at " + string(e.x) + "," + string(e.y) + " loc " + string(e.loc), 200);
    var inst = instance_create_layer(e.x, e.y, "Instances", obj_item);
    __mistrimulti_dr_setup(inst, ListFromArray(units));
    inst.final_x = e.x;
    inst.final_y = e.y;
    inst.v_counter = 60;
    inst.thrown_by_ari = false;
    var rec = __mistrimulti_dr_track(dr, inst, e.f != "" && e.f != __mistrimulti_runtime().uid ? "locked" : "shared");
    rec.wid = e.id;
    rec.origin = false;
    dr.bound[$ string(e.id)] = inst;
}

function __mistrimulti_dr_clear(dr, keep) {
    var names = struct_get_names(dr.recs);
    for (var i = 0; i < array_length(names); i++) {
        var rec = dr.recs[$ names[i]];
        if (rec.wid == 0 && rec.state != "pub") continue;
        if (keep && rec.origin) {
            rec.state = "new";
            rec.wid = 0;
            rec.rid = "";
            rec.claim = "";
            rec.born = __mistrimulti_runtime().ticks;
        } else {
            if (instance_exists(rec.inst)) instance_destroy(rec.inst);
            else __mistrimulti_dr_unlost(rec);
            struct_remove(dr.recs, names[i]);
        }
    }
    dr.table = {};
    dr.ids = [];
    dr.bound = {};
    dr.rids = {};
    dr.claims = {};
    dr.pending = 0;
}

function __mistrimulti_dr_prune(dr, all) {
    var keep = {};
    for (var i = 0; i < array_length(all); i++) keep[$ string(all[i])] = true;
    var ids = __mistrimulti_dr_copy(dr.ids);
    for (var j = 0; j < array_length(ids); j++) {
        if (keep[$ ids[j]] == undefined) __mistrimulti_dr_remove(dr, dr.table[$ ids[j]].id);
    }
}

// Publishing what this game dropped

function __mistrimulti_dr_publish(dr, rec) {
    var inst = rec.inst;
    var groups = __mistrimulti_dr_groups(inst);
    if (groups == undefined) {
        rec.state = "local";
        return;
    }
    var data = { loc: rec.loc, x: round(inst.x), y: round(inst.y), g: groups, f: "", inv: inst.thrown_by_ari == true };
    var rid = mistrimulti_event_request("item_drop", data);
    if (rid == undefined) return;
    inst.thrown_by_ari = false;
    rec.state = "pub";
    rec.rid = rid;
    dr.rids[$ rid] = rec;
    dr.pending++;
}

function __mistrimulti_dr_scene() {
    try { return MIST.is_running() == true; } catch (e) { return false; }
}

function __mistrimulti_dr_scan(dr) {
    var r = __mistrimulti_runtime();
    var room = __mistrimulti_dr_room();
    var list = __mistrimulti_dr_instances();
    var alive = {};
    if (__mistrimulti_dr_scene()) dr.scene_until = r.ticks + 60;
    var scene_drop = r.ticks <= dr.scene_until;
    if (!scene_drop) dr.kept = [];
    for (var i = 0; i < array_length(list); i++) {
        var inst = list[i];
        var key = string(inst);
        alive[$ key] = true;
        var rec = dr.recs[$ key];
        if (rec == undefined) rec = __mistrimulti_dr_track(dr, inst, __mistrimulti_dr_shared(room) && (!scene_drop || __mistrimulti_dr_was_new(dr, inst)) ? "new" : "local");
        if (rec.state == "new" && __mistrimulti_dr_shared(room) && r.mask != 0 && r.ticks - rec.born >= MISTRIMULTI_DR_PUBLISH_TICKS
            && (rec[$ "full"] != true || array_length(dr.ids) < MISTRIMULTI_DR_TABLE)
            && dr.pending < MISTRIMULTI_DR_PENDING && inst.kill_timer == -1 && inst.mist_id == undefined) {
            __mistrimulti_dr_publish(dr, rec);
        }
    }
    var names = struct_get_names(dr.recs);
    for (var j = 0; j < array_length(names); j++) {
        if (alive[$ names[j]] != undefined) continue;
        if (scene_drop && dr.recs[$ names[j]].state == "new") array_push(dr.kept, dr.recs[$ names[j]].items);
        __mistrimulti_dr_untrack(dr, dr.recs[$ names[j]]);
    }
}

// The game puts loose items away for a scene and brings the same lists back after it
function __mistrimulti_dr_was_new(dr, inst) {
    for (var i = 0; i < array_length(dr.kept); i++) if (dr.kept[i] == inst.items) return true;
    return false;
}

function __mistrimulti_dr_enter(dr) {
    var room = __mistrimulti_dr_room();
    if (__mistrimulti_dr_same(room, dr.room) || __mistrimulti_dr_scene()) return;
    dr.room = room;
    dr.moved = __mistrimulti_runtime().ticks;
    if (!__mistrimulti_dr_shared(room)) return;
    for (var i = 0; i < array_length(dr.ids); i++) {
        var e = dr.table[$ dr.ids[i]];
        if (e != undefined) __mistrimulti_dr_spawn(dr, e);
    }
}

// Items lying in a place where a guest is and the host is not

function __mistrimulti_dr_parts(items) {
    var parts = [];
    var part = undefined;
    for (var i = 0; i < items.count(); i++) {
        if (i % items.get(0).prototype.max_stack == 0) {
            if (array_length(parts) >= MISTRIMULTI_DR_ADOPT_PARTS) return undefined;
            part = [];
            array_push(parts, part);
        }
        array_push(part, items.get(i));
    }
    for (var j = 0; j < array_length(parts); j++) {
        parts[j] = __mistrimulti_dr_groups({ items: ListFromArray(parts[j]) });
        if (parts[j] == undefined) return undefined;
    }
    return parts;
}

function __mistrimulti_dr_adopt_from(dr, loc) {
    var grid = __mistrimulti_dr_grid(loc);
    if (grid == undefined || grid[$ "lost_items"] == undefined) return;
    var lost = grid.lost_items;
    for (var i = lost.count() - 1; i >= 0; i--) {
        var at = lost.get(i);
        var parts = __mistrimulti_dr_parts(at.items);
        if (parts == undefined || array_length(parts) == 0) continue;
        if (array_length(dr.ids) + array_length(parts) > MISTRIMULTI_DR_TABLE) continue;
        if (mistrimulti_event_backlog() >= 16 || !mistrimulti_event_can_emit(array_length(parts))) return;
        var made = [];
        for (var j = 0; j < array_length(parts); j++) {
            var e = __mistrimulti_dr_entry({ id: dr.next + j, loc: loc, x: round(at.x), y: round(at.y), g: parts[j], by: 0, f: "" });
            if (e == undefined) break;
            array_push(made, e);
        }
        if (array_length(made) != array_length(parts)) continue;
        lost.remove(i);
        for (var k = 0; k < array_length(made); k++) {
            dr.next++;
            __mistrimulti_dr_put(dr, made[k]);
            mistrimulti_event_emit("item_snap", { e: [made[k]] });
        }
        mistrimulti_trace("item", "shared what lies at " + string(loc) + " for a guest who is there", 200);
    }
}

function __mistrimulti_dr_adopt(dr) {
    var r = __mistrimulti_runtime();
    if (r.mask == 0 || dr.day || dr.pending > 0 || r.ticks - dr.moved < MISTRIMULTI_DR_ADOPT_TICKS || r.ticks % 15 != 0) return;
    var here = __mistrimulti_dr_room();
    for (var slot = 1; slot < 8; slot++) {
        var peer = r.peers[slot];
        if (!is_struct(peer) || peer[$ "active"] != true) continue;
        for (var i = 0; i < array_length(GRIDS); i++) {
            if (i == LocationId.Dungeon || __mistrimulti_dr_same(here, i) || !__mistrimulti_dr_location_ok(peer, i)) continue;
            __mistrimulti_dr_adopt_from(dr, i);
        }
        var all = mistrimulti_buildings();
        for (var b = 0; b < array_length(all); b++) {
            var ref = mistrimulti_building_ref(all[b]);
            if (__mistrimulti_dr_same(here, ref) || peer[$ "room"] != mistrimulti_room_of_building(all[b])) continue;
            __mistrimulti_dr_adopt_from(dr, ref);
        }
    }
}

// The host took a building down: what lay in it goes to the farm, as in the game (obj_farm_plate)
function mistrimulti_drops_building_gone(ref, x, y) {
    var dr = __mistrimulti_dr();
    for (var i = 0; i < array_length(dr.ids); i++) {
        var e = dr.table[$ dr.ids[i]];
        if (e == undefined || !__mistrimulti_dr_same(e.loc, ref)) continue;
        e.loc = LocationId.Farm;
        e.x = x + (i mod 5) * 4 - 8;
        e.y = y + (i mod 3) * 4 - 4;
        __mistrimulti_dr_spawn(dr, e);
        mistrimulti_event_emit("item_snap", { e: [e] });
    }
}

// The save holds the shared items as lost items

function __mistrimulti_dr_store(dr) {
    __mistrimulti_dr_unstore(dr);
    for (var i = 0; i < array_length(dr.ids); i++) {
        var e = dr.table[$ dr.ids[i]];
        var grid = e == undefined ? undefined : __mistrimulti_dr_grid(e.loc);
        if (grid == undefined) continue;
        var kept = { x: e.x, y: e.y, items: ListFromArray(__mistrimulti_dr_units(e)) };
        grid.lost_items.push(kept);
        array_push(dr.stored, { lost: grid.lost_items, items: kept.items });
    }
}

function __mistrimulti_dr_unstore(dr) {
    for (var i = 0; i < array_length(dr.stored); i++) {
        var lost = dr.stored[i].lost;
        for (var j = lost.count() - 1; j >= 0; j--) {
            if (lost.get(j).items == dr.stored[i].items) lost.remove(j);
        }
    }
    dr.stored = [];
}

// Picking up

function mistrimulti_drops_frame() {
    var r = __mistrimulti_runtime();
    if (!r.enabled) return;
    try {
        var dr = __mistrimulti_dr();
        if (array_length(dr.stored) > 0) __mistrimulti_dr_unstore(dr);
        var names = struct_get_names(dr.recs);
        for (var i = 0; i < array_length(names); i++) {
            var rec = dr.recs[$ names[i]];
            if (rec.state == "new" || rec.state == "local") continue;
            if (!instance_exists(rec.inst)) {
                if (!is_array(GRIDS)) continue;
                __mistrimulti_dr_untrack(dr, rec);
                dr.room = -2;
                continue;
            }
            var inst = rec.inst;
            if (inst.kill_timer == -1 || inst.kill_target != obj_ari) continue;
            mistrimulti_trace("item", "cancel pickup of " + string(rec.wid) + " state " + rec.state, 200);
            inst.kill_timer = -1;
            inst.lerping_to_player = false;
            inst.v = 0;
            if (rec.state != "shared" || rec.claim != "" || rec.retry > r.ticks) continue;
            var rid = mistrimulti_event_request("item_claim", { id: rec.wid });
            if (rid != undefined) {
                rec.claim = rid;
                dr.claims[$ rid] = rec;
            }
        }
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_drops", "mistrimulti", "Item pickup failed: " + string(e));
    }
}

function __mistrimulti_dr_grant(groups) {
    if (!is_array(groups)) return;
    for (var i = 0; i < array_length(groups); i++) {
        var it = is_array(groups[i]) && array_length(groups[i]) == 2 ? __mistrimulti_ct_clean(groups[i][0]) : undefined;
        var n = is_array(groups[i]) && array_length(groups[i]) == 2 ? groups[i][1] : 0;
        if (it == undefined || !is_real(n) || n < 1 || n > MISTRIMULTI_DR_COUNT) continue;
        if (it.auto_use == true) {
            for (var k = 0; k < n; k++) use_item_fast(__mistrimulti_ct_live(it));
        } else {
            var live = __mistrimulti_ct_live(it);
            if (live != undefined) ARI.give_item(live, n, true, true, true);
        }
    }
    var r = __mistrimulti_runtime();
    if (r.mode == "join") r.player_last_checkpoint = 0;
}

function __mistrimulti_dr_watch_rooms(dr, r) {
    if (dr[$ "seen"] == undefined) dr.seen = {};
    for (var slot = 1; slot < 8; slot++) {
        var peer = r.peers[slot];
        if (!is_struct(peer) || !is_string(peer[$ "room"])) continue;
        var key = string(slot);
        var was = dr.seen[$ key];
        if (was == undefined || was.uid != peer[$ "uid"]) dr.seen[$ key] = { uid: peer[$ "uid"], room: peer.room, before: undefined, at: 0 };
        else if (was.room != peer.room) {
            was.before = was.room;
            was.room = peer.room;
            was.at = r.ticks;
        }
    }
}

function __mistrimulti_dr_just_left(dr, player, loc) {
    __mistrimulti_dr_watch_rooms(dr, __mistrimulti_runtime());
    var was = dr[$ "seen"] == undefined ? undefined : dr.seen[$ string(player)];
    return was != undefined && was.before != undefined && __mistrimulti_runtime().ticks - was.at < 600
        && __mistrimulti_dr_location_ok({ room: was.before }, loc);
}

function __mistrimulti_dr_location_ok(peer, loc) {
    var room = peer[$ "room"];
    if (is_string(loc)) {
        var b = mistrimulti_building_by_ref(loc);
        return b != undefined && is_string(room) && room == mistrimulti_room_of_building(b);
    }
    var prefix = location_id_to_string(loc) + ":";
    return is_string(room) && string_copy(room, 1, string_length(prefix)) == prefix;
}

function mistrimulti_drops_claim_request(player, data, ctx) {
    var r = __mistrimulti_runtime();
    if (r.mode != "host" || !is_struct(data)) return { ok: false, why: "bad" };
    var dr = __mistrimulti_dr();
    if (is_string(data[$ "w"])) return __mistrimulti_dr_redeem(dr, player, data.w);
    if (!is_real(data[$ "id"])) return { ok: false, why: "bad" };
    var e = dr.table[$ string(data.id)];
    if (e == undefined) return { ok: false, id: data.id, why: "gone" };
    var peer = r.peers[player];
    var uid = r.uid;
    if (player != r.id) {
        if (!is_struct(peer) || peer[$ "active"] != true || !__mistrimulti_dr_location_ok(peer, e.loc)
            || !is_real(peer[$ "x"]) || !is_real(peer[$ "y"]) || point_distance(peer.x, peer.y, e.x, e.y) > MISTRIMULTI_DR_REACH) {
            return { ok: false, id: data.id, why: "away" };
        }
        uid = mistrimulti_peer_uid(player);
    }
    if (e.f != "" && e.f != uid) return { ok: false, id: data.id, why: "locked" };
    __mistrimulti_dr_remove(dr, data.id);
    if (player != r.id) {
        var flows = [];
        for (var i = 0; i < array_length(e.g); i++) array_push(flows, { it: e.g[i][0], n: e.g[i][1] });
        mistrimulti_ct_record_apply(player, flows);
        __mistrimulti_dr_keep(dr, uid, { w: ctx.id, id: data.id, g: e.g });
    }
    return { ok: true, id: data.id, by: player, g: e.g };
}

function __mistrimulti_dr_keep(dr, uid, parcel) {
    if (!is_string(uid)) return;
    var list = dr.parcels[$ uid];
    if (!is_array(list)) {
        list = [];
        dr.parcels[$ uid] = list;
    }
    array_push(list, parcel);
    if (array_length(list) > MISTRIMULTI_DR_PARCELS) array_delete(list, 0, 1);
}

function __mistrimulti_dr_redeem(dr, player, w) {
    var uid = mistrimulti_peer_uid(player);
    var list = is_string(uid) ? dr.parcels[$ uid] : undefined;
    if (is_array(list)) {
        for (var i = 0; i < array_length(list); i++) {
            if (list[i].w != w) continue;
            var parcel = list[i];
            array_delete(list, i, 1);
            return { ok: true, id: parcel.id, by: player, g: parcel.g };
        }
    }
    return { ok: false, why: "none" };
}

function __mistrimulti_dr_claim_done(dr, rid) {
    var rec = dr.claims[$ rid];
    struct_remove(dr.claims, rid);
    if (rec != undefined) rec.claim = "";
    return rec;
}

function __mistrimulti_dr_claim_settled(dr, result, ctx) {
    var id = result[$ "id"];
    if (!is_real(id)) return;
    if (result[$ "ok"] == true) {
        __mistrimulti_dr_remove(dr, id);
        if (ctx.mine) {
            __mistrimulti_dr_claim_done(dr, ctx.id);
            __mistrimulti_dr_grant(result[$ "g"]);
        }
    } else if (ctx.mine) {
        var rec = __mistrimulti_dr_claim_done(dr, ctx.id);
        var why = result[$ "why"];
        if (why == "gone") __mistrimulti_dr_remove(dr, id);
        else if (rec != undefined && why == "locked") rec.state = "locked";
        else if (rec != undefined) rec.retry = __mistrimulti_runtime().ticks + MISTRIMULTI_DR_RETRY_TICKS;
    }
}

function mistrimulti_drops_claim_result(player, result, ctx) {
    if (__mistrimulti_runtime().mode != "join" || player != 0 || !is_struct(result)) return true;
    try { __mistrimulti_dr_claim_settled(__mistrimulti_dr(), result, ctx); }
    catch (e) { mmapi_warn_rate_limited("mistrimulti_drops", "mistrimulti", "An item claim could not be applied: " + string(e)); }
    return true;
}

function mistrimulti_drops_claim_reply(player, result, ctx) {
    var r = __mistrimulti_runtime();
    try {
        var dr = __mistrimulti_dr();
        if (is_struct(result)) {
            if (r.mode == "host") __mistrimulti_dr_claim_settled(dr, result, ctx);
        } else {
            __mistrimulti_dr_claim_done(dr, ctx.id);
            if (ctx.expired && mistrimulti_event_request("item_claim", { w: ctx.id }) == undefined) {
                mmapi_warn_rate_limited("mistrimulti_drops", "mistrimulti", "An item claim answer expired and could not be asked for again.");
            }
        }
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_drops", "mistrimulti", "An item claim could not be settled: " + string(e));
    }
    return true;
}

// Host

function mistrimulti_drops_drop_request(player, data, ctx) {
    var r = __mistrimulti_runtime();
    if (r.mode != "host" || !is_struct(data)) return { ok: false, why: "bad" };
    var dr = __mistrimulti_dr();
    var peer = r.peers[player];
    if (player != r.id && (!is_struct(peer) || peer[$ "active"] != true)) return { ok: false, why: "away" };
    var e = __mistrimulti_dr_entry({ id: dr.next, loc: data[$ "loc"], x: data[$ "x"], y: data[$ "y"], g: data[$ "g"], by: player, f: data[$ "f"] });
    if (e == undefined) return { ok: false, why: "bad" };
    if (array_length(dr.ids) >= MISTRIMULTI_DR_TABLE) return { ok: false, why: "full" };
    if (player != r.id && !__mistrimulti_dr_location_ok(peer, e.loc) && !__mistrimulti_dr_just_left(dr, player, e.loc)) return { ok: false, why: "away" };
    dr.next++;
    __mistrimulti_dr_put(dr, e);
    if (player != r.id) {
        if (data[$ "inv"] == true) {
            var flows = [];
            for (var i = 0; i < array_length(e.g); i++) array_push(flows, { it: e.g[i][0], n: -e.g[i][1] });
            mistrimulti_ct_record_apply(player, flows);
        }
        __mistrimulti_dr_spawn(dr, e);
    }
    return { ok: true, e: e };
}

function __mistrimulti_dr_created(dr, result, ctx) {
    var e = __mistrimulti_dr_entry(result[$ "e"]);
    var rec = ctx.mine ? dr.rids[$ ctx.id] : undefined;
    if (ctx.mine) {
        struct_remove(dr.rids, ctx.id);
        if (rec != undefined) dr.pending = max(dr.pending - 1, 0);
    }
    var give = ctx.mine ? dr.gives[$ ctx.id] : undefined;
    if (give != undefined) struct_remove(dr.gives, ctx.id);
    if (result[$ "ok"] != true || e == undefined) {
        if (rec != undefined) {
            rec.state = "local";
            // "away": the host has not heard yet that this player is back in the room after a hiccup
            if ((result[$ "why"] == "full" || result[$ "why"] == "away") && !rec.gone) {
                if (rec[$ "again"] != true) mistrimulti_player_record_edited();
                rec.again = true;
                rec.full = result.why == "full";
                rec.state = "new";
                rec.rid = "";
                rec.born = __mistrimulti_runtime().ticks;
            }
            __mistrimulti_dr_give_back(rec);
        }
        if (give != undefined) __mistrimulti_ct_player_give(give.it, give.n);
        return;
    }
    if (ctx.mine) mistrimulti_player_record_edited();
    __mistrimulti_dr_put(dr, e);
    if (rec != undefined && rec.gone) {
        rec.wid = e.id;
        __mistrimulti_dr_unlost(rec);
    }
    if (rec != undefined && dr.recs[$ string(rec.inst)] == rec && instance_exists(rec.inst)) {
        var puppet = dr.bound[$ string(e.id)];
        if (puppet != undefined && puppet != rec.inst) {
            struct_remove(dr.recs, string(puppet));
            if (instance_exists(puppet)) instance_destroy(puppet);
        }
        rec.state = e.f != "" && e.f != __mistrimulti_runtime().uid ? "locked" : "shared";
        rec.wid = e.id;
        dr.bound[$ string(e.id)] = rec.inst;
    } else {
        __mistrimulti_dr_spawn(dr, e);
    }
}

function mistrimulti_drops_drop_result(player, result, ctx) {
    if (__mistrimulti_runtime().mode != "join" || player != 0 || !is_struct(result)) return true;
    try { __mistrimulti_dr_created(__mistrimulti_dr(), result, ctx); }
    catch (e) { mmapi_warn_rate_limited("mistrimulti_drops", "mistrimulti", "An item drop could not be applied: " + string(e)); }
    return true;
}

function mistrimulti_drops_drop_reply(player, result, ctx) {
    var r = __mistrimulti_runtime();
    try {
        var dr = __mistrimulti_dr();
        if (is_struct(result)) {
            if (r.mode == "host") __mistrimulti_dr_created(dr, result, ctx);
            return true;
        }
        var rec = dr.rids[$ ctx.id];
        var give = dr.gives[$ ctx.id];
        struct_remove(dr.rids, ctx.id);
        struct_remove(dr.gives, ctx.id);
        if (rec != undefined) dr.pending = max(dr.pending - 1, 0);
        if (ctx.lost) {
            if (rec != undefined && dr.recs[$ string(rec.inst)] == rec) {
                rec.state = "new";
                rec.rid = "";
                rec.born = r.ticks;
            } else if (rec != undefined) __mistrimulti_dr_give_back(rec);
            if (give != undefined) __mistrimulti_ct_player_give(give.it, give.n);
        } else {
            mistrimulti_player_record_edited();
            if (rec != undefined && instance_exists(rec.inst)) instance_destroy(rec.inst);
            else if (rec != undefined && rec.gone) __mistrimulti_dr_unlost(rec);
        }
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_drops", "mistrimulti", "An item drop could not be settled: " + string(e));
    }
    return true;
}

// Gifts

function mistrimulti_drops_give(target) {
    var r = __mistrimulti_runtime();
    var dr = __mistrimulti_dr();
    var room = __mistrimulti_dr_room();
    var peer = is_real(target) && target >= 0 && target < 8 && target != r.id ? r.peers[target] : undefined;
    if (!r.enabled || !__mistrimulti_dr_shared(room) || !is_struct(peer) || peer[$ "active"] != true || !is_string(peer[$ "uid"]) || !__mistrimulti_dr_location_ok(peer, room)) return false;
    var slot = ARI.inventory.slot(ARI.held_item_index);
    if (slot.item == undefined || slot.count < 1 || slot.count > MISTRIMULTI_DR_COUNT) return false;
    var it = __mistrimulti_ct_norm(slot.item.serialize());
    var n = slot.count;
    var rid = mistrimulti_event_request("item_drop", { loc: room, x: round(peer.x), y: round(peer.y), g: [[it, n]], f: peer.uid, inv: true });
    if (rid == undefined) return false;
    slot.remove(n);
    dr.gives[$ rid] = { it: it, n: n };
    return true;
}

function mistrimulti_drops_give_hotkey() {
    var r = __mistrimulti_runtime();
    if (!r.enabled || ARI == undefined || !instance_exists(obj_ari)) return;
    try {
        var best = -1;
        var range = MISTRIMULTI_DR_GIVE_REACH;
        for (var i = 0; i < 8; i++) {
            var p = r.peers[i];
            if (i == r.id || !is_struct(p) || p[$ "active"] != true || p[$ "room"] != mistrimulti_room_key()) continue;
            var d = point_distance(obj_ari.x, obj_ari.y, p.x, p.y);
            if (d <= range) {
                range = d;
                best = i;
            }
        }
        var text = best < 0 || !mistrimulti_drops_give(best) ? "Nobody nearby, or nothing to give." : "Item given.";
        create_notification(ANCHOR.wrap_for_local(text));
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_drops", "mistrimulti", "Giving failed: " + string(e));
    }
}

// Snapshots, days, seeds

function mistrimulti_drops_peer(slot, joined, stream) {
    var r = __mistrimulti_runtime();
    var dr = __mistrimulti_dr();
    if (r.mode == "host") {
        dr.snaps[slot] = joined ? { stream: stream, ids: undefined, pos: 0, first: true } : undefined;
    } else if (slot == 0 && joined && dr[$ "hs"] != stream) {
        __mistrimulti_dr_clear(dr, true);
        dr.hs = stream;
    }
}

function __mistrimulti_dr_copy(list) {
    var out = [];
    for (var i = 0; i < array_length(list); i++) array_push(out, list[i]);
    return out;
}

function __mistrimulti_dr_stream(dr) {
    var budget = MISTRIMULTI_DR_STREAM_EVENTS;
    for (var slot = 1; slot < 8 && budget > 0; slot++) {
        var s = dr.snaps[slot];
        if (!is_struct(s)) continue;
        if (s.first) s.ids = __mistrimulti_dr_copy(dr.ids);
        while (budget > 0 && (s.first || s.pos < array_length(s.ids))) {
            if (mistrimulti_event_backlog() >= 16 || !mistrimulti_event_can_emit(2)) return;
            var batch = [];
            while (array_length(batch) < MISTRIMULTI_DR_PER_EVENT && s.pos < array_length(s.ids)) {
                var e = dr.table[$ s.ids[s.pos]];
                s.pos++;
                if (e != undefined) array_push(batch, e);
            }
            var data = { e: batch, seed: dr.seed };
            if (s.first) {
                data.r = true;
                data.all = [];
                for (var a = 0; a < array_length(s.ids); a++) {
                    if (dr.table[$ s.ids[a]] != undefined) array_push(data.all, dr.table[$ s.ids[a]].id);
                }
            }
            if (!mistrimulti_event_emit("item_snap", data, slot)) {
                dr.snaps[slot] = undefined;
                break;
            }
            s.first = false;
            budget--;
        }
        if (is_struct(dr.snaps[slot]) && !s.first && s.pos >= array_length(s.ids)) dr.snaps[slot] = undefined;
    }
}

function mistrimulti_drops_snap_event(player, data, ctx) {
    var r = __mistrimulti_runtime();
    if (r.mode != "join" || player != 0 || !is_struct(data) || !is_array(data[$ "e"]) || array_length(data.e) > 8) return true;
    try {
        var dr = __mistrimulti_dr();
        if (data[$ "r"] == true) {
            if (dr[$ "hs"] == r.ev.rx[0].s && is_array(data[$ "all"])) __mistrimulti_dr_prune(dr, data.all);
            else __mistrimulti_dr_clear(dr, true);
            dr.hs = r.ev.rx[0].s;
        }
        if (is_real(data[$ "seed"])) dr.seed = data.seed;
        for (var i = 0; i < array_length(data.e); i++) {
            var e = __mistrimulti_dr_entry(data.e[i]);
            if (e == undefined || array_length(dr.ids) >= MISTRIMULTI_DR_TABLE) continue;
            __mistrimulti_dr_put(dr, e);
            __mistrimulti_dr_spawn(dr, e);
        }
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_drops", "mistrimulti", "An item snapshot could not be applied: " + string(e));
    }
    return true;
}

function mistrimulti_drops_new_day(ctx) {
    var r = __mistrimulti_runtime();
    if (!r.enabled || r.mode != "host") return;
    try {
        var dr = __mistrimulti_dr();
        for (var i = 0; i < array_length(dr.ids); i++) {
            var e = dr.table[$ dr.ids[i]];
            var grid = e == undefined ? undefined : __mistrimulti_dr_grid(e.loc);
            if (grid != undefined) grid.lost_items.push({ x: e.x, y: e.y, items: ListFromArray(__mistrimulti_dr_units(e)) });
        }
        __mistrimulti_dr_clear(dr, false);
        dr.seed = irandom_range(1, 2147483000);
        dr.day = !mistrimulti_event_emit("item_day", { seed: dr.seed });
        dr.room = -2;
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_drops", "mistrimulti", "The day change for world items failed: " + string(e));
    }
}

function mistrimulti_drops_day_event(player, data, ctx) {
    var r = __mistrimulti_runtime();
    if (r.mode != "join" || player != 0 || !is_struct(data)) return true;
    try {
        var dr = __mistrimulti_dr();
        __mistrimulti_dr_clear(dr, false);
        if (is_real(data[$ "seed"])) dr.seed = data.seed;
        dr.room = -2;
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_drops", "mistrimulti", "The day change for world items failed: " + string(e));
    }
    return true;
}

function mistrimulti_drops_game_loaded(ctx) {
    var r = __mistrimulti_runtime();
    if (r.mode == "join") r.dr_forget_lost = true;
}

function __mistrimulti_dr_forget_lost() {
    var r = __mistrimulti_runtime();
    if (r[$ "dr_forget_lost"] != true || !is_array(GRIDS)) return;
    r.dr_forget_lost = false;
    try {
        var grids = [];
        for (var i = 0; i < array_length(GRIDS); i++) {
            if (i != LocationId.Dungeon && GRIDS[i] != undefined) array_push(grids, GRIDS[i]);
        }
        var all = mistrimulti_buildings();
        for (var j = 0; j < array_length(all); j++) array_push(grids, DYNAMIC_GRIDS.get(all[j].dyn_index));
        var n = 0;
        // the first room was built before this ran: the game has already laid that room's lost items on the floor
        var dr = __mistrimulti_dr();
        var list = __mistrimulti_dr_instances();
        for (var q = 0; q < array_length(list); q++) {
            var rec = dr.recs[$ string(list[q])];
            if (rec != undefined && rec.wid != 0) continue;
            if (rec != undefined) struct_remove(dr.recs, string(list[q]));
            instance_destroy(list[q]);
            n++;
        }
        for (var k = 0; k < array_length(grids); k++) {
            var lost = grids[k][$ "lost_items"];
            if (lost == undefined) continue;
            for (var m = lost.count() - 1; m >= 0; m--) {
                lost.remove(m);
                n++;
            }
        }
        if (n > 0) mistrimulti_trace("item", "the host's " + string(n) + " lost item(s) in the downloaded world are the host's to share", 10);
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_drops", "mistrimulti", "The host's lost items could not be cleared: " + string(e));
    }
}

function mistrimulti_drops_before_save() {
    var r = __mistrimulti_runtime();
    if (!r.enabled || r.mode != "host") return;
    try {
        var dr = __mistrimulti_dr();
        var names = struct_get_names(dr.recs);
        for (var i = 0; i < array_length(names); i++) {
            var rec = dr.recs[$ names[i]];
            if (rec.wid == 0) continue;
            if (instance_exists(rec.inst)) instance_destroy(rec.inst);
            __mistrimulti_dr_untrack(dr, rec);
        }
        __mistrimulti_dr_store(dr);
        dr.respawn = r.ticks + 30;
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_drops", "mistrimulti", "Items could not be set aside for the save: " + string(e));
    }
}

function __mistrimulti_dr_seed(source) {
    var r = __mistrimulti_runtime();
    if (!r.enabled) return;
    var dr = __mistrimulti_dr();
    if (dr.seed == 0) return;
    random_set_seed(__mistrimulti_ev_hash(MISTRIMULTI_EV_FNV_OFFSET, string(dr.seed) + ":" + source));
    dr.reseed = r.ticks + 6;
}

function __mistrimulti_dr_seed_room() {
    var key = mistrimulti_room_key();
    return key != "" ? key : string(CURRENT_LOCATION_ID);
}

function mistrimulti_drops_treasure(ctx) {
    try { __mistrimulti_dr_seed("chest:" + __mistrimulti_dr_seed_room() + ":" + string(round(ctx.x)) + "," + string(round(ctx.y))); }
    catch (e) { mmapi_warn_rate_limited("mistrimulti_drops", "mistrimulti", "Loot seed failed: " + string(e)); }
}

function mistrimulti_drops_rock(ctx) {
    try {
        if (ctx.result != "rock" || ctx.destroyed != true || ctx.burn == true || ctx.effect_override != undefined) return;
        __mistrimulti_dr_seed("rock:" + __mistrimulti_dr_seed_room() + ":" + string(ctx.node.top_left_x) + "," + string(ctx.node.top_left_y));
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_drops", "mistrimulti", "Loot seed failed: " + string(e));
    }
}

// Tick

function mistrimulti_drops_tick() {
    var r = __mistrimulti_runtime();
    if (!r.enabled) return;
    try {
        var dr = __mistrimulti_dr();
        __mistrimulti_dr_unstore(dr);
        if (dr.reseed > 0 && r.ticks >= dr.reseed) {
            randomize();
            dr.reseed = 0;
        }
        if (dr.respawn > 0 && r.ticks >= dr.respawn) {
            dr.respawn = 0;
            dr.room = -2;
        }
        if (dr.day && mistrimulti_event_emit("item_day", { seed: dr.seed })) dr.day = false;
        if (r.mode == "join") __mistrimulti_dr_forget_lost();
        if (r.mode == "host") __mistrimulti_dr_watch_rooms(dr, r);
        __mistrimulti_dr_scan(dr);
        __mistrimulti_dr_enter(dr);
        if (r.mode == "host") {
            __mistrimulti_dr_adopt(dr);
            __mistrimulti_dr_stream(dr);
        }
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_drops", "mistrimulti", "World item sync failed: " + string(e));
    }
}

function mistrimulti_drops_debug() {
    var dr = __mistrimulti_dr();
    return { entries: array_length(dr.ids), tracked: array_length(struct_get_names(dr.recs)), pending: dr.pending, seed: dr.seed };
}
