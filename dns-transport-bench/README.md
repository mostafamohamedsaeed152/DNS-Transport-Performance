# DNS Transport Comparison Lab

Comparing **classic DNS (UDP/TCP 53)**, **DNS over TLS**, **DNS over HTTPS** and **DNS over QUIC**
in a reproducible Docker environment (12-week networking course project).

## Architecture

```
                      172.30.0.0/24 (docker bridge "dnsnet")

  client ──UDP/TCP 53──▶ resolver-classic (Unbound)  .11 ─┐
  .20    ──TLS 853────▶ resolver-dot     (Unbound)  .12 ─┤
         ──HTTPS 443──▶ resolver-doh     (Unbound)  .13 ─┼──▶ auth (NSD, zone bench.test) .10
         ──QUIC 853───▶ resolver-doq     (dnsproxy) .14 ─┘     (doq forwards via resolver-classic)
```

| Service | Software | Port | Notes |
|---|---|---|---|
| `auth` | NSD | 53 | Authoritative for `bench.test` (`host1`..`host250`, `www`, `big` TXT) |
| `resolver-classic` | Unbound | 53 udp/tcp | Baseline |
| `resolver-dot` | Unbound | 853 tcp | RFC 7858 |
| `resolver-doh` | Unbound | 443 tcp, `/dns-query` | RFC 8484 |
| `resolver-doq` | AdGuard dnsproxy | 853 udp | RFC 9250 |
| `client` | kdig, dig, `q`, Python + dnspython | – | `NET_ADMIN` for `tc netem` later |

Host ports (debugging from your machine): 5301 (Do53), 8531 (DoT), 8443 (DoH), 8532/udp (DoQ).

## Quick start

Requirements: Docker + Docker Compose v2, `openssl`, `make`.

```bash
make up        # generates lab certs, builds images, starts everything
make smoke     # one query per transport
make shell     # shell inside the client container
make logs s=resolver-dot
make down
```

Manual queries from the client container:

```bash
dig +short @resolver-classic host1.bench.test
kdig +tls   +tls-ca=/certs/ca.crt +tls-hostname=resolver-dot @resolver-dot host1.bench.test
kdig +https=/dns-query +tls-ca=/certs/ca.crt +tls-hostname=resolver-doh @resolver-doh host1.bench.test
python /harness/smoke_test.py
```

## Known confounds (write these down in the paper)

- **DoQ goes through an extra hop.** dnsproxy forwards to `resolver-classic`, while DoT/DoH are
  terminated by Unbound itself. For a fair comparison, later put dnsproxy in front of Unbound for
  *all* transports (or check whether your Unbound build supports DoQ natively).
- Resolvers have identical cache sizes but separate caches; flush or use unique names for cold-cache runs.
- Docker bridge latency is ~0; use `tc netem` in the client to emulate RTT and loss.
- Self-signed lab CA: handshake cost is real, but no OCSP/CT/real-world cert chain length.

## Roadmap

1. [x] Lab skeleton (this repo)
2. [ ] Verify every transport works (`make smoke`)
3. [ ] Harness: `bench.py` (cold vs warm connection, N queries, CSV output)
4. [ ] Network impairment (latency / loss via `tc netem`)
5. [ ] Packet captures + overhead analysis (bytes per query, handshake RTTs)
6. [ ] Analysis and plots, then results discussion (Week 10)

See [CONTRIBUTING.md](CONTRIBUTING.md) for branch workflow and ownership.
