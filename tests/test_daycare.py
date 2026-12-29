"""The daycare (Hayden's shop) shared through the ranch sync: the host owns it, a guest's move in or out is a host request.

    python3 tests/test_daycare.py
    python3 tests/test_daycare.py test_race_for_one_animal

MistriMultiRanch.gml runs unmodified in tests/gml_subset.py over the simulated helpers and lossy network of tests/event_sim.py
(the same set-up as tests/test_ranch.py). The game's daycare menu moves an animal at once, inside its own closures: the tests do
what those closures do (deregister + DAYCARE.push, register + DAYCARE.remove) on a guest's fake game and check that the host
moves its own animal once, that every game ends with each animal in exactly one place, the host's, and that a refused move
leaves the guest's game as it was. Only the engine is faked; see docs/SYNC-RANCH.md for what the real game must confirm.
"""
import json
import sys

import gml_subset as gml
from ranch_fake import A, G, CHICKEN, COW, LARGE, SMALL
from test_ranch import Driver, assert_clean, fakes, make_world, settle

DC = "dc"
B11, B12, B13 = "72:52", "100:52", "130:52"
PLAN = {
    "buildings": [(72, 52, 11, LARGE, 4), (100, 52, 12, SMALL, 4), (130, 52, 13, LARGE, 4)],
    "animals": [(1001, COW, "spotted", 0, "Bessie", 11), (1002, COW, "red", 1, "Ferdinand", 11),
                (2001, CHICKEN, "white", 0, "Clucky", 12)],
    "daycare": [(3001, COW, "spotted", 1, "Daisy", ), (3002, COW, "red", 0, "Bruno")],
    "factories": [(20, 20)],
    "gold": 1000,
}
# One free stall in barn 11 for two animals coming out of the daycare.
TIGHT = dict(PLAN, buildings=[(72, 52, 11, LARGE, 3), (100, 52, 12, SMALL, 4), (130, 52, 13, LARGE, 4)])


def places(fake):
    """idx -> place ("x:y" of the barn, or "dc"), and every idx seen more than once."""
    out, twice = {}, []
    for b in fake.buildings:
        for a in b.stable.stalls.data:
            if a is not None:
                twice += [a.idx] if a.idx in out else []
                out[a.idx] = f"{b.top_left_x}:{b.top_left_y}"
                assert a.stable is b.stable, ("an animal in a stall does not point at its barn", a.idx)
    for a in fake.daycare:
        twice += [a.idx] if a.idx in out else []
        out[a.idx] = DC
        assert a.stable is None, ("an animal in the daycare still points at a barn", a.idx)
    assert not twice, f"animals in two places at once: {twice}"
    return out


def details(fake):
    return {a.idx: (a.name, a.heart_points) for a in [*fake.daycare] + [a for b in fake.buildings for a in b.stable.stalls.data if a]}


def assert_same(world, what):
    host, *guests = fakes(world)
    want = places(host)
    for g in guests:
        assert places(g) == want, f"{what}: a guest differs\nhost  {want}\nguest {places(g)}"
        assert details(g) == details(host), f"{what}: names or hearts differ\nhost  {details(host)}\nguest {details(g)}"
    for g in fakes(world):
        assert g.gold == 1000, (what, "the daycare costs nothing, yet gold changed", g.gold)


def deposit(fake, idx):
    """What the daycare menu's "yes" does: out of the barn, into DAYCARE."""
    a = fake.find_animal(idx)
    a.stable.deregister(a)
    fake.daycare.append(a)
    return a


def withdraw(fake, idx, dyn):
    """What the daycare menu does after the barn was chosen: into the barn, out of DAYCARE."""
    a = next(x for x in fake.daycare if x.idx == idx)
    building = next(b for b in fake.buildings if b.dyn_index == dyn + fake.shift)
    building.stable.register(a)
    fake.daycare.remove(a)
    return a


