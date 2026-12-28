# The museum: one shared collection

`mod/mistrimulti/gml/MistriMultiMuseum.gml`, on the event layer (`docs/EVENT-LAYER.md`). Tests: `tests/test_museum.py`,
`tests/mutate_museum.py`. It was written from the game's scripts (`Museum.gml`, `MuseumDonationMenu.gml`,
`objects/ledgers/obj_museum.gml`) and **has not run in the real game yet**. The checks that only the game can do are listed below.

## Decision

The museum is world state (`docs/SYNC-PROGRESS.md`, `museum_progress`). The farm has one museum. Its displays and its set
rewards belong to the world, so the host owns the collection (`MUSEUM_PROGRESS`, saved with the host's world). The renown a
donation earns is personal: it goes to the donor's own `pending_renown_entries`, and the renown feature adds it to the shared
town rank once (`docs/SYNC-RENOWN.md`).

| What | Owner | Rule |
| --- | --- | --- |
| Which items the museum holds | host | each guest's museum shows the host's: on join, after every change, after a host restart |
| A guest's donation | host decides | a request; the host takes each item at most once, and the guest gives the item up only when the host has taken it |
| A set-completion reward | world, once | it goes to the player whose donation completed the set, **once per world**. A later donor of that set gets nothing extra |
| The donor's renown | donor | one `RenownEntry.MuseumDonation`, queued in the donor's game only |
| The host's own donations, single player | game | the game's own code, unchanged |

## How a guest donates

1. **The ledger.** On a guest, `input.take_press` on `obj_museum` (`misc_local/interact`) replaces the instance's
   `spawn_menu` with the mod's copy. The guest gets the same choice as in the game (Donate, View wings). Only the Donate menu
   is different: it is a copy of `spawn_museum_donation_menu`, built from the museum as the host last sent it. The guest is
   refused (with a notice) in two cases: before the host's collection has arrived, and while an earlier donation is still
   waiting for the host's answer.
2. **The Donate button** does not call `donate_item_to_museum`. It drains the basket, gives the items straight back to the
   player's inventory and sends one `museum_give` request with their names (at most 25). Nothing is consumed, registered,
   rewarded or queued for renown yet.
3. **The host** handles each request once per request id (the event layer). It takes each item in order and refuses an item
   when:
   - it is not a museum item or the name is unknown;
   - it appears twice in the request;
   - the museum already holds it;
   - it is in the host's own open donation basket (the host is about to donate it).

   An item the host takes is registered with `register_item_to_museum`, the same as the game's own donation but without
   renown or reward for the host. It is then locked out of the host's open basket. If the item completed its set (the rule of
   `donate_item_to_museum`), the answer names the wing's reward the game would give: reward `n` = the number of complete sets
   in that wing, minus one. The host also edits the guest's stored player record, as chests do (`mistrimulti_ct_record_apply`):
   the donated items come out and the reward items go in. The answer is `{ ok: [taken], no: [refused], done: [{ i, w, s, n }] }`.
4. **Every guest** registers the taken items when the result arrives (`on_result`).
5. **The donor only** (`on_reply`, once per request):
   - removes one of each taken item from its inventory;
   - queues one renown entry per item;
   - gives the reward of a completed set at once, in the same step, so every record has either both changes or none (the
     game gives it only when the reward popup opens, which can be much later);
   - calls the game's own `handle_donation_ui_for_results` for the donation popups, then shows the game's reward popup, which
     here only shows the reward;
   - refreshes the museum achievements.

   A refused item never left the inventory, and a notice says it was already in the museum.

A menu closed without Donate gives the basket's items back to the inventory (the game drops them at the player's feet).
While items lie in the basket, and from Donate until the host's answer, the guest's record is not taken (`docs/PLAYER-DATA.md`,
"Items held by a menu"), so the host's stored record keeps the items, or the outcome the host wrote into it.

### Messages

| Kind | Direction | Content |
| --- | --- | --- |
| `museum_give` | guest -> host (request), result to every guest | `{ it: [item names] }` -> `{ ok, no, done }` |
| `museum_state` | host -> everyone, or to one game that joined | `{ h: host stream, p: page, of: pages, d: [item names] }`: the whole collection, in pages of 120 names, applied when the last page is in |

The host checks its collection twice a second (`mistrimulti_museum_tick`) and sends it whenever it changed: its own
donations, a guest's, a loaded save. A game that appears (`on_peer`) gets the whole collection addressed to it. A guest
**replaces** its museum with the host's: missing items are registered, and items the host does not have are taken off
(`MUSEUM_PROGRESS[i] = false`, fact `museum_donated_<item>` cleared). The state is an event, never a blob, so it stays ordered
with the results in the host's stream.

## Why nothing is lost, duplicated or paid twice

| Situation | Result |
| --- | --- |
| Loss, duplication, reordering | The event layer applies each request once and answers it once. The donor takes items only in that one answer |
| Two guests donate the same last item | The host applies them in order. The first one is taken and paid. The second is refused: that guest keeps the item and gets no reward |
| Two guests finish one set with different items at the same moment | The set becomes complete once, on the item the host applied second. Only that donor gets the reward |
| The host's own basket holds the item a guest offers | The guest is refused. An item a guest gave is locked out of the host's open basket |
| A guest drops or re-enters mid-request | The request is dropped with the guest's session (no answer). The new session reloads the player record from the host (`MistriMultiPlayerSync.gml`). If the host took the items, the record already lacks them and holds the reward. If not, the record still has them |
| The host restarts | An unanswered request gets `lost`: nothing is taken. The new host reloads its save and the records committed with it (`docs/SYNC-PROGRESS.md`, "Host save commit"), so the collection and every donor roll back together. The guest can simply donate again |
| A guest rejoins later | It gets the host's collection. A completed set is never completed again, so it is never paid again |
| The answer expired from the host's cache (practically impossible: one request at a time) | Nothing is taken locally. The guest's next checkpoint can overwrite the host's record edit (see limits) |

