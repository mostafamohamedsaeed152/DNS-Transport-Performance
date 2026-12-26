#!/usr/bin/env python3
"""Dashboard backend: measures one domain over Do53 / DoT / DoH / DoQ and serves the page.

It runs inside the client container, so it has the same DNS libraries, the same
certificates and the same `tc` access as the benchmark harness. That is deliberate:
dashboard numbers and report numbers are produced by the same code path.

JSON endpoints:
  GET  /api/health                                  liveness check
  GET  /api/netem                                   current added delay / loss
  POST /api/netem   {"delay_ms": 50, "loss_pct": 1} apply delay and loss (both 0 clears)
  GET  /api/compare?name=google.com&runs=5&transports=dot,doq&mode=both&overhead=1
  GET  /api/overhead?name=google.com&transports=dot,doh
                                                    packets and bytes once per transport
  GET  /api/datasets                                built-in and saved datasets, already cleaned
  POST /api/datasets/clean  {"text": "..."}         clean pasted/imported text, report bad rows
  POST /api/datasets/save   {"name": "...", "rows": [...]}

Anything else is served from the static folder (the page itself).

Measurement rules, identical to harness/bench.py:
  cold = a new connection per query; the timer stops when the answer arrives, so
         closing the connection is not counted
  warm = one reused connection; only the query is timed
  Before timing, each name is asked once (untimed) so recursion and cache misses are
  not blamed on the transport.

What is in this file, block by block:
  1. configuration        - port, interface, folders, the four resolvers, the locks
  2. one measurement      - prime, cold series, warm series, and the summary of each
  3. overhead             - packets and bytes, once per transport
  4. a comparison         - every requested transport, in turn
  5. datasets on disk     - listing, cleaning a file, writing rows back out
  6. network conditions   - tc netem towards the resolvers only
  7. parsing              - the few query-string values the API accepts
  8. the HTTP handler     - JSON API first, static files for everything else
"""
import csv
import io
import json
import os
import re
import statistics
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import bench  # /harness/bench.py, on PYTHONPATH: the shared connect()/check() code
import overhead  # /harness/overhead.py: packet capture with tcpdump
from dataset import NAME_RE, RUNS_LIMIT, clean_dataset

# ---- 1. configuration ---------------------------------------------------------------
PORT = int(os.environ.get("PORT", "8080"))
IFACE = os.environ.get("IFACE", "eth0")                       # interface tc netem acts on
STATIC = os.environ.get("STATIC_DIR", "/dashboard/static")     # the page files
BUILTIN_DATASETS = os.path.join(os.path.dirname(__file__), "datasets")  # shipped, read-only
DATASET_DIR = os.environ.get("DATASET_DIR", os.path.join(os.path.dirname(__file__), "saved-datasets"))

# The four resolvers, in the order they appear in the UI. netem is applied to these
# addresses only, and the labels are what the user reads in the results tables.
RESOLVER_IPS = ["172.30.0.11", "172.30.0.12", "172.30.0.13", "172.30.0.14"]
LABELS = {"classic": "Do53 (UDP 53)", "dot": "DoT (TLS 853)", "doh": "DoH (HTTPS 443)", "doq": "DoQ (QUIC 853)"}

# One measurement at a time: two runs in parallel would compete for CPU and for the
# network queue, and both sets of numbers would be wrong.
RUN_LOCK = threading.Lock()
# Guards the dataset folder against a save landing while a listing is being read.
DATASET_LOCK = threading.Lock()
# What the user last applied, so the page can show the current network state.
NETEM = {"delay_ms": 0, "loss_pct": 0.0}


# ---- 2. one measurement -------------------------------------------------------------
def stats(vals):
    """Summary of one series of timings, or None when every query failed."""
    if not vals:
        return None
    s = sorted(vals)
    return {"median": round(statistics.median(s), 2), "min": round(s[0], 2), "max": round(s[-1], 2),
            "mean": round(statistics.mean(s), 2)}


def timed_query(send, name):
    """Send one query and time it. The timer wraps the query only, not the setup."""
    t0 = time.perf_counter()
    r = send(name)
    return r, (time.perf_counter() - t0) * 1000


