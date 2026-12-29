# Player records

The host owns a separate record for each player in each hosted world. A world key
combines the host's stable identity with the game's saved world identifier. Player
slots are temporary network addresses; changing slots does not change the record.

A player has two records: the **core record** (this page: appearance, inventory, money,
skills, friendship) and the **progress record** (recipes, almanac, mail, personal quests,
romance and family, cosmetics, counters, daily flags). `docs/SYNC-PROGRESS.md` audits every
field the game saves, says which part is personal and which belongs to the world, and
describes the progress record, the host save commit and the romance registry.

Files live in the game's configuration directory:

```text
mod_data/mistrimulti/worlds/<world-key>/
    world.json
    roster.json
    members.json                              identities that have records
    players/<player-identity>.json            core record (+ .bak)
    players/<player-identity>.progress.json   progress record (+ .bak)
    players/<player-identity>.h1.json .. .h5.json   earlier characters of this identity in this world (the history)
    players/<player-identity>.swap.json       the current character, parked for the length of a swap
    commits/<save name>.json                  records committed with a host save (+ .bak)
    commits/discarded.json                    records replaced by the last rollback
```

The identity bindings (`trust.json`), the guest key store (`trust_keys.txt`) and the ban list (`deny.txt`) live one level up,
in `mod_data/mistrimulti/`, and apply to every world the host plays.

These files accompany the game save; they are not embedded in its `.sav` archive.
Back up or copy the matching world directory when moving the farm to another
computer. They contain account identifiers and character data and do not belong
in the source repository.

## Included data

- Name, pronouns, birthday and appearance.
- Inventory slots and equipment, including serialized item attributes. An item this game does not know (renamed or removed by
  a game update, or another mod's) stays in the record as written: the game's own loader makes it an Unknown Item when the record
  is restored (`LiveItem.gml`, `string_to_item_id_or_unknown`), as with its own saves, and its stack is checked against Unknown
  Item's. Such a slot used to make the whole record invalid, so the player could not rejoin and no later checkpoint was stored.
- Gold, essence, renown, health, stamina, mana and free baths. (Gold and renown are mirrors of the shared pool and the shared town
  rank, `docs/SYNC-WALLET.md` and `docs/SYNC-RENOWN.md`: the host's value wins when a player joins.) A record from an earlier day
  (the player left at night, or the host's end-of-day save committed it before the player's own night) starts the day as the
  game's night leaves the player (`NewDay.gml` `new_day_non_grid`): stamina at its maximum with the record's equipment (Tireless),
  plus A Day Well Spent's value after a day that ended at 5% or less, health at its maximum with the record's equipment
  (Fortified), and one mana point up to the maximum. The perk's on/off switch is in the progress record, restored after the core
  record, so the switch the game has at that moment is used (normally on).
- Skill XP, learned spells and perks.
- NPC friendship points, relationship status, known gift preferences, given gifts and daily
  gift/conversation flags. Daily flags reset when the stored calendar day differs. The two gift lists are kept by item name, as
  the game's own NPC save keeps them (`Npc.gml`), because item numbers move when an update adds items; a name this game does not
  know is left out on restore. Records written by earlier versions hold the numbers: they load as before, and a number past the
  item table (an update removed items) is left out instead of making the record invalid. An older MistriaMulti does not
  understand the names.

The progress record carries the rest of the personal data (personal quests, recipe and
cosmetic unlocks, romance scene history, dating and marriage dates, children, mail, tutorials
and other seen flags, counters, daily flags, and the gift facts below); see `docs/SYNC-PROGRESS.md` for the full list and
what is still copied from the host's save.

**Gift facts (progress section `gifts`, added in a backward compatible way).** The game remembers some of a player's gifts only as
world facts that dialogue reads: the number of good gifts (`good_gifts_given`), whether a hated gift was ever given
(`has_given_any_hated_gift`) and a good birthday gift per villager (`gave_<npc>_good_birthday_gift`). They used to be in no record,
so a guest's game had the host's copies from the world it downloaded. The section is `{ good?, hated?, birthday: { <npc>: value } }`
with the values exactly as the game wrote them (a number or a flag); a fact that is not set is left out. Records written before the
section existed still load unchanged: the missing section restores as a new character's (no facts set), as for every progress
section (`mistrimulti_progress_migrate`). The record's version number did not change. An older MistriaMulti that reads a newer
record drops the section it does not know. The two records together are a character
checkpoint, not a complete standalone game save. Chests and shared item transfers still need
host-controlled transactions. Client-reported progress is validated for shape and
bounds; gameplay actions are not yet recomputed on the host. A uid (Steam ID or local id) is only a claim:
the host binds it to the install fingerprint its helper verified (`docs/SECURITY.md`), so another install cannot use it.

## A character per world

A character belongs to one identity **in one world**: the record in `worlds/<world-key>/players/` (above) is the only place that
decides which character a guest plays. A friend who joins a world that is new to him therefore makes a new character, and the
character he made in another world is not offered, not applied and not changed. How the guest reaches the world decides what
happens (`MistriMultiSaveSpace.gml` records it in `s.entry` when the player starts playing; `MistriMultiBoot.gml` copies it to the
runtime for the session; the guest sends it as `intent` in `profile_request`, `"new"` or `"load"`):

| Entry | The host has no record of this identity in this world | The host has a record |
| --- | --- | --- |
| **Load Game > Multiplayer** (the downloaded worlds) | the character editor, as a new player | the record is restored, **no editor** |
| **New Game > Multiplayer > Join a game** | the character editor | the game asks: **Keep mine** (restore, no editor; with earlier characters in this world a second question lists them, see below) or **New character** (the editor) |

The editor of a new character starts from the game's defaults (the default look, the name "Guest", the default pronouns and
birthday), never from the host's character that the guest's game loaded and never from an earlier character of this install.
There is no "start from my last look" button: the owner prefers a fresh start, and a button would need UI nodes that cannot
be checked here. The per-install file `mod_data/mistrimulti/characters/<identity>.json` (and its `.bak`) is still written after the
editor, as a convenience copy of the last character this install made; **nothing reads it any more**. Old files of that kind and the
legacy `character.json` stay on disk untouched; they cannot override a world. (They used to be applied to every world.)

Answering **New character** does not delete anything. The host's old records stay in place while the guest is in the editor (a crash
there loses nothing and the next join finds the old character); on the answer the host keeps a copy of them as a **generation of the
history** (next section), hands the guest a fresh start (core and progress, nothing of the old progress is merged in) and the new
character's first upload replaces the primary files, after which the old ones are also the `.bak`. Wire protocol: after
`profile_request` with `intent: "new"` and an existing record, the host answers `profile_exists {chars}` instead of the record, the
guest asks, then sends `profile_choice {world, uid, keep, gen}` (`keep` 1 = the current character, 2 = the earlier character `gen`,
0 = a new one) and the host answers with the record or `profile_start`. The host acts only on a choice for a question it asked this
session (same slot, epoch and identity) while the slot is still the install the identity is bound to (`docs/SECURITY.md`); anything
else is ignored.

