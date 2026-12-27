// MistriaMulti seal tablets: the offerings to the seal tablets (SEAL_INVENTORIES, world state in the host's save) belong to the
// host. Protocol, assumptions and the in-game checklist: docs/SYNC-SEALS.md.
//
// A guest's Offer button runs obj_seal_tablet.complete_donation, which this file replaces on the tablet instance the moment the
// player presses on the tablet (input.take_press). The replacement puts the staged items back into the player's inventory and
// sends one seal_offer request with a key chosen by the guest. The host takes what each slot still needs, once per key (a ledger
// committed with the host's save), and answers with what it took and the state of every tablet. The guest pays exactly that, by
// difference with what it already paid for that key, so an answer that comes twice never charges twice and a host that went back
// to an older save gives back what it no longer has.
//
// Finishing a tablet is level-triggered: while a tablet is full and the host's quest is still at the tablet's donation stage, the
// host grants `done` to one player at a time (the grant ends when that player leaves, restarts or does not finish within five
// minutes). That player's game runs the game's own ending: the scene and the quest step, or for the priestess's tablet the quest
// step and her key at the player's feet. The story package (MistriMultiStory.gml) then shares the step with every game, as it does
// for any story step. The host's own offerings are the game's own; it only stays out of a tablet another player is finishing.
//
// Kinds: seal_offer (request), seal_state (host event, to everybody or to one joining guest), seal_resync (guest -> host).
// A state is one array per seal: [[item id name, count], ...] in slot order.

#macro MISTRIMULTI_SEALS_ITEMS 8          // distinct items in one offer (the tablet's staging inventory has 4 slots)
#macro MISTRIMULTI_SEALS_COUNT 999
#macro MISTRIMULTI_SEALS_LEDGER 512       // host: offers remembered (and committed with the save)
#macro MISTRIMULTI_SEALS_KEEP 64          // guest: paid offers kept to check against a restarted host
#macro MISTRIMULTI_SEALS_RETRY 200        // feature ticks (20 Hz): ask the host for its tablets again after 10 s
#macro MISTRIMULTI_SEALS_PUBLISH 10       // feature ticks between two checks of the host's tablets
#macro MISTRIMULTI_SEALS_GRANT 6000       // feature ticks (5 min) a player has to finish a tablet
#macro MISTRIMULTI_SEALS_REFIRE 2400      // feature ticks (2 min) before a player's game may start a tablet's ending again

function __mistrimulti_seals() {
    var r = __mistrimulti_runtime();
    var sl = r[$ "seals"];
    if (!is_struct(sl) || sl.stream != r.ev.stream) {
        sl = { stream: r.ev.stream, ticks: 0, synced: false, hs: "", known: "", want_at: -100000, offers: [], next: 0,
            nonce: string(r[$ "epoch"]) + "-" + string(get_timer()), fired: {}, sent: "", snaps: [], led: {}, order: [],
            grant: {}, opened: false, info: {},
            stats: { offers: 0, replays: 0, refused: 0, done: 0, paid: 0, refunded: 0, short: 0, rejected: 0 } };
        r.seals = sl;
    }
    return sl;
}

function mistrimulti_seals_debug() {
    var sl = __mistrimulti_seals();
    return { synced: sl.synced, offers: array_length(sl.offers), ledger: array_length(sl.order), grants: json_stringify(sl.grant),
        known: sl.known, sent: sl.sent, stats: sl.stats };
}

// ---- registration ----------------------------------------------------------------------------------------------------------

function mistrimulti_seals_register_events() {
    mistrimulti_event_register("seal_offer", { on_request: mistrimulti_seals_request, on_result: mistrimulti_seals_result,
        on_reply: mistrimulti_seals_reply });
    // on_peer runs once per registered function: it lives on this kind only.
    mistrimulti_event_register("seal_state", { on_event: mistrimulti_seals_state_event, on_peer: mistrimulti_seals_peer });
    mistrimulti_event_register("seal_resync", { on_event: mistrimulti_seals_resync_event });
}

function mistrimulti_seals_register_hooks() {
    mmapi_guard("input.take_press", mistrimulti_seals_press);
    mmapi_on("save.game_saving", mistrimulti_seals_game_saving);
    mmapi_on("save.game_loaded", mistrimulti_seals_game_loaded);
}

