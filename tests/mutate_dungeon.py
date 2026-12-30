import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
GML = ROOT / "mod/mistrimulti/gml/MistriMultiDungeon.gml"

MUTATIONS = [
    ("the room names are ordered with the runtime's own < (0.4.17 to 0.4.20)", "mistrimulti_text_before(nm, names[p])", "names[p] > nm", ["test_same_floor"]),
    ("an int64 monster state is sent as 0", '''            is_real(st) || is_int64(st) ? clamp(floor(real(st)), 0, 63) : 0,''',
     '''            is_real(st) ? clamp(floor(st), 0, 63) : 0,''', ["test_followers_move_with_the_authority"]),
    ("a copy may die by itself", '''        tarball.damage = max(0, min(amount, mon.hit_points >= 2 ? mon.hit_points - 1 : mon.hit_points / 4));''', '''        tarball.damage = tarball.damage;''',
     ["test_two_players_one_enemy", "test_loss_matrix"]),
    ("a hit on the last health point is capped to nothing", '''mon.hit_points - 1 : mon.hit_points / 4));''', '''mon.hit_points - 1 : 0));''', ["test_last_health_point"]),
    ("a species' own damage rule is overridden by the hit's size", '''abs(took - given) < 0.01 ? max(took, wanted) : took''', '''max(took, wanted)''',
     ["test_species_own_damage"]),
    ("a remote kill is not silent", '''    mon.skip_destroy_logic = true;
    instance_destroy(mon);''', '''    instance_destroy(mon);''', ["test_two_players_one_enemy"]),
    ("nobody is the killer", '''        res.k = from;''', '''        res.k = -1;''', ["test_two_players_one_enemy", "test_poison_and_late_hit"]),
    ("the killer's copy is removed silently", '''        if (res[$ "k"] == r.id) mon.hit_points = 0;''', '''        if (false) mon.hit_points = 0;''',
     ["test_two_players_one_enemy"]),
    ("floors are not seeded", '''        random_set_seed(mistrimulti_dg_hash(d.my_seed, "floor:" + string(flr)));''', '''        d.errors = d.errors;''',
     ["test_seed_matters", "test_same_floor"]),
    ("the itinerary is kept", '''        runner.itinerary = itinerary;''', '''        d.errors = d.errors;''', ["test_same_floor"]),
    ("extra nodes are kept", '''            if (mistrimulti_dg_node_at(n)) erase_object_node_by_parent(GRID, n);''', '''            d.errors = d.errors;''',
     ["test_same_floor"]),
    ("the record's ladder score is ignored", '''    if (header.need > 0) runner.ladder_score_needed = header.need;''', '''    d.errors = d.errors;''', ["test_same_floor"]),
    ("the host does not apply a guest's action to its own room", '''            if (from > 0 && res[$ "ok"] == true && o != "man") mistrimulti_dg_apply(d, res);''', '''            d.errors = d.errors;''',
     ["test_two_players_one_enemy"]),
    ("swings at shared rocks are not taken over", '''        return taken ? keep : undefined;''', '''        return undefined;''', ["test_nodes"]),
    ("a chest opened elsewhere stays shut", '''        if (res[$ "op"] == 1) mistrimulti_dg_open_chest(n);''', '''        d.errors = d.errors;''', ["test_nodes"]),
    ("results sent during a join are lost", '''pend[i].v > header.rv''', '''false''', ["test_results_during_a_join"]),
    ("the run never ends", '''    else if (d.used && r.ticks - d.empty_at > MISTRIMULTI_DG_EMPTY) mistrimulti_dg_new_run(d);''', '''    d.errors = d.errors;''',
     ["test_leave_and_rejoin"]),
    ("leaving is not recorded", '''        d.at[from] = undefined;
        return { ok: true, o: "here", st: "left" };''', '''        return { ok: true, o: "here", st: "left" };''', ["test_leave_and_rejoin"]),
    ("fields are not range checked", '''    return is_real(v) && v == floor(v) && v >= lo && v <= hi;''', '''    return is_real(v);''',
     ["test_hostile_input", "test_ladder_position_and_hostile_hits"]),
    ("a second ladder is allowed", '''    if (d.lad != undefined) return false;''', '''    d.errors = d.errors;''', ["test_ladder_position_and_hostile_hits"]),
    ("poison goes unreported", '''        if (now >= expected) return;''', '''        return;''', ["test_poison_and_late_hit"]),
    ("floors share a room key", '''return ":r" + string(d.my_run) + "f" + string(d.f);''', '''return ":r" + string(d.my_run);''', ["test_floors_apart"]),
    ("another room shares the record", '''    if (fl != undefined && fl.rm != room_name) {''', '''    if (false) {''', ["test_different_rooms_are_not_shared"]),
    ("a lost host does not unshare the floor", '''    var f = d.f;
    mistrimulti_dg_unsync(d);
    d.back = f;''', '''    var f = d.f;
    d.back = f;''', ["test_unshared_floors", "test_lost_host_unshares_the_floor_in_the_real_tick"]),
    ("a floor a lost host unshared is never taken up again", '''        if (d.back >= 0 && mistrimulti_dg_online(r)) mistrimulti_dg_resume(d);''', '''        d.errors = d.errors;''',
     ["test_floor_shared_again_after_an_outage"]),
    ("a floor taken up again is not asked for as a rejoin", '''    d.retry = 0;
    d.rejoin = true;''', '''    d.retry = 0;''', ["test_floor_shared_again_after_an_outage"]),
    ("a floor taken up again is not held", '    d.held_at = __mistrimulti_runtime().ticks;\n    d.retry = 0;', '    d.errors = d.errors;\n    d.retry = 0;',
     ["test_a_floor_taken_up_again_is_held"]),
    ("the room is not remembered when its floor is unshared", '''    if (mistrimulti_dg_in_dungeon()) d.kept = mistrimulti_dg_room_held();''', '''''',
     ["test_what_a_guest_took_alone_in_an_outage_pays_once"]),
    ("a node taken alone in an outage is built again", '''        if (was != undefined && was[1] == want[0] && !mistrimulti_dg_node_at(was[0])) {''', '''        if (false) {''',
     ["test_what_a_guest_took_alone_in_an_outage_pays_once"]),
    ("a monster killed alone in an outage is spawned again", '''        if (slain != undefined && slain[1] == mr[0] && (!instance_exists(slain[0]) || slain[0].hit_points <= 0)) {''', '''        if (false) {''',
     ["test_what_a_guest_took_alone_in_an_outage_pays_once"]),
    ("a chest opened alone in an outage stays shut in the record", '''rec[4] == 0 && mistrimulti_dg_chest_opened(n)) array_push(d.gq''', '''false) array_push(d.gq''',
     ["test_what_a_guest_took_alone_in_an_outage_pays_once"]),
    ("the record keeps a monster reported gone", '''            struct_remove(fl.mons, m);''', '''            d.errors = d.errors;''',
     ["test_what_a_guest_took_alone_in_an_outage_pays_once"]),
    ("the other games keep a monster reported gone", '''if (o == "hit" || (o == "gone" && res[$ "m"] != undefined)) mistrimulti_dg_apply_hit''', '''if (o == "hit") mistrimulti_dg_apply_hit''',
     ["test_what_a_guest_took_alone_in_an_outage_pays_once"]),
    ("a restarted host does not adopt the run", '''        if (typeof(data[$ "rj"]) == "bool" && data.rj && !d.used && mistrimulti_dg_int(data[$ "seed"], 1, 2147483647)) {''',
     '''        if (false) {''', ["test_host_restart"]),
    ("followers do not move their copies", '''    mon.x = f.fx + (f.tx - f.fx) * a;''', '''    mon.x = mon.x;''', ["test_followers_move_with_the_authority"]),
    ("followers ignore the vertical place", '''    mon.y = f.fy + (f.ty - f.fy) * a;''', '''    mon.y = mon.y;''', ["test_followers_move_with_the_authority"]),
    ("followers keep their own animation", '''            if (mon.sprite_index != sprite) {''', '''            if (false) {''', ["test_followers_move_with_the_authority"]),
    ("a threatening copy is not left to its own AI", '''    if (mon.aggro || f.ss) return;''', '''    if (f.ss) return;''', ["test_follower_keeps_local_threats"]),
    ("the host is not preferred as authority", '''        if (i == r.id || (r.mask & (1 << i)) == 0 || (best >= 0 && i > best)) continue;''',
     '''        if (i == r.id || (r.mask & (1 << i)) == 0 || (best >= 0 && i < best)) continue;''', ["test_authority_election"]),
    ("a game that is not live can be elected", '''    var best = d.st == "live" && !game_paused() ? r.id : -1;''', '''    var best = r.id;''', ["test_authority_election"]),
    ("a paused game leads itself", '''d.st == "live" && !game_paused() ? r.id''', '''d.st == "live" ? r.id''', ["test_a_paused_authority_steps_aside"]),
    ("a paused game does not say so", '''    if (game_paused()) dm.z = 1;''', '''''', ["test_a_paused_authority_steps_aside"]),
    ("a paused game is still elected", ''' || dm[$ "z"] == 1) continue;''', ''') continue;''', ["test_a_paused_authority_steps_aside"]),
    ("walking in is not announced", '''f: 0, sp: true, rj: true });''', '''f: -1 });''', ["test_quick_return_shares_the_run"]),
    ("a run that ended as a guest walked in is not adopted", '''f: 0, sp: true, rj: true });''', '''f: 0, sp: true });''', ["test_an_entry_the_host_missed_is_adopted"]),
    ("a frozen authority is never replaced", '''        if (r.ticks - seen.at > MISTRIMULTI_DG_SILENT) continue;''', '''        d.errors = d.errors;''', ["test_silent_authority_and_hostile_streams"]),
    ("stream entries are not checked", '''    if (!is_array(e) || array_length(e) != 9) return false;''', '''    if (!is_array(e)) return true;''', ["test_silent_authority_and_hostile_streams"]),
    ("another game's stream is followed", '''    if (!is_struct(dm) || dm[$ "a"] != 1 || dm[$ "k"] != d.key''', '''    if (!is_struct(dm) || dm[$ "k"] != d.key''', ["test_silent_authority_and_hostile_streams"]),
    ("a stream for another floor is followed", ''' || dm[$ "k"] != d.key || !is_array(dm[$ "m"])''', ''' || !is_array(dm[$ "m"])''', ["test_silent_authority_and_hostile_streams"]),
    ("the stream is not bounded", '''    var take = min(n, MISTRIMULTI_DG_STREAM);''', '''    var take = n;''', ["test_stream_budget_and_rotation"]),
    ("the stream never rotates", '''    d.cur = n > 0 ? (d.cur + take) mod n : 0;''', '''    d.cur = 0;''', ["test_stream_budget_and_rotation"]),
    ("a chest being opened here is forced open, so its loot is lost", '''&& rd.image_speed != 0) return;''', '''&& rd.image_speed != 0 && false) return;''', ["test_chest_opened_by_one_player_pays_out"]),
    ("a slashed chest is not claimed", '''if (mistrimulti_dg_interact(ctx.node) == true) return false;''', '''''', ["test_slashed_chest_is_claimed"]),
    ("the arena reward chest is part of the record", '''if (node == mistrimulti_dg_reward_chest()) return false;''', '''''', ["test_arena_reward_chest_is_left_alone"]),
    ("the arena floor is not shared", '''(level[$ "impl"] == DungeonImpl.Enemy && !MISTRIMULTI_DG_ARENA)''', '''(level[$ "impl"] == DungeonImpl.Enemy)''', ["test_arena_floor_is_shared"]),
    ("a second arena in a day pays again", '''            d.ar = is_struct(lv) && lv[$ "impl"] == DungeonImpl.Enemy && ARI.has_seen_arena_level_today == true;''',
     '''            d.ar = false;''', ["test_arena_reward_once_a_day"]),
    ("the empty arena chest still pays", '''        chest.is_open = true;
        var rd = chest[$ "renderer"];''', '''        var rd = undefined;''', ["test_arena_reward_once_a_day"]),
    ("a special room is not announced", '''    mistrimulti_dg_special_send(d, false);
}''', '''    d.errors = d.errors;
}''', ["test_special_rooms_keep_the_run"]),
    ("a side room lets the run end", '''        if (level[$ "is_side_room"] == true || (level[$ "impl"] == DungeonImpl.Enemy && !MISTRIMULTI_DG_ARENA)) {
            mistrimulti_dg_special_enter(d, flr);''', '''        if (level[$ "is_side_room"] == true || (level[$ "impl"] == DungeonImpl.Enemy && !MISTRIMULTI_DG_ARENA)) {''',
     ["test_side_room_keeps_the_run"]),
    ("the host does not count players in special rooms", '''        d.at[from] = { run: d.run, f: f, sp: true };''', '''        d.errors = d.errors;''', ["test_special_rooms_keep_the_run"]),
    ("leaving the mines from a special room is not noticed", '''(DUNGEON_RUNNER == undefined || ARI == undefined) && mistrimulti_dg_leave(d)''',
     '''false''', ["test_special_rooms_keep_the_run"]),
    ("ghosts are never drawn", '''        var inst = mistrimulti_dg_ghost_new(e[1], e[2], sprite);''', '''        var inst = undefined;''', ["test_projectiles_are_seen_by_everybody"]),
    ("ghosts are not moved between samples", '''            mistrimulti_dg_ghost_move(g.g, at[0], at[1], g.ang);''', '''            d.errors = d.errors;''', ["test_projectiles_are_seen_by_everybody"]),
    ("ghosts keep their first sample", '''    g.x0 = e[1];
    g.y0 = e[2];''', '''    d.errors = d.errors;''', ["test_projectiles_are_seen_by_everybody"]),
    ("any sprite name is drawn", '''    return string_copy(name, 1, 12) == "spr_monster_" || string_copy(name, 1, 15) == "spr_fx_monster_";''', '''    return true;''',
     ["test_projectiles_are_seen_by_everybody", "test_hostile_projectile_streams"]),
    ("a shot its owner no longer lists stays", '''if (d.pg[$ keys[g]].s == i && !struct_exists(live, keys[g])) mistrimulti_dg_shot_free(d, keys[g]);''',
     '''d.errors = d.errors;''', ["test_projectiles_are_seen_by_everybody"]),
    ("the ghosts of a silent owner stay", '''        if (r.ticks - d.pg[$ every[a]].at > MISTRIMULTI_DG_SHOT_STALE) mistrimulti_dg_shot_free(d, every[a]);''', '''        d.errors = d.errors;''',
     ["test_projectiles_are_seen_by_everybody"]),
    ("the projectile list is not bounded", '''array_length(list) && array_length(out) < MISTRIMULTI_DG_SHOTS;''', '''array_length(list);''', ["test_projectiles_are_seen_by_everybody"]),
    ("projectile entries are not checked", '''    if (!is_array(e) || array_length(e) != 5) return false;''', '''    if (!is_array(e)) return true;''', ["test_hostile_projectile_streams"]),
    ("projectiles of another floor are drawn", ''' || dm[$ "k"] != d.key || !mistrimulti_dg_int(dm[$ "q"]''', ''' || !mistrimulti_dg_int(dm[$ "q"]''', ["test_hostile_projectile_streams"]),
    ("a projectile failure counts against the mines", '''    } catch (e) {
        mistrimulti_dg_shot_fault(d, e);
    }
}

function mistrimulti_dg_shot_fault''', '''    } catch (e) {
        mistrimulti_dg_fail(d, e);
    }
}

function mistrimulti_dg_shot_fault''', ["test_projectile_failures_stay_contained"]),
    ("failing projectiles are never switched off", '''    if (d.perr >= MISTRIMULTI_DG_SHOT_ERRORS) return;
    try {''', '''    try {''', ["test_projectile_failures_stay_contained"]),
    ("births are not announced", '''mistrimulti_dg_birth(d, mon);''', '''mon.mmdg_b = true;''', ["test_monsters_born_on_the_floor_are_shared"]),
    ("children share one key", '''        bx++;
        key = mistrimulti_dg_cell_key(bx, by);''', '''        break;''', ["test_monsters_born_on_the_floor_are_shared"]),
    ("other games do not get the children", '''    var mon = spawn_monster(res.x, res.y, mid);''', '''    var mon = undefined;''', ["test_monsters_born_on_the_floor_are_shared"]),
    ("a child removed elsewhere scores for the ladder", '''    var counted = mon.skip_destroy_logic != true;''', '''    var counted = true;''', ["test_monsters_born_on_the_floor_are_shared"]),
    ("a copy of a child is an ordinary monster", '''    mon.skip_destroy_logic = true;
    mon.mmdg_b = true;''', '''    mon.mmdg_b = true;''', ["test_monsters_born_on_the_floor_are_shared"]),
    ("the record forgets which monsters are children", '''        if (m.skip_destroy_logic == true) array_push(mr, 1);''', '''        d.errors = d.errors;''', ["test_children_survive_a_host_restart"]),
    ("a child may take a living monster's place", '''    if (struct_exists(fl.mons, key) || struct_exists(fl.gone, key)''', '''    if (struct_exists(fl.gone, key)''', ["test_monsters_born_on_the_floor_are_shared"]),
    ("a child may take a dead monster's place", ''' || struct_exists(fl.gone, key) || array_length''', ''' || array_length''', ["test_monsters_born_on_the_floor_are_shared"]),
    ("any species can be born", ''' || !struct_exists(mistrimulti_dg_monster_names(d), data.n)) return res;''', ''') return res;''', ["test_monsters_born_on_the_floor_are_shared"]),
    ("an upload the host forgot waits for ever", '''(d.st == "live" || d.st == "found")''', '''d.st == "live"''', ["test_an_upload_the_host_forgot_starts_over"]),
    ("the host's new day starts a run under a guest inside", '''    for (var i = 1; i < 8 && !was; i++) if (d.at[i] != undefined) return;
    mistrimulti_dg_new_run(d);''', '''    mistrimulti_dg_new_run(d);''', ["test_new_day_keeps_the_run_of_a_guest_inside"]),
    ("presence sent during a room change is refused", ''' || data.o == "here"''', '''''', ["test_presence_during_room_changes"]),
    ("side rooms do not keep the run", '''            mistrimulti_dg_special_enter(d, flr);
            return;
        }
        d.f = flr;''', '''            return;
        }
        d.f = flr;''', ["test_presence_during_room_changes"]),
    ("a join wipes the joiner's presence", '''        } else if (slot > 0 && slot < 8) {
''', '''        } else if (slot > 0 && slot < 8) {
            d.at[slot] = undefined;
''', ["test_special_room_after_host_restart"]),
    ("a host whose mines are off refuses without saying so", '''    if (!mistrimulti_dg_ok(d)) return { ok: false, o: data.o, off: true };''',
     '''    if (!mistrimulti_dg_ok(d)) return refuse;''', ["test_host_mines_switched_off"]),
    ("a guest keeps its floor when the host's mines are off", '''            if (d.f >= 0) mistrimulti_dg_unsync(d);
            return;''', '''            return;''', ["test_host_mines_switched_off"]),
    ("monsters can die before the record arrives", '''tarball.damage = max(0, min(tarball.damage, hhp - 1));''',
     '''tarball.damage = tarball.damage;''', ["test_monsters_and_rocks_before_the_floor_is_live", "test_a_frozen_host_releases_the_hold"]),
    ("a projectile swatted while held is read as a monster", '''instance_exists(held) ? held[$ "hit_points"] : undefined;''',
     '''instance_exists(held) ? held.hit_points : undefined;''', ["test_projectiles_swatted_while_held"]),
    ("rocks are mined before the record arrives", '''                if (mistrimulti_dg_held_cell(htool, hcell.x, hcell.y)) held = true;''',
     '''                if (false) held = true;''', ["test_monsters_and_rocks_before_the_floor_is_live"]),
    ("the hold never ends", '''        && r.ticks - d.held_at < MISTRIMULTI_DG_HOLD;''', ''';''', ["test_a_frozen_host_releases_the_hold"]),
    ("a restarted host is not told about special rooms", '''        mistrimulti_dg_special_send(d, true);''', '''        d.errors = d.errors;''', ["test_special_room_after_host_restart"]),
    ("a new day keeps the mines switched off", '''    var was = mistrimulti_dg_fresh(d);
    if (r.mode''', '''    var was = false;
    if (r.mode''', ["test_errors_are_forgotten_on_a_new_day_and_a_new_run"]),
    ("who was inside when the mines went off stays inside", '''i < 8 && !was; i++''', '''i < 8; i++''', ["test_errors_are_forgotten_on_a_new_day_and_a_new_run"]),
    ("a new run keeps the host's errors", '''    mistrimulti_dg_fresh(d);
    d.run = irandom''', '''    d.run = irandom''', ["test_errors_are_forgotten_on_a_new_day_and_a_new_run"]),
    ("a new run keeps the guest's errors", '''        if (data.run != d.run) mistrimulti_dg_fresh(d);
''', '', ["test_errors_are_forgotten_on_a_new_day_and_a_new_run"]),
]

original = GML.read_text()
bad = 0
try:
    for name, old, new, tests in MUTATIONS:
        if old not in original:
            print("MISSING PATTERN:", name)
            bad += 1
            continue
        GML.write_text(original.replace(old, new, 1))
        out = subprocess.run([sys.executable, "test_dungeon.py"] + tests, cwd=ROOT / "tests", capture_output=True, text=True, timeout=900)
        caught = out.returncode != 0
        print(("caught " if caught else "NOT CAUGHT ") + name)
        bad += 0 if caught else 1
finally:
    GML.write_text(original)
sys.exit(1 if bad else 0)
