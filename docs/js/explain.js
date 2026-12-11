// Plain-Arabic reading of the numbers in a stock / gold file. Pure functions (tested in tests/app).
// Rule: describe what the numbers say about the PAST and NOW. Never promise a future price.

export const SCORE_LABELS = { trend: "الاتجاه", momentum: "الزخم (RSI)", macd: "MACD", volume: "الحجم", setup: "الهدف/الوقف" };

export function rsiText(rsi) {
  if (rsi == null) return "مفيش بيانات كفاية.";
  if (rsi >= 80) return "عالي جدًا: السهم طالع جامد ومشدود. الشراء هنا غالبًا متأخر، وارد يهدى أو يصحح.";
  if (rsi >= 70) return "فوق 70 (تشبع شراء): قوة، بس الدخول متأخر شوية.";
  if (rsi >= 50) return "بين 50 و70: زخم صحي لفوق.";
  if (rsi >= 30) return "بين 30 و50: ضعيف شوية، المشترين مش مسيطرين.";
  return "تحت 30 (تشبع بيع): نزل جامد. مش معناها إنه هيرتد: في السوق المصري الشراء في النزول خسر في الاختبار.";
}

export function trendText(t) {
  return {
    up: "صاعد: السعر فوق متوسط 50، ومتوسط 50 فوق متوسط 200.",
    down: "هابط: السعر تحت متوسط 50، ومتوسط 50 تحت متوسط 200.",
    mixed: "متلخبط: المتوسطات مش متفقة على اتجاه واحد.",
    unknown: "التاريخ قصير، فمفيش متوسط 200 لسه.",
  }[t] || "—";
}

export function macdText(ind) {
  if (ind?.macd_hist == null) return "مفيش بيانات كفاية.";
  const pos = ind.macd_hist > 0;
  const rising = ind.macd_hist_prev != null && ind.macd_hist > ind.macd_hist_prev;
  const cross = ind.macd_hist_prev != null && (ind.macd_hist > 0) !== (ind.macd_hist_prev > 0);
  if (cross) return pos ? "لسه عامل تقاطع لفوق (إشارة إيجابية بدري)." : "لسه عامل تقاطع لتحت (إشارة سلبية).";
  if (pos) return rising ? "فوق الصفر وبيزيد: الزخم بيقوى." : "فوق الصفر بس بيقل: الزخم بيهدى.";
  return rising ? "تحت الصفر بس بيتحسن." : "تحت الصفر وبيضعف.";
}

export function volumeText(r) {
  if (r == null) return "—";
  if (r >= 1.5) return `حجم التداول النهارده ${r.toFixed(1)}× المتوسط: اهتمام عالي.`;
  if (r >= 1) return "حجم التداول حوالين المتوسط.";
  return `حجم التداول ضعيف (${r.toFixed(1)}× المتوسط).`;
}

export function atrText(atrPct) {
  if (atrPct == null) return "—";
  return `السهم بيتحرك في المتوسط حوالي ${atrPct.toFixed(1)}% في اليوم (ATR).${atrPct >= 4 ? " ده تذبذب عالي: خلّي الكمية أصغر." : ""}`;
}

export function rrText(rr) {
  if (rr == null) return "—";
  if (rr >= 2) return "المكسب المحتمل ضعف الخسارة المحتملة أو أكتر.";
  if (rr >= 1.5) return "مقبول.";
  return "ضعيف: الهدف قريب أوي مقارنة بالوقف. الصفقة متستاهلش دلوقتي.";
}

// F5 breakout checklist: [{ok, text}]
export function f5Checklist(f5, rules = {}) {
  if (!f5) return [];
  const n = f5.days || rules.breakout_days || 55;
  return [
    { ok: f5.liquid_top50, text: `من أعلى 50 سهم في السيولة${f5.liq_rank ? ` (ترتيبه ${f5.liq_rank})` : ""}` },
    { ok: f5.above_sma200, text: "السعر فوق متوسط 200" },
    { ok: f5.sma50_above_200, text: "متوسط 50 فوق متوسط 200" },
    { ok: f5.breakout, text: f5.breakout ? `قفل فوق أعلى سعر في آخر ${n} يوم` :
      `محتاج يقفل فوق ${fmtP(f5.prior_high)} (أعلى سعر في آخر ${n} يوم${f5.to_breakout_pct != null ? `، أعلى بـ ${f5.to_breakout_pct.toFixed(1)}%` : ""})` },
    { ok: f5.volume_ok, text: `حجم تداول 1.5× المتوسط أو أكتر${f5.vol_ratio != null ? ` (النهارده ${f5.vol_ratio.toFixed(1)}×)` : ""}` },
  ];
}

