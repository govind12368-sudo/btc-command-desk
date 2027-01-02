"""The call of each option strategy: TRADE or SKIP, in big letters, two minutes before the trade (owner, 29 Dec 2026: "proper say before entering trade 2 min before ... in red color, blinking, in big font ... if
skip day applicable"). Shown by components/desk/TradeCall.jsx on the page of every strategy, on Closing Bell and on the Strategy Board. Admin only.

It decides nothing of its own. Option Picks: Closing Bell's signal of 17:01 and the second look of 17:03 (closing.py). One Trade Plan: its own checks at 23:30, 09:30 and 12:30 (solo.decision, through the
Strategy Board). Saturday Fly: BTC's 30-day volatility against its line (satpaper.py). It only reads: no keys, no orders.

One call:
  stage   "wait"  more than 2 minutes to go: what the call would be now, not final
          "call"  the last 2 minutes
          "now"   from the entry until SHOW seconds after it
  action  "TRADE", "SKIP" or None (no price yet)
  do      what to do, in order: [{t: clock, x: words}]
"""
import logging
import time
from datetime import date, datetime, timedelta, timezone

log = logging.getLogger("tradecall")
IST = timezone(timedelta(hours=5, minutes=30))
BEFORE, SHOW = 120, 420
SECOND = 25                                           # seconds after 17:03 in which the second look has to be there
_LAST = {}                                            # key -> the last call given, so it stays on the page for a few minutes after the entry


def _hm(ts):
    return datetime.fromtimestamp(ts, IST).strftime("%H:%M")


def stage(now_ts, ts):
    return "wait" if now_ts < ts - BEFORE else "call" if now_ts < ts else "now" if now_ts < ts + SHOW else "over"


def _k(x):
    return f"{x:,.0f}"


def _legs(lines):
    out = []
    for l in lines or []:
        if l.get("strike"):
            out.append({"side": l["side"], "type": "put" if l["type"].upper().startswith("P") else "call", "k": l["strike"], "lots": l["lots"], "price": l.get("price")})
    return sorted(out, key=lambda x: x["side"] != "BUY")          # protection first: that is the order of work


def _word(legs, side):
    return " and ".join(f"the {_k(x['k'])} {x['type']} ({_k(x['lots'])} lots)" for x in legs if x["side"] == side)


# ---------------------------------------------------------------- Option Picks (and Closing Bell): 17:01, 17:02, 17:03
_EARLY = {}


async def _early(d, cfg, now_ts):
    import closing as cb
    k = (d, cfg["capital"], cfg["leverage"])
    if _EARLY.get("k") != k or now_ts - _EARLY.get("at", 0) > 20:
        try:
            _EARLY.update(k=k, at=now_ts, v=await cb._look(d, cfg))
        except Exception as e:
            log.warning("trade call prices: %s", e)
            _EARLY.update(k=k, at=now_ts, v=None)
    return _EARLY["v"]


