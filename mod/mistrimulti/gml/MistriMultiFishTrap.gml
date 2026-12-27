// The fish trap: one per world, owned by the host. Design, assumptions and the in-game checklist: docs/SYNC-FISHTRAP.md.
//
// The game keeps the trap in two globals that the host's save holds (FISH_TRAP_TIMESTAMP: the time it was baited, or
// undefined; FISH_TRAP_RARITY: "common", "uncommon" or "rare"). obj_fish_trap reads them every frame, offers
// "misc_local/add_bait" while the trap is empty and the held item is a bait, and "misc_local/open" a day after baiting; open
// rolls the yield with irandom and drops it at the player's feet.
//
//   host and single player: the game's own interactions run unchanged. The host's tick publishes the trap to the guests
//                           whenever it changes, and to each guest that appears.
//   guest:                  both presses are vetoed (input.take_press) and become one `fishtrap_act` request:
//     bait  { a: "bait", it: item id }  the host baits its trap (time = the host's clock); the guest's bait is taken only on
//                                       the host's yes, so a refusal costs nothing. The host also takes the bait out of
//                                       the guest's stored record at that moment (docs/SYNC-CONTAINERS.md, crash safety),
//                                       and remembers that press so a guest whose answer expired can ask about it.
//     paid  { a: "paid", w: bait id }   was that bait press the yes the host remembers? Once; a refusal never was.
//     open  { a: "open", t: time seen } the host checks the trap is ready and holds that bait, rolls the yield once with its own
//                                       RNG (the game's own rules, __mistrimulti_ft_roll), empties the trap and answers the
//                                       yield to this player only once (one reply per request id). The yield is added to the
//                                       guest's stored record too, and kept as a parcel the guest can claim if the answer
//                                       itself was lost (`expired`).
//     claim { a: "claim", w: open id }  hands such a parcel over, once.
// Every result carries the trap's new state; `fishtrap_state` events carry it on every change. Guests write it into their own
// globals, so their trap looks and behaves like the host's. A host restart rolls the trap and the guests' records back to the
// host's save together (docs/SYNC-PROGRESS.md), so a request lost with the old host is simply forgotten.

#macro MISTRIMULTI_FT_WAIT_TICKS 600
#macro MISTRIMULTI_FT_ITEMS 16

function mistrimulti_fishtrap_register_events() {
    mistrimulti_event_register("fishtrap_act", { on_request: mistrimulti_fishtrap_request, on_result: mistrimulti_fishtrap_result,
        on_reply: mistrimulti_fishtrap_reply });
    mistrimulti_event_register("fishtrap_state", { on_event: mistrimulti_fishtrap_state_event, on_peer: mistrimulti_fishtrap_peer });
}

