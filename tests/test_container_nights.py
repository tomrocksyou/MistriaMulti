import pathlib
import random
import re
import sys

import test_containers as tc
import test_wallet as tw
from test_containers import (craft, lost_units, make_item, make_world, new_item_total, player_total, private_units, settle,
                             table_units, ui_put, ui_take)

A, B, C = (10, 10), (20, 10), (30, 10)


def nights(*games):
    return [g.node.ari_struct for g in games]


def night(world, *games):
    for ari in nights(*games):
        ari["end_of_day_status"] = 1
    world.run(3000)
    for ari in nights(*games):
        ari["end_of_day_sequence"] = True
    world.run(2000)
    for ari in nights(*games):
        ari["end_of_day_status"] = None
        ari["end_of_day_sequence"] = False


def test_last_moves_before_bed():
    for kind, cut in (("put", 0), ("take", 0), ("put", 2500), ("take", 2500)):
        world = make_world(300, guests=1, chests={A: {0: ("apple", 10), 1: ("bread", 5)}}, jitter=40, latency=40)
        host, g1 = world.games[0], world.games[1]
        settle(world, 4000)
        g1.node.player.slots[0]["add"](make_item("potion"), 4)
        g1.node.player.slots[1]["add"](make_item("coin"), 7)
        world.net.partition(0, 1, cut > 0)
        ui_put(g1, A, 2, "potion", 4) if kind == "put" else ui_take(g1, A, 0, 10)
        world.run(100)
        ui_put(g1, A, 3, "coin", 7) if kind == "put" else ui_take(g1, A, 1, 5)
        world.run(20)
        g1.node.ari_struct["end_of_day_status"] = 1
        world.run(cut)
        world.net.partition(0, 1, False)
        night(world, g1)
        settle(world, 6000)
        want = {"apple": 10, "bread": 5, "potion": 4, "coin": 7} if kind == "put" else {"apple": 0, "bread": 0, "potion": 0, "coin": 0}
        got = {n: host.node.inv(A).total(n) for n in want}
        assert got == want, (kind, cut, got)
        assert [new_item_total(world, n) for n in want] == [10, 5, 4, 7], (kind, cut, "lost or copied")
        tc.converged(world, "last moves before bed")
        tc.clean(world, "last moves before bed")
    print("PASS: two chest moves right before the day ends reach the host, also when the link comes back in bed")


def test_bin_moves_before_the_night():
    for kind, first, heal in (("put", "host", "morning"), ("take", "guest", "night"), ("put", "guest", "bed")):
        world = tw.start_world(77, guests=1, jitter=30)
        host, g1 = world.games[0], world.games[1]
        source = g1.node.player if kind == "put" else host.node.inv(A)
        source.slots[0]["add"](make_item("apple"), 4)
        source.slots[1]["add"](make_item("bread"), 3)
        settle(world, 3000)
        world.net.partition(0, 1)
        for slot, name, n in ((0, "apple", 4), (1, "bread", 3)):
            ui_put(g1, A, slot, name, n) if kind == "put" else ui_take(g1, A, slot, n)
            world.run(100)
        tw.open_eod(world, g1)
        if heal == "bed":
            world.net.partition(0, 1, False)
            world.run(1500)
        if first == "host":
            tw.open_eod(world, host)
            tw.end_of_day(host)
            world.run(600)
        tw.end_of_day(g1)
        world.run(1500)
        if heal == "night":
            world.net.partition(0, 1, False)
            world.run(2000)
        tw.wake(g1)
        world.run(500)
        world.net.partition(0, 1, False)
        settle(world, 6000)
        if first == "guest":
            tw.open_eod(world, host)
            tw.end_of_day(host)
            world.run(600)
        tw.wake(host)
        settle(world, 4000)
        sold = tw.shipped(host)
        total = {n: sold.get(n, 0) + host.node.inv(A).total(n) + g1.node.player.total(n) for n in ("apple", "bread")}
        assert total == {"apple": 4, "bread": 3}, (kind, first, heal, sold, total)
        assert tw.pool(world) == tw.START + sum(round(tw.VALUE[n] * c * 1.5) for n, c in sold.items()), (kind, first, heal)
        tw.converged(world, "bin before the night")
    print("PASS: bin moves the host had not answered before the night are sold or kept, never both, never lost")


