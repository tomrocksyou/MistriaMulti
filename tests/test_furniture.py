"""Furniture and decorations: placing, moving and picking up through the host, rugs, pieces on tables, and the world option
"who may build" (docs/SYNC-FURNITURE.md).

    python3 tests/test_furniture.py [test_name ...]

MistriMultiRanch.gml runs unmodified in tests/gml_subset.py over the simulated helpers and lossy network of tests/event_sim.py,
one host and two guests, each with its own copy of the faked game (tests/ranch_fake.py: grids with rugs and child grids the
way Furniture.gml writes them, pick_node's 2x2 choice and highest-layer-first rule mirrored in `game_pick` below). Only the
engine is faked: what the real game must confirm is listed in the doc.
"""
import sys

import test_ranch as tr
from test_ranch import Driver, assert_clean, fakes, hold, make_world, settle, use_item
from ranch_fake import (G, make_list, FARM, HOME, ITEM_CHAIR, ITEM_LAMP, ITEM_RUG, ITEM_DESK, ITEM_VASE, ITEM_BP, ITEM_FLOOR_A,
                        O_CHAIR, O_LAMP, O_RUG, O_DESK, O_VASE, O_CHEST, O_FIXED)

PICKAXE = G(item=G(prototype=G(tool_type=1, quality=0)), range_pattern=0)


def stand(world, location, slots=None):
    """Players stand in a static room (GRID, CURRENT_LOCATION_ID and the room in their frames)."""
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
    """The object standing on the table at x,y, in its child cell cx,cy (None if no table or nothing there)."""
    grid = fake.grids[location]
    table = grid.node_parent[grid.try_node_index_for_cell(x, y)]
    if table is None or table.get("child_grid") is None:
        return None
    child = table.child_grid
    return child.node_object_id[child.try_node_index_for_cell(cx, cy)]


def swing(node, x, y):
    """A pickaxe swing at x,y as the game runs it: tool.targets, then (if the cell is still there) pick_node on this game."""
    out = node.hook("mistrimulti_ranch_tool_targets", make_list([G(x=x, y=y)]), PICKAXE)
    cells = [(c.x, c.y) for c in out.data] if out is not None else [(x, y)]
    if node.rt["mode"] == "host" or out is None:
        for cx, cy in cells:
            game_pick(node.fake, node.interp.builtins["GRID"], cx, cy)
    return out


def game_pick(fake, grid, x, y):
    """pick_node for furniture (Pick.gml): the 2x2 block at x,y, a rug only when no object stands there, the highest layer of
    what stands on a table first. The items go to this game's own player (the game drops them at the player's feet)."""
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
                    return                                    # the game plays its "too hard" feedback, nothing goes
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
    """The host places by hand: the guard notes it, the game writes it."""
    node = world.games[0].node
    hold(node.fake, item_id, 1)
    assert use_item(node, item_id, x, y, location=location) is None
    placed = node.fake.grids[location].write_node(x, y, node.fake.protos[item_id].object, 0)
    assert placed is not None
    node.fake.items[item_id] -= 1
    return placed


