"""The shared fish trap (MistriMultiFishTrap.gml) on the event layer, running its real GML.

    python3 tests/test_fishtrap.py [test_name ...]

MistriMultiFishTrap.gml runs unmodified in tests/gml_subset.py on top of MistriMultiEvents.gml, over the simulated helpers and
lossy network of tests/event_sim.py, with one host and two guests. Only the engine is stubbed: the two globals the game keeps
the trap in (FISH_TRAP_TIMESTAMP, FISH_TRAP_RARITY), the calendar, the player (held item, inventory, give_item), the game data
the yield is rolled from (fish, items with tags, the museum's fish trap collections, fiddle), and the host's stored player
records (mistrimulti_ct_record_apply, which MistriMultiContainers.gml provides in the game). A press goes through the mod's
`input.take_press` guard first, exactly where the MMAPI seam sits; when the guard lets it through, `GameTrap` below does what
obj_fish_trap's own interaction does (bait: pop the held bait, set the globals; open: roll, give, clear).

Properties checked: a guest's bait is applied once by the host and paid once, only on the host's yes; a refusal costs nothing;
an open by a guest or by the host empties the trap once and gives one yield to the player who opened it; two or three players
racing to bait or to open; packet loss, duplication and jitter; a guest away beyond the 10 s expiry or restarting its game in the
middle of a request; a host restart from its save; an answer that expired from the host's cache; hostile requests and states;
the host and single player left to the game. Throughout, every game's trap equals the host's and the host's record of each guest
equals that guest's inventory. This checks the logic and the wiring; it does not replace the game (docs/SYNC-FISHTRAP.md).
"""
import random
import sys

from event_sim import World, GmlNode
import gml_subset as gml
from gml_subset import GStruct, GArray, GInstance

DAY = 1000
TRAP = "obj_fish_trap"
OTHER = "obj_other"
BAIT_C, BAIT_U, BAIT_R = 1, 2, 3
RARITY = {BAIT_C: "common", BAIT_U: "uncommon", BAIT_R: "rare"}
FISH_ITEMS = {"common": 100, "uncommon": 101, "rare": 102}
RIVER_FISH = 103
ARTIFACT = 105
SEAWEED, CHESTNUT = 110, 111
BOX = {"common": 112, "uncommon": 113, "rare": 114}
STONE = {"common": 115, "uncommon": 116, "rare": 117}
PIRATE = (118, 119)
ITEM_LEN = 120
START = {BAIT_C: 5, BAIT_U: 3, BAIT_R: 2, 50: 1}

ITEM_ID = GStruct(LEN=ITEM_LEN, FishBaitCommon=BAIT_C, FishBaitUncommon=BAIT_U, FishBaitRare=BAIT_R, Seaweed=SEAWEED,
                  WaterChestnut=CHESTNUT, TreasureBoxCopper=BOX["common"], TreasureBoxSilver=BOX["uncommon"],
                  TreasureBoxGold=BOX["rare"], EssenceStoneTiny=STONE["common"], EssenceStoneSmall=STONE["uncommon"],
                  EssenceStoneMedium=STONE["rare"])
# fish index -> (item, rarity, water)
FISHES = [(FISH_ITEMS["common"], "common", "ocean"), (FISH_ITEMS["uncommon"], "uncommon", "ocean"),
          (FISH_ITEMS["rare"], "rare", "ocean"), (RIVER_FISH, "common", "river")]
FIDDLE = {f"fish/{i}": GStruct(water_type=w, seasons=GArray(["spring", "summer", "fall", "winter"]), legendary=False)
          for i, (_it, _r, w) in enumerate(FISHES)}
FIDDLE[f"artifacts/loot/{ARTIFACT}"] = "common"
YIELD_ITEMS = set(FISH_ITEMS.values()) | {SEAWEED, CHESTNUT, ARTIFACT} | set(BOX.values()) | set(STONE.values()) | set(PIRATE)


Int64 = gml.Int64      # the game keeps CALENDAR.time as an int64 (`CALENDAR.time = int64(...)` in LoadGame)


def tags_list(tags):
    return GStruct(contains=lambda t: t in tags)


PROTOS = GArray(GStruct(tags=tags_list(({"fishy"} if i in (100, 101, 102, 103) else set())
                                        | ({"pirate_set"} if i in PIRATE else set())
                                        | ({"fish_bait"} if i in (BAIT_C, BAIT_U, BAIT_R) else set())))
                for i in range(ITEM_LEN))
MUSEUM = GStruct(get_collection=lambda wing, name: GStruct(items=GArray([100, 101, 102] if wing == 0 else [ARTIFACT])))


