#!/usr/bin/env python3
"""Drive a running game through the MMAPI debug agent (testing only; needs "debug_enabled": true in mmapi.json).

    python scripts/mmdev.py call mmdev.state
    python scripts/mmdev.py call mmdev.give hay 10
    python scripts/mmdev.py call mmdev.bugger "ranching pet_all"
    python scripts/mmdev.py path ARI.modify_gold 100      # any receiver.method
    python scripts/mmdev.py watch ARI.gold CLOCK.time      # read values
    python scripts/mmdev.py fns                            # the registered debug functions

The agent reads <config>/mod_data/mmapi/control.json and writes state.json beside it. A multiplayer world moves the game's
config folder to <config>/multiplayer, so the folder whose state.json was written last is used. Arguments that parse as JSON
(numbers, true, null, [...]) are sent as such, anything else as a string. Prints the call's result as JSON.
"""
import json
import os
import sys
import time

BASE = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~/.local/share")), "FieldsOfMistria")


def agent_dir():
    best, when = None, -1
    for d in (os.path.join(BASE, "mod_data", "mmapi"), os.path.join(BASE, "multiplayer", "mod_data", "mmapi")):
        st = os.path.join(d, "state.json")
        if os.path.exists(st) and os.path.getmtime(st) > when:
            best, when = d, os.path.getmtime(st)
    if best is None:
        sys.exit("no state.json: is the game running with debug_enabled?")
    if time.time() - when > 5 and os.path.exists(os.path.join(best, "control.json")):
        print("warning: state.json is %.0f s old (game paused, unfocused or closed?)" % (time.time() - when), file=sys.stderr)
    return best


def read_json(path):
    for _ in range(20):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            time.sleep(0.05)
    return {}


def arg(v):
    try:
        return json.loads(v)
    except ValueError:
        return v


def send(commands, watch=None, timeout=10.0):
    d = agent_dir()
    state = read_json(os.path.join(d, "state.json"))
    ctl_path = os.path.join(d, "control.json")
    ctl = read_json(ctl_path) if os.path.exists(ctl_path) else {}
    rev = max(int(ctl.get("rev", 0) or 0), int(state.get("applied_rev", 0) or 0)) + 1
    ctl = {"watch_paths": watch if watch is not None else ctl.get("watch_paths", []), "breakpoints": ctl.get("breakpoints", []),
           "emit": True, "rev": rev, "commands": commands}   # MMAPI 0.19 writes state.json only while asked to
    tmp = ctl_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(ctl, f)
    os.replace(tmp, ctl_path)
    end = time.time() + timeout
    while time.time() < end:
        state = read_json(os.path.join(d, "state.json"))
        if int(state.get("applied_rev", 0) or 0) >= rev:
            time.sleep(0.25)   # the call result is in the next emit
            return read_json(os.path.join(d, "state.json"))
        time.sleep(0.1)
    sys.exit("the game did not apply rev %d within %.0f s (paused, unfocused or in a menu?)" % (rev, timeout))


def main(argv):
    if not argv:
        sys.exit(__doc__)
    op = argv[0]
    if op == "call":
        st = send([{"op": "call", "fn": argv[1], "args": [arg(a) for a in argv[2:]]}])
        print(json.dumps(st.get("last_call"), indent=1))
    elif op == "path":
        st = send([{"op": "call", "path": argv[1], "args": [arg(a) for a in argv[2:]]}])
        print(json.dumps(st.get("last_call"), indent=1))
    elif op == "watch":
        st = send([], watch=argv[1:])
        time.sleep(0.5)
        st = read_json(os.path.join(agent_dir(), "state.json"))
        print(json.dumps(st.get("watches"), indent=1))
    elif op == "set":
        st = send([{"op": "set", "path": argv[1], "value": arg(argv[2])}])
        print("ok")
    elif op == "fns":
        print(json.dumps([f.get("name") for f in read_json(os.path.join(agent_dir(), "state.json")).get("functions", [])], indent=1))
    elif op == "resume":
        send([{"op": "resume"}])
        print("ok")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
