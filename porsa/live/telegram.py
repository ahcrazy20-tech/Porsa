"""Daily Telegram report. The bot token and chat id come from GitHub secrets
(TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID). Without them nothing is sent and
the job still succeeds.

The message is in Egyptian Arabic for AHMED; the code stays in English."""
from __future__ import annotations

import html
import logging

import requests

from .. import config

log = logging.getLogger(__name__)
API = "https://api.telegram.org/bot{token}/{method}"
MAX_LEN = 4000            # Telegram limit is 4096 characters

REASONS = {"stop": "ضرب الوقف", "time": "خلص 120 يوم", "exit_signal": "إشارة خروج"}


def _n(x, nd=2) -> str:
    return "-" if x is None else f"{x:,.{nd}f}"


def _pct(x) -> str:
    return "-" if x is None else f"{x:+.1f}%"


def format_report(out: dict) -> str:
    e = html.escape
    pp = out["paper"]
    sm = pp["summary"]
    lines = [f"📊 <b>Porsa</b> — إقفال {out['data_date']}", ""]

    today = out["today"]
    if not today["days_played"] and today["notes"] != ["paper portfolio started"]:
        lines += ["⚠️ مفيش بيانات جديدة النهارده (إجازة أو مصدر البيانات واقف).", ""]

    lines.append("<b>المحفظة الورقية</b>")
    lines.append(f"القيمة: {_n(pp['equity'], 0)} ج ({_pct(sm['return_pct'])} من {pp['start_date']})"
                 + (f" | EGX30: {_pct(sm['egx30_return_pct'])}" if sm.get("egx30_return_pct") is not None else ""))
    lines.append(f"كاش (في صندوق نقدي {_n(out['cash_rate_pct'], 1)}%): {_n(pp['cash'], 0)} ج"
                 f" | صفقات مقفولة: {sm['trades']}")

    if today["sold"]:
        lines += ["", "<b>اتباع النهارده (على الفتح أو الوقف)</b>"]
        lines += [f"• {e(t['symbol'])}: {_pct(t['ret_pct'])} ({REASONS.get(t['reason'], t['reason'])})"
                  for t in today["sold"]]
    if today["bought"]:
        lines += ["", "<b>اتشرى النهارده على الفتح</b>", "• " + "، ".join(map(e, today["bought"]))]
    for s in today["skipped"]:
        lines.append(f"• اتساب {e(s['symbol'])}: {e(s['why'])}")

    o = out["orders"]
    lines += ["", "<b>أوامر بكرة على الفتح</b>"]
    if not o["sell"] and not o["buy"]:
        lines.append("مفيش.")
    for s in o["sell"]:
        lines.append(f"🔴 بيع {e(s['symbol'])} ({REASONS.get(s['reason'], s['reason'])})")
    for b in o["buy"]:
        tag = " (احتياطي لو واحد اتساب)" if b["backup"] else ""
        lines.append(f"🟢 شراء {e(b['symbol'])}{tag}: متشتريش فوق {_n(b['max_entry'], 3)}، "
                     f"الوقف حوالي {_n(b['est_stop'], 3)}")
    if o["buy"]:
        lines.append(f"الأماكن الفاضية: {o['free_slots']} من {out['strategy']['rules']['slots']}")

    if pp["positions"]:
        lines += ["", "<b>المراكز المفتوحة</b> (الوقف = بيع لو السعر نزل تحته)"]
        for ps in pp["positions"]:
            lines.append(f"• {e(ps['symbol'])}: دخول {_n(ps['entry'], 3)} | آخر {_n(ps['last_close'], 3)} | "
                         f"{_pct(ps['unrealized_pct'])} | وقف {_n(ps['stop'], 3)} | يوم {ps['days_held']}")
    for note in today["notes"]:
        if note != "paper portfolio started":
            lines.append(f"ℹ️ {e(note)}")
        else:
            lines += ["", "🚀 بدأنا المحفظة الورقية النهارده. أول شراء بكرة لو فيه إشارات."]

    lines += _g6_lines(out.get("g6"), out.get("cash_rate_pct"))

    st = out["strategy"]["stats"]
    if st.get("trades"):
        lines += ["", f"<i>تاريخيًا ({st['trades']} صفقة): نسبة نجاح {_n(st['win_rate_pct'], 0)}%، "
                      f"متوسط الصفقة {_pct(st['avg_ret_pct'])} بعد التكاليف. "
                      f"احتمالات مش وعود.</i>"]
    msg = "\n".join(lines)
    return msg if len(msg) <= MAX_LEN else msg[:MAX_LEN - 20] + "\n… (الباقي في التطبيق)"


