import json
import sys

from event_sim import World
import gml_subset as gml
import test_progress as tp

ALICE, BOB, CAROL, HOST = tp.ALICE, tp.BOB, tp.CAROL, tp.HOST
CARA, DAN = 2, 3
OPTIONS = "data/worlds/" + tp.WORLD + "/options.json"
SEPARATE, ONE = "separate", "one"


# The game around a proposal

class Npc(gml.GInstance):
    pass


class MarriageNode(tp.ProgressNode):
    extra_files = tp.ProgressNode.extra_files + ("MistriMultiMarriage.gml",)

    def builtins(self):
        b = super().builtins()
        e = self.engine
        e.rings = getattr(e, "rings", 1)
        self.notes, self.popups, self.scene, self.distance = [], [], None, 20
        b["mmapi_log_info"] = lambda *a: None
        b["ANCHOR"].update(wrap_for_local=lambda t: t, popup_is_open=lambda: False, get_menu=lambda kind: None)
        b.update({"create_notification": self.notes.append, "Menu": gml.GStruct(Textbox=1), "MultipleChoicePopup": self.popup,
                  "obj_ari": gml.GInstance(x=0, y=0), "instance_exists": lambda o: o != 2 and o is not None,
                  "point_distance": lambda *a: self.distance, "string_upper": str.upper, "game_paused": lambda: False,
                  "local_get": lambda key: key, "mistrimulti_menu_t": lambda t: t, "mistrimulti_widen_choices": lambda *a: None})
        e.ari["end_of_day_status"] = None
        return b

    def popup(self, title):
        p = gml.GStruct(title=title)
        p.options = []
        p["option"] = lambda label, fn, args: p.options.append((label, fn, args))
        self.popups.append(p)
        return p

    def choose(self, text):
        for label, fn, args in self.popups[-1].options:
            if label.startswith(text):
                return self.interp.invoke(fn, list(args))
        raise AssertionError((text, self.popups[-1].options))

    def status(self, index=CARA):
        return self.engine.facts.get(tp.NPCS[index] + "_status")

    def date(self, index=CARA):
        self.engine.facts[tp.NPCS[index] + "_status"] = "dating"

    def offered(self, index):
        taken = [s for i in range(len(tp.NPCS)) for s in [self.status(i)] if s in ("fiance", "spouse")]
        return self.engine.rings > 0 and self.status(index) == "dating" and not taken

    def propose(self, index=CARA):
        assert self.offered(index), "the game does not show the prompt"

        def talk():
            assert not self.engine.mist_running
            self.scene = index
            self.engine.mist_running = True
        act = gml.GStruct(callback=talk, can_interact_callback=lambda: self.offered(index))
        got = self.interp.call("mistrimulti_marry_press", gml.GStruct(local_key="misc_local/propose", interaction=act,
                                                                    subject=Npc(npc_id=index, x=0, y=0)))
        if got is not False:
            talk()
        return got

    def answer(self, yes=True):
        assert self.scene is not None, ("no proposal is running", self.notes)
        index, self.scene, self.engine.mist_running = self.scene, None, False
        if yes:
            self.engine.facts[tp.NPCS[index] + "_status"] = "fiance"
            self.engine.rings = 0

    def said(self, text):
        return [n for n in self.notes if text in n]


class Driver(tp.Driver):
    def __init__(self, game):
        super().__init__(game)
        self.node.interp.call("mistrimulti_marry_register_events")
        self.forged = None

    def frame(self):
        f = super().frame()
        if self.forged is not None:
            f["o"] = self.forged
        elif self.node.rt["mode"] == "host" and self.node.rt.get("world_opts") is not None:
            f["o"] = self.node.rt["world_opts"]
        return f

    def tick(self, now):
        super().tick(now)
        self.node.interp.call("mistrimulti_marry_tick")


