// MistriaMulti dev kit: shortcuts for testing multiplayer in the real game. NOT part of the release (scripts/make-release.sh
// and Install-Mod.bat ship only mod/mistrimulti). See devkit/README.md.
//
// Every command is a debug function (MMAPI debug agent, `debug_enabled` in mmapi.json) so a script can drive two games
// through their control.json files, and a few are hotkeys:
//   Ctrl+F5  host / single player: the game's own "full start" farm (crops, fruit trees, a large coop and a large barn with
//            animals of every kind, a greenhouse, a mini museum)
//   Ctrl+F4  this player: a ranch kit (hay, feed, treats, seeds, a chest, an auto feeder) and 5000 gold
//
// Results go to the MMAPI log as "devkit: ..." and to a notification.

function __mmdev_say(text) {
    try { mmapi_log_info("mistrimulti_devkit", "devkit: " + string(text)); mmapi_log_flush("mistrimulti_devkit"); } catch (e) {}
    try { create_notification(ANCHOR.wrap_for_local(string(text))); } catch (e) {}
    return text;
}

// "host", "join" or "off", from MistriaMulti's runtime when it is installed.
function __mmdev_mode() {
    var r = global[$ "__mistrimulti"];
    return is_struct(r) && is_string(r[$ "mode"]) ? r.mode : "off";
}

function __mmdev_in_world() {
    return instance_exists(obj_ari) && is_array(global[$ "__grids"]);
}

// The game's own debug console ("Bugger"), created on first use: release builds do not make it.
function mmdev_bugger(command) {
    if (!is_string(command) || command == "") return __mmdev_say("bugger: give a command");
    try {
        if (global[$ "__bugger"] == undefined) {
            BUGGER = new Bugger();
            bugger_initialize();
        }
        BUGGER.execute_command(command);
        return __mmdev_say("bugger: ran " + command);
    } catch (e) {
        return __mmdev_say("bugger failed: " + string(e));
    }
}

function mmdev_full_start() {
    if (!__mmdev_in_world()) return __mmdev_say("full start: load a world first");
    if (__mmdev_mode() == "join") return __mmdev_say("full start: only the host (or single player) can do this");
    try {
        full_start_farm_setup(GRIDS[LocationId.Farm]);
        try { setup_room(); } catch (e2) {}
        return __mmdev_say("full start: farm, coop, barn, animals, greenhouse and mini museum made. Sleep to save, then guests join.");
    } catch (e) {
        return __mmdev_say("full start failed: " + string(e));
    }
}

function mmdev_give(item_name, count = 1) {
    if (!__mmdev_in_world()) return __mmdev_say("give: load a world first");
    var id = try_string_to_item_id(string(item_name));
    if (id == undefined) return __mmdev_say("give: no item " + string(item_name));
    var n = is_real(count) ? clamp(floor(count), 1, 999) : 1;
    ARI.give_item(id, n, false, false, false);
    return __mmdev_say("give: " + string(n) + " " + string(item_name));
}

function mmdev_ranch_kit() {
    var kit = [["hay", 30], ["quality_hay", 10], ["quality_small_animal_feed", 30], ["heart_shaped_cow_treat", 3],
        ["heart_shaped_chicken_treat", 3], ["seed_turnip", 20], ["seed_carrot", 20], ["seed_strawberry", 10],
        ["basic_wood_chest_medium", 2], ["auto_feeder", 1], ["small_animal_seesaw", 1]];
    var given = 0;
    for (var i = 0; i < array_length(kit); i++) {
        var id = try_string_to_item_id(kit[i][0]);
        if (id == undefined) { __mmdev_say("kit: no item " + kit[i][0]); continue; }
        ARI.give_item(id, kit[i][1], false, false, false);
        given++;
    }
    try { ARI.modify_gold(5000); } catch (e) {}
    return __mmdev_say("kit: " + string(given) + " kinds of items and 5000 gold");
}

