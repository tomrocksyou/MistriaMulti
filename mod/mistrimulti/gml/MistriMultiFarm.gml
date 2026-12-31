// Crops, trees and rocks

#macro MISTRIMULTI_FARM_CHUNK 8
#macro MISTRIMULTI_FARM_HASH 1000000007
#macro MISTRIMULTI_FARM_SCAN_CURRENT 1500
#macro MISTRIMULTI_FARM_SCAN_OTHER 300
#macro MISTRIMULTI_FARM_SCAN_FAST 4000
#macro MISTRIMULTI_FARM_SCAN_TICK 6000
#macro MISTRIMULTI_FARM_BATCH 40
#macro MISTRIMULTI_FARM_PENDING 6000
#macro MISTRIMULTI_FARM_BACKLOG 24
#macro MISTRIMULTI_FARM_REACH 128
#macro MISTRIMULTI_FARM_SOW 208
#macro MISTRIMULTI_FARM_PLACE 1024
#macro MISTRIMULTI_FARM_RECONCILE 1200
#macro MISTRIMULTI_FARM_EDITS 16
#macro MISTRIMULTI_FARM_ERRORS 40
#macro MISTRIMULTI_FARM_TRIES 3
#macro MISTRIMULTI_FARM_KIND_TRIES 10
#macro MISTRIMULTI_FARM_EASE 3600
#macro MISTRIMULTI_FARM_PAUSE 18000
#macro MISTRIMULTI_FARM_PRESS 20
#macro MISTRIMULTI_FARM_TRAIL 600
#macro MISTRIMULTI_FARM_TRAIL_STEP 10

// Registration

function mistrimulti_farm_register_events() {
    mistrimulti_event_register("farm_act", { on_request: mistrimulti_farm_request, on_result: mistrimulti_farm_result,
        on_reply: mistrimulti_farm_reply });
    mistrimulti_event_register("farm_delta", { on_event: mistrimulti_farm_delta_event });
    mistrimulti_event_register("farm_digest", { on_event: mistrimulti_farm_digest_event });
    mistrimulti_event_register("farm_chunk", { on_event: mistrimulti_farm_chunk_event });
    mistrimulti_event_register("farm_want", { on_event: mistrimulti_farm_want_event });
    mistrimulti_event_register("farm_hello", { on_event: mistrimulti_farm_hello_event, on_peer: mistrimulti_farm_peer,
        on_gap: mistrimulti_farm_gap });
}

function mistrimulti_farm_register_hooks() {
    mmapi_filter("tool.targets", mistrimulti_farm_tool_targets);
    mmapi_override("object.interact", mistrimulti_farm_interact);
    mmapi_on("game.new_day", mistrimulti_farm_new_day);
}

// State

function mistrimulti_farm_state() {
    var r = __mistrimulti_runtime();
    if (!is_struct(r[$ "farm"])) {
        r.farm = { ids: undefined, locs: {}, errors: 0, bypass: 0, tick: 0, rotate: 0, idle: true,
            swing: {}, swing_at: -100, press: {}, pending: {}, pending_keys: [], full: false, jobs: [], chunks: [],
            hello: false, day_left: 0, day_flag: false, next_digest: 0, here: "", known: "",
            trail: [[], [], [], [], [], [], [], []],
            stream: "", off: false, off_at: 0, eased: 0, told: false, bad: {}, bad_n: 0, late: false };
    }
    return r.farm;
}

function mistrimulti_farm_location_ids(f) {
    if (f.ids != undefined) return f.ids;
    var ids = [real(LocationId.Farm)];
    if (LOCATIONS != undefined) {
        for (var i = 0; i < LocationId.LEN; i++) {
            var loc = LOCATIONS[i];
            if (i == LocationId.Farm || i == LocationId.Dungeon || !is_struct(loc) || loc.serializable != true) continue;
            // PriestessQuarters: the magic key is planted there
            if ((is_real(loc.forageables) && loc.forageables > 0) || (is_real(loc.dig_sites) && loc.dig_sites > 0)
                || loc[$ "reset_every_night"] == true
                || i == LocationId.PriestessQuarters) array_push(ids, i);
        }
    }
    f.ids = ids;
    return ids;
}

function mistrimulti_farm_refs(f) {
    var refs = [];
    var ids = mistrimulti_farm_location_ids(f);
    for (var i = 0; i < array_length(ids); i++) array_push(refs, ids[i]);
    var inside = mistrimulti_building_refs();
    for (var j = 0; j < array_length(inside); j++) array_push(refs, inside[j]);
    return refs;
}

function mistrimulti_farm_ok(f) {
    return !f.off && GRIDS != undefined;
}

function mistrimulti_farm_fail(f, e, key = undefined) {
    mmapi_warn_rate_limited("mistrimulti_farm", "mistrimulti", "A farm update failed: " + string(e));
    if (key != undefined) {
        f.bad_n++;
        f.bad[$ key] = (f.bad[$ key] ?? 0) + 1;
        if (f.bad[$ key] > MISTRIMULTI_FARM_TRIES) return;
    }
    f.errors++;
    if (f.off || f.errors < MISTRIMULTI_FARM_ERRORS) return;
    f.off = true;
    f.off_at = __mistrimulti_runtime().ticks;
    if (f.told) return;
    f.told = true;
    try { create_notification(ANCHOR.wrap_for_local("Sharing crops, trees and rocks has a problem and is paused. It starts again in about 5 minutes.")); }
    catch (e2) {}
}

function mistrimulti_farm_spot(ls, x, y) {
    return string(ls.ref) + ":" + string(x) + ":" + string(y);
}

function mistrimulti_farm_gave_up(f, spot, kind) {
    return f.bad_n > 0 && ((f.bad[$ spot] ?? 0) >= MISTRIMULTI_FARM_TRIES || (f.bad[$ "kind:" + kind] ?? 0) >= MISTRIMULTI_FARM_KIND_TRIES);
}

function mistrimulti_farm_skipped(ls, ni) {
    for (var i = 0; i < array_length(ls.skip); i++) if (ls.skip[i] == ni) return true;
    return false;
}

function mistrimulti_farm_wake(r, f) {
    var was = f.off;
    f.errors = 0;
    f.off = false;
    f.eased = r.ticks;
    if (!was || r.mode == "host") return;
    var names = struct_get_names(f.locs);
    for (var i = 0; i < array_length(names); i++) {
        var ls = f.locs[$ names[i]];
        ls.cursor = 0;
        ls.fast = true;
        ls.silent = true;
        ls.seeded = false;
        ls.edits = [];
    }
    mistrimulti_farm_forget_requests(f);
}

function mistrimulti_farm_fresh(r, f) {
    f.bad = {};
    f.bad_n = 0;
    f.told = false;
    var names = struct_get_names(f.locs);
    for (var i = 0; i < array_length(names); i++) {
        f.locs[$ names[i]].skip = [];
        f.locs[$ names[i]].tries = {};
    }
    mistrimulti_farm_wake(r, f);
}

function mistrimulti_farm_ease(r, f) {
    if (f.stream != r.ev.stream) {
        f.stream = r.ev.stream;
        // nothing still waiting from the last world belongs in this one
        f.pending = {};
        f.pending_keys = [];
        f.full = false;
        f.jobs = [];
        f.chunks = [];
        mistrimulti_farm_fresh(r, f);
    } else if (f.off) {
        if (r.ticks - f.off_at >= MISTRIMULTI_FARM_PAUSE) mistrimulti_farm_wake(r, f);
    } else if (r.ticks - f.eased >= MISTRIMULTI_FARM_EASE) {
        f.eased = r.ticks;
        f.errors = max(f.errors - 1, 0);
    }
}

function mistrimulti_farm_int(v) {
    return is_real(v) && v == floor(v) && abs(v) <= 1000000;
}

function mistrimulti_farm_grid(f, ref) {
    if (GRIDS == undefined) return undefined;
    if (is_string(ref)) return mistrimulti_grid_by_ref(ref);
    if (!is_real(ref) || ref != floor(ref)) return undefined;
    var ids = mistrimulti_farm_location_ids(f);
    var known = false;
    for (var i = 0; i < array_length(ids); i++) if (ids[i] == ref) known = true;
    if (!known) return undefined;
    var grid = GRIDS[ref];
    return grid == undefined || grid.dyn_index != undefined ? undefined : grid;
}

function mistrimulti_farm_loc(id) {
    var f = mistrimulti_farm_state();
    var grid = mistrimulti_farm_grid(f, id);
    if (grid == undefined) return undefined;
    var ls = f.locs[$ string(id)];
    if (!is_struct(ls) || grid[$ "mm_farm"] != ls.token) {
        var w = grid.dims.x;
        var h = grid.dims.y;
        var cw = (w + MISTRIMULTI_FARM_CHUNK - 1) div MISTRIMULTI_FARM_CHUNK;
        var ch = (h + MISTRIMULTI_FARM_CHUNK - 1) div MISTRIMULTI_FARM_CHUNK;
        var token = string(id) + "-" + string(get_timer());
        grid.mm_farm = token;
        ls = { id: grid.location_id, ref: id, token: token, grid: grid, w: w, h: h, cw: cw, ch: ch, sig: array_create(w * h, 0),
            kind: array_create(w * h, 0), cs: array_create(cw * ch, 0), cm: array_create(cw * ch, 0), cursor: 0, seeded: false, silent: true,
            fast: true, day: false, edits: [], want: [], asked: {}, digests: [], seen: {}, skip: [], tries: {}, dyn: grid.dyn_index != undefined };
        f.locs[$ string(id)] = ls;
    }
    return ls;
}

function mistrimulti_farm_viewing(ls) {
    return ls.grid.is_setup && mistrimulti_farm_current(ls);
}

function mistrimulti_farm_current(ls) {
    return GRID != undefined && GRID[$ "mm_farm"] == ls.token;
}

// A scene clears its own stage; nothing is put back or added there until it is over
function mistrimulti_farm_scene(ls = undefined) {
    if (ls != undefined && !mistrimulti_farm_current(ls)) return false;
    try { if (MIST.is_running() != true) return false; } catch (e) { return false; }
    if (ls != undefined) mistrimulti_farm_state().late = true;
    return true;
}

function mistrimulti_farm_acted(ls) {
    try { return mistrimulti_farm_current(ls) && MIST.is_running() == true && MIST.active_cutscene[$ "id"] != "crafting"; } catch (e) { return false; }
}

