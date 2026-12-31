import json
import sys

from event_sim import GmlNode, World
import gml_subset as gml

NAMES = ["coral", "pearl", "ruby", "stone", "magic_key"]
CORAL, PEARL, RUBY, STONE, KEY = range(len(NAMES))
WATER, PRIESTESS, RUINS = 0, 1, 2
SEALS = {WATER: {"quest": "water_quest", "stage": 1, "cutscene": "water_scene", "recipe": {CORAL: 2, PEARL: 1}},
         PRIESTESS: {"quest": "priestess_quest", "stage": 0, "cutscene": None, "recipe": {RUBY: 1}},
         RUINS: {"quest": "ruins_quest", "stage": 0, "cutscene": "ruins_scene", "recipe": {STONE: 1}}}
DISK = {}
TABLET = "obj_seal_tablet"


def item_json(i):
    return {"item_id": NAMES[i], "inner_item": None, "gold_to_gain": None, "cosmetic": None, "animal_cosmetic": None,
            "infusion": None, "auto_use": False, "pet_cosmetic_set_name": None, "date_photo": None}


def make_item(i):
    item = gml.GStruct(item_id=i, infusion=None, prototype=gml.GStruct(max_stack=99))
    item["serialize"] = lambda: gml.from_json(item_json(i))
    item["partial_eq"] = lambda other: other["item_id"] == i
    return item


def gml_list(values):
    values = list(values)
    return gml.GStruct(count=lambda: len(values), get=lambda k: values[int(k)])


class Inv:

    def __init__(self, size):
        self.slots = [self.make_slot(k) for k in range(size)]
        self.struct = gml.GStruct(size=lambda: len(self.slots), slot=lambda k: self.slots[int(k)], add=self.add,
                                  remove=self.remove, item_id_quantity=self.quantity, drain=self.drain)

    @staticmethod
    def make_slot(index):
        slot = gml.GStruct(item=None, count=0, updates=0, index=index)

        def remove(n):
            slot["updates"] += 1
            slot["count"] -= n
            if slot["count"] <= 0:
                slot["count"], slot["item"] = 0, None
        slot["remove"] = remove
        return slot

    def add(self, item, count=1):
        item = make_item(int(item)) if not isinstance(item, dict) else item
        left = int(count)
        for want_empty in (False, True):
            for s in self.slots:
                if left <= 0:
                    return 0
                if (s["count"] == 0) != want_empty or (s["count"] and s["item"]["item_id"] != item["item_id"]):
                    continue
                k = min(99 - s["count"], left)
                if k > 0:
                    s["item"] = s["item"] or item
                    s["count"] += k
                    s["updates"] += 1
                    left -= k
        return left

    def remove(self, item_id, count=1):
        left = int(count)
        for s in self.slots:
            if s["item"] is not None and s["item"]["item_id"] == item_id and left > 0:
                k = min(s["count"], left)
                s["remove"](k)
                left -= k

    def quantity(self, item_id):
        return sum(s["count"] for s in self.slots if s["item"] is not None and s["item"]["item_id"] == item_id)

    def drain(self):
        out = []
        for s in self.slots:
            out += [s["item"]] * s["count"]
            s["remove"](s["count"])
        return gml_list(out)

    def counts(self):
        return {i: self.quantity(i) for i in range(len(NAMES)) if self.quantity(i)}

    def to_json(self):
        return [{"required_tags": [], "item": item_json(s["item"]["item_id"]) if s["item"] else None, "count": s["count"]}
                for s in self.slots]

    def load(self, counts):
        for s in self.slots:
            s["remove"](s["count"])
        for i, n in counts.items():
            self.add(i, n)


