"""Testing only: a UDP proxy that makes a bad connection between a guest and a host.

Put it in front of the host and let the guest join the proxy's address instead of the host's:

    python tools/netmuddle/netmuddle.py --listen 127.0.0.2:7777 --to 192.168.68.114:7777 --loss 0.1 --delay 120 --jitter 60

On the guest's computer, 127.0.0.2 is a loopback address the guest can type in "Type an address" (the port is always 7777,
and the guest's own helper does not take 127.0.0.2:7777). Each guest address gets its own socket toward the host, so several
guests can share one proxy.

Conditions (each direction separately with --up-* / --down-*; up = guest to host):
  --loss P        drop each datagram with probability P
  --dup P         send a second copy with probability P
  --delay MS      fixed one-way delay
  --jitter MS     extra random delay 0..MS (this also reorders datagrams)
  --kbps N        bandwidth cap; datagrams over the cap queue up, and the queue is cut at --queue-ms
  --outage S:L    no traffic at all from second S for L seconds (repeatable), e.g. --outage 30:12
  --flap S:L      every S seconds, drop everything for L seconds

The world download is TCP (port 7775 on the same address): it is passed through unchanged (--tcp, repeatable; --tcp 0 for
none), so a guest can join through the proxy at all. Only the game traffic (UDP) is made bad.

Live changes: while running, the proxy re-reads --control FILE (JSON, the same names with _ for -, e.g.
{"loss": 0.3, "delay": 400, "down_loss": 0.5, "blackout": true}) whenever it changes; "blackout" cuts everything until set false.
Every --report seconds it prints one line of counts. Ctrl+C stops it.
"""
import argparse
import heapq
import json
import os
import random
import select
import socket
import sys
import threading
import time

FIELDS = ("loss", "dup", "delay", "jitter", "kbps")


def addr(text):
    host, _, port = text.rpartition(":")
    return host or "0.0.0.0", int(port)


def span(text):
    start, _, length = text.partition(":")
    return float(start), float(length)


class Direction:
    def __init__(self, name):
        self.name = name
        self.loss = self.dup = 0.0
        self.delay = self.jitter = 0.0
        self.kbps = 0.0
        self.free_at = 0.0          # when the bandwidth cap lets the next byte out
        self.counts = {"in": 0, "out": 0, "lost": 0, "dup": 0, "cut": 0, "bytes": 0}

    def describe(self):
        return "%s loss %.0f%% dup %.0f%% delay %d+%d ms%s" % (
            self.name, self.loss * 100, self.dup * 100, self.delay, self.jitter,
            " cap %d kbit/s" % self.kbps if self.kbps else "")


