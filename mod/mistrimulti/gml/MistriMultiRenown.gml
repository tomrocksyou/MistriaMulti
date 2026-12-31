// Town rank

#macro MISTRIMULTI_RENOWN_MAX_DELTA 10000000
#macro MISTRIMULTI_RENOWN_QUEUE 64
#macro MISTRIMULTI_RENOWN_SEND 4
#macro MISTRIMULTI_RENOWN_ASK 16
#macro MISTRIMULTI_RENOWN_CHEST 8
#macro MISTRIMULTI_RENOWN_CHEST_MOST 64

function mistrimulti_renown_register_events() {
    mistrimulti_event_register("renown_tx", { on_request: mistrimulti_renown_tx_request, on_result: mistrimulti_renown_tx_result,
        on_reply: mistrimulti_renown_tx_reply });
    mistrimulti_event_register("renown_state", { on_event: mistrimulti_renown_state_event, on_peer: mistrimulti_renown_peer,
        on_gap: mistrimulti_renown_gap });
}

function __mistrimulti_renown() {
    var r = __mistrimulti_runtime();
    var w = r[$ "renown"];
    if (!is_struct(w) || w.stream != r.ev.stream) {
        w = { stream: r.ev.stream, pool: undefined, dirty: false, snaps: array_create(8, false), known: undefined, queue: [],
            pending: {}, resync: false, ask: undefined, based: false, day: undefined, early: 0, early_day: undefined, asks: {} };
        r.renown = w;
    }
    return w;
}

function __mistrimulti_renown_max() {
    return renown_level_total_cost(MAX_RENOWN_LEVEL);
}

function __mistrimulti_renown_clamp(v) {
    return max(0, min(v, __mistrimulti_renown_max()));
}

function __mistrimulti_renown_amount(d) {
    return is_real(d) && d == floor(d) && d >= -MISTRIMULTI_RENOWN_MAX_DELTA && d <= MISTRIMULTI_RENOWN_MAX_DELTA;
}

function __mistrimulti_renown_total(p) {
    return is_real(p) && p == floor(p) && p >= 0 && p <= __mistrimulti_renown_max();
}

function __mistrimulti_renown_today() {
    return real(CALENDAR.time);
}

// Pending entries

function __mistrimulti_renown_is_carrier(e) {
    return is_struct(e) && e[$ "mm_carrier"] == true;
}

function __mistrimulti_renown_carried() {
    var list = ARI.pending_renown_entries;
    var sum = 0;
    for (var i = 0; i < list.count(); i++) {
        var e = list.get(i);
        if (__mistrimulti_renown_is_carrier(e)) sum += renown_entry_value(e);
    }
    return sum;
}

function __mistrimulti_renown_strip() {
    var list = ARI.pending_renown_entries;
    for (var i = list.count() - 1; i >= 0; i--) {
        if (__mistrimulti_renown_is_carrier(list.get(i))) list.remove(i);
    }
}

function __mistrimulti_renown_current() {
    var list = ARI.pending_renown_entries;
    if (list == undefined || list.count() < 1) return undefined;
    var e = list.get(0);
    return is_struct(e) ? e : undefined;
}

function __mistrimulti_renown_kind(e, value) {
    if (e == undefined) return "own";
    if (__mistrimulti_renown_is_carrier(e)) return "carrier";
    if (renown_entry_value(e) != value) return "own";
    var t = e[$ "type"];
    if (t == RenownEntryType.Gold) return "gold";
    if (t == RenownEntryType.Quest) {
        var quest = QUESTS.get(e[$ "quest_key"]);
        return (quest != undefined && quest.category == QuestCategory.Story) ? "story" : "own";
    }
    return "own";
}

// Host