// Where this player is and what the ranch looks like here: compared between games by the test driver.
function mmdev_state() {
    var out = { mode: __mmdev_mode(), in_world: __mmdev_in_world() };
    if (!out.in_world) return out;
    out.loc = location_id_to_string(CURRENT_LOCATION_ID);
    out.dyn = CURRENT_DYN_INDEX;
    out.x = obj_ari.x;
    out.y = obj_ari.y;
    out.gold = ARI.gold;
    try { out.time = CLOCK.time; } catch (e) {}
    var held = ARI.inventory.slots;
    out.inventory = [];
    try {
        for (var i = 0; i < held.count(); i++) {
            var s = held.get(i);
            if (s != undefined && s[$ "item"] != undefined && s.count > 0) {
                array_push(out.inventory, item_id_to_string(s.item.item_id) + "x" + string(s.count));
            }
        }
    } catch (e) { out.inventory = string(e); }
    out.buildings = [];
    try {
        var list = get_buildings();
        for (var b = 0; b < list.count(); b++) {
            var bd = list.get(b);
            var rec = { obj: object_id_to_string(bd.object_id), x: bd.top_left_x, y: bd.top_left_y, dyn: bd[$ "dyn_index"], animals: [] };
            if (bd.prototype.player_building_kind == PlayerBuildingKind.Stable) {
                var animals = bd.stable.animals();
                for (var a = 0; a < animals.count(); a++) {
                    var an = animals.get(a);
                    array_push(rec.animals, { name: an.name, kind: animal_kind_to_string(an.kind), hp: an.heart_points,
                        ate: an.has_eaten, pat: an.has_been_pat, age: an.days_old });
                }
            }
            array_push(out.buildings, rec);
        }
    } catch (e) { out.buildings_error = string(e); }
    return out;
}

// Leaving a room while one of the game's scenes plays crashed the game (the scene went on animating actors that were gone).
function __mmdev_scene_playing() {
    try { return MIST.is_running(); } catch (e) { return false; }
}

function mmdev_goto(name) {
    if (__mmdev_scene_playing()) return __mmdev_say("goto: a scene is playing; try again when it ends");
    return mmdev_bugger("goto " + string(name));
}

// ---- driving a player for two-game tests: go into a building, stand next to an animal, pet, save --------------------------

// The building whose top-left tile is (x, y) on the farm, or undefined.
function __mmdev_building_at(tx, ty) {
    var list = get_buildings();
    for (var b = 0; b < list.count(); b++) {
        var bd = list.get(b);
        if (bd.top_left_x == tx && bd.top_left_y == ty) return bd;
    }
    return undefined;
}

// Walks in (the game's own taxi, instantly) to the inside of the building at farm tile (x, y): 72 52 barn, 100 52 coop, ...
function mmdev_enter(tx, ty) {
    if (!__mmdev_in_world()) return __mmdev_say("enter: load a world first");
    var bd = __mmdev_building_at(tx, ty);
    if (__mmdev_scene_playing()) return __mmdev_say("enter: a scene is playing; try again when it ends");
    if (bd == undefined || bd[$ "dyn_index"] == undefined) return __mmdev_say("enter: no building with a room at " + string(tx) + "," + string(ty));
    goto_dynamic_location(bd.dyn_index, true);
    return __mmdev_say("enter: going into " + object_id_to_string(bd.object_id));
}

// The animal of this name in this room (an obj_player_animal), or undefined.
function __mmdev_animal_inst(name) {
    var found = undefined;
    with (obj_player_animal) {
        if (found == undefined && is_struct(self[$ "me"]) && self.me.name == name) found = id;
    }
    return found;
}

// Puts the player just right of the animal, facing it, so a press of the interact key pets or feeds it as a player would.
function mmdev_near(name) {
    if (!__mmdev_in_world()) return __mmdev_say("near: load a world first");
    var inst = __mmdev_animal_inst(string(name));
    if (inst == undefined) return __mmdev_say("near: no animal " + string(name) + " in this room");
    obj_ari.x = inst.x + 14;
    obj_ari.y = inst.y;
    obj_ari.cardinal = Cardinal.West;
    obj_ari.par.set_cardinal(Cardinal.West);
    return __mmdev_say("near: next to " + string(name) + " at " + string(inst.x) + "," + string(inst.y));
}