def test_refused_bin_move_in_the_morning():
    for morning in ("apple", "bread"):
        world = tw.start_world(6, guests=1, jitter=0)
        host, g1 = world.games[0], world.games[1]
        g1.node.player.slots[0]["add"](make_item("apple"), 10)
        if morning != "apple":
            g1.node.player.slots[1]["add"](make_item(morning), 5)
        world.net.block(0, 1)
        host.node.inv(A).slots[0]["add"](make_item("coin"), 1)
        ui_put(g1, A, 0, "apple", 3)
        world.run(1000)
        world.net.partition(0, 1)
        world.run(35000)
        tw.end_of_day(g1)
        world.run(1000)
        tw.wake(g1)
        world.run(1000)
        ui_put(g1, A, 0, morning, 2)
        world.run(1000)
        world.net.partition(0, 1, False)
        settle(world, 30000)
        want = {"apple": 10, "coin": 1}
        if morning != "apple":
            want[morning] = 5
        got = {n: host.node.inv(A).total(n) + g1.node.player.total(n) for n in want}
        assert got == want, (morning, got, want)
    print("PASS: last night's late refusal leaves what the guest puts in the bin in the morning")


def test_second_move_in_the_same_bin_slot():
    for second, heal, refuse in (("take", "night", False), ("put", "morning", False), ("take", "morning", True)):
        world = tw.start_world(77, guests=1, jitter=30)
        host, g1 = world.games[0], world.games[1]
        g1.node.player.slots[0]["add"](make_item("apple"), 9)
        settle(world, 2000)
        world.net.partition(0, 1)
        if refuse:
            host.node.inv(A).slots[0]["add"](make_item("coin"), 1)
        ui_put(g1, A, 0, "apple", 4)
        world.run(200)
        ui_take(g1, A, 0, 3) if second == "take" else ui_put(g1, A, 0, "apple", 2)
        world.run(300)
        tw.open_eod(world, g1)
        tw.end_of_day(g1)
        world.run(1000)
        world.net.partition(0, 1, heal != "night")
        world.run(1000)
        tw.wake(g1)
        world.run(800)
        world.net.partition(0, 1, False)
        settle(world, 6000)
        got = host.node.inv(A).total("apple") + g1.node.player.total("apple")
        assert got == 9, (second, heal, refuse, got)
        assert len(g1.node.rt["ct"]["owed"]) == 0, (second, heal, refuse, "debt")
        tw.converged(world, "second move in a bin slot")
    print("PASS: a second move in a bin slot whose first is unanswered at night: nothing lost or copied")


def test_the_rest_of_the_bin_after_a_night_without_the_host():
    for host_first in (False, True):
        world = tw.start_world(77, guests=1, jitter=30)
        host, g1 = world.games[0], world.games[1]
        host.node.inv(A).slots[1]["add"](make_item("bread"), 5)
        g1.node.player.slots[0]["add"](make_item("apple"), 9)
        settle(world, 2000)
        world.net.partition(0, 1)
        ui_put(g1, A, 0, "apple", 4)
        world.run(200)
        tw.open_eod(world, g1)
        if host_first:
            tw.end_of_day(host)
        tw.end_of_day(g1)
        world.run(700)
        tw.wake(g1)
        world.run(300)
        world.net.partition(0, 1, False)
        settle(world, 6000)
        bread = host.node.inv(A).total("bread") + tw.shipped(host).get("bread", 0)
        assert bread == 5 and g1.node.player.total("bread") == 0, (host_first, "the farm's bread is gone", bread)
        assert len(g1.node.rt["ct"]["owed"]) == 0, (host_first, "debt")
        tw.converged(world, "the rest of the bin")
    print("PASS: a guest's night without the host does not take what others put in the bin")


def test_crafting_from_many_chests():
    for n in (9, 20):
        keys = [(10 + 4 * i, 10) for i in range(n)]
        world = make_world(400, guests=1, chests={k: {0: ("apple", 5)} for k in keys}, jitter=20)
        g1 = world.games[1]
        settle(world, 5000)
        assert all(g1.node.inv(k).total("apple") == 5 for k in keys), "the chests did not arrive"
        craft(g1, [(k, 0, 5) for k in keys], ("sword", 1))
        world.run(300)
        g1.node.menus.pop(2, None)
        settle(world, 5000)
        assert new_item_total(world, "apple") == 0 and new_item_total(world, "sword") == 1, (n, new_item_total(world, "apple"))
        assert len(g1.node.rt["ct"]["owed"]) == 0
        tc.converged(world, "crafting from many chests")
        tc.clean(world, "crafting from many chests")
    print("PASS: crafting from 9 and 20 chests at once uses the ingredients up")


