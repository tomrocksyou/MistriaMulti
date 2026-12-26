"""Heart-gated world content is unlocked for everybody once one player has it (MistriMultiHeartUnlocks.gml), running the real GML.

    python3 tests/test_heart_unlocks.py [test_name ...]

MistriMultiStory.gml and MistriMultiHeartUnlocks.gml run unmodified in tests/gml_subset.py on the event layer, over the
simulated helpers and lossy network of tests/event_sim.py, on the story stand-in of tests/story_fake.py extended with the
parts the heart unlocks touch: requirement aliases like the game's (a flower pot that grows with one villager's heart events,
a tree that needs 5 hearts, a glade behind an eight-heart event, a romantic last stage), a world mod that reads an eight-heart
event, a store item, a story quest step that needs two eight-heart events, and every villager's hearts. Requirements are
evaluated here the way the game's `requirements_pass` does it (Requirements.gml), on the very arrays the GML rewrote.
"""
import copy
import sys

import gml_subset as gml
import story_fake as sf
from story_fake import A, G, Fake, PRELUDE, default_save, STORY, HEART, T_GENERAL
from test_story import StoryNode, Driver, nodes, settle, wait_ready, restart, play, SECOND
from event_sim import World

# ---- the game's requirement kinds that matter here (the stand-in's first 15 are story_fake's) --------------------------------

(R_HEARTS, R_PARTNER, R_BESTF, R_DATING, R_DATING_SOMEONE, R_SPOUSE, R_HAS_SPOUSE, R_HAS_FIANCE, R_HAS_BF, R_HAS_ITEM,
 R_HAS_GOLD, R_SHIPPED_TAG, R_SHIPPED_ITEM, R_DEFEATED, R_CUSTOM) = range(15, 30)
(A_PLANT0, A_PLANT2, A_PLANT3R, A_TREE_PLANTED, A_TREE_MID, A_GLADE) = range(30, 36)
R_SCENE_PLAYING = 36
R_LEN = 37
sf.R_LEN = R_LEN                       # the stand-in sizes every requirement array from this

ADELINE, EILAND, JUNIPER, HAYDEN = 0, 1, 2, 4
WM_GLADE, WM_ROOM, WM_ROOM_SCENE = 4, 5, 6       # after story_fake's four world mods

REQUIREMENT = G(LEN=R_LEN, Or=sf.R_OR, SeenCutscene=sf.R_SEEN, WorldFactIs=sf.R_FACT, BrokeFireSeal=sf.R_FIRE,
                SeridiaTransformed=sf.R_SERIDIA, SaturdayMarketUnlocked=sf.R_MARKET, SuppliedItems=sf.R_SUPPLY,
                Invert=sf.R_INVERT, QuestIsAtStage=sf.R_QSTAGE, QuestIsActive=sf.R_QACTIVE, CompletedQuest=sf.R_QDONE,
                ReachedHeartLevel=R_HEARTS, IsPartner=R_PARTNER, IsBestFriend=R_BESTF, IsDating=R_DATING,
                IsDatingSomeone=R_DATING_SOMEONE, IsSpouse=R_SPOUSE, HasSpouse=R_HAS_SPOUSE, HasFiance=R_HAS_FIANCE,
                HasBestFriend=R_HAS_BF, HasItem=R_HAS_ITEM, HasGold=R_HAS_GOLD, ShippedTag=R_SHIPPED_TAG,
                ShippedItem=R_SHIPPED_ITEM, DefeatedMonster=R_DEFEATED, Custom=R_CUSTOM, SceneIsPlaying=R_SCENE_PLAYING)

# Heart events, as the game's data has them: test_target "none", no heart_level_changes field in the data; the eight-heart
# events of Eiland and Balor carry a romantic_choice_warning, Juniper's (here) does not, so only the name tells it is one.
HEART_SCENES = {
    "adeline_two_hearts": dict(target=T_GENERAL, items=[("peat", 5)]),
    "adeline_six_hearts": dict(target=T_GENERAL),
    "hayden_four_hearts": dict(target=T_GENERAL),
    "eiland_eight_hearts": dict(target=T_GENERAL, warning=EILAND),
    "juniper_eight_hearts": dict(target=T_GENERAL),
}
sf.SCENES.update(HEART_SCENES)
sf.QUEST_DEFS["tablet"] = dict(cat=STORY, tasks=3)          # "The Dragonsworn Tablet"
sf.QUEST_DEFS["heart_q"] = dict(cat=HEART, tasks=1)         # a heart quest: never touched


