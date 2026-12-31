// Story and villagers

#macro MISTRIMULTI_STORY_DONE 1000000
#macro MISTRIMULTI_STORY_PASS 20
#macro MISTRIMULTI_STORY_NPC_PASS 60
#macro MISTRIMULTI_STORY_CLAIM_MAX 20
#macro MISTRIMULTI_STORY_LIST_MAX 4096
#macro MISTRIMULTI_STORY_NAME_MAX 96
#macro MISTRIMULTI_STORY_APPLY_MAX 16
#macro MISTRIMULTI_STORY_RETRY 200
#macro MISTRIMULTI_STORY_MISS 3
#macro MISTRIMULTI_STORY_ACTIVITIES true
#macro MISTRIMULTI_STORY_PAY_MAX 6
#macro MISTRIMULTI_STORY_HOME_TRIES 3
#macro MISTRIMULTI_STORY_PATIENCE 7
#macro MISTRIMULTI_STORY_VIEW_MAX 8

// State

function __mistrimulti_story() {
    var r = __mistrimulti_runtime();
    var st = r[$ "story"];
    if (!is_struct(st)) {
        st = { stream: "" };
        r.story = st;
    }
    if (st.stream != r.ev.stream) {
        st.stream = r.ev.stream;
        __mistrimulti_story_reset(st);
    }
    return st;
}

function __mistrimulti_story_reset(st) {
    if (is_struct(st[$ "view"])) __mistrimulti_story_view_disarm(st);
    st.ticks = 0;
    st.busy_at = -100;
    st.ready = false;
    st.q = {};
    st.sc = {};
    st.f = {};
    st.k = { n: 0, b: 0, t: 0 };
    st.pend = {};
    st.bad = {};
    st.data_ok = false;
    st.data_tries = 0;
    st.festq = {};
    st.gate_scenes = {};
    st.gate_facts = {};
    st.festival_dates = {};
    st.qmemo = {};
    st.smemo = {};
    st.view = {};
    st.view_ok = false;
    st.watching = {};
    st.past = {};
    st.vmemo = {};
    st.vindex = undefined;
    st.vlogged = {};
    st.sched = undefined;
    st.snaps = [];
    st.host_stream = "";
    st.plan = undefined;
    st.pos = undefined;
    st.plan_stream = "";
    st.pos_stream = "";
    st.plan_sig = "";
    st.pos_sig = "";
    st.miss = {};
    st.want_at = -1000000;
    st.seen_ok = false;
    st.hearts_ok = false;
    st.kept = {};
    st.seen = {};
    st.homes = {};
    st.tries = {};
    st.tries_day = -1;
    st.last_error = "";
    st.ahead_text = undefined;
    st.stats = { claims: 0, applied: 0, scenes: 0, swaps: 0, steers: 0, refused: 0, paid: 0, homes: 0, shown: 0, viewed: 0, silent: 0 };
}

function __mistrimulti_story_on(mode) {
    var r = __mistrimulti_runtime();
    return r.enabled && r.mode == mode && ARI != undefined;
}

function __mistrimulti_story_host_stream() {
    var peer = __mistrimulti_runtime().peers[0];
    if (!is_struct(peer) || !is_struct(peer[$ "ev"]) || !is_string(peer.ev[$ "s"])) return "";
    return peer.ev.s;
}

function __mistrimulti_story_follow(st, hs) {
    if (st.host_stream == hs) return;
    st.host_stream = hs;
    st.ready = false;
    st.q = {};
    st.sc = {};
    st.f = {};
    st.k = { n: 0, b: 0, t: 0 };
    st.pend = {};
    st.past = {};
    st.want_at = -1000000;
}

function __mistrimulti_story_warn(text) {
    mmapi_warn_rate_limited("mistrimulti_story", "mistrimulti", text);
}

function __mistrimulti_story_int(v, lo, hi) {
    return is_real(v) && v == floor(v) && v >= lo && v <= hi;
}

function __mistrimulti_story_name(v) {
    return is_string(v) && string_length(v) >= 1 && string_length(v) <= MISTRIMULTI_STORY_NAME_MAX;
}

function mistrimulti_story_debug() {
    var st = __mistrimulti_story();
    return { ready: st.ready, levels: st.q, quests: array_length(struct_get_names(st.q)), scenes: array_length(struct_get_names(st.sc)),
        facts: array_length(struct_get_names(st.f)), counters: st.k, pending: array_length(struct_get_names(st.pend)),
        refused: struct_get_names(st.bad), stats: st.stats, plan_day: is_struct(st.plan) ? st.plan.d : -1,
        error: st.last_error, gate_scenes: struct_get_names(st.gate_scenes), gate_facts: struct_get_names(st.gate_facts),
        housed: struct_get_names(st.homes), views: st.view, why: st.vlogged };
}

// Registration

function mistrimulti_story_register_events() {
    var r = __mistrimulti_runtime();
    r.story_new_character_scenes = mistrimulti_story_new_character_scenes;
    mistrimulti_event_register("story_claim", { on_request: mistrimulti_story_claim_request, on_result: mistrimulti_story_claim_result,
        on_reply: mistrimulti_story_claim_reply });
    mistrimulti_event_register("story_delta", { on_event: mistrimulti_story_delta_event });
    mistrimulti_event_register("story_snapshot", { on_blob: mistrimulti_story_snapshot_blob });
    mistrimulti_event_register("story_sync", { on_event: mistrimulti_story_sync_event, on_peer: mistrimulti_story_peer,
        on_gap: mistrimulti_story_gap });
    mistrimulti_event_register("npc_plan", { on_event: mistrimulti_story_plan_event });
    mistrimulti_event_register("npc_pos", { on_event: mistrimulti_story_pos_event });
}

// What the game's own data says is world-level

function mistrimulti_story_fixed_facts() {
    return ["caldarus_seridia_town", "seridia_is_human", "caldarus_is_human", "caldarus_home"];
}

function __mistrimulti_story_scan(req, scenes, facts, depth) {
    if (!is_array(req) || depth > 6) return;
    for (var i = 0; i < Requirement.LEN; i++) {
        var v = req[i];
        if (v == undefined) continue;
        if (requirement_is_alias(i)) {
            __mistrimulti_story_scan(REQUIREMENT_ALIASES[i], scenes, facts, depth + 1);
        } else if (i == Requirement.Or) {
            for (var j = 0; j < array_length(v); j++) __mistrimulti_story_scan(v[j], scenes, facts, depth + 1);
        } else if (i == Requirement.SeenCutscene && is_array(v)) {
            for (var j = 0; j < array_length(v); j++) if (is_string(v[j])) scenes[$ v[j]] = true;
        } else if (i == Requirement.WorldFactIs && is_array(v)) {
            for (var j = 0; j < array_length(v); j++) {
                if (is_array(v[j]) && array_length(v[j]) == 2 && is_string(v[j][0]) && v[j][1] == true) facts[$ v[j][0]] = true;
            }
        }
    }
}

function __mistrimulti_story_data(st) {
    if (st.data_ok || st.data_tries >= 3) return;
    st.data_tries++;
    try {
        var festq = {};
        var scenes = {};
        var facts = {};
        for (var i = 0; i < FestivalId.LEN; i++) {
            var quest = FESTIVALS[i].prototype[$ "associated_quest"];
            if (is_string(quest)) festq[$ quest] = true;
        }
        for (var i = 0; i < WorldMod.LEN; i++) __mistrimulti_story_scan(WORLD_MODS[i].requirements, scenes, facts, 0);
        var gates = [Requirement.BrokeFireSeal, Requirement.SeridiaTransformed, Requirement.SaturdayMarketUnlocked];
        for (var i = 0; i < array_length(gates); i++) __mistrimulti_story_scan(REQUIREMENT_ALIASES[gates[i]], scenes, facts, 0);
        try { __mistrimulti_story_scan(REQUIREMENT_ALIASES[Requirement.OpenedMines], scenes, facts, 0); } catch (e) {}
        try { var hu = mistrimulti_heart_unlocks_prepare(); for (var i = 0; i < array_length(hu); i++) facts[$ hu[i]] = true; } catch (e) {}
        var dates = {};
        try {
            for (var i = 0; i < FestivalId.LEN; i++) {
                var npc_date = FESTIVALS[i].prototype[$ "npc_date"];
                if (!is_struct(npc_date) || !is_struct(npc_date[$ "participants"])) continue;
                var who = struct_get_names(npc_date.participants);
                for (var j = 0; j < array_length(who); j++) {
                    var scene = npc_date.participants[$ who[j]][$ "cutscene"];
                    if (is_string(scene)) dates[$ scene] = true;
                }
            }
        } catch (e) {}
        st.festq = festq;
        st.festival_dates = dates;
        st.gate_scenes = scenes;
        st.gate_facts = facts;
        st.data_ok = true;
    } catch (e) {
        st.last_error = "data: " + string(e);
        __mistrimulti_story_warn("Story data could not be read: " + string(e));
    }
}

function __mistrimulti_story_fact_world(st, name) {
    var fixed = mistrimulti_story_fixed_facts();
    for (var i = 0; i < array_length(fixed); i++) if (fixed[i] == name) return true;
    __mistrimulti_story_data(st);
    return st.data_ok && st.gate_facts[$ name] == true;
}

function __mistrimulti_story_quest_world(st, name) {
    var m = st.qmemo[$ name];
    if (m != undefined) return m;
    __mistrimulti_story_data(st);
    if (!st.data_ok) return false;
    var quest = QUESTS.get(name);
    var ok = quest != undefined && quest.category == QuestCategory.Story && st.festq[$ name] != true;
    st.qmemo[$ name] = ok;
    return ok;
}

function __mistrimulti_story_quest_level_ok(name, level) {
    if (!__mistrimulti_story_int(level, 0, MISTRIMULTI_STORY_DONE)) return false;
    if (level == MISTRIMULTI_STORY_DONE) return true;
    var quest = QUESTS.get(name);
    return quest != undefined && level < quest.tasks.count();
}

function __mistrimulti_story_quests_in(st, list) {
    if (!is_array(list)) return false;
    for (var i = 0; i < array_length(list); i++) if (__mistrimulti_story_quest_world(st, list[i])) return true;
    return false;
}

function mistrimulti_story_heart_scene(name) {
    return is_string(name) && string_length(name) > 7 && string_copy(name, string_length(name) - 6, 7) == "_hearts";
}

