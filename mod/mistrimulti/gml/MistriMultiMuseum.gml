// Museum

#macro MISTRIMULTI_MUSEUM_BASKET 25
#macro MISTRIMULTI_MUSEUM_PAGE 120
#macro MISTRIMULTI_MUSEUM_PAGES 32
#macro MISTRIMULTI_MUSEUM_NAME_MAX 64
#macro MISTRIMULTI_MUSEUM_SCAN_TICKS 10

// State

function __mistrimulti_museum() {
    var r = __mistrimulti_runtime();
    var mm = r[$ "museum"];
    if (!is_struct(mm) || mm.stream != r.ev.stream) {
        mm = { stream: r.ev.stream,
            sent: undefined,
            joiners: [],
            synced: false,
            host: "",
            pages: [],
            npage: 0,
            pending: "",
            asked: [],
            claiming: false,
            parcels: {},
            applied: 0, refused: 0, completed: 0, paid: 0, short: 0 };
        r.museum = mm;
    }
    return mm;
}

function mistrimulti_museum_debug() {
    var mm = __mistrimulti_museum();
    return { synced: mm.synced, pending: mm.pending, asked: mm.asked, joiners: array_length(mm.joiners), applied: mm.applied,
        refused: mm.refused, completed: mm.completed, paid: mm.paid, short: mm.short, donated: array_length(__mistrimulti_museum_names()) };
}

// Registration

function mistrimulti_museum_register_events() {
    mistrimulti_event_register("museum_give", { on_request: mistrimulti_museum_give_request, on_result: mistrimulti_museum_give_result,
        on_reply: mistrimulti_museum_give_reply });
    mistrimulti_event_register("museum_state", { on_event: mistrimulti_museum_state_event, on_peer: mistrimulti_museum_peer });
}

function mistrimulti_museum_register_hooks() {
    mmapi_guard("input.take_press", mistrimulti_museum_press);
}

// Helpers

function __mistrimulti_museum_on(mode) {
    var r = __mistrimulti_runtime();
    return r.enabled && r.mode == mode;
}

function __mistrimulti_museum_say(text) {
    try { create_notification(ANCHOR.wrap_for_local(text)); }
    catch (e) { }
}

function __mistrimulti_museum_warn(text) {
    mmapi_warn_rate_limited("mistrimulti_museum", "mistrimulti", text);
}

function __mistrimulti_museum_item(name) {
    if (!is_string(name) || string_length(name) == 0 || string_length(name) > MISTRIMULTI_MUSEUM_NAME_MAX) return undefined;
    var id = try_string_to_item_id(name);
    if (id == undefined || !(is_real(id) || is_int64(id)) || id < 0 || id >= ItemId.LEN) return undefined;
    return MUSEUM_DATA.museum_items[id] ? id : undefined;
}

function __mistrimulti_museum_listed(list, value) {
    for (var i = 0; i < array_length(list); i++) if (list[i] == value) return true;
    return false;
}

function __mistrimulti_museum_names() {
    var out = [];
    try {
        for (var i = 0; i < ItemId.LEN; i++) if (MUSEUM_DATA.museum_items[i] && MUSEUM_PROGRESS[i]) array_push(out, item_id_to_string(i));
    } catch (e) {
        __mistrimulti_museum_warn("The museum could not be read: " + string(e));
    }
    return out;
}

function __mistrimulti_museum_set_of(item_id) {
    for (var w = 0; w < MuseumWing.LEN; w++) {
        var sets = MUSEUM_DATA.data[w].sets;
        var keys = sets.keys();
        for (var j = 0; j < array_length(keys); j++) {
            var set = sets.get(keys[j]);
            if (__mistrimulti_museum_listed(set.items, item_id)) return { w: w, s: keys[j], set: set };
        }
    }
    return undefined;
}

function __mistrimulti_museum_completion(item_id) {
    var found = __mistrimulti_museum_set_of(item_id);
    if (found == undefined) return undefined;
    if (museum_set_progress(found.w, found.s) != museum_set_size(found.w, found.s)) return undefined;
    var keys = MUSEUM_DATA.data[found.w].sets.keys();
    var done = 0;
    for (var k = 0; k < array_length(keys); k++) {
        var size = museum_set_size(found.w, keys[k]);
        if (size > 0 && museum_set_progress(found.w, keys[k]) == size) done++;
    }
    return { w: found.w, s: found.s, n: done - 1 };
}

