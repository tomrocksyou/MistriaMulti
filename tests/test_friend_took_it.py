"""Things the game still holds while another player takes them away: a quest on the open journal page, a toy animals play on.
Runs on its own checkout; BASE=<checkout> runs it on another one."""
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("BASE") or Path(__file__).resolve().parent.parent)
sys.path.insert(0, str(ROOT / "tests"))

import gml_subset as gml
import test_furniture as tf
import test_ranch as tr
import test_story as ts
from ranch_fake import FARM, G, ITEM_LAMP, O_LAMP

QUEST_LOG, JOURNAL, BOARD = 55, 0, 1
WANDER, PLAYING = 1, 6
X = Y = 6


# The quest page

def open_page(node, context=JOURNAL):
    fake, page = node.fake, G(context=context, list=[], shown=None, left_scroller=G(get_current_y=lambda: 0))

    def right(key):
        if key not in fake.active:
            if context == JOURNAL:
                raise gml.GmlError(f"the game stops with an error: {key} is not active any more")
            page["shown"] = (key, 0)
            return
        page["shown"] = (key, fake.active[key]["current_stage"])

    page.update(setup_left_page=lambda pos=None: page.update(list=list(fake.active)), setup_right_page=right,
                reset_right_page=lambda: page.update(shown=None))
    page["setup_left_page"]()
    builtins = node.interp.builtins
    builtins["Menu"] = G(builtins["Menu"], QuestLog=QUEST_LOG)
    builtins["QuestLogContext"] = G(Journal=JOURNAL, RequestBoard=BOARD)
    if "mistrimulti_story_menu_opened" in node.interp.functions:
        node.call("mistrimulti_story_menu_opened", gml.GStruct(menu=page, kind=QUEST_LOG))
    return page


def click(page, key):
    page["setup_right_page"](key)
    return page["shown"]


def test_quest_a_friend_finished():
    boot = (ROOT / "mod/mistrimulti/gml/MistriMultiBoot.gml").read_text(encoding="utf-8")
    for reader, finisher in ((1, 0), (0, 1), (1, 2)):
        world = ts.make_world(2, jitter=30)
        ts.wait_ready(world)
        nodes = ts.nodes(world)
        nodes[0].fake.quest_start("dragon")
        ts.settle(world)
        page = open_page(nodes[reader])
        assert click(page, "arrival") == ("arrival", 1), "an active quest opens as before"
        for _ in range(2):
            nodes[finisher].fake.hand_in("arrival")
            ts.settle(world)
        assert ts.stage_of(nodes[reader], "arrival") == "done" and "arrival" in page["list"], "the page must still show the old list"
        assert click(page, "arrival") is None and "arrival" not in page["list"], page["list"]
        assert click(page, "dragon") == ("dragon", 0), "the other quests still open"
        ts.assert_clean(world)
    board = open_page(nodes[0], BOARD)
    assert click(board, "not_taken") == ("not_taken", 0), "the request board shows quests nobody has started"
    assert 'mmapi_on("ui.menu_opened", mistrimulti_story_menu_opened)' in boot, "the quest page is watched"
    print("PASS: a quest a friend finished leaves the open journal on a click; other quests and the request board open as before")


# The toy

class Picture(G):
    """What the game draws for a piece; once it is destroyed every access is an error."""

    def __getitem__(self, key):
        if dict.get(self, "dead"):
            raise gml.GmlError(f"the game stops with an error: .{key} of a destroyed instance")
        return dict.__getitem__(self, key)

    def __getattr__(self, key):
        return self[key]


class Animal:
    def __init__(self, toy):
        self.toy, self.state, self.next = toy, PLAYING, None
        state = G(toy=toy)
        self.inst = G(y=0, object_id_to_ignore=None,
                      fsm=G(current_state_id=lambda: self.state, current_state=lambda: state, change_state=self.later, change_state_instant=self.now))

    def later(self, state):
        self.next = int(state)

    def now(self, state):
        if self.state == PLAYING:
            self.toy.animal_count -= 1
            if self.toy.animal_count <= 0:
                self.toy.renderer["image_index"]
        self.state, self.next = int(state), None

    def step(self):
        if self.next is not None:
            self.now(self.next)
        if self.state == PLAYING:
            self.toy.renderer["image_index"]