class FishNode(GmlNode):
    extra_files = ("MistriMultiIdentity.gml", "MistriMultiFishTrap.gml")

    def builtins(self):
        self.inv = dict(START)
        self.held = BAIT_C
        self.notes = []
        self.sounds = []
        self.yields = []              # yields this player received (lists of (item, n))
        self.records = {}             # host: uid -> {item: count}, the stored player records
        self.record_calls = 0
        self.rng = random.Random(1000 + self.slot)
        self.calendar = GStruct(time=5000, season=lambda: 0)
        inv = self.inv

        def remove(item, n):
            inv[item] = inv.get(item, 0) - n
            assert inv[item] >= 0, ("removed more than held", item)
            if inv[item] == 0:
                del inv[item]

        def give(item, n=1, *rest):
            inv[item] = inv.get(item, 0) + n

        self.ari = GStruct(held_item=lambda: GStruct(item_id=self.held) if inv.get(self.held, 0) > 0 else None,
                           inventory=GStruct(item_id_quantity=lambda i: inv.get(i, 0), remove=remove), give_item=give)

        def record_apply(player, flows):
            assert self.rt["mode"] == "host"
            self.record_calls += 1
            uid = self.rt["peers"][player]["uid"]
            rec = self.records.setdefault(uid, dict(START))
            for f in flows:
                item = int(f["it"]["item_id"])
                rec[item] = rec.get(item, 0) + f["n"]
                assert rec[item] >= 0
                if rec[item] == 0:
                    del rec[item]
            return True

        def tango_play(name):
            self.sounds.append(name)

        return {
            "ARI": self.ari, "CALENDAR": self.calendar, "FISH_TRAP_TIMESTAMP": None, "FISH_TRAP_RARITY": None,
            "obj_fish_trap": TRAP, "ItemId": ITEM_ID, "FishId": GStruct(LEN=len(FISHES)),
            "FISH": GArray(GStruct(item=it, rarity=r) for it, r, _w in FISHES), "ITEM_PROTOTYPES": PROTOS,
            "MUSEUM_DATA": MUSEUM, "MuseumWing": GStruct(Fish=0, Archaeology=1),
            "fiddle_get": lambda path: FIDDLE.get(path), "format": lambda f, v: f.replace("{FishId}", str(v)).replace("{ItemId}", str(v)),
            "season_to_string": lambda s: ["spring", "summer", "fall", "winter"][s], "array_has": lambda a, v: v in a,
            "irandom": lambda n: self.rng.randint(0, int(n)), "irandom_range": lambda a, b: self.rng.randint(int(a), int(b)),
            "days": lambda n: n * DAY,
            "is_real": lambda v: isinstance(v, (int, float)) and not isinstance(v, (bool, Int64)),
            "typeof": lambda v: "int64" if isinstance(v, Int64) else gml.gml_type(v), "real": float,
            "create_notification": lambda t: self.notes.append(t), "ANCHOR": GStruct(wrap_for_local=lambda t: t),
            "TANGO": GStruct(play=tango_play),
            "LiveItem": lambda i: GStruct(serialize=lambda: GStruct(item_id=str(i))), "__mistrimulti_ct_norm": lambda it: it,
            "mistrimulti_ct_record_apply": record_apply,
        }

    def setup(self):
        self.rt.update(uid=f"local:{self.slot:032x}", enabled=True, player_last_checkpoint=99)

    # the game's globals
    def trap(self):
        return (self.interp.builtins["FISH_TRAP_TIMESTAMP"], self.interp.builtins["FISH_TRAP_RARITY"])

    def set_trap(self, t, r):
        self.interp.builtins["FISH_TRAP_TIMESTAMP"] = t
        self.interp.builtins["FISH_TRAP_RARITY"] = r


class Driver:
    def __init__(self, game):
        self.game, self.node = game, game.node
        self.node.interp.call("mistrimulti_fishtrap_register_events")

    def frame(self):
        return {"uid": self.node.rt["uid"], "room": "beach:undefined", "x": 10, "y": 10}

    def tick(self, now):
        self.node.interp.call("mistrimulti_fishtrap_tick")


# ---- the game's own interactions (obj_fish_trap) -----------------------------------------------------------------------

def can_add_bait(node):
    t, _r = node.trap()
    return t is None and node.inv.get(node.held, 0) > 0 and node.held in RARITY


def can_open(node):
    t, _r = node.trap()
    return t is not None and node.calendar["time"] - t >= DAY


def game_roll(node, rarity):
    """obj_fish_trap's open, in Python (the host's and single player's own game)."""
    out = [FISH_ITEMS[rarity]]
    count = node.rng.randint(0, 10)
    out += [SEAWEED if node.rng.randint(0, 1) == 0 else CHESTNUT] * node.rng.randint(2, 4)
    if count > 3:
        out.append(node.rng.choice(PIRATE))
    if count > 6:
        out.append(BOX[rarity])
    return out


def press(game, key):
    """A press on the trap: the mod's guard first, then (if allowed) the game's own interaction. Returns the guard's answer."""
    node = game.node
    if key == "misc_local/add_bait" and not can_add_bait(node):
        return "unavailable"
    if key == "misc_local/open" and not can_open(node):
        return "unavailable"
    allowed = node.interp.call("mistrimulti_fishtrap_take_press", GStruct(local_key=key, subject=GInstance(object_index=TRAP)))
    if allowed is False:
        return False
    if key == "misc_local/add_bait":
        node.ari["inventory"]["remove"](node.held, 1)
        node.set_trap(node.calendar["time"], RARITY[node.held])
    else:
        rarity = node.trap()[1]
        items = game_roll(node, rarity)
        got = {}
        for it in items:
            node.inv[it] = node.inv.get(it, 0) + 1
            got[it] = got.get(it, 0) + 1
        node.yields.append(sorted(got.items()))
        node.sounds.append("SoundEffects/Tools/FishingRodRetract")
        node.set_trap(None, None)
    return allowed


# ---- worlds --------------------------------------------------------------------------------------------------------------

def make_world(seed, guests=2, **faults):
    world = World(seed, {i: FishNode for i in range(guests + 1)}, **faults)
    for game in world.games.values():
        game.feature = Driver(game)
    return world


def start_world(seed, guests=2, **faults):
    world = make_world(seed, guests, **faults)
    world.run(3000)
    for g in world.games.values():
        assert g.slot == 0 or g.node.rt["fishtrap"]["synced"], ("not synced", g.slot)
    return world


def advance(world, ms):
    for g in world.games.values():
        g.node.calendar["time"] += ms


