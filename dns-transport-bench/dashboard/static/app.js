'use strict';

/* ==========================================================================
   Dashboard front end

   The page is plain JavaScript with no framework: it renders the tables, the two
   kinds of chart and the dataset report from the JSON the backend returns.
   Everything the browser sends is measured by dashboard/server.py; this file only
   asks for it and draws the answer.

   The page opens on a chooser and then shows one section, never both:

     Section 1  One domain over the transports you tick: the transport cards are
                the selection, the chart and the tables compare them, Save CSV
                exports the run.
     Section 2  A dataset: a saved, built-in or imported file shown read-only, the
                defaults a blank cell falls back to, its own run, its results and
                the overhead measured once per transport for the whole run.

   Only the chosen section is in the document. Each section's markup lives in a
   <template>; the first time it is chosen it is cloned in, wired up once, and
   from then on the node is kept even while it is off the page. So switching back
   and forth keeps what was typed, run and drawn, and nothing is remembered across
   a page load: every load starts on the chooser.

   What is in this file, block by block:
     1. constants and helpers  - transports, formatting, DOM and CSV helpers
     2. page state and the API - what the page remembers, and one fetch wrapper
     3. network conditions     - the one card, moved into the section on screen
     4. Section 1              - build, run, and the four things it draws
     5. Section 2              - build, import, save, run and export
     6. the chooser            - putting one section on the page and swapping it
   ========================================================================== */

/* ---- 1. constants and helpers ---- */

/* The four transports, in the order they appear everywhere in the UI. */
const ORDER = ['classic', 'dot', 'doh', 'doq'];
const SHORT = {classic: 'Do53', dot: 'DoT', doh: 'DoH', doq: 'DoQ'};

/* One-line description of each transport, shown on the transport cards. */
const DESC = {
  classic: 'Plain DNS over UDP port 53. Not encrypted. No connection to set up.',
  dot: 'DNS over TLS (RFC 7858). TCP port 853, encrypted with TLS.',
  doh: 'DNS over HTTPS (RFC 8484). HTTPS on port 443, looks like web traffic.',
  doq: 'DNS over QUIC (RFC 9250). UDP port 853. Goes through an extra proxy hop in this lab.'
};

/* Short DOM helpers: query (optionally inside a node), create an element, create
   an SVG element. Every section is looked up inside its own node, because a
   section that is off the page must still be drawable. */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const el = (tag, attrs = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'text') e.textContent = v;
    else if (k === 'style') e.style.cssText = v;
    else e.setAttribute(k, v);
  }
  kids.forEach(k => e.append(k));
  return e;
};
const NS = 'http://www.w3.org/2000/svg';
const svg = (tag, attrs = {}, text) => {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (text != null) e.textContent = text;
  return e;
};

/* Number formatting: two decimals under 10 ms, one under 100, none above, and a
   dash for "no value" so an empty cell never looks like a zero. */
const fmt = v => v == null ? '–' : v >= 100 ? Math.round(v).toLocaleString() : v >= 10 ? v.toFixed(1) : v.toFixed(2);

/* Counts and byte totals: whole numbers above 100, one decimal below, so "2.2
   packets per query" keeps its fraction and "6,828 bytes" does not gain a ".00". */
const fmtCount = v => v == null ? '–' : v >= 100 ? Math.round(v).toLocaleString() : String(Math.round(v * 10) / 10);

/* Colour for a transport, from the CSS custom properties. */
const col = t => `var(--c-${t})`;

/* Axis labels: whole numbers where possible, one decimal at most, so the ticks on
   one axis look alike (0, 5, 10 rather than 0.00, 5.00, 10.0). */
const axisFmt = v => v >= 100 ? Math.round(v).toLocaleString() : String(Math.round(v * 10) / 10);

/* Round an axis maximum up to a readable number (1, 2, 2.5 or 5 times a power of
   ten), so the grid labels are 0 / 5 / 10 instead of 0 / 3.31 / 6.62. */
function niceMax(v) {
  if (!(v > 0)) return 1;
  const exp = Math.pow(10, Math.floor(Math.log10(v)));
  const n = v / exp;
  const step = n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10;
  return step * exp;
}

/* Quote one CSV cell. */
const csvCell = value => {
  const text = value == null ? '' : String(value);
  return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
};

/* Save a table as a CSV file through a temporary blob link. */
function downloadCsv(filename, head, rows) {
  const csv = [head, ...rows].map(row => row.map(csvCell).join(',')).join('\n');
  const url = URL.createObjectURL(new Blob([csv], {type: 'text/csv'}));
  const link = el('a', {href: url, download: filename});
  link.click();
  URL.revokeObjectURL(url);
}

/* ---- 2. page state and the API ---- */

/* Page state. `busy` mirrors the server's single-run lock: only one measurement
   may run at a time, because two would disturb each other's timings. It is shared
   by both sections, so a run left going in the section you switched away from
   still blocks a second one. */
const state = {
  results: {},         // last Section 1 run, keyed by transport
  busy: false,         // a measurement is running
  metric: 'lat',       // chart metric: lat | bytes | pkts
  datasets: [],        // datasets offered by the backend
  datasetRows: [],     // the loaded dataset: the rows that will run, cleaned by the server
  datasetResults: [],  // rows produced by the last dataset run
  datasetOverhead: {}, // overhead per transport for the last dataset run
  datasetOverheadSample: '' // the domain that overhead was sampled from
};

