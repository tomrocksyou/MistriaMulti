# Furniture and decorations: placing, moving, picking up, and who may build

Furniture, rugs, things standing on tables, wall pieces, floors, wallpapers and blueprints are shared the Coral Island way: the
host's world is the one world, every change goes through the host exactly once, and the host decides who may change it. The
code is the "furniture" section of `mod/mistrimulti/gml/MistriMultiRanch.gml` (the placement part was already there,
`docs/SYNC-RANCH.md`), the world option lives in `MistriMultiHearts.gml` with the other world options. The logic
is tested with the engine faked (`tests/test_furniture.py`); what was seen in the real game is in the [real-game results](COVERAGE.md#real-game-results-december-2026-test-pass).

## Audit (before this change)

What the game does, and what the mod did with it. Game files are the decompiled scripts.

| Piece | Game | Mod before | Gap (now fixed unless marked) |
| --- | --- | --- | --- |
| Placing furniture, wall pieces | `use_item.gml:85-124` (`GRID.write_node`, `GAME_STATS.furniture_placed`, infusion, date photo) | guest: vetoed in `furniture.place_guard` (`Furniture.gml:572`), paid `ranch_act` request, host `write_node`, ledger `rc.led`, snapshot to joiners | none for a piece on the floor |
| Host's own placement | same | `watch` + `find_new`: looked for the object on the room grid only | a rug or a piece on a table was never announced; two pieces of one kind placed side by side before the 10-tick check could be matched to each other's place (newest checked first, cells scanned in order) |
| Rugs | `Furniture.gml:670-672`: a rug lives in `node_rug_id`/`node_rug_parent`, under objects | placed through the host, but the ledger check looked in `node_parent` | the host's ledger dropped the rug as "removed" 2 s later: a late joiner never got it and `rc.gone` got a bogus removal; guests could not remove a rug |
| Things on tables | `Furniture.gml:595-608`: `write_node` on a cell with a table writes into the table's `child_grid` (up to 3 high), `top_left` in the table's coordinates | the guest's placement request named the room cell, so the host's and the guests' `write_node` recursed the same way | same ledger problem as rugs (the node was checked on the room grid); removals could not name a piece on a table |
| Picking up (pickaxe) | `Pick.gml:96-117` takes the first object of the 2x2 block at the target, a rug only when no object stands there; `Pick.gml:468-547` takes the highest layer standing on a table first, else the piece; the items drop at the picker's feet; `can_pick_node` `Pick.gml:2-73` | **not intercepted on a guest**: the guest's game removed its own copy and got the item, the host kept the piece | **duplication**: two players picking the same piece both got it, and the host could pick it again |
| Host picking up | same | `tool.targets` noted the node at the exact target cell | a rug, a piece on a table (the swing takes the piece, not the table) and the 2x2 block were missed: nobody was told |
| Moving | there is no move mode: a piece is picked up and placed again | | covered as pick up + place |
| Floors, wallpapers | `DECOR.apply_flooring` / `apply_wallpaper` | paid request, world record | none |
| Blueprints (new buildings) | `use_item.gml:126-139` | paid request; the host finishes buildings | none |
| Chests | `GridUtils.gml:287-321`: erasing a chest drops its contents | a guest's pick-up dropped its replica contents as private items | refused for guests while not empty (below) |
| Fences, sprinklers | furniture, but the farm sync owns them (`docs/SYNC-FARM.md`): no entry in the furniture ledger, and a shared one is never handed to a guest as if it were its own (fixed in 0.4.25) | a guest's pick-up is a reported edit | **not changed**: two guests picking the same fence can both get it |
| Date photos | `use_item.gml:122` copies the photo into the node | placement records carry no photo | a guest could not put one up, saw no picture in the host's and could not pick one up; now shared with the picture ("Date photos" below) |
| Who may build | | nobody could be stopped | new world option |

## Picking up

On a guest the pickaxe's `tool.targets` filter (`mistrimulti_ranch_tool_targets`, guest branch `__mistrimulti_ranch_guest_pick`)
looks at each target cell the way `pick_node` will. A cell whose first hit is furniture (not a fence or a sprinkler) and which
the game's own `can_pick_node` allows is **taken out of the swing**, always (also while waiting for the host or when building is
host-only), so the guest's own copy never loses the piece by itself. When the swing is final (released, as the farm sync does)
one request goes out per piece and swing:

