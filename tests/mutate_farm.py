import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
GML = ROOT / "mod/mistrimulti/gml/MistriMultiFarm.gml"
ONE = ["test_a_broken_object_does_not_stop_the_farm"]
MANY = ["test_many_broken_objects_of_one_kind"]
HOST = ["test_a_broken_object_on_the_host"]
ENDLESS = ["test_an_endless_error_pauses_the_farm"]

MUTATIONS = [
    ("a broken object is tried for ever", '''if (mistrimulti_farm_gave_up(f, spot, rec[0])) return undefined;''', '', ONE),
    ("a chunk that never fits is asked for for ever", '''        else if (tried.n >= MISTRIMULTI_FARM_TRIES) continue;''', '', ONE),
    ("a new day does not try again", '''    mistrimulti_farm_fresh(r, f);
    if (!mistrimulti_farm_ok(f)) return;''', '''    if (!mistrimulti_farm_ok(f)) return;''', ONE),
    ("a broken kind is tried everywhere", '''#macro MISTRIMULTI_FARM_KIND_TRIES 10''', '''#macro MISTRIMULTI_FARM_KIND_TRIES 1000''', MANY),
    ("a broken object stops the scan every time", '''            array_push(ls.skip, ni);''', '', HOST),
    ("errors are never forgotten", '''        f.errors = max(f.errors - 1, 0);''', '', ENDLESS),
    ("the pause never ends", '''>= MISTRIMULTI_FARM_PAUSE) mistrimulti_farm_wake(r, f);''', '''>= MISTRIMULTI_FARM_PAUSE) f.eased = 0;''', ENDLESS),
    ("an endless error is never paused", '''    f.off = true;''', '', ENDLESS),
    ("a notice for every pause", '''    f.told = true;''', '', ENDLESS),
    ("a new session keeps the pause", '''        mistrimulti_farm_fresh(r, f);
    } else if (f.off)''', '''    } else if (f.off)''', ENDLESS),
]

original = GML.read_bytes()
source = original.decode("utf-8").replace("\r\n", "\n")
bad = 0
try:
    for name, old, new, tests in MUTATIONS:
        if old not in source:
            print("MISSING PATTERN:", name)
            bad += 1
            continue
        GML.write_bytes(source.replace(old, new, 1).encode("utf-8"))
        out = subprocess.run([sys.executable, "test_farm_sync.py"] + tests, cwd=ROOT / "tests", capture_output=True, text=True, timeout=900)
        caught = out.returncode != 0
        print(("caught " if caught else "NOT CAUGHT ") + name, flush=True)
        bad += 0 if caught else 1
finally:
    GML.write_bytes(original)
sys.exit(1 if bad else 0)