**Once per world.** The host applies donations one at a time, and an item is never taken out of the host's collection. A set
therefore becomes complete exactly once in a world's timeline, by exactly one donation, and only that donation's answer names a
reward. A host restart rolls the collection back with the save; the set's completion and the donor's record roll back with it.

## Hooks and shared files

Only `input.take_press` (already required). `museum.donate_item` is not needed: the guest never runs
`donate_item_to_museum`, and the host's own donations show up in the collection check. Shared files:
- `MistriMultiBoot.gml`: events, hooks, tick and the debug function `mistrimulti.museum`.
- `MistriMultiRanch.gml`: the 0.4.15 refusal for the museum is removed; the other refusals stay.
- `tests/test_guest_guards.py`: the museum is no longer refused there.

The new file must be added to `release/latest.txt` (`sh scripts/make-release.sh`).

## Assumptions only the game can confirm

1. Assigning `subject.spawn_menu` on the `obj_museum` instance from `input.take_press` takes effect before the interaction runs:
   the ledger's interaction calls `self.spawn_menu()`, and its menus' `on_free` call it again.
   **Seen in the real game (0.4.19, 28 Dec):** the hook runs, but `ctx.subject` is an engine reference: `is_struct`, `is_real` and
   `is_numeric` are false for it. The old test `(is_struct(subject) || is_numeric(subject)) && subject.object_index == ...`
   therefore never matched, and a guest's press ran the game's own, unshared code (a guest's daffodil went into its own museum
   only). Fixed in 0.4.20: `mistrimulti_is_instance_of` (MistriMultiEvents.gml) reads `object_index` with no type test first.
   **Retested in the real game (0.4.20, 28 Dec, laptop as guest):** the ledger opens the mod's Donate menu; a trout and a coin lump
   were taken once and are in both games' collections; a fish put in the basket and cancelled came back and the host was not asked.
   The tests model such an instance as `gml_subset.GInstance`.
2. The copied UI calls behave as in the game's own code: `MultipleChoicePopup.option`, `buttons.last().add_width`,
   `ANCHOR.spawn_menu(Menu.Storage).set_inventories(...).with_right_banner().with_alt_stack_behavior().build()`, `nine_slice`,
   `set_tap_callback(fn, args)` and `set_think_callback(fn, args)` (called with the args spread), and `menu.left` (the basket).
   The game's background-dimming trick of `spawn_menu` is left out: the popup and the menu keep their own backgrounds.
3. `basket.drain()` returns the game `List` of `LiveItem`s, and `ARI.give_item(item, 1, false, false, false)` puts them back
   without a popup.
4. `register_item_to_museum` writes the fact `museum_donated_<item_id_to_string(item)>` (the game writes
   `format("museum_donated_{ItemId}", id)`). Clearing an item writes `undefined` to that fact.
5. `handle_donation_ui_for_results(ListFromArray(results))` accepts the result structs `donate_item_to_museum` returns
   (`type`, `set`, `wing`, `item_donated`). Every result is passed as `ProgressMade`, so it pays nothing. The mod opens
   `reward_popup` itself and adds the entry to `GAME_STATS.set_completions`.
6. `ARI.inventory.item_id_quantity` / `remove(id, n)`, `RenownEntry.MuseumDonation(id)`, `consume_reward(entry)` and
   `LiveItem.serialize()` have the shapes read from the scripts. Museum items are plain items (counted by id).
7. `instance_find(obj_museum, 0).menu_inst.left` is the host's open donation basket, and setting
   `maximum_item_counts[id] = 0` stops the storage menu from accepting that item.
8. Museum displays (`obj_museum_item`) check `MUSEUM_PROGRESS` when they are created. A player standing in the museum sees a
   change after leaving and entering again.

## Known limits

- The Donate button is locked while a character record is still on its way to the host (normally a moment), because that record
  would undo the host's edit of the stored one.
- A reward that does not fit into the guest's stored inventory cannot be written there. If the guest's game closes before the
  host's answer reaches it, that part of the reward is lost. With the answer, what does not fit is dropped at the player's feet.
- An item the guest throws away between the request and the answer is still donated. A warning is logged, and the guest
  keeps the renown and the reward.
- If the host empties its basket of an item a guest just gave (the host had put it in before the lock), the game's own code
  donates it again and pays the host. The host-basket refusal makes this need the host and the guest to act within one round trip.
- The host's own donations are not sent anywhere except through the collection. The host gets its renown and rewards from the
  game, as in single player.
- The request does not check that the guest stands at the ledger.

## In-game checklist

1. Host and guest. The host donates a fish: the guest's wing view shows it within a second, and after re-entering the
   museum the display stands.
2. The guest donates two items: they stay in the inventory until the answer, then leave once. A donation popup appears. The
   host's museum and a second guest's show them. The guest's renown at the end of the day includes them once.
3. The guest donates the last item of a set: the reward popup appears for the guest only, and the host gets nothing.
4. Two guests donate the same last item at once: one gets the reward, the other keeps the item and sees "already in the
   museum".
5. The host holds an item in its basket while the guest donates the same item: the guest is refused.
6. Kill the guest's game right after pressing Donate, then rejoin: the item is either in the museum and gone from the
   inventory, or still in the inventory and not in the museum.
7. Kill the host after a guest's donation, without sleeping, then restart and rejoin: the donation is gone from the museum and
   the item is back with the guest.
8. `mistrimulti.museum` (debug agent) shows `synced`, `pending`, `applied`, `completed`.
