"""Signals (owner, 31 Dec 2026: "signal only, what to buy and sell ... trade or skip, lot, option contracts ... I choose which I show the specific user"): what to do now for the three option strategies, and nothing else.

It decides nothing: the calls are tradecall.py's, the open trades are the practice bots' own records. An admin sees every strategy, with what the call would be now. A user sees only the strategies the
admin ticked for him on the Users page (users.signals), at his own capital, and only the orders: no rules, no checks, no reasons, no backtest, no preview of a call that is not final. The server cuts all
of that out here, so nothing hidden is ever sent. Nothing here places an order.

One item:
  phase  "wait"  a call is coming · "call"  TRADE or SKIP, from 2 minutes before the entry until 7 minutes after · "open"  a trade is running · "close"  buy it back now
"""
import asyncio
import time
from datetime import date, datetime

from core import db

KEYS = ("solo", "picks", "fly")
NAMES = {"solo": "One Trade Plan", "picks": "Option Picks", "fly": "Saturday Fly"}
CAP = (100.0, 1_000_000.0)
CLOSE_BEFORE, CLOSE_SHOW, FRESH = 120, 600, 3.0       # the close is announced 2 minutes ahead and stays for 10 minutes
_CACHE = {"at": 0.0, "v": None}
_LOCK = asyncio.Lock()


def clean(keys):
    return [k for k in KEYS if k in (keys or [])]


def mine(user):
    """(strategies, capital or None) of an account. An admin sees all, at the sizes of the pages."""
    if (user or {}).get("role") == "admin":
        return list(KEYS), None
    s = (user or {}).get("signals") or {}
    return clean(s.get("keys")), float(s.get("capital") or 4000.0)


def scale(lots, share, side="SELL"):
    n = int((lots or 0) * share + 1e-9)
    return max(1, n) if side == "BUY" and lots else n


def _leg(side, typ, k, lots, price=None):
    return {"side": side, "type": "put" if str(typ).upper().startswith("P") else "call", "k": k, "lots": int(lots or 0), "price": price}


# ---------------------------------------------------------------- open trades
def running(key, d, now_ts):
    """A practice trade that is open, or was bought back in the last minutes, as {phase, legs, close_ts, ...}; None when there is nothing to say. Pure."""
    import closing as cb
    import mtplan as mp
    import solo
    r = d.get("rule") or {}
    if key == "solo":
        if not d.get("legs"):
            return None
        q = lambda x: int(round((x or 0) / solo.LOT))
        legs = [_leg("BUY", w["type"], w["k"], q(w.get("qty"))) for w in d.get("wings") or []] + [_leg("SELL", l[2], l[1], q(d.get("qty"))) for l in d["legs"]]
        end, hold, cap, expiry, since = solo.end_ts(d), bool(d.get("hold")), (d.get("settings") or {}).get("capital"), d["expiry"], r.get("entry_ts")
    elif key == "fly":
        if not d.get("legs"):
            return None
        legs = sorted([_leg("SELL" if l[0] < 0 else "BUY", l[3], l[2], d.get("lots")) for l in d["legs"]], key=lambda x: x["side"] != "BUY")
        expiry = d["expiry"]
        end, hold, cap, since = d.get("close") or mp.expiry_ts(date.fromisoformat(expiry)), not d.get("close"), (d.get("settings") or {}).get("capital"), r.get("entry_ts")
    else:
        s, w, z, expiry = d.get("signal") or {}, d.get("wings"), d.get("sold"), d["day"]
        if not w or d.get("settle") is not None:
            return None
        T = cb.times(date.fromisoformat(expiry))
        legs = [_leg("BUY", "P", w["put"]["k"], s.get("lots")), _leg("BUY", "C", w["call"]["k"], s.get("lots"))] + ([_leg("SELL", "P", z["put"]["k"], s.get("lots")), _leg("SELL", "C", z["call"]["k"], s.get("lots"))] if z else [])
        end, hold, cap, since = T["settle"], True, s.get("capital"), T["sell"]
    out = {"legs": legs, "capital": cap, "expiry": expiry, "since_ts": since, "end_ts": end, "hold": hold}
    if d.get("status") == "closed":
        x = r.get("exit_ts")
        return {**out, "phase": "close", "end_ts": x} if not hold and x and 0 <= now_ts - x < CLOSE_SHOW and "Settle" not in str(r.get("exit")) else None
    if d.get("status") != "open" and key != "picks" or now_ts >= mp.expiry_ts(date.fromisoformat(expiry)):
        return None
    return {**out, "phase": "close" if not hold and now_ts >= end - CLOSE_BEFORE else "open"}


