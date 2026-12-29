"""The player record's validation (MistriMultiPlayerData.gml mistrimulti_player_valid): skills, perks, spells, stats,
inventory and relations, the parts of a guest's character the host stores and every game restores.

    python3 tests/test_player_record.py

The real function runs in tests/gml_subset.py; only the engine's tables (enums, item prototypes, Inventory) are faked, and
the character check (MistriMultiCharacter.gml, tested elsewhere) is stubbed to accept. Until now this function was only
exercised by the opt-in live test tests/test_player_data.py.
"""
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import gml_subset as gml
from gml_subset import GArray, GStruct

GML = Path(__file__).resolve().parent.parent / "mod/mistrimulti/gml/MistriMultiPlayerData.gml"
SKILLS, PERKS, SPELLS, NPCS, ARMOR = 3, 4, 2, 2, 2
MAX_XP = [100, 200, 300]
UID, WORLD = "local:alice", "w1"
NAMES = ["hoe", "turnip", "egg", "pearl", "unknown_item", "fortified_ring", "tireless_hat"]     # ItemId order in this game
ITEMS, UNKNOWN = len(NAMES), 4                                                                # ItemId.LEN, ItemId.UnknownItem
A_DAY_WELL_SPENT = 2


def interp():
    it = gml.Interpreter({
        "Skill": GStruct(LEN=SKILLS), "Perk": GStruct(LEN=PERKS, ADayWellSpent=A_DAY_WELL_SPENT), "Spell": GStruct(LEN=SPELLS), "NpcId": GStruct(LEN=NPCS),
        "ArmorSlot": GStruct(LEN=ARMOR), "ItemId": GStruct(LEN=ITEMS, UnknownItem=UNKNOWN), "MAX_SKILL_LEVEL_COSTS": GArray(MAX_XP),
        # The game's prototypes: 999 unless the item is a tool or armor (Items.gml); Unknown Item is a plain item.
        "ITEM_PROTOTYPES": GArray([GStruct(max_stack=999 if i == UNKNOWN else 99) for i in range(ITEMS)]),
        "try_string_to_item_id": lambda s: NAMES.index(s) if s in NAMES else None,
        "Inventory": lambda *a: GStruct(deserialize=lambda slots: None), "is_nullish": lambda v: v is None, "string_pos": lambda sub, s: s.find(sub) + 1, "real": lambda v: float(v),
    })
    it.load("function mistrimulti_valid_character(c) { return is_struct(c); }\n", "stub")
    it.load(GML.read_text(), GML.name)
    return it


def slot(item=None, count=0):
    return {"required_tags": [], "item": None if item is None else {"item_id": item}, "count": count}


def record():
    stats = {f: 10 for f in ["gold", "essence", "renown", "mana_current", "mana_max", "health_current", "base_health",
                             "stamina_current", "base_stamina", "free_baths"]}
    return {"v": 1, "uid": UID, "world": WORLD, "day": "5", "character": {"v": 1, "uid": UID}, "stats": stats,
            "inventory": [slot("hoe", 1), slot("turnip", 15)] + [slot() for _ in range(8)],
            "armor": [slot() for _ in range(ARMOR)], "xp": [0, 200, 300], "perks": [True, False, False, True],
            "spells": [True, False],
            "relations": [{"hearts": 0, "status": "undefined", "gift": False, "talk": True, "spoken": 0, "gifts": ["1"],
                           "preferences": [0]} for _ in range(NPCS)]}


def valid(it, rec):
    return it.call("mistrimulti_player_valid", gml.from_json(rec), UID, WORLD)


def test_valid_record():
    it = interp()
    assert valid(it, record()) is True
    print("PASS: a well-formed record (skills at their cap, perks, spells, stats, inventory, relations) is accepted")


