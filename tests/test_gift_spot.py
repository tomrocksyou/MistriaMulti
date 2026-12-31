"""A story gift that does not fit in a guest's bag must not wait in the guest's own copy of the house: that copy is gone when it leaves."""
import pathlib
import re

import story_fake as sf
import test_containers as tc
import test_story as story
from gml_subset import GStruct


def test_gift_spot():
    world = story.make_world(44)
    story.wait_ready(world)
    host, g1, g2 = story.nodes(world)
    spots = {}
    for node in (host, g1, g2):
        node.interp.builtins.update({
            "__mistrimulti_dr_room": lambda n=node: -1 if n is g2 else 3, "__mistrimulti_dr_shared": lambda loc: loc >= 0,
            "obj_ari": GStruct(x=50, y=60), "CURRENT_LOCATION_ID": 3, "Vec2": lambda x, y: (x, y),
            "LocationPosition": lambda loc, pos: GStruct(location_id=loc, pos=pos),
            "mist_give_items_after_scene": lambda items, at, s=node.slot: spots.setdefault(s, at)})
        c = node.fake.scene_struct("alt_scene")
        node.interp.call("__mistrimulti_story_scene_gifts", "alt_scene", c, True, True)
    assert (spots[1]["location_id"], spots[1]["pos"]) == (3, (50, 60)), "the guest's gift lies where it stands, shared and saved by the host"
    assert spots[0]["location_id"] == sf.HOME and spots[2]["location_id"] == sf.HOME, "the host's, and a guest's in the mines, at home as before"
    print("PASS: a story gift that does not fit in a guest's bag lies where the guest stands")


def test_gift_right_after_the_guests_own_scene():
    source = (pathlib.Path(__file__).resolve().parents[1] / "mod/mistrimulti/gml/MistriMultiStory.gml").read_text(encoding="utf-8")
    for own, quest in ((False, False), (True, False), (True, True)):       # what the guest's own scene drops stays its own
        world = tc.make_world(7, guests=1, chests={(10, 10): {0: ("apple", 5)}}, jitter=20)
        node = world.games[1].node
        scene = [False]
        node.interp.builtins["MIST"] = GStruct(is_running=lambda: scene[0])
        node.interp.builtins["mist_give_items_after_scene"] = lambda items, at, n=node: n.drop("bread", 1, 90, 90) and None
        node.interp.functions["__mistrimulti_story_gift_spot"] = lambda: None
        node.interp.builtins["grant_quest_rewards"] = lambda out, n=node: n.drop("bread", 1, 90, 90) and None
        node.interp.builtins["List"] = lambda: GStruct(push=lambda x: None)
        for name in ("give", "grant"):
            node.interp.load(re.search(r"function __mistrimulti_story_%s\(\w+\) \{.*?\n\}" % name, source, re.S)[0], "story_" + name)
        world.run(4000)
        scene[0] = True
        world.run(3000)
        if own:
            node.drop("bee", 1, 70, 70)
        world.run(200)
        scene[0] = False
        if quest:
            node.interp.call("__mistrimulti_story_grant", GStruct(count=lambda: 0))
        else:
            node.interp.call("__mistrimulti_story_give", None)
        world.run(3000)
        assert tc.table_units(world, "bread") == 1, "the host does not know the gift: it is gone when the guest leaves"
        assert tc.table_units(world, "bee") == 0, "the guest's own"
    print("PASS: a gift or quest reward on the floor right after the guest's own scene is shared, and what that scene dropped is not")


if __name__ == "__main__":
    test_gift_spot()
    test_gift_right_after_the_guests_own_scene()
