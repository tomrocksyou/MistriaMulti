"""What a scene changes in the world on one player's game reaches the others, once."""
import story_fake as sf
import test_farm_sync as farm
import test_furniture as furniture
import test_seals as seals
import test_story as story
import test_terrain as terrain
from gml_subset import GArray, GStruct


def acting(world, name, seen=()):
    on = [None]
    for game in world.games.values():
        game.node.interp.builtins["MIST"] = GStruct(
            is_running=lambda s=game.slot: s == on[0], previously_held_animal=None, active_cutscene=GStruct(id=name, handle_farm_chores=True),
            scene_history=GStruct(contains=lambda n: n in seen))
    return on


def test_what_a_scene_leaves_on_the_floor():        # the heart crystals: drop_items of the seal scenes, Mist.gml:720
    sf.SCENES["water_seal_breaks"] = dict(target=sf.T_DRAGON, removals=1)
    real = sf.Fake.scene_struct

    def scene_struct(self, name):
        c = real(self, name)
        if name == "water_seal_breaks":
            c["drop_items"] = GArray([GStruct(item_id=sf.item_id("lantern"), location=GStruct(), player_home=None, mist_id=1)])
        return c
    sf.Fake.scene_struct = scene_struct
    try:
        for who in (0, 1):
            world = story.make_world(44 + who, loss=0.05, jitter=30)
            story.wait_ready(world)
            nodes = story.nodes(world)
            world.net.partition(0, 2)
            story.play(world, who, "water_seal_breaks", 2)
            nodes[who].fake.items["lantern"] = 1
            story.settle(world, 5000)
            world.net.partition(0, 2, False)
            for _ in range(2):
                story.settle(world, 14000)
                assert [n.fake.items.get("lantern", 0) for n in nodes] == [1, 1, 1], [n.fake.items for n in nodes]
            story.assert_clean(world)
    finally:
        sf.Fake.scene_struct = real
        del sf.SCENES["water_seal_breaks"]
    print("PASS: what a scene drops for its player, every other player gets once")


def test_farm_work_done_by_a_scene():               # march_eight_hearts, wedding: water_all, Mist.gml:907
    for who in (1, 0):
        world = terrain.make_world(61)
        on = acting(world, "march_eight_hearts")
        world.run(4000)
        on[0] = who
        world.run(2000)
        node = world.games[who].node
        node.water_all(node.grid.struct)
        on[0] = None
        world.run(8000)
        for game in world.games.values():
            assert all(terrain.wet(game.node)), (who, game.slot, terrain.wet(game.node))
        terrain.check_clean(world)
    print("PASS: the farm a scene waters is watered for everybody")


def test_seal_finished_during_another_scene():
    world = seals.start(5)
    game, d = world.games[1], seals.SEALS[seals.WATER]
    node, mist, log = game.node, game.node.mist, []
    mist.update(running=True, last_cutscene=None)
    mist["is_running"] = lambda: mist["running"]
    seals.offer(game, seals.WATER, dict(d["recipe"]))
    world.run(5000)
    assert node.scenes == [] and mist["arbitrary_quest_to_progress"] is None, "the other scene's end would take the quest"
    mist["running"] = False
    world.run(2000)
    assert node.scenes == [d["cutscene"]] and mist["arbitrary_quest_to_progress"]["name"] == d["quest"], (node.scenes, log)
    print("PASS: a tablet finished during another scene waits for the end of that scene")