def count(fakes_, item_id, object_id, cells, location=HOME):
    """Every copy of a piece in the world as the host sees it plus every player's bag: the no-duplication invariant."""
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
        # Place: vetoed on the guest, applied by the host, paid once.
        hold(g1, ITEM_CHAIR, 1)
        assert use_item(n1, ITEM_CHAIR, 10, 10, location=HOME) is False
        settle(world, 4000)
        assert [obj(f, 10, 10) for f in (host, g1, g2)] == [O_CHAIR] * 3 and g1.items[ITEM_CHAIR] == 0
        # Pick up: the swing never touches the guest's own copy; the host takes it away and the item comes back once.
        out = swing(n1, 10, 10)
        assert out is not None and out.data == [], "the furniture cell must be taken out of the guest's swing"
        assert obj(g1, 10, 10) == O_CHAIR, "the guest's own copy is untouched until the host answers"
        settle(world, 4000)
        assert [obj(f, 10, 10) for f in (host, g1, g2)] == [None] * 3, [obj(f, 10, 10) for f in (host, g1, g2)]
        assert g1.items[ITEM_CHAIR] == 1 and g2.items.get(ITEM_CHAIR, 0) == 0 and host.items.get(ITEM_CHAIR, 0) == 0
        # Move = pick up + place: put it down somewhere else.
        assert use_item(n1, ITEM_CHAIR, 14, 4, location=HOME) is False
        settle(world, 4000)
        assert [obj(f, 14, 4) for f in (host, g1, g2)] == [O_CHAIR] * 3 and g1.items[ITEM_CHAIR] == 0
        # The host picks a piece up by hand (its own pickaxe): the guests lose it, the host keeps the item.
        assert swing(n0, 14, 4) is None
        settle(world, 3000)
        assert [obj(f, 14, 4) for f in (host, g1, g2)] == [None] * 3 and host.items[ITEM_CHAIR] == 1
        # Something that is not furniture (an empty cell) is left to the game.
        assert swing(n2, 3, 3) is None
        # An infused piece keeps its infusion when a guest picks it up.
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
        # Both guests swing at the same chair in the same moment; on even seeds the host's own pickaxe joins in.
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
    for f in (host, g1, g2):                               # the morning's save: a desk with a vase on it
        f.grids[HOME].write_node(18, 18, O_DESK, 0)
        f.grids[HOME].write_node(19, 19, O_VASE, 0)
    settle(world, 3000)
    # A guest lays a rug, then a chair on it; a desk, then a vase on the desk (the vase goes into the desk's child grid).
    for item, x, y in ((ITEM_RUG, 4, 4), (ITEM_CHAIR, 4, 4), (ITEM_DESK, 12, 12), (ITEM_VASE, 13, 12)):
        hold(g1, item, 1)
        assert use_item(n1, item, x, y, location=HOME) is False
        settle(world, 4000)
    assert [rug(f, 5, 5) for f in (host, g1, g2)] == [O_RUG] * 3
    assert [obj(f, 4, 4) for f in (host, g1, g2)] == [O_CHAIR] * 3
    assert [on_table(f, 12, 12, 1, 0) for f in (host, g1, g2)] == [O_VASE] * 3
    assert all(g1.items[i] == 0 for i in (ITEM_RUG, ITEM_CHAIR, ITEM_DESK, ITEM_VASE))
    # The host lays a rug and puts a vase on the guest's desk by hand: found and announced.
    host_place(world, ITEM_RUG, 20, 4)
    host_place(world, ITEM_VASE, 12, 13)
    settle(world, 4000)
    assert rug(g2, 21, 5) == O_RUG and on_table(g2, 12, 12, 0, 1) == O_VASE
    # The host's ledger keeps rugs and pieces on tables alive (it used to drop them as "removed" after two seconds).
    settle(world, 3000)
    assert rug(g1, 5, 5) == O_RUG and on_table(g1, 12, 12, 1, 0) == O_VASE and on_table(g1, 12, 12, 0, 1) == O_VASE
    # A game that joins later gets all of it.
    world.start(2)
    world.games[2].feature = Driver(world.games[2])
    stand(world, HOME, slots=[2])
    late = world.games[2].node.fake
    settle(world, 9000)
    assert rug(late, 5, 5) == O_RUG and obj(late, 4, 4) == O_CHAIR and rug(late, 21, 5) == O_RUG
    assert on_table(late, 12, 12, 1, 0) == O_VASE and on_table(late, 12, 12, 0, 1) == O_VASE
    n2 = world.games[2].node
    # Picking at the desk takes the top layer first (both vases), then the desk.
    swing(n1, 12, 12)
    settle(world, 4000)
    assert g1.items[ITEM_VASE] == 2 and obj(host, 12, 12) == O_DESK
    assert [on_table(f, 12, 12, 1, 0) for f in (host, g1, late)] == [None] * 3 and on_table(late, 12, 12, 0, 1) is None
    swing(n2, 12, 12)
    settle(world, 4000)
    assert late.items[ITEM_DESK] == 1 and [obj(f, 12, 12) for f in (host, g1, late)] == [None] * 3
    # On a rug with a chair the chair goes first, then the rug.
    swing(n2, 4, 4)
    settle(world, 4000)
    assert late.items[ITEM_CHAIR] == 1 and [obj(f, 4, 4) for f in (host, g1, late)] == [None] * 3
    assert [rug(f, 5, 5) for f in (host, g1, late)] == [O_RUG] * 3
    swing(n1, 4, 4)
    settle(world, 4000)
    assert g1.items[ITEM_RUG] == 1 and [rug(f, 5, 5) for f in (host, g1, late)] == [None] * 3
    # The host picks up its own rug and a vase it put on a new desk: the guests lose them too.
    host_place(world, ITEM_DESK, 24, 12)
    host_place(world, ITEM_VASE, 24, 12)
    settle(world, 4000)
    assert on_table(g1, 24, 12, 0, 0) == O_VASE
    swing(n0, 20, 4)
    swing(n0, 25, 12)
    settle(world, 4000)
    assert [rug(f, 21, 5) for f in (g1, late)] == [None] * 2
    assert [on_table(f, 24, 12, 0, 0) for f in (g1, late)] == [None] * 2 and obj(g1, 24, 12) == O_DESK
    # The host's pickaxe at the save's desk (its corner, away from the vase) takes the vase: the guests lose it too.
    swing(n0, 17, 17)                                     # the 2x2 block from 17,17 hits the desk at 18,18
    settle(world, 4000)
    assert [on_table(f, 18, 18, 1, 1) for f in (host, g1, late)] == [None] * 3 and obj(g1, 18, 18) == O_DESK
    # A new joiner after all of this: removals first, then what is still there.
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


