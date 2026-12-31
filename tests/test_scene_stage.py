import test_farm_sync as farm
import test_furniture as furniture
import test_guestsave as guestsave
from gml_subset import GStruct


def scene_on(world, slot):
    on = [False]
    for game in world.games.values():
        game.node.interp.builtins["MIST"] = GStruct(is_running=lambda s=game.slot: s == slot and on[0], previously_held_animal=None)
    return on


def test_cleared_stage_stays_clear():       # nuke_tut in the_unusual_tree_pt_1, Std.gml:1483
    world = farm.setup_world(1, guests=1)
    host, alice = world.games[0].node, world.games[1].node
    on = scene_on(world, 1)
    world.run(6000)
    farm.assert_same(world, "before the scene")
    on[0] = True
    alice.engine.remove(0, 12, 14)
    alice.engine.remove(0, 8, 16)
    world.run(2000)
    host.rt["farm"]["next_digest"] = 0
    alice.rt["farm"]["tick"] += 1200
    host.engine.put(0, "fence", 14, 10, cardinal_index=0)
    world.run(4000)
    there = [alice.engine.at(0, x, y) for x, y in ((12, 14), (8, 16), (14, 10))]
    assert there == [None] * 3, "nothing comes back or is added while the scene runs"
    on[0] = False
    world.run(4000)
    farm.assert_same(world, "after the scene")
    farm.assert_clean(world)
    print("PASS: what a scene cleared on a guest's farm stays away until the scene is over, then both games agree")


def test_furniture_waits_for_the_scene():
    world = furniture.make_world(110)
    fakes = furniture.fakes(world)
    on = scene_on(world, 1)
    furniture.stand(world, furniture.HOME)
    furniture.settle(world, 3000)
    on[0] = True
    furniture.hold(fakes[2], furniture.ITEM_CHAIR, 1)
    furniture.use_item(world.games[2].node, furniture.ITEM_CHAIR, 10, 10, location=furniture.HOME)
    furniture.settle(world, 4000)
    assert [furniture.obj(f, 10, 10) for f in fakes] == [furniture.O_CHAIR, None, furniture.O_CHAIR]
    on[0] = False
    furniture.settle(world, 4000)
    assert [furniture.obj(f, 10, 10) for f in fakes] == [furniture.O_CHAIR] * 3
    furniture.assert_clean(world)
    print("PASS: a friend's furniture is put down in a player's scene room after the scene")


def test_full_room_during_a_scene():
    t = furniture
    world = t.make_world(110)
    rooms = t.fakes(world)
    on = scene_on(world, 1)
    t.stand(world, t.HOME)
    t.settle(world, 3000)
    dims = rooms[0].grids[t.HOME].dims
    free = [(x, y) for y in range(0, int(dims.y), 2) for x in range(0, int(dims.x), 2) if t.obj(rooms[0], x, y) is None][:71]
    last = free.pop()
    assert len(free) == 70
    for x, y in free:
        t.hold(rooms[2], t.ITEM_CHAIR, 1)
        t.use_item(world.games[2].node, t.ITEM_CHAIR, x, y, location=t.HOME)
        t.settle(world, 250)
    t.settle(world, 3000)
    on[0] = True
    world.games[1].node.hook("mistrimulti_ranch_new_day", GStruct())
    t.settle(world, 4000)
    t.hold(rooms[2], t.ITEM_CHAIR, 1)
    t.use_item(world.games[2].node, t.ITEM_CHAIR, *last, location=t.HOME)
    t.settle(world, 3000)
    on[0] = False
    t.settle(world, 15000)
    assert [t.obj(r, *last) == t.O_CHAIR for r in rooms] == [True] * len(rooms)
    print("PASS: furniture put down in a full room during a scene is there for everyone after it")


def test_many_pieces_after_the_scene():
    world = furniture.make_world(111)
    fakes = furniture.fakes(world)
    on = scene_on(world, 1)
    furniture.stand(world, furniture.HOME)
    furniture.settle(world, 3000)
    lamps = [(2 * (k % 14), 14 + 2 * (k // 14)) for k in range(80)]
    on[0] = True
    furniture.host_place(world, furniture.ITEM_DESK, 12, 10)
    furniture.host_place(world, furniture.ITEM_VASE, 13, 10)
    for x, y in lamps:
        furniture.host_place(world, furniture.ITEM_LAMP, x, y)
        furniture.settle(world, 50)
    furniture.settle(world, 3000)
    on[0] = False
    furniture.host_place(world, furniture.ITEM_VASE, 12, 11)  # comes before the waiting table is put down
    furniture.settle(world, 6000)
    for f in fakes:
        assert furniture.obj(f, 12, 10) == furniture.O_DESK, (f.slot if hasattr(f, "slot") else "", "no table")
        assert [furniture.on_table(f, 12, 10, *c) for c in ((1, 0), (0, 1))] == [furniture.O_VASE] * 2, "not on the table"
        assert all(furniture.obj(f, x, y) == furniture.O_LAMP for x, y in lamps), "pieces left out"
    furniture.assert_clean(world)
    print("PASS: many pieces put down during a scene all come after it, a table before what stands on it")


def test_light_of_a_scene_cut_off():
    world, host, alice, _ = guestsave.host_gone_fixture(7)
    alice.engine.mist_running = True
    b = alice.interp.builtins
    b.update(POST_PROCESS_TIME_OVERRIDE=81000, INTERIOR_WINDOW_TIME_OVERRIDE=79200, DISPLAY=GStruct(post_post_processing=1))
    b["PostPostProcessing"] = GStruct(None_=0)
    b["PostPostProcessing"]["None"] = 0
    guestsave.crash_game(world, 0)
    guestsave.run_until(world, lambda: alice.popups, 60000, "the message")
    guestsave.tap_return(world, alice)
    assert b["POST_PROCESS_TIME_OVERRIDE"] is None and b["INTERIOR_WINDOW_TIME_OVERRIDE"] is None
    assert b["DISPLAY"]["post_post_processing"] == 0
    print("PASS: the light of a scene cut off by a lost host does not stay in the next game")


if __name__ == "__main__":
    test_cleared_stage_stays_clear()
    test_furniture_waits_for_the_scene()
    test_many_pieces_after_the_scene()
    test_full_room_during_a_scene()
    test_light_of_a_scene_cut_off()