### Connection drops

- **The same host session comes back** (same host epoch and world): the guest resumes silently. It keeps its session, its character and
  what it did meanwhile; there is no question and no editor, and a question or editor that was open stays open. When the drop
  began, messages may have been lost that nobody would send again, so `mistrimulti_player_resume` repairs that once: an upload
  without its "saved" answer is sent again with the same revision and content (the host stores it, or only acknowledges it if it
  already has it), and an unanswered `profile_request` / `progress_request` is sent again with `again: true`, to which the host gives
  the answer of its current state (the question, the record, or a fresh start). It also runs after an `on_gap` from the host, i.e. when only the
  host noticed the drop. A second answer to a guest whose record is in is ignored. The host's install identity is checked again first.
- **A new host session** (the host restarted) starts over, but a guest whose character was settled in this world continues it as with
  Load Game. The guest is normally sent to its title screen after 2 s (`SYNC-GUESTSAVE.md`); joining again from there through **New
  Game** is a new entry and asks, through **Load Game** it does not.

**Only the host noticed the drop.** When the host had dropped a guest (10 s silent, or set aside as hung), the answers queued for it were retired.
Once the same guest session is back the host sends `profile_resync`: a guest with its character sends an unconfirmed upload again,
a guest still waiting sends `profile_request` again (and the host builds its answer afresh).

### Choosing between your characters (history)

Only **a player's own** characters in **that world** are ever listed: the history is keyed by the identity and the world key, so
neither the host's character nor another player's can appear. Code: `MistriMultiCharPicker.gml`.