def with_toys(node):
    fake, builtins = node.fake, node.interp.builtins
    fake.node_protos()[O_LAMP].animal_toy = G(species=0)
    fake.players = {"obj_player_animal": [], "obj_pet": []}
    erase, number, find = fake.erase, builtins.get("instance_number"), builtins["instance_find"]

    def erase_and_destroy(grid, i):
        node = grid.node_parent[i]
        out = erase(grid, i)
        if node is not None and node.renderer is not None:
            dict.__setitem__(node.renderer, "dead", True)
        return out

    def everybody():
        return fake.players["obj_player_animal"] + fake.players["obj_pet"]

    fake.erase = erase_and_destroy
    builtins.update({
        "erase_object_node": erase_and_destroy, "stop_animal_toy_sfx": lambda toy: None,
        "obj_player_animal": "obj_player_animal", "obj_pet": "obj_pet",
        "AnimalState": G(Wander=WANDER, UsingToy=PLAYING), "PetState": G(Wander=WANDER, UsingToy=PLAYING),
        "animals_using_toy": lambda toy: sum(1 for a in everybody() if a.state == PLAYING and a.toy is toy),
        "instance_number": lambda o: len(fake.players[o]) if o in fake.players else number(o),
        "instance_find": lambda o, i: fake.players[o][int(i)].inst if o in fake.players else find(o, i)})


def toy_world(*plays_on):
    world = tr.make_world(5)
    for game in world.games.values():
        with_toys(game.node)
    tf.stand(world, FARM)
    tr.settle(world, 2000)
    tf.host_place(world, ITEM_LAMP, X, Y, location=FARM)
    tr.settle(world, 4000)
    for slot, fake in enumerate(tr.fakes(world)):
        grid = fake.grids[FARM]
        toy = grid.node_parent[grid.try_node_index_for_cell(X, Y)]
        toy.update(renderer=Picture(image_index=0, x=0, y=0), animal_count=0)
        if slot in plays_on:
            fake.players = {"obj_player_animal": [Animal(toy)], "obj_pet": [Animal(toy)]}
            toy.animal_count = 2
    return world


def everyone_steps(world):
    for fake in tr.fakes(world):
        for animal in fake.players["obj_player_animal"] + fake.players["obj_pet"]:
            animal.step()


def toy_on(world):
    return [tf.obj(fake, X, Y, FARM) for fake in tr.fakes(world)]


def test_toy_a_friend_picks_up():
    for picker, plays_on in ((0, (1,)), (2, (1,)), (0, (1, 2))):
        world = toy_world(*plays_on)
        everyone_steps(world)
        tf.swing(world.games[picker].node, X, Y)
        tr.settle(world, 4000)
        assert toy_on(world) == [None] * 3, toy_on(world)
        everyone_steps(world)
        fakes = tr.fakes(world)
        for slot in plays_on:
            assert all(a.state == WANDER for kind in fakes[slot].players.values() for a in kind), "the animals and the pet walk off"
        assert [f.items.get(ITEM_LAMP, 0) for f in fakes] == [int(i == picker) for i in range(3)], "the toy comes back once"
        tr.assert_clean(world)
    print("PASS: a toy a friend picks up while animals and the pet play on it here: they get off first")


def test_toy_in_use_at_the_host_stays():
    world = toy_world(0)
    tf.swing(world.games[2].node, X, Y)
    tr.settle(world, 4000)
    assert toy_on(world) == [O_LAMP] * 3 and tr.fakes(world)[2].items.get(ITEM_LAMP, 0) == 0
    everyone_steps(world)
    assert tr.fakes(world)[0].players["obj_pet"][0].state == PLAYING
    print("PASS: a toy animals use on the host's farm is not handed out")


if __name__ == "__main__":
    test_quest_a_friend_finished()
    test_toy_a_friend_picks_up()
    test_toy_in_use_at_the_host_stays()
