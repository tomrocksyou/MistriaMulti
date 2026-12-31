// Soil and water

function mistrimulti_terrain_grid(ref) {
    if (GRIDS == undefined) return undefined;
    if (ref == undefined) ref = LocationId.Farm;
    // "pq" is the priestess quarters, where the magic key is planted
    if (is_string(ref) && ref == "pq") return GRIDS[LocationId.PriestessQuarters];
    if (is_string(ref)) return mistrimulti_grid_by_ref(ref);
    return (is_real(ref) || is_int64(ref)) && ref == LocationId.Farm ? GRIDS[LocationId.Farm] : undefined;
}

function mistrimulti_terrain_here() {
    if (GRID == undefined) return undefined;
    var ref = GRID.dyn_index == undefined ? (CURRENT_LOCATION_ID == LocationId.Farm ? LocationId.Farm : undefined) : mistrimulti_grid_ref(GRID);
    if (GRID.dyn_index == undefined && CURRENT_LOCATION_ID == LocationId.PriestessQuarters) ref = "pq";
    return ref == undefined ? undefined : { grid: GRID, ref: ref };
}

function mistrimulti_terrain_tile(grid, x, y, grass = false) {
    if (grid == undefined || x < 0 || y < 0 || x+1 >= grid.dims.x || y+1 >= grid.dims.y) return undefined;
    var ni = grid.node_index_for_cell(x, y);
    if (grid.node_terrain_kind[ni] != TerrainKind.Ground) return undefined;
    var ground = grid.node_terrain_ground_kind[ni];
    if (ground != GroundKind.Dirt && ground != GroundKind.Soil && !(grass && ground == GroundKind.Grass)) return undefined;
    var tile = { x: x, y: y, g: ground, w: grid.node_terrain_is_watered[ni] == true };
    var look = grid.node_terrain_variant[ni];
    if (mistrimulti_terrain_look_ok(look, ground)) tile.v = look;
    return tile;
}

// Laid ground: dirt, grass and flowers that players put on the farm
function mistrimulti_terrain_look_ok(look, ground) {
    if (!is_real(look) && !is_int64(look)) return false;
    if (ground == GroundKind.Dirt) {
        return look == MainExteriorTileIndexes.DirtNormal || look == MainExteriorTileIndexes.DirtVariantOne
            || look == MainExteriorTileIndexes.DirtVariantTwo || look == MainExteriorTileIndexes.DirtVariantThree;
    }
    return ground == GroundKind.Grass && (look == MainExteriorTileIndexes.GrassNormal
        || look == MainExteriorTileIndexes.FlowerVariantOne || look == MainExteriorTileIndexes.FlowerVariantTwo
        || look == MainExteriorTileIndexes.GrassVariantOne || look == MainExteriorTileIndexes.GrassVariantTwo);
}

function mistrimulti_terrain_use_guard(item) {
    var r = __mistrimulti_runtime();
    if (!r.enabled || (r.mask == 0 && r.mode != "host") || !is_struct(item[$ "prototype"]) || item.prototype.use != ItemUse.PlaceTile) return undefined;
    if (CURRENT_LOCATION_ID != LocationId.Farm || GRID != GRIDS[LocationId.Farm]) return undefined;
    var laid = r[$ "laid"];
    if (!is_array(laid)) {
        laid = [];
        r.laid = laid;
    }
    if (array_length(laid) >= 256) return undefined;
    var kind = item.prototype.tile_placement;
    array_push(laid, { cx: obj_ari.cell_select.x, cy: obj_ari.cell_select.y, g: kind.ground_kind, v: kind.index });
    return undefined;
}

