// Chests and shipping bins

#macro MISTRIMULTI_CT_CHESTS 4096
#macro MISTRIMULTI_CT_SLOTS 128
#macro MISTRIMULTI_CT_OPS 128
#macro MISTRIMULTI_CT_PARTS 8
#macro MISTRIMULTI_CT_TABLE 64
#macro MISTRIMULTI_CT_COUNT 9999
#macro MISTRIMULTI_CT_TX_BYTES 6000
#macro MISTRIMULTI_CT_TX_LIMIT 6500
#macro MISTRIMULTI_CT_PACK_BYTES 5500
#macro MISTRIMULTI_CT_SCAN 24
#macro MISTRIMULTI_CT_INDEX_TICKS 100
#macro MISTRIMULTI_CT_OPEN_TICKS 100
#macro MISTRIMULTI_CT_HOT_TICKS 400
#macro MISTRIMULTI_CT_STREAM_EVENTS 2

function mistrimulti_containers_register_events() {
    mistrimulti_event_register("chest_tx", { on_request: mistrimulti_chest_tx_request, on_result: mistrimulti_chest_tx_result,
        on_reply: mistrimulti_chest_tx_reply });
    mistrimulti_event_register("chest_open", { on_request: mistrimulti_chest_open_request });
    mistrimulti_event_register("chest_hello", { on_request: mistrimulti_chest_hello });
    mistrimulti_event_register("chest_state", { on_event: mistrimulti_chest_state_event, on_peer: mistrimulti_chest_peer,
        on_gap: mistrimulti_chest_gap });
    mistrimulti_event_register("chest_snap", { on_event: mistrimulti_chest_snap_event });
    mistrimulti_event_register("chest_look", { on_request: mistrimulti_chest_look_request, on_event: mistrimulti_chest_look_event });
}

// Registry

function __mistrimulti_ct() {
    var r = __mistrimulti_runtime();
    var ct = r[$ "ct"];
    if (!is_struct(ct) || ct.stream != r.ev.stream) {
        ct = { stream: r.ev.stream, chests: {}, keys: [], nodes: [], count: -1, indexed: -100000, cursor: 0,
            txs: {}, nighted: false, owed: [], snaps: array_create(8, undefined), crafted: false, hello: false,
            craft_seen: "", craft_item: -1 };
        r.ct = ct;
    }
    return ct;
}

function __mistrimulti_ct_locate(node) {
    var grid = node[$ "parent_grid"];
    if (grid == undefined) return undefined;
    var key = string(node.top_left_x) + "," + string(node.top_left_y);
    for (var depth = 0; depth < 4; depth++) {
        var parent = grid[$ "parent_node"];
        if (parent == undefined) break;
        key = string(parent.top_left_x) + "," + string(parent.top_left_y) + "/" + key;
        grid = parent[$ "parent_grid"];
        if (grid == undefined) return undefined;
    }
    if (grid[$ "dyn_index"] != undefined) {
        var inside = mistrimulti_grid_ref(grid);
        return inside == undefined ? undefined : { key: string(grid.location_id) + ":" + inside + "/" + key, loc: grid.location_id };
    }
    return { key: string(grid.location_id) + ":" + key, loc: grid.location_id };
}

function __mistrimulti_ct_chest(key, loc, node, size, host) {
    var c = { k: key, loc: loc, node: node, size: size, rev: host ? 0 : -1, synced: host, hot: 0, open_at: -100000, stale: false,
        eod: (node.prototype[$ "interaction_chest"] != undefined && node.prototype.interaction_chest[$ "shipping_bin"] == true)
            || node[$ "lost_and_found"] == true,
        base: array_create(size, undefined), seen: array_create(size, 0), hold: array_create(size, false), wait: array_create(size, false),
        want: array_create(size, undefined), icon: node[$ "chest_icon"], craft: node[$ "use_in_crafting"], looked: host };
    for (var i = 0; i < size; i++) {
        var slot = node.inventory.slot(i);
        c.base[i] = __mistrimulti_ct_state(slot);
        c.seen[i] = slot.updates;
    }
    return c;
}

function __mistrimulti_ct_replaced(ct, nodes) {
    for (var i = 0; i < ct.count; i++) if (nodes.get(i) != ct.nodes[i]) return true;
    return false;
}

function __mistrimulti_ct_index(ct) {
    var r = __mistrimulti_runtime();
    var nodes = STORAGE_NODES;
    if (nodes == undefined || (nodes.count() == ct.count && r.ticks - ct.indexed < MISTRIMULTI_CT_INDEX_TICKS && !__mistrimulti_ct_replaced(ct, nodes))) return;
    ct.count = nodes.count();
    ct.nodes = [];
    for (var n = 0; n < ct.count; n++) array_push(ct.nodes, nodes.get(n));
    ct.indexed = r.ticks;
    var chests = {};
    var keys = [];
    for (var i = 0; i < nodes.count() && array_length(keys) < MISTRIMULTI_CT_CHESTS; i++) {
        var node = nodes.get(i);
        if (node[$ "inventory"] == undefined || (node.prototype[$ "interaction_chest"] == undefined && node.prototype[$ "factory"] == undefined)) continue;
        var where = __mistrimulti_ct_locate(node);
        var size = node.inventory.size();
        if (where == undefined || struct_exists(chests, where.key) || size < 1 || size > MISTRIMULTI_CT_SLOTS) continue;
        var old = ct.chests[$ where.key];
        chests[$ where.key] = is_struct(old) && old.node == node && old.size == size ? old
            : __mistrimulti_ct_chest(where.key, where.loc, node, size, r.mode == "host");
        array_push(keys, where.key);
    }
    if (LOST_AND_FOUND != undefined && array_length(keys) < MISTRIMULTI_CT_CHESTS) {
        if (!is_struct(ct[$ "lf"]) || ct.lf.inventory != LOST_AND_FOUND) {
            ct.lf = { inventory: LOST_AND_FOUND, prototype: { interaction_chest: {} }, lost_and_found: true };
        }
        var lf_key = string(LocationId.Town) + ":lost_and_found";
        var lf_size = LOST_AND_FOUND.size();
        var lf_old = ct.chests[$ lf_key];
        if (lf_size >= 1 && lf_size <= MISTRIMULTI_CT_SLOTS && !struct_exists(chests, lf_key)) {
            chests[$ lf_key] = is_struct(lf_old) && lf_old.node == ct.lf && lf_old.size == lf_size ? lf_old
                : __mistrimulti_ct_chest(lf_key, LocationId.Town, ct.lf, lf_size, r.mode == "host");
            array_push(keys, lf_key);
        }
    }
    ct.chests = chests;
    ct.keys = keys;
}

function __mistrimulti_ct_scan_set(ct) {
    var r = __mistrimulti_runtime();
    var out = [];
    var n = array_length(ct.keys);
    if (n == 0) return out;
    var window = min(n, MISTRIMULTI_CT_SCAN);
    for (var j = 0; j < window; j++) array_push(out, ct.chests[$ ct.keys[(ct.cursor + j) mod n]]);
    ct.cursor = (ct.cursor + window) mod n;
    if (window < n) {
        for (var k = 0; k < n; k++) {
            var c = ct.chests[$ ct.keys[k]];
            if (c.hot > r.ticks) array_push(out, c);
        }
    }
    return out;
}

// Items and slot states

function __mistrimulti_ct_field(it, name) {
    var v = it[$ name];
    return is_nullish(v) ? undefined : v;
}

function __mistrimulti_ct_norm(it) {
    var ac = __mistrimulti_ct_field(it, "animal_cosmetic");
    if (is_struct(ac)) ac = { animal: ac[$ "animal"], cosmetic: ac[$ "cosmetic"] };
    return { item_id: __mistrimulti_ct_field(it, "item_id"), inner_item: __mistrimulti_ct_field(it, "inner_item"),
        gold_to_gain: __mistrimulti_ct_field(it, "gold_to_gain"), cosmetic: __mistrimulti_ct_field(it, "cosmetic"),
        animal_cosmetic: ac, infusion: __mistrimulti_ct_field(it, "infusion"), auto_use: __mistrimulti_ct_field(it, "auto_use"),
        pet_cosmetic_set_name: __mistrimulti_ct_field(it, "pet_cosmetic_set_name"), date_photo: __mistrimulti_ct_field(it, "date_photo") };
}