function __mistrimulti_story_scene_world(st, name) {
    var m = st.smemo[$ name];
    if (m != undefined) return m;
    __mistrimulti_story_data(st);
    if (!st.data_ok) return false;
    var ok = false;
    if (CUTSCENES.contains_key(name)) {
        var c = CUTSCENES.get(name);
        var story = c.test_target == SceneTestTarget.MainStory || c.test_target == SceneTestTarget.DragonStory;
        var personal = c.romantic_choice_warning != undefined || (array_length(c.heart_level_changes) > 0 && !story)
            || c.test_target == SceneTestTarget.MarriageAndChildren;
        if (mistrimulti_story_heart_scene(name)) personal = true;
        if (!personal) {
            ok = st.gate_scenes[$ name] == true || c.test_target == SceneTestTarget.MainStory || c.test_target == SceneTestTarget.DragonStory
                || array_length(c.object_removals) > 0 || c.nuke != undefined
                || __mistrimulti_story_quests_in(st, c.quest_to_start)
                || (is_string(c.quest_to_progress) && __mistrimulti_story_quests_in(st, [c.quest_to_progress]));
        }
    }
    st.smemo[$ name] = ok;
    return ok;
}

// The world story as this game has it

function __mistrimulti_story_local(st) {
    __mistrimulti_story_data(st);
    var q = {};
    var keys = QUEST_LOG.active.keys();
    for (var i = 0; i < array_length(keys); i++) {
        if (!__mistrimulti_story_quest_world(st, keys[i])) continue;
        var active = QUEST_LOG.active.get(keys[i]);
        if (__mistrimulti_story_quest_level_ok(keys[i], active.current_stage)) q[$ keys[i]] = active.current_stage;
    }
    keys = QUEST_LOG.completed.keys();
    for (var i = 0; i < array_length(keys); i++) {
        if (__mistrimulti_story_quest_world(st, keys[i])) q[$ keys[i]] = MISTRIMULTI_STORY_DONE;
    }
    var sc = {};
    keys = MIST.scene_history.keys();
    for (var i = 0; i < array_length(keys); i++) {
        if (__mistrimulti_story_name(keys[i]) && __mistrimulti_story_scene_world(st, keys[i])) sc[$ keys[i]] = true;
    }
    var f = {};
    try { mistrimulti_heart_unlocks_local(); } catch (e) {}
    var names = __mistrimulti_story_concat(struct_get_names(st.gate_facts), mistrimulti_story_fixed_facts());
    for (var i = 0; i < array_length(names); i++) if (T2R.read(names[i]) == true) f[$ names[i]] = true;
    return { q: q, sc: sc, f: f, k: { n: SECRET_NARROWS, b: SECRET_BEACH, t: SECRET_TOWER } };
}

function __mistrimulti_story_concat(a, b) {
    var out = [];
    for (var i = 0; i < array_length(a); i++) array_push(out, a[i]);
    for (var i = 0; i < array_length(b); i++) array_push(out, b[i]);
    return out;
}

function __mistrimulti_story_up(st, local) {
    var out = { q: [], sc: [], f: [], k: {} };
    var names = struct_get_names(local.q);
    for (var i = 0; i < array_length(names); i++) {
        var old = st.q[$ names[i]] ?? -1;
        if (local.q[$ names[i]] > old) array_push(out.q, [names[i], local.q[$ names[i]]]);
    }
    names = struct_get_names(local.sc);
    for (var i = 0; i < array_length(names); i++) if (st.sc[$ names[i]] != true) array_push(out.sc, names[i]);
    names = struct_get_names(local.f);
    for (var i = 0; i < array_length(names); i++) if (st.f[$ names[i]] != true) array_push(out.f, names[i]);
    var counters = ["n", "b", "t"];
    for (var i = 0; i < 3; i++) if (local.k[$ counters[i]] > st.k[$ counters[i]]) out.k[$ counters[i]] = local.k[$ counters[i]];
    return out;
}

function __mistrimulti_story_empty(d) {
    return array_length(d.q) == 0 && array_length(d.sc) == 0 && array_length(d.f) == 0 && array_length(struct_get_names(d.k)) == 0;
}

function mistrimulti_story_merge(st, d, strict, limit) {
    var out = { q: [], sc: [], f: [], k: {} };
    if (!is_struct(d)) return out;
    var q = d[$ "q"];
    if (is_array(q)) {
        for (var i = 0; i < min(array_length(q), limit); i++) {
            var e = q[i];
            if (!is_array(e) || array_length(e) != 2 || !__mistrimulti_story_name(e[0])) continue;
            if (strict ? !(__mistrimulti_story_quest_world(st, e[0]) && __mistrimulti_story_quest_level_ok(e[0], e[1]))
                : !__mistrimulti_story_int(e[1], 0, MISTRIMULTI_STORY_DONE)) continue;
            if (e[1] > (st.q[$ e[0]] ?? -1)) {
                st.q[$ e[0]] = e[1];
                array_push(out.q, [e[0], e[1]]);
            }
        }
    }
    var sc = d[$ "sc"];
    if (is_array(sc)) {
        for (var i = 0; i < min(array_length(sc), limit); i++) {
            if (!__mistrimulti_story_name(sc[i]) || (strict && !__mistrimulti_story_scene_world(st, sc[i]))) continue;
            if (st.sc[$ sc[i]] != true) {
                st.sc[$ sc[i]] = true;
                array_push(out.sc, sc[i]);
            }
        }
    }
    var f = d[$ "f"];
    if (is_array(f)) {
        for (var i = 0; i < min(array_length(f), limit); i++) {
            if (!__mistrimulti_story_name(f[i]) || (strict && !__mistrimulti_story_fact_world(st, f[i]))) continue;
            if (st.f[$ f[i]] != true) {
                st.f[$ f[i]] = true;
                array_push(out.f, f[i]);
            }
        }
    }
    var k = d[$ "k"];
    if (is_struct(k)) {
        var counters = ["n", "b", "t"];
        for (var i = 0; i < 3; i++) {
            var v = k[$ counters[i]];
            if (__mistrimulti_story_int(v, 0, 1000) && v > st.k[$ counters[i]]) {
                st.k[$ counters[i]] = v;
                out.k[$ counters[i]] = v;
            }
        }
    }
    return out;
}

// Changing this game to match the mirror

function __mistrimulti_story_clear_boxes(quest, upto) {
    for (var t = 0; t < min(upto, quest.tasks.count()); t++) {
        var req = quest.tasks.get(t).requirements[Requirement.SuppliedItems];
        if (req == undefined) continue;
        for (var j = 0; j < array_length(req); j++) {
            if (req[j].type != SupplyType.Chest) continue;
            var point = trellis_point_location_position(req[j].point);
            var grid = GRIDS[point.location_id];
            var ni = grid.node_index_for_cell(point.pos.x div 8, point.pos.y div 8);
            if (grid.node_object_id[ni] != ObjectId.TurnInBox) continue;
            var box = grid.node_parent[ni];
            try {
                __mistrimulti_furn_close_menu(box);
                // used up by the hand-in: erasing a full box would drop it all again
                for (var s = 0; s < box.inventory.size(); s++) box.inventory.slot(s).drain();
            } catch (e) { __mistrimulti_story_warn("A turn-in box could not be emptied: " + string(e)); }
            erase_object_node(grid, ni);
        }
    }
}

function mistrimulti_story_apply_quest(name, level) {
    var quest = QUESTS.get(name);
    if (quest == undefined) return false;
    if (QUEST_LOG.completed.contains(name)) return true;
    var active = QUEST_LOG.active.get(name);
    if (level >= MISTRIMULTI_STORY_DONE) {
        QUEST_LOG.active.remove(name);
        QUEST_LOG.completed.insert(name);
        QUEST_LOG.completion_timestamps.insert(name, CALENDAR.time);
        T2R.write("quest_" + name + "_in_progress", false);
        T2R.write("quest_" + name + "_complete", true);
        if (active != undefined) __mistrimulti_story_clear_boxes(quest, quest.tasks.count());
        return true;
    }
    if (active == undefined) return QUEST_LOG.start(name, level);
    if (active.current_stage < level) {
        __mistrimulti_story_clear_boxes(quest, level);
        active.current_stage = level;
        active.initialize_requirements_on_task(level);
    }
    return true;
}

function __mistrimulti_story_scene_effects(name, c) {
    MIST.scene_history.insert(name);
    T2R.write("cutscene_seen_" + name, 1.0);
    trigger_scene_object_removals(name);
    if (c.nuke != undefined) {
        var town = GRIDS[LocationId.Town];
        for (var xx = c.nuke[0] div 8; xx < c.nuke[2] div 8; xx++) {
            for (var yy = c.nuke[1] div 8; yy < c.nuke[3] div 8; yy++) erase_object_node(town, town.node_index_for_cell(xx, yy));
        }
    }
    if (name == "upgrade_the_saturday_market_plaza") {
        spawn_prios_on_map(GRIDS[LocationId.Town], location_id_to_gm_room(LocationId.Town), "PriorityObjectsPlazaFixed", spawn_priority_object);
        fix_plaza_footsteps();
    }
    __mistrimulti_story_scene_spell(c);
    __mistrimulti_story_scene_hearts(name, c);
}

function __mistrimulti_story_scene_hearts(name, c) {
    try {
        var changes = c[$ "heart_level_changes"];
        if (!is_array(changes)) return;
        for (var i = 0; i < array_length(changes); i++) {
            var npc = NPCS[changes[i].npc_id];
            if (npc.heart_level() < changes[i].heart_level) npc.set_heart_level(changes[i].heart_level);
        }
    } catch (e) {
        __mistrimulti_story_warn("The hearts of scene " + name + " could not be given: " + string(e));
    }
}

function __mistrimulti_story_history_hearts(st) {
    if (st.hearts_ok) return;
    st.hearts_ok = true;
    var seen = MIST.scene_history.keys();
    for (var i = 0; i < array_length(seen); i++) {
        if (CUTSCENES.contains_key(seen[i])) __mistrimulti_story_scene_hearts(seen[i], CUTSCENES.get(seen[i]));
    }
}

function __mistrimulti_story_hearts_keep(st, name) {
    if (st.kept[$ name] != undefined) return;
    var kept = [];
    st.kept[$ name] = kept;
    var changes = CUTSCENES.get(name)[$ "heart_level_changes"];
    if (!is_array(changes)) return;
    for (var i = 0; i < array_length(changes); i++) {
        array_push(kept, { npc: changes[i].npc_id, points: NPCS[changes[i].npc_id].heart_points });
    }
}

