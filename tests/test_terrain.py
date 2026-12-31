from event_sim import World
import gml_subset as gml
from test_event_features import FeatureNode, Driver, SOIL, can_water_node

BED = [(x, y) for x in range(4, 16, 2) for y in range(4, 10, 2)]


class WeatherNode(FeatureNode):
    def builtins(self):
        b = super().builtins()
        self.weather = gml.GStruct(under_spell=False)
        self.day = 1
        b.update(WEATHER=self.weather, water_all=self.water_all, total_days=lambda: self.day, GRID=self.grid.struct,
                 can_water_node=can_water_node)
        return b

    def water_all(self, grid, crops_only=False):
        kinds, wet = grid["node_terrain_ground_kind"], grid["node_terrain_is_watered"]
        for i in range(len(kinds)):
            if kinds[i] == SOIL:
                wet[i] = True

    def cast_rain(self):
        self.weather["under_spell"] = True
        self.water_all(self.grid.struct)

    def new_day(self, day, wet=()):
        for x, y in BED:
            self.grid.water(self.grid.struct, x, y, (x, y) in wet)
        self.weather["under_spell"] = False
        self.day = day


class WeatherDriver(Driver):

    def tick(self, now):
        super().tick(now)
        self.node.interp.call("mistrimulti_watch_changes")
        if "mistrimulti_terrain_resync" in self.node.interp.functions:
            self.node.interp.call("mistrimulti_terrain_resync")


def make_world(seed, guests=2, **faults):
    world = World(seed, {i: WeatherNode for i in range(guests + 1)}, **faults)
    for game in world.games.values():
        game.feature = WeatherDriver(game)
        for x, y in BED:
            game.node.grid.write_ground(x, y, SOIL)
    return world


def wet(node):
    return [node.grid.tile(x, y)[1] for x, y in BED]


def check_clean(world):
    for game in world.games.values():
        debug = game.node.call("mistrimulti_events_debug")
        assert debug["errors"] == 0 and debug["backlog"] == 0, (game.slot, debug, game.warnings[:3])


def test_rain_spell():
    world = make_world(61, loss=0.05, jitter=40)
    host, g1, g2 = (world.games[i].node for i in range(3))
    world.run(4000)
    assert not any(wet(host)) and not any(wet(g1))
    g1.cast_rain()
    world.run(6000)
    for who, n in (("host", host), ("guest 1", g1), ("guest 2", g2)):
        assert all(wet(n)), (who, "the guest's rain spell did not water the farm", wet(n))
    for n in (host, g1, g2):
        n.new_day(2)
    world.run(3000)
    host.cast_rain()
    world.run(6000)
    for who, n in (("guest 1", g1), ("guest 2", g2)):
        assert all(wet(n)), (who, "the host's rain spell did not reach the guest", wet(n))
    for n in (host, g1, g2):
        n.new_day(3)
    world.run(3000)
    world.games[2].feature.room = "town:undefined"
    g2.interp.builtins["CURRENT_LOCATION_ID"] = 1
    g2.interp.builtins["GRID"] = gml.GStruct(location_id=1, dyn_index=None)
    g2.weather["under_spell"] = True
    world.run(6000)
    assert not any(wet(host)) and not any(wet(g1)), "a rain spell in the town watered the farm"
    g2.call("mistrimulti_event_request", "terrain_rain", {})
    g2.call("mistrimulti_event_request", "terrain_rain", {"l": 7})
    world.run(6000)
    assert not any(wet(host)) and not any(wet(g1)), "the host rained on the farm for a guest who is not there"
    check_clean(world)
    print("PASS: a rain spell on the farm, by a guest or the host, waters every player's farm; one cast elsewhere does not")


