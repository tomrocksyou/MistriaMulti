// Request board

#macro MISTRIMULTI_RB_MAX 64
#macro MISTRIMULTI_RB_NAME 128
#macro MISTRIMULTI_RB_LEDGER 2048
#macro MISTRIMULTI_RB_FACT "mm_board_taken"

function mistrimulti_requests_register_events() {
    mistrimulti_event_register("rb_take", { on_request: mistrimulti_requests_take_request, on_result: mistrimulti_requests_take_result,
        on_reply: mistrimulti_requests_take_reply });
    mistrimulti_event_register("rb_state", { on_event: mistrimulti_requests_state_event, on_peer: mistrimulti_requests_peer,
        on_gap: mistrimulti_requests_gap });
}

function mistrimulti_requests_register_hooks() {
    mmapi_filter("request_board.fetch_pool", mistrimulti_requests_fetch_pool);
    mmapi_on("request_board.fetch_pool_ready", mistrimulti_requests_pool_ready);
}

function __mistrimulti_rb() {
    var r = __mistrimulti_runtime();
    var b = r[$ "requests"];
    if (!is_struct(b) || b.stream != r.ev.stream) {
        b = { stream: r.ev.stream, board: undefined, v: 0, src: "", list: undefined, shown: [], ledger: undefined,
            pending: {}, asks: {}, snaps: array_create(8, false), dirty: false, resync: false, refused: 0, hearts: undefined, lent: [] };
        r.requests = b;
    }
    return b;
}

// Small helpers

function __mistrimulti_rb_name(q) {
    return is_string(q) && string_length(q) > 0 && string_length(q) <= MISTRIMULTI_RB_NAME;
}

function __mistrimulti_rb_board_valid(arr) {
    if (!is_array(arr) || array_length(arr) > MISTRIMULTI_RB_MAX) return false;
    for (var i = 0; i < array_length(arr); i++) if (!__mistrimulti_rb_name(arr[i])) return false;
    return true;
}

function __mistrimulti_rb_index(arr, q) {
    for (var i = 0; i < array_length(arr); i++) if (arr[i] == q) return i;
    return -1;
}

function __mistrimulti_rb_copy(arr) {
    var out = [];
    for (var i = 0; i < array_length(arr); i++) array_push(out, arr[i]);
    return out;
}

function __mistrimulti_rb_same(a, b) {
    if (array_length(a) != array_length(b)) return false;
    for (var i = 0; i < array_length(a); i++) if (a[i] != b[i]) return false;
    return true;
}

function __mistrimulti_rb_names(list) {
    var out = [];
    if (list == undefined) return out;
    var n = list.count();
    for (var i = 0; i < n; i++) {
        var q = list.get(i);
        if (__mistrimulti_rb_name(q)) array_push(out, q);
    }
    return out;
}

function __mistrimulti_rb_write(list, names) {
    list.clear();
    for (var i = 0; i < array_length(names); i++) list.push(names[i]);
}

function __mistrimulti_rb_menu_open() {
    try { return ANCHOR.get_menu(Menu.QuestLog) != undefined; }
    catch (e) {
        mmapi_warn_rate_limited("mistrimulti_requests_menu", "mistrimulti", "The quest log menu could not be checked: " + string(e));
        return true;
    }
}

function __mistrimulti_rb_takeable(q) {
    return __mistrimulti_rb_name(q) && mistrimulti_progress_quest_personal(q) && !__mistrimulti_rb_heart(q);
}

function __mistrimulti_rb_heart(q) {
    var quest = QUESTS.get(q);
    return quest != undefined && quest.category == QuestCategory.Heart;
}

function __mistrimulti_rb_heart_entries(b) {
    if (b.hearts != undefined) return b.hearts;
    var out = [];
    if (REQUEST_BOARD_ENTRIES != undefined) {
        var keys = REQUEST_BOARD_ENTRIES.keys();
        for (var i = 0; i < array_length(keys); i++) {
            var q = keys[i];
            if (!__mistrimulti_rb_name(q) || !__mistrimulti_rb_heart(q)) continue;
            var entry = REQUEST_BOARD_ENTRIES.get(q);
            if (entry != undefined && entry[$ "randomly_selected"] != true) array_push(out, q);
        }
    }
    b.hearts = out;
    return out;
}

function __mistrimulti_rb_own_hearts(b) {
    var out = [];
    var hearts = __mistrimulti_rb_heart_entries(b);
    for (var i = 0; i < array_length(hearts); i++) {
        var q = hearts[i];
        if (__mistrimulti_rb_active(q) || __mistrimulti_rb_done(q)) continue;
        var needs = REQUEST_BOARD_ENTRIES.get(q).requirements;
        if (needs == undefined || requirements_pass(needs)) array_push(out, q);
    }
    return out;
}

