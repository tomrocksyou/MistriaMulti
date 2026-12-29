import math
import sys

from event_sim import GmlNode, World
import gml_subset as gml
from ranch_fake import G, A, make_list

N = 40
WINGS = [
    ([("river", [1, 2, 3]), ("lake", [4, 5])], [(30, 1), (31, 2)]),
    ([("spring", [6, 7]), ("summer", [8])], [(32, 1), (33, 1)]),
]
MUSEUM_ITEMS = sorted(i for sets, _ in WINGS for _, items in sets for i in items)
REWARD_ITEMS = (30, 31, 32, 33)
COMPLETED, PROGRESS = 2, 1


def name(i):
    return f"it{i}"


INT64_IDS = [False]


def item_id(text):
    if isinstance(text, str) and text.startswith("it") and text[2:].isdigit() and int(text[2:]) < N:
        return gml.Int64(int(text[2:])) if INT64_IDS[0] else int(text[2:])
    return None


def live(i):
    return G(item_id=i, prototype=G(max_stack=99), serialize=lambda: G(item_id=name(i)),
             partial_eq=lambda other: other["item_id"] == i, clone=lambda: live(i))


def from_json_item(it):
    return live(item_id(it["item_id"]))


class Chain(G):

    def __init__(self, log, parent=None, label="root"):
        super().__init__()
        object.__setattr__(self, "log", log)
        object.__setattr__(self, "parent", parent)
        object.__setattr__(self, "label", label)

    def __contains__(self, key):
        return True

    def __missing__(self, key):
        child = Chain(self.log, self, key)
        self[key] = child
        return child

    def __call__(self, *args):
        self.log.append((self.label, args))
        return self.parent if self.parent is not None else self


