#!/usr/bin/env python3
"""Measure network overhead (packets and bytes) of one DNS query per transport.

Run inside the client container (from /harness):   python overhead.py

For each transport it records the real packets with tcpdump and counts them:
  cold  - one NEW connection: open, handshakes, one query, close
  warm  - the extra cost of one more query on an already open connection
          (average over 10 queries)
Bytes are whole Ethernet frames, so they include IP and TCP/UDP headers.
Only traffic between the client and the resolver is counted.
Writes /results/overhead.csv.
"""
import csv
import os
import signal
import struct
import subprocess
import sys
import time

import bench

IFACE = os.environ.get("IFACE", "eth0")
WARM_QUERIES = 10
FILTERS = {
    "classic": "udp port 53 and host {ip}",
    "dot": "tcp port 853 and host {ip}",
    "doh": "tcp port 443 and host {ip}",
    "doq": "udp port 853 and host {ip}",
}


def read_pcap(path):
    """Return (packets, total_frame_bytes) from a classic pcap file."""
    with open(path, "rb") as f:
        head = f.read(24)
        if len(head) < 24:
            return 0, 0
        magic = struct.unpack("<I", head[:4])[0]
        endian = "<" if magic in (0xA1B2C3D4, 0xA1B23C4D) else ">"
        packets = total = 0
        while True:
            h = f.read(16)
            if len(h) < 16:
                break
            _, _, incl, orig = struct.unpack(endian + "IIII", h)
            f.seek(incl, 1)
            packets += 1
            total += orig
    return packets, total


def start_capture(filt, path):
    if os.path.exists(path):
        os.remove(path)
    p = subprocess.Popen(["tcpdump", "-U", "-n", "-i", IFACE, "-w", path] + filt.split(),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.0)  # let tcpdump start
    return p


def stop_capture(p):
    time.sleep(1.0)  # let the last packets arrive
    p.send_signal(signal.SIGINT)
    p.wait()


def measure(transport, name="host1.bench.test", warm_names=None):
    ip = bench.ip(bench.TARGETS[transport]["host"])
    filt = FILTERS[transport].format(ip=ip)
    path = f"/tmp/overhead_{transport}.pcap"

    # prime the resolver cache so no upstream lookups happen during the capture
    s, c = bench.connect(transport, 10)  # long timeout: a real domain may need recursion
    s(name)
    c()
    time.sleep(0.5)

    # cold: whole life of one connection
    cap = start_capture(filt, path)
    s, c = bench.connect(transport, 5)
    s(name)
    c()
    stop_capture(cap)
    cold_p, cold_b = read_pcap(path)

    # warm: marginal cost of one more query
    s, c = bench.connect(transport, 5)
    s(name)  # untimed first query finishes any lazy handshake
    time.sleep(0.5)
    cap = start_capture(filt, path)
    names = warm_names or [f"host{i + 2}.bench.test" for i in range(WARM_QUERIES)]
    for n in names:
        s(n)
    stop_capture(cap)
    c()
    wp, wb = read_pcap(path)
    return cold_p, cold_b, wp / len(names), wb / len(names)


def main():
    rows = []
    for tr in ("classic", "dot", "doh", "doq"):
        print(f"measuring {tr} ...", flush=True)
        try:
            cp, cb, wp, wb = measure(tr)
        except Exception as e:  # noqa: BLE001
            print(f"  failed: {type(e).__name__}: {e}")
            continue
        rows.append((tr, cp, cb, round(wp, 1), round(wb, 1)))

    print(f"\n{'transport':10s} {'cold pkts':>10s} {'cold bytes':>11s} {'warm pkts/q':>12s} {'warm bytes/q':>13s}")
    for tr, cp, cb, wp, wb in rows:
        print(f"{tr:10s} {cp:10d} {cb:11d} {wp:12.1f} {wb:13.1f}")
    out = "/results/overhead.csv"
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["transport", "cold_packets", "cold_bytes", "warm_packets_per_query", "warm_bytes_per_query"])
        w.writerows(rows)
    print(f"\nCSV written to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
