import json
import sys

import test_ranch as tr
from test_ranch import Driver, assert_clean, fakes, hold, make_world, settle, use_item
from gml_subset import Int64
from ranch_fake import (G, make_list, FARM, HOME, ITEM_CHAIR, ITEM_LAMP, ITEM_RUG, ITEM_DESK, ITEM_VASE, ITEM_BP, ITEM_FLOOR_A,
                        O_CHAIR, O_LAMP, O_RUG, O_DESK, O_VASE, O_CHEST, O_FIXED, O_PHOTO, ITEM_PHOTO, ITEM_TREAT)

PICKAXE = G(item=G(prototype=G(tool_type=1, quality=0)), range_pattern=0)


def stand(world, location, slots=None):
    for slot, game in world.games.items():
        if slots is not None and slot not in slots:
            continue
        fake = game.node.fake
        game.node.interp.builtins["GRID"] = fake.grids[location]
        game.node.interp.builtins["CURRENT_LOCATION_ID"] = location
        fake.location = location


def obj(fake, x, y, location=HOME):
    grid = fake.grids[location]
    return grid.node_object_id[grid.try_node_index_for_cell(x, y)]


def rug(fake, x, y, location=HOME):
    grid = fake.grids[location]
    return grid.node_rug_id[grid.try_node_index_for_cell(x, y)]


def on_table(fake, x, y, cx, cy, location=HOME):
    grid = fake.grids[location]
    table = grid.node_parent[grid.try_node_index_for_cell(x, y)]
    if table is None or table.get("child_grid") is None:
        return None
    child = table.child_grid
    return child.node_object_id[child.try_node_index_for_cell(cx, cy)]


def swing(node, x, y):
    out = node.hook("mistrimulti_ranch_tool_targets", make_list([G(x=x, y=y)]), PICKAXE)
    cells = [(c.x, c.y) for c in out.data] if out is not None else [(x, y)]
    if node.rt["mode"] == "host" or out is None:
        for cx, cy in cells:
            game_pick(node.fake, node.interp.builtins["GRID"], cx, cy)
    return out


def game_pick(fake, grid, x, y):
    for xx in range(2):
        for yy in range(2):
            i = grid.try_node_index_for_cell(x + xx, y + yy)
            if i is None:
                continue
            if grid.node_object_id[i] is not None:
                node = grid.node_parent[i]
                layer, depth = [(node, grid)], 0
                todo = [(node, 0)]
                while todo:
                    n, d = todo.pop()
                    child = n.get("child_grid")
                    if child is None:
                        continue
                    for c in {id(p): p for p in child.node_parent if p is not None}.values():
                        if d + 1 > depth:
                            layer, depth = [], d + 1
                        if d + 1 == depth:
                            layer.append((c, child))
                        todo.append((c, d + 1))
                if node.destructable is False and depth == 0:
                    return
                for n, g in layer:
                    item = fake.find_item_prototype(n.object_id)
                    fake.erase(g, g.try_node_index_for_cell(n.top_left_x, n.top_left_y))
                    if item is not None:
                        fake.items[item.item_id] = fake.items.get(item.item_id, 0) + 1
                return
            if grid.node_rug_id[i] is not None:
                fake.erase_rug(grid, i)
                fake.items[ITEM_RUG] = fake.items.get(ITEM_RUG, 0) + 1
                return


def host_place(world, item_id, x, y, location=HOME):
    node = world.games[0].node
    hold(node.fake, item_id, 1)
    assert use_item(node, item_id, x, y, location=location) is None
    placed = node.fake.grids[location].write_node(x, y, node.fake.protos[item_id].object, 0)
    assert placed is not None
    node.fake.items[item_id] -= 1
    return placed


def count(fakes_, item_id, object_id, cells, location=HOME):
    host = fakes_[0]
    on_grid = sum(1 for x, y in cells if obj(host, x, y, location) == object_id)
    return on_grid + sum(f.items.get(item_id, 0) for f in fakes_)


def test_place_move_pick_up():
    for seed in range(110, 114):
        world = make_world(seed, loss=0.15, dup=0.15, jitter=50)
        host, g1, g2 = fakes(world)
        n0, n1, n2 = (world.games[i].node for i in range(3))
        stand(world, HOME)
        settle(world, 3000)
        hold(g1, ITEM_CHAIR, 1)
        assert use_item(n1, ITEM_CHAIR, 10, 10, location=HOME) is False
        settle(world, 4000)
        assert [obj(f, 10, 10) for f in (host, g1, g2)] == [O_CHAIR] * 3 and g1.items[ITEM_CHAIR] == 0
        out = swing(n1, 10, 10)
        assert out is not None and out.data == [], "the furniture cell must be taken out of the guest's swing"
        assert obj(g1, 10, 10) == O_CHAIR, "the guest's own copy is untouched until the host answers"
        settle(world, 4000)
        assert [obj(f, 10, 10) for f in (host, g1, g2)] == [None] * 3, [obj(f, 10, 10) for f in (host, g1, g2)]
        assert g1.items[ITEM_CHAIR] == 1 and g2.items.get(ITEM_CHAIR, 0) == 0 and host.items.get(ITEM_CHAIR, 0) == 0
        assert use_item(n1, ITEM_CHAIR, 14, 4, location=HOME) is False
        settle(world, 4000)
        assert [obj(f, 14, 4) for f in (host, g1, g2)] == [O_CHAIR] * 3 and g1.items[ITEM_CHAIR] == 0
        assert swing(n0, 14, 4) is None
        settle(world, 3000)
        assert [obj(f, 14, 4) for f in (host, g1, g2)] == [None] * 3 and host.items[ITEM_CHAIR] == 1
        assert swing(n2, 3, 3) is None
        lamp = host_place(world, ITEM_LAMP, 20, 20)
        lamp.infusion = "glow"
        settle(world, 3000)
        swing(n2, 20, 20)
        settle(world, 4000)
        assert (ITEM_LAMP, "inf:glow") in g2.given and g2.items[ITEM_LAMP] == 1 and obj(host, 20, 20) is None
        assert_clean(world)
    print("PASS: place, move and pick up: guest placements and pick-ups go through the host, the item comes back once, "
          "moving is pick up + place, the host's own pick-ups reach every guest, infusions travel")


def test_two_players_pick_the_same_piece():
    for seed in range(120, 128):
        world = make_world(seed, loss=0.2, dup=0.2, jitter=60)
        host, g1, g2 = fakes(world)
        n0, n1, n2 = (world.games[i].node for i in range(3))
        stand(world, HOME)
        settle(world, 3000)
        host_place(world, ITEM_CHAIR, 8, 8)
        settle(world, 4000)
        assert [obj(f, 8, 8) for f in (host, g1, g2)] == [O_CHAIR] * 3
        before = count([host, g1, g2], ITEM_CHAIR, O_CHAIR, [(8, 8)])
        swing(n1, 8, 8)
        swing(n2, 8, 8)
        if seed % 2 == 0:
            settle(world, 30)
            swing(n0, 8, 8)
        settle(world, 6000)
        got = [f.items.get(ITEM_CHAIR, 0) for f in (host, g1, g2)]
        assert sum(got) == 1, (seed, got)
        assert [obj(f, 8, 8) for f in (host, g1, g2)] == [None] * 3
        assert count([host, g1, g2], ITEM_CHAIR, O_CHAIR, [(8, 8)]) == before == 1
        losers = [f for f, n in zip((g1, g2), got[1:]) if n == 0]
        assert all(any("not there any more" in note for note in f.notes) for f in losers), [f.notes for f in losers]
        assert_clean(world)
    print("PASS: two players pick up the same piece: the first request wins, exactly one item in the world, the other is told")


