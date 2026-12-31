// Host and join menu

function __mistrimulti_menu() {
    if (global[$ "__mistrimulti_menu"] == undefined) {
        global.__mistrimulti_menu = {
            frames: 0, seq: 0, status: undefined, hb: -1, hb_at: 0, alive: false, why: "", logged_why: "",
            texts: {}, text_n: 0, flow: undefined, warned: false, outbox: [],
            published: "", publish_at: 0, save_tried: false, save_next: 0, save_since: 0, save_told: false, invited: undefined, joined_steam: "",
        };
    }
    return global.__mistrimulti_menu;
}

// The launcher's status file

function mistrimulti_menu_dir() { return mistrimulti_data_dir() + "/menu"; }

function mistrimulti_menu_valid_ip(text) {
    if (!is_string(text) || string_length(text) < 7 || string_length(text) > 15) return false;
    var parts = 1;
    var digits = 0;
    var value = 0;
    for (var i = 1; i <= string_length(text); i++) {
        var c = ord(string_char_at(text, i));
        if (c == 46) {
            if (digits == 0) return false;
            parts++;
            digits = 0;
            value = 0;
        } else if (c >= 48 && c <= 57) {
            digits++;
            value = value * 10 + (c - 48);
            if (digits > 3 || value > 255) return false;
        } else return false;
    }
    return parts == 4 && digits > 0;
}

function mistrimulti_menu_plain_ip(text) {
    var out = "";
    var value = 0;
    for (var i = 1; i <= string_length(text); i++) {
        var c = ord(string_char_at(text, i));
        if (c == 46) { out += string(value) + "."; value = 0; }
        else value = value * 10 + (c - 48);
    }
    return out + string(value);
}

function mistrimulti_menu_valid_room(text) {
    if (!is_string(text) || string_length(text) != 8) return false;
    for (var i = 1; i <= 8; i++) {
        var c = ord(string_lower(string_char_at(text, i)));
        if (!((c >= 48 && c <= 57) || (c >= 97 && c <= 102))) return false;
    }
    return true;
}

function mistrimulti_menu_valid_steam(text) {
    if (!is_string(text) || string_length(text) != 17) return false;
    for (var i = 1; i <= 17; i++) {
        var c = ord(string_char_at(text, i));
        if (c < 48 || c > 57) return false;
    }
    return true;
}

function mistrimulti_menu_valid_password(text) {
    if (!is_string(text) || string_length(text) < 1 || string_length(text) > 64) return false;
    for (var i = 1; i <= string_length(text); i++) {
        var c = ord(string_char_at(text, i));
        if (c < 33 || c > 126) return false;
    }
    return true;
}

function mistrimulti_menu_clean(raw) {
    if (!is_struct(raw) || raw[$ "v"] != 1) return undefined;
    if (!is_real(raw[$ "hb"]) || !is_real(raw[$ "seq"]) || !is_string(raw[$ "state"]) || !is_real(raw[$ "err"])) return undefined;
    var st = {
        hb: raw.hb, seq: raw.seq, state: raw.state, err: raw.err, session: "none", helper: raw[$ "helper"] == 1,
        scan: is_real(raw[$ "scan"]) ? raw.scan : 0, port: is_real(raw[$ "port"]) ? raw.port : 7777, addrs: [], hosts: [],
        hw: is_real(raw[$ "hw"]) ? floor(raw.hw) : 0, hf: is_real(raw[$ "hf"]) ? floor(raw.hf) : 0, dw: is_real(raw[$ "dw"]) ? floor(raw.dw) : 0,
        upd: mistrimulti_update_fields(raw), steam: is_real(raw[$ "steam"]) ? floor(raw.steam) : 0,
    };
    if (is_string(raw[$ "session"])) st.session = raw.session;
    if (is_array(raw[$ "addrs"])) {
        for (var i = 0; i < array_length(raw.addrs) && i < 8; i++) {
            if (mistrimulti_menu_valid_ip(raw.addrs[i])) array_push(st.addrs, raw.addrs[i]);
        }
    }
    if (is_array(raw[$ "hosts"])) {
        for (var j = 0; j < array_length(raw.hosts) && j < 12; j++) {
            var h = raw.hosts[j];
            if (!is_struct(h) || !mistrimulti_menu_valid_ip(h[$ "ip"]) || !is_real(h[$ "port"]) || !is_real(h[$ "flags"])) continue;
            if (h.port < 1 || h.port > 65535) continue;
            var name = is_string(h[$ "name"]) ? h.name : "";
            if (string_length(name) > 31) name = string_copy(name, 1, 31);
            var steam = mistrimulti_menu_valid_steam(h[$ "steam"]) ? h.steam : "";
            array_push(st.hosts, { ip: h.ip, port: floor(h.port), flags: floor(h.flags), name: name, steam: steam });
        }
    }
    return st;
}

