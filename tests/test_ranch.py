import json
import sys

from event_sim import GmlNode, World
import gml_subset as gml
from ranch_fake import (A, G, Fake, FARM, HOME, BARN, LOCATION_NAMES, CHICKEN, COW, SMALL, LARGE, ITEM_HAY, ITEM_TREAT, ITEM_APPLE, ITEM_CHAIR,
                        ITEM_LAMP, ITEM_BP, ITEM_FLOOR_A, ITEM_FLOOR_B, ITEM_WALL_A, ITEM_WALL_B, ITEM_PET_TREAT, ITEM_SWORD,
                        ITEM_EGG, ITEM_MILK, ITEM_HONEY, O_CHAIR, O_LAMP, O_BARN, O_TABLE, O_APIARY, O_TESSERAE, USE_PLACE, ITEM_BEAD, ITEM_DISH,
                        PERK_CURRENCY_OF_CARE, PERK_CURRENCY_OF_CARE_THREE, PERK_WELCOME_HOME, PERK_WELCOME_HOME_TWO)

PLAN = {
    "buildings": [(72, 52, 11, LARGE, 4), (100, 52, 12, SMALL, 4)],
    "animals": [(1001, COW, "spotted", 0, "Bessie", 11), (1002, COW, "red", 1, "Ferdinand", 11),
                (2001, CHICKEN, "white", 0, "Clucky", 12)],
    "factories": [(20, 20)],
    "gold": 1000,
}


class RanchNode(GmlNode):
    extra_files = ("MistriMultiBuildings.gml", "MistriMultiRanch.gml", "MistriMultiHearts.gml")

    def __init__(self, slot, epoch, clock, log, plan):
        self.plan = plan
        super().__init__(slot, epoch, clock, log)

    def setup(self):
        self.rt.update(enabled=True, world_path="worlds/w" if self.slot == 0 else "", uid=f"u{self.slot}", world_key="u0_7")
        self.fake = Fake(self, self.plan)

    def hook(self, name, *args):
        return self.interp.call(name, *args)


class Driver:

    def __init__(self, game):
        self.game, self.node = game, game.node
        self.node.interp.call("mistrimulti_ranch_register_events")

    def frame(self):
        part = self.node.call("mistrimulti_room_part", self.node.interp.builtins["GRID"])
        room = f"{LOCATION_NAMES[self.node.fake.location]}:{part}"
        frame = {"epoch": self.node.rt["epoch"], "room": room, "x": 80, "y": 80, "world": self.node.rt["world_key"]}
        if self.node.slot == 0 and self.node.rt.get("world_opts") is not None:
            frame["o"] = self.node.rt["world_opts"]
        return frame

    def tick(self, now):
        self.node.interp.call("mistrimulti_ranch_tick")


def make_world(seed, guests=2, plan=PLAN, **faults):
    impls = {i: (lambda slot, epoch, clock, log, plan=plan: RanchNode(slot, epoch, clock, log, plan)) for i in range(guests + 1)}
    world = World(seed, impls, **faults)
    for game in world.games.values():
        game.feature = Driver(game)
    wait_synced(world)
    return world


def wait_synced(world, limit=60000):
    waited = 0
    while waited < limit:
        world.run(500)
        waited += 500
        if all(world.games[i].node.call("mistrimulti_ranch_debug")["synced"] for i in world.games if i != 0):
            return
    raise AssertionError("the guests never synchronised")


def fakes(world):
    return [world.games[i].node.fake for i in sorted(world.games)]


def animals(fake):
    out = {}
    for b in fake.buildings:
        for a in b.stable.stalls.data:
            if a is not None:
                out[a.idx] = (f"{b.top_left_x}:{b.top_left_y}", a.name, a.heart_points, a.has_eaten, a.has_been_pat)
    return out


def assert_same_animals(world, what):
    host, *guests = fakes(world)
    for g in guests:
        assert animals(g) == animals(host), f"{what}: guest differs\nhost  {animals(host)}\nguest {animals(g)}"


def assert_clean(world):
    for game in world.games.values():
        debug = game.node.call("mistrimulti_events_debug")
        assert debug["errors"] == 0, (game.slot, debug, game.warnings[:3])
        assert not any("failed" in w or "rejected" in w for w in game.warnings), (game.slot, game.warnings)


def settle(world, ms=3000):
    world.run(ms)


def test_snapshot_and_changes():
    world = make_world(1, loss=0.05, jitter=30)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    assert_same_animals(world, "start")
    host.find_animal(1001).heart_points = 250
    host.find_animal(1001).name = "Moo"
    host.find_animal(2001).has_eaten = True
    settle(world)
    assert_same_animals(world, "host change")
    assert g1.find_animal(1001).name == "Moo" and g2.find_animal(2001).has_eaten is True
    baby = host.make_animal(CHICKEN, "brown", 1)
    baby.idx, baby.name = 2002, "Peep"
    host.buildings[1].stable.register(baby)
    b = host.find_animal(1002)
    b.stable.deregister(b)
    host.buildings[0].stable.register(host.find_animal(1001))
    host.find_animal(1001).heart_points += 1
    settle(world)
    assert_same_animals(world, "births and sales")
    assert 1002 not in animals(g1) and 2002 in animals(g2)
    g1.find_animal(2001).name = "Wrong"
    world.games[1].node.call("mistrimulti_events_reset")
    settle(world, 6000)
    assert g1.find_animal(2001).name == "Clucky", g1.find_animal(2001).name
    assert_clean(world)
    print("PASS: snapshot and changes: host changes, births, sales and moves reach every guest; a re-entering guest is repaired")


def hold(fake, item_id, count=1):
    fake.held = item_id
    fake.items[item_id] = count


def press(node, key, subject):
    ctx = G(local_key=key, subject=gml.GInstance(subject), input_id=0, interaction=None)
    return node.hook("mistrimulti_ranch_take_press", ctx)


def feed_press(node, idx):
    return press(node, "misc_local/feed", G(me=node.fake.find_animal(idx)))


def at_building(world, dyn):
    for game in world.games.values():
        fake = game.node.fake
        game.node.interp.builtins["GRID"] = G(dyn_index=None) if dyn is None else fake.dynamic[dyn + fake.shift]
        game.node.interp.builtins["CURRENT_LOCATION_ID"] = FARM if dyn is None else BARN
        game.node.fake.location = FARM if dyn is None else BARN


def make_list_of(ids):
    from ranch_fake import make_list
    return make_list([G(item_id=i) for i in ids])


def _pet_conflict(seed):
    world = make_world(seed, loss=0.1, dup=0.1, jitter=30)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    for g in (g1, g2):
        a = g.find_animal(1001)
        a.has_been_pat = True
        a.heart_points += 4
    settle(world)
    assert host.find_animal(1001).has_been_pat is True and host.find_animal(1001).heart_points == 4, host.find_animal(1001).heart_points
    assert_same_animals(world, "pet")
    assert g1.find_animal(1001).heart_points == 4 and g2.find_animal(1001).heart_points == 4
    g1.pet_state.has_been_pat = True
    settle(world)
    assert host.pet_state.has_been_pat is True and host.pet_state.heart_points == 4 and g2.pet_state.has_been_pat is True
    assert_clean(world)


def test_pet_conflict():
    for seed in range(20, 25):
        _pet_conflict(seed)
    print("PASS: pet: two guests petting one animal give its hearts once; the farm pet follows the same rule")


def test_feed_pays_once():
    for seed in range(1, 7):
        world = make_world(seed, loss=0.2, dup=0.2, jitter=60)
        host, g1, g2 = fakes(world)
        settle(world, 4000)
        hold(g1, ITEM_APPLE, 2)
        hold(g2, ITEM_APPLE, 2)
        assert feed_press(world.games[1].node, 1001) is False and feed_press(world.games[2].node, 1001) is False
        assert g1.items[ITEM_APPLE] == 2 and g2.items[ITEM_APPLE] == 2
        settle(world, 5000)
        assert host.find_animal(1001).has_eaten is True and host.find_animal(1001).heart_points == 6
        assert_same_animals(world, "feed")
        paid = [g.items[ITEM_APPLE] for g in (g1, g2)]
        assert sorted(paid) == [1, 2], f"seed {seed}: charged {paid}"
        loser = g1 if paid[0] == 2 else g2
        assert any("already" in n for n in loser.notes), loser.notes
        assert (g1.xp + g2.xp) == 5 and g1.gold == 1000 and g2.gold == 1000
        hold(g1, ITEM_SWORD, 1)
        feed_press(world.games[1].node, 1002)
        settle(world, 3000)
        assert g1.items[ITEM_SWORD] == 1 and host.find_animal(1002).has_eaten is False
        assert_clean(world)
    print("PASS: hand feed: vetoed locally, host decides, exactly one guest pays under loss and duplication")


def test_feed_lost_with_host_restart():
    world = make_world(3, loss=0.05)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    hold(g1, ITEM_APPLE, 1)
    world.net.partition(0, 1)
    assert feed_press(world.games[1].node, 1001) is False
    settle(world, 2000)
    assert g1.items[ITEM_APPLE] == 1
    world.start(0)
    world.games[0].feature = Driver(world.games[0])
    world.net.partition(0, 1, False)
    settle(world, 15000)
    assert g1.items[ITEM_APPLE] == 1, "charged for a request the host never applied"
    assert world.games[0].node.fake.find_animal(1001).has_eaten is False
    debug = world.games[1].node.call("mistrimulti_ranch_debug")
    assert debug["busy"] == "" and debug["synced"] is True, debug
    assert feed_press(world.games[1].node, 1001) is False
    settle(world, 4000)
    assert g1.items[ITEM_APPLE] == 0 and world.games[0].node.fake.find_animal(1001).has_eaten is True
    print("PASS: a host restart loses an unanswered feed: nothing charged, state resynchronised, the next feed works")


def test_hand_feed_beads():
    world = make_world(41, loss=0.05, jitter=30)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    hold(g1, ITEM_PET_TREAT, 1)
    assert press(world.games[1].node, "misc_local/feed", G(me=g1.pet_state)) is False
    settle(world, 4000)
    assert g1.items[ITEM_PET_TREAT] == 0 and host.pet_state.has_eaten is True
    assert g1.items.get(ITEM_BEAD, 0) == 2, ("feeding the pet a tier 1 treat drops 2 beads", g1.items.get(ITEM_BEAD, 0))
    g1.perks.add(PERK_CURRENCY_OF_CARE)
    hold(g1, ITEM_HAY, 1)
    hold(g2, ITEM_HAY, 1)
    assert feed_press(world.games[1].node, 1001) is False and feed_press(world.games[2].node, 1002) is False
    settle(world, 5000)
    assert host.find_animal(1001).has_eaten is True and host.find_animal(1002).has_eaten is True
    assert g1.items[ITEM_HAY] == 0 and g2.items[ITEM_HAY] == 0
    assert g1.items.get(ITEM_BEAD, 0) == 3, g1.items.get(ITEM_BEAD, 0)
    assert g2.items.get(ITEM_BEAD, 0) == 0 and host.items.get(ITEM_BEAD, 0) == 0
    assert_clean(world)
    print("PASS: hand feeding: the guest who fed receives the beads the game drops (the pet always, a farm animal with the perk)")


