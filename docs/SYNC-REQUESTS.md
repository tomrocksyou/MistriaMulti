# The town request board

File: `mod/mistrimulti/gml/MistriMultiRequests.gml`. Built on the event layer (`docs/EVENT-LAYER.md`). Tests:
`tests/test_request_board.py`, mutation check `tests/mutate_request_board.py`. Not yet run in the game.

Rule: **the board is one world board owned by the host. The first player to accept a request takes it; it leaves the board for
everyone; it is that player's quest, and completing it pays that player once.**

## Before

Each game had its own `REQUEST_BOARD`. A guest loaded the host's saved board, filtered against the host's quest log, and rebuilt its
own every new day from its own quest log. Requests could be done twice (once per player), and a guest could see requests it had
already completed.

**Heart requests are personal.** `request_board.toml` has three entries gated on hearts (`tall_dark_and_mysterious`: 2 hearts with
Balor and `repair_the_bridge` done; `becoming_junipers_guinea_pig`: Juniper 2; `the_annual_check_up`: Valen 2). All three are
quests of `heart_quests.toml` (`QuestCategory.Heart`) that start that villager's two-heart story. They never enter the world's board
and are never claimed: every game shows the ones its own player qualifies for (the entry's requirements read this player's hearts;
not active or done in this player's log), after the crown offer. Each player takes and hands in their own.

**Follow-up requests count every player's done requests.** Some random entries of `request_board.toml` need another request done
first (`completed_quest`): `request_for_uncommon_bait` after `request_for_common_bait`, `request_for_rare_bait` after the uncommon
one, `request_for_uncommon_pheromone` and `request_for_rare_pheromone` likewise, `request_for_golden_duck_mayonnaise` after
`request_for_duck_mayonnaise`, `request_for_beet_soup` after Tali's `beet_soup_challenge`. The game checks that against the local
quest log (`Requirements.gml`, `CompletedQuest`). On the host's board the follow-up of a request a guest did never appeared, and
nobody could do the first request again (it is held): the chain stopped for the whole world. Now the host's day pick counts the
personal quests (heart quests excepted) that the other players' stored records have done; the follow-up appears for everyone and is
taken like any other request. The host's quest log itself is unchanged.

## How the game does it

* `create_request_board()` (`RequestBoard.gml`) runs at every new day (`NewDay.gml`, after `game.new_day` has been emitted), at a new
  game and when the save has no board. It is seeded from the world and the day, offers the next crown quest from the *local* player's
  log (when `ARI.ready_for_crown_quest()`), the non-random entries whose requirements pass, and random entries from a shuffled pool
  (MMAPI filter `request_board.fetch_pool`). Everything active or completed in the *local* quest log is left out.
* Random entries can need another quest done (`completed_quest`), checked against the local quest log only.
* With MMAPI, the random pick is `request_board.fetch_pool` (filter: `random_pool` = the shuffled names, `random_slots` = the cap on
  the whole board), then the game's own loop (`randomly_selected`, not active or done locally, `requirements_pass`), then
  `request_board.fetch_pool_ready` (event, `final_pool`), all in the same call.
* The board is saved with the world (`request_board`) and loaded from it.
* The board menu's Accept (`QuestLogMenu.gml`) calls `QUEST_LOG.start(q)` (which does not check for an existing quest) and then
  `REQUEST_BOARD.remove(REQUEST_BOARD.find_lazy(q))`. `List.remove` asserts on a missing index, and with one element it removes index 0
  whatever was asked. A crown quest sets `ARI.crown_cooldown = 7`. A scene's `quest_to_start` also removes the quest from the board
  (`Mist.gml`).
* There is no hook on the Accept button.

## Protocol

| Kind | Direction | Content |
| --- | --- | --- |
| `rb_take` (request) | any player (the host too) -> host | `{ q }`: claim request `q`; `q == ""` only asks for the board |
| result of `rb_take` | host -> everyone | `{ ok, q, by, s, v, b }`: the claim's outcome and the whole board |
| `rb_state` (event) | host -> everyone, or one joining guest | `{ s, v, b }`: `s` = the host's stream id, `v` = revision, `b` = names (at most 64) |

**Host's board.** The host's game builds or loads the board. On every new `REQUEST_BOARD` object (a rebuild or a load) the host removes
every request **any player holds**:

* the **ledger** (quest -> uid of the player who took it through the board), kept in the world fact `mm_board_taken` of the host's
  save;
* the host's own quest log (active and completed);
* every player's stored progress record (`docs/SYNC-PROGRESS.md`, quest section, active and done), players who are away included.

It also offers the crown quest that comes after the last one *any* player holds (only when the host's own crown cooldown is over).
The game alone would offer a crown quest a guest took again and again, and the chain would stop. The `request_board.fetch_pool` filter
removes the held requests from the random pool before the game picks, so the day still gets its full number of random requests.
It also lends the host's completed set, for that pick only, the personal quests (heart quests excepted) that the other players'
records have done and the host has not, so a follow-up request (`completed_quest`, see above) passes as it would in the game of the
player who did the first one. `request_board.fetch_pool_ready`, emitted at the end of the same `create_request_board` call, takes
them out again (the next tick does too, should the event not come). In solo play the event does nothing. The lent quests are held, so the pick leaves them out anyway. The
board is published (`rb_state`) after the rebuild, to each joining guest, and in every claim's result.

**Claims (detect, then claim).** Every tick, a game looks at the requests it showed and the requests on the host's board. One that has
become active in its own quest log was taken here, by the menu or by a scene. It sends `rb_take { q }` once per request. The host
applies each request id exactly once (event layer):

1. `q` is on the board: it leaves the board (revision + 1), the ledger records the taker, and the taker's stored progress record gets
   the quest at once. That record edit works like a chest transfer, so a guest that crashes before its next checkpoint still has it.
   A crown quest taken by a guest also sets the host's crown cooldown to 7, so the world's chain waits as it does in one game. Answer
   `ok`.
2. The ledger gives `q` to the same player: `ok` again. This answers semantic replays: a claim sent again after a lost or expired
   answer, or after a host restart.
3. Otherwise `refused`. The claimer's game takes the quest back out of its log (`QUEST_LOG.active.remove`, both `quest_*` facts set
   to false) and shows "Another player took this request first."

The uid is the requester's peer uid (or the host's own), never a field of the data. Only personal quests are claimed, heart quests
excepted (see above). A story-category
quest on the board is shared by the story mirror (`docs/SYNC-STORY.md`), so it is never claimed. The host drops it from the board once
its own log has it.

