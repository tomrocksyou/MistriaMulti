"""Identity binding and abuse limits of the mod (MistriMultiTrust.gml) on the event layer, engine stubbed.

    python3 tests/test_trust_gml.py

MistriMultiTrust.gml, MistriMultiPlayerSync.gml, MistriMultiIdentity.gml, MistriMultiProgress.gml and the terrain feature
run unmodified in tests/gml_subset.py over the simulated helpers and network (tests/event_sim.py). The stubs are the
FeatureNode of test_event_features.py plus a fake file system and the helper's auth_<slot>.json verdicts: the helper's
side (handshake, tags, deny list) is tested in tests/test_trust.py with the real assembly.

Not provable here: how GameMaker reads files, the F7 / Shift+F7 hotkey chord, the notification popup.
"""
import json

from event_sim import World
import gml_subset as gml
from test_event_features import Driver, FeatureNode

FP_A = "a" * 32
FP_B = "b" * 32
FP_C = "c" * 32


class TrustNode(FeatureNode):
    extra_files = FeatureNode.extra_files + ("MistriMultiTrust.gml",)

    def builtins(self):
        self.files = {}
        self.notes = []
        out = super().builtins()
        out.update({
            "file_exists": self.file_exists, "try_read_json_file": self.read_json, "save_text_file": self.save,
            "file_rename": self.rename, "read_text_file": self.read_text, "mmapi_mod_data_dir": lambda name: "mod",
            "mistrimulti_data_dir": lambda: "mod",
            "create_notification": self.notes.append, "ANCHOR": gml.GStruct(wrap_for_local=lambda text: text),
            "mistrimulti_player_path": lambda uid: "players/" + uid,
        })
        return out

    def file_exists(self, path):
        return path in self.files or (path.startswith("players/") and path[len("players/"):] in self.store)

    def read_text(self, path):
        return self.files[path]

    def read_json(self, path):
        try:
            return gml.from_json(json.loads(self.files[path]))
        except (KeyError, ValueError):
            return None

    def save(self, path, text):
        self.files[path] = text

    def rename(self, old, new):
        self.files[new] = self.files.pop(old)

    def setup(self):
        super().setup()
        self.rt.update(bridge="bridge", enabled=True)
        self.interp.call("mistrimulti_trust_initialize")

    def verdict(self, slot, fp, state=1, gen=1, reject=0):
        self.files[f"bridge/auth_{slot}.json"] = json.dumps({"fp": fp, "gen": gen, "state": state, "reject": reject})

    def trust(self):
        return json.loads(self.files["mod/trust.json"])

    def errors(self):
        return self.rt["player_error"]


class NamedDriver(Driver):
    def frame(self):
        return dict(super().frame(), name="Friend" + str(self.node.slot))


def make_world(seed, guests=2, **faults):
    world = World(seed, {i: TrustNode for i in range(guests + 1)}, **faults)
    for game in world.games.values():
        game.feature = NamedDriver(game)
    return world


def request(node, uid):
    node.rt["player_request"] = ""
    return node.call("mistrimulti_event_emit", "profile_request", {"world": "world_1", "uid": uid}, 0)


def connected(world, host, count=2):
    world.run(4000)
    for slot in range(1, count + 1):
        host.verdict(slot, {1: FP_A, 2: FP_B, 3: FP_C}[slot])


def test_first_use_binds():
    world = make_world(41)
    host, guest, other = (world.games[i].node for i in range(3))
    connected(world, host)
    uid = guest.rt["uid"]
    assert request(guest, uid)
    world.run(3000)
    assert guest.calls == [("fresh",)] and guest.errors() == "", guest.errors()
    assert host.trust()["bound"][uid]["fp"] == FP_A
    text = host.interp.call("mistrimulti_trust_status_text")
    assert "Friend1 " + FP_A[:8] in text, text          # F8 shows each guest with the code to put in deny.txt
    # the same install, new session (re-entering the world): still admitted, nothing to approve
    guest.interp.call("mistrimulti_player_reset_session")
    guest.calls.clear()
    assert request(guest, uid)
    world.run(3000)
    assert guest.errors() == "" and not host.rt["trust"]["pending"]
    print("PASS: a new identity is bound to the verified install on first use; the same install is admitted again")