def test_dish_fed_with_currency_of_care_three():
    world = make_world(45, loss=0.05, jitter=30)
    host, g1, g2 = fakes(world)
    g1.perks.update({PERK_CURRENCY_OF_CARE, PERK_CURRENCY_OF_CARE_THREE})
    settle(world, 4000)
    hold(g1, ITEM_DISH, 1)
    assert feed_press(world.games[1].node, 1001) is False
    settle(world, 4000)
    assert host.find_animal(1001).has_eaten is True and host.find_animal(1001).heart_points == 6, host.find_animal(1001).heart_points
    assert g1.items[ITEM_DISH] == 0 and g1.items.get(ITEM_BEAD, 0) == 2, (g1.items.get(ITEM_DISH), g1.items.get(ITEM_BEAD))
    assert not any("accept" in n for n in g1.notes), g1.notes
    hold(g2, ITEM_DISH, 1)
    feed_press(world.games[2].node, 1002)
    settle(world, 4000)
    assert host.find_animal(1002).has_eaten is False and g2.items[ITEM_DISH] == 1
    assert_same_animals(world, "dish")
    assert_clean(world)
    print("PASS: a guest with Currency of Care III hand-feeds a cooked dish; without it the dish is refused for free")


def test_pet_renamed_by_a_guest():
    world = make_world(42, loss=0.05, jitter=30)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    g1.pet_state.name = "Biscuit"
    host.pet_state.heart_points = 30
    settle(world, 6000)
    names = (host.pet_state.name, g1.pet_state.name, g2.pet_state.name)
    assert names == ("Biscuit",) * 3, names
    assert g1.pet_state.heart_points == 30 and g2.pet_state.heart_points == 30
    assert_clean(world)
    print("PASS: the pet renamed by a guest keeps its new name, for everyone")


def test_cosmetic_set_by_a_guest():
    world = make_world(43, loss=0.05, jitter=30)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    g1.find_animal(2001).cosmetic = "bow"
    settle(world, 8000)
    looks = [f.find_animal(2001).cosmetic for f in (host, g1, g2)]
    assert looks == ["bow"] * 3, looks
    g2.find_animal(2001).cosmetic = None
    settle(world, 8000)
    looks = [f.find_animal(2001).cosmetic for f in (host, g1, g2)]
    assert looks == [None] * 3, looks
    g1.find_animal(2001).cosmetic = "crown"
    settle(world, 4000)
    looks = [f.find_animal(2001).cosmetic for f in (host, g1, g2)]
    assert looks == [None] * 3, looks
    assert world.games[1].node.call("mistrimulti_ranch_debug")["pending"] == 0
    assert_same_animals(world, "cosmetic")
    assert_clean(world)
    print("PASS: a cosmetic a guest puts on (or takes off) an animal is shared and stays")


def test_treat_and_manger():
    world = make_world(4, loss=0.05, jitter=30)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    hold(g1, ITEM_TREAT, 2)
    assert press(world.games[1].node, "misc_local/feed", G(me=g1.find_animal(1001))) is False
    assert g1.talks[-1].path == "treat_hearts", g1.talks[-1].path
    answer(world, 1, None)
    g1.find_animal(1001).heart_points = 250
    press(world.games[1].node, "misc_local/feed", G(me=g1.find_animal(1001)))
    answer(world, 1, 0)
    settle(world, 3000)
    assert g1.items[ITEM_TREAT] == 2 and host.find_animal(1001).ate_breeding_treat is False
    assert any("hearts" in n for n in g1.notes), g1.notes
    host.find_animal(1001).heart_points = 250
    host.find_animal(1002).heart_points = 250
    settle(world, 2000)
    press(world.games[1].node, "misc_local/feed", G(me=g1.find_animal(1001)))
    answer(world, 1, 0)
    settle(world, 3000)
    assert g1.items[ITEM_TREAT] == 1 and host.find_animal(1001).ate_breeding_treat is True
    hold(g2, ITEM_TREAT, 1)
    press(world.games[2].node, "misc_local/feed", G(me=g2.find_animal(1002)))
    answer(world, 2, 0)
    settle(world, 3000)
    assert g2.items[ITEM_TREAT] == 0
    assert host.find_animal(1001).breeding_with == 1002 and host.find_animal(1002).breeding_with == 1001
    assert g1.find_animal(1002).breeding_with == 1001
    at_building(world, 11)
    hold(g1, ITEM_HAY, 3)
    array_before = g2.buildings[0].stable.inventory
    assert press(world.games[1].node, "misc_local/place_animal_feed", G(left=True)) is False
    settle(world, 3000)
    assert g1.items[ITEM_HAY] == 2 and host.buildings[0].stable.inventory[0] is not None
    assert g2.buildings[0].stable.inventory is array_before and array_before[0] is not None
    for _ in range(4):
        hold(g1, ITEM_HAY, 5)
        press(world.games[1].node, "misc_local/place_animal_feed", G(left=True))
        settle(world, 2500)
    assert all(slot is not None for slot in host.buildings[0].stable.inventory)
    assert g1.items[ITEM_HAY] == 5, "the refusal for a full manger must be free (the last of four attempts)"
    assert any("full" in n for n in g1.notes), g1.notes
    assert_clean(world)
    print("PASS: breeding treat and manger: validated by the host, pairing replicated, arrays edited in place, refusals are free")


def answer(world, slot, index):
    node = world.games[slot].node
    talk = node.fake.talks[-1]
    assert not talk.done, "no conversation open"
    talk.done = True
    node.interp.call_value(talk.cb, [G(prompt_index_selected=index)] + talk.args, 0)
    return talk


def test_breeding_treat_asks_first():
    world = make_world(13, loss=0.05, jitter=30)
    host, g1, g2 = fakes(world)
    host.find_animal(1001).heart_points = 250
    host.find_animal(1002).heart_points = 250
    settle(world, 4000)
    hold(g1, ITEM_TREAT, 2)
    assert feed_press(world.games[1].node, 1001) is False
    talk = g1.talks[-1]
    assert talk.path == "treat_initial" and talk.ctx.animal_name == "Bessie", (talk.path, dict(talk.ctx))
    settle(world, 3000)
    assert g1.items[ITEM_TREAT] == 2 and host.find_animal(1001).ate_breeding_treat is False, "asked before the player answered"
    answer(world, 1, 1)
    settle(world, 3000)
    assert g1.items[ITEM_TREAT] == 2 and host.find_animal(1001).ate_breeding_treat is False, "the player said no"
    assert g1.breeding_ctx.animal_name is None, "the conversation's names are cleared, as the game does"
    feed_press(world.games[1].node, 1001)
    answer(world, 1, 0)
    settle(world, 3000)
    assert g1.items[ITEM_TREAT] == 1 and host.find_animal(1001).ate_breeding_treat is True
    hold(g2, ITEM_TREAT, 1)
    feed_press(world.games[2].node, 1002)
    assert g2.talks[-1].path == "treat_second" and g2.talks[-1].ctx.breeding_partner == "Bessie", dict(g2.talks[-1].ctx)
    answer(world, 2, 0)
    settle(world, 3000)
    assert g2.items[ITEM_TREAT] == 0 and host.find_animal(1001).breeding_with == 1002 and host.find_animal(1002).breeding_with == 1001
    feed_press(world.games[1].node, 2001)
    assert g1.talks[-1].path == "treat_hearts", g1.talks[-1].path
    answer(world, 1, None)
    settle(world, 3000)
    assert g1.items[ITEM_TREAT] == 1 and host.find_animal(2001).ate_breeding_treat is False
    assert_same_animals(world, "treats")
    assert_clean(world)
    print("PASS: a guest's breeding treat goes through the game's conversation and is asked of the host only on yes")


PAIR_PLAN = dict(PLAN, buildings=PLAN["buildings"] + [(130, 52, 13, LARGE, 4)])


def _pair_broken_by(how):
    world = make_world(12, plan=PAIR_PLAN, jitter=20)
    host, g1, g2 = fakes(world)
    for f in (host, g1, g2):
        f.find_animal(1001).update(ate_breeding_treat=True, breeding_with=1002)
        f.find_animal(1002).update(ate_breeding_treat=True, breeding_with=1001)
    settle(world, 4000)
    a = g1.find_animal(1001)
    a.stable.deregister(a)
    a.ate_breeding_treat = False
    if how == "move":
        g1.buildings[2].stable.register(a)
    else:
        g1.gold += a.sell_value()
    settle(world, 6000)
    for f in fakes(world):
        mate = f.find_animal(1002)
        assert mate.breeding_with is None, (how, f.node.slot, mate.breeding_with)
    assert_same_animals(world, how)
    assert_clean(world)


def test_pair_called_off_by_guest_move_or_sale():
    _pair_broken_by("move")
    _pair_broken_by("sell")
    print("PASS: a guest moving or selling one of a breeding pair calls the pairing off on both sides everywhere")


def _adopt_and_sell(seed):
    world = make_world(seed, loss=0.1, dup=0.1, jitter=40)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    menus = {}
    for n in (1, 2):
        menus[n] = G()
        world.games[n].node.hook("mistrimulti_ranch_menu_opened", G(kind=7, menu=menus[n]))
    for n in (1, 2):
        menus[n]["adopt_animal_to_building"](11 + world.games[n].node.fake.shift, COW, 0, "red", 400, f"Calf{n}")
        assert world.games[n].node.fake.gold == 1000, "charged before the host answered"
    settle(world, 5000)
    assert len(animals(host)) == 5 and g1.gold == 600 and g2.gold == 600, (g1.gold, g2.gold, animals(host))
    assert_same_animals(world, "adopt")
    assert g1.unlocks, g1.unlocks
    menus[1]["adopt_animal_to_building"](11 + g1.shift, COW, 0, "red", 400, "Late")
    settle(world, 3000)
    assert g1.gold == 600 and any("room" in n for n in g1.notes), g1.notes
    gold = g1.gold
    a = g1.find_animal(1002)
    value = a.sell_value()
    a.stable.deregister(a)
    g1.gold += value
    settle(world, 4000)
    assert host.find_animal(1002) is None and g2.find_animal(1002) is None
    assert g1.gold == gold + value
    assert_same_animals(world, "sale")
    before = (g1.gold, g2.gold)
    for g in (g1, g2):
        a = g.find_animal(1001)
        g.gold += a.sell_value()
        a.stable.deregister(a)
    settle(world, 5000)
    assert host.find_animal(1001) is None
    gains = sorted([g1.gold - before[0], g2.gold - before[1]])
    assert gains == [0, 100], gains
    assert_clean(world)


def test_adopt_and_sell():
    for seed in range(5, 11):
        _adopt_and_sell(seed)
    print("PASS: adoption pays on the host's yes only; sales stand once, a duplicate sale is taken back")


def test_adopted_with_welcome_home():
    world = make_world(44, loss=0.05, jitter=30)
    host, g1, g2 = fakes(world)
    g1.perks.update({PERK_WELCOME_HOME, PERK_WELCOME_HOME_TWO})
    host.perks.add(PERK_WELCOME_HOME)
    settle(world, 4000)
    menus = {}
    for n in (1, 2):
        menus[n] = G()
        world.games[n].node.hook("mistrimulti_ranch_menu_opened", G(kind=7, menu=menus[n]))
    menus[1]["adopt_animal_to_building"](11 + g1.shift, COW, 0, "red", 400, "Calf")
    menus[2]["adopt_animal_to_building"](12 + g2.shift, CHICKEN, 1, "brown", 200, "Bud")
    settle(world, 5000)
    hearts = {a.name: a.heart_points for f in (host,) for b in f.buildings for a in b.stable.stalls.data if a is not None}
    assert hearts.get("Calf") == 200, ("Welcome Home II: two heart levels", hearts)
    assert hearts.get("Bud") == 0, ("no perk, no bonus (the host's perk is not the buyer's)", hearts)
    assert g1.gold == 600 and g2.gold == 600, (g1.gold, g2.gold)
    assert_same_animals(world, "adopt with a perk")
    assert_clean(world)
    print("PASS: an animal a guest buys starts with that guest's Welcome Home hearts")