def game_remove(fake, idx):
    """DAYCARE.remove(idx) as the game has it (List.gml): with one animal in the list it removes that one, whatever idx is; with
    more, an index outside the list stops the game with an error."""
    if len(fake.daycare) == 1:
        return fake.daycare.pop(0)
    assert idx is not None and 0 <= idx < len(fake.daycare), f"the game stops with an error: DAYCARE.remove({idx}) of {len(fake.daycare)}"
    return fake.daycare.pop(idx)


def menu_take_out(fake, a, dyn):
    """The daycare menu's take-out for the animal its button was drawn with (DaycareMenu.gml), in the list or not: the chosen
    barn's stable.register(animal), then DAYCARE.remove(DAYCARE.find_lazy(animal))."""
    building = next(b for b in fake.buildings if b.dyn_index == dyn + fake.shift)
    building.stable.register(a)
    game_remove(fake, next((i for i, x in enumerate(fake.daycare) if x is a), None))


def menu_put_in(fake, a):
    """The daycare menu's put-in for the animal its button was drawn with: animal.stable.deregister(animal), DAYCARE.push(animal)."""
    assert a.stable is not None, f"the game stops with an error: animal {a.idx} has left its barn (animal.stable is undefined)"
    a.stable.deregister(a)
    fake.daycare.append(a)


def open_menu(fake):
    """The player opens Hayden's daycare menu (ANCHOR.open_menus): its pages list the animals as they are now."""
    menu = G(type=8)                  # Menu.Daycare
    fake.menus.push(menu)
    return menu


def close_menu(fake, menu):
    fake.menus.data.remove(menu)


def ranch_debug(world, slot):
    return world.games[slot].node.call("mistrimulti_ranch_debug")


def test_deposit_and_withdraw():
    for seed in range(40, 44):
        world = make_world(seed, plan=PLAN, loss=0.1, dup=0.1, jitter=40)
        host, g1, g2 = fakes(world)
        settle(world, 4000)
        assert_same(world, "start")
        assert places(host)[3001] == DC
        # A guest puts a cow in the daycare: the host moves its own cow once, the other guest moves its copy (the same object).
        # The cow was paired for breeding: the pair is called off on both sides, so no barn points at an animal it does not have.
        for f in fakes(world):
            f.find_animal(1001).update(ate_breeding_treat=True, breeding_with=1002)
            f.find_animal(1002).update(ate_breeding_treat=True, breeding_with=1001)
        mine = g2.find_animal(1001)
        deposit(g1, 1001)
        settle(world, 5000)
        assert places(host)[1001] == DC and len(places(host)) == 5, places(host)
        for f in fakes(world):
            assert f.find_animal(1002).breeding_with is None and f.find_animal(1001, True).breeding_with is None, f.node.slot
            assert f.find_animal(1001, True).ate_breeding_treat is False
        assert_same(world, "deposit")
        assert g2.find_animal(1001, True) is mine, "the other guest's animal was replaced instead of moved"
        # Another guest takes a cow out into the second barn.
        withdraw(g2, 3001, 13)
        settle(world, 5000)
        assert places(host)[3001] == B13, places(host)
        assert_same(world, "withdraw")
        # And back in, then out into the first barn, by different players.
        deposit(g1, 3001)
        settle(world, 4000)
        withdraw(g2, 1001, 11)
        settle(world, 5000)
        assert places(host)[3001] == DC and places(host)[1001] == B11, places(host)
        assert_same(world, "in and out again")
        assert ranch_debug(world, 1)["pending"] == 0 and ranch_debug(world, 2)["pending"] == 0
        assert_clean(world)
    print("PASS: deposit and withdraw: the host moves its animal once, every game shows it where the host has it, under loss")


