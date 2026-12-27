# Coverage: every game system and what the mod does with it

This is a first draft. It is built from the design docs (`docs/SYNC-*.md`, `docs/EVENT-LAYER.md`, `docs/TESTING.md`) and the file
lists of `mod/mistrimulti/gml` and `tests/`. Check a row against its SYNC page before relying on it.

How to read the table:

* **Shared by the mod?** Yes means the mod keeps the system the same for all players. Partly means some of it is shared and the
  rest is per player or per game. No means each game does its own thing, or the mod ignores it.
* **Automated tests** are the files in `tests/` that exercise the real GML against a stand-in game, or the helper and tools.
  They show the logic works. They do not show that the real game behaves as the stand-in assumes.
* **Real game verified** is "pending" unless a doc says it was checked in the real game. The only verified items so far are in
  [Real-game results](#real-game-results-december-2026-test-pass). Most SYNC pages say plainly that their feature has not run in
  the real game yet.
* **Known gaps** are copied from each page's assumptions and limitations sections.

The host owns the world. Each player owns their character (inventory, skills, recipes, mail, personal quests). Gold and town
rank are one shared pool.

| System | Shared by the mod? | Automated tests | Real game verified | Known gaps / notes |
| --- | --- | --- | --- | --- |
| Player movement and ghosts | Yes: one snapshot per player through the helper; remote characters are drawn and interpolated, and only shown in the same room | `test_transport.py`, `test_packet_faults.py`, `test_event_bridge.py`, `test_live_game.py` (opt-in) | pending (ghost in a barn and in the mines: see December results for the mines) | Ghosts of players in another room are not drawn. A host that is gone leaves a frozen ghost until the 10 s expiry. |
| Farm tiles: soil, watering | Yes: host owns the soil and water; guests ask, the host validates; a rain spell and a guest's own new day end with the host's soil | `test_farm_sync.py`, `test_buildings.py`, `test_terrain.py` | pending | Shoveling grass or dirt (terrain) is not synced. `NpcFarm` tiles and the greenhouse's saved watered positions are not special-cased. |
| Crops | Yes: plant, harvest and edits are requests; a harvest pays exactly once | `test_farm_sync.py`, `test_buildings.py` | pending | A guest's harvest takes one round trip (0.1 to 0.4 s). Tool and seed ownership are not checked by the host. The host's perks decide growth for everyone. |
| Trees, rocks, forage, weeds, fences, sprinklers (farm, interiors) | Yes: chop, pick, dig and shake are asked of the host | `test_farm_sync.py`, `test_buildings.py` | pending | Two players cutting the same weed or fence both get the item. Bombs, fire, monsters and animals change a game's grid and are only reverted by the next digest. The tree shake's bug and shake item are per game. A sprinkler's essence stone is not drawn on guests. |
| Town (outside the farm): trees, rocks, forage | Partly: only the farm and building interiors are scanned. Other rooms are not synced | none specific | pending | Not stated in the docs; confirm what the farm package covers outside the farm. Story-scene edits to other rooms are only replayed for a few object removals. |
| Chests and containers | Yes: host-owned, guests hold replicas; takes and puts are requests applied once; the bees and bugs in apiaries and terrariums too; the Lost and Found box is synced like a chest | `test_containers.py` | pending | Auto feeders and the bed and closet menus are not covered. Rare duplicated stack after a refused request with lag (about one in fifty heavy random runs). Crafting from storage on a guest cannot be undone if refused (only when another player took the same items at the same instant). |
| Items on the ground | Yes: host table of drops with ids, published 2 s after they appear; gifts between players (F9) | `test_containers.py` | One story-scene drop confirmed single (see December results) | Not shared: drops in the mines. Tree chops and other drops are not seeded. |
| Shipping bin and gold (shared wallet) | Yes: one gold pool; bins are host-owned and sold once by the host at its end of day; every player's shipping count (crown requests, recipe letters) holds that sale | `test_wallet.py`, `mutate_wallet.py`, `test_containers.py` | Wallet verified (see December results); bin sale pending: an item is in the bin, the host has not ended its day yet | Overdraw becomes a debt. A guest's end-of-day summary differs from what the host paid. Nothing is sold if the host never ends the day. A guest can claim income (no plausibility check). |
| Shops, buying and selling | Partly: stock and prices are per player; gold is the shared pool | `test_wallet.py` | Buying verified (see December results) | Shop stock is not synced by design (it is seeded the same everywhere). Purchases go through the wallet. |
| Renown / town rank | Yes: shared pool, requests answered by the host | `test_renown.py`, `mutate_renown.py` | pending | Guest popups and rewards come at its own end of day. Rank rewards are per player, so a late joiner misses earlier levels' items. Host alone uses the game's own renown. |
| Clock, day, weather | Yes: host sets the world time, date and the season's weather forecast | `test_event_features.py` | 2 am wrap and the 0.4.14 fix verified (see December results) | Each game still runs its own `new_day()`; other world state that differs is not reconciled. Players must run the same mod version. |
| Sleep vote and 2 am pass-out | Yes: all-player sleep vote; pass-outs at 2 am count; 60 s timeout | `test_event_features.py` (`test_clock_sync`, `test_sleep_vote`, `test_host_in_menu_until_2am`) | Bug found and fixed in 0.4.14 and verified both ways; join at the 2 am screen verified (see December results) | Festivals and long cutscenes that jump time are personal; the clock waits. A host left in a menu holds the day until its menu closes, except at 2 am (0.4.14). |
| Story, quests and cutscenes | Partly: story quests, map-changing scenes and gate facts are world state (host merges with max); personal quests and rewards are per player; cutscenes never pause others | `test_story.py`, `mutate_story.py`, `mutate_story_views.py`, `test_starterkit.py`, `mutate_starterkit.py`, `test_progress.py` | In part: three scenes played on the guest with no error and no double drop (see December results) | Edits made by a scene's own script stay local to the viewer's room. Scenes started by a dialogue or object are applied silently to the others. No notice when the story moved because of someone else. Starter kit scene list is a guess. |
| Heart-gated world content | Yes: what one player's heart events or hearts unlock in the shared world (Celine's pot, Ryis's tree, Eiland's armor stand, the Dragonsworn Glade, Balor's room, the wildberry pie, a Dragonsworn Tablet step) is unlocked for every player; hearts, history and romance stay personal | `test_heart_unlocks.py`, `mutate_heart_unlocks.py` | pending | Pot, tree and room changes show on the next room entry. Heart quests, their letters and the 2-heart request-board entries stay personal. Celine's last pot stage follows each player's own romance. See `docs/SYNC-STORY.md`, "Heart-gated world content". |
| Festivals | Partly: a festival is a function of the shared date, so all games agree | `test_story.py` | pending | Festival cutscenes are personal. No shared start. |
| Villagers: schedules, hearts, gifts | Partly: the host picks each villager's daily plan; hearts, gifts and talk flags are per player by default, or shared (new-world option) | `test_story.py`, `test_event_features.py` (hearts), `test_progress.py` | pending | Positions agree only at room and activity level. A guest's conversation cannot change the world's villagers. Dialogue and date counters are copied from the host's save. |
| Dating and marriage | Partly: romance is per player, and several players may date and marry the same villager (each game treats them as its own player's spouse); the spouse of any player lives at the farm in every game; a new character does not inherit the host's romance scenes | `test_romance.py`, `test_story.py`, `test_progress.py` | pending | With one bed another player's spouse starts on their feet. Wedding, children and spouse gifts stay with that player. A hostile record can marry one villager per player. A character made before this change keeps the host's romance scenes. |
| Mines: run, floors, layout | Yes: one run seed and one floor record per floor; floors are kept apart per player | `test_dungeon.py`, `mutate_dungeon.py` | Verified in part: same run and floor 0 layout, floor 1 record founded by the guest (see December results) | Side rooms, seal, priestess and Seridia floors are per player. Fish and bugs in the mines are per player. A window before "live" on each floor where the game plays its own rules. |
| Mines: rocks, chests, dig sites | Yes: host-owned; one game gets the yield | `test_dungeon.py` | Rock break verified (see December results) | Pots and bombs can be taken by two games in the same instant. Nothing in the mines is gated by perks of another player. |
| Mines: monsters | Yes: pooled health, one killer and one drop set; the authority's game moves them; every game's monster projectiles are drawn (harmless) by the others; the sap's children are added to the floor record and spawned everywhere | `test_dungeon.py`, `mutate_dungeon.py` | pending | Monsters chase the authority's player only. Last hit takes the credit. The lethal blow lands one round trip late. Damage taken is local (a ghost projectile never hurts). Knockback and flinch from another player's hit, ground patches and the mimic's bite are not shown elsewhere. |
| Mines: ladder and elevator | Ladder: Yes, one ladder tile. Elevator: No, per player (depth record in each player's record) | `test_dungeon.py` | Ladder verified (see December results) | The mine entry door still looked blocked in one test (uninvestigated; see dev-tool caveat). |
| Animals, ranch, barns | Yes (except positions): host owns state; feeding, adopting and buying are paid requests; products are pooled | `test_ranch.py`, `mutate_ranch.py` | pending (the ranch "has never run in the real game") | Animal positions and walking are not shared. Babies are named by the host's name. |
| Buildings and construction | Yes: the host finishes buildings and announces them; interiors (greenhouse, barn, coop, mini museum) share crops, soil, water, furniture and chests; a site's turn-in box is thrown out once, in the host's game; a site the host removes at its crafting table, also one from the save, leaves every game | `test_buildings.py`, `test_ranch.py`, `mutate_buildings.py` | pending | A guest cannot finish, rename or remove a building. A building the host removes leaves a guest's game once that player is outside it. Building finished while a guest is inside is not handled. Different farm saves give different interior names and nothing is exchanged. |
| Museum | Yes: one collection owned by the host; a guest's donation is a host request, the item leaves the guest only when the host takes it; a set's reward goes once per world to the player whose donation completed it; the mini museum building interior is shared | `test_museum.py`, `mutate_museum.py`, `test_buildings.py` (interior only) | pending (not yet run in the game, `docs/SYNC-MUSEUM.md`) | Displays refresh when the room is entered again. A guest checkpoint racing the host's answer can bring a donated item back after a guest crash (as for chests). Seal tablets are the same: Guests are refused (0.4.15) until a host request exists (offering is refused; inspecting is not). `test_guest_guards.py` |
| Seal tablets | Yes: the offerings are the host's; a guest's Offer is a host request (taken once per offer key, paid on the host's answer); the host's tablets are shown in every game; a full tablet is finished by one player, the quest step then shared by the story package | `test_seals.py`, `mutate_seals.py` | pending (never run in the game) | See `docs/SYNC-SEALS.md`. The ending runs in the offering player's game a moment after Offer. Items thrown away before the answer cannot be taken. |
| Request board | Yes: one world board owned by the host; accepting is a host request: the first player takes it, it leaves every board, it is that player's quest and pays them once; requests any player holds never come back ([SYNC-REQUESTS.md](SYNC-REQUESTS.md)) | `test_request_board.py`, `mutate_request_board.py` | pending | A refused claim does not remove a turn-in box the quest placed, nor restore the crown cooldown. A board menu open on a guest shows the old list until reopened. A guest who drops keeps the request (it does not return to the board). |
| Mail | No (per player): each player has a mailbox in their record | `test_progress.py` | pending | Letters read, items taken and first letters are saved per player. |
| Fishing | Partly: the fish trap | `test_fishtrap.py`, `mutate_fishtrap.py` | pending | Fishing itself and the fish caught logs are personal and not carried. The fish trap is host-owned (`docs/SYNC-FISHTRAP.md`): a guest's bait and open are host requests; the bait is paid on the host's yes, the host rolls the yield once and it goes to the player who opened the trap; every game shows the host's trap. |
| Bug catching | No (the bugs are each player's); the terrarium and apiary they go into are shared like chests | `test_containers.py` (`test_machine_contents_are_shared`, `test_terrarium_contents_are_shared`) | pending | Bugs caught logs are personal. Mines bugs are per player. |
| Cooking | No (personal): recipes are per player; items come from the player's own inventory | `test_progress.py` | pending | Cooked-item logs start from the host's totals. Fridges are chests and are shared. |
| Crafting | No (personal): recipes per player (the Dragonsworn Tablet's Dragon Forge recipes, which the shared final seal needs, reach every player with that story step, `docs/SYNC-STORY.md`); crafting from storage takes from the chest replicas of every place, as the game does (a request made while the crafting menu was open may take from a chest anywhere) | `test_progress.py`, `test_containers.py` (`test_crafting_takes_from_a_chest_elsewhere`) | pending | Crafting from storage on a guest cannot be undone if the take is refused (another player took the same items at the same instant). |
| Furniture and decoration (placing, moving, picking up; rugs, things on tables, wall pieces, floors, wallpapers) | Yes: placing is a paid request, picking up a host request (first player wins, the item to that player once), moving is both; ledger and removals replayed to joiners (`docs/SYNC-FURNITURE.md`) | `test_furniture.py`, `mutate_furniture.py`, `test_ranch.py`, `test_buildings.py`, `test_midday_join.py` | pending | A guest cannot pick up a chest or machine with something inside, the cradle or the Tesserae tree. Fences and sprinklers stay with the farm sync (two players can both get one). An answer the host forgot after a long outage loses the item. Date photos hang with their picture for everyone; one in a guest's bag loses its picture when the guest leaves and joins again. |
| Who may build (world option) | Yes: "everyone" (default) or "host only" for furniture, decorations and blueprints; chosen for a new world, switched by the host with Shift+F6, stored in `options.json`, enforced on the host and blocked early on guests | `test_furniture.py` (`test_permission_host_only`, `test_option_storage`), `test_menu.py` | pending | Does not cover house upgrades, farm expansion, animals, crops or chests. |
| Mounts and horse | No (per player): the mount (kind, variant, sex, name, cosmetic) travels in the player's record (`misc` section) | `test_progress.py` | pending | Riding is not shown to others beyond the ghost. Not shared. |
| Pet | Yes: name, hearts, fed and petted today are in the ranch's world record from the host | `test_ranch.py` (`test_pet_conflict`, `test_pet_during_an_outage`) | pending | The pet's position and walking are per game, like the animals. |
| Machines (apiary, terrarium) | Yes: the bees and bugs inside are host-owned containers; production state is in the ranch's world record; collecting is a host request (`fgive`), paid once | `test_ranch.py` (`test_machine`, `test_machine_inside_a_building`), `test_containers.py` (`test_machine_contents_are_shared`, `test_terrarium_contents_are_shared`, `test_machine_forgets_its_request_when_not_full`) | pending | Mill and refining stations are not machines in this sense (see below). A guest that takes a bee out and puts it back in one visit to the menu loses the machine's request (the game keeps it). |
| Farm expansion, house upgrades, floors and wallpapers | Yes: the ranch's world record (`fx`, `hu`, `uf`, `hv`, `dc`); applied when the player is away from the farm and home | `test_ranch.py` (`test_expansion_and_house`, `test_expansion_race`, `test_house_upgrade_bought_while_the_host_is_inside`, `test_expansion_bought_while_the_host_is_on_the_farm`, `test_decor_keeps_its_infusion`) | pending | A player standing on the farm or at home gets the change on the next room change (the host's house before its save at the latest). The host on the farm gets a wider view at once, but the new ground tiles only when it enters the farm again. |
| Skills, perks, spells, stats, inventory, equipment | No (per player): the player record (`MistriMultiPlayerData.gml`), validated before it is stored or restored | `test_player_record.py` (validation), `test_player_data.py` (opt-in, real game), `test_progress.py` | pending | The pinned spell and switched-off perks are in the progress record (`misc`). |
| Children and pregnancy | No (per player): in the romance section of the player's progress record | `test_progress.py` | pending | Children are drawn only in their own player's game. |
| Achievements | Local only: each game checks its own achievements; the counters they read are per player (`counters` section) | `test_progress.py` | pending | |
| Day length setting (`day_time_speed`) | Yes: a guest runs at the host's day speed, whatever its own setting | `test_event_features.py` (`test_clock_sync`) | pending | |
| Daily flags (gossip, treasure/ritual/arena floors seen, used objects, perpetual soup) | No (per player): `daily` section of the progress record, dropped when the day changed | `test_progress.py` | pending | |
| Lost and Found (`LOST_AND_FOUND`, the box in town) | Yes: host-owned and synced like a chest; the host's Monday fills it, a guest's own Monday change is not sent ([SYNC-CONTAINERS.md](SYNC-CONTAINERS.md#lost-and-found-decision)) | `test_containers.py` (`test_the_lost_and_found_is_one_box`) | pending | A guest's private leftovers that its own Monday moved into its replica are replaced by the host's box. Distinct from items left on the ground (`lost_items`, handled by the drops package). |
| Wishing well and world fountains (`USED_WISHING_WELL`, `WORLD_FOUNTAINS`) | Not handled: player-level save fields not in the player record | none | pending | A guest inherits the host's well and fountain state from the save and its own uses are lost on rejoin. |
| Secret areas (Narrows, beach, tower: `SECRET_NARROWS`, `SECRET_BEACH`, `SECRET_TOWER`) | Not handled: player-level save fields, not in the player record and not shared | none | pending | Progress opening a secret area stays in the game that made it; a guest starts from the host's save. |
| Mist sight (daily mist spot) | Local only: each game rolls `MIST_SIGHT_ACTIVE_INDEX` in its own `new_day()` | none | pending | Players may see the mist spot in different places on the same day. |
| Saturday market vendors (`saturday_market_vendors`) | Partly: vendors are villagers placed by the host's plan; the plaza upgrade scene is guarded by the story package; the stall list itself is not exchanged | `test_story.py` | pending | Stalls unlocked on the host after a guest loaded the save are not shown to that guest. |
| Mill and refining stations (`obj_mill_menu`, `obj_refining_menu`) | Local only (assumed like crafting): they use the player's own inventory; the mod has no code for them | none | pending | Not checked against the game in detail. |
| Archaeology and the artifact replicator | Not handled outside farm and mines dig spots | none | pending | `obj_artifact_replicator` state is per game. |
| Daycare | Yes: the host owns it; a guest putting an animal in or taking one out is a reported move the host validates (exists, where the guest saw it, not expecting, room and size; no fee in the game) and applies once; the list travels in the world record | `test_daycare.py`, `mutate_daycare.py`, `test_guest_guards.py` | pending | The menu is closed on a guest only until the host's first snapshot. A treat-fed animal put there drops its treat in the guest's own game, as a move between barns does. An open menu does not refresh when the host's records change the list. |
| Shovel and dig spots | Yes on the farm and in the mines: a dig is asked of the host and gives one yield | `test_farm_sync.py`, `test_dungeon.py` | pending | Shoveling grass or dirt (terrain) is not synced. |
| Map | Yes for markers: other players appear live on the map; the hit shake of others is shown | `test_maplive.py`, `test_farm_sync.py` (`test_hit_shake`) | pending | Built against a model of the game's MapMenu. |
| Player save and character on the host | Yes: each guest's record is mirrored to the host and committed with the host's save; the guest saves and flushes on leaving | `test_progress.py`, `test_player_data.py`, `test_guestsave.py`, `test_guestchar.py`, `test_guest_character.py`, `test_starterkit.py`, `mutate_guestsave.py`, `mutate_guestchar.py` | Rejoin with "Keep mine" verified (see December results) | Alt-F4 and crashes can lose 5 to 10 s of progress. Statistics logs, date photos and some presets are copied from the host's save. |
| Joining, leaving, rejoining, host crash | Yes: join authentication, world download, goodbye frame, rejoin, "Disconnected from the host" popup | `test_menu.py`, `test_titlemenu.py`, `test_world.py`, `test_world_linux.py`, `test_launcher.py`, `test_launcher_linux.py`, `test_trust.py`, `test_trust_gml.py`, `test_guestsave.py`, `test_event_layer.py` | Verified (see December results) | A guest cannot tell a dead host from its own network loss (about 30 s to the title). A host that reloads its save sends connected guests to the title. |
| Joining mid-day (live world, not the morning save) | Yes: every shared system sends its snapshot to a joiner; removals of furniture since the save too | `test_midday_join.py`, `mutate_midday_join.py` | pending | Request board, seals, daycare are not shared (when this was written); the museum and the fish trap are sent to a joiner. Items in a room the host left wait for the host. See `docs/SYNC-GUESTSAVE.md`, Joining mid-day. |
| More than two players (bots) | Yes: one host and up to seven guests | `test_botguest.py`, `loadtest_helper.py` | Verified with 7 bots; the 8th refused (see December results) | The bot is read-only testing code, not a real player. |
| Bad networks | Yes: reliable events, retransmission and replay rejection in the event layer and helper | `test_netmuddle.py`, `test_packet_faults.py`, `test_event_layer.py`, `test_transport.py`, `loadtest_helper.py` | Verified with 3 bots through netmuddle (see December results) | The mod relies on UDP through Tailscale or a LAN. |
| Updates and install | Not a game system: launcher, updater and installer | `test_updater.py`, `test_updateui.py`, `test_launcher*.py`, `test_install_linux.py`, `test_versions.py`, `test_compat109.py` | pending | See `docs/SYNC-UPDATE.md`. |
| Dev kit | Not a game system: `mmdev.py` and the bugger | `test_devtools.py`, `mutate_devtools.py` | Used in the December pass | See the dev-tool caveat below. |

Systems still not listed (confirm before filling in): the almanac's shared view (it is a per-player progress section), the
ocarina songs (per player, `cosmetics` section), new year and statue prizes, and other minigames.

## Real-game results (December 2026 test pass)

Setup: PC host and laptop guest on a LAN, mod 0.4.13 and 0.4.14, dev kit 0.1.1. Game time runs at about 100 game seconds per
real second (a day is about 12 real minutes).

Verified:

* A guest that joins while the host is on its 2 am end-of-day screen used to crash (AriUtils wake-up chain). Fixed in 0.4.13 and
  verified.
* An item a morning story scene drops was published twice (once per viewer). Fixed in 0.4.13 and verified: one axe on the floor.
* 7 headless bot guests (`tools/botguest`) joined the real host. An 8th was refused (7-guest limit). All read-only requests were
  answered. Host memory stayed flat. No stalls.
* 3 bots through `tools/netmuddle` (125 ms latency, 30 ms jitter, 2% loss, two 5 s outages): all requests answered, and the
  connection recovered after each outage.
* Host quits or crashes: the guest gets a clear "Disconnected from the host" popup, returns to the title and rejoins with
  "Keep mine". Inventory intact.
* Mines: both games got the same run and the same floor 0 layout. A rock the guest broke vanished on the host, and only the guest
  got the stone. The ladder appeared at the same tile on both. The guest went down first and founded floor 1's record, which the
  host kept.
* Bug found in the real game and fixed in 0.4.14 (`test_host_in_menu_until_2am` in `tests/test_event_features.py`): a host left in
  an item popup while the guest played on to 2 am. The world time stopped 194 game seconds short of 2 am, so the 2 am timeout never
  started and the passed-out guest would have waited forever. Now a passed-out player at 2 am puts the world time at 2 am.
  Verified in the real game both ways (0.4.14): the host held in its "I overslept..." message while the guest ran to 2 am (world
  time went from 93496 to 93600 at once, the day ended 60 s later, and the host ended its own day once when its message closed);
  and the guest held in a message while the host passed out (same result).
* Guest leaves: a killed guest game is dropped by the host within about 10 s (its ghost goes, the sleep vote counts one
  player fewer). After a restart and "Keep mine", an item given 10 s before the kill was still there (the guest checkpoints about
  every 5 s). "Return to Main Menu" on the guest is clean, and the rejoin keeps the inventory.
* Shared gold: the guest's -150 and the host's +75 gave the same pool on both games. The guest bought 2 turnip seeds at the general
  store: the pool fell by 50 on both and the seeds arrived.
* Story on the guest: Adeline's request-board scene (the host recorded it as a shared story step), Eiland's old-tree scene on the
  farm and the pet arrival scene all played with no error. No item was dropped twice. The familiar dream at 2 am played on both.

Known behaviour seen in the real game:

* If the host's game closes without saving, the guest loses what it gained since the host's last save (seen: a pickaxe and stones
  from the mines were gone after a rejoin). This follows from "the host owns the world"; worth a note in HOW-TO-PLAY.
* The game pauses itself when its window loses focus ("Window has lost focus. Pausing game..."), so a guest window in the background
  holds its clock; the host's clock waits for it like for a menu.
* The game's "I overslept..." message counts as a menu: it stops that player's clock until it is closed.

Dev-tool caveat:

* `mmdev.goto` takes the game's location names: `farm`, `town`, `mines_entry`, `player_home`, `general_store_store` (the room
  name without `rm_`). `general_store` and `store` fail with "Location not found".
* Real key presses do not reach a game window in the background (and posted window messages do not either). Dev kit 0.1.2 adds
  `mmdev.input` (writes the key into the game's input state after it read the keyboard), `mmdev.ui` and `mmdev.press`; not yet tried
  in the game.

* The dev kit's bugger `dungeon` command builds an unshared random floor. To change floor in tests, use `DUNGEON_RUNNER.proceed`
  via `mmdev.py path global.__dungeon_runner.proceed`.
* `mistrimulti.unlock_mines` reports open, but the mine entry door still looked blocked (uninvestigated).

Still to test in the real game: everything marked "pending" above, in particular

* the shipping bin sale at the host's end of day (an item is in the bin);
* gifts and hearts, a festival day, villager talk compared on both games;
* mines monsters (pooled health, one drop set), chests and a guest network cut in the mines;
* the laptop guest through `tools/netmuddle` with a WAN profile, and a soak of an hour or more with the laptop and bots;
* one try of each system the mod does not share (fishing, bugs, cooking, crafting, museum, request board, mail, mount, the daycare (now shared),
  furniture, shovel, map).