// ---- helpers ---------------------------------------------------------------------------------------------------------------

function __mistrimulti_seals_on(mode) {
    var r = __mistrimulti_runtime();
    return r.enabled && r.mode == mode;
}

function __mistrimulti_seals_int(v, lo, hi) {
    return is_real(v) && v == floor(v) && v >= lo && v <= hi;
}

function __mistrimulti_seals_say(text) {
    try { create_notification(ANCHOR.wrap_for_local(text)); }
    catch (e) { }
}

function __mistrimulti_seals_warn(text) {
    mmapi_warn_rate_limited("mistrimulti_seals", "mistrimulti", text);
}

function __mistrimulti_seals_is_tablet(subject) {
    try { return (is_struct(subject) || is_numeric(subject)) && subject.object_index == obj_seal_tablet; }
    catch (e) { return false; }
}

// What obj_seal_tablet's create event reads for a seal (the same fiddle and registry calls), without needing the instance.
function __mistrimulti_seals_info(sl, s) {
    var key = string(s);
    var info = sl.info[$ key];
    if (is_struct(info)) return info;
    var fiddle = fiddle_get(format("seals/{Seal}", s));
    info = { quest: CONTENT_REGISTRY.validate_quest(fiddle.quest), stage: fiddle.stage, cutscene: undefined };
    if (fiddle[$ "cutscene"] != undefined) info.cutscene = CONTENT_REGISTRY.validate_cutscene(fiddle.cutscene);
    sl.info[$ key] = info;
    return info;
}

// obj_seal_tablet.my_recipe: item id (as a string) -> count, from the supplied-items requirement of every task of the quest.
function __mistrimulti_seals_recipe(info) {
    var quest = QUESTS.get(info.quest);
    var recipe = {};
    for (var i = 0; i < quest.tasks.count(); i++) {
        var req = quest.tasks.get(i).requirements[Requirement.SuppliedItems];
        if (req == undefined || array_length(req) == 0) continue;
        for (var j = 0; j < ItemId.LEN; j++) {
            if (req[0].items[j] != 0) recipe[$ string(j)] = req[0].items[j];
        }
    }
    return recipe;
}

// obj_seal_tablet.quest_at_donation_stage, in this game's quest log.
function __mistrimulti_seals_at_stage(info) {
    var quest = QUEST_LOG.active.get(info.quest);
    return quest != undefined && quest.current_stage == info.stage;
}

// obj_seal_tablet.can_be_completed(): the tablet holds as many items as the recipe asks for.
function __mistrimulti_seals_complete(s, recipe) {
    var inv = SEAL_INVENTORIES[s];
    var count = 0;
    for (var i = 0; i < inv.size(); i++) count += inv.slot(i).count;
    var total = 0;
    var names = struct_get_names(recipe);
    for (var i = 0; i < array_length(names); i++) total += recipe[$ names[i]];
    return count == total;
}

// Every tablet: one array per seal of [item id name, count] in slot order.
function __mistrimulti_seals_state() {
    var out = [];
    for (var s = 0; s < array_length(SEAL_INVENTORIES); s++) {
        var inv = SEAL_INVENTORIES[s];
        var list = [];
        for (var i = 0; i < inv.size(); i++) {
            var slot = inv.slot(i);
            if (slot.item != undefined && slot.count > 0) array_push(list, [item_id_to_string(slot.item.item_id), slot.count]);
        }
        array_push(out, list);
    }
    return out;
}

// A state received from the network: same number of seals as this game, known items, whole counts, at most one entry a slot.
function __mistrimulti_seals_state_valid(st) {
    if (!is_array(st) || array_length(st) != array_length(SEAL_INVENTORIES)) return false;
    for (var s = 0; s < array_length(st); s++) {
        var list = st[s];
        if (!is_array(list) || array_length(list) > SEAL_INVENTORIES[s].size()) return false;
        for (var i = 0; i < array_length(list); i++) {
            var e = list[i];
            if (!is_array(e) || array_length(e) != 2 || !is_string(e[0]) || string_length(e[0]) > 64
                || !__mistrimulti_seals_int(e[1], 1, MISTRIMULTI_SEALS_COUNT) || try_string_to_item_id(e[0]) == undefined) return false;
        }
    }
    return true;
}

