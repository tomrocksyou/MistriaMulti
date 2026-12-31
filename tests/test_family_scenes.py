# Things a friend can change while a player watches a scene, has a baby in the cradle or is still joining.
# python test_family_scenes.py [another checkout] [test names]
import sys
from pathlib import Path

ROOT = next((a for a in sys.argv[1:] if Path(a, "mod").is_dir()), str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(ROOT, "tests")))
import test_event_features as clock
import test_progress as progress
import test_ranch as ranch
from gml_subset import GmlError
from ranch_fake import A, G, CHICKEN, FARM, HOME, ITEM_LAMP, O_APIARY, O_LAMP, O_TABLE, O_TESSERAE, SMALL

PROGRESS_GML = Path(ROOT, "mod/mistrimulti/gml/MistriMultiProgress.gml").read_text(encoding="utf-8")
FARM_PLAN = {"buildings": [(100, 52, 12, SMALL, 30), (120, 52, 13, SMALL, 30)], "gold": 1000,
             "animals": [(2001 + i, CHICKEN, "white", 0, f"Hen {i}", 12) for i in range(24)]}
CRADLE, SPOUSE, SELF = 0, 1, 2                # ChildLocation


# Scenes

def pick_up(f, idx):
    def destroy(inst):
        if inst is not None:
            f.find_animal(inst.idx, True).instance = None
    f.node.interp.builtins["instance_destroy"] = destroy
    f.find_animal(idx).instance = G(idx=idx, put_down=lambda: setattr(f.ari, "held_animal_id", None))
    f.ari.held_animal_id = idx


def scene_starts(f):                          # Mist.gml:387-394
    f.mist = G(previously_held_animal=f.ari.held_animal_id, is_running=lambda: True)
    f.node.interp.builtins["MIST"] = f.mist
    f.find_animal(f.ari.held_animal_id).instance = None
    f.ari.held_animal_id = None


def scene_ends(f, ends_day):                  # Mist.gml:926-933 and 1096-1128, obj_ari.gml:172-182
    idx = f.mist.previously_held_animal
    if idx is None:
        return "hands free"
    assert f.find_animal(idx) is not None, "the game stops: the animal carried into the scene is gone"
    f.ari.held_animal_id = None if ends_day else idx
    return "in its stall" if ends_day else "carried"


def remove(f, idx, how):
    a = f.find_animal(idx)
    a.stable.deregister(a)
    if how == "daycare":
        f.daycare.append(a)
    elif how == "move":
        f.buildings[1].stable.register(a)


def test_carried_animal_leaves_during_a_scene():
    world = ranch.make_world(5, plan=FARM_PLAN)
    fakes = ranch.fakes(world)
    hen = 2001
    for ends_day in (False, True):
        for how in ("nothing", "sell", "daycare", "move"):
            carried = {who: hen + who for who in range(3)}
            hen += 3
            for who, idx in carried.items():
                pick_up(fakes[who], idx)
                scene_starts(fakes[who])
            for who, by in ((0, 1), (1, 2), (2, 0)):
                if how != "nothing":
                    remove(fakes[by], carried[who], how)
            ranch.settle(world, 2500)
            for who, f in enumerate(fakes):
                try:
                    got = scene_ends(f, ends_day)
                except AssertionError as e:
                    raise AssertionError(f"{e} (player {who}, a friend: {how}, the scene ends the day: {ends_day})")
                kept = "in its stall" if ends_day else "carried"
                assert got in {"nothing": [kept], "move": [kept, "hands free"]}.get(how, ["hands free"]), (who, how, ends_day, got)
                f.ari.held_animal_id = None
    print("PASS: an animal carried into a scene may be sold, moved or sent to daycare by a friend, also when the scene ends the day")


# The cradle

def family(f):                                # Children.gml; a lamp on the farm plays the cradle
    def find_cradle():
        cells = [i for i, o in enumerate(f.grids[FARM].node_object_id) if o == O_LAMP]
        return G(location_id=HOME, ni=cells[0]) if cells else None

    def held(where):
        return next((c for c in f.ari.children if c.location == where), None)
    f.find_cradle = find_cradle
    f.node.interp.load(PROGRESS_GML, "progress")
    f.ari.update(children=A([]), spouse=lambda: 0 if len(f.ari.children) else None, held_child=lambda: held(SELF))
    f.node.interp.builtins.update(
        find_cradle=find_cradle, ChildLocation=G(InCradle=CRADLE, WithSpouse=SPOUSE, WithAri=SELF),
        NPCS=A([G(held_child=lambda: held(SPOUSE))]),
        ObjectId=G(LEN=16, StableCraftingTable=O_TABLE, Apiary=O_APIARY, TesseraeTree=O_TESSERAE, BabyCradle=O_LAMP))