function mistrimulti_terrain_laid_watch(r) {
    var laid = r[$ "laid"];
    if (!is_array(laid) || GRIDS == undefined) return;
    var farm = GRIDS[LocationId.Farm];
    while (array_length(laid) > 0) {
        var d = laid[0];
        if (farm.node_terrain_variant[farm.node_index_for_cell(d.cx, d.cy)] == d.v) {
            var data = { x: (d.cx div 2) * 2, y: (d.cy div 2) * 2, g: d.g, v: d.v };
            var sent = r.mode == "host" ? mistrimulti_event_emit("terrain_looks", data)
                : mistrimulti_event_request("terrain_look", data) != undefined;
            if (!sent) return;
            if (r.mode == "join") r.dirty_world = true;
            else mistrimulti_terrain_look_keep(r, data);
        }
        array_delete(laid, 0, 1);
    }
}

function mistrimulti_terrain_look_apply(data) {
    if (!is_struct(data) || GRIDS == undefined) return false;
    var farm = GRIDS[LocationId.Farm];
    if (farm == undefined || !is_real(data[$ "x"]) || !is_real(data[$ "y"])) return false;
    if (data.x < 0 || data.y < 0 || data.x mod 2 != 0 || data.y mod 2 != 0 || data.x + 1 >= farm.dims.x || data.y + 1 >= farm.dims.y) return false;
    var ni = farm.node_index_for_cell(data.x, data.y);
    if (farm.node_terrain_kind[ni] != TerrainKind.Ground || farm.node_terrain_ground_kind[ni] != data[$ "g"]) return false;
    if (!mistrimulti_terrain_look_ok(data[$ "v"], data.g)) return false;
    farm.node_terrain_variant[ni] = data.v;
    if (GRID == farm && farm.is_setup) farm.update_tilemap_for_node(data.x, data.y);
    return true;
}

function mistrimulti_terrain_look_request(player, data, ctx) {
    var r = __mistrimulti_runtime();
    var peer = mistrimulti_peer_seen(player);
    if (player == r.id || !is_struct(peer) || peer[$ "active"] != true || !is_struct(data) || GRIDS == undefined) return {};
    if (!is_real(data[$ "x"]) || !is_real(data[$ "y"]) || peer.room != mistrimulti_room_of_grid(GRIDS[LocationId.Farm])) return {};
    if (point_distance(peer.x, peer.y, data.x * 8, data.y * 8) > 1024 || !mistrimulti_terrain_look_apply(data)) return {};
    mistrimulti_terrain_look_keep(r, data);
    return { x: data.x, y: data.y, g: data.g, v: data.v };
}

function mistrimulti_terrain_look_event(player, data, ctx) {
    if (player != 0 || __mistrimulti_runtime().mode != "join" || !is_struct(data)) return true;
    if (!is_array(data[$ "all"])) mistrimulti_terrain_look_apply(data);
    else for (var i = 0; i < min(array_length(data.all), 40); i++) mistrimulti_terrain_look_apply(data.all[i]);
    return true;
}

// What was laid since the host started: the world a new guest downloads may be older
function mistrimulti_terrain_look_keep(r, data) {
    if (!is_struct(r[$ "laid_today"])) r.laid_today = {};
    r.laid_today[$ string(data.x) + "," + string(data.y)] = { x: data.x, y: data.y };
}

// Ground turned back into grass today: the snapshot for a new guest only lists dirt and soil
function mistrimulti_terrain_dug(r, tile, ref) {
    if (tile.g == GroundKind.Grass && !is_string(ref)) mistrimulti_terrain_look_keep(r, tile);
}

