// Animals and furniture

#macro MISTRIMULTI_RANCH_NAME_MAX 160
#macro MISTRIMULTI_RANCH_PARCELS 128
#macro MISTRIMULTI_RANCH_TEXT_MAX 6500
#macro MISTRIMULTI_RANCH_ANIMALS_MAX 48
#macro MISTRIMULTI_RANCH_MACHINES_MAX 256
#macro MISTRIMULTI_RANCH_LEDGER_MAX 1000
#macro MISTRIMULTI_RANCH_WAIT_TICKS 200
#macro MISTRIMULTI_RANCH_I32 2147483647
#macro MISTRIMULTI_RANCH_DAYCARE "dc"
#macro MISTRIMULTI_RANCH_GONE_PART 48
#macro MISTRIMULTI_RANCH_HELD_MAX 400
#macro MISTRIMULTI_RANCH_PICK_MAX 32
#macro MISTRIMULTI_PHOTO_BYTES 200000
#macro MISTRIMULTI_PHOTO_SESSION_BYTES 16777216
#macro MISTRIMULTI_PHOTO_WAIT 1200
#macro MISTRIMULTI_PHOTO_HANDED_MAX 64

// State

function __mistrimulti_ranch() {
    var r = __mistrimulti_runtime();
    var rc = r[$ "ranch"];
    if (!is_struct(rc)) {
        rc = { stream: "" };
        r.ranch = rc;
    }
    if (rc.stream != r.ev.stream) {
        rc.stream = r.ev.stream;
        var carry = r.mode == "join" ? __mistrimulti_ranch_carry(rc) : {};
        __mistrimulti_ranch_reset(rc);
        rc.redo = carry;
    }
    return rc;
}

function __mistrimulti_ranch_carry(rc) {
    var carry = {};
    try {
        if (is_struct(rc[$ "redo"])) {
            var keys = struct_get_names(rc.redo);
            for (var i = 0; i < array_length(keys); i++) {
                var e = rc.redo[$ keys[i]];
                if (e.d.a == "world" || e.d.a == "claim") continue;
                carry[$ keys[i]] = { d: e.d, tries: 0, asked_day: e[$ "asked_day"], asked_world: e[$ "asked_world"] };
            }
        }
        if (is_struct(rc[$ "pending"])) {
            var ids = struct_get_names(rc.pending);
            for (var i = 0; i < array_length(ids); i++) {
                var p = rc.pending[$ ids[i]];
                if ((p.a == "pet" || p.a == "rename" || p.a == "move" || p.a == "look" || p.a == "ribbon" || p.a == "out") && p.key != "" && is_struct(p[$ "d"])) carry[$ p.key] = { d: p.d, tries: 0, asked_day: p[$ "asked_day"], asked_world: p[$ "asked_world"] };
            }
        }
        if (is_struct(rc[$ "known"])) {
            var names = struct_get_names(rc.known);
            for (var i = 0; i < array_length(names); i++) {
                var k = rc.known[$ names[i]];
                var a = find_animal(real(names[i]), false);
                if (a == undefined) continue;
                if (a.has_been_pat == true && !k.p) carry[$ "pet:" + names[i]] = { d: { a: "pet", i: a.idx }, tries: 0, asked_day: total_days(), asked_world: rc[$ "host_world"] };
                if (__mistrimulti_ranch_ribbon(a) > (k[$ "ft"] ?? 0)) carry[$ "ribbon:" + names[i]] = { d: { a: "ribbon", i: a.idx, t: __mistrimulti_ranch_ribbon(a) }, tries: 0, asked_day: total_days(), asked_world: rc[$ "host_world"] };
            }
        }
        if (is_string(rc[$ "pet_name"]) && rc[$ "pet_known"] == false && PET.unlocked() && PET.has_been_pat == true && !struct_exists(carry, "pet:-1")) {
            carry[$ "pet:-1"] = { d: { a: "pet", i: PET_ID }, tries: 0, asked_day: total_days(), asked_world: rc[$ "host_world"] };
        }
        var n = array_length(struct_get_names(carry));
        if (n > 0) mistrimulti_trace("ranch", "new session: " + string(n) + " undecided action(s) of this player kept", 100);
    } catch (e) {
        __mistrimulti_ranch_warn("Could not keep the undecided ranch actions: " + string(e));
    }
    return carry;
}

function __mistrimulti_ranch_reset(rc) {
    rc.n = 0;
    rc.applying = 0;
    rc.sid = 0;
    rc.sent = {};
    rc.wsent = "";
    rc.binit = false;
    rc.bset = {};
    rc.bnew = [];
    rc.brm = [];
    rc.snaps = [];
    rc.led = [];
    rc.gone = [];
    rc.bought = {};
    rc.parcels = [];
    rc.picks = [];
    rc.watch = [];
    rc.pool = {};
    rc.pool_loaded = false;
    rc.known = {};
    rc.synced = false;
    rc.host_stream = "";
    rc.host_world = "";
    rc.fin = undefined;
    rc.got = {};
    rc.busy = "";
    rc.busy_until = 0;
    rc.pending = {};
    rc.inflight = {};
    rc.redo = {};
    rc.unresolved = [];
    rc.snapped = 0;
    rc.unsure = [];
    rc.deferred = {};
    rc.held = [];
    rc.releasing = false;
    rc.turned = {};
    rc.retry = [];
    rc.applied = [];
    rc.use = undefined;
    rc.world_known = undefined;
    rc.world_defer = undefined;
    rc.hu_due = 0;
    rc.pet_known = false;
    rc.pet_name = undefined;
    rc.photo_keys = {};
    rc.photo_out = undefined;
    rc.photo_wants = [];
    rc.photo_gives = [];
    rc.photo_acks = [];
    rc.photo_asked = {};
    rc.photo_offer = array_create(8, undefined);
    rc.photo_queue = [];
    rc.photo_bytes = 0;
    rc.handed = [];
    rc.charged = 0;
}

function mistrimulti_ranch_debug() {
    var rc = __mistrimulti_ranch();
    return { n: rc.n, synced: rc.synced, busy: rc.busy, pending: array_length(struct_get_names(rc.pending)),
        known: array_length(struct_get_names(rc.known)), ledger: array_length(rc.led), charged: rc.charged,
        unresolved: array_length(rc.unresolved), snaps: array_length(rc.snaps), pool: json_stringify(rc.pool) };
}

// Registration

function mistrimulti_ranch_register_events() {
    mistrimulti_event_register("ranch_act", { on_request: mistrimulti_ranch_request, on_result: mistrimulti_ranch_result,
        on_reply: mistrimulti_ranch_reply });
    mistrimulti_event_register("ranch_stable", { on_event: mistrimulti_ranch_stable_event,
        on_blob: mistrimulti_ranch_stable_blob, on_peer: mistrimulti_ranch_peer });
    mistrimulti_event_register("ranch_world", { on_event: mistrimulti_ranch_world_event, on_blob: mistrimulti_ranch_world_blob });
    mistrimulti_event_register("ranch_struct", { on_event: mistrimulti_ranch_struct_event, on_blob: mistrimulti_ranch_struct_blob });
    mistrimulti_event_register("ranch_resync", { on_event: mistrimulti_ranch_resync_event });
    mistrimulti_event_register("ranch_photo", { on_event: mistrimulti_photo_event, on_blob: mistrimulti_photo_blob });
}

function mistrimulti_ranch_register_hooks() {
    mmapi_filter("animal.production_gate", mistrimulti_ranch_production_gate);
    mmapi_filter("animal.product_drops", mistrimulti_ranch_product_drops);
    mmapi_guard("input.take_press", mistrimulti_ranch_take_press);
    mmapi_guard("furniture.place_guard", mistrimulti_ranch_place_guard);
    mmapi_filter("tool.targets", mistrimulti_ranch_tool_targets);
    mmapi_filter("combat.tarball_grid", mistrimulti_ranch_tarball);
    mmapi_guard("items.use_guard", mistrimulti_ranch_use_guard);
    mmapi_guard("game.save_guard", mistrimulti_ranch_save_guard);
    mmapi_override("object.interact", mistrimulti_ranch_object_interact);
    mmapi_on("ui.menu_opened", mistrimulti_ranch_menu_opened);
    mmapi_on("game.new_day", mistrimulti_ranch_new_day);
    mmapi_guard("input.take_press", mistrimulti_guest_world_press);
    mmapi_on("ui.menu_opened", mistrimulti_guest_world_menu_opened);
}

// Guest refusals

function __mistrimulti_guest_obj(subject, asset) {
    return mistrimulti_is_instance_of(subject, asset);
}

function mistrimulti_guest_world_press(ctx) {
    return undefined;
}

function mistrimulti_guest_world_menu_opened(ctx) {
    if (!__mistrimulti_ranch_on("join") || ctx.kind != Menu.Daycare || __mistrimulti_ranch().synced) return;
    __mistrimulti_runtime().guest_daycare_menu = ctx.menu;
}

function mistrimulti_guest_world_tick() {
    var r = __mistrimulti_runtime();
    var menu = r[$ "guest_daycare_menu"];
    if (menu == undefined) return;
    r.guest_daycare_menu = undefined;
    try {
        if (!menu.close_requested) menu.close();
        __mistrimulti_ranch_say("Waiting for the host.");
    } catch (e) {
        __mistrimulti_ranch_warn("The daycare could not be closed: " + string(e));
    }
}

// Helpers

function __mistrimulti_ranch_int(v, lo, hi) {
    return is_real(v) && v == floor(v) && v >= lo && v <= hi;
}

function __mistrimulti_ranch_text(v, max) {
    return is_string(v) && string_length(v) <= max;
}

function __mistrimulti_ranch_say(text) {
    try { create_notification(ANCHOR.wrap_for_local(text)); }
    catch (e) { }
}

function __mistrimulti_ranch_warn(text) {
    mmapi_warn_rate_limited("mistrimulti_ranch", "mistrimulti", text);
}

function __mistrimulti_ranch_on(mode) {
    var r = __mistrimulti_runtime();
    return r.enabled && r.mode == mode;
}

function mistrimulti_ranch_make_animal(kind, variant, sex) {
    return new PlayerAnimal(kind, variant, sex);
}

function mistrimulti_ranch_make_item(item_id) {
    return new LiveItem(item_id);
}

function __mistrimulti_ranch_cap() {
    return animal_heart_level_to_points(10);
}

function __mistrimulti_ranch_hearts(animal, delta) {
    animal.heart_points = clamp(animal.heart_points + delta, 0, __mistrimulti_ranch_cap());
}

function __mistrimulti_ranch_bid(building) {
    return string(building.top_left_x) + ":" + string(building.top_left_y);
}

function __mistrimulti_ranch_stables() {
    var out = [];
    var list = get_buildings();
    for (var i = 0; i < list.count(); i++) {
        var b = list.get(i);
        if (b.stable != undefined) array_push(out, b);
    }
    return out;
}

function __mistrimulti_ranch_stable_by_id(bid) {
    var all = __mistrimulti_ranch_stables();
    for (var i = 0; i < array_length(all); i++) {
        if (__mistrimulti_ranch_bid(all[i]) == bid) return all[i];
    }
    return undefined;
}

function __mistrimulti_ranch_stable_by_dyn(dyn) {
    if (dyn == undefined) return undefined;
    var all = __mistrimulti_ranch_stables();
    for (var i = 0; i < array_length(all); i++) {
        if (all[i].dyn_index == dyn) return all[i];
    }
    return undefined;
}

function __mistrimulti_ranch_stalls(stable) {
    var out = [];
    for (var i = 0; i < stable.stalls.count(); i++) {
        var a = stable.stalls.get(i);
        if (a != undefined) array_push(out, a);
    }
    return out;
}

function __mistrimulti_ranch_free_stall(stable) {
    for (var i = 0; i < stable.stalls.count(); i++) {
        if (stable.stalls.get(i) == undefined) return true;
    }
    return false;
}

function __mistrimulti_ranch_is_pet(a) {
    return a[$ "is_pet"] == true;
}

// Animal records

function __mistrimulti_ranch_animal_record(a) {
    return { i: a.idx, k: a.kind, v: a.variant, s: a.sex, n: a.name, h: a.heart_points, d: a.days_old,
        u: a.unhappy_days, e: a.has_eaten == true, p: a.has_been_pat == true, o: a.has_been_outside == true,
        pd: a.production_days, t: a.ate_breeding_treat == true, w: a.breeding_with ?? -1,
        x: a.is_incubating == true, c: a.cosmetic ?? "", bd: a.birthday, ft: __mistrimulti_ranch_ribbon(a) };
}

function __mistrimulti_ranch_ribbon(a) {
    var t = a[$ "festival_tier"];
    return is_real(t) ? clamp(floor(t), 0, 15) : 0;
}

function __mistrimulti_ranch_variant_ok(kind, variant) {
    return __mistrimulti_ranch_text(variant, 32) && ANIMAL_PROTOTYPES[kind].variants.contains_key(variant);
}

function __mistrimulti_ranch_animal_valid(rec) {
    if (!is_struct(rec)) return false;
    if (!__mistrimulti_ranch_int(rec[$ "i"], 0, MISTRIMULTI_RANCH_I32)) return false;
    if (!__mistrimulti_ranch_int(rec[$ "k"], 0, AnimalKind.LEN - 1) || !__mistrimulti_ranch_int(rec[$ "s"], 0, Sex.LEN - 1)) return false;
    if (!__mistrimulti_ranch_variant_ok(rec.k, rec[$ "v"])) return false;
    if (!__mistrimulti_ranch_text(rec[$ "n"], MISTRIMULTI_RANCH_NAME_MAX)) return false;
    if (!is_real(rec[$ "h"]) || rec.h < 0 || rec.h > 1000000) return false;
    if (!__mistrimulti_ranch_int(rec[$ "d"], 0, 100000) || !__mistrimulti_ranch_int(rec[$ "u"], 0, 100000)) return false;
    if (!__mistrimulti_ranch_int(rec[$ "pd"], 0, 100000) || !__mistrimulti_ranch_int(rec[$ "w"], -1, MISTRIMULTI_RANCH_I32)) return false;
    if (typeof(rec[$ "e"]) != "bool" || typeof(rec[$ "p"]) != "bool" || typeof(rec[$ "o"]) != "bool") return false;
    if (typeof(rec[$ "t"]) != "bool" || typeof(rec[$ "x"]) != "bool") return false;
    if (!__mistrimulti_ranch_text(rec[$ "c"], 48) || !is_real(rec[$ "bd"]) || rec.bd < 0 || rec.bd > 1000000000) return false;
    if (rec[$ "ft"] != undefined && !__mistrimulti_ranch_int(rec.ft, 0, 15)) return false;
    return rec.c == "" || ANIMAL_PROTOTYPES[rec.k].cosmetics.contains_key(rec.c);
}

function __mistrimulti_ranch_set_fields(a, rec) {
    a.name = rec.n;
    a.heart_points = rec.h;
    a.days_old = rec.d;
    a.unhappy_days = rec.u;
    a.has_eaten = rec.e;
    a.has_been_pat = rec.p;
    a.has_been_outside = rec.o;
    a.production_days = rec.pd;
    a.ate_breeding_treat = rec.t;
    a.breeding_with = rec.w >= 0 ? rec.w : undefined;
    a.is_incubating = rec.x;
    a.cosmetic = rec.c == "" ? undefined : rec.c;
    a.birthday = rec.bd;
    if (rec[$ "ft"] != undefined) a.festival_tier = rec.ft > 0 ? rec.ft : undefined;
}

function __mistrimulti_ranch_manger_ids(inventory) {
    var out = [];
    for (var i = 0; i < array_length(inventory); i++) array_push(out, inventory[i] == undefined ? -1 : inventory[i].item_id);
    return out;
}

function __mistrimulti_ranch_stable_record(rc, b) {
    var stable = b.stable;
    var an = [];
    var list = __mistrimulti_ranch_stalls(stable);
    for (var i = 0; i < array_length(list); i++) array_push(an, __mistrimulti_ranch_animal_record(list[i]));
    var fe = [];
    for (var j = 0; j < stable.incubating_fetuses.count(); j++) {
        var f = stable.incubating_fetuses.get(j);
        array_push(fe, { mp: f.male_parent, fp: f.female_parent, d: f.days, k: f.animal.kind, v: f.animal.variant,
            s: f.animal.sex, n: f.animal.name });
    }
    var mg = [];
    if (b.prototype.double_manger) {
        array_push(mg, __mistrimulti_ranch_manger_ids(stable.left_inventory));
        array_push(mg, __mistrimulti_ranch_manger_ids(stable.right_inventory));
    } else {
        array_push(mg, __mistrimulti_ranch_manger_ids(stable.inventory));
    }
    var bid = __mistrimulti_ranch_bid(b);
    return { b: bid, an: an, fe: fe, mg: mg, pl: rc.pool[$ bid] ?? [] };
}

function __mistrimulti_ranch_stable_valid(rec) {
    if (!is_struct(rec) || !__mistrimulti_ranch_text(rec[$ "b"], 24)) return false;
    var an = rec[$ "an"];
    if (!is_array(an) || array_length(an) > MISTRIMULTI_RANCH_ANIMALS_MAX) return false;
    for (var i = 0; i < array_length(an); i++) if (!__mistrimulti_ranch_animal_valid(an[i])) return false;
    var fe = rec[$ "fe"];
    if (!is_array(fe) || array_length(fe) > 16) return false;
    for (var j = 0; j < array_length(fe); j++) {
        var f = fe[j];
        if (!is_struct(f) || !__mistrimulti_ranch_int(f[$ "mp"], 0, MISTRIMULTI_RANCH_I32) || !__mistrimulti_ranch_int(f[$ "fp"], 0, MISTRIMULTI_RANCH_I32)) return false;
        if (!__mistrimulti_ranch_int(f[$ "d"], -1, 1000) || !__mistrimulti_ranch_int(f[$ "k"], 0, AnimalKind.LEN - 1)) return false;
        if (!__mistrimulti_ranch_int(f[$ "s"], 0, Sex.LEN - 1) || !__mistrimulti_ranch_variant_ok(f.k, f[$ "v"])) return false;
        if (!__mistrimulti_ranch_text(f[$ "n"], MISTRIMULTI_RANCH_NAME_MAX)) return false;
    }
    var mg = rec[$ "mg"];
    if (!is_array(mg) || array_length(mg) < 1 || array_length(mg) > 2) return false;
    for (var m = 0; m < array_length(mg); m++) {
        if (!is_array(mg[m]) || array_length(mg[m]) > 16) return false;
        for (var q = 0; q < array_length(mg[m]); q++) if (!__mistrimulti_ranch_int(mg[m][q], -1, ItemId.LEN - 1)) return false;
    }
    var pl = rec[$ "pl"];
    if (!is_array(pl) || array_length(pl) > 16) return false;
    for (var p = 0; p < array_length(pl); p++) {
        if (!is_struct(pl[p]) || !__mistrimulti_ranch_int(pl[p][$ "i"], 0, ItemId.LEN - 1) || !__mistrimulti_ranch_int(pl[p][$ "n"], 1, 999)) return false;
    }
    return true;
}

// Guest

function __mistrimulti_ranch_note(rc, a, bid) {
    var value = 0;
    try { value = a.sell_value(); }
    catch (e) { value = 0; }
    rc.known[$ string(a.idx)] = { b: bid, n: a.name, p: a.has_been_pat == true, v: value, c: a.cosmetic ?? "", ft: __mistrimulti_ranch_ribbon(a),
        e: a.has_eaten == true, o: a.has_been_outside == true };
}

// An animal this guest let out: outside for the first time today, or fed by grazing there
function __mistrimulti_ranch_went_out(a, k) {
    return a.has_been_outside == true && (!k.o || (a.has_eaten == true && !k.e && !a.is_home())) && ARI[$ "end_of_day_sequence"] != true;
}

// A carried animal is put down before it moves or goes, as the game's journal does
function __mistrimulti_ranch_let_go(a) {
    if (MIST[$ "previously_held_animal"] == a.idx) MIST.previously_held_animal = undefined;
    if (ARI.held_animal_id != a.idx) return;
    try { if (a.instance != undefined) a.instance.put_down(); }
    catch (e) { __mistrimulti_ranch_warn("A carried animal could not be put down: " + string(e)); }
    ARI.held_animal_id = undefined;
}

// A ringing farm bell passes over an animal that was sold or sent to the daycare before its turn
function __mistrimulti_ranch_bell_skip(a) {
    try {
        for (var i = 0; i < instance_number(obj_farm_bell); i++) {
            var chain = instance_find(obj_farm_bell, i).chain;
            if (chain == undefined) continue;
            for (var j = 0; j < array_length(chain.links); j++) {
                var link = chain.links[j];
                if (link.type != LinkId.Function || !is_array(link.args) || array_length(link.args) != 1 || !is_struct(link.args[0]) || link.args[0] != a) continue;
                link.type = LinkId.Timer;
                link.frames = 0;
            }
        }
    } catch (e) {
        __mistrimulti_ranch_warn("The farm bell could not pass over an animal: " + string(e));
    }
}

// A treat given while the mate was sold or moved: the pair is called off before the night looks for it
function __mistrimulti_ranch_check_pairs() {
    var all = __mistrimulti_ranch_stables();
    for (var i = 0; i < array_length(all); i++) {
        var list = __mistrimulti_ranch_stalls(all[i].stable);
        for (var j = 0; j < array_length(list); j++) {
            var mate = list[j].breeding_with;
            if (mate == undefined) continue;
            var there = false;
            for (var k = 0; k < array_length(list); k++) if (list[k].idx == mate) there = true;
            if (!there) list[j].breeding_with = undefined;
        }
        __mistrimulti_ranch_spare_eggs(all[i].stable, list);
        __mistrimulti_ranch_wait_births(all[i].stable);
    }
}

// More eggs than incubators stop the game in the coop: a pair too many is called off
function __mistrimulti_ranch_spare_eggs(stable, list) {
    var left = stable.building.prototype.incubators;
    for (var i = 0; i < stable.incubating_fetuses.count(); i++) {
        if (ANIMAL_PROTOTYPES[stable.incubating_fetuses.get(i).animal.kind].breeding.uses_egg) left--;
    }
    for (var j = 0; j < array_length(list); j++) {
        var a = list[j];
        if (a.sex != Sex.Female || a.breeding_with == undefined || !a.prototype.breeding.uses_egg) continue;
        if (left > 0) left--;
        else __mistrimulti_ranch_unpair(a);
    }
}

// The game stops when a baby is born into a full barn: it waits a night until there is a free stall
function __mistrimulti_ranch_wait_births(stable) {
    var free = stable.stalls.count() - array_length(__mistrimulti_ranch_stalls(stable));
    for (var i = 0; i < stable.incubating_fetuses.count(); i++) {
        var fetus = stable.incubating_fetuses.get(i);
        var nights = ANIMAL_PROTOTYPES[fetus.animal.kind].breeding.incubation_days;
        if (fetus.days + 1 < nights) continue;
        if (free > 0) free--;
        else fetus.days = nights - 2;
    }
}

function __mistrimulti_ranch_drop(rc, a) {
    __mistrimulti_ranch_let_go(a);
    __mistrimulti_ranch_bell_skip(a);
    __mistrimulti_ranch_unpair(a);
    if (a.instance != undefined) instance_destroy(a.instance);
    if (a.stable != undefined) a.stable.deregister(a);
    struct_remove(rc.known, string(a.idx));
}

function __mistrimulti_ranch_upsert(rc, b, rec) {
    var stable = b.stable;
    var a = find_animal(rec.i, false);
    if (a == undefined) a = __mistrimulti_ranch_dc_leave(rc, stable, rec.i);
    if (a == undefined) {
        if (find_animal(rec.i, true) != undefined) return;
        if (struct_exists(rc.inflight, "sell:" + string(rec.i))) return;
        if (!__mistrimulti_ranch_free_stall(stable)) {
            __mistrimulti_ranch_warn("A shared animal did not fit in its building.");
            return;
        }
        a = mistrimulti_ranch_make_animal(rec.k, rec.v, rec.s);
        a.idx = rec.i;
        __mistrimulti_ranch_set_fields(a, rec);
        stable.register(a);
        __mistrimulti_ranch_set_fields(a, rec);
        if (a.is_present() && a.instance == undefined) spawn_animal(a);
    } else {
        if (a.stable != stable) {
            if (!__mistrimulti_ranch_free_stall(stable)) return;
            a.ate_breeding_treat = false;
            a.breeding_with = undefined;
            __mistrimulti_ranch_let_go(a);
            if (a.stable != undefined) a.stable.deregister(a);
            stable.register(a);
            if (a.is_present() && a.instance == undefined) spawn_animal(a);
        }
        var typed = a.name;
        var look = a.cosmetic;
        var petted = a.has_been_pat == true;
        var ribbon = __mistrimulti_ranch_ribbon(a);
        var k = rc.known[$ string(a.idx)];
        var new_name = is_struct(k) && typed != k.n;
        var new_pet = is_struct(k) && petted && !k.p;
        var new_look = is_struct(k) && (look ?? "") != k.c;
        var new_ribbon = is_struct(k) && ribbon > (k[$ "ft"] ?? 0);
        var went = is_struct(k) && __mistrimulti_ranch_went_out(a, k);
        var ate = a.has_eaten == true;
        var out = a.has_been_outside == true;
        __mistrimulti_ranch_set_fields(a, rec);
        var host_ate = a.has_eaten == true;
        var host_out = a.has_been_outside == true;
        if (went || __mistrimulti_ranch_asking(rc, "out:" + string(a.idx))) {
            a.has_eaten = host_ate || ate;
            a.has_been_outside = host_out || out;
        }
        var host_name = a.name;
        var host_look = a.cosmetic ?? "";
        var host_pet = a.has_been_pat == true;
        var host_ribbon = __mistrimulti_ranch_ribbon(a);
        var keep_name = new_name || __mistrimulti_ranch_asking(rc, "rename:" + string(a.idx));
        var keep_pet = petted && (new_pet || __mistrimulti_ranch_asking(rc, "pet:" + string(a.idx)));
        var keep_ribbon = ribbon > host_ribbon && (new_ribbon || __mistrimulti_ranch_asking(rc, "ribbon:" + string(a.idx)));
        if (keep_name) a.name = typed;
        if (keep_pet) a.has_been_pat = true;
        if (new_look || __mistrimulti_ranch_asking(rc, "look:" + string(a.idx))) a.cosmetic = look;
        if (keep_ribbon) a.festival_tier = ribbon;
        __mistrimulti_ranch_note(rc, a, __mistrimulti_ranch_bid(b));
        var kn = rc.known[$ string(a.idx)];
        if (new_name && host_name != typed) kn.n = host_name;
        if (new_pet && !host_pet) kn.p = false;
        if (new_look && host_look != (look ?? "")) kn.c = host_look;
        if (keep_ribbon) kn.ft = host_ribbon;
        kn.e = host_ate;
        kn.o = host_out;
        return;
    }
    __mistrimulti_ranch_note(rc, a, __mistrimulti_ranch_bid(b));
}