def baby(f):
    c = G(location=CRADLE)
    c.set_location = lambda where: c.__setitem__("location", where)
    f.ari.children.append(c)


def open_map(children, cradle):               # MapMenu.gml:149-165
    assert cradle is not None or all(c["location"] != CRADLE for c in children), \
        "the game stops: the map looks for the cradle of a baby, and there is none"


def test_host_picks_up_the_cradle_of_a_guests_baby():
    world = ranch.make_world(50, jitter=40)
    fakes = ranch.fakes(world)
    host, one, two = fakes
    ranch.settle(world, 2000)
    for f in fakes:
        family(f)
    ranch.hold(host, ITEM_LAMP, 1)
    ranch.use_item(world.games[0].node, ITEM_LAMP, 30, 30)
    host.grids[FARM].write_node(30, 30, O_LAMP, 0)
    ranch.settle(world, 3000)
    assert all(f.find_cradle() is not None for f in fakes), "the cradle did not reach every game"
    for f in (one, two, two):
        baby(f)
    host.erase(host.grids[FARM], host.find_cradle().ni)
    ranch.settle(world, 3000)
    assert all(f.find_cradle() is None for f in fakes), "the cradle stayed in a game"
    for f, want in ((one, [SPOUSE]), (two, [SPOUSE, SELF])):
        open_map(f.ari.children, f.find_cradle())
        assert [c.location for c in f.ari.children] == want, [c.location for c in f.ari.children]
    print("PASS: a cradle the host picks up gives a guest's baby back to the spouse, a second one to the player")


def test_cradle_gone_before_a_rejoin():
    for cradle, want in ((None, SPOUSE), ({}, CRADLE)):
        world = progress.make_world(20, guests=1)
        _, alice = progress.nodes(world)
        world.run(4000)
        progress.wait_ready(world, alice)
        alice.engine.play()
        alice.engine.facts["bob_status"] = "spouse"
        alice.engine.ari["children"][0]["location"] = CRADLE
        world.run(12000)
        old = progress.ProgressNode.builtins

        def builtins(self):
            b, ari = old(self), self.engine.ari
            held = lambda where: next((c for c in ari["children"] if c["location"] == where), None)
            b["find_cradle"] = lambda: cradle
            b["ChildLocation"].update(InCradle=CRADLE, WithSpouse=SPOUSE, WithAri=SELF)
            ari["held_child"], ari["spouse"] = (lambda: held(SELF)), (lambda: 1)
            self.engine.spouse_index = 1
            for npc in self.engine.npcs:
                npc["held_child"] = lambda: held(SPOUSE)
            return b
        progress.ProgressNode.builtins = builtins
        try:
            back, _ = progress.rejoin(world, 1)
        finally:
            progress.ProgressNode.builtins = old
        children = back.engine.ari["children"]
        assert len(children) == 1, "the baby did not come back"
        open_map(children, cradle)
        assert children[0]["location"] == want, children[0]["location"]
    print("PASS: a baby left in a cradle that is gone after a rejoin is with the spouse; with the cradle there it stays in it")


# The end of the day

def test_day_waits_for_a_joining_players_record():
    for delay in (0, 5000):
        world = clock.clock_world(33, guests=1)
        host, guest = clock.nodes(world)
        for n in (host, guest):
            n.configure(time=21 * clock.HOUR)
        host.next_day_delay = 30000
        world.run(3000)
        host.go_to_bed()
        guest.go_to_bed()
        clock.run_until(world, lambda: host.eod is not None and guest.eod is not None, 10000, "summary")
        world.run(3000)
        late = clock.join(world, 2, day=0, time=clock.DAWN)
        late.rt["player_ready"] = False
        ends, end_day = [], late.end_day

        def ended(*_):
            ends.append(late.rt["player_ready"])
            end_day()
        late.interp.builtins["end_day"] = ended
        world.run(delay)
        late.rt["player_ready"] = True
        clock.run_until(world, lambda: all(n.new_days == [2] for n in (host, guest, late)), 90000, "morning")
        assert ends == [True], f"the day of a joining player ended before its record was there ({delay} ms, {ends})"
    print("PASS: the day of a player who joins after the others went to bed ends only once the whole record is there")


if __name__ == "__main__":
    only = [a for a in sys.argv[1:] if a.startswith("test_")]
    failed = 0
    for name, test in sorted(globals().items()):
        if not name.startswith("test_") or not callable(test) or (only and name not in only):
            continue
        try:
            test()
        except (AssertionError, GmlError) as e:
            failed += 1
            print(f"FAIL: {name}: {e}")
    sys.exit(1 if failed else 0)