def prime(transport, name, timeout, out):
    """Ask the name once, untimed, so recursion is not blamed on the transport.

    A real domain may need recursion here, so this gets a generous timeout. Returns
    False when the transport could not answer at all, which ends the measurement.
    """
    try:
        send, close = bench.connect(transport, max(timeout, 10))
        try:
            r = send(name)
        finally:
            close()
        out["rcode"] = r.rcode()
        out["answers"] = [rr.to_text() for rrset in r.answer for rr in rrset][:8]
        out["ttl"] = r.answer[0].ttl if r.answer else None
        return True
    except Exception as e:  # noqa: BLE001 - any failure here means the transport is unusable
        out["errors"].append(f"prime: {type(e).__name__}: {e}"[:160])
        return False


def measure_cold(transport, name, runs, timeout, out):
    """A fresh connection per query. The timer stops before close(), so teardown is free."""
    vals, fails = [], 0
    for _ in range(runs):
        try:
            t0 = time.perf_counter()
            send, close = bench.connect(transport, timeout)
            try:
                r = send(name)
                ms = (time.perf_counter() - t0) * 1000
            finally:
                try:
                    close()
                except Exception:  # noqa: BLE001 - a failed close must not lose the sample
                    pass
            if bench.check(r)[0]:
                vals.append(ms)
            else:
                fails += 1
        except Exception as e:  # noqa: BLE001
            fails += 1
            out["errors"].append(f"cold: {type(e).__name__}"[:60])
    out["cold"] = {"samples": [round(v, 2) for v in vals], "failed": fails, **(stats(vals) or {})}


def measure_warm(transport, name, runs, timeout, out):
    """One connection, an untimed first query, then the timed queries on it."""
    vals, fails = [], 0
    try:
        send, close = bench.connect(transport, timeout)
        try:
            try:
                send(name)
            except Exception:  # noqa: BLE001 - the timed queries below report the real error
                pass
            for _ in range(runs):
                try:
                    r, ms = timed_query(send, name)
                    if bench.check(r)[0]:
                        vals.append(ms)
                    else:
                        fails += 1
                except Exception as e:  # noqa: BLE001
                    fails += 1
                    out["errors"].append(f"warm: {type(e).__name__}"[:60])
        finally:
            try:
                close()
            except Exception:  # noqa: BLE001
                pass
    except Exception as e:  # noqa: BLE001
        fails = runs
        out["errors"].append(f"warm connect: {type(e).__name__}: {e}"[:160])
    out["warm"] = {"samples": [round(v, 2) for v in vals], "failed": fails, **(stats(vals) or {})}


def measure(transport, name, runs, timeout, mode="both"):
    """Run one transport and return its timings, answer and errors.

    `mode` is "cold", "warm" or "both". Do53 has no connection to open, so it has no
    cold series and only a warm one, which is why its cold numbers come back empty.
    """
    out = {"transport": transport, "label": LABELS[transport], "cold": None, "warm": None,
           "rcode": None, "answers": [], "ttl": None, "errors": []}

    if not prime(transport, name, timeout, out):
        return out
    if transport != "classic" and mode in ("both", "cold"):
        measure_cold(transport, name, runs, timeout, out)
    if mode in ("both", "warm"):
        measure_warm(transport, name, runs, timeout, out)

    out["errors"] = sorted(set(out["errors"]))  # the same error can fire on every repeat
    return out


# ---- 3. overhead --------------------------------------------------------------------
def measure_overhead(transport, name):
    """Packets and bytes on the wire: one whole cold connection, then one warm query."""
    try:
        cp, cb, wp, wb = overhead.measure(transport, name, [name] * 10)
        return {"cold_packets": cp, "cold_bytes": cb, "warm_packets": round(wp, 1), "warm_bytes": round(wb, 1)}
    except Exception as e:  # noqa: BLE001 - overhead is optional, never fail the run for it
        return {"error": f"{type(e).__name__}: {e}"[:160]}


def measure_overhead_once(name, transports):
    """Packets and bytes for one domain on each transport, one capture each.

    This is the dataset-wide overhead: a capture is a property of the transport
    (handshake size, bytes per query), so one measurement per transport serves every
    dataset row that uses that transport. A 20-row dataset therefore pays for four
    captures instead of twenty, which is what the per-row version used to cost before
    its answer was thrown away.
    """
    return {"name": name, "netem": dict(NETEM), "results": [
        {"transport": t, "label": LABELS[t], "overhead": measure_overhead(t, name)}
        for t in transports
    ]}


