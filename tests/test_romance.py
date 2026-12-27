"""Romance is each player's own: several players may date, be engaged to and marry the same villager.

    python3 tests/test_romance.py [test_name ...]

Two halves, each running the real GML over the simulated network of tests/event_sim.py with only the game faked:

* the host's romance registry (MistriMultiProgress.gml with MistriMultiPlayerSync.gml, on the fake game of tests/test_progress.py):
  two players date and marry the same villager, nobody is downgraded or told to give a villager up, the host's own romance data
  and other players' records are never changed, rejoin, host restart (in any order), a first spouse who leaves while the second is
  away, a new character that does not inherit the host's private romance scenes, and an existing guest who inherited the
  host's romance steps (engagement tutorial, dating tutorial, family planning dream) getting them back once;
* the farm house (MistriMultiStory.gml, on the fake game of tests/test_story.py): two players married to the same villager, a
  player who marries a villager the game already houses for another player, and the filter of the host's romance scenes.

None of this runs the real game: docs/SYNC-PROGRESS.md and docs/SYNC-STORY.md list what must be checked there.
"""
import json
import sys

import gml_subset as gml
import story_fake as sf
import test_progress as tp
import test_story as ts

ALICE, BOB, CAROL, HOST = tp.ALICE, tp.BOB, tp.CAROL, tp.HOST
CARA = 2                      # villager index of "cara" in tests/test_progress.py


def status(node, name):
    return node.engine.facts.get(name + "_status")


def record_status(host, uid, index=CARA):
    return tp.core_file(host, uid)["data"]["relations"][index]["status"]


def start(seed, guests=2, **faults):
    world = tp.make_world(seed, guests=guests, **faults)
    ns = tp.nodes(world)
    world.run(4000)
    for n in ns[1:]:
        tp.wait_ready(world, n)
    world.run(6000)
    return world, ns


def no_guard(nodes, npc):
    for n in nodes:
        assert n.call("mistrimulti_romance_prompt_guard", n.data({"npc_id": npc, "speaker": None, "path": None})) is None, n.slot


# ---- the registry (MistriMultiProgress.gml) ---------------------------------------------------------------------------------

def test_two_players_date_and_marry_the_same_villager():
    world, (host, alice, bob) = start(70, loss=0.1, jitter=40)
    alice.engine.facts["cara_status"] = "dating"
    world.run(9000)
    bob.engine.facts["cara_status"] = "dating"            # bob dates cara too, a few seconds later
    world.run(12000)
    assert tp.claims(host) == {"cara": sorted([ALICE, BOB])}, tp.claims(host)
    assert tp.claims(alice) == tp.claims(host) and tp.claims(bob) == tp.claims(host)
    assert status(alice, "cara") == "dating" and status(bob, "cara") == "dating", "nobody is set back"
    assert record_status(host, ALICE) == "dating" and record_status(host, BOB) == "dating"
    no_guard((host, alice, bob), CARA)                     # no romance prompt is greyed out for anybody
    # Engagement and marriage, for both, in either order.
    bob.engine.facts["cara_status"] = "fiance"
    alice.engine.facts["cara_status"] = "fiance"
    world.run(12000)
    bob.engine.facts["cara_status"] = "spouse"
    world.run(9000)
    alice.engine.facts["cara_status"] = "spouse"
    world.run(12000)
    assert tp.spouses(host) == {"cara": sorted([ALICE, BOB])} and tp.spouses(alice) == tp.spouses(bob) == tp.spouses(host)
    assert status(alice, "cara") == "spouse" and status(bob, "cara") == "spouse"
    assert record_status(host, ALICE) == "spouse" and record_status(host, BOB) == "spouse"
    assert ("relationship", CARA) not in alice.engine.calls and ("relationship", CARA) not in bob.engine.calls, \
        "the mod never rewrote a player's relationship"
    tp.no_errors(world)
    print("PASS: two players date, get engaged to and marry the same villager (lossy network); nobody is downgraded or locked out")