function __mistrimulti_rb_active(q) {
    return QUEST_LOG.active.contains_key(q);
}

function __mistrimulti_rb_done(q) {
    return QUEST_LOG.completed.contains(q);
}

function __mistrimulti_rb_crown(q) {
    if (!is_array(CROWN_QUESTS)) return false;
    for (var i = 0; i < array_length(CROWN_QUESTS); i++) if (CROWN_QUESTS[i].quest == q) return true;
    return false;
}

function __mistrimulti_rb_notify(text) {
    try { create_notification(ANCHOR.wrap_for_local(text)); } catch (e) { }
}

// Host

function __mistrimulti_rb_ledger(b) {
    if (b.ledger != undefined) return b.ledger;
    var ledger = {};
    var text = T2R.read(MISTRIMULTI_RB_FACT);
    if (is_string(text)) {
        var data = undefined;
        try { data = json_parse(text); }
        catch (e) { data = undefined; }
        if (is_struct(data)) {
            var names = struct_get_names(data);
            for (var i = 0; i < array_length(names) && i < MISTRIMULTI_RB_LEDGER; i++) {
                if (__mistrimulti_rb_name(names[i]) && mistrimulti_valid_uid(data[$ names[i]])) ledger[$ names[i]] = data[$ names[i]];
            }
        }
    }
    b.ledger = ledger;
    return ledger;
}

function __mistrimulti_rb_ledger_set(b, q, uid) {
    var ledger = __mistrimulti_rb_ledger(b);
    if (ledger[$ q] == uid) return;
    if (array_length(struct_get_names(ledger)) >= MISTRIMULTI_RB_LEDGER) {
        mmapi_warn_rate_limited("mistrimulti_requests_ledger", "mistrimulti", "The request board ledger is full; a taken request is not recorded.");
        return;
    }
    ledger[$ q] = uid;
    T2R.write(MISTRIMULTI_RB_FACT, json_stringify(ledger));
}

function __mistrimulti_rb_held(b, done = undefined) {
    var r = __mistrimulti_runtime();
    var held = {};
    var ledger = __mistrimulti_rb_ledger(b);
    var names = struct_get_names(ledger);
    for (var i = 0; i < array_length(names); i++) held[$ names[i]] = true;
    names = QUEST_LOG.active.keys();
    for (var i = 0; i < array_length(names); i++) held[$ names[i]] = true;
    names = QUEST_LOG.completed.keys();
    for (var i = 0; i < array_length(names); i++) held[$ names[i]] = true;
    var members = is_struct(r[$ "progress_members"]) ? struct_get_names(r.progress_members) : [];
    for (var m = 0; m < array_length(members) && m < 256; m++) {
        if (members[m] == r.uid) continue;
        var saved = undefined;
        try { saved = mistrimulti_progress_load(members[m]); }
        catch (e) { saved = undefined; }
        if (saved == undefined) continue;
        var quests = saved.data.sections[$ "quests"];
        if (!is_struct(quests)) continue;
        var active = quests[$ "active"];
        if (is_array(active)) for (var j = 0; j < array_length(active); j++) if (is_struct(active[j]) && __mistrimulti_rb_name(active[j][$ "name"])) held[$ active[j].name] = true;
        var finished = quests[$ "done"];
        if (is_array(finished)) {
            for (var j = 0; j < array_length(finished); j++) {
                if (!__mistrimulti_rb_name(finished[j])) continue;
                held[$ finished[j]] = true;
                if (done != undefined) done[$ finished[j]] = true;
            }
        }
    }
    return held;
}

function __mistrimulti_rb_crown_offer(held) {
    if (!is_array(CROWN_QUESTS) || !ARI.ready_for_crown_quest()) return undefined;
    var last = -1;
    for (var i = array_length(CROWN_QUESTS) - 1; i >= 0; i--) {
        if (held[$ CROWN_QUESTS[i].quest] == true) { last = i; break; }
    }
    if (last + 1 >= array_length(CROWN_QUESTS)) return undefined;
    var offer = CROWN_QUESTS[last + 1];
    if (held[$ offer.quest] == true) return undefined;
    var needs = offer[$ "requirements"];
    if (needs != undefined && !requirements_pass(needs)) return undefined;
    return offer.quest;
}