async def _open(now_ts):
    import closing as cb
    import satpaper as sp
    import solo
    today, out = datetime.fromtimestamp(now_ts, cb.IST).date().isoformat(), {}
    for key, coll, q in (("solo", solo.COLL, {"expiry": {"$gte": today}}), ("picks", cb.COLL, {"_id": today}), ("fly", sp.COLL, {"expiry": {"$gte": today}})):
        got = [x for x in [running(key, d, now_ts) async for d in db[coll].find(q)] if x]
        out[key] = min(got, key=lambda x: x["phase"] != "close") if got else None
    return out


# ---------------------------------------------------------------- the page
def item(key, call, run, now_ts, admin, capital=None):
    """One strategy as the page shows it, cut down to what this account may see. Pure."""
    out = {"key": key, "name": NAMES[key], "phase": "wait", "action": None, "legs": [], "lots": 0, "expiry": None}
    if call:
        out.update(ts=call["ts"], clock=call["clock"], call_ts=call["ts"] - 120)
        loud = call["stage"] in ("call", "now")
        share = capital / call["capital"] if capital and call.get("capital") else 1.0
        if loud:
            out["phase"] = "call"
        if loud or admin:
            out["action"], out["stop"] = call.get("action"), bool(call.get("stop"))
            if call.get("action") == "TRADE" or (admin and not loud and call.get("action") is None):
                out["legs"] = [{**l, "lots": scale(l["lots"], share, l["side"])} for l in call.get("legs") or []]
                out["lots"] = next((l["lots"] for l in out["legs"] if l["side"] == "SELL"), 0)
                out["leverage"] = call.get("delta_leverage")
            if loud and out["action"] is None:
                out["note"] = "Reading the prices. Wait for TRADE or SKIP"
            if loud and out["action"] == "TRADE" and not out["lots"]:      # his capital does not buy one lot
                out.update(action="SKIP", legs=[], note="Your capital does not buy one lot")
            if out["stop"]:
                out["note"] = "Do not sell. Keep the two options you bought, they settle by themselves at 17:30"
        if loud and key == "picks" and out["action"] == "TRADE":
            out["buy_at"], out["sell_at"] = "17:02", "17:03"
        elif out["action"] == "TRADE":
            out["buy_at"] = out["sell_at"] = call["clock"]
        if admin:
            out.update(trade=call.get("trade"), why=call.get("why"))
        out["capital"] = capital or call.get("capital")
        exp = call.get("day_iso")
        if exp:
            out["expiry"] = exp
    if run:
        share = capital / run["capital"] if capital and run.get("capital") else 1.0
        legs = [{**l, "lots": scale(l["lots"], share, l["side"])} for l in run["legs"]]
        if not capital or any(l["lots"] for l in legs if l["side"] == "SELL") or not any(l["side"] == "SELL" for l in legs):
            out["open"] = {**{k: run[k] for k in ("phase", "expiry", "since_ts", "end_ts", "hold")}, "legs": legs}
    return out


def _expiry(key, c):
    """The day the options of a coming call expire: tonight's strangle expires tomorrow, the others the same day, the Fly on Saturday."""
    from datetime import timedelta

    import tradecall as tc
    d = datetime.fromtimestamp(c["ts"], tc.IST)
    return (d.date() + timedelta(days=1 if d.hour >= 18 else 0)).isoformat()


async def view(user, now_ts=None):
    import tradecall
    keys, capital = mine(user)
    admin = (user or {}).get("role") == "admin"
    if not keys:
        return {"now": now_ts or time.time(), "items": [], "keys": [], "names": NAMES}
    async with _LOCK:
        t = now_ts or time.time()
        if now_ts or _CACHE["v"] is None or t - _CACHE["at"] > FRESH:
            c, runs = await asyncio.gather(tradecall.calls(t), _open(t))
            _CACHE.update(at=0.0 if now_ts else t, v=({x["key"]: {**x, "day_iso": _expiry(x["key"], x)} for x in c["calls"]}, runs, t))
        calls, runs, at = _CACHE["v"]
    items = [item(k, calls.get(k), runs.get(k), at, admin, capital) for k in keys]
    return {"now": now_ts or time.time(), "items": sorted(items, key=lambda x: x.get("ts") or 9e18), "keys": keys, "names": {k: NAMES[k] for k in keys}, "capital": capital, "admin": admin}
