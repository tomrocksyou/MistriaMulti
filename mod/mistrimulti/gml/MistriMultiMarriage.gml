// Marriage option

#macro MISTRIMULTI_MARRY_WAIT_TICKS 600
#macro MISTRIMULTI_MARRY_IDLE_TICKS 600
#macro MISTRIMULTI_MARRY_RENEW_TICKS 3600
#macro MISTRIMULTI_MARRY_HOLD_TICKS 36000
#macro MISTRIMULTI_MARRY_REACH 64

function mistrimulti_marry_register_events() {
    mistrimulti_event_register("marry_ask", { on_request: mistrimulti_marry_request, on_reply: mistrimulti_marry_reply });
}

function mistrimulti_marry_register_hooks() {
    mmapi_guard("input.take_press", mistrimulti_marry_press);
    var binding = mmapi_hotkey_binding_from_name("SHIFT+F8");
    if (binding != undefined) mmapi_hotkey_register_binding(binding, mistrimulti_marry_hotkey);
}

function __mistrimulti_marry() {
    var r = __mistrimulti_runtime();
    var m = r[$ "marry"];
    if (!is_struct(m) || m.stream != r.ev.stream) {
        m = { stream: r.ev.stream, mode: "separate", known: false, told: undefined, wait: undefined, ask: undefined, holds: {} };
        r.marry = m;
    }
    return m;
}

function __mistrimulti_marry_say(text) {
    try { create_notification(ANCHOR.wrap_for_local(text)); }
    catch (e) { }
}

function __mistrimulti_marry_warn(text) {
    mmapi_warn_rate_limited("mistrimulti_marry", "mistrimulti", text);
}

// Setting

function mistrimulti_marry_mode() {
    var r = __mistrimulti_runtime();
    if (r.mode == "host") return mistrimulti_world_options()[$ "marriage"] == "one" ? "one" : "separate";
    var m = __mistrimulti_marry();
    var host = r.peers[0];
    var o = is_struct(host) ? host[$ "o"] : undefined;
    if (is_struct(o) && mistrimulti_marry_valid(o[$ "marriage"])) {
        m.mode = o.marriage;
        m.known = true;
    }
    return m.mode;
}

function mistrimulti_marry_status_text() {
    var r = __mistrimulti_runtime();
    if (!r.enabled || (r.mode != "host" && r.mode != "join")) return "";
    return mistrimulti_marry_mode() == "one" ? "Marriage: one player per villager" : "Marriage: separate";
}

function mistrimulti_marry_hotkey() {
    var r = __mistrimulti_runtime();
    if (!r.enabled || (r.mode != "host" && r.mode != "join")) return;
    if (r.mode == "join") {
        __mistrimulti_marry_say("Only the host can change this. " + mistrimulti_marry_status_text() + ".");
        return;
    }
    try {
        if (r.world_path == "" || ARI == undefined || !instance_exists(obj_ari) || ARI.end_of_day_status != undefined || game_paused() || __mistrimulti_marry_busy()) return;
        var now = mistrimulti_marry_mode();
        var mcp = new MultipleChoicePopup("mistrimulti/opt_marriage_title");
        mcp.option(mistrimulti_menu_t("Separate" + (now == "separate" ? " (now)" : "")), mistrimulti_marry_choose, ["separate"]);
        mcp.option(mistrimulti_menu_t("One per villager" + (now == "one" ? " (now)" : "")), mistrimulti_marry_choose, ["one"]);
        mcp.option("misc_local/cancel", mistrimulti_marry_choose, [now]);
        mistrimulti_widen_choices(mcp, ["Marrying a villager", "One per villager (now)"]);
    } catch (e) {
        __mistrimulti_marry_warn("The marriage setting could not be shown: " + string(e));
    }
}

function mistrimulti_marry_choose(value) {
    if (!mistrimulti_marry_valid(value) || value == mistrimulti_marry_mode()) return;
    if (!mistrimulti_world_options_set("marriage", value)) return;
    __mistrimulti_marry_say(value == "one" ? "Marriage: only one player can marry each villager now. Marriages and engagements that exist stay."
        : "Marriage: several players can marry the same villager now, each on their own.");
}

// Host

