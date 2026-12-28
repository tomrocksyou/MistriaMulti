"""Containers (chests), world items and gifts on the event layer, running their real GML.

    python3 tests/test_containers.py

MistriMultiContainers.gml and MistriMultiDrops.gml run unmodified in tests/gml_subset.py on top of
MistriMultiEvents.gml, over the simulated helpers and lossy network of tests/event_sim.py. Only the engine is
stubbed here: inventories and slots (with the `updates` counter the menus watch), chest nodes, obj_item instances
with the pickup fields the game uses, the player's inventory, and the host's stored player records.

The properties checked are about items: nothing is duplicated or lost when two players act at once, when packets are
lost, duplicated or reordered, when a guest disappears in the middle of a transaction, when the host restarts, and when
a guest's game dies before its next checkpoint. Every scenario ends by counting each kind of item in every place it can
be (chests on the host, every player's inventory, the host's stored records, the world item table, private items on
the ground) and comparing with the start. This checks the logic and the wiring; it does not replace the game
(docs/SYNC-CONTAINERS.md lists what has to be checked there).
"""
import json
import math
import random
import sys

from event_sim import GmlNode, World
import gml_subset as gml
from test_event_features import FeatureNode

NAMES = ["apple", "bread", "sword", "coin", "potion", "bee"]
CAP = {"apple": 99, "bread": 99, "sword": 1, "coin": 999, "potion": 20, "bee": 99}
TAGS = {"apple": ("bugs",), "bread": ("bugs", "bee"), "bee": ("bee",)}   # stand-ins for a bug and a bee (a terrarium takes bugs, no bees)
SIZE = 6            # slots per chest
ROOM = "farm:undefined"


def item_json(name, infusion=None):
    """What LiveItem.serialize() returns (the nine fields, in the game's order)."""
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
    """The part of the game's Inventory / InventorySlot that the sync code and the menus use."""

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
            if slot["one_slot"]:            # a machine's slot holds one item (InventorySlot.room_for_item)
                return 1 if slot["count"] == 0 else 0
            return max(item["prototype"]["max_stack"] - slot["count"], 0)

        slot["add"], slot["remove"], slot["room_for_item"] = add, remove, room
        return slot

    # -- what the menus do (one movement at a time, like the real ones) --------------------------------------
    def add(self, item, count):
        """The game's Inventory.add: fill matching stacks first, then empty slots. Returns what did not fit."""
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
    """An obj_item instance (or the player's object)."""


class ContainerNode(FeatureNode):
    """FeatureNode plus the engine slice of the chest and world item code."""
    extra_files = FeatureNode.extra_files + ("MistriMultiContainers.gml", "MistriMultiDrops.gml")

    def builtins(self):
        out = super().builtins()
        self.chests = {}                  # key -> node struct
        self.chest_list = []
        self.player = Inv(8)
        self.lf = Inv(SIZE)               # LOST_AND_FOUND: the town's Lost and Found box (not a furniture node)
        self.instances = {}               # uid -> Inst (obj_item)
        self.next_uid = 1
        self.notes = []
        self.menus = {}                   # Menu value -> the open menu (only the crafting menu is modelled)
        self.overflow = []
        self.lost = []                    # grid.lost_items pushes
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
            "LOST_AND_FOUND": self.lf.struct, "LocationId": gml.GStruct(Farm=0, Town=1, Dungeon=2, LEN=3),
        })
        return out

    def slot_seed(self):
        return 1000 + getattr(self, "slot", 0)

    def setup(self):
        super().setup()
        self.rt.update(enabled=True, player_last_checkpoint=1, uid=f"uid-{self.slot}")
        self.interp.functions["__mistrimulti_dr_instances"] = lambda: gml.GArray(self.instances.values())

    # -- test-side engine helpers ---------------------------------------------------------------------------
    def add_chest(self, key_xy, contents, bin=False, inside=False, machine=False):
        """A chest node at a position; contents: {slot: (name, count)}. inside: in the barn at (64, 52), which guest 1
        numbers differently from the others (dynamic grids are numbered by each game). machine: an apiary or terrarium
        instead (Furniture.gml: `factory` set, `interaction_chest` undefined, four slots)."""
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
        self.chests[key_xy] = node
        self.chest_list.append(node)
        return inv

    def add_machine(self, key_xy, contents=None, size=4):
        """An apiary or terrarium: a furniture node with an inventory and `factory`, but no `interaction_chest`
        (Furniture.gml: one item per slot, `one_slot`; placeable on the farm only)."""
        inv = Inv(size)
        for s in inv.slots:
            s["one_slot"] = True
        for i, name in (contents or {}).items():
            inv.slots[i]["add"](make_item(name), 1)
        for s in inv.slots:
            s["updates"] = 0
        grid = gml.GStruct(location_id=0, dyn_index=None, parent_node=None)
        factory = gml.GStruct(inventory_size=size, legal_tags=gml.GArray(["bee"]), illegal_tags=gml.GArray())   # furniture.toml: the apiary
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
        """The game drops n of an item on the ground here (what drop_item does)."""
        inst = self.interp.builtins["instance_create_layer"](x, y, "Instances", "obj_item")
        inst["setup"](self.interp.builtins["ListFromArray"]([make_item(name) for _ in range(n)]))
        inst["thrown_by_ari"] = thrown
        return inst

    def leave_room(self):
        """The player walks out (Game's room end): the game stores every loose item of the room as a lost item of its
        grid (store_loose_items_as_lost: x, y and the instance's own items list) and the instances go with the room."""
        for inst in list(self.instances.values()):
            self.grid["lost_items"]["push"](gml.GStruct(x=inst["x"], y=inst["y"], items=inst["items"]))
        self.instances.clear()
        self.grid["dyn_index"] = 9          # standing in a building: items are not shared there

    def enter_room(self):
        """The player walks back in: the grid restores its lost items as new resting instances (restore_lost_items)."""
        self.grid["dyn_index"] = None
        for e in list(self.lost):
            inst = self.interp.builtins["instance_create_layer"](e["x"], e["y"], "Instances", "obj_item")
            inst["setup"](e["items"])
            inst["v_counter"] = 60
        self.lost.clear()

    def chase(self, inst):
        """The player's magnet reaches the item: the game starts picking it up."""
        inst["kill_timer"], inst["kill_target"] = 5, self.ari

    def game_step(self):
        """What obj_item.step does with kill_timer, per 20 Hz tick (three frames)."""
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
        """Select a player inventory slot as the held item."""
        self.ari_struct["held_item_index"] = index


