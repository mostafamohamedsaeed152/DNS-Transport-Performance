'use strict';
const ORDER = ['classic', 'dot', 'doh', 'doq'];
const SHORT = {classic: 'Do53', dot: 'DoT', doh: 'DoH', doq: 'DoQ'};
const DESC = {
  classic: 'Plain DNS over UDP port 53. Not encrypted. No connection to set up.',
  dot: 'DNS over TLS (RFC 7858). TCP port 853, encrypted with TLS.',
  doh: 'DNS over HTTPS (RFC 8484). HTTPS on port 443, looks like web traffic.',
  doq: 'DNS over QUIC (RFC 9250). UDP port 853. Goes through an extra proxy hop in this lab.'
};
const $ = (s, r = document) => r.querySelector(s);
const el = (tag, attrs = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'text') e.textContent = v; else if (k === 'style') e.style.cssText = v; else e.setAttribute(k, v);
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
const fmt = v => v == null ? '–' : v >= 100 ? Math.round(v).toLocaleString() : v >= 10 ? v.toFixed(1) : v.toFixed(2);
const col = t => `var(--c-${t})`;

const state = {single: null, cmp: {}, busy: false, metric: 'lat', pick: 'doh'};

async function api(path, opt) {
  let r;
  try { r = await fetch(path, opt); }
  catch (e) { throw new Error('Cannot reach the dashboard backend. Start it with:  docker compose up -d dashboard'); }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || `HTTP ${r.status}`);
  return j;
}

/* ---------- tabs ---------- */
document.querySelectorAll('.tabs button').forEach(b => b.onclick = () => {
  document.querySelectorAll('.tabs button').forEach(x => x.setAttribute('aria-selected', x === b));
  document.querySelectorAll('.panel').forEach(p => p.hidden = p.id !== 'tab-' + b.dataset.tab);
});

/* ---------- shared controls ---------- */
document.querySelectorAll('.chip').forEach(c => c.onclick = () => { $('#name').value = c.dataset.n; });
$('#delay').oninput = () => $('#dv').textContent = $('#delay').value;
$('#loss').oninput = () => $('#lv').textContent = $('#loss').value;
function showNetem(n) {
  $('#delay').value = n.delay_ms; $('#loss').value = n.loss_pct;
  $('#dv').textContent = n.delay_ms; $('#lv').textContent = n.loss_pct;
  $('#nstate').textContent = n.delay_ms || n.loss_pct ? `Active: +${n.delay_ms} ms delay, ${n.loss_pct}% loss` : 'No added delay or loss.';
}
async function setNetem(d, l) {
  try { showNetem(await api('/api/netem', {method: 'POST', body: JSON.stringify({delay_ms: +d, loss_pct: +l})})); }
  catch (e) { $('#nstate').textContent = e.message; }
}
$('#apply').onclick = () => setNetem($('#delay').value, $('#loss').value);
$('#reset').onclick = () => setNetem(0, 0);
api('/api/netem').then(showNetem).catch(e => { $('#nstate').textContent = e.message; });

/* ---------- measuring: one transport at a time, so the page shows progress ---------- */
async function measure(transports, statusEl, onPart) {
  const name = $('#name').value.trim();
  if (!name || state.busy || !transports.length) return null;
  state.busy = true;
  const runs = $('#runs').value, ov = $('#ov').checked ? 1 : 0;
  try {
    for (const t of transports) {
      statusEl.textContent = `measuring ${SHORT[t]}…`;
      const d = await api(`/api/compare?name=${encodeURIComponent(name)}&runs=${runs}&transports=${t}&overhead=${ov}`);
      onPart(d);
    }
    statusEl.textContent = 'done';
    return null;
  } catch (e) {
    statusEl.textContent = '';
    return e.message;
  } finally { state.busy = false; }
}