class MuseumFake:

    def __init__(self, node, shared):
        self.node, self.shared = node, shared
        save = shared.get("save")
        self.progress = A([False] * N)
        for i in (save["progress"] if save else shared.get("start", [])):
            self.progress[i] = True
        self.facts = {}
        self.inv = dict(shared.get("inventory", {}).get(node.slot, {}))
        self.renown = []
        self.popups = []
        self.reward_popups = []
        self.popups_wait = False
        self.awaiting = []
        self.notes = []
        self.dropped = []
        self.log = []
        self.mcps = []
        self.local_donations = 0
        self.completions = A()
        self.records = {k: dict(v) for k, v in (save["records"] if save else shared.get("records", {})).items()} if node.slot == 0 else {}
        self.museum_inst = gml.GInstance(object_index="obj_museum", spawn_menu=self.native_spawn_menu, menu_inst=None)
        self.in_museum = True

    def museum_data(self):
        data = A()
        for sets, rewards in WINGS:
            entries = {key: G(name=key, display_name=key, items=A(items)) for key, items in sets}
            order = [key for key, _ in sets]
            data.append(G(name="wing", sets=G(keys=lambda order=order: A(order), get=lambda k, e=entries: e[k]),
                          rewards=make_list([G(entries=make_list([G(type=0, item=i, count=c)])) for i, c in rewards])))
        flags = A([i in MUSEUM_ITEMS for i in range(N)])
        return G(data=data, museum_items=flags, is_museum_item=lambda i: flags[int(i)])

    def set_progress(self, w, key):
        return sum(1 for i in dict(WINGS[w][0])[key] if self.progress[i])

    def set_size(self, w, key):
        return len(dict(WINGS[w][0])[key])

    def register(self, i):
        self.progress[int(i)] = True
        self.facts["museum_donated_" + name(int(i))] = True

    def give(self, item, count=1, *flags):
        self.inv[item["item_id"]] = self.inv.get(item["item_id"], 0) + count

    def remove(self, i, n=1):
        i = int(i)
        assert self.inv.get(i, 0) >= n, f"slot {self.node.slot}: removing {n} of item {i} it does not have"
        self.inv[i] -= n

    def consume_reward(self, entry):
        return make_list([live(entry["item"]) for _ in range(entry["count"])])

    def handle_ui(self, results):
        for k in range(results["count"]()):
            res = results["get"](k)
            self.popups.append((res["type"], res["item_donated"]))
            if res["type"] == COMPLETED:
                self.await_popup(self.native_reward_popup, A([res]))

    def native_reward_popup(self, res):
        self.reward_popups.append(res["rewards"])
        for e in range(res["rewards"]["count"]()):
            for it in self.consume_reward(res["rewards"]["get"](e)).data:
                self.give(it, 1)

    def await_popup(self, fn, args=None):
        if args is None:
            self.log.append(("await_popup", (fn,)))
            return
        self.awaiting.append((fn, args))
        if not self.popups_wait:
            self.open_popups()

    def open_popups(self):
        self.popups_wait = False
        while self.awaiting:
            fn, args = self.awaiting.pop(0)
            fn(*args) if not isinstance(fn, gml.Function) else self.node.interp.call_value(fn, list(args), 0)

    def native_spawn_menu(self):
        self.mcps.append("native")

    def native_donate(self, ids):
        results = []
        for i in ids:
            self.remove(i)
            self.local_donations += 1
            self.register(i)
            self.renown.append(i)
            for w, (sets, _) in enumerate(WINGS):
                for key, items in sets:
                    if i not in items:
                        continue
                    if self.set_progress(w, key) == self.set_size(w, key):
                        done = sum(1 for k, _ in sets if self.set_progress(w, k) == self.set_size(w, k))
                        rewards = self.museum_data()["data"][w]["rewards"]["get"](done - 1)["entries"]
                        results.append(G(type=COMPLETED, item_donated=i, rewards=rewards))
                    else:
                        results.append(G(type=PROGRESS, item_donated=i))
        self.handle_ui(make_list(results))

    def basket(self, size):
        slots = []
        basket = G(maximum_item_counts=A([None] * N))

        def drain():
            out = make_list([live(i) for i in slots])
            slots.clear()
            return out
        basket.update(drain=drain, is_empty=lambda: not slots, item_id_quantity=lambda i: slots.count(int(i)), slots=slots)
        return basket

    def put(self, basket, i):
        limit = basket["maximum_item_counts"][i]
        if limit is None or basket["slots"].count(i) >= limit or self.inv.get(i, 0) <= 0:
            return False
        self.inv[i] -= 1
        basket["slots"].append(i)
        return True

    def mcp(self, title, icon):
        options = []
        m = G(options=options, buttons=G(last=lambda: Chain(self.log)))
        m["option"] = lambda label, cb, args=None: options.append((label, cb))
        self.mcps.append(m)
        return m

    def spawn_menu(self, kind):
        menu = Chain(self.log, label="menu")
        menu["kind"] = kind

        def set_inventories(left, right):
            menu["left"] = left
            return menu
        menu["set_inventories"] = set_inventories
        menu["close"] = lambda: self.log.append(("close", ()))
        return menu

    def load(self, uid):
        rec = self.records.get(uid)
        if rec is None:
            return None
        slots = A(G(item=G(item_id=name(i)), count=n, required_tags=A()) for i, n in rec.items() if n > 0)
        slots.extend(G(item=None, count=0, required_tags=A()) for _ in range(8))
        return G(revision=1, data=G(inventory=slots))

    def store(self, uid, revision, data):
        rec = {}
        for s in data["inventory"]:
            if s["item"] is not None and s["count"] > 0:
                i = item_id(s["item"]["item_id"])
                rec[i] = rec.get(i, 0) + s["count"]
        self.records[uid] = rec
        return True

    def builtins(self):
        t2r = G(write=lambda k, v: self.facts.__setitem__(k, v), read=lambda k: self.facts.get(k))
        anchor = G(wrap_for_local=lambda t: t, spawn_menu=self.spawn_menu, nine_slice=lambda parent: Chain(self.log, label="button"),
                   sprite=lambda parent: Chain(self.log, label="sprite"))
        ari = G(inventory=G(item_id_quantity=lambda i: self.inv.get(int(i), 0), remove=self.remove), give_item=self.give,
                pending_renown_entries=G(push=lambda e: self.renown.append(e["item_id"])))
        return {
            "MUSEUM_DATA": self.museum_data(), "MUSEUM_PROGRESS": self.progress, "ItemId": G(LEN=N), "MuseumWing": G(LEN=len(WINGS)),
            "DonationResult": G(ProgressMade=PROGRESS, CompletedSet=COMPLETED), "item_id_to_string": lambda i: name(int(i)),
            "try_string_to_item_id": item_id, "register_item_to_museum": self.register,
            "museum_set_progress": self.set_progress, "museum_set_size": self.set_size, "consume_reward": self.consume_reward,
            "handle_donation_ui_for_results": self.handle_ui, "ListFromArray": lambda a: make_list(a),
            "refresh_achievements": lambda reqs: None, "requirements_pass": lambda a: False, "ACHIEVEMENTS": A([0]),
            "Achievement": G(CelebratedCurator=0), "Requirement": G(CompletedMuseum=0, CompletedMuseumSet=1, CompletedMuseumSetWithin=2),
            "T2R": t2r, "ARI": ari, "RenownEntry": G(MuseumDonation=lambda i: G(type=1, item_id=i)),
            "create_notification": self.notes.append, "ANCHOR": anchor, "Menu": G(Storage=3, Museum=9),
            "Align": G(Center=0, BottomIn=1, LeftOut=2, Middle=3), "COMMON_LUT": 0, "CommonLutIndex": G(Dark=0),
            "spr_ui_bark_icon_museum": 1, "spr_ui_generic_museum_sub_icon": 2, "MultipleChoicePopup": self.mcp,
            "Inventory": self.basket, "drop_item": lambda it, x, y: self.dropped.append(it["item_id"]),
            "await_popup": self.await_popup, "GAME_STATS": G(set_completions=self.completions), "total_days": lambda: 3,
            "museum_wing_to_string": lambda w: f"wing{int(w)}",
            "reward_popup": lambda title, text, label, entries: (self.reward_popups.append(entries), Chain(self.log, label="popup"))[1],
            "obj_ari": G(x=0, y=0), "obj_museum": "obj_museum",
            "instance_exists": lambda obj: obj == "obj_museum" and self.in_museum, "instance_find": lambda obj, k: self.museum_inst,
            "is_numeric": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool), "ceil": lambda v: math.ceil(v),
            "is_nullish": lambda v: v is None, "deserialize_live_item": from_json_item,
            "mistrimulti_player_load": self.load, "mistrimulti_player_store": self.store,
        }