def r(**kw):
    """req(seen=[...], hearts=[[npc, n]], ...) with names for the fields used here."""
    names = {"seen": sf.R_SEEN, "fact": sf.R_FACT, "hearts": R_HEARTS, "partner": R_PARTNER, "dating_someone": R_DATING_SOMEONE,
             "item": R_HAS_ITEM, "tree_planted": A_TREE_PLANTED, "glade": A_GLADE, "or_": sf.R_OR, "playing": R_SCENE_PLAYING,
             "active": sf.R_QACTIVE}
    out = A([None] * R_LEN)
    for k, v in kw.items():
        out[names[k]] = A(v) if isinstance(v, list) else v
    return out


class HeartFake(Fake):
    def __init__(self, save):
        super().__init__(save)
        self.hearts = {int(k): v for k, v in save.get("hearts", {}).items()}
        self.qcache = {}
        for i, npc in enumerate(self.npcs):
            npc["heart_level"] = lambda i=i: self.hearts.get(i, 0)

    def quest_struct(self, name):
        # The game parses its quests once; the GML rewrites the parsed task requirements in place.
        if name not in self.qcache:
            q = super().quest_struct(name)
            if name == "tablet":
                q.tasks["get"](0).requirements[R_HEARTS] = A([A([JUNIPER, 2])])     # with an item: the quest code takes it
                q.tasks["get"](0).requirements[R_HAS_ITEM] = A([A(["tablet_rubbing", 1])])
                q.tasks["get"](1).requirements[sf.R_SEEN] = A(["eiland_eight_hearts", "juniper_eight_hearts"])
            if name == "heart_q":
                q.tasks["get"](0).requirements[sf.R_SEEN] = A(["adeline_two_hearts"])
            self.qcache[name] = q
        return self.qcache[name]

    def export(self, counters=None):
        out = super().export(counters)
        out["hearts"] = dict(self.hearts)
        return out

    def builtins(self):
        out = super().builtins()
        aliases = out["REQUIREMENT_ALIASES"]
        aliases[A_PLANT0] = r(seen=["adeline_two_hearts"])
        aliases[A_PLANT2] = r(seen=["adeline_six_hearts"])
        aliases[A_PLANT3R] = r(partner=[ADELINE])
        aliases[A_TREE_PLANTED] = r(seen=["hayden_four_hearts"])
        aliases[A_TREE_MID] = r(hearts=[A([HAYDEN, 5])], tree_planted=True)
        aliases[A_GLADE] = r(seen=["eiland_eight_hearts"])
        self.aliases = aliases
        mods = out["WORLD_MODS"]
        mods.append(G(requirements=r(glade=True)))                            # the Dragonsworn Glade
        mods.append(G(requirements=r(seen=["juniper_eight_hearts"])))         # a room that changes after an eight-heart event
        # ... and its look while the event plays or the heart quest that leads to it is active (Balor's room, world_mod.toml:258)
        mods.append(G(requirements=r(or_=[r(playing="juniper_eight_hearts"), r(active=["heart_q"])])))
        self.mods = mods
        self.stores = A([G(categories=A([G(
            constant_stock=A([G(item="wildberry_pie", requirements=r(seen=["adeline_two_hearts"])),
                              G(item="bath_soap", requirements=r(dating_someone=True, seen=["adeline_two_hearts"]))]),
            random_stock=A([G(item="hayden_cheese", requirements=r(hearts=[A([HAYDEN, 5])]))]),
            seasonal=A([A([]), A([G(item="summer_tea", requirements=r(seen=["hayden_four_hearts", "narrows_secret"]))]), A([]), A([])]),
        )]))])
        out.update({
            "Requirement": REQUIREMENT, "WorldMod": G(LEN=7), "Store": G(LEN=1), "STORES": self.stores,
            "QuestCategory": G(Story=STORY, Crown=sf.CROWN, Heart=HEART, LEN=6),
            "is_numeric": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
        })
        return out

    # -- the game's requirements_pass (Requirements.gml), on the arrays the GML rewrote --------------------------------
    def status(self, npc):
        return self.facts.get(sf.NAMES[npc] + "_status")

    def passes(self, rq):
        if isinstance(rq, int):
            return self.passes(self.aliases[rq])
        for i in range(R_LEN):
            v = rq[i]
            if v is None or (isinstance(v, list) and len(v) == 0 and i not in (sf.R_OR, R_DATING_SOMEONE)):
                continue
            if not self.check(i, v):
                return False
        return True

    def check(self, i, v):
        if i == sf.R_OR:
            return any(self.passes(s) for s in v)
        if i == sf.R_INVERT:
            return not self.passes(v)
        if i == sf.R_SEEN:
            return all(s in self.history for s in v)
        if i == sf.R_FACT:
            return all(self.facts.get(p[0]) == p[1] for p in v)
        if i == R_HEARTS:
            return all(self.hearts.get(int(p[0]), 0) >= p[1] for p in v)
        if i == R_PARTNER:
            return all(self.status(n) in ("dating", "fiance", "spouse") for n in v)
        if i == R_DATING_SOMEONE:
            return any(self.status(n) == "dating" for n in range(sf.NPC_COUNT))
        if i == R_SCENE_PLAYING:
            return self.scene_running and self.active_scene == v
        if i == sf.R_QACTIVE:
            return all(q in self.active for q in v)
        if i == R_HAS_ITEM:
            return all(self.items.get(p[0], 0) >= p[1] for p in v)
        if self.aliases[i] is not None:
            return self.passes(self.aliases[i])
        raise AssertionError("requirement kind %d is not modelled" % i)

    def stock(self):
        cat = self.stores[0].categories[0]
        entries = list(cat.constant_stock) + list(cat.random_stock) + [e for s in cat.seasonal for e in s]
        return sorted(e.item for e in entries if self.passes(e.requirements))

    def unlocks(self):
        """What a player sees of the shared world: the pot, the tree, the glade, the room, the shop, the quest step."""
        return {"pot": [a for a in (A_PLANT0, A_PLANT2, A_PLANT3R) if self.passes(a)],
                "tree": [a for a in (A_TREE_PLANTED, A_TREE_MID) if self.passes(a)],
                "glade": self.passes(self.mods[WM_GLADE].requirements), "room": self.passes(self.mods[WM_ROOM].requirements),
                "room_scene": self.passes(self.mods[WM_ROOM_SCENE].requirements),
                "shop": self.stock(), "tablet": self.passes(self.quest_struct("tablet").tasks["get"](1).requirements)}


