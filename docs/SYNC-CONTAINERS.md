# Containers, world items and gifts

Files: `mod/mistrimulti/gml/MistriMultiContainers.gml` (chests), `MistriMultiDrops.gml` (items on the ground, gifts, loot
seeds). Built on the event layer (`docs/EVENT-LAYER.md`). Tests: `tests/test_containers.py`.

The rule for everything here: **items are never created or destroyed by the network code.** Every movement is a transfer
between two places (a chest slot, a player's inventory, an entry in the world item table), and a transfer is applied by the
host exactly once or refused as a whole.

## What is shared, what is not

| Thing | Decision |
| --- | --- |
| Chests, fridges, turn-in boxes (any furniture node with `interaction_chest`) | Host-owned. Replicated to every guest. |
| Apiaries and terrariums (furniture nodes with `factory`): the bees and bugs inside | Host-owned like chests (the host's machine is the one that produces at its day change, `NewDay.gml`: only a full machine counts its days, and is saved). The host takes only what the machine's menu takes (`with_tags`: every legal tag, no illegal one), because its day reads each item of a full machine as a bee or bug (`factory_rewards_index`). The request and its reward are the ranch's (`docs/SYNC-RANCH.md`). A machine asks for an item only while it is full, and the game drops the request when the menu of the player who emptied it closes (`Factories.gml`, `factory_node_set_full`); that menu is the guest's, so when a guest's move leaves the host's machine not full, the host drops the request (and the tier) at once, and the ranch's world record takes that to every player (`test_machine_forgets_its_request_when_not_full`). Up to 0.4.18 machines were left out: a guest's bugs stayed in its own copy, the host's machine never filled, and they were gone when the guest left. |
| **Shipping bins** | Host-owned and synced like chests; the **host** sells them once at its end of day, into the shared wallet. See below. |
| **Lost and Found** (the box in town, `LOST_AND_FOUND`) | Host-owned and synced like a chest (key `<Town>:lost_and_found`). See below. |
| Items on the ground (`obj_item`) | Host-owned table with ids, published 2 s after they appear. |
| Gifts between players | An entry in the same table that only the recipient can claim (F9). |
| Loot rolls (treasure chests, rocks) | Seeded from the host's seed, so the roll depends only on (host seed, source). |
| Shop stock and prices | Per player and local. See [Shops](#shops). |
| Player inventories | Stay local to each game; mirrored into the host's record (see [Crash safety](#crash-safety)). |
| Not covered | Auto feeders, seal tablets, the museum, the player's own bed/closet menus (all other `Menu.Storage` users). |

### Shipping bins (decision)

Money is collective (one pool for everyone, [SYNC-WALLET.md](SYNC-WALLET.md)), so the bins are shared too. The game's
end-of-day sequence calls `sell_shipping_bin_items()` in every game that runs it and pays the local player with
`ARI.modify_gold`. To sell each item once:

- `MistriMultiContainers.gml` treats every node whose `interaction_chest.shipping_bin` is true like any other chest: the host's
  bins are the truth, every guest has a replica, and any player may put items in or take them back (provenance is not tracked,
  as for chests).
- The **host's** end of day sells the host's bins, which hold everything every player put in. Its payment goes into the pool
  with the host's perks (`bin_value` applies the seller's perks, e.g. Back in Vogue). Items the host did not hold yet (a request
  still in flight) stay in the bin and sell the next day.
- A **guest's** end of day also runs `sell_shipping_bin_items()` on its replica. Its payment is dropped by the wallet (the
  first gold change of an end-of-day sequence on a guest is that payment), so nothing is paid twice. The guest's end-of-day
  summary shows what its own copy held, which may differ from what the host really sold.
- The emptying of the replica by that guest's end of day is not a player's move: it is not sent to the host. The guest asks the
  host for the bin again (`chest_open`) and shows the host's contents, so the bin is not shown empty while the host still holds
  its items. A host broadcast that arrives between the game's emptying and the guest's next tick replaces the slot as it is
  (no "take back" of items the player never had).
- An edit of a bin slot that is still **waiting for the host** (no request could be made: the host was out of reach) is the
  player's move, not the sale's. The guest keeps what the edit made of the slot (`want`); if its end of day empties that slot,
  the slot is written back to it and the edit is sent once the host can be asked, during the end of day or after. The host
  applies it if the slot still holds what the guest assumed, or refuses it and the guest gets its items back. Before, the
  emptied slot looked like an undo (or like the sale): items put in were lost, items taken out stayed in the host's bin too.
- Order does not matter: whoever sleeps first, the host's sale happens once, when the host's own end of day runs.
- Limitation: if the host never ends the day, nothing is sold; items put in after the host's sale wait for the next day.

### Lost and Found (decision)

The game keeps one inventory for the box in town (`LOST_AND_FOUND`, saved in the host's player file; `obj_lost_and_found.gml`
opens a storage menu on it) and on Mondays moves the items left on the ground in town-like places into it, with two "dingy"
items (`NewDay.gml`). It is a town facility, so it is one box: `__mistrimulti_ct_index` adds it as a chest that is not a furniture
node. Found in the tests: before, a guest's box was its copy of the host's save, and the host's items in it could be taken a
second time; items lost by anyone (they become the host's lost items, see World items) only reached the host's box.

- The host's Monday fills its box and the change is announced like any chest change.
- A guest's own end of day also fills its replica (its private leftovers and its own two dingy items). As for the bins, that is
  not the player's move: it is not sent, and the guest asks for the host's box again. So the world gets the host's two dingy
  items per week, as a single game does.
- The box is not opened through `object.interact`, so there is no lazy refresh on open; the replica follows the host's events.

## Chests: protocol

Every chest has a **key** (`<root location>:<x>,<y>`, nested grids add `<parent x>,<parent y>/`) and a **revision** that only
the host increases. A **slot state** is `{ it: item as LiveItem.serialize(), n: count }`. On the wire items travel in a
**pack**: `t` = the distinct items (only their set fields), `s` = `[[slot, index into t or -1, count], ...]`.

The host's inventory is the truth. A guest's `node.inventory` is a **replica** that the game's own menus edit freely
(the menus are not intercepted). Every bridge tick the code compares each slot's `updates` counter with what it saw; a slot
whose content differs from the last authoritative state ("base") is **dirty**.

| Kind | Direction | Content |
| --- | --- | --- |
| `chest_tx` (request) | guest -> host | `{ x: [ { k, t, o } ] }`: for one or more chests, ops `[slot, remove item index, remove n, add item index, add n]`. The change of every dirty slot since the last request, in ONE request. |
| result of `chest_tx` | host -> everyone | `{ ok, x: [ { k, v, t, s } ] }`: per chest the new revision and the authoritative state of every slot the request named. On refusal `ok:false` with the current states. |
| `chest_state` (event) | host -> everyone | `{ k, v, t, s }`: slots the host (or the game's own code) changed. |
| `chest_open` (request) | guest -> host | `{ k }`. The host streams the whole chest as `chest_snap` events to that guest, then answers. |
| `chest_snap` (event) | host -> one guest | `{ k, v, n, t, s, e }`: a slice (<= 5.5 KB) of the chest as of now; `e` marks the last slice. |

**Host, applying `chest_tx`** (once per request id, by the event layer): validates shape and ranges (`≤ 8` chests, `≤ 128` ops each,
`≤ 64` distinct items, counts `1..9999`, no slot twice, known item ids, no self-using items, `≤ 6500` bytes), that the guest is
in the chest's location (except for a request made while the guest's crafting menu was open, which may take, never put, from a
chest anywhere: see Crafting below), then applies every op in order. An op is: remove `rn` of item A from the slot (the slot must hold at
least that many of an equal item), then add `an` of item B (`slot.room_for_item(B) ≥ an`: stack limit, tags, soulbound).
If any op fails, every touched slot is restored and the request is refused. Because ops are **deltas, not absolute states**, two
guests taking different amounts from one stack both succeed; the second fails only when not enough is left.

**Guest, applying any authoritative state** (`__mistrimulti_ct_reconcile`): the slot has no unsent edit -> it becomes the
host's state. The slot has an unsent edit of the same item -> counts merge (`local + auth - base`); if the merge is
impossible (the host has less than the menu already took) the difference is taken back from the player; if it overflows the
stack, the excess is given back. An unsent edit of a different item is undone. The menus refresh by themselves because the
slot's `updates` counter changes.

**Guest, refused or lost request**: for every slot of the request the menu's movement is undone on the player (items the
player received are removed from the hand/inventory, items the player put in are given back), then the slot takes the host's
state. All undo movements of a request are netted per item and applied gives-first, so nothing is "taken" that is still on its
way back. If the player already moved the items on inside the menus, they are pulled out of the puts that have not been sent yet.

**One request at a time per guest, all dirty chests together.** A later move may depend on an earlier one (take from chest A,
put into chest B). One request in flight, and everything dirty in one request, means a later put can never reach the host
before the take it depends on is settled; a refusal undoes both. Requests over the size limits (for example a sort of 54 very
different stacks) are not sent: the change is undone and a warning is logged.

### Crafting

The game's crafting takes what a recipe needs from the player's inventory first and then from **every** chest whose "Crafting
Storage" switch is on (on by default), wherever the chest is (`Recipe.gml`, `maximum_fulfillment_for_component` and
`pay_component_costs` walk all of `STORAGE_NODES`, which holds the chests of every place). On a guest that consumes from the
replicas and is sent as a take like any other change. A take from a chest in another place would be refused (the player is not
there) and the chest would get the ingredients back while the player keeps what was made, so: a guest notes that its crafting
menu (`Menu.Crafting`, which every station opens) was open since its last request and marks the next request `cr: true`; the
host skips the location check for such a request as long as it only takes. Nothing else changes: the take is applied once or
refused as a whole.

