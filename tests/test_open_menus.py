"""A menu, text or question is open and a friend takes away what is behind it."""
import sys

import gml_subset as gml
import test_containers as tc
import test_furniture as tf
import test_ranch as tr
import test_seals as se
from ranch_fake import A, G, COW, FARM, HOME, O_CHAIR, O_LAMP, O_TABLE, ITEM_BP

BARN_MENU = 77


def own_enum(node, name, **values):
    b = node.interp.builtins
    b[name] = G(dict(b.get(name) or {}, **values))


# The host is choosing a barn

def open_menu(node, kind):
    menus = node.fake.menus.data
    own_enum(node, "Menu", FarmBuildingSelection=BARN_MENU)
    node.interp.builtins["ANCHOR"]["get_menu"] = lambda t: next((m for m in menus if m["type"] == t), None)
    menus.append(G(type=kind))
    menus.append(G(type=BARN_MENU))


def barn_world(seed):
    """The first barn has one free place; the second is as big and holds one cow."""
    plan = dict(tr.PLAN, buildings=[(72, 52, 11, 1, 3), (100, 52, 12, 1, 3)],
                animals=[(1001, COW, "spotted", 0, "Bessie", 11), (1002, COW, "red", 1, "Ferdinand", 11), (1003, COW, "red", 0, "Daisy", 12)])
    world = tr.make_world(seed, plan=plan)
    tr.settle(world)
    return world


def guest_adopts(world, name):
    menu = G()
    world.games[1].node.hook("mistrimulti_ranch_menu_opened", G(kind=7, menu=menu))
    menu["adopt_animal_to_building"](11 + world.games[1].node.fake.shift, COW, 0, "red", 400, name)


def guest_moves(world, name):
    g1 = world.games[1].node.fake
    cow = g1.find_animal(1003)
    cow.stable.deregister(cow)
    g1.buildings[0].stable.register(cow)


def test_barn():
    for seed, guest_does, own in ((1, guest_adopts, 7), (2, guest_moves, 22)):
        world = barn_world(seed)
        host, g1, g2 = tr.fakes(world)
        open_menu(world.games[0].node, own)
        before = tr.animals(host)
        gold = host.gold, g1.gold
        assert host.buildings[0].stable.availability() == 1
        guest_does(world, "Calf")
        tr.settle(world, 6000)
        assert tr.animals(host) == before, "a guest's animal took the place in the barn the host is choosing"
        assert (host.gold, g1.gold) == gold and g1.notes, (gold, host.gold, g1.gold, g1.notes)
        tr.assert_same_animals(world, "refused")
        host.buildings[0].stable.register(host.new_animal(1600, COW, "red", 0, "Mine"))
        host.menus.data.clear()
        tr.settle(world)
        tr.assert_same_animals(world, "after the host's choice")
        world = barn_world(seed)
        guest_does(world, "Calf")
        tr.settle(world, 6000)
        assert tr.fakes(world)[0].buildings[0].stable.availability() == 0, "without the menu the guest's animal goes in"
        tr.assert_same_animals(world, "accepted")
    print("PASS: the barn the host is choosing keeps its place while a guest adopts or moves an animal into it")


# A seal tablet

def lay_in(game, s, item):
    assert se.press(game, s) is not False
    tablet = game.node.tablets[s]
    game.node.player.remove(item, 1)
    tablet["staging"].add(item, 1)
    menu = G(closed=0)
    menu["close"] = lambda: menu.__setitem__("closed", menu["closed"] + 1)
    return lambda: tablet["complete_donation"](menu), menu, tablet


def finish_tablet(seed, s, first, second):
    """`second` has the tablet open with an item in it while `first` finishes it."""
    world = se.start(seed)
    d = se.SEALS[s]
    last = max(d["recipe"])
    for item, n in d["recipe"].items():
        if item != last:
            world.games[0].node.seals[s].add(item, n)
    world.run(2000)
    before = {i: se.total(world, i) for i in d["recipe"]}
    offer, menu, tablet = lay_in(world.games[second], s, last)
    se.offer(world.games[first], s, {last: d["recipe"][last]})
    se.run_until(world, lambda: se.settled(world), 6000, "the first player finishes")
    for game in world.games.values():
        game.node.quests[d["quest"]]["current_stage"] = d["stage"] + 1
        game.node.story["q"][d["quest"]] = d["stage"] + 1
    world.run(2000)
    done = se.fires(world, s)
    keys = [g.node.ground.count(se.KEY) for g in world.games.values()]
    offer()
    se.run_until(world, lambda: se.settled(world), 6000, "the second player offers")
    world.run(1000)
    assert sum(done.values()) == 1 and se.fires(world, s) == done, (first, second, done, se.fires(world, s))
    assert [g.node.ground.count(se.KEY) for g in world.games.values()] == keys, "a second key"
    assert menu["closed"] == 1 and tablet["staging"].counts() == {}
    assert {i: se.total(world, i) for i in d["recipe"]} == before, "an offered item is lost or doubled"
    assert world.games[second].node.notes, "the player is not told"