class HeartNode(StoryNode):
    extra_files = ("MistriMultiStory.gml", "MistriMultiHeartUnlocks.gml")
    prelude = (PRELUDE,)

    def builtins(self):
        self.fake = HeartFake(copy.deepcopy(self.saves.get(self.slot) or default_save()))
        out = self.fake.builtins()
        out["CURRENT_LOCATION_ID"] = self.fake.room
        return out


def make_world(seed, guests=2, saves=None, **faults):
    saves = {} if saves is None else saves
    impls = {i: (lambda slot, epoch, clock, log: HeartNode(slot, epoch, clock, log, saves)) for i in range(guests + 1)}
    world = World(seed, impls, **faults)
    world.saves = saves
    for game in world.games.values():
        game.feature = Driver(game)
    return world


def restart_node(world, slot):
    game = world.start(slot, lambda s, epoch, clock, log: HeartNode(s, epoch, clock, log, world.saves))
    game.feature = Driver(game)
    return game


def watch(world, slot, scene, hearts=None):
    """A player reaches the hearts and watches the heart event (the game's own scene clean-up, in that player's game only)."""
    f = world.games[slot].node.fake
    if hearts:
        f.hearts[hearts[0]] = max(f.hearts.get(hearts[0], 0), hearts[1])
    play(world, slot, scene, 1)


