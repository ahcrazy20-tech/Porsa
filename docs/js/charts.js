// Small SVG charts for the stock and gold pages. No libraries.
// Every chart returns an HTML string; interaction is wired after render via wireCharts().
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const nf = (x, d = 2) => (x == null || !Number.isFinite(+x) ? "—" : (+x).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }));
const pd = (x) => (Math.abs(x) >= 1000 ? 0 : Math.abs(x) >= 100 ? 1 : Math.abs(x) >= 10 ? 2 : 3);

const pending = [];   // charts waiting for their DOM node
let seq = 0;

export const SMA_LINES = [
  { k: "sma20", label: "متوسط 20", cls: "m20" },
  { k: "sma50", label: "متوسط 50", cls: "m50" },
  { k: "sma200", label: "متوسط 200", cls: "m200" },
];

// Price chart: candles (or a line) + moving averages + horizontal levels.
// bars: {d,o,h,l,c,sma20,sma50,sma200}; levels: [{v, label, kind: "sup"|"res"|"tgt"|"stp"}]
// pats: [[index in bars, code], ...]; patInfo: {code: {ar, bullish}} -> markers ▲ (bullish) / ▼ (bearish)
export function priceChart(bars, { n = 130, levels = [], candles = true, title = "", unit = "", pats = [], patInfo = null } = {}) {
  const len = bars.c.length;
  const s = Math.max(0, len - n);
  const rows = [];
  for (let i = s; i < len; i++) {
    rows.push({ d: bars.d[i], o: bars.o?.[i] ?? bars.c[i], h: bars.h?.[i] ?? bars.c[i], l: bars.l?.[i] ?? bars.c[i], c: bars.c[i],
      sma20: bars.sma20?.[i], sma50: bars.sma50?.[i], sma200: bars.sma200?.[i] });
  }
  if (rows.length < 2) return "";
  if (patInfo) {
    for (const [i, code] of pats) {
      const k = i - s;
      if (k >= 0 && k < rows.length && patInfo[code]) (rows[k].pats ||= []).push(code);
    }
  }
  const W = 360, H = 240, L = 6, R = 58, T = 10, B = 22;
  const vals = rows.flatMap((r) => [r.h, r.l]).filter(Number.isFinite);
  const lineVals = rows.flatMap((r) => SMA_LINES.map((m) => r[m.k])).filter(Number.isFinite);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  // include moving averages and levels only if they are not miles away (keeps candles readable)
  const span0 = hi - lo || hi * 0.05;
  for (const v of [...lineVals, ...levels.map((x) => x.v)]) {
    if (Number.isFinite(v) && v > lo - span0 * 0.6 && v < hi + span0 * 0.6) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
  }
  const pad = (hi - lo) * 0.06 || hi * 0.03;
  lo -= pad; hi += pad;
  const pw = W - L - R, ph = H - T - B;
  const step = pw / rows.length;
  const X = (i) => L + step * (i + 0.5);
  const Y = (v) => T + (1 - (v - lo) / (hi - lo)) * ph;
  const ticks = [0.15, 0.5, 0.85].map((f) => lo + f * (hi - lo));
  const bw = Math.max(1, Math.min(7, step * 0.7));

  let marks = "";
  if (candles) {
    rows.forEach((r, i) => {
      if (![r.o, r.h, r.l, r.c].every(Number.isFinite)) return;
      const up = r.c >= r.o;
      const yT = Y(Math.max(r.o, r.c)), yB = Y(Math.min(r.o, r.c));
      marks += `<line class="${up ? "cu" : "cd"}" x1="${X(i).toFixed(1)}" x2="${X(i).toFixed(1)}" y1="${Y(r.h).toFixed(1)}" y2="${Y(r.l).toFixed(1)}"/>`;
      marks += `<rect class="${up ? "cu" : "cd"}" x="${(X(i) - bw / 2).toFixed(1)}" y="${yT.toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(1, yB - yT).toFixed(1)}" rx="0.5"/>`;
    });
  } else {
    marks += `<polyline class="pl" fill="none" points="${rows.map((r, i) => `${X(i).toFixed(1)},${Y(r.c).toFixed(1)}`).join(" ")}"/>`;
  }
  const smaPaths = SMA_LINES.map((m) => {
    const pts = rows.map((r, i) => (Number.isFinite(r[m.k]) && r[m.k] > lo && r[m.k] < hi ? `${X(i).toFixed(1)},${Y(r[m.k]).toFixed(1)}` : null));
    // break the line where values are missing
    const segs = []; let cur = [];
    for (const p of pts) { if (p) cur.push(p); else if (cur.length) { segs.push(cur); cur = []; } }
    if (cur.length) segs.push(cur);
    return segs.filter((sg) => sg.length > 1).map((sg) => `<polyline class="${m.cls}" fill="none" points="${sg.join(" ")}"/>`).join("");
  }).join("");

  // candle pattern markers (doji left out on purpose: too common to mean much)
  let patSvg = "";
  if (patInfo && candles) {
    rows.forEach((r, i) => {
      const ps = (r.pats || []).filter((c) => patInfo[c]?.bullish != null);
      if (!ps.length) return;
      const bull = ps.some((c) => patInfo[c].bullish), bear = ps.some((c) => !patInfo[c].bullish);
      const x = X(i).toFixed(1);
      if (bull) { const y = Math.min(Y(r.l) + 9, T + ph - 1); patSvg += `<path class="pm up" d="M${x},${y - 5} l4,6 h-8 z"/>`; }
      if (bear) { const y = Math.max(Y(r.h) - 9, T + 1); patSvg += `<path class="pm dn" d="M${x},${y + 5} l4,-6 h-8 z"/>`; }
    });
  }

  // levels: dashed lines with labels in the right margin; labels pushed apart if they collide
  const lv = levels.filter((x) => Number.isFinite(x.v) && x.v > lo && x.v < hi).map((x) => ({ ...x, y: Y(x.v) })).sort((a, b) => a.y - b.y);
  for (let i = 1; i < lv.length; i++) if (lv[i].y - lv[i - 1].y < 12) lv[i].ly = (lv[i - 1].ly ?? lv[i - 1].y) + 12;
  const levelSvg = lv.map((x) => `<line class="lv ${x.kind}" x1="${L}" x2="${W - R}" y1="${x.y.toFixed(1)}" y2="${x.y.toFixed(1)}"/>
    <text class="lvl" x="${W - R + 4}" y="${((x.ly ?? x.y) + 4).toFixed(1)}">${esc(x.label)} ${nf(x.v, pd(x.v))}</text>`).join("");
  const last = rows[rows.length - 1];
  const lastY = Y(last.c);
  const id = "pc" + (++seq);
  pending.push({ id, kind: "price", rows, X, Y, W, step, unit, patInfo });
  return `${title ? `<h3>${title}</h3>` : ""}
  <div class="legend">${candles ? `<span><i class="sw cu"></i>شمعة طالعة</span><span><i class="sw cd"></i>نازلة</span>` : ""}
    ${patSvg ? `<span>▲▼ نمط شموع</span>` : ""}
    ${SMA_LINES.map((m) => `<span><i class="ln ${m.cls}"></i>${m.label}</span>`).join("")}</div>
  <div class="chart" id="${id}" dir="ltr">
    <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="شارت السعر">
      ${ticks.map((v) => `<line class="grid" x1="${L}" x2="${W - R}" y1="${Y(v).toFixed(1)}" y2="${Y(v).toFixed(1)}"/>`).join("")}
      ${marks}${smaPaths}${patSvg}${levelSvg}
      ${ticks.map((v) => `<text class="axis" x="${L + 2}" y="${(Y(v) - 3).toFixed(1)}">${nf(v, pd(v))}</text>`).join("")}
      <text class="axis" x="${L}" y="${H - 6}">${esc(rows[0].d)}</text>
      <text class="axis" x="${W - R}" y="${H - 6}" text-anchor="end">${esc(last.d)}</text>
      ${lv.some((x) => Math.abs(x.y - lastY) < 10) ? "" : `<text class="lastp" x="${W - R + 4}" y="${(lastY + 4).toFixed(1)}">${nf(last.c, pd(last.c))}</text>`}
      <line class="cross" y1="${T}" y2="${H - B}" x1="-10" x2="-10" visibility="hidden"/>
      <rect class="hit" x="${L}" y="${T}" width="${pw}" height="${ph}" fill="transparent"/>
    </svg>
    <div class="tip" hidden></div>
  </div>`;
}

