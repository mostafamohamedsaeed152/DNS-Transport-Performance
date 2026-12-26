#!/usr/bin/env python3
"""Smoke test: resolve one name over every transport and print latency.

Run inside the client container:  python smoke_test.py [name]

This is the quick "is the lab wired up" check. It is not a benchmark: one query per
transport, no warm-up, no statistics. Use bench.py for numbers.

What is in this file, block by block:
  1. settings   - the lab CA, the name to ask, the timeout
  2. one query  - one small function per transport
  3. the check  - ask every transport once and report which ones answered
"""
import socket
import ssl
import sys
import time

import dns.message
import dns.query

# ---- 1. settings --------------------------------------------------------------------
CA = "/certs/ca.crt"                                    # lab CA from scripts/gen-certs.sh
NAME = sys.argv[1] if len(sys.argv) > 1 else "host1.bench.test"
TIMEOUT = 5


# ---- 2. one query per transport -----------------------------------------------------
def ip(host: str) -> str:
    """Resolve a container name to its lab address."""
    return socket.gethostbyname(host)


def classic(q):
    """Plain DNS over UDP."""
    return dns.query.udp(q, ip("resolver-classic"), timeout=TIMEOUT)


def dot(q):
    """DNS over TLS: trust the lab CA and check the resolver's name."""
    ctx = ssl.create_default_context(cafile=CA)
    return dns.query.tls(q, ip("resolver-dot"), port=853, timeout=TIMEOUT,
                         ssl_context=ctx, server_hostname="resolver-dot")


def doh(q):
    """DNS over HTTPS on the /dns-query endpoint."""
    return dns.query.https(q, "https://resolver-doh/dns-query", timeout=TIMEOUT, verify=CA)


def doq(q):
    """DNS over QUIC on UDP 853."""
    return dns.query.quic(q, ip("resolver-doq"), port=853, timeout=TIMEOUT,
                          verify=CA, server_hostname="resolver-doq")


TRANSPORTS = {"classic": classic, "dot": dot, "doh": doh, "doq": doq}


# ---- 3. the check -------------------------------------------------------------------


def main() -> int:
    """Query every transport once; exit non-zero if any of them failed."""
    failed = 0
    for label, fn in TRANSPORTS.items():
        q = dns.message.make_query(NAME, "A")
        t0 = time.perf_counter()
        try:
            r = fn(q)
            ms = (time.perf_counter() - t0) * 1000
            answers = [rr.to_text() for rrset in r.answer for rr in rrset]
            ok = r.rcode() == 0 and bool(answers)
            print(f"[{'OK' if ok else 'FAIL'}] {label:8s} {ms:7.1f} ms  {answers}")
            failed += 0 if ok else 1
        except Exception as e:  # noqa: BLE001 - report the failure and keep going
            print(f"[FAIL] {label:8s} {type(e).__name__}: {e}")
            failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
