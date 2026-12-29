"""The shared town request board on the event layer, running its real GML.

    python3 tests/test_request_board.py [test_name ...]

MistriMultiRequests.gml (with the record helpers of MistriMultiProgress.gml) runs unmodified in tests/gml_subset.py on top of
MistriMultiEvents.gml, over the simulated helpers and lossy network of tests/event_sim.py. Only the engine is stubbed, after the
game's own scripts: the board list (List.remove asserts on a missing entry), create_request_board (the day's seeded pick from the
local player's own quest log, with the `request_board.fetch_pool` filter where the MMAPI seam sits, and the crown quest chain),
the board menu's Accept (QUEST_LOG.start, then REQUEST_BOARD.remove(find_lazy(q)), local first), the quest log, the world facts
(T2R), quest completion that pays the player, the guests' progress checkpoints into the host's records, and the host's save.

Properties checked: one owner per request ever and one payment; every board shows the host's board minus what that player has;
nothing on a board that a player holds; the first of two simultaneous accepts wins and the other game takes the quest back with a
notification; packet loss, duplication, reordering, a guest away beyond the 10 s expiry, a guest that crashes right after taking a
request, a host restart from its save, a stale open menu, the day rebuild that only the host's board survives, the crown chain,
and hostile claims. This checks the logic and the wiring; it does not replace the game (docs/SYNC-REQUESTS.md).
"""
import json
import random
import sys

from event_sim import World
import gml_subset as gml
from test_event_features import FeatureNode

DISK = {}                       # the host's files (players' progress records; they survive a restart)
STORY, CROWN_CAT, FETCH, HEART = 0, 1, 2, 3
RANDOM = ["fetch_" + c for c in "abcdefghijkl"]
ALWAYS = ["always_1", "always_2"]
CROWNS = ["crown_1", "crown_2", "crown_3"]
STORY_Q = "story_board"
# request_board.toml: tall_dark_and_mysterious (balor 2 hearts), becoming_junipers_guinea_pig (juniper 2), the_annual_check_up
# (valen 2) are entries of heart_quests.toml (QuestCategory.Heart), each the start of that villager's two-heart story.
HEARTS = {"tall_dark_and_mysterious": "balor", "becoming_junipers_guinea_pig": "juniper", "the_annual_check_up": "valen"}
# request_board.toml: random requests that need another request done first (request_for_uncommon_bait needs
# request_for_common_bait, request_for_rare_bait the uncommon one, request_for_golden_duck_mayonnaise request_for_duck_mayonnaise).
FOLLOW_UPS = {"fetch_next": "fetch_a"}
PER_DAY = 8                     # fiddle misc/fetch_quests_per_day: the game stops when the whole board has this many
QUESTLOG_MENU = 11


def category(name):
    if name in HEARTS:
        return HEART
    if name == STORY_Q or str(name).startswith("story"):
        return STORY
    if str(name) in CROWNS:
        return CROWN_CAT
    return FETCH


def make_list(items=()):
    arr = list(items)
    lst = gml.GStruct()
    lst["items"] = arr

    def remove(i):
        if i is None or not 0 <= int(i) < len(arr):
            if len(arr) == 1:                        # List.remove with one element swap-removes index 0, whatever was asked
                return arr.pop(0)
            raise AssertionError("List.remove: tried index remove at %r, count %d (the game would crash)" % (i, len(arr)))
        return arr.pop(int(i))

    def find_lazy(v):
        return arr.index(v) if v in arr else None
    lst.update(count=lambda: len(arr), get=lambda i: arr[int(i)], push=lambda v: arr.append(v), remove=remove,
               find_lazy=find_lazy, clear=lambda: arr.clear(), is_empty=lambda: not arr)
    return lst


