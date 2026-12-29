// Heart unlocks

#macro MISTRIMULTI_HU_SCENE "mm_hs_"
#macro MISTRIMULTI_HU_LEVEL "mm_hl_"

function __mistrimulti_hu() {
    var hu = global[$ "__mistrimulti_hu"];
    if (!is_struct(hu)) {
        hu = { facts: {}, rewritten: 0, made: 0, error: "" };
        global.__mistrimulti_hu = hu;
    }
    return hu;
}

function mistrimulti_heart_unlocks_debug() {
    var hu = __mistrimulti_hu();
    return { facts: struct_get_names(hu.facts), rewritten: hu.rewritten, made: hu.made, error: hu.error };
}

function __mistrimulti_hu_present(v) {
    return v != undefined && !(is_array(v) && array_length(v) == 0);
}

function __mistrimulti_hu_blockers() {
    return [Requirement.IsDatingSomeone, Requirement.IsDating, Requirement.IsSpouse, Requirement.IsPartner, Requirement.IsBestFriend,
        Requirement.HasSpouse, Requirement.HasFiance, Requirement.HasBestFriend,
        Requirement.HasItem, Requirement.HasGold, Requirement.SuppliedItems, Requirement.ShippedTag, Requirement.ShippedItem,
        Requirement.DefeatedMonster, Requirement.Custom];
}

function __mistrimulti_hu_is_made(req) {
    var any = req[Requirement.Or];
    if (!is_array(any) || array_length(any) != 2 || !is_array(any[1]) || array_length(any[1]) != Requirement.LEN) return false;
    var facts = any[1][Requirement.WorldFactIs];
    if (!is_array(facts)) return false;
    for (var i = 0; i < array_length(facts); i++) {
        var name = facts[i][0];
        if (string_pos(MISTRIMULTI_HU_SCENE, name) == 1 || string_pos(MISTRIMULTI_HU_LEVEL, name) == 1) return true;
    }
    return false;
}

function __mistrimulti_hu_rewrite(req, hu, unless = undefined, depth = 0) {
    if (!is_array(req) || array_length(req) != Requirement.LEN) return false;
    if (unless != undefined && __mistrimulti_hu_present(req[Requirement.Invert])) return false;
    var block = __mistrimulti_hu_blockers();
    for (var i = 0; i < array_length(block); i++) if (__mistrimulti_hu_present(req[block[i]])) return false;
    if (__mistrimulti_hu_is_made(req)) return false;
    var inner = false;
    var groups = req[Requirement.Or];
    if (is_array(groups) && depth < 4) {
        for (var i = 0; i < array_length(groups); i++) {
            if (__mistrimulti_hu_rewrite(groups[i], hu, unless, depth + 1)) inner = true;
        }
    }
    var keep = [];
    var add = [];
    var found = [];
    var seen = req[Requirement.SeenCutscene];
    if (is_array(seen)) {
        for (var i = 0; i < array_length(seen); i++) {
            if (mistrimulti_story_heart_scene(seen[i])) {
                array_push(add, [MISTRIMULTI_HU_SCENE + seen[i], true]);
                array_push(found, { k: "s", scene: seen[i] });
            } else {
                array_push(keep, seen[i]);
            }
        }
    }
    var hearts = req[Requirement.ReachedHeartLevel];
    if (is_array(hearts)) {
        for (var i = 0; i < array_length(hearts); i++) {
            var e = hearts[i];
            if (!is_array(e) || array_length(e) != 2 || !is_numeric(e[0]) || !is_numeric(e[1]) || e[0] < 0 || e[0] >= NpcId.LEN) return inner;
            var level = floor(e[1]);
            array_push(add, [MISTRIMULTI_HU_LEVEL + npc_id_to_string(e[0]) + "_" + string(level), true]);
            array_push(found, { k: "l", npc: e[0], level: level });
        }
    }
    if (array_length(add) == 0) return inner;
    var orig = array_create(Requirement.LEN, undefined);
    var subst = array_create(Requirement.LEN, undefined);
    for (var i = 0; i < Requirement.LEN; i++) {
        orig[i] = req[i];
        subst[i] = req[i];
    }
    subst[Requirement.SeenCutscene] = array_length(keep) > 0 ? keep : undefined;
    subst[Requirement.ReachedHeartLevel] = undefined;
    var facts = [];
    var old = req[Requirement.WorldFactIs];
    if (is_array(old)) for (var i = 0; i < array_length(old); i++) array_push(facts, old[i]);
    for (var i = 0; i < array_length(add); i++) array_push(facts, add[i]);
    subst[Requirement.WorldFactIs] = facts;
    if (unless != undefined) subst[Requirement.Invert] = unless;
    for (var i = 0; i < Requirement.LEN; i++) req[i] = undefined;
    req[Requirement.Or] = [orig, subst];
    for (var i = 0; i < array_length(found); i++) hu.facts[$ add[i][0]] = found[i];
    hu.rewritten++;
    return true;
}

