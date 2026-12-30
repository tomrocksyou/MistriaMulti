import sys

from event_sim import World
import test_ranch as tr
from ranch_fake import G, FARM, O_CHAIR, O_LAMP, ITEM_LAMP, make_list
import test_wallet as tw
import test_containers as tc
import test_farm_sync as tf
import test_story as ts
import test_dungeon as td


def join(world, slot):
    world.net.partition(0, slot, False)


# Ranch

PICK = 1


def ranch_world(seed, guests):
    impls = {i: (lambda s, e, c, l: tr.RanchNode(s, e, c, l, tr.PLAN)) for i in range(guests + 1)}
    world = World(seed, impls, loss=0.05, jitter=30)
    for game in world.games.values():
        game.feature = tr.Driver(game)
        f = game.node.fake
        for x, y, o in ((40, 10, O_CHAIR), (44, 10, O_LAMP), (48, 10, O_CHAIR)):
            f.grids[FARM].write_node(x, y, o, 0)
        game.node.interp.builtins["ToolType"] = G(Axe=0, PickAxe=PICK, Shovel=2)
    return world


def host_pick(world, x, y):
    node = world.games[0].node
    fake = node.fake
    grid = fake.grids[FARM]
    node.interp.builtins["GRID"] = grid
    ctx = G(item=G(prototype=G(tool_type=PICK)))
    assert node.hook("mistrimulti_ranch_tool_targets", make_list([G(x=x + 1, y=y)]), ctx) is None
    node.interp.builtins["GRID"] = G(dyn_index=None)
    fake.erase(grid, grid.try_node_index_for_cell(x, y))


def test_ranch_furniture_and_animals():
    world = ranch_world(301, guests=2)
    world.net.partition(0, 1)
    world.net.partition(0, 2)
    world.run(3000)
    host = world.games[0].node.fake
    tr.hold(host, ITEM_LAMP, 1)
    assert tr.use_item(world.games[0].node, ITEM_LAMP, 30, 30) is None
    host.grids[FARM].write_node(30, 30, O_LAMP, 0)
    host_pick(world, 40, 10)
    host_pick(world, 48, 10)
    world.run(1000)
    tr.hold(host, tr.ITEM_CHAIR, 1)
    assert tr.use_item(world.games[0].node, tr.ITEM_CHAIR, 48, 10, rot=1) is None
    host.grids[FARM].write_node(48, 10, O_CHAIR, 1)
    host.find_animal(1001).heart_points = 250
    host.find_animal(1001).name = "Moo"
    host.find_animal(2001).has_eaten = True
    world.run(4000)
    join(world, 1)
    world.run(12000)
    g1 = world.games[1].node.fake
    assert tr.object_at(g1, 30, 30) == O_LAMP, "a placement since the save"
    assert tr.object_at(g1, 40, 10) is None, "a chair from the save the host picked up"
    assert tr.object_at(g1, 48, 10) == O_CHAIR, "picked up and put back on the same tile"
    grid = g1.grids[FARM]
    assert grid.node_parent[grid.try_node_index_for_cell(48, 10)].cardinal_index == 1, "put back turned another way"
    assert tr.object_at(g1, 44, 10) == O_LAMP
    assert g1.find_animal(1001).name == "Moo" and g1.find_animal(1001).heart_points == 250 and g1.find_animal(2001).has_eaten
    host_pick(world, 44, 10)
    world.run(4000)
    assert tr.object_at(g1, 44, 10) is None, "a live pickup of a save-era object"
    join(world, 2)
    world.run(12000)
    g2 = world.games[2].node.fake
    assert [tr.object_at(g2, x, 10) for x in (40, 44, 48)] == [None, None, O_CHAIR] and tr.object_at(g2, 30, 30) == O_LAMP
    tr.assert_same_animals(world, "late joiners")
    tr.assert_clean(world)
    print("PASS: ranch: a joiner sees furniture placed and picked up since the save (also save-era pieces), and the animals")


def test_ranch_ledger_removal_reaches_a_later_save():
    world = ranch_world(302, guests=1)
    world.net.partition(0, 1)
    world.run(3000)
    host = world.games[0].node.fake
    tr.hold(host, ITEM_LAMP, 1)
    tr.use_item(world.games[0].node, ITEM_LAMP, 20, 30)
    host.grids[FARM].write_node(20, 30, O_LAMP, 0)
    world.run(2000)
    world.games[1].node.fake.grids[FARM].write_node(20, 30, O_LAMP, 0)
    host.erase(host.grids[FARM], host.grids[FARM].try_node_index_for_cell(20, 30))
    world.run(4000)
    join(world, 1)
    world.run(12000)
    assert tr.object_at(world.games[1].node.fake, 20, 30) is None
    tr.assert_clean(world)
    print("PASS: ranch: a placement of this session removed after the save is removed on the joiner too")