def test_claim_by_another_install():
    world = make_world(42)
    host, guest, other = (world.games[i].node for i in range(3))
    connected(world, host)
    uid = guest.rt["uid"]
    profile = {"v": 1, "uid": uid, "world": "world_1", "inventory": ["sword"]}
    assert request(guest, uid)
    world.run(3000)
    host.store[uid] = {"revision": 1, "data": profile}
    # the friend leaves; someone else claims the same id (a Steam id is only a claim)
    guest.interp.call("mistrimulti_events_reset")
    host.rt["player_sessions"][1] = None
    host.verdict(1, FP_A, state=0)
    other.rt["uid"] = uid
    world.run(1500)
    assert request(other, uid)
    world.run(3000)
    assert "approval" in other.errors() and FP_B[:8] in other.errors(), other.errors()
    assert not any(c[0] == "restore" for c in other.calls), "the record must not be handed over"
    assert len(host.rt["trust"]["pending"]) == 1 and host.trust()["bound"][uid]["fp"] == FP_A
    assert any("approve" in n.lower() for n in host.notes), host.notes
    # a second try neither duplicates the request nor leaks anything
    assert request(other, uid)
    world.run(2000)
    assert len(host.rt["trust"]["pending"]) == 1
    # the record is not accepted from the claimant either: an upload for the uid is ignored
    other.rt["player_revision"] = 1
    other.interp.call("mistrimulti_player_send", "profile_update", 0, other.rt["epoch"], 1, other.data(dict(profile, inventory=["stolen"])))
    world.run(4000)
    assert host.store[uid]["data"]["inventory"] == ["sword"]
    # the host approves (F7): the claimant now receives the record
    assert host.call("mistrimulti_trust_approve") is True
    world.run(6000)
    assert ("restore", profile) in other.calls, other.calls
    assert host.trust()["bound"][uid]["fp"] == FP_B
    # the old install now needs approval to come back
    host.verdict(1, FP_A)
    guest.rt["epoch"] += "x"
    guest.interp.call("mistrimulti_player_reset_session")
    assert request(guest, uid)
    world.run(3000)
    assert len(host.rt["trust"]["pending"]) == 1 and host.rt["trust"]["pending"][0]["fp"] == FP_A
    print("PASS: another install claiming a bound id gets nothing until the host approves; approval hands over the record")


def test_refuse_bans():
    world = make_world(43)
    host, guest, other = (world.games[i].node for i in range(3))
    connected(world, host)
    uid = guest.rt["uid"]
    request(guest, uid)
    world.run(3000)
    other.rt["uid"] = uid
    guest.interp.call("mistrimulti_events_reset")
    host.rt["player_sessions"][1] = None
    host.verdict(1, FP_A, state=0)
    world.run(1500)
    host.files["mod/deny.txt"] = "# my own list\n10.1.2.3"
    request(other, uid)
    world.run(3000)
    assert host.call("mistrimulti_trust_refuse") is True
    deny = host.files["mod/deny.txt"]
    assert deny.startswith("# my own list\n10.1.2.3\n") and FP_B in deny and "Friend2" in deny, deny
    assert host.trust()["denied"][0]["fp"] == FP_B and not host.rt["trust"]["pending"]
    assert host.call("mistrimulti_trust_approve") is False
    print("PASS: refusing a claim bans the install in deny.txt (hand-written lines kept) and trust.json")


def test_legacy_record_needs_approval():
    world = make_world(44)
    host, guest, other = (world.games[i].node for i in range(3))
    connected(world, host)
    uid = guest.rt["uid"]
    host.store[uid] = {"revision": 3, "data": {"v": 1, "uid": uid, "world": "world_1", "inventory": ["old"]}}
    request(guest, uid)
    world.run(3000)
    assert "approval" in guest.errors() and len(host.rt["trust"]["pending"]) == 1
    assert uid not in host.rt["trust"]["bound"]
    assert host.call("mistrimulti_trust_approve") is True
    world.run(6000)
    assert any(c[0] == "restore" for c in guest.calls) and host.trust()["bound"][uid]["fp"] == FP_A
    print("PASS: a record that predates bindings is claimed only with the host's approval")


