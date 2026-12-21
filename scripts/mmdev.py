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


DIRS = (os.path.join(BASE, "mod_data", "mmapi"), os.path.join(BASE, "multiplayer", "mod_data", "mmapi"))


def agent_dir():
    """The folder whose state.json was written last (for reads that send nothing)."""
    best, when = None, -1
    for d in DIRS:
        st = os.path.join(d, "state.json")
        if os.path.exists(st) and os.path.getmtime(st) > when:
            best, when = d, os.path.getmtime(st)
    if best is None:
        sys.exit("no state.json: is the game running with debug_enabled?")
    if time.time() - when > 5:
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
    """Writes the same control.json in both config folders (the game reads only the one of the moment, and on a first run in
    a world no state.json exists yet to tell which), then waits for the state.json that applied it."""
    rev = 0
    for d in DIRS:
        for name in ("state.json", "control.json"):
            p = os.path.join(d, name)
            if os.path.exists(p):
                j = read_json(p)
                rev = max(rev, int(j.get("applied_rev", 0) or 0), int(j.get("rev", 0) or 0))
    rev += 1
    for d in DIRS:
        if not os.path.isdir(d):
            continue
        ctl_path = os.path.join(d, "control.json")
        old = read_json(ctl_path) if os.path.exists(ctl_path) else {}
        ctl = {"watch_paths": watch if watch is not None else old.get("watch_paths", []), "breakpoints": old.get("breakpoints", []),
               "emit": True, "rev": rev, "commands": commands}   # MMAPI 0.19 writes state.json only while asked to
        with open(ctl_path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(ctl, f)
        os.replace(ctl_path + ".tmp", ctl_path)
    end = time.time() + timeout
    while time.time() < end:
        for d in DIRS:
            st = os.path.join(d, "state.json")
            if os.path.exists(st) and int(read_json(st).get("applied_rev", 0) or 0) >= rev:
                time.sleep(0.25)   # the call result is in the next emit
                return read_json(st)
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
