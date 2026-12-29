"""The migrated features (farm terrain, player records) on the event layer, running their real GML.

    python3 tests/test_event_features.py

MistriMultiTerrain.gml, MistriMultiPlayerSync.gml, MistriMultiIdentity.gml and MistriMultiProgress.gml run unmodified in
tests/gml_subset.py on top of MistriMultiEvents.gml, over the simulated helpers and network of
tests/event_sim.py. Only the engine is stubbed: a small farm grid, and the player-record storage and
validation functions of MistriMultiPlayerData.gml (which need the real game). This checks the handler
wiring, the request/result flow and the record transfer; it does not replace testing in the game.

MistriMultiClock.gml runs the same way (ClockNode): the game's clock, bed, pass-out and end-of-day flow are
simulated frame by frame (see docs/SYNC-CLOCK.md).
"""
import json

from event_sim import GmlNode, World
import gml_subset as gml
from hud_fake import FakeAnchor, ALIGN, LAYERS

DIRT, SOIL, GROUND = 1, 2, 1
SIZE = 40


class Grid:
    """The fields and methods of the game's farm grid that MistriMultiTerrain.gml uses."""

    def __init__(self):
        cells = SIZE * SIZE
        self.struct = gml.GStruct(
            dims=gml.GStruct(x=SIZE, y=SIZE), is_setup=False, location_id=0, dyn_index=None,
            node_terrain_kind=gml.GArray([GROUND] * cells),
            node_terrain_ground_kind=gml.GArray([DIRT] * cells),
            node_terrain_is_watered=gml.GArray([False] * cells),
            node_object_id=gml.GArray([None] * cells), node_rug_id=gml.GArray([None] * cells),
            node_index_for_cell=lambda x, y: int(y) * SIZE + int(x),
            write_ground=self.write_ground, update_tilemap_for_node=lambda x, y: None)

    def write_ground(self, x, y, g):
        self.struct["node_terrain_ground_kind"][int(y) * SIZE + int(x)] = g

    def water(self, grid, x, y, wet):
        grid["node_terrain_is_watered"][int(y) * SIZE + int(x)] = bool(wet)

    def tile(self, x, y):
        i = y * SIZE + x
        return (self.struct["node_terrain_ground_kind"][i], self.struct["node_terrain_is_watered"][i])


NPCS_LEN = 4


