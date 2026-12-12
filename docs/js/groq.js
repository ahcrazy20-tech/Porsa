// Optional Groq key (console.groq.com, keys start with gsk_) used ONLY to search the web.
// Groq's gpt-oss models have a built-in "browser_search" tool. The research notes it returns are then
// analyzed by the main AI (e.g. Gemini). The key lives only on this phone, like the other AI keys.
export const GROQ_SEARCH_MODELS = ["openai/gpt-oss-120b", "openai/gpt-oss-20b"];
const URL_ = "https://api.groq.com/openai/v1/chat/completions";

// In the Android app use native HTTP (no CORS questions); in the browser use fetch.
async function postJson(url, headers, body) {
  const http = globalThis.window?.Capacitor?.isNativePlatform?.() && globalThis.window?.Capacitor?.Plugins?.CapacitorHttp;
  if (http) {
    const r = await http.request({ url, method: "POST", headers: { "content-type": "application/json", ...headers },
      data: body, responseType: "json", connectTimeout: 15000, readTimeout: 55000 });
    const j = typeof r.data === "string" ? (() => { try { return JSON.parse(r.data); } catch { return null; } })() : r.data;
    return { status: r.status, j };
  }
  const r = await fetch(url, { method: "POST", headers: { "content-type": "application/json", ...headers }, body: JSON.stringify(body) });
  let j = null;
  try { j = await r.json(); } catch { /* not JSON */ }
  return { status: r.status, j };
}

function groqError(status, j) {
  const raw = j?.error?.message || `HTTP ${status}`;
  const e = new Error(status === 401 ? "مفتاح Groq غلط." : status === 429 ? "عديت حد Groq المجاني دلوقتي. استنى شوية." : `Groq: ${raw}`);
  e.status = status;
  e.raw = raw;
  return e;
}

// Pull every {title, url} out of the tool results, plus bare links in the text.
export function groqSources(msg) {
  const out = [];
  const walk = (x) => {
    if (!x || typeof x !== "object") return;
    if (Array.isArray(x)) return x.forEach(walk);
    if (typeof x.url === "string" && /^https:\/\//.test(x.url)) out.push({ title: x.title || x.url, url: x.url });
    Object.values(x).forEach(walk);
  };
  walk(msg?.executed_tools);
  for (const m of String(msg?.content || "").matchAll(/https:\/\/[^\s)\]】"'<>]+/g)) out.push({ title: m[0], url: m[0].replace(/[.,;]+$/, "") });
  const seen = new Set();
  return out.filter((s) => !seen.has(s.url) && seen.add(s.url)).slice(0, 15);
}

const RESEARCH_SYSTEM = `You are a research assistant. Search the web thoroughly (Arabic and English sources,
Egyptian finance sites such as Mubasher, Amwal Al Ghad, Alborsa News, Enterprise, Zawya, EGX disclosures).
Return ONLY research notes, no opinion: a numbered list of facts, each with its date and source name and URL.
Cover: latest news, official disclosures, financial results (period, revenue, profit, growth), dividends,
capital changes, analyst views, sector and macro facts that matter. Say clearly if you found little.`;

// Returns {notes, sources, model}. Throws on failure.
export async function groqResearch(key, question, system = RESEARCH_SYSTEM) {
  let first = null;
  for (const model of GROQ_SEARCH_MODELS) {
    const t0 = Date.now();
    const { status, j } = await postJson(URL_, { Authorization: `Bearer ${key}` }, {
      model, tools: [{ type: "browser_search" }], tool_choice: "required", reasoning_effort: "low",
      messages: [{ role: "system", content: system }, { role: "user", content: question }],
    });
    if (status === 200) {
      const msg = j?.choices?.[0]?.message || {};
      const notes = String(msg.content || "").replace(/【[^】]*】/g, "").trim();
      if (notes) return { notes, sources: groqSources(msg), model };
      first = first || groqError(200, { error: { message: "empty reply" } });
      continue;
    }
    const e = groqError(status, j);
    first = first || e;
    if (status === 401) break;            // bad key: other models won't help
    if (Date.now() - t0 > 20000) break;   // slow failure: don't make the user wait twice
  }
  throw first;
}

export async function testGroq(key) {
  try {
    const r = await groqResearch(key, "Search the web: what was the latest EGX30 close? One line.");
    return { ok: true, model: r.model, n: r.sources.length };
  } catch (e) {
    return { ok: false, err: `${e.status || ""} ${(e.raw || e.message).slice(0, 200)}`.trim() };
  }
}
