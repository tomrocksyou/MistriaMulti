"""A barn is taken down while a friend walks in; an animal changed while a menu holds the updates back"""
import sys

import gml_subset as gml
import test_containers as tc
import test_furniture as tf
from ranch_fake import G, FARM, BARN, LARGE, O_BARN, O_CHEST, O_LAMP, ITEM_LAMP
from test_ranch import PLAN, make_world, fakes, settle, at_building, assert_same_animals, assert_clean

TWO_BARNS = dict(PLAN, buildings=PLAN["buildings"] + [(120, 52, 13, LARGE, 4)])


def test_barn_goes_while_a_friend_walks_in():
    world = make_world(9)
    host, g1, g2 = fakes(world)
    node = host.grids[FARM].write_node(24, 24, O_BARN, 0)
    node.name = "Shed"
    settle(world, 5000)
    at_building(world, None)
    door = next(b for b in g2.buildings if b.top_left_x == 24)
    menus = g1.menus.data                                      # g1 stood in it (say a greenhouse) and chooses a barn for an animal on the farm
    menus.append(G(type=22))
    back = next(b for b in g1.buildings if b.top_left_x == 24)
    back.stable = None
    taxi = world.games[2].node.interp.builtins["TAXI"]
    taxi["itinerary"] = G(dyn_index=door.dyn_index)            # Taxi.gml: the screen fades, then Game.gml:688 takes the grid
    host.erase_by_parent(host.grids[FARM], node)
    settle(world, 2000)
    assert g1.dynamic.get(int(back.dyn_index)) is not None, "FarmBuildingSelectionMenu.return_player: no grid to go back to, the game stops"
    menus[:] = [G(type=24)]                                    # g1 fell asleep first: EodMenu.gml goes from building to building
    settle(world, 2000)
    assert g1.dynamic.get(int(back.dyn_index)) is not None, "EodMenu.display_new_point_of_interest: no grid to show, the game stops"
    menus.clear()
    settle(world, 2000)
    assert not any(b.top_left_x == 24 for b in g1.buildings)
    grid = g2.dynamic.get(int(door.dyn_index))
    assert grid is not None, "the room starts without its grid: the game stops"
    world.games[2].node.interp.builtins["GRID"] = G(dyn_index=door.dyn_index)
    taxi["itinerary"] = None
    settle(world, 3000)
    assert any(b.top_left_x == 24 for b in g2.buildings), "taken down around the player inside it"
    taxi["itinerary"] = G()                                    # and out again: a farm trip has no dyn_index
    at_building(world, None)
    settle(world, 3000)
    assert not any(b.top_left_x == 24 for b in g2.buildings), "the removed barn stays"
    assert_clean(world)
    print("PASS: a barn taken down while a friend walks in, chooses a barn or sleeps stands until it is free")


def test_changes_with_the_menu_open():
    world = make_world(10)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    node = world.games[1].node
    g1.menus.data.append(G(type=22))
    settle(world, 5000)
    a = g1.find_animal(2001)
    before = node.rt["ev"]["next_request"]
    a.name = "Bonnet"
    settle(world, 1500)
    a.has_been_pat = True
    host.find_animal(1001).has_been_pat = True                 # a friend was first, this game does not know it yet
    g1.find_animal(1001).has_been_pat = True
    settle(world, 1500)
    assert host.find_animal(2001).name == "Bonnet" and host.find_animal(2001).has_been_pat is True
    settle(world, 20000)
    used = node.rt["ev"]["next_request"] - before
    assert used <= 6, f"{used} questions for one name and one pat"
    host.find_animal(2001).name = "Captain"                    # a later name from a friend is not undone
    settle(world, 6000)
    assert host.find_animal(2001).name == "Captain"
    g1.menus.data.clear()
    settle(world, 6000)
    assert g1.find_animal(2001).name == "Captain" and g2.find_animal(2001).name == "Captain"
    assert_same_animals(world, "after the menu")
    assert_clean(world)
    print("PASS: a name given while the menu is open is asked for once, and a later one stays")


def test_expecting_animal_stays():
    world = make_world(11, plan=TWO_BARNS)
    host, g1, g2 = fakes(world)
    host.find_animal(1001).is_incubating = True                # paired by the host a moment before the guest's update
    a = g1.find_animal(1001)
    old, to = a.stable, next(b.stable for b in g1.buildings if b.top_left_x == 120)
    old.deregister(a)
    to.register(a)
    settle(world, 6000)
    assert host.find_animal(1001).stable.building.top_left_x == old.building.top_left_x, "an expecting animal was moved"
    assert_same_animals(world, "after the refused move")
    assert_clean(world)
    print("PASS: an animal with a baby on the way stays in its barn")