class FeatureNode(GmlNode):
    extra_files = ("MistriMultiBuildings.gml", "MistriMultiTerrain.gml", "MistriMultiPlayerSync.gml", "MistriMultiIdentity.gml", "MistriMultiProgress.gml", "MistriMultiHearts.gml", "MistriMultiCharPicker.gml")

    def builtins(self):
        self.grid = Grid()
        self.store = {}            # uid -> {"revision", "data"} (host's player records)
        self.dings = []            # heart level-up animations shown
        self.reports = []          # report_hearts calls
        self.calls = []
        self.achievements = []     # refresh_achievements calls
        self.most_liked = 0        # T2R.write_most_liked_npc calls
        mist = gml.GStruct(is_running=lambda: False)
        self.buildings = []        # the farm's buildings that have an inside (tests that need them add some)
        self.dyn_grids = {}        # dyn_index -> the inside's grid
        return {
            "GRIDS": gml.GArray([self.grid.struct]), "LocationId": gml.GStruct(Farm=0, Dungeon=2, LEN=3),
            "DYNAMIC_GRIDS": gml.GStruct(get=lambda i: self.dyn_grids.get(int(i)), count=lambda: max(self.dyn_grids, default=-1) + 1),
            "get_buildings": lambda: gml.GStruct(count=lambda: len(self.buildings), get=lambda i: self.buildings[int(i)]),
            "PlayerBuildingKind": gml.GStruct(Stable=0, Greenhouse=1, MiniMuseum=2),
            "TerrainKind": gml.GStruct(Ground=GROUND), "GroundKind": gml.GStruct(Dirt=DIRT, Soil=SOIL),
            "CURRENT_LOCATION_ID": 0, "water_chunk": self.grid.water,
            "location_id_to_string": lambda i: "farm", "point_distance": lambda a, b, c, d: ((a - c) ** 2 + (b - d) ** 2) ** 0.5,
            "string_replace_all": lambda s, a, b: s.replace(a, b), "file_exists": lambda path: False,
            "MIST": mist, "ARI": gml.GStruct(name="test"),
            "mistrimulti_player_load": lambda uid: gml.from_json(self.store[uid]) if uid in self.store else None,
            "mistrimulti_player_path": lambda uid: "players/" + uid,
            "mistrimulti_player_valid": lambda data, uid, world: isinstance(data, dict) and data.get("uid") == uid
                and data.get("world") == world,
            "mistrimulti_player_store": self.player_store,
            "mistrimulti_player_restore": lambda data: self.calls.append(("restore", json.loads(gml.to_json(data)))) or True,
            "mistrimulti_player_capture": lambda: gml.GStruct(captured=True),
            "mistrimulti_player_fresh": self.player_fresh,
            "NPCS": gml.GArray([self.make_npc(i) for i in range(NPCS_LEN)]), "NpcId": gml.GStruct(LEN=NPCS_LEN),
            # The game's npc_heart_level_to_points over the test's heart table (100 points a level, like make_npc's heart_level).
            "npc_heart_level_to_points": lambda level: int(level) * 100,
            "Menu": gml.GStruct(Dingaling=7),
            "Requirement": gml.GStruct(ReachedHeartLevel=5),
            "refresh_achievements": lambda f: self.achievements.append(list(f)),
            "T2R": gml.GStruct(write_most_liked_npc=self.count_most_liked),
            "ANCHOR": gml.GStruct(get_menu=lambda m: gml.GStruct(
                create_heart_dingaling=lambda i, old: self.dings.append((i, old)))),
        }

    def add_building(self, x, y, dyn, kind=0):
        """A building on the farm with its inside, a dynamic grid under this game's own number."""
        inside = gml.GStruct(location_id=0, dyn_index=dyn, dims=gml.GStruct(x=SIZE, y=SIZE))
        building = gml.GStruct(top_left_x=x, top_left_y=y, dyn_index=dyn,
                               prototype=gml.GStruct(player_building_kind=kind, location_id=0))
        self.buildings.append(building)
        self.dyn_grids[dyn] = inside
        return inside

    def count_most_liked(self):
        self.most_liked += 1

    def make_npc(self, i):
        npc = gml.GStruct(id=i, heart_points=0)
        # Npc.heart_level: the level of the points (NaN points give a NaN level, as in GameMaker).
        npc["heart_level"] = lambda: npc["heart_points"] if npc["heart_points"] != npc["heart_points"] \
            else min(int(npc["heart_points"] // 100), 10)
        npc["report_hearts"] = lambda: self.reports.append(i)
        return npc

    def player_store(self, uid, revision, data):
        self.store[uid] = {"revision": revision, "data": json.loads(gml.to_json(data))}
        return True

    def player_fresh(self):
        self.calls.append(("fresh",))
        self.rt["player_ready"] = True

    def setup(self):
        self.rt.update(uid=f"local:{self.slot:032x}", dirty_world=False, apply_depth=0, snapshot_pending=False,
                       terrain_cursor=-1, world_key="world_1", player_ready=self.slot == 0, player_revision=0,
                       player_saved_revision=0, player_signature="", player_error="", player_request="",
                       player_sessions=gml.GArray([None] * 8), warning="")
        self.interp.call("mistrimulti_progress_initialize")


class Driver:
    """What MistriMultiBoot.gml's tick does for these features, plus the peer fields features validate."""

    def __init__(self, game, room="farm:undefined", x=80, y=80):
        self.game, self.node = game, game.node
        self.room, self.x, self.y = room, x, y
        self.node.interp.call("mistrimulti_terrain_register_events")
        self.node.interp.call("mistrimulti_player_register_events")

    def frame(self):
        rt = self.node.rt
        return {"epoch": rt["epoch"], "uid": rt["uid"], "world": rt["world_key"], "room": self.room,
                "x": self.x, "y": self.y}

    def tick(self, now):
        if self.node.rt["mode"] == "host":
            self.node.interp.call("mistrimulti_stream_terrain")


def make_world(seed, guests=2, **faults):
    world = World(seed, {i: FeatureNode for i in range(guests + 1)}, **faults)
    for game in world.games.values():
        game.feature = Driver(game)
    return world


def request(node, data):
    return node.call("mistrimulti_event_request", "terrain", data)


def test_terrain():
    world = make_world(21, loss=0.05, jitter=40)
    host, guest, other = (world.games[i].node for i in range(3))
    world.run(4000)
    # Host commits reach every guest; the snapshot sent when a game joins covers earlier changes.
    host.grid.write_ground(4, 4, SOIL)
    host.grid.water(host.grid.struct, 4, 4, True)
    host.call("mistrimulti_event_emit", "terrain_commit", {"tiles": [{"x": 4, "y": 4, "g": SOIL, "w": True}]})
    world.run(3000)
    assert guest.grid.tile(4, 4) == (SOIL, True) and other.grid.tile(4, 4) == (SOIL, True)
    # A guest's hoe: a request the host validates and applies once; every guest applies the result.
    dirt = {"x": 10, "y": 10, "g": DIRT, "w": False}
    soil = dict(dirt, g=SOIL)
    rid = request(guest, {"tiles": [soil], "before": dirt})
    assert rid is not None
    world.run(3000)
    assert host.grid.tile(10, 10) == (SOIL, False) and other.grid.tile(10, 10) == (SOIL, False)
    # A conflicting prediction is corrected to the host's state; an out-of-reach request changes nothing.
    request(other, {"tiles": [dict(dirt, w=True)], "before": dirt})
    far = {"x": 30, "y": 30, "g": DIRT, "w": False}
    world.games[2].feature.x = -5000
    request(other, {"tiles": [dict(far, g=SOIL)], "before": far})
    # A guest cannot commit for the host.
    other.call("mistrimulti_event_emit", "terrain_commit", {"tiles": [dict(far, g=SOIL)]})
    world.run(3000)
    assert host.grid.tile(10, 10) == (SOIL, False) and other.grid.tile(10, 10) == (SOIL, False)
    assert host.grid.tile(30, 30) == (DIRT, False) and guest.grid.tile(30, 30) == (DIRT, False)
    # A guest that re-enters its world gets a fresh snapshot of the host's farm.
    guest.grid.write_ground(4, 4, DIRT)
    guest.call("mistrimulti_events_reset")
    world.run(6000)
    assert guest.grid.tile(4, 4) == (SOIL, True), "no snapshot after re-entering"
    for game in world.games.values():
        debug = game.node.call("mistrimulti_events_debug")
        assert debug["errors"] == 0 and debug["backlog"] == 0, (game.slot, debug, game.warnings[:3])
    print("PASS: terrain: host commits, guest requests applied once by the host, conflicts corrected, "
          "out-of-reach and guest commits rejected, snapshot on (re)join")


def test_terrain_refused_late():
    # A request that reaches the host after the guest has walked away (a lost connection) is refused; the guest's own
    # watered tile must not stay wet while the host's stays dry (no growth overnight).
    world = make_world(23)
    host, guest, other = (world.games[i].node for i in range(3))
    world.run(4000)
    for n in (host, guest, other):
        n.grid.write_ground(12, 12, SOIL)
    dry = {"x": 12, "y": 12, "g": SOIL, "w": False}
    for where in ("far", "room"):
        guest.grid.water(guest.grid.struct, 12, 12, True)      # the guest's own watering can
        assert request(guest, {"tiles": [dict(dry, w=True)], "before": dry}) is not None
        if where == "far":
            world.games[1].feature.x = -5000
        else:
            world.games[1].feature.room = "town:undefined"
        world.run(4000)
        assert host.grid.tile(12, 12) == (SOIL, False) and guest.grid.tile(12, 12) == (SOIL, False), (where, guest.grid.tile(12, 12))
        world.games[1].feature.x, world.games[1].feature.room = 80, "farm:undefined"
        world.run(2000)
    print("PASS: terrain: a late request refused for distance or room puts the guest's tile back to the host's")


# ---- Summon Rain: the spell waters a whole grid at once ---------------------------------------------------------------

def can_water_node(grid, ni):
    """Water.gml can_water_node, for ground (there is no lava on the farm or in a greenhouse): dry soil without a rug."""
    return (grid["node_terrain_kind"][ni] == GROUND and grid["node_terrain_ground_kind"][ni] == SOIL
            and not grid["node_terrain_is_watered"][ni] and grid["node_rug_id"][ni] is None)


def cast_summon_rain(node):
    """Spells.gml cast_spell(Spell.SummonRain) in the caster's own game: WEATHER.under_spell = true, then
    WEATHER.set_weather(HeavyInclement), which under the spell runs water_all(GRID) (Weather.gml, Water.gml)."""
    grid = node.grid.struct
    node.weather["under_spell"] = True
    for y in range(0, SIZE, 2):
        for x in range(0, SIZE, 2):
            if can_water_node(grid, y * SIZE + x):
                node.grid.water(grid, x, y, True)


class RainNode(FeatureNode):
    def builtins(self):
        out = super().builtins()
        self.weather = gml.GStruct(under_spell=False, spell_timer=None)
        out.update(GRID=self.grid.struct, WEATHER=self.weather, can_water_node=can_water_node)
        return out


class RainDriver(Driver):
    """MistriMultiBoot.gml's tick for terrain: every game watches its own changes, the host streams."""

    def tick(self, now):
        self.node.interp.call("mistrimulti_watch_changes")
        super().tick(now)


def test_rain_spell_waters_every_copy():
    # Summon Rain waters every dry soil tile of the caster's grid at once (no watering-can swing to watch). The host decides
    # the crops' growth overnight from its own soil, so a guest's rain must water the host's farm, and the host's rain must
    # show on the guests' farms.
    world = World(24, {i: RainNode for i in range(3)}, loss=0.05, jitter=40)
    for game in world.games.values():
        game.feature = RainDriver(game)
    host, guest, other = (world.games[i].node for i in range(3))
    world.run(4000)
    for n in (host, guest, other):
        for x in (12, 14, 16):
            n.grid.write_ground(x, 12, SOIL)
        n.grid.struct["node_rug_id"][12 * SIZE + 16] = 5        # a rug on soil: the game's rain leaves it dry
    cast_summon_rain(guest)
    world.run(6000)
    for n in (host, other):
        assert n.grid.tile(12, 12) == (SOIL, True) and n.grid.tile(14, 12) == (SOIL, True), \
            (n.slot, "the guest's rain did not water this farm (no growth overnight on the host)", n.grid.tile(12, 12))
        assert n.grid.tile(16, 12) == (SOIL, False), (n.slot, "a tile under a rug was watered")
        assert n.grid.tile(10, 10) == (DIRT, False)
    # The host's own rain, later in the day, on newly tilled soil.
    for n in (host, guest, other):
        n.grid.write_ground(20, 20, SOIL)
    guest.weather["under_spell"] = False                        # the guest went in and out of its house (Weather.on_room_start)
    cast_summon_rain(host)
    world.run(8000)
    for n in (guest, other):
        assert n.grid.tile(20, 20) == (SOIL, True), (n.slot, "the host's rain did not reach this farm", n.grid.tile(20, 20))
    for game in world.games.values():
        debug = game.node.call("mistrimulti_events_debug")
        assert debug["errors"] == 0 and debug["backlog"] == 0, (game.slot, debug, game.warnings[:3])
    print("PASS: terrain: Summon Rain cast by a guest waters the host's and every guest's farm; the host's rain reaches the guests")


def test_player_records():
    world = make_world(22, loss=0.05, jitter=40)
    host, guest, other = (world.games[i].node for i in range(3))
    world.run(4000)
    uid = guest.rt["uid"]
    # A new player: the host has no record, so the guest starts fresh.
    assert guest.call("mistrimulti_event_emit", "profile_request", {"world": "world_1", "uid": uid}, 0)
    world.run(3000)
    assert guest.calls == [("fresh",)] and guest.rt["player_error"] == "", guest.rt["player_error"]
    # An exact multi-chunk record upload, stored once and confirmed.
    profile = {"v": 1, "uid": uid, "world": "world_1", "inventory": ["item 日本 " + "x" * 90] * 600}
    guest.rt["player_revision"] = 1
    assert guest.interp.call("mistrimulti_player_send", "profile_update", 0, guest.rt["epoch"], 1, guest.data(profile))
    world.run(8000)
    assert host.store[uid] == {"revision": 1, "data": profile}
    assert guest.rt["player_saved_revision"] == 1
    # The same identity in another slot is refused while the first is connected.
    other.rt["uid"] = uid
    world.run(1500)
    other.call("mistrimulti_event_emit", "profile_request", {"world": "world_1", "uid": uid}, 0)
    world.run(3000)
    assert other.rt["player_error"] == "This player identity is already connected.", other.rt["player_error"]
    # Re-entering the world: the host sends the saved record back, and the guest restores it.
    guest.interp.call("mistrimulti_player_reset_session")
    guest.rt["player_request"] = ""
    world.run(2000)
    guest.call("mistrimulti_event_emit", "profile_request", {"world": "world_1", "uid": uid}, 0)
    world.run(8000)
    assert ("restore", profile) in guest.calls and guest.rt["player_revision"] == 1, guest.calls[-1:]
    # A revision that skips ahead is ignored; nothing replaces the saved record.
    guest.interp.call("mistrimulti_player_send", "profile_update", 0, guest.rt["epoch"], 5, guest.data(dict(profile, x=1)))
    world.run(5000)
    assert host.store[uid]["revision"] == 1
    for game in world.games.values():
        debug = game.node.call("mistrimulti_events_debug")
        assert debug["errors"] == 0 and debug["backlog"] == 0 and debug["blobs"] == 0, (game.slot, debug, game.warnings)
    print("PASS: player records: fresh start, exact multi-chunk upload stored and confirmed, duplicate identity "
          "refused, record restored after re-entry, out-of-order revision ignored")


def test_player_record_answers_survive_a_drop():
    """The host drops a guest (10 s without a packet) and retires what it had queued for it, among that the answers of the
    record handshake. When the same guest session is back, a saved confirmation or a record it never got must be repeated."""
    world = make_world(23, guests=1)
    host, guest = world.games[0].node, world.games[1].node

    def until(condition, label):
        for _ in range(1000):
            if condition():
                return
            world.run(10)
        raise AssertionError(label)

    def outage():
        world.net.block(1, 0)
        world.run(13000)
        assert (host.rt["mask"] & 2) == 0, "the host did not drop the guest"
        # What mistrimulti_player_data_tick does on a guest that lost the host.
        assert (guest.rt["mask"] & 1) == 0
        guest.rt["player_ready"] = False
        world.net.partition(1, 0, False)
        world.run(10000)

    world.run(4000)
    uid = guest.rt["uid"]
    guest.rt["player_request"] = guest.rt["epoch"]
    assert guest.call("mistrimulti_event_emit", "profile_request", {"world": "world_1", "uid": uid}, 0)
    world.run(3000)
    assert guest.calls == [("fresh",)]
    guest.rt["progress_core_loaded"] = guest.rt["progress_loaded"] = True      # as the real fresh start leaves them
    # profile_saved is lost: the host stores the upload, its confirmation never arrives.
    profile = {"v": 1, "uid": uid, "world": "world_1", "n": 1}
    guest.rt["player_revision"] = 1
    guest.rt["player_signature"] = json.dumps(profile)
    assert guest.interp.call("mistrimulti_player_send", "profile_update", 0, guest.rt["epoch"], 1, guest.data(profile))
    world.net.block(0, 1)
    until(lambda: uid in host.store, "the upload did not arrive")
    outage()
    assert guest.rt["player_saved_revision"] == 1, "the confirmation is lost for good: the guest never checkpoints again"
    assert guest.rt["player_ready"] is True, "the guest never checkpoints again: it stayed not ready"
    # profile_record is lost: a guest that re-entered asks, the record is retired before it arrives.
    guest.interp.call("mistrimulti_player_reset_session")
    guest.rt["player_request"] = ""
    guest.rt["player_signature"] = ""
    guest.rt["player_ready"] = False
    world.run(3000)
    world.net.block(0, 1)
    guest.rt["player_request"] = guest.rt["epoch"]
    assert guest.call("mistrimulti_event_emit", "profile_request", {"world": "world_1", "uid": uid}, 0)
    until(lambda: host.rt["player_sessions"][1] is not None and host.rt["player_sessions"][1]["epoch"] == guest.rt["epoch"],
          "the request did not arrive")
    assert not any(c[0] == "restore" for c in guest.calls)
    outage()
    assert ("restore", profile) in guest.calls, "the record is lost for good: the guest waits forever"
    print("PASS: player records: a confirmation or record retired while the host had dropped the guest is repeated")


# ---- clock, weather and the all-player sleep vote (MistriMultiClock.gml) ----------------------------------

HOUR = 3600
DAWN, LAST = 6 * HOUR, 26 * HOUR
EOD_MENU = 7
PLAYER_DUMMY = 9
BED = {"object_id": 1, "prototype": {"bed_kind": 0}, "top_left_x": 4, "top_left_y": 4}


class Popup:
    """The PopupMenu calls the clock file makes: create_button, spawn, close, close_callback."""

    def __init__(self, node, title):
        self.node, self.title, self.buttons, self.open = node, title, [], False
        self.struct = gml.GStruct(create_button=self.create_button, spawn=self.spawn, close=self.close,
                                  close_callback=None, close_requested=False)

    def create_button(self, label, callback=None, args=None):
        self.buttons.append((label, callback, args))

    def spawn(self):
        self.open = True
        self.node.popups.append(self)

    def close(self):
        if not self.open:
            return
        self.open = False
        self.node.popups.remove(self)
        if self.struct["close_callback"] is not None:
            self.node.interp.call_value(self.struct["close_callback"], [], 0)

    def tap(self, label):
        for name, callback, args in self.buttons:
            if name == label:
                self.close()                     # the game closes a popup before running the button
                if callback is not None:
                    self.node.interp.call_value(callback, list(args or []), 0)
                return
        raise AssertionError(f"no button {label} on {self.title}")


class ClockNode(GmlNode):
    """MistriMultiClock.gml with the game's clock, calendar, weather, bed, pass-out and end-of-day flow stubbed.

    The end of day follows the game: end_day() -> (end-of-day menu) -> the player taps Next Day after
    `next_day_delay` ms -> menu.end_sequence() -> new_day() (calendar +1, a new Clock at 6 am, the host saves)
    -> wake up 300 ms later.
    """
    extra_files = ("MistriMultiClock.gml", "MistriMultiHudText.gml")

    def builtins(self):
        self.minutes = 5                     # real minutes per game day (the game's default is 15)
        self.day = 0                         # days since the start; total_days() = day + 1
        self.menu_open = False               # a pausing menu (inventory...)
        self.popups, self.actions, self.new_days, self.notes, self.scenes, self.jumps = [], [], [], [], [], []
        self.saves, self.passouts, self.now, self.next_day_delay = 0, 0, 0, 400
        self.eod, self.ending, self.mist = None, False, False
        self.player_state = 0                # obj_ari's state: PLAYER_DUMMY while the game moves the player (waking up)
        self.hud = FakeAnchor(extras=dict(popup_is_open=lambda: bool(self.popups),
                                          get_menu=lambda kind: self.eod if kind == EOD_MENU else None))
        self.history = []                    # (day, time) after every frame
        self.ari = gml.GStruct(name="test", end_of_day_status=None, end_of_day_sequence=False,
                               used_object_today=gml.GArray([False] * 8), last_bed_used=None)
        self.weather = gml.GStruct(forecast=gml.GArray([0] * 28), weather=0, under_spell=False,
                                   set_weather=self.set_weather)
        self.clock = self.new_clock(DAWN)
        no = lambda *a: None
        return {
            "ARI": self.ari, "CLOCK": self.clock, "WEATHER": self.weather, "Weather": gml.GStruct(LEN=4),
            "CALENDAR": gml.GStruct(day=lambda: self.day % 28), "total_days": lambda: self.day + 1,
            "MINUTES_PER_DAY": self.minutes,
            "game_paused": self.paused, "instance_exists": lambda o: True,
            "obj_ari": gml.GStruct(fsm=gml.GStruct(current_state_id=lambda: self.player_state)),
            "PlayerState": gml.GStruct(Default=0, Dummy=PLAYER_DUMMY),
            "par_NPC": "par_NPC", "instance_number": lambda o: 0, "instance_find": no, "npc_id_to_string": str,
            "MIST": gml.GStruct(is_running=lambda: self.mist, request_scene=self.request_scene,
                                blackboard=gml.GStruct(insert=no)),
            "ANCHOR": self.hud.struct, "Align": ALIGN, "AnchorLayer": LAYERS,
            "Menu": gml.GStruct(Eod=EOD_MENU), "EndOfDayStatus": gml.GStruct(Normal=0, Fainted=1),
            "popup_creator": lambda title, body: Popup(self, title).struct,
            "end_day": lambda *a: self.end_day(), "create_notification": self.notes.append,
            "ObjectCategory": gml.GStruct(Furniture=2), "object_id_to_object_category": lambda oid: 2,
            "Requirement": gml.GStruct(Sleep=1), "requirements_pass": lambda req: True,
            "is_home_location": lambda loc: True, "CURRENT_LOCATION_ID": 0,
            "TAXI": gml.GStruct(is_traveling=lambda: False), "T2R": gml.GStruct(write=no),
            "GRID": gml.GStruct(node_index_for_cell=lambda x, y: 0),
        }

    def setup(self):
        self.rt.update(enabled=True, clock=None, snapshot_pending=False)
        self.hud.interp = self.interp

    # -- the game ------------------------------------------------------------------------------------------
    def gspf(self):
        return 86400 / (self.minutes * 60 * 60)

    def configure(self, day=0, time=DAWN, minutes=5):
        self.day, self.minutes = day, minutes
        self.interp.builtins.update(MINUTES_PER_DAY=minutes)
        self.set_clock(time)
        self.clock["time_stopped"] = False

    def new_clock(self, time):
        return gml.GStruct(time=time, time_stopped=False, side_buffer=0.0, jump=self.jump)

    def set_clock(self, time):
        self.clock = self.new_clock(time)
        if hasattr(self, "interp"):
            self.interp.builtins["CLOCK"] = self.clock

    def jump(self, time):
        if time < self.clock["time"]:
            return
        self.jumps.append((self.clock["time"], min(time, LAST)))
        self.clock["time"] = min(time, LAST)

    def set_weather(self, weather, atmosphere=None):
        self.weather["weather"] = weather

    def paused(self):
        return bool(self.popups) or self.menu_open or self.mist

    def later(self, ms, fn):
        self.actions.append((self.now + ms, fn))

    def request_scene(self, scene):
        self.scenes.append(scene)
        self.mist = True

        def scene_done():
            self.mist = False
            if self.ari["end_of_day_status"] is None:
                self.ari["end_of_day_status"] = 0
            self.end_day()
        self.later(300, scene_done)

    def end_day(self):
        assert not self.ending, "end_day twice in one day"
        self.ending = True
        self.later(200, self.open_eod)

    def pass_out(self):
        self.passouts += 1
        self.ari["end_of_day_status"] = 1
        self.end_day()
        self.call("mistrimulti_clock_pass_out", {"faint": True})

    def open_eod(self):
        self.eod = gml.GStruct(end_sequence=self.end_sequence)
        self.call("mistrimulti_clock_menu_opened", gml.GStruct(menu=self.eod, kind=EOD_MENU))
        self.clock["time_stopped"] = True
        self.ari["end_of_day_sequence"] = True
        self.later(self.next_day_delay, lambda: self.interp.call_value(self.eod["end_sequence"], [], 0))

    def end_sequence(self):
        assert self.eod is not None and self.ending
        self.day += 1
        self.new_days.append(self.day + 1)
        self.set_clock(DAWN)
        self.clock["time_stopped"] = True
        self.weather["weather"] = self.weather["forecast"][self.day % 28]
        self.call("mistrimulti_clock_new_day", {"total_days": self.day + 1})
        if self.slot == 0:
            self.saves += 1                   # guests' saves are vetoed by mistrimulti_save_guard
        self.later(300, self.wake)

    def wake(self):
        self.eod, self.ending = None, False
        self.ari["end_of_day_sequence"] = False
        self.ari["end_of_day_status"] = None
        self.clock["time_stopped"] = False

    def step_frame(self):
        self.call("mistrimulti_clock_frame", self.clock)
        clock = self.clock
        natural = 0 if self.paused() or clock["time_stopped"] else self.gspf()
        out = self.call("mistrimulti_clock_time_advance", natural, clock)
        advance = natural if out is None else out
        assert advance >= 0 and advance <= 2 * self.gspf() * 3 + 1e-9, advance
        clock["side_buffer"] += advance
        if clock["side_buffer"] >= 1:
            clock["time"] += int(clock["side_buffer"])
            clock["side_buffer"] -= int(clock["side_buffer"])
        if clock["time"] >= LAST and self.ari["end_of_day_status"] is None and not self.paused() \
                and not clock["time_stopped"] and not self.ending:
            self.pass_out()                   # obj_ari.should_faint
        self.history.append((self.day, clock["time"]))
        self.call("mistrimulti_clock_draw", 1)      # the ui.draw_gui hook

    # -- test helpers --------------------------------------------------------------------------------------
    def popup(self, title):
        return next((p for p in self.popups if p.title == title), None)

    def go_to_bed(self):
        assert self.call("mistrimulti_clock_bed_interact", BED) is True
        self.popup("misc_local/bed").tap("misc_local/sleep")

    def get_up(self):
        self.popup("mistrimulti/sleep_wait_title").tap("mistrimulti/get_up")

    def state(self):
        return self.interp.call("mistrimulti_clock_state")

    def lines(self):
        return list(self.interp.call("mistrimulti_clock_lines"))

    def overlay(self):
        """What the player sees of the sleep overlay: the visible coloured text nodes (outline copies left out)."""
        return [(n["text"], n["layer"]) for n in self.hud.nodes
                if not n["freed"] and not n["stale"] and n["alpha"] == 1 and n["z"] == 900]


class ClockDriver:
    def __init__(self, game):
        self.game, self.node = game, game.node
        self.node.interp.call("mistrimulti_clock_register_events")
        self.active = True

    def frame(self):
        return {"active": self.active}

    def tick(self, now):
        node = self.node
        node.now = now
        due = [a for a in node.actions if a[0] <= now]
        node.actions = [a for a in node.actions if a[0] > now]
        for _t, fn in due:
            fn()
        for _ in range(3):                    # 60 frames per second, 20 bridge ticks per second
            node.step_frame()


def clock_world(seed, guests=2, **faults):
    world = World(seed, {i: ClockNode for i in range(guests + 1)}, **faults)
    for game in world.games.values():
        game.feature = ClockDriver(game)
    return world


def join(world, slot, **config):
    game = world.start(slot, ClockNode)
    game.node.configure(**config)
    game.feature = ClockDriver(game)
    return game.node


def nodes(world):
    return [world.games[s].node for s in sorted(world.games)]


def check_days(world, days, label):
    """Every game ended each day exactly once and in order; only the host saved, once per day."""
    for node in nodes(world):
        assert node.new_days == days, (label, node.slot, node.new_days)
        assert node.day + 1 == days[-1] if days else True
        for (d1, t1), (d2, t2) in zip(node.history, node.history[1:]):
            assert d2 > d1 or t2 >= t1, (label, node.slot, "clock went backwards", (d1, t1), (d2, t2))
        assert not [w for w in node.game_warnings if "failed" in w], (label, node.slot, node.game_warnings[:3])
        debug = node.call("mistrimulti_events_debug")
        assert debug["errors"] == 0, (label, node.slot, debug)
    host = world.games[0].node
    assert host.saves == len(host.new_days), (label, host.saves, host.new_days)


def attach_warnings(world):
    for game in world.games.values():
        game.node.game_warnings = game.warnings


def run_until(world, condition, limit, label):
    end = world.clock.ms + limit
    while not condition():
        assert world.clock.ms < end, f"{label}: timed out"
        world.run(100)


def spread(world):
    times = [n.clock["time"] for n in nodes(world) if n.eod is None and not n.paused()]
    return max(times) - min(times) if times else 0


def test_clock_sync():
    world = clock_world(31, loss=0.05, dup=0.05, jitter=40)
    host, guest, slow = nodes(world)
    attach_warnings(world)
    host.configure(time=9 * HOUR)
    guest.configure(time=DAWN)                     # joined from the host's save: 6 am
    slow.configure(time=DAWN, minutes=10)          # a different day-length setting of its own
    host.weather["forecast"] = gml.GArray([1, 2, 3] + [0] * 25)
    host.weather["weather"] = 1
    world.run(4000)
    # Far behind: one jump to world time, then both follow the host's clock closely and smoothly.
    assert guest.jumps and slow.jumps, (guest.jumps, slow.jumps)
    worst = 0
    for _ in range(40):
        world.run(250)
        worst = max(worst, spread(world))
    assert worst < 150, f"clocks drifted {worst} game seconds apart"
    assert guest.weather["forecast"][2] == 3 and guest.weather["weather"] == 1 and slow.weather["weather"] == 1
    # A guest in a menu stops (as in the game), then jumps back to world time once (more than 5 game minutes behind).
    jumps = len(guest.jumps)
    guest.menu_open = True
    world.run(2000)
    behind = host.clock["time"] - guest.clock["time"]
    assert behind > 400, behind
    guest.menu_open = False
    world.run(4000)
    assert len(guest.jumps) == jumps + 1 and spread(world) < 150, (guest.jumps, spread(world))
    # The host in a menu: world time runs on for the guests, and the host catches up afterwards.
    w = host.rt["clock"]["w"]
    host.menu_open = True
    world.run(2000)
    assert host.rt["clock"]["w"] - w > 400 and guest.clock["time"] - host.clock["time"] > 400
    host.menu_open = False
    world.run(4000)
    assert spread(world) < 150
    # Everyone paused: world time stops, as it does in the game.
    for node in nodes(world):
        node.menu_open = True
    world.run(1500)
    w = host.rt["clock"]["w"]
    world.run(2000)
    assert host.rt["clock"]["w"] == w, "world time ran while every player was paused"
    for node in nodes(world):
        node.menu_open = False
    # A guest whose clock is ahead (a cutscene moved it) waits for world time; it never goes back.
    world.run(2000)
    guest.clock["time"] += 2 * HOUR
    ahead = guest.clock["time"]
    world.run(3000)
    assert ahead <= guest.clock["time"] < ahead + 150, (ahead, guest.clock["time"])
    run_until(world, lambda: spread(world) < 150, 40000, "ahead guest rejoins world time")
    # Every player jumping forward (a cutscene all of them saw) moves world time too.
    for node in nodes(world):
        node.clock["time"] += HOUR
    w = host.rt["clock"]["w"]
    world.run(5000)
    assert host.rt["clock"]["w"] > w + HOUR - 200 and spread(world) < 150, (w, host.rt["clock"]["w"])
    check_days(world, [], "sync")
    print("PASS: clock: a late guest jumps to world time, clocks stay within 150 game s under loss, other day "
          "speeds follow the host's, menus pause only the player in them (smooth catch-up), all paused stops "
          "world time, ahead clocks wait (never backwards), common jumps move world time, weather follows the host")


def test_sleep_vote():
    world = clock_world(32, loss=0.05, dup=0.05, jitter=40)
    host, guest, other = nodes(world)
    attach_warnings(world)
    for node in (host, guest, other):
        node.configure(time=20 * HOUR)
    other.next_day_delay = 2500                   # a player who reads the summary for a while
    world.run(3000)
    # Early bed: ready, the counter shows it, the day goes on for the others.
    guest.go_to_bed()
    world.run(1500)
    assert guest.state() == "bed" and guest.popup("mistrimulti/sleep_wait_title") is not None
    assert "1/3 sleeping" in host.lines() and "1/3 sleeping" in other.lines(), (host.lines(), other.lines())
    # ... and on screen as ANCHOR text nodes (HUD layer, under the clock); the sleeper's own black wait screen line is above the fader
    assert ("1/3 sleeping", LAYERS["Hud"]) in host.overlay() and ("1/3 sleeping", LAYERS["Hud"]) in other.overlay(), host.overlay()
    assert ("Waiting for the other players to sleep", LAYERS["AboveFader"]) not in host.overlay()
    # Cancel: out of bed, not counted any more.
    guest.get_up()
    world.run(1500)
    assert guest.state() == "awake" and host.lines() == [], host.lines()
    assert host.overlay() == [] and other.overlay() == [], (host.overlay(), other.overlay())
    # Everyone in bed: each game runs the game's own sleep, end of day and new_day exactly once.
    host.go_to_bed()
    guest.go_to_bed()
    world.run(2000)
    assert "2/3 sleeping" in other.lines() and host.new_days == []
    other.go_to_bed()
    run_until(world, lambda: all(n.new_days == [2] and n.eod is None for n in nodes(world)), 20000, "all slept")
    assert all(n.overlay() == [] for n in nodes(world)), "the overlay is gone once the day has ended"
    # a player held on the black end-of-day screen sees the waiting line above the fader, until released
    wait = ("Waiting for the other players to sleep", LAYERS["AboveFader"])
    host.rt["clock"]["holding"] = True
    host.call("mistrimulti_clock_draw", 1)
    assert wait in host.overlay() and wait not in guest.overlay(), host.overlay()
    host.rt["clock"]["holding"] = False
    host.call("mistrimulti_clock_draw", 1)
    assert host.overlay() == []
    assert all(n.scenes == ["sleep"] for n in nodes(world)), [n.scenes for n in nodes(world)]
    # The next day runs on the host's clock again, and nobody is counted as sleeping.
    world.run(4000)
    assert spread(world) < 150 and all(n.state() == "awake" and n.lines() == [] for n in nodes(world))
    # 2 am: whoever is awake passes out (ready); a bed sleeper and the pass-outs end the day together.
    for node in nodes(world):
        node.clock["time"] = LAST - 900
    host.rt["clock"]["w"] = LAST - 900
    guest.go_to_bed()
    run_until(world, lambda: all(n.new_days == [2, 3] for n in nodes(world)), 30000, "pass out")
    assert (host.passouts, other.passouts, guest.passouts) == (1, 1, 0), (host.passouts, other.passouts)
    assert host.scenes == other.scenes == ["sleep"] and guest.scenes == ["sleep", "sleep"]
    world.run(2000)
    check_days(world, [2, 3], "vote")
    print("PASS: sleep vote: bed counts as ready with a counter, getting up cancels, the day ends only when all "
          "are asleep, pass-outs at 2 am count, one sleep scene / end of day / new_day per player, host saves once")


def test_sleep_disconnect_and_late_join():
    world = clock_world(33, loss=0.03, jitter=30)
    host, guest, away = nodes(world)
    attach_warnings(world)
    for node in (host, guest, away):
        node.configure(time=21 * HOUR)
    world.run(3000)
    host.go_to_bed()
    guest.go_to_bed()
    world.run(1500)
    assert "2/3 sleeping" in host.lines()
    # A player who disconnects while the others sleep no longer holds the day once it expires.
    world.net.partition(2, 0)
    run_until(world, lambda: host.new_days == [2] and guest.new_days == [2], 30000, "disconnect")
    assert away.new_days == []
    # Back with the same session: it is a day behind, so it ends its day (once) as soon as it is free.
    away.menu_open = True
    world.net.partition(2, 0, False)
    world.run(4000)
    assert away.new_days == [], "ended the day inside a menu"
    away.menu_open = False
    # Still waking up (the game holds the player in its Dummy state): ending the day now crashed the real game.
    away.player_state = PLAYER_DUMMY
    world.run(4000)
    assert away.new_days == [] and not away.ending, "ended the day while the game was waking the player"
    away.player_state = 0
    run_until(world, lambda: away.new_days == [2] and away.eod is None, 20000, "catch up")
    # Plain words through wrap_for_local: a bare key such as "mistrimulti/day_ended" shows MISSING in the game.
    assert any("ended the day" in note for note in away.notes), away.notes
    assert not any("/" in note for note in away.notes), away.notes
    run_until(world, lambda: spread(world) < 150, 10000, "back on world time")
    # A late joiner during a vote must sleep too; it arrives at 6 am and jumps to world time.
    host.go_to_bed()
    guest.go_to_bed()
    world.run(1500)
    late = join(world, 3, day=1, time=DAWN)
    late.game_warnings = world.games[3].warnings
    world.run(4000)
    assert late.jumps and "2/4 sleeping" in host.lines(), (late.jumps, host.lines())
    away.go_to_bed()
    world.run(3000)
    assert host.new_days == [2] and "3/4 sleeping" in late.lines()
    late.go_to_bed()
    run_until(world, lambda: all(n.new_days[-1:] == [3] and n.eod is None for n in nodes(world)), 20000, "late")
    assert late.new_days == [3] and host.new_days == [2, 3]
    late_days = late.new_days
    late.new_days = [2, 3]                       # it joined on day 2: compare the rest
    check_days(world, [2, 3], "disconnect")
    late.new_days = late_days
    print("PASS: sleep vote: a disconnected player stops counting, catches up one day once when back and free, "
          "a late joiner jumps to world time and must sleep too")


def test_sleep_timeout_and_host_restart():
    world = clock_world(34, loss=0.03, dup=0.03, jitter=30)
    host, guest, stuck = nodes(world)
    attach_warnings(world)
    for node in (host, guest, stuck):
        node.configure(time=LAST - 600)
    world.run(2000)
    # Stuck in a menu at 2 am: the others pass out; after the timeout the host ends the day anyway.
    stuck.menu_open = True
    run_until(world, lambda: host.eod is not None and guest.eod is not None, 20000, "pass out")
    world.run(10000)
    assert host.new_days == [], "the day ended before the 2 am timeout"
    run_until(world, lambda: host.new_days == [2] and guest.new_days == [2], 70000, "timeout")
    stuck.menu_open = False
    run_until(world, lambda: stuck.new_days == [2] and stuck.eod is None, 20000, "stuck catches up")
    world.run(3000)
    # Host restart mid-vote: a guest in bed stays ready for the new host; nothing ends twice.
    guest.go_to_bed()
    world.run(2000)
    world.net.helpers[0].alive = False
    del world.net.helpers[0]
    del world.games[0]
    world.run(3000)
    host = join(world, 0, day=1, time=DAWN)      # the host reloads its save: day 2, 6 am
    host.game_warnings = world.games[0].warnings
    world.run(5000)
    assert guest.state() == "bed" and "1/3 sleeping" in host.lines(), host.lines()
    assert stuck.clock["time"] > host.clock["time"], "a guest clock went back to the restarted host's"
    host.go_to_bed()
    stuck.go_to_bed()
    run_until(world, lambda: all(n.new_days[-1:] == [3] and n.eod is None for n in nodes(world)), 20000, "restart")
    assert host.new_days == [3] and host.saves == 1 and guest.new_days == [2, 3] and stuck.new_days == [2, 3]
    host.new_days = [2, 3]
    host.saves = 2
    check_days(world, [2, 3], "restart")
    print("PASS: sleep vote: the 2 am timeout ends the day for a player stuck in a menu (who then ends it once), "
          "a host restart keeps the guests' sleep state, guest clocks never go back")


def test_host_in_menu_until_2am():
    # Seen in the real game: the host left an item popup open for hours of game time while the guest played on. The
    # guest's clock reached 2 am and it passed out; its reports stopped counting (asleep) before the world time had
    # caught up, so the world time stopped a few game minutes short of 2 am and the 2 am timeout never started.
    world = clock_world(35, guests=1, loss=0.03, dup=0.03, jitter=30)
    host, guest = nodes(world)
    attach_warnings(world)
    for node in (host, guest):
        node.configure(time=LAST - 3600)
    world.run(2000)
    host.menu_open = True
    run_until(world, lambda: guest.eod is not None, 40000, "guest passes out")
    # The real host's world time trailed the guest's own clock by 194 game seconds when the guest passed out.
    host.rt["clock"]["w"] = min(host.rt["clock"]["w"], LAST - 194)
    run_until(world, lambda: guest.new_days == [2], 80000, "2 am timeout with the host in a menu")
    host.menu_open = False
    run_until(world, lambda: host.new_days == [2] and host.eod is None and guest.eod is None, 20000, "host catches up")
    world.run(3000)
    check_days(world, [2], "host menu")
    print("PASS: sleep vote: a host left in a menu cannot hold the day past the 2 am timeout")

def test_early_day_end_stays_personal():
    # A day that ends early for one player (fainting, a day-ending cutscene) puts that game's clock at 2 am (end_day,
    # docs/SYNC-CLOCK.md). The world time must not follow: it would make everybody else pass out at once.
    for who in (1, 0):
        world = clock_world(36 + who, guests=2, loss=0.03, jitter=30)
        players = nodes(world)
        attach_warnings(world)
        for node in players:
            node.configure(time=12 * HOUR)
        world.run(3000)
        early = players[who]
        early.clock["time"] = LAST
        early.pass_out()
        world.run(15000)
        others = [n for n in players if n is not early]
        assert [n.passouts for n in others] == [0, 0], (who, [(n.passouts, n.clock["time"]) for n in others])
        assert all(n.clock["time"] < 14 * HOUR for n in others), (who, [n.clock["time"] for n in others])
        assert players[0].rt["clock"]["w"] < 14 * HOUR, (who, players[0].rt["clock"]["w"])
        assert all(n.new_days == [] for n in players), "the day ended while others were awake"
        for node in others:
            node.go_to_bed()
        run_until(world, lambda: all(n.new_days == [2] and n.eod is None for n in players), 20000, "all slept")
        world.run(2000)
        check_days(world, [2], "early end")
    print("PASS: sleep vote: one player's early end of day (faint) does not move the world time to 2 am")


def test_clock_stall_scenarios():
    # 1: the host itself reaches 2 am (and passes out) while the guest sits in a menu with its clock far short of 2 am.
    world = clock_world(41, guests=1, loss=0.03, dup=0.03, jitter=30)
    host, guest = nodes(world)
    attach_warnings(world)
    for node in (host, guest):
        node.configure(time=LAST - 1800)
    world.run(2000)
    guest.menu_open = True
    run_until(world, lambda: host.eod is not None, 40000, "host passes out")
    run_until(world, lambda: host.new_days == [2], 80000, "2 am timeout with the guest in a menu")
    # 2: the guest comes back from the menu: it ends its day exactly once.
    guest.menu_open = False
    run_until(world, lambda: guest.new_days == [2] and guest.eod is None, 30000, "guest catches up")
    world.run(3000)
    check_days(world, [2], "host passes out, guest in menu")
    # 2b: back from the menu before the timeout: it jumps to world time, passes out and the day ends at once.
    world = clock_world(42, guests=1, loss=0.03, dup=0.03, jitter=30)
    host, guest = nodes(world)
    attach_warnings(world)
    for node in (host, guest):
        node.configure(time=LAST - 1800)
    world.run(2000)
    guest.menu_open = True
    run_until(world, lambda: host.eod is not None, 40000, "host passes out")
    world.run(8000)
    assert host.new_days == []
    guest.menu_open = False
    run_until(world, lambda: host.new_days == [2] and guest.new_days == [2] and guest.eod is None, 40000, "early return")
    world.run(3000)
    check_days(world, [2], "guest back before timeout")
    # 3: the guest's helper dies right after it passed out at 2 am while the host is still in a menu.
    world = clock_world(43, guests=1, loss=0.03, dup=0.03, jitter=30)
    host, guest = nodes(world)
    attach_warnings(world)
    for node in (host, guest):
        node.configure(time=LAST - 1800)
    world.run(2000)
    host.menu_open = True
    run_until(world, lambda: guest.eod is not None, 40000, "guest passes out")
    world.run(1000)
    world.net.helpers[1].alive = False
    del world.net.helpers[1]
    del world.games[1]
    host.menu_open = False
    run_until(world, lambda: host.new_days == [2] and host.eod is None, 80000, "host ends the day alone")
    # ... and the guest rejoins its saved day (one day behind the host): it ends that day once and follows.
    late = join(world, 1, day=0, time=LAST - 1800)
    late.game_warnings = world.games[1].warnings
    run_until(world, lambda: late.new_days == [2] and late.eod is None, 60000, "rejoin after the day ended")
    world.run(4000)
    assert spread(world) < 150, spread(world)
    # 4: a stale report from a slot nobody is in must not touch the world time or the vote.
    w, vote = host.rt["clock"]["w"], dict(host.rt["clock"]["vote"])
    ctx = {"kind": "x", "seq": 1, "to": -1}
    host.call("mistrimulti_clock_report", 7, {"run": True, "a": True, "d": 2, "t": 90000}, ctx)
    world.run(3000)
    assert host.rt["clock"]["w"] < w + 1000 and host.rt["clock"]["vote"]["m"] == vote["m"], (vote, host.rt["clock"]["vote"], w, host.rt["clock"]["w"])
    # 5: both players in menus for a long while: world time stands still; one closes it and time runs again.
    host.menu_open = late.menu_open = True
    world.run(2000)
    w = host.rt["clock"]["w"]
    world.run(30000)
    assert host.rt["clock"]["w"] == w
    late.menu_open = False
    world.run(3000)
    assert host.rt["clock"]["w"] > w
    host.menu_open = False
    world.run(6000)
    assert spread(world) < 150, spread(world)
    print("PASS: clock stalls: host passes out with the guest in a menu, guest back before/after the timeout, guest "
          "gone after passing out and rejoining, stale slot report, both in menus")


def test_host_frame_drops():
    # A guest extrapolates the host's samples in real time (and never moves its estimate back within a day), while the game's
    # own clock advances per frame. A long host frame (a room load) or a host running below 60 fps must not put every guest's
    # clock further ahead of the host's for the rest of the day.
    world = clock_world(44, guests=1, loss=0.03, dup=0.03, jitter=30)
    host, guest = nodes(world)
    attach_warnings(world)
    for node in (host, guest):
        node.configure(time=9 * HOUR)
    world.run(4000)
    assert spread(world) < 150, spread(world)
    for _ in range(20):
        world.games[0].frozen = True             # the host loads a room: no frame for 0.4 s
        world.run(400)
        world.games[0].frozen = False
        world.run(2600)
    worst = 0
    for _ in range(20):
        world.run(250)
        worst = max(worst, spread(world))
    assert worst < 150, f"after 20 host room loads the clocks are {worst} game seconds apart " \
        f"(host {host.clock['time']}, guest {guest.clock['time']})"
    check_days(world, [], "frame drops")
    print("PASS: clock: long host frames (room loads) do not put the guests' clocks ahead of the host's")


def test_guest_drop_while_host_paused():
    # The host's game is paused (a menu, or its window lost focus) while the guest plays on: world time runs ahead of the
    # host's stopped clock. The guest's connection then drops for longer than the helper's 10 s expiry and comes back.
    # World time must not fall back to the host's stopped clock: the guest's clock would stand still until it caught up.
    world = clock_world(45, guests=1, loss=0.03, dup=0.03, jitter=30)
    host, guest = nodes(world)
    attach_warnings(world)
    for node in (host, guest):
        node.configure(time=10 * HOUR)
    world.run(3000)
    host.menu_open = True
    world.run(20000)
    assert guest.clock["time"] - host.clock["time"] > 5000, (host.clock["time"], guest.clock["time"])
    world.net.partition(1, 0)
    world.run(13000)
    world.net.partition(1, 0, False)
    world.run(4000)
    host.menu_open = False
    start = guest.clock["time"]
    world.run(8000)
    # 8 s at a 5-minute day is 2304 game seconds; the few seconds the guest played alone are waited for, no more.
    assert guest.clock["time"] - start > 1500, f"the guest's clock stood still ({start} -> {guest.clock['time']}, " \
        f"host {host.clock['time']})"
    assert spread(world) < 150, (host.clock["time"], guest.clock["time"])
    check_days(world, [], "guest drop")
    print("PASS: clock: a guest that drops while the host is paused keeps the world time it had; the host catches up")


def test_guest_wakes_with_the_host():
    # The host goes to bed last and reads its end-of-day summary (EodMenu: the receipt waits for a tap, then the calendar
    # plays; new_day only comes with end_sequence after that). A guest already asleep must not wake into the next morning
    # meanwhile: the host's world is still on the old day, so the guest's watering and harvests would go into that day and
    # the host's new day (and its farm snapshot) would undo them.
    world = clock_world(46, guests=2, loss=0.03, dup=0.03, jitter=30)
    host, guest, other = nodes(world)
    attach_warnings(world)
    for node in nodes(world):
        node.configure(time=20 * HOUR)
    host.next_day_delay = 8000
    world.run(3000)
    guest.go_to_bed()
    other.go_to_bed()
    world.run(1500)
    host.go_to_bed()
    end = world.clock.ms + 20000
    while host.new_days != [2]:
        assert world.clock.ms < end, "the host never started its new day"
        for node in (guest, other):
            assert node.new_days == [], f"guest {node.slot} woke into day 2 while the host's world was still on day 1"
        world.run(100)
    run_until(world, lambda: all(n.new_days == [2] and n.eod is None for n in nodes(world)), 10000, "all awake")
    world.run(2000)
    assert spread(world) < 150, [n.clock["time"] for n in nodes(world)]
    check_days(world, [2], "host reads its summary")
    print("PASS: sleep vote: the guests wake into the new day only once the host's world has started it")


def test_clock_untrusted_input():
    world = clock_world(35)
    host, guest, _other = nodes(world)
    attach_warnings(world)
    for node in nodes(world):
        node.configure(time=10 * HOUR)
    world.run(3000)
    ctx = {"kind": "x", "seq": 1, "to": -1}
    vote = dict(guest.rt["clock"]["vote"])
    for bad in ({"d": "2", "n": 0, "m": 3, "a": 1}, {"d": 2, "n": 5, "m": 3, "a": 1}, {"d": 2, "n": 0, "m": 3, "a": 9},
                {"d": 2.5, "n": 0, "m": 3, "a": 1}, [], "x", {"d": 1, "n": 0, "m": 99, "a": 0}):
        guest.call("mistrimulti_clock_vote_event", 0, bad, ctx)
        guest.call("mistrimulti_clock_event", 0, bad, ctx)
        guest.call("mistrimulti_clock_weather_event", 0, {"d": 1, "f": [9] * 28}, ctx)
        host.call("mistrimulti_clock_report", 1, {"run": 1, "a": True, "d": 1, "t": 5}, ctx)
        host.call("mistrimulti_clock_report", 1, {"run": True, "a": True, "d": 1, "t": LAST + 5}, ctx)
    assert dict(guest.rt["clock"]["vote"]) == vote and guest.rt["clock"]["weather"] is None
    # A vote from another guest (not the host) and a guest forging the host's request slot are ignored.
    guest.call("mistrimulti_clock_vote_event", 2, {"d": 1, "n": 0, "m": 3, "a": 1}, ctx)
    assert dict(guest.rt["clock"]["vote"]) == vote
    result = host.call("mistrimulti_clock_sleep_request", 0, {"d": 1, "s": "eod"}, ctx)
    assert result["ok"] is False
    host.call("mistrimulti_clock_sleep_request", 1, {"d": 1, "s": "dancing"}, ctx)
    host.call("mistrimulti_clock_sleep_request", 1, {"d": -1, "s": "eod"}, ctx)
    assert host.rt["clock"]["votes"][1] is None or host.rt["clock"]["votes"][1]["s"] == "awake"
    world.run(2000)
    check_days(world, [], "input")
    print("PASS: clock: malformed or forged clock, vote, weather, report and sleep data is ignored")


class HeartsDriver(Driver):
    def __init__(self, game, options):
        super().__init__(game)
        self.options = options
        self.node.rt["enabled"] = True
        self.node.interp.call("mistrimulti_hearts_register_events")
        if self.node.rt["mode"] == "host":
            self.node.rt["world_opts"] = self.node.data(options)

    def frame(self):
        f = super().frame()
        if self.node.rt["mode"] == "host":
            f["o"] = self.options
        return f

    def tick(self, now):
        super().tick(now)
        self.node.interp.call("mistrimulti_hearts_tick")


def gain(node, npc, amount):
    """What Npc.add_heart_points does: run the npc.heart_points filter, then add what it returns (undefined: unchanged)."""
    target = node.interp.builtins["NPCS"][npc]
    result = node.call("mistrimulti_hearts_filter", amount, target)
    added = amount if result is None else result
    target["heart_points"] += max(added, 0)
    return result


def hearts(node):
    return [n["heart_points"] for n in node.interp.builtins["NPCS"]]


def test_shared_hearts():
    world = World(31, {i: FeatureNode for i in range(3)}, loss=0.05, jitter=40)
    for game in world.games.values():
        game.feature = HeartsDriver(game, {"v": 1, "hearts": "shared"})
    host, guest, other = (world.games[i].node for i in range(3))
    world.run(4000)
    # A guest's gift is not applied locally: the host adds it once and every game takes the host's value.
    assert gain(guest, 1, 150) == 0 and hearts(guest)[1] == 0
    world.run(3000)
    assert hearts(host)[1] == 150 and hearts(guest)[1] == 150 and hearts(other)[1] == 150, (hearts(host), hearts(guest), hearts(other))
    assert (1, 0) in guest.dings and (1, 0) in other.dings, "a heart level gained shows on every guest"
    # The host's own gain reaches the guests.
    assert gain(host, 2, 220) is None
    world.run(3000)
    assert hearts(guest)[2] == 220 and hearts(other)[2] == 220
    # Two guests at once under loss: both gains count, exactly once.
    gain(guest, 0, 100)
    gain(other, 0, 60)
    world.run(4000)
    assert hearts(host)[0] == 160 and hearts(guest)[0] == 160 and hearts(other)[0] == 160, (hearts(host), hearts(guest))
    # Forged requests change nothing.
    before = hearts(host)
    for bad in ({"n": 9, "a": 10}, {"n": -1, "a": 10}, {"n": 1, "a": -50}, {"n": 1, "a": 999999}, {"n": 1.5, "a": 10}, {"a": 10}):
        guest.call("mistrimulti_event_request", "heart_add", bad)
    world.run(3000)
    assert hearts(host) == before and hearts(guest) == before, (hearts(host), before)
    # Hostile hearts events from a guest are ignored.
    guest.call("mistrimulti_event_emit", "hearts", {"p": [9999] * NPCS_LEN})
    world.run(2000)
    assert hearts(other) == before and hearts(host) == before
    print("PASS: shared hearts: a guest's gain is applied once by the host and reaches everyone (two at once under loss); "
          "the host's own gains are sent; forged requests and events are ignored")


def test_shared_hearts_like_the_game():
    """The host adds a guest's gain as Npc.add_heart_points would: nothing past the last level, and a level gained is shown,
    counted for achievements and for the most liked villager on the host too; the guests count it as well."""
    world = World(33, {i: FeatureNode for i in range(2)}, loss=0.05, jitter=40)
    for game in world.games.values():
        game.feature = HeartsDriver(game, {"v": 1, "hearts": "shared"})
    host, guest = (world.games[i].node for i in range(2))
    world.run(4000)
    gain(guest, 1, 150)
    world.run(3000)
    assert (1, 0) in host.dings, ("the host sees the level its guest reached", host.dings)
    assert [5] in host.achievements and [5] in guest.achievements, (host.achievements, guest.achievements)
    assert host.most_liked > 0 and guest.most_liked > 0, (host.most_liked, guest.most_liked)
    # A villager at the last level takes no more points (the game's filter runs before its own level check).
    host.interp.builtins["NPCS"][2]["heart_points"] = 1000
    world.run(3000)
    gain(guest, 2, 50)
    world.run(3000)
    assert hearts(host)[2] == 1000 and hearts(guest)[2] == 1000, (hearts(host), hearts(guest))
    print("PASS: shared hearts: a guest's gain stops at the last level, and a level it reaches counts in every game")


def test_shared_hearts_set_directly():
    """A heart value a guest's game writes itself (no npc.heart_points filter) is shared too: raised, never lowered."""
    world = World(33, {i: FeatureNode for i in range(3)}, loss=0.05, jitter=40)
    for game in world.games.values():
        game.feature = HeartsDriver(game, {"v": 1, "hearts": "shared"})
    host, guest, other = (world.games[i].node for i in range(3))
    world.run(4000)
    gain(host, 1, 100)
    world.run(3000)
    guest.interp.builtins["NPCS"][1]["heart_points"] = 400          # what a level set by a scene does
    world.run(4000)
    assert [hearts(n)[1] for n in (host, guest, other)] == [400] * 3, [hearts(n) for n in (host, guest, other)]
    # The host gains at the same moment as the guest's write: neither is lost on the way.
    guest.interp.builtins["NPCS"][2]["heart_points"] = 300
    gain(host, 2, 50)
    world.run(4000)
    assert [hearts(n)[2] for n in (host, guest, other)] == [300] * 3, [hearts(n) for n in (host, guest, other)]
    before = hearts(host)
    for bad in ({"n": 1, "s": -1}, {"n": 1, "s": 10 ** 12}, {"n": 1, "s": "9999"}):
        guest.call("mistrimulti_event_request", "heart_add", bad)
    guest.call("mistrimulti_event_request", "heart_add", {"n": 1, "s": 5})          # never lowers
    world.run(3000)
    assert hearts(host) == before, (hearts(host), before)
    print("PASS: shared hearts: a value a guest's game sets directly reaches everyone")


def test_shared_hearts_refuse_nan():
    """A hostile guest's heart_add naming NaN (a JSON reader takes it as a number, is_real says yes, and with IEEE rules it is
    never below nor above a range). Found by reading mistrimulti_hearts_request: `s <= 0 || s > 100000000` and
    `a <= 0 || a > MISTRIMULTI_HEARTS_MAX_ADD` let it through: the host's villager got NaN heart points, which the host's save
    keeps and every later "hearts" event carries to the guests (whose check is written the same way)."""
    world = World(34, {i: FeatureNode for i in range(2)}, loss=0.0, jitter=10)
    for game in world.games.values():
        game.feature = HeartsDriver(game, {"v": 1, "hearts": "shared"})
    host, guest = (world.games[i].node for i in range(2))
    world.run(3000)
    gain(host, 1, 100)
    world.run(2000)
    before = hearts(host)
    assert hearts(guest) == before, (hearts(guest), before)
    # The frame a modified client sends is any JSON text: the host's json_parse turns NaN into a number.
    for bad in ('{"n": 1, "s": NaN}', '{"n": 1, "a": NaN}', '{"n": NaN, "a": 5}'):
        host.call("mistrimulti_hearts_request", 1, gml.from_json(json.loads(bad)), gml.GStruct(kind="heart_add", id="x", from_=1))
    world.run(2000)
    assert hearts(host) == before and hearts(guest) == before, (hearts(host), hearts(guest), before)
    print("PASS: shared hearts: a heart request naming NaN changes nobody's hearts")


def test_shared_hearts_set_stays_in_the_heart_table():
    """Found in the code review (27 Dec 2026, #31): a value a guest's game writes itself (a heart level set by a scene) reaches
    the host as "at least this much" (heart_add "s"), which the host took up to 100000000 and wrote into its villager, so a
    modified guest could put any number into the host's save and every game. A scene sets a level of the game's heart table
    (Npc.set_heart_level, fiddle misc/npc_heart_point_table, 1850 at 10 hearts): the host keeps a set within the table, and a
    villager at the last level takes no more, as with a gain. A scene may raise more than one level at once (cutscenes.toml,
    break_fire_seal: Caldarus 4 -> 6 and Seridia 2 -> 4), so a bigger step stays allowed."""
    world = World(35, {i: FeatureNode for i in range(3)}, loss=0.0, jitter=10)
    for game in world.games.values():
        game.feature = HeartsDriver(game, {"v": 1, "hearts": "shared"})
    host, guest, other = (world.games[i].node for i in range(3))
    world.run(3000)
    gain(host, 1, 400)
    world.run(2000)
    guest.interp.builtins["NPCS"][1]["heart_points"] = 600          # a scene sets 6 hearts from 4
    world.run(3000)
    assert [hearts(n)[1] for n in (host, guest, other)] == [600] * 3, [hearts(n) for n in (host, guest, other)]
    guest.call("mistrimulti_event_request", "heart_add", {"n": 2, "s": 99999999})
    world.run(3000)
    assert [hearts(n)[2] for n in (host, guest, other)] == [1000] * 3, (
        "a set above the heart table was kept", [hearts(n) for n in (host, guest, other)])
    guest.call("mistrimulti_event_request", "heart_add", {"n": 2, "s": 1500})           # at the last level: no more
    world.run(3000)
    assert [hearts(n)[2] for n in (host, guest, other)] == [1000] * 3, [hearts(n) for n in (host, guest, other)]
    print("PASS: shared hearts: a value a guest's game sets stays within the game's heart table; a scene's bigger step is kept")


def test_own_hearts():
    world = World(32, {i: FeatureNode for i in range(2)}, loss=0.05, jitter=40)
    for game in world.games.values():
        game.feature = HeartsDriver(game, {"v": 1, "hearts": "own"})
    host, guest = (world.games[i].node for i in range(2))
    world.run(4000)
    assert gain(guest, 1, 150) is None and hearts(guest)[1] == 150
    gain(host, 1, 40)
    guest.call("mistrimulti_event_request", "heart_add", {"n": 1, "a": 10})
    world.run(3000)
    assert hearts(host)[1] == 40 and hearts(guest)[1] == 150, (hearts(host), hearts(guest))
    print("PASS: own hearts (the default): every player keeps their own hearts, the host ignores heart requests")


if __name__ == "__main__":
    test_terrain()
    test_terrain_refused_late()
    test_rain_spell_waters_every_copy()
    test_player_records()
    test_player_record_answers_survive_a_drop()
    test_clock_sync()
    test_sleep_vote()
    test_sleep_disconnect_and_late_join()
    test_sleep_timeout_and_host_restart()
    test_host_in_menu_until_2am()
    test_early_day_end_stays_personal()
    test_clock_stall_scenarios()
    test_host_frame_drops()
    test_guest_drop_while_host_paused()
    test_guest_wakes_with_the_host()
    test_clock_untrusted_input()
    test_shared_hearts()
    test_shared_hearts_like_the_game()
    test_shared_hearts_set_directly()
    test_shared_hearts_refuse_nan()
    test_shared_hearts_set_stays_in_the_heart_table()
    test_own_hearts()
