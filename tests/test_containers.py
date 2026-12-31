import json
import math
import random
import sys

from event_sim import GmlNode, World
import gml_subset as gml
from test_event_features import FeatureNode

NAMES = ["apple", "bread", "sword", "coin", "potion", "bee"]
CAP = {"apple": 99, "bread": 99, "sword": 1, "coin": 999, "potion": 20, "bee": 99}
TAGS = {"apple": ("bugs",), "bread": ("bugs", "bee"), "bee": ("bee",)}
SIZE = 6
ROOM = "farm:undefined"


def item_json(name, infusion=None):
    return {"item_id": name, "inner_item": None, "gold_to_gain": None, "cosmetic": None, "animal_cosmetic": None,
            "infusion": infusion, "auto_use": False, "pet_cosmetic_set_name": None, "date_photo": None}


def make_item(name, infusion=None):
    item = gml.GStruct()
    item["item_id"] = NAMES.index(name)
    item["name"] = name
    item["infusion"] = infusion
    item["auto_use"] = False
    item["prototype"] = gml.GStruct(max_stack=CAP[name], tags=gml.GStruct(contains=lambda tag: tag in TAGS.get(name, ())))
    item["serialize"] = lambda: gml.from_json(item_json(name, infusion))
    item["partial_eq"] = lambda other: other["item_id"] == item["item_id"] and other["infusion"] == infusion
    item["clone"] = lambda: make_item(name, infusion)
    return item


def live_from_json(data):
    return make_item(data["item_id"], data["infusion"])


class Inv:

    def __init__(self, size):
        self.struct = gml.GStruct(maximum_item_counts=gml.GArray([None] * len(NAMES)))
        self.slots = [self.make_slot(i) for i in range(size)]
        self.struct["size"] = lambda: len(self.slots)
        self.struct["slot"] = lambda i: self.slots[int(i)]
        self.struct["total_items"] = lambda: sum(s["count"] for s in self.slots)

    def make_slot(self, index):
        slot = gml.GStruct(item=None, count=0, updates=0, required_tags=gml.GArray(), index=index, one_slot=False)

        def add(item, count=1):
            if slot["item"] is None:
                slot["item"] = item
            slot["count"] += count
            slot["updates"] += 1

        def remove(amount):
            slot["updates"] += 1
            slot["count"] -= amount
            if slot["count"] <= 0:
                slot["count"] = 0
                slot["item"] = None

        def room(item):
            if slot["count"] != 0 and not slot["item"]["partial_eq"](item):
                return 0
            if slot["one_slot"]:
                return 1 if slot["count"] == 0 else 0
            return max(item["prototype"]["max_stack"] - slot["count"], 0)

        slot["add"], slot["remove"], slot["room_for_item"] = add, remove, room
        return slot

    def add(self, item, count):
        left = count
        for want_empty in (False, True):
            for slot in self.slots:
                if left <= 0:
                    return 0
                if (slot["count"] == 0) != want_empty:
                    continue
                room = slot["room_for_item"](item)
                if room > 0:
                    k = min(room, left)
                    slot["add"](item, k)
                    left -= k
        return left

    def total(self, name):
        return sum(s["count"] for s in self.slots if s["item"] is not None and s["item"]["name"] == name)

    def contents(self):
        return {s["index"]: (s["item"]["name"], s["item"]["infusion"], s["count"]) for s in self.slots if s["count"] > 0}


class Inst(gml.GInstance):
    pass


class ContainerNode(FeatureNode):
    extra_files = FeatureNode.extra_files + ("MistriMultiContainers.gml", "MistriMultiDrops.gml")

    def builtins(self):
        out = super().builtins()
        out["ItemId"] = gml.GStruct(RecipeScroll=900, CraftingScroll=901, LEN=len(NAMES))
        self.chests = {}
        self.chest_list = []
        self.player = Inv(8)
        self.lf = Inv(SIZE)
        self.instances = {}
        self.next_uid = 1
        self.notes = []
        self.menus = {}
        self.overflow = []
        self.lost = []
        self.seeds = []
        self.used = []
        self.ari = Inst(uid=0, x=80, y=80)
        self.rng = random.Random(self.slot_seed())
        lost = self.lost

        def lost_remove(i):
            del lost[int(i)]
        grid = gml.GStruct(dyn_index=None, lost_items=gml.GStruct(push=lambda e: lost.append(e), count=lambda: len(lost),
                                                                   get=lambda i: lost[int(i)], remove=lost_remove))
        self.grid = grid

        def give_item(item, count=1, *flags):
            left = self.player.add(item, count)
            if left:
                self.overflow.append((item["name"], left))

        ari = gml.GStruct(name="test", inventory=self.player.struct, held_item_index=0, end_of_day_status=None,
                          give_item=give_item)
        self.ari_struct = ari

        def create(x, y, layer, obj):
            uid = self.next_uid
            self.next_uid += 1
            inst = Inst(uid=uid, x=x, y=y, kill_timer=-1, kill_target=None, lerping_to_player=False, v=0, v_counter=0,
                        final_x=x, final_y=y, thrown_by_ari=False, mist_id=None, items=None)

            def setup(items):
                inst["items"] = items
            inst["setup"] = setup
            self.instances[uid] = inst
            return inst

        def lst(arr):
            return gml.GStruct(count=lambda: len(arr), get=lambda i: arr[int(i)], first=lambda: arr[0] if arr else None)

        def string(value):
            return f"inst{value['uid']}" if isinstance(value, Inst) else gml.gml_string(value)

        out.update({
            "ARI": ari, "obj_ari": self.ari, "obj_item": "obj_item", "GRID": grid,
            "GRIDS": gml.GArray([grid]), "STORAGE_NODES": gml.GStruct(count=lambda: len(self.chest_list),
                                                                       get=lambda i: self.chest_list[int(i)]),
            "ANCHOR": gml.GStruct(get_menu=lambda t: self.menus.get(int(t)), wrap_for_local=lambda s: s),
            "Menu": gml.GStruct(Storage=1, Crafting=2),
            "deserialize_live_item": live_from_json, "try_string_to_item_id": lambda s: NAMES.index(s) if s in NAMES else None,
            "is_nullish": lambda v: v is None, "abs": abs, "round": lambda v: int(math.floor(v + 0.5)),
            "instance_exists": lambda x: x is self.ari or (isinstance(x, Inst) and x["uid"] in self.instances),
            "instance_create_layer": create, "instance_destroy": lambda x: self.instances.pop(x["uid"], None) and None,
            "ListFromArray": lst, "string": string, "use_item_fast": lambda item: self.used.append(item["name"]),
            "irandom_range": lambda a, b: self.rng.randint(int(a), int(b)),
            "random_set_seed": lambda s: self.seeds.append(("seed", s)), "randomize": lambda: self.seeds.append(("random",)),
            "create_notification": lambda text: self.notes.append(text), "mistrimulti_room_key": lambda: ROOM,
            "ChestIcon": gml.GStruct(LEN=3), "chest_icon_to_string": lambda i: ("carrot", "fish", "gem")[int(i)],
            "LOST_AND_FOUND": self.lf.struct, "LocationId": gml.GStruct(Farm=0, Town=1, Dungeon=2, LEN=3),
        })
        return out

    def slot_seed(self):
        return 1000 + getattr(self, "slot", 0)

    def setup(self):
        super().setup()
        self.rt.update(enabled=True, player_last_checkpoint=1, uid=f"uid-{self.slot}")
        self.interp.functions["__mistrimulti_dr_instances"] = lambda: gml.GArray(self.instances.values())

    def add_chest(self, key_xy, contents, bin=False, inside=False, machine=False):
        inv = Inv(4 if machine else SIZE)
        for i, (name, count) in contents.items():
            inv.slots[i]["add"](make_item(name), count)
        for s in inv.slots:
            s["updates"] = 0
        grid = gml.GStruct(location_id=0, dyn_index=None, parent_node=None)
        if inside:
            grid = self.dyn_grids[5 if self.slot == 1 else 0] if self.dyn_grids else self.add_building(64, 52, 5 if self.slot == 1 else 0)
        proto = (gml.GStruct(interaction_chest=None, factory=gml.GStruct(inventory_size=4, legal_tags=gml.GArray(["bugs"]),
                                                                         illegal_tags=gml.GArray(["bee"]))) if machine
                 else gml.GStruct(interaction_chest=gml.GStruct(shipping_bin=bin)))
        node = gml.GStruct(prototype=proto, inventory=inv.struct, top_left_x=key_xy[0], top_left_y=key_xy[1], parent_grid=grid)
        node["inv"] = inv
        if not machine:
            node.update(chest_icon=None, use_in_crafting=not bin)
        self.chests[key_xy] = node
        self.chest_list.append(node)
        return inv

    def add_machine(self, key_xy, contents=None, size=4):
        inv = Inv(size)
        for s in inv.slots:
            s["one_slot"] = True
        for i, name in (contents or {}).items():
            inv.slots[i]["add"](make_item(name), 1)
        for s in inv.slots:
            s["updates"] = 0
        grid = gml.GStruct(location_id=0, dyn_index=None, parent_node=None)
        factory = gml.GStruct(inventory_size=size, legal_tags=gml.GArray(["bee"]), illegal_tags=gml.GArray())
        node = gml.GStruct(prototype=gml.GStruct(interaction_chest=None, factory=factory),
                           inventory=inv.struct, top_left_x=key_xy[0], top_left_y=key_xy[1], parent_grid=grid,
                           production_request=None, production_tier=None, day_count=0, renderer=None)
        node["inv"] = inv
        self.chests[key_xy] = node
        self.chest_list.append(node)
        return inv

    def inv(self, key_xy):
        return self.chests[key_xy]["inv"]

    def drop(self, name, n, x=80, y=80, thrown=False):
        inst = self.interp.builtins["instance_create_layer"](x, y, "Instances", "obj_item")
        inst["setup"](self.interp.builtins["ListFromArray"]([make_item(name) for _ in range(n)]))
        inst["thrown_by_ari"] = thrown
        return inst

    def leave_room(self):
        for inst in list(self.instances.values()):
            self.grid["lost_items"]["push"](gml.GStruct(x=inst["x"], y=inst["y"], items=inst["items"]))
        self.instances.clear()
        self.grid["dyn_index"] = 9

    def enter_room(self):
        self.grid["dyn_index"] = None
        for e in list(self.lost):
            inst = self.interp.builtins["instance_create_layer"](e["x"], e["y"], "Instances", "obj_item")
            inst["setup"](e["items"])
            inst["v_counter"] = 60
        self.lost.clear()

    def chase(self, inst):
        inst["kill_timer"], inst["kill_target"] = 5, self.ari

    def game_step(self):
        for inst in list(self.instances.values()):
            if inst["kill_timer"] == -1 or inst["kill_target"] is not self.ari:
                continue
            inst["kill_timer"] -= 3
            if inst["kill_timer"] <= 0:
                items = inst["items"]
                for i in range(items["count"]()):
                    self.ari_struct["give_item"](items["get"](i), 1)
                self.instances.pop(inst["uid"], None)

    def count_at(self, name):
        return self.player.total(name)

    def held(self, index=0):
        self.ari_struct["held_item_index"] = index


class TrustedContainerNode(ContainerNode):
    extra_files = ContainerNode.extra_files + ("MistriMultiTrust.gml",)

    def builtins(self):
        out = super().builtins()
        self.files = {}
        out.update({"file_exists": lambda p: p in self.files,
                    "try_read_json_file": lambda p: gml.from_json(json.loads(self.files[p])) if p in self.files else None,
                    "mistrimulti_data_dir": lambda: "mod", "save_text_file": lambda p, t: self.files.__setitem__(p, t),
                    "file_rename": lambda a, b: self.files.__setitem__(b, self.files.pop(a)), "mmapi_log_info": lambda *a: None})
        return out