// The player's inventory takes an item back; what does not fit goes to the ground at the player's feet (as the game's own
// tablet menu does with what it does not use).
function __mistrimulti_seals_give(item, n) {
    var left = ARI.inventory.add(item, n);
    for (var i = 0; i < left; i++) drop_item(item, obj_ari.x, obj_ari.y);
}

// ---- the tablet's Offer button ---------------------------------------------------------------------------------------------

// input.take_press: pressing on a tablet replaces its complete_donation (the Offer button and the final tablet's confirmation
// both call self.complete_donation(menu)) on the host and the guests. A guest that has not received the host's tablets yet is
// held, so that the menu shows what the host's tablet still needs. Never in single player.
function mistrimulti_seals_press(ctx) {
    var r = __mistrimulti_runtime();
    if (!r.enabled || (r.mode != "host" && r.mode != "join")) return undefined;
    try {
        if (ctx.local_key != "misc_local/interact" || !__mistrimulti_seals_is_tablet(ctx.subject)) return undefined;
        var tablet = ctx.subject;
        var patched = false;
        try { patched = tablet.mm_seal_orig != undefined; } catch (e) { patched = false; }
        if (!patched) {
            tablet.mm_seal_orig = tablet.complete_donation;
            tablet.complete_donation = method(tablet, mistrimulti_seals_donation);
        }
        if (r.mode == "join" && !__mistrimulti_seals().synced) {
            __mistrimulti_seals_say("Waiting for the host's seal tablets. Try again in a moment.");
            return false;
        }
    } catch (e) {
        __mistrimulti_seals_warn("A seal tablet could not be prepared: " + string(e));
    }
    return undefined;
}

// The tablet's complete_donation(menu), bound to the tablet.
function mistrimulti_seals_donation(menu) {
    var tablet = self;
    var r = __mistrimulti_runtime();
    var orig = tablet.mm_seal_orig;
    if (!r.enabled || (r.mode != "host" && r.mode != "join")) {
        orig(menu);
        return;
    }
    if (r.mode == "host") {
        __mistrimulti_seals_host_offer(tablet, menu, orig);
        return;
    }
    __mistrimulti_seals_guest_offer(tablet, menu);
}

// Host: the game's own offering, unless another player is finishing this tablet (the game would start the ending again).
function __mistrimulti_seals_host_offer(tablet, menu, orig) {
    var sl = __mistrimulti_seals();
    var s = tablet.seal_id;
    var holder = __mistrimulti_seals_holder(sl, s);
    if (holder > 0) {
        var items = tablet.inventory.drain();
        for (var i = 0; i < items.count(); i++) __mistrimulti_seals_give(items.get(i), 1);
        menu.close();
        __mistrimulti_seals_say("Another player is completing this tablet.");
        return;
    }
    orig(menu);
    try {
        var info = __mistrimulti_seals_info(sl, s);
        if (__mistrimulti_seals_complete(s, __mistrimulti_seals_recipe(info)))
            sl.grant[$ string(s)] = { s: s, slot: 0, stream: sl.stream, at: sl.ticks };
    } catch (e) {
        __mistrimulti_seals_warn("A seal tablet could not be checked: " + string(e));
    }
}

// Guest: the staged items go back to the player; the host decides what it takes.
function __mistrimulti_seals_guest_offer(tablet, menu) {
    var sl = __mistrimulti_seals();
    __mistrimulti_seals_follow(sl);
    var s = tablet.seal_id;
    var items = tablet.inventory.drain();
    var groups = [];
    var index = {};
    for (var i = 0; i < items.count(); i++) {
        var item = items.get(i);
        var it = __mistrimulti_ct_norm(item.serialize());
        var key = json_stringify(it);
        if (!struct_exists(index, key)) {
            index[$ key] = array_length(groups);
            array_push(groups, { it: it, n: 0 });
        }
        groups[index[$ key]].n += 1;
        __mistrimulti_seals_give(item, 1);
    }
    menu.close();
    if (array_length(groups) == 0) return;
    if (!sl.synced) {
        __mistrimulti_seals_say("Waiting for the host's seal tablets. Try again in a moment.");
        return;
    }
    while (array_length(groups) > MISTRIMULTI_SEALS_ITEMS) array_pop(groups);
    var paid = [];
    for (var i = 0; i < array_length(groups); i++) {
        groups[i].n = min(groups[i].n, MISTRIMULTI_SEALS_COUNT);
        array_push(paid, 0);
    }
    var offer = { k: sl.nonce + "-" + string(sl.next), s: s, it: groups, paid: paid, id: undefined, ask: true };
    sl.next++;
    array_push(sl.offers, offer);
    sl.stats.offers++;
    __mistrimulti_seals_ask(sl, offer);
}