G6_REASONS = {"stop": "قفل تحت الوقف", "time": "خلص 250 يوم", "exit_signal": "قفل تحت متوسط 100"}


def _g6_lines(g: dict | None, cash_rate) -> list[str]:
    """Second paper portfolio (G6, fills at the close)."""
    if not g:
        return []
    e = html.escape
    pp, sm, today, o = g["paper"], g["paper"]["summary"], g["today"], g["orders"]
    lines = ["", "━━━━━━━━━━", "<b>محفظة G6 الورقية</b> (التنفيذ على الإقفال)"]
    if today["notes"] == ["paper portfolio started"]:
        lines.append("🚀 بدأت النهارده بـ 100,000 ج. أول شراء بكرة قرب الإقفال لو فيه إشارات.")
    lines.append(f"القيمة: {_n(pp['equity'], 0)} ج ({_pct(sm['return_pct'])} من {pp['start_date']})"
                 + (f" | EGX30: {_pct(sm['egx30_return_pct'])}" if sm.get("egx30_return_pct") is not None else ""))
    for t in today["sold"]:
        lines.append(f"• اتباع {e(t['symbol'])}: {_pct(t['ret_pct'])} ({G6_REASONS.get(t['reason'], t['reason'])})")
    if today["bought"]:
        lines.append("• اتشرى على الإقفال: " + "، ".join(map(e, today["bought"])))
    for x in today["skipped"]:
        lines.append(f"• اتساب {e(x['symbol'])}: {e(x['why'])}")
    lines.append("<b>أوامر بكرة قرب الإقفال</b> (آخر نص ساعة)")
    if not o["sell"] and not o["buy"]:
        lines.append("مفيش.")
    for x in o["sell"]:
        lines.append(f"🔴 بيع {e(x['symbol'])} ({G6_REASONS.get(x['reason'], x['reason'])})")
    for b in o["buy"]:
        tag = " (احتياطي)" if b["backup"] else ""
        lines.append(f"🟢 شراء {e(b['symbol'])}{tag}: متشتريش فوق {_n(b['max_entry'], 3)}، الوقف حوالي {_n(b['est_stop'], 3)}")
    for ps in pp["positions"]:
        lines.append(f"• {e(ps['symbol'])}: دخول {_n(ps['entry'], 3)} | آخر {_n(ps['last_close'], 3)} | "
                     f"{_pct(ps['unrealized_pct'])} | وقف {_n(ps['stop'], 3)} | يوم {ps['days_held']}")
    return lines


def send(text: str, token: str | None = None, chat_id: str | None = None) -> bool:
    token = token or config.TELEGRAM_BOT_TOKEN
    chat_id = chat_id or config.TELEGRAM_CHAT_ID
    if not token or not chat_id:
        print("Telegram: TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set, message not sent.")
        return False
    r = requests.post(API.format(token=token, method="sendMessage"), timeout=30,
                      data={"chat_id": chat_id, "text": text, "parse_mode": "HTML",
                            "disable_web_page_preview": "true"})
    if not r.ok:
        print(f"Telegram error {r.status_code}: {r.text[:300]}")
        return False
    print("Telegram: report sent.")
    return True


def find_chat_ids(token: str | None = None) -> list[tuple[str, str]]:
    """Chats that wrote to the bot recently (send /start to the bot first)."""
    token = token or config.TELEGRAM_BOT_TOKEN
    if not token:
        return []
    r = requests.get(API.format(token=token, method="getUpdates"), timeout=30)
    r.raise_for_status()
    seen = {}
    for u in r.json().get("result", []):
        chat = (u.get("message") or u.get("my_chat_member") or {}).get("chat") or {}
        if "id" in chat:
            seen[str(chat["id"])] = chat.get("first_name") or chat.get("title") or ""
    return list(seen.items())