function __mistrimulti_ranch_apply_manger(stable, b, mg) {
    var sides = [];
    if (b.prototype.double_manger) {
        array_push(sides, stable.left_inventory);
        array_push(sides, stable.right_inventory);
    } else {
        array_push(sides, stable.inventory);
    }
    for (var s = 0; s < min(array_length(sides), array_length(mg)); s++) {
        var inventory = sides[s];
        for (var j = 0; j < array_length(inventory); j++) {
            var want = j < array_length(mg[s]) ? mg[s][j] : -1;
            var have = inventory[j] == undefined ? -1 : inventory[j].item_id;
            if (want == have) continue;
            if (want < 0) inventory[j] = undefined;
            else if (ITEM_PROTOTYPES[want].animal_feed != undefined) inventory[j] = mistrimulti_ranch_make_item(want);
        }
    }
}

function __mistrimulti_ranch_apply_stable(rc, rec) {
    var b = __mistrimulti_ranch_stable_by_id(rec.b);
    if (b == undefined) {
        rc.deferred[$ rec.b] = rec;
        return false;
    }
    struct_remove(rc.deferred, rec.b);
    var stable = b.stable;
    __mistrimulti_ranch_watch_animals(rc);
    // Sold while cut off and the host could not be asked: if the animal comes back, its price goes back too
    var sold = [];
    for (var s = 0; s < array_length(rec.an); s++) {
        var key = string(rec.an[s].i);
        if (!is_struct(rc.known[$ key]) || find_animal(rec.an[s].i, true) != undefined || __mistrimulti_ranch_asking(rc, "sell:" + key) || __mistrimulti_ranch_asking(rc, "move:" + key)) continue;
        array_push(sold, { i: rec.an[s].i, g: rc.known[$ key].v });
    }
    rc.applying++;
    try {
        var keep = {};
        for (var i = 0; i < array_length(rec.an); i++) keep[$ string(rec.an[i].i)] = true;
        var extra = [];
        var here = __mistrimulti_ranch_stalls(stable);
        for (var j = 0; j < array_length(here); j++) {
            if (!struct_exists(keep, string(here[j].idx)) && !__mistrimulti_ranch_asking(rc, "move:" + string(here[j].idx))) array_push(extra, here[j]);
        }
        for (var k = 0; k < array_length(extra); k++) __mistrimulti_ranch_drop(rc, extra[k]);
        for (var u = 0; u < array_length(rec.an); u++) __mistrimulti_ranch_upsert(rc, b, rec.an[u]);
        stable.incubating_fetuses.clear();
        for (var f = 0; f < array_length(rec.fe); f++) {
            var e = rec.fe[f];
            stable.incubating_fetuses.push({ male_parent: e.mp, female_parent: e.fp, days: e.d,
                animal: { kind: e.k, variant: e.v, sex: e.s, name: e.n } });
        }
        __mistrimulti_ranch_wait_births(stable);
        __mistrimulti_ranch_apply_manger(stable, b, rec.mg);
        rc.pool[$ rec.b] = rec.pl;
    } catch (err) {
        __mistrimulti_ranch_warn("A shared barn update failed: " + string(err));
    }
    rc.applying--;
    for (var t = 0; t < array_length(sold); t++) {
        if (find_animal(sold[t].i, true) == undefined) continue;
        ARI.modify_gold(-sold[t].g);
        __mistrimulti_ranch_say("A sale was not completed; the gold was taken back.");
    }
    return true;
}

function __mistrimulti_ranch_stable_message(rc, rec) {
    if (!__mistrimulti_ranch_on("join")) return;
    __mistrimulti_ranch_session(rc);
    if (__mistrimulti_ranch_hold(rc, "stable", rec)) return;
    if (is_struct(rec) && is_real(rec[$ "sid"])) {
        var key = string(rec.sid);
        rc.got[$ key] = (rc.got[$ key] ?? 0) + 1;
    }
    if (__mistrimulti_ranch_stable_valid(rec)) __mistrimulti_ranch_apply_stable(rc, rec);
    else __mistrimulti_ranch_warn("A shared barn update was rejected.");
    __mistrimulti_ranch_check_sync(rc);
}

function mistrimulti_ranch_stable_event(from, data, ctx) {
    if (from == 0) __mistrimulti_ranch_stable_message(__mistrimulti_ranch(), data);
    return true;
}

function mistrimulti_ranch_stable_blob(from, text, meta) {
    if (from != 0) return true;
    var data = undefined;
    try { data = json_parse(text); }
    catch (e) { __mistrimulti_ranch_warn("A shared barn update could not be read."); }
    __mistrimulti_ranch_stable_message(__mistrimulti_ranch(), data);
    return true;
}

function __mistrimulti_ranch_check_sync(rc) {
    if (rc.fin == undefined) return;
    if ((rc.got[$ string(rc.fin.sid)] ?? 0) < rc.fin.sn) return;
    rc.synced = true;
    rc.fin = undefined;
    rc.got = {};
    rc.snapped++;
    __mistrimulti_ranch_resolve(rc);
}

function __mistrimulti_ranch_resolve(rc) {
    if (!rc.synced) return;
    for (var i = array_length(rc.unresolved) - 1; i >= 0; i--) {
        var u = rc.unresolved[i];
        if (rc.snapped <= (u[$ "after"] ?? -1)) continue;
        array_delete(rc.unresolved, i, 1);
        if (struct_exists(rc.known, string(u.i))) {
            ARI.modify_gold(-u.g);
            __mistrimulti_ranch_say("A sale was not completed; the gold was taken back.");
        }
    }
}

function __mistrimulti_ranch_session(rc) {
    var host = __mistrimulti_runtime().peers[0];
    var stream = is_struct(host) && is_struct(host[$ "ev"]) ? host.ev.s : "";
    if (stream == rc.host_stream) return;
    if (stream == "") return;
    mistrimulti_trace("ranch", "host session [" + rc.host_stream + "] -> [" + stream + "]: starting over", 100);
    var first = rc.host_stream == "";
    if (!first) __mistrimulti_ranch_revert_applied(rc);
    rc.host_stream = stream;
    rc.host_world = is_string(host[$ "world"]) ? host.world : "";
    rc.retry = [];
    rc.synced = false;
    rc.known = {};
    rc.fin = undefined;
    rc.got = {};
    rc.pool = {};
    rc.inflight = {};
    if (!first) rc.redo = {};
    else __mistrimulti_ranch_keep_current(rc);
    rc.unsure = [];
    rc.busy = "";
    rc.photo_out = undefined;
    rc.photo_wants = [];
    rc.photo_gives = [];
    rc.photo_acks = [];
    rc.photo_asked = {};
    rc.deferred = {};
    rc.world_known = undefined;
    rc.world_defer = undefined;
    rc.pet_name = undefined;
}

function __mistrimulti_ranch_keep_current(rc) {
    var keys = struct_get_names(rc.redo);
    for (var i = 0; i < array_length(keys); i++) {
        var e = rc.redo[$ keys[i]];
        if ((e[$ "asked_world"] ?? "") == rc.host_world && e[$ "asked_day"] != undefined && e.asked_day == total_days()) continue;
        mistrimulti_trace("ranch", "kept action " + keys[i] + " belongs to another world or day: dropped", 100);
        struct_remove(rc.redo, keys[i]);
    }
}

function mistrimulti_ranch_peer(slot, joined, stream) {
    var r = __mistrimulti_runtime();
    if (r.enabled && r.mode == "host" && joined) __mistrimulti_ranch_want_snapshot(__mistrimulti_ranch(), slot);
    if (r.enabled && r.mode == "host" && !joined) __mistrimulti_photo_return(__mistrimulti_ranch(), stream);
}

function __mistrimulti_ranch_want_snapshot(rc, slot) {
    for (var i = 0; i < array_length(rc.snaps); i++) if (rc.snaps[i] == slot) return;
    array_push(rc.snaps, slot);
}

function mistrimulti_ranch_resync_event(from, data, ctx) {
    if (__mistrimulti_ranch_on("host") && is_real(from)) __mistrimulti_ranch_want_snapshot(__mistrimulti_ranch(), from);
    return true;
}

// Host

function __mistrimulti_ranch_send(kind, data, target) {
    if (string_byte_length(json_stringify(data)) <= MISTRIMULTI_RANCH_TEXT_MAX) return mistrimulti_event_emit(kind, data, target);
    return mistrimulti_event_send_blob(kind, json_stringify(data), target);
}

function __mistrimulti_ranch_publish(rc, b, target, sid) {
    var rec = __mistrimulti_ranch_stable_record(rc, b);
    var text = json_stringify(rec);
    if (target < 0 && rc.sent[$ rec.b] == text) return true;
    if (sid > 0) rec.sid = sid;
    var ok = __mistrimulti_ranch_send("ranch_stable", rec, target);
    if (ok && target < 0) rc.sent[$ rec.b] = text;
    return ok;
}

function __mistrimulti_ranch_publish_animal(rc, a) {
    var stable = a[$ "stable"];
    if (stable != undefined) __mistrimulti_ranch_publish(rc, stable.building, -1, 0);
    else rc.wsent = "";
}

function __mistrimulti_ranch_building_record(b) {
    return { x: b.top_left_x, y: b.top_left_y, o: b.object_id, vr: b.variant, n: b.name };
}

function __mistrimulti_ranch_scan_buildings(rc) {
    var list = get_buildings();
    var fresh = [];
    var here = {};
    for (var i = 0; i < list.count(); i++) {
        var b = list.get(i);
        var bid = __mistrimulti_ranch_bid(b);
        here[$ bid] = true;
        var named = struct_exists(rc.bset, bid);
        if (named && rc.bset[$ bid].n == b.name) continue;
        for (var j = array_length(rc.bnew) - 1; named && j >= 0; j--) if (rc.bnew[j].x == b.top_left_x && rc.bnew[j].y == b.top_left_y) array_delete(rc.bnew, j, 1);
        rc.bset[$ bid] = __mistrimulti_ranch_building_record(b);
        if (rc.binit) {
            __mistrimulti_ranch_forget_removal(rc, b);
            array_push(fresh, __mistrimulti_ranch_building_record(b));
            array_push(rc.bnew, __mistrimulti_ranch_building_record(b));
        }
    }
    __mistrimulti_ranch_scan_removed(rc, here);
    rc.binit = true;
    if (array_length(fresh) > 0) __mistrimulti_ranch_send("ranch_struct", { bld: fresh }, -1);
}

function __mistrimulti_ranch_forget_removal(rc, b) {
    for (var i = array_length(rc.brm) - 1; i >= 0; i--) {
        var e = rc.brm[i];
        if (e.x == b.top_left_x && e.y == b.top_left_y && e.o == b.object_id) array_delete(rc.brm, i, 1);
    }
}

function __mistrimulti_ranch_scan_removed(rc, here) {
    var names = struct_get_names(rc.bset);
    var gone = [];
    for (var i = 0; i < array_length(names); i++) {
        var bid = names[i];
        if (struct_exists(here, bid)) continue;
        var was = rc.bset[$ bid];
        struct_remove(rc.bset, bid);
        struct_remove(rc.sent, bid);
        var left = rc.pool[$ bid];
        if (is_array(left) && CURRENT_LOCATION_ID == LocationId.Farm) {
            struct_remove(rc.pool, bid);
            for (var p = 0; p < array_length(left); p++) ARI.give_item(left[p].i, left[p].n);
        }
        for (var j = array_length(rc.bnew) - 1; j >= 0; j--) {
            if (rc.bnew[j].x == was.x && rc.bnew[j].y == was.y) array_delete(rc.bnew, j, 1);
        }
        var ref = "b" + string(was.x) + "_" + string(was.y);
        for (var k = array_length(rc.led) - 1; k >= 0; k--) {
            if (is_string(rc.led[k].rec.l) && rc.led[k].rec.l == ref) array_delete(rc.led, k, 1);
        }
        var size = NODE_PROTOTYPES[was.o].size;
        mistrimulti_drops_building_gone(ref, (was.x + size.x / 2) * 8, (was.y + size.y / 2) * 8);
        var rec = { x: was.x, y: was.y, o: was.o };
        array_push(gone, rec);
        if (array_length(rc.brm) >= 64) array_delete(rc.brm, 0, 1);
        array_push(rc.brm, rec);
    }
    if (array_length(gone) > 0) __mistrimulti_ranch_send("ranch_struct", { brm: gone }, -1);
}

function __mistrimulti_ranch_scan(rc) {
    var all = __mistrimulti_ranch_stables();
    for (var i = 0; i < array_length(all); i++) {
        if (!mistrimulti_event_can_emit(4) || mistrimulti_event_backlog() > 24) return;
        __mistrimulti_ranch_publish(rc, all[i], -1, 0);
    }
}

function __mistrimulti_ranch_live_ledger(rc) {
    var out = [];
    for (var i = 0; i < array_length(rc.led); i++) array_push(out, rc.led[i].rec);
    return out;
}

function __mistrimulti_ranch_snapshot(rc, slot) {
    var all = __mistrimulti_ranch_stables();
    var parts = (array_length(rc.gone) + MISTRIMULTI_RANCH_GONE_PART - 1) div MISTRIMULTI_RANCH_GONE_PART;
    if (!mistrimulti_event_can_emit(array_length(all) + parts + 4) || mistrimulti_event_backlog() > 24) return false;
    rc.sid++;
    var ok = true;
    var part = [];
    for (var g = 0; g < array_length(rc.gone); g++) {
        array_push(part, rc.gone[g]);
        if (array_length(part) < MISTRIMULTI_RANCH_GONE_PART && g < array_length(rc.gone) - 1) continue;
        ok = __mistrimulti_ranch_send("ranch_struct", { del: part }, slot) && ok;
        part = [];
    }
    ok = __mistrimulti_ranch_send("ranch_struct", { brm: rc.brm, bld: rc.bnew, add: __mistrimulti_ranch_live_ledger(rc) }, slot) && ok;
    for (var i = 0; i < array_length(all); i++) ok = __mistrimulti_ranch_publish(rc, all[i], slot, rc.sid) && ok;
    var world = __mistrimulti_ranch_world_record();
    world.fin = true;
    world.sid = rc.sid;
    world.sn = array_length(all);
    return __mistrimulti_ranch_send("ranch_world", world, slot) && ok;
}

function __mistrimulti_ranch_host_tick(r, rc) {
    if (r.world_path != "" && !rc.pool_loaded) __mistrimulti_ranch_pool_load(rc);
    if (GRIDS == undefined) return;
    if (!rc.binit || rc.n mod 10 == 0) __mistrimulti_ranch_scan_buildings(rc);
    if (rc.n mod 10 == 0) __mistrimulti_ranch_watch_own(rc);
    if (rc.n mod 40 == 15) __mistrimulti_ranch_ledger_check(rc);
    if (rc.n mod 10 == 5) __mistrimulti_ranch_picks_check(rc);
    if (rc.n mod 10 == 0) __mistrimulti_ranch_house_due(rc, false);
    if (rc.n mod 10 == 0) __mistrimulti_ranch_check_pairs();
    if (r.mask == 0) return;
    __mistrimulti_photo_queue_tick(rc);
    if (array_length(rc.snaps) > 0 && __mistrimulti_ranch_snapshot(rc, rc.snaps[0])) array_delete(rc.snaps, 0, 1);
    if (rc.n mod 10 == 0) __mistrimulti_ranch_scan(rc);
    if (rc.n mod 20 == 5) {
        var world = __mistrimulti_ranch_world_record();
        var text = json_stringify(world);
        if (text != rc.wsent && mistrimulti_event_can_emit(2) && __mistrimulti_ranch_send("ranch_world", world, -1)) rc.wsent = text;
    }
    if (rc.n mod 60 == 30) {
        var all = __mistrimulti_ranch_stables();
        if (array_length(all) > 0) struct_remove(rc.sent, __mistrimulti_ranch_bid(all[(rc.n div 60) mod array_length(all)]));
    }
}

// Host

function mistrimulti_ranch_request(from, data, ctx) {
    var r = __mistrimulti_runtime();
    if (r.mode != "host" || !is_struct(data) || !is_string(data[$ "a"])) return { ok: false, why: "bad_request" };
    var peer = r.peers[from];
    if (from != r.id && (!is_struct(peer) || peer[$ "active"] != true)) return { ok: false, why: "not_in_world" };
    var rc = __mistrimulti_ranch();
    var a = data.a;
    var res = { ok: false, why: "unsupported" };
    try {
        if (a == "pet") res = __mistrimulti_ranch_do_pet(rc, data);
        else if (a == "out") res = __mistrimulti_ranch_do_out(rc, data);
        else if (a == "feed") res = __mistrimulti_ranch_do_feed(rc, data);
        else if (a == "treat") res = __mistrimulti_ranch_do_treat(rc, data);
        else if (a == "manger") res = __mistrimulti_ranch_do_manger(rc, data, from);
        else if (a == "adopt") res = __mistrimulti_ranch_do_adopt(rc, data);
        else if (a == "sell") res = __mistrimulti_ranch_do_sell(rc, data);
        else if (a == "rename") res = __mistrimulti_ranch_do_rename(rc, data);
        else if (a == "look") res = __mistrimulti_ranch_do_look(rc, data);
        else if (a == "ribbon") res = __mistrimulti_ranch_do_ribbon(rc, data);
        else if (a == "move") res = __mistrimulti_ranch_do_move(rc, data);
        else if (a == "collect") res = __mistrimulti_ranch_do_collect(rc, data, from);
        else if ((a == "place" || a == "pick") && from != r.id && !mistrimulti_build_allowed(from)) res = { ok: false, why: "host_only" };
        else if (a == "place") res = __mistrimulti_ranch_do_place(rc, data, from);
        else if (a == "pick") res = __mistrimulti_ranch_do_pick(rc, data, from, ctx.id);
        else if (a == "fgive") res = __mistrimulti_ranch_do_factory(rc, data, from);
        else if (a == "shake") res = __mistrimulti_ranch_do_shake(data, from);
        else if (a == "world") res = __mistrimulti_ranch_world_request(rc, data, from);
        else if (a == "claim") res = __mistrimulti_ranch_do_claim(rc, data, from);
    } catch (err) {
        __mistrimulti_ranch_warn("A shared request failed: " + string(err));
        res = { ok: false, why: "error" };
    }
    res.a = a;
    if (from != r.id && res.ok == true) __mistrimulti_ranch_hand_over(rc, data, res, from, ctx.id);
    return res;
}

function __mistrimulti_ranch_flow(flows, item_id, infusion, n) {
    var item = mistrimulti_ranch_make_item(item_id);
    if (is_string(infusion) && infusion != "") item.infusion = try_string_to_infusion(infusion);
    array_push(flows, { it: __mistrimulti_ct_norm(item.serialize()), n: n });
}

function __mistrimulti_ranch_hand_over(rc, d, res, from, rid) {
    var gv = [];
    if (d.a == "pick" && d[$ "nb"] != 1 && is_array(res[$ "gv"])) {
        for (var g = 0; g < array_length(res.gv); g++) if (res.gv[g][$ "dk"] == undefined) array_push(gv, res.gv[g]);
    }
    var items = res[$ "items"] ?? [];
    if (array_length(gv) + array_length(items) > 0) {
        if (array_length(rc.parcels) >= MISTRIMULTI_RANCH_PARCELS) array_delete(rc.parcels, 0, 1);
        array_push(rc.parcels, { w: rid, res: { ok: true, gv: gv, items: items, pay: res[$ "pay"] } });
    }
    try {
        var flows = [];
        var its = is_struct(res[$ "pay"]) && d[$ "pk"] == undefined ? (res.pay[$ "it"] ?? []) : [];
        for (var p = 0; p < array_length(its); p++) __mistrimulti_ranch_flow(flows, its[p].i, d[$ "inf"], -its[p].n);
        for (var j = 0; j < array_length(gv); j++) __mistrimulti_ranch_flow(flows, gv[j].i, gv[j].inf, 1);
        for (var i = 0; i < array_length(items); i++) __mistrimulti_ranch_flow(flows, items[i].i, "", items[i].n);
        if (res[$ "ret"] != undefined) __mistrimulti_ranch_flow(flows, res.ret, res[$ "ri"], 1);
        if (array_length(flows) > 0) mistrimulti_ct_record_apply(from, flows);
    } catch (e) {
        __mistrimulti_ranch_warn("A player record could not follow the farm: " + string(e));
    }
}

function __mistrimulti_ranch_do_claim(rc, d, from) {
    var stream = __mistrimulti_ev_stream_of(from) + ":";
    if (!is_string(d[$ "w"]) || string_copy(d.w, 1, string_length(stream)) != stream) return __mistrimulti_ranch_no("bad_request");
    for (var i = 0; i < array_length(rc.parcels); i++) if (rc.parcels[i].w == d.w) return { ok: true, res: rc.parcels[i].res };
    return __mistrimulti_ranch_no("gone");
}

function __mistrimulti_ranch_here(from, room) {
    var r = __mistrimulti_runtime();
    if (from == r.id) return true;
    var peer = r.peers[from];
    return is_struct(peer) && peer[$ "room"] == room;
}

function __mistrimulti_ranch_place_ok(ref) {
    if (is_string(ref)) return string_length(ref) >= 3 && string_length(ref) <= 16 && string_copy(ref, 1, 1) == "b";
    return __mistrimulti_ranch_int(ref, 0, LocationId.LEN - 1) && GRIDS[ref] != undefined;
}

function __mistrimulti_ranch_no(why) {
    return { ok: false, why: why };
}

function __mistrimulti_ranch_pay_item(item_id) {
    return { g: 0, it: [{ i: item_id, n: 1 }] };
}

function __mistrimulti_ranch_do_pet(rc, d) {
    if (!__mistrimulti_ranch_int(d[$ "i"], -1, MISTRIMULTI_RANCH_I32)) return __mistrimulti_ranch_no("bad_request");
    var a = find_animal(d.i, false);
    if (a == undefined) return __mistrimulti_ranch_no("gone");
    mistrimulti_trace("ranch", "pet asked for " + string(d.i) + " (petted " + string(a.has_been_pat) + ")", 100);
    if (a.has_been_pat == true) return __mistrimulti_ranch_no("already");
    a.has_been_pat = true;
    __mistrimulti_ranch_hearts(a, fiddle_get("ranching/misc/heart_points/pet"));
    __mistrimulti_ranch_publish_animal(rc, a);
    return { ok: true };
}

function __mistrimulti_ranch_do_out(rc, d) {
    if (!__mistrimulti_ranch_int(d[$ "i"], 0, MISTRIMULTI_RANCH_I32) || typeof(d[$ "e"]) != "bool") return __mistrimulti_ranch_no("bad_request");
    var a = find_animal(d.i, false);
    if (a == undefined) return __mistrimulti_ranch_no("gone");
    if (d[$ "dy"] != total_days()) return __mistrimulti_ranch_no("already");
    if (a.has_been_outside != true) {
        a.has_been_outside = true;
        __mistrimulti_ranch_hearts(a, fiddle_get("ranching/misc/heart_points/go_outside") * (WEATHER.is_inclement() ? -1 : 1));
    }
    if (d.e && a.has_eaten != true) {
        a.has_eaten = true;
        __mistrimulti_ranch_hearts(a, item_heart_value_for_animal(ITEM_PROTOTYPES[ItemId.GrassSeed]));
    }
    __mistrimulti_ranch_publish_animal(rc, a);
    return { ok: true };
}

function __mistrimulti_ranch_can_eat(a, proto, dishes) {
    if (proto.soulbind != undefined) return false;
    if (!dishes && proto.recipe != undefined && !proto.tags.contains("animal_feed")) return false;
    if (proto.edible || proto.tags.contains("animals_can_eat")) return true;
    return proto.animal_feed != undefined && proto.animal_feed.animal_size == a.prototype.core.size;
}

function __mistrimulti_ranch_do_feed(rc, d) {
    if (!__mistrimulti_ranch_int(d[$ "i"], -1, MISTRIMULTI_RANCH_I32) || !__mistrimulti_ranch_int(d[$ "it"], 0, ItemId.LEN - 1)) return __mistrimulti_ranch_no("bad_request");
    var a = find_animal(d.i, false);
    if (a == undefined) return __mistrimulti_ranch_no("gone");
    if (a.has_eaten == true) return __mistrimulti_ranch_no("already");
    var proto = ITEM_PROTOTYPES[d.it];
    var res = { ok: true, pay: __mistrimulti_ranch_pay_item(d.it) };
    if (__mistrimulti_ranch_is_pet(a)) {
        if (proto.pet_treat == undefined || !proto.pet_treat.pet_kinds[a.pet_kind()]) return __mistrimulti_ranch_no("refused");
        __mistrimulti_ranch_hearts(a, ANIMAL_HEART_POINTS.base_value + ANIMAL_HEART_POINTS.feed[proto.pet_treat.tier]);
    } else {
        if (d.it == a.prototype.breeding.treat || !__mistrimulti_ranch_can_eat(a, proto, d[$ "c3"] == true)) return __mistrimulti_ranch_no("refused");
        __mistrimulti_ranch_hearts(a, item_heart_value_for_animal(proto));
        res.xp = true;
    }
    a.has_eaten = true;
    __mistrimulti_ranch_publish_animal(rc, a);
    return res;
}

