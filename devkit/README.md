# MistriaMulti dev kit (testing only)

A separate MOMI mod with shortcuts for testing multiplayer in the real game. It is **not** in the release: `scripts/make-release.sh`
and `Install-Mod.bat` only ship `mod/mistrimulti`. Install it next to MistriaMulti on test machines with
`scripts/Install-DevKit.ps1`, tick it in MOMI, press Install. Remove it the same way (untick, Install).

| Key | Who | What |
| --- | --- | --- |
| Ctrl+F5 | host or single player | the game's own "full start" farm: crops, fruit trees, a large coop and a large barn with every kind of animal, a greenhouse and a mini museum. Sleep once so it is saved, then let guests join. |
| Ctrl+F4 | anyone | a ranch kit (hay, feed, treats, seeds, two chests, an auto feeder, a seesaw) and 5000 gold |

With the MMAPI debug agent on (`"debug_enabled": true` in `mod_data/mmapi/mmapi.json`) the same commands are debug functions,
so `scripts/mmdev.py` can drive a game through its `control.json`: `mmdev.full_start`, `mmdev.kit`, `mmdev.give(item, count)`,
`mmdev.state()` (place, gold, inventory, buildings and their animals), `mmdev.goto(place)` and `mmdev.bugger(command)`, which runs
any command of the game's own debug console (for example `ranching pet_all`, `new_day`, `clock jump ...`).