def plain(v):
    """GML arrays compare by identity: a plain copy for comparisons."""
    return [plain(x) for x in v] if isinstance(v, list) else v


NOTHING = {"pot": [], "tree": [], "glade": False, "room": False, "room_scene": False, "shop": [], "tablet": False}
HEART_NAMES = set(HEART_SCENES)


def own_history(n):
    return sorted(s for s in n.fake.history if s in HEART_NAMES)


def assert_clean(world):
    for game in world.games.values():
        debug = game.node.call("mistrimulti_events_debug")
        assert debug["errors"] == 0, (game.slot, debug, game.warnings[:3])
        assert not any("failed" in w or "could not" in w or "Heart unlocks" in w for w in game.warnings), (game.slot, game.warnings)
        hu = game.node.call("mistrimulti_heart_unlocks_debug")
        assert hu["error"] == "", (game.slot, hu)


# ---- tests ---------------------------------------------------------------------------------------------------------------------

def test_guest_unlocks_for_everyone():
    world = make_world(301, loss=0.05, jitter=30)
    wait_ready(world)
    settle(world, 2000)
    host, g1, g2 = nodes(world)
    for n in (host, g1, g2):
        assert n.fake.unlocks() == NOTHING, (n.slot, n.fake.unlocks())
    watch(world, 1, "adeline_two_hearts", (ADELINE, 2))
    watch(world, 1, "hayden_four_hearts", (HAYDEN, 5))
    settle(world, 5000)
    want = {"pot": [A_PLANT0], "tree": [A_TREE_PLANTED, A_TREE_MID], "glade": False, "room": False, "room_scene": False,
            "shop": ["hayden_cheese", "wildberry_pie"], "tablet": False}
    for n in (host, g1, g2):
        assert n.fake.unlocks() == want, (n.slot, n.fake.unlocks())
    # Nobody else watched anything and nobody else's friendship moved.
    assert own_history(g1) == ["adeline_two_hearts", "hayden_four_hearts"]
    assert own_history(host) == [] and own_history(g2) == []
    assert host.fake.hearts == {} and g2.fake.hearts == {} and g1.fake.hearts == {ADELINE: 2, HAYDEN: 5}
    assert "cutscene_seen_adeline_two_hearts" not in host.fake.facts and "cutscene_seen_adeline_two_hearts" not in g2.fake.facts
    assert host.fake.items == {} and g2.fake.items == {}, "the heart event's items stay with the player who watched it"
    assert host.fake.views == {} and g2.fake.views == {}
    # The season's stock still needs its other, non-heart scene; the world scene it reads is shared as before.
    play(world, 2, "narrows_secret", 1)
    settle(world, 5000)
    for n in (host, g1, g2):
        assert "summer_tea" in n.fake.stock(), n.slot
    # Hearts the guest reaches later (no new event) open the tree's middle stage for a host that had not the hearts either.
    assert host.fake.passes(A_TREE_MID) and not host.fake.passes(r(hearts=[A([HAYDEN, 5])]))
    assert_clean(world)
    print("PASS: a guest's heart events and hearts unlock the pot, the tree, the shop item for everybody; nobody else's hearts or history change")


def test_nested_or_groups():
    """A heart requirement inside an "or" group (also a nested one) is shared like a plain one."""
    world = make_world(63, guests=1)
    host = nodes(world)[0]
    fake = host.fake
    hu = host.data({"facts": {}, "rewritten": 0, "made": 0, "error": ""})
    inner = r(or_=[r(hearts=[A([HAYDEN, 5])]), r(seen=["narrows_secret"])])
    req = r(or_=[inner, r(partner=[ADELINE])])
    rewrite = lambda rq: host.call("__mistrimulti_hu_rewrite", rq, hu)
    assert not fake.passes(req)
    assert rewrite(req) is True
    assert "mm_hl_hayden_5" in hu["facts"], hu["facts"]
    assert not fake.passes(req)
    fake.facts["mm_hl_hayden_5"] = True
    assert fake.passes(req), "another player's hearts unlock the nested branch"
    once = gml.to_json(req)
    assert rewrite(req) is False and gml.to_json(req) == once, "a second session rewrites nothing"
    # A top-level heart part beside an "or" group: both are rewritten, once.
    both = r(hearts=[A([HAYDEN, 6])], or_=[r(seen=["adeline_two_hearts"]), r(seen=["narrows_secret"])])
    assert rewrite(both) is True
    fake.facts.update({"mm_hl_hayden_6": True, "mm_hs_adeline_two_hearts": True})
    assert fake.passes(both)
    once = gml.to_json(both)
    assert rewrite(both) is False and gml.to_json(both) == once
    # A requirement that also asks about romance stays as the game wrote it, its groups included.
    personal = r(dating_someone=True, or_=[r(hearts=[A([HAYDEN, 7])])])
    once = gml.to_json(personal)
    assert rewrite(personal) is False and gml.to_json(personal) == once
    print("PASS: heart requirements inside or-groups are shared")