def games(world):
    return [world.games[s] for s in sorted(world.games)]


def bait_total(world):
    return sum(sum(n for i, n in g.node.inv.items() if i in RARITY) for g in world.games.values())


def yields_total(world):
    return sum(len(g.node.yields) for g in world.games.values())


def opened_on_host(world, host_own):
    return world.games[0].node.rt["fishtrap"]["opened"] + host_own


def check_same(world, label):
    host = world.games[0].node.trap()
    for g in games(world):
        assert g.node.trap() == host, f"{label}: game {g.slot} trap {g.node.trap()} != host {host}"


def check_records(world, label):
    """The host's stored record of each guest says what that guest's game holds (crash safety)."""
    host = world.games[0].node
    for g in games(world)[1:]:
        rec = host.records.get(g.node.rt["uid"], dict(START))
        assert rec == g.node.inv, f"{label}: record of guest {g.slot} {rec} != inventory {g.node.inv}"


def clean(world, label):
    for g in world.games.values():
        assert g.node.call("mistrimulti_events_debug")["errors"] == 0, (label, g.slot, g.warnings[:3])
        assert g.warnings == [], (label, g.slot, g.warnings[:3])


def settle(world, ms=3000):
    world.run(ms)


def yield_ok(y, rarity):
    items = dict(y)
    assert items.get(FISH_ITEMS[rarity], 0) >= 1, (y, rarity)
    assert not any(items.get(FISH_ITEMS[other], 0) for other in FISH_ITEMS if other != rarity), ("fish of another rarity", y, rarity)
    assert all(i in YIELD_ITEMS for i in items), y
    weeds = items.get(SEAWEED, 0) + items.get(CHESTNUT, 0)
    assert 2 <= weeds <= 4 and (items.get(SEAWEED, 0) == 0 or items.get(CHESTNUT, 0) == 0), y
    assert sum(items.values()) <= 7, y


# ---- scenarios -----------------------------------------------------------------------------------------------------------

def test_guest_baits_host_applies_once():
    world = start_world(1, loss=0.1, dup=0.1, jitter=20)
    host, g1, g2 = games(world)
    before = bait_total(world)
    g1.node.held = BAIT_U
    assert press(g1, "misc_local/add_bait") is False                     # vetoed: the game does nothing yet
    assert g1.node.inv[BAIT_U] == START[BAIT_U] and g1.node.trap() == (None, None)
    for _ in range(5):                                                   # held down / pressed again while waiting
        world.run(30)
        if can_add_bait(g1.node):
            assert press(g1, "misc_local/add_bait") is False
    settle(world)
    assert host.node.trap() == (5000, "uncommon"), host.node.trap()
    assert g1.node.inv[BAIT_U] == START[BAIT_U] - 1 and bait_total(world) == before - 1
    assert host.node.rt["fishtrap"]["baited"] == 1
    check_same(world, "bait")
    check_records(world, "bait")
    assert g1.node.rt["player_last_checkpoint"] == 0                      # an immediate checkpoint follows the payment
    # Baited: no player is offered bait any more.
    for g in (host, g1, g2):
        assert press(g, "misc_local/add_bait") == "unavailable"
    clean(world, "bait")
    print("PASS: a guest's bait is applied once by the host and paid once, on the host's yes; every game shows it")


def test_refusal_costs_nothing():
    world = start_world(2, jitter=10)
    host, g1, g2 = games(world)
    host.node.held = BAIT_R
    g1.node.held = BAIT_C
    # The guest presses on its copy while the host's own bait is still on its way: the host refuses, nothing is taken.
    assert press(g1, "misc_local/add_bait") is False
    assert press(host, "misc_local/add_bait") is None                     # the host's own press is the game's
    settle(world)
    assert host.node.trap() == (5000, "rare") and host.node.inv[BAIT_R] == START[BAIT_R] - 1
    assert g1.node.inv[BAIT_C] == START[BAIT_C], "the refused bait was taken"
    assert any("already baited" in n for n in g1.node.notes), g1.node.notes
    check_same(world, "refused")
    check_records(world, "refused")
    clean(world, "refused")
    print("PASS: a refused bait costs nothing (the item stays with the guest) and the guest is told why")


def test_open_by_guest_and_by_host():
    world = start_world(3, loss=0.05, jitter=10)
    host, g1, g2 = games(world)
    g2.node.held = BAIT_C
    press(g2, "misc_local/add_bait")
    settle(world)
    assert press(g1, "misc_local/open") == "unavailable"                  # not ready before a day
    advance(world, DAY - 1)
    assert press(g1, "misc_local/open") == "unavailable"
    advance(world, 1)
    assert press(g1, "misc_local/open") is False                         # vetoed, asked of the host
    settle(world)
    assert host.node.trap() == (None, None) and len(g1.node.yields) == 0 and g1.node.sounds.count("SoundEffects/Tools/FishingRodRetract") == 1
    got = {i: n for i, n in g1.node.inv.items() if i in YIELD_ITEMS}
    yield_ok(sorted(got.items()), "common")
    assert not any(i in YIELD_ITEMS for g in (host, g2) for i in g.node.inv), "someone else got the yield"
    check_same(world, "guest open")
    check_records(world, "guest open")
    # The host baits and opens with the game's own interactions; the guests see each change.
    host.node.held = BAIT_U
    assert press(host, "misc_local/add_bait") is None
    settle(world, 1500)
    check_same(world, "host bait")
    assert press(g2, "misc_local/add_bait") == "unavailable"
    advance(world, DAY)
    assert press(host, "misc_local/open") is None
    settle(world, 1500)
    assert len(host.node.yields) == 1 and host.node.trap() == (None, None)
    yield_ok(host.node.yields[0], "uncommon")
    check_same(world, "host open")
    assert host.node.rt["fishtrap"]["opened"] == 1                       # the host's own open is not a request
    clean(world, "open")
    print("PASS: an open by a guest or by the host empties the trap once; the yield goes to whoever opened it")


