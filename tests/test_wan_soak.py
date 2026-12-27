"""WAN soak: four players (host + three scripted guests) on a bad internet link for many simulated days.

    python3 tests/test_wan_soak.py                       # every family of the default run, about 2.5 minutes (5 on a busy PC)
    python3 tests/test_wan_soak.py --days 12 wallet      # one family, longer
    python3 tests/test_wan_soak.py --list

No game and no native helper: the real GML of each feature runs in tests/gml_subset.py over the simulated helpers of
tests/event_sim.py, with each feature's own engine fake and checkers (the test_<feature>.py modules). What this file adds
is the network and the length:

- WAN profile (`Wan`): 125 ms one-way delay with +-30 ms jitter (so datagrams reorder), 2 % loss per fragment, 0.5 %
  duplicates, 3 % of datagrams held back a further 100-400 ms, and blackouts: in turn a hiccup of 2-6.5 s (nobody may expire)
  and an outage of 10.5-14 s (the peers expire and must come back), on one guest's link or on the host's whole connection.
- Disconnect accounting: every time a helper expires a peer (10 s of silence) is recorded and matched against the blackouts.
  An expiry that no blackout of at least 8 s explains is a spurious disconnect and fails the run.
- Each "day": mixed activity under blackouts, then the last one ends (the link stays lossy and slow) and within 45 s every
  player must be back in every game, every queue drained and the feature's own invariants true (host == every guest,
  exactly-once items/gold/rewards); then the day changes. "Back" is what each game sees, so nobody is dropped for good.
- Soak metrics at every quiet point: the event layer's backlog/requests/blobs (must drain), queued datagrams, frame size,
  errors, and the size of every game's runtime state (must not keep growing).
- Every random choice comes from the seed. The printed fingerprint covers every frame every game published: the same seed must
  give the same fingerprint.
"""
import argparse
import hashlib
import random
import sys
import time

import event_sim
from event_sim import World
import gml_subset

PROFILE = dict(latency=95, jitter=60, loss=0.02, dup=0.005)      # 125 +- 30 ms
EXPIRY_OK_MS = 8000          # only a longer blackout may expire a peer: an idle link is silent for 1-2 s more on each side
HICCUP, OUTAGE = (2000, 6500), (10500, 14000)
SETTLE_MS = 45000            # after the last blackout everything must be right within this time


def parse_once(parse=gml_subset.parse, cache={}):
    """Four players load the same mod files: parse each file once per set of macros defined before it."""
    def cached(source, filename="<gml>", macros=None):
        macros = {} if macros is None else macros
        key = (filename, source, tuple(sorted(macros)))
        if key not in cache:
            program = parse(source, filename, macros)
            cache[key] = (program, dict(macros))
        program, after = cache[key]
        macros.update(after)
        return program
    return cached


gml_subset.parse = parse_once()


# ---- the network ----------------------------------------------------------------------------------------------------

