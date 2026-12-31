# Players who leave, crash, are cut off or freeze at the worst moment of the night, and chest moves nobody was told about yet
import sys
import gml_subset as gml
import test_containers as C
import test_event_features as E
from event_sim import World
from test_event_features import BED, DAWN, HOUR, attach_warnings, clock_world, join, nodes, run_until

A, B = (10, 10), (20, 10)


def night_world(seed, guests=1):
    world = clock_world(seed, guests=guests, jitter=20)
    attach_warnings(world)
    for node in nodes(world):
        node.configure(time=20 * HOUR)
    world.run(2500)
    return world


def leave(world, slot):
    world.net.helpers[slot].alive = False
    del world.games[slot]


def come_back(world, slot, day):
    node = join(world, slot, day=day - 1, time=DAWN)
    node.game_warnings = world.games[slot].warnings
    world.run(100)
    return node


def sleep(node):
    if node.state() == "awake" and node.eod is None and not node.ending and not node.paused():
        if node.call("mistrimulti_clock_bed_interact", BED) is True:     # not while nobody else is connected
            node.popup("misc_local/bed").tap("misc_local/sleep")


def morning(world, day, label, limit=30000):
    """everybody who can goes to bed; all wake on that day, nobody is still counted as asleep"""
    end = world.clock.ms + limit
    while not all(n.day + 1 == day and n.eod is None and not n.ending and n.state() == "awake" for n in nodes(world)):
        assert world.clock.ms < end, (label, "the night never ends", [(n.slot, n.day + 1, n.state(), n.lines()) for n in nodes(world)])
        for n in nodes(world):
            if n.day + 1 < day:
                sleep(n)
        world.run(200)
    world.run(1200)
    for n in nodes(world):
        assert n.lines() == [] and n.overlay() == [], (label, n.slot, n.lines(), n.overlay())
        assert n.new_days == sorted(set(n.new_days)), (label, n.slot, "a day twice", n.new_days)
        assert not [w for w in n.game_warnings if "failed" in w], (label, n.slot, n.game_warnings[:3])
        assert n.call("mistrimulti_events_debug")["errors"] == 0, (label, n.slot)
    w = world.games[0].node.rt["clock"]["w"]
    world.run(800)
    assert world.games[0].node.rt["clock"]["w"] > w, (label, "the world's clock stands still")


def test_guest_a_day_ahead():
    world = night_world(51)
    host, guest = nodes(world)
    guest.pass_out()
    world.run(2000)
    assert guest.eod is not None and guest.rt["clock"]["holding"], "the guest waits on the black screen"
    world.net.partition(1, 0)
    run_until(world, lambda: guest.new_days == [2], 60000, "a guest left alone ends its day")
    world.net.partition(1, 0, False)
    world.run(3000)
    assert host.day == 0 and guest.day == 1
    guest.go_to_bed()
    world.run(1000)
    host.go_to_bed()
    end = world.clock.ms + 15000
    while host.new_days != [2]:
        assert world.clock.ms < end, f"the host's night waits for good for a guest a day ahead: {host.lines()}"
        world.run(200)
    guest.get_up() if guest.popup("mistrimulti/sleep_wait_title") else None
    morning(world, 2, "day ahead")
    print("PASS: a guest that ended its day alone while cut off does not hold the host's night")