// A record still on its way to the host was taken before the offer: stored after the host's edit of the record, it would undo
// it. The offer waits for it (the tick asks again); no new record is taken meanwhile (mistrimulti_player_items_unsettled).
function __mistrimulti_seals_ask(sl, offer) {
    var r = __mistrimulti_runtime();
    if (r[$ "player_revision"] != r[$ "player_saved_revision"]) return false;
    var id = mistrimulti_event_request("seal_offer", { k: offer.k, s: offer.s, it: offer.it });
    if (id == undefined) return false;
    offer.id = id;
    offer.ask = false;
    return true;
}

// ---- host: requests --------------------------------------------------------------------------------------------------------

// The player finishing a tablet, or -1. A guest's grant ends when it leaves, its session changes, or after five minutes.
function __mistrimulti_seals_holder(sl, s) {
    var key = string(s);
    var g = sl.grant[$ key];
    if (!is_struct(g)) return -1;
    var r = __mistrimulti_runtime();
    var ok = sl.ticks - g.at < MISTRIMULTI_SEALS_GRANT;
    if (ok && g.slot != 0) {
        var peer = r.peers[g.slot];
        ok = (r.mask & (1 << g.slot)) != 0 && is_struct(peer) && is_struct(peer[$ "ev"]) && peer.ev[$ "s"] == g.stream;
    }
    if (!ok) {
        struct_remove(sl.grant, key);
        return -1;
    }
    return g.slot;
}

// The tablet is full and the host's quest still waits for it: `from` finishes it unless another player already does.
function __mistrimulti_seals_decide(sl, s, info, recipe, from) {
    if (!__mistrimulti_seals_at_stage(info) || !__mistrimulti_seals_complete(s, recipe)) return false;
    var holder = __mistrimulti_seals_holder(sl, s);
    if (holder >= 0 && holder != from) return false;
    var peer = __mistrimulti_runtime().peers[from];
    var stream = is_struct(peer) && is_struct(peer[$ "ev"]) ? peer.ev[$ "s"] : undefined;
    if (holder != from) sl.grant[$ string(s)] = { s: s, slot: from, stream: stream, at: sl.ticks };
    sl.stats.done++;
    return true;
}

function __mistrimulti_seals_offer_valid(data) {
    if (!is_struct(data) || !is_string(data[$ "k"]) || string_length(data.k) < 1 || string_length(data.k) > 96) return false;
    if (!__mistrimulti_seals_int(data[$ "s"], 0, array_length(SEAL_INVENTORIES) - 1)) return false;
    var list = data[$ "it"];
    if (!is_array(list) || array_length(list) < 1 || array_length(list) > MISTRIMULTI_SEALS_ITEMS) return false;
    for (var i = 0; i < array_length(list); i++) {
        var e = list[i];
        if (!is_struct(e) || !__mistrimulti_seals_int(e[$ "n"], 1, MISTRIMULTI_SEALS_COUNT)) return false;
        if (__mistrimulti_ct_clean(e[$ "it"]) == undefined) return false;
    }
    return true;
}