def test_guest_morning_soil():
    world = make_world(62, loss=0.03, jitter=30)
    host, g1, g2 = (world.games[i].node for i in range(3))
    world.run(4000)
    host.new_day(2, wet={BED[0]})
    host.rt["snapshot_pending"] = True
    world.run(6000)
    assert wet(g1) == wet(host) and wet(g2) == wet(host)
    g1.new_day(2, wet={BED[5], BED[6]})
    g2.new_day(2, wet=set(BED))
    world.run(8000)
    for who, n in (("guest 1", g1), ("guest 2", g2)):
        assert wet(n) == wet(host), (who, "the guest kept its own morning soil", wet(n), wet(host))
    check_clean(world)
    print("PASS: a guest's own new day ends with the host's soil")


LOOK_USE, GRASS = 30, 3
LOOKS = dict(DirtNormal=64, DirtVariantOne=128, DirtVariantTwo=192, DirtVariantThree=256, GrassNormal=66,
             FlowerVariantOne=134, FlowerVariantTwo=135, GrassVariantOne=136, GrassVariantTwo=137)


def look_world(seed, **faults):
    world = make_world(seed, **faults)
    for game in world.games.values():
        n = game.node
        n.rt["enabled"] = True
        n.select = gml.GStruct(x=0, y=0)
        n.interp.builtins.update(ItemUse=gml.GStruct(PlaceTile=LOOK_USE), MainExteriorTileIndexes=gml.GStruct(**LOOKS),
                                 GroundKind=gml.GStruct(Dirt=1, Soil=SOIL, Grass=GRASS), obj_ari=gml.GStruct(cell_select=n.select))
        n.grid.struct["node_terrain_ground_kind"][20 * 40 + 20] = GRASS
    return world


def look(node, x, y):
    return node.grid.struct["node_terrain_variant"][y * 40 + x]


def lay(node, x, y, index, ground=1, works=True):
    # the game's use_item(): the guard, then the tile gets its look
    node.select["x"], node.select["y"] = x, y
    item = gml.GStruct(prototype=gml.GStruct(use=LOOK_USE, tile_placement=gml.GStruct(index=index, ground_kind=ground)))
    node.interp.call("mistrimulti_terrain_use_guard", item)
    if works:
        node.grid.struct["node_terrain_variant"][y * 40 + x] = index


def test_laid_ground():
    world = look_world(63, loss=0.05, jitter=30)
    host, g1, g2 = (world.games[i].node for i in range(3))
    for n in (host, g1, g2):
        n.grid.struct["node_terrain_variant"][24 * 40 + 24] = 192
    world.run(6000)
    assert look(g1, 24, 24) == 192 and look(g2, 24, 24) == 192, "the farm's laid ground is wiped for a guest who joins"
    lay(g1, 10, 10, 128)
    lay(host, 12, 12, 256)
    lay(g2, 20, 20, 134, GRASS)
    lay(g2, 14, 14, 128, works=False)
    world.run(5000)
    for n in (host, g1, g2):
        assert (look(n, 10, 10), look(n, 12, 12), look(n, 20, 20), look(n, 14, 14)) == (128, 256, 134, None), \
            (n.slot, look(n, 10, 10), look(n, 12, 12), look(n, 20, 20), look(n, 14, 14))
    for bad in ({"x": 16, "y": 16, "g": 1, "v": 7}, {"x": 17, "y": 16, "g": 1, "v": 128}, {"x": 16, "y": 16, "g": GRASS, "v": 134},
                {"x": 16, "y": 16, "g": 1, "v": "128"}, {"x": 900, "y": 16, "g": 1, "v": 128}, 5):
        g1.call("mistrimulti_event_request", "terrain_look", bad)
    # a guest that joins later today, with a world from this morning
    for x in (10, 12, 20):
        g2.grid.struct["node_terrain_variant"][x * 40 + x] = None
    g2.call("mistrimulti_events_reset")
    world.run(6000)
    assert (look(g2, 10, 10), look(g2, 12, 12), look(g2, 20, 20)) == (128, 256, 134), "ground laid today is missing for a guest who joins later"
    world.games[1].feature.x = -5000
    lay(g1, 18, 18, 128)
    world.run(5000)
    assert look(host, 16, 16) is None and look(host, 18, 18) is None and look(g2, 18, 18) is None
    check_clean(world)
    print("PASS: laid ground: everybody sees it, a guest's stays in the host's farm, a farm update does not wipe it")


