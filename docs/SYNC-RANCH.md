# Ranch sync: animals, pet, products, buildings, furniture, machines, farm and house

`mod/mistrimulti/gml/MistriMultiRanch.gml` on the event layer (`docs/EVENT-LAYER.md`). It was written against the game's
own scripts and the MMAPI hook catalog, and its logic is tested with the engine faked (`tests/test_ranch.py`). What
was seen in the real game is in the [real-game results](COVERAGE.md#real-game-results-december-2026-test-pass); the assumptions behind the rest are listed below, with an in-game checklist.

## What is shared

| Area | Owner | How guests take part |
| --- | --- | --- |
| Animals in barns and coops: name, hearts, fed, petted, age, production counter, treat and pairing, babies in the making, birthday, cosmetic, Animal Festival prize (`festival_tier`, the ribbon or trophy) | host | host publishes each barn; guests apply it |
| Hand feeding, breeding treats, feed in the mangers, adopting | host | **paid action**: vetoed on the guest, the host decides, the guest pays on the "yes" |
| Petting, renaming, dressing (the journal's cosmetic), moving between barns, selling, an Animal Festival prize | host | **reported action**: the game does it locally, the guest tells the host, a refusal is undone once |
| The daycare (Hayden's shop): which animals are there, and their state | host | in the world record; putting an animal in or taking one out is a **reported move** to or from the place `dc` (see below) |
| Animal products | host | pooled in the barn, handed to whoever walks in first, once |
| Daily animal work (hearts, ageing, production, breeding) | host | guests never produce: `animal.production_gate` is false for them |
| The farm pet: name, hearts, fed, petted | host | in the world record; feeding is a paid action, petting and renaming (the journal) reported ones |
| Furniture, blueprints, floors, wallpapers | host | **paid action** |
| New and removed buildings | host | announced to guests when the host finishes or removes one; guests cannot finish, rename or remove them |
| Apiaries and terrariums: the request and its reward | host | the request is in the world record (up to 256 machines); handing over the item is a paid action |
| Farm expansion, house size, upper floor, house look | host | **reported action** (the carpenter's menu charges at once) |

Not shared: positions and walking of animals (see below), mounts, anything inside a barn that is not an animal,
a manger or a pool (auto feeder, ocarina statue, toys), pet jobs, and the contents of machines and
turn-in boxes (those are containers; see the chest feature). Furniture and machines placed inside a building are shared
(`docs/SYNC-BUILDINGS.md`).

### Why animals are not streamed

Animals walk, path-find and eat from food markers with the game's own state machines, tied to the local grid. Forcing
positions from a stream of 20 packets per second per animal would fight those machines and use the bridge's bandwidth
for nothing a player can use. Each game therefore simulates its own animals and the **host owns their logical state**. The
one state that depends on place, "is it home tonight", is decided by the host's own copy at its day change. A carried or
ridden animal is local to the player doing it.

## The two kinds of action

### Paid actions: the guest pays on the host's yes

Hand feed, breeding treat, manger feed, adopting, furniture, blueprints, floors, wallpapers, handing an item to a machine.

1. The guest's press is vetoed (`input.take_press`, `items.use_guard`, `furniture.place_guard`, or the adoption menu's
   purchase method). Nothing is taken from the player. A breeding treat first plays the game's own conversation with Caldarus
   (`obj_player_animal`, "misc_local/feed": the same lines, picked from the guest's copy of the animals as the game picks them,
   for example "needs two hearts"), and the request is sent only when the player says yes, as the game uses the treat up only
   then. Before this the treat was asked at once, with no chance to say no (`test_breeding_treat_asks_first`). If the
   conversation cannot be shown the request is sent at once, as before.
2. The guest sends one `ranch_act` request, with what and where, never a price. One paid request at a time
   (`busy`), so the same held item cannot be promised twice.
3. The host validates against its own state and the game's data (the animal exists and is not fed, the tile is free, the
   item matches the object, the price is `buy_price * tier multiplier`, the requester is in that room), applies it as the
   game would, and replies `{ ok, pay: { g, it: [{ i, n }] }, ... }`. An adoption carries the buyer's Welcome Home perk
   (`wh`: 0, 1 or 2 for none, Welcome Home, Welcome Home II): the new animal starts with that guest's bonus hearts, read
   from the game's perk data, never with the host's. A hand feed says when the guest has Currency of Care III (`c3`), which
   lets the game feed cooked dishes; without it the host refuses a dish, as the game's own check does.
   **Perk claims.** `wh` and `c3` are the guest's word and are not checked. Perks are per player, and the only place the host
   learns a guest's perks is the player record that the guest's own game uploads (`docs/PLAYER-DATA.md`), which a modified
   client writes as freely as the request; the stored copy also lags a perk just taken by up to a checkpoint, so checking against
   it would also refuse an honest bonus. What a false claim can do is bounded: `wh` only 1 or 2 (one or two heart levels on an
   animal the guest pays for), `c3` only lets the game's edible dishes be fed (once a day per animal). `docs/SECURITY.md`: a
   modified client can ask for anything the protocol allows.
4. The layer calls `on_reply` once per request id. Only there does the guest pay (`pay`), and it receives what the host
   says it earned (`items`, `ret`, `xp`). A floor or wallpaper keeps its infusion (Quality: 10% on the sale price), as the game keeps it
   (`AriFsm.gml`, `Decor.gml`): the request carries it (`inf`), the host stores it with the covering, and the covering it
   replaced comes back with its own (`ri`). A hand feed also gives the guest the animal beads the game drops for the player who fed (the pet: its treat's tier + 1, always; a farm animal: `item_prototype_to_beads` with the guest's own Currency of Care perk), worked out on the guest from the item it fed.

| Situation | Result |
| --- | --- |
| Refused (`ok: false`) | nothing was taken; a notice says why |
| Reply lost, host restarted (`lost`) or answer forgotten (`expired`) | nothing was charged; the guest asks for a snapshot. A host that restarted from its save did not keep the action; if it did, the snapshot shows it and the item stays with the player. An expired furniture or blueprint placement was applied by the host: when the snapshot brings that piece (same place, same object, within a minute) the item is charged then, once |
| Duplicate or retransmitted request | the layer applies it once; the cached reply is repeated, `on_reply` still runs once |
| Two players, one animal, tile or machine | the host handles them in order; the second gets "already done" / "something is in the way" and pays nothing |
| The player no longer has the item when the yes arrives (sold or put away meanwhile) | a furniture piece is asked back with a pick-up that gives nothing (`nb: 1`) and the player gets a notice. The host's yes says where it put the piece (`at: { tx, ty, p?, rg? }`: its top-left in its own grid, the tables it stands on), and the take-back removes exactly that piece, also one on a table or a rug under a chair (before this it named the placement cell, which a swing aims at the table or at the chair on the rug's corner: refused as gone, and the piece stayed unpaid). Never what was put on it meanwhile: then it stays. Otherwise (a date photo, a blueprint, a piece the undo cannot find, for example after the player left the room, or after an expired answer) the action stands and the player pays what is left: the remaining ways to get something for less. Tests: `test_item_gone_before_the_placement_answer`, `test_item_gone_before_a_placement_on_a_table_or_rug` |
| The host does not answer for 10 s | the guest can try again; a late yes is still honoured |

### Reported actions: the game acts first, the host decides

Selling, renaming (an animal, or the pet: `i` is `PET_ID`), dressing an animal (`look`: a cosmetic of its kind, or `""` for none;
a refused one is taken off again), moving (between barns, and in or out of the daycare), petting, an Animal Festival prize, farm expansion, house upgrades. The game gives no seam before these (the menus do the
work inside closures), so they happen locally and the guest's tick notices the difference between its animals or
`FARM_EXPANDED`/`DECOR` and what the host last said, then sends a request (once per key while one is in flight).

| Situation | Result |
| --- | --- |
| Host agrees | nothing more (a sale whose real value differs from the guest's is corrected by the difference) |
| A house upgrade, while the host stands in the house | accepted and told to every guest at once; the host's own house is built when the host has left it, or just before its save (the game rebuilds the house only when the room starts and never upgrades it with the player inside: `Decor.gml` `setup_room`, `obj_ryis_store.gml`). Until then the host's game refuses guests' furniture in the new rooms ("Something is in the way") |
| The farm expansion, while the host stands on the farm | applied at once; the host's view is widened as the game's own "farm expand" command does (`Camera.gml` sets the bound only when the room starts). The new ground tiles show when the host enters the farm again |
| Host refuses (already sold, expecting, already bought) | the sale's gold is taken back, or the purchase (gold and items) is given back, **once**, from the cost the game's data defines |
| Answer lost because the host restarted, or forgotten (`expired`) | a sale waits for the first complete snapshot of the host after the answer: if the animal is still there the sale did not happen and the gold is taken back; if it is gone, it stands. An expired answer was applied (the host sold it, or refused it and kept it), so the animal stops being watched at once: before this the guest still had it in its copy of the host's state, took the gold back straight away, asked the sale again (refused as gone) and took the gold back a second time. Test: `test_sale_with_expired_answer` |
| Never decided: the connection was cut, the answer was lost, or the host had counted the player out for a moment (`not_in_world`) | the action is asked again (up to 30 times, a second apart) until the host decides; meanwhile host records keep this player's pet and typed name. Found in the game: a pet made during a 15 s outage was lost on both sides. The farm pet's "petted" flag (in the world record) is kept the same way, while the host's last record said not petted or the pet is being asked, and through a new session of the guest; before this every world record overwrote it (`test_farm_pet_petted_during_an_outage`). Kept through a new session of the guest only for the world (the host frame's world key) and the day it was made in: a guest that left for the title screen and came back days later, or joined another world, does not replay an old rename, move or pet |
| A move asked again after someone else moved the animal (another player, or the host meanwhile) | refused like a daycare move: the move names where the guest saw the animal (`f`), the later move stands and the guest's animal goes back where the host has it |
| Host state arrives before the guest's tick noticed | the changes are reported first (`watch` runs before every barn and world message is applied), and an animal in a pending sale is not recreated |

**Animal Festival prize.** The judging (`QuestLog.gml`, the custom requirement `submit_animal`) writes
`animal.festival_tier = max(festival_tier ?? 0, tier)` on the farm animal the player entered; `Animal.gml` saves it and
`AnimalMenu.gml` shows a bronze, silver or gold ribbon (small animals) or trophy (large). The prize money and items of the festival
quest are the entrant's own (progress record); the ribbon is the animal's. The animal record carries it as `ft` (0 = none); a
guest whose entry was judged reports `{ a: "ribbon", i, t }` and the host keeps the higher prize (a lower place takes nothing away).
Before this the ribbon stayed in the guest's game only: never in the host's save, gone at the guest's next join. Test:
`test_animal_festival_ribbon`.

## Replication

| Kind | Direction | Content |
| --- | --- | --- |
| `ranch_act` | request/result | the actions above; results of placements go to every guest |
| `ranch_stable` | host to guests | one barn: animals, fetuses, manger contents, product pool. Replaces the guest's barn |
| `ranch_world` | host to guests | farm expanded, house size/floor/look, floors and wallpapers per room, machine requests, the pet, the daycare (`dy`: one animal record each, at most 48) |
| `ranch_struct` | host to guests | buildings finished, placements of this session (and their removal) |
| `ranch_resync` | guest to host | send me everything again (after a lost answer, after the guest's own day change) |
| `ranch_photo` | both | a date photo's picture (blob), asking for one, confirming a picked up one (`docs/SYNC-FURNITURE.md`, "Date photos") |

* Barns are keyed by the position of the building (`"72:52"`), not by `dyn_index`, which each game assigns itself.
* The host publishes a barn when its record text changes (checked twice a second), the world record when it changes, and
  one barn every 3 s regardless (repair: a guest's own day-change work may have touched its copy). After its own day change
  it sends everything again, and a guest asks for everything after its own.
* A **snapshot** goes to any game that appears (`on_peer`): placements and buildings, every barn, then the world record,
  which carries how many barn messages to expect. The guest is `synced` when all arrived (barn records may be blobs, which
  are not ordered against events). Until then guests' paid actions are held with "Waiting for the host".
* Records are validated field by field (types, ranges, string lengths, known kinds and variants, at most 48 animals).
  Rejections are logged and ignored; messages from anyone but the host are ignored.
* **Host restart.** The first message of a new host stream makes the guest forget what it believed about the old one
  and take back the placements it applied for it (the new host sends the ones that survived). Guests that were away
  longer than 10 s receive a fresh snapshot because the host sees them appear again.

### The daycare

The daycare is world state the host owns and saves (gamedata `daycare`, `docs/SYNC-PROGRESS.md`). The game's daycare menu moves
the animal at once inside its own closures and charges nothing, so there is no seam to veto and nothing to pay: a guest's move
is reported like a move between barns, `{ a: "move", i, b: "dc", f: <where the guest saw it> }` to put an animal in and
`{ a: "move", i, b: "72:52", f: "dc" }` to take one out.

| Situation | Result |
| --- | --- |
| Host agrees | it moves its own animal once (calling a breeding pair off on both sides), sends the world record and the barn record (in the order that lets guests move their own copy, not remake it) |
| Already where asked (a race, a move asked again after a lost answer or a new guest session) | yes, nothing changes |
| The animal is no longer where the guest saw it (another player moved it first), it is expecting, or the barn is full or the wrong size | refused: the guest's animal goes back where the host has it, a notice says why, and the guest asks for the host's state again |
| Host restarted, or the answer lost | asked again like every reported move; a new host session forgets it and its records put the animal back where its save has it |
| The host has its own daycare menu open | refused for that moment ("The host is using the daycare"), and so is a sale: the host's menu would act on a list changed under it |

Guests apply the host's daycare from every world record: animals it lists move into the guest's daycare (the same animal
object) or are made; animals the guest has there and the host does not go back to the barn the host last named, or away.
A barn record takes an animal out of the guest's daycare. An animal whose move this player is still waiting on is left where
the player put it until the host answers. Before the host's first snapshot has arrived the daycare menu is closed on a guest
("Waiting for the host").

The game's daycare menu draws its two lists once, and its buttons then move the very animals they were drawn with without
looking again (`DaycareMenu.gml`; it stays open under its confirmation popup and the barn choice). Take-out does
`DAYCARE.remove(DAYCARE.find_lazy(animal))`: once that animal has left the list this removes the list's only other animal, or
stops the game; put-in does `animal.stable.deregister(animal)`, which stops the game once it has left its barn. Without care the
animal removed by mistake was then reported as sold, and the refusal took its price from the guest's gold. So while a guest has
the menu open its game holds the host's barn and world records (and the put-back of a refused move) and applies them, in the
order they came, once the menu has closed; the player's own moves in the menu are reported as usual and decided by the host
like any other. A move refused while the menu is open is reported and told once, not again for the same place until the menu has
closed (0.4.24: with both menus open the guest asked about eight times a second). A menu left open very long (400 held messages) asks for the host's whole state again instead.

### Products

With players connected, `animal.product_drops` moves the day's products from the (empty) ground drop into the barn's pool
(at most 16 kinds of item per barn and 999 of each, what a barn record carries; whatever does not fit stays in the game's own
drop instead of being lost).
The pool travels in the barn record. Walking into the barn (a tick check on `GRID.dyn_index`) sends `collect`; the host
hands the whole pool to the first request and the winner receives it through `ARI.give_item`. The pool is written to
`worlds/<world>/ranch.json` whenever the host saves and read back only when the day matches, so it follows the save's
timeline. With nobody connected the game's own drops are untouched.

### Placements

`rc.led` is the host's ledger of furniture and blueprints placed during the session, whether by a guest's request or by
the host's own hands (confirmed on the next tick by the game's placement counter). It is replayed to joiners and checked
every 2 s: an entry whose node is gone is announced as removed. Objects placed before the session are in every game's
copy of the save and are not tracked. Picking furniture up, rugs, things on tables and the "who may build" world option:
`docs/SYNC-FURNITURE.md`.

Building sites (blueprints):

* **A site from the save that the host removes.** The crafting table's "remove building" (`Interact.gml`, StableCraftingTable)
  takes the site away in the host's game only. A site placed on an earlier day is in no ledger, so the host watches every site
  whose crafting table it opens (`object.interact`, up to three minutes, like the sites its pickaxe aims at) and announces it
  when it is gone, also to games that join later (`rc.gone`).
* **The turn-in box is thrown out once.** Finishing a building drains the recipe from the site's turn-in box and then erases
  every piece of the site (`remove_blueprint_from_location`); erasing a storage node throws what is still in it on the ground
  (`GridUtils.gml` `erase_object_node_data`). A guest's turn-in box is a copy of the host's (the chest sync), so a guest
  empties its copy before it takes a site away (a finished building, a removed site, a lost host session): the host's game
  alone throws the left-over materials out. Before, every guest's game threw its copy on the farm as well and the drops sync
  shared it: each guest added a whole set of materials to the world.

## Hooks

`animal.production_gate`, `animal.product_drops`, `input.take_press`, `furniture.place_guard`, `items.use_guard`,
`object.interact` (new in `requires_hooks`), plus `ui.menu_opened`, `game.new_day` and `game.save_guard` (already
required). Every handler returns "allow" when multiplayer is off, so the single-player game is untouched.

Shared files changed: `MistriMultiBoot.gml` (register events and hooks, one tick call, one debug function),
`manifest.toml` (hooks), `README.md` (one bullet).

## Assumptions only the game can confirm

1. `input.take_press` gives `local_key` `misc_local/feed` (animal and pet), `misc_local/place_animal_feed` (manger, with
   `subject.left`), `misc_local/give_item` (machine, `subject.node`), and a vetoed press leaves the held item alone.
   Read from the scripts; the veto semantic is from the hook page.
2. The Adoption menu calls `self.adopt_animal_to_building(...)` through the menu struct, so replacing that member on a
   guest (the same trick as the title menu in `MistriMultiSaveSpace.gml`) takes effect. Its first argument is a
   `dyn_index`.
3. `use_item` returning `false` after `items.use_guard` is harmless for the player state machine (`false` equals
   `UseItemSuccess.None`; the game's own "too tired" path returns `false` the same way), and `owner.cell_select` is the
   blueprint's target.
4. `Grid.write_node`, `write_blueprint_to_location`, `erase_object_node`, `remove_blueprint_from_location`,
   `expand_farm()` and `DECOR.apply_house_upgrade(...)` are safe to run when the player is not in that room (the game
   does so for the stairs, but not for the others), and a guest in another room gets the visual result when it enters.
5. `write_node(x, y, building_object, variant)` on a guest reserves a dynamic room of its own, and everything in this
   file refers to buildings by position, not `dyn_index`. Placements, machines and the room checks use the same name for
   the inside of a building (`"b72_52"`, `docs/SYNC-BUILDINGS.md`); crops and soil inside are the farm and terrain features'.
6. `ARI.give_item(id, n)`, `ARI.inventory.remove(id, n)`, `ARI.modify_gold`, `ARI.gain_xp`, `PET.*`, `DECOR.*`,
   `FACTORIES`, `EXPANSION_COST`, `GAME_STATS.furniture_placed[object]` have the shapes read from the scripts.
7. JSON booleans survive `json_parse` as booleans (the terrain feature relies on it too), and `int64` values
   (`birthday`) survive as numbers.
8. A node's `parent_grid`, `top_left_x/y`, `blueprint_id`, `blueprint_top_left_x/y`, `production_request`,
   `production_tier`, `day_count` and `renderer` are as the scripts show.
9. Hearts: the host sets them directly (`add_heart_points` would pay the host's XP), so the host's Ranching skill never
   grows from a guest's pet, and the guest's own XP is paid locally on the host's yes (feed) or by the game (pet).
10. `Stable.on_new_day()` really runs on guests and `game.new_day` fires after it; if guests do not run it the repair
    messages simply find nothing to repair.
11. `game.save_guard` runs before the game writes the house into the save, and the host's house is rebuilt from `DECOR` when it
    wakes up in it (the room starts again after the night). `CAMERA.room_view_bound_width` and `room_width()` are reachable from
    a mod as the game's own scripts use them.
12. The StableCraftingTable node passed to `object.interact` carries `blueprint_id` and `blueprint_top_left_x/y`, as every piece
    written by `write_blueprint_to_location` does, and a site's turn-in box answers `inventory.slot(i).drain()`.

## Known limitations

* Picking furniture up with the pickaxe on a guest is a host request (`docs/SYNC-FURNITURE.md`). Blueprint sites are only
  removed by the host.
* Placements before the session, and changes the host made and saved before a guest copied the world, are only as
  synchronised as the guest's copy of the save. A guest should re-download the world when the host restarts.
* Furniture can be placed in the farm, the house rooms and inside the player's buildings (as long as the game lets that
  object stand in that location), and not stacked via the guest's own placement.
* Finishing a building is the host's job (a guest is told to ask); its materials sit in a turn-in box that is a container.
  A finished building's interior (greenhouse crops and water, furniture, chests) is shared by the features in
  `docs/SYNC-BUILDINGS.md`.
* The pet's look (variant, cosmetic) and its job are not in the world record: each game keeps its own, and a job's finds are
  made by every game's own pet (each player gets them). A cosmetic changed on an animal in the daycare is not reported.
* Babies are named in the popup of whoever sleeps; the host's name wins. Animals standing outside at night are judged by the
  host's copy.
* A treat-fed animal a guest puts in the daycare drops its treat in that guest's own game (the game's menu does it, as for a
  move between barns); the host's copy calls the pairing off without dropping a second one. While a guest has the daycare
  menu open, the host's barn and world records wait until it is closed (see "The daycare").
* A guest cannot give a farm expansion's or a house upgrade's follow-up gifts (recipes) to others: those stay personal.
* An item thrown away while a paid request is in flight (see above) is an unhandled corner. A farm expansion applied while the
  host stands on the farm shows its new ground tiles only when the host enters the farm again.
* The event queue is shared with every feature; very large barns fall back to blobs, which are slower.

## In-game checklist

Two games (host and guest) with a farm that has a coop, a barn, a chicken, a cow and a pet:

1. Join: the guest's animals, names and hearts equal the host's; F8 shows no warning; `mistrimulti.ranch` (debug agent)
   reports `synced: true`.
2. Host pets, feeds and renames an animal: the guest's journal shows it within a second. The guest pets another animal:
   the host's hearts go up once, even if both pet the same one.
3. Guest hand-feeds a chicken: the press does nothing visible until the answer, then the item leaves the hand once.
   Both feed the same animal: one loses, keeps the item and sees a notice.
4. Guest puts hay in the manger: the host sees it, and the chickens eat it.
5. Guest adopts an animal: gold is taken once, the animal appears for both; adopting into a full barn costs nothing.
6. Guest sells an animal: the host loses it, the guest keeps the gold; both sell the same one: one loses the gold back.
7. Sleep with the guest in the barn and out: the host's products are not on the ground; both walk into the barn and
   exactly one gets them. Save, quit, reload the host the same day: the pool is back.
8. Guest places a chair, a blueprint, a floor, a wallpaper: vetoed, then appears for both, item gone once; two players on
   one tile: one wins. Host places furniture: the guest sees it. A third player joining late sees all of it.
9. Host finishes a building from the blueprint: it appears for the guest and takes animals.
10. Host and guest hand the requested item to an apiary: one gets the reward.
11. Host buys the farm expansion and a house upgrade: a guest not on the farm or at home sees them; a guest standing there
    sees them after leaving. A guest buys the next upgrade at the carpenter: the host has it, no refund. Again with the host
    standing in the house: the walls do not change around the host; it has the new rooms after walking out. A guest buys the
    expansion with the host on the farm: the host can walk into the new land and the view follows.
12. A guest builds a site and fills its turn-in box with more than the recipe needs; the host finishes it: the left-over
    materials lie on the farm once (count them in every game). A site from yesterday's save that the host removes at its
    crafting table goes from the guest's farm within a few seconds.
13. A guest lays a Quality floor, another guest replaces it: the Quality floor comes back with its Quality mark.
14. Kill the host mid-session, restart it from its save, reconnect: the guest's placements from the lost session are gone,
    nothing was charged for unanswered actions.

## Tests

```sh
python3 tests/test_ranch.py            # all, about 30 s
python3 tests/test_ranch.py test_feed_pays_once test_furniture
python3 tests/test_daycare.py          # the daycare
python3 tests/mutate_daycare.py        # seventeen daycare rules broken in turn
```

`tests/ranch_fake.py` is the stand-in for the game (animals, barns, a farm grid, house decor, a pet, apiaries, an
inventory), one per simulated game; the GML runs unmodified in `tests/gml_subset.py` over the simulated helpers and lossy
network (5 to 20 % loss, duplicates, jitter) with one host and two guests. The tests cover: snapshot and changes,
rejoin, a guest away for 14 s, host restart (an unanswered feed, an unanswered sale, placements of the lost session), a sale whose answer expired, undecided
actions of an earlier day or another world not replayed, a move asked again after a later move,
payment exactly once under loss and duplication and under races (feed, adoption, sale, expansion, house upgrade,
placement on one tile, a machine), refusals that cost nothing, products pooled/collected once/kept across a save, pet, treat
and pairing, the beads of a hand feed and the guest's own perks (Currency of Care III dishes, Welcome Home), the pet renamed
and an animal dressed by a guest, manger arrays edited in place, floors and wallpapers with the old covering returned (and their infusion,
`test_decor_keeps_its_infusion`), blueprint to building, a site's turn-in box thrown out once (`test_site_materials_thrown_out_once`),
a site from the save removed at the host's crafting table (`test_site_from_the_save_removed_by_the_host`), a house upgrade bought
while the host is inside (`test_house_upgrade_bought_while_the_host_is_inside`), the expansion while the host is on the farm
(`test_expansion_bought_while_the_host_is_on_the_farm`),
room rules, the single-player no-op, and hostile requests and records (about forty malformed requests, bad and forged
state: no change and no exception). `python3 tests/mutate_ranch.py` breaks 32 rules of the GML in turn (charge twice,
no refund, no veto, no price check, no room check, no beads, the guest's perks ignored, a rename, a cosmetic or a festival ribbon not reported, ...)
and requires the tests to notice each one.
What the tests cannot show is the real game: everything they run against is the faked part.