### Revisions, joining, gaps

- Each host change batch increases the chest's revision by 1; every event and result carries it. A synced guest accepts
  revision `r+1`, ignores `<= r`, and on a jump marks the chest unsynced and asks `chest_open`.
- **Snapshot on join** (`on_peer`): the host streams every chest to the new guest in slices, the chests of the guest's own
  location first, two events per bridge tick, only while the host's backlog is below 16 events (back-pressure). A guest that
  was away (`on_peer` again, or `on_gap`) gets the same.
- **Lazy refresh on open**: `object.interact` (an override that always defers) makes a guest ask `chest_open` when it opens
  a chest. The menu opens immediately on what the guest has; edits made on stale contents are checked by the host.
- Alone, the host stops watching chests; the first guest gets a full snapshot.

## Chests: crash safety

Player inventories are checkpointed to the host about every 5 s. A chest transfer changes two places (the chest and the player
inventory) that are saved separately, so a crash between them would duplicate or lose items. Therefore, when the host applies a
transfer for a guest it **also edits that guest's stored player record** (`mistrimulti_ct_record_apply`): takes are added to
the record's inventory, puts are removed from it. The guest's next checkpoint replaces the record with its live inventory,
which says the same. The guest also asks for an immediate checkpoint after a pickup grant. A guest crash before its checkpoint
therefore reloads a record that already agrees with the chest. The same is done for world item claims, gifts and drops that
come out of an inventory. A checkpoint taken after the move but before the host applied it (a throw is published 2 s later; a
chest edit waits while another request is in flight) already has the change, so the host's edit counts it twice, and a
checkpoint only uploads a record that changed. Found in the tests: a guest who threw items and then quit came back with them
missing a second time; a take was doubled. So every answer that says the host applied a move of this guest (a chest
transaction, a drop or gift, also an expired one) makes the guest send its record once more even if it did not change
(`mistrimulti_player_record_edited`, MistriMultiPlayerSync.gml); that upload leaves after the host's edit. Remaining windows (unverified, see below): a checkpoint that was captured just before the guest
applied a reply and reaches the host afterwards overwrites the host's edit until the next checkpoint (sub-second plus the
checkpoint interval); an item the player consumes, trashes or drops from the hand between the take and a refusal cannot be
taken back (a warning is logged and the difference remains); a **host** crash rolls the chests back to its last save while
guests keep what they took (the usual rule of the event layer).

