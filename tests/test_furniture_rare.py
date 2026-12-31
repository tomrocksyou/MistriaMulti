"""Furniture in rarer hands: bombs and Fire Breath, house stairs from either floor, a chest taken during a hiccup, a spot somebody stands on."""
import sys

import test_furniture as tf
import test_ranch as tr
from ranch_fake import *
from test_furniture import HOME, ITEM_TREAT, O_CHEST, chest_at, chest_world, game_pick, host_place, make_item, obj, stand, swing
from test_ranch import fakes, hold, settle, use_item

UP, ST_A, ST_B = 2, 16, 17


def tarball(node, x, y, fire):
    # obj_damage_tarball step: combat.tarball_grid filter first, then can_pick_node + pick_node
    ball = G(can_pick_grid_objects=True, can_chop_grid_objects=True, can_destroy_grid_objects=True, flags=1 if fire else 0,
             bbox_left=x*8, bbox_right=x*8, bbox_top=y*8, bbox_bottom=y*8, x=x*8, y=y*8, dimensions=G(x=8, y=8), collision_mode=0)
    if "mistrimulti_ranch_tarball" in node.interp.functions: node.hook("mistrimulti_ranch_tarball", ball, None)
    if not ball.can_pick_grid_objects: return
    f = node.fake; grid = node.interp.builtins["GRID"]
    ni = grid.try_node_index_for_cell(x, y)
    if not f.can_pick_node(grid, ni, 5): return
    n = grid.node_parent[ni]
    if n is not None and n.object_id == O_CHEST:
        if fire: return                                  # Pick.gml:498
        for i, (name, inf, cnt) in list(n.inv.contents().items()):   # GridUtils.gml:287-320, drops the contents
            f.dropped.append((name, cnt))
    game_pick(f, grid, x, y)


def model(node):
    f = node.fake
    node.interp.builtins["TarballCollision"] = G(BuiltIn=0, RectInRect=1, Circle=2)
    node.interp.builtins["ObjectId"] = G(dict(node.interp.builtins["ObjectId"], LEN=18))
    protos = f.node_protos()
    for o, loc, other in ((ST_A, HOME, ST_B), (ST_B, UP, ST_A)):
        protos.append(G(object_id=o, category=0, placeable_locations=A([loc]), house_stairs=G(paired_object=other), size=G(x=2, y=2), factory=None,
                        rug=False, sub_grid=False, can_be_child=False, destructable=True, interaction_chest=None, animal_toy=None, is_date_photo=False))
    for o in (O_CHAIR, O_CHEST, O_LAMP): protos[o].placeable_locations = A([FARM, HOME, UP])
    node.interp.builtins["NODE_PROTOTYPES"] = A(protos)
    f.grids[UP] = f.make_grid(UP, 30, 30)
    f.lost, f.seg = [], False
    node.interp.builtins['__mistrimulti_dr_instances'] = lambda: A([])
    lost = f.lost
    f.grids[UP].lost_items = G(count=lambda: len(lost), remove=lambda i: lost.pop(int(i)))
    f.grids[HOME].lost_items = G(count=lambda: 0, remove=lambda i: None)
    node.interp.builtins['get_house_corresponding_room'] = lambda l: {HOME: UP, UP: HOME}.get(l)
    write0, erase0 = f.write_node, f.erase
    other = lambda grid: f.grids[UP] if grid is f.grids[HOME] else f.grids[HOME]
    def poof(grid, x0, y0, x1, y1):
        for x in range(x0, x1):
            for y in range(y0, y1):
                n = grid.node_parent[grid.try_node_index_for_cell(x, y)]
                if n is None: continue
                if n.get("inv"):                                         # erase_object_node_data: contents to grid.lost_items
                    for name, inf, c in n.inv.contents().values(): f.lost.append((name, c))
                f.lost.append(("object", n.object_id))
                f.erase(grid, grid.try_node_index_for_cell(x, y))
    def write(grid, x, y, o, r, stack=0):
        p = protos[o]
        if p.house_stairs is not None and grid.location_id not in p.placeable_locations:
            o = p.house_stairs.paired_object; p = protos[o]
        n = write0(grid, x, y, o, r, stack)
        if n is not None and p.house_stairs is not None and not f.seg:
            poof(other(grid), x, y, x + 2, y + 2)
            f.seg = True; ok = f.write_node(other(grid), x, y, p.house_stairs.paired_object, r); f.seg = False
            assert ok is not None
        return n
    def erase(grid, i):
        n = grid.node_parent[i]; res = erase0(grid, i)
        if n is not None and n.prototype.house_stairs is not None and not f.seg:
            f.seg = True; f.erase(other(grid), other(grid).try_node_index_for_cell(n.top_left_x, n.top_left_y)); f.seg = False
        return res
    f.write_node, f.erase = write, erase
    node.interp.builtins["erase_object_node"] = lambda g, i: f.erase(g, i)
    f.protos[ITEM_TREAT].update(use=1, object=ST_A)