// RSI under the price chart: 30/70 bands, one line.
export function rsiChart(bars, n = 130) {
  if (!bars.rsi) return "";
  const s = Math.max(0, bars.rsi.length - n);
  const v = bars.rsi.slice(s), d = bars.d.slice(s);
  const W = 360, H = 80, L = 6, R = 58, T = 6, B = 6;
  const step = (W - L - R) / v.length;
  const X = (i) => L + step * (i + 0.5);
  const Y = (x) => T + (1 - x / 100) * (H - T - B);
  const pts = v.map((x, i) => (Number.isFinite(x) ? `${X(i).toFixed(1)},${Y(x).toFixed(1)}` : null)).filter(Boolean).join(" ");
  const lastV = [...v].reverse().find(Number.isFinite);
  const id = "rc" + (++seq);
  pending.push({ id, kind: "rsi", rows: v.map((x, i) => ({ d: d[i], v: x })), X, W, step });
  return `<div class="chart rsi" id="${id}" dir="ltr">
    <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="مؤشر RSI">
      <rect class="band" x="${L}" y="${Y(70)}" width="${W - L - R}" height="${Y(30) - Y(70)}"/>
      <line class="grid" x1="${L}" x2="${W - R}" y1="${Y(70)}" y2="${Y(70)}"/><line class="grid" x1="${L}" x2="${W - R}" y1="${Y(30)}" y2="${Y(30)}"/>
      <text class="axis" x="${W - R + 4}" y="${Y(70) + 4}">70</text><text class="axis" x="${W - R + 4}" y="${Y(30) + 4}">30</text>
      <polyline class="rl" fill="none" points="${pts}"/>
      ${Number.isFinite(lastV) ? `<text class="lastp" x="${W - R + 26}" y="${Y(lastV) + 4}">${nf(lastV, 0)}</text>` : ""}
      <text class="axis" x="${L + 2}" y="${T + 10}">RSI</text>
      <line class="cross" y1="${T}" y2="${H - B}" x1="-10" x2="-10" visibility="hidden"/>
      <rect class="hit" x="${L}" y="${T}" width="${W - L - R}" height="${H - T - B}" fill="transparent"/>
    </svg><div class="tip" hidden></div></div>`;
}