function __mistrimulti_renown_open(w) {
    var r = __mistrimulti_runtime();
    if (w.pool != undefined) return true;
    if (r.mode != "host" || ARI == undefined || !r.player_ready || r.world_path == "") return false;
    var pool = __mistrimulti_renown_clamp(floor(ARI.renown));
    var key = r[$ "renown_load_key"];
    r.renown_load_key = "";
    if (is_string(key) && key != "") {
        var commit = __mistrimulti_renown_commit_pick(key);
        if (commit != undefined) pool = max(pool, commit.renown);
    }
    w.pool = pool;
    w.dirty = true;
    return true;
}

function mistrimulti_renown_tx_request(from, data, ctx) {
    var r = __mistrimulti_runtime();
    if (r.mode != "host" || !is_struct(data) || !__mistrimulti_renown_amount(data[$ "d"])) return { ok: false };
    var w = __mistrimulti_renown();
    var asked = data[$ "q"];
    if (asked != undefined && !__mistrimulti_renown_names(asked)) return { ok: false };
    if (!__mistrimulti_renown_open(w)) return false;
    w.pool = __mistrimulti_renown_clamp(w.pool + data.d);
    var out = { ok: true, p: w.pool, n: __mistrimulti_renown_today() };
    if (asked != undefined) out.q = __mistrimulti_renown_held(asked);
    return out;
}

function __mistrimulti_renown_names(list) {
    if (!is_array(list) || array_length(list) > MISTRIMULTI_RENOWN_ASK) return false;
    for (var i = 0; i < array_length(list); i++) if (!is_string(list[i]) || string_length(list[i]) > 64) return false;
    return true;
}

function __mistrimulti_renown_held(names) {
    var list = ARI.pending_renown_entries;
    var out = [];
    for (var i = 0; i < array_length(names); i++) {
        if (!mistrimulti_story_quest_paid(names[i])) continue;
        var waiting = false;
        for (var j = 0; j < list.count(); j++) {
            var e = list.get(j);
            if (is_struct(e) && e[$ "type"] == RenownEntryType.Quest && e[$ "quest_key"] == names[i]) waiting = true;
        }
        if (!waiting) array_push(out, names[i]);
    }
    return out;
}

// The funnel

function mistrimulti_renown_delta(value, ctx) {
    var r = __mistrimulti_runtime();
    try {
        if (!r.enabled || !is_real(value) || !is_struct(ctx) || ARI == undefined || ctx[$ "player"] != ARI) return undefined;
        if (r.character_pending) return undefined;
        var w = __mistrimulti_renown();
        if (!r.player_ready && (r.mode != "join" || w.known == undefined)) return undefined;
        var kind = __mistrimulti_renown_kind(__mistrimulti_renown_current(), value);
        if (kind == "carrier") return undefined;
        var d = floor(value);
        if (r.mode == "join") {
            if (kind == "gold" || kind == "story") {
                var today = __mistrimulti_renown_today();
                if (!r.player_ready || w.resync || w.ask != undefined || w.day == undefined || w.day >= today) return 0;
                w.early += d;
                w.early_day = today;
                return undefined;
            }
            if (d != 0) {
                d = max(-MISTRIMULTI_RENOWN_MAX_DELTA, min(d, MISTRIMULTI_RENOWN_MAX_DELTA));
                var last = array_length(w.queue) - 1;
                if (last >= 0 && __mistrimulti_renown_amount(w.queue[last] + d)) w.queue[last] = w.queue[last] + d;
                else if (last + 1 >= MISTRIMULTI_RENOWN_QUEUE) w.queue[last] = max(-MISTRIMULTI_RENOWN_MAX_DELTA, min(w.queue[last] + d, MISTRIMULTI_RENOWN_MAX_DELTA));
                else array_push(w.queue, d);
                __mistrimulti_renown_flush(w);
            }
            return undefined;
        }
        if (!__mistrimulti_renown_open(w)) return undefined;
        if (d != 0) {
            w.pool = __mistrimulti_renown_clamp(w.pool + d);
            w.dirty = true;
        }
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_renown", "mistrimulti", "A renown gain could not be shared: " + string(e));
    }
    return undefined;
}