def model_spill(w):
    """GridUtils.gml:287-321: erasing a storage node throws its contents on the ground, in whichever game erases it."""
    for g in w.games.values():
        node = g.node; f = node.fake; f.ground = []
        inner = f.erase
        def erase(grid, i, f=f, inner=inner):
            n = grid.node_parent[i]
            if n is not None and n.get("inv"):
                for name, inf, c in n.inv.contents().values(): f.ground.append((name, c))
            return inner(grid, i)
        f.erase = erase
        node.interp.builtins["erase_object_node"] = erase


def test_blasts():
    for seed, fire in ((1, True), (2, False)):
        world = chest_world(seed)
        everyone = host, g1, g2 = fakes(world)
        for game in world.games.values():
            b = game.node.interp.builtins
            b["LocationId"] = G(dict(b["LocationId"], Dungeon=99))
            b["TarballCollision"] = G(BuiltIn=0, RectInRect=1, Circle=2)
        for f in everyone:
            f.dropped = []
            f.write_node(f.grids[HOME], 4, 4, O_CHAIR, 0)
            f.write_node(f.grids[HOME], 20, 4, O_LAMP, 0)
            f.write_node(f.grids[HOME], 10, 10, O_CHEST, 0)
        settle(world, 2000)
        chest_at(host, 10, 10).inv.slots[0]["add"](make_item("bread"), 50)
        settle(world, 3000)
        tarball(world.games[1].node, 4, 4, fire)
        tarball(world.games[1].node, 10, 10, fire)
        settle(world, 10000)
        assert [obj(f, 4, 4) for f in everyone] == [O_CHAIR] * 3 and g1.items.get(ITEM_CHAIR, 0) == 0 and not g1.dropped, "a guest's blast copies furniture"
        assert chest_at(host, 10, 10).inv.total("bread") == 50
        tarball(world.games[0].node, 20, 4, fire)
        settle(world, 10000)
        assert [obj(f, 20, 4) for f in everyone] == [None] * 3, "furniture the host blasted stays for guests"
    print("PASS: bombs and Fire Breath neither copy furniture and chests nor leave ghosts")


def stairs_world(seed):
    world = chest_world(seed)
    for game in world.games.values():
        model(game.node)
    return world


def put(world, slot, x, y, loc):
    node = world.games[slot].node
    hold(node.fake, ITEM_TREAT, 1)
    use_item(node, ITEM_TREAT, x, y, location=loc)
    if slot == 0:
        assert node.fake.grids[loc].write_node(x, y, ST_A, 0) is not None
    settle(world, 5000)