function mistrimulti_menu_poll() {
    var m = __mistrimulti_menu();
    var path = mistrimulti_menu_dir() + "/status.json";
    if (!file_exists(path)) {
        m.status = undefined;
        m.alive = false;
        m.why = "the launcher's status file does not exist (" + path + "): the game was not started through the MistriaMulti launcher";
        return;
    }
    var st = mistrimulti_menu_clean(try_read_json_file(path));
    if (st == undefined) {
        if (m.status == undefined) m.why = "the launcher's status file cannot be read (" + path + ")";
        return;
    }
    if (st.hb != m.hb) { m.hb = st.hb; m.hb_at = get_timer(); }
    m.status = st;
    var busy = st.state == "scanning" || st.state == "downloading";
    m.alive = st.state != "stopped" && get_timer() - m.hb_at < (busy ? 40000000 : 4000000);
    m.why = m.alive ? "" : (st.state == "stopped" ? "the launcher has ended" : "the launcher's heartbeat stopped");
}

function mistrimulti_menu_send(cmd, fields) {
    var m = __mistrimulti_menu();
    if (cmd == "host" || cmd == "join") {
        var rt = __mistrimulti_runtime();
        rt.enabled = false;
        rt.initialized = false;
    }
    if (m.seq == 0) m.seq = floor(get_timer() / 1000000) mod 90000 + 1;
    m.seq++;
    var text = "seq=" + string(m.seq) + "\ncmd=" + cmd + "\n";
    if (is_struct(fields)) {
        var names = struct_get_names(fields);
        for (var i = 0; i < array_length(names); i++) text += names[i] + "=" + string(fields[$ names[i]]) + "\n";
    }
    array_push(m.outbox, text);
    mistrimulti_menu_flush();
    return m.seq;
}

function mistrimulti_menu_flush() {
    var m = __mistrimulti_menu();
    if (array_length(m.outbox) == 0) return;
    var dir = mistrimulti_menu_dir();
    if (file_exists(dir + "/cmd.txt")) return;
    var text = m.outbox[0];
    array_delete(m.outbox, 0, 1);
    try {
        save_text_file(dir + "/cmd.tmp", text);
        file_rename(dir + "/cmd.tmp", dir + "/cmd.txt");
    } catch (e) {
        mmapi_log_error("mistrimulti", "Menu: could not write a command for the launcher: " + string(e));
        throw e;
    }
}

// Words

function mistrimulti_menu_error_text(code) {
    switch (code) {
        case 1: return "The MistriaMulti network helper program is missing. Run the MistriaMulti installer again.";
        case 2: return "The network helper could not start. Another program (or a second copy of the game) may be using the multiplayer port. Close it and try again. Details: helper.log in the MistriaMulti data folder.";
        case 3: return "That address or setting is not valid. An address looks like 100.101.102.103.";
        case 4: return "The host did not answer. Check the address, that the host is playing and chose Host a game, and that you are on the same network or on Tailscale. On the host, Windows Firewall must allow mistrimulti-helper. If your host uses a room code, ask for it.";
        case 8: return "The MistriaMulti launcher did not answer, so hosting did not start. Close the game and start it again from Steam, then choose Host a game again. If it keeps happening, Windows Firewall or an antivirus may be blocking mistrimulti-launcher or mistrimulti-helper.";
        case 9: return "The MistriaMulti launcher on this computer stopped answering. Close the game and start it again from Steam, then choose Join a game again. If it keeps happening, Windows Firewall or an antivirus may be blocking mistrimulti-launcher or mistrimulti-helper.";
        case 5: return "That password cannot be used. It must be 1 to 64 letters, digits or punctuation marks, without spaces.";
        case 6: return "MistriaMulti could not write its settings file.";
        case 7: return "Searching for hosts is not available on this computer. Choose Type an address instead.";
        case 10: return "Steam did not answer. Check that Steam is open and online, then try again.";
        case 11: return "Joining through Steam could not start, because another copy of the game or of MistriaMulti is still running. Close it and try again.";
        case 12: return "Your friend did not answer through Steam. Check that they are still hosting, and that you are friends on Steam.";
        case 21: return "Wrong password. Ask your host for the password and try again.";
        case 22: return "The host has blocked this computer.";
        case 23: return "The host's game is full. If you were just in it, wait a few seconds and try again.";
        case 24: return "The host's key store is full. The host can close the game and delete trust_keys.txt in mod_data/mistrimulti; friends keep their characters.";
        case 26: return "This host needs a password. Type it in.";
        case 41: return "Could not reach the host's world download. The host's firewall may block port 7775.";
        case 42: return "The host has no saved world yet. Ask the host to sleep in bed once (this saves the game), then try again.";
        case 43: return "The host sent a world that could not be understood. Try again.";
        case 44: return "The downloaded world was damaged on the way. Try again.";
        case 45: return "The downloaded world could not be saved on this computer. The disk may be full.";
        case 46: return "There is not enough memory to download the world.";
        case 47: return "The host refused to send the world. Join again; if it keeps happening, both players should update MistriaMulti.";
        case 48: return "The host has started a new world but has not saved it yet. Ask them to sleep or save once, then press Join again.";
        case 49: return "The host is playing a different world than the one that was downloaded (it started another world meanwhile). Press Try again to download the host's world again.";
    }
    return "Something went wrong (code " + string(code) + "). Try again.";
}

function mistrimulti_menu_unavailable() {
    var m = __mistrimulti_menu();
    if (m.status == undefined) return "MistriaMulti is not running. Close the game, run Install-Mod.bat again (Linux: install.sh), then start the game from Steam.";
    if (!m.alive) return "The MistriaMulti launcher stopped answering. Close the game and start it again from Steam.";
    if (!m.status.helper) return mistrimulti_menu_error_text(1);
    return "";
}

