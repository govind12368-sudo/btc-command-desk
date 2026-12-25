"""The Dashboard's charts (owner, 23 Dec 2026: "smart, advanced, showing charts"): every paper trade of the five strategies in one list, the open trades with
their profit graph at expiry, and the strategies' timeline. ADMIN ONLY: it shows entry times and strikes.

Read-only: it places nothing, decides nothing and changes no bot. The amounts are the ones the strategies' own pages show:
Option Picks at its page size (fixed), the others at the size each paper trade had. Built at most every 15 seconds (6 while a trade is open)."""
import asyncio
import logging
import time
from datetime import date, datetime

from core import db

log = logging.getLogger("homeviz")
TTL, TTL_OPEN = 15, 6
_CACHE = {"at": 0.0, "v": None}
_LOCK = asyncio.Lock()
KEYS = ("solo", "picks", "fly", "elite", "flush")


def payoff(legs, spot, fixed=0.0):
    """Profit at expiry, before fees, for option legs held to settlement. Pure, for the tests.
    legs: [{side: "SELL"/"BUY", type: "P"/"C", k, price, qty}] with price per BTC and qty in BTC; fixed: money already locked in (a leg that was stopped).
    The graph is straight between strikes, so its ends and the strikes are all the points it needs, and the break-even prices are exact."""
    if not legs or not spot:
        return None

    def at(s):
        v = fixed
        for x in legs:
            worth = max(0.0, x["k"] - s) if x["type"] == "P" else max(0.0, s - x["k"])
            v += (x["price"] - worth if x["side"] == "SELL" else worth - x["price"]) * x["qty"]
        return v
    ks = sorted({x["k"] for x in legs})
    credit = sum((1 if x["side"] == "SELL" else -1) * x["price"] for x in legs)
    # wide enough to show both sides: three times the premium around the strikes, at least 1.2% of BTC's price, and always BTC itself
    room = max(3 * abs(credit), 0.012 * spot)
    lo, hi = min(ks[0] - room, spot - 0.25 * room), max(ks[-1] + room, spot + 0.25 * room)
    xs = [lo, *ks, hi]
    pts = [(s, at(s)) for s in xs]
    be = []
    for (a, va), (b, vb) in zip(pts, pts[1:]):
        if (va < 0) != (vb < 0) and vb != va:
            be.append(round(a + (0 - va) * (b - a) / (vb - va), 1))
    return {"points": [[round(s, 1), round(v, 2)] for s, v in pts], "breakeven": be, "best": round(max(v for _, v in pts), 2), "strikes": ks}


def picks_shape(t, sizing):
    """(legs still open, money locked in by stopped legs) of an open Option Picks trade at the page size. Pure."""
    import optpicks as op
    legs, fixed = [], 0.0
    for x in t.get("legs") or []:
        typ = x.get("type") or x["sym"][0]
        q = round(op.leg_qty(typ, t["price"], sizing), 3)
        if x.get("exit_price") is not None:
            fixed += (x["fill"] - x["exit_price"]) * q * (1 if x["side"] == "SELL" else -1)
        else:
            legs.append({"side": x["side"], "type": typ, "k": x["k"], "price": x["fill"], "qty": q, "stop": x.get("stop")})
    return legs, fixed


def solo_shape(d):
    """The One Trade Plan's open legs: the sold options and the wings it bought. None when a wing's price is not known (no graph is better than a wrong one)."""
    from mtplan import slip
    r, q = d.get("rule") or {}, d.get("qty") or 0.0
    if not r.get("fills") or not q:
        return None
    legs = [{"side": "SELL", "type": x[2], "k": x[1], "price": r["fills"][i], "qty": q} for i, x in enumerate(d.get("legs") or [])]
    for j, w in enumerate(d.get("wings") or []):
        m = (r.get("wing_marks") or [None] * 9)[j]
        if m is None:
            return None
        legs.append({"side": "BUY", "type": w["type"], "k": w["k"], "price": m + slip(m), "qty": w["qty"]})
    return legs


def fly_shape(d):
    r, q = d.get("rule") or {}, (d.get("lots") or 0) * 0.001
    f = r.get("fills")
    if not f or not q or any(x is None for x in f):
        return None
    return [{"side": "SELL" if x[0] < 0 else "BUY", "type": x[3], "k": x[2], "price": f[i], "qty": q} for i, x in enumerate(d["legs"])]


async def _trades():
    """Every closed paper trade of the five strategies, oldest first: {s, in, out, net, label}."""
    import fundmgr
    import optpicks as op
    import satpaper as sp
    import solo
    out = []

    async def add(what, f):
        try:
            out.extend(await f())
        except Exception as e:                          # one strategy failing must not take the others' charts away
            log.warning("homeviz: %s: %s", what, e)

    async def one():
        return [{"s": "solo", "in": d["rule"]["entry_ts"], "out": d["rule"]["exit_ts"], "net": d["rule"]["net"], "label": d.get("name") or solo.SOLO}
                async for d in db[solo.COLL].find({"status": "closed"}) if (d.get("rule") or {}).get("exit_ts") and d["rule"].get("net") is not None]

    async def fly():
        return [{"s": "fly", "in": sp.times(date.fromisoformat(d["expiry"]))[0], "out": d["rule"].get("exit_ts") or sp.times(date.fromisoformat(d["expiry"]))[1], "net": d["rule"]["net"], "label": "Saturday Fly"}
                async for d in db[sp.COLL].find({"status": "closed"}) if (d.get("rule") or {}).get("net") is not None]

    async def rest():                                   # Option Picks at its page size, Elite 4 Edge and Flush Short as stored: the same reader the Fund Manager uses
        name = {"optpicks": "picks", "elite": "elite", "flush": "flush"}
        import flush
        rows = await fundmgr.live_trades(0, await op.get_sizing(), strats=("optpicks", "elite", "flush"))
        live = {f"flush:{r['signal_id']}" for r in (flush.STATE.get("data") or {}).get("rows") or [] if r.get("period") == "Live"}      # its rows before the bot started are the backtest
        rows = [x for x in rows if x["strat"] != "flush" or x["id"] in live]
        return [{"s": name[x["strat"]], "in": x["entry_t"], "out": x["exit_t"], "net": x["net"], "label": x["label"]}
                for x in rows if x["status"] == "CLOSED" and x.get("exit_t") and x.get("net") is not None and " · " not in x["label"]]      # " · MODE" marks an Elite trade that was not paper
    await add("one trade plan", one)
    await add("saturday fly", fly)
    await add("option picks, elite, flush", rest)
    for x in out:
        x["net"] = round(x["net"], 2)
    return sorted(out, key=lambda x: x["out"])