- **Keeping.** Every character that "New character" replaces is parked in `players/<identity>.h<N>.json` (`N` = 1..5), one file per
  generation, written as a temporary file and renamed. A file holds `{v, seq, core, progress}`: the complete core and progress
  records as they were stored (the same envelopes as `<identity>.json` and `.progress.json`) and a counter `seq` (higher = more
  recent). Five generations are kept; a sixth reuses the slot of the oldest, so nothing has to be deleted. The name, day and gold
  that the question shows are read from the record, so there is no separate index to get out of step; a slot file that fails the
  records' own validation is not offered and not loaded. Two copies of the same character (the guest left the editor unfinished and
  chose "New character" again, or a swap failed halfway) have the same signature (revisions, day, name and the core record itself,
  written with its keys in a fixed order) and are stored and offered once. The record is part of it because revisions start again
  at 0 for every new character: a second character with the first one's name, made on the same day, used to look like a copy and
  was dropped by the next "New character".
  **0.4.18 to 0.4.20 kept nothing in the real game:** the fixed order was made with `<` on two strings, which the game's runtime
  does not have ("bad binary op"), so the parking failed with a warning in the log and the replaced character was left only in the
  `.bak` files. Fixed in 0.4.21 with `mistrimulti_text_before` (MistriMultiEvents.gml).
- **Host reloads.** A host save commit notes, per player, the history's newest `seq` (`hist`). When the host loads that save and the
  number differs, another character became the current one after the save ("New character" or a swap): before the committed
  records are written back, the current character is parked in the history (it would otherwise survive only in `.bak` and
  `commits/discarded.json`), and the commit file is updated with the new number so that loading the same save again parks nothing
  more. Commits written before this have no `hist` and restore as before.
- **The question.** `profile_exists` carries `chars`: the current character first (`id` 0), then the earlier ones newest first
  (`id` = slot), each `{id, name, day, gold}` (about 100 bytes each, far below the 8 KiB event limit). After **Keep mine**, a guest
  whose list has more than one entry gets a second popup (`MultipleChoicePopup`, "Your characters here") with one row per
  character, e.g. `Cy (now), Spring 21, Y2, 300g`, and **New character** last: at most 1 + 5 + 1 = 7 rows, the same number as the
  join menu's list of hosts (4 hosts + 3) in the same popup type, which is the limit assumed to fit. A guest with one character is
  not asked twice. Closing the popup without choosing asks again.
- **The swap.** Choosing an earlier character sends `keep: 2, gen: N`. The host (`mistrimulti_history_swap`) reads and validates the
  slot, copies the current records to `<identity>.swap.json`, registers the chosen record's romance (nothing in it is changed), stores it as the
  current core and progress record (the usual `.bak` + temporary file + rename, with the chosen record's revision, so the guest's
  next upload continues it) and writes the former current character into the chosen slot. A failure at any step leaves every
  character in some file (the current files, the `.bak`, a slot, `swap.json`); a failure on the last step tries another slot. The
  host then sends the record (`profile_record`) as for "Keep mine"; the swap runs once per question even if the answer has to be
  sent again. If the host cannot load the character it sends `profile_error` and the guest is asked again from the start. The guest
  checks what the host sends (at most six rows; a name, a number for the day, a number for gold).
- **Upgrading from 0.4.5**, which kept one replaced character as `<identity>.replaced.json` and `.progress.replaced.json`: the
  first list or "New character" imports it into the history and renames the two files to `*.imported` (nothing is deleted).
- **Not in the question:** level, a picture of the character, the last time it was played. Level was left out to keep the row short.
  A picture would need `ANCHOR.create_ari_node(parent, preset, x, y, scale, clipping_canvas)` (the function the Load Game screen
  uses) inside the popup, which cannot be placed and clipped without running the game. The day and gold identify a character well
  enough.

#### Why not the Load Game row?

The owner suggested reusing the Load Game screen's row (portrait, name, farm name, play time, season and day, gold). In the game's
scripts (`scripts/UI/Anchor/Menus/LoadMenu.gml`) that row is built inline in the menu's `refresh` function from the entries of
`Setup.load_menu_data` (a save header: `preset`, `name`, `farm_name`, `playtime`, `calendar_time`, `clock_time`, `stats`, `weather`,
`path`). There is no function that makes a row, the tap handler is the menu's own ("Load game / Delete" for a save file), and the
game's `Anchor` creates that menu only for `Menu.Load`. Reusing it would mean copying the game's code or changing a menu class whose
callbacks cannot be replaced, so the picker is a popup list.

### The Load Game list shows the guest's own character