def test_random_day_with_a_faint():
    rng = random.Random(3)
    names = ("apple", "bread", "potion")
    world = make_world(3, chests={A: {0: ("apple", 30)}, B: {0: ("bread", 30)}, C: {0: ("potion", 30)}}, dup=0.02, jitter=60, latency=40)
    settle(world, 5000)
    for _ in range(25):
        game = world.games[rng.randint(0, 2)]
        xy = rng.choice((A, B, C))
        slots = game.node.inv(xy).slots
        full = [i for i, s in enumerate(slots) if s["count"]]
        free = [i for i, s in enumerate(slots) if not s["count"]]
        have = [n for n in names if game.node.player.total(n)]
        if full and rng.random() < .55:
            i = rng.choice(full)
            ui_take(game, xy, i, rng.randint(1, slots[i]["count"]))
        elif have:
            name = rng.choice(have)
            if free:
                ui_put(game, xy, rng.choice(free), name, rng.randint(1, game.node.player.total(name)))
        world.run(rng.randint(20, 250))
    night(world, world.games[1], world.games[2])
    settle(world, 10000)
    totals = {n: new_item_total(world, n) for n in names}
    assert totals == {n: 30 for n in names}, totals
    tc.converged(world, "random day")
    print("PASS: a day of quick moves by three players that ends in a faint: nothing lost or copied")


def test_item_taken_by_two_and_laid_back():
    for bag in (0, 1):
        for bed in (False, True):
            world = tw.start_world(13, guests=1, jitter=30)
            host, g1 = world.games[0], world.games[1]
            host.node.inv(A).slots[5]["add"](make_item("bread"), 4)
            if bag:
                g1.node.player.slots[0]["add"](make_item("bread"), bag)
            settle(world, 3000)
            world.net.partition(0, 1)
            ui_take(g1, A, 5, 3)
            world.run(200)
            ui_put(g1, A, 4, "bread", 3)
            world.run(100)
            ui_take(host, A, 5, 3)
            world.run(100)
            if bed:
                tw.open_eod(world, g1)
            world.net.partition(0, 1, False)
            world.run(1500)
            if bed:
                tw.end_of_day(g1)
                world.run(1500)
                tw.wake(g1)
            settle(world, 5000)
            have = tw.shipped(host).get("bread", 0) + sum(i.total("bread") for i in (host.node.inv(A), g1.node.player, host.node.player))
            have -= sum(int(o["n"]) for o in g1.node.rt["ct"]["owed"])
            assert have == 4 + bag, (bag, bed, have)
    print("PASS: bread two players took while cut off, one of them laid it back: not doubled")


def test_thrown_right_after_the_own_bag_is_back():
    world = make_world(5, guests=1, chests={A: {0: ("apple", 5)}}, jitter=20)
    game = world.games[1]
    node = game.node
    node.rt["dr_forget_lost"] = True
    tick, game.feature.tick = game.feature.tick, lambda now: None      # not in play yet: the rest of the record is on its way
    world.run(1500)
    node.player.slots[0]["add"](make_item("bread"), 3)
    source = (pathlib.Path(__file__).resolve().parents[1] / "mod/mistrimulti/gml/MistriMultiProgress.gml").read_text(encoding="utf-8")
    node.interp.load(re.search(r"function mistrimulti_progress_core_ready\(\) \{.*?\n\}", source, re.S)[0], "core_ready")
    node.rt["progress_loaded"] = False
    node.interp.call("mistrimulti_progress_core_ready")
    node.player.slots[0]["remove"](3)
    node.drop("bread", 3, 90, 90, thrown=True)
    world.run(300)
    game.feature.tick = tick
    settle(world, 9000)
    have = sum(f(world, "bread") for f in (player_total, table_units, private_units, lost_units))
    assert have == 3, have
    print("PASS: what a joining guest throws once its own bag is back is not cleared away")


def test_move_laid_back_before_a_night():
    world = tw.start_world(49, guests=1, jitter=30)
    host, g1 = world.games[0], world.games[1]
    g1.node.player.slots[0]["add"](make_item("bread"), 5)
    settle(world, 3000)
    ui_put(g1, A, 4, "bread", 5)
    world.run(20)
    world.net.partition(0, 1)
    world.run(200)
    ui_take(g1, A, 4, 1)
    world.run(200)
    ui_put(g1, A, 3, "bread", 1)
    world.run(200)
    ui_take(g1, A, 4, 4)
    world.run(200)
    tw.open_eod(world, g1)
    tw.end_of_day(g1)
    world.run(1500)
    world.net.partition(0, 1, False)
    world.run(2000)
    tw.wake(g1)
    settle(world, 6000)
    have = tw.shipped(host).get("bread", 0) + sum(i.total("bread") for i in (host.node.inv(A), g1.node.player, host.node.player))
    assert have == 5 and not g1.node.rt["ct"]["owed"], (have, g1.node.rt["ct"]["owed"])
    print("PASS: bread moved about in the bin while cut off before a night: not doubled")