/* Fetch JSON from the backend and turn any failure into a readable message. */
async function api(path, opt) {
  let r;
  try { r = await fetch(path, opt); }
  catch (e) { throw new Error('Cannot reach the dashboard backend. Start it with:  docker compose up -d dashboard'); }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || `HTTP ${r.status}`);
  return j;
}

/* Caveats that apply to the numbers currently on screen. These are properties of the
   lab, not of the run, so they are shown with every result set. */
function noteFor(ts, delay) {
  const n = [];
  if (ts.includes('dot')) n.push('DoT cold is inflated by an Unbound quirk (it waits for the client\'s delayed ACK, about 40 ms), not by the TLS handshake.');
  if (ts.includes('doq')) n.push('DoQ goes through an extra proxy hop in this lab, so part of its cost is the lab\'s design.');
  if (!delay) n.push('With no added delay everything is local: differences of a millisecond or so are within measurement noise. Add delay to see round trips.');
  return n.join(' ');
}

/* Show or hide a caveat box. */
function setNote(e, text) { e.textContent = text; e.hidden = !text; }

/* The overhead block, when it was measured and did not fail. */
const okOv = r => r.overhead && !r.overhead.error ? r.overhead : null;

/* Replace a table's contents with a header row and body rows. */
function tableRows(tbl, head, rows) {
  tbl.replaceChildren();
  tbl.append(el('thead', {}, el('tr', {}, ...head.map(h => el('th', {text: h})))));
  tbl.append(el('tbody', {}, ...rows.map(r => el('tr', {}, ...r.map(c => el('td', {text: String(c)}))))));
}

/* ---- 3. network conditions ---- */

/* One card, built once from its template and moved into whichever section is on
   screen. There is a single tc setting behind it, so a copy per section could only
   let the two boxes disagree about what the lab is doing. */
const N = {};

/* Build the card and wire its two buttons. */
function buildNetem() {
  const node = $('#tpl-netem').content.firstElementChild.cloneNode(true);
  Object.assign(N, {
    node,
    delay: $('#delay', node),
    loss: $('#loss', node),
    apply: $('#apply', node),
    reset: $('#reset', node),
    status: $('#nstate', node)
  });

  N.apply.onclick = () => setNetem(N.delay.value, N.loss.value);
  N.reset.onclick = () => setNetem(0, 0);
  return node;
}

/* Show the delay/loss the backend currently has applied. */
function showNetem(n) {
  N.delay.value = n.delay_ms;
  N.loss.value = n.loss_pct;
  N.status.textContent = n.delay_ms || n.loss_pct
    ? `Active: +${n.delay_ms} ms delay, ${n.loss_pct}% loss.`
    : 'No added delay or loss.';
}

/* Ask the backend to apply delay/loss, then show what it accepted. */
async function setNetem(d, l) {
  try { showNetem(await api('/api/netem', {method: 'POST', body: JSON.stringify({delay_ms: +d, loss_pct: +l})})); }
  catch (e) { N.status.textContent = e.message; }
}

/* Read the applied state back from the lab. Called every time a section is opened,
   so neither section can show a value the other left in the boxes while the lab is
   actually under something else. */
function syncNetem() {
  api('/api/netem').then(showNetem).catch(e => { N.status.textContent = e.message; });
}

/* ---- 4. Section 1: one domain over the ticked transports ---- */

/* Everything Section 1 draws into, captured from its own node when it is built. */
const S = {};

/* Which transports are ticked. All four start on. */
const sel = {classic: true, dot: true, doh: true, doq: true};

/* Build Section 1: clone its markup, collect its elements, wire it once. */
function buildSingle() {
  const node = $('#tpl-single').content.firstElementChild.cloneNode(true);
  Object.assign(S, {
    node,
    name: $('#name', node),
    runs: $('#runs', node),
    mode: $('#mode', node),
    ov: $('#ov', node),
    picker: $('#picker', node),
    run: $('#run', node),
    runStatus: $('#run-status', node),
    runCsv: $('#run-csv', node),
    err: $('#run-err', node),
    out: $('#run-out', node),
    metric: $('#metric', node),
    chart: $('#chart', node),
    tbl: $('#tbl', node),
    sum: $('#sum', node),
    note: $('#note', node),
    lat: $('#lat', node),
    plots: $('#plots', node),
    answers: $('#answers', node)
  });

  /* The four transport cards. Each is a toggle: aria-pressed says whether that
     transport will be measured, and clicking it flips that. */
  ORDER.forEach(t => {
    const b = el('button', {type: 'button', class: 'opt', 'aria-pressed': String(sel[t]), 'data-t': t},
      el('b', {}, el('i', {class: 'dot', style: `background:${col(t)}`}), SHORT[t], el('span', {class: 'tick', 'aria-hidden': 'true', text: '✓'})),
      el('span', {text: DESC[t]}));
    b.onclick = () => {
      sel[t] = !sel[t];
      b.setAttribute('aria-pressed', String(sel[t]));
    };
    S.picker.append(b);
  });

  S.run.onclick = runSingle;
  S.runCsv.onclick = saveSingleCsv;

  /* Switching the chart metric only redraws; it does not re-measure. */
  $$('button', S.metric).forEach(b => b.onclick = () => {
    state.metric = b.dataset.m;
    $$('button', S.metric).forEach(x => x.setAttribute('aria-checked', String(x === b)));
    drawCompare();
  });

  return node;
}

