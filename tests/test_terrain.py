"""Soil and water (MistriMultiTerrain.gml) when the game waters by itself: the rain spell and the day change.

    python3 tests/test_terrain.py

MistriMultiTerrain.gml runs unmodified on the event layer over the simulated helpers and network, with the farm grid of
tests/test_event_features.py. The game's own watering is stubbed after Water.gml, Spells.gml and Grid.gml (new_day). The host's
soil decides which crops grow overnight (Grid.gml new_day grows a crop only on watered soil), so a guest that sees a tile wet
which the host has dry does not water it, and that crop does not grow.
"""
from event_sim import World
import gml_subset as gml
from test_event_features import FeatureNode, Driver, SOIL, can_water_node

BED = [(x, y) for x in range(4, 16, 2) for y in range(4, 10, 2)]      # a tilled bed on the farm, the same in every save


class WeatherNode(FeatureNode):
    def builtins(self):
        b = super().builtins()
        self.weather = gml.GStruct(under_spell=False)
        self.day = 1
        b.update(WEATHER=self.weather, water_all=self.water_all, total_days=lambda: self.day, GRID=self.grid.struct,
                 can_water_node=can_water_node)
        return b

    def water_all(self, grid, crops_only=False):
        """Water.gml water_all: every soil tile is watered."""
        kinds, wet = grid["node_terrain_ground_kind"], grid["node_terrain_is_watered"]
        for i in range(len(kinds)):
            if kinds[i] == SOIL:
                wet[i] = True

    def cast_rain(self):
        """Spells.gml, Spell.SummonRain on the farm: WEATHER.under_spell, then set_weather(HeavyInclement) runs water_all(GRID)."""
        self.weather["under_spell"] = True
        self.water_all(self.grid.struct)

    def new_day(self, day, wet=()):
        """Grid.gml new_day: all soil dried, then a few tiles watered again by Perk.WellWatered (this game's own perk and
        chance) or by the day's rain (WEATHER.on_new_day, from this game's forecast); WEATHER.under_spell ends."""
        for x, y in BED:
            self.grid.water(self.grid.struct, x, y, (x, y) in wet)
        self.weather["under_spell"] = False
        self.day = day


class WeatherDriver(Driver):
    """MistriMultiBoot.gml's tick for soil and water: the host streams, every game watches its own changes."""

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
    """A guest's rain spell on the farm watered only its own copy of the soil: the host's stayed dry, the crops did not grow,
    and the host's next snapshot (a room change) dried the guest's again. The host's own spell reached the guests only when the
    host next changed rooms. A spell cast somewhere else does not water the farm."""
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
    g2.weather["under_spell"] = True                           # cast in the town: it rains there, the farm is not watered
    world.run(6000)
    assert not any(wet(host)) and not any(wet(g1)), "a rain spell in the town watered the farm"
    g2.call("mistrimulti_event_request", "terrain_rain", {})    # a forged one: guest 2 is not on the farm
    g2.call("mistrimulti_event_request", "terrain_rain", {"l": 7})
    world.run(6000)
    assert not any(wet(host)) and not any(wet(g1)), "the host rained on the farm for a guest who is not there"
    check_clean(world)
    print("PASS: a rain spell on the farm, by a guest or the host, waters every player's farm; one cast elsewhere does not")


def test_guest_morning_soil():
    """Each game runs its own new_day(), whose morning soil depends on that game's perks, chances and forecast. The host sends its
    soil after its own new_day() and when it changes rooms; a guest whose new_day() runs after that (it left the end-of-day menu
    later) kept its own morning soil: a tile it has wet and the host dry is not watered, and that crop does not grow."""
    world = make_world(62, loss=0.03, jitter=30)
    host, g1, g2 = (world.games[i].node for i in range(3))
    world.run(4000)
    host.new_day(2, wet={BED[0]})                              # the host's Well Watered perk kept one tile wet
    host.rt["snapshot_pending"] = True                         # MistriMultiBoot.gml: game.new_day and room changes on the host
    world.run(6000)
    assert wet(g1) == wet(host) and wet(g2) == wet(host)
    g1.new_day(2, wet={BED[5], BED[6]})                        # guest 1 leaves the end-of-day menu later: its own perk and chance
    g2.new_day(2, wet=set(BED))                                # guest 2's own forecast had rain on the season's first day
    world.run(8000)
    for who, n in (("guest 1", g1), ("guest 2", g2)):
        assert wet(n) == wet(host), (who, "the guest kept its own morning soil", wet(n), wet(host))
    check_clean(world)
    print("PASS: a guest's own new day ends with the host's soil")


if __name__ == "__main__":
    import sys as _sys
    if len(_sys.argv) > 1:
        for _name in _sys.argv[1:]:
            globals()[_name]()
        raise SystemExit(0)
    test_rain_spell()
    test_guest_morning_soil()