function __mistrimulti_hu_playing(req, index, out, depth) {
    if (!is_array(req) || array_length(req) != Requirement.LEN || depth > 4) return;
    var v = req[Requirement.SceneIsPlaying];
    if (mistrimulti_story_heart_scene(v)) {
        if (!is_array(out[$ v])) out[$ v] = [];
        array_push(out[$ v], index);
    }
    var any = req[Requirement.Or];
    if (is_array(any)) for (var i = 0; i < array_length(any); i++) __mistrimulti_hu_playing(any[i], index, out, depth + 1);
}

function __mistrimulti_hu_stock(list, hu) {
    if (!is_array(list)) return;
    for (var i = 0; i < array_length(list); i++) if (is_struct(list[i])) __mistrimulti_hu_rewrite(list[i][$ "requirements"], hu);
}

function mistrimulti_heart_unlocks_prepare() {
    var hu = __mistrimulti_hu();
    try {
        for (var i = 0; i < Requirement.LEN; i++) if (requirement_is_alias(i)) __mistrimulti_hu_rewrite(REQUIREMENT_ALIASES[i], hu);
    } catch (e) { hu.error = "aliases: " + string(e); }
    try {
        var playing = {};
        for (var i = 0; i < WorldMod.LEN; i++) __mistrimulti_hu_playing(WORLD_MODS[i].requirements, i, playing, 0);
        for (var i = 0; i < WorldMod.LEN; i++) {
            var rq = WORLD_MODS[i].requirements;
            var others = [];
            var seen = is_array(rq) && array_length(rq) == Requirement.LEN ? rq[Requirement.SeenCutscene] : undefined;
            if (is_array(seen)) {
                for (var j = 0; j < array_length(seen); j++) {
                    var mods = is_string(seen[j]) ? playing[$ seen[j]] : undefined;
                    if (is_array(mods)) for (var k = 0; k < array_length(mods); k++) if (mods[k] != i) array_push(others, WORLD_MODS[mods[k]].requirements);
                }
            }
            var unless = undefined;
            if (array_length(others) > 0) {
                unless = array_create(Requirement.LEN, undefined);
                unless[Requirement.Or] = others;
            }
            __mistrimulti_hu_rewrite(rq, hu, unless);
        }
    } catch (e) { hu.error = "world mods: " + string(e); }
    try {
        for (var s = 0; s < Store.LEN; s++) {
            var store = STORES[s];
            if (!is_struct(store) || !is_array(store[$ "categories"])) continue;
            for (var c = 0; c < array_length(store.categories); c++) {
                var cat = store.categories[c];
                if (!is_struct(cat)) continue;
                __mistrimulti_hu_stock(cat[$ "random_stock"], hu);
                __mistrimulti_hu_stock(cat[$ "constant_stock"], hu);
                var seasonal = cat[$ "seasonal"];
                if (is_array(seasonal)) for (var k = 0; k < array_length(seasonal); k++) __mistrimulti_hu_stock(seasonal[k], hu);
            }
        }
    } catch (e) { hu.error = "stores: " + string(e); }
    try {
        var keys = QUESTS.keys();
        for (var i = 0; i < array_length(keys); i++) {
            var quest = QUESTS.get(keys[i]);
            if (quest == undefined || quest.category != QuestCategory.Story) continue;
            for (var t = 0; t < quest.tasks.count(); t++) __mistrimulti_hu_rewrite(quest.tasks.get(t).requirements, hu);
        }
    } catch (e) { hu.error = "quests: " + string(e); }
    if (hu.error != "") mmapi_warn_rate_limited("mistrimulti_hu", "mistrimulti", "Heart unlocks: " + hu.error);
    return struct_get_names(hu.facts);
}

function mistrimulti_heart_unlocks_local() {
    var hu = __mistrimulti_hu();
    var names = struct_get_names(hu.facts);
    for (var i = 0; i < array_length(names); i++) {
        if (T2R.read(names[i]) == true) continue;
        var e = hu.facts[$ names[i]];
        try {
            var have = e.k == "s" ? MIST.scene_history.contains(e.scene) : NPCS[e.npc].heart_level() >= e.level;
            if (have) {
                T2R.write(names[i], true);
                hu.made++;
            }
        } catch (err) {
            hu.error = names[i] + ": " + string(err);
        }
    }
}