The Load Game list of Multiplayer worlds is built from the downloaded save's header, which holds **the host's** character (name,
look). `mistrimulti_savespace_rebuild_menu` (MistriMultiSaveSpace.gml) now calls `mistrimulti_charcache_apply` for each entry when the
space is the multiplayer one and the session mode is `join`: the header's `name` becomes the guest's own name and `preset` the guest's
own look; the rest (farm name, play time, season and day, gold) stays the save's. The host's list and the solo list are untouched.

- `mod_data/mistrimulti/characters/<world-key>.json`: `{v, world, game, name, look, used}`, written by the guest after the editor, after
  a restore (Load Game, Keep mine, a swap) and whenever name or look change (checked with each checkpoint, written only when they
  differ). `used` is `date_current_datetime()`.
- `mod_data/mistrimulti/characters/worlds.json`: `{v, worlds: {"<game number>": "<world-key>"}}`. A list entry knows the game's world
  number (`game_ident` in the save manager's manifest, the number in the save's file name, the value of `Game.unique_identifier`),
  but not the host's identity, the other half of the world key; this map joins them.
- It never throws (a failure inside the rebuild would make the list mark the save invalid and remove it): the name is set first and
  alone, then the look is built inside its own `try`. A look the game cannot build keeps the host's portrait with the guest's name; a
  missing, damaged or foreign file leaves the entry as the game made it. Before the guest has ever played the world nothing is
  cached and the list shows the host's character, as before.

Other per-player host state (the shared wallet and renown mirror, the romance registry) is not rebuilt at the moment
of the answer; it follows the new records as they upload. A replaced player's old romance claims therefore stay registered
until the new progress record's first upload.

### The character editor, observable

The guest cannot be active (no presence, no checkpoint, no synced action: `character_pending`) until the editor is finished. While
a guest has not finished, the other players' characters are not created in its game either. Every step is logged at warn level
with the prefix `Character editor:`: waiting (with the reason, every 20 s), opening (attempt number and entry), opened or failed
(with the reason; a failed open is retried after 5 s), shown (with the editor's alpha, pause status and load-sequence state), still
not visible after 3 seconds (the state; the mod then calls `request_show(0)` once), still open (every minute), closed without
Continue (it opens again with the same look), Continue tapped (ticks since opening, whether it was ever shown), complete or
completing failed (with the reason; the editor opens again). The question for an existing character is logged too. If a guest
reports "I never saw the editor", these lines say whether it was opened, whether it was visible, whether Continue was tapped
without being shown, or whether the guest was never asked.

The first real-game log of a guest who never saw the editor also showed the host's ghost being created, hidden and destroyed on
every read for as long as the guest was loading. The cause was `mistrimulti_read_peers` creating ghosts while the main tick
(correctly) removed them again for a guest that was not active yet; ghosts are now created only when the guest is playing
(`mistrimulti_local_active`).

## Joining and saving

A guest requests its record before publishing an active character or sending
progress, and then requests its progress record; it becomes active only when both are
applied. A returning player loads the host's records and does not create a character
again (when it entered through Load Game, or answered "Keep mine"; see "A character per world"). A new player receives starter items, the starter kit (the items, baths, spell and tutorial of the host's first-day scenes, which the
guest's copy of the world would otherwise skip: the first hoe and seeds; once, see `docs/SYNC-STORY.md` "Starter kit") and a new
character's progress and opens the
character creator; inventory and money from another local save are not imported.
A world whose players only have core records (made before the progress record existed) keeps
working: the core record is restored as before and the progress starts fresh and is then stored. The same identity cannot occupy two guest slots simultaneously,
and a guest cannot claim the host's identity. An identity is bound to one install on first use (`trust.json` next to the
world folders): a different install claiming it, or a record that has no binding yet, waits for the host's approval (F7),
and an upload is stored only while the slot still reports the bound install.

Checkpoints run about every five seconds while the character is ready. The first
checkpoint also runs after character creation. Only changed records are sent, and of the
progress record only the changed sections.
A core record holds at most 128 KiB of encoded data and travels as one event-layer blob
(`docs/EVENT-LAYER.md`): it is delivered whole, with a length and hash check, or not at
all, so partial uploads never replace the last saved record.

The host validates a complete upload, preserves the last valid backup, writes a
temporary file and renames it into place. It then confirms the saved revision to
the guest. A damaged primary record can fall back to its backup; if neither is
valid, the host reports a recovery error instead of creating a replacement player.

Each host save also commits copies of the players' records next to the save
(`commits/`), and loading that save restores them, so reloading the host's world never
leaves a player with records from a later moment than the world (`docs/SYNC-PROGRESS.md`,
"Host save commit").

**Items held by a menu.** An item on a menu's cursor, in the museum's Donate basket or in a seal
tablet's offering slots (the tablet's `inventory`, filled only while its menu is open) is not in the
inventory, so a record taken then would miss it. No core or progress record is taken while a menu
holds items, or while a museum donation or a seal offering waits for the host's answer; the host keeps
the last one, which has them (`mistrimulti_player_items_unsettled`). If the connection drops for a
moment, or the host restarts, and the host sends that record again while the menu is still open,
restoring it empties the cursor, the basket and the tablet's slots first, so the items do not come
back twice.