class RbNode(FeatureNode):
    extra_files = FeatureNode.extra_files + ("MistriMultiRequests.gml",)

    def builtins(self):
        out = super().builtins()
        self.active = {}                # quest -> stage
        self.completed = set()
        self.facts = {}
        self.paid = []                  # quests this game paid its player for
        self.notes = []
        self.hearts = set()             # villagers this player has two hearts with
        self.menu_open = False
        self.menu_items = []            # what an open board menu shows (the list as it was when it opened)
        self.hooks = {}                 # MMAPI hook -> the mod's handlers (mmapi_on, mmapi_filter)
        self.pool_front = []            # requests the day's shuffle puts first (a test that needs one picked)
        ari = gml.GStruct(name="test", crown_cooldown=0)
        ari["ready_for_crown_quest"] = lambda: ari["crown_cooldown"] is not None and ari["crown_cooldown"] <= 0
        self.ari_struct = ari
        node = self
        active = gml.GStruct(contains_key=lambda k: k in node.active, keys=lambda: gml.GArray(node.active),
                             get=lambda k: gml.GStruct(current_stage=node.active[k]) if k in node.active else None,
                             remove=lambda k: node.active.pop(k, None), insert=lambda k, v: node.active.__setitem__(k, 0))
        completed = gml.GStruct(contains=lambda k: k in node.completed, keys=lambda: gml.GArray(sorted(node.completed)),
                                insert=lambda k: node.completed.add(k), remove=lambda k: node.completed.discard(k))
        t2r = gml.GStruct(read=lambda k: node.facts.get(k), write=lambda k, v: node.facts.__setitem__(k, v))

        def read(path):
            try:
                return gml.from_json(json.loads(DISK[path]))
            except (KeyError, ValueError):
                return None

        def rename(a, b):
            DISK[b] = DISK.pop(a)

        def get_menu(m):
            return gml.GStruct(kind=m) if m == QUESTLOG_MENU and node.menu_open else None
        out.update({
            "ARI": ari, "QUEST_LOG": gml.GStruct(active=active, completed=completed), "T2R": t2r,
            "REQUEST_BOARD": make_list(), "ListFromArray": lambda a: make_list(a),
            "QUESTS": gml.GStruct(get=lambda n: gml.GStruct(category=category(n)) if isinstance(n, str) and (
                n in RANDOM or n in ALWAYS or n in CROWNS or n == STORY_Q or n in HEARTS or n in FOLLOW_UPS) else None),
            "QuestCategory": gml.GStruct(Story=STORY, Crown=CROWN_CAT, Fetch=FETCH, Heart=HEART),
            "CROWN_QUESTS": gml.GArray(gml.GStruct(quest=q, requirements=None) for q in CROWNS),
            "REQUEST_BOARD_ENTRIES": node.entries_map(),
            "requirements_pass": node.requirements_pass,
            "ANCHOR": gml.GStruct(get_menu=get_menu, wrap_for_local=lambda t: t),
            "Menu": gml.GStruct(QuestLog=QUESTLOG_MENU, Dingaling=7),
            "create_notification": lambda t: node.notes.append(t),
            "file_exists": lambda p: p in DISK, "try_read_json_file": read,
            "save_text_file": lambda p, t: DISK.__setitem__(p, t), "file_rename": rename,
            "string": lambda v: str(v) if isinstance(v, (int, str)) else gml.gml_string(v),
            "mistrimulti_player_path": lambda uid: "/w/players/" + uid + ".json",
            "is_nullish": lambda v: v is None,
            "mmapi_on": lambda hook, fn: node.hooks.setdefault(hook, []).append(fn),
            "mmapi_filter": lambda hook, fn: node.hooks.setdefault(hook, []).append(fn),
        })
        return out

    def entries_map(self):
        """RequestBoard.gml load_request_board_entries(): quest -> { randomly_selected, requirements } (a Map)."""
        entries = {q: gml.GStruct(randomly_selected=False, requirements=gml.GStruct()) for q in ALWAYS + CROWNS + [STORY_Q]}
        entries.update({q: gml.GStruct(randomly_selected=True, requirements=gml.GStruct()) for q in RANDOM})
        entries.update({q: gml.GStruct(randomly_selected=False, requirements=gml.GStruct(reached_heart_level=npc))
                        for q, npc in HEARTS.items()})
        entries.update({q: gml.GStruct(randomly_selected=True, requirements=gml.GStruct(completed_quest=first))
                        for q, first in FOLLOW_UPS.items()})
        self.entries = entries
        return gml.GStruct(keys=lambda: gml.GArray(entries), get=lambda k: entries.get(k),
                           contains_key=lambda k: k in entries)

    def requirements_pass(self, req):
        """The game's requirements_pass: reached_heart_level reads THIS player's hearts, completed_quest THIS game's quest log
        (Requirements.gml, QUEST_LOG.completed)."""
        npc = req.get("reached_heart_level") if isinstance(req, dict) else None
        first = req.get("completed_quest") if isinstance(req, dict) else None
        return (npc is None or npc in self.hearts) and (first is None or first in self.completed)

    def setup(self):
        super().setup()
        self.rt.update(player_ready=True, character_pending=False, world_path="/w", world_key="world_1", enabled=True)

    # ---- the game -----------------------------------------------------------------------------------------------------

    @property
    def board(self):
        return self.interp.builtins["REQUEST_BOARD"]

    def board_names(self):
        return list(self.board["items"])

    def held(self, q):
        return q in self.active or q in self.completed

    def create_request_board(self, day, seed=1234):
        """RequestBoard.gml create_request_board(), seeded by the world and the day, from this player's own quest log."""
        requests = []
        if self.ari_struct["ready_for_crown_quest"]():
            last = None
            for i in range(len(CROWNS) - 1, -1, -1):
                if self.held(CROWNS[i]):
                    last = i
                    break
            offer = CROWNS[0] if last is None else (CROWNS[last + 1] if last + 1 < len(CROWNS) else None)
            if offer is not None and offer not in self.active:
                requests.append(offer)
        requests += ALWAYS + [STORY_Q] + [q for q, npc in HEARTS.items() if npc in self.hearts]
        if day >= 1:
            pool = list(RANDOM)
            random.Random(seed + day).shuffle(pool)
            pool += list(FOLLOW_UPS)
            pool = self.pool_front + [q for q in pool if q not in self.pool_front]
            ctx = gml.GStruct(random_pool=make_list(pool), random_slots=PER_DAY)
            got = self.interp.call("mistrimulti_requests_fetch_pool", ctx, None)
            if got is not None:
                ctx = got
            keys = ctx["random_pool"]
            for i in range(keys["count"]()):
                k = keys["get"](i)
                if not self.held(k) and self.requirements_pass(self.entries[k]["requirements"]):
                    requests.append(k)
                    if len(requests) >= ctx["random_slots"]:
                        break
        requests = [q for q in requests if not self.held(q)]
        for fn in self.hooks.get("request_board.fetch_pool_ready", []):     # emitted by create_request_board before it returns
            self.interp.invoke(fn, [gml.GStruct(final_pool=make_list(requests))])
        self.interp.builtins["REQUEST_BOARD"] = make_list(requests)

    def start(self, q):
        self.active[q] = 0
        self.facts["quest_%s_in_progress" % q] = True
        self.facts["quest_%s_complete" % q] = False

    def accept(self, q):
        """The board menu's Accept button (QuestLogMenu.gml), on what the menu shows."""
        shown = self.menu_items if self.menu_open else self.board_names()
        assert q in shown, (self.slot, q, shown)
        self.start(q)
        self.board["remove"](self.board["find_lazy"](q))
        if q in CROWNS:
            self.ari_struct["crown_cooldown"] = 7

    def open_menu(self):
        self.menu_open = True
        self.menu_items = self.board_names()

    def close_menu(self):
        self.menu_open = False
        self.menu_items = []

    def complete(self, q):
        """Turning the request in: QuestLog.complete; the game pays the local player."""
        if q not in self.active:
            return False
        del self.active[q]
        self.completed.add(q)
        self.paid.append(q)
        return True

    def record(self):
        return {"active": [{"name": q, "task": s, "board": {}} for q, s in sorted(self.active.items())],
                "done": sorted(self.completed), "times": {q: 1 for q in sorted(self.completed)}, "manual": [], "board_read": []}