class Driver:

    def __init__(self, game, room=ROOM, x=80, y=80):
        self.game, self.node = game, game.node
        self.room, self.x, self.y = room, x, y
        self.node.interp.call("mistrimulti_containers_register_events")
        self.node.interp.call("mistrimulti_drops_register_events")

    def frame(self):
        rt = self.node.rt
        return {"epoch": rt["epoch"], "uid": rt["uid"], "world": rt["world_key"], "room": self.room, "x": self.x, "y": self.y}

    def tick(self, now):
        node = self.node
        node.ari["x"], node.ari["y"] = self.x, self.y
        node.interp.call("mistrimulti_drops_frame")
        if not getattr(self, "waiting", False):
            node.interp.call("mistrimulti_containers_tick")
        node.interp.call("mistrimulti_drops_tick")
        node.game_step()


def make_world(seed, guests=2, chests=None, inside=None, node=ContainerNode, **faults):
    world = World(seed, {i: node for i in range(guests + 1)}, **faults)
    for game in world.games.values():
        game.feature = Driver(game)
        for xy, contents in (chests or {}).items():
            game.node.add_chest(xy, contents)
        for xy, contents in (inside or {}).items():
            game.node.add_chest(xy, contents, inside=True)
    for slot in range(1, guests + 1):
        host = world.games[0].node
        host.rt["player_sessions"][slot] = gml.GStruct(uid=f"uid-{slot}", epoch="e", revision=0)
    return world


def settle(world, ms=4000):
    world.run(ms)


def store_record(world, slot, inventory):
    host = world.games[0].node
    slots = []
    for name, count in inventory.items():
        slots.append({"required_tags": [], "item": item_json(name), "count": count})
    while len(slots) < 8:
        slots.append({"required_tags": [], "item": None, "count": 0})
    host.store[f"uid-{slot}"] = {"revision": 0, "data": {"uid": f"uid-{slot}", "world": "world_1", "inventory": slots}}


def record_totals(world):
    totals = {}
    host = world.games[0].node
    for uid, rec in host.store.items():
        for s in rec["data"].get("inventory", []):
            if s["item"] is not None and s["count"] > 0:
                totals[s["item"]["item_id"]] = totals.get(s["item"]["item_id"], 0) + s["count"]
    return totals


def host_chest_total(world, name):
    host = world.games[0].node
    return sum(inv_total(host.inv(xy), name) for xy in host.chests)


def inv_total(inv, name):
    return inv.total(name)


def table_units(world, name):
    dr = world.games[0].node.rt["dr"]
    total = 0
    for e in dr["table"].values():
        for it, n in e["g"]:
            if it["item_id"] == name:
                total += n
    return total


def private_units(world, name, slot=None):
    total = 0
    for game in world.games.values():
        if slot is not None and game.slot != slot:
            continue
        node = game.node
        recs = node.rt["dr"]["recs"]
        for inst in node.instances.values():
            rec = recs.get(f"inst{inst['uid']}")
            if rec is not None and rec["wid"] == 0 and rec["state"] in ("new", "local"):
                items = inst["items"]
                total += sum(1 for i in range(items["count"]()) if items["get"](i)["name"] == name)
    return total


def player_total(world, name, slots=None):
    return sum(game.node.player.total(name) for game in world.games.values() if slots is None or game.slot in slots)


def conserved(world, name, expected, label):
    parts = {
        "chests": host_chest_total(world, name),
        "players": player_total(world, name),
        "records": 0,
        "table": table_units(world, name),
        "private": private_units(world, name),
    }
    total = parts["chests"] + parts["players"] + parts["table"] + parts["private"]
    assert total == expected, f"{label}: {name} total {total} != {expected} {parts}"
    return parts


def converged(world, label):
    host = world.games[0].node
    for game in world.games.values():
        if game.slot == 0:
            continue
        for xy in host.chests:
            assert game.node.inv(xy).contents() == host.inv(xy).contents(), (
                f"{label}: guest {game.slot} chest {xy} {game.node.inv(xy).contents()} != host {host.inv(xy).contents()}")


def clean(world, label):
    for game in world.games.values():
        debug = game.node.call("mistrimulti_events_debug")
        assert debug["errors"] == 0, (label, game.slot, debug, game.warnings[:4])
        assert game.warnings == [], (label, game.slot, game.warnings[:4])


# The menus

def ui_take(game, xy, index, n):
    chest = game.node.inv(xy).slots[index]
    item = chest["item"]
    n = min(n, chest["count"])
    chest["remove"](n)
    assert game.node.player.add(item, n) == 0
    return n


def craft(game, uses, makes):
    game.node.menus[2] = gml.GStruct(name="crafting")
    for xy, index, n in uses:
        game.node.inv(xy).slots[index]["remove"](n)
    assert game.node.player.add(make_item(makes[0]), makes[1]) == 0


def ui_put(game, xy, index, name, n):
    left = n
    for slot in game.node.player.slots:
        if left and slot["item"] is not None and slot["item"]["name"] == name:
            k = min(left, slot["count"])
            slot["remove"](k)
            left -= k
    assert left == 0, "test bug: the player does not have that"
    game.node.inv(xy).slots[index]["add"](make_item(name), n)


def new_item_total(world, name):
    return (host_chest_total(world, name) + player_total(world, name) + table_units(world, name)
            + private_units(world, name))


# Scenarios

A = (10, 10)
B = (20, 10)


def test_basic():
    world = make_world(1, chests={A: {0: ("apple", 10), 1: ("bread", 4)}}, loss=0.05, jitter=30)
    host, g1, g2 = (world.games[i].node for i in range(3))
    settle(world, 4000)
    ui_take(world.games[1], A, 0, 4)
    settle(world)
    assert host.inv(A).contents()[0] == ("apple", None, 6) and g2.inv(A).contents()[0] == ("apple", None, 6)
    assert g1.player.total("apple") == 4
    ui_put(world.games[1], A, 3, "apple", 1)
    ui_put(world.games[1], A, 0, "apple", 2)
    settle(world)
    assert host.inv(A).contents() == {0: ("apple", None, 8), 1: ("bread", None, 4), 3: ("apple", None, 1)}, host.inv(A).contents()
    converged(world, "basic")
    host.inv(A).slots[1]["remove"](4)
    host.inv(A).slots[5]["add"](make_item("potion"), 3)
    settle(world)
    converged(world, "host edit")
    assert g1.inv(A).contents()[5] == ("potion", None, 3)
    conserved(world, "apple", 10, "basic")
    clean(world, "basic")
    print("PASS: basic: take, put, host edit; every replica follows; nothing lost")


def test_simultaneous_takes():
    for first in (1, 2):
        world = make_world(2 + first, chests={A: {0: ("apple", 10)}}, loss=0.1, dup=0.1, jitter=40)
        settle(world, 4000)
        order = [first, 3 - first]
        for slot in order:
            ui_take(world.games[slot], A, 0, 7)
        settle(world, 5000)
        host = world.games[0].node
        mine = [world.games[s].node.player.total("apple") for s in (1, 2)]
        assert sorted(mine) == [0, 7] and host.inv(A).contents()[0] == ("apple", None, 3), (mine, host.inv(A).contents())
        converged(world, "simultaneous")
        conserved(world, "apple", 10, "simultaneous")
        clean(world, "simultaneous")
    world = make_world(9, chests={A: {0: ("apple", 10)}}, loss=0.1, jitter=40)
    settle(world, 4000)
    ui_take(world.games[1], A, 0, 4)
    ui_take(world.games[2], A, 0, 4)
    settle(world, 5000)
    assert world.games[0].node.inv(A).contents()[0] == ("apple", None, 2)
    assert world.games[1].node.player.total("apple") == 4 and world.games[2].node.player.total("apple") == 4
    converged(world, "merge")
    clean(world, "merge")
    world = make_world(10, chests={A: {0: ("apple", 10)}}, jitter=40)
    settle(world, 4000)
    world.games[2].node.player.slots[0]["add"](make_item("apple"), 5)
    ui_take(world.games[1], A, 0, 10)
    ui_put(world.games[2], A, 0, "apple", 5)
    settle(world, 5000)
    assert world.games[1].node.player.total("apple") + world.games[2].node.player.total("apple") + \
        host_chest_total(world, "apple") == 15
    converged(world, "take and put")
    clean(world, "take and put")
    print("PASS: simultaneous takes of the same stack: exactly one wins, partial takes merge, take and put cross")


IN = (4, 4)
IN_ROOM = "farm:b64_52"


def test_chest_inside_a_building():
    world = make_world(41, chests={A: {0: ("apple", 5)}}, inside={IN: {0: ("apple", 10), 1: ("bread", 4)}}, loss=0.05, jitter=30)
    host, g1, g2 = (world.games[i].node for i in range(3))
    settle(world, 4000)
    assert g1.dyn_grids and list(g1.dyn_grids) == [5] and list(host.dyn_grids) == [0]
    keys = [sorted(n.rt["ct"]["keys"]) for n in (host, g1, g2)]
    assert keys[0] == keys[1] == keys[2] == ["0:10,10", "0:b64_52/4,4", "1:lost_and_found"], keys
    world.games[1].feature.room = IN_ROOM
    ui_take(world.games[1], IN, 0, 4)
    settle(world)
    assert host.inv(IN).contents()[0] == ("apple", None, 6) and g2.inv(IN).contents()[0] == ("apple", None, 6)
    assert g1.player.total("apple") == 4
    ui_take(world.games[2], IN, 1, 3)
    settle(world)
    assert host.inv(IN).contents()[1] == ("bread", None, 4) and g2.player.total("bread") == 0, (host.inv(IN).contents(), g2.player.total("bread"))
    converged(world, "inside")
    conserved(world, "apple", 15, "inside")
    clean(world, "inside")
    g2.inv(IN).slots[0]["add"](make_item("apple"), 1)
    g2.inv(IN).slots[0]["updates"] = 0
    g2.call("mistrimulti_events_reset")
    settle(world, 6000)
    assert g2.inv(IN).contents()[0] == ("apple", None, 6), g2.inv(IN).contents()
    print("PASS: a chest inside a building has the same key in games that number it differently; only a player in that "
          "building may use it")


def test_chest_picture_and_crafting_switch():
    world = make_world(43, chests={A: {0: ("apple", 5)}, B: {}}, loss=0.05, jitter=30)
    host, g1, g2 = (world.games[i].node for i in range(3))

    def looks(xy=A):
        return [(n.chests[xy]["chest_icon"], n.chests[xy]["use_in_crafting"]) for n in (host, g1, g2)]
    host.chests[A].update(chest_icon=2)
    settle(world)
    assert looks() == [(2, True)] * 3, looks()
    g1.chests[A].update(chest_icon=1, use_in_crafting=False)
    settle(world)
    assert looks() == [(1, False)] * 3 and looks(B) == [(None, True)] * 3, (looks(), looks(B))
    g2.chests[A].update(chest_icon=None)
    settle(world)
    assert looks() == [(None, False)] * 3, looks()
    # both at once: one of them wins everywhere
    g1.chests[A].update(chest_icon=1)
    g2.chests[A].update(chest_icon=2)
    settle(world)
    assert len(set(looks())) == 1 and looks()[0][0] in (1, 2), looks()
    # a guest that starts over gets it from the host; one in another room cannot change it
    g2.chests[A].update(chest_icon=None, use_in_crafting=True)
    g2.rt["ct"]["chests"]["0:10,10"].update(icon=None, craft=True)
    g2.call("mistrimulti_events_reset")
    settle(world, 6000)
    assert len(set(looks())) == 1, looks()
    was = looks()[0]
    world.games[1].feature.room = "town:elsewhere"
    settle(world, 1500)
    g1.chests[A].update(chest_icon=0)
    settle(world)
    assert looks() == [was] * 3, looks()
    for bad in ({}, {"i": 5, "u": 1}, {"i": "nothing", "u": 1}, {"i": "gem", "u": "yes"}, {"i": "gem"}):
        host.call("mistrimulti_chest_look_request", 1, gml.GStruct(k="0:10,10", **bad), None)
    assert looks()[0] == was
    clean(world, "looks")
    print("PASS: the picture on a chest and its crafting switch are the same for everybody, also after joining again")


