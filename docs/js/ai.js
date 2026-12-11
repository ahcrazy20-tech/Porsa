import { groqResearch } from "./groq.js";
// Optional AI helper. The user pastes his OWN key in Settings; it is stored only on this phone
// (localStorage) and sent only to the provider he picked. Nothing goes to GitHub.
const LS_AI = "porsa.ai";

export const PROVIDERS = {
  gemini: {
    name: "Google Gemini",
    note: "فيه استخدام مجاني بحدود يومية. الأسهل للبداية.",
    keyUrl: "https://aistudio.google.com/apikey",
    // 2.5 Flash: free tier AND free Google Search grounding (checked 2026-12). Newer Flash/Pro models need billing for search.
    defaultModel: "gemini-2.5-flash",
  },
  claude: {
    name: "Anthropic Claude",
    note: "أقوى في الشرح والتحليل، بس بفلوس (محتاج رصيد في الحساب).",
    keyUrl: "https://console.anthropic.com/settings/keys",
    defaultModel: "claude-opus-5-5",
  },
  openai: {
    name: "OpenAI (ChatGPT)",
    note: "بفلوس (محتاج رصيد). اختار الموديل من القائمة بعد ما تحط المفتاح.",
    keyUrl: "https://platform.openai.com/api-keys",
    defaultModel: "",
  },
};

export function loadAi() {
  try {
    return { provider: "gemini", keys: {}, models: {}, ...(JSON.parse(localStorage.getItem(LS_AI)) || {}) };
  } catch {
    return { provider: "gemini", keys: {}, models: {} };
  }
}
export function saveAi(cfg) {
  localStorage.setItem(LS_AI, JSON.stringify(cfg));
  localStorage.removeItem("porsa.ai.nogrnd");     // settings changed (new key, billing on…): try Google Search again
}
export function aiReady(cfg = loadAi()) { return !!cfg.keys?.[cfg.provider]; }
export const modelOf = (cfg, p = cfg.provider) => cfg.models?.[p] || PROVIDERS[p].defaultModel;

async function jsonOrThrow(r) {
  let j = null;
  try { j = await r.json(); } catch { /* not JSON */ }
  if (!r.ok) {
    const raw = j?.error?.message || j?.error?.type || j?.message || `HTTP ${r.status}`;
    const err = new Error(friendlyError(r.status, raw));
    err.status = r.status;
    err.raw = raw;
    throw err;
  }
  return j;
}

// Short Arabic explanation of a provider error (the raw English text is kept on err.raw).
export function friendlyError(status, raw = "") {
  const free0 = /limit:\s*0|free.?tier|FreeTier/i.test(raw);
  if (status === 401 || status === 403) return "المفتاح غلط أو ملوش صلاحية. راجعه في الإعدادات.";
  if (status === 429 && free0) return "الموديل ده (أو البحث في جوجل بيه) مش متاح في الباقة المجانية لمفتاحك.";
  if (status === 429 && /billing|credit|balance/i.test(raw) && !/quota/i.test(raw)) return "الحساب محتاج رصيد.";
  if (status === 429) return "عديت الحد المسموح للمفتاح ده دلوقتي. استنى دقيقة أو جرّب بكرة.";
  if (status === 404) return "اسم الموديل مش موجود لمفتاحك. اختار من القائمة في الإعدادات.";
  if (status === 400 && /credit|balance|billing/i.test(raw)) return "الحساب محتاج رصيد.";
  if (status >= 500) return "السيرفر بتاعهم مشغول. جرّب تاني بعد شوية.";
  return raw;
}

// Gemini: models to fall back to when the chosen one has no free quota.
// Google Search grounding is free only on some Flash models (checked 2026-12), so search tries these.
export const GEMINI_SEARCH_FALLBACKS = ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-flash-lite-latest"];
export const GEMINI_PLAIN_FALLBACKS = ["gemini-flash-latest", "gemini-flash-lite-latest", "gemini-2.5-flash-lite"];
// Errors where another model may still work (quota, unknown model, tool not supported).
const retryable = (e) => [400, 403, 404, 408, 429, 500, 502, 503, 504].includes(e?.status) && !/API key|API_KEY/i.test(e?.raw || "");