class TrustedRbNode(RbNode):
    """RbNode with the host's identity binding (MistriMultiTrust.gml): the helper's verified install of each slot is
    bridge/auth_<slot>.json, and trust.json binds each identity to one install (made when the player's record is handed out)."""
    extra_files = RbNode.extra_files + ("MistriMultiTrust.gml",)

    def builtins(self):
        out = super().builtins()
        out.update({"mistrimulti_data_dir": lambda: "/mod", "read_text_file": lambda p: DISK[p], "mmapi_log_info": lambda *a: None})
        return out


def record_path(host, uid):
    return host.interp.call("mistrimulti_progress_path", uid)


def checkpoint(world, game, revision=None):
    """The guest's progress upload, stored by the host (MistriMultiProgress.gml), here only its quest section."""
    host = world.games[0].node
    uid = game.node.rt["uid"]
    path = record_path(host, uid)
    old = json.loads(DISK[path]) if path in DISK else {"revision": 0}
    rev = old["revision"] + 1 if revision is None else revision
    DISK[path] = json.dumps({"v": 1, "revision": rev, "data": {"v": 1, "uid": uid, "world": "world_1",
                                                                "sections": {"quests": game.node.record()}}})
    host.rt["progress_members"][uid] = True


def stored(world, slot):
    host = world.games[0].node
    uid = f"local:{slot:032x}"
    path = record_path(host, uid)
    return json.loads(DISK[path])["data"]["sections"]["quests"] if path in DISK else None


class Driver:
    def __init__(self, game, every=1000):
        self.game, self.node = game, game.node
        self.node.interp.call("mistrimulti_requests_register_events")
        self.node.interp.call("mistrimulti_requests_register_hooks")
        self.every, self.last, self.checkpoints = every, 0, True

    def frame(self):
        rt = self.node.rt
        return {"epoch": rt["epoch"], "uid": rt["uid"], "world": rt["world_key"], "room": "town:undefined", "x": 80, "y": 80}

    def tick(self, now):
        self.node.interp.call("mistrimulti_requests_tick")
        if self.game.slot != 0 and self.checkpoints and now - self.last >= self.every and 0 in self.game.world.games:
            self.last = now
            checkpoint(self.game.world, self.game)


def make_world(seed, guests=2, node=RbNode, **faults):
    DISK.clear()
    world = World(seed, {i: node for i in range(guests + 1)}, **faults)
    for game in world.games.values():
        game.feature = Driver(game)
    host = world.games[0].node
    host.create_request_board(1)
    names = host.board_names()
    for game in world.games.values():          # every guest downloaded the host's save: the host's saved board
        if game.slot != 0:
            game.node.interp.builtins["REQUEST_BOARD"] = make_list(names)
            host.rt["progress_members"][game.node.rt["uid"]] = True
    return world


def start_world(seed, **faults):
    world = make_world(seed, **faults)
    world.run(4000)
    return world


def settle(world, ms=3000):
    world.run(ms)


def host_board(world):
    return list(world.games[0].node.rt["requests"]["board"])


def new_day(world, day, ms=4000, order=None):
    """Every game runs its own new day (the guests' own rebuild included); the host's board is the one that counts."""
    for slot in (order or sorted(world.games)):
        world.games[slot].node.create_request_board(day)
        world.run(30)
    settle(world, ms)


def save_host(world):
    """The host's save: its board, quest log and world facts, and the players' records committed with it."""
    host = world.games[0].node
    return {"board": host.board_names(), "active": dict(host.active), "completed": set(host.completed),
            "facts": dict(host.facts), "cooldown": host.ari_struct["crown_cooldown"],
            "disk": {k: v for k, v in DISK.items() if ".progress" in k}}


def restart_host(world, save):
    """The host's game restarts from that save (the commit restores the players' records of the save)."""
    for k in [k for k in DISK if ".progress" in k]:
        del DISK[k]
    DISK.update(save["disk"])
    game = world.start(0)
    node = game.node
    node.interp.builtins["REQUEST_BOARD"] = make_list(save["board"])
    node.active.update(save["active"])
    node.completed |= save["completed"]
    node.facts.update(save["facts"])
    node.ari_struct["crown_cooldown"] = save["cooldown"]
    for slot in world.games:
        if slot != 0:
            node.rt["progress_members"][f"local:{slot:032x}"] = True
    game.feature = Driver(game)
    return game


