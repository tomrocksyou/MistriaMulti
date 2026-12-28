# Per-player progress

What a player has earned (recipes, mail, quests, romance, ...) belongs to that player; the world belongs to the host. This page
audits everything the game saves, decides which side owns each part and why, and describes how the personal part is stored,
restored, committed with the host's save and kept consistent with the shared world.

Code: `mod/mistrimulti/gml/MistriMultiProgress.gml` (progress records, save commit, the romance registry), with small hooks in
`MistriMultiPlayerData.gml` (record schema), `MistriMultiPlayerSync.gml` (handshake and checkpoints) and `MistriMultiBoot.gml`.
It runs on the event layer (`docs/EVENT-LAYER.md`). The core character record is described in `docs/PLAYER-DATA.md`.

## Principles

- **The host owns the world.** Terrain, objects, containers, NPCs in the world, the museum, the house, the clock, the weather and
  the story are the host's save. Guests ask; they never write them.
- **Each player owns their character.** Inventory, money, skills, recipes, mail, relationships, personal quests, counters, seen
  flags are kept by the game that plays them and mirrored to the host's per-player record (a checkpoint about every five seconds).
  The host's copy is what comes back when the player returns, in any slot.
- **A new guest is a new character**, not a copy of the host: the game's new-game values for every personal field (default
  recipes, default cosmetics, starter inventory, an empty inbox with the first letters, no quests, no relationships). The
  only exception is the *seen cutscene history*, which starts as the host's: a story scene the host already played has had its
  effects on the world, and replaying it for a guest would apply them twice. The host's private romance scenes are left out of it
  (see [Same villager](#same-villager-decided)).
- **Fail soft and never overwrite what cannot be read.** Every network field is validated; a section the game cannot restore
  is not uploaded afterwards; a damaged host record is refused and recovered from its backup instead of being replaced.

## Audit

The game writes six files into a save: `header`, `gamedata`, `player`, `npcs`, `quests`, `game_stats` (plus `date_photos`, `info`,
`tallies` since 1.0.9, and one file per location grid). A guest starts from a copy of the host's save, so **every field below that is personal and not
carried yet is, for the guest, a copy of the host's value** (see [Known gaps](#known-gaps)). "Core" is the record of
`docs/PLAYER-DATA.md`; "progress" is the record of this page, in sections.

### `player` (`ARI`, saved by `SaveGame.gml`)

| Field | Owner | Carried by | Why |
| --- | --- | --- | --- |
| name, birthday, pronouns, selected preset (appearance) | personal | core `character` | identity |
| other saved presets (`presets`) | personal | not yet | outfit loadouts; the guest sees the host's list |
| farm_name | world | host save | the farm has one name; character creation keeps it locked |
| gold, essence, health, stamina, mana, free_baths | personal | core `stats` | gold is mirrored from the shared pool (`docs/SYNC-WALLET.md`); a record from an earlier day starts the day as the game's night leaves the player (`docs/PLAYER-DATA.md`) |
| renown (town rank) | **world** | host's total; core `stats.renown` mirrors what this game has applied | one rank for everyone (`docs/SYNC-RENOWN.md`) |
| inventory, armor | personal | core | a tool upgrade replaces the tool by a different item, so upgrades travel with the inventory |
| skill_xp, perks, spells_learned | personal | core | |
| status_effects, invulnerable_hits, ancient_inspiration_time, end_of_day_status | personal, transient | not carried | timed buffs and sleep-flow state; they end with the session |
| perks_active (perk toggles) | personal | progress `misc.perks_off` | |
| ate_perpetual_soup_today | personal, daily | progress `daily.soup` | |
| pinned_spell | personal | progress `misc.pinned` | |
| inbox (mail) | personal | progress `inbox` | each player has a mailbox |
| items_acquired (almanac) | personal | progress `almanac.acquired` | |
| items_sold, monsters_killed | personal | progress `almanac.sold/killed` | quest requirements compare against them |
| legendary_fish_caught, annual_item_purchase_bans | personal | progress `almanac` | |
| tutorials_seen | personal | progress `seen.tutorials` | a new player should see the tutorials |
| recipe_unlocks, recipes_created | personal | progress `recipes` | crafting and cooking unlocks |
| morning_recipe_unlocks | derived | recomputed on restore | the game recomputes it every morning |
| seen_cosmetics, cosmetic_unlocks | personal | progress `cosmetics.outfits/seen` | |
| animal_variant_unlocks, animal_cosmetic_unlocks, pet_cosmetic_sets_unlocked, pet_skin_unlocks | personal | progress `cosmetics` | what the player may adopt or place; the animals themselves are world |
| song_unlocks, song_overrides, dyn_song_overrides, bell_sound | personal | progress `cosmetics` | jukebox and bell settings |
| renown_reward_inventory | personal | progress `misc.renown_rewards` | every player gets the reward of each rank level from their own game, into their own renown chest |
| pending_renown_entries | personal queue | progress `misc.renown` | this player's own queued gains, drained into the shared total at the day rollover; the "carrier" entries that bring a game up to the total are derived and never stored (`docs/SYNC-RENOWN.md`) |
| quest_artifacts, crown_cooldown | personal | progress `misc` | per-player quest scores |
| date_history, date_unlocks, festival_date_partner | personal | progress `romance` | the festival partner (with `festival_day`) only on that festival's day: `Festival.end_day` clears it that night, and while it is set the game offers no other invitation and the shooting-star festival plays the date with that villager. A guest who quit or dropped before that night used to keep it for ever (`test_festival_date_partner_is_for_its_day`) |
| wedding_date, proposal_date, disable_break_ups(_letters), pending_child, children | personal | progress `romance` | see [Relationships](#relationships-and-romance) |
| mount | personal | progress `misc.mount` | |
| has_seen_treasure/ritual/arena_level_today, has_gossiped_today, used_object_today, has_left_house_today | personal, daily | progress `daily` | restored only for the day they were saved on |
| world_fountains, used_wishing_well, ate_soup | world | host save | discoveries of the shared world (the game only reads them when saving and loading) |
| lost_and_found | world | host save | a shared container |
| floorings, wallpapers, size_upgrade, upper_floor, home_variant | world | host save | one shared house |
| secret_narrows, secret_beach, secret_tower | world | host save | opened secret areas are changes to the shared map |
| last_bed_used, save_position | personal, not carried | not yet | they point into the shared house and need the sleep/position features |
| give_magic_key_seed | constant | none | always saved as `false` |

### `gamedata` (world file, with a few personal fields)

| Field | Owner | Carried by | Why |
| --- | --- | --- | --- |
| random_seed, dir, playtime, date, clock, weather, day_time_speed, pending_day_time_speed_change | world | host save | the shared clock and weather |
| all_unlocks, story_enabled | world | host save | game-mode switches |
| dynamic_grid_count, lost_items, props, farm_expanded, seals, pet, daycare, saturday_market_vendors, fish_trap_* | world | host save | objects, animals and containers of the farm |
| **museum_progress** | **world** | host save | **Decision: the museum is shared.** There is one building; its displays and set rewards belong to the farm. A guest's donation is a host request (`docs/SYNC-MUSEUM.md`): the host takes each item once, every guest shows the host's collection, a set's reward goes once per world to the player whose donation completed it, and the donor's renown stays personal (`pending_renown_entries`) |
| t2_world_facts, t2_expirator | mixed | see [World facts](#world-facts-t2) | |
| scene_history | personal | progress `seen.scenes` | includes romance scenes |
| scenes_played_today | personal, daily | progress `daily.scenes` | |
| maximum_mines_level | personal | progress `misc.mines_level` | each explorer unlocks their own elevator floors |
| active_mist_sight | personal, not carried | not yet | a vision setting |

### `npcs` (one entry per villager)

| Field | Owner | Carried by | Why |
| --- | --- | --- | --- |
| heart_points, gifts_given, known_gift_preferences, gift_flag, talk_flag, times_spoken_today | personal | core `relations` | friendship is between one player and one villager; the daily flags reset by day; the gift lists are kept by item name, as the game's own save keeps them |
| relationship status (`<npc>_status`) | personal | core `relations.status` | see [Relationships](#relationships-and-romance) |
| `<npc>_has_met`, `<npc>_is_ex` | personal | progress `romance.met/ex` | |
| animation, cardinality, outfit, current_activity, current_routine, location_position, schedule_name, had_arrived, simulated_distance_traveled, swap_schedule_request | world | host save | the villager's simulation (a future NPC feature) |

### `quests`

| Field | Owner | Carried by | Why |
| --- | --- | --- | --- |
| active and completed quests of category **crown, Tali, Stillwell, heart, fetch** (+ completion times, task blackboards) | personal | progress `quests` | personal errands and challenges |
| active and completed **story** quests | world | host save | the story is the world's: its rewards and effects change the shared map. Guests see the host's story state |
| manual_quest_unlocks, request_board_read_entries | personal | progress `quests` | |
| request_board | world | host save | the notice board is a shared object |
| `blackboard` of the quest log | unused | none | no gameplay script reads it |

### `game_stats` and the rest

| Field | Owner | Carried by | Why |
| --- | --- | --- | --- |
| enemies_killed, gross_essence, deaths, faints, bathhouse_uses, bugs_missed, fish_missed, cutscenes_skipped, npcs_spoken_to | personal | progress `counters` | read by achievements |
| `tallies` (1.0.9: `TALLIES`, totals the achievement and quest checks read) | personal | `gross_essence` and `enemies_killed` follow the `counters` on restore; the rest not yet | the game counts these two in `GAME_STATS` and `TALLIES` alike; the other tallies are totals of the logs below |
| the logs (items cooked/forged/eaten, fish and bugs caught, harvests, purchases, income, bedtimes, ...) | personal, not carried | not yet | unbounded lists; only their length matters to achievements |
| date_photos | personal, not carried | not yet | compressed images (large) |
| header, info | derived | none | rebuilt by the game |
| every location grid, the farm buffer, dynamic grids | world | host save | |

### World facts (T2)

The game keeps a store of named *world facts* that the dialogue and schedule data read. Most are derived from a field above and
rewritten by the game every morning (`T2R.update_daily`): quest facts, `had_item_*`, `cutscene_seen_*`, relationship facts,
children facts, skill levels. The mod restores the field and then **clears the facts the daily update would only ever set**
(for quests and cutscenes), writes `<npc>_has_met` / `<npc>_is_ex` / `<npc>_status` itself, and runs `T2R.update_daily()` once.
The gift facts `good_gifts_given`, `has_given_any_hated_gift` and `gave_<npc>_good_birthday_gift` are carried in the progress
section `gifts`. The wedding and family facts `wedding_flower_color`, `wedding_cake_flavor`, `wedding_dinner_dish` (the choices
the wedding scene shows, `setup_room.gml`), `post_10h_progression` (how far the wedding planning talks have come) and
`pending_stork_visit` (a child asked for; the stork dream `great_bird_1` plays at a night only while it is true, and the talk has
already taken the Mystical Feather) and `disabled_break_up_content` (the break-up choice the proposal writes, `AriUtils.gml`
`process_proposal`; the exes' break-up letters in `letters.toml` and talks in `break_up.c.toml` need it false) are carried in
the progress section `romance` (`facts`). Other facts that cannot be derived
from a field and that the data files write (date counters such as `da_<npc>_<date>`, dialogue progress) are personal in nature and
are **not carried**: a guest starts with the host's values.

The quest a festival starts and ends by itself is personal as well, whatever its category (section `quests`; an active one
carries the day it was captured and is only restored on that day).

## Relationships and romance

**Personal.** Friendship points, gift/talk flags, known preferences and the relationship status (best friend, dating, fiancé,
spouse) are the player's. Marriage and engagement dates, the date history, children, "met" and "ex" are the player's too. Each
player's game uses its own values for dialogue and prompts, so two players can have different hearts with the same villager.

**World.** The villager's body (where they walk, their schedule, outfit, animation, whether they are asleep) is simulated in every
game and steered by the host's plan (`docs/SYNC-STORY.md`). Each game's own relationship facts choose a villager's schedule, which
has two consequences that are by design:

- A villager lives in the farm house in the game of the player whose spouse they are. **Since the story sync every game also moves
  in the spouses of the other players** (the host's registry below says who is married to whom, a player who is away included), so
  a guest's spouse lives at the farm in every game, like the host's would; the spouse is still the guest's partner in dialogue and
  only in the guest's game. Details, the bed and the unverified assumptions: `docs/SYNC-STORY.md`, "Spouses of other players live
  at the farm".
- A guest's friendship, status and daily availability (`talk_flag`, `gift_flag`) are the guest's: talking to a villager once a day
  is per player; a villager is not "used up" for everybody.

**Shared hearts (world option, 0.3.1).** When the host starts a new world they choose *Hearts with villagers*: each
player's own (the default, recommended) or shared by everyone. With shared hearts the host's villagers hold the one value
per villager; a guest's gain (the game's `npc.heart_points` filter) is sent to the host (`heart_add`), added once and
broadcast (`hearts`), and a guest's own record no longer restores hearts. Relationship status, dates, marriage and heart
events stay per player (several players may still date and marry the same villager). Options are stored in
`worlds/<world>/options.json` on the host and sent in the host's frame (`o`). Code: `MistriMultiHearts.gml`; tests:
`test_event_features.py` (`test_shared_hearts`, `test_own_hearts`). A value a guest's game writes past that filter (a heart level set
by a cutscene) is noticed as a rise above the host's last value and shared too; a value lowered that way is not. The host keeps
such a value within the game's heart table (at most the last level's points, `npc_heart_level_to_points(10)`; up to 0.4.18 it took
anything up to 100000000), but not to one level per step: a scene may set two levels at once (`break_fire_seal`: Caldarus 4 -> 6,
Seridia 2 -> 4) (`test_shared_hearts_set_stays_in_the_heart_table`). A gain (`a`) may still be up to 5000 points, so a modified
guest can raise a villager to 10 hearts with one request either way (`docs/SECURITY.md`: what the protocol allows is not protected).

### Same villager (decided)

**Several players may date, get engaged to and marry the same villager**, each in their own game; nobody has to. (Before this change a
villager could be romantically involved with one player at a time; that rule, its greyed-out prompts and the downgrade of a later
claim are gone.)

Why this is safe, from the game's scripts (`gamesrc`): every romance decision reads the game's own relationship fact
`<npc>_status`, which is personal (core record `relations.status`):

| Game code | What it reads | So, with two players married to the same villager |
| --- | --- | --- |
| `Npc.is_spouse/is_fiance/is_dating/is_roommate` (`Npc.gml:614-637`), `Ari.spouse/fiance` (`Ari.gml:971-995`) | `<npc>_status` of this game | each player's game sees its own spouse; the others see a villager |
| proposal prompt (`par_NPC.gml:1211-1236`): ring, 10 hearts, dating, no fiancé or spouse | this player's status and hearts | each player proposes independently |
| `process_proposal`, wedding date picker (`AriUtils.gml:570-656`) | `ARI.proposal_date`, `ARI.wedding_date` (personal) | each player has their own wedding day |
| wedding: requested on waking when `CALENDAR.time == ARI.wedding_date` without an eligibility check (`AriUtils.gml:85-88`), sets `spouse` at its end (`Mist.gml:1012-1016`), ends the day (`Mist.gml:925-941`) | this player's fiancé | the second player's wedding plays in their own game only, like the first's; it ends that player's day (`docs/SYNC-CLOCK.md`: they wait for the host's day to end). A guest who missed the wedding morning (away, or joined that morning: the wake-up runs at the load, before the restore) would stay engaged forever, so the `romance` restore moves a past wedding day of a player who is still engaged to the next morning `date_eligible_for_wedding` allows (its proposal window ignored) (`mistrimulti_progress_missed_wedding`). The guest's load itself would run the wake-up with the *host's* wedding day and due child (the downloaded save is normally the host's end-of-day autosave, and `Game.gml` runs `load_game` and `TAXI.arrive` in one call): at `save.game_loaded` a guest's loader gives the player file without `wedding_date` and `pending_child` (`mistrimulti_progress_guest_load`), so the host's wedding or birth never plays in a guest's game. The same load the morning after the host's wedding would hand the guest the host's wedding photo (the scene stores `ARI.quest_artifacts` `wedding_photo_index`, `Mist.gml:1016`, and the wake-up gives the card and its popup, `AriUtils.gml:181-188`): that entry is left out of a guest's player file too (the guest's own quest artifacts come with its `misc` record; tests `test_guest_load_skips_the_hosts_wedding_photo`, `test_guest_load_skips_the_hosts_wedding_photo_at_the_next_wake_up`) |
| romantic-choice heart events (`romantic_choice_warning`; skipping one sets `best_friend` unless dating, `Mist.gml:557-571`) and every heart event (`check_cutscene_eligible` refuses a seen scene, `Mist.gml:288`) | this game's scene history | dating goes through the villager's heart events, so a new character must not inherit the host's (below) |
| roommate schedule and bed at a new day (`NpcDatabase.gml:321-345`, `roommate_to_sleep`, `spouse_wake_position`, `NpcUtils.gml:152-195`), bed offsets (`Furniture.gml:1925-1943`), `spouse_slept_in_double_bed_night_before` (`EndDay.gml:83-88`) | this game's spouse and `ARI.last_bed_used` (personal) | the villager sleeps next to *this* player's bed in each spouse's game |
| sleeping (`Interact.gml:720-731`, `MistriMultiClock.gml`), `held_child`, children (`Children.gml`, `NewDay.gml:184-189`, `Npc.gml:651-671`), spouse lines (`TextboxMenu.gml:214`), relationship page (`RelationshipsMenu.gml:16`) | this game's spouse and `ARI.children` (personal) | children, the spouse in the sleep scene, spouse dialogue and lunch/gifts (data files, keyed on the same facts) belong to each player in their own game |

**Decision.** In each player's own game the villager is that player's spouse, through the game's own code and nothing else. In
every other game the villager is housed at the farm as "the spouse of another player" (roommate schedule, never the bed when that
game's player has a spouse of their own; no spouse dialogue, gifts, kiss or children), exactly as a guest's spouse is today. The
villager's body is one: the host's day plan carries the roommate schedule, which every married player's game gives the villager
anyway. The wedding and the move-in (the roommate schedule from the next morning) are private to the player who marries.

This is the option that cannot corrupt anyone's data: the mod never writes a relationship status, a record or a host fact because of
another player (no downgrade, no revoke, no lock), the host's own romance lives only in the host's save, and every player's romance
lives only in their record. The alternatives were rejected: one shared spouse would need one game to write another player's
status; hiding the villager from the second player would break the first's game (the villager is one body).

**Prompts.** `dialogue.romance_prompt_guard` stays registered and never greys a prompt out. **`romance_revoke`** stays a known
event kind (so an older host's message is not an error) and is ignored.

**New characters and the host's romance scenes.** A new character starts with the host's cutscene history (a scene the host played
has had its effects on the world), but **without the host's private romance scenes**: a cutscene with a romantic choice, a heart
level change or the marriage-and-children test target, unless the world depends on it (a world gate reads it, it belongs to the main
or dragon story, removes objects or starts or advances a story quest). Otherwise a guest could never see a heart event the host
had seen, and could not date a villager the host dated. A cutscene whose requirements ask about the player's own romance or best
friend (`is_dating`, `is_dating_someone`, `is_partner`, `is_spouse`, `is_best_friend`, `has_spouse`, `has_fiance`, `has_best_friend`,
also inside "or" groups) is one of them too: `engagement_tutorial` (the only source of the engagement ring recipe scroll),
`elsie_dating_tutorial` (the Inn Menu and Picnic Set that unlock the first dates) and `great_bird_0` (the only source of the Mystical
Feather that starts a child) play once (`cutscenes.toml`), so a new character who inherited the host's viewing could never craft a
ring to propose, nor have a child. The host's first-time **festival dates** (the `cutscene` of every `npc_date.participants` entry in `festivals.toml`, e.g. `shooting_star_reina`) are left out too: `Festival.room_start` plays that scene only while it is not in the player's history, so a newcomer who invites the same villager would otherwise get the plain date and never its own first one (`test_new_character_without_the_hosts_festival_dates`). The story sync owns the classification and lends it to the progress
records (`story_new_character_scenes` in the runtime); without it (or if it fails) the whole history is kept as before.

**Existing guests who inherited the romance steps.** The filter acts only when a character is made, and a guest's `seen` record
replaces the game's history on every rejoin. A guest made before the filter knew the three romance steps (up to f8d3a28) kept the
host's viewing of `engagement_tutorial`, `elsie_dating_tutorial` and `great_bird_0` for good. So the host checks a guest's stored
record once, when the guest asks for it (`mistrimulti_progress_repair_steps`, before the record is sent), and takes a step out of
`seen.scenes` only when the record shows nothing that step gives: none of its items ever acquired (`almanac.acquired`) or carried
(core inventory and armor: the scroll, the ring, the Inn Menu, the Picnic Set, the feather), not the recipe it unlocks
(`engagement_ring` in `recipes`), not the dates (`inn_meal`, `deep_woods_picnic` in `romance.dates`), and for the engagement
tutorial no engagement or marriage (a `fiance` or `spouse` status, a proposal or wedding date), for the dream no child, pending
child or stork visit asked for. Anything at all keeps the scene. Before the record is changed, it is added to
`players/<id>.progress.json.steps` (`{ v: 1, copies: [{ dropped, record }] }`, up to 8 copies, the first one always kept), and the record
is then marked `seen.steps_checked: 1` (also when nothing was taken out), so the check never runs on it again; a new character's
`seen` is born with the mark. The guest keeps the mark in its runtime and sends it with every later `seen`, so an upload does not
drop it. A record restored from an older save's commit has no mark and is checked again. Never the host's own character (its
history is its save; a record under the host's identity is skipped), and a record without the evidence (no core record, a missing
section) is left as it is and checked the next time. Known limit: a guest who watched a step while its pockets were full, and never
picked the item up from the ground or the lost and found, gets the scene once more.

### Registry

The host keeps, derived from the records (the host's own relationships and every stored core record), two maps:

- `romance`: villager → **the list of players** dating, engaged to or married to them (information; the guests get it as `claims`).
- `romance_spouse`: villager → the list of players married to them, for the status "spouse" only. A player has **one** spouse (the
  first the records name; the game has one `ARI.spouse()`). The host's own spouse is included.

Both are rebuilt at every host session from the records (the order does not matter) and updated whenever a record is stored and
every second for the host. The `romance_claims` event carries them (`{ claims, spouses }`, sent to a game that joins and whenever
they change); a guest accepts at most 256 villagers, lists of at most 64 valid identities, and a spouse only if the claims name the
same player for that villager (`mistrimulti_romance_view`). `MistriMultiStory.gml` reads the spouses to house the spouses of other
players at the farm in every game. An entry stays while the player is away and ends only when the record says the marriage ended;
one player's divorce leaves the others' marriages to the same villager in place. Debug: `mistrimulti.progress` lists `romance`,
`spouses` and, on a guest, `romance_view`.

## Records

### Layout

The host stores, per world and player (`mod_data/mistrimulti/worlds/<world-key>/`):

```text
players/<identity>.json            core record (docs/PLAYER-DATA.md)
players/<identity>.progress.json   progress record, with .bak and .tmp
members.json                       the identities that have records (the host cannot list a folder)
commits/<save name>.json           records committed with a host save, with .bak (two generations)
commits/discarded.json             the records the last rollback replaced
```

A progress file is `{ "v": 1, "revision": n, "data": { "v": 1, "uid", "world", "sections": { ... } } }`.

### Sections (schema version 1)

| Section | Content |
| --- | --- |
| `recipes` | `unlocks`, `created`: item names |
| `almanac` | `acquired` (item names), `sold` and `killed` (name → count), `legendary` (seasons), `bans` (item names) |
| `seen` | `tutorials` (names), `scenes` (cutscene names, romance scenes included), optionally `steps_checked` (1: the record went through the check of the inherited romance steps above) |
| `cosmetics` | `outfits`, `seen`, `animal_variants`, `animal_cosmetics` (kind → names), `pet_sets`, `pet_skins`, `songs`, `song_overrides`, `dyn_song_overrides`, `bell_sound` |
| `romance` | `dates`, `history`, `wedding_date`, `proposal_date`, `no_break_ups`, `no_break_up_letters`, `festival_partner`, `festival_day`, `pending_child`, `children`, `met`, `ex`, optionally `facts` (the wedding and family world facts above, name -> value as the game wrote it, a new game's value left out; a fact the record lacks is restored with a new game's value) |
| `inbox` | `letters`: `{ path, read, items_taken }` |
| `quests` | `active` (`name`, `task`, `board`), `done`, `times`, `manual`, `board_read` (non-story quests only) |
| `counters` | `stats` (name → number), `spoken` (villager → number) |
| `misc` | `crown_cooldown`, `artifacts`, `pinned`, `perks_off`, `renown`, `renown_rewards`, `mount`, `mines_level` |
| `daily` | `day` plus today's flags; restored only when `day` is the current in-game day |
| `gifts` | optionally `good` (`good_gifts_given`), optionally `hated` (`has_given_any_hated_gift`), `birthday` (villager -> `gave_<npc>_good_birthday_gift`): world facts kept as the game wrote them (number or flag), unset ones left out; a record without the section restores none set |
| `story_rewards` | `init` (the ledger was seeded), `paid` (story quest -> level whose rewards this player has been given, 1 to 1000000, at most 2048 quests) optionally `view` (world cutscenes whose effects this player has been given but who has not watched them yet: scene -> game day, at most 64) and optionally `kit` (the first-day scenes whose starter kit this player was given, at most 16 names; missing = never given, nothing owed); see below |

**`story_rewards`** is not a field of the game's save: it is the player's ledger of story-step rewards (`docs/SYNC-STORY.md`, "Rewards
of a shared step"), kept in the world facts `mm_paid_<quest>` and `mm_paid_init`. Capture reads those facts for every story quest;
restore writes them (and clears the ones the record lacks, because a guest's world copy contains the host's), so a returning player
keeps their ledger in any slot, and it rides the host's save commit like the other sections. A record from before this section, and a
new character, restore `init: false`: the story sync seeds the ledger at the first pass, marking everything that exists then as
paid. The host's own ledger needs no section: the facts are saved with its world. `view` is the same idea for the story scenes
that every player watches themselves ("Cutscenes that every player watches" in `docs/SYNC-STORY.md`): it lives in the world fact
`mm_view` (text), is left out when empty, replaces the host's copy on restore, and a record without it holds no scene.

Everything is stored **by name**, written by the game's own `*_to_string` functions (and the game's own `serialize_array_bool`,
`Inbox.serialize`, `serialize_renown_entry`, `Inventory.serialize`), and restored through the inverse mapping, so a name this
game version does not know is dropped instead of crashing, and formats follow the game when it changes. Values whose inner format
belongs to the game (quest blackboards, quest artifacts, the mount) are accepted as plain JSON with bounded depth, size and numbers.

### Versioning and migration

- A section is added by adding it to `mistrimulti_progress_sections()`. An older record that lacks it restores that section as a new
  character's and uploads it at the first checkpoint, so adding sections needs no version change.
- A change that is not additive increments `MISTRIMULTI_PROGRESS_VERSION` and adds a conversion step to
  `mistrimulti_progress_migrate` (older envelope → current). A record written by a *newer* version is refused (never overwritten);
  sections this version does not know are dropped when a record is read.
- **From the old format** (a core record and no progress): the core record is restored exactly as before (no new character), the
  host answers "no progress yet", and the guest starts with a new character's progress, uploads it, and from then on the player has
  both records. Nothing of the core file is touched.

### Limits

| | |
| --- | --- |
| One section | 96 KiB of JSON |
| A whole progress record | 240 KiB (the blob limit of the event layer is 256 KiB) |
| Names | 1-96 characters; lists and maps are bounded per field (for example 8192 item names) |
| Writes | the host writes a player's progress at most once a second and pauses 2 s after a failed write |

An oversized section is never sent; the guest reports it and stops sending that section (the host keeps its copy).

## Synchronisation

| Kind | Direction | Meaning |
| --- | --- | --- |
| `progress_request` | guest → host | the core record is in; send my progress (`again: true`: after a connection drop, the answer may be lost) |
| `progress_start` | host → guest | no progress record yet: start as a new character |
| `progress_record` (blob) | host → guest | the stored record, delivered whole or not at all |
| `progress_update` (blob) | guest → host | the sections that changed since the last acknowledged upload, with revision n+1 |
| `progress_saved` | host → guest | revision n is stored |
| `progress_error` | host → guest | refused or needs recovery; names the offending section |
| `progress_flush` | host → guests | send your state now (a day ended, the host is about to save) |
| `romance_claims` | host → guests | the romance registry (`claims`, `spouses`: villager → players) |
| `romance_revoke` | (none) | sent by older versions (the one-partner rule); ignored |

1. The guest's core handshake is unchanged. After the core record (or "start") is applied, the guest sends `progress_request`.
   The host answers only for the identity its core handshake admitted (so duplicates and the host's own identity are refused once).
2. The guest becomes **playable only when both records are applied** (`player_ready`), so it never shows or uploads a half-loaded
   character. The restore validates the whole record first and then applies it section by section; a section that fails in the
   game is locked for the session so a half-restored state never overwrites the host's copy.
3. About every five seconds, together with the core checkpoint (and one at a time, so blobs never queue behind each other), the
   guest captures every section, compares it with what the host last acknowledged and uploads only the changed ones. The host
   merges them into the stored record, validates, writes `.tmp` then renames over the file (keeping the previous file as `.bak`),
   and answers `progress_saved`. Updates must arrive with revision n+1; a repeated one is only acknowledged again.
4. A refused section (the host answers `progress_error` with its name) is not sent again in this session; the others continue.

## Host save commit

The world is written only when the game saves, but player records are written every few seconds. A record newer than the save
that is reloaded later would give a player items that the reloaded world never handed out, so the two are committed together:

1. **Saving.** At `save.game_saving` (after every guard allowed the save, before the game writes anything) the host writes
   `commits/<save name>.json`: the current core and progress records of every known player, the in-game day and the world key.
   The previous commit of that save is kept as `.bak`. The write is a temporary file and a rename. Just before, `game.new_day`
   and `game.save_guard` ask guests to flush, so the commit holds the state of the last second or two rather than of the last
   checkpoint.
2. **Loading.** At `save.game_loaded` the host notes which save is coming in. When its world session starts (before any guest is
   admitted) the host looks for the commit of that save whose in-game day equals the loaded day (newest first, then the previous
   generation, which covers a crash between writing the commit and writing the save). If it finds one it first copies the
   records it is about to replace to `commits/discarded.json`, then writes the committed records over the working ones. A player
   whose current character changed after the save (the commit's `hist`, the newest generation of the player's character history,
   differs; docs/PLAYER-DATA.md, "Host reloads") has that character parked in the history first, so it can still be chosen.
   A player who joined after that save is in no commit: they keep character and progress, but their bag and worn items go
   back to what the host first saw (`players/<identity>.joined.json`), because the reloaded chests hold again whatever they
   took since. A new world, or a save without a
   matching commit, restores nothing (F8 shows "Player records may be newer than this save" when commits exist but none match).
3. The host's *own* character is inside its save file and needs no commit.

Result: reloading a host save, from the same slot or after a crash, brings the world and every player back to the same moment.

## Reconnect and identity

- Records are keyed by identity (Steam ID, or the persistent local identity), never by slot. A returning guest in any slot gets the
  same core and progress records back and does **not** create a character again (restoring clears the creation state).
- A different identity in the same slot gets its own records (a new character); it cannot see or touch another player's files.
- The same identity cannot be connected twice, and a guest cannot claim the host's identity (core handshake).
- Messages carry the sender's session; a blob for another session, identity or world is ignored.
- The UDP transport still does not authenticate a claimed Steam ID (docs/PLAYER-DATA.md).

## When something goes wrong

| Situation | Result |
| --- | --- |
| Guest crashes between checkpoints | The player returns to the last acknowledged checkpoint (at most about 5-10 s of progress is lost) |
| Network cut during an upload | Nothing is stored (blobs are all-or-nothing); the next checkpoint repeats it |
| Host disk fails between `.tmp` and the rename | The old record stays whole; the upload is retried after 2 s |
| Primary progress file damaged | The `.bak` copy is used; the next upload repairs the primary |
| Both copies unreadable, for another identity or world, or from a newer MistriaMulti | The guest waits with "The host progress record needs recovery"; nothing is overwritten. Restore the file from a backup or from `commits/` |
| Host crashes and the save is reloaded | Rollback to the save's commit; the newer records are kept in `commits/discarded.json` |
| The game rejects part of a record | That section is skipped (and not uploaded); F8 shows a message; the other sections work |
| An update fails validation on the host | `progress_error`; that section is not sent again this session |

## Known gaps

These are personal in nature and still **copied from the host's save** into a new guest's game (not carried):

- Villager dialogue counters and date counters that data files write as world facts (`da_<npc>_<date>`, ...).
- A guest whose character was made before per-player romance keeps the host's heart events and romantic choices that were copied into
  it then (they cannot be told apart from scenes the guest watched); 'New character' gives a clean history. The three romance steps
  (engagement tutorial, dating tutorial, family planning dream) are given back once (above).
- Other saved appearance presets, `last_bed_used`, `save_position`, `active_mist_sight`, transient buffs and `status_effects`.
- The statistics logs (cooked, caught, harvests, purchases, ...), so log-based achievements start from the host's totals. Their 1.0.9
  `TALLIES` totals (`gold_earned`, `items_cooked`, `fish_caught`, `crops_harvested`, ...) are the host's too; only `gross_essence`
  and `enemies_killed` are the player's (`mistrimulti_progress_restore_counters`).
- Date photos.
- Personal quests that need a world object (a turn-in box): on restore the current task is set up with the game's own
  `initialize_requirements_on_task` (once; not when this world copy already had the quest at that task), so the box is there to
  hand the quest in. What a guest had already put in a box is not kept (the box lives in the guest's own copy of the world).
- Records of players seen only by a version without this feature are not part of the commit until they rejoin once (the host cannot
  list the folder).
- Loading a save made before this feature has no commit: the working records are used as they are, once.
- Two saves of the same slot on the same in-game day, where the second is interrupted, restore the newer commit (same day, tiny
  difference).

## Assumptions about the game that could not be verified here

The mod runs only inside the game, and this work was written against the game's scripts and the MMAPI documentation without
being able to run either. Each of these must be confirmed in the game (the checklist below covers them):

1. `save.game_saving` and `save.game_loaded` fire as documented for the host's autosave and manual saves, and the loaded save's
   path gives the commit name (`game-<id>-autosave.sav` → `game-<id>-autosave_sav`).
2. Romance prompts and heart events depend only on this game's own relationship facts and scene history (the scripts say so; the
   dialogue and schedule data files could not be read): see [Same villager](#same-villager-decided).
3. `json_stringify` writes a struct member holding `undefined` as `null` and `json_parse` returns `undefined`/`pointer_null` for it
   (the code accepts both and an absent key).
4. `file_rename` replaces an existing file (the core record already relies on it), and `try_read_json_file` returns `undefined` for a
   missing or broken file.
5. The engine functions and names the code calls exist as in the scripts: `item_id_to_string`, `monster_id_to_string`,
   `season_to_string`, `tutorial_to_string`, `date_to_string`, `animal_kind_to_string`, `child_id_to_string`,
   `child_skin_tone_to_string`, `child_stage_to_string`, `child_location_to_string`, `utero_to_string`, `object_id_to_string`,
   `location_id_to_string`, `npc_id_to_string`, `perk_to_string`, `spell_to_string`, `sex_to_string`, `try_string_to_npc_id`, `serialize_array_bool`,
   `HashSetFromArray`, `MapWrap`, `List`, `Inventory`, `clone_value`, `opt_and_then`, `is_nullish`, `array_create_ext`,
   `default_cosmetic_unlocks`, `create_default_mount`, `report_children_facts`, `serialize_renown_entry`, `deserialize_renown_entry`,
   `ari_has_recipe_anywhere`, `Child`, `ActiveQuest`, `QUESTS`, `QUEST_LOG`, `LETTERS`, `MANUAL_QUEST_UNLOCKS`,
   `REQUEST_BOARD_READ_ENTRIES`, `GAME_STATS`, `RENOWN_REWARD_INVENTORY`, `MAXIMUM_REACHED_DUNGEON_LEVEL`, the `Utero`, `Sex`,
   `Tutorial`, `Date`, `ChildId`, `ChildStage`, `ChildSkinTone`, `ChildLocation`, `QuestCategory` enums (each with `LEN`).
6. Building an `ActiveQuest` directly (instead of `QUEST_LOG.start`) is enough for the quest log and menu to show and complete
   the quest; `Inbox.contents.clear()` followed by `deserialize` replaces the mailbox; `T2R.update_daily()` is safe to call while
   no cutscene runs; replacing `ARI.*` arrays and sets by new objects is safe (nothing caches the old ones).
7. A struct key is a valid name for `[$ name]` lookups with the names above; the `Date`/`Tutorial`/... names are unique.
8. The Rust-backed saver ignores nothing we rely on: this feature adds nothing to the game's own save files.
9. `T2R.read` of a world fact nobody wrote returns its `t2.meta.toml` default, and the data's `post_10h_progression = 0` test passes
   for the default `false` (the first wedding planning talk of a new game needs it); writing `undefined` leaves a fact unset.

## Tests

`python3 tests/test_progress.py` (about 3 minutes) runs the real GML of the progress, player-sync, player-data (storage) and
identity files over the event layer and its simulated network, with only the game faked: every section round trip, defaults,
validation of 43 malformed sections and records, migration, readiness gating, a new guest, delta uploads, returning guests in
other slots and accounts, gift facts and the wedding, family and break-up facts (a new character has none of the host's, a returning guest
gets its own, an older record loads), a core-only record, crash between checkpoints, damaged/foreign/newer records, an interrupted host write,
refused and oversized sections, protocol abuse and replays, the flush, the save commit and rollback (including restarts, missing,
damaged and foreign commits, two generations), the spouse
registry (only marriages, several players per villager, one spouse per player, break-ups, restarts, a player who is away, a late joiner, a hostile
list), the story-rewards ledger section (round trip, 12 malformed variants, empty for a new character, replacing the host's), a 134 KB
record in multi-chunk blobs, and a section that fails to restore. It also needs `python3 tests/test_event_features.py` and
`python3 tests/test_event_layer.py` to keep passing. `python3 tests/test_romance.py` covers the same villager: two players date and
marry them (lossy network), a guest marrying the host's spouse changes no host data and no other record, an old `romance_revoke`
is ignored, rejoin and host restarts (records in any order), a first spouse leaving while the second is away, a new character
without the host's romance scenes (heart events, and the engagement tutorial, dating tutorial and family planning dream), an existing
guest who inherited those three getting them back once with a copy of its record kept, while a guest who watched them (each kind of
evidence) and the host's own character stay untouched (`test_existing_guest_gets_back_the_romance_steps_it_inherited`), and the farm
house in `MistriMultiStory.gml`; `python3 tests/mutate_romance.py` breaks those
rules one at a time. None of this runs the real game.

## In-game checklist

Use two game installs (or one plus the `tests/test_live_game.py` peer), a host world on an autosave, `mistrimulti.progress` and
`mistrimulti.player_data` in the MMAPI debug console when it is enabled. Tick each item.

1. Startup: the log shows no error; the manifest hooks `save.game_saving`, `save.game_loaded`, `dialogue.romance_prompt_guard` are
   accepted by MOMI (the guard never locks anything).
2. **New guest.** Join; create the character. Check: default recipes only, empty quest log (story quests as the host), a welcome
   letter, tutorials appear, host-only unlocks (cosmetics, recipes) are absent. The guest becomes visible to the host only after the
   record loads.
3. **Checkpoint.** Craft with a new recipe, read a letter, sell items, kill a monster. Within ~10 s `mistrimulti.progress` on the guest
   shows `saved_revision == revision` and the host's `players/<id>.progress.json` changes (only those sections).
4. **Leave and rejoin** (same slot, another slot, game restart): the character, recipes, mail (read state), quests, almanac and
   counters come back without the character creator.
5. **Another account** in the same slot: new character, nothing of the first player.
6. **Quests.** Start and finish a fetch/heart quest on the guest: it is personal (the host's quest log is unchanged); a story
   quest advanced by the host shows as the host's on the guest after rejoining. Look at the quest menu for odd entries.
7. **Cutscenes.** A cutscene the host saw is not replayed for a new guest; a romance scene the guest plays is saved and not
   replayed after rejoining.
8. **Romance.** Guest A and guest B date the same villager: no pink prompt is greyed for either, and both stay "dating" after a
   rejoin. Both propose and marry (different wedding days): each wedding plays only in its player's game and ends that player's
   day. The next morning the villager sleeps next to A's bed in A's game and next to B's bed in B's game, and stands in the house in
   the host's game (or has the bed if the host has no spouse); spouse dialogue, lunch, gifts and the kiss appear only for A and B.
   `mistrimulti.progress` on the host lists both under `spouses`. A divorces: the villager stays at the farm (B's spouse). A guest
   marries the host's spouse: the host's game still treats them as its spouse. A new guest of a host who has seen a villager's
   heart events gets those heart events; of a host who is married, gets Elsie's dating tutorial (Inn Menu) once dating, the
   engagement tutorial (ring recipe) at 10 hearts and the great bird dream (Mystical Feather) once married. A guest made
   before the filter knew those three (up to f8d3a28), while the host had seen them: on its first rejoin the host log says
   "Romance steps inherited from the host taken out of ..." and `players/<id>.progress.json.steps` appears; the guest then gets
   each step it never had (and keeps any it had: an Inn Menu used, the ring recipe, an engagement); a second rejoin changes
   nothing. The full farm check is
   in `docs/SYNC-STORY.md`, checklist 23 to 30. Dating or engaged is
   not a spouse (`spouses` stays empty).
9. **Children / pending child** of a guest survive a rejoin; `report_children_facts` shows the right facts. A guest who gave the
   Mystical Feather to their spouse (family planning) and rejoins before sleeping still gets the stork dream that night. A guest
   who chose flowers, cake and dinner in the wedding planning talks and rejoins before the wedding sees those at the wedding (not
   the host's), and a new guest of a married host gets the planning talks once engaged. A guest who proposed with break-up
   letters turned off and rejoins gets no break-up letter from its exes the next morning.
10. **Host save commit.** Guests play; the host sleeps (autosave). Check `commits/game-<id>-autosave_sav.json` exists and holds the
    guests' records. Let a guest gain items, then kill the host game without saving and load that autosave: the guest returns to the
    committed state, and `commits/discarded.json` holds the newer one. Repeat with a manual slot.
11. **Damage.** With the host closed, damage the primary progress file: the guest still joins (from `.bak`). Damage both: the guest
    waits with the recovery message and nothing is overwritten.
12. **Size.** After a long session `mistrimulti.progress` sizes stay well under 96 KiB per section.
13. F8 shows a readable message for each failure above; the game never crashes; the debug console is not needed in normal play.