function __mistrimulti_rb_filter(b, names) {
    var held = __mistrimulti_rb_held(b);
    var out = [];
    var crown = false;
    for (var i = 0; i < array_length(names); i++) {
        var q = names[i];
        if (held[$ q] == true || __mistrimulti_rb_index(out, q) >= 0 || array_length(out) >= MISTRIMULTI_RB_MAX) continue;
        if (__mistrimulti_rb_heart(q)) continue;
        if (__mistrimulti_rb_crown(q)) crown = true;
        array_push(out, q);
    }
    if (!crown) {
        var offer = __mistrimulti_rb_crown_offer(held);
        if (offer != undefined && array_length(out) < MISTRIMULTI_RB_MAX) array_insert(out, 0, offer);
    }
    return out;
}

function mistrimulti_requests_fetch_pool(value, ctx) {
    var r = __mistrimulti_runtime();
    try {
        if (!r.enabled || r.mode != "host" || !is_struct(value) || ARI == undefined || !r.player_ready) return undefined;
        var pool = value[$ "random_pool"];
        if (pool == undefined) return undefined;
        var b = __mistrimulti_rb();
        var done = {};
        var held = __mistrimulti_rb_held(b, done);
        var kept = [];
        var names = __mistrimulti_rb_names(pool);
        for (var i = 0; i < array_length(names); i++) if (held[$ names[i]] != true) array_push(kept, names[i]);
        value.random_pool = ListFromArray(kept);
        __mistrimulti_rb_lend(b, done);
        return value;
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_requests_pool", "mistrimulti", "The request pool could not be filtered: " + string(e));
    }
    return undefined;
}

function __mistrimulti_rb_lend(b, done) {
    __mistrimulti_rb_unlend(b);
    var names = struct_get_names(done);
    for (var i = 0; i < array_length(names); i++) {
        var q = names[i];
        if (!__mistrimulti_rb_takeable(q) || QUEST_LOG.completed.contains(q)) continue;
        QUEST_LOG.completed.insert(q);
        array_push(b.lent, q);
    }
}

function __mistrimulti_rb_unlend(b) {
    for (var i = 0; i < array_length(b.lent); i++) QUEST_LOG.completed.remove(b.lent[i]);
    b.lent = [];
}

function mistrimulti_requests_pool_ready(ctx) {
    var r = __mistrimulti_runtime();
    var b = r[$ "requests"];
    if (!is_struct(b) || !is_array(b[$ "lent"]) || array_length(b.lent) == 0) return;
    try { __mistrimulti_rb_unlend(b); }
    catch (e) { mmapi_warn_rate_limited("mistrimulti_requests_lent", "mistrimulti", "The day's request pick could not be closed: " + string(e)); }
}

// Host

function __mistrimulti_rb_record_take(uid, q) {
    try {
        var saved = mistrimulti_progress_load(uid);
        if (saved == undefined) return;
        var quests = saved.data.sections[$ "quests"];
        if (!is_struct(quests) || !is_array(quests[$ "active"]) || !is_array(quests[$ "done"])) return;
        if (__mistrimulti_rb_index(quests.done, q) >= 0) return;
        for (var i = 0; i < array_length(quests.active); i++) if (is_struct(quests.active[i]) && quests.active[i][$ "name"] == q) return;
        array_push(quests.active, { name: q, task: 0, board: {} });
        mistrimulti_progress_store(uid, saved.revision, saved.data);
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_requests_record", "mistrimulti", "A taken request could not be added to the player's record: " + string(e));
    }
}

function __mistrimulti_rb_state(b) {
    return { s: b.src, v: b.v, b: __mistrimulti_rb_copy(b.board) };
}

function mistrimulti_requests_take_request(from, data, ctx) {
    var r = __mistrimulti_runtime();
    if (r.mode != "host") return { ok: false };
    var b = __mistrimulti_rb();
    if (!__mistrimulti_rb_open(b)) return false;
    var q = is_struct(data) ? data[$ "q"] : undefined;
    var out = __mistrimulti_rb_state(b);
    out.ok = false;
    out.q = "";
    out.by = "";
    if (is_string(q) && q == "") { out.ok = true; return out; }
    if (!__mistrimulti_rb_takeable(q)) return out;
    out.q = q;
    var uid = mistrimulti_peer_uid(from);
    if (!mistrimulti_valid_uid(uid)) return out;
    var ledger = __mistrimulti_rb_ledger(b);
    var at = __mistrimulti_rb_index(b.board, q);
    var granted = at >= 0 || ledger[$ q] == uid;
    if (at >= 0) {
        array_delete(b.board, at, 1);
        b.v++;
        __mistrimulti_rb_ledger_set(b, q, uid);
        if (from != 0) {
            __mistrimulti_rb_record_take(uid, q);
            if (__mistrimulti_rb_crown(q)) ARI.crown_cooldown = 7;
        }
        out = __mistrimulti_rb_state(b);
    }
    out.q = q;
    out.by = granted ? uid : (ledger[$ q] ?? "");
    out.ok = granted;
    return out;
}

