import hashlib
import os
import socket
import time

import mmauth

ADDRESS = ("127.0.0.1", 7775)


def talk(slot, key, request=None, proof=None, send_proof=True, mutate=None, timeout=15):
    try:
        sock = socket.create_connection(ADDRESS, timeout=timeout)
    except OSError:
        return None, None, None, None
    try:
        cnonce = os.urandom(16)
        sock.sendall(request if request is not None else mmauth.world_request(slot, cnonce))
        challenge = mmauth.recv_exact(sock, mmauth.WORLD_CHALLENGE)
        if len(challenge) != mmauth.WORLD_CHALLENGE:
            return challenge, b"", cnonce, None
        if request is not None:
            cnonce = request[16:32]
        if proof is None:
            proof = mmauth.world_proof(key, slot, cnonce, challenge[16:32])
        if mutate is not None:
            proof = mutate(proof)
        if send_proof:
            sock.sendall(proof)
        answer = b""
        while True:
            try:
                chunk = sock.recv(65536)
            except OSError:
                break
            if not chunk:
                break
            answer += chunk
        return challenge, answer, cnonce, proof
    except OSError:
        return None, b"", None, None
    finally:
        sock.close()


def probe(timeout=10):
    try:
        sock = socket.create_connection(ADDRESS, timeout=timeout)
    except OSError:
        return b""
    try:
        sock.sendall(b"MSWQ\x01" + b"\x00" * 11)
        return mmauth.recv_exact(sock, 112)
    except OSError:
        return b""
    finally:
        sock.close()


def download(slot, key):
    challenge, answer, cnonce, _ = talk(slot, key)
    return challenge, answer, cnonce


def is_world(answer, wk, slot, cnonce, hnonce, body):
    return (len(answer) == 144 + len(body) and answer[:4] == b"MSWR" and answer[4] == 2 and answer[5] == 0
            and answer[144:] == body
            and answer[112:144] == mmauth.world_reply_tag(wk, slot, cnonce, hnonce, answer[:112]))


def refused(answer):
    return answer is not None and len(answer) == 144 and answer[:5] == b"MSWR\x02" and answer[5] == 3 and answer[112:] == bytes(32)


def prepare(mp, bridge, linux):
    mp.mkdir(parents=True, exist_ok=True)
    old = os.urandom(50_000)
    new = os.urandom(200_000)
    (mp / "game-1-autosave.sav").write_bytes(old)
    (mp / "game-2-autosave.sav").write_bytes(new)
    (mp / "game-3-autosave.old.sav").write_bytes(b"newest but not a valid save name")
    (mp / "notes.txt").write_bytes(b"x")
    os.utime(mp / "game-1-autosave.sav", (1_700_000_000, 1_700_000_000))
    os.utime(mp / "game-2-autosave.sav", (1_700_000_100, 1_700_000_100))
    os.utime(mp / "game-3-autosave.old.sav", (1_700_000_200, 1_700_000_200))
    if linux:
        (mp / "game-9-7.sav").mkdir()
        os.utime(mp / "game-9-7.sav", (1_700_000_300, 1_700_000_300))
    sk2, sk6 = os.urandom(32), os.urandom(32)
    wk2, wk6 = mmauth.world_key(sk2), mmauth.world_key(sk6)
    (bridge / "world_2.key").write_bytes(wk2)
    (bridge / "world_6.key").write_bytes(wk6)
    return new, wk2, wk6


def served(new, wk2):
    challenge, answer, cnonce = download(2, wk2)
    return answer is not None and len(challenge or b"") == 32 and is_world(answer, wk2, 2, cnonce, challenge[16:32], new)


def must_refuse(label, slot, key, **kw):
    _, answer, _, _ = talk(slot, key, **kw)
    assert refused(answer), (label, None if answer is None else (len(answer), answer[:8]))