function mistrimulti_farm_loc_here() {
    if (GRID == undefined) return undefined;
    var ref = GRID.dyn_index == undefined ? CURRENT_LOCATION_ID : mistrimulti_grid_ref(GRID);
    return ref == undefined ? undefined : mistrimulti_farm_loc(ref);
}

// Nodes

function mistrimulti_farm_proto_syncable(id) {
    var proto = NODE_PROTOTYPES[id];
    switch (object_id_to_object_category(id)) {
        case ObjectCategory.Crop:
        case ObjectCategory.Tree:
        case ObjectCategory.Stump:
        case ObjectCategory.Rock:
        case ObjectCategory.Grass:
        case ObjectCategory.Bush:
        case ObjectCategory.DigSite:
            return true;
        case ObjectCategory.Furniture:
            return proto.fence == true || proto.sprinkler != undefined;
        case ObjectCategory.Breakable:
            return proto[$ "chest"] == undefined;
    }
    return false;
}

function mistrimulti_farm_even(cat) {
    return cat == ObjectCategory.Crop || cat == ObjectCategory.Tree || cat == ObjectCategory.Stump
        || cat == ObjectCategory.Rock || cat == ObjectCategory.DigSite || cat == ObjectCategory.Breakable;
}

function mistrimulti_farm_value_count(cat) {
    switch (cat) {
        case ObjectCategory.Crop: return 5;
        case ObjectCategory.Tree: return 6;
        case ObjectCategory.Grass: return 5;
        case ObjectCategory.Stump:
        case ObjectCategory.Rock:
        case ObjectCategory.Breakable:
        case ObjectCategory.Furniture:
            return 2;
    }
    return 1;
}

function mistrimulti_farm_sig_count(cat) {
    if (cat == ObjectCategory.Grass) return 4;
    if (cat == ObjectCategory.DigSite) return 0;
    return mistrimulti_farm_value_count(cat);
}

function mistrimulti_farm_num(v) {
    var t = typeof(v);
    return t == "number" || t == "int64" ? clamp(round(real(v)), -1000000, 1000000) : 0;
}

function mistrimulti_farm_values(cat, node) {
    switch (cat) {
        case ObjectCategory.Crop:
            return [mistrimulti_farm_num(node[$ "ctx"]), mistrimulti_farm_num(node[$ "stage"]),
                mistrimulti_farm_num(node[$ "day_count"]), node[$ "regrow_cycle"] == true ? 1 : 0,
                is_real(node[$ "managed_timer"]) ? mistrimulti_farm_num(node.managed_timer) : -1];
        case ObjectCategory.Tree:
            return [mistrimulti_farm_num(node[$ "stage"]), mistrimulti_farm_num(node[$ "day_count"]),
                mistrimulti_farm_num(node[$ "hitpoints"]), mistrimulti_farm_num(node[$ "fruiting_days"]),
                node[$ "has_fruit"] == true ? 1 : 0, mistrimulti_farm_num((node[$ "variant_idx"] ?? 0) * 100)];
        case ObjectCategory.Stump:
        case ObjectCategory.Rock:
        case ObjectCategory.Breakable:
            return [mistrimulti_farm_num(node[$ "hitpoints"]), mistrimulti_farm_num((node[$ "variant_idx"] ?? 0) * 100)];
        case ObjectCategory.Grass:
            return [mistrimulti_farm_num((node[$ "variant_idx"] ?? 0) * 100), mistrimulti_farm_num(node[$ "offset_x"]),
                mistrimulti_farm_num(node[$ "offset_y"]), node[$ "stunt_growth"] == true ? 1 : 0,
                mistrimulti_farm_num(node[$ "day_count"])];
        case ObjectCategory.Furniture:
            var out = [mistrimulti_farm_num(node[$ "cardinal_index"]), mistrimulti_farm_num(node[$ "essence_supply"])];
            // a third value only for a quality fence or sprinkler
            if (node[$ "infusion"] == "quality") array_push(out, 1);
            return out;
    }
    return [mistrimulti_farm_num(node[$ "day_count"])];
}

function mistrimulti_farm_set_values(grid, node, cat, v) {
    switch (cat) {
        case ObjectCategory.Crop:
            node.ctx = v[0];
            node.stage = v[1];
            node.day_count = v[2];
            node.regrow_cycle = v[3] != 0;
            node.managed_timer = v[4] < 0 ? undefined : v[4];
            break;
        case ObjectCategory.Tree:
            node.stage = v[0];
            node.day_count = v[1];
            node.hitpoints = v[2];
            node.fruiting_days = v[3];
            node.has_fruit = v[4] != 0;
            node.variant_idx = v[5] / 100;
            for (var xx = 2; xx < 4; xx++) {
                for (var yy = 2; yy < 4; yy++) set_collision_on_node(grid, node.top_left_x + xx, node.top_left_y + yy, node.stage == 0);
            }
            break;
        case ObjectCategory.Stump:
        case ObjectCategory.Rock:
        case ObjectCategory.Breakable:
            node.hitpoints = v[0];
            node.variant_idx = v[1] / 100;
            break;
        case ObjectCategory.Grass:
            node.variant_idx = v[0] / 100;
            node.offset_x = v[1];
            node.offset_y = v[2];
            node.stunt_growth = v[3] != 0;
            node.day_count = v[4];
            break;
        case ObjectCategory.Furniture:
            if (node[$ "essence_supply"] != undefined) node.essence_supply = v[1];
            break;
        default:
            node.day_count = v[0];
    }
}

function mistrimulti_farm_record(node) {
    var rec = [object_id_to_string(node.object_id), node.top_left_x, node.top_left_y];
    var v = mistrimulti_farm_values(object_id_to_object_category(node.object_id), node);
    for (var i = 0; i < array_length(v); i++) array_push(rec, v[i]);
    return rec;
}

function mistrimulti_farm_signature(node) {
    var cat = object_id_to_object_category(node.object_id);
    var v = mistrimulti_farm_values(cat, node);
    var h = (node.object_id + 1) mod MISTRIMULTI_FARM_HASH;
    h = (h * 131 + node.top_left_x) mod MISTRIMULTI_FARM_HASH;
    h = (h * 131 + node.top_left_y) mod MISTRIMULTI_FARM_HASH;
    var n = mistrimulti_farm_sig_count(cat);
    for (var i = 0; i < n; i++) h = (h * 131 + v[i] + 1000003) mod MISTRIMULTI_FARM_HASH;
    return h + 1;
}

function mistrimulti_farm_probe_dx(id) {
    return object_id_to_object_category(id) == ObjectCategory.Tree ? 2 : 0;
}

function mistrimulti_farm_node_at(grid, ni) {
    if (grid.node_object_id[ni] == undefined) return undefined;
    var node = grid.node_parent[ni];
    if (!is_struct(node)) return undefined;
    if (node.top_left_x + mistrimulti_farm_probe_dx(node.object_id) != ni mod grid.dims.x || node.top_left_y != ni div grid.dims.x) return undefined;
    return mistrimulti_farm_proto_syncable(node.object_id) ? node : undefined;
}

function mistrimulti_farm_cell(ls, x, y) {
    if (!mistrimulti_farm_int(x) || !mistrimulti_farm_int(y) || x < 0 || y < 0 || x >= ls.w || y >= ls.h) return undefined;
    return y * ls.w + x;
}

function mistrimulti_farm_slot(ls, id, x, y) {
    return mistrimulti_farm_cell(ls, x + mistrimulti_farm_probe_dx(id), y);
}

function mistrimulti_farm_find(ls, x, y) {
    for (var dx = 0; dx <= 2; dx += 2) {
        var ni = mistrimulti_farm_cell(ls, x + dx, y);
        var node = ni == undefined ? undefined : mistrimulti_farm_node_at(ls.grid, ni);
        if (node != undefined && node.top_left_x == x && node.top_left_y == y) return node;
    }
    return undefined;
}

function mistrimulti_farm_check(ls, rec) {
    if (!is_array(rec) || array_length(rec) < 3 || !is_string(rec[0]) || !mistrimulti_farm_int(rec[1]) || !mistrimulti_farm_int(rec[2])) return undefined;
    var id = try_string_to_object_id(rec[0]);
    if (id == undefined || !mistrimulti_farm_proto_syncable(id) || mistrimulti_farm_slot(ls, id, rec[1], rec[2]) == undefined) return undefined;
    var cat = object_id_to_object_category(id);
    var extra = array_length(rec) - 3 - mistrimulti_farm_value_count(cat);
    if (extra != 0 && !(extra == 1 && cat == ObjectCategory.Furniture)) return undefined;
    if (mistrimulti_farm_even(cat) && (rec[1] mod 2 != 0 || rec[2] mod 2 != 0)) return undefined;
    for (var i = 3; i < array_length(rec); i++) if (!mistrimulti_farm_int(rec[i])) return undefined;
    return id;
}

// The per-location signature arrays

// The plain sum of a block stays the same when two nodes swap their kind or state: a second sum of this finds it.
function mistrimulti_farm_mix(sig) {
    return (sig * (sig mod 65521 + 1)) mod MISTRIMULTI_FARM_HASH;
}

function mistrimulti_farm_set(ls, ni, sig, cat) {
    var old = ls.sig[ni];
    if (old != sig) {
        var c = ((ni div ls.w) div MISTRIMULTI_FARM_CHUNK) * ls.cw + ((ni mod ls.w) div MISTRIMULTI_FARM_CHUNK);
        ls.cs[c] = (ls.cs[c] + MISTRIMULTI_FARM_HASH - old + sig) mod MISTRIMULTI_FARM_HASH;
        ls.cm[c] = (ls.cm[c] + MISTRIMULTI_FARM_HASH - mistrimulti_farm_mix(old) + mistrimulti_farm_mix(sig)) mod MISTRIMULTI_FARM_HASH;
        ls.sig[ni] = sig;
    }
    ls.kind[ni] = sig == 0 ? 0 : cat + 1;
}

function mistrimulti_farm_refresh(ls, ni) {
    var node = mistrimulti_farm_node_at(ls.grid, ni);
    if (node == undefined) mistrimulti_farm_set(ls, ni, 0, -1);
    else mistrimulti_farm_set(ls, ni, mistrimulti_farm_signature(node), object_id_to_object_category(node.object_id));
    return node;
}