def test_a_guest_marriage_never_touches_the_host_or_another_record():
    world, (host, alice, bob) = start(71, loss=0.05, jitter=30)
    host.engine.facts["cara_status"] = "spouse"           # the host is married to cara
    host.engine.npcs[CARA]["heart_points"] = 2000
    world.run(4000)
    bob.engine.facts["dan_status"] = "dating"
    world.run(9000)
    bob_before = tp.core_file(host, BOB)
    bob_progress = tp.stored(host, BOB)
    host_facts = dict(host.engine.facts)
    host_ari = (host.engine.ari["wedding_date"], host.engine.ari["proposal_date"], host.engine.npcs[CARA]["heart_points"])
    # alice dates, gets engaged to and marries the host's spouse.
    for step in ("dating", "fiance", "spouse"):
        alice.engine.facts["cara_status"] = step
        world.run(9000)
    assert tp.spouses(host) == {"cara": sorted([HOST, ALICE])}, tp.spouses(host)
    assert status(host, "cara") == "spouse", "the host is still married"
    assert {k: v for k, v in host.engine.facts.items() if k in host_facts} == host_facts, "no fact of the host changed"
    assert (host.engine.ari["wedding_date"], host.engine.ari["proposal_date"], host.engine.npcs[CARA]["heart_points"]) == host_ari
    assert ("relationship", CARA) not in host.engine.calls
    assert tp.core_file(host, BOB) == bob_before and tp.stored(host, BOB) == bob_progress, "bob's records are untouched"
    assert record_status(host, ALICE) == "spouse"
    # The host's own marriage changes nobody either.
    host.engine.facts["dan_status"] = "dating"
    world.run(6000)
    assert status(bob, "dan") == "dating" and record_status(host, BOB, 3) == "dating"
    tp.no_errors(world)
    print("PASS: a guest marrying the host's spouse changes nothing of the host's romance data nor any other player's record")


def test_claims_for_a_joiner_survive_a_full_queue():
    world, (host, alice, bob) = start(77)
    alice.engine.facts["cara_status"] = "dating"
    world.run(9000)
    assert tp.claims(bob) == {"cara": [ALICE]}, tp.claims(bob)
    # Bob joins (again) at a moment when the host's queue has no room: its claims must still arrive.
    bob.rt["romance_view"].clear()
    while host.call("mistrimulti_event_emit", "test_filler", {}):
        pass
    host.call("mistrimulti_romance_peer", 2, True, "x")
    world.run(9000)
    assert tp.claims(bob) == {"cara": [ALICE]}, tp.claims(bob)
    print("PASS: a joining game's romance claims are retried when the queue is full")


def test_old_revoke_is_ignored():
    world, (host, alice) = start(72, guests=1)
    alice.engine.facts["cara_status"] = "dating"
    world.run(9000)
    data = alice.data({"peer_epoch": alice.rt["epoch"], "npcs": ["cara"]})
    alice.call("mistrimulti_romance_event", 0, data, alice.data({"kind": "romance_revoke"}))
    assert status(alice, "cara") == "dating", "a revoke (from an older host, or forged) changes nothing"
    assert list(host.call("mistrimulti_romance_arbitrate", BOB, host.data({"relations": [{"status": "spouse"}] * 4}))) == []
    print("PASS: a romance_revoke is ignored and arbitrate never takes a villager away")


