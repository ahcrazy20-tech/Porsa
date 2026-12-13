// Porsa phone app: daily picks, a simulator, and tracking of the user's own trades.
// Data: docs/data/latest.json, written every trading day by the daily GitHub Actions job.
import {
  DEFAULT_RULES, planPortfolio, trackPosition, mmfInterest, tradeScenarios,
  addTradingDays, sideCost, roundTripCostPct, costsFromFile,
} from "./calc.js";
import { priceChart, rsiChart, rangeChart, scoreBars, wireCharts } from "./charts.js";
import {
  SCORE_LABELS, rsiText, trendText, macdText, volumeText, atrText, rrText, f5Checklist, rangeText, aiContext, AI_SYSTEM,
  AI_SEARCH_SYSTEM, searchQuestion, marketText, regimeAr, rsText } from "./explain.js";
import { fetchNews, fetchEvents, canFetchNews } from "./news.js";
import { testGroq, groqResearch } from "./groq.js";
import { QUICK_SYSTEM, GROQ_QUICK_SYSTEM, quickQuestion, combine, LEVEL_AR, appVote, quickNumbers, QUICK_H, strategyRows, VERDICT20_AR } from "./quick.js";
import { parseVerdict, loadTrack, saveTrack, addPrediction, summarize, HORIZONS, NEUTRAL_BAND, confBucket } from "./tracker.js";
import { PROVIDERS, loadAi, saveAi, aiReady, modelOf, listModels, askAi, askAiWithSearch, testGeminiSearch, withTimeout, canSearch, mdLite } from "./ai.js";
import { LESSONS, GLOSSARY, PATTERN_INFO, candleSvg } from "./learn.js";
import { BUILD } from "./version.js";

const RAW_URL = "https://raw.githubusercontent.com/ahcrazy20-tech/Porsa/main/docs/data/latest.json";
const APPDATA_URL = "https://raw.githubusercontent.com/ahcrazy20-tech/Porsa/app-data/";
const APK_URL = "https://github.com/ahcrazy20-tech/Porsa/releases/download/app-latest/porsa.apk";
const LS = { data: "porsa.data", positions: "porsa.positions", closed: "porsa.closed", capital: "porsa.capital",
  index: "porsa.index", gold: "porsa.gold" };

const state = {
  data: null, source: null, tab: "today", simCapital: null, prefill: null,
  upd: null, aiSearch: {}, lesson: null, glossQ: "",
  index: null, indexErr: false, docs: {}, sym: null, docErr: null, goldErr: false, q: "",
  quick: {}, full: false,
  range: 130, candles: true, goldView: "usd", ai: {}, modelList: {}, aiMsg: null, update: null,
};
const isNative = () => !!window.Capacitor?.isNativePlatform?.();

// ---------- helpers ----------
const $ = (sel, root = document) => root.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (x, d = 2) => (x == null || !Number.isFinite(+x) ? "—" : (+x).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }));
const money = (x) => `<span class="num">${fmt(x, 0)}</span> ج`;
const price = (x) => `<span class="num">${fmt(x, x >= 100 ? 2 : 3)}</span>`;
const pct = (x, d = 1) => (x == null || !Number.isFinite(+x) ? "—" : `<span class="num ${x >= 0 ? "good" : "bad"}">${x >= 0 ? "+" : ""}${fmt(x, d)}%</span>`);
const load = (k, def) => { try { return JSON.parse(localStorage.getItem(k)) ?? def; } catch { return def; } };
const save = (k, v) => localStorage.setItem(k, JSON.stringify(v));
const todayIso = () => new Date().toISOString().slice(0, 10);
const rules = () => ({ ...DEFAULT_RULES, ...(state.data?.strategy?.rules || {}) });
const costs = () => costsFromFile(state.data?.costs);
const stats = () => state.data?.strategy?.stats || null;
const signals = () => state.data?.signals || [];
// Price history of a stock: the daily file (top-50 + signals) first, else the stock's own analysis file.
const quote = (sym) => {
  const q = state.data?.quotes?.[sym];
  if (q) return q;
  const d = state.docs[`stocks/${sym}.json`];
  return d?.bars ? { name: d.name, close: d.close, atr: d.ind?.atr, dates: d.bars.d, closes: d.bars.c } : undefined;
};
// Load the analysis files of held stocks that are not in the daily file (once per session each).
function loadMissingQuotes(syms) {
  const miss = syms.filter((s) => !quote(s) && !state.docTried?.[s]);
  if (!miss.length) return;
  state.docTried = state.docTried || {};
  miss.forEach((s) => { state.docTried[s] = true; });
  Promise.all(miss.map((s) => loadDoc(`stocks/${s}.json`))).then(() => state.tab === "mine" && render());
}
const daysBetween = (a, b) => Math.round((new Date(b) - new Date(a)) / 86400000);

// ---------- data ----------
async function fetchJson(url) {
  const r = await fetch(url, { cache: "no-store" });
  if (!r.ok) throw new Error(`${url}: ${r.status}`);
  return r.json();
}

async function loadData() {
  const tries = [
    [`${RAW_URL}?t=${Date.now()}`, "live"],
    ["data/latest.json", "live"],
  ];
  for (const [url, src] of tries) {
    try {
      const d = await fetchJson(url);
      if (d && d.schema_version) {
        save(LS.data, d);
        return { data: d, source: d.sample ? "sample" : src };
      }
    } catch { /* try the next one */ }
  }
  const cached = load(LS.data, null);
  if (cached && !cached.sample) return { data: cached, source: "cache" };
  try {
    return { data: await fetchJson("data/sample.json"), source: "sample" };
  } catch {
    return { data: cached, source: cached ? "cache" : null };
  }
}

function showDataLine() {
  const d = state.data;
  const line = $("#data-line");
  const banner = $("#banner");
  banner.hidden = true;
  if (!d) {
    line.textContent = "مفيش بيانات";
    banner.hidden = false;
    banner.textContent = "مقدرتش أحمّل البيانات. اتأكد من النت ودوس ⟳.";
    return;
  }
  line.innerHTML = `بيانات إقفال <span class="num">${esc(d.data_date)}</span>`;
  const age = daysBetween(d.data_date, todayIso());
  if (state.source === "sample") {
    banner.hidden = false;
    banner.textContent = "دي بيانات تجريبية من الـ backtest لحد ما التشغيل اليومي يشتغل أول مرة. متاخدش منها قرار.";
  } else if (state.source === "cache") {
    banner.hidden = false;
    banner.textContent = "أنت أوفلاين: دي آخر بيانات اتحمّلت.";
  } else if (age > 4) {
    banner.hidden = false;
    banner.textContent = `البيانات قديمة (${age} يوم). يمكن التشغيل اليومي وقف: افتح Actions في GitHub واتأكد.`;
  }
}

// ---------- tab: today's picks ----------
function viewToday() {
  const d = state.data;
  if (!d) return `<div class="card">مفيش بيانات لسه.</div>`;
  const r = rules();
  const sigs = signals();
  const backupSet = new Set((d.orders?.buy || []).filter((o) => o.backup).map((o) => o.symbol));
  let html = `<h2>ترشيحات بعد إقفال <span class="num">${esc(d.data_date)}</span></h2>
    ${marketCard()}
    <button class="lrow big" data-tab="compare" style="margin-bottom:10px"><span class="ti">⚖️</span><span><b>قارن 5 استراتيجيات</b><br><span class="small muted">F5 و G6 و C3 ومومنتم وبولينجر: الأرقام الحقيقية وترشيحات كل واحدة</span></span></button>`;
  if (!sigs.length) {
    const yrs = (String(stats()?.period || "").match(/\d{4}/g) || []).map(Number);
    const span = yrs.length >= 2 ? Math.max(yrs[yrs.length - 1] - yrs[0] + 1, 1) : 11;
    const perYear = stats() ? Math.round(stats().trades / span) : 75;
    html += `<div class="card"><h3>مفيش إشارة شراء النهارده</h3>
      <p>ده الطبيعي في أغلب الأيام: الاستراتيجية بتدّي حوالي <span class="num">${perYear}</span> إشارة في السنة كلها.
      الفلوس الفاضية تفضل في صندوق نقدي (عائد حوالي <span class="num">${fmt(d.cash_rate_pct, 1)}%</span> في السنة).</p></div>`;
  }
  const g6 = d.g6;
  if (g6 && ((g6.orders?.buy || []).length || (g6.orders?.sell || []).length)) {
    html += `<div class="card"><h3>محفظة G6: أوامر بكرة قرب الإقفال</h3>
      ${(g6.orders.sell || []).map((o) => `<div>🔴 بيع <span class="ltr">${esc(o.symbol)}</span> <span class="muted small">(${esc(reasonAr(o.reason))})</span></div>`).join("")}
      ${(g6.orders.buy || []).map((o) => `<div>🟢 ${o.backup ? "احتياطي" : "شراء"} <span class="ltr">${esc(o.symbol)}</span> لحد ${price(o.max_entry)}، وقف حوالي ${price(o.est_stop)}</div>`).join("")}
      <div class="btns"><button class="btn ghost" data-tab="paper" data-paper="G6">محفظة G6</button></div></div>`;
  }
  for (const s of sigs) {
    const riskPct = ((s.close - s.est_stop) / s.close) * 100;
    html += `<div class="card">
      <div class="row"><span class="sym ltr">${esc(s.symbol)}</span>
        <span class="tag ${backupSet.has(s.symbol) ? "" : "go"}">${backupSet.has(s.symbol) ? "احتياطي" : `ترتيب ${s.rank}`}</span></div>
      ${s.name ? `<div class="muted small ltr" style="text-align:right">${esc(s.name)}</div>` : ""}
      <dl class="kv">
        <dt>سعر الإقفال</dt><dd>${price(s.close)}</dd>
        <dt>أقصى سعر للشراء (بكرة على الفتح)</dt><dd>${price(s.max_entry)}</dd>
        <dt>وقف الخسارة التقريبي</dt><dd>${price(s.est_stop)} <span class="muted small">(${pct(-riskPct)})</span></dd>
        <dt>الصعود في آخر 120 يوم</dt><dd>${pct(s.ret120_pct)}</dd>
        <dt>متوسط التداول اليومي</dt><dd>${money(s.value_med_egp)}</dd>
      </dl>
      <div class="order"><b>في ثاندر</b>
        أمر <b style="display:inline">Limit شراء</b> بسعر ${price(s.max_entry)} صلاحية يوم واحد (DAY). لو السهم فتح أعلى من كده، الأمر مش هيتنفذ، وده المطلوب: الاستراتيجية مبتشتريش لو الفتح طلع أكتر من <span class="num">${r.max_gap_pct}%</span>.
      </div>
      <div class="btns"><button class="btn" data-sim="${esc(s.symbol)}">احسبلي الكمية</button>
        <button class="btn ghost" data-bought="${esc(s.symbol)}">اشتريته</button></div>
    </div>`;
  }
  html += statsCard();
  return html;
}

function marketCard(compact = false) {
  const m = state.index?.market;
  if (!m) {
    if (!state.index && !state.idxTried) { state.idxTried = true; loadIndex().then(() => render()).catch(() => {}); }
    return "";
  }
  const h = m.hist || {}, cur = h[m.regime];
  const fx = m.usdegp;
  let html = `<div class="card"><h3>حالة السوق: ${esc(regimeAr(m.regime))}</h3><p class="small">${esc(marketText(m))}
    ${m.breadth_above200_pct != null ? ` و${fmt(m.breadth_above200_pct, 0)}% من الأسهم فوق متوسط 200 بتاعها.` : ""}</p>`;
  if (fx) html += `<p class="small">الدولار: <span class="num">${fmt(fx.last, 2)}</span> جنيه (${fx.chg20 > 0 ? "+" : ""}${fmt(fx.chg20, 1)}% في شهر، ${fx.chg250 > 0 ? "+" : ""}${fmt(fx.chg250, 1)}% في سنة). الجنيه لما بيضعف، الأسهم بالجنيه بتميل تطلع اسمياً.</p>`;
  if (!compact && cur) {
    html += `<p class="small muted">في الماضي (من 2015)، في الأيام اللي السوق كان فيها ${esc(regimeAr(m.regime))}، نص الأسهم أو أكتر طلعت بعد 20 يوم في ${fmt(cur.pos_share, 0)}% من الأيام (متوسط ${cur.median_20d > 0 ? "+" : ""}${fmt(cur.median_20d, 1)}%).
      للمقارنة: صاعد ${fmt(h.up?.pos_share, 0)}%، هابط ${fmt(h.down?.pos_share, 0)}%، متذبذب ${fmt(h.mixed?.pos_share, 0)}%.
      بصراحة: "السوق صاعد" لوحده مش ضمان، والأرقام دي قبل المصاريف.</p>`;
  }
  return html + `</div>`;
}

function statsCard() {
  const st = stats();
  if (!st) return "";
  const r = rules();
  return `<h2>الاستراتيجية بالأرقام (backtest ${esc(st.period || "")})</h2>
  <div class="tiles">
    <div class="tile"><div class="v num">${fmt(st.win_rate_pct, 0)}%</div><div class="l">صفقات كسبانة</div></div>
    <div class="tile"><div class="v">${pct(st.avg_ret_pct)}</div><div class="l">متوسط الصفقة بعد المصاريف</div></div>
    <div class="tile"><div class="v">${pct(st.avg_win_pct, 0)}</div><div class="l">متوسط الصفقة الكسبانة</div></div>
    <div class="tile"><div class="v">${pct(st.avg_loss_pct, 0)}</div><div class="l">متوسط الصفقة الخسرانة</div></div>
    <div class="tile"><div class="v">${pct(st.cagr_pct, 0)}</div><div class="l">في السنة (EGX30: ${pct(st.egx30_cagr_pct, 0)})</div></div>
    <div class="tile"><div class="v">${pct(st.max_dd_pct, 0)}</div><div class="l">أسوأ نزول للمحفظة</div></div>
  </div>
  <div class="card note small" style="margin-top:10px">
    <b>بصراحة:</b> حوالي <span class="num">${fmt(100 - st.win_rate_pct, 0)}%</span> من الصفقات بتخسر (غالبًا حوالي ${pct(st.avg_loss_pct, 0)}).
    المكسب كله جاي من صفقات قليلة بتطلع كتير، فلازم تاخد <b>كل</b> الإشارات وتسيب الكسبانة تجري. لو اخترت على مزاجك هتبوّظ الإحصائيات.
    <b>مهم:</b> سعر الفتح في بيانات TradingView للبورصة المصرية مش حقيقي (غالبًا = إقفال امبارح)، فالأرقام دي محسوبة على <b>إقفال اليوم اللي بعد الإشارة</b> (سعر ممكن فعلًا)، والوقف بيتشيك على الإقفال. آخر 5 سنين F5 كانت <b>أضعف من EGX30</b>. شوف "قارن 5 استراتيجيات" فوق. المحفظة الورقية هي الحكم.
    الأرقام دي من الماضي ومش وعد. القواعد: شراء لما السهم يقفل فوق أعلى سعر في <span class="num">${r.breakout_days}</span> يوم وهو في اتجاه صاعد،
    وقف أولي = سعر الشراء − <span class="num">${r.stop_atr}</span>×ATR، وقف متحرك = أعلى إقفال − <span class="num">${r.trail_atr}</span>×ATR، وأقصى مدة <span class="num">${r.max_hold_days}</span> يوم تداول، و<span class="num">${r.slots}</span> أسهم بالتساوي.
  </div>`;
}

// ---------- strategies side by side (app-data/strategies.json) ----------
const VERDICT_TAG = { strong: "go", mixed: "", weak: "stop" };
async function loadCompare(force = false) {
  if (force) delete state.docs["strategies.json"];
  await loadIndex();
  const d = await loadDoc("strategies.json");
  state.cmpErr = !d;
  if (state.tab === "compare") render();
}