function __mistrimulti_museum_reward(w, n) {
    if (!is_real(w) || w != floor(w) || w < 0 || w >= MuseumWing.LEN) return undefined;
    var rewards = MUSEUM_DATA.data[w].rewards;
    if (!is_real(n) || n != floor(n) || n < 0 || n >= rewards.count()) return undefined;
    return rewards.get(n).entries;
}

// Host

function mistrimulti_museum_peer(slot, joined, stream) {
    var r = __mistrimulti_runtime();
    if (!r.enabled) return;
    var mm = __mistrimulti_museum();
    if (r.mode == "host" && joined && !__mistrimulti_museum_listed(mm.joiners, slot)) array_push(mm.joiners, slot);
    if (r.mode == "join" && slot == 0 && joined && stream != mm.host) {
        mm.synced = false;
        mm.npage = 0;
        mm.pages = [];
    }
}

function __mistrimulti_museum_publish(names, target) {
    var count = max(1, ceil(array_length(names) / MISTRIMULTI_MUSEUM_PAGE));
    if (count > MISTRIMULTI_MUSEUM_PAGES) {
        __mistrimulti_museum_warn("The museum holds too many items to send.");
        return true;
    }
    if (!mistrimulti_event_can_emit(count)) return false;
    var r = __mistrimulti_runtime();
    for (var p = 0; p < count; p++) {
        var page = [];
        for (var i = p * MISTRIMULTI_MUSEUM_PAGE; i < min(array_length(names), (p + 1) * MISTRIMULTI_MUSEUM_PAGE); i++) array_push(page, names[i]);
        if (!mistrimulti_event_emit("museum_state", { h: r.ev.stream, p: p, of: count, d: page }, target)) return false;
    }
    return true;
}

function mistrimulti_museum_tick() {
    var r = __mistrimulti_runtime();
    if (!r.enabled || r.mode != "host") return;
    var mm = __mistrimulti_museum();
    if (array_length(mm.joiners) == 0 && r.ticks mod MISTRIMULTI_MUSEUM_SCAN_TICKS != 0) return;
    var names = __mistrimulti_museum_names();
    var text = json_stringify(names);
    if (text != mm.sent) {
        if (!__mistrimulti_museum_publish(names, -1)) return;
        mm.sent = text;
    }
    while (array_length(mm.joiners) > 0) {
        if (!__mistrimulti_museum_publish(names, mm.joiners[0])) return;
        array_delete(mm.joiners, 0, 1);
    }
}

function __mistrimulti_museum_host_basket() {
    try {
        if (!instance_exists(obj_museum)) return undefined;
        var menu = instance_find(obj_museum, 0).menu_inst;
        if (!is_struct(menu) || menu[$ "close_requested"] == true) return undefined;
        var left = menu[$ "left"];
        return is_struct(left) && is_array(left[$ "maximum_item_counts"]) ? left : undefined;
    } catch (e) {
        return undefined;
    }
}