function mistrimulti_farm_seen(ref, x, y) {
    if (!mistrimulti_farm_ok(mistrimulti_farm_state())) return;
    var ls = mistrimulti_farm_loc(ref);
    var ni = ls == undefined ? undefined : mistrimulti_farm_cell(ls, x, y);
    if (ni != undefined) mistrimulti_farm_refresh(ls, ni);
}

function mistrimulti_farm_note_local(ls, ni) {
    if (ls.silent || __mistrimulti_runtime().mode != "join") return;
    var node = mistrimulti_farm_node_at(ls.grid, ni);
    var cur = node == undefined ? 0 : mistrimulti_farm_signature(node);
    if (cur == ls.sig[ni]) return;
    var was = ls.kind[ni];
    var old = ls.sig[ni];
    mistrimulti_farm_set(ls, ni, cur, node == undefined ? -1 : object_id_to_object_category(node.object_id));
    mistrimulti_farm_guest_change(ls, ni, was, node, old);
}

function mistrimulti_farm_erase(ls, ni) {
    if (mistrimulti_farm_skipped(ls, ni)) return false;
    mistrimulti_farm_note_local(ls, ni);
    var node = mistrimulti_farm_node_at(ls.grid, ni);
    if (node == undefined) return false;
    erase_object_node_by_parent(ls.grid, node);
    mistrimulti_farm_set(ls, ni, 0, -1);
    return true;
}

function mistrimulti_farm_redraw(ls, node) {
    if (!mistrimulti_farm_viewing(ls)) return;
    erase_object_renderer(node);
    ls.grid.initialize_node_renderer(node);
}

// Writing nodes

function mistrimulti_farm_rotation(id, cardinal_index) {
    var cs = NODE_PROTOTYPES[id].cardinals;
    for (var j = 0; j < array_length(cs); j++) if (cs[j] == cardinal_index) return j;
    return 0;
}

function mistrimulti_node_size(id) {
    var size = NODE_PROTOTYPES[id][$ "size"];
    if (!is_struct(size) || !is_real(size[$ "x"]) || !is_real(size[$ "y"])) return { x: 2, y: 2 };
    return size;
}

function mistrimulti_farm_clear(ls, id, x, y) {
    var cat = object_id_to_object_category(id);
    if (cat == ObjectCategory.Furniture) return;
    var size = mistrimulti_node_size(id);
    var sx = cat == ObjectCategory.Tree ? 6 : size.x;
    var sy = cat == ObjectCategory.Tree ? 6 : size.y;
    for (var xx = 0; xx < sx; xx++) {
        for (var yy = 0; yy < sy; yy++) {
            if (cat == ObjectCategory.Tree && (xx < 2 || xx > 3) && (yy < 2 || yy > 3)) continue;
            var ni = mistrimulti_farm_cell(ls, x + xx, y + yy);
            if (ni == undefined || ls.grid.node_object_id[ni] == undefined) continue;
            var blocker = ls.grid.node_parent[ni];
            if (is_struct(blocker) && mistrimulti_farm_proto_syncable(blocker.object_id)) {
                var anchor = mistrimulti_farm_slot(ls, blocker.object_id, blocker.top_left_x, blocker.top_left_y);
                if (anchor != undefined) mistrimulti_farm_erase(ls, anchor);
            }
        }
    }
}

function mistrimulti_farm_apply(ls, rec, fresh, shake=false) {
    var f = mistrimulti_farm_state();
    var spot = undefined;
    try {
        var id = mistrimulti_farm_check(ls, rec);
        if (id == undefined) return undefined;
        spot = rec[0] + ":" + mistrimulti_farm_spot(ls, rec[1], rec[2]);
        if (mistrimulti_farm_gave_up(f, spot, rec[0])) return undefined;
        var cat = object_id_to_object_category(id);
        var ni = mistrimulti_farm_slot(ls, id, rec[1], rec[2]);
        var v = [];
        for (var i = 3; i < array_length(rec); i++) array_push(v, rec[i]);
        mistrimulti_farm_note_local(ls, ni);
        var node = mistrimulti_farm_node_at(ls.grid, ni);
        var was = node;
        var same = node != undefined && node.object_id == id
            && (cat != ObjectCategory.Furniture || node.cardinal_index == v[0]);
        var before = same ? mistrimulti_farm_signature(node) : 0;
        var hp = same ? node[$ "hitpoints"] : undefined;
        if (!same) {
            if (node != undefined) mistrimulti_farm_erase(ls, ni);
            mistrimulti_farm_clear(ls, id, rec[1], rec[2]);
            var ctx = undefined;
            if (cat == ObjectCategory.Crop) ctx = fresh ? 0 : v[0];
            else if (cat == ObjectCategory.Furniture) ctx = mistrimulti_farm_rotation(id, v[0]);
            node = ls.grid.write_node_without_initializing(rec[1], rec[2], id, ctx);
            if (node == undefined) {
                mistrimulti_farm_refresh(ls, ni);
                return undefined;
            }
        }
        if (!fresh) mistrimulti_farm_set_values(ls.grid, node, cat, v);
        // writing a node clears its infusion
        if (cat == ObjectCategory.Furniture && array_length(v) > 2) node.infusion = "quality";
        if (!same || mistrimulti_farm_signature(node) != before) mistrimulti_farm_redraw(ls, node);
        // a running Growth spell still holds the old weed and will take this picture away with it
        if (!same && cat == ObjectCategory.Grass && was != undefined && object_id_to_object_category(was.object_id) == cat) was.renderer = node.renderer;
        if (shake && same) mistrimulti_farm_hit_shake(ls, node, cat, hp);
        mistrimulti_farm_refresh(ls, ni);
        return node;
    } catch (e) {
        if (spot != undefined) f.bad[$ "kind:" + rec[0]] = (f.bad[$ "kind:" + rec[0]] ?? 0) + 1;
        mistrimulti_farm_fail(f, e, spot);
        return undefined;
    }
}

function mistrimulti_farm_hit_shake(ls, node, cat, hp_before) {
    var hp = node[$ "hitpoints"];
    if (!is_real(hp_before) || !is_real(hp) || hp >= hp_before || hp <= 0 || !mistrimulti_farm_viewing(ls)) return;
    var renderer = node[$ "renderer"];
    if (renderer == undefined || !instance_exists(renderer)) return;
    try {
        if (cat == ObjectCategory.Tree) rot_traumatize(renderer, fiddle_get("tool_fx/chop").damaged.tree[node.stage].node_trauma);
        else if (cat == ObjectCategory.Stump) traumatize(renderer, fiddle_get("tool_fx/chop").damaged.node_trauma);
        else if (cat == ObjectCategory.Rock) traumatize(renderer, fiddle_get("tool_fx/pick").damaged.node_trauma);
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_farm_shake", "mistrimulti", "Hit animation failed: " + string(e));
    }
}

function mistrimulti_farm_apply_change(data) {
    var ls = mistrimulti_farm_loc(data[$ "l"]);
    if (ls == undefined) return;
    var g = data[$ "g"];
    if (is_array(g)) {
        for (var i = 0; i < min(array_length(g), 64); i++) {
            var cell = g[i];
            var ni = is_array(cell) && array_length(cell) == 2 ? mistrimulti_farm_cell(ls, cell[0], cell[1]) : undefined;
            if (ni != undefined) mistrimulti_farm_erase(ls, ni);
        }
    }
    var n = data[$ "n"];
    if (is_array(n) && array_length(n) > 0 && !mistrimulti_farm_scene(ls)) {
        for (var j = 0; j < min(array_length(n), 64); j++) mistrimulti_farm_apply(ls, n[j], false, true);
    }
}

// The scanner

function mistrimulti_farm_scan(r, f, ls, budget) {
    var grid = ls.grid;
    var total = ls.w * ls.h;
    var host = r.mode == "host";
    var done = 0;
    budget = min(budget, total);
    while (done < budget && !f.off && !(host && f.full)) {
        var from = ls.cursor;
        var to = min(from + min(budget - done, 256), total);
        var ni = from;
        try {
            for (ni = from; ni < to; ni++) {
                if (ls.sig[ni] == 0 && grid.node_object_id[ni] == undefined) continue;
                if (array_length(ls.skip) > 0 && mistrimulti_farm_skipped(ls, ni)) continue;
                var node = mistrimulti_farm_node_at(grid, ni);
                var cur = node == undefined ? 0 : mistrimulti_farm_signature(node);
                if (cur == ls.sig[ni]) continue;
                var was = ls.kind[ni];
                var old = ls.sig[ni];
                mistrimulti_farm_set(ls, ni, cur, node == undefined ? -1 : object_id_to_object_category(node.object_id));
                if (ls.silent) continue;
                if (was == 0 && node != undefined && ls.kind[ni] == ObjectCategory.Crop + 1 && node[$ "ctx"] == 0) mistrimulti_terrain_sown(grid, ni mod ls.w, ni div ls.w);
                if (host) mistrimulti_farm_publish(f, ls, ni, node);
                else mistrimulti_farm_guest_change(ls, ni, was, node, old);
            }
        } catch (e) {
            to = ni + 1;
            array_push(ls.skip, ni);
            mistrimulti_farm_fail(f, e);
        }
        done += to - from;
        ls.cursor = to;
        if (to >= total) {
            ls.cursor = 0;
            mistrimulti_farm_wrapped(f, ls);
        }
    }
    return done;
}

function mistrimulti_farm_wrapped(f, ls) {
    ls.silent = false;
    ls.seeded = true;
    ls.fast = false;
    if (ls.day) {
        ls.day = false;
        f.day_left = max(f.day_left - 1, 0);
    }
}

function mistrimulti_farm_scan_all(r, f) {
    var ids = mistrimulti_farm_refs(f);
    var count = array_length(ids);
    var left = MISTRIMULTI_FARM_SCAN_TICK;
    var current = -1;
    for (var i = 0; i < count; i++) {
        var seen = mistrimulti_farm_loc(ids[i]);
        if (seen != undefined && mistrimulti_farm_current(seen)) current = i;
    }
    if (current >= 0) {
        var here = mistrimulti_farm_loc(ids[current]);
        if (here != undefined) left -= mistrimulti_farm_scan(r, f, here, here.fast ? MISTRIMULTI_FARM_SCAN_FAST : MISTRIMULTI_FARM_SCAN_CURRENT);
    }
    for (var k = 0; k < count && left > 0; k++) {
        var j = (f.rotate + k) mod count;
        if (j == current) continue;
        var ls = mistrimulti_farm_loc(ids[j]);
        if (ls == undefined) continue;
        left -= mistrimulti_farm_scan(r, f, ls, min(left, ls.fast ? MISTRIMULTI_FARM_SCAN_FAST : MISTRIMULTI_FARM_SCAN_OTHER));
    }
    f.rotate = count > 0 ? (f.rotate + 1) mod count : 0;
}