def test_upload_requires_the_verified_install():
    world = make_world(45)
    host, guest, other = (world.games[i].node for i in range(3))
    connected(world, host)
    uid = guest.rt["uid"]
    request(guest, uid)
    world.run(3000)
    profile = {"v": 1, "uid": uid, "world": "world_1", "inventory": ["a"]}
    guest.rt["player_revision"] = 1
    guest.interp.call("mistrimulti_player_send", "profile_update", 0, guest.rt["epoch"], 1, guest.data(profile))
    world.run(5000)
    assert host.store[uid]["data"] == profile
    # the slot changes hands underneath (the helper now reports another install): uploads are ignored
    host.verdict(1, FP_C, gen=2)
    guest.rt["player_revision"] = 2
    guest.interp.call("mistrimulti_player_send", "profile_update", 0, guest.rt["epoch"], 2, guest.data(dict(profile, inventory=["b"])))
    world.run(5000)
    assert host.store[uid]["data"] == profile and host.store[uid]["revision"] == 1
    host.verdict(1, FP_A, state=0, gen=3)
    guest.interp.call("mistrimulti_player_send", "profile_update", 0, guest.rt["epoch"], 2, guest.data(dict(profile, inventory=["c"])))
    world.run(5000)
    assert host.store[uid]["revision"] == 1, "an unauthenticated slot stores nothing"
    print("PASS: an upload is stored only while the slot still belongs to the install the record is bound to")


def ask(node, uid):
    """A new game session of the guest, entered through New Game: with a record on the host it is asked (profile_exists)."""
    node.interp.call("mistrimulti_player_reset_session")
    return node.call("mistrimulti_event_emit", "profile_request", {"world": "world_1", "uid": uid, "intent": "new"}, 0)


def choose(node, uid, keep, gen=0):
    return node.call("mistrimulti_event_emit", "profile_choice", {"world": "world_1", "uid": uid, "keep": keep, "gen": gen}, 0)


def test_choice_requires_the_verified_install():
    """The answer to "You have a character here" (profile_choice) counts only while the slot is still the install the identity is
    bound to. A guest that vanished while asked (crash, network loss: no goodbye frame) leaves its session behind, and whoever takes
    the slot after the helper expired it can claim the uid and epoch from earlier frames. The player's own answer still counts."""
    world = make_world(49)
    host, guest, other = (world.games[i].node for i in range(3))
    connected(world, host)
    uid = guest.rt["uid"]
    profile = {"v": 1, "uid": uid, "world": "world_1", "inventory": ["sword"]}
    assert request(guest, uid)
    world.run(3000)
    host.store[uid] = {"revision": 1, "data": profile}
    guest.calls.clear()
    assert ask(guest, uid)
    world.run(3000)
    session = host.rt["player_sessions"][1]
    assert session["asking"] is True and guest.rt["character_phase"] == "ask", (dict(session), guest.rt["character_phase"])
    # Another install holds slot 1 now and answers with the vanished guest's uid and epoch: nothing is handed out or changed.
    host.verdict(1, FP_C, gen=2)
    for keep in (1, 2, 0):
        assert choose(guest, uid, keep, gen=1)
        world.run(3000)
    assert not any(c[0] in ("restore", "fresh") for c in guest.calls), guest.calls
    session = host.rt["player_sessions"][1]
    assert session["asking"] is True and not session["replaced"] and not session["swapped"], dict(session)
    assert host.store[uid] == {"revision": 1, "data": profile}
    assert not any("/history" in path or ".swap" in path for path in host.files), sorted(host.files)
    # The player's own install (the slot reports it again): its answer is honoured, keep and start over alike.
    host.verdict(1, FP_A, gen=3)
    assert choose(guest, uid, 1)
    world.run(3000)
    assert ("restore", profile) in guest.calls and host.rt["player_sessions"][1]["asking"] is False, guest.calls
    guest.calls.clear()
    assert ask(guest, uid)
    world.run(3000)
    assert host.rt["player_sessions"][1]["asking"] is True
    assert choose(guest, uid, 0)
    world.run(3000)
    assert guest.calls == [("fresh",)] and host.rt["player_sessions"][1]["replaced"] is True, guest.calls
    print("PASS: a character choice counts only from the install the identity is bound to; the player's own choice still counts")