// Pets the named animal the way the game does on a press (the animal's own pet()), wherever it is. MistriaMulti treats it as
// the player's action (on a guest it is reported to the host).
function mmdev_pet(name) {
    if (!__mmdev_in_world()) return __mmdev_say("pet: load a world first");
    var list = get_buildings();
    for (var b = 0; b < list.count(); b++) {
        var bd = list.get(b);
        if (bd.prototype.player_building_kind != PlayerBuildingKind.Stable) continue;
        var animals = bd.stable.animals();
        for (var a = 0; a < animals.count(); a++) {
            var an = animals.get(a);
            if (an.name != name) continue;
            if (!an.can_pet()) return __mmdev_say("pet: " + string(name) + " was already petted today");
            an.pet();
            return __mmdev_say("pet: petted " + string(name) + ", hearts " + string(an.heart_points));
        }
    }
    return __mmdev_say("pet: no animal " + string(name));
}

// Drops n of an item on the ground next to the player, the way the game drops things (drop_item).
function mmdev_drop(item_name, count = 1) {
    if (!__mmdev_in_world()) return __mmdev_say("drop: load a world first");
    var id = try_string_to_item_id(string(item_name));
    if (id == undefined) return __mmdev_say("drop: no item " + string(item_name));
    var n = is_real(count) ? clamp(floor(count), 1, 20) : 1;
    var list = [];
    for (var i = 0; i < n; i++) array_push(list, new LiveItem(id));
    drop_item(list, obj_ari.x, obj_ari.y + 16);
    return __mmdev_say("drop: " + string(n) + " " + string(item_name));
}

// Loose items here and the items this room keeps for later (the game's lost items of the room).
function mmdev_items() {
    if (!__mmdev_in_world()) return { in_world: false };
    var here = [];
    with (obj_item) array_push(here, item_id_to_string(self.item_id) + "x" + string(self.items.count()) + "@" + string(round(x)) + "," + string(round(y)));
    var kept = 0;
    try { kept = GRID.lost_items.count(); } catch (e) {}
    return { loc: location_id_to_string(CURRENT_LOCATION_ID), here: here, kept: kept };
}

// Host / single player: saves the world where the player stands (the journal's save), so a guest can download it.
function mmdev_save() {
    if (!__mmdev_in_world()) return __mmdev_say("save: load a world first");
    if (__mmdev_mode() == "join") return __mmdev_say("save: only the host saves the world");
    try {
        ARI.save_position = new LocationPosition(CURRENT_LOCATION_ID, Vec2(obj_ari.x, obj_ari.y));
        save_game(exact_save_path(Game.unique_identifier, false));
        return __mmdev_say("save: saved");
    } catch (e) {
        return __mmdev_say("save failed: " + string(e));
    }
}

// The end-of-day summary waits for a press of "Next day" (the interact key); this presses it, for a game nobody is at.
function mmdev_eod_next() {
    var m = undefined;
    try { m = ANCHOR.get_menu(Menu.Eod); } catch (e) {}
    if (m == undefined) return __mmdev_say("eod: no end-of-day summary is open");
    try {
        var cb = m.next_day_button.event_callbacks.tap;
        cb.func();
        return __mmdev_say("eod: pressed Next day");
    } catch (e) {
        return __mmdev_say("eod failed: " + string(e));
    }
}

// Puts the player at (x, y) in this room (pixels), facing south.
function mmdev_tp(xx, yy) {
    if (!__mmdev_in_world()) return __mmdev_say("tp: load a world first");
    obj_ari.x = xx;
    obj_ari.y = yy;
    return { x: obj_ari.x, y: obj_ari.y };
}

