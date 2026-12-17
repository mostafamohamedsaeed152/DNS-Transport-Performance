#!/usr/bin/env python3
"""Dashboard backend: runs one domain over Do53 / DoT / DoH / DoQ and returns timings.

Endpoints (JSON):
  GET  /api/health
  GET  /api/compare?name=example.com&runs=5&transports=dot,doq&overhead=1
                                                 (transports and overhead are optional)
  GET  /api/netem                               current delay / loss
  POST /api/netem   {"delay_ms": 50, "loss_pct": 1}   (both 0 = clear)

Uses the SAME connect() code as the benchmark (harness/bench.py), so dashboard numbers
and report numbers are measured the same way:
  cold = new connection per query, timer stops when the answer arrives (close not timed)
  warm = one reused connection, query only
Before timing, each transport asks the name once (untimed) so recursion/caching does not
get blamed on the transport.
"""
import json
import os
import re
import statistics
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import bench  # /harness/bench.py (PYTHONPATH)
import overhead  # /harness/overhead.py (packet capture with tcpdump)

PORT = int(os.environ.get("PORT", "8080"))
IFACE = os.environ.get("IFACE", "eth0")
STATIC = os.environ.get("STATIC_DIR", "/dashboard/static")
RESOLVER_IPS = ["172.30.0.11", "172.30.0.12", "172.30.0.13", "172.30.0.14"]
LABELS = {"classic": "Do53 (UDP 53)", "dot": "DoT (TLS 853)", "doh": "DoH (HTTPS 443)", "doq": "DoQ (QUIC 853)"}
NAME_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9_])?\.)*[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.?$")

RUN_LOCK = threading.Lock()  # one measurement at a time: parallel runs would disturb each other's timings
NETEM = {"delay_ms": 0, "loss_pct": 0.0}


def stats(vals):
    if not vals:
        return None
    s = sorted(vals)
    return {"median": round(statistics.median(s), 2), "min": round(s[0], 2), "max": round(s[-1], 2),
            "mean": round(statistics.mean(s), 2)}


def timed_query(send, name):
    t0 = time.perf_counter()
    r = send(name)
    return r, (time.perf_counter() - t0) * 1000


def measure(transport, name, runs, timeout):
    out = {"transport": transport, "label": LABELS[transport], "cold": None, "warm": None,
           "rcode": None, "answers": [], "ttl": None, "errors": []}

    # 1) untimed priming query (long timeout: first lookup of a real domain may recurse)
    try:
        send, close = bench.connect(transport, max(timeout, 10))
        try:
            r = send(name)
        finally:
            close()
        out["rcode"] = r.rcode()
        out["answers"] = [rr.to_text() for rrset in r.answer for rr in rrset][:8]
        out["ttl"] = r.answer[0].ttl if r.answer else None
    except Exception as e:  # noqa: BLE001
        out["errors"].append(f"prime: {type(e).__name__}: {e}"[:160])
        return out

    # 2) cold: new connection each time, stop timer before closing
    if transport != "classic":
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
                    except Exception:  # noqa: BLE001
                        pass
                if bench.check(r)[0]:
                    vals.append(ms)
                else:
                    fails += 1
            except Exception as e:  # noqa: BLE001
                fails += 1
                out["errors"].append(f"cold: {type(e).__name__}"[:60])
        out["cold"] = {"samples": [round(v, 2) for v in vals], "failed": fails, **(stats(vals) or {})}

    # 3) warm: one connection, untimed first query, then timed queries
    vals, fails = [], 0
    try:
        send, close = bench.connect(transport, timeout)
        try:
            try:
                send(name)
            except Exception:  # noqa: BLE001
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
    out["errors"] = sorted(set(out["errors"]))
    return out


def measure_overhead(transport, name):
    """Packets and bytes on the wire: one cold connection, and the average extra cost of a warm query."""
    try:
        cp, cb, wp, wb = overhead.measure(transport, name, [name] * 10)
        return {"cold_packets": cp, "cold_bytes": cb, "warm_packets": round(wp, 1), "warm_bytes": round(wb, 1)}
    except Exception as e:  # noqa: BLE001
        return {"error": f"{type(e).__name__}: {e}"[:160]}


def compare(name, runs, transports=("classic", "dot", "doh", "doq"), with_overhead=False, timeout=5.0):
    results = []
    for t in transports:
        r = measure(t, name, runs, timeout)
        if with_overhead and r["rcode"] is not None:
            r["overhead"] = measure_overhead(t, name)
        results.append(r)
    return {"name": name, "runs": runs, "netem": dict(NETEM), "results": results}


# ---- network conditions (tc netem) -------------------------------------------------
# netem is applied ONLY to packets going to the four resolver IPs. If we put it on the whole
# interface it would also delay/drop the dashboard's own replies to your browser.
def sh(cmd):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True)