def shed(f):
    return next((b for b in f.buildings if b.top_left_x == 24), None)


def barn_with_chest(f, bread):
    b = shed(f)
    if b is None:
        b = f.grids[FARM].write_node(24, 24, O_BARN, 0)
        b.name = "Shed"
    chest = f.write_node(f.dynamic[b.dyn_index], 4, 4, O_CHEST, 0)
    if bread:
        chest.inv.slots[0]["add"](tc.make_item("bread"), bread)
    return chest


def in_storage(world):
    """What crafting counts in each game (Recipe.gml: STORAGE_NODES)"""
    return [sum(n.inv.total("bread") for n in game.node.storage) for game in world.games.values()]


def test_chest_of_a_removed_barn():
    for late in (False, True):
        world = tf.chest_world(12, FARM)
        host = fakes(world)[0]
        node = host.grids[FARM].write_node(24, 24, O_BARN, 0)
        node.name = "Shed"
        settle(world, 4000)
        chests = [barn_with_chest(f, 0) for f in fakes(world)]
        settle(world, 2000)
        chests[0].inv.slots[0]["add"](tc.make_item("bread"), 20)
        settle(world, 5000)
        assert in_storage(world) == [20, 20, 20]
        if late:
            world.games[1].frozen = True
            world.net.helpers[1].alive = False
        else:
            world.games[0].node.rt["ct"]["indexed"] = -1000    # the host looks its chests up again just now
        chests[0].inv.slots[0]["remove"](20)                   # obj_farm_plate.gml: it falls on the farm, then the barn goes
        host.erase_by_parent(host.grids[FARM], node)
        if late:
            settle(world, 3000)
            game = world.start(1)
            game.feature = tf.ChestDriver(game)
            barn_with_chest(game.node.fake, 20)                # the world of this morning still has the barn
        settle(world, 8000)
        assert [shed(f) for f in fakes(world)] == [None] * 3
        assert in_storage(world) == [0, 0, 0], ("late" if late else "there", in_storage(world), "a guest crafts with bread the host has")
        assert not any(game.node.given for game in world.games.values()), "bread out of nothing"
        assert_clean(world)
    print("PASS: what lay in a chest of a removed barn is not in a guest's crafting any more")


def test_items_on_the_floor_of_a_removed_barn():
    world = tc.make_world(104, jitter=20, loss=0.05)
    nodes = host, g1, g2 = [world.games[i].node for i in range(3)]
    for node in nodes:
        inside = node.add_building(64, 52, 5 if node.slot == 1 else 0)
        kept = []
        inside["lost_items"] = G(push=kept.append, count=lambda kept=kept: len(kept), get=lambda i, kept=kept: kept[int(i)],
                                 remove=lambda i, kept=kept: kept.pop(int(i)))
    settle(world, 4000)
    g1.grid["dyn_index"] = 5
    world.games[1].feature.room = tc.IN_ROOM
    settle(world, 2000)
    g1.drop("apple", 3, 100, 100)
    settle(world, 4000)
    assert tc.table_units(world, "apple") == 3 and not host.instances
    host.buildings.clear()
    host.dyn_grids.clear()
    host.call("mistrimulti_drops_building_gone", "b64_52", 80, 80)
    settle(world, 3000)
    assert len(host.instances) == len(g2.instances) == 1, "the items are gone with the barn"
    g1.instances.clear()                                       # g1 walks out
    g1.grid["dyn_index"] = None
    world.games[1].feature.room = world.games[2].feature.room
    settle(world, 3000)
    assert len(g1.instances) == 1
    g1.chase(next(iter(g1.instances.values())))
    settle(world, 4000)
    assert g1.player.total("apple") == 3 and not host.instances and not g2.instances
    tc.conserved(world, "apple", 3, "barn gone")
    print("PASS: what lay on the floor of a removed barn lies on the farm, once")


def go(world, slot, b):
    f, builtins = world.games[slot].node.fake, world.games[slot].node.interp.builtins
    builtins["GRID"] = G(dyn_index=None) if b is None else f.dynamic[b.dyn_index]
    builtins["CURRENT_LOCATION_ID"] = f.location = FARM if b is None else BARN