// The rank reward chest

// The game puts what a full chest cannot hold among the town's lost items, and those belong to the host:
// a guest's chest grows instead, and is as small as it can be again when it is emptied
function mistrimulti_renown_level_gained(ctx) {
    var r = __mistrimulti_runtime();
    if (!r.enabled || r.mode != "join" || RENOWN_REWARD_INVENTORY == undefined) return;
    try { if (RENOWN_REWARD_INVENTORY.size() < MISTRIMULTI_RENOWN_CHEST_MOST) RENOWN_REWARD_INVENTORY.resize(MISTRIMULTI_RENOWN_CHEST_MOST); }
    catch (e) { mmapi_warn_rate_limited("mistrimulti_renown", "mistrimulti", "The rank reward chest could not grow: " + string(e)); }
}

function __mistrimulti_renown_chest_fit() {
    var chest = RENOWN_REWARD_INVENTORY;
    if (chest == undefined || chest.size() <= MISTRIMULTI_RENOWN_CHEST || ANCHOR.get_menu(Menu.RenownChest) != undefined) return;
    var used = 0;
    for (var i = 0; i < chest.size(); i++) {
        var slot = chest.slot(i);
        if (slot.count <= 0) continue;
        for (var j = 0; j < i && slot.count > 0; j++) {
            var n = min(slot.count, chest.slot(j).room_for_item(slot.item));
            if (n <= 0) continue;
            chest.slot(j).add(slot.item, n);
            slot.remove(n);
        }
    }
    for (var k = 0; k < chest.size(); k++) if (chest.slot(k).count > 0) used = k + 1;
    var size = max(MISTRIMULTI_RENOWN_CHEST, ((used + 3) div 4) * 4);
    if (size < chest.size()) chest.resize(size);
}

// Every game

function __mistrimulti_renown_target(w) {
    var r = __mistrimulti_runtime();
    if (r.mode == "host") return w.pool;
    if (w.known == undefined) return undefined;
    var sum = w.known + w.early;
    for (var i = 0; i < array_length(w.queue); i++) sum += w.queue[i];
    var ids = struct_get_names(w.pending);
    for (var j = 0; j < array_length(ids); j++) sum += w.pending[$ ids[j]];
    return __mistrimulti_renown_clamp(sum);
}

function __mistrimulti_renown_sync(w) {
    var r = __mistrimulti_runtime();
    if (ARI == undefined || !r.player_ready || r.character_pending) return;
    if (r.mode == "join" && (w.resync || w.ask != undefined)) return;
    var want = __mistrimulti_renown_target(w);
    if (want == undefined) return;
    var carried = __mistrimulti_renown_carried();
    if (r.mode == "join" && !w.based) {
        w.based = true;
        // A new character starts at the town's rank; one that left before the first gain is paid for what it missed
        if (ARI.renown == 0 && carried == 0 && r[$ "character_returned"] != true) {
            ARI.renown = want;
            return;
        }
    }
    var gap = want - (ARI.renown + carried);
    if (gap < 1) return;
    var list = ARI.pending_renown_entries;
    for (var i = list.count() - 1; i >= 0; i--) {
        var e = list.get(i);
        if (__mistrimulti_renown_is_carrier(e)) {
            e.gold = (renown_entry_value(e) + gap) * 100 - 50;
            return;
        }
    }
    var entry = RenownEntry.Gold(gap * 100 - 50);
    entry.mm_carrier = true;
    list.push(entry);
}

// Guest

function __mistrimulti_renown_flush(w) {
    var sent = 0;
    while (array_length(w.queue) > 0 && sent < MISTRIMULTI_RENOWN_SEND) {
        var rid = mistrimulti_event_request("renown_tx", { d: w.queue[0] });
        if (rid == undefined) return;
        w.pending[$ rid] = w.queue[0];
        array_delete(w.queue, 0, 1);
        sent++;
    }
    if (w.resync && array_length(w.queue) == 0 && sent < MISTRIMULTI_RENOWN_SEND) {
        var ask = mistrimulti_event_request("renown_tx", { d: 0 });
        if (ask != undefined) {
            w.pending[$ ask] = 0;
            w.ask = ask;
            w.resync = false;
        }
    }
}