def test_a_waiting_move_that_grows_in_the_morning():
    # cut off over the night: more goes on a stack that still waits, then an older move is refused
    world = make_world(310, guests=1, chests={A: {0: ("apple", 5)}, B: {}}, jitter=20)
    host, g1 = world.games[0], world.games[1]
    settle(world, 4000)
    g1.node.player.slots[0]["add"](make_item("apple"), 10)
    world.net.partition(0, 1)
    ui_take(g1, A, 0, 5)
    world.run(100)
    ui_put(g1, B, 1, "apple", 4)
    world.run(100)
    night(world, host, g1)
    world.run(1000)
    ui_put(g1, B, 1, "apple", 11)
    ui_take(host, A, 0, 5)
    world.run(300)
    world.net.partition(0, 1, False)
    settle(world, 12000)
    assert new_item_total(world, "apple") == 15, "lost or copied"
    assert len(g1.node.rt["ct"]["owed"]) == 0
    tc.converged(world, "a waiting move that grows")
    print("PASS: more put on a stack that still waited over the night is kept when an older move is refused")


def test_an_answer_that_comes_during_the_night():
    for more in (False, True):
        world = make_world(311, guests=1, chests={B: {}}, jitter=20)
        host, g1 = world.games[0], world.games[1]
        settle(world, 4000)
        g1.node.player.slots[0]["add"](make_item("apple"), 10)
        world.net.partition(0, 1)
        ui_put(g1, B, 1, "apple", 6)
        world.run(100)
        ui_put(g1, B, 1, "apple", 4) if more else ui_take(g1, B, 1, 4)
        world.run(100)
        ari = g1.node.ari_struct
        ari["end_of_day_status"] = 1
        world.run(3000)
        ari["end_of_day_sequence"] = True
        world.run(500)
        world.net.partition(0, 1, False)
        world.run(6000)
        ari["end_of_day_status"], ari["end_of_day_sequence"] = None, False
        settle(world, 8000)
        assert host.node.inv(B).total("apple") == (10 if more else 2), (more, host.node.inv(B).contents())
        assert new_item_total(world, "apple") == 10, (more, "lost or copied")
        tc.converged(world, "an answer during the night")
    print("PASS: a chest slot changed again before bed reaches the host when the first answer comes during the night")


def test_a_bin_slot_changed_again_while_it_waits():
    # ten chests used at once: what does not fit in one request waits, and is changed again before bed
    many = [(10 + 10 * i, 30) for i in range(8)]
    world = make_world(312, guests=1, chests={xy: {0: ("bread", 5)} for xy in many}, jitter=20)
    for game in world.games.values():
        game.node.add_chest(C, {0: ("apple", 9)}, bin=True)
    host, g1 = world.games[0], world.games[1]
    settle(world, 5000)
    world.net.partition(0, 1)
    for xy in many:
        ui_take(g1, xy, 0, 1)
    ui_take(g1, C, 0, 1)
    world.run(200)
    ui_take(g1, C, 0, 3)
    world.run(200)
    ari = g1.node.ari_struct
    ari["end_of_day_status"] = 1
    world.run(3000)
    ari["end_of_day_sequence"] = True
    g1.node.inv(C).slots[0]["remove"](g1.node.inv(C).slots[0]["count"])
    world.run(2000)
    ari["end_of_day_status"], ari["end_of_day_sequence"] = None, False
    world.run(500)
    world.net.partition(0, 1, False)
    settle(world, 12000)
    assert new_item_total(world, "apple") == 9 and host.node.inv(C).total("apple") == 5, host.node.inv(C).contents()
    tc.converged(world, "a bin slot changed again")
    print("PASS: a bin slot changed again while its first change waits: the last state counts after the night")


TESTS = [test_move_laid_back_before_a_night, test_item_taken_by_two_and_laid_back, test_thrown_right_after_the_own_bag_is_back, test_last_moves_before_bed, test_bin_moves_before_the_night, test_refused_bin_move_in_the_morning,
         test_second_move_in_the_same_bin_slot, test_the_rest_of_the_bin_after_a_night_without_the_host, test_crafting_from_many_chests, test_random_day_with_a_faint,
         test_a_waiting_move_that_grows_in_the_morning,
         test_an_answer_that_comes_during_the_night,
         test_a_bin_slot_changed_again_while_it_waits]


def main():
    names = sys.argv[1:]
    for test in TESTS:
        if not names or test.__name__ in names:
            test()
    print("all container night tests passed")


if __name__ == "__main__":
    main()