def test_stairs_over_furniture_upstairs():
    world = stairs_world(1)
    everyone = host, g1, g2 = fakes(world)
    for f in everyone:
        f.write_node(f.grids[UP], 10, 10, O_CHAIR, 0)
        f.write_node(f.grids[UP], 20, 10, O_CHEST, 0)
    settle(world, 2000)
    chest_at(host, 20, 10, UP).inv.slots[0]["add"](make_item("bread"), 50)
    settle(world, 3000)
    put(world, 0, 10, 10, HOME)
    put(world, 1, 20, 10, HOME)
    lying = [thing for f in everyone for thing in f.lost]
    assert sorted(map(str, lying)) == sorted(map(str, [("object", O_CHAIR), ("bread", 50), ("object", O_CHEST)])), [f.lost for f in everyone]
    print("PASS: furniture under new house stairs is put aside once, not once per player")


def test_stairs_placed_from_upstairs():
    world = stairs_world(2)
    everyone = fakes(world)
    stand(world, UP)
    settle(world, 2000)
    put(world, 0, 6, 6, UP)
    assert [(obj(f, 6, 6), obj(f, 6, 6, UP)) for f in everyone] == [(ST_A, ST_B)] * 3
    put(world, 1, 14, 6, UP)
    assert [(obj(f, 14, 6), obj(f, 14, 6, UP)) for f in everyone] == [(ST_A, ST_B)] * 3
    swing(world.games[0].node, 14, 6)
    settle(world, 5000)
    assert [(obj(f, 14, 6), obj(f, 14, 6, UP)) for f in everyone] == [(None, None)] * 3
    print("PASS: stairs placed and taken from the upper floor are the same for everyone")


def test_chest_taken_during_a_hiccup():
    for outage in (1500, 3000, 6000, 12000):
        world = chest_world(4)
        model_spill(world)
        everyone = host, g1, g2 = fakes(world)
        for f in everyone:
            f.write_node(f.grids[HOME], 10, 10, O_CHEST, 0)
        settle(world, 3000)
        node, chest = world.games[1].node, chest_at(g1, 10, 10)
        menu = tf.open_chest(node, chest)
        node.interp.call("mistrimulti_containers_interact", chest)
        settle(world, 1500)
        world.net.partition(0, 1)
        put_in = 0
        for i in range(4):
            if menu.close_requested or chest_at(g1, 10, 10) is not chest:
                break
            chest.inv.slots[i]["add"](make_item("bread"), 10)
            put_in += 10
            settle(world, 200)
            if i == 1:
                swing(world.games[0].node, 10, 10)
        settle(world, max(0, outage - 800))
        world.net.partition(0, 1, False)
        settle(world, 15000)
        left = chest_at(host, 10, 10)
        have = sum(n for f in everyone for _, n in f.ground) + sum(n for g in world.games.values() for _, n in g.node.given) + (left.inv.total("bread") if left else 0)
        assert have == put_in, (outage, put_in, have)
    print("PASS: what a guest put in a chest the host picked up meanwhile comes back")


def test_a_spot_somebody_stands_on():
    world = tr.make_world(3)
    everyone = host, g1, g2 = fakes(world)
    stand(world, HOME)
    settle(world, 2000)
    busy, write = [True], g1.write_node
    g1.write_node = lambda grid, x, y, o, r, stack=0: None if busy[0] and (x, y) == (10, 10) else write(grid, x, y, o, r, stack)
    host_place(world, ITEM_CHAIR, 10, 10)
    settle(world, 45000)
    assert obj(g1, 10, 10) is None
    busy[0] = False
    settle(world, 5000)
    assert [obj(f, 10, 10) for f in everyone] == [O_CHAIR] * 3
    print("PASS: a piece placed where a guest stands appears once they step away, however long that takes")