def test_rebuilt_while_a_friend_is_inside():
    world = make_world(31)
    for game in world.games.values():
        game.feature = tf.Driver(game)
    at_building(world, None)
    host, g1, g2 = fakes(world)
    node = host.grids[FARM].write_node(24, 24, O_BARN, 0)
    node.name = "Shed"
    settle(world, 4000)
    go(world, 1, shed(g1))
    settle(world, 1000)
    host.erase_by_parent(host.grids[FARM], node)
    settle(world, 2000)
    assert shed(g1) is not None and shed(g2) is None
    new = host.grids[FARM].write_node(24, 24, O_BARN, 0)
    new.name = "Big"
    settle(world, 2000)
    go(world, 0, new)
    grid = host.dynamic[new.dyn_index]
    tf.hold(host, ITEM_LAMP, 1)
    assert tf.use_item(world.games[0].node, ITEM_LAMP, 4, 4, grid=grid) is None
    host.write_node(grid, 4, 4, O_LAMP, 0)
    settle(world, 4000)
    go(world, 1, None)
    settle(world, 6000)
    for f in (host, g1, g2):
        inside = f.dynamic[shed(f).dyn_index]
        assert shed(f).name == "Big" and inside.node_object_id[inside.try_node_index_for_cell(4, 4)] == O_LAMP, "the lamp went into the old barn and with it"
    assert_clean(world)
    print("PASS: what is placed in a rebuilt barn waits for a friend who still stands in the old one")


def test_chest_opened_in_the_old_copy():
    world = tf.chest_world(12, FARM)
    host, g1, g2 = fakes(world)
    node = host.grids[FARM].write_node(24, 24, O_BARN, 0)
    node.name = "Shed"
    settle(world, 4000)
    chests = [barn_with_chest(f, 0) for f in fakes(world)]
    settle(world, 3000)
    go(world, 1, shed(g1))
    settle(world, 1500)
    host.erase_by_parent(host.grids[FARM], node)
    given = world.games[1].node.given
    for turn, wait in enumerate((100, 3000)):
        settle(world, wait)
        chests[1].inv.slots[2]["add"](tc.make_item("apple"), 3)
        settle(world, 4000)
        assert given == [("apple", 3)] * (turn + 1) and not chests[1].inv.contents(), (wait, given, "apples put into a chest that is gone")
    go(world, 1, None)
    settle(world, 4000)
    assert shed(g1) is None and given == [("apple", 3)] * 2
    assert_clean(world)
    print("PASS: what a friend puts into a chest of the old barn comes back")


def test_grass_replaced_under_a_grazing_animal():
    world = make_world(13)
    settle(world, 3000)
    for game in world.games.values():
        f, b = game.node.fake, game.node.interp.builtins
        for under, after in ((None, 2), (O_CHEST, 0)):          # nothing yet: the game looks for other food itself; a chest or fence: it would stop
            fsm = G(state=2, eating_instance_node=5)
            fsm.update(current_state_id=lambda fsm=fsm: fsm.state, current_state=lambda fsm=fsm: fsm,
                       change_state_instant=lambda s, fsm=fsm: fsm.__setattr__("state", int(s)))
            cow = G(me=f.find_animal(1001), fsm=fsm)
            find = b["instance_find"]
            b["instance_number"] = lambda o: 1 if o == "obj_player_animal" else 0
            b["instance_find"] = lambda o, n, cow=cow, find=find: cow if o == "obj_player_animal" else find(o, n)
            grid = b["GRID"]
            b["GRID"] = G(dyn_index=None, location_id=FARM, node_object_id=gml.GArray([None] * 5 + [under]))
            world.run(200)
            b["GRID"], b["instance_find"], b["instance_number"] = grid, find, lambda o: 0
            assert fsm.state == after, (game.slot, under, "AnimalFsm.gml cleanup_food: unexpected object_category")
    assert_clean(world)
    print("PASS: an animal stops grazing when a friend's fence or chest stands where the grass was")


if __name__ == "__main__":
    failed = 0
    for test in [test_barn_goes_while_a_friend_walks_in, test_changes_with_the_menu_open, test_expecting_animal_stays,
                 test_chest_of_a_removed_barn, test_chest_opened_in_the_old_copy, test_items_on_the_floor_of_a_removed_barn,
                 test_rebuilt_while_a_friend_is_inside,
                 test_grass_replaced_under_a_grazing_animal]:
        try:
            test()
        except Exception as error:
            failed += 1
            print(f"FAIL: {test.__name__}: {type(error).__name__}: {error}")
        sys.stdout.flush()
    print(f"{failed} FAILED" if failed else "ALL PASS")
    sys.exit(1 if failed else 0)