def test_romance_stays_personal():
    world = make_world(302, loss=0.05, jitter=30)
    wait_ready(world)
    settle(world, 2000)
    host, g1, g2 = nodes(world)
    g1.fake.facts["adeline_status"] = "dating"
    watch(world, 1, "adeline_two_hearts", (ADELINE, 2))
    watch(world, 1, "adeline_six_hearts", (ADELINE, 6))
    settle(world, 5000)
    assert g1.fake.unlocks()["pot"] == [A_PLANT0, A_PLANT2, A_PLANT3R], "the partner sees the romantic stage"
    for n in (host, g2):
        assert n.fake.unlocks()["pot"] == [A_PLANT0, A_PLANT2], "the others see the stages a heart event opens, not the romantic one"
        assert "bath_soap" not in n.fake.stock(), "an item that also needs a romance stays with that player's own state"
    assert "bath_soap" in g1.fake.stock()
    # The romance gate itself was not rewritten.
    assert plain(g1.fake.aliases[A_PLANT3R][R_PARTNER]) == [ADELINE] and g1.fake.aliases[A_PLANT3R][sf.R_OR] is None
    soap = host.fake.stores[0].categories[0].constant_stock[1].requirements
    assert soap[sf.R_OR] is None and plain(soap[sf.R_SEEN]) == ["adeline_two_hearts"]
    # A quest step whose requirement the quest code consumes (an item) is left alone; heart quests are never touched.
    t0 = host.fake.quest_struct("tablet").tasks["get"](0).requirements
    assert t0[sf.R_OR] is None and plain(t0[R_HEARTS]) == [[JUNIPER, 2]]
    hq = host.fake.quest_struct("heart_q").tasks["get"](0).requirements
    assert hq[sf.R_OR] is None and plain(hq[sf.R_SEEN]) == ["adeline_two_hearts"]
    assert not host.fake.passes(hq), "a heart quest still needs the player's own heart event"
    assert_clean(world)
    print("PASS: romance, best-friend and item-taking gates and heart quests stay personal")


def test_eight_hearts_world_but_never_history():
    world = make_world(303, loss=0.05, jitter=30)
    wait_ready(world)
    settle(world, 2000)
    host, g1, g2 = nodes(world)
    # Both eight-heart events are read by world gates (the glade, a room). Juniper's has no romance warning: only its name says
    # it is a heart event, and it must not become a world scene that other players are made to have seen.
    for n in (host, g1, g2):
        assert n.call("mistrimulti_story_heart_scene", "juniper_eight_hearts") is True
        assert n.call("__mistrimulti_story_scene_world", n.rt["story"], "juniper_eight_hearts") is False
        assert n.call("__mistrimulti_story_scene_world", n.rt["story"], "eiland_eight_hearts") is False
    host.fake.quest_start("heart_q")             # the host is on the heart quest that leads to Juniper's event
    assert host.fake.unlocks()["room_scene"] and not g1.fake.unlocks()["room_scene"]
    watch(world, 1, "eiland_eight_hearts", (EILAND, 8))
    settle(world, 3000)
    assert host.fake.unlocks()["glade"] and g2.fake.unlocks()["glade"] and not host.fake.unlocks()["tablet"]
    watch(world, 2, "juniper_eight_hearts", (JUNIPER, 8))
    settle(world, 5000)
    for n in (host, g1, g2):
        u = n.fake.unlocks()
        assert u["glade"] and u["tablet"], "the story step needs two eight-heart events: one player saw one, another the other"
    # The room's "after the event" look is shared, except for a player whose own quest towards the event is still on: that player
    # keeps the "before" look, never both at once (the two replace the same layers).
    assert g1.fake.unlocks()["room"] and g2.fake.unlocks()["room"] and not g1.fake.unlocks()["room_scene"]
    assert host.fake.unlocks()["room_scene"] and not host.fake.unlocks()["room"], host.fake.unlocks()
    host.fake.hand_in("heart_q")                 # the host's quest is over (the game ends it with the event)
    assert host.fake.unlocks()["room"] and not host.fake.unlocks()["room_scene"]
    assert own_history(host) == [] and own_history(g1) == ["eiland_eight_hearts"] and own_history(g2) == ["juniper_eight_hearts"]
    for n in (host, g1, g2):
        assert not any(s in HEART_NAMES for s in n.rt["story"]["sc"]), "no heart event is in the world story's scenes"
    assert host.fake.views == {} and g1.fake.views == {"eiland_eight_hearts": 1}
    assert_clean(world)
    print("PASS: eight-heart events open the glade, the room and the story step for all, and stay out of everybody else's history")