// seal_offer on the host, once per request id. `a[i]` is how many of the offer's item i the host took for this key.
function mistrimulti_seals_request(from, data, ctx) {
    var r = __mistrimulti_runtime();
    if (r.mode != "host" || SEAL_INVENTORIES == undefined) return false;
    var sl = __mistrimulti_seals();
    if (!__mistrimulti_seals_open(sl)) return false;
    if (!__mistrimulti_seals_offer_valid(data)) {
        sl.stats.rejected++;
        return { ok: false, why: "bad", st: __mistrimulti_seals_publish_state(sl) };
    }
    var peer = r.peers[from];
    var uid = is_struct(peer) ? peer[$ "uid"] : undefined;
    // The uid in a snapshot is only a claim: offers are remembered per player, so not in the name of a player the slot's
    // verified install is not bound to (MistriMultiTrust.gml).
    var bound = r[$ "trust_bound"];
    if (!is_string(uid) || uid == "" || (bound != undefined && !bound(from, uid))) {
        return { ok: false, why: "bad", st: __mistrimulti_seals_publish_state(sl) };
    }
    var s = data.s;
    var info = __mistrimulti_seals_info(sl, s);
    var recipe = __mistrimulti_seals_recipe(info);
    var key = uid + "|" + data.k;
    var e = sl.led[$ key];
    if (is_struct(e)) {
        // Asked again (an answer that did not arrive, or a restarted host checking an offer it saved): same answer, no new take.
        sl.stats.replays++;
        if (e.s != s || array_length(e.a) != array_length(data.it)) return { ok: false, why: "bad", st: __mistrimulti_seals_publish_state(sl) };
        return { ok: true, k: data.k, a: e.a, done: __mistrimulti_seals_decide(sl, s, info, recipe, from),
            st: __mistrimulti_seals_publish_state(sl) };
    }
    if (s == Seal.Ruins || !__mistrimulti_seals_at_stage(info)) {
        sl.stats.refused++;
        return { ok: false, why: "stage", st: __mistrimulti_seals_publish_state(sl) };
    }
    var inv = SEAL_INVENTORIES[s];
    var a = [];
    var flows = [];
    var took = 0;
    for (var i = 0; i < array_length(data.it); i++) {
        var it = __mistrimulti_ct_clean(data.it[i].it);
        var id = try_string_to_item_id(it.item_id);
        var want = recipe[$ string(id)] ?? 0;
        var take = max(0, min(data.it[i].n, want - inv.item_id_quantity(id)));
        if (take > 0) take -= inv.add(deserialize_live_item(it), take);
        array_push(a, take);
        if (take > 0) array_push(flows, { it: it, n: -take });
        took += take;
    }
    var done = __mistrimulti_seals_decide(sl, s, info, recipe, from);
    if (took == 0 && !done) {
        sl.stats.refused++;
        return { ok: false, why: "full", st: __mistrimulti_seals_publish_state(sl) };
    }
    if (took > 0) {
        __mistrimulti_seals_remember(sl, key, s, a);
        // The guest's stored record loses the items now, so a guest whose game dies before its next checkpoint reloads a record
        // that agrees with the tablet (MistriMultiContainers.gml).
        mistrimulti_ct_record_apply(from, flows);
    }
    return { ok: true, k: data.k, a: a, done: done, st: __mistrimulti_seals_publish_state(sl) };
}

function __mistrimulti_seals_remember(sl, key, s, a) {
    sl.led[$ key] = { s: s, a: a };
    array_push(sl.order, key);
    while (array_length(sl.order) > MISTRIMULTI_SEALS_LEDGER) {
        struct_remove(sl.led, sl.order[0]);
        array_delete(sl.order, 0, 1);
    }
}

// The state a result carries goes to every guest: it counts as sent.
function __mistrimulti_seals_publish_state(sl) {
    var st = __mistrimulti_seals_state();
    sl.sent = json_stringify(st);
    return st;
}

function mistrimulti_seals_peer(slot, joined, stream) {
    if (!__mistrimulti_seals_on("host") || !joined) return;
    var sl = __mistrimulti_seals();
    array_push(sl.snaps, slot);
}

function mistrimulti_seals_resync_event(from, data, ctx) {
    if (!__mistrimulti_seals_on("host") || from <= 0) return;
    array_push(__mistrimulti_seals().snaps, from);
}

// ---- guests: state and answers ---------------------------------------------------------------------------------------------

