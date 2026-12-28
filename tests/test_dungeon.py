"""Mines sync (MistriMultiDungeon.gml) on the event layer, running the real GML with the engine stubbed.

    python3 tests/test_dungeon.py [test_name ...]

MistriMultiDungeon.gml runs unmodified in tests/gml_subset.py on top of MistriMultiEvents.gml, over the simulated helpers
and lossy network of tests/event_sim.py. Only the engine is stubbed: `Mine` models one game's dungeon floor (a grid of
rocks, ore, pots, chests, forageables and dig sites; monsters with health and a death that pays drops and xp; the runner's
ladder score; the generator's use of `random_set_seed`), with the rules of the game's own scripts (build_dungeon_room.gml,
DungeonRunner.gml, par_monster.gml, Pick.gml, GridUtils.gml). It checks logic and wiring; it does not replace testing in the
game (docs/SYNC-DUNGEON.md lists what has to be checked there).
"""
import math
import random
import sys

from event_sim import GmlNode, World
import gml_subset as gml

W = 12                       # a floor is W x W cells (W/2 x W/2 tiles; every object is 2x2 cells)
MONSTER_POINTS, OBJECT_POINTS = 2, 1
DUNGEON, HOME = 2, 0
CAT = dict(Breakable=0, Building=1, Bush=2, Crop=3, DigSite=4, Furniture=5, Grass=6, Rock=7, Stump=8, Tree=9, LEN=10)
TOOL = dict(Axe=0, PickAxe=1, Shovel=2)


class S(gml.GStruct):
    """A GML struct that Python code can also read with attribute syntax."""

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name) from None


class I(S, gml.GInstance):
    """A live game instance (monster, renderer, projectile, ladder, player): an engine reference, not a struct."""


def vec(x, y):
    return S(x=x, y=y)


def lst(items=None):
    items = [] if items is None else items
    return S(count=lambda: len(items), get=lambda i: items[i], push=items.append, arr=items)


# name, category, prototype fields
OBJECTS = [
    ("rock", "Rock", dict(hp=3, minimum_quality=0)),
    ("ore", "Rock", dict(hp=5, minimum_quality=1)),
    ("pot", "Breakable", dict(hp=1)),
    ("chest", "Breakable", dict(hp=1, chest=True)),
    ("herb", "Crop", dict()),
    ("dig_site", "DigSite", dict()),
    ("dig_site_destroyed", "DigSite", dict()),
    ("lamp", "Furniture", dict()),
]
OBJ_ID = {name: i for i, (name, _c, _f) in enumerate(OBJECTS)}
NODE_PROTOS = gml.GArray()
for _i, (_name, _cat, _f) in enumerate(OBJECTS):
    NODE_PROTOS.append(S(object_id=_i, category_id=CAT[_cat], minimum_quality=_f.get("minimum_quality", 0), hp=_f.get("hp", 0),
                         chest=S(open_sprite="open", opening_sprite="opening", closed_sprite="closed") if _f.get("chest") else None, size=vec(2, 2)))
MONSTERS = [("mite", 3), ("bat", 4), ("clod", 6), ("sap", 5), ("sapling", 2)]   # the generator only rolls the first three
MON_ID = {name: i for i, (name, _hp) in enumerate(MONSTERS)}
ITEMS = ["pickaxe", "pickaxe_gold", "shovel", "sword"]
ITEM_ID = {name: i for i, name in enumerate(ITEMS)}
ITEM_PROTOS = gml.GArray([
    S(item_id=0, tool_type=TOOL["PickAxe"], quality=0, damage=2, stamina_cost=-4),
    S(item_id=1, tool_type=TOOL["PickAxe"], quality=1, damage=3, stamina_cost=-4),
    S(item_id=2, tool_type=TOOL["Shovel"], quality=0, damage=1, stamina_cost=-4),
    S(item_id=3, tool_type=None, quality=0, damage=1, stamina_cost=0)])


