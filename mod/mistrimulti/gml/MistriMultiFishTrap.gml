// Fish trap

#macro MISTRIMULTI_FT_WAIT_TICKS 600
#macro MISTRIMULTI_FT_ITEMS 16

function mistrimulti_fishtrap_register_events() {
    mistrimulti_event_register("fishtrap_act", { on_request: mistrimulti_fishtrap_request, on_result: mistrimulti_fishtrap_result,
        on_reply: mistrimulti_fishtrap_reply });
    mistrimulti_event_register("fishtrap_state", { on_event: mistrimulti_fishtrap_state_event, on_peer: mistrimulti_fishtrap_peer });
}

function __mistrimulti_ft() {
    var r = __mistrimulti_runtime();
    var ft = r[$ "fishtrap"];
    if (!is_struct(ft) || ft.stream != r.ev.stream) {
        ft = { stream: r.ev.stream,
            pub: undefined,
            snaps: array_create(8, false),
            parcels: {},
            baits: {},
            host_stream: "",
            synced: false,
            busy: "",
            busy_until: 0,
            pending: {},
            opened: 0, baited: 0 };
        r.fishtrap = ft;
    }
    return ft;
}

function __mistrimulti_ft_on(mode) {
    var r = __mistrimulti_runtime();
    return r.enabled == true && r.mode == mode;
}

function __mistrimulti_ft_say(text) {
    try { create_notification(ANCHOR.wrap_for_local(text)); }
    catch (e) { }
}

function __mistrimulti_ft_warn(text) {
    mmapi_warn_rate_limited("mistrimulti_fishtrap", "mistrimulti", text);
}

function __mistrimulti_ft_is_trap(subject) {
    return mistrimulti_is_instance_of(subject, obj_fish_trap);
}

function __mistrimulti_ft_number(v) {
    return typeof(v) == "number" || typeof(v) == "int64";
}

function __mistrimulti_ft_int(v, lo, hi) {
    return __mistrimulti_ft_number(v) && v == floor(v) && v >= lo && v <= hi;
}

function __mistrimulti_ft_bait_rarity(item_id) {
    if (!__mistrimulti_ft_number(item_id)) return undefined;
    if (item_id == ItemId.FishBaitCommon) return "common";
    if (item_id == ItemId.FishBaitUncommon) return "uncommon";
    if (item_id == ItemId.FishBaitRare) return "rare";
    return undefined;
}

// The state

function __mistrimulti_ft_state() {
    var t = FISH_TRAP_TIMESTAMP;
    var rar = FISH_TRAP_RARITY;
    if (t == undefined || !__mistrimulti_ft_number(t)) return { t: -1, r: "" };
    return { t: real(t), r: is_string(rar) ? rar : "" };
}

function __mistrimulti_ft_valid_state(s) {
    if (!is_struct(s) || !is_real(s[$ "t"]) || !is_string(s[$ "r"])) return false;
    if (s.t == -1) return s.r == "";
    return s.t >= 0 && s.t == floor(s.t) && (s.r == "common" || s.r == "uncommon" || s.r == "rare");
}

function __mistrimulti_ft_apply(ft, s) {
    if (!__mistrimulti_ft_valid_state(s)) return false;
    if (s.t == -1) {
        FISH_TRAP_TIMESTAMP = undefined;
        FISH_TRAP_RARITY = undefined;
    } else {
        FISH_TRAP_TIMESTAMP = s.t;
        FISH_TRAP_RARITY = s.r;
    }
    ft.synced = true;
    return true;
}

function __mistrimulti_ft_session(ft) {
    var host = __mistrimulti_runtime().peers[0];
    var stream = is_struct(host) && is_struct(host[$ "ev"]) && is_string(host.ev[$ "s"]) ? host.ev.s : "";
    if (stream == "" || stream == ft.host_stream) return;
    ft.host_stream = stream;
    ft.synced = false;
}

// Host

function __mistrimulti_ft_pick(list) {
    var n = array_length(list);
    return n == 0 ? undefined : list[irandom(n - 1)];
}