def test_loaded_machine_picked_up():
    # a machine has a factory and an inventory but no interaction_chest
    world = chest_world(4)
    everyone = host, g1, g2 = fakes(world)
    for game in world.games.values():
        f = game.node.fake
        node = f.write_node(f.grids[HOME], 10, 10, O_APIARY, 0)
        node.prototype.factory.update(inventory_size=4, legal_tags=A([]), illegal_tags=A([]))
        node.inv = tf.Inv(4)
        for s in node.inv.slots: s["drain"] = lambda s=s: s["remove"](s["count"])
        node.inventory = node.inv.struct
        game.node.storage.append(node)
    model_spill(world)
    settle(world, 2000)
    for i in range(4): chest_at(host, 10, 10).inv.slots[i]["add"](make_item("apple"), 1)
    settle(world, 5000)
    assert [chest_at(f, 10, 10).inv.total("apple") for f in everyone] == [4, 4, 4]
    swing(world.games[0].node, 10, 10)
    settle(world, 5000)
    assert [obj(f, 10, 10) for f in everyone] == [None] * 3
    assert [sum(c for _, c in f.ground) for f in everyone] == [4, 0, 0], "a machine's contents fall out in every game"
    print("PASS: what is in a machine falls out once when the host picks it up")


def test_stairs_over_a_chest_with_a_guest_upstairs():
    world = stairs_world(1)
    everyone = host, g1, g2 = fakes(world)
    for f in everyone: f.write_node(f.grids[UP], 20, 10, O_CHEST, 0)
    settle(world, 2000)
    chest_at(host, 20, 10, UP).inv.slots[0]["add"](make_item("bread"), 50)
    settle(world, 3000)
    stand(world, UP, slots=[1])
    settle(world, 2000)
    assert chest_at(g1, 20, 10, UP).inv.total("bread") == 50
    for game in world.games.values():
        # GridUtils.gml:289-318: in the room the player is in, the contents fall on the ground, not into lost_items
        f, b, inner = game.node.fake, game.node.interp.builtins, game.node.fake.erase
        f.ground = []
        def erase(grid, i, f=f, b=b, inner=inner):
            n = grid.node_parent[i]
            if grid is f.grids[UP] and n is not None and n.get("inv") and b["CURRENT_LOCATION_ID"] == UP:
                for name, inf, c in n.inv.contents().values():
                    f.lost.remove((name, c))
                    f.ground.append(G(what=(name, c)))
            return inner(grid, i)
        def destroy(it, f=f, gone=b.get("instance_destroy")):
            if any(it is k for k in f.ground): f.ground[:] = [k for k in f.ground if k is not it]
            elif gone: gone(it)
        f.erase = erase
        b["erase_object_node"] = lambda g, i, f=f: f.erase(g, i)
        game.node.interp.functions.pop("__mistrimulti_dr_instances", None)
        b["__mistrimulti_dr_instances"] = lambda f=f: A(list(f.ground))
        b["instance_destroy"] = destroy
    put(world, 0, 20, 10, HOME)
    assert ("bread", 50) in host.lost and not host.ground
    assert not any(f.lost or f.ground for f in (g1, g2)), "the chest's contents exist again in a guest's game"
    print("PASS: stairs placed over a full chest leave nothing extra with a guest who stands upstairs")


def test_retry_list_does_not_grow():
    world = tr.make_world(3)
    everyone = host, g1, g2 = fakes(world)
    stand(world, HOME)
    settle(world, 2000)
    busy, write = {(4, 4), (10, 10), (16, 16)}, g1.write_node
    g1.write_node = lambda grid, x, y, o, r, stack=0: None if (x, y) in busy else write(grid, x, y, o, r, stack)
    for x, y in sorted(busy):
        host_place(world, ITEM_CHAIR, x, y)
        settle(world, 1500)
    rc = world.games[1].node.rt["ranch"]
    for i in range(4):
        tf.guest_resync(world)
        settle(world, 1500)
        assert len(rc["retry"]) == 3, "every resync adds the waiting pieces again"
    busy.clear()
    settle(world, 6000)
    assert [obj(f, x, y) for x, y in ((4, 4), (10, 10), (16, 16)) for f in everyone] == [O_CHAIR] * 9
    print("PASS: pieces waiting for a free spot are remembered once, however often the world is sent again")


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_") and (len(sys.argv) < 2 or name in sys.argv[1:]):
            test()