def test_refusals_leave_the_guest_as_it_was():
    world = make_world(45, plan=TIGHT, loss=0.05, jitter=30)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    before = places(host)
    # A cow into the coop: the game's menu would not offer it, the host refuses it, the guest's cow goes back to the daycare.
    cow = withdraw(g1, 3001, 12)
    settle(world, 5000)
    assert places(host) == before and places(g1) == before, places(g1)
    assert g1.find_animal(3001, True) is cow, "the refused animal was replaced, not put back"
    assert any("room" in n for n in g1.notes), g1.notes
    # An expecting cow cannot go in (the game's menu refuses too); a forced attempt is put back.
    for f in fakes(world):
        f.find_animal(1002).is_incubating = True
    cow = deposit(g2, 1002)
    settle(world, 5000)
    assert places(g2) == before and places(host) == before, places(g2)
    assert g2.find_animal(1002) is cow, "the refused animal was replaced, not put back"
    assert any("expecting" in n for n in g2.notes), g2.notes
    assert_same(world, "refusals")
    assert_clean(world)
    print("PASS: refusals (no room, expecting): the host changes nothing, the guest's animal goes back where it was, with a notice")


def _race_for_room(seed):
    world = make_world(seed, plan=TIGHT, loss=0.2, dup=0.2, jitter=60)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    # One free stall, two guests each take a different cow out into it in the same moment: one wins, one is put back.
    withdraw(g1, 3001, 11)
    withdraw(g2, 3002, 11)
    settle(world, 8000)
    p = places(host)
    assert sorted([p[3001], p[3002]]) == sorted([B11, DC]), p
    assert_same(world, "two players, one stall")
    loser = g1 if p[3001] == DC else g2
    assert any("room" in n for n in loser.notes), loser.notes
    assert_clean(world)


def _race_for_one_animal(seed):
    world = make_world(seed, plan=PLAN, loss=0.2, dup=0.2, jitter=60)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    # Both take the same cow out, into different barns: it comes out once, into the first asker's barn.
    withdraw(g1, 3001, 11)
    withdraw(g2, 3001, 13)
    settle(world, 8000)
    assert places(host)[3001] in (B11, B13), places(host)
    assert_same(world, "both took one cow out")
    # One puts a cow in while the other moves it to another barn: the first to reach the host wins, the other is told and put back.
    g1.notes.clear()
    g2.notes.clear()
    deposit(g1, 1001)
    a = g2.find_animal(1001)
    a.stable.deregister(a)
    next(b for b in g2.buildings if b.dyn_index == 13 + g2.shift).stable.register(a)
    settle(world, 8000)
    assert places(host)[1001] in (DC, B13), places(host)
    assert_same(world, "deposit against a move")
    told = [any("not there" in n for n in g.notes) for g in (g1, g2)]
    assert told.count(True) == 1, (told, g1.notes, g2.notes)
    # Both put the same cow in: it is in the daycare once.
    deposit(g1, 1002)
    deposit(g2, 1002)
    settle(world, 8000)
    assert places(host)[1002] == DC
    assert_same(world, "both put one cow in")
    assert len(places(host)) == 5
    assert_clean(world)


def test_race_for_room():
    for seed in range(50, 54):
        _race_for_room(seed)
    print("PASS: two players taking two animals out into one free stall: one wins, the other's animal goes back, no notice lost")


def test_race_for_one_animal():
    for seed in range(55, 60):
        _race_for_one_animal(seed)
    print("PASS: two players racing for one animal (out, in, in against a move): it ends in one place, the same in every game")