class Wan:
    """WAN conditions and a blackout schedule on top of event_sim.Net. Call `tick` every simulated 10 ms."""

    def __init__(self, world, seed, reorder=0.03, gap=(5000, 15000), host_share=0.25, profile=None):
        self.world, self.net = world, world.net
        self.rng = random.Random(seed * 7919 + 1)
        profile = profile or {}
        for k, v in PROFILE.items():
            setattr(self.net, k, profile.get(k, v))
        self.net.links = profile.get("links", {})
        self.net.fragments = profile.get("fragments", False)
        self.hiccup, self.outage = profile.get("hiccup", HICCUP), profile.get("outage", OUTAGE)
        self.reorder_ms = profile.get("reorder_ms", (100, 400))
        reorder, gap = profile.get("reorder", reorder), profile.get("gap", gap)
        self.flap = profile.get("flap")             # (guest, down ms range, up ms range): a link that keeps dropping out
        self.flap_rng = random.Random(seed * 104729 + 3)
        self.flap_at = world.clock.ms + 3000
        self.set_asides = []        # (ms, observer slot, peer slot): the event layer set a participant aside as hung
        self.lagging = set()
        self.reorder, self.gap, self.host_share = reorder, gap, host_share
        self.count = 0
        self.cuts = []              # (guest slot, start, end) of every blackout
        self.active = []            # cuts in progress
        self.next_at = world.clock.ms + self.rng.randint(*gap)
        self.enabled = True
        self.expiries = []          # (ms, observer slot, peer slot)
        self.present = {}
        self.max_queue = 0
        send = self.net.send

        def wan_send(src, dst, packet, now):
            before = len(self.net.queue)
            send(src, dst, packet, now)
            for i in range(before, len(self.net.queue)):
                if self.rng.random() < self.reorder:
                    t, r, s, d, p = self.net.queue[i]
                    self.net.queue[i] = (t + self.rng.randint(*self.reorder_ms), r, s, d, p)
        self.net.send = wan_send

    def guests(self):
        return sorted(s for s in self.world.games if s != 0)

    def tick(self):
        now = self.world.clock.ms
        self.max_queue = max(self.max_queue, len(self.net.queue))
        if self.enabled and now >= self.next_at:
            length = self.rng.randint(*(self.outage if self.count % 2 else self.hiccup))
            self.count += 1
            targets = self.guests() if self.rng.random() < self.host_share else [self.rng.choice(self.guests())]
            for g in targets:
                cut = (g, now, now + length)
                self.cuts.append(cut)
                self.active.append(cut)
            self.next_at = now + length + self.rng.randint(*self.gap)
        if self.enabled and self.flap and now >= self.flap_at:
            guest, down, up = self.flap
            cut = (guest, now, now + self.flap_rng.randint(*down))
            self.cuts.append(cut)
            self.active.append(cut)
            self.flap_at = cut[2] + self.flap_rng.randint(*up)
        if self.active:
            self.active = [c for c in self.active if c[2] > now]
        blocked = set()
        for g, _s, _e in self.active:
            blocked |= {(g, 0), (0, g)}
        self.net.blocked = blocked
        self.watch(now)

    def heal(self):
        """No more blackouts: waits for the end of the one in progress."""
        self.enabled = False
        while self.active:
            run(self.world, self, 100)

    def resume(self):
        self.enabled = True
        self.next_at = self.world.clock.ms + self.rng.randint(*self.gap)
        self.flap_at = self.world.clock.ms + 1000

    def watch(self, now):
        """Peer expiry as each helper sees it: host <-> every guest."""
        for g in self.guests():
            for observer, peer in ((0, g), (g, 0)):
                helper = self.net.helpers.get(observer)
                here = helper is not None and peer in helper.seen
                key = (observer, peer)
                if self.present.get(key) and not here:
                    self.expiries.append((now, observer, peer))
                self.present[key] = here
        if now % 100 == 0:
            # No game hangs in this soak, so the event layer must never set a participant aside as hung (it would count
            # as gone), however bad the link (docs/EVENT-LAYER.md, Hung peers).
            for slot, game in self.world.games.items():
                ev = game.node.ev
                lag = ev["lag"] if hasattr(ev, "keys") else ev.lag
                for peer in range(8):
                    if lag[peer] and (slot, peer) not in self.lagging:
                        self.set_asides.append((now, slot, peer))
                    (self.lagging.add if lag[peer] else self.lagging.discard)((slot, peer))

    def blackouts(self, guest):
        """The blackouts of one guest's link, those less than 1.5 s apart taken as one (no heartbeat in between)."""
        spans = []
        for s, e in sorted((s, e) for g, s, e in self.cuts if g == guest):
            if spans and s - spans[-1][1] <= 1500:
                spans[-1] = (spans[-1][0], max(spans[-1][1], e))
            else:
                spans.append((s, e))
        return spans

    def explained(self, ms, observer, peer):
        guest = peer if observer == 0 else observer
        return any(e - s >= EXPIRY_OK_MS and s <= ms <= e + 1500 for s, e in self.blackouts(guest))

    def spurious(self):
        return [x for x in self.expiries if not self.explained(*x)]

    def cut_for(self, ms, observer, peer):
        guest = peer if observer == 0 else observer
        lengths = [e - s for g, s, e in self.cuts if g == guest and s <= ms <= e + 1500]
        return max(lengths) if lengths else None

    def summary(self):
        long_cuts = sum(1 for _g, s, e in self.cuts if e - s >= 10000)
        lengths = sorted({round(self.cut_for(*x) / 1000, 1) for x in self.expiries if self.cut_for(*x)})
        return (f"{len(self.cuts)} blackouts ({long_cuts} >= 10 s), {len(self.expiries)} peer expiries "
                f"(during blackouts of {lengths} s), "
                f"{len(self.spurious())} unexplained, {self.net.sent} datagrams, max {self.max_queue} in flight")


