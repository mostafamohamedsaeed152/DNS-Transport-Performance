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
| `client` | kdig, dig, `q`, Python + dnspython | – | `NET_ADMIN` for `tc netem` |
| `dashboard` | same image as `client` | 8080 | Web UI, `NET_ADMIN` for `tc netem` |

Host ports (debugging from your machine): 8080 (dashboard), 5301 (Do53), 8531 (DoT), 8443 (DoH), 8532/udp (DoQ).

## Project layout

Every folder has one job. Where a folder has its own README, that is the place to look
for its detail.

```
docker-compose.yml          the six containers and the lab network
Makefile                    certs, build, up, smoke, test, shell, clean
client/Dockerfile           the measurement toolbox image (also used by the dashboard)
services/auth/              NSD config and the bench.test zone
services/unbound/           classic.conf, dot.conf, doh.conf (one per transport)
scripts/gen-certs.sh        lab CA plus one server certificate for all resolver names
scripts/smoke-test.sh       one query per transport from the client container
harness/                    the measurement code (see harness/README.md)
  bench.py                  the benchmark: cold vs warm connections, CSV per query
  overhead.py               packet and byte counts captured with tcpdump
  smoke_test.py             one query per transport, with timing
dashboard/                  the web page and its API
  server.py                 JSON API + static file server
  dataset.py                dataset parsing and cleaning (unit-tested)
  static/                   index.html, style.css, app.js
  datasets/                 built-in datasets shipped with the repo (read-only)
tests/                      unit tests, no Docker needed
experiments/                one-off scripts kept as evidence (see experiments/README.md)
results/                    benchmark output (see results/README.md)
  reference/                the runs the report quotes
docs/                       written notes that are not code (see docs/README.md)
datasets/                   datasets saved from the dashboard (writable, mounted at /datasets)
```

The three Python folders are separate on purpose: `harness/` produces the numbers,
`dashboard/` shows them, `tests/` checks the cleaning rules. `experiments/` and `docs/`
hold what was learned, not what runs.

## Quick start

Requirements: Docker + Docker Compose v2, `openssl`, `make`.

```bash
make up        # generates lab certs, builds images, starts everything
make smoke     # one query per transport
make test      # unit tests for the dataset cleaner, in tests/ (no Docker needed)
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

## Dashboard

Open `http://localhost:8080` after starting the stack. The page opens on a chooser with two
options and shows only the one you pick; the other is not on the page at all, so nothing is
stacked. Each one is a complete job on its own:

- **One domain, every transport**: the domain box starts on `google.com`. Tick the transports
  to measure, run them, and read the comparison off one chart (latency, bytes or packets) and
  two tables, with the latency of every single query underneath and the answer each resolver
  returned. **Save CSV** exports the run. The transport cards are the selection: a ticked card
  is measured, an unticked one is not.
- **Dataset**: a saved, built-in or imported file shown read-only, the defaults a blank cell
  falls back to, its own run, its results table, the dataset-wide overhead, and the two save
  actions, which appear once a run has finished.

Once a section is showing, the two options shrink into a switch bar that stays at the top
of the page, so you can change section without reloading. A section is built the first time
it is chosen and kept while it is off the page, so switching back and forth keeps the
domain, the ticks, the results and the tables you already had. Every page load starts on the
chooser again; nothing is remembered between loads.

The **Network conditions** card belongs to the section on screen: it moves with the
section and applies `tc netem` delay and loss towards the four resolvers only, so the
dashboard's own replies to your browser are never delayed. It re-reads the applied setting
every time a section is opened, so neither section can show a value the other left behind.

## Dashboard datasets

A dataset is a list of domains to measure one after another. Choose a built-in or saved
dataset from the list, or import a CSV/text file, then press **Run dataset**. The rows are
shown read-only: a dataset comes from a file, and the page never edits it. Pressing
**Choose a file…** says what the file must hold: a `domain` column, with `runs`, `transport`
and `mode` optional. A blank cell in the table is a dash, because blank means "use the
defaults below", not a value.

**Save dataset** (which keeps the rows in `datasets/`) and **Save dataset results** (the CSV)
sit with the results and appear only once a run has finished, so neither can be pressed for
a dataset that has not run.