function viewCompare() {
  const d = state.docs["strategies.json"];
  if (!d) return state.cmpErr ? appDataMissing() : `<div class="card">بيحمّل المقارنة…</div>`;
  const list = d.strategies || [];
  const st = (s) => s.stats || {};
  let html = `<h2>مقارنة الاستراتيجيات (إقفال <span class="num">${esc(d.data_date)}</span>)</h2>
  <div class="card note small"><b>اتحسبت إزاي:</b> كل أمر بيتنفذ على <b>إقفال اليوم اللي بعد الإشارة</b> (مش سعر الفتح، لأنه مزيف في البيانات)،
    + انزلاق + مصاريف ثاندر كاملة. الوقف بيتشيك على الإقفال ويتباع تاني يوم. الفلوس الفاضية في صندوق نقدي. نفس الأسهم ونفس الفترة للكل.
    <br><b>بصراحة:</b> جربنا حوالي <span class="num">${d.tries_total || 135}</span> فكرة على نفس البيانات، فالأحسن فيهم جزء من تفوقه ممكن يكون حظ. الماضي مش وعد.</div>
  <div class="card"><table><thead><tr><th>الاستراتيجية</th><th>في السنة</th><th>آخر 5 سنين</th><th>أسوأ نزول</th><th>النهارده</th></tr></thead><tbody>
    ${list.map((s) => `<tr><td><a href="#cmp-${esc(s.id)}">${esc(s.id)}</a></td><td>${pct(st(s).cagr_pct, 0)}</td>
      <td>${pct(st(s).cagr_recent_pct, 0)}</td><td>${pct(st(s).max_dd_pct, 0)}</td>
      <td class="num">${s.rotation ? "يمسك " + s.picks.length : s.picks.length}</td></tr>`).join("")}
    <tr class="muted"><td>EGX30</td><td>${pct(st(list[0] || {}).egx30_cagr_pct, 0)}</td><td>${pct(st(list[0] || {}).egx30_cagr_recent_pct, 0)}</td>
      <td>${pct(st(list[0] || {}).egx30_dd_pct, 0)}</td><td>—</td></tr>
    <tr class="muted"><td>صندوق نقدي</td><td>${pct(st(list[0] || {}).mmf_cagr_pct, 0)}</td><td>—</td><td>0%</td><td>—</td></tr>
  </tbody></table>
  <p class="small muted">"في السنة" = متوسط نمو الحساب في السنة من ${esc((st(list[0] || {}).period || "").slice(0, 4))}. "آخر 5 سنين" = من 2022.</p></div>`;
  for (const s of list) {
    const x = st(s);
    const picks = s.picks || [];
    html += `<div class="card" id="cmp-${esc(s.id)}">
      <div class="row"><h3 style="margin:0">${esc(s.name)}</h3><span class="tag ${VERDICT_TAG[s.verdict] || ""}">${esc(s.verdict_ar)}</span></div>
      <p><b>الفكرة:</b> ${esc(s.idea)}</p>
      <p class="small"><b>القواعد:</b> ${esc(s.how)}</p>
      <div class="tiles">
        <div class="tile"><div class="v">${pct(x.cagr_pct, 0)}</div><div class="l">في السنة (EGX30 ${pct(x.egx30_cagr_pct, 0)})</div></div>
        <div class="tile"><div class="v">${pct(x.cagr_recent_pct, 0)}</div><div class="l">من 2022 (EGX30 ${pct(x.egx30_cagr_recent_pct, 0)})</div></div>
        <div class="tile"><div class="v">${pct(x.max_dd_pct, 0)}</div><div class="l">أسوأ نزول للحساب</div></div>
        <div class="tile"><div class="v num">${esc(x.years_beat_egx30 || "—")}</div><div class="l">سنين كسبت فيها EGX30</div></div>
        <div class="tile"><div class="v num">${fmt(x.win_rate_pct, 0)}%</div><div class="l">صفقات كسبانة (${fmt(x.trades, 0)} صفقة)</div></div>
        <div class="tile"><div class="v">${pct(x.avg_ret_pct)}</div><div class="l">متوسط الصفقة بعد المصاريف</div></div>
      </div>
      <h4>${s.rotation ? "الأسهم اللي ماسكها دلوقتي (أقوى 5)" : "إشارات شراء النهارده"}</h4>
      ${picks.length ? `<div class="list">${picks.map((p) => `<button class="lrow" data-open="${esc(p.symbol)}"><span class="ltr sym2">${esc(p.symbol)}</span>
          <span class="nm ltr">${esc(p.name || "")}</span><span>${price(p.close)}</span>
          <span class="small">${p.est_stop ? "وقف " + price(p.est_stop) : pct(p.ret120_pct, 0)}</span></button>`).join("")}</div>`
        : `<p class="muted small">مفيش النهارده. ده طبيعي لما السوق مش طالع.</p>`}
      ${(s.near || []).length ? `<p class="small"><b>قريبين من الإشارة:</b> ${s.near.map((n) => `<button class="btn ghost" style="padding:2px 8px;min-height:0" data-open="${esc(n.symbol)}">${esc(n.symbol)} ${fmt(n.gap_pct, 1)}%</button>`).join(" ")}
        <br><span class="muted">(النسبة = لازم يطلع قد إيه عشان يكسر القمة)</span></p>` : ""}
      ${(s.holding || []).length && !s.rotation ? `<p class="small"><b>في الـ backtest ماسكة دلوقتي:</b> ${s.holding.map((h) => `${esc(h.symbol)} ${pct(h.ret_pct, 0)}`).join("، ")}
        <br><span class="muted">دي صفقات اتفتحت قبل كده. متدخلش فيها متأخر: الإشارة فاتت.</span></p>` : ""}
      <details><summary>سنة بسنة مقابل EGX30</summary><table><thead><tr><th>السنة</th><th>${esc(s.id)}</th><th>EGX30</th></tr></thead><tbody>
        ${(s.yearly || []).map((y) => `<tr><td class="num">${y.year}</td><td>${pct(y.strategy, 0)}</td><td>${pct(y.egx30, 0)}</td></tr>`).join("")}
      </tbody></table></details>
      ${(s.recent_trades || []).length ? `<details><summary>آخر صفقات في الـ backtest</summary><table><tbody>
        ${s.recent_trades.slice().reverse().map((t) => `<tr><td class="ltr">${esc(t.symbol)}</td><td class="num small">${esc(t.exit_date)}</td><td>${pct(t.ret_pct, 1)}</td></tr>`).join("")}
      </tbody></table></details>` : ""}
    </div>`;
  }
  html += `<div class="card note small"><b>إزاي تقرا ده:</b> كل الاستراتيجيات اللي بتشتغل في السوق المصري هنا "اتباع اتجاه": بتدّي إشارات كتير لما السوق طالع وقليلة أو صفر لما هادي أو نازل.
    الاستراتيجية اللي "بتجيب أسهم كل يوم" (زي المومنتم الشهري) طلعت هي الأضعف. G6 و F5 ليهم نفس إشارة الدخول، الفرق في الخروج.
    المحفظة الورقية لسه شغالة على F5 بس.</div>`;
  return html;
}

// ---------- tab: simulator ----------
function viewSim() {
  const d = state.data;
  const r = rules();
  const capital = state.simCapital ?? load(LS.capital, 100000);
  const mine = load(LS.positions, []);
  const plan = planPortfolio(capital, signals(), mine.length, { ...d, heldSymbols: mine.map((p) => p.symbol) });
  const rate = d?.cash_rate_pct ?? 0;
  let html = `<h2>المحاكي: لو حطيت فلوس النهارده</h2>
  <div class="card">
    <label for="cap">المبلغ اللي هتشغّله في الاستراتيجية (جنيه)</label>
    <input id="cap" inputmode="decimal" value="${capital}">
    <p class="small muted">بيتقسم على <span class="num">${r.slots}</span> خانات، كل خانة ${money(plan.slot)}.
    ${mine.length ? `عندك <span class="num">${mine.length}</span> سهم مفتوح في "محفظتي"، فاضل <span class="num">${plan.free}</span> خانة.` : ""}</p>
  </div>`;

  if (plan.slot < 5000) {
    html += `<div class="banner">المبلغ صغير: المصاريف الثابتة (2 جنيه + 1 جنيه رقابة في كل أمر) هتبقى نسبة كبيرة. مصاريف الشراء والبيع لخانة ${money(plan.slot)} ≈ <span class="num">${fmt(roundTripCostPct(plan.slot, 0.3, costs()), 2)}%</span>.</div>`;
  }

  if (!plan.buys.length) {
    html += `<div class="card"><h3>${signals().length ? "مفيش خانة فاضية للإشارات النهارده" : "مفيش إشارة شراء النهارده"}</h3>
      كل المبلغ (${money(plan.idle)}) يفضل في صندوق نقدي. بعائد حوالي <span class="num">${fmt(rate, 1)}%</span> في السنة ده بيجيب حوالي
      ${money(mmfInterest(plan.idle, rate, 30))} في الشهر. افتح التطبيق كل يوم بعد الساعة 4 العصر وشوف لو فيه إشارة.</div>`;
  }

  for (const b of plan.buys) {
    const s = b.signal;
    const sellBy = addTradingDays(d.data_date, r.max_hold_days + 1);
    html += `<div class="card">
      <div class="row"><span class="sym ltr">${esc(s.symbol)}</span><span class="tag go">اشتري بكرة</span></div>
      <dl class="kv">
        <dt>الكمية</dt><dd class="num">${fmt(b.shares, 0)} سهم</dd>
        <dt>سعر الأمر (Limit)</dt><dd>${price(b.maxEntry)}</dd>
        <dt>الفلوس المتوقعة (بالمصاريف)</dt><dd>${money(b.cashExpected)}</dd>
        <dt>أقصى فلوس لو اتنفذ على سعر الأمر</dt><dd>${money(b.cashWorst)}</dd>
        <dt>مصاريف الشراء</dt><dd>${money(b.buyFees)}</dd>
        <dt>وقف الخسارة التقريبي</dt><dd>${price(b.stop)}</dd>
        <dt>الخسارة لو الوقف اتضرب</dt><dd><span class="bad">${money(-b.lossAtStop)}</span> <span class="muted small">(${pct(-b.lossAtStopPct)})</span></dd>
      </dl>
      <div class="order"><b>هتبيع إمتى؟</b>
        مفيش هدف ثابت. هتبيع في أول حالة من دول:
        <ol>
          <li>السعر نزل لوقف الخسارة (بيتحرك لفوق بس، و"محفظتي" بتحسبه كل يوم).</li>
          <li>عدّى <span class="num">${r.max_hold_days}</span> يوم تداول (حوالي <span class="num">${esc(sellBy)}</span>): تبيع على الفتح.</li>
        </ol>
        في المتوسط الصفقة بتقعد حوالي <span class="num">${fmt(stats()?.avg_days, 0)}</span> يوم. الخسرانة بتقفل بسرعة والكسبانة بتطول.
      </div>
      ${scenarioBlock(b.cashExpected)}
    </div>`;
  }

  if (plan.buys.length) {
    html += `<div class="card"><h3>الباقي في صندوق نقدي</h3>
      ${money(plan.idle)} بعائد حوالي <span class="num">${fmt(rate, 1)}%</span> في السنة ≈ ${money(mmfInterest(plan.idle, rate, 30))} في الشهر.</div>`;
  }
  if (plan.backups.length) {
    html += `<div class="card note small"><b>احتياطي:</b> ${plan.backups.map((b) => `<span class="ltr">${esc(b.signal.symbol)}</span>`).join("، ")}.
      تشتريه بس لو سهم من اللي فوق مااتنفذش (فتح أعلى من سعر الأمر).</div>`;
  }
  html += portfolioOutlook(capital);
  return html;
}

function scenarioBlock(amount) {
  const sc = tradeScenarios(amount, stats());
  if (!sc) return "";
  return `<details style="margin-top:10px"><summary>النتايج المحتملة للصفقة دي (من التاريخ)</summary>
    <dl class="kv">
      <dt>احتمال تكسب</dt><dd class="num">${fmt(sc.winRate, 0)}%</dd>
      <dt>لو كسبت (متوسط)</dt><dd><span class="good">${money(sc.avgWin)}</span></dd>
      <dt>لو خسرت (متوسط)</dt><dd><span class="bad">${money(sc.avgLoss)}</span></dd>
      <dt>النتيجة الأكثر تكرارًا (الوسيط)</dt><dd><span class="${sc.median >= 0 ? "good" : "bad"}">${money(sc.median)}</span></dd>
      <dt>متوسط الصفقة على المدى الطويل</dt><dd><span class="${sc.avgTrade >= 0 ? "good" : "bad"}">${money(sc.avgTrade)}</span></dd>
    </dl>
    <p class="small muted">يعني الأغلب إنك تخسر في الصفقة الواحدة، والمكسب بييجي من صفقة من كل 3 تقريبًا بتطلع كويس. ده مش وعد.</p>
  </details>`;
}

function portfolioOutlook(capital) {
  const st = stats();
  if (!st) return "";
  const good = capital * (1 + st.cagr_pct / 100);
  const dd = capital * (1 + st.max_dd_pct / 100);
  return `<h2>المحفظة كلها على سنة (من التاريخ)</h2>
  <div class="card">
    <dl class="kv">
      <dt>لو السنة زي المتوسط التاريخي (${pct(st.cagr_pct, 0)})</dt><dd>${money(good)}</dd>
      <dt>أسوأ نزول حصل قبل كده (${pct(st.max_dd_pct, 0)})</dt><dd><span class="bad">${money(dd)}</span></dd>
      <dt>مؤشر EGX30 في نفس الفترة</dt><dd>${pct(st.egx30_cagr_pct, 0)} في السنة</dd>
    </dl>
    <p class="small muted">في سنين كتير الاستراتيجية خسرت أو جت ورا المؤشر، والمتوسط ده معمول بالجنيه اللي قيمته نزلت. حط بس فلوس تقدر تستحمل إنها تنزل التلت.</p>
  </div>`;
}

// ---------- tab: my positions ----------
function viewMine() {
  const r = rules();
  const mine = load(LS.positions, []);
  const closed = load(LS.closed, []);
  const pre = state.prefill || {};
  if (!state.index && !state.indexErr) loadIndex().then(() => state.tab === "mine" && render());
  loadMissingQuotes(mine.map((p) => p.symbol));
  const syms = [...new Set([...Object.keys(state.data?.quotes || {}), ...(state.index?.stocks || []).map((r) => r.s)])].sort();
  let html = `<h2>محفظتي (الأسهم اللي اشتريتها، والتجارب)</h2>`;
  if (!mine.length) html += `<div class="card muted">مفيش أسهم مسجلة. لما تشتري من ثاندر، سجّل السهم هنا والتطبيق هيقولك تحط الوقف فين كل يوم.</div>`;
  for (const p of mine) {
    const q = quote(p.symbol);
    const t = trackPosition(p, q, r, costs());
    const act = {
      hold: `<span class="tag go">كمّل</span>`,
      sell_stop: `<span class="tag stop">بيع على الفتح</span>`,
      sell_time: `<span class="tag stop">خلصت المدة: بيع</span>`,
      new: `<span class="tag go">جديد</span>`,
      no_data: `<span class="tag">مفيش بيانات للسهم</span>`,
    }[t.action];
    html += `<div class="card">
      <div class="row"><span class="sym ltr">${esc(p.symbol)}</span><span>${p.paper ? `<span class="tag">📝 تجربة</span> ` : ""}${act}</span></div>
      ${p.paper && p.forecast ? `<div class="small muted">التوقع وقت الشراء: ${esc(LEVEL_AR[p.forecast] || p.forecast)}</div>` : ""}
      <dl class="kv">
        <dt>اشتريت</dt><dd><span class="num">${fmt(p.shares, 0)}</span> × ${price(p.buy_price)} في <span class="num">${esc(p.buy_date)}</span></dd>
        <dt>آخر إقفال</dt><dd>${price(t.lastClose)} <span class="muted small num">${esc(t.lastDate || "")}</span></dd>
        <dt>الربح/الخسارة بعد مصاريف البيع</dt><dd>${t.pnl == null ? "—" : `<span class="${t.pnl >= 0 ? "good" : "bad"}">${money(t.pnl)}</span> (${pct(t.pnlPct)})`}</dd>
        <dt>أعلى إقفال من ساعة الشراء</dt><dd>${price(t.highestClose)}</dd>
        <dt>أيام التداول</dt><dd class="num">${t.daysHeld ?? "—"} / ${r.max_hold_days}</dd>
      </dl>
      <div class="order"><b>وقف الخسارة في ثاندر: ${price(t.stop)}</b>
        ${t.action === "new" ? `مفيش إقفال بعد الشراء لسه. حط أمر <b style="display:inline">Stop Sell</b> بسعر تفعيل ${price(t.stop)} وكمية <span class="num">${fmt(p.shares, 0)}</span>، صلاحية GTC. الرقم هيتحدث بعد أول إقفال.` : ""}
        ${t.action === "hold" ? `أمر <b style="display:inline">Stop Sell</b> بسعر تفعيل ${price(t.stop)} وكمية <span class="num">${fmt(p.shares, 0)}</span>، صلاحية GTC. لو الرقم ده أعلى من أمرك الحالي، عدّل الأمر. الوقف بيطلع لفوق بس، عمره ما ينزل.` : ""}
        ${t.action === "sell_stop" ? `السهم قفل تحت الوقف. لو أمر الـ Stop Sell ماتنفذش، بيع بكرة على الفتح.` : ""}
        ${t.action === "sell_time" ? `عدّى ${r.max_hold_days} يوم تداول. بيع بكرة على الفتح.` : ""}
        ${t.action === "no_data" ? `السهم مش في ملف البيانات، فمش قادر أحسب الوقف المتحرك. الوقف الأولي: ${price(t.initialStop)}.` : ""}
        ${t.historyComplete === false ? `<div class="small muted">الشراء أقدم من البيانات المتاحة، فأعلى إقفال ممكن يكون أعلى من كده.</div>` : ""}
      </div>
      <div class="btns"><button class="btn ghost" data-close="${esc(p.id)}">بعته</button>
        <button class="btn danger" data-del="${esc(p.id)}">امسح</button></div>
    </div>`;
  }

  html += `<h2>سجّل سهم اشتريته</h2>
  <form id="add" class="card">
    <label for="f-sym">السهم</label>
    <input id="f-sym" class="ltr" list="symlist" autocapitalize="characters" required value="${esc(pre.symbol || "")}">
    <datalist id="symlist">${syms.map((s) => `<option value="${esc(s)}">`).join("")}</datalist>
    <label for="f-date">تاريخ الشراء</label>
    <input id="f-date" type="date" required value="${esc(pre.date || todayIso())}">
    <label for="f-price">سعر التنفيذ الفعلي (من ثاندر)</label>
    <input id="f-price" inputmode="decimal" required value="${esc(pre.price || "")}">
    <label for="f-shares">الكمية</label>
    <input id="f-shares" inputmode="decimal" required value="${esc(pre.shares || "")}">
    <label for="f-atr">ATR يوم الإشارة (بيتملى لوحده لو جاي من الترشيحات)</label>
    <input id="f-atr" inputmode="decimal" value="${esc(pre.atr || "")}">
    <div class="btns"><button class="btn" type="submit">سجّل</button></div>
  </form>`;

  if (closed.length) {
    const total = closed.reduce((a, c) => a + c.pnl, 0);
    const wins = closed.filter((c) => c.pnl > 0).length;
    html += `<h2>صفقاتي المقفولة</h2><div class="card">
      <p>الإجمالي: <span class="${total >= 0 ? "good" : "bad"}">${money(total)}</span> — كسبت في <span class="num">${wins}</span> من <span class="num">${closed.length}</span></p>
      <p class="small muted">📝 = تجربة (شراء على الورق من صفحة التحليل).</p>
      <div class="scroll"><table><thead><tr><th>السهم</th><th>من</th><th>لحد</th><th class="num">النتيجة</th></tr></thead><tbody>
      ${closed.slice().reverse().map((c) => `<tr><td class="ltr">${esc(c.symbol)}${c.paper ? " 📝" : ""}</td><td class="num">${esc(c.buy_date)}</td><td class="num">${esc(c.sell_date)}</td><td class="num">${pct(c.pnlPct)}</td></tr>`).join("")}
      </tbody></table></div></div>`;
  }
  html += `<div class="card note small">البيانات دي محفوظة على التليفون ده بس.
    <div class="btns"><button class="btn ghost" id="export">احفظ نسخة</button><button class="btn ghost" id="import">استرجع نسخة</button></div></div>`;
  return html;
}

