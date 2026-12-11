import { test } from "node:test";
import assert from "node:assert/strict";
import { parseRss, newsQueries } from "../../docs/js/news.js";

const xml = `<?xml version="1.0"?><rss><channel><title>x</title>
<item><title>أرباح البنك التجاري الدولي ترتفع - مصراوي</title><link>https://news.google.com/rss/articles/abc?oc=5</link>
<pubDate>Tue, 08 Dec 2026 10:00:00 GMT</pubDate><source url="https://masrawy.com">مصراوي</source></item>
<item><title><![CDATA[CIB &amp; Fawry deal]]></title><link>https://news.google.com/rss/articles/def</link>
<pubDate>Mon, 30 Nov 2026 08:00:00 GMT</pubDate><source url="https://x.com">Enterprise</source></item>
<item><title>bad link</title><link>javascript:alert(1)</link></item>
</channel></rss>`;

test("parseRss reads items, strips source suffix, drops non-https links", () => {
  const r = parseRss(xml);
  assert.equal(r.length, 2);
  assert.equal(r[0].title, "أرباح البنك التجاري الدولي ترتفع");
  assert.equal(r[0].source, "مصراوي");
  assert.equal(r[0].date, "2026-12-08");
  assert.equal(r[1].title, "CIB & Fawry deal");
});

test("newsQueries uses the company name and symbol", () => {
  const q = newsQueries("stock", { symbol: "COMI", name: "Commercial International Bank (Egypt) S.A.E" });
  assert.equal(q.length, 2);
  assert.match(q[0].q, /COMI/);
  assert.match(q[0].q, /Commercial International Bank/);
  assert.equal(newsQueries("gold", {}).length, 2);
});