function __mistrimulti_ct_clean(it) {
    if (!is_struct(it)) return undefined;
    var n = __mistrimulti_ct_norm(it);
    if (!is_string(n.item_id) || string_length(n.item_id) > 64 || try_string_to_item_id(n.item_id) == undefined) return undefined;
    var names = [n.inner_item, n.infusion, n.pet_cosmetic_set_name];
    for (var i = 0; i < 3; i++) {
        if (names[i] != undefined && (!is_string(names[i]) || string_length(names[i]) > 64)) return undefined;
    }
    if (n.gold_to_gain != undefined && (!is_real(n.gold_to_gain) || n.gold_to_gain < 0 || n.gold_to_gain > 1000000000)) return undefined;
    if (n.cosmetic != undefined && !is_string(n.cosmetic) && !is_real(n.cosmetic)) return undefined;
    if (n.date_photo != undefined && !is_string(n.date_photo) && !is_real(n.date_photo)) return undefined;
    if (n.auto_use != undefined && typeof(n.auto_use) != "bool") return undefined;
    var ac = n.animal_cosmetic;
    if (ac != undefined && (!is_struct(ac) || !is_string(ac.animal) || string_length(ac.animal) > 64
        || (!is_string(ac.cosmetic) && !is_real(ac.cosmetic)))) return undefined;
    if (string_byte_length(json_stringify(n)) > 400) return undefined;
    return n;
}

function __mistrimulti_ct_wire(it) {
    var out = { item_id: it.item_id };
    var names = struct_get_names(it);
    for (var i = 0; i < array_length(names); i++) {
        if (names[i] != "item_id" && it[$ names[i]] != undefined) out[$ names[i]] = it[$ names[i]];
    }
    return out;
}

function __mistrimulti_ct_live(it) {
    try {
        var live = deserialize_live_item(__mistrimulti_ct_norm(it));
        var photo = live[$ "date_photo"];
        return photo == undefined || mistrimulti_player_photo_ready(photo) ? live : undefined;
    }
    catch (e) { return undefined; }
}

function __mistrimulti_ct_item_eq(a, b) {
    if (a == undefined || b == undefined) return false;
    if (json_stringify(a) == json_stringify(b)) return true;
    var x = __mistrimulti_ct_live(a);
    var y = __mistrimulti_ct_live(b);
    return x != undefined && y != undefined && x.partial_eq(y);
}

function __mistrimulti_ct_state(slot) {
    if (slot.item == undefined || slot.count <= 0) return { it: undefined, n: 0 };
    return { it: __mistrimulti_ct_norm(slot.item.serialize()), n: slot.count };
}

function __mistrimulti_ct_same(a, b) {
    return a.n == b.n && (a.n == 0 || __mistrimulti_ct_item_eq(a.it, b.it));
}

function __mistrimulti_ct_cap(it) {
    var live = __mistrimulti_ct_live(it);
    return live == undefined ? 1 : live.prototype.max_stack;
}

// Packs

function __mistrimulti_ct_pack_new() {
    return { t: [], s: [], keys: {}, bytes: 0 };
}

function __mistrimulti_ct_pack_add(p, i, st) {
    var ti = -1;
    if (st.n > 0) {
        var text = json_stringify(st.it);
        ti = p.keys[$ text];
        if (ti == undefined) {
            ti = array_length(p.t);
            p.keys[$ text] = ti;
            array_push(p.t, __mistrimulti_ct_wire(st.it));
            p.bytes += string_byte_length(text) + 2;
        }
    }
    array_push(p.s, [i, ti, st.n]);
    p.bytes += 14;
}

function __mistrimulti_ct_unpack(p, size) {
    if (!is_struct(p) || !is_array(p[$ "t"]) || !is_array(p[$ "s"])) return undefined;
    if (array_length(p.t) > MISTRIMULTI_CT_TABLE || array_length(p.s) > MISTRIMULTI_CT_SLOTS) return undefined;
    var items = [];
    for (var i = 0; i < array_length(p.t); i++) {
        var it = __mistrimulti_ct_clean(p.t[i]);
        if (it == undefined) return undefined;
        array_push(items, it);
    }
    var out = [];
    for (var j = 0; j < array_length(p.s); j++) {
        var e = p.s[j];
        if (!is_array(e) || array_length(e) != 3 || !is_real(e[0]) || !is_real(e[1]) || !is_real(e[2])) return undefined;
        if (e[0] != floor(e[0]) || e[0] < 0 || e[0] >= size || e[1] != floor(e[1]) || e[1] < -1 || e[1] >= array_length(items)) return undefined;
        if (e[2] != floor(e[2]) || e[2] < 0 || e[2] > MISTRIMULTI_CT_COUNT || (e[1] < 0) != (e[2] == 0)) return undefined;
        array_push(out, { i: e[0], st: e[1] < 0 ? { it: undefined, n: 0 } : { it: items[e[1]], n: e[2] } });
    }
    return out;
}

// The player's side of a movement

function __mistrimulti_ct_take_from(inv, live, n) {
    var taken = 0;
    for (var pass = 0; pass < 2 && taken < n; pass++) {
        for (var i = 0; i < inv.size() && taken < n; i++) {
            var slot = inv.slot(i);
            if (slot.item == undefined || slot.count <= 0) continue;
            var match = pass == 0 ? slot.item.partial_eq(live) : slot.item.item_id == live.item_id;
            if (!match) continue;
            var k = min(slot.count, n - taken);
            slot.remove(k);
            taken += k;
        }
    }
    return taken;
}

function __mistrimulti_ct_player_remove(it, n) {
    var live = __mistrimulti_ct_live(it);
    if (live == undefined || n <= 0) return 0;
    var left = n;
    var menu = ANCHOR.get_menu(Menu.Storage);
    if (menu != undefined && menu[$ "left_menu"] != undefined) left -= __mistrimulti_ct_take_from(menu.left_menu.hand, live, left);
    left -= __mistrimulti_ct_take_from(ARI.inventory, live, left);
    return n - left;
}

function __mistrimulti_ct_player_give(it, n) {
    var live = __mistrimulti_ct_live(it);
    if (live == undefined || n <= 0) return;
    var owed = __mistrimulti_ct().owed;
    for (var i = array_length(owed) - 1; i >= 0 && n > 0; i--) {
        if (!__mistrimulti_ct_item_eq(owed[i].it, it)) continue;
        var pay = min(owed[i].n, n);
        owed[i].n -= pay;
        n -= pay;
        if (owed[i].n <= 0) array_delete(owed, i, 1);
    }
    if (n > 0) ARI.give_item(live, n, false, false, false);
}

function __mistrimulti_ct_take_back(it, n) {
    var left = n - __mistrimulti_ct_player_remove(it, n);
    var ct = __mistrimulti_ct();
    for (var k = 0; k < array_length(ct.keys) && left > 0; k++) {
        var c = ct.chests[$ ct.keys[k]];
        for (var i = 0; i < c.size && left > 0; i++) {
            if (c.hold[i]) continue;
            var slot = c.node.inventory.slot(i);
            // a night may have emptied the slot while the move still waits
            var local = ct.nighted && c.eod && c.wait[i] && c.want[i] != undefined ? c.want[i] : __mistrimulti_ct_state(slot);
            var base = c.base[i];
            if (local.n == 0 || !__mistrimulti_ct_item_eq(local.it, it)) continue;
            var added = local.n - (base.n > 0 && __mistrimulti_ct_item_eq(base.it, it) ? base.n : 0);
            if (added <= 0) continue;
            var cut = min(added, left);
            __mistrimulti_ct_write(c, i, local.n - cut > 0 ? { it: local.it, n: local.n - cut } : { it: undefined, n: 0 });
            c.seen[i] = -1;
            if (c.wait[i]) c.want[i] = __mistrimulti_ct_state(slot); // a move that still waits must not bring these back
            left -= cut;
        }
    }
    if (left > 0) {
        array_push(ct.owed, { it: it, n: left });
        mmapi_warn_rate_limited("mistrimulti_containers", "mistrimulti", "A refused chest move could not take back " + string(left) + " items.");
    }
}