function mistrimulti_terrain_look_stream(r) {
    var jobs = r[$ "look_jobs"];
    if (!is_array(jobs) || array_length(jobs) == 0 || GRIDS == undefined) return;
    var job = jobs[0];
    var farm = GRIDS[LocationId.Farm];
    var known = is_struct(r[$ "laid_today"]) ? r.laid_today : {};
    var names = struct_get_names(known);
    var out = [];
    var grass = [];
    while (job.pos < array_length(names) && array_length(out) < 40) {
        var at = known[$ names[job.pos]];
        var ni = farm.node_index_for_cell(at.x, at.y);
        job.pos++;
        array_push(out, { x: at.x, y: at.y, g: farm.node_terrain_ground_kind[ni], v: farm.node_terrain_variant[ni] });
        var turf = mistrimulti_terrain_tile(farm, at.x, at.y, true);
        if (turf != undefined && turf.g == GroundKind.Grass) array_push(grass, turf);
    }
    if (array_length(grass) > 0) mistrimulti_event_emit("terrain_snapshot", { tiles: grass }, job.slot);
    if (array_length(out) > 0) mistrimulti_event_emit("terrain_looks", { all: out }, job.slot);
    if (job.pos >= array_length(names)) array_delete(jobs, 0, 1);
}

function mistrimulti_tool_targets(value, ctx) {
    var r = __mistrimulti_runtime();
    try {
        mistrimulti_trace("tool_targets", r.mode + " tool " + string(ctx.item.prototype.tool_type) + " cells " + string(value.count())
            + " enabled " + string(r.enabled) + " depth " + string(r.apply_depth) + " mask " + string(r.mask)
            + " loc " + string(CURRENT_LOCATION_ID) + " farm " + string(LocationId.Farm));
    } catch (e) { mistrimulti_trace("tool_targets", "trace failed: " + string(e)); }
    if (!r.enabled || r.apply_depth > 0 || GRID == undefined) return undefined;
    if (mistrimulti_terrain_here() == undefined) return undefined;
    var tool = ctx.item.prototype.tool_type;
    var dig = tool == ToolType.Shovel && GRID == GRIDS[LocationId.Farm];
    // a host alone remembers what it dug for a friend who joins later
    if (r.mask == 0 && !(dig && r.mode == "host")) return undefined;
    if (tool != ToolType.Hoe && tool != ToolType.WateringCan && !dig) return undefined;
    for (var i = 0; i < min(value.count(), 64); i++) {
        var cell = value.get(i);
        var x = floor(cell.x / 2) * 2;
        var y = floor(cell.y / 2) * 2;
        var tile = mistrimulti_terrain_tile(GRID, x, y, dig);
        if (tile == undefined) continue;
        var found = false;
        for (var j = 0; j < array_length(r.watches); j++) {
            var watch = r.watches[j];
            if (watch.x == x && watch.y == y) { watch.until = r.ticks + 90; found = true; break; }
        }
        if (!found && array_length(r.watches) < 256) {
            array_push(r.watches, { x: x, y: y, before: tile, until: r.ticks + 90 });
        }
        r.watch_grid = GRID;
    }
    return undefined;
}

// Green Thumb waters a freshly sown tile without a watering can
function mistrimulti_terrain_sown(grid, x, y) {
    var r = __mistrimulti_runtime();
    if (grid != GRID || r.mask == 0 || mistrimulti_terrain_here() == undefined || !is_array(r[$ "watches"])) return;
    x = floor(x / 2) * 2;
    y = floor(y / 2) * 2;
    var tile = mistrimulti_terrain_tile(grid, x, y);
    if (tile == undefined || tile.g != GroundKind.Soil || array_length(r.watches) >= 256) return;
    if (r[$ "watch_grid"] != GRID) {
        r.watches = [];
        r.watch_grid = GRID;
    }
    for (var i = 0; i < array_length(r.watches); i++) if (r.watches[i].x == x && r.watches[i].y == y) return;
    tile.w = false;
    array_push(r.watches, { x: x, y: y, before: tile, until: r.ticks + 180 });
}

