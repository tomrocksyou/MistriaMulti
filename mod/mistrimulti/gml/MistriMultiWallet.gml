// Shared gold

#macro MISTRIMULTI_WALLET_MAX_DELTA 100000000
#macro MISTRIMULTI_WALLET_MAX_POOL 999999999
#macro MISTRIMULTI_WALLET_QUEUE 64
#macro MISTRIMULTI_WALLET_SEND 4
#macro MISTRIMULTI_WALLET_SOLD_CHUNK 96
#macro MISTRIMULTI_WALLET_SOLD_MAX 1000000

function mistrimulti_wallet_register_events() {
    mistrimulti_event_register("wallet_tx", { on_request: mistrimulti_wallet_tx_request, on_result: mistrimulti_wallet_tx_result,
        on_reply: mistrimulti_wallet_tx_reply });
    mistrimulti_event_register("wallet_state", { on_event: mistrimulti_wallet_state_event, on_peer: mistrimulti_wallet_peer,
        on_gap: mistrimulti_wallet_gap });
    mistrimulti_event_register("wallet_sold", { on_event: mistrimulti_wallet_sold_event });
}

function __mistrimulti_wallet() {
    var r = __mistrimulti_runtime();
    var w = r[$ "wallet"];
    if (!is_struct(w) || w.stream != r.ev.stream) {
        w = { stream: r.ev.stream, pool: undefined, debt: 0, dirty: false, snaps: array_create(8, false),
            known: undefined, queue: [], pending: {}, resync: false, eod_taken: false, sold_base: undefined, sold_send: [] };
        r.wallet = w;
    }
    return w;
}

function __mistrimulti_wallet_amount(d) {
    return is_real(d) && d == floor(d) && d >= -MISTRIMULTI_WALLET_MAX_DELTA && d <= MISTRIMULTI_WALLET_MAX_DELTA;
}

function __mistrimulti_wallet_balance(g) {
    return is_real(g) && g == floor(g) && g >= 0 && g <= MISTRIMULTI_WALLET_MAX_POOL;
}

// Host

function __mistrimulti_wallet_open(w) {
    var r = __mistrimulti_runtime();
    if (w.pool != undefined) return true;
    if (r.mode != "host" || ARI == undefined || !r.player_ready || r.world_path == "") return false;
    var pool = __mistrimulti_wallet_clamp(floor(ARI.get_gold()));
    var debt = 0;
    var key = r[$ "wallet_load_key"];
    r.wallet_load_key = "";
    if (is_string(key) && key != "") {
        var commit = __mistrimulti_wallet_commit_pick(key);
        if (commit != undefined) {
            pool = commit.gold;
            debt = commit.debt;
        }
    }
    w.pool = pool;
    w.debt = debt;
    w.dirty = true;
    return true;
}

function __mistrimulti_wallet_clamp(v) {
    return max(0, min(v, MISTRIMULTI_WALLET_MAX_POOL));
}

function __mistrimulti_wallet_apply(w, d) {
    if (d >= 0) {
        var pay = min(w.debt, d);
        w.debt -= pay;
        w.pool = __mistrimulti_wallet_clamp(w.pool + d - pay);
    } else {
        var take = min(w.pool, -d);
        w.pool -= take;
        w.debt = min(w.debt - d - take, MISTRIMULTI_WALLET_MAX_POOL);
    }
}

function mistrimulti_wallet_tx_request(from, data, ctx) {
    var r = __mistrimulti_runtime();
    if (r.mode != "host" || !is_struct(data) || !__mistrimulti_wallet_amount(data[$ "d"])) return { ok: false };
    var w = __mistrimulti_wallet();
    if (!__mistrimulti_wallet_open(w)) return false;
    __mistrimulti_wallet_apply(w, data.d);
    __mistrimulti_wallet_pull(w);
    return { ok: true, g: w.pool, s: w.debt };
}

// The funnel

