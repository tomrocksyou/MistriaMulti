# Bot guests (testing only)

Headless guests to load-test a hosted world with more players than you have computers. Each bot runs its own copy of the
real helper (`dist/windows/mistrimulti-helper.exe`, `join` mode) and plays the game side of a guest with the event-layer
reference model (`tests/event_model.py`), the same way `MistriMultiBoot.gml` drives the GML.

```
python tools/botguest/botguest.py --host 192.168.68.114 --count 3 --seconds 120
python tools/botguest/botguest.py --host 127.0.0.1 --count 1 --seconds 60 --log-dir build/botguest/logs
python tests/test_botguest.py                 # offline self-test: real host helper + Python host on loopback
```

Options: `--host ADDR` (IPv4), `--port 7777`, `--room 4d495354` (the launcher's default room code), `--password PW`,
`--count N` (1..7), `--name PREFIX` (bot N is `<PREFIX>N`), `--seconds S` (run time after the last bot joined),
`--no-requests`, `--no-sleep`, `--no-world`, `--request-every 4`, `--status-every 5`, `--slots 7,6,5`,
`--room-key farm:undefined` / `--anchor X,Y` (default: follow the host's room, walk next to where it stood),
`--keys-dir`, `--log-dir` (every event and reply per bot). Ctrl+C leaves cleanly.

## What a bot does

1. **Joins.** Temporary bridge folder (`%TEMP%\mm-bot-<name>-*`), `auth.cfg` with `key=` (and `pass=`), a free local UDP
   port, and `join <port> <slot> <room> <bridge> <host> <hostport>`. Slots are tried 7, 6, ... 1; a slot the host calls busy
   (reject 3: another install holds it, or the same bot key is still live on another slot) is skipped. Any other reject (1 password, 2 banned, 4 key store full, 6 password
   needed) is printed and the bot stops.
2. **Downloads the world** over TCP 7775 with the helper's `world_<slot>.key` (as the launcher does after the WELCOME), checks
   the SHA-256 and discards it.
3. **Appears as a player**: `v:2` frames with `uid`, the host's `world`, `room`, `x/y`, facing `c` and animation `ba`
   (walk 2 / idle 0) at 20 Hz, walking a 48 px square to the east of the host. The host draws it with the default look
   (bots send no `look` event, so nothing is added to the host's `roster.json`).
4. **Makes read-only requests**, one every 4 s, rotating: `wallet_tx {d:0}` (balance), `renown_tx {d:0}` (renown pool) and
   `chest_open {k}` for a chest key seen in `chest_snap`. Every reply is printed with its latency.
5. **Takes part in the sleep vote** (`sleep {d, s}`), like every guest: "awake", and "bed" as soon as anyone is in bed, so
   bots never hold up the end of the day. With `--no-sleep` an active bot counts as an awake player until 2 am.
6. **Leaves like a quitting guest**: inactive frame without a world for 1 s (the host hides the character at once), then
   `stop.flag`, then the bridge folder is removed. The host frees the slot when the helper falls silent (10 s).

## Things to know

- **At most 7 guests** (slots 1-7; slot 0 is the host). Real players use slots too: with one friend connected, 6 bots fit.
- **Identities are kept** in `build/botguest/keys/<name>.key` / `.uid`. The host's helper stores every new install
  fingerprint in its `trust_keys.txt` (256 at most; when full, a newcomer pushes out the oldest install that has no character
  and is not connected, which can be another bot), so re-runs reuse the same bot names. Bots never send `profile_request`, so the host's `trust.json` and player records are not touched.
- **No world changes from requests**: wallet/renown/chest requests only read. Requests that change the world (pet, chest put,
  drops) are not sent. The `sleep` vote is the one thing a bot decides: it only says "bed" when someone is already in bed, so
  it can never end a day that would not have ended without it. `--no-requests` stops the periodic requests but not the sleep
  vote; add `--no-sleep` for that.
- **No game-level hello**: bots send no `profile_request` (it would bind a uid in the host's `trust.json` and create a player
  record), no `look`, `farm_hello` or `clock_report`. So character records, progress uploads and `profile_update` blobs are
  not exercised; everything the host streams to a joining guest (farm digests, terrain, chests, ranch, items, clock) is.
- Requests from one guest are rate limited by the host (40/s, `MistriMultiTrust.gml`); bots stay far below that.
- Every helper a bot starts is in a Windows job object that kills it if Python dies, so an orphaned helper cannot keep a slot
  alive (and the host's event queue waiting for its acknowledgements).
- Bots are not a second game: they have no character record, inventory, farm or dungeon state. They load the host's event
  queue, UDP relay and world server like real guests, not the host's rendering of full player behaviour.
