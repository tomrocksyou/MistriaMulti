# Full barns: updates with a new animal, babies, and the last free stall taken by two players at once
from ranch_fake import G, SMALL, LARGE, CHICKEN, COW, ITEM_TREAT
from test_ranch import make_world, fakes, settle, hold, assert_same_animals, assert_clean

PLAN = {"buildings": [(100, 52, 12, SMALL, 4), (120, 52, 13, SMALL, 2)],
        "animals": [(2001, CHICKEN, "white", 0, "Clucky", 12), (3001, CHICKEN, "white", 1, "Nugget", 13)], "daycare": [], "gold": 1000}


def coop(f):
    return next(b for b in f.buildings if b.top_left_x == 120).stable


def add(f, idx, name):
    a = f.make_animal(CHICKEN, "white", 1)
    a.idx, a.name = idx, name
    coop(f).register(a)


def seen_within(w, f, idx, ms):
    for _ in range(ms // 100):
        settle(w, 100)
        if f.find_animal(idx) is not None:
            return True
    return False


def test_birth_in_the_last_stall():
    w = make_world(3, plan=PLAN)
    host, g1, g2 = fakes(w)
    settle(w, 3000)
    add(g1, 501, "Baby")                       # each game's night has the baby born with its own number
    add(g2, 502, "Baby")
    add(host, 500, "Baby")
    for f in (g1, g2):
        assert seen_within(w, f, 500, 1500), "the host's baby is not in the guest's barn"
    settle(w, 1000)
    assert_same_animals(w, "after the birth")
    assert_clean(w)
    print("PASS: a baby born into the last stall is in every barn at the first update, once")


def test_swap_with_a_full_barn():
    w = make_world(4, plan=PLAN)
    host, g1, g2 = fakes(w)
    add(host, 500, "Second")
    settle(w, 4000)
    a = host.find_animal(2001)                 # the host sells one of a full coop and moves another in, between two updates
    b = host.find_animal(500)
    b.stable.deregister(b)
    a.stable.deregister(a)
    coop(host).register(a)
    for _ in range(15):
        settle(w, 100)
        if all(f.find_animal(2001).stable is coop(f) for f in (g1, g2) if f.find_animal(2001) is not None):
            break
    settle(w, 700)
    for f in (g1, g2):
        assert f.find_animal(2001) is not None and f.find_animal(2001).stable is coop(f), "the moved animal is missing or in the old barn"
    assert_same_animals(w, "after the swap")
    assert_clean(w)
    print("PASS: an animal moved into a barn that was full is in every game at the first update")


def night(f):                                  # Stable.gml on_new_day: the game stops in register when the barn is full
    for b in f.buildings:
        s = b.stable
        for a in [a for a in s.stalls.data if a is not None and a.sex == 1 and a.ate_breeding_treat and a.breeding_with is not None]:
            mate = f.find_animal(a.breeding_with)
            s.incubating_fetuses.push(G(male_parent=mate.idx, female_parent=a.idx, days=-1, animal=G(kind=a.kind, variant="red", sex=0, name="Calf")))
            a.is_incubating = mate.is_incubating = True
            a.breeding_with = mate.breeding_with = None
        for a in s.stalls.data:
            if a is not None:
                a.ate_breeding_treat = False
        for i in range(len(s.incubating_fetuses.data) - 1, -1, -1):
            e = s.incubating_fetuses.data[i]
            e["days"] += 1
            if e["days"] >= 2:
                baby = f.make_animal(e["animal"]["kind"], e["animal"]["variant"], e["animal"]["sex"])
                baby.idx, baby.name = 900 + f.node.slot, e["animal"]["name"]
                s.register(baby)
                s.incubating_fetuses.data.pop(i)


HERD = {"buildings": [(72, 52, 11, LARGE, 3)], "daycare": [], "gold": 1000,
        "animals": [(1001, COW, "red", 0, "Bull", 11), (1002, COW, "red", 1, "Bessie", 11)]}


def herd(seed):
    w = make_world(seed, plan=HERD)
    for f in fakes(w):
        for i in (1001, 1002):
            f.find_animal(i).heart_points = 500
        s = f.buildings[0].stable
        pairs = lambda s=s: sum(1 for a in s.stalls.data if a is not None and a.sex == 1 and a.ate_breeding_treat and a.breeding_with is not None)
        s.availability = lambda s=s, pairs=pairs: 3 - sum(a is not None for a in s.stalls.data) - pairs() - len(s.incubating_fetuses.data)
    settle(w, 3000)
    return w


def test_second_treat_while_the_host_chooses_the_barn():
    w = herd(5)
    host, g1, g2 = fakes(w)
    host.find_animal(1001).ate_breeding_treat = True
    settle(w, 2000)
    menu = G(type=23)
    host.menus.push(menu)                      # the host bought a cow: this barn has one free stall
    host.node.interp.builtins["Menu"].update(FarmBuildingSelection=23)
    host.node.interp.builtins["ANCHOR"].get_menu = lambda kind: next((m for m in host.menus.data if m.type == kind), None)
    hold(g1, ITEM_TREAT, 1)
    g1.node.call("mistrimulti_event_request", "ranch_act", G(a="treat", i=1002, it=ITEM_TREAT))
    settle(w, 3000)
    assert host.find_animal(1002).ate_breeding_treat is False and host.buildings[0].stable.availability() == 1, "the stall the host is choosing is taken"
    host.menus.data.remove(menu)
    settle(w, 2000)
    g1.node.call("mistrimulti_event_request", "ranch_act", G(a="treat", i=1002, it=ITEM_TREAT))
    settle(w, 3000)
    assert host.find_animal(1002).breeding_with == 1001
    print("PASS: a treat that would take the stall the host is choosing waits until the host has chosen")


def test_baby_waits_for_a_stall():
    w = herd(6)
    fs = fakes(w)
    host = fs[0]
    a, b = host.find_animal(1001), host.find_animal(1002)
    a.ate_breeding_treat = b.ate_breeding_treat = True
    a.breeding_with, b.breeding_with = 1002, 1001
    third = host.make_animal(COW, "red", 0)
    third.idx, third.name = 1003, "Last"
    host.buildings[0].stable.register(third)   # both took the last free stall: the barn is full and a calf is coming
    settle(w, 3000)
    for n in range(5):
        for f in fs:
            night(f)
            settle(w, 200)                     # the host's day may arrive before a guest's own night
        settle(w, 3000)
        assert_same_animals(w, f"night {n + 1}")
    s = host.buildings[0].stable
    assert len(s.incubating_fetuses.data) == 1 and sum(a is not None for a in s.stalls.data) == 3
    s.deregister(third)
    settle(w, 3000)
    for n in range(3):
        for f in reversed(fs):
            night(f)
        for f in fs:
            f.node.hook("mistrimulti_ranch_new_day", G())
        settle(w, 3000)
    assert [a.name for a in s.stalls.data if a is not None].count("Calf") == 1 and not s.incubating_fetuses.data
    assert_same_animals(w, "after the birth")
    assert_clean(w)
    print("PASS: a calf due in a full barn waits, and is born once when a stall is free")


def test_one_egg_per_incubator():
    w = make_world(7, plan={"buildings": [(100, 52, 12, SMALL, 6)], "daycare": [], "gold": 1000,
                            "animals": [(2001 + i, CHICKEN, "white", i % 2, f"Hen {i}", 12) for i in range(4)]})
    fs = fakes(w)
    settle(w, 3000)
    for x, y in ((2001, 2002), (2003, 2004)):  # a friend's second treat while the host answers the question of their own
        for i, mate in ((x, y), (y, x)):
            a = fs[0].find_animal(i)
            a.ate_breeding_treat, a.breeding_with = True, mate
    settle(w, 3000)
    for f in fs:
        assert [f.find_animal(2001 + i).breeding_with for i in range(4)] == [2002, 2001, None, None], "two eggs for one incubator"
    assert_clean(w)
    print("PASS: one incubator keeps one pair, in every game")


if __name__ == "__main__":
    test_birth_in_the_last_stall()
    test_swap_with_a_full_barn()
    test_second_treat_while_the_host_chooses_the_barn()
    test_baby_waits_for_a_stall()
    test_one_egg_per_incubator()