function mistrimulti_wallet_gold_delta(value, ctx) {
    var r = __mistrimulti_runtime();
    try {
        if (!r.enabled || !is_real(value) || !is_struct(ctx) || ARI == undefined || ctx[$ "player"] != ARI) return undefined;
        if (r.character_pending) return undefined;
        var w = __mistrimulti_wallet();
        if (!r.player_ready && (r.mode != "join" || w.known == undefined)) return undefined;
        var gold = ARI.get_gold();
        var full = floor(gold + value) - gold;
        var eff = max(full + gold, 0) - gold;
        var sequence = ARI.end_of_day_sequence == true;
        var payout = sequence && !w.eod_taken;
        w.eod_taken = sequence;
        if (payout) __mistrimulti_wallet_count_sale(w, r.mode == "join");
        if (r.mode == "join") {
            if (payout) return 0;
            if (full != 0) {
                var last = array_length(w.queue) - 1;
                if (last + 1 >= MISTRIMULTI_WALLET_QUEUE) w.queue[last] = w.queue[last] + full;
                else array_push(w.queue, full);
                __mistrimulti_wallet_flush(w);
            }
            var want = __mistrimulti_wallet_expected(w);
            return want == undefined ? eff : want - gold;
        }
        if (!__mistrimulti_wallet_open(w)) return undefined;
        var before = w.pool;
        __mistrimulti_wallet_apply(w, full);
        w.dirty = true;
        return w.pool - before;
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_wallet", "mistrimulti", "A gold change could not be shared: " + string(e));
    }
    return undefined;
}

// Guest

function __mistrimulti_wallet_expected(w) {
    var r = __mistrimulti_runtime();
    if (r.mode == "host") return w.pool;
    if (w.known == undefined) return undefined;
    var sum = w.known - max(0, w.debt);
    for (var i = 0; i < array_length(w.queue); i++) sum += w.queue[i];
    var ids = struct_get_names(w.pending);
    for (var j = 0; j < array_length(ids); j++) sum += w.pending[$ ids[j]];
    return __mistrimulti_wallet_clamp(sum);
}

function __mistrimulti_wallet_pull(w) {
    var r = __mistrimulti_runtime();
    if (ARI == undefined || !r.player_ready || r.character_pending) return;
    var want = __mistrimulti_wallet_expected(w);
    if (want != undefined && ARI.get_gold() != want) ARI.set_gold(want);
}

function __mistrimulti_wallet_flush(w) {
    var sent = 0;
    while (array_length(w.queue) > 0 && sent < MISTRIMULTI_WALLET_SEND) {
        var d = max(-MISTRIMULTI_WALLET_MAX_DELTA, min(w.queue[0], MISTRIMULTI_WALLET_MAX_DELTA));
        var rid = mistrimulti_event_request("wallet_tx", { d: d });
        if (rid == undefined) return;
        w.pending[$ rid] = d;
        if (d == w.queue[0]) array_delete(w.queue, 0, 1);
        else w.queue[0] -= d;
        sent++;
    }
    if (w.resync && array_length(w.queue) == 0 && sent < MISTRIMULTI_WALLET_SEND) {
        var ask = mistrimulti_event_request("wallet_tx", { d: 0 });
        if (ask != undefined) {
            w.pending[$ ask] = 0;
            w.resync = false;
        }
    }
}

function __mistrimulti_wallet_take(w, result) {
    if (is_struct(result) && result[$ "ok"] == true && __mistrimulti_wallet_balance(result[$ "g"])) {
        w.known = result.g;
        w.debt = is_real(result[$ "s"]) ? result.s : 0;
    }
}

function mistrimulti_wallet_tx_result(from, result, ctx) {
    if (__mistrimulti_runtime().mode != "join") return true;
    try {
        var w = __mistrimulti_wallet();
        if (ctx.mine && struct_exists(w.pending, ctx.id)) struct_remove(w.pending, ctx.id);
        __mistrimulti_wallet_take(w, result);
        __mistrimulti_wallet_pull(w);
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_wallet", "mistrimulti", "A wallet answer could not be applied: " + string(e));
    }
    return true;
}

function mistrimulti_wallet_tx_reply(from, result, ctx) {
    if (__mistrimulti_runtime().mode != "join") return true;
    try {
        var w = __mistrimulti_wallet();
        if (struct_exists(w.pending, ctx.id)) struct_remove(w.pending, ctx.id);
        if (!is_struct(result)) w.resync = true;
        __mistrimulti_wallet_pull(w);
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_wallet", "mistrimulti", "A wallet request could not be settled: " + string(e));
    }
    return true;
}

function mistrimulti_wallet_state_event(from, data, ctx) {
    if (__mistrimulti_runtime().mode != "join" || from != 0) return true;
    try {
        var w = __mistrimulti_wallet();
        if (is_struct(data) && __mistrimulti_wallet_balance(data[$ "g"])) {
            w.known = data.g;
            w.debt = is_real(data[$ "s"]) ? data.s : 0;
            __mistrimulti_wallet_pull(w);
        }
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_wallet", "mistrimulti", "The wallet state could not be applied: " + string(e));
    }
    return true;
}