class Mine:
    """One game's dungeon: the floor it stands on, its player and the engine rules the GML relies on."""

    def __init__(self, node):
        self.node = node
        self.entropy = random.Random(900 + node.slot)
        self.rng = random.Random(self.entropy.random())
        self.size = W
        self.perk = False             # a perk that changes what the generator rolls (so builds differ between players)
        self.uid = 1
        self.monsters, self.nodes_ = [], []
        self.items, self.drops, self.xp, self.kills, self.essence = {}, [], 0, 0, 0
        self.seeds = []
        self.runner = None
        self.ladder = None
        self.ladder_alive = False
        self.reward_chest = None
        self.arena = None             # the arena floor's fight: None, "ongoing" or "finished" (DungeonRunner.finished_enemy_floor)
        self.ladder_obj = I(x=0, y=0)
        self.player = I(x=40, y=40)
        self.in_mines = False
        self.aggro_radius, self.wander, self.struck = 48, False, 0
        self.raw = None
        self.shots, self.ghosts = [], []   # this game's monster projectiles; the other games' drawn as ghosts
        self.split = {}                    # monster key -> children born where it dies (obj_monster_sap.gml Splitting)
        self.room_name = "none"
        self.room_override = None
        self.fresh_grid()
        self.ari = S(has_seen_arena_level_today=False, gain_essence=lambda a, x, y: setattr(self, "essence", self.essence + a),
                     modify_stamina=lambda a: None, gain_xp=lambda skill, xp: setattr(self, "xp", self.xp + xp))

    # -- the grid -------------------------------------------------------------------------------------------
    def fresh_grid(self):
        n = self.size * self.size
        self.nodes_ = []
        self.grid = S(location_id=DUNGEON, dyn_index=None, node_object_id=gml.GArray([None] * n), node_parent=gml.GArray([None] * n),
                      try_node_index_for_cell=self.index, write_node=self.write)
        if hasattr(self.node, "interp"):
            self.node.interp.builtins["GRID"] = self.grid

    def index(self, x, y):
        return int(y) * self.size + int(x) if 0 <= x < self.size and 0 <= y < self.size else None

    def write(self, x, y, oid, ctx=None):
        x, y = x // 2 * 2, y // 2 * 2
        cells = [self.index(x + i, y + j) for i in range(2) for j in range(2)]
        if any(c is None or self.grid["node_object_id"][c] is not None for c in cells):
            return None
        proto = NODE_PROTOS[oid]
        renderer = I(image_speed=1, alive=True, sprite_index="closed", frames=0)
        renderer["set_sprite"] = lambda spr: renderer.__setitem__("sprite_index", spr)
        node = S(object_id=oid, prototype=proto, top_left_x=x, top_left_y=y, renderer=renderer)
        if OBJECTS[oid][1] in ("Rock", "Breakable"):
            node["hitpoints"] = proto.hp
            node["ladder_candidate"] = OBJECTS[oid][0] != "chest"
        if proto.chest is not None:
            node["is_open"] = False
        for c in cells:
            self.grid["node_object_id"][c] = oid
            self.grid["node_parent"][c] = node
        self.nodes_.append(node)
        return node

    def erase(self, grid, node):
        for i in range(2):
            for j in range(2):
                c = self.index(node["top_left_x"] + i, node["top_left_y"] + j)
                self.grid["node_object_id"][c] = None
                self.grid["node_parent"][c] = None
        if node in self.nodes_:
            self.nodes_.remove(node)
        node["renderer"]["alive"] = False
        if self.runner is not None and node.get("ladder_candidate"):
            self.runner.on_object_destroy(node["top_left_x"], node["top_left_y"])
        return True

    def named(self, name):
        return sorted((n for n in self.nodes_ if OBJECTS[n["object_id"]][0] == name), key=lambda n: (n["top_left_x"], n["top_left_y"]))

    def layout(self):
        """Everything the players share: node objects, positions and health; live monsters with their health."""
        nodes = sorted((OBJECTS[n["object_id"]][0], n["top_left_x"], n["top_left_y"], n.get("hitpoints"), n.get("is_open"))
                       for n in self.nodes_ if OBJECTS[n["object_id"]][1] in ("Rock", "Breakable", "Crop") or n["object_id"] == OBJ_ID["dig_site"])
        mons = sorted((MONSTERS[m.monster_id][0], m.original_spawn_pos.x, m.original_spawn_pos.y, m.hit_points) for m in self.monsters if m.alive)
        return nodes, mons

    # -- the generator (build_dungeon_room.gml): the same random numbers give the same floor ---------------------
    def build(self):
        rng = self.rng
        for ty in range(self.size // 2):
            for tx in range(self.size // 2):
                x, y = tx * 2, ty * 2
                roll = rng.random()
                chest = 0.06 + (0.25 if self.perk else 0)
                t = 0.15
                if roll < t:
                    self.write(x, y, OBJ_ID["rock"])
                elif roll < t + 0.08:
                    self.write(x, y, OBJ_ID["ore"])
                elif roll < t + 0.16:
                    self.write(x, y, OBJ_ID["pot"])
                elif roll < t + 0.16 + chest:
                    self.write(x, y, OBJ_ID["chest"])
                    rng.random()             # the chest's variant: an extra draw the others do not make
                elif roll < t + 0.22 + chest:
                    self.write(x, y, OBJ_ID["herb"])
                elif roll < t + 0.27 + chest:
                    self.write(x, y, OBJ_ID["dig_site"])
                elif roll < t + 0.43 + chest:
                    self.spawn_monster((x + 1) * 8, (y + 1) * 8, rng.randrange(3))

    def spawn_monster(self, x, y, monster_id):
        """par_monster: the fields the stream reads and the follower writes (states 0 idle, 1 walk, 2 attack, 3 hidden)."""
        self.uid += 1
        name = MONSTERS[monster_id][0]
        catalogue = gml.GArray(gml.GArray("spr_%s_%d_%d" % (name, st, c) for c in range(4)) for st in range(4))
        mon = I(uid=self.uid, monster_id=monster_id, hit_points=MONSTERS[monster_id][1], original_spawn_pos=vec(x, y), x=x, y=y,
                depth=0, skip_destroy_logic=False, alive=True, dir=0, z=0, aggro=False, image_index=0, image_xscale=1,
                draw_y_offset=0, state=0, config=S(sprite_catalogue=catalogue), sprite_index="spr_%s_0_0" % name)
        # The game registers states with its own enum literals (StateBuilder(BatState.Idle), obj_monster_bat.gml), which are
        # int64 (Requirements.gml requirements_pass tells one from an array with is_int64): so is current_state_id().
        mon["fsm"] = S(current_state_id=lambda: gml.Int64(mon.state))
        mon["get_cardinal"] = lambda: int(mon.dir // 90) % 4
        mon["calculate_flipper"] = lambda: -1 if 90 <= mon.dir < 270 else 1
        mon["set_state_sprite"] = lambda reset, state: mon.__setitem__("sprite_index", catalogue[state][mon.get_cardinal()])
        self.monsters.append(mon)
        return mon

    def ai(self, mon):
        """The species' step: aggro within 48 px of this game's player, walk at it, strike when close."""
        if mon.state == 3:
            return                                     # hidden (a mite under ground): no AI in this model
        dx, dy = self.player.x - mon.x, self.player.y - mon.y
        dist = math.hypot(dx, dy)
        mon["aggro"] = dist < self.aggro_radius
        state = 0
        if mon.aggro:
            mon["dir"] = int(math.degrees(math.atan2(-dy, dx))) % 360
            if dist > 6:
                mon["x"] += dx / dist
                mon["y"] += dy / dist
                state = 1
            else:
                state = 2
                self.struck += 1
        elif self.wander:
            mon["x"] += 0.5
            mon["y"] += 0.25
            state = 1
        if state != mon.state:
            mon["state"] = state
            mon.set_state_sprite(False, state)
        mon["image_index"] = (mon.image_index + 0.25) % 4

    def make_runner(self):
        e = self
        itinerary = self.make_itinerary(6)

        class Runner(S):
            pass

        r = Runner(itinerary=itinerary, ladder_score_needed=0, ladder_score=0)
        r["on_monster_destroy"] = lambda x, y: e.score(r, MONSTER_POINTS, x, y)
        r["on_object_destroy"] = lambda x, y: e.score(r, OBJECT_POINTS, x, y)
        r["spawn_ladder"] = lambda x, y: e.spawn_ladder(r, x, y)
        r["check_ladder_score"] = lambda x, y: e.check(r, x, y)
        return r

    def make_itinerary(self, count):
        items = [S(impl=self.rng.randrange(3), gm_room="room_%d" % self.rng.randrange(5), biome=0) for _ in range(count)]
        return lst(items)

    def score(self, runner, points, x, y):
        runner["ladder_score"] += points
        self.check(runner, x, y)

    def check(self, runner, x, y):
        if not self.ladder_alive and runner["ladder_score"] >= runner["ladder_score_needed"]:
            self.spawn_ladder(runner, x, y)

    def spawn_ladder(self, runner, x, y):
        verdict = self.node.call("mistrimulti_dg_ladder_guard", S(runner=runner, x=x, y=y))
        if verdict is False:
            return
        self.ladder_alive = True
        self.ladder = (x, y)
        self.ladder_obj["x"], self.ladder_obj["y"] = x * 8, y * 8

    def on_room_start(self, impl=0):
        """DungeonRunner.on_room_start: how many pieces the floor has and how many must fall. On an arena floor it also
        writes the trapdoor's reward chest, locked (gold or silver by the game's own roll), and notes the day's arena."""
        total = len(self.monsters) * MONSTER_POINTS + sum(1 for n in self.nodes_ if n.get("ladder_candidate")) * OBJECT_POINTS
        self.runner["ladder_score_needed"] = max(1, int(total * (0.4 + 0.4 * self.rng.random())))
        self.runner["ladder_score"] = 0
        if impl == 1:
            renderer = I(image_speed=0, alive=True, sprite_index="opening", frames=0)
            renderer["set_sprite"] = lambda spr: renderer.__setitem__("sprite_index", spr)
            self.reward_chest = S(object_id=OBJ_ID["chest"], prototype=NODE_PROTOS[OBJ_ID["chest"]], top_left_x=0, top_left_y=0,
                                  is_open=False, is_locked=True, renderer=renderer)
            self.arena = "ongoing"
            self.ari["has_seen_arena_level_today"] = True

    def arena_end(self):
        """Game.gml's step: the arena's last monster gone -> the arena_end scene opens the ladder, unlocks the reward chest and
        opens it (Std.gml __setup_arena "chest_unlocked": breakable_open_chest)."""
        if self.arena == "ongoing" and self.in_mines and not any(m.alive for m in self.monsters):
            self.arena = "finished"
            self.reward_chest["is_locked"] = False
            self.open_chest(self.reward_chest)

    # -- entering and leaving, as the game's hooks see it ----------------------------------------------------------
    def enter_mines(self):
        """enter_dungeon(): a new runner (with the game's own, unseeded itinerary) and the hook."""
        self.runner = self.make_runner()
        self.local_itinerary = [(i.impl, i.gm_room) for i in self.runner["itinerary"]["arr"]]
        self.node.call("mistrimulti_dg_runner_created", S(runner=self.runner))
        self.itinerary = [(i.impl, i.gm_room) for i in self.runner["itinerary"]["arr"]]
        self.set_location(DUNGEON)

    def enter_floor(self, flr, side=False, impl=0):
        """on_dungeon_enter(): the floor's hooks around build_dungeon_room, then the runner's room start."""
        self.monsters = []
        self.reward_chest, self.arena = None, None
        self.fresh_grid()
        self.ladder_alive = False
        self.ladder = None
        self.set_location(DUNGEON)
        self.room_name = self.room_override or "floor_%d" % flr
        level = S(impl=impl, gm_room="room_x", biome=0)
        if side:
            level["is_side_room"] = True
        ctx = S(runner=self.runner, floor=flr, level=level, biome=0, room_id=self.room_name)
        self.node.call("mistrimulti_dg_build_begin", ctx)
        self.build()
        self.node.call("mistrimulti_dg_floor_built", ctx)
        self.on_room_start(impl)
        self.raw = self.layout()

    def leave_mines(self):
        self.runner = None
        self.reward_chest, self.arena = None, None
        self.monsters = []
        self.fresh_grid()
        self.set_location(HOME)

    def set_location(self, loc):
        b = self.node.interp.builtins
        self.in_mines = loc == DUNGEON
        b["CURRENT_LOCATION_ID"] = loc
        b["DUNGEON_RUNNER"] = self.runner if loc == DUNGEON else None

    def room_key(self):
        if not self.in_mines:
            return "farm:undefined"
        return "dungeon:undefined" + self.node.call("mistrimulti_dg_room_suffix")

    # -- monsters (par_monster.gml and the species' step_end) -------------------------------------------------------
    def strike(self, mon, damage, absorbed=False, take=None):
        """A tarball resolves against the monster's receiver: the combat.damage filter, then the species takes the damage
        (unless it ignores the hit: a shell, a phase in which it cannot be hurt). `take` is a species' own rule for what a
        tarball costs it (the rock clod's 1 a blow, a petrified cat's double)."""
        if not mon.alive:
            return
        tarball = S(damage=damage, alive=True)
        self.node.call("mistrimulti_dg_damage", tarball, S(parent_id=mon))
        if not absorbed:
            mon["hit_points"] -= tarball["damage"] if take is None else take(tarball["damage"])

    def swat(self, thing, damage=1):
        """A blow on a damage receiver whose parent is not a monster: a monster projectile's (obj_monster_clod_projectile.gml
        line 54 makes it with the projectile itself as the parent; a sword reflects the shot) or a trigger's. The combat.damage
        filter runs for every receiver (obj_damage_receiver.try_take_damage). Returns the damage the tarball still carries."""
        tarball = S(damage=damage, alive=True)
        self.node.call("mistrimulti_dg_damage", tarball, S(parent_id=thing))
        return tarball["damage"]

    def poison(self, mon, amount):
        mon["hit_points"] -= amount

    def frame(self):
        self.animate()
        for mon in list(self.monsters):
            if not mon.alive:
                continue
            self.ai(mon)
            # par_monster's step_end (process_status, then the monster.step_end hook) comes before the species' own check
            self.node.call("mistrimulti_dg_monster_step", mon)
            if mon.hit_points <= 0:
                self.die(mon)
        self.arena_end()

    def die(self, mon):
        """The Dying state and its poof: drops, essence and xp for this game's player, then the instance goes. A sap
        splits instead (only the killer's copy reaches this state): children at its place, made with skip_destroy_logic."""
        self.drops.append(MONSTERS[mon.monster_id][0])
        self.xp += 10
        children = 0 if mon.monster_id == MON_ID["sapling"] else self.split.get((mon.original_spawn_pos.x, mon.original_spawn_pos.y), 0)
        self.destroy(mon)
        for _ in range(children):
            child = self.spawn_monster(mon.x, mon.y, MON_ID["sapling"])
            child["skip_destroy_logic"] = True

    # -- monster projectiles (objects/Combat/*_projectile.gml): fired by this game's copies -------------------------------
    def fire(self, x, y, vx, vy, life=60, sprite="spr_monster_flame_spirit_projectile_main"):
        self.uid += 1
        shot = I(uid=self.uid, x=x, y=y, vx=vx, vy=vy, life=life, sprite_index=sprite, image_angle=0, alive=True)
        self.shots.append(shot)
        return shot

    def move_shots(self, ticks=3):
        for shot in list(self.shots):
            shot["x"] += shot.vx * ticks
            shot["y"] += shot.vy * ticks
            shot["life"] -= ticks
            if shot.life <= 0:
                shot["alive"] = False
                self.shots.remove(shot)

    def ghost_new(self, x, y, sprite):
        g = I(x=x, y=y, sprite_index=sprite, image_angle=0, depth=0, alive=True)
        self.ghosts.append(g)
        return g

    def ghost_free(self, g):
        g["alive"] = False
        if g in self.ghosts:
            self.ghosts.remove(g)

    def destroy(self, mon):
        mon["alive"] = False
        if mon in self.monsters:
            self.monsters.remove(mon)
        if not mon.skip_destroy_logic:
            # par_monster's destroy event: the kill count and the floor's ladder score
            self.kills += 1
            self.runner.on_monster_destroy(mon.x // 8, mon.y // 8)

    # -- tools (Pick.gml, Shovel.gml, Interact.gml) ---------------------------------------------------------------------
    def give(self, name, n=1):
        self.items[name] = self.items.get(name, 0) + n

    def pick_node(self, grid, x, y, proto, modifier, override, doppel):
        for xx in range(2):
            for yy in range(2):
                i = self.index(x + xx, y + yy)
                if i is not None and self.grid["node_object_id"][i] is not None:
                    node = self.grid["node_parent"][i]
                    oid = node["object_id"]
                    if OBJECTS[oid][1] == "Rock":
                        if proto.quality != 5 and proto.quality + modifier < node.prototype.minimum_quality:
                            return 0
                        node["hitpoints"] -= min(proto.damage + modifier, node["hitpoints"])
                        if node["hitpoints"] <= 0:
                            self.give(OBJECTS[oid][0] + "_item")
                            self.erase(grid, node)
                        return 1
                    if oid == OBJ_ID["dig_site"]:
                        self.dig(node)
                        return 2
                    return 3
        return 0

    def dig(self, node):
        x, y = node["top_left_x"], node["top_left_y"]
        self.give("artifact")
        self.erase(self.grid, node)
        self.write(x, y, OBJ_ID["dig_site_destroyed"])

    def shovel_node(self, grid, x, y, doppel):
        i = self.index(x // 2 * 2, y // 2 * 2)
        if i is not None and self.grid["node_object_id"][i] == OBJ_ID["dig_site"]:
            self.dig(self.grid["node_parent"][i])
            return 2 | 4
        return 0

    def can_interact(self, node):
        cat = OBJECTS[node["object_id"]][1]
        if cat == "Breakable":
            return node.prototype.chest is not None and not node["is_open"]
        return cat == "Crop"

    def open_chest(self, node):
        """breakable_open_chest: only the animation starts; is_open and the loot wait for its end (animate)."""
        node["renderer"]["sprite_index"] = node.prototype.chest.opening_sprite
        node["renderer"]["image_speed"] = 1
        node["renderer"]["frames"] = 30

    def animate(self):
        """The chest renderer's animation-end callback (Breakables.gml): loot only if the sprite is still the opening one."""
        chest = self.reward_chest
        for node in list(self.nodes_) + ([chest] if chest is not None and chest not in self.nodes_ else []):
            rd = node["renderer"]
            if rd["frames"] > 0:
                rd["frames"] -= 1
                if rd["frames"] == 0 and rd["sprite_index"] == "opening" and not node.get("is_locked"):
                    node["is_open"] = True
                    rd["sprite_index"] = "open"
                    rd["image_speed"] = 0
                    self.give("loot")

    def slash(self, node):
        """Slash.gml: a sword or fire on an unlocked closed chest opens it, unless a chest_open_guard says no."""
        if node.get("is_locked") or node["is_open"]:
            return
        if self.node.call("mistrimulti_dg_chest_guard", S(node=node, source="slash")) is False:
            return
        self.open_chest(node)

    def interact(self, node):
        if not self.can_interact(node):
            return False
        if OBJECTS[node["object_id"]][1] == "Crop":
            self.give("herb_item")
            self.erase(self.grid, node)
        else:
            self.open_chest(node)
        return True

    def item(self, name):
        return S(item_id=ITEM_ID[name], prototype=ITEM_PROTOS[ITEM_ID[name]])

    # -- the names the GML uses ----------------------------------------------------------------------------------------
    def builtins(self):
        e = self

        def string(value):
            return "inst%d" % value["uid"] if isinstance(value, S) and "uid" in value and "monster_id" in value else gml.gml_string(value)

        def instance_exists(v):
            if v is None:
                return False
            if v is e.ladder_obj:
                return e.ladder_alive
            return v.get("alive", True) if isinstance(v, dict) else True

        def random_set_seed(seed):
            e.seeds.append(seed)
            e.rng = random.Random(seed)

        def randomize():
            e.rng = random.Random(e.entropy.random())

        def create_dungeon_itinerary(count):
            return e.make_itinerary(count)

        return {
            "LocationId": S(Farm=0, Town=1, Dungeon=DUNGEON, LEN=3), "CURRENT_LOCATION_ID": HOME, "GRID": self.grid,
            "DUNGEON_RUNNER": None, "ARI": self.ari, "DungeonImpl": S(Standard=0, Enemy=1, Treasure=2),
            "ObjectCategory": S(CAT), "ObjectId": S(DigSite=OBJ_ID["dig_site"], DigSiteDestroyed=OBJ_ID["dig_site_destroyed"]),
            "NODE_PROTOTYPES": NODE_PROTOS, "ITEM_PROTOTYPES": ITEM_PROTOS, "ToolType": S(TOOL), "QualityId": S(LEN=6),
            "MonsterId": S(LEN=len(MONSTERS)), "CropFlag": S(FORAGEABLE=2, SPAWN_GROWN=8),
            "PickResult": S(Nothing=0, Rock=1, DigSite=2, Furniture=3), "ShovelResult": S(GIVE_ESSENCE=2, GAIN_DIG_SITE_EXPERIENCE=4),
            "Skill": S(Archaeology=3), "XpValue": S(break_dig_spot=5), "InputId": S(UseToolCharged=7),
            "INPUT": S(check=lambda i: e.charging), "RangePattern": S(One=0, OneByThree=1),
            "quality_to_range_pattern": lambda q: 0 if q == 0 else 1, "spr_fx_small_monster_death_poof": "poof",
            "spr_nothing": "spr_nothing", "obj_dungeon_ladder_down": self.ladder_obj, "obj_ari": self.player, "obj_node_renderer": "r", "par_monster": "m",
            "room": lambda: e.room_name, "asset_to_string": lambda rm: rm, "is_special_dungeon_room": lambda rm: rm == "special",
            "create_dungeon_itinerary": create_dungeon_itinerary, "random_set_seed": random_set_seed, "randomize": randomize,
            "irandom_range": lambda a, b: e.rng.randint(int(a), int(b)),
            "object_id_to_object_category": lambda i: None if i is None else NODE_PROTOS[i].category_id,
            "object_id_to_string": lambda i: OBJECTS[i][0], "try_string_to_object_id": lambda s: OBJ_ID.get(s),
            "item_id_to_string": lambda i: ITEMS[i], "try_string_to_item_id": lambda s: ITEM_ID.get(s),
            "monster_id_to_string": lambda i: MONSTERS[i][0],
            "erase_object_node_by_parent": self.erase, "can_interact": self.can_interact, "interact": self.interact,
            "pick_node": self.pick_node, "shovel_node": self.shovel_node, "spawn_monster": self.spawn_monster,
            "has_flag": lambda v, f: (v & f) == f, "instance_exists": instance_exists, "instance_destroy": self.destroy,
            "create_animation_effect": lambda *a: None, "string": string, "List": lst,
            "abs": abs, "round": lambda v: int(v + 0.5) if v >= 0 else -int(-v + 0.5), "ceil": lambda v: -int(-v // 1),
            "clamp": lambda v, lo, hi: max(lo, min(hi, v)),
            "mmapi_filter": lambda *a: None, "mmapi_override": lambda *a: None, "mmapi_on": lambda *a: None,
            "mmapi_guard": lambda *a: None,
            "try_string_to_asset": lambda name: name if isinstance(name, str) and name.endswith("_main") else None,
            "get_instance_depth": lambda y: -y,
            # each game lists its candidate rooms in its own order; the mod sorts them (test_dungeon_itinerary.py)
            "DUNGEON": S(level_ranges=[["rm_b", "rm_a"], ["rm_c", "rm_a", "rm_b"]]),
        }


class DungeonNode(GmlNode):
    extra_files = ("MistriMultiDungeon.gml",)
    charging = False

    def builtins(self):
        self.mine = Mine(self)
        self.mine.charging = False
        return self.mine.builtins()

    def setup(self):
        self.rt["enabled"] = True
        self.interp.functions["mistrimulti_dg_node_list"] = lambda: gml.GArray(self.mine.nodes_)
        self.interp.functions["mistrimulti_dg_monster_list"] = lambda: gml.GArray(m for m in self.mine.monsters if m.alive)
        self.interp.functions["mistrimulti_dg_reward_chest"] = lambda: self.mine.reward_chest
        self.interp.functions["mistrimulti_dg_new_doppel"] = lambda: S(resolve=lambda: None)
        self.interp.functions["mistrimulti_dg_projectile_list"] = lambda: gml.GArray(s for s in self.mine.shots if s.alive)
        self.interp.functions["mistrimulti_dg_ghost_new"] = self.mine.ghost_new
        self.interp.functions["mistrimulti_dg_ghost_free"] = self.mine.ghost_free


class Driver:
    """What MistriMultiBoot.gml does for this feature each bridge tick, and the peer fields the host validates.

    With `settle` (the default), also Boot's room settling: after the room key or the engine room changed, the game is not
    `active` for 60 ticks; meanwhile its frame says so (requests queued by hooks during the change travel in such frames),
    carries no `dm`, and Boot does not call the mines tick."""

    def __init__(self, game, settle=True):
        self.game, self.node = game, game.node
        self.settle = settle
        self.room_seen, self.room_seen_at, self.active = None, 0, True
        self.node.interp.call("mistrimulti_dungeon_register_events")

    def frame(self):
        frame = self.node.data({"room": self.node.mine.room_key(), "x": 40, "y": 40, "active": self.active})
        if self.active:
            self.node.call("mistrimulti_dungeon_frame", frame)       # what Boot adds to the peer frame
        return dict(frame)

    def tick(self, now):
        mine, ticks = self.node.mine, self.node.rt["ticks"]
        room_now = mine.room_key() + "@" + mine.room_name
        if room_now != self.room_seen:
            self.room_seen, self.room_seen_at = room_now, ticks
        self.active = not self.settle or ticks - self.room_seen_at >= 60
        if self.active:
            self.node.call("mistrimulti_dungeon_tick")
        self.node.mine.frame()
        self.node.mine.move_shots()
        self.node.call("mistrimulti_dungeon_step")          # Boot calls it every game frame


def make_world(seed, guests=2, perks=(), settle=True, **faults):
    world = World(seed, {i: DungeonNode for i in range(guests + 1)}, **faults)
    for slot, game in world.games.items():
        game.feature = Driver(game, settle)
        game.node.mine.perk = slot in perks
    world.run(4500)
    return world


def nodes(world):
    return [world.games[s].node for s in sorted(world.games)]


def dg(node):
    return node.rt["dg"]


def go(world, slot, flr, ms=2500, new_runner=True, **kw):
    """The game of `slot` enters the mines (when asked to) and the floor, then time passes."""
    mine = world.games[slot].node.mine
    if new_runner or mine.runner is None:
        mine.enter_mines()
    mine.enter_floor(flr, **kw)
    world.run(ms)


def synced(world, floor_slots, what):
    """Every listed game is live on its floor and all hold the same layout."""
    first = None
    for slot in floor_slots:
        node = world.games[slot].node
        assert dg(node)["st"] == "live", (what, slot, dg(node)["st"], world.games[slot].warnings[:3])
        lay = node.mine.layout()
        if first is None:
            first = lay
        assert lay == first, (what, slot, lay, first)
    return first


def clean(world, what):
    for slot, game in world.games.items():
        debug = game.node.call("mistrimulti_events_debug")
        assert debug["errors"] == 0, (what, slot, debug, game.warnings[:3])
        assert dg(game.node)["errors"] == 0, (what, slot, dg(game.node)["errors"], game.warnings[:3])


def total(world, attr, slots=None):
    return sum((len(getattr(world.games[s].node.mine, attr)) if attr == "drops" else getattr(world.games[s].node.mine, attr))
               for s in (slots if slots is not None else world.games))


def swing(game, tool, cells, pattern=0, charged=False):
    """What the Tool state does: filter the targets, then call the tool's function for every cell left."""
    mine = game.node.mine
    mine.charging = charged
    item = mine.item(tool)
    items = [vec(x, y) for x, y in cells]
    out = game.node.call("mistrimulti_dg_tool_targets", lst(items), S(item=item, range_pattern=pattern, x=cells[0][0], y=cells[0][1], cardinal=0))
    kept = items if out is None else out["arr"]
    for cell in kept:
        modifier = 0 if pattern == 0 else -1
        if item.prototype.tool_type == TOOL["PickAxe"]:
            mine.pick_node(mine.grid, cell.x, cell.y, item.prototype, modifier, None, None)
        else:
            mine.shovel_node(mine.grid, cell.x, cell.y, None)
    return len(items) - len(kept)


def press(game, node):
    """The Interact press: the hook may claim it, otherwise the engine's own interact runs."""
    if game.node.call("mistrimulti_dg_interact", node) is None:
        game.node.mine.interact(node)


def next_swing(world, game):
    """Time passes between two swings, so the second is a new one and not the first still in progress."""
    world.run(1500)
    game.node.rt["ticks"] += 200


def wait_live(world, slots, ms=6000):
    end = world.clock.ms + ms
    while world.clock.ms < end:
        world.run(100)
        if all(dg(world.games[s].node)["st"] == "live" for s in slots):
            return
    raise AssertionError(("not live", [(s, dg(world.games[s].node)["st"]) for s in slots]))


def find_floor(slot_perk=(), want=4):
    """A floor number whose generated floor, for the first run seed, holds enough monsters. (Floors only differ by seed.)"""
    return 3


# ---- scenarios ---------------------------------------------------------------------------------------------------------

def test_same_floor():
    world = make_world(11, perks=(2,), loss=0.05, dup=0.03, jitter=30)
    host, g1, g2 = nodes(world)
    for slot in (0, 1, 2):
        world.games[slot].node.mine.enter_mines()
    # The game's own itineraries differ (unseeded); the hook replaced them with the run's.
    locals_ = [n.mine.local_itinerary for n in (host, g1, g2)]
    assert len({str(x) for x in locals_}) > 1, "the stub itineraries should differ before the hook"
    assert host.mine.itinerary == g1.mine.itinerary == g2.mine.itinerary, "everyone walks the run's itinerary"
    assert dg(host)["my_run"] == dg(g1)["my_run"] == dg(g2)["my_run"] != 0
    # The host founds floor 3; the guests arrive later. g2's perk makes its own build differ.
    host.mine.enter_floor(3)
    world.run(2500)
    g1.mine.enter_floor(3)
    g2.mine.enter_floor(3)
    wait_live(world, (0, 1, 2))
    lay = synced(world, (0, 1, 2), "floor 3")
    assert len(lay[0]) > 8 and len(lay[1]) >= 3, lay
    assert g2.mine.raw != host.mine.raw, "g2's own build should have differed before the record reconciled it"
    assert g1.mine.raw == host.mine.raw, "same seed, same generator: the layouts agree on their own"
    needs = {n.mine.runner["ladder_score_needed"] for n in (host, g1, g2)}
    assert len(needs) == 1, needs
    keys = {n.mine.room_key() for n in (host, g1, g2)}
    assert len(keys) == 1 and "r" in keys.pop(), "players on one floor share a room key"
    # A guest that founds a floor (the host is elsewhere) gives the same result to everybody who comes later.
    g1.mine.enter_floor(5)
    wait_live(world, (1,))
    host.mine.enter_floor(5)
    g2.mine.enter_floor(5)
    wait_live(world, (0, 1, 2))
    synced(world, (0, 1, 2), "floor 5, founded by a guest")
    clean(world, "same floor")
    print("PASS: one run seed gives everyone the same itinerary and floor; a differing build is reconciled; any game can found a floor")


def test_seed_matters():
    # Without the run's seed the builds differ, so the equality above is the seeding's doing and not luck.
    world = make_world(12, guests=1)
    host, g1 = nodes(world)
    host.mine.enter_mines()
    g1.mine.enter_mines()
    host.mine.enter_floor(3)
    g1.mine.enter_floor(3)
    assert host.mine.seeds and host.mine.seeds[0] == g1.mine.seeds[0] and g1.mine.seeds[-1] == host.mine.seeds[-1]
    assert host.mine.raw == g1.mine.raw
    g1.mine.enter_floor(4)
    assert host.mine.raw != g1.mine.raw, "another floor, another seed"
    print("PASS: floors are seeded from (run seed, floor)")


def pick_monsters(mine, n=1):
    mons = sorted((m for m in mine.monsters if m.alive), key=lambda m: (m.original_spawn_pos.x, m.original_spawn_pos.y))
    assert len(mons) >= n, "the stub floor needs more monsters"
    return mons


def copy_of(game, key):
    for m in game.node.mine.monsters:
        if m.alive and (m.original_spawn_pos.x, m.original_spawn_pos.y) == key:
            return m
    return None


def key_of(mon):
    return (mon.original_spawn_pos.x, mon.original_spawn_pos.y)


def test_two_players_one_enemy():
    world = make_world(13, guests=2, loss=0.08, dup=0.06, jitter=40)
    host, g1, g2 = nodes(world)
    for slot in (0, 1, 2):
        go(world, slot, 3, ms=300)
    wait_live(world, (0, 1, 2))
    synced(world, (0, 1, 2), "start")
    mons = pick_monsters(host.mine, 3)
    k = key_of([m for m in mons if m.monster_id == MON_ID["clod"]][0] if any(m.monster_id == MON_ID["clod"] for m in mons) else mons[0])
    start_hp = copy_of(world.games[0], k).hit_points
    # Two players wound the same monster: the host adds the damage up and every copy follows.
    g1.mine.strike(copy_of(world.games[1], k), 1)
    g2.mine.strike(copy_of(world.games[2], k), 1)
    world.run(2500)
    for slot in (0, 1, 2):
        assert copy_of(world.games[slot], k).hit_points == start_hp - 2, (slot, copy_of(world.games[slot], k).hit_points, start_hp)
    base_drops, base_xp = total(world, "drops"), total(world, "xp")
    score_before = [n.mine.runner["ladder_score"] for n in (host, g1, g2)]
    # Both land a killing blow at the same moment: no copy may die by itself, exactly one player is the killer.
    g1.mine.strike(copy_of(world.games[1], k), 99)
    g2.mine.strike(copy_of(world.games[2], k), 99)
    host.mine.strike(copy_of(world.games[0], k), 99)
    for slot in (0, 1, 2):
        c = copy_of(world.games[slot], k)
        assert c is not None and c.hit_points >= 1, "a copy must survive until the host decides"
    world.run(3000)
    for slot in (0, 1, 2):
        assert copy_of(world.games[slot], k) is None, (slot, "the monster is gone everywhere")
    assert total(world, "drops") - base_drops == 1, "one drop set"
    assert total(world, "xp") - base_xp == 10, "xp to one player"
    assert total(world, "kills") == 1
    killers = [s for s in (0, 1, 2) if world.games[s].node.mine.kills == 1]
    assert len(killers) == 1
    scores = [n.mine.runner["ladder_score"] for n in (host, g1, g2)]
    assert scores == [score_before[0] + MONSTER_POINTS] * 3, (scores, score_before)
    synced(world, (0, 1, 2), "after the kill")
    # Hits on an already dead monster cost nothing and drop nothing (a late report).
    clean(world, "one enemy")
    print("PASS: two players on one enemy: health pooled by the host, one killer, one drop set and xp, every copy removed")


def test_poison_and_late_hit():
    world = make_world(14, guests=1, jitter=20)
    host, g1 = nodes(world)
    for slot in (0, 1):
        go(world, slot, 2, ms=300)
    wait_live(world, (0, 1))
    mons = pick_monsters(host.mine)
    k = key_of(mons[0])
    mine = g1.mine
    copy = copy_of(world.games[1], k)
    hp = copy.hit_points
    # Venom lowers the copy's health below what it expects: reported, and the copy is kept alive.
    mine.poison(copy, 1)
    world.run(500)
    assert copy_of(world.games[0], k).hit_points == hp - 1
    mine.poison(copy, 50)
    world.run(2500)
    assert copy_of(world.games[0], k) is None and copy_of(world.games[1], k) is None
    assert g1.mine.kills == 1 and host.mine.kills == 0 and len(g1.mine.drops) == 1 and not host.mine.drops
    # A hit the species ignores (a shell) is not reported and costs the monster nothing.
    others = [m for m in pick_monsters(host.mine) if key_of(m) != k]
    k2 = key_of(others[0])
    before = (g1.rt["dg"]["hits"], copy_of(world.games[0], k2).hit_points)
    g1.mine.strike(copy_of(world.games[1], k2), 99, absorbed=True)
    world.run(1500)
    assert (g1.rt["dg"]["hits"], copy_of(world.games[0], k2).hit_points) == before
    clean(world, "poison")
    print("PASS: damage over time is reported through the step hook; the lethal tick makes its reporter the killer")


def test_last_health_point():
    """Every copy is kept at hp - 1 or more by the combat.damage filter. A monster worn down to exactly 1 health (a 65 hp mite
    and a copper sword: 65 - 8 x 8 = 1; monsters.toml, blacksmithing.toml) had every later hit capped to 0 there: the species
    took nothing, nothing was reported, and no weapon could kill it."""
    world = make_world(13, guests=1, jitter=20)
    host, g1 = nodes(world)
    for slot in (0, 1):
        go(world, slot, 3, ms=300)
    wait_live(world, (0, 1))
    mons = pick_monsters(host.mine, 2)
    k, k2 = key_of(mons[0]), key_of(mons[1])
    for key in (k, k2):
        g1.mine.strike(copy_of(world.games[1], key), copy_of(world.games[1], key).hit_points - 1)
    world.run(2500)
    assert [copy_of(world.games[s], key).hit_points for s in (0, 1) for key in (k, k2)] == [1] * 4, "both worn down to 1"
    drops = total(world, "drops")
    # A hit the species ignores (a shell) still costs a monster at 1 health nothing.
    g1.mine.strike(copy_of(world.games[1], k2), 8, absorbed=True)
    world.run(2500)
    assert copy_of(world.games[0], k2).hit_points == 1 and copy_of(world.games[1], k2).hit_points == 1
    # A hit it takes is its last: once, for the player who struck it.
    g1.mine.strike(copy_of(world.games[1], k), 8)
    world.run(2500)
    assert copy_of(world.games[0], k) is None and copy_of(world.games[1], k) is None, "the last health point is struck off"
    assert total(world, "drops") - drops == 1 and g1.mine.kills == 1 and host.mine.kills == 0
    host.mine.strike(copy_of(world.games[0], k2), 4)
    world.run(2500)
    assert copy_of(world.games[0], k2) is None and copy_of(world.games[1], k2) is None
    assert total(world, "drops") - drops == 2 and host.mine.kills == 1
    clean(world, "last health point")
    print("PASS: a monster worn down to 1 health dies to the next hit it takes, once; a hit it ignores still costs nothing")


def test_species_own_damage():
    """Some species decide what a hit costs them: a rock clod loses 1 to a sword (obj_monster_clod.gml step_end: dmg =
    from_projectile ? tarball.damage : 1), a sap with hyper armor 1 (obj_monster_sap.gml), a petrified cat twice the hit
    (obj_monster_cat.gml). The host must count what the species took: it counted the sword's full damage, so a 16 hp clod
    died to two copper-sword blows instead of sixteen."""
    world = make_world(13, guests=1, jitter=20)
    host, g1 = nodes(world)
    for slot in (0, 1):
        go(world, slot, 3, ms=300)
    wait_live(world, (0, 1))
    mons = sorted(pick_monsters(host.mine, 2), key=lambda m: -m.hit_points)
    k, k2 = key_of(mons[0]), key_of(mons[1])
    hp = copy_of(world.games[0], k).hit_points
    assert hp >= 4, "the stub floor needs a monster that outlives three blows of 1"
    for n, game in enumerate((world.games[1], world.games[0], world.games[1]), 1):     # sword blows on a clod
        game.node.mine.strike(copy_of(game, k), 8, take=lambda dmg: 1)
        world.run(2500)
        assert [copy_of(world.games[s], k).hit_points for s in (0, 1)] == [hp - n] * 2, (n, hp, [copy_of(world.games[s], k).hit_points for s in (0, 1)])
    hp2 = copy_of(world.games[0], k2).hit_points
    g1.mine.strike(copy_of(world.games[1], k2), 1, take=lambda dmg: 2 * dmg)                # a petrified cat
    world.run(2500)
    assert [copy_of(world.games[s], k2).hit_points for s in (0, 1)] == [hp2 - 2] * 2
    # A blow worth the rest of a monster's health under the species' own rule still kills it once.
    drops = total(world, "drops")
    host.mine.strike(copy_of(world.games[0], k2), 99)
    world.run(2500)
    assert copy_of(world.games[0], k2) is None and copy_of(world.games[1], k2) is None and total(world, "drops") - drops == 1
    clean(world, "species' own damage")
    print("PASS: the host counts what a species takes from a hit (a clod's 1 a blow, a petrified cat's double), not the hit's size")


def test_nodes():
    world = make_world(15, guests=2, loss=0.06, dup=0.05, jitter=30)
    host, g1, g2 = nodes(world)
    for slot in (0, 1, 2):
        go(world, slot, 3, ms=300)
    wait_live(world, (0, 1, 2))
    rocks = host.mine.named("rock")
    assert len(rocks) >= 2, "the stub floor needs rocks"
    x, y = rocks[0]["top_left_x"], rocks[0]["top_left_y"]
    # A rock (3 hitpoints, pickaxe 2): the first swing chips it, the second breaks it. Nobody swings alone.
    taken = swing(world.games[1], "pickaxe", [(x, y)])
    assert taken == 1, "the swing at a shared rock is taken over by the hook"
    world.run(1500)
    for n in (host, g1, g2):
        assert n.mine.named("rock")[0]["hitpoints"] == 1, "the chip is applied everywhere"
    assert all(not n.mine.items for n in (host, g1, g2)), "a chip yields nothing"
    next_swing(world, world.games[1])
    # Both players deliver the breaking swing at once: one yield.
    swing(world.games[1], "pickaxe", [(x, y)])
    swing(world.games[2], "pickaxe", [(x, y)])
    world.run(3000)
    yields = sum(n.mine.items.get("rock_item", 0) for n in (host, g1, g2))
    assert yields == 1, yields
    for n in (host, g1, g2):
        assert all((r["top_left_x"], r["top_left_y"]) != (x, y) for r in n.mine.named("rock")), "the rock is gone everywhere"
    # Ore needs a better pickaxe: the weak one asks, the host refuses, the ore stays.
    ores = host.mine.named("ore")
    if ores:
        ox, oy = ores[0]["top_left_x"], ores[0]["top_left_y"]
        swing(world.games[2], "pickaxe", [(ox, oy)])
        world.run(1500)
        assert any((o["top_left_x"], o["top_left_y"]) == (ox, oy) for o in host.mine.named("ore"))
        assert not any(n.mine.items.get("ore_item") for n in (host, g1, g2))
        next_swing(world, world.games[2])
        for _ in range(2):
            swing(world.games[2], "pickaxe_gold", [(ox, oy)])
            next_swing(world, world.games[2])
        assert sum(n.mine.items.get("ore_item", 0) for n in (host, g1, g2)) == 1 and g2.mine.items.get("ore_item") == 1
    # A chest opened by two players at once: one loot.
    chests = host.mine.named("chest")
    assert chests, "the stub floor needs a chest"
    cx, cy = chests[0]["top_left_x"], chests[0]["top_left_y"]
    for slot in (1, 2):
        node = [n for n in world.games[slot].node.mine.named("chest") if (n["top_left_x"], n["top_left_y"]) == (cx, cy)][0]
        press(world.games[slot], node)
    world.run(3000)
    assert sum(n.mine.items.get("loot", 0) for n in (host, g1, g2)) == 1
    for n in (host, g1, g2):
        assert [c["is_open"] for c in n.mine.named("chest") if (c["top_left_x"], c["top_left_y"]) == (cx, cy)] == [True]
    # A herb and a dig site: one yield each, whoever asks.
    herbs, digs = host.mine.named("herb"), host.mine.named("dig_site")
    if herbs:
        hx, hy = herbs[0]["top_left_x"], herbs[0]["top_left_y"]
        for slot in (0, 2):
            found = [h for h in world.games[slot].node.mine.named("herb") if (h["top_left_x"], h["top_left_y"]) == (hx, hy)]
            if found:
                press(world.games[slot], found[0])
        world.run(3000)
        assert sum(n.mine.items.get("herb_item", 0) for n in (host, g1, g2)) == 1
    if digs:
        dx, dy = digs[0]["top_left_x"], digs[0]["top_left_y"]
        swing(world.games[1], "shovel", [(dx, dy)])
        swing(world.games[2], "pickaxe", [(dx, dy)])
        world.run(3000)
        assert sum(n.mine.items.get("artifact", 0) for n in (host, g1, g2)) == 1
    # Something the hooks do not gate (a bomb, a sword on a pot) is reported afterwards and removed everywhere.
    pots = host.mine.named("pot")
    if pots:
        px, py = pots[0]["top_left_x"], pots[0]["top_left_y"]
        mine = world.games[1].node.mine
        mine.erase(mine.grid, [p for p in mine.named("pot") if (p["top_left_x"], p["top_left_y"]) == (px, py)][0])
        world.run(3000)
        for n in (host, g1, g2):
            assert not any((p["top_left_x"], p["top_left_y"]) == (px, py) for p in n.mine.named("pot"))
    synced(world, (0, 1, 2), "after the nodes")
    clean(world, "nodes")
    print("PASS: rocks, ore, chests, herbs and dig sites: hitpoints pooled by the host, one yield per node, a refusal stays refused")


def chest_at(game, x, y):
    return [c for c in game.node.mine.named("chest") if (c["top_left_x"], c["top_left_y"]) == (x, y)][0]


def test_chest_opened_by_one_player_pays_out():
    world = make_world(15, guests=2, perks=(0,), jitter=30)      # the founder rolls more chests
    for slot in (0, 1, 2):
        go(world, slot, 3, ms=300)
    wait_live(world, (0, 1, 2))
    chests = world.games[0].node.mine.named("chest")
    assert len(chests) >= 2, "the stub floor needs a chest for a guest and one for the host"
    for n, (slot, c) in enumerate(zip((1, 0), chests)):
        x, y = c["top_left_x"], c["top_left_y"]
        before = sum(g.node.mine.items.get("loot", 0) for g in world.games.values())
        press(world.games[slot], chest_at(world.games[slot], x, y))
        world.run(300)
        press(world.games[slot], chest_at(world.games[slot], x, y))      # pressed again while the lid is going up
        world.run(4000)
        got = sum(g.node.mine.items.get("loot", 0) for g in world.games.values()) - before
        assert got == 1 and world.games[slot].node.mine.items.get("loot", 0) >= 1, (slot, got)
        assert all(chest_at(g, x, y)["is_open"] for g in world.games.values())
    clean(world, "chest pays out")
    print("PASS: the player who opens a shared chest gets its loot (the opening animation is left to finish)")


def test_slashed_chest_is_claimed():
    world = make_world(15, guests=2, jitter=30)
    for slot in (0, 1, 2):
        go(world, slot, 3, ms=300)
    wait_live(world, (0, 1, 2))
    c = world.games[0].node.mine.named("chest")[0]
    x, y = c["top_left_x"], c["top_left_y"]
    # two players hit the chest with a sword at the same moment; the swing lasts several frames
    for _ in range(3):
        for slot in (1, 2):
            world.games[slot].node.mine.slash(chest_at(world.games[slot], x, y))
    world.run(4000)
    loot = sum(g.node.mine.items.get("loot", 0) for g in world.games.values())
    assert loot == 1, loot
    assert all(chest_at(g, x, y)["is_open"] for g in world.games.values())
    clean(world, "slashed chest")
    print("PASS: a sword on a shared chest is claimed like a press: one loot")


def test_chest_opened_before_the_floor_is_live():
    """A player presses a shared chest (or hits it with a sword) right after arriving, while its game still waits for the
    floor's record: the chest must not pay out there and then again to another player through the host."""
    for how in ("press", "slash"):
        world = make_world(15, guests=2, jitter=30)
        for slot in (0, 1):
            go(world, slot, 3, ms=300)
        wait_live(world, (0, 1))
        c = world.games[0].node.mine.named("chest")[0]
        x, y = c["top_left_x"], c["top_left_y"]
        late = world.games[2]
        go(world, 2, 3, ms=0)                         # arrives; the record is not there yet
        assert dg(late.node)["st"] != "live"
        for _ in range(3):
            if how == "press":
                press(late, chest_at(late, x, y))
            else:
                late.node.mine.slash(chest_at(late, x, y))
            world.run(50)
        wait_live(world, (0, 1, 2))
        world.run(3000)
        for slot in (1, 0, 2):
            press(world.games[slot], chest_at(world.games[slot], x, y))
            world.run(3000)
        loot = sum(g.node.mine.items.get("loot", 0) for g in world.games.values())
        assert loot == 1, (how, loot, [g.node.mine.items.get("loot", 0) for g in world.games.values()])
        assert all(chest_at(g, x, y)["is_open"] for g in world.games.values()), how
        clean(world, "chest before live")
    print("PASS: a chest pressed or slashed before the floor is live pays out once on the whole floor")


def test_monsters_and_rocks_before_the_floor_is_live():
    """A player who arrives on a floor where others already are plays a fresh build of it until the record arrives (a second
    or more: Boot's room settling comes first): monsters the others killed and rocks they broke are still there. Killing or
    mining one of them pays a second time, and a monster killed or a rock mined there that the record still holds comes back
    with the record and pays again."""
    world = make_world(15, guests=2, jitter=30)
    host, g1, late = nodes(world)
    for slot in (0, 1):
        go(world, slot, 3, ms=300)
    wait_live(world, (0, 1))
    mons = pick_monsters(host.mine, 2)
    dead, alive = key_of(mons[0]), key_of(mons[1])
    host.mine.strike(copy_of(world.games[0], dead), 99)
    rock = host.mine.named("rock")[0]
    rx, ry = rock["top_left_x"], rock["top_left_y"]
    for _ in range(2):
        swing(world.games[0], "pickaxe", [(rx, ry)])
        next_swing(world, world.games[0])
    world.run(2000)
    assert copy_of(world.games[0], dead) is None and host.mine.items.get("rock_item") == 1
    drops = total(world, "drops")
    go(world, 2, 3, ms=0)                          # arrives; the record is not there yet
    assert dg(late)["st"] != "live"
    # in its fresh build: the monster the host killed, one that is still alive, and the rock the host broke
    late.mine.strike(copy_of(world.games[2], dead), 99)
    late.mine.strike(copy_of(world.games[2], alive), 99)
    for _ in range(2):
        swing(world.games[2], "pickaxe", [(rx, ry)])
    world.run(100)
    wait_live(world, (0, 1, 2))
    world.run(2000)
    assert copy_of(world.games[2], dead) is None
    for slot in (0, 1, 2):
        c = copy_of(world.games[slot], alive)
        if c is not None:
            world.games[slot].node.mine.strike(c, 99)
    world.run(3000)
    assert all(copy_of(world.games[s], alive) is None for s in (0, 1, 2))
    assert total(world, "drops") - drops == 1, ("one drop set: the monster that was alive", total(world, "drops") - drops)
    assert sum(n.mine.items.get("rock_item", 0) for n in (host, g1, late)) == 1, [n.mine.items for n in (host, g1, late)]
    synced(world, (0, 1, 2), "after the window")
    clean(world, "monsters and rocks before live")
    print("PASS: monsters and rocks taken before the floor is live do not pay a second time")


def test_a_frozen_host_releases_the_hold():
    """The hold before live is bounded: a host that does not answer (its game hangs while its helper keeps it connected, or it
    is paused) must not leave a guest with monsters that cannot die and chests that do not open."""
    world = make_world(15, guests=1, jitter=20)
    host, g1 = nodes(world)
    world.games[0].frozen = True
    go(world, 1, 3, ms=0)
    world.run(2000)
    assert dg(g1)["f"] == 3 and dg(g1)["st"] != "live"
    k = key_of(pick_monsters(g1.mine)[0])
    mon = copy_of(world.games[1], k)
    g1.mine.strike(mon, 99)
    world.run(200)
    assert mon.alive and mon.hit_points == 1, "held: the copy cannot die yet"
    world.run(4000)
    assert dg(g1)["st"] != "live"
    g1.mine.strike(mon, 99)
    world.run(200)
    assert not mon.alive and g1.mine.kills == 1, "after the hold the game's rules apply"
    chest = g1.mine.named("chest")[0]
    press(world.games[1], chest)
    world.run(3000)
    assert g1.mine.items.get("loot", 0) == 1, g1.mine.items
    assert dg(g1)["errors"] == 0
    print("PASS: a host that does not answer releases the hold before live after a few seconds")


def test_projectiles_swatted_while_held():
    """The combat.damage filter runs for every damage receiver (obj_damage_receiver.try_take_damage), and a monster projectile's
    receiver has the projectile as its parent (the rock clod's stones and bombs, the spirit's and the enchantern's fireballs, the
    bat's sonic attack): only par_monster has hit points. A player who swats such a shot back in the first seconds on a floor,
    while the record is on its way, must not count a mines error each time: at 40 the mines sync switches itself off in that
    game for the rest of the session."""
    world = make_world(15, guests=1, jitter=20)
    host, g1 = nodes(world)
    go(world, 0, 3, ms=300)
    wait_live(world, (0,))
    go(world, 1, 3, ms=0)                          # arrives; the floor is held until the record is there
    assert dg(g1)["f"] == 3 and dg(g1)["st"] != "live"
    kept = []
    for i in range(45):
        shot = g1.mine.fire(40 + i, 40, 1, 0)
        kept.append(g1.mine.swat(shot, 3))
        g1.mine.swat(I(uid=9000 + i, alive=True, x=10, y=10), 2)   # a trigger's receiver: no hit points either
    assert dg(g1)["errors"] == 0, (dg(g1)["errors"], world.games[1].warnings[:2])
    assert kept == [3] * 45, "the shot takes the blow as the game deals it (it is reflected)"
    mon = copy_of(world.games[1], key_of(pick_monsters(g1.mine)[0]))
    g1.mine.strike(mon, 99)
    assert mon.alive and mon.hit_points == 1, "the floor's monsters are still held"
    wait_live(world, (0, 1))
    world.run(2000)
    synced(world, (0, 1), "after the swats")
    clean(world, "swats while held")
    print("PASS: monster projectiles swatted while the floor is held cost the mines nothing")


def test_arena_reward_chest_is_left_alone():
    """DungeonRunner.on_room_start writes the arena's chest with choose(gold, silver) after the generator's seed is
    given back, and keeps it as the trapdoor's linked_chest: the record must never erase or replace it."""
    world = make_world(15, guests=1, jitter=30)
    host, g1 = nodes(world)
    kept = {}
    for slot, kind in ((0, "chest"), (1, "pot")):     # the two games rolled different chests in the same place
        mine = world.games[slot].node.mine
        go(world, slot, 3, ms=0)
        for node in [n for n in mine.nodes_ if (n["top_left_x"], n["top_left_y"]) == (0, 0)]:
            mine.erase(mine.grid, node)
        chest = mine.write(0, 0, OBJ_ID[kind])
        chest["ladder_candidate"] = False
        mine.reward_chest = chest
        kept[slot] = chest
        world.run(3000)
    wait_live(world, (0, 1))
    world.run(3000)
    for slot in (0, 1):
        mine = world.games[slot].node.mine
        assert kept[slot] in mine.nodes_, (slot, "the reward chest was erased")
    clean(world, "arena chest")
    print("PASS: the arena's reward chest stays each game's own")


def test_ladder():
    world = make_world(16, guests=2, jitter=30)
    host, g1, g2 = nodes(world)
    for slot in (0, 1, 2):
        go(world, slot, 3, ms=300)
    wait_live(world, (0, 1, 2))
    # Clear the floor with all three players' help: when the score is reached there is one ladder, in one place.
    for _ in range(40):
        if host.mine.ladder_alive:
            break
        for slot in (1, 2, 0):
            mine = world.games[slot].node.mine
            for mon in list(mine.monsters)[:1]:
                mine.strike(mon, 99)
            for rock in mine.named("pot")[:1]:
                mine.erase(mine.grid, rock)
        world.run(800)
    world.run(3000)
    assert all(n.mine.ladder_alive for n in (host, g1, g2)), [n.mine.ladder_alive for n in (host, g1, g2)]
    assert len({n.mine.ladder for n in (host, g1, g2)}) == 1, [n.mine.ladder for n in (host, g1, g2)]
    clean(world, "ladder")
    print("PASS: the floor's ladder appears for everybody, in the place the first game that earned it put it")


def test_floors_apart():
    world = make_world(17, guests=2, jitter=30)
    host, g1, g2 = nodes(world)
    go(world, 0, 2, ms=300)
    go(world, 1, 4, ms=300)
    go(world, 2, 2, ms=300)
    wait_live(world, (0, 1, 2))
    synced(world, (0, 2), "floor 2")
    assert host.mine.room_key() == g2.mine.room_key() != g1.mine.room_key(), "players on different floors do not see each other"
    base = g1.mine.layout()
    mons = pick_monsters(g2.mine)
    k = key_of(mons[0])
    g2.mine.strike(copy_of(world.games[2], k), 99)
    world.run(2500)
    assert copy_of(world.games[0], k) is None, "the host's floor-2 copy is gone"
    assert g1.mine.layout() == base, "floor 4 is untouched"
    # g1 breaks a rock on floor 4 and kills something there; the host comes later and finds it so.
    rocks = g1.mine.named("rock")
    if rocks:
        rx, ry = rocks[0]["top_left_x"], rocks[0]["top_left_y"]
        for _ in range(2):
            swing(world.games[1], "pickaxe", [(rx, ry)])
            next_swing(world, world.games[1])
    m4 = key_of(pick_monsters(g1.mine)[0])
    g1.mine.strike(copy_of(world.games[1], m4), 99)
    world.run(2500)
    after = g1.mine.layout()
    assert after != base
    host.mine.enter_floor(4)
    wait_live(world, (0, 1))
    assert host.mine.layout() == after, (host.mine.layout(), after)
    assert g1.mine.layout() == after
    clean(world, "floors apart")
    print("PASS: different floors at once are independent; a game arriving later gets the floor as the others left it")


def test_leave_and_rejoin():
    world = make_world(18, guests=2, jitter=30)
    host, g1, g2 = nodes(world)
    for slot in (0, 1, 2):
        go(world, slot, 3, ms=300)
    wait_live(world, (0, 1, 2))
    run_id = dg(host)["my_run"]
    k = key_of(pick_monsters(host.mine)[0])
    mon = copy_of(world.games[1], k)
    g1.mine.strike(mon, 1)
    rocks = g2.mine.named("rock")
    rx, ry = rocks[0]["top_left_x"], rocks[0]["top_left_y"]
    for _ in range(2):
        swing(world.games[2], "pickaxe", [(rx, ry)])
        next_swing(world, world.games[2])
    world.run(2000)
    after = host.mine.layout()
    # g1 passes out / walks home, then walks back in to the same floor of the same run.
    g1.mine.leave_mines()
    world.run(1500)
    assert dg(g1)["f"] == -1 and host.mine.room_key() != g1.mine.room_key()
    assert dg(host)["at"][1] is None, "the host knows g1 left"
    g1.mine.enter_mines()
    assert dg(g1)["my_run"] == run_id, "re-entering joins the run that is still going"
    g1.mine.enter_floor(3)
    wait_live(world, (1,))
    assert g1.mine.layout() == after, (g1.mine.layout(), after)
    # Everybody leaves; after the grace period the run ends and the next entry gets a new seed and floors.
    for slot in (0, 1, 2):
        world.games[slot].node.mine.leave_mines()
    world.run(8000)
    assert dg(host)["run"] != run_id
    host.mine.enter_mines()
    host.mine.enter_floor(3)
    world.run(2000)
    assert dg(host)["my_run"] != run_id and host.mine.raw != after
    # A game that walked in while the new run was unknown... (see test_stale_run) -- here a guest enters the new run.
    g2.mine.enter_mines()
    g2.mine.enter_floor(3)
    wait_live(world, (0, 2))
    synced(world, (0, 2), "new run")
    clean(world, "rejoin")
    print("PASS: leaving and re-entering keeps the floor's state; an empty mine ends the run and the next one is new")


def test_host_away():
    world = make_world(19, guests=2, jitter=30)
    host, g1, g2 = nodes(world)
    for slot in (0, 1, 2):
        go(world, slot, 3, ms=300)
    wait_live(world, (0, 1, 2))
    host.mine.leave_mines()                  # the host walks home; its logical state stays
    world.run(1500)
    k = key_of(pick_monsters(g1.mine)[0])
    g1.mine.strike(copy_of(world.games[1], k), 99)
    rocks = g2.mine.named("rock")
    rx, ry = rocks[0]["top_left_x"], rocks[0]["top_left_y"]
    for _ in range(2):
        swing(world.games[2], "pickaxe", [(rx, ry)])
        next_swing(world, world.games[2])
    world.run(2000)
    assert g1.mine.kills == 1 and len(g1.mine.drops) == 1
    assert g2.mine.items.get("rock_item") == 1
    after = g1.mine.layout()
    assert g2.mine.layout() == after
    host.mine.enter_mines()
    host.mine.enter_floor(3)
    wait_live(world, (0,))
    assert host.mine.layout() == after
    clean(world, "host away")
    print("PASS: the host leaving the mines changes nothing for the others; it finds the floor as they left it")


def test_host_restart():
    world = make_world(20, guests=2, jitter=20)
    host, g1, g2 = nodes(world)
    for slot in (1, 2):
        go(world, slot, 3, ms=300)
    wait_live(world, (1, 2))
    run_id = dg(g1)["my_run"]
    k = key_of(pick_monsters(g1.mine)[0])
    g1.mine.strike(copy_of(world.games[1], k), 1)
    world.run(1500)
    hurt = g1.mine.layout()
    # The host game restarts (it knows nothing): the guests inside the mines found the floor again from what they hold.
    world.start(0)
    game = world.games[0]
    game.feature = Driver(game)
    game.node.mine.rng = random.Random(4242)          # a new host picks its own run
    world.run(9000)
    for slot in (1, 2):
        assert dg(world.games[slot].node)["st"] == "live", (slot, dg(world.games[slot].node)["st"])
    assert dg(world.games[0].node)["run"] == run_id, "the new host adopted the run that is in use"
    assert dg(g1)["run"] == run_id and dg(g2)["my_run"] == run_id
    assert g1.mine.layout() == hurt and g2.mine.layout() == hurt
    # It works as before: a kill resolves once, and a game arriving later sees the floor as it is.
    g2.mine.strike(copy_of(world.games[2], k), 99)
    world.run(2500)
    assert total(world, "kills", (1, 2)) == 1
    new_host = world.games[0].node
    go(world, 0, 3, ms=500, new_runner=True)
    wait_live(world, (0,))
    assert new_host.mine.layout() == g1.mine.layout() == g2.mine.layout()
    clean(world, "host restart")
    print("PASS: host restart: guests inside the mines re-found their floor on the new host; kills still resolve once")


def test_an_upload_the_host_forgot_starts_over():
    """A founder whose host forgot where it is while its upload is on the way (the host's slot record cleared: an expiry, a
    hung game set aside) gets every slice refused as gone. It must found the floor again instead of waiting for ever."""
    world = make_world(30, guests=1, jitter=20)
    host, g1 = nodes(world)
    g1.mine.enter_mines()
    g1.mine.enter_floor(3)
    for _ in range(600):
        world.run(10)
        if dg(g1)["st"] == "found":
            break
    assert dg(g1)["st"] == "found", dg(g1)["st"]
    dg(host)["at"][1] = None
    wait_live(world, (1,), ms=8000)
    assert dg(host)["floors"][dg(g1)["key"]]["st"] == "ready"
    go(world, 0, 3, ms=300)
    wait_live(world, (0, 1))
    synced(world, (0, 1), "after the forgotten upload")
    clean(world, "forgotten upload")
    print("PASS: a founder whose upload the host forgot founds the floor again")


def test_different_rooms_are_not_shared():
    # Two games whose itineraries disagreed would build different rooms for floor 3: the second one must not take on the
    # first one's record (its positions mean nothing in another room).
    world = make_world(29, guests=1, jitter=20)
    host, g1 = nodes(world)
    go(world, 0, 3, ms=300)
    wait_live(world, (0,))
    g1.mine.room_override = "another_room"
    g1.mine.enter_mines()
    g1.mine.enter_floor(3)
    raw = g1.mine.layout()
    world.run(3000)
    assert dg(g1)["f"] == -1 and dg(g1)["st"] == "off", (dg(g1)["f"], dg(g1)["st"])
    assert g1.mine.layout() == raw, "its own room is left alone"
    assert ":p1" in g1.mine.room_key()
    assert dg(host)["at"][1] is None
    print("PASS: a game whose floor is another room than the record's does not share it")


def test_unshared_floors():
    world = make_world(21, guests=1, jitter=20)
    host, g1 = nodes(world)
    host.mine.enter_mines()
    g1.mine.enter_mines()
    # A side room is not shared: the game's own rules apply (monsters die by themselves).
    for kw in (dict(side=True),):
        g1.mine.enter_floor(2, **kw)
        world.run(500)
        assert dg(g1)["f"] == -1 and dg(g1)["st"] == "off", kw
        if g1.mine.monsters:
            mon = g1.mine.monsters[0]
            g1.mine.strike(mon, 99)
            g1.mine.frame()
            assert not mon.alive and g1.mine.kills >= 1, "unshared monsters die as in the game"
        g1.mine.kills = 0
        assert ":p1" in g1.mine.room_key(), g1.mine.room_key()
    # Before the run is known (a game that joined moments ago) the floor is simply the game's own.
    lone = make_world(22, guests=1)
    other = lone.games[1].node
    dg(other)["run"] = 0
    other.mine.enter_mines()
    other.mine.enter_floor(1)
    assert dg(other)["f"] == -1
    # Losing the host: the floor stops being shared after the grace period, monsters become mortal again.
    world2 = make_world(23, guests=1)
    h2, p2 = nodes(world2)
    for slot in (0, 1):
        go(world2, slot, 3, ms=300)
    wait_live(world2, (0, 1))
    world2.net.partition(0, 1)
    world2.run(24000)
    assert dg(p2)["st"] == "off" and dg(p2)["f"] == -1, (dg(p2)["st"], dg(p2)["f"])
    print("PASS: side rooms, unknown runs and a lost host leave the floor to the game's own rules")


def test_hostile_input():
    world = make_world(24, guests=2, jitter=20)
    host, g1, g2 = nodes(world)
    for slot in (0, 1, 2):
        go(world, slot, 3, ms=300)
    wait_live(world, (0, 1, 2))
    base = host.mine.layout()
    run = dg(host)["run"]
    junk = [None, 7, "x", [], {}, {"o": 5}, {"o": "hit"}, {"o": "hit", "run": "a", "f": "b", "m": 3, "d": {}},
            {"o": "hit", "run": run, "f": 3, "m": "1,1", "d": -5}, {"o": "hit", "run": run, "f": 3, "m": "nope", "d": 99999999},
            {"o": "pick", "run": run, "f": 3, "x": "a", "y": 0}, {"o": "pick", "run": run, "f": 3, "x": 1e9, "y": 0, "i": 4},
            {"o": "use", "run": run, "f": 3, "x": 0, "y": 0}, {"o": "gone", "run": run, "f": 99, "x": 0, "y": 0},
            {"o": "gone", "run": run, "f": 3, "x": -1, "y": 0}, {"o": "lad", "run": run, "f": 3, "x": "a", "y": []},
            {"o": "gone", "run": run, "f": 3, "m": 5}, {"o": "gone", "run": run, "f": 3, "m": "9" * 40}, {"o": "gone", "run": run, "f": 3, "m": "nope"},
            {"o": "man", "run": run, "f": 3, "i": 0, "n": 1, "nd": [], "mo": []},
            {"o": "man", "run": run, "f": 3, "i": 0, "n": 1, "nd": [["rock", 1, 1, 1, 1]] * 80, "mo": [], "h": {"need": 1, "rv": 0}},
            {"o": "here", "run": run, "f": 1e12}, {"o": "here", "run": "q", "f": 3}, {"o": "here", "run": run, "f": -7},
            {"o": "here", "run": 5, "f": 3, "rj": True, "seed": "s"}, {"o": "here", "run": 5, "f": 3, "sp": True},
            {"o": "here", "run": run, "f": "a", "sp": True}, {"o": "here", "run": run, "f": 4, "sp": "yes"}]
    for data in junk:
        node = g1
        # as the host would receive them (from slot 1) and as a guest would send them
        res = host.call("mistrimulti_dg_request", 1, data, S(kind="dg_act"))
        assert isinstance(res, dict), (data, res)
        node.call("mistrimulti_event_request", "dg_act", data) if isinstance(data, dict) else None
    # Hostile snapshot slices and results, as the host's name.
    snap_bad = [None, {}, {"run": 1, "f": 3, "i": 0, "n": 1, "nd": [["nope", 0, 0, 0, 0]], "mo": [], "h": {"need": 1, "rv": 0}},
                {"run": 1, "f": 3, "i": "a", "n": 1, "nd": [], "mo": []}]
    for data in snap_bad:
        assert g2.call("mistrimulti_dg_slice_ok", dg(g2), data) is False, data
        g2.call("mistrimulti_dg_snap_event", 0, data, S())
        g2.call("mistrimulti_dg_result", 0, data, S(mine=False))
    world.run(3000)
    assert host.mine.layout() == base and g1.mine.layout() == base and g2.mine.layout() == base
    assert total(world, "drops") == 0 and total(world, "xp") == 0
    # Another floor's player cannot touch this floor: g1 is on floor 3, a request naming floor 4 is refused.
    res = host.call("mistrimulti_dg_request", 1, {"o": "gone", "run": run, "f": 4, "x": 0, "y": 0}, S())
    assert res["ok"] is False
    # A request from a slot the host never saw (no frame) is refused.
    res = host.call("mistrimulti_dg_request", 5, {"o": "here", "run": run, "f": 3}, S())
    assert res["ok"] is False
    for slot, game in world.games.items():
        assert dg(game.node)["errors"] == 0, (slot, game.warnings[:3])
    print("PASS: forged and malformed requests, slices and results change nothing and raise no errors")


def test_loss_matrix():
    # The same fight and mining under heavy loss, duplication and a partition; the totals must still be exactly once.
    for seed, loss, dup in ((31, 0.15, 0.1), (32, 0.25, 0.2), (33, 0.1, 0.3)):
        world = make_world(seed, guests=2, loss=loss, dup=dup, jitter=60)
        host, g1, g2 = nodes(world)
        for slot in (0, 1, 2):
            go(world, slot, 3, ms=300)
        wait_live(world, (0, 1, 2), 20000)
        mons = pick_monsters(host.mine, 2)
        for mon in mons[:2]:
            k = key_of(mon)
            for slot in (0, 1, 2):
                c = copy_of(world.games[slot], k)
                if c is not None:
                    world.games[slot].node.mine.strike(c, 99)
        world.net.partition(0, 2)
        world.run(3000)
        world.net.partition(0, 2, False)
        world.run(20000)
        killed = len(mons[:2])
        assert total(world, "kills") == killed, (seed, total(world, "kills"), killed)
        assert total(world, "drops") == killed, (seed, total(world, "drops"))
        synced(world, (0, 1, 2), "loss %s" % seed)
    print("PASS: heavy loss, duplication and a partition: every kill happens once, every game ends on the same floor")


def test_big_floor_and_simultaneous_entry():
    # A floor of more than one slice (50 entries), founded by whoever asks first while the others have to wait.
    world = make_world(25, guests=2, loss=0.1, dup=0.1, jitter=50)
    host, g1, g2 = nodes(world)
    for n in (host, g1, g2):
        n.mine.size = 30
    for slot in (2, 1, 0):
        world.games[slot].node.mine.enter_mines()
        world.games[slot].node.mine.enter_floor(1)
    wait_live(world, (0, 1, 2), 20000)
    lay = synced(world, (0, 1, 2), "big floor")
    assert len(lay[0]) + len(lay[1]) > 60, "the stub floor should need several slices"
    assert len(list(dg(host)["floors"].keys())) == 1
    clean(world, "big floor")
    print("PASS: a floor of several slices, founded by one of three simultaneous arrivals, reaches everybody under loss")


def test_join_during_changes():
    world = make_world(26, guests=2, loss=0.05, dup=0.05, jitter=80)
    host, g1, g2 = nodes(world)
    for slot in (0, 1):
        go(world, slot, 2, ms=300)
    wait_live(world, (0, 1))
    g2.mine.enter_mines()
    g2.mine.enter_floor(2)
    # While the third game is being brought up to date, the others keep hitting monsters and rocks.
    for step in range(10):
        for slot in (0, 1):
            mine = world.games[slot].node.mine
            mons = [m for m in mine.monsters if m.alive]
            if mons and step % 2 == 0:
                mine.strike(mons[step % len(mons)], 1)
            rocks = mine.named("rock")
            if rocks and step % 3 == 0:
                swing(world.games[slot], "pickaxe", [(rocks[0]["top_left_x"], rocks[0]["top_left_y"])])
        world.run(150 + 40 * step)
    wait_live(world, (0, 1, 2), 20000)
    world.run(5000)
    synced(world, (0, 1, 2), "joined during changes")
    clean(world, "join during changes")
    print("PASS: a game that joins while others fight and mine ends up identical (results sent during the join are replayed)")


def test_results_during_a_join():
    # A result that arrives while the floor record is on its way is kept, and replayed when the record is in
    # (but only when it is newer than the record).
    world = make_world(28, guests=1, jitter=20)
    host, g1 = nodes(world)
    go(world, 0, 3, ms=300)
    wait_live(world, (0,))
    go(world, 1, 3, ms=300)
    wait_live(world, (0, 1))
    run = dg(host)["run"]
    key = list(dg(host)["floors"].keys())[0]
    fl = dg(host)["floors"][key]
    k = key_of(pick_monsters(g1.mine)[0])
    name = "%d,%d" % k
    hp = copy_of(world.games[1], k).hit_points
    d = dg(g1)
    d["st"] = "snap"
    rv = fl["rev"]
    newer = {"ok": True, "o": "hit", "run": run, "f": 3, "m": name, "hp": 1, "v": rv + 1}
    older = {"ok": True, "o": "hit", "run": run, "f": 3, "m": name, "hp": 2, "v": rv}
    g1.call("mistrimulti_dg_result", 0, older, S(mine=False))
    g1.call("mistrimulti_dg_result", 0, newer, S(mine=False))
    assert len(d["pend"]) == 2 and copy_of(world.games[1], k).hit_points == hp, "kept, not applied, while the record is on its way"
    g1.call("mistrimulti_dg_enter_live", d, fl["nodes"], fl["mons"], S(need=0, rv=rv))
    assert d["st"] == "live" and copy_of(world.games[1], k).hit_points == 1, "the newer result was replayed, the older one dropped"
    print("PASS: results that arrive during a join are kept and replayed when newer than the record")


def test_ladder_position_and_hostile_hits():
    world = make_world(27, guests=2, jitter=20)
    host, g1, g2 = nodes(world)
    go(world, 0, 3, ms=300)
    go(world, 1, 3, ms=300)
    wait_live(world, (0, 1))
    run = dg(host)["run"]
    # g1 earns the ladder at one place: the host and every later arrival put theirs there.
    g1.mine.spawn_ladder(g1.mine.runner, 4, 6)
    world.run(2000)
    assert host.mine.ladder == (4, 6) and host.mine.ladder_alive, host.mine.ladder
    go(world, 2, 3, ms=300, new_runner=True)
    wait_live(world, (2,))
    assert g2.mine.ladder == (4, 6), g2.mine.ladder
    # A second claimant's ladder is vetoed by the guard once the place is known.
    assert g2.call("mistrimulti_dg_ladder_guard", S(runner=g2.mine.runner, x=1, y=1)) is False
    # A hit with a valid key but an absurd amount is refused and the monster stays.
    k = key_of(pick_monsters(host.mine)[0])
    hp = copy_of(world.games[0], k).hit_points
    name = "%d,%d" % k
    res = host.call("mistrimulti_dg_request", 1, {"o": "hit", "run": run, "f": 3, "m": name, "d": 10 ** 9}, S())
    assert res["ok"] is False and copy_of(world.games[0], k).hit_points == hp
    res = host.call("mistrimulti_dg_request", 1, {"o": "hit", "run": run, "f": 3, "m": name, "d": 1.5}, S())
    assert res["ok"] is False
    # A guest cannot hit a monster on a floor it is not on, nor after leaving.
    g1.mine.leave_mines()
    world.run(1500)
    res = host.call("mistrimulti_dg_request", 1, {"o": "hit", "run": run, "f": 3, "m": name, "d": 1}, S())
    assert res["ok"] is False and copy_of(world.games[0], k).hit_points == hp
    clean(world, "ladder")
    print("PASS: one ladder place per floor; absurd, fractional and off-floor hits are refused")


# ---- monster movement: the floor's authority streams, the others follow ---------------------------------------------------------

def far(world, slots=None):
    """Every player far from every monster (nothing is aggro), so that only the authority's movement shows."""
    for slot, game in world.games.items():
        if slots is None or slot in slots:
            game.node.mine.player.x, game.node.mine.player.y = 5000, 5000


def positions(game):
    return {key_of(m): (m.x, m.y) for m in game.node.mine.monsters if m.alive}


def spread(world, a, b):
    """The largest distance between the same monster's place in two games."""
    pa, pb = positions(world.games[a]), positions(world.games[b])
    assert pa.keys() == pb.keys(), (sorted(pa), sorted(pb))
    return max(abs(pa[k][0] - pb[k][0]) + abs(pa[k][1] - pb[k][1]) for k in pa)


def floor_with(world, slots, flr=3, ms=300, **kw):
    for slot in slots:
        go(world, slot, flr, ms=ms, **kw)
    wait_live(world, slots)


def test_followers_move_with_the_authority():
    world = make_world(41, guests=2, loss=0.05, dup=0.03, jitter=30)
    host, g1, g2 = nodes(world)
    far(world)
    floor_with(world, (0, 1, 2))
    world.run(1500)
    assert dg(host)["au"] == dg(g1)["au"] == dg(g2)["au"] == 0, "the host is on the floor, so it is the authority"
    assert len(positions(world.games[0])) >= 3
    host.mine.wander = True                       # only the authority's AI moves anything (the others' players are far away)
    world.run(3000)
    moved = max(x - k[0] for k, (x, y) in positions(world.games[0]).items())
    moved_y = max(y - k[1] for k, (x, y) in positions(world.games[0]).items())
    assert moved > 15 and moved_y > 7, "the host's monsters walked"
    for slot in (1, 2):
        assert spread(world, 0, slot) < 8, (slot, spread(world, 0, slot))
    # They also look like the authority's copies: the walking sprite, the same facing.
    for m in host.mine.monsters:
        for n in (g1, g2):
            c = copy_of(world.games[n.slot], key_of(m))
            assert c.sprite_index == m.sprite_index and c.dir == m.dir, (key_of(m), c.sprite_index, m.sprite_index)
    # The follower's own AI was idle; it never moved a copy by itself.
    assert g1.mine.struck == 0 and g2.mine.struck == 0
    assert max(g.max_frame for g in world.games.values()) < 16384
    clean(world, "followers")
    print("PASS: followers put every copy where the authority has it, with its animation, while their own AI idles")


def test_authority_election():
    world = make_world(42, guests=2, jitter=20)
    host, g1, g2 = nodes(world)
    far(world)
    floor_with(world, (1, 2))
    world.run(1500)
    assert dg(g1)["au"] == dg(g2)["au"] == 1, "no host on the floor: the lowest slot streams"
    g1.mine.wander = True
    world.run(2500)
    assert spread(world, 1, 2) < 8
    # The host arrives: it takes over, the others follow it.
    floor_with(world, (0,))
    world.run(2000)
    assert dg(host)["au"] == dg(g1)["au"] == dg(g2)["au"] == 0, [dg(n)["au"] for n in (host, g1, g2)]
    g1.mine.wander = False
    host.mine.wander = True
    world.run(2500)
    assert spread(world, 0, 1) < 8 and spread(world, 0, 2) < 8
    # The host leaves: the lowest slot left takes over again.
    host.mine.leave_mines()
    world.run(2500)
    assert dg(g1)["au"] == dg(g2)["au"] == 1, (dg(g1)["au"], dg(g2)["au"])
    # g1 leaves: g2 is alone, streams to nobody and runs its monsters itself.
    g1.mine.leave_mines()
    world.run(2500)
    assert dg(g2)["au"] == 2 and len(dg(g2)["fol"]) == 0
    # Only live games count: a game still waiting for its record is never elected.
    g1.mine.enter_mines()
    g1.mine.enter_floor(3)
    assert dg(g1)["st"] != "live"
    assert g2.call("mistrimulti_dg_elect", g2.rt, dg(g2)) == 2
    assert g1.call("mistrimulti_dg_elect", g1.rt, dg(g1)) == 2, "and a game that is not live yet follows the live one"
    clean(world, "election")
    print("PASS: the authority is the host when it is on the floor, otherwise the lowest live slot, and is re-elected as games come and go")


def test_follower_keeps_local_threats():
    world = make_world(43, guests=1, jitter=20)
    host, g1 = nodes(world)
    far(world)
    floor_with(world, (0, 1))
    host.mine.wander = True
    world.run(1500)
    # g1's player stands next to the place where the host has the first monster: its copy is aggro there, shows its own
    # animation and strikes, while the other copies still follow the host.
    near = sorted(positions(world.games[1]).items())[0]
    k = near[0]
    g1.mine.player.x, g1.mine.player.y = near[1][0] + 4, near[1][1] + 4
    world.run(2000)
    c = copy_of(world.games[1], k)
    h = copy_of(world.games[0], k)
    g1.mine.player.x, g1.mine.player.y = h.x + 4, h.y + 4      # the authority's copy has walked on
    world.run(1500)
    c = copy_of(world.games[1], k)
    assert g1.mine.struck > 0, "damage comes from a monster that is where this player sees it"
    own = "spr_%s_%d_%d" % (MONSTERS[c.monster_id][0], c.state, c.get_cardinal())
    assert c.aggro and c.dir != h.dir and c.sprite_index == own, \
        "the threatening copy faces and shows its own animation, not the authority's (%s, %s)" % (c.sprite_index, h.sprite_index)
    assert abs(c.x - h.x) < 40, "the copy stayed on the authority's track instead of leaving it"
    others = [m for m in g1.mine.monsters if key_of(m) != k and not m.aggro]
    assert others and all(abs(m.x - copy_of(world.games[0], key_of(m)).x) < 8 for m in others)
    assert host.mine.struck == 0, "the authority's player was far away"
    clean(world, "threats")
    print("PASS: a copy next to a follower's own player is aggro there and strikes from where it is shown; the rest follow the authority")


def test_stream_budget_and_rotation():
    world = make_world(44, guests=1, jitter=20)
    host, g1 = nodes(world)
    for n in (host, g1):
        n.mine.size = 40
    far(world)
    floor_with(world, (0, 1), ms=300)
    wait_live(world, (0, 1), 20000)
    count = len(positions(world.games[0]))
    assert count > 40, "the stub floor needs more monsters than one frame carries (%d)" % count
    host.mine.wander = True
    world.run(4000)
    peer = g1.rt["peers"][0]
    assert len(peer["dm"]["m"]) <= 40 and peer["dm"]["a"] == 1
    # Every monster is heard of within a few frames (rotation), so everything follows although a frame holds 40.
    assert spread(world, 0, 1) < 14, spread(world, 0, 1)
    assert max(g.max_frame for g in world.games.values()) < 16384
    clean(world, "budget")
    print("PASS: a floor with more monsters than a frame carries is streamed in turns inside the frame limit")


def test_silent_authority_and_hostile_streams():
    world = make_world(45, guests=2, jitter=20)
    host, g1, g2 = nodes(world)
    far(world)
    floor_with(world, (0, 1, 2))
    world.run(1500)
    keys = sorted(positions(world.games[1]))
    before = positions(world.games[1])
    key = dg(g1)["key"]
    good = [keys[0][0], keys[0][1], 700, 700, 10, 1, 1, 0, 0]
    host_frame = g1.rt["peers"][0]

    def forge(slot, dm):
        g1.rt["peers"][slot] = g1.data({"v": 2, "id": slot, "active": True, "room": "x", "dm": dm})

    # Hostile entries from the authority itself: each is dropped, nothing moves, nothing raises.
    bad_entries = [None, 5, "x", [], [1], good[:-1], good + [0], [1.5] + good[1:], [-1] + good[1:], good[:2] + [10 ** 9, 0] + good[4:],
                   good[:4] + [400] + good[5:], good[:5] + [99, 0, 0, 0], good[:7] + [2, 0], good[:8] + [1000], ["a"] * 9,
                   [999, 999] + good[2:]]
    for entry in bad_entries:
        forge(0, {"t": 99000, "k": key, "a": 1, "m": [entry]})
        g1.call("mistrimulti_dg_follow_read", g1.rt, dg(g1), 0)
        d = dg(g1)
        d["fseq"] = -1
        g1.mine.frame()
        assert all(abs(copy_of(world.games[1], k).x - before[k][0]) < 40 for k in before), entry
    # Forged structures: wrong floor, far too many entries, not an array, no counter, not the authority's flag, junk.
    for dm in ({"t": 5, "k": "other", "a": 1, "m": [good]}, {"t": 6, "k": key, "a": 1, "m": [good] * 500},
               {"t": 7, "k": key, "a": 1, "m": "no"}, {"k": key, "a": 1, "m": [good]}, {"t": 8, "k": key, "a": 0, "m": [good]},
               "string", 5, []):
        forge(0, dm)
        dg(g1)["fseq"] = -1
        g1.call("mistrimulti_dg_follow_read", g1.rt, dg(g1), 0)
        g1.mine.frame()
        assert abs(copy_of(world.games[1], keys[0]).x - before[keys[0]][0]) < 40, dm
    g1.rt["peers"][0] = host_frame
    assert dg(g1)["errors"] == 0
    # g2 is not the authority: what its frame claims moves nothing on g1.
    claim = {"t": 1, "k": key, "a": 1, "m": [[keys[0][0], keys[0][1], 300, 300, 0, 1, 0, 0, 0]]}
    for _ in range(4):
        g1.rt["peers"][2] = g1.data({"v": 2, "id": 2, "active": True, "dm": claim})
        world.run(150)
    assert abs(copy_of(world.games[1], keys[0]).x - before[keys[0]][0]) < 10 and dg(g1)["au"] == 0
    # The authority goes silent (its counter stops): after the grace the followers elect themselves and their own AI runs.
    world.net.partition(0, 1)
    world.net.partition(0, 2)
    world.run(5500)
    assert dg(g1)["au"] == 1 and dg(g2)["au"] == 1, (dg(g1)["au"], dg(g2)["au"])
    assert dg(g1)["errors"] == 0 and dg(g2)["errors"] == 0
    print("PASS: forged or malformed stream data changes nothing; a non-authority's claims are ignored; a silent authority is replaced")


def test_kills_while_following():
    world = make_world(46, guests=2, loss=0.08, dup=0.05, jitter=40)
    host, g1, g2 = nodes(world)
    far(world)
    floor_with(world, (0, 1, 2))
    host.mine.wander = True
    world.run(1500)
    keys = sorted(positions(world.games[1]))
    k1, k2 = keys[0], keys[1]
    drops, kills = total(world, "drops"), total(world, "kills")
    # A follower and the authority both land killing blows on different monsters, and the other follower on the first again.
    g1.mine.strike(copy_of(world.games[1], k1), 99)
    host.mine.strike(copy_of(world.games[0], k2), 99)
    g2.mine.strike(copy_of(world.games[2], k1), 99)
    world.run(3500)
    assert total(world, "drops") - drops == 2 and total(world, "kills") - kills == 2
    for slot in (0, 1, 2):
        assert copy_of(world.games[slot], k1) is None and copy_of(world.games[slot], k2) is None
    world.run(2000)
    assert spread(world, 0, 1) < 10 and spread(world, 0, 2) < 10, "the rest keeps following"
    clean(world, "kills while following")
    print("PASS: kills by followers and by the authority stay exactly once while copies are being moved")


# ---- the arena and the special rooms --------------------------------------------------------------------------------------

def test_arena_floor_is_shared():
    world = make_world(47, guests=2, loss=0.05, jitter=30)
    host, g1, g2 = nodes(world)
    far(world)
    floor_with(world, (0, 1, 2), impl=1)
    synced(world, (0, 1, 2), "arena")
    assert all(dg(n)["f"] == 3 and ":p" not in n.mine.room_key() for n in (host, g1, g2))
    # Its monsters are the floor's record like any other: one kill, one drop set, and the floor empties on every game.
    count = len(positions(world.games[0]))
    drops = total(world, "drops")
    for k in sorted(positions(world.games[0])):
        for slot in (0, 1, 2):
            c = copy_of(world.games[slot], k)
            if c is not None:
                world.games[slot].node.mine.strike(c, 99)
    world.run(6000)
    assert [len(n.mine.monsters) for n in (host, g1, g2)] == [0, 0, 0]
    assert total(world, "drops") - drops == count, (total(world, "drops"), drops, count)
    clean(world, "arena")
    print("PASS: the arena floor is shared: one record, shared health, one kill per monster, and it empties on every game")


def test_arena_reward_once_a_day():
    """The game offers the arena once a day (create_dungeon_itinerary: can_select_arena = !has_seen_arena_level_today, which
    DungeonRunner.on_room_start sets) and its chest pays when the last monster is gone (Game.gml runs arena_end, whose
    "chest_unlocked" opens it). The run's itinerary offers it to everybody, and a player can walk back into the run's arena
    (up the ladder and down again while another player keeps the run, or by the elevator): there the cleared floor ran
    arena_end again and the chest paid again, as often as the player liked."""
    world = make_world(47, guests=2, jitter=30)
    host, g1, g2 = nodes(world)
    far(world)
    floor_with(world, (0, 1), impl=1)
    for k in sorted(positions(world.games[0])):
        for slot in (0, 1):
            c = copy_of(world.games[slot], k)
            if c is not None:
                world.games[slot].node.mine.strike(c, 99)
    world.run(6000)
    assert [n.mine.items.get("loot", 0) for n in (host, g1)] == [1, 1], "each player in the arena has its reward"
    # A player who had no arena today arrives at the cleared one: its own reward, as before.
    go(world, 2, 3, ms=300, impl=1)
    wait_live(world, (2,))
    world.run(4000)
    assert g2.mine.items.get("loot", 0) == 1, g2.mine.items
    # g1 goes up to the surface and back down to the run's arena (the host keeps the run alive).
    g1.mine.leave_mines()
    world.run(1500)
    run = dg(host)["run"]
    go(world, 1, 3, ms=300, impl=1)
    assert dg(g1)["my_run"] == run
    wait_live(world, (1,))
    world.run(4000)
    assert g1.mine.arena == "finished", "the cleared arena ends on arrival, as before (the ladder opens)"
    assert g1.mine.items.get("loot", 0) == 1, ("a second arena today pays nothing", g1.mine.items)
    chest = g1.mine.reward_chest
    assert chest["is_open"] and chest["renderer"]["sprite_index"] == "open" and chest["renderer"]["image_speed"] == 0
    assert [n.mine.items.get("loot", 0) for n in (host, g2)] == [1, 1]
    clean(world, "arena once a day")
    print("PASS: an arena's reward chest pays a player once a day; walking back into the run's arena opens an empty chest")


def special_floor(world, slot, flr):
    mine = world.games[slot].node.mine
    mine.room_override = "special"
    mine.enter_floor(flr)
    mine.room_override = None


def test_special_rooms_keep_the_run():
    world = make_world(48, guests=1, jitter=20)
    host, g1 = nodes(world)
    far(world)
    floor_with(world, (0, 1))
    run = dg(host)["run"]
    # Both walk on to a seal room (floor 4 here): no record, no monsters, not "on a floor", but still in the run.
    for slot in (0, 1):
        special_floor(world, slot, 4)
    world.run(1500)
    assert dg(host)["sp"] == 4 and dg(g1)["sp"] == 4 and dg(host)["f"] == -1
    assert dg(host)["at"][0]["sp"] is True and dg(host)["at"][1]["sp"] is True
    assert not any(k.endswith(":4") for k in dg(host)["floors"].keys())
    world.run(12000)                                     # a long quest scene: much longer than the 5 s an empty mine lives
    assert dg(host)["run"] == run, "the run must not end under players who are inside a seal room"
    # They go down to the next floor together: still the same run, shared and live.
    for slot in (0, 1):
        world.games[slot].node.mine.enter_floor(5)
    wait_live(world, (0, 1))
    assert dg(g1)["my_run"] == run == dg(g1)["run"]
    synced(world, (0, 1), "after the seal room")
    assert dg(host)["sp"] == -1 and dg(host)["at"][0]["f"] == 5
    # A player who leaves the mines from a seal room is forgotten at once; with nobody left the run ends as usual.
    for slot in (0, 1):
        special_floor(world, slot, 6)
    world.run(500)
    for slot in (0, 1):
        world.games[slot].node.mine.leave_mines()
    world.run(1500)
    assert dg(host)["at"][0] is None and dg(host)["at"][1] is None and dg(host)["sp"] == -1
    world.run(8000)
    assert dg(host)["run"] != run, "an empty mine ends the run"
    clean(world, "special rooms")
    print("PASS: players inside a seal, priestess or Seridia room keep the run alive; leaving the mines from there is noticed")


def test_side_room_keeps_the_run():
    """A treasure or ritual side room (DungeonRunner: try_create_side_room, is_side_room; proceed() then goes on to the
    itinerary's floor) is the player's own, but the player is still inside the run. A player alone in the mines who stayed
    in one for more than 5 s came out to a floor the host called stale: every floor below was its own, and a player who
    came down later never met it."""
    world = make_world(21, guests=1, jitter=20)
    host, g1 = nodes(world)
    go(world, 1, 2, ms=300)
    wait_live(world, (1,))
    run = dg(g1)["my_run"]
    g1.mine.enter_floor(3, side=True)                    # the treasure room before floor 3; the host is on the farm
    world.run(12000)
    assert dg(g1)["f"] == -1 and ":p1" in g1.mine.room_key(), "the side room is the player's own"
    assert dg(host)["run"] == run, "the run must not end under a player in a side room"
    g1.mine.enter_floor(3)
    wait_live(world, (1,))
    assert dg(g1)["my_run"] == run
    go(world, 0, 3, ms=300)                              # the host comes down and meets the guest there
    wait_live(world, (0, 1))
    synced(world, (0, 1), "after the side room")
    assert host.mine.room_key() == g1.mine.room_key()
    # Leaving the mines from a side room is noticed; with nobody left the run ends as usual.
    host.mine.leave_mines()
    g1.mine.enter_floor(4, side=True)
    world.run(500)
    g1.mine.leave_mines()
    world.run(1500)
    assert dg(host)["at"][1] is None and dg(g1)["sp"] == -1
    world.run(8000)
    assert dg(host)["run"] != run, "an empty mine ends the run"
    clean(world, "side room")
    print("PASS: a player in a treasure or ritual side room keeps the run alive; the floor after it is shared")


def test_special_room_after_host_restart():
    # With Boot's room settling (the guest's frames) the guest often sees the new host a moment before the host sees the guest:
    # the host then gets the guest's announcement in the same tick in which the event layer reports the guest as joined
    # (on_peer comes after the frame's events were delivered), and joining must not wipe it. Several timings (and a new host
    # with or without its own settling), so that both orders happen.
    for wait, settle in ((1000, False), (1500, False), (2000, True), (2500, True)):
        world = make_world(49, guests=1, jitter=20)
        host, g1 = nodes(world)
        far(world)
        floor_with(world, (0, 1))
        special_floor(world, 1, 4)
        world.run(wait)
        run = dg(g1)["my_run"]
        assert dg(host)["at"][1]["sp"] is True
        # The host's game restarts and knows nothing; the guest in the seal room says again that it is inside the run, and
        # the new host (nobody has used it yet) adopts that run.
        world.start(0)
        game = world.games[0]
        game.feature = Driver(game, settle=settle)
        world.run(9000)
        host = world.games[0].node
        assert dg(host)["run"] == run, (wait, settle, dg(host)["run"], run)
        assert dg(host)["at"][1] is not None and dg(host)["at"][1]["sp"] is True, (wait, dg(host)["at"][1])
        world.run(12000)
        assert dg(host)["run"] == run, ("the run survives while a guest stays in the seal room", wait)
    print("PASS: a guest in a special room re-announces itself to a restarted host, which adopts its run")


def test_new_day_keeps_the_run_of_a_guest_inside():
    """Every game runs its own new_day() when its player leaves the end-of-day screens (docs/SYNC-CLOCK.md: a guest that wakes
    before the host waits at 6 am), so a guest can be in the mines before the host's game.new_day. The host's new day must not
    start another run under it: the guest's floor would stop being shared and the host would walk into other floors."""
    world = make_world(50, guests=1, jitter=20)
    host, g1 = nodes(world)
    go(world, 1, 3, ms=300)
    wait_live(world, (1,))
    run = dg(g1)["my_run"]
    host.call("mistrimulti_dg_new_day", S())
    world.run(2000)
    k = key_of(pick_monsters(g1.mine)[0])
    g1.mine.strike(copy_of(world.games[1], k), 1)
    world.run(2000)
    assert dg(g1)["st"] == "live" and dg(g1)["my_run"] == run, (dg(g1)["st"], dg(g1)["my_run"], run)
    assert dg(host)["run"] == run, "the run a guest is inside goes on"
    go(world, 0, 3, ms=300)
    wait_live(world, (0, 1))
    assert dg(host)["my_run"] == run and host.mine.room_key() == g1.mine.room_key()
    synced(world, (0, 1), "the host joins the guest after its new day")
    # Once everybody has left the run ends as usual; a new day with nobody inside starts a new run at once.
    for slot in (0, 1):
        world.games[slot].node.mine.leave_mines()
    world.run(8000)
    assert dg(host)["run"] != run
    quiet = dg(host)["run"]
    host.call("mistrimulti_dg_new_day", S())
    assert dg(host)["run"] != quiet
    clean(world, "new day with a guest inside")
    print("PASS: the host's new day keeps the run a guest is already inside; an empty mine gets a new run")


def test_presence_during_room_changes():
    """In the game a guest's frames say active: false for a second after every room change (Boot's room settling), and the
    host refuses requests from frames like that. The mines' announcements made by the room-build hook travel in exactly
    those frames: leaving a floor for a side room, and arriving in a seal room."""
    # A guest takes the elevator straight into a seal room while the host mines on; the host leaves: the run lives on for
    # the guest, who later goes down and shares the next floor with the host.
    world = make_world(51, guests=1, jitter=20)
    host, g1 = nodes(world)
    far(world)
    go(world, 0, 2, ms=300)
    wait_live(world, (0,))
    run = dg(host)["run"]
    g1.mine.enter_mines()
    special_floor(world, 1, 4)
    world.run(3000)
    host.mine.leave_mines()
    world.run(12000)
    assert dg(host)["at"][1] is not None and dg(host)["at"][1]["sp"] is True, dg(host)["at"][1]
    assert dg(host)["run"] == run, "the run must not end under a guest inside a seal room"
    g1.mine.enter_floor(5)
    go(world, 0, 5, ms=300)
    wait_live(world, (0, 1), ms=8000)
    assert dg(g1)["my_run"] == run == dg(host)["my_run"]
    synced(world, (0, 1), "after the seal room")
    # Both go on to a side room of their own, stay there longer than an empty mine lives, and come back to the next floor.
    for slot in (0, 1):
        world.games[slot].node.mine.enter_floor(6, side=True)
    world.run(12000)
    assert dg(host)["run"] == run, "the run must not end under players in their side rooms"
    for slot in (0, 1):
        world.games[slot].node.mine.enter_floor(7)
    wait_live(world, (0, 1), ms=8000)
    synced(world, (0, 1), "after the side rooms")
    # The guest walks into a side room and leaves the mines from there; the host leaves too: the empty mine ends the run.
    g1.mine.enter_floor(8, side=True)
    world.run(3000)
    g1.mine.leave_mines()
    host.mine.leave_mines()
    world.run(4000)
    assert dg(host)["at"][1] is None, ("the host still thinks the guest is inside", dg(host)["at"][1])
    world.run(6000)
    assert dg(host)["run"] != run, "an empty mine ends the run"
    clean(world, "presence during room changes")
    print("PASS: a guest's presence in a seal room or a side room reaches the host during the room change, and so does its leaving")


def test_host_mines_switched_off():
    """After too many errors the mines code switches itself off (MISTRIMULTI_DG_ERRORS) so that the mines play as in the game.
    A guest whose host's mines are off must fall back to its own rules too, not wait for ever for a record (meanwhile its
    shared chests are refused) or keep monsters that only the host can let die."""
    world = make_world(52, guests=1, jitter=20)
    host, g1 = nodes(world)
    go(world, 0, 3, ms=300)
    go(world, 1, 3, ms=300)
    wait_live(world, (0, 1))
    dg(host)["errors"] = 40
    # A guest already live on the floor: its next hit finds out, and its monsters die by themselves again.
    k = key_of(pick_monsters(g1.mine)[0])
    g1.mine.strike(copy_of(world.games[1], k), 1)
    world.run(2000)
    assert dg(g1)["st"] == "off" and dg(g1)["f"] == -1, (dg(g1)["st"], dg(g1)["f"])
    mon = copy_of(world.games[1], k)
    g1.mine.strike(mon, 99)
    world.run(500)
    assert not mon.alive and g1.mine.kills == 1, "the guest's own copy dies as in the game"
    # A guest arriving on a floor: it stops asking, and the chest it presses opens for it.
    g1.mine.enter_floor(4)
    world.run(3000)
    assert dg(g1)["st"] == "off" and dg(g1)["f"] == -1, (dg(g1)["st"], dg(g1)["f"])
    chests = g1.mine.named("chest")
    assert chests, "the stub floor needs a chest"
    press(world.games[1], chests[0])
    world.run(3000)
    assert g1.mine.items.get("loot", 0) == 1, g1.mine.items
    assert dg(g1)["errors"] == 0
    print("PASS: a host whose mines switched themselves off leaves every guest's floor to the game's own rules")


# ---- monster projectiles and monsters born on the floor ---------------------------------------------------------------------------

def ghosts_of(game, sprite=None):
    return [g for g in game.node.mine.ghosts if g.alive and (sprite is None or g.sprite_index == sprite)]


def near(ghost, shot, tol):
    return abs(ghost.x - shot.x) + abs(ghost.y - shot.y) <= tol


FIRE = "spr_monster_flame_spirit_projectile_main"
SONIC = "spr_fx_monster_essence_bat_sonic_attack_main"


def test_projectiles_are_seen_by_everybody():
    world = make_world(51, guests=2, loss=0.05, dup=0.03, jitter=30)
    host, g1, g2 = nodes(world)
    far(world)
    floor_with(world, (0, 1, 2))
    world.run(1000)
    assert dg(host)["au"] == dg(g1)["au"] == 0
    # The authority's copy fires at its player, and a follower's copy (awake for the follower) fires at the follower: each
    # shot is real only where it was fired, and every other game on the floor draws it.
    a = host.mine.fire(100, 100, 1, 0.5, life=300)
    b = g1.mine.fire(200, 60, -1, 1, life=300, sprite=SONIC)
    worst = 0
    for _ in range(12):
        world.run(100)
        for slot, shot, sprite in ((1, a, FIRE), (2, a, FIRE), (0, b, SONIC), (2, b, SONIC)):
            gs = ghosts_of(world.games[slot], sprite)
            if len(gs) == 1:
                worst = max(worst, abs(gs[0].x - shot.x) + abs(gs[0].y - shot.y))
    for slot, shot, sprite in ((1, a, FIRE), (2, a, FIRE), (0, b, SONIC), (2, b, SONIC)):
        gs = ghosts_of(world.games[slot], sprite)
        assert len(gs) == 1, (slot, sprite, [(g.x, g.y, g.sprite_index) for g in world.games[slot].node.mine.ghosts])
    assert worst <= 30, "the ghosts stay on the projectiles' track, about 0.1 s behind like the monsters (%d px at worst)" % worst
    assert not ghosts_of(world.games[0], FIRE) and not ghosts_of(world.games[1], SONIC), "nobody draws a ghost of its own shot"
    assert len(ghosts_of(world.games[1])) == 1
    # A projectile that ends (hit, burnt out) disappears everywhere within a few samples.
    a["life"] = 0
    world.run(250)
    assert not ghosts_of(world.games[1], FIRE) and not ghosts_of(world.games[2], FIRE)
    assert len(ghosts_of(world.games[0], SONIC)) == 1, "the other shot flies on"
    # A follower that leaves the floor takes its projectiles with it; a sprite that is not a monster's is never sent.
    g1.mine.fire(220, 220, 0, 0, life=900, sprite="spr_player_sword_main")
    world.run(400)
    assert not [g for g in world.games[0].node.mine.ghosts if g.sprite_index == "spr_player_sword_main"]
    g1.mine.leave_mines()
    world.run(800)
    assert not ghosts_of(world.games[0]) and not ghosts_of(world.games[2]), "the ghosts of a game that left are gone"
    # A volley larger than a frame: at most 16 a frame, inside the frame limit, and never more ghosts than that per game.
    for i in range(30):
        host.mine.fire(50 + i, 150, 0.5, 0, life=300)
    world.run(600)
    assert len(g2.rt["peers"][0]["dm"]["p"]) <= 16
    assert 0 < len(ghosts_of(world.games[2])) <= 16
    assert max(g.max_frame for g in world.games.values()) < 16384
    clean(world, "projectiles")
    print("PASS: monster projectiles are drawn by every game on the floor and follow their track; only the firing game's are real")


def test_hostile_projectile_streams():
    world = make_world(52, guests=1, jitter=20)
    host, g1 = nodes(world)
    far(world)
    floor_with(world, (0, 1))
    world.run(800)
    key = dg(g1)["key"]
    host_frame = g1.rt["peers"][0]
    good = [5, 100, 100, 0, 0]
    names = ["spr_monster_spirit_main"]

    def forge(dm):
        g1.rt["peers"][0] = g1.data({"v": 2, "id": 0, "active": True, "room": "x", "dm": dm})
        dg(g1)["pseen"][0] = -1
        g1.call("mistrimulti_dg_shots_read", g1.rt, dg(g1))

    bad_entries = [None, 5, "x", [], good[:-1], good + [0], [0] + good[1:], [1.5] + good[1:], [5, -1, 100, 0, 0],
                   [5, 100, 10 ** 9, 0, 0], [5, 100, 100, 360, 0], [5, 100, 100, 0, 1], [5, 100, 100, 0, -1], ["a"] * 5]
    for entry in bad_entries:
        forge({"t": 1, "k": key, "q": 7, "p": [entry], "pn": names})
        assert not g1.mine.ghosts, entry
    bad_frames = [{"t": 1, "k": key, "q": 7, "p": [good], "pn": ["spr_player_hair_main"]},     # not a monster's sprite
                  {"t": 1, "k": key, "q": 7, "p": [good], "pn": ["spr_monster_nope"]},         # no such sprite
                  {"t": 1, "k": key, "q": 7, "p": [good], "pn": [5]},
                  {"t": 1, "k": key, "q": 7, "p": [good], "pn": ["spr_monster_" + "x" * 80 + "_main"]},
                  {"t": 1, "k": key, "q": 7, "p": [good] * 17, "pn": names},
                  {"t": 1, "k": key, "q": 7, "p": [good], "pn": names * 9},
                  {"t": 1, "k": key, "q": 7, "p": "no", "pn": names},
                  {"t": 1, "k": key, "q": 7, "p": [good], "pn": "no"},
                  {"t": 1, "k": key, "p": [good], "pn": names},
                  {"t": 1, "k": key, "q": 1.5, "p": [good], "pn": names},
                  {"t": 1, "k": "other", "q": 7, "p": [good], "pn": names}, "x", 5]
    for dm in bad_frames:
        forge(dm)
        assert not g1.mine.ghosts, dm
    forge({"t": 1, "k": key, "q": 7, "p": [good], "pn": names})
    assert len(g1.mine.ghosts) == 1, "the same frame, well formed, is drawn"
    g1.rt["peers"][0] = host_frame
    world.run(800)
    assert not g1.mine.ghosts, "a ghost its owner does not list is dropped"
    clean(world, "hostile projectiles")
    print("PASS: forged projectile entries, names and frames draw nothing and raise no errors")


def test_projectile_failures_stay_contained():
    world = make_world(55, guests=1, loss=0.05, jitter=20)
    host, g1 = nodes(world)
    far(world)
    floor_with(world, (0, 1))
    world.run(800)
    calls = []

    def broken():
        calls.append(1)
        raise gml.GmlError("no such object")
    # The engine call behind the projectiles fails in g1 (an object the game does not have, a sprite with no name...).
    g1.interp.functions["mistrimulti_dg_projectile_list"] = broken
    host.mine.fire(100, 100, 1, 0, life=600)
    world.run(3000)
    assert dg(g1)["perr"] == 3 and len(calls) == 3, "three failures switch the projectiles off, and only them"
    assert dg(g1)["errors"] == 0 and dg(g1)["st"] == "live"
    assert not g1.mine.ghosts, "its ghosts went with them"
    # The rest of the floor works on: a kill is still once.
    drops = total(world, "drops")
    k = key_of(pick_monsters(host.mine)[0])
    g1.mine.strike(copy_of(world.games[1], k), 99)
    world.run(2500)
    assert total(world, "drops") - drops == 1 and copy_of(world.games[0], k) is None and copy_of(world.games[1], k) is None
    clean(world, "projectile failures")
    print("PASS: a failing projectile call switches off the projectiles only; kills and the rest of the floor go on")


def children(game):
    return sorted(key_of(m) for m in game.node.mine.monsters if m.alive and m.monster_id == MON_ID["sapling"])


def test_monsters_born_on_the_floor_are_shared():
    world = make_world(53, guests=2, loss=0.08, dup=0.05, jitter=40)
    host, g1, g2 = nodes(world)
    far(world)
    floor_with(world, (0, 1))
    world.run(800)
    k = key_of(pick_monsters(host.mine)[0])
    for n in (host, g1, g2):
        n.mine.split[k] = 3
    scores = [n.mine.runner["ladder_score"] for n in (host, g1)]
    drops = total(world, "drops")
    # A follower kills a sap: its copy splits (only the killer's copy reaches that state); the children reach every game.
    g1.mine.strike(copy_of(world.games[1], k), 99)
    world.run(3000)
    kids = children(world.games[1])
    assert len(kids) == 3 and len(set(kids)) == 3, ("three children with keys of their own", kids)
    assert children(world.games[0]) == kids, (children(world.games[0]), kids)
    fl = dg(host)["floors"][dg(host)["key"]]
    assert sorted(len(fl["mons"]["%d,%d" % c]) for c in kids) == [5, 5, 5], "the record holds them as children"
    assert [n.mine.runner["ladder_score"] for n in (host, g1)] == [scores[0] + MONSTER_POINTS, scores[1] + MONSTER_POINTS]
    # A game that arrives later gets them from the record; they move with the authority like the others.
    floor_with(world, (2,))
    world.run(1000)
    assert children(world.games[2]) == kids
    host.mine.wander = True
    world.run(2500)
    assert spread(world, 0, 1) < 10 and spread(world, 0, 2) < 10
    # Each child dies once, to one killer, and (as the game removes them) scores nothing for the ladder anywhere.
    scores = [n.mine.runner["ladder_score"] for n in (host, g1, g2)]
    c1, c2, c3 = kids
    g1.mine.strike(copy_of(world.games[1], c1), 99)
    g2.mine.strike(copy_of(world.games[2], c1), 99)
    host.mine.strike(copy_of(world.games[0], c2), 99)
    g2.mine.strike(copy_of(world.games[2], c3), 99)
    world.run(3500)
    for slot in (0, 1, 2):
        assert children(world.games[slot]) == [], (slot, children(world.games[slot]))
    assert total(world, "drops") - drops == 1 + 3, "the sap and each child pay once"
    assert [n.mine.runner["ladder_score"] for n in (host, g1, g2)] == scores
    synced(world, (0, 1, 2), "after the children")
    # The host kills a sap (its own request takes the host's local path): the same, for everybody.
    k2 = key_of(pick_monsters(host.mine)[0])
    for n in (host, g1, g2):
        n.mine.split[k2] = 2
    scores = [n.mine.runner["ladder_score"] for n in (host, g1, g2)]
    host.mine.strike(copy_of(world.games[0], k2), 99)
    world.run(3000)
    kids2 = children(world.games[0])
    assert len(set(kids2)) == 2 and children(world.games[1]) == kids2 and children(world.games[2]) == kids2, kids2
    assert [n.mine.runner["ladder_score"] for n in (host, g1, g2)] == [v + MONSTER_POINTS for v in scores]
    synced(world, (0, 1, 2), "after the host's sap")
    # Hostile births: unknown species, out of range, fractional, a place already taken.
    run = dg(host)["run"]
    taken = "%d,%d" % key_of(pick_monsters(host.mine)[0])
    tx, ty = (int(v) for v in taken.split(","))
    for data in ({"o": "add", "run": run, "f": 3, "x": 10, "y": 10, "n": "dragon", "hp": 3},
                 {"o": "add", "run": run, "f": 3, "x": -1, "y": 10, "n": "sapling", "hp": 3},
                 {"o": "add", "run": run, "f": 3, "x": 10, "y": 10, "n": "sapling", "hp": 0},
                 {"o": "add", "run": run, "f": 3, "x": 10.5, "y": 10, "n": "sapling", "hp": 3},
                 {"o": "add", "run": run, "f": 3, "x": 10, "y": 10, "n": "sapling", "hp": 10 ** 7},
                 {"o": "add", "run": run, "f": 3, "x": tx, "y": ty, "n": "sapling", "hp": 3},
                 {"o": "add", "run": run, "f": 3, "x": k[0], "y": k[1], "n": "sapling", "hp": 3},     # the dead sap's place
                 {"o": "add", "run": run, "f": 3, "x": 10, "y": 10, "n": ["sapling"], "hp": 3}):
        res = host.call("mistrimulti_dg_request", 1, data, S())
        assert res["ok"] is False, (data, res)
    clean(world, "children")
    print("PASS: monsters born on the floor (the sap's children) reach every game and the record, follow the authority, die once")


def test_children_survive_a_host_restart():
    world = make_world(54, guests=2, jitter=20)
    host, g1, g2 = nodes(world)
    far(world)
    floor_with(world, (1, 2))
    world.run(800)
    k = key_of(pick_monsters(g1.mine)[0])
    for n in (g1, g2):
        n.mine.split[k] = 2
    g2.mine.strike(copy_of(world.games[2], k), 99)
    world.run(2500)
    kids = children(world.games[1])
    assert len(kids) == 2 and children(world.games[2]) == kids
    scores = [n.mine.runner["ladder_score"] for n in (g1, g2)]
    # The host restarts: a guest re-founds the floor from its room, children included (as children).
    world.start(0)
    game = world.games[0]
    game.feature = Driver(game)
    game.node.mine.rng = random.Random(4243)
    world.run(9000)
    for slot in (1, 2):
        assert dg(world.games[slot].node)["st"] == "live"
    assert children(world.games[1]) == kids and children(world.games[2]) == kids
    go(world, 0, 3, ms=500)
    wait_live(world, (0,))
    assert children(world.games[0]) == kids
    scores.append(world.games[0].node.mine.runner["ladder_score"])
    g1.mine.strike(copy_of(world.games[1], kids[0]), 99)
    world.run(2500)
    for slot in (0, 1, 2):
        assert children(world.games[slot]) == kids[1:], (slot, children(world.games[slot]))
    assert [n.mine.runner["ladder_score"] for n in (g1, g2, world.games[0].node)] == scores
    clean(world, "children after a restart")
    print("PASS: children are re-founded as children by a restarted host's floor and still die once with no ladder score")


def test_lost_host_unshares_the_floor_in_the_real_tick():
    """MistriMultiBoot.gml runs mistrimulti_dungeon_tick only while the game takes part in the world (mistrimulti_local_active),
    and MistriMultiPlayerSync.gml pauses a guest's record session (player_ready false) as soon as its helper expired the host.
    The floor must still stop being shared after the grace period then: otherwise a guest whose connection dropped mid-fight
    cannot kill a monster for the 20 s until it is sent to the title, while the monsters keep hitting it."""
    world = make_world(24, guests=1)
    host, g1 = nodes(world)
    for slot in (0, 1):
        go(world, slot, 3, ms=300)
    wait_live(world, (0, 1))
    game = world.games[1]

    def boot_tick(now):
        node = game.node
        if node.rt["mask"] & 1 == 0:
            node.rt["player_ready"] = False        # mistrimulti_player_data_tick: the host is gone
        if node.rt.get("player_ready", True):     # mistrimulti_local_active: the feature ticks
            node.call("mistrimulti_dungeon_tick")
        node.mine.frame()
        node.mine.move_shots()
        node.call("mistrimulti_dungeon_step")      # every game frame, active or not

    game.feature.tick = boot_tick
    world.net.partition(0, 1)
    world.run(19000)
    assert g1.rt["mask"] & 1 == 0, "the guest's helper expired the host"
    assert dg(g1)["st"] == "off" and dg(g1)["f"] == -1, ("the floor is still shared without a host", dg(g1)["st"], dg(g1)["f"])
    if g1.mine.monsters:
        mon = next(m for m in g1.mine.monsters if m.alive)
        g1.mine.strike(mon, 99)
        g1.mine.frame()
        assert not mon.alive, "a monster dies by the game's own rules again"
    print("PASS: a guest that lost its host mid-floor plays the floor on the game's own rules after the grace, with the real tick gating")


def test_floor_shared_again_after_an_outage():
    """A guest whose connection drops for longer than the 5 s grace plays its floor on the game's own rules (the test above).
    Its game waits 20 s before it sends the player to the title (MistriMultiGuestSave.gml MISTRIMULTI_GUESTSAVE_GRACE_LOST),
    and a connection back within them resumes the same session. The floor stayed the guest's own until the next floor then:
    the players no longer saw each other there, and every monster, rock and chest on it could be taken once on each side."""
    world = make_world(24, guests=1)
    host, g1 = nodes(world)
    for slot in (0, 1):
        go(world, slot, 3, ms=300)
    wait_live(world, (0, 1))
    game = world.games[1]

    def boot_tick(now):
        node = game.node
        node.rt["player_ready"] = node.rt["mask"] & 1 != 0     # paused while the host is gone, resumed when it is back
        if node.rt["player_ready"]:
            node.call("mistrimulti_dungeon_tick")
        node.mine.frame()
        node.mine.move_shots()
        node.call("mistrimulti_dungeon_step")

    game.feature.tick = boot_tick
    world.net.partition(0, 1)
    world.run(17000)                                     # the helper expires the host (10 s here), then the 5 s grace
    assert dg(g1)["st"] == "off" and dg(g1)["f"] == -1, (dg(g1)["st"], dg(g1)["f"])
    world.net.partition(0, 1, on=False)
    world.run(6000)
    assert dg(g1)["st"] == "live" and dg(g1)["f"] == 3, ("the floor is shared again", dg(g1)["st"], dg(g1)["f"])
    assert host.mine.room_key() == g1.mine.room_key(), "the players meet on the floor again"
    synced(world, (0, 1), "after the outage")
    k = key_of(pick_monsters(g1.mine)[0])
    drops = total(world, "drops")
    g1.mine.strike(copy_of(world.games[1], k), 99)
    world.run(2500)
    assert copy_of(world.games[0], k) is None and copy_of(world.games[1], k) is None and total(world, "drops") - drops == 1
    clean(world, "outage")
    # Alone in the mines: the host forgot the guest and ended the empty run meanwhile; nobody has used the new one, so the host
    # takes the guest's run back, the guest founds its floor again, and the host meets it there.
    world = make_world(25, guests=1)
    host, g1 = nodes(world)
    go(world, 1, 3, ms=300)
    wait_live(world, (1,))
    run = dg(g1)["my_run"]
    game = world.games[1]
    game.feature.tick = boot_tick
    world.net.partition(0, 1)
    world.run(17000)
    assert dg(host)["run"] != run and dg(g1)["st"] == "off"
    world.net.partition(0, 1, on=False)
    world.run(6000)
    assert dg(g1)["st"] == "live" and dg(host)["run"] == run, (dg(g1)["st"], dg(host)["run"], run)
    go(world, 0, 3, ms=300)
    wait_live(world, (0, 1))
    synced(world, (0, 1), "the guest's run taken back")
    clean(world, "outage alone")
    print("PASS: a guest whose host comes back within the 20 s takes its floor up again: shared, met, exactly once")


def paused_while_lost(game):
    """Boot's tick for a guest: the features tick only while its record session runs, which pauses while the host is lost."""
    def boot_tick(now):
        node = game.node
        node.rt["player_ready"] = node.rt["mask"] & 1 != 0
        if node.rt["player_ready"]:
            node.call("mistrimulti_dungeon_tick")
        node.mine.frame()
        node.mine.move_shots()
        node.call("mistrimulti_dungeon_step")
    return boot_tick


def at(mine, name, cell):
    return [n for n in mine.named(name) if (n["top_left_x"], n["top_left_y"]) == cell]


def cell_of(node):
    return node["top_left_x"], node["top_left_y"]


def test_what_a_guest_took_alone_in_an_outage_pays_once():
    """A guest cut off for longer than the grace plays its floor by the game's own rules: what it mines, picks, digs, opens and
    kills pays there and then, and the host hears nothing of it. When the floor is taken up again, the record still holds all of
    it: it must not be built or spawned again in the guest's room (a second yield, on every floor, for anyone who pulls the
    cable), and the host and the others must lose it too, so that nobody takes it a second time."""
    world = make_world(24, guests=2, loss=0.05, jitter=30)
    host, g1, g2 = nodes(world)
    for slot in (0, 1, 2):
        go(world, slot, 3, ms=300)
    wait_live(world, (0, 1, 2))
    game = world.games[1]
    game.feature.tick = paused_while_lost(game)
    rock, herb, dig, chest = (cell_of(g1.mine.named(k)[0]) for k in ("rock", "herb", "dig_site", "chest"))
    slain = key_of(pick_monsters(g1.mine)[0])
    drops = total(world, "drops")
    world.net.partition(0, 1)
    world.net.partition(1, 2)
    world.run(17000)
    assert dg(g1)["st"] == "off" and dg(g1)["back"] == 3, (dg(g1)["st"], dg(g1)["back"])
    for _ in range(2):
        swing(game, "pickaxe", [rock])
    press(game, at(g1.mine, "herb", herb)[0])
    swing(game, "shovel", [dig])
    press(game, chest_at(game, *chest))
    g1.mine.strike(copy_of(game, slain), 99)
    world.run(3000)
    assert g1.mine.items == {"rock_item": 1, "herb_item": 1, "artifact": 1, "loot": 1}, g1.mine.items
    assert copy_of(game, slain) is None and total(world, "drops") - drops == 1
    world.net.partition(0, 1, on=False)
    world.net.partition(1, 2, on=False)
    world.run(6000)
    assert dg(g1)["st"] == "live" and dg(g1)["f"] == 3, (dg(g1)["st"], dg(g1)["f"])
    world.run(3000)
    for slot in (1, 0, 2):
        mine = world.games[slot].node.mine
        assert not at(mine, "rock", rock) and not at(mine, "herb", herb) and not at(mine, "dig_site", dig), (slot, "built again")
        assert copy_of(world.games[slot], slain) is None, (slot, "spawned again")
        assert chest_at(world.games[slot], *chest)["is_open"], slot
    fl = dg(host)["floors"][dg(host)["key"]]
    for cell in (rock, herb, dig):
        assert "%d,%d" % cell not in fl["nodes"], cell
    assert "%d,%d" % slain not in fl["mons"] and fl["nodes"]["%d,%d" % chest][4] == 1
    assert len({n.mine.runner["ladder_score"] for n in (host, g1, g2)}) == 1, "what went counts towards the ladder everywhere"
    # nobody takes any of it a second time
    for slot in (1, 0, 2):
        g = world.games[slot]
        for _ in range(2):
            swing(g, "pickaxe", [rock])
            next_swing(world, g)
        swing(g, "shovel", [dig])
        press(g, chest_at(g, *chest))
        world.run(3000)
    got = {k: sum(n.mine.items.get(k, 0) for n in (host, g1, g2)) for k in ("rock_item", "herb_item", "artifact", "loot")}
    assert got == {"rock_item": 1, "herb_item": 1, "artifact": 1, "loot": 1}, got
    assert total(world, "drops") - drops == 1
    synced(world, (0, 1, 2), "after the outage")
    # the floor is shared as before: a kill resolves once
    k = key_of(pick_monsters(g1.mine)[0])
    g1.mine.strike(copy_of(game, k), 99)
    world.run(2500)
    assert all(copy_of(world.games[s], k) is None for s in (0, 1, 2)) and total(world, "drops") - drops == 2
    clean(world, "taken alone in an outage")
    print("PASS: what a guest took alone during an outage is reported when its floor is taken up again: it pays once")


def test_a_floor_taken_up_again_is_held():
    """When the host is back after an outage, the guest's room is the one it played alone until the record arrives: the rock and
    the monster the host took meanwhile are still there. The floor is held as after any arrival (MISTRIMULTI_DG_HOLD), or they
    pay a second time to the guest before the record removes them."""
    world = make_world(24, guests=1)
    host, g1 = nodes(world)
    for slot in (0, 1):
        go(world, slot, 3, ms=300)
    wait_live(world, (0, 1))
    game = world.games[1]
    game.feature.tick = paused_while_lost(game)
    rock = cell_of(host.mine.named("rock")[0])
    k = key_of(pick_monsters(host.mine)[0])
    drops = total(world, "drops")
    world.net.partition(0, 1)
    world.run(1000)
    for _ in range(2):
        swing(world.games[0], "pickaxe", [rock])
        next_swing(world, world.games[0])
    host.mine.strike(copy_of(world.games[0], k), 99)
    world.run(13000)
    assert host.mine.items.get("rock_item") == 1 and copy_of(world.games[0], k) is None
    assert dg(g1)["st"] == "off" and at(g1.mine, "rock", rock) and copy_of(game, k) is not None
    world.net.partition(0, 1, on=False)
    for _ in range(600):
        if dg(g1)["f"] >= 0:
            break
        world.run(10)
    assert dg(g1)["f"] == 3 and dg(g1)["st"] != "live", (dg(g1)["f"], dg(g1)["st"])
    for _ in range(2):
        swing(game, "pickaxe", [rock])
    g1.mine.strike(copy_of(game, k), 99)
    wait_live(world, (0, 1))
    world.run(3000)
    assert sum(n.mine.items.get("rock_item", 0) for n in (host, g1)) == 1, [n.mine.items for n in (host, g1)]
    assert total(world, "drops") - drops == 1, total(world, "drops") - drops
    assert not at(g1.mine, "rock", rock) and copy_of(game, k) is None
    synced(world, (0, 1), "held after the outage")
    clean(world, "held after the outage")
    print("PASS: a floor taken up again after an outage is held until its record is back")


TESTS = [test_same_floor, test_results_during_a_join, test_seed_matters, test_two_players_one_enemy, test_poison_and_late_hit,
         test_last_health_point, test_species_own_damage, test_nodes, test_chest_opened_by_one_player_pays_out, test_slashed_chest_is_claimed, test_chest_opened_before_the_floor_is_live, test_monsters_and_rocks_before_the_floor_is_live, test_a_frozen_host_releases_the_hold, test_projectiles_swatted_while_held, test_arena_reward_chest_is_left_alone, test_ladder,
         test_big_floor_and_simultaneous_entry, test_join_during_changes, test_ladder_position_and_hostile_hits,
         test_floors_apart, test_leave_and_rejoin, test_host_away, test_host_restart, test_unshared_floors, test_an_upload_the_host_forgot_starts_over, test_different_rooms_are_not_shared, test_hostile_input,
         test_loss_matrix, test_followers_move_with_the_authority, test_authority_election, test_follower_keeps_local_threats,
         test_stream_budget_and_rotation, test_silent_authority_and_hostile_streams, test_kills_while_following,
         test_arena_floor_is_shared, test_arena_reward_once_a_day, test_special_rooms_keep_the_run, test_side_room_keeps_the_run,
         test_special_room_after_host_restart, test_new_day_keeps_the_run_of_a_guest_inside, test_presence_during_room_changes, test_host_mines_switched_off,
         test_projectiles_are_seen_by_everybody, test_hostile_projectile_streams, test_projectile_failures_stay_contained,
         test_monsters_born_on_the_floor_are_shared,
         test_children_survive_a_host_restart, test_lost_host_unshares_the_floor_in_the_real_tick,
         test_floor_shared_again_after_an_outage, test_what_a_guest_took_alone_in_an_outage_pays_once, test_a_floor_taken_up_again_is_held]

if __name__ == "__main__":
    wanted = sys.argv[1:]
    for test in TESTS:
        if not wanted or test.__name__ in wanted:
            test()