function __mistrimulti_ranch_do_treat(rc, d) {
    if (!__mistrimulti_ranch_int(d[$ "i"], 0, MISTRIMULTI_RANCH_I32) || !__mistrimulti_ranch_int(d[$ "it"], 0, ItemId.LEN - 1)) return __mistrimulti_ranch_no("bad_request");
    var a = find_animal(d.i, false);
    if (a == undefined || a.stable == undefined) return __mistrimulti_ranch_no("gone");
    if (d.it != a.prototype.breeding.treat) return __mistrimulti_ranch_no("refused");
    if (a.is_incubating) return __mistrimulti_ranch_no("pregnant");
    if (a.ate_breeding_treat) return __mistrimulti_ranch_no("already");
    if (a.is_baby()) return __mistrimulti_ranch_no("baby");
    if (points_to_animal_heart_level(a.heart_points) < fiddle_get("ranching/misc/min_heart_level_for_breeding")) return __mistrimulti_ranch_no("hearts");
    if (a.stable.availability() < 1) return __mistrimulti_ranch_no("no_room");
    if (a.prototype.breeding.uses_egg && a.stable.incubator_availability() < 1) return __mistrimulti_ranch_no("no_incubator");
    var mates = __mistrimulti_ranch_stalls(a.stable);
    var partner = undefined;
    for (var i = 0; i < array_length(mates); i++) {
        var v = mates[i];
        if (v.idx == a.idx || !v.ate_breeding_treat || v.kind != a.kind || v.breeding_with != undefined) continue;
        if (v.sex == a.sex) return __mistrimulti_ranch_no("taken");
        partner = v;
    }
    if (partner != undefined && __mistrimulti_ranch_picking_barn()) return __mistrimulti_ranch_no("busy");
    a.ate_breeding_treat = true;
    if (partner != undefined) {
        a.breeding_with = partner.idx;
        partner.breeding_with = a.idx;
    }
    __mistrimulti_ranch_publish_animal(rc, a);
    return { ok: true, pay: __mistrimulti_ranch_pay_item(d.it) };
}

function __mistrimulti_ranch_do_manger(rc, d, from) {
    if (!__mistrimulti_ranch_text(d[$ "b"], 24) || !__mistrimulti_ranch_int(d[$ "sd"], 0, 1) || !__mistrimulti_ranch_int(d[$ "it"], 0, ItemId.LEN - 1)) return __mistrimulti_ranch_no("bad_request");
    var b = __mistrimulti_ranch_stable_by_id(d.b);
    if (b == undefined) return __mistrimulti_ranch_no("gone");
    if (!__mistrimulti_ranch_here(from, mistrimulti_room_of_building(b))) return __mistrimulti_ranch_no("not_here");
    var proto = ITEM_PROTOTYPES[d.it];
    if (proto.animal_feed == undefined || proto.animal_feed.animal_size != b.prototype.permitted_animal_size) return __mistrimulti_ranch_no("refused");
    var inventory = b.stable[$ "inventory"];
    if (b.prototype.double_manger) inventory = d.sd == 0 ? b.stable.left_inventory : b.stable.right_inventory;
    for (var i = 0; i < array_length(inventory); i++) {
        if (inventory[i] != undefined) continue;
        inventory[i] = mistrimulti_ranch_make_item(d.it);
        __mistrimulti_ranch_publish(rc, b, -1, 0);
        return { ok: true, pay: __mistrimulti_ranch_pay_item(d.it) };
    }
    return __mistrimulti_ranch_no("full");
}

function __mistrimulti_ranch_do_adopt(rc, d) {
    if (!__mistrimulti_ranch_int(d[$ "k"], 0, AnimalKind.LEN - 1) || !__mistrimulti_ranch_int(d[$ "s"], 0, Sex.LEN - 1) || !__mistrimulti_ranch_text(d[$ "b"], 24)) return __mistrimulti_ranch_no("bad_request");
    if (!__mistrimulti_ranch_variant_ok(d.k, d[$ "v"]) || !is_string(d[$ "n"]) || string_length(d.n) < 1 || string_length(d.n) > MISTRIMULTI_RANCH_NAME_MAX) return __mistrimulti_ranch_no("bad_request");
    var animal = ANIMAL_PROTOTYPES[d.k];
    var variant = animal.variants.get(d.v);
    if (!variant.acquirable) return __mistrimulti_ranch_no("refused");
    var b = __mistrimulti_ranch_stable_by_id(d.b);
    if (b == undefined) return __mistrimulti_ranch_no("gone");
    if (__mistrimulti_ranch_picking_barn()) return __mistrimulti_ranch_no("busy");
    if (b.prototype.permitted_animal_size != animal.core.size) return __mistrimulti_ranch_no("refused");
    if (b.stable.availability() < 1 || !__mistrimulti_ranch_free_stall(b.stable)) return __mistrimulti_ranch_no("no_room");
    var cost = animal.pricing.buy_price * animal.pricing.tier_sell_price_multipliers[variant.tier];
    var baby = mistrimulti_ranch_make_animal(d.k, d.v, d.s);
    baby.name = d.n;
    baby.birthday = seasons(CALENDAR.season()) + days(CALENDAR.day());
    baby.cosmetic = variant.default_cosmetic;
    var wh = d[$ "wh"];
    if (wh == 1) baby.heart_points += animal_heart_level_to_points(fiddle_get("perks/welcome_home/value"));
    else if (wh == 2) baby.heart_points += animal_heart_level_to_points(fiddle_get("perks/welcome_home_two/value"));
    b.stable.register(baby);
    if (baby.is_present() && baby.instance == undefined) spawn_animal(baby);
    __mistrimulti_ranch_publish(rc, b, -1, 0);
    return { ok: true, pay: { g: cost, it: [] }, idx: baby.idx };
}

function __mistrimulti_ranch_do_sell(rc, d) {
    if (!__mistrimulti_ranch_int(d[$ "i"], 0, MISTRIMULTI_RANCH_I32)) return __mistrimulti_ranch_no("bad_request");
    var a = find_animal(d.i, false);
    if (a == undefined || a.stable == undefined) return __mistrimulti_ranch_no("gone");
    if (a.is_incubating) return __mistrimulti_ranch_no("pregnant");
    if (__mistrimulti_ranch_dc_menu_open()) return __mistrimulti_ranch_no("busy");
    var value = a.sell_value();
    var b = a.stable.building;
    rc.applying++;
    __mistrimulti_ranch_drop(rc, a);
    rc.applying--;
    __mistrimulti_ranch_publish(rc, b, -1, 0);
    return { ok: true, val: value };
}

function __mistrimulti_ranch_do_rename(rc, d) {
    if (!__mistrimulti_ranch_int(d[$ "i"], -1, MISTRIMULTI_RANCH_I32) || !is_string(d[$ "n"]) || string_length(d.n) < 1 || string_length(d.n) > MISTRIMULTI_RANCH_NAME_MAX) return __mistrimulti_ranch_no("bad_request");
    var a = find_animal(d.i, false);
    if (a == undefined) return __mistrimulti_ranch_no("gone");
    a.name = d.n;
    __mistrimulti_ranch_publish_animal(rc, a);
    return { ok: true };
}

function __mistrimulti_ranch_do_look(rc, d) {
    if (!__mistrimulti_ranch_int(d[$ "i"], 0, MISTRIMULTI_RANCH_I32) || !__mistrimulti_ranch_text(d[$ "c"], 48)) return __mistrimulti_ranch_no("bad_request");
    var a = find_animal(d.i, false);
    if (a == undefined || a.stable == undefined) return __mistrimulti_ranch_no("gone");
    if (d.c != "" && !a.prototype.cosmetics.contains_key(d.c)) return __mistrimulti_ranch_no("bad_request");
    a.cosmetic = d.c == "" ? undefined : d.c;
    __mistrimulti_ranch_publish_animal(rc, a);
    return { ok: true };
}

function __mistrimulti_ranch_do_ribbon(rc, d) {
    if (!__mistrimulti_ranch_int(d[$ "i"], 0, MISTRIMULTI_RANCH_I32) || !__mistrimulti_ranch_int(d[$ "t"], 1, 15)) return __mistrimulti_ranch_no("bad_request");
    var a = find_animal(d.i, true);
    if (a == undefined) return __mistrimulti_ranch_no("gone");
    if (d.t <= __mistrimulti_ranch_ribbon(a)) return { ok: true };
    a.festival_tier = d.t;
    __mistrimulti_ranch_publish_animal(rc, a);
    return { ok: true };
}

function __mistrimulti_ranch_do_move(rc, d) {
    if (!__mistrimulti_ranch_int(d[$ "i"], 0, MISTRIMULTI_RANCH_I32) || !__mistrimulti_ranch_text(d[$ "b"], 24)) return __mistrimulti_ranch_no("bad_request");
    if (d.b == MISTRIMULTI_RANCH_DAYCARE || (is_string(d[$ "f"]) && d.f == MISTRIMULTI_RANCH_DAYCARE) || __mistrimulti_ranch_dc_has(find_animal(d.i, true))) return __mistrimulti_ranch_do_daycare(rc, d);
    if (d[$ "f"] != undefined && !__mistrimulti_ranch_text(d.f, 24)) return __mistrimulti_ranch_no("bad_request");
    var a = find_animal(d.i, false);
    var to = __mistrimulti_ranch_stable_by_id(d.b);
    if (a == undefined || a.stable == undefined || to == undefined) return __mistrimulti_ranch_no("gone");
    if (a.stable == to.stable) return { ok: true };
    if (a.is_incubating) return __mistrimulti_ranch_no("pregnant");
    if (__mistrimulti_ranch_picking_barn()) return __mistrimulti_ranch_no("busy");
    if (is_string(d[$ "f"]) && d.f != __mistrimulti_ranch_bid(a.stable.building)) return __mistrimulti_ranch_no("gone");
    if (to.prototype.permitted_animal_size != a.prototype.core.size || to.stable.availability() < 1 || !__mistrimulti_ranch_free_stall(to.stable)) return __mistrimulti_ranch_no("no_room");
    var from = a.stable.building;
    __mistrimulti_ranch_unpair(a);
    __mistrimulti_ranch_let_go(a);
    a.stable.deregister(a);
    to.stable.register(a);
    __mistrimulti_ranch_publish(rc, from, -1, 0);
    __mistrimulti_ranch_publish(rc, to, -1, 0);
    return { ok: true };
}

function __mistrimulti_ranch_do_collect(rc, d, from) {
    if (!__mistrimulti_ranch_text(d[$ "b"], 24)) return __mistrimulti_ranch_no("bad_request");
    var b = __mistrimulti_ranch_stable_by_id(d.b);
    if (b == undefined) return __mistrimulti_ranch_no("gone");
    if (!__mistrimulti_ranch_here(from, mistrimulti_room_of_building(b))) return __mistrimulti_ranch_no("not_here");
    var items = rc.pool[$ d.b];
    if (!is_array(items) || array_length(items) == 0) return __mistrimulti_ranch_no("empty");
    rc.pool[$ d.b] = [];
    __mistrimulti_ranch_publish(rc, b, -1, 0);
    return { ok: true, items: items };
}

// Guest

function __mistrimulti_ranch_ask(rc, key, data, extra) {
    if (key != "" && struct_exists(rc.inflight, key)) return "";
    if (data.a == "move" && rc.turned[$ key] == data.b) return "";
    var rid = mistrimulti_event_request("ranch_act", data);
    if (rid == undefined) return undefined;
    extra.a = data.a;
    extra.key = key;
    extra.d = data;
    if (extra[$ "asked_day"] == undefined) {
        extra.asked_day = total_days();
        extra.asked_world = rc.host_world;
    }
    rc.pending[$ rid] = extra;
    if (key != "") rc.inflight[$ key] = rid;
    return rid;
}

function __mistrimulti_ranch_ask_paid(rc, data, extra) {
    if (rc.busy != "") {
        __mistrimulti_ranch_say("Still waiting for the host.");
        return false;
    }
    var rid = __mistrimulti_ranch_ask(rc, "", data, extra);
    if (!is_string(rid) || rid == "") {
        __mistrimulti_ranch_say("The host is busy. Try again in a moment.");
        return false;
    }
    rc.busy = rid;
    rc.busy_until = rc.n + MISTRIMULTI_RANCH_WAIT_TICKS;
    return true;
}

function __mistrimulti_ranch_charge(pay, item = undefined) {
    if (!is_struct(pay)) return true;
    var ok = true;
    var its = pay[$ "it"];
    if (is_array(its)) {
        for (var i = 0; i < array_length(its); i++) {
            var e = its[i];
            if (!is_struct(e) || !is_real(e[$ "i"]) || !is_real(e[$ "n"])) continue;
            var have = ARI.inventory.item_id_quantity(e.i);
            if (have < e.n) ok = false;
            if (is_struct(item) && item.item_id == e.i && e.n == 1) {
                var slot = ARI.inventory.slot_with_item(item);
                if (slot != undefined) {
                    slot.remove(1);
                    continue;
                }
                var object_id = ITEM_PROTOTYPES[e.i][$ "object"];
                if (object_id != undefined && __mistrimulti_photo_is_frame(object_id)) {
                    ok = false;
                    continue;
                }
            }
            ARI.inventory.remove(e.i, min(have, e.n));
        }
    }
    var g = pay[$ "g"];
    if (is_real(g) && g > 0) {
        if (ARI.get_gold() < g) ok = false;
        ARI.modify_gold(-g);
    }
    return ok;
}

function __mistrimulti_ranch_give(pay) {
    if (!is_struct(pay)) return;
    var its = pay[$ "it"];
    if (is_array(its)) {
        for (var i = 0; i < array_length(its); i++) {
            if (is_struct(its[i])) ARI.give_item(its[i].i, its[i].n);
        }
    }
    var g = pay[$ "g"];
    if (is_real(g) && g > 0) ARI.modify_gold(g);
}

function __mistrimulti_ranch_why(why) {
    if (why == "already") return "Someone already did that.";
    if (why == "gone") return "That is not there any more.";
    if (why == "no_room") return "There is no room for that.";
    if (why == "blocked") return "Something is in the way.";
    if (why == "scene") return "Another player is in a scene here. Try again in a moment.";
    if (why == "full") return "That is full.";
    if (why == "empty") return "";
    if (why == "not_here") return "You are not close enough.";
    if (why == "pregnant") return "That animal is expecting.";
    if (why == "hearts") return "That animal needs more hearts first.";
    if (why == "taken") return "Another animal already took a treat.";
    if (why == "host_only") return "In this world only the host may place, move and pick up furniture and buildings.";
    if (why == "not_empty") return "Empty it first.";
    if (why == "photo") return "The host could not take the picture over, so the photo stays with you.";
    if (why == "busy") return "The host has an animal menu open. Try again in a moment.";
    return "The host did not accept that.";
}

// While a menu holds the host's updates back, an accepted change is noted here, or it would be asked for again and again
function __mistrimulti_ranch_told(rc, d) {
    if (array_length(rc.held) == 0) return;
    if (d.i == PET_ID) {
        if (d.a == "rename") rc.pet_name = d.n;
        else if (d.a == "pet") rc.pet_known = true;
        return;
    }
    var k = rc.known[$ string(d.i)];
    if (!is_struct(k)) return;
    if (d.a == "rename") k.n = d.n;
    else if (d.a == "pet") k.p = true;
    else if (d.a == "look") k.c = d.c;
    else if (d.a == "ribbon") k.ft = d.t;
}

function mistrimulti_ranch_reply(zero, result, ctx) {
    var rc = __mistrimulti_ranch();
    var p = rc.pending[$ ctx.id];
    if (!is_struct(p)) return true;
    struct_remove(rc.pending, ctx.id);
    if (p.key != "") struct_remove(rc.inflight, p.key);
    if (rc.busy == ctx.id) rc.busy = "";
    if (ctx.expired && ((p.a == "pick" && p.d[$ "nb"] != 1) || p.a == "collect" || p.a == "fgive")) {
        rc.redo[$ "claim:" + ctx.id] = { d: { a: "claim", w: ctx.id }, tries: 0, of: p };
        if (p.a == "pick") array_push(rc.photo_acks, { a: "lost", r: ctx.id, j: -1 });
        mistrimulti_event_emit("ranch_resync", {}, 0);
        return true;
    }
    if (p.a == "claim" && is_struct(result) && result[$ "ok"] == true && is_struct(result[$ "res"])) {
        p = p.of;
        result = result.res;
    }
    if (p.a == "pick") return __mistrimulti_ranch_pick_answer(rc, p, result, ctx);
    var reported = p.a == "pet" || p.a == "rename" || p.a == "move" || p.a == "look" || p.a == "ribbon" || p.a == "out";
    if (reported) mistrimulti_trace("ranch", "answer " + p.key + ": lost " + string(ctx.lost) + " expired " + string(ctx.expired)
        + " result " + (is_struct(result) ? json_stringify(result) : string(result)), 100);
    if (reported && p.key != "" && (ctx.lost || ctx.expired || !is_struct(result) || result[$ "why"] == "not_in_world")) {
        rc.redo[$ p.key] = { d: p.d, tries: p[$ "tries"] ?? 0, asked_day: p[$ "asked_day"], asked_world: p[$ "asked_world"] };
    }
    if ((p.a == "world" || p.a == "claim") && !ctx.lost && (ctx.expired || !is_struct(result) || result[$ "why"] == "not_in_world")) {
        rc.redo[$ p.key] = { d: p.d, tries: p[$ "tries"] ?? 0, asked_day: p[$ "asked_day"], asked_world: p[$ "asked_world"], give: p[$ "give"], w: p[$ "w"], v: p[$ "v"], of: p[$ "of"] };
        return true;
    }
    if (ctx.lost || ctx.expired || !is_struct(result)) {
        if (p.a == "sell") {
            struct_remove(rc.known, string(p.i));
            array_push(rc.unresolved, { i: p.i, g: p.g, after: rc.snapped });
        }
        else if (ctx.expired && p.a == "place" && (p.d[$ "t"] == "f" || p.d[$ "t"] == "b")) __mistrimulti_ranch_unsure_add(rc, p, ctx.id);
        else if (!reported && p.a != "collect" && p.a != "world") __mistrimulti_ranch_say("The host did not confirm that.");
        mistrimulti_event_emit("ranch_resync", {}, 0);
        return true;
    }
    if (p.a == "shake") {
        __mistrimulti_ranch_shake_answer(rc, p.node, result[$ "ok"] == true);
        if (result[$ "ok"] != true) __mistrimulti_ranch_say(__mistrimulti_ranch_why(result[$ "why"]));
        return true;
    }
    if (p.a == "move") return __mistrimulti_ranch_move_answer(rc, p, result);
    if (reported && (result[$ "ok"] == true || (p.a == "pet" && result[$ "why"] == "already"))) __mistrimulti_ranch_told(rc, p.d);
    if (p.a == "sell") struct_remove(rc.known, string(p.i));
    if (p.a == "world" && is_struct(rc.world_known)) rc.world_known[$ p.w] = p.v;
    if (result[$ "ok"] != true) {
        if (p.a == "sell") {
            ARI.modify_gold(-p.g);
            mistrimulti_event_emit("ranch_resync", {}, 0);
        }
        else if (p.a == "look" && result[$ "why"] != "not_in_world") __mistrimulti_ranch_look_back(rc, p.d.i);
        else if (p.a == "out" && result[$ "why"] != "not_in_world" && is_struct(rc.known[$ string(p.d.i)])) {
            rc.known[$ string(p.d.i)].o = true;
            rc.known[$ string(p.d.i)].e = true;
        }
        else if (is_struct(p[$ "give"])) __mistrimulti_ranch_give(p.give);
        var text = __mistrimulti_ranch_why(result[$ "why"]);
        if (text != "" && !reported) __mistrimulti_ranch_say(text);
        return true;
    }
    if (p.a == "sell") {
        if (is_real(result[$ "val"]) && result.val != p.g) ARI.modify_gold(result.val - p.g);
        return true;
    }
    if (p.a == "place") __mistrimulti_ranch_place_paid(rc, result[$ "rec"], result[$ "pay"], p[$ "item"], result[$ "at"]);
    else if (is_struct(result[$ "pay"])) {
        if (!__mistrimulti_ranch_charge(result.pay, p[$ "item"])) __mistrimulti_ranch_say("You no longer had everything for that.");
        rc.charged++;
    }
    __mistrimulti_ranch_reply_effects(rc, p, result);
    mistrimulti_player_record_edited();
    return true;
}

function __mistrimulti_ranch_look_back(rc, idx) {
    var a = find_animal(idx, false);
    var k = rc.known[$ string(idx)];
    if (a != undefined && is_struct(k)) a.cosmetic = k.c == "" ? undefined : k.c;
}

function __mistrimulti_ranch_unsure_add(rc, p, id) {
    for (var i = array_length(rc.unsure) - 1; i >= 0; i--) if (rc.n > rc.unsure[i].until) array_delete(rc.unsure, i, 1);
    if (array_length(rc.unsure) < 16) array_push(rc.unsure, { d: p.d, item: p[$ "item"], id: id, until: rc.n + 1200 });
}

function __mistrimulti_ranch_unsure_check(rc, rec, id) {
    for (var i = array_length(rc.unsure) - 1; i >= 0; i--) {
        var u = rc.unsure[i];
        var d = u.d;
        if (rc.n > u.until || string(rec.l) != string(d.l) || rec.k != d.t) continue;
        if (rec.k == "f" && (rec.x != d.x || rec.y != d.y || rec.o != d.o)) continue;
        if (rec.k == "b" && (rec.x != (d.x div 2) * 2 || rec.y != (d.y div 2) * 2 || rec.bp != d.bp)) continue;
        array_delete(rc.unsure, i, 1);
        if (id != undefined && id != u.id) return; // the answer to another placement there: the lost one was refused
        __mistrimulti_ranch_place_paid(rc, rec, __mistrimulti_ranch_pay_item(d.it), u.item);
        return;
    }
}

function __mistrimulti_ranch_place_paid(rc, rec, pay, item, at = undefined) {
    if (!is_struct(pay)) return;
    rc.charged++;
    if (__mistrimulti_ranch_charge(pay, item)) return;
    if (!is_struct(rec) || rec[$ "k"] != "f" || rec[$ "dk"] != undefined || !__mistrimulti_ranch_int(rec[$ "o"], 0, ObjectId.LEN - 1)) {
        __mistrimulti_ranch_say("You no longer had everything for that.");
        return;
    }
    var rg = NODE_PROTOTYPES[rec.o][$ "rug"] == true ? 1 : 0;
    var back = { a: "pick", l: rec.l, x: rec.x, y: rec.y, o: rec.o, tx: rec.x, ty: rec.y, rg: rg, nb: 1 };
    if (is_struct(at) && __mistrimulti_ranch_int(at[$ "tx"], 0, 4096) && __mistrimulti_ranch_int(at[$ "ty"], 0, 4096)) {
        back.tx = at.tx;
        back.ty = at.ty;
        if (is_array(at[$ "p"])) back.p = at.p;
    }
    __mistrimulti_ranch_ask(rc, "", back, {});
    __mistrimulti_ranch_say("You no longer had it, so it was not placed.");
}

function __mistrimulti_ranch_feed_beads(d) {
    var proto = ITEM_PROTOTYPES[d.it];
    var n = 0;
    if (d.i == PET_ID) n = proto.pet_treat != undefined ? proto.pet_treat.tier + 1 : 0;
    else if (ARI.perk_active(Perk.CurrencyOfCare)) n = item_prototype_to_beads(proto);
    if (n > 0) ARI.give_item(ItemId.AnimalCurrency, n);
}

function __mistrimulti_ranch_reply_effects(rc, p, result) {
    if (result[$ "xp"] == true) ARI.gain_xp(Skill.Ranching, ANIMAL_XP.feed);
    if (p.a == "feed") __mistrimulti_ranch_feed_beads(p.d);
    if (p.a == "treat") __mistrimulti_ranch_say("The animal took the treat.");
    if (p.a == "adopt") {
        ARI.animal_variant_unlocks[p.kind].insert(p.variant);
        var cosmetic = ANIMAL_PROTOTYPES[p.kind].variants.get(p.variant).default_cosmetic;
        if (cosmetic != undefined) ARI.animal_cosmetic_unlocks[p.kind].insert(cosmetic);
    }
    var items = result[$ "items"];
    if (is_array(items)) {
        for (var i = 0; i < array_length(items); i++) {
            var e = items[i];
            if (is_struct(e) && __mistrimulti_ranch_int(e[$ "i"], 0, ItemId.LEN - 1) && __mistrimulti_ranch_int(e[$ "n"], 1, 999)) ARI.give_item(e.i, e.n);
        }
    }
    var back = result[$ "ret"];
    if (__mistrimulti_ranch_int(back, 0, ItemId.LEN - 1)) {
        var item = mistrimulti_ranch_make_item(back);
        var ri = result[$ "ri"];
        if (__mistrimulti_ranch_text(ri, 48) && ri != "") item.infusion = try_string_to_infusion(ri);
        ARI.give_item(item, 1);
    }
}

