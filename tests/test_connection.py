"""Connection robustness: the things that must not turn a short hiccup into a dropped or stuck session.

    python3 tests/test_connection.py

1. MistriMultiBoot.gml's tick: one unreadable status.json does not disconnect everybody.
2. MistriMultiBoot.gml's start: a new session in the same game process does not inherit the previous session's peers
   (a guest that rejoins would take the old host frame for the host and then call the real one "restarted").
"""
from event_sim import ROOT
import gml_subset as gml

GML = ROOT / "mod/mistrimulti/gml"


class Boot:
    """MistriMultiBoot.gml and MistriMultiGuestSave.gml with the engine and every other file stubbed."""

    def __init__(self):
        self.us = 10_000_000
        self.status = None                 # what reading status.json gives (None: unreadable)
        self.left = []
        no = lambda *a, **k: None
        names = ("mmapi_mod_declare object_create mmapi_register mmapi_filter mmapi_on mmapi_guard mmapi_override "
                 "mmapi_hotkey_register mmapi_hotkey_vk_from_name mmapi_hotkey_register_binding "
                 "mmapi_hotkey_binding_from_name mmapi_log_info mmapi_log_warn mmapi_log_error mmapi_log_flush "
                 "mmapi_warn_rate_limited mmapi_debug_register_fn directory_create "
                 "mistrimulti_menu_tick mistrimulti_badge_watchdog mistrimulti_badge_tick mistrimulti_updateui_tick "
                 "mistrimulti_savespace_tick mistrimulti_flush_roster mistrimulti_player_data_tick "
                 "mistrimulti_character_tick mistrimulti_drops_frame mistrimulti_dungeon_step mistrimulti_map_tick "
                 "mistrimulti_identity_initialize mistrimulti_trust_initialize mistrimulti_player_data_initialize "
                 "mistrimulti_events_initialize instance_destroy create_notification mistrimulti_remove_ghosts").split()
        names += "mistrimulti_event_register mistrimulti_terrain_register_events mistrimulti_hearts_register_events mistrimulti_farm_register_events mistrimulti_player_register_events mistrimulti_clock_register_events mistrimulti_containers_register_events mistrimulti_drops_register_events mistrimulti_ranch_register_events mistrimulti_fishtrap_register_events mistrimulti_museum_register_events mistrimulti_dungeon_register_events mistrimulti_progress_register_events mistrimulti_wallet_register_events mistrimulti_renown_register_events mistrimulti_story_register_events mistrimulti_seals_register_events mistrimulti_requests_register_events".split()
        builtins = {name: no for name in names}
        builtins.update({
            "clamp": lambda v, a, b: max(a, min(b, v)), "string_lower": str.lower,
            "string_replace_all": lambda t, a, b: t.replace(a, b),
            "get_timer": lambda: self.us, "file_exists": lambda path: True, "instance_exists": lambda i: False,
            "try_read_json_file": self.read, "mmapi_mod_data_dir": lambda mod: "data",
            "mmapi_config_load": lambda mod: gml.GStruct(), "ARI": gml.GStruct(), "ANCHOR": gml.GStruct(wrap_for_local=str),
            "__mistrimulti_savespace": lambda: gml.GStruct(active=True, entry="load"),
        })
        self.interp = gml.Interpreter(builtins)
        for name in ("MistriMultiGuestSave.gml", "MistriMultiBoot.gml"):
            self.interp.load((GML / name).read_text(encoding="utf-8"), name)
        self.rt = self.interp.call("__mistrimulti_runtime")

    def read(self, path):
        if str(path).endswith("control.json"):
            return gml.GStruct(enabled=True, mode="join", id=1, epoch="e2", bridge="data/bridge_1")
        return None if self.status is None else gml.GStruct(self.status)