function mistrimulti_menu_t(text) {
    var m = __mistrimulti_menu();
    m.text_n++;
    var key = "mistrimulti/t/" + string(m.text_n);
    m.texts[$ key] = text;
    if (m.text_n > 80) struct_remove(m.texts, "mistrimulti/t/" + string(m.text_n - 80));
    return key;
}

function mistrimulti_menu_text_for_key(key) {
    var m = __mistrimulti_menu();
    return m.texts[$ key];
}

// The flow

function mistrimulti_menu_log(text) {
    try { mmapi_log_info("mistrimulti", "Menu: " + text); mmapi_log_flush("mistrimulti"); } catch (e) {}
}

function mistrimulti_menu_close_popup(popup) {
    if (popup == undefined || popup[$ "close_requested"] == true) return;
    try { popup.close(); } catch (e) { mmapi_log_error("mistrimulti", "Menu: closing a popup failed: " + string(e)); }
}

function mistrimulti_menu_flow_alive() {
    var f = __mistrimulti_menu().flow;
    if (f == undefined) return false;
    if (f.next != "" || f.pause > 0 || f.stage == "input" || f.stage == "invite_wait") return true;
    if (f.popup != undefined && f.popup[$ "close_requested"] != true) return true;
    if (f.input != undefined && f.input[$ "close_requested"] != true) return true;
    return false;
}

function mistrimulti_menu_reset(stop) {
    var m = __mistrimulti_menu();
    var f = m.flow;
    m.flow = undefined;
    __mistrimulti_savespace().choosing = false;
    if (f != undefined) {
        mistrimulti_menu_close_popup(f.popup);
        mistrimulti_menu_close_popup(f.input);
    }
    if (stop) {
        try { mistrimulti_menu_send("stop", undefined); } catch (e) { mmapi_log_error("mistrimulti", "Menu: stop command failed: " + string(e)); }
    }
}

// invite: the friend's game to join at once
function mistrimulti_menu_begin(kind, arg, invite = undefined) {
    var m = __mistrimulti_menu();
    if (m.flow != undefined) mistrimulti_menu_reset(true);
    mistrimulti_menu_poll();
    var why = mistrimulti_menu_unavailable();
    if (why != "") {
        mistrimulti_menu_log("Multiplayer unavailable: " + why + " [" + m.why + "]");
        mistrimulti_savespace_popup(mistrimulti_menu_t("Multiplayer is offline"), mistrimulti_menu_t(why));
        return;
    }
    m.flow = {
        kind: kind, arg: arg, role: "", stage: "", next: "", next_arg: "", pause: 0, since: get_timer(), seq: 0, popup: undefined,
        input: undefined, input_kind: "", input_got: false, input_closed: 0, hosts: [], pass: "", room: "", ip: "", typed: false, port: 7777, steam: "", friend_name: "",
        scan_before: 0, wait_text: "", err: 0, note: "", idle: 0, slot_tries: 0, friends: [], friends_wait: 0, rows: [], scroller: undefined,
    };
    __mistrimulti_savespace().choosing = true;
    if (invite != undefined) {
        m.flow.role = "join";
        m.flow.hosts = [invite];
        mistrimulti_menu_pick_host(0);
        return;
    }
    mistrimulti_menu_ui("choose");
}

function mistrimulti_menu_ui(name) {
    var m = __mistrimulti_menu();
    var f = m.flow;
    if (f == undefined) return;
    f.next = "";
    try {
        switch (name) {
            case "choose": mistrimulti_menu_ui_choose(); break;
            case "host": mistrimulti_menu_ui_host(); break;
            case "wait": mistrimulti_menu_ui_wait(); break;
            case "hosting": mistrimulti_menu_ui_hosting(); break;
            case "invite": mistrimulti_menu_ui_invite(); break;
            case "list": mistrimulti_menu_ui_list(); break;
            case "error": mistrimulti_menu_ui_error(); break;
            case "input": mistrimulti_menu_ui_input(); break;
            case "play": mistrimulti_menu_play(); break;
        }
    } catch (e) {
        mmapi_log_error("mistrimulti", "Menu screen " + name + " failed: " + string(e));
        mistrimulti_menu_reset(true);
    }
}

function mistrimulti_menu_show_later(name, close_old) {
    var f = __mistrimulti_menu().flow;
    if (f == undefined) return;
    if (close_old && f.popup != undefined) { mistrimulti_menu_close_popup(f.popup); f.popup = undefined; }
    f.next = name;
    f.pause = 12;
}

function mistrimulti_menu_ui_choose() {
    var f = __mistrimulti_menu().flow;
    f.stage = "choose";
    var mcp = new MultipleChoicePopup(mistrimulti_menu_t("Multiplayer"));
    f.popup = mcp.popup;
    mcp.option(mistrimulti_menu_t("Host a game"), mistrimulti_menu_pick, ["host"]);
    mcp.option(mistrimulti_menu_t("Join a game"), mistrimulti_menu_pick, ["join"]);
    mcp.option(mistrimulti_menu_t("Cancel"), mistrimulti_menu_cancel, []);
}