def test_guest_drops_mid_request():
    # The guest's session starts over while its request waits in a cut connection: the move is asked again, applied once.
    for seed in (61, 62):
        world = make_world(seed, plan=PLAN, loss=0.05, jitter=30)
        host, g1, g2 = fakes(world)
        settle(world, 4000)
        world.net.partition(0, 1)
        settle(world, 500)
        deposit(g1, 1001)
        settle(world, 3000)
        world.games[1].node.interp.call("mistrimulti_events_reset")
        settle(world, 8000)
        world.net.partition(0, 1, False)
        settle(world, 20000)
        assert places(host)[1001] == DC, (seed, places(host))
        assert_same(world, "a deposit through a new guest session")
        assert_clean(world)
    # The guest goes away for good mid-request and comes back from its old copy of the world: it is given the host's daycare.
    world = make_world(63, plan=PLAN, loss=0.05, jitter=30)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    withdraw(g1, 3002, 13)
    settle(world, 300)
    world.net.partition(0, 1)
    settle(world, 6000)
    world.start(1)
    world.games[1].feature = Driver(world.games[1])
    world.net.partition(0, 1, False)
    settle(world, 20000)
    fresh = world.games[1].node.fake
    assert places(fresh) == places(host), (places(fresh), places(host))
    assert places(host)[3002] in (DC, B13)
    assert_same(world, "a guest that dropped mid-request and came back")
    print("PASS: a guest dropping mid-request: the move is applied once (or not at all); the guest comes back to the host's daycare")


def test_host_restart():
    # The host restarts from its save before it saw the request: the guest's animal goes back where the save has it.
    world = make_world(64, plan=PLAN, loss=0.0)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    world.net.partition(0, 1)
    deposit(g1, 1001)
    withdraw(g1, 3001, 13)
    settle(world, 2000)
    world.start(0)
    world.games[0].feature = Driver(world.games[0])
    world.net.partition(0, 1, False)
    settle(world, 16000)
    new_host = world.games[0].node.fake
    assert places(new_host)[1001] == B11 and places(new_host)[3001] == DC
    assert_same(world, "after a host restart")
    assert not any("sale" in n for n in g1.notes), ("a daycare animal was taken for a sale", g1.notes)
    # The restarted host applied a deposit and restarts again before saving: everybody goes back to the save.
    deposit(world.games[2].node.fake, 1002)
    settle(world, 5000)
    assert places(world.games[0].node.fake)[1002] == DC
    world.start(0)
    world.games[0].feature = Driver(world.games[0])
    settle(world, 16000)
    assert places(world.games[0].node.fake)[1002] == B11
    assert_same(world, "after a second host restart")
    assert_clean(world)
    print("PASS: host restart: an unanswered move is not kept, nothing is sold or doubled, every guest returns to the host's save")


def test_join_and_host_changes():
    world = make_world(65, plan=PLAN, loss=0.05, jitter=30)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    # The host uses the daycare itself (its game's menu): guests follow, the host asks nothing.
    deposit(host, 2001)
    withdraw(host, 3002, 13)
    host.daycare[0].heart_points = 77
    settle(world, 5000)
    assert_same(world, "the host's own moves")
    assert ranch_debug(world, 0)["pending"] == 0
    # A guest whose copy of the daycare is wrong (an extra animal, a missing one) is repaired when its session starts over.
    g2.add_daycare(4001, COW, "red", 0, "Ghost")
    g2.daycare.remove(next(a for a in g2.daycare if a.idx == 3001))
    world.games[2].node.interp.call("mistrimulti_events_reset")
    settle(world, 10000)
    assert_same(world, "a re-entering guest")
    assert 4001 not in places(g2)
    # A third player joining late gets the daycare in its snapshot.
    world.start(2)
    world.games[2].feature = Driver(world.games[2])
    settle(world, 12000)
    assert_same(world, "a late joiner")
    assert_clean(world)
    print("PASS: the host's own daycare moves reach every guest; a re-entering or late guest gets the host's daycare")


