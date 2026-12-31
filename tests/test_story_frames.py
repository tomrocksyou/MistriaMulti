"""What happens in the frames around a scene, a talk and a hand-in, when two players do them at different times."""
import copy
import sys

import story_fake as sf
from test_story import default_save, make_world, nodes, settle, wait_ready

KEY = "find_the_magic_key"
sf.QUEST_DEFS["mill"] = dict(cat=sf.STORY, tasks=2, box_task=1, cutscenes={0: "mill_pt_1"})
sf.QUEST_DEFS["earth"] = dict(cat=sf.STORY, tasks=2)
sf.QUEST_DEFS[KEY] = dict(cat=sf.STORY, tasks=6, manual={0, 1, 2, 3, 4, 5})
sf.SCENES["mill_pt_1"] = dict(target=sf.T_MAIN)
sf.SCENES["mill_pt_2"] = dict(target=sf.T_MAIN)
sf.SCENES["earth_talk"] = dict(target=sf.T_DRAGON)
sf.REWARDS["mill"] = sf.REWARDS["earth"] = {0: [], 1: [], "q": []}
sf.REWARDS[KEY] = {i: [] for i in range(6)} | {"q": []}


def progress(f, active):
    name, step = active["quest_name"], int(active["current_stage"])
    assert step < sf.QUEST_DEFS[name]["tasks"], f"the game crashes: {name} has no step {step}"
    if sf.QUEST_DEFS[name].get("box_task") == step:
        assert (5, 5) in f.boxes, "the game crashes: the turn-in box is gone"
        f.gold -= 1000
        f.boxes.discard((5, 5))
    active["current_stage"] = step + 1
    if step + 1 >= sf.QUEST_DEFS[name]["tasks"]:
        f.active.pop(name, None)
        if name not in f.completed:
            f.completed.append(name)
        f.stamps[name] = f.day
    else:
        active["initialize_requirements_on_task"](step + 1)


def begin(f, scene, quest=None):
    f.scene_running, f.active_scene = True, scene
    f.kept = f.active.get(quest) if quest else None


def end(f, scene):
    f.views[scene] = f.views.get(scene, 0) + 1
    if scene not in f.history:
        f.history.append(scene)
    f.played_today.add(scene)
    f.facts["cutscene_seen_" + scene] = 1.0
    f.scene_running, f.active_scene = False, None
    f.mist["last_cutscene"] = f.scene_struct(scene)


def next_frame(f):
    if f.kept is not None:
        progress(f, f.kept)
    f.mist["last_cutscene"] = f.kept = None


def start(quest, step, seen=()):
    save = default_save()
    save["quests"][quest] = step
    save["gold"] = 5000
    save["scenes"].extend(seen)
    world = make_world(5, guests=1, saves={0: copy.deepcopy(save), 1: copy.deepcopy(save)})
    wait_ready(world)
    settle(world, 3000)
    return world, *nodes(world)


def test_a_scene_watched_later():
    for tick in range(0, 20):
        world, host, guest = start("mill", 0)
        begin(host.fake, "mill_pt_1", "mill")
        world.run(1000)
        end(host.fake, "mill_pt_1")
        next_frame(host.fake)
        settle(world, 6000)
        begin(guest.fake, "mill_pt_1", "mill")
        world.run(3000)
        while int(guest.rt["story"]["ticks"]) % 20 != tick:
            world.run(10)
        end(guest.fake, "mill_pt_1")
        guest.interp.call("mistrimulti_story_tick")
        next_frame(guest.fake)
        settle(world, 6000)
        assert [n.fake.level("mill") for n in (host, guest)] == [1, 1] and guest.fake.gold == 5000, (tick, "the second half is skipped")
    print("PASS: a guest who watches a scene later never pushes the quest past the next step")


def test_two_players_at_the_same_talk():
    for quest, step, scene, seen in (("earth", 0, "earth_talk", ()), ("mill", 1, "mill_pt_2", ("mill_pt_1",))):
        for first in (0, 1):
            for wait in (200, 3000):
                world, *both = start(quest, step, seen)
                a, b = both[first], both[1 - first]
                kept = b.fake.active[quest]
                b.fake.talking = True
                begin(a.fake, scene, quest)
                world.run(1000)
                end(a.fake, scene)
                next_frame(a.fake)
                world.run(wait)
                b.fake.talking = False
                begin(b.fake, scene)
                world.run(1000)
                end(b.fake, scene)
                next_frame(b.fake)
                progress(b.fake, kept)
                settle(world, 10000)
                want = 1 if quest == "earth" else both[0].fake.level(quest)
                assert [n.fake.level(quest) for n in both] == [want, want], (quest, first, wait, [n.fake.level(quest) for n in both])
    print("PASS: two players in the same talk neither crash nor skip the next step")


def test_the_priestess_tablet_is_read_once():
    for reader in (0, 1):
        world, *both = start(KEY, 2)
        a, b = both[1 - reader], both[reader]
        a.fake.facts["read_pq_tablet"] = True
        a.fake.active[KEY]["current_stage"] = 3
        settle(world, 5000)
        assert b.fake.level(KEY) == 3 and b.fake.facts.get("read_pq_tablet") is True, "a second reader pushes the quest on"
    print("PASS: the priestess's tablet moves its quest on for the first reader only")


TESTS = [test_a_scene_watched_later, test_two_players_at_the_same_talk, test_the_priestess_tablet_is_read_once]
if __name__ == "__main__":
    for test in TESTS:
        if len(sys.argv) < 2 or test.__name__ in sys.argv[1:]:
            test()
    print("ALL PASS")
