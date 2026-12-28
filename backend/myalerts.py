"""What the owner wants to hear about: a switch per strategy, and the alerts of the strategies that had none (25 Dec 2026).

Until now only Flush Short, Auto-Trade and the two background strategies (Candle Runs, Elite 4 Edge) sent emails. The One Trade Plan, Option Picks and the
Saturday Fly, the ones the owner runs, sent nothing. This module reads their practice trades (the Fund Manager's own reader) once a minute and sends one message
when a trade opens and one when it closes; one when a price source or a bot has not worked for 10 minutes; and one when a new account waits for approval.

It only reads and writes messages: no strategy, trade or order is changed. Settings > Alerts > the master switch and its email channel still decide whether
anything is sent. Each message goes out once (its key is kept in alerts_log), and an event older than its window is never sent late.
"""
import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone

from core import APP_NAME, db, iso, now_utc

log = logging.getLogger("myalerts")
IST = timezone(timedelta(hours=5, minutes=30))
DOC = "alert_sources"
SOURCES = (                                        # key, name, what is sent, on by default
    ("solo", "One Trade Plan", "a trade opens or closes", True),
    ("optpicks", "Option Picks", "a trade opens or settles", True),
    ("fly", "Saturday Fly", "a trade opens or closes", True),
    ("closing", "Closing Bell", "the signal at 5:01 PM, and the result", True),
    ("sigcheck", "Signal check", "the price checks 2 minutes before an option trade opens", True),
    ("flush", "Flush Short", "a trade opens or closes", True),
    ("site", "Something stops working", "a price source or a bot has not worked for 10 minutes, the disk is nearly full, or no backup was made", True),
    ("accounts", "New account", "someone signs up and waits for your approval", True),
    ("runs", "Candle Runs", "background strategy: a trade opens or closes", True),
    ("elite", "Elite 4 Edge", "background strategy: a trade opens or closes", True),
)
KEYS = tuple(s[0] for s in SOURCES)
MINE = ("solo", "optpicks", "fly")
PAGE = {"solo": "/solo-plan", "optpicks": "/option-picks", "fly": "/saturday-sl2x?tab=paper", "closing": "/closing-bell", "site": "/data-health", "accounts": "/users"}
NAME = {k: n for k, n, _, _ in SOURCES}
OPEN_WINDOW, CLOSE_WINDOW = 1800, 3600             # seconds after the event in which it may still be sent
BAD_FOR, AGAIN = 600, 6 * 3600                     # a problem must last this long; the same one is sent again after six hours at the earliest
FEEDS = {"delta_ws", "delta_ticker", "delta_candles"}
_BAD = {}                                          # what does not work now: {key: since}


def clean(values):
    """Known switches only, as true or false; a missing one has its default. Pure."""
    v = values if isinstance(values, dict) else {}
    return {k: bool(v.get(k, d)) for k, _, _, d in SOURCES}


async def switches():
    return clean((await db.settings.find_one({"_id": DOC}) or {}).get("values"))


async def on(key):
    try:
        return (await switches()).get(key, True)
    except Exception:                              # the database is away: the rule from before this module, everything on
        return True


async def save(values, by):
    if not isinstance(values, dict) or set(values) - set(KEYS):
        raise ValueError("Unknown alert switch")
    if any(not isinstance(x, bool) for x in values.values()):
        raise ValueError("An alert switch is on or off")
    v = clean({**(await switches()), **values})
    await db.settings.update_one({"_id": DOC}, {"$set": {"values": v, "updated_at": iso(now_utc()), "updated_by": by}}, upsert=True)
    return v


async def public():
    v = await switches()
    return {"sources": [{"key": k, "name": n, "what": w, "on": v[k]} for k, n, w, _ in SOURCES]}


# ---------------------------------------------------------------- sending
def _html(subject, lines, link):
    from html import escape
    from channel_config import CFG
    app = CFG["FRONTEND_URL"].split(",")[0].rstrip("/")
    tr = "".join(f"<tr><td style='padding:4px 12px 4px 0;color:#555'>{escape(k)}</td><td style='padding:4px 0'><b>{escape(str(v))}</b></td></tr>" for k, v in lines)
    return (f"<table role='presentation' width='100%'><tr><td style='padding:24px;font-family:Arial,sans-serif;color:#111'><h2 style='margin:0 0 12px'>{escape(subject)}</h2>"
            f"<table role='presentation'>{tr}</table><p>Open the page: <a href='{escape(app + link)}'>{escape(app + link)}</a></p>"
            f"<p style='font-size:12px;color:#888'>Choose what you hear about in Settings, Alerts.</p></td></tr></table>")