def test_refused_records():
    it = interp()
    def bad(label, change):
        rec = copy.deepcopy(record())
        change(rec)
        assert valid(it, rec) is False, label
    bad("another uid", lambda r: r.update(uid="local:bob"))
    bad("another world", lambda r: r.update(world="w2"))
    bad("xp over a skill's cap", lambda r: r["xp"].__setitem__(0, MAX_XP[0] + 1))
    bad("negative xp", lambda r: r["xp"].__setitem__(1, -1))
    bad("too few skills", lambda r: r["xp"].pop())
    bad("xp not a number", lambda r: r["xp"].__setitem__(2, "300"))
    bad("too many perks", lambda r: r["perks"].append(False))
    bad("perk not a bool", lambda r: r["perks"].__setitem__(0, 1))
    bad("too few spells", lambda r: r["spells"].pop())
    bad("gold over the limit", lambda r: r["stats"].__setitem__("gold", 1000000001))
    bad("stat missing", lambda r: r["stats"].pop("renown"))
    bad("stack over max", lambda r: r["inventory"].__setitem__(1, slot("turnip", 100)))
    bad("item id not a string", lambda r: r["inventory"].__setitem__(1, {"required_tags": [], "item": {"item_id": 1}, "count": 1}))
    bad("unknown item over the Unknown Item's stack", lambda r: r["inventory"].__setitem__(1, slot("sword", 1000)))
    bad("empty slot with a count", lambda r: r["inventory"].__setitem__(2, slot(None, 3)))
    bad("fractional count", lambda r: r["inventory"].__setitem__(1, slot("turnip", 1.5)))
    bad("inventory too small", lambda r: r.update(inventory=r["inventory"][:9]))
    bad("armor wrong size", lambda r: r["armor"].append(slot()))
    bad("relations wrong size", lambda r: r["relations"].pop())
    bad("unknown romance status", lambda r: r["relations"][0].update(status="married"))
    bad("partial status name", lambda r: r["relations"][0].update(status="dat"))
    bad("hearts over the limit", lambda r: r["relations"][0].update(hearts=1000001))
    bad("negative gift item", lambda r: r["relations"][1].update(gifts=[-1]))
    bad("fractional gift item", lambda r: r["relations"][1].update(preferences=[1.5]))
    bad("empty gift item name", lambda r: r["relations"][1].update(gifts=[""]))
    bad("overlong gift item name", lambda r: r["relations"][1].update(gifts=["x" * 97]))
    bad("gift item not a name or number", lambda r: r["relations"][1].update(preferences=[{}]))
    bad("gift flag not a bool", lambda r: r["relations"][0].update(gift=0))
    print("PASS: records with skills over their cap, wrong perk or spell tables, bad stats, inventory, armor or relations are refused")


def test_unknown_item_is_kept_like_the_game_does():
    """An item this game does not know: a game update renamed or removed it, or it comes from a mod the host does not have. The
    game's own loader keeps the slot and makes the item ItemId.UnknownItem (LiveItem.gml deserialize_live_item ->
    string_to_item_id_or_unknown, Items.gml), the 'Unknown Item ... can be thrown away'. Refusing the whole record instead made
    it unreadable: the returning player got 'The host player record needs recovery.' and every checkpoint of a player already
    in the world was refused ('The player update was rejected.'), so nothing more was saved."""
    it = interp()
    rec = record()
    rec["inventory"][2] = slot("sword", 1)              # renamed by an update
    rec["inventory"][3] = slot("modded_berry", 250)     # another mod's item: checked against Unknown Item's stack (999)
    rec["armor"][1] = slot("removed_ring", 1)
    assert valid(it, rec) is True
    print("PASS: a record with items this game does not know is accepted; the game's loader makes them Unknown Items")


# ---- an item held by a menu is not in ARI.inventory: no record may be taken then ---------------------------------------------

SYNC = GML.with_name("MistriMultiPlayerSync.gml")
PROGRESS = GML.with_name("MistriMultiProgress.gml")


class Bag:
    """An engine Inventory: only what the snapshot and the menus need."""
    def __init__(self, *names, size=10):
        self.names = list(names)
        self.struct = GStruct(serialize=lambda: gml.from_json([slot(n, 1) for n in self.names] + [slot() for _ in range(size - len(self.names))]),
                              is_empty=lambda: not self.names, drain=self.drain, size=lambda: size, slot=lambda i: GStruct(updates=0),
                              deserialize=self.deserialize)

    def drain(self):
        out = list(self.names)
        self.names.clear()
        return out

    def deserialize(self, slots):
        self.names[:] = [s["item"]["item_id"] for s in slots if s["item"] is not None]