def run(world, wan, ms):
    world.run(ms, check=wan.tick)


# ---- soak metrics ----------------------------------------------------------------------------------------------------

def size_of(value, seen=None):
    """Element count of a runtime value (GML structs/arrays or Python containers); every object counted once."""
    seen = set() if seen is None else seen
    if id(value) in seen:
        return 0
    if isinstance(value, dict) or hasattr(value, "items") and callable(getattr(value, "items")):
        seen.add(id(value))
        try:
            return 1 + sum(size_of(v, seen) for _k, v in value.items())
        except TypeError:
            return 1
    if isinstance(value, (list, tuple, set)) or type(value).__name__ == "GArray":
        seen.add(id(value))
        return 1 + sum(size_of(v, seen) for v in value)
    if hasattr(value, "__dict__") and not callable(value):
        seen.add(id(value))
        return 1 + sum(size_of(v, seen) for v in vars(value).values())
    return 1


class Soak:
    def __init__(self, name, world, wan):
        self.name, self.world, self.wan = name, world, wan
        self.samples = []           # per quiet point: {slot: rt size}
        self.days = 0
        self.slowest = 0            # longest time to settle after the blackouts stopped

    def absent(self):
        """(observer, player) for every player some game does not see: in its helper, or in the mask the game reads."""
        every = set(self.world.games)
        out = []
        for slot, game in self.world.games.items():
            for other in sorted(every - {slot}):
                if other not in game.helper().seen or not game.node.mask & (1 << other):
                    out.append((slot, other))
        return out

    def problem(self, check):
        absent = self.absent()
        if absent:
            return f"players missing (observer, player): {absent}"
        for game in self.world.games.values():
            d = game.node.call("mistrimulti_events_debug")
            if d["backlog"] or d["requests"] or d["blobs"]:
                return f"slot {game.slot} still holds events {dict(d)}"
        if check is not None:
            try:
                check()
            except AssertionError as e:
                return f"{type(e).__name__}: {e}"
        return None

    def quiet(self, label, check=None, least=3000, rt_of=lambda game: getattr(game.node, "rt", None)):
        """Stop the blackouts; within SETTLE_MS everybody must be back, the event layer drained and `check` pass.
        Then it must still pass 2 s later: a late duplicate or a correction still on its way is a failure too."""
        self.wan.heal()
        begin = self.world.clock.ms
        run(self.world, self.wan, least)
        while True:
            problem = self.problem(check)
            if problem is None:
                break
            assert self.world.clock.ms - begin < SETTLE_MS, (
                f"{self.name} {label}: not settled after {SETTLE_MS // 1000} s: {problem}; cuts {self.wan.cuts[-4:]}")
            run(self.world, self.wan, 500)
        self.slowest = max(self.slowest, self.world.clock.ms - begin)
        run(self.world, self.wan, 2000)
        if check is not None:
            check()
        for game in self.world.games.values():
            d = game.node.call("mistrimulti_events_debug")
            assert d["errors"] == 0, (self.name, label, game.slot, dict(d), game.warnings[:4])
            assert game.max_frame <= 16384, (self.name, game.slot, game.max_frame)
        assert len(self.world.net.queue) < 200, (self.name, label, len(self.world.net.queue))
        spurious = self.wan.spurious()
        assert not spurious, f"{self.name} {label}: peers expired without a long blackout: {spurious[:5]} cuts {self.wan.cuts[-6:]}"
        assert not self.wan.set_asides, (f"{self.name} {label}: set aside as hung (observer, peer) although no game hangs: "
                                         f"{self.wan.set_asides[:5]} cuts {self.wan.cuts[-6:]}")
        sizes = {}
        for g in self.world.games.values():
            sizes[g.slot] = size_of(rt_of(g)) - self.bounded(g)
        self.samples.append(sizes)

    @staticmethod
    def bounded(game):
        """The host's per-requester memory of answered requests (exactly-once replays) is bounded by design: at most
        MISTRIMULTI_EV_REQ_STREAMS streams of MISTRIMULTI_EV_DONE_LIMIT answers. Checked here, left out of the growth check."""
        ev = game.node.ev if game.node.kind == "model" else game.node.rt["ev"]
        req = ev["req"] if isinstance(ev, dict) or hasattr(ev, "keys") else getattr(ev, "req", {})
        if req is None:
            return 0
        order = ev["req_order"] if hasattr(ev, "keys") else getattr(ev, "req_order", [])
        assert len(order) <= 16, ("request streams remembered", len(order))
        for rec in req.values():
            ids = rec["ids"] if hasattr(rec, "keys") else getattr(rec, "ids")
            assert len(ids) <= 64, ("answers remembered for one stream", len(ids))
        return size_of(req)

    def check_growth(self):
        """State must not keep growing day after day: the last sample may not exceed the second by much."""
        if len(self.samples) < 4:
            return
        base, last = self.samples[1], self.samples[-1]
        for slot in last:
            if slot in base:
                assert last[slot] <= base[slot] * 1.5 + 200, (
                    f"{self.name}: slot {slot} runtime state grew from {base[slot]} to {last[slot]} elements: "
                    f"{[s.get(slot) for s in self.samples]}")

    def report(self, started, extra=""):
        self.check_growth()
        assert any(e - s < EXPIRY_OK_MS for _g, s, e in self.wan.cuts) and self.wan.expiries, (
            f"{self.name}: too short to mean anything, it needs a hiccup and an expiry: {self.wan.summary()}")
        trace = hashlib.sha256("".join(g.trace.hexdigest() for _s, g in sorted(self.world.games.items())).encode())
        sim = self.world.clock.ms / 1000
        sizes = " ".join(f"{s}:{self.samples[1].get(s)}->{self.samples[-1].get(s)}" for s in sorted(self.samples[-1])) \
            if len(self.samples) > 1 else ""
        print(f"PASS: [{self.name}] {len(self.world.games)} players, {self.days} days, {sim:.0f} s simulated "
              f"({time.process_time() - started:.0f} s of CPU); {self.wan.summary()}; settled within "
              f"{self.slowest / 1000:.1f} s; state {sizes}{extra}; fingerprint {trace.hexdigest()[:12]}", flush=True)