def test_host_and_single_player_unchanged():
    world = make_world(66, guests=1, plan=PLAN)
    host, g1 = fakes(world)
    settle(world, 3000)
    host_node, guest_node = world.games[0].node, world.games[1].node
    # The daycare menu is closed on a guest only before the host's state has arrived; never on the host or in single player.
    for node, mode_on in ((guest_node, True), (host_node, True), (guest_node, False)):
        node.rt["enabled"] = mode_on
        menu = G(close_requested=False, closed=0)
        menu["close"] = lambda m=menu: m.__setitem__("closed", m["closed"] + 1)
        node.hook("mistrimulti_guest_world_menu_opened", G(kind=8, menu=menu))
        node.interp.call("mistrimulti_guest_world_tick")
        assert menu["closed"] == 0, (node.slot, mode_on)
        node.rt["enabled"] = True
    # The host's own game is never asked anything, and a guest's world record never reaches the host's daycare.
    before = places(host)
    forged = gml.from_json(json.loads(gml.to_json(host_node.interp.call("__mistrimulti_ranch_world_record"))))
    forged["dy"] = A()
    host_node.hook("mistrimulti_ranch_world_event", 1, forged, G(kind="x", seq=1, to=-1))
    host_node.hook("mistrimulti_ranch_world_event", 0, forged, G(kind="x", seq=1, to=-1))
    settle(world, 2000)
    assert places(host) == before
    # Single player (no multiplayer mode: the boot tick then calls nothing, the ranch tick is called here anyway): the game's own
    # daycare moves stand and nothing is asked.
    for node in (host_node, guest_node):
        node.rt["enabled"], node.rt["mode"] = False, ""
    deposit(g1, 1001)
    withdraw(host, 3001, 13)
    for _ in range(40):
        for node in (host_node, guest_node):
            node.interp.call("mistrimulti_ranch_tick")
    assert places(g1)[1001] == DC and places(host)[1001] == B11 and places(host)[3001] == B13
    assert ranch_debug(world, 1)["pending"] == 0 and ranch_debug(world, 0)["pending"] == 0
    print("PASS: host and single player: the menu is never closed, host state is never taken from a record, nothing is asked")


def test_menu_closed_until_synced():
    world = make_world(67, guests=1, plan=PLAN)
    node = world.games[1].node
    rc = node.interp.call("__mistrimulti_ranch")
    rc["synced"] = False
    menu = G(close_requested=False, closed=0)

    def close():
        menu["closed"] += 1
        menu["close_requested"] = True
    menu["close"] = close
    node.hook("mistrimulti_guest_world_menu_opened", G(kind=8, menu=menu))
    assert menu["closed"] == 0, "closed inside the opening event"
    node.interp.call("mistrimulti_guest_world_tick")
    assert menu["closed"] == 1 and any("Waiting" in n for n in node.fake.notes), node.fake.notes
    rc["synced"] = True
    print("PASS: before the host's state has arrived a guest's daycare menu is closed with a notice")


def test_hostile_daycare():
    world = make_world(68, plan=PLAN, loss=0.0)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    before = places(host)
    node = world.games[1].node
    payloads = [{"a": "move", "i": 3001, "b": 5}, {"a": "move", "i": 3001, "b": DC, "f": 7}, {"a": "move", "i": 3001, "b": B12},
                {"a": "move", "i": 3001, "b": "no:where"}, {"a": "move", "i": 3001, "b": B11, "f": B12},
                {"a": "move", "i": 1001, "b": DC, "f": B13}, {"a": "move", "i": 9999, "b": DC}, {"a": "move", "i": -1, "b": DC},
                {"a": "move", "i": 3001, "b": B11, "f": "x" * 500}, {"a": "move", "i": 2001, "b": B11, "f": DC}]
    for payload in payloads:
        assert node.call("mistrimulti_event_request", "ranch_act", payload) is not None
        settle(world, 400)
    settle(world, 3000)
    assert places(host) == before, ("a hostile request moved an animal", places(host))
    guest = world.games[2].node
    good = guest.interp.call("__mistrimulti_ranch_world_record")
    ctx = G(kind="x", seq=1, to=-1)
    bad_animal = gml.from_json({"i": 1, "k": 99, "v": "a", "s": 0})
    for dy in (None, 5, "x", G(), A([bad_animal]), A([gml.from_json(json.loads(gml.to_json(good["dy"][0])))] * 49)):
        forged = gml.from_json(json.loads(gml.to_json(good)))
        forged["dy"] = dy
        guest.hook("mistrimulti_ranch_world_event", 0, forged, ctx)
    forged = gml.from_json(json.loads(gml.to_json(good)))
    forged["dy"] = A()
    guest.hook("mistrimulti_ranch_world_event", 1, forged, ctx)      # from another guest
    assert places(g2) == before, places(g2)
    assert any("rejected" in w for w in world.games[2].warnings)
    for game in world.games.values():
        assert game.node.call("mistrimulti_events_debug")["errors"] == 0
        assert not any("failed" in w for w in game.warnings), game.warnings
    print("PASS: hostile daycare requests and records change nothing and raise nothing")