function mistrimulti_watch_changes() {
    var r = __mistrimulti_runtime();
    var here = mistrimulti_terrain_here();
    mistrimulti_terrain_rain_watch(r, here);
    mistrimulti_terrain_chores_watch(r);
    mistrimulti_terrain_laid_watch(r);
    if (here == undefined || r[$ "watch_grid"] != GRID) { r.watches = []; r.watch_grid = GRID; return; }
    for (var i = array_length(r.watches)-1; i >= 0; i--) {
        var watch = r.watches[i];
        var after = mistrimulti_terrain_tile(GRID, watch.x, watch.y, true);
        if (after != undefined && (after.g != watch.before.g || after.w != watch.before.w)) {
            var data = { tiles: [after], before: watch.before };
            if (is_string(here.ref)) data.l = here.ref;
            var sent = r.mode == "host" ? mistrimulti_event_emit("terrain_commit", data)
                : mistrimulti_event_request("terrain", data) != undefined;
            mistrimulti_trace("terrain_send", r.mode + " " + string(watch.x) + "," + string(watch.y) + " " + json_stringify(watch.before)
                + " -> " + json_stringify(after) + (sent ? " sent" : " NOT sent"));
            if (sent) {
                if (r.mode == "join") r.dirty_world = true;
                else mistrimulti_terrain_dug(r, after, here.ref);
                array_delete(r.watches, i, 1);
            }
        } else if (r.ticks > watch.until || after == undefined) {
            array_delete(r.watches, i, 1);
        }
    }
}

function mistrimulti_valid_tile(tile, grid) {
    if (!is_struct(tile) || !is_real(tile[$ "x"]) || !is_real(tile[$ "y"])) return false;
    if (tile.x != floor(tile.x) || tile.y != floor(tile.y) || tile.x mod 2 != 0 || tile.y mod 2 != 0) return false;
    if (tile.x < 0 || tile.y < 0 || tile.x+1 >= grid.dims.x || tile.y+1 >= grid.dims.y) return false;
    if (tile[$ "g"] != GroundKind.Dirt && tile[$ "g"] != GroundKind.Soil && tile[$ "g"] != GroundKind.Grass) return false;
    if (typeof(tile[$ "w"]) != "bool") return false;
    if (tile[$ "v"] != undefined && !mistrimulti_terrain_look_ok(tile.v, tile.g)) return false;
    return true;
}

function mistrimulti_apply_terrain(tile, ref = undefined) {
    var r = __mistrimulti_runtime();
    if (GRIDS == undefined) return false;
    var farm = mistrimulti_terrain_grid(ref);
    if (farm == undefined || !mistrimulti_valid_tile(tile, farm)) return false;
    var ni = farm.node_index_for_cell(tile.x, tile.y);
    if (farm.node_terrain_kind[ni] != TerrainKind.Ground) return false;
    if (r.mode != "join" && tile.g != GroundKind.Soil && farm.node_object_id[ni] != undefined
        && object_id_to_object_category(farm.node_object_id[ni]) == ObjectCategory.Crop) return false;
    r.apply_depth++;
    try {
        farm.write_ground(tile.x, tile.y, tile.g);
        farm.node_terrain_variant[ni] = tile[$ "v"];
        water_chunk(farm, tile.x, tile.y, tile.w && tile.g == GroundKind.Soil);
        if (GRID == farm && farm.is_setup) farm.update_tilemap_for_node(tile.x, tile.y);
        r.dirty_world = r.mode == "join" || r.dirty_world;
    } catch (e) {
        r.apply_depth--;
        mmapi_warn_rate_limited("mistrimulti_terrain", "mistrimulti", "A farm update could not be applied: " + string(e));
        return false;
    }
    r.apply_depth--;
    return true;
}

// A scene in which the farm work is done for the player (March's eight hearts, a wedding) waters the farm on that game only
function mistrimulti_terrain_chores_watch(r) {
    var chores = false;
    try { chores = MIST.is_running() && is_struct(MIST.active_cutscene) && MIST.active_cutscene[$ "handle_farm_chores"] == true; } catch (e) {}
    if (chores) { r.chores = true; return; }
    if (r[$ "chores"] != true) return;
    var houses = mistrimulti_terrain_greenhouses();
    if (r.mode == "host") mistrimulti_terrain_job(r, undefined, -1);
    else if (mistrimulti_event_request("terrain_rain", { chores: true }) == undefined) return;
    for (var h = 0; h < array_length(houses); h++) {
        var ref = mistrimulti_building_ref(houses[h]);
        if (r.mode == "host") mistrimulti_terrain_job(r, ref, -1);
        else mistrimulti_event_request("terrain_rain", { chores: true, l: ref });
    }
    r.chores = false;
}

