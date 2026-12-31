import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gml_subset as gml
import test_containers as tc
import test_story as ts

BARN = "b64_52"


def pile(node, name, n, x=150, y=90):
    return gml.GStruct(x=x, y=y, items=node.interp.builtins["ListFromArray"]([tc.make_item(name) for _ in range(n)]))


def add_barn(node):
    grid, kept = node.add_building(64, 52, 0), []
    grid["lost_items"] = gml.GStruct(push=kept.append, count=lambda: len(kept), get=lambda i: kept[int(i)], remove=lambda i: kept.pop(int(i)))
    return kept


def walk(world, slot, barn):
    world.games[slot].node.grid["dyn_index"] = 0 if barn else None
    world.games[slot].feature.room = tc.IN_ROOM if barn else tc.ROOM


def join(world, slot, floor, barn=None, wait=3000):
    """The game's own order: loading starts, the world is there, the first room is built, the mod's first tick once the room has settled."""
    game = world.start(slot)
    game.feature = tc.Driver(game)
    node = game.node
    kept = add_barn(node)
    node.interp.call("mistrimulti_drops_game_loaded", gml.GStruct(save_path="C:/saves/world"))
    node.lost.extend(pile(node, *p) for p in floor)
    kept.extend(pile(node, *p) for p in barn or [])
    node.enter_room()
    tick = game.feature.tick
    game.feature.tick = lambda now: node.interp.call("mistrimulti_drops_frame")
    world.run(wait)
    game.feature.tick = tick
    return node


def start(seed):
    world = tc.make_world(seed, jitter=20)
    for game in world.games.values():
        add_barn(game.node)
    tc.settle(world)
    return world


def test_floor_of_the_first_room():
    for host_there, wait in ((True, 3000), (True, 0), (False, 3000)):
        world = start(1)
        host = world.games[0].node
        if host_there:
            host.drop("bread", 4, 150, 90)
            tc.settle(world)
        else:
            host.leave_room()
            host.lost.append(pile(host, "bread", 4))
        guest = join(world, 1, [("bread", 4)], wait=wait)
        tc.settle(world, 6000)
        host.grid["dyn_index"] = None
        tc.settle(world, 6000)
        assert tc.table_units(world, "bread") == 4, (host_there, tc.table_units(world, "bread"))
        assert tc.units_of(guest, "bread") == 4, (host_there, tc.units_of(guest, "bread"))
        guest.chase(next(iter(guest.instances.values())))
        tc.settle(world)
        assert guest.player.total("bread") == 4 and tc.table_units(world, "bread") == 0
        tc.conserved(world, "bread", 4, "first room")
        tc.clean(world, "first room")
    print("PASS: items on the floor of the room a guest starts in are there once")


def test_own_items_in_another_room():
    world = start(2)
    host, guest = world.games[0].node, world.games[1].node
    host.drop("bread", 4, 150, 90)
    walk(world, 1, True)
    tc.settle(world, 2000)
    guest.drop("apple", 3, 100, 100)
    tc.settle(world)
    assert sorted(e["loc"] for e in host.rt["dr"]["table"].values() if isinstance(e["loc"], str)) == [BARN]
    guest = join(world, 1, [("bread", 4)], barn=[("apple", 3, 100, 100)])
    tc.settle(world, 6000)
    left = tc.table_units(world, "bread"), tc.table_units(world, "apple")
    assert left == (4, 3), left
    assert (tc.units_of(guest, "bread"), tc.units_of(guest, "apple")) == (4, 0)
    guest.instances.clear()
    walk(world, 1, True)
    tc.settle(world)
    assert tc.units_of(guest, "apple") == 3, tc.units_of(guest, "apple")
    guest.chase(next(i for i in guest.instances.values() if i["items"]["get"](0)["name"] == "apple"))
    tc.settle(world)
    assert guest.player.total("apple") == 3
    tc.conserved(world, "apple", 3, "other room")
    tc.conserved(world, "bread", 4, "other room")
    tc.clean(world, "other room")
    print("PASS: what a guest left in another room is still there after joining again")


def test_story_step_during_the_join():
    world = ts.make_world(3, jitter=20)
    ts.wait_ready(world)
    host = world.games[0].node
    send, held = host.interp.functions["mistrimulti_event_send_blob"], []

    def slow(kind, *rest):
        if kind != "story_snapshot":
            return send(kind, *rest)
        held.append((kind, *rest))
        return True
    host.interp.functions["mistrimulti_event_send_blob"] = slow
    game = ts.restart(world, 2)
    tick = game.feature.tick
    game.feature.tick = lambda now: None        # the room is still being built
    for _ in range(200):
        if held:
            break
        world.run(50)
    assert held, "no story was sent to the joining guest"
    host.fake.quest_start("chapter_001")
    world.run(2000)
    host.interp.functions["mistrimulti_event_send_blob"] = send
    for args in held:
        send(*args)
    world.run(1000)
    game.feature.tick = tick
    world.run(8000)
    stages = [ts.stage_of(n, "chapter_001") for n in ts.nodes(world)]
    assert stages[0] is not None and stages == [stages[0]] * 3, stages
    ts.assert_converged(world, "join")
    print("PASS: a story step finished while a guest joins reaches that guest")


def test_item_thrown_during_a_hiccup():
    world = start(4)
    game = world.games[1]
    guest, other = game.node, world.games[2].node
    frame = game.feature.frame
    world.net.partition(0, 1)
    guest.drop("potion", 2, 100, 100)
    world.run(3000)
    game.feature.frame = lambda: dict(frame(), active=False)
    world.run(500)
    world.net.partition(0, 1, False)
    world.run(1500)
    assert tc.table_units(world, "potion") == 0, "the host answered before the guest was back"
    game.feature.frame = frame
    tc.settle(world, 10000)
    assert tc.table_units(world, "potion") == 2, tc.table_units(world, "potion")
    assert tc.units_of(other, "potion") == 2 and tc.units_of(guest, "potion") == 2
    tc.conserved(world, "potion", 2, "hiccup")
    print("PASS: an item thrown during a hiccup is shared once the connection is back")


if __name__ == "__main__":
    test_floor_of_the_first_room()
    test_own_items_in_another_room()
    test_story_step_during_the_join()
    test_item_thrown_during_a_hiccup()
    print("ALL PASS")