function mistrimulti_ranch_result(zero, result, ctx) {
    if (!is_struct(result) || result[$ "ok"] != true) return true;
    var rc = __mistrimulti_ranch();
    if (result[$ "a"] == "place" && ctx[$ "again"] != true) __mistrimulti_ranch_apply_placement(rc, result[$ "rec"], ctx[$ "id"]);
    if (result[$ "a"] == "pick" && is_array(result[$ "del"]) && __mistrimulti_ranch_on("join")) {
        for (var i = 0; i < min(array_length(result.del), MISTRIMULTI_RANCH_PICK_MAX); i++) __mistrimulti_ranch_remove_local(result.del[i]);
    }
    return true;
}

function __mistrimulti_ranch_watch_animals(rc) {
    if (!rc.synced) return;
    var seen = {};
    var all = __mistrimulti_ranch_stables();
    for (var i = 0; i < array_length(all); i++) {
        var bid = __mistrimulti_ranch_bid(all[i]);
        var list = __mistrimulti_ranch_stalls(all[i].stable);
        for (var j = 0; j < array_length(list); j++) {
            var a = list[j];
            var key = string(a.idx);
            seen[$ key] = true;
            var k = rc.known[$ key];
            if (!is_struct(k)) continue;
            if (a.has_been_pat == true && !k.p) {
                var asked = __mistrimulti_ranch_ask(rc, "pet:" + key, { a: "pet", i: a.idx }, {});
                if (asked != "") mistrimulti_trace("ranch", "pet of " + key + " reported: " + string(asked), 100);
            }
            else if (a.name != k.n && string_length(a.name) >= 1 && string_length(a.name) <= MISTRIMULTI_RANCH_NAME_MAX) __mistrimulti_ranch_ask(rc, "rename:" + key, { a: "rename", i: a.idx, n: a.name }, {});
            else if (bid != k.b) __mistrimulti_ranch_ask(rc, "move:" + key, { a: "move", i: a.idx, b: bid, f: k.b }, {});
            else if ((a.cosmetic ?? "") != k.c) __mistrimulti_ranch_ask(rc, "look:" + key, { a: "look", i: a.idx, c: a.cosmetic ?? "" }, {});
            else if (__mistrimulti_ranch_went_out(a, k)) __mistrimulti_ranch_ask(rc, "out:" + key, { a: "out", i: a.idx, e: a.has_eaten == true, dy: total_days() }, {});
            else if (__mistrimulti_ranch_ribbon(a) > (k[$ "ft"] ?? 0)) __mistrimulti_ranch_ask(rc, "ribbon:" + key, { a: "ribbon", i: a.idx, t: __mistrimulti_ranch_ribbon(a) }, {});
        }
    }
    __mistrimulti_ranch_watch_daycare(rc, seen);
    var names = struct_get_names(rc.known);
    for (var m = 0; m < array_length(names); m++) {
        if (struct_exists(seen, names[m]) || struct_exists(rc.inflight, "sell:" + names[m])) continue;
        var was = rc.known[$ names[m]];
        var id = real(names[m]);
        if (find_animal(id, true) != undefined || __mistrimulti_ranch_asking(rc, "move:" + names[m])) continue;
        __mistrimulti_ranch_ask(rc, "sell:" + names[m], { a: "sell", i: id }, { i: id, g: was.v });
    }
    if (PET.unlocked() && PET.has_been_pat == true && !rc.pet_known) __mistrimulti_ranch_ask(rc, "pet:-1", { a: "pet", i: PET_ID }, {});
    if (PET.unlocked() && is_string(rc.pet_name) && PET.name != rc.pet_name && string_length(PET.name) >= 1 && string_length(PET.name) <= MISTRIMULTI_RANCH_NAME_MAX) {
        __mistrimulti_ranch_ask(rc, "rename:-1", { a: "rename", i: PET_ID, n: PET.name }, {});
    }
}

// Hooks

function mistrimulti_ranch_production_gate(value, ctx) {
    if (__mistrimulti_ranch_on("join")) return false;
    return undefined;
}

function mistrimulti_ranch_product_drops(value, ctx) {
    var r = __mistrimulti_runtime();
    if (!r.enabled || r.mode != "host" || r.mask == 0 || !is_struct(value)) return undefined;
    try {
        var rc = __mistrimulti_ranch();
        var bid = __mistrimulti_ranch_bid(ctx.stable.building);
        var lists = [value.normal_products, value.golden_products];
        for (var l = 0; l < 2; l++) {
            var left = [];
            for (var i = 0; i < lists[l].count(); i++) {
                var item = lists[l].get(i);
                if (!__mistrimulti_ranch_pool_add(rc, bid, item.item_id, 1)) array_push(left, item);
            }
            lists[l].clear();
            for (var k = 0; k < array_length(left); k++) lists[l].push(left[k]);
        }
    } catch (e) {
        __mistrimulti_ranch_warn("Products could not be pooled: " + string(e));
    }
    return undefined;
}

function __mistrimulti_ranch_pool_add(rc, bid, item_id, count) {
    var list = rc.pool[$ bid];
    if (!is_array(list)) {
        list = [];
        rc.pool[$ bid] = list;
    }
    for (var i = 0; i < array_length(list); i++) {
        if (list[i].i == item_id) {
            if (list[i].n + count > 999) return false;
            list[i].n += count;
            return true;
        }
    }
    if (array_length(list) >= 16) return false;
    array_push(list, { i: item_id, n: count });
    return true;
}

function mistrimulti_ranch_new_day(ctx) {
    if (!__mistrimulti_runtime().enabled) return;
    var rc = __mistrimulti_ranch();
    if (__mistrimulti_ranch_on("host")) {
        rc.sent = {};
        rc.wsent = "";
    } else if (__mistrimulti_ranch_on("join")) {
        mistrimulti_event_emit("ranch_resync", {}, 0);
    }
}

function mistrimulti_ranch_take_press(ctx) {
    if (!__mistrimulti_ranch_on("join")) return undefined;
    var key = ctx.local_key;
    if (key == "misc_local/name_plate") {
        __mistrimulti_ranch_say("Only the host can rename or remove buildings.");
        return false;
    }
    if (key != "misc_local/feed" && key != "misc_local/place_animal_feed" && key != "misc_local/give_item") return undefined;
    if (key == "misc_local/give_item") {
        var node = undefined;
        try { node = ctx.subject[$ "node"]; } catch (e) {}
        if (!is_struct(node)) return undefined;
    }
    var rc = __mistrimulti_ranch();
    if (rc.applying > 0) return undefined;
    if (!rc.synced) {
        __mistrimulti_ranch_say("Waiting for the host.");
        return false;
    }
    try {
        if (key == "misc_local/feed") return __mistrimulti_ranch_press_feed(rc, ctx.subject);
        if (key == "misc_local/place_animal_feed") return __mistrimulti_ranch_press_manger(rc, ctx.subject);
        return __mistrimulti_ranch_press_give(rc, ctx.subject);
    } catch (e) {
        __mistrimulti_ranch_warn("A press could not be shared: " + string(e));
    }
    return undefined;
}

function __mistrimulti_ranch_press_feed(rc, subject) {
    var me = subject[$ "me"];
    var item = ARI.held_item();
    if (!is_struct(me) || item == undefined) return undefined;
    var treat = !__mistrimulti_ranch_is_pet(me) && item.item_id == me.prototype.breeding.treat;
    if (treat) {
        try {
            __mistrimulti_ranch_treat_talk(me, item);
            return false;
        } catch (e) {
            __mistrimulti_ranch_warn("The breeding treat conversation could not be shown: " + string(e));
        }
    }
    var data = { a: treat ? "treat" : "feed", i: me.idx, it: item.item_id };
    if (ARI.perk_active(Perk.CurrencyOfCareThree)) data.c3 = true;
    __mistrimulti_ranch_ask_paid(rc, data, {});
    return false;
}

function __mistrimulti_ranch_treat_talk(me, item) {
    var mates = __mistrimulti_ranch_stalls(me.stable);
    var blocking = undefined;
    var partner = undefined;
    for (var i = 0; i < array_length(mates); i++) {
        var v = mates[i];
        if (!v.ate_breeding_treat || v.kind != me.kind || v.breeding_with != undefined) continue;
        if (blocking == undefined && v.idx != me.idx && v.sex == me.sex) blocking = v;
        if (partner == undefined && v.sex != me.sex) partner = v;
    }
    BREEDING_ANIMAL_CTX.animal_name = me.name;
    var convo = undefined;
    if (me.is_incubating) convo = GpTriggeredConversation.AnimalTreatAlreadyIncubating;
    else if (me.ate_breeding_treat) convo = GpTriggeredConversation.AnimalTreatAlreadyTaken;
    else if (me.is_baby()) convo = GpTriggeredConversation.AnimalTreatBaby;
    else if (points_to_animal_heart_level(me.heart_points) < fiddle_get("ranching/misc/min_heart_level_for_breeding")) convo = GpTriggeredConversation.AnimalTreatBelowTwoHearts;
    else if (me.stable.availability() < 1) convo = GpTriggeredConversation.AnimalTreatNoRoom;
    else if (me.prototype.breeding.uses_egg && me.stable.incubator_availability() < 1) convo = GpTriggeredConversation.AnimalTreatNoIncubatorSpace;
    else if (blocking != undefined) {
        BREEDING_ANIMAL_CTX.breeding_partner = blocking.name;
        BREEDING_ANIMAL_CTX.animal_pair = capitalize(local_get(me.sex == Sex.Male ? me.prototype.core.male_other : me.prototype.core.female_other));
        BREEDING_ANIMAL_CTX.treat_item = item.get_display_name();
        convo = GpTriggeredConversation.AnimalTreatAlreadyTakenByOther;
    } else {
        convo = partner == undefined ? GpTriggeredConversation.AnimalTreatInitial : GpTriggeredConversation.AnimalTreatSecond;
        if (partner != undefined) BREEDING_ANIMAL_CTX.breeding_partner = partner.name;
        BREEDING_ANIMAL_CTX.animal_pair = local_get(me.sex == Sex.Male ? me.prototype.core.female_other : me.prototype.core.male_other);
    }
    play_conversation_from_path(NpcId.Caldarus, GAMEPLAY_CONVERSATIONS[convo], __mistrimulti_ranch_treat_answer, [me.idx, item.item_id]);
}

function __mistrimulti_ranch_treat_answer(driver, idx, item_id) {
    BREEDING_ANIMAL_CTX.animal_name = undefined;
    BREEDING_ANIMAL_CTX.animal_pair = undefined;
    BREEDING_ANIMAL_CTX.breeding_partner = undefined;
    BREEDING_ANIMAL_CTX.treat_item = undefined;
    if (driver.prompt_index_selected != 0 || !__mistrimulti_ranch_on("join")) return;
    var rc = __mistrimulti_ranch();
    var held = ARI.held_item();
    if (!rc.synced || held == undefined || held.item_id != item_id) return;
    __mistrimulti_ranch_ask_paid(rc, { a: "treat", i: idx, it: item_id }, {});
}

function __mistrimulti_ranch_press_manger(rc, subject) {
    var item = ARI.held_item();
    var b = __mistrimulti_ranch_stable_by_dyn(GRID.dyn_index);
    if (item == undefined || b == undefined) return undefined;
    __mistrimulti_ranch_ask_paid(rc, { a: "manger", b: __mistrimulti_ranch_bid(b), sd: subject[$ "left"] == true ? 0 : 1, it: item.item_id }, {});
    return false;
}

function __mistrimulti_ranch_press_give(rc, subject) {
    var node = subject[$ "node"];
    var item = ARI.held_item();
    if (!is_struct(node) || item == undefined) return undefined;
    var place = mistrimulti_grid_ref(node.parent_grid);
    if (place == undefined) return undefined;
    __mistrimulti_ranch_ask_paid(rc, { a: "fgive", l: place, x: node.top_left_x, y: node.top_left_y, it: item.item_id }, {});
    return false;
}

function mistrimulti_ranch_menu_opened(ctx) {
    if (!__mistrimulti_ranch_on("join") || ctx.kind != Menu.Adoption) return;
    try { ctx.menu.adopt_animal_to_building = mistrimulti_ranch_adopt_wrapper; }
    catch (e) { __mistrimulti_ranch_warn("The adoption menu could not be shared: " + string(e)); }
}

function mistrimulti_ranch_adopt_wrapper(building_idx, animal_kind, sex, variant, cost, name) {
    var rc = __mistrimulti_ranch();
    var b = __mistrimulti_ranch_stable_by_dyn(building_idx);
    if (b == undefined || !is_string(name)) return;
    var wh = ARI.perk_active(Perk.WelcomeHomeTwo) ? 2 : (ARI.perk_active(Perk.WelcomeHome) ? 1 : 0);
    __mistrimulti_ranch_ask_paid(rc, { a: "adopt", k: animal_kind, v: variant, s: sex, n: string_copy(name, 1, MISTRIMULTI_RANCH_NAME_MAX),
        b: __mistrimulti_ranch_bid(b), wh: wh }, { kind: animal_kind, variant: variant });
}

// A Tesserae tree pays into the shared pool: the host says who gets this ripening
function __mistrimulti_ranch_tree_interact(node) {
    var host = __mistrimulti_ranch_on("host");
    if (!host && !__mistrimulti_ranch_on("join")) return undefined;
    var rc = __mistrimulti_ranch();
    if (rc.applying > 0 || !can_interact(node)) return undefined;
    var place = mistrimulti_grid_ref(node.parent_grid);
    if (place == undefined) return undefined;
    if (host) {
        __mistrimulti_ranch_tree_tell(place, node);
        return undefined;
    }
    __mistrimulti_ranch_ask_paid(rc, { a: "shake", l: place, x: node.top_left_x, y: node.top_left_y }, { node: node });
    return true;
}

function __mistrimulti_ranch_tree_bare(node) {
    node.day_count = 0;
    if (node.renderer != undefined && instance_exists(node.renderer)) node.renderer.top_sheet_renderer.animation = spr_object_tesserae_tree_main_stage1;
}

// Every other copy of the tree turns bare too
function __mistrimulti_ranch_tree_tell(place, node) {
    if (__mistrimulti_runtime().mask != 0) __mistrimulti_ranch_send("ranch_struct", { shk: { l: place, x: node.top_left_x, y: node.top_left_y } }, -1);
}

function __mistrimulti_ranch_tree_told(d) {
    if (!is_struct(d)) return;
    var grid = mistrimulti_grid_by_ref(d[$ "l"]);
    if (grid == undefined || !__mistrimulti_ranch_int(d[$ "x"], 0, grid.dims.x - 1) || !__mistrimulti_ranch_int(d[$ "y"], 0, grid.dims.y - 1)) return;
    var ni = grid.try_node_index_for_cell(d.x, d.y);
    if (ni != undefined && grid.node_object_id[ni] == ObjectId.TesseraeTree) __mistrimulti_ranch_tree_bare(grid.node_parent[ni]);
}

function __mistrimulti_ranch_do_shake(d, from) {
    var grid = mistrimulti_grid_by_ref(d[$ "l"]);
    if (grid == undefined) return __mistrimulti_ranch_no("bad_request");
    if (!__mistrimulti_ranch_here(from, mistrimulti_room_of_grid(grid))) return __mistrimulti_ranch_no("not_here");
    if (!__mistrimulti_ranch_int(d[$ "x"], 0, grid.dims.x - 1) || !__mistrimulti_ranch_int(d[$ "y"], 0, grid.dims.y - 1)) return __mistrimulti_ranch_no("bad_request");
    var ni = grid.try_node_index_for_cell(d.x, d.y);
    if (ni == undefined || grid.node_object_id[ni] != ObjectId.TesseraeTree) return __mistrimulti_ranch_no("gone");
    var node = grid.node_parent[ni];
    if (node.day_count < 3) return __mistrimulti_ranch_no("already");
    __mistrimulti_ranch_tree_bare(node);
    __mistrimulti_ranch_tree_tell(d.l, node);
    return { ok: true };
}

function __mistrimulti_ranch_shake_answer(rc, node, ok) {
    if (!ok) {
        __mistrimulti_ranch_tree_bare(node);
        return;
    }
    // Out of the room by now: the ten coins of 10 go straight to the pool
    if (node.renderer == undefined || !instance_exists(node.renderer)) {
        ARI.modify_gold(100);
        node.day_count = 0;
        return;
    }
    node.day_count = 3;
    rc.applying++;
    try { interact(node); }
    catch (e) { __mistrimulti_ranch_warn("The tree could not be shaken: " + string(e)); }
    rc.applying--;
}

function mistrimulti_ranch_object_interact(node) {
    if (node.object_id == ObjectId.TesseraeTree) return __mistrimulti_ranch_tree_interact(node);
    if (__mistrimulti_runtime().enabled && __mistrimulti_furn_talks(node)) __mistrimulti_ranch().talk = node;
    if (node.object_id != ObjectId.StableCraftingTable) return undefined;
    if (__mistrimulti_ranch_on("host")) {
        try {
            __mistrimulti_ranch_note_site(__mistrimulti_ranch(), node);
            __mistrimulti_runtime().site_box = stable_crafting_table_node_get_turn_in_box(node);
        }
        catch (e) { __mistrimulti_ranch_warn("A building site could not be watched: " + string(e)); }
        return undefined;
    }
    if (!__mistrimulti_ranch_on("join")) return undefined;
    __mistrimulti_ranch_say("Ask the host to finish this building.");
    return true;
}

function __mistrimulti_ranch_note_site(rc, node) {
    var grid = node[$ "parent_grid"];
    if (!is_struct(grid) || !__mistrimulti_ranch_int(node[$ "blueprint_id"], 0, Blueprint.LEN - 1)) return;
    var place = mistrimulti_grid_ref(grid);
    var site = __mistrimulti_ranch_find_site(grid, node.blueprint_top_left_x, node.blueprint_top_left_y, node.blueprint_id);
    if (place == undefined || site == undefined) return;
    var brec = { k: "b", l: place, x: site.blueprint_top_left_x, y: site.blueprint_top_left_y, o: -1, bp: site.blueprint_id,
        tx: site.blueprint_top_left_x, ty: site.blueprint_top_left_y };
    __mistrimulti_ranch_note_pick(rc, brec, site, grid, 3600);
}

function __mistrimulti_ranch_collect_tick(rc) {
    if (rc.n mod 10 != 0 || rc.busy != "" || GRID == undefined || GRID.dyn_index == undefined) return;
    var b = __mistrimulti_ranch_stable_by_dyn(GRID.dyn_index);
    if (b == undefined) return;
    var bid = __mistrimulti_ranch_bid(b);
    var items = rc.pool[$ bid];
    if (!is_array(items) || array_length(items) == 0) return;
    __mistrimulti_ranch_ask(rc, "collect:" + bid, { a: "collect", b: bid }, {});
}

function mistrimulti_ranch_save_guard(ctx) {
    var r = __mistrimulti_runtime();
    if (!r.enabled || r.mode != "host" || r.world_path == "") return undefined;
    try { __mistrimulti_photo_return(__mistrimulti_ranch(), undefined); }
    catch (e) { __mistrimulti_ranch_warn("A date photo on its way could not be kept: " + string(e)); }
    try { __mistrimulti_ranch_house_due(__mistrimulti_ranch(), true); }
    catch (e) { __mistrimulti_ranch_warn("A house upgrade could not be built before the save: " + string(e)); }
    try { save_text_file(r.world_path + "/ranch.json", json_stringify({ v: 1, day: total_days(), pool: __mistrimulti_ranch().pool })); }
    catch (e) { __mistrimulti_ranch_warn("The barn products could not be saved."); }
    return undefined;
}

function __mistrimulti_ranch_pool_load(rc) {
    var r = __mistrimulti_runtime();
    rc.pool_loaded = true;
    var path = r.world_path + "/ranch.json";
    if (!file_exists(path)) return;
    var data = try_read_json_file(path);
    if (!is_struct(data) || data[$ "v"] != 1 || data[$ "day"] != total_days() || !is_struct(data[$ "pool"])) return;
    var names = struct_get_names(data.pool);
    for (var i = 0; i < array_length(names); i++) {
        var list = data.pool[$ names[i]];
        if (!is_array(list)) continue;
        for (var j = 0; j < array_length(list); j++) {
            var e = list[j];
            if (is_struct(e) && __mistrimulti_ranch_int(e[$ "i"], 0, ItemId.LEN - 1) && __mistrimulti_ranch_int(e[$ "n"], 1, 999)) __mistrimulti_ranch_pool_add(rc, names[i], e.i, e.n);
        }
    }
}

// Placed structures

function mistrimulti_ranch_use_guard(item) {
    var r = __mistrimulti_runtime();
    if (!r.enabled) return undefined;
    var rc = __mistrimulti_ranch();
    if (rc.applying > 0 || !is_struct(item[$ "prototype"])) return undefined;
    var use = item.prototype.use;
    if (use != ItemUse.PlaceObject && use != ItemUse.Blueprint && use != ItemUse.Flooring && use != ItemUse.Wallpaper) return undefined;
    try {
        if (use == ItemUse.PlaceObject) {
            rc.use = { t: r.ticks, item: item };
            return undefined;
        }
        if (r.mode == "join") return __mistrimulti_ranch_use_remote(rc, item, use);
        if (use == ItemUse.Blueprint) __mistrimulti_ranch_watch_blueprint(rc, item);
    } catch (e) {
        __mistrimulti_ranch_warn("An item use could not be shared: " + string(e));
    }
    return undefined;
}

function __mistrimulti_ranch_cell() {
    var ari = instance_find(obj_ari, 0);
    return ari.cell_select;
}

function __mistrimulti_ranch_use_remote(rc, item, use) {
    if (!rc.synced) {
        __mistrimulti_ranch_say("Waiting for the host.");
        return false;
    }
    if (!mistrimulti_build_allowed(__mistrimulti_runtime().id) && (use == ItemUse.Blueprint || is_home_location(CURRENT_LOCATION_ID))) {
        __mistrimulti_ranch_say(__mistrimulti_ranch_why("host_only"));
        return false;
    }
    var data = undefined;
    if (use == ItemUse.Blueprint) {
        if (CURRENT_LOCATION_ID != LocationId.Farm) return undefined;
        var cell = __mistrimulti_ranch_cell();
        data = { a: "place", t: "b", l: CURRENT_LOCATION_ID, x: (cell.x div 2) * 2, y: (cell.y div 2) * 2,
            bp: item.prototype.blueprint.blueprint, it: item.item_id };
    } else if (is_home_location(CURRENT_LOCATION_ID)) {
        data = { a: "place", t: use == ItemUse.Flooring ? "fl" : "wp", l: CURRENT_LOCATION_ID, it: item.item_id,
            inf: try_infusion_to_string(item.infusion) ?? "" };
    } else {
        return undefined;
    }
    __mistrimulti_ranch_ask_paid(rc, data, { item: item });
    return false;
}

function mistrimulti_ranch_place_guard(ctx) {
    var r = __mistrimulti_runtime();
    if (!r.enabled || ctx.stack_count > 0) return undefined;
    var rc = __mistrimulti_ranch();
    var use = rc.use;
    if (rc.applying > 0 || use == undefined || use.t != r.ticks) return undefined;
    rc.use = undefined;
    if (ctx.proto.object_id != use.item.prototype.object) return undefined;
    try {
        if (r.mode == "join") {
            var place = mistrimulti_grid_ref(ctx.grid);
            if (!rc.synced || place == undefined) {
                __mistrimulti_ranch_say(rc.synced ? "Furniture can only be placed in the farm, the house and inside your buildings in multiplayer." : "Waiting for the host.");
                return false;
            }
            if (!mistrimulti_build_allowed(r.id)) {
                __mistrimulti_ranch_say(__mistrimulti_ranch_why("host_only"));
                return false;
            }
            var inf = try_infusion_to_string(use.item.infusion) ?? "";
            var ask = { a: "place", t: "f", l: place, x: ctx.x, y: ctx.y,
                o: ctx.proto.object_id, r: ctx.rotation, it: use.item.item_id, inf: inf };
            if (__mistrimulti_photo_has(use.item)) __mistrimulti_photo_place(rc, ask, use.item);
            else __mistrimulti_ranch_ask_paid(rc, ask, { item: use.item });
            return false;
        }
        var mine = mistrimulti_grid_ref(ctx.grid);
        if (r.mode == "host" && mine != undefined) {
            array_push(rc.watch, { t: "f", l: mine, x: ctx.x, y: ctx.y, o: ctx.proto.object_id, r: ctx.rotation,
                count: __mistrimulti_ranch_placed_count(ctx.proto.object_id), until: rc.n + 40 });
        }
    } catch (e) {
        __mistrimulti_ranch_warn("A placement could not be shared: " + string(e));
    }
    return undefined;
}

function __mistrimulti_ranch_placed_count(object_id) {
    return GAME_STATS.furniture_placed[$ object_id_to_string(object_id)] ?? 0;
}

function __mistrimulti_ranch_watch_blueprint(rc, item) {
    var cell = __mistrimulti_ranch_cell();
    array_push(rc.watch, { t: "b", l: LocationId.Farm, x: (cell.x div 2) * 2, y: (cell.y div 2) * 2,
        bp: item.prototype.blueprint.blueprint, it: item.item_id, until: rc.n + 40 });
}

function __mistrimulti_ranch_stairs_pair(node, o) {
    var stairs = node.prototype[$ "house_stairs"];
    return stairs != undefined && stairs.paired_object == o;
}