def test_sale_with_lost_answer():
    world = make_world(6, loss=0.0)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    gold = g1.gold
    world.net.partition(0, 1)
    a = g1.find_animal(1002)
    value = a.sell_value()
    a.stable.deregister(a)
    g1.gold += value
    settle(world, 2000)
    world.start(0)
    world.games[0].feature = Driver(world.games[0])
    world.net.partition(0, 1, False)
    settle(world, 16000)
    new_host = world.games[0].node.fake
    assert new_host.find_animal(1002) is not None
    assert g1.gold == gold, (g1.gold, gold)
    assert g1.find_animal(1002) is not None
    assert any("sale" in n for n in g1.notes), g1.notes
    print("PASS: a sale whose answer is lost is decided by the restarted host's state: gold taken back, animal restored")


def _expire_sale(seed, refuse):
    world = make_world(seed, loss=0.0)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    if refuse:
        host.find_animal(1002).is_incubating = True
    gold = g1.gold
    world.net.block(0, 1)
    a = g1.find_animal(1002)
    value = a.sell_value()
    a.stable.deregister(a)
    g1.gold += value
    world.run(1500)
    assert (host.find_animal(1002) is None) != refuse, "the host decided the sale"
    gnode = world.games[1].node
    rc = gnode.interp.call("__mistrimulti_ranch")
    rids = [k for k in rc["pending"].keys() if rc["pending"][k]["a"] == "sell"]
    assert len(rids) == 1, dict(rc["pending"])
    gnode.interp.call("mistrimulti_ranch_reply", 0, None, G(id=rids[0], kind="ranch_act", lost=False, expired=True, mine=True))
    world.net.block(0, 1, False)
    settle(world, 8000)
    return world, gold, value


def test_sale_with_expired_answer():
    for seed in (6, 7):
        world, gold, value = _expire_sale(seed, refuse=False)
        host, g1, g2 = fakes(world)
        assert g1.gold == gold + value, ("the sale stood on the host: the seller keeps its gold", seed, g1.gold, gold, value)
        assert g1.find_animal(1002) is None and host.find_animal(1002) is None
        assert_same_animals(world, "expired sale")
        assert_clean(world)
    world, gold, value = _expire_sale(8, refuse=True)
    host, g1, g2 = fakes(world)
    assert g1.gold == gold, ("the host kept the cow: the sale's gold goes back once", g1.gold, gold, value)
    assert g1.find_animal(1002) is not None and host.find_animal(1002) is not None
    assert_same_animals(world, "expired refused sale")
    assert_clean(world)
    print("PASS: a sale whose answer expired from the host's cache is decided by the host's state: kept once, or taken back once")


def test_sale_while_cut_off():
    taken_back = 0
    for seed in range(20, 26):
        world = make_world(seed, loss=0.0)
        host, g1, g2 = fakes(world)
        settle(world, 4000)
        gold = g1.gold
        world.net.partition(0, 1)
        world.run(10600 + 230 * (seed - 20))                   # long enough for the guest to count as gone: nothing can be asked
        a = g1.find_animal(1002)
        value = a.sell_value()
        a.stable.deregister(a)
        g1.gold += value
        world.run(700)
        world.net.partition(0, 1, False)
        settle(world, 12000)
        back = g1.find_animal(1002) is not None
        assert back == (host.find_animal(1002) is not None)
        assert g1.gold == gold + (0 if back else value), ("the cow is back and its price too" if back else "the sale stood", seed, g1.gold - gold, value)
        taken_back += back
        assert_same_animals(world, "sale while cut off")
        assert_clean(world)
    print(f"PASS: an animal sold while cut off is sold once, or comes back and its price goes ({taken_back} of 6)")


def test_products_pool():
    world = make_world(7, loss=0.05, jitter=30)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    node = world.games[0].node
    value = G(normal_products=make_list_of([ITEM_EGG, ITEM_EGG]), golden_products=make_list_of([ITEM_MILK]))
    ctx = G(stable=host.buildings[1].stable)
    assert node.hook("mistrimulti_ranch_product_drops", value, ctx) is None
    assert value.normal_products.count() == 0, "the vanilla ground drop must be empty"
    settle(world, 3000)
    at_building(world, 12)
    settle(world, 4000)
    got = [(g.items.get(ITEM_EGG, 0), g.items.get(ITEM_MILK, 0)) for g in (host, g1, g2)]
    assert sorted(got) == [(0, 0), (0, 0), (2, 1)], got
    at_building(world, None)
    node.hook("mistrimulti_ranch_product_drops", G(normal_products=make_list_of([ITEM_EGG]), golden_products=make_list_of([])), ctx)
    node.hook("mistrimulti_ranch_save_guard", G())
    saved = dict(host.files)
    assert "worlds/w/ranch.json" in saved
    world.start(0)
    world.games[0].feature = Driver(world.games[0])
    fresh = world.games[0].node.fake
    fresh.files.update(saved)
    settle(world, 6000)
    at_building(world, 12)
    settle(world, 6000)
    total = sum(g.items.get(ITEM_EGG, 0) for g in (fresh, g1, g2))
    assert total == 3, total
    print("PASS: products: diverted from the ground into the barn pool, collected once by one player, kept across a save")


def use_item(node, item_id, x=0, y=0, rot=0, location=FARM, grid=None):
    fake = node.fake
    proto = fake.protos[item_id]
    item = G(item_id=item_id, prototype=proto, infusion=None)
    result = node.hook("mistrimulti_ranch_use_guard", item)
    if result is False or proto.use != USE_PLACE:
        return result
    ctx = G(grid=grid or fake.grids[location], x=x, y=y, proto=fake.node_protos()[proto.object], stack_count=0, rotation=rot)
    return node.hook("mistrimulti_ranch_place_guard", ctx)


def object_at(fake, x, y, location=FARM):
    grid = fake.grids[location]
    i = grid.try_node_index_for_cell(x, y)
    return grid.node_object_id[i]


def go(world, location):
    for game in world.games.values():
        game.node.interp.builtins["CURRENT_LOCATION_ID"] = location
        game.node.fake.location = location


def _furniture(seed):
    world = make_world(seed, loss=0.1, dup=0.1, jitter=40)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    hold(g1, ITEM_CHAIR, 1)
    assert use_item(world.games[1].node, ITEM_CHAIR, 10, 10) is False, "the guest's own placement must be vetoed"
    assert object_at(g1, 10, 10) is None and g1.items[ITEM_CHAIR] == 1
    settle(world, 4000)
    assert all(object_at(f, 10, 10) == O_CHAIR for f in (host, g1, g2))
    assert g1.items[ITEM_CHAIR] == 0, "charged exactly once"
    hold(g1, ITEM_CHAIR, 1)
    hold(g2, ITEM_LAMP, 1)
    use_item(world.games[1].node, ITEM_CHAIR, 22, 22)
    use_item(world.games[2].node, ITEM_LAMP, 22, 22)
    settle(world, 5000)
    winners = {object_at(f, 22, 22) for f in (host, g1, g2)}
    assert len(winners) == 1 and winners <= {O_CHAIR, O_LAMP}, winners
    left = (g1.items[ITEM_CHAIR], g2.items[ITEM_LAMP])
    assert sorted(left) == [0, 1], left
    assert any("in the way" in n for n in g1.notes + g2.notes), (g1.notes, g2.notes)
    hold(host, ITEM_LAMP, 1)
    assert use_item(world.games[0].node, ITEM_LAMP, 30, 30) is None
    host.grids[FARM].write_node(30, 30, O_LAMP, 0)
    settle(world, 4000)
    assert all(object_at(f, 30, 30) == O_LAMP for f in (g1, g2))
    node = world.games[1].node
    for bad in ({"a": "place", "t": "f", "l": FARM, "x": 12, "y": 12, "o": O_LAMP, "r": 0, "it": ITEM_CHAIR, "inf": ""},
                {"a": "place", "t": "f", "l": FARM, "x": 5000, "y": 12, "o": O_CHAIR, "r": 0, "it": ITEM_CHAIR, "inf": ""},
                {"a": "place", "t": "f", "l": 77, "x": 12, "y": 12, "o": O_CHAIR, "r": 0, "it": ITEM_CHAIR, "inf": ""},
                {"a": "place", "t": "f", "l": FARM, "x": 12, "y": 12, "o": O_BARN, "r": 0, "it": ITEM_CHAIR, "inf": ""}):
        node.call("mistrimulti_event_request", "ranch_act", bad)
    settle(world, 4000)
    assert object_at(host, 12, 12) is None
    world.start(2)
    world.games[2].feature = Driver(world.games[2])
    late = world.games[2].node.fake
    settle(world, 8000)
    assert object_at(late, 10, 10) == O_CHAIR and object_at(late, 30, 30) == O_LAMP and object_at(late, 22, 22) in (O_CHAIR, O_LAMP)
    host.erase(host.grids[FARM], host.grids[FARM].try_node_index_for_cell(10, 10))
    settle(world, 5000)
    assert object_at(g1, 10, 10) is None and object_at(late, 10, 10) is None
    assert_clean(world)


def test_furniture():
    for seed in range(50, 55):
        _furniture(seed)
    print("PASS: furniture: vetoed locally, one winner per tile, paid once, host placements shared, late joiner gets the ledger")


def barn_at(fake, dyn=11):
    return fake.dynamic[dyn + fake.shift]


def object_in(fake, x, y, dyn=11):
    grid = barn_at(fake, dyn)
    return grid.node_object_id[grid.try_node_index_for_cell(x, y)]


