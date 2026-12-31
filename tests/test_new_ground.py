"""Ground the players dig today, things placed far from the player, and the widest tool swing.

    python tests/test_new_ground.py [checkout] [test names]"""
from pathlib import Path
import random
import sys

ARGS = sys.argv[1:]
ROOT = Path(ARGS.pop(0)).resolve() if ARGS and Path(ARGS[0]).is_dir() else Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from event_sim import World
import gml_subset as gml
import test_farm_sync as farm
from test_farm_sync import CAT, GROUND, ITEM_ID, S, TOOL, Driver, FarmNode, assert_clean, vec

KINDS = {v: k for k, v in GROUND.items()}
LOOKS = dict(DirtNormal=64, DirtVariantOne=128, DirtVariantTwo=192, DirtVariantThree=256, GrassNormal=66,
             FlowerVariantOne=134, FlowerVariantTwo=135, GrassVariantOne=136, GrassVariantTwo=137)
FIELD = (4, 4, 16, 16)
SEED = "seed_turnip"


class GroundNode(FarmNode):
    extra_files = ("MistriMultiBuildings.gml", "MistriMultiFarm.gml", "MistriMultiTerrain.gml")

    def builtins(self):
        b = super().builtins()
        for g in self.engine.grids:
            n = g.size * g.size
            g.struct.update(node_terrain_is_watered=gml.GArray([False] * n), node_terrain_variant=gml.GArray([None] * n),
                            node_rug_id=gml.GArray([None] * n), update_tilemap_for_node=lambda x, y: None,
                            node_index_for_cell=lambda x, y, g=g: g.index(int(x), int(y)),
                            write_ground=lambda x, y, kind, g=g: self.write_ground(g, x, y, kind))
        b.update(water_chunk=self.water_chunk, can_water_node=self.can_water, total_days=lambda: 1,
                 MainExteriorTileIndexes=S(LOOKS), WEATHER=S(under_spell=False), PlayerBuildingKind=S(Greenhouse=1))
        b["ItemUse"]["PlaceTile"] = 30
        return b

    def setup(self):
        super().setup()
        self.rt.update(watches=gml.GArray(), snapshot_pending=False, terrain_cursor=-1, dirty_world=False, apply_depth=0)

    def chunk(self, g, x, y):
        x, y = int(x) // 2 * 2, int(y) // 2 * 2
        return [g.index(x + dx, y + dy) for dx in (0, 1) for dy in (0, 1)]

    def write_ground(self, g, x, y, kind):
        for i in self.chunk(g, x, y):
            g.struct["node_terrain_ground_kind"][i] = kind
            g.struct["node_terrain_is_watered"][i] = False
            g.struct["node_terrain_variant"][i] = None
        return True

    def water_chunk(self, grid, x, y, wet=True):
        for i in self.chunk(self.engine.grids[grid["location_id"]], x, y):
            grid["node_terrain_is_watered"][i] = bool(wet)

    def can_water(self, grid, ni):
        return grid["node_terrain_ground_kind"][ni] == GROUND["Soil"] and not grid["node_terrain_is_watered"][ni]


class GroundDriver(Driver):

    def __init__(self, game):
        super().__init__(game)
        self.node.interp.call("mistrimulti_terrain_register_events")

    def tick(self, now):
        self.node.interp.call("mistrimulti_watch_changes")
        self.node.interp.call("mistrimulti_terrain_resync")
        if self.node.slot == 0:
            self.node.interp.call("mistrimulti_stream_terrain")
        super().tick(now)


def morning(game):
    game.feature = GroundDriver(game)
    e = game.node.engine
    e.rng = random.Random(1000 + game.slot)
    e.ground(0, *FIELD, "Dirt")
    e.enter(0)
    return game


def make(seed, guests=1, size=20, **faults):
    farm.W = size
    world = World(seed, {i: GroundNode for i in range(guests + 1)}, **faults)
    for game in world.games.values():
        morning(game)
    return world


