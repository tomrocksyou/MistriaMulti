"""The dev kit's background input (devkit/mistrimulti_devkit/gml/MistriMultiDevKit.gml: mmdev.input and its per-frame tick).

    python3 tests/test_devkit_input.py

The real GML runs in tests/gml_subset.py against a stand-in for the game's Input: a frame is begin_frame() (the real keyboard,
here nothing pressed, clears the raw states but Muted), then game.clock_tick (the dev kit's tick), then the game reading its
inputs. The stand-in's raw_status/process_binary follow the game's Input.gml. Checks that an injected input is seen as pressed
exactly once, held for the frames asked, then released, and that a press taken by a menu (take_press, Muted) is not seen again.
"""
import pathlib
import sys

import gml_subset as gml
from gml_subset import GStruct, GArray

ROOT = pathlib.Path(__file__).resolve().parent.parent
KIT = ROOT / "devkit/mistrimulti_devkit/gml/MistriMultiDevKit.gml"

OFF, PRESSED, ON, RELEASED, MUTED = 0, 1, 2, 4, 8
INPUT_ID = GStruct(LeftMouse=0, Up=1, Down=2, Left=3, Right=4, Jump=5, Interact=6, SecondaryInteract=7, PickUpOne=8,
                   OpenJournal=9, MenuBack=10, UseToolCharged=11, UseToolRepeated=12, CastPinnedSpell=13, Throw=14, Walk=15,
                   Ride=16, OpenMapMenu=17, MenuTabRight=18, MenuTabLeft=19, ConfirmTextInput=20,
                   SelectToolbarOne=21, SelectToolbarTwo=22, SelectToolbarThree=23, SelectToolbarFour=24,
                   SelectToolbarFive=25, SelectToolbarSix=26, SelectToolbarSeven=27, SelectToolbarEight=28,
                   SelectToolbarNine=29, SelectToolbarZero=30, LEN=31)
KEYS = [ord("W"), ord("A"), ord("S"), ord("D"), ord("E"), 27, ord("Q"), ord("G"), 13, ord("M")]


class FakeGame:
    def __init__(self):
        self.raw = GArray([OFF] * len(KEYS))
        bind = lambda key: GArray([GStruct(type=0, keycode=key)]) if key is not None else GArray([None])
        keys = {INPUT_ID["Up"]: ord("W"), INPUT_ID["Left"]: ord("A"), INPUT_ID["Down"]: ord("S"), INPUT_ID["Right"]: ord("D"),
                INPUT_ID["Interact"]: ord("E"), INPUT_ID["MenuBack"]: 27, INPUT_ID["SecondaryInteract"]: ord("Q"),
                INPUT_ID["Throw"]: ord("G"), INPUT_ID["ConfirmTextInput"]: 13, INPUT_ID["OpenMapMenu"]: ord("M")}
        self.bindings = GArray([bind(keys.get(i)) for i in range(INPUT_ID["LEN"])])
        self.bindings[INPUT_ID["Jump"]] = GArray([GStruct(type=1, keycode=1)])      # a mouse-only binding
        self.notes = []

    def begin_frame(self):
        for i in range(len(self.raw)):
            self.raw[i] = MUTED if self.raw[i] & MUTED else OFF

    def status(self, input_id, take=False):
        out = OFF
        for b in self.bindings[input_id]:
            if b is None or b["type"] != 0:
                continue
            idx = KEYS.index(b["keycode"])
            raw = self.raw[idx]
            if raw & RELEASED:
                out |= RELEASED
            if raw & PRESSED and not raw & MUTED:
                out |= PRESSED
                if take:
                    self.raw[idx] = raw | MUTED
            if raw & ON and not raw & MUTED:
                out |= ON
        return out