// Host

function mistrimulti_farm_publish(f, ls, ni, node) {
    var key = string(ls.ref) + ":" + string(ni);
    var entry = node == undefined ? { l: ls.ref, g: [ni mod ls.w, ni div ls.w] } : { l: ls.ref, n: mistrimulti_farm_record(node) };
    if (!struct_exists(f.pending, key)) array_push(f.pending_keys, key);
    f.pending[$ key] = entry;
    f.full = array_length(f.pending_keys) >= MISTRIMULTI_FARM_PENDING;
}

function mistrimulti_farm_flush(f) {
    while (array_length(f.pending_keys) > 0 && mistrimulti_event_backlog() < MISTRIMULTI_FARM_BACKLOG && mistrimulti_event_can_emit(2)) {
        var loc = f.pending[$ f.pending_keys[0]].l;
        var data = { l: loc, n: [], g: [] };
        var taken = 0;
        while (taken < array_length(f.pending_keys) && taken < MISTRIMULTI_FARM_BATCH) {
            var entry = f.pending[$ f.pending_keys[taken]];
            if (string(entry.l) != string(loc)) break;
            if (is_array(entry[$ "n"])) array_push(data.n, entry.n);
            else array_push(data.g, entry.g);
            taken++;
        }
        if (!mistrimulti_event_emit("farm_delta", data)) return;
        for (var i = 0; i < taken; i++) struct_remove(f.pending, f.pending_keys[i]);
        array_delete(f.pending_keys, 0, taken);
    }
    f.full = array_length(f.pending_keys) >= MISTRIMULTI_FARM_PENDING;
}

function mistrimulti_farm_queue_digest(f, slot) {
    for (var i = 0; i < array_length(f.jobs); i++) if (f.jobs[i].slot == slot && f.jobs[i].i == 0 && f.jobs[i].o == 0) return;
    array_push(f.jobs, { slot: slot, i: 0, o: 0 });
}

function mistrimulti_farm_send_digests(f) {
    var ids = mistrimulti_farm_refs(f);
    var sent = 0;
    while (array_length(f.jobs) > 0 && sent < 2 && array_length(f.pending_keys) == 0
        && mistrimulti_event_backlog() < MISTRIMULTI_FARM_BACKLOG && mistrimulti_event_can_emit(2)) {
        var job = f.jobs[0];
        if (job.i >= array_length(ids)) {
            array_delete(f.jobs, 0, 1);
            continue;
        }
        var ls = mistrimulti_farm_loc(ids[job.i]);
        if (ls == undefined) {
            job.i++;
            job.o = 0;
            continue;
        }
        if (!ls.seeded) break;
        var d = [];
        var stop = min(job.o + 128, array_length(ls.cs));
        var m = [];
        for (var c = job.o; c < stop; c++) {
            array_push(d, ls.cs[c]);
            array_push(m, ls.cm[c]);
        }
        if (!mistrimulti_event_emit("farm_digest", { l: ls.ref, n: array_length(ls.cs), o: job.o, d: d, m: m }, job.slot)) break;
        sent++;
        job.o = stop;
        if (job.o >= array_length(ls.cs)) {
            job.i++;
            job.o = 0;
        }
    }
}

function mistrimulti_farm_chunk_cells(ls, c) {
    var cells = [];
    var x0 = (c mod ls.cw) * MISTRIMULTI_FARM_CHUNK;
    var y0 = (c div ls.cw) * MISTRIMULTI_FARM_CHUNK;
    for (var y = y0; y < min(y0 + MISTRIMULTI_FARM_CHUNK, ls.h); y++) {
        for (var x = x0; x < min(x0 + MISTRIMULTI_FARM_CHUNK, ls.w); x++) array_push(cells, y * ls.w + x);
    }
    return cells;
}

function mistrimulti_farm_send_chunks(r, f) {
    var sent = 0;
    while (array_length(f.chunks) > 0 && sent < 4 && mistrimulti_event_backlog() < MISTRIMULTI_FARM_BACKLOG && mistrimulti_event_can_emit(4)) {
        var job = f.chunks[0];
        array_delete(f.chunks, 0, 1);
        var ls = mistrimulti_farm_loc(job.l);
        if (ls == undefined || (r.mask & (1 << job.slot)) == 0) continue;
        var cells = mistrimulti_farm_chunk_cells(ls, job.c);
        var recs = [];
        for (var i = 0; i < array_length(cells); i++) {
            if (mistrimulti_farm_skipped(ls, cells[i])) continue;
            var node = mistrimulti_farm_node_at(ls.grid, cells[i]);
            if (node != undefined) array_push(recs, mistrimulti_farm_record(node));
        }
        var slices = max(1, (array_length(recs) + MISTRIMULTI_FARM_BATCH - 1) div MISTRIMULTI_FARM_BATCH);
        for (var s = 0; s < slices; s++) {
            var part = [];
            for (var k = s * MISTRIMULTI_FARM_BATCH; k < min(array_length(recs), (s + 1) * MISTRIMULTI_FARM_BATCH); k++) array_push(part, recs[k]);
            mistrimulti_event_emit("farm_chunk", { l: ls.ref, c: job.c, n: part, e: s == slices - 1 ? 1 : 0 }, job.slot);
        }
        sent++;
    }
}

function mistrimulti_farm_host_tick(r, f) {
    if (r.mask == 0) {
        f.idle = true;
        return;
    }
    var ids = mistrimulti_farm_refs(f);
    if (f.idle) {
        f.idle = false;
        for (var i = 0; i < array_length(ids); i++) {
            var ls = mistrimulti_farm_loc(ids[i]);
            if (ls != undefined) {
                ls.cursor = 0;
                ls.silent = true;
                ls.seeded = false;
                ls.fast = true;
            }
        }
    }
    mistrimulti_farm_trail_tick(r, f);
    mistrimulti_farm_scan_all(r, f);
    mistrimulti_farm_flush(f);
    if (f.day_flag && f.day_left == 0) {
        f.day_flag = false;
        mistrimulti_farm_queue_digest(f, -1);
    }
    f.tick++;
    if (f.tick >= f.next_digest) {
        f.next_digest = f.tick + MISTRIMULTI_FARM_RECONCILE;
        mistrimulti_farm_queue_digest(f, -1);
    }
    mistrimulti_farm_send_digests(f);
    mistrimulti_farm_send_chunks(r, f);
}

function mistrimulti_farm_peer(slot, joined, stream) {
    var r = __mistrimulti_runtime();
    var f = mistrimulti_farm_state();
    if (r.mode == "join") {
        if (slot == 0) mistrimulti_farm_forget_requests(f);
        return;
    }
    for (var i = array_length(f.jobs) - 1; i >= 0; i--) if (f.jobs[i].slot == slot) array_delete(f.jobs, i, 1);
    for (var j = array_length(f.chunks) - 1; !joined && j >= 0; j--) if (f.chunks[j].slot == slot) array_delete(f.chunks, j, 1);
    if (joined && slot > 0) mistrimulti_farm_queue_digest(f, slot);
}

function mistrimulti_farm_gap(slot, base, expected) {
    if (slot == 0 && __mistrimulti_runtime().mode == "join") mistrimulti_farm_forget_requests(mistrimulti_farm_state());
}

function mistrimulti_farm_hello_event(player, data, ctx) {
    var r = __mistrimulti_runtime();
    if (r.mode == "host" && player > 0) mistrimulti_farm_queue_digest(mistrimulti_farm_state(), player);
    return true;
}

function mistrimulti_farm_want_event(player, data, ctx) {
    var r = __mistrimulti_runtime();
    var f = mistrimulti_farm_state();
    if (r.mode != "host" || player < 1 || player > 7 || !is_struct(data) || !is_array(data[$ "c"])) return true;
    var ls = mistrimulti_farm_loc(data[$ "l"]);
    if (ls == undefined) return true;
    for (var i = 0; i < min(array_length(data.c), 32); i++) {
        var c = data.c[i];
        if (!mistrimulti_farm_int(c) || c < 0 || c >= array_length(ls.cs) || array_length(f.chunks) >= 512) continue;
        array_push(f.chunks, { slot: player, l: ls.ref, c: c });
    }
    return true;
}

// Guest

function mistrimulti_farm_from_host(player) {
    var r = __mistrimulti_runtime();
    return player == 0 && r.mode == "join" && mistrimulti_farm_ok(mistrimulti_farm_state());
}

function mistrimulti_farm_delta_event(player, data, ctx) {
    if (mistrimulti_farm_from_host(player) && is_struct(data)) mistrimulti_farm_apply_change(data);
    return true;
}

function mistrimulti_farm_digest_event(player, data, ctx) {
    if (!mistrimulti_farm_from_host(player) || !is_struct(data) || !is_array(data[$ "d"])) return true;
    var ls = mistrimulti_farm_loc(data[$ "l"]);
    if (ls == undefined || array_length(data.d) > 128 || !mistrimulti_farm_int(data[$ "o"]) || data.o < 0) return true;
    if (ls.seeded) mistrimulti_farm_compare(mistrimulti_farm_state(), ls, data);
    else if (array_length(ls.digests) < 16) array_push(ls.digests, data);
    return true;
}

function mistrimulti_farm_compare(f, ls, data) {
    if (mistrimulti_farm_scene(ls)) return;
    for (var i = 0; i < array_length(data.d); i++) {
        var c = data.o + i;
        if (c >= array_length(ls.cs)) continue;
        // 0.5.1 sends no m
        if (ls.cs[c] == data.d[i] && (!is_array(data[$ "m"]) || i >= array_length(data.m) || ls.cm[c] == data.m[i])) continue;
        var key = string(c);
        var asked = ls.asked[$ key];
        if (asked != undefined && f.tick - asked < MISTRIMULTI_FARM_RECONCILE) continue;
        var tried = ls.tries[$ key];
        if (tried == undefined || tried.mine != ls.cs[c] || tried.host != data.d[i]) ls.tries[$ key] = { mine: ls.cs[c], host: data.d[i], n: 0 };
        else if (tried.n >= MISTRIMULTI_FARM_TRIES) continue;
        ls.asked[$ key] = f.tick;
        array_push(ls.want, c);
    }
}