def holding_game():
    """A guest with a hoe and a stone lantern, running the real checkpoint functions. Returns (interp, state)."""
    st = SimpleNamespace(sent=[], menus=[], ledger=None, tablets=[], bag=Bag("hoe", "lantern"), rewards=Bag("ring"))
    it = interp()
    rt = GStruct(mode="join", player_ready=True, character_pending=False, player_revision=0, player_saved_revision=0,
                 player_signature="", uid=UID, world_key=WORLD, epoch="e", player_error="", progress_loaded=True,
                 progress_revision=0, progress_saved_revision=0, progress_locked=GStruct(), progress_sigs=GStruct())
    st.rt = rt
    ari = GStruct(name="A", birthday=1, pronouns=GStruct(), inventory=st.bag.struct, armor=Bag(size=ARMOR).struct, skill_xp=GArray([0] * SKILLS),
                  perks=GArray([False] * PERKS), spells_learned=GArray([False] * SPELLS),
                  animation_assets=lambda: GStruct(serialize=lambda: GStruct()))
    keys = GStruct(keys=lambda: GArray([]))
    npc = GStruct(heart_points=0, gift_flag=False, talk_flag=False, times_spoken_today=0, gifts_given=keys, known_gift_preferences=keys)
    listing = lambda items: GStruct(count=lambda: len(items), get=lambda i: items[int(i)])
    it.builtins.update({
        "ARI": ari, "NPCS": GArray([npc] * NPCS), "T2R": GStruct(read=lambda k: None), "CALENDAR": GStruct(time=5),
        "npc_id_to_string": str, "ANCHOR": GStruct(open_menus=listing(st.menus)), "obj_museum": "obj_museum",
        "obj_seal_tablet": "obj_seal_tablet",
        "instance_exists": lambda o: st.ledger is not None if o == "obj_museum" else len(st.tablets) > 0,
        "instance_find": lambda o, n: st.ledger if o == "obj_museum" else st.tablets[int(n)],
        "instance_number": lambda o: (st.ledger is not None) * 1 if o == "obj_museum" else len(st.tablets),
        "string_byte_length": lambda s: len(s.encode()), "clone_value": copy.deepcopy,
    })
    it.load(SYNC.read_text(), SYNC.name)
    it.load(PROGRESS.read_text(), PROGRESS.name)
    it.load("""
        function __mistrimulti_runtime() { return RT; }
        function mistrimulti_charcache_remember() {}
        function mistrimulti_player_send(kind, target, peer_epoch, revision, data) { SENT(json_stringify(data)); return true; }
        function mistrimulti_progress_sections() { return ["misc"]; }
        function mistrimulti_progress_capture_section(name) { return { renown_rewards: REWARDS.serialize() }; }
        function mistrimulti_progress_send(kind, target, peer_epoch, revision, data) { SENT(json_stringify(data)); return true; }
    """, "stub")
    it.builtins.update({"RT": rt, "SENT": st.sent.append, "REWARDS": st.rewards.struct})
    return it, st


def checkpoints(it, st):
    """Both checkpoints, each with no upload in flight; returns what they sent."""
    before = len(st.sent)
    st.rt["player_saved_revision"] = st.rt["player_revision"]
    st.rt["progress_saved_revision"] = st.rt["progress_revision"]
    it.call("mistrimulti_player_checkpoint")
    it.call("mistrimulti_progress_checkpoint")
    return st.sent[before:]


def storage_menu(left, hand):
    side = GStruct(hand=hand.struct)
    return GStruct(left=left.struct, left_menu=side, right_menu=side)


def tablet_menu(st, staged, hand):
    """obj_seal_tablet.interact_callback: a Storage menu over the tablet's own 4-slot staging inventory and the backpack."""
    st.tablets.append(GStruct(inventory=staged.struct))
    return GStruct(left_menu=GStruct(inventory=staged.struct, hand=hand.struct), right_menu=GStruct(inventory=st.bag.struct, hand=Bag().struct))