class MuseumNode(GmlNode):
    extra_files = ("MistriMultiContainers.gml", "MistriMultiMuseum.gml")

    def __init__(self, slot, epoch, clock, log, shared):
        self.shared = shared
        super().__init__(slot, epoch, clock, log)

    def builtins(self):
        self.fake = MuseumFake(self, self.shared)
        return self.fake.builtins()

    def setup(self):
        self.rt.update(enabled=True, uid=f"u{self.slot}", player_sessions=gml.GArray(
            [gml.GStruct(uid=f"u{i}", epoch="e", revision=1) if i > 0 else None for i in range(8)]))


class Driver:

    def __init__(self, game):
        self.node = game.node
        self.node.interp.call("mistrimulti_museum_register_events")

    def frame(self):
        return {"uid": f"u{self.node.slot}"}

    def tick(self, now):
        self.node.interp.call("mistrimulti_museum_tick")


def make_world(seed, inventory=None, start=(), guests=2, **faults):
    shared = {"inventory": inventory or {}, "start": list(start)}
    shared["records"] = {f"u{s}": dict(inv) for s, inv in shared["inventory"].items() if s > 0}
    impls = {i: (lambda slot, epoch, clock, log: MuseumNode(slot, epoch, clock, log, shared)) for i in range(guests + 1)}
    world = World(seed, impls, **faults)
    world.shared = shared
    for game in world.games.values():
        game.feature = Driver(game)
    wait_synced(world)
    return world


def restart_host(world):
    game = world.start(0)
    game.feature = Driver(game)
    return game


def wait_synced(world, limit=60000):
    waited = 0
    while waited < limit:
        world.run(500)
        waited += 500
        if all(debug(world, i)["synced"] for i in world.games if i != 0):
            return
    raise AssertionError("the guests never received the host's museum")


def fakes(world):
    return [world.games[i].node.fake for i in sorted(world.games)]


def debug(world, slot):
    return world.games[slot].node.call("mistrimulti_museum_debug")


def donated(fake):
    return sorted(i for i in MUSEUM_ITEMS if fake.progress[i])


def rewards(fake):
    return {i: fake.inv.get(i, 0) for i in REWARD_ITEMS if fake.inv.get(i, 0)}


def press(game):
    node = game.node
    ctx = gml.GStruct(local_key="misc_local/interact", subject=node.fake.museum_inst, input_id=6)
    return node.call("mistrimulti_museum_press", ctx)


def donate(game, ids):
    node, fake = game.node, game.node.fake
    if press(game) is False:
        return "refused"
    spawn = fake.museum_inst["spawn_menu"]
    if not isinstance(spawn, gml.Function):
        fake.native_spawn_menu()
        fake.native_donate(ids)
        return "native"
    node.interp.call_value(spawn, [], 0)
    mcp = fake.mcps[-1]
    assert [label for label, _ in mcp["options"]] == ["misc_local/donate", "misc_local/view_wings"], mcp["options"]
    node.interp.call_value(mcp["options"][0][1], [], 0)
    menu = fake.museum_inst["menu_inst"]
    basket = menu["left"]
    for i in ids:
        fake.put(basket, i)
    taps = [args for label, args in fake.log if label == "set_tap_callback"]
    fn, args = taps[-1]
    node.interp.call_value(fn, list(args), 0)
    assert ("close", ()) in fake.log
    node.interp.call_value(menu["on_free"], [], 0)
    return "asked"