function mistrimulti_farm_chunk_event(player, data, ctx) {
    if (!mistrimulti_farm_from_host(player) || !is_struct(data) || !is_array(data[$ "n"])) return true;
    var f = mistrimulti_farm_state();
    var ls = mistrimulti_farm_loc(data[$ "l"]);
    var c = data[$ "c"];
    if (ls == undefined || !mistrimulti_farm_int(c) || c < 0 || c >= array_length(ls.cs) || array_length(data.n) > MISTRIMULTI_FARM_BATCH) return true;
    for (var k = 0; k < array_length(data.n); k++) if (mistrimulti_farm_check(ls, data.n[k]) == undefined) return true;
    var key = string(c);
    if (mistrimulti_farm_scene(ls)) {
        struct_remove(ls.seen, key);
        struct_remove(ls.asked, key);
        return true;
    }
    if (!is_struct(ls.seen[$ key])) ls.seen[$ key] = {};
    var seen = ls.seen[$ key];
    for (var i = 0; i < array_length(data.n); i++) {
        var rec = data.n[i];
        mistrimulti_farm_apply(ls, rec, false);
        seen[$ string(mistrimulti_farm_slot(ls, try_string_to_object_id(rec[0]), rec[1], rec[2]))] = true;
    }
    if (data[$ "e"] == 1) {
        var cells = mistrimulti_farm_chunk_cells(ls, c);
        for (var j = 0; j < array_length(cells); j++) {
            if (!struct_exists(seen, string(cells[j]))) mistrimulti_farm_erase(ls, cells[j]);
        }
        struct_remove(ls.seen, key);
        struct_remove(ls.asked, key);
        if (ls.tries[$ key] != undefined) ls.tries[$ key].n++;
    }
    return true;
}

// Guest

function mistrimulti_farm_guest_change(ls, ni, was, node, old) {
    var x = ni mod ls.w;
    var y = ni div ls.w;
    var entry = undefined;
    if (node != undefined && was == 0) {
        var cat = object_id_to_object_category(node.object_id);
        var planted = (cat == ObjectCategory.Crop && node[$ "ctx"] == 0) || (cat == ObjectCategory.Tree && node[$ "stage"] == 0)
            || cat == ObjectCategory.Grass || cat == ObjectCategory.Furniture;
        if (planted) entry = ["a", mistrimulti_farm_record(node)];
        if (planted && cat == ObjectCategory.Furniture && array_length(entry[1]) > 3 + mistrimulti_farm_value_count(cat)) {
            // 0.5.1 refuses the quality value without giving the item back
            if (mistrimulti_host_older("0.5.2")) array_pop(entry[1]);
        }
    } else if (node == undefined && was != 0) {
        var gone = was - 1;
        if (gone == ObjectCategory.Grass || gone == ObjectCategory.Breakable) entry = ["c", x, y];
        else if (gone == ObjectCategory.Crop || gone == ObjectCategory.Furniture) entry = ["r", x, y];
    } else if (node != undefined && was == ObjectCategory.Furniture + 1 && object_id_to_object_category(node.object_id) == ObjectCategory.Furniture) {
        var supply = node[$ "essence_supply"];
        if (is_real(supply) && supply > 0) {
            node.essence_supply = 0;
            var empty = mistrimulti_farm_signature(node);
            node.essence_supply = supply;
            entry = ["s", x, y, mistrimulti_farm_num(supply), empty == old ? 1 : 0];
        }
    } else if (node != undefined && was == object_id_to_object_category(node.object_id) + 1 && mistrimulti_farm_growable(was - 1)) {
        entry = ["w", mistrimulti_farm_record(node)];
    }
    if (entry != undefined && array_length(ls.edits) < 256) array_push(ls.edits, entry);
}

function mistrimulti_farm_send_edits(r, f, ls) {
    while (array_length(ls.edits) > 0) {
        var batch = [];
        for (var i = 0; i < min(array_length(ls.edits), MISTRIMULTI_FARM_EDITS); i++) array_push(batch, ls.edits[i]);
        if (mistrimulti_event_request("farm_act", { a: "edit", l: ls.ref, e: batch }) == undefined) return;
        array_delete(ls.edits, 0, array_length(batch));
    }
}

function mistrimulti_farm_guest_tick(r, f) {
    mistrimulti_farm_season_end(r, f);
    if ((r.mask & 1) == 0) return;
    var ids = mistrimulti_farm_refs(f);
    mistrimulti_farm_scan_all(r, f);
    f.tick++;
    mistrimulti_farm_entered(f);
    for (var i = 0; i < array_length(ids); i++) {
        var ls = mistrimulti_farm_loc(ids[i]);
        if (ls == undefined) continue;
        mistrimulti_farm_send_edits(r, f, ls);
        if (ls.seeded && array_length(ls.digests) > 0) {
            for (var d = 0; d < array_length(ls.digests); d++) mistrimulti_farm_compare(f, ls, ls.digests[d]);
            ls.digests = [];
        }
        if (array_length(ls.want) > 0 && mistrimulti_event_can_emit(2)) {
            var batch = [];
            while (array_length(ls.want) > 0 && array_length(batch) < 24) array_push(batch, array_pop(ls.want));
            if (!mistrimulti_event_emit("farm_want", { l: ls.ref, c: batch }, 0)) {
                for (var b = 0; b < array_length(batch); b++) array_push(ls.want, batch[b]);
            }
        }
    }
    if (f.late && !mistrimulti_farm_scene()) {
        f.late = false;
        f.hello = true;
    }
    if (f.hello && mistrimulti_event_emit("farm_hello", {}, 0)) f.hello = false;
    if (f.tick mod 600 == 0) mistrimulti_farm_expire(r, f);
}

function mistrimulti_farm_season_end(r, f) {
    if (ARI == undefined || ARI[$ "end_of_day_sequence"] != true || get_days(CALENDAR.time + days(1)) != 0) return;
    var ls = mistrimulti_farm_loc(real(LocationId.Farm));
    if (ls == undefined) return;
    var next = (CALENDAR.season() + 1) mod Season.LEN;
    for (var ni = 0; ni < ls.w * ls.h; ni++) {
        if (ls.kind[ni] != ObjectCategory.Crop + 1) continue;
        var node = mistrimulti_farm_node_at(ls.grid, ni);
        if (node == undefined || node.prototype.seasons[next] || !can_interact(node)) continue;
        node.ctx = node.ctx | CropFlag.NO_HARVEST;
        mistrimulti_farm_refresh(ls, ni);
    }
}

function mistrimulti_farm_entered(f) {
    var names = "";
    var inside = mistrimulti_building_refs();
    for (var i = 0; i < array_length(inside); i++) names += inside[i] + ",";
    if (names != f.known) {
        f.known = names;
        f.hello = true;
    }
    var here = mistrimulti_farm_loc_here();
    var token = here == undefined ? "" : here.token;
    if (token == f.here) return;
    f.here = token;
    if (here != undefined && here.dyn) f.hello = true;
}

function mistrimulti_farm_expire(r, f) {
    var names = struct_get_names(f.press);
    for (var i = 0; i < array_length(names); i++) if (r.ticks - f.press[$ names[i]] > MISTRIMULTI_FARM_PRESS) struct_remove(f.press, names[i]);
    var ids = mistrimulti_farm_refs(f);
    for (var k = 0; k < array_length(ids); k++) {
        var ls = mistrimulti_farm_loc(ids[k]);
        if (ls == undefined) continue;
        names = struct_get_names(ls.asked);
        for (var m = 0; m < array_length(names); m++) {
            if (f.tick - ls.asked[$ names[m]] > MISTRIMULTI_FARM_RECONCILE) struct_remove(ls.asked, names[m]);
        }
    }
    var keys = struct_get_names(f.locs);
    for (var n = 0; n < array_length(keys); n++) {
        var old = f.locs[$ keys[n]];
        var listed = false;
        for (var q = 0; q < array_length(ids); q++) if (string(ids[q]) == string(old.ref)) listed = true;
        if (is_string(old.ref) && !listed) struct_remove(f.locs, keys[n]);
    }
}

function mistrimulti_farm_forget_requests(f) {
    var ids = mistrimulti_farm_refs(f);
    for (var k = 0; k < array_length(ids); k++) {
        var ls = mistrimulti_farm_loc(ids[k]);
        if (ls == undefined) continue;
        ls.asked = {};
        ls.want = [];
        ls.seen = {};
        ls.tries = {};
    }
    f.hello = true;
}

// Tick and day change

function mistrimulti_farm_tick() {
    var r = __mistrimulti_runtime();
    var f = mistrimulti_farm_state();
    if (!r.enabled) return;
    mistrimulti_farm_ease(r, f);
    if (!mistrimulti_farm_ok(f)) return;
    try {
        if (r.mode == "host") mistrimulti_farm_host_tick(r, f);
        else mistrimulti_farm_guest_tick(r, f);
    } catch (e) {
        mistrimulti_farm_fail(f, e);
    }
}

function mistrimulti_farm_new_day(ctx) {
    var r = __mistrimulti_runtime();
    var f = mistrimulti_farm_state();
    if (!r.enabled) return;
    mistrimulti_farm_fresh(r, f);
    if (!mistrimulti_farm_ok(f)) return;
    var ids = mistrimulti_farm_refs(f);
    f.day_left = 0;
    for (var i = 0; i < array_length(ids); i++) {
        var ls = mistrimulti_farm_loc(ids[i]);
        if (ls == undefined) continue;
        ls.cursor = 0;
        ls.fast = true;
        if (r.mode == "host") {
            ls.day = true;
            f.day_left++;
        } else {
            ls.silent = true;
            ls.seeded = false;
            ls.edits = [];
        }
    }
    if (r.mode == "host") f.day_flag = f.day_left > 0;
    else f.hello = true;
}

// Guest

function mistrimulti_farm_gate(r, f) {
    return r.enabled && r.mode == "join" && f.bypass == 0 && mistrimulti_farm_ok(f) && GRID != undefined;
}