function __mistrimulti_ct_flow(acc, it, n) {
    if (n == 0) return;
    if (acc != undefined) array_push(acc, { it: it, n: n });
    else if (n > 0) __mistrimulti_ct_player_give(it, n);
    else __mistrimulti_ct_take_back(it, -n);
}

// The chest goes away: undo what this player did in it and the host was never told
function mistrimulti_ct_unsent_back(node) {
    var r = __mistrimulti_runtime();
    if (r.mode != "join" || !is_struct(r[$ "ct"])) return;
    var ct = __mistrimulti_ct();
    for (var k = 0; k < array_length(ct.keys); k++) {
        var c = ct.chests[$ ct.keys[k]];
        if (c == undefined || c.node != node) continue;
        var acc = [];
        for (var i = 0; i < c.size; i++) {
            if (c.node.inventory.slot(i).updates != c.seen[i]) __mistrimulti_ct_unflow(__mistrimulti_ct_state(c.node.inventory.slot(i)), c.base[i], acc);
        }
        c.gone = true;
        __mistrimulti_ct_settle(acc);
        return;
    }
}

function __mistrimulti_ct_settle(acc) {
    var net = [];
    for (var i = 0; i < array_length(acc); i++) {
        var found = -1;
        for (var j = 0; j < array_length(net) && found < 0; j++) if (__mistrimulti_ct_item_eq(net[j].it, acc[i].it)) found = j;
        if (found >= 0) net[found].n += acc[i].n;
        else array_push(net, { it: acc[i].it, n: acc[i].n });
    }
    for (var g = 0; g < array_length(net); g++) if (net[g].n > 0) __mistrimulti_ct_player_give(net[g].it, net[g].n);
    for (var t = 0; t < array_length(net); t++) if (net[t].n < 0) __mistrimulti_ct_take_back(net[t].it, -net[t].n);
}

function __mistrimulti_ct_unflow(from, to, acc) {
    if (from.n > 0 && to.n > 0 && __mistrimulti_ct_item_eq(from.it, to.it)) {
        __mistrimulti_ct_flow(acc, to.it, from.n - to.n);
        return;
    }
    __mistrimulti_ct_flow(acc, from.it, from.n);
    __mistrimulti_ct_flow(acc, to.it, -to.n);
}

// The replica

function __mistrimulti_ct_write(c, i, st) {
    var slot = c.node.inventory.slot(i);
    if (st.n <= 0) {
        slot.item = undefined;
        slot.count = 0;
    } else {
        var live = __mistrimulti_ct_live(st.it);
        if (live == undefined) return;
        slot.item = live;
        slot.count = st.n;
    }
    slot.updates += 1;
}

function __mistrimulti_ct_compatible(st, it) {
    return st.n == 0 || __mistrimulti_ct_item_eq(st.it, it);
}

function __mistrimulti_ct_reconcile(c, i, auth, ref) {
    var slot = c.node.inventory.slot(i);
    var local = __mistrimulti_ct_state(slot);
    if (__mistrimulti_ct_same(local, ref)) {
        if (!__mistrimulti_ct_same(local, auth)) __mistrimulti_ct_write(c, i, auth);
        c.base[i] = auth;
        c.seen[i] = slot.updates;
        return;
    }
    var it = auth.n > 0 ? auth.it : (ref.n > 0 ? ref.it : local.it);
    if (__mistrimulti_ct_compatible(ref, it) && __mistrimulti_ct_compatible(local, it) && __mistrimulti_ct_compatible(auth, it)) {
        var n = local.n + auth.n - ref.n;
        var cap = __mistrimulti_ct_cap(it);
        if (n < 0) {
            __mistrimulti_ct_take_back(it, -n);
            n = 0;
        } else if (n > cap) {
            __mistrimulti_ct_player_give(it, n - cap);
            n = cap;
        }
        __mistrimulti_ct_write(c, i, n > 0 ? { it: it, n: n } : { it: undefined, n: 0 });
        c.base[i] = auth;
        c.seen[i] = -1;
        return;
    }
    __mistrimulti_ct_unflow(local, ref);
    __mistrimulti_ct_write(c, i, auth);
    c.base[i] = auth;
    c.seen[i] = slot.updates;
}

// Host

function __mistrimulti_ct_here(peer, c) {
    var room = peer[$ "room"];
    if (!is_string(room)) return false;
    var grid = c.node[$ "parent_grid"];
    if (grid != undefined && grid[$ "dyn_index"] != undefined) return room == mistrimulti_room_of_grid(grid);
    var prefix = location_id_to_string(c.loc) + ":";
    return string_copy(room, 1, string_length(prefix)) == prefix;
}

function __mistrimulti_ct_parse_tx(c, data) {
    var t = data[$ "t"];
    var o = data[$ "o"];
    if (!is_array(t) || !is_array(o) || array_length(t) > MISTRIMULTI_CT_TABLE || array_length(o) < 1 || array_length(o) > MISTRIMULTI_CT_OPS) return undefined;
    var items = [];
    for (var i = 0; i < array_length(t); i++) {
        var it = __mistrimulti_ct_clean(t[i]);
        if (it == undefined || it.auto_use == true) return undefined;
        array_push(items, it);
    }
    var ops = [];
    var used = {};
    for (var j = 0; j < array_length(o); j++) {
        var e = o[j];
        if (!is_array(e) || array_length(e) != 5) return undefined;
        for (var q = 0; q < 5; q++) if (!is_real(e[q]) || e[q] != floor(e[q])) return undefined;
        if (e[0] < 0 || e[0] >= c.size || struct_exists(used, string(e[0]))) return undefined;
        used[$ string(e[0])] = true;
        var removes = e[1] >= 0;
        var adds = e[3] >= 0;
        if (!removes && !adds) return undefined;
        if (removes && (e[1] >= array_length(items) || e[2] < 1 || e[2] > MISTRIMULTI_CT_COUNT)) return undefined;
        if (adds && (e[3] >= array_length(items) || e[4] < 1 || e[4] > MISTRIMULTI_CT_COUNT)) return undefined;
        if ((!removes && (e[1] != -1 || e[2] != 0)) || (!adds && (e[3] != -1 || e[4] != 0))) return undefined;
        array_push(ops, { i: e[0], ri: e[1], rn: e[2], ai: e[3], an: e[4] });
    }
    return { items: items, ops: ops };
}

function __mistrimulti_ct_only_takes(tx) {
    for (var j = 0; j < array_length(tx.ops); j++) if (tx.ops[j].ai >= 0) return false;
    return true;
}

function __mistrimulti_ct_machine_settle(node) {
    var f = node.prototype[$ "factory"];
    if (f == undefined || node[$ "production_request"] == undefined || node.inventory.total_items() == f.inventory_size) return;
    node.production_request = undefined;
    node.production_tier = undefined;
}

// The host is naming the building these materials are for
function __mistrimulti_ct_building(node) {
    var r = __mistrimulti_runtime();
    if (r[$ "site_box"] != node) return false;
    try { if (ANCHOR.popup_is_open()) return true; }
    catch (e) {}
    r.site_box = undefined;
    return false;
}

function __mistrimulti_ct_apply(c, tx, saved) {
    for (var j = 0; j < array_length(tx.ops); j++) {
        var op = tx.ops[j];
        var slot = c.node.inventory.slot(op.i);
        array_push(saved, { slot: slot, item: slot.item, count: slot.count });
        if (op.ri >= 0) {
            if (__mistrimulti_ct_building(c.node)) return false;
            var take = __mistrimulti_ct_live(tx.items[op.ri]);
            if (take == undefined || slot.item == undefined || slot.count < op.rn || !slot.item.partial_eq(take)) return false;
            slot.remove(op.rn);
        }
        if (op.ai >= 0) {
            var put = __mistrimulti_ct_live(tx.items[op.ai]);
            if (put == undefined || slot.room_for_item(put) < op.an || !__mistrimulti_ct_machine_takes(c.node, put)) return false;
            slot.add(put, op.an);
        }
    }
    return true;
}