function mistrimulti_menu_ui_host() {
    var f = __mistrimulti_menu().flow;
    f.stage = "host";
    var mcp = new MultipleChoicePopup(mistrimulti_menu_t("Host a game"));
    f.popup = mcp.popup;
    mcp.option(mistrimulti_menu_t("Start hosting"), mistrimulti_menu_host_go, []);
    mcp.option(mistrimulti_menu_t(f.pass == "" ? "Set a password (optional)" : "Change the password"), mistrimulti_menu_ask, ["host_pass"]);
    if (f.pass != "") mcp.option(mistrimulti_menu_t("Remove the password"), mistrimulti_menu_remove_pass, []);
    mcp.option(mistrimulti_menu_t("Back"), mistrimulti_menu_back, []);
    mistrimulti_widen_choices(mcp);
}

function mistrimulti_menu_ui_wait() {
    var f = __mistrimulti_menu().flow;
    var popup = popup_creator(mistrimulti_menu_t("Multiplayer"), mistrimulti_menu_t(f.wait_text));
    popup.create_button(mistrimulti_menu_t("Cancel"), mistrimulti_menu_cancel, []);
    f.popup = popup.spawn();
}

function mistrimulti_menu_address_lines(st) {
    var text = "";
    for (var i = 0; i < array_length(st.addrs); i++) {
        var a = st.addrs[i];
        var kind = "This network";
            if (string_copy(a, 1, 4) == "100.") kind = "Tailscale";
        text += (i > 0 ? "\n" : "") + kind + ": " + a;
    }
    if (text == "") text = "(no network address found - is this computer online?)";
    return text;
}

function mistrimulti_menu_space_buttons(popup) {
    try {
        var gap = 8;
        var count = popup.buttons.count();
        if (count < 2) return;
        var total = -gap;
        for (var i = 0; i < count; i++) total += popup.buttons.get(i).get_width() + gap;
        var left = -floor(total / 2);
        for (var j = 0; j < count; j++) {
            var b = popup.buttons.get(j);
            b.set_x(left + floor(b.get_width() / 2));
            left += b.get_width() + gap;
        }
        if (popup.backplate.get_width() >= total + 24) return;
        popup.backplate.set_width(total + 24);
        if (count < 3) return;
        popup.header.set_width(total - 6);
        popup.body.set_width(total + 4);
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_menu_space", "mistrimulti", "Could not space the popup buttons: " + string(e));
    }
}

#macro MISTRIMULTI_FIREWALL_HINT "\n\nIf Windows asks whether mistrimulti-helper may use the network, choose Allow."

function mistrimulti_menu_ui_hosting() {
    var m = __mistrimulti_menu();
    var f = m.flow;
    f.stage = "hosting";
    var body = "Give one of these addresses to your friends:\n" + mistrimulti_menu_address_lines(m.status)
        + "\nThey choose Join a game. Your world is shared as of your last save.";
    var steam = m.status.steam == 2;
    if (steam) {
        body = "Invite a Steam friend, or they choose Join a game and pick your name.\nWithout Steam, they can type one of these addresses:\n"
            + mistrimulti_menu_address_lines(m.status) + "\nYour world is shared as of your last save.";
    }
    var popup = popup_creator(mistrimulti_menu_t("You are hosting"), mistrimulti_menu_t(body));
    popup.create_button(mistrimulti_menu_t("Stop hosting"), mistrimulti_menu_cancel, [], undefined, InputId.MenuBack, false);
    if (steam) mistrimulti_invite_icon(popup.create_button(mistrimulti_menu_t("Invite"), mistrimulti_invite_open, [], undefined, InputId.SecondaryInteract, false));
    popup.create_button(mistrimulti_menu_t("Start playing"), mistrimulti_menu_play, [], undefined, InputId.Interact, false);
    mistrimulti_menu_space_buttons(popup);
    f.popup = popup.spawn();
}

function mistrimulti_menu_host_label(h) {
    var text = h.name == "" ? h.ip : (h.name + "  " + h.ip);
    if (h.steam != "") text = (h.name == "" ? "Steam friend" : h.name) + "  (Steam)";
    if ((h.flags & 2) != 0) text += "  [password]";
    if ((h.flags & 4) != 0 && (h.flags & 8) == 0) text += "  [new world, not saved]";
    return text;
}

function mistrimulti_menu_ui_list() {
    var m = __mistrimulti_menu();
    var f = m.flow;
    f.stage = "list";
    var title = array_length(f.hosts) > 0 ? "Join a game: pick a host" : "Join a game: no host found";
    if (f.note != "") title = f.note;
    var mcp = new MultipleChoicePopup(mistrimulti_menu_t(title));
    f.popup = mcp.popup;
    var labels = [];
    for (var i = 0; i < array_length(f.hosts) && i < 4; i++) {
        array_push(labels, mistrimulti_menu_host_label(f.hosts[i]));
        mcp.option(mistrimulti_menu_t(labels[i]), mistrimulti_menu_pick_host, [i]);
    }
    mcp.option(mistrimulti_menu_t("Type an address"), mistrimulti_menu_ask, ["ip"]);
    mcp.option(mistrimulti_menu_t("Refresh"), mistrimulti_menu_scan, []);
    mcp.option(mistrimulti_menu_t("Cancel"), mistrimulti_menu_cancel, []);
    mistrimulti_widen_choices(mcp, labels);
}