def check_server(mp, bridge, wait_for, linux):
    new, wk2, wk6 = prepare(mp, bridge, linux)
    assert wait_for(lambda: served(new, wk2), 10), "the world server never served an authenticated client"
    challenge, answer, cnonce = download(2, wk2)
    assert challenge[:6] == b"MSWC\x02\x00" and challenge[6:16] == bytes(10), challenge
    assert answer[:4] == b"MSWR" and answer[4] == 2 and answer[5] == 0, answer[:8]
    assert int.from_bytes(answer[8:12], "little") == len(new)
    assert answer[12:44] == hashlib.sha256(new).digest()
    assert answer[48:112].split(b"\x00")[0] == b"game-2-autosave.sav", answer[48:80]
    assert is_world(answer, wk2, 2, cnonce, challenge[16:32], new)
    challenge6, answer6, cnonce6 = download(6, wk6)
    assert is_world(answer6, wk6, 6, cnonce6, challenge6[16:32], new), "a second joined player gets the world with its own key"
    print("world server: newest valid save is sent to a client that proved its session key (two players, two keys), reply signed, look-alikes ignored")

    # Credentials
    must_refuse("wrong key", 2, os.urandom(32))
    must_refuse("another player's key", 2, wk6)
    must_refuse("right key, wrong slot", 6, wk2)
    must_refuse("no key file for this slot", 5, wk2)
    must_refuse("slot 0 (the host itself)", 0, wk2)
    (bridge / "world_0.key").write_bytes(wk2)
    must_refuse("slot 0 even with a key file", 0, wk2)
    must_refuse("slot 8", 8, wk2)
    must_refuse("slot 255", 255, wk2)
    (bridge / "world_4.key").write_bytes(bytes(32))
    must_refuse("an all-zero key file (the helper's no-session marker) with the zero key", 4, bytes(32))
    (bridge / "world_4.key").write_bytes(wk2[:31])
    must_refuse("a short key file", 4, wk2[:31])
    (bridge / "world_4.key").write_bytes(b"")
    must_refuse("an empty key file", 4, bytes(32))
    (bridge / "world_4.key").unlink()
    must_refuse("a flipped tag bit", 2, wk2, mutate=lambda p: p[:20] + bytes([p[20] ^ 1]) + p[21:])
    must_refuse("a flipped last tag bit", 2, wk2, mutate=lambda p: p[:47] + bytes([p[47] ^ 0x80]))
    print("world server: wrong, foreign, missing, zero, short and malformed credentials get a refusal and not one byte of the world")

    # Replay
    challenge, answer, cn, proof = talk(2, wk2)
    assert is_world(answer, wk2, 2, cn, challenge[16:32], new)
    recorded_request = mmauth.world_request(2, cn)
    _, answer, _, _ = talk(2, wk2, request=recorded_request, proof=proof)
    assert refused(answer), "a recorded request and proof must not work again (the host nonce is new every time)"
    _, answer, _, _ = talk(2, wk2, request=recorded_request, proof=proof)
    assert refused(answer)
    print("world server: replaying a recorded request and proof is refused (fresh host nonce per connection)")

    # Nothing before the proof
    sock = socket.create_connection(ADDRESS, timeout=10)
    sock.sendall(mmauth.world_request(2, os.urandom(16)))
    got = mmauth.recv_exact(sock, 32)
    assert len(got) == 32 and got[:4] == b"MSWC"
    sock.settimeout(1.5)
    try:
        extra = sock.recv(10)
    except socket.timeout:
        extra = b""
    assert extra == b"", "the host must send nothing but the challenge before the proof"
    sock.close()
    print("world server: only the challenge is sent before the proof")

    # Old and malformed clients
    t0 = time.time()
    old_style = None
    sock = socket.create_connection(ADDRESS, timeout=10)
    sock.sendall(b"MSWQ\x01" + b"\x00" * 11)
    old_style = b""
    sock.settimeout(10)
    while True:
        chunk = sock.recv(65536)
        if not chunk:
            break
        old_style += chunk
    sock.close()
    assert time.time() - t0 < 3, "an old client must be refused at once, not left waiting"
    assert len(old_style) == 112 and old_style[:5] == b"MSWR\x01" and old_style[5] == 3 and old_style[8:12] == bytes(4), old_style[:16]
    assert old_style[12:48] == bytes(36)
    print("world server: an old (unauthenticated, version 1) request is refused at once with a version-1 status-3 header and no world data")

    for mangle in (lambda p: b"XXXX" + p[4:], lambda p: p[:4] + b"\x01" + p[5:], lambda p: p[:4] + b"\x03" + p[5:]):
        must_refuse("a proof with the wrong magic or version", 2, wk2, mutate=mangle)
    assert served(new, wk2)
    print("world server: wrong magic or version in the proof is refused; the server keeps serving")

    # The helper rotates the key
    wk2b = mmauth.world_key(os.urandom(32))
    (bridge / "world_2.key").write_bytes(wk2b)
    must_refuse("the previous session's key", 2, wk2)
    challenge, answer, cn = download(2, wk2b)
    assert is_world(answer, wk2b, 2, cn, challenge[16:32], new)
    (bridge / "world_2.key").write_bytes(bytes(32))
    must_refuse("a session that ended", 2, wk2b)
    (bridge / "world_2.key").write_bytes(wk2)
    print("world server: a rotated or ended session key stops working at once")

    # A client that hangs up, a client that is silent
    if linux:
        for _ in range(3):
            quitter = socket.socket()
            quitter.connect(ADDRESS)
            quitter.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, b"\x01\x00\x00\x00\x00\x00\x00\x00")
            quitter.sendall(mmauth.world_request(2, os.urandom(16)))
            quitter.close()
        time.sleep(0.5)
        assert served(new, wk2), "the world server died after a client reset the connection"
    # Nothing to give
    for f in mp.iterdir():
        if f.is_dir():
            f.rmdir()
        else:
            f.unlink()
    challenge, answer, cn = download(2, wk2)
    assert len(answer) == 144 and answer[5] == 1, answer[:8]
    assert answer[112:] == mmauth.world_reply_tag(wk2, 2, cn, challenge[16:32], answer[:112]), "'no world yet' is signed too"
    must_refuse("no world and no credentials", 2, os.urandom(32))
    print("world server: with nothing to give the answer is a signed status 1; credentials are checked first")