// ---------- tab: paper portfolio ----------
function paperSwitch() {
  const g = state.data?.g6;
  const cur = state.paperId || "F5";
  const a = state.data?.paper, b = g?.paper;
  const r = (pp) => pp ? (pp.summary?.return_pct ?? (pp.equity / pp.start_equity - 1) * 100) : null;
  return `<div class="seg"><button class="${cur === "F5" ? "on" : ""}" data-paper="F5">F5 ${a ? `<span class="num">${fmt(r(a), 1)}%</span>` : ""}</button>
    <button class="${cur === "G6" ? "on" : ""}" data-paper="G6">G6 ${b ? `<span class="num">${fmt(r(b), 1)}%</span>` : "(لسه)"}</button></div>`;
}

function viewPaper() {
  const isG6 = (state.paperId || "F5") === "G6";
  const g = state.data?.g6;
  const pp = isG6 ? g?.paper : state.data?.paper;
  if (!pp) return `${paperSwitch()}<div class="card">${isG6 ? "محفظة G6 هتبدأ مع أول تشغيل يومي بعد التحديث." : "المحفظة الورقية هتظهر بعد أول تشغيل يومي."}</div>`;
  const sm = pp.summary || {};
  const ret = sm.return_pct ?? ((pp.equity / pp.start_equity - 1) * 100);
  let html = `${paperSwitch()}<h2>${isG6 ? "محفظة G6 الورقية (التنفيذ على الإقفال)" : "محفظة F5 الورقية (البرنامج بيتداول على الورق)"}</h2>
  <div class="tiles">
    <div class="tile"><div class="v">${money(pp.equity)}</div><div class="l">القيمة دلوقتي (بدأت ${money(pp.start_equity)} في <span class="num">${esc(pp.start_date)}</span>)</div></div>
    <div class="tile"><div class="v">${pct(ret)}</div><div class="l">العائد${sm.egx30_return_pct != null ? ` (EGX30: ${pct(sm.egx30_return_pct)})` : ""}</div></div>
  </div>`;
  if ((pp.equity_curve || []).length > 1) html += `<div class="card">${chart(pp.equity_curve)}</div>`;
  const orders = isG6 ? g?.orders : state.data?.orders;
  if (orders && ((orders.buy || []).length || (orders.sell || []).length)) {
    html += `<h2>${isG6 ? "أوامر بكرة قرب الإقفال (آخر نص ساعة)" : "أوامر بكرة على الفتح"}</h2><div class="card">
      ${(orders.sell || []).map((o) => `<div>بيع <span class="ltr">${esc(o.symbol)}</span> <span class="muted small">(${esc(reasonAr(o.reason))})</span></div>`).join("")}
      ${(orders.buy || []).map((o) => `<div>${o.backup ? "احتياطي" : "شراء"} <span class="ltr">${esc(o.symbol)}</span> لحد ${price(o.max_entry)}</div>`).join("")}
    </div>`;
  }
  html += `<h2>المراكز المفتوحة</h2>`;
  if (!(pp.positions || []).length) html += `<div class="card muted">مفيش. الفلوس كلها في الصندوق النقدي.</div>`;
  else {
    html += `<div class="card scroll"><table><thead><tr><th>السهم</th><th class="num">شراء</th><th class="num">آخر</th><th class="num">الوقف</th><th class="num">أيام</th><th class="num">%</th></tr></thead><tbody>
      ${pp.positions.map((p) => `<tr><td class="ltr">${esc(p.symbol)}</td><td class="num">${fmt(p.entry, 2)}</td><td class="num">${fmt(p.last_close, 2)}</td><td class="num">${fmt(p.stop, 2)}</td><td class="num">${p.days_held ?? "—"}</td><td class="num">${pct(p.unrealized_pct)}</td></tr>`).join("")}
      </tbody></table></div>`;
  }
  if ((pp.closed || []).length) {
    html += `<h2>آخر الصفقات المقفولة</h2><div class="card scroll"><table><thead><tr><th>السهم</th><th class="num">خروج</th><th>السبب</th><th class="num">%</th></tr></thead><tbody>
      ${pp.closed.slice().reverse().map((c) => `<tr><td class="ltr">${esc(c.symbol)}${c.paper ? " 📝" : ""}</td><td class="num">${esc(c.exit_date)}</td><td>${esc(reasonAr(c.reason))}</td><td class="num">${pct(c.ret_pct)}</td></tr>`).join("")}
      </tbody></table></div>`;
  }
  html += isG6
    ? `<div class="card note small"><b>G6:</b> ${esc(g.how || "")}<br>بتشتري وتبيع على <b>إقفال</b> اليوم اللي بعد الإشارة: يعني في الحقيقة تحط الأمر في آخر نص ساعة من الجلسة. الوقف بيتشيك على الإقفال بس (مش أي نزول خلال اليوم). بدأت بـ 100 ألف جنبًا إلى جنب مع F5 عشان نقارن الاتنين على بيانات جديدة.</div>`
    : `<div class="card note small">المحفظة الورقية بتنفّذ كل إشارة بالقواعد بالظبط وبمصاريف ثاندر. بعد 3–6 شهور نقارن بيها هل الاستراتيجية شغالة على بيانات جديدة قبل ما تحط فلوس كبيرة.</div>`;
  return html;
}

const reasonAr = (r) => ({ stop: "الوقف", time: "خلصت المدة", end: "مفتوحة", target: "هدف", exit_signal: "إشارة خروج" }[r] || r || "");