function mistrimulti_menu_ui_error() {
    var f = __mistrimulti_menu().flow;
    f.stage = "error";
    var popup = popup_creator(mistrimulti_menu_t("Multiplayer"), mistrimulti_menu_t(mistrimulti_menu_error_text(f.err)));
    popup.create_button(mistrimulti_menu_t("Close"), mistrimulti_menu_cancel, []);
    popup.create_button(mistrimulti_menu_t("Try again"), mistrimulti_menu_retry, []);
    mistrimulti_menu_space_buttons(popup);
    f.popup = popup.spawn();
}

function mistrimulti_menu_ui_input() {
    var f = __mistrimulti_menu().flow;
    var kind = f.input_kind;
    f.stage = "input";
    f.input_got = false;
    f.input_closed = 0;
    var title = "Type the host's address (like 100.101.102.103)";
    if (kind == "password") title = "Type the host's password";
    if (kind == "host_pass") title = "Choose a password for your game (1 to 64 characters, no spaces)";
    if (kind == "room") title = "Type the room code (8 letters or digits)";
    f.input = text_input_popup(mistrimulti_menu_t(title), kind == "ip" && f.typed ? f.ip : "", 110, mistrimulti_menu_input_done, [kind]);
    try {
        f.input.name_input.set_max_width(110).allow_line_breaks(false);
        if (f.input.buttons.count() == 0) return;
        var back = f.input.create_button(mistrimulti_menu_t("Back"), mistrimulti_menu_input_back, [f.input], undefined, InputId.MenuBack);
        back.glyph_node.board_set("specific_control", undefined);
    } catch (e) {
        mmapi_warn_rate_limited("mistrimulti_menu_input", "mistrimulti", "The text box has no Back button: " + string(e));
    }
}

function mistrimulti_menu_input_back(popup) {
    popup.name_input.set_text("");
}

// Button callbacks
function mistrimulti_menu_popup_gone() {
    var f = __mistrimulti_menu().flow;
    if (f != undefined) f.popup = undefined;
    return f;
}

function mistrimulti_menu_pick(role) {
    try {
        var f = mistrimulti_menu_popup_gone();
        if (f == undefined) return;
        f.role = role;
        if (role == "host") mistrimulti_menu_show_later("host", false);
        else mistrimulti_menu_scan();
    } catch (e) { mmapi_log_error("mistrimulti", "Menu pick failed: " + string(e)); mistrimulti_menu_reset(true); }
}

function mistrimulti_menu_back() {
    try {
        if (mistrimulti_menu_popup_gone() == undefined) return;
        mistrimulti_menu_show_later("choose", false);
    } catch (e) { mistrimulti_menu_reset(true); }
}

function mistrimulti_menu_session_running(f) {
    var m = __mistrimulti_menu();
    if (f != undefined && f.stage != "choose" && f.stage != "host" && f.stage != "list" && f.stage != "input") return true;
    var st = m.status;
    if (st == undefined) return false;
    return st.session != "none" || st.state == "hosting" || st.state == "joining" || st.state == "downloading" || st.state == "ready";
}

function mistrimulti_menu_cancel() {
    var stop = true;
    try {
        var f = mistrimulti_menu_popup_gone();
        stop = mistrimulti_menu_session_running(f);
    } catch (e) { mmapi_log_error("mistrimulti", "Menu cancel failed: " + string(e)); }
    mistrimulti_menu_reset(stop);
}

function mistrimulti_menu_ask(kind) {
    try {
        var f = mistrimulti_menu_popup_gone();
        if (f == undefined) return;
        f.input_kind = kind;
        mistrimulti_menu_show_later("input", false);
    } catch (e) { mistrimulti_menu_reset(true); }
}

function mistrimulti_menu_remove_pass() {
    try {
        var f = mistrimulti_menu_popup_gone();
        if (f == undefined) return;
        f.pass = "";
        mistrimulti_menu_show_later("host", false);
    } catch (e) { mistrimulti_menu_reset(true); }
}

function mistrimulti_menu_wait(text, stage) {
    var f = __mistrimulti_menu().flow;
    f.wait_text = text;
    f.stage = stage;
    f.since = get_timer();
    mistrimulti_menu_show_later("wait", true);
    f.stage = stage;
}

function mistrimulti_menu_host_go() {
    try {
        var f = mistrimulti_menu_popup_gone();
        if (f == undefined) return;
        var fields = {};
        if (f.pass != "") fields.password = f.pass;
        f.seq = mistrimulti_menu_send("host", fields);
        mistrimulti_menu_wait("Starting your game for friends..." + MISTRIMULTI_FIREWALL_HINT, "wait_host");
    } catch (e) { mmapi_log_error("mistrimulti", "Menu host failed: " + string(e)); mistrimulti_menu_reset(true); }
}

function mistrimulti_menu_scan() {
    try {
        var m = __mistrimulti_menu();
        var f = mistrimulti_menu_popup_gone();
        if (f == undefined) return;
        f.scan_before = m.status == undefined ? 0 : m.status.scan;
        f.seq = mistrimulti_menu_send("scan", undefined);
        mistrimulti_menu_wait("Looking for hosts among your Steam friends, on your network and on Tailscale..." + MISTRIMULTI_FIREWALL_HINT, "wait_scan");
    } catch (e) { mmapi_log_error("mistrimulti", "Menu scan failed: " + string(e)); mistrimulti_menu_reset(true); }
}