def test_two_players_race():
    for seed in range(10):
        world = start_world(40 + seed, loss=0.1, dup=0.1, jitter=40)
        host, g1, g2 = games(world)
        before = bait_total(world)
        # Two guests bait at the same moment.
        g1.node.held, g2.node.held = BAIT_C, BAIT_R
        press(g1, "misc_local/add_bait")
        press(g2, "misc_local/add_bait")
        settle(world)
        assert bait_total(world) == before - 1, (seed, bait_total(world), before)
        winner = host.node.trap()[1]
        assert winner in ("common", "rare")
        check_same(world, f"race bait {seed}")
        # Everybody opens at once, the host included on odd seeds (its press is the game's, at once).
        advance(world, DAY)
        players = [g1, g2] + ([host] if seed % 2 else [])
        random.Random(seed).shuffle(players)
        for g in players:
            press(g, "misc_local/open")
        settle(world, 4000)
        retracts = sum(g.node.sounds.count("SoundEffects/Tools/FishingRodRetract") for g in world.games.values())
        assert retracts == 1, (seed, retracts)
        fish = sum(g.node.inv.get(FISH_ITEMS[winner], 0) for g in world.games.values())
        assert fish >= 1 and host.node.trap() == (None, None)
        losers = [g for g in (g1, g2) if g.node.sounds.count("SoundEffects/Tools/FishingRodRetract") == 0]
        assert all(any("already emptied" in n for n in g.node.notes) for g in losers if g in players), seed
        check_same(world, f"race open {seed}")
        check_records(world, f"race {seed}")
        clean(world, f"race {seed}")
    print("PASS: two players baiting and two or three players opening at once: one bait taken, one yield given, to one player")


def test_lossy_rounds():
    """Many random rounds by random players on a bad network; the bait and yield accounting always balances."""
    for seed in range(4):
        world = start_world(70 + seed, loss=0.2, dup=0.2, jitter=60)
        rng = random.Random(seed)
        host = world.games[0]
        before = bait_total(world)
        host_opens = 0
        for step in range(40):
            g = world.games[rng.randrange(3)]
            g.node.held = rng.choice([BAIT_C, BAIT_U, BAIT_R, 50])
            key = rng.choice(["misc_local/add_bait", "misc_local/open"])
            got = press(g, key)
            if g.slot == 0 and key == "misc_local/open" and got is None:
                host_opens += 1
            world.run(rng.choice([20, 100, 400]))
            if rng.random() < 0.3:
                advance(world, DAY)
        settle(world, 6000)
        opened = opened_on_host(world, host_opens)
        retracts = sum(g.node.sounds.count("SoundEffects/Tools/FishingRodRetract") for g in world.games.values())
        in_trap = 0 if host.node.trap()[0] is None else 1
        assert retracts == opened, (seed, retracts, opened)
        assert before - bait_total(world) == opened + in_trap, (seed, before, bait_total(world), opened, in_trap)
        assert opened > 2, ("too few rounds to mean anything", seed, opened)
        check_same(world, f"lossy {seed}")
        check_records(world, f"lossy {seed}")
        clean(world, f"lossy {seed}")
    print("PASS: random rounds under 20% loss and duplication: every bait taken once, every open gives exactly one yield")


def test_guest_drop_mid_request():
    world = start_world(5, jitter=10)
    host, g1, g2 = games(world)
    g1.node.held = BAIT_C
    world.net.block(0, 1)                                                # the answer is cut off ...
    press(g1, "misc_local/add_bait")
    world.run(300)                                                       # ... the request reaches the host ...
    world.net.partition(0, 1)                                            # ... then the guest is gone for 14 s
    world.run(14000)
    assert host.node.trap()[1] == "common" and g1.node.inv[BAIT_C] == START[BAIT_C]
    world.net.partition(0, 1, False)
    settle(world, 6000)
    assert g1.node.inv[BAIT_C] == START[BAIT_C] - 1, "the answer re-sent after the outage was not paid once"
    check_same(world, "drop bait")
    advance(world, DAY)
    # Cut off before the request reaches the host: it is sent when the guest is back, and applied once.
    world.net.partition(0, 1)
    press(g1, "misc_local/open")
    world.run(12000)
    assert host.node.trap()[1] == "common"
    world.net.partition(0, 1, False)
    settle(world, 6000)
    assert host.node.trap() == (None, None) and g1.node.sounds.count("SoundEffects/Tools/FishingRodRetract") == 1
    check_same(world, "drop open")
    check_records(world, "drop open")
    clean(world, "drop")
    # The guest's game restarts while its open is answered: the yield is in its record, which the new game loads.
    host.node.held = BAIT_U
    press(host, "misc_local/add_bait")
    settle(world, 1500)
    advance(world, DAY)
    press(g2, "misc_local/open")
    world.run(100)
    assert host.node.trap() == (None, None), "the request had not reached the host"
    uid = g2.node.rt["uid"]
    calendar = g2.node.calendar["time"]
    g2 = world.start(2)                                                   # same install, new game session
    g2.node.rt["uid"] = uid
    g2.node.inv.clear()
    g2.node.inv.update(host.node.records[uid])                            # the restarted game loads the host's record
    g2.node.calendar["time"] = calendar
    g2.feature = Driver(g2)
    settle(world, 4000)
    yield_ok(sorted((i, n) for i, n in g2.node.inv.items() if i in YIELD_ITEMS), "uncommon")
    check_same(world, "restart guest")
    check_records(world, "restart guest")
    clean(world, "restart guest")
    print("PASS: a guest away for 14 s, or restarting its game, in the middle of a request: applied once, paid once, nothing lost")