def test_no_record_while_a_menu_holds_items():
    cases = {
        "the museum's Donate basket": lambda st, held: (storage_menu(held, Bag()), True),
        "the cursor in a chest, shipping bin or machine menu": lambda st, held: (storage_menu(Bag(), held), False),
        "the cursor in the backpack": lambda st, held: (GStruct(inventory=GStruct(hand=held.struct)), False),
        "the cursor in the renown chest": lambda st, held: (GStruct(inventory_ui=GStruct(hand=held.struct)), False),
        "a seal tablet's offering slots": lambda st, held: (tablet_menu(st, held, Bag()), False),
    }
    for label, make in cases.items():
        it, st = holding_game()
        assert len(checkpoints(it, st)) == 2, "the first records are taken with no menu open"
        held = Bag()
        menu, is_basket = make(st, held)
        st.menus.append(menu)
        if is_basket:
            st.ledger = gml.GInstance(menu_inst=menu)
        # The item leaves the backpack (or the reward inventory) for the menu.
        st.bag.names.remove("lantern")
        st.rewards.names.remove("ring")
        held.names.append("lantern")
        sent = checkpoints(it, st)
        assert sent == [], label + ": a record was taken without the item: " + str(sent)
        assert st.rt["player_revision"] == 1 and st.rt["progress_revision"] == 1, label
        # Put back: the next checkpoint records as usual.
        held.names.clear()
        st.bag.names.append("turnip")
        st.menus.clear()
        assert len(checkpoints(it, st)) == 2, label + ": records resume"
    print("PASS: no character record is taken while the museum basket, a seal tablet's offering slots or a menu's cursor holds an item")


def test_menus_holding_nothing_do_not_stop_records():
    it, st = holding_game()
    chest = storage_menu(Bag("turnip"), Bag())            # a chest with things in it: they are the chest's
    st.menus.extend([chest, GStruct(inventory=Bag("x").struct)])   # a menu whose `inventory` is no InventoryMenu
    st.ledger = gml.GInstance(menu_inst=storage_menu(Bag("lantern"), Bag()))   # a basket that is not open any more
    st.tablets.append(GStruct(inventory=Bag().struct))                  # a seal tablet in the room, not open
    st.menus.append(GStruct(left_menu=GStruct(inventory=Bag("turnip").struct, hand=Bag().struct)))   # a chest beside it
    assert len(checkpoints(it, st)) == 2
    print("PASS: an empty cursor, a chest's contents and a closed donation menu do not stop the records")


def test_view_wings_menu_does_not_stop_records():
    it, st = holding_game()
    wings = GStruct(type=9)                # the ledger's other option: the game's MuseumMenu has no `left`
    st.menus.append(wings)
    st.ledger = gml.GInstance(menu_inst=wings)
    assert len(checkpoints(it, st)) == 2
    print("PASS: looking at the museum's wings does not stop the records")


def test_no_record_while_a_donation_is_unanswered():
    it, st = holding_game()
    assert len(checkpoints(it, st)) == 2
    # Donate was pressed: the items are back in the backpack, and the host may already have taken them out of the stored record.
    st.rt.update(ev=GStruct(stream="s1"), museum=GStruct(stream="s1", pending="7"))
    st.bag.names.append("turnip")
    st.rewards.names.clear()
    assert checkpoints(it, st) == [], "this record would put a donated item back into the host's stored record"
    st.rt["museum"]["pending"] = ""        # answered
    assert len(checkpoints(it, st)) == 2
    st.bag.names.append("ring")
    st.rewards.names.append("ring")
    st.rt["museum"].update(pending="8", stream="s0")     # left over from an earlier session: it will never be answered
    assert len(checkpoints(it, st)) == 2
    print("PASS: no character record is taken between a donation and the host's answer")