function noteFor(ts, delay) {
  const n = [];
  if (ts.includes('dot')) n.push('DoT cold is inflated by an Unbound quirk (it waits for the client\'s delayed ACK, about 40 ms), not by the TLS handshake.');
  if (ts.includes('doq')) n.push('DoQ goes through an extra proxy hop in this lab, so part of its cost is the lab\'s design.');
  if (!delay) n.push('With no added delay everything is local: differences of a millisecond or so are within measurement noise. Add delay to see round trips.');
  return n.join(' ');
}
function setNote(e, text) { e.textContent = text; e.hidden = !text; }
const okOv = r => r.overhead && !r.overhead.error ? r.overhead : null;

/* ================= Single transport ================= */
(function buildPicker() {
  const p = $('#picker');
  ORDER.forEach(t => {
    const b = el('button', {class: 'opt', role: 'radio', 'aria-checked': t === state.pick, 'data-t': t},
      el('b', {}, el('i', {class: 'dot', style: `background:${col(t)}`}), SHORT[t]), el('span', {text: DESC[t]}));
    b.onclick = () => { state.pick = t; p.querySelectorAll('.opt').forEach(x => x.setAttribute('aria-checked', x === b)); };
    p.append(b);
  });
})();

$('#s-go').onclick = async () => {
  $('#s-go').disabled = true; $('#s-err').textContent = '';
  const err = await measure([state.pick], $('#s-status'), d => {
    state.single = {netem: d.netem, name: d.name, ...d.results[0]};
    renderSingle();
  });
  $('#s-go').disabled = false;
  if (err) $('#s-err').textContent = err;
};

function tableRows(tbl, head, rows) {
  tbl.replaceChildren();
  tbl.append(el('thead', {}, el('tr', {}, ...head.map(h => el('th', {text: h})))));
  tbl.append(el('tbody', {}, ...rows.map(r => el('tr', {}, ...r.map(c => el('td', {text: String(c)}))))));
}

function renderSingle() {
  const r = state.single; $('#s-out').hidden = false;
  const lat = g => { const s = r[g]; return s ? [fmt(s.median), fmt(s.mean), fmt(s.min), fmt(s.max), s.failed] : ['n/a', '', '', '', '']; };
  tableRows($('#s-lat'), ['', 'Median', 'Mean', 'Min', 'Max', 'Failed'],
    [['Cold (new connection)', ...lat('cold')], ['Warm (reused connection)', ...lat('warm')]]);
  const o = okOv(r);
  if (o) tableRows($('#s-ov'), ['', 'Packets', 'Bytes'],
    [['Cold (whole connection)', fmt(o.cold_packets), fmt(o.cold_bytes)], ['Warm (per extra query)', fmt(o.warm_packets), fmt(o.warm_bytes)]]);
  else tableRows($('#s-ov'), [''], [[r.overhead && r.overhead.error ? 'Failed: ' + r.overhead.error : 'Not measured (tick “Measure overhead”)']]);
  $('#s-ans').textContent = r.answers.length ? r.answers.join(', ') : (r.errors.length ? 'Error: ' + r.errors.join('; ') : 'rcode ' + r.rcode);
  setNote($('#s-note'), noteFor([r.transport], r.netem.delay_ms));
  drawPlot(r);
}