def make():
    game = FakeGame()
    interp = gml.Interpreter({
        "InputId": INPUT_ID, "BindingType": GStruct(Keyboard=0, Mouse=1), "KEYBOARD_INPUTS": GArray(KEYS),
        "DigitalStatus": GStruct(Off=OFF, Pressed=PRESSED, On=ON, Released=RELEASED, Muted=MUTED),
        "BINDINGS": GStruct(bindings=game.bindings), "INPUT": GStruct(raw_keyboard=game.raw),
        "string_lower": lambda t: str(t).lower(), "clamp": lambda v, lo, hi: max(lo, min(hi, v)),
        "array_index": lambda arr, v: list(arr).index(v) if v in list(arr) else -1,
        "mmapi_log_info": lambda *a: None, "mmapi_log_flush": lambda *a: None,
        "create_notification": lambda t: game.notes.append(t), "ANCHOR": GStruct(wrap_for_local=lambda t: t),
    })
    interp.load(KIT.read_text(encoding="utf-8"), KIT.name)
    return game, interp


def frame(game, interp, input_id, take=False):
    game.begin_frame()
    interp.call("__mmdev_input_tick")
    return game.status(input_id, take)


def test_press_is_seen_once_then_held_then_released():
    game, interp = make()
    assert frame(game, interp, INPUT_ID["Interact"]) == OFF
    assert "interact for 3 frames" in interp.call("mmdev_input", "interact", 3)
    seen = [frame(game, interp, INPUT_ID["Interact"]) for _ in range(6)]
    assert seen == [ON | PRESSED, ON, ON, RELEASED, OFF, OFF], seen
    assert len(interp.globals["__mmdev_inputs"]) == 0
    print("PASS: an injected input is pressed once, held for the frames asked, released, then gone")


def test_default_and_names():
    game, interp = make()
    interp.call("mmdev_input", "e")
    assert [frame(game, interp, INPUT_ID["Interact"]) for _ in range(4)] == [ON | PRESSED, ON, RELEASED, OFF]
    interp.call("mmdev_input", "escape", 1)
    assert [frame(game, interp, INPUT_ID["MenuBack"]) for _ in range(3)] == [ON | PRESSED, RELEASED, OFF]
    assert "unknown input" in interp.call("mmdev_input", "fly")
    assert "no keyboard key" in interp.call("mmdev_input", "jump")
    assert len(interp.globals["__mmdev_inputs"]) == 0
    print("PASS: the default is two frames, names and keys both work, unknown and mouse-only inputs are refused")


def test_taken_press_is_not_seen_twice():
    game, interp = make()
    interp.call("mmdev_input", "interact", 4)
    assert frame(game, interp, INPUT_ID["Interact"], take=True) & PRESSED      # a menu takes the press
    later = [frame(game, interp, INPUT_ID["Interact"], take=True) for _ in range(4)]
    assert not any(s & PRESSED for s in later), later
    print("PASS: a press a menu took is not seen again while the input is held")


def test_two_inputs_at_once():
    game, interp = make()
    interp.call("mmdev_input", "left", 2)
    interp.call("mmdev_input", "interact", 1)
    game.begin_frame()
    interp.call("__mmdev_input_tick")
    assert game.status(INPUT_ID["Left"]) == ON | PRESSED and game.status(INPUT_ID["Interact"]) == ON | PRESSED
    print("PASS: two inputs can be held at the same time")


def test_registered():
    text = KIT.read_text(encoding="utf-8")
    assert 'mmapi_debug_register_fn("mmdev.input", mmdev_input' in text
    assert 'mmapi_on("game.clock_tick", __mmdev_input_tick);' in text
    code = "\n".join(line.split("//")[0] for line in text.splitlines())        # comments may name them
    for bad in ("keyboard_key_press", "asset_get_index", "with (all)"):
        assert bad not in code, bad
    print("PASS: mmdev.input is registered and the tick runs on game.clock_tick; no functions the runtime lacks")


if __name__ == "__main__":
    tests = [value for name, value in sorted(globals().items()) if name.startswith("test_")]
    for test in tests:
        if not sys.argv[1:] or test.__name__ in sys.argv[1:]:
            test()