def test_guest_gone_at_night():
    world = night_world(52)
    host = world.games[0].node
    guest = lambda: world.games[1].node

    guest().go_to_bed()
    world.run(300)
    world.net.partition(1, 0)
    world.run(4000)
    world.net.partition(1, 0, False)
    morning(world, 2, "in bed, cut off 4 s")

    guest().go_to_bed()
    world.run(300)
    leave(world, 1)
    world.run(300)
    come_back(world, 1, 2)
    morning(world, 3, "in bed, crashed, back at once")

    guest().pass_out()
    world.run(1500)
    leave(world, 1)
    world.run(11000)
    assert host.lines() == [], "a player who is gone is still counted"
    come_back(world, 1, 3)
    morning(world, 4, "crashed on the black screen, back later")

    for _ in range(2):
        leave(world, 1)
        world.run(700)
        come_back(world, 1, 4)
        world.run(300)
    morning(world, 5, "crashed twice in a row")

    guest().go_to_bed()
    host.go_to_bed()
    run_until(world, lambda: guest().mist, 10000, "sleep scene")
    world.net.partition(1, 0)
    world.run(4000)
    world.net.partition(1, 0, False)
    morning(world, 6, "cut off in the sleep scene")

    guest().go_to_bed()
    host.go_to_bed()
    run_until(world, lambda: guest().eod is not None, 10000, "end of day")
    leave(world, 1)
    run_until(world, lambda: host.new_days[-1] == 7 and host.eod is None, 15000, "the host goes on alone")
    come_back(world, 1, 7)
    morning(world, 7, "crashed on the end-of-day screen")
    print("PASS: a guest cut off, crashed or crashed twice in bed, in the sleep scene, on the black or the end-of-day screen: every night ends once")


def test_frozen_games():
    world = night_world(53)
    host, guest = nodes(world)
    guest.go_to_bed()
    world.run(500)
    world.games[0].frozen = True
    world.run(6000)
    world.games[0].frozen = False
    morning(world, 2, "host frozen")
    host.go_to_bed()
    guest.go_to_bed()
    run_until(world, lambda: guest.eod is not None, 10000, "end of day")
    world.games[1].frozen = True
    world.run(6000)
    world.games[1].frozen = False
    morning(world, 3, "guest frozen")
    print("PASS: a game that stands still for some seconds with somebody in bed or on the end-of-day screen: the night ends once")


def test_chest_moves_before_the_day_ends():
    world = C.make_world(54, guests=1, chests={A: {0: ("apple", 20), 1: ("bread", 9)}, B: {0: ("potion", 6)}}, latency=25, jitter=5)
    C.settle(world, 3000)
    g = world.games[1]
    g.node.player.add(C.make_item("apple"), 10)
    world.net.partition(1, 0)
    C.ui_take(g, A, 1, 1)                     # its answer is missing when the day ends
    world.run(500)
    C.ui_put(g, A, 4, "apple", 4)
    C.ui_take(g, B, 0, 2)
    world.run(500)
    g.node.ari_struct["end_of_day_status"] = 0
    world.run(2500)
    world.net.partition(1, 0, False)
    world.run(3000)
    g.node.ari_struct["end_of_day_sequence"] = True
    world.run(1000)
    g.node.ari_struct["end_of_day_sequence"], g.node.ari_struct["end_of_day_status"] = False, None
    C.settle(world, 5000)
    for name, n in (("apple", 30), ("bread", 9), ("potion", 6)):
        C.conserved(world, name, n, "moved before the day ended")
    C.converged(world, "moved before the day ended")
    C.clean(world, "moved before the day ended")
    print("PASS: what a guest put in or took from chests while an answer was missing is neither lost nor doubled when its day ends")


def ready_like_the_game(world, slot, late=400):
    """The frame says active, and names a place, only while this player is ready: not without the host, nor just after it is back."""
    game = world.games[slot]
    feature, back = game.feature, [0]
    plain, tick = feature.frame, feature.tick

    def frame():
        f = dict(plain())
        if not int(game.node.rt["mask"]) & 1:
            back[0] = world.clock.ms + late
        f["active"] = world.clock.ms >= back[0]
        return f if f["active"] else {k: v for k, v in f.items() if k not in ("room", "x", "y")}
    feature.frame = frame
    feature.tick = lambda now: tick(now) if int(game.node.rt["mask"]) & 1 and world.clock.ms >= back[0] else None


# What a guest does in the first seconds of an outage reaches the host before the guest counts as active again
OUTAGES = ((100, 13000), (100, 45000), (3000, 8000))    # ms from the cut to the act, ms from the act to the end


