"""The title screen's Multiplayer button and the two-button popup spacing (MistriMultiSaveSpace.gml, MistriMultiMenu.gml).

    python3 tests/test_titlemenu.py

The real GML runs in tests/gml_subset.py against a stand-in of the game's ANCHOR nodes: the title's button column as
TitleMenu.gml builds it (90 x 24 buttons, 6 px apart, faded in by a chain), and PopupMenu.create_button's "40 px either
side" placement. What the game draws is for the in-game check.
"""
import sys
from pathlib import Path

import gml_subset as gml
from gml_subset import GArray, GStruct as S

ROOT = Path(__file__).resolve().parent.parent
GML = ROOT / "mod" / "mistrimulti" / "gml"


class Node:
    """An ANCHOR node: the chainable setters the code uses, recorded in a GStruct."""

    def __init__(self, parent=None, key=""):
        s = S(x=0, y=0, width=90, height=24, alpha=0, unlocked=False, children=GArray(), text_label=None,
              event_callbacks=S(tap=None, think=None), hover_outline=None, pilot=None)
        self.s = s
        if key:
            s["text_label"] = S(local_key=key, y=0)
            s["text_label"]["add_y"] = lambda d: s["text_label"].__setitem__("y", s["text_label"]["y"] + d)
        for name, field in (("set_y", "y"), ("set_x", "x"), ("set_width", "width"), ("set_alpha", "alpha")):
            s[name] = self.setter(field)
        s["set_size"] = lambda w, h: (s.__setitem__("width", w), s.__setitem__("height", h), s)[2]
        s["set_height"] = self.setter("height")
        s["add_x"] = lambda d: (s.__setitem__("x", s["x"] + d), s)[1]
        s["add_y"] = lambda d: (s.__setitem__("y", s["y"] + d), s)[1]
        s["get_height"] = lambda: s["height"]
        s["get_width"] = lambda: s["width"]
        s["get_y"] = lambda: s["y"]
        s["set_align"] = lambda *a: s
        s["add_to_pilot"] = lambda pilot, *a: (s.__setitem__("pilot", pilot), s)[1]
        s["set_sprites_from_key"] = lambda *a: s
        s["set_locked_sprite"] = lambda *a: s
        s["set_tap_callback"] = lambda f, args=None, *a: (s["event_callbacks"].__setitem__("tap", S(func=f, arg_array=args or GArray())), s)[1]
        s["set_think_callback"] = lambda f, args=None, *a: (s["event_callbacks"].__setitem__("think", S(func=f, arg_array=args)), s)[1]

        def label(key, *a):
            s["text_label"] = S(local_key=key, y=0)
            s["text_label"]["add_y"] = lambda d: s["text_label"].__setitem__("y", s["text_label"]["y"] + d)
            return s
        s["add_text_label"] = label

        def outline(*a):
            o = S(w=0, h=0)
            o["set_size"] = lambda w, h: (o.__setitem__("w", w), o.__setitem__("h", h))
            s["hover_outline"] = o
            return s
        s["add_hover_outline"] = outline
        if parent is not None:
            parent.s["children"].append(s)

    def setter(self, field):
        def f(v):
            self.s[field] = v
            return self.s
        return f


class Title:
    def __init__(self, can_load=True, faded=True):
        self.pressed = []
        self.root = Node()
        self.menu = S(button_root=self.root.s, pilot=S(name="pilot"))
        keys = (["misc_local/continue"] if can_load else []) + ["misc_local/new_game"] + \
               (["misc_local/load_game"] if can_load else []) + ["misc_local/settings", "misc_local/credits", "misc_local/exit"]
        y = 0
        for k in keys:
            b = Node(self.root, k)
            b.s["y"] = y
            b.s["alpha"] = 1 if faded else 0.4
            b.s["unlocked"] = faded
            if k == "misc_local/new_game":
                b.s["set_tap_callback"](lambda: self.pressed.append("new_game"))
            y += 30
        self.root.s["height"] = y - 6

    def keys(self):
        kids = sorted(self.root.s["children"], key=lambda c: c["y"])
        return [c["text_label"]["local_key"] for c in kids]


def interp(title, log):
    b = {
        "Align": S(Center=0, TopIn=1), "COMMON_LUT": 0, "CommonLutIndex": S(BlackOnBeige=3),
        "spr_ui_main_menu_button_main": 1, "spr_ui_main_menu_button_hover_outline": 2,
        "mmapi_log_info": lambda mod, t: log.append(t), "mmapi_log_error": lambda mod, t: log.append("ERR " + t),
        "mmapi_warn_rate_limited": lambda k, mod, t: log.append("WARN " + t),
        "function_execute_alt": lambda f, args: f(*list(args or [])),
        "mistrimulti_menu_flow_alive": lambda: False, "mistrimulti_menu_reset": lambda stop: None,
    }
    it = gml.Interpreter(b)
    it.load((GML / "MistriMultiSaveSpace.gml").read_text(encoding="utf-8"), "MistriMultiSaveSpace.gml")
    return it


