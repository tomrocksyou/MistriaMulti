# The fish trap

`mod/mistrimulti/gml/MistriMultiFishTrap.gml` on the event layer (`docs/EVENT-LAYER.md`). It was written against the game's own
scripts (`objects/obj_fish_trap.gml`, `SaveGame.gml`, `LoadGame.gml`) and its logic is tested with the engine faked
(`tests/test_fishtrap.py`). **It has never run in the real game.** The assumptions only the game can confirm are listed below.

Until 0.4.15 a guest was refused baiting the trap, because its bait changed only its own copy of the world. The trap is now shared.

## The game's trap

There is one trap per world. The game keeps it in two globals that the host's save holds (`gamedata.fish_trap_timestamp`,
`fish_trap_rarity`, see `docs/SYNC-PROGRESS.md`): `FISH_TRAP_TIMESTAMP` (the `CALENDAR.time` it was baited, or `undefined`) and
`FISH_TRAP_RARITY` (`"common"`, `"uncommon"`, `"rare"`). `obj_fish_trap` reads them every frame:

* `misc_local/add_bait` is offered while the trap is empty and the held item is a fish bait; it pops the bait and sets both globals.
* `misc_local/open` is offered a day after baiting; it rolls the yield with `irandom` (one ocean fish of the bait's rarity, 2-4
  seaweed or water chestnuts, sometimes a museum fish trap fish or a pirate set item, sometimes a treasure box, an essence stone
  or an artifact), drops it at the player's feet and clears both globals.

## Who does what

| Player | Bait | Open |
| --- | --- | --- |
| Host, single player | the game's own interaction, unchanged | the game's own interaction, unchanged |
| Guest | vetoed (`input.take_press`), asked of the host | vetoed, asked of the host |

The host owns the trap. Its tick publishes the trap (`fishtrap_state { t, r }`, `t = -1` when empty) whenever the globals change
(its own presses included) and to every game that appears (`on_peer`). Guests write the host's state into their own globals, so
their trap looks and offers exactly what the host's does. Before the host's state has arrived a guest's press is held with
"Waiting for the host."

## The request: `fishtrap_act`

| Request | Host (once per request id) | Requester's reply |
| --- | --- | --- |
| `{ a: "bait", it }` | `it` must be one of the three baits; the trap must be empty. Sets the globals (time = the host's clock), takes one bait out of the guest's stored record, remembers that press (request id, bait) for that player | on `ok`: one bait leaves the inventory **now** (never before) |
| `{ a: "paid", w }` | `ok` once if bait press `w` is the one remembered for this player (the bound identity, as for `claim`); a refused press never was | on `ok`: one bait leaves the inventory |
| `{ a: "open", t }` | the trap must hold the bait baited at `t` and be a day old. Rolls the yield once with the host's RNG (`__mistrimulti_ft_roll`, the game's rules), empties the trap, adds the yield to the guest's stored record, keeps it as a parcel for that player | on `ok`: the yield goes into the inventory (`ARI.give_item`, overflow drops at the feet as the game does) |
| `{ a: "claim", w }` | hands over the parcel of open `w` of this player once (the player is the identity bound to the slot's verified install, not just the uid its frame names: docs/SECURITY.md) | the yield, as above |

Every result carries the trap's new state (`s`), which every other guest applies. The requester does not apply the state in its own
answer: that answer may be one the host gives again after an outage, with the trap as it was when the request was made, and the
requester already has the host's later states (the `fishtrap_state` events that follow the result in the same stream, or the
snapshot the host sends when it comes back). One request is in flight per guest (`busy`; after 10 s without an answer a new press
is allowed, and a late answer is still honoured).