function drawPlot(r) {
  const rows = [['Cold', (r.cold || {}).samples || [], 'var(--cold)', !!r.cold], ['Warm', (r.warm || {}).samples || [], col(r.transport), true]];
  const all = rows.flatMap(x => x[1]);
  const box = $('#s-plot'); box.replaceChildren();
  if (!all.length) { box.append(el('p', {class: 'empty', text: 'No successful queries'})); return; }
  const W = 900, H = 190, l = 70, rr = 20, mx = Math.max(...all) * 1.1 || 1;
  const x = v => l + (W - l - rr) * v / mx;
  const s = svg('svg', {viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': 'Latency of every measured query'});
  for (let i = 0; i <= 4; i++) {
    const v = mx * i / 4;
    s.append(svg('line', {x1: x(v), x2: x(v), y1: 10, y2: 140, class: 'gl'}), svg('text', {x: x(v), y: 158, 'text-anchor': 'middle', class: 'm'}, fmt(v)));
  }
  s.append(svg('text', {x: W - rr, y: 180, 'text-anchor': 'end', class: 'm'}, 'ms'));
  rows.forEach(([lab, vals, c, hasConn], k) => {
    const y = 45 + k * 55;
    s.append(svg('text', {x: l - 12, y: y + 4, 'text-anchor': 'end'}, lab));
    if (!vals.length) { s.append(svg('text', {x: l + 10, y: y + 4, class: 'm'}, hasConn ? '–' : 'n/a (no connection to set up)')); return; }
    vals.forEach((v, j) => s.append(svg('circle', {cx: x(v), cy: y + (j % 3 - 1) * 8, r: 5, fill: c, stroke: 'var(--card)', 'stroke-width': 1.5})));
    const med = [...vals].sort((a, b) => a - b)[Math.floor(vals.length / 2)];
    s.append(svg('line', {x1: x(med), x2: x(med), y1: y - 24, y2: y + 24, stroke: 'var(--ink)', 'stroke-width': 2}));
  });
  box.append(s);
}

/* ================= Compare ================= */
const sel = {classic: true, dot: true, doh: true, doq: true};
(function buildToggles() {
  const w = $('#c-sel');
  ORDER.forEach(t => {
    const b = el('button', {class: 'tog', 'aria-pressed': 'true'}, el('i', {class: 'dot', style: `background:${col(t)};margin-right:6px`}), SHORT[t]);
    b.onclick = () => { sel[t] = !sel[t]; b.setAttribute('aria-pressed', sel[t]); };
    w.append(b);
  });
})();
document.querySelectorAll('#metric button').forEach(b => b.onclick = () => {
  state.metric = b.dataset.m;
  document.querySelectorAll('#metric button').forEach(x => x.setAttribute('aria-checked', x === b));
  drawCompare();
});

$('#c-go').onclick = async () => {
  const chosen = ORDER.filter(t => sel[t]);
  if (chosen.length < 2) { $('#c-err').textContent = 'Tick at least two transports to compare.'; return; }
  $('#c-err').textContent = ''; $('#c-go').disabled = true; $('#c-sum').textContent = ''; setNote($('#c-note'), '');
  state.cmp = {};
  const err = await measure(chosen, $('#c-status'), d => {
    const r = d.results[0]; r._netem = d.netem; state.cmp[r.transport] = r; drawCompare(); fillTable();
  });
  $('#c-go').disabled = false;
  if (err) $('#c-err').textContent = err; else summary();
};

function metricVal(r, which) {
  if (state.metric === 'lat') return r[which] ? r[which].median : null;
  const o = okOv(r); if (!o) return null;
  return o[`${which}_${state.metric === 'bytes' ? 'bytes' : 'packets'}`];
}

function drawCompare() {
  const box = $('#c-chart'); box.replaceChildren();
  const items = ORDER.filter(t => state.cmp[t]).map(t => state.cmp[t]);
  if (!items.length) { box.append(el('p', {class: 'empty', text: 'Tick the transports you want and press “Run comparison”.'})); return; }
  const vals = items.flatMap(r => ['cold', 'warm'].map(g => metricVal(r, g))).filter(v => v != null);
  if (!vals.length) { box.append(el('p', {class: 'empty', text: 'No overhead data. Tick “Measure overhead” and run again.'})); return; }
  const unit = {lat: 'Median latency (ms)', bytes: 'Bytes on the wire', pkts: 'Packets'}[state.metric];
  const W = 900, H = 340, l = 64, r_ = 16, t = 30, b = 40, mx = Math.max(...vals) * 1.18 || 1;
  const y = v => t + (H - t - b) * (1 - v / mx);
  const s = svg('svg', {viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': unit + ' by transport'});
  for (let i = 0; i <= 4; i++) {
    const v = mx * i / 4;
    s.append(svg('line', {x1: l, x2: W - r_, y1: y(v), y2: y(v), class: 'gl'}), svg('text', {x: l - 8, y: y(v) + 4, 'text-anchor': 'end', class: 'm'}, fmt(v)));
  }
  s.append(svg('text', {x: l, y: 14, 'font-weight': '600'}, unit));
  const gw = (W - l - r_) / items.length, bw = Math.min(80, gw * 0.3);
  items.forEach((r, i) => {
    const x0 = l + gw * i + gw / 2 - bw - 2;
    [['cold', 'var(--cold)'], ['warm', col(r.transport)]].forEach(([g, c], k) => {
      const v = metricVal(r, g), xa = x0 + k * (bw + 4);
      if (v == null) { if (g === 'cold' && r.transport === 'classic') s.append(svg('text', {x: xa + bw / 2, y: y(0) - 8, 'text-anchor': 'middle', class: 'm'}, 'n/a')); return; }
      s.append(svg('rect', {x: xa, y: y(v), width: bw, height: Math.max(0, y(0) - y(v)), fill: c, rx: 3}),
               svg('text', {x: xa + bw / 2, y: y(v) - 6, 'text-anchor': 'middle'}, fmt(v)));
    });
    s.append(svg('text', {x: l + gw * i + gw / 2, y: H - 14, 'text-anchor': 'middle', 'font-weight': '600'}, SHORT[r.transport]));
  });
  box.append(s);
}

function fillTable() {
  const rows = ORDER.filter(t => state.cmp[t]).map(t => {
    const r = state.cmp[t], o = okOv(r);
    return [SHORT[t], r.cold ? fmt(r.cold.median) : 'n/a', fmt(r.warm && r.warm.median),
      o ? fmt(o.cold_bytes) : '–', o ? fmt(o.warm_bytes) : '–', o ? fmt(o.cold_packets) : '–', o ? fmt(o.warm_packets) : '–'];
  });
  tableRows($('#c-tbl'), ['Transport', 'Cold ms', 'Warm ms', 'Cold bytes', 'Warm bytes/query', 'Cold packets', 'Warm packets/query'], rows);
}

function summary() {
  const R = ORDER.filter(t => state.cmp[t]).map(t => state.cmp[t]);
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
  $('#c-sum').textContent = lines.join('  ·  ');
  setNote($('#c-note'), noteFor(R.map(r => r.transport), R[0]._netem.delay_ms));
}

$('#c-csv').onclick = () => {
  const R = ORDER.filter(t => state.cmp[t]).map(t => state.cmp[t]);
  if (!R.length) { $('#c-err').textContent = 'Run a comparison first.'; return; }
  const head = ['domain', 'delay_ms', 'loss_pct', 'transport', 'cold_median_ms', 'warm_median_ms', 'cold_failed', 'warm_failed', 'cold_packets', 'cold_bytes', 'warm_packets_per_query', 'warm_bytes_per_query'];
  const name = $('#name').value.trim();
  const rows = R.map(r => { const o = okOv(r) || {}; return [name, r._netem.delay_ms, r._netem.loss_pct, SHORT[r.transport],
    r.cold && r.cold.median, r.warm && r.warm.median, r.cold && r.cold.failed, r.warm && r.warm.failed, o.cold_packets, o.cold_bytes, o.warm_packets, o.warm_bytes]; });
  const csv = [head, ...rows].map(r => r.map(v => v == null ? '' : v).join(',')).join('\n');
  const a = el('a', {href: URL.createObjectURL(new Blob([csv], {type: 'text/csv'})), download: `compare_${name}.csv`});
  a.click(); URL.revokeObjectURL(a.href);
};
