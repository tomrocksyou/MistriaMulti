global.__mistrimulti_peer_object = object_create("obj_mistrimulti_peer", undefined, {
    sprite_index: undefined,
    create: function() {
        self.z = 0;
        self.target_x = self.x;
        self.target_y = self.y;
        self.par = new PlayerAnimationRuntime();
        self.par.set_cardinal(Cardinal.South);
        create_default_player_animation_assets().apply_to_par(self.par);
        self.par.set_animation(AnimationName.Idle);
        self.par_offset = fiddle_deserialize_vec2(fiddle_get("player").par.offset);
        self.default_par_offset = fiddle_deserialize_vec2(fiddle_get("player").par.offset);
        self.shadow = self.create_renderable(spr_npc_shadow);
        // The mount of a rider, in the layers obj_ari draws it in (mistrimulti_peer_mount). Their frame is the rider's game's, so
        // they do not run on by themselves.
        self.mount_main = self.create_renderable();
        self.mount_cosmetics = self.create_renderable();
        self.mount_top = self.create_renderable();
        self.mount_top_cosmetics = self.create_renderable();
        self.mount_main.speed = 0;
        self.mount_cosmetics.speed = 0;
        self.mount_top.speed = 0;
        self.mount_top_cosmetics.speed = 0;
        self.remote_mounted = false;
        self.draw_count = 0;
        self.opacity_min = 1;
        self.opacity_max = 1;
        self.applied_look = create_default_player_animation_assets().serialize();
        self.remote_modifier = -1;
        self.remote_swing = 0;
        self.remote_frozen = false;
        self.remote_hold = false;
    },
    step: function() {
        try {
        if (point_distance(self.x, self.y, self.target_x, self.target_y) > 96) {
            self.x = self.target_x;
            self.y = self.target_y;
        } else {
            self.x = lerp(self.x, self.target_x, 0.35);
            self.y = lerp(self.y, self.target_y, 0.35);
        }
        self.depth = get_instance_depth(self.y);
        // Its game stopped the animation (a menu, a window without focus, a tool charge): one frame, not a walk on the spot.
        if (self.remote_frozen) self.par.animate(0); else self.par.animate();
        self.shadow.x = self.x;
        self.shadow.y = self.y;
        self.shadow.depth = self.depth + 1;
        if (self.remote_mounted) mistrimulti_peer_mount_place(self, false);
        } catch (e) { mmapi_warn_rate_limited("mistrimulti_ghost_step", "mistrimulti", "Other player's character (step) failed: " + string(e)); }
    },
    draw: function(draw_x, draw_y, frame_alpha) {
        try {
        // frame_alpha controls interpolation; par.alpha is the other game's (1 unless it blinks or hides its player).
        if (global[$ "__mistrimulti_debug_on"] == true) {
            self.draw_count++;
            self.opacity_min = min(self.opacity_min, self.par.alpha);
            self.opacity_max = max(self.opacity_max, self.par.alpha);
        }
        self.par.draw(draw_x + self.par_offset.x, draw_y + self.par_offset.y + self.z);
        } catch (e) { mmapi_warn_rate_limited("mistrimulti_ghost_draw", "mistrimulti", "Other player's character (draw) failed: " + string(e)); }
    },
    cleanup: function() {
        try { mistrimulti_trace("ghost", "cleanup " + string(self.id), 200); } catch (e) {}
        try { ds_priority_destroy(self.par.priority); }
        catch (e) { mmapi_warn_rate_limited("mistrimulti_ghost_cleanup", "mistrimulti", "Other player's character (cleanup) failed: " + string(e)); }
    },
});

function mistrimulti_hide_peer(id) {
    var r = __mistrimulti_runtime();
    var p = r.peers[id];
    if (!is_struct(p)) return;
    var ghost = p[$ "ghost"];
    if (ghost != undefined && instance_exists(ghost)) {
        mistrimulti_trace("ghost", "hide player " + string(id) + " instance " + string(ghost), 200);
        instance_destroy(ghost);
    }
    p.ghost = undefined;
}

function mistrimulti_remove_ghosts() {
    for (var i = 0; i < 8; i++) mistrimulti_hide_peer(i);
}

