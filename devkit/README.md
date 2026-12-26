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

For a game nobody is at (a host in the background, where real key presses do not arrive):

- `mmdev.input(input, frames)` presses one of the game's inputs for `frames` frames (default 2): `interact` (E), `back`
  (Escape), `journal`, `up`/`down`/`left`/`right`, `jump`, `secondary`, `tool`, `throw`, `confirm`, `map`, `tab_left`,
  `tab_right`, `1`...`0`. It writes the key's state into the game's own `INPUT.raw_keyboard` right after the game read the
  real keyboard (on `game.clock_tick`, raised every frame from `CLOCK.update()`), so menus, dialogs ("I overslept...") and
  the player see it as typed. Example: `python scripts/mmdev.py call mmdev.input interact`.
- `mmdev.ui()` lists the open menus and the buttons in them (with the text near each); `mmdev.press(text or number)`
  presses one through its own tap callback.
- `mmdev.eod_next()` presses Next day on the end-of-day summary, `mmdev.tp(x, y)` moves the player, `mmdev.monsters()` lists
  the monsters of the room.

The runtime has no `keyboard_key_press` or `asset_get_index`, and `with (all)` fails, so the dev kit does not use them.