// The monsters in this room: object, position and hit points (compared between games by the test driver).
function mmdev_monsters() {
    var out = [];
    if (!__mmdev_in_world()) return out;
    with (par_monster) {
        array_push(out, { obj: object_get_name(object_index), x: round(x), y: round(y), hp: self[$ "hit_points"] });
    }
    return out;
}

// ---- driving a game nobody is at: inputs, buttons ----------------------------------------------------------------------------
// A window in the background gets no key presses, and the runtime has no keyboard_key_press. So the dev kit writes the key's
// state into the game's own input arrays (INPUT.raw_keyboard) on game.clock_tick, which MMAPI raises every frame from
// CLOCK.update(), right after INPUT.begin_frame() read the real keyboard: the game then sees the press as if typed.

function __mmdev_input_id(name) {
    switch (string_lower(string(name))) {
        case "interact": case "e": return InputId.Interact;
        case "back": case "menu_back": case "escape": case "esc": return InputId.MenuBack;
        case "journal": case "open_journal": return InputId.OpenJournal;
        case "up": case "w": return InputId.Up;
        case "down": case "s": return InputId.Down;
        case "left": case "a": return InputId.Left;
        case "right": case "d": return InputId.Right;
        case "jump": case "space": return InputId.Jump;
        case "secondary": case "q": return InputId.SecondaryInteract;
        case "tool": case "use_tool": return InputId.UseToolCharged;
        case "throw": case "ship": case "g": return InputId.Throw;
        case "confirm": case "enter": return InputId.ConfirmTextInput;
        case "map": case "m": return InputId.OpenMapMenu;
        case "tab_right": return InputId.MenuTabRight;
        case "tab_left": return InputId.MenuTabLeft;
        case "1": return InputId.SelectToolbarOne;
        case "2": return InputId.SelectToolbarTwo;
        case "3": return InputId.SelectToolbarThree;
        case "4": return InputId.SelectToolbarFour;
        case "5": return InputId.SelectToolbarFive;
        case "6": return InputId.SelectToolbarSix;
        case "7": return InputId.SelectToolbarSeven;
        case "8": return InputId.SelectToolbarEight;
        case "9": return InputId.SelectToolbarNine;
        case "0": return InputId.SelectToolbarZero;
    }
    return undefined;
}

// The index in INPUT.raw_keyboard of the first keyboard key bound to this input, or -1.
function __mmdev_input_slot(input_id) {
    var group = BINDINGS.bindings[input_id];
    for (var i = 0; i < array_length(group); i++) {
        var bd = group[i];
        if (bd == undefined || bd.type != BindingType.Keyboard) continue;
        var idx = array_index(KEYBOARD_INPUTS, bd.keycode);
        if (idx >= 0) return idx;
    }
    return -1;
}

// Holds an input for `frames` frames (press on the first, release after the last): mmdev.input interact, mmdev.input left 30.
function mmdev_input(name, frames = 2) {
    var id = __mmdev_input_id(name);
    if (id == undefined) return __mmdev_say("input: unknown input " + string(name));
    var slot = __mmdev_input_slot(id);
    if (slot < 0) return __mmdev_say("input: no keyboard key is bound to " + string(name));
    var n = is_real(frames) ? clamp(floor(frames), 1, 600) : 2;
    if (!is_array(global[$ "__mmdev_inputs"])) global.__mmdev_inputs = [];
    array_push(global.__mmdev_inputs, { slot: slot, left: n, first: true });
    return "input: " + string(name) + " for " + string(n) + " frames";
}

function __mmdev_input_tick() {
    var q = global[$ "__mmdev_inputs"];
    if (!is_array(q) || array_length(q) == 0) return;
    try {
        for (var i = array_length(q) - 1; i >= 0; i--) {
            var k = q[i];
            if (k.left <= 0) {
                INPUT.raw_keyboard[k.slot] = DigitalStatus.Released;
                array_delete(q, i, 1);
                continue;
            }
            INPUT.raw_keyboard[k.slot] = k.first ? (DigitalStatus.On | DigitalStatus.Pressed) : DigitalStatus.On;
            k.first = false;
            k.left--;
        }
    } catch (e) {
        global.__mmdev_inputs = [];
        __mmdev_say("input failed: " + string(e));
    }
}