function __mistrimulti_ft_roll(rarity) {
    var item_count = 1;
    var roll = irandom(10);
    if (roll > 6) item_count = 3;
    else if (roll > 3) item_count = 2;

    var season = season_to_string(CALENDAR.season());
    var ocean = [];
    for (var i = 0; i < FishId.LEN; i++) {
        var data = fiddle_get(format("fish/{FishId}", i));
        if (!is_struct(data) || data[$ "legendary"] == true) continue;
        var seasons = data[$ "seasons"];
        if (seasons != undefined && is_array(seasons) && !array_has(seasons, season)) continue;
        if (data[$ "water_type"] != "ocean" || FISH[i].rarity != rarity) continue;
        if (ITEM_PROTOTYPES[FISH[i].item].tags.contains("fishy")) array_push(ocean, FISH[i].item);
    }
    var trap_fish = [];
    var museum_fish = MUSEUM_DATA.get_collection(MuseumWing.Fish, "fish_trap").items;
    for (var j = 0; j < array_length(museum_fish); j++) {
        for (var k = 0; k < FishId.LEN; k++) {
            if (FISH[k].item == museum_fish[j]) {
                if (FISH[k].rarity == rarity) array_push(trap_fish, museum_fish[j]);
                break;
            }
        }
    }
    var artifacts = [];
    var museum_art = MUSEUM_DATA.get_collection(MuseumWing.Archaeology, "fish_trap").items;
    for (var a = 0; a < array_length(museum_art); a++) {
        var ar = fiddle_get(format("artifacts/loot/{ItemId}", museum_art[a]));
        if (rarity == "rare" ? (ar == "legendary" || ar == "rare") : ar == rarity) array_push(artifacts, museum_art[a]);
    }
    var pirate = [];
    for (var p = 0; p < ItemId.LEN; p++) {
        if (ITEM_PROTOTYPES[p].tags.contains("pirate_set")) array_push(pirate, p);
    }

    var fish = __mistrimulti_ft_pick(ocean);
    if (fish == undefined) return undefined;
    var out = [fish];
    var weed = irandom(1) == 0 ? ItemId.Seaweed : ItemId.WaterChestnut;
    repeat (irandom_range(2, 4)) array_push(out, weed);
    if (item_count > 1) {
        var extra = irandom(1) ? __mistrimulti_ft_pick(trap_fish) : __mistrimulti_ft_pick(pirate);
        if (extra != undefined) array_push(out, extra);
    }
    if (item_count > 2) {
        var bonus = undefined;
        switch (irandom(2)) {
            case 0:
                bonus = rarity == "common" ? ItemId.TreasureBoxCopper : (rarity == "uncommon" ? ItemId.TreasureBoxSilver : ItemId.TreasureBoxGold);
                break;
            case 1:
                bonus = rarity == "common" ? ItemId.EssenceStoneTiny : (rarity == "uncommon" ? ItemId.EssenceStoneSmall : ItemId.EssenceStoneMedium);
                break;
            case 2:
                bonus = __mistrimulti_ft_pick(artifacts);
                break;
        }
        if (bonus != undefined) array_push(out, bonus);
    }
    var groups = [];
    for (var g = 0; g < array_length(out); g++) {
        var found = false;
        for (var h = 0; h < array_length(groups); h++) {
            if (groups[h][0] == out[g]) {
                groups[h][1] += 1;
                found = true;
                break;
            }
        }
        if (!found) array_push(groups, [out[g], 1]);
    }
    return groups;
}

function __mistrimulti_ft_valid_yield(y) {
    if (!is_array(y) || array_length(y) < 1 || array_length(y) > MISTRIMULTI_FT_ITEMS) return false;
    for (var i = 0; i < array_length(y); i++) {
        var e = y[i];
        if (!is_array(e) || array_length(e) != 2 || !__mistrimulti_ft_int(e[0], 0, ItemId.LEN - 1)
            || !__mistrimulti_ft_int(e[1], 1, 99)) return false;
    }
    return true;
}

function __mistrimulti_ft_record(player, groups, sign) {
    try {
        var flows = [];
        for (var i = 0; i < array_length(groups); i++) {
            array_push(flows, { it: __mistrimulti_ct_norm((new LiveItem(groups[i][0])).serialize()), n: sign * groups[i][1] });
        }
        mistrimulti_ct_record_apply(player, flows);
    } catch (e) {
        __mistrimulti_ft_warn("A player record could not follow the fish trap: " + string(e));
    }
}

// Host