def test_rugs_and_pieces_on_tables():
    world = make_world(131, loss=0.1, dup=0.1, jitter=40)
    host, g1, g2 = fakes(world)
    n0, n1, n2 = (world.games[i].node for i in range(3))
    stand(world, HOME)
    for f in (host, g1, g2):
        f.grids[HOME].write_node(18, 18, O_DESK, 0)
        f.grids[HOME].write_node(19, 19, O_VASE, 0)
    settle(world, 3000)
    for item, x, y in ((ITEM_RUG, 4, 4), (ITEM_CHAIR, 4, 4), (ITEM_DESK, 12, 12), (ITEM_VASE, 13, 12)):
        hold(g1, item, 1)
        assert use_item(n1, item, x, y, location=HOME) is False
        settle(world, 4000)
    assert [rug(f, 5, 5) for f in (host, g1, g2)] == [O_RUG] * 3
    assert [obj(f, 4, 4) for f in (host, g1, g2)] == [O_CHAIR] * 3
    assert [on_table(f, 12, 12, 1, 0) for f in (host, g1, g2)] == [O_VASE] * 3
    assert all(g1.items[i] == 0 for i in (ITEM_RUG, ITEM_CHAIR, ITEM_DESK, ITEM_VASE))
    host_place(world, ITEM_RUG, 20, 4)
    host_place(world, ITEM_VASE, 12, 13)
    settle(world, 4000)
    assert rug(g2, 21, 5) == O_RUG and on_table(g2, 12, 12, 0, 1) == O_VASE
    settle(world, 3000)
    assert rug(g1, 5, 5) == O_RUG and on_table(g1, 12, 12, 1, 0) == O_VASE and on_table(g1, 12, 12, 0, 1) == O_VASE
    world.start(2)
    world.games[2].feature = Driver(world.games[2])
    stand(world, HOME, slots=[2])
    late = world.games[2].node.fake
    settle(world, 9000)
    assert rug(late, 5, 5) == O_RUG and obj(late, 4, 4) == O_CHAIR and rug(late, 21, 5) == O_RUG
    assert on_table(late, 12, 12, 1, 0) == O_VASE and on_table(late, 12, 12, 0, 1) == O_VASE
    n2 = world.games[2].node
    swing(n1, 12, 12)
    settle(world, 4000)
    assert g1.items[ITEM_VASE] == 2 and obj(host, 12, 12) == O_DESK
    assert [on_table(f, 12, 12, 1, 0) for f in (host, g1, late)] == [None] * 3 and on_table(late, 12, 12, 0, 1) is None
    swing(n2, 12, 12)
    settle(world, 4000)
    assert late.items[ITEM_DESK] == 1 and [obj(f, 12, 12) for f in (host, g1, late)] == [None] * 3
    swing(n2, 4, 4)
    settle(world, 4000)
    assert late.items[ITEM_CHAIR] == 1 and [obj(f, 4, 4) for f in (host, g1, late)] == [None] * 3
    assert [rug(f, 5, 5) for f in (host, g1, late)] == [O_RUG] * 3
    swing(n1, 4, 4)
    settle(world, 4000)
    assert g1.items[ITEM_RUG] == 1 and [rug(f, 5, 5) for f in (host, g1, late)] == [None] * 3
    host_place(world, ITEM_DESK, 24, 12)
    host_place(world, ITEM_VASE, 24, 12)
    settle(world, 4000)
    assert on_table(g1, 24, 12, 0, 0) == O_VASE
    swing(n0, 20, 4)
    swing(n0, 25, 12)
    settle(world, 4000)
    assert [rug(f, 21, 5) for f in (g1, late)] == [None] * 2
    assert [on_table(f, 24, 12, 0, 0) for f in (g1, late)] == [None] * 2 and obj(g1, 24, 12) == O_DESK
    swing(n0, 17, 17)
    settle(world, 4000)
    assert [on_table(f, 18, 18, 1, 1) for f in (host, g1, late)] == [None] * 3 and obj(g1, 18, 18) == O_DESK
    world.start(1)
    world.games[1].feature = Driver(world.games[1])
    stand(world, HOME, slots=[1])
    later = world.games[1].node.fake
    settle(world, 9000)
    assert rug(later, 5, 5) is None and rug(later, 21, 5) is None and obj(later, 12, 12) is None and obj(later, 24, 12) == O_DESK
    assert on_table(later, 24, 12, 0, 0) is None
    assert_clean(world)
    print("PASS: rugs and pieces on tables: placed through the host, kept by the ledger, picked up layer by layer and rug last, "
          "the host's own rugs and stacked pieces shared, joiners see it all")


def _big_table(world, x, y, side):
    for f in fakes(world):
        f.node_protos()[O_DESK].size = G(x=side, y=side)
        f.grids[HOME].write_node(x, y, O_DESK, 0)
        for cx in range(side):
            for cy in range(side):
                assert f.grids[HOME].write_node(x + cx, y + cy, O_VASE, 0) is not None
    return [(cx, cy) for cx in range(side) for cy in range(side)]


def vases_on(fake, x, y, cells):
    return sum(1 for cx, cy in cells if on_table(fake, x, y, cx, cy) == O_VASE)


def test_many_pieces_on_one_table():
    world = make_world(141, loss=0.1, dup=0.1, jitter=40)
    host, g1, g2 = fakes(world)
    n1, n2 = world.games[1].node, world.games[2].node
    stand(world, HOME)
    cells = _big_table(world, 8, 8, 4)
    settle(world, 3000)
    assert [vases_on(f, 8, 8, cells) for f in (host, g1, g2)] == [16] * 3
    swing(n1, 8, 8)
    settle(world, 5000)
    assert [vases_on(f, 8, 8, cells) for f in (host, g1, g2)] == [0] * 3, [vases_on(f, 8, 8, cells) for f in (host, g1, g2)]
    assert g1.items.get(ITEM_VASE, 0) == 16, g1.items.get(ITEM_VASE, 0)
    assert [obj(f, 8, 8) for f in (host, g1, g2)] == [O_DESK] * 3, "the table itself goes with the next swing"
    world = make_world(142, loss=0.1, dup=0.1, jitter=40)
    host, g1, g2 = fakes(world)
    n1, n2 = world.games[1].node, world.games[2].node
    stand(world, HOME)
    cells = _big_table(world, 8, 8, 6)
    settle(world, 3000)
    swing(n2, 8, 8)
    settle(world, 5000)
    left = [vases_on(f, 8, 8, cells) for f in (host, g1, g2)]
    assert left[0] > 0 and left == [left[0]] * 3 and g2.items.get(ITEM_VASE, 0) == 36 - left[0], (left, g2.items.get(ITEM_VASE, 0))
    swing(n2, 8, 8)
    settle(world, 5000)
    assert [vases_on(f, 8, 8, cells) for f in (host, g1, g2)] == [0] * 3 and g2.items.get(ITEM_VASE, 0) == 36
    assert_clean(world)
    print("PASS: a table with many pieces: every guest removes what the host took away, the swinging guest gets every item")