function mistrimulti_farm_swing_kind(ls, tool, x, y) {
    var grid = ls.grid;
    if (tool == ToolType.Axe) {
        var ni = grid.try_node_index_for_cell(x, y);
        if (ni == undefined || grid.node_object_id[ni] == undefined) return "";
        var node = grid.node_parent[ni];
        var cat = object_id_to_object_category(node.object_id);
        if (cat == ObjectCategory.Stump) return "chop";
        if (cat == ObjectCategory.Tree && x >= node.top_left_x + 2 && x <= node.top_left_x + 3 && y >= node.top_left_y + 2 && y <= node.top_left_y + 3) return "chop";
    } else if (tool == ToolType.PickAxe) {
        for (var xx = 0; xx < 2; xx++) {
            for (var yy = 0; yy < 2; yy++) {
                var pi = grid.try_node_index_for_cell(x + xx, y + yy);
                if (pi == undefined || grid.node_object_id[pi] == undefined) continue;
                var pc = object_id_to_object_category(grid.node_object_id[pi]);
                if (pc == ObjectCategory.Rock || grid.node_object_id[pi] == ObjectId.DigSite) return "pick";
                return "";
            }
        }
    } else if (tool == ToolType.Shovel) {
        var si = grid.try_node_index_for_cell((x div 2) * 2, (y div 2) * 2);
        if (si != undefined && grid.node_object_id[si] == ObjectId.DigSite) return "dig";
    }
    return "";
}

function mistrimulti_farm_tool_targets(value, ctx) {
    var r = __mistrimulti_runtime();
    var f = mistrimulti_farm_state();
    if (!mistrimulti_farm_gate(r, f)) return undefined;
    try {
        var tool = ctx.item.prototype.tool_type;
        if (tool != ToolType.Axe && tool != ToolType.PickAxe && tool != ToolType.Shovel) return undefined;
        var ls = mistrimulti_farm_loc_here();
        if (ls == undefined || !mistrimulti_farm_current(ls)) return undefined;
        if (r.ticks - f.swing_at > 3) f.swing = {};
        f.swing_at = r.ticks;
        var released = quality_to_range_pattern(ctx.item.prototype.quality) == RangePattern.One || !INPUT.check(InputId.UseToolCharged);
        var keep = List();
        var taken = false;
        var asked = 0;
        for (var i = 0; i < value.count(); i++) {
            var cell = value.get(i);
            var kind = mistrimulti_farm_swing_kind(ls, tool, cell.x, cell.y);
            if (kind == "") {
                keep.push(cell);
                continue;
            }
            taken = true;
            if ((r.mask & 1) == 0) continue;
            if (released && asked < MISTRIMULTI_FARM_EDITS && mistrimulti_farm_ask(f, kind, ls, cell.x, cell.y, ctx)) asked++;
        }
        return taken ? keep : undefined;
    } catch (e) {
        mistrimulti_farm_fail(f, e);
        return undefined;
    }
}

function mistrimulti_farm_ask(f, kind, ls, x, y, ctx) {
    var key = kind + ":" + string(ls.ref) + ":" + string(x) + ":" + string(y);
    if (struct_exists(f.swing, key)) return false;
    var data = { a: kind, l: ls.ref, x: x, y: y, i: item_id_to_string(ctx.item.item_id), c: ctx.range_pattern == RangePattern.One ? 0 : 1 };
    if (mistrimulti_event_request("farm_act", data) == undefined) return false;
    f.swing[$ key] = true;
    return true;
}

function mistrimulti_farm_interact(node) {
    var r = __mistrimulti_runtime();
    var f = mistrimulti_farm_state();
    if (!mistrimulti_farm_gate(r, f)) return undefined;
    try {
        var cat = object_id_to_object_category(node.object_id);
        if (cat != ObjectCategory.Crop && cat != ObjectCategory.Bush && cat != ObjectCategory.Tree) return undefined;
        var ls = mistrimulti_farm_loc_here();
        if (ls == undefined || !mistrimulti_farm_current(ls) || !can_interact(node)) return undefined;
        if ((r.mask & 1) == 0) return true;
        var key = string(ls.ref) + ":" + string(node.top_left_x) + ":" + string(node.top_left_y);
        var last = f.press[$ key];
        if (last == undefined || r.ticks - last >= MISTRIMULTI_FARM_PRESS) {
            if (mistrimulti_event_request("farm_act", { a: "harvest", l: ls.ref, x: node.top_left_x, y: node.top_left_y }) != undefined) f.press[$ key] = r.ticks;
        }
        return true;
    } catch (e) {
        mistrimulti_farm_fail(f, e, "use:" + string(CURRENT_LOCATION_ID) + ":" + string(node[$ "top_left_x"]) + ":" + string(node[$ "top_left_y"]));
        return undefined;
    }
}

// Host

function mistrimulti_farm_reach(peer, ls, x, y, far = MISTRIMULTI_FARM_REACH) {
    return is_struct(peer) && peer[$ "active"] == true && peer[$ "room"] == mistrimulti_room_of_grid(ls.grid)
        && is_real(peer[$ "x"]) && is_real(peer[$ "y"])
        && point_distance(peer.x, peer.y, x * 8 + 8, y * 8 + 8) <= far;
}

function mistrimulti_farm_trail_tick(r, f) {
    if (f.tick mod MISTRIMULTI_FARM_TRAIL_STEP != 0) return;
    for (var slot = 1; slot < 8; slot++) {
        var trail = f.trail[slot];
        while (array_length(trail) > 0 && f.tick - trail[0][0] > MISTRIMULTI_FARM_TRAIL) array_delete(trail, 0, 1);
        var peer = r.peers[slot];
        if (is_struct(peer) && peer[$ "active"] == true && is_string(peer[$ "room"]) && is_real(peer[$ "x"]) && is_real(peer[$ "y"])) {
            array_push(trail, [f.tick, peer.room, peer.x, peer.y]);
        }
    }
}

function mistrimulti_farm_reached(f, player, peer, ls, x, y, far = MISTRIMULTI_FARM_REACH) {
    if (mistrimulti_farm_reach(peer, ls, x, y, far)) return true;
    var room = mistrimulti_room_of_grid(ls.grid);
    var trail = f.trail[player];
    for (var i = array_length(trail) - 1; i >= 0; i--) {
        var spot = trail[i];
        if (f.tick - spot[0] <= MISTRIMULTI_FARM_TRAIL && spot[1] == room
            && point_distance(spot[2], spot[3], x * 8 + 8, y * 8 + 8) <= far) return true;
    }
    return false;
}

function mistrimulti_farm_touch(f, ls, res, ni) {
    var node = mistrimulti_farm_refresh(ls, ni);
    var key = string(ls.ref) + ":" + string(ni);
    var entry;
    if (node == undefined) {
        entry = { l: ls.ref, g: [ni mod ls.w, ni div ls.w] };
        if (array_length(res.g) < 32) array_push(res.g, entry.g);
    } else {
        entry = { l: ls.ref, n: mistrimulti_farm_record(node) };
        if (array_length(res.n) < 32) array_push(res.n, entry.n);
    }
    if (struct_exists(f.pending, key)) f.pending[$ key] = entry;
}

function mistrimulti_farm_request(player, data, ctx) {
    var r = __mistrimulti_runtime();
    var f = mistrimulti_farm_state();
    var refuse = { ok: false };
    if (r.mode != "host" || player < 1 || !is_struct(data) || !mistrimulti_farm_ok(f) || !is_string(data[$ "a"])) return refuse;
    var peer = r.peers[player];
    var ls = mistrimulti_farm_loc(data[$ "l"]);
    // Back from an outage a guest asks again before it counts as active: what it planted is judged by where it was, or given back
    if (ls == undefined || !is_struct(peer) || (peer[$ "active"] != true && data.a != "edit")) return refuse;
    var res = { ok: false, a: data.a, l: ls.ref, n: [], g: [] };
    try {
        if (data.a == "edit") mistrimulti_farm_op_edit(f, ls, player, peer, data, res);
        else if (mistrimulti_farm_cell(ls, data[$ "x"], data[$ "y"]) != undefined) {
            res.x = data.x;
            res.y = data.y;
            if (data.a == "harvest") mistrimulti_farm_op_harvest(f, ls, peer, res);
            else if (data.a == "chop" || data.a == "pick" || data.a == "dig") mistrimulti_farm_op_tool(f, ls, peer, data, res);
        }
    } catch (e) {
        mistrimulti_farm_fail(f, e, data.a + ":" + mistrimulti_farm_spot(ls, data[$ "x"], data[$ "y"]));
        res.ok = false;
    }
    return res;
}

function mistrimulti_farm_op_harvest(f, ls, peer, res) {
    var grid = ls.grid;
    var node = mistrimulti_farm_find(ls, res.x, res.y);
    var ni = node == undefined ? mistrimulti_farm_cell(ls, res.x, res.y) : mistrimulti_farm_slot(ls, node.object_id, node.top_left_x, node.top_left_y);
    var cat = node == undefined ? -1 : object_id_to_object_category(node.object_id);
    if (node == undefined || (cat != ObjectCategory.Crop && cat != ObjectCategory.Bush && cat != ObjectCategory.Tree)
        || !mistrimulti_farm_reach(peer, ls, res.x, res.y) || !can_interact(node)) {
        mistrimulti_farm_touch(f, ls, res, ni);
        return;
    }
    res.p = mistrimulti_farm_record(node);
    var proto = node.prototype;
    if (cat == ObjectCategory.Crop) {
        res.yi = [item_id_to_string(proto.harvest), proto.count];
        var destroy = true;
        if (has_flag(node.ctx, CropFlag.MANAGED)) destroy = false;
        if (proto.post_harvest_day_to_stage != undefined) {
            node.regrow_cycle = true;
            node.day_count = 0;
            node.stage = proto.post_harvest_day_to_stage.get(0);
            destroy = false;
        }
        if (has_flag(node.ctx, CropFlag.FORAGEABLE)) destroy = true;
        if (destroy) erase_object_node_by_parent(grid, node);
        else {
            if (has_flag(node.ctx, CropFlag.MANAGED)) node.managed_timer = proto.managed_regrow_days;
            mistrimulti_farm_redraw(ls, node);
        }
    } else if (cat == ObjectCategory.Bush) {
        res.yi = [item_id_to_string(proto.harvest), proto.count];
        node.day_count = 0;
        mistrimulti_farm_redraw(ls, node);
    } else {
        if (node.has_fruit == true) {
            res.yi = [item_id_to_string(proto.fruit_data.harvest), array_length(proto.fruit_data.positions)];
            node.has_fruit = false;
            node.fruiting_days = 0;
        }
        mistrimulti_farm_redraw(ls, node);
    }
    res.ok = true;
    mistrimulti_farm_touch(f, ls, res, ni);
}

