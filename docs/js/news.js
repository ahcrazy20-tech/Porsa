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

export function newsQueries(kind, doc) {
  if (kind === "gold") {
    return [
      { q: "سعر الذهب when:7d", hl: "ar", gl: "EG", ceid: "EG:ar" },
      { q: "gold price outlook when:7d", hl: "en-US", gl: "US", ceid: "US:en" },
    ];
  }
  const name = (doc.name || "").replace(/\b(S\.?A\.?E\.?|SAE|Co\.?|Company)\b/gi, "").trim();
  const q = name ? `"${name}" OR ${doc.symbol} when:60d` : `${doc.symbol} البورصة المصرية when:60d`;
  return [
    { q, hl: "ar", gl: "EG", ceid: "EG:ar" },
    { q: `${q} Egypt`, hl: "en-US", gl: "EG", ceid: "EG:en" },
  ];
}

const rssUrl = ({ q, hl, gl, ceid }) =>
  `https://news.google.com/rss/search?q=${encodeURIComponent(q)}&hl=${hl}&gl=${gl}&ceid=${encodeURIComponent(ceid)}`;

export const canFetchNews = () => !!globalThis.window?.Capacitor?.Plugins?.CapacitorHttp
  && !!globalThis.window?.Capacitor?.isNativePlatform?.();

// Returns up to `max` newest headlines (deduped by title). Throws only if every feed failed.
export async function fetchNews(kind, doc, max = 15) {
  const http = globalThis.window?.Capacitor?.Plugins?.CapacitorHttp;
  if (!canFetchNews()) return [];
  const out = [];
  let lastErr = null, okCount = 0;
  for (const qq of newsQueries(kind, doc)) {
    try {
      const r = await http.request({ url: rssUrl(qq), method: "GET", responseType: "text",
        headers: { "User-Agent": "Mozilla/5.0 (Android)" }, connectTimeout: 15000, readTimeout: 15000 });
      if (r.status !== 200) throw new Error(`HTTP ${r.status}`);
      out.push(...parseRss(typeof r.data === "string" ? r.data : ""));
      okCount++;
    } catch (e) { lastErr = e; }
  }
  if (!okCount && lastErr) throw lastErr;
  const seen = new Set();
  return out.filter((x) => { const k = x.title.toLowerCase(); return !seen.has(k) && seen.add(k); })
    .sort((a, b) => (b.date || "").localeCompare(a.date || "")).slice(0, max);
}

export function newsBlock(items) {
  return items.map((x, i) => `${i + 1}. [${x.date || "?"}] ${x.title} (${x.source || "?"})`).join("\n");
}
