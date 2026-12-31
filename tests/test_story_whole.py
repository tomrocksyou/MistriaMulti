"""A whole main story from the first quest to the last, each step by a random player, with nights, saves, quitting and loss."""
import copy
import random
import sys

from event_sim import World
import gml_subset as gml
import story_fake as sf
from story_fake import A, G
import test_event_features as cl
import test_story as ts
import test_story_nights as nights

DAWN_RUN = 2500
OTHER = 9
RANKS = ["rank_%d" % i for i in range(1, 10)]


# The story: quests in the order they open. How a quest begins: board, letter:<quest it waits for>, scene, reward

class Story:
    def __init__(self):
        self.quests, self.scenes, self.letters, self.rewards = {}, {}, {}, {}
        self.begin, self.after, self.gates = {}, {}, []  # gates: scenes that change the map

    def quest(self, name, tasks, begin="board", after=(), rewards=(), task_rewards=None):
        """tasks: list of (kind, scene) with kind talk, scene, box, manual or seal"""
        self.quests[name] = dict(cat=sf.STORY, tasks=len(tasks), kinds=[k for k, _s in tasks], shows=[s for _k, s in tasks],
                                 boxes={t for t, (k, _s) in enumerate(tasks) if k == "box"},
                                 cutscenes={t: s for t, (k, s) in enumerate(tasks) if k == "scene"},
                                 manual={t for t, (k, _s) in enumerate(tasks) if k in ("manual", "seal", "letter")})
        self.begin[name], self.after[name] = begin, list(after)
        self.rewards[name] = {**{t: [] for t in range(len(tasks))}, **(task_rewards or {}), "q": list(rewards)}
        for _k, scene in tasks:
            if scene and scene not in self.scenes:
                self.scenes[scene] = dict(target=sf.T_MAIN)
        if begin == "letter":
            self.letters["letter_" + name] = dict(quest_to_start=name, after=list(after))

    def scene(self, name, after=(), seen=(), **d):
        self.scenes[name] = {**dict(target=sf.T_MAIN), **self.scenes.get(name, {}), **d, "after": list(after), "seen": list(seen)}

    def install(self):
        sf.QUEST_DEFS = self.quests
        sf.SCENES = self.scenes
        sf.LETTER_DEFS = self.letters
        sf.REWARDS = self.rewards
        sf.FESTIVAL_QUESTS[:] = [None, None]
        self.spots = {}
        for name, d in self.quests.items():
            for t in d["boxes"]:
                self.spots[(name, t)] = (10 + len(self.spots), 5)