function __mistrimulti_ct_machine_takes(node, item) {
    var f = node.prototype[$ "factory"];
    if (f == undefined) return true;
    var tags = item.prototype.tags;
    for (var i = 0; i < array_length(f.legal_tags); i++) if (!tags.contains(f.legal_tags[i])) return false;
    for (var j = 0; j < array_length(f.illegal_tags); j++) if (tags.contains(f.illegal_tags[j])) return false;
    return true;
}

function mistrimulti_chest_tx_request(player, data, ctx) {
    var r = __mistrimulti_runtime();
    if (r.mode != "host" || player == r.id || !is_struct(data) || !is_array(data[$ "x"])) return { ok: false, why: "bad" };
    var parts = data.x;
    if (array_length(parts) < 1 || array_length(parts) > MISTRIMULTI_CT_PARTS || string_byte_length(json_stringify(data)) > MISTRIMULTI_CT_TX_LIMIT) return { ok: false, why: "bad" };
    var peer = mistrimulti_peer_seen(player);
    if (!is_struct(peer) || peer[$ "active"] != true) return { ok: false, why: "away" };
    var ct = __mistrimulti_ct();
    __mistrimulti_ct_index(ct);
    var plan = [];
    var named = {};
    for (var p = 0; p < array_length(parts); p++) {
        var part = parts[p];
        if (!is_struct(part) || !is_string(part[$ "k"]) || string_length(part.k) > 64 || struct_exists(named, part.k)) return { ok: false, why: "bad" };
        named[$ part.k] = true;
        var c = ct.chests[$ part.k];
        if (!is_struct(c)) return { ok: false, why: "unknown" };
        var tx = __mistrimulti_ct_parse_tx(c, part);
        if (!__mistrimulti_ct_here(peer, c) && !(data[$ "cr"] == true && tx != undefined && __mistrimulti_ct_only_takes(tx))) return { ok: false, why: "away" };
        if (tx == undefined) return { ok: false, why: "bad" };
        array_push(plan, { c: c, tx: tx });
    }
    var saved = [];
    var good = true;
    try {
        for (var q = 0; q < array_length(plan) && good; q++) good = __mistrimulti_ct_apply(plan[q].c, plan[q].tx, saved);
    } catch (e) {
        good = false;
        mmapi_warn_rate_limited("mistrimulti_containers", "mistrimulti", "A chest transaction failed: " + string(e));
    }
    if (!good) {
        for (var b = array_length(saved) - 1; b >= 0; b--) {
            saved[b].slot.item = saved[b].item;
            saved[b].slot.count = saved[b].count;
            saved[b].slot.updates += 1;
        }
    }
    var out = [];
    var flows = [];
    var budget = MISTRIMULTI_CT_PACK_BYTES;
    for (var n = 0; n < array_length(plan); n++) {
        var pc = plan[n].c;
        var pack = __mistrimulti_ct_pack_new();
        if (good) {
            pc.rev++;
            pc.hot = r.ticks + MISTRIMULTI_CT_HOT_TICKS;
            __mistrimulti_ct_machine_settle(pc.node);
        }
        for (var m = 0; m < array_length(plan[n].tx.ops) && (good || pack.bytes < budget); m++) {
            var o = plan[n].tx.ops[m];
            var s = pc.node.inventory.slot(o.i);
            var st = __mistrimulti_ct_state(s);
            __mistrimulti_ct_pack_add(pack, o.i, st);
            if (!good) continue;
            pc.base[o.i] = st;
            pc.seen[o.i] = s.updates;
            if (o.ri >= 0) array_push(flows, { it: plan[n].tx.items[o.ri], n: o.rn });
            if (o.ai >= 0) array_push(flows, { it: plan[n].tx.items[o.ai], n: -o.an });
        }
        budget -= pack.bytes;
        array_push(out, { k: pc.k, v: pc.rev, t: pack.t, s: pack.s });
    }
    if (!good) return { ok: false, why: "conflict", x: out };
    mistrimulti_ct_record_apply(player, flows);
    return { ok: true, x: out };
}

function mistrimulti_ct_record_apply(player, flows) {
    var r = __mistrimulti_runtime();
    try {
        var session = r.player_sessions[player];
        var peer = r.peers[player];
        if (r.mode != "host" || !is_struct(session) || !is_struct(peer) || session.uid != peer[$ "uid"]) return false;
        var bound = r[$ "trust_bound"];
        if (bound != undefined && !bound(player, session.uid)) return false;
        // a record that waits for a full disk is written after this one and must know the change too
        var kept = session[$ "unsaved"];
        if (is_struct(kept)) {
            var late = json_parse(kept.text);
            for (var k = 0; k < array_length(flows); k++) {
                if (flows[k].n > 0) __mistrimulti_ct_json_add(late.inventory, flows[k].it, flows[k].n);
                else __mistrimulti_ct_json_remove(late.inventory, flows[k].it, -flows[k].n);
            }
            kept.text = json_stringify(late);
        }
        var saved = mistrimulti_player_load(session.uid);
        if (saved == undefined || !is_array(saved.data[$ "inventory"])) return false;
        var changed = false;
        for (var f = 0; f < array_length(flows); f++) {
            var flow = flows[f];
            var moved = flow.n > 0 ? __mistrimulti_ct_json_add(saved.data.inventory, flow.it, flow.n)
                : __mistrimulti_ct_json_remove(saved.data.inventory, flow.it, -flow.n);
            if (moved > 0) changed = true;
        }
        return changed && mistrimulti_player_store(session.uid, saved.revision, saved.data);
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_containers", "mistrimulti", "A player record could not be updated: " + string(e));
        return false;
    }
}

function __mistrimulti_ct_json_add(slots, it, n) {
    var live = __mistrimulti_ct_live(it);
    if (live == undefined) return 0;
    var cap = live.prototype.max_stack;
    var left = n;
    for (var pass = 0; pass < 2 && left > 0; pass++) {
        for (var i = 0; i < array_length(slots) && left > 0; i++) {
            var s = slots[i];
            if (!is_struct(s) || !is_real(s[$ "count"])) continue;
            var has = is_struct(s[$ "item"]) && s.count > 0;
            if (pass == 0 && has && __mistrimulti_ct_item_eq(__mistrimulti_ct_norm(s.item), it) && s.count < cap) {
                var more = min(cap - s.count, left);
                s.count += more;
                left -= more;
            } else if (pass == 1 && !has && is_array(s[$ "required_tags"]) && array_length(s.required_tags) == 0) {
                var put = min(cap, left);
                s.item = __mistrimulti_ct_norm(it);
                s.count = put;
                left -= put;
            }
        }
    }
    return n - left;
}

function __mistrimulti_ct_json_remove(slots, it, n) {
    var left = n;
    for (var i = 0; i < array_length(slots) && left > 0; i++) {
        var s = slots[i];
        if (!is_struct(s) || !is_real(s[$ "count"]) || !is_struct(s[$ "item"]) || s.count <= 0) continue;
        if (!__mistrimulti_ct_item_eq(__mistrimulti_ct_norm(s.item), it)) continue;
        var less = min(s.count, left);
        s.count -= less;
        left -= less;
        if (s.count <= 0) {
            s.count = 0;
            s.item = undefined;
        }
    }
    return n - left;
}

// Host