def start(seed, guests=2, mode=None, **faults):
    tp.FILESYSTEMS.clear()
    tp.ENGINES.clear()
    tp.UIDS.clear()
    tp.UIDS.update({1: ALICE, 2: BOB, 3: CAROL})
    world = World(seed, {i: MarriageNode for i in range(guests + 1)}, **faults)
    for game in world.games.values():
        game.feature = Driver(game)
    world.run(4000)
    ns = tp.nodes(world)
    for n in ns[1:]:
        tp.wait_ready(world, n)
    if mode:
        ns[0].call("mistrimulti_marry_choose", mode)
    world.run(6000)
    return world, ns


def restart(world, slot):
    tp.ENGINES.pop(slot, None)
    game = world.start(slot)
    game.feature = Driver(game)
    return game.node


def dating(world, ns, index=CARA):
    for n in ns:
        n.date(index)
    world.run(9000)


def mode(node):
    return node.call("mistrimulti_marry_mode")


def holds(host):
    return {k: v["uid"] for k, v in host.call("mistrimulti_marry_debug")["holds"].items()}


# Default

def test_default_is_unchanged():
    world, ns = start(1, loss=0.1, jitter=40)
    host, alice, bob = ns
    assert [mode(n) for n in ns] == [SEPARATE] * 3 and json.loads(host.fs.files[OPTIONS])["marriage"] == SEPARATE
    host.fs.files["data/worlds/old/options.json"] = '{"v":1,"hearts":"shared","build":"host"}'
    old = host.call("mistrimulti_world_options_load", "data/worlds/old")
    assert (old["hearts"], old["build"], old["marriage"]) == ("shared", "host", SEPARATE), "a world made before the option"
    dating(world, ns)
    sent = [n.rt["ev"]["next_request"] for n in ns]
    for n in ns:
        assert n.propose() is None, "the game's own press, untouched"
    world.run(3000)
    assert [n.rt["ev"]["next_request"] for n in ns] == sent and holds(host) == {}, "nothing is asked"
    for n in ns:
        n.answer()
    world.run(12000)
    assert [n.status() for n in ns] == ["fiance"] * 3
    for n in ns:
        n.engine.facts["cara_status"] = "spouse"
    world.run(12000)
    assert tp.spouses(host) == {"cara": sorted([HOST, ALICE, BOB])}
    assert all(not n.notes for n in ns), [n.notes for n in ns]
    tp.no_errors(world)
    print("PASS: marriage: separate is the default (also for older worlds): proposals ask nobody and several players marry one villager")


# One player per villager

def test_blocked_proposal_keeps_the_ring():
    world, ns = start(2, mode=ONE, loss=0.1, jitter=40)
    host, alice, bob = ns
    assert [mode(n) for n in ns] == [ONE] * 3
    dating(world, ns)
    assert alice.propose() is False and alice.scene is None, "the host is asked first"
    world.run(2000)
    assert alice.scene == CARA, "the proposal goes on by itself"
    alice.answer()
    world.run(12000)
    assert holds(host) == {}, "the record speaks for itself now"
    assert host.propose() is False and host.scene is None and host.said("already engaged")
    assert bob.propose() is False
    world.run(2000)
    assert bob.scene is None and bob.said("already engaged") and bob.said("keep your ring")
    alice.engine.facts["cara_status"] = "spouse"
    world.run(12000)
    assert bob.propose() is False and host.propose() is False
    world.run(2000)
    assert bob.scene is None and host.scene is None and bob.said("already married") and host.said("already married")
    assert host.engine.rings == bob.engine.rings == 1 and host.status() == bob.status() == "dating", "ring and romance stay"
    bob.date(DAN)
    world.run(9000)
    assert bob.propose(DAN) is False
    world.run(2000)
    bob.answer()
    world.run(9000)
    assert bob.status(DAN) == "fiance", "another villager is free"
    alice.engine.facts["cara_status"] = "best_friend"
    world.run(12000)
    assert host.propose() is None, "free again after a break-up"
    tp.no_errors(world)
    print("PASS: marriage: one per villager refuses a taken villager with a message; the ring and the dating stay; others are free")