def test_lossy_network_no_duplicates():
    for seed in range(140, 144):
        world = make_world(seed, loss=0.25, dup=0.25, jitter=80)
        host, g1, g2 = fakes(world)
        n1, n2 = world.games[1].node, world.games[2].node
        stand(world, HOME)
        settle(world, 4000)
        cells = [(2 + 3 * k, 20) for k in range(6)]
        for x, y in reversed(cells):            # right to left, all before the host's next check: each must find its own
            host_place(world, ITEM_LAMP, x, y)
        settle(world, 5000)
        before = count([host, g1, g2], ITEM_LAMP, O_LAMP, cells)
        # Both guests sweep the row, repeatedly, while packets are lost and duplicated.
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
        f.grids[HOME].write_node(6, 6, O_CHAIR, 0)              # in the save every game started from
    settle(world, 3000)
    # The pick-up is asked while the host is out of reach; the host restarts from its save before it answers.
    world.net.partition(0, 1)
    swing(n1, 6, 6)
    settle(world, 1000)
    world.start(0)
    world.games[0].feature = Driver(world.games[0])
    stand(world, HOME, slots=[0])
    world.games[0].node.fake.grids[HOME].write_node(6, 6, O_CHAIR, 0)     # the chair was in the save it restarted from
    world.net.partition(0, 1, False)
    settle(world, 15000)
    new_host = world.games[0].node.fake
    assert g1.items.get(ITEM_CHAIR, 0) == 0, "an unanswered pick-up gives nothing"
    assert obj(new_host, 6, 6) == O_CHAIR and obj(g1, 6, 6) == O_CHAIR and obj(g2, 6, 6) == O_CHAIR
    assert world.games[1].node.call("mistrimulti_ranch_debug")["synced"] is True
    # The new session works like the old one.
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
        f.grids[HOME].write_node(16, 16, O_CHAIR, 0)          # in the morning's save
    world.net.partition(0, 2)
    settle(world, 3000)
    # While guest 2 is away: guest 1 picks up a chair from the save and moves a new lamp.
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
    # The host switches the option (SHIFT+F6): stored with the world, sent to the guests in its frames, guests are told.
    n1.call("mistrimulti_build_hotkey")
    assert any("Only the host" in note for note in g1.notes), "a guest cannot change it"
    n0.call("mistrimulti_build_hotkey")
    assert '"build":"host"' in host.files["worlds/w/options.json"].replace(" ", ""), host.files
    assert any("only you" in note for note in host.notes)
    settle(world, 3000)
    assert n1.call("mistrimulti_build_status_text") == "Building: host only"
    assert any("keeps furniture and buildings" in note for note in g1.notes), g1.notes
    # A guest's placement, blueprint, floor and pick-up are refused on the guest with a notice; nothing is taken.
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
    # A guest that skips its own check (an old or modified game) is refused by the host: nothing changes, nothing is given.
    for payload in ({"a": "place", "t": "f", "l": HOME, "x": 4, "y": 4, "o": O_LAMP, "r": 0, "it": ITEM_LAMP, "inf": ""},
                    {"a": "pick", "l": HOME, "x": 10, "y": 10, "o": O_CHAIR, "tx": 10, "ty": 10, "rg": 0},
                    {"a": "place", "t": "fl", "l": HOME, "it": ITEM_FLOOR_A}):
        n2.call("mistrimulti_event_request", "ranch_act", payload)
    settle(world, 4000)
    assert obj(host, 4, 4) is None and obj(g2, 10, 10) == O_CHAIR and g2.items.get(ITEM_CHAIR, 0) == 0
    assert host.decor.floorings["home"].flooring == "default_v1"
    # The host still builds: its placements and pick-ups are shared as before.
    host_place(world, ITEM_LAMP, 16, 4)
    swing(n0, 10, 10)
    settle(world, 4000)
    assert obj(g1, 16, 4) == O_LAMP and obj(g2, 10, 10) is None
    # Back to everyone: the guest's placement goes through again.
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
    # A world hosted before the option existed (options.json without "build") is "everyone"; rubbish is ignored.
    assert n0.call("mistrimulti_world_options_clean", G(hearts="shared"))["build"] == "all"
    assert n0.call("mistrimulti_world_options_clean", G(build="host"))["build"] == "host"
    assert n0.call("mistrimulti_world_options_clean", G(build="everyone!"))["build"] == "all"
    assert n0.call("mistrimulti_world_options_clean", G(build=1))["build"] == "all"
    # A new world takes the choice of the New world popup; a guest cannot set anything.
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
    # A piece the game would not let go is left to the game on the guest (no request at all).
    assert swing(n1, 2, 2) is None
    # A chest with something inside: refused by the host ("Empty it first"), nothing given; an empty one goes.
    g1.notes.clear()
    swing(n1, 6, 2)
    swing(n1, 10, 2)
    settle(world, 4000)
    assert obj(host, 6, 2) == O_CHEST and obj(g1, 6, 2) == O_CHEST and any("Empty it first" in n for n in g1.notes)
    assert obj(host, 10, 2) is None and obj(g2, 10, 2) is None
    # A player in another room cannot pick up here.
    stand(world, FARM, slots=[2])
    settle(world, 2000)
    base = {"a": "pick", "l": HOME, "x": 14, "y": 2, "o": O_CHAIR, "tx": 14, "ty": 2, "rg": 0}
    n2.call("mistrimulti_event_request", "ranch_act", base)
    settle(world, 2000)
    stand(world, HOME, slots=[2])
    settle(world, 2000)
    # Rubbish: wrong object, wrong corner, a rug that is not there, out of range, wrong types, unknown rooms.
    bad = [dict(base, o=O_LAMP), dict(base, tx=15), dict(base, rg=1), dict(base, rg=2), dict(base, x=5000), dict(base, x=-1),
           dict(base, x=2.5), dict(base, o="chair"), dict(base, l=77), dict(base, l="b9_9"), dict(base, l=None), dict(base, tx=None),
           {"a": "pick"}, dict(base, o=[O_CHAIR])]
    for payload in bad:
        n2.call("mistrimulti_event_request", "ranch_act", payload)
    settle(world, 4000)
    assert obj(host, 14, 2) == O_CHAIR and obj(g1, 14, 2) == O_CHAIR and g2.items.get(ITEM_CHAIR, 0) == 0
    # Forged removal records (only the host's are read, and they are checked): no change, no error.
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
    """An inventory of real slots, like Inventory.gml: remove(id, n) takes the FIRST slots with that item id whatever their
    infusion or photo, slot_with_item(item) finds the slot holding exactly that item (LiveItem.partial_eq)."""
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
    """test_ranch.use_item with a given LiveItem (its own infusion and photo)."""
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