function __mistrimulti_renown_check(w) {
    var list = ARI.pending_renown_entries;
    var names = [];
    var marked = [];
    for (var i = 0; i < list.count() && array_length(names) < MISTRIMULTI_RENOWN_ASK; i++) {
        var e = list.get(i);
        if (!is_struct(e) || e[$ "mm_asked"] == true || __mistrimulti_renown_kind(e, renown_entry_value(e)) != "story") continue;
        array_push(names, e.quest_key);
        array_push(marked, e);
    }
    if (array_length(names) == 0) return;
    var id = mistrimulti_event_request("renown_tx", { d: 0, q: names });
    if (id == undefined) return;
    for (var j = 0; j < array_length(marked); j++) marked[j].mm_asked = true;
    w.asks[$ id] = names;
}

function __mistrimulti_renown_checked(w, id, held) {
    var names = w.asks[$ id];
    if (names == undefined) return;
    struct_remove(w.asks, id);
    var list = ARI.pending_renown_entries;
    for (var i = list.count() - 1; i >= 0; i--) {
        var e = list.get(i);
        if (!is_struct(e) || e[$ "mm_asked"] != true || !array_contains(names, e[$ "quest_key"])) continue;
        if (held == undefined) e.mm_asked = false;
        else if (array_contains(held, e.quest_key)) list.remove(i);
    }
}

function __mistrimulti_renown_take(w, result) {
    if (is_struct(result) && result[$ "ok"] == true && __mistrimulti_renown_total(result[$ "p"])) __mistrimulti_renown_learn(w, result);
}

function __mistrimulti_renown_learn(w, data) {
    w.known = data.p;
    w.day = is_real(data[$ "n"]) ? data.n : undefined;
    if (w.day != undefined && w.early_day != undefined && w.day >= w.early_day) {
        w.early = 0;
        w.early_day = undefined;
    }
}

function mistrimulti_renown_tx_result(from, result, ctx) {
    if (__mistrimulti_runtime().mode != "join") return true;
    try {
        var w = __mistrimulti_renown();
        if (ctx.mine && struct_exists(w.pending, ctx.id)) struct_remove(w.pending, ctx.id);
        if (ctx.mine && ctx.id == w.ask) w.ask = undefined;
        if (ctx.mine) __mistrimulti_renown_checked(w, ctx.id, is_struct(result) && __mistrimulti_renown_names(result[$ "q"]) ? result.q : undefined);
        __mistrimulti_renown_take(w, result);
        __mistrimulti_renown_sync(w);
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_renown", "mistrimulti", "A renown answer could not be applied: " + string(e));
    }
    return true;
}

function mistrimulti_renown_tx_reply(from, result, ctx) {
    if (__mistrimulti_runtime().mode != "join") return true;
    try {
        var w = __mistrimulti_renown();
        if (struct_exists(w.pending, ctx.id)) struct_remove(w.pending, ctx.id);
        if (ctx.id == w.ask) w.ask = undefined;
        if (!is_struct(result)) w.resync = true;
        __mistrimulti_renown_checked(w, ctx.id, is_struct(result) && __mistrimulti_renown_names(result[$ "q"]) ? result.q : undefined);
        __mistrimulti_renown_sync(w);
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_renown", "mistrimulti", "A renown request could not be settled: " + string(e));
    }
    return true;
}

