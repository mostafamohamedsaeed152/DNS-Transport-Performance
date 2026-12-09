#!/usr/bin/env python3
"""Smoke test: resolve one name over every transport and print latency.

Run inside the client container:  python smoke_test.py
"""
import socket
import ssl
import sys
import time

import dns.message
import dns.query

CA = "/certs/ca.crt"
NAME = sys.argv[1] if len(sys.argv) > 1 else "host1.bench.test"
TIMEOUT = 5


def ip(host: str) -> str:
    return socket.gethostbyname(host)


def classic(q):
    return dns.query.udp(q, ip("resolver-classic"), timeout=TIMEOUT)


def dot(q):
    ctx = ssl.create_default_context(cafile=CA)
    return dns.query.tls(q, ip("resolver-dot"), port=853, timeout=TIMEOUT,
                         ssl_context=ctx, server_hostname="resolver-dot")


def doh(q):
    return dns.query.https(q, "https://resolver-doh/dns-query", timeout=TIMEOUT, verify=CA)


def doq(q):
    return dns.query.quic(q, ip("resolver-doq"), port=853, timeout=TIMEOUT,
                          verify=CA, server_hostname="resolver-doq")


TRANSPORTS = {"classic": classic, "dot": dot, "doh": doh, "doq": doq}


def main() -> int:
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
        except Exception as e:  # noqa: BLE001
            print(f"[FAIL] {label:8s} {type(e).__name__}: {e}")
            failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