function mistrimulti_menu_join(ip, port) {
    var f = __mistrimulti_menu().flow;
    f.ip = ip;
    f.port = port;
    f.slot_tries = 0;
    mistrimulti_menu_join_send(f);
    mistrimulti_menu_wait("Connecting to " + (f.steam != "" && f.friend_name != "" ? f.friend_name : ip) + "..." + MISTRIMULTI_FIREWALL_HINT, "wait_join");
}

function mistrimulti_menu_join_send(f) {
    var fields = { host: f.ip, port: string(f.port) };
    if (f.steam != "") fields.steam = f.steam;
    if (f.pass != "") fields.password = f.pass;
    if (f.room != "") fields.room = f.room;
    f.seq = mistrimulti_menu_send("join", fields);
}

function mistrimulti_menu_pick_host(index) {
    try {
        var f = mistrimulti_menu_popup_gone();
        if (f == undefined || index < 0 || index >= array_length(f.hosts)) return;
        var h = f.hosts[index];
        f.ip = h.ip;
        f.typed = false;
        f.port = h.port;
        f.steam = h.steam;
        f.friend_name = h.name;
        f.pass = "";
        f.room = "";
        if ((h.flags & 1) != 0) mistrimulti_menu_ask("room");
        else if ((h.flags & 2) != 0) mistrimulti_menu_ask("password");
        else mistrimulti_menu_join(h.ip, h.port);
    } catch (e) { mmapi_log_error("mistrimulti", "Menu host pick failed: " + string(e)); mistrimulti_menu_reset(true); }
}

function mistrimulti_menu_input_done(text, kind) {
    try {
        var f = __mistrimulti_menu().flow;
        if (f == undefined) return;
        f.input_got = true;
        f.input = undefined;
        if (kind == "ip" || kind == "room") text = string_replace_all(text, " ", "");
        if (kind == "ip") {
            if (!mistrimulti_menu_valid_ip(text)) { f.err = 3; mistrimulti_menu_show_later("error", false); return; }
            text = mistrimulti_menu_plain_ip(text);
            f.ip = text;
            f.typed = true;
            f.port = 7777;
            f.steam = "";
            f.pass = "";
            f.room = "";
            mistrimulti_menu_join(text, 7777);
        } else if (kind == "password") {
            if (!mistrimulti_menu_valid_password(text)) { f.err = 5; mistrimulti_menu_show_later("error", false); return; }
            f.pass = text;
            mistrimulti_menu_join(f.ip, f.port);
        } else if (kind == "room") {
            if (!mistrimulti_menu_valid_room(text)) { f.err = 3; mistrimulti_menu_show_later("error", false); return; }
            f.room = string_lower(text);
            var host_needs_password = false;
            for (var i = 0; i < array_length(f.hosts); i++) if (f.hosts[i].ip == f.ip && (f.hosts[i].flags & 2) != 0) host_needs_password = true;
            if (host_needs_password) mistrimulti_menu_ask("password");
            else mistrimulti_menu_join(f.ip, f.port);
        } else if (kind == "host_pass") {
            if (!mistrimulti_menu_valid_password(text)) { f.err = 5; mistrimulti_menu_show_later("error", false); return; }
            f.pass = text;
            mistrimulti_menu_show_later("host", false);
        }
    } catch (e) { mmapi_log_error("mistrimulti", "Menu input failed: " + string(e)); mistrimulti_menu_reset(true); }
}

function mistrimulti_menu_retry() {
    try {
        var f = mistrimulti_menu_popup_gone();
        if (f == undefined) return;
        if (f.err == 26 || f.err == 21) { f.input_kind = "password"; mistrimulti_menu_show_later("input", false); return; }
        if ((f.err == 48 || f.err == 49 || f.err == 23) && f.role == "join" && mistrimulti_menu_valid_ip(f.ip)) { mistrimulti_menu_join(f.ip, f.port); return; }
        if (f.role == "host") { mistrimulti_menu_show_later("host", false); return; }
        if (f.err == 3 || f.err == 5) { f.input_kind = f.input_kind == "" ? "ip" : f.input_kind; mistrimulti_menu_show_later("input", false); return; }
        if (f.err == 4 && f.typed) { f.input_kind = "ip"; mistrimulti_menu_show_later("input", false); return; }
        mistrimulti_menu_scan();
    } catch (e) { mistrimulti_menu_reset(true); }
}

function mistrimulti_menu_play() {
    try {
        var m = __mistrimulti_menu();
        var f = mistrimulti_menu_popup_gone();
        if (f == undefined) return;
        var kind = f.kind;
        var arg = f.arg;
        m.joined_steam = f.role == "join" ? f.steam : "";
        m.flow = undefined;
        __mistrimulti_savespace().choosing = false;
        mistrimulti_savespace_enter(kind, arg);
    } catch (e) {
        mmapi_log_error("mistrimulti", "Starting the multiplayer world failed: " + string(e));
        mistrimulti_menu_reset(true);
    }
}

// Per-frame work

function mistrimulti_menu_fail(code) {
    var f = __mistrimulti_menu().flow;
    f.err = code;
    mistrimulti_menu_show_later("error", true);
    f.stage = "error_pending";
}

