# Other players' characters

Status: written against the game's scripts and tested against stand-ins (`tests/test_peer_ghost.py`). Movement, outfits and
tool attachments were seen in the real game (December 2026 pass); the pose fields below (`fz`, `bh`, `hs`, `mt`, `al`) are
**not yet run in the real game**.

Code: the sending side is `mistrimulti_tick` and `mistrimulti_local_pose` in `MistriMultiBoot.gml`; the drawing side is the
`obj_mistrimulti_peer` object and `mistrimulti_update_peer` in `MistriMultiPeers.gml`. The appearance (outfit, skin, eyes) is
the `look` event; everything else travels in the 20 Hz snapshot.

Rule: another player looks the way its own game draws it. A ghost exists only while both games are active (room settled, the
character made) and in the same room key (`mistrimulti_room_key`: location, building interior by its place on the farm, mines
run and floor).

## What a snapshot says about the character

| Field | Meaning | Game fact |
| --- | --- | --- |
| `x`, `y`, `z`, `c` | position, height of a jump, facing | `obj_ari` |
| `ba` | base animation (walk, run, the tool swings Axe/Till/Water/Shovel, fishing, riding) | `par.base_animation()` |
| `ma`, `mn` | a modifier animation (Pickup, Blink) and a count of their starts | `par.slots[].modifier` |
| `att` | the tool in hand | `par.attachment` |
| `fz` | 1: the game stopped the animation where it is | `obj_ari.step_begin`: `par_anim_spd * (!non_cutscene_pause() \|\| textbox)`; the step returns before the state machine, so a pausing menu or a window without focus leaves a walk on one frame. `par_anim_spd` is 0 during a tool charge and the fishing windup (`AriFsm.gml`) |
| `bh` | 1: the base animation stays on its last frame | `set_base_hold_on_last_frame`: the cast rod while waiting for a bite (`FishingState.Cast`), fainting (`AnimateAndThen` with `hold_animation_forever`), the charged hoe, the celebration before a teleport |
| `hs` | what it holds: `[sprite name, image, x, y, flipped x, flips]` | `par.held_sprite`: an item with `hold_over_head` (`Ari.check_for_held_items`), the seed bag while sowing, bait, an item a cutscene hands over (`ari_hold_item`) |
| `mt` | the mount: `[base, base cosmetic, top, top cosmetic, LUT, LUT column, frame, shadow, rider x, rider y]` | `obj_ari.mount_per_frame` and `ARI.mount.active_sprites()` |
| `al` | how visible it is, only when not fully | `par.alpha` (blinking after a hit, `ari_teleport_to_room`); 0 while `ARI.end_of_day_sequence` (`obj_ari.draw` draws nothing) |

Sprites travel by name and are looked up with `try_string_to_asset`; only names that start with `spr_` (at most 64 characters)
are sent or accepted, and every number is bounded. A frame that breaks a rule shows nothing for that field (no held item, no
mount, fully visible).

## How the ghost draws it

- `fz`: the ghost's step animates at speed 0, so a player in the inventory, the map or an unfocused window stands on one frame
  instead of walking on the spot.
- `bh`: `set_base_hold_on_last_frame` / `set_base_loop` on the ghost, so the rod stays cast and a fainted player stays down.
- `hs`: `par.set_held_sprite` with the sender's offsets; removed when the field is gone.
- `mt`: four renderables made like `obj_ari`'s (`mount_main` and `mount_cosmetics` behind the rider at depth sub offsets 65 and
  64, `mount_top` and `mount_top_cosmetics` in front at -64 and -65); the main and top layers get the LUT and `DrawKind.Animal`
  with the LUT column, as the game sets them. Their `speed` is 0: the frame is the rider's game's. They follow the ghost every
  step and are teleported when the mount appears. The rider is raised by the sender's `par_offset` difference and the shadow is
  the mount's.
- `al`: `par.alpha` and the shadow's alpha.

## Unverified assumptions (cannot be run here)

- The renderable fields and methods used for the mount (`animation`, `animation_frame`, `speed`, `x_scale`, `depth_sub_offset`,
  `set_lut`, `set_draw_kind`, `alpha`, `teleport`) behave on a mod object as on `obj_ari`. The ghost's shadow is a renderable
  made with `spr_npc_shadow`; setting its `animation` is assumed to change its sprite.
- `asset_to_string` gives the `spr_` name of item icons, seed bags, bait and mount sprites. An icon that is not a named sprite is
  not sent (that player then holds nothing on the others' screens).
- The mount's frame is sampled at 20 Hz; a mount frame shorter than that may be skipped. The rider's own riding animation runs
  on the ghost's clock.

## Known gaps

- Only one modifier is sent (`mistrimulti_local_modifier` returns the first slot that has one). While a player holds an item
  over its head (Pickup) and blinks (Blink), which of the two the others see depends on the order of `AnimationSlot`, which the
  dumped scripts do not show.
- Not shown: a child carried on the back (`handle_child_on_par` adds it outside the outfit), an animal or pet held in the arms
  (its position is per game, see `docs/SYNC-RANCH.md`), the fishing line and bobber, tool effects (`par.tool_effect`: ice, fire,
  venom, critical) and colour flashes (`par.blend`: hurt, fire breath, the teleport's white).
- A player in a personal cutscene is seen acting it out where its game put it.
