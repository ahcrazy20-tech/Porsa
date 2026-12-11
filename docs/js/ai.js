// Optional AI helper. The user pastes his OWN key in Settings; it is stored only on this phone
// (localStorage) and sent only to the provider he picked. Nothing goes to GitHub.
const LS_AI = "porsa.ai";

export const PROVIDERS = {
  gemini: {
    name: "Google Gemini",
    note: "فيه استخدام مجاني بحدود يومية. الأسهل للبداية.",
    keyUrl: "https://aistudio.google.com/apikey",
    defaultModel: "gemini-flash-latest",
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
export function saveAi(cfg) { localStorage.setItem(LS_AI, JSON.stringify(cfg)); }
export function aiReady(cfg = loadAi()) { return !!cfg.keys?.[cfg.provider]; }
export const modelOf = (cfg, p = cfg.provider) => cfg.models?.[p] || PROVIDERS[p].defaultModel;

async function jsonOrThrow(r) {
  let j = null;
  try { j = await r.json(); } catch { /* not JSON */ }
  if (!r.ok) {
    const msg = j?.error?.message || j?.error?.type || j?.message || `HTTP ${r.status}`;
    const hint = r.status === 401 || r.status === 403 ? " (المفتاح غلط أو ملوش صلاحية)"
      : r.status === 429 ? " (عديت الحد المسموح. استنى شوية أو جرّب بكرة)"
      : r.status === 404 ? " (اسم الموديل غلط: اختار من القائمة في الإعدادات)" : "";
    throw new Error(msg + hint);
  }
  return j;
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
    const j = await jsonOrThrow(await fetch(
      `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(model)}:generateContent`, {
        method: "POST",
        headers: { "content-type": "application/json", "x-goog-api-key": key },
        body: JSON.stringify({
          systemInstruction: { parts: [{ text: system }] },
          contents: messages.map((m) => ({ role: m.role === "assistant" ? "model" : "user", parts: [{ text: m.text }] })),
        }),
      }));
    const c = j.candidates?.[0];
    const text = (c?.content?.parts || []).map((x) => x.text || "").join("").trim();
    if (!text) throw new Error(c?.finishReason ? `الموديل وقف من غير رد (${c.finishReason}).` : "مفيش رد.");
    return text;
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

export async function askAiWithSearch(system, question, cfg = loadAi()) {
  const p = cfg.provider, key = cfg.keys?.[p];
  if (!key) throw new Error("حط مفتاح الـ AI في الإعدادات الأول.");
  const model = modelOf(cfg);
  if (p === "gemini") {
    const j = await jsonOrThrow(await fetch(
      `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(model)}:generateContent`, {
        method: "POST",
        headers: { "content-type": "application/json", "x-goog-api-key": key },
        body: JSON.stringify({
          systemInstruction: { parts: [{ text: system }] },
          contents: [{ role: "user", parts: [{ text: question }] }],
          tools: [{ google_search: {} }],
        }),
      }));
    const c = j.candidates?.[0];
    const text = (c?.content?.parts || []).map((x) => x.text || "").join("").trim();
    if (!text) throw new Error(c?.finishReason ? `الموديل وقف من غير رد (${c.finishReason}).` : "مفيش رد.");
    const gm = c.groundingMetadata || {};
    const sources = (gm.groundingChunks || []).map((g) => g.web).filter(Boolean)
      .map((w) => ({ title: w.title || w.uri, url: w.uri }));
    return { text, sources: dedupe(sources), searchHtml: gm.searchEntryPoint?.renderedContent || "" };
  }
  if (p === "claude") {
    const fb = /^claude-(fable-5-[12]|opus-5|sonnet-5-5)/.test(model);
    const messages = [{ role: "user", content: question }];
    let j;
    for (let turn = 0; turn < 4; turn++) {          // pause_turn = the server paused a long search: continue it
      j = await jsonOrThrow(await fetch("https://api.anthropic.com/v1/messages", {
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
      }));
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
    return { text, sources: dedupe(sources).slice(0, 12), searchHtml: "" };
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