function __mistrimulti_ranch_find_new(rc, grid, w) {
    for (var dist = 0; dist <= 8; dist++) {
        for (var dx = -4; dx <= 4; dx++) {
            for (var dy = -4; dy <= 4; dy++) {
                if ((dx < 0 ? -dx : dx) + (dy < 0 ? -dy : dy) != dist) continue;
                var here = __mistrimulti_furn_nodes_at(grid, w.x + dx, w.y + dy);
                for (var h = 0; h < array_length(here); h++) {
                    var node = here[h].node;
                    if (node.object_id != w.o && !__mistrimulti_ranch_stairs_pair(node, w.o)) continue;
                    var known = false;
                    for (var i = 0; i < array_length(rc.led); i++) if (rc.led[i].node == node) known = true;
                    if (!known) return node;
                }
            }
        }
    }
    return undefined;
}

function __mistrimulti_ranch_empty_site(grid, x, y, bp) {
    var size = BLUEPRINT_PROTOTYPES[bp].size;
    for (var dx = 0; dx < size.x; dx++) {
        for (var dy = 0; dy < size.y; dy++) {
            var ni = grid.try_node_index_for_cell(x + dx, y + dy);
            if (ni != undefined && grid.node_object_id[ni] != undefined) __mistrimulti_furn_empty_chests(grid.node_parent[ni]);
        }
    }
}

function __mistrimulti_ranch_find_site(grid, x, y, bp) {
    var size = BLUEPRINT_PROTOTYPES[bp].size;
    for (var dx = 0; dx < size.x; dx++) {
        for (var dy = 0; dy < size.y; dy++) {
            var ni = grid.try_node_index_for_cell(x + dx, y + dy);
            if (ni == undefined || grid.node_object_id[ni] == undefined) continue;
            var node = grid.node_parent[ni];
            if (node[$ "blueprint_id"] == bp && node[$ "blueprint_top_left_x"] == x && node[$ "blueprint_top_left_y"] == y) return node;
        }
    }
    return undefined;
}

function __mistrimulti_ranch_ledger_add(rc, grid, rec, node) {
    if (is_struct(node) && __mistrimulti_furn_farm_owned(node)) return;
    if (is_struct(node) && is_struct(node[$ "parent_grid"])) grid = node.parent_grid;
    __mistrimulti_ranch_ledger_check(rc);
    __mistrimulti_ranch_picks_check(rc);
    __mistrimulti_ranch_gone_back(rc, rec, node);
    if (array_length(rc.led) >= MISTRIMULTI_RANCH_LEDGER_MAX) array_delete(rc.led, 0, 1);
    rec.dy = total_days();
    array_push(rc.led, { rec: rec, node: node, grid: grid });
}

function __mistrimulti_ranch_looks(node) {
    return string(node[$ "cardinal_index"] ?? 0) + "/" + string(node[$ "infusion"] ?? "") + "/" + string(node[$ "blueprint_spawner"] ?? "");
}

function __mistrimulti_ranch_gone_back(rc, rec, node) {
    if (!is_struct(node) || rec[$ "dk"] != undefined) return;
    var at = rec.k == "f" ? __mistrimulti_furn_where({}, node) : {};
    var path = json_stringify(at[$ "p"] ?? []);
    for (var i = 0; i < array_length(rc.gone); i++) {
        var g = rc.gone[i];
        if (g.k != rec.k || string(g.l) != string(rec.l)) continue;
        if (rec.k == "b") {
            if (g.bp != rec.bp || g.x != rec.x || g.y != rec.y) continue;
        } else if (g.o != node.object_id || g.tx != node.top_left_x || g.ty != node.top_left_y || g[$ "rg"] != at[$ "rg"]
            || json_stringify(g[$ "p"] ?? []) != path) continue;
        g.re = __mistrimulti_ranch_looks(node);
    }
}

function __mistrimulti_ranch_forget_retry(rc, del) {
    for (var i = array_length(rc.retry) - 1; i >= 0; i--) {
        var rec = rc.retry[i][$ "rec"];
        if (!is_struct(rec) || rec.k != del[$ "k"] || string(rec.l) != string(del.l) || rec.x != del[$ "x"] || rec.y != del[$ "y"]) continue;
        if (rec.k == "f" ? rec.o == del[$ "o"] : rec.bp == del[$ "bp"]) array_delete(rc.retry, i, 1);
    }
}

function __mistrimulti_ranch_watch_own(rc) {
    var i = 0;
    while (i < array_length(rc.watch)) {
        var w = rc.watch[i];
        var grid = mistrimulti_grid_by_ref(w.l);
        var done = false;
        if (grid == undefined) done = true;
        else if (w.t == "f" && __mistrimulti_ranch_placed_count(w.o) > w.count) {
            var node = __mistrimulti_ranch_find_new(rc, grid, w);
            done = true;
            if (node != undefined) {
                var rec = { k: "f", l: w.l, x: w.x, y: w.y, o: node.object_id, r: w.r, inf: node[$ "infusion"] ?? "" };
                var shown = __mistrimulti_photo_is_frame(w.o) ? __mistrimulti_photo_of_node(rc, node) : "";
                if (shown != "") rec.dk = shown;
                __mistrimulti_ranch_ledger_add(rc, grid, rec, node);
                __mistrimulti_ranch_send("ranch_struct", { add: [rec] }, -1);
            }
        } else if (w.t == "b") {
            var site = __mistrimulti_ranch_find_site(grid, w.x, w.y, w.bp);
            if (site != undefined) {
                done = true;
                var brec = { k: "b", l: w.l, x: w.x, y: w.y, bp: w.bp, it: w.it };
                __mistrimulti_ranch_ledger_add(rc, grid, brec, site);
                __mistrimulti_ranch_send("ranch_struct", { add: [brec] }, -1);
            }
        }
        if (done || rc.n > w.until) array_delete(rc.watch, i, 1);
        else i++;
    }
}

function __mistrimulti_ranch_node_alive(e) {
    var ni = e.grid.try_node_index_for_cell(e.node.top_left_x, e.node.top_left_y);
    if (ni == undefined) return false;
    if (__mistrimulti_furn_is_rug(e.node)) return e.grid.node_rug_parent[ni] == e.node;
    return e.grid.node_parent[ni] == e.node;
}

function __mistrimulti_ranch_ledger_check(rc) {
    var gone = [];
    for (var i = array_length(rc.led) - 1; i >= 0; i--) {
        if (__mistrimulti_ranch_node_alive(rc.led[i])) continue;
        var rec = rc.led[i].rec;
        var del = { k: rec.k, l: rec.l, x: rec.x, y: rec.y, o: rec[$ "o"] ?? -1, bp: rec[$ "bp"] ?? -1,
            tx: rc.led[i].node.top_left_x, ty: rc.led[i].node.top_left_y };
        if (rec.k == "f") __mistrimulti_furn_where(del, rc.led[i].node);
        array_push(gone, del);
        __mistrimulti_ranch_gone_add(rc, del);
        array_delete(rc.led, i, 1);
    }
    if (array_length(gone) > 0) __mistrimulti_ranch_send("ranch_struct", { del: gone }, -1);
}

function __mistrimulti_ranch_gone_add(rc, del) {
    if (array_length(rc.gone) >= MISTRIMULTI_RANCH_LEDGER_MAX) array_delete(rc.gone, 0, 1);
    array_push(rc.gone, del);
}

function mistrimulti_ranch_tool_targets(value, ctx) {
    var r = __mistrimulti_runtime();
    if (!r.enabled || GRID == undefined) return undefined;
    if (r.mode == "join") return __mistrimulti_ranch_guest_pick(r, value, ctx);
    if (r.mode != "host") return undefined;
    var rc = __mistrimulti_ranch();
    if (rc.applying > 0) return undefined;
    try {
        if (ctx.item.prototype.tool_type != ToolType.PickAxe) return undefined;
        var place = mistrimulti_grid_ref(GRID);
        if (place == undefined) return undefined;
        for (var i = 0; i < min(value.count(), 64); i++) {
            var cell = value.get(i);
            for (var c = 0; c < 4; c++) __mistrimulti_ranch_note_cell(rc, place, cell.x + (c div 2), cell.y + (c mod 2));
        }
    } catch (e) {
        __mistrimulti_ranch_warn("A pickaxe swing could not be noted: " + string(e));
    }
    return undefined;
}

function __mistrimulti_ranch_note_cell(rc, place, cx, cy) {
    var ni = GRID.try_node_index_for_cell(cx, cy);
    if (ni == undefined) return;
    var site = GRID.node_object_id[ni] == undefined ? undefined : GRID.node_parent[ni];
    if (is_struct(site) && is_real(site[$ "blueprint_id"])) {
        var brec = { k: "b", l: place, x: site.blueprint_top_left_x, y: site.blueprint_top_left_y, o: -1, bp: site.blueprint_id,
            tx: site.blueprint_top_left_x, ty: site.blueprint_top_left_y };
        __mistrimulti_ranch_note_pick(rc, brec, site, GRID);
        return;
    }
    var here = __mistrimulti_furn_nodes_at(GRID, cx, cy);
    var found = array_length(here);
    for (var h = 0; h < found; h++) {
        var top = here[h].node;
        if (here[h].grid == GRID && !__mistrimulti_furn_is_rug(top) && is_struct(top[$ "child_grid"])) __mistrimulti_furn_collect(top.child_grid, 1, here);
    }
    for (var h = 0; h < array_length(here); h++) {
        var node = here[h].node;
        if (__mistrimulti_furn_farm_owned(node)) continue;
        var rec = { k: "f", l: place, x: node.top_left_x, y: node.top_left_y, o: node.object_id, bp: -1,
            tx: node.top_left_x, ty: node.top_left_y };
        __mistrimulti_furn_where(rec, node);
        __mistrimulti_ranch_note_pick(rc, rec, node, here[h].grid);
    }
}

// Bombs and Fire Breath pick and chop without tool.targets
function mistrimulti_ranch_tarball(ball, ctx) {
    var r = __mistrimulti_runtime();
    if (!r.enabled || GRID == undefined) return undefined;
    if (CURRENT_LOCATION_ID == LocationId.Dungeon) { mistrimulti_dg_tarball(ball); return undefined; }
    if (ball[$ "can_pick_grid_objects"] != true && ball[$ "can_chop_grid_objects"] != true) return undefined;
    if (r.mode == "join") {
        ball.can_pick_grid_objects = false;
        ball.can_chop_grid_objects = false;
        return undefined;
    }
    var place = mistrimulti_grid_ref(GRID);
    if (r.mode != "host" || place == undefined) return undefined;
    var rc = __mistrimulti_ranch();
    try {
        var size = is_struct(ball[$ "dimensions"]) ? ball.dimensions : { x: 0, y: 0 };
        var own = ball[$ "collision_mode"] == TarballCollision.BuiltIn;
        var right = (own ? ball.bbox_right : ball.x + size.x) div 8 + 1;
        var bottom = (own ? ball.bbox_bottom : ball.y + size.y) div 8 + 1;
        for (var cx = (own ? ball.bbox_left : ball.x) div 8 - 1; cx <= right; cx++) {
            for (var cy = (own ? ball.bbox_top : ball.y) div 8 - 1; cy <= bottom; cy++) __mistrimulti_ranch_note_cell(rc, place, cx, cy);
        }
    } catch (e) { __mistrimulti_ranch_warn("A blast could not be noted: " + string(e)); }
    return undefined;
}

function __mistrimulti_ranch_note_pick(rc, rec, node, grid, ticks = 60) {
    var known = false;
    for (var j = 0; j < array_length(rc.led) && !known; j++) known = rc.led[j].node == node;
    for (var k = 0; k < array_length(rc.picks) && !known; k++) {
        if (rc.picks[k].node == node) {
            rc.picks[k].until = max(rc.picks[k].until, rc.n + ticks);
            known = true;
        }
    }
    if (!known && array_length(rc.picks) < 64) array_push(rc.picks, { rec: rec, node: node, grid: grid, until: rc.n + ticks });
}

function __mistrimulti_ranch_picks_check(rc) {
    var gone = [];
    for (var i = array_length(rc.picks) - 1; i >= 0; i--) {
        var p = rc.picks[i];
        var alive = p.rec.k == "b" ? __mistrimulti_ranch_find_site(p.grid, p.rec.x, p.rec.y, p.rec.bp) != undefined
            : __mistrimulti_ranch_node_alive(p);
        if (!alive) {
            array_push(gone, p.rec);
            __mistrimulti_ranch_gone_add(rc, p.rec);
            array_delete(rc.picks, i, 1);
        } else if (rc.n > p.until) {
            array_delete(rc.picks, i, 1);
        }
    }
    if (array_length(gone) > 0 && __mistrimulti_runtime().mask != 0) __mistrimulti_ranch_send("ranch_struct", { del: gone }, -1);
}

function __mistrimulti_ranch_rec_valid(rec) {
    if (!is_struct(rec) || !is_string(rec[$ "k"])) return false;
    if (!__mistrimulti_ranch_place_ok(rec[$ "l"])) return false;
    var grid = mistrimulti_grid_by_ref(rec.l);
    if (!__mistrimulti_ranch_int(rec[$ "x"], 0, grid == undefined ? 4095 : grid.dims.x - 1)
        || !__mistrimulti_ranch_int(rec[$ "y"], 0, grid == undefined ? 4095 : grid.dims.y - 1)) return false;
    if (rec.k == "f") {
        return __mistrimulti_ranch_int(rec[$ "o"], 0, ObjectId.LEN - 1) && object_id_to_object_category(rec.o) == ObjectCategory.Furniture
            && __mistrimulti_ranch_int(rec[$ "r"], -64, 64) && __mistrimulti_ranch_text(rec[$ "inf"], 48)
            && (rec[$ "dk"] == undefined || (__mistrimulti_photo_key_ok(rec.dk) && __mistrimulti_photo_is_frame(rec.o)));
    }
    if (rec.k == "b") return __mistrimulti_ranch_int(rec[$ "bp"], 0, Blueprint.LEN - 1) && __mistrimulti_ranch_int(rec[$ "it"], 0, ItemId.LEN - 1);
    return false;
}

function __mistrimulti_ranch_apply_placement(rc, rec, id = undefined) {
    if (!__mistrimulti_ranch_on("join") || !is_struct(rec)) return;
    if (rec[$ "k"] == "fl" || rec[$ "k"] == "wp") {
        if (__mistrimulti_ranch_int(rec[$ "l"], 0, LocationId.LEN - 1) && __mistrimulti_ranch_text(rec[$ "nm"], 48)) {
            rc.applying++;
            try { __mistrimulti_ranch_set_decor(rec.l, rec.k == "fl", rec.nm); }
            catch (e) { __mistrimulti_ranch_warn("A shared floor could not be applied: " + string(e)); }
            rc.applying--;
        }
        return;
    }
    if (!__mistrimulti_ranch_rec_valid(rec)) return;
    if (array_length(rc.unsure) > 0) __mistrimulti_ranch_unsure_check(rc, rec, id);
    __mistrimulti_ranch_forget_retry(rc, rec);
    // Behind whatever still waits in that place: a vase must not arrive before its table
    if ((__mistrimulti_ranch_waits(rc, rec.l) || !__mistrimulti_ranch_place_local(rec)) && array_length(rc.retry) < MISTRIMULTI_RANCH_LEDGER_MAX) {
        array_push(rc.retry, { rec: rec, until: rc.n + 72000 });
    }
}

function __mistrimulti_ranch_waits(rc, place) {
    for (var i = 0; i < array_length(rc.retry); i++) {
        var rec = rc.retry[i][$ "rec"];
        if (is_struct(rec) && string(rec.l) == string(place)) return true;
    }
    return false;
}

function __mistrimulti_ranch_scene(grid) {
    try { return grid == GRID && MIST.is_running() == true; } catch (e) { return false; }
}

// Crafting is a scene too, but nobody walks in it
function __mistrimulti_ranch_real_scene(grid) {
    try { return __mistrimulti_ranch_scene(grid) && MIST.active_cutscene[$ "id"] != "crafting"; } catch (e) { return false; }
}

function __mistrimulti_ranch_place_local(rec) {
    var rc = __mistrimulti_ranch();
    var grid = mistrimulti_grid_by_ref(rec.l);
    if (grid == undefined) return false;
    if (__mistrimulti_ranch_scene(grid)) return false; // tried again after the scene
    // It belongs in the building that replaces the one still standing here
    for (var w = 0; w < array_length(rc.retry) && is_string(rec.l); w++) {
        var raze = rc.retry[w][$ "raze"];
        if (raze != undefined && rec.l == "b" + string(raze.x) + "_" + string(raze.y)) return false;
    }
    var ok = false;
    rc.applying++;
    try {
        if (rec.k == "f") {
            var paired = NODE_PROTOTYPES[rec.o][$ "house_stairs"] == undefined ? undefined : get_house_corresponding_room(grid.location_id);
            var lost = paired == undefined || GRIDS[paired] == undefined ? undefined : GRIDS[paired].lost_items;
            var kept = lost == undefined ? 0 : lost.count();
            var lying = lost == undefined ? [] : __mistrimulti_dr_instances();
            var node = grid.write_node(rec.x, rec.y, rec.o, rec.r);
            while (lost != undefined && lost.count() > kept) lost.remove(lost.count() - 1);
            if (lost != undefined) {
                var fell = __mistrimulti_dr_instances();
                for (var q = 0; q < array_length(fell); q++) if (!array_contains(lying, fell[q])) instance_destroy(fell[q]);
            }
            if (node != undefined) {
                node.infusion = rec.inf == "" ? undefined : rec.inf;
                var home = is_struct(node[$ "parent_grid"]) ? node.parent_grid : grid;
                if (__mistrimulti_furn_farm_owned(node)) mistrimulti_farm_seen(rec.l, node.top_left_x, node.top_left_y);
                else array_push(rc.applied, { rec: rec, node: node, grid: home, day: rec[$ "dy"] ?? total_days() });
                ok = true;
                __mistrimulti_photo_attach(rc, node, home, rec[$ "dk"]);
            } else {
                var here = __mistrimulti_furn_nodes_at(grid, rec.x, rec.y);
                for (var h = 0; h < array_length(here) && !ok; h++) {
                    ok = here[h].node.object_id == rec.o;
                    if (ok && __mistrimulti_furn_farm_owned(here[h].node)) {
                        here[h].node.infusion = rec.inf == "" ? undefined : rec.inf;
                        mistrimulti_farm_seen(rec.l, here[h].node.top_left_x, here[h].node.top_left_y);
                    }
                    if (ok) __mistrimulti_photo_attach(rc, here[h].node, here[h].grid, rec[$ "dk"]);
                }
                if (__mistrimulti_furn_farm_owned({ prototype: NODE_PROTOTYPES[rec.o] })) ok = true;
            }
        } else {
            ok = __mistrimulti_ranch_find_site(grid, rec.x, rec.y, rec.bp) != undefined;
            if (!ok && write_blueprint_to_location(grid, rec.x, rec.y, rec.bp, item_id_to_string(rec.it))) {
                array_push(rc.applied, { rec: rec, node: __mistrimulti_ranch_find_site(grid, rec.x, rec.y, rec.bp), grid: grid, day: rec[$ "dy"] ?? total_days() });
                ok = true;
            }
        }
    } catch (e) {
        __mistrimulti_ranch_warn("A shared placement failed: " + string(e));
        ok = true;
    }
    rc.applying--;
    return ok;
}

function __mistrimulti_ranch_revert_applied(rc) {
    rc.applying++;
    try {
        for (var i = array_length(rc.applied) - 1; i >= 0; i--) {
            var e = rc.applied[i];
            if (e.day < total_days()) continue; // in the host's save since that night
            if (e.node == undefined || !__mistrimulti_ranch_node_alive(e)) continue;
            if (e.rec.k == "f" && __mistrimulti_furn_is_rug(e.node)) erase_rug_node(e.grid, e.grid.try_node_index_for_cell(e.node.top_left_x, e.node.top_left_y));
            else if (e.rec.k == "f") {
                __mistrimulti_furn_release_toy(e.node);
                __mistrimulti_furn_empty_chests(e.node);
                erase_object_node(e.grid, e.grid.try_node_index_for_cell(e.node.top_left_x, e.node.top_left_y));
                __mistrimulti_furn_talk_gone(e.node);
            } else {
                __mistrimulti_ranch_empty_site(e.grid, e.rec.x, e.rec.y, e.rec.bp);
                remove_blueprint_from_location(e.grid, e.rec.x, e.rec.y, e.rec.bp);
            }
        }
    } catch (err) {
        __mistrimulti_ranch_warn("Shared placements could not be taken back: " + string(err));
    }
    rc.applying--;
    rc.applied = [];
}

// A grazing animal finishes with whatever stands on its tile (AnimalFsm.gml cleanup_food): anything but grass or a crop stops the game
function __mistrimulti_ranch_stop_grazing() {
    if (GRID == undefined || CURRENT_LOCATION_ID != LocationId.Farm) return;
    for (var i = 0; i < instance_number(obj_player_animal); i++) {
        var a = instance_find(obj_player_animal, i);
        if (a.fsm.current_state_id() != AnimalState.Eat) continue;
        var there = GRID.node_object_id[a.fsm.current_state().eating_instance_node];
        if (there == undefined) continue;
        var cat = object_id_to_object_category(there);
        if (cat != ObjectCategory.Grass && cat != ObjectCategory.Crop) a.fsm.change_state_instant(AnimalState.Idle);
    }
}

// Animals playing on a toy keep its picture, so they get off before the toy goes
function __mistrimulti_furn_release_toy(node) {
    if (!is_struct(node) || node.prototype[$ "animal_toy"] == undefined || animals_using_toy(node) == 0) return;
    for (var k = 0; k < 2; k++) {
        var kind = k == 0 ? obj_player_animal : obj_pet;
        for (var i = 0; i < instance_number(kind); i++) {
            var a = instance_find(kind, i);
            if (a.fsm.current_state_id() != (k == 0 ? AnimalState.UsingToy : PetState.UsingToy) || a.fsm.current_state().toy != node) continue;
            a.y = node.renderer.y;
            a.object_id_to_ignore = node.object_id;
            a.fsm.change_state_instant(k == 0 ? AnimalState.Wander : PetState.Wander);
        }
    }
    stop_animal_toy_sfx(node);
    node.animal_count = 0;
}

function __mistrimulti_ranch_remove_local(rec) {
    var rc = __mistrimulti_ranch();
    if (!is_struct(rec) || rec[$ "no"] == 1 || !__mistrimulti_ranch_place_ok(rec[$ "l"])) return;
    __mistrimulti_ranch_forget_retry(rc, rec);
    var grid = mistrimulti_grid_by_ref(rec.l);
    if (grid != undefined && rec[$ "k"] == "f") grid = __mistrimulti_furn_grid(grid, rec[$ "p"]);
    if (grid == undefined || !__mistrimulti_ranch_int(rec[$ "tx"], 0, grid.dims.x - 1) || !__mistrimulti_ranch_int(rec[$ "ty"], 0, grid.dims.y - 1)) return;
    rc.applying++;
    try {
        if (rec.k == "f") {
            var ni = grid.try_node_index_for_cell(rec.tx, rec.ty);
            if (rec[$ "rg"] == 1) {
                if (ni != undefined && grid.node_rug_id[ni] == rec[$ "o"] && grid.node_rug_parent[ni].top_left_x == rec.tx
                    && grid.node_rug_parent[ni].top_left_y == rec.ty) erase_rug_node(grid, ni);
            } else if (ni != undefined && grid.node_object_id[ni] == rec[$ "o"] && rec[$ "re"] != __mistrimulti_ranch_looks(grid.node_parent[ni])) {
                var farms = __mistrimulti_furn_farm_owned(grid.node_parent[ni]);
                var old = grid.node_parent[ni];
                __mistrimulti_furn_release_toy(old);
                __mistrimulti_furn_empty_chests(old);
                erase_object_node(grid, ni);
                __mistrimulti_furn_talk_gone(old);
                if (farms) mistrimulti_farm_seen(rec.l, rec.tx, rec.ty);
                if (rec.o == ObjectId.BabyCradle) mistrimulti_progress_cradle_gone();
            }
        } else if (rec.k == "b" && __mistrimulti_ranch_int(rec[$ "bp"], 0, Blueprint.LEN - 1)) {
            var site = __mistrimulti_ranch_find_site(grid, rec.x, rec.y, rec.bp);
            if (site != undefined && rec[$ "re"] != __mistrimulti_ranch_looks(site)) {
                __mistrimulti_ranch_empty_site(grid, rec.x, rec.y, rec.bp);
                remove_blueprint_from_location(grid, rec.x, rec.y, rec.bp);
            }
        }
    } catch (e) {
        __mistrimulti_ranch_warn("A shared removal failed: " + string(e));
    }
    rc.applying--;
}

function __mistrimulti_ranch_build_local(rec) {
    var rc = __mistrimulti_ranch();
    if (!is_struct(rec) || !__mistrimulti_ranch_int(rec[$ "o"], 0, ObjectId.LEN - 1) || object_id_to_object_category(rec.o) != ObjectCategory.Building) return true;
    var farm = GRIDS[LocationId.Farm];
    if (!__mistrimulti_ranch_int(rec[$ "x"], 0, farm.dims.x - 1) || !__mistrimulti_ranch_int(rec[$ "y"], 0, farm.dims.y - 1)) return true;
    if (!__mistrimulti_ranch_int(rec[$ "vr"], 0, 16) || !__mistrimulti_ranch_text(rec[$ "n"], MISTRIMULTI_RANCH_NAME_MAX)) return true;
    for (var w = 0; w < array_length(rc.retry); w++) {
        var raze = rc.retry[w][$ "raze"];
        if (raze != undefined && raze.x == rec.x && raze.y == rec.y) return false;
    }
    var all = get_buildings();
    for (var i = 0; i < all.count(); i++) {
        var b = all.get(i);
        if (b.top_left_x != rec.x || b.top_left_y != rec.y) continue;
        if (b.object_id == rec.o) b.name = rec.n;
        return true;
    }
    var ok = false;
    rc.applying++;
    try {
        var size = NODE_PROTOTYPES[rec.o][$ "size"];
        if (!is_struct(size) || !is_real(size[$ "x"]) || !is_real(size[$ "y"])) size = { x: 2, y: 2 };
        for (var dx = 0; dx < size.x; dx++) {
            for (var dy = 0; dy < size.y; dy++) {
                var ni = farm.try_node_index_for_cell(rec.x + dx, rec.y + dy);
                if (ni == undefined || farm.node_object_id[ni] == undefined) continue;
                var piece = farm.node_parent[ni];
                if (is_real(piece[$ "blueprint_id"])) {
                    __mistrimulti_ranch_empty_site(farm, piece.blueprint_top_left_x, piece.blueprint_top_left_y, piece.blueprint_id);
                    remove_blueprint_from_location(farm, piece.blueprint_top_left_x, piece.blueprint_top_left_y, piece.blueprint_id);
                    dx = size.x;
                    break;
                }
            }
        }
        var node = farm.write_node(rec.x, rec.y, rec.o, rec.vr);
        if (node != undefined) {
            node.name = rec.n;
            ok = true;
        }
    } catch (e) {
        __mistrimulti_ranch_warn("A shared building failed: " + string(e));
        ok = true;
    }
    rc.applying--;
    return ok;
}