function __mistrimulti_ct_scan_host(ct) {
    var set = __mistrimulti_ct_scan_set(ct);
    for (var x = 0; x < array_length(set); x++) {
        var c = set[x];
        var inv = c.node.inventory;
        var pack = undefined;
        var pending = [];
        for (var i = 0; i < c.size; i++) {
            var slot = inv.slot(i);
            if (slot.updates == c.seen[i]) continue;
            var st = __mistrimulti_ct_state(slot);
            if (__mistrimulti_ct_same(st, c.base[i])) {
                c.seen[i] = slot.updates;
                if (c.wait[i]) {
                    c.wait[i] = false;
                    c.open_at = -100000;
                    __mistrimulti_ct_resync(c);
                }
                continue;
            }
            if (pack == undefined) pack = __mistrimulti_ct_pack_new();
            __mistrimulti_ct_pack_add(pack, i, st);
            array_push(pending, { i: i, st: st, u: slot.updates });
            if (pack.bytes >= MISTRIMULTI_CT_PACK_BYTES) {
                if (!__mistrimulti_ct_flush(c, pack, pending)) return;
                pack = undefined;
                pending = [];
            }
        }
        if (pack != undefined && !__mistrimulti_ct_flush(c, pack, pending)) return;
    }
}

function __mistrimulti_ct_flush(c, pack, pending) {
    c.rev++;
    if (!mistrimulti_event_emit("chest_state", { k: c.k, v: c.rev, t: pack.t, s: pack.s })) {
        c.rev--;
        return false;
    }
    c.hot = __mistrimulti_runtime().ticks + MISTRIMULTI_CT_HOT_TICKS;
    for (var j = 0; j < array_length(pending); j++) {
        c.base[pending[j].i] = pending[j].st;
        c.seen[pending[j].i] = pending[j].u;
    }
    return true;
}

// The picture on a chest and its "use in crafting" switch

function __mistrimulti_ct_has_look(c) {
    return c.node.prototype[$ "interaction_chest"] != undefined && c.node[$ "use_in_crafting"] != undefined;
}

function __mistrimulti_ct_look(c) {
    var icon = c.node[$ "chest_icon"];
    return { k: c.k, i: icon == undefined ? "" : chest_icon_to_string(icon), u: c.node.use_in_crafting == true ? 1 : 0 };
}

function __mistrimulti_ct_set_look(c, look) {
    if (!is_struct(look) || !is_string(look[$ "i"]) || !is_real(look[$ "u"]) || !__mistrimulti_ct_has_look(c)) return false;
    var icon = undefined;
    if (look.i != "") {
        for (var i = 0; i < ChestIcon.LEN && icon == undefined; i++) if (chest_icon_to_string(i) == look.i) icon = i;
        if (icon == undefined) return false;
    }
    c.node.chest_icon = icon;
    c.node.use_in_crafting = look.u == 1;
    return true;
}

function __mistrimulti_ct_scan_looks(ct) {
    var r = __mistrimulti_runtime();
    for (var n = 0; n < array_length(ct.keys); n++) {
        var c = ct.chests[$ ct.keys[n]];
        if (!c.looked || (c.icon == c.node[$ "chest_icon"] && c.craft == c.node[$ "use_in_crafting"]) || !__mistrimulti_ct_has_look(c)) continue;
        var sent = r.mode == "host" ? mistrimulti_event_emit("chest_look", __mistrimulti_ct_look(c))
            : mistrimulti_event_request("chest_look", __mistrimulti_ct_look(c)) != undefined;
        if (!sent) return;
        c.icon = c.node[$ "chest_icon"];
        c.craft = c.node.use_in_crafting;
    }
}

function mistrimulti_chest_look_request(player, data, ctx) {
    var r = __mistrimulti_runtime();
    var c = __mistrimulti_ct_chest_of(data);
    if (r.mode != "host" || player == r.id || !is_struct(c)) return { ok: false };
    var peer = r.peers[player];
    if (is_struct(peer) && __mistrimulti_ct_here(peer, c) && __mistrimulti_ct_set_look(c, data)) return { ok: true };
    if (__mistrimulti_ct_has_look(c)) mistrimulti_event_emit("chest_look", __mistrimulti_ct_look(c), player);
    return { ok: false };
}

function mistrimulti_chest_look_event(player, data, ctx) {
    if (__mistrimulti_runtime().mode != "join" || player != 0) return true;
    var c = __mistrimulti_ct_chest_of(data);
    if (is_struct(c)) __mistrimulti_ct_take_look(c, data);
    return true;
}

function __mistrimulti_ct_take_look(c, look) {
    if (!__mistrimulti_ct_set_look(c, look)) return;
    c.looked = true;
    c.icon = c.node.chest_icon;
    c.craft = c.node.use_in_crafting;
}

function __mistrimulti_ct_slice(c, from) {
    var pack = __mistrimulti_ct_pack_new();
    var i = from;
    while (i < c.size && pack.bytes < MISTRIMULTI_CT_PACK_BYTES) {
        __mistrimulti_ct_pack_add(pack, i, __mistrimulti_ct_state(c.node.inventory.slot(i)));
        i++;
    }
    var data = { k: c.k, v: c.rev, n: c.size, t: pack.t, s: pack.s, e: i >= c.size };
    if (data.e && __mistrimulti_ct_has_look(c)) data.lk = __mistrimulti_ct_look(c);
    return { next: i, data: data };
}

function mistrimulti_chest_open_request(player, data, ctx) {
    var r = __mistrimulti_runtime();
    if (r.mode != "host" || player == r.id || !is_struct(data) || !is_string(data[$ "k"]) || string_length(data.k) > 64) return { ok: false };
    var ct = __mistrimulti_ct();
    __mistrimulti_ct_index(ct);
    var c = ct.chests[$ data.k];
    if (!is_struct(c)) return { ok: false, k: data.k };
    var parts = [];
    var next = 0;
    while (next < c.size) {
        var part = __mistrimulti_ct_slice(c, next);
        array_push(parts, part.data);
        next = part.next;
    }
    if (!mistrimulti_event_can_emit(array_length(parts) + 2)) return false;
    for (var i = 0; i < array_length(parts); i++) mistrimulti_event_emit("chest_snap", parts[i], player);
    c.hot = r.ticks + MISTRIMULTI_CT_HOT_TICKS;
    return { ok: true, k: c.k, v: c.rev };
}

function __mistrimulti_ct_stream(ct) {
    var r = __mistrimulti_runtime();
    var budget = MISTRIMULTI_CT_STREAM_EVENTS;
    for (var slot = 1; slot < 8 && budget > 0; slot++) {
        var s = ct.snaps[slot];
        if (!is_struct(s)) continue;
        if (!is_array(s.order)) {
            var peer = r.peers[slot];
            var room = is_struct(peer) && is_string(peer[$ "room"]) ? peer.room : "";
            var near = [];
            var far = [];
            for (var k = 0; k < array_length(ct.keys); k++) {
                var c0 = ct.chests[$ ct.keys[k]];
                var prefix = location_id_to_string(c0.loc) + ":";
                if (string_copy(room, 1, string_length(prefix)) == prefix) array_push(near, ct.keys[k]);
                else array_push(far, ct.keys[k]);
            }
            for (var f = 0; f < array_length(far); f++) array_push(near, far[f]);
            s.order = near;
            s.pos = 0;
            s.from = 0;
        }
        while (budget > 0 && s.pos < array_length(s.order)) {
            if (mistrimulti_event_backlog() >= 16 || !mistrimulti_event_can_emit(2)) return;
            var c = ct.chests[$ s.order[s.pos]];
            if (!is_struct(c)) {
                s.pos++;
                s.from = 0;
                continue;
            }
            var part = __mistrimulti_ct_slice(c, s.from);
            if (!mistrimulti_event_emit("chest_snap", part.data, slot)) {
                ct.snaps[slot] = undefined;
                break;
            }
            budget--;
            s.from = part.next;
            if (s.from >= c.size) {
                s.pos++;
                s.from = 0;
            }
        }
        if (is_struct(ct.snaps[slot]) && s.pos >= array_length(s.order)) ct.snaps[slot] = undefined;
    }
}

// Guest