# ---- 4. a comparison ----------------------------------------------------------------
def compare(name, runs, transports=("classic", "dot", "doh", "doq"), with_overhead=False, timeout=5.0, mode="both"):
    """Measure each requested transport in turn and return them together."""
    results = []
    for t in transports:
        r = measure(t, name, runs, timeout, mode)
        # Only worth capturing packets for a transport that answered at all.
        if with_overhead and r["rcode"] is not None:
            r["overhead"] = measure_overhead(t, name)
        results.append(r)
    return {"name": name, "runs": runs, "netem": dict(NETEM), "results": results}


# ---- 5. datasets on disk ------------------------------------------------------------
def clean_file(path):
    """Read one dataset file and return its cleaned rows and per-line errors."""
    with open(path, "r", encoding="utf-8-sig", newline="") as dataset_file:
        return clean_dataset(dataset_file.read())


def dataset_listing():
    """List every dataset the page can offer, with its rows already cleaned.

    Two sources: `dashboard/datasets/` ships with the repo and is mounted read-only,
    and the writable `datasets/` folder holds whatever the user saved. The id prefix
    keeps the two apart in the browser.
    """
    datasets = []
    with DATASET_LOCK:
        for folder, prefix, source in (
            (BUILTIN_DATASETS, "builtin-", "built-in"),
            (DATASET_DIR, "saved-", "saved"),
        ):
            if not os.path.isdir(folder):
                continue
            for filename in sorted(os.listdir(folder)):
                if not filename.lower().endswith(".csv"):
                    continue
                path = os.path.join(folder, filename)
                if not os.path.isfile(path):
                    continue
                datasets.append({
                    "id": prefix + filename[:-4],
                    "name": filename[:-4],
                    "source": source,
                    **clean_file(path),
                })
    return datasets


def rows_as_csv(rows):
    """Write rows back out in the canonical column order, so saved files are uniform."""
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["domain", "runs", "transport", "mode"])
    for row in rows:
        runs = row.get("runs")
        writer.writerow([row["domain"], "" if runs is None else runs, row.get("transport", ""), row.get("mode", "")])
    return stream.getvalue()


# ---- 6. network conditions (tc netem) -----------------------------------------------
# netem is applied ONLY to packets going to the four resolver IPs. Put on the whole
# interface it would also delay and drop the dashboard's own replies to the browser.
def sh(cmd):
    """Run a shell command and return the finished process (never raises)."""
    return subprocess.run(cmd, shell=True, capture_output=True, text=True)


def clear_netem():
    """Remove any queue we set up before. Fails harmlessly when there is none."""
    sh(f"tc qdisc del dev {IFACE} root")
    NETEM.update(delay_ms=0, loss_pct=0.0)


def netem_commands(delay_ms, loss_pct):
    """The tc commands that shape resolver-bound traffic only.

    A priority queue with three bands: normal traffic keeps band 1, resolver-bound
    traffic is filtered into band 3, and netem only shapes band 3.
    """
    return [
        f"tc qdisc add dev {IFACE} root handle 1: prio bands 3 priomap 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1",
        f"tc qdisc add dev {IFACE} parent 1:3 handle 30: netem delay {delay_ms}ms loss {loss_pct}%",
    ] + [f"tc filter add dev {IFACE} protocol ip parent 1: prio 3 u32 match ip dst {ip}/32 flowid 1:3"
         for ip in RESOLVER_IPS]


def set_netem(delay_ms, loss_pct):
    """Apply delay/loss towards the resolvers. Returns None on success, else an error string."""
    clear_netem()
    if delay_ms <= 0 and loss_pct <= 0:
        return None

    for c in netem_commands(delay_ms, loss_pct):
        r = sh(c)
        if r.returncode != 0:
            sh(f"tc qdisc del dev {IFACE} root")  # do not leave a half-built queue behind
            return f"{c} -> {r.stderr.strip()}"
    NETEM.update(delay_ms=delay_ms, loss_pct=loss_pct)
    return None