class SealNode(GmlNode):
    extra_files = ("MistriMultiIdentity.gml", "MistriMultiContainers.gml", "MistriMultiSeals.gml", "MistriMultiUpdateUI.gml")

    def builtins(self):
        self.player = Inv(12)
        self.seals = [Inv(4) for _ in SEALS]
        self.ground = []
        self.notes = []
        self.scenes = []
        self.progressed = []
        self.store = {}
        self.quests = {}
        self.done = set()
        self.story = gml.GStruct(q=gml.GStruct())
        for s, d in SEALS.items():
            q = gml.GStruct(current_stage=d["stage"], name=d["quest"])

            def progress(q=q):
                q["current_stage"] += 1
                self.progressed.append(q["name"])
            q["progress"] = progress
            self.quests[d["quest"]] = q
        self.mist = gml.GStruct(arbitrary_quest_to_progress=None,
                                request_scene=lambda name: self.scenes.append(name))
        self.ari_obj = gml.GStruct(x=10, y=20)
        quests_db = {}
        for s, d in SEALS.items():
            items = [d["recipe"].get(i, 0) for i in range(len(NAMES))]
            task = gml.GStruct(requirements=gml.GArray([None, gml.GArray([gml.GStruct(type=1, seal=s, items=gml.GArray(items))])]))
            quests_db[d["quest"]] = gml.GStruct(tasks=gml_list([gml.GStruct(requirements=gml.GArray([None, None])), task]))

        def fiddle(path):
            d = SEALS[int(path.split("/")[1])]
            out = gml.GStruct(quest=d["quest"], stage=d["stage"])
            if d["cutscene"]:
                out["cutscene"] = d["cutscene"]
            return out

        def drop(item, x, y):
            self.ground.append(item if isinstance(item, int) else item["item_id"])

        def read(path):
            return gml.from_json(json.loads(DISK[path])) if path in DISK else None

        def rename(a, b):
            DISK[b] = DISK.pop(a)

        def commit_write(path, commit):
            if path in DISK:
                DISK[path + ".bak"] = DISK[path]
            DISK[path] = gml.to_json(commit)

        def player_load(uid):
            rec = self.store.get(uid)
            return None if rec is None else gml.from_json(json.loads(json.dumps(rec)))

        def player_store(uid, revision, data):
            self.store[uid] = {"revision": revision, "data": json.loads(gml.to_json(data))}
            return True

        return {
            "SEAL_INVENTORIES": gml.GArray([inv.struct for inv in self.seals]),
            "Seal": gml.GStruct(Water=WATER, Priestess=PRIESTESS, Ruins=RUINS, LEN=len(SEALS)),
            "ItemId": gml.GStruct(LEN=len(NAMES), SeedMagicKey=KEY), "Requirement": gml.GStruct(SuppliedItems=1),
            "item_id_to_string": lambda i: NAMES[int(i)],
            "try_string_to_item_id": lambda name: NAMES.index(name) if name in NAMES else None,
            "deserialize_live_item": lambda it: make_item(NAMES.index(it["item_id"])),
            "is_nullish": lambda v: v is None, "is_numeric": lambda v: isinstance(v, (int, float)),
            "fiddle_get": fiddle, "format": lambda text, value: text.replace("{Seal}", str(value)),
            "CONTENT_REGISTRY": gml.GStruct(validate_quest=lambda q: q, validate_cutscene=lambda c: c),
            "QUESTS": gml.GStruct(get=lambda name: quests_db.get(name)),
            "QUEST_LOG": gml.GStruct(active=gml.GStruct(get=lambda name: self.quests.get(name)),
                                     completed=gml.GStruct(contains=lambda name: name in self.done)),
            "__mistrimulti_story": lambda: self.story,
            "MIST": self.mist, "obj_ari": self.ari_obj, "obj_seal_tablet": TABLET, "obj_void_ari": "obj_void_ari", "drop_item": drop,
            "ARI": gml.GStruct(inventory=self.player.struct, name="test"),
            "ANCHOR": gml.GStruct(wrap_for_local=lambda t: t), "create_notification": lambda t: self.notes.append(t),
            "CALENDAR": gml.GStruct(time=100), "file_exists": lambda p: p in DISK, "try_read_json_file": read,
            "save_text_file": lambda p, t: DISK.__setitem__(p, t), "file_rename": rename,
            "mistrimulti_commit_key": lambda p: str(p).replace("\\", "/").split("/")[-1],
            "mistrimulti_commit_write": commit_write, "mistrimulti_mod_version": lambda: "0.5.3",
            "mistrimulti_player_load": player_load, "mistrimulti_player_store": player_store,
        }

    def setup(self):
        self.rt.update(enabled=True, uid=f"uid-{self.slot}", world_key="world_1", world_path="/w", player_last_checkpoint=1,
                       player_sessions=gml.GArray([gml.GStruct(uid=f"uid-{i}") for i in range(8)]))
        self.tablets = {}
        for s in SEALS:
            t = gml.GInstance(object_index=TABLET, seal_id=s, staging=Inv(4))
            t["inventory"] = t["staging"].struct
            t["complete_donation"] = self.vanilla(t)
            self.tablets[s] = t

    def vanilla(self, tablet):
        def complete_donation(menu):
            s = tablet["seal_id"]
            d = SEALS[s]
            items = tablet["inventory"]["drain"]()
            for k in range(items["count"]()):
                item = items["get"](k)
                if self.seals[s].quantity(item["item_id"]) < d["recipe"].get(item["item_id"], 0):
                    self.seals[s].add(item)
                else:
                    self.ground.append(item["item_id"])
            if sum(self.seals[s].counts().values()) == sum(d["recipe"].values()):
                q = self.quests[d["quest"]]
                if d["cutscene"]:
                    self.scenes.append(d["cutscene"])
                    self.mist["arbitrary_quest_to_progress"] = q
                else:
                    q["progress"]()
                    self.ground.append(KEY)
            menu["close"]()
        return complete_donation


class Driver:
    def __init__(self, game):
        self.game, self.node = game, game.node
        self.node.interp.call("mistrimulti_seals_register_events")

    def frame(self):
        rt = self.node.rt
        return {"epoch": rt["epoch"], "uid": rt["uid"], "world": rt["world_key"], "room": "seal", "x": 10, "y": 20, "mv": getattr(self, "mv", "0.5.2")}

    def tick(self, now):
        self.node.interp.call("mistrimulti_seals_tick")