def outage(world, before, length, act):
    ready_like_the_game(world, 1)
    world.run(1000)
    world.net.partition(0, 1)
    world.run(before)
    act()
    world.run(length)
    world.net.partition(0, 1, False)
    world.run(12000)


def test_chest_items_used_in_an_outage():
    for before, length in OUTAGES:
        world = C.make_world(71, guests=2, chests={A: {0: ("potion", 5)}})
        world.run(4000)
        guest = world.games[1]

        def act():
            C.ui_take(guest, A, 0, 2)
            world.run(200)          # asked, and used while the answer is missing
            guest.node.player.slots[0]["remove"](2)
        outage(world, before, length, act)
        assert C.host_chest_total(world, "potion") == 3 and C.player_total(world, "potion") == 0, \
            (before, length, "two potions were used, in the chest", C.host_chest_total(world, "potion"))
        C.converged(world, "used in an outage")
        C.clean(world, "used in an outage")
    print("PASS: what a guest takes from a chest and uses during an outage is not back in the chest afterwards")


def test_hearts_given_in_an_outage():
    for before, length in OUTAGES:
        world = World(35, {i: E.FeatureNode for i in range(3)}, jitter=20)
        for game in world.games.values():
            game.feature = E.HeartsDriver(game, {"v": 1, "hearts": "shared"})
        world.run(6000)
        outage(world, before, length, lambda: E.gain(world.games[1].node, 1, 25))
        got = [E.hearts(g.node)[1] for g in world.games.values()]
        assert got == [25] * 3, (before, length, got)
    print("PASS: shared hearts: a gift given in an outage counts, once")


def test_ground_worked_in_an_outage():
    dry = {"x": 12, "y": 12, "g": E.SOIL, "w": False}
    for before, length in OUTAGES[::2]:
        for how in ("can", "rain", "laid", "too far") if before == 100 and length == 13000 else ("can",):
            world = World(24, {i: E.RainNode for i in range(2)}, jitter=20)
            for game in world.games.values():
                game.feature = E.RainDriver(game)
                game.node.interp.builtins["MainExteriorTileIndexes"] = gml.GStruct(DirtNormal=1, DirtVariantOne=2, DirtVariantTwo=3, DirtVariantThree=4,
                    GrassNormal=5, FlowerVariantOne=6, FlowerVariantTwo=7, GrassVariantOne=8, GrassVariantTwo=9)
                game.node.grid.write_ground(12, 12, E.SOIL)
            world.run(5000)
            guest = world.games[1]
            if how == "too far":
                guest.feature.x = -5000

            def act():
                if how == "laid":
                    guest.node.grid.struct["node_terrain_variant"][20 * E.SIZE + 20] = 3
                    assert guest.node.call("mistrimulti_event_request", "terrain_look", {"x": 20, "y": 20, "g": E.DIRT, "v": 3}) is not None
                elif how == "rain":
                    E.cast_summon_rain(guest.node)
                    world.run(100)
                else:
                    guest.node.grid.water(guest.node.grid.struct, 12, 12, True)
                    assert E.request(guest.node, {"tiles": [dict(dry, w=True)], "before": dry}) is not None
            outage(world, before, length, act)
            for g in world.games.values():
                if how == "laid":
                    assert g.node.grid.struct["node_terrain_variant"][20 * E.SIZE + 20] == 3, (before, length, "laid ground is gone", g.slot)
                else:
                    assert g.node.grid.tile(12, 12) == (E.SOIL, how != "too far"), (before, length, how, g.slot, g.node.grid.tile(12, 12))
    print("PASS: tiles a guest waters, rain it casts and ground it lays in an outage stay; from too far away they do not")


if __name__ == "__main__":
    test_guest_a_day_ahead()
    test_guest_gone_at_night()
    test_frozen_games()
    test_chest_moves_before_the_day_ends()
    test_chest_items_used_in_an_outage()
    test_hearts_given_in_an_outage()
    test_ground_worked_in_an_outage()
    print("all bad moments tests passed")