def assert_same_museum(world, what):
    host, *guests = fakes(world)
    for g in guests:
        assert donated(g) == donated(host), f"{what}: guest {g.node.slot} shows {donated(g)}, host {donated(host)}"


def assert_clean(world):
    for game in world.games.values():
        d = game.node.call("mistrimulti_events_debug")
        assert d["errors"] == 0, (game.slot, d, game.warnings[:3])
        assert not any("rejected" in w or "could not" in w for w in game.warnings), (game.slot, game.warnings)


def nz(inv):
    return {i: n for i, n in inv.items() if n}


def donate_when_free(world, slot, ids, limit=20000):
    waited = 0
    while debug(world, slot)["pending"] != "" and waited < limit:
        world.run(100)
        waited += 100
    assert donate(world.games[slot], ids) == "asked", (slot, ids)


def total_rewards(world):
    out = {}
    for f in fakes(world):
        for i, n in rewards(f).items():
            out[i] = out.get(i, 0) + n
    return out


# Scenarios

def test_guest_donates():
    world = make_world(1, inventory={1: {1: 1, 2: 2, 20: 3}}, start=[3], loss=0.1, dup=0.1, jitter=30)
    host, g1, g2 = fakes(world)
    assert_same_museum(world, "join")
    assert donated(g1) == [3]
    assert donate(world.games[1], [1, 2]) == "asked"
    assert g1.inv == {1: 1, 2: 2, 20: 3} and donated(g1) == [3] and g1.local_donations == 0 and not g1.dropped, (g1.inv, donated(g1))
    assert donate(world.games[1], [2]) == "refused", "a second donation while one is in flight"
    world.run(4000)
    assert donated(host) == [1, 2, 3], donated(host)
    assert_same_museum(world, "after the donation")
    assert nz(g1.inv) == {2: 1, 20: 3, 30: 1}, g1.inv
    assert sorted(g1.renown) == [1, 2] and host.renown == [] and g2.renown == [], (g1.renown, host.renown)
    assert g1.popups == [(PROGRESS, 1), (PROGRESS, 2)] and len(g1.reward_popups) == 1, g1.popups
    assert rewards(host) == {} and rewards(g2) == {}
    assert host.records["u1"] == {2: 1, 20: 3, 30: 1}, host.records["u1"]
    assert debug(world, 0)["applied"] == 2 and debug(world, 0)["completed"] == 1
    assert host.facts.get("museum_donated_it1") is True and g2.facts.get("museum_donated_it2") is True
    assert_clean(world)
    print("PASS: a guest's donation is applied once by the host, every museum shows it, the donor pays once and gets the set reward")


def test_int64_item_ids():
    INT64_IDS[0] = True
    try:
        test_guest_donates()
    finally:
        INT64_IDS[0] = False
    print("PASS: a guest's donation goes through although the game's item ids are int64")


def _lossy(seed):
    inventory = {1: {1: 1, 4: 1, 6: 1}, 2: {2: 1, 5: 1, 7: 1, 8: 1}}
    world = make_world(seed, inventory=inventory, loss=0.25, dup=0.25, jitter=80)
    host, g1, g2 = fakes(world)
    donate_when_free(world, 1, [1, 4])
    world.run(300)
    donate_when_free(world, 2, [2, 5, 7])
    world.run(5000)
    donate_when_free(world, 1, [6])
    world.run(300)
    donate_when_free(world, 2, [8])
    world.run(8000)
    assert donated(host) == [1, 2, 4, 5, 6, 7, 8], donated(host)
    assert_same_museum(world, f"seed {seed}")
    for f, ids in ((g1, [1, 4, 6]), (g2, [2, 5, 7, 8])):
        for i in ids:
            assert f.inv.get(i, 0) == 0, (seed, f.node.slot, f.inv)
        assert sorted(f.renown) == ids, (seed, f.renown)
    assert total_rewards(world) == {30: 1, 32: 1, 33: 1}, (seed, total_rewards(world))
    for f in (g1, g2):
        assert len([i for i in rewards(f) if i in (32, 33)]) == 1, (seed, f.node.slot, rewards(f))
    assert rewards(host) == {}
    assert debug(world, 0)["completed"] == 3
    assert_clean(world)


