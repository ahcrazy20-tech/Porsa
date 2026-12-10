// Porsa phone app: daily picks, a simulator, and tracking of the user's own trades.
// Data: docs/data/latest.json, written every trading day by the daily GitHub Actions job.
import {
  DEFAULT_RULES, planPortfolio, trackPosition, mmfInterest, tradeScenarios,
  addTradingDays, sideCost, roundTripCostPct, costsFromFile,
} from "./calc.js";

const RAW_URL = "https://raw.githubusercontent.com/ahcrazy20-tech/Porsa/main/docs/data/latest.json";
const LS = { data: "porsa.data", positions: "porsa.positions", closed: "porsa.closed", capital: "porsa.capital" };

const state = { data: null, source: null, tab: "today", simCapital: null, prefill: null };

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
const quote = (sym) => state.data?.quotes?.[sym];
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
  let html = `<h2>ترشيحات بعد إقفال <span class="num">${esc(d.data_date)}</span></h2>`;
  if (!sigs.length) {
    const yrs = (String(stats()?.period || "").match(/\d{4}/g) || []).map(Number);
    const span = yrs.length >= 2 ? Math.max(yrs[yrs.length - 1] - yrs[0] + 1, 1) : 11;
    const perYear = stats() ? Math.round(stats().trades / span) : 75;
    html += `<div class="card"><h3>مفيش إشارة شراء النهارده</h3>
      <p>ده الطبيعي في أغلب الأيام: الاستراتيجية بتدّي حوالي <span class="num">${perYear}</span> إشارة في السنة كلها.
      الفلوس الفاضية تفضل في صندوق نقدي (عائد حوالي <span class="num">${fmt(d.cash_rate_pct, 1)}%</span> في السنة).</p></div>`;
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
    الأرقام دي من الماضي ومش وعد. القواعد: شراء لما السهم يقفل فوق أعلى سعر في <span class="num">${r.breakout_days}</span> يوم وهو في اتجاه صاعد،
    وقف أولي = سعر الشراء − <span class="num">${r.stop_atr}</span>×ATR، وقف متحرك = أعلى إقفال − <span class="num">${r.trail_atr}</span>×ATR، وأقصى مدة <span class="num">${r.max_hold_days}</span> يوم تداول، و<span class="num">${r.slots}</span> أسهم بالتساوي.
  </div>`;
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
  const syms = Object.keys(state.data?.quotes || {}).sort();
  let html = `<h2>محفظتي (الأسهم اللي اشتريتها فعلًا)</h2>`;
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
      <div class="row"><span class="sym ltr">${esc(p.symbol)}</span>${act}</div>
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
      <div class="scroll"><table><thead><tr><th>السهم</th><th>من</th><th>لحد</th><th class="num">النتيجة</th></tr></thead><tbody>
      ${closed.slice().reverse().map((c) => `<tr><td class="ltr">${esc(c.symbol)}</td><td class="num">${esc(c.buy_date)}</td><td class="num">${esc(c.sell_date)}</td><td class="num">${pct(c.pnlPct)}</td></tr>`).join("")}
      </tbody></table></div></div>`;
  }
  html += `<div class="card note small">البيانات دي محفوظة على التليفون ده بس.
    <div class="btns"><button class="btn ghost" id="export">احفظ نسخة</button><button class="btn ghost" id="import">استرجع نسخة</button></div></div>`;
  return html;
}

// ---------- tab: paper portfolio ----------
function viewPaper() {
  const pp = state.data?.paper;
  if (!pp) return `<div class="card">المحفظة الورقية هتظهر بعد أول تشغيل يومي.</div>`;
  const sm = pp.summary || {};
  const ret = sm.return_pct ?? ((pp.equity / pp.start_equity - 1) * 100);
  let html = `<h2>المحفظة الورقية (البرنامج بيتداول على الورق)</h2>
  <div class="tiles">
    <div class="tile"><div class="v">${money(pp.equity)}</div><div class="l">القيمة دلوقتي (بدأت ${money(pp.start_equity)} في <span class="num">${esc(pp.start_date)}</span>)</div></div>
    <div class="tile"><div class="v">${pct(ret)}</div><div class="l">العائد${sm.egx30_return_pct != null ? ` (EGX30: ${pct(sm.egx30_return_pct)})` : ""}</div></div>
  </div>`;
  if ((pp.equity_curve || []).length > 1) html += `<div class="card">${chart(pp.equity_curve)}</div>`;
  const orders = state.data?.orders;
  if (orders && ((orders.buy || []).length || (orders.sell || []).length)) {
    html += `<h2>أوامر بكرة على الفتح</h2><div class="card">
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
      ${pp.closed.slice().reverse().map((c) => `<tr><td class="ltr">${esc(c.symbol)}</td><td class="num">${esc(c.exit_date)}</td><td>${esc(reasonAr(c.reason))}</td><td class="num">${pct(c.ret_pct)}</td></tr>`).join("")}
      </tbody></table></div>`;
  }
  html += `<div class="card note small">المحفظة الورقية بتنفّذ كل إشارة بالقواعد بالظبط وبمصاريف ثاندر. بعد 3–6 شهور نقارن بيها هل الاستراتيجية شغالة على بيانات جديدة قبل ما تحط فلوس كبيرة.</div>`;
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
  <div class="card"><h3>تثبيت التطبيق على الشاشة</h3>
    من Chrome: النقط التلاتة ⋮ ← <b>Add to Home screen</b> (إضافة إلى الشاشة الرئيسية) ← <b>Install</b>.
  </div>
  <div class="card note small">ده مش نصيحة استثمار. الأرقام احتمالات من الماضي، والقرار والمسؤولية عليك.</div>`;
}

// ---------- render + events ----------
const VIEWS = { today: viewToday, sim: viewSim, mine: viewMine, paper: viewPaper, help: viewHelp };

function render() {
  document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === state.tab));
  $("#view").innerHTML = VIEWS[state.tab]();
}

function go(tab) {
  state.tab = tab;
  render();
  window.scrollTo(0, 0);
}

document.addEventListener("click", (e) => {
  const t = e.target.closest("button");
  if (!t) return;
  if (t.dataset.tab) return go(t.dataset.tab);
  if (t.id === "refresh") return init();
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

document.addEventListener("submit", (e) => {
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
}

if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
init();