def rejoin_guest(world, slot):
    """A guest's game restarts (crash) and joins again: it downloads the host's saved board and restores its stored record."""
    host = world.games[0].node
    rec = stored(world, slot)
    game = world.start(slot)
    node = game.node
    node.rt["player_ready"] = True
    if rec is not None:
        for a in rec["active"]:
            node.active[a["name"]] = a["task"]
        node.completed |= set(rec["done"])
    node.interp.builtins["REQUEST_BOARD"] = make_list(host.board_names())
    game.feature = Driver(game)
    return game


# ---- invariants ------------------------------------------------------------------------------------------------------

def owners(world, q):
    return [g.slot for g in world.games.values() if g.node.held(q)]


def check(world, label, settled=True):
    games = sorted(world.games.values(), key=lambda g: g.slot)
    allq = set(RANDOM + ALWAYS + CROWNS)
    for q in allq:
        # Between a local accept and the host's answer two games can hold the same request; once settled only one does.
        assert not settled or len(owners(world, q)) <= 1, f"{label}: {q} held by {owners(world, q)}"
        paid = sum(g.node.paid.count(q) for g in games)
        assert paid <= 1, f"{label}: {q} paid {paid} times"
    if not settled:
        return
    board = host_board(world)
    for q in board:
        assert q not in allq or not owners(world, q), f"{label}: {q} on the board but held by {owners(world, q)}"
    for q in board:
        assert category(q) != HEART, f"{label}: heart request {q} on the world's board"
    for g in games:
        want = expected_board(g.node, board)
        assert g.node.board_names() == want, f"{label}: game {g.slot} shows {g.node.board_names()}, board {board}"
        if g.slot != 0:
            assert list(g.node.rt["requests"]["board"]) == board, (label, g.slot)
        debug = g.node.call("mistrimulti_requests_debug")
        assert list(debug["pending"]) == [], (label, g.slot, debug)


def expected_board(node, board):
    """The world's board minus what this player holds, with this player's own heart requests after the crown offer."""
    shared = [q for q in board if not node.held(q) and category(q) != HEART]
    own = [q for q, npc in HEARTS.items() if npc in node.hearts and not node.held(q)]
    at = 0
    while at < len(shared) and shared[at] in CROWNS:
        at += 1
    return shared[:at] + own + shared[at:]


def clean(world, label):
    for game in world.games.values():
        assert game.node.call("mistrimulti_events_debug")["errors"] == 0, (label, game.slot, game.warnings[:3])
        assert game.warnings == [], (label, game.slot, game.warnings[:3])


def takeable(world):
    return [q for q in host_board(world) if category(q) not in (STORY, HEART)]


# ---- scenarios -------------------------------------------------------------------------------------------------------

def test_one_board_for_everyone():
    world = start_world(1, jitter=20)
    host, g1, g2 = (world.games[i].node for i in range(3))
    board = host_board(world)
    assert board == host.board_names() and len(board) >= 5, board
    check(world, "join")
    # A guest's own new day builds a different board from its own quest log; only the host's survives.
    g1.start("fetch_l")                                     # g1 holds a request the host does not know about yet
    g1.complete("fetch_l")
    g2.start("always_2")                                  # g2 finished a fixed request outside the board: only its record knows
    g2.complete("always_2")
    checkpoint(world, world.games[1])
    checkpoint(world, world.games[2])
    g1.accept("always_1")                                 # taken through the board: the host's game alone would offer it again
    settle(world)
    new_day(world, 2)
    board = host_board(world)
    assert "fetch_l" not in board and "always_1" not in board and "always_2" not in board, board
    check(world, "day 2")
    clean(world, "board")
    print("PASS: one board: every guest shows the host's board (on join and after the day rebuild only the host's counts)")


def test_accept_takes_it_off_every_board_and_pays_once():
    world = start_world(2, jitter=20)
    host, g1, g2 = (world.games[i].node for i in range(3))
    q = takeable(world)[0]
    g1.accept(q)
    settle(world)
    assert owners(world, q) == [1] and q not in host_board(world)
    check(world, "taken")
    assert stored(world, 1) is not None and q in [a["name"] for a in stored(world, 1)["active"]]
    assert host.facts["mm_board_taken"] and json.loads(host.facts["mm_board_taken"])[q] == g1.rt["uid"]
    assert g1.complete(q) and g1.paid == [q]
    settle(world)
    # The host takes one too: its own claim goes through the same path.
    q2 = takeable(world)[0]
    host.accept(q2)
    settle(world)
    assert owners(world, q2) == [0] and q2 not in host_board(world)
    check(world, "host takes")
    # Many days later the finished and the taken requests never come back on anyone's board.
    for day in range(2, 12):
        new_day(world, day, ms=2000)
        board = host_board(world)
        assert q not in board and q2 not in board, (day, board)
        check(world, f"day {day}")
    clean(world, "accept")
    print("PASS: accepting takes the request off every board; the taker alone has it and is paid once; it never returns")