async def picks(now_ts):
    import closing as cb
    d = datetime.fromtimestamp(now_ts, IST).date()
    if now_ts >= cb.times(d)["sell"] + SHOW:
        d += timedelta(days=1)
    T, cfg = cb.times(d), await cb.settings()
    doc = await cb.db[cb.COLL].find_one({"_id": d.isoformat()}) or {}
    fresh = cb.LIVE.get("day") == d.isoformat() and now_ts - cb.LIVE.get("at", 0) < 90
    v, st = doc.get("signal") or (cb.LIVE.get("view") if fresh else None), stage(now_ts, T["sell"])
    out = {"key": "picks", "name": "Option Picks", "to": "/option-picks", "ts": T["sell"], "stage": st, "clock": "17:03", "trade": "Sell the put and the call at BTC's price", "action": None, "why": None, "do": [], "final": False,
           "capital": cfg["capital"], "leverage": cfg["leverage"], "btc": (v or {}).get("price"), "rows": []}
    if st != "wait" and cfg["enabled"] and not doc.get("signal"):       # the last two minutes without a call: never show a guess as the call
        if doc.get("status") == "missed" or now_ts >= T["sell"]:
            out.update(action="SKIP", why="Delta or the server gave no prices in time, so there is no safe call", do=[{"t": "Now", "x": "Do not trade Option Picks today. If you use Delta automations, delete both"}])
        else:
            out["why"] = "Reading the prices on Delta. The call comes in a few seconds"
        return out
    early = not v and now_ts < T["start"]
    if early:                                         # hours before the trade: the strikes and the lots for the page, but no TRADE or SKIP yet, the prices are still far too high
        v = await _early(d, cfg, now_ts)
    if not v:
        out["why"] = "Delta shows no prices for these options just now"
        return out
    lots, legs = v.get("lots") or 0, []
    if v.get("put") and v.get("put_wing"):
        n = lots or v.get("normal_lots") or 0
        legs = [{"side": s, "type": t, "k": v[q]["k"], "lots": n, "price": v[q].get(p)} for s, t, q, p in (("BUY", "put", "put_wing", "ask"), ("BUY", "call", "call_wing", "ask"), ("SELL", "put", "put", "bid"), ("SELL", "call", "call", "bid"))]
    if early:
        out.update(legs=legs, lots=v.get("normal_lots") or 0, btc=v["price"], why="From 16:30 this line also says what the call would be at that moment")
        return out
    out.update(action=v["action"], why=v["why"], legs=legs, lots=lots, delta_leverage=v.get("delta_leverage"), final=bool(doc.get("signal")))
    out.update(rows=cb.explain(v), read=v.get("at"))
    if v["action"] == "SKIP":
        out["do"] = [{"t": "Now", "x": "Do not trade Option Picks today. If you use Delta automations, delete both before 17:02"}]
    else:
        out["do"] = [{"t": "17:02", "x": f"Buy {_word(legs, 'BUY')}"}, {"t": "17:03", "x": f"Look here again. Still TRADE: sell {_word(legs, 'SELL')}"}, {"t": "17:30", "x": "Do nothing. Delta settles everything"}]
        if doc.get("status") in ("kept", "protection only"):
            out.update(action="SKIP", stop=True, why=doc.get("why2") or "A price check fails now", do=[{"t": "Now", "x": "Do NOT sell. Delete the sale. Keep the two options you bought, they settle by themselves at 17:30"}])
            sold = (doc.get("rule") or {}).get("sold")
            if sold:                                  # the prices of the second look, not those of 17:01
                out.update(rows=cb.explain(sold, busy=out["why"] if "still uses the money" in out["why"] else None), read=sold.get("at"))
        elif doc.get("sold"):
            out["do"] = [{"t": "Now", "x": f"Sell {_word(legs, 'SELL')}"}, {"t": "17:30", "x": "Do nothing. Delta settles everything"}]
            out.update(rows=cb.explain(doc["sold"]), read=doc["sold"].get("at"))
        elif doc.get("signal") and now_ts >= T["sell"] and "rule" not in doc:     # 17:03 without a second look: never a TRADE from two minutes ago
            if now_ts < T["sell"] + SECOND:
                out.update(action=None, rows=[], read=None, why="The second look at the prices is running. Do not sell yet", do=[])
            else:
                out.update(action="SKIP", stop=True, rows=[], read=None, why="Delta or the server gave no prices at 17:03, so the second look could not be made", do=[{"t": "Now", "x": "Do NOT sell. Delete the sale. Keep the two options you bought, they settle by themselves at 17:30"}])
    if out["action"] == "SKIP":
        import skipdays
        out["like"] = skipdays.like([r["key"] for r in out["rows"] if not r["ok"]], cfg["capital"], cfg["leverage"])
    return out