| Situation | Result |
| --- | --- |
| Refused: already baited, already emptied, not ready | nothing was taken; a notice says why |
| Two or three players bait or open at the same moment (the host's own press included) | the host decides in order: one bait taken, one yield, to one player; the others get "already baited" / "already emptied" and lose nothing |
| Lost packets, duplicates, reordering | the event layer applies each request once and answers once |
| Guest away > 10 s mid-request, same game session | its request reaches the host when it is back, or the cached answer is re-sent: applied once, paid once |
| The trap changed while that guest was away (someone baited it again) | the re-sent answer still pays the guest once, but its old state is not applied: the guest shows the host's newer trap and can open it when it is ready (up to 0.4.18 it showed the old, empty trap and was never offered the open) |
| Guest game restarts mid-request | the request dies with the session; if the host applied it, the guest's stored record already says so (bait gone, yield there), and the restarted game loads that record |
| Answer expired from the host's cache | handled, but it may have been a refusal: a bait is paid only if the host answers `paid` with yes (up to 0.4.18 a refused press whose answer expired still cost a bait); an open's yield is claimed from the parcel |
| Host restart | requests in flight come back `lost` and are forgotten: the host's trap and every guest's record go back to the host's save together (`docs/SYNC-PROGRESS.md`, host save commit), and the new host publishes its trap |

## Hooks and shared files

`input.take_press` (already required). No MMAPI hook exists for the trap itself. Shared files changed: `MistriMultiBoot.gml`
(register, tick, guard, debug function `mistrimulti.fishtrap`), `MistriMultiRanch.gml` (the 0.4.15 refusal removed),
`tests/test_guest_guards.py`. **The new file must be added to `release/latest.txt`** (regenerate it).

## Assumptions only the game can confirm

1. `input.take_press` gives `local_key` `misc_local/add_bait` and `misc_local/open` with `subject` the `obj_fish_trap` instance, and
   a vetoed press does nothing (the bait stays in the hand).
   **Seen in the real game (0.4.19, 28 Dec):** the hook runs, but `ctx.subject` is an engine reference: `is_struct`, `is_real` and
   `is_numeric` are false for it. The old test `(is_struct(subject) || is_numeric(subject)) && subject.object_index == ...`
   therefore never matched, and a guest's press ran the game's own, unshared code (a guest's daffodil went into its own museum
   only). Fixed in 0.4.20: `mistrimulti_is_instance_of` (MistriMultiEvents.gml) reads `object_index` with no type test first.
   **Retested in the real game (0.4.20, 28 Dec, laptop as guest):** one of two baits was taken and both games showed the baited trap;
   once ready (the host's bait time set back a day), the catch went to the guest once and the trap was empty in both games.
   The tests model such an instance as `gml_subset.GInstance`.
2. The mod's copy of the roll calls the same game functions as `obj_fish_trap` (`fiddle_get(format("fish/{FishId}", i))`,
   `FISH[i].rarity` as a string, `MUSEUM_DATA.get_collection(...).items`, `ITEM_PROTOTYPES[i].tags.contains`) and gets the same
   lists. `scripts/audit-gml-ids.py` finds every identifier in the game's scripts.
3. Writing the two globals on a guest updates its trap's sprite and offered interactions (the object reads them every frame).
4. The host and guests' `CALENDAR.time` agree closely enough (host-owned clock, `docs/SYNC-CLOCK.md`); the host decides readiness.

## Known limitations

* No room check: the trap's location is in the room assets, not in the scripts.
* A player checkpoint captured just before the host's yes and arriving after the host's record edit undoes that edit until the next
  checkpoint (the same window as chests, `docs/SYNC-CONTAINERS.md`).
* A bait thrown away between the press and the yes is not charged (a warning is logged).
* A hostile guest can claim the parcel of an open it was already answered for (provenance is not checked, as elsewhere).
* The host remembers only a player's last bait: if that player baited again (after somebody opened the trap) before asking about
  an earlier press whose answer expired, the earlier bait is not charged (the guest keeps one bait the host's record already took;
  its next checkpoint gives it back to the record). An answer to `paid` or `claim` that itself expires settles nothing.

## In-game checklist

1. Guest baits the trap: the bait leaves the hand once, the host's trap closes; a second guest sees it closed.
2. Host and guest bait at the same moment: one bait used, the other stays in the hand with a notice.
3. A day later the guest opens it: one yield in the guest's inventory, nothing for the host; the trap opens on every screen.
4. Both open at the same moment: exactly one yield.
5. Host opens with nobody connected, and single player: the game's own behaviour.
6. Kill the guest's game right after it opened the trap and rejoin: the yield is in its inventory once.

## Tests

```sh
python3 tests/test_fishtrap.py         # 18 scenarios, about a minute and a half
python3 tests/mutate_fishtrap.py       # 26 mutations of the GML, each must fail a test
```
