# One player carries an animal, or has the sell menu or the journal open, while a friend moves or sells the same animal
import sys
import gml_subset as gml
from ranch_fake import G, SMALL, LARGE, CHICKEN, COW
from test_ranch import make_world, fakes, settle

PLAN = {"buildings": [(72, 52, 11, LARGE, 4), (100, 52, 12, SMALL, 4), (120, 52, 13, SMALL, 4)],
        "animals": [(1001, COW, "spotted", 0, "Bessie", 11), (2001, CHICKEN, "white", 0, "Clucky", 12),
                    (2002, CHICKEN, "brown", 1, "Peep", 12)], "gold": 1000}
C12, C13 = "100:52", "120:52"
MENU_SELL, MENU_JOURNAL_ANIMAL, MENU_BUILDING = 21, 22, 23


class Crash(Exception):
    pass


class Inst:                                   # obj_player_animal
    def __init__(self, fake, me):
        self.fake, self.me, self.alive = fake, me, True
        me.instance = G(inst=self, put_down=self.put_down)

    def put_down(self):                       # obj_player_animal.put_down
        self.fake.ari.held_animal_id = None
        self.fake.ari_par.held_animal_render_callback = None


def equip(f):
    """instances, the held-animal drawing callback and register() moving an animal to its stall (Stable.gml:32-66)"""
    f.ari_par = G(held_animal_render_callback=None)
    f.node.interp.builtins["obj_ari"] = G(par=f.ari_par)
    f.node.interp.builtins["Menu"].update(SellAnimals=MENU_SELL, Animal=MENU_JOURNAL_ANIMAL, FarmBuildingSelection=MENU_BUILDING, Journal=24)

    def destroy(i):
        if i is not None:
            i.inst.alive = False
            i.inst.me.instance = None         # par_animal cleanup
    f.node.interp.builtins["instance_destroy"] = destroy
    f.node.interp.builtins["instance_exists"] = lambda i: i is f.node.interp.builtins["obj_ari"] or (isinstance(i, dict) and "inst" in i and i.inst.alive)
    for b in f.buildings:
        def register(a, move=True, old=b.stable.register):
            old(a)
            if move is not False and a.instance is not None:
                destroy(a.instance)
        b.stable.register = register


def pick_up(f, idx):                          # AnimalState.Held start
    a = f.find_animal(idx)
    i = Inst(f, a)
    f.ari.held_animal_id = idx
    f.ari_par.held_animal_render_callback = i


def interact_pressed(f):                      # AriFsm.gml:585-597, drop_animal
    if f.ari.held_animal_id is None:
        return "hands free"
    a = f.find_animal(f.ari.held_animal_id)
    if a is None or a.instance is None:
        raise Crash("drop_animal: 'Held animal was not found!' (animal_inst is undefined)")
    a.instance.put_down()
    return "put down"


def draw(f):                                  # PlayerAnimationRuntime.gml:549, only while something is held up
    cb = f.ari_par.held_animal_render_callback
    if cb is not None and not cb.alive:
        f.stale_draw = True


def sell(f, a):                               # SellAnimalsMenu.gml:138-175 for one animal of the basket
    if a.stable is None:
        raise Crash("SellAnimalsMenu: v.stable.deregister(v), v.stable is undefined")
    a.stable.deregister(a)
    if a.instance is not None:
        f.node.interp.builtins["instance_destroy"](a.instance)
    if f.ari.held_animal_id == a.idx:
        f.ari.held_animal_id = None
    f.gold += a.sell_value()


def journal_move(f, a, to):                   # AnimalMenu.gml end callback
    if a.stable is None:
        raise Crash("AnimalMenu: selected_animal.stable.building, stable is undefined")
    if f.ari.held_animal_id == a.idx and a.instance is not None:
        a.instance.put_down()
    a.stable.deregister(a)
    next(b for b in f.buildings if f"{b.top_left_x}:{b.top_left_y}" == to).stable.register(a)


def world(seed):
    w = make_world(seed, guests=2, plan=PLAN)
    for f in fakes(w):
        equip(f)
    settle(w, 3000)
    return w