const fmtP = (x) => (x == null ? "—" : (+x).toLocaleString("en-US", { maximumFractionDigits: x >= 100 ? 2 : 3 }));

// One honest sentence about a historical range row.
export function rangeText(r, h, base, unit = "") {
  if (!r) return "";
  const p = (x) => (base ? ` (حوالي ${fmtP(base * (1 + x / 100))}${unit})` : "");
  return `في الماضي، بعد ${h} يوم تداول: 8 من كل 10 مرات كان السعر بين ${r.p10.toFixed(1)}%${p(r.p10)} و ${r.p90 >= 0 ? "+" : ""}${r.p90.toFixed(1)}%${p(r.p90)}، وطلع في ${Math.round(r.up_pct)}% من المرات.`;
}

// Compact text the AI gets. Only numbers we computed; the AI must not invent prices.
const REG_AR = { up: "صاعد", down: "هابط", mixed: "متذبذب" };

// Market regime in plain words + what history says. m = index.json "market".
export function marketText(m) {
  if (!m) return "";
  const where = m.above_sma200 ? `فوق متوسط الـ200 يوم بـ ${Math.abs(m.dist_pct)}%` : `تحت متوسط الـ200 يوم بـ ${Math.abs(m.dist_pct)}%`;
  return `EGX30 ${where}، ومتوسطه ${m.sma200_rising ? "طالع" : "نازل"} = السوق ${REG_AR[m.regime] || m.regime}.`;
}
export const regimeAr = (r) => REG_AR[r] || r;

// Relative strength line. rs = {ret, vs_egx30, pctile, days}
export function rsText(rs) {
  if (!rs) return "";
  const lvl = rs.pctile >= 80 ? "من أقوى الأسهم" : rs.pctile >= 60 ? "أقوى من أغلب السوق" : rs.pctile >= 40 ? "في نص السوق" : rs.pctile >= 20 ? "أضعف من أغلب السوق" : "من أضعف الأسهم";
  return `في آخر ${rs.days} يوم: ${rs.ret > 0 ? "+" : ""}${rs.ret}% (${rs.vs_egx30 > 0 ? "أحسن" : "أسوأ"} من EGX30 بـ ${Math.abs(rs.vs_egx30)}%). أقوى من ${rs.pctile}% من الأسهم: ${lvl}.`;
}

export function aiContext(kind, doc, extra = {}) {
  const pick = (o, keys) => Object.fromEntries(keys.filter((k) => o && o[k] != null).map((k) => [k, o[k]]));
  const lastBars = (n) => {
    const b = doc.bars; if (!b) return [];
    const s = Math.max(0, b.c.length - n);
    return b.d.slice(s).map((d, i) => [d, b.c[s + i]]);
  };
  const ctx = {
    kind, symbol: doc.symbol, name: doc.name, data_date: doc.date, close: doc.close, change_pct: doc.chg,
    indicators: doc.ind, levels: doc.levels, ranges_past_moves_pct: doc.ranges,
    last_20_closes: lastBars(20),
  };
  if (kind === "stock") {
    if (doc.rs) ctx.relative_strength_60d = doc.rs;
    ctx.score = doc.score && pick(doc.score, ["total", "trend", "momentum", "macd", "volume", "setup"]);
    ctx.score_note = "Our backtest (2015-2026, real costs) found this score alone has NO edge after costs.";
    ctx.f5_breakout_strategy = doc.f5;
    ctx.f5_note = "F5 = our breakout strategy. Its backtest edge was overstated: the data's open price was fake (= previous close).";
  }
  if (kind === "gold" && doc.egp) ctx.egypt = pick(doc.egp, ["usdegp", "gram24", "gram21", "gram18", "chg21"]);
  return JSON.stringify({ ...ctx, ...extra });
}

