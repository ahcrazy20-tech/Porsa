// Free news headlines for the AI, when the AI provider can't search the web itself.
// Source: Google News RSS. A browser page can't read it (CORS), but the Android app can, through
// Capacitor's built-in native HTTP plugin. In the browser (PWA) this returns [].

const decode = (s) => String(s || "")
  .replace(/<!\[CDATA\[([\s\S]*?)\]\]>/g, "$1")
  .replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;|&apos;/g, "'")
  .replace(/&#(\d+);/g, (_, n) => String.fromCharCode(+n)).replace(/&amp;/g, "&").trim();

const tag = (xml, name) => {
  const m = xml.match(new RegExp(`<${name}(?:\\s[^>]*)?>([\\s\\S]*?)</${name}>`));
  return m ? decode(m[1]) : "";
};

// Parse an RSS feed into [{title, url, source, date}] (date = YYYY-MM-DD or "").
export function parseRss(xml) {
  const items = String(xml || "").match(/<item[\s>][\s\S]*?<\/item>/g) || [];
  return items.map((it) => {
    const source = tag(it, "source");
    let title = tag(it, "title");
    if (source && title.endsWith(` - ${source}`)) title = title.slice(0, -(source.length + 3));
    const d = new Date(tag(it, "pubDate"));
    return { title, url: tag(it, "link"), source, date: isNaN(d) ? "" : d.toISOString().slice(0, 10) };
  }).filter((x) => x.title && /^https:\/\//.test(x.url));
}

// English name without legal suffixes and brackets: "Commercial International Bank - Egypt (CIB) S.A.E." -> "Commercial International Bank"
export function coreName(name = "") {
  return String(name).replace(/\(.*?\)/g, " ").split(/\s+-\s+/)[0]
    .replace(/\b(S\.?\s?A\.?\s?E\.?|SAE|Co\.?|Company|Corp\.?|Corporation|Inc\.?|Ltd\.?)(?=\s|$)/gi, " ")
    .replace(/[.,]+$/, "").replace(/\s+/g, " ").trim();
}
const arCore = (ar = "") => String(ar).replace(/^(شركة|مجموعة)\s+/, "").replace(/\s+(ش\.?\s?م\.?\s?م\.?|\(.*?\))$/g, "").trim();
const firstWords = (s, n) => s.split(/\s+/).slice(0, n).join(" ");

// Egyptian finance sources first, then general news, Arabic and English.
const EG_SITES = "(site:mubasher.info OR site:amwalalghad.com OR site:alborsanews.com OR site:enterprise.press OR site:zawya.com OR site:almalnews.com)";

export function newsQueries(kind, doc, arName = "") {
  if (kind === "gold") {
    return [
      { q: "سعر الذهب when:7d", hl: "ar", gl: "EG", ceid: "EG:ar" },
      { q: "gold price outlook when:7d", hl: "en-US", gl: "US", ceid: "US:en" },
    ];
  }
  const en = coreName(doc.name), ar = arCore(arName);
  const qs = [];
  if (ar) {
    qs.push({ q: `"${ar}" when:90d`, hl: "ar", gl: "EG", ceid: "EG:ar" });
    qs.push({ q: `"${ar}" ${EG_SITES} when:180d`, hl: "ar", gl: "EG", ceid: "EG:ar" });
  }
  if (en) qs.push({ q: `"${en}" (Egypt OR EGX) when:90d`, hl: "en-US", gl: "EG", ceid: "EG:en" });
  if (!qs.length) qs.push({ q: `${doc.symbol} البورصة المصرية when:90d`, hl: "ar", gl: "EG", ceid: "EG:ar" });
  return qs;
}

// Keep only headlines that name the company (ticker, English name or Arabic name).
export function isRelevant(item, doc, arName = "") {
  const t = String(item.title || "");
  const tl = t.toLowerCase();
  if (doc.symbol && new RegExp(`(^|[^A-Za-z])${doc.symbol}([^A-Za-z]|$)`).test(t)) return true;
  const en = coreName(doc.name).toLowerCase();
  if (en && (tl.includes(en) || (en.split(" ").length > 2 && tl.includes(firstWords(en, 2))))) return true;
  const ar = arCore(arName);
  if (ar && (t.includes(ar) || (ar.split(/\s+/).length > 2 && t.includes(firstWords(ar, 2))))) return true;
  return false;
}

const rssUrl = ({ q, hl, gl, ceid }) =>
  `https://news.google.com/rss/search?q=${encodeURIComponent(q)}&hl=${hl}&gl=${gl}&ceid=${encodeURIComponent(ceid)}`;

export const canFetchNews = () => !!globalThis.window?.Capacitor?.Plugins?.CapacitorHttp
  && !!globalThis.window?.Capacitor?.isNativePlatform?.();

// Returns up to `max` newest headlines (deduped by title). Throws only if every feed failed.
export async function fetchNews(kind, doc, max = 15, arName = "") {
  const http = globalThis.window?.Capacitor?.Plugins?.CapacitorHttp;
  if (!canFetchNews()) return [];
  const out = [];
  let lastErr = null, okCount = 0;
  // All queries at once, each with a short timeout, so a slow site can't hold everything up.
  await Promise.all(newsQueries(kind, doc, arName).map(async (qq) => {
    try {
      const r = await http.request({ url: rssUrl(qq), method: "GET", responseType: "text",
        headers: { "User-Agent": "Mozilla/5.0 (Android)" }, connectTimeout: 8000, readTimeout: 12000 });
      if (r.status !== 200) throw new Error(`HTTP ${r.status}`);
      out.push(...parseRss(typeof r.data === "string" ? r.data : ""));
      okCount++;
    } catch (e) { lastErr = e; }
  }));
  if (!okCount && lastErr) throw lastErr;
  const seen = new Set();
  const rel = kind === "gold" ? out : out.filter((x) => isRelevant(x, doc, arName));
  return rel.filter((x) => { const k = x.title.toLowerCase(); return !seen.has(k) && seen.add(k); })
    .sort((a, b) => (b.date || "").localeCompare(a.date || "")).slice(0, max);
}

export function newsBlock(items) {
  return items.map((x, i) => `${i + 1}. [${x.date || "?"}] ${x.title} (${x.source || "?"})`).join("\n");
}

// Corporate events in headlines. Returns [{type, title, url, date, source}] newest first.
export const EVENT_TYPES = [
  ["توزيعات", /توزيع|كوبون|أرباح نقدية|dividend|coupon/i],
  ["أسهم مجانية/تجزئة", /مجاني|منحة|تجزئة|bonus share|stock split|split/i],
  ["نتايج أعمال", /نتائج|نتايج|القوائم المالية|أرباح (?:الربع|النصف|العام|الفترة)|صافي (?:ربح|أرباح)|results|earnings|net profit/i],
  ["جمعية عمومية", /جمعية|الجمعية العامة|AGM|EGM|general assembly/i],
  ["زيادة/تخفيض رأس المال", /رأس ?المال|capital increase|rights issue|اكتتاب/i],
  ["استحواذ/عرض شراء", /استحواذ|عرض شراء|acquisition|tender offer|merger|اندماج/i],
];
export function eventType(title) {
  for (const [name, re] of EVENT_TYPES) if (re.test(title)) return name;
  return null;
}
export async function fetchEvents(doc, arName = "") {
  const items = await fetchNews("stock", doc, 40, arName);
  return items.map((x) => ({ ...x, type: eventType(x.title) })).filter((x) => x.type).slice(0, 12);
}