class TrustedContainerNode(ContainerNode):
    """ContainerNode with the host's identity binding (MistriMultiTrust.gml): bridge/auth_<slot>.json names the install the
    helper verified for each slot, and trust.json binds each identity to one install."""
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
    """What MistriMultiBoot.gml's tick does for these features, plus the peer fields the host validates."""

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
        node.interp.call("mistrimulti_containers_tick")
        node.interp.call("mistrimulti_drops_tick")
        node.game_step()


def make_world(seed, guests=2, chests=None, inside=None, node=ContainerNode, **faults):
    """chests: {(x, y): {slot: (name, count)}}, the same on every game; inside: the same for chests in a barn. Returns the world."""
    world = World(seed, {i: node for i in range(guests + 1)}, **faults)
    for game in world.games.values():
        game.feature = Driver(game)
        for xy, contents in (chests or {}).items():
            game.node.add_chest(xy, contents)
        for xy, contents in (inside or {}).items():
            game.node.add_chest(xy, contents, inside=True)
    for slot in range(1, guests + 1):
        # The host's view of the guests' player sessions (the stored records belong to them).
        host = world.games[0].node
        host.rt["player_sessions"][slot] = gml.GStruct(uid=f"uid-{slot}", epoch="e", revision=0)
    return world


def settle(world, ms=4000):
    world.run(ms)


def store_record(world, slot, inventory):
    """The host's stored record of a guest: {name: count} laid out one stack per slot."""
    host = world.games[0].node
    slots = []
    for name, count in inventory.items():
        slots.append({"required_tags": [], "item": item_json(name), "count": count})
    while len(slots) < 8:
        slots.append({"required_tags": [], "item": None, "count": 0})
    host.store[f"uid-{slot}"] = {"revision": 0, "data": {"uid": f"uid-{slot}", "world": "world_1", "inventory": slots}}


def record_totals(world):
    """Item totals in the host's stored guest records."""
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
    """Items on the ground that only their dropper's game knows (not published): the rest are puppets of the table."""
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
    """The count of one item over every place it can be at rest. Puppets and replicas are copies and not counted."""
    parts = {
        "chests": host_chest_total(world, name),
        "players": player_total(world, name),
        "records": 0,       # records mirror inventories (compared separately where they matter)
        "table": table_units(world, name),
        "private": private_units(world, name),
    }
    total = parts["chests"] + parts["players"] + parts["table"] + parts["private"]
    assert total == expected, f"{label}: {name} total {total} != {expected} {parts}"
    return parts


def converged(world, label):
    """Every guest's chest replicas equal the host's chests, slot by slot."""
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


# ---- the menus -----------------------------------------------------------------------------------------------------

def ui_take(game, xy, index, n):
    """The player moves n items from a chest slot to their inventory (storage menu)."""
    chest = game.node.inv(xy).slots[index]
    item = chest["item"]
    n = min(n, chest["count"])
    chest["remove"](n)
    assert game.node.player.add(item, n) == 0
    return n


def craft(game, uses, makes):
    """The game's crafting menu (CraftingMenu.gml): it is open while the sequence plays; run_post_sequence then pays with
    pay_component_costs (Recipe.gml), which takes from the player's inventory first and then from EVERY chest whose
    `use_in_crafting` is on, wherever that chest is (STORAGE_NODES holds the chests of all places), and gives the result.
    uses: [(chest xy, slot, n)]; makes: (name, n)."""
    game.node.menus[2] = gml.GStruct(name="crafting")
    for xy, index, n in uses:
        game.node.inv(xy).slots[index]["remove"](n)
    assert game.node.player.add(make_item(makes[0]), makes[1]) == 0


def ui_put(game, xy, index, name, n):
    """The player moves n items from their inventory into a chest slot."""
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


# ---- scenarios ---------------------------------------------------------------------------------------------------

A = (10, 10)    # chest positions
B = (20, 10)


def test_basic():
    world = make_world(1, chests={A: {0: ("apple", 10), 1: ("bread", 4)}}, loss=0.05, jitter=30)
    host, g1, g2 = (world.games[i].node for i in range(3))
    settle(world, 4000)
    # A guest takes part of a stack; the host chest and the other guest's replica follow.
    ui_take(world.games[1], A, 0, 4)
    settle(world)
    assert host.inv(A).contents()[0] == ("apple", None, 6) and g2.inv(A).contents()[0] == ("apple", None, 6)
    assert g1.player.total("apple") == 4
    # Putting an item in, into an empty slot and onto an existing stack.
    ui_put(world.games[1], A, 3, "apple", 1)
    ui_put(world.games[1], A, 0, "apple", 2)
    settle(world)
    assert host.inv(A).contents() == {0: ("apple", None, 8), 1: ("bread", None, 4), 3: ("apple", None, 1)}, host.inv(A).contents()
    converged(world, "basic")
    # The host's own menu: a plain edit that every guest follows.
    host.inv(A).slots[1]["remove"](4)
    host.inv(A).slots[5]["add"](make_item("potion"), 3)
    settle(world)
    converged(world, "host edit")
    assert g1.inv(A).contents()[5] == ("potion", None, 3)
    conserved(world, "apple", 10, "basic")
    clean(world, "basic")
    print("PASS: basic: take, put, host edit; every replica follows; nothing lost")


def test_simultaneous_takes():
    # Two guests take 7 from a stack of 10 in the same instant: exactly one succeeds, the other is corrected.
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
    # Smaller takes both fit: the second request merges instead of failing.
    world = make_world(9, chests={A: {0: ("apple", 10)}}, loss=0.1, jitter=40)
    settle(world, 4000)
    ui_take(world.games[1], A, 0, 4)
    ui_take(world.games[2], A, 0, 4)
    settle(world, 5000)
    assert world.games[0].node.inv(A).contents()[0] == ("apple", None, 2)
    assert world.games[1].node.player.total("apple") == 4 and world.games[2].node.player.total("apple") == 4
    converged(world, "merge")
    clean(world, "merge")
    # A take and a put on the same stack at the same time.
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
IN_ROOM = "farm:b64_52"      # the room key of players in the barn (the stand-in names every location "farm")