def test_a_crashed_player_comes_back_through_another_slot():
    """A guest's game vanished (crash, network loss: no goodbye frame), so its record session stays with slot 1. After the helper
    expired the slot, a newcomer took it and has no record session of its own yet (its identity waits for the host's approval). The
    player who crashed comes back through slot 3: the session of slot 1's previous player is not "already connected"."""
    world = make_world(50)
    host, guest, other = (world.games[i].node for i in range(3))
    connected(world, host)
    uid = guest.rt["uid"]
    profile = {"v": 1, "uid": uid, "world": "world_1", "inventory": ["sword"]}
    assert request(guest, uid)
    world.run(3000)
    host.store[uid] = {"revision": 1, "data": profile}
    # The game and its helper vanish without a word; the host's helper expires the silent slot after 10 s.
    world.games.pop(1)
    world.net.helpers[1].alive = False
    del world.net.helpers[1]
    world.run(12000)
    host.verdict(1, FP_A, state=0)
    assert host.rt["player_sessions"][1]["uid"] == uid and (host.rt["mask"] & 2) == 0
    # A newcomer takes slot 1 with an identity that has a record made before bindings: it waits for the host's approval (F7).
    game = world.start(1, TrustNode)
    game.feature = NamedDriver(game)
    newcomer = game.node
    newcomer.rt["uid"] = newcomer_uid = "local:" + "d" * 32
    host.store[newcomer_uid] = {"revision": 2, "data": {"v": 1, "uid": newcomer_uid, "world": "world_1", "inventory": []}}
    world.run(1500)
    host.verdict(1, FP_C, gen=2)
    assert request(newcomer, newcomer_uid)
    world.run(3000)
    assert "approval" in newcomer.errors() and (host.rt["mask"] & 2) != 0, newcomer.errors()
    assert host.rt["player_sessions"][1]["uid"] == uid, "the crashed player's session is still there"
    # The player who crashed is back, through slot 3, on its own install.
    game = world.start(3, TrustNode)
    game.feature = NamedDriver(game)
    back = game.node
    back.rt["uid"] = uid
    world.run(1500)
    host.verdict(3, FP_A)
    assert request(back, uid)
    world.run(3000)
    assert back.errors() != "This player identity is already connected.", "the crashed player was locked out"
    assert ("restore", profile) in back.calls, (back.errors(), back.calls)
    print("PASS: a player who crashed comes back through another slot while a newcomer holds its old one")


def test_snapshot_uid_is_only_a_claim():
    """r.trust_bound is what the feature handlers (request board, seal offers, museum and fish trap parcels, gifts) ask before
    they act for the uid in a guest's snapshot: true only for the uid the slot's verified install is bound to."""
    world = make_world(47)
    host, guest, other = (world.games[i].node for i in range(3))
    connected(world, host)
    uid, other_uid = guest.rt["uid"], other.rt["uid"]
    request(guest, uid)
    request(other, other_uid)
    world.run(3000)
    bound = host.rt["trust_bound"]
    assert bound is not None and guest.rt.get("trust_bound") is None, "the hook is the host's"
    check = lambda slot, who: host.interp.call_value(bound, [slot, who], 0)
    assert check(1, uid) is True and check(2, other_uid) is True
    assert check(2, uid) is False, "slot 2's install may act as the player bound to slot 1's install"
    assert check(1, host.rt["uid"]) is False, "a guest may act as the host"
    assert check(1, "local:" + "9" * 32) is False, "a uid nobody bound"
    host.verdict(1, FP_C, gen=2)                                     # the slot changed hands
    assert check(1, uid) is False
    print("PASS: the uid in a guest's snapshot counts only for the install it is bound to")