function mistrimulti_renown_state_event(from, data, ctx) {
    if (__mistrimulti_runtime().mode != "join" || from != 0) return true;
    try {
        var w = __mistrimulti_renown();
        if (is_struct(data) && __mistrimulti_renown_total(data[$ "p"])) {
            __mistrimulti_renown_learn(w, data);
            __mistrimulti_renown_sync(w);
        }
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_renown", "mistrimulti", "The renown total could not be applied: " + string(e));
    }
    return true;
}

function mistrimulti_renown_peer(slot, joined, stream) {
    var r = __mistrimulti_runtime();
    var w = __mistrimulti_renown();
    if (r.mode == "host") w.snaps[slot] = joined && slot != 0;
    else if (slot == 0 && joined) w.resync = true;
}

function mistrimulti_renown_gap(slot, base, expected) {
    if (slot == 0 && __mistrimulti_runtime().mode == "join") __mistrimulti_renown().resync = true;
}

// Tick, persistence, diagnostics

function mistrimulti_renown_tick() {
    var r = __mistrimulti_runtime();
    if (!r.enabled || ARI == undefined || !r.player_ready || r.character_pending) return;
    try {
        var w = __mistrimulti_renown();
        if (r.mode == "host") {
            if (!__mistrimulti_renown_open(w)) return;
            var today = __mistrimulti_renown_today();
            for (var slot = 1; slot < 8; slot++) {
                if (w.snaps[slot] && mistrimulti_event_emit("renown_state", { p: w.pool, n: today }, slot)) w.snaps[slot] = false;
            }
            if (w.dirty && (r.mask == 0 || mistrimulti_event_emit("renown_state", { p: w.pool, n: today }))) w.dirty = false;
        } else {
            __mistrimulti_renown_chest_fit();
            __mistrimulti_renown_flush(w);
            __mistrimulti_renown_check(w);
        }
        __mistrimulti_renown_sync(w);
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_renown", "mistrimulti", "Renown sync failed: " + string(e));
    }
}

function __mistrimulti_renown_commit_path(key) {
    return __mistrimulti_runtime().world_path + "/commits/" + key + ".renown.json";
}

function mistrimulti_renown_game_saving(ctx) {
    var r = __mistrimulti_runtime();
    if (!r.enabled || ARI == undefined) return;
    try {
        __mistrimulti_renown_strip();
        if (r.mode != "host" || !r.player_ready || r.world_path == "") return;
        var w = __mistrimulti_renown();
        if (!__mistrimulti_renown_open(w)) return;
        var key = mistrimulti_commit_key(ctx[$ "save_path"]);
        if (key == "") return;
        mistrimulti_commit_write(__mistrimulti_renown_commit_path(key), { v: 1, key: key, world: r.world_key,
            day: string(CALENDAR.time), renown: w.pool });
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_renown", "mistrimulti", "The shared renown could not be committed with the save: " + string(e));
    }
}

function mistrimulti_renown_game_loaded(ctx) {
    var r = __mistrimulti_runtime();
    if (r.mode == "join") return;
    r.renown_load_key = mistrimulti_commit_key(ctx[$ "save_path"]);
}

function __mistrimulti_renown_commit_pick(key) {
    var r = __mistrimulti_runtime();
    var path = __mistrimulti_renown_commit_path(key);
    for (var i = 0; i < 2; i++) {
        var file = path + (i == 0 ? "" : ".bak");
        if (!file_exists(file)) continue;
        var c = try_read_json_file(file);
        if (is_struct(c) && c[$ "v"] == 1 && c[$ "world"] == r.world_key && c[$ "day"] == string(CALENDAR.time)
            && __mistrimulti_renown_total(c[$ "renown"])) return c;
    }
    return undefined;
}

function mistrimulti_renown_debug() {
    var w = __mistrimulti_renown();
    return { pool: w.pool, known: w.known, day: w.day, early: w.early, queued: array_length(w.queue), pending: array_length(struct_get_names(w.pending)),
        renown: ARI == undefined ? undefined : ARI.renown, carried: ARI == undefined ? undefined : __mistrimulti_renown_carried() };
}