function __mistrimulti_ct_build_tx(c, dirty) {
    var t = [];
    var index = {};
    var ops = [];
    for (var j = 0; j < array_length(dirty); j++) {
        var d = dirty[j];
        var ri = -1;
        var rn = 0;
        var ai = -1;
        var an = 0;
        var same = d.pre.n > 0 && d.now.n > 0 && __mistrimulti_ct_item_eq(d.pre.it, d.now.it);
        if (same && d.now.n < d.pre.n) {
            ri = __mistrimulti_ct_table(t, index, d.pre.it);
            rn = d.pre.n - d.now.n;
        } else if (same) {
            ai = __mistrimulti_ct_table(t, index, d.now.it);
            an = d.now.n - d.pre.n;
        } else {
            if (d.pre.n > 0) {
                ri = __mistrimulti_ct_table(t, index, d.pre.it);
                rn = d.pre.n;
            }
            if (d.now.n > 0) {
                ai = __mistrimulti_ct_table(t, index, d.now.it);
                an = d.now.n;
            }
        }
        array_push(ops, [d.i, ri, rn, ai, an]);
    }
    return { k: c.k, t: t, o: ops };
}

function __mistrimulti_ct_table(t, index, it) {
    var text = json_stringify(it);
    var known = index[$ text];
    if (known == undefined) {
        known = array_length(t);
        index[$ text] = known;
        array_push(t, __mistrimulti_ct_wire(it));
    }
    return known;
}

function __mistrimulti_ct_revert(groups) {
    var acc = [];
    for (var g = 0; g < array_length(groups); g++) {
        var c = groups[g].c;
        for (var j = 0; j < array_length(groups[g].dirty); j++) {
            var d = groups[g].dirty[j];
            __mistrimulti_ct_unflow(d.now, d.pre, acc);
            __mistrimulti_ct_write(c, d.i, d.pre);
            c.seen[d.i] = c.node.inventory.slot(d.i).updates;
        }
    }
    __mistrimulti_ct_settle(acc);
    mmapi_warn_rate_limited("mistrimulti_containers", "mistrimulti", "A chest change was too large and was undone.");
}

function __mistrimulti_ct_sleeping() {
    return ARI != undefined && (ARI[$ "end_of_day_status"] != undefined || ARI[$ "end_of_day_sequence"] == true);
}

// This guest's sell screen is coming: its bins must still hold what it will count.
function __mistrimulti_ct_selling() {
    if (ARI == undefined || ARI[$ "end_of_day_sequence"] == true) return false;
    var clock = __mistrimulti_runtime()[$ "clock"];
    return ARI[$ "end_of_day_status"] != undefined || (is_struct(clock) && clock[$ "eod_day"] == total_days());
}

function __mistrimulti_ct_collect(ct) {
    var set = __mistrimulti_ct_scan_set(ct);
    var sleeping = __mistrimulti_ct_sleeping();
    var groups = [];
    for (var x = 0; x < array_length(set); x++) {
        var c = set[x];
        var dirty = [];
        var emptied = false;
        for (var i = 0; i < c.size; i++) {
            if (c.hold[i]) continue;
            var slot = c.node.inventory.slot(i);
            if (slot.updates == c.seen[i]) continue;
            var st = __mistrimulti_ct_state(slot);
            if (ct.nighted && c.eod && c.wait[i] && c.want[i] != undefined && !__mistrimulti_ct_same(st, c.want[i])) {
                __mistrimulti_ct_write(c, i, c.want[i]);
                st = c.want[i];
            }
            if (__mistrimulti_ct_same(st, c.base[i])) {
                c.seen[i] = slot.updates;
                if (c.wait[i]) {
                    c.wait[i] = false;
                    c.open_at = -100000;
                    __mistrimulti_ct_resync(c);
                }
            } else if (sleeping && !c.wait[i] && ct.nighted) {
                c.base[i] = st;
                c.seen[i] = slot.updates;
                if (c.eod) emptied = true;
            } else {
                array_push(dirty, { i: i, pre: c.base[i], now: st, u: slot.updates });
            }
        }
        if (array_length(dirty) > 0) array_push(groups, { c: c, dirty: dirty });
        if (emptied) __mistrimulti_ct_resync(c);
    }
    return groups;
}

function __mistrimulti_ct_part_states(tx) {
    var out = [];
    for (var m = 0; m < array_length(tx.parts); m++) {
        var left = [];
        for (var s = 0; s < array_length(tx.parts[m].slots); s++) array_push(left, __mistrimulti_ct_state(tx.parts[m].c.node.inventory.slot(tx.parts[m].slots[s])));
        array_push(out, left);
    }
    return out;
}

// Awake again: this guest's own sale emptied moves the host was never told about
function __mistrimulti_ct_dawn(ct) {
    for (var k = 0; k < array_length(ct.keys); k++) {
        var c = ct.chests[$ ct.keys[k]];
        if (!c.eod) continue;
        for (var i = 0; i < c.size; i++) {
            if (c.hold[i] || !c.wait[i] || c.want[i] == undefined) continue;
            if (__mistrimulti_ct_same(__mistrimulti_ct_state(c.node.inventory.slot(i)), c.want[i])) continue;
            __mistrimulti_ct_write(c, i, c.want[i]);
            c.seen[i] = -1;
        }
    }
}

// This guest's sale ran while an answer was missing: what it emptied is no "take" in the morning
function __mistrimulti_ct_sold(ct) {
    for (var k = 0; k < array_length(ct.keys); k++) {
        var c = ct.chests[$ ct.keys[k]];
        if (!c.eod) continue;
        var emptied = false;
        for (var i = 0; i < c.size; i++) {
            var slot = c.node.inventory.slot(i);
            if (c.hold[i] || c.wait[i] || slot.updates == c.seen[i]) continue;
            c.base[i] = __mistrimulti_ct_state(slot);
            c.seen[i] = slot.updates;
            emptied = true;
        }
        if (emptied) __mistrimulti_ct_resync(c);
    }
}

// In bed, an earlier answer still missing: what this player moved since is not the night's doing
function __mistrimulti_ct_keep(ct) {
    var set = __mistrimulti_ct_scan_set(ct);
    for (var x = 0; x < array_length(set); x++) {
        var c = set[x];
        for (var i = 0; i < c.size; i++) {
            var slot = c.node.inventory.slot(i);
            if (c.hold[i] || slot.updates == c.seen[i]) continue;
            var st = __mistrimulti_ct_state(slot);
            if (!c.wait[i] && __mistrimulti_ct_same(st, c.base[i])) continue;
            c.wait[i] = true;
            c.want[i] = st;
        }
    }
}

function __mistrimulti_ct_scan_guest(ct) {
    if (ANCHOR.get_menu(Menu.Crafting) != undefined) ct.crafted = true;
    if (!__mistrimulti_ct_selling()) {
        for (var i = 0; i < array_length(ct.keys); i++) {
            var c = ct.chests[$ ct.keys[i]];
            if (!c.stale) continue;
            c.stale = false;
            c.open_at = -100000;
            __mistrimulti_ct_resync(c);
        }
    }
    var waiting = struct_get_names(ct.txs);
    // the night empties the shipping bin while an answer is still missing: that is no "take"
    var asleep = __mistrimulti_ct_sleeping();
    // from the sale on, what changes in the bins is the night's doing, not this player's
    if (ct.nighted && !asleep) __mistrimulti_ct_dawn(ct);
    ct.nighted = asleep && (ct.nighted || ARI[$ "end_of_day_sequence"] == true);
    for (var w = 0; w < array_length(waiting); w++) {
        var night = ct.txs[$ waiting[w]];
        if (ct.nighted) night.slept = true;
        else if (asleep) night.evening = __mistrimulti_ct_part_states(night);
        else if (night[$ "slept"] == true && night[$ "morning"] == undefined) night.morning = __mistrimulti_ct_part_states(night);
    }
    if (array_length(waiting) > 0) {
        if (ct.nighted) __mistrimulti_ct_sold(ct);
        else if (asleep) __mistrimulti_ct_keep(ct);
        return;
    }
    var groups = __mistrimulti_ct_collect(ct);
    if (array_length(groups) > 0) __mistrimulti_ct_send(ct, groups);
}