def test_tablet():
    for s in (se.WATER, se.PRIESTESS):
        finish_tablet(4, s, first=1, second=0)
        finish_tablet(5, s, first=0, second=1)
        finish_tablet(6, s, first=2, second=1)
    print("PASS: a tablet finished while another player has it open starts nothing twice and gives the item back")


# Furniture that talks

class Gone(G):
    """An instance that was destroyed: the game stops when it is used."""

    def __contains__(self, key):
        raise gml.GmlError("Unable to find instance: " + str(key))

    def __setitem__(self, key, value):
        raise gml.GmlError("Unable to find instance: " + str(key))


def destroy_on_erase(node):
    b = node.interp.builtins
    erase = b["erase_object_node"]

    def erase_object_node(grid, i):
        piece = grid.node_parent[i]
        out = erase(grid, i)
        if piece is not None:
            dict.__setitem__(piece, "renderer", Gone())
        return out
    b["erase_object_node"] = erase_object_node
    b["instance_find"] = lambda o, n: G(cell_select=node.fake.cell, x=40, y=50)


CALLBACKS = """
function bell_rings(node) {
    node.renderer.sprite_index = 7;
    node.renderer.image_index = 0;
}
function text_ends(node) {
    return node.renderer.x + node.renderer.y;
}
"""


def test_talking_furniture():
    seed = 20
    for kind, piece in (("bell", O_LAMP), ("statue", O_LAMP), ("gift", O_CHAIR)):
        for picker, reader in ((0, 1), (1, 0), (2, 1)):
            seed += 1
            world = tr.make_world(seed)
            all_fakes = tr.fakes(world)
            tf.stand(world, HOME)
            for game in world.games.values():
                node = game.node
                node.interp.load(CALLBACKS, "callbacks")
                if kind == "gift":
                    node.fake.node_protos()[O_CHAIR]["restoration"] = G(health=40, stamina=40)
                else:
                    own_enum(node, "ObjectId", **{"BigBell" if kind == "bell" else "CaldarusDragonswornStatue": O_LAMP})
                destroy_on_erase(node)
                node.fake.write_node(node.fake.grids[HOME], 10, 10, piece, 0)
            tr.settle(world)
            game = world.games[reader].node
            mine = tf.chest_at(all_fakes[reader], 10, 10)
            assert game.hook("mistrimulti_ranch_object_interact", mine) is None
            tf.swing(world.games[picker].node, 10, 10)
            tr.settle(world, 4000)
            assert [tf.obj(f, 10, 10) for f in all_fakes] == [None] * 3, (kind, picker, reader)
            game.interp.call("bell_rings" if kind == "bell" else "text_ends", mine)
            tr.assert_clean(world)
    print("PASS: a bell, statue or gift taken away while its text or question is open: the end of it finds something to draw on")


# Materials of a building the host is naming

def test_building_materials():
    box = (5, 5)
    world = tc.make_world(31, chests={box: {0: ("bread", 20)}}, jitter=20)
    tc.settle(world)
    host, g1 = world.games[0].node, world.games[1].node
    popup = [True]
    host.interp.builtins["ANCHOR"]["popup_is_open"] = lambda: popup[0]
    host.rt["site_box"] = host.chests[box]
    tc.ui_take(world.games[1], box, 0, 15)
    tc.settle(world)
    assert tc.inv_total(host.inv(box), "bread") == 20, "the materials are gone while the host types the name: the building is free"
    assert tc.inv_total(g1.inv(box), "bread") == 20 and tc.player_total(world, "bread") == 0
    popup[0] = False
    tc.ui_take(world.games[1], box, 0, 15)
    tc.settle(world)
    assert tc.inv_total(host.inv(box), "bread") == 5 and tc.player_total(world, "bread") == 15
    tc.converged(world, "after the popup")

    world = tf.chest_world(32, FARM)
    host = world.games[0].node
    tr.hold(host.fake, ITEM_BP, 1)
    assert host.fake.write_blueprint(host.fake.grids[FARM], 40, 20, 0, "item") is not None
    site = tf.chest_at(host.fake, 40, 20, FARM)
    host.interp.builtins["stable_crafting_table_node_get_turn_in_box"] = lambda node: site
    host.hook("mistrimulti_ranch_object_interact", G(site, object_id=O_TABLE))
    assert host.rt.get("site_box") is site, "the site the host works on is not known"
    print("PASS: building materials stay in the box while the host names the building")


if __name__ == "__main__":
    failed = 0
    for test in [test_barn, test_tablet, test_talking_furniture, test_building_materials]:
        try:
            test()
        except Exception as error:
            failed += 1
            print(f"FAIL: {test.__name__}: {type(error).__name__}: {error}")
        sys.stdout.flush()
    print(f"{failed} FAILED" if failed else "ALL PASS")
    sys.exit(1 if failed else 0)