class JoinedHost:

    def __init__(self, port, data, name=b"game-77-autosave.sav", code=0x4D495354, password=b"", delay=0.0, pace=0.0):
        import threading
        self.delay, self.pace = delay, pace
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp.bind(("127.0.0.1", port))
        self.tcp = socket.socket()
        self.tcp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.tcp.bind(ADDRESS)
        self.tcp.listen(4)
        self.data, self.name = data, name
        self.host = mmauth.Host(code, password=password)
        self.sk = None
        self.slot = None
        self.served = 0
        self.refused = 0
        self.stop = False
        self.t_udp = threading.Thread(target=self.run_udp, daemon=True)
        self.t_tcp = threading.Thread(target=self.run_tcp, daemon=True)
        self.t_udp.start()
        self.t_tcp.start()
        self.start = time.monotonic()

    def now(self):
        return int((time.monotonic() - self.start) * 1000) + 1000

    def run_udp(self):
        self.udp.settimeout(0.3)
        beat, seq, guest = 0.0, 0, None
        while not self.stop:
            if guest and self.sk and time.monotonic() - beat > 0.5:
                beat, seq = time.monotonic(), seq + 1
                self.udp.sendto(mmauth.data_packet(self.sk, 1, 0, seq, self.host.code, b'{"active":false}'), guest)
            try:
                packet, source = self.udp.recvfrom(4096)
            except OSError:
                continue
            if packet[:4] != b"MSAU":
                continue
            if packet[4] == 1:
                self.udp.sendto(self.host.challenge(packet, source, self.now()), source)
            elif packet[4] == 3:
                reply, slot = self.host.proof(packet, source, self.now())
                if reply:
                    self.udp.sendto(reply, source)
                if slot is not None:
                    self.slot, self.sk, guest = slot, self.host.sessions[source][1], source

    def run_tcp(self):
        self.tcp.settimeout(0.3)
        while not self.stop:
            try:
                conn, _ = self.tcp.accept()
            except OSError:
                continue
            with conn:
                conn.settimeout(10)
                try:
                    if self.sk is None:
                        continue
                    time.sleep(self.delay)
                    host = mmauth.WorldHost(conn, mmauth.world_key(self.sk), slots=[self.slot])
                    if host.handshake():
                        host.reply(mmauth.world_header(0, self.data, name=self.name))
                        step = max(1, len(self.data) // 40) if self.pace else len(self.data)
                        for at in range(0, len(self.data), step):
                            conn.sendall(self.data[at:at + step])
                            time.sleep(self.pace / 40)
                        self.served += 1
                    else:
                        host.refuse()
                        self.refused += 1
                except OSError:
                    pass

    def close(self):
        self.stop = True
        self.t_udp.join(timeout=3)
        self.t_tcp.join(timeout=3)
        self.udp.close()
        self.tcp.close()


def check_server_slow(mp, bridge, wait_for, linux):
    new, wk2, wk6 = prepare(mp, bridge, linux)
    assert wait_for(lambda: served(new, wk2), 10), "the world server never served an authenticated client"
    sock = socket.create_connection(ADDRESS, timeout=10)
    sock.sendall(mmauth.world_request(2, os.urandom(16)))
    mmauth.recv_exact(sock, 32)
    t0 = time.time()
    sock.settimeout(15)
    rest = sock.recv(10)
    assert rest == b"" and time.time() - t0 < 8, (rest, time.time() - t0)
    sock.close()
    assert served(new, wk2)
    print("world server: a client that never answers the challenge is dropped without a byte of the world")


def check_server_cut_short(mp, bridge, wait_for, linux):
    new, wk2, wk6 = prepare(mp, bridge, linux)
    assert wait_for(lambda: served(new, wk2), 10), "the world server never served an authenticated client"
    _, answer, _, _ = talk(2, wk2, mutate=lambda p: p[:47])
    assert answer == b"", answer[:16]
    assert served(new, wk2)
    print("world server: a client that cuts its proof short is dropped without a byte of the world")


def check_server_hiccup(mp, bridge, wait_for, linux):
    new, wk2, wk6 = prepare(mp, bridge, linux)
    assert wait_for(lambda: served(new, wk2), 10), "the world server never served an authenticated client"

    def late_proof(proof):
        time.sleep(5)
        return proof
    challenge, answer, cn, _ = talk(2, wk2, mutate=late_proof)
    assert is_world(answer, wk2, 2, cn, challenge[16:32], new), ("a friend whose line hiccups for five seconds is turned away", answer[:16])
    print("world server: a five second hiccup during the login does not cost a friend the world")

    silent = socket.socket()
    silent.connect(ADDRESS)
    t0 = time.time()
    challenge, answer, cn = download(2, wk2)
    silent.close()
    assert is_world(answer, wk2, 2, cn, challenge[16:32], new) and time.time() - t0 < 10, time.time() - t0
    print("world server: a client that connects and says nothing does not block later clients for long")



def begin(slot, key):
    sock = socket.create_connection(ADDRESS, timeout=20)
    cnonce = os.urandom(16)
    sock.sendall(mmauth.world_request(slot, cnonce))
    hnonce = mmauth.recv_exact(sock, 32)[16:]
    sock.sendall(mmauth.world_proof(key, slot, cnonce, hnonce))
    return sock, cnonce, hnonce


def rest_of(sock):
    got = b""
    try:
        while chunk := sock.recv(1 << 20):
            got += chunk
    except OSError:
        pass
    sock.close()
    return got


def big_world(mp, bridge, wait_for):
    _, wk2, wk6 = prepare(mp, bridge, False)
    data = os.urandom(20_000_000)
    (mp / "game-2-autosave.sav").write_bytes(data)
    assert wait_for(lambda: probe(2)[:4] == b"MSWR", 10), "the world server never started"
    return data, wk2, wk6


def check_server_busy(mp, bridge, wait_for, heartbeat, stop):
    data, wk2, wk6 = big_world(mp, bridge, wait_for)
    slow, cn, hn = begin(6, wk6)
    beats, last, longest = heartbeat(), time.time(), 0.0
    until = time.time() + 5
    fetched = False
    while time.time() < until:
        now = heartbeat()
        if now != beats:
            beats, last = now, time.time()
        longest = max(longest, time.time() - last)
        if not fetched and time.time() > until - 4:
            assert query_flags() is not None, "a game with a download in progress is not found in the list"
            t0 = time.time()
            challenge, answer, cnonce = download(2, wk2)
            assert is_world(answer, wk2, 2, cnonce, challenge[16:32], data), "a slow friend shuts the next friend out"
            assert time.time() - t0 < 5, time.time() - t0
            fetched = True
        time.sleep(0.1)
    assert longest < 3, f"the launcher's heartbeat stood still for {longest:.1f} s during a download"
    assert is_world(rest_of(slow), wk6, 6, cn, hn, data), "the slow friend did not get the whole world"
    print("world server: while a slow friend downloads, the launcher's heartbeat goes on, the game is found and another friend gets the world; "
          "the slow friend gets it whole")

    old, _, _ = begin(6, wk6)
    again, cn, hn = begin(6, wk6)
    assert is_world(rest_of(again), wk6, 6, cn, hn, data) and len(rest_of(old)) < len(data), "a new try of the same friend must take the old one's place"

    drip = socket.create_connection(ADDRESS, timeout=10)
    t0 = time.time()
    try:
        for byte in mmauth.world_request(2, os.urandom(16)):
            drip.sendall(bytes([byte]))
            drip.settimeout(0.4)
            try:
                if drip.recv(1) == b"":
                    break
            except socket.timeout:
                pass
    except OSError:
        pass
    drip.close()
    assert time.time() - t0 < 8, f"a login sent byte by byte held the launcher for {time.time() - t0:.0f} s"
    assert len(probe(2)) == 112
    print("world server: one download per friend; a login has 5 seconds in all")

    left, _, _ = begin(6, wk6)
    time.sleep(0.5)
    t0 = time.time()
    stop()
    assert time.time() - t0 < 5, f"stop waited {time.time() - t0:.0f} s for a download"
    assert len(rest_of(left)) < len(data), "stop must end the downloads"
    print("world server: stop is obeyed at once and ends a download in progress")


def check_server_stalled(mp, bridge, wait_for):
    data, wk2, wk6 = big_world(mp, bridge, wait_for)
    dead, _, _ = begin(6, wk6)
    slow, cn, hn = begin(2, wk2)
    got = b""
    until = time.time() + 17.5
    while time.time() < until:
        got += slow.recv(300_000)
        time.sleep(0.5)
    got += rest_of(slow)
    assert is_world(got, wk2, 2, cn, hn, data), "a friend who keeps reading slowly was cut off"
    assert len(rest_of(dead)) < 144 + len(data), "a friend who reads nothing for 15 seconds must be dropped"
    print("world server: a slow friend who keeps reading gets the whole world; one who takes nothing for 15 seconds is dropped")


def check_server_junk(mp, bridge, wait_for, linux):
    new, wk2, wk6 = prepare(mp, bridge, linux)
    assert wait_for(lambda: served(new, wk2), 10), "the world server never served an authenticated client"
    def silent_ok(payload):
        s = socket.create_connection(ADDRESS, timeout=10)
        try:
            s.sendall(payload)
            s.settimeout(10)
            got = b""
            while True:
                chunk = s.recv(65536)
                if not chunk:
                    break
                got += chunk
            return got
        except OSError:
            return b""
        finally:
            s.close()
    assert silent_ok(b"MSWQ\x09" + b"\x00" * 11) == b""
    assert silent_ok(b"XXXX\x02" + b"\x00" * 11) == b""
    assert silent_ok(b"short") == b""
    assert silent_ok(b"MSWQ\x02" + b"\x02" + b"\x00" * 10 + b"junk") == b""
    wrong = bytearray(mmauth.world_request(2, os.urandom(16)))
    assert silent_ok(bytes(wrong[:20])) == b""
    assert served(new, wk2)
    print("world server: junk, truncated and wrong-version requests get nothing; the server keeps serving")


class KeyFileWorldServer:

    def __init__(self, bridge, data, name=b"game-77-autosave.sav", status=0, info_flags=0, host_world=0):
        import threading
        self.bridge, self.data, self.name = bridge, data, name
        self.status, self.info_flags, self.host_world = status, info_flags, host_world
        self.tcp = socket.socket()
        self.tcp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.tcp.bind(ADDRESS)
        self.tcp.listen(4)
        self.tcp.settimeout(0.3)
        self.stop = False
        self.served = []
        self.refused = 0
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def key_for(self, slot):
        try:
            key = (self.bridge / f"world_{slot}.key").read_bytes()
        except OSError:
            return None
        return key if len(key) == 32 and key != bytes(32) else None

    def run(self):
        while not self.stop:
            try:
                conn, _ = self.tcp.accept()
            except OSError:
                continue
            with conn:
                conn.settimeout(10)
                try:
                    host = mmauth.WorldHost(conn, self.key_for)
                    if host.handshake():
                        if self.status == 0:
                            host.reply(mmauth.world_header(0, self.data, name=self.name, info_flags=self.info_flags, host_world=self.host_world))
                            conn.sendall(self.data)
                        else:
                            host.reply(mmauth.world_header(self.status, info_flags=self.info_flags, host_world=self.host_world))
                        self.served.append(host.slot)
                    else:
                        host.refuse()
                        self.refused += 1
                except OSError:
                    pass

    def close(self):
        self.stop = True
        self.thread.join(timeout=3)
        self.tcp.close()


def query_flags(port=7776):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(1.0)
    try:
        sock.sendto(b"MSDQ\x01" + b"\x00" * 59, ("127.0.0.1", port))
        reply = sock.recvfrom(256)[0]
        return reply[5] if len(reply) == 64 and reply[:4] == b"MSDR" else None
    except OSError:
        return None
    finally:
        sock.close()


def check_world_info(mp, bridge, note, wait_for, linux):
    new, wk2, wk6 = prepare(mp, bridge, linux)
    (mp / "game-1-5.sav").write_bytes(b"one-five " * 50)
    os.utime(mp / "game-1-5.sav", (1_700_000_050, 1_700_000_050))

    def header():
        challenge, answer, cnonce = download(2, wk2)
        assert answer is not None and len(challenge or b"") == 32 and len(answer) >= 144, answer
        assert answer[112:144] == mmauth.world_reply_tag(wk2, 2, cnonce, challenge[16:32], answer[:112]), "the world info must be signed"
        return answer[5], answer[6], int.from_bytes(answer[44:48], "little"), answer[48:112].split(b"\x00")[0], answer[144:]

    assert wait_for(lambda: served(new, wk2), 10), "the world server never served"
    note.unlink(missing_ok=True)
    assert header() == (0, 0, 0, b"game-2-autosave.sav", new), "no world.txt: the newest save, no world info (the old behaviour)"
    assert wait_for(lambda: query_flags() == 0, 5), query_flags()
    note.write_text("id=1\n")
    status, flags, hid, name, body = header()
    assert (status, flags, hid, name, body) == (0, 3, 1, b"game-1-5.sav", b"one-five " * 50), (status, flags, hid, name)
    assert wait_for(lambda: query_flags() == 12, 5), ("discovery: a named, saved world is flags 4 + 8", query_flags())
    note.write_text("id=424242\n")
    assert wait_for(lambda: header()[:3] == (4, 1, 424242), 5), header()[:3]
    status, flags, hid, name, body = header()
    assert body == b"" and name == b"", "an unsaved world sends no file, not even someone else's"
    assert wait_for(lambda: query_flags() == 4, 5), ("discovery: a named, unsaved world is flags 4", query_flags())
    note.write_text("id=2\n")
    assert wait_for(lambda: header() == (0, 3, 2, b"game-2-autosave.sav", new), 5), header()[:4]
    for junk in (b"id=abc", b"id=0\n", b"id=99999999999\n", b"id=2147483648\n", b"xx id=2\n", b"", b"id=-3", b"id=" + b"9" * 500, bytes(range(1, 60))):
        note.write_bytes(junk)
        assert header() == (0, 0, 0, b"game-2-autosave.sav", new), ("unusable note -> the old behaviour", junk[:20], header()[:4])
    note.write_text("id=2 trailing words\n")
    assert header()[:3] == (0, 3, 2), "the id is the digits after id="
    note.unlink()
    assert header()[:3] == (0, 0, 0)
    print("world info: no note = newest save; a note limits the server to that world's newest save (manual or auto) and signs its id and saved flag; "
          "an unsaved world gets a signed status 4 and no file; discovery flags 4/8; junk notes change nothing")
