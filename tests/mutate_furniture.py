import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
GML = ROOT / "mod/mistrimulti/gml"
R, H = "MistriMultiRanch.gml", "MistriMultiHearts.gml"

MUTATIONS = [
    ("a shared fence is taken for the guest's own", R, [("if (__mistrimulti_furn_farm_owned(node)) mistrimulti_farm_seen(rec.l, node.top_left_x, node.top_left_y);\n                else array_push", "array_push")],
     ["test_fence_belongs_to_the_farm_sync"]),
    ("a fence the farm sync brought first is not told", R, [("                        mistrimulti_farm_seen(rec.l, here[h].node.top_left_x, here[h].node.top_left_y);\n", "")],
     ["test_fence_belongs_to_the_farm_sync"]),
    ("a fence loses its infusion", R, [("                        here[h].node.infusion = rec.inf", "                        var lost = rec.inf")],
     ["test_fence_belongs_to_the_farm_sync"]),
    ("a fence is put up again later", R, [("if (__mistrimulti_furn_farm_owned({ prototype: NODE_PROTOTYPES[rec.o] })) ok = true;", "")],
     ["test_fence_belongs_to_the_farm_sync"]),
    ("the ledger keeps a fence", R, [('    if (is_struct(node) && __mistrimulti_furn_farm_owned(node)) return;', "    ")],
     ["test_fence_belongs_to_the_farm_sync"]),
    ("the taking back of a fence is refused", R, [("(!take_back && __mistrimulti_furn_farm_owned(t.node))", "__mistrimulti_furn_farm_owned(t.node)")],
     ["test_fence_belongs_to_the_farm_sync"]),
    ("a fence taken back is not told", R, [("if (farms) mistrimulti_farm_seen", "if (false) mistrimulti_farm_seen")],
     ["test_fence_belongs_to_the_farm_sync"]),
    ("a fence taken back is kept as a removal", R, [("if (!__mistrimulti_furn_farm_owned(node)) __mistrimulti_ranch_gone_add", "__mistrimulti_ranch_gone_add")],
     ["test_fence_belongs_to_the_farm_sync"]),
    ("placement charged by item id only", R, [('''__mistrimulti_ranch_charge(pay, item))''', '''__mistrimulti_ranch_charge(pay))''')],
     ["test_placing_takes_the_very_item_placed"]),
    ("a piece whose item was sold meanwhile stays placed", R, [('''    __mistrimulti_ranch_ask(rc, "", back, {});''', '''    if (false) __mistrimulti_ranch_ask(rc, "", back, {});''')],
     ["test_item_gone_before_the_placement_answer"]),
    ("a take-back is aimed where a swing would hit", R, [('''    var t = take_back ? __mistrimulti_furn_placed_at(grid, d) : __mistrimulti_furn_pick_target(grid, d.x, d.y);''',
                                                          '''    var t = __mistrimulti_furn_pick_target(grid, d.x, d.y);''')],
     ["test_item_gone_before_a_placement_on_a_table_or_rug"]),
    ("the host does not say where it placed a piece", R, [('''pay: __mistrimulti_ranch_pay_item(d.it), at: at };''', '''pay: __mistrimulti_ranch_pay_item(d.it) };''')],
     ["test_item_gone_before_a_placement_on_a_table_or_rug"]),
    ("a take-back removes a piece the game would not let go", R, [('''        if (t.node[$ "destructable"] == false) return __mistrimulti_ranch_no("refused");
        var on = [];''', '''        var on = [];''')], ["test_refusals_and_hostile_requests"]),
    ("a take-back also takes what was put on the piece", R, [('''        if (array_length(on) > 0) return __mistrimulti_ranch_no("not_empty");
        layer = [{ node: t.node, grid: t.grid, d: 0 }];''', '''        layer = __mistrimulti_furn_layer(t);''')],
     ["test_item_gone_before_a_placement_on_a_table_or_rug"]),
    ("a piece taken back is given to the bag", R, [('''    if (p.d[$ "nb"] == 1) return true;''', "")], ["test_item_gone_before_the_placement_answer"]),
    ('photo placed without its picture', R, [('if (__mistrimulti_photo_has(use.item)) __mistrimulti_photo_place', 'if (false) __mistrimulti_photo_place')],
     ['test_date_photo_placed_by_a_guest_keeps_its_picture']),
    ('photo that left the bag still asked for', R, [('else if (ARI.inventory.slot_with_item(o.item) == undefined) say', 'else if (false) say')],
     ['test_date_photo_charge_takes_no_other_photo']),
    ('another photo charged instead', R, [('if (object_id != undefined && __mistrimulti_photo_is_frame(object_id)) {', 'if (false) {')],
     ['test_date_photo_placement_answer_lost']),
    ('photo placed without a check of its key', R, [(' || __mistrimulti_photo_key(offer) != d.pk) return undefined;', ') return undefined;')],
     ['test_date_photo_hostile_data_refused']),
    ('photo of a date that gives no photo', R, [('if (DATES[offer.d][$ "photo_item"] != d.it || ', 'if (')],
     ['test_date_photo_hostile_data_refused']),
    ('picture not opened first', R, [(' || !__mistrimulti_photo_opens(offer)) return undefined;', ') return undefined;')],
     ['test_date_photo_hostile_data_refused']),
    ('opened picture not freed', R, [('        animation_remove(spr);\n', '')],
     ['test_date_photo_placed_by_a_guest_keeps_its_picture']),
    ('picture of an npc that cannot be dated', R, [('    if (NPC_PROTOTYPES[n][$ "date_photo_offset"] == undefined) return undefined;', '    if (false) return undefined;')],
     ['test_date_photo_hostile_data_refused']),
    ('int64 numbers refused', R, [('    if (!is_real(v) && !is_int64(v)) return undefined;\n    v = real(v);', '    if (!is_real(v)) return undefined;')],
     ['test_date_photo_refused_placement_keeps_it']),
    ('same picture kept twice by the host', R, [('if (index >= 0) return DATE_PHOTOS[index].photo == offer.ph ? { index: index, pd: offer } : undefined;', '')],
     ['test_date_photo_placed_by_a_guest_keeps_its_picture']),
    ('guests not told which picture hangs', R, [('            rec.dk = d.pk;\n', '')],
     ['test_date_photo_placed_by_a_guest_keeps_its_picture']),
    ("host's own photo announced without its picture", R, [('if (shown != "") rec.dk = shown;', '')],
     ['test_date_photo_placed_by_a_guest_keeps_its_picture']),
    ('missing picture never asked for', R, [('if (index == -1) __mistrimulti_photo_want(rc, w.key);', 'if (index == -1) {}')],
     ['test_date_photo_placed_by_a_guest_keeps_its_picture']),
    ('bad picture key accepted in a record', R, [('            && (rec[$ "dk"] == undefined || (__mistrimulti_photo_key_ok(rec.dk) && __mistrimulti_photo_is_frame(rec.o)));', '            ;')],
     ['test_date_photo_hostile_data_refused']),
    ('pick-up of whatever photo hangs there', R, [('if (layer[i].node == t.node && (!is_string(d[$ "dk"]) || d.dk != layer[i].dk)) return', 'if (false) return')],
     ['test_date_photo_hostile_data_refused']),
    ('photo of a vanished guest not hung again', R, [('    if (r.enabled && r.mode == "host" && !joined) __mistrimulti_photo_return(', '    if (false) __mistrimulti_photo_return(')],
     ['test_date_photo_picker_vanishes']),
    ('late answer gives the photo as well', R, [('    h.gv.x = true;\n', '')],
     ['test_date_photo_picker_vanishes']),
    ('late answer removes the photo hung again', R, [('    h.rem.no = 1;\n', '')],
     ['test_date_photo_picker_vanishes']),
    ('photo confirmed late stays on the wall', R, [('            if (h.node != undefined) __mistrimulti_photo_unhang(rc, h);\n', '')],
     ['test_date_photo_picker_vanishes']),
    ('photo lost when its place is taken', R, [('        item.date_photo = h.index;\n        ARI.give_item(item, 1);\n', '        item.date_photo = h.index;\n')],
     ['test_date_photo_picker_vanishes']),
    ('pick-up never confirmed', R, [('    array_push(rc.photo_acks, { a: "got", r: g.r, j: g.j });\n', '')],
     ['test_date_photo_host_saves_during_a_pick_up']),
    ('save without the photo on its way', R, [('    try { __mistrimulti_photo_return(__mistrimulti_ranch(), undefined); }', '    try { }')],
     ['test_date_photo_host_saves_during_a_pick_up']),
    ("a removed chest is not emptied on guests", R, [('''                __mistrimulti_furn_empty_chests(grid.node_parent[ni]);\n''', "")],
     ["test_full_chest_taken_by_the_host_spills_once"]),
    ("a piece put back is removed again with every resync", R, [("        g.re = __mistrimulti_ranch_looks(node);\n", "")],
     ["test_chest_put_back_keeps_its_items"]),
    ("a piece turned another way is kept as it was", R, [('return string(node[$ "cardinal_index"] ?? 0) + "/"', 'return "/"')],
     ["test_replaced_chest_does_not_empty_the_shared_one"]),
    ("a building site put back is removed again", R, [("            if (g.bp != rec.bp || g.x != rec.x || g.y != rec.y) continue;", "            continue;")],
     ["test_building_site_put_back_keeps_its_materials"]),
    ("the removal is told after the piece is back", R, [("    __mistrimulti_ranch_ledger_check(rc);\n    __mistrimulti_ranch_picks_check(rc);\n    __mist", "    __mist")],
     ["test_piece_put_back_at_once_stays"]),
    ("a removed piece still waits to be placed", R, [("    __mistrimulti_ranch_forget_retry(rc, rec);\n", "")],
     ["test_removed_piece_is_not_placed_later"]),
    ("a picked up piece is not in the guest's record", R, [("__mistrimulti_ranch_flow(flows, gv[j].i, gv[j].inf, 1);", "{}")],
     ["test_picked_up_piece_is_in_the_record_of_a_guest_who_left"]),
    ("a placed piece stays in the guest's record", R, [('__mistrimulti_ranch_flow(flows, its[p].i, d[$ "inf"], -its[p].n);', "{}")],
     ["test_hand_overs_and_the_record"]),
    ("a piece taken back is written to the record", R, [('d.a == "pick" && d[$ "nb"] != 1 && is_array', 'd.a == "pick" && is_array')],
     ["test_hand_overs_and_the_record"]),
    ("a photo on its way is written to the record too", R, [('if (res.gv[g][$ "dk"] == undefined) array_push', "array_push")],
     ["test_photo_on_its_way_is_not_in_the_record"]),
    ("an expired pick-up is not asked for again", R, [("    if (ctx.expired && ((p.a ==", "    if (false && ((p.a ==")],
     ["test_expired_pick_up_is_claimed_once"]),
    ("a parcel is given to another player", R, [(" || string_copy(d.w, 1, string_length(stream)) != stream)", ")")],
     ["test_expired_pick_up_is_claimed_once"]),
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
    mistrimulti_player_record_edited();
    return true;''', '''        ARI.give_item(item, 2);
    }
    mistrimulti_player_record_edited();
    return true;''')], ["test_place_move_pick_up"]),
    ("host gives the item but keeps the piece", R, [('''            if (__mistrimulti_furn_is_rug(node)) erase_rug_node(g, ni);
            else erase_object_node(g, ni);''', '''            if (__mistrimulti_furn_is_rug(node)) erase_rug_node(g, ni);''')],
     ["test_two_players_pick_the_same_piece"]),
    ("removal not applied on the other guests", R, [('''        for (var i = 0; i < min(array_length(result.del), MISTRIMULTI_RANCH_PICK_MAX); i++) __mistrimulti_ranch_remove_local(result.del[i]);''',
                                                      '''        for (var i = 0; i < 0; i++) __mistrimulti_ranch_remove_local(result.del[i]);''')], ["test_place_move_pick_up"]),
    ("guests remove only 8 pieces of a pick-up", R, [('''        for (var i = 0; i < min(array_length(result.del), MISTRIMULTI_RANCH_PICK_MAX); i++) __mistrimulti_ranch_remove_local(result.del[i]);''',
                                                       '''        for (var i = 0; i < min(array_length(result.del), 8); i++) __mistrimulti_ranch_remove_local(result.del[i]);''')],
     ["test_many_pieces_on_one_table"]),
    ("the requester is given only 16 items of a pick-up", R, [('''    for (var i = 0; i < min(array_length(gv), MISTRIMULTI_RANCH_PICK_MAX); i++) {''', '''    for (var i = 0; i < min(array_length(gv), 16); i++) {''')],
     ["test_many_pieces_on_one_table"]),
    ("the host takes more pieces than the guests apply", R, [('''    if (array_length(layer) > MISTRIMULTI_RANCH_PICK_MAX) array_delete(''', '''    if (false) array_delete(''')],
     ["test_many_pieces_on_one_table"]),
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
            if "\r\n" in text:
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