def test_way_opened_while_a_friend_stands_there():       # the vines on the Eastern Road, secret caves, sealed doors
    real = sf.Fake.scene_struct

    def scene_struct(self, name):
        c = real(self, name)
        c["refreshes_room_layers"] = name == "narrows_secret"
        return c
    sf.Fake.scene_struct = scene_struct
    try:
        for who in (0, 1):
            world = story.make_world(60 + who, loss=0.05, jitter=30)
            story.wait_ready(world)
            nodes = story.nodes(world)
            rooms, walls = [[] for _ in nodes], []
            for i, n in enumerate(nodes):
                b = n.interp.builtins
                wall = GStruct(solid=True, interaction_trigger=GStruct(alive=True), trigger=GStruct(alive=True, receiver=GStruct(alive=True)))
                wall["update_collisions"] = lambda on, w=wall: w.__setitem__("solid", on)
                walls.append(wall)
                b["WorldMod"] = GStruct(LEN=4, ThornyStairs=0, PriestessQuartersMainDoor=1, NarrowsSecret=2, BeachSecret=3)
                for m in b["WORLD_MODS"]:
                    m["location_id"] = 3 if i < 2 else 4
                b["CURRENT_LOCATION_ID"] = 3
                b["LocationId"] = GStruct(Dungeon=9)
                b["obj_ari"] = GStruct(alive=True)
                b["obj_eastern_road_thorny_steps"] = wall
                for name in ("obj_narrows_control", "obj_pq_door", "obj_narrows_secret_build_mod_obj", "obj_beach_secret_build_mod_obj"):
                    b[name] = None
                b["instance_exists"] = lambda o: o is not None and o["alive"] is not False if isinstance(o, dict) and "alive" in o else o is not None
                b["instance_destroy"] = lambda o: o.__setitem__("alive", False)
                b["world_mod_enabled"] = lambda m: int(m) == 0
                b["setup_room"] = lambda i=i: rooms[i].append(1)
            story.play(world, who, "narrows_secret", 2)
            story.settle(world, 9000)
            friend = 1 - who
            assert len(rooms[friend]) == 1 and rooms[who] == [] and rooms[2] == [], rooms   # once; the third stands in a room nothing changes in
            assert walls[friend]["solid"] is False and walls[friend]["interaction_trigger"] is None and walls[friend]["trigger"] is None, walls[friend]
            assert walls[2]["solid"] is True
            story.assert_clean(world)
    finally:
        sf.Fake.scene_struct = real
    print("PASS: a way opened by one player is open at once for a friend standing in that room")


def test_nothing_solid_into_the_hosts_scene():
    for name in ("a_scene", "crafting"):
        world = furniture.make_world(110)
        fakes = furniture.fakes(world)
        on = acting(world, name)
        furniture.stand(world, furniture.HOME)
        furniture.settle(world, 3000)
        on[0] = 0
        furniture.hold(fakes[2], furniture.ITEM_CHAIR, 1)
        for there in ((name == "crafting"), True):
            if fakes[2].items[furniture.ITEM_CHAIR]:
                furniture.use_item(world.games[2].node, furniture.ITEM_CHAIR, 10, 10, location=furniture.HOME)
            furniture.settle(world, 4000)
            assert [furniture.obj(f, 10, 10) == furniture.O_CHAIR for f in fakes] == [there] * 3, (name, there)
            assert fakes[2].items[furniture.ITEM_CHAIR] == (0 if there else 1)
            on[0] = None
        furniture.assert_clean(world)
    world = farm.setup_world(1, guests=1)
    host, alice = world.games[0].node, world.games[1].node
    on = acting(world, "a_scene")
    world.run(6000)
    on[0] = 0
    had = alice.engine.inventory.get("fence_item", 0)
    alice.engine.put(0, "fence", 14, 10, cardinal_index=0)
    world.run(4000)
    assert host.engine.at(0, 14, 10) is None and alice.engine.inventory.get("fence_item", 0) == had + 1, alice.engine.inventory
    on[0] = None
    world.run(6000)
    farm.assert_same(world, "after the host's scene")
    print("PASS: a guest cannot put anything solid into the room of the host's scene, and keeps the item")


if __name__ == "__main__":
    test_what_a_scene_leaves_on_the_floor()
    test_farm_work_done_by_a_scene()
    test_seal_finished_during_another_scene()
    test_way_opened_while_a_friend_stands_there()
    test_nothing_solid_into_the_hosts_scene()