function mistrimulti_menu_tick() {
    var m = __mistrimulti_menu();
    m.frames++;
    var f = m.flow;
    if (array_length(m.outbox) > 0) {
        try { mistrimulti_menu_flush(); }
        catch (e) { mmapi_log_error("mistrimulti", "Menu: a command could not be sent: " + string(e)); }
    }
    if (m.frames mod (f == undefined ? 60 : 10) == 1) mistrimulti_menu_poll();
    try { mistrimulti_menu_world_tick(); }
    catch (e) { mmapi_warn_rate_limited("mistrimulti_menu_world", "mistrimulti", "World note / early save failed: " + string(e)); }
    try { mistrimulti_invite_tick(m); }
    catch (e) { m.invited = undefined; mmapi_log_error("mistrimulti", "The Steam invite could not be used: " + string(e)); }
    if (f == undefined || f != m.flow) return;
    try {
        if (f.pause > 0) { f.pause--; return; }
        if (f.next != "") { mistrimulti_menu_ui(f.next); return; }
        if (mistrimulti_invite_flow_tick(f)) return;
        var now = get_timer();
        if (f.stage != "input" && f.popup != undefined && f.popup[$ "close_requested"] == true) {
            mistrimulti_menu_log("a popup was dismissed on screen " + f.stage + ": cancelled");
            mistrimulti_menu_cancel();
            return;
        }
        if (f.popup == undefined && f.input == undefined) {
            f.idle++;
            if (f.idle > 180) { mistrimulti_menu_log("the flow had nothing on screen (" + f.stage + "): reset"); mistrimulti_menu_reset(true); return; }
        } else f.idle = 0;
        if (f.stage == "input" && f.input != undefined && f.input[$ "close_requested"] != true && keyboard_check_pressed(vk_escape)) {
            mistrimulti_menu_input_back(f.input);
            mistrimulti_menu_close_popup(f.input);
            return;
        }
        if (f.stage == "input" && !f.input_got && f.input != undefined && f.input[$ "close_requested"] == true) {
            f.input_closed++;
            if (f.input_closed > 20) {
                f.input = undefined;
                mistrimulti_menu_show_later(f.role == "host" ? "host" : "list", false);
            }
            return;
        }
        if (f.stage != "wait_host" && f.stage != "wait_scan" && f.stage != "wait_join") return;
        var st = m.status;
        if (st == undefined || !m.alive) {
            if (now - f.since > 6000000) { mistrimulti_menu_log("launcher gone: " + m.why); mistrimulti_menu_fail(f.stage == "wait_host" ? 8 : 9); }
            return;
        }
        if (st.seq != f.seq) {
            if (now - f.since > 8000000) { mistrimulti_menu_log("launcher did not answer command " + string(f.seq)); mistrimulti_menu_fail(f.stage == "wait_host" ? 8 : 9); }
            return;
        }
        if (f.stage == "wait_host") {
            if (st.state == "hosting" && st.steam == 1 && now - f.since < 5000000) return;
            if (st.state == "hosting") { f.stage = "hosting"; mistrimulti_menu_show_later("hosting", true); }
            else if (st.state == "error") mistrimulti_menu_fail(st.err);
        } else if (f.stage == "wait_scan") {
            if (st.state == "scanning") return;
            if (st.scan > f.scan_before || st.state == "error") {
                f.hosts = st.hosts;
                f.note = st.err == 7 ? "Searching is not available here: type an address" : "";
                f.stage = "list_pending";
                if (st.state == "error" && st.err != 7) { mistrimulti_menu_fail(st.err); return; }
                mistrimulti_menu_show_later("list", true);
            }
        } else if (f.stage == "wait_join") {
            if (st.state == "downloading" && f.wait_text != "Downloading the host's world...") {
                f.wait_text = "Downloading the host's world...";
                mistrimulti_menu_show_later("wait", true);
                f.stage = "wait_join";
            } else if (st.state == "ready") {
                if (st.hw != 0 && st.dw != 0 && st.hw != st.dw) {
                    mistrimulti_menu_log("joined " + f.ip + " but the host plays world " + string(st.hw) + " and world " + string(st.dw) + " arrived");
                    try { mistrimulti_menu_send("stop", undefined); } catch (e) { mmapi_log_error("mistrimulti", "Menu: stop failed: " + string(e)); }
                    mistrimulti_menu_fail(49);
                    return;
                }
                __mistrimulti_savespace().joined_world = st.dw;
                mistrimulti_menu_log("joined " + f.ip + ", world downloaded (host world " + string(st.hw) + ", downloaded " + string(st.dw) + ")");
                mistrimulti_menu_close_popup(f.popup);
                f.popup = undefined;
                f.stage = "entering";
                f.pause = 12;
                f.next = "play";
            } else if (st.state == "error") {
                if (st.err == 23 && f.slot_tries < 6) {
                    f.slot_tries++;
                    mistrimulti_menu_log("player number in use on " + f.ip + ": trying another one (" + string(f.slot_tries) + ")");
                    f.since = now;
                    mistrimulti_menu_join_send(f);
                    return;
                }
                if (st.err == 26 || st.err == 21) f.input_kind = "password";
                mistrimulti_menu_fail(st.err);
            } else if (now - f.since > 90000000) {
                mistrimulti_menu_fail(4);
            }
        }
    } catch (e) {
        mmapi_log_error("mistrimulti", "Menu tick failed: " + string(e));
        mistrimulti_menu_reset(true);
    }
}

