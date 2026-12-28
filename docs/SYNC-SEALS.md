# Seal tablets: shared offerings

The offerings to the seal tablets (`SEAL_INVENTORIES`, saved in `gamedata.seals` of the host's save) are world state and belong to
the host. Code: `mod/mistrimulti/gml/MistriMultiSeals.gml` on the event layer (`docs/EVENT-LAYER.md`). It uses the item helpers
and the player-record edit of `MistriMultiContainers.gml`. Tests: `tests/test_seals.py`, `tests/mutate_seals.py`. **It has never run
in the real game.** The things only the game can confirm are listed below, with an in-game checklist.

Until 0.4.15 a guest was refused at the tablet (`MistriMultiRanch.gml`, "guest refusals"), because its offering changed only its
own copy of the world. That refusal is gone for the seal tablets only. The museum, the daycare and the fish trap are still refused.

## What happens

| Who | Offer button | Result |
| --- | --- | --- |
| Single player | the game's own `complete_donation` | unchanged: the mod never touches the tablet when multiplayer is off |
| Host | the game's own `complete_donation` | unchanged, with one exception: while another player is finishing a full tablet, the host's staged items go back to the host and the ending does not start a second time |
| Guest | replaced by the mod | the staged items go back to the guest's inventory, one `seal_offer` request goes to the host, and the guest pays only what the host took |

The seam: pressing on a tablet (`input.take_press`, key `misc_local/interact`, subject `obj_seal_tablet`) replaces
`complete_donation` on that tablet instance with a method bound to it (`mistrimulti_seals_donation`). It keeps the original as
`mm_seal_orig`. Both the Offer button and the final tablet's confirmation popup call `self.complete_donation(menu)`. A guest that
has not yet received the host's tablets is held at the press ("Waiting for the host's seal tablets"), so its menu always shows
what the host's tablet still needs. Inspecting a tablet is never touched.

## Protocol

| Kind | Direction | Data |
| --- | --- | --- |
| `seal_offer` (request) | guest -> host | `{ k: offer key, s: seal, it: [{ it: item (LiveItem.serialize, normalised), n }] }`, at most 8 items, `n` 1..999 |
| result | host -> everyone | `{ ok, k, a: [taken per item], done, st }` or `{ ok: false, why: "full" / "stage" / "bad", st }` |
| `seal_state` (event) | host -> everyone, or to one joining guest | `{ st }`: one array per seal of `[item id name, count]` in slot order |
| `seal_resync` (event) | guest -> host | "send me the tablets": a guest without them after 10 s |

**Host, per request** (once per request id, from the event layer):

1. Validate every field (seal in range, item known through `__mistrimulti_ct_clean`, counts, key length).
2. Key = requester's `uid | k`, the uid being the one bound to the slot's verified install (`mistrimulti_peer_uid`; a frame naming
   another player's uid is refused: the keys are a counter every guest reads in the host's results, so it could take that player's
   next key and make the player pay for the forger's offer). If the key is in the **ledger**, the offer was taken before. Answer
   what was taken then and take nothing new.
3. Refuse the ruins tablet (its offering interaction is off in the game) and any tablet whose quest is not at its donation stage
   in the host's quest log (`stage`).
4. For each item, take `min(n, recipe - already in the tablet)`, capped by what `Inventory.add` really fit. The recipe is read the
   way `obj_seal_tablet.my_recipe` reads it, from the seal's fiddle (`seals/{Seal}`) and quest.
5. Nothing taken and no ending: refuse (`full`). Otherwise remember `{ s, a }` under the key, and remove the taken items from the
   guest's stored player record (`mistrimulti_ct_record_apply`, as chests do). A guest whose game dies before its next checkpoint
   then reloads a record that agrees with the tablet.
6. Every answer carries the state of every tablet, so every guest applies it (idempotent, corrects any drift).

**Guest, per answer** (`on_reply`, once): pay `a[i] - already paid for this key`. A positive difference is removed from the
inventory (if the player no longer has it, what is left is taken and a notice says so). A negative one is given back. Then an
immediate checkpoint is asked for. A refusal costs nothing. Paid offers are kept (up to 64) to be checked against a restarted
host.

**The guest's record.** The host edits the guest's stored record when it takes the items, so a record of the guest that still has
them must never reach the host after that edit. From Offer until the answer, no record is taken
(`mistrimulti_player_items_unsettled`, as for a museum donation), and an offer is asked only once the guest's last record is stored
(`player_revision == player_saved_revision`; until then it waits and the tick asks). Items lying in the tablet's four offering slots
(the tablet's `inventory`, while its menu is open) are items held by a menu (`mistrimulti_player_menu_items`): no record is taken
while they are there, and a record restored meanwhile (a host restart) empties the slots first (`docs/PLAYER-DATA.md`).

**State.** The host sends its tablets when their text changes (checked twice a second, which catches the host's own offerings), to
a game that appears (`on_peer`), on `seal_resync`, and inside every result. Guests accept them only from the host, after
validation, and rewrite their own `SEAL_INVENTORIES` in place (an open tablet menu keeps working). Once a second they repair their
copy if anything else changed it.

## Finishing a tablet: once for the world

The game finishes a tablet inside `complete_donation`. When the tablet is full it calls `MIST.request_scene(cutscene)` and sets
`MIST.arbitrary_quest_to_progress`, or for the priestess's tablet it calls `quest.progress()` and drops a `SeedMagicKey` at the
player's feet. The mod makes this **level-triggered and exclusive**:

- When a tablet is full and the host's quest is still at the donation stage, the host answers `done: true` to **one** player (the
  grant). That player's game runs the game's ending, once (guarded by its own quest log being at the stage, and by a two-minute
  re-fire guard). The scene, the quest step and the priestess's key belong to that player. The key is the personal reward and goes
  to the player who finished.
- The quest step then reaches the host and every other game through the story package (`MistriMultiStory.gml`): a guest's step is
  claimed and merged by the host, and world scenes are shown to every player (`docs/SYNC-STORY.md`). Story flags, gates
  (`BrokeFireSeal` and the like) and the other players' rewards come from there, so nothing here sets a flag or a gate.
- While the grant stands, nobody else gets `done`. A second guest's offer is refused as `full`. The host's own Offer gives the
  host's items back ("Another player is completing this tablet"). The host's own completion takes the grant too, so a guest cannot
  finish a tablet the host is finishing.
- The grant ends when its player leaves (expires), when its session changes (game restart), after five minutes, or when the
  host's quest moves past the stage. The next player who offers anything to the still-full tablet then finishes it, the way the
  game itself lets a player finish a full tablet with any recipe item. A host restart clears all grants.

## Failures

| Situation | Result |
| --- | --- |
| Loss, duplication, reordering | The event layer applies each request once and answers it once; the guest pays the difference once |
| Two players offer for the last slot | Handled in order: the first is taken (and finishes), the second gets `full` and keeps its item |
| Guest away > 10 s with an answer outstanding | Same session: the answer arrives when it is back; paid once |
| Guest's game dies after the host took the items | The host already removed them from its stored record, and no record of the guest was taken since Offer (none was on its way either): the restarted guest loads that record, no duplicate |
| Guest's game dies with items in the tablet's offering slots | No record was taken while they lay there: the restarted guest loads a record that still has them |
| Host restarts while a guest's tablet menu holds items | The guest restores its committed record and the slots are emptied first: closing the menu drops nothing twice |
| Answer lost because the host restarted (`lost`), or forgotten (`expired`) | Asked again with the same key: a lost one once the new host's tablets arrived, an expired one at once. The ledger answers what was taken; nothing is taken twice |
| Host restarts from a save made **after** the offer | The ledger is committed with that save (`commits/<save>.seals.json`, two generations, day and world checked); a guest's re-check is answered from it: nothing new taken |
| Host restarts from a save made **before** the offer | On a new host session every paid offer is asked again. The new host takes the items again if the slot still needs them (the guest pays nothing more), or takes less and the guest gets the difference back |
| Host offers into a tablet a guest is finishing | The host's items go back to the host; the ending runs once |
| Hostile or malformed request or state | Refused or ignored; nothing changes |

Remaining windows (not closed): items the player throws away between the offer and the answer cannot
be taken (a notice says so). A guest that restarts its own game loses its list of paid offers, so a host restart after that cannot
check them (its record came from the host and agrees with the host's tablets at that time). The ledger keeps the last 512 offers.

## Hooks and shared files

`input.take_press` (guard), `save.game_saving`, `save.game_loaded`: all already in `requires_hooks`, so `manifest.toml` did not
change. No MMAPI hook exists on the tablet's Offer button (checked against the installed catalog).

Shared files changed: `MistriMultiBoot.gml` (register events and hooks, one tick call, one debug function `mistrimulti.seals`),
`MistriMultiRanch.gml` (the seal refusal removed), `tests/test_guest_guards.py` (a seal press is no longer refused),
`docs/COVERAGE.md`. **`release/latest.txt` must be regenerated**, because `MistriMultiSeals.gml` is a new file.

## Assumptions only the game can confirm

1. `complete_donation`, declared as a named function in `obj_seal_tablet`'s create event, is an instance variable that can be
   replaced, and the Offer button's tap callback and the final tablet's popup look it up at call time (`self.complete_donation`).
   The same trick as the ranch's adoption menu.
2. Setting a new variable on the tablet instance (`mm_seal_orig`) and reading a missing one throws, which the mod catches.
3. `input.take_press` runs for `misc_local/interact` on `obj_seal_tablet` before the interaction opens the menu (the 0.4.15
   refusal relied on the same thing).
   **Seen in the real game (0.4.19, 28 Dec):** the hook runs, but `ctx.subject` is an engine reference: `is_struct`, `is_real` and
   `is_numeric` are false for it. The old test `(is_struct(subject) || is_numeric(subject)) && subject.object_index == ...`
   therefore never matched, and a guest's press ran the game's own, unshared code (a guest's daffodil went into its own museum
   only). Fixed in 0.4.20: `mistrimulti_is_instance_of` (MistriMultiEvents.gml) reads `object_index` with no type test first.
   **Retested in the real game (0.4.20, 28 Dec, laptop as guest, water seal):** a lantern moth and a ruby were taken once and stand
   in both games' tablets; the menu does not let a second ruby in. **Finished in the real
   game (0.4.21, 28 Dec):** the guest gave the last two items, each taken once; the scene played for the guest, the quest was
   completed and the gate stood open in both games.
   The tests model such an instance as `gml_subset.GInstance`.
4. `fiddle_get(format("seals/{Seal}", s))`, `CONTENT_REGISTRY.validate_quest/validate_cutscene`, `QUESTS.get(q).tasks`,
   `Requirement.SuppliedItems`, `Inventory.add/remove/item_id_quantity/drain/slot/size`, `item_id_to_string`,
   `try_string_to_item_id`, `deserialize_live_item` have the shapes read from the scripts (`scripts/audit-gml-ids.py` finds every
   identifier in the game's scripts).
5. Running the ending from the answer (a fraction of a second after Offer, with the menu already closed) works like the game's own
   path. If the player has left the tablet's room by then, the scene may not start; the two-minute re-fire guard and the grant
   expiry then let the tablet be finished again.
6. Nothing in the host's game reacts to a full `SEAL_INVENTORIES` by itself (only the tablet's own code finishes it; the quest
   requirement `SuppliedItems` of a seal is only read).

## In-game checklist

1. Host and guest at the water seal (floor 20). The guest offers one item: it leaves the guest's inventory, appears in the host's
   tablet and in the guest's menu after reopening.
2. The guest offers more than needed: only what is needed is taken, the rest stays in the inventory (the game would drop it).
3. The guest completes the tablet: the scene plays for the guest, the quest moves on for everybody, gates open once. The host gets
   the scene's result without the scene and a "Story reward" notice (scenes started by an object, `docs/SYNC-STORY.md`).
4. Both offer the last item at the same moment: one is taken, the other keeps it; one scene.
5. Priestess's tablet finished by a guest: the key drops at that guest's feet only.
6. Kill the guest's game right after Offer, restart, rejoin: no duplicate, no loss.
7. Kill the host after a guest's offer, restart from the last save, rejoin: the tablet and the guest's items agree.
8. Single player: the tablets behave as without the mod.

## Tests

`python3 tests/test_seals.py`, 15 scenarios on the real GML over the lossy simulated network: offer applied once and seen
everywhere; more than needed and refusals (full, stage, ruins); 20% loss with 15% duplication and jitter over three seeds; the
race for the last slot; finishing once, the host kept out, hand-over after the finisher leaves, closed after the step; guest away
14 s; guest's game dies mid-request; host restart with a lost request, from an older save (taken again, and given back), and from
a save with the committed ledger; joiners and the host's own offering; single player untouched; held before sync; hostile requests
and states; an offer that waits for the guest's last record. `tests/test_player_record.py` checks that no record is taken while an
offering is unanswered or the tablet's slots hold items, and that a restored record empties the slots. Every scenario counts each item in every place it can be.

`python3 tests/mutate_seals.py` breaks one rule at a time (15 mutations) and expects a test to fail.