def test_chest_inside_a_building():
    world = make_world(41, chests={A: {0: ("apple", 5)}}, inside={IN: {0: ("apple", 10), 1: ("bread", 4)}}, loss=0.05, jitter=30)
    host, g1, g2 = (world.games[i].node for i in range(3))
    settle(world, 4000)
    # The barn is numbered differently in guest 1, yet the chest has the same key in every game.
    assert g1.dyn_grids and list(g1.dyn_grids) == [5] and list(host.dyn_grids) == [0]
    keys = [sorted(n.rt["ct"]["keys"]) for n in (host, g1, g2)]
    assert keys[0] == keys[1] == keys[2] == ["0:10,10", "0:b64_52/4,4", "1:lost_and_found"], keys
    # Guest 1 is in the barn and takes from the chest; the host and guest 2 follow.
    world.games[1].feature.room = IN_ROOM
    ui_take(world.games[1], IN, 0, 4)
    settle(world)
    assert host.inv(IN).contents()[0] == ("apple", None, 6) and g2.inv(IN).contents()[0] == ("apple", None, 6)
    assert g1.player.total("apple") == 4
    # Guest 2 is not in the barn: its take is refused, and it gives the items back.
    ui_take(world.games[2], IN, 1, 3)
    settle(world)
    assert host.inv(IN).contents()[1] == ("bread", None, 4) and g2.player.total("bread") == 0, (host.inv(IN).contents(), g2.player.total("bread"))
    converged(world, "inside")
    conserved(world, "apple", 15, "inside")
    clean(world, "inside")
    # A guest that joins late gets the chest of the barn with the others.
    g2.inv(IN).slots[0]["add"](make_item("apple"), 1)      # a stale replica
    g2.inv(IN).slots[0]["updates"] = 0
    g2.call("mistrimulti_events_reset")
    settle(world, 6000)
    assert g2.inv(IN).contents()[0] == ("apple", None, 6), g2.inv(IN).contents()
    print("PASS: a chest inside a building has the same key in games that number it differently; only a player in that "
          "building may use it")


def test_unsynced_replica_is_corrected():
    # A guest whose replica is stale (the chest changed after its copy of the world) edits it before the host's
    # snapshot arrives: the host refuses what no longer fits, and the guest gives the items back.
    world = make_world(11, chests={A: {0: ("apple", 3)}}, jitter=30)
    for slot in (1, 2):
        inv = world.games[slot].node.inv(A)
        inv.slots[0]["add"](make_item("apple"), 5)       # 8 in its old copy, 3 on the host
        inv.slots[0]["updates"] = 0
    world.net.block(0, 1)                                 # nothing from the host reaches guest 1 yet
    world.run(1000)
    ui_take(world.games[1], A, 0, 8)
    world.run(1500)
    assert world.games[1].node.player.total("apple") == 8      # still believing it
    world.net.block(0, 1, False)
    settle(world, 6000)
    assert world.games[1].node.player.total("apple") == 0, world.games[1].node.player.total("apple")
    assert world.games[0].node.inv(A).contents()[0] == ("apple", None, 3)
    converged(world, "stale")
    conserved(world, "apple", 3, "stale")
    clean(world, "stale")
    print("PASS: a take from a stale replica is refused, the guest gives the items back and shows the host's chest")