class Muddle:
    def __init__(self, args):
        self.args = args
        self.rng = random.Random(args.seed)
        self.target = addr(args.to)
        self.front = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.front.bind(addr(args.listen))
        self.backs = {}             # guest address -> socket toward the host
        self.guest_of = {}          # that socket -> guest address
        self.queue = []
        self.seq = 0
        self.up, self.down = Direction("up"), Direction("down")
        for d, prefix in ((self.up, "up_"), (self.down, "down_")):
            for f in FIELDS:
                v = getattr(args, prefix + f)
                setattr(d, f, getattr(args, f) if v is None else v)
        self.outages = list(args.outage or [])
        self.flap = args.flap
        self.blackout = False
        self.start = time.monotonic()
        self.control_mtime = None

    def dark(self, now):
        if self.blackout:
            return True
        t = now - self.start
        if any(s <= t < s + n for s, n in self.outages):
            return True
        if self.flap and self.flap[0] > 0 and (t % self.flap[0]) < self.flap[1]:
            return True
        return False

    def read_control(self):
        path = self.args.control
        if not path or not os.path.exists(path):
            return
        m = os.path.getmtime(path)
        if m == self.control_mtime:
            return
        self.control_mtime = m
        try:
            with open(path, encoding="utf-8") as f:
                c = json.load(f)
        except (OSError, ValueError) as e:
            print("control file not read: %s" % e, flush=True)
            return
        for f in FIELDS:
            for d, prefix in ((self.up, "up_"), (self.down, "down_")):
                if prefix + f in c:
                    setattr(d, f, float(c[prefix + f]))
                elif f in c:
                    setattr(d, f, float(c[f]))
        if "blackout" in c:
            self.blackout = bool(c["blackout"])
        print("conditions now: %s | %s%s" % (self.up.describe(), self.down.describe(),
                                             " | BLACKOUT" if self.blackout else ""), flush=True)

    def push(self, d, sock, data, to, now):
        d.counts["in"] += 1
        if self.dark(now) or self.rng.random() < d.loss:
            d.counts["lost"] += 1
            return
        copies = 2 if self.rng.random() < d.dup else 1
        d.counts["dup"] += copies - 1
        for _ in range(copies):
            when = now + (d.delay + self.rng.random() * d.jitter) / 1000.0
            if d.kbps > 0:
                when = max(when, d.free_at)
                if when - now > self.args.queue_ms / 1000.0:
                    d.counts["cut"] += 1
                    continue
                d.free_at = when + len(data) * 8 / (d.kbps * 1000.0)
            self.seq += 1
            heapq.heappush(self.queue, (when, self.seq, d, sock, data, to))

    def back_for(self, guest):
        s = self.backs.get(guest)
        if s is None:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.bind(("0.0.0.0", 0))
            self.backs[guest] = s
            self.guest_of[s] = guest
            print("new guest %s:%d -> %s:%d via port %d" % (guest + self.target + (s.getsockname()[1],)), flush=True)
        return s

    def run(self):
        print("netmuddle: %s:%d -> %s:%d | %s | %s" % (addr(self.args.listen) + self.target + (
            self.up.describe(), self.down.describe())), flush=True)
        next_report = time.monotonic() + self.args.report
        next_control = 0.0
        while True:
            now = time.monotonic()
            if now >= next_control:
                self.read_control()
                next_control = now + 0.5
            timeout = 0.05 if not self.queue else max(0.0, min(0.05, self.queue[0][0] - now))
            ready, _, _ = select.select([self.front] + list(self.backs.values()), [], [], timeout)
            now = time.monotonic()
            for sock in ready:
                try:
                    data, source = sock.recvfrom(65536)
                except OSError:
                    continue        # Windows reports an ICMP "port unreachable" from an earlier send as a recv error
                if sock is self.front:
                    self.push(self.up, self.back_for(source), data, self.target, now)
                else:
                    self.push(self.down, self.front, data, self.guest_of[sock], now)
            while self.queue and self.queue[0][0] <= now:
                _, _, d, sock, data, to = heapq.heappop(self.queue)
                try:
                    sock.sendto(data, to)
                    d.counts["out"] += 1
                    d.counts["bytes"] += len(data)
                except OSError:
                    d.counts["lost"] += 1
            if now >= next_report:
                next_report = now + self.args.report
                print("%5.0fs %s %s | %s %s%s" % (now - self.start, self.up.name, self.up.counts, self.down.name,
                                                  self.down.counts, " (dark)" if self.dark(now) else ""), flush=True)


def tcp_pipe(src, dst):
    try:
        while True:
            data = src.recv(65536)
            if not data:
                break
            dst.sendall(data)
    except OSError:
        pass
    for s in (src, dst):
        try:
            s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        s.close()


def tcp_forward(listen_ip, host_ip, port, ready=None):
    """Pass TCP connections on listen_ip:port to host_ip:port unchanged (the world download), in background threads."""
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind((listen_ip, port))
    server.listen(8)

    def accept():
        while True:
            try:
                client, _ = server.accept()
                up = socket.create_connection((host_ip, port), timeout=10)
                up.settimeout(None)
            except OSError as e:
                print("tcp %d: %s" % (port, e), flush=True)
                try:
                    client.close()
                except (OSError, UnboundLocalError):
                    pass
                continue
            print("tcp %d: connection passed to %s" % (port, host_ip), flush=True)
            threading.Thread(target=tcp_pipe, args=(client, up), daemon=True).start()
            threading.Thread(target=tcp_pipe, args=(up, client), daemon=True).start()

    threading.Thread(target=accept, daemon=True).start()
    return server


def parser():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--listen", default="127.0.0.2:7777")
    p.add_argument("--to", required=True, help="the host, ip:port")
    for f in FIELDS:
        p.add_argument("--" + f, type=float, default=0.0)
        p.add_argument("--up-" + f, type=float, default=None)
        p.add_argument("--down-" + f, type=float, default=None)
    p.add_argument("--queue-ms", type=float, default=1000.0)
    p.add_argument("--outage", type=span, action="append")
    p.add_argument("--flap", type=span)
    p.add_argument("--control", help="JSON file re-read when it changes")
    p.add_argument("--report", type=float, default=5.0)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--tcp", type=int, action="append", help="TCP port passed through unchanged (default 7775; 0 for none)")
    return p


def main(argv):
    args = parser().parse_args(argv)
    for port in (args.tcp if args.tcp is not None else [7775]):
        if port:
            tcp_forward(addr(args.listen)[0], addr(args.to)[0], port)
    Muddle(args).run()


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except KeyboardInterrupt:
        pass
