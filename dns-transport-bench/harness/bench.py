#!/usr/bin/env python3
"""Benchmark Do53, DoT, DoH and DoQ against the lab resolvers.

Run inside the client container (from /harness):

    python bench.py --queries 100

Two modes are measured for each encrypted transport:
  cold - a NEW connection for every query. The timer covers: open the connection,
         complete the handshakes, send the query, receive the answer.
         Closing the connection happens AFTER the timer stops.
  warm - ONE connection reused for every query. The timer covers the query only.
Do53 (UDP) has no connection, so it is measured once and labelled "none".

Before timing, every name is queried once (untimed, on a throwaway connection) so the
resolver answers from its cache. That way the numbers compare the TRANSPORT, not the
recursive lookup. Writes one CSV row per query and prints a summary.
"""
import argparse
import csv
import datetime as dt
import socket
import ssl
import statistics
import sys
import time

import dns.message
import dns.query

CA = "/certs/ca.crt"
ZONE = "bench.test"
HOSTS = 250  # host1 .. host250 exist in the zone

TARGETS = {
    "classic": dict(host="resolver-classic"),
    "dot": dict(host="resolver-dot", port=853),
    "doh": dict(host="resolver-doh", port=443, url="https://resolver-doh/dns-query"),
    "doq": dict(host="resolver-doq", port=853),
}

_CTX = None


def tls_ctx():
    global _CTX
    if _CTX is None:
        _CTX = ssl.create_default_context(cafile=CA)
    return _CTX


def ip(host):
    return socket.gethostbyname(host)


def name_for(i):
    return f"host{(i % HOSTS) + 1}.{ZONE}"


def make_q(name):
    return dns.message.make_query(name, "A")


def connect(transport, timeout):
    """Open a connection (if the transport has one). Returns (send(name), close())."""
    t = TARGETS[transport]
    addr = ip(t["host"])

    if transport == "classic":
        return (lambda n: dns.query.udp(make_q(n), addr, timeout=timeout)), (lambda: None)

    if transport == "dot":
        raw = socket.create_connection((addr, t["port"]), timeout=timeout)
        # Real DNS clients disable Nagle; without this the query can wait ~40 ms for a delayed ACK
        raw.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock = tls_ctx().wrap_socket(raw, server_hostname=t["host"])  # TCP + TLS handshakes
        # Unbound sends two TLS session tickets, then holds the answer (server-side Nagle) until
        # the client ACKs them. Linux delays that ACK ~40 ms unless quick-ack is on. We measured
        # this with a packet capture. Quick-ack removes the stall so we time the handshakes only.
        if hasattr(socket, "TCP_QUICKACK"):
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_QUICKACK, 1)
        return (lambda n: dns.query.tls(make_q(n), addr, port=t["port"], timeout=timeout, sock=sock)), sock.close

    if transport == "doh":
        try:
            import httpx2 as httpx  # dnspython >= 2.9 uses httpx2
        except ImportError:
            import httpx
        client = httpx.Client(verify=CA, http2=True)
        return (lambda n: dns.query.https(make_q(n), t["url"], timeout=timeout, session=client)), client.close

    if transport == "doq":
        from dns.quic import SyncQuicManager
        mgr = SyncQuicManager(verify_mode=CA, server_name=t["host"])
        mgr.__enter__()
        conn = mgr.connect(addr, t["port"])  # handshake completes on first use
        return (lambda n: dns.query.quic(make_q(n), addr, port=t["port"], timeout=timeout, connection=conn)), \
               (lambda: mgr.__exit__(None, None, None))

    raise ValueError(transport)


def check(r):
    return r.rcode() == 0 and bool(r.answer), r.rcode()


def run_one(transport, mode, queries, timeout, writer):
    results = []

    # untimed priming pass on a throwaway connection: fills the resolver cache
    psend, pclose = connect(transport, timeout)
    try:
        for i in range(min(queries, HOSTS)):
            try:
                psend(name_for(i))
            except Exception:  # noqa: BLE001
                pass
    finally:
        try:
            pclose()
        except Exception:  # noqa: BLE001
            pass

    send = close = None
    if mode == "warm":
        send, close = connect(transport, timeout)  # connection opened once, untimed
        try:
            send(name_for(0))  # untimed first query finishes any lazy handshake
        except Exception:  # noqa: BLE001
            pass

    try:
        for i in range(queries):
            name = name_for(i)
            err, rcode, ok, ms = "", -1, False, None
            t0 = time.perf_counter()
            try:
                if mode == "cold":
                    csend, cclose = connect(transport, timeout)
                    try:
                        r = csend(name)
                        ms = (time.perf_counter() - t0) * 1000  # stop BEFORE closing
                        ok, rcode = check(r)
                    finally:
                        try:
                            cclose()
                        except Exception:  # noqa: BLE001
                            pass
                else:
                    r = send(name)
                    ms = (time.perf_counter() - t0) * 1000
                    ok, rcode = check(r)
            except Exception as e:  # noqa: BLE001
                err = f"{type(e).__name__}: {e}"[:120]
                ok = False
            if ms is None:
                ms = (time.perf_counter() - t0) * 1000
            writer.writerow([transport, mode, i, name, f"{ms:.3f}", rcode, int(ok), err])
            results.append((ms, ok))
    finally:
        if close:
            try:
                close()
            except Exception:  # noqa: BLE001
                pass
    return results


def pct(values, p):
    values = sorted(values)
    k = max(0, min(len(values) - 1, int(round(p / 100 * len(values) + 0.5)) - 1))
    return values[k]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--queries", type=int, default=100, help="timed queries per transport and mode")
    ap.add_argument("--transports", default="classic,dot,doh,doq")
    ap.add_argument("--timeout", type=float, default=5.0)
    ap.add_argument("--out", default=None, help="CSV path (default /results/bench_<time>.csv)")
    args = ap.parse_args()

    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    out = args.out or f"/results/bench_{stamp}.csv"
    summary = []
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["transport", "mode", "i", "name", "latency_ms", "rcode", "ok", "error"])
        for tr in args.transports.split(","):
            modes = ["none"] if tr == "classic" else ["cold", "warm"]
            for mode in modes:
                label = f"{tr}/{mode}"
                print(f"running {label} ...", flush=True)
                try:
                    res = run_one(tr, "warm" if mode == "none" else mode, args.queries, args.timeout, w)
                except Exception as e:  # noqa: BLE001
                    print(f"  could not run {label}: {type(e).__name__}: {e}")
                    continue
                f.flush()
                good = [ms for ms, ok in res if ok]
                summary.append((tr, mode, len(res), len(good), good))

    print(f"\nCSV written to {out}\n")
    print(f"{'transport':10s} {'mode':5s} {'ok/total':>9s} {'median ms':>10s} {'p95 ms':>9s} {'mean ms':>9s}")
    for tr, mode, n, ok, good in summary:
        if good:
            print(f"{tr:10s} {mode:5s} {ok:>4d}/{n:<4d} {statistics.median(good):10.2f} "
                  f"{pct(good, 95):9.2f} {statistics.mean(good):9.2f}")
        else:
            print(f"{tr:10s} {mode:5s} {ok:>4d}/{n:<4d} {'-':>10s} {'-':>9s} {'-':>9s}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