function mistrimulti_farm_op_tool(f, ls, peer, data, res) {
    var grid = ls.grid;
    var itemid = is_string(data[$ "i"]) ? try_string_to_item_id(data.i) : undefined;
    var proto = itemid == undefined ? undefined : ITEM_PROTOTYPES[itemid];
    var wanted = data.a == "chop" ? ToolType.Axe : (data.a == "pick" ? ToolType.PickAxe : ToolType.Shovel);
    var cell = mistrimulti_farm_cell(ls, data.x, data.y);
    if (proto == undefined || proto.tool_type != wanted || !mistrimulti_farm_reach(peer, ls, data.x, data.y, data[$ "c"] == 1 ? MISTRIMULTI_FARM_SOW : MISTRIMULTI_FARM_REACH)) {
        mistrimulti_farm_touch(f, ls, res, cell);
        return;
    }
    res.i = data.i;
    res.c = data[$ "c"] == 1 ? 1 : 0;
    var modifier = res.c == 1 ? -1 : 0;
    var damage = proto.damage + modifier;
    var node = undefined;
    var ni = cell;
    if (data.a == "dig") {
        ni = mistrimulti_farm_cell(ls, (data.x div 2) * 2, (data.y div 2) * 2);
        if (ni != undefined && grid.node_object_id[ni] == ObjectId.DigSite) node = grid.node_parent[ni];
    } else if (data.a == "pick") {
        for (var xx = 0; xx < 2 && node == undefined; xx++) {
            for (var yy = 0; yy < 2 && node == undefined; yy++) {
                var pi = grid.try_node_index_for_cell(data.x + xx, data.y + yy);
                if (pi != undefined && grid.node_object_id[pi] != undefined) {
                    ni = pi;
                    node = grid.node_parent[pi];
                }
            }
        }
    } else if (grid.node_object_id[ni] != undefined) {
        node = grid.node_parent[ni];
    }
    if (node == undefined) {
        mistrimulti_farm_touch(f, ls, res, cell);
        return;
    }
    var cat = object_id_to_object_category(node.object_id);
    var anchor = mistrimulti_farm_slot(ls, node.object_id, node.top_left_x, node.top_left_y);
    res.p = mistrimulti_farm_record(node);
    var hp_was = node[$ "hitpoints"];
    if (data.a == "chop" && cat == ObjectCategory.Tree) {
        var trunk = data.x >= node.top_left_x + 2 && data.x <= node.top_left_x + 3 && data.y >= node.top_left_y + 2 && data.y <= node.top_left_y + 3;
        if (!trunk || proto.quality + modifier < node.prototype.minimum_quality) {
            mistrimulti_farm_touch(f, ls, res, anchor);
            return;
        }
        node.hitpoints -= min(damage, node.hitpoints);
        if (node.hitpoints <= 0) mistrimulti_farm_fell(f, ls, res, node);
        else mistrimulti_farm_hit_shake(ls, node, cat, hp_was);
    } else if (data.a == "chop" && cat == ObjectCategory.Stump) {
        if (proto.quality + modifier < node.prototype.minimum_quality) {
            mistrimulti_farm_touch(f, ls, res, anchor);
            return;
        }
        node.hitpoints -= min(damage, node.hitpoints);
        if (node.hitpoints <= 0) erase_object_node_by_parent(grid, node);
        else mistrimulti_farm_hit_shake(ls, node, cat, hp_was);
    } else if (data.a == "pick" && cat == ObjectCategory.Rock) {
        if (proto.quality != QualityId.LEN - 1 && proto.quality + modifier < node.prototype.minimum_quality) {
            mistrimulti_farm_touch(f, ls, res, anchor);
            return;
        }
        node.hitpoints -= min(damage, node.hitpoints);
        if (node.hitpoints <= 0) erase_object_node_by_parent(grid, node);
        else mistrimulti_farm_hit_shake(ls, node, cat, hp_was);
    } else if ((data.a == "pick" || data.a == "dig") && node.object_id == ObjectId.DigSite) {
        erase_object_node_by_parent(grid, node);
        grid.write_node(node.top_left_x, node.top_left_y, ObjectId.DigSiteDestroyed);
    } else {
        mistrimulti_farm_touch(f, ls, res, anchor);
        return;
    }
    res.ok = true;
    mistrimulti_farm_touch(f, ls, res, anchor);
}

function mistrimulti_farm_fell(f, ls, res, tree) {
    var variant = tree.variant_idx;
    var stump_id = tree.prototype.stump_id;
    var grown = tree.stage > 1;
    var sx = tree.top_left_x + 2;
    var sy = tree.top_left_y + 3;
    erase_object_node_by_parent(ls.grid, tree);
    if (!grown) return;
    var stump = ls.grid.write_node(sx, sy, stump_id);
    if (stump == undefined) return;
    stump.variant_idx = variant;
    var at = mistrimulti_farm_slot(ls, stump.object_id, stump.top_left_x, stump.top_left_y);
    if (at != undefined) mistrimulti_farm_touch(f, ls, res, at);
}

function mistrimulti_farm_op_edit(f, ls, player, peer, data, res) {
    res.rf = [];
    res.rq = []; // which of them were of quality
    var edits = data[$ "e"];
    if (!is_array(edits)) return;
    res.ok = true;
    for (var i = 0; i < min(array_length(edits), MISTRIMULTI_FARM_EDITS); i++) {
        var e = edits[i];
        if (!is_array(e) || array_length(e) < 2 || !is_string(e[0])) continue;
        if (e[0] == "a") {
            mistrimulti_farm_edit_add(f, ls, player, peer, e[1], res);
            continue;
        }
        if (e[0] == "w") {
            mistrimulti_farm_edit_grow(f, ls, peer, e[1], res);
            continue;
        }
        var ni = array_length(e) >= 3 ? mistrimulti_farm_cell(ls, e[1], e[2]) : undefined;
        if (ni == undefined || !mistrimulti_farm_reached(f, player, peer, ls, e[1], e[2])) continue;
        var node = mistrimulti_farm_node_at(ls.grid, ni);
        var cat = node == undefined ? -1 : object_id_to_object_category(node.object_id);
        if (e[0] == "c" && (cat == ObjectCategory.Grass || cat == ObjectCategory.Breakable)) mistrimulti_farm_erase(ls, ni);
        else if (e[0] == "r" && cat == ObjectCategory.Crop && node.ctx == 0) mistrimulti_farm_erase(ls, ni);
        else if (e[0] == "r" && cat == ObjectCategory.Furniture && node.prototype.destructable != false) mistrimulti_farm_erase(ls, ni);
        else if (e[0] == "s" && cat == ObjectCategory.Furniture && node.prototype.sprinkler != undefined && array_length(e) >= 4
            && mistrimulti_farm_int(e[3]) && e[3] > 0 && e[3] <= 1000) {
            var have = node[$ "essence_supply"] ?? 0;
            if (array_length(e) >= 5 && e[4] == 1) {
                if (have <= 0) node.essence_supply = e[3];
                else mistrimulti_farm_refund_stone(res, e[3]);
            } else if (e[3] > have) {
                node.essence_supply = e[3];
            }
        }
        mistrimulti_farm_touch(f, ls, res, ni);
    }
}

function mistrimulti_farm_edit_add(f, ls, player, peer, rec, res) {
    var id = mistrimulti_farm_check(ls, rec);
    if (id == undefined) return;
    var cat = object_id_to_object_category(id);
    var ni = mistrimulti_farm_slot(ls, id, rec[1], rec[2]);
    var planted = (cat == ObjectCategory.Crop && rec[3] == 0) || (cat == ObjectCategory.Tree && rec[3] == 0)
        || cat == ObjectCategory.Grass || cat == ObjectCategory.Furniture;
    // Something solid in the way of a scene on the host's farm would stop it; the item goes back
    if ((cat == ObjectCategory.Furniture || cat == ObjectCategory.Tree) && mistrimulti_farm_acted(ls)) planted = false;
    var node = undefined;
    if (planted && mistrimulti_farm_reached(f, player, peer, ls, rec[1], rec[2], cat == ObjectCategory.Crop || cat == ObjectCategory.Grass ? MISTRIMULTI_FARM_SOW : MISTRIMULTI_FARM_PLACE) && mistrimulti_farm_can_add(ls, id, cat, rec[1], rec[2])) {
        node = mistrimulti_farm_apply(ls, rec, true);
    }
    if (node == undefined && cat != ObjectCategory.Grass && array_length(res.rf) < MISTRIMULTI_FARM_EDITS) {
        var item = mistrimulti_farm_item_for(id, cat);
        if (item != undefined) {
            if (cat == ObjectCategory.Furniture && array_length(rec) > 3 + mistrimulti_farm_value_count(cat)) array_push(res.rq, array_length(res.rf));
            array_push(res.rf, [item_id_to_string(item), 1]);
        }
    }
    mistrimulti_farm_touch(f, ls, res, ni);
}

function mistrimulti_farm_growable(cat) {
    return cat == ObjectCategory.Crop || cat == ObjectCategory.Tree || cat == ObjectCategory.Bush || cat == ObjectCategory.Grass;
}

function mistrimulti_farm_edit_grow(f, ls, peer, rec, res) {
    var id = mistrimulti_farm_check(ls, rec);
    if (id == undefined) return;
    var ni = mistrimulti_farm_slot(ls, id, rec[1], rec[2]);
    var node = mistrimulti_farm_find(ls, rec[1], rec[2]);
    if (node != undefined && mistrimulti_farm_reach(peer, ls, rec[1], rec[2]) && mistrimulti_farm_grows(node, id, rec)) {
        mistrimulti_farm_apply(ls, rec, false);
    }
    mistrimulti_farm_touch(f, ls, res, ni);
}

