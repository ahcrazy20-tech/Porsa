// "Quick forecast" screen: one plain answer for one stock.
// Numbers come from history (appdata `fc`: what similar past setups did next).
// Direction comes from a vote: the app's tested signal (F5) + Gemini + Groq.
// Tested on 2022-2026: the history ranges were well calibrated (50.6% of outcomes fell inside
// the 25-75% band), but the history table could NOT tell up from down. So it gives sizes, not direction.

export const QUICK_H = "10";          // headline horizon (trading days)

export const QUICK_SYSTEM = `You are a careful stock analyst for a beginner investor in Egypt.
Look for the latest news, disclosures, results and sector/macro facts about the stock (if you can search).
Then answer in Egyptian Arabic (عامية مصرية), SHORT: at most 5 bullet lines, each one fact or reason, most important first.
Be honest: if you found little or the picture is unclear, say so and choose neutral.
The LAST line must be exactly in this format (English words):
VERDICT: positive|neutral|negative; CONFIDENCE: <0-100>`;

export const GROQ_QUICK_SYSTEM = `${QUICK_SYSTEM}
Search the web first (Arabic and English sources, Egyptian finance sites, EGX disclosures). Do not add URLs in the text.`;

export function quickQuestion(doc) {
  return `سهم ${doc.symbol} في البورصة المصرية (EGX) — الشركة: ${doc.name || doc.symbol}.
آخر إقفال ${doc.close} جنيه بتاريخ ${doc.date}.
${appSummary(doc)}
السؤال: في الأسبوعين الجايين، السهم ده الأرجح يطلع ولا ينزل ولا مفيش اتجاه واضح؟ وليه؟`;
}

const TREND_AR = { up: "صاعد", down: "نازل", mixed: "متذبذب", unknown: "مش واضح" };

export function appSummary(doc) {
  const ind = doc.ind || {};
  const p = [`الاتجاه ${TREND_AR[ind.trend] || "?"}`, `RSI ${ind.rsi ?? "?"}`];
  const sigs = strategyRows(doc).filter((r) => r.signal).map((r) => r.id);
  p.push(sigs.length ? `فيه إشارة من: ${sigs.join("، ")}` : "مفيش إشارة من استراتيجيات التطبيق");
  const s = doc.fc?.stats?.[QUICK_H];
  if (s) p.push(`في حالات شبه دي في الماضي: بعد ${QUICK_H} أيام نص المرات كان بين ${s.p25}% و ${s.p75}%، وطلع في ${s.up_pct}% من المرات`);
  return `قراءة التطبيق للأرقام: ${p.join("، ")}.`;
}

const DIRV = { positive: 1, neutral: 0, negative: -1 };

// votes: [{who, dir: positive|neutral|negative|null, conf}]
export function combine(votes) {
  const valid = votes.filter((v) => v.dir in DIRV);
  const s = valid.reduce((a, v) => a + DIRV[v.dir], 0);
  const level = s >= 2 ? "up" : s === 1 ? "lean_up" : s === 0 ? "flat" : s === -1 ? "lean_down" : "down";
  return { score: s, level, voters: valid.length };
}

export const LEVEL_AR = {
  up: "الأرجح يطلع", lean_up: "يميل للصعود", flat: "مفيش اتجاه واضح", lean_down: "يميل للنزول", down: "الأرجح ينزل",
};

// The app's own vote: +1 only if a strategy that held up with a one-month hold signals today.
export function appVote(doc) {
  const hits = strategyRows(doc).filter((r) => r.signal && r.verdict === "edge");
  if (hits.length) return { who: "التطبيق", dir: "positive", conf: null, why: `فيه إشارة ${hits.map((r) => r.id).join(" و ")} (ليها ميزة في الاختبار)` };
  if (!doc.strat?.length && doc.f5?.signal) return { who: "التطبيق", dir: "positive", conf: null, why: "فيه إشارة اختراق F5" };
  const weak = strategyRows(doc).filter((r) => r.signal);
  return { who: "التطبيق", dir: "neutral", conf: null,
    why: weak.length ? `فيه إشارة ${weak.map((r) => r.id).join(" و ")} بس ملهاش ميزة واضحة لمدة شهر` : "مفيش إشارة من الاستراتيجيات المجرّبة النهارده" };
}

// One row per strategy, measured with a one-month hold (20 trading days). G6 has the same entry as F5,
// so with a one-month hold it is the same trades: shown once.
export function strategyRows(doc) {
  return (doc.strat || []).filter((x) => x.id !== "G6" && x.m20).map((x) => {
    const me = x.me || [];
    return { id: x.id, name: x.name, verdict: x.m20.verdict, signal: me[0] === 1, gap: me[1] ?? null,
      mine: me[2] ? { n: me[2], win: me[3], avg: me[4] } : null, m: x.m20, base: x.base20, rot: x.rot };
  }).sort((a, b) => ({ edge: 0, weak: 1, none: 2 }[a.verdict] - { edge: 0, weak: 1, none: 2 }[b.verdict]));
}

export const VERDICT20_AR = { edge: "ليها ميزة", weak: "ميزة ضعيفة", none: "ملهاش ميزة" };

// Plain sentences with the numbers for the headline horizon.
export function quickNumbers(fc, level, h = QUICK_H) {
  const s = fc?.stats?.[h];
  if (!s) return null;
  const f = (x) => `${x >= 0 ? "+" : ""}${(+x).toFixed(1)}%`;
  const up = level === "up" || level === "lean_up", down = level === "down" || level === "lean_down";
  const main = up ? `ممكن يزيد لحد ${f(s.p75)} خلال ${h} أيام تداول`
    : down ? `ممكن ينزل لحد ${f(s.p25)} خلال ${h} أيام تداول`
    : `الأرجح يتحرك بين ${f(s.p25)} و ${f(s.p75)} خلال ${h} أيام تداول`;
  const risk = `خطر النزول المعتاد في الطريق: ${f(s.dip_median)}`;
  return { main, risk, upPct: s.up_pct, s };
}
