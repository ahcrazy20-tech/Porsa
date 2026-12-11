// AI prediction tracker: every "independent AI view" verdict is saved on this phone with the price that day,
// then scored against the real price 5 and 20 trading days later. Honest test: does the AI beat a coin flip
// and beat "just say up every time"?
export const LS_TRACK = "porsa.aitrack";
export const HORIZONS = [5, 20];
// A "neutral" call counts as right if the price stayed inside this band (percent).
export const NEUTRAL_BAND = { 5: 2, 20: 4 };

const DIRS = { positive: 1, neutral: 0, negative: -1 };

// The AI is asked to end with: VERDICT: positive|neutral|negative; CONFIDENCE: 0-100
// Returns {dir, conf, text} where text has that machine line removed. dir is null if not found.
export function parseVerdict(text) {
  const s = String(text || "");
  const re = /^.*VERDICT\W{0,8}(positive|neutral|negative)\W{0,8}CONFIDENCE\W{0,8}(\d{1,3}).*$/im;
  const m = s.match(re);
  if (m) {
    return { dir: m[1].toLowerCase(), conf: Math.min(100, +m[2]), text: s.replace(m[0], "").trim() };
  }
  // Fallback: the Arabic verdict words in the summary.
  const head = s.slice(0, 600);
  const conf = +(head.match(/(?:ثقة|الثقة)[^\d]{0,15}(\d{1,3})\s*%/)?.[1] || 0) || null;
  let dir = null;
  if (/سلبي/.test(head) && !/إيجابي/.test(head)) dir = "negative";
  else if (/إيجابي/.test(head) && !/سلبي/.test(head)) dir = "positive";
  else if (/محايد/.test(head)) dir = "neutral";
  return { dir, conf, text: s };
}

export function loadTrack(store = globalThis.localStorage) {
  try { return JSON.parse(store.getItem(LS_TRACK)) || []; } catch { return []; }
}
export function saveTrack(list, store = globalThis.localStorage) { store.setItem(LS_TRACK, JSON.stringify(list)); }

// One entry per (kind, symbol, data date): asking again the same day replaces the old verdict.
export function addPrediction(list, e) {
  if (!e?.dir || !(e.price > 0) || !e.date) return list;
  const id = `${e.kind}:${e.sym}:${e.date}`;
  const rest = list.filter((x) => x.id !== id);
  return [...rest, { id, kind: e.kind, sym: e.sym, date: e.date, price: e.price, dir: e.dir,
    conf: e.conf ?? null, model: e.model || "", via: e.via || "", at: new Date().toISOString() }];
}

// bars = {d: [...dates], c: [...closes]}. Return % change h trading days after the prediction date, or null.
export function forwardReturn(bars, date, h) {
  const d = bars?.d || [], c = bars?.c || [];
  const i = d.indexOf(date);
  if (i < 0 || i + h >= d.length) return null;
  const base = c[i], next = c[i + h];
  if (!(base > 0) || !(next > 0)) return null;
  return (next / base - 1) * 100;
}

export function isHit(dir, ret, h) {
  if (ret == null) return null;
  if (dir === "positive") return ret > 0;
  if (dir === "negative") return ret < 0;
  return Math.abs(ret) <= NEUTRAL_BAND[h];
}

export const confBucket = (c) => (c == null ? "?" : c < 50 ? "<50%" : c < 65 ? "50-64%" : "65%+");

// barsOf: (entry) => bars or null. Returns per-horizon stats.
export function summarize(list, barsOf) {
  const out = {};
  for (const h of HORIZONS) {
    const rows = [];
    for (const e of list) {
      const r = forwardReturn(barsOf(e), e.date, h);
      if (r == null) continue;
      rows.push({ ...e, ret: r, hit: isHit(e.dir, r, h) });
    }
    const n = rows.length;
    const hits = rows.filter((x) => x.hit).length;
    const upShare = n ? rows.filter((x) => x.ret > 0).length / n : null;     // "always say up" baseline
    const buckets = {};
    for (const x of rows) {
      const b = confBucket(x.conf);
      buckets[b] = buckets[b] || { n: 0, hits: 0 };
      buckets[b].n++;
      if (x.hit) buckets[b].hits++;
    }
    // Directional calls only: how much did following them earn on average (short = minus the return)?
    const dirRows = rows.filter((x) => x.dir !== "neutral");
    const avgEdge = dirRows.length ? dirRows.reduce((s, x) => s + DIRS[x.dir] * x.ret, 0) / dirRows.length : null;
    out[h] = { n, hits, hitRate: n ? hits / n : null, upShare, buckets, avgEdge, rows };
  }
  return out;
}