def invented(rng):
    """An invented story with every kind of step the game's own has."""
    s = Story()
    s.scene("wake_up", trigger=True, items=[("tool_hoe", 1)])
    s.scene("old_tree", trigger=True, items=[("tool_axe", 1)], removals=1)
    s.quest("welcome", [("talk", None)], begin="scene", rewards=[(sf.R_ITEM, "potato", 3), (sf.R_GOLD, 100), (sf.R_RENOWN, 20)])
    s.scene("notice_board", trigger=True, quest_to_start=["welcome"])
    last = "welcome"
    for i in range(5):
        kinds = rng.sample([[("scene", "plan_%d" % i), ("box", "built_%d" % i)], [("talk", "chat_%d" % i)], [("scene", "tour_%d" % i)],
                            [("talk", "ask_%d" % i), ("box", None)], [("scene", "look_%d" % i), ("talk", None)]], 1)[0]
        name = "work_%d" % i
        rewards = [(sf.R_ITEM, "gift_%d" % i, i + 1), (sf.R_RENOWN, 20)] + ([(sf.R_ITEM, "tool_net", 1)] if i == 1 else [])
        s.quest(name, kinds, begin="letter" if i % 2 else "board", after=[last], rewards=rewards)
        last = name
    seen = "wake_up"
    for i in range(3):
        name = "seal_%d" % i
        s.quest(name, [("talk", "translate_%d" % i), ("seal", "break_%d" % i)], begin="scene", rewards=[(sf.R_ITEM, "shard_%d" % i, 1)])
        s.scene("find_seal_%d" % i, trigger=True, seen=[seen], quest_to_start=[name])
        s.scene("break_%d" % i, target=sf.T_DRAGON, spell=20 + i, mana=20 + 4 * i, hearts={0: i + 2}, removals=1)
        seen = "break_%d" % i
    s.quest("scroll", [("letter", None), ("scene", "bargain"), ("box", None)], begin="scene", rewards=[(sf.R_QUEST, "deliver")])
    s.quest("deliver", [("manual", "handover")], begin="reward")
    s.scene("find_scroll", trigger=True, seen=["break_1"], quest_to_start=["scroll"])
    s.scene("handover", trigger=True, after=["scroll"], quest_to_progress="deliver", items=[("the_scroll", 1)])
    s.letters["letter_scroll"] = dict(quest_to_progress="scroll", after=[])
    s.quest("key", [("manual", None), ("manual", "door"), ("manual", None), ("seal", None), ("manual", None), ("manual", "opened")], begin="scene")
    s.scene("find_key", trigger=True, seen=["break_2"], quest_to_start=["key"])
    s.scene("door", target=sf.T_DRAGON, quest_to_progress="key")
    s.scene("opened", target=sf.T_DRAGON, quest_to_progress="key", spell=30)
    s.quest("the_dragonsworn_tablet", [("manual", "tablet_2"), ("talk", "tablet_3"), ("tablet", None)], begin="scene",
            task_rewards={1: [(sf.R_ITEM, "helmet", 1), (OTHER, "cloak", 1)]})
    s.scene("tablet_1", trigger=True, seen=["opened"], quest_to_start=["the_dragonsworn_tablet"])
    s.scene("tablet_2", target=sf.T_DRAGON, quest_to_progress="the_dragonsworn_tablet")
    s.quest("breaking_the_final_seal", [("seal", "tablet_4")], begin="tablet")
    s.scene("dream", sleeping=True, seen=["old_tree"])
    s.scene("pet", trigger=True, seen=["dream"], items=[("collar", 1)])
    for name in RANKS[:4]:
        s.quest(name, [("manual", None)], begin="rank")
    return s


# One game

class WholeFake(sf.Fake):
    story = None

    def __init__(self, save):
        self.letters_got = list(save.get("letters_got", []))
        self.rank = save.get("rank", 0)
        super().__init__(save)
        self.stamps = dict(save.get("stamps", {}))
        self.granted = dict(save.get("granted", {}))
        self.spells = list(save.get("spells", []))
        self.ari["mana_max"] = save.get("mana", 10)
        for m in save.get("inbox", []):
            self.inbox.append(G(m))
        for i, known in enumerate(save.get("recipes", [])):
            self.recipe_unlocks[i] = known

    def quest_struct(self, name):
        q = super().quest_struct(name)
        for t in sf.QUEST_DEFS[name]["boxes"]:
            q["tasks"]["get"](t)["requirements"][sf.R_SUPPLY] = A([G(type=sf.CHEST, point="%s:%d" % (name, t))])
        return q

    def reward_list(self, name, key):
        out = super().reward_list(name, key)
        for r, (kind, *_rest) in zip(out["_items"], sf.REWARDS[name][key]):
            if kind == OTHER:
                r.clear()
                r.update(type=OTHER, item=sf.item_id(_rest[0]), amount=1, tag=(name, key))
        return out

    def make_active(self, name, stage):
        def init(task):
            if int(task) in sf.QUEST_DEFS[name]["boxes"]:
                self.boxes.add(self.story.spots[(name, int(task))])
        return G(current_stage=stage, quest_name=name, initialize_requirements_on_task=init)

    def hand_in(self, name):
        self.boxes.discard(self.story.spots.get((name, int(self.active[name]["current_stage"]))))
        super().hand_in(name)

    def grant(self, rewards):
        super().grant(rewards)
        for r in rewards["_items"]:
            if r["type"] == OTHER:
                name = sf.ITEM_NAMES[int(r["item"])]
                self.items[name] = self.items.get(name, 0) + 1

    def scene_struct(self, name):
        c = super().scene_struct(name)
        d = sf.SCENES[name]
        if d.get("after"):
            c["requirements"][sf.R_QDONE] = A([A([q, 0]) for q in d["after"]])
        if d.get("seen"):
            c["requirements"][sf.R_SEEN] = A(list(d["seen"]))
        return c

    def morning_mail(self):
        for name, d in sf.LETTER_DEFS.items():
            q = d.get("quest_to_progress")
            if name in self.letters_got or not all(a in self.completed for a in d["after"]) or (q and q not in self.active):
                continue
            self.letters_got.append(name)
            self.deliver(name)

    def rank_up(self, rank):
        while self.rank < rank:
            ranks = [q for q in sf.QUEST_DEFS if self.story.begin[q] == "rank"]
            if self.rank < len(ranks):
                self.quest_start(ranks[self.rank])
            last = ranks[self.rank - 1] if 0 < self.rank <= len(ranks) else None
            if last and last not in self.completed:
                if last not in self.active:
                    self.quest_start(last)
                self.hand_in(last)
            self.rank += 1

    def personal(self):
        return {"scenes": list(self.history), "items": dict(self.items), "renown": list(self.renown), "baths": self.ari["free_baths"],
                "ledger": {n[len("mm_paid_"):]: v for n, v in self.facts.items() if n.startswith("mm_paid_") and v is not None},
                "textfacts": {n: v for n, v in self.facts.items() if n in ("mm_view", "mm_kit") and isinstance(v, str)},
                "letters_got": list(self.letters_got), "inbox": [dict(m) for m in self.inbox], "granted": dict(self.granted),
                "spells": list(self.spells), "mana": self.ari["mana_max"], "recipes": list(self.recipe_unlocks),
                "hearts": {i: n["heart_points"] / 100 for i, n in enumerate(self.npcs)}}

    def export(self, counters=None):
        out = super().export(counters)
        out.update(letters_got=list(self.letters_got), inbox=[dict(m) for m in self.inbox], stamps=dict(self.stamps),
                   granted=dict(self.granted), spells=list(self.spells), mana=self.ari["mana_max"], rank=self.rank,
                   recipes=list(self.recipe_unlocks))
        return out

    def builtins(self):
        out = super().builtins()
        spots = {"%s:%d" % key: at for key, at in self.story.spots.items()}
        gates = list(out["WORLD_MODS"][0]["requirements"][sf.R_SEEN]) + self.story.gates
        out["WORLD_MODS"][0]["requirements"][sf.R_SEEN] = A(gates)
        out["trellis_point_location_position"] = lambda p: G(location_id=sf.TOWN, pos=G(x=spots[p][0] * 8, y=spots[p][1] * 8))
        return out