// Ranges of past moves: one row per horizon. Thin bar = 10%..90% of cases, thick = 25%..75%, tick = median.
export function rangeChart(ranges, base, { useSame = true, unitLabel = "" } = {}) {
  const hs = Object.keys(ranges || {}).sort((a, b) => a - b);
  if (!hs.length) return "";
  const pick = (r) => (useSame && r.same_trend ? r.same_trend : r);
  const all = hs.flatMap((h) => [pick(ranges[h]).p10, pick(ranges[h]).p90]);
  const lo = Math.min(0, ...all), hi = Math.max(0, ...all);
  const W = 360, rowH = 46, L = 8, R = 8, T = 18;
  const H = T + rowH * hs.length + 4;
  const X = (v) => L + ((v - lo) / (hi - lo || 1)) * (W - L - R);
  let svg = `<line class="zero" x1="${X(0)}" x2="${X(0)}" y1="${T - 6}" y2="${H - 2}"/><text class="axis" x="${X(0)}" y="${T - 8}" text-anchor="middle">0%</text>`;
  hs.forEach((h, k) => {
    const r = pick(ranges[h]);
    const y = T + rowH * k + 18;
    svg += `<text class="rlab" x="${W - R}" y="${y - 10}" text-anchor="end">${h} يوم تداول</text>
      <line class="r90" x1="${X(r.p10)}" x2="${X(r.p90)}" y1="${y}" y2="${y}"/>
      <line class="r50" x1="${X(r.p25)}" x2="${X(r.p75)}" y1="${y}" y2="${y}"/>
      <line class="rmed" x1="${X(r.p50)}" x2="${X(r.p50)}" y1="${y - 8}" y2="${y + 8}"/>
      <text class="axis" x="${X(r.p10)}" y="${y + 20}" text-anchor="middle">${nf(r.p10, 0)}%</text>
      <text class="axis" x="${X(r.p90)}" y="${y + 20}" text-anchor="middle">${r.p90 >= 0 ? "+" : ""}${nf(r.p90, 0)}%</text>`;
  });
  const table = hs.map((h) => {
    const r = pick(ranges[h]);
    const pr = (p) => (base ? `<span class="num">${nf(base * (1 + p / 100), pd(base))}</span>${unitLabel}` : "");
    return `<tr><td>${h} يوم</td><td class="num">${pct(r.p10)}</td><td class="num">${pct(r.p50)}</td><td class="num">${pct(r.p90)}</td>
      <td>${pr(r.p10)} ← ${pr(r.p90)}</td><td class="num">${nf(r.up_pct, 0)}%</td></tr>`;
  }).join("");
  return `<div class="legend"><span><i class="ln r50"></i>نص الحالات (25%–75%)</span><span><i class="ln r90"></i>80% من الحالات (10%–90%)</span><span><i class="ln rmed"></i>النص (الوسيط)</span></div>
  <div class="chart" dir="ltr"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="نطاق الحركة في الماضي">${svg}</svg></div>
  <div class="scroll"><table><thead><tr><th>بعد</th><th class="num">وحش (10%)</th><th class="num">الوسط</th><th class="num">كويس (90%)</th><th>السعر (80% من الحالات)</th><th class="num">طلع</th></tr></thead>
  <tbody>${table}</tbody></table></div>`;
}

