# Mines sync: shared run and floors, monsters (health, movement, projectiles, children), rocks, chests and ladders

`mod/mistrimulti/gml/MistriMultiDungeon.gml`, on the event layer (`docs/EVENT-LAYER.md`). Tests: `tests/test_dungeon.py`
(about 20 s, no ports) and `tests/mutate_dungeon.py`. What was seen in the real game is in the
[real-game results](COVERAGE.md#real-game-results-december-2026-test-pass); the logic and
wiring are tested with the engine stubbed, and [Assumptions](#assumptions-about-the-game-to-verify) lists everything that
still has to be checked there. The Farm package leaves the mines out on purpose (its location list skips
`LocationId.Dungeon`); this file is the mines' counterpart. Containers already seeds treasure-chest and rock loot per
(host seed, source) (`docs/SYNC-CONTAINERS.md`); that stays as it is.

## What the game does (read from its scripts)

- `enter_dungeon()` makes an **itinerary** (a list with one `{ impl, gm_room, biome }` per floor, from `create_dungeon_itinerary`,
  which uses the game's unseeded random numbers and the player's own `has_seen_arena_level_today`) and a `DungeonRunner` that
  holds it. Every floor is a **premade GameMaker room**; `build_dungeon_room()` fills it with rocks, ore, chests, forageables, dig
  sites, fish, bugs and monsters by rolling `chance_percent()` and `get_candidate()` on every "chance" tile (some chances and
  candidates depend on the player's perks). Nothing is seeded, and nothing is saved: leaving the mines throws all of it away.
- A floor's **ladder** appears when the destroyed pieces add up (`DungeonRunner.ladder_score`: monsters and
  `ladder_candidate` rocks and breakables) to a needed score drawn at the room start (`random_range`).
- A monster is a per-game `par_monster` instance with its own state machine; its AI targets `obj_ari`, the local player. Each
  species takes damage in its own `step_end` (`hit_points -= tarball.damage`), starts its Dying state when the health is gone,
  and pays **drops, essence and combat xp to the local player** from the death poof (`create_drops_and_essence`).
- The elevator menu and the best depth reached (`MAXIMUM_REACHED_DUNGEON_LEVEL`) are per player; the Progress package already
  stores it in the player's record (`docs/SYNC-PROGRESS.md`: "each explorer unlocks their own elevator floors").

## Decisions

| Question | Decision |
| --- | --- |
| Same layout for everyone on a floor | **Both.** A host-chosen run seed feeds the game's own generator (`random_set_seed` in `dungeon.room_build_begin`, per (run, floor)); the first game on a floor then reports what was actually built, the host keeps it as the **floor record**, and every later arrival reconciles with the record. The seed makes the reconciliation small; the record makes it correct when the generator is not deterministic (perks and the player's collection change what it rolls). |
| Where the floor record lives | In the **host's memory** (not in the host's room): it works while the host is on another floor or at home. A guest may found a floor; the host stores and arbitrates. |
| Movement of monsters | **One game per floor decides where they are** (the floor's authority: the host if it is on the floor, otherwise the lowest slot there). Its game runs the monsters' AI as ever and streams their place and animation in its peer frame at 10 Hz; every other game keeps its own copies, with their own AI running, and puts each one where the authority has it. A copy that is aggro on a follower's own player shows its own animation and strikes from where it is shown (section "Monster movement"). |
| Health, death | **Host-owned.** Every hit is reported, the host adds them up, and a game's copy never dies by itself. |
| Who is credited for a kill, drops, xp | **The killer: the player whose report takes the host's health to zero or below** (last hit, decided by the host in arrival order). That game's copy dies the normal way, so the drops, the essence, the combat xp, the kill count and the `monsters_killed` quest counters are that player's own, once. Every other game removes its copy without drops (`skip_destroy_logic`), but counts its share of the ladder score. Not pooled: the drops are physical items created in one game's room, and xp is a local stat. |
| Rocks, ore, chests, forageables, dig sites | **Host-owned, like the Farm package's nodes.** A swing or press that would yield something is asked of the host first; one game gets the yield. Hit points are pooled. Anything else that disappears (a bomb, a sword on a pot) is reported afterwards and removed everywhere. |
| Ladder | One per floor, in the place the first game that earned it put it (the host's record). |
| Elevator, depth record | Personal. Taking the elevator starts at any floor of the run that is going on; the best depth stays in each player's own record. |
| How long a run lives | Until nobody has been in the mines for 5 s, or the day changes (unless a guest is inside already). Floors keep their state meanwhile (leave and come back, other players arrive later). The next entry gets a new seed, a new itinerary and untouched floors, as in the game. |
| Different floors | Independent: a record per (run, floor). Players on different floors never see each other (the mines' room key carries the run and floor, `mistrimulti_room_key()`). |
| Projectiles | **Seen by everybody, real only where they were fired.** Every game puts its own monsters' projectiles in its peer frame; the others draw them as harmless pictures (section "Monster projectiles"). |
| Monsters born on the floor | **Shared.** The sap's children are announced by the game whose copy split, added to the record by the host and spawned in every game (section "Monsters born on the floor"). |
| Not shared | Side rooms (treasure, ritual), fish and bugs, ground patches (the shroom's hot patch, the sap's sticky patch) and items spawned after the floor was built. The game's own rules apply there. The arena floor **is** shared (below); the seal, priestess and Seridia rooms have nothing to share but keep the run alive, and so do the side rooms. |

## The run

The host picks a **run** (a random id and seed) when its mines code first runs and sends `dg_run` to everybody (to a game that
joins, from `on_peer`). Both are known to every game **before** anyone enters, because a floor is built within a few frames of
the transition and no round trip fits in between.

`dungeon.runner_created` (event; the runner is already built and the first `goto_gm_room` has not run): the game's own,
unseeded itinerary is replaced by `create_dungeon_itinerary(count)` run again under `random_set_seed(hash(run seed, "itinerary"))`
(with `has_seen_arena_level_today` forced to false for the call and restored). The runner's side rooms stay as they were
(they depend on the player's perks and are the player's own).

**0.4.17 to 0.4.20 shared no floor in the real game.** The room list was sorted with `<` on strings, which the runtime does not have
("bad binary op"), so no game joined the run. 0.4.21 compares with `mistrimulti_text_before`, and the test harness refuses `<` on strings.

`dungeon.room_build_begin` (event): if the floor is shareable (no side room, not a special room, the run is
known and the host is reachable), `random_set_seed(hash(run seed, "floor:" + floor))`. `dungeon.floor_built` calls `randomize()`,
so the game's own randomness resumes before anything else rolls.

The host ends the run when `at[]` (who is on which floor) has been empty for 300 frames (5 s), or at `game.new_day` when no
guest is in `at[]`. Every game runs its own `new_day()` when its player leaves the end-of-day screens (docs/SYNC-CLOCK.md), so a
guest can wake and walk into the mines before the host's day starts; a new run then would unshare that guest's floor and send
the host to other floors. That run ends like any other, once the mine is empty.

`at[]` must be right for that: a guest is counted in a seal room or a side room too (`here` with `sp: true`, below), a guest's
`here` counts even from a frame that says `active: false` (Boot marks a game not active for a second after every room change,
and the room-build hook announces leaving a floor and arriving in a seal or side room exactly then; other requests from such
frames are still refused), and only a leave (`on_peer(slot, false)`) forgets a slot: the event layer reports a join after it
delivered the frame's events, so a joiner's first `here` (a guest inside the mines that sees a restarted host, or comes back
after an outage) may already have been answered in the same tick.

## The floor record

A game that has built a shareable floor asks `dg_act` / `here` one tick after `dungeon.floor_built` (the runner has finished its
room start by then). The host answers:

| Answer | Meaning |
| --- | --- |
| `found` | No record yet. This game is the **founder**: it captures its room and sends it. |
| `wait` | Another game is founding it right now. Ask again in half a second. |
| `snap` | A record exists. The host streams it (`dg_snap` events, targeted, 50 entries per slice, two events a tick, never with 24 or more events backlogged); the host's own game reads it directly. |
| `stale` / `off` | The run is over or unknown, or this game built another GameMaker room for that floor number (its itinerary disagreed): the floor is **not shared**. |

**Capture.** Every `obj_node_renderer` node that is a rock, ore, breakable (pot, chest), forageable or live dig site becomes
`[object name, x, y, hit points, open]`, every `par_monster` becomes `[monster name, spawn x, spawn y, health]` (a monster is known
by the pixel position it was spawned at, `original_spawn_pos`), plus the header `{ need (ladder score needed), lad (ladder tile),
rv (record revision) }`. Up to 800 nodes and 200 monsters. A founding host stores it directly; a founding guest sends it in
ordered slices as requests (exactly once, in order). A founder that stalls for 10 s loses the claim.

**Reconcile** (a game that is not the founder, and a founder after a host restart): the game's `ladder_score_needed` becomes the
record's; every shared node the record does not hold is erased with the game's own `erase_object_node_by_parent` (which also adds
its ladder score, as in the game); every record node the room lacks is built (`GRID.write_node`; forageables with
`CropFlag.FORAGEABLE | SPAWN_GROWN`); hit points and open chests are copied; every monster the record does not hold is removed
without drops, every missing one is spawned (`spawn_monster`), and health is copied. The natural ladder spawn is held back while
this runs (`dungeon.ladder_spawn` guard) and the record's ladder is built, if there is one.

**Results that arrive meanwhile.** Every mutation the host makes bumps the record's revision `v` and carries it. A game that is
waiting for the record keeps the results it receives (at most 300) and, after reconciling, replays those newer than the record's
revision. Nothing is lost between the snapshot and "live".

Until a game is live on its floor it plays a fresh build, where the monsters others killed and the rocks they broke are still
there, and anything it takes that the record still holds comes back with the record. So the floor is **held** meanwhile, for at
most 5 s (`MISTRIMULTI_DG_HOLD`, counted from the arrival or from a rejoin): every copy is capped at one hit point (it cannot die;
the founder's own hits are reported once it is live, a non-founder's are lost), pickaxe and shovel swings at shared rocks and dig
sites do nothing, and chests and forageables are refused. The `combat.damage` filter runs for every damage receiver, and only a
monster has hit points: a monster projectile's receiver (its parent is the projectile, `obj_monster_clod_projectile.gml` line 54)
or a trigger's is left to the game, so a shot swatted back meanwhile is reflected as ever and costs the mines nothing (reading
hit points it does not have threw, and 40 such errors switched the mines sync off for the session). The wait is Boot's room
settling (one second, during which the mines tick does not run) plus the round trip and the stream. A host that takes longer
than 5 s (paused, hung, overloaded) leaves the floor to the game's rules for the rest of the wait, so a player is never left with
monsters that cannot die.

## Monsters

```text
tool/spell hit --> combat.damage (filter): note the full damage, deal at most hp - 1       (so no copy dies by itself;
                                           at 1 health a quarter point, so a hit still shows)
species step_end takes what it takes (a shell or an invulnerable phase takes nothing)
next frame, monster.step_end: health below what was expected = damage taken
        --> dg_act / hit { floor, monster key, noted damage if the species took what it was given, else health lost }
host:   hp -= d. If hp <= 0 the monster is removed from the record and the reporter is the killer: { dead, k: slot }
result to everybody: { hp } or { dead, k }
        every copy: hit_points = hp (at least 1)
        dead, killer's copy: hit_points = 0 -> the game's own Dying state: drops, essence, xp, kill count, ladder score
        dead, other copies: skip_destroy_logic, instance_destroy, a death poof effect, ladder score
```

- **Simultaneous kills.** Two lethal reports reach the host one after the other; the first is the killer, the second finds the
  monster gone (`dead`, no killer) and its sender's copy is removed with no drops. Tested with three games striking at the same
  moment, under 8-25 % loss and duplication.
- **Damage over time** (venom) is reported by the same step hook; the tick that kills makes its reporter the killer.
- **Hits the species ignores** (the mushroom's shell, aerial phases) are not reported, because the health did not change. The
  hook reports what the copy actually lost, not what was thrown at it.
- **Species with their own damage rule.** A rock clod loses 1 to a sword whatever the sword's damage (only its own stones, fire
  breath and instant kills hurt it fully: `obj_monster_clod.gml` step_end), a sap with hyper armor loses 1, a petrified cat twice
  the hit (`obj_monster_sap.gml`, `obj_monster_cat.gml`). The filter notes both the hit's size and what it gave the species after the
  cap. A copy that lost exactly what it was given takes hits as they come, so the full size counts (the cap may have kept some
  back); a copy that lost something else applied its own rule, so what it lost counts. (The full size was counted for every hit
  before, so a 16 hp clod died to two copper-sword blows instead of sixteen.) Left over: a clod at 2 health given 1 looks like a
  species that takes hits as they come and dies to that blow, one blow early.
- **The last health point.** A copy at 1 health has no whole point left under the cap, so a hit there is dealt as a quarter of
  a point: the species takes it or ignores it as usual, and a hit it took kills (it was capped to 0 before, so a monster worn
  down to exactly 1, say a 65 hp mite and a copper sword, could never be killed). The damage number of that last hit reads 0.25.
- **Health shown elsewhere.** Every copy follows the host's health: when another player wounds the monster your copy's health
  drops (no flinch, no damage number), and it dies when the host says so.
- Monsters born after the floor was captured (the sap's children) are added to the record: see "Monsters born on the floor".

## Monster movement (authority and followers)

Until this part the only thing shared about monsters was their health. Now where they are comes from one game per floor.

```text
authority game (host if on the floor, else lowest slot there)      every other game on the floor
  species AI runs as in the game, chasing its own player             species AI also runs (its own player, its own timers)
  every 6 ticks: dm.m = [ [spawn x, spawn y, x, y, dir,             every frame, monster.step_end:
      fsm state, image index, hidden, z], ... ] (max 40)               x, y  = eased between the last two samples
  peer frame field dm  ------------ helper, host relay ------------>   dir, sprite (from the state), frame = the authority's
                                                                       ... unless the copy is aggro on this game's own player
```

- **Election, with no message**: every live game puts `dm = { t, k }` in its peer frame (`k` is the floor key `run:floor`, `t` a counter,
  moving 10 times a second on the authority and once a second on the others). Every game computes the authority from the frames
  it sees: the lowest slot among itself (if it is `live` on the floor) and the peers whose frame says the same `k`, whose frame is
  active, and whose counter changed in the last 4 s. The host is slot 0, so it wins whenever it is on the floor; a game that is
  still loading its record is not live and is never elected; a game whose frame froze is dropped after 4 s, a game that left
  the floor stops sending `dm` and is dropped at once. When the elected slot changes, followers forget their targets and
  the old authority's copies go back to their own AI for the moment.
- **Why the peer frame and not events.** A position is worth nothing a second later, and the reliable event layer re-sends
  everything not yet acknowledged, in order, and counts against the 512-event queue. The peer frame is the latest-wins snapshot
  the helper already moves 20 times a second to every player (and the host relays to the other guests), so a lost sample
  is replaced by the next one 100 ms later and nothing queues up. It only goes to games that read the frame; games on other
  floors ignore `dm` (its `k` is not theirs).
- **Budget.** At most 40 monsters per frame, 9 small integers each (about 40 bytes of JSON, 1.6 KB at most) on top of the
  frame's other fields. `mistrimulti_events_encode` already drops queued events to keep the whole frame under 16 KB, so a big
  `dm` costs event throughput, never a lost frame. A floor with more than 40 monsters rotates through them (each is sent
  every other frame at 80 monsters, and so on). Followers that have not heard of a copy for 2 s let its own AI run again.
- **Followers**: `monster.step_end` (the hook the health code already uses) sets `x` and `y` of the copy each frame to the point
  between where it was when the sample arrived and the sample (taking as long as the previous gap, 3 to 12 ticks; a jump of
  more than 96 pixels snaps). Unless `aggro` (the copy is awake for this game's player), it also takes the authority's facing,
  the sprite of the authority's state (`config.sprite_catalogue[state][cardinal]`, never a raw asset id from the network),
  the animation frame whenever the sprite changes or a sample arrives, and the hidden flag (a mite under ground).
- **Damage to a follower**: the copy keeps its own AI, so when it is awake for the follower's player it winds up and strikes
  with its own animation, from the place where it is shown, and the game's own tarball hurts that player. Nothing is sent. The
  authority's player is hurt by the authority's copy. A follower standing next to a monster the authority is chasing across
  the room therefore gets hit by a copy that is already next to it, with the normal wind-up.
- **Projectiles** are created by the AI of whichever game's copy fires them (a follower's copy that is awake for the follower's
  player fires at the follower's player) and are shown to the others as ghosts: next section.
- **Death**: unchanged. A killed copy leaves `d.mons` and `d.ikeys`, so it is no longer moved; the killer's copy dies the
  game's way where it stands.

## Monsters: what is shared, what each game does itself

| Aspect | Shared? | How / where each game decides (game file:line) |
| --- | --- | --- |
| Health, death, killer, drops | Yes, host-owned | Every copy capped at hp - 1; the host adds up the reports (section "Monsters") |
| Position | Yes, from the authority | Eased between 10 Hz samples on followers (`mistrimulti_dg_follow`); the species' own movement in `step` is overridden at `monster.step_end` (`par_monster.gml` line 294) |
| Facing, state sprite, frame, hidden, z | Yes, from the authority, unless the copy is aggro on the follower's own player | Then the follower's own AI animates it (aggro: `par_monster.gml` line 243) |
| AI and targeting | Each game's own | Every species aims at `obj_ari`, the local player (`obj_monster_bat.gml` line 98, `obj_monster_cat.gml` line 67, `obj_monster_enchantern.gml` line 191, `obj_monster_spirit.gml` line 45). Followers keep their AI running: it decides when a copy strikes the follower |
| Melee strikes and damage to a player | Each game's own | The tarball of the copy in the hurt player's game (`obj_monster_cat.gml` line 126, `obj_monster_clod.gml` line 399) |
| Projectiles | Seen by all, real in the firing game | Section "Monster projectiles" |
| Ground patches, mimic bite, other effects | No | `obj_monster_shroom.gml` line 252, `obj_monster_sap.gml` line 364, `obj_monster_mimic.gml` line 122, the mite's spikes (`obj_monster_mite.gml` line 83), the sonic boom of a bat's attack (`obj_monster_bat_sonic_attack.gml` line 73): drawn only in the game whose copy made them |
| Monsters born on the floor (sap's children) | Yes | Section "Monsters born on the floor" (`obj_monster_sap.gml` lines 482-512) |
| Knockback and flinch from a hit | No | Applied to the struck copy only (`calculate_knockback`, e.g. `obj_monster_bat.gml` lines 489-495, `obj_monster_sap.gml` line 614); on a follower the next followed frame overrides it |
| Status effects (venom, frozen) | Damage yes, look no | Venom's damage is reported (`monster.step_end`); the tint and the slow-down are the hit game's own |

## Monster projectiles

Read from the scripts: a projectile is an instance created by the species' AI (`obj_monster_spirit.gml` line 29 `generate_fireball`,
`obj_monster_enchantern.gml` line 204, `obj_monster_clod.gml` lines 262-314 and 497, `obj_monster_bat.gml` lines 309-356). It aims at
`obj_ari`, the local player (the spirit's fireball even turns towards `obj_ari` every step, `obj_monster_spirit_projectile.gml` line 105),
and its tarball hurts that player only. So a projectile belongs to the game that fired it: the authority's copies fire at the
authority's player, a follower's copy that is awake for the follower fires at the follower.

```text
every live game, every 6 ticks:  dm.q = counter, dm.p = [[id, x, y, angle, name], ...] (at most 16), dm.pn = [sprite names] (at most 8)
every other game on the floor:   a new q from that slot -> each entry moves or creates a ghost (obj_sprite_renderer with that sprite)
                                 an entry the newer frame no longer lists -> its ghost goes;  no new sample for 0.4 s -> it goes
every game frame (Boot):         each ghost = last sample + its speed (from the last two samples) for at most 12 ticks,
                                 plus what is left of the gap to where it was shown (fades over 6 ticks, so it never jumps)
```

- **Ghosts are pictures**: `obj_sprite_renderer` (the object the mite uses for its spikes) has no tarball, no receiver, no light and no
  sound. Nobody is hurt by a ghost, and a ghost cannot be reflected or hit. What hurts a player is the projectile fired in that
  player's own game, as before ("a monster attacking player B is resolved for B").
- **Names, not asset ids**: the frame carries the sprite's name (`asset_to_string`), and the receiver only accepts names that start
  with `spr_monster_` or `spr_fx_monster_` and that `try_string_to_asset` finds. Entries are checked like the monster stream (5 whole
  numbers in range, a name index that exists); a frame with more than 16 entries or 8 names is ignored.
- **Lists**: the projectile objects of `objects/Combat` (`obj_monster_spirit_projectile`, `obj_monster_enchantern_projectile`,
  `obj_monster_clod_projectile`, `obj_monster_clod_bomb`, `obj_monster_bat_sonic_attack`). Ghosts are never listed, so nothing echoes.
  A spirit's belt (the fireballs that circle it while it winds up, `obj_monster_spirit.gml` lines 194-229) is not listed either:
  a copy that winds up for a follower's own player draws its own belt, and two belts round one spirit would look wrong. A
  follower watching the authority being attacked sees the fireballs from the moment they are launched.
- **Contained**: the projectile code runs in its own `try`. A failure (an object or sprite call that does not behave as read)
  is traced (`dgshot`), and after 3 the projectiles are switched off in that game, with their ghosts; it never counts against
  the mines' own error limit, so kills, rocks and movement go on.
- **Budget**: at most 16 entries of 5 small integers and 8 names, about 0.8 KB, every frame of a game that has projectiles out; `q`
  (a few bytes) always. At most 64 ghosts are drawn. The frame stays under 16 KB together with the monster stream (1.6 KB at most).
- **Lag**: ghosts are drawn about as late as the monsters (0.1 to 0.2 s), so a shot leaves the monster where you see it.

## Monsters born on the floor

The sap splits when it dies: its Splitting state (`obj_monster_sap.gml` lines 428-432 and 482-512) spawns `sap_children` children at
its own place with `spawn_monster` (line 504), sets `skip_destroy_logic` on them (line 507: they give no ladder score or kill count)
and destroys itself. Only the killer's copy dies the game's way, so only the killer's game splits.

```text
killer's game, monster.step_end:  a monster it does not track, alive, with skip_destroy_logic set -> born here
     key: its place, moved 1 px at a time until no living or dead monster of the floor has it (never a multiple of 8,
          where the generator spawns); original_spawn_pos becomes that key; tracked at once (its hits are reported)
     dg_act / add { x, y, n: species, hp } --> host: known species, place free (alive or dead), at most 200 monsters
                                                 record += [n, x, y, hp, 1] (1: a child), rev++
     result to everybody: { add, m, x, y, n, hp } --> every other live game: spawn_monster(x, y), skip_destroy_logic, track
```

- From then on a child is a monster of the record like any other: health pooled, one killer, followed from the authority, captured
  with its child flag when a restarted host's floor is founded again, spawned for a game that arrives later.
- **Ladder score**: the game removes a child without score (`skip_destroy_logic`); `mistrimulti_dg_silent_kill` now leaves the
  score of such a monster out too, so every game's score stays equal.
- A refused add (the place was taken in the same instant, the floor is full) leaves the child to the game that made it, unshared.
- On the other games a child starts in its species' first state at its birth place; the leap of the birth game's children
  (their Attack state towards a spot beside the sap) is seen there through the authority's stream only when the authority is
  the game where the sap split.
- The rock stack's top half (`obj_monster_rock_stack.gml` line 86) is created with the bottom one during the build and is in the
  record from the start; monsters the game deletes on creation (a second mite or mimic, a third cat or spirit) never reach a step.

## The arena floor

The arena (`DungeonImpl.Enemy`, a floor that appears at most once a day) is not a wave fight in this build: its monsters are
placed by `build_dungeon_room` from the ImplEnemy chance tiles like the others (including the "mini boss" spawn tiles, which only
pick ordinary monster species), and the scene `arena` only closes the ladder and the reward chest and dims the lights;
`Game` runs `arena_end` when `instance_number(par_monster)` reaches 0. So it needs no special code: it is shared like any other floor
(`MISTRIMULTI_DG_ARENA`, true; set it to false to leave the arena to each game). One record, shared health, one killer per monster
(drops, xp and the kill count to that player), and since every other game removes its copy without drops, every game's last
monster disappears together and `arena_end` runs on each game. The reward chest is **not** in the record: every game writes
its own (gold or silver by its own roll, kept as the trapdoor's `linked_chest`) and its own `arena_end` scene opens it, so
each player there gets a reward of their own.

**Once a day.** The game offers the arena once a day: `create_dungeon_itinerary` leaves it out once `has_seen_arena_level_today`
is set, and `DungeonRunner.on_room_start` sets it on the arena floor. The run's itinerary is drawn with the flag forced off (so
it is the same for everybody), and a player can walk back into the run's arena (up the ladder and down again while another
player keeps the run, or by the elevator) or meet another arena in the next run. A cleared arena ends again on arrival, so its
chest paid on every visit. Now `dungeon.room_build_begin` reads the flag before the game sets it (`d.ar`): a player who had an
arena today before this one still sees the fight end and the ladder open, but the chest the `arena_end` scene unlocks is shown
open at once (`mistrimulti_dg_arena_step`, every frame), so its opening never ends in loot. A player who had no arena today
still gets one reward, also on arriving at an arena the others cleared.

## Boss, seal and priestess floors

Read from the scripts (1.0.8):

- **There is no boss monster.** `MonsterId` has the same ordinary species everywhere (bat, cat, clod, enchantern, mimic, mite,
  rock stack, sap, shroom, spirit, ...). The "mini boss" is a spawn tile type that picks one of those. Boss health, one kill
  and shared encounters therefore are the monster rules above.
- **Floors 20, 40, 60, 80 (the water, earth, fire and ruins seals), 90 (the priestess's quarters) and 100 (Seridia's chamber)** are
  fixed rooms with a tablet and an altar (`obj_seal_tablet`, `obj_seal_altar`), quest items and `MIST` cutscenes. They have no
  `build_dungeon_room` pass (`is_special_dungeon_room`) and no monsters. Their state is the quest log, the story flags and
  `SEAL_INVENTORIES`, none of it a property of the room (the Story and Progress packages own quests and the seals are part of
  the host save). So there is nothing for the mines code to record or reconcile there, and the cutscenes remain each player's
  own.
- **What did need fixing**: a game inside such a room is not "on a floor", so the host forgot it, and 5 s later (the empty-mine
  rule) the run ended: a player reading the tablet for a minute came out to a new run, `here` on the next floor answered `stale`,
  and every floor below was unshared for that player. Now the game tells the host, with `here` and `sp: true`, that it is in a
  special room of the run: the host keeps it in `at[]` (no floor record), the run lives while anyone is there, and leaving the
  mines from the room (or going down) updates it. A restarted host is told again and adopts the run. A side room (treasure,
  ritual) and an unshared arena are announced the same way: the player's own room, still inside the run.
- **Different floors**: the same rules as any floors. A player in a seal room and a player on the floor above are on different
  floors; each sees only the ghosts that are in their own room (the seal rooms have their own location ids, so two players in
  the same seal room see each other as in any other room).

## Nodes

| Thing | Local effect first? | Rule |
| --- | --- | --- |
| Rock, ore (pickaxe) | No. `tool.targets` takes the cell out of the swing; the request goes out when the swing is final (charged tools: when released) | The host replays `pick_node`'s damage rules on the record (quality gate, `hp -= min(damage, hp)`). The requester then brings its node to the pre-state and runs the **game's own `pick_node`** with the swing's modifier, so drops, perks, xp and stamina are its own. Other games get the new hit points or the removal. |
| Dig site (shovel or pickaxe) | No | One game digs; the others lose the site. |
| Chest (press, sword or fire) | No. `object.interact` claims a press, `object.chest_open_guard` a slash | The first one opens it; the game's own `interact` runs for that player (the opening animation is left to finish: its end drops the loot); the others see it open. |
| Forageable (press) | No | One game gathers it. |
| Breakables (pots), rocks broken by bombs, anything else | Yes | The game acts; the scan (every 10 frames) sees the node gone and reports it; the host removes it from the record; the others erase it. If two games break it in the same instant both get the drops: the one case that is not exactly once. |

The host keeps the record's node state per node (hit points, open). Two games chipping one rock add up: three hit points, two
swings of two, the second swing breaks it, one yield.

## Ladders

`dungeon.ladder_spawn` is a guard: while a room is being reconciled it vetoes the natural spawn; once the floor's ladder is known
(from the record or from a result) it vetoes every other spawn; and when a live game earns the ladder it reports the place
(`lad`), the first report wins, and the other games spawn theirs at that place (`spawn_ladder(x, y)` with the same inputs).
Because every game counts the same removals (its own kills, the others' kills silently, nodes erased by `erase_object_node_data`),
the scores agree and usually every game spawns at the same place anyway. When two games earn it in the same instant the loser
keeps a ladder at its own place (rare; the record says where the others go).

## Leaving, rejoining, passing out, the host

| Situation | What happens |
| --- | --- |
| A player leaves the mines (ladder up, pass-out at 2 AM, death, teleport) | The tick sees the location is no longer `LocationId.Dungeon` and sends `here` with floor -1; the host forgets where the player is. The floor records stay. |
| The same player comes back in the same run | Joins the run that is going on (the seed is the same, so the itinerary is the same); reconciles with the record: broken rocks stay broken, dead monsters stay dead, hurt monsters stay hurt. |
| Everybody has left | After 5 s the run ends and the host sends a new one; the next entry gets other floors. |
| The host leaves the mines, or goes to bed | Nothing changes: the record is in memory, and the host's own game is just another player. |
| A guest cut off from the host | The grace period is 5 s (counted every frame by `mistrimulti_dungeon_step`: the bridge tick of the features stops while the guest's record session is paused); then the floor is unshared in that game (monsters become killable by themselves again). A short loss only delays results. On return (`on_gap`) the game asks for the record again. A longer loss that ends within the 20 s before the guest goes to the title (`MISTRIMULTI_GUESTSAVE_GRACE_LOST`, the same session resumes) takes the floor up again (`d.back`, `mistrimulti_dg_resume`): the game asks with `rj` as a game already inside the run, is held until the record is back (as after any arrival, so a rock or monster the others took meanwhile does not pay it a second time), reconciles with the record and is met there again. What its room held when the floor was unshared (`d.kept`) and has lost since, the player took alone and was paid for then: reconcile does not build or spawn it again but reports it, a node with `gone`, a monster with `gone` and `m` (removed from the record and from every other game without drops), a chest it opened with `use` (others see it open). Before, the record rebuilt all of it in that room, so a player who pulled the cable on every floor mined, picked and killed everything twice; a host that ended the empty run meanwhile and has not used its new one adopts the guest's run, and the guest founds the floor again. Before, the floor stayed the guest's own until the next one: the players did not see each other there, and every monster, rock and chest on it could be taken once on each side. |
| The host game restarts | It knows nothing. Guests inside the mines see the new host (`on_peer`) and ask again with `rj`: a host nobody has used yet **adopts the run** the guests are in, the first of them founds each floor from what its room holds *now* (the dead stay dead), and the others reconcile. Requests in flight are reported lost by the event layer and are not replayed. |
| A guest game restarts | A new event stream; it is a new player (a late arrival). |
| The day changes | The host starts a new run, unless a guest is inside already (it woke before the host's `new_day()`); that run ends once the mine is empty. A guest still in the mines on the old day (held in a menu at 2 am while the host's 60 s timeout ended the day) keeps the run too, until it passes out. |
| Player in a side room (treasure, ritual) | That room is the game's own; the player is not "on" a shared floor, but is still in the run (`here` with `sp`, as in a seal room), so the run does not end under a player who is alone in the mines and stays there more than 5 s. Before, it did: the floor after the side room answered `stale`, and every floor below was that player's own, where nobody who came down later met it. |
| The host's mines switch themselves off (40 errors) | The host answers every mines request with `off`: a guest arriving on a floor, or live on one, unshares it and plays it by the game's rules (it used to wait for a record for ever, its chests refused, or keep monsters only the host could let die). |

## Events

| Kind | Direction | Content |
| --- | --- | --- |
| `dg_run` | host -> everyone, or one game from `on_peer` | `{ run, seed }` |
| `dg_act` (request) | any game -> host | `o`: `here`, `man`, `hit`, `pick`, `dig`, `use`, `gone`, `lad`, `add` plus `run`, `f` (floor) and the fields of the operation. The host's own game uses the same path. |
| result of `dg_act` | host -> everyone | Small: `{ ok, o, run, f, v, ... }` (monster key and health or death and killer; node cell and hit points or removal; ladder place). Applied by every game that is live on that floor; kept by games that are waiting for their record. The requester's own part (the engine action) runs from its reply. |
| `dg_snap` | host -> one game | A slice of the floor record: `{ run, f, i, n, nd, mo, h? }` |
| peer frame `dm` | every live game, in its own frame (not an event) | `{ t, k, q }`, and on the authority `a: 1, m: [[sx, sy, x, y, dir, state, frame, hidden, z], ...]` (at most 40). Followers check the array length, every entry (9 whole numbers in range) and the floor key; entries naming no copy are ignored, and only the elected authority's `m` is read. With projectiles out: `p: [[id, x, y, angle, name index], ...]` (at most 16) and `pn: [sprite names]` (at most 8), read from every game on the floor. |
| `add` (in `dg_act`) | the game whose sap split -> host; result to everybody | `{ x, y, n, hp }`; result `{ ok, o: "add", m, x, y, n, hp, k, v }`. Floor records hold children as `[name, x, y, hp, 1]`. |
| `gone` with `m` (in `dg_act`) | a guest whose floor was taken up again after an outage -> host; result to everybody | `{ m }` (a monster key of at most 32 characters): the monster it killed alone meanwhile. Result `{ ok, o: "gone", m, dead: 1, k: -1, v }`: every game removes its copy with no drops. |
| `here` with `sp: true` | any game -> host (request) | `{ run, seed, f, sp: true, rj }`: this game is in a special room or a side room of the run (no record). |
| any refusal with `off: true` | host -> requester | The host's mines are switched off: the requester unshares its floor. |

Every field is checked by type, whole numbers and range before use: run and seed 1 to 2^31, floor 0 to 1000, cells 0 to 4000,
health 1 to 100000, damage 1 to 5000 per report, 50 entries per slice, known object and monster names only. The host answers
requests only from an `active` peer that the host has placed on that floor of that run. It does **not** verify reach, the player's
tool, or that a hit was really struck (a hostile guest can kill monsters and take rocks anywhere on a floor it is on; the same
trust level as the rest of the player data). It can also add monsters to its floor with `add` (known species only, on free
places, at most 200 monsters on a floor).

## Hooks

| Hook | Use |
| --- | --- |
| `dungeon.runner_created` (event) | Replace the itinerary with the run's. |
| `dungeon.room_build_begin`, `dungeon.floor_built` (events) | Seed the generator for the floor, then restore the game's randomness; start asking the host. |
| `dungeon.ladder_spawn` (guard) | One ladder, in the record's place. |
| `combat.damage` (filter) | Note the hit and cap what a copy can lose. |
| `monster.step_end` (event) | Report the health a copy lost; on a follower, move the copy to the authority's place; announce a monster born on the floor. Hot path: the first checks are a struct lookup and a comparison. |
| Boot's every-frame step (`mistrimulti_dungeon_step`) | Move the other games' projectile ghosts (returns at once when there are none). |
| `tool.targets` (filter) | Take pickaxe and shovel swings at shared rocks and dig sites out of the swing and ask the host. |
| `object.interact` (override) | Claim chest and forageable presses. |
| `object.chest_open_guard` (guard) | Claim a chest a sword or fire would open. |
| `game.new_day` (event) | The host starts a new run. |

All are in `requires_hooks`. Considered and not used: `monster.spawn` (it could cancel or move spawns, but the spawn set is
reconciled after the build, which also covers the record's own state), `monster.death` (fires after the drops are paid, so it
cannot gate them), `combat.damage_resolved` (fires before the species decides whether to take the damage; the health delta is
the better signal), `dungeon.side_room_range` and `interact.ladder_down_action` / `interact.elevator_action` (nothing to block),
`dungeon.treasure_chest` and `items.treasure_distribution` (Containers' loot seeds already make chest loot a function of the host
seed and the chest's place).

A small edit in the Containers package follows from this one: `__mistrimulti_dr_room()` (MistriMultiDrops.gml) returned the
location for the mines (a dungeon grid has no `dyn_index`), so items dropped in the mines were published to the host and shown on
**every** floor of every player. It now returns -1 for `LocationId.Dungeon`: items in the mines stay with the player who dropped
them. Sharing them per floor would need the floor in the entry's key.

## Assumptions about the game, to verify

Everything was read from the game's scripts (`enter_dungeon.gml`, `DungeonRunner.gml`, `build_dungeon_room.gml`, `par_monster.gml`,
the species, `obj_damage_receiver.gml`, `MonsterUtils.gml`, `GridUtils.gml`, `Pick.gml`, `Interact.gml`, `Breakables.gml`) and the
MMAPI hook pages. In order of risk:

1. **`create_dungeon_itinerary` is deterministic under `random_set_seed`.** It uses `List.shuffle`, `choose_random` and
   `HistoricalVotes.get_candidate`; if any of them draws from something other than GameMaker's `random` (or caches state between
   runs, like the vote dampening), two games get different itineraries. The room-name check then keeps their floors **apart**
   (unshared, with a log of nothing) instead of corrupting them, and the whole mines are simply unshared. Fallback if this
   fails: the host sends its first itinerary's `gm_room` names in `dg_run` and `runner_created` rebuilds the runner's list from
   them (it needs a name -> room lookup the scripts do not obviously have).
2. **`build_dungeon_room` is close to deterministic under `random_set_seed`.** Perks (`Treasured`, `FantasticFinds`,
   `HasVoidSight`) and collections change what it rolls and so shift the rest of the sequence. This is why the record exists. If
   the stream shifts a lot, many nodes pop in and out on arrival (visible, but correct). Required for full determinism: a seam
   around the per-tile roll so each tile can be seeded on its own (`dungeon.spawn_roll`), which the hook catalog does not have.
3. **`erase_object_node_by_parent` adds ladder score** (`GridUtils.gml` line 402, `DUNGEON_RUNNER.on_object_destroy`) and so
   does `DungeonRunner.on_monster_destroy`, called by hand for remote kills. Reconcile relies on it for the score.
4. **`combat.damage` sees the same tarball instance the species reads afterwards** and `tarball.damage` is what the species
   subtracts (`hit_points -= next_dmg.tarball.damage`, read in the species' `step_end` after `try_take_damage`). A species that
   reads damage some other way keeps dying locally; the verdict of the host would then arrive too late for it.
5. **Every species starts dying when its health is set to 0.** Read for the mite (`if hit_points > 0 { take damage } else if
   state != Dying { change_state(Dying) }`); every other species in `objects/Combat` has the same `hit_points > 0` guard
   (found by search; their dying branches were not all read), and the statue and the tome have their own handling.
   `mon.hit_points = 0` from a result is the only way the killer's copy dies.
6. **`monster.step_end` fires after `process_status` and before the species' damage check in the same `step_end`** (the hook page
   says: end of par_monster's end step; the species call `event_inherit` first). If the order is the other way round, venom could
   kill a copy locally before it is reported.
7. **`skip_destroy_logic = true; instance_destroy(mon)` is a clean silent removal**: the species' `destroy` calls the parent
   `destroy`, which returns before `on_monster_destroy`, the kill stat and `killed_by_ari`. `create_animation_effect(x, y, depth,
   spr_fx_small_monster_death_poof)` is a harmless stand-in for the poof.
8. **`monster.original_spawn_pos`** (a `Vec2` set in `par_monster` create) is the spawn position and unique per monster on a
   floor. Only monsters alive one tick after `dungeon.floor_built` are shared.
9. **`tool.targets`, `object.interact`, `pick_node` / `shovel_node` / `interact` from a mod tick, `TangoDoppel`, `GRID.write_node`**
   behave as the Farm package assumes (`docs/SYNC-FARM.md`, assumptions 1 to 4 and 10). Quality gates and `hp -= min(damage,
   hp)` are replayed from `Pick.gml`; a difference shows as a corrected node.
10. **`obj_node_renderer` instances have a `node`**, one per shared node (rocks, breakables, crops, dig sites), and
    `GRID.node_parent[ni] == node` identifies a live node. Chests have `prototype.chest` and `is_open`, and a renderer with
    `set_sprite` and `image_speed` (as `create_breakable_renderer` uses).
11. **`dungeon.ladder_spawn`'s `ctx.x` / `ctx.y` are the inputs of `spawn_ladder`**, which finds a free position by spiral from
    them; calling it with the same inputs on another game gives the same place if the grids agree around it.
12. **`asset_to_string(room())`** names the GameMaker room (as `DungeonRunner` uses it in an assertion).
13. **`MonsterId.LEN`, `monster_id_to_string`, `spawn_monster(x, y, id)`, `object_id_to_string`, `try_string_to_object_id`,
    `NODE_PROTOTYPES[id].chest / .minimum_quality`** exist as used (the first four are used by the Progress and Farm packages).
14. **`is_special_dungeon_room(room())`** is true for the seal rooms and the priestess and Seridia rooms; those have no
    `build_dungeon_room` pass and static grids.
15. **Cost:** capture and reconcile loop over all `obj_node_renderer` and `par_monster` instances once per arrival; the scan loops
    over at most 800 registered nodes every 10 frames; `monster.step_end` does one string, one struct lookup and one comparison
    per monster per frame, plus (followers) a second lookup and a few multiplications. The authority builds up to 40 entries every
    6 ticks. Measure in a big floor.
16. **`mon.x` / `mon.y` can be written from `monster.step_end`** and stay (the species' own `step` moved them earlier in the frame,
    `movement_and_collide` moves from the new place next frame; the damage receiver copies its parent's position in its own step, so
    the hurtbox lags the picture by one frame). Species with their own movement code (the mite snaps to a 16 px grid, jumps to the
    player in `Windup`, sap and bat use `z` and projectiles) are overridden the same way; the ones that move in `Windup`/`Attack`
    are overridden back each frame.
17. **`par_monster` fields**: `aggro` (set in `step_begin`), `dir`, `image_index`, `sprite_index`, `z`, `draw_y_offset`,
    `fsm.current_state_id()`, `config.sprite_catalogue[state][cardinal]`, `get_cardinal()`, `set_state_sprite(reset, state)` and
    `calculate_flipper()` exist as in `par_monster.gml`; `spr_nothing` is an asset a mod can name; `inst[$ "name"]` works on
    instances.
18. **The 16 KB frame has room.** `dm` is at most about 1.7 KB, added after the frame's other fields and before the events are
    fitted. The helper relays guest frames to the other guests unchanged (new fields included), and `mistrimulti_read_peers` keeps
    unknown fields in `r.peers[i]`.
19. **`par_monster.step_end` runs 60 times a second** (game step), so followers move the copy every step; the easing uses `r.ticks`
    (the mod's 60 Hz tick count), which advances at the same rate.
20. **Arena**: `Game`'s check (`instance_number(par_monster) == 0` and `obj_ari.is_in_normal_state()`) fires `arena_end` on every game
    once its last copy is gone; a late joiner into a cleared arena reaches that state at once; the ladder (`obj_dungeon_ladder_down`
    exists from the start, closed by the scene) and the locked reward chest (a Breakable with a chest, in the record as a node)
    survive the reconcile. Not read in detail: `MIST` scene `arena` and `arena_end` are data, not GML.
21. **Special rooms**: `dungeon.room_build_begin` is emitted for them (`on_dungeon_enter` runs for every dungeon room) with
    `is_special_dungeon_room(room())` true, and `DUNGEON_RUNNER` stays set while inside and is `undefined` after
    `on_dungeon_exit`, which is how leaving the mines from there is noticed.
22. JSON numbers survive `json_stringify` / `json_parse` as whole numbers; `typeof(true)` is `"bool"` after `json_parse`.
23. **Projectile ghosts**: `with (obj_monster_spirit_projectile)` (and the four other projectile objects) lists the live projectiles;
    `asset_to_string(sprite_index)` gives the sprite's name and `try_string_to_asset(name)` the sprite (or undefined);
    `instance_create_depth(x, y, get_instance_depth(y), obj_sprite_renderer, { sprite_index })` draws the sprite with the default
    draw and animates it (`image_speed` 1), and `image_angle` turns it. A clod bomb's sprite comes from its creator; if a projectile
    has a sprite whose name has neither prefix, it is simply not shown elsewhere.
24. **The sap's children**: `skip_destroy_logic` is set right after `spawn_monster` (line 507), before the child's first
    `step_end`, and no other live monster has it set (the cat, mimic, mite, rock stack and spirit set it only to destroy themselves
    at once). `original_spawn_pos` is a struct whose `x` / `y` can be written. A sapling's own config has `sap_children` 0.

## Known limitations

- **Movement follows the authority's game, which simulates against the authority's player only.** The monsters chase the
  authority's player; the other players are not targets of the AI, so a follower can run past a monster that never turns,
  until it comes within the copy's aggro radius for the follower's own player (then the follower's copy wakes up and strikes
  from where it is shown). Monsters that the authority's player is far from are idle in the authority's game and so idle
  everywhere, unless a follower walks up to them.
- **Projectiles are pictures elsewhere.** A follower sees the authority's shots as ghosts that cannot hurt it; the shots that can hurt
  it are the ones its own copies fire at it. Two players next to one spirit therefore each see two fireballs: the one aimed at them
  (real) and the one aimed at the other (a ghost). Ground patches (the shroom's hot patch, the sap's sticky patch) and the mimic's
  bite are not shown elsewhere.
- **Knockback and flinch from another game's hit are not shown.** A follower's hit knocks its own copy back (`calculate_knockback`,
  e.g. `obj_monster_bat.gml` lines 489-495), but the next followed frame puts the copy back on the authority's track, and the
  authority's copy is never knocked back by a hit it did not take.
- **Switching authority** (the host arrives on or leaves the floor, the authority leaves or freezes) moves the copies to the
  new authority's places: a copy that is far away eases or snaps (96 pixels) to its place.
- **Hit feedback**: when someone else wounds a monster you see its health change (damage numbers only for your own hits) and
  it does not flinch.
- **The lethal blow lands one round trip late** (0.1 to 0.4 s; up to 50 ms more for the host). The monster stays at 1 health
  until the host decides.
- **The killer must still be on the floor.** If the killer left between its hit and the verdict (a fraction of a second), nobody
  gets the drops; the monster is gone.
- **Credit is last hit.** A player who does 90 % of the damage gets nothing if another lands the last 10 %.
- **Exactly once is guaranteed for monsters and for rocks, ore, dig sites, chests and forageables taken with the tools and
  presses above.** Pots, bombs and anything the hooks do not gate can be taken by two games in the same instant and pay twice.
- **Window before "live"**: the floor is held (above): damage dealt by a player who is not the founder before the record arrives
  is lost, and a monster can look hurt and then healed when the record comes. A host slower than 5 s ends the hold; after that,
  until the record arrives, a monster may die locally and come back from the record, and a rock may be mined locally and reappear.
  Pots and other things the hooks do not gate are not held.
- **An outage** (a guest that plays its floor alone for a while, then takes it up again): what the guest took alone pays once (it
  is reported when the floor is taken up again), but something the guest and another player both took meanwhile, one alone and
  one through the host, paid each of them. Damage the guest dealt alone to a monster or a rock that is still there is lost (the
  record's health is copied back).
- **Seal, priestess and Seridia rooms** have no encounter to share (see "Boss, seal and priestess floors"): each player's tablet
  donations, altar items and cutscenes are their own, and the tablets' offerings are not shared. Only the run is kept alive.
- **Side rooms** (treasure and ritual rooms, depending on perks) are per player; they only keep the run alive.
- **Fish and bugs** in the mines are per player.
- **Perks that affect combat** (`GenerousInDefeat`, `Treasured`, damage perks) work for the player who owns them, on their own
  copy; the host's accounting uses the damage reported, not the host's perks.
- **Damage taken** from monsters is local: the copy that is awake for your player, where you see it, hurts you; the authority's copy hurts the authority's player.
- A hostile guest can report any damage up to 5000 per hit and claim any node on its floor. Reach and tool ownership are not
  checked.
- Items dropped in the mines are not shared (they stay in the game that dropped them); see the Drops note above.

## Tests

`python3 tests/test_dungeon.py [name ...]` runs the real `MistriMultiDungeon.gml` on the real `MistriMultiEvents.gml` over the
simulated helpers and lossy network (`Mine` in the test models one game's floor with the rules of the game's scripts; the
generator draws from the same `random_set_seed` the GML sets, so a missing or wrong seed changes the layouts):

| Test | What it checks |
| --- | --- |
| same floor | One run seed gives all three games the same itinerary (their own unseeded ones differ) and the same floor; a game whose perk changes its build is reconciled; a guest can found a floor that the host and another guest then join |
| seed matters | Floors are seeded from (run seed, floor); another floor gives another layout |
| two players, one enemy | Health pooled; three simultaneous lethal blows give exactly one killer, one drop set, one xp award, one kill count; every copy removed; ladder scores equal everywhere; under 8 % loss and 6 % duplication |
| poison and late hit | Venom is reported through the step hook and the lethal tick makes its reporter the killer; a hit the species ignores is not reported |
| species' own damage | Sword blows on a clod cost it 1 each on every game, a petrified cat loses double; a blow worth the rest still kills once |
| last health point | Two monsters worn down to exactly 1 health: a hit the species ignores costs nothing, a hit it takes kills, once, for the striker |
| nodes | Rocks (chip, then break by two players at once: one yield), ore (refused with the weak pickaxe, taken with the better one), a chest, a herb and a dig site opened or taken by two players at once: one yield; a pot erased without the hooks is removed everywhere |
| ladder | A floor cleared by three players has one ladder, in the same place everywhere; a second claimant is vetoed; a late arrival builds it where the record says |
| floors apart, leave and rejoin | Three floors at once are independent and have distinct room keys; a player who leaves and returns finds the floor as it was; an empty mine ends the run and the next one is new |
| host away, host restart | The host leaving changes nothing for the others; a restarted host adopts the run, guests re-found their floors from what they hold, kills still resolve once |
| big floor, join during changes, results during a join | A floor of several slices founded by one of three simultaneous arrivals under 10 % loss; a game joining while others fight and mine; results received during a join are kept and replayed only when newer |
| unshared floors, different rooms | Side rooms, the arena, an unknown run, a lost host and a different GameMaker room leave the floor to the game |
| hostile input | Two dozen forged and malformed requests, slices and results; no change, no errors; off-floor, absurd and fractional hits refused |
| loss matrix | 15-25 % loss, 10-30 % duplication, a partition: every kill and every drop set exactly once, the same floor everywhere |
| followers move with the authority | Three games under 5 % loss: the host (on the floor) is the authority everywhere; the monsters it walks end up within 8 pixels in the other two, with the authority's sprite and facing; the followers' own AI never moves a copy; frames stay under 16 KB |
| authority election | Guests only: the lowest slot streams; the host arrives and takes over; the host leaves; the next one leaves; a game still loading its record is never the authority |
| follower keeps local threats | A follower's player next to a copy: the copy faces and shows its own animation, strikes from where it is shown, stays on the authority's track; the other copies follow; the authority's player is not hurt |
| stream budget and rotation | A floor of more than 40 monsters: a frame carries at most 40, rotation brings every monster along, inside the frame limit |
| silent authority, hostile streams | 16 malformed entries and 8 malformed frames from the authority, a non-authority's claims: nothing moves, no errors; a partitioned authority is replaced within 5 s |
| kills while following | A follower, another follower and the authority kill under 8 % loss and duplication: exactly one drop set per monster while copies are being moved |
| arena floor | `DungeonImpl.Enemy` floors are a shared record; every monster killed once; the floor empties on every game |
| arena reward once a day | Two players clear the arena: one reward each; a third with no arena today arrives later: its reward; one of the first two walks back in: the arena ends, the chest opens empty |
| projectiles seen by everybody | 5 % loss: the authority's and a follower's shots are drawn by the two other games within 30 px of their track, with their sprite; nobody draws its own; an ended shot goes within 0.25 s; a game that leaves takes its ghosts along; a non-monster sprite is never sent; a volley of 30 sends at most 16 a frame |
| hostile projectile streams | 14 malformed entries and 13 malformed frames (names of other sprites, unknown sprites, too many entries or names, no counter, another floor): no ghost, no error |
| projectile failures stay contained | The projectile list raising in one game: after 3 failures the projectiles stop there, its ghosts go, the mines' error count stays 0 and a kill still resolves once |
| monsters born on the floor | 8 % loss: a follower's sap splits into three children with keys of their own; every game and the record have them; a late arrival gets them; they follow the authority; four simultaneous killing blows: one drop set each, ladder scores equal and unchanged; a sap the host kills splits the same way; forged adds (unknown species, ranges, a living or a dead monster's place) refused |
| children after a host restart | The floor re-founded by a guest keeps its children as children; the new host's game spawns them; a kill is once and scores nothing |
| special rooms | Players inside a seal room keep the run for 12 s (longer than the empty-mine time), then go down and share the next floor; leaving the mines from a seal room is noticed; a restarted host adopts the run of a guest that is inside one, in several timings (the guest's announcement in the tick of its join is kept) |
| side room keeps the run | A guest alone in the mines spends 12 s in a side room: the run lives, the floor after it is shared and the host meets the guest there; leaving the mines from a side room is noticed |
| floor shared again after an outage | A guest cut off for 17 s (helper expiry, then the grace) plays its floor alone, then takes it up again when the host is back: live, the same room key, the same layout, a kill once; alone in the mines, the host takes the guest's run back and meets it there |
| taken alone in an outage pays once | Three games, 5 % loss: a guest cut off for 17 s mines a rock, picks a herb, digs a dig site, opens a chest and kills a monster alone; when its floor is taken up again none of it is built or spawned again, the host's record and both other games lose it (the chest open), ladder scores agree, nobody takes any of it again (one yield each, one drop set), and a later kill resolves once |
| a floor taken up again is held | The host mines a rock and kills a monster while a guest is cut off; right after the guest's floor is taken up again, before its record is back, the guest swings at that rock and strikes that monster in its own room: no second yield, no second drop set |
| new day with a guest inside | A guest in the mines before the host's `game.new_day` keeps its run and floor; the host joins it there; an empty mine still gets a new run at the next day |
| presence during room changes | With frames not active for a second after each room change: a guest that takes the elevator into a seal room, then side rooms, keeps the run alive; leaving the mines from a side room is told to the host and the empty mine ends the run |
| host's mines switched off | A guest live on a floor and a guest arriving on one unshare it: its monsters die by themselves, its chest opens |
| monsters and rocks before live | A late arrival hits a monster the host killed, one still alive, and mines the rock the host broke before the record arrives: one drop set, one rock yield |
| a frozen host releases the hold | The copies stay at one hit point for the hold only; after it a monster dies and a chest opens by the game's rules |
| projectiles swatted while held | A player hits 45 monster projectiles and 45 triggers while its floor is held: no mines error, each shot takes its blow, the floor's monsters are still held, then live and the same layout |
| an upload the host forgot | A founder whose slices are refused as gone founds the floor again |

`python3 tests/mutate_dungeon.py` breaks the GML in 87 ways (a copy that may die by itself, a hit on the last health point capped to nothing, a species' own damage rule overridden, a second arena reward in a day, a side room that lets the run end, a floor never taken up again after an outage, or not held then, what a guest took alone in an outage built, spawned or left shut again, a projectile swatted while held read as a monster, a guest that keeps waiting for a host whose mines are off, a new day that ends the run of a guest inside, a monster or rock taken before live, a hold that never ends, a remote kill that pays, nobody credited,
no seeding, no reconcile, no replay of results, a run that never ends, unchecked ranges, followers that do not move, a host that is not preferred, a frozen authority that is never replaced, an unbounded or non-rotating stream, an unshared arena, special rooms that are not announced, ghosts that are not drawn, moved or removed, any sprite name accepted, a projectile failure that switches the mines off, births not announced, children sharing a key or scoring for the ladder, a record that forgets which monsters are children, ...) and fails if any test still passes.

The test driver models Boot's room settling (a game's frames say `active: false` for 60 ticks after a room change and the mines
tick waits meanwhile). The tests cannot show that GameMaker runs the GML like the interpreter, that the hooks behave as assumed above, or the frame time.

## Checklist in the game

Two instances (host and guest), the same save, both with a few perks different if you can (Treasured, Fantastic Finds).

1. Host and guest enter the mines from the entrance at once. Floor 1 looks the same (rocks, chests, monsters). Take the
   F8 status and `mistrimulti.dungeon` (debug agent): `run` and `my_run` are equal, `st` is `live`, `floors` lists one record.
2. Descend together a few floors by the ladder. Same floors, same rooms. Make one player's perk different: nodes pop in or out
   within a second of arriving, then agree.
3. Both hit the same monster: its health bar and damage numbers follow; one player gets the drops and the combat xp, not both.
   Watch the other player's monster disappear in a puff.
4. Both strike at the same time with a killing blow (use a weak monster): exactly one set of drops. Repeat ten times.
5. Venom or fire on a monster: it takes the damage and dies once.
6. Mushroom monsters (shell): hitting the shell does not hurt it on the other player's screen either.
7. Both pick the same rock with the pickaxe, then an ore with a too-weak pickaxe (refused), then the same chest, a herb and a dig
   site: one yield each, the other player's node disappears or opens.
8. Clear a floor together: one ladder, in one place. Take it separately and together.
9. Different floors: one player goes down, the other stays; neither sees the other's ghost. The second goes down later: the
   floor is as the first left it (rocks broken, monsters dead).
10. One player leaves the mines and comes back: same floor, same state. Both leave, wait 10 s, enter: new floors.
11. Pass out at 2 AM in the mines (or die) and walk back in the next day: a new run.
11b. End the day; the guest clicks through its end-of-day screens first and walks into the mines while the host still reads its
    summary: when the host's day starts the guest's floor stays shared (`st` stays `live`, `run` unchanged), and the host
    walking in later reaches the guest's floors.
11c. Follow the other player down the ladder and hit a monster it already killed (or mine a rock it broke) at once on arrival:
    nothing drops, the monster stays at one health until it vanishes a moment later.
12. The host walks out of the mines while the guest keeps fighting: kills and drops still work; the host walks back in and finds
    the floor as the guest left it.
13. Restart the host game while the guest is on floor 3, rejoin: the guest's floor stays alive, monsters killed before the
    restart stay dead.
14. Kill the guest's network for 15 s mid-fight; restore: the floor is brought up to date; with the host unreachable for longer
    the monsters become killable again.
15. Same floor, host and guest, a few monsters awake: walk the guest to one monster that is chasing the host. On the guest's screen the
    monster moves and animates about where the host sees it (a 0.1 s lag is normal); when the guest stands close, the monster turns,
    winds up and strikes at the guest from where it is; the guest's hit takes health off for both. The
    debug agent function `mistrimulti.dungeon` shows `au` (the authority slot: 0 while the host is on the floor) and `fol` (copies being followed).
16. Different order: the guest goes down first (it is then the authority), the host arrives later (the host takes over within a
    second; monsters do not teleport more than a few steps). The host leaves again, the guest streams once more. Kill the guest's
    game with the host on the floor: the host is alone, the monsters keep going.
17. A cave with many monsters (the arena, or a big floor): no visible stutter on the guest, no "update too large" notice (F8).
17a. Projectiles: let a flame spirit, an enchantern, a rock clod and an essence bat attack the host while the guest watches from
    a distance: the guest sees each shot leave the monster and fly (a little late, smoothly), and is never hurt by it; the debug
    agent's `ghosts` counts them. Then the other way round (the guest is attacked, the host watches). A shot that hits or burns out
    disappears on both screens.
17b. Kill a sap (guest, then host): the children appear on both screens at the same place, move together, and each dies once;
    the floor's ladder appears on both at the same time (`born` in the debug agent counts the children this game announced).
18. Seal rooms (floors 20 and 40 need a deep run; use the elevator or the debug jump), the priestess's quarters and Seridia's chamber:
    stand in the room for a minute in both games, read the tablet in one; take the ladder down together; the next floor is shared
    (same layout, `my_run` equal on both). Leave the mines from inside the room and come back later: a new run.
19. The arena floor (it appears once a day; the mines menu or the log shows it): both players enter, fight, kill the monsters; each
    monster is killed once, the last one ends the fight on both screens (ladder opens, chest unlocks); each player's own reward chest
    opens (it is not shared, so each player there gets a reward; a player who walks in after the fight gets one too). If this misbehaves, set `MISTRIMULTI_DG_ARENA` to false in `MistriMultiDungeon.gml` to return to separate arenas.
20. A treasure side room (with the perk): each player plays it alone and nothing breaks.
21. Frame time in a floor with many nodes during arrival and during a fight with 6 monsters.
22. Fail-soft: break a call on purpose with the debug agent; after 40 errors the feature switches itself off and the mines play
    as in the game.