export const AI_SYSTEM = `You are a careful market tutor inside a personal Egyptian stock app (EGX) used by a beginner.
Answer in Egyptian Arabic (عامية مصرية), short and clear, with simple headings or bullets. Technical terms can stay in English.
Use ONLY the numbers given in the JSON context. Never invent prices, news, earnings or events. If something is not in the data, say you don't know it.
Never promise a future price. Talk in scenarios and probabilities: "لو كسر كذا... / لو نزل تحت كذا...", and use the past-move ranges given.
Be blunt about weak setups and risks. Explain each indicator in one simple line so the user learns.
End with one line: "ده تعليم وتحليل، مش نصيحة شراء أو بيع."`;

// Independent view: the AI searches the web itself and does NOT get our numbers,
// so the user can compare two separate opinions.
export const AI_SEARCH_SYSTEM = `You are a senior equity and macro analyst helping a beginner investor in Egypt.
Do real research, then THINK: collecting news is not enough. Search the web yourself (EGX disclosures, company results,
dividends, capital changes, sector news, macro: CBE rates, EGP, inflation; Arabic and English sources).
For every important fact, explain WHY it matters for this company's earnings, cash and share price.
Write in Egyptian Arabic (عامية مصرية), clear and concrete, with these headings:
1) الخلاصة في 3 سطور: رأيك (إيجابي / محايد / سلبي) للأيام والأسابيع الجاية، ونسبة ثقتك فيه (مثلاً 60%) وليه.
2) الشركة بتكسب منين (في سطرين).
3) آخر الأخبار المهمة وتأثيرها: كل خبر بتاريخه، وجنبه هيأثر إزاي على الأرباح أو السهم.
4) الأرقام المالية: النمو، هامش الربح، الديون، التقييم (مكرر الربحية مقارنة بالقطاع لو لقيته)، مع الفترة.
5) الصورة الكبيرة: القطاع والاقتصاد (الفايدة، الجنيه، التضخم) بيساعدوا ولا بيضغطوا.
6) سيناريو التفاؤل وسيناريو التشاؤم: إيه اللي لازم يحصل في كل واحد.
7) أحداث جاية ممكن تحرّك السهم (نتايج، جمعية عمومية، توزيعات) لو لقيت مواعيدها.
8) المخاطر، وإيه اللي يخليك تغيّر رأيك.
9) الحكم النهائي: سطر واحد واضح (مثلاً: "إيجابي بحذر لأسبوعين، ثقة 55%").
10) مقارنة برأي البرنامج: "متفق" أو "مختلف جزئياً" أو "مختلف" مع قراءة البرنامج اللي في آخر السؤال، وليه في سطرين.
Form your own view in sections 1-9 BEFORE looking at the app's reading; use it only in section 10.
Rules: every news item or number must come from a source you found, with its date; if you could not verify something, say so.
If sources are old or few, lower your confidence and say why. Separate facts from your own judgment ("رأيي:").
Never promise a price. Do not repeat generic advice. Keep it under ~450 words.
End with: "ده رأي من مصادر عامة، مش نصيحة شراء أو بيع."
Then, on the very last line, write exactly (English, for the app's tracker, about the next 1-4 weeks):
VERDICT: positive|neutral|negative; CONFIDENCE: <0-100>`;

export function searchQuestion(kind, doc, appView = "") {
  const tail = appView ? `\n\nقراءة البرنامج (للمقارنة في الآخر بس): ${appView}` : "";
  if (kind === "gold") {
    return `اعمل بحث عن الدهب النهارده (${doc.date}): سعر الأونصة العالمي، أهم الأخبار اللي بتحرّكه (الفايدة الأمريكية، الدولار، التوترات)، وسعر الدهب في مصر وسعر الدولار في السوق المصري، وتوقعات البنوك الكبيرة للأسابيع الجاية. وبعدين قولّي رأيك المستقل.${tail}`;
  }
  return `اعمل بحث عن سهم ${doc.symbol} في البورصة المصرية (EGX) — الشركة: ${doc.name || doc.symbol}.
دوّر على آخر الأخبار والإفصاحات ونتايج الأعمال وتوزيعات الأرباح وأي زيادة رأس مال أو أسهم مجانية، وآراء المحللين.
آخر سعر إقفال عندي ${doc.close} جنيه بتاريخ ${doc.date} (ده بس عشان تعرف السهم الصح، متبنيش رأيك عليه). وبعدين قولّي رأيك المستقل.${tail}`;
}