def test_old_answer_after_outage():
    """A guest's answer that the host gives again after an outage describes the trap as it was then. Found by reading: the
    re-sent answer carried the old state, which overwrote the host's newer trap on that guest (an empty trap it could not open)."""
    world = start_world(12, jitter=10)
    host, g1, g2 = games(world)
    host.node.held = BAIT_C
    press(host, "misc_local/add_bait")
    settle(world, 1500)
    advance(world, DAY)
    world.net.block(0, 1)                                                # the answer is cut off ...
    assert press(g1, "misc_local/open") is False
    world.run(300)                                                       # ... the host empties the trap for g1 ...
    assert host.node.trap() == (None, None)
    world.net.partition(0, 1)                                            # ... and g1 is gone for 14 s
    world.run(14000)
    g2.node.held = BAIT_R                                                # meanwhile the trap is baited again
    assert press(g2, "misc_local/add_bait") is False
    world.run(2000)
    assert host.node.trap() == (5000 + DAY, "rare"), host.node.trap()
    world.net.partition(0, 1, False)
    settle(world, 6000)
    assert g1.node.sounds.count("SoundEffects/Tools/FishingRodRetract") == 1, "the yield was not given once"
    yield_ok(sorted((i, n) for i, n in g1.node.inv.items() if i in YIELD_ITEMS), "common")
    check_same(world, "old answer")
    check_records(world, "old answer")
    # The trap works for g1: when it is ready, g1 can open it.
    advance(world, DAY)
    assert press(g1, "misc_local/open") is False, "g1 is not offered the trap it sees baited on the host"
    settle(world)
    assert host.node.trap() == (None, None) and g1.node.sounds.count("SoundEffects/Tools/FishingRodRetract") == 2
    check_same(world, "old answer, open again")
    clean(world, "old answer")
    print("PASS: an answer given again after an outage does not bring back the trap as it was when the request was made")


def test_host_restart():
    world = start_world(6, loss=0.05, jitter=10)
    host, g1, g2 = games(world)
    g1.node.held = BAIT_U
    press(g1, "misc_local/add_bait")
    settle(world)
    assert host.node.trap() == (5000, "uncommon")
    saved = host.node.trap()                                              # the host sleeps: its save holds the trap
    advance(world, DAY)
    # An open in flight when the host dies: nothing is given, nothing is charged.
    world.net.block(1, 0)
    press(g1, "misc_local/open")
    world.run(200)
    calendar = host.node.calendar["time"]
    records = host.node.records
    new = world.start(0)
    new.feature = Driver(new)
    new.node.set_trap(*saved)
    new.node.records = records
    new.node.calendar["time"] = calendar
    world.net.block(1, 0, False)
    settle(world, 6000)
    assert len(g1.node.yields) == 0 and g1.node.sounds.count("SoundEffects/Tools/FishingRodRetract") == 0
    assert not any(i in YIELD_ITEMS for i in g1.node.inv)
    check_same(world, "restart")
    assert g1.node.rt["fishtrap"]["synced"] and g1.node.rt["fishtrap"]["busy"] == ""
    # The trap works with the new host: the guest opens it now.
    assert press(g1, "misc_local/open") is False
    settle(world)
    assert new.node.trap() == (None, None) and g1.node.sounds.count("SoundEffects/Tools/FishingRodRetract") == 1
    check_same(world, "after restart")
    clean(world, "restart")
    print("PASS: a host restart: the trap follows the host's save, a request lost with the old host gives and costs nothing")


def test_expired_answer_is_claimed():
    world = start_world(7, jitter=10)
    host, g1, g2 = games(world)
    host.node.held = BAIT_C
    press(host, "misc_local/add_bait")
    settle(world, 1500)
    advance(world, DAY)
    world.net.block(0, 1)                                                 # the answer does not come back for now
    press(g1, "misc_local/open")
    world.run(500)
    assert host.node.trap() == (None, None)
    ft = g1.node.rt["fishtrap"]
    rid = [k for k in ft["pending"].keys()][0]
    # The event layer says the answer expired from the host's cache: the guest claims the parcel the host kept.
    g1.node.interp.call("mistrimulti_fishtrap_reply", 0, None, GStruct(id=rid, kind="fishtrap_act", lost=False, expired=True))
    world.net.block(0, 1, False)
    settle(world, 4000)                                                   # (the real answer arriving late is ignored)
    assert g1.node.sounds.count("SoundEffects/Tools/FishingRodRetract") == 1
    yield_ok(sorted((i, n) for i, n in g1.node.inv.items() if i in YIELD_ITEMS), "common")
    assert len(host.node.rt["fishtrap"]["parcels"]) == 0
    # A second claim for the same open gets nothing.
    g1.node.call("mistrimulti_event_request", "fishtrap_act", {"a": "claim", "w": rid})
    settle(world)
    assert g1.node.sounds.count("SoundEffects/Tools/FishingRodRetract") == 1
    check_records(world, "expired")
    clean(world, "expired")
    print("PASS: an answer that expired from the host's cache: the yield is claimed from the host once")