# ---- family: the event layer itself (pings, requests, blobs) ------------------------------------------------------

# Worse than the default link, still a working one: more loss, duplicates and reordering for everybody, fragments lost one
# by one as on the wire, one guest (2) with a very lossy upload, another (3) whose link keeps dropping out for 0.3-3.5 s.
HARSH = dict(loss=0.06, dup=0.03, latency=120, jitter=150, reorder=0.15, reorder_ms=(100, 900), fragments=True,
             links={(2, 0): dict(loss=0.25)}, flap=(3, (300, 3500), (300, 3500)))


def family_events(days, seed, gml_nodes=False, profile=None):
    """The event layer alone. The Python model is fast enough for hours of simulated play; `events-gml` mixes in the GML."""
    import test_event_layer as T
    gml = event_sim.GmlNode if gml_nodes else event_sim.ModelNode
    impls = {0: gml, 1: event_sim.ModelNode, 2: gml, 3: event_sim.ModelNode}
    world = World(seed, impls)
    wan = Wan(world, seed, profile=profile)
    soak = Soak("events" + ("-harsh" if profile else ""), world, wan)
    ledger = T.Ledger()
    T.attach(world, ledger, {"all": {"requests": 0.25, "blob_size": 30000, "pings": 2, "defer": 0.1}})
    started = time.process_time()
    for day in range(days):
        for game in world.games.values():
            game.feature.plan["traffic"] = True
            game.feature.plan["blobs"] = 2 * (day + 1)        # about two blobs per player per day
        wan.resume()
        run(world, wan, 60000)
        wan.heal()
        run(world, wan, 10000)          # a guest back from an expiry hears the host's results again (the test feature
        for game in world.games.values():       # has no resync after a gap; real features ask again on on_gap)
            game.feature.plan["traffic"] = False
        soak.quiet(f"day {day}", rt_of=lambda g: g.node.ev)
        T.full_checks(world, ledger)
        soak.days += 1
    applied = sum(ledger.applied.values())
    soak.report(started, f"; {sum(len(v) for v in ledger.pings_sent.values())} events, {applied} requests applied once, "
                         f"{len(ledger.blobs_sent)} blobs")


# ---- family: wallet (shop), chests, shipping bins, day end ---------------------------------------------------------