function mistrimulti_museum_give_request(from, data, ctx) {
    var r = __mistrimulti_runtime();
    var out = { ok: [], no: [], done: [] };
    if (!r.enabled || r.mode != "host" || from == 0) return out;
    var peer = r.peers[from];
    var uid = is_struct(peer) && is_string(peer[$ "uid"]) ? peer.uid : "";
    var bound = r[$ "trust_bound"];
    if (uid != "" && bound != undefined && !bound(from, uid)) return out;
    if (is_struct(data) && is_string(data[$ "w"])) {
        var parcels = __mistrimulti_museum().parcels;
        var parcel = uid == "" ? undefined : parcels[$ uid];
        if (!is_struct(parcel) || parcel.w != data.w) return out;
        struct_remove(parcels, uid);
        return parcel.out;
    }
    var asked = is_struct(data) ? data[$ "it"] : undefined;
    if (!is_array(asked) || array_length(asked) == 0 || array_length(asked) > MISTRIMULTI_MUSEUM_BASKET) return out;
    var mm = __mistrimulti_museum();
    var basket = __mistrimulti_museum_host_basket();
    var flows = [];
    for (var i = 0; i < array_length(asked); i++) {
        var name = asked[i];
        var id = __mistrimulti_museum_item(name);
        if (id == undefined || __mistrimulti_museum_listed(out.ok, name) || __mistrimulti_museum_listed(out.no, name)) {
            if (is_string(name) && string_length(name) <= MISTRIMULTI_MUSEUM_NAME_MAX && !__mistrimulti_museum_listed(out.no, name)) array_push(out.no, name);
            continue;
        }
        if (MUSEUM_PROGRESS[id] || (basket != undefined && basket.item_id_quantity(id) > 0)) {
            array_push(out.no, name);
            continue;
        }
        register_item_to_museum(id);
        if (basket != undefined) basket.maximum_item_counts[id] = 0;
        array_push(out.ok, name);
        array_push(flows, { it: __mistrimulti_ct_norm({ item_id: name }), n: -1 });
        var done = __mistrimulti_museum_completion(id);
        if (done == undefined) continue;
        var entries = __mistrimulti_museum_reward(done.w, done.n);
        if (entries == undefined) {
            __mistrimulti_museum_warn("The museum has no reward " + string(done.n) + " for wing " + string(done.w) + ".");
            continue;
        }
        array_push(out.done, { i: name, w: done.w, s: done.s, n: done.n });
        mm.completed++;
        try {
            for (var e = 0; e < entries.count(); e++) {
                var items = consume_reward(entries.get(e));
                for (var k = 0; k < items.count(); k++) array_push(flows, { it: __mistrimulti_ct_norm(items.get(k).serialize()), n: 1 });
            }
        } catch (err) {
            __mistrimulti_museum_warn("A museum reward could not be written to the player record: " + string(err));
        }
    }
    mm.applied += array_length(out.ok);
    mm.refused += array_length(out.no);
    if (array_length(flows) > 0) mistrimulti_ct_record_apply(from, flows);
    if (uid != "" && is_string(ctx[$ "id"])) mm.parcels[$ uid] = { w: ctx[$ "id"], out: out };
    return out;
}

// Guests

function __mistrimulti_museum_apply(names) {
    var want = array_create(ItemId.LEN, false);
    for (var i = 0; i < array_length(names); i++) {
        var id = __mistrimulti_museum_item(names[i]);
        if (id != undefined) want[id] = true;
    }
    for (var j = 0; j < ItemId.LEN; j++) {
        if (!MUSEUM_DATA.museum_items[j] || want[j] == MUSEUM_PROGRESS[j]) continue;
        if (want[j]) {
            register_item_to_museum(j);
        } else {
            MUSEUM_PROGRESS[j] = false;
            T2R.write("museum_donated_" + item_id_to_string(j), undefined);
        }
    }
}

function mistrimulti_museum_state_event(from, data, ctx) {
    var r = __mistrimulti_runtime();
    if (!r.enabled || r.mode != "join" || from != 0 || !is_struct(data)) return true;
    var mm = __mistrimulti_museum();
    var p = data[$ "p"];
    var of = data[$ "of"];
    var d = data[$ "d"];
    if (!is_real(p) || !is_real(of) || p != floor(p) || of != floor(of) || of < 1 || of > MISTRIMULTI_MUSEUM_PAGES || p < 0 || p >= of
        || !is_array(d) || array_length(d) > MISTRIMULTI_MUSEUM_PAGE) {
        __mistrimulti_museum_warn("A museum state was rejected.");
        return true;
    }
    if (p == 0) {
        mm.pages = [];
        mm.npage = 0;
    }
    if (p != mm.npage) return true;
    for (var i = 0; i < array_length(d); i++) if (is_string(d[i])) array_push(mm.pages, d[i]);
    mm.npage++;
    if (p < of - 1) return true;
    try {
        __mistrimulti_museum_apply(mm.pages);
        mm.synced = true;
        mm.host = is_string(data[$ "h"]) ? data.h : "";
    } catch (e) {
        __mistrimulti_museum_warn("The museum state could not be applied: " + string(e));
    }
    mm.pages = [];
    mm.npage = 0;
    return true;
}

function mistrimulti_museum_give_result(from, result, ctx) {
    var r = __mistrimulti_runtime();
    if (!r.enabled || r.mode != "join" || !is_struct(result) || !is_array(result[$ "ok"])) return true;
    for (var i = 0; i < array_length(result.ok) && i < MISTRIMULTI_MUSEUM_BASKET; i++) {
        var id = __mistrimulti_museum_item(result.ok[i]);
        if (id != undefined && !MUSEUM_PROGRESS[id]) register_item_to_museum(id);
    }
    return true;
}

// Guests