def test_rejoin_and_host_restart_keep_each_players_state():
    world, (host, alice, bob) = start(73, loss=0.05, jitter=30)
    alice.engine.facts["cara_status"] = "spouse"
    bob.engine.facts["cara_status"] = "spouse"
    bob.engine.facts["dan_status"] = "dating"
    alice.engine.npcs[CARA]["heart_points"] = 2500
    bob.engine.npcs[CARA]["heart_points"] = 900
    world.run(12000)
    live = tp.claims(host), tp.spouses(host)
    assert live[1] == {"cara": sorted([ALICE, BOB])}
    # Each player rejoins (another slot for bob): their own status and hearts come back.
    alice2, new = tp.rejoin(world, 1)
    assert not new and status(alice2, "cara") == "spouse" and alice2.engine.npcs[CARA]["heart_points"] == 2500
    bob2, new = tp.rejoin(world, 2)
    assert not new and status(bob2, "cara") == "spouse" and status(bob2, "dan") == "dating"
    assert bob2.engine.npcs[CARA]["heart_points"] == 900
    world.run(6000)
    assert (tp.claims(host), tp.spouses(host)) == live and tp.spouses(bob2) == live[1]
    # Host restart: the registry is rebuilt from the records, whatever order they are read in.
    host2 = tp.restart(world, 0)
    world.run(9000)
    assert (tp.claims(host2), tp.spouses(host2)) == live, (tp.claims(host2), live)
    host2.call("mistrimulti_progress_host_session")
    assert (tp.claims(host2), tp.spouses(host2)) == live
    uids = sorted(host2.rt["progress_members"].keys(), reverse=True)      # the records read the other way round
    host2.rt["romance"], host2.rt["romance_spouse"] = gml.GStruct(), gml.GStruct()
    for u in uids:
        host2.call("mistrimulti_romance_apply", u, host2.call("mistrimulti_player_load", u)["data"]["relations"])
    host2.call("mistrimulti_romance_scan_host")
    assert (tp.claims(host2), tp.spouses(host2)) == live
    # The first spouse divorces while the second is away: the villager stays bob's spouse (still housed at the farm).
    world.games.pop(2)
    alice2 = world.games[1].node
    alice2.engine.facts["cara_status"] = "best_friend"
    world.run(9000)
    assert tp.spouses(host2) == {"cara": [BOB]}, tp.spouses(host2)
    host3 = tp.restart(world, 0)
    world.run(9000)
    assert tp.spouses(host3) == {"cara": [BOB]}, "a marriage counts while its player is away"
    assert record_status(host3, BOB) == "spouse" and record_status(host3, ALICE) == "best_friend"
    tp.no_errors(world)
    print("PASS: rejoin and host restarts (records read in any order) keep each player's romance; a first spouse leaving "
          "while the second is away keeps the villager the second's spouse")


def test_new_character_without_the_hosts_romance_scenes():
    world = tp.make_world(74, guests=2)
    host, alice, bob = tp.nodes(world)
    for n in (alice, bob):                  # their world copy is the host's: the host's history includes a heart event
        n.engine.mist["scene_history"]["insert"]("host_heart")
    host.engine.mist["scene_history"]["insert"]("host_heart")
    # alice's game has the story sync's filter; bob's has a filter that fails (the whole history is then kept).
    alice.rt["story_new_character_scenes"] = lambda names: gml.GArray(n for n in names if n != "host_heart")

    def broken(names):
        raise gml.GmlError("no data")
    bob.rt["story_new_character_scenes"] = broken
    world.run(4000)
    assert tp.wait_ready(world, alice) is True and tp.wait_ready(world, bob) is True
    assert alice.state["seen"]["scenes"] == ["host_scene"], alice.state["seen"]
    assert "cutscene_seen_host_heart" not in alice.engine.facts
    assert bob.state["seen"]["scenes"] == ["host_heart", "host_scene"], bob.state["seen"]
    assert host.engine.mist["scene_history"]["contains"]("host_heart"), "the host's own history is the host's"
    print("PASS: a new character starts without the host's private romance scenes (and with the whole history if unsure)")


STEPS = ["engagement_tutorial", "elsie_dating_tutorial", "great_bird_0"]


def history(node):
    return sorted(node.engine.mist["scene_history"]["keys"]())


def player_file(uid, suffix):
    return "data/worlds/" + tp.WORLD + "/players/" + uid.replace(":", "_") + suffix


def rewrite(host, uid, progress=None, core=None):
    """Changes a player's stored records on the host's disk (as an older version of the mod left them)."""
    if progress is not None:
        record = tp.stored(host, uid)
        progress(record["data"]["sections"])
        host.fs.files[player_file(uid, ".progress.json")] = json.dumps(record)
    if core is not None:
        record = tp.core_file(host, uid)
        core(record["data"])
        host.fs.files[player_file(uid, ".json")] = json.dumps(record)