function mistrimulti_terrain_rain_watch(r, here) {
    var spell = false;
    try { spell = WEATHER.under_spell == true; } catch (e) {}
    if (!spell) { r.rain_done = false; return; }
    if (r[$ "rain_done"] == true || here == undefined) return;
    if (is_string(here.ref) && here.ref == "pq") return; // indoors: no rain
    var ref = is_string(here.ref) ? here.ref : undefined;
    if (r.mode == "host") {
        mistrimulti_terrain_job(r, ref, -1);
        r.rain_done = true;
    } else {
        r.rain_done = mistrimulti_event_request("terrain_rain", ref == undefined ? {} : { l: ref }) != undefined;
    }
}

function mistrimulti_terrain_register_events() {
    mistrimulti_event_register("terrain", { on_request: mistrimulti_terrain_request, on_result: mistrimulti_terrain_event });
    mistrimulti_event_register("terrain_commit", { on_event: mistrimulti_terrain_event, on_peer: mistrimulti_terrain_peer });
    mistrimulti_event_register("terrain_snapshot", { on_event: mistrimulti_terrain_event });
    mistrimulti_event_register("terrain_rain", { on_request: mistrimulti_terrain_rain });
    mistrimulti_event_register("terrain_look", { on_request: mistrimulti_terrain_look_request, on_result: mistrimulti_terrain_look_event });
    mistrimulti_event_register("terrain_looks", { on_event: mistrimulti_terrain_look_event });
    mistrimulti_event_register("terrain_hello", { on_request: mistrimulti_terrain_hello });
}

function mistrimulti_terrain_resync() {
    var r = __mistrimulti_runtime();
    var day = total_days();
    if (r.mode == "join" && r[$ "terrain_day"] != undefined && r.terrain_day != day
        && mistrimulti_event_request("terrain_hello", {}) == undefined) return;
    r.terrain_day = day;
}

function mistrimulti_terrain_rain(player, data, ctx) {
    var r = __mistrimulti_runtime();
    var peer = mistrimulti_peer_seen(player);
    if (player == r.id || !is_struct(peer) || peer[$ "active"] != true || !is_struct(data) || GRIDS == undefined) return {};
    var ref = data[$ "l"];
    if (ref != undefined && (!is_string(ref) || ref == "pq")) return {};
    var grid = mistrimulti_terrain_grid(ref);
    if (grid == undefined || (peer.room != mistrimulti_room_of_grid(grid) && data[$ "chores"] != true)) return {};
    var width = grid.dims.x div 2;
    var count = width * (grid.dims.y div 2);
    for (var i = 0; i < count; i++) {
        var x = (i mod width) * 2;
        var y = (i div width) * 2;
        var tile = mistrimulti_terrain_tile(grid, x, y);
        if (tile != undefined && tile.g == GroundKind.Soil && !tile.w && can_water_node(grid, grid.node_index_for_cell(x, y))) {
            mistrimulti_apply_terrain({ x: x, y: y, g: GroundKind.Soil, w: true }, ref);
        }
    }
    mistrimulti_terrain_job(r, ref, -1);
    return {};
}

function mistrimulti_terrain_hello(player, data, ctx) {
    var r = __mistrimulti_runtime();
    var peer = r.peers[player];
    if (player == r.id || !is_struct(peer) || peer[$ "active"] != true) return {};
    mistrimulti_terrain_job(r, undefined, player);
    mistrimulti_terrain_job(r, "pq", player);
    var houses = mistrimulti_terrain_greenhouses();
    for (var h = 0; h < array_length(houses); h++) mistrimulti_terrain_job(r, mistrimulti_building_ref(houses[h]), player);
    return {};
}