function __mistrimulti_story_hearts_back(st, name) {
    var kept = st.kept[$ name];
    if (!is_array(kept)) return;
    struct_remove(st.kept, name);
    for (var i = 0; i < array_length(kept); i++) {
        var npc = NPCS[kept[i].npc];
        if (npc.heart_points >= kept[i].points) continue;
        npc.heart_points = kept[i].points;
        npc.report_hearts();
        T2R.write_most_liked_npc();
    }
}

function __mistrimulti_story_scene_spell(c) {
    if (c.spell_to_unlock != undefined) ARI.learn_spell(c.spell_to_unlock);
    if (c.mana_to_set != undefined && ARI.mana_max < c.mana_to_set) {
        ARI.mana_max = c.mana_to_set;
        ARI.set_mana(c.mana_to_set);
    }
}

function __mistrimulti_story_scene_gifts(name, c, items, baths) {
    try {
        if (items && array_length(c.given_items) > 0) __mistrimulti_story_give(c.given_items);
        if (baths && c.baths > 0) ARI.free_baths += c.baths;
        // What the scene leaves on the floor for the player who is in it: the heart crystals of the seals
        var left = items && baths ? c[$ "drop_items"] : undefined;
        if (is_array(left) && array_length(left) > 0) {
            var extra = [];
            for (var i = 0; i < array_length(left); i++) array_push(extra, { item_id: left[i].item_id, quantity: 1, infusion: undefined, requirements: __mistrimulti_story_no_req() });
            __mistrimulti_story_give(extra);
        }
    } catch (e) {
        __mistrimulti_story_warn("The items of scene " + name + " could not be given: " + string(e));
    }
}

function __mistrimulti_story_give(items) {
    var before = [];
    try { before = __mistrimulti_dr_instances(); } catch (e) {}
    mist_give_items_after_scene(items, __mistrimulti_story_gift_spot());
    try { mistrimulti_drops_share_new(before); } catch (e) { __mistrimulti_story_warn("A gift on the floor could not be shared: " + string(e)); }
}

// What does not fit in the bag lies at home, but a guest's own world is gone when it leaves: there it lies at the
// guest's feet, as an item everybody sees and the host saves
function __mistrimulti_story_gift_spot() {
    try {
        if (__mistrimulti_runtime().mode == "join" && !MIST.is_running() && __mistrimulti_dr_shared(__mistrimulti_dr_room())) {
            return new LocationPosition(CURRENT_LOCATION_ID, Vec2(obj_ari.x, obj_ari.y));
        }
    } catch (e) {}
    return player_wake_position();
}

function __mistrimulti_story_no_req() {
    return array_create(Requirement.LEN, undefined);
}

function mistrimulti_story_apply_scene(name) {
    if (!CUTSCENES.contains_key(name)) return false;
    var c = CUTSCENES.get(name);
    __mistrimulti_story_scene_effects(name, c);
    __mistrimulti_story_scene_gifts(name, c, true, true);
    return true;
}

// The starter kit of a new character

function mistrimulti_story_kit_scenes() {
    return ["prologue", "day_zero", "farm_introduction", "adeline_quest_board"];
}

function __mistrimulti_story_is_tool(item_id) {
    if (item_id == undefined) return false;
    var proto = ITEM_PROTOTYPES[item_id];
    return proto != undefined && proto.tool_type != undefined;
}

function __mistrimulti_story_scene_tools(name, c) {
    try {
        var tools = [];
        for (var i = 0; i < array_length(c.given_items); i++) {
            if (__mistrimulti_story_is_tool(c.given_items[i].item_id)) array_push(tools, c.given_items[i]);
        }
        if (array_length(tools) > 0) __mistrimulti_story_give(tools);
    } catch (e) {
        __mistrimulti_story_warn("The tools of scene " + name + " could not be given: " + string(e));
    }
}

function __mistrimulti_story_quest_tools(name, level) {
    try {
        var quest = QUESTS.get(name);
        if (quest == undefined) return;
        var tools = List();
        for (var t = 0; t < min(level, quest.tasks.count()); t++) __mistrimulti_story_pick_tools(quest.tasks.get(t).reward_list, tools);
        if (level >= MISTRIMULTI_STORY_DONE) __mistrimulti_story_pick_tools(quest.reward_list, tools);
        if (tools.count() > 0) grant_quest_rewards(tools);
        // Nothing else in the game teaches them
        if (name == "the_dragonsworn_tablet" && level >= MISTRIMULTI_STORY_DONE) __mistrimulti_story_tablet_recipes();
    } catch (e) {
        __mistrimulti_story_warn("The tools of story quest " + name + " could not be given: " + string(e));
    }
}

function __mistrimulti_story_pick_tools(rewards, out) {
    for (var i = 0; i < rewards.count(); i++) {
        var reward = rewards.get(i);
        if (reward.type == QuestRewardType.Item && __mistrimulti_story_is_tool(reward.item)) out.push(reward);
    }
}

function mistrimulti_story_kit_grant() {
    var r = __mistrimulti_runtime();
    var covered = [];
    if (T2R.read("mm_kit") != undefined) return covered;
    var names = mistrimulti_story_kit_scenes();
    for (var i = 0; i < array_length(names); i++) {
        if (!CUTSCENES.contains_key(names[i]) || !MIST.scene_history.contains(names[i])) continue;
        if (CUTSCENES.get(names[i])[$ "requires_story_mode"] == true && STORY_ENABLED != true) continue;
        array_push(covered, names[i]);
    }
    T2R.write("mm_kit", json_stringify(covered));
    for (var i = 0; i < array_length(covered); i++) {
        var c = CUTSCENES.get(covered[i]);
        try {
            __mistrimulti_story_scene_gifts(covered[i], c, true, true);
            __mistrimulti_story_scene_spell(c);
            var tutorial = c[$ "post_scene_tutorial"];
            if (tutorial != undefined) {
                if (!is_array(r[$ "kit_tutorials"])) r.kit_tutorials = [];
                array_push(r.kit_tutorials, tutorial);
            }
        } catch (e) {
            __mistrimulti_story_warn("The starter kit of scene " + covered[i] + " could not be given: " + string(e));
        }
    }
    var given = {};
    for (var i = 0; i < array_length(covered); i++) given[$ covered[i]] = true;
    var seen = MIST.scene_history.keys();
    for (var i = 0; i < array_length(seen); i++) {
        if (!CUTSCENES.contains_key(seen[i]) || given[$ seen[i]] == true) continue;
        try { __mistrimulti_story_scene_spell(CUTSCENES.get(seen[i])); }
        catch (e) { __mistrimulti_story_warn("The spell and mana of scene " + seen[i] + " could not be given: " + string(e)); }
        __mistrimulti_story_scene_tools(seen[i], CUTSCENES.get(seen[i]));
    }
    if (array_length(covered) > 0) mmapi_log_info("mistrimulti", "Starter kit given for: " + json_stringify(covered));
    return covered;
}

function __mistrimulti_story_kit_pump(r) {
    var list = r[$ "kit_tutorials"];
    if (!is_array(list) || array_length(list) == 0 || !r.player_ready || r.character_pending) return;
    var tutorial = list[0];
    array_delete(list, 0, 1);
    if (!ARI.tutorials_seen[tutorial]) await_popup(spawn_tutorial, [tutorial]);
}

// Cutscenes that every player watches

function __mistrimulti_story_view_index(st) {
    if (st.vindex != undefined) return st.vindex;
    var index = {};
    try {
        var keys = QUESTS.keys();
        for (var i = 0; i < array_length(keys); i++) {
            var quest = QUESTS.get(keys[i]);
            for (var t = 0; t < quest.tasks.count(); t++) {
                var targets = quest.tasks.get(t)[$ "query_targets"];
                if (targets == undefined) continue;
                for (var k = 0; k < targets.count(); k++) {
                    var target = targets.get(k);
                    if (target.type != QuestQueryType.Cutscene || !is_string(target.cutscene)) continue;
                    var old = index[$ target.cutscene];
                    if (old == undefined || t < old.stage) index[$ target.cutscene] = { quest: keys[i], stage: t };
                }
            }
        }
    } catch (e) {
        index = false;
        st.last_error = "view index: " + string(e);
        __mistrimulti_story_warn("The quest tasks that wait for a cutscene could not be read: " + string(e));
    }
    st.vindex = index;
    return index;
}

function __mistrimulti_story_cap_set(caps, quest, level) {
    if (caps[$ quest] == undefined || level < caps[$ quest]) caps[$ quest] = level;
}

function __mistrimulti_story_view_req(st, req, caps, depth, inv) {
    if (!is_array(req) || depth > 6) return true;
    for (var i = 0; i < Requirement.LEN; i++) {
        var v = req[i];
        if (v == undefined) continue;
        if (requirement_is_alias(i)) {
            if (!__mistrimulti_story_view_req(st, REQUIREMENT_ALIASES[i], caps, depth + 1, inv)) return false;
        } else if (i == Requirement.Or) {
            for (var j = 0; j < array_length(v); j++) if (!__mistrimulti_story_view_req(st, v[j], caps, depth + 1, inv)) return false;
        } else if (i == Requirement.Invert) {
            if (!__mistrimulti_story_view_req(st, v, caps, depth + 1, !inv)) return false;
        } else if (i == Requirement.CompletedQuest && inv && is_array(v)) {
            for (var j = 0; j < array_length(v); j++) if (is_array(v[j]) && __mistrimulti_story_quest_world(st, v[j][0])) return false;
        } else if (i == Requirement.SeenCutscene && inv && is_array(v)) {
            for (var j = 0; j < array_length(v); j++) if (is_string(v[j]) && __mistrimulti_story_scene_world(st, v[j])) return false;
        } else if (i == Requirement.WorldFactIs && is_array(v)) {
            for (var j = 0; j < array_length(v); j++) {
                var e = v[j];
                if (!is_array(e) || array_length(e) != 2 || !is_string(e[0]) || !__mistrimulti_story_fact_world(st, e[0])) continue;
                if ((e[1] == true) == inv) return false;
            }
        } else if (i == Requirement.QuestIsAtStage || i == Requirement.QuestIsActive) {
            if (depth > 0 || !is_array(v)) return false;
            for (var j = 0; j < array_length(v); j++) {
                if (i == Requirement.QuestIsAtStage) {
                    __mistrimulti_story_cap_set(caps, v[j].quest, v[j].stage);
                } else {
                    var quest = QUESTS.get(v[j]);
                    if (quest == undefined) return false;
                    __mistrimulti_story_cap_set(caps, v[j], quest.tasks.count() - 1);
                }
            }
        }
    }
    return true;
}

