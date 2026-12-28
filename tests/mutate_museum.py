"""Mutation check for MistriMultiMuseum.gml: each mutation must make at least one museum test fail.

    python3 tests/mutate_museum.py

Breaks one rule of the GML at a time (a guest donating locally, taking the item twice or before the host agrees, paying a
reward to the wrong player or twice, accepting what the museum already has, not sending the collection, ...), runs the tests
that should notice, and restores the file. Exit status 1 if a mutation goes unnoticed.
"""
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
GML = ROOT / "mod/mistrimulti/gml/MistriMultiMuseum.gml"

MUTATIONS = [
    ("a real instance refused by a type test first (0.4.19)", '''if (!mistrimulti_is_instance_of(subject, obj_museum)) return''',
     '''if (!is_struct(subject) || subject.object_index != obj_museum) return''', ["test_guest_donates"]),
    ("int64 item id refused", '''    if (id == undefined || !(is_real(id) || is_int64(id)) || id < 0''', '''    if (id == undefined || !is_real(id) || id < 0''',
     ["test_int64_item_ids"]),
    ("expired answer not claimed", '''    if (ctx.expired && !mm.claiming) {''', '''    if (false) {''', ["test_expired_answer_is_claimed"]),
    ("answer claimable twice", '''        struct_remove(parcels, uid);
        return parcel.out;''', '''        return parcel.out;''', ["test_expired_answer_is_claimed"]),
    ("guest's ledger not intercepted", '''        subject.spawn_menu = method(subject, mistrimulti_museum_guest_menu);''', '''        ''',
     ["test_guest_donates"]),
    ("item taken twice", '''        if (ARI.inventory.item_id_quantity(id) > 0) ARI.inventory.remove(id, 1);''',
     '''        if (ARI.inventory.item_id_quantity(id) > 0) ARI.inventory.remove(id, min(2, ARI.inventory.item_id_quantity(id)));''',
     ["test_guest_donates"]),
    ("item kept in the basket instead of going back to the player", '''        ARI.give_item(item, 1, false, false, false);''', '''        ''',
     ["test_guest_donates"]),
    ("reward left to its popup", '''ARI.give_item(gifts.get(g), 1, false, false, false);''', '''mm.paid += 0;''',
     ["test_reward_while_its_popup_waits"]),
    ("reward given again by the popup", '''    popup.title.set_text_style("standard");''',
     '''    ARI.give_item(consume_reward(done.rewards.get(0)).get(0), 1);''', ["test_reward_while_its_popup_waits"]),
    ("the game's popup pays too", '''        array_push(results, { type: DonationResult.ProgressMade, set: found.set, wing: found.w, item_donated: id });''',
     '''        array_push(results, { type: entries != undefined ? DonationResult.CompletedSet : DonationResult.ProgressMade, set: found.set, wing: found.w, rewards: entries, item_donated: id });''',
     ["test_reward_while_its_popup_waits"]),
    ("donating while a record is on its way", '''!basket.is_empty() && stored && ''', '''!basket.is_empty() && ''',
     ["test_donate_waits_for_the_last_record"]),
    ("cancelled items lost", '''    for (var i = 0; i < left.count(); i++) ARI.give_item(left.get(i), 1, false, false, false);''', '''''',
     ["test_cancelled_menu_gives_items_back"]),
    ("cancelled items on the ground", '''ARI.give_item(left.get(i), 1, false, false, false);''',
     '''drop_item(left.get(i), obj_ari.x, obj_ari.y);''', ["test_cancelled_menu_gives_items_back"]),
    ("refused item taken too", '''    var ok = result[$ "ok"];
    var no = result[$ "no"];''', '''    var ok = result[$ "ok"];
    var no = result[$ "no"];
    if (is_array(ok) && is_array(no)) ok = array_concat(ok, no);''', ["test_refusal_returns_item"]),
    ("already donated accepted", '''        if (MUSEUM_PROGRESS[id] || (basket != undefined && basket.item_id_quantity(id) > 0)) {''',
     '''        if (basket != undefined && basket.item_id_quantity(id) > 0) {''', ["test_race_same_last_item"]),
    ("host basket ignored", '''        if (MUSEUM_PROGRESS[id] || (basket != undefined && basket.item_id_quantity(id) > 0)) {''',
     '''        if (MUSEUM_PROGRESS[id]) {''', ["test_host_basket_race"]),
    ("reward to every donor of the request", '''            if (is_struct(c) && c[$ "i"] == ok[i] && c[$ "w"] == found.w) entries''',
     '''            if (is_struct(c) && c[$ "w"] == found.w) entries''', ["test_guest_donates"]),
    ("every guest treats the result as its own reply", '''function mistrimulti_museum_give_result(from, result, ctx) {
    var r = __mistrimulti_runtime();''', '''function mistrimulti_museum_give_result(from, result, ctx) {
    var r = __mistrimulti_runtime();
    if (!ctx.mine) return mistrimulti_museum_give_reply(from, result, ctx);''', ["test_race_two_items"]),
    ("popups (and rewards) shown twice", '''        handle_donation_ui_for_results(ListFromArray(results));''',
     '''        handle_donation_ui_for_results(ListFromArray(results));
        handle_donation_ui_for_results(ListFromArray(results));''', ["test_guest_donates"]),
    ("completion never reported", '''    if (museum_set_progress(found.w, found.s) != museum_set_size(found.w, found.s)) return undefined;''',
     '''    return undefined;''', ["test_guest_donates"]),
    ("record not edited", '''    if (array_length(flows) > 0) mistrimulti_ct_record_apply(from, flows);''', '''''', ["test_guest_drops_mid_request"]),
    ("renown not queued", '''        ARI.pending_renown_entries.push(RenownEntry.MuseumDonation(id));''', '''''', ["test_guest_donates"]),
    ("collection not sent to a joiner", '''    if (r.mode == "host" && joined && !__mistrimulti_museum_listed(mm.joiners, slot)) array_push(mm.joiners, slot);''',
     '''''', ["test_rejoin_no_repeat_reward"]),
    ("host's collection never removes", '''            MUSEUM_PROGRESS[j] = false;''', '''''', ["test_rejoin_no_repeat_reward"]),
    ("donation while one is in flight", '''        if (mm.pending != "") {
            __mistrimulti_museum_say("Your last donation is still on its way to the host.");
            return false;
        }''', '''''', ["test_guest_donates"]),
    ("guest acts before the host's museum arrived", '''        if (!mm.synced) {
            __mistrimulti_museum_say("Waiting for the host's museum.");
            return false;
        }''', '''''', ["test_host_and_single_player_unchanged"]),
    ("host intercepted too", '''    if (!__mistrimulti_museum_on("join")) return undefined;''', '''    if (!__mistrimulti_runtime().enabled) return undefined;''',
     ["test_host_and_single_player_unchanged"]),
    ("hostile names accepted", '''    return MUSEUM_DATA.museum_items[id] ? id : undefined;''', '''    return id;''', ["test_refusal_returns_item"]),
    ("a parcel for whoever claims the uid", '''    if (uid != "" && bound != undefined && !bound(from, uid)) return out;''', '''''',
     ["test_parcel_needs_the_bound_install"]),
]

original = GML.read_text(encoding="utf-8")
bad = 0
try:
    for name, old, new, tests in MUTATIONS:
        if old not in original:
            print("MISSING PATTERN:", name)
            bad += 1
            continue
        GML.write_text(original.replace(old, new, 1), encoding="utf-8")
        out = subprocess.run([sys.executable, "test_museum.py"] + tests, cwd=ROOT / "tests", capture_output=True, text=True, timeout=900)
        caught = out.returncode != 0
        print(("caught " if caught else "NOT CAUGHT ") + name)
        bad += 0 if caught else 1
finally:
    GML.write_text(original, encoding="utf-8")
print(f"{len(MUTATIONS) - bad}/{len(MUTATIONS)} mutations caught")
sys.exit(1 if bad else 0)