// Reject after ms with a "timeout" error (status 408), so callers move on to the next fallback.
export function withTimeout(promise, ms, what = "") {
  let t;
  const timer = new Promise((_, rej) => {
    t = setTimeout(() => {
      const e = new Error(`${what ? what + ": " : ""}خد وقت أكتر من ${Math.round(ms / 1000)} ثانية.`);
      e.status = 408; e.raw = `timeout ${ms}ms ${what}`;
      rej(e);
    }, ms);
  });
  return Promise.race([promise, timer]).finally(() => clearTimeout(t));
}

async function geminiGenerate(key, model, body, ms = 60000) {
  const ac = typeof AbortController !== "undefined" ? new AbortController() : null;
  const req = fetch(
    `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(model)}:generateContent`, {
      method: "POST",
      headers: { "content-type": "application/json", "x-goog-api-key": key },
      body: JSON.stringify(body),
      ...(ac ? { signal: ac.signal } : {}),
    }).then(jsonOrThrow);
  let j;
  try { j = await withTimeout(req, ms, `Gemini ${model}`); } catch (e) { ac?.abort(); throw e; }
  const c = j.candidates?.[0];
  const text = (c?.content?.parts || []).map((x) => x.text || "").join("").trim();
  if (!text) throw new Error(c?.finishReason ? `الموديل وقف من غير رد (${c.finishReason}).` : "مفيش رد.");
  return { c, text };
}

// Try each model in order; move on only for errors another model may not have. Throws the FIRST error.
export async function tryModels(models, fn) {
  let first = null;
  for (const m of [...new Set(models.filter(Boolean))]) {
    try { return { model: m, ...(await fn(m)) }; } catch (e) {
      first = first || e;
      if (!retryable(e)) throw e;
    }
  }
  throw first || new Error("مفيش موديل شغال.");
}