# ---------------------------------------------------------------- One Trade Plan and Saturday Fly: from the Strategy Board's rows
DO = {
    "night": ["Buy back both sold options when together they cost half of what you got for them. Not reached: buy them back at 16:45"],
    "down": ["Buy back both sold options when together they cost 20% of what you got for them. Not reached: buy them back at 16:55. Be done before 16:57, Option Picks needs the money at 17:02"],
    "day_up": ["Buy the sold put back at 16:45 and sell the other one"], "day_range": ["Buy the sold put back at 16:45 and sell the other one"], "fly": ["Hold to Saturday 17:30: Delta settles all four options by itself, nothing to close. Skip Option Picks that day"],
}


def shield_rows(x):
    """What the plan's safety rules read for this check, in the shape of Option Picks' price checks: {key, label, now, need, ok}. Only the rules this trade has. Pure."""
    import solo
    kind = solo.TABLE.get(x.get("check"), {}).get(x.get("market"))
    out = []
    if kind and kind != "day_range":
        v = x.get("dvol")
        out.append({"key": "wild", "label": "Market is not wild", "now": "cannot be read" if v is None else f"{v:.1f}", "need": f"under {solo.WILD:.0f}", "ok": v is not None and v < solo.WILD})
    if kind in ("night", "down") and x.get("pay") is not None:
        out.append({"key": "cheap", "label": "The put and the call pay enough", "now": f"{x['pay']:.3%}", "need": f"{solo.CHEAP:.2%} of BTC's price", "ok": x["pay"] >= solo.CHEAP})
    if kind in solo.WINGS:
        half = solo.part_of(kind, x.get("off_high")) == solo.HALF
        out.append({"key": "high", "label": "Lots", "now": "HALF" if half else "full", "need": "half within 1% of the 3-day high", "ok": True})
    f = x.get("figures") or {}
    if kind and f.get("jump_usd") is not None:
        out.append({"key": "limit", "label": f"Loss if BTC jumps {solo.JUMP:.0%}", "now": f"${f['jump_usd']:,.0f}", "need": f"at most {solo.LIMIT:.0%} of the capital", "ok": True})
    return out


def fly_rows(g):
    """The two checks of the Saturday Fly with their values now: a calm BTC and a fair premium. Pure."""
    if not g or g.get("rv30") is None:
        return []
    f = g.get("fair")
    return [{"key": "calm", "label": "BTC is calm", "now": f"{g['rv30']:.1%}", "need": f"at most {g['line']:.1%}", "ok": g["rv30"] <= g["line"]},
            {"key": "fair", "label": "Fair premium", "now": "not listed yet" if f is None else f"{f:.0%}", "need": f"IV at least {g['fair_line']:.0%} of the index", "ok": None if f is None else f >= g["fair_line"]}]


def from_row(key, x, now_ts, seat_open=False):
    """A board row as a call. seat_open: another trade of the plan is open right now. Pure."""
    legs = _legs((x.get("figures") or {}).get("lines"))
    run, why = x["state"] == "run", x.get("why")
    st = stage(now_ts, x["ts"])
    reason = x.get("reason")
    if run and seat_open and st != "wait":
        run, reason, why = False, "seat", "Another trade of the plan is still open. One trade at a time"
    out = {"key": key, "name": x["name"], "to": x["to"], "ts": x["ts"], "stage": st, "clock": _hm(x["ts"]), "trade": x.get("trade") or x["title"], "action": None if x["state"] == "unknown" else "TRADE" if run else "SKIP",
           "why": why, "reason": reason, "legs": legs, "lots": next((l["lots"] for l in legs if l["side"] == "SELL"), 0), "final": st != "wait", "do": [], "day": x.get("day"), "market": x.get("market"), "pick": x.get("pick"), "part": x.get("part") or 1.0, "jump": (x.get("figures") or {}).get("jump"), "real_leverage": (x.get("figures") or {}).get("real_leverage")}
    if key == "solo":                                  # the five safety rules, each with its value now (owner, 31 Dec 2026 and 1 Jan 2027)
        out["rows"] = shield_rows(x)
    elif key == "fly":
        out["rows"] = fly_rows(x.get("gate"))
    if out["action"] == "TRADE":
        t = _hm(x["ts"])
        out["do"] = ([{"t": t, "x": f"Buy {_word(legs, 'BUY')}"}] if any(l["side"] == "BUY" for l in legs) else []) + ([{"t": t, "x": f"Sell {_word(legs, 'SELL')}"}] if legs else [{"t": t, "x": x["title"]}])
        out["do"] += [{"t": "Then", "x": s} for s in DO.get(x.get("pick") or "fly", [])]
    elif out["action"] == "SKIP":
        out["do"] = [{"t": "Now", "x": "Do not open a trade at this time" if key == "solo" else "Do not trade the Saturday Fly this week. Option Picks can trade on Saturday"}] + ([] if reason == "market" else [{"t": "Also", "x": "If your own Delta automation makes this trade, switch it off: it does not know this rule"}])
    return out