function __mistrimulti_story_view_build(st, name) {
    if (name == "upgrade_the_saturday_market_plaza") return "it builds objects that cannot be built twice";
    var c = CUTSCENES.get(name);
    if (c[$ "can_repeat"] == true && st.view[$ name] == undefined) return "the game repeats it anyway";
    var index = __mistrimulti_story_view_index(st);
    if (!is_struct(index)) return "the quest data could not be read";
    var trigger = c[$ "trigger"];
    var query = index[$ name];
    if (!((trigger != undefined && trigger[$ "manually_activated"] != true) || c[$ "when_sleeping"] == true || query != undefined)) {
        return "nothing the game arms starts it (no area, no quest task, not at night)";
    }
    var caps = {};
    if (query != undefined) __mistrimulti_story_cap_set(caps, query.quest, query.stage);
    if (!__mistrimulti_story_view_req(st, c[$ "requirements"], caps, 0, false)) return "a condition it reads cannot be held";
    var started = c.quest_to_start;
    if (is_array(started)) for (var i = 0; i < array_length(started); i++) __mistrimulti_story_cap_set(caps, started[i], -1);
    var progressed = c.quest_to_progress;
    if (is_string(progressed) && __mistrimulti_story_quest_world(st, progressed) && caps[$ progressed] == undefined) {
        return "it advances a quest at a stage nobody can tell";
    }
    var out = {};
    var quests = struct_get_names(caps);
    for (var i = 0; i < array_length(quests); i++) if (__mistrimulti_story_quest_world(st, quests[i])) out[$ quests[i]] = caps[$ quests[i]];
    return { caps: out };
}

function __mistrimulti_story_view_info(st, name) {
    var m = st.vmemo[$ name];
    if (m == undefined) {
        try { m = __mistrimulti_story_view_build(st, name); }
        catch (e) { m = "the data could not be read: " + string(e); }
        st.vmemo[$ name] = m;
        if (is_string(m)) __mistrimulti_story_view_why(st, name, m);
    }
    return is_struct(m) ? m : undefined;
}

function __mistrimulti_story_view_why(st, name, text) {
    if (st.vlogged[$ name] != undefined) return;
    st.vlogged[$ name] = text;
    try { mmapi_log_info("mistrimulti", "Story scene " + name + " is applied without watching: " + text); } catch (e) {}
}

function __mistrimulti_story_view_wanted(st, name, local) {
    if (st.past[$ name] == true) return undefined;
    var info = __mistrimulti_story_view_info(st, name);
    if (info == undefined) return undefined;
    if (array_length(struct_get_names(st.view)) >= MISTRIMULTI_STORY_VIEW_MAX) {
        __mistrimulti_story_view_why(st, name, "too many scenes are waiting to be watched");
        return undefined;
    }
    var c = CUTSCENES.get(name);
    if (c[$ "requires_story_mode"] == true && STORY_ENABLED != true) return undefined;
    if (!__mistrimulti_story_caps_hold(info, local)) {
        __mistrimulti_story_view_why(st, name, "this player is already past the quest step it belongs to");
        return undefined;
    }
    return info;
}

function __mistrimulti_story_caps_hold(info, local) {
    var quests = struct_get_names(info.caps);
    for (var i = 0; i < array_length(quests); i++) if ((local.q[$ quests[i]] ?? -1) > info.caps[$ quests[i]]) return false;
    return true;
}

function __mistrimulti_story_cap(st, quest) {
    var cap = undefined;
    var names = struct_get_names(st.view);
    for (var i = 0; i < array_length(names); i++) {
        var info = __mistrimulti_story_view_info(st, names[i]);
        if (info == undefined) continue;
        var level = info.caps[$ quest];
        if (level != undefined && (cap == undefined || level < cap)) cap = level;
    }
    return cap;
}

function __mistrimulti_story_view_save(st) {
    T2R.write("mm_view", array_length(struct_get_names(st.view)) == 0 ? undefined : json_stringify(st.view));
}

function __mistrimulti_story_view_arm(name, on) {
    if (CUTSCENES.contains_key(name)) CUTSCENES.get(name).can_repeat = on;
}

function __mistrimulti_story_view_disarm(st) {
    try {
        var names = struct_get_names(st.view);
        for (var i = 0; i < array_length(names); i++) __mistrimulti_story_view_arm(names[i], false);
    } catch (e) {}
}

function __mistrimulti_story_view_init(st) {
    if (st.view_ok) return;
    st.view_ok = true;
    var text = T2R.read("mm_view");
    if (!is_string(text)) return;
    var data = undefined;
    try { data = json_parse(text); }
    catch (e) { data = undefined; }
    if (is_struct(data)) {
        var names = struct_get_names(data);
        for (var i = 0; i < array_length(names); i++) {
            var day = data[$ names[i]];
            if (!__mistrimulti_story_name(names[i]) || !__mistrimulti_story_int(day, 0, 1000000) || !CUTSCENES.contains_key(names[i])) continue;
            if (!MIST.scene_history.contains(names[i]) || __mistrimulti_story_view_info(st, names[i]) == undefined) continue;
            if (array_length(struct_get_names(st.view)) >= MISTRIMULTI_STORY_VIEW_MAX) break;
            st.view[$ names[i]] = day;
            __mistrimulti_story_view_arm(names[i], true);
        }
    }
    __mistrimulti_story_view_save(st);
}

function mistrimulti_story_apply_scene_view(st, name) {
    if (!CUTSCENES.contains_key(name)) return false;
    __mistrimulti_story_scene_effects(name, CUTSCENES.get(name));
    st.view[$ name] = total_days();
    __mistrimulti_story_view_arm(name, true);
    __mistrimulti_story_view_save(st);
    st.stats.shown++;
    return true;
}

function __mistrimulti_story_views_watch(st) {
    if (array_length(struct_get_names(st.view)) == 0) return;
    var active = MIST.active_cutscene;
    if (!is_struct(active) || !is_string(active[$ "id"]) || st.view[$ active.id] == undefined) return;
    st.watching[$ active.id] = true;
    __mistrimulti_story_hearts_keep(st, active.id);
    __mistrimulti_story_view_arm(active.id, false);
    MIST.blackboard.set("removed_scene_objects", true);
}

function __mistrimulti_story_view_finish(st, name, how) {
    var c = CUTSCENES.get(name);
    __mistrimulti_story_view_arm(name, false);
    struct_remove(st.view, name);
    struct_remove(st.watching, name);
    __mistrimulti_story_hearts_back(st, name);
    if (how == "viewed") {
        if (c[$ "give_items_once"] == true) __mistrimulti_story_scene_gifts(name, c, true, false);
        st.stats.viewed++;
    } else if (how != "gone") {
        __mistrimulti_story_scene_gifts(name, c, true, true);
        st.stats.silent++;
        __mistrimulti_story_view_why(st, name, how);
    }
}

function __mistrimulti_story_views(st, local) {
    __mistrimulti_story_view_init(st);
    var names = struct_get_names(st.view);
    var changed = false;
    for (var i = 0; i < array_length(names); i++) {
        var name = names[i];
        var info = __mistrimulti_story_view_info(st, name);
        var how = "";
        if (!MIST.scene_history.contains(name)) how = "gone";
        else if (st.watching[$ name] == true || MIST.scenes_played_today.contains(name)) how = "viewed";
        else if (info == undefined) how = "the scene can no longer be shown";
        else if (total_days() - st.view[$ name] >= MISTRIMULTI_STORY_PATIENCE) how = "not watched within " + string(MISTRIMULTI_STORY_PATIENCE) + " days";
        else if (!__mistrimulti_story_caps_hold(info, local)) how = "this player went past the quest step it belongs to";
        if (how == "") {
            __mistrimulti_story_view_arm(name, true);
            continue;
        }
        __mistrimulti_story_view_finish(st, name, how);
        changed = true;
    }
    if (changed) __mistrimulti_story_view_save(st);
}

// Letters that start or advance a story quest

function __mistrimulti_story_manual_task(name) {
    var quest = QUESTS.get(name);
    if (quest == undefined) return undefined;
    for (var t = 0; t < quest.tasks.count(); t++) {
        var targets = quest.tasks.get(t)[$ "query_targets"];
        if (targets == undefined) continue;
        for (var k = 0; k < targets.count(); k++) if (targets.get(k).type == QuestQueryType.Manual) return t;
    }
    return undefined;
}

function __mistrimulti_story_letters(st) {
    var contents = ARI.inbox.contents;
    for (var i = 0; i < contents.count(); i++) {
        var mail = contents.get(i);
        if (!is_struct(mail) || mail[$ "read"] != false || !__mistrimulti_story_name(mail[$ "name"])) continue;
        var letter = LETTERS.get(mail.name);
        if (!is_struct(letter)) continue;
        var q = letter[$ "quest_to_start"];
        if (__mistrimulti_story_name(q) && __mistrimulti_story_quest_world(st, q)
            && (st.q[$ q] != undefined || QUEST_LOG.active.contains_key(q) || QUEST_LOG.completed.contains(q))) {
            mail.read = true;
            continue;
        }
        q = letter[$ "quest_to_progress"];
        if (!__mistrimulti_story_name(q) || !__mistrimulti_story_quest_world(st, q)) continue;
        var waits = __mistrimulti_story_manual_task(q);
        if (waits == undefined) continue;
        var level = st.q[$ q] ?? -1;
        if (QUEST_LOG.completed.contains(q)) level = MISTRIMULTI_STORY_DONE;
        else if (QUEST_LOG.active.contains_key(q)) level = max(level, QUEST_LOG.active.get(q).current_stage);
        if (level > waits) mail.read = true;
    }
}

function __mistrimulti_story_set_counter(key, value) {
    if (key == "n") SECRET_NARROWS = value;
    else if (key == "b") SECRET_BEACH = value;
    else SECRET_TOWER = value;
}

// A secret chest was filled when its room started: drop what someone else has taken since
function __mistrimulti_story_trim_chest(key, taken) {
    var here = CURRENT_LOCATION_ID == LocationId.BeachSecret ? "b" : (CURRENT_LOCATION_ID == LocationId.NarrowsSecret ? "n" : "t");
    if (here != key || instance_number(obj_narrows_cave_chest) == 0) return;
    var inst = instance_find(obj_narrows_cave_chest, 0);
    var node = GRID.node_parent[GRID.node_index_for_cell(inst.x div 8, inst.y div 8)];
    if (node != undefined && is_array(node[$ "items"])) array_delete(node.items, 0, taken);
}