function __mistrimulti_ct_send(ct, groups) {
    var r = __mistrimulti_runtime();
    var parts = [];
    var fit = [];
    var rest = [];
    var bytes = 40;
    for (var g = 0; g < array_length(groups); g++) {
        var part = __mistrimulti_ct_build_tx(groups[g].c, groups[g].dirty);
        var size = string_byte_length(json_stringify(part)) + 1;
        if (array_length(groups[g].dirty) > MISTRIMULTI_CT_OPS || array_length(part.t) > MISTRIMULTI_CT_TABLE
            || 40 + size > MISTRIMULTI_CT_TX_BYTES) {
            __mistrimulti_ct_revert([groups[g]]);
        } else if (array_length(parts) >= MISTRIMULTI_CT_PARTS || bytes + size > MISTRIMULTI_CT_TX_BYTES) {
            array_push(rest, groups[g]);
        } else {
            bytes += size;
            array_push(parts, part);
            array_push(fit, groups[g]);
        }
    }
    // crafting may draw on more chests than one request holds: the others follow with the next request
    for (var q = 0; q < array_length(rest); q++) {
        for (var z = 0; z < array_length(rest[q].dirty); z++) {
            var later = rest[q].dirty[z];
            rest[q].c.wait[later.i] = true;
            rest[q].c.want[later.i] = later.now;
        }
    }
    groups = fit;
    if (array_length(parts) == 0) return;
    var data = { x: parts };
    if (ct.crafted) data.cr = true;
    var rid = mistrimulti_event_request("chest_tx", data);
    if (rid == undefined) {
        for (var a = 0; a < array_length(groups); a++) {
            for (var j = 0; j < array_length(groups[a].dirty); j++) {
                groups[a].c.seen[groups[a].dirty[j].i] = -1;
                groups[a].c.wait[groups[a].dirty[j].i] = true;
                groups[a].c.want[groups[a].dirty[j].i] = groups[a].dirty[j].now;
            }
        }
        return;
    }
    ct.crafted = ANCHOR.get_menu(Menu.Crafting) != undefined || (ct.crafted && array_length(rest) > 0);
    var rec = { parts: [] };
    for (var b = 0; b < array_length(groups); b++) {
        var c = groups[b].c;
        var sub = { k: c.k, c: c, slots: [], pre: [], exp: [] };
        for (var n = 0; n < array_length(groups[b].dirty); n++) {
            var d = groups[b].dirty[n];
            array_push(sub.slots, d.i);
            array_push(sub.pre, d.pre);
            array_push(sub.exp, d.now);
            c.hold[d.i] = true;
            c.wait[d.i] = false;
            c.base[d.i] = d.now;
            c.seen[d.i] = d.u;
        }
        c.hot = r.ticks + MISTRIMULTI_CT_HOT_TICKS;
        array_push(rec.parts, sub);
    }
    ct.txs[$ rid] = rec;
}

// Guest

function __mistrimulti_ct_follow(ct, c, v) {
    if (!is_real(v) || v != floor(v)) return false;
    if (!c.synced) return true;
    if (v <= c.rev) return false;
    if (v > c.rev + 1) {
        c.synced = false;
        __mistrimulti_ct_resync(c);
    }
    c.rev = v;
    return true;
}

function __mistrimulti_ct_resync(c) {
    var r = __mistrimulti_runtime();
    if (r.ticks - c.open_at < MISTRIMULTI_CT_OPEN_TICKS / 2) return;
    c.open_at = r.ticks;
    mistrimulti_event_request("chest_open", { k: c.k });
}

function __mistrimulti_ct_apply_pack(c, data) {
    var states = __mistrimulti_ct_unpack(data, c.size);
    if (states == undefined) return false;
    if (c.eod && __mistrimulti_ct_selling()) {
        c.stale = true;
        return true;
    }
    for (var j = 0; j < array_length(states); j++) {
        var s = states[j];
        var ref = c.eod && __mistrimulti_ct_sleeping() ? __mistrimulti_ct_state(c.node.inventory.slot(s.i)) : c.base[s.i];
        if (!c.hold[s.i] && !c.wait[s.i]) __mistrimulti_ct_reconcile(c, s.i, s.st, ref);
    }
    return true;
}

function __mistrimulti_ct_chest_of(data) {
    if (!is_struct(data) || !is_string(data[$ "k"])) return undefined;
    return __mistrimulti_ct().chests[$ data.k];
}

function mistrimulti_chest_tx_result(player, result, ctx) {
    var r = __mistrimulti_runtime();
    if (r.mode != "join" || player != 0 || !is_struct(result)) return true;
    try {
        var ct = __mistrimulti_ct();
        if (ctx.mine) {
            __mistrimulti_ct_finish(ct, ctx.id, result, result[$ "ok"] == true ? 0 : 1);
            return true;
        }
        if (result[$ "ok"] != true || !is_array(result[$ "x"])) return true;
        for (var j = 0; j < array_length(result.x); j++) {
            var sub = result.x[j];
            var c = __mistrimulti_ct_chest_of(sub);
            if (is_struct(c) && __mistrimulti_ct_follow(ct, c, sub[$ "v"])) __mistrimulti_ct_apply_pack(c, sub);
        }
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_containers", "mistrimulti", "A chest result could not be applied: " + string(e));
    }
    return true;
}

function mistrimulti_chest_tx_reply(player, result, ctx) {
    if (is_struct(result) || __mistrimulti_runtime().mode != "join") return true;
    try {
        __mistrimulti_ct_finish(__mistrimulti_ct(), ctx.id, undefined, ctx.lost ? 2 : 3);
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_containers", "mistrimulti", "A chest request could not be settled: " + string(e));
    }
    return true;
}

function __mistrimulti_ct_finish(ct, rid, result, how) {
    var tx = ct.txs[$ rid];
    if (tx == undefined) return;
    struct_remove(ct.txs, rid);
    if (how == 0 || how == 3) mistrimulti_player_record_edited();
    var acc = [];
    var subs = {};
    if (is_struct(result) && is_array(result[$ "x"])) {
        for (var a = 0; a < array_length(result.x); a++) {
            if (is_struct(result.x[a]) && is_string(result.x[a][$ "k"])) subs[$ result.x[a].k] = result.x[a];
        }
    }
    for (var p = 0; p < array_length(tx.parts); p++) {
        var part = tx.parts[p];
        var c = ct.chests[$ part.k];
        if (c != part.c || c[$ "gone"] == true) {
            if (how == 1 || how == 2) {
                for (var g = 0; g < array_length(part.slots); g++) __mistrimulti_ct_unflow(part.exp[g], part.pre[g], acc);
            }
            continue;
        }
        for (var j = 0; j < array_length(part.slots); j++) c.hold[part.slots[j]] = false;
        var sub = subs[$ part.k];
        var auth = {};
        var states = sub == undefined ? undefined : __mistrimulti_ct_unpack(sub, c.size);
        if (states != undefined) {
            for (var q = 0; q < array_length(states); q++) auth[$ string(states[q].i)] = states[q].st;
        }
        var mode = how;
        if (mode == 0 && (sub == undefined || !__mistrimulti_ct_follow(ct, c, sub[$ "v"]))) mode = 3;
        var unknown = mode == 2 || mode == 3;
        for (var n = 0; n < array_length(part.slots); n++) {
            var i = part.slots[n];
            var st = auth[$ string(i)];
            var drained = c.eod && (tx[$ "slept"] == true || (ARI != undefined && ARI[$ "end_of_day_sequence"] == true));
            var had = drained ? (tx[$ "morning"] == undefined ? __mistrimulti_ct_state(c.node.inventory.slot(i)) : tx.morning[p][n]) : part.exp[n];
            // what the guest did in this slot after asking, before its sale emptied it: never sent, so it is undone
            var eve = drained && tx[$ "evening"] != undefined ? tx.evening[p][n] : part.exp[n];
            if (mode == 0 || mode == 3) __mistrimulti_ct_unflow(eve, part.exp[n], acc);
            if (mode == 0) {
                __mistrimulti_ct_reconcile(c, i, st == undefined ? part.exp[n] : st, had);
            } else if (mode == 3) {
                __mistrimulti_ct_reconcile(c, i, part.exp[n], had);
            } else {
                var local = drained ? eve : __mistrimulti_ct_state(c.node.inventory.slot(i));
                __mistrimulti_ct_unflow(local, part.pre[n], acc);
                if (drained && tx[$ "morning"] != undefined) __mistrimulti_ct_unflow(__mistrimulti_ct_state(c.node.inventory.slot(i)), tx.morning[p][n], acc);
                var target = st == undefined ? part.pre[n] : st;
                __mistrimulti_ct_write(c, i, target);
                c.base[i] = target;
                c.seen[i] = c.node.inventory.slot(i).updates;
                if (st == undefined) unknown = true;
            }
            // in bed: what this player changed here since asking is not the night's doing either
            if (mode != 1 && mode != 2 && !drained && __mistrimulti_ct_sleeping()) {
                var now = __mistrimulti_ct_state(c.node.inventory.slot(i));
                c.wait[i] = !__mistrimulti_ct_same(now, c.base[i]);
                c.want[i] = now;
            }
        }
        if (unknown) {
            c.open_at = -100000;
            __mistrimulti_ct_resync(c);
        }
    }
    __mistrimulti_ct_settle(acc);
}

