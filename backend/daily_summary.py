"""The daily 8 PM IST recap (new content, owner's Settings page of 25 Dec 2026): what the strategies did today, what is open, the month, and anything that does
not work. Before, it listed the direction changes of the first signal model. Read only, from the Fund Manager's last reading."""
import time
from datetime import datetime, timedelta
from html import escape
from core import db, now_utc, iso, IST, APP_NAME
import alerts
import messaging


def _usd(v):
    return "$0.00" if not v else f"{'+' if v > 0 else '-'}${abs(v):,.2f}"


def _hm(ts):
    return datetime.fromtimestamp(ts, IST).strftime("%-d %b %H:%M")


def collect(fund, day, problems=()):
    """The recap of one IST day from the Fund Manager's data. Pure."""
    d0 = datetime(day.year, day.month, day.day, tzinfo=IST).timestamp()
    names = {s["key"]: s["name"] for s in fund.get("strategies") or []}
    L = [x for x in fund.get("ledger") or [] if x.get("decision") == "TAKEN"]
    closed = [x for x in L if x.get("status") == "CLOSED" and x.get("exit_t") and d0 <= x["exit_t"] < d0 + 86400]
    f = fund.get("fund") or {}
    return {"day": day.strftime("%-d %b %Y"), "closed": [{"name": names.get(x["strat"], x["strat"]), "at": x["exit_t"], "net": x.get("net") or 0.0} for x in sorted(closed, key=lambda x: x["exit_t"])],
            "net": round(sum(x.get("net") or 0.0 for x in closed), 2), "open": [{"name": names.get(x["strat"], x["strat"]), "since": x["entry_t"]} for x in L if x.get("status") == "OPEN"],
            "month": (f.get("month") or {}).get("net"), "value": f.get("value"), "next": [{"name": s["name"], "text": s["next"]} for s in fund.get("strategies") or [] if s.get("next")], "problems": list(problems)}


async def build():
    import datahealth
    import fundmgr
    rep = await datahealth.report(True)
    return collect(fundmgr.STATE.get("data") or {}, datetime.fromtimestamp(time.time(), IST).date(), rep["summary"]["problems"])


def render(d):
    closed = [f"{x['name']}, {_hm(x['at'])}: {_usd(x['net'])}" for x in d["closed"]]
    opened = [f"{x['name']}, since {_hm(x['since'])}" for x in d["open"]]
    nxt = [f"{x['name']}: {x['text']}" for x in d["next"]]
    parts = [(f"Closed today: {_usd(d['net'])}" if closed else "Closed today", closed or ["no trade"]), ("Open now", opened or ["nothing"]), ("Next", nxt or ["not known yet"]),
             ("Does everything work?", [f"Not working: {x}" for x in d["problems"]] or ["Yes"])]
    head = f"Practice fund ${d['value']:,.2f}, this month {_usd(d['month'] or 0)}" if d["value"] is not None else "The fund is being read"
    text = f"{APP_NAME}: daily recap {d['day']}\n{head}\n" + "\n".join(f"\n{h}\n" + "\n".join(f"- {x}" for x in xs) for h, xs in parts)
    html = (f"<table role='presentation' width='100%'><tr><td style='padding:24px;font-family:Arial,sans-serif;color:#111'><h2 style='margin:0 0 8px'>Daily recap, {escape(d['day'])}</h2><p><b>{escape(head)}</b></p>"
            + "".join(f"<h3 style='margin:16px 0 4px'>{escape(h)}</h3><ul style='margin:0'>" + "".join(f"<li>{escape(x)}</li>" for x in xs) + "</ul>" for h, xs in parts)
            + f"<p style='font-size:12px;color:#888'>Practice results at the fund's sizes, after fees. No real money. Sent by {escape(APP_NAME)}.</p></td></tr></table>")
    return text, html


async def send(run_id, scheduled=False):
    """Send the recap. Scheduled runs (the 20:00 IST timer or an external cron) only send while
    alert mode is ARMED with the daily-recap channel on; otherwise the recap is saved as a dry run.
    A manual "send now" from the admin is always allowed."""
    import alert_mode
    from channel_config import CFG
    if await db.daily_summaries.find_one({"_id": run_id}):
        return
    d = await build()
    text, html = render(d)
    res = {}
    if scheduled and not await alert_mode.channel_armed("daily_recap"):
        res = {"email": "dry run — not sent (alert mode OFF or daily recap switched off)", "telegram": "dry run — not sent"}
        await db.daily_summaries.insert_one({"_id": run_id, "at": iso(now_utc()), "day": d["day"], "result": res, "text": text, "dry_run": True})
        return
    for ch, fn in (("email", lambda: alerts.send_email(to=CFG["ALERT_EMAIL"], subject=f"{APP_NAME}: daily recap {d['day']}", html=html)),
                   ("telegram", lambda: messaging.send_telegram(text))):
        if ch == "telegram" and not messaging.telegram_configured():
            res[ch] = "not configured"
            continue
        if ch == "email" and not (CFG.get("ALERT_EMAIL") and alerts.email_provider()):
            res[ch] = "not configured"
            continue
        try:
            await fn()
            res[ch] = "sent"
        except Exception as e:
            res[ch] = f"failed: {str(e)[:160]}"
    await db.daily_summaries.insert_one({"_id": run_id, "at": iso(now_utc()), "day": d["day"], "result": res, "text": text})


RECAP_HOUR_IST = 20  # 8 PM IST


async def scheduler_loop():
    """Built-in daily timer (replaces the hosting platform's cron). Runs inside the backend, so it
    keeps working 24/7 on the server — your own PC can be off. Idempotent: one recap per IST day,
    and a missed run (server was down at 20:00) is sent when the server comes back the same evening."""
    import asyncio
    import logging
    log = logging.getLogger("daily_summary")
    while True:
        try:
            now = now_utc().astimezone(IST)
            import alert_mode
            if now.hour >= RECAP_HOUR_IST and (alert_mode.source_on("daily_recap") or await alert_mode.channel_armed("daily_recap")):   # the "Daily recap" switch in Settings; off since 21 Nov 2026
                await send(f"daily-{now.strftime('%Y-%m-%d')}", scheduled=True)
        except Exception:
            log.exception("daily recap failed")
        await asyncio.sleep(60)