function __mistrimulti_seals_host_stream() {
    var peer = __mistrimulti_runtime().peers[0];
    if (!is_struct(peer) || !is_struct(peer[$ "ev"]) || !is_string(peer.ev[$ "s"])) return "";
    return peer.ev.s;
}

// A guest follows one host session. A new one may have started from an older save: its tablets are awaited again, and every
// offer this guest paid for is asked again (the new host answers from its ledger, or takes it again, or gives it back).
function __mistrimulti_seals_follow(sl) {
    var hs = __mistrimulti_seals_host_stream();
    if (hs == "" || hs == sl.hs) return;
    var first = sl.hs == "";
    sl.hs = hs;
    sl.synced = false;
    sl.known = "";
    sl.want_at = sl.ticks;
    if (first) return;
    for (var i = 0; i < array_length(sl.offers); i++) sl.offers[i].ask = true;
}

function __mistrimulti_seals_apply(sl, st) {
    if (!__mistrimulti_seals_state_valid(st)) {
        sl.stats.rejected++;
        __mistrimulti_seals_warn("Seal tablets from the host were not valid.");
        return false;
    }
    sl.known = json_stringify(st);
    sl.synced = true;
    __mistrimulti_seals_mirror(sl);
    return true;
}

// This game's tablets become the host's (in place: an open tablet menu keeps showing SEAL_INVENTORIES[seal]).
function __mistrimulti_seals_mirror(sl) {
    if (sl.known == "") return;
    var want = json_parse(sl.known);
    var have = __mistrimulti_seals_state();
    for (var s = 0; s < array_length(want); s++) {
        if (json_stringify(want[s]) == json_stringify(have[s])) continue;
        var inv = SEAL_INVENTORIES[s];
        for (var i = 0; i < inv.size(); i++) {
            var slot = inv.slot(i);
            if (slot.count > 0 || slot.item != undefined) slot.remove(slot.count);
        }
        for (var i = 0; i < array_length(want[s]); i++) inv.add(try_string_to_item_id(want[s][i][0]), want[s][i][1]);
    }
}

function mistrimulti_seals_state_event(from, data, ctx) {
    if (!__mistrimulti_seals_on("join") || from != 0 || !is_struct(data)) return;
    var sl = __mistrimulti_seals();
    __mistrimulti_seals_follow(sl);
    __mistrimulti_seals_apply(sl, data[$ "st"]);
}

function mistrimulti_seals_result(from, result, ctx) {
    if (!__mistrimulti_seals_on("join") || !is_struct(result) || result[$ "st"] == undefined) return;
    var sl = __mistrimulti_seals();
    __mistrimulti_seals_follow(sl);
    __mistrimulti_seals_apply(sl, result.st);
}

function __mistrimulti_seals_offer_of(sl, id) {
    for (var i = 0; i < array_length(sl.offers); i++) {
        if (sl.offers[i].id == id) return i;
    }
    return -1;
}

function mistrimulti_seals_reply(from, result, ctx) {
    var sl = __mistrimulti_seals();
    var at = __mistrimulti_seals_offer_of(sl, ctx.id);
    if (at < 0) return;
    var offer = sl.offers[at];
    offer.id = undefined;
    if (ctx.lost || ctx.expired || !is_struct(result)) {
        // Asked again with the same key: a lost answer once the new host's tablets arrived, an expired one at once.
        offer.ask = true;
        return;
    }
    __mistrimulti_seals_follow(sl);
    if (result[$ "st"] != undefined) __mistrimulti_seals_apply(sl, result.st);
    __mistrimulti_seals_settle(sl, offer, result);
    var keep = false;
    for (var i = 0; i < array_length(offer.paid); i++) if (offer.paid[i] > 0) keep = true;
    if (!keep) array_delete(sl.offers, at, 1);
    __mistrimulti_seals_trim(sl);
}