// List the models this key can use (to fill the dropdown in Settings).
export async function listModels(provider, key) {
  if (provider === "gemini") {
    const j = await jsonOrThrow(await fetch("https://generativelanguage.googleapis.com/v1beta/models?pageSize=200",
      { headers: { "x-goog-api-key": key } }));
    return (j.models || []).filter((m) => (m.supportedGenerationMethods || []).includes("generateContent"))
      .map((m) => m.name.replace(/^models\//, "")).filter((n) => /gemini/.test(n));
  }
  if (provider === "claude") {
    const j = await jsonOrThrow(await fetch("https://api.anthropic.com/v1/models?limit=100", {
      headers: { "x-api-key": key, "anthropic-version": "2023-06-01", "anthropic-dangerous-direct-browser-access": "true" } }));
    return (j.data || []).map((m) => m.id);
  }
  const j = await jsonOrThrow(await fetch("https://api.openai.com/v1/models", { headers: { Authorization: `Bearer ${key}` } }));
  return (j.data || []).filter((m) => /^(gpt|o\d|chatgpt)/.test(m.id))
    .sort((a, b) => (b.created || 0) - (a.created || 0)).map((m) => m.id);
}

// Ask the chosen provider. messages = [{role: "user"|"assistant", text}]. Returns the reply text.
export async function askAi(system, messages, cfg = loadAi()) {
  const p = cfg.provider, key = cfg.keys?.[p];
  if (!key) throw new Error("حط مفتاح الـ AI في الإعدادات الأول.");
  let model = modelOf(cfg);
  if (p === "gemini") {
    const body = {
      systemInstruction: { parts: [{ text: system }] },
      contents: messages.map((m) => ({ role: m.role === "assistant" ? "model" : "user", parts: [{ text: m.text }] })),
    };
    const r = await tryModels([model, ...GEMINI_PLAIN_FALLBACKS], (m) => geminiGenerate(key, m, body));
    return r.model === model ? r.text : `${r.text}\n\n(الرد ده من ${r.model} لأن ${model} مش متاح لمفتاحك دلوقتي.)`;
  }
  if (p === "claude") {
    // Newer models can decline a request; "fallbacks: default" lets the API retry it on another model.
    const fb = /^claude-(fable-5-[12]|opus-5|sonnet-5-5)/.test(model);
    const j = await jsonOrThrow(await fetch("https://api.anthropic.com/v1/messages", {
      method: "POST",
      headers: {
        "content-type": "application/json", "x-api-key": key, "anthropic-version": "2023-06-01",
        "anthropic-dangerous-direct-browser-access": "true",
        ...(fb ? { "anthropic-beta": "server-side-fallback-2026-07-01" } : {}),
      },
      body: JSON.stringify({
        model, max_tokens: 16000, system,
        messages: messages.map((m) => ({ role: m.role, content: m.text })),
        ...(fb ? { fallbacks: "default" } : {}),
      }),
    }));
    if (j.stop_reason === "refusal") throw new Error("Claude رفض يرد على السؤال ده.");
    const text = (j.content || []).filter((b) => b.type === "text").map((b) => b.text).join("").trim();
    if (!text) throw new Error("مفيش رد.");
    return text;
  }
  // OpenAI
  if (!model) {
    model = (await listModels("openai", key))[0];
    if (!model) throw new Error("مقدرتش ألاقي موديل. اختار واحد من الإعدادات.");
  }
  const j = await jsonOrThrow(await fetch("https://api.openai.com/v1/chat/completions", {
    method: "POST",
    headers: { "content-type": "application/json", Authorization: `Bearer ${key}` },
    body: JSON.stringify({
      model,
      messages: [{ role: "system", content: system }, ...messages.map((m) => ({ role: m.role, content: m.text }))],
    }),
  }));
  const text = j.choices?.[0]?.message?.content?.trim();
  if (!text) throw new Error("مفيش رد.");
  return text;
}

// Independent view with web search. Returns {text, sources: [{title, url}], searchHtml}.
// Gemini: Google Search grounding. Claude: the web_search server tool. OpenAI: not supported here.
export const canSearch = (cfg = loadAi()) => aiReady(cfg) && cfg.provider !== "openai";

// Remember for today that this Gemini key can't use free Google Search, so we don't waste quota retrying.
const NOGRND = "porsa.ai.nogrnd";
const today = () => new Date().toISOString().slice(0, 10);
function groundingBlocked(key) {
  try { const v = JSON.parse(localStorage.getItem(NOGRND)); return v?.day === today() && v?.k === key.slice(-6) ? v : null; }
  catch { return null; }
}
function markGroundingBlocked(key, err) {
  try { localStorage.setItem(NOGRND, JSON.stringify({ day: today(), k: key.slice(-6), err })); } catch { /* ignore */ }
}

// Settings check: can this Gemini key use Google Search? Returns {ok, model, err}.
export async function testGeminiSearch(cfg = loadAi()) {
  const key = cfg.keys?.gemini, model = modelOf(cfg, "gemini");
  try {
    const r = await geminiGenerate(key, model, {
      contents: [{ role: "user", parts: [{ text: "Search the web: what is the latest EGX30 index close? One short line." }] }],
      tools: [{ google_search: {} }],
    });
    const n = (r.c.groundingMetadata?.groundingChunks || []).length;
    return { ok: n > 0, model, err: n ? "" : "الموديل رد من غير ما يبحث." };
  } catch (e) {
    return { ok: false, model, err: `${e.status || ""} ${(e.raw || e.message || "").slice(0, 220)}`.trim() };
  }
}

// getNews: optional async () => [{title, url, source, date}] used when the provider can't search itself.
export async function askAiWithSearch(system, question, cfg = loadAi(), getNews = null, onStep = () => {}) {
  const p = cfg.provider, key = cfg.keys?.[p];
  if (!key) throw new Error("حط مفتاح الـ AI في الإعدادات الأول.");
  const model = modelOf(cfg);
  if (p === "gemini") {
    const base = { systemInstruction: { parts: [{ text: system }] }, contents: [{ role: "user", parts: [{ text: question }] }] };
    let searchErr = groundingBlocked(key)?.err || "";
    if (!searchErr) {
      try {
        onStep("بيجرّب بحث جوجل جوه Gemini…");
        const r = await tryModels([model, "gemini-2.5-flash"],
          (m) => geminiGenerate(key, m, { ...base, tools: [{ google_search: {} }] }, 45000));
        const gm = r.c.groundingMetadata || {};
        const sources = (gm.groundingChunks || []).map((g) => g.web).filter(Boolean)
          .map((w) => ({ title: w.title || w.uri, url: w.uri }));
        return { text: r.text, sources: dedupe(sources), searchHtml: gm.searchEntryPoint?.renderedContent || "", model: r.model, via: "google" };
      } catch (e) {
        if (!retryable(e)) throw e;
        searchErr = `${e.status || ""} ${(e.raw || e.message || "").slice(0, 160)}`.trim();
        markGroundingBlocked(key, searchErr);
      }
    }
    // Plan B: Groq searches the web (if the user added a free Groq key) and Gemini analyzes its notes.
    let groqErr = "";
    if (cfg.keys?.groq) {
      try {
        onStep("Groq بيدوّر في النت… (لحد دقيقة)");
        const g = await withTimeout(groqResearch(cfg.keys.groq, question.split("\n\nقراءة البرنامج")[0]), 60000, "Groq");
        onStep("Gemini بيحلل اللي Groq لقاه…");
        const sys = system + "\n\nالبحث اتعمل بأداة تانية (Groq) ورجّع ملاحظات البحث دي بمصادرها. حللها بعقلك: أنهي معلومة مهمة " +
          "وتأثيرها إيه، واربطها ببعض. متخترعش معلومات مش موجودة فيها، ولو استخدمت معلومات عامة قول ده.";
        const plainG = { systemInstruction: { parts: [{ text: sys }] },
          contents: [{ role: "user", parts: [{ text: `${question}\n\nملاحظات البحث (من ${g.model}):\n${g.notes}` }] }] };
        const r = await tryModels([model, ...GEMINI_PLAIN_FALLBACKS], (m) => geminiGenerate(key, m, plainG));
        return { text: r.text, sources: g.sources, searchHtml: "", model: `${r.model} + ${g.model}`, via: "groq", searchErr };
      } catch (e) {
        groqErr = `${e.status || ""} ${(e.raw || e.message || "").slice(0, 160)}`.trim();
      }
    }
    // Plan C: we fetch the headlines ourselves (Android app) and the model analyzes them.
    let news = [], newsErr = groqErr ? `Groq: ${groqErr}` : "";
    if (getNews) {
      onStep("بيجيب الأخبار من Google News…");
      try { news = await withTimeout(getNews(), 30000, "News"); } catch (e) { newsErr = [newsErr, e.message || String(e)].filter(Boolean).join(" | "); }
    }
    const note = news.length
      ? "\n\nالبحث جوه الموديل مش متاح، فالتطبيق جاب لك عناوين الأخبار دي من Google News (بالتاريخ والمصدر). " +
        "حللها بنفسك: أنهي خبر مهم وتأثيره إيه، ومتعتمدش على العنوان لوحده لو مش واضح. استشهد برقم الخبر [1], [2]. " +
        "ممكن تستخدم معلوماتك العامة عن الشركة والقطاع، بس قول إنها معلومات عامة ممكن تكون قديمة، ومتخترعش أرقام أو أخبار مش في القائمة."
      : "\n\nملاحظة: البحث في النت مش متاح دلوقتي. قول ده في أول سطر، " +
        "واتكلم من معلوماتك العامة بس، ومتخترعش أخبار أو أرقام أو تواريخ حديثة.";
    const q2 = news.length ? `${question}\n\nعناوين الأخبار:\n${news.map((x, i) =>
      `${i + 1}. [${x.date || "?"}] ${x.title} (${x.source || "?"})`).join("\n")}` : question;
    onStep(news.length ? `Gemini بيحلل ${news.length} خبر…` : "Gemini بيكتب رأيه من غير أخبار…");
    const plain = { systemInstruction: { parts: [{ text: system + note }] }, contents: [{ role: "user", parts: [{ text: q2 }] }] };
    const r = await tryModels([model, ...GEMINI_PLAIN_FALLBACKS], (m) => geminiGenerate(key, m, plain));
    return {
      text: r.text, searchHtml: "", model: r.model, searchErr, newsErr,
      sources: news.map((x) => ({ title: `${x.date ? x.date + " · " : ""}${x.title}${x.source ? " (" + x.source + ")" : ""}`, url: x.url })),
      via: news.length ? "news" : "none", noSearch: !news.length,
    };
  }
  if (p === "claude") {
    const fb = /^claude-(fable-5-[12]|opus-5|sonnet-5-5)/.test(model);
    const messages = [{ role: "user", content: question }];
    let j;
    for (let turn = 0; turn < 4; turn++) {          // pause_turn = the server paused a long search: continue it
      j = await withTimeout(fetch("https://api.anthropic.com/v1/messages", {
        method: "POST",
        headers: {
          "content-type": "application/json", "x-api-key": key, "anthropic-version": "2023-06-01",
          "anthropic-dangerous-direct-browser-access": "true",
          ...(fb ? { "anthropic-beta": "server-side-fallback-2026-07-01" } : {}),
        },
        body: JSON.stringify({
          model, max_tokens: 16000, system, messages,
          tools: [{ type: "web_search_20260318", name: "web_search", max_uses: 6 }],
          ...(fb ? { fallbacks: "default" } : {}),
        }),
      }).then(jsonOrThrow), 150000, "Claude");
      if (j.stop_reason !== "pause_turn") break;
      messages.push({ role: "assistant", content: j.content });
    }
    if (j.stop_reason === "refusal") throw new Error("Claude رفض يرد على السؤال ده.");
    const blocks = j.content || [];
    const text = blocks.filter((b) => b.type === "text").map((b) => b.text).join("").trim();
    if (!text) throw new Error("مفيش رد.");
    const sources = [];
    for (const b of blocks) {
      for (const ci of b.citations || []) if (ci.url) sources.push({ title: ci.title || ci.url, url: ci.url });
      if (b.type === "web_search_tool_result" && Array.isArray(b.content)) {
        for (const r of b.content) if (r.url) sources.push({ title: r.title || r.url, url: r.url });
      }
    }
    return { text, sources: dedupe(sources).slice(0, 12), searchHtml: "", model: j.model || model };
  }
  throw new Error("البحث في النت شغال مع Gemini أو Claude بس. غيّر المزوّد من الإعدادات.");
}

function dedupe(list) {
  const seen = new Set();
  return list.filter((x) => x.url && /^https:\/\//.test(x.url) && !seen.has(x.url) && seen.add(x.url));
}

// Tiny, safe markdown: escape everything, then bold, headings and bullets.
export function mdLite(s) {
  const e = String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const lines = e.split(/\r?\n/);
  let html = "", inList = false;
  for (let ln of lines) {
    ln = ln.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`([^`]+)`/g, "<code>$1</code>");
    const li = ln.match(/^\s*(?:[-*•]|\d+[.)])\s+(.*)$/);
    if (li) { if (!inList) { html += "<ul>"; inList = true; } html += `<li>${li[1]}</li>`; continue; }
    if (inList) { html += "</ul>"; inList = false; }
    const h = ln.match(/^\s*#{1,4}\s+(.*)$/);
    if (h) html += `<h4>${h[1]}</h4>`;
    else if (ln.trim()) html += `<p>${ln}</p>`;
  }
  if (inList) html += "</ul>";
  return html;
}