// Equity curve: strategy vs EGX30, one axis (both in EGP), direct end labels + touch tooltip.
function chart(rows) {
  const W = 360, H = 200, L = 40, R = 92, T = 10, B = 24;
  const xs = rows.map((_, i) => i);
  const has2 = rows.some((r) => r.egx30 != null);
  const vals = rows.flatMap((r) => [r.equity, has2 ? r.egx30 : null]).filter((v) => v != null);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  const pad = (hi - lo) * 0.08 || hi * 0.05;
  lo -= pad; hi += pad;
  const X = (i) => L + (i / Math.max(xs.length - 1, 1)) * (W - L - R);
  const Y = (v) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const path = (k) => rows.map((r, i) => (r[k] == null ? null : `${X(i).toFixed(1)},${Y(r[k]).toFixed(1)}`)).filter(Boolean).join(" ");
  const ticks = [0, 0.5, 1].map((f) => lo + pad + f * (hi - lo - 2 * pad));
  const last = rows[rows.length - 1];
  let yA = Y(last.equity), yB = has2 ? Y(last.egx30) : null;
  if (has2 && Math.abs(yA - yB) < 14) { const m = (yA + yB) / 2; yA = m + (yA <= yB ? -7 : 7); yB = m + (yA <= yB ? 7 : -7); }
  const id = "c" + Math.random().toString(36).slice(2, 7);
  setTimeout(() => wireChart(id, rows, X, Y, W, has2), 0);
  return `<h3>قيمة المحفظة الورقية مقابل EGX30 (بالجنيه)</h3>
  <div class="legend"><span><i style="background:var(--series-1)"></i>الاستراتيجية</span>${has2 ? `<span><i style="background:var(--series-2)"></i>EGX30 بنفس المبلغ</span>` : ""}</div>
  <div class="chart" id="${id}" dir="ltr">
    <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="منحنى قيمة المحفظة الورقية">
      ${ticks.map((v) => `<line class="grid" x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}"/><text class="axis" x="${L - 4}" y="${Y(v) + 4}" text-anchor="end">${fmt(v / 1000, 0)}k</text>`).join("")}
      <text class="axis" x="${L}" y="${H - 6}">${esc(rows[0].date)}</text>
      <text class="axis" x="${W - R}" y="${H - 6}" text-anchor="end">${esc(last.date)}</text>
      ${has2 ? `<polyline fill="none" class="s2" stroke-width="2" stroke-linejoin="round" points="${path("egx30")}"/>` : ""}
      <polyline fill="none" class="s1" stroke-width="2" stroke-linejoin="round" points="${path("equity")}"/>
      <text class="endlabel" x="${W - R + 6}" y="${yA + 4}">${fmt(last.equity / 1000, 0)}k استراتيجية</text>
      ${has2 ? `<text class="endlabel" x="${W - R + 6}" y="${yB + 4}">${fmt(last.egx30 / 1000, 0)}k EGX30</text>` : ""}
      <line class="cross" y1="${T}" y2="${H - B}" x1="-10" x2="-10" visibility="hidden"/>
      <circle class="dot1" r="4" fill="var(--series-1)" stroke="var(--card)" stroke-width="2" visibility="hidden"/>
      <rect x="${L}" y="${T}" width="${W - L - R}" height="${H - T - B}" fill="transparent"/>
    </svg>
    <div class="tip" hidden></div>
  </div>`;
}

function wireChart(id, rows, X, Y, W, has2) {
  const box = document.getElementById(id);
  if (!box) return;
  const svg = box.querySelector("svg"), cross = svg.querySelector(".cross"), dot = svg.querySelector(".dot1"), tip = box.querySelector(".tip");
  const move = (ev) => {
    const rect = svg.getBoundingClientRect();
    const sx = ((ev.clientX - rect.left) / rect.width) * W;
    let i = 0, best = Infinity;
    rows.forEach((_, k) => { const dd = Math.abs(X(k) - sx); if (dd < best) { best = dd; i = k; } });
    const r = rows[i];
    cross.setAttribute("x1", X(i)); cross.setAttribute("x2", X(i)); cross.setAttribute("visibility", "visible");
    dot.setAttribute("cx", X(i)); dot.setAttribute("cy", Y(r.equity)); dot.setAttribute("visibility", "visible");
    tip.hidden = false;
    tip.innerHTML = `${esc(r.date)}<br>الاستراتيجية: ${fmt(r.equity, 0)}${has2 && r.egx30 != null ? `<br>EGX30: ${fmt(r.egx30, 0)}` : ""}`;
    const px = (X(i) / W) * rect.width;
    tip.style.left = `${Math.min(Math.max(px - 60, 0), rect.width - 130)}px`;
  };
  const leave = () => { tip.hidden = true; cross.setAttribute("visibility", "hidden"); dot.setAttribute("visibility", "hidden"); };
  svg.addEventListener("pointermove", move);
  svg.addEventListener("pointerdown", move);
  svg.addEventListener("pointerleave", leave);
}

// ---------- app data (any stock + gold), from the app-data branch ----------
async function loadIndex(force = false) {
  if (state.index && !force) return state.index;
  try {
    state.index = await fetchJson(`${APPDATA_URL}index.json?t=${Date.now()}`);
    save(LS.index, state.index);
  } catch {
    state.index = load(LS.index, null);
    if (!state.index) state.indexErr = true;
  }
  return state.index;
}

async function loadDoc(path) {
  if (state.docs[path]) return state.docs[path];
  try {
    const d = await fetchJson(`${APPDATA_URL}${path}?t=${(state.index?.generated_at || "").slice(0, 13)}`);
    state.docs[path] = d;
    if (path === "gold.json") save(LS.gold, d);
    return d;
  } catch {
    if (path === "gold.json") return (state.docs[path] = load(LS.gold, null));
    return null;
  }
}

async function openStock(sym) {
  state.sym = sym;
  state.full = false;
  state.tab = "stock";
  render();
  window.scrollTo(0, 0);
  loadStockHist(sym);
  const d = await loadDoc(`stocks/${sym}.json`);
  if (!d) state.docErr = sym;
  if (state.sym === sym) render();
}

const appDataMissing = () => `<div class="card"><h3>ملفات التحليل مش موجودة لسه</h3>
  الملفات دي بتتعمل كل يوم بعد التشغيل اليومي. لو أول مرة: في GitHub افتح <b>Actions</b> ← <b>App data</b> ← <b>Run workflow</b>، واستنى حوالي 5 دقايق، وبعدين دوس ⟳.</div>`;

function rangeButtons() {
  const opts = [[65, "3 شهور"], [130, "6 شهور"], [260, "سنة"]];
  return `<div class="seg">${opts.map(([n, l]) => `<button class="${state.range === n ? "on" : ""}" data-range="${n}">${l}</button>`).join("")}
    <button class="${state.candles ? "on" : ""}" data-candles="1">شموع</button><button class="${state.candles ? "" : "on"}" data-candles="0">خط</button></div>`;
}

function chgLine(chg) {
  if (!chg) return "";
  return `<div class="chips">${[["1d", "يوم"], ["5d", "أسبوع"], ["20d", "شهر"], ["60d", "3 شهور"], ["250d", "سنة"]]
    .filter(([k]) => chg[k] != null).map(([k, l]) => `<span class="chip">${l} ${pct(chg[k])}</span>`).join("")}</div>`;
}

// ---------- candle patterns ----------
const patInfo = () => state.docs["patterns.json"]?.names || null;
function loadPatterns() {           // once per session (a missing file must not loop)
  if (state.patTried) return;
  state.patTried = true;
  loadDoc("patterns.json").then((d) => d && render());
}

function patStatLine(code) {
  const st = state.docs["patterns.json"];
  const r = st?.patterns?.[code]?.["5"], b = st?.baseline?.["5"];
  if (!r || r.n == null || !b) return "";
  return `في البورصة المصرية (${fmt(r.n, 0)} مرة): بعد 5 أيام السهم كان طالع في <b>${fmt(r.up_pct, 0)}%</b> من المرات، ومتوسط الحركة ${pct(r.avg_pct)}. أي يوم عادي: ${fmt(b.up_pct, 0)}% و ${pct(b.avg_pct)}.`;
}

function patternsCard(doc) {
  const info = patInfo();
  if (!info || !doc.pat) return "";
  const bars = doc.bars, last = bars.c.length - 1;
  const recent = doc.pat.filter(([i, c]) => i >= last - 20 && (c !== "doji" || i === last)).slice(-5).reverse();
  return `<h2>أنماط الشموع الأخيرة</h2><div class="card">
    ${recent.length ? recent.map(([i, c]) => `<div class="pat"><div class="row"><b>${esc(info[c].ar)}</b>
      <span class="tag ${info[c].bullish ? "go" : info[c].bullish === false ? "stop" : ""}">${info[c].bullish ? "إيجابي في الكتب" : info[c].bullish === false ? "سلبي في الكتب" : "محايد"}</span></div>
      <div class="small muted"><span class="num">${esc(bars.d[i])}</span>${i === last ? " (آخر يوم)" : ""}</div>
      <div class="small">${patStatLine(c)}</div></div>`).join("")
      : `<p class="muted small">مفيش أنماط واضحة في آخر 20 يوم.</p>`}
    <p class="small muted">⚠️ لوحدها الأنماط مبتفرقش كتير عن أي يوم عادي في بياناتنا، وسعر الفتح عندنا تقريبي. <button class="linkbtn" data-lesson="patterns">اعرف أكتر</button></p></div>`;
}

// ---------- quick forecast: one plain answer ----------
const LEVEL_CLS = { up: "good", lean_up: "good", flat: "", lean_down: "bad", down: "bad" };
const LEVEL_ICON = { up: "⬆️", lean_up: "↗️", flat: "↔️", lean_down: "↘️", down: "⬇️" };

function quickCard(d) {
  const key = `${d.symbol}:${d.date}`;
  const q = state.quick[key] || {};
  const cfg = loadAi();
  let html = `<div class="card quick" id="quick-box"><h3>⚡ التوقع النهائي</h3>`;
  if (!q.res && !q.busy) {
    const who = [aiReady(cfg) ? PROVIDERS[cfg.provider].name.split(" ").pop() : null, cfg.keys?.groq ? "Groq" : null].filter(Boolean);
    html += `<p class="small muted">التطبيق بيحلل الأرقام، وبعدين بيسأل ${who.length ? who.join(" و ") : "الـ AI"}، ويطلعلك نتيجة واحدة.</p>
      <div class="btns"><button class="btn" data-quick="1">حلّل وقولّي النتيجة</button></div>`;
    if (!who.length) html += `<p class="small">مفيش مفاتيح AI: هتاخد رأي التطبيق بس. <button class="linkbtn" data-tab="settings">حط مفتاح</button></p>`;
    return html + paperBuyBox(d) + strategiesBlock(d) + `</div>`;
  }
  if (q.busy) {
    return html + `<ul class="checks small">${q.steps.map((x) => `<li class="${x.done ? "ok" : ""}"><span aria-hidden="true">${x.done ? "✓" : "…"}</span> ${esc(x.text)}</li>`).join("")}</ul>
      <p class="small muted">ممكن ياخد دقيقة أو اتنين.</p></div>`;
  }
  const r = q.res, n = quickNumbers(d.fc, r.level);
  html += `<div class="verdict ${LEVEL_CLS[r.level]}">${LEVEL_ICON[r.level]} ${esc(LEVEL_AR[r.level])}</div>`;
  if (n) {
    const nums = (t) => esc(t).replace(/([+-]?\d+(?:\.\d+)?%)/g, '<span class="num">$1</span>');
    html += `<p class="big2">${nums(n.main)}</p>
      <p>${nums(n.risk)}</p>
      <p class="small">في حالات شبه دي في الماضي (${fmt(n.s.n, 0)} حالة)، السهم كان أعلى بعد ${QUICK_H} أيام في <b>${fmt(n.upPct, 0)}%</b> من المرات.</p>`;
  } else html += `<p class="small muted">مفيش تاريخ كفاية للسهم ده عشان أحسب الأرقام.</p>`;
  html += `<dl class="kv1 small">${r.votes.map((v) => `<dt>${esc(v.who)}</dt><dd>${v.err ? `<span class="muted">${esc(v.err)}</span>`
    : `${DIR_AR[v.dir] || "—"}${v.conf != null ? `، ثقة ${v.conf}%` : ""}${v.why ? ` · ${esc(v.why)}` : ""}`}</dd>`).join("")}</dl>`;
  for (const v of r.votes.filter((x) => x.text)) {
    html += `<details class="small"><summary>رأي ${esc(v.who)} بالتفصيل</summary><div class="msg assistant">${mdLite(v.text)}</div>
      ${v.sources?.length ? `<ol class="src">${v.sources.slice(0, 8).map((x) => `<li><a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.title)}</a></li>`).join("")}</ol>` : ""}</details>`;
  }
  html += paperBuyBox(d, r.level);
  html += strategiesBlock(d);
  html += `<p class="small muted">⚠️ احتمالات مش وعود. الأرقام من التاريخ (نص الحالات بتقع جوه المدى ده، واتأكدنا من ده على 2022–2026)، بس التاريخ لوحده مبيعرفش السهم هيطلع ولا ينزل، فالاتجاه من رأي الـ AI وإشارات الاستراتيجيات. قبل المصاريف (حوالي 1% رايح جاي).
    الحكم ده اتسجّل في <button class="linkbtn" data-tab="track">متابعة التوقعات</button> عشان نعرف بعدين كان صح ولا لأ.</p>
    <div class="btns"><button class="btn ghost" data-quick="1">حلّل تاني</button></div></div>`;
  return html;
}

// Each strategy on this stock, measured as AHMED trades: buy on the signal, sell within one month.
function strategiesBlock(d) {
  const rows = strategyRows(d);
  if (!rows.length) return "";
  const n = (x, dd = 1) => `<span class="num">${x >= 0 ? "+" : ""}${fmt(x, dd)}%</span>`;
  const b = rows[0].base;
  return `<h4>الاستراتيجيات على السهم ده (شراء ومسك شهر بالكتير)</h4>
    ${rows.map((r) => `<div class="pat"><div class="row"><b>${esc(r.name)}</b>
      <span class="tag ${r.verdict === "edge" ? "go" : r.verdict === "none" ? "stop" : ""}">${VERDICT20_AR[r.verdict]}</span></div>
      <div class="small">${r.signal ? `<b class="good">✓ فيه إشارة دلوقتي</b>` : r.gap != null && r.gap > 0 ? `مفيش إشارة · السعر محتاج يطلع ${n(r.gap)} عشان يدّي إشارة` : r.rot ? "مش من أقوى 5 أسهم دلوقتي" : "مفيش إشارة دلوقتي"}</div>
      <div class="small">من كل 100 صفقة: <b>${fmt(r.m.win, 0)}</b> بتكسب بمتوسط ${n(r.m.aw)}، و<b>${fmt(100 - r.m.win, 0)}</b> بتخسر بمتوسط ${n(r.m.al)}. متوسط الصفقة بعد المصاريف ${n(r.m.avg, 2)}، ومدتها حوالي ${fmt(r.m.days, 0)} يوم تداول (<span class="num">${fmt(r.m.n, 0)}</span> صفقة من 2016).</div>
      ${r.m.short?.n ? `<div class="small">لو بعت بسرعة (عند +10% أو بعد 5 أيام): الـ +10% حصلت في <b>${fmt(r.m.short.hit10, 0)}%</b> بس من الصفقات، ومتوسط الصفقة بعد المصاريف ${n(r.m.short.avg, 2)}.</div>` : ""}
      ${r.mine ? `<div class="small muted">على السهم ده بالذات: ${r.mine.n} صفقة، كسبت ${fmt(r.mine.win, 0)}% منها، ومتوسطها ${n(r.mine.avg)}.</div>` : ""}
    </div>`).join("")}
    ${b ? `<p class="small muted">للمقارنة: لو اشتريت أي سهم سايل في أي يوم ومسكته شهر: بيكسب ${fmt(b.win, 0)}% من المرات، ومتوسط الصفقة ${n(b.avg, 2)}. "ليها ميزة" = متوسطها أعلى من كده بنقطة على الأقل في 2016–2021 وفي 2022–2026 كل واحدة لوحدها.</p>` : ""}`;
}

// Paper buy: add the stock to محفظتي at the last close, to see later how our forecast did.
function paperBuyBox(d, level = null) {
  const held = load(LS.positions, []).some((p) => p.paper && p.symbol === d.symbol);
  return `<div class="row" style="gap:8px;margin:10px 0">
    <input id="paper-n" inputmode="numeric" value="100" style="max-width:90px" aria-label="عدد الأسهم">
    <button class="btn" data-paperbuy="${esc(level || "")}">📝 اشتري تجربة</button></div>
    <p class="small muted">${held ? `<b class="good">✓ اتسجل في <button class="linkbtn" data-tab="mine">محفظتي</button> كتجربة.</b> ` : ""}بيتسجل في محفظتي بسعر آخر إقفال ${price(d.close)} (تجربة على الورق، مش شراء حقيقي).</p>`;
}

function paperBuy(level) {
  const d = state.docs[`stocks/${state.sym}.json`];
  const n = parseFloat(($("#paper-n")?.value || "").replace(/,/g, ""));
  if (!d || !(n > 0)) return window.alert("اكتب عدد الأسهم.");
  const all = load(LS.positions, []);
  all.push({ id: Date.now().toString(36), symbol: d.symbol, buy_date: d.date, buy_price: d.close, shares: n,
    atr_at_buy: d.ind?.atr ?? null, paper: true, forecast: level || null });
  save(LS.positions, all);
  render();
}

async function runQuick() {
  const d = state.docs[`stocks/${state.sym}.json`];
  if (!d) return;
  const key = `${d.symbol}:${d.date}`;
  const cfg = loadAi();
  const steps = [{ text: "التطبيق بيحلل الأرقام", done: true }];
  const q = (state.quick[key] = { busy: true, steps });
  const step = (text) => { const s = { text, done: false }; steps.push(s); render(); return s; };
  const votes = [appVote(d)];
  const question = quickQuestion(d);
  const jobs = [];
  if (aiReady(cfg)) {
    const name = PROVIDERS[cfg.provider].name.split(" ").pop();
    const s = step(`${name} بيدوّر ويحلل`);
    const noGroq = { ...cfg, keys: { ...cfg.keys, groq: "" } };   // Groq gives its own opinion below
    const call = cfg.provider === "openai"
      ? askAi(QUICK_SYSTEM, [{ role: "user", text: question }], cfg).then((text) => ({ text, sources: [] }))
      : askAiWithSearch(QUICK_SYSTEM, question, noGroq, async () => fetchNews("stock", d, 12, await arabicName(d)));
    jobs.push(withTimeout(call, 150000, name).then((res) => ({ who: name, res }), (e) => ({ who: name, err: e }))
      .finally(() => { s.done = true; render(); }));
  }
  if (cfg.keys?.groq) {
    const s = step("Groq بيدوّر في النت ويحلل");
    jobs.push(withTimeout(groqResearch(cfg.keys.groq, question, GROQ_QUICK_SYSTEM), 120000, "Groq")
      .then((g) => ({ who: "Groq", res: { text: g.notes, sources: g.sources } }), (e) => ({ who: "Groq", err: e }))
      .finally(() => { s.done = true; render(); }));
  }
  for (const j of await Promise.all(jobs)) {
    if (j.err) { votes.push({ who: j.who, err: `مردّش (${String(j.err.message || j.err).slice(0, 80)})` }); continue; }
    const v = parseVerdict(j.res.text);
    votes.push({ who: j.who, dir: v.dir, conf: v.conf, text: v.text, sources: j.res.sources || [] });
  }
  const c = combine(votes);
  q.res = { level: c.level, votes };
  q.busy = false;
  const dir = c.score > 0 ? "positive" : c.score < 0 ? "negative" : "neutral";
  saveTrack(addPrediction(loadTrack(), { kind: "quick", sym: d.symbol, date: d.date, price: d.close, dir,
    conf: null, model: "الحكم النهائي", via: votes.filter((v) => v.dir).map((v) => v.who).join("+") }));
  render();
  document.getElementById("quick-box")?.scrollIntoView({ block: "start", behavior: "smooth" });
}

// ---------- tab: analyse any stock ----------
function viewStock() {
  if (state.sym) return viewStockDetail();
  const idx = state.index;
  let html = `<h2>حلّل أي سهم</h2>
  <div class="card"><label for="q">اكتب رمز السهم أو اسمه بالإنجليزي (مثلاً COMI أو Commercial)</label>
    <input id="q" class="ltr" autocomplete="off" autocapitalize="characters" value="${esc(state.q)}" placeholder="COMI">
    <div id="results">${searchResults()}</div></div>`;
  if (!idx) return html + (state.indexErr ? appDataMissing() : `<div class="card muted">بيحمّل قايمة الأسهم…</div>`);
  if (!state.q) html += scanner(idx);
  return html;
}

function searchResults() {
  const idx = state.index;
  const q = state.q.trim().toUpperCase();
  if (!idx || !q) return "";
  const arQ = state.q.trim();
  const rows = idx.stocks.filter((r) => r.s.startsWith(q) || (r.n || "").toUpperCase().includes(q) || (arQ.length > 1 && (r.n || "").includes(arQ)))
    .sort((a, b) => (b.s.startsWith(q) - a.s.startsWith(q)) || ((a.lr ?? 999) - (b.lr ?? 999))).slice(0, 30);
  if (!rows.length) return `<p class="muted small">مفيش سهم بالاسم ده.</p>`;
  return `<div class="list">${rows.map(stockRow).join("")}</div>`;
}

function stockRow(r) {
  return `<button class="lrow" data-open="${esc(r.s)}"><span class="ltr sym2">${esc(r.s)}</span>
    <span class="nm ltr">${esc(r.n || "")}</span><span class="num">${price(r.c)}</span><span>${pct(r.ch)}</span></button>`;
}

function scanner(idx) {
  const live = idx.stocks.filter((r) => !r.ex);
  const near = live.filter((r) => r.lr != null && r.lr <= 50 && r.tr === "up" && r.tb != null && r.tb >= 0)
    .sort((a, b) => a.tb - b.tb).slice(0, 8);
  const f5 = idx.stocks.filter((r) => r.f5);
  const top = live.filter((r) => r.sc != null).sort((a, b) => b.sc - a.sc).slice(0, 8);
  const oversold = live.filter((r) => r.rsi != null && r.rsi < 30 && r.lr != null && r.lr <= 100).sort((a, b) => a.rsi - b.rsi).slice(0, 6);
  return `<h2>نظرة على السوق (إقفال <span class="num">${esc(idx.data_date)}</span>)</h2>
  ${f5.length ? `<div class="card"><h3>إشارة اختراق F5 النهارده</h3><div class="list">${f5.map(stockRow).join("")}</div></div>` : ""}
  <div class="card"><h3>قريبة من الاختراق</h3><p class="small muted">أسهم سايلة في اتجاه صاعد، مرتبة بالأقرب لأعلى سعر في 55 يوم. دي قايمة متابعة، مش إشارة.</p>
    <div class="list">${near.map((r) => stockRow(r).replace("</button>", `<span class="small muted">باقي ${fmt(r.tb, 1)}%</span></button>`)).join("") || `<p class="muted small">مفيش.</p>`}</div></div>
  <div class="card"><h3>أعلى score</h3><p class="small muted">⚠️ الـ score لوحده خسر بعد المصاريف في الاختبار. مفيد تفهم بيه شكل السهم، مش تشتري بيه.</p>
    <div class="list">${top.map((r) => stockRow(r).replace("</button>", `<span class="small muted num">${fmt(r.sc, 0)}</span></button>`)).join("")}</div></div>
  ${oversold.length ? `<div class="card"><h3>نازلة جامد (RSI تحت 30)</h3><p class="small muted">مش فرصة أوتوماتيك: الشراء في النزول خسر في السوق المصري في اختبارنا.</p>
    <div class="list">${oversold.map(stockRow).join("")}</div></div>` : ""}`;
}

// Expected range with ~80% confidence (rolling-calibrated, research round 6) (porsa/live/rangecast.py, tested in research round 5).
function rangeCastCard(d) {
  const r = d.rng?.h;
  if (!r) return "";
  const rows = ["5", "10", "20"].filter((h) => r[h]).map((h) => {
    const x = r[h];
    const up = Math.max(x.hi_pct, 0), dn = Math.max(-x.lo_pct, 0), tot = up + dn || 1;
    const bar = `<div style="display:flex;height:6px;border-radius:3px;overflow:hidden;margin-top:4px" aria-hidden="true">
      <span style="width:${(100 * dn / tot).toFixed(0)}%;background:var(--bad,#c0392b)"></span><span style="width:${(100 * up / tot).toFixed(0)}%;background:var(--good,#1e8e3e)"></span></div>`;
    return `<dt>خلال <span class="num">${h}</span> يوم تداول</dt><dd>بين ${price(x.lo)} ${pct(x.lo_pct)} و ${price(x.hi)} ${pct(x.hi_pct)}
      <div class="small muted">مساحة الطلوع ${pct(x.hi_pct)} مقابل النزول ${pct(x.lo_pct)}</div>${bar}</dd>`;
  }).join("");
  const m = r["20"]?.inside_pct ?? r["10"]?.inside_pct;
  return `<div class="card"><div class="row"><span>المدى المتوقع للسعر</span><span class="tag">ثقة ~80%</span></div>
    <dl class="kv" style="margin-top:8px">${rows}</dl>
    <p class="small muted">المدى بيتظبط كل يوم على غلطه في آخر 60 يوم. في الاختبار على 2022–2026 (سنين النموذج مشافهاش)، السعر الحقيقي وقع جوه المدى ده في <span class="num">${fmt(m, 0)}%</span> من المرات. ده مدى الحركة، مش توقع طالع ولا نازل: توقع الاتجاه اتجرب وطلع زي رمي العملة (حوالي 50%).</p>
    <p class="small muted"><b>ميزان الطلوع والنزول:</b> الشريط بيوضح المدى مايل لفوق ولا لتحت. اختبرناه على 2022–2026: الأسهم اللي مداها مايل لفوق <b>مطلعتش أكتر</b> من اللي مداها مايل لتحت (الاتنين حوالي 50–53%). فخده مقياس للمخاطرة، مش للاتجاه.</p></div>`;
}

// Before you buy: costs, the money-market hurdle and a size hint from market volatility (research round 7).
function tradeCheckCard(d) {
  const sz = state.index?.sizing;
  const amt = state.tcAmt || 20000;
  const c = costs();
  const liquid = (d.levels?.value_m_egp ?? 0) >= 5;
  const slip = liquid ? c.slippage_liquid_pct : c.slippage_thin_pct;
  const rt = roundTripCostPct(amt, slip, c);
  const mmf = sz ? (sz.mmf_rate_pct * 30) / 365 : null;
  const need = rt + (mmf ?? 0);
  const hi20 = d.rng?.h?.["20"]?.hi_pct;
  const valueM = d.levels?.value_m_egp;
  let html = `<div class="card"><h3>🧾 قبل ما تشتري</h3>
    <div class="row" style="gap:8px;margin:6px 0"><span class="small">المبلغ</span><input id="tc-amt" inputmode="numeric" value="${amt}" style="max-width:120px" aria-label="المبلغ بالجنيه"><span class="small">جنيه</span></div>
    <dl class="kv small">
      <dt>مصاريف رايح جاي</dt><dd><span class="num" dir="ltr">${fmt(rt, 2)}%</span> (حوالي ${money(amt * rt / 100)}) <span class="muted">شاملة انزلاق ${fmt(slip, 1)}% لكل ناحية${liquid ? "" : "، السهم مش سايل قوي"}</span></dd>`;
  if (mmf != null) html += `<dt>صندوق النقد في شهر</dt><dd><span class="num" dir="ltr">${fmt(mmf, 2)}%</span> <span class="muted">(${fmt(sz.mmf_rate_pct, 1)}% في السنة تقريبا، من غير مخاطرة)</span></dd>
      <dt>عشان تكسب أكتر من الصندوق</dt><dd><b>السهم لازم يطلع <span class="num" dir="ltr">+${fmt(need, 1)}%</span> في شهر</b>${hi20 != null ? ` · أعلى المدى المتوقع في 20 يوم ${pct(hi20)}` : ""}</dd>`;
  html += `</dl>`;
  if (hi20 != null && hi20 < need) html += `<p class="small bad">حتى أعلى المدى المتوقع مش بيغطي المصاريف + الصندوق. الصفقة دي محتاجة سبب قوي.</p>`;
  if (valueM && amt > valueM * 1e6 * 0.02) html += `<p class="small bad">المبلغ أكبر من 2% من تداول السهم اليومي (${fmt(valueM, 1)} مليون): الانزلاق هيبقى أكبر من المحسوب. قسّم الشراء على كام يوم.</p>`;
  if (sz) {
    const f = sz.size_factor;
    html += `<p class="small"><b>تذبذب السوق دلوقتي:</b> <span class="num" dir="ltr">${fmt(sz.mkt_vol_pct, 0)}%</span> في السنة (المعتاد ${fmt(sz.vol_target_pct, 0)}%). ${f < 1 ? `السوق عاصف: الحجم المقترح <b><span class="num" dir="ltr">${fmt(f * 100, 0)}%</span> من صفقتك العادية</b> (حوالي ${money(amt * f)}).` : "السوق هادي: حجمك العادي مناسب."}</p>
      <p class="small muted">اختبرنا تقليل الحجم وقت العاصفة (الجولة 7): مع F5 قلل أسوأ نزول وحسّن العائد للمخاطرة في 2022–26، ومع G6 ضيّع ربح في 2016–21. يعني إرشاد للحماية، مش قاعدة مضمونة.</p>`;
  }
  return html + `</div>`;
}

// Day by day record of our range for this stock (docs/data/flog/SYM.json, written by the daily job).
const SHIST_URL = "https://raw.githubusercontent.com/ahcrazy20-tech/Porsa/main/docs/data/flog/";
async function loadStockHist(sym) {
  state.shist = state.shist || {};
  if (state.shist[sym]) return;
  state.shist[sym] = { busy: true };
  let doc = null;
  for (const u of [`${SHIST_URL}${encodeURIComponent(sym)}.json?t=${Date.now()}`, `data/flog/${encodeURIComponent(sym)}.json`]) {
    try { doc = await fetchJson(u); break; } catch { /* next */ }
  }
  state.shist[sym] = { doc };
  if (state.tab === "stock" && state.sym === sym) render();
}
function stockHistCard(d) {
  const st = state.shist?.[d.symbol];
  let html = `<div class="card"><h3>📒 سجل توقعاتنا للسهم ده</h3>`;
  if (!st || st.busy) return html + `<p class="small muted">بيحمّل…</p></div>`;
  const days = (st.doc?.days || []).slice().reverse();
  if (!days.length) return html + `<p class="small muted">لسه مفيش سجل للسهم ده. البرنامج بيسجّل المدى كل يوم تداول من بعد التحديث، وبعد 5 و20 يوم بيكتب الإقفال الحقيقي جنبه.</p></div>`;
  const sum = (k) => { const x = days.filter((e) => e[`w${k}`]); return x.length ? `${x.filter((e) => e[`w${k}`] === "inside").length} من ${x.length}` : "مستني"; };
  const cell = (e, k) => {
    const r = e.rng?.[k];
    const rr = r ? `<span class="muted num" dir="ltr">${fmt(r[0], 2)}–${fmt(r[1], 2)}</span>` : "—";
    if (!e[`w${k}`]) return `${rr}<br><span class="muted">…</span>`;
    const mark = e[`w${k}`] === "inside" ? "✓" : e[`w${k}`] === "above" ? "⬆️ فوقه" : "⬇️ تحته";
    return `${rr}<br>${price(e[`a${k}`])} ${mark}`;
  };
  html += `<p class="small">المدى وقع صح: بعد 5 أيام <b>${sum("5")}</b> · بعد 20 يوم <b>${sum("20")}</b></p>
    <table><tr><th>يوم</th><th>إقفاله</th><th>بعد 5 أيام</th><th>بعد 20 يوم</th></tr>` +
    days.slice(0, 30).map((e) => `<tr><td class="num">${esc(e.d.slice(5))}</td><td>${price(e.c)}</td><td>${cell(e, "5")}</td><td>${cell(e, "20")}</td></tr>`).join("") +
    `</table><p class="small muted">في كل خانة: المدى المتوقع، وتحته الإقفال الحقيقي بعد المدة. ✓ = وقع جوه المدى. المفروض حوالي 8 من كل 10.</p></div>`;
  return html;
}

function viewStockDetail() {
  const sym = state.sym;
  const d = state.docs[`stocks/${sym}.json`];
  let html = `<div class="btns" style="margin-top:4px"><button class="btn ghost" data-back="1">→ رجوع للبحث</button></div>`;
  if (!d) return html + (state.docErr === sym ? appDataMissing() : `<div class="card muted">بيحمّل تحليل ${esc(sym)}…</div>`);
  const ind = d.ind || {}, lv = d.levels, sc = d.score;
  const levels = [];
  if (lv) {
    if (lv.support != null) levels.push({ v: lv.support, label: "دعم", kind: "sup" });
    if (lv.resistance != null) levels.push({ v: lv.resistance, label: "مقاومة", kind: "res" });
    if (lv.target != null && lv.target !== lv.resistance) levels.push({ v: lv.target, label: "هدف", kind: "tgt" });
    if (lv.stop != null) levels.push({ v: lv.stop, label: "وقف", kind: "stp" });
  }
  html += `<div class="card"><div class="row"><span class="sym ltr">${esc(d.symbol)}</span><span class="big">${price(d.close)}</span></div>
    <div class="muted small ltr" style="text-align:right">${esc(d.name || "")}</div>
    <div class="muted small">إقفال <span class="num">${esc(d.date)}</span>${d.excluded ? ` · <span class="tag">${esc(exclAr(d.excluded))}</span>` : ""}</div>
    ${chgLine(d.chg)}</div>
  ${quickCard(d)}
  ${rangeCastCard(d)}
  ${tradeCheckCard(d)}
  ${stockHistCard(d)}`;
  if (!state.full) {
    return html + `<div class="btns"><button class="btn ghost" data-full="1">عرض التحليل الكامل (شارت، مؤشرات، F5، AI)</button></div>`;
  }
  html += `<h2>التحليل الكامل</h2>
  <div class="card">${rangeButtons()}${priceChart(d.bars, { n: state.range, levels, candles: state.candles, pats: d.pat, patInfo: patInfo() })}${rsiChart(d.bars, state.range)}
    <p class="small muted">الخطوط المتقطعة: دعم ومقاومة (قمم وقيعان قريبة)، وهدف ووقف حسب قواعد الـ score. اضغط على الشارت تشوف أي يوم.</p></div>`;

  html += `<h2>الخلاصة بالبلدي</h2><div class="card"><dl class="kv1">
    <dt>الاتجاه</dt><dd>${esc(trendText(ind.trend))}</dd>
    <dt>RSI <span class="num">${fmt(ind.rsi, 0)}</span></dt><dd>${esc(rsiText(ind.rsi))}</dd>
    <dt>MACD</dt><dd>${esc(macdText(ind))}</dd>
    <dt>الحجم</dt><dd>${esc(volumeText(ind.vol_ratio))}</dd>
    <dt>التذبذب</dt><dd>${esc(atrText(ind.atr_pct))}</dd>
    <dt>سنة</dt><dd>أعلى ${price(ind.high_52w)} · أقل ${price(ind.low_52w)}</dd>
    ${d.rs ? `<dt>القوة النسبية</dt><dd>${esc(rsText(d.rs))}</dd>` : ""}
  </dl></div>
  ${marketCard(true)}
  ${eventsCard(d)}`;

  if (d.f5) {
    const items = f5Checklist(d.f5, rules());
    html += `<h2>استراتيجية الاختراق F5</h2><div class="card">
      <div class="row"><span>${d.f5.signal ? "فيه إشارة النهارده" : `${items.filter((x) => x.ok).length} من ${items.length} شروط`}</span>
      <span class="tag ${d.f5.signal ? "go" : ""}">${d.f5.signal ? "إشارة" : "مفيش إشارة"}</span></div>
      <ul class="checks">${items.map((x) => `<li class="${x.ok ? "ok" : "no"}"><span aria-hidden="true">${x.ok ? "✓" : "✗"}</span> ${esc(x.text)}</li>`).join("")}</ul>
      <p class="small muted">⚠️ الاختبار القديم لـ F5 كان متفائل: سعر الفتح في البيانات طلع مش حقيقي. ميزة الاستراتيجية الحقيقية أصغر بكتير وتحت المتابعة في المحفظة الورقية.</p></div>`;
  }

  if (sc) {
    html += `<h2>التقييم (score): <span class="num">${fmt(sc.total, 0)}/100</span></h2><div class="card">
      ${scoreBars(sc, SCORE_LABELS)}
      ${lv ? `<dl class="kv" style="margin-top:10px">
        <dt>هدف (${esc(basisAr(lv.target_basis))})</dt><dd>${price(lv.target)} ${pct(lv.target_pct)}</dd>
        <dt>وقف خسارة</dt><dd>${price(lv.stop)} ${pct(lv.stop_pct)}</dd>
        <dt>العائد للمخاطرة R:R</dt><dd class="num">${fmt(lv.rr, 2)}</dd>
        <dt>متوسط التداول اليومي</dt><dd><span class="num">${fmt(lv.value_m_egp, 1)}</span> مليون ج</dd></dl>
        <p class="small">${esc(rrText(lv.rr))}</p>` : ""}
      <p class="small muted">⚠️ في الـ backtest (2015–2026 بمصاريف ثاندر)، الـ score ده لوحده <b>خسر</b> بعد المصاريف. استخدمه تفهم شكل السهم، مش قرار شراء.</p></div>`;
  }

  if (d.ranges && Object.keys(d.ranges).length) {
    const r20 = d.ranges["20"];
    const same = !!r20?.same_trend;
    html += `<h2>السهم ده اتحرك قد إيه في الماضي؟</h2><div class="card">
      ${rangeChart(d.ranges, d.close)}
      <p class="small">${esc(rangeText(same ? r20.same_trend : r20, 20, d.close))}</p>
      <p class="small muted">${same ? `محسوبة من الأيام اللي كان فيها السهم ${ind.trend === "up" || (d.f5 && d.f5.above_sma200) ? "فوق" : "تحت"} متوسط 200 زي دلوقتي. ` : ""}دي حركة الماضي، مش توقع. ولو الجنيه اتعوّم تاني الأرقام بتتغير.</p></div>`;
  }
  html += patternsCard(d);
  html += aiCard("stock", d);
  return html;
}

const exclAr = (e) => String(e).split(",").map((x) => ({ illiquid: "سيولة ضعيفة", short_history: "تاريخ قصير", stale: "موقوف/مفيش تداول", no_data: "مفيش بيانات", too_few_bars: "تاريخ قصير جدًا" }[x] || x)).join("، ");
const basisAr = (b) => ({ resistance: "أقرب مقاومة", atr_cap: "4×ATR", atr_new_high: "قمة جديدة: 3×ATR" }[b] || b || "");

// ---------- tab: gold ----------
function viewGold() {
  const g = state.docs["gold.json"];
  if (!g) {
    if (state.goldErr) return `<h2>الدهب</h2>${appDataMissing()}`;
    return `<h2>الدهب</h2><div class="card muted">بيحمّل…</div>`;
  }
  const e = g.egp;
  const ind = g.ind || {};
  const levels = [];
  if (g.levels?.support != null) levels.push({ v: g.levels.support, label: "دعم", kind: "sup" });
  if (g.levels?.resistance != null) levels.push({ v: g.levels.resistance, label: "مقاومة", kind: "res" });
  let html = `<h2>الدهب</h2>
  <div class="tiles">
    <div class="tile"><div class="v num">$${fmt(g.close, 0)}</div><div class="l">الأونصة بالدولار (${pct(g.chg?.["1d"])} النهارده)</div></div>
    ${e ? `<div class="tile"><div class="v">${money(e.gram21)}</div><div class="l">جرام عيار 21 (تقدير عالمي)</div></div>` : ""}
  </div>
  ${e ? `<div class="card small"><dl class="kv">
    <dt>عيار 24</dt><dd>${money(e.gram24)}</dd><dt>عيار 21</dt><dd>${money(e.gram21)}</dd><dt>عيار 18</dt><dd>${money(e.gram18)}</dd>
    <dt>الدولار المستخدم</dt><dd class="num">${fmt(e.usdegp, 2)}</dd>
    <dt>عيار 21 في شهر / سنة</dt><dd>${pct(e.chg21?.["20d"])} / ${pct(e.chg21?.["250d"])}</dd></dl>
    <p class="muted">التقدير = سعر الأونصة × الدولار ÷ 31.1 جرام. سعر محلات الصاغة في مصر بيختلف عنه (مصنعية، ووقت فرق سعر الدولار بيبقى فيه زيادة أو خصم)، فخده مرجع مش سعر بيع.</p></div>` : ""}
  <div class="card"><div class="seg">${["usd", "egp"].map((m) => `<button class="${state.goldView === m ? "on" : ""}" data-gview="${m}">${m === "usd" ? "دولار/أونصة" : "عيار 21 بالجنيه"}</button>`).join("")}</div>
    ${rangeButtons()}
    ${state.goldView === "egp" && e ? priceChart({ d: e.d, c: e.gram21_hist }, { n: state.range * 2, candles: false, unit: " ج" })
      : priceChart(g.bars, { n: state.range * 2, levels, candles: state.candles, pats: g.pat, patInfo: patInfo() }) + rsiChart(g.bars, state.range * 2)}
  </div>
  <h2>الخلاصة بالبلدي</h2><div class="card"><dl class="kv1">
    <dt>الاتجاه</dt><dd>${esc(trendText(ind.trend))}</dd>
    <dt>RSI <span class="num">${fmt(ind.rsi, 0)}</span></dt><dd>${esc(rsiText(ind.rsi))}</dd>
    <dt>MACD</dt><dd>${esc(macdText(ind))}</dd>
    <dt>التذبذب</dt><dd>${esc(atrText(ind.atr_pct))}</dd>
    <dt>سنة</dt><dd>أعلى $${fmt(ind.high_52w, 0)} · أقل $${fmt(ind.low_52w, 0)}</dd>
  </dl></div>
  <h2>"السعر المتوقع": سيناريوهات من الماضي</h2>
  <div class="card note small"><b>بصراحة:</b> محدش يقدر يتوقع سعر الدهب بدقة، لا محلل ولا AI. اللي نقدر نعمله: نشوف الدهب اتحرك قد إيه في الماضي في نفس المدة، ونحط مستويات دعم ومقاومة.</div>
  <div class="card"><h3>بالدولار</h3>${rangeChart(g.ranges, g.close, { unitLabel: "$" })}
    <p class="small">${esc(rangeText(g.ranges["20"]?.same_trend || g.ranges["20"], 20, g.close, "$"))}</p></div>
  ${e?.ranges21 && Object.keys(e.ranges21).length ? `<div class="card"><h3>عيار 21 بالجنيه</h3>${rangeChart(e.ranges21, e.gram21, { useSame: false, unitLabel: " ج" })}
    <p class="small">${esc(rangeText(e.ranges21["20"], 20, e.gram21, " ج"))}</p>
    <p class="small muted">بالجنيه الدهب طلع أكتر من الدولار لأن الجنيه اتعوّم كذا مرة. لو الدولار ثبت، الأرقام دي متفائلة.</p></div>` : ""}
  ${aiCard("gold", g)}`;
  return html;
}

// ---------- AI card (stock + gold) ----------
function aiCard(kind, doc) {
  const key = `${kind}:${doc.symbol}:${doc.date}`;
  const conv = state.ai[key] || { msgs: [] };
  const cfg = loadAi();
  if (!aiReady(cfg)) {
    return `<h2>اسأل الـ AI</h2><div class="card">محتاج مفتاح AI عشان يشرحلك التحليل ويرد على أسئلتك.
      <div class="btns"><button class="btn" data-tab="settings">حط مفتاح (Gemini ببلاش)</button></div></div>`;
  }
  return `<h2>اسأل الـ AI <span class="muted small">(${esc(PROVIDERS[cfg.provider].name)})</span></h2>
  <div class="card" id="ai-box">
    ${conv.msgs.map((m) => `<div class="msg ${m.role}">${m.role === "user" ? esc(m.show || m.text) : mdLite(m.text)}</div>`).join("")}
    ${conv.busy ? `<div class="msg assistant muted">بيفكر…</div>` : ""}
    ${conv.err ? `<div class="banner">${esc(conv.err)}</div>` : ""}
    ${!conv.msgs.length && !conv.busy ? `<div class="btns"><button class="btn" data-ai="${esc(kind)}">اشرحلي التحليل ده</button></div>` : ""}
    <form id="ai-form" data-kind="${esc(kind)}" class="row" style="margin-top:8px;gap:8px">
      <input id="ai-q" placeholder="${kind === "gold" ? "مثلاً: إيه السيناريو لو الدولار ثبت؟" : "مثلاً: الوقف ده مناسب؟"}" ${conv.busy ? "disabled" : ""}>
      <button class="btn" type="submit" ${conv.busy ? "disabled" : ""}>اسأل</button></form>
    <p class="small muted">الـ AI بيشوف الأرقام اللي في الصفحة دي بس. ممكن يغلط، ومش بيعرف الأخبار. ده تعليم مش نصيحة.</p>
  </div>
  ${searchCard(kind, doc)}`;
}

function searchCard(kind, doc) {
  const key = `${kind}:${doc.symbol}:${doc.date}`;
  const st = state.aiSearch[key] || {};
  const cfg = loadAi();
  let html = `<h2>رأي الـ AI المستقل من النت</h2><div class="card" id="ais-box">
    <p class="small muted">هنا الـ AI <b>مبيشوفش</b> أرقام التطبيق: بيدوّر في الأخبار والإفصاحات ويكوّن رأيه لوحده، عشان تقارن رأيين منفصلين.</p>`;
  if (!canSearch(cfg)) {
    return html + `<p class="small">البحث شغال مع Gemini أو Claude. ${aiReady(cfg) ? "غيّر المزوّد من الإعدادات." : ""}</p>
      <div class="btns"><button class="btn ghost" data-tab="settings">الإعدادات</button></div></div>`;
  }
  if (!st.res && !st.busy) html += `<div class="btns"><button class="btn" data-search="${esc(kind)}">ابحث وقولّي رأيك</button></div>`;
  if (st.busy) html += `<div class="msg assistant muted">${esc(st.step || "بيدوّر في النت…")} (ممكن ياخد دقيقة أو اتنين)</div>`;
  if (st.err) html += `<div class="banner">${esc(st.err)}</div>`;
  if (st.res) {
    if (st.res.via === "groq") html += `<div class="banner">البحث اتعمل بـ <b>Groq</b> والتحليل بـ Gemini. المصادر تحت.</div>`;
    if (st.res.via === "news") html += `<div class="banner">البحث جوه Gemini مش متاح ببلاش على مفتاحك، فالتطبيق جاب <b>آخر الأخبار من Google News</b> بنفسه والـ AI حللها. المصادر تحت.</div>`;
    if (st.res.noSearch) html += `<div class="banner">مقدرتش أجيب أخبار${isNative() ? "" : " (جلب الأخبار شغال في تطبيق الأندرويد بس)"}، فالرأي ده من معلومات الموديل العامة <b>من غير أخبار جديدة</b>.</div>`;
    html += `<div class="msg assistant">${mdLite(st.res.text)}</div>`;
    if (st.res.verdict) html += `<p class="small"><b>الحكم:</b> ${DIR_AR[st.res.verdict.dir]}${st.res.verdict.conf != null ? `، ثقة ${st.res.verdict.conf}%` : ""}.
      اتسجّل في <button class="linkbtn" data-tab="track">متابعة توقعات الـ AI</button> علشان نشوف بعد 5 و20 يوم كان صح ولا لأ.</p>`;
    if (st.res.model) html += `<p class="small muted">الموديل اللي رد: <span class="ltr">${esc(st.res.model)}</span></p>`;
    if (st.res.searchErr || st.res.newsErr) html += `<details class="small muted"><summary>تفاصيل فنية</summary>
      ${st.res.searchErr ? `<div class="ltr">Google Search: ${esc(st.res.searchErr)}</div>` : ""}
      ${st.res.newsErr ? `<div class="ltr">Search: ${esc(st.res.newsErr)}</div>` : ""}</details>`;
    if (st.res.sources.length) {
      html += `<h4>المصادر</h4><ol class="small src">${st.res.sources.map((x) =>
        `<li><a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.title)}</a></li>`).join("")}</ol>`;
    } else if (!st.res.noSearch) html += `<p class="small bad">مفيش مصادر راجعة: خد الرأي ده بحذر.</p>`;
    if (st.res.searchHtml) {
      html += `<iframe class="gsearch" sandbox="allow-popups allow-popups-to-escape-sandbox" srcdoc="${esc(st.res.searchHtml)}"></iframe>`;
    }
    html += compareBox(kind, doc);
    html += `<div class="btns"><button class="btn ghost" data-search="${esc(kind)}">ابحث تاني</button></div>`;
  }
  return html + `</div>`;
}

// One-paragraph summary of the app's own reading, given to the AI only for the final comparison.
function appView(kind, doc) {
  const ind = doc.ind || {};
  const parts = [`الاتجاه: ${trendText(ind.trend)}`, `RSI ${fmt(ind.rsi, 0)} (${rsiText(ind.rsi)})`];
  if (kind === "stock") {
    if (doc.score) parts.push(`التقييم ${fmt(doc.score.total, 0)}/100`);
    if (doc.f5) parts.push(doc.f5.signal ? "استراتيجية الاختراق F5: فيه إشارة شراء" : "استراتيجية الاختراق F5: مفيش إشارة");
    if (doc.levels?.stop) parts.push(`وقف خسارة مقترح ${doc.levels.stop}`);
    if (doc.rs) parts.push(`القوة النسبية 60 يوم: أقوى من ${doc.rs.pctile}% من الأسهم`);
  }
  const r20 = doc.ranges?.["20"];
  if (r20) parts.push(`حركة 20 يوم تاريخياً بين ${fmt(r20.p10, 0)}% و +${fmt(r20.p90, 0)}%`);
  if (state.index?.market) parts.push(`حالة السوق: ${regimeAr(state.index.market.regime)}`);
  return parts.join("، ");
}

// The app's own reading next to the AI's view, so the two can be compared.
function compareBox(kind, doc) {
  const ind = doc.ind || {};
  const rows = [
    ["الاتجاه (أرقام التطبيق)", trendText(ind.trend)],
    ["RSI", `${fmt(ind.rsi, 0)}: ${rsiText(ind.rsi)}`],
  ];
  if (kind === "stock") {
    if (doc.score) rows.push(["الـ score", `${fmt(doc.score.total, 0)}/100 (لوحده ملوش ميزة بعد المصاريف)`]);
    if (doc.f5) rows.push(["F5", doc.f5.signal ? "فيه إشارة اختراق" : "مفيش إشارة"]);
  }
  const r20 = doc.ranges?.["20"];
  if (r20) rows.push(["حركة 20 يوم في الماضي", `بين ${fmt(r20.p10, 0)}% و +${fmt(r20.p90, 0)}% في 8 من 10 مرات`]);
  return `<h4>قارن: قراءة التطبيق للأرقام</h4><dl class="kv1 small">${rows.map(([a, b]) => `<dt>${esc(a)}</dt><dd>${esc(b)}</dd>`).join("")}</dl>
    <p class="small muted">لو الرأيين مختلفين، ده طبيعي: الأخبار بتقول "إيه اللي حصل"، والأرقام بتقول "السوق عمل إيه". لو الاتنين متفقين، الصورة أوضح، بس برضه مفيش ضمان.</p>`;
}

// Arabic company name (Egyptian news is in Arabic, our data has English names). Asked once, cached on the phone.
async function arabicName(doc) {
  const k = `porsa.arname.${doc.symbol}`;
  const hit = localStorage.getItem(k);
  if (hit) return hit;
  try {
    const r = (await withTimeout(askAi("Answer with the name only, no other words.",
      [{ role: "user", text: `What is the Arabic name used in Egyptian financial news for the EGX-listed company "${doc.name}" (ticker ${doc.symbol})? Reply with the Arabic name only.` }]), 15000, "name"))
      .split("\n")[0].replace(/[*"«»().]/g, "").replace(/\s+/g, " ").trim();
    if (/[\u0600-\u06FF]/.test(r) && r.length <= 60 && !r.includes("الرد من")) { localStorage.setItem(k, r); return r; }
  } catch { /* no name: English queries only */ }
  return "";
}

async function runSearch(kind) {
  const doc = kind === "gold" ? state.docs["gold.json"] : state.docs[`stocks/${state.sym}.json`];
  if (!doc) return;
  const key = `${kind}:${doc.symbol}:${doc.date}`;
  const st = (state.aiSearch[key] = { busy: true });
  render();
  try {
    st.res = await askAiWithSearch(AI_SEARCH_SYSTEM, searchQuestion(kind, doc, appView(kind, doc)), loadAi(), async () => fetchNews(kind, doc, 15, kind === "gold" ? "" : await arabicName(doc)),
      (msg) => { st.step = msg; render(); });
    const v = parseVerdict(st.res.text);
    st.res.text = v.text;
    st.res.verdict = v.dir ? { dir: v.dir, conf: v.conf } : null;
    if (v.dir) {
      saveTrack(addPrediction(loadTrack(), { kind, sym: doc.symbol, date: doc.date, price: doc.close,
        dir: v.dir, conf: v.conf, model: st.res.model, via: st.res.via }));
    }
  } catch (e) {
    st.err = `حصلت مشكلة: ${e.message}`;
  }
  st.busy = false;
  render();
  document.getElementById("ais-box")?.scrollIntoView({ block: "start", behavior: "smooth" });
}

async function runAi(kind, question) {
  const doc = kind === "gold" ? state.docs["gold.json"] : state.docs[`stocks/${state.sym}.json`];
  if (!doc) return;
  const key = `${kind}:${doc.symbol}:${doc.date}`;
  const conv = state.ai[key] || (state.ai[key] = { msgs: [] });
  const first = !conv.msgs.length;
  const q = question || (kind === "gold"
    ? "اشرحلي وضع الدهب دلوقتي ببساطة: الاتجاه، المؤشرات، الدعم والمقاومة، وسيناريوهات الشهر الجاي بالأرقام اللي عندك (بالدولار وعيار 21)."
    : "اشرحلي وضع السهم ده ببساطة: الاتجاه، المؤشرات، الدعم والمقاومة، هل فيه إعداد شراء معقول ولا لأ، وإيه المخاطر. وعلّمني إزاي أقرا كل مؤشر.");
  const text = first ? `البيانات (JSON):\n${aiContext(kind, doc)}\n\nالسؤال: ${q}` : q;
  conv.msgs.push({ role: "user", text, show: q });
  conv.busy = true; conv.err = null;
  render();
  try {
    const reply = await askAi(AI_SYSTEM, conv.msgs.map(({ role, text: t }) => ({ role, text: t })));
    conv.msgs.push({ role: "assistant", text: reply });
  } catch (e) {
    conv.msgs.pop();
    conv.err = `حصلت مشكلة: ${e.message}`;
  }
  conv.busy = false;
  render();
  document.getElementById("ai-box")?.scrollIntoView({ block: "end", behavior: "smooth" });
}

// ---------- settings: AI keys ----------
function viewSettings() {
  const cfg = loadAi();
  const p = cfg.provider;
  const pv = PROVIDERS[p];
  const models = state.modelList[p] || [];
  const cur = modelOf(cfg);
  return `<h2>الإعدادات: مساعد الـ AI</h2>
  <div class="card">
    <label for="ai-prov">المزوّد</label>
    <select id="ai-prov">${Object.entries(PROVIDERS).map(([k, v]) => `<option value="${k}" ${k === p ? "selected" : ""}>${esc(v.name)}</option>`).join("")}</select>
    <p class="small muted">${esc(pv.note)}</p>
    <label for="ai-key">المفتاح (API key)</label>
    <input id="ai-key" class="ltr" type="password" autocomplete="off" value="${esc(cfg.keys[p] || "")}" placeholder="${p === "gemini" ? "AIza..." : p === "claude" ? "sk-ant-..." : "sk-..."}">
    <label for="ai-model">الموديل</label>
    ${models.length ? `<select id="ai-model">${[...new Set([cur, ...models].filter(Boolean))].map((m) => `<option ${m === cur ? "selected" : ""}>${esc(m)}</option>`).join("")}</select>`
      : `<input id="ai-model" class="ltr" value="${esc(cfg.models[p] || "")}" placeholder="${esc(pv.defaultModel || "هيختار لوحده")}">`}
    ${p === "gemini" ? `<div class="small muted"><b>تختار أنهي موديل؟</b><ul>
      <li><span class="ltr">gemini-2.5-flash</span>: <b>المجاني اللي بيدوّر في جوجل</b>. ده الافتراضي وأحسن اختيار ببلاش.</li>
      <li>الموديلات اللي فيها <span class="ltr">pro</span> أو الأحدث (3.x): تحليل أعمق، بس البحث بيها محتاج تفعّل الدفع (Billing) في حساب Google AI Studio.</li>
      <li>لو الموديل اللي اخترته مش متاح مجاناً، التطبيق بيجرّب لوحده موديل مجاني وبيقولك استخدم أنهي.</li>
      <li><b>البحث في جوجل جوه Gemini</b>: جوجل دلوقتي بيطلب تفعيل الدفع (Billing) في المشروع علشان البحث يشتغل، حتى لو هتفضل في الحد المجاني. دوس "جرّب المفتاح" تعرف مفتاحك يقدر يبحث ولا لأ. لو مش متاح، التطبيق بيجيب الأخبار من Google News بداله.</li></ul></div>` : ""}
    <div class="btns"><button class="btn" id="ai-save">احفظ</button><button class="btn ghost" id="ai-test">جرّب المفتاح</button>
      <button class="btn ghost" id="ai-models">هات الموديلات</button><button class="btn danger" id="ai-del">امسح المفتاح</button></div>
    ${state.aiMsg ? `<p class="small ${state.aiMsg.ok ? "good" : "bad"}" style="white-space:pre-line">${esc(state.aiMsg.text)}</p>` : ""}
    <p class="small muted">المفتاح بيتحفظ على الموبايل ده بس، وبيروح للشركة اللي اخترتها بس. مش بيترفع على GitHub ولا بيتشارك مع حد. متبعتهوش لحد.</p>
  </div>
  <div class="card"><h3>مفتاح Groq للبحث في النت (اختياري، مجاني)</h3>
    <p class="small muted">لو Gemini مش قادر يبحث في جوجل على مفتاحك، Groq بيدوّر في النت ويجيب الأخبار بمصادرها، وGemini يحللها. لو مفيش مفتاح Groq، التطبيق بيجيب الأخبار من Google News.</p>
    <label for="groq-key">مفتاح Groq (بيبدأ بـ <span class="ltr">gsk_</span>)</label>
    <input id="groq-key" class="ltr" type="password" autocomplete="off" value="${esc(cfg.keys.groq || "")}" placeholder="gsk_...">
    <div class="btns"><button class="btn" id="groq-save">احفظ</button><button class="btn ghost" id="groq-test">جرّب البحث</button><button class="btn danger" id="groq-del">امسح</button></div>
    ${state.groqMsg ? `<p class="small ${state.groqMsg.ok ? "good" : "bad"}">${esc(state.groqMsg.text)}</p>` : ""}
    <p class="small muted">تجيب المفتاح من <a href="https://console.groq.com/keys" target="_blank" rel="noopener">console.groq.com/keys</a>. متبعتوش لحد ولا تكتبه في أي شات.</p>
  </div>
  <div class="card"><h3>إزاي تجيب مفتاح Gemini ببلاش (5 دقايق)</h3><ol>
    <li>افتح <a href="${PROVIDERS.gemini.keyUrl}" target="_blank" rel="noopener">aistudio.google.com/apikey</a> وادخل بحساب Gmail.</li>
    <li>لو طلب منك توافق على الشروط، وافق.</li>
    <li>دوس <b>Create API key</b> (لو سألك على مشروع، اختار أي مشروع أو اعمل جديد).</li>
    <li>هيظهرلك مفتاح بيبدأ بـ <span class="ltr">AIza</span>: دوس Copy.</li>
    <li>ارجع هنا، اختار Google Gemini، الزق المفتاح، ودوس <b>احفظ</b> وبعدين <b>جرّب المفتاح</b>.</li>
  </ol><p class="small muted">النسخة المجانية ليها حد يومي للأسئلة. جوجل ممكن تستخدم الأسئلة في المجاني لتحسين خدماتها، فمتكتبش فيها بيانات شخصية.</p></div>
  <div class="card small"><h3>أقوى من Gemini؟</h3>
    <b>Claude</b> (من <a href="${PROVIDERS.claude.keyUrl}" target="_blank" rel="noopener">console.anthropic.com</a>) أو <b>ChatGPT</b> (من <a href="${PROVIDERS.openai.keyUrl}" target="_blank" rel="noopener">platform.openai.com</a>) غالبًا أحسن في الشرح والتفكير، بس الاتنين بفلوس: لازم تشحن رصيد بكارت (أقل شحنة حوالي 5 دولار، والسؤال الواحد بيتكلف سنتات قليلة).
    <p class="muted">أي موديل، مهما كان قوي، مش هيعرف سعر بكرة. فايدته إنه يشرحلك الأرقام ويعلّمك، مش إنه يتنبأ.</p></div>
  ${appInfo()}`;
}

function appInfo() {
  const native = isNative();
  const u = state.upd || {};
  return `<div class="card small" id="upd"><h3>تحديث التطبيق</h3>
    نسختك: <span class="num">build ${esc(BUILD)}</span>${native ? "" : " (من المتصفح: بيتحدّث لوحده)"}
    ${u.latest ? `<br>آخر نسخة: <span class="num">build ${u.latest}</span>` : ""}
    ${u.msg ? `<p class="${u.bad ? "bad" : ""}">${esc(u.msg)}</p>` : ""}
    <div class="btns">
      ${native ? `<button class="btn ${state.update ? "" : "ghost"}" id="upd-check">${state.update ? "حدّث دلوقتي" : "شوف فيه تحديث"}</button>` : ""}
      ${u.needPerm ? `<button class="btn" id="upd-allow">اسمح بالتثبيت</button>` : ""}
    </div>
    <p class="muted">التحديث بيتثبّت فوق النسخة القديمة، ومحفظتك ومفتاح الـ AI بيفضلوا زي ما هما. متمسحش التطبيق قبل التحديث.
    لو الزرار مش شغال: <a href="${APK_URL}" target="_blank" rel="noopener">نزّل الـ APK من هنا</a> وثبّته فوقه.</p></div>`;
}

// ---------- tab: learn ----------
function viewLearn() {
  if (state.lesson) return viewLesson(state.lesson);
  const q = state.glossQ.trim();
  const terms = GLOSSARY.filter(([t, d]) => !q || t.includes(q) || d.includes(q) || t.toLowerCase().includes(q.toLowerCase()));
  return `<h2>تعلّم</h2>
  <div class="list">${LESSONS.map((l, k) => `<button class="lrow big" data-lesson="${l.id}"><span class="ti">${l.icon}</span>
    <span><b>${k + 1}. ${esc(l.title)}</b></span></button>`).join("")}</div>
  <h2>قاموس المصطلحات</h2>
  <div class="card"><input id="gq" placeholder="دوّر على كلمة… (مثلاً: دعم، RSI)" value="${esc(state.glossQ)}">
    <dl class="gl" id="gl">${glossList(terms)}</dl></div>`;
}

const glossList = (terms) => terms.map(([t, d]) => `<dt>${esc(t)}</dt><dd>${esc(d)}</dd>`).join("") || `<p class="muted small">مفيش.</p>`;

function viewLesson(id) {
  const k = LESSONS.findIndex((l) => l.id === id);
  const l = LESSONS[k];
  if (!l) { state.lesson = null; return viewLearn(); }
  let html = `<div class="btns" style="margin-top:4px"><button class="btn ghost" data-lesson="">→ كل الدروس</button></div>
    <h2>${l.icon} ${esc(l.title)}</h2><div class="card lesson">${l.body()}</div>`;
  if (l.patterns) {
    const info = patInfo();
    const st = state.docs["patterns.json"];
    if (!st) loadPatterns();
    html += Object.entries(PATTERN_INFO).map(([code, p]) => `<div class="card">
      <div class="row"><h3>${esc(info?.[code]?.ar || code)} <span class="muted small ltr">${esc(info?.[code]?.en || "")}</span></h3></div>
      ${candleSvg(p.draw)}<p>${esc(p.text)}</p>
      <p class="small">${patStatLine(code) || (st ? "" : "بيحمّل الإحصائيات…")}</p></div>`).join("");
    if (st) {
      html += `<div class="card note small"><b>الخلاصة الصريحة:</b> كل الأنماط قريبة جدًا من "أي يوم عادي" (الفرق نقطة أو اتنين في المية)،
        والمصاريف لوحدها حوالي 1% في الصفقة. يعني ولا نمط لوحده بيكسب فلوس في البورصة المصرية. مفيدة تفهم بيها نفسية السوق،
        وأحسن لما تيجي مع اتجاه وحجم ومستوى دعم/مقاومة. ${st.open_equals_prev_close_pct ? `(في آخر سنتين، سعر الفتح في بياناتنا = إقفال امبارح في ${fmt(st.open_equals_prev_close_pct, 0)}% من الأيام.)` : ""}</div>`;
    }
  }
  const prev = LESSONS[k - 1], next = LESSONS[k + 1];
  html += `<div class="btns">${prev ? `<button class="btn ghost" data-lesson="${prev.id}">← ${esc(prev.title)}</button>` : ""}
    ${next ? `<button class="btn" data-lesson="${next.id}">الدرس الجاي: ${esc(next.title)}</button>` : ""}</div>`;
  return html;
}

// ---------- tab: more ----------
// ---------- live record of the program's forecasts (docs/data/forecast_log.json, daily job) ----------
const FLOG_URL = "https://raw.githubusercontent.com/ahcrazy20-tech/Porsa/main/docs/data/forecast_log.json";
async function loadFlog() {
  for (const u of [`${FLOG_URL}?t=${Date.now()}`, "data/forecast_log.json"]) {
    try { state.flog = await fetchJson(u); break; } catch { /* next */ }
  }
  state.flogErr = !state.flog;
  if (state.tab === "flog") render();
}
function viewFlog() {
  const L = state.flog;
  let html = `<h2>سجل توقعات البرنامج</h2>
  <div class="card small">كل يوم تداول البرنامج بيسجّل <b>مدى ~80%</b> لكل سهم سايل، و<b>أعلى 10 أسهم في السكور</b>.
    بعد 5 و10 و20 يوم تداول بيقارن بسعر الإقفال الحقيقي. ده تسجيل حي من غير أي تعديل بعد ما نعرف النتيجة.</div>`;
  if (!L) return html + (state.flogErr ? `<div class="card">لسه مفيش سجل (بيبدأ من أول يوم تداول بعد التحديث).</div>` : `<div class="card muted">بيحمّل…</div>`);
  const T = L.totals || {};
  html += `<h3>المدى (~80%): السعر وقع جوه كام مرة؟</h3><div class="card"><dl class="kv">` +
    ["5", "10", "20"].map((h) => {
      const t = T[h] || {};
      return `<dt>بعد <span class="num">${h}</span> يوم</dt><dd>${t.n ? `جوه <span class="num" dir="ltr">${fmt(100 * t.inside / t.n, 0)}%</span> · فوقه <span class="num" dir="ltr">${fmt(100 * t.above / t.n, 0)}%</span> · تحته <span class="num" dir="ltr">${fmt(100 * t.below / t.n, 0)}%</span> <span class="muted">(${t.n} توقع)</span>` : `<span class="muted">مستني أول نتايج</span>`}</dd>`;
    }).join("") + `</dl><p class="small muted">لو المدى أمين، المفروض حوالي 80% جوه. محتاج كام أسبوع قبل ما الرقم يبقى ليه معنى.</p></div>`;
  const top = L.top10 || [];
  const dates = [...new Set(top.map((e) => e.date))].sort().reverse();
  // top 10 vs every stock, per horizon (only matured days)
  const cmp = ["5", "10", "20"].map((h) => {
    const done = top.filter((e) => e[`r${h}`] != null);
    let n = 0, sum = 0;
    for (const d of new Set(done.map((e) => e.date))) { const x = L.days?.[d]?.[h]; if (x?.n) { n += x.n; sum += x.sum_ret; } }
    const avg = done.length ? done.reduce((a, e) => a + e[`r${h}`], 0) / done.length : null;
    const up = done.length ? 100 * done.filter((e) => e[`r${h}`] > 0).length / done.length : null;
    return `<dt>بعد <span class="num">${h}</span> يوم</dt><dd>${avg == null ? `<span class="muted">مستني</span>` : `أعلى 10: متوسط ${pct(avg)} · طلع <span class="num" dir="ltr">${fmt(up, 0)}%</span> · كل الأسهم: ${pct(n ? sum / n : null)} <span class="muted">(${done.length} سهم)</span>`}</dd>`;
  }).join("");
  // the range model's middle move (mid["5"]) is only a lean: its up/down call was ~50% right out of sample
  const lean = (e) => { const m = e.mid?.["5"]; return m == null ? null : m > 0 ? 1 : m < 0 ? -1 : 0; };
  const leanHit = (key) => {
    const done = top.filter((e) => lean(e) && e[key] != null && e[key] !== 0);
    return done.length ? { n: done.length, hit: done.filter((e) => Math.sign(e[key]) === lean(e)).length } : null;
  };
  const lh = [["r1", "تاني يوم"], ["r5", "بعد 5 أيام"]].map(([k, t]) => {
    const x = leanHit(k);
    return `<dt>${t}</dt><dd>${x ? `اتصدق <span class="num" dir="ltr">${fmt(100 * x.hit / x.n, 0)}%</span> <span class="muted">(${x.n} سهم)</span>` : `<span class="muted">مستني</span>`}</dd>`;
  }).join("");
  html += `<h3>أعلى 10 في السكور (مش مختبرة)</h3><div class="card"><dl class="kv">${cmp}</dl>
    <p class="small muted">⚠️ الـ score لوحده خسر في الاختبار القديم بعد المصاريف. القايمة دي للمتابعة بس: لو فضلت أحسن من متوسط كل الأسهم شهور، يبقى فيها حاجة. قبل المصاريف (حوالي 1.3% رايح جاي).</p></div>
  <h3>توقع البرنامج (صعود ولا نزول) اتصدق كام مرة؟</h3><div class="card"><dl class="kv">${lh}</dl>
    <p class="small muted">"المتوقع" = نص المدى لـ 5 أيام: فوق الإقفال يبقى صعود ↑، تحته يبقى نزول ↓. <b>خد بالك</b>: في الاختبار على 2022-2026 الطالع/النازل اتصدق 47-56% بس، يعني زي رمي العملة. بنسجّله هنا عشان تشوف بنفسك.</p></div>`;
  const arrow = (e) => { const l = lean(e); if (l == null) return `<span class="muted">—</span>`;
    return `<span class="num ${l > 0 ? "good" : l < 0 ? "bad" : ""}" dir="ltr">${l > 0 ? "↑" : l < 0 ? "↓" : "="} ${fmt(e.mid["5"], 1)}%</span>`; };
  const mark = (e, key) => { const l = lean(e), r = e[key]; return !l || r == null || r === 0 ? "" : Math.sign(r) === l ? " ✓" : " ✗"; };
  for (const d of dates.slice(0, 15)) {
    const rows = top.filter((e) => e.date === d).sort((a, b) => a.rank - b.rank);
    html += `<div class="card small"><div class="row"><b>يوم <span class="num">${esc(d)}</span></b></div><table><tr><th>السهم</th><th>سكور</th><th>إقفال</th><th>5 يوم</th><th>20 يوم</th></tr>` +
      rows.map((e) => {
        const cell = (h) => e[`r${h}`] == null ? `<span class="muted">…</span>` : `${pct(e[`r${h}`])} ${e[`in${h}`] ? "✓" : "✗"}`;
        const bit = (t, v) => `<span class="fl-bit">${t} ${v}</span>`;
        const r5 = e.rng?.["5"];
        const sub = [bit("قبلها", e.pc == null ? "—" : price(e.pc)), bit("اليوم", pct(e.chg)),
          bit("المدى 5 أيام", r5 ? `<span dir="ltr">${price(r5[0])}–${price(r5[1])}</span>` : "—"),
          bit("المتوقع", arrow(e)),
          bit("بعدها", e.r1 == null ? `<span class="muted">…</span>` : pct(e.r1) + mark(e, "r1"))].join(" · ") +
          (e.r5 != null && e.mid?.["5"] != null ? ` · ${bit("بعد 5: الفرق عن المتوقع", `<span class="num" dir="ltr">${e.r5 - e.mid["5"] >= 0 ? "+" : ""}${fmt(e.r5 - e.mid["5"], 1)}</span> نقطة`)}` : "");
        return `<tr class="flog-main"><td class="ltr"><button class="btn ghost" style="padding:2px 6px;min-height:0" data-open="${esc(e.sym)}">${esc(e.sym)}</button></td><td class="num">${fmt(e.score, 0)}</td><td>${price(e.c)}</td><td>${cell(5)}</td><td>${cell(20)}</td></tr>
          <tr><td colspan="5" class="muted flog-sub">${sub}</td></tr>`;
      }).join("") + `</table></div>`;
  }
  return html + `<div class="card note small">في عمود 5 يوم و20 يوم: ✓ = الإقفال وقع جوه المدى المتوقع، ✗ = برّاه.<br>
    في السطر الصغير: "قبلها" = إقفال يوم التداول اللي قبله، "اليوم" = تغيّر اليوم ده، "المدى 5 أيام" = البرنامج متوقع الإقفال بعد 5 أيام يبقى جواه بنسبة ~80%، "المتوقع" = نص المدى (↑ صعود / ↓ نزول) وده اتصدق في الاختبار حوالي 50% بس،
    "بعدها" = اللي حصل فعلاً تاني يوم تداول، و✓ لو مشي مع المتوقع، ✗ لو عكسه.</div>`;
}

function viewMore() {
  const item = (tab, icon, title, sub) => `<button class="lrow big" data-tab="${tab}"><span class="ti">${icon}</span><span><b>${title}</b><br><span class="small muted">${sub}</span></span></button>`;
  return `<h2>المزيد</h2><div class="list">
    ${item("compare", "⚖️", "مقارنة الاستراتيجيات", "5 استراتيجيات جنب بعض بأرقام واقعية")}
    ${item("sim", "🧮", "المحاكي", "لو حطيت فلوس في إشارات النهارده")}
    ${item("paper", "📝", "المحافظ الورقية", "F5 من 10 ديسمبر و G6 من 11 ديسمبر، جنب بعض")}
    ${item("flog", "📒", "سجل توقعات البرنامج", "المدى وأعلى 10 كل يوم، ومقارنتهم بالإقفال الحقيقي")}
    ${item("track", "🎯", "متابعة توقعات الـ AI", "الـ AI بيصيب كام مرة؟ بالأرقام بعد 5 و20 يوم")}
    ${item("settings", "⚙️", "الإعدادات والتحديث", "مفتاح الـ AI، وتحديث التطبيق من جوه")}
    ${item("help", "❓", "إزاي أستخدمه", "خطوات ثاندر وتثبيت التطبيق")}
  </div>
  <div class="card note small"><b>جاي بعد كده:</b> قسم تعلّم (دروس قصيرة عن المؤشرات وإدارة المخاطرة، وتمرين "توقّع الشمعة الجاية" على بيانات حقيقية).</div>`;
}

// ---------- upcoming events (dividends, results, AGMs, bonus shares) from news headlines ----------
function eventsCard(d) {
  if (!canFetchNews()) return "";
  const st = state.events?.[d.symbol];
  let html = `<div class="card"><h3>أحداث الشركة (توزيعات، نتايج، جمعيات، أسهم مجانية)</h3>`;
  if (!st) return html + `<p class="small muted">بيدوّر في أخبار آخر 60 يوم.</p><div class="btns"><button class="btn ghost" data-events="${esc(d.symbol)}">دوّر على الأحداث</button></div></div>`;
  if (st.busy) return html + `<p class="small muted">بيدوّر…</p></div>`;
  if (st.err) return html + `<p class="small bad">${esc(st.err)}</p></div>`;
  if (!st.items.length) return html + `<p class="small">ملقتش أخبار أحداث في آخر 60 يوم.</p></div>`;
  html += `<ul class="small">${st.items.map((x) => `<li><b>${esc(x.type)}</b> · <span class="ltr">${esc(x.date || "?")}</span> ·
    <a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.title)}</a></li>`).join("")}</ul>
    <p class="small muted">قبل النتايج أو الجمعية أو تاريخ الاستحقاق، السهم ممكن يتحرك جامد في أي اتجاه. لو فيه حدث خلال أيام، فكّر تستنى لما يعدّي. وبعد تاريخ استحقاق الكوبون السعر بينزل بقيمة التوزيع.</p></div>`;
  return html;
}

async function runEvents(sym) {
  const d = state.docs[`stocks/${sym}.json`];
  if (!d) return;
  state.events = state.events || {};
  const st = (state.events[sym] = { busy: true });
  render();
  try { st.items = await fetchEvents(d, await arabicName(d)); } catch (e) { st.err = `مقدرتش أجيب الأخبار: ${e.message}`; }
  st.busy = false;
  render();
}

// ---------- tab: AI prediction tracker ----------
const DIR_AR = { positive: "إيجابي ↑", neutral: "محايد ↔", negative: "سلبي ↓" };
const pct0 = (x) => (x == null ? "—" : `${Math.round(x * 100)}%`);

async function loadTrackBars() {
  if (state.trackLoading) return;
  state.trackLoading = true;
  const syms = [...new Set(loadTrack().map((e) => (e.kind === "gold" ? "gold.json" : `stocks/${e.sym}.json`)))];
  for (const path of syms) await loadDoc(path);
  state.trackReady = true;
  state.trackLoading = false;
  if (state.tab === "track") render();
}

function viewTrack() {
  const list = loadTrack();
  let html = `<h2>متابعة توقعات الـ AI</h2>
  <div class="card small">كل مرة تدوس "ابحث وقولّي رأيك"، التطبيق بيسجّل حكم الـ AI (إيجابي/محايد/سلبي ونسبة ثقته) وسعر اليوم ده.
    بعد 5 و20 يوم تداول بنقارنه بالسعر الحقيقي. كده نعرف <b>بالأرقام</b> هل الـ AI أحسن من رمي عملة ولا لأ.
    التسجيل على الموبايل ده بس.</div>`;
  if (!list.length) return html + `<div class="card">لسه مفيش توقعات متسجلة. افتح سهم ودوس "ابحث وقولّي رأيك".</div>`;
  if (!state.trackReady) { loadTrackBars(); return html + `<div class="card muted">بيحمّل الأسعار…</div>`; }
  const barsOf = (e) => (e.kind === "gold" ? state.docs["gold.json"] : state.docs[`stocks/${e.sym}.json`])?.bars;
  const sm = summarize(list, barsOf);
  for (const h of HORIZONS) {
    const s = sm[h];
    html += `<div class="card"><h3>بعد ${h} يوم تداول</h3>`;
    if (!s.n) { html += `<p class="small muted">لسه مفيش توقعات عدّى عليها ${h} يوم تداول.</p></div>`; continue; }
    html += `<dl class="kv1 small">
      <dt>عدد التوقعات اللي اتقاست</dt><dd>${s.n}</dd>
      <dt>نسبة الصح</dt><dd><b>${pct0(s.hitRate)}</b> (${s.hits} من ${s.n})</dd>
      <dt>لو كنت بتقول "طالع" كل مرة</dt><dd>${pct0(s.upShare)} صح</dd>
      <dt>متوسط المكسب لو مشيت ورا الإيجابي/السلبي</dt><dd>${s.avgEdge == null ? "—" : `${fmt(s.avgEdge, 1)}%`}</dd></dl>
      <table class="small"><tr><th>الثقة</th><th>عدد</th><th>صح</th></tr>
      ${["<50%", "50-64%", "65%+", "?"].filter((b) => s.buckets[b]).map((b) => `<tr><td>${b}</td><td>${s.buckets[b].n}</td><td>${pct0(s.buckets[b].hits / s.buckets[b].n)}</td></tr>`).join("")}</table>`;
    if (s.n < 30) html += `<p class="small bad">العدد لسه قليل (أقل من 30)، فالنسبة دي ممكن تكون صدفة. كمّل سجّل.</p>`;
    html += `</div>`;
  }
  html += `<div class="card small muted">"صح" يعني: إيجابي والسعر طلع، سلبي والسعر نزل، محايد والسعر اتحرك أقل من ${NEUTRAL_BAND[5]}% في 5 أيام أو ${NEUTRAL_BAND[20]}% في 20 يوم.
    لو نسبة الـ AI مش أعلى بوضوح من "طالع كل مرة"، يبقى رأيه لوحده مش ميزة.</div>`;
  const rows5 = new Map(sm[5].rows.map((r) => [r.id, r.ret]));
  const rows20 = new Map(sm[20].rows.map((r) => [r.id, r.ret]));
  html += `<h3>كل التوقعات</h3><div class="card"><table class="small"><tr><th>السهم</th><th>اليوم</th><th>الحكم</th><th>ثقة</th><th>بعد 5</th><th>بعد 20</th></tr>
    ${[...list].reverse().map((e) => `<tr><td class="ltr">${esc(e.kind === "gold" ? "الدهب" : e.sym)}</td><td class="ltr">${esc(e.date)}</td><td>${DIR_AR[e.dir]}</td><td>${e.conf ?? "—"}</td>
      <td class="ltr">${rows5.has(e.id) ? `${fmt(rows5.get(e.id), 1)}%` : "…"}</td><td class="ltr">${rows20.has(e.id) ? `${fmt(rows20.get(e.id), 1)}%` : "…"}</td></tr>`).join("")}</table>
    <div class="btns"><button class="btn danger" id="track-clear">امسح السجل</button></div></div>`;
  return html;
}

// ---------- tab: help ----------
function viewHelp() {
  return `<h2>إزاي تستخدم التطبيق</h2>
  <div class="card"><ol>
    <li>كل يوم تداول بعد الساعة 4 العصر افتح <b>الترشيحات</b>.</li>
    <li>لو فيه سهم، افتح <b>المحاكي</b> واكتب مبلغك: هيقولك الكمية وسعر الأمر.</li>
    <li>في ثاندر: أمر <b>Limit شراء</b> بالكمية والسعر دول، صلاحية <b>DAY</b>، قبل الفتح الساعة 10.</li>
    <li>لما يتنفذ، دوس <b>اشتريته</b> وسجّل سعر التنفيذ الفعلي في <b>محفظتي</b>.</li>
    <li>حط في ثاندر أمر <b>Stop Sell</b> (وقف خسارة) بالسعر اللي في "محفظتي"، صلاحية <b>GTC</b>.</li>
    <li>كل يوم بعد الإقفال افتح "محفظتي": لو الوقف طلع، عدّل أمر الـ Stop Sell للرقم الجديد.</li>
  </ol></div>
  <div class="card"><h3>ثاندر</h3>
    ثاندر ملوش ربط آلي (API) للأفراد، فالتطبيق مش بيشتري ولا بيبيع لوحده. هو بيديك الأرقام جاهزة وأنت بتكتبها.
    أمر الـ Stop Sell في ثاندر بيتحول لأمر بيع بالسوق أول ما السعر يوصل للرقم، فممكن يتنفذ أقل منه شوية لو السهم فتح نازل.
  </div>
  <div class="card"><h3>تثبيت التطبيق (APK)</h3><ol>
    <li>افتح <a href="${APK_URL}" target="_blank" rel="noopener">لينك التنزيل</a> من Chrome.</li>
    <li>لو Chrome قالك "الملف ممكن يكون ضار"، دوس <b>Download anyway</b>.</li>
    <li>افتح الملف من الإشعارات أو من My Files ← Downloads.</li>
    <li>أول مرة سامسونج هيقولك مش مسموح: دوس <b>Settings</b> وفعّل <b>Allow from this source</b> لـ Chrome، وارجع دوس <b>Install</b>.</li>
    <li>لو Play Protect سألك، دوس <b>More details</b> ← <b>Install anyway</b>. ده طبيعي لأي تطبيق مش من Play Store.</li>
  </ol><p class="small muted">التحديث بعد كده من جوه التطبيق: المزيد ← الإعدادات والتحديث ← "شوف فيه تحديث". أول مرة هيطلب تسمحله يثبّت. بياناتك بتفضل، ومتمسحش التطبيق أبدًا قبل التحديث. محفظتك في نسخة المتصفح مش بتنتقل لوحدها: من المتصفح "احفظ نسخة"، وفي الـ APK "استرجع نسخة".</p>
  </div>
  <h2>قاموس صغير</h2>
  <div class="card gloss">
    <details><summary>ليه أشتري بعد ما السهم يخترق القمة؟ مش كده كسب وخلاص؟</summary>
      <p>سؤال مهم. "اختراق القمة" يعني السهم قفل أعلى من أعلى سعر وصله في آخر 55 يوم. اللي كسب لحد هنا هو اللي كان شاريه قبل كده، مش أنت. أنت بتشتري على أمل إن <b>الحركة تكمّل</b>.</p>
      <p>الفكرة: السهم اللي بيعمل قمة جديدة مفيش فوقه ناس "محبوسة" عايزة تبيع على سعر شرائها، وغالبًا فيه طلب قوي (أخبار، فلوس كبيرة داخلة). في بيانات السوق المصري، الأسهم اللي عملت كده كمّلت طلوع في المتوسط أكتر من غيرها، بس بفرق صغير.</p>
      <p><b>بس:</b> حوالي 2 من كل 3 مرات الاختراق بيفشل والسهم يرجع ينزل، وده سبب وقف الخسارة. المكسب كله بييجي من المرة اللي السهم فيها يطلع جامد. ولو اشتريت متأخر (السهم فتح عالي بعد الاختراق) جزء كبير من الميزة بيضيع.</p></details>
    <details><summary>الاتجاه والمتوسطات (SMA 20 / 50 / 200)</summary>
      <p>المتوسط = متوسط سعر الإقفال في آخر 20 أو 50 أو 200 يوم. لو السعر فوق متوسط 200 ومتوسط 50 فوق متوسط 200، السهم في اتجاه صاعد على المدى المتوسط. ده فلتر بيقلل الشراء في سهم بيقع.</p></details>
    <details><summary>الزخم و RSI</summary>
      <p>الزخم = سرعة وقوة الحركة. RSI رقم من 0 لـ 100: فوق 70 = طلع جامد وبسرعة (ممكن يهدى)، تحت 30 = نزل جامد. بين 50 و 65 غالبًا أصح حتة للسهم الصاعد.</p></details>
    <details><summary>MACD</summary>
      <p>الفرق بين متوسطين سريع وبطيء. لما يعدّي خط الإشارة لفوق = الزخم بيتحسن. لوحده إشارته متأخرة وكتير بتغلط.</p></details>
    <details><summary>حجم التداول</summary>
      <p>عدد الأسهم اللي اتباعت واتشرت. طلوع بحجم كبير (1.5× المتوسط أو أكتر) معناه إن فيه فلوس حقيقية ورا الحركة.</p></details>
    <details><summary>ATR (متوسط المدى)</summary>
      <p>السهم بيتحرك قد إيه في اليوم في المتوسط. بنستخدمه نحط الوقف: 2×ATR تحت سعر الشراء يعني بعيد كفاية عن الحركة العادية.</p></details>
    <details><summary>الدعم والمقاومة</summary>
      <p>الدعم = سعر السهم نزل عنده قبل كده ورجع طلع. المقاومة = سعر طلع عنده ورجع نزل. مش حيطان، بس ناس كتير بتتصرف عندها.</p></details>
    <details><summary>وقف الخسارة و R:R</summary>
      <p>الوقف = السعر اللي لو السهم وصله تبيع وتقبل الخسارة الصغيرة. R:R = المكسب المتوقع ÷ الخسارة لو الوقف اتضرب. 2 يعني ممكن تكسب ضعف اللي ممكن تخسره.</p></details>
    <details><summary>"نطاق الحركة في الماضي"</summary>
      <p>بنشوف كل الأيام اللي فاتت ونحسب: بعد 20 يوم السهم كان بيبقى فين؟ لو 8 من كل 10 مرات كان بين -8% و +12%، ده نطاق معقول تتوقعه. ده مش توقع للمستقبل، ده إحساس بحجم المخاطرة.</p></details>
  </div>
  <div class="card note small">ده مش نصيحة استثمار. الأرقام احتمالات من الماضي، والقرار والمسؤولية عليك.</div>`;
}

// ---------- render + events ----------
const VIEWS = { today: viewToday, stock: viewStock, gold: viewGold, learn: viewLearn, mine: viewMine, more: viewMore,
  sim: viewSim, paper: viewPaper, settings: viewSettings, help: viewHelp, compare: viewCompare, track: viewTrack, flog: viewFlog };
const NAV_OF = { flog: "more", track: "more", sim: "more", paper: "more", settings: "more", help: "more", compare: "today" };

function render() {
  const nav = NAV_OF[state.tab] || state.tab;
  document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === nav));
  $("#view").innerHTML = VIEWS[state.tab]();
  wireCharts();
}

function go(tab) {
  if (tab === "stock" && state.tab === "stock") state.sym = null;      // tapping the tab again = back to search
  if (tab === "learn" && state.tab === "learn") state.lesson = null;
  state.tab = tab;
  state.aiMsg = null;
  render();
  window.scrollTo(0, 0);
  if (tab === "stock" && !state.index) loadIndex().then(() => state.tab === "stock" && render());
  if (tab === "compare" && !state.docs["strategies.json"]) loadCompare();
  if (tab === "flog" && !state.flog) loadFlog();
  if ((tab === "stock" || tab === "gold" || tab === "learn") && !state.docs["patterns.json"]) loadPatterns();
  if (tab === "gold" && !state.docs["gold.json"]) {
    loadIndex().then(() => loadDoc("gold.json")).then((g) => { if (!g) state.goldErr = true; if (state.tab === "gold") render(); });
  }
}

document.addEventListener("click", (e) => {
  const t = e.target.closest("button");
  if (!t) return;
  if (t.dataset.tab) { if (t.dataset.paper) state.paperId = t.dataset.paper; return go(t.dataset.tab); }
  if (t.id === "refresh") { state.index = null; state.docs = {}; state.patTried = false; state.indexErr = state.goldErr = false; return init(); }
  if (t.dataset.open) return openStock(t.dataset.open);
  if (t.dataset.back) { state.sym = null; return go("stock"); }
  if (t.dataset.paper) { state.paperId = t.dataset.paper; return render(); }
  if (t.dataset.range) { state.range = +t.dataset.range; return render(); }
  if (t.dataset.candles) { state.candles = t.dataset.candles === "1"; return render(); }
  if (t.dataset.gview) { state.goldView = t.dataset.gview; return render(); }
  if (t.dataset.ai) return runAi(t.dataset.ai);
  if (t.dataset.quick) return runQuick();
  if (t.dataset.full) { state.full = true; return render(); }
  if (t.dataset.paperbuy !== undefined) return paperBuy(t.dataset.paperbuy);
  if (t.dataset.search) return runSearch(t.dataset.search);
  if (t.dataset.events) return runEvents(t.dataset.events);
  if (t.dataset.lesson !== undefined) { state.lesson = t.dataset.lesson || null; state.tab = "learn"; render(); return window.scrollTo(0, 0); }
  if (t.id === "upd-check") return runUpdate();
  if (t.id === "upd-allow") { updater()?.allowInstalls(); state.upd = { ...(state.upd || {}), needPerm: false, msg: "بعد ما تفعّلها ارجع ودوس \"حدّث دلوقتي\"." }; return render(); }
  if (t.id === "ai-save" || t.id === "ai-test" || t.id === "ai-models" || t.id === "ai-del") return aiSettingsAction(t.id);
  if (t.id === "track-clear") { if (confirm("أمسح كل التوقعات المتسجلة؟")) { saveTrack([]); render(); } return; }
  if (t.id === "groq-save" || t.id === "groq-test" || t.id === "groq-del") return groqSettingsAction(t.id);
  if (t.dataset.sim) return go("sim");
  if (t.dataset.bought) {
    const s = signals().find((x) => x.symbol === t.dataset.bought);
    const capital = load(LS.capital, 100000);
    const plan = planPortfolio(capital, [s], 0, state.data);
    const b = plan.buys[0];
    state.prefill = { symbol: s.symbol, atr: s.atr, shares: b ? b.shares : "", date: todayIso() };
    return go("mine");
  }
  if (t.dataset.del) {
    if (!window.confirm("تمسح السهم ده من محفظتك؟")) return;
    save(LS.positions, load(LS.positions, []).filter((p) => p.id !== t.dataset.del));
    return render();
  }
  if (t.dataset.close) {
    const pos = load(LS.positions, []).find((p) => p.id === t.dataset.close);
    const sp = parseFloat(window.prompt(`بعت ${pos.symbol} بكام؟ (سعر التنفيذ)`, quote(pos.symbol)?.close ?? ""));
    if (!(sp > 0)) return;
    const c = costs();
    const paid = pos.shares * pos.buy_price + sideCost(pos.shares * pos.buy_price, c);
    const got = pos.shares * sp - sideCost(pos.shares * sp, c);
    const closed = load(LS.closed, []);
    closed.push({ ...pos, sell_price: sp, sell_date: todayIso(), pnl: got - paid, pnlPct: ((got - paid) / paid) * 100 });
    save(LS.closed, closed);
    save(LS.positions, load(LS.positions, []).filter((p) => p.id !== pos.id));
    return render();
  }
  if (t.id === "export") {
    const text = JSON.stringify({ positions: load(LS.positions, []), closed: load(LS.closed, []) }, null, 1);
    if (isNative()) {            // the APK's web view can't download files: copy instead
      navigator.clipboard?.writeText(text).then(
        () => window.alert("النسخة اتنسخت. الزقها في رسالة لنفسك (واتساب أو Gmail) واحتفظ بيها."),
        () => window.prompt("انسخ النص ده واحتفظ بيه:", text));
      return;
    }
    const blob = new Blob([JSON.stringify({ positions: load(LS.positions, []), closed: load(LS.closed, []) }, null, 1)], { type: "application/json" });
    const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: `porsa-backup-${todayIso()}.json` });
    a.click();
    return;
  }
  if (t.id === "import") {
    const inp = Object.assign(document.createElement("input"), { type: "file", accept: "application/json,.json" });
    inp.onchange = async () => {
      try {
        const j = JSON.parse(await inp.files[0].text());
        if (!Array.isArray(j.positions)) throw new Error("bad file");
        save(LS.positions, j.positions);
        save(LS.closed, j.closed || []);
        render();
      } catch { window.alert("الملف ده مش نسخة من التطبيق."); }
    };
    inp.click();
  }
});

document.addEventListener("input", (e) => {
  if (e.target.id === "gq") {
    state.glossQ = e.target.value;
    const q = state.glossQ.trim();
    $("#gl").innerHTML = glossList(GLOSSARY.filter(([t, d]) => !q || t.includes(q) || d.includes(q) || t.toLowerCase().includes(q.toLowerCase())));
    return;
  }
  if (e.target.id === "q") {
    state.q = e.target.value;
    const box = $("#results");
    if (box) box.innerHTML = searchResults();
    return;
  }
  if (e.target.id === "cap") {
    const v = parseFloat(e.target.value.replace(/,/g, ""));
    if (v > 0) {
      state.simCapital = v;
      save(LS.capital, v);
      clearTimeout(state.capTimer);
      state.capTimer = setTimeout(() => {               // re-render after typing stops, keep focus
        const pos = e.target.selectionStart;
        render();
        const el = $("#cap");
        el.focus();
        el.setSelectionRange(pos, pos);
      }, 500);
    }
  }
});

document.addEventListener("change", (e) => {
  if (e.target.id === "tc-amt") {
    const v = parseFloat(String(e.target.value).replace(/,/g, ""));
    if (v > 0) state.tcAmt = v;
    return render();
  }
  if (e.target.id === "ai-prov") {
    const cfg = loadAi();
    cfg.provider = e.target.value;
    saveAi(cfg);
    state.aiMsg = null;
    render();
  }
});

async function groqSettingsAction(id) {
  const cfg = loadAi();
  if (id === "groq-del") { delete cfg.keys.groq; saveAi(cfg); state.groqMsg = { ok: true, text: "اتمسح." }; return render(); }
  const k = $("#groq-key").value.trim();
  if (k) cfg.keys.groq = k;
  saveAi(cfg);
  if (id === "groq-save") { state.groqMsg = { ok: true, text: "اتحفظ." }; return render(); }
  if (!cfg.keys.groq) { state.groqMsg = { ok: false, text: "الزق المفتاح الأول." }; return render(); }
  state.groqMsg = { ok: true, text: "بيدوّر في النت… (ممكن ياخد نص دقيقة)" };
  render();
  const t = await testGroq(cfg.keys.groq);
  state.groqMsg = t.ok ? { ok: true, text: `البحث شغال ✓ (${t.model}، ${t.n} مصدر)` } : { ok: false, text: `مش شغال: ${t.err}` };
  render();
}

async function aiSettingsAction(id) {
  const cfg = loadAi();
  const p = cfg.provider;
  if (id === "ai-del") {
    delete cfg.keys[p];
    saveAi(cfg);
    state.aiMsg = { ok: true, text: "المفتاح اتمسح من الموبايل." };
    return render();
  }
  const key = $("#ai-key").value.trim();
  const model = $("#ai-model").value.trim();
  if (key) cfg.keys[p] = key;
  if (model) cfg.models[p] = model; else delete cfg.models[p];
  saveAi(cfg);
  if (id === "ai-save") { state.aiMsg = { ok: true, text: "اتحفظ." }; return render(); }
  if (!cfg.keys[p]) { state.aiMsg = { ok: false, text: "الزق المفتاح الأول." }; return render(); }
  state.aiMsg = { ok: true, text: "بيجرّب…" };
  render();
  try {
    if (id === "ai-models") {
      state.modelList[p] = await listModels(p, cfg.keys[p]);
      state.aiMsg = { ok: true, text: `لقيت ${state.modelList[p].length} موديل. اختار واحد ودوس احفظ.` };
    } else {
      const r = await askAi("Reply in Egyptian Arabic, one short sentence.", [{ role: "user", text: "قول: المفتاح شغال" }], cfg);
      let text = `المفتاح شغال ✓ (${modelOf(loadAi()) || "auto"}): ${r.slice(0, 80)}`;
      if (p === "gemini") {
        const t = await testGeminiSearch(cfg);
        text += t.ok ? `\nالبحث في جوجل: شغال ✓ (${t.model})`
          : `\nالبحث في جوجل: مش متاح على المفتاح ده (${t.model}). جوجل بيقول ليه: ${t.err}`;
      }
      state.aiMsg = { ok: true, text };
    }
  } catch (err) {
    state.aiMsg = { ok: false, text: `مش شغال: ${err.message}` };
  }
  render();
}

document.addEventListener("submit", (e) => {
  if (e.target.id === "ai-form") {
    e.preventDefault();
    const q = $("#ai-q").value.trim();
    if (q) runAi(e.target.dataset.kind, q);
    return;
  }
  if (e.target.id !== "add") return;
  e.preventDefault();
  const num = (id) => parseFloat($(id).value.replace(/,/g, ""));
  const p = {
    id: Date.now().toString(36),
    symbol: $("#f-sym").value.trim().toUpperCase(),
    buy_date: $("#f-date").value,
    buy_price: num("#f-price"),
    shares: num("#f-shares"),
    atr_at_buy: num("#f-atr") || null,
  };
  if (!p.symbol || !(p.buy_price > 0) || !(p.shares > 0) || !p.buy_date) {
    window.alert("اكتب السهم والتاريخ والسعر والكمية.");
    return;
  }
  const all = load(LS.positions, []);
  all.push(p);
  save(LS.positions, all);
  state.prefill = null;
  render();
});

async function init() {
  $("#data-line").textContent = "بيحمّل البيانات…";
  const { data, source } = await loadData();
  state.data = data;
  state.source = source;
  showDataLine();
  render();
  if (state.tab === "stock") { await loadIndex(true); if (state.sym) return openStock(state.sym); render(); }
  if (state.tab === "gold") go("gold");
}

// ---------- in-app update (APK only) ----------
const updater = () => window.Capacitor?.Plugins?.Updater;

async function latestBuild() {
  const r = await fetchJson(`https://api.github.com/repos/ahcrazy20-tech/Porsa/releases/tags/app-latest?t=${Date.now()}`);
  const n = parseInt(String(r.name || "").replace(/\D+/g, ""), 10);
  const hasApk = (r.assets || []).some((a) => a.name === "porsa.apk");
  return hasApk && n > 0 ? n : null;
}