def make_world(seed, guests=2, give=None, **faults):
    DISK.clear()
    world = World(seed, {i: SealNode for i in range(guests + 1)}, **faults)
    for game in world.games.values():
        game.feature = Driver(game)
        for i, n in (give or {CORAL: 5, PEARL: 3, RUBY: 2, STONE: 2}).items():
            game.node.player.add(i, n)
    for slot in range(1, guests + 1):
        checkpoint(world, slot)
    return world


def start(seed, **kw):
    world = make_world(seed, **kw)
    world.run(3000)
    for slot, game in world.games.items():
        if slot:
            assert seals_debug(game)["synced"], f"guest {slot} never received the host's tablets"
    return world


def seals_debug(game):
    return game.node.interp.call("mistrimulti_seals_debug")


def checkpoint(world, slot):
    host = world.games[0].node
    old = host.store.get(f"uid-{slot}", {"revision": 0})
    host.store[f"uid-{slot}"] = {"revision": old["revision"] + 1,
                                 "data": {"inventory": world.games[slot].node.player.to_json()}}


def record_count(world, slot, item):
    data = world.games[0].node.store[f"uid-{slot}"]["data"]["inventory"]
    return sum(s["count"] for s in data if s["item"] and s["item"]["item_id"] == NAMES[item])


def press(game, s):
    node = game.node
    ctx = gml.GStruct(local_key="misc_local/interact", subject=node.tablets[s], input_id=6)
    return node.interp.call("mistrimulti_seals_press", ctx)


def offer(game, s, items):
    node = game.node
    if press(game, s) is False:
        return False
    tablet = node.tablets[s]
    for i, n in items.items():
        assert node.player.quantity(i) >= n, "the test gives a player items it does not have"
        node.player.remove(i, n)
        tablet["staging"].add(i, n)
    menu = gml.GStruct(closed=0)
    menu["close"] = lambda: menu.__setitem__("closed", menu["closed"] + 1)
    tablet["complete_donation"](menu)
    assert menu["closed"] == 1, "the tablet menu was not closed"
    assert tablet["staging"].counts() == {}, "items left in the tablet's menu"
    return True


def host_seal(world, s):
    return world.games[0].node.seals[s].counts()


def check_mirrors(world):
    want = [world.games[0].node.seals[s].counts() for s in SEALS]
    for slot, game in world.games.items():
        got = [game.node.seals[s].counts() for s in SEALS]
        assert got == want, f"game {slot} shows {got}, the host has {want}"


def total(world, item, games=None):
    out = world.games[0].node.seals[0].quantity(item) + world.games[0].node.seals[1].quantity(item) \
        + world.games[0].node.seals[2].quantity(item)
    for game in (games or world.games.values()):
        out += game.node.player.quantity(item) + game.node.ground.count(item)
    return out


def fires(world, s):
    d = SEALS[s]
    marker = d["cutscene"] or d["quest"]
    return {slot: (g.node.scenes + g.node.progressed).count(marker) for slot, g in world.games.items()}