/* Read the form and return the settings to run with, or null after showing why not. */
function readSingleForm() {
  const chosen = ORDER.filter(t => sel[t]);
  if (state.busy) { S.err.textContent = 'Another measurement is already running.'; return null; }
  if (!chosen.length) { S.err.textContent = 'Tick at least one transport.'; return null; }

  const name = S.name.value.trim();
  if (!name) { S.err.textContent = 'Enter a domain name.'; return null; }
  const runs = Number(S.runs.value);
  if (!Number.isInteger(runs) || runs < 1 || runs > 1000) {
    S.err.textContent = 'Repeats must be a whole number from 1 to 1000.';
    return null;
  }
  return {chosen, name, runs, mode: S.mode.value, ov: S.ov.checked ? 1 : 0};
}

/* Run every ticked transport for the domain in the box, drawing each one as it
   arrives so the page is never blank for the length of the whole run. */
async function runSingle() {
  S.err.textContent = '';
  const form = readSingleForm();
  if (!form) return;

  state.busy = true;
  S.run.disabled = true;
  S.sum.textContent = '';
  setNote(S.note, '');
  state.results = {};
  S.out.hidden = false;
  drawAll();

  try {
    for (const t of form.chosen) {
      S.runStatus.textContent = `measuring ${SHORT[t]}…`;
      const d = await api(`/api/compare?name=${encodeURIComponent(form.name)}&runs=${form.runs}&transports=${t}&mode=${form.mode}&overhead=${form.ov}`);
      const r = d.results[0];
      r._netem = d.netem;          // keep the conditions with the result, for the CSV
      state.results[t] = r;
      drawAll();
    }
    S.runStatus.textContent = 'done';
    summary();
  } catch (e) {
    S.runStatus.textContent = '';
    S.err.textContent = e.message;
  } finally {
    state.busy = false;
    S.run.disabled = false;
  }
}

/* Redraw everything Section 1 shows for the results that have arrived so far. */
function drawAll() {
  drawCompare();
  fillTables();
  drawPlots();
  renderAnswers();
}

/* The transports that currently have a result, in page order. */
const got = () => ORDER.filter(t => state.results[t]).map(t => state.results[t]);

/* The value the chart should show for one series, given the chosen metric. */
function metricVal(r, which) {
  if (state.metric === 'lat') return r[which] ? r[which].median : null;
  const o = okOv(r);
  if (!o) return null;
  return o[`${which}_${state.metric === 'bytes' ? 'bytes' : 'packets'}`];
}

/* Draw the comparison bar chart: two bars (cold, warm) per transport. */
function drawCompare() {
  const box = S.chart;
  box.replaceChildren();

  const items = got();
  if (!items.length) {
    box.append(el('p', {class: 'empty', text: 'Tick the transports you want and press “Run”.'}));
    return;
  }

  const vals = items.flatMap(r => ['cold', 'warm'].map(g => metricVal(r, g))).filter(v => v != null);
  if (!vals.length) {
    // The two ways to get an empty chart are different, so say which one applies.
    box.append(el('p', {class: 'empty', text: state.metric === 'lat'
      ? 'No timings to show yet. Press “Run”.'
      : 'No overhead data. Tick “Measure overhead” and run again.'}));
    return;
  }

  box.append(barChart(items, vals));
}