function mistrimulti_terrain_request(player, data, ctx) {
    var r = __mistrimulti_runtime();
    var none = { tiles: [] };
    var peer = mistrimulti_peer_seen(player);
    if (player == r.id || !is_struct(peer) || peer[$ "active"] != true || !is_struct(data)) { mistrimulti_trace("terrain_req", "refused: player " + string(player) + " not active"); return none; }
    if (!is_array(data[$ "tiles"]) || array_length(data.tiles) != 1 || GRIDS == undefined) { mistrimulti_trace("terrain_req", "refused: bad tiles"); return none; }
    var ref = data[$ "l"];
    var farm = mistrimulti_terrain_grid(ref);
    if (farm == undefined) { mistrimulti_trace("terrain_req", "refused: unknown place " + string(ref)); return none; }
    var tile = data.tiles[0];
    var before = data[$ "before"];
    if (!mistrimulti_valid_tile(tile, farm) || !mistrimulti_valid_tile(before, farm)) { mistrimulti_trace("terrain_req", "refused: invalid tile " + json_stringify(data)); return none; }
    var near = peer.room == mistrimulti_room_of_grid(farm) && point_distance(peer.x, peer.y, tile.x*8, tile.y*8) <= 256;
    if (!near) mistrimulti_trace("terrain_req", "refused: guest at " + string(peer.room) + " " + string(peer.x) + "," + string(peer.y) + " tile " + string(tile.x) + "," + string(tile.y));
    var dug = tile.g == GroundKind.Grass || before.g == GroundKind.Grass;
    var whole = farm == GRIDS[LocationId.Farm];
    if (dug && !whole) return none;
    var current = mistrimulti_terrain_tile(farm, tile.x, tile.y, whole);
    if (current == undefined) { mistrimulti_trace("terrain_req", "refused: no ground at " + string(tile.x) + "," + string(tile.y)); return none; }
    var applied = false;
    if (near && current.g == before.g && (current.w == before.w || tile.g != current.g)) applied = mistrimulti_apply_terrain(tile, ref);
    mistrimulti_trace("terrain_req", "host " + json_stringify(current) + " guest before " + json_stringify(before) + " after " + json_stringify(tile) + (applied ? " applied" : " NOT applied"));
    var committed = mistrimulti_terrain_tile(farm, tile.x, tile.y, whole);
    if (committed == undefined) return none;
    if (applied) mistrimulti_terrain_dug(r, committed, ref);
    var res = { tiles: [committed] };
    if (ref != undefined) res.l = ref;
    return res;
}

function mistrimulti_terrain_event(player, data, ctx) {
    var r = __mistrimulti_runtime();
    var host = r.peers[0];
    if (player != 0 || r.mode != "join" || !is_struct(host) || host[$ "active"] != true || !is_struct(data)) return true;
    if (!is_array(data[$ "tiles"]) || array_length(data.tiles) > 64) return true;
    var ref = data[$ "l"];
    if (ref != undefined && !is_string(ref)) return true;
    for (var i = 0; i < array_length(data.tiles); i++) mistrimulti_apply_terrain(data.tiles[i], ref);
    return true;
}

function mistrimulti_terrain_peer(slot, joined, stream) {
    var r = __mistrimulti_runtime();
    if (!joined || r.mode != "host") return;
    r.snapshot_pending = true;
    if (!is_array(r[$ "look_jobs"])) r.look_jobs = [];
    array_push(r.look_jobs, { slot: slot, pos: 0 });
}

function mistrimulti_terrain_greenhouses() {
    var out = [];
    var all = mistrimulti_buildings();
    for (var i = 0; i < array_length(all); i++) {
        if (all[i].prototype.player_building_kind == PlayerBuildingKind.Greenhouse) array_push(out, all[i]);
    }
    return out;
}