// A way another player opened while this one stands in the same room: what the scene does to the room at its end
function __mistrimulti_story_room_refresh() {
    try {
        if (CURRENT_LOCATION_ID == LocationId.Dungeon || !instance_exists(obj_ari)) return;
        var here = false;
        for (var i = 0; i < WorldMod.LEN; i++) if (WORLD_MODS[i].location_id == CURRENT_LOCATION_ID) here = true;
        if (!here) return;
        setup_room();
        if (instance_exists(obj_eastern_road_thorny_steps) && world_mod_enabled(WorldMod.ThornyStairs)) {
            obj_eastern_road_thorny_steps.update_collisions(false);
            __mistrimulti_story_trigger_gone(obj_eastern_road_thorny_steps);
        }
        if (instance_exists(obj_narrows_control)) obj_narrows_control.update();
        if (instance_exists(obj_pq_door) && world_mod_enabled(WorldMod.PriestessQuartersMainDoor)) obj_pq_door.sprite_index = spr_priestess_quarters_doorway_main_open;
        if (instance_exists(obj_narrows_secret_build_mod_obj) && world_mod_enabled(WorldMod.NarrowsSecret)) __mistrimulti_story_trigger_gone(obj_narrows_secret_build_mod_obj);
        if (instance_exists(obj_beach_secret_build_mod_obj) && world_mod_enabled(WorldMod.BeachSecret)) __mistrimulti_story_trigger_gone(obj_beach_secret_build_mod_obj);
    } catch (e) {
        __mistrimulti_story_warn("The room could not be rebuilt after a scene: " + string(e));
    }
}

function __mistrimulti_story_trigger_gone(inst) {
    if (inst[$ "interaction_trigger"] != undefined) {
        instance_destroy(inst.interaction_trigger);
        inst.interaction_trigger = undefined;
    }
    if (inst[$ "trigger"] != undefined) {
        if (instance_exists(inst.trigger)) {
            instance_destroy(inst.trigger.receiver);
            instance_destroy(inst.trigger);
        }
        inst.trigger = undefined;
    }
}

function __mistrimulti_story_down(st, local) {
    var left = MISTRIMULTI_STORY_APPLY_MAX;
    var names = struct_get_names(st.sc);
    var rebuilt = false;
    for (var i = 0; i < array_length(names) && left > 0; i++) {
        var key = "s:" + names[i];
        if (local.sc[$ names[i]] == true || MIST.scene_history.contains(names[i]) || st.bad[$ key] == true) continue;
        left--;
        try {
            var shown = __mistrimulti_story_view_wanted(st, names[i], local) != undefined;
            if (shown ? mistrimulti_story_apply_scene_view(st, names[i]) : mistrimulti_story_apply_scene(names[i])) {
                st.stats.scenes++;
                if (!shown && CUTSCENES.get(names[i])[$ "refreshes_room_layers"] == true) rebuilt = true;
            }
            else { st.bad[$ key] = true; st.stats.refused++; }
        } catch (e) {
            st.bad[$ key] = true;
            st.stats.refused++;
            st.last_error = key + ": " + string(e);
            __mistrimulti_story_warn("Story scene " + names[i] + " could not be applied: " + string(e));
        }
    }
    if (rebuilt) __mistrimulti_story_room_refresh();
    names = struct_get_names(st.q);
    for (var i = 0; i < array_length(names) && left > 0; i++) {
        var key = "q:" + names[i];
        var want = st.q[$ names[i]];
        var cap = __mistrimulti_story_cap(st, names[i]);
        if (cap != undefined && cap < want) want = cap;
        if (want <= (local.q[$ names[i]] ?? -1) || st.bad[$ key] == true) continue;
        left--;
        try {
            if (mistrimulti_story_apply_quest(names[i], want)) st.stats.applied++;
            else { st.bad[$ key] = true; st.stats.refused++; }
        } catch (e) {
            st.bad[$ key] = true;
            st.stats.refused++;
            st.last_error = key + ": " + string(e);
            __mistrimulti_story_warn("Story quest " + names[i] + " could not be applied: " + string(e));
        }
    }
    names = struct_get_names(st.f);
    for (var i = 0; i < array_length(names); i++) if (local.f[$ names[i]] != true) T2R.write(names[i], true);
    var counters = ["n", "b", "t"];
    for (var i = 0; i < 3; i++) {
        if (st.k[$ counters[i]] <= local.k[$ counters[i]]) continue;
        __mistrimulti_story_set_counter(counters[i], st.k[$ counters[i]]);
        try { __mistrimulti_story_trim_chest(counters[i], st.k[$ counters[i]] - local.k[$ counters[i]]); } catch (e) { st.last_error = "chest: " + string(e); }
    }
}

// Events

function mistrimulti_story_claim_request(from, data, ctx) {
    if (!__mistrimulti_story_on("host") || from == 0) return { q: [], sc: [], f: [], k: {} };
    var st = __mistrimulti_story();
    if (!st.ready) return false;
    return mistrimulti_story_merge(st, data, true, MISTRIMULTI_STORY_CLAIM_MAX);
}

function mistrimulti_story_claim_result(from, result, ctx) {
    if (!__mistrimulti_story_on("join")) return true;
    var st = __mistrimulti_story();
    __mistrimulti_story_follow(st, __mistrimulti_story_host_stream());
    mistrimulti_story_merge(st, result, false, MISTRIMULTI_STORY_CLAIM_MAX);
    return true;
}

function __mistrimulti_story_mirror_has(st, key, n) {
    var kind = string_char_at(key, 1);
    var name = string_copy(key, 3, string_length(key) - 2);
    if (kind == "q") return (st.q[$ name] ?? -1) >= n;
    if (kind == "s") return st.sc[$ name] == true;
    if (kind == "f") return st.f[$ name] == true;
    return (st.k[$ name] ?? 0) >= n;
}

function mistrimulti_story_claim_reply(from, result, ctx) {
    if (!__mistrimulti_story_on("join")) return true;
    var st = __mistrimulti_story();
    var keys = struct_get_names(st.pend);
    for (var i = 0; i < array_length(keys); i++) {
        var p = st.pend[$ keys[i]];
        if (p.id != ctx.id) continue;
        struct_remove(st.pend, keys[i]);
        if (ctx[$ "lost"] != true && ctx[$ "expired"] != true && !__mistrimulti_story_mirror_has(st, keys[i], p.n)) {
            st.bad[$ "u:" + keys[i]] = true;
            st.stats.refused++;
        }
    }
    return true;
}

function mistrimulti_story_delta_event(from, data, ctx) {
    if (!__mistrimulti_story_on("join") || from != 0) return true;
    var st = __mistrimulti_story();
    // a change that overtakes the first snapshot must not be thrown away with the old mirror
    __mistrimulti_story_follow(st, __mistrimulti_story_host_stream());
    mistrimulti_story_merge(st, data, false, MISTRIMULTI_STORY_CLAIM_MAX);
    return true;
}

function mistrimulti_story_snapshot_blob(from, text, meta) {
    if (!__mistrimulti_story_on("join") || from != 0) return true;
    var st = __mistrimulti_story();
    var data = undefined;
    try { data = json_parse(text); }
    catch (e) { return true; }
    if (!is_struct(data)) return true;
    __mistrimulti_story_follow(st, __mistrimulti_story_host_stream());
    mistrimulti_story_merge(st, data, false, MISTRIMULTI_STORY_LIST_MAX);
    if (T2R.read("mm_paid_init") != true) {
        var done = struct_get_names(st.sc);
        for (var i = 0; i < array_length(done); i++) st.past[$ done[i]] = true;
    }
    if (typeof(data[$ "se"]) == "bool" && STORY_ENABLED != data.se) STORY_ENABLED = data.se;
    st.ready = true;
    return true;
}

function mistrimulti_story_peer(slot, joined, stream) {
    var r = __mistrimulti_runtime();
    if (!r.enabled || r.mode != "host" || !joined) return;
    var st = __mistrimulti_story();
    for (var i = 0; i < array_length(st.snaps); i++) if (st.snaps[i] == slot) return;
    array_push(st.snaps, slot);
}

function mistrimulti_story_gap(slot, base, expected) {
    if (slot == 0 && __mistrimulti_runtime().mode == "join") __mistrimulti_story().want_at = -1000000;
}

function mistrimulti_story_sync_event(from, data, ctx) {
    if (!__mistrimulti_story_on("host") || from == 0) return true;
    var st = __mistrimulti_story();
    for (var i = 0; i < array_length(st.snaps); i++) if (st.snaps[i] == from) return true;
    array_push(st.snaps, from);
    return true;
}

// Villagers

function __mistrimulti_story_schedule_name(i) {
    try {
        var name = T2R.schedule_name(i);
        return is_string(name) ? name : "";
    } catch (e) {
        return "";
    }
}

function mistrimulti_story_npc_capture() {
    var s = [];
    var l = [];
    var a = [];
    for (var i = 0; i < NpcId.LEN; i++) {
        array_push(s, __mistrimulti_story_schedule_name(i));
        var npc = NPCS[i];
        array_push(l, npc.location_position == undefined ? -1 : npc.location_position.location_id);
        var act = npc.activity_handler.activity;
        array_push(a, act == undefined ? -1 : act.id);
    }
    return { s: s, l: l, a: a };
}

function __mistrimulti_story_plan_valid(d) {
    if (!is_struct(d) || !__mistrimulti_story_int(d[$ "d"], 1, 1000000) || typeof(d[$ "cf"]) != "bool") return false;
    var s = d[$ "s"];
    if (!is_array(s) || array_length(s) != NpcId.LEN) return false;
    for (var i = 0; i < NpcId.LEN; i++) if (!is_string(s[i]) || string_length(s[i]) > 160) return false;
    return true;
}

function __mistrimulti_story_pos_valid(d) {
    if (!is_struct(d) || !__mistrimulti_story_int(d[$ "d"], 1, 1000000)) return false;
    var l = d[$ "l"];
    var a = d[$ "a"];
    if (!is_array(l) || !is_array(a) || array_length(l) != NpcId.LEN || array_length(a) != NpcId.LEN) return false;
    for (var i = 0; i < NpcId.LEN; i++) {
        if (!__mistrimulti_story_int(l[i], -1, 1000) || !__mistrimulti_story_int(a[i], -1, 1000)) return false;
    }
    return true;
}

function mistrimulti_story_plan_event(from, data, ctx) {
    if (!__mistrimulti_story_on("join") || from != 0 || !__mistrimulti_story_plan_valid(data)) return true;
    var st = __mistrimulti_story();
    var hs = __mistrimulti_story_host_stream();
    if (!is_struct(st.plan) || st.plan_stream != hs || data.d >= st.plan.d) {
        st.plan = data;
        st.plan_stream = hs;
    }
    return true;
}