function mistrimulti_farm_grows(node, id, rec) {
    var cat = object_id_to_object_category(id);
    if (object_id_to_object_category(node.object_id) != cat || !mistrimulti_farm_growable(cat)) return false;
    var had = mistrimulti_farm_values(cat, node);
    var v = [];
    for (var i = 3; i < array_length(rec); i++) array_push(v, rec[i]);
    var proto = node.prototype;
    if (cat == ObjectCategory.Grass) {
        return mistrimulti_farm_grass_size(id) > mistrimulti_farm_grass_size(node.object_id)
            && v[0] == had[0] && v[1] == had[1] && v[2] == had[2] && v[3] == had[3];
    }
    if (id != node.object_id) return false;
    if (cat == ObjectCategory.Bush) return had[0] < proto.regrow_days && v[0] == proto.regrow_days;
    if (cat == ObjectCategory.Crop) {
        if (v[0] != had[0] || v[3] != had[3] || v[1] < had[1] || v[2] < had[2] || v[1] > array_length(proto.sprites) - 1) return false;
        return v[1] > had[1] || (v[4] < 0 && had[4] >= 0);
    }
    if (v[5] != had[5] || v[0] < had[0] || v[1] < had[1] || v[0] >= proto.max_hitpoints.count()) return false;
    if (v[0] > had[0]) return v[2] == proto.max_hitpoints.get(v[0]);
    return v[2] == had[2] && v[4] == 1 && had[4] == 0;
}

function mistrimulti_farm_grass_size(id) {
    if (id == ObjectId.GrassSmall) return 1;
    if (id == ObjectId.GrassMedium) return 2;
    if (id == ObjectId.GrassLarge) return 3;
    return 0;
}

function mistrimulti_farm_refund_stone(res, supply) {
    if (array_length(res.rf) >= MISTRIMULTI_FARM_EDITS) return;
    for (var i = 0; i < ItemId.LEN; i++) {
        if (ITEM_PROTOTYPES[i][$ "essence_charge"] == supply) {
            array_push(res.rf, [item_id_to_string(i), 1]);
            return;
        }
    }
}

function mistrimulti_farm_can_add(ls, id, cat, x, y) {
    var grid = ls.grid;
    if (cat == ObjectCategory.Furniture) {
        var fs = mistrimulti_node_size(id);
        var side = max(1, min(fs.x, fs.y));
        for (var fx = 0; fx < side; fx++) {
            for (var fy = 0; fy < side; fy++) {
                var fi = mistrimulti_farm_cell(ls, x + fx, y + fy);
                if (fi == undefined || grid.node_object_id[fi] != undefined) return false;
            }
        }
        return true;
    }
    var size = cat == ObjectCategory.Tree ? 6 : (cat == ObjectCategory.Grass ? 1 : 2);
    for (var xx = 0; xx < size; xx++) {
        for (var yy = 0; yy < size; yy++) {
            if (cat == ObjectCategory.Tree && (xx < 2 || xx > 3) && (yy < 2 || yy > 3)) continue;
            var ni = mistrimulti_farm_cell(ls, x + xx, y + yy);
            if (ni == undefined || grid.node_object_id[ni] != undefined || grid.node_terrain_kind[ni] != TerrainKind.Ground) return false;
            var ground = grid.node_terrain_ground_kind[ni];
            if (cat == ObjectCategory.Crop && ground != GroundKind.Soil) return false;
            if (cat == ObjectCategory.Grass && ground != GroundKind.Grass) return false;
            if (cat == ObjectCategory.Tree && (ground == GroundKind.RiverBank || !has_flag(grid.node_flags[ni], TileFlag.Placeable))) return false;
        }
    }
    return true;
}

function mistrimulti_farm_item_for(id, cat) {
    if (cat == ObjectCategory.Furniture) {
        var found = find_item_prototype(id);
        return found == undefined ? undefined : found.item_id;
    }
    for (var i = 0; i < ItemId.LEN; i++) {
        var p = ITEM_PROTOTYPES[i];
        if (cat == ObjectCategory.Crop && p.use == ItemUse.PlantSeed && p.crop_object == id) return i;
        if (cat == ObjectCategory.Tree && p.use == ItemUse.PlantSapling && p.sapling == id) return i;
    }
    return undefined;
}

// Guest

function mistrimulti_farm_result(from, res, ctx) {
    if (!ctx.mine && mistrimulti_farm_from_host(from) && is_struct(res)) mistrimulti_farm_apply_change(res);
    return true;
}

function mistrimulti_farm_reply(from, res, ctx) {
    var f = mistrimulti_farm_state();
    if (!mistrimulti_farm_ok(f)) return;
    try {
        if (!is_struct(res)) {
            f.hello = true;
            return;
        }
        var ls = mistrimulti_farm_loc(res[$ "l"]);
        if (ls == undefined) return;
        if (res[$ "ok"] == true && res[$ "a"] != "edit" && mistrimulti_farm_cell(ls, res[$ "x"], res[$ "y"]) != undefined) mistrimulti_farm_perform(f, ls, res);
        mistrimulti_farm_apply_change(res);
        var rf = res[$ "rf"];
        if (is_array(rf)) {
            for (var i = 0; i < min(array_length(rf), MISTRIMULTI_FARM_EDITS); i++) {
                var give = rf[i];
                var item = is_array(give) && array_length(give) == 2 && is_string(give[0]) ? try_string_to_item_id(give[0]) : undefined;
                if (item == undefined || give[1] != 1) continue;
                if (is_array(res[$ "rq"]) && array_contains(res.rq, i)) {
                    item = mistrimulti_ranch_make_item(item);
                    item.infusion = Infusion.Quality;
                }
                ARI.give_item(item, 1);
            }
        }
    } catch (e) {
        mistrimulti_farm_fail(f, e);
    }
}

function mistrimulti_farm_perform(f, ls, res) {
    var here = mistrimulti_farm_current(ls);
    f.bypass++;
    try {
        if (here && is_array(res[$ "p"])) mistrimulti_farm_apply(ls, res.p, false);
        mistrimulti_farm_run(ls, res, here);
        mistrimulti_farm_adopt(ls, res);
    } catch (e) {
        mistrimulti_farm_fail(f, e, "do:" + mistrimulti_farm_spot(ls, res.x, res.y));
    }
    f.bypass--;
}

function mistrimulti_farm_adopt(ls, res) {
    var recs = [];
    if (is_array(res[$ "p"])) array_push(recs, res.p);
    if (is_array(res[$ "n"])) {
        for (var i = 0; i < min(array_length(res.n), 32); i++) array_push(recs, res.n[i]);
    }
    for (var j = 0; j < array_length(recs); j++) {
        var id = mistrimulti_farm_check(ls, recs[j]);
        if (id != undefined) mistrimulti_farm_refresh(ls, mistrimulti_farm_slot(ls, id, recs[j][1], recs[j][2]));
    }
    if (is_array(res[$ "g"])) {
        for (var k = 0; k < min(array_length(res.g), 32); k++) {
            var cell = res.g[k];
            var ni = is_array(cell) && array_length(cell) == 2 ? mistrimulti_farm_cell(ls, cell[0], cell[1]) : undefined;
            if (ni != undefined) mistrimulti_farm_refresh(ls, ni);
        }
    }
}

function mistrimulti_farm_new_doppel() {
    return new TangoDoppel();
}

function mistrimulti_farm_run(ls, res, here) {
    var x = res.x;
    var y = res.y;
    if (res.a == "harvest") {
        var node = here ? mistrimulti_farm_find(ls, x, y) : undefined;
        if (node != undefined && node[$ "renderer"] != undefined && instance_exists(node.renderer)) {
            interact(node);
            return;
        }
        var yi = res[$ "yi"];
        var item = is_array(yi) && array_length(yi) == 2 && is_string(yi[0]) ? try_string_to_item_id(yi[0]) : undefined;
        if (item != undefined && mistrimulti_farm_int(yi[1]) && yi[1] > 0 && yi[1] <= 64) ARI.give_item(item, yi[1]);
        return;
    }
    var itemid = here && is_string(res[$ "i"]) ? try_string_to_item_id(res.i) : undefined;
    if (itemid == undefined) return;
    var proto = ITEM_PROTOTYPES[itemid];
    var modifier = res[$ "c"] == 1 ? -1 : 0;
    var doppel = mistrimulti_farm_new_doppel();
    if (res.a == "chop") {
        if (chop_node(GRID, x, y, proto, modifier, doppel) == true) {
            ARI.gain_essence(1, 8 * (x + 1), 8 * (y + 1));
            ARI.modify_stamina(proto.stamina_cost);
        }
    } else if (res.a == "pick") {
        var picked = pick_node(GRID, x, y, proto, modifier, undefined, doppel);
        if (picked != PickResult.Nothing) {
            if (picked != PickResult.Furniture) {
                ARI.gain_essence(proto.quality + 1, 8 * (x + 1), 8 * (y + 1));
                ARI.modify_stamina(proto.stamina_cost);
            }
            if (picked == PickResult.DigSite) ARI.gain_xp(Skill.Archaeology, XpValue.break_dig_spot);
        }
    } else if (res.a == "dig") {
        var dug = shovel_node(GRID, x, y, doppel);
        if (has_flag(dug, ShovelResult.GIVE_ESSENCE)) {
            ARI.gain_essence(proto.quality + 1, 8 * (x + 1), 8 * (y + 1));
            ARI.modify_stamina(proto.stamina_cost);
        }
        if (has_flag(dug, ShovelResult.GAIN_DIG_SITE_EXPERIENCE)) ARI.gain_xp(Skill.Archaeology, XpValue.break_dig_spot);
    }
    doppel.resolve();
}

function mistrimulti_farm_debug() {
    var f = mistrimulti_farm_state();
    var ids = mistrimulti_farm_refs(f);
    var locs = [];
    for (var i = 0; i < array_length(ids); i++) {
        var ls = f.locs[$ string(ids[i])];
        if (!is_struct(ls)) continue;
        var sum = 0;
        for (var c = 0; c < array_length(ls.cs); c++) sum = (sum + ls.cs[c]) mod MISTRIMULTI_FARM_HASH;
        array_push(locs, { id: ls.ref, seeded: ls.seeded, silent: ls.silent, cursor: ls.cursor, digest: sum,
            want: array_length(ls.want), edits: array_length(ls.edits) });
    }
    return { errors: f.errors, idle: f.idle, pending: array_length(f.pending_keys), jobs: array_length(f.jobs),
        chunks: array_length(f.chunks), locs: locs };
}