function __mistrimulti_rb_open(b) {
    var r = __mistrimulti_runtime();
    if (b.board != undefined) return true;
    if (r.mode != "host" || ARI == undefined || !r.player_ready || REQUEST_BOARD == undefined || QUEST_LOG == undefined) return false;
    __mistrimulti_rb_ledger(b);
    b.src = b.stream;
    b.board = __mistrimulti_rb_filter(b, __mistrimulti_rb_names(REQUEST_BOARD));
    b.list = REQUEST_BOARD;
    b.v++;
    b.dirty = true;
    return true;
}

// Every game

function __mistrimulti_rb_take_state(b, data) {
    if (!is_struct(data) || !is_string(data[$ "s"]) || !is_real(data[$ "v"]) || data.v != floor(data.v) || data.v < 0) return false;
    if (!__mistrimulti_rb_board_valid(data[$ "b"])) return false;
    if (data.s == b.src && data.v <= b.v) return false;
    b.src = data.s;
    b.v = data.v;
    b.board = __mistrimulti_rb_copy(data.b);
    return true;
}

function mistrimulti_requests_take_result(from, result, ctx) {
    if (__mistrimulti_runtime().mode != "join") return true;
    try { __mistrimulti_rb_take_state(__mistrimulti_rb(), result); }
    catch (e) { mmapi_warn_rate_limited("mistrimulti_requests", "mistrimulti", "A request board answer could not be applied: " + string(e)); }
    return true;
}

function __mistrimulti_rb_give_back(b, q) {
    if (!__mistrimulti_rb_active(q)) {
        if (__mistrimulti_rb_done(q)) {
            mmapi_warn_rate_limited("mistrimulti_requests_done", "mistrimulti", "Request " + q + " was taken by another player but is already completed here; it is kept.");
        }
        return;
    }
    QUEST_LOG.active.remove(q);
    T2R.write("quest_" + q + "_in_progress", false);
    T2R.write("quest_" + q + "_complete", false);
    b.refused++;
    __mistrimulti_rb_notify("Another player took this request first.");
}

function mistrimulti_requests_take_reply(from, result, ctx) {
    try {
        var b = __mistrimulti_rb();
        var q = b.asks[$ ctx.id];
        if (q != undefined) struct_remove(b.asks, ctx.id);
        if (!is_struct(result)) {
            if (q == undefined || q == "") b.resync = true;
            else if (b.pending[$ q] == ctx.id) b.pending[$ q] = "";
            return true;
        }
        if (__mistrimulti_runtime().mode == "join") __mistrimulti_rb_take_state(b, result);
        if (q == undefined || q == "" || b.pending[$ q] != ctx.id) return true;
        struct_remove(b.pending, q);
        if (result[$ "ok"] != true) __mistrimulti_rb_give_back(b, q);
        var at = __mistrimulti_rb_index(b.shown, q);
        if (at >= 0) array_delete(b.shown, at, 1);
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_requests", "mistrimulti", "A request board claim could not be settled: " + string(e));
    }
    return true;
}

function mistrimulti_requests_state_event(from, data, ctx) {
    if (__mistrimulti_runtime().mode != "join" || from != 0) return true;
    try { __mistrimulti_rb_take_state(__mistrimulti_rb(), data); }
    catch (e) { mmapi_warn_rate_limited("mistrimulti_requests", "mistrimulti", "The request board could not be applied: " + string(e)); }
    return true;
}

function mistrimulti_requests_peer(slot, joined, stream) {
    var r = __mistrimulti_runtime();
    var b = __mistrimulti_rb();
    if (r.mode == "host") b.snaps[slot] = joined && slot != 0;
    else if (slot == 0 && joined) b.resync = true;
}

function mistrimulti_requests_gap(slot, base, expected) {
    if (slot == 0 && __mistrimulti_runtime().mode == "join") __mistrimulti_rb().resync = true;
}

// Tick

function __mistrimulti_rb_ask(b, q) {
    var rid = mistrimulti_event_request("rb_take", { q: q });
    if (rid == undefined) return false;
    b.asks[$ rid] = q;
    if (q != "") b.pending[$ q] = rid;
    return true;
}