def test_list_changed_under_an_open_menu():
    """The game's daycare menu draws its lists once and its buttons then move the very animals they were drawn with, without
    looking again (DaycareMenu.gml). While a guest has it open the host's records (and the answer that puts a refused animal
    back) wait until it is closed: otherwise a take-out removes another animal from DAYCARE (List.remove with one element) or
    stops the game, a put-in stops the game on an animal that has left its barn, and the animal removed by mistake is then
    reported as sold, whose refusal takes its price from the guest's gold. A host with the menu open refuses daycare moves and
    sales for that moment instead."""
    for seed in (73, 74):
        world = make_world(seed, plan=PLAN, loss=0.05, jitter=30)
        host, g1, g2 = fakes(world)
        settle(world, 4000)
        # 1. g1's menu lists Daisy (3001) and Bruno (3002) at Hayden's; g2 takes Daisy out meanwhile, then g1 presses its
        #    button for her. She ends where g2 put her; Bruno stays (the same animal) and nobody pays anything.
        menu = open_menu(g1)
        daisy, bruno = g1.find_animal(3001, True), g1.find_animal(3002, True)
        withdraw(g2, 3001, 13)
        settle(world, 5000)
        assert places(host)[3001] == B13, places(host)
        menu_take_out(g1, daisy, 11)
        settle(world, 5000)
        close_menu(g1, menu)
        settle(world, 10000)
        assert places(host)[3001] == B13 and places(host)[3002] == DC, places(host)
        assert_same(world, "a take-out from a list that changed meanwhile")
        assert g1.find_animal(3002, True) is bruno, "Bruno was taken out of the daycare and made again"
        # 2. g1's menu lists Bessie (1001) in barn 11; g2 puts her in the daycare meanwhile, then g1 presses its button for her.
        menu = open_menu(g1)
        bessie = g1.find_animal(1001)
        deposit(g2, 1001)
        settle(world, 5000)
        assert places(host)[1001] == DC, places(host)
        menu_put_in(g1, bessie)
        settle(world, 5000)
        close_menu(g1, menu)
        settle(world, 10000)
        assert places(host)[1001] == DC, places(host)
        assert_same(world, "a put-in from a list that changed meanwhile")
        # 3. g1's own move is refused while its menu is open (Ferdinand is expecting), and g1 presses the take-out its menu then
        #    shows for him: the refusal's put-back waits, so the later move stands.
        for f in fakes(world):
            f.find_animal(1002).is_incubating = True
        menu = open_menu(g1)
        ferdinand = g1.find_animal(1002)
        menu_put_in(g1, ferdinand)
        settle(world, 5000)
        assert any("expecting" in n for n in g1.notes), g1.notes
        menu_take_out(g1, ferdinand, 13)
        settle(world, 5000)
        close_menu(g1, menu)
        settle(world, 10000)
        assert places(host)[1002] == B13, places(host)
        assert_same(world, "a refusal while the menu is open")
        for f in fakes(world):
            f.find_animal(1002).is_incubating = False
        # 4. The host has the menu open: a guest's daycare move and a sale are refused for that moment (the host's own menu
        #    would otherwise act on a list that changed under it); once it is closed they go through.
        menu = open_menu(host)
        g1.notes.clear()
        withdraw(g1, 3002, 11)
        a = g2.find_animal(1002)
        a.stable.deregister(a)
        g2.gold += a.sell_value()
        settle(world, 6000)
        assert places(host)[3002] == DC and host.find_animal(1002) is not None, places(host)
        assert any("using the daycare" in n for n in g1.notes), g1.notes
        close_menu(host, menu)
        settle(world, 8000)
        assert_same(world, "moves refused while the host's menu was open")
        withdraw(g1, 3002, 11)
        settle(world, 8000)
        assert places(host)[3002] == B11, places(host)
        assert_same(world, "after the host closed its menu")
        assert_clean(world)
    print("PASS: a list changed under an open daycare menu: the right animal moves, none is lost or sold, nobody pays")