def test_open_board_claims_once():
    """Seen in the real game on 29 Dec: a guest accepted a request and left the board open. Its game claimed the same request again
    after every answer, about 8 times a second, until the menu was closed."""
    world = start_world(12, jitter=20)
    host, g1 = (world.games[i].node for i in range(2))
    q = takeable(world)[0]
    g1.open_menu()
    before = g1.call("mistrimulti_events_debug")["next"]
    g1.accept(q)
    settle(world, 10000)
    sent = g1.call("mistrimulti_events_debug")["next"] - before
    assert owners(world, q) == [1] and q not in host_board(world)
    assert not g1.call("mistrimulti_requests_debug")["pending"], "the claim is settled although the board is still open"
    assert sent <= 3, f"one claim is enough, {sent} events were sent"
    g1.close_menu()
    settle(world)
    check(world, "closed")
    clean(world, "open board")
    print("PASS: a guest that leaves the board open after accepting claims the request once")


def test_two_accept_at_once():
    for seed, faults, pair in ((3, dict(jitter=40), (1, 2)), (4, dict(loss=0.15, dup=0.15, jitter=60, latency=25), (0, 1)),
                               (5, dict(jitter=10), (2, 0)), (6, dict(loss=0.25, jitter=80, latency=40), (1, 2))):
        world = start_world(seed, **faults)
        q = takeable(world)[0]
        a, b = (world.games[s].node for s in pair)
        a.accept(q)
        b.accept(q)                                          # both menus showed it: both games started it locally
        settle(world, 8000)
        held = owners(world, q)
        assert len(held) == 1, (seed, held)
        loser = b if held[0] == pair[0] else a
        assert loser.notes == ["Another player took this request first."], (seed, loser.notes)
        assert loser.facts["quest_%s_in_progress" % q] is False
        assert q not in host_board(world)
        check(world, f"race {seed}")
        clean(world, f"race {seed}")
    print("PASS: two players accept the same request at once (guest/guest, host/guest, under loss): one keeps it, the other gives it back")


def test_random_play_under_faults():
    for seed, faults in ((7, dict(jitter=30)), (8, dict(loss=0.2, dup=0.2, jitter=70, latency=30)),
                         (9, dict(loss=0.1, dup=0.3, jitter=120, latency=10))):
        world = start_world(seed, **faults)
        rng = random.Random(seed)
        day = 1
        for step in range(120):
            g = world.games[rng.randrange(3)].node
            names = [q for q in g.board_names() if category(q) != STORY]
            r = rng.random()
            if names and r < 0.45:
                g.accept(rng.choice(names))
            elif r < 0.7 and g.active:
                # Turning a request in takes far longer than a claim's round trip: only settled claims are finished.
                settled_q = [q for q in sorted(g.active) if q not in g.rt["requests"]["pending"]]
                if settled_q:
                    g.complete(rng.choice(settled_q))
            elif r < 0.75:
                day += 1
                new_day(world, day, ms=200, order=rng.sample(sorted(world.games), 3))
            world.run(rng.choice((10, 50, 200, 600)))
            check(world, f"seed {seed} step {step}", settled=False)
        settle(world, 12000)
        check(world, f"seed {seed} end")
        clean(world, f"seed {seed}")
        assert sum(len(g.node.paid) for g in world.games.values()) > 5
    print("PASS: random accepting, finishing and new days by three players under loss, duplication and jitter: one owner, one payment")


def test_guest_away_and_back():
    world = start_world(10, jitter=20)
    host, g1, g2 = (world.games[i].node for i in range(3))
    world.net.partition(0, 1)                              # g1 is cut off for longer than the expiry
    world.games[1].feature.checkpoints = False
    q1, q2 = takeable(world)[:2]
    g1.accept(q1)
    host.accept(q2)
    g2.accept(q1)                                          # g2 reaches the host first: g1's claim, sent later, loses
    world.run(13000)
    world.net.partition(0, 1, False)
    world.games[1].feature.checkpoints = True
    settle(world, 15000)
    assert owners(world, q1) == [2], owners(world, q1)
    assert g1.notes == ["Another player took this request first."]
    check(world, "away")
    # Away during the day change: its own rebuild is replaced by the host's board when it is back.
    world.net.partition(0, 2)
    new_day(world, 2, ms=13000)
    world.net.partition(0, 2, False)
    settle(world, 15000)
    check(world, "away over the day")
    clean(world, "away")
    print("PASS: a guest away beyond the expiry: its claim is answered once on return (refused if another player was first)")


def test_guest_drops_with_a_request():
    world = start_world(11, jitter=20)
    host, g1, g2 = (world.games[i].node for i in range(3))
    world.games[1].feature.checkpoints = False             # it crashes before its next checkpoint
    q = takeable(world)[0]
    g1.accept(q)
    fixed = next(x for x in ALWAYS if x != q)              # a fixed request: the host's game builds it again every day
    g1.accept(fixed)
    settle(world, 2000)
    assert q not in host_board(world) and fixed not in host_board(world)
    world.net.helpers[1].alive = False
    del world.games[1]
    settle(world, 12000)                                    # dropped
    new_day(world, 2)
    assert q not in host_board(world) and fixed not in host_board(world), "a request a dropped player took stays theirs"
    g1 = rejoin_guest(world, 1).node
    settle(world, 5000)
    assert q in g1.active and fixed in g1.active, "the host wrote the taken request into the player's record"
    assert g1.notes == []
    check(world, "rejoin")
    assert g1.complete(q)
    settle(world)
    check(world, "rejoin paid")
    clean(world, "drop")
    print("PASS: a guest that drops with a request keeps it: the host's copy of its record has it, the board never offers it again")