def make(title, log):
    it = interp(title, log)
    it.builtins["ANCHOR"] = S(nine_slice=lambda parent: add_child(parent))
    s = it.call("__mistrimulti_savespace")
    s["title_menu"] = title.menu
    return it, s


def add_child(parent):
    n = Node()
    parent["children"].append(n.s)
    return n.s


def test_button_added_between_load_and_settings():
    t, log = Title(), []
    it, s = make(t, log)
    it.call("mistrimulti_title_mp_button_tick")
    assert t.keys() == ["misc_local/continue", "misc_local/new_game", "misc_local/load_game", "mistrimulti/multiplayer",
                        "misc_local/settings", "misc_local/credits", "misc_local/exit"], t.keys()
    ys = sorted(c["y"] for c in t.root.s["children"])
    assert ys == [i * 26 for i in range(7)], ys
    assert t.root.s["height"] == 7 * 26 - 2, t.root.s["height"]
    mp = [c for c in t.root.s["children"] if c["text_label"]["local_key"] == "mistrimulti/multiplayer"][0]
    assert mp["pilot"] is t.menu["pilot"] and mp["alpha"] == 1
    it.call("mistrimulti_title_mp_button_tick")    # once only
    assert len(t.root.s["children"]) == 7


def test_no_saves_goes_after_new_game():
    t, log = Title(can_load=False), []
    it, s = make(t, log)
    it.call("mistrimulti_title_mp_button_tick")
    assert t.keys()[:2] == ["misc_local/new_game", "mistrimulti/multiplayer"], t.keys()


def test_waits_for_fade_in():
    t, log = Title(faded=False), []
    it, s = make(t, log)
    it.call("mistrimulti_title_mp_button_tick")
    assert "mm_mp_button" not in t.menu
    assert len(t.root.s["children"]) == 6
    for c in t.root.s["children"]:
        c["alpha"], c["unlocked"] = 1, True
    it.call("mistrimulti_title_mp_button_tick")
    assert len(t.root.s["children"]) == 7


def test_press_runs_new_game_then_goes_multiplayer():
    t, log = Title(), []
    it, s = make(t, log)
    chosen = []
    it.call("mistrimulti_title_mp_button_tick")
    # New Game's own callback calls enter_game(LoadState.New(...)), here through the mod's wrapper
    it.builtins["LoadStateId"] = S(New=1, Load=2)
    it.builtins["mistrimulti_game_supported"] = lambda: True
    it.builtins["mistrimulti_menu_begin"] = lambda kind, arg: chosen.append((kind, arg["tag"]))
    new_btn = [c for c in t.root.s["children"] if c["text_label"]["local_key"] == "misc_local/new_game"][0]
    new_btn["event_callbacks"]["tap"]["func"] = lambda: it.call("mistrimulti_title_enter_game", S(type=1, tag="ari"))
    mp = [c for c in t.root.s["children"] if c["text_label"]["local_key"] == "mistrimulti/multiplayer"][0]
    mp["event_callbacks"]["tap"]["func"]()
    assert chosen == [("new", "ari")], chosen        # straight to Host / Join, no Singleplayer question
    assert s["direct_mp"] is False


def test_new_game_still_asks():
    t, log = Title(), []
    it, s = make(t, log)
    asked = []
    it.builtins["LoadStateId"] = S(New=1, Load=2)
    it.builtins["mistrimulti_savespace_choose"] = None
    it.load("function mistrimulti_savespace_choose(kind, arg) { mm_asked(kind); }", "stub")
    it.builtins["mm_asked"] = lambda k: asked.append(k)
    it.call("mistrimulti_title_enter_game", S(type=1))
    assert asked == ["new"]


def test_popup_buttons_do_not_overlap():
    log = []
    it = gml.Interpreter({"mmapi_warn_rate_limited": lambda k, m, t: log.append(t)})
    it.load((GML / "MistriMultiMenu.gml").read_text(encoding="utf-8"), "MistriMultiMenu.gml")
    a, b = Node(), Node()
    a.s["width"], b.s["width"] = 118, 122           # "Stop hosting", "Start playing"
    a.s["x"], b.s["x"] = -40, 40                     # where PopupMenu.create_button put them
    back = Node()
    back.s["width"] = 200
    popup = S(buttons=S(first=lambda: a.s, last=lambda: b.s), backplate=back.s)
    it.call("mistrimulti_menu_space_buttons", popup)
    right_of_a = a.s["x"] + a.s["width"] / 2
    left_of_b = b.s["x"] - b.s["width"] / 2
    assert left_of_b - right_of_a == 8, (right_of_a, left_of_b)
    assert back.s["width"] >= 118 + 122 + 8, back.s["width"]
    assert not log


