# The game keeps an animal, a barn or a toy for a moment (bell, barn choice, treat talk, cutscene, toy) while a friend changes it
import os
import sys
sys.path.insert(0, os.path.join(os.environ["BASE"], "tests")) if "BASE" in os.environ else None
import gml_subset as gml
from ranch_fake import G, SMALL, LARGE, CHICKEN, COW, FARM, O_LAMP, ITEM_LAMP, ITEM_EGG, ITEM_MILK
from test_ranch import make_world, fakes, settle, make_list_of, object_at, hold, use_item, assert_same_animals

PLAN = {"buildings": [(72, 52, 11, LARGE, 4), (100, 52, 12, SMALL, 4), (120, 52, 13, SMALL, 2)],
        "animals": [(1001, COW, "spotted", 0, "Bessie", 11), (2001, CHICKEN, "white", 0, "Clucky", 12),
                    (2002, CHICKEN, "brown", 1, "Peep", 12), (2003, CHICKEN, "white", 1, "Dot", 12),
                    (3001, CHICKEN, "white", 1, "Nugget", 13)], "daycare": [(2009, CHICKEN, "white", 1, "Lodger")], "gold": 1000}
C12, C13 = "100:52", "120:52"
LINK = G(Wait=0, Ease=1, Function=2, Timer=3, Await=4)
USING_TOY = 6
N = ["host", "guest 1", "guest 2"]


class Crash(Exception):
    pass


class Renderer(G):                            # an instance variable of a destroyed instance can not be read or set
    def touch(self):
        if not self.alive:
            raise Crash("UsingToy: toy.renderer is destroyed")


def equip(f):
    b = f.node.interp.builtins
    f.instances = {"obj_farm_bell": [], "obj_player_animal": [], "obj_pet": []}
    f.mist = G(previously_held_animal=None, is_running=lambda: False)
    b.update({k: k for k in f.instances})
    b.update(LinkId=LINK, AnimalState=G(Idle=0, Wander=1, UsingToy=USING_TOY), PetState=G(Idle=0, Wander=1, UsingToy=USING_TOY),
             stop_animal_toy_sfx=lambda node: None, MIST=f.mist, instance_number=lambda o: len(f.instances.get(o, [])))
    find = b["instance_find"]
    b["instance_find"] = lambda o, n: f.instances[o][int(n)] if o in f.instances else find(o, n)
    b["Menu"].update(FarmBuildingSelection=23)
    b["ANCHOR"].get_menu = lambda kind: next((m for m in f.menus.data if m.type == kind), None)

    def destroy(i):
        if isinstance(i, dict) and "me" in i:
            if i.fsm.state == USING_TOY:
                stop_toy(i)
            i.me.instance = None              # par_animal cleanup
            f.instances["obj_player_animal"].remove(i)
    b["instance_destroy"] = destroy
    erase = f.erase

    def erase_too(grid, i):
        node = grid.node_parent[int(i)]
        done = erase(grid, i)
        if node is not None and isinstance(node.renderer, dict):
            node.renderer.alive = False       # erase_object_renderer
        return done
    f.erase = b["erase_object_node"] = erase_too
    b["animals_using_toy"] = lambda node: sum(1 for i in f.instances["obj_player_animal"] + f.instances["obj_pet"]
                                             if i.fsm.state == USING_TOY and i.fsm.toy is node)


def world(seed, plan=PLAN):
    w = make_world(seed, guests=2, plan=plan)
    for f in fakes(w):
        equip(f)
    settle(w, 3000)
    return w


def barn(f, at):
    return next(b for b in f.buildings if f"{b.top_left_x}:{b.top_left_y}" == at)


def away(f, idx, how):                        # sold, sent to the daycare or moved by this player's game
    a = f.find_animal(idx)
    a.stable.deregister(a)
    if how == "sell":
        f.gold += a.sell_value()
    elif how == "daycare":
        f.daycare.append(a)
    else:
        barn(f, C13).stable.register(a)


# Bell: obj_farm_bell.gml send_out_the_animals and Chain.gml run_chain

def let_out(f, at):
    animals = barn(f, at).stable.animals()
    links = gml.GArray()

    def add(**link):
        links.append(G(type=LINK.Wait))
        links.append(G(**link))

    def out(a):
        if a.instance is None:
            if a.stable is None:
                raise Crash("bell: animal.stable.building, animal.stable is undefined")
            a.stable.building
            a.instance = G(me=a, fsm=G(state=1))
            f.instances["obj_player_animal"].append(a.instance)
    add(type=LINK.Timer, frames=30)
    for a in animals.data:
        add(type=LINK.Function, func=out, args=gml.GArray([a]))
        add(type=LINK.Timer, frames=120)
    bell = G(chain=G(links=links, running=True))
    f.instances["obj_farm_bell"].append(bell)
    return bell


