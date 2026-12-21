"""The test-only network muddler (tools/netmuddle/netmuddle.py): loss, delay, outages and live changes do what they say."""
import json
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "netmuddle"))
import netmuddle  # noqa: E402


def free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def echo_server():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))

    def run():
        while True:
            data, source = s.recvfrom(65536)
            s.sendto(data, source)
    threading.Thread(target=run, daemon=True).start()
    return s.getsockname()[1]


def start(argv):
    p = free_port()
    m = netmuddle.Muddle(parse(["--listen", "127.0.0.1:%d" % p, "--report", "999"] + argv))
    threading.Thread(target=m.run, daemon=True).start()
    return m, p


def parse(argv):
    return netmuddle.parser().parse_args(argv)


def roundtrips(port, n, wait=1.0, gap=0.002):
    c = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    c.bind(("127.0.0.1", 0))
    sent = {}
    for i in range(n):
        sent[i] = time.monotonic()
        c.sendto(b"%d" % i, ("127.0.0.1", port))
        time.sleep(gap)
    got = {}
    c.settimeout(0.05)
    end = time.monotonic() + wait
    while time.monotonic() < end:
        try:
            data, _ = c.recvfrom(100)
        except socket.timeout:
            continue
        i = int(data)
        got.setdefault(i, time.monotonic() - sent[i])
    c.close()
    return got


def test_clean_path_passes_everything():
    m, p = start(["--to", "127.0.0.1:%d" % echo_server()])
    got = roundtrips(p, 100)
    assert len(got) == 100, len(got)


def test_loss_drops_about_the_given_share():
    m, p = start(["--to", "127.0.0.1:%d" % echo_server(), "--up-loss", "0.3"])
    got = roundtrips(p, 400)
    assert 220 < len(got) < 340, len(got)          # about 70% of 400
    assert m.down.counts["lost"] == 0


def test_delay_and_jitter():
    m, p = start(["--to", "127.0.0.1:%d" % echo_server(), "--delay", "80", "--jitter", "40"])
    got = roundtrips(p, 50, wait=1.5)
    assert len(got) == 50
    rtts = sorted(got.values())
    assert rtts[0] >= 0.155, rtts[0]               # 80 ms each way at least
    assert rtts[-1] <= 0.4, rtts[-1]


def test_outage_cuts_traffic_then_it_comes_back():
    m, p = start(["--to", "127.0.0.1:%d" % echo_server(), "--outage", "0:0.6"])
    assert len(roundtrips(p, 20, wait=0.3)) == 0
    time.sleep(0.4)
    assert len(roundtrips(p, 20, wait=0.5)) == 20


def test_control_file_changes_conditions_live():
    ctl = os.path.join(tempfile.mkdtemp(), "c.json")
    m, p = start(["--to", "127.0.0.1:%d" % echo_server(), "--control", ctl])
    assert len(roundtrips(p, 20, wait=0.4)) == 20
    with open(ctl, "w") as f:
        json.dump({"blackout": True}, f)
    time.sleep(0.8)
    assert len(roundtrips(p, 20, wait=0.4)) == 0
    with open(ctl, "w") as f:
        json.dump({"blackout": False, "down_loss": 1.0}, f)
    os.utime(ctl, (time.time() + 5, time.time() + 5))
    time.sleep(0.8)
    assert len(roundtrips(p, 20, wait=0.4)) == 0 and m.up.counts["out"] >= 40
    assert m.down.loss == 1.0 and m.up.loss == 0.0


def test_bandwidth_cap_queues_then_cuts():
    m, p = start(["--to", "127.0.0.1:%d" % echo_server(), "--up-kbps", "80", "--queue-ms", "300"])
    c = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    for i in range(100):                            # 100 KB at once through 10 KB/s
        c.sendto(b"x" * 1000, ("127.0.0.1", p))
    time.sleep(0.6)
    assert m.up.counts["cut"] > 50, m.up.counts
    assert 0 < m.up.counts["out"] < 10, m.up.counts


def test_tcp_world_download_passes_through_unchanged():
    # The world download (TCP 7775) goes to the same address the guest typed; the proxy passes it through untouched.
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]

    def serve():
        conn, _ = srv.accept()
        data = b""
        while not data.endswith(b"\n"):
            data += conn.recv(4096)
        conn.sendall(data.upper() * 1000)
        conn.close()
    threading.Thread(target=serve, daemon=True).start()
    netmuddle.tcp_forward("127.0.0.2", "127.0.0.1", port)
    c = socket.create_connection(("127.0.0.2", port), timeout=5)
    c.sendall(b"world please\n")
    got = b""
    while True:
        part = c.recv(65536)
        if not part:
            break
        got += part
    assert got == b"WORLD PLEASE\n" * 1000, len(got)
    assert parse(["--to", "1.2.3.4:7777"]).tcp is None
    assert parse(["--to", "1.2.3.4:7777", "--tcp", "0"]).tcp == [0]


def main():
    names = sys.argv[1:] or [n for n in globals() if n.startswith("test_")]
    for n in names:
        globals()[n]()
        print("PASS", n)


if __name__ == "__main__":
    main()