def test_choice_popup_is_as_wide_as_its_longest_row():
    """29 Dec, real game: "Guest (now), Spring 17, Y1, 10337g" broke into two lines that hung out of its button."""
    log = []
    it = gml.Interpreter({"mmapi_warn_rate_limited": lambda k, m, t: log.append(t),
                          "ANCHOR": S(width_for_text_container=lambda text, pad=8: 6 * len(text) + pad)})
    it.load((GML / "MistriMultiSaveSpace.gml").read_text(encoding="utf-8"), "MistriMultiSaveSpace.gml")

    def widened(*labels):
        back, head, rows = Node(), Node(), [Node(), Node()]
        back.s["width"] = head.s["width"] = 180           # the game's PopupMenu
        mcp = S(popup=S(backplate=back.s, header=head.s), buttons=S(count=lambda: 2, get=lambda i: rows[int(i)].s))
        it.call("mistrimulti_widen_choices", mcp, *labels)
        assert head.s["width"] == back.s["width"] and rows[0].s["width"] == rows[1].s["width"] == back.s["width"] - 16
        return back.s["width"]

    long = "Guest (now), Spring 17, Y1, 10337g"
    assert widened(GArray(["Bea", long])) - 16 >= 6 * len(long)
    assert widened(GArray(["Bea"])) == 180 and widened() == 180, "short rows and the other lists keep the game's width"
    assert widened(GArray(["x" * 200])) <= 400, "never wider than the screen"
    assert not log, log


def MenuList(items):
    return S(count=lambda: len(items), get=lambda i: items[int(i)])


def test_badge_hides_over_full_screen_menus():
    """Character customization, the end of day summary and other full-screen menus own the bottom right corner."""
    names = ["Title", "Popup", "Toolbar", "Customization", "Eod", "ItemToasts", "ScreenFader", "Textbox", "Load", "Settings",
             "Credits", "Player", "Journal", "Storage", "Store", "Crafting", "Map", "Museum", "Adoption", "SellAnimals", "Animal",
             "QuestLog", "Daycare"]
    menu = S(**{n: i + 1 for i, n in enumerate(names)})
    hud = {3}
    # the title screen and a world keep overlay menus open all the time (toasts, the fader): those never hide the badge
    for open_types, covered in [([1], False), ([1, 2], False), ([3], False), ([1, 6, 7], False), ([3, 6, 7, 4], True),
                                ([5], True), ([4], True), ([8], True), ([], False)]:
        items = [S(type=t, free_requested=False) for t in open_types]
        it = gml.Interpreter({"ANCHOR": S(open_menus=MenuList(items)), "Menu": menu, "menu_is_hud": lambda t: t in hud})
        it.load((GML / "MistriMultiStatus.gml").read_text(encoding="utf-8"), "MistriMultiStatus.gml")
        assert it.call("mistrimulti_badge_covered") is covered, (open_types, covered)
    closing = [S(type=5, free_requested=True)]
    it = gml.Interpreter({"ANCHOR": S(open_menus=MenuList(closing)), "Menu": menu, "menu_is_hud": lambda t: False})
    it.load((GML / "MistriMultiStatus.gml").read_text(encoding="utf-8"), "MistriMultiStatus.gml")
    assert it.call("mistrimulti_badge_covered") is False


def test_badge_hides_over_the_request_board_and_other_pausing_menus():
    """Seen at 1920x1080: the badge covered the request board's Accept button. The board is Menu.QuestLog."""
    names = ["Title", "Toolbar", "QuestLog", "Daycare", "SomeNewMenu", "Customization", "Eod", "Textbox", "Load", "Settings",
             "Credits", "Player", "Journal", "Storage", "Store", "Crafting", "Map", "Museum", "Adoption", "SellAnimals", "Animal"]
    menu = S(**{n: i + 1 for i, n in enumerate(names)})

    def covered(*opened):
        items = [S(type=menu[n], free_requested=False, data=S(pause=p)) for n, p in opened]
        it = gml.Interpreter({"ANCHOR": S(open_menus=MenuList(items)), "Menu": menu, "PauseStatus": S(EMPTY=0)})
        it.load((GML / "MistriMultiStatus.gml").read_text(encoding="utf-8"), "MistriMultiStatus.gml")
        return it.call("mistrimulti_badge_covered")

    assert covered(("Toolbar", 0), ("QuestLog", 0)) is True      # named: hidden whatever its pause status
    assert covered(("Toolbar", 0), ("Daycare", 0)) is True
    assert covered(("Toolbar", 0), ("SomeNewMenu", 1)) is True   # not named, but it pauses the game
    assert covered(("Toolbar", 0), ("SomeNewMenu", 0)) is False  # normal play: overlays leave the badge visible
    assert covered(("Title", 1)) is False                        # the title screen keeps its badge


def main():
    names = sys.argv[1:] or [n for n in globals() if n.startswith("test_")]
    for n in names:
        globals()[n]()
        print("PASS", n)


if __name__ == "__main__":
    main()