function mistrimulti_update_peer(id) {
    var r = __mistrimulti_runtime();
    var p = r.peers[id];
    if (p.room != mistrimulti_room_key()) { mistrimulti_hide_peer(id); return; }
    var ghost = p[$ "ghost"];
    if (ghost == undefined || !instance_exists(ghost)) {
        // Dynamically registered objects are not compile-time asset identifiers.
        var kind = global.__mistrimulti_peer_object;
        if (kind == undefined) kind = try_string_to_asset("obj_mistrimulti_peer");
        if (kind == undefined) {
            mmapi_warn_rate_limited("mistrimulti_object", "mistrimulti", "Remote character object is unavailable.");
            return;
        }
        mistrimulti_trace("ghost", "create player " + string(id) + " at " + string(p.x) + "," + string(p.y) + " room " + string(p.room), 200);
        ghost = instance_create_depth(p.x, p.y, get_instance_depth(p.y), kind);
        mistrimulti_trace("ghost", "created instance " + string(ghost), 200);
        p.ghost = ghost;
        if (is_struct(p[$ "look"])) mistrimulti_apply_peer_look(ghost, p.look);
    }
    ghost.target_x = p.x;
    ghost.target_y = p.y;
    ghost.z = is_real(p[$ "z"]) ? clamp(p.z, -256, 256) : 0;
    if (ghost.par.cardinal != p.c) ghost.par.set_cardinal(p.c);
    // A base animation that is really a modifier (or the reverse) would land on the other slot and be set again, from frame
    // 0, on every update: only a genuine base animation goes to the base slot and only a genuine modifier to the modifier slot.
    var modifiers = PLAYER_ANIMATION_DATABASE.modifiers;
    if (ghost.par.base_animation() != p.ba && modifiers[p.ba] == undefined) ghost.par.set_animation(p.ba);
    var modifier = is_real(p[$ "ma"]) && p.ma >= 0 && p.ma < AnimationName.LEN && modifiers[p.ma] != undefined ? p.ma : -1;
    // mn counts the sender's swings: two identical swings in a row send the same ma in every frame this game reads (the pause
    // between them is shorter than a frame), so a new count restarts the swing.
    var swing = is_real(p[$ "mn"]) ? p.mn : 0;
    if (ghost.remote_modifier != modifier || (modifier != -1 && ghost[$ "remote_swing"] != swing)) {
        ghost.par.unset_all_modifiers();
        if (modifier != -1) ghost.par.set_animation(modifier);
        ghost.remote_modifier = modifier;
    }
    ghost.remote_swing = swing;
    ghost.remote_frozen = p[$ "fz"] == 1;
    // Its game keeps the last frame (the cast rod, fainting): here too, instead of casting or fainting over and over.
    var hold = p[$ "bh"] == 1;
    if ((ghost[$ "remote_hold"] ?? false) != hold) {
        if (hold) ghost.par.set_base_hold_on_last_frame(); else ghost.par.set_base_loop();
        ghost.remote_hold = hold;
    }
    // As visible as its own game draws it: blinking after a hit, gone in the teleport and at its end of day.
    var alpha = is_real(p[$ "al"]) ? clamp(p.al, 0, 1) : 1;
    ghost.par.alpha = alpha;
    ghost.shadow.alpha = alpha;
    try { mistrimulti_peer_held(ghost, p[$ "hs"]); }
    catch (e) { mmapi_warn_rate_limited("mistrimulti_ghost_held", "mistrimulti", "Other player's held item failed: " + string(e)); }
    try { mistrimulti_peer_mount(ghost, p[$ "mt"]); }
    catch (e) { mmapi_warn_rate_limited("mistrimulti_ghost_mount", "mistrimulti", "Other player's mount failed: " + string(e)); }
    var attachment = p[$ "att"];
    if (mistrimulti_attachment_known(attachment)) {
        ghost.par.set_attachment(attachment);
    } else { ghost.par.remove_attachment(); }
}

// What the other player holds in its hands (an item over its head, the seed bag, bait), drawn in the HeldItem slot as its own game
// does. Only one of the game's sprites ("spr_..."), with numbers a sprite could have.
function mistrimulti_peer_held(ghost, hs) {
    var key = is_array(hs) ? json_stringify(hs) : "";
    if ((ghost[$ "remote_held"] ?? "") == key) return;
    ghost.remote_held = key;
    ghost.par.remove_held_sprite();
    if (!is_array(hs) || array_length(hs) != 6 || !is_string(hs[0]) || string_length(hs[0]) > 64 || string_copy(hs[0], 1, 4) != "spr_") return;
    for (var i = 1; i < 6; i++) {
        if (!is_real(hs[i]) || abs(hs[i]) > 1024) return;
    }
    var sprite = try_string_to_asset(hs[0]);
    if (sprite != undefined) ghost.par.set_held_sprite(sprite, hs[1], hs[2], hs[3], hs[4], hs[5] == 1);
}