function mistrimulti_fishtrap_request(from, data, ctx) {
    var r = __mistrimulti_runtime();
    if (r.mode != "host" || !is_struct(data) || !is_string(data[$ "a"])) return { ok: false, why: "bad" };
    if (ARI == undefined) return false;
    var ft = __mistrimulti_ft();
    var peer = r.peers[from];
    var uid = mistrimulti_peer_uid(from);
    if (from == r.id || !is_struct(peer) || peer[$ "active"] != true || !is_string(uid)) {
        return { ok: false, why: "away", s: __mistrimulti_ft_state() };
    }
    var a = data.a;
    if (a == "bait") {
        var rarity = __mistrimulti_ft_bait_rarity(data[$ "it"]);
        if (rarity == undefined || !__mistrimulti_ft_int(data.it, 0, ItemId.LEN - 1)) return { ok: false, why: "bad", s: __mistrimulti_ft_state() };
        if (FISH_TRAP_TIMESTAMP != undefined) return { ok: false, why: "baited", a: a, s: __mistrimulti_ft_state() };
        FISH_TRAP_TIMESTAMP = CALENDAR.time;
        FISH_TRAP_RARITY = rarity;
        __mistrimulti_ft_record(from, [[data.it, 1]], -1);
        ft.baits[$ uid] = { w: ctx.id, it: data.it };
        ft.baited++;
        return { ok: true, a: a, it: data.it, s: __mistrimulti_ft_state() };
    }
    if (a == "paid") {
        var bait = ft.baits[$ uid];
        if (!is_struct(bait) || !is_string(data[$ "w"]) || bait.w != data.w) return { ok: false, why: "gone", a: a };
        struct_remove(ft.baits, uid);
        return { ok: true, a: a, it: bait.it };
    }
    if (a == "open") {
        if (!is_real(data[$ "t"])) return { ok: false, why: "bad", s: __mistrimulti_ft_state() };
        var ts = FISH_TRAP_TIMESTAMP;
        if (ts == undefined || data.t != ts) return { ok: false, why: "empty", a: a, s: __mistrimulti_ft_state() };
        if (CALENDAR.time - ts < days(1)) return { ok: false, why: "early", a: a, s: __mistrimulti_ft_state() };
        var y = undefined;
        try { y = __mistrimulti_ft_roll(FISH_TRAP_RARITY); }
        catch (e) { __mistrimulti_ft_warn("The fish trap's yield could not be rolled: " + string(e)); }
        if (!__mistrimulti_ft_valid_yield(y)) return { ok: false, why: "error", a: a, s: __mistrimulti_ft_state() };
        FISH_TRAP_TIMESTAMP = undefined;
        FISH_TRAP_RARITY = undefined;
        __mistrimulti_ft_record(from, y, 1);
        ft.parcels[$ uid] = { w: ctx.id, y: y };
        ft.opened++;
        return { ok: true, a: a, y: y, s: __mistrimulti_ft_state() };
    }
    if (a == "claim") {
        var parcel = ft.parcels[$ uid];
        if (!is_struct(parcel) || !is_string(data[$ "w"]) || parcel.w != data.w) return { ok: false, why: "gone", a: a };
        struct_remove(ft.parcels, uid);
        return { ok: true, a: a, y: parcel.y };
    }
    return { ok: false, why: "bad" };
}

// Guest

function mistrimulti_fishtrap_take_press(ctx) {
    if (!__mistrimulti_ft_on("join")) return undefined;
    try {
        var key = ctx.local_key;
        if (key != "misc_local/add_bait" && key != "misc_local/open") return undefined;
        if (!__mistrimulti_ft_is_trap(ctx.subject)) return undefined;
        var ft = __mistrimulti_ft();
        __mistrimulti_ft_session(ft);
        var r = __mistrimulti_runtime();
        if (ft.busy != "" && r.ticks < ft.busy_until) return false;
        if (!ft.synced) {
            __mistrimulti_ft_say("Waiting for the host.");
            return false;
        }
        var data;
        if (key == "misc_local/add_bait") {
            var held = ARI.held_item();
            var it = held == undefined ? undefined : held.item_id;
            if (__mistrimulti_ft_bait_rarity(it) == undefined) return false;
            data = { a: "bait", it: it };
        } else {
            if (FISH_TRAP_TIMESTAMP == undefined) return false;
            data = { a: "open", t: FISH_TRAP_TIMESTAMP };
        }
        var rid = mistrimulti_event_request("fishtrap_act", data);
        if (rid == undefined) {
            __mistrimulti_ft_say("The host is busy; try again.");
            return false;
        }
        ft.pending[$ rid] = data;
        ft.busy = rid;
        ft.busy_until = r.ticks + MISTRIMULTI_FT_WAIT_TICKS;
    } catch (e) {
        __mistrimulti_ft_warn("A fish trap press failed: " + string(e));
    }
    return false;
}

// Guest

function mistrimulti_fishtrap_result(from, result, ctx) {
    if (__mistrimulti_runtime().mode != "join") return true;
    try {
        var ft = __mistrimulti_ft();
        __mistrimulti_ft_session(ft);
        if (ctx[$ "mine"] != true && is_struct(result) && result[$ "s"] != undefined) __mistrimulti_ft_apply(ft, result.s);
    } catch (e) {
        __mistrimulti_ft_warn("A fish trap answer could not be applied: " + string(e));
    }
    return true;
}

function __mistrimulti_ft_give(y) {
    for (var i = 0; i < array_length(y); i++) ARI.give_item(y[i][0], y[i][1]);
    try {
        TANGO.play("SoundEffects/Tools/FishingRodRetract");
        TANGO.play("SoundEffects/Inventory/RewardDropAddition");
    } catch (e) { }
}