def test_lossy_network():
    for seed in range(2, 8):
        _lossy(seed)
    print("PASS: under 25% loss, duplication and jitter every donation is applied once and every reward paid once")


def test_race_same_last_item():
    for seed in range(10, 16):
        world = make_world(seed, inventory={1: {5: 1}, 2: {5: 1}}, start=[4], loss=0.1, dup=0.1, jitter=40)
        host, g1, g2 = fakes(world)
        donate(world.games[1], [5])
        donate(world.games[2], [5])
        world.run(5000)
        assert donated(host) == [4, 5]
        assert_same_museum(world, "race")
        winners = [f for f in (g1, g2) if f.inv.get(5) == 0]
        losers = [f for f in (g1, g2) if f.inv.get(5) == 1]
        assert len(winners) == 1 and len(losers) == 1, (g1.inv, g2.inv)
        assert rewards(winners[0]) == {30: 1} and rewards(losers[0]) == {} and rewards(host) == {}, total_rewards(world)
        assert winners[0].renown == [5] and losers[0].renown == []
        assert any("already in the museum" in n for n in losers[0].notes), losers[0].notes
        assert_clean(world)
    print("PASS: two guests donating the same last item: one gives it and gets the reward, the other keeps it, nobody else is paid")


def test_race_two_items():
    for seed in range(20, 26):
        world = make_world(seed, inventory={1: {2: 1}, 2: {3: 1}}, start=[1], loss=0.1, dup=0.1, jitter=40)
        host, g1, g2 = fakes(world)
        donate(world.games[1], [2])
        donate(world.games[2], [3])
        world.run(5000)
        assert donated(host) == [1, 2, 3] and g1.inv[2] == 0 and g2.inv[3] == 0
        assert_same_museum(world, "two items")
        paid = [f for f in (g1, g2) if rewards(f)]
        assert len(paid) == 1 and rewards(paid[0]) == {30: 1}, total_rewards(world)
        assert len(paid[0].popups) == 1 and len(paid[0].reward_popups) == 1
        other = g2 if paid[0] is g1 else g1
        assert len(other.popups) == 1 and other.reward_popups == []
        assert_clean(world)
    print("PASS: two guests finishing one set with different items at once: the set is paid once, to the one that completed it")


def test_refusal_returns_item():
    world = make_world(30, inventory={0: {2: 1}, 1: {2: 1, 9: 1}})
    host, g1, g2 = fakes(world)
    world.net.block(0, 1)
    assert donate(world.games[0], [2]) == "native"
    assert rewards(host) == {} and host.renown == [2]
    donate(world.games[1], [2])
    world.run(400)
    world.net.block(0, 1, False)
    world.run(4000)
    assert g1.inv == {2: 1, 9: 1}, g1.inv
    assert g1.renown == [] and g1.popups == [] and any("already in the museum" in n for n in g1.notes), g1.notes
    assert donated(g1) == [2] and host.records["u1"] == {2: 1, 9: 1}
    node = world.games[0].node
    for data in ({"it": ["it9"]}, {"it": ["nonsense", 3, None]}, {"it": []}, {"it": [f"it{i}" for i in range(30)]}, {"x": 1}, "text"):
        out = node.call("mistrimulti_museum_give_request", 1, data, {"kind": "museum_give"})
        assert len(out["ok"]) == 0, (data, out)
    assert donated(host) == [2]
    assert_clean(world)
    print("PASS: a refused donation leaves the item with the guest, queues no renown and shows a notice; bad requests change nothing")


def test_guest_drops_mid_request():
    world = make_world(40, inventory={1: {6: 1, 7: 1}})
    host, g1, g2 = fakes(world)
    world.net.block(0, 1)
    donate(world.games[1], [6, 7])
    world.run(1500)
    assert donated(host) == [6, 7] and host.records["u1"] == {32: 1}, host.records["u1"]
    world.games[1].node.call("mistrimulti_events_reset")
    g1.inv = dict(host.records["u1"])
    world.net.block(0, 1, False)
    world.run(4000)
    assert debug(world, 1)["pending"] == "" and nz(g1.inv) == {32: 1}, g1.inv
    assert donated(g1) == [6, 7] and rewards(g1) == {32: 1} and total_rewards(world) == {32: 1}
    world.net.block(1, 0)
    g1.inv[8] = 1
    host.records["u1"][8] = 1
    donate(world.games[1], [8])
    world.run(800)
    world.games[1].node.call("mistrimulti_events_reset")
    g1.inv = dict(host.records["u1"])
    world.net.block(1, 0, False)
    world.run(4000)
    assert donated(host) == [6, 7] and g1.inv[8] == 1 and debug(world, 1)["synced"]
    assert donate(world.games[1], [8]) == "asked"
    world.run(4000)
    assert donated(host) == [6, 7, 8] and g1.inv[8] == 0 and rewards(g1) == {32: 1, 33: 1}, (g1.inv, donated(host))
    assert_same_museum(world, "after the drop")
    assert_clean(world)
    print("PASS: a guest that drops mid-request comes back with what the host decided: item gone and reward kept, or item kept")


