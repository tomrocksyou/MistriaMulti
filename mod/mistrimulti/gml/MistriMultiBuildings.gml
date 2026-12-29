// Building interiors

#macro MISTRIMULTI_BLD_MAX 24

function mistrimulti_building_ref(building) {
    return "b" + string(building.top_left_x) + "_" + string(building.top_left_y);
}

function mistrimulti_buildings() {
    var out = [];
    try {
        if (GRIDS == undefined || DYNAMIC_GRIDS == undefined) return out;
        var list = get_buildings();
        for (var i = 0; i < list.count() && array_length(out) < MISTRIMULTI_BLD_MAX; i++) {
            var b = list.get(i);
            if (b[$ "dyn_index"] != undefined && DYNAMIC_GRIDS.get(b.dyn_index) != undefined) array_push(out, b);
        }
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_buildings", "mistrimulti", "The buildings could not be listed: " + string(e));
        return [];
    }
    return out;
}

function mistrimulti_building_by_ref(ref) {
    if (!is_string(ref) || string_length(ref) > 16) return undefined;
    var all = mistrimulti_buildings();
    for (var i = 0; i < array_length(all); i++) {
        if (mistrimulti_building_ref(all[i]) == ref) return all[i];
    }
    return undefined;
}

function mistrimulti_building_by_dyn(dyn) {
    if (dyn == undefined) return undefined;
    var all = mistrimulti_buildings();
    for (var i = 0; i < array_length(all); i++) {
        if (all[i].dyn_index == dyn) return all[i];
    }
    return undefined;
}

function mistrimulti_building_refs() {
    var out = [];
    var all = mistrimulti_buildings();
    for (var i = 0; i < array_length(all); i++) array_push(out, mistrimulti_building_ref(all[i]));
    return out;
}

function mistrimulti_grid_ref(grid) {
    if (grid == undefined) return undefined;
    if (grid.dyn_index == undefined) return GRIDS != undefined && GRIDS[grid.location_id] == grid ? grid.location_id : undefined;
    var b = mistrimulti_building_by_dyn(grid.dyn_index);
    return b == undefined ? undefined : mistrimulti_building_ref(b);
}

function mistrimulti_grid_by_ref(ref) {
    if (GRIDS == undefined) return undefined;
    if (is_string(ref)) {
        var b = mistrimulti_building_by_ref(ref);
        return b == undefined ? undefined : DYNAMIC_GRIDS.get(b.dyn_index);
    }
    if (!is_real(ref) || ref != floor(ref) || ref < 0 || ref >= LocationId.LEN) return undefined;
    var g = GRIDS[ref];
    return g == undefined || g.dyn_index != undefined ? undefined : g;
}

function mistrimulti_room_part(grid) {
    if (grid.dyn_index == undefined) return string(undefined);
    var b = mistrimulti_building_by_dyn(grid.dyn_index);
    return b == undefined ? string(grid.dyn_index) : mistrimulti_building_ref(b);
}

function mistrimulti_room_of_grid(grid) {
    return location_id_to_string(grid.location_id) + ":" + mistrimulti_room_part(grid);
}

function mistrimulti_room_of_building(building) {
    return location_id_to_string(building.prototype.location_id) + ":" + mistrimulti_building_ref(building);
}