// The game keeps the chests of a removed building in STORAGE_NODES: crafting would go on using what this copy holds
function __mistrimulti_ranch_empty_building(b) {
    var inside = DYNAMIC_GRIDS.get(b.dyn_index);
    if (inside == undefined) return;
    for (var i = STORAGE_NODES.count() - 1; i >= 0; i--) {
        var node = STORAGE_NODES.get(i);
        var grid = node[$ "parent_grid"];
        for (var depth = 0; depth < 4 && grid != undefined && grid[$ "parent_node"] != undefined; depth++) grid = grid.parent_node[$ "parent_grid"];
        if (grid != inside) continue;
        __mistrimulti_furn_empty_chests(node);
        STORAGE_NODES.remove(i);
    }
}

function __mistrimulti_ranch_raze_local(rec) {
    var rc = __mistrimulti_ranch();
    if (!is_struct(rec) || !__mistrimulti_ranch_int(rec[$ "x"], 0, 4096) || !__mistrimulti_ranch_int(rec[$ "y"], 0, 4096)) return true;
    var all = get_buildings();
    var b = undefined;
    for (var i = 0; i < all.count(); i++) {
        var c = all.get(i);
        if (c.top_left_x == rec.x && c.top_left_y == rec.y && c.object_id == rec[$ "o"]) b = c;
    }
    if (b == undefined) return true;
    if (GRID != undefined && GRID.dyn_index != undefined && GRID.dyn_index == b[$ "dyn_index"]) return false;
    // On the way in: the game stops when the room starts and its grid is gone
    if (TAXI.itinerary != undefined && TAXI.itinerary[$ "dyn_index"] != undefined && TAXI.itinerary.dyn_index == b[$ "dyn_index"]) return false;
    // The night's menu tours the buildings that stood when it opened
    if (ANCHOR.get_menu(Menu.Eod) != undefined) return false;
    // Choosing a barn takes the player to the farm and back into the building they stood in, a greenhouse too
    if (array_length(rc.held) > 0 || __mistrimulti_ranch_dc_menu_open()) return false;
    var bid = __mistrimulti_ranch_bid(b);
    rc.applying++;
    try {
        if (b.stable != undefined) {
            var inside = __mistrimulti_ranch_stalls(b.stable);
            for (var a = 0; a < array_length(inside); a++) __mistrimulti_ranch_drop(rc, inside[a]);
        }
        __mistrimulti_ranch_empty_building(b);
        erase_object_node_by_parent(GRIDS[LocationId.Farm], b);
        struct_remove(rc.deferred, bid);
    } catch (e) {
        __mistrimulti_ranch_warn("A building could not be taken down: " + string(e));
    }
    rc.applying--;
    return true;
}

function __mistrimulti_ranch_struct_message(rc, data) {
    if (!__mistrimulti_ranch_on("join") || !is_struct(data)) return;
    __mistrimulti_ranch_session(rc);
    var brm = data[$ "brm"];
    if (is_array(brm)) {
        for (var r = 0; r < min(array_length(brm), 64); r++) {
            for (var q = array_length(rc.retry) - 1; q >= 0; q--) {
                var old = rc.retry[q][$ "build"];
                if (old != undefined && is_struct(brm[r]) && old[$ "x"] == brm[r][$ "x"] && old[$ "y"] == brm[r][$ "y"]) array_delete(rc.retry, q, 1);
            }
            if (!__mistrimulti_ranch_raze_local(brm[r]) && array_length(rc.retry) < MISTRIMULTI_RANCH_LEDGER_MAX) array_push(rc.retry, { raze: brm[r], until: MISTRIMULTI_RANCH_I32 });
        }
    }
    var bld = data[$ "bld"];
    if (is_array(bld)) {
        for (var b = 0; b < min(array_length(bld), 64); b++) {
            if (!__mistrimulti_ranch_build_local(bld[b]) && array_length(rc.retry) < MISTRIMULTI_RANCH_LEDGER_MAX) array_push(rc.retry, { build: bld[b], until: rc.n + 72000 });
        }
    }
    var add = data[$ "add"];
    if (is_array(add)) {
        for (var i = 0; i < min(array_length(add), MISTRIMULTI_RANCH_LEDGER_MAX); i++) __mistrimulti_ranch_apply_placement(rc, add[i]);
    }
    var del = data[$ "del"];
    if (is_array(del)) {
        for (var j = 0; j < min(array_length(del), 64); j++) __mistrimulti_ranch_remove_local(del[j]);
    }
    __mistrimulti_ranch_tree_told(data[$ "shk"]);
}

function mistrimulti_ranch_struct_event(from, data, ctx) {
    if (from == 0) __mistrimulti_ranch_struct_message(__mistrimulti_ranch(), data);
    return true;
}

function mistrimulti_ranch_struct_blob(from, text, meta) {
    if (from != 0) return true;
    var data = undefined;
    try { data = json_parse(text); }
    catch (e) { __mistrimulti_ranch_warn("A shared placement list could not be read."); }
    __mistrimulti_ranch_struct_message(__mistrimulti_ranch(), data);
    return true;
}

function __mistrimulti_ranch_retry_tick(rc) {
    var i = 0;
    while (i < array_length(rc.retry)) { // in the order they came
        var e = rc.retry[i];
        var done = false;
        if (is_struct(e[$ "raze"])) done = __mistrimulti_ranch_raze_local(e.raze);
        else if (is_struct(e[$ "rec"])) done = __mistrimulti_ranch_place_local(e.rec);
        else done = __mistrimulti_ranch_build_local(e.build);
        if (done || rc.n > e.until) array_delete(rc.retry, i, 1);
        else i++;
    }
}

function __mistrimulti_ranch_do_place(rc, d, from) {
    var t = d[$ "t"];
    var grid = mistrimulti_grid_by_ref(d[$ "l"]);
    if (grid == undefined || !__mistrimulti_ranch_int(d[$ "it"], 0, ItemId.LEN - 1)) return __mistrimulti_ranch_no("bad_request");
    if (!__mistrimulti_ranch_here(from, mistrimulti_room_of_grid(grid))) return __mistrimulti_ranch_no("not_here");
    var proto = ITEM_PROTOTYPES[d.it];
    if (t == "f") {
        if (!__mistrimulti_ranch_int(d[$ "x"], 0, grid.dims.x - 1) || !__mistrimulti_ranch_int(d[$ "y"], 0, grid.dims.y - 1)) return __mistrimulti_ranch_no("bad_request");
        if (!__mistrimulti_ranch_int(d[$ "o"], 0, ObjectId.LEN - 1) || !__mistrimulti_ranch_int(d[$ "r"], -64, 64) || !__mistrimulti_ranch_text(d[$ "inf"], 48)) return __mistrimulti_ranch_no("bad_request");
        if (proto.use != ItemUse.PlaceObject || proto.object != d.o || object_id_to_object_category(d.o) != ObjectCategory.Furniture) return __mistrimulti_ranch_no("refused");
        if (!__mistrimulti_ranch_placeable(d.o, grid.location_id)) return __mistrimulti_ranch_no("refused");
        if (__mistrimulti_ranch_real_scene(grid)) return __mistrimulti_ranch_no("scene");
        var photo = undefined;
        if (d[$ "pk"] != undefined) {
            photo = __mistrimulti_photo_offered(rc, d, from);
            if (photo == undefined) return __mistrimulti_ranch_no("photo");
        }
        rc.applying++;
        var node = grid.write_node(d.x, d.y, d.o, d.r);
        rc.applying--;
        if (node == undefined) return __mistrimulti_ranch_no("blocked");
        node.infusion = d.inf == "" ? undefined : d.inf;
        var rec = { k: "f", l: d.l, x: d.x, y: d.y, o: node.object_id, r: d.r, inf: d.inf };
        if (photo != undefined) {
            __mistrimulti_photo_keep(rc, node, photo);
            rec.dk = d.pk;
        }
        __mistrimulti_ranch_ledger_add(rc, grid, rec, node);
        var at = __mistrimulti_furn_where({ tx: node.top_left_x, ty: node.top_left_y }, node);
        return { ok: true, rec: rec, pay: __mistrimulti_ranch_pay_item(d.it), at: at };
    }
    if (t == "b") {
        if (!is_real(d.l) || d.l != LocationId.Farm || proto.use != ItemUse.Blueprint || !__mistrimulti_ranch_int(d[$ "bp"], 0, Blueprint.LEN - 1) || proto.blueprint.blueprint != d.bp) return __mistrimulti_ranch_no("refused");
        if (!__mistrimulti_ranch_int(d[$ "x"], 0, grid.dims.x - 1) || !__mistrimulti_ranch_int(d[$ "y"], 0, grid.dims.y - 1)) return __mistrimulti_ranch_no("bad_request");
        if (__mistrimulti_ranch_real_scene(grid)) return __mistrimulti_ranch_no("scene");
        rc.applying++;
        var placed = write_blueprint_to_location(grid, (d.x div 2) * 2, (d.y div 2) * 2, d.bp, item_id_to_string(d.it));
        rc.applying--;
        if (!placed) return __mistrimulti_ranch_no("blocked");
        var site = __mistrimulti_ranch_find_site(grid, (d.x div 2) * 2, (d.y div 2) * 2, d.bp);
        var brec = { k: "b", l: d.l, x: (d.x div 2) * 2, y: (d.y div 2) * 2, bp: d.bp, it: d.it };
        if (site != undefined) __mistrimulti_ranch_ledger_add(rc, grid, brec, site);
        return { ok: true, rec: brec, pay: __mistrimulti_ranch_pay_item(d.it) };
    }
    if ((t == "fl" || t == "wp") && is_real(d.l)) return __mistrimulti_ranch_do_decor(rc, d, t, proto);
    return __mistrimulti_ranch_no("bad_request");
}

function __mistrimulti_ranch_placeable(object_id, loc) {
    var proto = NODE_PROTOTYPES[object_id];
    if (array_contains(proto.placeable_locations, loc)) return true;
    return proto.house_stairs != undefined && array_contains(NODE_PROTOTYPES[proto.house_stairs.paired_object].placeable_locations, loc);
}

// Furniture

function mistrimulti_build_mode() {
    return mistrimulti_world_options()[$ "build"] == "host" ? "host" : "all";
}

function mistrimulti_build_allowed(slot) {
    return slot == 0 || mistrimulti_build_mode() != "host";
}

function mistrimulti_build_status_text() {
    var r = __mistrimulti_runtime();
    if (!r.enabled || (r.mode != "host" && r.mode != "join")) return "";
    return mistrimulti_build_mode() == "host" ? "Building: host only" : "Building: everyone";
}

function mistrimulti_build_hotkey() {
    var r = __mistrimulti_runtime();
    if (!r.enabled || r.mode != "host") {
        if (r.enabled && r.mode == "join") __mistrimulti_ranch_say("Only the host can change who may build.");
        return;
    }
    var next = mistrimulti_build_mode() == "host" ? "all" : "host";
    if (!mistrimulti_world_options_set("build", next)) return;
    __mistrimulti_ranch_say(next == "host" ? "Furniture and buildings: only you, the host, may place, move and pick them up now."
        : "Furniture and buildings: everyone may place, move and pick them up now.");
}

function __mistrimulti_ranch_build_watch(rc) {
    var mode = mistrimulti_build_mode();
    if (rc[$ "build_seen"] != undefined && rc.build_seen != mode) {
        __mistrimulti_ranch_say(mode == "host" ? "The host now keeps furniture and buildings to themselves."
            : "The host now lets everyone place, move and pick up furniture and buildings.");
    }
    rc.build_seen = mode;
}

function __mistrimulti_furn_is_rug(node) {
    var proto = is_struct(node) ? node[$ "prototype"] : undefined;
    return is_struct(proto) && proto[$ "rug"] == true;
}

function __mistrimulti_furn_empty_chests(node) {
    var ct = __mistrimulti_runtime()[$ "ct"];
    if (is_struct(ct)) ct.count = -1;
    var all = [{ node: node }];
    if (is_struct(node[$ "child_grid"])) __mistrimulti_furn_collect(node.child_grid, 1, all);
    for (var k = 0; k < array_length(all); k++) {
        var n = all[k].node;
        __mistrimulti_furn_close_menu(n);
        if (n[$ "inventory"] == undefined) continue;
        if (is_struct(ct)) mistrimulti_ct_unsent_back(n);
        for (var i = 0; i < n.inventory.size(); i++) n.inventory.slot(i).drain();
    }
}

// Close an open storage menu of a piece that is about to go, or what is put in is lost
function __mistrimulti_furn_close_menu(node) {
    if (node[$ "inventory"] == undefined) return;
    try {
        var menu = ANCHOR.get_menu(Menu.Storage);
        if (menu == undefined || menu[$ "left"] != node.inventory) return;
        menu.close();
        __mistrimulti_ranch_say("Another player removed that.");
    } catch (e) {
        __mistrimulti_ranch_warn("A storage menu could not be closed: " + string(e));
    }
}

function __mistrimulti_furn_farm_owned(node) {
    return node.prototype[$ "fence"] == true || node.prototype[$ "sprinkler"] != undefined;
}

function __mistrimulti_furn_nodes_at(grid, x, y) {
    var out = [];
    var ni = grid.try_node_index_for_cell(x, y);
    if (ni == undefined) return out;
    if (grid.node_rug_id[ni] != undefined && is_struct(grid.node_rug_parent[ni])) array_push(out, { node: grid.node_rug_parent[ni], grid: grid });
    var g = grid;
    var cx = x;
    var cy = y;
    for (var depth = 0; depth < 4; depth++) {
        var i = g.try_node_index_for_cell(cx, cy);
        if (i == undefined || g.node_object_id[i] == undefined) break;
        var node = g.node_parent[i];
        if (!is_struct(node) || object_id_to_object_category(node.object_id) != ObjectCategory.Furniture) break;
        array_push(out, { node: node, grid: g });
        if (!is_struct(node[$ "child_grid"])) break;
        cx -= node.top_left_x;
        cy -= node.top_left_y;
        g = node.child_grid;
    }
    return out;
}

function __mistrimulti_furn_where(rec, node) {
    var path = [];
    var g = node[$ "parent_grid"];
    for (var i = 0; i < 4 && is_struct(g) && is_struct(g[$ "parent_node"]); i++) {
        var pn = g.parent_node;
        array_insert(path, 0, [pn.top_left_x, pn.top_left_y]);
        g = pn[$ "parent_grid"];
    }
    if (array_length(path) > 0) rec.p = path;
    if (__mistrimulti_furn_is_rug(node)) rec.rg = 1;
    return rec;
}

function __mistrimulti_furn_grid(grid, p) {
    if (p == undefined) return grid;
    if (!is_array(p) || array_length(p) > 4) return undefined;
    var g = grid;
    for (var i = 0; i < array_length(p); i++) {
        var c = p[i];
        if (!is_array(c) || array_length(c) != 2 || !__mistrimulti_ranch_int(c[0], 0, g.dims.x - 1) || !__mistrimulti_ranch_int(c[1], 0, g.dims.y - 1)) return undefined;
        var ni = g.try_node_index_for_cell(c[0], c[1]);
        if (ni == undefined || g.node_object_id[ni] == undefined) return undefined;
        var node = g.node_parent[ni];
        if (!is_struct(node) || node.top_left_x != c[0] || node.top_left_y != c[1] || !is_struct(node[$ "child_grid"])) return undefined;
        g = node.child_grid;
    }
    return g;
}

function __mistrimulti_furn_pick_target(grid, x, y) {
    for (var xx = 0; xx < 2; xx++) {
        for (var yy = 0; yy < 2; yy++) {
            var ni = grid.try_node_index_for_cell(x + xx, y + yy);
            if (ni == undefined) continue;
            if (grid.node_object_id[ni] != undefined) {
                var node = grid.node_parent[ni];
                return { furn: is_struct(node) && object_id_to_object_category(grid.node_object_id[ni]) == ObjectCategory.Furniture,
                    rug: false, node: node, grid: grid, ni: ni };
            }
            if (grid.node_rug_id[ni] != undefined) return { furn: is_struct(grid.node_rug_parent[ni]), rug: true, node: grid.node_rug_parent[ni], grid: grid, ni: ni };
        }
    }
    return undefined;
}

function __mistrimulti_furn_placed_at(grid, d) {
    var g = __mistrimulti_furn_grid(grid, d[$ "p"]);
    if (g == undefined || !__mistrimulti_ranch_int(d.tx, 0, g.dims.x - 1) || !__mistrimulti_ranch_int(d.ty, 0, g.dims.y - 1)) return undefined;
    var ni = g.try_node_index_for_cell(d.tx, d.ty);
    if (ni == undefined) return undefined;
    var node = undefined;
    if (d.rg == 1 && g.node_rug_id[ni] != undefined) node = g.node_rug_parent[ni];
    else if (d.rg != 1 && g.node_object_id[ni] != undefined) node = g.node_parent[ni];
    if (!is_struct(node) || object_id_to_object_category(node.object_id) != ObjectCategory.Furniture) return undefined;
    return { furn: true, rug: d.rg == 1, node: node, grid: g, ni: ni };
}

function __mistrimulti_furn_collect(g, depth, out) {
    if (depth > 4) return;
    for (var xx = 0; xx < g.dims.x; xx++) {
        for (var yy = 0; yy < g.dims.y; yy++) {
            var ni = g.node_index_for_cell(xx, yy);
            if (g.node_object_id[ni] == undefined) continue;
            var node = g.node_parent[ni];
            var seen = false;
            for (var k = 0; k < array_length(out) && !seen; k++) seen = out[k].node == node;
            if (seen) continue;
            if (is_struct(node[$ "child_grid"])) __mistrimulti_furn_collect(node.child_grid, depth + 1, out);
            array_push(out, { node: node, grid: g, d: depth });
        }
    }
}

function __mistrimulti_furn_layer(t) {
    var all = [];
    if (!t.rug && is_struct(t.node[$ "child_grid"])) __mistrimulti_furn_collect(t.node.child_grid, 1, all);
    var cannot = t.node[$ "destructable"] == false;
    for (var k = 0; k < array_length(all) && cannot; k++) if (all[k].node.prototype[$ "destructable"] == true) cannot = false;
    if (cannot) return undefined;
    array_push(all, { node: t.node, grid: t.grid, d: 0 });
    var top = 0;
    for (var i = 0; i < array_length(all); i++) top = max(top, all[i].d);
    var out = [];
    for (var j = 0; j < array_length(all); j++) if (all[j].d == top) array_push(out, all[j]);
    return out;
}

function __mistrimulti_furn_talks(node) {
    var proto = node[$ "prototype"];
    return node.object_id == ObjectId.BigBell || node.object_id == ObjectId.CaldarusDragonswornStatue || (is_struct(proto) && proto[$ "restoration"] != undefined);
}

// The game still draws on these pieces when their text or choice ends: give it something to draw on
function __mistrimulti_furn_talk_gone(node) {
    if (!is_struct(node) || __mistrimulti_ranch()[$ "talk"] != node) return;
    node.renderer = node.object_id == ObjectId.BigBell ? { sprite_index: 0, image_index: 0 } : instance_find(obj_ari, 0);
}

function __mistrimulti_furn_blocked(node) {
    var proto = node.prototype;
    if (proto[$ "animal_toy"] != undefined && animals_using_toy(node) > 0) return "refused";
    if (node.object_id == ObjectId.TesseraeTree || node.object_id == ObjectId.BabyCradle) return "refused";
    if (proto[$ "interaction_chest"] != undefined || proto[$ "factory"] != undefined) {
        var inv = node[$ "inventory"];
        if (inv != undefined && inv.total_items() > 0) return "not_empty";
    }
    var supply = node[$ "essence_supply"];
    if (is_real(supply) && supply > 0) return "not_empty";
    return "";
}

function __mistrimulti_furn_item(node) {
    var proto = find_item_prototype(node.object_id);
    if (proto == undefined && node.prototype[$ "house_stairs"] != undefined) proto = find_item_prototype(node.prototype.house_stairs.paired_object);
    if (proto == undefined) return undefined;
    return { i: proto.item_id, inf: is_string(node[$ "infusion"]) ? node.infusion : "" };
}

function __mistrimulti_ranch_forget_node(rc, node) {
    for (var i = array_length(rc.led) - 1; i >= 0; i--) if (rc.led[i].node == node) array_delete(rc.led, i, 1);
    for (var k = array_length(rc.picks) - 1; k >= 0; k--) if (rc.picks[k].node == node) array_delete(rc.picks, k, 1);
}

function __mistrimulti_ranch_guest_pick(r, value, ctx) {
    var rc = __mistrimulti_ranch();
    if (rc.applying > 0) return undefined;
    try {
        if (ctx.item.prototype.tool_type != ToolType.PickAxe) return undefined;
        var place = mistrimulti_grid_ref(GRID);
        if (place == undefined) return undefined;
        if (r.ticks - (rc[$ "pswing_at"] ?? -100) > 3) rc.pswing = {};
        rc.pswing_at = r.ticks;
        var released = quality_to_range_pattern(ctx.item.prototype.quality) == RangePattern.One || !INPUT.check(InputId.UseToolCharged);
        var keep = List();
        var taken = false;
        for (var i = 0; i < value.count(); i++) {
            var cell = value.get(i);
            var t = __mistrimulti_furn_pick_target(GRID, cell.x, cell.y);
            if (t == undefined || !t.furn || __mistrimulti_furn_farm_owned(t.node) || !can_pick_node(GRID, t.ni, ctx.item.prototype.quality)) {
                keep.push(cell);
                continue;
            }
            taken = true;
            if (!released || i >= 64) continue;
            var key = "pick:" + string(place) + ":" + (t.rug ? "r" : "") + string(t.node.top_left_x) + ":" + string(t.node.top_left_y);
            if (struct_exists(rc.pswing, key)) continue;
            rc.pswing[$ key] = true;
            var why = "";
            if (!rc.synced) why = "Waiting for the host.";
            else if (!mistrimulti_build_allowed(r.id)) why = __mistrimulti_ranch_why("host_only");
            else if (!struct_exists(rc.inflight, key)) {
                var data = { a: "pick", l: place, x: cell.x, y: cell.y, o: t.node.object_id, tx: t.node.top_left_x, ty: t.node.top_left_y, rg: t.rug ? 1 : 0 };
                if (t.node.prototype[$ "is_date_photo"] == true) data.dk = __mistrimulti_photo_of_node(rc, t.node);
                if (__mistrimulti_ranch_ask(rc, key, data, {}) == undefined) why = "The host is busy. Try again in a moment.";
            }
            if (why != "" && !struct_exists(rc.pswing, "say")) {
                rc.pswing[$ "say"] = true;
                __mistrimulti_ranch_say(why);
            }
        }
        return taken ? keep : undefined;
    } catch (e) {
        __mistrimulti_ranch_warn("A pickaxe swing could not be shared: " + string(e));
        return undefined;
    }
}