def test_simultaneous_proposals():
    for seed in range(5):
        world, ns = start(10 + seed, mode=ONE, loss=0.15, dup=0.1, jitter=60)
        host, alice, bob = ns
        dating(world, ns)
        assert alice.propose() is False and bob.propose() is False
        world.run(4000)
        won = [n for n in (alice, bob) if n.scene == CARA]
        assert len(won) == 1, (seed, alice.notes, bob.notes)
        lost = bob if won[0] is alice else alice
        assert lost.said("proposing to Cara right now") and lost.engine.rings == 1
        assert host.propose() is False and host.said("proposing to Cara")
        world.run(150000 if seed == 0 else 5000)
        assert lost.propose() is False
        world.run(3000)
        assert lost.scene is None, "a long scene keeps its place"
        won[0].answer()
        world.run(12000)
        assert lost.propose() is False
        world.run(3000)
        assert lost.scene is None and sorted(str(n.status()) for n in ns) == ["dating", "dating", "fiance"]
        tp.no_errors(world)
    world, ns = start(30, mode=ONE)
    host, alice, bob = ns
    dating(world, ns)
    assert alice.propose() is False and host.propose() is None
    world.run(3000)
    assert host.scene == CARA and alice.scene is None and alice.said("proposing to Cara")
    print("PASS: marriage: of proposals at the same moment the host lets exactly one through (bad network, long scene, host included)")


def test_a_no_frees_the_villager():
    world, ns = start(40, mode=ONE)
    host, alice, bob = ns
    dating(world, ns)
    alice.propose()
    world.run(2000)
    alice.answer(yes=False)
    world.run(2000)
    assert holds(host) == {"cara": ALICE}
    world.run(12000)
    assert holds(host) == {} and alice.engine.rings == 1 and bob.propose() is False
    world.run(2000)
    assert bob.scene == CARA
    bob.answer(yes=False)
    world.run(14000)
    assert host.propose() is None
    host.answer(yes=False)
    world.run(14000)
    assert holds(host) == {}
    print("PASS: marriage: a proposal that is not finished frees the villager for the others")


def test_outage():
    world, ns = start(50, mode=ONE)
    host, alice, bob = ns
    dating(world, ns)
    world.net.partition(0, 1)
    alice.propose()
    world.run(4000)
    assert alice.scene is None and alice.propose() is False and alice.said("Waiting for the host")
    world.run(16000)
    assert alice.propose() is False and alice.said("cannot be reached") and alice.engine.rings == 1 and mode(alice) == ONE
    world.net.partition(0, 1, False)
    world.run(9000)
    assert alice.scene is None and alice.said("You can propose to Cara now"), alice.notes
    assert alice.propose() is None, "allowed already: no second question"
    world.net.partition(0, 1)
    world.run(60000)
    alice.answer()
    world.net.partition(0, 1, False)
    world.run(15000)
    assert bob.propose() is False
    world.run(3000)
    assert bob.said("already engaged") and tp.claims(host)["cara"] == sorted([HOST, ALICE, BOB])
    print("PASS: marriage: without the host a proposal waits, nothing is taken; a place already given survives a cut")


def test_walking_away_never_starts_a_scene():
    world, ns = start(55, mode=ONE)
    host, alice, bob = ns
    dating(world, ns)
    alice.propose()
    alice.distance = 500
    world.run(2000)
    assert alice.scene is None and alice.said("You can propose to Cara now")
    world.run(13000)
    assert holds(host) == {}
    print("PASS: marriage: a player who walked away is told instead of being pulled into the scene")


# Existing marriages, joining later, the setting