def test_parcel_needs_the_bound_install():
    """The uid in a snapshot is only a claim (docs/SECURITY.md): a guest that puts another player's uid in its snapshot must not
    claim that player's parcel (the yield of an open whose answer expired), which would leave the opener with nothing."""
    world = start_world(17, jitter=10)
    host, g1, g2 = games(world)
    # What MistriMultiTrust.gml answers: a slot's verified install is bound to that slot's own uid only.
    host.node.rt["trust_bound"] = lambda slot, uid: uid == f"local:{int(slot):032x}"
    host.node.held = BAIT_C
    press(host, "misc_local/add_bait")
    settle(world, 1500)
    advance(world, DAY)
    world.net.block(0, 1)                                                 # the opener's answer does not come back for now
    press(g1, "misc_local/open")
    world.run(500)
    assert host.node.trap() == (None, None)
    rid = [k for k in g1.node.rt["fishtrap"]["pending"].keys()][0]
    # Guest 2 claims to be guest 1 (request ids are the stream, which every frame shows, and a counter) and asks for its parcel.
    g2.node.rt["uid"] = g1.node.rt["uid"]
    world.run(1000)
    cid = g2.node.call("mistrimulti_event_request", "fishtrap_act", {"a": "claim", "w": rid})
    g2.node.rt["fishtrap"]["pending"][cid] = GStruct(a="claim")
    settle(world, 2000)
    assert len(host.node.rt["fishtrap"]["parcels"]) == 1, "another guest took the opener's parcel"
    assert not any(i in YIELD_ITEMS for i in g2.node.inv), g2.node.inv
    g1.node.interp.call("mistrimulti_fishtrap_reply", 0, None, GStruct(id=rid, kind="fishtrap_act", lost=False, expired=True))
    world.net.block(0, 1, False)
    settle(world, 4000)
    yield_ok(sorted((i, n) for i, n in g1.node.inv.items() if i in YIELD_ITEMS), "common")
    assert len(host.node.rt["fishtrap"]["parcels"]) == 0
    print("PASS: a guest that claims another player's uid cannot claim that player's fish trap parcel")


def test_parcel_is_not_claimed_under_another_identity():
    """The host keeps the yield of an open whose answer may be lost as a parcel for the opener's identity (uid), claimed with
    the open's request id (every guest sees that id in the host's result). A guest's frame names its identity, but that is only a
    claim: on the host it counts while bound to the install the helper verified for that slot (docs/SECURITY.md, "Identity
    binding"). A guest naming the opener's identity took the parcel, and the opener, whose answer had expired, got nothing."""
    world = start_world(17, jitter=10)
    host, g1, g2 = games(world)
    host.node.rt["trust_bound"] = lambda slot, uid: uid == "local:%032x" % slot   # each slot's own identity is bound to it
    host.node.held = BAIT_C
    press(host, "misc_local/add_bait")
    settle(world, 1500)
    advance(world, DAY)
    world.net.block(0, 1)                                                 # the answer does not come back for now
    press(g1, "misc_local/open")
    world.run(500)
    assert host.node.trap() == (None, None)
    rid = [k for k in g1.node.rt["fishtrap"]["pending"].keys()][0]
    g2.node.rt["uid"] = g1.node.rt["uid"]                                 # g2's frames name g1's identity
    world.run(1000)
    g2.node.call("mistrimulti_event_request", "fishtrap_act", {"a": "claim", "w": rid})
    world.run(1500)
    assert len(host.node.rt["fishtrap"]["parcels"]) == 1, "a parcel was claimed under another player's identity"
    g2.node.rt["uid"] = "local:%032x" % 2
    g1.node.interp.call("mistrimulti_fishtrap_reply", 0, None, GStruct(id=rid, kind="fishtrap_act", lost=False, expired=True))
    world.net.block(0, 1, False)
    settle(world, 4000)
    assert g1.node.sounds.count("SoundEffects/Tools/FishingRodRetract") == 1
    yield_ok(sorted((i, n) for i, n in g1.node.inv.items() if i in YIELD_ITEMS), "common")
    assert len(host.node.rt["fishtrap"]["parcels"]) == 0
    check_records(world, "parcel identity")
    clean(world, "parcel identity")
    print("PASS: a parcel is claimed only by its opener's verified install, not by a guest naming the opener's identity")


def expire_answer(game):
    """What __mistrimulti_ev_result_in does when the host's answer to this guest's request in flight expired from its cache."""
    rid = list(game.node.rt["fishtrap"]["pending"].keys())[0]
    game.node.interp.call("__mistrimulti_ev_result_in", 0, GStruct(k="fishtrap_act", i=rid, f=game.slot, x=True), True)
    return rid