function __mmdev_strings(s, depth, out) {
    if (depth < 0 || array_length(out) > 12) return;
    if (is_string(s)) { if (string_length(s) > 0 && string_length(s) < 120) array_push(out, s); return; }
    if (is_array(s)) { for (var i = 0; i < min(array_length(s), 12); i++) __mmdev_strings(s[i], depth - 1, out); return; }
    if (!is_struct(s)) return;
    var names = variable_struct_get_names(s);
    for (var j = 0; j < min(array_length(names), 40); j++) {
        var v = s[$ names[j]];
        if (!is_method(v)) __mmdev_strings(v, depth - 1, out);
    }
}

function __mmdev_buttons(s, path, depth, out, seen) {
    if (depth < 0 || array_length(out) > 40 || seen.n > 3000) return;
    seen.n++;
    if (is_array(s)) {
        for (var i = 0; i < min(array_length(s), 40); i++) __mmdev_buttons(s[i], path + "[" + string(i) + "]", depth - 1, out, seen);
        return;
    }
    if (!is_struct(s)) return;
    var cb = s[$ "event_callbacks"];
    if (is_struct(cb) && is_struct(cb[$ "tap"]) && is_method(cb.tap[$ "func"])) {
        var words = [];
        __mmdev_strings(s, 3, words);
        array_push(out, { path: path, text: words, btn: s });
    }
    var names = variable_struct_get_names(s);
    for (var j = 0; j < min(array_length(names), 60); j++) {
        var k = names[j];
        if (k == "parent" || k == "event_callbacks" || k == "owner" || k == "root" || k == "anchor") continue;
        var v = s[$ k];
        if (is_struct(v) || is_array(v)) __mmdev_buttons(v, path + "." + k, depth - 1, out, seen);
    }
}

function __mmdev_all_buttons() {
    var out = [];
    var seen = { n: 0 };
    try {
        for (var i = 0; i < ANCHOR.open_menus.count(); i++) {
            var m = ANCHOR.open_menus.get(i);
            __mmdev_buttons(m, "menu" + string(i), 6, out, seen);
        }
    } catch (e) {}
    return out;
}

// What is on screen: the open menus (type), the buttons in them (path and nearby text; mmdev.press presses one), a popup
// and a scene.
function mmdev_ui() {
    var res = { popup: false, scene: false, paused: false, menus: [], buttons: [] };
    try { res.popup = ANCHOR.popup_is_open(); } catch (e) {}
    try { res.scene = MIST.is_running(); } catch (e) {}
    try { res.paused = game_paused(); } catch (e) {}
    try {
        for (var i = 0; i < ANCHOR.open_menus.count(); i++) {
            var m = ANCHOR.open_menus.get(i);
            array_push(res.menus, { i: i, type: m[$ "type"], keys: array_length(variable_struct_get_names(m)) });
        }
    } catch (e) {}
    var bs = __mmdev_all_buttons();
    for (var b = 0; b < array_length(bs); b++) array_push(res.buttons, { n: b, path: bs[b].path, text: bs[b].text });
    return res;
}

// Presses the button whose nearby text contains `what` (case ignored), or the button numbered `what` in mmdev.ui.
function mmdev_press(what) {
    var bs = __mmdev_all_buttons();
    var pick = undefined;
    if (is_real(what)) { if (what >= 0 && what < array_length(bs)) pick = bs[what]; }
    else {
        var w = string_lower(string(what));
        for (var i = 0; i < array_length(bs) && pick == undefined; i++) {
            for (var j = 0; j < array_length(bs[i].text); j++) {
                if (string_pos(w, string_lower(bs[i].text[j])) > 0) { pick = bs[i]; break; }
            }
        }
    }
    if (pick == undefined) return __mmdev_say("press: no button " + string(what));
    try {
        pick.btn.event_callbacks.tap.func();
        return __mmdev_say("press: pressed " + pick.path + " " + string(pick.text));
    } catch (e) {
        return __mmdev_say("press failed: " + string(e));
    }
}