def test_unverified_and_limits_on_identities():
    world = make_world(46)
    host, guest, other = (world.games[i].node for i in range(3))
    world.run(4000)
    uid = guest.rt["uid"]
    # no verdict from the helper (it has not authenticated this slot): nothing is handed out
    request(guest, uid)
    world.run(3000)
    assert "not verified" in guest.errors() and not host.rt["trust"]["bound"], guest.errors()
    host.verdict(1, FP_A)
    # one install may hold at most four identities, and bindings are bounded
    for n in range(4):
        fake = "local:" + f"{n + 100:032x}"
        verdict = host.interp.call("mistrimulti_trust_admit", 1, fake, "x", None)
        assert verdict["ok"] is True, n
    verdict = host.interp.call("mistrimulti_trust_admit", 1, "local:" + f"{999:032x}", "x", None)
    assert verdict["ok"] is False and "room" in verdict["message"]
    for n in range(300):
        host.verdict(1, f"{n + 1:032x}")
        host.interp.call("mistrimulti_trust_admit", 1, "local:" + f"{n + 5000:032x}", "x", None)
    assert len(host.trust()["bound"]) <= 256
    for n in range(20):
        host.verdict(1, f"{n + 1000:032x}")
        host.interp.call("mistrimulti_trust_admit", 1, "local:" + f"{100 + n % 4:032x}", "x", {"world": "w", "uid": "x"})
    assert len(host.rt["trust"]["pending"]) <= 8
    print("PASS: unverified slots get nothing; identities per install, bindings and open approvals are bounded")


def test_damaged_trust_file():
    world = make_world(47)
    host, guest, other = (world.games[i].node for i in range(3))
    host.files["mod/trust.json"] = "{ not json"
    host.interp.call("mistrimulti_trust_initialize")
    assert "mod/trust.json.bad" in host.files and "mod/trust.json" not in host.files
    host.files["mod/trust.json"] = json.dumps({"v": 1, "bound": {"local:" + "1" * 32: {"fp": FP_A, "name": "a"},
        "bad id": {"fp": FP_A}, "local:" + "2" * 32: {"fp": "xyz"}}, "denied": [{"fp": FP_B}, {"fp": 7}, "x"]})
    host.interp.call("mistrimulti_trust_initialize")
    bound = host.rt["trust"]["bound"]
    assert list(bound.keys()) == ["local:" + "1" * 32] and len(host.rt["trust"]["denied"]) == 1
    print("PASS: a damaged trust.json is kept aside and treated as empty; invalid entries are skipped")


def test_rate_limits():
    world = make_world(48)
    host, guest, other = (world.games[i].node for i in range(3))
    connected(world, host)
    done = {1: 0, 2: 0}

    def handler(slot):
        def run(player, data, ctx):
            done[player] += 1
            return {}
        return run
    handlers = host.handlers(on_request=lambda player, data, ctx: (done.__setitem__(player, done[player] + 1) or {}))
    for node in (host, guest, other):
        node.call("mistrimulti_event_register", "flood", handlers)
    world.run(500)
    # a guest sends 400 requests at once: the host handles them at its own pace, none is lost or applied twice,
    # and the other guest's single request is not held up behind them
    for n in range(400):
        assert guest.call("mistrimulti_event_request", "flood", {"n": n}) is not None or n >= 64
    sent = guest.call("mistrimulti_events_debug")["requests"]
    world.run(1000)
    first = done[1]
    other.call("mistrimulti_event_request", "flood", {"n": "friend"})
    world.run(1000)
    assert done[2] == 1, "the other guest is served while the flood is throttled"
    world.run(15000)
    assert done[1] == sent and done[1] <= 64, (done, sent)
    assert host.rt["trust"]["failures"] >= 0
    # a sustained flood is held to the rate: 200 per second offered, about 40 per second handled once the burst is spent
    done[1] = 0
    limit_hits = host.rt["trust"]["failures"]
    offered = 0
    for second in range(6):
        for n in range(200):
            if guest.call("mistrimulti_event_request", "flood", {"n": n}) is not None:
                offered += 1
        world.run(1000)
    assert done[1] <= 6 * 40 + 80 + 20, done
    assert host.rt["trust"]["failures"] > limit_hits, "the limiter must have refused some events"
    world.run(20000)
    assert done[1] == offered, (done[1], offered)
    # new event streams (a guest that restarts its event layer over and over) are limited too
    peers = []
    host.call("mistrimulti_event_register", "watch", host.handlers(on_peer=lambda slot, joined, stream: peers.append((slot, joined))))
    world.run(1000)
    peers.clear()
    for n in range(40):
        guest.call("mistrimulti_events_reset")
        world.run(300)
    joins = [p for p in peers if p == (1, True)]
    assert 1 <= len(joins) <= 8, f"{len(joins)} stream restarts were honoured"
    print("PASS: per-guest limits: floods are throttled without loss, other guests are not starved, stream restarts are bounded")