def test_lossy_network_no_duplicates():
    for seed in range(140, 144):
        world = make_world(seed, loss=0.25, dup=0.25, jitter=80)
        host, g1, g2 = fakes(world)
        n1, n2 = world.games[1].node, world.games[2].node
        stand(world, HOME)
        settle(world, 4000)
        cells = [(2 + 3 * k, 20) for k in range(6)]
        for x, y in reversed(cells):
            host_place(world, ITEM_LAMP, x, y)
        settle(world, 5000)
        before = count([host, g1, g2], ITEM_LAMP, O_LAMP, cells)
        for _ in range(3):
            for x, y in cells:
                swing(n1, x, y)
                swing(n2, x + 1, y)
                settle(world, 120)
        settle(world, 10000)
        assert count([host, g1, g2], ITEM_LAMP, O_LAMP, cells) == before == 6, (seed, [f.items for f in (host, g1, g2)])
        assert all(obj(f, x, y) is None for f in (host, g1, g2) for x, y in cells)
        assert_clean(world)
    print("PASS: lossy network: two guests sweeping a row under 25 % loss and duplication take every piece exactly once")


def test_host_restart():
    world = make_world(151, loss=0.05, jitter=30)
    host, g1, g2 = fakes(world)
    n1 = world.games[1].node
    stand(world, HOME)
    for f in (host, g1, g2):
        f.grids[HOME].write_node(6, 6, O_CHAIR, 0)
    settle(world, 3000)
    world.net.partition(0, 1)
    swing(n1, 6, 6)
    settle(world, 1000)
    world.start(0)
    world.games[0].feature = Driver(world.games[0])
    stand(world, HOME, slots=[0])
    world.games[0].node.fake.grids[HOME].write_node(6, 6, O_CHAIR, 0)
    world.net.partition(0, 1, False)
    settle(world, 15000)
    new_host = world.games[0].node.fake
    assert g1.items.get(ITEM_CHAIR, 0) == 0, "an unanswered pick-up gives nothing"
    assert obj(new_host, 6, 6) == O_CHAIR and obj(g1, 6, 6) == O_CHAIR and obj(g2, 6, 6) == O_CHAIR
    assert world.games[1].node.call("mistrimulti_ranch_debug")["synced"] is True
    swing(n1, 6, 6)
    settle(world, 5000)
    assert g1.items[ITEM_CHAIR] == 1 and [obj(f, 6, 6) for f in (new_host, g1, g2)] == [None] * 3
    assert_clean(world)
    print("PASS: host restart: an unanswered pick-up gives nothing and the piece stays everywhere; the new session works")


def test_late_joiner():
    world = make_world(161, loss=0.1, jitter=40)
    host, g1, g2 = fakes(world)
    n1 = world.games[1].node
    stand(world, HOME)
    for f in (host, g1, g2):
        f.grids[HOME].write_node(16, 16, O_CHAIR, 0)
    world.net.partition(0, 2)
    settle(world, 3000)
    swing(n1, 16, 16)
    hold(g1, ITEM_LAMP, 1)
    use_item(n1, ITEM_LAMP, 2, 2, location=HOME)
    settle(world, 4000)
    swing(n1, 2, 2)
    settle(world, 4000)
    use_item(n1, ITEM_LAMP, 8, 2, location=HOME)
    settle(world, 4000)
    assert g1.items[ITEM_CHAIR] == 1 and g1.items[ITEM_LAMP] == 0
    world.net.partition(0, 2, False)
    world.start(2)
    world.games[2].feature = Driver(world.games[2])
    stand(world, HOME, slots=[2])
    late = world.games[2].node.fake
    late.grids[HOME].write_node(16, 16, O_CHAIR, 0)
    settle(world, 10000)
    assert obj(late, 16, 16) is None and obj(late, 2, 2) is None and obj(late, 8, 2) == O_LAMP
    assert_clean(world)
    print("PASS: late joiner: pieces picked up (also from the save) and moved during the session match on a game that joins later")


def test_permission_host_only():
    world = make_world(171, loss=0.1, dup=0.1, jitter=40)
    host, g1, g2 = fakes(world)
    n0, n1, n2 = (world.games[i].node for i in range(3))
    stand(world, HOME)
    settle(world, 3000)
    host_place(world, ITEM_CHAIR, 10, 10)
    settle(world, 3000)
    assert n0.call("mistrimulti_build_status_text") == "Building: everyone"
    n1.call("mistrimulti_build_hotkey")
    assert any("Only the host" in note for note in g1.notes), "a guest cannot change it"
    n0.call("mistrimulti_build_hotkey")
    assert '"build":"host"' in host.files["worlds/w/options.json"].replace(" ", ""), host.files
    assert any("only you" in note for note in host.notes)
    settle(world, 3000)
    assert n1.call("mistrimulti_build_status_text") == "Building: host only"
    assert any("keeps furniture and buildings" in note for note in g1.notes), g1.notes
    g1.notes.clear()
    hold(g1, ITEM_LAMP, 1)
    assert use_item(n1, ITEM_LAMP, 4, 4, location=HOME) is False
    hold(g1, ITEM_FLOOR_A, 1)
    assert use_item(n1, ITEM_FLOOR_A, location=HOME) is False
    out = swing(n1, 10, 10)
    assert out is not None and out.data == []
    stand(world, FARM, slots=[1])
    hold(g1, ITEM_BP, 1)
    assert use_item(n1, ITEM_BP) is False
    stand(world, HOME, slots=[1])
    assert n1.call("mistrimulti_ranch_debug")["pending"] == 0, "refused on the guest itself: nothing is asked"
    assert len([n for n in g1.notes if "only the host may" in n]) >= 4, g1.notes
    settle(world, 4000)
    assert g1.items[ITEM_LAMP] == 1 and g1.items[ITEM_FLOOR_A] == 1 and g1.items[ITEM_BP] == 1 and g1.items.get(ITEM_CHAIR, 0) == 0
    assert obj(host, 4, 4) is None and obj(host, 10, 10) == O_CHAIR and host.decor.floorings["home"].flooring == "default_v1"
    for payload in ({"a": "place", "t": "f", "l": HOME, "x": 4, "y": 4, "o": O_LAMP, "r": 0, "it": ITEM_LAMP, "inf": ""},
                    {"a": "pick", "l": HOME, "x": 10, "y": 10, "o": O_CHAIR, "tx": 10, "ty": 10, "rg": 0},
                    {"a": "place", "t": "fl", "l": HOME, "it": ITEM_FLOOR_A}):
        n2.call("mistrimulti_event_request", "ranch_act", payload)
    settle(world, 4000)
    assert obj(host, 4, 4) is None and obj(g2, 10, 10) == O_CHAIR and g2.items.get(ITEM_CHAIR, 0) == 0
    assert host.decor.floorings["home"].flooring == "default_v1"
    host_place(world, ITEM_LAMP, 16, 4)
    swing(n0, 10, 10)
    settle(world, 4000)
    assert obj(g1, 16, 4) == O_LAMP and obj(g2, 10, 10) is None
    n0.call("mistrimulti_build_hotkey")
    settle(world, 3000)
    assert use_item(n1, ITEM_LAMP, 4, 4, location=HOME) is False
    settle(world, 4000)
    assert obj(host, 4, 4) == O_LAMP and obj(g2, 4, 4) == O_LAMP and g1.items[ITEM_LAMP] == 0
    assert_clean(world)
    print("PASS: permission: \"host only\" (stored with the world, switched by the host) refuses guests early and on the host, "
          "with a notice and nothing taken; the host still places and picks up; \"everyone\" again works")


def test_option_storage():
    world = make_world(175, guests=1)
    n0 = world.games[0].node
    assert n0.call("mistrimulti_world_options_clean", G(hearts="shared"))["build"] == "all"
    assert n0.call("mistrimulti_world_options_clean", G(build="host"))["build"] == "host"
    assert n0.call("mistrimulti_world_options_clean", G(build="everyone!"))["build"] == "all"
    assert n0.call("mistrimulti_world_options_clean", G(build=1))["build"] == "all"
    n0.call("mistrimulti_world_options_pending", G(hearts="own", build="host"))
    opts = n0.call("mistrimulti_world_options_load", "worlds/new")
    assert opts["build"] == "host" and '"build":"host"' in n0.fake.files["worlds/new/options.json"]
    assert world.games[1].node.call("mistrimulti_world_options_set", "build", "host") is False
    print("PASS: option storage: missing or bad values mean everyone; a new world stores the popup's choice; only the host sets it")