function mistrimulti_chest_state_event(player, data, ctx) {
    var r = __mistrimulti_runtime();
    if (r.mode != "join" || player != 0) return true;
    try {
        var c = __mistrimulti_ct_chest_of(data);
        if (!is_struct(c) || !__mistrimulti_ct_follow(__mistrimulti_ct(), c, data[$ "v"])) return true;
        __mistrimulti_ct_apply_pack(c, data);
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_containers", "mistrimulti", "A chest update could not be applied: " + string(e));
    }
    return true;
}

function mistrimulti_chest_snap_event(player, data, ctx) {
    var r = __mistrimulti_runtime();
    if (r.mode != "join" || player != 0) return true;
    try {
        var c = __mistrimulti_ct_chest_of(data);
        if (!is_struct(c) || data[$ "n"] != c.size || !is_real(data[$ "v"])) return true;
        if (!__mistrimulti_ct_apply_pack(c, data)) return true;
        if (data[$ "e"] == true) {
            __mistrimulti_ct_take_look(c, data[$ "lk"]);
            c.synced = true;
            c.rev = data.v;
        }
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_containers", "mistrimulti", "A chest snapshot could not be applied: " + string(e));
    }
    return true;
}

function mistrimulti_chest_peer(slot, joined, stream) {
    var r = __mistrimulti_runtime();
    var ct = __mistrimulti_ct();
    if (r.mode == "host") {
        ct.snaps[slot] = joined ? { stream: stream, order: undefined, pos: 0, from: 0 } : undefined;
    } else if (slot == 0 && joined) {
        ct.hello = false;
        __mistrimulti_ct_unsync(ct);
    }
}

// A guest asks for every chest once it has found its own
function mistrimulti_chest_hello(player, data, ctx) {
    var r = __mistrimulti_runtime();
    if (r.mode != "host" || player == r.id) return { ok: false };
    __mistrimulti_ct().snaps[player] = { stream: __mistrimulti_ev_stream_of(player), order: undefined, pos: 0, from: 0 };
    return { ok: true };
}

function mistrimulti_chest_gap(slot, base, expected) {
    if (slot != 0 || __mistrimulti_runtime().mode != "join") return;
    var ct = __mistrimulti_ct();
    ct.hello = false;
    __mistrimulti_ct_unsync(ct);
}

function __mistrimulti_ct_unsync(ct) {
    for (var i = 0; i < array_length(ct.keys); i++) ct.chests[$ ct.keys[i]].synced = false;
}

// Crafting: another player can take the ingredients while the menu is open

function __mistrimulti_craft_shared(component) {
    return component.type != RecipeComponentType.Duration && component.type != RecipeComponentType.SkillReq;
}

function __mistrimulti_craft_ready(menu, quantity) {
    var parts = menu.item.prototype.recipe.components;
    for (var i = 0; i < parts.count(); i++) {
        var part = parts.get(i);
        if (__mistrimulti_craft_shared(part) && !can_fulfill_component(part, menu.item.item_id, quantity, menu.context)) return false;
    }
    return true;
}

function mistrimulti_craft_pay_guard(ctx) {
    if (!__mistrimulti_runtime().enabled) return;
    var menu = ANCHOR.get_menu(Menu.Crafting);
    if (menu == undefined || menu[$ "item"] == undefined || menu.item.item_id != ctx.item_id) return;
    if (__mistrimulti_craft_ready(menu, ctx.quantity)) return;
    menu.item_lists.clear();
    var key = menu.sub_data.get("game_stats_key");
    var made = GAME_STATS[$ key];
    for (var i = 0; i < ctx.quantity; i++) {
        menu.recipe_history.pop();
        array_pop(made);
    }
    if (TALLIES[$ key] != undefined) TALLIES[$ key] -= ctx.quantity;
    create_notification(ANCHOR.wrap_for_local("Someone else just used the ingredients."));
    return false;
}

function __mistrimulti_craft_refresh(ct) {
    var menu = ANCHOR.get_menu(Menu.Crafting);
    if (menu == undefined || menu[$ "item"] == undefined || !menu.canvas.is_unlocked()) {
        ct.craft_seen = "";
        return;
    }
    var parts = menu.item.prototype.recipe.components;
    var seen = string(menu.item.item_id);
    for (var i = 0; i < parts.count(); i++) {
        if (__mistrimulti_craft_shared(parts.get(i))) seen += "," + string(maximum_fulfillment_for_component(parts.get(i)));
    }
    var before = ct.craft_seen;
    ct.craft_seen = seen;
    if (before != "" && before != seen && ct.craft_item == menu.item.item_id) menu.set_to_item(menu.item);
    ct.craft_item = menu.item.item_id;
}

// Tick, hooks, diagnostics

function mistrimulti_containers_tick() {
    var r = __mistrimulti_runtime();
    if (!r.enabled) return;
    try {
        var ct = __mistrimulti_ct();
        if (r.mode == "host" && r.mask == 0) {
            ct.chests = {};
            ct.keys = [];
            ct.count = -1;
            return;
        }
        __mistrimulti_ct_index(ct);
        if (r.mode == "host") {
            __mistrimulti_ct_scan_host(ct);
            __mistrimulti_ct_stream(ct);
        } else {
            if (!ct.hello && r.ev.host_stream != "") ct.hello = mistrimulti_event_request("chest_hello", {}) != undefined;
            __mistrimulti_ct_scan_guest(ct);
        }
        if (r.ticks mod 10 == 0) __mistrimulti_ct_scan_looks(ct);
        if (r.ticks mod 15 == 0) __mistrimulti_craft_refresh(ct);
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_containers", "mistrimulti", "Chest sync failed: " + string(e));
    }
}

function mistrimulti_containers_interact(node) {
    var r = __mistrimulti_runtime();
    try {
        if (r.enabled && is_struct(node) && node[$ "inventory"] != undefined) {
            var ct = __mistrimulti_ct();
            __mistrimulti_ct_index(ct);
            var where = __mistrimulti_ct_locate(node);
            var c = where == undefined ? undefined : ct.chests[$ where.key];
            if (is_struct(c)) {
                c.hot = r.ticks + MISTRIMULTI_CT_HOT_TICKS;
                if (r.mode == "join" && r.ticks - c.open_at >= MISTRIMULTI_CT_OPEN_TICKS) {
                    c.open_at = r.ticks;
                    mistrimulti_event_request("chest_open", { k: c.k });
                }
            }
        }
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_containers", "mistrimulti", "Chest open failed: " + string(e));
    }
    return undefined;
}

function mistrimulti_containers_debug() {
    var ct = __mistrimulti_ct();
    var synced = 0;
    for (var i = 0; i < array_length(ct.keys); i++) if (ct.chests[$ ct.keys[i]].synced) synced++;
    return { chests: array_length(ct.keys), synced: synced, transactions: array_length(struct_get_names(ct.txs)) };
}