// Per world session (the event stream changes when the game enters a world).
function __mistrimulti_ft() {
    var r = __mistrimulti_runtime();
    var ft = r[$ "fishtrap"];
    if (!is_struct(ft) || ft.stream != r.ev.stream) {
        ft = { stream: r.ev.stream,
            pub: undefined,             // host: the state last published { t, r }
            snaps: array_create(8, false), // host: slots waiting for the state
            parcels: {},                // host: uid -> { w: open request id, y: yield } until claimed or replaced
            baits: {},                  // host: uid -> { w: bait request id, it } of the last bait taken, until asked or replaced
            host_stream: "",            // guest: the host session the state below belongs to
            synced: false,              // guest: the host's state has arrived for this host session
            busy: "",                   // guest: the request in flight
            busy_until: 0,
            pending: {},                // guest: request id -> { a, it, t }
            opened: 0, baited: 0 };     // diagnostics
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
    try { return (is_struct(subject) || is_real(subject)) && subject.object_index == obj_fish_trap; }
    catch (e) { return false; }
}

// The game's own enum values (item ids in a rolled yield) are int64, which is_real does not accept; a bool is not a number here.
function __mistrimulti_ft_number(v) {
    return typeof(v) == "number" || typeof(v) == "int64";
}

function __mistrimulti_ft_int(v, lo, hi) {
    return __mistrimulti_ft_number(v) && v == floor(v) && v >= lo && v <= hi;
}

// The game's bait items and the rarity each one sets (obj_fish_trap, misc_local/add_bait).
function __mistrimulti_ft_bait_rarity(item_id) {
    if (!__mistrimulti_ft_number(item_id)) return undefined;     // the held item's id may be an int64
    if (item_id == ItemId.FishBaitCommon) return "common";
    if (item_id == ItemId.FishBaitUncommon) return "uncommon";
    if (item_id == ItemId.FishBaitRare) return "rare";
    return undefined;
}

// ---- the state -----------------------------------------------------------------------------------------------------------

// { t: baited at (or -1), r: rarity (or "") } from this game's globals.
// CALENDAR.time is an int64, so a trap baited in this session holds one: is_real would read it as empty.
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

// Guest: the host's state becomes this game's trap.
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

// Guest: the host's state belongs to one host session. The first message of a new one throws away what was believed about
// the old one (its requests come back as `lost`).
function __mistrimulti_ft_session(ft) {
    var host = __mistrimulti_runtime().peers[0];
    var stream = is_struct(host) && is_struct(host[$ "ev"]) && is_string(host.ev[$ "s"]) ? host.ev.s : "";
    if (stream == "" || stream == ft.host_stream) return;
    ft.host_stream = stream;
    ft.synced = false;
}

// ---- host: the yield ------------------------------------------------------------------------------------------------------

function __mistrimulti_ft_pick(list) {
    var n = array_length(list);
    return n == 0 ? undefined : list[irandom(n - 1)];
}

// The game's open interaction (obj_fish_trap, misc_local/open) without dropping anything: the same lists and the same rolls,
// returning the item ids. undefined when the game's data offers no fish for this rarity (the game itself would fail there).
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
    // [[item id, count], ...] in the order rolled.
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

// Host: a guest's stored player record follows what its game is about to receive or give up (sign +1 or -1), so a guest whose
// game restarts before its next checkpoint gets the same inventory back (MistriMultiContainers.gml).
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

// ---- host: requests -------------------------------------------------------------------------------------------------------

// Host only, once per request id (the event layer). The result describes the trap after the request.
function mistrimulti_fishtrap_request(from, data, ctx) {
    var r = __mistrimulti_runtime();
    if (r.mode != "host" || !is_struct(data) || !is_string(data[$ "a"])) return { ok: false, why: "bad" };
    if (ARI == undefined) return false; // the host's world is not loaded yet: retried later
    var ft = __mistrimulti_ft();
    var peer = r.peers[from];
    var uid = mistrimulti_peer_uid(from);       // the identity bound to this install, not just the one its frame names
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

// ---- guest: the presses ---------------------------------------------------------------------------------------------------

// input.take_press: a guest's bait or open press on the trap is dropped (false) and asked of the host instead.
function mistrimulti_fishtrap_take_press(ctx) {
    if (!__mistrimulti_ft_on("join")) return undefined;
    try {
        var key = ctx.local_key;
        if (key != "misc_local/add_bait" && key != "misc_local/open") return undefined;
        if (!__mistrimulti_ft_is_trap(ctx.subject)) return undefined;
        var ft = __mistrimulti_ft();
        __mistrimulti_ft_session(ft);
        var r = __mistrimulti_runtime();
        if (ft.busy != "" && r.ticks < ft.busy_until) return false; // the press repeats while held: one request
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

// ---- guest: answers -------------------------------------------------------------------------------------------------------

// Every other guest, every result: the trap as the host has it now. The requester's own answer may be one the host gives again
// after an outage, with the trap as it was then; the requester has the host's later states (events in the same stream, or the
// snapshot when it came back), so its own answer's state is not applied.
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

// The requester only, once per request id.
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
            // lost: the host restarted. Its world and this player's record go back to its save together; nothing to settle.
            if (ctx[$ "expired"] != true) return true;
            // expired: handled, but the answer is gone, and it may have been a refusal (the trap baited first). A bait is paid
            // only if the host says it took that one; an open's yield is claimed from the host's parcel.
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
            // The bait leaves the inventory only now, on the host's yes.
            var have = ARI.inventory.item_id_quantity(p.it);
            if (have >= 1) ARI.inventory.remove(p.it, 1);
            else __mistrimulti_ft_warn("The bait was no longer in the inventory when the host baited the trap.");
            if (p.a == "bait") {
                try { TANGO.play("SoundEffects/Tools/SaplingPlant"); } catch (e) { }
            }
        } else if (__mistrimulti_ft_valid_yield(result[$ "y"])) {
            __mistrimulti_ft_give(result.y);
        }
        r.player_last_checkpoint = 0; // the host's record already says so; the next checkpoint should too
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

// Host: a game that appears (joins, rejoins, restarts) is sent the trap.
function mistrimulti_fishtrap_peer(slot, joined, stream) {
    var r = __mistrimulti_runtime();
    if (r.mode == "host" && slot > 0 && slot < 8) __mistrimulti_ft().snaps[slot] = joined;
}

// ---- tick, diagnostics -----------------------------------------------------------------------------------------------------

// Bridge tick (20 Hz) while a world is loaded. Host: publish the trap when it changed (the game's own bait and open included)
// and to games that appeared. Guest: let a press be retried when the host has not answered for 10 s (a late answer still counts).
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