def test_host_restart():
    world = make_world(50, inventory={1: {1: 1, 2: 1}}, start=[3])
    host, g1, g2 = fakes(world)
    world.shared["save"] = {"progress": donated(host), "records": {k: dict(v) for k, v in host.records.items()}}
    world.net.block(0, 1)
    donate(world.games[1], [1])
    world.run(1500)
    assert donated(host) == [1, 3]
    restart_host(world)
    world.net.block(0, 1, False)
    world.run(15000)
    host = world.games[0].node.fake
    assert donated(host) == [3] and debug(world, 1)["pending"] == "" and debug(world, 1)["synced"]
    assert g1.inv == {1: 1, 2: 1} and donated(g1) == [3] and g1.renown == [], (g1.inv, donated(g1))
    assert any("did not answer" in n for n in g1.notes), g1.notes
    donate(world.games[1], [1])
    world.run(4000)
    assert donated(host) == [1, 3] and g1.inv[1] == 0 and host.records["u1"] == {2: 1}, host.records["u1"]
    world.shared["save"] = {"progress": donated(host), "records": {k: dict(v) for k, v in host.records.items()}}
    donate(world.games[1], [2])
    world.run(4000)
    assert donated(host) == [1, 2, 3] and nz(g1.inv) == {30: 1}, g1.inv
    restart_host(world)
    world.run(15000)
    host = world.games[0].node.fake
    g1.inv = dict(host.records["u1"])
    assert donated(host) == [1, 3] and nz(g1.inv) == {2: 1}, (donated(host), g1.inv)
    assert_same_museum(world, "after the restart")
    assert donate(world.games[1], [2]) == "asked"
    world.run(4000)
    assert donated(host) == [1, 2, 3] and nz(g1.inv) == {30: 1}, g1.inv
    assert_same_museum(world, "after the second try")
    print("PASS: a host restart costs nothing for an unanswered donation and rolls the museum and the donor back together")


def test_rejoin_no_repeat_reward():
    world = make_world(60, inventory={1: {8: 1}})
    host, g1, g2 = fakes(world)
    donate(world.games[1], [8])
    world.run(4000)
    assert rewards(g1) == {32: 1} and donated(host) == [8]
    g1.progress[8] = False
    world.games[1].node.call("mistrimulti_events_reset")
    world.run(6000)
    assert donated(g1) == [8] and debug(world, 1)["synced"]
    assert total_rewards(world) == {32: 1} and g1.renown == [8] and g1.popups == [(PROGRESS, 8)] and len(g1.reward_popups) == 1
    g2.inv[8] = 1
    donate(world.games[2], [8])
    world.run(4000)
    assert g2.inv[8] == 1 and total_rewards(world) == {32: 1}
    g2.progress[1] = True
    world.games[2].node.call("mistrimulti_events_reset")
    world.run(6000)
    assert donated(g2) == [8] and g2.facts.get("museum_donated_it1", "unset") is None
    assert_clean(world)
    print("PASS: a rejoining guest shows the host's museum, and a completed set is never paid again, to anyone")