def test_date_photo_is_not_lost_by_placing():
    world = make_world(202)
    host, g1, g2 = fakes(world)
    n1 = world.games[1].node
    stand(world, HOME)
    settle(world, 3000)
    photo = G(item_id=ITEM_CHAIR, infusion=None, date_photo=3)
    slots = slotted_bag(g1, [photo])
    g1.notes.clear()
    assert place_item(n1, photo, 10, 10) is False
    settle(world, 4000)
    assert obj(host, 10, 10) is None and slots[0].item is photo and g1.notes, "the photo stays in the bag and the player is told"
    # An empty frame (no photo on the item) is placed as any piece.
    empty = G(item_id=ITEM_CHAIR, infusion=None)
    slotted_bag(g1, [empty])
    assert place_item(n1, empty, 10, 10) is False
    settle(world, 4000)
    assert obj(host, 10, 10) == O_CHAIR
    assert_clean(world)
    print("PASS: a guest cannot lose a date photo by placing it (the host could not keep the picture)")


def test_full_chest_taken_by_the_host_spills_once():
    world = make_world(203)
    host, g1, g2 = fakes(world)
    n0 = world.games[0].node
    stand(world, HOME)
    for f in (host, g1, g2):
        f.grids[HOME].write_node(6, 2, O_CHEST, 0).contents[ITEM_LAMP] = 3      # containers are synced: every copy is full
    settle(world, 3000)
    swing(n0, 6, 2)
    settle(world, 4000)
    assert [obj(f, 6, 2) for f in (host, g1, g2)] == [None] * 3
    spilled = [f.spilled.get(ITEM_LAMP, 0) for f in (host, g1, g2)]
    assert spilled == [3, 0, 0], "only the host's game throws the contents out: " + str(spilled)
    assert_clean(world)
    print("PASS: a full chest the host picks up spills its contents once, not once more in every guest's game")


def test_no_second_placement_of_the_same_item_while_unanswered():
    world = make_world(204)
    host, g1, g2 = fakes(world)
    n1 = world.games[1].node
    stand(world, HOME)
    settle(world, 3000)
    hold(g1, ITEM_CHAIR, 1)
    world.net.blocked.add((1, 0))          # the guest hears the host, the host does not hear the guest
    assert use_item(n1, ITEM_CHAIR, 10, 10, location=HOME) is False
    settle(world, 10800)                            # longer than the wait the guest allows one paid request
    assert use_item(n1, ITEM_CHAIR, 14, 4, location=HOME) is False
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