function __mmdev_hotkey_full_start() { mmdev_full_start(); }
function __mmdev_hotkey_kit() { mmdev_ranch_kit(); }

// The runtime type of values the mod validates (is_real is false for an int64): typeof of each, "error: ..." when it throws.
// In a world, holding something: `python scripts/mmdev.py call mmdev.types`. Read-only.
function mmdev_types() {
    var probes = [
        ["mod LocationId.Farm", function() { return LocationId.Farm; }],
        ["mod ItemId.Seaweed", function() { return ItemId.Seaweed; }],
        ["mod 1 << 3", function() { return 1 << 3; }],
        ["mod 5 & 1", function() { return 5 & 1; }],
        ["mod 7 div 2", function() { return 7 div 2; }],
        ["is_real(int64(1))", function() { return is_real(int64(1)); }],
        ["is_numeric(true)", function() { return is_numeric(true); }],
        ["\"a\" < \"b\"", function() { return "a" < "b"; }],
        ["array_sort of names", function() { var a = ["b", "c", "a"]; array_sort(a, true); return a; }],
        ["mistrimulti_text_before(\"a\", \"b\")", function() { return mistrimulti_text_before("a", "b"); }],
        ["json 1", function() { return json_parse("[1,3000000000,1.5]")[0]; }],
        ["json 3000000000", function() { return json_parse("[1,3000000000,1.5]")[1]; }],
        ["json 1.5", function() { return json_parse("[1,3000000000,1.5]")[2]; }],
        ["CALENDAR.time", function() { return CALENDAR.time; }],
        ["GRID.location_id", function() { return GRID.location_id; }],
        ["try_string_to_item_id", function() { return try_string_to_item_id("seaweed"); }],
        ["string_to_location_id", function() { return string_to_location_id("farm"); }],
        ["fiddle_get number", function() { return fiddle_get("misc/wishing_well/low_price"); }],
        ["essence_charge", function() { return ITEM_PROTOTYPES[ItemId.EssenceStoneTiny].essence_charge; }],
        ["T2R.read mm_paid_init", function() { return T2R.read("mm_paid_init"); }],
        ["T2R.read a paid level", function() { var n = struct_get_names(T2R.read_world() ?? {}); for (var i = 0; i < array_length(n); i++) if (string_pos("mm_paid_", n[i]) == 1 && n[i] != "mm_paid_init") return T2R.read(n[i]); return "none"; }],
        ["held item_id", function() { var h = ARI.held_item(); return h == undefined ? "nothing held" : h.item_id; }],
        ["ARI.mana_max", function() { return ARI.mana_max; }],
        ["ARI.birthday", function() { return ARI.birthday; }],
        ["ARI.gold", function() { return ARI.gold; }],
        ["the player instance: typeof", function() { var o = undefined; with (obj_ari) o = self; return typeof(o); }],
        ["the player instance: is_struct", function() { var o = undefined; with (obj_ari) o = self; return is_struct(o); }],
        ["the player instance: is_numeric", function() { var o = undefined; with (obj_ari) o = self; return is_numeric(o); }],
        ["the player instance: is_real", function() { var o = undefined; with (obj_ari) o = self; return is_real(o); }],
        ["the player instance: object_index == obj_ari", function() { var o = undefined; with (obj_ari) o = self; return o.object_index == obj_ari; }],
        ["mistrimulti_is_instance_of(player, obj_ari)", function() { var o = undefined; with (obj_ari) o = self; return mistrimulti_is_instance_of(o, obj_ari); }],
        ["a monster's current_state_id", function() { with (par_monster) if (variable_instance_exists(id, "fsm") && fsm != undefined) return fsm.current_state_id(); return "no monster here"; }],
    ];
    var out = {};
    var text = "types:";
    for (var i = 0; i < array_length(probes); i++) {
        var t;
        try { var v = probes[i][1](); t = typeof(v) + " " + string(v); } catch (e) { t = "error: " + string(e); }
        out[$ probes[i][0]] = t;
        text += " | " + probes[i][0] + " = " + t;
    }
    __mmdev_say(text);
    return out;
}