def test_host_and_single_player_unchanged():
    world = make_world(70, inventory={0: {4: 1, 5: 1}})
    host, g1, g2 = fakes(world)
    assert donate(world.games[0], [4, 5]) == "native"
    assert host.museum_inst["spawn_menu"] == host.native_spawn_menu
    assert rewards(host) == {30: 1} and host.renown == [4, 5]
    world.run(3000)
    assert_same_museum(world, "host donation")
    assert total_rewards(world) == {30: 1} and g1.renown == [] and g1.popups == []
    node = world.games[1].node
    node.rt["enabled"] = False
    assert press(world.games[1]) is None and g1.museum_inst["spawn_menu"] == g1.native_spawn_menu
    node.rt["enabled"] = True
    ctx = gml.GStruct(local_key="misc_local/inspect", subject=g1.museum_inst, input_id=6)
    assert node.call("mistrimulti_museum_press", ctx) is None
    ctx = gml.GStruct(local_key="misc_local/interact", subject=gml.GInstance(object_index="obj_other"), input_id=6)
    assert node.call("mistrimulti_museum_press", ctx) is None
    world.games[2].node.call("mistrimulti_museum_peer", 0, True, "new")
    assert press(world.games[2]) is False and any("Waiting" in n for n in g2.notes)
    assert press(world.games[1]) is None
    node.interp.call_value(g1.museum_inst["spawn_menu"], [], 0)
    node.interp.call_value(g1.mcps[-1]["options"][1][1], [], 0)
    assert g1.museum_inst["menu_inst"]["kind"] == 9
    count = len(g1.mcps)
    node.interp.call_value(g1.museum_inst["menu_inst"]["on_free"], [], 0)
    assert len(g1.mcps) == count + 1
    assert_clean(world)
    print("PASS: the host and single player use the game's own museum; guests wait for the host's museum before donating")


def test_host_basket_race():
    world = make_world(80, inventory={0: {5: 1}, 1: {5: 1, 2: 1}}, start=[4])
    host, g1, g2 = fakes(world)
    basket = host.basket(25)
    basket["maximum_item_counts"][5] = 1
    basket["maximum_item_counts"][2] = 1
    assert host.put(basket, 5)
    host.museum_inst["menu_inst"] = G(left=basket, close_requested=False)
    donate(world.games[1], [5, 2])
    world.run(4000)
    assert g1.inv[5] == 1 and g1.inv[2] == 0 and rewards(g1) == {}, g1.inv
    assert basket["maximum_item_counts"][2] == 0
    host.museum_inst["menu_inst"] = None
    host.inv[5] = 1
    basket["slots"].clear()
    host.native_donate([5])
    world.run(3000)
    assert total_rewards(world) == {30: 1} and rewards(host) == {30: 1}
    assert_same_museum(world, "host basket")
    print("PASS: an item in the host's own open basket is refused to guests, and an item a guest gave is locked out of it")


def _waiting_reward(seed):
    world = make_world(seed, inventory={1: {1: 1, 2: 1}}, start=[3])
    host, g1, _ = fakes(world)
    g1.popups_wait = True
    donate(world.games[1], [1, 2])
    world.run(4000)
    assert debug(world, 1)["pending"] == "" and donated(g1) == [1, 2, 3] and len(g1.awaiting) == 1 and g1.reward_popups == []
    return world, host, g1


def test_reward_while_its_popup_waits():
    world, host, g1 = _waiting_reward(41)
    host.records["u1"] = dict(g1.inv)
    g1.awaiting.clear()
    g1.inv = dict(host.records["u1"])
    assert rewards(g1) == {30: 1}, "crash after a record: " + str(g1.inv)
    world, host, g1 = _waiting_reward(42)
    g1.awaiting.clear()
    g1.inv = dict(host.records["u1"])
    assert rewards(g1) == {30: 1}, "crash before a record: " + str(g1.inv)
    for recorded in (False, True):
        world, host, g1 = _waiting_reward(43)
        if recorded:
            host.records["u1"] = dict(g1.inv)
        world.games[1].node.call("mistrimulti_events_reset")
        g1.inv = dict(host.records["u1"])
        world.run(4000)
        g1.open_popups()
        assert rewards(g1) == {30: 1} and total_rewards(world) == {30: 1}, (recorded, g1.inv)
    world, host, g1 = _waiting_reward(44)
    g1.open_popups()
    assert nz(g1.inv) == {30: 1} and len(g1.reward_popups) == 1 and total_rewards(world) == {30: 1}, g1.inv
    assert [(c["set"], c["wing"], c["day"]) for c in g1.completions] == [("river", "wing0", 3)]
    assert_clean(world)
    print("PASS: a set's reward is received once, also when the guest crashes or reconnects while its popup is waiting")


def test_donate_waits_for_the_last_record():
    world = make_world(45, inventory={1: {1: 1}})
    _, g1, _ = fakes(world)
    node = world.games[1].node
    basket = g1.basket(25)
    basket["maximum_item_counts"][1] = 1
    assert g1.put(basket, 1)
    states = []
    button = G(set_unlocked=states.append)
    for revision, saved in ((4, 3), (4, 4)):
        node.rt.update(player_revision=revision, player_saved_revision=saved)
        node.call("mistrimulti_museum_donate_think", button, basket)
    assert states == [False, True], states
    print("PASS: Donate is locked while a character record is still on its way to the host")


