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

dashboard/server.py imports measure() from here, so the dashboard's overhead column
and the report's table come from the same code.

What is in this file, block by block:
  1. settings          - interface, warm sample size, one capture filter per transport
  2. reading a capture - packet and byte counts straight out of the pcap header
  3. capturing         - start and stop tcpdump around the traffic we want
  4. one transport     - prime, cold connection, warm queries, and the counts
  5. all four          - the loop, the printed table and the CSV
"""
import csv
import os
import signal
import struct
import subprocess
import sys
import time

import bench

# ---- 1. settings --------------------------------------------------------------------
IFACE = os.environ.get("IFACE", "eth0")   # the interface inside the client container
WARM_QUERIES = 10                         # queries averaged for the warm figure

# Capture filter per transport. Each one matches only the port that transport uses,
# so packets from anything else in the container never reach the count.
FILTERS = {
    "classic": "udp port 53 and host {ip}",
    "dot": "tcp port 853 and host {ip}",
    "doh": "tcp port 443 and host {ip}",
    "doq": "udp port 853 and host {ip}",
}


# ---- 2. reading a capture -----------------------------------------------------------
def read_pcap(path):
    """Return (packets, total_frame_bytes) from a classic pcap file.

    Only the per-packet header is read: the captured bytes are skipped, because the
    original length field in the header already holds the frame size we want.
    """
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


# ---- 3. capturing -------------------------------------------------------------------
def start_capture(filt, path):
    """Start tcpdump in the background and give it a moment to open the interface."""
    if os.path.exists(path):
        os.remove(path)
    p = subprocess.Popen(["tcpdump", "-U", "-n", "-i", IFACE, "-w", path] + filt.split(),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.0)  # let tcpdump start
    return p


def stop_capture(p):
    """Stop tcpdump cleanly so the last packets are flushed to the file."""
    time.sleep(1.0)  # let the last packets arrive
    p.send_signal(signal.SIGINT)
    p.wait()


# ---- 4. one transport ---------------------------------------------------------------
def prime(transport, name):
    """One untimed query on a throwaway connection, so no upstream lookup is captured."""
    s, c = bench.connect(transport, 10)  # long timeout: a real domain may need recursion
    s(name)
    c()
    time.sleep(0.5)


def capture_cold(transport, name, filt, path):
    """Count the whole life of one connection, from SYN to close."""
    cap = start_capture(filt, path)
    s, c = bench.connect(transport, 5)
    s(name)
    c()
    stop_capture(cap)
    return read_pcap(path)


def capture_warm(transport, name, filt, path, warm_names):
    """Count ten more queries on one open connection and divide, so one stray packet
    does not dominate."""
    s, c = bench.connect(transport, 5)
    s(name)  # untimed first query finishes any lazy handshake
    time.sleep(0.5)
    cap = start_capture(filt, path)
    for n in warm_names:
        s(n)
    stop_capture(cap)
    c()
    packets, total = read_pcap(path)
    return packets / len(warm_names), total / len(warm_names)


def measure(transport, name="host1.bench.test", warm_names=None):
    """Count packets and bytes for one cold connection and one warm query.

    Returns (cold_packets, cold_bytes, warm_packets_per_query, warm_bytes_per_query).
    """
    ip = bench.ip(bench.TARGETS[transport]["host"])
    filt = FILTERS[transport].format(ip=ip)
    path = f"/tmp/overhead_{transport}.pcap"

    prime(transport, name)
    cold_p, cold_b = capture_cold(transport, name, filt, path)

    # The warm figure is the marginal cost of one more query on an open connection.
    names = warm_names or [f"host{i + 2}.bench.test" for i in range(WARM_QUERIES)]
    warm_p, warm_b = capture_warm(transport, name, filt, path, names)
    return cold_p, cold_b, warm_p, warm_b


# ---- 5. all four --------------------------------------------------------------------
def measure_all():
    """Measure every transport once; a broken one is reported and skipped."""
    rows = []
    for tr in ("classic", "dot", "doh", "doq"):
        print(f"measuring {tr} ...", flush=True)
        try:
            cp, cb, wp, wb = measure(tr)
        except Exception as e:  # noqa: BLE001 - one broken transport should not stop the rest
            print(f"  failed: {type(e).__name__}: {e}")
            continue
        rows.append((tr, cp, cb, round(wp, 1), round(wb, 1)))
    return rows


def print_table(rows):
    """Print the same table the report quotes."""
    print(f"\n{'transport':10s} {'cold pkts':>10s} {'cold bytes':>11s} {'warm pkts/q':>12s} {'warm bytes/q':>13s}")
    for tr, cp, cb, wp, wb in rows:
        print(f"{tr:10s} {cp:10d} {cb:11d} {wp:12.1f} {wb:13.1f}")


def write_csv(rows):
    """Write /results/overhead.csv in the column order the report uses."""
    out = "/results/overhead.csv"
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["transport", "cold_packets", "cold_bytes", "warm_packets_per_query", "warm_bytes_per_query"])
        w.writerows(rows)
    print(f"\nCSV written to {out}")


def main():
    """Measure all four transports, print a table and write /results/overhead.csv."""
    rows = measure_all()
    print_table(rows)
    write_csv(rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())