function __mistrimulti_ranch_do_pick(rc, d, from, rid) {
    var grid = mistrimulti_grid_by_ref(d[$ "l"]);
    if (grid == undefined) return __mistrimulti_ranch_no("bad_request");
    if (!__mistrimulti_ranch_int(d[$ "x"], 0, grid.dims.x - 1) || !__mistrimulti_ranch_int(d[$ "y"], 0, grid.dims.y - 1)
        || !__mistrimulti_ranch_int(d[$ "tx"], 0, grid.dims.x - 1) || !__mistrimulti_ranch_int(d[$ "ty"], 0, grid.dims.y - 1)
        || !__mistrimulti_ranch_int(d[$ "o"], 0, ObjectId.LEN - 1) || !__mistrimulti_ranch_int(d[$ "rg"], 0, 1)) return __mistrimulti_ranch_no("bad_request");
    if (!__mistrimulti_ranch_here(from, mistrimulti_room_of_grid(grid))) return __mistrimulti_ranch_no("not_here");
    var take_back = d[$ "nb"] == 1;
    var t = take_back ? __mistrimulti_furn_placed_at(grid, d) : __mistrimulti_furn_pick_target(grid, d.x, d.y);
    if (t == undefined || !t.furn || t.rug != (d.rg == 1) || t.node.object_id != d.o || t.node.top_left_x != d.tx || t.node.top_left_y != d.ty) {
        return __mistrimulti_ranch_no("gone");
    }
    if ((!take_back && __mistrimulti_furn_farm_owned(t.node)) || !array_contains(t.node.prototype.placeable_locations, grid.location_id)) return __mistrimulti_ranch_no("refused");
    var layer = undefined;
    if (take_back) {
        if (t.node[$ "destructable"] == false) return __mistrimulti_ranch_no("refused");
        var on = [];
        if (!t.rug && is_struct(t.node[$ "child_grid"])) __mistrimulti_furn_collect(t.node.child_grid, 1, on);
        if (array_length(on) > 0) return __mistrimulti_ranch_no("not_empty");
        layer = [{ node: t.node, grid: t.grid, d: 0 }];
    } else {
        layer = __mistrimulti_furn_layer(t);
    }
    if (layer == undefined) return __mistrimulti_ranch_no("refused");
    if (array_length(layer) > MISTRIMULTI_RANCH_PICK_MAX) array_delete(layer, MISTRIMULTI_RANCH_PICK_MAX, array_length(layer) - MISTRIMULTI_RANCH_PICK_MAX);
    for (var i = 0; i < array_length(layer); i++) {
        var why = __mistrimulti_furn_blocked(layer[i].node);
        if (why != "") return __mistrimulti_ranch_no(why);
        layer[i].dk = "";
        if (layer[i].node.prototype[$ "is_date_photo"] != true) continue;
        layer[i].dk = __mistrimulti_photo_of_node(rc, layer[i].node);
        if (layer[i].dk == "" && __mistrimulti_photo_has(layer[i].node)) return __mistrimulti_ranch_no("refused");
        if (layer[i].node == t.node && (!is_string(d[$ "dk"]) || d.dk != layer[i].dk)) return __mistrimulti_ranch_no("gone");
    }
    var dels = [];
    var items = [];
    rc.applying++;
    try {
        for (var j = 0; j < array_length(layer); j++) {
            var node = layer[j].node;
            var g = layer[j].grid;
            var rem = { k: "f", l: d.l, x: node.top_left_x, y: node.top_left_y, o: node.object_id, bp: -1, tx: node.top_left_x, ty: node.top_left_y };
            __mistrimulti_furn_where(rem, node);
            for (var q = 0; q < array_length(rc.led); q++) {
                if (rc.led[q].node != node) continue;
                rem.x = rc.led[q].rec.x;
                rem.y = rc.led[q].rec.y;
            }
            var item = __mistrimulti_furn_item(node);
            if (item != undefined && layer[j].dk != "") {
                item.dk = layer[j].dk;
                item.j = j;
                if (array_length(rc.handed) >= MISTRIMULTI_PHOTO_HANDED_MAX) array_delete(rc.handed, 0, 1);
                array_push(rc.handed, { r: rid, j: j, stream: __mistrimulti_ev_stream_of(from), index: node.date_photo, gv: item, rem: rem, back: false,
                    rec: __mistrimulti_photo_place_rec(rc, node, d.l, layer[j].dk), node: undefined, grid: undefined });
            }
            __mistrimulti_ranch_forget_node(rc, node);
            __mistrimulti_furn_close_menu(node);
            var ni = g.try_node_index_for_cell(node.top_left_x, node.top_left_y);
            if (__mistrimulti_furn_is_rug(node)) erase_rug_node(g, ni);
            else erase_object_node(g, ni);
            __mistrimulti_furn_talk_gone(node);
            array_push(dels, rem);
            if (!__mistrimulti_furn_farm_owned(node)) __mistrimulti_ranch_gone_add(rc, rem);
            if (item != undefined) array_push(items, item);
        }
    } catch (e) {
        __mistrimulti_ranch_warn("A shared pick-up failed: " + string(e));
    }
    rc.applying--;
    if (array_length(dels) == 0) return __mistrimulti_ranch_no("error");
    return { ok: true, del: dels, gv: items };
}

function __mistrimulti_ranch_pick_answer(rc, p, result, ctx) {
    if (ctx.lost || ctx.expired || !is_struct(result)) {
        __mistrimulti_ranch_say("The host did not confirm that.");
        if (ctx.expired) array_push(rc.photo_acks, { a: "lost", r: ctx.id, j: -1 });
        mistrimulti_event_emit("ranch_resync", {}, 0);
        return true;
    }
    if (result[$ "ok"] != true) {
        var text = __mistrimulti_ranch_why(result[$ "why"]);
        if (text != "" && p.d[$ "nb"] != 1) __mistrimulti_ranch_say(text);
        return true;
    }
    if (p.d[$ "nb"] == 1) return true;
    var gv = result[$ "gv"];
    if (!is_array(gv)) return true;
    for (var i = 0; i < min(array_length(gv), MISTRIMULTI_RANCH_PICK_MAX); i++) {
        var e = gv[i];
        if (!is_struct(e) || !__mistrimulti_ranch_int(e[$ "i"], 0, ItemId.LEN - 1) || !__mistrimulti_ranch_text(e[$ "inf"], 48)) continue;
        if (e[$ "x"] == true) {
            __mistrimulti_ranch_say(__mistrimulti_ranch_why("gone"));
            continue;
        }
        if (e[$ "dk"] != undefined) {
            if (!__mistrimulti_photo_key_ok(e.dk)) continue;
            var g = { r: ctx.id, j: e[$ "j"], i: e.i, inf: e.inf, dk: e.dk, until: rc.n + MISTRIMULTI_PHOTO_WAIT, done: false };
            if (!__mistrimulti_photo_give(rc, g)) array_push(rc.photo_gives, g);
            continue;
        }
        var item = mistrimulti_ranch_make_item(e.i);
        if (e.inf != "") item.infusion = try_string_to_infusion(e.inf);
        ARI.give_item(item, 1);
    }
    mistrimulti_player_record_edited();
    return true;
}

// Date photos

function __mistrimulti_photo_int(v, lo, hi) {
    if (!is_real(v) && !is_int64(v)) return undefined;
    v = real(v);
    return __mistrimulti_ranch_int(v, lo, hi) ? v : undefined;
}

function __mistrimulti_photo_has(holder) {
    var index = holder[$ "date_photo"];
    return is_real(index) || is_int64(index);
}

function __mistrimulti_photo_is_frame(object_id) {
    return NODE_PROTOTYPES[object_id][$ "is_date_photo"] == true;
}

function __mistrimulti_photo_head(pd) {
    return string(int64(pd.n)) + "." + string(int64(pd.d)) + "." + string(int64(pd.ts)) + "." + string(string_byte_length(pd.ph)) + ".";
}

function __mistrimulti_photo_key(pd) {
    return __mistrimulti_photo_head(pd) + string(int64(__mistrimulti_ev_hash(MISTRIMULTI_EV_FNV_OFFSET, pd.ph)));
}

function __mistrimulti_photo_key_ok(key) {
    return is_string(key) && key != "" && string_length(key) <= 64;
}

function __mistrimulti_photo_clean(pd) {
    if (!is_struct(pd) || !is_string(pd[$ "ph"]) || pd.ph == "" || string_byte_length(pd.ph) > MISTRIMULTI_PHOTO_BYTES) return undefined;
    var n = __mistrimulti_photo_int(pd[$ "n"], 0, array_length(NPC_PROTOTYPES) - 1);
    var d = __mistrimulti_photo_int(pd[$ "d"], 0, array_length(DATES) - 1);
    var ts = __mistrimulti_photo_int(pd[$ "ts"], 0, 1000000000000);
    if (n == undefined || d == undefined || ts == undefined) return undefined;
    if (NPC_PROTOTYPES[n][$ "date_photo_offset"] == undefined) return undefined;
    return { n: n, d: d, ts: ts, ph: pd.ph };
}

function __mistrimulti_photo_read(text) {
    var pd = undefined;
    try { pd = json_parse(text); }
    catch (e) { return undefined; }
    return __mistrimulti_photo_clean(pd);
}

function __mistrimulti_photo_at(index) {
    index = __mistrimulti_photo_int(index, 0, array_length(DATE_PHOTOS) - 1);
    if (index == undefined) return undefined;
    var e = DATE_PHOTOS[index];
    if (!is_struct(e)) return undefined;
    return __mistrimulti_photo_clean({ n: e[$ "npc"], d: e[$ "date"], ts: e[$ "timestamp"], ph: e[$ "photo"] });
}

function __mistrimulti_photo_key_at(rc, index) {
    var pd = __mistrimulti_photo_at(index);
    if (pd == undefined) return "";
    var known = rc.photo_keys[$ string(real(index))];
    if (is_struct(known) && known.e == DATE_PHOTOS[real(index)]) return known.key;
    var key = __mistrimulti_photo_key(pd);
    rc.photo_keys[$ string(real(index))] = { e: DATE_PHOTOS[real(index)], key: key };
    return key;
}

function __mistrimulti_photo_find(rc, key) {
    for (var i = array_length(DATE_PHOTOS) - 1; i >= 0; i--) {
        var pd = __mistrimulti_photo_at(i);
        if (pd == undefined) continue;
        var head = __mistrimulti_photo_head(pd);
        if (string_copy(key, 1, string_length(head)) == head && __mistrimulti_photo_key_at(rc, i) == key) return i;
    }
    return -1;
}

function __mistrimulti_photo_add(pd) {
    array_push(DATE_PHOTOS, { photo: pd.ph, photo_decompressed: undefined, npc: pd.n, timestamp: pd.ts, date: pd.d });
    return array_length(DATE_PHOTOS) - 1;
}

function __mistrimulti_photo_opens(pd) {
    try {
        var size = fiddle_get("misc/date_photo_size");
        var spr = animation_decompress(pd.ph, size[0], size[1]);
        if (spr == undefined) return false;
        animation_remove(spr);
        return true;
    } catch (e) {
        __mistrimulti_ranch_warn("A date photo from a guest could not be opened; it is refused.");
        return false;
    }
}

// Date photos

function __mistrimulti_photo_place(rc, data, item) {
    if (rc.busy != "") {
        __mistrimulti_ranch_say("Still waiting for the host.");
        return;
    }
    var pd = __mistrimulti_photo_at(item.date_photo);
    if (pd == undefined) {
        __mistrimulti_ranch_say("The picture of this photo is missing, so it cannot be hung up here.");
        return;
    }
    if (!mistrimulti_event_send_blob("ranch_photo", json_stringify(pd), 0)) {
        __mistrimulti_ranch_say("The host is busy. Try again in a moment.");
        return;
    }
    data.pk = __mistrimulti_photo_key_at(rc, item.date_photo);
    rc.photo_out = { data: data, item: item, until: rc.n + MISTRIMULTI_PHOTO_WAIT };
    rc.busy = "photo";
    rc.busy_until = rc.photo_out.until + 1;
}

function __mistrimulti_photo_out_tick(rc) {
    var o = rc.photo_out;
    if (o == undefined) return;
    var say = "";
    if (rc.n > o.until) say = "The host is busy. Try again in a moment.";
    else if (mistrimulti_event_blobs_pending() > 0) return;
    else if (ARI.inventory.slot_with_item(o.item) == undefined) say = "You no longer had everything for that.";
    else {
        var rid = __mistrimulti_ranch_ask(rc, "", o.data, { item: o.item });
        if (!is_string(rid)) return;
        rc.photo_out = undefined;
        rc.busy = rid;
        rc.busy_until = rc.n + MISTRIMULTI_RANCH_WAIT_TICKS;
        return;
    }
    rc.photo_out = undefined;
    rc.busy = "";
    __mistrimulti_ranch_say(say);
}

function __mistrimulti_photo_offered(rc, d, from) {
    var offer = rc.photo_offer[from];
    rc.photo_offer[from] = undefined;
    if (!__mistrimulti_photo_key_ok(d.pk) || !__mistrimulti_photo_is_frame(d.o) || offer == undefined) return undefined;
    if (DATES[offer.d][$ "photo_item"] != d.it || __mistrimulti_photo_key(offer) != d.pk) return undefined;
    var index = __mistrimulti_photo_find(rc, d.pk);
    if (index >= 0) return DATE_PHOTOS[index].photo == offer.ph ? { index: index, pd: offer } : undefined;
    if (rc.photo_bytes + string_byte_length(offer.ph) > MISTRIMULTI_PHOTO_SESSION_BYTES || !__mistrimulti_photo_opens(offer)) return undefined;
    return { index: -1, pd: offer };
}

function __mistrimulti_photo_keep(rc, node, photo) {
    if (photo.index < 0) {
        photo.index = __mistrimulti_photo_add(photo.pd);
        rc.photo_bytes += string_byte_length(photo.pd.ph);
    }
    node.date_photo = photo.index;
}

// Date photos

function __mistrimulti_photo_attach(rc, node, grid, key) {
    if (key == undefined || !__mistrimulti_photo_is_frame(node.object_id)) return;
    for (var i = array_length(rc.photo_wants) - 1; i >= 0; i--) if (rc.photo_wants[i].node == node) array_delete(rc.photo_wants, i, 1);
    var index = __mistrimulti_photo_find(rc, key);
    if (index >= 0) node.date_photo = index;
    else array_push(rc.photo_wants, { key: key, node: node, grid: grid });
}

function __mistrimulti_photo_of_node(rc, node) {
    for (var i = 0; i < array_length(rc.photo_wants); i++) if (rc.photo_wants[i].node == node) return rc.photo_wants[i].key;
    return __mistrimulti_photo_has(node) ? __mistrimulti_photo_key_at(rc, node.date_photo) : "";
}

function __mistrimulti_photo_want(rc, key) {
    var asked = rc.photo_asked[$ key];
    if (asked != undefined && rc.n - asked < MISTRIMULTI_RANCH_WAIT_TICKS) return;
    if (mistrimulti_event_emit("ranch_photo", { a: "want", key: key }, 0)) rc.photo_asked[$ key] = rc.n;
}

function __mistrimulti_photo_wants_tick(rc) {
    while (array_length(rc.photo_acks) > 0) {
        if (!mistrimulti_event_emit("ranch_photo", rc.photo_acks[0], 0)) return;
        array_delete(rc.photo_acks, 0, 1);
    }
    for (var i = array_length(rc.photo_wants) - 1; i >= 0; i--) {
        var w = rc.photo_wants[i];
        var index = __mistrimulti_ranch_node_alive(w) ? __mistrimulti_photo_find(rc, w.key) : -2;
        if (index >= 0) w.node.date_photo = index;
        if (index == -1) __mistrimulti_photo_want(rc, w.key);
        else array_delete(rc.photo_wants, i, 1);
    }
    for (var j = array_length(rc.photo_gives) - 1; j >= 0; j--) {
        var g = rc.photo_gives[j];
        if (!__mistrimulti_photo_give(rc, g) && rc.n <= g.until) {
            __mistrimulti_photo_want(rc, g.dk);
            continue;
        }
        if (rc.n > g.until && !g.done) {
            array_push(rc.photo_acks, { a: "lost", r: g.r, j: g.j });
            __mistrimulti_ranch_say("The picture did not arrive; the photo is hung up again.");
        }
        array_delete(rc.photo_gives, j, 1);
    }
}

function __mistrimulti_photo_give(rc, g) {
    var index = __mistrimulti_photo_find(rc, g.dk);
    if (index < 0) return false;
    var item = mistrimulti_ranch_make_item(g.i);
    if (g.inf != "") item.infusion = try_string_to_infusion(g.inf);
    item.date_photo = index;
    g.done = true;
    ARI.give_item(item, 1);
    array_push(rc.photo_acks, { a: "got", r: g.r, j: g.j });
    return true;
}

function mistrimulti_photo_blob(from, text, meta) {
    var rc = __mistrimulti_ranch();
    if (__mistrimulti_ranch_on("host")) {
        rc.photo_offer[from] = __mistrimulti_photo_read(text);
        return true;
    }
    if (from != 0 || !__mistrimulti_ranch_on("join")) return true;
    var pd = __mistrimulti_photo_read(text);
    if (pd == undefined) return true;
    var key = __mistrimulti_photo_key(pd);
    if (rc.photo_asked[$ key] == undefined) return true;
    struct_remove(rc.photo_asked, key);
    if (__mistrimulti_photo_find(rc, key) < 0) __mistrimulti_photo_add(pd);
    return true;
}

function mistrimulti_photo_event(from, data, ctx) {
    if (!__mistrimulti_ranch_on("host") || !is_struct(data)) return true;
    var rc = __mistrimulti_ranch();
    var a = data[$ "a"];
    if (a == "want") {
        if (!__mistrimulti_photo_key_ok(data[$ "key"]) || array_length(rc.photo_queue) >= 256) return true;
        for (var i = 0; i < array_length(rc.photo_queue); i++) if (rc.photo_queue[i].t == from && rc.photo_queue[i].key == data.key) return true;
        array_push(rc.photo_queue, { t: from, key: data.key });
    } else if (a == "got" || a == "lost") {
        if (!is_string(data[$ "r"]) || !__mistrimulti_ranch_int(data[$ "j"], -1, 64)) return true;
        for (var k = array_length(rc.handed) - 1; k >= 0; k--) {
            var h = rc.handed[k];
            if (h.r != data.r || (data.j != -1 && h.j != data.j) || h.stream != __mistrimulti_ev_stream_of(from)) continue;
            if (a == "lost") {
                __mistrimulti_photo_rehang(rc, h);
                continue;
            }
            array_delete(rc.handed, k, 1);
            if (h.node != undefined) __mistrimulti_photo_unhang(rc, h);
        }
    }
    return true;
}

function __mistrimulti_photo_queue_tick(rc) {
    if (array_length(rc.photo_queue) == 0 || mistrimulti_event_blobs_pending() > 0) return;
    var q = rc.photo_queue[0];
    array_delete(rc.photo_queue, 0, 1);
    var index = __mistrimulti_photo_find(rc, q.key);
    if (index >= 0) mistrimulti_event_send_blob("ranch_photo", json_stringify(__mistrimulti_photo_at(index)), q.t);
}

// Date photos

function __mistrimulti_photo_place_rec(rc, node, room, key) {
    for (var i = 0; i < array_length(rc.led); i++) if (rc.led[i].node == node) return rc.led[i].rec;
    var where = __mistrimulti_furn_where({}, node);
    var x = node.top_left_x;
    var y = node.top_left_y;
    var path = where[$ "p"] ?? [];
    for (var p = 0; p < array_length(path); p++) {
        x += path[p][0];
        y += path[p][1];
    }
    var turn = 0;
    var cs = node.prototype[$ "cardinals"];
    if (is_array(cs)) for (var c = 0; c < array_length(cs); c++) if (cs[c] == node[$ "cardinal_index"]) turn = c;
    return { k: "f", l: room, x: x, y: y, o: node.object_id, r: turn, inf: is_string(node[$ "infusion"]) ? node.infusion : "", dk: key };
}

function __mistrimulti_photo_rehang(rc, h) {
    if (h.node != undefined || h.back) return;
    h.back = true;
    h.gv.x = true;
    h.rem.no = 1;
    var grid = mistrimulti_grid_by_ref(h.rec.l);
    var node = undefined;
    rc.applying++;
    try { if (grid != undefined) node = grid.write_node(h.rec.x, h.rec.y, h.rec.o, h.rec.r); }
    catch (e) { __mistrimulti_ranch_warn("A date photo could not be hung up again: " + string(e)); }
    rc.applying--;
    if (node == undefined) {
        var item = mistrimulti_ranch_make_item(h.gv.i);
        if (h.gv.inf != "") item.infusion = try_string_to_infusion(h.gv.inf);
        item.date_photo = h.index;
        ARI.give_item(item, 1);
        __mistrimulti_ranch_say("A date photo another player took down did not reach them; it is in your bag.");
        return;
    }
    node.infusion = h.rec.inf == "" ? undefined : h.rec.inf;
    node.date_photo = h.index;
    h.node = node;
    __mistrimulti_ranch_ledger_add(rc, grid, h.rec, node);
    h.grid = rc.led[array_length(rc.led) - 1].grid;
    __mistrimulti_ranch_send("ranch_struct", { add: [h.rec] }, -1);
}

function __mistrimulti_photo_unhang(rc, h) {
    if (!__mistrimulti_ranch_node_alive(h)) return;
    var rem = { k: "f", l: h.rec.l, x: h.node.top_left_x, y: h.node.top_left_y, o: h.node.object_id, bp: -1,
        tx: h.node.top_left_x, ty: h.node.top_left_y };
    __mistrimulti_furn_where(rem, h.node);
    __mistrimulti_ranch_forget_node(rc, h.node);
    rc.applying++;
    try { erase_object_node(h.grid, h.grid.try_node_index_for_cell(h.node.top_left_x, h.node.top_left_y)); }
    catch (e) { __mistrimulti_ranch_warn("A date photo could not be taken down: " + string(e)); }
    rc.applying--;
    __mistrimulti_ranch_gone_add(rc, rem);
    __mistrimulti_ranch_send("ranch_struct", { del: [rem] }, -1);
}

function __mistrimulti_photo_return(rc, stream) {
    for (var i = 0; i < array_length(rc.handed); i++) {
        if (stream == undefined || rc.handed[i].stream == stream) __mistrimulti_photo_rehang(rc, rc.handed[i]);
    }
}

// The house

function __mistrimulti_ranch_item_with(field, name) {
    for (var i = 0; i < array_length(ITEM_PROTOTYPES); i++) {
        if (ITEM_PROTOTYPES[i][$ field] == name) return ITEM_PROTOTYPES[i];
    }
    return undefined;
}

function __mistrimulti_ranch_set_decor(loc, floor_not_wall, name, infusion = undefined) {
    var key = location_id_to_string(loc);
    if (!is_home_location(loc) || !__mistrimulti_ranch_text(name, 48)) return;
    if (floor_not_wall) {
        if (DECOR.floorings[$ key].flooring == name) return;
        if (loc == CURRENT_LOCATION_ID) DECOR.apply_flooring(name, false, infusion);
        else DECOR.floorings[$ key] = { flooring: name, infusion: infusion };
    } else {
        if (DECOR.wallpapers[$ key].wallpaper == name) return;
        var item = __mistrimulti_ranch_item_with("wallpaper", name);
        var mold = item == undefined ? DECOR.wallpapers[$ key].door_mold_sprite : item.door_mold;
        if (loc == CURRENT_LOCATION_ID) DECOR.apply_wallpaper(name, mold, false, infusion);
        else DECOR.wallpapers[$ key] = { infusion: infusion, wallpaper: name, door_mold_sprite: mold };
    }
}

function __mistrimulti_ranch_do_decor(rc, d, t, proto) {
    var floor_not_wall = t == "fl";
    var name = floor_not_wall ? proto.flooring : proto.wallpaper;
    var inf = d[$ "inf"] ?? "";
    if (!__mistrimulti_ranch_text(inf, 48)) return __mistrimulti_ranch_no("bad_request");
    if (name == undefined || !is_home_location(d.l)) return __mistrimulti_ranch_no("refused");
    var key = location_id_to_string(d.l);
    var was = floor_not_wall ? DECOR.floorings[$ key] : DECOR.wallpapers[$ key];
    var old = floor_not_wall ? was.flooring : was.wallpaper;
    if (old == name) return __mistrimulti_ranch_no("already");
    var old_inf = try_infusion_to_string(was.infusion) ?? "";
    rc.applying++;
    __mistrimulti_ranch_set_decor(d.l, floor_not_wall, name, inf == "" ? undefined : try_string_to_infusion(inf));
    rc.applying--;
    var res = { ok: true, rec: { k: t, l: d.l, nm: name }, pay: __mistrimulti_ranch_pay_item(d.it) };
    var back = __mistrimulti_ranch_item_with(floor_not_wall ? "flooring" : "wallpaper", old);
    if (back != undefined) {
        res.ret = back.item_id;
        res.ri = old_inf;
    }
    rc.wsent = "";
    return res;
}

// Machines

function __mistrimulti_ranch_do_factory(rc, d, from) {
    var grid = mistrimulti_grid_by_ref(d[$ "l"]);
    if (grid == undefined || !__mistrimulti_ranch_int(d[$ "it"], 0, ItemId.LEN - 1)) return __mistrimulti_ranch_no("bad_request");
    if (!__mistrimulti_ranch_here(from, mistrimulti_room_of_grid(grid))) return __mistrimulti_ranch_no("not_here");
    if (!__mistrimulti_ranch_int(d[$ "x"], 0, grid.dims.x - 1) || !__mistrimulti_ranch_int(d[$ "y"], 0, grid.dims.y - 1)) return __mistrimulti_ranch_no("bad_request");
    var ni = grid.try_node_index_for_cell(d.x, d.y);
    if (ni == undefined || grid.node_object_id[ni] == undefined) return __mistrimulti_ranch_no("gone");
    var node = grid.node_parent[ni];
    if (node.prototype.factory == undefined) return __mistrimulti_ranch_no("gone");
    if (node.production_request == undefined || node.production_request != d.it) return __mistrimulti_ranch_no("already");
    var rewards = node.prototype.factory.rewards_map[node.production_tier];
    var items = [{ i: rewards[irandom(array_length(rewards) - 1)], n: 1 }];
    if (node.prototype.object_id == ObjectId.Apiary && chance_percent(15)) array_push(items, { i: ItemId.Honeycomb, n: 1 });
    node.production_request = undefined;
    node.day_count = 0;
    if (node.renderer != undefined && instance_exists(node.renderer)) node.renderer.sprite_index = node.prototype.factory.bounce_sprite;
    rc.wsent = "";
    return { ok: true, items: items, pay: __mistrimulti_ranch_pay_item(d.it) };
}

// The world record

function __mistrimulti_ranch_world_record() {
    var rec = { fx: FARM_EXPANDED == true, hu: __mistrimulti_ranch_house_size(__mistrimulti_ranch()), uf: DECOR.upper_floor == true, hv: DECOR.variant,
        dc: {}, fa: [], pet: { u: false } };
    for (var i = 0; i < LocationId.LEN; i++) {
        if (!is_home_location(i)) continue;
        var key = location_id_to_string(i);
        rec.dc[$ key] = [DECOR.floorings[$ key].flooring, DECOR.wallpapers[$ key].wallpaper];
    }
    for (var j = 0; j < min(FACTORIES.count(), MISTRIMULTI_RANCH_MACHINES_MAX); j++) {
        var f = FACTORIES.get(j);
        var place = mistrimulti_grid_ref(f.parent_grid);
        if (place == undefined) continue;
        array_push(rec.fa, { l: place, x: f.top_left_x, y: f.top_left_y, q: f.production_request ?? -1,
            t: f.production_tier ?? -1, d: f.day_count });
    }
    if (PET.unlocked()) {
        rec.pet = { u: true, n: PET.name, h: PET.heart_points, e: PET.has_eaten == true, p: PET.has_been_pat == true };
    }
    rec.dy = __mistrimulti_ranch_daycare_record();
    return rec;
}

