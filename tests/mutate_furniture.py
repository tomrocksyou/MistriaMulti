"""Mutation check for furniture sync (MistriMultiRanch.gml, MistriMultiHearts.gml): each mutation must make a test of
tests/test_furniture.py fail.

    python3 tests/mutate_furniture.py

Breaks one rule at a time (the guest picks locally, items given twice, rugs or pieces on tables forgotten, the permission
not enforced, ...), runs the tests that should notice, and restores the files. Exit status 1 if a mutation goes unnoticed.
"""
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
GML = ROOT / "mod/mistrimulti/gml"
R, H = "MistriMultiRanch.gml", "MistriMultiHearts.gml"

MUTATIONS = [
    ("placement charged by item id only", R, [('''__mistrimulti_ranch_charge(result.pay, p[$ "item"]))''', '''__mistrimulti_ranch_charge(result.pay))''')],
     ["test_placing_takes_the_very_item_placed"]),
    ("guest places a date photo", R, [('''            if (use.item[$ "date_photo"] != undefined) {''', '''            if (false) {''')],
     ["test_date_photo_is_not_lost_by_placing"]),
    ("a removed chest is not emptied on guests", R, [('''                __mistrimulti_furn_empty_chests(grid.node_parent[ni]);\n''', "")],
     ["test_full_chest_taken_by_the_host_spills_once"]),
    ("paid wait ends while unanswered", R, [(''' && !struct_exists(rc.pending, rc.busy)) rc.busy = "";''', ''') rc.busy = "";''')],
     ["test_no_second_placement_of_the_same_item_while_unanswered"]),
    ("guest pickaxe not taken over", R, [('''    if (r.mode == "join") return __mistrimulti_ranch_guest_pick(r, value, ctx);''',
                                          '''    if (false) return __mistrimulti_ranch_guest_pick(r, value, ctx);''')], ["test_place_move_pick_up"]),
    ("guest also picks locally (duplicate)", R, [('''        return taken ? keep : undefined;
    } catch (e) {
        __mistrimulti_ranch_warn("A pickaxe swing could not be shared: "''', '''        return undefined;
    } catch (e) {
        __mistrimulti_ranch_warn("A pickaxe swing could not be shared: "''')], ["test_two_players_pick_the_same_piece"]),
    ("item given twice", R, [('''        ARI.give_item(item, 1);
    }
    return true;''', '''        ARI.give_item(item, 2);
    }
    return true;''')], ["test_place_move_pick_up"]),
    ("host gives the item but keeps the piece", R, [('''            if (__mistrimulti_furn_is_rug(node)) erase_rug_node(g, ni);
            else erase_object_node(g, ni);''', '''            if (__mistrimulti_furn_is_rug(node)) erase_rug_node(g, ni);''')],
     ["test_two_players_pick_the_same_piece"]),
    ("removal not applied on the other guests", R, [('''        for (var i = 0; i < min(array_length(result.del), 8); i++) __mistrimulti_ranch_remove_local(result.del[i]);''',
                                                      '''        for (var i = 0; i < 0; i++) __mistrimulti_ranch_remove_local(result.del[i]);''')], ["test_place_move_pick_up"]),
    ("ledger forgets rugs", R, [('''    if (__mistrimulti_furn_is_rug(e.node)) return e.grid.node_rug_parent[ni] == e.node;\n''', "")],
     ["test_rugs_and_pieces_on_tables"]),
    ("ledger looks for a stacked piece in the room grid", R, [('''    if (is_struct(node) && is_struct(node[$ "parent_grid"])) grid = node.parent_grid;''', "")],
     ["test_rugs_and_pieces_on_tables"]),
    ("tables not named in removals", R, [('''    if (array_length(path) > 0) rec.p = path;''', '''    if (false) rec.p = path;''')],
     ["test_rugs_and_pieces_on_tables"]),
    ("rug flag not named in removals", R, [('''    if (__mistrimulti_furn_is_rug(node)) rec.rg = 1;\n    return rec;''', '''    return rec;''')],
     ["test_rugs_and_pieces_on_tables"]),
    ("table and its pieces taken in one swing", R, [('''if (all[j].d == top) array_push(out, all[j]);''', '''array_push(out, all[j]);''')],
     ["test_rugs_and_pieces_on_tables"]),
    ("host pickaxe does not note what stands on a table", R, [('''__mistrimulti_furn_collect(top.child_grid, 1, here);''', '''{}''')],
     ["test_rugs_and_pieces_on_tables"]),
    ("guest removal ignores rugs", R, [('''                    && grid.node_rug_parent[ni].top_left_y == rec.ty) erase_rug_node(grid, ni);''',
                                        '''                    && grid.node_rug_parent[ni].top_left_y == rec.ty) {}''')], ["test_rugs_and_pieces_on_tables"]),
    ("host's own placement matched to the first piece found, not the nearest", R,
     [('''                if ((dx < 0 ? -dx : dx) + (dy < 0 ? -dy : dy) != dist) continue;''',
       '''                if (dist > 0) continue;''')], ["test_rugs_and_pieces_on_tables", "test_lossy_network_no_duplicates"]),
    ("host's own placements announced newest first", R,
     [('''    var i = 0;
    while (i < array_length(rc.watch)) {''', '''    var i = array_length(rc.watch) - 1;
    while (i >= 0) {'''), ('''        if (done || rc.n > w.until) array_delete(rc.watch, i, 1);
        else i++;''', '''        if (done || rc.n > w.until) array_delete(rc.watch, i, 1);
        i--;''')], ["test_rugs_and_pieces_on_tables"]),
    ("permission not enforced on the host", R, [('''&& from != r.id && !mistrimulti_build_allowed(from)) res = { ok: false, why: "host_only" };''',
                                                 '''&& false) res = { ok: false, why: "host_only" };''')], ["test_permission_host_only"]),
    ("guest placement not blocked early", R, [('''            if (!mistrimulti_build_allowed(r.id)) {
                __mistrimulti_ranch_say(__mistrimulti_ranch_why("host_only"));
                return false;
            }''', "")], ["test_permission_host_only"]),
    ("guest pick-up not blocked early", R, [('''            else if (!mistrimulti_build_allowed(r.id)) why = __mistrimulti_ranch_why("host_only");\n''', "")],
     ["test_permission_host_only"]),
    ("guest not told of a change", R, [('''            if (rc.n mod 20 == 17 && rc.synced) __mistrimulti_ranch_build_watch(rc);\n''', "")],
     ["test_permission_host_only"]),
    ("option not stored", H, [('''    save_text_file(r.world_path + "/options.json", json_stringify(opts));\n''', "")], ["test_permission_host_only"]),
    ("any option value accepted", H, [('''is_string(o[$ "build"]) && (o.build == "all" || o.build == "host")''', '''o[$ "build"] != undefined''')],
     ["test_option_storage"]),
    ("full chest picked up", R, [('''        if (inv != undefined && inv.total_items() > 0) return "not_empty";''',
                                  '''        if (false) return "not_empty";''')], ["test_refusals_and_hostile_requests"]),
    ("pick-up from another room", R, [('''        || !__mistrimulti_ranch_int(d[$ "o"], 0, ObjectId.LEN - 1) || !__mistrimulti_ranch_int(d[$ "rg"], 0, 1)) return __mistrimulti_ranch_no("bad_request");
    if (!__mistrimulti_ranch_here(from, mistrimulti_room_of_grid(grid))) return __mistrimulti_ranch_no("not_here");''',
                                       '''        || !__mistrimulti_ranch_int(d[$ "o"], 0, ObjectId.LEN - 1) || !__mistrimulti_ranch_int(d[$ "rg"], 0, 1)) return __mistrimulti_ranch_no("bad_request");''')],
     ["test_refusals_and_hostile_requests"]),
    ("forged table path followed", R, [('''        if (!is_struct(node) || node.top_left_x != c[0] || node.top_left_y != c[1] || !is_struct(node[$ "child_grid"])) return undefined;''',
                                        '''        if (!is_struct(node[$ "child_grid"])) return grid;''')], ["test_refusals_and_hostile_requests"]),
]

files = {name: (GML / name).read_bytes() for name in (R, H)}
bad = 0
try:
    for name, target, pairs, tests in MUTATIONS:
        text = files[target].decode("utf-8")
        ok = True
        for old, new in pairs:
            if "\r\n" in text:      # a Windows checkout
                old, new = old.replace("\n", "\r\n"), new.replace("\n", "\r\n")
            if text.count(old) != 1:
                print("MISSING PATTERN:" if old not in text else "PATTERN NOT UNIQUE:", name)
                ok = False
                break
            text = text.replace(old, new, 1)
        if not ok:
            bad += 1
            continue
        (GML / target).write_bytes(text.encode("utf-8"))
        out = subprocess.run([sys.executable, "test_furniture.py"] + tests, cwd=ROOT / "tests", capture_output=True, text=True, timeout=1800)
        (GML / target).write_bytes(files[target])
        caught = out.returncode != 0
        print(("caught " if caught else "NOT CAUGHT ") + name, flush=True)
        bad += 0 if caught else 1
finally:
    for name, data in files.items():
        (GML / name).write_bytes(data)
print(f"{len(MUTATIONS) - bad} of {len(MUTATIONS)} mutations caught")
sys.exit(1 if bad else 0)