function mistrimulti_wallet_peer(slot, joined, stream) {
    var r = __mistrimulti_runtime();
    var w = __mistrimulti_wallet();
    if (r.mode == "host") w.snaps[slot] = joined && slot != 0;
    else if (slot == 0 && joined) w.resync = true;
}

function mistrimulti_wallet_gap(slot, base, expected) {
    if (slot == 0 && __mistrimulti_runtime().mode == "join") __mistrimulti_wallet().resync = true;
}

// What the bins sold

function __mistrimulti_wallet_sold_base(w) {
    if (ARI.end_of_day_sequence == true) return;
    if (ANCHOR.get_menu(Menu.Eod) == undefined || !is_array(ARI[$ "items_sold"])) {
        w.sold_base = undefined;
        return;
    }
    if (w.sold_base != undefined) return;
    var n = array_length(ARI.items_sold);
    w.sold_base = array_create(n, 0);
    for (var i = 0; i < n; i++) w.sold_base[i] = ARI.items_sold[i];
}

function __mistrimulti_wallet_count_sale(w, guest) {
    var base = w.sold_base;
    w.sold_base = undefined;
    if (!is_array(base) || !is_array(ARI[$ "items_sold"]) || array_length(base) != array_length(ARI.items_sold)) return;
    for (var i = 0; i < array_length(base); i++) {
        var d = ARI.items_sold[i] - base[i];
        if (d <= 0) continue;
        if (guest) ARI.items_sold[i] = base[i];
        else array_push(w.sold_send, [item_id_to_string(i), d]);
    }
}

function __mistrimulti_wallet_sold_flush(w) {
    var r = __mistrimulti_runtime();
    if (r.mask == 0) w.sold_send = [];
    while (array_length(w.sold_send) > 0) {
        var n = min(array_length(w.sold_send), MISTRIMULTI_WALLET_SOLD_CHUNK);
        var part = [];
        for (var i = 0; i < n; i++) array_push(part, w.sold_send[i]);
        if (!mistrimulti_event_emit("wallet_sold", { s: part })) return;
        array_delete(w.sold_send, 0, n);
    }
}

function mistrimulti_wallet_sold_event(from, data, ctx) {
    var r = __mistrimulti_runtime();
    if (r.mode != "join" || from != 0 || ARI == undefined || !is_struct(data) || !is_array(data[$ "s"])) return true;
    try {
        var w = __mistrimulti_wallet();
        var sold = ARI[$ "items_sold"];
        if (!is_array(sold) || array_length(data.s) > MISTRIMULTI_WALLET_SOLD_CHUNK) return true;
        for (var i = 0; i < array_length(data.s); i++) {
            var e = data.s[i];
            if (!is_array(e) || array_length(e) != 2 || !is_string(e[0]) || string_length(e[0]) > 64) continue;
            var n = e[1];
            if (!is_real(n) || n != floor(n) || n < 1 || n > MISTRIMULTI_WALLET_SOLD_MAX) continue;
            var id = try_string_to_item_id(e[0]);
            if (id == undefined || id < 0 || id >= array_length(sold)) continue;
            sold[id] += n;
            if (is_array(w.sold_base) && id < array_length(w.sold_base)) w.sold_base[id] += n;
        }
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_wallet", "mistrimulti", "The shipping count could not be applied: " + string(e));
    }
    return true;
}

// Story letters with gold

function __mistrimulti_wallet_story_letter(letter) {
    var needs = letter[$ "requirements"];
    if (!is_array(needs) || array_length(needs) <= Requirement.CompletedQuest) return false;
    var done = needs[Requirement.CompletedQuest];
    if (!is_array(done)) return false;
    for (var i = 0; i < array_length(done); i++) {
        var quest = is_array(done[i]) && array_length(done[i]) > 0 ? QUESTS.get(done[i][0]) : undefined;
        if (quest != undefined && quest.category == QuestCategory.Story) return true;
    }
    return false;
}