// The player pays what the host says it took for this offer, minus what was already paid for it; a host that took less (it
// restarted from an older save and the slot is now full) gives the difference back.
function __mistrimulti_seals_settle(sl, offer, result) {
    var r = __mistrimulti_runtime();
    var ok = result[$ "ok"] == true && is_array(result[$ "a"]) && array_length(result.a) == array_length(offer.it);
    var moved = false;
    var short = false;
    for (var i = 0; i < array_length(offer.it); i++) {
        var target = ok && __mistrimulti_seals_int(result.a[i], 0, offer.it[i].n) ? result.a[i] : 0;
        var diff = target - offer.paid[i];
        var it = offer.it[i].it;
        if (diff > 0) {
            var id = try_string_to_item_id(it.item_id);
            var have = ARI.inventory.item_id_quantity(id);
            var take = min(have, diff);
            if (take > 0) ARI.inventory.remove(id, take);
            if (take < diff) short = true;
            sl.stats.paid += take;
            moved = true;
        } else if (diff < 0) {
            __mistrimulti_seals_give(deserialize_live_item(it), -diff);
            sl.stats.refunded += -diff;
            moved = true;
        }
        offer.paid[i] = target;
    }
    // The host already edited this player's stored record; the next checkpoint should say the same at once.
    if (moved) r.player_last_checkpoint = 0;
    if (short) {
        sl.stats.short++;
        __mistrimulti_seals_say("You no longer had everything you offered to the tablet.");
    }
    if (!ok && result[$ "why"] == "full") __mistrimulti_seals_say("The tablet already has everything it needs.");
    else if (!ok && result[$ "why"] == "stage") __mistrimulti_seals_say("This tablet is not taking offerings in the host's world.");
    else if (!ok) __mistrimulti_seals_say("The host refused the offering.");
    if (result[$ "done"] == true) __mistrimulti_seals_finish(sl, offer.s);
}

// The game's own ending of complete_donation, in the game of the player the host chose, once.
function __mistrimulti_seals_finish(sl, s) {
    var key = string(s);
    var at = sl.fired[$ key];
    if (is_real(at) && sl.ticks - at < MISTRIMULTI_SEALS_REFIRE) return;
    var info = __mistrimulti_seals_info(sl, s);
    if (!__mistrimulti_seals_at_stage(info)) return;
    sl.fired[$ key] = sl.ticks;
    var quest = QUEST_LOG.active.get(info.quest);
    if (info.cutscene != undefined) {
        MIST.request_scene(info.cutscene);
        MIST.arbitrary_quest_to_progress = quest;
    } else {
        quest.progress();
        drop_item(ItemId.SeedMagicKey, obj_ari.x, obj_ari.y);
    }
}

// Paid offers are kept to be checked against a restarted host; the oldest settled ones go first.
function __mistrimulti_seals_trim(sl) {
    var i = 0;
    while (array_length(sl.offers) > MISTRIMULTI_SEALS_KEEP && i < array_length(sl.offers)) {
        var o = sl.offers[i];
        if (o.id == undefined && !o.ask) array_delete(sl.offers, i, 1);
        else i++;
    }
}

// ---- tick ------------------------------------------------------------------------------------------------------------------

function mistrimulti_seals_tick() {
    var r = __mistrimulti_runtime();
    if (!r.enabled || SEAL_INVENTORIES == undefined) return;
    var sl = __mistrimulti_seals();
    sl.ticks++;
    try {
        if (r.mode == "host") __mistrimulti_seals_host_tick(sl);
        else if (r.mode == "join") __mistrimulti_seals_guest_tick(sl, r);
    } catch (e) {
        __mistrimulti_seals_warn("Seal tablet sync failed: " + string(e));
    }
}

function __mistrimulti_seals_host_tick(sl) {
    __mistrimulti_seals_open(sl);
    while (array_length(sl.snaps) > 0) {
        var st = __mistrimulti_seals_state();
        if (!mistrimulti_event_emit("seal_state", { st: st }, sl.snaps[0])) break;
        array_delete(sl.snaps, 0, 1);
    }
    if (sl.ticks mod MISTRIMULTI_SEALS_PUBLISH != 0) return;
    // The host's own offerings (the game's) and anything else that changed the tablets.
    var st = __mistrimulti_seals_state();
    var text = json_stringify(st);
    if (text != sl.sent && mistrimulti_event_emit("seal_state", { st: st })) sl.sent = text;
    // A grant ends with the donation stage.
    var names = struct_get_names(sl.grant);
    for (var i = 0; i < array_length(names); i++) {
        if (!__mistrimulti_seals_at_stage(__mistrimulti_seals_info(sl, sl.grant[$ names[i]].s))) struct_remove(sl.grant, names[i]);
    }
}