PQ = 1


def test_flowers_the_host_laid_alone():
    world = look_world(63, jitter=20)
    host, g1, g2 = (world.games[i].node for i in range(3))
    for g in (1, 2):
        world.net.partition(0, g)
    world.run(3000)
    assert host.mask == 0
    lay(host, 20, 20, 134, GRASS)
    world.run(3000)
    for g in (1, 2):
        world.net.partition(0, g, False)
    for n in (g1, g2):
        n.call("mistrimulti_events_reset")
        n.grid.struct["node_terrain_variant"][20 * 40 + 20] = None
    world.run(9000)
    assert look(g1, 20, 20) == look(host, 20, 20) == look(g2, 20, 20), (look(g1, 20, 20), look(host, 20, 20))
    print("PASS: flowers the host laid while alone are there for a friend who joins later that day")


def test_green_thumb():
    world = make_world(5)
    host, g1, g2 = (world.games[i].node for i in range(3))
    world.run(4000)
    for who, (x, y) in zip((g1, host), BED):
        who.call("mistrimulti_terrain_sown", who.grid.struct, x, y)
        world.run(300)
        who.grid.water(who.grid.struct, x, y, True)
        world.run(4000)
        assert all(n.grid.tile(x, y)[1] for n in (host, g1, g2)), "the water of Green Thumb stayed in one game"
    check_clean(world)
    print("PASS: a tile the Green Thumb perk waters while sowing is wet in every game")


def test_priestess_quarters_bed():
    from test_event_features import Grid
    world = make_world(64, loss=0.03, jitter=30)
    beds = []
    for game in world.games.values():
        n, bed = game.node, Grid()
        bed.struct["location_id"] = PQ
        n.interp.builtins["GRIDS"] = gml.GArray([n.grid.struct, bed.struct])
        n.interp.builtins["LocationId"] = gml.GStruct(Farm=0, PriestessQuarters=PQ, Dungeon=2, LEN=3)
        n.interp.builtins["location_id_to_string"] = lambda i: ["farm", "pq"][int(i)]
        n.interp.builtins.update(CURRENT_LOCATION_ID=PQ, GRID=bed.struct, ToolType=gml.GStruct(Hoe=1, WateringCan=2, Shovel=3))
        n.rt["enabled"] = True
        game.feature.room, game.feature.x, game.feature.y = "pq:undefined", 80, 80
        beds.append(bed)
    host, g1, g2 = (world.games[i].node for i in range(3))
    world.run(4000)
    cell = gml.GStruct(x=10, y=10)
    cells = gml.GStruct(count=lambda: 1, get=lambda i: cell)
    for tool, ground, wet in ((1, SOIL, False), (2, SOIL, True)):
        g1.call("mistrimulti_tool_targets", cells, gml.GStruct(item=gml.GStruct(prototype=gml.GStruct(tool_type=tool))))
        beds[1].write_ground(10, 10, ground)
        beds[1].water(beds[1].struct, 10, 10, wet)
        world.run(5000)
        for who, bed in (("host", beds[0]), ("guest 2", beds[2])):
            assert bed.tile(10, 10) == (ground, wet), (who, "the guest's bed stayed in its own game", bed.tile(10, 10))
    g1.cast_rain()
    beds[1].water(beds[1].struct, 10, 10, False)
    beds[0].water(beds[0].struct, 10, 10, False)
    world.run(5000)
    assert beds[0].tile(10, 10) == (SOIL, False), "a rain spell watered the indoor bed"
    check_clean(world)
    print("PASS: the hoed and watered magic key bed in the priestess quarters is the same in every game")


if __name__ == "__main__":
    import sys as _sys
    if len(_sys.argv) > 1:
        for _name in _sys.argv[1:]:
            globals()[_name]()
        raise SystemExit(0)
    test_rain_spell()
    test_guest_morning_soil()
    test_laid_ground()
    test_priestess_quarters_bed()
    test_flowers_the_host_laid_alone()
    test_green_thumb()