class WholeNode(nights.NightNode):
    def night(self):
        f = self.fake
        f.rank_up(self.play.rank)
        f.day += 1
        f.played_today.clear()
        cl.ClockNode.end_sequence(self)
        f.day = self.day
        f.morning_mail()
        if self.slot == 0:
            self.last_save = copy.deepcopy(f.export(self.counters()))
            self.play.saved(self.last_save)


class WholeDriver(nights.NightDriver):
    def tick(self, now):
        if self.node.play.dark:
            super().tick(now)
        else:  # nothing of the clock matters to the story by day: leaving it out saves half the time
            self.node.now = now
            self.node.interp.call("mistrimulti_story_tick")


# The players

def step_name(what):
    return " ".join(str(w) for w in what)


class Play:
    def __init__(self, story, seed, guests=2, late=None, **faults):
        self.story, self.rng, self.seed = story, random.Random(seed * 7 + 1), seed
        self.guests, self.late, self.faults = guests, late, {"loss": 0.05, "dup": 0.02, "jitter": 30, **faults}
        story.install()
        WholeFake.story = story
        ts.Fake = WholeFake
        self.rank, self.log, self.steps, self.quits, self.restarts, self.night_count, self.watched = 0, [], 0, 0, 0, 0, 0
        self.records, self.kept_records, self.joined_at = {}, {}, {}
        self.save = {**sf.default_save(), "quests": {}, "personal": {}, "scenes": [], "day": 1}
        self.world, self.dark = None, False
        self.start_world([0] + [i for i in range(1, guests + 1) if i != late])

    # Games

    def make_node(self, slot, epoch, clock, log):
        save = copy.deepcopy(self.save)
        if slot:
            record = self.records.get(slot)
            save["facts"] = [n for n in save["facts"] if not n.startswith("mm_")]
            if record is None:
                save.update(items={}, renown=[], ledger={}, textfacts={}, letters_got=[], inbox=[], granted={}, spells=[], mana=10,
                            recipes=[], hearts={}, baths=0)
            else:
                save.update(copy.deepcopy(record))
        node = WholeNode(slot, epoch, clock, log, {slot: save})
        node.play = self
        node.fresh = slot and self.records.get(slot) is None
        node.configure(day=save["day"], time=cl.DAWN if self.world is None else self.host.clock["time"])
        node.fake.day = save["day"]
        node.interp.builtins["total_days"] = lambda: node.fake.day
        if node.fresh:
            node.call("mistrimulti_story_kit_grant")
            node.fake.morning_mail()
        return node

    def start_world(self, slots):
        sf.POOL.clear()
        self.world = None
        world = World(self.seed * 100 + self.restarts, {i: self.make_node for i in slots}, **self.faults)
        self.world = world
        for game in world.games.values():
            game.feature = WholeDriver(game)
        self.ready()

    def ready(self):
        ts.wait_ready(self.world)
        self.world.run(3000)
        for n in self.nodes:
            if getattr(n, "fresh", False) and n.slot not in self.joined_at:
                self.joined_at[n.slot] = {k: v for k, v in n.fake.facts.items() if k.startswith("mm_paid_")}

    @property
    def nodes(self):
        return ts.nodes(self.world)

    @property
    def host(self):
        return self.world.games[0].node

    def saved(self, save):
        self.save = save
        self.kept_records = {n.slot: copy.deepcopy(n.fake.personal()) for n in self.nodes if n.slot}

    def leave(self, slot):
        self.records[slot] = copy.deepcopy(self.world.games[slot].node.fake.personal())
        self.world.net.helpers.pop(slot).alive = False
        del self.world.games[slot]
        self.quits += 1

    def join(self, slot):
        self.world.impls[slot] = self.make_node
        self.world.start(slot)
        self.world.games[slot].feature = WholeDriver(self.world.games[slot])
        self.ready()

    def reload(self):
        slots = [n.slot for n in self.nodes]
        self.records.update(self.kept_records)
        self.restarts += 1
        self.start_world(slots)

    # Steps

    def level(self, quest):
        return max((self.number(n.fake.level(quest)) for n in self.nodes), default=-1)

    @staticmethod
    def number(level):
        return -1 if level is None else (1000 if level == "done" else int(level))

    def done(self):
        return all(self.level(q) == 1000 for q in self.story.quests)

    def options(self, node, sleeping=False):
        f, s, out = node.fake, self.story, []
        for name, d in s.scenes.items():
            if not (d.get("trigger") or d.get("sleeping")) or bool(d.get("sleeping")) != sleeping:
                continue
            if all(q in f.completed for q in d.get("after", [])) and all(c in f.history for c in d.get("seen", [])):
                if name in f.history:
                    if f.scene_struct(name).can_repeat and name not in f.played_today:
                        out.append(("held", name))
                elif not any(name in n.fake.history for n in self.nodes):
                    out.append(("scene", name))
        if sleeping:
            return out
        for name, d in s.quests.items():
            mine, all_ = self.number(f.level(name)), self.level(name)
            if all_ == -1:
                if s.begin[name] == "board" and all(q in f.completed for q in s.after[name]):
                    out.append(("board", name))
                elif s.begin[name] == "letter" and f.unread("letter_" + name):
                    out.append(("letter", "letter_" + name))
            elif 0 <= mine < 1000 and s.begin[name] != "rank":
                kind, scene = d["kinds"][mine], d["shows"][mine]
                if mine < all_:
                    if kind == "scene" and f.scene_struct(scene).can_repeat:
                        out.append(("held", scene))
                elif kind == "letter":
                    if f.unread("letter_" + name):
                        out.append(("letter", "letter_" + name))
                elif not (kind == "manual" and scene and sf.SCENES[scene].get("trigger")):
                    out.append((kind, name, scene))
        return out

    def quest_of(self, what):
        if what[0] in ("scene", "held") and len(what) == 2:
            d = sf.SCENES[what[1]]
            return (d.get("quest_to_start") or [d.get("quest_to_progress") or what[1]])[0]
        return what[1].replace("letter_", "")

    def scene_of(self, what):
        return what[-1] if what[0] in ("scene", "held") or len(what) == 3 else None

    def do(self, jobs):
        self.steps += len(jobs)
        for node, what in jobs:
            self.log.append((self.night_count, node.slot) + tuple(what))
            f = node.fake
            if what[0] in ("talk", "box", "seal"):
                f.talking = True
        self.world.run(self.rng.choice((400, 1200)))
        for node, what in jobs:
            f, kind = node.fake, what[0]
            f.talking = False
            if kind == "board":
                f.quest_start(what[1])
            elif kind == "letter":
                f.read_letter(what[1])
                f.close_inbox()
            elif kind == "tablet":
                f.read_tablet()
            elif kind in ("talk", "box", "seal"):
                f.hand_in(what[1])
            elif kind == "manual" and not what[2]:
                f.hand_in(what[1])
            if self.scene_of(what):
                f.scene_running, f.active_scene = True, self.scene_of(what)
        shows = [(n, self.scene_of(w), w) for n, w in jobs if self.scene_of(w)]
        if shows:
            self.world.run(self.rng.choice((300, 1500)))
        for node, scene, what in shows:
            f = node.fake
            sf.SCENES[scene]["progress_task_quest"] = True
            f.watch(scene)
            f.scene_running, f.active_scene = False, None
            self.watched += what[0] == "held"

    def turn(self):
        players = self.nodes
        self.rng.shuffle(players)
        jobs, taken = [], set()
        for node in players[:self.rng.choice((1, 1, 2, 3))]:
            choice = [w for w in self.options(node) if self.quest_of(w) not in taken]
            fresh = [w for w in choice if w[0] != "held" or self.rng.random() < 0.3]
            if fresh:
                what = self.rng.choice(fresh)
                taken.add(self.quest_of(what))
                jobs.append((node, what))
        if jobs:
            self.do(jobs)
        self.world.run(self.rng.choice((2200, 3000, 5000)))
        return bool(jobs)

    def sleep(self):
        self.world.run(3000)
        for node in self.nodes:
            dreams = self.options(node, sleeping=True)
            if dreams:
                self.do([(node, self.rng.choice(dreams))])
                self.world.run(3000)
        nodes = self.nodes
        self.rng.shuffle(nodes)
        self.rank += self.rng.random() < 0.7
        before = {n.slot: n.mornings for n in nodes}
        self.dark = True
        self.world.run(1000)
        for n in nodes:
            n.go_to_bed()
            self.world.run(self.rng.choice((100, 900)))
        cl.run_until(self.world, lambda: all(n.mornings > before[n.slot] for n in nodes), 40000, "the night never ends")
        self.dark = False
        self.night_count += 1
        self.world.run(DAWN_RUN)
        self.check()

    def cut(self):
        guest = self.rng.choice([n.slot for n in self.nodes if n.slot] or [0])
        if guest:
            self.world.net.partition(0, guest)
            self.world.run(self.rng.choice((1000, 4000)))
            self.world.net.partition(0, guest, False)
            self.world.run(3000)

    # Checks

    def check(self, final=False):
        for game in self.world.games.values():
            assert game.node.debug()["error"] == "", (self.seed, game.slot, game.node.debug()["error"])
        ts.assert_clean(self.world)
        for n in self.nodes:
            twice = {k: v for k, v in n.fake.granted.items() if v != 1 and k[2] != sf.R_QUEST}
            assert not twice, (self.seed, "rewarded more than once", n.slot, twice, self.log[-12:])

    def finish(self):
        s = self.story
        self.world.run(5000)
        for _ in range(9):
            if not any(n.debug()["views"] for n in self.nodes):
                break
            self.sleep()
        self.world.run(6000)
        self.check()
        shared = {(q, k, r[0], sf.item_id(r[1]) if r[0] in (sf.R_ITEM, OTHER) else None) for q in s.quests for k in s.rewards[q]
                  for r in s.rewards[q][k] if r[0] not in (sf.R_QUEST, sf.R_RENOWN)}
        spells = {d["spell"] for d in s.scenes.values() if d.get("spell") is not None}
        for n in self.nodes:
            f, who = n.fake, (self.seed, n.slot)
            left = [q for q in s.quests if f.level(q) != "done"]
            assert not left, (who, "quests that never ended", {q: (f.level(q), self.level(q)) for q in left}, self.log[-15:])
            assert not f.active, (who, "still in the journal", list(f.active))
            assert not f.boxes, (who, "turn-in boxes left", f.boxes)
            assert set(f.history) >= set(s.scenes), (who, "scenes missing", set(s.scenes) - set(f.history))
            assert set(f.spells) >= spells and len(f.known_recipes()) == 4, (who, f.spells, f.known_recipes())
            assert not [m["name"] for m in f.inbox if not m["read"]], (who, "letters", [dict(m) for m in f.inbox if not m["read"]])
            paid_before = {k[len("mm_paid_"):]: v for k, v in self.joined_at.get(n.slot, {}).items()}

            def owed(q, k):
                old = paid_before.get(q, 0) if n.slot else 0
                return old < (1000000 if k == "q" else k + 1)
            want = {key for key in shared if owed(key[0], key[1])}
            got = {k for k in f.granted if k[2] != sf.R_QUEST}
            assert want <= got, (who, "rewards never given", want - got)
            tools = {sf.item_id(r[1]) for q in s.quests for k in s.rewards[q] for r in s.rewards[q][k] if r[0] == sf.R_ITEM and r[1].startswith("tool_")}
            assert all(k in want or k[3] in tools for k in got), (who, "rewards of steps before the player came", got - want)
            for i in tools:
                assert f.items.get(sf.ITEM_NAMES[i]) == 1, (who, sf.ITEM_NAMES[i], f.items.get(sf.ITEM_NAMES[i]))
            if n.slot != self.late:
                for name, d in s.scenes.items():
                    for item, count in d.get("items", []):
                        extra = sum(r[2] for q in s.quests for k in s.rewards[q] for r in s.rewards[q][k] if r[0] == sf.R_ITEM and r[1] == item)
                        extra += sum(c for o, e in s.scenes.items() if o != name for i, c in e.get("items", []) if i == item)
                        assert f.items.get(item, 0) == count + extra, (who, name, item, f.items.get(item, 0), count + extra)
        self.sleep()
        states = [ts.world_state(n) for n in self.nodes]
        assert all(x == states[0] for x in states), (self.seed, "different worlds")
        assert not self.host.last_save["quests"] and set(self.host.last_save["done"]) == set(s.quests), (self.seed, "the save")
        self.reload()
        self.world.run(4000)
        self.check()
        for n in self.nodes:
            assert not n.fake.active and set(n.fake.completed) == set(s.quests), (self.seed, n.slot, "after loading the save")

    def run(self, limit=400):
        idle = 0
        while not self.done():
            assert self.night_count < limit, (self.seed, "the story stands still", [q for q in self.story.quests if self.level(q) != 1000],
                                              {n.slot: self.options(n) for n in self.nodes}, self.log[-10:])
            for _ in range(self.rng.randint(2, 6)):
                idle = 0 if self.turn() else idle + 1
                if self.rng.random() < 0.12:
                    self.cut()
                here = [n.slot for n in self.nodes if n.slot]
                if here and self.rng.random() < 0.08:
                    slot = self.rng.choice(here)
                    self.world.run(2500)
                    self.leave(slot)
                    if self.rng.random() < 0.5:
                        self.turn()
                    self.world.run(11000 if self.rng.random() < 0.3 else 500)
                    self.join(slot)
            if self.late and self.late not in self.world.games and self.progress() > self.late_at:
                self.join(self.late)
            self.sleep()
            if self.rng.random() < 0.12:
                self.reload()
        self.finish()

    def progress(self):
        return sum(self.level(q) == 1000 for q in self.story.quests) / len(self.story.quests)

    def summary(self):
        return "seed %d: %d steps, %d scenes watched later, %d nights, %d times a guest left and came back, %d times everybody quit" % (
            self.seed, self.steps, self.watched, self.night_count, self.quits, self.restarts)


def test_the_whole_story(seeds=(1,)):
    for seed in seeds:
        play = Play(invented(random.Random(seed)), seed)
        play.run()
        print("  " + play.summary())
    print("PASS: a whole story played by three players ends once, pays once and is the same for everybody and in the save")


def test_a_friend_joins_late_in_the_story(seeds=(3,)):
    for seed in seeds:
        play = Play(invented(random.Random(seed)), seed, late=2)
        play.late_at = 0.55
        play.run()
        assert 2 in play.joined_at and len(play.joined_at[2]) > 3, "joined with much of the story behind it"
        print("  " + play.summary())
    print("PASS: a player who joins for the first time late in the story gets the tools of the past and is paid from then on, once")


TESTS = [test_a_friend_joins_late_in_the_story]  # the other one takes a minute more: name it on the command line
if __name__ == "__main__":
    for test in [globals()[name] for name in sys.argv[1:]] or TESTS:
        test()
    print("ALL PASS")