`ranch_act { a: "pick", l, x, y, o, tx, ty, rg }` - the room (`l`: a LocationId or a building's name, `docs/SYNC-BUILDINGS.md`),
the swing cell, and what the guest saw there: object id, its top-left cell, rug or not.

The host (`__mistrimulti_ranch_do_pick`):

1. refuses if building is host-only (`host_only`), the requester is not in that room (`not_here`), or the fields are not whole
   numbers in range (`bad_request`);
2. finds what `pick_node` would hit at `x, y` on its own grid; if that is not the guest's piece (already taken, replaced, moved)
   the answer is `gone`: **the first request wins**, a second one gets nothing;
3. takes the same layer as `pick_node` (the highest layer of what stands on a table, else the piece; a rug alone), refuses what
   the game would refuse (not destructable with nothing destructable on it, not placeable in this room, an animal using the
   toy) and what it cannot hand over faithfully (a chest or machine with something inside: `not_empty` "Empty it first."; the
   Tesserae tree, the cradle: `refused`); a date photo must be the one the guest saw (`dk`, below), else `gone`. At most 32
   pieces a swing (`MISTRIMULTI_RANCH_PICK_MAX`), the same number every guest removes and the requester is given: the game's
   biggest tables have 16 child cells (`furniture.toml`), so in practice the whole layer, as in the game; a larger layer goes
   with the next swing. Before this the host erased the whole layer while guests removed only 8 pieces (the rest stayed on
   their tables, gone on the host's) and the requester was given only 16 items;
4. erases it without the game's drop (nothing lands on the host's ground), forgets it in its ledger and pick watch, adds the
   removal to `rc.gone` (for joiners), and answers `{ ok, del: [removal records], gv: [{ i, inf }] }`.

`on_result` (every guest) applies the removals; `on_reply` (the requester, once per request id) gives the items with their
infusion. So the item reaches exactly one player exactly once. A refusal gives nothing and says why.

| Situation | Result |
| --- | --- |
| Two players (or the host's own pickaxe and a guest) pick the same piece | the first to reach the host takes it; the other gets "That is not there any more." and nothing |
| Request or answer lost / duplicated | the event layer applies the request once and repeats the cached answer; the item is given once |
| Host restarted before answering (`lost`) | nothing given; the piece is still on the new host (its save) and was never removed on the guest; "The host did not confirm that." |
| Answer expired (`expired`, the cache forgot it after a long outage) | the host did take it but the details are gone: **the item is lost** (never duplicated). Rare: the cache holds the last 64 answers |
| Host restarted after answering | the guest keeps the item and the restarted host (from its save) has the piece again, as for every other change of a lost host session |

A placement taken back (`nb: 1`: the guest's item left its bag before the host's yes, docs/SYNC-RANCH.md) is not aimed like a
swing: it names the piece by its top-left in its own grid (`tx, ty`, and `p` for the tables it stands on, from the host's
yes: `at`), and the host removes exactly that piece, or nothing if something was put on it meanwhile (`not_empty`; nothing is
given for a take-back, so someone else's piece must not go with it) or the game would not let it go (`refused`, as a forged
take-back at a fixed piece is: `test_refusals_and_hostile_requests`). Before this the take-back named the placement cell, which
for a piece on a table is the table's and for a rug can be an object standing on its corner: refused as gone, the piece stayed
for everyone, unpaid (`test_item_gone_before_a_placement_on_a_table_or_rug`).

### Removal records

`ranch_struct { del: [...] }`, `rc.gone` and the pick answer use one record:
`{ k: "f", l, x, y, o, bp: -1, tx, ty, p?, rg? }` - `tx, ty` the piece's top-left in its own grid, `p` the top-left cells of the
tables it stands on, from the room down (`[[12, 12]]`: on the table whose corner is 12,12), `rg: 1` for a rug. Guests follow `p`
only through tables that are really there with those corners (at most 4 levels), and remove only the object (or rug) with that
id at that corner. Older records without `p`/`rg` mean what they meant before.

### The host's own pickaxe

The host's `tool.targets` notes everything the swing may take: for each target cell the 2x2 block, the rug, the piece and
everything standing anywhere on it. What disappears within a second is announced and kept for joiners, as before.

## Placing and moving

Unchanged protocol (`docs/SYNC-RANCH.md`, "Placements"); fixed around it:

* the ledger keeps each piece with the grid it really lives in (a table's child grid) and knows rugs, so rugs and pieces on
  tables are no longer dropped after 2 s and reach late joiners; ledger removals name them with `p`/`rg`;
* the host's own placements are matched to the nearest new piece (rings of growing distance) and announced oldest first, so a
  vase put on a table just placed arrives after the table;
* "already there" on a guest also recognises a rug or a piece on a table.

Moving a piece is picking it up and placing it again: two requests, each applied once.

## What a guest pays, and what is in a chest

* A guest's paid placement takes the very item used out of the bag (same infusion), not the first of its kind.
* While a paid request is unanswered no second one is made, however slow the connection is.
* A guest's date photo stays in the bag until the host says it hangs. If that very photo has left the bag by then, no other photo is
  taken instead of it.
* When the host picks a chest up, each guest's copy is emptied before it is removed, so the contents are thrown out once, by
  the host's game, and not again in every guest's.

## Date photos

A photo item and a hung frame only hold an index into `DATE_PHOTOS`, a list each game has its own copy of. An index is never sent:
it means another picture, or none, in another game. The picture itself is.

* **On the wire** a picture is `{ n: npc, d: date, ts: timestamp, ph: the game's compressed picture }`, always a `ranch_photo`
  **blob**: it is larger than an event may be (8 KB). At most 200,000 bytes, so that with its JSON it stays below the 256 KB of a
  blob. Everything else names it by its **key**, `n.d.ts.length.hash` (FNV-1a over `ph`), computed by each side from the content.
* **A guest hangs one.** The guest sends the blob, waits until all of it is queued (a small event may overtake a blob) and that the
  photo is still in the bag, then makes the usual paid `place` request with `pk`: the key. The host keeps the last picture of each
  guest, uses it for one request and refuses (`photo`, the photo stays in the bag) unless: the picture is well formed, its npc can
  be dated, that date gives this photo item, the object is a photo frame, the key fits, and the game can open the picture
  (`animation_decompress`, freed again). Only when the frame stands does the picture join the host's `DATE_PHOTOS` (once per
  picture; at most 16 MB from guests per session), which the game saves together with the frame.
* **Everyone sees it.** Placement records (`ranch_struct` `add`, the `place` result, the snapshot for joiners) carry `dk`: the key. A
  game that has the picture shows it at once. Otherwise the frame is empty until the picture comes: the guest asks the host
  (`ranch_photo { a: "want", key }`, again every 10 s) and gets the blob. The host sends one picture at a time, and only when no
  other blob is waiting. Guests take pictures from the host only, and only those they asked for. The host's own photos travel the
  same way.
* **Picking one up.** The request names the picture the guest sees (`dk`, `""` for an empty frame). The answer's `gv` entry has the
  key (`dk`) and a number (`j`); the guest gives itself the item with its own index of that picture and tells the host
  `{ a: "got", r: request id, j }`. Until then the host keeps the hand-over open (`rc.handed`).

| Situation | Result |
| --- | --- |
| Placement refused (something in the way, host only, another room, bad picture) | the photo never left the bag |
| Answer to a placement lost, connection back | the event layer repeats the answer: hung once, paid once |
| Host restarted before answering | nothing paid; the photo is in the bag |
| Guest silent for 10 s, or back as a new session, before it confirmed a pick-up | the host **hangs the photo up again** where it was, for everyone, and strikes it out of the remembered answer, so a late repeat gives nothing and removes nothing. Something stands there by now: the host's player gets the photo |
| Only the confirmation was held up | the photo hangs again for a while and is taken down when the confirmation arrives |
| Host saves while a pick-up is unconfirmed | hung up again before the save, as above: the save never lacks the photo |
| Answer forgotten (`expired`), or the picture does not arrive within 60 s | the guest says `lost`; the host hangs the photo up again |
| Host restarts from its save | picture and frame are both in the save; joiners load the same save |

**Not covered:**

* **A photo in a guest's bag across sessions.** The guest's record on the host stores the item with its bare index, and a guest that
  joins again has the host's `DATE_PHOTOS`: the item then shows another picture or none (`docs/SYNC-PROGRESS.md`: date photos are not
  carried). Hung photos are safe. Until this is solved a guest should hang its photos before it leaves. A photo without a picture is
  refused with a notice; one whose index now means another picture cannot be told apart.
* **Photos in chests and on the ground** still travel as a bare index (`docs/SYNC-CONTAINERS.md`), with the same effect.
* A guest that **places** a photo and leaves for good before it hears the answer keeps the item in its record while the photo hangs, as
  with any other piece of furniture.

## Who may build (world option)

`build` in `worlds/<world>/options.json`: `"all"` (default; also for worlds made before the option) or `"host"`. It covers placing,
moving and picking up furniture and rugs, floors and wallpapers, and placing blueprints. It does not cover the carpenter's house
upgrades and farm expansion, animals, crops or chests.

* **Chosen** when the host makes a new multiplayer world: after "Hearts with villagers" a second question "Furniture and
  buildings": Everyone / Host only.
* **Changed** by the host at any time with **Shift+F6** (stored at once; guests see it in the host's next frame and get a
  notice). F8 shows "Building: everyone" or "Building: host only". A guest pressing Shift+F6 is told only the host can.
* **Enforced on the host**: a guest's `place` (any kind) or `pick` request is answered `host_only`; nothing changes and nothing
  is charged or given. The host itself is never refused.
* **Blocked early on the guest**: the placement, the blueprint, the floor or wallpaper and the pickaxe swing are stopped before
  anything is asked or used, with "In this world only the host may place, move and pick up furniture and buildings." The
  item stays in the bag.

## Assumptions only the real game can confirm

1. A guest's pickaxe at furniture passes through `tool.targets` (`AriFsm.gml:3406`) before `pick_node` runs (`AriFsm.gml:2856`),
   and a cell taken out of the list is not picked (the farm and mines sync rely on the same).
2. `can_pick_node(GRID, ni, quality)` is callable from a mod with the cell of the 2x2 hit, and `node.prototype.rug`,
   `node.child_grid`, `child_grid.parent_node`, `node.parent_grid`, `node.destructable` are as `Furniture.gml` writes them, also
   for pieces loaded from a save.
3. `erase_object_node` / `erase_rug_node` on the host remove the piece cleanly, also when the host is in another room (no
   renderer), and on a guest in the same room the piece disappears at once.
4. `find_item_prototype` returns the piece's item (stairs: the paired object's), and `ARI.give_item(LiveItem, 1)` with
   `infusion` set from `try_string_to_infusion` gives the infused item.