def step_chain(chain):
    j = 0
    while j < len(chain.links):
        link, done = chain.links[j], False
        if link.type == LINK.Wait:
            if j != 0:
                break
            done = True
        elif link.type == LINK.Function:
            link.func(*link.args)
            done = True
        elif link.type == LINK.Timer:
            link.frames -= 1
            done = link.frames == -1
        if done:
            chain.links.pop(j)
        else:
            j += 1
    return len(chain.links) == 0


def bell(who, by, how):
    w = world(5)
    fs = fakes(w)
    ring = let_out(fs[who], C12)
    if how:
        away(fs[by], 2003, how)
    settle(w, 3000)
    for _ in range(1000):
        if step_chain(ring.chain):
            break
    else:
        raise Crash("the bell never ends")
    fs[who].instances["obj_farm_bell"].clear()
    names = sorted(i.me.name for i in fs[who].instances["obj_player_animal"])
    if names not in ([["Clucky", "Dot", "Peep"]] if how == "" else [["Clucky", "Peep"]] if how != "move" else [["Clucky", "Peep"], ["Clucky", "Dot", "Peep"]]):
        raise Crash(f"outside are {names}")
    settle(w, 6000)
    assert_same_animals(w, "after the bell")
    return "outside: " + ", ".join(names)


# Last free stall: FarmBuildingSelectionMenu.gml (checked when shown), AdoptionMenu.gml / DaycareMenu.gml / AnimalMenu.gml end callback

def last_stall(how):
    w = world(6)
    fs = fakes(w)
    host, guest = fs[0], fs[1]
    menu = G(type=23)
    host.menus.push(menu)                     # the host looks at the coop with one free stall: the button is unlocked
    assert barn(host, C13).stable.availability() == 1
    gold = guest.gold
    if how == "adopt":
        guest.node.call("mistrimulti_ranch_adopt_wrapper", barn(guest, C13).dyn_index, CHICKEN, 1, "white", 200, "Fluff")
    elif how == "move":
        away(guest, 2001, "move")
    else:
        lodger = guest.find_animal(2009, True)
        barn(guest, C13).stable.register(lodger)
        guest.daycare.remove(lodger)
    settle(w, 4000)
    baby = host.make_animal(CHICKEN, "white", 1)
    baby.idx, baby.name = 7001, "Hostie"
    try:
        barn(host, C13).stable.register(baby)
    except gml.GmlError as e:
        raise Crash(f"host's choice: {e}")
    host.menus.data.remove(menu)
    settle(w, 8000)
    assert_same_animals(w, "after the choice")
    if how == "adopt" and guest.gold != gold:
        raise Crash(f"the guest paid {gold - guest.gold} for nothing")
    return f"guest: {guest.notes}"


# Treat: obj_player_animal.gml:206-216 (answer), Stable.gml:253-284 (night), :69-80 (deregister), AnimalUtils.gml roll_animal_breeding

def treat(by, how):
    w = world(7)
    fs = fakes(w)
    host = fs[0]
    peep, clucky = host.find_animal(2002), host.find_animal(2001)
    clucky.ate_breeding_treat = True          # had a treat earlier: chosen as partner when the talk starts
    settle(w, 3000)
    away(fs[by], 2001, how)
    settle(w, 3000)
    peep.ate_breeding_treat = True            # "yes"
    peep.breeding_with, clucky.breeding_with = clucky.idx, peep.idx
    settle(w, 3000)
    for f in fs:
        night(f)
    assert_same_animals(w, "after the treat")
    if peep.ate_breeding_treat is not True:
        raise Crash("the treat is lost")
    return "the night passes, the treat still counts"


def night(f):
    for b in f.buildings:
        stalls = [a for a in b.stable.stalls.data if a is not None]
        for a in stalls:
            if a.sex == 1 and a.ate_breeding_treat and a.breeding_with is not None and not any(m.idx == a.breeding_with for m in stalls):
                raise Crash("the night: roll_animal_breeding(female.kind, female, male), male is undefined")


def pair_kept():
    w = world(8)
    fs = fakes(w)
    a, b = fs[0].find_animal(2001), fs[0].find_animal(2002)
    a.ate_breeding_treat = b.ate_breeding_treat = True
    a.breeding_with, b.breeding_with = 2002, 2001
    settle(w, 6000)
    for f in fs:
        if (f.find_animal(2001).breeding_with, f.find_animal(2002).breeding_with) != (2002, 2001):
            raise Crash("a good pair was called off")
    return "still a pair in every game"


# Products of a removed barn