function mistrimulti_fishtrap_reply(from, result, ctx) {
    var r = __mistrimulti_runtime();
    if (r.mode != "join") return true;
    try {
        var ft = __mistrimulti_ft();
        var p = ft.pending[$ ctx.id];
        if (struct_exists(ft.pending, ctx.id)) struct_remove(ft.pending, ctx.id);
        if (ft.busy == ctx.id) ft.busy = "";
        if (!is_struct(p)) return true;
        if (!is_struct(result)) {
            if (ctx[$ "expired"] != true) return true;
            var ask = undefined;
            if (p.a == "bait") ask = { a: "paid", w: ctx.id };
            else if (p.a == "open") ask = { a: "claim", w: ctx.id };
            if (ask == undefined) return true;
            var cid = mistrimulti_event_request("fishtrap_act", ask);
            if (cid != undefined) ft.pending[$ cid] = p.a == "bait" ? { a: "paid", it: p.it } : { a: "claim" };
            else __mistrimulti_ft_warn(p.a == "bait" ? "The fish trap's bait could not be settled." : "The fish trap's yield could not be claimed.");
            return true;
        }
        if (result[$ "ok"] != true) {
            var why = result[$ "why"];
            if (why == "baited") __mistrimulti_ft_say("The fish trap is already baited.");
            else if (why == "empty") __mistrimulti_ft_say("Someone else already emptied the fish trap.");
            else if (why == "early") __mistrimulti_ft_say("The fish trap is not ready yet.");
            else if (why == "away") __mistrimulti_ft_say("The host does not see you in the world yet.");
            else if (why != "gone") __mistrimulti_ft_say("The host could not do that.");
            return true;
        }
        if (p.a == "bait" || p.a == "paid") {
            var have = ARI.inventory.item_id_quantity(p.it);
            if (have >= 1) ARI.inventory.remove(p.it, 1);
            else __mistrimulti_ft_warn("The bait was no longer in the inventory when the host baited the trap.");
            if (p.a == "bait") {
                try { TANGO.play("SoundEffects/Tools/SaplingPlant"); } catch (e) { }
            }
        } else if (__mistrimulti_ft_valid_yield(result[$ "y"])) {
            __mistrimulti_ft_give(result.y);
        }
        r.player_last_checkpoint = 0;
    } catch (e) {
        __mistrimulti_ft_warn("A fish trap answer could not be settled: " + string(e));
    }
    return true;
}

function mistrimulti_fishtrap_state_event(from, data, ctx) {
    if (__mistrimulti_runtime().mode != "join" || from != 0) return true;
    try {
        var ft = __mistrimulti_ft();
        __mistrimulti_ft_session(ft);
        if (!__mistrimulti_ft_apply(ft, data)) __mistrimulti_ft_warn("A fish trap state was rejected.");
    } catch (e) {
        __mistrimulti_ft_warn("A fish trap state could not be applied: " + string(e));
    }
    return true;
}

function mistrimulti_fishtrap_peer(slot, joined, stream) {
    var r = __mistrimulti_runtime();
    if (r.mode == "host" && slot > 0 && slot < 8) __mistrimulti_ft().snaps[slot] = joined;
}

// Tick, diagnostics

function mistrimulti_fishtrap_tick() {
    var r = __mistrimulti_runtime();
    if (!r.enabled || ARI == undefined) return;
    try {
        var ft = __mistrimulti_ft();
        if (r.mode == "host") {
            var s = __mistrimulti_ft_state();
            var changed = !is_struct(ft.pub) || ft.pub.t != s.t || ft.pub.r != s.r;
            if (changed && (r.mask == 0 || mistrimulti_event_emit("fishtrap_state", s))) ft.pub = s;
            for (var slot = 1; slot < 8; slot++) {
                if (ft.snaps[slot] && mistrimulti_event_emit("fishtrap_state", s, slot)) ft.snaps[slot] = false;
            }
        } else if (r.mode == "join") {
            __mistrimulti_ft_session(ft);
            if (ft.busy != "" && r.ticks >= ft.busy_until) ft.busy = "";
        }
    } catch (e) {
        __mistrimulti_ft_warn("Fish trap sync failed: " + string(e));
    }
}

function mistrimulti_fishtrap_debug() {
    var ft = __mistrimulti_ft();
    var s = undefined;
    try { s = __mistrimulti_ft_state(); } catch (e) { }
    return { state: s, synced: ft.synced, busy: ft.busy, pending: array_length(struct_get_names(ft.pending)),
        parcels: array_length(struct_get_names(ft.parcels)), opened: ft.opened, baited: ft.baited };
}