def test_host_restart():
    world = start_world(12, jitter=20)
    host, g1, g2 = (world.games[i].node for i in range(3))
    q1, q2, q3 = takeable(world)[:3]
    g1.accept(q1)
    settle(world)
    saved = save_host(world)                               # the host saves: board, ledger fact and records of this moment
    world.net.partition(0, 2)                              # g2's claim is still on its way when the host goes down
    g2.accept(q2)
    world.games[1].feature.checkpoints = False
    settle(world, 300)
    restart_host(world, saved)                             # the claim is answered "lost": g2 still has the quest and claims again
    world.net.partition(0, 2, False)
    world.games[1].feature.checkpoints = True
    settle(world, 15000)
    assert owners(world, q1) == [1] and owners(world, q2) == [2], (owners(world, q1), owners(world, q2))
    assert q1 not in host_board(world) and q2 not in host_board(world)
    check(world, "restart")
    # g1 claims q1 again (a replay after the restart): the saved ledger says it is g1's.
    g1node = world.games[1].node
    rb = g1node.rt["requests"]
    rb["pending"][q1] = ""
    settle(world)
    assert owners(world, q1) == [1] and g1node.notes == [] and dict(rb["pending"]) == {}
    check(world, "restart claims")
    clean(world, "restart")
    print("PASS: host restart: the saved ledger and records keep every taken request with its taker; replays answer 'yours'")


def test_stale_menu_never_breaks_the_list():
    world = start_world(13, jitter=20)
    host, g1, g2 = (world.games[i].node for i in range(3))
    q, other = takeable(world)[:2]
    for g in (g1, g2, host):
        g.open_menu()
    g2.accept(q)
    settle(world)
    # The board changed while the menus were open: their lists are left alone (the Accept button removes by index).
    assert q in g1.board_names() and q in host.board_names()
    g1.accept(q)                                           # stale: the request is already gone
    host.accept(q)
    settle(world, 5000)
    assert owners(world, q) == [2]
    assert g1.notes == host.notes == ["Another player took this request first."]
    g2.accept(other)
    for g in (g1, g2, host):
        g.close_menu()
    settle(world)
    check(world, "menus closed")
    clean(world, "menu")
    print("PASS: open board menus are never changed under the player; a stale accept is refused and given back")


def test_crown_chain_for_the_world():
    world = start_world(14, jitter=20)
    host, g1, g2 = (world.games[i].node for i in range(3))
    assert host_board(world)[0] == "crown_1"
    g1.accept("crown_1")
    settle(world)
    assert host.ari_struct["crown_cooldown"] == 7          # the world's chain waits as in one game
    g1.complete("crown_1")
    checkpoint(world, world.games[1])
    new_day(world, 2)
    assert "crown_1" not in host_board(world) and "crown_2" not in host_board(world)
    host.ari_struct["crown_cooldown"] = 0                  # seven days later
    new_day(world, 3)
    assert host_board(world)[0] == "crown_2", host_board(world)   # the host never did crown_1: the game alone would offer it again
    check(world, "crown")
    clean(world, "crown")
    print("PASS: the crown quest chain follows every player's progress, not only the host's")


def test_story_quest_on_the_board():
    world = start_world(15, jitter=20)
    host, g1, g2 = (world.games[i].node for i in range(3))
    assert STORY_Q in host_board(world)
    g1.accept(STORY_Q)                                     # not claimed: the story mirror shares it
    settle(world)
    assert dict(world.games[1].node.rt["requests"]["pending"]) == {} and STORY_Q in host_board(world)
    host.start(STORY_Q)                                    # the mirror brings it to the host
    settle(world)
    assert STORY_Q not in host_board(world) and STORY_Q not in g2.board_names()
    print("PASS: a story quest on the board is not claimed; it leaves the board when the world has it")


def test_hostile_claims():
    world = start_world(16, jitter=20)
    host = world.games[0].node
    board = host_board(world)
    for bad in (None, 5, "", "x" * 200, "nonexistent", STORY_Q, {"q": 1}, [1]):
        out = host.interp.call("mistrimulti_requests_take_request", 1, gml.GStruct(q=bad), gml.GStruct(id="x"))
        assert out["ok"] is (bad == ""), (bad, out)
        assert host_board(world) == board
    out = host.interp.call("mistrimulti_requests_take_request", 1, None, gml.GStruct(id="x"))
    assert out["ok"] is False and host_board(world) == board
    # A forged state from a guest is ignored; a malformed one from the host too.
    g = world.games[1].node
    for frm, data in ((2, {"s": "zz", "v": 99, "b": []}), (0, {"s": "zz", "v": 1.5, "b": []}), (0, {"s": "zz", "v": 99, "b": [1]}),
                      (0, {"s": "zz", "v": 99, "b": ["a"] * 65})):
        g.interp.call("mistrimulti_requests_state_event", frm, g.data(data), gml.GStruct(kind="rb_state"))
        assert list(g.rt["requests"]["board"]) == board, (frm, data)
    rb = g.rt["requests"]
    stale = {"s": rb["src"], "v": rb["v"] - 1, "b": []}     # an older state of the same host session never replaces a newer one
    g.interp.call("mistrimulti_requests_state_event", 0, g.data(stale), gml.GStruct(kind="rb_state"))
    assert list(rb["board"]) == board
    settle(world)
    check(world, "hostile")
    clean(world, "hostile")
    print("PASS: malformed or forged claims and states change nothing")