def test_cancelled_menu_gives_items_back():
    world = make_world(95, inventory={1: {1: 1, 2: 2}})
    host, g1, _ = fakes(world)
    node = world.games[1].node
    press(world.games[1])
    node.interp.call_value(g1.museum_inst["spawn_menu"], [], 0)
    node.interp.call_value(g1.mcps[-1]["options"][0][1], [], 0)
    menu = g1.museum_inst["menu_inst"]
    assert g1.put(menu["left"], 1) and g1.put(menu["left"], 2) and g1.inv == {1: 0, 2: 1}
    node.interp.call_value(menu["on_free"], [], 0)
    assert g1.inv == {1: 1, 2: 2} and g1.dropped == [], (g1.inv, g1.dropped)
    world.run(3000)
    assert donated(host) == [] and debug(world, 0)["applied"] == 0 and g1.inv == {1: 1, 2: 2}
    assert_clean(world)
    print("PASS: a donation menu closed without donating gives every item back to the inventory once")


def test_expired_answer_is_claimed():
    world = make_world(81, inventory={1: {1: 1, 2: 1, 3: 1, 20: 1}})
    host, g1, g2 = fakes(world)
    node = world.games[1].node
    world.net.block(0, 1)
    assert donate(world.games[1], [1, 2, 3]) == "asked"
    world.run(500)
    assert donated(host) == [1, 2, 3]
    rid = debug(world, 1)["pending"]
    node.call("mistrimulti_museum_give_reply", 0, None, gml.GStruct(id=rid, kind="museum_give", lost=False, expired=True))
    node.call("__mistrimulti_ev_forget", rid)
    world.net.block(0, 1, False)
    world.run(5000)
    assert nz(g1.inv) == {20: 1, 30: 1}, ("the donor still holds what the museum took, or has no reward", nz(g1.inv))
    assert sorted(g1.renown) == [1, 2, 3], g1.renown
    assert host.records["u1"] == {20: 1, 30: 1}, host.records["u1"]
    assert debug(world, 1)["pending"] == ""
    node.call("mistrimulti_event_request", "museum_give", gml.GStruct(w=rid))
    world.run(3000)
    assert nz(g1.inv) == {20: 1, 30: 1} and sorted(g1.renown) == [1, 2, 3]
    assert_clean(world)
    print("PASS: a donation whose answer expired is claimed from the host once: items given up, reward and renown paid once")


def test_parcel_needs_the_bound_install():
    world = make_world(82, inventory={1: {1: 1, 2: 1, 3: 1, 20: 1}, 2: {20: 1}})
    host, g1, g2 = fakes(world)
    world.games[0].node.rt["trust_bound"] = lambda slot, uid: uid == f"u{int(slot)}"
    node = world.games[1].node
    world.net.block(0, 1)
    assert donate(world.games[1], [1, 2, 3]) == "asked"
    world.run(500)
    assert donated(host) == [1, 2, 3]
    rid = debug(world, 1)["pending"]
    world.games[2].feature.frame = lambda: {"uid": "u1"}
    world.run(1000)
    world.games[2].node.call("mistrimulti_event_request", "museum_give", gml.GStruct(w=rid))
    world.run(2000)
    assert len(world.games[0].node.rt["museum"]["parcels"]) == 1, "another guest took the donor's parcel"
    node.call("mistrimulti_museum_give_reply", 0, None, gml.GStruct(id=rid, kind="museum_give", lost=False, expired=True))
    node.call("__mistrimulti_ev_forget", rid)
    world.net.block(0, 1, False)
    world.run(5000)
    assert nz(g1.inv) == {20: 1, 30: 1}, ("the donor lost its reward to the impostor", nz(g1.inv))
    assert nz(g2.inv) == {20: 1}, nz(g2.inv)
    assert sorted(g1.renown) == [1, 2, 3], g1.renown
    print("PASS: a guest that claims another player's uid cannot take that player's museum parcel")


TESTS = [test_parcel_needs_the_bound_install, test_int64_item_ids, test_cancelled_menu_gives_items_back, test_reward_while_its_popup_waits, test_donate_waits_for_the_last_record, test_expired_answer_is_claimed, test_guest_donates, test_lossy_network, test_race_same_last_item, test_race_two_items, test_refusal_returns_item,
         test_guest_drops_mid_request, test_host_restart, test_rejoin_no_repeat_reward, test_host_and_single_player_unchanged,
         test_host_basket_race]

if __name__ == "__main__":
    wanted = sys.argv[1:]
    for test in TESTS:
        if not wanted or test.__name__ in wanted:
            test()
    sys.exit(0)