def test_refusals_and_hostile_requests():
    world = make_world(181, loss=0.05, jitter=30)
    host, g1, g2 = fakes(world)
    n1, n2 = world.games[1].node, world.games[2].node
    stand(world, HOME)
    for f in (host, g1, g2):
        grid = f.grids[HOME]
        grid.write_node(2, 2, O_FIXED, 0)
        chest = grid.write_node(6, 2, O_CHEST, 0)
        if f is host:
            chest.contents[ITEM_LAMP] = 3
        grid.write_node(10, 2, O_CHEST, 0)
        grid.write_node(14, 2, O_CHAIR, 0)
    settle(world, 3000)
    assert swing(n1, 2, 2) is None
    g1.notes.clear()
    swing(n1, 6, 2)
    swing(n1, 10, 2)
    settle(world, 4000)
    assert obj(host, 6, 2) == O_CHEST and obj(g1, 6, 2) == O_CHEST and any("Empty it first" in n for n in g1.notes)
    assert obj(host, 10, 2) is None and obj(g2, 10, 2) is None
    stand(world, FARM, slots=[2])
    settle(world, 2000)
    base = {"a": "pick", "l": HOME, "x": 14, "y": 2, "o": O_CHAIR, "tx": 14, "ty": 2, "rg": 0}
    n2.call("mistrimulti_event_request", "ranch_act", base)
    settle(world, 2000)
    stand(world, HOME, slots=[2])
    settle(world, 2000)
    bad = [dict(base, o=O_LAMP), dict(base, tx=15), dict(base, rg=1), dict(base, rg=2), dict(base, x=5000), dict(base, x=-1),
           dict(base, x=2.5), dict(base, o="chair"), dict(base, l=77), dict(base, l="b9_9"), dict(base, l=None), dict(base, tx=None),
           {"a": "pick"}, dict(base, o=[O_CHAIR])]
    for payload in bad:
        n2.call("mistrimulti_event_request", "ranch_act", payload)
    for payload in (dict(base, x=2, y=2, o=O_FIXED, tx=2, ty=2, nb=1), dict(base, nb=1, p=[[14, 2]]), dict(base, nb=1, p="x"),
                    dict(base, nb=1, p=[[1, 2, 3]]), dict(base, nb=1, tx=0, ty=0, p=[[14, 2]])):
        n2.call("mistrimulti_event_request", "ranch_act", payload)
    settle(world, 4000)
    assert obj(host, 14, 2) == O_CHAIR and obj(g1, 14, 2) == O_CHAIR and g2.items.get(ITEM_CHAIR, 0) == 0
    assert obj(host, 2, 2) == O_FIXED and obj(g1, 2, 2) == O_FIXED, "a forged take-back removed a piece the game would not let go"
    for rec in ({"k": "f", "l": HOME, "x": 14, "y": 2, "o": O_CHAIR, "tx": 14, "ty": 2, "p": [[14, 2]]},
                {"k": "f", "l": HOME, "x": 14, "y": 2, "o": O_CHAIR, "tx": 14, "ty": 2, "p": "x"},
                {"k": "f", "l": HOME, "x": 14, "y": 2, "o": O_CHAIR, "tx": 14, "ty": 2, "p": [[1, 2, 3]]},
                {"k": "f", "l": HOME, "x": 14, "y": 2, "o": O_CHAIR, "tx": 14, "ty": 2, "rg": 1}):
        n1.call("__mistrimulti_ranch_remove_local", rec)
    n2.call("mistrimulti_event_emit", "ranch_struct", {"del": [{"k": "f", "l": HOME, "x": 14, "y": 2, "o": O_CHAIR, "tx": 14, "ty": 2}]}, -1)
    settle(world, 3000)
    assert obj(g1, 14, 2) == O_CHAIR and obj(host, 14, 2) == O_CHAIR
    assert_clean(world)
    print("PASS: refusals and hostile input: fixed pieces stay with the game, full chests are refused, an empty one goes, other rooms, "
          "rubbish requests and forged removals change nothing")


def slotted_bag(fake, items):
    slots = [G(item=item, count=1) for item in items]
    same = lambda a, b: a.item_id == b.item_id and a.get("infusion") == b.get("infusion") and a.get("date_photo") == b.get("date_photo")

    def take(slot, n=1):
        slot.count -= n
        if slot.count <= 0:
            slot.item, slot.count = None, 0

    for slot in slots:
        slot.remove = lambda n, slot=slot: take(slot, n)

    def remove(item_id, n=1):
        for slot in slots:
            if n > 0 and slot.item is not None and slot.item.item_id == item_id:
                k = min(slot.count, n)
                take(slot, k)
                n -= k

    inv = fake.ari.inventory
    inv.item_id_quantity = lambda i: sum(s.count for s in slots if s.item is not None and s.item.item_id == i)
    inv.remove = remove
    inv.slot_with_item = lambda item: next((s for s in slots if s.item is not None and same(s.item, item)), None)
    return slots


def place_item(node, item, x, y):
    fake = node.fake
    proto = fake.protos[item.item_id]
    item.prototype = proto
    node.hook("mistrimulti_ranch_use_guard", item)
    ctx = G(grid=fake.grids[HOME], x=x, y=y, proto=fake.node_protos()[proto.object], stack_count=0, rotation=0)
    return node.hook("mistrimulti_ranch_place_guard", ctx)


def test_placing_takes_the_very_item_placed():
    world = make_world(201)
    host, g1, g2 = fakes(world)
    n1 = world.games[1].node
    stand(world, HOME)
    settle(world, 3000)
    plain, infused = G(item_id=ITEM_CHAIR, infusion=None), G(item_id=ITEM_CHAIR, infusion="glow")
    slots = slotted_bag(g1, [plain, infused])
    assert place_item(n1, infused, 10, 10) is False
    settle(world, 4000)
    assert obj(host, 10, 10) == O_CHAIR
    left = [s.item for s in slots if s.item is not None]
    assert left == [plain], "the infused chair was placed, so the plain one stays: " + str([i.get("infusion") for i in left])
    assert_clean(world)
    print("PASS: a guest's placement takes the item that was placed out of the bag, not another of the same kind")


# Date photos

PICTURE = "img:" + "Qm9va2luZyBhIGRhdGU" * 500
OTHER_PICTURE = "img:" + "c3Vuc2V0" * 40


def add_photo(fake, picture, npc=1, date=0, ts=4242):
    fake.date_photos.append(G(photo=picture, photo_decompressed=None, npc=npc, timestamp=ts, date=date))
    return G(item_id=ITEM_PHOTO, infusion=None, date_photo=len(fake.date_photos) - 1)


def picture_at(fake, x, y, location=HOME):
    grid = fake.grids[location]
    node = grid.node_parent[grid.try_node_index_for_cell(x, y)]
    if node is None or node.get("date_photo") is None:
        return None
    e = fake.date_photos[int(node.date_photo)]
    return (e["photo"], e["npc"], e["timestamp"], e["date"])