def test_late_joiner():
    world = make_world(304, guests=3, loss=0.05, jitter=30)
    world.net.partition(0, 3)
    wait_ready(world, skip=3)
    host, g1, g2, g3 = nodes(world)
    watch(world, 1, "adeline_two_hearts", (ADELINE, 2))
    watch(world, 0, "eiland_eight_hearts", (EILAND, 8))
    g2.fake.hearts[HAYDEN] = 5                  # hearts alone, no event
    settle(world, 6000)
    assert g3.fake.unlocks() == NOTHING
    world.net.partition(0, 3, False)
    settle(world, 12000)
    u = g3.fake.unlocks()
    assert u["pot"] == [A_PLANT0] and u["glade"] and "hayden_cheese" in u["shop"] and "wildberry_pie" in u["shop"], u
    assert not u["tree"], "the tree's middle stage also needs the tree to be planted (a heart event nobody watched yet)"
    assert own_history(g3) == [] and g3.fake.hearts == {}
    assert_clean(world)
    print("PASS: late join: a game that arrives later gets every heart unlock at once")


def test_lossy_network():
    for seed in range(3):
        world = make_world(310 + seed, guests=3, loss=0.25, dup=0.1, jitter=60)
        wait_ready(world)
        host, g1, g2, g3 = nodes(world)
        watch(world, 1, "adeline_two_hearts", (ADELINE, 2))
        watch(world, 2, "hayden_four_hearts", (HAYDEN, 4))
        watch(world, 3, "adeline_six_hearts", (ADELINE, 6))
        g1.fake.hearts[HAYDEN] = 5
        settle(world, 20000)
        want = host.fake.unlocks()
        assert want["pot"] == [A_PLANT0, A_PLANT2] and want["tree"] == [A_TREE_PLANTED, A_TREE_MID], want
        for n in (g1, g2, g3):
            assert n.fake.unlocks() == want, (seed, n.slot, n.fake.unlocks(), want)
        assert own_history(host) == []
        assert_clean(world)
    print("PASS: lossy network: every game ends with the same unlocks, each player with their own history")


def test_host_restart():
    saves = {}
    world = make_world(320, saves=saves, loss=0.05, jitter=30)
    wait_ready(world)
    host, g1, g2 = nodes(world)
    saves[0] = host.fake.export(host.counters())                # the host saves before anything happened
    watch(world, 1, "adeline_two_hearts", (ADELINE, 2))
    settle(world, 5000)
    assert host.fake.unlocks()["pot"] == [A_PLANT0]
    # The host restarts from the older save: the guest who has the heart event tells the new host again.
    restart_node(world, 0)
    settle(world, 15000)
    host = nodes(world)[0]
    assert host.fake.unlocks()["pot"] == [A_PLANT0] and own_history(host) == []
    # The host saves now and restarts with every guest away: its own save keeps the unlock.
    saves[0] = host.fake.export(host.counters())
    assert "mm_hs_adeline_two_hearts" in saves[0]["facts"]
    world.net.partition(0, 1)
    world.net.partition(0, 2)
    restart_node(world, 0)
    settle(world, 5000)
    host = nodes(world)[0]
    assert host.fake.unlocks()["pot"] == [A_PLANT0], "the host's save holds the unlock without any guest"
    assert host.fake.hearts == {} and own_history(host) == []
    assert_clean(world)
    print("PASS: host restart: unlocks come back from the guests, and the host's own save keeps them")