def test_existing_guest_gets_back_the_romance_steps_it_inherited():
    # cutscenes.toml: engagement_tutorial (the only source of the engagement ring recipe scroll), elsie_dating_tutorial (the Inn
    # Menu and Picnic Set) and great_bird_0 (the only source of the Mystical Feather) play once. A guest made before the
    # new-character filter knew them (f8d3a28) started with the host's viewing, saved in its seen record, which replaces the
    # game's history on every rejoin: fixing the filter for new characters does not help it, it could never propose nor have a
    # child. The host takes them out of such a record once, only where the record shows nothing the scene gives, after keeping
    # a copy of the record; never for a guest who watched them, never for the host's own character.
    world = tp.make_world(81, guests=3)
    host, alice, bob, carol = tp.nodes(world)
    for n in (host, alice, bob, carol):          # the host has watched them; a guest's world copy is the host's
        for s in STEPS:
            n.engine.mist["scene_history"]["insert"](s)
            n.engine.facts["cutscene_seen_" + s] = 1.0
    world.run(4000)
    for n in (alice, bob, carol):
        assert tp.wait_ready(world, n) is True
    alice.engine.facts["cara_status"] = "dating"     # alice dates cara at 10 hearts: the engagement tutorial is due
    alice.engine.npcs[CARA]["heart_points"] = 1000
    carol.engine.facts["cara_status"] = "fiance"
    world.run(9000)
    assert record_status(host, CAROL) == "fiance" and record_status(host, ALICE) == "dating"
    born = tp.stored(host, ALICE)["data"]["sections"]["seen"]
    assert "engagement_tutorial" in born["scenes"], born      # these games have no story sync: the whole history is kept
    # What f8d3a28 stored: the host's viewing in every new character's record (no filter for these scenes, no check yet).
    # bob watched all three himself (the ring recipe, an Inn Menu once acquired, the feather in his bag); carol got engaged and
    # asked for the stork, but never had the dating tutorial's items; alice has nothing they give.
    rewrite(host, ALICE, progress=lambda s: s["seen"].pop("steps_checked", None))
    rewrite(host, BOB, progress=lambda s: (s["seen"].pop("steps_checked", None), s["recipes"]["unlocks"].append("engagement_ring"),
                                           s["almanac"]["acquired"].append("inn_menu")),
            core=lambda d: d.__setitem__("inventory", [{"required_tags": [], "count": 1, "item": {"item_id": "mystical_feather"}}]))
    rewrite(host, CAROL, progress=lambda s: (s["seen"].pop("steps_checked", None), s["romance"].__setitem__("facts", {"pending_stork_visit": True})))
    before = {uid: tp.stored(host, uid) for uid in (ALICE, BOB, CAROL)}
    host_history, host_facts = history(host), dict(host.engine.facts)

    alice2, new = tp.rejoin(world, 1)
    assert not new
    assert history(alice2) == ["host_scene"], ("alice stays locked out: no ring recipe, no date items, no feather", history(alice2))
    assert not any(("cutscene_seen_" + s) in alice2.engine.facts for s in STEPS)
    bob2, _ = tp.rejoin(world, 2)
    carol2, _ = tp.rejoin(world, 3)
    assert history(bob2) == sorted(["host_scene"] + STEPS), "bob watched them himself"
    assert history(carol2) == sorted(["host_scene", "engagement_tutorial", "great_bird_0"]), history(carol2)
    world.run(6000)
    # The records: the steps are out of alice's (and the dating tutorial out of carol's), the other scenes are as they were, each
    # record is marked as checked, and the record as it was is kept next to it.
    for uid, dropped in ((ALICE, STEPS), (BOB, []), (CAROL, ["elsie_dating_tutorial"])):
        seen = tp.stored(host, uid)["data"]["sections"]["seen"]
        assert seen["scenes"] == [s for s in before[uid]["data"]["sections"]["seen"]["scenes"] if s not in dropped], (uid, seen)
        assert seen["steps_checked"] == 1, (uid, seen)
        copy = tp.plain(host, "players/" + uid.replace(":", "_") + ".progress.json.steps")
        assert copy is not None and copy["copies"] == [{"dropped": dropped, "record": before[uid]}], (uid, copy)
    # The host's own character is never touched: its history and facts, and records stored under its own identity.
    assert history(host) == host_history and {k: v for k, v in host.engine.facts.items() if k in host_facts} == host_facts
    record = json.loads(json.dumps(before[ALICE]).replace(ALICE, HOST))
    host.fs.files[player_file(HOST, ".progress.json")] = json.dumps(record)
    host.fs.files[player_file(HOST, ".json")] = json.dumps(tp.core_file(host, ALICE)).replace(ALICE, HOST)
    files = dict(host.fs.files)
    out = host.call("mistrimulti_progress_repair_steps", HOST, host.call("mistrimulti_progress_load", HOST))
    assert json.loads(gml.to_json(out)) == record and host.fs.files == files, "the host's own record was changed"
    del host.fs.files[player_file(HOST, ".progress.json")], host.fs.files[player_file(HOST, ".json")]
    # Once: alice watches the engagement tutorial later (her bag was full, the scroll went to the lost and found). Her record keeps
    # the check, so the scene stays seen across a rejoin, and no second copy is made.
    alice2.engine.mist["scene_history"]["insert"]("engagement_tutorial")
    world.run(9000)
    assert tp.stored(host, ALICE)["data"]["sections"]["seen"] == {"tutorials": [], "scenes": ["host_scene", "engagement_tutorial"],
                                                                   "steps_checked": 1}, tp.stored(host, ALICE)["data"]["sections"]["seen"]
    alice3, _ = tp.rejoin(world, 1)
    assert history(alice3) == ["engagement_tutorial", "host_scene"], history(alice3)
    assert len(tp.plain(host, "players/" + ALICE.replace(":", "_") + ".progress.json.steps")["copies"]) == 1
    # A record made from now on is born checked: a new character's viewing of these scenes is its own.
    assert born.get("steps_checked") == 1, born
    # The check is a small whole number.
    for bad in ("1", -1, 0, 1.5, [1]):
        assert host.call("mistrimulti_progress_section_valid", "seen", host.data({"tutorials": [], "scenes": [], "steps_checked": bad})) is False, bad
    tp.no_errors(world)
    print("PASS: a guest who inherited the host's engagement tutorial, dating tutorial or family planning dream gets them back "
          "once (a copy of the record kept); a guest who watched them and the host's own character are untouched")