def family_wallet(days, seed):
    import test_wallet as W
    import test_containers as C
    world = W.make_world(seed, guests=3)
    world.saved_gold = W.START
    D, E = (40, 10), (50, 10)
    for game in world.games.values():
        game.node.add_chest(D, {0: ("apple", 30), 1: ("bread", 12)})
        game.node.add_chest(E, {0: ("potion", 6)})
    wan = Wan(world, seed)
    soak = Soak("wallet+chests+bins", world, wan)
    rng = random.Random(seed)
    run(world, wan, 5000)
    W.earn(world.games[0], 5000)
    names = ("apple", "bread", "potion")

    def items(n):          # at rest: the host's chests and bins, and every player's inventory (guests' chests are replicas)
        return C.host_chest_total(world, n) + C.player_total(world, n)
    stock = {n: items(n) for n in names}
    sold_total = 0
    started = time.process_time()
    for day in range(days):
        wan.resume()
        for step in range(45):
            game = world.games[rng.randrange(len(world.games))]
            r = rng.random()
            if r < 0.25:
                W.earn(game, rng.randint(1, 80))
            elif r < 0.45:
                W.spend(game, rng.randint(1, 150))        # the shop: only what the player sees
            elif r < 0.7:
                xy = rng.choice((D, E))
                inv = game.node.inv(xy)
                filled = [i for i in range(C.SIZE) if inv.slots[i]["count"] > 0]
                if filled and sum(1 for s in game.node.player.slots if s["count"] == 0) > 1:
                    C.ui_take(game, xy, rng.choice(filled), rng.randint(1, 6))
            else:
                have = [n for n in names if game.node.player.total(n) > 0]
                if have:
                    name = rng.choice(have)
                    xy = rng.choice((D, E, W.A, W.B, W.C)) if rng.random() < 0.8 else W.A
                    inv = game.node.inv(xy)
                    cands = [i for i in range(C.SIZE) if inv.slots[i]["count"] == 0
                             or (inv.slots[i]["item"]["name"] == name and inv.slots[i]["count"] < 15)]
                    if cands:
                        C.ui_put(game, xy, rng.choice(cands), name, rng.randint(1, min(4, game.node.player.total(name))))
            run(world, wan, rng.choice((0, 50, 200, 600, 1500)))
        def same():
            C.converged(world, f"wallet day {day}")
            W.check_conserved(world, W.START, f"wallet day {day}")
            for n in names:
                assert items(n) == stock[n], (day, n, items(n), stock[n])
        soak.quiet(f"day {day} active", same)
        W.clean(world, f"wallet day {day}")
        # The day ends: everybody goes to bed in some order; the host's sale is the one that counts.
        host = world.games[0].node
        in_bins = {n: sum(host.inv(xy).total(n) for xy in (W.A, W.B, W.C)) for n in names}
        order = rng.sample(sorted(world.games), len(world.games))
        sold = 0
        for slot in order:
            got = W.end_of_day(world.games[slot])
            if slot == 0:
                sold = got
            run(world, wan, rng.randint(50, 800))
        run(world, wan, 5000)
        for g in world.games.values():
            W.wake(g)
        sold_total += sold
        for n in names:
            stock[n] -= in_bins[n]

        def emptied():
            for g in world.games.values():
                for xy in (W.A, W.B, W.C):
                    assert g.node.inv(xy).contents() == {}, ("bins not empty", g.slot, xy, g.node.inv(xy).contents())
            same()
        soak.quiet(f"day {day} end", emptied)
        # Restock the players a little so the economy keeps moving.
        for g in world.games.values():
            if g.node.player.total("apple") < 5 and any(s["count"] == 0 for s in g.node.player.slots):
                g.node.player.add(C.make_item("apple"), 5)
                stock["apple"] += 5
        soak.days += 1
    soak.report(started, f"; pool {W.pool(world)}, {sold_total} gold from {days} sales, items conserved every day")


# ---- family: the request board ------------------------------------------------------------------------------------

