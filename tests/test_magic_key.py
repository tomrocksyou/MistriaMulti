"""The one Magic Key may leave with the friend who harvested it: whoever comes to the priestess's door can still open it."""
import story_fake as sf
import test_story as T

KEY, STAGE = 4, 5
QUEST = "find_the_magic_key"
sf.QUEST_DEFS[QUEST] = dict(cat=sf.STORY, tasks=6, manual=set(range(6)))
sf.ENUMS["ItemId"].update(MagicKey=KEY)


class KeyNode(T.StoryNode):
    """The door is obj_pq_door.gml: it opens for a player with a key in the bag, and takes that key."""
    keys, at_door, full = 0, False, False

    def builtins(self):
        out = super().builtins()
        inventory = out["ARI"].get("inventory") or sf.G()
        out["ARI"]["inventory"] = inventory
        inventory["item_id_quantity"] = lambda i: self.keys
        inventory["can_add"] = lambda i, n=1: not self.full
        inventory["remove"] = lambda i, n=1: self.change(-n)
        out["ARI"]["give_item"] = lambda item, n=1, *flags: self.change(n)
        out.update(obj_pq_door="obj_pq_door", instance_exists=lambda o: o == "obj_pq_door" and self.at_door,
                   LiveItem=lambda i: sf.G(item_id=i), mistrimulti_player_items_unsettled=lambda: False)
        return out

    def setup(self):
        super().setup()
        self.rt.update(player_ready=True, character_pending=False)

    def change(self, n):
        self.keys += int(n)

    def open_door(self):
        if not self.keys:
            return False
        self.keys -= 1
        self.fake.hand_in(QUEST)
        return True


def make(seed, saves=None):
    old, T.StoryNode = T.StoryNode, KeyNode
    try:
        world = T.make_world(seed, saves=saves)
    finally:
        T.StoryNode = old
    T.wait_ready(world)
    return world


def grown(seed):
    saves = {i: dict(sf.default_save(), quests={"arrival": 1, QUEST: 4}) for i in range(3)}
    world = make(seed, saves)
    alice = world.games[1].node
    alice.fake.hand_in(QUEST)          # the harvest: ObjectNode counts the step, the key goes in the bag
    alice.keys = 1
    T.settle(world)
    for node in T.nodes(world):
        assert T.stage_of(node, QUEST) == STAGE
    return world


def test_friend_left_with_the_key():
    world = grown(1)
    host, alice, bob = T.nodes(world)
    world.net.partition(0, 1)          # Alice goes home with it
    T.settle(world)
    assert host.keys == bob.keys == 0, "nobody gets one away from the door"
    bob.at_door = bob.full = True
    T.settle(world)
    assert bob.keys == 0
    bob.full = False
    T.settle(world, 8000)
    assert bob.keys == 1 and host.keys == 0, (host.keys, bob.keys)
    assert bob.open_door()
    T.settle(world, 8000)
    assert T.stage_of(host, QUEST) == "done" and bob.keys == host.keys == 0
    world.net.partition(0, 1, False)
    T.settle(world, 20000)
    assert T.stage_of(alice, QUEST) == "done" and alice.keys == 0, "the first key goes too"
    print("PASS: a friend who left with the Magic Key does not stop the story; no key is left over")


def test_not_before_and_not_twice():
    saves = {i: dict(sf.default_save(), quests={"arrival": 1, QUEST: 4}) for i in range(3)}
    world = make(2, saves)
    host, alice, bob = T.nodes(world)
    for node in (host, alice, bob):
        node.at_door = True
    T.settle(world, 8000)
    assert host.keys == alice.keys == bob.keys == 0, "it must be grown first"
    alice.fake.hand_in(QUEST)
    alice.keys = 1
    T.settle(world, 20000)
    assert host.keys == alice.keys == bob.keys == 1, (host.keys, alice.keys, bob.keys)
    assert host.open_door()
    T.settle(world, 10000)
    assert host.keys == alice.keys == bob.keys == 0
    for node in (host, alice, bob):
        assert T.stage_of(node, QUEST) == "done"
    T.assert_clean(world)
    print("PASS: no key before the harvest, never two in one bag, and all are gone once the door is open")


if __name__ == "__main__":
    test_friend_left_with_the_key()
    test_not_before_and_not_twice()