# ---- the farm house (MistriMultiStory.gml) ----------------------------------------------------------------------------------

def married(world, owners, name):
    """The registry lists `owners` as married to `name`; each owner's own game has the status fact."""
    uids = gml.GArray(ts.uid(o) for o in owners)
    ts.nodes(world)[0].rt["romance_spouse"][name] = uids
    for n in ts.nodes(world)[1:]:
        n.rt["romance_spouse_view"][name] = gml.GArray(uids)
    for slot in world.games:
        world.games[slot].node.fake.facts[name + "_status"] = "spouse" if slot in owners else None


def run_hours(world, hours):
    for _ in range(hours):
        for f in ts.fakes(world):
            f.advance(1)
        ts.settle(world, 3000)


def test_two_players_married_to_the_same_villager_at_the_farm():
    ts.Npc.violations.clear()
    world = ts.make_world(75, loss=0.1, jitter=40)
    ts.wait_ready(world)
    host, g1, g2 = ts.nodes(world)
    married(world, [1, 2], "juniper")
    ts.new_day(world, (["s/home_day"] * sf.NPC_COUNT,) * 3)
    for n in (host, g1, g2):
        assert n.fake.sched[2] == sf.ROOMMATE and n.fake.sched[3] == sf.ROOMMATE, (n.slot, n.fake.sched)
        assert n.fake.spot(2) == "bed", (n.slot, n.fake.spot(2))
    assert list(g1.debug()["housed"]) == [] and list(g2.debug()["housed"]) == [], "each spouse's game houses her itself"
    assert list(host.debug()["housed"]) == ["2", "3"] and host.fake.facts.get("juniper_status") is None
    run_hours(world, 14)
    for n in (host, g1, g2):
        assert ts.at_farm(n, 2) and ts.at_farm(n, 3)
    s = ts.sample(world)
    assert s[1] == s[0] and s[2] == s[0]
    assert not ts.Npc.violations
    ts.assert_clean(world)
    print("PASS: two guests married to the same villager: she lives at the farm in every game, each guest's game treats her as "
          "its own spouse, the host's houses her once")