function __mistrimulti_seals_guest_tick(sl, r) {
    __mistrimulti_seals_follow(sl);
    if (!sl.synced) {
        if ((r.mask & 1) != 0 && sl.hs != "" && sl.ticks - sl.want_at >= MISTRIMULTI_SEALS_RETRY
            && mistrimulti_event_emit("seal_resync", {}, 0)) sl.want_at = sl.ticks;
        return;
    }
    if (sl.ticks mod 20 == 0) __mistrimulti_seals_mirror(sl);
    for (var i = 0; i < array_length(sl.offers); i++) {
        var o = sl.offers[i];
        if (o.ask && o.id == undefined && !__mistrimulti_seals_ask(sl, o)) break;
    }
}

// ---- host save: the ledger -------------------------------------------------------------------------------------------------

function __mistrimulti_seals_commit_path(key) {
    return __mistrimulti_runtime().world_path + "/commits/" + key + ".seals.json";
}

// save.game_saving (host): the ledger of offers is committed next to the save that holds the tablets it filled, so a host that
// restarts from this save answers an offer asked again the way it answered it then.
function mistrimulti_seals_game_saving(ctx) {
    var r = __mistrimulti_runtime();
    if (!r.enabled || r.mode != "host" || r.world_path == "") return;
    try {
        var sl = __mistrimulti_seals();
        if (!__mistrimulti_seals_open(sl)) return;
        var key = mistrimulti_commit_key(ctx[$ "save_path"]);
        if (key == "") return;
        var led = [];
        for (var i = 0; i < array_length(sl.order); i++) {
            var e = sl.led[$ sl.order[i]];
            array_push(led, { k: sl.order[i], s: e.s, a: e.a });
        }
        mistrimulti_commit_write(__mistrimulti_seals_commit_path(key), { v: 1, key: key, world: r.world_key,
            day: string(CALENDAR.time), led: led });
    } catch (e) {
        __mistrimulti_seals_warn("The seal tablet offers could not be committed with the save: " + string(e));
    }
}

// save.game_loaded: remember which save is coming in; the ledger is restored when the host's world session opens.
function mistrimulti_seals_game_loaded(ctx) {
    var r = __mistrimulti_runtime();
    if (r.mode == "join") return;
    r.seals_load_key = mistrimulti_commit_key(ctx[$ "save_path"]);
}

function __mistrimulti_seals_open(sl) {
    if (sl.opened) return true;
    var r = __mistrimulti_runtime();
    if (r.mode != "host" || SEAL_INVENTORIES == undefined) return false;
    sl.opened = true;
    var key = r[$ "seals_load_key"];
    r.seals_load_key = "";
    if (!is_string(key) || key == "" || r.world_path == "") return true;
    var path = __mistrimulti_seals_commit_path(key);
    for (var g = 0; g < 2; g++) {
        var file = path + (g == 0 ? "" : ".bak");
        if (!file_exists(file)) continue;
        var c = try_read_json_file(file);
        if (!is_struct(c) || c[$ "v"] != 1 || c[$ "world"] != r.world_key || c[$ "day"] != string(CALENDAR.time)
            || !is_array(c[$ "led"])) continue;
        var led = c.led;
        for (var i = max(0, array_length(led) - MISTRIMULTI_SEALS_LEDGER); i < array_length(led); i++) {
            var e = led[i];
            if (!is_struct(e) || !is_string(e[$ "k"]) || string_length(e.k) > 400
                || !__mistrimulti_seals_int(e[$ "s"], 0, array_length(SEAL_INVENTORIES) - 1)
                || !is_array(e[$ "a"]) || array_length(e.a) > MISTRIMULTI_SEALS_ITEMS) continue;
            var good = true;
            for (var j = 0; j < array_length(e.a); j++) if (!__mistrimulti_seals_int(e.a[j], 0, MISTRIMULTI_SEALS_COUNT)) good = false;
            if (good) __mistrimulti_seals_remember(sl, e.k, e.s, e.a);
        }
        break;
    }
    return true;
}
