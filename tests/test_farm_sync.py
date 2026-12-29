"""Farm world sync (MistriMultiFarm.gml) on the event layer, running the real GML with the engine stubbed.

    python3 tests/test_farm_sync.py

MistriMultiFarm.gml runs unmodified in tests/gml_subset.py on top of MistriMultiEvents.gml, over the simulated
helpers and lossy network of tests/event_sim.py (the harness of tests/test_event_features.py). Only the engine is
stubbed: `Engine` models the grid, nodes, tools and inventory functions the GML calls, with the rules of the
game's own scripts (Grid.gml, Chop.gml, Pick.gml, Interact.gml, ...) so that a guest's local action, the host's
state-only change and the digests can be compared. It checks logic and wiring; it does not replace testing in
the game (docs/SYNC-FARM.md lists what to check there).
"""
import random

from event_sim import GmlNode, World
import gml_subset as gml

W = 20              # the farm is W x W cells
TOWN = 10           # a second synchronised location
CAT = dict(Breakable=0, Building=1, Bush=2, Crop=3, DigSite=4, Furniture=5, Grass=6, Rock=7, Stump=8, Tree=9, LEN=10)
TOOL = dict(Axe=0, PickAxe=1, Shovel=2, Hoe=3, WateringCan=4)
GROUND = dict(Grass=0, Dirt=1, Soil=2, RiverBank=3)
CROP = dict(MANAGED=1, FORAGEABLE=2, NO_HARVEST=4, SPAWN_GROWN=8)
EVEN = (CAT["Crop"], CAT["Tree"], CAT["Stump"], CAT["Rock"], CAT["DigSite"])
SPELL = dict(FullRestore=0, SummonRain=1, Growth=2, FireBreath=3, SacredLight=4)


class S(gml.GStruct):
    """A GML struct that Python code can also read with attribute syntax."""

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name) from None


def vec(x, y):
    return S(x=x, y=y)


# name, category, prototype fields
OBJECTS = [
    ("turnip", "Crop", dict(size=2, harvest="turnip", count=1, max_stage=4, regrow=False, seasons=[True, False, False, False])),
    ("strawberry", "Crop", dict(size=2, harvest="strawberry", count=2, max_stage=4, regrow=True)),
    ("mushroom", "Crop", dict(size=2, harvest="mushroom", count=1, max_stage=1, regrow=False)),
    ("oak", "Tree", dict(minimum_quality=0, stump_id="oak_stump", hp=[2, 3, 4, 6, 8])),
    ("oak_stump", "Stump", dict(size=2, minimum_quality=0, hp=4)),
    ("stone", "Rock", dict(size=2, minimum_quality=0, hp=6)),
    ("ore", "Rock", dict(size=2, minimum_quality=1, hp=8)),
    ("grass_small", "Grass", dict(size=1)),
    ("grass_medium", "Grass", dict(size=1)),
    ("berry_bush", "Bush", dict(size=2, harvest="berry", count=3, regrow_days=3)),
    ("dig_site", "DigSite", dict(size=2)),
    ("dig_site_destroyed", "DigSite", dict(size=2)),
    ("fence", "Furniture", dict(size=1, fence=True, sprinkler=None)),
    ("sprinkler", "Furniture", dict(size=1, fence=False, sprinkler=1)),
    ("chest", "Furniture", dict(size=1, fence=False, sprinkler=None)),
    ("house", "Building", dict(size=4)),
    # breakable.toml: the farm's weeds (respawned by grow_back_new_day) and the wilted plant a season change leaves; one slash each
    ("weed", "Breakable", dict(size=2, hp=1)),
    ("wilted_plant", "Breakable", dict(size=2, hp=1)),
    ("grass_large", "Grass", dict(size=1)),
]
OBJ_ID = {name: i for i, (name, _c, _f) in enumerate(OBJECTS)}
ITEMS = ["axe", "axe_gold", "pickaxe", "pickaxe_gold", "shovel", "turnip", "strawberry", "mushroom", "berry", "wood",
         "stone_item", "ore_item", "artifact", "fruit", "seed_turnip", "sapling_oak", "fence_item",
         "essence_stone_small", "essence_stone"]
# fiddle items/other/materials.toml: essence stones charge 1, 5, 10, 20 or 40 days (`essence_charge`), all different.
CHARGE = {"essence_stone_small": 5, "essence_stone": 10}
ITEM_ID = {name: i for i, name in enumerate(ITEMS)}


def stages(values):
    """A prototype's List of the stage on each day (day_to_stage): get, try_get, last and find_lazy, as List.gml has them."""
    values = list(values)
    return S(get=lambda i: values[i], try_get=lambda i: values[i] if 0 <= i < len(values) else None,
             last=lambda: values[-1], find_lazy=lambda v: values.index(v) if v in values else None)


IN_SEASON = gml.GArray([True, True, True, True])


def make_prototypes():
    protos = gml.GArray()
    for name, cat, f in OBJECTS:
        p = S(object_id=OBJ_ID[name], category_id=CAT[cat])
        if "size" in f:
            p["size"] = vec(f["size"], f["size"])
        if cat == "Crop":
            # Crops.gml: one sprite per stage (the last stage is the last of day_to_stage); `seasons` is one flag per season.
            p.update(harvest=ITEM_ID[f["harvest"]], count=f["count"], max_stage=f["max_stage"], managed_regrow_days=2,
                     day_to_stage=stages(range(f["max_stage"] + 1)),
                     post_harvest_day_to_stage=stages([f["max_stage"] - 1, f["max_stage"]]) if f["regrow"] else None,
                     sprites=gml.GArray([0] * (f["max_stage"] + 1)), seasons=gml.GArray(f.get("seasons", [True] * 4)))
        elif cat == "Tree":
            # Trees.gml: tree_node_new_day sets hitpoints to max_hitpoints.get(stage).
            p.update(minimum_quality=f["minimum_quality"], stump_id=OBJ_ID[f["stump_id"]], hp=f["hp"],
                     max_hitpoints=S(get=lambda i, hp=f["hp"]: hp[int(i)], count=lambda hp=f["hp"]: len(hp)))
            p.update(fruit_data=S(harvest=ITEM_ID["fruit"], positions=gml.GArray([0, 1]),     # two of them
                                  seasons=S(contains=lambda season: True)),
                     day_to_stage=stages([0, 0, 1, 1, 2, 2, 3, 3, 4]))                        # as new_day below
        elif cat in ("Stump", "Rock", "Breakable"):
            p.update(minimum_quality=f.get("minimum_quality", 0), hp=f["hp"])
        elif cat == "Bush":
            p.update(harvest=ITEM_ID[f["harvest"]], count=f["count"], regrow_days=f["regrow_days"], seasons=IN_SEASON)
        elif cat == "Furniture":
            p.update(fence=f["fence"], sprinkler=f["sprinkler"], destructable=True, cardinals=gml.GArray([0, 1]))
        protos.append(p)
    return protos


FX = {"tool_fx/chop": S(damaged=S(node_trauma=0.7, tree=gml.GArray([S(node_trauma=0.1 * (i + 1)) for i in range(5)]))),
      "tool_fx/pick": S(damaged=S(node_trauma=0.9))}
PROTOS = make_prototypes()
ITEM_PROTOS = gml.GArray()
for _i, _name in enumerate(ITEMS):
    _p = S(item_id=_i, tool_type=None, quality=0, damage=0, stamina_cost=-4, use=-1)
    if _name.startswith(("axe", "pickaxe", "shovel")):
        _p.update(tool_type=TOOL["Axe"] if _name.startswith("axe") else TOOL["PickAxe"] if _name.startswith("pick") else TOOL["Shovel"],
                  quality=1 if _name.endswith("gold") else 0, damage=3 if _name.endswith("gold") else 2)
    if _name == "seed_turnip":
        _p.update(use=1, crop_object=OBJ_ID["turnip"])
    if _name == "sapling_oak":
        _p.update(use=2, sapling=OBJ_ID["oak"])
    if _name == "fence_item":
        _p.update(object=OBJ_ID["fence"])
    if _name in CHARGE:
        _p.update(essence_charge=CHARGE[_name])
    ITEM_PROTOS.append(_p)


class Grid:
    """A location's grid: the arrays and methods of the game's Grid that the GML uses."""

    def __init__(self, engine, loc, size):
        self.engine, self.loc, self.size = engine, loc, size
        n = size * size
        self.struct = S(
            dims=vec(size, size), location_id=loc, dyn_index=None, is_setup=False,
            node_object_id=gml.GArray([None] * n), node_parent=gml.GArray([None] * n),
            node_terrain_kind=gml.GArray([1] * n), node_terrain_ground_kind=gml.GArray([GROUND["Grass"]] * n),
            node_flags=gml.GArray([1] * n), lost_items=gml.GArray(),
            try_node_index_for_cell=self.index, write_node_without_initializing=self.write_raw, write_node=self.write,
            initialize_node_renderer=self.draw)

    def index(self, x, y):
        return y * self.size + x if 0 <= x < self.size and 0 <= y < self.size else None

    def cells(self, oid, x, y):
        """The cells a node occupies: a tree's 6x6 square without its four 2x2 corners."""
        proto = PROTOS[oid]
        if proto.category_id == CAT["Tree"]:
            return [(x + i, y + j) for i in range(6) for j in range(6) if i in (2, 3) or j in (2, 3)]
        return [(x + i, y + j) for i in range(proto.size.x) for j in range(proto.size.y)]

    def write_raw(self, x, y, oid, ctx=None):
        proto = PROTOS[oid]
        cat = proto.category_id
        if cat in EVEN:
            x, y = x // 2 * 2, y // 2 * 2
        cells = self.cells(oid, x, y)
        for cx, cy in cells:
            i = self.index(cx, cy)
            if i is None or self.struct["node_object_id"][i] is not None:
                return None
        if cat == CAT["Grass"] and self.struct["node_terrain_ground_kind"][self.index(x, y)] != GROUND["Grass"]:
            return None
        rng = self.engine.rng
        node = S(object_id=oid, prototype=proto, top_left_x=x, top_left_y=y, renderer=None, last_update=-1)
        if cat == CAT["Crop"]:
            node.update(ctx=ctx or 0, stage=proto.max_stage if (ctx or 0) & CROP["SPAWN_GROWN"] else 0, day_count=0,
                        regrow_cycle=False, managed_timer=None)
        elif cat == CAT["Tree"]:
            node.update(stage=0, day_count=0, hitpoints=proto.hp[0], fruiting_days=0, has_fruit=False,
                        variant_idx=rng.randint(0, 99) / 100.0)
        elif cat in (CAT["Stump"], CAT["Rock"], CAT["Breakable"]):
            node.update(hitpoints=proto.hp, variant_idx=rng.randint(0, 99) / 100.0)
        elif cat == CAT["Grass"]:
            node.update(variant_idx=rng.randint(0, 99) / 100.0, offset_x=rng.randint(-1, 1), offset_y=rng.randint(-1, 1),
                        stunt_growth=rng.random() < 0.2, day_count=0)
        elif cat in (CAT["Bush"], CAT["DigSite"]):
            node.update(day_count=0)
        elif cat == CAT["Furniture"]:
            node.update(cardinal_index=proto.cardinals[ctx or 0])
            if proto.sprinkler is not None:
                node["essence_supply"] = 0
        for cx, cy in cells:
            i = self.index(cx, cy)
            self.struct["node_object_id"][i] = oid
            self.struct["node_parent"][i] = node
        return node

    def write(self, x, y, oid, ctx=None):
        node = self.write_raw(x, y, oid, ctx)
        if node is not None and self.struct["is_setup"]:
            self.draw(node)
        return node

    def draw(self, node):
        node["renderer"] = gml.GInstance(x=node["top_left_x"] * 8, y=node["top_left_y"] * 8)
        self.engine.draws += 1

    def erase(self, node):
        for i, parent in enumerate(self.struct["node_parent"]):
            if parent is node:
                self.struct["node_object_id"][i] = None
                self.struct["node_parent"][i] = None
        node["renderer"] = None

    def nodes(self):
        seen = []
        for parent in self.struct["node_parent"]:
            if parent is not None and not any(parent is s for s in seen):
                seen.append(parent)
        return seen


