import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
GML = ROOT / "mod/mistrimulti/gml/MistriMultiRanch.gml"

MUTATIONS = [
    ("only 32 machines shared", '''min(FACTORIES.count(), MISTRIMULTI_RANCH_MACHINES_MAX)''', '''min(FACTORIES.count(), 32)''', ["test_many_machines"]),
    ("villager gift held by the ranch sync", '''        if (!is_struct(node)) return undefined;''', "", ["test_villager_gift_while_unsynced"]),
    ("charge twice", '''        if (!__mistrimulti_ranch_charge(result.pay, p[$ "item"])) __mistrimulti_ranch_say("You no longer had everything for that.");''',
     '''        __mistrimulti_ranch_charge(result.pay, p[$ "item"]); __mistrimulti_ranch_charge(result.pay, p[$ "item"]);''', ["test_feed_pays_once"]),
    ("no sale clawback", '''        if (p.a == "sell") {
            ARI.modify_gold(-p.g);''', '''        if (p.a == "sell") {
            ARI.modify_gold(0);''', ["test_adopt_and_sell"]),
    ("no refund of a purchase", '''        else if (is_struct(p[$ "give"])) __mistrimulti_ranch_give(p.give);''', '''        else if (false) __mistrimulti_ranch_give(p.give);''', ["test_expansion_race"]),
    ("an upgrade is refunded while the host counts the guest out", '''    if ((p.a == "world" || p.a == "claim") && !ctx.lost && (''', '''    if (p.a == "claim" && !ctx.lost && (''', ["test_upgrade_bought_while_counted_out"]),
    ("an upgrade is refunded to its own buyer", ''' && rc.bought[$ d.w] == buyer) return''', ''' && false) return''', ["test_upgrade_with_expired_answer"]),
    ("an upgrade is never refunded to a second buyer", ''' && rc.bought[$ d.w] == buyer) return''', ''') return''', ["test_upgrade_with_expired_answer"]),
    ("rewards and products are not in the guest's record", '''__mistrimulti_ranch_flow(flows, items[i].i, "", items[i].n);''', "{}", ["test_hand_outs_are_in_the_record"]),
    ("an old floor is not in the guest's record", '''        if (res[$ "ret"] != undefined) __mist''', '''        if (false) __mist''', ["test_hand_outs_are_in_the_record"]),
    ("long names throw the update away", "MISTRIMULTI_RANCH_NAME_MAX 160", "MISTRIMULTI_RANCH_NAME_MAX 24", ["test_longest_names"]),
    ("feed not vetoed", '''    __mistrimulti_ranch_ask_paid(rc, data, {});
    return false;''', '''    __mistrimulti_ranch_ask_paid(rc, data, {});
    return undefined;''', ["test_feed_pays_once"]),
    ("no beads for a guest's hand feed", '''    if (p.a == "feed") __mistrimulti_ranch_feed_beads(p.d);''', "", ["test_hand_feed_beads"]),
    ("dishes refused whatever the perk", '''    if (!dishes && proto.recipe != undefined''', '''    if (proto.recipe != undefined''', ["test_dish_fed_with_currency_of_care_three"]),
    ("buyer's Welcome Home not sent", '''    var wh = ARI.perk_active(Perk.WelcomeHomeTwo) ? 2 : (ARI.perk_active(Perk.WelcomeHome) ? 1 : 0);''', '''    var wh = 0;''',
     ["test_adopted_with_welcome_home"]),
    ("pet rename not reported", '''        __mistrimulti_ranch_ask(rc, "rename:-1", { a: "rename", i: PET_ID, n: PET.name }, {});''', "", ["test_pet_renamed_by_a_guest"]),
    ("cosmetic not reported", '''            else if ((a.cosmetic ?? "") != k.c) __mistrimulti_ranch_ask(rc, "look:" + key, { a: "look", i: a.idx, c: a.cosmetic ?? "" }, {});''', "",
     ["test_cosmetic_set_by_a_guest"]),
    ("refused cosmetic kept", '''        else if (p.a == "look" && result[$ "why"] != "not_in_world") __mistrimulti_ranch_look_back(rc, p.d.i);''',
     '''        else if (false) __mistrimulti_ranch_look_back(rc, p.d.i);''', ["test_cosmetic_set_by_a_guest"]),
    ("unresolved sale ignored", '''        if (struct_exists(rc.known, string(u.i))) {
            ARI.modify_gold(-u.g);''', '''        if (false) {
            ARI.modify_gold(-u.g);''', ["test_sale_with_lost_answer"]),
    ("expired sale still watched", '''            struct_remove(rc.known, string(p.i));
            array_push(rc.unresolved, { i: p.i, g: p.g, after: rc.snapped });''', '''            array_push(rc.unresolved, { i: p.i, g: p.g, after: rc.snapped });''',
     ["test_sale_with_expired_answer"]),
    ("unresolved sale decided before the host's snapshot", '''        if (rc.snapped <= (u[$ "after"] ?? -1)) continue;
''', "", ["test_sale_with_expired_answer"]),
    ("guest runs production", '''    if (__mistrimulti_ranch_on("join")) return false;
    return undefined;''', '''    return undefined;''', ["test_solo_and_hooks"]),
    ("pool not emptied", '''    rc.pool[$ d.b] = [];
    __mistrimulti_ranch_publish(rc, b, -1, 0);''', '''    __mistrimulti_ranch_publish(rc, b, -1, 0);''', ["test_products_pool"]),
    ("no price check on adopt", '''    var cost = animal.pricing.buy_price * animal.pricing.tier_sell_price_multipliers[variant.tier];''', '''    var cost = 1;''', ["test_adopt_and_sell"]),
    ("placement not vetoed", '''            else __mistrimulti_ranch_ask_paid(rc, ask, { item: use.item });
            return false;''', '''            else __mistrimulti_ranch_ask_paid(rc, ask, { item: use.item });
            return undefined;''', ["test_furniture"]),
    ("hostile ids accepted", '''function __mistrimulti_ranch_int(v, lo, hi) {
    return is_real(v) && v == floor(v) && v >= lo && v <= hi;''', '''function __mistrimulti_ranch_int(v, lo, hi) {
    return is_real(v);''', ["test_hostile_input"]),
    ("snapshot not sent to joiner", '''    if (r.enabled && r.mode == "host" && joined) __mistrimulti_ranch_want_snapshot(__mistrimulti_ranch(), slot);''', '''    if (false) __mistrimulti_ranch_want_snapshot(__mistrimulti_ranch(), slot);''', ["test_furniture"]),
    ("room not checked", '''    return is_struct(peer) && peer[$ "room"] == room;''', '''    return true;''', ["test_room_rules"]),
    ("kept actions of another day or world asked again", '''    else __mistrimulti_ranch_keep_current(rc);
''', "", ["test_undecided_actions_of_another_day_or_world"]),
    ("barn move ignores where the guest saw the animal", '''    if (is_string(d[$ "f"]) && d.f != __mistrimulti_ranch_bid(a.stable.building)) return __mistrimulti_ranch_no("gone");
''', "", ["test_move_of_an_animal_moved_since"]),
    ("products beyond the pool lost", '''            for (var k = 0; k < array_length(left); k++) lists[l].push(left[k]);''', "", ["test_products_beyond_the_pool"]),
    ("a host pet record without its flag throws", '''        rc.pet_known = rec.pet[$ "u"] == true && rec.pet.p;''', '''        rc.pet_known = rec.pet.u == true && rec.pet.p;''',
     ["test_hostile_input"]),
    ("the host's world record wipes the guest's own pet of the farm pet", '''            PET.has_been_pat = rec.pet.p || own_pet;''', '''            PET.has_been_pat = rec.pet.p;''',
     ["test_farm_pet_petted_during_an_outage"]),
    ("the farm pet's undecided pet not kept for a new session", '''            carry[$ "pet:-1"] = { d: { a: "pet", i: PET_ID }, tries: 0,''', '''            if (false) carry[$ "pet:-1"] = { d: { a: "pet", i: PET_ID }, tries: 0,''',
     ["test_farm_pet_petted_during_an_outage"]),
    ("a breeding treat asked before the player answers", '''    if (treat) {
        try {
            __mistrimulti_ranch_treat_talk(me, item);''', '''    if (false) {
        try {
            __mistrimulti_ranch_treat_talk(me, item);''', ["test_breeding_treat_asks_first"]),
    ("a breeding treat asked whatever the answer", '''    if (driver.prompt_index_selected != 0 || !__mistrimulti_ranch_on("join")) return;''',
     '''    if (!__mistrimulti_ranch_on("join")) return;''', ["test_breeding_treat_asks_first"]),
    ("the Animal Festival ribbon is not in the animal record", ''', ft: __mistrimulti_ranch_ribbon(a) };''', ''' };''', ["test_animal_festival_ribbon"]),
    ("a guest's ribbon is not reported", '''            else if (__mistrimulti_ranch_ribbon(a) > (k[$ "ft"] ?? 0)) __mistrimulti_ranch_ask(rc, "ribbon:" + key''', '''            else if (false) __mistrimulti_ranch_ask(rc, "ribbon:" + key''', ["test_animal_festival_ribbon"]),
]

original = GML.read_text()
bad = 0
try:
    for name, old, new, tests in MUTATIONS:
        if old not in original:
            print("MISSING PATTERN:", name)
            bad += 1
            continue
        GML.write_text(original.replace(old, new, 1))
        out = subprocess.run([sys.executable, "test_ranch.py"] + tests, cwd=ROOT / "tests", capture_output=True, text=True, timeout=900)
        caught = out.returncode != 0
        print(("caught " if caught else "NOT CAUGHT ") + name)
        bad += 0 if caught else 1
finally:
    GML.write_text(original)
sys.exit(1 if bad else 0)