function mistrimulti_story_pos_event(from, data, ctx) {
    if (!__mistrimulti_story_on("join") || from != 0 || !__mistrimulti_story_pos_valid(data)) return true;
    var st = __mistrimulti_story();
    var hs = __mistrimulti_story_host_stream();
    if (!is_struct(st.pos) || st.pos_stream != hs || data.d >= st.pos.d) {
        st.pos = data;
        st.pos_stream = hs;
    }
    return true;
}

function __mistrimulti_story_npc_host(st) {
    var cap = mistrimulti_story_npc_capture();
    var plan = { d: total_days(), s: cap.s, cf: CANCEL_FESTIVALS == true };
    var plan_sig = json_stringify(plan);
    if (plan_sig != st.plan_sig && mistrimulti_event_can_emit(2) && mistrimulti_event_emit("npc_plan", plan, -1)) st.plan_sig = plan_sig;
    var pos = { d: plan.d, l: cap.l, a: cap.a };
    var pos_sig = json_stringify(pos);
    if (pos_sig != st.pos_sig && mistrimulti_event_can_emit(2) && mistrimulti_event_emit("npc_pos", pos, -1)) st.pos_sig = pos_sig;
}

// The host is in a scene or its day is over: its villagers stand still, so the guests go by their own clock
function __mistrimulti_story_npc_quiet(st) {
    var none = array_create(NpcId.LEN, -1);
    var pos = { d: total_days(), l: none, a: none };
    var pos_sig = json_stringify(pos);
    if (pos_sig != st.pos_sig && mistrimulti_event_can_emit(2) && mistrimulti_event_emit("npc_pos", pos, -1)) st.pos_sig = pos_sig;
}

function __mistrimulti_story_known_schedule(st, name) {
    if (st.sched == undefined) {
        st.sched = {};
        var names = T2R.schedule_names();
        for (var i = 0; i < array_length(names); i++) st.sched[$ names[i]] = true;
    }
    return st.sched[$ name] == true;
}

function __mistrimulti_story_swap(st, npc, name) {
    npc.swap_schedule_request = { schedule_name: name, finish: false };
    st.stats.swaps++;
}

function __mistrimulti_story_npc_guest(st) {
    var plan = st.plan;
    if (!is_struct(plan) || plan.d != total_days()) return;
    if (CANCEL_FESTIVALS != plan.cf) CANCEL_FESTIVALS = plan.cf;
    var pos = is_struct(st.pos) && st.pos.d == plan.d ? st.pos : undefined;
    for (var i = 0; i < NpcId.LEN; i++) {
        var want = plan.s[i];
        var npc = NPCS[i];
        var key = string(i);
        if (st.homes[$ key] == plan.d) continue;
        if (want == "" || npc.swap_schedule_request != undefined || !__mistrimulti_story_known_schedule(st, want)) continue;
        if (__mistrimulti_story_schedule_name(i) != want) {
            __mistrimulti_story_swap(st, npc, want);
            st.miss[$ key] = 0;
            continue;
        }
        if (pos == undefined || npc.location_position == undefined) continue;
        var here = npc.location_position.location_id;
        var unseen = here != CURRENT_LOCATION_ID && pos.l[i] != CURRENT_LOCATION_ID;
        if (pos.l[i] != -1 && here != pos.l[i]) {
            st.miss[$ key] = (st.miss[$ key] ?? 0) + 1;
            if (st.miss[$ key] >= MISTRIMULTI_STORY_MISS && unseen) {
                __mistrimulti_story_swap(st, npc, want);
                st.miss[$ key] = 0;
            }
            continue;
        }
        if (!MISTRIMULTI_STORY_ACTIVITIES) continue;
        var handler = npc.activity_handler;
        var mine = handler.activity == undefined ? -1 : handler.activity.id;
        if (pos.a[i] >= 0 && pos.a[i] != mine && unseen && handler.state != ActivityState.Traveling && handler.request == undefined
            && pos.a[i] < Activity.LEN && ACTIVITIES.get(pos.a[i]) != undefined) {
            st.miss[$ key] = (st.miss[$ key] ?? 0) + 1;
            if (st.miss[$ key] >= MISTRIMULTI_STORY_MISS) {
                handler.request_activity(pos.a[i]);
                st.stats.steers++;
                st.miss[$ key] = 0;
            }
        } else {
            st.miss[$ key] = 0;
        }
    }
}

// The pass

function __mistrimulti_story_start_levels(st) {
    if (st.seen_ok || T2R.read("mm_paid_init") != true) return;
    var local = __mistrimulti_story_local(st);
    if (!st.data_ok) return;
    st.seen = local.q;
    st.seen_ok = true;
}

function __mistrimulti_story_drop_repeats(st) {
    var names = QUEST_LOG.active.keys();
    for (var i = 0; i < array_length(names); i++) {
        if (!QUEST_LOG.completed.contains(names[i]) || !__mistrimulti_story_quest_world(st, names[i])) continue;
        var quest = QUESTS.get(names[i]);
        QUEST_LOG.active.remove(names[i]);
        T2R.write("quest_" + names[i] + "_in_progress", false);
        T2R.write("quest_" + names[i] + "_complete", true);
        __mistrimulti_story_clear_boxes(quest, quest.tasks.count());
    }
}

function __mistrimulti_story_snapshot(st) {
    var up = { q: [], sc: [], f: [], k: st.k, se: STORY_ENABLED == true };
    var names = struct_get_names(st.q);
    for (var i = 0; i < min(array_length(names), MISTRIMULTI_STORY_LIST_MAX); i++) array_push(up.q, [names[i], st.q[$ names[i]]]);
    names = struct_get_names(st.sc);
    for (var i = 0; i < min(array_length(names), MISTRIMULTI_STORY_LIST_MAX); i++) array_push(up.sc, names[i]);
    names = struct_get_names(st.f);
    for (var i = 0; i < min(array_length(names), MISTRIMULTI_STORY_LIST_MAX); i++) array_push(up.f, names[i]);
    return up;
}

function __mistrimulti_story_send_snapshots(st) {
    while (array_length(st.snaps) > 0) {
        var slot = st.snaps[0];
        if (!mistrimulti_event_can_emit(3) || !mistrimulti_event_send_blob("story_snapshot", json_stringify(__mistrimulti_story_snapshot(st)), slot)) return;
        array_delete(st.snaps, 0, 1);
        var cap = mistrimulti_story_npc_capture();
        mistrimulti_event_emit("npc_plan", { d: total_days(), s: cap.s, cf: CANCEL_FESTIVALS == true }, slot);
        mistrimulti_event_emit("npc_pos", { d: total_days(), l: cap.l, a: cap.a }, slot);
    }
}

// The game advances the quest one frame after its scene or talk ends, on the very step it is at by then
function __mistrimulti_story_busy() {
    var clock = __mistrimulti_runtime()[$ "clock"];
    var in_bed = is_struct(clock) && clock[$ "bed_popup"] != undefined;
    return MIST.is_running() || MIST.last_cutscene != undefined || (!in_bed && ANCHOR.popup_is_open()) || ANCHOR.get_menu(Menu.Textbox) != undefined;
}

function mistrimulti_story_tick() {
    var r = __mistrimulti_runtime();
    if (!r.enabled || ARI == undefined) return;
    try {
        var st = __mistrimulti_story();
        st.ticks++;
        __mistrimulti_story_start_levels(st);
        if (MIST.is_running()) __mistrimulti_story_views_watch(st);
        if (__mistrimulti_story_busy()) st.busy_at = st.ticks;
        if (st.ticks mod MISTRIMULTI_STORY_PASS != 0) return;
        if (r.mode == "host" && st.ready) __mistrimulti_story_send_snapshots(st);
        if (ARI.end_of_day_status != undefined || st.ticks - (st[$ "busy_at"] ?? -100) < 3) {
            if (r.mode == "host" && st.ready && r.mask != 0 && st.ticks mod MISTRIMULTI_STORY_NPC_PASS == 0) __mistrimulti_story_npc_quiet(st);
            return;
        }
        if (r.mode == "join") __mistrimulti_story_kit_pump(r);
        if (r.mode == "host") __mistrimulti_story_host_pass(st);
        else __mistrimulti_story_guest_pass(st);
        // Reading the priestess's tablet moves its quest on at whatever step it is: only the first reader may
        var key_quest = QUEST_LOG.active.get("find_the_magic_key");
        if (key_quest != undefined && key_quest.current_stage > 2 && T2R.read("read_pq_tablet") != true) T2R.write("read_pq_tablet", true);
        if (st.ticks mod MISTRIMULTI_STORY_NPC_PASS == 0) __mistrimulti_story_house_pass(st, false);
        if (st.ticks mod MISTRIMULTI_STORY_NPC_PASS == 0) {
            try { __mistrimulti_story_magic_key(st); }
            catch (e) { st.last_error = "key: " + string(e); __mistrimulti_story_warn("The Magic Key could not be given: " + string(e)); }
        }
        if (st.ticks mod MISTRIMULTI_STORY_NPC_PASS == 0 && st.ready) {
            if (r.mode == "host" && r.mask != 0) __mistrimulti_story_npc_host(st);
            else if (r.mode == "join") __mistrimulti_story_npc_guest(st);
        }
    } catch (e) {
        __mistrimulti_story().last_error = string(e);
        __mistrimulti_story_warn("Story sync failed: " + string(e));
    }
}

// The day ends and the host's game saves: steps the others did while this game waited belong in that save
function mistrimulti_story_day_ends() {
    var r = __mistrimulti_runtime();
    if (!r.enabled || r.mode != "host" || ARI == undefined) return;
    try {
        var st = __mistrimulti_story();
        if (st.ready) __mistrimulti_story_host_pass(st);
    } catch (e) {
        __mistrimulti_story_warn("Story sync at the end of the day failed: " + string(e));
    }
}

function __mistrimulti_story_host_pass(st) {
    __mistrimulti_story_drop_repeats(st);
    __mistrimulti_story_history_hearts(st);
    var local = __mistrimulti_story_local(st);
    __mistrimulti_story_own_steps(st, local);
    __mistrimulti_story_views(st, local);
    if (!st.ready) {
        mistrimulti_story_merge(st, __mistrimulti_story_ahead_read(), true, MISTRIMULTI_STORY_LIST_MAX);
        mistrimulti_story_merge(st, __mistrimulti_story_up(st, local), false, MISTRIMULTI_STORY_LIST_MAX);
        st.ready = true;
    } else if (mistrimulti_event_can_emit(12)) {
        var accepted = mistrimulti_story_merge(st, __mistrimulti_story_up(st, local), false, 4 * MISTRIMULTI_STORY_CLAIM_MAX);
        if (!__mistrimulti_story_empty(accepted)) __mistrimulti_story_broadcast(accepted);
    }
    __mistrimulti_story_down(st, local);
    __mistrimulti_story_rewards(st);
    __mistrimulti_story_ahead_save(st);
    __mistrimulti_story_letters(st);
}