const pct = (x) => (x == null ? "—" : `${x >= 0 ? "+" : ""}${nf(x, 1)}%`);

// Score parts as small bars (part / max).
export function scoreBars(score, labels) {
  if (!score) return "";
  return `<div class="sbars">${Object.keys(score.max).map((k) => {
    const v = score[k] ?? 0, m = score.max[k];
    return `<div class="sbar"><span class="sl">${esc(labels[k] || k)}</span>
      <span class="track"><span class="fill" style="width:${Math.max(0, Math.min(100, (v / m) * 100)).toFixed(0)}%"></span></span>
      <span class="sv num">${nf(v, 0)}/${m}</span></div>`;
  }).join("")}</div>`;
}

// Wire touch/hover tooltips for charts rendered since the last call.
export function wireCharts() {
  while (pending.length) {
    const c = pending.shift();
    const box = document.getElementById(c.id);
    if (!box) continue;
    const svg = box.querySelector("svg"), cross = svg.querySelector(".cross"), tip = box.querySelector(".tip");
    const move = (ev) => {
      const rect = svg.getBoundingClientRect();
      const sx = ((ev.clientX - rect.left) / rect.width) * c.W;
      const i = Math.max(0, Math.min(c.rows.length - 1, Math.round((sx - c.X(0)) / c.step)));
      const r = c.rows[i];
      cross.setAttribute("x1", c.X(i)); cross.setAttribute("x2", c.X(i)); cross.setAttribute("visibility", "visible");
      tip.hidden = false;
      if (c.kind === "price") {
        const prev = c.rows[i - 1];
        const ch = prev ? (r.c / prev.c - 1) * 100 : null;
        tip.innerHTML = `${esc(r.d)}<br>إقفال ${nf(r.c, pd(r.c))}${c.unit}${ch != null ? ` (${pct(ch)})` : ""}<br>
          <span class="muted">فتح ${nf(r.o, pd(r.o))} · أعلى ${nf(r.h, pd(r.h))} · أقل ${nf(r.l, pd(r.l))}</span>
          ${c.patInfo && r.pats ? `<br><b>${r.pats.map((k) => esc(c.patInfo[k]?.ar || k)).join("، ")}</b>` : ""}`;
      } else {
        tip.innerHTML = `${esc(r.d)} · RSI ${nf(r.v, 0)}`;
      }
      const px = (c.X(i) / c.W) * rect.width;
      tip.style.left = `${Math.min(Math.max(px - 80, 0), Math.max(rect.width - 170, 0))}px`;
    };
    const leave = () => { tip.hidden = true; cross.setAttribute("visibility", "hidden"); };
    svg.addEventListener("pointermove", move);
    svg.addEventListener("pointerdown", move);
    svg.addEventListener("pointerleave", leave);
  }
}
