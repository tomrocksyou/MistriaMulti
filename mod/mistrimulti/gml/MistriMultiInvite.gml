// Steam invites

#macro MISTRIMULTI_INVITE_ROW 23
#macro MISTRIMULTI_INVITE_VIEW 142
#macro MISTRIMULTI_STEAM_IP "127.77.0.1"

function mistrimulti_invite_request(text) {
    var dir = mistrimulti_menu_dir();
    if (file_exists(dir + "/invite.txt")) file_delete(dir + "/invite.txt");
    save_text_file(dir + "/invite.tmp", text);
    file_rename(dir + "/invite.tmp", dir + "/invite.txt");
}

// Hosting: pick a friend

function mistrimulti_invite_open() {
    try {
        var f = mistrimulti_menu_popup_gone();
        if (f == undefined) return;
        var path = mistrimulti_menu_dir() + "/friends.json";
        if (file_exists(path)) file_delete(path);
        f.friends = [];
        f.friends_wait = 120;
        f.note = "";
        f.stage = "invite_wait";
        mistrimulti_invite_request("0");
    } catch (e) { mmapi_log_error("mistrimulti", "The list of friends could not be asked for: " + string(e)); mistrimulti_menu_show_later("hosting", false); }
}

function mistrimulti_invite_friends(raw) {
    var out = [];
    if (!is_struct(raw) || raw[$ "v"] != 1 || !is_array(raw[$ "friends"])) return out;
    for (var i = 0; i < array_length(raw.friends) && i < 60; i++) {
        var p = raw.friends[i];
        if (!is_struct(p) || !mistrimulti_menu_valid_steam(p[$ "id"]) || !is_real(p[$ "s"])) continue;
        array_push(out, { id: p.id, state: p.s, name: mistrimulti_invite_name(p[$ "name"]) });
    }
    return out;
}

function mistrimulti_invite_name(name) {
    if (!is_string(name) || name == "") return "Steam friend";
    return string_length(name) > 31 ? string_copy(name, 1, 31) : name;
}

// True while the invite screens need no other work
function mistrimulti_invite_flow_tick(f) {
    if (f.stage == "invite" && f.popup != undefined && f.popup[$ "close_requested"] == true) {
        f.popup = undefined;
        mistrimulti_menu_show_later("hosting", false);
        return true;
    }
    if (f.stage == "invite" && f.popup != undefined && array_length(f.rows) > 0) mistrimulti_invite_clip(f);
    if (f.stage != "invite_wait") return false;
    var path = mistrimulti_menu_dir() + "/friends.json";
    f.friends_wait--;
    if (file_exists(path)) {
        f.friends = mistrimulti_invite_friends(try_read_json_file(path));
        file_delete(path);
    } else if (f.friends_wait > 0) return true;
    if (array_length(f.friends) == 0) f.note = f.friends_wait > 0 ? "No Steam friends found" : "Steam did not answer";
    mistrimulti_menu_ui("invite");
    return true;
}

