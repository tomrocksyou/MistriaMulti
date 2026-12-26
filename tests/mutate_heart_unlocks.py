"""Mutation check for MistriMultiHeartUnlocks.gml (and its three small hooks in MistriMultiStory.gml): each mutation must make at
least one test of tests/test_heart_unlocks.py fail.

    python3 tests/mutate_heart_unlocks.py

Breaks one rule at a time (a romance gate shared, a heart event made a world scene, the player's own share never written, ...),
runs the tests that should notice, and restores the files. Exit status 1 if a mutation goes unnoticed.
"""
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
GML = ROOT / "mod/mistrimulti/gml"
HU, STORY = GML / "MistriMultiHeartUnlocks.gml", GML / "MistriMultiStory.gml"

MUTATIONS = [
    ("romance gates shared", HU,
     "    return [Requirement.IsDatingSomeone, Requirement.IsDating, Requirement.IsSpouse, Requirement.IsPartner, Requirement.IsBestFriend,\n"
     "        Requirement.HasSpouse, Requirement.HasFiance, Requirement.HasBestFriend,\n",
     "    return [\n", ["test_romance_stays_personal"]),
    ("item-taking quest steps rewritten", HU,
     "        Requirement.HasItem, Requirement.HasGold, Requirement.SuppliedItems,", "        Requirement.HasGold, Requirement.SuppliedItems,",
     ["test_romance_stays_personal"]),
    ("the game's own test dropped", HU, "    req[Requirement.Or] = [orig, subst];", "    req[Requirement.Or] = [subst];",
     ["test_offline_and_idempotent"]),
    ("heart levels compared wrongly", HU, "NPCS[e.npc].heart_level() >= e.level", "NPCS[e.npc].heart_level() > e.level",
     ["test_guest_unlocks_for_everyone"]),
    ("a fact written without the player having it", HU, "            if (have) {\n                T2R.write(names[i], true);",
     "            if (true) {\n                T2R.write(names[i], true);", ["test_guest_unlocks_for_everyone"]),
    ("aliases not rewritten", HU, "if (requirement_is_alias(i)) __mistrimulti_hu_rewrite(REQUIREMENT_ALIASES[i], hu);",
     "if (false) __mistrimulti_hu_rewrite(REQUIREMENT_ALIASES[i], hu);", ["test_guest_unlocks_for_everyone"]),
    ("stores not rewritten", HU, "                __mistrimulti_hu_stock(cat[$ \"constant_stock\"], hu);", "",
     ["test_guest_unlocks_for_everyone"]),
    ("story quests not rewritten", HU,
     "for (var t = 0; t < quest.tasks.count(); t++) __mistrimulti_hu_rewrite(quest.tasks.get(t).requirements, hu);", "",
     ["test_eight_hearts_world_but_never_history"]),
    ("both looks of one room at once", HU, "    if (unless != undefined) subst[Requirement.Invert] = unless;\n", "",
     ["test_eight_hearts_world_but_never_history"]),
    ("hearts read wrongly", HU, "if (!is_array(e) || array_length(e) != 2 || !is_numeric(e[0])", "if (true || !is_numeric(e[0])",
     ["test_guest_unlocks_for_everyone"]),
    ("facts are not world facts", STORY,
     "for (var i = 0; i < array_length(hu); i++) facts[$ hu[i]] = true; } catch (e) {}", "} catch (e) {}",
     ["test_guest_unlocks_for_everyone"]),
    ("own share never written", STORY, "    try { mistrimulti_heart_unlocks_local(); } catch (e) {}", "",
     ["test_guest_unlocks_for_everyone"]),
    ("a heart event read by a world gate becomes a world scene", STORY,
     "        if (mistrimulti_story_heart_scene(name)) personal = true;\n", "",
     ["test_eight_hearts_world_but_never_history"]),
]

originals = {HU: HU.read_text(), STORY: STORY.read_text()}
bad = 0
try:
    for name, path, old, new, tests in MUTATIONS:
        text = originals[path]
        if text.count(old) != 1:
            print("MISSING PATTERN:", name)
            bad += 1
            continue
        path.write_text(text.replace(old, new, 1))
        out = subprocess.run([sys.executable, "test_heart_unlocks.py"] + tests, cwd=ROOT / "tests", capture_output=True, text=True,
                             timeout=900)
        path.write_text(text)
        caught = out.returncode != 0
        print(("caught " if caught else "NOT CAUGHT ") + name)
        bad += 0 if caught else 1
finally:
    for path, text in originals.items():
        path.write_text(text)
print("%d/%d caught" % (len(MUTATIONS) - bad, len(MUTATIONS)))
sys.exit(1 if bad else 0)