def family_requests(days, seed):
    import test_request_board as R
    world = R.make_world(seed, guests=3)
    wan = Wan(world, seed)
    soak = Soak("request board", world, wan)
    rng = random.Random(seed)
    run(world, wan, 5000)
    started = time.process_time()
    day = 1
    taken = {}
    for d in range(days):
        wan.resume()
        for step in range(50):
            g = world.games[rng.randrange(len(world.games))].node
            names = [q for q in g.board_names() if R.category(q) != R.STORY]
            r = rng.random()
            if names and r < 0.4:
                q = rng.choice(names)
                g.accept(q)
                taken[(g.slot, q)] = world.clock.ms
            elif r < 0.7 and g.active:
                # Turning a request in takes minutes of play: never within a few seconds of taking it, and only once the
                # claim is settled (the game's own quest log has no idea of the claim).
                done = [q for q in sorted(g.active) if q not in g.rt["requests"]["pending"]
                        and world.clock.ms - taken.get((g.slot, q), 0) >= 5000]
                if done:
                    g.complete(rng.choice(done))
            run(world, wan, rng.choice((10, 100, 400, 1200)))
            R.check(world, f"day {d} step {step}", settled=False)
        soak.quiet(f"day {d}", lambda: R.check(world, f"day {d} settled"))
        R.clean(world, f"day {d}")
        day += 1
        order = rng.sample(sorted(world.games), len(world.games))
        for slot in order:
            world.games[slot].node.create_request_board(day)
            run(world, wan, rng.randint(30, 2000))
        soak.quiet(f"day {d} new board", lambda: R.check(world, f"day {d} new board"))
        soak.days += 1
    paid = sum(len(g.node.paid) for g in world.games.values())
    soak.report(started, f"; {paid} requests paid, each once, one owner each")


# ---- family: renown (town rank) ---------------------------------------------------------------------------------

def family_renown(days, seed):
    import test_renown as N
    world = N.make_world(seed, guests=3)
    wan = Wan(world, seed)
    soak = Soak("renown", world, wan)
    rng = random.Random(seed)
    run(world, wan, 5000)
    started = time.process_time()
    expected = 0
    for d in range(days):
        wan.resume()
        for step in range(30):
            game = world.games[rng.randrange(len(world.games))]
            what = rng.random()
            if what < 0.3:
                N.donate(game, rng.randint(1, 3))
            elif what < 0.5:
                N.quest(game, rng.choice(["story_a", "story_b", "fetch_1", "fetch_2"]))
            run(world, wan, rng.choice((10, 200, 800, 2000)))
        # The day ends: the host's shipping sale, then everyone's rollover in some order, under the same network.
        N.sale(world.games[0], rng.randint(1, 60))
        for slot in rng.sample(sorted(world.games), len(world.games)):
            expected += N.roll(world.games[slot])
            run(world, wan, rng.randint(30, 3000))
        soak.quiet(f"day {d}")
        expected += N.rollover_everyone(world, ms=8000)
        soak.quiet(f"day {d} rolled", lambda: N.check_same(world, min(expected, N.MAX_RENOWN), f"day {d}"))
        N.clean(world, f"day {d}")
        soak.days += 1
    soak.report(started, f"; pool {N.pool(world)} = every gain once, level rewards once in every game")


# ---- family: museum ----------------------------------------------------------------------------------------------

def family_museum(days, seed):
    import test_museum as M
    rng = random.Random(seed)
    inventory = {s: {i: rng.randint(0, 2) for i in M.MUSEUM_ITEMS} for s in range(4)}
    world = M.make_world(seed, inventory=inventory, guests=3)
    wan = Wan(world, seed)
    soak = Soak("museum", world, wan)
    started = time.process_time()
    before = {s: dict(f.inv) for s, f in enumerate(M.fakes(world))}
    for d in range(days):
        wan.resume()
        for step in range(20):
            slot = rng.randrange(len(world.games))
            f = world.games[slot].node.fake
            have = [i for i in M.MUSEUM_ITEMS if f.inv.get(i, 0) > 0 and not f.progress[i]]
            if have and M.debug(world, slot)["pending"] == "":
                M.donate(world.games[slot], rng.sample(have, min(len(have), rng.randint(1, 2))))
            run(world, wan, rng.choice((50, 300, 1500, 4000)))
        soak.quiet(f"day {d}", lambda: M.assert_same_museum(world, f"day {d}"))
        M.assert_clean(world)
        soak.days += 1
    host = M.fakes(world)[0]
    given = {i: 0 for i in M.MUSEUM_ITEMS}
    for s, f in enumerate(M.fakes(world)):
        for i in M.MUSEUM_ITEMS:
            given[i] += before[s].get(i, 0) - f.inv.get(i, 0)
        assert sorted(f.renown) == sorted(set(f.renown)), (s, f.renown)
    for i in M.MUSEUM_ITEMS:
        assert given[i] == (1 if host.progress[i] else 0), f"museum item {i} taken from players {given[i]} times"
    renown = sorted(i for f in M.fakes(world) for i in f.renown)
    assert renown == M.donated(host), (renown, M.donated(host))
    complete = {i: n for i, n in M.total_rewards(world).items()}
    want = {}
    for w, (sets, rewards) in enumerate(M.WINGS):
        done = sum(1 for _k, items in sets if all(host.progress[i] for i in items))
        for item, count in rewards[:done]:
            want[item] = want.get(item, 0) + count
    assert complete == want, (complete, want)
    soak.report(started, f"; {len(M.donated(host))}/{len(M.MUSEUM_ITEMS)} donated, each taken once, rewards {complete}")