def attempt(name, fn):
    try:
        print(f"{name}: PASS ({fn()})")
        return True
    except Crash as e:
        print(f"{name}: GAME STOPS - {e}")
        return False


def carried(who, by, how):
    w = world(5)
    fs = fakes(w)
    a, b = fs[who], fs[by]
    pick_up(a, 2001)
    if how == "move":
        journal_move(b, b.find_animal(2001), C13)
    elif how == "sell":
        sell(b, b.find_animal(2001))
    else:
        x = b.find_animal(2001)
        x.stable.deregister(x)
        b.daycare.append(x)
    settle(w, 3000)
    a.stale_draw = False
    draw(a)                                   # holding any item up afterwards draws the callback too
    out = interact_pressed(a)
    if a.stale_draw:
        raise Crash("the next item held up is drawn by the callback of the destroyed animal")
    return out


def basket(who, by, how="sell"):
    w = world(6)
    fs = fakes(w)
    a, b = fs[who], fs[by]
    menu = G(type=MENU_SELL)
    a.menus.push(menu)
    mine = a.find_animal(2001)
    before = [f.gold for f in fs]
    x = b.find_animal(2001)
    if how == "sell":
        sell(b, x)
    else:
        x.stable.deregister(x)
        b.daycare.append(x)
    settle(w, 4000)
    sell(a, mine)
    a.menus.data.remove(menu)
    settle(w, 8000)
    left = [f.find_animal(2001, True) is not None for f in fs]
    return f"gold {before} -> {[f.gold for f in fs]}, Clucky still there: {left}, notes {a.notes + b.notes}"


def journal(who, by):
    w = world(7)
    fs = fakes(w)
    a, b = fs[who], fs[by]
    mine = a.find_animal(2001)
    a.menus.push(G(type=MENU_JOURNAL_ANIMAL))
    sell(b, b.find_animal(2001))
    settle(w, 4000)
    journal_move(a, mine, C13)
    return "moved"


def scene(who, by, how):                      # Mist.gml:387-396 and 1096, obj_ari.gml:172 summon_held_animal
    w = world(5)
    fs = fakes(w)
    a, b = fs[who], fs[by]
    mist = a.node.interp.builtins["MIST"]
    pick_up(a, 2001)
    settle(w, 500)
    mist.previously_held_animal = 2001
    a.node.interp.builtins["instance_destroy"](a.find_animal(2001).instance)
    a.ari.held_animal_id = a.ari_par.held_animal_render_callback = None
    x = b.find_animal(2001)
    if how == "sell":
        sell(b, x)
    else:
        x.stable.deregister(x)
        b.daycare.append(x)
    settle(w, 5000)
    a.ari.held_animal_id = mist.previously_held_animal
    if a.ari.held_animal_id is not None:
        me = a.find_animal(a.ari.held_animal_id)
        if me is None:
            raise Crash("summon_held_animal: animal.instance, animal is undefined")
        Inst(a, me)
    return interact_pressed(a)


def control():
    w = world(8)
    f = fakes(w)[0]
    pick_up(f, 2001)
    settle(w, 3000)
    draw(f)
    return interact_pressed(f)


N = ["host", "guest 1", "guest 2"]
ok = attempt("control: carried, nobody touches it", control)
for how in ("move", "sell", "daycare"):
    for who, by in ((0, 1), (1, 0), (1, 2)):
        ok &= attempt(f"{N[who]} carries Clucky, {N[by]}: {how}", lambda: carried(who, by, how))
for how in ("sell", "daycare"):
    for who, by in ((0, 1), (1, 0), (1, 2)):
        ok &= attempt(f"{N[who]} has Clucky in the sell basket, {N[by]}: {how}", lambda: basket(who, by, how))
for who, by in ((0, 1), (1, 0)):
    ok &= attempt(f"{N[who]} has the journal open on Clucky, {N[by]} sells", lambda: journal(who, by))
for how in ("sell", "daycare"):
    for who, by in ((0, 1), (1, 0), (1, 2)):
        ok &= attempt(f"{N[who]} carried Clucky into a cutscene, {N[by]}: {how}", lambda: scene(who, by, how))
print("ALL PASS" if ok else "FAILED")
sys.exit(not ok)
