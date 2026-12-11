import { test } from "node:test";
import assert from "node:assert/strict";
import { parseRss, newsQueries, coreName, isRelevant, eventType } from "../../docs/js/news.js";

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

test("coreName strips legal suffixes and brackets", () => {
  assert.equal(coreName("Commercial International Bank - Egypt (CIB) S.A.E."), "Commercial International Bank");
  assert.equal(coreName("El Sewedy Electric Company"), "El Sewedy Electric");
  assert.equal(coreName("EFG Holding S.A.E."), "EFG Holding");
});

test("newsQueries use the names, never the bare ticker", () => {
  const doc = { symbol: "ADRI", name: "Arab Development & Real Estate Investment" };
  const q = newsQueries("stock", doc, "شركة العرب للتنمية والاستثمار العقاري");
  assert.equal(q.length, 3);
  assert.match(q[0].q, /"العرب للتنمية والاستثمار العقاري"/);
  assert.match(q[1].q, /site:mubasher\.info/);
  assert.match(q[2].q, /"Arab Development & Real Estate Investment"/);
  assert.ok(q.every((x) => !/\bADRI\b/.test(x.q)));
  assert.equal(newsQueries("gold", {}).length, 2);
});

test("isRelevant drops headlines that don't name the company", () => {
  const doc = { symbol: "ADRI", name: "Arab Development & Real Estate Investment" };
  const ar = "العرب للتنمية والاستثمار العقاري";
  assert.equal(isRelevant({ title: "Adri scores twice in league win" }, doc, ar), false);
  assert.equal(isRelevant({ title: "Ships stuck in Indonesia" }, doc, ar), false);
  assert.equal(isRelevant({ title: "سهم العرب للتنمية والاستثمار العقاري يرتفع 5%" }, doc, ar), true);
  assert.equal(isRelevant({ title: "ADRI shares jump on EGX" }, doc, ar), true);
  assert.equal(isRelevant({ title: "Arab Development & Real Estate Investment posts profit" }, doc, ar), true);
});

test("eventType finds corporate events in headlines", () => {
  assert.equal(eventType("البنك يوزع كوبون 2 جنيه للسهم"), "توزيعات");
  assert.equal(eventType("ارتفاع صافي أرباح الشركة 30% في 9 أشهر"), "نتايج أعمال");
  assert.equal(eventType("موعد انعقاد الجمعية العامة العادية"), "جمعية عمومية");
  assert.equal(eventType("CIB announces bonus shares"), "أسهم مجانية/تجزئة");
  assert.equal(eventType("السهم يرتفع 5%"), null);
});