def products():
    w = world(9, {**PLAN, "animals": PLAN["animals"][:4]})
    fs = fakes(w)
    host = fs[0]
    node = barn(host, C13)
    host.node.hook("mistrimulti_ranch_product_drops", G(normal_products=make_list_of([ITEM_EGG, ITEM_EGG]),
                   golden_products=make_list_of([ITEM_MILK])), G(stable=node.stable))
    settle(w, 3000)
    host.erase_by_parent(host.grids[FARM], node)
    settle(w, 5000)
    got = [(f.items.get(ITEM_EGG, 0), f.items.get(ITEM_MILK, 0)) for f in fs]
    if got != [(2, 1), (0, 0), (0, 0)]:
        raise Crash(f"eggs and milk of the removed barn: {got}")
    settle(w, 5000)
    assert [(f.items.get(ITEM_EGG, 0), f.items.get(ITEM_MILK, 0)) for f in fs] == got
    return f"eggs and milk: {got}"


# Toy: obj_player_animal.gml:807-893 (UsingToy), StateMachine.gml change_state_instant

def stop_toy(i):
    i.fsm.toy.animal_count -= 1
    if i.fsm.toy.animal_count <= 0:
        i.fsm.toy.renderer.touch()


def toy(who, by, pet=False):
    w = world(10)
    fs = fakes(w)
    for f in fs:
        f.node_protos()[O_LAMP].animal_toy = G()
    hold(fs[0], ITEM_LAMP, 1)
    use_item(fs[0].node, ITEM_LAMP, 30, 30)
    fs[0].grids[FARM].write_node(30, 30, O_LAMP, 0)
    settle(w, 4000)
    a = fs[who]
    grid = a.grids[FARM]
    node = grid.node_parent[grid.try_node_index_for_cell(30, 30)]
    node.renderer, node.animal_count = Renderer(alive=True, y=240), 1
    me = a.pet_state if pet else a.find_animal(2001)
    i = G(me=me)

    def change(state):
        stop_toy(i)
        i.fsm.state = int(state)
    i.fsm = G(state=USING_TOY, toy=node, current_state_id=lambda: i.fsm.state, current_state=lambda: i.fsm, change_state_instant=change)
    me.instance = i
    a.instances["obj_pet" if pet else "obj_player_animal"].append(i)
    if by == 0:
        g = fs[0].grids[FARM]
        fs[0].erase(g, g.try_node_index_for_cell(30, 30))
    else:
        fs[by].node.call("mistrimulti_event_request", "ranch_act",
                         {"a": "pick", "l": FARM, "x": 30, "y": 30, "o": O_LAMP, "tx": 30, "ty": 30, "rg": 0})
    settle(w, 5000)
    if i.fsm.state == USING_TOY:
        i.fsm.toy.renderer.touch()            # step: toy.renderer.image_speed = 1
    where = [object_at(f, 30, 30) for f in fs]
    if by == 0 and any(where):
        raise Crash(f"the toy is still there: {where}")
    return f"toy in each game: {where}"


# Cutscene: Mist.gml:387-394 (start), :930 and :1096 (end), obj_ari.gml summon_held_animal

def cutscene(who, by, how):
    w = world(11)
    fs = fakes(w)
    a = fs[who]
    a.mist.previously_held_animal, a.ari.held_animal_id = 2003, None
    away(fs[by], 2003, how)
    settle(w, 4000)
    a.ari.held_animal_id, a.mist.previously_held_animal = a.mist.previously_held_animal, None
    if a.ari.held_animal_id is None:
        return "hands free"
    animal = a.find_animal(a.ari.held_animal_id)
    if animal is None:
        raise Crash("after the cutscene: summon_held_animal, find_animal() is undefined")
    return "carried again"


def attempt(name, fn, *args):
    try:
        print(f"PASS: {name} ({fn(*args)})", flush=True)
        return True
    except (Crash, AssertionError) as e:
        print(f"FAIL: {name} - {e}", flush=True)
        return False


ok = attempt("bell, nobody changes anything", bell, 0, 1, "")
for how in ("sell", "daycare", "move"):
    for who, by in ((0, 1), (1, 0), (1, 2)):
        ok &= attempt(f"{N[who]} lets the animals out, {N[by]}: {how}", bell, who, by, how)
for how in ("adopt", "move", "take one out of the daycare"):
    ok &= attempt(f"host chooses the coop with one free stall, guest 1: {how}", last_stall, how)
for how in ("sell", "daycare", "move"):
    ok &= attempt(f"host gives the second treat, guest 1 with the partner: {how}", treat, 1, how)
ok &= attempt("a good pair stays a pair", pair_kept)
ok &= attempt("host removes a barn with products waiting", products)
for who, by, pet in ((1, 0, False), (1, 2, False), (0, 1, False), (1, 0, True)):
    ok &= attempt(f"{'the pet' if pet else 'an animal'} plays in the game of {N[who]}, {N[by]} picks up the toy", toy, who, by, pet)
for how in ("sell", "daycare"):
    for who, by in ((0, 1), (1, 0)):
        ok &= attempt(f"{N[who]} sees a cutscene with an animal in hand, {N[by]}: {how}", cutscene, who, by, how)
print("ALL PASS" if ok else "FAILED")
sys.exit(not ok)