// On start: quietly check, and show a banner if there is a newer build.
async function checkUpdate() {
  if (!isNative() || BUILD === "dev") return;
  try {
    const latest = await latestBuild();
    state.upd = { ...(state.upd || {}), latest };
    if (latest > parseInt(BUILD, 10)) {
      state.update = `build ${latest}`;
      const b = $("#banner");
      if (b.hidden) {
        b.hidden = false;
        b.innerHTML = `فيه نسخة جديدة من التطبيق (build ${latest}). <button class="btn" data-tab="settings" style="margin-top:6px">حدّث</button>`;
      }
      if (state.tab === "settings") render();
    }
  } catch { /* offline or rate limited: try next time */ }
}

// The button in Settings: check, then download + open the installer.
async function runUpdate() {
  const setU = (o) => { state.upd = { ...(state.upd || {}), ...o }; if (state.tab === "settings") render(); };
  try {
    setU({ msg: "بيشوف آخر نسخة…", bad: false, needPerm: false });
    const latest = await latestBuild();
    if (!(latest > parseInt(BUILD, 10))) { state.update = null; return setU({ latest, msg: "عندك آخر نسخة ✓" }); }
    state.update = `build ${latest}`;
    const up = updater();
    if (!up) return setU({ latest, msg: "النسخة دي قديمة ومفيهاش تحديث من جوه. نزّل الـ APK من اللينك تحت مرة واحدة.", bad: true });
    const info = await up.info();
    if (!info.canInstall) {
      return setU({ latest, needPerm: true, bad: true,
        msg: "مرة واحدة بس: لازم تسمح للتطبيق يثبّت تحديثاته. دوس \"اسمح بالتثبيت\"، فعّل Allow from this source، ارجع ودوس \"حدّث دلوقتي\" تاني." });
    }
    setU({ latest, msg: "بينزّل التحديث (حوالي 5 ميجا)… بعدها هتظهر شاشة التثبيت: دوس Update." });
    await up.install({ url: APK_URL });
    setU({ msg: "دوس Update في شاشة التثبيت. لو مظهرتش، دوس الزرار تاني." });
  } catch (e) {
    const m = String(e?.message || e);
    if (m.includes("need_permission")) return setU({ needPerm: true, bad: true, msg: "لازم تسمح بالتثبيت الأول." });
    setU({ msg: `حصلت مشكلة: ${m}`, bad: true });
  }
}

if ("serviceWorker" in navigator && !isNative()) navigator.serviceWorker.register("sw.js").catch(() => {});
init().then(checkUpdate);