/* Build the bar chart itself: grid, bars and one label per transport. */
function barChart(items, vals) {
  const unit = {lat: 'Median latency (ms)', bytes: 'Bytes on the wire', pkts: 'Packets'}[state.metric];
  const W = 900, H = 340, l = 64, r_ = 16, t = 30, b = 40, mx = niceMax(Math.max(...vals) * 1.08);
  const y = v => t + (H - t - b) * (1 - v / mx);
  const s = svg('svg', {viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': unit + ' by transport'});

  // Horizontal grid lines with value labels.
  for (let i = 0; i <= 4; i++) {
    const v = mx * i / 4;
    s.append(svg('line', {x1: l, x2: W - r_, y1: y(v), y2: y(v), class: 'gl'}),
             svg('text', {x: l - 8, y: y(v) + 4, 'text-anchor': 'end', class: 'm'}, axisFmt(v)));
  }
  s.append(svg('text', {x: l, y: 14, 'font-weight': '600'}, unit));

  // Group the bars under each transport name.
  const gw = (W - l - r_) / items.length, bw = Math.min(80, gw * 0.3);
  items.forEach((r, i) => {
    const x0 = l + gw * i + gw / 2 - bw - 2;
    [['cold', 'var(--cold)'], ['warm', col(r.transport)]].forEach(([g, c], k) => {
      const v = metricVal(r, g), xa = x0 + k * (bw + 4);
      if (v == null) {
        // Do53 has no cold series at all; say so rather than drawing a zero bar.
        if (g === 'cold' && r.transport === 'classic') {
          s.append(svg('text', {x: xa + bw / 2, y: y(0) - 8, 'text-anchor': 'middle', class: 'm'}, 'n/a'));
        }
        return;
      }
      s.append(svg('rect', {x: xa, y: y(v), width: bw, height: Math.max(0, y(0) - y(v)), fill: c, rx: 3}),
               svg('text', {x: xa + bw / 2, y: y(v) - 6, 'text-anchor': 'middle'}, fmt(v)));
    });
    s.append(svg('text', {x: l + gw * i + gw / 2, y: H - 14, 'text-anchor': 'middle', 'font-weight': '600'}, SHORT[r.transport]));
  });

  return s;
}

/* Fill the two tables: the comparison, then the latency spread. */
function fillTables() {
  fillCompareTable();
  fillSpreadTable();
}

/* The comparison table: one row per transport, with its timings and its overhead. */
function fillCompareTable() {
  tableRows(S.tbl,
    ['Transport', 'Cold ms', 'Warm ms', 'Cold bytes', 'Warm bytes/query', 'Cold packets', 'Warm packets/query'],
    got().map(r => {
      const o = okOv(r);
      // Counts and byte totals use fmtCount, the same as the dataset overhead table,
      // so one figure does not read "2.00" here and "2" further down the page.
      return [SHORT[r.transport], r.cold ? fmt(r.cold.median) : 'n/a', fmt(r.warm && r.warm.median),
        o ? fmtCount(o.cold_bytes) : '–', o ? fmtCount(o.warm_bytes) : '–',
        o ? fmtCount(o.cold_packets) : '–', o ? fmtCount(o.warm_packets) : '–'];
    }));
}

/* The latency-spread table: cold and warm on their own row, with mean, min and max. */
function fillSpreadTable() {
  const spread = s => s ? [fmt(s.median), fmt(s.mean), fmt(s.min), fmt(s.max)] : ['n/a', '', '', ''];
  tableRows(S.lat, ['Transport', 'Series', 'Median', 'Mean', 'Min', 'Max'],
    got().flatMap(r => [
      [SHORT[r.transport], 'Cold (new connection)', ...spread(r.cold)],
      [SHORT[r.transport], 'Warm (reused connection)', ...spread(r.warm)]
    ]));
}

/* One line naming the winner of each measure, plus the lab caveats. */
function summary() {
  const R = got();
  if (!R.length) return;

  const lines = [];
  const best = (label, fn, unit) => {
    const c = R.map(r => [fn(r), r]).filter(x => x[0] != null).sort((a, b) => a[0] - b[0]);
    if (c.length >= 2) lines.push(`${label}: ${SHORT[c[0][1].transport]} (${fmt(c[0][0])} ${unit})`);
  };
  best('Lowest warm latency', r => r.warm && r.warm.median, 'ms');
  best('Lowest cold latency', r => r.cold && r.cold.median, 'ms');
  best('Fewest bytes, cold', r => (okOv(r) || {}).cold_bytes, 'B');
  best('Fewest bytes per warm query', r => (okOv(r) || {}).warm_bytes, 'B');

  S.sum.textContent = lines.join('  ·  ');
  setNote(S.note, noteFor(R.map(r => r.transport), R[0]._netem.delay_ms));
}

/* Plot every measured query of one transport as a dot, with a bar at the median.
   A dot plot shows the spread and the outliers that a single average would hide. */
function plotFor(r) {
  const rows = [
    ['Cold', (r.cold || {}).samples || [], 'var(--cold)', !!r.cold],
    ['Warm', (r.warm || {}).samples || [], col(r.transport), true]
  ];
  const all = rows.flatMap(x => x[1]);
  if (!all.length) return el('p', {class: 'empty', text: 'No successful queries'});

  const W = 900, H = 190, l = 70, rr = 20, mx = niceMax(Math.max(...all) * 1.1);
  const x = v => l + (W - l - rr) * v / mx;
  const s = svg('svg', {viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': `Latency of every ${SHORT[r.transport]} query`});

  // Grid lines and their labels along the x axis (milliseconds).
  for (let i = 0; i <= 4; i++) {
    const v = mx * i / 4;
    s.append(svg('line', {x1: x(v), x2: x(v), y1: 10, y2: 140, class: 'gl'}),
             svg('text', {x: x(v), y: 158, 'text-anchor': 'middle', class: 'm'}, axisFmt(v)));
  }
  s.append(svg('text', {x: W - rr, y: 180, 'text-anchor': 'end', class: 'm'}, 'ms'));

  // One row per series; dots are staggered vertically so they do not overlap.
  rows.forEach(([lab, vals, c, hasConn], k) => plotRow(s, {lab, vals, c, hasConn}, 45 + k * 55, {x, l}));

  return s;
}

/* Draw one series of the dot plot: its label, its dots and its median line. */
function plotRow(s, {lab, vals, c, hasConn}, y, {x, l}) {
  s.append(svg('text', {x: l - 12, y: y + 4, 'text-anchor': 'end'}, lab));
  if (!vals.length) {
    s.append(svg('text', {x: l + 10, y: y + 4, class: 'm'}, hasConn ? '–' : 'n/a (no connection to set up)'));
    return;
  }
  vals.forEach((v, j) => s.append(svg('circle', {
    cx: x(v), cy: y + (j % 3 - 1) * 8, r: 5, fill: c, stroke: 'var(--card)', 'stroke-width': 1.5
  })));
  const med = [...vals].sort((a, b) => a - b)[Math.floor(vals.length / 2)];
  s.append(svg('line', {x1: x(med), x2: x(med), y1: y - 24, y2: y + 24, stroke: 'var(--ink)', 'stroke-width': 2}));
}

/* One plot per transport, each under its own heading. */
function drawPlots() {
  const box = S.plots;
  box.replaceChildren();
  const items = got();
  if (!items.length) { box.append(el('p', {class: 'empty', text: 'No results yet.'})); return; }

  items.forEach(r => {
    box.append(el('p', {class: 'plot-title'},
      el('i', {class: 'dot', style: `background:${col(r.transport)}`}), SHORT[r.transport]));
    box.append(plotFor(r));
  });
}

/* What each resolver actually answered, one line per transport. */
function renderAnswers() {
  const box = S.answers;
  const items = got();
  box.replaceChildren();
  if (!items.length) { box.append(el('p', {class: 'empty', text: 'No results yet.'})); return; }

  items.forEach(r => {
    const text = r.answers.length
      ? r.answers.join(', ')
      : (r.errors.length ? 'Error: ' + r.errors.join('; ') : 'rcode ' + r.rcode);
    box.append(el('p', {class: 'ans'},
      el('i', {class: 'dot', style: `background:${col(r.transport)}`}),
      el('b', {text: SHORT[r.transport] + ': '}),
      el('span', {class: 'mono', text})));
  });
}

/* Download Section 1 as a CSV, one row per transport, with the conditions. */
function saveSingleCsv() {
  const R = got();
  if (!R.length) { S.err.textContent = 'Run a comparison first.'; return; }

  const head = ['domain', 'delay_ms', 'loss_pct', 'transport', 'cold_median_ms', 'warm_median_ms',
    'cold_packets', 'cold_bytes', 'warm_packets_per_query', 'warm_bytes_per_query'];
  const name = S.name.value.trim();
  const rows = R.map(r => {
    const o = okOv(r) || {};
    return [name, r._netem.delay_ms, r._netem.loss_pct, SHORT[r.transport],
      r.cold && r.cold.median, r.warm && r.warm.median,
      o.cold_packets, o.cold_bytes, o.warm_packets, o.warm_bytes];
  });
  downloadCsv(`compare_${name}.csv`, head, rows);
}

/* ---- 5. Section 2: dataset import, cleanup, persistence, runs, export ---- */

/* Everything Section 2 draws into and reads from, captured from its own node. */
const D = {};

/* Which transports a row without a transport falls back to. All four start on. */
const dsSel = {classic: true, dot: true, doh: true, doq: true};

/* How a mode cell reads in a table. The short form keeps a row on one line on a
   phone; the Defaults card spells the same three choices out in full. */
const MODE_LABEL = {cold: 'Cold', warm: 'Warm', both: 'Both'};

/* Build Section 2: clone its markup, collect its elements, wire it once, then load
   the dataset list. */
function buildDataset() {
  const node = $('#tpl-dataset').content.firstElementChild.cloneNode(true);
  Object.assign(D, {
    node,
    list: $('#dataset-list', node),
    file: $('#dataset-file', node),
    guidance: $('#dataset-guidance', node),
    status: $('#dataset-status', node),
    rows: $('#dataset-rows', node),
    report: $('#dataset-report', node),
    dsRuns: $('#ds-runs', node),
    dsMode: $('#ds-mode', node),
    dsSel: $('#ds-sel', node),
    dsOv: $('#ds-ov', node),
    run: $('#dataset-run', node),
    runStatus: $('#dataset-run-status', node),
    results: $('#dataset-results', node),
    errors: $('#dataset-errors', node),
    overhead: $('#dataset-overhead', node),
    overheadNote: $('#dataset-overhead-note', node),
    overheadTable: $('#dataset-overhead-table', node),
    actions: $('#dataset-actions', node),
    name: $('#dataset-name', node),
    save: $('#dataset-save', node),
    csv: $('#dataset-csv', node)
  });

  /* The fallback transport toggles. */
  ORDER.forEach(t => {
    const b = el('button', {type: 'button', class: 'tog', 'aria-pressed': String(dsSel[t])},
      el('i', {class: 'dot', style: `background:${col(t)};margin-right:6px`}), SHORT[t]);
    b.onclick = () => {
      dsSel[t] = !dsSel[t];
      b.setAttribute('aria-pressed', String(dsSel[t]));
    };
    D.dsSel.append(b);
  });

  D.list.onchange = loadSelectedDataset;
  D.save.onclick = saveDataset;
  D.run.onclick = runDataset;
  D.csv.onclick = saveDatasetCsv;

  /* Import: say what the file must hold, then open the picker. The line stays on the
     page afterwards, so it is still there when the rows come in. */
  $$('.dataset-import-trigger', node).forEach(button => {
    button.onclick = () => { D.guidance.hidden = false; D.file.click(); };
  });
  D.file.onchange = importFile;

  /* Nothing is loaded yet, so Run dataset stays off until the list arrives. */
  syncRunButton();

  /* Fill the dataset dropdown and open the first dataset, once. */
  refreshDatasets().then(() => {
    if (state.datasets.length) {
      D.list.value = state.datasets[0].id;
      loadSelectedDataset();
    }
  }).catch(e => { D.status.textContent = e.message; });

  return node;
}

/* Draw the loaded dataset, read-only. A dataset comes from a built-in file, a saved
   one, or an imported file; the page never edits it, so the table has no inputs. A
   blank cell shows a dash, because blank means "use the defaults below", not a value. */
function renderDatasetRows() {
  const rows = state.datasetRows;
  D.rows.hidden = !rows.length;
  if (!rows.length) { D.rows.replaceChildren(); return; }

  tableRows(D.rows, ['Domain', 'Runs', 'Transport', 'Mode'], rows.map(r => [
    r.domain,
    r.runs == null ? '–' : r.runs,
    r.transport ? SHORT[r.transport] : '–',
    r.mode ? MODE_LABEL[r.mode] : '–'
  ]));
}

/* The two save actions belong to a finished run, so they appear only after one. */
function setDatasetActions(shown) { D.actions.hidden = !shown; }

/* Run dataset is only usable once there are rows: the list arrives from the backend
   a moment after the section is built, and a run with nothing loaded would only
   report that nothing is loaded. */
function syncRunButton() { D.run.disabled = state.busy || !state.datasetRows.length; }

/* Replace the dataset that will run. The results of the previous dataset go with it:
   they belong to rows that are no longer loaded, and the save actions are for the run
   that just finished, not for an older one. */
function setDatasetRows(rows, name) {
  state.datasetRows = rows || [];
  if (name != null) D.name.value = name;
  state.datasetResults = [];
  state.datasetOverhead = {};
  state.datasetOverheadSample = '';
  D.results.replaceChildren();
  D.errors.textContent = '';
  D.runStatus.textContent = '';
  D.overhead.hidden = true;
  D.overheadTable.replaceChildren();
  D.overheadNote.textContent = '';
  setDatasetActions(false);
  renderDatasetRows();
  syncRunButton();
}

/* Show what the cleaner did: rows kept, rows dropped with their line number and the
   reason, and duplicates merged. The report stays hidden when nothing was dropped,
   so a clean file does not grow a box it does not need. */
function renderDatasetReport(result) {
  const box = D.report;
  const dropped = result.errors || [];
  if (!dropped.length) {
    box.hidden = true;
    box.replaceChildren();
    box.classList.remove('bad');
    return;
  }

  const shown = dropped.slice(0, 12);
  box.replaceChildren(
    el('p', {class: 'report-head', text: `${dropped.length} row${dropped.length === 1 ? '' : 's'} dropped, ${result.rows.length} kept`}),
    el('ul', {class: 'report-list'}, ...shown.map(e => el('li', {text: e})))
  );
  if (dropped.length > shown.length) {
    box.append(el('p', {class: 'report-more', text: `…and ${dropped.length - shown.length} more.`}));
  }
  if (!result.rows.length) box.classList.add('bad');
  box.hidden = false;
}

/* Reload the dataset dropdown from the backend and optionally select one entry. */
async function refreshDatasets(selectId) {
  const response = await api('/api/datasets');
  state.datasets = response.datasets;
  D.list.replaceChildren(el('option', {value: '', text: 'Choose a dataset'}));
  state.datasets.forEach(d => D.list.append(el('option', {value: d.id, text: `${d.name} (${d.source})`})));
  if (selectId) D.list.value = selectId;
}

/* Open a chosen dataset: its rows come already cleaned from the backend. */
function loadSelectedDataset() {
  const selected = state.datasets.find(d => d.id === D.list.value);
  if (!selected) return;

  setDatasetRows(selected.rows, selected.name);
  renderDatasetReport(selected);
  D.status.textContent = selected.errors.length
    ? `${selected.rows.length} row(s) loaded; ${selected.errors.length} dropped when it was saved.`
    : `${selected.rows.length} domain row(s) loaded.`;
}

/* Import: read the file, let the backend clean it, keep every valid row, and say what
   was dropped. The file itself is the only way a dataset gets in. */
function importFile() {
  const file = D.file.files[0];
  if (!file) return;

  const reader = new FileReader();
  reader.onload = async () => {
    try {
      const result = await api('/api/datasets/clean', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({text: String(reader.result || '')})
      });
      renderDatasetReport(result);
      setDatasetRows(result.rows, file.name.replace(/\.[^.]+$/, ''));

      const dropped = (result.errors || []).length;
      if (!result.rows.length) {
        D.status.textContent = dropped
          ? `No valid rows: all ${dropped} row(s) were dropped.`
          : 'No valid domain rows found.';
        return;
      }
      D.status.textContent = `${file.name}: ${result.rows.length} row${result.rows.length === 1 ? '' : 's'} imported`
        + (dropped ? `, ${dropped} dropped.` : '.');
    } catch (e) {
      D.status.textContent = e.message;
    }
  };
  reader.onerror = () => { D.status.textContent = `Could not read ${file.name}.`; };
  reader.readAsText(file);
  D.file.value = '';   // so the same file can be chosen again
}

/* Save: the backend re-cleans the rows before writing them to datasets/. */
async function saveDataset() {
  const rows = state.datasetRows;
  if (!rows.length) { D.status.textContent = 'Choose or import a dataset first.'; return; }

  const name = D.name.value.trim();
  if (!name) { D.status.textContent = 'Enter a name before saving.'; return; }

  D.save.disabled = true;
  try {
    const result = await api('/api/datasets/save', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({name, rows})
    });
    await refreshDatasets(result.id);
    D.status.textContent = `Saved “${result.name}” with ${rows.length} row(s). Saving it again updates it.`;
  } catch (e) {
    D.status.textContent = e.message;
  } finally {
    D.save.disabled = false;
  }
}

/* Draw the dataset-wide overhead table: one row per transport, all sampled from the
   same domain. Hidden when the run measured no overhead. */
function renderDatasetOverhead() {
  const transports = ORDER.filter(t => state.datasetOverhead[t]);
  if (!transports.length) {
    D.overhead.hidden = true;
    D.overheadTable.replaceChildren();
    D.overheadNote.textContent = '';
    return;
  }

  D.overheadNote.textContent =
    `Measured once per transport, sampled from ${state.datasetOverheadSample}.`;

  tableRows(D.overheadTable,
    // The zero-width space lets a phone break the header at the slash instead of
    // inside a word, which is what keeps this table narrow enough to fit.
    ['Transport', 'Cold packets', 'Cold bytes', 'Warm packets\u200b/query', 'Warm bytes\u200b/query'],
    transports.map(t => {
      const o = state.datasetOverhead[t];
      // A failed capture is reported for its transport and never stops the run.
      if (!o || o.error) return [SHORT[t], 'failed: ' + ((o && o.error) || 'no result'), '', '', ''];
      return [SHORT[t], fmtCount(o.cold_packets), fmtCount(o.cold_bytes), fmtCount(o.warm_packets), fmtCount(o.warm_bytes)];
    }));
  D.overhead.hidden = false;
}

/* Measure overhead once per transport for the whole dataset, from the first valid
   domain. Overhead is a property of the transport (handshake size, bytes per query),
   not of the row, so one capture per transport serves every row that uses it. Returns
   an error message, or null when it worked. */
async function measureDatasetOverhead(transports, sampleDomain) {
  state.datasetOverhead = {};
  state.datasetOverheadSample = sampleDomain;

  // The checkbox is the only thing that decides whether overhead is measured at all.
  if (!D.dsOv.checked) { renderDatasetOverhead(); return null; }

  const wanted = ORDER.filter(t => transports.includes(t));
  if (!wanted.length) { renderDatasetOverhead(); return null; }

  D.runStatus.textContent =
    `Measuring overhead once per transport (${wanted.map(t => SHORT[t]).join(', ')}) from ${sampleDomain}...`;
  try {
    const data = await api(`/api/overhead?name=${encodeURIComponent(sampleDomain)}&transports=${wanted.join(',')}`);
    data.results.forEach(r => { state.datasetOverhead[r.transport] = r.overhead; });
    renderDatasetOverhead();
    return null;
  } catch (e) {
    // Overhead is optional: say it failed and still run the timings.
    renderDatasetOverhead();
    return `Overhead not measured: ${e.message}`;
  }
}

/* Turn the loaded rows into the list of measurements to run.

   Each row is measured on its own transport, or on every ticked fallback transport
   when the row leaves that cell blank. The repeat count and mode are fallbacks too,
   so they are only required for rows that need them. Building the whole list first
   lets the progress line count down and tells the overhead step which transports
   this run will use.
 */
function buildPlan(rows) {
  // The fallback repeat count is only needed by rows without their own count.
  const needsFallbackRuns = rows.some(row => row.runs == null);
  const fallbackRuns = Number(D.dsRuns.value);
  if (needsFallbackRuns && (!Number.isInteger(fallbackRuns) || fallbackRuns < 1 || fallbackRuns > 1000)) {
    throw new Error('Some rows have no repeat count: set Repeats to a whole number from 1 to 1000, or add a runs column.');
  }

  const fallbackTransports = ORDER.filter(t => dsSel[t]);
  if (rows.some(row => !row.transport) && !fallbackTransports.length) {
    throw new Error('Tick at least one transport for rows without a transport.');
  }
  const fallbackMode = D.dsMode.value;

  const plan = [];
  for (const row of rows) {
    const transports = row.transport ? [row.transport] : fallbackTransports;
    const runs = row.runs || fallbackRuns;
    const mode = row.mode || fallbackMode;
    for (const transport of transports) plan.push({domain: row.domain, runs, transport, mode});
  }
  return plan;
}

/* The dataset results table: one row per measurement, filled in as each one lands. */
function renderDatasetResults() {
  tableRows(D.results, ['Domain', 'Runs', 'Transport', 'Mode', 'Cold ms', 'Warm ms'],
    state.datasetResults.map(r => [
      r.domain, r.runs, r.transport, MODE_LABEL[r.mode] || r.mode,
      r.cold ? fmt(r.cold.median) : 'n/a', r.warm ? fmt(r.warm.median) : 'n/a'
    ]));
}

/* Name any row that came back with errors. The table has no error column, so this is
   what keeps a broken row from disappearing behind an "n/a". */
function showRowErrors() {
  const bad = state.datasetResults.filter(r => r.errors);
  if (!bad.length) { D.errors.textContent = ''; return; }
  const shown = bad.slice(0, 3).map(r => `${r.domain} via ${r.transport}: ${r.errors}`);
  D.errors.textContent = `${bad.length} row${bad.length === 1 ? '' : 's'} returned errors. `
    + shown.join('  ·  ') + (bad.length > shown.length ? `  ·  and ${bad.length - shown.length} more.` : '');
}

/* Run the dataset: measure the plan, draw each row as it lands, then report. */
async function runDataset() {
  if (state.busy) { D.runStatus.textContent = 'Another measurement is already running.'; return; }

  const rows = state.datasetRows;
  if (!rows.length) { D.runStatus.textContent = 'Choose or import a dataset first.'; return; }

  D.run.disabled = true;
  D.runStatus.textContent = '';
  D.errors.textContent = '';
  setDatasetActions(false);
  state.busy = true;

  try {
    const plan = buildPlan(rows);

    state.datasetResults = [];
    renderDatasetResults();

    // Overhead once per transport for the entire dataset, from the first valid domain.
    const overheadError = await measureDatasetOverhead(plan.map(p => p.transport), plan[0].domain);

    for (const [index, task] of plan.entries()) {
      D.runStatus.textContent =
        `Running ${index + 1}/${plan.length}: ${task.domain} via ${SHORT[task.transport]}...`;
      // overhead=0 on purpose: the dataset-wide measurement above already covers this
      // transport, so a row must not pay for another capture.
      const data = await api(`/api/compare?name=${encodeURIComponent(task.domain)}&runs=${task.runs}&transports=${task.transport}&mode=${task.mode}&overhead=0`);
      const result = data.results[0];

      state.datasetResults.push({
        domain: task.domain, runs: task.runs, transport: SHORT[task.transport],
        // `key` is the transport name the API uses; the table shows the short label.
        key: task.transport, mode: task.mode,
        cold: result.cold, warm: result.warm,
        errors: result.errors.join('; ')
      });
      renderDatasetResults();
    }

    showRowErrors();

    // Say how the overhead went, so a failed capture is never silently missing.
    const overheadNote = overheadError ? ` ${overheadError}`
      : (D.dsOv.checked ? ' Overhead measured once per transport.' : '');
    D.runStatus.textContent = `Completed ${state.datasetResults.length} measurement(s).${overheadNote}`;
    setDatasetActions(true);
  } catch (e) {
    D.runStatus.textContent = e.message;
  } finally {
    state.busy = false;
    syncRunButton();
  }
}

/* Export the dataset run as a CSV. The overhead columns repeat the per-transport
   figures on every row, so one row is readable on its own; those figures were
   measured once per transport, and overhead_sampled_from records where from. */
function saveDatasetCsv() {
  if (!state.datasetResults.length) { D.runStatus.textContent = 'Run a dataset first.'; return; }

  const head = ['domain', 'runs', 'transport', 'mode', 'cold_median_ms', 'warm_median_ms',
    'overhead_cold_packets', 'overhead_cold_bytes', 'overhead_warm_packets_per_query', 'overhead_warm_bytes_per_query',
    'overhead_sampled_from'];
  const rows = state.datasetResults.map(r => {
    const o = state.datasetOverhead[r.key];
    const ov = o && !o.error ? o : null;
    return [r.domain, r.runs, r.transport, r.mode,
      r.cold && r.cold.median, r.warm && r.warm.median,
      ov ? ov.cold_packets : '', ov ? ov.cold_bytes : '',
      ov ? ov.warm_packets : '', ov ? ov.warm_bytes : '',
      ov ? state.datasetOverheadSample : ''];
  });
  downloadCsv('dataset_results.csv', head, rows);
}

/* ---- 6. the chooser and the section swap ---- */

/* The two sections. `node` stays null until the section is first chosen; from then
   on it is kept even while off the page, which is what preserves what was typed,
   run and drawn when the user switches away and back. */
const sections = {
  single: {label: 'Section 1', title: 'One domain, every transport', build: buildSingle, node: null},
  dataset: {label: 'Section 2', title: 'Dataset', build: buildDataset, node: null}
};

let current = null;               // which section is on the page, or null on the chooser
const stage = $('#stage');        // where the chosen section goes
const chooser = $('#chooser');    // stays at the top of the page, and shrinks to a switch
let netemCard = null;             // the one network-conditions card

/* Put a section on the page, or bring back the one that was there before. */
function choose(name) {
  const next = sections[name];
  if (!next || current === name) return;

  // Take the old section off the page but keep its node: its inputs, results and
  // tables are all still there when the user comes back to it.
  if (current) sections[current].node.remove();

  if (!next.node) next.node = next.build();
  stage.replaceChildren(next.node);

  // Network conditions belongs to the section on screen: the same one card moves in,
  // and it reads the applied state back so neither section shows a stale value.
  $('.netem-slot', next.node).replaceChildren(netemCard);
  syncNetem();

  current = name;
  chooser.classList.add('compact');   // the two big cards shrink to a switch bar
  $$('.choice').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.s === name)));
  bringSectionIntoView();
}

/* Scroll the chosen section's heading into view when the page was scrolled further
   down than that, so a switch from deep inside a long run lands on the new section's
   start rather than in its middle. Leaves a page that is already at the top alone. */
function bringSectionIntoView() {
  const bar = chooser.getBoundingClientRect().height + 12;
  const top = stage.getBoundingClientRect().top + window.scrollY - bar;
  if (window.scrollY > top - 4) window.scrollTo({top: Math.max(0, top)});
}

/* The two choices are the start of the page. Nothing is remembered across a load:
   every load opens on the chooser with no section on the page. */
$$('.choice').forEach(b => { b.onclick = () => choose(b.dataset.s); });

/* Build the one network-conditions card now; it is moved into a section on demand. */
netemCard = buildNetem();