function __mistrimulti_rb_detect(b) {
    var r = __mistrimulti_runtime();
    var seen = __mistrimulti_rb_copy(b.shown);
    for (var i = 0; i < array_length(b.board); i++) if (__mistrimulti_rb_index(seen, b.board[i]) < 0) array_push(seen, b.board[i]);
    for (var i = 0; i < array_length(seen); i++) {
        var q = seen[i];
        if (!__mistrimulti_rb_active(q) || struct_exists(b.pending, q)) continue;
        if (!__mistrimulti_rb_takeable(q)) {
            if (r.mode == "host") {
                var at = __mistrimulti_rb_index(b.board, q);
                if (at >= 0) { array_delete(b.board, at, 1); b.v++; b.dirty = true; }
            }
            continue;
        }
        if (r.mode == "host") {
            var ledger = __mistrimulti_rb_ledger(b);
            if (ledger[$ q] == r.uid && __mistrimulti_rb_index(b.board, q) < 0) continue;
        }
        b.pending[$ q] = "";
    }
    var names = struct_get_names(b.pending);
    for (var i = 0; i < array_length(names); i++) {
        var q = names[i];
        if (b.pending[$ q] != "") continue;
        if (!__mistrimulti_rb_active(q)) { struct_remove(b.pending, q); continue; }
        if (!__mistrimulti_rb_ask(b, q)) return;
    }
}

function __mistrimulti_rb_display(b) {
    var out = [];
    for (var i = 0; i < array_length(b.board); i++) {
        var q = b.board[i];
        if (!__mistrimulti_rb_active(q) && !__mistrimulti_rb_done(q) && !__mistrimulti_rb_heart(q)) array_push(out, q);
    }
    var at = 0;
    while (at < array_length(out) && __mistrimulti_rb_crown(out[at])) at++;
    var own = __mistrimulti_rb_own_hearts(b);
    for (var i = 0; i < array_length(own) && array_length(out) < MISTRIMULTI_RB_MAX; i++) {
        if (__mistrimulti_rb_index(out, own[i]) >= 0) continue;
        array_insert(out, at, own[i]);
        at++;
    }
    return out;
}

function mistrimulti_requests_tick() {
    var r = __mistrimulti_runtime();
    if (!r.enabled || ARI == undefined || !r.player_ready || r.character_pending || QUEST_LOG == undefined || REQUEST_BOARD == undefined) return;
    try {
        mistrimulti_requests_pool_ready(undefined);
        var b = __mistrimulti_rb();
        var menu = __mistrimulti_rb_menu_open();
        if (r.mode == "host") {
            if (!__mistrimulti_rb_open(b)) return;
            if (REQUEST_BOARD != b.list && !menu) {
                b.board = __mistrimulti_rb_filter(b, __mistrimulti_rb_names(REQUEST_BOARD));
                b.list = REQUEST_BOARD;
                b.shown = [];
                b.v++;
                b.dirty = true;
            }
        } else {
            if (b.resync && __mistrimulti_rb_ask(b, "")) b.resync = false;
            if (b.board == undefined) {
                if (!menu && REQUEST_BOARD.count() > 0) REQUEST_BOARD.clear();
                b.shown = [];
                return;
            }
        }
        __mistrimulti_rb_detect(b);
        if (!menu) {
            var show = __mistrimulti_rb_display(b);
            if (!__mistrimulti_rb_same(__mistrimulti_rb_names(REQUEST_BOARD), show)) __mistrimulti_rb_write(REQUEST_BOARD, show);
            if (r.mode == "host") b.list = REQUEST_BOARD;
            b.shown = show;
        }
        if (r.mode == "host") {
            for (var slot = 1; slot < 8; slot++) {
                if (b.snaps[slot] && mistrimulti_event_emit("rb_state", __mistrimulti_rb_state(b), slot)) b.snaps[slot] = false;
            }
            if (b.dirty && (r.mask == 0 || mistrimulti_event_emit("rb_state", __mistrimulti_rb_state(b)))) b.dirty = false;
        }
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_requests", "mistrimulti", "Request board sync failed: " + string(e));
    }
}

function mistrimulti_requests_debug() {
    var b = __mistrimulti_rb();
    return { board: b.board, v: b.v, src: b.src, shown: b.shown, pending: struct_get_names(b.pending), refused: b.refused,
        ledger: b.ledger == undefined ? undefined : array_length(struct_get_names(b.ledger)) };
}