5. Chest and machine inventories answer `total_items()`.
6. `mmapi_hotkey_binding_from_name("SHIFT+F6")` exists like `CONTROL+F6`.
7. The second New world popup opens after the first has closed (`mistrimulti_savespace_later`, as for Continue/New world).

8. `DATE_PHOTOS`, `DATES` and `NPC_PROTOTYPES` are arrays a mod can read and `array_push` to; an entry needs only `photo`,
   `photo_decompressed` (undefined), `npc`, `timestamp`, `date`.
9. A frame draws from `node.date_photo` each time, so setting it after `write_node` (as `use_item.gml:122` does), and seconds later
   when a picture arrives, shows the picture without leaving the room.
10. `animation_decompress(text, 226, 166)` throws (and does not crash the game) for text that is not a picture, and real pictures stay
    below 200,000 bytes.

## In-game checklist (host and one guest, in the farmhouse, then on the farm and in a barn)

1. Guest places a chair: it appears for both, the item is gone once. Guest picks it up: it vanishes for both, the guest gets one
   chair, the host none. Place it elsewhere (move): both see it there.
2. Both stand at one chair and swing at the same moment: one chair in total ends up in a bag; the other player sees "That is
   not there any more."
3. Guest lays a rug, a chair on the rug, a table and two things on the table. Wait 5 s, then a third game joins: it sees all
   of it. Guest swings at the table: the two things come off first, then the table; at the chair on the rug: chair first,
   then the rug.