# ---- family: ranch (furniture, petting, feeding) ----------------------------------------------------------------

def family_ranch(days, seed):
    import test_ranch as T
    import test_furniture as F
    from ranch_fake import HOME, ITEM_LAMP, ITEM_CHAIR, O_LAMP, O_CHAIR, ITEM_APPLE
    world = T.make_world(seed, guests=3)
    wan = Wan(world, seed)
    soak = Soak("ranch+furniture", world, wan)
    rng = random.Random(seed)
    F.stand(world, HOME)
    run(world, wan, 3000)
    cells = [(x, y) for x in range(2, 27, 3) for y in range(2, 27, 3)]
    pieces = {ITEM_LAMP: O_LAMP, ITEM_CHAIR: O_CHAIR}
    for f in T.fakes(world):
        f.items[ITEM_LAMP] = 3
        f.items[ITEM_CHAIR] = 2
    total = {item: sum(f.items[item] for f in T.fakes(world)) for item in pieces}
    started = time.process_time()
    for d in range(days):
        wan.resume()
        for step in range(50):
            slot = rng.randrange(len(world.games))
            node = world.games[slot].node
            f = node.fake
            x, y = rng.choice(cells)
            r = rng.random()
            if r < 0.45:
                have = [i for i in pieces if f.items.get(i, 0) > 0]
                if have and F.obj(f, x, y) is None:
                    item = rng.choice(have)
                    f.held = item
                    if slot == 0:
                        if T.use_item(node, item, x, y, location=HOME) is None:
                            if f.grids[HOME].write_node(x, y, f.protos[item].object, 0) is not None:
                                f.items[item] -= 1
                    else:
                        T.use_item(node, item, x, y, location=HOME)
            else:
                F.swing(node, x, y)
            run(world, wan, rng.choice((20, 150, 600, 1500)))
        def same():
            fakes = T.fakes(world)
            for item, o in pieces.items():
                n = F.count(fakes, item, o, cells)
                assert n == total[item], f"day {d}: {n} copies of furniture {item} in the world, started with {total[item]}"
            for x, y in cells:
                assert len({F.obj(g, x, y) for g in fakes}) == 1, (d, (x, y), [F.obj(g, x, y) for g in fakes])
            T.assert_same_animals(world, f"day {d}")
        soak.quiet(f"day {d}", same)
        T.assert_clean(world)
        soak.days += 1
    soak.report(started, f"; furniture conserved {total}, every cell the same in every game")


# ---- family: farm (tools, harvests, daily growth) ---------------------------------------------------------------