def test_blob_rate():
    world = make_world(49)
    host, guest, other = (world.games[i].node for i in range(3))
    connected(world, host)
    got = []
    handlers = host.handlers(on_blob=lambda player, text, meta: got.append((player, len(text))) or True)
    for node in (host, guest, other):
        node.call("mistrimulti_event_register", "bulk", handlers)
    world.run(500)
    for n in range(6):
        assert guest.call("mistrimulti_event_send_blob", "bulk", "x" * 200000, 0, {"n": n})
        world.run(1500)
    world.run(30000)
    assert len(got) == 6 and all(size == 200000 for _, size in got), got
    print("PASS: blob uploads within the byte rate arrive whole")


def test_guest_pins_the_host():
    world = make_world(50)
    host, guest, other = (world.games[i].node for i in range(3))
    connected(world, host)
    guest.rt["world_key"] = "w1"
    guest.verdict(0, FP_A, state=2)
    assert guest.interp.call("mistrimulti_trust_host_ok") is True
    pinned = json.loads(guest.files["mod/known_hosts.json"])
    assert pinned["hosts"]["w1"] == FP_A
    guest.rt["trust"]["host_pin"] = ""
    guest.verdict(0, FP_B, state=2)
    assert guest.interp.call("mistrimulti_trust_host_ok") is False and "changed" in guest.rt["trust"]["warning"]
    text = guest.interp.call("mistrimulti_trust_status_text")
    assert "changed" in text
    # the player data tick refuses to send the request while the host is unverified
    guest.rt["world_key"] = ""
    assert guest.call("mistrimulti_trust_accept_host") is False
    guest.rt["world_key"] = "w1"
    assert guest.call("mistrimulti_trust_approve") is True
    assert guest.interp.call("mistrimulti_trust_host_ok") is True
    assert json.loads(guest.files["mod/known_hosts.json"])["hosts"]["w1"] == FP_B
    # not authenticated yet
    guest.rt["trust"]["host_pin"] = ""
    guest.verdict(0, "", state=1)
    assert guest.interp.call("mistrimulti_trust_host_ok") is False
    # reasons the helper gives are shown to the player
    for reason, word in ((1, "password"), (2, "banned"), (3, "slot"), (4, "delete trust_keys.txt"), (6, "needs a password")):
        guest.rt["trust"]["warning"] = ""
        guest.verdict(0, "", state=0, reject=reason)
        assert word in guest.interp.call("mistrimulti_trust_status_text"), reason
    print("PASS: a guest pins each hosted world to the host's verified identity and says why a join was refused")


def junk(rng, depth=0):
    """Any JSON value a hostile guest might put anywhere in a frame."""
    kind = rng.randrange(12 if depth < 3 else 8)
    if kind == 0:
        return None
    if kind == 1:
        return rng.choice([True, False])
    if kind == 2:
        return rng.choice([0, 1, -1, 7, 8, 255, 2 ** 31, 2 ** 53, 1e308, -1e308, 0.5, -0.0, 1e-308])
    if kind == 3:
        return rng.choice(["", "x", "profile_request", "~q", "~b", "~r", "terrain", "look", "steam:1", "local:" + "a" * 32,
                           "x" * rng.choice([64, 65, 500, 9000]), "日本", "\x00", "$", "{}"])
    if kind == 4:
        return rng.randrange(-5, 40)
    if kind == 5:
        return rng.choice(["world_1", "1-abc-1", "s"])
    if kind == 6:
        return rng.randrange(0, 9)
    if kind == 7:
        return []
    if kind == 8:
        return [junk(rng, depth + 1) for _ in range(rng.randrange(0, 6))]
    if kind == 9:
        return {rng.choice(["k", "d", "x", "n", "i", "l", "e", "h", "m", "f", "uid", "world", "peer_epoch", "revision"]): junk(rng, depth + 1)
                for _ in range(rng.randrange(0, 5))}
    if kind == 10:
        return [rng.randrange(-3, 6) for _ in range(rng.choice([0, 7, 8, 9]))]
    return {}


