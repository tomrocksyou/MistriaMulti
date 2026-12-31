"""Story steps finished while the day ends for somebody else, and story sync after going back to the title."""
import copy
import sys

from event_sim import World
import gml_subset as gml
import story_fake as sf
import test_event_features as cl
import test_story as ts

FADE, EVENING = 500, 20 * cl.HOUR
sf.QUEST_DEFS["repair"] = dict(cat=sf.STORY, tasks=2, box_task=0)
sf.REWARDS["repair"] = {0: [(sf.R_ITEM, "nail", 1)], 1: [], "q": []}


class NightNode(cl.ClockNode, ts.StoryNode):
    extra_files = cl.ClockNode.extra_files + ts.StoryNode.extra_files
    prelude = ts.StoryNode.prelude

    def builtins(self):
        story = ts.StoryNode.builtins(self)
        clock = cl.ClockNode.builtins(self)
        f = self.fake
        f.ari.update({k: v for k, v in self.ari.items() if k not in f.ari})
        self.ari, self.last_save, self.mornings = f.ari, None, 0
        f.mist.update(is_running=lambda: self.mist or f.scene_running, request_scene=self.request_scene)
        f.mist["blackboard"]["insert"] = lambda *a: None
        self.hud.extras["popup_is_open"] = lambda: bool(self.popups) or f.talking
        self.hud.rebuild()
        day = clock["CALENDAR"]["day"]
        both = {k: gml.GStruct({**clock[k], **story[k]}) for k in ("Menu", "Requirement", "CALENDAR", "T2R")}
        both["CALENDAR"]["day"] = day
        out = {**clock, **story, **both, "ANCHOR": self.hud.struct, "ARI": self.ari, "total_days": clock["total_days"],
               "create_notification": self.notes.append}
        for name in ("mistrimulti_story_day_ends", "mistrimulti_story_last_word"):
            out.pop(name, None)
        return out

    def setup(self):
        ts.StoryNode.setup(self)
        cl.ClockNode.setup(self)

    def call(self, name, *args):
        return None if name == "mistrimulti_clock_draw" else super().call(name, *args)

    def end_sequence(self):
        self.later(FADE, self.night)

    def night(self):
        cl.ClockNode.end_sequence(self)
        self.fake.day = self.day + 1
        self.last_save = copy.deepcopy(self.fake.export(self.counters()))

    def wake(self):
        cl.ClockNode.wake(self)
        self.mornings += 1


class NightDriver(cl.ClockDriver):
    def __init__(self, game):
        super().__init__(game)
        self.node.interp.call("mistrimulti_story_register_events")

    def tick(self, now):
        super().tick(now)
        if self.node.eod is None:  # the end-of-day screen shows the farm without the player
            self.node.interp.call("mistrimulti_story_tick")


def night_world(seed, guests=1, saves=None, **faults):
    sf.POOL.clear()
    save = sf.default_save()
    save["quests"].update(bridge=0, repair=0)
    saves = saves or {i: copy.deepcopy(save) for i in range(guests + 1)}
    world = World(seed, {i: (lambda *a: NightNode(*a, saves)) for i in range(guests + 1)}, **{"jitter": 20, **faults})
    for game in world.games.values():
        game.node.configure(time=EVENING)
        game.feature = NightDriver(game)
    ts.wait_ready(world)
    world.run(2000)
    return world, ts.nodes(world)


STEPS = {
    "talk": (lambda f: f.hand_in("arrival"), lambda s: s["quests"]["arrival"] == 2),
    "scene": (lambda f: f.watch("fire_seal"), lambda s: "fire_seal" in s["scenes"] and s["quests"].get("dragon") == 1),
    "turn-in box": (lambda f: f.hand_in("bridge"), lambda s: s["quests"]["bridge"] == 1),
    "repair": (lambda f: f.hand_in("repair"), lambda s: s["quests"]["repair"] == 1),
    "seal": (lambda f: f.watch("break_seal"), lambda s: "break_seal" in s["scenes"]),
}


def take_steps(players):
    for i, (act, _has) in enumerate(STEPS.values()):
        act(players[i % len(players)].fake)


def missing(save):
    return [name for name, (_act, has) in STEPS.items() if not has(save)]