function mistrimulti_museum_press(ctx) {
    if (!__mistrimulti_museum_on("join")) return undefined;
    try {
        if (ctx.local_key != "misc_local/interact") return undefined;
        var subject = ctx.subject;
        if (!mistrimulti_is_instance_of(subject, obj_museum)) return undefined;
        var mm = __mistrimulti_museum();
        if (!mm.synced) {
            __mistrimulti_museum_say("Waiting for the host's museum.");
            return false;
        }
        if (mm.pending != "") {
            __mistrimulti_museum_say("Your last donation is still on its way to the host.");
            return false;
        }
        subject.spawn_menu = method(subject, mistrimulti_museum_guest_menu);
    } catch (e) {
        __mistrimulti_museum_warn("The museum ledger could not be prepared: " + string(e));
        return false;
    }
    return undefined;
}

function mistrimulti_museum_guest_menu() {
    self.mcp = new MultipleChoicePopup("misc_local/donate", spr_ui_generic_museum_sub_icon);
    self.menu_inst = undefined;
    self.mcp.option("misc_local/donate", method(self, mistrimulti_museum_guest_donate_option));
    self.mcp.buttons.last().add_width(40);
    self.mcp.option("misc_local/view_wings", method(self, mistrimulti_museum_guest_wings_option));
    self.mcp.buttons.last().add_width(40);
}

function mistrimulti_museum_guest_donate_option() {
    self.menu_inst = mistrimulti_museum_donation_menu();
    self.menu_inst.on_free = method(self, mistrimulti_museum_guest_menu_freed);
}

function mistrimulti_museum_guest_wings_option() {
    self.menu_inst = ANCHOR.spawn_menu(Menu.Museum);
    self.menu_inst.on_free = method(self, mistrimulti_museum_guest_wings_freed);
}

function mistrimulti_museum_guest_wings_freed() {
    self.spawn_menu();
}

function mistrimulti_museum_guest_menu_freed() {
    var left = self.menu_inst.left.drain();
    for (var i = 0; i < left.count(); i++) ARI.give_item(left.get(i), 1, false, false, false);
    await_popup(self.spawn_menu);
}

function mistrimulti_museum_donation_menu() {
    var basket = Inventory(MISTRIMULTI_MUSEUM_BASKET);
    basket.maximum_item_counts = array_create(ItemId.LEN, 0);
    for (var i = 0; i < ItemId.LEN; i++) if (MUSEUM_DATA.museum_items[i] && !MUSEUM_PROGRESS[i]) basket.maximum_item_counts[i] = 1;
    var menu = ANCHOR.spawn_menu(Menu.Storage).set_inventories(basket, ARI.inventory).with_right_banner().with_alt_stack_behavior().build();
    menu.left_menu.canvas.add_y(-12);
    menu.left_menu.pilot.request_newline();
    var button = ANCHOR.nine_slice(menu.left_box);
    button.set_sprites_from_key("spr_ui_button").set_size(68, 18).set_align(Align.Center, Align.BottomIn).set_y(-27)
        .add_text_label("misc_local/donate", COMMON_LUT, CommonLutIndex.Dark)
        .set_tap_sound("SoundEffects/UI/UIExtraPositiveClick")
        .add_to_pilot(menu.left_menu.pilot)
        .add_hover_outline()
        .set_think_callback(mistrimulti_museum_donate_think, [button, basket])
        .set_tap_callback(mistrimulti_museum_donate_tap, [menu, basket]);
    button.text_label.set_x(6);
    ANCHOR.sprite(button.text_label).set_sprite(spr_ui_bark_icon_museum).set_align(Align.LeftOut, Align.Middle).set_x(3);
    menu.left_menu.set_to_transfer_control();
    menu.right_menu.set_to_transfer_control();
    return menu;
}

function mistrimulti_museum_donate_think(button, basket) {
    var r = __mistrimulti_runtime();
    var stored = r[$ "player_revision"] == r[$ "player_saved_revision"];
    button.set_unlocked(!basket.is_empty() && stored && __mistrimulti_museum().pending == "");
}