def test_both_menus_open_refused_once():
    """Seen in the real game on 29 Dec: the host stood in its daycare menu (choosing a barn) when the guest, whose menu was open too,
    put a cow in. The move was refused, the put-back waited for the guest's menu, and the guest's game asked again after every
    answer: about eight requests and eight messages a second, for as long as both menus were open."""
    world = make_world(75, guests=1, plan=PLAN, jitter=20)
    host, g1 = fakes(world)
    settle(world, 4000)
    theirs, mine = open_menu(host), open_menu(g1)
    g1.notes.clear()
    menu_put_in(g1, g1.find_animal(1001))
    before = world.games[1].node.call("mistrimulti_events_debug")["next"]
    settle(world, 10000)
    sent = world.games[1].node.call("mistrimulti_events_debug")["next"] - before
    assert len([n for n in g1.notes if "using the daycare" in n]) == 1, (len(g1.notes), g1.notes[:3])
    assert sent <= 12, f"{sent} events in 10 s"
    assert places(host)[1001] == B11, places(host)
    close_menu(g1, mine)
    settle(world, 4000)
    assert_same(world, "the cow is back in its barn")
    close_menu(host, theirs)
    settle(world, 4000)
    deposit(g1, 1001)                                    # and now it goes through
    settle(world, 4000)
    assert places(host)[1001] == DC, places(host)
    assert_same(world, "after both menus were closed")
    assert_clean(world)
    print("PASS: a move refused while both daycare menus are open is asked and told once, put back, and works afterwards")


def test_records_while_undecided():
    # The host's records keep coming while a guest's move waits (here: in a cut connection). They must not undo the move on the
    # guest, which would then be reported back the other way once the host has said yes.
    for seed in (70, 71, 72):
        world = make_world(seed, plan=PLAN, loss=0.05, jitter=30)
        host, g1, g2 = fakes(world)
        settle(world, 4000)
        world.net.partition(0, 1)
        out = withdraw(g1, 3001, 13)
        into = deposit(g1, 1002)
        settle(world, 1500)
        host.pet_state.name = "Biscuit"                  # the world record (with the daycare) changes meanwhile
        host.find_animal(1001).heart_points = 123        # and so does a barn record
        settle(world, 4000)
        world.net.partition(0, 1, False)
        settle(world, 12000)
        assert places(host)[3001] == B13 and places(host)[1002] == DC, (seed, places(host))
        assert_same(world, "moves with records arriving meanwhile")
        assert g1.find_animal(3001) is out and g1.find_animal(1002, True) is into, "the guest's own animals were replaced"
        assert_clean(world)
    print("PASS: host records arriving while a guest's move is undecided leave the move alone; it is applied once")


if __name__ == "__main__":
    tests = [value for name, value in sorted(globals().items()) if name.startswith("test_")]
    only = sys.argv[1:]
    for test in tests:
        if not only or test.__name__ in only:
            test()
