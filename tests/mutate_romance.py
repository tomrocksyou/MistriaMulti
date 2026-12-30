import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
PROGRESS = ROOT / "mod/mistrimulti/gml/MistriMultiProgress.gml"
STORY = ROOT / "mod/mistrimulti/gml/MistriMultiStory.gml"
MARRIAGE = ROOT / "mod/mistrimulti/gml/MistriMultiMarriage.gml"

MUTATIONS = [
    (MARRIAGE, "an engagement is stored without its day", "            r.progress_checkpointed = 0;\n", "",
     ["test_marriage.py", "test_an_engagement_and_its_day_are_stored_together"]),
    (PROGRESS, "an engagement without a day stays without one", "    if (!none && ARI.wedding_date > CALENDAR.time) return;",
     "    if (none || ARI.wedding_date > CALENDAR.time) return;", ["test_progress.py"]),
    (PROGRESS, "a wedding day without a fiance is kept", "&& ARI.spouse() == undefined) ARI.wedding_date = undefined;",
     "&& ARI.spouse() == undefined) none = false;", ["test_progress.py"]),
    (PROGRESS, "a long list of dates is refused", "#macro MISTRIMULTI_PROGRESS_DATES 512", "#macro MISTRIMULTI_PROGRESS_DATES 256",
     ["test_progress.py"]),
    (PROGRESS, "the only date of its kind is left out", " != i) extra--;", " != undefined) extra--;", ["test_progress.py"]),
    (PROGRESS, "a married player loses the wedding day", " && ARI.spouse() == undefined) ARI.wedding_date", ") ARI.wedding_date",
     ["test_progress.py"]),
    (PROGRESS, "first claim wins again (one partner per villager)",
     "        if (mistrimulti_romance_set(r.romance, name, uid, mistrimulti_romance_romantic(status))) r.romance_dirty = true;",
     "        var held = r.romance[$ name]; if (is_array(held) && array_length(held) > 0 && held[0] != uid) continue;\n"
     "        if (mistrimulti_romance_set(r.romance, name, uid, mistrimulti_romance_romantic(status))) r.romance_dirty = true;",
     ["test_two_players_date_and_marry_the_same_villager"]),
    (PROGRESS, "one spouse per villager",
     'var married = status == "spouse" && mistrimulti_romance_spouse_free(uid, name);',
     'var married = status == "spouse" && mistrimulti_romance_spouse_free(uid, name) && (r.romance_spouse[$ name] == undefined || mistrimulti_romance_has(r.romance_spouse, name, uid));',
     ["test_two_players_date_and_marry_the_same_villager"]),
    (PROGRESS, "a stored record is downgraded",
     '''    mistrimulti_romance_apply(uid, profile[$ "relations"]);
    return [];''',
     '''    mistrimulti_romance_apply(uid, profile[$ "relations"]);
    var rel = profile[$ "relations"];
    if (is_array(rel)) for (var i = 0; i < array_length(rel); i++) if (rel[i].status == "dating" && i == 2) rel[i].status = "best_friend";
    return [];''',
     ["test_two_players_date_and_marry_the_same_villager"]),
    (PROGRESS, "the host's own status is rewritten",
     "    mistrimulti_romance_apply(r.uid, relations);\n}",
     "    mistrimulti_romance_apply(r.uid, relations);\n"
     "    for (var i = 0; i < NpcId.LEN; i++) if (array_length(r.romance[$ npc_id_to_string(i)] ?? []) > 1) T2R.write(npc_id_to_string(i) + \"_status\", \"best_friend\");\n}",
     ["test_a_guest_marriage_never_touches_the_host_or_another_record"]),
    (PROGRESS, "romance_revoke obeyed",
     '''    if (r.mode != "join" || player != 0 || !is_struct(data) || ctx.kind != "romance_claims") return true;''',
     '''    if (ctx.kind == "romance_revoke") { T2R.write(data.npcs[0] + "_status", "best_friend"); return true; }
    if (r.mode != "join" || player != 0 || !is_struct(data) || ctx.kind != "romance_claims") return true;''',
     ["test_old_revoke_is_ignored"]),
    (PROGRESS, "a guest's prompts are locked",
     "function mistrimulti_romance_prompt_guard(ctx) {\n    return undefined;",
     "function mistrimulti_romance_prompt_guard(ctx) {\n    var r = __mistrimulti_runtime(); var c = r.mode == \"host\" ? r.romance : r.romance_view;\n"
     "    if (is_real(ctx[$ \"npc_id\"]) && is_array(c[$ npc_id_to_string(ctx.npc_id)]) && !mistrimulti_romance_has(c, npc_id_to_string(ctx.npc_id), r.uid)) return false;\n    return undefined;",
     ["test_two_players_date_and_marry_the_same_villager"]),
    (PROGRESS, "a divorce removes every spouse of the villager",
     "        if (array_length(list) == 0) struct_remove(map, name);",
     "        struct_remove(map, name);",
     ["test_rejoin_and_host_restart_keep_each_players_state"]),
    (PROGRESS, "the host's romance scenes are inherited",
     '    var filter = r[$ "story_new_character_scenes"];',
     '    var filter = undefined;',
     ["test_new_character_without_the_hosts_romance_scenes"]),
    (PROGRESS, "a failing filter loses the history",
     "        mmapi_warn_rate_limited(\"mistrimulti_new_scenes\"",
     "        return [];\n        mmapi_warn_rate_limited(\"mistrimulti_new_scenes\"",
     ["test_new_character_without_the_hosts_romance_scenes"]),
    (PROGRESS, "an existing guest keeps the host's romance steps (no repair)",
     "        try { saved = mistrimulti_progress_repair_steps(data.uid, saved); }",
     "        try { saved = saved; }",
     ["test_existing_guest_gets_back_the_romance_steps_it_inherited"]),
    (PROGRESS, "a guest who watched the romance steps loses them",
     " && !mistrimulti_progress_step_watched(steps[i], sections, core.data)) {",
     ") {",
     ["test_existing_guest_gets_back_the_romance_steps_it_inherited"]),
    (PROGRESS, "an acquired item does not prove a romance step",
     "        if (mistrimulti_progress_listed(sections.almanac.acquired, step.items[i])) return true;\n", "",
     ["test_existing_guest_gets_back_the_romance_steps_it_inherited"]),
    (PROGRESS, "a carried item does not prove a romance step",
     'slot.item[$ "item_id"] == step.items[i]) return true;',
     'slot.item[$ "item_id"] == step.items[i]) return false;',
     ["test_existing_guest_gets_back_the_romance_steps_it_inherited"]),
    (PROGRESS, "an unlocked recipe does not prove a romance step",
     "            || mistrimulti_progress_listed(sections.recipes.created, step.recipes[i])) return true;",
     "            || mistrimulti_progress_listed(sections.recipes.created, step.recipes[i])) return false;",
     ["test_existing_guest_gets_back_the_romance_steps_it_inherited"]),
    (PROGRESS, "an engagement does not prove the engagement tutorial",
     '(p[$ "status"] == "fiance" || p[$ "status"] == "spouse")) return true;',
     '(p[$ "status"] == "fiance" || p[$ "status"] == "spouse")) return false;',
     ["test_existing_guest_gets_back_the_romance_steps_it_inherited"]),
    (PROGRESS, "a stork visit asked for does not prove the family planning dream",
     '        if (is_struct(facts) && facts[$ "pending_stork_visit"] == true) return true;\n', "",
     ["test_existing_guest_gets_back_the_romance_steps_it_inherited"]),
    (PROGRESS, "the host's own character is repaired",
     '    if (r.mode != "host" || uid == r.uid || !is_struct(saved)) return saved;',
     '    if (r.mode != "host" || !is_struct(saved)) return saved;',
     ["test_existing_guest_gets_back_the_romance_steps_it_inherited"]),
    (PROGRESS, "the romance steps are checked again and again",
     '    if (!is_struct(seen) || seen[$ "steps_checked"] != undefined) return saved;',
     '    if (!is_struct(seen)) return saved;',
     ["test_existing_guest_gets_back_the_romance_steps_it_inherited"]),
    (PROGRESS, "a guest's upload drops the check",
     '    if (r[$ "progress_steps_checked"] != undefined) out.steps_checked = r.progress_steps_checked;\n', "",
     ["test_existing_guest_gets_back_the_romance_steps_it_inherited"]),
    (PROGRESS, "no copy of the record is kept",
     "        array_push(copies, { dropped: dropped, record: saved });\n", "",
     ["test_existing_guest_gets_back_the_romance_steps_it_inherited"]),
    (PROGRESS, "a new character's record is born unchecked",
     "scenes: mistrimulti_progress_new_scenes(), steps_checked: 1 };",
     "scenes: mistrimulti_progress_new_scenes() };",
     ["test_existing_guest_gets_back_the_romance_steps_it_inherited"]),
    (PROGRESS, "a malformed check is accepted",
     "    if (checked != undefined && !(is_real(checked) && checked == floor(checked) && checked >= 1 && checked <= 1000)) return false;\n", "",
     ["test_existing_guest_gets_back_the_romance_steps_it_inherited"]),
    (STORY, "a player's own new spouse is sent back to the village",
     "        if (NPCS[real(homes[m])].is_roommate()) continue;\n", "",
     ["test_marrying_a_villager_housed_for_another_player"]),
    (STORY, "only the first spouse in the list counts",
     "    for (var i = 0; i < array_length(owners); i++) if (is_string(owners[i]) && owners[i] != me) return true;",
     "    if (array_length(owners) > 0 && is_string(owners[0]) && owners[0] != me) return true;",
     ["test_marrying_a_villager_housed_for_another_player"]),
    (STORY, "the filter keeps nothing personal out",
     "    if (!st.data_ok || !is_array(names)) return names;",
     "    return names;",
     ["test_romance_scene_filter"]),
    (STORY, "the host's engagement tutorial, dating tutorial and family planning dream are inherited",
     "&& !__mistrimulti_story_asks_romance(c.requirements, 0)) return false;",
     ") return false;",
     ["test_romance_steps_of_the_host_are_not_inherited"]),
    (STORY, "gate-read romance scenes are dropped",
     "    if (st.gate_scenes[$ name] == true) return false;\n", "",
     ["test_romance_scene_filter"]),
    (STORY, "a heart event a world gate reads is inherited",
     "    if (mistrimulti_story_heart_scene(name)) return true;\n", "",
     ["test_heart_event_read_by_a_world_gate_is_not_inherited"]),
    (STORY, "story-quest romance scenes are dropped",
     " && !__mistrimulti_story_quests_in(st, c.quest_to_start)\n", "\n",
     ["test_romance_scene_filter"]),
    (STORY, "the filter is not lent to the progress records",
     "    r.story_new_character_scenes = mistrimulti_story_new_character_scenes;\n", "",
     ["test_romance_scene_filter"]),
]

bad = 0
originals = {f: f.read_text() for f in (PROGRESS, STORY, MARRIAGE)}
try:
    for gml_file, name, old, new, tests in MUTATIONS:
        original = originals[gml_file]
        if old not in original:
            print("MISSING PATTERN:", name)
            bad += 1
            continue
        gml_file.write_text(original.replace(old, new, 1))
        command = tests if tests[0].endswith(".py") else ["test_romance.py"] + tests
        out = subprocess.run([sys.executable] + command, cwd=ROOT / "tests", capture_output=True, text=True, timeout=1800)
        gml_file.write_text(original)
        caught = out.returncode != 0
        print(("caught " if caught else "NOT CAUGHT ") + name)
        bad += 0 if caught else 1
finally:
    for f, text in originals.items():
        f.write_text(text)
print(f"{len(MUTATIONS) - bad}/{len(MUTATIONS)} mutations caught")
sys.exit(1 if bad else 0)