// The mount the other player rides, drawn as its own game draws it (obj_ari mount_per_frame): the main sprite and the cosmetics
// behind the rider, the top sprite and its cosmetics in front, the main and top sprites coloured by the variant's LUT; the rider
// raised onto its back and the mount's shadow. mt: [base, base cosmetic, top, top cosmetic, LUT, LUT column, frame, shadow,
// rider x, rider y], sprites by name ("" for none). Anything else: no mount.
function mistrimulti_peer_mount(ghost, mt) {
    var ok = is_array(mt) && array_length(mt) == 10;
    for (var i = 0; ok && i < 10; i++) {
        ok = (i < 5 || i == 7) ? is_string(mt[i]) && string_length(mt[i]) <= 64 && (mt[i] == "" || string_copy(mt[i], 1, 4) == "spr_")
            : is_real(mt[i]) && abs(mt[i]) <= 1024;
    }
    if (!ok && ghost[$ "remote_mounted"] != true) return;
    var layers = [ghost.mount_main, ghost.mount_cosmetics, ghost.mount_top, ghost.mount_top_cosmetics];
    if (!ok) {
        for (var j = 0; j < 4; j++) layers[j].animation = undefined;
        ghost.par_offset.x = ghost.default_par_offset.x;
        ghost.par_offset.y = ghost.default_par_offset.y;
        ghost.shadow.animation = spr_npc_shadow;
        ghost.remote_mounted = false;
        return;
    }
    var lut = mt[4] == "" ? undefined : try_string_to_asset(mt[4]);
    var uvs = lut == undefined ? undefined : sprite_get_uvs(lut, 0);
    var subs = [65, 64, -64, -65];
    for (var k = 0; k < 4; k++) {
        var layer = layers[k];
        layer.animation = mt[k] == "" ? undefined : try_string_to_asset(mt[k]);
        layer.animation_frame = mt[6];
        layer.x_scale = ghost.par.cardinal == Cardinal.West ? -1 : 1;
        layer.depth_sub_offset = subs[k];
        if (k == 1 || k == 3) continue;
        if (lut != undefined) {
            layer.set_lut(lut, 0);
            layer.set_draw_kind(DrawKind.Animal, uvs[0], uvs[1], mt[5]);
            layer.alpha = 0.0;
        } else {
            layer.draw_kind = DrawKind.Normal;
            layer.alpha = 1.0;
        }
    }
    var shadow = mt[7] == "" ? undefined : try_string_to_asset(mt[7]);
    ghost.shadow.animation = shadow ?? spr_npc_shadow;
    ghost.par_offset.x = ghost.default_par_offset.x + mt[8];
    ghost.par_offset.y = ghost.default_par_offset.y + mt[9];
    // A mount that just appeared starts where its rider is, not where the layers were last drawn.
    mistrimulti_peer_mount_place(ghost, !ghost.remote_mounted);
    ghost.remote_mounted = true;
}

// The mount's layers follow the ghost (which moves smoothly every step) as obj_ari's follow the player.
function mistrimulti_peer_mount_place(ghost, teleport) {
    var layers = [ghost.mount_main, ghost.mount_cosmetics, ghost.mount_top, ghost.mount_top_cosmetics];
    for (var i = 0; i < 4; i++) {
        var layer = layers[i];
        layer.x = ghost.x;
        layer.y = ghost.y + ghost.z;
        layer.depth = ghost.depth;
        if (teleport) layer.teleport();
    }
}

// A tool name another player sent. Up to 1.0.8 the game keeps a table of tools (`player_attachments`); 1.0.9 removed it and
// looks a tool up natively when it draws (`tool_get`), skipping names it does not know. So: the table when it exists, else
// any short name.
// The tool the local player holds, as sent to the others: up to 1.0.8 `par.attachment` is `{ name, sprites }`, from 1.0.9 it is
// the name itself. -1 for none.
function mistrimulti_attachment_name(attachment) {
    if (is_string(attachment)) return attachment;
    if (is_struct(attachment) && is_string(attachment[$ "name"])) return attachment.name;
    return -1;
}

function mistrimulti_attachment_known(attachment) {
    if (!is_string(attachment) || attachment == "" || string_length(attachment) > 64) return false;
    var table = PLAYER_ANIMATION_DATABASE[$ "player_attachments"];
    if (table == undefined) return true;
    return table.get(attachment) != undefined;
}

function mistrimulti_apply_peer_look(ghost, look) {
    // Clear previous cosmetic slots, including accessories absent from the new outfit.
    for (var i = 0; i < array_length(ghost.applied_look.assets); i++) {
        ghost.par.remove_asset(ghost.applied_look.assets[i].name);
    }
    player_animation_assets_deserialize(look).apply_to_par(ghost.par);
    ghost.applied_look = look;
}