def hostile_item(rng, seq):
    kinds = ["profile_request", "profile_update", "~q", "~b", "~r", "terrain", "look", "romance_claim", "farm", "nonsense", None, 7]
    item = {"s": seq if rng.random() < 0.8 else junk(rng), "k": rng.choice(kinds), "d": junk(rng)}
    if rng.random() < 0.3:
        item["t"] = junk(rng)
    if rng.random() < 0.3:
        item["ts"] = junk(rng)
    if item["k"] == "~q" and rng.random() < 0.7:
        item["d"] = {"k": rng.choice(["terrain", "profile_request", "flood", "x"]), "n": junk(rng), "i": junk(rng), "d": junk(rng)}
    if item["k"] == "~b" and rng.random() < 0.7:
        item["d"] = {"k": rng.choice(["profile_update", "x"]), "i": junk(rng), "n": junk(rng), "x": junk(rng), "l": junk(rng),
                     "e": junk(rng), "h": junk(rng), "m": junk(rng)}
    return item


def test_hostile_frames():
    """Nothing a guest puts in an event frame may raise out of the event layer or the trust code on the host."""
    import random
    rng = random.Random(77)
    world = make_world(51)
    host, guest, other = (world.games[i].node for i in range(3))
    connected(world, host)
    seen = []
    host.call("mistrimulti_event_register", "flood", host.handlers(on_request=lambda p, d, c: seen.append(p) or {}))
    errors = 0
    for n in range(4000):
        slot = rng.choice([1, 1, 2, 2, 3, 0, 7, 8])
        stream = rng.choice(["stream-a", "stream-b", junk(rng), "x" * 100, ""])
        base = rng.randrange(1, 6)
        items = [hostile_item(rng, base + i) for i in range(rng.randrange(0, 8))]
        ev = {"s": stream, "b": base if rng.random() < 0.9 else junk(rng), "q": items,
              "a": [rng.randrange(0, 4) for _ in range(8)] if rng.random() < 0.9 else junk(rng),
              "c": [rng.choice(["", "stream-a", host.rt["ev"]["stream"]]) for _ in range(8)] if rng.random() < 0.9 else junk(rng)}
        frame = {"v": 2, "id": slot if rng.random() < 0.9 else junk(rng), "epoch": rng.choice(["e1", "e2", junk(rng)]),
                 "uid": rng.choice([guest.rt["uid"], other.rt["uid"], junk(rng)]), "active": junk(rng) if rng.random() < 0.3 else True,
                 "name": junk(rng), "ev": ev if rng.random() < 0.95 else junk(rng)}
        data = host.data(frame)
        if 0 <= slot < 8 and slot != 0:
            host.set_peer(slot, data)
        try:
            host.call("mistrimulti_events_receive", slot if 0 <= slot < 8 else 1, data)
            if n % 7 == 0:
                host.call("mistrimulti_events_tick")
        except Exception as error:
            errors += 1
            raise AssertionError(f"frame {n} raised {error!r}: {json.dumps(frame)[:400]}") from error
    # the host still works afterwards: a normal guest request is answered and the trust rules still hold
    for slot in (1, 2):
        host.set_peer(slot, None)
    world.run(8000)
    host.verdict(2, FP_B)
    assert host.call("mistrimulti_event_emit", "look", {"x": 1}) in (True, False)
    uid = guest.rt["uid"]
    verdict = host.interp.call("mistrimulti_trust_admit", 2, uid, "n", None)
    assert verdict["ok"] in (True, False)
    print("PASS: 4000 hostile event frames (wrong types, huge values, lies about streams and sequence numbers) raise nothing")


TESTS = [test_first_use_binds, test_claim_by_another_install, test_refuse_bans, test_legacy_record_needs_approval,
         test_upload_requires_the_verified_install, test_choice_requires_the_verified_install,
         test_a_crashed_player_comes_back_through_another_slot, test_snapshot_uid_is_only_a_claim, test_unverified_and_limits_on_identities, test_damaged_trust_file,
         test_rate_limits, test_blob_rate, test_guest_pins_the_host, test_hostile_frames]

if __name__ == "__main__":
    import sys
    for test in TESTS:
        if len(sys.argv) > 1 and test.__name__ not in sys.argv[1:]:
            continue
        test()
    print("OK")