function __mistrimulti_marry_other(map, name, uid) {
    var list = is_struct(map) ? map[$ name] : undefined;
    if (!is_array(list)) return false;
    for (var i = 0; i < array_length(list); i++) if (list[i] != uid) return true;
    return false;
}

function __mistrimulti_marry_release(uid, name = undefined) {
    var holds = __mistrimulti_marry().holds;
    var names = struct_get_names(holds);
    for (var i = 0; i < array_length(names); i++) {
        if (holds[$ names[i]].uid == uid && (name == undefined || names[i] == name)) struct_remove(holds, names[i]);
    }
}

function __mistrimulti_marry_claim(uid, name) {
    var r = __mistrimulti_runtime();
    if (__mistrimulti_marry_other(r.romance_spouse, name, uid)) return "married";
    if (__mistrimulti_marry_other(r.romance_promised, name, uid)) return "engaged";
    var holds = __mistrimulti_marry().holds;
    var hold = holds[$ name];
    if (is_struct(hold) && hold.uid != uid && r.ticks < hold.until) return "asking";
    __mistrimulti_marry_release(uid);
    holds[$ name] = { uid: uid, until: r.ticks + MISTRIMULTI_MARRY_HOLD_TICKS };
    return "";
}

function mistrimulti_marry_request(from, data, ctx) {
    var r = __mistrimulti_runtime();
    if (r.mode != "host" || from == r.id || !is_struct(data) || !is_string(data[$ "a"]) || !is_string(data[$ "n"])
        || try_string_to_npc_id(data.n) == undefined) return { ok: false, why: "bad" };
    var uid = mistrimulti_peer_uid(from);
    if (!r.player_ready || !is_string(uid)) return { ok: false, why: "wait" };
    if (data.a == "free") {
        __mistrimulti_marry_release(uid, data.n);
        return { ok: true };
    }
    if (data.a != "ask") return { ok: false, why: "bad" };
    if (mistrimulti_marry_mode() != "one") return { ok: true };
    var why = __mistrimulti_marry_claim(uid, data.n);
    return why == "" ? { ok: true } : { ok: false, why: why };
}

// Proposal

function __mistrimulti_marry_name(name) {
    try { return local_get(NPCS[try_string_to_npc_id(name)].prototype.name); }
    catch (e) { return string_upper(string_copy(name, 1, 1)) + string_copy(name, 2, string_length(name)); }
}

function __mistrimulti_marry_refuse(why, name) {
    var who = __mistrimulti_marry_name(name);
    if (why == "married") __mistrimulti_marry_say(who + " is already married to another player. You keep your ring.");
    else if (why == "engaged") __mistrimulti_marry_say(who + " is already engaged to another player. You keep your ring.");
    else if (why == "asking") __mistrimulti_marry_say("Another player is proposing to " + who + " right now. You keep your ring.");
    else __mistrimulti_marry_say("The host could not answer yet. Try again in a moment.");
}

function __mistrimulti_marry_busy() {
    return MIST.is_running() || ANCHOR.popup_is_open() || ANCHOR.get_menu(Menu.Textbox) != undefined;
}

function __mistrimulti_marry_watch(m, name) {
    m.ask = { n: name, idle: 0, renew: __mistrimulti_runtime().ticks };
}

function mistrimulti_marry_press(ctx) {
    if (ctx.local_key != "misc_local/propose") return undefined;
    var r = __mistrimulti_runtime();
    if (!r.enabled || (r.mode != "host" && r.mode != "join") || mistrimulti_marry_mode() != "one") return undefined;
    try {
        var m = __mistrimulti_marry();
        var name = npc_id_to_string(ctx.subject[$ "npc_id"]);
        if (r.mode == "host") {
            var why = __mistrimulti_marry_claim(r.uid, name);
            if (why != "") {
                __mistrimulti_marry_refuse(why, name);
                return false;
            }
            __mistrimulti_marry_watch(m, name);
            return undefined;
        }
        if (is_struct(m.ask) && m.ask.n == name) return undefined;
        if (is_struct(m.wait) && r.ticks < m.wait.until) {
            __mistrimulti_marry_say("Waiting for the host.");
            return false;
        }
        var rid = (r.mask & 1) != 0 ? mistrimulti_event_request("marry_ask", { a: "ask", n: name }) : undefined;
        if (rid == undefined) {
            __mistrimulti_marry_say("The host cannot be reached right now. Try again in a moment.");
            return false;
        }
        m.wait = { id: rid, n: name, npc: ctx.subject, act: ctx.interaction, until: r.ticks + MISTRIMULTI_MARRY_WAIT_TICKS };
    } catch (e) {
        __mistrimulti_marry_warn("A proposal could not be checked: " + string(e));
        __mistrimulti_marry_say("The proposal could not be checked with the host. Try again.");
    }
    return false;
}