# Mines

def test_mines_run_survives_a_full_queue_at_join():
    world = World(303, {i: td.DungeonNode for i in range(2)})
    for game in world.games.values():
        game.feature = td.Driver(game)
    world.net.partition(0, 1)
    world.run(3000)
    host = world.games[0].node
    d = td.dg(host)
    assert d["run"] != 0 and not d["dirty"]
    while host.call("mistrimulti_event_emit", "zz", {}, -1):
        pass
    host.call("mistrimulti_dg_peer", 1, True, "s")
    assert d["dirty"], "the run was not marked to be sent again"
    print("PASS: mines: a run that could not be sent to a joiner is sent again")


def test_mines_run_on_join():
    world = World(304, {i: td.DungeonNode for i in range(2)})
    for game in world.games.values():
        game.feature = td.Driver(game)
    world.net.partition(0, 1)
    world.run(3000)
    join(world, 1)
    world.run(5000)
    assert td.dg(world.games[1].node)["run"] == td.dg(world.games[0].node)["run"] != 0
    print("PASS: mines: a joiner gets the host's run")


# Gold, chests and shipping bins, items on the

def test_gold():
    world = tw.make_world(305, guests=1, jitter=20)
    world.saved_gold = tw.START
    world.net.partition(0, 1)
    world.run(3000)
    tw.earn(world.games[0], 321)
    world.run(2000)
    join(world, 1)
    tw.settle(world, 6000)
    assert tw.golds(world) == [tw.START + 321] * 2, tw.golds(world)
    print("PASS: gold: a joiner shows the pool the host earned since the save")


def test_chests_and_bins():
    world = tc.make_world(306, guests=1, chests={tc.A: {0: ("apple", 10)}})
    host = world.games[0].node
    world.net.partition(0, 1)
    world.run(3000)
    xy = next(iter(host.chests))
    host.inv(xy).slots[0]["remove"](4)
    host.inv(xy).slots[3]["add"](tc.make_item("bread"), 2)
    world.run(2000)
    join(world, 1)
    tc.settle(world, 8000)
    tc.converged(world, "midday chest")
    print("PASS: chests: a joiner's replicas hold what the host took and put since the save")


def test_items_on_the_ground():
    world = tc.make_world(307, guests=2)
    world.net.partition(0, 2)
    world.run(3000)
    host = world.games[0].node
    host.drop("apple", 3, 100, 100, thrown=False)
    world.run(4000)
    assert tc.table_units(world, "apple") == 3 and len(world.games[2].node.instances) == 0
    join(world, 2)
    tc.settle(world, 8000)
    assert len(world.games[2].node.instances) == 1, "the joiner does not see the item"
    print("PASS: items on the ground: an item dropped before a guest joined appears for it")


# Farm

def test_farm():
    world = tf.setup_world(308, guests=1)
    world.net.partition(0, 1)
    world.run(3000)
    e = world.games[0].node.engine
    assert e.interact(e.at(0, 2, 6)) is True
    e.remove(0, 8, 16)
    e.remove(0, 16, 2)
    e.remove(1, 4, 4)
    e.put(0, "turnip", 8, 8, stage=0)
    world.run(3000)
    join(world, 1)
    world.run(15000)
    tf.assert_same(world, "midday farm")
    print("PASS: farm: harvests, plantings and removed trees, rocks and forage reach a joiner")


# Story and world facts

def test_story():
    world = ts.make_world(309, guests=1)
    world.net.partition(0, 1)
    ts.wait_ready(world, skip=1)
    host = world.games[0].node
    host.fake.hand_in("arrival")
    ts.play(world, 0, "fire_seal", 1)
    ts.settle(world, 4000)
    join(world, 1)
    ts.settle(world, 12000)
    ts.assert_converged(world, "midday story")
    print("PASS: story: quest steps, world scenes and facts of the morning reach a joiner")


if __name__ == "__main__":
    tests = [value for name, value in sorted(globals().items()) if name.startswith("test_")]
    only = sys.argv[1:]
    for test in tests:
        if not only or test.__name__ in only:
            test()