def test_offline_and_idempotent():
    world = make_world(330, guests=1)
    host, g1 = nodes(world)
    # Before any pass (and in a game where nobody else plays) the game's own test is untouched.
    assert not host.fake.passes(A_PLANT0)
    host.fake.history.append("adeline_two_hearts")
    assert host.fake.passes(A_PLANT0)
    assert host.fake.aliases[A_PLANT0][sf.R_OR] is None, "nothing is rewritten before the story's data pass"
    wait_ready(world)
    settle(world, 2000)
    rq = host.fake.aliases[A_PLANT0]
    assert rq[sf.R_SEEN] is None and len(rq[sf.R_OR]) == 2 and plain(rq[sf.R_OR][0][sf.R_SEEN]) == ["adeline_two_hearts"]
    assert plain(rq[sf.R_OR][1][sf.R_FACT]) == [["mm_hs_adeline_two_hearts", True]]
    before = host.call("mistrimulti_heart_unlocks_debug")
    facts = sorted(host.call("mistrimulti_heart_unlocks_prepare"))
    after = host.call("mistrimulti_heart_unlocks_debug")
    assert after["rewritten"] == before["rewritten"] and sorted(after["facts"]) == facts, "a second pass changes nothing"
    assert facts == sorted(["mm_hs_adeline_two_hearts", "mm_hs_adeline_six_hearts", "mm_hs_hayden_four_hearts",
                            "mm_hl_hayden_5", "mm_hs_eiland_eight_hearts", "mm_hs_juniper_eight_hearts"]), facts
    # Leaving the world and coming back (a new story session) rebuilds the story's data; the facts are still world facts.
    host.call("__mistrimulti_story_reset", host.rt["story"])
    host.rt["story"]["data_ok"] = False
    host.call("__mistrimulti_story_data", host.rt["story"])
    assert all(f in host.rt["story"]["gate_facts"] for f in facts)
    assert_clean(world)
    print("PASS: the game's own test stays first; the rewrite is done once and survives a new session")


def test_hostile_claims():
    world = make_world(340, guests=1)
    wait_ready(world)
    settle(world, 2000)
    host, g1 = nodes(world)
    st = host.rt["story"]
    bad = {"q": [], "sc": ["adeline_two_hearts", "juniper_eight_hearts"],
           "f": ["mm_hs_nobody_hearts", "mm_hl_adeline_99", "adeline_status", "mm_hs_adeline_two_hearts"], "k": {}}
    out = host.call("mistrimulti_story_merge", gml.GStruct(copy.deepcopy(dict(st))), bad, True, 20)
    assert list(out["sc"]) == [] and list(out["f"]) == ["mm_hs_adeline_two_hearts"], out
    # The same claim from a guest's game, over the network: the host takes the one known fact and tells everybody.
    assert g1.call("mistrimulti_event_request", "story_claim", bad) is not None
    settle(world, 4000)
    assert sorted(st["f"]) == ["mm_hs_adeline_two_hearts"], dict(st["f"])
    assert host.fake.unlocks()["pot"] == [A_PLANT0] and g1.fake.unlocks()["pot"] == [A_PLANT0]
    assert own_history(host) == [] and own_history(g1) == [] and "adeline_status" not in host.fake.facts
    assert_clean(world)
    print("PASS: hostile claims: heart events and unknown facts are refused; only a known unlock is taken")


if __name__ == "__main__":
    tests = [value for name, value in sorted(globals().items()) if name.startswith("test_")]
    only = sys.argv[1:]
    for test in tests:
        if not only or test.__name__ in only:
            test()