Disconnects or crashes can lose progress after the last confirmed checkpoint.
Transfers may take longer than the checkpoint interval when peers or the network
are waiting. The F8 status message shows pending saves and record-loading errors.
Guest native saves are blocked throughout multiplayer to protect their local
world (`docs/SYNC-GUESTSAVE.md`: what a save attempt, a quit and a lost host do). The host's own native save remains its main character save; its checkpoint
record is also mirrored alongside the guest records.

## In-game checklist (the character per world)

Unverified in the real game: everything below. Use a Windows guest and a host, and read the guest's log (`Character editor:` lines).

1. Host a new world. Guest: New Game > Multiplayer > Join. The editor opens from the default look and name "Guest", whatever the guest
   made before; the log shows opening, opened, shown, Continue tapped, complete. The guest cannot be seen by the host before Continue.
2. Same guest leaves and uses Load Game > Multiplayer, same world: no editor, no question, the character as it was.
3. Same guest uses New Game > Multiplayer > Join again for the same world: the question appears with "Keep mine" and "New character".
   "Keep mine": no editor, old character. Join again, "New character": the editor opens from the defaults; the host's
   `players/<id>.json` is unchanged until Continue; afterwards `.replaced.json` and `.bak` hold the old character.
4. Another world (another host): the editor again from the defaults; the first world's character is untouched.
5. Close the question without choosing (back/escape): it is asked again after a second. Kill the game inside the editor: the next
   join finds the old character (Load Game) or asks again (New Game).
6. If the editor is invisible: the log says `still not visible after 3 seconds (alpha=...)` and the editor appears; send that line.
7. No flicker of the host's character while loading (the log no longer repeats `trace ghost: create ... hide ... cleanup`).

### In-game checklist (choosing between your characters, the Load Game list)

Unverified in the real game. A host and a Windows guest; read the guest's log (`Character editor:` lines) and the host's `players/` folder.

1. Guest with one character in the world: New Game > Join > Keep mine: no second question, the character as it was.
2. Make two more characters (Join > New character > Continue, twice). Join once more > Keep mine: a popup "Your characters here" with
   the current character first (marked "(now)"), the two earlier ones newest first, **New character** last. Check that the rows fit
   on the screen, the text is not cut off and the buttons can be tapped (7 rows is the most it is built for). The popup is as wide as its longest row since 0.4.24
   (seen on 29 Dec: the first row did not fit).
3. Pick an earlier character: no editor; the guest has that name, look, inventory, gold and progress (recipes, mail). On the host
   `players/<id>.json` is that character and the one that was current is in `.h<N>.json`. Join again: the list shows the new order.
4. Make seven characters in total: the host has five `.h<N>.json` and the first one made is no longer listed.
5. Join > New character and quit the game inside the editor, twice: the list still shows each character once.
6. Close the second popup without choosing (escape/back): it comes back after a second.
7. Load Game > Multiplayer (as the guest) after having played a world: the world's row shows the guest's name and look, not the
   host's ("Ari", default clothes); farm name, play time, date and gold are the save's. Delete `mod_data/mistrimulti/characters/`:
   the row shows the host's character again. The host's Load Game list is unchanged.
8. In the world the guest still has its own character (the list is only a label).

## Source

`MistriMultiPlayerData.gml` captures, validates, restores and writes engine data.
`MistriMultiProgress.gml` does the same for the progress record, commits and restores records with the host's save
and keeps the romance registry (who is with and married to whom).
`MistriMultiCharPicker.gml` keeps the history of a player's replaced characters on the host, swaps one back, builds the guest's
question and keeps the guest's per-world cache for the Load Game list.
`MistriMultiPlayerSync.gml` handles the world handshake, record transfer and save
confirmation. `MistriMultiEvents.gml` orders, acknowledges and reassembles the
transfers; the assembly networking helper handles transport, fragmentation,
checksums and retries. No additional player runtime is required.
