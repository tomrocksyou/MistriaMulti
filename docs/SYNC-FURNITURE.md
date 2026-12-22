# Furniture and decorations: placing, moving, picking up, and who may build

Furniture, rugs, things standing on tables, wall pieces, floors, wallpapers and blueprints are shared the Coral Island way: the
host's world is the one world, every change goes through the host exactly once, and the host decides who may change it. The
code is the "furniture" section of `mod/mistrimulti/gml/MistriMultiRanch.gml` (the placement part was already there,
`docs/SYNC-RANCH.md`), the world option lives in `MistriMultiHearts.gml` with the other world options. **It has never run in the
real game**; the logic is tested with the engine faked (`tests/test_furniture.py`). What only the game can confirm is listed below.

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
| Fences, sprinklers | furniture, but the farm sync owns them (`docs/SYNC-FARM.md`) | a guest's pick-up is a reported edit | **not changed**: two guests picking the same fence can both get it |
| Date photos | `use_item.gml:122` copies the photo into the node | placement records carry no photo | a guest cannot put one up (it would lose the picture); a guest's copy of the host's shows no photo; a guest's pick-up of one is refused |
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
   toy) and what it cannot hand over faithfully (a chest or machine with something inside: `not_empty` "Empty it first."; a
   date photo, the Tesserae tree, the cradle: `refused`);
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
* A guest cannot put up a date photo (the picture lives in its own save and the host could not keep it): it stays in the bag.
* When the host picks a chest up, each guest's copy is emptied before it is removed, so the contents are thrown out once, by
  the host's game, and not again in every guest's.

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

## Tests

```sh
python3 tests/test_furniture.py           # about 2 minutes
python3 tests/mutate_furniture.py         # 27 rules broken in turn; each must make a test fail
```

| Test | What it checks |
| --- | --- |
| `test_place_move_pick_up` | guest place (vetoed, host applies, paid once), pick up (swing taken over, item once, removed everywhere), move, the host's own pick-up, infusion kept |
| `test_two_players_pick_the_same_piece` | 8 seeds at 20 % loss and duplication, two guests (and on even seeds the host) at one chair: exactly one chair in the world |
| `test_rugs_and_pieces_on_tables` | rugs and stacked pieces placed by a guest and by the host, kept by the ledger, late joiners, picking layer by layer and the rug last, the host's pickaxe at a table from the save |
| `test_lossy_network_no_duplicates` | two guests sweeping a row of lamps three times at 25 % loss and duplication; the host's six lamps placed in one go each announced in their own place |
| `test_host_restart` | an unanswered pick-up across a host restart gives nothing, the piece stays everywhere; the new session works |
| `test_late_joiner` | pick-ups (also of save pieces) and a move during the session reach a game that joins later |
| `test_permission_host_only` | Shift+F6 on host and guest, the stored option, the guest's notice, early refusals with nothing asked or used, the host's refusal of forged requests, the host still builds, back to everyone |
| `test_option_storage` | missing and bad values mean everyone, a new world stores the popup's choice, a guest cannot set it |
| `test_refusals_and_hostile_requests` | a fixed piece is left to the game, a full chest refused, an empty one taken, another room refused, rubbish requests and forged removal records change nothing |
| `test_single_player_untouched` | the hook does nothing with multiplayer off |

`tests/ranch_fake.py` gained rugs (`node_rug_id`/`node_rug_parent`), tables with child grids, stacking up to three high, pieces
of other sizes, chests, a fixed piece, `can_pick_node`, `find_item_prototype` and `erase_rug_node`. The tests also run
`test_ranch.py`, `test_buildings.py`, `test_midday_join.py`, `test_guest_guards.py` and `test_daycare.py` unchanged in what they
check.