function __mistrimulti_story_ahead_save(st) {
    if (!st.ready || !st.seen_ok) return;
    var ahead = {};
    var any = false;
    var names = struct_get_names(st.q);
    for (var i = 0; i < array_length(names); i++) {
        if (st.q[$ names[i]] > (st.seen[$ names[i]] ?? -1)) {
            ahead[$ names[i]] = st.q[$ names[i]];
            any = true;
        }
    }
    var text = any ? json_stringify(ahead) : "";
    if (st[$ "ahead_text"] == text) return;
    st.ahead_text = text;
    T2R.write("mm_story_ahead", any ? text : undefined);
}

function __mistrimulti_story_ahead_read() {
    var out = { q: [], sc: [], f: [], k: {} };
    var text = T2R.read("mm_story_ahead");
    if (!is_string(text)) return out;
    var data = undefined;
    try { data = json_parse(text); }
    catch (e) { data = undefined; }
    if (!is_struct(data)) return out;
    var names = struct_get_names(data);
    for (var i = 0; i < array_length(names) && i < MISTRIMULTI_STORY_LIST_MAX; i++) array_push(out.q, [names[i], data[$ names[i]]]);
    return out;
}

function __mistrimulti_story_broadcast(d) {
    for (var i = 0; i < array_length(d.sc); i += MISTRIMULTI_STORY_CLAIM_MAX) {
        mistrimulti_event_emit("story_delta", { q: [], sc: __mistrimulti_story_slice(d.sc, i), f: [], k: {} });
    }
    for (var i = 0; i < array_length(d.q); i += MISTRIMULTI_STORY_CLAIM_MAX) {
        mistrimulti_event_emit("story_delta", { q: __mistrimulti_story_slice(d.q, i), sc: [], f: [], k: {} });
    }
    for (var i = 0; i < array_length(d.f); i += MISTRIMULTI_STORY_CLAIM_MAX) {
        mistrimulti_event_emit("story_delta", { q: [], sc: [], f: __mistrimulti_story_slice(d.f, i), k: {} });
    }
    if (array_length(struct_get_names(d.k)) > 0) mistrimulti_event_emit("story_delta", { q: [], sc: [], f: [], k: d.k });
}

function __mistrimulti_story_slice(list, start) {
    var out = [];
    for (var i = start; i < min(array_length(list), start + MISTRIMULTI_STORY_CLAIM_MAX); i++) array_push(out, list[i]);
    return out;
}

function __mistrimulti_story_guest_pass(st) {
    var r = __mistrimulti_runtime();
    var hs = __mistrimulti_story_host_stream();
    if ((r.mask & 1) == 0 || hs == "") return;
    __mistrimulti_story_follow(st, hs);
    if (!st.ready) {
        if (st.ticks - st.want_at >= MISTRIMULTI_STORY_RETRY && mistrimulti_event_emit("story_sync", {}, 0)) st.want_at = st.ticks;
        return;
    }
    __mistrimulti_story_drop_repeats(st);
    __mistrimulti_story_history_hearts(st);
    var local = __mistrimulti_story_local(st);
    __mistrimulti_story_own_steps(st, local);
    __mistrimulti_story_views(st, local);
    __mistrimulti_story_tell(st, local);
    __mistrimulti_story_down(st, local);
    __mistrimulti_story_rewards(st);
    __mistrimulti_story_letters(st);
}

function __mistrimulti_story_tell(st, local) {
    var up = __mistrimulti_story_up(st, local);
    var claim = { q: [], sc: [], f: [], k: up.k };
    for (var i = 0; i < array_length(up.q) && array_length(claim.q) < MISTRIMULTI_STORY_CLAIM_MAX; i++) {
        var p = st.pend[$ "q:" + up.q[i][0]];
        if (st.bad[$ "u:q:" + up.q[i][0]] == true) continue;
        if (!is_struct(p) || p.n < up.q[i][1]) array_push(claim.q, up.q[i]);
    }
    for (var i = 0; i < array_length(up.sc) && array_length(claim.sc) < MISTRIMULTI_STORY_CLAIM_MAX; i++) {
        if (!is_struct(st.pend[$ "s:" + up.sc[i]]) && st.bad[$ "u:s:" + up.sc[i]] != true) array_push(claim.sc, up.sc[i]);
    }
    for (var i = 0; i < array_length(up.f) && array_length(claim.f) < MISTRIMULTI_STORY_CLAIM_MAX; i++) {
        if (!is_struct(st.pend[$ "f:" + up.f[i]]) && st.bad[$ "u:f:" + up.f[i]] != true) array_push(claim.f, up.f[i]);
    }
    var counters = struct_get_names(claim.k);
    for (var i = 0; i < array_length(counters); i++) {
        var p = st.pend[$ "k:" + counters[i]];
        if ((is_struct(p) && p.n >= claim.k[$ counters[i]]) || st.bad[$ "u:k:" + counters[i]] == true) struct_remove(claim.k, counters[i]);
    }
    if (!__mistrimulti_story_empty(claim)) {
        var id = mistrimulti_event_request("story_claim", claim);
        if (id != undefined) {
            st.stats.claims++;
            for (var i = 0; i < array_length(claim.q); i++) st.pend[$ "q:" + claim.q[i][0]] = { n: claim.q[i][1], id: id };
            for (var i = 0; i < array_length(claim.sc); i++) st.pend[$ "s:" + claim.sc[i]] = { n: 1, id: id };
            for (var i = 0; i < array_length(claim.f); i++) st.pend[$ "f:" + claim.f[i]] = { n: 1, id: id };
            counters = struct_get_names(claim.k);
            for (var i = 0; i < array_length(counters); i++) st.pend[$ "k:" + counters[i]] = { n: claim.k[$ counters[i]], id: id };
        }
    }
}

// A guest's day ends: tells the host of the last step. False while a scene that just ended has yet to move its quest on
function mistrimulti_story_last_word() {
    var r = __mistrimulti_runtime();
    if (!r.enabled || r.mode != "join" || ARI == undefined || MIST.is_running()) return true;
    if (MIST.last_cutscene != undefined) return false;
    try {
        var st = __mistrimulti_story();
        if (st.ready && (r.mask & 1) != 0 && st.host_stream == __mistrimulti_story_host_stream()) __mistrimulti_story_tell(st, __mistrimulti_story_local(st));
    } catch (e) {
        __mistrimulti_story_warn("Story sync before the night failed: " + string(e));
    }
    return true;
}

// Rewards of story steps the player did not do

function __mistrimulti_story_paid(name) {
    var level = T2R.read("mm_paid_" + name);
    return is_real(level) ? level : 0;
}

function mistrimulti_story_quest_paid(name) {
    return __mistrimulti_story_paid(name) >= MISTRIMULTI_STORY_DONE;
}

function __mistrimulti_story_own_steps(st, local) {
    if (!st.seen_ok || T2R.read("mm_paid_init") != true) return;
    var names = struct_get_names(local.q);
    for (var i = 0; i < array_length(names); i++) {
        var seen = st.seen[$ names[i]] ?? -1;
        if (local.q[$ names[i]] > seen && local.q[$ names[i]] > __mistrimulti_story_paid(names[i])) {
            T2R.write("mm_paid_" + names[i], local.q[$ names[i]]);
        }
    }
}

function __mistrimulti_story_reward_quest(name) {
    var quest = QUESTS.get(name);
    if (quest == undefined || quest.category == QuestCategory.Story) return;
    if (QUEST_LOG.active.contains_key(name) || QUEST_LOG.completed.contains(name)) return;
    QUEST_LOG.start(name);
}

function __mistrimulti_story_no_gold(reward) {
    var copy = {};
    var names = struct_get_names(reward);
    for (var i = 0; i < array_length(names); i++) copy[$ names[i]] = reward[$ names[i]];
    copy.amount = 0;
    return copy;
}

function __mistrimulti_story_grant(rewards) {
    var out = List();
    for (var i = 0; i < rewards.count(); i++) {
        var reward = rewards.get(i);
        if (reward.type == QuestRewardType.Quest) __mistrimulti_story_reward_quest(reward.quest_name);
        else if (reward.type == QuestRewardType.Gold) out.push(__mistrimulti_story_no_gold(reward));
        else out.push(reward);
    }
    // What does not fit in the bag is for everybody to see, also right after a scene of this player
    var before = undefined;
    try { before = __mistrimulti_dr_instances(); } catch (e) {}
    grant_quest_rewards(out);
    if (before == undefined) return;
    try { mistrimulti_drops_share_new(before); } catch (e) { __mistrimulti_story_warn("A quest reward on the floor could not be shared: " + string(e)); }
}

function __mistrimulti_story_pay(name, from, to) {
    var quest = QUESTS.get(name);
    if (quest == undefined) return;
    for (var t = from; t < min(to, quest.tasks.count()); t++) __mistrimulti_story_grant(quest.tasks.get(t).reward_list);
    if (to < MISTRIMULTI_STORY_DONE) return;
    __mistrimulti_story_grant(quest.reward_list);
    for (var j = 0; j < quest.reward_list.count(); j++) {
        if (quest.reward_list.get(j).type == QuestRewardType.Renown) {
            ARI.pending_renown_entries.push(RenownEntry.Quest(name));
            break;
        }
    }
    if (name == "the_dragonsworn_tablet") __mistrimulti_story_tablet_recipes();
}

function __mistrimulti_story_tablet_recipes() {
    var ids = [ItemId.DragonForgedFang, ItemId.DragonForgedHorn, ItemId.DragonForgedCore, ItemId.DragonForgedPowder];
    for (var i = 0; i < array_length(ids); i++) if (ARI.recipe_unlocks[ids[i]] != true) ARI.unlock_recipe(ids[i]);
}

