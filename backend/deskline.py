"""The desk line: one line of status under the top bar on every page (owner, 23 Dec 2026: "smart view, easy to operate").

What it says: the market type now, the next entries that will trade and when, what is open, and whether the data and the bots are healthy.
Light on purpose: it reads what the site already holds (the Dashboard's cached summary, the Strategy Board's timetable, the One Trade Plan's own
decision, Data Health's statuses). It asks Delta for nothing and decides nothing.

Users get the market type only: entry times, open trades and system names are the admin's (as on the pages themselves).
"""
import logging
import time
from datetime import datetime

import board
import datahealth
import home
import showing
import solo
from mtplan import IST

log = logging.getLogger("deskline")
TTL = 15                                    # seconds; the countdown itself runs in the browser
_CACHE = {"admin": (0.0, None), "user": (0.0, None)}
GOOD = ("OK", "PARTIAL", "ON DEMAND")


def upcoming(rows, now_ts, n=2):
    """The next `n` entries that will trade, soonest first. Pure, for the tests. rows: the board's timetable rows (state "run" = it trades)."""
    runs = sorted((x for x in rows if x.get("state") == "run" and x.get("ts", 0) > now_ts), key=lambda x: x["ts"])
    out = []
    for x in runs[:n]:
        out.append({"name": x["name"], "to": board.LINK.get(x["name"]), "ts": x["ts"], "time": x.get("time"), "day": x.get("day"), "what": x.get("trade")})
    return out


def open_now(cards):
    """Strategies with a paper trade open now, from the Dashboard's cards. Pure."""
    return [{"name": c["name"], "to": c["to"], "net": (c.get("today") or {}).get("net")} for c in cards or [] if str((c.get("today") or {}).get("status")).lower() == "open"]


def health(feeds, engines):
    """How many feeds and loops are healthy, and the names of those that are not. WAITING (not run yet after a restart) is neither good nor a problem."""
    rows = list(feeds or []) + list(engines or [])
    return {"ok": sum(1 for x in rows if x["status"] in GOOD), "total": len(rows), "problems": [x["name"] for x in rows if x["status"] in ("ERROR", "STALE")],
            "late": [x["name"] for x in rows if x["status"] in ("LATE", "ACCESS NEEDED")], "waiting": sum(1 for x in rows if x["status"] == "WAITING")}


async def line(admin, hidden=frozenset()):
    k = "admin" if admin else "user"
    at, val = _CACHE[k]
    if val and time.time() - at < TTL:
        return {**val, "server_ts": round(time.time(), 1)}
    h = await home.summary(admin, hidden)
    m = h.get("market") or {}
    out = {"market": {"type": m.get("type"), "chg30": m.get("chg30")}, "paper_only": True}
    if admin:
        now = datetime.now(IST)
        rows = board.coming(now, hours=72)
        try:
            rows = rows + (await solo.decision(now))["rows"]
        except Exception as e:                                   # the plan's decision needs the market type; without it the line still shows the rest
            log.warning("deskline: one trade plan: %s", e)
        try:
            hl = health(datahealth.feeds(True), datahealth.engines(await showing.hidden()))
        except Exception as e:
            log.warning("deskline: health: %s", e)
            hl = None
        out.update(next=upcoming(rows, now.timestamp()), open=open_now(h.get("cards")), health=hl)
    _CACHE[k] = (time.time(), out)
    return {**out, "server_ts": round(time.time(), 1)}
