"""Game 1.0.9 compatibility of the player-sync tool attachment (MistriMultiPeers.gml) and the shared item stack limit
(MistriMultiDrops.gml).

    python3 tests/test_compat109.py

1.0.8 keeps the held tool as `par.attachment = { name, sprites }` and a table `PLAYER_ANIMATION_DATABASE.player_attachments`;
1.0.9 keeps the name itself and has no table (it looks tools up natively when it draws). 1.0.9 also asserts that an obj_item
holds no more than one stack. The real GML runs in tests/gml_subset.py with both shapes.
"""
import sys
from pathlib import Path

import gml_subset as gml
from gml_subset import GStruct as S

ROOT = Path(__file__).resolve().parent.parent
GML = ROOT / "mod" / "mistrimulti" / "gml"


class MapWrap:
    def __init__(self, names):
        self.s = S(get=lambda k: S(ok=True) if k in names else None)


def interp(database):
    it = gml.Interpreter({"PLAYER_ANIMATION_DATABASE": database, "mistrimulti_trace": lambda *a: None})
    it.load((GML / "MistriMultiPeers.gml").read_text(encoding="utf-8"), "MistriMultiPeers.gml")
    return it


def test_attachment_name():
    it = interp(S())
    assert it.call("mistrimulti_attachment_name", None) == -1
    assert it.call("mistrimulti_attachment_name", "hoe") == "hoe"                      # 1.0.9
    assert it.call("mistrimulti_attachment_name", S(name="axe", sprites=None)) == "axe"  # 1.0.8
    assert it.call("mistrimulti_attachment_name", S(sprites=None)) == -1
    assert it.call("mistrimulti_attachment_name", 5) == -1


def test_attachment_known_109():
    it = interp(S())                                    # no player_attachments: 1.0.9
    assert it.call("mistrimulti_attachment_known", "hoe") is True
    assert it.call("mistrimulti_attachment_known", "anything_the_game_skips") is True
    for bad in (-1, None, "", "x" * 65, 3, S()):
        assert it.call("mistrimulti_attachment_known", bad) is False, bad


def test_attachment_known_108():
    it = interp(S(player_attachments=MapWrap({"hoe"}).s))
    assert it.call("mistrimulti_attachment_known", "hoe") is True
    assert it.call("mistrimulti_attachment_known", "sword_of_lies") is False
    assert it.call("mistrimulti_attachment_known", -1) is False


def test_boot_uses_helper():
    boot = (GML / "MistriMultiBoot.gml").read_text(encoding="utf-8")
    assert "attachment.name" not in boot, "1.0.9 keeps the name itself: reading .name of a string throws"
    assert "mistrimulti_attachment_name(ari.par.attachment)" in boot


def test_drop_stack_guard():
    drops = (GML / "MistriMultiDrops.gml").read_text(encoding="utf-8")
    spawn = drops[drops.index("function __mistrimulti_dr_spawn"):]
    spawn = spawn[:spawn.index("\n}\n")]
    guard = spawn.index("prototype.max_stack) return;")
    assert guard < spawn.index("instance_create_layer"), "the stack check must come before the obj_item is made"


def main():
    names = sys.argv[1:] or [n for n in globals() if n.startswith("test_")]
    for n in names:
        globals()[n]()
        print("PASS", n)


if __name__ == "__main__":
    main()