function mistrimulti_menu_ui_invite() {
    var f = __mistrimulti_menu().flow;
    f.stage = "invite";
    f.rows = [];
    var count = array_length(f.friends);
    if (count == 0) {
        var mcp = new MultipleChoicePopup(mistrimulti_menu_t(f.note));
        f.popup = mcp.popup;
        mcp.option(mistrimulti_menu_t("Back"), mistrimulti_invite_back, []);
        return;
    }
    var width = 200;
    for (var i = 0; i < count; i++) width = max(width, ANCHOR.width_for_text_container(f.friends[i].name + "  in this game", 50));
    width = min(width, 380);
    var full = count * (MISTRIMULTI_INVITE_ROW - 1);
    var view = min(full, MISTRIMULTI_INVITE_VIEW);
    var popup = popup_creator(mistrimulti_menu_t("Invite a Steam friend"));
    f.popup = popup;
    popup.backplate.set_width(width);
    popup.backplate.set_height(view + 72);
    popup.header.set_width(width - 30);
    var root = ANCHOR.positional(popup.backplate)
        .set_size(width - 20, view)
        .set_align(Align.Center, Align.TopIn)
        .set_xy(full > view ? 0 : 8, 34);
    var scroller = create_scroller(root);
    scroller.outline.enable();
    scroller.subscribe_to_pilot(popup.pilot);
    f.scroller = scroller;
    for (var j = 0; j < count; j++) {
        var row = scroller.new_element(MISTRIMULTI_INVITE_ROW)
            .add_text_label(ANCHOR.wrap_for_local(f.friends[j].name))
            .set_tap_callback(mistrimulti_invite_pick, [j]);
        row.add_to_pilot(popup.pilot, true);
        row.text_label.set_align(Align.LeftIn, Align.Middle).set_x(7);
        var state = ANCHOR.text(row)
            .set_align(Align.RightIn, Align.Middle)
            .set_x(-7)
            .set_lut(COMMON_LUT)
            .set_key(ANCHOR.wrap_for_local(mistrimulti_invite_state(f, j)));
        array_push(f.rows, { node: row, state: state, top: 0, bottom: 0 });
    }
    popup.create_button(mistrimulti_menu_t("Back"), mistrimulti_invite_back, []);
    popup.spawn();
}

// Friends in the game come first; when nobody is online, the player is offline too and Steam knows nothing
function mistrimulti_invite_state(f, index) {
    var p = f.friends[index];
    if (p.state == 2) return "in this game";
    if (p.state == 1) return "online";
    return f.friends[0].state != 0 ? "offline" : " ";
}

// The hidden part of a row must not take clicks: the Back button lies under it
function mistrimulti_invite_clip(f) {
    var y0 = f.scroller.root.get_y();
    for (var i = 0; i < array_length(f.rows); i++) {
        var r = f.rows[i];
        var from = r.node.get_y() + y0;
        var top = clamp(-from, 0, MISTRIMULTI_INVITE_ROW);
        var bottom = clamp(from + MISTRIMULTI_INVITE_ROW - f.scroller.view_height, 0, MISTRIMULTI_INVITE_ROW);
        if (top == r.top && bottom == r.bottom) continue;
        r.top = top;
        r.bottom = bottom;
        r.node.set_bbox_offset(0, top, 0, -max(1, bottom));
    }
}

function mistrimulti_invite_back() {
    if (mistrimulti_menu_popup_gone() == undefined) return;
    mistrimulti_menu_show_later("hosting", false);
}

function mistrimulti_invite_pick(index) {
    try {
        var f = __mistrimulti_menu().flow;
        if (f == undefined || f.stage != "invite" || index < 0 || index >= array_length(f.rows)) return;
        if (file_exists(mistrimulti_menu_dir() + "/invite.txt")) return; // the last pick is not read yet: tap again
        mistrimulti_invite_request(f.friends[index].id);
        f.rows[index].state.set_key(ANCHOR.wrap_for_local("invited"));
        mistrimulti_menu_log("invited a Steam friend");
    } catch (e) { mmapi_log_error("mistrimulti", "The invite could not be sent: " + string(e)); }
}

// The button with Steam's mark, drawn from small bars

function mistrimulti_invite_icon(button) {
    static BARS = [
        [4, 0, 5, 0], [2, 1, 9, 0], [1, 2, 11, 0], [1, 3, 11, 0], [0, 4, 13, 0], [0, 5, 13, 0], [0, 6, 13, 0], [0, 7, 13, 0], [0, 8, 13, 0],
        [1, 9, 11, 0], [1, 10, 11, 0], [2, 11, 9, 0], [4, 12, 5, 0],
        [7, 2, 3, 1], [6, 3, 2, 1], [9, 3, 2, 1], [6, 4, 1, 1], [10, 4, 1, 1], [6, 5, 2, 1], [9, 5, 2, 1], [0, 6, 2, 1], [5, 6, 5, 1],
        [0, 7, 7, 1], [2, 8, 2, 1], [5, 8, 2, 1], [3, 9, 4, 1],
    ];
    try {
        var dark = make_color_rgb(23, 40, 70);
        var light = make_color_rgb(255, 255, 255);
        button.set_width(button.get_width() + 14);
        button.text_label.add_x(7);
        var top = floor((button.get_height() - 13) / 2) - 1;
        for (var i = 0; i < array_length(BARS); i++) {
            var b = BARS[i];
            ANCHOR.nine_slice(button)
                .set_sprite(spr_pixel)
                .set_align(Align.LeftIn, Align.TopIn)
                .set_xy(6 + b[0], top + b[1])
                .set_size(b[2], 1)
                .set_color(b[3] == 1 ? light : dark);
        }
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_invite_icon", "mistrimulti", "The Steam mark could not be drawn: " + string(e));
    }
}