function mistrimulti_terrain_job(r, ref, slot) {
    var jobs = r[$ "terrain_jobs"];
    if (!is_array(jobs)) {
        jobs = [];
        r.terrain_jobs = jobs;
    }
    for (var i = 0; i < array_length(jobs); i++) {
        if (jobs[i].ref == ref && jobs[i].slot == slot) {
            jobs[i].cursor = 0;
            return;
        }
    }
    if (array_length(jobs) < 32) array_push(jobs, { ref: ref, slot: slot, cursor: 0 });
}

function mistrimulti_terrain_rooms(r) {
    var seen = r[$ "terrain_room"];
    if (!is_array(seen)) {
        seen = array_create(8, "");
        r.terrain_room = seen;
    }
    for (var slot = 1; slot < 8; slot++) {
        var peer = r.peers[slot];
        var room = (r.mask & (1 << slot)) != 0 && is_struct(peer) && is_string(peer[$ "room"]) ? peer.room : "";
        if (room == seen[slot]) continue;
        seen[slot] = room;
        if (room == "") continue;
        var houses = mistrimulti_terrain_greenhouses();
        for (var k = 0; k < array_length(houses); k++) {
            if (mistrimulti_room_of_building(houses[k]) == room) mistrimulti_terrain_job(r, mistrimulti_building_ref(houses[k]), slot);
        }
    }
}

function mistrimulti_terrain_send(grid, cursor, ref, slot) {
    var tiles = [];
    var width = grid.dims.x div 2;
    var count = width * (grid.dims.y div 2);
    var visited = 0;
    while (cursor < count && array_length(tiles) < 32 && visited < 128) {
        var x = (cursor mod width) * 2;
        var y = (cursor div width) * 2;
        var tile = mistrimulti_terrain_tile(grid, x, y);
        // only the hoed bed in the priestess quarters: the rest of that floor is left alone
        if (tile != undefined && (tile.g == GroundKind.Soil || !is_string(ref) || ref != "pq")) array_push(tiles, tile);
        cursor++;
        visited++;
    }
    if (array_length(tiles) > 0) {
        var data = { tiles: tiles };
        if (ref != undefined) data.l = ref;
        mistrimulti_event_emit("terrain_snapshot", data, slot);
    }
    return cursor >= count ? -1 : cursor;
}

function mistrimulti_stream_terrain() {
    var r = __mistrimulti_runtime();
    if (r.mode != "host" || r.mask == 0 || GRIDS == undefined) return;
    var farm = GRIDS[LocationId.Farm];
    if (farm == undefined) return;
    mistrimulti_terrain_rooms(r);
    if (r.snapshot_pending && r.terrain_cursor < 0) {
        r.terrain_cursor = 0;
        r.snapshot_pending = false;
        var houses = mistrimulti_terrain_greenhouses();
        for (var h = 0; h < array_length(houses); h++) mistrimulti_terrain_job(r, mistrimulti_building_ref(houses[h]), -1);
        mistrimulti_terrain_job(r, "pq", -1);
    }
    if (mistrimulti_event_backlog() >= 16 || !mistrimulti_event_can_emit(2)) return;
    mistrimulti_terrain_look_stream(r);
    if (r.terrain_cursor >= 0) {
        r.terrain_cursor = mistrimulti_terrain_send(farm, r.terrain_cursor, undefined, -1);
        return;
    }
    var jobs = r[$ "terrain_jobs"];
    if (!is_array(jobs) || array_length(jobs) == 0) return;
    var job = jobs[0];
    var grid = mistrimulti_terrain_grid(job.ref);
    if (grid == undefined || (job.slot >= 0 && (r.mask & (1 << job.slot)) == 0)) {
        array_delete(jobs, 0, 1);
        return;
    }
    job.cursor = mistrimulti_terrain_send(grid, job.cursor, job.ref, job.slot);
    if (job.cursor < 0) array_delete(jobs, 0, 1);
}