function mistrimulti_menu_leave_multiplayer() {
    mistrimulti_session_over();
    try {
        mistrimulti_menu_poll();
        if (mistrimulti_menu_session_running(undefined)) mistrimulti_menu_send("stop", undefined);
    } catch (e) { mmapi_log_error("mistrimulti", "Menu: stop failed: " + string(e)); }
}

function mistrimulti_menu_title_entered(from_game = true) {
    var m = __mistrimulti_menu();
    m.published = "";
    m.save_tried = false;
    m.save_since = 0;
    m.save_told = false;
    if (m.flow != undefined) mistrimulti_menu_reset(false);
    mistrimulti_menu_poll();
    if (from_game && m.status != undefined && m.status.state != "stopped" && m.status.session != "none") {
        try { mistrimulti_menu_send("stop", undefined); } catch (e) { mmapi_log_error("mistrimulti", "Menu: stop failed: " + string(e)); }
    }
}

// Which world is the host playing?

function mistrimulti_world_key_id(key) {
    if (!is_string(key)) return "";
    for (var i = string_length(key); i >= 1; i--) {
        if (string_char_at(key, i) == "_") return string_copy(key, i + 1, string_length(key) - i);
    }
    return "";
}

function mistrimulti_menu_world_tick() {
    var r = __mistrimulti_runtime();
    var m = __mistrimulti_menu();
    if (r.enabled != true) { r.world_mismatch = false; return; }
    if (r.mode == "join") { mistrimulti_menu_guest_world_check(r); return; }
    if (r.mode != "host" || r[$ "player_ready"] != true || !is_string(r[$ "world_key"]) || r.world_key == "") return;
    var id = Game.unique_identifier;
    if (!is_real(id) || id < 1 || id > 2147483647) return;
    var key = string(floor(id));
    if (m.published != key && get_timer() >= m.publish_at) {
        m.publish_at = get_timer() + 2000000;
        try {
            var dir = mistrimulti_menu_dir();
            save_text_file(dir + "/world.tmp", "id=" + key + "\n");
            file_rename(dir + "/world.tmp", dir + "/world.txt");
            m.published = key;
            mistrimulti_menu_log("told the launcher this host plays world " + key);
        } catch (e) {
            mmapi_warn_rate_limited("mistrimulti_menu_world_note", "mistrimulti", "Could not tell the launcher which world is played: " + string(e));
        }
    }
    if (m.published == key) mistrimulti_menu_early_save(r, m);
}

function mistrimulti_menu_guest_world_check(r) {
    var host = r.peers[0];
    r.world_mismatch = false;
    if ((r.mask & 1) == 0 || !is_struct(host) || !is_string(host[$ "world"]) || host.world == "") return;
    var theirs = mistrimulti_world_key_id(host.world);
    if (theirs == "" || string_digits(theirs) != theirs) return;
    if (string(Game.unique_identifier) != theirs) {
        r.world_mismatch = true;
        mmapi_warn_rate_limited("mistrimulti_world_mismatch", "mistrimulti", "The host plays world " + theirs + " but this game loaded world " + string(Game.unique_identifier) + ".");
    }
}

function mistrimulti_menu_early_save(r, m) {
    if ((__mistrimulti_savespace()[$ "new_world"] != true && __mistrimulti_savespace()[$ "old_save"] != true) || m.save_tried) return;
    var now = get_timer();
    if (m.save_since == 0) m.save_since = now;
    if (now < m.save_next) return;
    m.save_next = now + 1000000;
    if (ARI == undefined || !instance_exists(obj_ari) || LOAD_SEQUENCE == undefined || LOAD_SEQUENCE.is_active() || MIST.is_running() || ANCHOR.popup_is_open()
        || obj_ari.fsm.current_state_id() != PlayerState.Default || !is_home_location(CURRENT_LOCATION_ID)) {
        if (!m.save_told && now - m.save_since > 120000000) {
            m.save_told = true;
            create_notification(ANCHOR.wrap_for_local("MistriaMulti: your world is not saved yet, so friends cannot join it. Sleep or save at the journal once."));
        }
        return;
    }
    m.save_tried = true;
    mistrimulti_menu_log("saving the new world so friends can join it");
    CLOCK.time_stopped = false;
    obj_ari.fsm.change_state(PlayerState.Dummy);
    LOAD_SEQUENCE.start("misc_local/saving", mistrimulti_menu_early_save_run, [], FADE_SPEED_TRANSITION);
}

function mistrimulti_menu_early_save_run() {
    var done = false;
    try {
        ARI.save_position = new LocationPosition(CURRENT_LOCATION_ID, Vec2(obj_ari.x, obj_ari.y));
        var path = __mistrimulti_savespace()[$ "old_save"] == true ? exact_save_path(Game.unique_identifier, true, irandom(I32_MAX)) : exact_save_path(Game.unique_identifier, false);
        save_game(path);
        done = file_exists(path); // a failed save shows the game's own popup and throws nothing
    } catch (e) {
        mmapi_log_error("mistrimulti", "Saving the new world failed: " + string(e));
    }
    try { obj_ari.fsm.change_state(PlayerState.Default); } catch (e) {}
    try {
        create_notification(ANCHOR.wrap_for_local(done
            ? "MistriaMulti: your world is saved. Friends can join now."
            : "MistriaMulti: your world could not be saved. Sleep or save at the journal once so friends can join."));
    } catch (e) {}
    return true;
}