class Engine:
    """The game objects the GML touches, with the game's rules for the actions it replays."""

    PICK_NOTHING, PICK_ROCK, PICK_DIG, PICK_FURNITURE = 0, 1, 2, 3

    def __init__(self, slot):
        self.slot, self.rng = slot, random.Random(0)
        self.inventory, self.draws, self.stamina, self.xp, self.essence = {}, 0, 0, 0, 0
        self.charging = False
        self.location = 0
        self.grids = [Grid(self, 0, W), Grid(self, 1, TOWN)]
        self.node = None
        self.calls = []
        self.shakes = []        # (kind, trauma) of every node shake the GML asked for
        self.hooks = {}         # MMAPI event name -> the handlers registered with mmapi_on
        self.ari = S(x=0, y=0)  # obj_ari, where the player stands in pixels

    # -- helpers for the tests --
    def put(self, loc, name, x, y, ctx=None, **fields):
        """Write a node, replacing a weed in the way (the saves hold random grass)."""
        g = self.grids[loc]
        for cx, cy in g.cells(OBJ_ID[name], x, y):
            i = g.index(cx, cy)
            blocker = g.struct["node_parent"][i] if i is not None else None
            if blocker is not None and blocker["prototype"].category_id == CAT["Grass"]:
                g.erase(blocker)
        node = g.write_raw(x, y, OBJ_ID[name], ctx)
        assert node is not None, (name, x, y)
        node.update(fields)
        return node

    def remove(self, loc, x, y):
        node = self.at(loc, x, y)
        assert node is not None, (loc, x, y)
        self.grids[loc].erase(node)

    def ground(self, loc, x0, y0, x1, y1, kind):
        g = self.grids[loc].struct
        for y in range(y0, y1):
            for x in range(x0, x1):
                g["node_terrain_ground_kind"][y * g["dims"].x + x] = GROUND[kind]

    def at(self, loc, x, y):
        """The node whose top-left cell is (x, y); a tree's own top-left corner is free, so look two cells on too."""
        g = self.grids[loc]
        for dx in (0, 2):
            i = g.index(x + dx, y)
            n = g.struct["node_parent"][i] if i is not None else None
            if n is not None and n["top_left_x"] == x and n["top_left_y"] == y:
                return n
        return None

    def enter(self, loc):
        self.location = loc
        for i, g in enumerate(self.grids):
            g.struct["is_setup"] = i == loc
        b = self.node.interp.builtins
        b["CURRENT_LOCATION_ID"] = loc
        b["GRID"] = self.grids[loc].struct
        for n in self.grids[loc].nodes():     # the room's renderers are created as the player arrives
            if n["renderer"] is None:
                self.grids[loc].draw(n)

    def item(self, name):
        return S(item_id=ITEM_ID[name], prototype=ITEM_PROTOS[ITEM_ID[name]])

    def give(self, item_id, count=1):
        name = ITEMS[item_id]
        self.inventory[name] = self.inventory.get(name, 0) + count

    # -- the engine functions the GML calls --
    def can_interact(self, node):
        cat = node["prototype"].category_id
        if cat == CAT["Crop"]:
            if node["ctx"] & CROP["NO_HARVEST"] or (node["ctx"] & CROP["MANAGED"] and node["managed_timer"] is not None):
                return False
            return node["stage"] == node["prototype"].max_stage
        if cat == CAT["Bush"]:
            return node["day_count"] >= node["prototype"].regrow_days
        if cat == CAT["Tree"]:
            return node["stage"] > 1
        return False

    def interact(self, node):
        claimed = self.node.interp.call("mistrimulti_farm_interact", node)   # the object.interact override
        if claimed is not None:
            return claimed
        if not self.can_interact(node):
            return False
        proto, cat = node["prototype"], node["prototype"].category_id
        grid = self.grids[self.location]
        if cat == CAT["Crop"]:
            self.give(proto.harvest, proto.count)
            destroy = not (node["ctx"] & CROP["MANAGED"])
            if proto.post_harvest_day_to_stage is not None:
                node["regrow_cycle"], node["day_count"], node["stage"] = True, 0, proto.post_harvest_day_to_stage["get"](0)
                destroy = False
            if node["ctx"] & CROP["FORAGEABLE"]:
                destroy = True
            if destroy:
                grid.erase(node)
        elif cat == CAT["Bush"]:
            self.give(proto.harvest, proto.count)
            node["day_count"] = 0
        elif cat == CAT["Tree"] and node["has_fruit"]:
            self.give(ITEM_ID["fruit"], 2)
            node["has_fruit"], node["fruiting_days"] = False, 0
        return True

    def chop_node(self, grid, x, y, item, modifier, doppel):
        g = self.grids[grid["location_id"]]
        i = g.index(x, y)
        if grid["node_object_id"][i] is None:
            return False
        node = grid["node_parent"][i]
        cat = node["prototype"].category_id
        if cat == CAT["Tree"]:
            if x not in (node["top_left_x"] + 2, node["top_left_x"] + 3) or y not in (node["top_left_y"] + 2, node["top_left_y"] + 3):
                return None
            if item.quality + modifier < node["prototype"].minimum_quality:
                return None
            node["hitpoints"] -= min(item.damage + modifier, node["hitpoints"])
            if node["hitpoints"] <= 0:
                self.give(ITEM_ID["wood"], 2)
                if node["stage"] > 1:
                    variant, sx, sy, stump = node["variant_idx"], node["top_left_x"] + 2, node["top_left_y"] + 3, node["prototype"].stump_id
                    g.erase(node)
                    g.write(sx, sy, stump)["variant_idx"] = variant
                else:
                    g.erase(node)
            return True
        if cat == CAT["Stump"]:
            if item.quality + modifier < node["prototype"].minimum_quality:
                return None
            node["hitpoints"] -= min(item.damage + modifier, node["hitpoints"])
            if node["hitpoints"] <= 0:
                self.give(ITEM_ID["wood"], 1)
                g.erase(node)
            return True
        return False

    def pick_node(self, grid, x, y, item, modifier, effect, doppel):
        g = self.grids[grid["location_id"]]
        node = None
        for xx in range(2):
            for yy in range(2):
                i = g.index(x + xx, y + yy)
                if node is None and i is not None and grid["node_object_id"][i] is not None:
                    node = grid["node_parent"][i]
        if node is None:
            return self.PICK_NOTHING
        if node["prototype"].category_id == CAT["Rock"]:
            if item.quality == 5 or item.quality + modifier >= node["prototype"].minimum_quality:
                node["hitpoints"] -= min(item.damage + modifier, node["hitpoints"])
                if node["hitpoints"] <= 0:
                    self.give(ITEM_ID["ore_item"] if node["object_id"] == OBJ_ID["ore"] else ITEM_ID["stone_item"], 2)
                    g.erase(node)
                return self.PICK_ROCK
            return self.PICK_NOTHING
        if node["object_id"] == OBJ_ID["dig_site"]:
            self.dig(g, node)
            return self.PICK_DIG
        return self.PICK_NOTHING

    def dig(self, g, node):
        x, y = node["top_left_x"], node["top_left_y"]
        self.give(ITEM_ID["artifact"], 1)
        g.erase(node)
        g.write(x, y, OBJ_ID["dig_site_destroyed"])

    def shovel_node(self, grid, x, y, doppel):
        g = self.grids[grid["location_id"]]
        i = g.index(x // 2 * 2, y // 2 * 2)
        if i is not None and grid["node_object_id"][i] == OBJ_ID["dig_site"]:
            self.dig(g, grid["node_parent"][i])
            return 2 | 4
        return 0

    def builtins(self):
        e = self
        b = {
            "GRIDS": gml.GArray([g.struct for g in self.grids]), "GRID": self.grids[0].struct, "CURRENT_LOCATION_ID": 0,
            "LocationId": S(Farm=0, Town=1, Dungeon=2, LEN=3, SmallGreenhouse=40, LargeGreenhouse=41),   # no greenhouse here
            "LOCATIONS": gml.GArray([S(forageables=0, dig_sites=0, serializable=True), S(forageables=3, dig_sites=1, serializable=True),
                                  S(forageables=2, dig_sites=0, serializable=True)]),
            "location_id_to_string": lambda i: ["farm", "town"][i],
            "ObjectCategory": S(CAT), "ObjectId": S(DigSite=OBJ_ID["dig_site"], DigSiteDestroyed=OBJ_ID["dig_site_destroyed"],
                                                    GrassSmall=OBJ_ID["grass_small"], GrassMedium=OBJ_ID["grass_medium"],
                                                    GrassLarge=OBJ_ID["grass_large"]),
            "Spell": S(SPELL), "CALENDAR": S(season=lambda: 0), "tree_node_new_day": self.tree_node_new_day,
            "obj_ari": "obj_ari", "instance_find": lambda obj, n: e.ari,
            "NODE_PROTOTYPES": PROTOS, "ITEM_PROTOTYPES": ITEM_PROTOS, "ToolType": S(TOOL), "QualityId": S(LEN=6),
            "TerrainKind": S(Ground=1), "GroundKind": S(GROUND), "TileFlag": S(Placeable=1),
            "CropFlag": S(CROP), "ItemId": S(LEN=len(ITEMS)), "ItemUse": S(PlantSeed=1, PlantSapling=2),
            "PickResult": S(Nothing=0, Rock=1, DigSite=2, Furniture=3), "ShovelResult": S(GIVE_ESSENCE=2, GAIN_DIG_SITE_EXPERIENCE=4),
            "Skill": S(Archaeology=3), "XpValue": S(break_dig_spot=5),
            "InputId": S(UseToolCharged=7), "INPUT": S(check=lambda i: e.charging),
            "RangePattern": S(One=0, OneByThree=1), "quality_to_range_pattern": lambda q: 0 if q == 0 else 1,
            "ARI": S(give_item=lambda item, count=1: e.give(item, count),
                     gain_essence=lambda amount, x, y: setattr(e, "essence", e.essence + amount),
                     modify_stamina=lambda amount: setattr(e, "stamina", e.stamina + amount),
                     gain_xp=lambda skill, xp: setattr(e, "xp", e.xp + xp)),
            "object_id_to_object_category": lambda i: None if i is None else PROTOS[i].category_id,
            "object_id_to_string": lambda i: OBJECTS[i][0],
            "try_string_to_object_id": lambda s: OBJ_ID.get(s),
            "item_id_to_string": lambda i: ITEMS[i], "try_string_to_item_id": lambda s: ITEM_ID.get(s),
            "find_item_prototype": lambda oid: next((p for p in ITEM_PROTOS if p.get("object") == oid), None),
            "erase_object_node_by_parent": lambda grid, node: e.grids[grid["location_id"]].erase(node),
            "erase_object_renderer": lambda node: node.__setitem__("renderer", None),
            "set_collision_on_node": lambda *a: None,
            # NodeRendererUtils.gml: the shake of a node's renderer; the fx tables of Chop.gml / Pick.gml (values are made up)
            "traumatize": lambda r, amount: e.shakes.append(("t", amount)),
            "rot_traumatize": lambda r, amount: e.shakes.append(("rot", amount)),
            "fiddle_get": lambda key: FX[key],
            "can_interact": self.can_interact, "interact": self.interact,
            "chop_node": self.chop_node, "pick_node": self.pick_node, "shovel_node": self.shovel_node,
            "has_flag": lambda v, f: (v & f) == f, "instance_exists": lambda v: v is not None,
            "List": lambda: (lambda items: S(count=lambda: len(items), get=lambda i: items[i], push=items.append))([]),
            "point_distance": lambda a, b, c, d: ((a - c) ** 2 + (b - d) ** 2) ** 0.5,
            "abs": abs, "round": lambda v: int(v + 0.5) if v >= 0 else -int(-v + 0.5), "clamp": lambda v, lo, hi: max(lo, min(hi, v)),
            "mmapi_filter": lambda *a: None, "mmapi_override": lambda *a: None,
            "mmapi_on": lambda hook, fn: e.hooks.setdefault(hook, []).append(fn),
            # The farm has no buildings with an inside here (tests/test_buildings.py adds them).
            "DYNAMIC_GRIDS": S(get=lambda i: None, count=lambda: 0), "get_buildings": lambda: S(count=lambda: 0, get=lambda i: None),
        }
        return b

    def doppel(self):
        return S(resolve=lambda: self.calls.append("resolve"))

    def wilt_crops(self, season):
        """Grid.gml wilt_crops (new_season, inside new_day): a farm crop that does not grow in the new season wilts; a ripe one
        (can_interact) first drops its harvest, kept as the farm's lost items when the player is elsewhere (asleep at home)."""
        g = self.grids[0]
        for node in g.nodes():
            proto = node["prototype"]
            if proto.category_id != CAT["Crop"] or proto.seasons[season]:
                continue
            x, y, stage = node["top_left_x"], node["top_left_y"], node["stage"]
            if self.can_interact(node):
                g.struct["lost_items"].append(S(x=x * 8 + 4, y=y * 8 + 4, items=gml.GArray([proto.harvest] * proto.count)))
            g.erase(node)
            if stage != 0:
                g.write(x, y, OBJ_ID["wilted_plant"])

    def tree_node_new_day(self, grid, node):
        """Trees.gml: a day more, the stage of that day and its hitpoints (max_hitpoints.get(stage))."""
        node["day_count"] += 1
        stage = node["prototype"].day_to_stage["try_get"](node["day_count"])
        if stage is not None:
            node["stage"] = stage
        node["hitpoints"] = node["prototype"].max_hitpoints["get"](node["stage"])

    # -- the Growth spell in the caster's own game --
    def cast_growth(self):
        """cast_spell(Spell.Growth) in Spells.gml once its chained stages are done (level_up_crop, level_up_grass,
        level_up_tree, level_up_bush): the 6x6 cells around the caster, each node once; a tree only through the cell
        three to the right of and below its top-left corner. Then the MMAPI's spells.cast_done event."""
        g = self.grids[self.location]
        x0, y0 = int(self.ari.x) // 16 * 16 // 8, int(self.ari.y) // 16 * 16 // 8
        done = []
        for xx in range(x0 - 2, x0 + 4):
            for yy in range(y0 - 2, y0 + 4):
                i = g.index(xx, yy)
                if i is None:
                    return              # the game stops the whole spell here (and the event does not fire)
                node = g.struct["node_parent"][i]
                if node is None or any(node is d for d in done):
                    continue
                proto = node["prototype"]
                cat = proto.category_id
                if cat == CAT["Crop"]:
                    done.append(node)
                    days = proto.post_harvest_day_to_stage if node["regrow_cycle"] else proto.day_to_stage
                    top = days["last"]()
                    if node["stage"] != top:
                        node["day_count"], node["stage"] = days["find_lazy"](top), top
                    if node["ctx"] & CROP["MANAGED"]:
                        node["managed_timer"] = None
                elif cat == CAT["Grass"]:
                    done.append(node)
                    x, y = node["top_left_x"], node["top_left_y"]
                    keep = {k: node[k] for k in ("variant_idx", "stunt_growth", "offset_x", "offset_y")}
                    g.erase(node)
                    tall = g.write_raw(x, y, OBJ_ID["grass_large"])
                    tall.update(keep)
                    done.append(tall)
                elif cat == CAT["Tree"] and xx == node["top_left_x"] + 3 and yy == node["top_left_y"] + 3:
                    done.append(node)
                    if node["stage"] == proto.day_to_stage["last"]():
                        if not node["has_fruit"]:
                            node["has_fruit"], node["fruiting_days"] = True, 0
                    else:
                        node["day_count"] = proto.day_to_stage["find_lazy"](node["stage"] + 1)
                        node["stage"] += 1
                        self.tree_node_new_day(g.struct, node)
                elif cat == CAT["Bush"]:
                    done.append(node)
                    node["day_count"] = max(node["day_count"], proto.regrow_days)
        for fn in self.hooks.get("spells.cast_done", []):
            fn(SPELL["Growth"])

    # -- the game's daily growth, run by whichever game executes it --
    def new_day(self):
        rng = self.rng
        for g in self.grids:
            for node in g.nodes():
                cat = node["prototype"].category_id
                if cat == CAT["Crop"]:
                    top = node["prototype"].max_stage
                    node["day_count"] += 1
                    if node["stage"] < top:
                        node["stage"] += 1
                    elif node["regrow_cycle"] and node["stage"] == top - 1:
                        node["stage"] = top
                elif cat == CAT["Tree"]:
                    node["day_count"] += 1
                    node["stage"] = min(4, node["day_count"] // 2)
                    node["hitpoints"] = node["prototype"].hp[node["stage"]]
                elif cat in (CAT["Bush"], CAT["DigSite"], CAT["Grass"]):
                    node["day_count"] += 1
                    if cat == CAT["Grass"] and node["object_id"] == OBJ_ID["grass_small"] and rng.random() < 0.4:
                        x, y, v = node["top_left_x"], node["top_left_y"], node["variant_idx"]
                        g.erase(node)
                        g.write_raw(x, y, OBJ_ID["grass_medium"])["variant_idx"] = v
            for _ in range(6):   # spawns: random grass and a forageable
                g.write(rng.randrange(g.size), rng.randrange(g.size), OBJ_ID["grass_small"])
            g.write(rng.randrange(g.size // 2) * 2, rng.randrange(g.size // 2) * 2, OBJ_ID["mushroom"], CROP["FORAGEABLE"] | CROP["SPAWN_GROWN"])


class FarmNode(GmlNode):
    extra_files = ("MistriMultiBuildings.gml", "MistriMultiFarm.gml")

    def builtins(self):
        self.engine = Engine(self.slot)
        return self.engine.builtins()

    def setup(self):
        self.engine.node = self
        self.rt["enabled"] = True
        self.interp.functions["mistrimulti_farm_new_doppel"] = self.engine.doppel   # `new TangoDoppel()` is engine-only


class Driver:
    """What MistriMultiBoot.gml does for this feature each bridge tick, and the peer fields it validates."""

    def __init__(self, game):
        self.game, self.node = game, game.node
        self.room, self.x, self.y = "farm:undefined", 128, 128
        self.node.interp.call("mistrimulti_farm_register_events")

    def frame(self):
        return {"room": self.room, "x": self.x, "y": self.y}

    def tick(self, now):
        self.node.call("mistrimulti_farm_tick")


def populate(e):
    """The farm and town as one save would hold them (cell coordinates are the node's top-left cell)."""
    e.ground(0, 2, 6, 13, 13, "Soil")
    e.put(0, "turnip", 2, 6, stage=4, day_count=4)
    e.put(0, "turnip", 4, 6, stage=2, day_count=2)
    e.put(0, "strawberry", 6, 6, stage=4, day_count=4)
    e.put(0, "mushroom", 18, 10, ctx=CROP["FORAGEABLE"], stage=1)
    e.put(0, "oak", 2, 14, stage=4, day_count=8, hitpoints=8, has_fruit=True)     # trunk cells x 4..5, y 16..17
    e.put(0, "oak", 12, 14, stage=0)
    e.put(0, "stone", 16, 2, hitpoints=6)
    e.put(0, "ore", 16, 6, hitpoints=8)
    e.put(0, "oak_stump", 8, 16)
    e.put(0, "berry_bush", 12, 0, day_count=3)
    e.put(0, "dig_site", 0, 16)
    e.put(0, "fence", 8, 0, cardinal_index=0)
    e.put(0, "sprinkler", 10, 0, cardinal_index=0)
    e.put(0, "chest", 6, 0, cardinal_index=0)
    e.put(0, "house", 0, 0)
    r = random.Random(5)
    for _ in range(30):            # weeds along the north and south edges, away from where the tests plant
        e.grids[0].write_raw(r.randrange(W), r.choice([3, 4, 5, 18, 19]), OBJ_ID["grass_small"])
    e.put(1, "mushroom", 4, 4, ctx=CROP["FORAGEABLE"], stage=1)
    e.put(1, "stone", 6, 6, hitpoints=6)
    e.put(1, "dig_site", 0, 0)
    e.put(1, "oak_stump", 6, 2)


def view(game):
    """Every synchronised node of every location: (location, x, y) -> (object, GML signature)."""
    node, out = game.node, {}
    for g in node.engine.grids:
        for n in g.nodes():
            cat = n["prototype"].category_id
            if cat == CAT["Building"] or (cat == CAT["Furniture"] and not (n["prototype"].fence or n["prototype"].sprinkler is not None)):
                continue
            out[(g.loc, n["top_left_x"], n["top_left_y"])] = (OBJECTS[n["object_id"]][0], node.call("mistrimulti_farm_signature", n))
    return out


def setup_world(seed, guests=2, **faults):
    world = World(seed, {i: FarmNode for i in range(guests + 1)}, **faults)
    for game in world.games.values():
        game.feature = Driver(game)
        populate(game.node.engine)
        game.node.engine.rng = random.Random(1000 + game.slot)
        game.node.engine.enter(0)
    return world


def assert_same(world, what):
    host = view(world.games[0])
    for slot, game in world.games.items():
        if slot == 0:
            continue
        guest = view(game)
        diff = sorted(set(host) ^ set(guest)) + sorted(k for k in host if k in guest and host[k] != guest[k])
        assert not diff, f"{what}: game {slot} differs from the host at {diff[:6]} ({len(diff)} nodes)"


def assert_clean(world):
    for game in world.games.values():
        debug = game.node.call("mistrimulti_events_debug")
        farm = game.node.rt["farm"]
        assert debug["errors"] == 0 and debug["backlog"] == 0, (game.slot, debug, game.warnings[:3])
        assert farm["errors"] == 0, (game.slot, farm["errors"], game.warnings[:3])
        assert len(farm["pending_keys"]) == 0, (game.slot, "unpublished changes left over")


def place(game, x, y):
    """Where the player stands, in cells."""
    game.feature.x, game.feature.y = x * 8 + 4, y * 8 + 4


def swing(game, tool, cells, pattern=0, charged=False):
    """What the Tool state does: filter the targets, then call the tool's function for every cell left.
    Returns the number of cells the hook took out of the swing."""
    e = game.node.engine
    e.charging = charged
    item = e.item(tool)
    targets = [vec(x, y) for x, y in cells]
    lst = S(count=lambda: len(targets), get=lambda i: targets[i], push=targets.append)
    out = game.node.call("mistrimulti_farm_tool_targets", lst,
                         S(item=item, range_pattern=pattern, x=cells[0][0], y=cells[0][1], cardinal=0))
    kept = targets if out is None else [out["get"](i) for i in range(out["count"]())]
    grid = e.grids[e.location].struct
    for cell in kept:
        proto = item.prototype
        modifier = 0 if pattern == 0 else -1
        if proto.tool_type == TOOL["Axe"]:
            e.chop_node(grid, cell.x, cell.y, proto, modifier, None)
        elif proto.tool_type == TOOL["PickAxe"]:
            e.pick_node(grid, cell.x, cell.y, proto, modifier, None, None)
        else:
            e.shovel_node(grid, cell.x, cell.y, None)
    return len(targets) - len(kept)


def next_swing(world, game):
    """Time passes between two swings, so the second is a new one and not the first still in progress."""
    world.run(1500)
    game.node.rt["ticks"] += 200


# ---- scenarios --------------------------------------------------------------------------------------------------------

class Int64(int):
    """The game's enum constants are int64, which is_real does not accept (see MistriMultiFishTrap.gml)."""


def int64_types(node):
    node.interp.builtins["is_real"] = lambda v: isinstance(v, (int, float)) and not isinstance(v, (bool, Int64))
    node.interp.builtins["typeof"] = lambda v: "int64" if isinstance(v, Int64) else gml.gml_type(v)
    node.interp.builtins["real"] = float


def test_int64_enums():
    """LocationId.Farm and the CropFlag bits of a spawned forageable are int64 in the game: the farm must still be
    scanned, and a forageable's flags must reach the guests (else a guest harvests it as a planted crop)."""
    world = setup_world(42)
    games = [world.games[i].node for i in range(3)]
    for g in games:
        int64_types(g)
        g.interp.builtins["LocationId"]["Farm"] = Int64(0)
    host, g1, g2 = games
    world.run(5000)
    host.engine.put(0, "mushroom", 14, 2, ctx=Int64(CROP["FORAGEABLE"] | CROP["SPAWN_GROWN"]), stage=1)
    world.run(4000)
    for g in (g1, g2):
        node = g.engine.at(0, 14, 2)
        assert node is not None, "the host's new farm forageable never arrived"
        assert node["ctx"] == CROP["FORAGEABLE"] | CROP["SPAWN_GROWN"], ("forageable flags lost", node["ctx"])
    print("PASS: the game's int64 enum values do not stop the farm sync or strip a forageable's flags")


def test_shake_keeps_ripening():
    """Shaking a grown tree with no fruit does not restart its ripening (tree_attempt_drop_fruit only resets on fruit)."""
    world = setup_world(43)
    host, g1, g2 = (world.games[i].node for i in range(3))
    world.run(5000)
    host.engine.at(0, 2, 14).update(has_fruit=False, fruiting_days=2)
    world.run(4000)
    g1.engine.interact(g1.engine.at(0, 2, 14))
    world.run(4000)
    for g in (host, g1, g2):
        assert g.engine.at(0, 2, 14)["fruiting_days"] == 2, (g.slot, g.engine.at(0, 2, 14)["fruiting_days"])
    print("PASS: a guest shaking a bare fruit tree leaves its ripening alone")


def test_reset_locations_are_synced():
    """The Dragonsworn Glade has forageables = 0 and dig_sites = 0, but its flowers and bushes are respawned every night
    (reset_every_night), so it must be synchronised like any other room that grows things."""
    world = setup_world(44)
    host = world.games[0].node
    host.interp.builtins["LocationId"]["LEN"] = 5
    host.interp.builtins["LOCATIONS"] = gml.GArray([
        S(forageables=0, dig_sites=0, serializable=True), S(forageables=3, dig_sites=1, serializable=True),
        S(), S(forageables=0, dig_sites=0, serializable=True, reset_every_night=True),
        S(forageables=0, dig_sites=0, serializable=True, reset_every_night=False)])
    f = host.call("mistrimulti_farm_state")
    f["ids"] = None
    ids = [int(i) for i in host.call("mistrimulti_farm_location_ids", f)]
    assert ids == [0, 1, 3], ids
    print("PASS: a room whose objects are respawned nightly is synchronised")


def test_glade_one_yield():
    """A managed flower in a room with no forageables or dig sites (the Glade's temple flowers, spawned MANAGED |
    SPAWN_GROWN by spawn_priority_object): two guests picking it get one flower between them."""
    world = setup_world(45, guests=2)
    games = [world.games[i] for i in range(3)]
    for game in games:
        game.node.interp.builtins["LOCATIONS"][1] = S(forageables=0, dig_sites=0, serializable=True, reset_every_night=True)
        game.node.engine.put(1, "mushroom", 8, 8, ctx=CROP["MANAGED"] | CROP["SPAWN_GROWN"], stage=1)
        game.node.engine.enter(1)
        game.feature.room, game.feature.x, game.feature.y = "town:undefined", 40, 40
    world.run(6000)
    for game in games[1:]:
        e = game.node.engine
        e.interact(e.at(1, 8, 8))
    world.run(6000)
    got = [g.node.engine.inventory.get("mushroom", 0) for g in games]
    assert sum(got) == 1, got
    print("PASS: a flower in a room that only respawns nightly is picked once")


def test_join_snapshot():
    world = setup_world(31, loss=0.05, dup=0.03, jitter=40)
    host, g1, g2 = (world.games[i].node for i in range(3))
    # The guests loaded an older save: stale growth, a felled tree, an extra weed, a missing rock, a changed fence.
    e = g1.engine
    e.at(0, 2, 6)["stage"] = 1
    e.remove(0, 2, 14)
    e.put(0, "grass_small", 19, 19)
    e.remove(0, 16, 2)
    e.at(0, 8, 0)["cardinal_index"] = 1
    e = g2.engine
    e.remove(1, 4, 4)
    e.put(1, "stone", 8, 0)
    e.put(0, "chest", 14, 0)           # not ours: must survive untouched
    # The host has moved on since: it harvested, and a new weed grew.
    host.engine.at(0, 4, 6)["stage"] = 3
    host.engine.put(0, "grass_medium", 18, 18)
    world.run(12000)
    assert_same(world, "join snapshot")
    assert g2.engine.at(0, 14, 0) is not None, "a chest the farm sync does not own was removed"
    assert list(host.rt["farm"]["ids"]) == [0, 1], "the farm and the town are synchronised, the mines (id 2) are not"
    digests = [[loc["digest"] for loc in game.node.call("mistrimulti_farm_debug")["locs"]] for game in world.games.values()]
    assert digests[0] == digests[1] == digests[2] and all(d != 0 for d in digests[0]), digests   # what the debug function shows
    assert_clean(world)
    print("PASS: join: stale saves converge by digests and chunks (changed, missing and extra nodes, two locations), "
          "unrelated objects untouched")


def test_host_changes():
    world = setup_world(32, loss=0.08, dup=0.05, jitter=60)
    host = world.games[0].node
    world.run(6000)
    assert_same(world, "initial")
    e = host.engine
    # The host's own play, using the game's own code paths: nothing special for the sync to hook.
    assert e.interact(e.at(0, 2, 6)) is True and e.inventory == {"turnip": 1}
    e.remove(0, 8, 16)
    e.put(0, "turnip", 8, 8, stage=0)
    e.remove(0, 8, 0)
    world.run(5000)
    assert_same(world, "host changes")
    # The daily growth ran in the host: crops, trees, bushes, new weeds and forageables follow. The guests ran
    # their own, different, growth too (they may or may not have gone through the sleep sequence).
    e.new_day()
    host.call("mistrimulti_farm_new_day", S(total_days=2))
    for game in list(world.games.values())[1:]:
        game.node.engine.new_day()
        game.node.call("mistrimulti_farm_new_day", S(total_days=2))
    world.run(15000)
    assert_same(world, "day change")
    assert_clean(world)
    print("PASS: host changes (harvest, removal, planting, daily growth and spawns) reach every guest; "
          "the guests' own growth is overwritten")


def test_guest_harvest():
    world = setup_world(33, guests=3, loss=0.1, dup=0.2, jitter=50)
    host, g1, g2, g3 = (world.games[i].node for i in range(4))
    world.run(5000)
    assert_same(world, "initial")
    for i in (1, 2, 3):
        place(world.games[i], 4, 8)
    # Two guests press harvest on the same ripe turnip before either hears the other's result.
    for guest in (g1, g2):
        assert guest.engine.interact(guest.engine.at(0, 2, 6)) is True    # claimed by the hook: nothing happens yet
        assert guest.engine.inventory == {} and guest.engine.at(0, 2, 6) is not None
    world.run(5000)
    got = sorted(g.engine.inventory.get("turnip", 0) for g in (g1, g2))
    assert got == [0, 1], got                      # exactly one produce, in the harvester's own inventory
    assert host.engine.inventory == {} and g3.engine.inventory == {}
    # The engine's own harvest (which removed the crop) is not mistaken for a hand-made removal: one request each.
    assert [g.rt["ev"]["next_request"] for g in (g1, g2)] == [2, 2], [g.rt["ev"]["next_request"] for g in (g1, g2)]
    assert host.engine.at(0, 2, 6) is None and g3.engine.at(0, 2, 6) is None
    assert_same(world, "after the harvest")
    # A regrowing crop stays and starts over; pressing again at once does nothing more.
    assert g3.engine.interact(g3.engine.at(0, 6, 6)) is True
    world.run(3000)
    assert g3.engine.inventory == {"strawberry": 2}, g3.engine.inventory
    berry = host.engine.at(0, 6, 6)
    assert berry["stage"] == 3 and berry["regrow_cycle"] is True and g1.engine.at(0, 6, 6)["stage"] == 3
    assert g3.engine.interact(g3.engine.at(0, 6, 6)) is False            # not ripe here either: the engine's own answer
    world.run(2000)
    assert g3.engine.inventory == {"strawberry": 2}
    # Bush, fruit tree and a forageable.
    place(world.games[1], 12, 2)
    assert g1.engine.interact(g1.engine.at(0, 12, 0)) is True
    place(world.games[2], 4, 18)
    assert g2.engine.interact(g2.engine.at(0, 2, 14)) is True
    world.run(4000)
    assert g1.engine.inventory.get("berry") == 3 and g2.engine.inventory.get("fruit") == 2
    assert host.engine.at(0, 2, 14)["has_fruit"] is False and host.engine.at(0, 12, 0)["day_count"] == 0
    assert_same(world, "bush and tree")
    # A guest that is far away is refused and corrected: no produce, and nothing changes on the host.
    place(world.games[3], 19, 19)
    host.engine.at(0, 6, 6)["stage"] = 4          # ripe again on the host, and the guests hear of it
    world.run(3000)
    assert g3.engine.interact(g3.engine.at(0, 6, 6)) is True
    world.run(3000)
    assert g3.engine.inventory == {"strawberry": 2} and host.engine.at(0, 6, 6)["stage"] == 4
    assert_same(world, "refused harvest")
    assert_clean(world)
    print("PASS: guest harvests: one produce for two racing guests, regrowing crop, bush and fruit tree, "
          "all in the harvester's own inventory; out-of-reach refused")


def test_harvest_after_leaving():
    # The answer can take seconds (a lost connection): a guest who walked off meanwhile still gets the yield.
    world = setup_world(35)
    host, g1 = world.games[0].node, world.games[1].node
    world.run(5000)
    place(world.games[1], 4, 18)
    assert g1.engine.interact(g1.engine.at(0, 2, 14)) is True      # the ripe fruit tree
    for _ in range(500):                                          # the host picks, the answer is still on its way
        if host.engine.at(0, 2, 14)["has_fruit"] is False:
            break
        world.run(10)
    assert host.engine.at(0, 2, 14)["has_fruit"] is False and g1.engine.inventory == {}
    g1.engine.enter(1)
    world.games[1].feature.room = "town:undefined"
    world.run(5000)
    assert g1.engine.inventory == {"fruit": 2}, g1.engine.inventory
    assert_clean(world)
    print("PASS: a harvest answered after the guest left the room still gives the yield, fruit trees included")


def test_guest_tools():
    world = setup_world(34, loss=0.06, dup=0.04, jitter=50)
    host, g1, g2 = (world.games[i].node for i in range(3))
    world.run(5000)
    place(world.games[1], 5, 19)
    # The oak (hp 8, trunk cells x 4..5, y 16..17): the swing never hits it locally; the host answers; the chop
    # then runs in the swinger's own game.
    tree = g1.engine.at(0, 2, 14)
    assert swing(world.games[1], "axe", [(4, 16)]) == 1
    assert tree["hitpoints"] == 8, "the swing hit the tree locally before the host agreed"
    world.run(3000)
    assert host.engine.at(0, 2, 14)["hitpoints"] == 6 and g1.engine.at(0, 2, 14)["hitpoints"] == 6 and g2.engine.at(0, 2, 14)["hitpoints"] == 6
    assert g1.engine.stamina == -4 and g1.engine.essence == 1
    assert swing(world.games[1], "axe", [(2, 15)]) == 0          # not the trunk: left to the engine
    for _ in range(3):
        next_swing(world, world.games[1])
        swing(world.games[1], "axe", [(5, 17)])
    world.run(3000)
    assert host.engine.at(0, 2, 14) is None and g2.engine.at(0, 2, 14) is None and g1.engine.at(0, 2, 14) is None
    stumps = [(n["top_left_x"], n["top_left_y"]) for n in host.engine.grids[0].nodes() if n["object_id"] == OBJ_ID["oak_stump"]]
    assert (4, 16) in stumps, stumps       # the stump the felled oak leaves, at its trunk
    assert g1.engine.inventory.get("wood", 0) == 2 and host.engine.inventory == {} and g2.engine.inventory == {}
    assert_same(world, "felled tree")
    # Ore needs the good pickaxe; the plain one is refused by the host.
    place(world.games[1], 17, 9)
    swing(world.games[1], "pickaxe", [(16, 6)])
    world.run(3000)
    assert host.engine.at(0, 16, 6)["hitpoints"] == 8 and g1.engine.inventory.get("ore_item", 0) == 0
    for _ in range(3):
        next_swing(world, world.games[1])
        swing(world.games[1], "pickaxe_gold", [(16, 6)])
    world.run(3000)
    assert host.engine.at(0, 16, 6) is None and g1.engine.at(0, 16, 6) is None and g1.engine.inventory.get("ore_item") == 2
    assert_same(world, "ore")
    # Dig site by shovel, by the other guest.
    place(world.games[2], 2, 18)
    swing(world.games[2], "shovel", [(0, 16)])
    world.run(3000)
    assert g2.engine.inventory.get("artifact") == 1 and g2.engine.xp == 5 and host.engine.inventory == {}
    assert host.engine.at(0, 0, 16)["object_id"] == OBJ_ID["dig_site_destroyed"] and g1.engine.at(0, 0, 16)["object_id"] == OBJ_ID["dig_site_destroyed"]
    # A swing from far away changes nothing; a swing still being charged asks for nothing.
    place(world.games[1], 19, 0)
    swing(world.games[1], "axe", [(14, 16)])
    world.run(3000)
    assert host.engine.at(0, 12, 14)["hitpoints"] == g1.engine.at(0, 12, 14)["hitpoints"]
    place(world.games[1], 13, 16)
    swing(world.games[1], "pickaxe_gold", [(16, 2)], pattern=1, charged=True)
    assert len(g1.rt["farm"]["swing"]) == 0   # nothing asked while the charge button is held
    world.run(2000)
    assert host.engine.at(0, 16, 2) is not None
    assert_same(world, "after refused swings")
    assert_clean(world)
    print("PASS: guest tools: axe, pickaxe and shovel are decided by the host, the yield goes to the swinger, "
          "bad tool / reach / charging refused")


def test_hit_shake():
    world = setup_world(41, loss=0.04, jitter=40)
    host, g1, g2 = (world.games[i].node for i in range(3))
    world.run(5000)
    place(world.games[1], 5, 19)
    # A guest's axe on the oak (stage 4, hp 8 -> 6): the host's and the other guest's copies shake with the table of the
    # oak's stage; the swinger's own game does it in chop_node (here a stub), and nobody gets items or stamina.
    swing(world.games[1], "axe", [(4, 16)])
    world.run(3000)
    assert host.engine.at(0, 2, 14)["hitpoints"] == 6
    assert host.engine.shakes == [("rot", 0.5)] and g2.engine.shakes == [("rot", 0.5)], (host.engine.shakes, g2.engine.shakes)
    assert g1.engine.shakes == [], "the swinger's copy must not shake twice"
    assert host.engine.inventory == {} and g2.engine.inventory == {} and g2.engine.stamina == 0
    # The same hit again on a stump (hp 4 -> 2) and a rock (hp 8 -> 5): the plain shake of each table.
    place(world.games[1], 9, 19)
    swing(world.games[1], "axe", [(8, 16)])
    place(world.games[1], 17, 9)
    swing(world.games[1], "pickaxe_gold", [(16, 6)])
    world.run(3000)
    assert host.engine.at(0, 8, 16)["hitpoints"] == 2 and host.engine.at(0, 16, 6)["hitpoints"] == 5
    assert host.engine.shakes == [("rot", 0.5), ("t", 0.7), ("t", 0.9)], host.engine.shakes
    assert g2.engine.shakes == host.engine.shakes, g2.engine.shakes
    # The blow that fells or breaks the node removes it without a shake (and without an item on the others).
    before = (len(host.engine.shakes), len(g2.engine.shakes))
    for _ in range(3):
        next_swing(world, world.games[1])
        place(world.games[1], 5, 19)
        swing(world.games[1], "axe", [(4, 16)])
    world.run(3000)
    assert host.engine.at(0, 2, 14) is None and g2.engine.at(0, 2, 14) is None
    assert len(host.engine.shakes) == before[0] + 2 and len(g2.engine.shakes) == before[1] + 2, "only the non-lethal hits shake"
    assert host.engine.inventory == {} and g2.engine.inventory == {}
    # A guest standing in the town has no renderer for the farm's nodes: nothing to shake there.
    g2.engine.enter(1)
    n = len(g2.engine.shakes)
    place(world.games[1], 17, 9)
    next_swing(world, world.games[1])
    swing(world.games[1], "pickaxe_gold", [(16, 6)])
    world.run(3000)
    assert host.engine.at(0, 16, 6)["hitpoints"] == 2 and len(g2.engine.shakes) == n
    # A late joiner's snapshot of damaged nodes does not shake them.
    g2.engine.enter(0)
    g1.engine.shakes.clear()
    for loc in (0, 1):
        old = g1.engine.grids[loc]
        for node in old.nodes():
            old.erase(node)
    populate(g1.engine)
    g1.engine.enter(0)
    g1.call("mistrimulti_events_reset")
    world.run(12000)
    assert g1.engine.at(0, 16, 6)["hitpoints"] == 2 and g1.engine.shakes == [], g1.engine.shakes
    # A node with no hitpoints left is going away, not being hit: the helper does not shake it (and a rise does not either).
    ls = host.rt["farm"]["locs"]["0"]
    rock = host.engine.at(0, 16, 6)
    n = len(host.engine.shakes)
    rock["hitpoints"] = 0
    host.call("mistrimulti_farm_hit_shake", ls, rock, CAT["Rock"], 5)
    rock["hitpoints"] = 2
    host.call("mistrimulti_farm_hit_shake", ls, rock, CAT["Rock"], 1)
    assert len(host.engine.shakes) == n
    host.call("mistrimulti_farm_hit_shake", ls, rock, CAT["Rock"], 5)
    assert len(host.engine.shakes) == n + 1
    assert_same(world, "after the hits")
    assert_clean(world)
    print("PASS: hit shake: another player's non-lethal hit on a tree, stump or rock shakes it (host and guests), "
          "no drops, no double shake for the swinger, none when not in the room or on a snapshot")


def test_guest_edits():
    world = setup_world(35, loss=0.06, dup=0.04, jitter=50)
    host, g1, g2 = (world.games[i].node for i in range(3))
    world.run(5000)
    place(world.games[1], 9, 4)
    # Guest 1 plants a turnip, cuts a weed, places a fence, removes the old fence, charges the sprinkler.
    e = g1.engine
    e.put(0, "turnip", 8, 8, stage=0)
    weed = next(n for n in e.grids[0].nodes() if n["object_id"] == OBJ_ID["grass_small"] and n["top_left_y"] < 10)
    wx, wy = weed["top_left_x"], weed["top_left_y"]
    e.remove(0, wx, wy)
    e.put(0, "fence", 10, 4, cardinal_index=0)
    e.remove(0, 8, 0)
    e.at(0, 10, 0)["essence_supply"] = 3
    world.run(5000)
    for who, game in (("host", host), ("guest 2", g2)):
        assert game.engine.at(0, 8, 8) is not None and game.engine.at(0, 8, 8)["object_id"] == OBJ_ID["turnip"], who
        assert game.engine.at(0, wx, wy) is None and game.engine.at(0, 10, 4) is not None and game.engine.at(0, 8, 0) is None, who
        assert game.engine.at(0, 10, 0)["essence_supply"] == 3, who
    assert_same(world, "edits")
    # Both guests plant at the same spot: the first request wins, the second is told the cell is taken.
    for i in (1, 2):
        place(world.games[i], 9, 8)
        world.games[i].node.engine.put(0, "turnip", 10, 8, stage=0)
    world.run(5000)
    assert host.engine.at(0, 10, 8) is not None
    assert g1.engine.inventory.get("seed_turnip", 0) + g2.engine.inventory.get("seed_turnip", 0) == 1, \
        (g1.engine.inventory, g2.engine.inventory)
    assert_same(world, "racing plantings")
    # A planting on ground the host says is not soil (only the guest believes it is): undone, seed given back.
    place(world.games[1], 17, 14)
    g1.engine.ground(0, 16, 12, 18, 14, "Soil")
    g1.engine.put(0, "turnip", 16, 12, stage=0)
    world.run(5000)
    assert g1.engine.at(0, 16, 12) is None and host.engine.at(0, 16, 12) is None, "an unsound planting was kept"
    assert g1.engine.inventory.get("seed_turnip", 0) >= 1
    # A sapling is placed whole (the 6x6 square without corners).
    place(world.games[2], 14, 12)
    g2.engine.put(0, "oak", 12, 6, stage=0)
    world.run(5000)
    assert host.engine.at(0, 12, 6) is not None and g1.engine.at(0, 12, 6) is not None
    assert_same(world, "sapling")
    assert_clean(world)
    print("PASS: guest edits: planting, weeds, fences and sprinkler charge reach the host and everyone; "
          "a racing or unsound planting is undone and refunded")


def test_fence_on_a_taken_tile():
    """The game places furniture only where every cell of its footprint is free (Furniture.gml furniture_test_flag_mask,
    GridUtils.gml can_write_object_on_node). A guest whose world is behind the host's puts a fence where the host has just put
    something else: the host's node stays and the fence comes back to the guest. Two players who put the same fence on the
    same tile at once spend one fence, as one player would."""
    world = setup_world(49, jitter=20)
    host, g1, g2 = (world.games[i].node for i in range(3))
    world.run(5000)
    assert_same(world, "initial")
    place(world.games[1], 13, 10)
    world.run(1000)
    host.engine.put(0, "stone", 14, 10, hitpoints=6)                  # the host's new rock, not yet in guest 1's world
    g1.engine.put(0, "fence", 14, 10, cardinal_index=0)               # guest 1 puts a fence on its top-left cell
    host.engine.put(0, "fence", 12, 10, cardinal_index=0)             # both put the same fence on the same tile
    g1.engine.put(0, "fence", 12, 10, cardinal_index=0)
    world.run(6000)
    for who, g in (("host", host), ("guest 1", g1), ("guest 2", g2)):
        rock = g.engine.at(0, 14, 10)
        assert rock is not None and rock["object_id"] == OBJ_ID["stone"] and rock["hitpoints"] == 6, \
            (who, "the host's rock was replaced by a guest's fence", rock and OBJECTS[rock["object_id"]][0])
        assert g.engine.at(0, 12, 10) is not None and g.engine.at(0, 12, 10)["object_id"] == OBJ_ID["fence"], who
    assert g1.engine.inventory.get("fence_item", 0) == 2, ("the refused fences were not given back", g1.engine.inventory)
    assert_same(world, "fences on taken tiles")
    assert_clean(world)
    print("PASS: a guest's fence on a tile the host has already taken is refused and given back; the host's node stays")


def test_shared_fence_is_not_the_guests_own():
    """A guest's fence is placed and paid through the host (MistriMultiRanch.gml), whose answer writes it into every guest's
    game. The guests' scanners took it for one put up by hand and reported it, the host's tile was taken by that very fence,
    and the "refused" fence came back: a free fence for every guest at each placement (29 Dec, real game)."""
    world = setup_world(50, jitter=20)
    host, g1, g2 = (world.games[i].node for i in range(3))
    world.run(5000)
    place(world.games[1], 13, 10)
    world.run(1000)
    host.engine.put(0, "fence", 14, 10, cardinal_index=0)
    for g in (g1, g2):
        node = g.engine.put(0, "fence", 14, 10, cardinal_index=0)
        g.call("mistrimulti_farm_seen", 0, node["top_left_x"], node["top_left_y"])
    world.run(6000)
    for who, g in (("host", host), ("guest 1", g1), ("guest 2", g2)):
        assert g.engine.at(0, 14, 10)["object_id"] == OBJ_ID["fence"], who
        assert g.engine.inventory.get("fence_item", 0) == 0, (who, "was given a fence for the shared one", g.engine.inventory)
    # Taken back by the host (the item had left the bag): the guests' copies go without a report of a pick-up.
    host.engine.remove(0, 14, 10)
    for g in (g1, g2):
        g.engine.remove(0, 14, 10)
        g.call("mistrimulti_farm_seen", 0, 14, 10)
    host.engine.put(0, "stone", 14, 10, hitpoints=6)
    world.run(6000)
    assert_same(world, "after the shared fence")
    g1.call("mistrimulti_farm_seen", 99, 14, 10)      # a place that is not known here, or outside of it: nothing happens
    g1.call("mistrimulti_farm_seen", 0, -1, 4000)
    assert_clean(world)
    print("PASS: a fence the host's answer put into a guest's world is not reported as the guest's own (no fence for free)")


def test_pick_up_and_leave():
    """A guest's pick-up of a fence and cut of a weed are reported by its scanner some time after they happened (a slow pass,
    a full event queue). A player who picks up a fence by the door and walks straight out is in another room by the time the
    host reads the report: the host must still take the fence away, which the player already holds, or the fence comes back on
    the farm and the player keeps the item too."""
    world = setup_world(50, jitter=20)
    host, g1, g2 = (world.games[i].node for i in range(3))
    world.run(5000)
    assert_same(world, "initial")
    game, e = world.games[1], g1.engine
    place(game, 9, 1)
    world.run(1000)                                              # the host has seen guest 1 by the fence
    weed = next(n for n in e.grids[0].nodes() if n["object_id"] == OBJ_ID["grass_small"] and 3 <= n["top_left_y"] <= 5
                and abs(n["top_left_x"] - 9) <= 8)
    wx, wy = weed["top_left_x"], weed["top_left_y"]
    e.remove(0, 8, 0)                                            # the fence, into the inventory
    e.give(ITEM_ID["fence_item"])
    e.remove(0, wx, wy)                                          # and a weed cut on the way
    game.feature.room = "town:undefined"                         # out of the door before the scanner has seen either
    e.enter(1)
    world.run(5000)
    for who, g in (("host", host), ("guest 2", g2)):
        assert g.engine.at(0, 8, 0) is None, (who, "the fence guest 1 picked up before leaving is still on the farm")
        assert g.engine.at(0, wx, wy) is None, (who, "the weed guest 1 cut before leaving is still there")
    for i in (1, 2):                                             # the minute's digests (asking at once stands in for the timer)
        world.games[i].node.rt["farm"]["hello"] = True
    world.run(5000)
    assert g1.engine.at(0, 8, 0) is None and g1.engine.inventory == {"fence_item": 1}, \
        ("the fence came back while guest 1 keeps the item", g1.engine.inventory)
    assert_same(world, "after leaving")
    assert_clean(world)
    print("PASS: a fence picked up and a weed cut just before walking out of the farm are gone for everyone; no doubled fence")


def test_conflicts():
    world = setup_world(39, guests=3, loss=0.05, dup=0.04, jitter=40)
    host, g1, g2, g3 = (world.games[i].node for i in range(4))
    world.run(5000)
    assert_same(world, "initial")
    # A stale tile: guest 1 is cut off (not long enough to expire) while the host fells the sapling; its swing at the
    # sapling is only answered after the link is back, and the answer is a refusal: no wood, the tree is gone.
    world.net.partition(0, 1)
    host.engine.remove(0, 12, 14)
    place(world.games[1], 14, 19)
    assert swing(world.games[1], "axe", [(14, 16)]) == 1
    world.run(3000)
    assert g1.engine.at(0, 12, 14) is not None and g1.engine.inventory == {}
    world.net.partition(0, 1, False)
    world.run(6000)
    assert g1.engine.at(0, 12, 14) is None and g1.engine.inventory == {}, g1.engine.inventory
    assert_same(world, "stale tile")
    # The host's tree wears down under the request (another player's blows, not yet published by its scanner): the
    # answer carries the oak as the host had it, and the swinger's chop runs from that state, so the oak falls for
    # the swinger too, with its wood, although the swinger believed it still had all its hitpoints.
    original = host.interp.functions["mistrimulti_farm_request"]
    worn = []

    def wear(player, data, ctx):
        if not worn and data["a"] == "chop":
            worn.append(1)
            host.engine.at(0, 2, 14)["hitpoints"] = 2
        return original(player, data, ctx)
    host.call("mistrimulti_event_register", "farm_act", S(on_request=wear, on_result=host.interp.functions["mistrimulti_farm_result"],
                                                         on_reply=host.interp.functions["mistrimulti_farm_reply"]))
    place(world.games[1], 5, 19)
    assert g1.engine.at(0, 2, 14)["hitpoints"] == 8
    assert swing(world.games[1], "axe", [(4, 16)]) == 1
    world.run(3000)
    assert worn and g1.engine.at(0, 2, 14) is None and host.engine.at(0, 2, 14) is None
    assert g1.engine.inventory == {"wood": 2}, g1.engine.inventory
    assert_same(world, "worn oak")
    # The player leaves the room before the answer arrives: the plain yield is given instead of the engine's action.
    place(world.games[2], 4, 8)
    assert g2.engine.interact(g2.engine.at(0, 2, 6)) is True
    g2.engine.enter(1)         # the host still sees the player on the farm when the request arrives
    world.run(4000)
    world.games[2].feature.room = "town:undefined"
    assert g2.engine.inventory == {"turnip": 1}, g2.engine.inventory
    assert host.engine.at(0, 2, 6) is None and g2.engine.at(0, 2, 6) is None
    assert_same(world, "left the room")
    # Another location: a forageable in the town, harvested by the guest standing there.
    place(world.games[2], 4, 6)
    assert g2.engine.interact(g2.engine.at(1, 4, 4)) is True
    world.run(4000)
    assert g2.engine.inventory.get("mushroom") == 1 and host.engine.at(1, 4, 4) is None and g1.engine.at(1, 4, 4) is None
    assert_same(world, "town forageable")
    # A local change the host did not agree to (here: a rock blown up by a bomb, which the farm sync does not gate)
    # is put back when the digests come round; asking for them at once stands in for the minute timer.
    assert g3.engine.at(0, 16, 6) is not None
    g3.engine.remove(0, 16, 6)
    g3.rt["farm"]["hello"] = True
    world.run(5000)
    assert g3.engine.at(0, 16, 6) is not None and host.engine.at(0, 16, 6) is not None
    assert_same(world, "repaired")
    # A reply that is lost (the host restarted) or expired only makes the guest ask for the host's state again.
    g1.rt["farm"]["hello"] = False
    g1.call("mistrimulti_farm_reply", 0, None, S(kind="farm_act", id="x", lost=True, expired=False, mine=True))
    assert g1.rt["farm"]["hello"] is True
    world.run(4000)
    assert_clean(world)
    print("PASS: conflicts: stale tile refused and corrected, a player who leaves before the answer still gets the yield "
          "once, a second location, a disagreeing guest repaired by the digests, a lost reply")


def test_rejoin_and_gap():
    world = setup_world(36, loss=0.05, dup=0.03, jitter=40)
    host, g1, g2 = (world.games[i].node for i in range(3))
    world.run(5000)
    assert_same(world, "initial")
    # A guest re-enters its world: new event stream, and its grids are reloaded from the older save.
    for loc in (0, 1):
        old = g1.engine.grids[loc]
        for n in old.nodes():
            old.erase(n)
    populate(g1.engine)
    g1.engine.enter(0)
    host.engine.at(0, 6, 6)["stage"] = 3
    host.engine.remove(0, 2, 14)
    g1.call("mistrimulti_events_reset")
    world.run(12000)
    assert_same(world, "re-entry")
    # A guest cut off for longer than the 10 s expiry sees a gap and is brought up to date.
    world.net.partition(0, 2)
    host.engine.put(0, "turnip", 14, 10, stage=0)
    host.engine.remove(0, 16, 2)
    world.run(14000)
    world.net.partition(0, 2, False)
    world.run(12000)
    assert_same(world, "after the partition")
    assert_clean(world)
    print("PASS: a guest that re-enters its world, or was cut off past the expiry, is brought back by digests and chunks")


def test_hostile_input():
    world = setup_world(37, loss=0.02)
    host, g1, g2 = (world.games[i].node for i in range(3))
    world.run(5000)
    place(world.games[1], 4, 8)
    chest = host.engine.at(0, 6, 0)
    bad = [
        {}, {"a": 5}, {"a": "harvest"}, {"a": "harvest", "l": "farm", "x": 1, "y": 1}, {"a": "harvest", "l": 0, "x": -1, "y": 99999},
        {"a": "harvest", "l": 0, "x": 1.5, "y": 2}, {"a": "harvest", "l": 0, "x": 4, "y": 6},   # the young turnip
        {"a": "chop", "l": 0, "x": 4, "y": 16, "i": "pickaxe"},
        {"a": "chop", "l": 0, "x": 4, "y": 16, "i": 99}, {"a": "pick", "l": 7, "x": 16, "y": 6, "i": "pickaxe"},
        {"a": "edit", "l": 0}, {"a": "edit", "l": 0, "e": "x"}, {"a": "edit", "l": 0, "e": [1, [], ["a"], ["a", 5], ["a", ["bogus", 1, 2]]]},
        {"a": "edit", "l": 0, "e": [["a", ["house", 2, 2, 0]], ["a", ["chest", 4, 4, 0, 0]], ["a", ["turnip", 3, 3, 0, 0, 0, 0, -1]],
                                    ["a", ["oak", 8, 8, 4, 0, 99, 0, 1, 0]], ["a", "x"], ["a", ["turnip", "a", 3, 0, 0, 0, 0, -1]],
                                    ["c", 8, 0], ["r", 2, 6], ["s", 10, 0, 99999], ["r", 6, 0], ["s", 10, 0, "x"], ["c", "q", 1]]},
    ]
    for data in bad:
        assert g1.call("mistrimulti_event_request", "farm_act", data) is not None
    # Host-only traffic from a guest is ignored.
    g1.call("mistrimulti_event_emit", "farm_delta", {"l": 0, "n": [["oak", 2, 2, 4, 0, 5, 0, 1, 5]], "g": [[2, 6]]})
    g1.call("mistrimulti_event_emit", "farm_chunk", {"l": 0, "c": 0, "n": [], "e": 1})
    g1.call("mistrimulti_event_emit", "farm_digest", {"l": 0, "n": 1, "o": 0, "d": [1]})
    # Garbage from the host reaches a guest: wrong types and ranges everywhere.
    for data in [{}, {"l": 0, "n": "x", "g": 5}, {"l": 0, "n": [[]], "g": [[1]]}, {"l": 9, "n": []}, {"l": 0, "n": [["oak", 1, 1]]},
                 {"l": 0, "n": [["oak", 2, 2, 4, 0, 5, 0, 1, 1e12]]}, {"l": 0, "n": [["house", 2, 2, 0]]},
                 {"l": 0, "n": [["turnip", 3, 3, 0, 0, 0, 0, -1]]}, {"l": 0, "n": [["bogus", 3, 3, 0]]},
                 {"l": 0, "n": [["turnip", "x", 3, 0, 0, 0, 0, -1]]}, {"l": 0, "n": [["oak", 19, 19, 4, 0, 5, 0, 1, 5]]}]:
        host.call("mistrimulti_event_emit", "farm_delta", data, 2)
        host.call("mistrimulti_event_emit", "farm_chunk", dict(data, c=0, e=1), 2)
        host.call("mistrimulti_event_emit", "farm_digest", dict(data, o=-5, d=[1, 2]), 2)
    for data in [{}, {"l": 0, "c": "x"}, {"l": 0, "c": [1e9, -1, 2.5, "q"]}, {"l": 5, "c": [1]}]:
        g2.call("mistrimulti_event_emit", "farm_want", data, 0)
    world.run(5000)
    assert g1.engine.at(0, 6, 0) is not None and host.engine.at(0, 6, 0) is chest
    assert host.engine.at(0, 4, 6)["stage"] == 2, "an unripe crop was harvested"
    assert_same(world, "hostile input")
    for game in world.games.values():
        assert game.node.rt["farm"]["errors"] == 0, (game.slot, game.warnings[:3])
    assert_clean(world)
    print("PASS: malformed or forged requests, results, deltas, digests and wants are ignored without errors; "
          "nothing else changes")


def test_bulk():
    world = setup_world(38, guests=3, loss=0.05, dup=0.03, jitter=40)
    host = world.games[0].node
    world.run(8000)
    e = host.engine
    # Fill the farm with weeds at once, then clear half of them again.
    n = 0
    for y in range(W):
        for x in range(W):
            if e.grids[0].write_raw(x, y, OBJ_ID["grass_small"]) is not None:
                n += 1
    assert n > 150
    world.run(300)
    for i, node in enumerate(e.grids[0].nodes()):
        if node["object_id"] == OBJ_ID["grass_small"] and i % 2 == 0:
            e.grids[0].erase(node)
    world.run(20000)
    assert_same(world, "bulk")
    for game in world.games.values():
        assert game.max_frame <= 16384
    assert_clean(world)
    print(f"PASS: {n} new weeds and a mass removal on the host converge within the event budgets (frames <= 16 KB)")


def cast_growth(game):
    """The player casts Growth where it stands."""
    e = game.node.engine
    e.ari = S(x=game.feature.x, y=game.feature.y)
    e.cast_growth()


def test_growth_spell():
    """Growth (cast_spell in Spells.gml) grows every crop to its last stage, makes weeds tall, ripens bushes and takes a tree
    one stage up, in the 6x6 cells around the caster. A guest's spell must grow the host's world too: otherwise the host
    refuses the harvest of the crop that looks ripe, the digests take the growth back, and the mana is lost."""
    world = setup_world(61)
    games = [world.games[i].node for i in range(3)]
    host, g1, g2 = games
    for g in games:
        e = g.engine
        e.put(0, "turnip", 14, 12, stage=1, day_count=1)
        e.put(0, "strawberry", 16, 12, stage=3, regrow_cycle=True)
        e.put(0, "grass_small", 13, 15, variant_idx=0.25, offset_x=1, offset_y=0, stunt_growth=False)
        e.put(0, "grass_medium", 13, 14, variant_idx=0.5, offset_x=0, offset_y=-1, stunt_growth=True)
        e.put(0, "berry_bush", 16, 14, day_count=0)
        g.call("mistrimulti_farm_register_hooks")
    world.run(5000)
    assert_same(world, "initial")
    # Guest 1 casts at cell (15, 15): the cells from (12, 12) to (17, 17), with the young oak's centre at (15, 17).
    place(world.games[1], 15, 15)
    cast_growth(world.games[1])
    world.run(4000)
    for g in games:
        e = g.engine
        turnip, berry, oak = e.at(0, 14, 12), e.at(0, 16, 12), e.at(0, 12, 14)
        assert (turnip["stage"], berry["stage"]) == (4, 4), (g.slot, "the guest's Growth spell did not grow this game's crops",
                                                           turnip["stage"], berry["stage"])
        assert e.at(0, 13, 15)["object_id"] == e.at(0, 13, 14)["object_id"] == OBJ_ID["grass_large"], (g.slot, "weeds not grown")
        assert e.at(0, 16, 14)["day_count"] == 3 and oak["stage"] == 1, (g.slot, "bush or tree not grown")
        assert e.at(0, 4, 6)["stage"] == 2, (g.slot, "a crop outside the spell grew")
    assert_same(world, "after the guest's Growth spell")
    # The crop it grew is ripe for the host too: another guest harvests it.
    place(world.games[2], 15, 13)
    assert g2.engine.interact(g2.engine.at(0, 14, 12)) is True
    world.run(3000)
    assert g2.engine.inventory == {"turnip": 1}, ("the grown turnip was not harvested", g2.engine.inventory)
    assert host.engine.at(0, 14, 12) is None
    # A guest cannot grow cells far from where it stands: the growth it reports there is put back.
    place(world.games[2], 18, 19)
    far = list(g2.call("mistrimulti_farm_record", g2.engine.at(0, 4, 6)))
    far[4], far[5] = 4, 4                                        # the crop's last stage and its day
    g2.call("mistrimulti_event_request", "farm_act", {"a": "edit", "l": 0, "e": [["w", far]]})
    world.run(3000)
    assert host.engine.at(0, 4, 6)["stage"] == 2, "a grow request from far away was accepted"
    # The host's own spell reaches the guests (its scanner sees the growth).
    place(world.games[0], 5, 9)
    cast_growth(world.games[0])
    world.run(4000)
    assert all(g.engine.at(0, 4, 6)["stage"] == 4 for g in games), "the host's Growth spell did not reach the guests"
    assert_same(world, "after the host's Growth spell")
    assert_clean(world)
    print("PASS: a guest's Growth spell grows the crops, weeds, bush and tree around it in every game, and the grown crop "
          "can be harvested; the host's own spell reaches the guests")


def charge(game, stone, x=10, y=0):
    """Interact.gml: a held essence stone charges an essence machine only while its essence_supply <= 0; the stone is
    popped from the inventory and the supply SET to the stone's essence_charge."""
    e = game.node.engine
    node = e.at(0, x, y)
    if node["essence_supply"] > 0 or e.inventory.get(stone, 0) <= 0:
        return False
    e.inventory[stone] -= 1
    node["essence_supply"] = CHARGE[stone]
    return True


def test_sprinkler_charged_twice():
    """In the game a charged sprinkler cannot be charged (Interact.gml checks essence_supply <= 0), so one stone is spent
    per charge. Two players charging the same sprinkler at once must not both lose a stone for one charge."""
    for seed, pair in ((41, (1, 2)), (42, (0, 1)), (43, (2, 0))):
        world = setup_world(seed, jitter=40)
        host = world.games[0].node
        world.run(5000)
        for i in (1, 2):
            place(world.games[i], 9, 1)
        a, b = (world.games[i] for i in pair)
        a.node.engine.inventory["essence_stone_small"] = 1
        b.node.engine.inventory["essence_stone"] = 1
        assert charge(a, "essence_stone_small") and charge(b, "essence_stone")   # each game saw an empty sprinkler
        world.run(6000)
        left = a.node.engine.inventory["essence_stone_small"] + b.node.engine.inventory["essence_stone"]
        assert left == 1, (seed, a.node.engine.inventory, b.node.engine.inventory)
        supply = host.engine.at(0, 10, 0)["essence_supply"]
        kept = "essence_stone_small" if a.node.engine.inventory["essence_stone_small"] == 0 else "essence_stone"
        assert supply == CHARGE[kept], (seed, supply, kept)
        assert_same(world, f"sprinkler race {seed}")
        assert_clean(world)
    # One guest alone charges, its supply runs down over the days, and it is charged again: nothing is given back.
    world = setup_world(44, jitter=20)
    world.run(5000)
    g1 = world.games[1]
    place(g1, 9, 1)
    g1.node.engine.inventory["essence_stone_small"] = 2
    assert charge(g1, "essence_stone_small")
    world.run(4000)
    for game in world.games.values():
        game.node.engine.at(0, 10, 0)["essence_supply"] = 4      # EndDay.gml takes one a day in every game
    world.run(4000)
    for game in world.games.values():
        game.node.engine.at(0, 10, 0)["essence_supply"] = 0
    world.run(4000)
    assert charge(g1, "essence_stone_small")
    world.run(5000)
    assert g1.node.engine.inventory["essence_stone_small"] == 0 and world.games[0].node.engine.at(0, 10, 0)["essence_supply"] == 5
    assert_same(world, "recharge")
    assert_clean(world)
    print("PASS: a sprinkler two players charge at once takes one stone; the other player gets theirs back")


def test_no_local_yield_while_the_host_is_lost():
    """A guest whose connection dropped (the helper expired the host after 10 s) keeps playing for up to 20 s before it is
    sent to the title. Meanwhile a harvest or a swing at a synchronised node must not give a local yield: the host still has
    the crop or the tree and gives it back to the guest on reconnection, while the guest keeps the produce (doubled items)."""
    world = setup_world(37)
    host, g1 = world.games[0].node, world.games[1].node
    world.run(5000)
    assert_same(world, "initial")
    world.net.partition(0, 1)
    world.run(14000)
    assert g1.rt["mask"] & 1 == 0, "the guest's helper expired the host"
    place(world.games[1], 4, 8)
    g1.engine.interact(g1.engine.at(0, 2, 6))                    # the ripe turnip
    place(world.games[1], 5, 19)
    swing(world.games[1], "axe", [(4, 16)])                       # the oak's trunk
    world.run(3000)
    assert g1.engine.inventory == {}, f"a local yield while the host was lost: {g1.engine.inventory}"
    assert g1.engine.at(0, 2, 14)["hitpoints"] == 8, "the swing hit the tree locally while the host was lost"
    world.net.partition(0, 1, False)
    world.run(15000)
    assert host.engine.at(0, 2, 6) is not None and g1.engine.inventory == {}
    assert_same(world, "after the outage")
    print("PASS: while the host is lost a guest's harvest and swings at synchronised nodes give no local yield")


def test_guest_growth_spell():
    """Spells.gml, Spell.Growth: a guest's spell grows what is around the player where it stands: level_up_crop moves a crop one
    stage per ding until it is ripe, level_up_tree a sapling one stage (tree_node_new_day gives it that stage's hitpoints),
    level_up_bush makes a bush ready to pick, level_up_grass makes a weed the next size with the same look. The guest spent its
    mana on the shared farm: the growth must reach the host and the other guests, and the digests must not take it back."""
    world = setup_world(46, loss=0.05, dup=0.03, jitter=40)
    host, g1, g2 = (world.games[i].node for i in range(3))
    for game in world.games.values():
        game.node.engine.at(0, 12, 0)["day_count"] = 1          # the bush was picked yesterday
    world.run(5000)
    assert_same(world, "initial")
    place(world.games[1], 8, 10)
    e = g1.engine
    turnip = e.at(0, 4, 6)
    assert turnip["stage"] == 2
    for stage in (3, 4):                                         # one ding per stage, 27 frames apart
        turnip.update(stage=stage, day_count=stage)
        world.run(450)
    e.at(0, 12, 14).update(stage=1, day_count=2, hitpoints=PROTOS[OBJ_ID["oak"]].hp[1])
    e.at(0, 12, 0)["day_count"] = 3
    weed = next(n for n in e.grids[0].nodes() if n["object_id"] == OBJ_ID["grass_small"] and 3 <= n["top_left_y"] <= 5
                and abs(n["top_left_x"] - 8) <= 6)
    wx, wy = weed["top_left_x"], weed["top_left_y"]
    look = {k: weed[k] for k in ("variant_idx", "offset_x", "offset_y", "stunt_growth")}
    e.grids[0].erase(weed)
    e.grids[0].write(wx, wy, OBJ_ID["grass_medium"]).update(look)
    world.run(5000)
    for i in (1, 2):                                             # the minute's digests (asking at once stands in for the timer)
        world.games[i].node.rt["farm"]["hello"] = True
    world.run(6000)
    for who, g in (("host", host), ("guest 1", g1), ("guest 2", g2)):
        ge = g.engine
        assert ge.at(0, 4, 6)["stage"] == 4, (who, "the spell's crop", ge.at(0, 4, 6)["stage"])
        assert ge.at(0, 12, 14)["stage"] == 1 and ge.at(0, 12, 14)["hitpoints"] == 3, (who, "the spell's sapling")
        assert ge.at(0, 12, 0)["day_count"] == 3, (who, "the spell's bush")
        assert ge.at(0, wx, wy)["object_id"] == OBJ_ID["grass_medium"], (who, "the spell's weed")
    assert_same(world, "growth spell")
    # Only growth is taken: a crop made younger or given other flags, a stage past the last, a bush past its regrow days,
    # a sapling with the hitpoints of another stage and anything out of reach are refused and put back.
    before = view(world.games[0])
    g1.call("mistrimulti_event_request", "farm_act", {"a": "edit", "l": 0, "e": [
        ["w", ["turnip", 2, 6, 0, 1, 1, 0, -1]], ["w", ["turnip", 4, 6, CROP["NO_HARVEST"], 4, 4, 0, -1]],
        ["w", ["strawberry", 6, 6, 0, 9, 9, 0, -1]], ["w", ["berry_bush", 12, 0, 40]],
        ["w", ["oak", 12, 14, 2, 4, 1, 0, 0, round(host.engine.at(0, 12, 14)["variant_idx"] * 100)]],
        ["w", ["turnip", 8, 8, 0, 4, 4, 0, -1]], ["w", ["stone", 16, 2, 1, 0]]]})
    world.run(4000)
    assert view(world.games[0]) == before, "a forged growth changed the host's farm"
    assert_same(world, "forged growth")
    assert_clean(world)
    print("PASS: a guest's growth spell (crops, sapling, bush, weed) reaches the host and everyone and stays; "
          "anything but growth is refused")


def slash(game, x, y, loc=0):
    """Slash.gml on a breakable: hitpoints - 1; at 0 its drops fall and erase_object_node removes it."""
    e = game.node.engine
    node = e.at(loc, x, y)
    node["hitpoints"] -= 1
    if node["hitpoints"] <= 0:
        e.give(ITEM_ID["wood"])               # stands in for the weed's fiber
        e.grids[loc].erase(node)


def test_breakables_shared():
    """The farm's weeds (breakable.toml `weed`, respawned on the farm by grow_back_new_day), its autumn leaf piles and the wilted
    plants a season change leaves (Grid.gml wilt_crops writes ObjectId.WiltedPlant) are Breakables, not Grass. They stand on
    the shared farm: a weed somebody cut is gone for everyone (nobody cuts it again for its fiber), the ground under it can be
    planted by anyone, and the host's new weeds and wilted plants are everybody's."""
    world = setup_world(47, loss=0.05, dup=0.03, jitter=40)
    host, g1, g2 = (world.games[i].node for i in range(3))
    for game in world.games.values():
        for x, y in ((8, 10), (10, 10), (12, 12)):
            game.node.engine.put(0, "weed", x, y)
    world.run(5000)
    assert_same(world, "initial")
    place(world.games[1], 9, 11)
    slash(world.games[1], 8, 10)
    slash(world.games[0], 10, 10)
    world.run(5000)
    for who, g in (("host", host), ("guest 1", g1), ("guest 2", g2)):
        assert g.engine.at(0, 8, 10) is None, (who, "the weed guest 1 cut is still there")
        assert g.engine.at(0, 10, 10) is None, (who, "the weed the host cut is still there")
        assert g.engine.at(0, 12, 12) is not None, (who, "a weed nobody cut is gone")
    g1.engine.put(0, "turnip", 8, 10, stage=0)
    world.run(5000)
    assert host.engine.at(0, 8, 10) is not None and host.engine.at(0, 8, 10)["object_id"] == OBJ_ID["turnip"], \
        "a planting where a cut weed stood was refused"
    assert g1.engine.inventory.get("seed_turnip", 0) == 0
    host.engine.put(0, "wilted_plant", 10, 12)
    host.engine.put(0, "weed", 18, 12)
    world.run(5000)
    for who, g in (("guest 1", g1), ("guest 2", g2)):
        assert g.engine.at(0, 10, 12) is not None and g.engine.at(0, 10, 12)["object_id"] == OBJ_ID["wilted_plant"], who
        assert g.engine.at(0, 18, 12) is not None and g.engine.at(0, 18, 12)["object_id"] == OBJ_ID["weed"], who
    assert_same(world, "breakables")
    assert_clean(world)
    print("PASS: farm weeds and wilted plants (breakables) are shared: a cut is a cut for everyone, the ground can be replanted, "
          "the host's new ones reach every guest")


def calendar(node, day):
    """Calendar.gml / Time.gml with one unit per day: 28 days a season, get_days is the day of the season."""
    b = node.interp.builtins
    b["CALENDAR"] = S(time=day, season=lambda: (b["CALENDAR"]["time"] // 28) % 4)
    b["days"] = lambda n: n
    b["get_days"] = lambda t: t % 28
    b["Season"] = S(Spring=0, Summer=1, Fall=2, Winter=3, LEN=4)
    b["ARI"]["end_of_day_sequence"] = False


def test_season_end_yield_once():
    """At a season change Grid.gml wilt_crops (new_season, inside new_day()) wilts the farm's crops that do not grow in the new
    season, and a ripe one drops its harvest first: as the farm's lost items, found by whoever next enters the farm (and on a
    Monday, which every season's first day is, moved into the player's own Lost and Found). Every game runs its own new_day(),
    so every game dropped the harvest of the same crops: one ripe turnip left at the end of spring gave one turnip per player."""
    world = setup_world(48, loss=0.03, jitter=30)
    games = [world.games[i].node for i in range(3)]
    for g in games:
        calendar(g, 27)                                          # the last day of spring
    world.run(5000)
    assert_same(world, "initial")
    for g in games:                                              # everybody goes to bed: the end-of-day sequence (EodMenu.gml)
        g.interp.builtins["ARI"]["end_of_day_sequence"] = True
    world.run(3000)
    for g in games[1:]:                                          # the host's digests come round while the guests sleep
        g.rt["farm"]["hello"] = True
    world.run(3000)
    for g in games:                                              # each game's own new_day(): summer
        g.interp.builtins["CALENDAR"]["time"] = 28
        g.engine.wilt_crops(1)
        g.engine.new_day()
        g.call("mistrimulti_farm_new_day", S(total_days=29))
        g.interp.builtins["ARI"]["end_of_day_sequence"] = False
    world.run(10000)
    drops = [sum(len(e["items"]) for e in g.engine.grids[0].struct["lost_items"]) for g in games]
    assert sum(drops) == 1 and drops[0] == 1, f"the ripe turnip's harvest per game (host, guests): {drops}"
    for g in games:
        assert g.engine.at(0, 2, 6)["object_id"] == OBJ_ID["wilted_plant"] and g.engine.at(0, 4, 6)["object_id"] == OBJ_ID["wilted_plant"]
        assert g.engine.at(0, 6, 6)["object_id"] == OBJ_ID["strawberry"], "a crop of every season wilted"
    assert_same(world, "after the season change")
    assert_clean(world)
    print("PASS: a ripe crop that wilts at a season change gives its harvest once (the host's), not once per player")


if __name__ == "__main__":
    import sys as _sys
    if len(_sys.argv) > 1:
        for _name in _sys.argv[1:]:
            globals()[_name]()
        raise SystemExit(0)
    test_int64_enums()
    test_shake_keeps_ripening()
    test_reset_locations_are_synced()
    test_glade_one_yield()
    test_join_snapshot()
    test_host_changes()
    test_guest_harvest()
    test_harvest_after_leaving()
    test_guest_tools()
    test_hit_shake()
    test_guest_edits()
    test_fence_on_a_taken_tile()
    test_shared_fence_is_not_the_guests_own()
    test_pick_up_and_leave()
    test_conflicts()
    test_rejoin_and_gap()
    test_hostile_input()
    test_bulk()
    test_sprinkler_charged_twice()
    test_no_local_yield_while_the_host_is_lost()
    test_guest_growth_spell()
    test_breakables_shared()
    test_season_end_yield_once()
    test_growth_spell()