def run_until(world, cond, limit, label):
    for _ in range(limit // 100):
        world.run(100)
        if cond():
            return
    raise AssertionError("timed out: " + label)


def settled(world):
    return all(seals_debug(g)["offers"] == 0 or all_paid(g) for g in world.games.values()) and \
        all(g.node.interp.call("mistrimulti_event_requests_pending") == 0 for g in world.games.values())


def all_paid(game):
    sl = game.node.rt["seals"]
    return all(o["id"] is None and not o["ask"] for o in sl["offers"])


# Tests

def test_guest_offer_applied_once():
    world = start(1)
    g1 = world.games[1]
    before = {i: total(world, i) for i in range(KEY)}
    assert offer(g1, WATER, {CORAL: 1})
    run_until(world, lambda: settled(world) and host_seal(world, WATER) == {CORAL: 1}, 5000, "offer applied")
    world.run(1000)
    assert host_seal(world, WATER) == {CORAL: 1}
    assert g1.node.player.quantity(CORAL) == 4, g1.node.player.counts()
    assert record_count(world, 1, CORAL) == 4, "the host did not take the item out of the guest's stored record"
    assert g1.node.rt["player_last_checkpoint"] == 0, "no immediate checkpoint after paying"
    check_mirrors(world)
    assert {i: total(world, i) for i in range(KEY)} == before
    assert fires(world, WATER) == {0: 0, 1: 0, 2: 0}
    print("PASS: a guest's offering is applied by the host once, paid once and seen by every game")


def test_more_than_needed_and_refusals():
    world = start(2)
    g1, g2 = world.games[1], world.games[2]
    before = {i: total(world, i) for i in range(KEY)}
    assert offer(g1, WATER, {CORAL: 3, STONE: 1})
    run_until(world, lambda: settled(world), 5000, "partial offer")
    assert host_seal(world, WATER) == {CORAL: 2}
    assert g1.node.player.quantity(CORAL) == 3 and g1.node.player.quantity(STONE) == 2, g1.node.player.counts()
    assert offer(g2, WATER, {CORAL: 1})
    run_until(world, lambda: settled(world), 5000, "refusal")
    assert g2.node.player.quantity(CORAL) == 5 and any("already has" in n for n in g2.node.notes), g2.node.notes
    world.games[0].node.quests["priestess_quest"]["current_stage"] = 5
    assert offer(g2, PRIESTESS, {RUBY: 1})
    run_until(world, lambda: settled(world), 5000, "stage refusal")
    assert g2.node.player.quantity(RUBY) == 2 and host_seal(world, PRIESTESS) == {}
    assert any("not taking" in n for n in g2.node.notes), g2.node.notes
    assert offer(g2, RUINS, {STONE: 1})
    run_until(world, lambda: settled(world), 5000, "ruins offer")
    assert g2.node.player.quantity(STONE) == 1 and host_seal(world, RUINS) == {STONE: 1}
    world.run(500)
    check_mirrors(world)
    assert {i: total(world, i) for i in range(KEY)} == before
    print("PASS: only what the tablet still needs is taken; refused offerings (full, wrong stage, ruins) cost nothing")


def test_lossy_network():
    for seed in range(3):
        world = start(10 + seed, loss=0.2, dup=0.15, jitter=60)
        before = {i: total(world, i) for i in range(KEY)}
        for _ in range(3):
            offer(world.games[1], WATER, {CORAL: 1})
            offer(world.games[2], WATER, {PEARL: 1})
            world.run(300)
        offer(world.games[2], PRIESTESS, {RUBY: 1})
        run_until(world, lambda: settled(world), 40000, "lossy offers")
        world.run(2000)
        assert host_seal(world, WATER) == {CORAL: 2, PEARL: 1}, host_seal(world, WATER)
        assert host_seal(world, PRIESTESS) == {RUBY: 1}
        check_mirrors(world)
        assert {i: total(world, i) for i in range(KEY)} == before
        assert sum(fires(world, WATER).values()) == 1 and sum(fires(world, PRIESTESS).values()) == 1, \
            (fires(world, WATER), fires(world, PRIESTESS))
        assert world.games[2].node.ground.count(KEY) == 1, "the priestess's key goes to the player who finished"
    print("PASS: 20% loss, 15% duplication and jitter: every item once, the host's tablets everywhere, each ending once")


def test_race_for_the_last_slot():
    world = start(3)
    host = world.games[0].node
    host.seals[WATER].add(CORAL, 2)
    host.seals[WATER].add(PEARL, 0)
    world.run(2000)
    check_mirrors(world)
    before = {i: total(world, i) for i in range(KEY)}
    offer(world.games[1], WATER, {PEARL: 1})
    offer(world.games[2], WATER, {PEARL: 1})
    run_until(world, lambda: settled(world), 8000, "race")
    world.run(1000)
    assert host_seal(world, WATER) == {CORAL: 2, PEARL: 1}
    paid = {slot: 3 - world.games[slot].node.player.quantity(PEARL) for slot in (1, 2)}
    assert sorted(paid.values()) == [0, 1], paid
    winner = 1 if paid[1] else 2
    f = fires(world, WATER)
    assert f[winner] == 1 and sum(f.values()) == 1, f
    assert {i: total(world, i) for i in range(KEY)} == before
    check_mirrors(world)
    print("PASS: two players race for the last slot: one is taken and finishes the tablet once, the other keeps the item")


def test_completion_once_and_handover():
    world = start(4)
    g1, g2, host = world.games[1], world.games[2], world.games[0]
    host.node.seals[WATER].add(CORAL, 2)
    world.run(2000)
    offer(g1, WATER, {PEARL: 1})
    run_until(world, lambda: settled(world), 5000, "finish")
    assert fires(world, WATER) == {0: 0, 1: 1, 2: 0}
    assert g1.node.mist["arbitrary_quest_to_progress"] is g1.node.quests["water_quest"]
    before = host.node.player.quantity(CORAL)
    offer(host, WATER, {CORAL: 1})
    assert host.node.player.quantity(CORAL) == before and fires(world, WATER)[0] == 0, host.node.notes
    offer(g2, WATER, {CORAL: 1})
    run_until(world, lambda: settled(world), 5000, "second finisher")
    assert fires(world, WATER) == {0: 0, 1: 1, 2: 0} and g2.node.player.quantity(CORAL) == 5
    world.net.partition(0, 1)
    world.run(12000)
    offer(g2, WATER, {CORAL: 1})
    run_until(world, lambda: settled(world) or seals_debug(g2)["offers"] == 0, 8000, "handover")
    world.run(1000)
    assert fires(world, WATER) == {0: 0, 1: 1, 2: 1}, fires(world, WATER)
    world.net.partition(0, 1, False)
    host.node.quests["water_quest"]["current_stage"] = 2
    offer(g2, WATER, {CORAL: 1})
    run_until(world, lambda: settled(world), 8000, "after the step")
    assert fires(world, WATER)[2] == 1 and g2.node.player.quantity(CORAL) == 5
    print("PASS: a full tablet is finished by one player; the host and others stay out; a player who leaves hands it over")


def test_full_tablet_without_its_finisher():
    for who in (0, 2):
        world = start(17)
        g1, me = world.games[1], world.games[who]
        offer(g1, WATER, {CORAL: 2, PEARL: 1})
        run_until(world, lambda: fires(world, WATER)[1] == 1, 5000, "finish")
        me.node.player.load({})
        world.run(500)
        assert press(me, WATER) is False and fires(world, WATER)[who] == 0
        world.run(2000)
        assert fires(world, WATER)[who] == 0, "the player who finishes it is still here"
        world.net.partition(0, 1)
        world.run(12000)
        assert press(me, WATER) is False, "nothing is left to offer: no menu"
        run_until(world, lambda: fires(world, WATER)[who] == 1, 5000, "the full tablet stays as it is")
        world.run(3000)
        assert fires(world, WATER)[who] == 1 and me.node.player.counts() == {} and me.node.ground == []
        assert host_seal(world, WATER) == {CORAL: 2, PEARL: 1} and press(me, RUINS) is None
    print("PASS: a full tablet whose finisher left before the scene ended is finished by opening it, for nothing")


def test_host_that_has_not_seen_the_scene_yet():
    world = start(16)
    host, g1 = world.games[0], world.games[1]
    own = host.node.quests.pop("water_quest")
    offer(g1, WATER, {PEARL: 1})
    run_until(world, lambda: settled(world), 5000, "too early")
    assert host_seal(world, WATER) == {} and g1.node.player.quantity(PEARL) == 3, "the world is not at the tablet's step"
    host.node.story["q"]["water_quest"] = own["current_stage"]
    offer(g1, WATER, {PEARL: 1, CORAL: 2})
    run_until(world, lambda: settled(world), 5000, "the world's step")
    world.run(1000)
    assert fires(world, WATER) == {0: 0, 1: 1, 2: 0}, (fires(world, WATER), g1.node.notes)
    assert seals_debug(host)["grants"] != "{}", "the grant holds while the world is at the step"
    host.node.story["q"]["water_quest"] = own["current_stage"] + 1
    world.run(1000)
    assert seals_debug(host)["grants"] == "{}"
    host.node.story["q"]["water_quest"] = own["current_stage"]
    host.node.done.add("water_quest")
    offer(world.games[2], WATER, {CORAL: 1})
    run_until(world, lambda: settled(world), 5000, "finished")
    assert fires(world, WATER)[2] == 0
    print("PASS: a guest can use a tablet the host's own story has not reached yet")


def test_host_behind_the_worlds_step():
    world = start(16)
    host = world.games[0]
    stage = host.node.quests["water_quest"]["current_stage"]
    host.node.seals[WATER].add(PEARL, 1)
    host.node.seals[WATER].add(CORAL, 1)
    host.node.story["q"]["water_quest"] = stage + 1
    before = host.node.player.quantity(CORAL)
    offer(host, WATER, {CORAL: 1})
    world.run(1000)
    assert fires(world, WATER)[0] == 0 and host.node.player.quantity(CORAL) == before, (fires(world, WATER), host.node.notes)
    host.node.story["q"]["water_quest"] = stage
    offer(host, WATER, {CORAL: 1})
    world.run(1000)
    assert fires(world, WATER)[0] == 1, fires(world, WATER)
    print("PASS: a host whose own story is behind does not finish a tablet a second time")


def test_guest_away_mid_request():
    world = start(5)
    g1 = world.games[1]
    world.net.block(0, 1)
    offer(g1, WATER, {CORAL: 2})
    world.run(14000)
    assert host_seal(world, WATER) == {CORAL: 2} and g1.node.player.quantity(CORAL) == 5
    world.net.block(0, 1, False)
    run_until(world, lambda: settled(world), 15000, "rejoin")
    world.run(1000)
    assert g1.node.player.quantity(CORAL) == 3 and host_seal(world, WATER) == {CORAL: 2}
    check_mirrors(world)
    print("PASS: a guest away for 14 s with an answer outstanding pays once when it comes back")


def test_guest_game_dies_mid_request():
    world = start(6)
    old = world.games[1]
    world.net.block(0, 1)
    offer(old, WATER, {CORAL: 2})
    run_until(world, lambda: host_seal(world, WATER) == {CORAL: 2}, 5000, "host applied")
    world.net.helpers[1].alive = False
    del world.games[1]
    world.net.block(0, 1, False)
    world.run(12000)
    game = world.start(1)
    game.feature = Driver(game)
    for slot in game.node.player.slots:
        slot["remove"](slot["count"])
    record = world.games[0].node.store["uid-1"]["data"]["inventory"]
    for s in record:
        if s["item"]:
            game.node.player.add(NAMES.index(s["item"]["item_id"]), s["count"])
    world.run(5000)
    assert game.node.player.quantity(CORAL) == 3, "duplicated or lost: " + str(game.node.player.counts())
    assert host_seal(world, WATER) == {CORAL: 2}
    check_mirrors(world)
    print("PASS: a guest whose game dies mid-request reloads a record without the items the tablet took")


def restart_host(world, saved, save_name=None):
    world.net.helpers[0].alive = False
    del world.games[0]
    world.run(500)
    game = world.start(0)
    game.feature = Driver(game)
    for s, counts in saved.items():
        game.node.seals[s].load(counts)
    if save_name:
        game.node.interp.call("mistrimulti_seals_game_loaded", gml.GStruct(save_path="C:/saves/" + save_name))
    for slot in range(1, 3):
        checkpoint(world, slot)
    return game


def save_host(world, name):
    world.games[0].node.interp.call("mistrimulti_seals_game_saving", gml.GStruct(save_path="C:/saves/" + name))
    return {s: world.games[0].node.seals[s].counts() for s in SEALS}


def test_host_restart_lost_request():
    world = start(7)
    g1 = world.games[1]
    saved = save_host(world, "slot1")
    world.net.partition(0, 1)
    offer(g1, WATER, {CORAL: 1})
    world.run(1000)
    restart_host(world, saved, "slot1")
    world.net.partition(0, 1, False)
    run_until(world, lambda: settled(world) and host_seal(world, WATER) == {CORAL: 1}, 20000, "asked again")
    world.run(1000)
    assert g1.node.player.quantity(CORAL) == 4 and host_seal(world, WATER) == {CORAL: 1}
    check_mirrors(world)
    print("PASS: an offer lost with a host restart is asked again and applied once by the new host")


def test_host_restart_rolls_back():
    world = start(8)
    g1, g2 = world.games[1], world.games[2]
    saved = save_host(world, "slot1")
    offer(g1, WATER, {CORAL: 2})
    run_until(world, lambda: settled(world), 5000, "paid")
    assert g1.node.player.quantity(CORAL) == 3
    restart_host(world, saved, "slot1")
    run_until(world, lambda: settled(world) and host_seal(world, WATER) == {CORAL: 2}, 20000, "taken again")
    world.run(1000)
    assert g1.node.player.quantity(CORAL) == 3, g1.node.player.counts()
    check_mirrors(world)
    saved = save_host(world, "slot2")
    saved[WATER] = {}
    restart_host(world, saved, "nothing")
    world.games[0].node.seals[WATER].add(CORAL, 2)
    run_until(world, lambda: settled(world) and g1.node.player.quantity(CORAL) == 5, 20000, "given back")
    world.run(1000)
    assert g1.node.player.quantity(CORAL) == 5, g1.node.player.counts()
    assert host_seal(world, WATER) == {CORAL: 2}
    check_mirrors(world)
    print("PASS: a host that restarts from an older save takes a paid offering again, or gives it back when the slot is full")


def test_host_restart_from_saved_ledger():
    world = start(9)
    g1 = world.games[1]
    offer(g1, WATER, {CORAL: 2})
    run_until(world, lambda: settled(world), 5000, "paid")
    saved = save_host(world, "slot1")
    assert saved[WATER] == {CORAL: 2}
    restart_host(world, saved, "slot1")
    run_until(world, lambda: settled(world), 20000, "replayed")
    world.run(2000)
    assert host_seal(world, WATER) == {CORAL: 2} and g1.node.player.quantity(CORAL) == 3
    assert world.games[0].node.rt["seals"]["stats"]["replays"] >= 1, "the ledger was not restored from the commit"
    DISK.clear()
    print("PASS: a host restarted from a save after the offer answers from its committed ledger: nothing taken twice")


def test_join_sees_host_tablets_and_host_vanilla():
    world = make_world(11, guests=1)
    host = world.games[0]
    offer(host, WATER, {CORAL: 2})
    assert host_seal(world, WATER) == {CORAL: 2} and host.node.player.quantity(CORAL) == 3
    world.run(3000)
    check_mirrors(world)
    game = world.start(2, SealNode)
    game.feature = Driver(game)
    world.run(3000)
    check_mirrors(world)
    offer(host, WATER, {PEARL: 1})
    assert fires(world, WATER)[0] == 1, "the host's own offering no longer finishes the tablet"
    world.run(2000)
    check_mirrors(world)
    print("PASS: the host offers through the game itself; joiners and guests see the host's tablets after each change")


def test_single_player_untouched():
    world = make_world(12, guests=1)
    node = world.games[1].node
    for mode, enabled in (("join", False), ("", False), ("host", False)):
        node.rt["mode"], node.rt["enabled"] = mode, enabled
        assert press(world.games[1], WATER) is None
        assert not isinstance(node.tablets[WATER]["complete_donation"], gml.Function), "patched outside multiplayer"
    node.rt["mode"], node.rt["enabled"] = "join", True
    ctx = gml.GStruct(local_key="misc_local/inspect", subject=node.tablets[WATER])
    assert node.interp.call("mistrimulti_seals_press", ctx) is None
    assert not isinstance(node.tablets[WATER]["complete_donation"], gml.Function), "patched on inspect"
    print("PASS: single player and other presses keep the game's own tablet")


def test_guest_held_until_synced():
    DISK.clear()
    world = World(13, {0: SealNode, 1: SealNode})
    for game in world.games.values():
        game.feature = Driver(game)
        game.node.player.add(CORAL, 2)
    assert press(world.games[1], WATER) is False and any("Waiting" in n for n in world.games[1].node.notes)
    world.run(3000)
    assert press(world.games[1], WATER) is None
    print("PASS: a guest that has not received the host's tablets yet is held")


def test_hostile_requests():
    world = start(14)
    g1 = world.games[1]
    bad = [{"k": "x", "s": 9, "it": [{"it": item_json(CORAL), "n": 1}]},
           {"k": "x", "s": WATER, "it": [{"it": item_json(CORAL), "n": 5000}]},
           {"k": "x", "s": WATER, "it": [{"it": {"item_id": "nope"}, "n": 1}]},
           {"k": "", "s": WATER, "it": [{"it": item_json(CORAL), "n": 1}]},
           {"k": "x", "s": WATER, "it": []}, {"s": WATER}, "text"]
    for data in bad:
        g1.node.call("mistrimulti_event_request", "seal_offer", data)
    world.run(4000)
    assert host_seal(world, WATER) == {} and world.games[0].node.rt["seals"]["stats"]["rejected"] >= len(bad)
    g2 = world.games[2].node
    g2.interp.call("mistrimulti_seals_state_event", 1, gml.from_json({"st": [[["coral", 2]], [], []]}), gml.GStruct())
    g2.interp.call("mistrimulti_seals_state_event", 0, gml.from_json({"st": [[["coral", -2]], [], []]}), gml.GStruct())
    assert g2.seals[WATER].counts() == {}
    print("PASS: hostile requests and states are refused and change nothing")


def test_offer_needs_the_bound_install():
    world = start(15)
    host = world.games[0].node
    host.rt["trust_bound"] = lambda slot, uid: uid == f"uid-{int(slot)}"
    host.rt["peers"][2]["uid"] = "uid-1"
    offer = gml.from_json({"k": "n1-1", "s": WATER, "it": [{"it": item_json(CORAL), "n": 1}]})
    out = host.interp.call("mistrimulti_seals_request", 2, offer, gml.GStruct(id="x"))
    assert out["ok"] is False, out
    assert host_seal(world, WATER) == {}, host_seal(world, WATER)
    assert not any(k.startswith("uid-1|") for k in host.rt["seals"]["led"].keys()), dict(host.rt["seals"]["led"])
    print("PASS: a guest that claims another player's uid cannot offer in that player's name")


def test_offer_waits_for_the_last_record():
    world = start(15)
    g1 = world.games[1]
    g1.node.rt.update(player_revision=3, player_saved_revision=2)
    assert offer(g1, WATER, {CORAL: 1})
    world.run(3000)
    assert host_seal(world, WATER) == {} and g1.node.player.quantity(CORAL) == 5, "asked while a record was on its way"
    g1.node.rt["player_saved_revision"] = 3
    run_until(world, lambda: settled(world) and host_seal(world, WATER) == {CORAL: 1}, 5000, "asked once the record is stored")
    world.run(1000)
    assert g1.node.player.quantity(CORAL) == 4 and record_count(world, 1, CORAL) == 4, g1.node.player.counts()
    check_mirrors(world)
    print("PASS: a guest's offer waits until its last record is stored, so the host's edit of the record is not undone")


def test_offer_key_is_not_taken_under_another_identity():
    world = start(15)
    host, g1, g2 = (world.games[i].node for i in range(3))
    host.rt["trust_bound"] = lambda slot, uid: uid == "uid-%d" % slot
    g1 = world.games[1]
    assert offer(g1, WATER, {CORAL: 1})
    run_until(world, lambda: settled(world) and host_seal(world, WATER) == {CORAL: 1}, 5000, "first offer applied")
    sl = g1.node.rt["seals"]
    nxt = sl["nonce"] + "-" + str(sl["next"])
    g2.rt["uid"] = g1.node.rt["uid"]
    world.run(1000)
    g2.call("mistrimulti_event_request", "seal_offer", {"k": nxt, "s": WATER, "it": [{"it": item_json(CORAL), "n": 1}]})
    world.run(1500)
    g2.rt["uid"] = "uid-2"
    world.run(1000)
    assert offer(g1, WATER, {PEARL: 1})
    run_until(world, lambda: settled(world), 8000, "second offer settled")
    world.run(1000)
    assert g1.node.player.quantity(PEARL) + host_seal(world, WATER).get(PEARL, 0) == 3, \
        ("the player paid an item the tablet never received", g1.node.player.counts(), host_seal(world, WATER))
    assert host_seal(world, WATER).get(PEARL, 0) == 1, ("the player's own offer was not taken", host_seal(world, WATER))
    check_mirrors(world)
    print("PASS: an offer key is taken only for its offerer's verified install, not for a guest naming another player's identity")


def test_ruins_seal_offered_through_the_void_double():
    kept = SEALS[RUINS]["recipe"]
    SEALS[RUINS]["recipe"] = {STONE: 1, CORAL: 1, PEARL: 1, RUBY: 1}
    try:
        world = start(9, guests=1, give={CORAL: 1, PEARL: 1, RUBY: 1, STONE: 1})
        guest = world.games[1].node
        before = [total(world, i) for i in (STONE, CORAL, PEARL, RUBY)]
        tablet = guest.tablets[RUINS]
        guest.interp.builtins["instance_exists"] = lambda o: True
        guest.interp.builtins["instance_find"] = lambda o, n: tablet
        for part in ({CORAL: 1, STONE: 1}, {PEARL: 1, RUBY: 1}):
            assert [total(world, i) for i in (STONE, CORAL, PEARL, RUBY)] == before, "a half offering is eaten"
            double = gml.GInstance(object_index="obj_void_ari")
            assert guest.interp.call("mistrimulti_seals_press", gml.GStruct(local_key="misc_local/interact", subject=double, input_id=6)) is not False
            for i, n in part.items():
                guest.player.remove(i, n)
                tablet["staging"].add(i, n)
            tablet["complete_donation"](gml.GStruct(close=lambda: None))
            world.run(5000)
        assert sum(len(g.node.scenes) for g in world.games.values()) == 1, [g.node.scenes for g in world.games.values()]
    finally:
        SEALS[RUINS]["recipe"] = kept
    print("PASS: a guest can offer the ruins seal's items bit by bit")


def test_old_answer_after_an_outage():
    for outage in (15000, 30000):
        world = start(5, jitter=20)
        g1, g2 = world.games[1], world.games[2]
        for g in world.games.values():
            g.node.interp.functions["mistrimulti_mod_version"] = lambda: "0.5.3"
        world.games[0].feature.mv = "0.5.2"     # its answers come late, like those of a newer host
        world.net.block(0, 1)
        offer(g1, 0, {CORAL: 1})
        world.run(1000)
        world.net.partition(0, 1)
        offer(g2, 0, {PEARL: 1})
        world.run(outage)
        world.net.partition(0, 1, False)
        world.net.block(0, 1, False)
        world.run(30000)
        shown = [dict(world.games[i].node.seals[0].counts()) for i in range(3)]
        assert shown[0] == shown[1] == shown[2] and shown[0][CORAL] == shown[0][PEARL] == 1, (outage, shown)
    print("PASS: a late answer does not bring an old seal tablet back")


def test_host_on_the_version_before():
    """A host on 0.5.1 tells what lies on the tablets in its answers only."""
    world = start(57, guests=2)
    host, g1, g2 = (world.games[i] for i in range(3))
    host.feature.mv = "0.5.1"
    host.node.interp.load("""function old_seals_request(from, data, ctx) {
        var out = mistrimulti_seals_request(from, data, ctx);
        __mistrimulti_seals().sent = json_stringify(__mistrimulti_seals_state());
        return out;
    }""", "old host")
    f = host.node.interp.functions
    host.node.interp.call("mistrimulti_event_register", "seal_offer", gml.GStruct(on_request=f["old_seals_request"],
                          on_result=f["mistrimulti_seals_result"], on_reply=f["mistrimulti_seals_reply"]))
    offer(g1, WATER, {CORAL: 1})
    world.run(5000)
    check_mirrors(world)
    offer(g2, WATER, {PEARL: 1})
    world.run(5000)
    check_mirrors(world)
    assert host_seal(world, WATER) == {CORAL: 1, PEARL: 1}
    print("PASS: with a host on 0.5.1 everyone still sees what lies on the seal tablets")


TESTS = [test_host_on_the_version_before, test_full_tablet_without_its_finisher, test_old_answer_after_an_outage, test_ruins_seal_offered_through_the_void_double, test_offer_needs_the_bound_install, test_guest_offer_applied_once, test_more_than_needed_and_refusals, test_lossy_network, test_race_for_the_last_slot,
         test_completion_once_and_handover, test_host_that_has_not_seen_the_scene_yet, test_host_behind_the_worlds_step, test_guest_away_mid_request, test_guest_game_dies_mid_request,
         test_host_restart_lost_request, test_host_restart_rolls_back, test_host_restart_from_saved_ledger,
         test_join_sees_host_tablets_and_host_vanilla, test_single_player_untouched, test_guest_held_until_synced,
         test_hostile_requests, test_offer_waits_for_the_last_record, test_offer_key_is_not_taken_under_another_identity]

if __name__ == "__main__":
    names = sys.argv[1:]
    for t in TESTS:
        if not names or t.__name__ in names:
            t()
    sys.exit(0)