**Showing it.** Every game rewrites its own `REQUEST_BOARD` (in place, the same `List`) to the host's board minus what this player
already has (active or done), plus this player's own heart requests. A guest's own new-day rebuild is overwritten. Until the host's board arrives a guest shows an empty
board. **No list is changed while a quest log menu is open**, because the menu's Accept removes by index. A request accepted in such a
stale menu is claimed like any other and refused if somebody else was first.

**Payment.** The quest lives in the taker's own quest log and its record. The game's own completion pays that player: gold through the
shared wallet (`docs/SYNC-WALLET.md`), items to that player, renown through `docs/SYNC-RENOWN.md`. Since one player holds the request,
it is paid once.

## Failure cases

| Situation | Outcome |
| --- | --- |
| Lost, duplicated or reordered packets | the event layer applies each claim once; states carry a revision and the host's stream id, so an old state never replaces a newer one |
| Two players accept the same request at once (guest/guest or host/guest) | both games start it locally; the host's stream orders the claims; the first wins, the second game gives the quest back |
| A guest away beyond the 10 s expiry | its claims arrive in order when it is back and are answered once; on a gap or the host's reappearance it asks for the board |
| Answer lost (host restart) or expired | the claim is sent again; case 2 above answers "yours" if it had been granted |
| **A guest drops with a request accepted** (decision) | it stays theirs: the ledger and the host's copy of their record hold it, the board never offers it, and they get it back when they rejoin. The request is not returned to the board for the others |
| A guest crashes right after accepting | the host's record edit keeps the request (see above) |
| Host restart | the board and the ledger come from the host's save, the players' records from the commit of that save (they roll back together). Claims made after that save are made again by the games that still hold the quest: granted if it is still free |
| A guest's own new day | its rebuilt list is replaced by the host's board; the host's new day decides |
| Hostile data | names are checked (string, at most 128 characters, a known personal quest), boards are bounded (64 names) and validated, states are accepted only from the host |

## Limits and assumptions (not verified in the game)

1. `ANCHOR.get_menu(Menu.QuestLog)` is not `undefined` while any quest log menu (board, Tali's or Stillwell's challenge board) is open.
   If the call fails the mod treats the menu as open and does not touch the list.
2. `CROWN_QUESTS` is an array of `{ quest, requirements }`, as `create_request_board` reads it.
3. Request-board quests are not Story category. If one is, it is shared by the story mirror and never claimed.
4. A refused claim does not undo what `QUEST_LOG.start` placed in the world. A quest whose first task has a `SuppliedItems` chest
   leaves its turn-in box. It also does not restore the claimer's crown cooldown (it stays at 7).
5. A claim refused after the claimer has already completed the quest (only possible while the host is unreachable) is kept. A
   warning is logged, and that request is then done twice.
6. A guest's checkpoint captured before its own accept but finished after the host applied the claim can overwrite the record edit
   until the next checkpoint (sub-second). A crash in that window loses the request for that player. It does not come back to the
   board (the ledger holds it).
7. A board menu open on a guest when the host's board changes shows the old list until it is closed and opened again.
8. The read marks of the board (`REQUEST_BOARD_READ_ENTRIES`) stay personal.
9. Nothing between the `request_board.fetch_pool` filter and the `request_board.fetch_pool_ready` event (the game's pick loop and
   the final retain) saves or shows the host's quest log, so the quests lent for the pick are never seen or saved. A follow-up
   request counts the other players' records as of their last checkpoint; the `days_after` of a `completed_quest` requirement is
   not checked for a lent quest (no board entry has one).
10. Other personal requirements of a random entry (`reached_skill_level`, `acquired_item`) are still the host's own: such a request
    appears only when the host qualifies (not changed; the host can still qualify, unlike a held first request).

## In-game checklist

1. Host and guest open the board on the same day: the same requests.
2. The guest accepts one: it disappears from the host's board (reopen it); the host cannot see it. The guest finishes it: the guest
   is paid once, the shared gold rises once.
3. Both accept the same request within a second: one keeps it, the other gets "Another player took this request first." and does
   not have it in their journal.
4. Next day: no request any player has taken or finished is offered again, on either game.
5. The guest quits right after accepting, then rejoins: the request is in their journal and not on the board.
6. The host quits without saving after a guest took a request, reloads and the guest rejoins: the guest has it, the board does not.
7. A crown quest taken by the guest: the next crown quest is offered (after the cooldown), not the same one again.
8. The guest takes and finishes `request_for_common_bait` (or duck mayonnaise, common pheromone): on later days
   `request_for_uncommon_bait` (or its follow-up) can appear on both boards although the host never did the first one; the host's
   journal does not list the guest's request as done.
9. `mistrimulti.requests` (debug agent) shows the board, revision, pending claims, refusals and ledger size.