Columns are `domain` plus optional `runs`, `transport` and `mode`. Headers are optional and
plain one-domain-per-line files work. Header aliases such as `hostname`, `repeats`,
`DNS type` and `test mode` are accepted. Transport values can be Do53, DoT, DoH or DoQ;
mode values are `cold` or `warm`.

Cleaning happens on the server every time a file is imported or a dataset is saved:

- a row without a usable domain is dropped, whatever else it holds;
- a repeat count outside 1-1000, or an unknown transport or mode, drops that row;
- rows that repeat the same query are merged, while rows that deliberately name a
  different transport or mode are kept side by side.

A bad row never loses the file: the valid rows are kept and the import report lists every
dropped row with its line number and the reason. Blank cells fall back to the Dataset
section's own **Defaults for blank cells**: blank `runs` uses that repeat count, blank
`mode` uses that test mode, blank `transport` measures every transport ticked there. A row
that fills a cell always wins over the default.

**Overhead is measured once per transport for the whole dataset**, not once per row. A
capture costs about 5 s per transport and the figure belongs to the transport (handshake
size, bytes per query), so the run samples it from the first valid domain and every row
that uses that transport reports the same figures. They appear in the run's summary under
the results table and in the saved CSV (`overhead_*` columns, with `overhead_sampled_from`
naming the domain). Untick "Measure overhead" to skip it entirely.

Built-in datasets in `dashboard/datasets/`:

- `starter.csv` - three domains with everything defaulted: the smallest possible run.
- `five-minute-demo.csv` - five real domains (github.com, wikipedia.org, cloudflare.com,
  mozilla.org, google.com) on all four transports, 280 runs each, cold and warm. It is
  sized to take about five minutes including the overhead captures, so it is the one to
  run before a demo. Every name in it resolves from a public resolver, so a demo run
  measures the transport rather than a lookup failure.

User datasets are saved in `datasets/`; add curated CSV files to `dashboard/datasets/` to
ship extra built-in examples.

## Known confounds (write these down in the paper)

- **DoQ goes through an extra hop.** dnsproxy forwards to `resolver-classic`, while DoT/DoH are
  terminated by Unbound itself. For a fair comparison, later put dnsproxy in front of Unbound for
  *all* transports (or check whether your Unbound build supports DoQ natively).
- **Cold DoT includes an Unbound stall.** Unbound sends two TLS session tickets and then waits
  for the client's ACK; Linux delays that ACK about 40 ms. `bench.py` enables quick-ack, which
  reduces it but does not remove it, so part of cold DoT is a server quirk, not the handshake.
- Resolvers have identical cache sizes but separate caches; flush or use unique names for cold-cache runs.
- Docker bridge latency is ~0; use `tc netem` in the client to emulate RTT and loss.
- Self-signed lab CA: handshake cost is real, but no OCSP/CT/real-world cert chain length.

## Status

Done:

1. [x] Lab skeleton (this repo)
2. [x] Verify every transport works (`make smoke`)
3. [x] Harness: `bench.py` (cold vs warm connection, N queries, CSV output)
4. [x] Network impairment (latency / loss via `tc netem`)
5. [x] Packet captures + overhead analysis (bytes per query, handshake RTTs)
6. [x] Analysis and plots, then results discussion (Week 10)
7. [x] Dashboard: one domain over several transports, datasets
8. [x] Dataset-wide overhead: measured once per transport for the whole dataset and shown in
       the run summary and the saved CSV
9. [x] Dashboard opens on a chooser: one section on the page at a time, switched from a bar
       that stays at the top, with each section keeping its state while it is away
10. [x] Dashboard tidied: the grey helper paragraphs are gone, the domain box starts on
        google.com, datasets are imported and shown read-only instead of edited in a box,
        and the save actions appear only after a run

Next:

- [ ] Long runs as background jobs with progress and cancel, so a big dataset does not hold
      one HTTP request open.
- [ ] A local forwarding resolver so ordinary plain-DNS traffic on the machine is encrypted
      on the way out, which is the doctor's suggestion made concrete.
- [ ] Bind the dashboard to `127.0.0.1:8080` instead of every interface.
- [ ] A "prove the encryption" button that captures a query and shows whether the name
      appears in the packets.

See [CONTRIBUTING.md](CONTRIBUTING.md) for branch workflow and ownership.