function mmdev_register() {
    if (global[$ "__mmdev_registered"] == true) return;
    global.__mmdev_registered = true;
    var b = mmapi_hotkey_binding_from_name("CONTROL+F5");
    if (b != undefined) mmapi_hotkey_register_binding(b, __mmdev_hotkey_full_start);
    b = mmapi_hotkey_binding_from_name("CONTROL+F4");
    if (b != undefined) mmapi_hotkey_register_binding(b, __mmdev_hotkey_kit);
    // The dev kit is for testing only, so the debug agent is always on with it. MMAPI reads its own switch once, from the
    // config folder of the moment, and a multiplayer world has moved that folder (<config>/multiplayer).
    try { mmapi_debug_set_enabled(true); } catch (e) {}
    try {
        mmapi_debug_register_fn("mmdev.bugger", mmdev_bugger, { mod_name: "mistrimulti_devkit", args: ["command"] });
        mmapi_debug_register_fn("mmdev.full_start", mmdev_full_start, { mod_name: "mistrimulti_devkit" });
        mmapi_debug_register_fn("mmdev.give", mmdev_give, { mod_name: "mistrimulti_devkit", args: ["item", "count"] });
        mmapi_debug_register_fn("mmdev.kit", mmdev_ranch_kit, { mod_name: "mistrimulti_devkit" });
        mmapi_debug_register_fn("mmdev.state", mmdev_state, { mod_name: "mistrimulti_devkit" });
        mmapi_debug_register_fn("mmdev.goto", mmdev_goto, { mod_name: "mistrimulti_devkit", args: ["place"] });
        mmapi_debug_register_fn("mmdev.enter", mmdev_enter, { mod_name: "mistrimulti_devkit", args: ["x", "y"] });
        mmapi_debug_register_fn("mmdev.near", mmdev_near, { mod_name: "mistrimulti_devkit", args: ["animal"] });
        mmapi_debug_register_fn("mmdev.pet", mmdev_pet, { mod_name: "mistrimulti_devkit", args: ["animal"] });
        mmapi_debug_register_fn("mmdev.save", mmdev_save, { mod_name: "mistrimulti_devkit" });
        mmapi_debug_register_fn("mmdev.drop", mmdev_drop, { mod_name: "mistrimulti_devkit", args: ["item", "count"] });
        mmapi_debug_register_fn("mmdev.items", mmdev_items, { mod_name: "mistrimulti_devkit" });
        mmapi_debug_register_fn("mmdev.eod_next", mmdev_eod_next, { mod_name: "mistrimulti_devkit" });
        mmapi_debug_register_fn("mmdev.tp", mmdev_tp, { mod_name: "mistrimulti_devkit", args: ["x", "y"] });
        mmapi_debug_register_fn("mmdev.monsters", mmdev_monsters, { mod_name: "mistrimulti_devkit" });
        mmapi_debug_register_fn("mmdev.input", mmdev_input, { mod_name: "mistrimulti_devkit", args: ["input", "frames"] });
        mmapi_debug_register_fn("mmdev.ui", mmdev_ui, { mod_name: "mistrimulti_devkit" });
        mmapi_debug_register_fn("mmdev.types", mmdev_types, { mod_name: "mistrimulti_devkit" });
        mmapi_debug_register_fn("mmdev.press", mmdev_press, { mod_name: "mistrimulti_devkit", args: ["what"] });
        mmapi_on("game.clock_tick", __mmdev_input_tick);
    } catch (e) {}
}

mmapi_mod_declare("mistrimulti_devkit", "0.1.2");
mmdev_register();