## World items

State per game: `table[id] = { id, loc, x, y, g: [[item, n]], by, f }`; the host's table is the truth; every other game mirrors
it. Every `obj_item` instance is a puppet of an entry, or a private item that nobody else knows.

1. **Appear**: any `obj_item` this game did not create from the table is polled each bridge tick. It is private for 2 s
   (`PUBLISH_TICKS`), during which the dropper's own pickup works as in the game and costs no traffic.
2. **Publish**: after 2 s (and only in a shared location, not in a per-player dungeon floor; a thrown item stops being
   "thrown" then, so it cannot later slide into a chest while the table still holds it) `item_drop` (request) asks the host
   to create the entry; the answer is broadcast; the dropper's instance becomes bound to the entry and every other game spawns
   a puppet if it is in that room (and when it enters the room later).
3. **Pickup is a claim.** `obj_item` starts its own pickup by setting `kill_timer`/`kill_target = obj_ari`. Every frame the mod
   cancels this for bound instances the same way the game refuses a full inventory (`kill_timer = -1; lerping_to_player = false`)
   and sends `item_claim`. The host removes the entry and broadcasts; **every** game deletes its instance; the claimant (and
   only the claimant) receives the items (`give_item`, or `use_item_fast` for auto-use items). A second claimant gets
   `gone` and its instance disappears. A claim whose answer **expired** from the host's cache (`docs/EVENT-LAYER.md`) was
   handled, but may have been a grant or a refusal: the host keeps each guest's newest 64 grants (claim id, entry, items) for
   the identity bound to its install, and the guest asks `item_claim { w: claim id }`; a grant comes back once as an ordinary
   one, a refusal has none. Up to 0.4.18 the guest only forgot the claim: a grant had already taken the item out of the world
   and into its stored record, so the player never got it and the next checkpoint dropped it from the record too
   (`test_an_expired_claim_answer_still_gives_the_items`).