async def send(key, source, subject, lines, link):
    """One message, once. By email and Telegram as the master switch and its channels allow, and to the phones that asked for it."""
    import alert_mode
    import alerts
    import messaging
    import webpush
    from channel_config import CFG
    if await db.alerts_log.find_one({"_id": key}, {"_id": 1}):
        return None
    e = {"_id": key, "at": iso(now_utc()), "signal_id": key, "channel": "email", "kind": source, "test": False, "subject": subject}
    mode, to = await alert_mode.get_mode(), CFG.get("ALERT_EMAIL")
    try:                                           # the key first: two passes at once can never send it twice
        await db.alerts_log.insert_one({**e, "result": "sending"})
    except Exception:
        return None
    text = " · ".join(f"{k}: {v}" for k, v in lines)
    if not mode["effective_armed"]:
        e["result"] = "not sent (alert mode is OFF)"
    else:
        if not mode["channels"].get("email"):
            e["result"] = "not sent (email channel switched off)"
        elif not to:
            e["result"] = "not sent (no email address saved)"
        else:
            try:
                e["provider_id"], e["result"] = await alerts.send_email(to=to, subject=f"{APP_NAME}: {subject}", html=_html(subject, lines, link)), "sent"
            except Exception as x:
                e["result"] = f"failed: {str(x)[:160]}"
        if mode["channels"].get("telegram") and messaging.telegram_configured():
            try:
                await messaging.send_telegram(f"{subject}\n{text}")
                e["telegram"] = "sent"
            except Exception as x:
                e["telegram"] = f"failed: {str(x)[:120]}"
        try:
            e["push"] = await webpush.send(subject, text, link, key)
        except Exception as x:
            e["push"] = str(x)[:120]
    await db.alerts_log.update_one({"_id": key}, {"$set": {k: v for k, v in e.items() if k != "_id"}})
    return e


# ---------------------------------------------------------------- what happened (pure)
def _hm(ts):
    return datetime.fromtimestamp(ts, IST).strftime("%-d %b %H:%M IST")


def _usd(v):
    return f"{'+' if v > 0 else '-' if v < 0 else ''}${abs(v):,.2f}"


def trade_events(trades, now_ts):
    """[(key, source, subject, lines)] for the trades of fundmgr.live_trades that opened or closed a short while ago."""
    out = []
    for t in trades:
        if t["strat"] not in MINE:                 # Flush Short and the background strategies send their own
            continue
        n = NAME[t["strat"]]
        if t["status"] == "OPEN" and 0 <= now_ts - t["entry_t"] < OPEN_WINDOW:
            lines = [("Trade", t["label"]), ("Opened", _hm(t["entry_t"]))] + ([("Closes by", _hm(t["close_t"]))] if t.get("close_t") else [])
            if t.get("orders"):                    # the target as two waiting buy orders, so nobody has to watch (owner, 25 Dec 2026)
                lines += [(f"Buy-back order, {o['what']}", f"${o['at']:,.1f} (sold at ${o['sold']:,.1f})") for o in t["orders"]]
                lines += [("How", f"Limit order, Reduce only. If your own sell price is different: your price / {round(1 / (1 - t['take']))}")]
            out.append((f"mine-open-{t['id']}", t["strat"], f"{n} opened (practice)", lines + [("Real money", "none: this is a practice trade")]))
        if t["status"] == "CLOSED" and t.get("exit_t") and 0 <= now_ts - t["exit_t"] < CLOSE_WINDOW and t.get("net") is not None:
            out.append((f"mine-close-{t['id']}", t["strat"], f"{n} closed: {_usd(t['net'])} (practice)",
                        [("Trade", t["label"]), ("Opened", _hm(t["entry_t"])), ("Closed", _hm(t["exit_t"])), ("Result after fees", _usd(t["net"]))]))
    return out


def lasting(bad_now, seen, now_ts):
    """Remembers since when each thing does not work (seen is changed) and returns the ones that lasted BAD_FOR seconds."""
    for k in [k for k in seen if k not in bad_now]:
        del seen[k]
    for k in bad_now:
        seen.setdefault(k, now_ts)
    return [k for k in bad_now if now_ts - seen[k] >= BAD_FOR]


async def problems():
    """{key: (name, text)} of what does not work now. News, calendar and macro sources are left out: they come back by themselves and no strategy waits for them."""
    import datahealth
    import showing
    import sysaudit
    out = {}
    for x in [f for f in datahealth.feeds(True) if f["key"] in FEEDS] + datahealth.engines(await showing.hidden()):
        if x["status"] in ("ERROR", "STALE"):
            out[x["key"]] = (x["name"], x.get("error") or "no update for " + ("a while" if x.get("age_sec") is None else f"{x['age_sec'] / 60:.0f} minutes"))
    disk = datahealth.server().get("disk_pct") or 0
    if disk >= 85:
        out["disk"] = ("Disk", f"{disk}% full")
    b = await sysaudit.backup_check()
    if b["status"] == "FAIL":
        out["backup"] = ("Database backup", b["detail"])
    return out


async def new_account(name, username):
    """Called when an account was asked for and waits for approval."""
    if await on("accounts"):
        await send(f"mine-account-{username}-{int(time.time() // 60)}", "accounts", "A new account waits for your approval", [("Name", name), ("Username", username)], PAGE["accounts"])


async def step(now_ts=None):
    import fundmgr
    now_ts = now_ts or time.time()
    sw, sent = await switches(), []
    want = tuple(k for k in MINE if sw[k])
    if want:
        for key, src, subject, lines in trade_events(await fundmgr.live_trades(now_ts - 4 * 86400, strats=want), now_ts):
            sent.append(await send(key, src, subject, lines, PAGE[src]))
    bad = await problems()
    for k in lasting(bad, _BAD, now_ts):
        if sw["site"]:
            sent.append(await send(f"mine-site-{k}-{int(now_ts // AGAIN)}", "site", f"{bad[k][0]} is not working", [("Problem", bad[k][1]), ("For", f"{(now_ts - _BAD[k]) / 60:.0f} minutes")], PAGE["site"]))
    return [x for x in sent if x]


async def loop():
    await asyncio.sleep(180)                       # after a restart the sources need a few minutes
    while True:
        try:
            await step()
        except Exception:
            log.exception("alerts pass failed")
        await asyncio.sleep(60)
