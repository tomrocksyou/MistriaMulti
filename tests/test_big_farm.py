"""Big farms and old worlds: hundreds of chests, hundreds of placed pieces before a friend joins, and New Year."""
import sys

import ranch_fake
import test_containers as chests
import test_progress as progress
import test_ranch as ranch
from gml_subset import GArray

DAY, YEAR = 86400, 112 * 86400


def test_300_chests():
    at = [(10 + 2 * (i % 40), 10 + 2 * (i // 40)) for i in range(300)]
    world = chests.make_world(3, guests=1, chests={xy: {0: ("apple", 10)} for xy in at}, jitter=20)
    host, guest = (world.games[i].node for i in range(2))
    for _ in range(60):
        world.run(300)
        state = guest.call("mistrimulti_containers_debug")
        if state["chests"] > 300 and state["synced"] == state["chests"]:
            break
    shared = [node.call("mistrimulti_containers_debug") for node in (host, guest)]
    assert [s["chests"] for s in shared] == [301, 301] and shared[1]["synced"] == 301, shared    # and the lost and found
    chests.ui_take(world.games[1], at[-1], 0, 10)
    guest.player.slots[7]["add"](chests.make_item("potion"), 5)
    chests.ui_put(world.games[1], at[-2], 3, "potion", 5)
    world.run(2500)
    assert host.inv(at[-1]).contents() == {}, "the last chest is not shared: its items exist twice"
    assert host.inv(at[-2]).contents()[3] == ("potion", None, 5), "what a guest put into a late chest never reached the host"
    chests.conserved(world, "apple", 3000, "300 chests")
    chests.converged(world, "300 chests")
    chests.clean(world, "300 chests")
    print("PASS: 300 chests: every one is shared, the last one gives its items once and keeps what a guest puts in")


def test_480_pieces_before_a_join():
    small = ranch_fake.Fake.make_grid
    ranch_fake.Fake.make_grid = lambda self, place, w, h: small(self, place, *((64, 50) if (w, h) == (60, 40) else (w, h)))
    try:
        world = ranch.make_world(50, guests=1, jitter=10)
        host, guest = ranch.fakes(world)
        spots = [(x, y) for y in range(6, 48, 2) for x in range(8, 62, 2) if ranch.object_at(host, x, y) is None][:480]
        assert len(spots) == 480
        node, farm = world.games[0].node, host.grids[ranch.FARM]
        for x, y in spots[:420]:        # written straight into the host's list: placing each by hand takes a minute
            farm.write_node(x, y, ranch.O_LAMP, 0)
            piece = ranch.G(k="f", l=ranch.FARM, x=x, y=y, o=ranch.O_LAMP, r=0, inf="")
            node.interp.call("__mistrimulti_ranch_ledger_add", node.rt["ranch"], farm, piece,
                             farm.node_parent[farm.try_node_index_for_cell(x, y)])
        for i, (x, y) in enumerate(spots[420:]):
            ranch.hold(host, ranch.ITEM_LAMP, 1)
            ranch.use_item(node, ranch.ITEM_LAMP, x, y)
            farm.write_node(x, y, ranch.O_LAMP, 0)
            while i % 12 == 11 and node.rt["ranch"]["watch"]:
                world.run(50)
        world.run(3000)
        missing = [s for s in spots[420:] if ranch.object_at(guest, *s) != ranch.O_LAMP]
        assert not missing, ("a guest who is there misses pieces", len(missing))
        world.start(1)      # joins again with the copy of the last save, in which nothing is placed
        world.games[1].feature = ranch.Driver(world.games[1])
        late = world.games[1].node.fake
        world.run(6000)
        missing = [s for s in spots if ranch.object_at(late, *s) != ranch.O_LAMP]
        assert not missing, ("a player who joins later misses pieces", len(missing), missing[:3])
        ranch.assert_clean(world)
    finally:
        ranch_fake.Fake.make_grid = small
    print("PASS: 480 pieces placed since the save: a player who joins later gets every one")


def _calendar(node, day):
    node.engine.calendar["time"] = day * DAY
    node.interp.builtins["get_years"] = lambda seconds: int(seconds) // YEAR
    node.interp.builtins["real"] = float


def _shop_bans(back_on, there_that_night):
    world = progress.make_world(5, guests=1)
    host, guest = progress.nodes(world)
    for node in (host, guest):
        _calendar(node, 100)
    world.run(3000)
    progress.wait_ready(world, guest)
    guest.engine.ari["annual_item_purchase_bans"] = progress.bools(6, (3,))
    guest.engine.ari["items_sold"] = GArray([0, 2, 0, 0, 0, 0])
    world.run(12000)
    saved = progress.stored(host, progress.ALICE)["data"]["sections"]
    assert saved["almanac"]["bans"] == ["dagger"] and saved["daily"]["day"] == str(100 * DAY), saved["daily"]
    if there_that_night:
        for node in (host, guest):      # the game's own new_year()
            _calendar(node, 112)
            node.engine.ari["annual_item_purchase_bans"] = progress.bools(6)
        world.run(12000)
    _calendar(host, back_on)
    engine = progress.ENGINES[1] = progress.Engine()
    engine.calendar["time"] = back_on * DAY
    game = world.start(1)
    game.feature = progress.Driver(game)
    _calendar(game.node, back_on)
    world.run(3000)
    progress.wait_ready(world, game.node)
    world.run(4000)
    progress.no_errors(world)
    assert not [w for w in game.warnings if "year" in w], game.warnings
    assert game.node.engine.ari["items_sold"][1] == 2, "the rest of the almanac stays"
    return [i for i, banned in enumerate(game.node.engine.ari["annual_item_purchase_bans"]) if banned]


def test_away_on_new_year():
    assert _shop_bans(105, False) == [3], "bought this year: still sold out"
    assert _shop_bans(115, True) == [], "there on New Year's night"
    assert _shop_bans(115, False) == [], "last year's purchases still count for a guest who was away on New Year's night"
    print("PASS: once-a-year shop items: sold out until New Year, also for a guest who was away that night")


class ManyBuildings(chests.ContainerNode):

    def builtins(self):
        out = super().builtins()
        for i in range(30):
            grid = self.add_building(10 + 8 * i, 52, i + (40 if self.slot == 1 else 0))
            self.add_chest((1000 + i, 5), {0: ("apple", 10)})
            self.chests[(1000 + i, 5)]["parent_grid"] = grid
        return out


def test_30_buildings():
    world = chests.make_world(4, guests=1, node=ManyBuildings, jitter=20)
    world.run(6000)
    host, last = world.games[0].node, (1029, 5)
    world.games[1].feature.room = "farm:b242_52"
    world.run(500)
    chests.ui_take(world.games[1], last, 0, 10)
    world.run(3000)
    assert host.inv(last).contents() == {}, "a chest in the last building is not shared: its items exist twice"
    chests.conserved(world, "apple", 300, "30 buildings")
    print("PASS: 30 buildings: the chests inside the last one are shared too")


def test_join_after_picking_up_1000_pieces():
    plan = dict(ranch.PLAN, animals=[], buildings=[(4 + 5 * i, 2, 11 + i, ranch.LARGE, 12) for i in range(30)])
    world = ranch.make_world(50, guests=1, plan=plan, jitter=10)
    node = world.games[0].node
    for i in range(1000):
        x, y = 1000 + i % 100, 1000 + i // 100
        node.interp.call("__mistrimulti_ranch_gone_add", node.rt["ranch"],
                         ranch.G(k="f", l=ranch.FARM, x=x, y=y, o=ranch.O_LAMP, bp=-1, tx=x, ty=y))
    world.start(1)
    world.games[1].feature = ranch.Driver(world.games[1])
    ranch.wait_synced(world, 15000)
    ranch.assert_clean(world)
    print("PASS: 30 barns and 1000 pieces picked up: a joiner still gets the farm")


def test_full_collection():
    count = 2733        # as many items as the game has, with names as long as its average
    names = [f"item_{i:04d}_".ljust(18, "x") for i in range(count)]
    found = [i != 7 for i in range(count)]
    sold = [1000 + i if i % 9 else 0 for i in range(count)]

    def real_items(node):
        node.interp.builtins.update({"ItemId": progress.GStruct(LEN=count), "item_id_to_string": lambda i: names[int(i)]})
        _calendar(node, 100)
        for key in ("items_acquired", "annual_item_purchase_bans", "recipe_unlocks", "recipes_created", "morning_recipe_unlocks"):
            node.engine.ari[key] = progress.bools(count)
        node.engine.ari["items_sold"] = GArray([0] * count)
        node.engine.items[:] = [progress.GStruct(recipe=None, max_stack=99) for _ in range(count)]

    world = progress.make_world(31, guests=1)
    for node in progress.nodes(world):
        real_items(node)
    guest = world.games[1].node
    world.run(3000)
    progress.wait_ready(world, guest)
    world.run(5000)
    guest.engine.ari["items_acquired"], guest.engine.ari["items_sold"] = GArray(found), GArray(sold)
    world.run(8000)
    assert guest.rt["progress_locked"].get("almanac") is not True, "a full collection is too big to be saved"
    guest = progress.restart(world, 1)
    real_items(guest)
    world.run(3000)
    progress.wait_ready(world, guest)
    world.run(3000)
    assert [bool(x) for x in guest.engine.ari["items_acquired"]] == found, "found items"
    assert [int(x) for x in guest.engine.ari["items_sold"]] == sold, "sold items"
    progress.no_errors(world)
    short = progress.stored(world.games[0].node, progress.ALICE)["data"]["sections"]["almanac"]
    assert "unfound" in short and names[1] not in short["acquired"], "the short form was not used"
    host = world.games[0].node
    step = progress.GStruct(items=GArray([names[1]]), recipes=GArray(), dates=GArray(), engaged=False, family=False)
    sections = progress.GStruct(almanac=host.data(short), romance=progress.GStruct())
    assert host.call("mistrimulti_progress_step_watched", step, sections, progress.GStruct()) is True, "a sold item counts as found"
    print("PASS: a full collection of 2733 items is saved and comes back exactly")


def main():
    tests = [test_300_chests, test_480_pieces_before_a_join, test_away_on_new_year, test_30_buildings,
             test_join_after_picking_up_1000_pieces, test_full_collection]
    for test in [globals()[name] for name in sys.argv[1:]] or tests:
        test()
    print("ALL PASS")


if __name__ == "__main__":
    main()