4. Host does the same by hand: the guest sees every step.
5. A chest with items: the guest's pickaxe is refused ("Empty it first."); empty it, then it comes up.
6. Host presses Shift+F6: the guest is told; F8 on both shows "Building: host only". The guest tries a chair, a floor, a
   blueprint and the pickaxe on furniture: refused with a notice, nothing used. The host can still do all of it. Shift+F6
   again: the guest can build again. Quit and reload the host: the choice is kept.
7. New world: the second question appears after the hearts question, and the choice is in `options.json`.
8. The guest hangs a photo of its own date: after a second or two both see the picture, and the item is gone from the bag once. The
   host hangs one of its own: the guest sees it. The host sleeps (saves) and restarts, the guest joins again: both pictures are there.
   The guest takes its photo down and hangs it elsewhere: the same picture.
9. Pull the guest's network cable, swing at a photo, wait 15 s, plug it in: there is one photo, on the wall or in the bag.

## Tests

```sh
python3 tests/test_furniture.py           # about 2 minutes
python3 tests/mutate_furniture.py         # 57 rules broken in turn; each must make a test fail
```

| Test | What it checks |
| --- | --- |
| `test_place_move_pick_up` | guest place (vetoed, host applies, paid once), pick up (swing taken over, item once, removed everywhere), move, the host's own pick-up, infusion kept |
| `test_two_players_pick_the_same_piece` | 8 seeds at 20 % loss and duplication, two guests (and on even seeds the host) at one chair: exactly one chair in the world |
| `test_rugs_and_pieces_on_tables` | rugs and stacked pieces placed by a guest and by the host, kept by the ledger, late joiners, picking layer by layer and the rug last, the host's pickaxe at a table from the save |
| `test_item_gone_before_the_placement_answer`, `test_item_gone_before_a_placement_on_a_table_or_rug` | an item that left the bag before the host's yes: the chair, a vase on a table and a rug under a chair are taken back, nothing given; never what was put on the piece meanwhile |
| `test_many_pieces_on_one_table` | a table with 16 pieces (the game's biggest) emptied in one swing in every game, all 16 given; 36 pieces: as many as every guest applies per swing, nothing lost |
| `test_lossy_network_no_duplicates` | two guests sweeping a row of lamps three times at 25 % loss and duplication; the host's six lamps placed in one go each announced in their own place |
| `test_host_restart` | an unanswered pick-up across a host restart gives nothing, the piece stays everywhere; the new session works |
| `test_late_joiner` | pick-ups (also of save pieces) and a move during the session reach a game that joins later |
| `test_permission_host_only` | Shift+F6 on host and guest, the stored option, the guest's notice, early refusals with nothing asked or used, the host's refusal of forged requests, the host still builds, back to everyone |
| `test_option_storage` | missing and bad values mean everyone, a new world stores the popup's choice, a guest cannot set it |
| `test_refusals_and_hostile_requests` | a fixed piece is left to the game, a full chest refused, an empty one taken, another room refused, rubbish requests and forged removal records change nothing |
| `test_date_photo_placed_by_a_guest_keeps_its_picture` | at 10 % loss and duplication: a guest's photo hangs with its picture for all and a late joiner, the right photo is paid, another guest picks it up and hangs it elsewhere, the host's own photo, an empty frame |
| `test_date_photo_refused_placement_keeps_it` | refused: stays in the bag, hangs elsewhere at once; int64 index, npc and time; a photo without a picture |
| `test_date_photo_placement_answer_lost`, `test_date_photo_charge_takes_no_other_photo` | paid once after a 15 s cut; another photo is never taken instead |
| `test_date_photo_picker_vanishes` | the four ways a pick-up can be cut (new session, same session, only the confirmation, place taken): one photo each time |
| `test_date_photo_picked_up_before_its_picture_arrives` | the item waits for its picture; if that never comes the photo hangs again |
| `test_date_photo_host_saves_during_a_pick_up` | the photo is on the wall at the moment of the save, and there is one afterwards |
| `test_date_photo_survives_a_host_restart` | picture and frame from the save; a guest picks it up |
| `test_date_photo_hostile_data_refused` | missing, malformed, oversized, mismatched and unopenable pictures, wrong frames and dates, forged records and pick-ups |
| `test_single_player_untouched` | the hook does nothing with multiplayer off |

`tests/ranch_fake.py` gained rugs (`node_rug_id`/`node_rug_parent`), tables with child grids, stacking up to three high, pieces
of other sizes, chests, a fixed piece, `can_pick_node`, `find_item_prototype` and `erase_rug_node`. The tests also run
`test_ranch.py`, `test_buildings.py`, `test_midday_join.py`, `test_guest_guards.py` and `test_daycare.py` unchanged in what they
check.