def set_netem(delay_ms, loss_pct):
    sh(f"tc qdisc del dev {IFACE} root")  # clear any previous setup (error if none: ignore)
    NETEM.update(delay_ms=0, loss_pct=0.0)
    if delay_ms <= 0 and loss_pct <= 0:
        return None
    cmds = [
        f"tc qdisc add dev {IFACE} root handle 1: prio bands 3 priomap 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1",
        f"tc qdisc add dev {IFACE} parent 1:3 handle 30: netem delay {delay_ms}ms loss {loss_pct}%",
    ] + [f"tc filter add dev {IFACE} protocol ip parent 1: prio 3 u32 match ip dst {ip}/32 flowid 1:3"
         for ip in RESOLVER_IPS]
    for c in cmds:
        r = sh(c)
        if r.returncode != 0:
            sh(f"tc qdisc del dev {IFACE} root")
            return f"{c} -> {r.stderr.strip()}"
    NETEM.update(delay_ms=delay_ms, loss_pct=loss_pct)
    return None


class H(BaseHTTPRequestHandler):
    def log_message(self, fmt, *a):
        print("%s %s" % (self.address_string(), fmt % a), flush=True)

    def send_json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/api/health":
            return self.send_json({"ok": True})
        if u.path == "/api/netem":
            return self.send_json(NETEM)
        if u.path == "/api/compare":
            name = (q.get("name", [""])[0]).strip().lower().rstrip(".")
            try:
                runs = max(1, min(30, int(q.get("runs", ["5"])[0])))
            except ValueError:
                return self.send_json({"error": "runs must be a number"}, 400)
            if not name or not NAME_RE.match(name):
                return self.send_json({"error": "that is not a valid domain name"}, 400)
            ts = [t for t in q.get("transports", ["classic,dot,doh,doq"])[0].split(",") if t in LABELS]
            if not ts:
                return self.send_json({"error": "no valid transport selected"}, 400)
            ov = q.get("overhead", ["0"])[0] == "1"
            if not RUN_LOCK.acquire(blocking=False):
                return self.send_json({"error": "another measurement is running, try again in a moment"}, 429)
            try:
                return self.send_json(compare(name, runs, ts, ov))
            finally:
                RUN_LOCK.release()
        # static files (frontend, Stage 3)
        path = "index.html" if u.path in ("/", "") else u.path.lstrip("/")
        full = os.path.normpath(os.path.join(STATIC, path))
        if full.startswith(os.path.abspath(STATIC)) and os.path.isfile(full):
            ctype = {"html": "text/html", "js": "text/javascript", "css": "text/css"}.get(full.rsplit(".", 1)[-1], "application/octet-stream")
            data = open(full, "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", ctype + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        self.send_json({"error": "not found", "hint": "try /api/health or /api/compare?name=example.com"}, 404)

    def do_POST(self):
        if urlparse(self.path).path != "/api/netem":
            return self.send_json({"error": "not found"}, 404)
        try:
            n = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(n) or b"{}")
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


if __name__ == "__main__":
    print(f"dashboard on :{PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