def like(key, reason, cfg):
    """What trading the earlier skips of the same reason would have made at the owner's size (owner, 2 Jan 2027): {"days", "net", "won", "same"}, or None when there is none. Shown beside a SKIP."""
    if key == "solo":
        import solo
        net = [r["net_btc"] * min(solo.row_qty(cfg, r), solo.MAX_LOTS / 1000) for r in (solo.backtest_data() or {}).get("skipped_trades") or [] if r["reason"] == reason]
    else:
        import satfly
        net = [r["net_btc"] * satfly.size(cfg["capital"], cfg["leverage"], r["spot"]) for r in satfly.history().get("skipped") or [] if r.get("net_btc") is not None and r["reason"] == reason]
    return {"days": len(net), "net": round(sum(net), 2), "won": round(sum(x > 0 for x in net) / len(net), 4), "same": True} if net else None


async def board_calls(now_ts):
    import board
    import satpaper as sp
    import solo
    b = await board.board()
    size = {"solo": await solo.settings(), "fly": await sp.settings()}
    out = {}
    for key, name in (("solo", board.SOLO), ("fly", board.FLY)):
        rows = [x for x in b.get("coming") or [] if x["name"] == name and x["ts"] > now_ts - 1]
        busy = key == "solo" and any(r["name"] == name for r in b.get("running") or [])
        c = from_row(key, rows[0], now_ts, busy) if rows else None
        s = size[key]
        for z in [c] if c else []:
            lev = s[solo.KINDS[rows[0]["pick"]]["lev"]] if key == "solo" and rows[0].get("pick") else s["leverage"]
            lev = z.get("real_leverage") or lev             # the One Trade Plan: what the loss limit leaves of it (owner, 1 Jan 2027)
            z.update(capital=s["capital"], leverage=lev, delta_leverage=None if key == "solo" and not z["legs"] else sp.type_leverage(lev), btc=(b.get("market") or {}).get("btc"))
            if z["action"] == "SKIP":
                z["reason"] = z.get("reason") or (rows[0].get("gate") or {}).get("reason")
                z["like"] = like(key, z["reason"], s)
            nxt = next((x for x in rows[1:] if x["state"] == "run"), None) if z["action"] == "SKIP" else None
            if nxt:
                z["next"] = {"ts": nxt["ts"], "trade": nxt.get("trade") or nxt["title"]}
        last = _LAST.get(key)
        if c and c["stage"] == "call":
            _LAST[key] = c
        if last and last["ts"] <= now_ts < last["ts"] + SHOW:           # the entry has just passed: its call stays for a few minutes
            c = {**last, "stage": "now"}
        out[key] = c
    return out


async def calls(now_ts=None, only=None):
    now_ts = now_ts or time.time()
    out = {}
    if only in (None, "picks", "closing"):
        out["picks"] = await picks(now_ts)
    if only in (None, "solo", "fly"):
        out.update(await board_calls(now_ts))
    if only:
        only = "picks" if only == "closing" else only
        out = {only: out.get(only)}
    return {"now": now_ts, "before_s": BEFORE, "calls": sorted([c for c in out.values() if c], key=lambda c: c["ts"])}