def test_no_record_while_a_seal_offer_is_unanswered():
    """Offer on a seal tablet puts the staged items back into the backpack and asks the host (MistriMultiSeals.gml); the host
    takes them out of the stored record when it fills the tablet. A record taken before the answer still has them: arriving
    after the host's edit it puts them back, and a guest whose game dies then comes back with items the tablet also holds."""
    it, st = holding_game()
    assert len(checkpoints(it, st)) == 2
    offer = lambda **kw: GStruct(s=0, it=GArray([GStruct(it=GStruct(item_id="turnip"), n=1)]), **kw)
    st.rt.update(ev=GStruct(stream="s1"), seals=GStruct(stream="s1", offers=GArray([offer(k="n-0", paid=GArray([0]), id="7", ask=False)])))
    st.bag.names.append("turnip")
    st.rewards.names.clear()
    assert checkpoints(it, st) == [], "this record would put an offered item back into the host's stored record"
    st.rt["seals"]["offers"][0].update(id=None, ask=True)      # its answer expired: asked again with the same key
    assert checkpoints(it, st) == [], "an offer waiting to be asked again is still unanswered"
    st.rt["seals"]["offers"][0].update(id=None, ask=False, paid=GArray([1]))   # answered and paid (kept for a restarted host)
    assert len(checkpoints(it, st)) == 2
    st.bag.names.append("ring")
    st.rt["seals"].update(stream="s0", offers=GArray([offer(k="n-1", paid=GArray([0]), id="8", ask=False)]))   # an earlier session
    assert len(checkpoints(it, st)) == 2
    print("PASS: no character record is taken between a seal offering and the host's answer")


def restorable(it, st):
    """What mistrimulti_player_restore needs of the engine on top of holding_game()."""
    ari = it.builtins["ARI"]
    ari.update(presets=GStruct(set=lambda i, p: None), preset_index_selected=0, deserialize_pronouns=lambda p: None)
    # Ari.gml: the maxima add the equipment's Fortified/Tireless bonus (none here); a perk counts while owned and switched on.
    ari.update(get_max_health=lambda: ari["base_health"], get_max_stamina=lambda: ari["base_stamina"],
               perks_active=GArray([True] * PERKS), perk_active=lambda p: ari["perks"][int(p)] and ari["perks_active"][int(p)],
               perk_value=lambda p: 10 if ari["perk_active"](p) else 0)
    for npc in it.builtins["NPCS"]:
        npc.update(report_hearts=lambda: None, report_relationship=lambda: None)
    it.builtins["T2R"]["write"] = lambda k, v: None
    it.builtins.update({"player_animation_assets_deserialize": lambda look: GStruct(), "build_obj_ari_par_from": lambda p: None,
                        "local_set_pronouns": lambda p: None, "HashSetFromArray": lambda a: hash_set(a), "int64": lambda v: v})
    # InfoHudMenu.gml: the gold on screen is the animator's own number; set_gold(value, true) shows it at once.
    st.hud_gold = 0
    animator = GStruct(set_gold=lambda v, instant=False: setattr(st, "hud_gold", v if instant else st.hud_gold))
    it.builtins["Menu"] = GStruct(InfoHud="InfoHud")
    it.builtins["ANCHOR"]["get_menu"] = lambda m: GStruct(gold_animator=animator) if st.hud_gold is not None else None
    it.load("function mistrimulti_hearts_shared() { return false; } function mistrimulti_progress_core_ready() {}", "restore stub")


def test_restore_while_a_menu_holds_items():
    """The connection drops for a moment while the menu is open: the host sends its record again, and that has the item."""
    for label, basket in (("the Donate basket", True), ("the cursor", False), ("a seal tablet's offering slots", "tablet")):
        it, st = holding_game()
        restorable(it, st)
        for field in it.call("mistrimulti_player_stat_fields"):
            it.builtins["ARI"][field] = 10
        st.bag.names[:] = ["hoe", "turnip"]
        record_text = checkpoints(it, st)[0]
        held = Bag()
        menu = tablet_menu(st, held, Bag()) if basket == "tablet" else storage_menu(held, Bag()) if basket else storage_menu(Bag("hoe"), held)
        st.menus.append(menu)
        if basket is True:
            st.ledger = gml.GInstance(menu_inst=menu)
        st.bag.names.remove("turnip")
        held.names.append("turnip")
        assert checkpoints(it, st) == []
        assert it.call("mistrimulti_player_restore", gml.from_json(json.loads(record_text))) is True, label
        # The menu closes and gives back what it still holds.
        st.bag.names.extend(held.drain())
        assert sorted(st.bag.names) == ["hoe", "turnip"], label + ": " + str(st.bag.names)
        if not basket:
            assert menu["left"]["is_empty"]() is False, "a chest's own contents are not touched"
    print("PASS: a record restored while a menu holds items neither loses nor duplicates them")