def family_farm(days, seed):
    import test_farm_sync as FS
    world = FS.setup_world(seed, guests=3)
    # A pass of the scanner over the real farm takes about a second (docs/SYNC-FARM.md); over the 400 cells of the stand-in
    # one tick. The farm's tick on every 16th bridge tick (0.8 s) keeps the game's pace at a fraction of the CPU.
    for game in world.games.values():
        def tick(now, feature=game.feature, whole=game.feature.tick, count=[0]):
            count[0] += 1
            if count[0] % 16 == 0:
                whole(now)
        game.feature.tick = tick
    wan = Wan(world, seed)
    soak = Soak("farm", world, wan)
    rng = random.Random(seed)
    run(world, wan, 6000)
    started = time.process_time()
    tools = {FS.CAT["Tree"]: "axe_gold", FS.CAT["Stump"]: "axe_gold", FS.CAT["Rock"]: "pickaxe_gold",
             FS.CAT["DigSite"]: "shovel", FS.CAT["Grass"]: "pickaxe"}
    for d in range(days):
        wan.resume()
        for step in range(35):
            game = world.games[rng.randrange(len(world.games))]
            e = game.node.engine
            nodes = [n for n in e.grids[0].nodes() if n["prototype"].category_id in tools or n["prototype"].category_id == FS.CAT["Crop"]]
            if nodes:
                n = rng.choice(nodes)
                x, y = n["top_left_x"], n["top_left_y"]
                FS.place(game, x, y + 1)
                if n["prototype"].category_id == FS.CAT["Crop"] or (n["prototype"].category_id == FS.CAT["Tree"] and rng.random() < 0.3):
                    e.interact(n)
                else:
                    game.node.rt["ticks"] += 240            # a new swing, not the previous one still in progress (a whole
                                                            # number of seconds: the mask is read when ticks % 60 == 3)
                    FS.swing(game, tools[n["prototype"].category_id], [(x, y)])
            if game.slot == 0 and rng.random() < 0.2:
                x, y = rng.randrange(1, 9) * 2, rng.choice((8, 10, 12))
                there = [e.grids[0].struct["node_parent"][e.grids[0].index(x + i, y + j)] for i in (0, 1) for j in (0, 1)]
                if all(n is None or n["prototype"].category_id == FS.CAT["Grass"] for n in there):
                    e.put(0, "turnip", x, y, stage=rng.randint(0, 4), day_count=1)
            run(world, wan, rng.choice((20, 300, 1000, 1600)))
        soak.quiet(f"day {d}", lambda: FS.assert_same(world, f"day {d}"))
        FS.assert_clean(world)
        for game in world.games.values():
            game.node.engine.new_day()
            game.node.call("mistrimulti_farm_new_day", FS.S(total_days=d + 2))
            run(world, wan, rng.randint(30, 1500))
        soak.quiet(f"day {d} growth", lambda: FS.assert_same(world, f"day {d} growth"))
        FS.assert_clean(world)
        soak.days += 1
    soak.report(started, f"; {len(FS.view(world.games[0]))} synced nodes, every guest equal to the host every day")


# ---- family: clock and sleep vote -------------------------------------------------------------------------------

def family_clock(days, seed):
    import test_event_features as EF
    world = EF.clock_world(seed, guests=3)
    nodes = EF.nodes(world)
    EF.attach_warnings(world)
    for n in nodes:
        n.configure(time=EF.DAWN, minutes=1)
    wan = Wan(world, seed)
    soak = Soak("clock+sleep", world, wan)
    rng = random.Random(seed)
    started = time.process_time()
    run(world, wan, 3000)
    for d in range(days):
        want = d + 2
        wan.resume()
        sleepers = [n for n in nodes if rng.random() < 0.75]      # the others pass out at 2 am
        deadline = world.clock.ms + 400000
        while not all(n.new_days[-1:] == [want] and n.eod is None for n in nodes):
            assert world.clock.ms < deadline, (f"clock day {d}: stuck", [(n.slot, n.new_days, n.clock["time"], n.state())
                                                                      for n in nodes], wan.cuts[-4:])
            for n in sleepers:
                if n.eod is None and n.new_days[-1:] != [want] and n.state() == "awake" \
                        and n.clock["time"] > EF.HOUR * rng.choice((20, 22, 24)):
                    n.go_to_bed()
            run(world, wan, 500)
        soak.quiet(f"day {d}")
        EF.check_days(world, list(range(2, want + 1)), f"clock day {d}")
        assert EF.spread(world) < 300, (d, EF.spread(world))       # 0.2 s of a one-minute day
        soak.days += 1
    soak.report(started, f"; {days} days ended once in every game, the host saved {nodes[0].saves} times")


FAMILIES = {"events": family_events, "events-gml": lambda days, seed: family_events(days, seed, True),
            "events-harsh": lambda days, seed: family_events(days, seed, profile=HARSH), "wallet": family_wallet,
            "requests": family_requests, "renown": family_renown, "museum": family_museum, "ranch": family_ranch,
            "farm": family_farm, "clock": family_clock}
# The default run. "events-gml" is left out: tests/test_event_layer.py already holds the GML to the model frame by frame.
DEFAULT_DAYS = {"events": 5, "events-harsh": 4, "wallet": 4, "requests": 5, "renown": 4, "museum": 3, "ranch": 5, "farm": 3, "clock": 3}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("families", nargs="*")
    parser.add_argument("--days", type=int)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--list", action="store_true")
    args = parser.parse_args()
    if args.list:
        print(" ".join(FAMILIES))
        return 0
    for name in args.families or list(DEFAULT_DAYS):
        FAMILIES[name](args.days or DEFAULT_DAYS.get(name, 2), args.seed)
    print(f"all WAN soak runs passed ({time.process_time():.0f} s of CPU)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