def test_date_photo_placed_by_a_guest_keeps_its_picture():
    world = make_world(202, loss=0.1, dup=0.1, jitter=40)
    host, g1, g2 = fakes(world)
    n0, n1, n2 = (world.games[i].node for i in range(3))
    stand(world, HOME)
    settle(world, 3000)
    other = add_photo(g1, OTHER_PICTURE, npc=0, ts=1000)
    photo = add_photo(g1, PICTURE)
    mine = (PICTURE, 1, 4242, 0)
    own_index = photo.date_photo
    slots = slotted_bag(g1, [other, photo])
    assert place_item(n1, photo, 10, 4) is False, "the guest's game does not place it itself"
    settle(world, 8000)
    assert [obj(f, 10, 4) for f in (host, g1, g2)] == [O_PHOTO] * 3
    assert [picture_at(f, 10, 4) for f in (host, g1, g2)] == [mine] * 3, "every game shows the guest's picture"
    assert g1.date_photos[own_index].photo == PICTURE and len(g1.date_photos) == own_index + 1, "the placer's own copy is reused"
    assert [s.item for s in slots if s.item is not None] == [other], "exactly the placed photo left the bag"
    assert not host.sprites, "the host's test opening of the picture is freed"
    world.start(2)
    world.games[2].feature = Driver(world.games[2])
    stand(world, HOME, slots=[2])
    late = world.games[2].node.fake
    n2 = world.games[2].node
    settle(world, 9000)
    assert obj(late, 10, 4) == O_PHOTO and picture_at(late, 10, 4) == mine
    swing(n2, 10, 4)
    settle(world, 5000)
    assert [obj(f, 10, 4) for f in (host, g1, late)] == [None] * 3
    assert late.photos_given == [(ITEM_PHOTO, mine)] and late.items.get(ITEM_PHOTO) == 1
    assert not g1.photos_given and not host.photos_given and host.items.get(ITEM_PHOTO, 0) == 0
    back = G(item_id=ITEM_PHOTO, infusion=None, date_photo=next(i for i, e in enumerate(late.date_photos) if e["photo"] == PICTURE))
    slotted_bag(late, [back])
    assert place_item(n2, back, 20, 4) is False
    settle(world, 8000)
    assert [picture_at(f, 20, 4) for f in (host, g1, late)] == [mine] * 3
    assert sum(1 for e in host.date_photos if e["photo"] == PICTURE) == 1, "the host keeps one copy of a picture"
    hosts = add_photo(host, OTHER_PICTURE, npc=1, date=1, ts=777)
    frame = host_place(world, ITEM_PHOTO, 24, 4)
    frame.date_photo = hosts.date_photo
    settle(world, 8000)
    assert [picture_at(f, 24, 4) for f in (g1, late)] == [(OTHER_PICTURE, 1, 777, 1)] * 2
    swing(n1, 24, 4)
    settle(world, 5000)
    assert g1.photos_given == [(ITEM_PHOTO, (OTHER_PICTURE, 1, 777, 1))] and obj(host, 24, 4) is None
    slotted_bag(g1, [G(item_id=ITEM_PHOTO, infusion=None)])
    assert place_item(n1, G(item_id=ITEM_PHOTO, infusion=None), 28, 4) is False
    settle(world, 5000)
    assert [obj(f, 28, 4) for f in (host, g1, late)] == [O_PHOTO] * 3 and picture_at(host, 28, 4) is None
    assert_clean(world)
    print("PASS: date photos: a guest's photo hangs with its picture in every game and for late joiners, the photo placed is the "
          "one taken from the bag, a pick-up gives that photo back once, the host's own photo reaches the guests")


def test_date_photo_survives_a_host_restart():
    world = make_world(205, loss=0.05, jitter=30)
    host, g1, g2 = fakes(world)
    n1 = world.games[1].node
    stand(world, HOME)
    settle(world, 3000)
    photo = add_photo(g1, PICTURE)
    slotted_bag(g1, [photo])
    assert place_item(n1, photo, 10, 4) is False
    settle(world, 8000)
    assert picture_at(host, 10, 4) == (PICTURE, 1, 4242, 0)
    index = host.grids[HOME].node_parent[host.grids[HOME].try_node_index_for_cell(10, 4)].date_photo
    saved = [(e["photo"], e["npc"], e["timestamp"], e["date"]) for e in host.date_photos]
    world.start(0)
    world.games[0].feature = Driver(world.games[0])
    world.start(1)
    world.games[1].feature = Driver(world.games[1])
    stand(world, HOME, slots=[0, 1])
    new_host, joiner = world.games[0].node.fake, world.games[1].node.fake
    for f in (new_host, joiner):
        del f.date_photos[:]
        for p in saved:
            f.date_photos.append(G(photo=p[0], photo_decompressed=None, npc=p[1], timestamp=p[2], date=p[3]))
        f.grids[HOME].write_node(10, 4, O_PHOTO, 0).date_photo = index
    settle(world, 15000)
    assert picture_at(new_host, 10, 4) == picture_at(joiner, 10, 4) == (PICTURE, 1, 4242, 0)
    swing(world.games[1].node, 10, 4)
    settle(world, 5000)
    assert joiner.photos_given == [(ITEM_PHOTO, (PICTURE, 1, 4242, 0))] and obj(new_host, 10, 4) is None
    assert_clean(world)
    print("PASS: date photos: a guest's photo is in the host's save (picture and frame); after a restart a guest picks it up "
          "and gets that photo")


def test_date_photo_hostile_data_refused():
    world = make_world(206)
    host, g1, g2 = fakes(world)
    n1, n2 = world.games[1].node, world.games[2].node
    stand(world, HOME)
    settle(world, 3000)
    count = len(host.date_photos)
    good = {"n": 1, "d": 0, "ts": 4242, "ph": PICTURE}
    def key(pd):
        try:
            return n2.call("__mistrimulti_photo_key", G(pd))
        except Exception:
            return "x"
    place = {"a": "place", "t": "f", "l": HOME, "x": 10, "y": 4, "o": O_PHOTO, "r": 0, "it": ITEM_PHOTO, "inf": ""}

    def attempt(pd_text, request):
        if pd_text is not None:
            assert n2.call("mistrimulti_event_send_blob", "ranch_photo", pd_text, 0)
            settle(world, 3000)
        n2.call("mistrimulti_event_request", "ranch_act", request)
        settle(world, 3000)
        assert obj(host, 10, 4) is None and obj(g1, 10, 4) is None, (pd_text and pd_text[:80], request)
        assert len(host.date_photos) == count, "nothing kept from a refused picture"

    attempt(None, dict(place, pk=key(good)))
    for bad in (dict(good, n=2), dict(good, n=3), dict(good, n=-1), dict(good, n=1.5), dict(good, n="1"),
                dict(good, d=3), dict(good, d=None), dict(good, ts=-5), dict(good, ts=1e13), dict(good, ts=1.5), dict(good, ts="x"),
                dict(good, ph=12), dict(good, ph="img:" + "A" * 200001), dict(good, ph="not a picture"), {"n": 1, "d": 0}):
        attempt(json.dumps(bad), dict(place, pk=key(bad)))
    attempt("{not json", dict(place, pk=key(good)))
    attempt(json.dumps(good), dict(place, pk=key(dict(good, ts=4243))))
    attempt(json.dumps(dict(good, d=2)), dict(place, pk=key(dict(good, d=2))))
    attempt(json.dumps(good), dict(place, o=O_CHAIR, it=ITEM_CHAIR, pk=key(good)))
    attempt(json.dumps(good), dict(place, pk=7))
    n2.call("mistrimulti_event_send_blob", "ranch_photo", json.dumps(dict(good, ph=OTHER_PICTURE)), -1)
    n2.call("mistrimulti_event_emit", "ranch_struct", {"add": [{"k": "f", "l": HOME, "x": 10, "y": 4, "o": O_PHOTO, "r": 0, "inf": "",
                                                                "dk": key(good)}]}, -1)
    settle(world, 3000)
    assert obj(g1, 10, 4) is None and not any(e["photo"] == OTHER_PICTURE for e in g1.date_photos)
    n1.call("__mistrimulti_ranch_apply_placement", n1.call("__mistrimulti_ranch"),
            {"k": "f", "l": HOME, "x": 10, "y": 4, "o": O_PHOTO, "r": 0, "inf": "", "dk": ["x"]})
    assert obj(g1, 10, 4) is None
    photo = add_photo(g2, PICTURE)
    slotted_bag(g2, [photo])
    assert place_item(n2, photo, 10, 4) is False
    settle(world, 8000)
    assert picture_at(host, 10, 4) == (PICTURE, 1, 4242, 0)
    pick = {"a": "pick", "l": HOME, "x": 10, "y": 4, "o": O_PHOTO, "tx": 10, "ty": 4, "rg": 0}
    for dk in (None, "", key(dict(good, ts=1)), 5, "x" * 100):
        req = dict(pick) if dk is None else dict(pick, dk=dk)
        n1.call("mistrimulti_event_request", "ranch_act", req)
        settle(world, 3000)
        assert obj(host, 10, 4) == O_PHOTO and not g1.photos_given and g1.items.get(ITEM_PHOTO, 0) == 0, dk
    assert not host.sprites
    assert_clean(world)
    print("PASS: date photos: missing, malformed, mismatched or unopenable pictures, wrong frames and dates, forged records "
          "and pick-ups naming another picture change nothing")