function __mistrimulti_story_rewards(st) {
    if (!st.data_ok) return;
    var local = __mistrimulti_story_local(st);
    var names = struct_get_names(local.q);
    var more = struct_get_names(st.q);
    for (var i = 0; i < array_length(more); i++) if (local.q[$ more[i]] == undefined) array_push(names, more[i]);
    var left = MISTRIMULTI_STORY_PAY_MAX;
    var paid_any = false;
    var first = T2R.read("mm_paid_init") != true;
    var past = [];
    for (var i = 0; i < array_length(names); i++) {
        var have = local.q[$ names[i]] ?? -1;
        var level = max(have, st.q[$ names[i]] ?? -1);
        var paid = __mistrimulti_story_paid(names[i]);
        if (first) {
            if (level > 0) {
                T2R.write("mm_paid_" + names[i], level);
                array_push(past, [names[i], level]);
            }
            continue;
        }
        var target = min(have, st.q[$ names[i]] ?? -1);
        if (target <= paid || left <= 0) continue;
        left--;
        T2R.write("mm_paid_" + names[i], target);
        try {
            __mistrimulti_story_pay(names[i], paid, target);
            st.stats.paid++;
            paid_any = true;
        } catch (e) {
            st.last_error = "pay " + names[i] + ": " + string(e);
            __mistrimulti_story_warn("The rewards of story quest " + names[i] + " could not be given: " + string(e));
        }
    }
    if (first) {
        T2R.write("mm_paid_init", true);
        if (T2R.read("mm_kit") != undefined) for (var i = 0; i < array_length(past); i++) __mistrimulti_story_quest_tools(past[i][0], past[i][1]);
    }
    st.seen = local.q;
    st.seen_ok = true;
    if (paid_any) {
        try { create_notification(ANCHOR.wrap_for_local("Story reward: you received the rewards of a story step another player completed.")); }
        catch (e) {}
    }
}

// The world has one Magic Key, and only who carries it can open the priestess's door: a friend who left with it would stop
// the story for everybody. Once it is grown, whoever comes to that door has one, and it is gone when the door is open
function __mistrimulti_story_magic_key(st) {
    var r = __mistrimulti_runtime();
    if (!st.ready || r[$ "player_ready"] != true || r[$ "character_pending"] == true || mistrimulti_player_items_unsettled()) return;
    var held = ARI.inventory.item_id_quantity(ItemId.MagicKey);
    if (QUEST_LOG.completed.contains("find_the_magic_key")) {
        if (held > 0) ARI.inventory.remove(ItemId.MagicKey, held);
        return;
    }
    var quest = QUEST_LOG.active.get("find_the_magic_key");
    if (held > 0 || quest == undefined || quest.current_stage != 5 || !instance_exists(obj_pq_door) || MIST.is_running()
        || !ARI.inventory.can_add(ItemId.MagicKey, 1)) return;
    ARI.give_item(new LiveItem(ItemId.MagicKey), 1, false, false, false);
}

// Spouses of other players live at the farm

function __mistrimulti_story_pet_of(name) {
    if (name == "juniper") return "dozy";
    if (name == "hayden") return "henrietta";
    return "";
}

function __mistrimulti_story_housemates() {
    var r = __mistrimulti_runtime();
    var map = r.mode == "host" ? r[$ "romance_spouse"] : r[$ "romance_spouse_view"];
    var out = [];
    if (!is_struct(map)) return out;
    for (var i = 0; i < NpcId.LEN; i++) {
        var name = npc_id_to_string(i);
        if (!__mistrimulti_story_married_elsewhere(map[$ name], r.uid) || NPCS[i].is_roommate()) continue;
        var kind = NPCS[i].prototype;
        if (is_struct(kind) && kind[$ "dateable"] == false) continue;
        array_push(out, { i: i, pet: false });
        var pet = try_string_to_npc_id(__mistrimulti_story_pet_of(name));
        if (pet != undefined && !NPCS[pet].is_roommate()) array_push(out, { i: pet, pet: true });
    }
    return out;
}

function __mistrimulti_story_married_elsewhere(owners, me) {
    if (!is_array(owners) || array_length(owners) > 64) return false;
    for (var i = 0; i < array_length(owners); i++) if (is_string(owners[i]) && owners[i] != me) return true;
    return false;
}

function __mistrimulti_story_roommate_schedule() {
    if (CALENDAR.day_type() == Day.Friday) return "Schedules/roommate_schedule_friday";
    if (todays_festival() != undefined) return "Schedules/roommate_schedule_festival";
    return "Schedules/roommate_schedule";
}

function __mistrimulti_story_to_bed(npc, mate, bed_taken) {
    if (mate.pet) {
        roommate_to_sleep(npc);
    } else if (bed_taken) {
        npc.location_position = roommate_home_position(npc);
        npc.talk_flag = false;
    } else {
        var key = npc_id_to_string(mate.i) + "_status";
        var old = T2R.read(key);
        T2R.write(key, "spouse");
        var failure = undefined;
        try { roommate_to_sleep(npc); }
        catch (e) { failure = e; }
        T2R.write(key, old);
        if (failure != undefined) throw failure;
    }
    npc.brain_dead = false;
}

function __mistrimulti_story_move_in(st, mate, morning, bed_taken) {
    var key = string(mate.i);
    var want = __mistrimulti_story_roommate_schedule();
    if (!__mistrimulti_story_known_schedule(st, want)) return false;
    if (__mistrimulti_story_schedule_name(mate.i) == want) return true;
    var npc = NPCS[mate.i];
    var here = npc.location_position != undefined && npc.location_position.location_id == CURRENT_LOCATION_ID;
    if (morning && !here) {
        perform_schedule_swap(mate.i, want, false, CALENDAR.unified_time());
        __mistrimulti_story_to_bed(npc, mate, bed_taken);
        st.stats.swaps++;
        return true;
    }
    if (npc.swap_schedule_request == undefined && (st.tries[$ key] ?? 0) < MISTRIMULTI_STORY_HOME_TRIES) {
        st.tries[$ key] = (st.tries[$ key] ?? 0) + 1;
        __mistrimulti_story_swap(st, npc, want);
    }
    return false;
}

function __mistrimulti_story_move_out(st, index) {
    var npc = NPCS[index];
    if (string_pos("roommate", __mistrimulti_story_schedule_name(index)) > 0 && npc.swap_schedule_request == undefined) {
        __mistrimulti_story_swap(st, npc, T2R.request_schedule(index));
    }
}

function __mistrimulti_story_house_pass(st, morning) {
    var day = total_days();
    if (st.tries_day != day) {
        st.tries_day = day;
        st.tries = {};
    }
    var mates = __mistrimulti_story_housemates();
    var listed = {};
    var bed_taken = ARI.spouse() != undefined;
    for (var m = 0; m < array_length(mates); m++) {
        var key = string(mates[m].i);
        listed[$ key] = true;
        if (st.homes[$ key] == day) continue;
        try {
            if (__mistrimulti_story_move_in(st, mates[m], morning, bed_taken)) {
                st.homes[$ key] = day;
                st.stats.homes++;
                if (!mates[m].pet) bed_taken = true;
            }
        } catch (e) {
            st.homes[$ key] = day;
            st.last_error = "home " + key + ": " + string(e);
            __mistrimulti_story_warn("A villager could not be moved into the farm house: " + string(e));
        }
    }
    var homes = struct_get_names(st.homes);
    for (var m = 0; m < array_length(homes); m++) {
        if (listed[$ homes[m]] == true) continue;
        struct_remove(st.homes, homes[m]);
        if (NPCS[real(homes[m])].is_roommate()) continue;
        try { __mistrimulti_story_move_out(st, real(homes[m])); }
        catch (e) { __mistrimulti_story_warn("A villager could not leave the farm house: " + string(e)); }
    }
}

// A new character's romance scenes
function __mistrimulti_story_scene_romance(st, name) {
    if (!is_string(name) || !CUTSCENES.contains_key(name)) return false;
    if (mistrimulti_story_heart_scene(name)) return true;
    if (st.gate_scenes[$ name] == true) return false;
    if (st.festival_dates[$ name] == true) return true;
    var c = CUTSCENES.get(name);
    if (c.romantic_choice_warning == undefined && array_length(c.heart_level_changes) == 0
        && c.test_target != SceneTestTarget.MarriageAndChildren && !__mistrimulti_story_asks_romance(c.requirements, 0)) return false;
    return c.test_target != SceneTestTarget.MainStory && c.test_target != SceneTestTarget.DragonStory
        && array_length(c.object_removals) == 0 && c.nuke == undefined && !__mistrimulti_story_quests_in(st, c.quest_to_start)
        && !(is_string(c.quest_to_progress) && __mistrimulti_story_quests_in(st, [c.quest_to_progress]));
}

function __mistrimulti_story_asks_romance(req, depth) {
    if (!is_array(req) || array_length(req) != Requirement.LEN || depth > 4) return false;
    var kinds = [Requirement.IsDatingSomeone, Requirement.IsDating, Requirement.IsSpouse, Requirement.IsPartner, Requirement.IsBestFriend,
        Requirement.HasSpouse, Requirement.HasFiance, Requirement.HasBestFriend];
    for (var i = 0; i < array_length(kinds); i++) {
        var v = req[kinds[i]];
        if (v != undefined && !(is_array(v) && array_length(v) == 0)) return true;
    }
    var any = req[Requirement.Or];
    if (is_array(any)) for (var i = 0; i < array_length(any); i++) if (__mistrimulti_story_asks_romance(any[i], depth + 1)) return true;
    return false;
}

function mistrimulti_story_new_character_scenes(names) {
    var st = __mistrimulti_story();
    __mistrimulti_story_data(st);
    if (!st.data_ok || !is_array(names)) return names;
    var out = [];
    for (var i = 0; i < array_length(names); i++) if (!__mistrimulti_story_scene_romance(st, names[i])) array_push(out, names[i]);
    return out;
}

function mistrimulti_story_new_day(ctx) {
    var r = __mistrimulti_runtime();
    if (!r.enabled || ARI == undefined) return;
    try { __mistrimulti_story_house_pass(__mistrimulti_story(), true); }
    catch (e) { __mistrimulti_story_warn("Housing the villagers failed: " + string(e)); }
}

// The journal's list is as old as its page: a quest another player has finished since then leaves it on a click
function mistrimulti_story_menu_opened(ctx) {
    if (ctx.kind != Menu.QuestLog) return;
    try {
        var menu = ctx.menu;
        menu.mm_right_page = menu.setup_right_page;
        menu.setup_right_page = method(menu, mistrimulti_story_right_page);
    } catch (e) { __mistrimulti_story_warn("The quest page could not be watched: " + string(e)); }
}

function mistrimulti_story_right_page(key) {
    if (self.context != QuestLogContext.Journal || QUEST_LOG.active.contains_key(key)) {
        self.mm_right_page(key);
        return;
    }
    self.reset_right_page();
    self.setup_left_page(self.left_scroller.get_current_y());
}