def stand(world, slot, x, y):
    world.games[slot].feature.x, world.games[slot].feature.y = x * 8, y * 8
    world.run(500)


def use(world, slot, tool, x, y):
    """One use of a tool or a seed: the mod's filters, then the game's own rule for the tile."""
    node = world.games[slot].node
    e = node.engine
    g = e.grids[0]
    i = g.index(x, y)
    kind, thing = g.struct["node_terrain_ground_kind"][i], g.struct["node_parent"][i]
    crop = thing is not None and thing["prototype"].category_id == CAT["Crop"]
    if tool == SEED:
        if kind != GROUND["Soil"] or thing is not None:
            return False
        e.put(0, "turnip", x, y, stage=0)
        return True
    cells = S(count=lambda: 1, get=lambda k: vec(x, y))
    ctx = S(item=S(item_id=ITEM_ID["shovel"], prototype=S(tool_type=TOOL[tool], quality=0)), range_pattern=0)
    node.interp.call("mistrimulti_tool_targets", cells, ctx)
    if tool == "Hoe":
        if kind == GROUND["Grass"] or crop:
            return False
        node.write_ground(g, x, y, GROUND["Dirt" if kind == GROUND["Soil"] else "Soil"])
    elif tool == "Shovel":
        if crop:
            return False
        node.write_ground(g, x, y, GROUND["Dirt" if kind == GROUND["Grass"] else "Grass"])
    else:
        if not node.can_water(g.struct, i):
            return False
        node.water_chunk(g.struct, x, y)
    return True


def tile(world, slot, x, y):
    g = world.games[slot].node.engine.grids[0]
    i = g.index(x, y)
    what = world.games[slot].node.engine.at(0, x, y)
    return (KINDS[g.struct["node_terrain_ground_kind"][i]], g.struct["node_terrain_is_watered"][i],
            None if what is None else farm.OBJECTS[what["object_id"]][0])


def settle(world, ok, ms=4000):
    end = world.clock.ms + ms
    while not ok() and world.clock.ms < end:
        world.run(100)


def everywhere(world, x, y, want, why):
    seen = lambda: {slot: tile(world, slot, x, y) for slot in world.games}
    settle(world, lambda: all(t == want for t in seen().values()))
    assert all(t == want for t in seen().values()), f"{why}: wanted {want}, got {seen()}"


def clean(world):
    world.run(800)
    assert_clean(world)


def bag(world, slot, item):
    return world.games[slot].node.engine.inventory.get(item, 0)


def test_shovel():
    world = make(3, guests=2, loss=0.05, jitter=30)
    world.run(2000)
    for slot, x in ((1, 18), (0, 0)):
        stand(world, slot, x, 10)
        for kind in ("Dirt", "Grass", "Dirt"):
            assert use(world, slot, "Shovel", x, 10)
            everywhere(world, x, 10, (kind, False, None), f"player {slot} dug the tile to {kind}")
    world.run(1000)
    everywhere(world, 18, 10, ("Dirt", False, None), "a second later")
    clean(world)
    print("PASS: grass dug to dirt and filled again, by a guest and by the host, is the same in every game")


def test_new_bed():
    world = make(4, guests=2, loss=0.05, jitter=30)
    world.run(2000)
    stand(world, 1, 18, 10)
    for tool, want in (("Shovel", ("Dirt", False, None)), ("Hoe", ("Soil", False, None)),
                       (SEED, ("Soil", False, "turnip")), ("WateringCan", ("Soil", True, "turnip"))):
        assert use(world, 1, tool, 18, 10), tool
        everywhere(world, 18, 10, want, f"after the guest's {tool}")
    before = {"x": 18, "y": 10, "g": GROUND["Soil"], "w": True}
    world.games[1].node.call("mistrimulti_event_request", "terrain", {"tiles": [dict(before, g=GROUND["Grass"], w=False)], "before": before})
    world.run(1500)
    everywhere(world, 18, 10, ("Soil", True, "turnip"), "a guest asks for grass under a crop")
    assert bag(world, 1, SEED) == 0, "the seeds came back"
    clean(world)
    print("PASS: a guest digs, hoes, sows and waters new ground; a crop keeps its soil")