def test_restored_gold_is_on_screen():
    """A guest who rejoins and picks a character gets that character's gold: the number on screen is the HUD's own and has
    to follow (29 Dec, real game: 13137 in the purse, 10337 on screen, until the next sale)."""
    it, st = holding_game()
    restorable(it, st)
    for field in it.call("mistrimulti_player_stat_fields"):
        it.builtins["ARI"][field] = 10
    record = json.loads(checkpoints(it, st)[0])
    record["stats"]["gold"] = 13137
    it.builtins["ARI"]["gold"] = st.hud_gold = 10337
    assert it.call("mistrimulti_player_restore", gml.from_json(record)) is True
    assert it.builtins["ARI"]["gold"] == 13137 and st.hud_gold == 13137, st.hud_gold
    st.hud_gold = None   # no HUD at that moment (a menu or a scene without it): nothing to show it on
    assert it.call("mistrimulti_player_restore", gml.from_json(record)) is True
    print("PASS: a restored character's gold is also what the screen shows")


def test_seal_tablet_offering_slots_hold_items():
    """obj_seal_tablet's menu moves what the player is about to offer out of the inventory into the tablet's own four slots
    (`inventory` of the tablet instance; its on_close drops what they still hold at the player's feet). A record taken then
    misses the items (a crash with the menu open loses them), and a record restored then (the host restarted: the guest
    reloads its committed record) gives them back while the slots still hold them (closing the menu doubles them)."""
    it, st = holding_game()
    restorable(it, st)
    for field in it.call("mistrimulti_player_stat_fields"):
        it.builtins["ARI"][field] = 10
    st.bag.names[:] = ["hoe"]
    assert len(checkpoints(it, st)) == 2
    staging = Bag(size=4)
    st.tablets.append(gml.GInstance(object_index="obj_seal_tablet", inventory=staging.struct))
    st.bag.names.append("turnip")
    sent = checkpoints(it, st)
    assert len(sent) == 2, "a tablet in the room with empty slots does not stop the records"
    record_text = sent[0]
    st.menus.append(storage_menu(staging, Bag()))
    st.bag.names.remove("turnip")
    staging.names.append("turnip")
    sent = checkpoints(it, st)
    assert sent == [], "a record was taken without the item in the tablet's offering slots: " + str(sent)
    assert it.call("mistrimulti_player_restore", gml.from_json(json.loads(record_text))) is True
    # The menu closes: the tablet drops what its slots still hold at the player's feet, and the player picks it up.
    st.bag.names.extend(staging.drain())
    st.menus.clear()
    assert sorted(st.bag.names) == ["hoe", "turnip"], "the offered item came back twice: " + str(st.bag.names)
    print("PASS: no record is taken while a seal tablet's slots hold items to offer, and a restored record does not double them")


def test_restore_on_a_later_day_is_rested():
    """A record from an earlier day (the commit of the host's end-of-day save, or a guest who left at night) starts the new day
    rested, as the game's own night does: health and stamina full. On the same day they are what the player had."""
    it, st = holding_game()
    restorable(it, st)
    ari = it.builtins["ARI"]
    for field in it.call("mistrimulti_player_stat_fields"):
        ari[field] = 10
    ari.update(health_current=3, base_health=100, stamina_current=2, base_stamina=120)
    st.bag.names[:] = ["hoe", "turnip"]
    record_text = checkpoints(it, st)[0]            # taken at night, day 5
    ari.update(health_current=50, stamina_current=50)
    assert it.call("mistrimulti_player_restore", gml.from_json(json.loads(record_text))) is True
    assert (ari["health_current"], ari["stamina_current"]) == (3, 2), "the same day: what the player had"
    it.builtins["CALENDAR"]["time"] = 6             # the host's world is on the next morning
    assert it.call("mistrimulti_player_restore", gml.from_json(json.loads(record_text))) is True
    assert (ari["health_current"], ari["stamina_current"]) == (100, 120), (ari["health_current"], ari["stamina_current"])
    print("PASS: a record from an earlier day starts the new day with full health and stamina")