async def _open(running, btc):
    """The open trades: the board's own row (title, P&L now, end) with the graph, and Elite 4 Edge's futures position."""
    import board
    import elite
    import optpicks as op
    import satpaper as sp
    import solo
    out = []
    for r in running:
        take, legs, fixed, key = None, None, 0.0, {solo.SOLO: "solo", board.PICKS: "picks", board.FLY: "fly"}.get(r["name"])
        try:
            if key == "solo":
                d = await db[solo.COLL].find_one({"status": "open"})
                legs, take = (solo_shape(d), d.get("take")) if d else (None, None)
            elif key == "picks":
                d = await db.opt_live.find_one({"key": op.ENABLED[0], "status": "OPEN"})
                legs, fixed = picks_shape(d, await op.get_sizing()) if d else (None, 0.0)
            elif key == "fly":
                d = await db[sp.COLL].find_one({"status": {"$in": ["open", "settling"]}})
                legs = fly_shape(d) if d else None
        except Exception as e:
            log.warning("homeviz: open %s: %s", key, e)
        out.append({"s": key, "name": r["name"], "to": r["to"], "title": r.get("title"), "pnl": r.get("pnl"), "in": r.get("since_ts"), "end": r.get("end_ts"), "end_word": r.get("end_word"),
                    "legs": legs, "take": take, "graph": payoff(legs, btc, fixed) if legs else None, "credit": round(sum((1 if x["side"] == "SELL" else -1) * x["price"] * x["qty"] for x in legs), 2) if legs else None})
    try:
        t = await db.elite_trades.find_one({"status": "OPEN", "mode": "PAPER"})
        if t:
            out.append({"s": "elite", "name": "Elite 4 Edge", "to": "/elite-4-edge", "title": f"{t.get('wb')} {t.get('side')}", "pnl": round(elite.Engine.unrealized(t, elite.ENGINE.last_price), 2),
                        "in": t.get("entry_t"), "end": None, "legs": None, "graph": None, "levels": {"entry": t.get("entry"), "stop": t.get("sl"), "target": t.get("tp")}, "side": t.get("side")})
    except Exception as e:
        log.warning("homeviz: elite open: %s", e)
    return out


async def _capital():
    """Each strategy's paper capital, for the percent view."""
    import fundmgr
    import optpicks as op
    import satpaper as sp
    import solo
    u = fundmgr.units(await op.get_sizing())
    return {"solo": (await solo.settings())["capital"], "fly": (await sp.settings())["capital"], "picks": u["optpicks"]["capital"], "elite": u["elite"]["capital"], "flush": u["flush"]["capital"]}


def blocks(now_ts, trades, open_, coming, back=12, ahead=24):
    """The timeline: finished, open and coming trades from `back` hours ago to `ahead` hours from now. Pure."""
    a, b, out = now_ts - back * 3600, now_ts + ahead * 3600, []
    rows = ([{"s": t["s"], "from": t["in"], "to": t["out"], "state": "done", "net": t["net"], "label": t["label"]} for t in trades if t["in"]]
            + [{"s": t["s"], "from": t["in"], "to": t["end"] or now_ts, "state": "open", "net": t["pnl"], "label": t["title"]} for t in open_ if t["in"]]
            + [{"s": x["s"], "from": x["ts"], "to": x["end_ts"], "state": "next", "net": None, "label": x.get("trade") or x["name"]} for x in coming])
    for x in rows:
        if x["to"] > a and x["from"] < b:
            out.append({**x, "a": max(x["from"], a), "b": min(x["to"], b)})
    return {"from": a, "to": b, "now": now_ts, "blocks": out}


async def _build():
    import board
    import solo
    import showing
    away = await showing.hidden()
    b = await board.board()
    now_ts, btc = time.time(), (b.get("market") or {}).get("btc")
    trades = [t for t in await _trades() if t["s"] not in away]
    open_ = [o for o in await _open(b.get("running") or [], btc) if o["s"] not in away]
    key = {solo.SOLO: "solo", board.PICKS: "picks", board.FLY: "fly"}
    runs = [{**{k: x.get(k) for k in ("name", "to", "ts", "end_ts", "time", "day", "trade")}, "s": key.get(x["name"])} for x in b.get("coming") or [] if x["state"] == "run"]
    try:
        cap = await _capital()
    except Exception as e:
        log.warning("homeviz: capital: %s", e)
        cap = {}
    return {"paper_only": True, "trades": trades, "open": open_, "coming": runs[:6], "timeline": blocks(now_ts, trades, open_, runs), "capital": cap}


async def view():
    async with _LOCK:
        v = _CACHE["v"]
        if v is None or time.monotonic() - _CACHE["at"] > (TTL_OPEN if v["open"] else TTL):
            _CACHE.update(v=await _build(), at=time.monotonic())
        return {**_CACHE["v"], "server_ts": round(time.time(), 1)}