def test_expired_bait_answer_pays_only_a_yes():
    """Found in the code review (27 Dec 2026, #32): a bait press whose answer expired from the host's cache was settled as a yes
    and the guest gave up a bait. `expired` only says the host handled the request: it may have refused it (another player
    baited the trap first), and then neither the trap nor the guest's stored record changed, so the guest lost a bait for
    nothing. The host keeps the bait it took from each player; a guest whose answer expired asks whether that press was it."""
    world = start_world(19, jitter=10)
    host, g1, g2 = games(world)
    # A yes whose answer expired: the bait is paid, once.
    g1.node.held = BAIT_U
    world.net.block(0, 1)                                                 # the host's answers do not reach g1 for now
    assert press(g1, "misc_local/add_bait") is False
    world.run(500)
    assert host.node.trap() == (5000, "uncommon"), host.node.trap()
    rid = expire_answer(g1)
    world.net.block(0, 1, False)
    settle(world, 4000)
    assert g1.node.inv[BAIT_U] == START[BAIT_U] - 1, ("an accepted bait was not paid", g1.node.inv)
    # Asking about the same press again pays nothing more.
    cid = g1.node.call("mistrimulti_event_request", "fishtrap_act", {"a": "paid", "w": rid})
    g1.node.rt["fishtrap"]["pending"][cid] = GStruct(a="paid", it=BAIT_U)
    settle(world, 2000)
    assert g1.node.inv[BAIT_U] == START[BAIT_U] - 1, ("a bait was paid twice", g1.node.inv)
    check_same(world, "expired yes")
    check_records(world, "expired yes")
    # An ordinary yes (its answer arrives) after the trap was emptied.
    advance(world, DAY)
    press(host, "misc_local/open")
    settle(world, 2000)
    g1.node.held = BAIT_C
    assert press(g1, "misc_local/add_bait") is False
    settle(world, 2000)
    assert host.node.trap()[1] == "common" and g1.node.inv[BAIT_C] == START[BAIT_C] - 1
    advance(world, DAY)
    press(host, "misc_local/open")
    settle(world, 2000)
    # A refusal whose answer expired: the host baits first, g1 (which has not seen that yet) is refused. Nothing is paid.
    host.node.held = BAIT_R
    world.net.block(0, 1)
    press(host, "misc_local/add_bait")
    assert press(g1, "misc_local/add_bait") is False
    world.run(500)
    assert host.node.trap()[1] == "rare", host.node.trap()
    expire_answer(g1)
    world.net.block(0, 1, False)
    settle(world, 4000)
    assert g1.node.inv[BAIT_C] == START[BAIT_C] - 1, ("the refused bait was taken", g1.node.inv)
    assert host.node.rt["fishtrap"]["baited"] == 2
    check_same(world, "expired refusal")
    check_records(world, "expired refusal")
    clean(world, "expired refusal")
    print("PASS: a bait press whose answer expired is paid only when the host took it, once; a refusal costs nothing")


def test_hostile_requests_and_state():
    world = start_world(8, jitter=10)
    host, g1, g2 = games(world)
    for it in (50, 0, ITEM_LEN - 1):                                     # not a bait, on an empty trap
        g1.node.call("mistrimulti_event_request", "fishtrap_act", {"a": "bait", "it": it})
        world.run(300)
        assert host.node.trap() == (None, None), it
    host.node.held = BAIT_C
    press(host, "misc_local/add_bait")
    settle(world, 1500)
    state = host.node.trap()
    bad = [{}, {"a": 5}, {"a": "fish"}, {"a": "bait"}, {"a": "bait", "it": 50}, {"a": "bait", "it": 1.5}, {"a": "bait", "it": "1"},
           {"a": "open"}, {"a": "open", "t": "5000"}, {"a": "open", "t": state[0]}, {"a": "open", "t": state[0] + 1},
           {"a": "claim"}, {"a": "claim", "w": 7}, {"a": "claim", "w": "0-x:1"}, 5, "open", [1]]
    for data in bad:
        g1.node.call("mistrimulti_event_request", "fishtrap_act", data)
        world.run(200)
        assert host.node.trap() == state, data
    advance(world, DAY)
    g1.node.call("mistrimulti_event_request", "fishtrap_act", {"a": "open", "t": state[0] + 1})   # another bait than this one
    settle(world, 1500)
    assert host.node.trap() == state
    # States from a guest, or malformed ones from the host, are ignored.
    g2.node.call("mistrimulti_event_emit", "fishtrap_state", {"t": -1, "r": ""})
    for s in ({"t": 5, "r": "golden"}, {"t": -1, "r": "rare"}, {"t": 1.5, "r": "rare"}, {"t": "5", "r": "rare"}, {"r": "rare"}, 7):
        host.node.call("mistrimulti_event_emit", "fishtrap_state", s)
    settle(world, 2000)
    check_same(world, "hostile")
    assert host.node.record_calls == 0
    assert not any(i in YIELD_ITEMS for g in games(world) for i in g.node.inv)
    for g in games(world):
        assert g.node.call("mistrimulti_events_debug")["errors"] == 0
        g.warnings[:] = [w for w in g.warnings if "state was rejected" not in w]
    clean(world, "hostile")
    print("PASS: hostile requests and states change nothing and raise nothing")


def test_host_and_single_player_untouched():
    world = make_world(9, guests=0)
    world.run(1000)
    host = world.games[0]
    for key in ("misc_local/add_bait", "misc_local/open", "misc_local/inspect"):
        out = host.node.interp.call("mistrimulti_fishtrap_take_press", GStruct(local_key=key, subject=GInstance(object_index=TRAP)))
        assert out is None, key
    assert press(host, "misc_local/add_bait") is None and host.node.trap() == (5000, "common")
    advance(world, DAY)
    assert press(host, "misc_local/open") is None and len(host.node.yields) == 1
    world.run(1000)
    assert host.node.call("mistrimulti_events_debug")["backlog"] == 0
    # Single player (multiplayer off) and a guest's other presses are left to the game.
    world2 = start_world(10)
    g1 = world2.games[1]
    call = lambda k, o: g1.node.interp.call("mistrimulti_fishtrap_take_press", GStruct(local_key=k, subject=GInstance(object_index=o)))
    assert call("misc_local/inspect", TRAP) is None and call("misc_local/add_bait", OTHER) is None and call("misc_local/open", OTHER) is None
    g1.node.rt["enabled"] = False
    assert call("misc_local/add_bait", TRAP) is None and call("misc_local/open", TRAP) is None
    print("PASS: the host and single player use the game's own trap; a guest's other presses are untouched")