def test_late_joiner():
    world = make(5, guests=0)
    world.run(300)
    for x, y, times in ((18, 10, 1), (6, 10, 1), (8, 12, 2)):
        for _ in range(times):
            assert use(world, 0, "Shovel", x, y)
            world.run(300)
    morning(world.start(1, GroundNode))
    world.run(2000)
    stand(world, 1, 12, 12)
    assert use(world, 1, "Shovel", 12, 12)
    world.run(1000)
    morning(world.start(2, GroundNode))     # its farm is this morning's
    world.run(2000)
    for x, y, kind in ((18, 10, "Dirt"), (6, 10, "Grass"), (8, 12, "Dirt"), (12, 12, "Grass")):
        everywhere(world, x, y, (kind, False, None), "ground dug before a friend joined")
    clean(world)
    print("PASS: who joins later today finds the ground dug by a host alone and by a guest")


def test_far_away():
    world = make(6, size=48, jitter=30)
    host, guest = (world.games[i].node.engine for i in range(2))
    world.run(1500)
    stand(world, 1, 2, 24)
    spots = [(name, 2 + 2 * tiles, y) for tiles in (8, 12, 20) for name, y in (("fence", 24), ("oak", 30))]
    for name, x, y in spots:
        guest.put(0, name, x, y, **({"stage": 0} if name == "oak" else {"cardinal_index": 0}))
    world.run(2500)
    gone = [s for s in spots if host.at(0, *s[1:]) is None or guest.at(0, *s[1:]) is None]
    assert not gone, f"placed from 2,24 and gone: {gone}"
    assert bag(world, 1, "fence_item") == 0 and bag(world, 1, "sapling_oak") == 0, "given back and still there"
    clean(world)
    print("PASS: a guest's fences and saplings 8, 12 and 20 tiles away stay")


def test_widest_swing():
    for tool, thing in (("pickaxe_gold", "stone"), ("axe_gold", "oak_stump")):
        world = make(7)
        host, guest = (world.games[i].node.engine for i in range(2))
        cells = [(x, y) for x in range(4, 16, 2) for y in range(2, 20, 2)]
        for e in (host, guest):
            for x, y in cells:
                e.put(0, thing, x, y, hitpoints=1)
        world.run(1500)
        stand(world, 1, 9, 1)
        for _ in range(8):      # the filter runs each step until the blow
            farm.swing(world.games[1], tool, cells, pattern=5)
            world.games[1].node.rt["ticks"] += 1
        left = lambda: [c for c in cells if host.at(0, *c) is not None or guest.at(0, *c) is not None]
        settle(world, lambda: not left())
        assert not left(), f"{tool}: missed {left()}"
        clean(world)
    print("PASS: a guest's fully charged axe and pickaxe (6 by 9) reach the last row")


def test_soil_under_things():
    world = make(8)
    for game in world.games.values():
        game.node.engine.ground(0, 10, 10, 16, 12, "Soil")
        for x, name in ((10, "weed"), (12, "sprinkler"), (14, "turnip")):
            game.node.engine.put(0, name, x, 10)
    world.run(1500)
    stand(world, 1, 12, 9)
    for slot, x, name in ((1, 10, "weed"), (0, 12, "sprinkler")):
        for kind in ("Dirt", "Soil", "Dirt"):
            assert use(world, slot, "Hoe", x, 10)
            everywhere(world, x, 10, (kind, False, name), f"player {slot} hoes under a {name}")
    assert not use(world, 1, "Hoe", 14, 10)
    everywhere(world, 14, 10, ("Soil", False, "turnip"), "hoed under a crop")
    clean(world)
    print("PASS: soil under a weed or a sprinkler can be hoed back to dirt, by a guest and by the host")