function __mistrimulti_marry_ready(w) {
    return instance_exists(w.npc) && instance_exists(obj_ari) && !__mistrimulti_marry_busy()
        && point_distance(obj_ari.x, obj_ari.y, w.npc.x, w.npc.y) <= MISTRIMULTI_MARRY_REACH && w.act.can_interact_callback();
}

function mistrimulti_marry_reply(from, result, ctx) {
    var r = __mistrimulti_runtime();
    var m = __mistrimulti_marry();
    var w = m.wait;
    if (r.mode != "join" || !is_struct(w) || w.id != ctx.id) return true;
    m.wait = undefined;
    if (!is_struct(result) || result[$ "ok"] != true) {
        __mistrimulti_marry_refuse(is_struct(result) ? result[$ "why"] : "wait", w.n);
        return true;
    }
    __mistrimulti_marry_watch(m, w.n);
    try {
        if (r.ticks < w.until && __mistrimulti_marry_ready(w)) {
            w.act.callback();
            return true;
        }
    } catch (e) {
        __mistrimulti_marry_warn("A proposal could not continue by itself: " + string(e));
    }
    __mistrimulti_marry_say("You can propose to " + __mistrimulti_marry_name(w.n) + " now.");
    return true;
}

// Tick

function mistrimulti_marry_tick() {
    var r = __mistrimulti_runtime();
    if (!r.enabled || !r.player_ready || ARI == undefined) return;
    try {
        var m = __mistrimulti_marry();
        var mode = mistrimulti_marry_mode();
        if (r.mode == "join" && m.known) {
            if (m.told != undefined && m.told != mode) {
                __mistrimulti_marry_say(mode == "one" ? "The host now lets only one player marry each villager. Marriages and engagements that exist stay."
                    : "The host now lets several players marry the same villager.");
            }
            m.told = mode;
        }
        __mistrimulti_marry_follow(r, m);
        if (r.mode != "host") return;
        var names = struct_get_names(m.holds);
        for (var i = 0; i < array_length(names); i++) {
            var hold = m.holds[$ names[i]];
            if (r.ticks >= hold.until || mistrimulti_romance_has(r.romance_promised, names[i], hold.uid)) struct_remove(m.holds, names[i]);
        }
    } catch (e) {
        __mistrimulti_marry_warn("The marriage setting failed: " + string(e));
    }
}

function __mistrimulti_marry_follow(r, m) {
    var ask = m.ask;
    if (!is_struct(ask)) return;
    var status = T2R.read(ask.n + "_status");
    if (status == "fiance" || status == "spouse") {
        m.ask = undefined;
        if (r.mode == "join") {
            r.player_last_checkpoint = 0;
            r.progress_checkpointed = 0;
        }
        return;
    }
    if (ask.idle == 0 || __mistrimulti_marry_busy()) ask.idle = r.ticks;
    if (r.ticks - ask.idle >= MISTRIMULTI_MARRY_IDLE_TICKS) {
        if (r.mode == "host") __mistrimulti_marry_release(r.uid, ask.n);
        else if (mistrimulti_event_request("marry_ask", { a: "free", n: ask.n }) == undefined) return;
        m.ask = undefined;
        return;
    }
    if (r.mode == "join" && r.ticks - ask.renew >= MISTRIMULTI_MARRY_RENEW_TICKS
        && mistrimulti_event_request("marry_ask", { a: "ask", n: ask.n }) != undefined) ask.renew = r.ticks;
}

function mistrimulti_marry_debug() {
    var m = __mistrimulti_marry();
    return { mode: mistrimulti_marry_mode(), holds: m.holds, waiting: is_struct(m.wait) ? m.wait.n : "", asking: is_struct(m.ask) ? m.ask.n : "" };
}