def test_unreadable_status():
    boot = Boot()
    rt = boot.rt
    rt.update(initialized=True, enabled=True, mode="join", id=1, bridge="data/bridge_1")

    def second(status):
        boot.status = status
        boot.us += 1_000_000
        rt["ticks"] = (rt["ticks"] // 60 + 1) * 60          # the next tick reads status.json
        boot.interp.call("mistrimulti_tick")
        return rt["mask"]

    assert second({"running": True, "mask": 1, "heartbeat": 1000}) == 1
    assert second(None) == 1, "one unreadable status.json dropped every peer"
    assert second({"running": True, "mask": 1, "heartbeat": 3000}) == 1
    # A helper that is really gone still expires: unreadable, or no new heartbeat, for three seconds.
    masks = [second(None) for _ in range(4)]
    assert masks[-1] == 0, masks
    assert second({"running": True, "mask": 1, "heartbeat": 9000}) == 1
    masks = [second({"running": True, "mask": 1, "heartbeat": 9000}) for _ in range(4)]
    assert masks[-1] == 0, masks
    # A helper that says it stopped is believed at once.
    assert second({"running": True, "mask": 1, "heartbeat": 20000}) == 1
    assert second({"running": False, "mask": 0}) == 0
    print("PASS: an unreadable status.json is ridden out; a stopped or silent helper still expires")


def test_new_session_forgets_peers():
    boot = Boot()
    rt = boot.rt
    old = gml.GStruct(v=2, id=0, epoch="old-host", world="world_1", active=False)
    rt["peers"][0] = old
    rt["peer_epoch"][0] = "old-host"
    rt.update(mask=1, last_mask=1, status_heartbeat=500, status_seen_at=boot.us)
    # Back at the title screen (initialized=false), then into a multiplayer world again.
    boot.interp.call("mistrimulti_initialize")
    assert rt["enabled"]
    # What that leads to: the guest's host watch must take the NEW host as the host.
    watch = lambda: boot.interp.call("mistrimulti_guestsave_watch_host",
                                     boot.interp.call("__mistrimulti_guestsave"))
    watch()
    rt.update(mask=1)
    rt["peers"][0] = gml.GStruct(v=2, id=0, epoch="new-host", world="world_1", active=True)
    watch()
    g = boot.interp.call("__mistrimulti_guestsave")
    assert g["state"] == "ok" and g["host_epoch"] == "new-host", (g["state"], g["host_epoch"])
    assert rt["last_mask"] == 0, rt["last_mask"]
    print("PASS: a new session starts without the previous session's peers, mask and heartbeat")


def test_a_frame_cannot_name_an_instance():
    """The character instance of another player is the one this game made for it (MistriMultiPeers.gml keeps it in the peer's frame
    struct as "ghost"). The frame itself comes from that player's game: one that carries its own "ghost" (an instance id is a number
    anyone can guess: the host's own character, an NPC, a door) must not make this game destroy that instance. Every new epoch is
    a first frame, so a modified game could do it again and again."""
    import json
    files = {}
    destroyed = []
    live = {100007, 100008}
    no = lambda *a: None
    builtins = {"instance_exists": lambda o: isinstance(o, (int, float)) and not isinstance(o, bool) and o in live,
                "instance_destroy": destroyed.append, "obj_ari": 1, "ARI": gml.GStruct(), "GRID": gml.GStruct(),
                "file_exists": lambda p: p in files, "try_read_json_file": lambda p: gml.from_json(json.loads(files[p])),
                "Cardinal": gml.GStruct(LEN=4), "AnimationName": gml.GStruct(LEN=20), "abs": abs, "object_create": lambda *a: "obj",
                "mistrimulti_trace": no, "mmapi_warn_rate_limited": no}
    interp = gml.Interpreter(builtins)
    for name in ("MistriMultiBoot.gml", "MistriMultiPeers.gml"):
        interp.load((GML / name).read_text(encoding="utf-8"), name)
    rt = interp.call("__mistrimulti_runtime")
    rt.update(id=0, mode="host", mask=2, peer_epoch=gml.GArray([""] * 8), peers=gml.GArray([None] * 8), bridge="bridge",
              character_pending=False, player_ready=True, room_settled=True)
    for name in ("mistrimulti_events_receive", "mistrimulti_remember_peer"):
        interp.functions[name] = no
    for n, ghost in enumerate((100007, 100008, 100007)):
        files["bridge/rx_1.json"] = json.dumps({"v": 2, "id": 1, "epoch": f"e{n}", "active": False, "uid": "x", "ghost": ghost})
        interp.call("mistrimulti_read_peers")
    assert destroyed == [], f"a guest's frame made the host destroy instances {destroyed}"
    assert rt["peers"][1]["ghost"] is None, rt["peers"][1]
    print("PASS: a frame that names an instance as its character changes nothing in this game")


def main():
    test_unreadable_status()
    test_new_session_forgets_peers()
    test_a_frame_cannot_name_an_instance()


if __name__ == "__main__":
    main()