# ---- 7. parsing ---------------------------------------------------------------------
def parse_name(value):
    """Normalise a domain from a query string; "" when it is not a usable name."""
    name = (value or "").strip().lower().rstrip(".")
    return name if name and NAME_RE.fullmatch(name) else ""


def parse_transports(value):
    """Keep the transport names the API knows, in the order they were asked for."""
    return [t for t in (value or "").split(",") if t in LABELS]


def parse_runs(value):
    """Read the repeat count from a query string, or None when it is not a number."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


# ---- 8. the HTTP handler ------------------------------------------------------------
class H(BaseHTTPRequestHandler):
    """Request handler: JSON API first, static files for everything else."""

    # -- plumbing --
    def log_message(self, fmt, *a):
        print("%s %s" % (self.address_string(), fmt % a), flush=True)

    def send_json(self, obj, code=200):
        """Write one JSON response with the right length header."""
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        """Read and parse the JSON body once, with a size cap so an upload cannot exhaust memory."""
        n = int(self.headers.get("Content-Length", "0"))
        if not 0 < n <= 2 * 1024 * 1024:
            raise ValueError("request body must be between 1 byte and 2 MiB")
        body = json.loads(self.rfile.read(n))
        if not isinstance(body, dict):
            raise ValueError("JSON body must be an object")
        return body

    def serve_static(self, path):
        """Serve a page file from STATIC; nothing outside that folder is ever read."""
        path = "index.html" if path in ("/", "") else path.lstrip("/")
        root = os.path.abspath(STATIC)
        full = os.path.normpath(os.path.join(root, path))
        if not (full == root or full.startswith(root + os.sep)) or not os.path.isfile(full):
            return False
        ctype = {"html": "text/html", "js": "text/javascript", "css": "text/css"}.get(
            full.rsplit(".", 1)[-1], "application/octet-stream")
        data = open(full, "rb").read()
        self.send_response(200)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
        return True

    # -- GET --
    def api_compare(self, q):
        """GET /api/compare: one domain over the requested transports."""
        # Validate everything before starting, so a bad request costs nothing.
        name = parse_name(q.get("name", [""])[0])
        runs = parse_runs(q.get("runs", ["5"])[0])
        if runs is None:
            return self.send_json({"error": "runs must be a number"}, 400)
        if not 1 <= runs <= RUNS_LIMIT:
            return self.send_json({"error": f"runs must be between 1 and {RUNS_LIMIT}"}, 400)
        if not name:
            return self.send_json({"error": "that is not a valid domain name"}, 400)

        ts = parse_transports(q.get("transports", ["classic,dot,doh,doq"])[0])
        if not ts:
            return self.send_json({"error": "no valid transport selected"}, 400)

        mode = q.get("mode", ["both"])[0].lower()
        if mode not in ("both", "cold", "warm"):
            return self.send_json({"error": "mode must be both, cold, or warm"}, 400)
        ov = q.get("overhead", ["0"])[0] == "1"

        # Refuse rather than queue: a queued run would start minutes later, and the
        # page would look frozen in the meantime.
        if not RUN_LOCK.acquire(blocking=False):
            return self.send_json({"error": "another measurement is running, try again in a moment"}, 429)
        try:
            return self.send_json(compare(name, runs, ts, ov, mode=mode))
        finally:
            RUN_LOCK.release()

    def api_overhead(self, q):
        """GET /api/overhead: the dataset-wide capture, one per transport."""
        # The page picks the domain (the first valid domain of the dataset). Same lock
        # as a measurement, because a capture and a timed run would disturb each other.
        name = parse_name(q.get("name", [""])[0])
        if not name:
            return self.send_json({"error": "that is not a valid domain name"}, 400)
        ts = parse_transports(q.get("transports", ["classic,dot,doh,doq"])[0])
        if not ts:
            return self.send_json({"error": "no valid transport selected"}, 400)
        if not RUN_LOCK.acquire(blocking=False):
            return self.send_json({"error": "another measurement is running, try again in a moment"}, 429)
        try:
            return self.send_json(measure_overhead_once(name, ts))
        finally:
            RUN_LOCK.release()

    def api_datasets(self):
        """GET /api/datasets: every dataset the page can offer, already cleaned."""
        try:
            return self.send_json({"datasets": dataset_listing()})
        except OSError as e:
            return self.send_json({"error": f"could not read datasets: {e}"}, 500)

    def do_GET(self):
        """Route a GET to the JSON API, then fall back to a static page file."""
        u = urlparse(self.path)
        q = parse_qs(u.query)

        if u.path == "/api/health":
            return self.send_json({"ok": True})
        if u.path == "/api/netem":
            return self.send_json(NETEM)
        if u.path == "/api/datasets":
            return self.api_datasets()
        if u.path == "/api/compare":
            return self.api_compare(q)
        if u.path == "/api/overhead":
            return self.api_overhead(q)

        if self.serve_static(u.path):
            return
        self.send_json({"error": "not found", "hint": "try /api/health or /api/compare?name=google.com"}, 404)

    # -- POST --
    def post_clean(self, body):
        """POST /api/datasets/clean: the cleaned rows plus what was dropped and why."""
        text = body.get("text")
        if not isinstance(text, str):
            return self.send_json({"error": "text must be a string"}, 400)
        result = clean_dataset(text)
        if len(result["rows"]) > 5000:
            return self.send_json({"error": "datasets may contain at most 5000 valid rows"}, 400)
        return self.send_json(result)

    def post_save(self, body):
        """POST /api/datasets/save: re-clean the rows, then write them to datasets/."""
        name = body.get("name")
        rows = body.get("rows")
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,59}", name.strip()):
            return self.send_json({"error": "dataset name must use letters, numbers, spaces, _ or -"}, 400)
        if not isinstance(rows, list) or not rows or len(rows) > 5000:
            return self.send_json({"error": "rows must contain between 1 and 5000 entries"}, 400)
        # Saving rewrites the rows through the same cleaner, so a hand-edited or stale
        # row cannot reach disk, and a file that would lose rows is refused.
        try:
            cleaned = clean_dataset(rows_as_csv(rows))
        except (KeyError, TypeError, ValueError):
            return self.send_json({"error": "dataset rows are invalid"}, 400)
        if cleaned["errors"]:
            return self.send_json({"error": "; ".join(cleaned["errors"])}, 400)
        if len(cleaned["rows"]) != len(rows):
            return self.send_json({"error": "dataset contains duplicate rows; clean it before saving"}, 400)

        slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
        filename = slug + ".csv"
        try:
            os.makedirs(DATASET_DIR, exist_ok=True)
            with DATASET_LOCK:
                with open(os.path.join(DATASET_DIR, filename), "w", encoding="utf-8", newline="") as dataset_file:
                    dataset_file.write(rows_as_csv(cleaned["rows"]))
        except OSError as e:
            return self.send_json({"error": f"could not save dataset: {e}"}, 500)
        return self.send_json({"id": "saved-" + slug, "name": name.strip(), "rows": cleaned["rows"]})

    def post_netem(self, body):
        """POST /api/netem: apply delay and loss, taking the run lock so tc cannot move mid-run."""
        try:
            delay = int(body.get("delay_ms", 0))
            loss = float(body.get("loss_pct", 0))
        except (ValueError, TypeError):
            return self.send_json({"error": "bad JSON"}, 400)
        if not (0 <= delay <= 1000 and 0 <= loss <= 50):
            return self.send_json({"error": "delay_ms must be 0-1000 and loss_pct 0-50"}, 400)
        with RUN_LOCK:
            err = set_netem(delay, loss)
        if err:
            return self.send_json({"error": "tc failed: " + err}, 500)
        return self.send_json(NETEM)

    def do_POST(self):
        """Route a POST to one of the three write endpoints."""
        path = urlparse(self.path).path
        handlers = {"/api/netem": self.post_netem, "/api/datasets/clean": self.post_clean,
                    "/api/datasets/save": self.post_save}
        if path not in handlers:
            return self.send_json({"error": "not found"}, 404)
        try:
            body = self.read_json()
        except (ValueError, TypeError, json.JSONDecodeError):
            return self.send_json({"error": "bad JSON"}, 400)
        return handlers[path](body)


if __name__ == "__main__":
    print(f"dashboard on :{PORT}", flush=True)
    # Threaded, so a long measurement does not block the page's other requests.
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