4. **Day change** (`game.new_day`, host): every entry is pushed into the host's `GRIDS[loc].lost_items` (the game's own place for
   items left behind, saved with the world), the table is cleared, every game destroys its puppets and the dropper's bound
   instances. A new loot seed is chosen.
5. **Leaving a room**: the game keeps every loose item of the room as a lost item of its grid (`store_loose_items_as_lost`,
   holding the instance's own `items` list) and creates them again as new items when a player comes back. For a shared
   item (bound to an entry, or published and waiting for its answer) that stored copy is taken out again as soon as the
   instance is seen gone, matched by that list, so it comes back only as the entry's puppet. Without this every exit and
   return made a new entry of every shared item (found in the game: the table filled up with copies in a few days).
   A publication whose answer expired (the host has the entry, the dropper never learned its id) also takes out the
   stored copy of a dropper that left the room meanwhile; it published that copy again when the player came back, two of
   the item (`test_an_expired_drop_answer_after_leaving_the_room_keeps_one_copy`).
   Private items keep the game's own behaviour.
6. **Save**: `game.save_guard` on the host removes the puppets for the moment of the save (the game would store them as lost
   items too) and respawns them half a second later.
7. **Host restart**: the table is gone with the host. Droppers' instances turn private again and are published again; puppets
   disappear; nothing is duplicated because no instance is ever granted without a claim.
8. **Back-pressure/limits**: 256 entries, 6 groups of one item id per entry, 999 units, 8 unconfirmed publications per game.
   A refused publication leaves the item private.
9. **Join**: the host streams the table (`item_snap`, 2 entries per event, 2 events per tick) with a `reset` flag and the list
   of all entry ids first. A guest that already has this host's table (it was out of reach) keeps what is bound and only drops
   the entries that are not in the list; making its own drops private again published them a second time.
   The guest's world is the host's download, which holds the host's lost items: `save.game_loaded` on a guest takes them out
   of every grid, because the host makes them shared entries when it comes into their room (found in the game: both games
   made them again and published them, two of everything). A room the host has not visited that day shows them only after it does.
10. **Places**: a static location by its LocationId, and the inside of a barn, coop or greenhouse by its building's name
   (`b<x>_<y>`, MistriMultiBuildings.gml), since the games number insides differently. Found in the game: insides were not
   shared at all, so products and anything put down in a barn stayed on one screen.

### Gifts (F9)

The game has no player-to-player transfer (gifts go to villagers). F9 takes the stack in hand and gives it to the nearest player in the room as
an entry with `f = recipient uid`, placed at their feet. The stack leaves the giver's inventory at once and the stored record
is edited; if the host refuses it, it is given back. Only the recipient can claim it (`locked` for everyone else, the instance
is shown but never picked up). Unclaimed gifts follow the day-change rule and become ordinary lost items of the host.

### Loot

A loot roll that matters is made from a seed the host chooses (per world session and per day, sent at join and in `item_day`):
`random_set_seed(FNV(seed + source))` runs from `dungeon.treasure_chest` (source = location + chest position) and from
`resource.node_picked` for a rock that breaks (source = location + rock position), and `randomize()` restores the game's own
randomness a few frames later. The outcome is a pure function of (host seed, source): no reroll, the same on every game. Nothing
else is rolled twice because each drop is published once (above). Tree chops and other drops are not seeded.

## Shops

Decision: **stock and prices are per player and local.** The game's shelves are unlimited (`constant_stock`) or a daily rotation
seeded from `Game.unique_identifier` and the day (`random_set_seed(Game.unique_identifier + days)` in `Stores.gml`), which is
identical on every game that loaded the host's save. Whether an entry is offered at all depends on the player's own progress
(`purchasable()`: recipes, cosmetics, one-time unlocks), and a purchase is paid from the buyer's own gold. Nothing needs to be
agreed between games, so nothing is synced; a purchase only changes the buyer's inventory and gold, which reach the host
through the player record. `store.purchase`, `store.stock` and `items.give` are therefore not used.

## Assumptions about the game that could not be verified here

1. `STORAGE_NODES` lists every node that has `inventory`; `node.parent_grid`, `grid.parent_node`, `grid.location_id`,
   `grid.dyn_index` exist as read in the scripts; the same chest has the same key and position in a guest's copy of the world.
2. The game's storage menu changes slots only through `slot.add/remove/swap/drain` and direct assignment, all of which
   increase `slot.updates` (the menus rely on it). `Inventory.sort()` and the stack button change slots the same way.
3. `ARI.give_item(item, count, ...)` and `ANCHOR.get_menu(Menu.Storage).left_menu.hand` behave as read in the scripts.
4. `object.interact` is called for chests (`Interact.gml`) with the node; the override returns `undefined` and so never claims it.
5. `obj_item` cancel: after `kill_timer = -1; lerping_to_player = false; v = 0` the item keeps lying there and chases again
   (the game's own full-inventory branch does exactly this). The mod's tick runs at least once between the start of the pickup
   (`kill_timer = 5`) and its completion (about 5 frames).
6. `with (obj_item) array_push(list, id)` yields instance ids usable with dot access and `string()`. `instance_create_layer` plus
   `setup(List)` plus `final_x/final_y/v_counter` spawns a resting item (the pattern of `restore_lost_items`).
7. `instance_destroy` inside `game.save_guard` is honoured before the game runs `store_loose_items_as_lost()` in the same call.
8. `random_set_seed` followed by `randomize()` leaves no lasting effect; the hooks `dungeon.treasure_chest` and
   `resource.node_picked` fire before the respective rolls (as the hook documentation states).
9. `end_of_day_status` or `end_of_day_sequence` is set while the end-of-day sequence changes containers (used to ignore the
   game's own bin changes on guests and to recognise the shipping payment, see SYNC-WALLET.md).
10. JSON `null` in a parsed item may arrive as `undefined` or `pointer_null`; `is_nullish` is used everywhere.
11. `mistrimulti_player_load/store` and `r.player_sessions[slot]` keep their meaning, and storing a record with the same revision
    is accepted by the guest's next upload.

## Known limitations

- Chests inside player buildings (barn, coop, greenhouse, mini museum) are keyed by the building's place on the farm, not by
  the game's own grid number, and only a player in that building may use them (`docs/SYNC-BUILDINGS.md`). Items lying on the
  ground inside a building are shared under the same name (World items, 10).

- Hostile guests: structure, ranges and capacity are validated; **provenance is not** (the host cannot check that a guest owned
  what it puts into a chest or claims to have dropped). Same as the rest of the player data.
- A modified guest can ask again for one of its own kept grants that it was already answered for (`item_claim { w }`) and get
  those items a second time in its own inventory; nothing leaves the world or anyone else (the same as the fish trap's parcels).
  A guest whose grant answer and then the answer to its `w` request both expire gets nothing.
- A refusal that must take items back from a player who has already put them into a request that is still in flight (only
  possible when the host changes the same slot at the very moment, with lag) records a **debt**: what the refusal of that
  other request gives back is cancelled against it. If that other request is accepted instead, the debt stays and one
  stack is duplicated; a warning is logged. The randomised tests with host edits at 20-200 ms intervals under 15-25% loss
  hit this about once in fifty runs; real menu use is far slower.
- Crafting from storage on a guest consumes from its replica and is sent as a take; if it is refused (another player took the
  same items at the same instant) the crafting result cannot be undone. A take from a chest in another place is not refused
  (see Crafting).
- A guest that takes a bee out of a machine and puts it back before closing the menu loses the machine's request (the host
  drops it as soon as the take arrives); the game keeps it, since the machine is full again when that menu closes.
- Moving items between players through the same chest at the same instant is correct but can look jumpy (a refused move
  returns the items a moment later).
- Entries in a location other than the host's are only spawned when someone enters it.
- Furniture placement/removal is not synced here; removing a chest on a guest drops its replica contents as private items.
- Shipping bins are sold by the host only: nothing is sold if the host never ends the day (see Shipping bins).
- A machine a guest takes a bee or bug out of keeps the host's request: the game clears a machine's request when the menu of
  the player who took it out closes (`factory_node_set_full`), which runs in that player's game only, and the host's world record
  brings the request back (`docs/SYNC-RANCH.md`). The request can then still be handed in.
  A machine filled or emptied by another player shows its new sprite after the room is entered again (the game sets it when
  a menu closes and when the room is built).

## In-game checklist

1. Host + guest: put an item into a chest on the host, open it on the guest: contents match (also after the guest joins late).
2. Guest takes half a stack; the host's chest and a second guest's open menu update without reopening.
3. Both guests take more than half of one stack at the same time: exactly one succeeds, the other's menu corrects itself and its
   inventory has no extra items.
4. Take from chest A and put into chest B within a second while the network is lagging (use a throttled link): totals stay equal.
5. Kill the guest's game right after a transfer, restart it and rejoin: no duplicate and no missing item.
6. Sort and stack buttons in a shared chest; a chest with 54 different items.
7. Drop an item on the farm as the guest; the host sees it after about 2 s; both walk to it: only one receives it.
8. F9 with a stack in hand next to the other player; only they can pick it up; walk away from a refused give.
9. Sleep with unclaimed items on the ground: they are in the host's lost items next day, nothing is left on guests.
10. Shipping bins: put items in the host's and the guest's bins; both see all of them. The host sleeps: the whole content is sold
    once and the gold goes to the shared pool (every HUD changes by the same amount). The guest then sleeps: no extra gold.
    Repeat with the guest sleeping first.
11. Guest fills the host's terrarium with four bugs: the host's terrarium holds them (open it on the host), and after three of the
    host's days it asks for an item. A bee offered to a terrarium is refused by the menu.
12. Break a rock and open a dungeon treasure chest on both players' games (same node, same day): same loot; random drops
    elsewhere still vary.
13. `mistrimulti.containers` and `mistrimulti.drops` (debug agent) show chests/synced/transactions and table/tracked/pending.
14. Lost and Found (after it is unlocked): the host takes an item from the box, a guest then opens it: the item is gone there too.
    A guest takes an item: the host's box loses it. On a Monday, after both slept, every game shows the same box.