def test_sown_before_leaving():
    world = make(9)
    host, guest = (world.games[i].node.engine for i in range(2))
    for e in (host, guest):
        e.ground(0, 10, 10, 12, 12, "Soil")
    world.run(1500)
    stand(world, 1, 12, 9)
    assert use(world, 1, SEED, 10, 10)
    guest.put(0, "grass_small", 2, 10)
    guest.put(0, "fence", 14, 2, cardinal_index=0)
    world.games[1].feature.room = "town:undefined"
    guest.enter(1)
    world.run(2500)
    for x, y in ((10, 10), (2, 10), (14, 2)):
        assert host.at(0, x, y) is not None and guest.at(0, x, y) is not None, f"{x},{y}: gone after leaving the farm"
    assert guest.inventory == {}, guest.inventory
    clean(world)
    print("PASS: seeds, grass and a fence put down just before leaving the farm stay")


def ready_like_the_game(world, slot, late=400):
    """The frame says active only while this player is ready: not without the host, nor just after it is back."""
    game = world.games[slot]
    plain, back = game.feature.frame, [0]

    def frame():
        f = dict(plain())
        if not game.node.rt["mask"] & 1:
            back[0] = world.clock.ms + late
        f["active"] = world.clock.ms >= back[0]
        return f if f["active"] else {k: v for k, v in f.items() if k not in ("room", "x", "y")}
    game.feature.frame = frame
    return back


def test_sown_around_an_outage():
    for before, cut, leave in ((0, 13000, True), (-500, 25000, False), (-6000, 8000, True), (None, 600, True)):
        world = make(9)
        host, guest = (world.games[i].node.engine for i in range(2))
        for e in (host, guest):
            e.ground(0, 10, 10, 14, 12, "Soil")
        world.run(1500)
        back = ready_like_the_game(world, 1)
        stand(world, 1, 12, 9)
        if before is not None and before < 0:
            world.net.partition(0, 1)
            world.run(-before)
        assert use(world, 1, SEED, 10, 10) and use(world, 1, SEED, 12, 10)
        guest.put(0, "fence", 14, 2, cardinal_index=0)
        if leave:
            world.games[1].feature.room = "town:undefined"
            guest.enter(1)
        if before is None:      # no outage: through a door while the other room loads
            back[0] = world.clock.ms + cut
        else:
            world.net.partition(0, 1)
        world.run(cut)
        world.net.partition(0, 1, False)
        world.run(8000)
        seeds = sum(host.at(0, x, 10) is not None for x in (10, 12)) + bag(world, 1, SEED)
        fences = (host.at(0, 14, 2) is not None) + bag(world, 1, "fence_item")
        assert (seeds, fences) == (2, 1), f"{before}, {cut} ms, leaves {leave}: {seeds} of 2 seeds and {fences} of 1 fence are left"
        clean(world)
    print("PASS: what a guest plants just before or during an outage or a door stays or comes back")


def test_fence_picked_up_in_an_outage():
    world = make(9)
    host, guest = (world.games[i].node.engine for i in range(2))
    for e in (host, guest):
        e.put(0, "fence", 14, 2, cardinal_index=0)
    world.run(1500)
    ready_like_the_game(world, 1)
    stand(world, 1, 12, 5)
    world.net.partition(0, 1)
    world.run(500)
    guest.grids[0].erase(guest.at(0, 14, 2))
    guest.inventory["fence_item"] = 1
    world.run(13000)
    world.net.partition(0, 1, False)
    world.run(8000)
    left = [e.at(0, 14, 2) is not None for e in (host, guest)]
    assert left == [False, False] and bag(world, 1, "fence_item") == 1, f"in the world {left}, in the bag {bag(world, 1, 'fence_item')}"
    clean(world)
    print("PASS: a fence a guest picks up during an outage is there once")


if __name__ == "__main__":
    for name in ARGS or [n for n in list(globals()) if n.startswith("test_") and callable(globals()[n])]:
        globals()[name]()