def test_later_day_rest_is_the_games_night():
    """What the game's night does to the player (NewDay.gml new_day_non_grid): stamina to get_max_stamina() (the base plus the
    Tireless equipment bonus), plus A Day Well Spent's value when the day ended at 5% of that or less; health to
    get_max_health() (the base plus the Fortified bonus); one mana point, never past mana_max (set_mana). The equipment and the
    perks are the record's, so they count only once restored: before, the game holds the host's character (a guest's copy of
    the world). The restore used the base values, before the equipment was restored, and gave no mana."""
    it, st = holding_game()
    restorable(it, st)
    ari = it.builtins["ARI"]
    for field in it.call("mistrimulti_player_stat_fields"):
        ari[field] = 10
    gear = Bag(size=ARMOR)
    ari.update(armor=gear.struct, get_max_health=lambda: ari["base_health"] + (25 if "fortified_ring" in gear.names else 0),
               get_max_stamina=lambda: ari["base_stamina"] + (30 if "tireless_hat" in gear.names else 0))
    st.bag.names[:] = ["hoe"]

    def left_at_night(stamina, mana, perk):
        """The player's record, taken on day 5; then the host's character is back in this game, as in a guest's new session."""
        it.builtins["CALENDAR"]["time"] = 5
        gear.names[:] = ["fortified_ring", "tireless_hat"]
        ari["perks"] = GArray([i == A_DAY_WELL_SPENT and perk for i in range(PERKS)])
        ari.update(health_current=3, base_health=100, stamina_current=stamina, base_stamina=120, mana_current=mana, mana_max=10)
        rec = gml.from_json(json.loads(checkpoints(it, st)[0]))
        gear.names.clear()
        ari["perks"] = GArray([False] * PERKS)
        ari.update(health_current=50, stamina_current=50, mana_current=0)
        return rec

    def vitals():
        return ari["health_current"], ari["stamina_current"], ari["mana_current"]

    rec = left_at_night(stamina=2, mana=3, perk=True)
    assert it.call("mistrimulti_player_restore", rec) is True
    assert vitals() == (3, 2, 3), "the same day: what the player had " + str(vitals())
    it.builtins["CALENDAR"]["time"] = 6
    assert it.call("mistrimulti_player_restore", rec) is True
    assert vitals() == (125, 150 + 10, 4), "the night with the record's equipment, A Day Well Spent and a mana point: " + str(vitals())
    rec = left_at_night(stamina=50, mana=10, perk=True)
    it.builtins["CALENDAR"]["time"] = 6
    assert it.call("mistrimulti_player_restore", rec) is True
    assert vitals() == (125, 150, 10), "not exhausted: no bonus; mana stays at its maximum " + str(vitals())
    rec = left_at_night(stamina=2, mana=0, perk=False)
    it.builtins["CALENDAR"]["time"] = 6
    assert it.call("mistrimulti_player_restore", rec) is True
    assert vitals() == (125, 150, 1), "without the perk: no bonus " + str(vitals())
    print("PASS: a record from an earlier day starts the day as the game's night leaves it: equipment maxima, A Day Well Spent, one mana")


# ---- the gift history is kept by item name, as the game's own save keeps it -----------------------------------------------------

def hash_set(keys):
    """The game's HashSet (HashSet.gml): a struct whose field names are the keys, so an ItemId reads back as a string ("1")."""
    inner = list(dict.fromkeys(k if isinstance(k, str) else gml.gml_string(k) for k in keys))
    return GStruct(keys=lambda: GArray(inner))