// Invited: the Steam program writes down whose invite the player accepted

function mistrimulti_invite_read(m) {
    var path = mistrimulti_menu_dir() + "/invited.json";
    if (!file_exists(path)) return;
    var raw = try_read_json_file(path);
    file_delete(path);
    if (!is_struct(raw) || raw[$ "v"] != 1 || !is_string(raw[$ "id"]) || !is_real(raw[$ "flags"])) return;
    m.invited = { id: mistrimulti_menu_valid_steam(raw.id) ? raw.id : "", flags: floor(raw.flags), name: mistrimulti_invite_name(raw[$ "name"]),
        at: get_timer(), told: false };
    mistrimulti_menu_log(m.invited.id == "" ? "a Steam invite was accepted, but that game is closed" : "a Steam invite was accepted");
}

function mistrimulti_invite_tick(m) {
    if (m.frames mod 10 != 5) return;
    mistrimulti_invite_read(m);
    var inv = m[$ "invited"];
    if (inv == undefined) return;
    var now = get_timer();
    if (now - inv.at > 600000000) { m.invited = undefined; return; }
    if (!instance_exists(Setup) || instance_exists(obj_ari)) {
        var rt = __mistrimulti_runtime();
        if (rt.enabled == true && rt.mode == "join" && inv.id != "" && m[$ "joined_steam"] == inv.id) { m.invited = undefined; return; }
        if (inv.told || !instance_exists(obj_ari)) return;
        inv.told = true;
        if (inv.id == "") m.invited = undefined;
        create_notification(ANCHOR.wrap_for_local(inv.id == "" ? "That Steam invite is no longer open."
            : "Steam invite from " + inv.name + ": save and go to the title screen to join."));
        return;
    }
    var s = __mistrimulti_savespace();
    if (!is_struct(s[$ "title_menu"]) || s[$ "later"] != undefined || LOAD_SEQUENCE.is_active()) return;
    if (m.flow != undefined) {
        if (m.flow.stage == "wait_join" || m.flow.stage == "entering") return;
        if (m.flow.role == "host" && mistrimulti_menu_session_running(m.flow)) return;
        mistrimulti_menu_reset(mistrimulti_menu_session_running(m.flow));
        return;
    }
    if (s.choose_popup != undefined && s.choose_popup[$ "close_requested"] != true) {
        mistrimulti_menu_close_popup(s.choose_popup);
        s.choose_popup = undefined;
        s.choosing = false;
        return;
    }
    if (ANCHOR.popup_is_open() || array_length(m.outbox) > 0) return;
    if (now - inv.at < 15000000 && (!m.alive || m.status.session != "none")) return;
    m.invited = undefined;
    if (inv.id == "") {
        mistrimulti_savespace_popup(mistrimulti_menu_t("Steam invite"), mistrimulti_menu_t("That game is not open any more. Ask your friend to invite you again."));
        return;
    }
    if (!mistrimulti_game_supported()) { mistrimulti_savespace_popup("mistrimulti/offline_title", "mistrimulti/offline_version_body"); return; }
    mistrimulti_menu_begin("new", undefined, { ip: MISTRIMULTI_STEAM_IP, port: 7777, flags: inv.flags, name: inv.name, steam: inv.id });
}