def test_unsynced_replica_is_corrected():
    world = make_world(11, chests={A: {0: ("apple", 3)}}, jitter=30)
    for slot in (1, 2):
        inv = world.games[slot].node.inv(A)
        inv.slots[0]["add"](make_item("apple"), 5)
        inv.slots[0]["updates"] = 0
    world.net.block(0, 1)
    world.run(1000)
    ui_take(world.games[1], A, 0, 8)
    world.run(1500)
    assert world.games[1].node.player.total("apple") == 8
    world.net.block(0, 1, False)
    settle(world, 6000)
    assert world.games[1].node.player.total("apple") == 0, world.games[1].node.player.total("apple")
    assert world.games[0].node.inv(A).contents()[0] == ("apple", None, 3)
    converged(world, "stale")
    conserved(world, "apple", 3, "stale")
    clean(world, "stale")
    print("PASS: a take from a stale replica is refused, the guest gives the items back and shows the host's chest")


def test_edit_undone_before_it_could_be_sent():
    world = make_world(12, chests={A: {0: ("apple", 3)}}, jitter=30)
    inv = world.games[1].node.inv(A)
    inv.slots[0]["add"](make_item("apple"), 5)
    inv.slots[0]["updates"] = 0
    world.net.block(0, 1)
    world.run(1000)
    ui_take(world.games[1], A, 0, 8)
    world.run(800)
    ui_put(world.games[1], A, 0, "apple", 8)
    world.run(800)
    world.net.block(0, 1, False)
    settle(world, 6000)
    assert world.games[1].node.player.total("apple") == 0, world.games[1].node.player.total("apple")
    assert world.games[1].node.inv(A).contents()[0] == ("apple", None, 3), world.games[1].node.inv(A).contents()
    assert world.games[0].node.inv(A).contents()[0] == ("apple", None, 3)
    converged(world, "undone")
    conserved(world, "apple", 3, "undone")
    clean(world, "undone")
    print("PASS: an edit undone before it could be sent leaves no stale slot")


def test_exact_conservation_under_faults():
    for seed in (31, 32, 33, 34):
        rng = random.Random(seed)
        world = make_world(seed, chests={A: {0: ("apple", 20), 1: ("bread", 10)}, B: {2: ("potion", 5)}},
                           loss=0.15, dup=0.15, jitter=100)
        settle(world, 4000)
        for g in (1, 2):
            world.games[g].node.player.slots[0]["add"](make_item("apple"), 6)
            world.games[g].node.player.slots[1]["add"](make_item("bread"), 3)
        start = {name: new_item_total(world, name) for name in ("apple", "bread", "potion")}
        for step in range(80):
            game = world.games[rng.choice((1, 2))]
            xy = rng.choice((A, B))
            inv = game.node.inv(xy)
            if rng.random() < 0.5:
                filled = [i for i in range(SIZE) if inv.slots[i]["count"] > 0]
                if filled:
                    ui_take(game, xy, rng.choice(filled), rng.randint(1, 8))
            else:
                names = [n for n in ("apple", "bread", "potion") if game.node.player.total(n) > 0]
                if names:
                    name = rng.choice(names)
                    cands = [i for i in range(SIZE) if inv.slots[i]["count"] == 0
                             or (inv.slots[i]["item"]["name"] == name and inv.slots[i]["count"] < 90)]
                    if cands:
                        ui_put(game, xy, rng.choice(cands), name, rng.randint(1, min(5, game.node.player.total(name))))
            world.run(rng.choice((0, 0, 20, 60, 200)))
        settle(world, 10000)
        converged(world, f"exact {seed}")
        clean(world, f"exact {seed}")
        for name in start:
            assert new_item_total(world, name) == start[name], (seed, name, new_item_total(world, name), start[name])
    print("PASS: 4 randomised runs, 2 guests, 15% loss, duplication and 100 ms jitter: item totals unchanged, replicas equal")


def test_hostile_requests():
    world = make_world(41, chests={A: {0: ("apple", 5)}}, jitter=10)
    host = world.games[0].node
    g1 = world.games[1].node
    settle(world, 4000)
    before = host.inv(A).contents()
    good = item_json("apple")
    cases = [
        {"k": A_KEY, "t": [good], "o": [[0, 0, 99, -1, 0]]},
        {"k": A_KEY, "t": [good], "o": [[0, 0, -1, -1, 0]]},
        {"k": A_KEY, "t": [good], "o": [[0, 0, 1, -1, 0], [0, 0, 1, -1, 0]]},
        {"k": A_KEY, "t": [good], "o": [[SIZE, -1, 0, 0, 1]]},
        {"k": A_KEY, "t": [good], "o": [[1, -1, 0, 3, 1]]},
        {"k": A_KEY, "t": [dict(good, item_id="nonsense")], "o": [[1, -1, 0, 0, 1]]},
        {"k": A_KEY, "t": [dict(good, auto_use=True)], "o": [[1, -1, 0, 0, 1]]},
        {"k": A_KEY, "t": [dict(good, infusion=["x"])], "o": [[1, -1, 0, 0, 1]]},
        {"k": A_KEY, "t": [good], "o": [[1, -1, 0, 0, 100]]},
        {"k": A_KEY, "t": [good], "o": [[1, -1, 0, 0, 1.5]]},
        {"k": A_KEY, "t": [good], "o": []},
        {"k": A_KEY, "t": "x", "o": "y"},
        {"k": "9:9,9", "t": [good], "o": [[1, -1, 0, 0, 1]]},
        {"k": 5, "t": [], "o": []},
        {"t": [], "o": []},
    ]
    for data in cases:
        g1.call("mistrimulti_event_request", "chest_tx", {"x": [data]})
        world.run(500)
    fine = {"k": A_KEY, "t": [good], "o": [[0, 0, 1, -1, 0]]}
    for data in ({"x": []}, {"x": "x"}, {"x": [fine] * 9}, {"x": [fine, fine]}, {"x": [fine, {"k": B_KEY, "t": [good], "o": [[0, 0, 1, -1, 0]]}]}, {}):
        g1.call("mistrimulti_event_request", "chest_tx", data)
        world.run(500)
    g1.call("mistrimulti_event_request", "chest_open", {"k": "nonsense"})
    g1.call("mistrimulti_event_request", "item_claim", {"id": "x"})
    g1.call("mistrimulti_event_request", "item_drop", {"loc": 0, "x": 0, "y": 0, "g": [[good, 5000]]})
    g1.call("mistrimulti_event_request", "item_drop", {"loc": 0, "x": 0, "y": 0, "g": [[good, 1], [item_json("bread"), 1]]})
    world.run(3000)
    assert host.inv(A).contents() == before, host.inv(A).contents()
    assert table_units(world, "apple") == 0 and table_units(world, "bread") == 0
    world.games[1].feature.room = "town:undefined"
    world.run(500)
    g1.call("mistrimulti_event_request", "chest_tx", {"x": [{"k": A_KEY, "t": [good], "o": [[0, 0, 1, -1, 0]]}]})
    world.run(3000)
    assert host.inv(A).contents() == before
    debug = host.call("mistrimulti_events_debug")
    assert debug["errors"] == 0, (debug, world.games[0].warnings[:3])
    print("PASS: 15 malformed or false chest requests, bad claims and drops: refused, no change, no exception")


A_KEY = "0:10,10"
B_KEY = "0:20,10"