def test_claim_needs_the_bound_install():
    """The uid in a snapshot is only a claim (docs/SECURITY.md): a guest whose snapshot names another player must not take a request
    in that player's name, which would write the quest into that player's stored record and give it the request."""
    world = start_world(18, jitter=20)
    host = world.games[0].node
    g1 = world.games[1].node
    # What MistriMultiTrust.gml answers: a slot's verified install is bound to that slot's own uid only.
    host.rt["trust_bound"] = lambda slot, uid: uid == f"local:{int(slot):032x}"
    board = host_board(world)
    q = takeable(world)[0]
    before = stored(world, 1)
    host.rt["peers"][2]["uid"] = g1.rt["uid"]                       # guest 2's snapshot claims to be guest 1
    out = host.interp.call("mistrimulti_requests_take_request", 2, gml.GStruct(q=q), gml.GStruct(id="x"))
    assert out["ok"] is False, out
    assert host_board(world) == board, "the request left the board for an impostor"
    assert stored(world, 1) == before, "an impostor wrote a request into another player's record"
    assert q not in json.loads(host.facts.get("mm_board_taken") or "{}"), host.facts
    # The real guest 1 can still take it.
    host.rt["peers"][2]["uid"] = world.games[2].node.rt["uid"]
    g1.accept(q)
    settle(world)
    assert owners(world, q) == [1] and q not in host_board(world)
    check(world, "impostor")
    print("PASS: a guest that claims another player's uid cannot take a request in that player's name")


def test_claim_in_another_players_name():
    """A guest's frame names its identity (uid), but that is only a claim: the host binds each identity to the install the
    helper verified (docs/SECURITY.md, "Identity binding"). A guest that names another player's identity in its frames and
    takes a request must not take it in that player's name: the host wrote the request into the other player's stored quest
    log (they find a request they never accepted when they next load) and gave it to them in the world's ledger."""
    world = make_world(19, node=TrustedRbNode, jitter=20)
    host, g1, g2 = (world.games[i].node for i in range(3))
    host.rt["bridge"] = "/bridge"
    host.interp.call("mistrimulti_trust_initialize")
    for slot, fp in ((1, "a" * 32), (2, "b" * 32)):        # each guest's identity is bound to its own verified install
        DISK["/bridge/auth_%d.json" % slot] = json.dumps({"fp": fp, "gen": 1, "state": 1, "reject": 0})
        host.rt["trust"]["bound"][f"local:{slot:032x}"] = gml.GStruct(fp=fp, name="")
    world.run(4000)
    checkpoint(world, world.games[1])
    before = stored(world, 1)
    victim = g1.rt["uid"]
    world.games[1].feature.checkpoints = False             # g1 is away: its stored record is what it comes back to
    world.games[2].feature.checkpoints = False             # the host stores no records for a claimed identity
    g2.rt["uid"] = victim                                  # g2's frames now name g1's identity
    world.run(1500)
    q = takeable(world)[0]
    g2.accept(q)
    settle(world, 4000)
    assert stored(world, 1) == before, ("the request went into another player's record", stored(world, 1))
    ledger = json.loads(host.facts.get("mm_board_taken", "{}"))
    assert ledger.get(q) != victim, ("the ledger gives the request to a player who never took it", ledger)
    assert q in host_board(world) and q not in g2.active, (host_board(world), g2.active)
    # The same guest under its own identity takes it as usual.
    g2.rt["uid"] = f"local:{2:032x}"
    world.run(1500)
    g2.accept(q)
    settle(world, 4000)
    assert owners(world, q) == [2] and q not in host_board(world), (owners(world, q), host_board(world))
    print("PASS: a guest naming another player's identity takes nothing in that player's name; under its own it takes requests")


def test_alone():
    world = make_world(17, guests=0)
    world.run(2000)
    host = world.games[0].node
    q = takeable(world)[0]
    host.accept(q)
    world.run(1000)
    assert owners(world, q) == [0] and host.notes == [] and q not in host_board(world)
    new_day(world, 2)
    assert q not in host_board(world)
    check(world, "alone")
    clean(world, "alone")
    print("PASS: a host with nobody connected keeps the game's own board behaviour")