def test_marrying_a_villager_housed_for_another_player():
    ts.Npc.violations.clear()
    world = ts.make_world(76, loss=0.05, jitter=30)
    ts.wait_ready(world)
    host, g1, g2 = ts.nodes(world)
    married(world, [1], "juniper")
    ts.new_day(world, (["s/home_day"] * sf.NPC_COUNT,) * 3)
    assert list(g2.debug()["housed"]) == ["2", "3"]
    run_hours(world, 4)
    # g2 marries juniper too (her wedding ends in the middle of the day): she is g2's own roommate now and stays at home.
    married(world, [1, 2], "juniper")
    ts.settle(world, 7000)
    assert g2.fake.npcs[2].swap_schedule_request is None and g2.fake.npcs[3].swap_schedule_request is None, "no move out asked"
    run_hours(world, 6)
    assert list(g2.debug()["housed"]) == [], "the game's own spouse now"
    assert g2.fake.sched[2] == sf.ROOMMATE and g2.fake.sched[3] == sf.ROOMMATE, ("sent back to the village", g2.fake.sched)
    assert ts.at_farm(g2, 2) and ts.at_farm(g2, 3)
    # The next morning she is in g2's bed, and g1's.
    ts.new_day(world, (["s/home_day"] * sf.NPC_COUNT,) * 3)
    assert g1.fake.spot(2) == "bed" and g2.fake.spot(2) == "bed" and host.fake.spot(2) == "bed"
    # g1 divorces (the registry still lists g1 first for a moment): she is still g2's spouse, and g1's game now houses her for g2.
    world.games[1].node.fake.facts["juniper_status"] = "best_friend"
    ts.settle(world, 7000)
    ts.new_day(world, (["s/home_day"] * sf.NPC_COUNT,) * 3)
    ts.settle(world, 4000)
    for n in (host, g1, g2):
        assert n.fake.sched[2] == sf.ROOMMATE and ts.at_farm(n, 2), (n.slot, n.fake.sched)
    assert list(g1.debug()["housed"]) == ["2", "3"] and g1.fake.facts["juniper_status"] == "best_friend"
    married(world, [2], "juniper")                         # the registry catches up: nothing moves
    world.games[1].node.fake.facts["juniper_status"] = "best_friend"
    ts.settle(world, 7000)
    run_hours(world, 2)
    assert all(n.fake.sched[2] == sf.ROOMMATE for n in (host, g1, g2))
    assert not ts.Npc.violations
    ts.assert_clean(world)
    print("PASS: a player who marries a villager housed for another player keeps her at home; a divorce of one spouse keeps her "
          "at the farm for the other")


def test_romance_scene_filter():
    sf.SCENES.update({
        "juniper_four": dict(target=sf.T_GENERAL, hearts=1),                              # a heart event
        "juniper_choice": dict(target=sf.T_GENERAL, warning=2),                           # the romantic choice
        "juniper_errand": dict(target=sf.T_GENERAL, hearts=1, quest_to_start=["juniper_heart"]),   # starts a personal quest
        "juniper_gate": dict(target=sf.T_GENERAL, hearts=1),
    })
    world = ts.make_world(77, guests=1, loss=0.0)
    ts.wait_ready(world)
    host = ts.nodes(world)[0]
    names = ["juniper_four", "juniper_choice", "juniper_errand", "juniper_two", "heart_change", "wedding", "date_beach",
             "fire_seal", "narrows_secret", "not_a_scene"]
    kept = list(host.call("mistrimulti_story_new_character_scenes", gml.GArray(names)))
    assert kept == ["juniper_two", "heart_change", "wedding", "date_beach", "fire_seal", "narrows_secret", "not_a_scene"], kept
    # A romance scene a world gate reads stays (narrows_secret is read by a gate; make it a heart event too).
    sf.SCENES["narrows_secret"] = dict(target=sf.T_GENERAL, hearts=1)
    world2 = ts.make_world(78, guests=0, loss=0.0)
    h2 = ts.nodes(world2)[0]
    assert list(h2.call("mistrimulti_story_new_character_scenes", gml.GArray(["narrows_secret", "juniper_gate"]))) == ["narrows_secret"]
    assert h2.rt["story_new_character_scenes"] is not None, "the story sync lends its filter to the progress records"
    print("PASS: the host's private romance scenes are left out of a new character; world, story, gate and unknown scenes stay")