def _inside(seed):
    world = make_world(seed, loss=0.1, dup=0.1, jitter=40)
    host, g1, g2 = fakes(world)
    n1, n2 = world.games[1].node, world.games[2].node
    settle(world, 4000)
    assert barn_at(g1) is not barn_at(host) and barn_at(g1)["dyn_index"] != barn_at(host)["dyn_index"], "the games must number the barn differently"
    at_building(world, 11)
    hold(g1, ITEM_LAMP, 1)
    assert use_item(n1, ITEM_LAMP, 4, 4, grid=barn_at(g1)) is False
    assert object_in(g1, 4, 4) is None and g1.items[ITEM_LAMP] == 1
    settle(world, 4000)
    assert all(object_in(f, 4, 4) == O_LAMP for f in (host, g1, g2)), [object_in(f, 4, 4) for f in (host, g1, g2)]
    assert g1.items[ITEM_LAMP] == 0, "charged exactly once"
    assert object_at(host, 4, 4) is None, "the lamp must not appear on the farm"
    hold(g1, ITEM_CHAIR, 1)
    use_item(n1, ITEM_CHAIR, 6, 6, grid=barn_at(g1))
    settle(world, 3000)
    assert object_in(host, 6, 6) is None and g1.items[ITEM_CHAIR] == 1
    hold(g1, ITEM_LAMP, 1)
    hold(g2, ITEM_LAMP, 1)
    use_item(n1, ITEM_LAMP, 8, 8, grid=barn_at(g1))
    use_item(n2, ITEM_LAMP, 8, 8, grid=barn_at(g2))
    settle(world, 5000)
    assert all(object_in(f, 8, 8) == O_LAMP for f in (host, g1, g2))
    assert sorted((g1.items[ITEM_LAMP], g2.items[ITEM_LAMP])) == [0, 1]
    hold(host, ITEM_LAMP, 1)
    assert use_item(world.games[0].node, ITEM_LAMP, 2, 2, grid=barn_at(host)) is None
    barn_at(host).write_node(2, 2, O_LAMP, 0)
    settle(world, 4000)
    assert all(object_in(f, 2, 2) == O_LAMP for f in (g1, g2))
    other = world.games[2]
    other.node.interp.builtins["GRID"] = G(dyn_index=None)
    other.node.interp.builtins["CURRENT_LOCATION_ID"] = FARM
    g2.location = FARM
    settle(world, 2000)
    base = {"a": "place", "t": "f", "x": 6, "y": 2, "o": O_LAMP, "r": 0, "it": ITEM_LAMP, "inf": ""}
    n2.call("mistrimulti_event_request", "ranch_act", dict(base, l="b72_52"))
    n2.call("mistrimulti_event_request", "ranch_act", dict(base, l="b100_52"))
    for bad in ("b1_1", "b72_52 ", "b72_52" + "9" * 30, "", "x72_52", 77, -1, 2.5, ["b72_52"], {"a": 1}, True, None, BARN):
        n1.call("mistrimulti_event_request", "ranch_act", dict(base, l=bad))
    settle(world, 4000)
    assert object_in(host, 6, 2) is None and object_at(host, 6, 2) is None and object_in(host, 6, 2, 12) is None
    world.start(2)
    world.games[2].feature = Driver(world.games[2])
    late = world.games[2].node.fake
    settle(world, 8000)
    assert [object_in(late, x, y) for x, y in ((4, 4), (8, 8), (2, 2))] == [O_LAMP] * 3, [object_in(late, x, y) for x, y in ((4, 4), (8, 8), (2, 2))]
    host.erase(barn_at(host), barn_at(host).try_node_index_for_cell(4, 4))
    settle(world, 5000)
    assert object_in(g1, 4, 4) is None and object_in(late, 4, 4) is None and object_in(g1, 8, 8) == O_LAMP
    assert_clean(world)


def test_furniture_inside_buildings():
    for seed in range(70, 73):
        _inside(seed)
    print("PASS: furniture inside a barn: vetoed, decided by the host, paid once, shared under each game's own grid number, "
          "room and name checked, late joiner gets it")


def test_blueprint_and_building():
    world = make_world(9, loss=0.1, jitter=40)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    for f in (host, g1, g2):
        f.cell = G(x=25, y=25)
    hold(g1, ITEM_BP, 1)
    assert use_item(world.games[1].node, ITEM_BP) is False
    settle(world, 4000)
    assert all(object_at(f, 24, 24) is not None for f in (host, g1, g2))
    assert g1.items[ITEM_BP] == 0
    hold(g2, ITEM_BP, 1)
    use_item(world.games[2].node, ITEM_BP)
    settle(world, 3000)
    assert g2.items[ITEM_BP] == 1
    host.remove_blueprint(host.grids[FARM], 24, 24, 0)
    node = host.grids[FARM].write_node(24, 24, O_BARN, 0)
    node.name = "Big Barn"
    settle(world, 5000)
    for f in (g1, g2):
        assert any(b.top_left_x == 24 and b.top_left_y == 24 and b.name == "Big Barn" for b in f.buildings), [b.name for b in f.buildings]
        assert object_at(f, 25, 25) == O_BARN
    animal = host.make_animal(CHICKEN, "white", 0)
    animal.idx, animal.name = 3001, "Newcomer"
    host.buildings[-1].stable.register(animal)
    settle(world, 4000)
    assert g1.find_animal(3001) is not None and g2.find_animal(3001).name == "Newcomer"
    assert_clean(world)
    print("PASS: blueprints and buildings: placed through the host, paid once, finished buildings appear and hold animals")


def site_box(fake, x, y):
    grid = fake.grids[FARM]
    return grid.node_parent[grid.try_node_index_for_cell(x, y)]


def test_site_materials_thrown_out_once():
    world = make_world(9, loss=0.1, jitter=40)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    for f in (host, g1, g2):
        f.cell = G(x=25, y=25)
    hold(g1, ITEM_BP, 1)
    use_item(world.games[1].node, ITEM_BP)
    settle(world, 4000)
    for f in (g2, host):
        f.cell = G(x=41, y=21)
    hold(g2, ITEM_BP, 1)
    use_item(world.games[2].node, ITEM_BP)
    settle(world, 4000)
    for f in (host, g1, g2):
        for x, y in ((24, 24), (40, 20)):
            assert site_box(f, x, y).get("blueprint_id") == 0, (x, y)
            site_box(f, x, y).contents[ITEM_HAY] = 5
    host.remove_blueprint(host.grids[FARM], 24, 24, 0)
    node = host.grids[FARM].write_node(24, 24, O_BARN, 0)
    node.name = "Big Barn"
    settle(world, 5000)
    assert host.spilled == {ITEM_HAY: 5}, host.spilled
    for f in (g1, g2):
        assert object_at(f, 25, 25) == O_BARN
        assert f.spilled == {}, f"a guest's copy of the turn-in box was thrown out again: {f.spilled}"
    host.remove_blueprint(host.grids[FARM], 40, 20, 0)
    settle(world, 5000)
    assert host.spilled == {ITEM_HAY: 10}, host.spilled
    for f in (g1, g2):
        assert object_at(f, 41, 21) is None, "the site the host took away still stands on a guest"
        assert f.spilled == {}, f"a guest's copy of the turn-in box was thrown out again: {f.spilled}"
    assert_clean(world)
    print("PASS: a finished or removed building site throws its turn-in box out once, in the host's game")


def test_site_from_the_save_removed_by_the_host():
    world = make_world(10, loss=0.1, jitter=40)
    host, g1, g2 = fakes(world)
    for f in (host, g1, g2):
        f.write_blueprint(f.grids[FARM], 40, 20, 0, "item7")
    world.net.partition(0, 2)
    settle(world, 3000)
    table = G(object_id=O_TABLE, top_left_x=42, top_left_y=22, parent_grid=host.grids[FARM], blueprint_id=0,
              blueprint_top_left_x=40, blueprint_top_left_y=20)
    assert world.games[0].node.hook("mistrimulti_ranch_object_interact", table) is None, "the host's own menu must open"
    settle(world, 4000)
    host.remove_blueprint(host.grids[FARM], 40, 20, 0)
    settle(world, 5000)
    assert object_at(host, 41, 21) is None
    assert object_at(g1, 41, 21) is None, "the site the host removed still stands on a guest"
    world.net.partition(0, 2, False)
    world.start(2)
    world.games[2].feature = Driver(world.games[2])
    late = world.games[2].node.fake
    late.write_blueprint(late.grids[FARM], 40, 20, 0, "item7")
    settle(world, 10000)
    assert object_at(late, 41, 21) is None, "the site the host removed still stands on a game that joined later"
    assert_clean(world)
    print("PASS: a building site from the save that the host removes goes from every game, also one that joins later")


def test_building_removed_and_name_plate():
    world = make_world(9, loss=0.1, jitter=40)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    assert press(world.games[1].node, "misc_local/name_plate", G()) is False
    assert press(world.games[0].node, "misc_local/name_plate", G()) is None
    node = host.grids[FARM].write_node(24, 24, O_BARN, 0)
    node.name = "Shed"
    settle(world, 5000)
    assert all(any(b.top_left_x == 24 for b in f.buildings) for f in (g1, g2))
    gold = (g1.gold, g2.gold)
    at_building(world, None)
    inside = next(b for b in g2.buildings if b.top_left_x == 24)
    world.games[2].node.interp.builtins["GRID"] = G(dyn_index=inside.dyn_index)
    host.erase_by_parent(host.grids[FARM], node)
    settle(world, 5000)
    assert not any(b.top_left_x == 24 for b in g1.buildings), "the removed building still stands on the guest"
    assert any(b.top_left_x == 24 for b in g2.buildings), "taken down around the player inside it"
    at_building(world, None)
    settle(world, 2000)
    assert not any(b.top_left_x == 24 for b in g2.buildings)
    node = host.grids[FARM].write_node(24, 24, O_BARN, 0)
    node.name = "Shed II"
    settle(world, 5000)
    for f in (g1, g2):
        assert [b.name for b in f.buildings if b.top_left_x == 24] == ["Shed II"]
    assert (g1.gold, g2.gold) == gold
    assert_clean(world)
    print("PASS: a building the host removes goes from every game (not around a player inside) and may be built again; "
          "guests cannot use the name plate")


def _decor(seed):
    world = make_world(seed, loss=0.1, jitter=40)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    go(world, HOME)
    hold(g1, ITEM_FLOOR_A, 1)
    assert use_item(world.games[1].node, ITEM_FLOOR_A) is False
    settle(world, 4000)
    for f in (host, g1, g2):
        assert f.decor.floorings["home"].flooring == "oak", f.decor.floorings["home"].flooring
    assert g1.items[ITEM_FLOOR_A] == 0
    hold(g2, ITEM_FLOOR_B, 1)
    use_item(world.games[2].node, ITEM_FLOOR_B)
    hold(g2, ITEM_WALL_A, 1)
    use_item(world.games[2].node, ITEM_WALL_A)
    settle(world, 5000)
    assert host.decor.floorings["home"].flooring == "slate" and g1.decor.floorings["home"].flooring == "slate"
    assert g2.items[ITEM_FLOOR_B] == 0 and g2.items[ITEM_FLOOR_A] == 1, "the old floor comes back to the player who replaced it"
    assert host.decor.wallpapers["home"].wallpaper == "default_v1"
    go(world, FARM)
    hold(g1, ITEM_WALL_A, 1)
    assert use_item(world.games[1].node, ITEM_WALL_A) is None
    assert_clean(world)


def test_decor():
    for seed in range(60, 64):
        _decor(seed)
    print("PASS: decor: floors and wallpapers are applied by the host, paid once, the replaced floor comes back")


def test_decor_keeps_its_infusion():
    world = make_world(66, loss=0.1, jitter=40)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    go(world, HOME)
    hold(g1, ITEM_FLOOR_A, 1)
    quality = G(item_id=ITEM_FLOOR_A, prototype=g1.protos[ITEM_FLOOR_A], infusion="inf:quality")
    assert world.games[1].node.hook("mistrimulti_ranch_use_guard", quality) is False
    settle(world, 4000)
    assert host.decor.floorings["home"].flooring == "oak" and g1.items[ITEM_FLOOR_A] == 0
    assert host.decor.floorings["home"].infusion == "inf:quality", "the floor a guest laid lost its infusion in the host's house"
    hold(g2, ITEM_FLOOR_B, 1)
    use_item(world.games[2].node, ITEM_FLOOR_B)
    settle(world, 4000)
    assert host.decor.floorings["home"].flooring == "slate" and g2.items[ITEM_FLOOR_A] == 1
    assert (ITEM_FLOOR_A, "inf:quality") in g2.given, f"the floor taken up came back without its infusion: {g2.given}"
    host.decor.apply_wallpaper("stripe", "mold_a", True, "inf:quality")
    settle(world, 3000)
    hold(g1, ITEM_WALL_B, 1)
    use_item(world.games[1].node, ITEM_WALL_B)
    settle(world, 4000)
    assert host.decor.wallpapers["home"].wallpaper == "dots"
    assert (ITEM_WALL_A, "inf:quality") in g1.given, f"the wallpaper taken down came back without its infusion: {g1.given}"
    assert_clean(world)
    print("PASS: floors and wallpapers keep their infusion when a guest puts them up or takes them down")