function mistrimulti_museum_donate_tap(menu, basket) {
    var mm = __mistrimulti_museum();
    var items = basket.drain();
    var names = [];
    for (var i = 0; i < items.count(); i++) {
        var item = items.get(i);
        ARI.give_item(item, 1, false, false, false);
        var name = item_id_to_string(item.item_id);
        if (!__mistrimulti_museum_listed(names, name)) array_push(names, name);
    }
    if (array_length(names) > 0) {
        if (mm.pending != "") {
            __mistrimulti_museum_say("Your last donation is still on its way to the host.");
        } else {
            var id = mistrimulti_event_request("museum_give", { it: names });
            if (id == undefined) {
                __mistrimulti_museum_say("The host cannot take a donation right now. Try again in a moment.");
            } else {
                mm.pending = id;
                mm.asked = names;
            }
        }
    }
    menu.close();
}

function mistrimulti_museum_reward_popup(done) {
    var popup = reward_popup(done.set.display_name, "misc_local/new_reward_unlocked", "misc_local/set_completed", done.rewards);
    popup.title.set_text_style("standard");
    popup.title.set_y(16);
    popup.rainbow_root.set_y(-10);
}

function mistrimulti_museum_give_reply(from, result, ctx) {
    var mm = __mistrimulti_museum();
    mm.pending = "";
    if (ctx.expired && !mm.claiming) {
        var cid = mistrimulti_event_request("museum_give", { w: ctx.id });
        if (cid != undefined) {
            mm.pending = cid;
            mm.claiming = true;
            return true;
        }
        __mistrimulti_museum_warn("A donation's answer could not be claimed from the host.");
    }
    mm.claiming = false;
    mm.asked = [];
    if (ctx.lost || ctx.expired || !is_struct(result)) {
        __mistrimulti_museum_say("The host did not answer the donation. Your items are still yours; try again.");
        return true;
    }
    var ok = result[$ "ok"];
    var no = result[$ "no"];
    var done = result[$ "done"];
    if (!is_array(ok)) ok = [];
    if (!is_array(no)) no = [];
    if (!is_array(done)) done = [];
    var results = [];
    var rewarded = [];
    var short = 0;
    for (var i = 0; i < array_length(ok) && i < MISTRIMULTI_MUSEUM_BASKET; i++) {
        var id = __mistrimulti_museum_item(ok[i]);
        if (id == undefined) continue;
        if (!MUSEUM_PROGRESS[id]) register_item_to_museum(id);
        if (ARI.inventory.item_id_quantity(id) > 0) ARI.inventory.remove(id, 1);
        else short++;
        ARI.pending_renown_entries.push(RenownEntry.MuseumDonation(id));
        var found = __mistrimulti_museum_set_of(id);
        if (found == undefined) continue;
        var entries = undefined;
        for (var k = 0; k < array_length(done) && k < MISTRIMULTI_MUSEUM_BASKET; k++) {
            var c = done[k];
            if (is_struct(c) && c[$ "i"] == ok[i] && c[$ "w"] == found.w) entries = __mistrimulti_museum_reward(c.w, c[$ "n"]);
        }
        if (entries != undefined) {
            for (var e = 0; e < entries.count(); e++) {
                var gifts = consume_reward(entries.get(e));
                for (var g = 0; g < gifts.count(); g++) ARI.give_item(gifts.get(g), 1, false, false, false);
            }
            array_push(rewarded, { set: found.set, wing: found.w, rewards: entries });
            mm.paid++;
        }
        array_push(results, { type: DonationResult.ProgressMade, set: found.set, wing: found.w, item_donated: id });
    }
    if (array_length(results) > 0) {
        handle_donation_ui_for_results(ListFromArray(results));
        for (var c = 0; c < array_length(rewarded); c++) {
            array_push(GAME_STATS.set_completions, { set: rewarded[c].set.name, wing: museum_wing_to_string(rewarded[c].wing), day: total_days() });
            await_popup(mistrimulti_museum_reward_popup, [rewarded[c]]);
        }
        try {
            refresh_achievements([Requirement.CompletedMuseum, Requirement.CompletedMuseumSet, Requirement.CompletedMuseumSetWithin]);
            T2R.write("completed_museum", requirements_pass(ACHIEVEMENTS[Achievement.CelebratedCurator]));
        } catch (e) {
            __mistrimulti_museum_warn("Museum achievements could not be refreshed: " + string(e));
        }
    }
    if (short > 0) {
        mm.short += short;
        __mistrimulti_museum_warn("A donated item was no longer in the inventory when the host took it.");
    }
    if (array_length(no) > 0) {
        __mistrimulti_museum_say(array_length(no) == 1 ? "One item was already in the museum. You keep it."
            : string(array_length(no)) + " items were already in the museum. You keep them.");
    }
    return true;
}