def test_edit_undone_before_it_could_be_sent():
    # The same stale guest takes the stack and puts it back before any request could be made (the host's session is not
    # known yet): the snapshot that skipped the slot meanwhile is asked for again, and the guest shows the host's chest.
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
    # Random takes and puts by both guests; the totals must match exactly at the end.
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
        {"k": A_KEY, "t": [good], "o": [[0, 0, 99, -1, 0]]},                      # more than the slot holds
        {"k": A_KEY, "t": [good], "o": [[0, 0, -1, -1, 0]]},                      # negative count
        {"k": A_KEY, "t": [good], "o": [[0, 0, 1, -1, 0], [0, 0, 1, -1, 0]]},     # the same slot twice
        {"k": A_KEY, "t": [good], "o": [[SIZE, -1, 0, 0, 1]]},                    # slot out of range
        {"k": A_KEY, "t": [good], "o": [[1, -1, 0, 3, 1]]},                       # item index out of range
        {"k": A_KEY, "t": [dict(good, item_id="nonsense")], "o": [[1, -1, 0, 0, 1]]},   # unknown item
        {"k": A_KEY, "t": [dict(good, auto_use=True)], "o": [[1, -1, 0, 0, 1]]},         # an item that uses itself
        {"k": A_KEY, "t": [dict(good, infusion=["x"])], "o": [[1, -1, 0, 0, 1]]},        # wrong field type
        {"k": A_KEY, "t": [good], "o": [[1, -1, 0, 0, 100]]},                     # more than a stack holds
        {"k": A_KEY, "t": [good], "o": [[1, -1, 0, 0, 1.5]]},                     # not an integer
        {"k": A_KEY, "t": [good], "o": []},                                       # nothing
        {"k": A_KEY, "t": "x", "o": "y"},                                         # not arrays
        {"k": "9:9,9", "t": [good], "o": [[1, -1, 0, 0, 1]]},                     # unknown chest
        {"k": 5, "t": [], "o": []},                                               # key not a string
        {"t": [], "o": []},                                                        # no key
    ]
    for data in cases:
        g1.call("mistrimulti_event_request", "chest_tx", {"x": [data]})
        world.run(500)
    # Whole-request shapes, and a request whose first part is fine and second part is not: nothing may change.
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
    # The one that is valid in shape but not true: a guest cannot take from a chest in another room.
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
    # The guest's packets stop right after its menu moved the items; it comes back (same game) within its stream's life.
    for gap_ms in (3000, 14000):    # shorter and longer than the 10 s the helper waits before it forgets a player
        world = make_world(50 + gap_ms // 1000, chests={A: {0: ("apple", 10)}}, jitter=20)
        settle(world, 4000)
        ui_take(world.games[1], A, 0, 6)
        world.run(60)       # the request is queued at the guest, not yet at the host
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
    # The guest's game dies after its menu moved items and the host applied the request, before the guest's next
    # checkpoint. Its stored record already says so: reloading it neither loses nor duplicates the items.
    world = make_world(60, chests={A: {0: ("apple", 10)}}, jitter=20)
    host = world.games[0].node
    store_record(world, 1, {"apple": 5, "bread": 2})          # the last checkpoint
    settle(world, 4000)
    world.games[1].node.player.slots[0]["add"](make_item("apple"), 5)
    world.games[1].node.player.slots[1]["add"](make_item("bread"), 2)
    ui_take(world.games[1], A, 0, 4)                            # +4 apples, the record does not know yet
    ui_put(world.games[1], A, 1, "bread", 2)                    # -2 bread
    settle(world, 3000)
    assert host_chest_total(world, "apple") == 6 and host_chest_total(world, "bread") == 2
    stored = record_totals(world)
    assert stored == {"apple": 9}, stored                       # the record followed the transfers
    # The crash: the guest's inventory is whatever the record says when it comes back.
    assert stored["apple"] + host_chest_total(world, "apple") == 15 and stored.get("bread", 0) + host_chest_total(world, "bread") == 2
    # Without a crash the next checkpoint (the live inventory) replaces the record and says the same.
    live = {n: world.games[1].node.player.total(n) for n in ("apple", "bread")}
    assert live["apple"] == 9 and live["bread"] == 0
    clean(world, "crash")
    print("PASS: guest crash before its checkpoint: the stored record already matches the chest (no loss, no duplicate)")


def checkpointing(world, slot):
    """The guest's real checkpoint (MistriMultiPlayerSync.gml) uploading its live inventory as the record, and the host's
    session for it, as after the record handshake. Returns a function that runs one checkpoint (what the 5 s tick and the
    Settings menu flush do)."""
    host, guest = world.games[0].node, world.games[slot].node
    for game in world.games.values():
        game.node.interp.call("mistrimulti_player_register_events")

    def capture():
        slots = [{"required_tags": [], "item": item_json(s["item"]["name"]) if s["count"] else None, "count": s["count"]}
                 for s in guest.player.slots]
        return guest.data({"v": 1, "uid": guest.rt["uid"], "world": guest.rt["world_key"], "inventory": slots})
    guest.interp.builtins["mistrimulti_player_capture"] = capture
    guest.interp.builtins["mistrimulti_player_items_unsettled"] = lambda: False
    guest.interp.functions["mistrimulti_charcache_remember"] = lambda: None     # the Load Game list (MistriMultiCharPicker.gml)
    guest.rt.update(player_ready=True, character_pending=False, player_revision=0, player_saved_revision=0, player_signature="")
    host.rt["player_sessions"][slot] = gml.GStruct(uid=guest.rt["uid"], epoch=guest.rt["epoch"], revision=0)

    def checkpoint():
        guest.interp.call("mistrimulti_player_checkpoint")
    return checkpoint


def test_a_record_the_host_edited_after_a_checkpoint_is_sent_again():
    """The host edits a guest's stored record when it applies a chest move or a drop of that guest (crash safety). The guest's
    checkpoint may already have sent the same change (a throw is published 2 s later; a chest edit waits while another request
    is in flight): the host then applies it a second time, and the guest never sends its record again while its inventory
    stays as it is (the checkpoint only uploads a changed record). The guest who quits now comes back with items missing
    (a throw, a put) or doubled (a take)."""
    world = make_world(65, guests=1, chests={A: {0: ("apple", 10)}}, jitter=20)
    g1 = world.games[1].node
    checkpoint = checkpointing(world, 1)
    settle(world, 4000)
    g1.player.slots[0]["add"](make_item("bread"), 20)
    checkpoint()
    settle(world, 2000)
    assert record_totals(world) == {"bread": 20}, record_totals(world)
    # A throw: the next checkpoint falls in the 2 s before the item is published.
    g1.player.slots[0]["remove"](5)
    g1.drop("bread", 5, 100, 100, thrown=True)
    world.run(300)
    checkpoint()
    settle(world, 4000)
    assert table_units(world, "bread") == 5
    checkpoint()                                                # the next 5 s tick, or the Settings menu's flush
    settle(world, 3000)
    checkpoint()
    settle(world, 3000)
    assert record_totals(world).get("bread", 0) == g1.player.total("bread") == 15, (record_totals(world), "a throw")
    # A take from a chest, sent while the checkpoint that saw it is already on its way.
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
    """The Lost and Found in town (obj_lost_and_found.gml: a storage menu on LOST_AND_FOUND, which the game fills on Mondays with
    the items left on the ground, NewDay.gml) is one box for the town, like a chest. It is not a furniture node, so it was not
    synced: a guest's box was its copy of the host's save, and the host's items in it could be taken once more."""
    world = make_world(66, jitter=20)
    host, g1, g2 = (world.games[i].node for i in range(3))
    for node in (host, g1, g2):                     # the host's box, also in each guest's downloaded copy of the save
        node.lf.slots[0]["add"](make_item("potion"), 3)
        node.lf.slots[1]["add"](make_item("bread"), 2)
        for s in node.lf.slots:
            s["updates"] = 0
    settle(world, 4000)
    host.lf.slots[0]["remove"](3)                   # the host takes its potions out
    host.player.add(make_item("potion"), 3)
    settle(world, 3000)
    for node in (g1, g2):
        assert node.lf.contents() == host.lf.contents(), (node.lf.contents(), host.lf.contents())
    # A guest takes the bread: it leaves the box for everybody.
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
    # The request is on its way when the host restarts; it must be reported lost and never apply on the new host.
    ui_take(world.games[1], A, 0, 6)
    world.net.block(1, 0)
    world.run(80)
    world.start(0)           # the host game restarts from its save: ten apples in the chest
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
    # The new host works normally.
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
    # A guest that joins late receives every chest; opening a chest refreshes it.
    world = make_world(80, guests=2, chests={A: {0: ("apple", 10)}, B: {1: ("bread", 3)}}, jitter=20)
    host = world.games[0].node
    # Both guests have older copies of the world (empty chests).
    for slot in (1, 2):
        for xy in (A, B):
            inv = world.games[slot].node.inv(xy)
            for s in inv.slots:
                s["remove"](s["count"]) if s["count"] else None
                s["updates"] = 0
    settle(world, 6000)
    converged(world, "snapshot")
    assert world.games[2].node.inv(B).contents() == {1: ("bread", None, 3)}
    # The host changes a chest while a guest is away from the network, then it comes back.
    world.net.partition(0, 2)
    host.inv(A).slots[0]["remove"](4)
    world.run(2000)
    world.net.partition(0, 2, False)
    settle(world, 14000)
    converged(world, "rejoin")
    # Opening (object.interact) asks again, and does not disturb a correct replica.
    g1 = world.games[1].node
    g1.interp.call("mistrimulti_containers_interact", g1.chests[A])
    settle(world, 3000)
    converged(world, "open")
    # A different game session of a guest gets everything again.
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


def test_item_drop_and_claim():
    # A guest drops items; after two seconds they are shared. Two players reach them at the same moment: one gets them.
    world = make_world(90, jitter=30, loss=0.05)
    settle(world, 4000)
    g1, g2, host = (world.games[i].node for i in (1, 2, 0))
    inst = g1.drop("apple", 5, 100, 100, thrown=False)
    world.run(500)
    assert table_units(world, "apple") == 0, "a drop stays private for a moment"
    # The dropper picks private items up without any traffic.
    world.run(2500)
    assert table_units(world, "apple") == 5
    puppets = [len(game.node.instances) for game in world.games.values()]
    assert puppets == [1, 1, 1], puppets
    # Both guests (and the host) reach it at once.
    for node in (g1, g2, host):
        node.chase(next(iter(node.instances.values())))
    settle(world, 4000)
    winners = [world.games[s].node.player.total("apple") for s in (0, 1, 2)]
    assert sorted(winners) == [0, 0, 5], winners
    assert all(len(game.node.instances) == 0 for game in world.games.values())
    assert table_units(world, "apple") == 0
    conserved(world, "apple", 5, "claim")
    clean(world, "claim")
    # Private pickup: the dropper takes it back at once.
    g2.drop("bread", 2)
    g2.chase(next(iter(g2.instances.values())))
    world.run(300)
    assert g2.player.total("bread") == 2 and table_units(world, "bread") == 0
    print("PASS: world items: published after 2 s, mirrored to every player, claimed by exactly one, private pickups need no traffic")


def test_items_a_scene_drops_stay_with_each_viewer():
    # Every player watches a story scene in their own game (the tree scene leaves an axe on the ground). Real game 1.0.9:
    # each game published its axe, so the world had one axe per viewer. A scene's items stay the viewer's own.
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
    late = g1.drop("sword", 1, 130, 120)          # dropped by the scene's clean-up, just after it ended
    world.run(4000)
    assert table_units(world, "sword") == 0, "a scene's item was shared"
    assert len(host.instances) == 1 and len(g1.instances) == 2, (len(host.instances), len(g1.instances))
    assert len(world.games[2].node.instances) == 0, "a player who did not watch got a copy"
    # The viewer picks its own copy up with no traffic, and a normal drop later is shared again.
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
    # A guest that was out of reach gets the host's item table again. Its own dropped items must stay what they are: the
    # table's, not private items to publish a second time (which made two of everything it had dropped).
    for seed, pending, claimed in ((95, False, False), (96, True, False), (97, False, True), (98, True, True)):
        world = make_world(seed, jitter=20)
        settle(world, 4000)
        host, g1 = world.games[0].node, world.games[1].node
        g1.drop("apple", 5, 100, 100)
        if pending:                                 # cut off while the publication is still unanswered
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
        if not claimed:                             # and it is still claimed once
            g1.chase(next(iter(g1.instances.values())))
            settle(world, 4000)
            assert g1.player.total("apple") == 5 and table_units(world, "apple") == 0
            assert [len(game.node.instances) for game in world.games.values()] == [0, 0, 0]
            conserved(world, "apple", 5, f"away claim {seed}")
    print("PASS: a guest cut off and back keeps one copy of its drops (published, unanswered, or claimed meanwhile)")


def test_an_expired_drop_answer_after_leaving_the_room_keeps_one_copy():
    # Found in the code: the host's answer to a publication can expire (the guest asked again after the host forgot it, "x").
    # A guest that had left the room meanwhile kept the game's own copy as a lost item of that room (store_loose_items_as_lost),
    # which the game makes again when the player walks back in (restore_lost_items): published a second time, two of it.
    world = make_world(99, guests=1, jitter=20)
    settle(world, 4000)
    host, g1 = world.games[0].node, world.games[1].node
    g1.drop("apple", 3, 100, 100)
    world.run(1500)
    world.net.block(0, 1)                       # the host's answer does not reach the guest
    for _ in range(400):
        world.run(10)
        if g1.rt["dr"]["pending"]:
            break
    assert g1.rt["dr"]["pending"] == 1
    world.run(300)
    assert table_units(world, "apple") == 3     # the host has the entry
    rid = list(g1.rt["dr"]["rids"].keys())[0]
    g1.leave_room()
    world.run(300)
    # What __mistrimulti_ev_result_in does with the host's expired answer to this request.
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
    """What __mistrimulti_ev_result_in does with the host's expired answer to this guest's claim in flight."""
    claims = list(node.rt["dr"]["claims"].keys())
    assert len(claims) == 1, claims
    node.interp.call("__mistrimulti_ev_result_in", 0, gml.GStruct(k="item_claim", i=claims[0], f=node.slot, x=True), True)
    return claims[0]


def test_an_expired_claim_answer_still_gives_the_items():
    # Found in the code review (27 Dec 2026, #4): the host's answer to a pickup claim can expire (the guest asked again after
    # the host had forgotten it, "x"). A granted claim had already taken the entry out of the world for everyone and put the
    # items into the guest's stored record, but the guest only forgot its claim: the player never got the items, and its next
    # checkpoint took them out of the record too. The answer may also have been a refusal (somebody else was first), which
    # must give nothing.
    world = make_world(100, guests=2, jitter=20)
    settle(world, 4000)
    host, g1 = world.games[0].node, world.games[1].node
    host.drop("apple", 5, 100, 100)
    host.drop("bread", 2, 90, 100)
    host.drop("coin", 3, 110, 100)
    world.run(3500)
    assert table_units(world, "apple") == 5 and table_units(world, "bread") == 2 and table_units(world, "coin") == 3
    # Granted, answer expired.
    world.net.block(0, 1)                       # the host's answers do not reach the guest for now
    g1.chase(instance_of(g1, "apple"))
    world.run(500)
    assert table_units(world, "apple") == 0, "the host did not grant the claim"
    rid = expire_claim(g1)
    world.net.block(0, 1, False)
    settle(world, 4000)
    assert g1.player.total("apple") == 5, ("the granted items never reached the player", g1.player.total("apple"))
    assert len(g1.instances) == 2               # the bread and the coins
    conserved(world, "apple", 5, "expired grant")
    # Asking for the same grant again gives nothing more.
    g1.call("mistrimulti_event_request", "item_claim", {"w": rid})
    settle(world, 2000)
    assert g1.player.total("apple") == 5, ("a grant was given twice", g1.player.total("apple"))
    # An ordinary claim (its answer arrives) is not given again either.
    g1.chase(instance_of(g1, "coin"))
    settle(world, 2000)
    assert g1.player.total("coin") == 3
    # Refused (the host picked it up first), answer expired: nothing.
    world.net.block(0, 1)
    host.chase(instance_of(host, "bread"))
    world.run(300)
    assert host.player.total("bread") == 2
    g1.chase(instance_of(g1, "bread"))          # g1 has not seen it go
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
    # obj_item.step (obj_item.gml): an item the player threw goes into a chest it touches as soon as that chest has room.
    # A shared item must not: the table would still hold it, and somebody could claim it a second time.
    world = make_world(99, chests={A: {}}, jitter=20)
    settle(world, 4000)
    host, g1 = world.games[0].node, world.games[1].node
    inst = g1.drop("apple", 5, 100, 100, thrown=True)      # the chest it lies against is full
    world.run(4000)
    assert table_units(world, "apple") == 5
    if inst["thrown_by_ari"] and inst["kill_timer"] == -1:  # room is made: what the game's step then does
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
    # Everything left the table; the host's world keeps the items as lost items of their location; no puppets remain.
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
    """Items waiting in the grids' lost items (they come back when their player walks into the room again)."""
    total = 0
    for game in world.games.values():
        for e in game.node.lost:
            items = e["items"]
            total += sum(1 for i in range(items["count"]()) if items["get"](i)["name"] == name)
    return total


def test_leaving_and_entering_a_room_keeps_one_copy():
    # The game stores every loose item when a player leaves a room and creates them again when the player comes back.
    # Shared items (puppets and the dropper's own) must come back as the same entry, never as a new drop.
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
    # Picked up while a player was away: it does not come back when that player returns.
    g2.leave_room()
    world.run(500)
    host.chase(next(i for i in host.instances.values() if i["items"]["first"]()["name"] == "apple"))
    settle(world, 3000)
    g2.enter_room()
    settle(world, 4000)
    assert table_units(world, "apple") == 0 and host.player.total("apple") == 3
    assert [len(game.node.instances) for game in world.games.values()] == [1, 1, 1]
    conserved(world, "apple", 3, "away")
    # A day passes while a guest is out of the room: the host keeps the items (its lost items), the guest no copy.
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


def test_items_inside_a_building_are_shared():
    # Found in the game: products dropped in a barn and anything put down there stayed on that player's screen only, because
    # the insides of barns, coops and greenhouses were not shared at all. They are, under the building's name (the games
    # number the inside differently).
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
    # The host picks it up in the barn: one player gets it, once.
    host.chase(next(iter(host.instances.values())))
    settle(world, 3000)
    assert host.player.total("apple") == 3 and table_units(world, "apple") == 0
    assert [len(game.node.instances) for game in world.games.values()] == [0, 0, 0]
    conserved(world, "apple", 3, "barn")
    # Guest 2 is outside: it does not see what lies in the barn, and it cannot take it; walking in, it does.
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
    # Found in the game: a guest's world is the host's download, with the host's lost items in it. Both games made those items
    # again when they came into the room, and both published them: the farm had two of everything the host had left there.
    world = make_world(103, jitter=20, loss=0.05)
    host, g1, g2 = (world.games[i].node for i in (0, 1, 2))
    settle(world, 4000)
    left = lambda: gml.GStruct(x=150, y=90, items=host.interp.builtins["ListFromArray"]([make_item("bread") for _ in range(4)]))
    for node in (host, g1, g2):
        node.leave_room()
        node.lost.append(left())          # the saved world, and the same in each guest's download
    world.run(300)
    # The grids are made after the save is read (found in the game): the guest forgets the lost items on its next tick.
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
    assert len(host.lost) == 1                  # the host keeps its own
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
    assert record_totals(world).get("potion", 0) == 0, record_totals(world)     # the stored record followed
    # Only the recipient can take it.
    g2.chase(next(iter(g2.instances.values())))
    g1.chase(next(iter(g1.instances.values())))
    settle(world, 4000)
    assert g2.player.total("potion") == 4 and g1.player.total("potion") == 0
    conserved(world, "potion", 4, "gift")
    # A refused gift (nobody to receive it) comes back.
    g1.player.slots[0]["add"](make_item("potion"), 2)
    world.games[2].feature.room = "town:undefined"
    world.run(1500)
    assert g1.interp.call("mistrimulti_drops_give", 2) is False and g1.player.total("potion") == 2
    clean(world, "gift")
    print("PASS: gift: leaves the giver, waits as an item only the recipient can claim; refused gifts stay put")


def test_gift_needs_the_bound_install():
    """The uid in a snapshot is only a claim (docs/SECURITY.md): a guest whose snapshot names the recipient of a gift must not
    take the gift."""
    world = make_world(111, guests=3, jitter=20)
    settle(world, 4000)
    host, g1, g2, g3 = (world.games[i].node for i in (0, 1, 2, 3))
    # What MistriMultiTrust.gml answers: a slot's verified install is bound to that slot's own uid only.
    host.rt["trust_bound"] = lambda slot, uid: uid == f"uid-{int(slot)}"
    g1.player.slots[0]["add"](make_item("potion"), 4)
    store_record(world, 1, {"potion": 4})
    world.games[2].feature.x, world.games[2].feature.y = 100, 80
    world.run(1500)
    assert g1.interp.call("mistrimulti_drops_give", 2) is True
    settle(world, 4000)
    assert table_units(world, "potion") == 4
    # Guest 3's snapshot claims to be guest 2, and it asks for the gift.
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


def test_record_edits_need_the_bound_install():
    """A host's stored record follows a guest's chest moves (crash safety) by the slot's player session. The session outlives a
    guest that dropped without a goodbye: another install that gets the slot and names the old player in its snapshot must not edit
    that player's record (putting things in a chest would take them out of it)."""
    world = make_world(112, chests={A: {0: ("apple", 2)}}, jitter=20)
    host = world.games[0].node
    store_record(world, 2, {"bread": 3})
    settle(world, 4000)
    # Slot 2 is another install now: MistriMultiTrust.gml no longer binds it to uid-2, which its snapshot still names.
    host.rt["trust_bound"] = lambda slot, uid: int(slot) != 2
    world.games[2].node.player.slots[1]["add"](make_item("bread"), 3)
    ui_put(world.games[2], A, 1, "bread", 3)
    settle(world, 3000)
    assert host_chest_total(world, "bread") == 3
    assert record_totals(world) == {"bread": 3}, ("another install emptied a player's stored record", record_totals(world))
    print("PASS: a slot whose install is not bound to the player its snapshot names does not edit that player's stored record")


def test_gift_is_not_claimed_under_another_identity():
    """A gift waits as an item only its recipient may claim, and the recipient is named by identity (uid). A guest's frame names
    its identity, but that is only a claim: the host binds each identity to the install the helper verified (docs/SECURITY.md,
    "Identity binding"). A third player whose frames named the recipient's identity picked the gift up."""
    world = make_world(111, guests=3, node=TrustedContainerNode, jitter=20, loss=0.05)
    host, g1, g2, g3 = (world.games[i].node for i in range(4))
    host.rt["bridge"] = "bridge"
    host.interp.call("mistrimulti_trust_initialize")
    for slot in (1, 2, 3):                                  # each identity is bound to its own verified install
        fp = "abc"[slot - 1] * 32
        host.files["bridge/auth_%d.json" % slot] = json.dumps({"fp": fp, "gen": 1, "state": 1, "reject": 0})
        host.rt["trust"]["bound"]["uid-%d" % slot] = gml.GStruct(fp=fp, name="")
    g3.rt["uid"] = g2.rt["uid"]                             # g3's frames name g2's identity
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
    # Bins are host-owned like chests: any player puts items in or takes them back. At the end of the day the HOST sells
    # them once (the proceeds go to the shared wallet, tests/test_wallet.py); a guest's own sale of its copy pays nothing.
    world = make_world(130, jitter=20)
    C = (30, 10)
    for game in world.games.values():
        game.node.add_chest(C, {0: ("apple", 5)}, bin=True)      # the host's items, also in each guest's copy of the save
    for game in world.games.values():
        if game.slot:
            for s in game.node.inv(C).slots:
                s["remove"](s["count"]) if s["count"] else None
                s["updates"] = 0                                   # a guest's older copy of the world
    settle(world, 4000)
    host, g1, g2 = (world.games[i].node for i in range(3))
    assert g1.inv(C).contents() == {0: ("apple", None, 5)} and g2.inv(C).contents() == {0: ("apple", None, 5)}
    g1.player.slots[0]["add"](make_item("bread"), 3)
    ui_put(world.games[1], C, 1, "bread", 3)
    host.inv(C).slots[2]["add"](make_item("potion"), 1)
    settle(world, 4000)
    want = {0: ("apple", None, 5), 1: ("bread", None, 3), 2: ("potion", None, 1)}
    assert host.inv(C).contents() == want and g1.inv(C).contents() == want and g2.inv(C).contents() == want
    ui_take(world.games[2], C, 1, 2)                                # a guest takes some of another player's items back
    settle(world, 4000)
    assert host.inv(C).contents()[1] == ("bread", None, 1) and g1.inv(C).contents()[1] == ("bread", None, 1)
    assert g2.player.total("bread") == 2
    converged(world, "bins")
    clean(world, "bins")
    print("PASS: shipping bins are host-owned and synced like chests: any player puts in and takes back")


def test_terrarium_contents_are_shared():
    """An apiary or terrarium keeps the bees or bugs put into it in `node.inventory` (Furniture.gml, `factory`); the host's day
    makes it produce only once that inventory is full (NewDay.gml), and the request and reward are the host's
    (MistriMultiRanch.gml). Found by reading: the chest sync left machines out (only `interaction_chest` nodes were indexed), so
    the bugs a guest put in stayed in its own copy, the host's machine never filled, and they were gone when the guest left."""
    world = make_world(131, jitter=20)
    M = (40, 10)
    for game in world.games.values():
        game.node.add_chest(M, {}, machine=True)
    host, g1, g2 = (world.games[i].node for i in range(3))
    g1.player.slots[0]["add"](make_item("apple"), 4)               # four bugs (a stand-in item) caught by guest 1
    settle(world, 3000)
    for i in range(4):
        ui_put(world.games[1], M, i, "apple", 1)                   # the terrarium's menu: one bug per slot
    settle(world, 4000)
    assert host.inv(M).total("apple") == 4, ("the host's terrarium did not receive the guest's bugs", host.inv(M).contents())
    assert g2.inv(M).total("apple") == 4, g2.inv(M).contents()
    conserved(world, "apple", 4, "machine")
    # The host takes one out with its own menu: every copy follows.
    ui_take(world.games[0], M, 2, 1)
    settle(world, 3000)
    converged(world, "machine")
    assert g1.inv(M).total("apple") == 3
    conserved(world, "apple", 4, "machine after take")
    # Only what the terrarium's menu takes: a hostile guest's sword or bee is refused and given back (a full terrarium of
    # anything else would stop the host's day at factory_rewards_index).
    for name in ("sword", "bread"):
        assert g2.player.add(make_item(name), 1) == 0
        ui_put(world.games[2], M, 2, name, 1)
        settle(world, 3000)
        assert host.inv(M).slots[2]["count"] == 0 and g2.player.total(name) == 1, (name, host.inv(M).contents())
    converged(world, "machine refusals")
    clean(world, "machine")
    print("PASS: apiaries and terrariums are host-owned like chests: what a guest puts in is in the host's machine")


def test_crafting_takes_from_a_chest_elsewhere():
    # Crafting uses what is in the chests of every place (Recipe.gml, maximum_fulfillment_for_component and
    # pay_component_costs walk all of STORAGE_NODES; a chest's "Crafting Storage" switch is on by default, Furniture.gml):
    # a guest cooking in the farmhouse or forging at the blacksmith takes the ingredients from a chest on the farm. That take
    # must reach the host's chest, or the chest keeps the ingredients and the player keeps the dish as well.
    world = make_world(141, chests={A: {0: ("apple", 10)}}, loss=0.05, jitter=30)
    host, g1, g2 = (world.games[i].node for i in range(3))
    settle(world, 4000)
    world.games[1].feature.room = "town:undefined"          # at the blacksmith's anvil in town
    # Without the crafting menu, a take from a chest in another place is refused (no menu can reach it).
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


M = (40, 4)     # an apiary on the farm


def test_machine_contents_are_shared():
    # Apiaries and terrariums keep the bees and bugs a player puts in (Furniture.gml gives the node an inventory of
    # `factory.inventory_size` one-item slots; NewDay.gml produces only from a FULL machine). The host's machine is the one
    # that produces and is saved, so what a guest puts in must reach it, and every player must see what is inside.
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
    # The host takes one out: every player sees three.
    host.inv(M).slots[2]["remove"](1)
    host.player.slots[0]["add"](make_item("bee"), 1)
    settle(world, 4000)
    assert g2.inv(M).total("bee") == 3 and g1.inv(M).total("bee") == 3
    converged(world, "machine, host edit")
    conserved(world, "bee", 4, "machine, host edit")
    clean(world, "machine")
    print("PASS: a machine's contents are the host's: a guest's bees reach the host's apiary, every player sees them")


def test_machine_forgets_its_request_when_not_full():
    # A full machine asks for an item at the start of a day (NewDay.gml: production_request and production_tier, from a FULL
    # inventory); handing that item over gives the reward of that tier. When the player who took a bee or bug out closes the
    # menu with the machine no longer full, the game drops the request (Factories.gml, on_close -> factory_node_set_full). A
    # guest's menu closes in the guest's game, so the host's machine must drop the request itself: otherwise the host and the
    # other players can still hand the item over and get the full tier from three bees.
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
        # chips and burns do not seed
        node.interp.call("mistrimulti_drops_rock", gml.GStruct(result="rock", destroyed=False, burn=False, effect_override=None,
                                                               node=gml.GStruct(top_left_x=4, top_left_y=6)))
    assert host.seeds[0] == g1.seeds[0] and host.seeds[1] == g1.seeds[1] and host.seeds[0] != host.seeds[1] and len(host.seeds) == 2
    world.run(500)
    assert host.seeds.count(("random",)) == 1     # the game's own randomness resumes a few frames later
    # A new day gives a new seed to everybody.
    before = host.rt["dr"]["seed"]
    host.interp.call("mistrimulti_drops_new_day", gml.GStruct(total_days=2))
    settle(world, 3000)
    assert host.rt["dr"]["seed"] != before and g1.rt["dr"]["seed"] == host.rt["dr"]["seed"]
    print("PASS: loot seed: every game seeds a roll from the host's seed and the source, restores randomness, new seed each day")


def test_loot_seed_names_the_floor():
    """Every mine floor is the same location, and floors of the same premade room put their chests and rocks on the same cells:
    the loot roll must also follow the floor (the room key names the run and floor), or a chest gives the same loot on every
    floor of the day."""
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


def main():
    if len(sys.argv) > 1:                    # python3 tests/test_containers.py test_basic test_gift
        for name in sys.argv[1:]:
            globals()[name]()
        return
    test_basic()
    test_chest_inside_a_building()
    test_simultaneous_takes()
    test_unsynced_replica_is_corrected()
    test_edit_undone_before_it_could_be_sent()
    test_hostile_requests()
    test_guest_disappears_mid_transaction()
    test_guest_crash_mid_transaction_records()
    test_a_record_the_host_edited_after_a_checkpoint_is_sent_again()
    test_the_lost_and_found_is_one_box()
    test_host_restart()
    test_snapshot_on_join_and_open()
    test_item_drop_and_claim()
    test_items_a_scene_drops_stay_with_each_viewer()
    test_claim_races_under_faults()
    test_a_guest_away_keeps_one_copy_of_its_drops()
    test_an_expired_drop_answer_after_leaving_the_room_keeps_one_copy()
    test_an_expired_claim_answer_still_gives_the_items()
    test_a_thrown_shared_item_is_not_taken_by_a_chest()
    test_day_change_and_lost_items()
    test_leaving_and_entering_a_room_keeps_one_copy()
    test_items_inside_a_building_are_shared()
    test_the_hosts_lost_items_are_not_made_again_by_a_guest()
    test_gift()
    test_gift_needs_the_bound_install()
    test_record_edits_need_the_bound_install()
    test_gift_is_not_claimed_under_another_identity()
    test_shipping_bins_are_shared()
    test_machine_contents_are_shared()
    test_terrarium_contents_are_shared()
    test_machine_forgets_its_request_when_not_full()
    test_crafting_takes_from_a_chest_elsewhere()
    test_loot_seed()
    test_loot_seed_names_the_floor()
    test_exact_conservation_under_faults()
    print("all container tests passed")


if __name__ == "__main__":
    main()