def _machine(seed):
    world = make_world(seed, loss=0.1, dup=0.1, jitter=40)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    machine = host.factories.data[0]
    machine.production_request, machine.production_tier, machine.day_count = ITEM_APPLE, 0, 0
    settle(world, 4000)
    assert g1.factories.data[0].production_request == ITEM_APPLE
    hold(g1, ITEM_APPLE, 1)
    hold(g2, ITEM_APPLE, 1)
    for n in (1, 2):
        node = world.games[n].node
        assert press(node, "misc_local/give_item", G(node=node.fake.factories.data[0])) is False
    settle(world, 5000)
    assert machine.production_request is None
    paid = sorted([g1.items[ITEM_APPLE], g2.items[ITEM_APPLE]])
    assert paid == [0, 1], paid
    eggs = g1.items.get(ITEM_EGG, 0) + g2.items.get(ITEM_EGG, 0)
    assert eggs == 1, "the reward goes to one player, once"
    assert g1.factories.data[0].production_request is None
    assert_clean(world)


def test_machine():
    for seed in range(30, 35):
        _machine(seed)
    print("PASS: machines: the request is state of the host, the reward is paid to one player once")


def test_many_machines():
    spots = [(2 + 4 * (i % 12), 2 + 4 * (i // 12)) for i in range(48)]
    world = make_world(45, guests=1, plan=dict(PLAN, factories=spots), loss=0.05, jitter=30)
    host, g1 = fakes(world)
    settle(world, 4000)
    assert len(host.factories.data) == len(g1.factories.data) == 48
    for machine in host.factories.data:
        machine.production_request, machine.production_tier, machine.day_count = ITEM_APPLE, 0, 2
    settle(world, 6000)
    wrong = [i for i, m in enumerate(g1.factories.data) if (m.production_request, m.day_count) != (ITEM_APPLE, 2)]
    assert not wrong, f"machines the guest never heard about: {wrong}"
    assert_clean(world)
    print("PASS: a farm with 48 machines: the guest has the host's request for every one")


def test_villager_gift_while_unsynced():
    world = make_world(44, guests=1)
    node = world.games[1].node
    node.call("__mistrimulti_ranch")["synced"] = False
    hold(node.fake, ITEM_APPLE, 1)
    assert press(node, "misc_local/give_item", G(me=G(), npc_id=0)) is None, "a gift to a villager is not the ranch's"
    assert press(node, "misc_local/give_item", G(node=node.fake.factories.data[0])) is False, "a machine still waits for the host"
    print("PASS: a guest's gift to a villager does not wait for the ranch sync")


def test_tesserae_tree_pays_once():
    world = make_world(46)
    games = fakes(world)
    trees = [f.write_node(f.grids[FARM], 6, 6, O_TESSERAE, 0) for f in games]
    for tree in trees:
        tree.renderer = G(top_sheet_renderer=G(animation=None))
    for game in world.games.values():
        game.node.interp.builtins.update({"spr_object_tesserae_tree_main_stage1": 1, "instance_exists": lambda i: True})
    settle(world, 4000)
    shaken = [0, 0, 0]

    def shake(slot):
        # the game's interact(): a ripe tree drops its coins into the player's game
        node = world.games[slot].node

        def interact(tree):
            if node.hook("mistrimulti_ranch_object_interact", tree) is None and tree.day_count >= 3:
                tree.day_count = 0
                shaken[slot] += 1

        node.interp.builtins.update({"interact": interact, "can_interact": lambda tree: tree.day_count >= 3})
        interact(trees[slot])

    for tree in trees:
        tree.day_count = 3
    shake(1)
    shake(2)
    settle(world, 5000)
    assert sorted(shaken) == [0, 0, 1], f"two guests at once: {shaken}"
    shake(0)
    settle(world, 2000)
    assert shaken[0] == 0, f"the host after a guest: {shaken}"
    for tree in trees:
        tree.day_count = 3
    shaken[:] = [0, 0, 0]
    shake(0)
    settle(world, 2000)
    shake(1)
    settle(world, 5000)
    assert shaken == [1, 0, 0], f"a guest after the host: {shaken}"
    assert [t.day_count for t in trees] == [0, 0, 0], "a tree still looks ripe to somebody"
    assert_clean(world)
    print("PASS: the Tesserae tree: its coins go to one player, once")


def test_machine_inside_a_building():
    for seed in range(36, 39):
        world = make_world(seed, loss=0.1, dup=0.1, jitter=40)
        host, g1, g2 = fakes(world)
        for f in (host, g1, g2):
            f.write_node(barn_at(f), 6, 6, O_APIARY, 0)
        settle(world, 4000)
        assert all(len(f.factories.data) == 2 for f in (host, g1, g2))
        machine = host.factories.data[1]
        machine.production_request, machine.production_tier, machine.day_count = ITEM_APPLE, 0, 0
        settle(world, 4000)
        assert g1.factories.data[1].production_request == ITEM_APPLE and g2.factories.data[1].production_request == ITEM_APPLE
        assert host.factories.data[0].production_request is None, "the farm's machine must not follow the barn's"
        at_building(world, 11)
        hold(g1, ITEM_APPLE, 1)
        hold(g2, ITEM_APPLE, 1)
        for n in (1, 2):
            node = world.games[n].node
            assert press(node, "misc_local/give_item", G(node=node.fake.factories.data[1])) is False
        settle(world, 5000)
        assert machine.production_request is None and g1.factories.data[1].production_request is None
        assert sorted([g1.items[ITEM_APPLE], g2.items[ITEM_APPLE]]) == [0, 1]
        assert g1.items.get(ITEM_EGG, 0) + g2.items.get(ITEM_EGG, 0) == 1, "the reward goes to one player, once"
        machine.production_request, machine.production_tier = ITEM_APPLE, 0
        settle(world, 3000)
        at_building(world, None)
        hold(g1, ITEM_APPLE, 1)
        node = world.games[1].node
        press(node, "misc_local/give_item", G(node=g1.factories.data[1]))
        settle(world, 4000)
        assert machine.production_request == ITEM_APPLE and g1.items[ITEM_APPLE] == 1
        assert_clean(world)
    print("PASS: machines inside a barn: the request is host state, the reward is paid once, a player outside is refused")


def test_expansion_and_house():
    world = make_world(12, plan=dict(PLAN, gold=5000), loss=0.1, jitter=40)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    host.expand_farm()
    host.decor.apply_house_upgrade(None, 1)
    settle(world, 4000)
    assert g1.expanded is False, "applied while the player stands on the farm"
    go(world, TOWN_LOCATION)
    settle(world, 3000)
    assert g1.expanded and g2.expanded and g1.decor.size_upgrade == 1 and g2.decor.size_upgrade == 1
    gold = g1.gold
    g1.gold -= 800
    g1.decor.apply_house_upgrade(None, 2)
    settle(world, 4000)
    assert host.decor.size_upgrade == 2 and g2.decor.size_upgrade == 2 and g1.gold == gold - 800
    before = (g1.gold, g2.gold)
    for g in (g1, g2):
        g.gold -= 1200
        g.decor.apply_house_upgrade(None, 3)
    settle(world, 5000)
    assert host.decor.size_upgrade == 3
    refunds = sorted([g1.gold - (before[0] - 1200), g2.gold - (before[1] - 1200)])
    assert refunds == [0, 1200], refunds
    assert_clean(world)
    print("PASS: farm expansion and house upgrades: host-arbitrated, deferred while in the room, refunded once on a race")


def place_one(world, slot, location):
    game = world.games[slot]
    game.node.interp.builtins["CURRENT_LOCATION_ID"] = location
    game.node.fake.location = location


def test_house_upgrade_bought_while_the_host_is_inside():
    world = make_world(21, plan=dict(PLAN, gold=5000), loss=0.1, jitter=40)
    host, g1, g2 = fakes(world)
    go(world, TOWN_LOCATION)
    place_one(world, 0, HOME)
    settle(world, 4000)
    calls = []
    real = host.decor.apply_house_upgrade
    host.decor.apply_house_upgrade = lambda grid, size: (calls.append((host.location, size)), real(grid, size))[1]
    before = (g1.gold, g2.gold)
    for g in (g1, g2):
        g.gold -= 500
        g.decor.apply_house_upgrade(None, 1)
    settle(world, 5000)
    assert not any(where == HOME for where, _ in calls), f"the host's house was rebuilt with the host inside: {calls}"
    refunds = sorted([g1.gold - (before[0] - 500), g2.gold - (before[1] - 500)])
    assert refunds == [0, 500], f"one upgrade, paid once: {refunds}"
    place_one(world, 0, TOWN_LOCATION)
    settle(world, 3000)
    assert host.decor.size_upgrade == 1 and calls == [(TOWN_LOCATION, 1)], calls
    assert g1.decor.size_upgrade == 1 and g2.decor.size_upgrade == 1
    g1.gold -= 800
    g1.decor.apply_house_upgrade(None, 2)
    place_one(world, 0, HOME)
    settle(world, 4000)
    world.games[0].node.hook("mistrimulti_ranch_save_guard", G())
    assert host.decor.size_upgrade == 2
    assert_clean(world)
    print("PASS: a house upgrade a guest buys while the host is inside is made when the host leaves (or saves); guests see it at once")


def test_expansion_bought_while_the_host_is_on_the_farm():
    world = make_world(22, loss=0.1, jitter=40)
    host, g1, g2 = fakes(world)
    go(world, TOWN_LOCATION)
    place_one(world, 0, FARM)
    settle(world, 4000)
    camera = world.games[0].node.interp.builtins["CAMERA"]
    g1.items[ITEM_HAY] = 3
    g1.gold -= 700
    g1.items[ITEM_HAY] -= 3
    g1.expand_farm()
    settle(world, 5000)
    assert host.expanded and g2.expanded
    assert camera.room_view_bound_width == 2400, "the host's view still stops at the old edge of the farm"
    assert world.games[1].node.interp.builtins["CAMERA"].room_view_bound_width == 1504, "a guest in town keeps its camera"
    assert_clean(world)
    print("PASS: a farm expansion a guest buys while the host is on the farm widens the host's view")


def test_house_variant_bought_while_the_host_publishes():
    world = make_world(20, plan=dict(PLAN, gold=5000), latency=250)
    host, g1, g2 = fakes(world)
    host.decor.upper_floor, host.decor.size_upgrade = True, 3
    go(world, TOWN_LOCATION)
    settle(world, 4000)
    node = world.games[1].node
    gold = g1.gold
    g1.gold -= 300
    g1.decor.variant = 4
    for _ in range(200):
        settle(world, 20)
        if "world:hv" in node.interp.call("__mistrimulti_ranch")["inflight"]:
            break
    host.pet_state.heart_points += 1
    for _ in range(8):
        settle(world, 2000)
        assert g1.decor.variant == 4, "the bought house was taken back"
    assert [f.decor.variant for f in (host, g1, g2)] == [4, 4, 4]
    assert g1.gold == gold - 300
    assert_clean(world)
    print("PASS: a house style bought while the host publishes its world record stays, and is paid once")


def _expansion_race(seed):
    world = make_world(seed, loss=0.1, jitter=40)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    go(world, TOWN_LOCATION)
    for g in (g1, g2):
        g.items[ITEM_HAY] = 3
    for g in (g1, g2):
        g.gold -= 700
        g.items[ITEM_HAY] -= 3
        g.expand_farm()
    settle(world, 6000)
    assert host.expanded
    kept = sorted([(g1.gold, g1.items[ITEM_HAY]), (g2.gold, g2.items[ITEM_HAY])])
    assert kept == [(300, 0), (1000, 3)], kept
    assert_clean(world)


def test_expansion_race():
    for seed in range(40, 46):
        _expansion_race(seed)
    print("PASS: farm expansion bought twice at once: accepted once, the second buyer is refunded exactly once")


TOWN_LOCATION = 2


def test_hostile_input():
    world = make_world(13, loss=0.0)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    before = animals(host)
    node = world.games[1].node
    huge = "x" * 5000
    payloads = [{}, {"a": 5}, {"a": "nope"}, {"a": "pet"}, {"a": "pet", "i": "1001"}, {"a": "pet", "i": 1e12}, {"a": "pet", "i": 1.5},
                {"a": "feed", "i": 1001, "it": 99999}, {"a": "feed", "i": 1001, "it": -1}, {"a": "feed", "i": 1001},
                {"a": "treat", "i": 1001, "it": ITEM_APPLE}, {"a": "manger", "b": {}, "sd": 0, "it": ITEM_HAY},
                {"a": "manger", "b": "72:52", "sd": 7, "it": ITEM_HAY},
                {"a": "adopt", "k": 99, "v": "red", "s": 0, "n": "x", "b": "72:52"},
                {"a": "adopt", "k": COW, "v": "nonexistent", "s": 0, "n": "x", "b": "72:52"},
                {"a": "adopt", "k": COW, "v": "gold", "s": 0, "n": "x", "b": "72:52"},
                {"a": "adopt", "k": COW, "v": "red", "s": 0, "n": huge, "b": "72:52"},
                {"a": "adopt", "k": CHICKEN, "v": "white", "s": 0, "n": "wrong size", "b": "72:52"},
                {"a": "sell", "i": 5555}, {"a": "sell", "i": -1}, {"a": "rename", "i": 1001, "n": ""}, {"a": "rename", "i": 1001, "n": huge},
                {"a": "move", "i": 1001, "b": "no:where"}, {"a": "collect", "b": "72:52"}, {"a": "collect", "b": 5},
                {"a": "place", "t": "zz", "l": FARM, "it": ITEM_CHAIR}, {"a": "place", "t": "fl", "l": FARM, "it": ITEM_FLOOR_A},
                {"a": "place", "t": "b", "l": FARM, "x": 3, "y": 3, "bp": 99, "it": ITEM_BP},
                {"a": "fgive", "l": FARM, "x": 20, "y": 20, "it": ITEM_APPLE}, {"a": "fgive", "l": FARM, "x": 0, "y": 0, "it": ITEM_APPLE},
                {"a": "world", "w": "hu", "v": 3}, {"a": "world", "w": "hv", "v": 4}, {"a": "world", "w": "??"},
                {"a": ["pet"]}, {"a": "pet", "i": [1001]}, {"a": "pet", "i": {"x": 1}}]
    for payload in payloads:
        assert node.call("mistrimulti_event_request", "ranch_act", payload) is not None
        settle(world, 400)
    settle(world, 3000)
    assert animals(host) == before, "a hostile request changed the barns"
    assert host.decor.size_upgrade == 0 and object_at(host, 12, 12) is None
    assert not any("failed" in w for w in world.games[0].warnings), world.games[0].warnings
    guest = world.games[2].node
    ctx = G(kind="x", seq=1, to=-1)
    good = guest.interp.call("__mistrimulti_ranch_stable_record", guest.interp.call("__mistrimulti_ranch"), g2.buildings[0])
    for bad in (None, 5, "x", G(), G(b="72:52"), A([1]), G(b="72:52", an=A([G(i=-5)]), fe=A(), mg=A([A()]), pl=A()),
                G(b="72:52", an=A([G(i=1, k=99, v="a", s=0)]), fe=A(), mg=A([A()]), pl=A()),
                G(b="72:52", an=A(), fe=A(), mg=A([A([9999])]), pl=A())):
        guest.hook("mistrimulti_ranch_stable_event", 0, bad, ctx)
        guest.hook("mistrimulti_ranch_world_event", 0, bad, ctx)
        guest.hook("mistrimulti_ranch_struct_event", 0, bad, ctx)
    world_rec = gml.from_json(json.loads(gml.to_json(guest.interp.call("__mistrimulti_ranch_world_record"))))
    world_rec["pet"] = G()
    guest.hook("mistrimulti_ranch_world_event", 0, world_rec, ctx)
    assert not any("could not" in w for w in world.games[2].warnings), world.games[2].warnings
    forged = gml.from_json(json.loads(gml.to_json(good)))
    forged["an"] = A()
    guest.hook("mistrimulti_ranch_stable_event", 1, forged, ctx)
    guest.hook("mistrimulti_ranch_stable_blob", 0, "{not json", None)
    assert animals(g2) == before
    assert any("rejected" in w for w in world.games[2].warnings), "bad state should be reported, not silently applied"
    for game in world.games.values():
        assert game.node.call("mistrimulti_events_debug")["errors"] == 0
        assert not any("failed" in w for w in game.warnings), game.warnings
    print("PASS: hostile input: malformed and forbidden requests change nothing; bad or forged state is ignored; no exceptions")


def test_host_restart_structures():
    world = make_world(18, loss=0.05, jitter=30)
    host, g1, g2 = fakes(world)
    settle(world, 3000)
    hold(g1, ITEM_CHAIR, 1)
    use_item(world.games[1].node, ITEM_CHAIR, 10, 10)
    hold(host, ITEM_LAMP, 1)
    use_item(world.games[0].node, ITEM_LAMP, 30, 30)
    host.grids[FARM].write_node(30, 30, O_LAMP, 0)
    host.find_animal(1001).heart_points = 222
    settle(world, 5000)
    assert object_at(g2, 10, 10) == O_CHAIR and object_at(g2, 30, 30) == O_LAMP and g2.find_animal(1001).heart_points == 222
    world.start(0)
    world.games[0].feature = Driver(world.games[0])
    settle(world, 15000)
    new_host = world.games[0].node.fake
    assert object_at(new_host, 10, 10) is None and object_at(g1, 10, 10) is None and object_at(g2, 30, 30) is None
    assert g2.find_animal(1001).heart_points == 0 and new_host.find_animal(1001).heart_points == 0
    debug = world.games[2].node.call("mistrimulti_ranch_debug")
    assert debug["synced"] is True
    hold(g2, ITEM_CHAIR, 1)
    use_item(world.games[2].node, ITEM_CHAIR, 12, 12)
    settle(world, 4000)
    assert object_at(new_host, 12, 12) == O_CHAIR and object_at(g1, 12, 12) == O_CHAIR and g2.items[ITEM_CHAIR] == 0
    print("PASS: host restart: placements of the lost session are taken back on the guests, the new session works")


def test_room_rules():
    world = make_world(17, loss=0.0)
    host, g1, g2 = fakes(world)
    settle(world, 3000)
    node = world.games[1].node
    ask = lambda payload: node.call("mistrimulti_event_request", "ranch_act", payload)
    ask({"a": "manger", "b": "72:52", "sd": 0, "it": ITEM_HAY})
    ask({"a": "place", "t": "fl", "l": HOME, "it": ITEM_FLOOR_A})
    ask({"a": "collect", "b": "72:52"})
    host_node = world.games[0].node
    host_node.hook("mistrimulti_ranch_product_drops", G(normal_products=make_list_of([ITEM_EGG]), golden_products=make_list_of([])),
                   G(stable=host.buildings[0].stable))
    settle(world, 3000)
    ask({"a": "collect", "b": "72:52"})
    settle(world, 3000)
    assert all(slot is None for slot in host.buildings[0].stable.inventory)
    assert host.decor.floorings["home"].flooring == "default_v1"
    assert g1.items.get(ITEM_EGG, 0) == 0
    node.interp.builtins["GRID"] = g1.dynamic[11 + g1.shift]
    node.interp.builtins["CURRENT_LOCATION_ID"] = BARN
    g1.location = BARN
    settle(world, 4000)
    assert g1.items.get(ITEM_EGG, 0) == 1, g1.items
    print("PASS: room rules: barn and house requests are accepted only from a player who is in that room")


def test_solo_and_hooks():
    world = make_world(14, guests=1)
    host, g1 = fakes(world)
    settle(world, 3000)
    host_node, guest_node = world.games[0].node, world.games[1].node
    assert host_node.hook("mistrimulti_ranch_production_gate", True, G()) is None
    assert guest_node.hook("mistrimulti_ranch_production_gate", True, G()) is False
    assert host_node.hook("mistrimulti_ranch_new_day", G()) is None
    for node in (host_node, guest_node):
        node.rt["enabled"] = False
    assert guest_node.hook("mistrimulti_ranch_production_gate", True, G()) is None
    hold(g1, ITEM_APPLE, 1)
    assert feed_press(guest_node, 1001) is None
    assert use_item(guest_node, ITEM_CHAIR, 4, 4) is None
    assert guest_node.hook("mistrimulti_ranch_object_interact", G(object_id=O_TABLE)) is None
    for node in (host_node, guest_node):
        node.rt["enabled"] = True
    assert guest_node.hook("mistrimulti_ranch_object_interact", G(object_id=O_TABLE)) is True
    assert guest_node.hook("mistrimulti_ranch_object_interact", G(object_id=O_CHAIR)) is None
    assert host_node.hook("mistrimulti_ranch_object_interact", G(object_id=O_TABLE)) is None
    print("PASS: hooks: guests skip the day-change production, the single-player game is untouched, the building table is host-only")


def test_guest_away_and_back():
    world = make_world(15, loss=0.05, jitter=30)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    world.net.partition(0, 1)
    host.find_animal(1001).heart_points = 321
    host.find_animal(1001).name = "Away"
    hold(host, ITEM_CHAIR, 1)
    host.grids[FARM].write_node(40, 30, O_CHAIR, 0)
    settle(world, 14000)
    world.net.partition(0, 1, False)
    settle(world, 12000)
    assert g1.find_animal(1001).name == "Away" and g1.find_animal(1001).heart_points == 321
    assert_same_animals(world, "after the guest returned")
    assert_clean(world)
    print("PASS: a guest that was away comes back to the host's current state")


def test_pet_during_an_outage():
    for seed in (31, 32, 33):
        world = make_world(seed, loss=0.05, jitter=30)
        host, g1, g2 = fakes(world)
        settle(world, 4000)
        world.net.partition(0, 1)
        settle(world, 1000)
        a = g1.find_animal(1002)
        a.has_been_pat = True
        a.heart_points += 4
        settle(world, 14000)
        world.net.partition(0, 1, False)
        settle(world, 15000)
        assert host.find_animal(1002).has_been_pat is True and host.find_animal(1002).heart_points == 4, (
            seed, host.find_animal(1002).has_been_pat, host.find_animal(1002).heart_points)
        assert_same_animals(world, "pet during an outage")
        assert_clean(world)
    world = make_world(34, loss=0.05, jitter=30)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    hnode = world.games[0].node
    real = hnode.interp.functions["__mistrimulti_ranch_do_pet"]
    refused = []

    def counted_out(rc, d):
        if len(refused) < 3:
            refused.append(d)
            return gml.GStruct(ok=False, why="not_in_world")
        return real(rc, d)
    hnode.interp.functions["__mistrimulti_ranch_do_pet"] = counted_out
    world.net.partition(0, 1)
    settle(world, 1000)
    a = g1.find_animal(2001)
    a.has_been_pat = True
    a.heart_points += 4
    settle(world, 14000)
    world.net.partition(0, 1, False)
    settle(world, 15000)
    assert len(refused) == 3, refused
    assert host.find_animal(2001).has_been_pat is True and host.find_animal(2001).heart_points == 4
    assert g1.find_animal(2001).has_been_pat is True
    assert_same_animals(world, "pet refused while counted out")
    assert_clean(world)
    world = make_world(35, loss=0.05, jitter=30)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    gnode = world.games[1].node
    real_watch = gnode.interp.functions["__mistrimulti_ranch_watch_animals"]
    real_upsert = gnode.interp.functions["__mistrimulti_ranch_upsert"]
    state = {"blind": True, "records": 0}

    def watch(rc):
        if not state["blind"]:
            return real_watch(rc)

    def upsert(rc, b, rec):
        out = real_upsert(rc, b, rec)
        if state["healed"] and rec["i"] == 1001:
            state["records"] += 1
            state["blind"] = False
        return out
    state["healed"] = False
    gnode.interp.functions["__mistrimulti_ranch_watch_animals"] = watch
    gnode.interp.functions["__mistrimulti_ranch_upsert"] = upsert
    world.net.partition(0, 1)
    settle(world, 1000)
    a = g1.find_animal(1001)
    a.has_been_pat = True
    a.heart_points += 4
    settle(world, 14000)
    state["healed"] = True
    host_rec_pusher = world.games[0].node.interp.functions.get("__mistrimulti_ranch_want_snapshot")
    world.net.partition(0, 1, False)
    if host_rec_pusher:
        host_rec_pusher(world.games[0].node.interp.call("__mistrimulti_ranch"), 1)
    settle(world, 15000)
    assert state["records"] >= 1, state
    assert g1.find_animal(1001).has_been_pat is True, "the guest's own pet was wiped by the host's record"
    assert host.find_animal(1001).has_been_pat is True and host.find_animal(1001).heart_points == 4, (
        host.find_animal(1001).has_been_pat, host.find_animal(1001).heart_points)
    assert_same_animals(world, "pet never asked during an outage")
    assert_clean(world)
    world = make_world(36, loss=0.05, jitter=30)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    gnode = world.games[1].node
    rt = gnode.rt
    world.net.partition(0, 1)
    settle(world, 1000)
    a = g1.find_animal(1002)
    a.has_been_pat = True
    a.heart_points += 4
    settle(world, 3000)
    real_peer = rt["peers"][0]
    bare = gml.GStruct(**{k: v for k, v in real_peer.items() if k != "ev"})
    rt["peers"][0] = bare
    rc = gnode.interp.call("__mistrimulti_ranch")
    before = (rc["synced"], len(rc["known"]), sorted(rc["inflight"].keys()) + sorted(rc["redo"].keys()))
    assert before[0] is True and before[1] > 0 and "pet:1002" in before[2], before
    gnode.interp.call("__mistrimulti_ranch_session", rc)
    after = (rc["synced"], len(rc["known"]), sorted(rc["inflight"].keys()) + sorted(rc["redo"].keys()))
    assert after == before, ("a host frame without events started the host session over", before, after)
    rt["peers"][0] = real_peer
    settle(world, 10000)
    world.net.partition(0, 1, False)
    settle(world, 15000)
    assert host.find_animal(1002).has_been_pat is True and host.find_animal(1002).heart_points == 4, (
        host.find_animal(1002).has_been_pat, host.find_animal(1002).heart_points)
    assert g1.find_animal(1002).has_been_pat is True
    assert_same_animals(world, "pet kept through a host frame without events")
    assert_clean(world)
    for seed in (37, 38):
        world = make_world(seed, loss=0.05, jitter=30)
        host, g1, g2 = fakes(world)
        settle(world, 4000)
        gnode = world.games[1].node
        world.net.partition(0, 1)
        settle(world, 1000)
        a = g1.find_animal(1001)
        a.has_been_pat = True
        a.heart_points += 4
        settle(world, 3000)
        gnode.interp.call("mistrimulti_events_reset")
        settle(world, 10000)
        world.net.partition(0, 1, False)
        settle(world, 20000)
        assert g1.find_animal(1001).has_been_pat is True, (seed, "the guest's own pet was wiped")
        assert host.find_animal(1001).has_been_pat is True and host.find_animal(1001).heart_points == 4, (
            seed, host.find_animal(1001).has_been_pat, host.find_animal(1001).heart_points)
        assert_same_animals(world, "pet kept through a new guest session")
        assert_clean(world)
    print("PASS: a pet made while the connection was cut (or refused while the host counted the guest out) reaches the host")


def test_farm_pet_petted_during_an_outage():
    world = make_world(51, loss=0.05, jitter=30)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    gnode = world.games[1].node
    real_watch = gnode.interp.functions["__mistrimulti_ranch_watch_animals"]
    real_world = gnode.interp.functions["__mistrimulti_ranch_apply_world"]
    state = {"blind": True, "healed": False, "records": 0}

    def watch(rc):
        if not state["blind"]:
            return real_watch(rc)

    def apply_world(rc, rec):
        out = real_world(rc, rec)
        if state["healed"]:
            state["records"] += 1
            state["blind"] = False
        return out
    gnode.interp.functions["__mistrimulti_ranch_watch_animals"] = watch
    gnode.interp.functions["__mistrimulti_ranch_apply_world"] = apply_world
    world.net.partition(0, 1)
    settle(world, 1000)
    g1.pet_state.has_been_pat = True
    settle(world, 14000)
    state["healed"] = True
    world.net.partition(0, 1, False)
    world.games[0].node.interp.call("__mistrimulti_ranch_want_snapshot", world.games[0].node.interp.call("__mistrimulti_ranch"), 1)
    settle(world, 15000)
    assert state["records"] >= 1, state
    assert g1.pet_state.has_been_pat is True, "the guest's own pet of the farm pet was wiped by the host's record"
    assert host.pet_state.has_been_pat is True and host.pet_state.heart_points == 4, (host.pet_state.has_been_pat, host.pet_state.heart_points)
    assert g2.pet_state.has_been_pat is True and g2.pet_state.heart_points == 4
    assert_clean(world)
    world = make_world(52, loss=0.05, jitter=30)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    gnode = world.games[1].node
    real_watch = gnode.interp.functions["__mistrimulti_ranch_watch_animals"]
    blind = {"on": True}
    gnode.interp.functions["__mistrimulti_ranch_watch_animals"] = lambda rc: None if blind["on"] else real_watch(rc)
    world.net.partition(0, 1)
    settle(world, 1000)
    g1.pet_state.has_been_pat = True
    settle(world, 3000)
    gnode.interp.call("mistrimulti_events_reset")
    settle(world, 500)
    blind["on"] = False
    settle(world, 10000)
    world.net.partition(0, 1, False)
    settle(world, 20000)
    assert g1.pet_state.has_been_pat is True, "the guest's own pet of the farm pet was wiped"
    assert host.pet_state.has_been_pat is True and host.pet_state.heart_points == 4, (host.pet_state.has_been_pat, host.pet_state.heart_points)
    assert_clean(world)
    print("PASS: the farm pet petted while the connection was cut reaches the host; the host's records do not wipe it")


def test_undecided_actions_of_another_day_or_world():
    for case in ("days later", "another world"):
        world = make_world(41, loss=0.05, jitter=30)
        host, g1, g2 = fakes(world)
        guest = world.games[1]
        settle(world, 4000)
        world.net.partition(0, 1)
        settle(world, 1000)
        g1.find_animal(1001).name = "Daisy"
        settle(world, 3000)
        driver, guest.feature = guest.feature, None
        guest.node.call("mistrimulti_events_reset")
        settle(world, 12000)
        if case == "days later":
            for f in (host, g2):
                f.day += 3
            host.find_animal(1001).name = "Bluebell"
        else:
            for game in world.games.values():
                game.node.rt["world_key"] = "u0_8"
            host.find_animal(1001).name = "Rosie"
        g1.day = host.day
        g1.find_animal(1001).name = host.find_animal(1001).name
        guest.node.call("mistrimulti_events_reset")
        world.net.partition(0, 1, False)
        settle(world, 1500)
        guest.feature = driver
        settle(world, 20000)
        want = "Bluebell" if case == "days later" else "Rosie"
        names = [f.find_animal(1001).name for f in (host, g1, g2)]
        assert names == [want] * 3, (case, names)
        assert_same_animals(world, case)
        assert_clean(world)
    print("PASS: an undecided rename from an earlier day or another world is not replayed when the guest comes back")


def test_move_of_an_animal_moved_since():
    plan = dict(PLAN, buildings=PLAN["buildings"] + [(130, 52, 13, LARGE, 4), (160, 52, 14, LARGE, 4)])
    for seed in (43, 44):
        world = make_world(seed, plan=plan, loss=0.05, jitter=30)
        host, g1, g2 = fakes(world)
        settle(world, 4000)
        world.net.partition(0, 1)
        settle(world, 1000)
        a = g1.find_animal(1001)
        a.stable.deregister(a)
        g1.buildings[2].stable.register(a)
        settle(world, 3000)
        world.games[1].node.call("mistrimulti_events_reset")
        b = host.find_animal(1001)
        b.stable.deregister(b)
        host.buildings[3].stable.register(b)
        settle(world, 10000)
        world.net.partition(0, 1, False)
        settle(world, 20000)
        where = [animals(f)[1001][0] for f in (host, g1, g2)]
        assert where == ["160:52"] * 3, (seed, where)
        assert_same_animals(world, "move")
        assert_clean(world)
    print("PASS: a guest's move asked again does not undo a later move of the same animal")


def test_products_beyond_the_pool():
    world = make_world(8, loss=0.05, jitter=30)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    node = world.games[0].node
    kinds = list(range(1, 18))
    value = G(normal_products=make_list_of(kinds[:12]), golden_products=make_list_of(kinds[12:] + [1]))
    node.hook("mistrimulti_ranch_product_drops", value, G(stable=host.buildings[1].stable))
    left = [it.item_id for it in value.normal_products.data + value.golden_products.data]
    pooled = node.call("__mistrimulti_ranch", )["pool"]["100:52"]
    counts = {}
    for e in pooled:
        counts[e["i"]] = counts.get(e["i"], 0) + e["n"]
    for i in left:
        counts[i] = counts.get(i, 0) + 1
    assert counts == {i: 2 if i == 1 else 1 for i in kinds}, (counts, left)
    assert len(pooled) == 16 and left == [17], (pooled, left)
    settle(world, 3000)
    assert_clean(world)
    print("PASS: products beyond the pool's 16 kinds stay on the ground instead of being lost")


def test_animal_festival_ribbon():
    world = make_world(61, loss=0.05, dup=0.05, jitter=30)
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    g1.find_animal(1001).festival_tier = 3
    host.find_animal(2001).festival_tier = 1
    settle(world, 6000)
    for f in (host, g1, g2):
        assert f.find_animal(1001).festival_tier == 3 and f.find_animal(2001).festival_tier == 1, (
            f.find_animal(1001).festival_tier, f.find_animal(2001).festival_tier)
    g2.find_animal(1001).festival_tier = 3
    g2.find_animal(2001).festival_tier = 2
    settle(world, 6000)
    for f in (host, g1, g2):
        assert f.find_animal(1001).festival_tier == 3 and f.find_animal(2001).festival_tier == 2, (
            f.find_animal(1001).festival_tier, f.find_animal(2001).festival_tier)
    g1.find_animal(2001).festival_tier = None
    world.games[1].node.call("mistrimulti_events_reset")
    settle(world, 6000)
    assert g1.find_animal(2001).festival_tier == 2, g1.find_animal(2001).festival_tier
    assert_clean(world)
    print("PASS: an Animal Festival ribbon won by any player is on the farm's animal in every game and in the host's save")

def _upgrade(world, guest, kind, version=1):
    if kind == "house":
        guest.gold -= {1: 500, 2: 800}[version]
        guest.decor.apply_house_upgrade(None, version)
    else:
        guest.gold -= 700
        guest.items[ITEM_HAY] -= 3
        guest.expand_farm()


def _upgraded(fake, kind):
    return fake.decor.size_upgrade == 1 if kind == "house" else fake.expanded is True


def _upgrade_world(seed):
    world = make_world(seed, plan=dict(PLAN, gold=5000))
    go(world, TOWN_LOCATION)
    settle(world, 4000)
    for f in fakes(world):
        f.items[ITEM_HAY] = 5
    return world


def test_upgrade_bought_while_counted_out():
    for seed, kind in ((71, "house"), (72, "farm")):
        world = _upgrade_world(seed)
        host, g1, g2 = fakes(world)
        driver = world.games[1].feature
        frame, state = driver.frame, {"away": True}
        driver.frame = lambda: dict(frame(), active=False) if state["away"] else frame()
        settle(world, 500)
        _upgrade(world, g1, kind)
        settle(world, 1500)
        assert not _upgraded(host, kind), "the host counted the guest in: nothing is tested"
        state["away"] = False
        settle(world, 3000)
        world.games[1].node.hook("mistrimulti_ranch_new_day", None)
        settle(world, 6000)
        assert all(_upgraded(f, kind) for f in (host, g1, g2))
        paid = (4500, 5) if kind == "house" else (4300, 2)
        assert (g1.gold, g1.items[ITEM_HAY]) == paid, (kind, g1.gold, g1.items[ITEM_HAY])
        assert g1.notes == [], g1.notes
        assert_clean(world)
    print("PASS: an upgrade bought while the host counts the guest out is made once and paid once")


def test_upgrade_with_expired_answer():
    for seed, kind, other in ((73, "house", False), (74, "farm", False), (75, "house", True)):
        world = _upgrade_world(seed)
        host, g1, g2 = fakes(world)
        if other:
            _upgrade(world, g2, kind)
            settle(world, 100)
        world.net.block(0, 1)
        _upgrade(world, g1, kind)
        settle(world, 1500)
        assert _upgraded(host, kind)
        gnode = world.games[1].node
        pending = gnode.interp.call("__mistrimulti_ranch")["pending"]
        rids = [k for k in pending.keys() if pending[k]["a"] == "world"]
        assert len(rids) == 1, dict(pending)
        gnode.interp.call("mistrimulti_ranch_reply", 0, None, G(id=rids[0], kind="ranch_act", lost=False, expired=True, mine=True))
        world.net.block(0, 1, False)
        settle(world, 8000)
        assert all(_upgraded(f, kind) for f in (host, g1, g2))
        golds = [g1.gold, g2.gold]
        if other:
            assert sorted(golds) == [4500, 5000], golds
        else:
            assert (g1.gold, g1.items[ITEM_HAY]) == ((4500, 5) if kind == "house" else (4300, 2)), (kind, golds)
        assert_clean(world)
    print("PASS: an upgrade whose answer never came is paid once; it is refunded only when another player made it")


def test_hand_outs_are_in_the_record():
    world = make_world(76, plan=dict(PLAN, factories=[(20, 20)]))
    host, g1, g2 = fakes(world)
    settle(world, 4000)
    n0 = world.games[0].node

    def ask(data, slot=1):
        host.records.clear()
        out = n0.interp.call("mistrimulti_ranch_request", slot, data, G(id="%s:%d" % (n0.interp.call("__mistrimulti_ev_stream_of", slot), 900 + slot)))
        return out, {k: n for k, n in host.records.get(slot, {}).items() if n}
    machine = host.factories.data[0]
    machine.production_request, machine.production_tier = ITEM_APPLE, 0
    host.records[1] = {}
    out, record = ask(G(a="fgive", l=FARM, x=20, y=20, it=ITEM_APPLE))
    assert out["ok"] is True and record.get((ITEM_EGG, None)) == 1, record
    out, record = ask(G(a="claim", w="%s:901" % n0.interp.call("__mistrimulti_ev_stream_of", 1)))
    assert out["ok"] is True and out["res"]["items"][0]["i"] == ITEM_EGG and record == {}, "a claim writes the record a second time"
    n0.hook("mistrimulti_ranch_product_drops", G(normal_products=make_list_of([ITEM_EGG, ITEM_EGG]), golden_products=make_list_of([ITEM_MILK])),
            G(stable=host.buildings[1].stable))
    n0.interp.functions["__mistrimulti_ranch_here"] = lambda *a: True
    bid = n0.interp.call("__mistrimulti_ranch_bid", host.buildings[1])
    out, record = ask(G(a="collect", b=bid))
    assert out["ok"] is True and record == {(ITEM_EGG, None): 2, (ITEM_MILK, None): 1}, record
    host.decor.floorings[LOCATION_NAMES[HOME]].flooring = "slate"
    out, record = ask(G(a="place", t="fl", l=HOME, it=ITEM_FLOOR_A, inf=""))
    assert out["ok"] is True and record == {(ITEM_FLOOR_B, None): 1}, (out, record)
    print("PASS: machine rewards, animal products and an old floor are written to the record of the guest who gets them, once")


def test_longest_names():
    for name in ("!" * 40, "." * 80, "Il" * 40):
        world = make_world(77, loss=0.05, jitter=30)
        host, g1, g2 = fakes(world)
        host.find_animal(1001).name = name
        host.pet_state.name = name
        host.find_animal(1002).heart_points = 77
        settle(world, 5000)
        for f in (g1, g2):
            assert f.find_animal(1001).name == name and f.pet_state.name == name and f.find_animal(1002).heart_points == 77, "the update was thrown away"
        g1.find_animal(2001).name = name[1:]
        settle(world, 5000)
        assert host.find_animal(2001).name == name[1:] and g2.find_animal(2001).name == name[1:]
        assert_clean(world)
    world = make_world(78)
    host, g1, g2 = fakes(world)
    node = host.grids[FARM].write_node(24, 24, O_BARN, 0)
    node.name = "!" * 69
    settle(world, 5000)
    for f in (g1, g2):
        assert any(b.top_left_x == 24 and b.name == "!" * 69 for b in f.buildings), "a building with a long name is missing"
    assert_clean(world)
    print("PASS: the longest names the game's text box takes are shared for animals, the farm pet and buildings")


def test_animals_a_guest_lets_out():
    for seed in range(3):
        world = make_world(90 + seed, loss=0.1, dup=0.1, jitter=30)
        host, g1, g2 = fakes(world)
        settle(world, 4000)
        a = g1.find_animal(2001)
        a.has_been_outside = True
        a.heart_points += 5
        settle(world)
        assert a.has_been_outside is True, "the animal counts as never let out again"
        assert host.find_animal(2001).has_been_outside is True and host.find_animal(2001).heart_points == 5
        a.has_eaten = True
        a.heart_points += 6
        for _ in range(20):
            world.run(150)
            assert a.has_eaten is True and a.has_been_outside is True, "a fed animal is hungry again and grazes on"
        assert host.find_animal(2001).has_eaten is True and host.find_animal(2001).heart_points == 11
        assert_same_animals(world, "let out")
        inside = g2.find_animal(1001)
        inside.has_eaten = True
        settle(world)
        assert host.find_animal(1001).has_eaten is False, "an animal that never went out was fed by a guest's own night"
        assert_clean(world)
    print("PASS: animals a guest lets out and that graze are fed and get their hearts once, for everyone")


def test_an_animal_fed_at_home_did_not_graze():
    world = make_world(95)
    host, g1, g2 = fakes(world)
    host.find_animal(2001).has_been_outside = True
    settle(world, 4000)
    a = g1.find_animal(2001)
    a.is_home = lambda: True
    a.has_eaten = True
    a.heart_points += 20
    settle(world, 4000)
    h = host.find_animal(2001)
    assert h.has_eaten is not True and h.heart_points == 0, (h.has_eaten, h.heart_points)
    node = world.games[1].node
    node.interp.builtins["total_days"] = lambda real=node.interp.builtins["total_days"]: real() + 1
    before = node.rt["ev"]["next_request"]
    for i in (1001, 1002):
        g1.find_animal(i).has_been_outside = True
    world.run(30000)
    assert node.rt["ev"]["next_request"] - before <= 6, "a refused animal is asked for again and again"
    print("PASS: hay from the manger is not grass, and a refused animal is not asked for again and again")


def test_building_renamed_by_the_host():
    world = make_world(93)
    host, g1, g2 = fakes(world)
    host.grids[FARM].write_node(24, 24, O_BARN, 0).name = "Old Barn"
    settle(world, 5000)
    at = lambda f: [b.name for b in f.buildings if (b.top_left_x, b.top_left_y) == (24, 24)]
    assert at(g1) == at(g2) == ["Old Barn"], (at(g1), at(g2))
    [b for b in host.buildings if b.top_left_x == 24][0].name = "Cow Palace"
    settle(world, 5000)
    assert at(g1) == at(g2) == ["Cow Palace"], (at(g1), at(g2))
    assert len(g1.buildings) == len(host.buildings)
    assert_clean(world)
    print("PASS: a building the host renames has the new name in every game")


def test_two_players_at_the_carpenter():       # both have the offer open; the button reads the size of the house when it is clicked
    def buy(f, kind):
        if kind == "farm":
            f.expand_farm()
            f.gold -= 700
            return
        size = int(f.decor.size_upgrade) + 1
        assert size < len(f.decor.sell_data), "there is no such house: the game would stop"
        f.decor.apply_house_upgrade(None, size)
        f.gold -= f.decor.sell_data[size].gold_cost

    for kind, start in (("house", 0), ("farm", 0), ("house", 2)):
        for first, second in ((0, 1), (1, 0), (1, 2)):
            world = make_world(5, plan=dict(PLAN, gold=9000), jitter=20)
            go(world, TOWN_LOCATION)
            settle(world, 4000)
            players, open_menu, shop = fakes(world), [False] * 3, object()
            for n, game in enumerate(world.games.values()):
                b = game.node.interp.builtins
                b["obj_ryis_store"] = shop
                b["instance_exists"] = lambda o, old=b["instance_exists"]: True if o is shop else old(o)
                b["ANCHOR"]["popup_is_open"] = lambda n=n: open_menu[n]
            for size in range(1, start + 1):
                players[0].decor.apply_house_upgrade(None, size)
            settle(world, 4000)
            before = [f.gold for f in players]
            open_menu[first] = open_menu[second] = True
            buy(players[first], kind)
            open_menu[first] = False
            world.run(3000)
            buy(players[second], kind)
            open_menu[second] = False
            settle(world, 8000)
            assert sum(f.gold != g for f, g in zip(players, before)) == 1, (kind, start, first, second, before, [f.gold for f in players])
            assert len({int(f.decor.size_upgrade) for f in players}) == 1 and int(players[0].decor.size_upgrade) == start + (kind == "house")
    print("PASS: two players with the carpenter's offer open: one pays, the other's gold comes back")


if __name__ == "__main__":
    tests = [value for name, value in sorted(globals().items()) if name.startswith("test_")]
    only = sys.argv[1:]
    for test in tests:
        if not only or test.__name__ in only:
            test()