function __mistrimulti_ranch_world_valid(rec) {
    if (!is_struct(rec) || typeof(rec[$ "fx"]) != "bool" || typeof(rec[$ "uf"]) != "bool") return false;
    if (!__mistrimulti_ranch_int(rec[$ "hu"], 0, HomeUpgrade.LEN - 1) || !__mistrimulti_ranch_int(rec[$ "hv"], 0, HomeVariant.LEN - 1)) return false;
    if (!is_struct(rec[$ "dc"]) || !is_array(rec[$ "fa"]) || array_length(rec.fa) > MISTRIMULTI_RANCH_MACHINES_MAX || !is_struct(rec[$ "pet"])) return false;
    var names = struct_get_names(rec.dc);
    if (array_length(names) > 16) return false;
    for (var i = 0; i < array_length(names); i++) {
        var pair = rec.dc[$ names[i]];
        if (!is_array(pair) || array_length(pair) != 2 || !__mistrimulti_ranch_text(pair[0], 48) || !__mistrimulti_ranch_text(pair[1], 48)) return false;
    }
    for (var j = 0; j < array_length(rec.fa); j++) {
        var f = rec.fa[j];
        if (!is_struct(f) || !__mistrimulti_ranch_place_ok(f[$ "l"]) || !__mistrimulti_ranch_int(f[$ "x"], 0, 4096) || !__mistrimulti_ranch_int(f[$ "y"], 0, 4096)) return false;
        if (!__mistrimulti_ranch_int(f[$ "q"], -1, ItemId.LEN - 1) || !__mistrimulti_ranch_int(f[$ "t"], -1, FactoryTier.LEN - 1) || !__mistrimulti_ranch_int(f[$ "d"], 0, 1000)) return false;
    }
    if (!__mistrimulti_ranch_daycare_valid(rec[$ "dy"])) return false;
    if (rec.pet[$ "u"] != true) return true;
    return __mistrimulti_ranch_text(rec.pet[$ "n"], MISTRIMULTI_RANCH_NAME_MAX) && is_real(rec.pet[$ "h"]) && rec.pet.h >= 0 && rec.pet.h <= 1000000
        && typeof(rec.pet[$ "e"]) == "bool" && typeof(rec.pet[$ "p"]) == "bool";
}

function __mistrimulti_ranch_apply_factories(fa) {
    for (var i = 0; i < array_length(fa); i++) {
        var f = fa[i];
        var grid = mistrimulti_grid_by_ref(f.l);
        if (grid == undefined) continue;
        var ni = grid.try_node_index_for_cell(f.x, f.y);
        if (ni == undefined || grid.node_object_id[ni] == undefined) continue;
        var node = grid.node_parent[ni];
        if (node.prototype.factory == undefined) continue;
        node.production_request = f.q >= 0 ? f.q : undefined;
        node.production_tier = f.t >= 0 ? f.t : undefined;
        node.day_count = f.d;
    }
}

function __mistrimulti_ranch_apply_world(rc, rec) {
    rc.world_defer = undefined;
    rc.applying++;
    try {
        var away = CURRENT_LOCATION_ID != LocationId.Farm && !is_home_location(CURRENT_LOCATION_ID);
        if (rec.fx && FARM_EXPANDED != true) {
            if (away) expand_farm();
            else rc.world_defer = rec;
        }
        if (rec.hu > DECOR.size_upgrade) {
            if (away) DECOR.apply_house_upgrade(GRIDS[LocationId.PlayerHome], rec.hu);
            else rc.world_defer = rec;
        }
        if (rec.uf && DECOR.upper_floor != true) DECOR.upper_floor = true;
        var own_hv = is_struct(rc.world_known) && (struct_exists(rc.inflight, "world:hv") || DECOR.variant != rc.world_known.hv);
        if (!own_hv && rec.hv != DECOR.variant) DECOR.variant = rec.hv;
        var names = struct_get_names(rec.dc);
        for (var i = 0; i < array_length(names); i++) {
            for (var loc = 0; loc < LocationId.LEN; loc++) {
                if (is_home_location(loc) && location_id_to_string(loc) == names[i]) {
                    __mistrimulti_ranch_set_decor(loc, true, rec.dc[$ names[i]][0]);
                    __mistrimulti_ranch_set_decor(loc, false, rec.dc[$ names[i]][1]);
                }
            }
        }
        __mistrimulti_ranch_apply_factories(rec.fa);
        if (rec.pet[$ "u"] == true && PET.unlocked()) {
            var typed = is_string(rc.pet_name) && (PET.name != rc.pet_name || __mistrimulti_ranch_asking(rc, "rename:-1"));
            if (!typed) PET.name = rec.pet.n;
            var own_pet = PET.has_been_pat == true && ((is_string(rc.pet_name) && !rc.pet_known) || __mistrimulti_ranch_asking(rc, "pet:-1"));
            rc.pet_name = rec.pet.n;
            PET.heart_points = rec.pet.h;
            PET.has_eaten = rec.pet.e;
            PET.has_been_pat = rec.pet.p || own_pet;
        }
        rc.pet_known = rec.pet[$ "u"] == true && rec.pet.p;
        rc.world_known = { fx: rec.fx, hu: rec.hu, uf: rec.uf, hv: own_hv ? rc.world_known.hv : rec.hv };
    } catch (e) {
        __mistrimulti_ranch_warn("The shared farm and house could not be updated: " + string(e));
    }
    rc.applying--;
}

function __mistrimulti_ranch_world_message(rc, rec) {
    if (!__mistrimulti_ranch_on("join")) return;
    __mistrimulti_ranch_session(rc);
    if (__mistrimulti_ranch_hold(rc, "world", rec)) return;
    if (!__mistrimulti_ranch_world_valid(rec)) {
        __mistrimulti_ranch_warn("A shared farm update was rejected.");
        return;
    }
    __mistrimulti_ranch_watch_world(rc);
    __mistrimulti_ranch_apply_world(rc, rec);
    __mistrimulti_ranch_apply_daycare(rc, rec.dy);
    if (rec[$ "fin"] == true && is_real(rec[$ "sid"]) && is_real(rec[$ "sn"])) {
        rc.fin = { sid: rec.sid, sn: rec.sn };
        __mistrimulti_ranch_check_sync(rc);
    }
}

function mistrimulti_ranch_world_event(from, data, ctx) {
    if (from == 0) __mistrimulti_ranch_world_message(__mistrimulti_ranch(), data);
    return true;
}

function mistrimulti_ranch_world_blob(from, text, meta) {
    if (from != 0) return true;
    var data = undefined;
    try { data = json_parse(text); }
    catch (e) { __mistrimulti_ranch_warn("A shared farm update could not be read."); }
    __mistrimulti_ranch_world_message(__mistrimulti_ranch(), data);
    return true;
}

function __mistrimulti_ranch_world_cost(field, value) {
    var cost = { g: 0, it: [] };
    var data = undefined;
    if (field == "fx") {
        cost.g = EXPANSION_COST.gold;
        for (var i = 0; i < EXPANSION_COST.items.count(); i++) array_push(cost.it, { i: EXPANSION_COST.items.get(i).item_id, n: EXPANSION_COST.items.get(i).count });
        return cost;
    }
    if (field == "hu") data = DECOR.sell_data[value];
    else if (field == "uf") data = DECOR.upper_floor_sell_data;
    if (field == "hv") {
        cost.g = fiddle_get("misc/home_variant_cost");
        return cost;
    }
    if (data == undefined) return cost;
    cost.g = data.gold_cost;
    for (var j = 0; j < data.requirements.count(); j++) array_push(cost.it, { i: data.requirements.get(j).item_id, n: data.requirements.get(j).quantity });
    return cost;
}

function __mistrimulti_ranch_watch_world(rc) {
    var known = rc.world_known;
    if (!rc.synced || !is_struct(known) || rc.world_defer != undefined) return;
    var now = { fx: FARM_EXPANDED == true, hu: DECOR.size_upgrade, uf: DECOR.upper_floor == true, hv: DECOR.variant };
    var fields = ["fx", "hu", "uf", "hv"];
    for (var i = 0; i < 4; i++) {
        var f = fields[i];
        if (now[$ f] == known[$ f] || struct_exists(rc.redo, "world:" + f)) continue;
        var give = __mistrimulti_ranch_world_cost(f, now[$ f]);
        __mistrimulti_ranch_ask(rc, "world:" + f, { a: "world", w: f, v: now[$ f] }, { give: give, w: f, v: now[$ f] });
    }
}

function __mistrimulti_ranch_house_size(rc) {
    return max(DECOR.size_upgrade, rc.hu_due);
}

function __mistrimulti_ranch_house_due(rc, now) {
    if (rc.hu_due <= DECOR.size_upgrade || (!now && is_home_location(CURRENT_LOCATION_ID))) return;
    DECOR.apply_house_upgrade(GRIDS[LocationId.PlayerHome], rc.hu_due);
}

function __mistrimulti_ranch_world_request(rc, d, from) {
    if (__mistrimulti_ranch_carpenter_open()) return __mistrimulti_ranch_no("not_in_world");
    var buyer = __mistrimulti_ev_stream_of(from) + ":" + string(d[$ "v"]);
    var res = __mistrimulti_ranch_do_world(rc, d);
    if (res.ok) rc.bought[$ d.w] = buyer;
    else if (res.why == "already" && is_string(d[$ "w"]) && rc.bought[$ d.w] == buyer) return { ok: true };
    return res;
}

function __mistrimulti_ranch_do_world(rc, d) {
    var w = d[$ "w"];
    if (w == "fx") {
        if (FARM_EXPANDED == true) return __mistrimulti_ranch_no("already");
        expand_farm();
        if (CURRENT_LOCATION_ID == LocationId.Farm) CAMERA.room_view_bound_width = room_width();
    } else if (w == "hu") {
        if (!__mistrimulti_ranch_int(d[$ "v"], 1, HomeUpgrade.LEN - 1) || d.v != __mistrimulti_ranch_house_size(rc) + 1) return __mistrimulti_ranch_no("already");
        rc.hu_due = d.v;
        __mistrimulti_ranch_house_due(rc, false);
    } else if (w == "uf") {
        if (DECOR.upper_floor == true || __mistrimulti_ranch_house_size(rc) != HomeUpgrade.LargeWestEast) return __mistrimulti_ranch_no("already");
        DECOR.upper_floor = true;
    } else if (w == "hv") {
        if (!__mistrimulti_ranch_int(d[$ "v"], 0, HomeVariant.LEN - 1) || d.v == DECOR.variant || DECOR.upper_floor != true) return __mistrimulti_ranch_no("already");
        DECOR.variant = d.v;
    } else {
        return __mistrimulti_ranch_no("bad_request");
    }
    rc.wsent = "";
    return { ok: true };
}

// The daycare

function __mistrimulti_ranch_dc_has(a) {
    return a != undefined && DAYCARE != undefined && DAYCARE.find_lazy(a) != undefined;
}

// The barn the host is choosing must keep its free place: the game stops when an animal goes into a full one
function __mistrimulti_ranch_picking_barn() {
    try { return ANCHOR.get_menu(Menu.FarmBuildingSelection) != undefined; }
    catch (e) { return false; }
}

function __mistrimulti_ranch_dc_menu_open() {
    try {
        var menus = ANCHOR.open_menus;
        for (var i = 0; i < menus.count(); i++) {
            var type = menus.get(i).type;
            if (type == Menu.Daycare || type == Menu.SellAnimals || type == Menu.Animal) return true;
        }
    } catch (e) {}
    return false;
}

// The carpenter's buttons read the size of the house when they are clicked: it must not grow behind an open menu
function __mistrimulti_ranch_carpenter_open() {
    try { return instance_exists(obj_ryis_store) && ANCHOR.popup_is_open(); }
    catch (e) { return false; }
}

function __mistrimulti_ranch_hold(rc, kind, data) {
    if (rc.releasing || (array_length(rc.held) == 0 && !__mistrimulti_ranch_dc_menu_open()
        && !(kind == "world" && __mistrimulti_ranch_carpenter_open()))) return false;
    if (array_length(rc.held) >= MISTRIMULTI_RANCH_HELD_MAX) rc.held = [{ k: "resync", d: undefined, s: rc.host_stream }];
    array_push(rc.held, { k: kind, d: data, s: rc.host_stream });
    return true;
}

function __mistrimulti_ranch_release(rc) {
    if (array_length(rc.held) == 0 || __mistrimulti_ranch_dc_menu_open() || __mistrimulti_ranch_carpenter_open()) return;
    rc.turned = {};
    var held = rc.held;
    rc.held = [];
    rc.releasing = true;
    for (var i = 0; i < array_length(held); i++) {
        var h = held[i];
        if (h.s != rc.host_stream) continue;
        try {
            if (h.k == "stable") __mistrimulti_ranch_stable_message(rc, h.d);
            else if (h.k == "world") __mistrimulti_ranch_world_message(rc, h.d);
            else if (h.k == "resync") mistrimulti_event_emit("ranch_resync", {}, 0);
            else {
                var a = find_animal(h.d, true);
                if (a != undefined) __mistrimulti_ranch_settle(rc, a);
            }
        } catch (e) {
            __mistrimulti_ranch_warn("A held ranch update failed: " + string(e));
        }
    }
    rc.releasing = false;
}

function __mistrimulti_ranch_dc_take(a) {
    var i = DAYCARE.find_lazy(a);
    if (i != undefined) DAYCARE.remove(i);
}

function __mistrimulti_ranch_unpair(a) {
    if (a.breeding_with != undefined) {
        var mate = find_animal(a.breeding_with, false);
        if (mate != undefined && mate.breeding_with == a.idx) mate.breeding_with = undefined;
    }
    a.breeding_with = undefined;
    a.ate_breeding_treat = false;
}

function __mistrimulti_ranch_dc_put(a) {
    __mistrimulti_ranch_let_go(a);
    __mistrimulti_ranch_bell_skip(a);
    __mistrimulti_ranch_unpair(a);
    if (a.stable != undefined) a.stable.deregister(a);
    if (a.instance != undefined) instance_destroy(a.instance);
    if (!__mistrimulti_ranch_dc_has(a)) DAYCARE.push(a);
}

function __mistrimulti_ranch_dc_leave(rc, stable, idx) {
    var a = find_animal(idx, true);
    if (!__mistrimulti_ranch_dc_has(a) || __mistrimulti_ranch_asking(rc, "move:" + string(idx)) || !__mistrimulti_ranch_free_stall(stable)) return undefined;
    __mistrimulti_ranch_dc_take(a);
    return a;
}

function __mistrimulti_ranch_daycare_record() {
    var out = [];
    if (DAYCARE == undefined) return out;
    for (var i = 0; i < min(DAYCARE.count(), MISTRIMULTI_RANCH_ANIMALS_MAX); i++) array_push(out, __mistrimulti_ranch_animal_record(DAYCARE.get(i)));
    return out;
}

function __mistrimulti_ranch_daycare_valid(list) {
    if (!is_array(list) || array_length(list) > MISTRIMULTI_RANCH_ANIMALS_MAX) return false;
    for (var i = 0; i < array_length(list); i++) if (!__mistrimulti_ranch_animal_valid(list[i])) return false;
    return true;
}

function __mistrimulti_ranch_publish_world(rc) {
    var world = __mistrimulti_ranch_world_record();
    var text = json_stringify(world);
    rc.wsent = __mistrimulti_ranch_send("ranch_world", world, -1) ? text : "";
}

function __mistrimulti_ranch_do_daycare(rc, d) {
    if (d[$ "f"] != undefined && !__mistrimulti_ranch_text(d.f, 24)) return __mistrimulti_ranch_no("bad_request");
    var a = find_animal(d.i, true);
    if (a == undefined || __mistrimulti_ranch_is_pet(a)) return __mistrimulti_ranch_no("gone");
    var inside = __mistrimulti_ranch_dc_has(a);
    var here = inside ? MISTRIMULTI_RANCH_DAYCARE : (a.stable != undefined ? __mistrimulti_ranch_bid(a.stable.building) : "");
    if (here == d.b) return { ok: true };
    if (__mistrimulti_ranch_dc_menu_open()) return __mistrimulti_ranch_no("busy");
    if (here == "" || (is_string(d[$ "f"]) && d.f != here)) return __mistrimulti_ranch_no("gone");
    if (d.b == MISTRIMULTI_RANCH_DAYCARE) {
        if (a.is_incubating) return __mistrimulti_ranch_no("pregnant");
        if (DAYCARE.count() >= MISTRIMULTI_RANCH_ANIMALS_MAX) return __mistrimulti_ranch_no("full");
        var from = a.stable.building;
        rc.applying++;
        __mistrimulti_ranch_dc_put(a);
        rc.applying--;
        __mistrimulti_ranch_publish_world(rc);
        __mistrimulti_ranch_publish(rc, from, -1, 0);
        return { ok: true };
    }
    var to = __mistrimulti_ranch_stable_by_id(d.b);
    if (to == undefined || !inside) return __mistrimulti_ranch_no("gone");
    if (to.prototype.permitted_animal_size != a.prototype.core.size || to.stable.availability() < 1 || !__mistrimulti_ranch_free_stall(to.stable)) return __mistrimulti_ranch_no("no_room");
    if (__mistrimulti_ranch_picking_barn()) return __mistrimulti_ranch_no("busy");
    rc.applying++;
    __mistrimulti_ranch_dc_take(a);
    to.stable.register(a);
    if (a.is_present() && a.instance == undefined) spawn_animal(a);
    rc.applying--;
    __mistrimulti_ranch_publish(rc, to, -1, 0);
    __mistrimulti_ranch_publish_world(rc);
    return { ok: true };
}

function __mistrimulti_ranch_watch_daycare(rc, seen) {
    if (DAYCARE == undefined) return;
    for (var i = 0; i < DAYCARE.count(); i++) {
        var a = DAYCARE.get(i);
        var key = string(a.idx);
        seen[$ key] = true;
        var k = rc.known[$ key];
        if (is_struct(k) && k.b != MISTRIMULTI_RANCH_DAYCARE) __mistrimulti_ranch_ask(rc, "move:" + key, { a: "move", i: a.idx, b: MISTRIMULTI_RANCH_DAYCARE, f: k.b }, {});
    }
}

function __mistrimulti_ranch_apply_daycare(rc, list) {
    if (DAYCARE == undefined) return;
    __mistrimulti_ranch_watch_animals(rc);
    rc.applying++;
    try {
        var keep = {};
        for (var i = 0; i < array_length(list); i++) {
            var rec = list[i];
            var key = string(rec.i);
            keep[$ key] = true;
            var a = find_animal(rec.i, true);
            if (__mistrimulti_ranch_asking(rc, "move:" + key) || struct_exists(rc.inflight, "sell:" + key)) {
                if (a != undefined) __mistrimulti_ranch_set_fields(a, rec);
                continue;
            }
            if (a == undefined) {
                a = mistrimulti_ranch_make_animal(rec.k, rec.v, rec.s);
                a.idx = rec.i;
                DAYCARE.push(a);
            } else if (!__mistrimulti_ranch_dc_has(a)) {
                __mistrimulti_ranch_dc_put(a);
            }
            __mistrimulti_ranch_set_fields(a, rec);
            __mistrimulti_ranch_note(rc, a, MISTRIMULTI_RANCH_DAYCARE);
        }
        for (var j = DAYCARE.count() - 1; j >= 0; j--) {
            var b = DAYCARE.get(j);
            var bkey = string(b.idx);
            if (struct_exists(keep, bkey) || __mistrimulti_ranch_asking(rc, "move:" + bkey)) continue;
            var k = rc.known[$ bkey];
            if (is_struct(k) && k.b != MISTRIMULTI_RANCH_DAYCARE) __mistrimulti_ranch_settle(rc, b);
            if (__mistrimulti_ranch_dc_has(b)) {
                __mistrimulti_ranch_dc_take(b);
                struct_remove(rc.known, bkey);
            }
        }
    } catch (err) {
        __mistrimulti_ranch_warn("A shared daycare update failed: " + string(err));
    }
    rc.applying--;
}

function __mistrimulti_ranch_settle(rc, a) {
    var k = rc.known[$ string(a.idx)];
    if (!is_struct(k)) return;
    rc.applying++;
    try {
        if (k.b == MISTRIMULTI_RANCH_DAYCARE) {
            if (!__mistrimulti_ranch_dc_has(a)) __mistrimulti_ranch_dc_put(a);
        } else {
            var b = __mistrimulti_ranch_stable_by_id(k.b);
            if (b != undefined && a.stable != b.stable && __mistrimulti_ranch_free_stall(b.stable)) {
                __mistrimulti_ranch_dc_take(a);
                __mistrimulti_ranch_let_go(a);
                if (a.stable != undefined) {
                    __mistrimulti_ranch_unpair(a);
                    a.stable.deregister(a);
                }
                b.stable.register(a);
                if (a.is_present() && a.instance == undefined) spawn_animal(a);
            }
        }
    } catch (e) {
        __mistrimulti_ranch_warn("An animal could not be put back: " + string(e));
    }
    rc.applying--;
}

function __mistrimulti_ranch_move_answer(rc, p, result) {
    var k = rc.known[$ string(p.d.i)];
    if (result[$ "ok"] == true) {
        if (is_struct(k)) k.b = p.d.b;
        struct_remove(rc.turned, p.key);
        return true;
    }
    if (result[$ "why"] == "not_in_world") return true;
    var a = find_animal(p.d.i, true);
    if (a != undefined) {
        if (__mistrimulti_ranch_hold(rc, "settle", a.idx)) rc.turned[$ p.key] = p.d.b;
        else __mistrimulti_ranch_settle(rc, a);
    }
    var text = __mistrimulti_ranch_why(result[$ "why"]);
    if (text != "") __mistrimulti_ranch_say(text);
    mistrimulti_event_emit("ranch_resync", {}, 0);
    return true;
}

// Tick

function mistrimulti_ranch_tick() {
    var r = __mistrimulti_runtime();
    var rc = __mistrimulti_ranch();
    rc.applying = 0;
    rc.n++;
    try { __mistrimulti_ranch_stop_grazing(); }
    catch (e) { __mistrimulti_ranch_warn("Grazing animals could not be checked: " + string(e)); }
    if (rc.busy != "" && rc.n > rc.busy_until && !struct_exists(rc.pending, rc.busy)) rc.busy = "";
    try {
        if (r.mode == "join") mistrimulti_guest_world_tick();
        if (r.mode == "host") {
            __mistrimulti_ranch_host_tick(r, rc);
        } else if (r.mode == "join") {
            __mistrimulti_ranch_session(rc);
            __mistrimulti_ranch_release(rc);
            __mistrimulti_ranch_resolve(rc);
            __mistrimulti_photo_out_tick(rc);
            if (rc.n mod 10 == 4) __mistrimulti_photo_wants_tick(rc);
            if (rc.n mod 10 == 0) __mistrimulti_ranch_watch_animals(rc);
            if (rc.n mod 20 == 3) __mistrimulti_ranch_watch_world(rc);
            if (rc.n mod 20 == 7) __mistrimulti_ranch_retry_tick(rc);
            if (rc.n mod 20 == 11 && array_length(rc.held) == 0) __mistrimulti_ranch_deferred_tick(rc);
            if (rc.n mod 20 == 15 && rc.synced) __mistrimulti_ranch_redo_tick(rc);
            if (rc.n mod 20 == 17 && rc.synced) __mistrimulti_ranch_build_watch(rc);
        }
        if (rc.synced || r.mode == "host") __mistrimulti_ranch_collect_tick(rc);
    } catch (e) {
        __mistrimulti_ranch_warn("The ranch sync tick failed: " + string(e));
    }
}

function __mistrimulti_ranch_asking(rc, key) {
    return struct_exists(rc.inflight, key) || struct_exists(rc.redo, key);
}

#macro MISTRIMULTI_RANCH_REDO_TRIES 30

function __mistrimulti_ranch_redo_tick(rc) {
    var keys = struct_get_names(rc.redo);
    for (var i = 0; i < array_length(keys); i++) {
        var key = keys[i];
        if (struct_exists(rc.inflight, key)) continue;
        var e = rc.redo[$ key];
        e.tries++;
        var rid = __mistrimulti_ranch_ask(rc, key, e.d, { tries: e.tries, asked_day: e[$ "asked_day"], asked_world: e[$ "asked_world"],
            give: e[$ "give"], w: e[$ "w"], v: e[$ "v"], of: e[$ "of"] });
        if (is_string(rid) && rid != "") struct_remove(rc.redo, key);
        else if (e.tries > MISTRIMULTI_RANCH_REDO_TRIES) {
            struct_remove(rc.redo, key);
            __mistrimulti_ranch_warn("A ranch action could not reach the host: " + key);
        }
    }
}

function __mistrimulti_ranch_deferred_tick(rc) {
    var names = struct_get_names(rc.deferred);
    for (var i = 0; i < array_length(names); i++) {
        var rec = rc.deferred[$ names[i]];
        if (is_struct(rec)) __mistrimulti_ranch_apply_stable(rc, rec);
    }
    if (rc.world_defer != undefined) {
        var rec_w = rc.world_defer;
        rc.world_defer = undefined;
        __mistrimulti_ranch_apply_world(rc, rec_w);
    }
}