def gift_game(gifts, preferences):
    """holding_game() whose villagers have given and known gifts (HashSets of ItemIds), ready for restores."""
    it, st = holding_game()
    it.builtins["NPCS"] = GArray(GStruct(heart_points=0, gift_flag=False, talk_flag=False, times_spoken_today=0,
                                         gifts_given=hash_set(gifts), known_gift_preferences=hash_set(preferences))
                                 for _ in range(NPCS))
    restorable(it, st)
    it.builtins.update({"HashSetFromArray": hash_set, "item_id_to_string": lambda i: NAMES[int(i)]})
    for field in it.call("mistrimulti_player_stat_fields"):
        it.builtins["ARI"][field] = 10
    st.bag.names[:] = ["hoe"]
    return it, st


def gift_keys(it, npc):
    n = it.builtins["NPCS"][npc]
    return list(n["gifts_given"]["keys"]()), list(n["known_gift_preferences"]["keys"]())


def test_gift_history_is_saved_by_item_name():
    """The game's own save keeps gifts_given and known_gift_preferences as item names (Npc.gml serialize: item_id_to_string;
    deserialize: string_to_item_id_or_unknown), because ItemId numbers move when an update adds items. The record kept the
    numbers, so after such an update a returning player's known likes (the gossip menu) and the 'every loved and liked gift
    given' check (Requirements.gml AllNpcGiftsDiscovered) pointed at other items."""
    it, st = gift_game(["1", "3"], ["3"])
    rec = json.loads(checkpoints(it, st)[0])
    assert (rec["relations"][0]["gifts"], rec["relations"][0]["preferences"]) == (["turnip", "pearl"], ["pearl"]), rec["relations"][0]
    assert valid(it, rec) is True
    # A game update adds an item before the turnip: the turnip is now 2 and the pearl 4. Another item was removed.
    moved = ["hoe", "acorn", "turnip", "egg", "pearl", "unknown_item"]
    it.builtins.update({"try_string_to_item_id": lambda s: moved.index(s) if s in moved else None,
                        "ItemId": GStruct(LEN=len(moved), UnknownItem=5)})
    it.builtins["ITEM_PROTOTYPES"].append(GStruct(max_stack=999))
    rec["relations"][1]["gifts"].append("removed_item")
    assert it.call("mistrimulti_player_restore", gml.from_json(rec)) is True, "an item that no longer exists refuses nothing"
    assert gift_keys(it, 0) == (["2", "4"], ["4"]), gift_keys(it, 0)
    assert gift_keys(it, 1) == (["2", "4"], ["4"]), "an item that no longer exists is left out: " + str(gift_keys(it, 1))
    print("PASS: the gift history is saved by item name and finds the items again after an update moves their numbers")


def test_gift_history_of_older_records_still_loads():
    """Records written before the names hold the numbers (as strings, as HashSet.keys() gives them, or as numbers): they load as
    before. A number past ItemId.LEN (an update removed items) is left out instead of making the whole record unreadable."""
    it, st = gift_game([], [])
    rec = json.loads(checkpoints(it, st)[0])
    rec["relations"][0].update(gifts=["1", 3], preferences=["3"])
    rec["relations"][1].update(gifts=["2", str(ITEMS + 3)], preferences=[ITEMS])
    assert valid(it, rec) is True
    assert it.call("mistrimulti_player_restore", gml.from_json(rec)) is True
    assert gift_keys(it, 0) == (["1", "3"], ["3"]), gift_keys(it, 0)
    assert gift_keys(it, 1) == (["2"], []), gift_keys(it, 1)
    print("PASS: older records with numeric gift histories still load; numbers past the item table are left out")


if __name__ == "__main__":
    test_valid_record()
    test_refused_records()
    test_unknown_item_is_kept_like_the_game_does()
    test_no_record_while_a_menu_holds_items()
    test_menus_holding_nothing_do_not_stop_records()
    test_view_wings_menu_does_not_stop_records()
    test_no_record_while_a_donation_is_unanswered()
    test_no_record_while_a_seal_offer_is_unanswered()
    test_restore_while_a_menu_holds_items()
    test_restored_gold_is_on_screen()
    test_seal_tablet_offering_slots_hold_items()
    test_restore_on_a_later_day_is_rested()
    test_later_day_rest_is_the_games_night()
    test_gift_history_is_saved_by_item_name()
    test_gift_history_of_older_records_still_loads()