def test_heart_requests_are_personal():
    """Heart quests are each player's own: a player sees the heart requests of their own hearts, taking one takes it from
    nobody else, and nobody needs the host to have the hearts (docs/SYNC-STORY.md, "Heart-gated world content")."""
    world = make_world(18, jitter=20)
    host, g1, g2 = (world.games[i].node for i in range(3))
    host.hearts = {"juniper"}
    g1.hearts = {"balor", "juniper"}
    g2.hearts = set()
    new_day(world, 2)
    assert "tall_dark_and_mysterious" in g1.board_names(), g1.board_names()     # the host has no hearts with Balor
    assert "tall_dark_and_mysterious" not in host.board_names() and "tall_dark_and_mysterious" not in g2.board_names()
    assert "becoming_junipers_guinea_pig" in host.board_names() and "becoming_junipers_guinea_pig" in g1.board_names()
    assert "becoming_junipers_guinea_pig" not in g2.board_names()
    check(world, "hearts shown")
    g1.accept("becoming_junipers_guinea_pig")
    settle(world)
    assert "becoming_junipers_guinea_pig" in host.board_names(), "another player's heart quest is not taken from the host"
    host.accept("becoming_junipers_guinea_pig")
    g1.accept("tall_dark_and_mysterious")
    settle(world, 5000)
    assert owners(world, "becoming_junipers_guinea_pig") == [0, 1], owners(world, "becoming_junipers_guinea_pig")
    assert g1.notes == [] and host.notes == [], (g1.notes, host.notes)
    assert "mm_board_taken" not in host.facts or "becoming_junipers_guinea_pig" not in json.loads(host.facts["mm_board_taken"])
    g2.hearts = {"balor", "valen"}                       # g2 reaches two hearts later: its own heart requests appear
    new_day(world, 3)
    assert "tall_dark_and_mysterious" in g2.board_names() and "the_annual_check_up" in g2.board_names(), g2.board_names()
    assert "the_annual_check_up" not in host.board_names()
    g2.accept("tall_dark_and_mysterious")
    settle(world)
    assert sorted(owners(world, "tall_dark_and_mysterious")) == [1, 2] and g2.notes == []
    for q in HEARTS:                                      # each player hands in their own and is paid for their own
        for g in (host, g1, g2):
            if q in g.active:
                assert g.complete(q)
    settle(world)
    assert [g.paid.count("becoming_junipers_guinea_pig") for g in (host, g1, g2)] == [1, 1, 0]
    for g in world.games.values():
        assert g.node.call("mistrimulti_events_debug")["errors"] == 0 and g.warnings == [], (g.slot, g.warnings[:3])
    print("PASS: heart requests are personal: each player sees those of their own hearts, and one player taking one takes it from nobody")


def test_follow_up_request_after_another_players_request():
    """request_board.toml: request_for_uncommon_bait needs request_for_common_bait done (completed_quest), the rare bait the
    uncommon one, the uncommon and rare pheromones and the golden duck mayonnaise likewise, beet soup Tali's beet soup challenge.
    The game checks that against the local quest log only. When a guest did the first request, its follow-up must still reach
    the world's board (nobody can do the first one again: it is held), and the host's own quest log stays the host's."""
    world = start_world(19, jitter=20)
    host, g1, g2 = (world.games[i].node for i in range(3))
    host.pool_front = list(FOLLOW_UPS)                    # the day's shuffle puts the follow-up first
    new_day(world, 2)
    assert "fetch_next" not in host_board(world), host_board(world)     # nobody did fetch_a yet
    g1.start("fetch_a")                                   # g1 did the first request (its record says so)
    g1.complete("fetch_a")
    checkpoint(world, world.games[1])
    settle(world)
    new_day(world, 3)
    board = host_board(world)
    assert "fetch_next" in board and "fetch_a" not in board, board
    assert "fetch_a" not in host.completed and "fetch_a" not in host.active, "the host never did fetch_a"
    assert "fetch_next" in g1.board_names() and "fetch_next" in g2.board_names(), (g1.board_names(), g2.board_names())
    check(world, "follow-up shown")
    g2.accept("fetch_next")
    settle(world)
    assert owners(world, "fetch_next") == [2] and "fetch_next" not in host_board(world), owners(world, "fetch_next")
    assert g2.complete("fetch_next") and g2.paid.count("fetch_next") == 1 and host.paid == [] and g1.paid.count("fetch_next") == 0
    checkpoint(world, world.games[2])
    new_day(world, 4)
    assert "fetch_next" not in host_board(world) and "fetch_a" not in host.completed and "fetch_next" not in host.completed
    check(world, "follow-up done")
    host.create_request_board(4)                          # the pick alone, before any tick: its own end gives the quests back
    assert "fetch_a" not in host.completed and "fetch_next" not in host.completed, host.completed
    settle(world)
    check(world, "follow-up rebuilt")
    clean(world, "follow-up")
    print("PASS: a request that needs another one done appears for the world when any player did that one")


def test_solo_game_is_left_alone():
    """Solo play (the mod loaded, no multiplayer session yet: no event stream): the day's pick is the game's own and the
    request board hooks neither change it nor log anything."""
    world = make_world(20, guests=0)
    world.run(2000)
    host = world.games[0].node
    host.rt.update(enabled=False, ev=None)
    host.completed.add("fetch_a")
    host.pool_front = list(FOLLOW_UPS)
    host.create_request_board(2)
    assert host.board_names()[:4] == ["crown_1", "always_1", "always_2", STORY_Q] and "fetch_next" in host.board_names(), host.board_names()
    assert host.completed == {"fetch_a"}
    assert world.games[0].warnings == [], world.games[0].warnings[:3]
    print("PASS: solo play: the day's pick is the game's own and the board hooks log nothing")


TESTS = [test_one_board_for_everyone, test_accept_takes_it_off_every_board_and_pays_once, test_open_board_claims_once, test_two_accept_at_once,
         test_random_play_under_faults, test_guest_away_and_back, test_guest_drops_with_a_request, test_host_restart,
         test_stale_menu_never_breaks_the_list, test_crown_chain_for_the_world, test_story_quest_on_the_board, test_hostile_claims,
         test_claim_needs_the_bound_install, test_claim_in_another_players_name,
         test_alone, test_heart_requests_are_personal, test_follow_up_request_after_another_players_request,
         test_solo_game_is_left_alone]


def main():
    names = sys.argv[1:]
    for test in TESTS:
        if not names or test.__name__ in names:
            test()
    print("all request board tests passed")


if __name__ == "__main__":
    main()