def test_existing_double_marriage_stays():
    world, ns = start(60)
    host, alice, bob = ns
    for n, s in ((host, "spouse"), (alice, "spouse"), (bob, "fiance")):
        n.engine.facts["cara_status"] = s
    world.run(12000)
    before = tp.spouses(host)
    assert before == {"cara": sorted([HOST, ALICE])}
    host.call("mistrimulti_marry_choose", ONE)
    world.run(12000)
    assert [n.status() for n in ns] == ["spouse", "spouse", "fiance"] and tp.spouses(host) == before
    assert alice.said("Marriages and engagements that exist stay")
    bob.engine.facts["cara_status"] = "spouse"
    world.run(12000)
    assert tp.spouses(host) == {"cara": sorted([HOST, ALICE, BOB])}, "an engagement made before goes on to its wedding"
    host2 = restart(world, 0)
    host2.engine.facts["cara_status"] = "spouse"
    world.run(12000)
    assert mode(host2) == ONE and tp.spouses(host2) == {"cara": sorted([HOST, ALICE, BOB])}
    assert alice.status() == bob.status() == "spouse"
    host2.call("mistrimulti_marry_choose", SEPARATE)
    world.run(3000)
    assert mode(alice) == SEPARATE and tp.spouses(host2) == {"cara": sorted([HOST, ALICE, BOB])}
    print("PASS: marriage: double marriages and engagements that exist stay whatever is chosen, also after a host restart")


def test_late_joiner_and_absent_spouse():
    world, ns = start(70, guests=1, mode=ONE)
    host, alice = ns
    dating(world, ns)
    alice.propose()
    world.run(2000)
    alice.answer()
    world.run(9000)
    alice.engine.facts["cara_status"] = "spouse"
    world.run(9000)
    del world.games[1], world.net.helpers[1]
    world.run(15000)
    world.impls[2] = MarriageNode
    bob = restart(world, 2)
    tp.wait_ready(world, bob)
    world.run(3000)
    assert mode(bob) == ONE and not bob.said("The host now"), "a joiner follows the choice without a notice"
    assert "one player per villager" in bob.call("mistrimulti_marry_status_text")
    bob.date()
    world.run(6000)
    assert bob.propose() is False
    world.run(2000)
    assert bob.scene is None and bob.said("already married"), "the spouse's player is away"
    host2 = restart(world, 0)
    host2.date()
    world.run(14000)
    assert mode(host2) == ONE and host2.propose() is False, "remembered with the world"
    bob.notes.clear()
    assert bob.propose() is False
    world.run(3000)
    assert bob.scene is None and bob.said("already married")
    print("PASS: marriage: late joiners follow the host's choice; a marriage counts while its player is away and after a host restart")


def test_setting_popup():
    world, ns = start(80)
    host, alice, bob = ns
    alice.call("mistrimulti_marry_hotkey")
    assert not alice.popups and alice.said("Only the host")
    assert alice.call("mistrimulti_world_options_set", "marriage", ONE) is False
    alice.call("mistrimulti_marry_choose", ONE)
    assert mode(alice) == SEPARATE
    host.engine.mist_running = True
    host.call("mistrimulti_marry_hotkey")
    assert not host.popups, "not during a scene"
    host.engine.mist_running = False
    host.call("mistrimulti_marry_hotkey")
    assert [o[0] for o in host.popups[-1].options] == ["Separate (now)", "One per villager", "misc_local/cancel"]
    host.choose("misc_local/cancel")
    assert mode(host) == SEPARATE and not host.notes
    host.choose("One")
    world.run(2000)
    assert [mode(n) for n in ns] == [ONE] * 3 and json.loads(host.fs.files[OPTIONS])["marriage"] == ONE
    assert len(alice.said("The host now")) == len(bob.said("The host now")) == 1
    host.call("mistrimulti_marry_hotkey")
    assert [o[0] for o in host.popups[-1].options][:2] == ["Separate", "One per villager (now)"]
    host.choose("Separate")
    world.run(2000)
    assert [mode(n) for n in ns] == [SEPARATE] * 3
    print("PASS: marriage: the host picks in a popup, it is stored with the world and told to the guests; guests cannot change it")


# Hostile data

BAD = ["together", "", "ONE", 1, True, None, [], {}, ["one"], {"one": 1}, "x" * 4000]