def test_guest_disappears_mid_transaction():
    for gap_ms in (3000, 14000):
        world = make_world(50 + gap_ms // 1000, chests={A: {0: ("apple", 10)}}, jitter=20)
        settle(world, 4000)
        ui_take(world.games[1], A, 0, 6)
        world.run(60)
        world.net.partition(0, 1)
        world.run(gap_ms)
        world.net.partition(0, 1, False)
        settle(world, 12000)
        converged(world, f"gap {gap_ms}")
        conserved(world, "apple", 10, f"gap {gap_ms}")
        assert world.games[1].node.player.total("apple") == 6 and host_chest_total(world, "apple") == 4
        clean(world, f"gap {gap_ms}")
    print("PASS: a guest cut off right after moving items: the request still applies exactly once when it reconnects")


def test_guest_crash_mid_transaction_records():
    world = make_world(60, chests={A: {0: ("apple", 10)}}, jitter=20)
    host = world.games[0].node
    store_record(world, 1, {"apple": 5, "bread": 2})
    settle(world, 4000)
    world.games[1].node.player.slots[0]["add"](make_item("apple"), 5)
    world.games[1].node.player.slots[1]["add"](make_item("bread"), 2)
    ui_take(world.games[1], A, 0, 4)
    ui_put(world.games[1], A, 1, "bread", 2)
    settle(world, 3000)
    assert host_chest_total(world, "apple") == 6 and host_chest_total(world, "bread") == 2
    stored = record_totals(world)
    assert stored == {"apple": 9}, stored
    assert stored["apple"] + host_chest_total(world, "apple") == 15 and stored.get("bread", 0) + host_chest_total(world, "bread") == 2
    live = {n: world.games[1].node.player.total(n) for n in ("apple", "bread")}
    assert live["apple"] == 9 and live["bread"] == 0
    clean(world, "crash")
    print("PASS: guest crash before its checkpoint: the stored record already matches the chest (no loss, no duplicate)")


def checkpointing(world, slot):
    host, guest = world.games[0].node, world.games[slot].node
    for game in world.games.values():
        game.node.interp.call("mistrimulti_player_register_events")

    def capture():
        slots = [{"required_tags": [], "item": item_json(s["item"]["name"]) if s["count"] else None, "count": s["count"]}
                 for s in guest.player.slots]
        return guest.data({"v": 1, "uid": guest.rt["uid"], "world": guest.rt["world_key"], "inventory": slots})
    guest.interp.builtins["mistrimulti_player_capture"] = capture
    guest.interp.builtins["mistrimulti_player_items_unsettled"] = lambda: False
    guest.interp.functions["mistrimulti_charcache_remember"] = lambda: None
    guest.rt.update(player_ready=True, character_pending=False, player_revision=0, player_saved_revision=0, player_signature="")
    host.rt["player_sessions"][slot] = gml.GStruct(uid=guest.rt["uid"], epoch=guest.rt["epoch"], revision=0)

    def checkpoint():
        guest.interp.call("mistrimulti_player_checkpoint")
    return checkpoint


def test_a_record_the_host_edited_after_a_checkpoint_is_sent_again():
    world = make_world(65, guests=1, chests={A: {0: ("apple", 10)}}, jitter=20)
    g1 = world.games[1].node
    checkpoint = checkpointing(world, 1)
    settle(world, 4000)
    g1.player.slots[0]["add"](make_item("bread"), 20)
    checkpoint()
    settle(world, 2000)
    assert record_totals(world) == {"bread": 20}, record_totals(world)
    g1.player.slots[0]["remove"](5)
    g1.drop("bread", 5, 100, 100, thrown=True)
    world.run(300)
    checkpoint()
    settle(world, 4000)
    assert table_units(world, "bread") == 5
    checkpoint()
    settle(world, 3000)
    checkpoint()
    settle(world, 3000)
    assert record_totals(world).get("bread", 0) == g1.player.total("bread") == 15, (record_totals(world), "a throw")
    ui_take(world.games[1], A, 0, 4)
    checkpoint()
    settle(world, 3000)
    checkpoint()
    settle(world, 3000)
    checkpoint()
    settle(world, 3000)
    assert host_chest_total(world, "apple") == 6
    assert record_totals(world).get("apple", 0) == g1.player.total("apple") == 4, (record_totals(world), "a take")
    clean(world, "record edited after a checkpoint")
    print("PASS: a record the host edited after the guest's checkpoint already had the change is sent again: no loss, no double")


def test_the_lost_and_found_is_one_box():
    world = make_world(66, jitter=20)
    host, g1, g2 = (world.games[i].node for i in range(3))
    for node in (host, g1, g2):
        node.lf.slots[0]["add"](make_item("potion"), 3)
        node.lf.slots[1]["add"](make_item("bread"), 2)
        for s in node.lf.slots:
            s["updates"] = 0
    settle(world, 4000)
    host.lf.slots[0]["remove"](3)
    host.player.add(make_item("potion"), 3)
    settle(world, 3000)
    for node in (g1, g2):
        assert node.lf.contents() == host.lf.contents(), (node.lf.contents(), host.lf.contents())
    chest = g1.lf.slots[1]
    chest["remove"](2)
    g1.player.add(make_item("bread"), 2)
    settle(world, 3000)
    assert host.lf.contents() == {} and g2.lf.contents() == {}, (host.lf.contents(), g2.lf.contents())
    assert player_total(world, "potion") + host.lf.total("potion") == 3, "potions taken twice"
    assert player_total(world, "bread") + host.lf.total("bread") == 2, "bread taken twice"
    clean(world, "lost and found")
    print("PASS: the Lost and Found is one box: a guest sees the host's contents and a take leaves it for everybody")


def test_host_restart():
    world = make_world(70, chests={A: {0: ("apple", 10)}}, jitter=20)
    settle(world, 4000)
    ui_take(world.games[1], A, 0, 6)
    world.net.block(1, 0)
    world.run(80)
    world.start(0)
    world.games[0].feature = Driver(world.games[0])
    world.games[0].node.add_chest(A, {0: ("apple", 10)})
    world.games[0].node.rt["player_sessions"][1] = gml.GStruct(uid="uid-1", epoch="e", revision=0)
    world.games[0].node.rt["player_sessions"][2] = gml.GStruct(uid="uid-2", epoch="e", revision=0)
    world.net.block(1, 0, False)
    settle(world, 12000)
    host = world.games[0].node
    assert host.inv(A).contents() == {0: ("apple", None, 10)}, host.inv(A).contents()
    assert world.games[1].node.player.total("apple") == 0, "the lost request must be undone"
    converged(world, "restart")
    conserved(world, "apple", 10, "restart")
    ui_take(world.games[2], A, 0, 3)
    settle(world, 4000)
    assert host.inv(A).contents()[0] == ("apple", None, 7)
    conserved(world, "apple", 10, "restart 2")
    clean_ignoring_lost(world)
    print("PASS: host restart with a request in flight: reported lost, undone on the guest, never applied twice")


def clean_ignoring_lost(world):
    for game in world.games.values():
        assert game.node.call("mistrimulti_events_debug")["errors"] == 0, game.warnings[:3]


def test_snapshot_on_join_and_open():
    world = make_world(80, guests=2, chests={A: {0: ("apple", 10)}, B: {1: ("bread", 3)}}, jitter=20)
    host = world.games[0].node
    for slot in (1, 2):
        for xy in (A, B):
            inv = world.games[slot].node.inv(xy)
            for s in inv.slots:
                s["remove"](s["count"]) if s["count"] else None
                s["updates"] = 0
    settle(world, 6000)
    converged(world, "snapshot")
    assert world.games[2].node.inv(B).contents() == {1: ("bread", None, 3)}
    world.net.partition(0, 2)
    host.inv(A).slots[0]["remove"](4)
    world.run(2000)
    world.net.partition(0, 2, False)
    settle(world, 14000)
    converged(world, "rejoin")
    g1 = world.games[1].node
    g1.interp.call("mistrimulti_containers_interact", g1.chests[A])
    settle(world, 3000)
    converged(world, "open")
    world.games[1].node.call("mistrimulti_events_reset")
    for xy in (A, B):
        for s in world.games[1].node.inv(xy).slots:
            if s["count"]:
                s["remove"](s["count"])
            s["updates"] = 0
    settle(world, 10000)
    converged(world, "new session")
    clean(world, "snapshot")
    print("PASS: snapshot on join, after a gap, on open and after a guest re-enters the world")


def test_chests_arrive_when_the_guest_answers_late():
    # while the "keep your character?" question is open, a guest's world is loaded but its chests are not looked at yet
    world = make_world(85, guests=1, chests={A: {0: ("apple", 10)}, B: {1: ("bread", 3)}}, jitter=20)
    host, guest = (world.games[i].node for i in range(2))
    world.games[1].feature.waiting = True
    host.inv(A).slots[0]["remove"](4)
    host.chests[B].update(chest_icon=1, use_in_crafting=False)
    settle(world, 6000)
    world.games[1].feature.waiting = False
    settle(world, 6000)
    converged(world, "answered late")
    assert guest.chests[B]["chest_icon"] == 1 and guest.chests[B]["use_in_crafting"] is False
    clean(world, "answered late")
    print("PASS: a guest that takes its time at the character question still gets every chest")


def test_chests_after_a_game_stood_still():
    world = make_world(86, guests=2, chests={A: {0: ("apple", 10)}, B: {1: ("bread", 3)}}, jitter=20)
    settle(world, 5000)
    host = world.games[0].node
    world.games[1].frozen = True
    for second in range(40):
        if second == 20:
            host.inv(A).slots[0]["remove"](4)
        host.call("mistrimulti_event_emit", "something", {"x": "y" * 1200})
        world.run(1000)
    world.games[1].frozen = False
    settle(world, 20000)
    assert world.games[1].node.inv(A).total("apple") == 6, world.games[1].node.inv(A).contents()
    print("PASS: a guest whose game stood still for a while gets the chests again")


def test_drop_just_before_leaving_the_room():
    for wait in (100, 500, 1500, 1900, 2500):
        world = make_world(7, jitter=20)
        settle(world, 4000)
        node = world.games[1].node
        node.drop("apple", 3, 100, 100)
        world.run(wait)
        node.leave_room()
        world.run(20000)
        assert table_units(world, "apple") == 3, (wait, table_units(world, "apple"))
        assert sum(e["items"]["count"]() for e in node.lost) == 0, wait
    print("PASS: what a guest drops on its way out of a room is there for everyone")


def test_item_drop_and_claim():
    world = make_world(90, jitter=30, loss=0.05)
    settle(world, 4000)
    g1, g2, host = (world.games[i].node for i in (1, 2, 0))
    inst = g1.drop("apple", 5, 100, 100, thrown=False)
    world.run(500)
    assert table_units(world, "apple") == 0, "a drop stays private for a moment"
    world.run(2500)
    assert table_units(world, "apple") == 5
    puppets = [len(game.node.instances) for game in world.games.values()]
    assert puppets == [1, 1, 1], puppets
    for node in (g1, g2, host):
        node.chase(next(iter(node.instances.values())))
    settle(world, 4000)
    winners = [world.games[s].node.player.total("apple") for s in (0, 1, 2)]
    assert sorted(winners) == [0, 0, 5], winners
    assert all(len(game.node.instances) == 0 for game in world.games.values())
    assert table_units(world, "apple") == 0
    conserved(world, "apple", 5, "claim")
    clean(world, "claim")
    g2.drop("bread", 2)
    g2.chase(next(iter(g2.instances.values())))
    world.run(300)
    assert g2.player.total("bread") == 2 and table_units(world, "bread") == 0
    print("PASS: world items: published after 2 s, mirrored to every player, claimed by exactly one, private pickups need no traffic")


def test_items_a_scene_drops_stay_with_each_viewer():
    world = make_world(91, jitter=30, loss=0.05)
    settle(world, 4000)
    host, g1 = (world.games[i].node for i in (0, 1))
    for node in (host, g1):
        node.scene = True
        node.interp.builtins["MIST"] = gml.GStruct(is_running=lambda node=node: node.scene)
    world.run(600)
    host.drop("sword", 1, 120, 120)
    g1.drop("sword", 1, 120, 120)
    world.run(600)
    for node in (host, g1):
        node.scene = False
    late = g1.drop("sword", 1, 130, 120)
    world.run(4000)
    assert table_units(world, "sword") == 0, "a scene's item was shared"
    assert len(host.instances) == 1 and len(g1.instances) == 2, (len(host.instances), len(g1.instances))
    assert len(world.games[2].node.instances) == 0, "a player who did not watch got a copy"
    g1.chase(late)
    world.run(300)
    assert g1.player.total("sword") == 1
    g1.drop("potion", 2, 100, 100)
    world.run(3500)
    assert table_units(world, "potion") == 2
    print("PASS: world items: what a cutscene drops stays with each viewer (no copy per viewer in the world), later drops are shared")


def test_claim_races_under_faults():
    for seed in (91, 92, 93, 94, 95):
        world = make_world(seed, jitter=60, loss=0.12, dup=0.12)
        settle(world, 4000)
        rng = random.Random(seed)
        total = 0
        for slot in (0, 1, 2):
            n = rng.randint(1, 9)
            world.games[slot].node.drop("coin", n, 90 + 10 * slot, 100)
            total += n
        world.run(3000)
        for _ in range(20):
            for game in world.games.values():
                for inst in list(game.node.instances.values()):
                    if rng.random() < 0.3:
                        game.node.chase(inst)
            world.run(rng.choice((20, 100, 300)))
        settle(world, 12000)
        conserved(world, "coin", total, f"races {seed}")
        clean(world, f"races {seed}")
    print("PASS: 5 randomised pickup races under 12% loss/duplication: every item reaches exactly one player")


def test_a_guest_away_keeps_one_copy_of_its_drops():
    for seed, pending, claimed in ((95, False, False), (96, True, False), (97, False, True), (98, True, True)):
        world = make_world(seed, jitter=20)
        settle(world, 4000)
        host, g1 = world.games[0].node, world.games[1].node
        g1.drop("apple", 5, 100, 100)
        if pending:
            for _ in range(400):
                world.run(10)
                if g1.rt["dr"]["pending"]:
                    break
            assert g1.rt["dr"]["pending"] == 1
            world.run(100)
        else:
            world.run(3500)
        world.net.partition(0, 1)
        world.run(13000)
        if claimed:
            host.chase(next(iter(host.instances.values())))
            world.run(1000)
            assert host.player.total("apple") == 5
        world.net.partition(0, 1, False)
        settle(world, 15000)
        left = 0 if claimed else 5
        assert table_units(world, "apple") == left, (seed, table_units(world, "apple"))
        counts = [len(game.node.instances) for game in world.games.values()]
        assert counts == [left // 5] * 3, (seed, counts)
        conserved(world, "apple", 5, f"away {seed}")
        if not claimed:
            g1.chase(next(iter(g1.instances.values())))
            settle(world, 4000)
            assert g1.player.total("apple") == 5 and table_units(world, "apple") == 0
            assert [len(game.node.instances) for game in world.games.values()] == [0, 0, 0]
            conserved(world, "apple", 5, f"away claim {seed}")
    print("PASS: a guest cut off and back keeps one copy of its drops (published, unanswered, or claimed meanwhile)")


def test_an_expired_drop_answer_after_leaving_the_room_keeps_one_copy():
    world = make_world(99, guests=1, jitter=20)
    settle(world, 4000)
    host, g1 = world.games[0].node, world.games[1].node
    g1.drop("apple", 3, 100, 100)
    world.run(1500)
    world.net.block(0, 1)
    for _ in range(400):
        world.run(10)
        if g1.rt["dr"]["pending"]:
            break
    assert g1.rt["dr"]["pending"] == 1
    world.run(300)
    assert table_units(world, "apple") == 3
    rid = list(g1.rt["dr"]["rids"].keys())[0]
    g1.leave_room()
    world.run(300)
    g1.interp.call("__mistrimulti_ev_result_in", 0, gml.GStruct(k="item_drop", i=rid, f=1, x=True), True)
    world.net.block(0, 1, False)
    settle(world, 3000)
    g1.enter_room()
    settle(world, 5000)
    assert table_units(world, "apple") + private_units(world, "apple") == 3, (table_units(world, "apple"), private_units(world, "apple"))
    conserved(world, "apple", 3, "expired")
    clean(world, "expired")
    print("PASS: an expired drop answer after the dropper left the room leaves one copy (the game's lost item is forgotten)")


def instance_of(node, name):
    return next(inst for inst in node.instances.values() if inst["items"]["get"](0)["name"] == name)


def expire_claim(node):
    claims = list(node.rt["dr"]["claims"].keys())
    assert len(claims) == 1, claims
    node.interp.call("__mistrimulti_ev_result_in", 0, gml.GStruct(k="item_claim", i=claims[0], f=node.slot, x=True), True)
    return claims[0]


def test_an_expired_claim_answer_still_gives_the_items():
    world = make_world(100, guests=2, jitter=20)
    settle(world, 4000)
    host, g1 = world.games[0].node, world.games[1].node
    host.drop("apple", 5, 100, 100)
    host.drop("bread", 2, 90, 100)
    host.drop("coin", 3, 110, 100)
    world.run(3500)
    assert table_units(world, "apple") == 5 and table_units(world, "bread") == 2 and table_units(world, "coin") == 3
    world.net.block(0, 1)
    g1.chase(instance_of(g1, "apple"))
    world.run(500)
    assert table_units(world, "apple") == 0, "the host did not grant the claim"
    rid = expire_claim(g1)
    world.net.block(0, 1, False)
    settle(world, 4000)
    assert g1.player.total("apple") == 5, ("the granted items never reached the player", g1.player.total("apple"))
    assert len(g1.instances) == 2
    conserved(world, "apple", 5, "expired grant")
    g1.call("mistrimulti_event_request", "item_claim", {"w": rid})
    settle(world, 2000)
    assert g1.player.total("apple") == 5, ("a grant was given twice", g1.player.total("apple"))
    g1.chase(instance_of(g1, "coin"))
    settle(world, 2000)
    assert g1.player.total("coin") == 3
    world.net.block(0, 1)
    host.chase(instance_of(host, "bread"))
    world.run(300)
    assert host.player.total("bread") == 2
    g1.chase(instance_of(g1, "bread"))
    world.run(500)
    expire_claim(g1)
    world.net.block(0, 1, False)
    settle(world, 4000)
    assert g1.player.total("bread") == 0, ("a refused claim gave the items", g1.player.total("bread"))
    conserved(world, "bread", 2, "expired refusal")
    conserved(world, "coin", 3, "expired refusal")
    assert all(len(game.node.instances) == 0 for game in world.games.values())
    clean(world, "expired claim")
    print("PASS: a claim whose answer expired: a grant still reaches the player once, a refusal gives nothing")


def test_a_thrown_shared_item_is_not_taken_by_a_chest():
    world = make_world(99, chests={A: {}}, jitter=20)
    settle(world, 4000)
    host, g1 = world.games[0].node, world.games[1].node
    inst = g1.drop("apple", 5, 100, 100, thrown=True)
    world.run(4000)
    assert table_units(world, "apple") == 5
    if inst["thrown_by_ari"] and inst["kill_timer"] == -1:
        g1.inv(A).slots[0]["add"](make_item("apple"), 5)
        g1.instances.pop(inst["uid"])
    settle(world, 4000)
    conserved(world, "apple", 5, "thrown")
    print("PASS: a shared item that was thrown does not slide into a chest and stay in the table too")


def test_day_change_and_lost_items():
    world = make_world(100, jitter=20)
    settle(world, 4000)
    host, g1 = world.games[0].node, world.games[1].node
    g1.drop("apple", 3, 100, 100)
    host.drop("bread", 2, 110, 100)
    settle(world, 4000)
    assert table_units(world, "apple") == 3 and table_units(world, "bread") == 2
    assert all(len(game.node.instances) == 2 for game in world.games.values())
    host.interp.call("mistrimulti_drops_new_day", gml.GStruct(total_days=2))
    settle(world, 3000)
    assert table_units(world, "apple") == 0 and table_units(world, "bread") == 0
    assert all(len(game.node.instances) == 0 for game in world.games.values())
    kept = {}
    for e in host.lost:
        items = e["items"]
        for i in range(items["count"]()):
            n = items["get"](i)["name"]
            kept[n] = kept.get(n, 0) + 1
    assert kept == {"apple": 3, "bread": 2}, kept
    clean(world, "day")
    print("PASS: day change: shared items move to the host's lost items, every puppet is removed")


def lost_units(world, name):
    total = 0
    for game in world.games.values():
        for e in game.node.lost:
            items = e["items"]
            total += sum(1 for i in range(items["count"]()) if items["get"](i)["name"] == name)
    return total


def test_leaving_and_entering_a_room_keeps_one_copy():
    world = make_world(101, jitter=20, loss=0.05)
    settle(world, 4000)
    host, g1, g2 = (world.games[i].node for i in (0, 1, 2))
    g1.drop("apple", 3, 100, 100)
    host.drop("bread", 2, 120, 100)
    settle(world, 4000)
    assert table_units(world, "apple") == 3 and table_units(world, "bread") == 2
    for rounds in range(3):
        for node in (g1, host, g2):
            node.leave_room()
            world.run(600)
            node.enter_room()
            settle(world, 3000)
            assert table_units(world, "apple") == 3 and table_units(world, "bread") == 2, (
                rounds, node.slot, table_units(world, "apple"), table_units(world, "bread"))
            counts = [len(game.node.instances) for game in world.games.values()]
            assert counts == [2, 2, 2], (rounds, node.slot, counts)
            assert lost_units(world, "apple") == 0 and lost_units(world, "bread") == 0
    conserved(world, "apple", 3, "rooms")
    conserved(world, "bread", 2, "rooms")
    g2.leave_room()
    world.run(500)
    host.chase(next(i for i in host.instances.values() if i["items"]["first"]()["name"] == "apple"))
    settle(world, 3000)
    g2.enter_room()
    settle(world, 4000)
    assert table_units(world, "apple") == 0 and host.player.total("apple") == 3
    assert [len(game.node.instances) for game in world.games.values()] == [1, 1, 1]
    conserved(world, "apple", 3, "away")
    g1.leave_room()
    world.run(300)
    host.interp.call("mistrimulti_drops_new_day", gml.GStruct(total_days=2))
    settle(world, 3000)
    g1.enter_room()
    settle(world, 4000)
    assert table_units(world, "bread") == 0 and len(g1.lost) == 0 and len(g1.instances) == 0, (
        table_units(world, "bread"), len(g1.lost), len(g1.instances))
    assert sum(e["items"]["count"]() for e in host.lost) == 2
    clean(world, "rooms")
    print("PASS: leaving and entering a room (the game stores and restores loose items): one copy of every shared item")


def unsettled(game):
    """What still runs in the second after a room change: messages and the frame part, not the drops tick."""
    node, tick = game.node, game.feature.tick

    def frame_only(now):
        node.interp.call("mistrimulti_drops_frame")
        node.game_step()
    game.feature.tick = frame_only
    return lambda: setattr(game.feature, "tick", tick)


def units_of(node, name):
    return sum(1 for inst in node.instances.values() for i in range(inst["items"]["count"]())
               if inst["items"]["get"](i)["name"] == name)


def test_a_quick_step_through_a_door_keeps_one_copy():
    for who in (0, 1, 2):
        world = make_world(301, jitter=20)
        settle(world, 4000)
        world.games[1].node.drop("apple", 3, 100, 100)
        settle(world, 5000)
        node = world.games[who].node
        for _ in range(3):
            settled = unsettled(world.games[who])
            node.leave_room()
            world.run(600)
            node.enter_room()
            world.run(1000)
            settled()
        settle(world, 6000)
        assert table_units(world, "apple") == 3, (who, table_units(world, "apple"))
        assert [units_of(game.node, "apple") for game in world.games.values()] == [3, 3, 3], who
        for inst in list(node.instances.values()):
            node.chase(inst)
        settle(world, 4000)
        assert node.player.total("apple") == 3 and table_units(world, "apple") == 0
        assert all(not game.node.instances for game in world.games.values())
        clean(world, "door")
    print("PASS: in and out of a door within a second: one copy of every shared item")


def test_two_players_hopping_through_doors_lose_nothing():
    for seed in (310, 314, 316, 317):
        world = make_world(seed, jitter=60, loss=0.12, dup=0.12)
        settle(world, 4000)
        rng = random.Random(seed)
        hoppers = rng.sample((0, 1, 2), 2)
        total = {"apple": 0, "bread": 0, "coin": 0}
        inside, settled, due = {}, {}, {s: 0 for s in hoppers}
        for step in range(150):
            for slot in hoppers:
                if step < due[slot]:
                    continue
                game = world.games[slot]
                if inside.get(slot, True):
                    if rng.random() < 0.5:
                        name = rng.choice(sorted(total))
                        n = rng.randint(1, 5)
                        game.node.drop(name, n, 90, 90)
                        total[name] += n
                        due[slot] = step + rng.choice((1, 8, 20, 22, 30))
                        inside[slot] = True
                        if slot in settled:
                            settled.pop(slot)()
                        if rng.random() < 0.3:
                            game.node.chase(rng.choice(list(game.node.instances.values())))
                        continue
                    if slot not in settled:
                        settled[slot] = unsettled(game)
                    game.node.leave_room()
                    inside[slot] = False
                else:
                    game.node.enter_room()
                    inside[slot] = True
                due[slot] = step + rng.randint(1, 9)
            world.run(100)
        for slot in hoppers:
            if not inside.get(slot, True):
                world.games[slot].node.enter_room()
            if slot in settled:
                settled[slot]()
        settle(world, 20000)
        for name, n in total.items():
            conserved(world, name, n, f"hopping {seed}")
            assert private_units(world, name) == 0 and lost_units(world, name) == 0
            assert [units_of(game.node, name) for game in world.games.values()] == [table_units(world, name)] * 3, (seed, name)
        clean(world, f"hopping {seed}")
    print("PASS: 4 random runs, two players in and out of doors, throwing and picking up, 12% loss: nothing doubled or lost")


def test_a_drop_in_a_visit_the_host_never_saw():
    # cut off, a guest walks onto the farm, throws something down and goes back in: the host refuses it
    world = make_world(306, guests=1, jitter=20)
    g1 = world.games[1].node
    world.games[1].feature.room = "town:undefined"
    g1.leave_room()
    settle(world, 14000)
    before = g1.player.total("apple")
    world.net.partition(0, 1)
    world.run(500)
    world.games[1].feature.room = ROOM
    g1.enter_room()
    world.run(500)
    g1.drop("apple", 3, 100, 100)
    world.run(1000)
    world.games[1].feature.room = "town:undefined"
    g1.leave_room()
    world.run(1000)
    world.net.partition(0, 1, False)
    settle(world, 15000)
    assert lost_units(world, "apple") == 0, "it waits in the guest's own pile, which is gone when the guest quits"
    assert table_units(world, "apple") + g1.player.total("apple") - before == 3
    print("PASS: a drop on a visit the host never saw is back in the bag")


def test_a_refused_drop_comes_back_after_leaving_the_room():
    for back_first in (False, True):
        world = make_world(305, guests=1, jitter=20)
        settle(world, 4000)
        host, g1 = world.games[0].node, world.games[1].node
        g1.drop("apple", 3, 100, 100)
        world.run(1500)
        world.net.block(1, 0)
        for _ in range(400):
            world.run(10)
            if g1.rt["dr"]["pending"]:
                break
        assert g1.rt["dr"]["pending"] == 1
        settled = unsettled(world.games[1])
        world.games[1].feature.room = "town:undefined"
        g1.leave_room()
        world.run(600)
        if back_first:
            g1.enter_room()
            world.run(300)
        world.net.block(1, 0, False)
        world.run(2000)
        assert table_units(world, "apple") == 3
        if not back_first:
            assert lost_units(world, "apple") == 0
            g1.enter_room()
        world.games[1].feature.room = ROOM
        settled()
        settle(world, 6000)
        assert table_units(world, "apple") == 3 and [units_of(n, "apple") for n in (host, g1)] == [3, 3], back_first
        clean(world, "refused drop")
    print("PASS: items thrown just before leaving, refused by the host, lie there again")


def test_items_on_the_ground_after_a_scene_in_the_same_room():
    for who in (0, 1):
        world = make_world(311, guests=1, jitter=20)
        settle(world, 4000)
        node = world.games[who].node
        world.games[1].node.drop("apple", 3, 100, 100)
        settle(world, 5000)
        node.drop("bread", 2, 110, 100)
        world.run(500)
        running = [True]
        node.interp.builtins["MIST"] = gml.GStruct(is_running=lambda: running[0])
        node.leave_room()
        node.grid["dyn_index"] = None
        node.drop("sword", 1, 120, 100)
        world.run(5000)
        assert units_of(node, "apple") == 0, "shared items must not lie in the scene"
        running[0] = False
        node.enter_room()
        settle(world, 6000)
        assert [units_of(game.node, "apple") for game in world.games.values()] == [3, 3], who
        assert [units_of(game.node, "bread") for game in world.games.values()] == [2, 2], who
        assert table_units(world, "apple") == 3 and table_units(world, "bread") == 2
        assert units_of(node, "sword") == 1 and table_units(world, "sword") == 0
        clean(world, "scene")
    print("PASS: after a scene in the same room the items on the ground are there again, thrown ones are shared")


def test_a_drop_before_the_first_item_list_is_not_doubled():
    world = make_world(303, guests=1, jitter=20)
    driver = world.games[0].feature
    tick, driver.tick = driver.tick, lambda now: None
    world.run(1500)
    world.games[1].node.drop("apple", 3, 100, 100)
    world.run(4000)
    assert table_units(world, "apple") == 3
    driver.tick = tick
    settle(world, 8000)
    assert table_units(world, "apple") == 3
    assert [units_of(game.node, "apple") for game in world.games.values()] == [3, 3]
    clean(world, "late list")
    print("PASS: a guest's drop that is shared before the host's first item list arrives stays one")


def test_items_over_the_limit_are_shared_when_there_is_room():
    for who in (0, 1):
        world = make_world(306, guests=1, jitter=20)
        settle(world, 4000)
        nodes = [game.node for game in world.games.values()]
        node, other = nodes[who], nodes[1 - who]
        for n in nodes:
            for i in range(249):
                n.interp.call("__mistrimulti_dr_put", n.rt["dr"], gml.from_json(
                    dict(id=5000 + i, loc=99, x=0, y=0, g=[[item_json("coin"), 1]], by=0, f="")))
        asked = []
        request = node.interp.functions["mistrimulti_event_request"]

        def counted(kind, data, *rest):
            asked.append(kind)
            return request(kind, data, *rest)
        node.interp.functions["mistrimulti_event_request"] = counted
        for i in range(12):
            node.drop("bread", 1, 100 + i, 100)
        settle(world, 15000)
        assert (units_of(node, "bread"), units_of(other, "bread"), table_units(world, "bread")) == (12, 7, 7), who
        assert asked.count("item_drop") == 12, ("the host is asked again and again", asked.count("item_drop"))
        for inst in list(other.instances.values())[:5]:
            other.chase(inst)
        settle(world, 15000)
        assert other.player.total("bread") == 5
        assert [units_of(n, "bread") for n in nodes] == [7, 7] and table_units(world, "bread") == 7
        clean(world, "full table")
    print("PASS: items thrown while the shared table is full are shared once there is room")


def remove_chest(node):
    chest = node.chests.pop(A)
    node.chest_list.remove(chest)
    return chest


def test_a_chest_broken_while_a_guest_uses_it():
    for kind in ("take", "put"):
        for replaced in (False, True):
            world = make_world(302, guests=1, chests={A: {0: ("apple", 10)}}, latency=60)
            settle(world, 4000)
            host, g1 = world.games[0].node, world.games[1].node
            g1.player.add(make_item("bread"), 5)
            host.drop("apple", remove_chest(host)["inv"].total("apple"), 100, 100)
            world.run(20)
            if kind == "take":
                ui_take(world.games[1], A, 0, 6)
            else:
                ui_put(world.games[1], A, 1, "bread", 5)
            world.run(100)
            assert g1.rt["ct"]["txs"], "test bug: the answer came first"
            for slot in remove_chest(g1)["inv"].slots:
                slot["remove"](slot["count"])
            if replaced:
                g1.add_chest(A, {})
                host.add_chest(A, {})
            settle(world, 6000)
            conserved(world, "apple", 10, f"broken {kind} {replaced}")
            conserved(world, "bread", 5, f"broken {kind} {replaced}")
            assert g1.player.total("apple") == 0 and (replaced or g1.player.total("bread") == 5), (kind, replaced)
            assert not g1.rt["ct"]["owed"] and not g1.rt["ct"]["txs"]
            clean(world, "broken chest")
    print("PASS: a chest the host breaks while a guest's move is on the way: the move is undone, nothing doubled or lost")


def test_a_chest_replaced_in_one_tick_is_noticed():
    world = make_world(304, guests=1, chests={A: {}}, jitter=20)
    settle(world, 4000)
    host, g1 = world.games[0].node, world.games[1].node
    ct = host.rt["ct"]
    ct["indexed"] = host.ticks
    for node in (host, g1):
        remove_chest(node)
        node.add_chest(A, {})
    g1.player.add(make_item("bread"), 5)
    host.call("mistrimulti_containers_tick")
    g1.call("mistrimulti_containers_tick")
    ui_put(world.games[1], A, 0, "bread", 5)
    settle(world, 1000)
    assert host.inv(A).total("bread") == 5, "the items went into the chest that is gone"
    clean(world, "replaced chest")
    print("PASS: a chest taken away and put back in one tick is the new one at once")


def test_items_inside_a_building_are_shared():
    world = make_world(102, jitter=20, loss=0.05)
    host, g1, g2 = (world.games[i].node for i in (0, 1, 2))
    barns = {}
    for node in (host, g1, g2):
        dyn = 5 if node.slot == 1 else 0
        inside = node.add_building(64, 52, dyn)
        kept = []
        inside["lost_items"] = gml.GStruct(push=lambda e, kept=kept: kept.append(e), count=lambda kept=kept: len(kept),
                                           get=lambda i, kept=kept: kept[int(i)], remove=lambda i, kept=kept: kept.pop(int(i)))
        barns[node.slot] = dyn
    settle(world, 4000)

    def walk_in(slot):
        world.games[slot].node.grid["dyn_index"] = barns[slot]
        world.games[slot].feature.room = IN_ROOM
    walk_in(0)
    walk_in(1)
    settle(world, 2000)
    g1.drop("apple", 3, 100, 100)
    settle(world, 4000)
    table = host.rt["dr"]["table"]
    assert [e["loc"] for e in table.values()] == ["b64_52"], [e["loc"] for e in table.values()]
    assert table_units(world, "apple") == 3
    assert len(host.instances) == 1 and len(g2.instances) == 0, (len(host.instances), len(g2.instances))
    host.chase(next(iter(host.instances.values())))
    settle(world, 3000)
    assert host.player.total("apple") == 3 and table_units(world, "apple") == 0
    assert [len(game.node.instances) for game in world.games.values()] == [0, 0, 0]
    conserved(world, "apple", 3, "barn")
    host.drop("bread", 2, 120, 100)
    settle(world, 4000)
    assert len(g1.instances) == 1 and len(g2.instances) == 0
    walk_in(2)
    settle(world, 3000)
    assert len(g2.instances) == 1
    g2.chase(next(iter(g2.instances.values())))
    settle(world, 3000)
    assert g2.player.total("bread") == 2 and table_units(world, "bread") == 0
    conserved(world, "bread", 2, "barn")
    clean(world, "barn")
    print("PASS: items on the ground inside a barn are shared with the players in it, under the building's name")


def test_the_hosts_lost_items_are_not_made_again_by_a_guest():
    world = make_world(103, jitter=20, loss=0.05)
    host, g1, g2 = (world.games[i].node for i in (0, 1, 2))
    settle(world, 4000)
    left = lambda: gml.GStruct(x=150, y=90, items=host.interp.builtins["ListFromArray"]([make_item("bread") for _ in range(4)]))
    for node in (host, g1, g2):
        node.leave_room()
        node.lost.append(left())
    world.run(300)
    grids = [game.node.interp.builtins["GRIDS"] for game in world.games.values()]
    for game in world.games.values():
        game.node.interp.builtins["GRIDS"] = None
        game.node.interp.call("mistrimulti_drops_game_loaded", gml.GStruct(save_path="C:/saves/world"))
    world.run(300)
    assert len(g1.lost) == 1
    for game, g in zip(world.games.values(), grids):
        game.node.interp.builtins["GRIDS"] = g
    world.run(300)
    assert len(g1.lost) == 0 and len(g2.lost) == 0
    assert len(host.lost) == 1
    for node in (g1, g2, host):
        node.enter_room()
    settle(world, 5000)
    assert table_units(world, "bread") == 4, table_units(world, "bread")
    assert [len(game.node.instances) for game in world.games.values()] == [1, 1, 1]
    g2.chase(next(iter(g2.instances.values())))
    settle(world, 3000)
    assert g2.player.total("bread") == 4 and table_units(world, "bread") == 0
    conserved(world, "bread", 4, "download")
    clean(world, "download")
    print("PASS: the host's lost items in a guest's downloaded world are made once, by the host")


def test_a_guest_sees_what_lies_in_a_place_the_host_is_not_in():
    world = make_world(143, jitter=20, loss=0.05)
    host, g1, g2 = (world.games[i].node for i in (0, 1, 2))
    settle(world, 4000)
    host.leave_room()
    host.lost.clear()
    make = lambda name, n: gml.GStruct(x=90, y=85, items=host.interp.builtins["ListFromArray"]([make_item(name) for _ in range(n)]))
    host.lost += [make("bread", 3), make("apple", 120)]
    settle(world, 5000)
    assert table_units(world, "bread") == 3 and table_units(world, "apple") == 120, "a guest sees nothing until the host comes"
    assert not host.lost and len(g1.instances) == 3 and len(g2.instances) == 3
    host.enter_room()
    settle(world, 4000)
    assert table_units(world, "bread") == 3 and table_units(world, "apple") == 120 and len(host.instances) == 3
    for inst in list(g1.instances.values()):
        g1.chase(inst)
    settle(world, 4000)
    assert g1.player.total("bread") == 3 and g1.player.total("apple") == 120 and not g2.instances and not host.instances
    clean(world, "a place without the host")
    print("PASS: a guest sees and picks up what lies in a place the host has not been to")


def test_a_save_in_the_middle_of_the_day_keeps_the_shared_items():
    world = make_world(144, jitter=20)
    host, g1 = world.games[0].node, world.games[1].node
    settle(world, 4000)
    g1.drop("bread", 2)
    settle(world, 5000)
    assert table_units(world, "bread") == 2
    host.interp.call("mistrimulti_drops_before_save")
    saved = sum(e["items"]["count"]() for e in host.lost) + sum(i["items"]["count"]() for i in host.instances.values())
    assert saved == 2, f"the save holds {saved} of the 2 items on the ground"
    settle(world, 4000)
    assert not host.lost and table_units(world, "bread") == 2 and len(host.instances) == 1
    clean(world, "a save in the middle of the day")
    print("PASS: items on the ground are in a save made in the middle of the day, once")


def test_gift():
    world = make_world(110, jitter=20, loss=0.05)
    settle(world, 4000)
    host, g1, g2 = (world.games[i].node for i in (0, 1, 2))
    g1.player.slots[0]["add"](make_item("potion"), 4)
    store_record(world, 1, {"potion": 4})
    world.games[2].feature.x, world.games[2].feature.y = 100, 80
    world.run(1500)
    assert g1.interp.call("mistrimulti_drops_give", 2) is True
    assert g1.player.total("potion") == 0
    settle(world, 4000)
    assert table_units(world, "potion") == 4
    assert record_totals(world).get("potion", 0) == 0, record_totals(world)
    g2.chase(next(iter(g2.instances.values())))
    g1.chase(next(iter(g1.instances.values())))
    settle(world, 4000)
    assert g2.player.total("potion") == 4 and g1.player.total("potion") == 0
    conserved(world, "potion", 4, "gift")
    g1.player.slots[0]["add"](make_item("potion"), 2)
    world.games[2].feature.room = "town:undefined"
    world.run(1500)
    assert g1.interp.call("mistrimulti_drops_give", 2) is False and g1.player.total("potion") == 2
    clean(world, "gift")
    print("PASS: gift: leaves the giver, waits as an item only the recipient can claim; refused gifts stay put")


def test_gift_needs_the_bound_install():
    world = make_world(111, guests=3, jitter=20)
    settle(world, 4000)
    host, g1, g2, g3 = (world.games[i].node for i in (0, 1, 2, 3))
    host.rt["trust_bound"] = lambda slot, uid: uid == f"uid-{int(slot)}"
    g1.player.slots[0]["add"](make_item("potion"), 4)
    store_record(world, 1, {"potion": 4})
    world.games[2].feature.x, world.games[2].feature.y = 100, 80
    world.run(1500)
    assert g1.interp.call("mistrimulti_drops_give", 2) is True
    settle(world, 4000)
    assert table_units(world, "potion") == 4
    g3.rt["uid"] = "uid-2"
    world.run(1500)
    wid = int(list(host.rt["dr"]["ids"])[0])
    g3.call("mistrimulti_event_request", "item_claim", {"id": wid})
    settle(world, 4000)
    assert g3.player.total("potion") == 0, "an impostor took another player's gift"
    assert table_units(world, "potion") == 4
    g2.chase(next(iter(g2.instances.values())))
    settle(world, 4000)
    assert g2.player.total("potion") == 4
    conserved(world, "potion", 4, "impostor")
    print("PASS: a guest that claims another player's uid cannot take a gift meant for that player")


def test_moves_while_a_record_waits_for_a_full_disk():
    for kind in ("put", "take"):
        world = make_world(9, guests=1, chests={A: {0: ("apple", 20)}}, jitter=20)
        g, host, checkpoint = world.games[1], world.games[0].node, checkpointing(world, 1)
        settle(world, 3000)
        g.node.player.slots[0]["add"](make_item("bread"), 10)
        checkpoint()
        settle(world, 1500)
        assert record_totals(world) == {"bread": 10}
        store = host.interp.builtins["mistrimulti_player_store"]
        host.interp.builtins["mistrimulti_player_store"] = lambda *a: False
        g.node.player.slots[1]["add"](make_item("coin"), 1)
        checkpoint()
        settle(world, 1000)
        assert host.rt["player_sessions"][1].get("unsaved") is not None
        host.interp.builtins["mistrimulti_player_store"] = store
        if kind == "put":
            ui_put(g, A, 1, "bread", 5)
        else:
            ui_take(g, A, 0, 5)
        world.run(400)
        world.net.partition(0, 1)       # the guest's game dies right after the move
        for _ in range(12):
            host.interp.call("mistrimulti_player_unsaved_tick")
            world.run(500)
        want = {"bread": 5, "coin": 1} if kind == "put" else {"bread": 10, "coin": 1, "apple": 5}
        assert record_totals(world) == want, (kind, record_totals(world))
        assert host_chest_total(world, "apple") == (20 if kind == "put" else 15)
        clean(world, "a full disk")
    print("PASS: chest moves made while a record waits for a full disk are in that record too")


def test_record_edits_need_the_bound_install():
    world = make_world(112, chests={A: {0: ("apple", 2)}}, jitter=20)
    host = world.games[0].node
    store_record(world, 2, {"bread": 3})
    settle(world, 4000)
    host.rt["trust_bound"] = lambda slot, uid: int(slot) != 2
    world.games[2].node.player.slots[1]["add"](make_item("bread"), 3)
    ui_put(world.games[2], A, 1, "bread", 3)
    settle(world, 3000)
    assert host_chest_total(world, "bread") == 3
    assert record_totals(world) == {"bread": 3}, ("another install emptied a player's stored record", record_totals(world))
    print("PASS: a slot whose install is not bound to the player its snapshot names does not edit that player's stored record")


def test_gift_is_not_claimed_under_another_identity():
    world = make_world(111, guests=3, node=TrustedContainerNode, jitter=20, loss=0.05)
    host, g1, g2, g3 = (world.games[i].node for i in range(4))
    host.rt["bridge"] = "bridge"
    host.interp.call("mistrimulti_trust_initialize")
    for slot in (1, 2, 3):
        fp = "abc"[slot - 1] * 32
        host.files["bridge/auth_%d.json" % slot] = json.dumps({"fp": fp, "gen": 1, "state": 1, "reject": 0})
        host.rt["trust"]["bound"]["uid-%d" % slot] = gml.GStruct(fp=fp, name="")
    g3.rt["uid"] = g2.rt["uid"]
    settle(world, 4000)
    g1.player.slots[0]["add"](make_item("potion"), 4)
    store_record(world, 1, {"potion": 4})
    world.games[2].feature.x, world.games[2].feature.y = 100, 80
    world.run(1500)
    assert g1.interp.call("mistrimulti_drops_give", 2) is True
    settle(world, 4000)
    assert table_units(world, "potion") == 4
    g3.chase(next(iter(g3.instances.values())))
    settle(world, 4000)
    assert g3.player.total("potion") == 0 and table_units(world, "potion") == 4, (
        "a gift was claimed under another player's identity", g3.player.total("potion"), table_units(world, "potion"))
    g2.chase(next(iter(g2.instances.values())))
    settle(world, 4000)
    assert g2.player.total("potion") == 4 and table_units(world, "potion") == 0
    conserved(world, "potion", 4, "gift identity")
    clean(world, "gift identity")
    print("PASS: a gift is claimed only by its recipient's verified install, not by a guest naming the recipient's identity")


def test_shipping_bins_are_shared():
    world = make_world(130, jitter=20)
    C = (30, 10)
    for game in world.games.values():
        game.node.add_chest(C, {0: ("apple", 5)}, bin=True)
    for game in world.games.values():
        if game.slot:
            for s in game.node.inv(C).slots:
                s["remove"](s["count"]) if s["count"] else None
                s["updates"] = 0
    settle(world, 4000)
    host, g1, g2 = (world.games[i].node for i in range(3))
    assert g1.inv(C).contents() == {0: ("apple", None, 5)} and g2.inv(C).contents() == {0: ("apple", None, 5)}
    g1.player.slots[0]["add"](make_item("bread"), 3)
    ui_put(world.games[1], C, 1, "bread", 3)
    host.inv(C).slots[2]["add"](make_item("potion"), 1)
    settle(world, 4000)
    want = {0: ("apple", None, 5), 1: ("bread", None, 3), 2: ("potion", None, 1)}
    assert host.inv(C).contents() == want and g1.inv(C).contents() == want and g2.inv(C).contents() == want
    ui_take(world.games[2], C, 1, 2)
    settle(world, 4000)
    assert host.inv(C).contents()[1] == ("bread", None, 1) and g1.inv(C).contents()[1] == ("bread", None, 1)
    assert g2.player.total("bread") == 2
    converged(world, "bins")
    clean(world, "bins")
    print("PASS: shipping bins are host-owned and synced like chests: any player puts in and takes back")


def test_terrarium_contents_are_shared():
    world = make_world(131, jitter=20)
    M = (40, 10)
    for game in world.games.values():
        game.node.add_chest(M, {}, machine=True)
    host, g1, g2 = (world.games[i].node for i in range(3))
    g1.player.slots[0]["add"](make_item("apple"), 4)
    settle(world, 3000)
    for i in range(4):
        ui_put(world.games[1], M, i, "apple", 1)
    settle(world, 4000)
    assert host.inv(M).total("apple") == 4, ("the host's terrarium did not receive the guest's bugs", host.inv(M).contents())
    assert g2.inv(M).total("apple") == 4, g2.inv(M).contents()
    conserved(world, "apple", 4, "machine")
    ui_take(world.games[0], M, 2, 1)
    settle(world, 3000)
    converged(world, "machine")
    assert g1.inv(M).total("apple") == 3
    conserved(world, "apple", 4, "machine after take")
    for name in ("sword", "bread"):
        assert g2.player.add(make_item(name), 1) == 0
        ui_put(world.games[2], M, 2, name, 1)
        settle(world, 3000)
        assert host.inv(M).slots[2]["count"] == 0 and g2.player.total(name) == 1, (name, host.inv(M).contents())
    converged(world, "machine refusals")
    clean(world, "machine")
    print("PASS: apiaries and terrariums are host-owned like chests: what a guest puts in is in the host's machine")


def test_crafting_takes_from_a_chest_elsewhere():
    world = make_world(141, chests={A: {0: ("apple", 10)}}, loss=0.05, jitter=30)
    host, g1, g2 = (world.games[i].node for i in range(3))
    settle(world, 4000)
    world.games[1].feature.room = "town:undefined"
    ui_take(world.games[1], A, 0, 2)
    settle(world, 5000)
    assert host.inv(A).contents() == {0: ("apple", None, 10)} and g1.player.total("apple") == 0
    converged(world, "take from afar")
    clean(world, "take from afar")
    craft(world.games[1], [(A, 0, 4)], ("bread", 1))
    settle(world, 5000)
    assert g1.player.total("bread") == 1
    assert host.inv(A).contents() == {0: ("apple", None, 6)}, f"the ingredients came back into the chest: {host.inv(A).contents()}"
    converged(world, "crafting from afar")
    conserved(world, "apple", 6, "crafting from afar")
    clean(world, "crafting from afar")
    print("PASS: crafting on a guest takes its ingredients from a chest in another place once; a menu take from afar is refused")


class CraftingMenu:

    def __init__(self, game, needs):
        self.game = game
        self.shown = []
        self.made = [("bread", 1)]
        self.history = ["old", "bread"]
        self.stats = gml.GArray(["old", "bread"])
        parts = [gml.GStruct(type=0, item_id=NAMES.index(n), count=c) for n, c in needs] + [gml.GStruct(type=2, count=0)]
        recipe = gml.GStruct(components=gml.GStruct(count=lambda: len(parts), get=lambda i: parts[int(i)]))
        self.item = gml.GStruct(item_id=NAMES.index("bread"), prototype=gml.GStruct(recipe=recipe))
        self.struct = gml.GStruct(name="crafting", item=self.item, context=0, canvas=gml.GStruct(is_unlocked=lambda: True),
                                  item_lists=gml.GStruct(clear=self.made.clear),
                                  recipe_history=gml.GStruct(pop=lambda: self.history.pop()),
                                  sub_data=gml.GStruct(get=lambda key: "items_cooked"),
                                  set_to_item=lambda item: self.shown.append(self.has(parts[0])))
        node = game.node
        node.menus[2] = self.struct
        node.interp.builtins.update({
            "RecipeComponentType": gml.GStruct(Item=0, Tag=1, Duration=2, SkillReq=3, Gold=4, Essence=5),
            "maximum_fulfillment_for_component": self.has,
            "can_fulfill_component": lambda part, item, quantity, context: self.has(part) >= part["count"] * quantity,
            "GAME_STATS": gml.GStruct(items_cooked=self.stats), "TALLIES": gml.GStruct(items_cooked=2)})
        self.tallies = node.interp.builtins["TALLIES"]

    def has(self, part):
        node = self.game.node
        name = NAMES[int(part["item_id"])]
        return node.player.total(name) + sum(node.inv(xy).total(name) for xy in (A,))

    def finish(self):
        return self.game.node.interp.call("mistrimulti_craft_pay_guard", gml.GStruct(item_id=self.item["item_id"], quantity=1))


def test_ingredients_taken_by_another_player_cancel_the_craft():
    world = make_world(142, chests={A: {0: ("apple", 2)}})
    settle(world, 4000)
    host = world.games[0].node
    menu = CraftingMenu(world.games[1], [("apple", 2)])
    settle(world, 1000)
    assert menu.finish() is not False and menu.made and not menu.shown, "a craft with all its ingredients was stopped"
    host.inv(A).slots[0]["remove"](1)
    settle(world, 3000)
    assert menu.shown == [1], f"the open crafting menu still shows the old count: {menu.shown}"
    assert menu.finish() is False, "the game pays with ingredients that are gone and crashes"
    assert menu.made == [] and menu.history == ["old"] and list(menu.stats) == ["old"] and menu.tallies["items_cooked"] == 1
    assert world.games[1].node.notes == ["Someone else just used the ingredients."]
    print("PASS: ingredients another player takes update the crafting menu, and a craft without them is cancelled")


M = (40, 4)


def test_machine_contents_are_shared():
    world = make_world(140, loss=0.05, jitter=30)
    for game in world.games.values():
        game.node.add_machine(M)
    host, g1, g2 = (world.games[i].node for i in range(3))
    g1.player.slots[0]["add"](make_item("bee"), 4)
    settle(world, 4000)
    for i in range(4):
        ui_put(world.games[1], M, i, "bee", 1)
    settle(world, 5000)
    assert host.inv(M).total("bee") == 4, f"the bees guest 1 put in its apiary never reached the host's: {host.inv(M).contents()}"
    converged(world, "machine")
    conserved(world, "bee", 4, "machine")
    host.inv(M).slots[2]["remove"](1)
    host.player.slots[0]["add"](make_item("bee"), 1)
    settle(world, 4000)
    assert g2.inv(M).total("bee") == 3 and g1.inv(M).total("bee") == 3
    converged(world, "machine, host edit")
    conserved(world, "bee", 4, "machine, host edit")
    clean(world, "machine")
    print("PASS: a machine's contents are the host's: a guest's bees reach the host's apiary, every player sees them")


def test_machine_forgets_its_request_when_not_full():
    world = make_world(142, loss=0.05, jitter=30)
    for game in world.games.values():
        game.node.add_machine(M, {0: "bee", 1: "bee", 2: "bee", 3: "bee"})
        game.node.chests[M]["production_request"] = 7
        game.node.chests[M]["production_tier"] = 1
    host = world.games[0].node
    settle(world, 4000)
    assert host.chests[M]["production_request"] == 7, "test bug: the request is gone before anybody touched the machine"
    ui_take(world.games[1], M, 3, 1)
    settle(world, 5000)
    assert host.inv(M).total("bee") == 3, f"the guest's take never reached the host: {host.inv(M).contents()}"
    node = host.chests[M]
    assert node["production_request"] is None and node["production_tier"] is None, \
        f"the host's machine still asks for an item with 3 bees in it: {node['production_request']}, tier {node['production_tier']}"
    converged(world, "machine request")
    conserved(world, "bee", 4, "machine request")
    clean(world, "machine request")
    print("PASS: a machine a guest leaves not full forgets what it asked for on the host, as the game does when its menu closes")


def test_loot_seed():
    world = make_world(120, jitter=20)
    settle(world, 4000)
    host, g1 = world.games[0].node, world.games[1].node
    seeds = {n.rt["dr"]["seed"] for n in (host, g1, world.games[2].node)}
    assert len(seeds) == 1 and seeds != {0}, seeds
    for node in (host, g1):
        node.interp.call("mistrimulti_drops_treasure", gml.GStruct(x=64, y=96))
        node.interp.call("mistrimulti_drops_rock", gml.GStruct(result="rock", destroyed=True, burn=False, effect_override=None,
                                                               node=gml.GStruct(top_left_x=4, top_left_y=6)))
        node.interp.call("mistrimulti_drops_rock", gml.GStruct(result="rock", destroyed=False, burn=False, effect_override=None,
                                                               node=gml.GStruct(top_left_x=4, top_left_y=6)))
    assert host.seeds[0] == g1.seeds[0] and host.seeds[1] == g1.seeds[1] and host.seeds[0] != host.seeds[1] and len(host.seeds) == 2
    world.run(500)
    assert host.seeds.count(("random",)) == 1
    before = host.rt["dr"]["seed"]
    host.interp.call("mistrimulti_drops_new_day", gml.GStruct(total_days=2))
    settle(world, 3000)
    assert host.rt["dr"]["seed"] != before and g1.rt["dr"]["seed"] == host.rt["dr"]["seed"]
    print("PASS: loot seed: every game seeds a roll from the host's seed and the source, restores randomness, new seed each day")


def test_loot_seed_names_the_floor():
    world = make_world(121, jitter=20)
    settle(world, 4000)
    host = world.games[0].node
    seeds = {}
    for key in ("Dungeon:main:r7f3", "Dungeon:main:r7f4"):
        host.interp.builtins["mistrimulti_room_key"] = lambda key=key: key
        host.seeds.clear()
        host.interp.call("mistrimulti_drops_treasure", gml.GStruct(x=64, y=96))
        host.interp.call("mistrimulti_drops_rock", gml.GStruct(result="rock", destroyed=True, burn=False, effect_override=None,
                                                               node=gml.GStruct(top_left_x=4, top_left_y=6)))
        seeds[key] = [s for s in host.seeds if s[0] == "seed"]
    host.interp.builtins["mistrimulti_room_key"] = lambda: ROOM
    a, b = seeds.values()
    assert len(a) == 2 and len(b) == 2, seeds
    assert a[0] != b[0], "the same chest cell on another floor rolls the same loot"
    assert a[1] != b[1], "the same rock cell on another floor rolls the same drops"
    print("PASS: loot seed: the same cell on another mine floor rolls other loot")


class ScrollNode(ContainerNode):
    def builtins(self):
        out = super().builtins()
        created = gml.GArray([False] * len(NAMES))
        self.ari_struct["recipes_created"] = created
        out["ItemId"] = gml.GStruct(RecipeScroll=0, CraftingScroll=901, LEN=len(NAMES))
        give, create = self.ari_struct["give_item"], out["instance_create_layer"]

        def note(item):
            if item["item_id"] == 0:
                created[item["inner_item"]] = True

        def give_item(item, count=1, *flags):
            note(item)
            give(item, count, *flags)

        def create_item(x, y, layer, obj):
            inst = create(x, y, layer, obj)
            setup = inst["setup"]

            def set_up(items):
                note(items["first"]())
                setup(items)
            inst["setup"] = set_up
            return inst
        self.ari_struct["give_item"] = give_item
        out["instance_create_layer"] = create_item
        return out


def test_a_recipe_scroll_on_the_ground_is_not_owned():
    global item_json, make_item
    kept = item_json, make_item, NAMES[0], dict(CAP), dict(TAGS)
    CAP["recipe_scroll"], TAGS["recipe_scroll"], NAMES[0] = 1, (), "recipe_scroll"

    def scroll_json(name, infusion=None):
        out = kept[0](name, infusion)
        if name == "recipe_scroll":
            out["inner_item"] = NAMES[3]
        return out

    def scroll_item(name, infusion=None):
        item = kept[1](name, infusion)
        item["inner_item"] = 3 if name == "recipe_scroll" else None
        return item
    item_json, make_item = scroll_json, scroll_item
    try:
        world = make_world(5, guests=2, node=ScrollNode, jitter=20)
        settle(world, 4000)
        g1 = world.games[1].node
        g1.drop("recipe_scroll", 1, 100, 80)
        settle(world, 4000)
        assert all(len(g.node.instances) == 1 for g in world.games.values())
        g1.chase(next(iter(g1.instances.values())))
        settle(world, 4000)
        owned = {s: bool(g.node.ari_struct["recipes_created"][3]) for s, g in world.games.items()}
        assert owned == {0: False, 1: True, 2: False}, owned
    finally:
        item_json, make_item, NAMES[0] = kept[:3]
        CAP.clear(), CAP.update(kept[3]), TAGS.clear(), TAGS.update(kept[4])
    print("PASS: a recipe scroll on the ground counts as owned only for the player who takes it")


def main():
    if len(sys.argv) > 1:
        for name in sys.argv[1:]:
            globals()[name]()
        return
    test_a_recipe_scroll_on_the_ground_is_not_owned()
    test_basic()
    test_chest_inside_a_building()
    test_simultaneous_takes()
    test_chest_picture_and_crafting_switch()
    test_unsynced_replica_is_corrected()
    test_edit_undone_before_it_could_be_sent()
    test_hostile_requests()
    test_guest_disappears_mid_transaction()
    test_guest_crash_mid_transaction_records()
    test_a_record_the_host_edited_after_a_checkpoint_is_sent_again()
    test_the_lost_and_found_is_one_box()
    test_host_restart()
    test_snapshot_on_join_and_open()
    test_chests_arrive_when_the_guest_answers_late()
    test_chests_after_a_game_stood_still()
    test_drop_just_before_leaving_the_room()
    test_item_drop_and_claim()
    test_items_a_scene_drops_stay_with_each_viewer()
    test_claim_races_under_faults()
    test_a_guest_away_keeps_one_copy_of_its_drops()
    test_an_expired_drop_answer_after_leaving_the_room_keeps_one_copy()
    test_an_expired_claim_answer_still_gives_the_items()
    test_a_thrown_shared_item_is_not_taken_by_a_chest()
    test_day_change_and_lost_items()
    test_leaving_and_entering_a_room_keeps_one_copy()
    test_a_quick_step_through_a_door_keeps_one_copy()
    test_two_players_hopping_through_doors_lose_nothing()
    test_a_drop_in_a_visit_the_host_never_saw()
    test_a_refused_drop_comes_back_after_leaving_the_room()
    test_items_on_the_ground_after_a_scene_in_the_same_room()
    test_a_drop_before_the_first_item_list_is_not_doubled()
    test_items_over_the_limit_are_shared_when_there_is_room()
    test_a_chest_broken_while_a_guest_uses_it()
    test_a_chest_replaced_in_one_tick_is_noticed()
    test_items_inside_a_building_are_shared()
    test_the_hosts_lost_items_are_not_made_again_by_a_guest()
    test_a_guest_sees_what_lies_in_a_place_the_host_is_not_in()
    test_a_save_in_the_middle_of_the_day_keeps_the_shared_items()
    test_gift()
    test_gift_needs_the_bound_install()
    test_moves_while_a_record_waits_for_a_full_disk()
    test_record_edits_need_the_bound_install()
    test_gift_is_not_claimed_under_another_identity()
    test_shipping_bins_are_shared()
    test_machine_contents_are_shared()
    test_terrarium_contents_are_shared()
    test_machine_forgets_its_request_when_not_full()
    test_crafting_takes_from_a_chest_elsewhere()
    test_ingredients_taken_by_another_player_cancel_the_craft()
    test_loot_seed()
    test_loot_seed_names_the_floor()
    test_exact_conservation_under_faults()
    test_photo_from_another_player_has_an_entry()
    print("all container tests passed")


def test_photo_from_another_player_has_an_entry():
    world = World(3, {0: ContainerNode})
    it = world.games[0].node.interp
    known = gml.GArray([gml.GStruct(npc=0)])

    def ready(index):
        if index > 5:
            return False
        while len(known) <= index:
            known.append(gml.GStruct(npc=0))
        return True

    def live(data):
        item = make_item(data["item_id"], data["infusion"])
        item["date_photo"] = data["date_photo"]
        return item
    it.functions["mistrimulti_player_photo_ready"] = ready
    it.builtins["deserialize_live_item"] = live

    def photo(index):
        return gml.from_json(dict(item_json("bread"), date_photo=index))
    got = it.call("__mistrimulti_ct_live", photo(3))
    assert got["date_photo"] == 3 and len(known) == 4, "the index stays, the list grows to hold it"
    assert it.call("__mistrimulti_ct_live", photo(None)) is not None and len(known) == 4
    assert it.call("__mistrimulti_ct_live", photo(99)) is None, "a made-up index is refused"
    print("PASS: a photo from another player always has an entry in this game's list")


if __name__ == "__main__":
    main()