def test_romance_steps_of_the_host_are_not_inherited():
    # cutscenes.toml: engagement_tutorial (the only source of the engagement ring recipe scroll), elsie_dating_tutorial (the
    # Inn Menu and Picnic Set that unlock the first dates) and great_bird_0 (the only source of the Mystical Feather that starts
    # a child) are no heart events, carry no romantic choice and no heart level change, and play once (can_repeat is false). Each
    # asks about the player's own romance: is_dating in "or" groups, has_spouse. A new character that inherited the host's
    # viewing would never get them (Mist.check_cutscene_eligible refuses a seen scene): no ring, so no proposal; no feather,
    # so no child.
    added = {
        "engagement_tutorial": dict(target=0, items=[("engagement_ring_recipe_scroll", 1)],
                                    or_romance=[{sf.R_DATING: [0]}, {sf.R_DATING: [2]}]),
        "elsie_dating_tutorial": dict(target=sf.T_GENERAL, items=[("inn_menu", 1)], or_romance=[{sf.R_DATING: [0]}]),
        "great_bird_0": dict(target=0, items=[("mystical_feather", 1)], romance={sf.R_HAS_SPOUSE: True},
                             facts=[("family_planning_gate", False)]),
        "story_for_couples": dict(target=sf.T_MAIN, romance={sf.R_DATING_SOMEONE: True}),     # main story: the world's
    }
    sf.SCENES.update(added)
    try:
        world = ts.make_world(80, guests=0, loss=0.0)
        host = ts.nodes(world)[0]
        names = ["engagement_tutorial", "elsie_dating_tutorial", "great_bird_0", "story_for_couples", "narrows_secret", "date_beach"]
        kept = list(host.call("mistrimulti_story_new_character_scenes", gml.GArray(names)))
    finally:
        for name in added:
            del sf.SCENES[name]
    assert kept == ["story_for_couples", "narrows_secret", "date_beach"], kept
    print("PASS: the host's engagement tutorial, dating tutorial and family planning dream are left out of a new character")


def test_heart_event_read_by_a_world_gate_is_not_inherited():
    # Eiland's and Balor's eight-heart events (romantic choices) are read by world mods (the Dragonsworn Glade, Balor's room).
    # What they unlock is shared as a fact (MistriMultiHeartUnlocks.gml, mm_hs_<scene>), and the story's own classifier says a
    # heart event is never the world's. A new character that inherited the host's viewing could never see the event itself (a
    # seen scene is not played again) and so could never date that villager.
    sf.SCENES["eiland_eight_hearts"] = dict(target=sf.T_GENERAL, warning=2)
    original = sf.Fake.builtins

    def builtins(self):
        out = original(self)
        out["WORLD_MODS"][3]["requirements"][sf.R_SEEN].append("eiland_eight_hearts")     # the glade reads the heart event
        return out

    sf.Fake.builtins = builtins
    try:
        world = ts.make_world(79, guests=0, loss=0.0)
        host = ts.nodes(world)[0]
        kept = list(host.call("mistrimulti_story_new_character_scenes", gml.GArray(["eiland_eight_hearts", "dragon_day2"])))
        assert "eiland_eight_hearts" in host.debug()["gate_scenes"], host.debug()["gate_scenes"]
    finally:
        sf.Fake.builtins = original
        del sf.SCENES["eiland_eight_hearts"]
    assert kept == ["dragon_day2"], kept
    print("PASS: a heart event a world gate reads is the host's own; a new character does not start with it")


if __name__ == "__main__":
    tests = [value for name, value in globals().items() if name.startswith("test_")]
    only = sys.argv[1:]
    for test in tests:
        if not only or test.__name__ in only:
            test()
    if not only:
        print("ALL PASS")