def test_bad_values_are_ignored():
    world, ns = start(90, mode=ONE)
    host, alice, bob = ns
    for value in BAD:
        assert host.call("mistrimulti_world_options_clean", {"marriage": value, "hearts": "shared"})["marriage"] == SEPARATE, value
        world.games[0].feature.forged = {"v": 1, "hearts": "own", "build": "all", "marriage": value}
        world.run(400)
        assert mode(alice) == mode(bob) == ONE, ("the last good value stays", value)
    for o in ("x", 5, None, [], {}):
        world.games[0].feature.forged = o
        world.run(400)
        assert mode(alice) == ONE, o
    world.games[0].feature.forged = None
    world.games[1].feature.forged = {"v": 1, "marriage": SEPARATE}
    world.run(2000)
    assert mode(host) == mode(bob) == ONE, "only the host's value counts"
    for text in ("{broken", "[]", '{"marriage":"together"}', '{"marriage":7}'):
        host.fs.files["data/worlds/bad/options.json"] = text
        assert host.call("mistrimulti_world_options_load", "data/worlds/bad")["marriage"] == SEPARATE, text
    tp.no_errors(world)
    print("PASS: marriage: bad values from the network or a damaged file are ignored; another guest's value never counts")


def test_hostile_requests():
    world, ns = start(95, mode=ONE)
    host, alice, bob = ns
    dating(world, ns)
    for data in (None, 5, "x", [], {}, {"a": "ask"}, {"a": "ask", "n": 2}, {"a": "ask", "n": "nobody"}, {"a": [], "n": "cara"},
                 {"a": "take", "n": "cara"}, {"a": "free", "n": "x" * 500}):
        bob.call("mistrimulti_event_request", "marry_ask", data)
        world.run(300)
    assert holds(host) == {}
    alice.propose()
    world.run(2000)
    bob.call("mistrimulti_event_request", "marry_ask", {"a": "free", "n": "cara"})
    world.run(2000)
    assert holds(host) == {"cara": ALICE}, "nobody frees another player's place"
    for name in ("bob", "dan", "alice"):
        bob.call("mistrimulti_event_request", "marry_ask", {"a": "ask", "n": name})
        world.run(1000)
    assert holds(host) == {"cara": ALICE, "alice": BOB}, "one place a player"
    host.call("mistrimulti_romance_apply", BOB, host.data([{"status": "fiance"}, {"status": "fiance"}, {"status": "dating"}, {"status": "spouse"}]))
    assert tp.registry(host.rt["romance_promised"]) == {"dan": [BOB]}, "a record promises one villager"
    alice.call("mistrimulti_marry_reply", 0, alice.data({"ok": True}), alice.data({"id": "forged"}))
    assert alice.scene == CARA
    tp.no_errors(world)
    print("PASS: marriage: forged requests and answers change nothing, and one player can hold one villager at most")


def test_an_engagement_and_its_day_are_stored_together():
    for off in (0, 1500, 3000, 4500):
        world, ns = start(500 + off, guests=1, mode="one")
        host, alice = ns
        dating(world, ns)
        world.run(off)
        alice.propose()
        for _ in range(100):
            if alice.scene is not None:
                break
            world.run(50)
        alice.answer()
        today = alice.engine.calendar["time"]
        alice.engine.ari["proposal_date"], alice.engine.ari["wedding_date"] = today, today + 5
        half = 0
        for _ in range(100):
            status = tp.core_file(host, ALICE)["data"]["relations"][CARA]["status"]
            day = tp.stored(host, ALICE)["data"]["sections"]["romance"].get("wedding_date")
            if (status, day) == ("fiance", today + 5):
                break
            half += (status == "fiance") != (day is not None)
            world.run(100)
        else:
            raise AssertionError((off, status, day))
        assert half <= 5, (off, half, "the status and the wedding day reached the host far apart")
        tp.no_errors(world)
    print("PASS: marriage: a guest's engagement and its wedding day reach the host together")


if __name__ == "__main__":
    tests = [value for name, value in list(globals().items()) if name.startswith("test_")]
    only = sys.argv[1:]
    for test in tests:
        if not only or test.__name__ in only:
            test()
    if not only:
        print("ALL PASS")
