import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gml_subset as gml
from gml_subset import GStruct
import test_progress
import test_wallet

GML = Path(__file__).resolve().parents[1] / "mod" / "mistrimulti" / "gml"


def add_menu(node):
    interp = node.interp
    interp.load((GML / "MistriMultiMenu.gml").read_text(encoding="utf-8"), "MistriMultiMenu.gml")
    interp.load((GML / "MistriMultiSaveSpace.gml").read_text(encoding="utf-8"), "MistriMultiSaveSpace.gml")
    interp.call("__mistrimulti_savespace")["active"] = False


def exits(node):
    return (lambda: node.interp.call("mistrimulti_title_entered", GStruct()),
            lambda: node.interp.call("mistrimulti_menu_leave_multiplayer"))


def test_solo_wedding_is_kept():
    for which in (0, 1):
        test_progress.FILESYSTEMS.clear()
        test_progress.ENGINES.clear()
        node = test_progress.ProgressNode(5, "epoch0005", test_progress.World(1, {}).clock, lambda *a: None)
        add_menu(node)
        path = "C:/saves/game-42-solo.sav"
        player = {"wedding_date": 131, "pending_child": {"name": "x"}, "stats": {"end_of_day_status": 1},
                  "quest_artifacts": {"wedding_photo_index": 4}}

        def load():
            loader = GStruct(save_path=path)
            loader["load_file"] = lambda name: gml.from_json(json.loads(json.dumps(player)))
            node.interp.builtins["Game"] = GStruct(unique_identifier=42, load_state=GStruct(loader=loader))
            node.call("mistrimulti_progress_game_loaded", node.data({"save_path": path}))
            return json.loads(gml.to_json(loader["load_file"]("player")))
        node.rt["mode"], node.rt["enabled"] = "join", True
        assert load() != player, "a guest's load leaves the host's wedding out"
        exits(node)[which]()
        assert load() == player, load()
    print("PASS: a solo save loaded after a guest session keeps its wedding and child")


def test_letter_gold_comes_back():
    for which in (0, 1):
        world = test_wallet.start_world(5, guests=1)
        test_wallet.settle(world, 1500)
        node = world.games[1].node

        def purse():
            return node.letters["inner"]["complete_the_museum_complete"]["entries"][0]["item"]["gold_to_gain"]
        assert purse() == 0
        add_menu(node)
        exits(node)[which]()
        assert purse() > 0, purse()
    print("PASS: gold in story letters is back after a guest session")


def test_mines_hooks_in_solo():
    interp = gml.Interpreter()
    runtime = GStruct(ev=None, enabled=False, mode="off")
    interp.load((GML / "MistriMultiDungeon.gml").read_text(encoding="utf-8"), "MistriMultiDungeon.gml")
    interp.builtins["__mistrimulti_runtime"] = lambda: runtime
    interp.call("mistrimulti_dg_ladder_guard", GStruct(x=1, y=1))
    print("PASS: the mines hooks stay quiet when multiplayer was never started")


def test_settings_go_home():
    files = {}

    def rename(old, new):
        files[new] = files.pop(old)
    interp = gml.Interpreter()
    interp.load((GML / "MistriMultiSaveSpace.gml").read_text(encoding="utf-8"), "MistriMultiSaveSpace.gml")
    noop = lambda *a: None
    menu = GStruct(load_menu_data=None, save_manager=None)
    interp.builtins.update({"file_exists": lambda p: p in files, "file_rename": rename, "CONFIG_DIRECTORY": "C:/fom", "Setup": menu,
                            "vault_close_all_vaults": noop, "mmapi_log_info": noop, "mmapi_log_flush": noop, "SaveManager": lambda *a: GStruct()})
    interp.functions["mistrimulti_savespace_rebuild_menu"] = noop
    files["C:/fom/settings.json"] = "solo"
    files["C:/fom/multiplayer/settings.json"] = "from an old version"
    interp.call("mistrimulti_savespace_set", True)
    interp.call("mistrimulti_savespace_settings_home")
    assert files["C:/fom/settings.json"] == "solo", files
    files["C:/fom/multiplayer/settings.json"] = "changed while playing"
    interp.call("mistrimulti_savespace_settings_home")
    assert files["C:/fom/settings.json"] == "changed while playing" and "C:/fom/multiplayer/settings.json" not in files, files
    files["C:/fom/multiplayer/settings.json"] = "changed just before leaving"
    interp.call("mistrimulti_savespace_set", False)
    assert files["C:/fom/settings.json"] == "changed just before leaving", files
    interp.call("mistrimulti_savespace_settings_home")
    print("PASS: settings changed in multiplayer are still there next time")


def test_new_day_in_solo():
    interp = gml.Interpreter()
    interp.load((GML / "MistriMultiRanch.gml").read_text(encoding="utf-8"), "MistriMultiRanch.gml")
    interp.builtins["__mistrimulti_runtime"] = lambda: GStruct(ev=None, enabled=False, mode="off")
    interp.call("mistrimulti_ranch_new_day", GStruct())
    print("PASS: a new day in a solo game stays quiet in the ranch code")


if __name__ == "__main__":
    test_solo_wedding_is_kept()
    test_letter_gold_comes_back()
    test_mines_hooks_in_solo()
    test_settings_go_home()
    test_new_day_in_solo()
    print("ALL PASS")