def test_date_photo_charge_takes_no_other_photo():
    world = make_world(207)
    host, g1, g2 = fakes(world)
    n1 = world.games[1].node
    stand(world, HOME)
    settle(world, 3000)
    other = add_photo(g1, OTHER_PICTURE, npc=0, ts=1000)
    photo = add_photo(g1, PICTURE)
    slots = slotted_bag(g1, [other, photo])
    assert place_item(n1, photo, 10, 4) is False
    slots[1].item, slots[1].count = None, 0
    settle(world, 8000)
    assert slots[0].item is other, "another photo is never taken in its place"
    assert obj(host, 10, 4) is None, "a photo that is gone by the time its picture has been sent is not asked for (it would hang and be elsewhere)"
    assert any("no longer had" in note for note in g1.notes)
    print("PASS: date photos: a photo that left the bag before the answer is not replaced by another photo")


def run_until(world, check, limit=8000):
    for _ in range(limit // 10):
        if check():
            return
        world.run(10)
    raise AssertionError("it never happened")


MINE = (PICTURE, 1, 4242, 0)


def hung_photo(seed, **faults):
    world = make_world(seed, **faults)
    host, g1, g2 = fakes(world)
    stand(world, HOME)
    settle(world, 3000)
    photo = add_photo(g1, PICTURE)
    slots = slotted_bag(g1, [photo])
    assert place_item(world.games[1].node, photo, 10, 4) is False
    settle(world, 6000)
    assert [picture_at(f, 10, 4) for f in (host, g1, g2)] == [MINE] * 3 and slots[0].item is None
    return world


def test_date_photo_refused_placement_keeps_it():
    world = make_world(208)
    host, g1, g2 = fakes(world)
    n1 = world.games[1].node
    stand(world, HOME)
    settle(world, 3000)
    host.grids[HOME].write_node(10, 4, O_CHAIR, 0)
    before = len(host.date_photos)
    photo = add_photo(g1, PICTURE)
    g1.date_photos[photo.date_photo].npc, g1.date_photos[photo.date_photo].timestamp = Int64(1), Int64(4242)
    photo.date_photo = Int64(photo.date_photo)
    slots = slotted_bag(g1, [photo])
    assert place_item(n1, photo, 10, 4) is False
    settle(world, 5000)
    assert slots[0].item is photo and len(host.date_photos) == before and any("in the way" in n for n in g1.notes), g1.notes
    assert place_item(n1, photo, 20, 4) is False
    settle(world, 5000)
    assert [picture_at(f, 20, 4) for f in (host, g1, g2)] == [MINE] * 3 and slots[0].item is None
    lost = G(item_id=ITEM_PHOTO, infusion=None, date_photo=77)
    slots = slotted_bag(g1, [lost])
    g1.notes.clear()
    assert place_item(n1, lost, 24, 4) is False
    settle(world, 3000)
    assert slots[0].item is lost and obj(host, 24, 4) is None and any("picture" in n for n in g1.notes)
    assert_clean(world)
    print("PASS: date photos: a refused photo stays in the bag and can be hung elsewhere; one without a picture is not hung")


def test_date_photo_placement_answer_lost():
    world = make_world(209)
    host, g1, g2 = fakes(world)
    n1 = world.games[1].node
    stand(world, HOME)
    settle(world, 3000)
    other = add_photo(g1, OTHER_PICTURE, npc=0, ts=1000)
    photo = add_photo(g1, PICTURE)
    slots = slotted_bag(g1, [other, photo])
    assert place_item(n1, photo, 10, 4) is False
    run_until(world, lambda: obj(host, 10, 4) == O_PHOTO)
    world.net.blocked.add((0, 1))
    world.net.queue.clear()
    settle(world, 15000)
    assert picture_at(host, 10, 4) == MINE, picture_at(host, 10, 4)
    assert slots[1].item is photo, g1.notes
    world.net.blocked.discard((0, 1))
    settle(world, 10000)
    assert [picture_at(f, 10, 4) for f in (host, g1, g2)] == [MINE] * 3
    assert slots[1].item is None and slots[0].item is other, "paid once, with that photo"
    slotted_bag(g1, [other])
    again = add_photo(g1, "img:again", ts=5)
    slots = slotted_bag(g1, [other, again])
    assert place_item(n1, again, 20, 4) is False
    run_until(world, lambda: obj(host, 20, 4) == O_PHOTO)
    slots[1].item, slots[1].count = None, 0
    settle(world, 5000)
    assert obj(host, 20, 4) == O_PHOTO and slots[0].item is other and any("no longer had" in n for n in g1.notes)
    assert_clean(world)
    print("PASS: date photos: a lost answer to a placement is repeated: hung once, paid once, with that photo")


def test_date_photo_picker_vanishes():
    world = hung_photo(210)
    host, g1, g2 = fakes(world)
    world.net.blocked.add((0, 1))
    swing(world.games[1].node, 10, 4)
    run_until(world, lambda: obj(host, 10, 4) is None)
    settle(world, 1000)
    assert not g1.photos_given
    world.net.blocked.discard((0, 1))
    world.start(1)
    world.games[1].feature = Driver(world.games[1])
    stand(world, HOME, slots=[1])
    g1 = world.games[1].node.fake
    settle(world, 12000)
    assert [picture_at(f, 10, 4) for f in (host, g1, g2)] == [MINE] * 3, "back on the wall for everyone"
    assert not any(f.photos_given for f in (host, g1, g2))
    swing(world.games[1].node, 10, 4)
    settle(world, 4000)
    assert g1.photos_given == [(ITEM_PHOTO, MINE)] and [obj(f, 10, 4) for f in (host, g1, g2)] == [None] * 3
    assert_clean(world)

    world = hung_photo(211)
    host, g1, g2 = fakes(world)
    world.net.blocked.add((0, 1))
    swing(world.games[1].node, 10, 4)
    run_until(world, lambda: obj(host, 10, 4) is None)
    world.net.blocked.add((1, 0))
    run_until(world, lambda: obj(host, 10, 4) == O_PHOTO, 20000)
    world.net.blocked.clear()
    settle(world, 12000)
    assert not g1.photos_given and [picture_at(f, 10, 4) for f in (host, g1, g2)] == [MINE] * 3
    assert_clean(world)

    world = hung_photo(212)
    host, g1, g2 = fakes(world)
    swing(world.games[1].node, 10, 4)
    run_until(world, lambda: obj(host, 10, 4) is None)
    world.net.blocked.add((1, 0))
    run_until(world, lambda: len(g1.photos_given) == 1)
    run_until(world, lambda: obj(host, 10, 4) == O_PHOTO, 20000)
    world.net.blocked.discard((1, 0))
    settle(world, 12000)
    assert g1.photos_given == [(ITEM_PHOTO, MINE)] and [obj(f, 10, 4) for f in (host, g1, g2)] == [None] * 3
    assert_clean(world)

    world = hung_photo(213)
    host, g1, g2 = fakes(world)
    world.net.blocked.add((0, 1))
    swing(world.games[1].node, 10, 4)
    run_until(world, lambda: obj(host, 10, 4) is None)
    host.grids[HOME].write_node(10, 4, O_CHAIR, 0)
    world.net.blocked.add((1, 0))
    settle(world, 15000)
    assert host.photos_given == [(ITEM_PHOTO, MINE)] and obj(host, 10, 4) == O_CHAIR
    world.net.blocked.clear()
    settle(world, 12000)
    assert not g1.photos_given and len(host.photos_given) == 1
    print("PASS: date photos: a guest that vanishes during a pick-up loses no photo: it hangs again (or the host keeps it), "
          "and there is one of it whichever way the connection was cut")


def test_date_photo_picked_up_before_its_picture_arrives():
    for arrives in (True, False):
        world = make_world(215 + arrives)
        host, g1, g2 = fakes(world)
        stand(world, HOME)
        settle(world, 3000)
        photo = add_photo(host, PICTURE)
        host_place(world, ITEM_PHOTO, 10, 4).date_photo = photo.date_photo
        if not arrives:
            world.games[0].node.interp.functions.pop("__mistrimulti_photo_queue_tick")
            world.games[0].node.interp.builtins["__mistrimulti_photo_queue_tick"] = lambda rc: None
        run_until(world, lambda: obj(g1, 10, 4) == O_PHOTO)
        assert picture_at(g1, 10, 4) is None, "the frame comes before its picture"
        swing(world.games[1].node, 10, 4)
        run_until(world, lambda: obj(host, 10, 4) is None)
        settle(world, 6000 if arrives else 70000)
        if arrives:
            assert g1.photos_given == [(ITEM_PHOTO, MINE)] and [obj(f, 10, 4) for f in (host, g1, g2)] == [None] * 3
        else:
            assert not g1.photos_given and picture_at(host, 10, 4) == MINE and [obj(f, 10, 4) for f in (g1, g2)] == [O_PHOTO] * 2
        assert_clean(world)
    print("PASS: date photos: one picked up before its picture arrived is given once it has; if it never comes the photo hangs again")


def test_date_photo_host_saves_during_a_pick_up():
    world = hung_photo(214)
    host, g1, g2 = fakes(world)
    world.net.blocked.add((0, 1))
    swing(world.games[1].node, 10, 4)
    run_until(world, lambda: obj(host, 10, 4) is None)
    world.games[0].node.hook("mistrimulti_ranch_save_guard", G())
    assert picture_at(host, 10, 4) == MINE, "the save has the photo while nobody is known to hold it"
    world.net.blocked.discard((0, 1))
    settle(world, 8000)
    given = len(g1.photos_given)
    assert given + (obj(host, 10, 4) == O_PHOTO) == 1, "one photo, on the wall or in the bag"
    assert (obj(g1, 10, 4) == O_PHOTO) == (obj(g2, 10, 4) == O_PHOTO) == (obj(host, 10, 4) == O_PHOTO)
    if not given:
        swing(world.games[1].node, 10, 4)
        settle(world, 4000)
    world.games[0].node.hook("mistrimulti_ranch_save_guard", G())
    settle(world, 2000)
    assert len(g1.photos_given) == 1 and obj(host, 10, 4) is None
    assert_clean(world)
    print("PASS: date photos: a host save in the middle of a pick-up contains the photo; there is still one of it afterwards")


def test_full_chest_taken_by_the_host_spills_once():
    world = make_world(203)
    host, g1, g2 = fakes(world)
    n0 = world.games[0].node
    stand(world, HOME)
    for f in (host, g1, g2):
        f.grids[HOME].write_node(6, 2, O_CHEST, 0).contents[ITEM_LAMP] = 3
    settle(world, 3000)
    swing(n0, 6, 2)
    settle(world, 4000)
    assert [obj(f, 6, 2) for f in (host, g1, g2)] == [None] * 3
    spilled = [f.spilled.get(ITEM_LAMP, 0) for f in (host, g1, g2)]
    assert spilled == [3, 0, 0], "only the host's game throws the contents out: " + str(spilled)
    assert_clean(world)
    print("PASS: a full chest the host picks up spills its contents once, not once more in every guest's game")


def test_host_restart_takes_back_a_new_full_chest_without_spilling():
    world = make_world(205)
    host, g1, g2 = fakes(world)
    for f in (host, g1, g2):
        f.protos[ITEM_TREAT].update(use=1, object=O_CHEST)
    stand(world, HOME)
    settle(world, 3000)
    host_place(world, ITEM_TREAT, 6, 2)
    settle(world, 4000)
    assert [obj(f, 6, 2) for f in (host, g1, g2)] == [O_CHEST] * 3
    for f in (host, g1, g2):
        f.grids[HOME].node_parent[f.grids[HOME].try_node_index_for_cell(6, 2)].contents[ITEM_LAMP] = 3
    world.start(0)
    world.games[0].feature = Driver(world.games[0])
    stand(world, HOME, slots=[0])
    for f in fakes(world):
        f.protos[ITEM_TREAT].update(use=1, object=O_CHEST)
    settle(world, 15000)
    assert [obj(f, 6, 2) for f in (g1, g2)] == [None] * 2, "the chest the host no longer has is taken back"
    spilled = [f.spilled.get(ITEM_LAMP, 0) for f in (g1, g2)]
    assert spilled == [0, 0], "a guest's copy of the chest threw the host's things out: " + str(spilled)
    assert_clean(world)
    print("PASS: a host restart takes back a chest placed in the old session without spilling its contents in guests' games")


def test_item_gone_before_the_placement_answer():
    world = make_world(206)
    host, g1, g2 = fakes(world)
    n1 = world.games[1].node
    stand(world, HOME)
    settle(world, 3000)
    hold(g1, ITEM_CHAIR, 1)
    assert use_item(n1, ITEM_CHAIR, 10, 10, location=HOME) is False
    g1.items[ITEM_CHAIR] = 0
    settle(world, 8000)
    placed = [obj(f, 10, 10) for f in (host, g1, g2)]
    assert placed == [None] * 3, "a chair that was sold before the answer stayed in the world: " + str(placed)
    assert g1.items.get(ITEM_CHAIR, 0) == 0, "and none is given back for it"
    assert_clean(world)
    print("PASS: an item that left the bag before the host's yes is taken out of the world again, nothing given for it")


def fenced_world(seed):
    world = make_world(seed)
    seen = {}
    for slot, game in world.games.items():
        game.node.fake.node_protos()[O_LAMP]["fence"] = True
        seen[slot] = []
        game.node.interp.builtins["mistrimulti_farm_seen"] = lambda l, x, y, s=slot: seen[s].append((l, x, y))
    stand(world, FARM)
    settle(world, 3000)
    return world, seen


def test_fence_belongs_to_the_farm_sync():
    world, seen = fenced_world(207)
    host, g1, g2 = fakes(world)
    n0, n1 = world.games[0].node, world.games[1].node
    ranch = lambda node: node.rt["ranch"]
    hold(g1, ITEM_LAMP, 1)
    assert use_item(n1, ITEM_LAMP, 10, 10) is False
    settle(world, 5000)
    assert [obj(f, 10, 10, FARM) for f in (host, g1, g2)] == [O_LAMP] * 3 and g1.items.get(ITEM_LAMP, 0) == 0
    assert seen == {0: [], 1: [(FARM, 10, 10)], 2: [(FARM, 10, 10)]}, seen
    assert not list(ranch(n0)["led"]) and not list(ranch(n1)["applied"]), "the ledger holds a fence"
    early = g2.grids[FARM].write_node(14, 10, O_LAMP, 0)
    host_place(world, ITEM_LAMP, 14, 10, location=FARM).infusion = "glow"
    settle(world, 5000)
    assert [obj(f, 14, 10, FARM) for f in (g1, g2)] == [O_LAMP] * 2 and seen[1][-1] == seen[2][-1] == (FARM, 14, 10)
    assert early.infusion == "glow" and not list(ranch(n0)["led"])
    g2.grids[FARM].write_node(18, 10, O_CHAIR, 0)
    host_place(world, ITEM_LAMP, 18, 10, location=FARM)
    settle(world, 3000)
    assert not list(ranch(world.games[2].node)["retry"])
    hold(g1, ITEM_LAMP, 1)
    assert use_item(n1, ITEM_LAMP, 22, 10) is False
    g1.items[ITEM_LAMP] = 0
    settle(world, 8000)
    assert [obj(f, 22, 10, FARM) for f in (host, g1, g2)] == [None] * 3 and g1.items.get(ITEM_LAMP, 0) == 0
    assert seen[1].count((FARM, 22, 10)) == 2 and not list(ranch(n0)["gone"])
    assert_clean(world)
    print("PASS: a fence is placed and paid once through the host, and is the farm sync's from then on")


def test_item_gone_before_a_placement_on_a_table_or_rug():
    world = make_world(208)
    host, g1, g2 = fakes(world)
    n1 = world.games[1].node
    stand(world, HOME)
    for f in (host, g1, g2):
        f.grids[HOME].write_node(12, 12, O_DESK, 0)
        f.grids[HOME].write_node(3, 3, O_CHAIR, 0)
    settle(world, 3000)
    hold(g1, ITEM_VASE, 1)
    assert use_item(n1, ITEM_VASE, 13, 12, location=HOME) is False
    g1.items[ITEM_VASE] = 0
    settle(world, 8000)
    vases = [on_table(f, 12, 12, 1, 0) for f in (host, g1, g2)]
    assert vases == [None] * 3, "a vase that left the bag before the answer stayed on the table: " + str(vases)
    assert [obj(f, 12, 12) for f in (host, g1, g2)] == [O_DESK] * 3, "the table stays"
    assert g1.items.get(ITEM_VASE, 0) == 0 and g1.items.get(ITEM_DESK, 0) == 0
    hold(g1, ITEM_RUG, 1)
    assert use_item(n1, ITEM_RUG, 4, 4, location=HOME) is False
    g1.items[ITEM_RUG] = 0
    settle(world, 8000)
    rugs = [rug(f, 4, 4) for f in (host, g1, g2)]
    assert rugs == [None] * 3, "a rug that left the bag before the answer stayed in the world: " + str(rugs)
    assert [obj(f, 4, 4) for f in (host, g1, g2)] == [O_CHAIR] * 3, "the chair on its corner stays"
    assert g1.items.get(ITEM_RUG, 0) == 0 and g1.items.get(ITEM_CHAIR, 0) == 0
    hold(g1, ITEM_DESK, 1)
    world.net.blocked.add((0, 1))
    assert use_item(n1, ITEM_DESK, 20, 20, location=HOME) is False
    run_until(world, lambda: obj(host, 20, 20) == O_DESK)
    host_place(world, ITEM_VASE, 20, 20)
    g1.items[ITEM_DESK] = 0
    world.net.blocked.discard((0, 1))
    settle(world, 8000)
    assert [on_table(f, 20, 20, 0, 0) for f in (host, g1, g2)] == [O_VASE] * 3, [on_table(f, 20, 20, 0, 0) for f in (host, g1, g2)]
    assert g1.items.get(ITEM_VASE, 0) == 0 and host.items.get(ITEM_VASE, 0) == 0
    assert_clean(world)
    print("PASS: a vase put on a table, or a rug under a chair, whose item left the bag before the host's yes is taken back")


def test_expired_placement_answer_still_charges():
    world = make_world(207)
    host, g1, g2 = fakes(world)
    n1 = world.games[1].node
    stand(world, HOME)
    settle(world, 3000)
    hold(g1, ITEM_CHAIR, 1)
    world.net.blocked.add((0, 1))
    assert use_item(n1, ITEM_CHAIR, 10, 10, location=HOME) is False
    run_until(world, lambda: obj(host, 10, 10) == O_CHAIR)
    rid = n1.call("mistrimulti_ranch_debug")["busy"]
    assert rid != ""
    n1.interp.call("mistrimulti_ranch_reply", 0, None, G(id=rid, kind="ranch_act", mine=True, lost=False, expired=True, **{"from": 1}))
    world.net.blocked.discard((0, 1))
    settle(world, 10000)
    chairs = sum(1 for f in (host,) if obj(f, 10, 10) == O_CHAIR)
    assert [obj(f, 10, 10) for f in (g1, g2)] == [O_CHAIR] * 2
    assert chairs + g1.items[ITEM_CHAIR] == 1, "one chair: %d in the world, %d in the bag" % (chairs, g1.items[ITEM_CHAIR])
    assert_clean(world)
    print("PASS: an expired answer to a placement the host applied still charges the item once")


def test_no_second_placement_of_the_same_item_while_unanswered():
    world = make_world(204)
    host, g1, g2 = fakes(world)
    n1 = world.games[1].node
    stand(world, HOME)
    settle(world, 3000)
    hold(g1, ITEM_CHAIR, 1)
    world.net.blocked.add((1, 0))
    assert use_item(n1, ITEM_CHAIR, 10, 10, location=HOME) is False
    settle(world, 10800)
    g1.notes.clear()
    assert use_item(n1, ITEM_CHAIR, 14, 4, location=HOME) is False
    assert any("Still waiting" in n for n in g1.notes), "a second paid request was sent while the first is unanswered"
    world.net.blocked.discard((1, 0))
    settle(world, 20000)
    chairs = sum(1 for x, y in ((10, 10), (14, 4)) if obj(host, x, y) == O_CHAIR)
    assert chairs + g1.items[ITEM_CHAIR] == 1, "one chair: %d in the world, %d in the bag" % (chairs, g1.items[ITEM_CHAIR])
    print("PASS: a slow host: one item cannot be placed twice while the first placement is unanswered")


def test_single_player_untouched():
    world = make_world(191, guests=1)
    host, g1 = fakes(world)
    stand(world, HOME)
    settle(world, 3000)
    for node in (world.games[0].node, world.games[1].node):
        node.rt["enabled"] = False
        assert node.hook("mistrimulti_ranch_tool_targets", make_list([G(x=1, y=1)]), PICKAXE) is None
    print("PASS: single player: the pickaxe hook does nothing with multiplayer off")


if __name__ == "__main__":
    tests = [value for name, value in sorted(globals().items()) if name.startswith("test_")]
    only = sys.argv[1:]
    for test in tests:
        if not only or test.__name__ in only:
            test()