def test_waiting_for_host():
    world = make_world(11)
    g1 = world.games[1]
    world.net.block(0, 1)
    world.run(1500)
    g1.node.held = BAIT_C
    assert press(g1, "misc_local/add_bait") is False                     # nothing from the host yet: no request
    assert any("Waiting for the host" in n for n in g1.node.notes) and len(g1.node.rt["fishtrap"]["pending"]) == 0
    world.net.block(0, 1, False)
    settle(world)
    assert g1.node.rt["fishtrap"]["synced"]
    # A guest that joins after the trap changed (the change was already acknowledged by everyone) gets it too.
    host = world.games[0]
    host.node.held = BAIT_R
    press(host, "misc_local/add_bait")
    settle(world, 3000)
    g3 = world.start(3, FishNode)
    g3.feature = Driver(g3)
    settle(world, 3000)
    assert g3.node.rt["fishtrap"]["synced"] and g3.node.trap() == host.node.trap() == (5000, "rare"), g3.node.trap()
    print("PASS: before the host's trap has arrived a guest's press waits and asks nothing")


def test_joining_mid_day():
    """The joiner's world is the host's morning save (docs/SYNC-GUESTSAVE.md, Joining mid-day): a trap the host baited while it
    played alone (nobody connected, mask 0) reaches the guest when it joins."""
    world = make_world(13, guests=1)
    host, g1 = games(world)
    world.net.partition(0, 1)
    world.run(1500)
    assert host.node.rt["mask"] == 0
    host.node.held = BAIT_U
    assert press(host, "misc_local/add_bait") is None
    world.run(1000)
    assert g1.node.trap() == (None, None) and not g1.node.rt["fishtrap"]["synced"]
    world.net.partition(0, 1, False)
    settle(world)
    assert g1.node.rt["fishtrap"]["synced"] and g1.node.trap() == host.node.trap() == (5000, "uncommon"), g1.node.trap()
    advance(world, DAY)
    assert press(g1, "misc_local/open") is False
    settle(world)
    assert host.node.trap() == (None, None) and any(i in YIELD_ITEMS for i in g1.node.inv)
    check_same(world, "mid-day join")
    clean(world, "mid-day join")
    print("PASS: a trap baited before anyone joined reaches a guest that joins mid-day")


def test_int64_clock():
    world = start_world(20)
    host, g1, g2 = games(world)
    for g in (host, g1, g2):
        g.node.calendar["time"] = Int64(5000)
    host.node.held = BAIT_R
    assert press(host, "misc_local/add_bait") is None                     # the host's own bait: the trap holds an int64 time
    settle(world)
    assert g1.node.trap() == (5000, "rare"), ("the guest never saw the host's bait", g1.node.trap())
    check_same(world, "int64 clock")
    for g in (host, g1, g2):
        g.node.calendar["time"] = Int64(5000 + DAY)
    assert press(g1, "misc_local/open") is False
    settle(world)
    assert len(g1.node.yields) == 0 and host.node.trap() == (None, None)
    assert any(i in YIELD_ITEMS for i in g1.node.inv), g1.node.inv
    g1.node.held = BAIT_C
    assert press(g1, "misc_local/add_bait") is False                      # a guest's bait: the host stamps its own int64 clock
    settle(world)
    for g in (host, g1, g2):
        assert g.node.trap() == (5000 + DAY, "common"), (g.slot, g.node.trap())
    clean(world, "int64 clock")
    print("PASS: a trap baited with the game's int64 clock reaches the guests")


def test_int64_item_ids():
    """ItemId is a game enum: its values are int64 (the game's requirements_pass tells them apart with is_int64). The host's
    yield is rolled from such literals (every roll has seaweed or water chestnuts)."""
    keys = ("Seaweed", "WaterChestnut", "TreasureBoxCopper", "TreasureBoxSilver", "TreasureBoxGold", "EssenceStoneTiny",
            "EssenceStoneSmall", "EssenceStoneMedium")
    saved = {k: ITEM_ID[k] for k in keys}
    try:
        for k in keys:
            ITEM_ID[k] = Int64(saved[k])
        world = start_world(21)
        host, g1, g2 = games(world)
        g1.node.held = Int64(BAIT_C)            # the inventory's ids come from the native try_string_to_item_id
        assert press(g1, "misc_local/add_bait") is False
        settle(world)
        assert host.node.trap() == (5000, "common"), host.node.trap()
        advance(world, DAY)
        assert press(g1, "misc_local/open") is False
        settle(world)
        assert host.node.trap() == (None, None), ("the guest's open was refused", g1.node.notes)
        assert any(i in YIELD_ITEMS for i in g1.node.inv), g1.node.inv
        check_records(world, "int64 ids")
        clean(world, "int64 ids")
    finally:
        for k in keys:
            ITEM_ID[k] = saved[k]
    print("PASS: a guest opens the trap although the game's item ids are int64")


TESTS = [test_int64_item_ids, test_int64_clock, test_guest_baits_host_applies_once, test_refusal_costs_nothing, test_open_by_guest_and_by_host, test_two_players_race,
         test_lossy_rounds, test_guest_drop_mid_request, test_old_answer_after_outage, test_host_restart, test_expired_answer_is_claimed,
         test_parcel_needs_the_bound_install, test_parcel_is_not_claimed_under_another_identity, test_expired_bait_answer_pays_only_a_yes,
         test_hostile_requests_and_state,
         test_host_and_single_player_untouched, test_waiting_for_host, test_joining_mid_day]


def main():
    names = sys.argv[1:]
    for test in TESTS:
        if not names or test.__name__ in names:
            test()
    print("all fish trap tests passed")


if __name__ == "__main__":
    main()
