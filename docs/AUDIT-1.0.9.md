# Game 1.0.9 against MistriaMulti

Status: **audited and running, 2026-12-21.** The 1.0.9 scripts were dumped with MOMI 0.19.0 installed, the audit below was
run, the mod was fixed (0.4.9) and played on 1.0.9 on two Windows PCs. The plan this page started as is kept below the results.

## Results

| Check | Result |
|---|---|
| MOMI | 0.19.0 installs MistriaMulti 0.4.9 on 1.0.9 (0.18 cannot). `minInstallerVersion` stays 0.16.5 so players still on 1.0.8 with an older MOMI are not blocked; the README says 1.0.9 needs MOMI 0.19. |
| Hook sites | All 191 seam and engine-fix anchors the mod uses match the same way on 1.0.8 and 1.0.9. |
| Identifiers | `scripts/audit-gml-ids.py --game <1.0.8> --game <1.0.9>`: one finding, `PLAYER_ANIMATION_DATABASE.player_attachments` (removed in 1.0.9). 38 definitions changed (FPS, `SHADOW_DICTIONARY` became `shadow_get`, the new saved `TALLIES`, `record_income`, ...); none other is used by the mod. 95 script files differ, among them `Animal`, `Stable`, `SellAnimalsMenu`, `AdoptionMenu`, `par_manger`, `SaveGame`, `LoadGame`, `drop_item` and `obj_item`. |
| Held tool | `par.attachment` is now the tool name (it was `{name, sprites}`), so the old `.name` read threw every frame a tool was held. Fixed: `mistrimulti_attachment_name` / `mistrimulti_attachment_known` read both shapes (`tests/test_compat109.py`). |
| Item pickup (row 4) | `obj_item.setup` now asserts `count <= max_stack` and the game splits drops with `split_item_stacks`. A shared drop of more than one stack is no longer spawned as one item (`MistriMultiDrops.gml`, tested). The fields the mod uses to cancel a pickup are unchanged. |
| Version gate | 1.0.9 added to `mistrimulti_supported_versions()`; 1.0.6 and 1.0.8 kept. |
| Real game | Title, version text, badge, Host (LAN addresses), Join (LAN discovery found the host), new multiplayer world, early save, sleep and save, guest character creation: all work on 1.0.9. Found and fixed on the way: the title badge said "helper stopped" while hosting, the hosting pop-up buttons overlapped, the badge covered the game's bottom-right buttons. |
| Still to play | Language switch (row 5), CJK title text (row 7), loading a 1.0.8 multiplayer save on 1.0.9, the ranch and building checklists with two players. |

## What shipped since 1.0.8

| Version | Date | What changed (public notes) |
|---|---|---|
| 1.0.9 | 15 Dec 2026 | Mac support; lower memory use; localisation updates (7 languages); the language can now be changed in-game; tutorial cards localised; fix: a stack bigger than the free inventory space could not be picked up; AMD transparency fix; Mystery Seed Bag icon fix |
| 1.0.9 hotfix | 15 Dec 2026 | "Fixed a bug that broke user mods"; 0-byte download on macOS; Japanese pop-up size; crash on minimise / unplugging a monitor; crash holding a pet in a rainstorm; more memory fixes |