function mistrimulti_wallet_letter_purses() {
    var r = __mistrimulti_runtime();
    var g = global[$ "__mistrimulti_letter_purses"];
    if (!is_struct(g)) {
        if (LETTERS == undefined || QUESTS == undefined) return;
        g = { guest: false, purses: [] };
        var names = LETTERS.keys();
        for (var i = 0; i < array_length(names); i++) {
            var letter = LETTERS.get(names[i]);
            if (!is_struct(letter) || letter[$ "items"] == undefined || !__mistrimulti_wallet_story_letter(letter)) continue;
            for (var j = 0; j < letter.items.count(); j++) {
                var item = letter.items.get(j)[$ "item"];
                if (is_struct(item) && is_real(item[$ "gold_to_gain"]) && item.gold_to_gain > 0) array_push(g.purses, { item: item, gold: item.gold_to_gain });
            }
        }
        global.__mistrimulti_letter_purses = g;
    }
    var guest = r.enabled && r.mode == "join";
    if (g.guest == guest) return;
    g.guest = guest;
    for (var k = 0; k < array_length(g.purses); k++) g.purses[k].item.gold_to_gain = guest ? 0 : g.purses[k].gold;
}

// Tick, persistence, diagnostics

function mistrimulti_wallet_tick() {
    var r = __mistrimulti_runtime();
    try { mistrimulti_wallet_letter_purses(); }
    catch (e) { mmapi_warn_rate_limited("mistrimulti_wallet_letters", "mistrimulti", "Story letter gold could not be checked: " + string(e)); }
    if (r.enabled && ARI != undefined && (r.mode == "host" || r.mode == "join")) {
        try { __mistrimulti_wallet_sold_base(__mistrimulti_wallet()); }
        catch (e) { mmapi_warn_rate_limited("mistrimulti_wallet", "mistrimulti", "The shipping count could not be kept: " + string(e)); }
    }
    if (!r.enabled || ARI == undefined || !r.player_ready || r.character_pending) return;
    try {
        var w = __mistrimulti_wallet();
        if (ARI.end_of_day_sequence != true) w.eod_taken = false;
        if (r.mode == "host") {
            if (!__mistrimulti_wallet_open(w)) return;
            for (var slot = 1; slot < 8; slot++) {
                if (w.snaps[slot] && mistrimulti_event_emit("wallet_state", { g: w.pool, s: w.debt }, slot)) w.snaps[slot] = false;
            }
            if (w.dirty && (r.mask == 0 || mistrimulti_event_emit("wallet_state", { g: w.pool, s: w.debt }))) w.dirty = false;
            __mistrimulti_wallet_sold_flush(w);
        } else {
            __mistrimulti_wallet_flush(w);
        }
        __mistrimulti_wallet_pull(w);
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_wallet", "mistrimulti", "Wallet sync failed: " + string(e));
    }
}

function __mistrimulti_wallet_commit_path(key) {
    return __mistrimulti_runtime().world_path + "/commits/" + key + ".wallet.json";
}

function mistrimulti_wallet_game_saving(ctx) {
    var r = __mistrimulti_runtime();
    if (!r.enabled || r.mode != "host" || !r.player_ready || r.world_path == "") return;
    try {
        var w = __mistrimulti_wallet();
        if (!__mistrimulti_wallet_open(w)) return;
        __mistrimulti_wallet_pull(w);
        var key = mistrimulti_commit_key(ctx[$ "save_path"]);
        if (key == "") return;
        mistrimulti_commit_write(__mistrimulti_wallet_commit_path(key), { v: 1, key: key, world: r.world_key,
            day: string(CALENDAR.time), gold: w.pool, debt: w.debt });
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_wallet", "mistrimulti", "The shared gold could not be committed with the save: " + string(e));
    }
}

function mistrimulti_wallet_game_loaded(ctx) {
    var r = __mistrimulti_runtime();
    if (r.mode == "join") return;
    r.wallet_load_key = mistrimulti_commit_key(ctx[$ "save_path"]);
}

function __mistrimulti_wallet_commit_pick(key) {
    var r = __mistrimulti_runtime();
    var path = __mistrimulti_wallet_commit_path(key);
    for (var i = 0; i < 2; i++) {
        var file = path + (i == 0 ? "" : ".bak");
        if (!file_exists(file)) continue;
        var c = try_read_json_file(file);
        if (is_struct(c) && c[$ "v"] == 1 && c[$ "world"] == r.world_key && c[$ "day"] == string(CALENDAR.time)
            && __mistrimulti_wallet_balance(c[$ "gold"]) && __mistrimulti_wallet_balance(c[$ "debt"])) return c;
    }
    return undefined;
}

function mistrimulti_wallet_debug() {
    var w = __mistrimulti_wallet();
    return { pool: w.pool, debt: w.debt, known: w.known, queued: array_length(w.queue),
        pending: array_length(struct_get_names(w.pending)), gold: ARI == undefined ? undefined : ARI.get_gold() };
}