def now(node):
    return node.fake.export(node.counters())


def finish_day(world, players, awake):
    for n in awake:
        n.go_to_bed()
    cl.run_until(world, lambda: all(n.mornings for n in players), 30000, "the night never ends")


def check_night(world, players):
    host = players[0]
    assert not missing(host.last_save), ("not in the night's save", missing(host.last_save))
    world.run(4000)
    assert not any(missing(now(n)) for n in players), ("the morning after", [missing(now(n)) for n in players])
    assert all(v == 1 for n in players for v in n.fake.granted.values()), [n.fake.granted for n in players]
    ts.assert_clean(world)
    saves = {i: copy.deepcopy(host.last_save) for i in range(2)}
    _world, again = night_world(91, 1, saves)
    assert not any(missing(now(n)) for n in again), "gone when everybody quits in the morning and plays on later"


def test_the_host_lies_in_bed():
    for guests in (1, 3):
        world, players = night_world(11, guests)
        host, *others = players
        host.go_to_bed()
        world.run(1500)
        assert host.popup("mistrimulti/sleep_wait_title"), "the host waits in bed"
        take_steps(others)
        world.run(5000)
        assert not missing(now(host)), ("waits until the host gets up", missing(now(host)))
        finish_day(world, players, others)
        check_night(world, players)
    print("PASS: story steps friends finish while the host lies in bed are in that night's save")


def test_the_host_was_knocked_out():
    world, players = night_world(12, 2)
    host, *others = players
    host.pass_out()
    cl.run_until(world, lambda: host.rt["clock"]["holding"], 5000, "the host waits on the end-of-day screen")
    take_steps(others)
    world.run(3000)
    finish_day(world, players, others)
    check_night(world, players)
    print("PASS: story steps finished while the host waits on the end-of-day screen are in the save and paid once")


def test_back_to_the_title_and_in_again():
    for who in (0, 1):
        world, players = night_world(13)
        me, other = players[who], players[1 - who]
        world.run(14000)
        me.fake.talking = True
        world.run(1000)
        me.fake.talking = False
        world.run(1000)
        me.rt["epoch"] = world.new_epoch()
        me.call("mistrimulti_events_reset")
        world.run(6000)
        assert all(n.rt["story"]["ready"] for n in players), (who, "the story stands still after the title")
        other.fake.hand_in("arrival")
        world.run(5000)
        assert [n.fake.level("arrival") for n in players] == [2, 2], (who, [n.fake.level("arrival") for n in players])
    print("PASS: the story goes on at once for a host or guest who was back at the title")


def test_a_step_that_ends_the_guests_day():
    def last_seal(guest):  # its scene ends the day of the player who watches it: the day's screen opens a frame before the step counts
        def counts():
            guest.fake.watch("break_seal")
            guest.fake.mist["last_cutscene"] = None
        guest.fake.mist["last_cutscene"] = guest.fake.scene_struct("break_seal")
        guest.ari["end_of_day_status"] = 0
        guest.ending = True
        guest.open_eod()
        guest.later(60, counts)

    def step_and_bed(guest):
        guest.fake.watch("break_seal")
        guest.go_to_bed()

    for name, act in (("the last seal", last_seal), ("a step just before bed", step_and_bed)):
        for others in ("awake", "in bed", "knocked out"):
            world, players = night_world(14, 2, loss=0.05)
            host, guest, friend = players
            for n in (host, friend) if others != "awake" else ():
                n.go_to_bed() if others == "in bed" else n.pass_out()
            world.run(3000)
            act(guest)
            world.run(4000 if others == "awake" else 0)
            finish_day(world, players, (host, friend) if others == "awake" else ())
            assert "break_seal" in host.last_save["scenes"], (name, others, "not in the night's save")
            world.run(4000)
            ts.assert_clean(world)
    print("PASS: a guest's step that ends its day, or comes right before bed, is in that night's save")


TESTS = [test_a_step_that_ends_the_guests_day, test_the_host_lies_in_bed, test_the_host_was_knocked_out, test_back_to_the_title_and_in_again]
if __name__ == "__main__":
    for test in TESTS:
        if len(sys.argv) < 2 or test.__name__ in sys.argv[1:]:
            test()
    print("ALL PASS")