Nothing newer than the 1.0.9 hotfix was found (no 1.0.10). No change to save files, multiplayer or game data tables is
mentioned. Sources: [official notes](https://www.fieldsofmistria.com/post/patch-notes-v1-0-9-mac-support),
[Steam news](https://store.steampowered.com/news/app/2142790/view/669510373894785112),
[wiki version history](https://fieldsofmistria.wiki.gg/wiki/Version_History).

## The blocker: MOMI

1.0.9 changed the layout of the game's `assets.zip`. **MOMI 0.18.0 cannot install any mod on 1.0.9** (fatal error on
`assets/fiddle/locations.toml`, "seam staging failed, 213 problem(s)",
[MOMI issue #250](https://github.com/Garethp/Mods-of-Mistria-Installer/issues/250)). A MOMI **0.19.0 beta** was posted on
Nexus on 15 Dec for 1.0.9; its maintainer says sprite-replacement and macOS fixes are still to come
([Nexus MOMI posts](https://www.nexusmods.com/fieldsofmistria/mods/78?tab=posts)). MOMI also ships MMAPI, which owns every hook
MistriaMulti registers, so the hooks the mod relies on are now coming from a new MOMI on a new game build.

What players on 1.0.9 see today: with an old MOMI, no mods load at all. If they do get the mod installed, the version gate in
`mistrimulti_supported_versions()` (`MistriMultiStatus.gml`) is doing its job: the badge says "Offline - game updated, mod needs an
update" and Host/Join shows the offline pop-up (`MistriMultiSaveSpace.gml`). Nothing breaks a world.

## What MistriaMulti would need to change

| # | Area | Change needed | Can be checked here? |
|---|---|---|---|
| 1 | MOMI / MMAPI | Test with MOMI 0.19.x (stable, once out). Raise `minInstallerVersion` in `manifest.toml` from 0.16.5 to the first MOMI that works on 1.0.9, and the "MOMI 0.16.5 or later" line in `docs/DEVELOPERS.md`. | Partly: compare the new `mmapi_hook_catalog.gml` with the 32 `requires_hooks` (same check as audit row 4) |
| 2 | Hook sites | Every MMAPI patch site the mod relies on must still exist with the same payload fields (audit rows 4 and 5). MOMI skips a GML mod whose seams do not match; run the CLI with `--fail-on-skip` / `--seam-check` so a skip is not silent. | Yes, from a 1.0.9 script dump |
| 3 | Game scripts | Re-run `scripts/audit-gml-ids.py --game <1.0.8 dump> --game <1.0.9 dump>` and `MISTRIA_GML=... tests/test_engine_audit.py`. Expect diffs this time: the in-game language switch and the inventory pickup fix are script changes. | Yes, needs the 1.0.9 dump from the test machine |
| 4 | Item pickup | 1.0.9 fixed picking up a stack larger than the free space. `MistriMultiDrops.gml` cancels the game's own pickup by setting `obj_item` fields (`kill_timer`, `kill_target`, `lerping_to_player`, `v`) "the way it refuses a full inventory". Read the new `obj_item` pickup code: if the fields or the full-inventory path changed, the cancel can fail and two players could both get an item. | Script read: yes. Behaviour: real game only |
| 5 | Language switch | The mod supplies its own text through the `local.missing` / `local.get` filters (Boot, Clock, GuestSave). Check that a language change mid-game does not drop or cache those strings, and that the mod's English text still shows in other languages. | Real game only |
| 6 | Version gate | After testing, add `"1.0.9"` to `mistrimulti_supported_versions()`. Decide whether to keep 1.0.6 and 1.0.8 (players who used the downpatch can stay on them only with the old MOMI). | Edit is trivial; the decision is yours |
| 7 | Title screen text | `MistriMultiUpdateUI.gml` places the mod version right of the game's "v1.0.8 (modified)" text. "v1.0.9 (modified)" is the same length; check the localised fonts in other languages, since 1.0.9 edited localised UI. | Real game only |
| 8 | Memory changes | The notes say memory use was cut twice. If that removed caching the mod reads (sprites, instance lists, `fiddle_get` results), it would show as errors in the mod log, not in the scripts. | Real game only |
| 9 | Mac | New platform. The mod's GML would run, but the launcher, helper and updater are Windows/Linux assembly, and MOMI's Mac build does not yet see the official Mac game. Supporting Mac is a port, not a version bump. | Out of scope for a version update |

Steam Deck / Linux players use Proton or the native build as before; the notes do not mention Linux, so `linux/` should need
nothing, but the 1.0.9 build should be tried on the Deck once (memory and window-minimise fixes touch the runner).

## Confirm only in the real game

- MOMI 0.19.x installs MistriaMulti on 1.0.9 without skips (read the MOMI log, not the exit code: see `docs/MOMI-NOTES.md`).
- The badge, Host and Join work with `1.0.9` added to the version list.
- Item pickup with a full and with a nearly full inventory, host and guest (row 4).
- Switching language in the options while hosting and while joined (row 5).
- Title-screen version text in English and one CJK language (row 7).
- One full session through the `docs/SYNC-*.md` checklists, at least clock/sleep, drops, chests, shipping bin and the mines,
  since those are the parts tested on 1.0.8.
- A 1.0.8 multiplayer save loads on 1.0.9 for both the host and a guest.

## Order of work

1. Wait for a stable MOMI 0.19.x (or test with the beta on a spare install).
2. Dump the 1.0.9 scripts on the test machine (with MOMI installed, as for 1.0.8) and run rows 1 to 3 here.
3. Fix whatever the script audit finds; read the `obj_item` pickup code for row 4.
4. Play-test the list above, then add 1.0.9 to the supported versions, bump the mod version and release.
