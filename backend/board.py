"""The Strategy Board page (owner, 22 Dec 2026): what is running now, what runs next and which rule applies, in IST.
Admin only (it shows the rules) and read-only: it places nothing and changes no bot.
The Solo Plan (owner, 23 Dec 2026) adds its own block: which of its trades takes the one seat at the next checks, and why (solo.decision).

The market type of each Market Plan check is worked out the way the bot does it: BTC against its price 30 days before that check. That older price is
already known, so the board can say the exact BTC levels at which the check would read Up, Range or Down. Everything about a coming check is
"if BTC stays where it is": the bot decides at the check itself. Built at most every 15 seconds."""
import asyncio
import logging
import time
from datetime import datetime, timedelta

import mtplan as mp

log = logging.getLogger("board")
IST = mp.IST
TTL, TTL_PICKS = 15, 6               # seconds; faster while Option Picks is open (17:10 to 17:30)
_CACHE = {"at": 0.0, "v": None}
_P0 = {}
PLAN, NIGHT, PICKS, FLY, SOLO = "Market Plan", "Night Strangle", "Option Picks", "Saturday Fly", "Solo Plan"
LINK = {PLAN: "/market-plan", NIGHT: "/night-range", PICKS: "/option-picks", FLY: "/saturday-sl2x?tab=paper", SOLO: "/solo-plan"}
WHAT = {"up": "Sell the put 2% below BTC", "range": "Sell the put 1% below BTC", "down": "Sell the put 4% below and the call 4% above"}
PLAN_STEPS = ["Buy the insurance wing right after selling", "Buy back when the sold side costs 20% of the credit (checked every 15 minutes to 16:45)", "Not reached by 16:45: do nothing, it settles at 17:30"]
NIGHT_STEPS = ["Buy the insurance wing right after selling", "Buy back when the sold side costs 50% of the credit", "Not reached: buy back at 16:45 the next day"]
PICKS_STEPS = ["Skip the day when the put is under $16", "Each leg is bought back on its own at 2x its sell price", "The rest settles at 17:30"]
FLY_STEPS = ["Buy the wings 5% below and 5% above at the same moment", "Half the lots when BTC's 30-day volatility is above 55.2%", "No stop, no target: hold to Saturday 17:30"]


def _at(day, h, m):
    return int(datetime(day.year, day.month, day.day, h, m, tzinfo=IST).timestamp())


def _hm(ts):
    return datetime.fromtimestamp(ts, IST).strftime("%H:%M")


def _day_word(ts, now_ts):
    a, b = datetime.fromtimestamp(ts, IST).date(), datetime.fromtimestamp(now_ts, IST).date()
    return "today" if a == b else "tomorrow" if a == b + timedelta(days=1) else a.strftime("%a %-d %b")


def levels(p0):
    """The BTC prices at which a check reads Up (above) and Down (below), from the price 30 days before it."""
    return {"p0": p0, "up_above": round(p0 * 1.05, 1), "down_below": round(p0 * 0.95, 1)} if p0 else None


def coming(now, p0s, btc, hours=48):
    """Every entry of the next `hours` plus the next Saturday Fly, in time order. p0s: {check time: BTC 30 days before}. Pure, for the tests.
    state: "run" (applies if BTC stays here), "no" (another market type), "skip" (the rule never trades then), "unknown" (no price yet)."""
    now_ts, out = now.timestamp(), []
    d0 = now.astimezone(IST).date()
    for k in range(0, 9):
        day = d0 + timedelta(days=k)
        for slot in mp.ORDER:
            te = mp.entry_ts(day, slot)
            if te <= now_ts or te > now_ts + hours * 3600 or not mp.trades_on(day, slot):
                continue
            p0 = p0s.get(te)
            mt = mp.market(btc / p0 - 1) if p0 and btc else None
            chg = btc / p0 - 1 if p0 and btc else None
            base = {"ts": te, "expiry": day.isoformat(), "market": mt, "chg30": chg, "levels": levels(p0)}
            need = mp.SLOTS[slot]["market"]
            out.append({**base, "name": PLAN, "slot": slot, "needs": need, "end_ts": mp.expiry_ts(day), "title": WHAT[slot], "steps": PLAN_STEPS, "state": "unknown" if mt is None else "run" if mt == need else "no"})
            if slot == "down":
                out.append({**base, "name": NIGHT, "slot": slot, "needs": "Range", "end_ts": mp.close_ts(day), "title": WHAT["down"], "steps": NIGHT_STEPS, "state": "unknown" if mt is None else "run" if mt == "Range" else "no"})
        tp = _at(day, 17, 10)
        if now_ts < tp <= now_ts + hours * 3600:
            sat = day.weekday() == 5
            out.append({"ts": tp, "end_ts": _at(day, 17, 30), "expiry": day.isoformat(), "name": PICKS, "needs": None, "title": "Sell the put and the call at BTC's price", "steps": PICKS_STEPS,
                        "state": "skip" if sat else "run", "why": "Saturday: the Saturday Fly holds this expiry" if sat else "Every day except Saturday, in any market"})
        tf = _at(day, 21, 30)
        if day.weekday() == 4 and tf > now_ts and not any(x["name"] == FLY for x in out):
            sat = day + timedelta(days=1)
            out.append({"ts": tf, "end_ts": mp.expiry_ts(sat), "expiry": sat.isoformat(), "name": FLY, "needs": None, "title": "Sell the put and the call at BTC's price, with wings", "steps": FLY_STEPS, "state": "run",
                        "why": "Every Friday, in any market"})
    for x in out:
        x["to"], x["time"], x["day"] = LINK[x["name"]], _hm(x["ts"]), _day_word(x["ts"], now_ts)
        lv = x.get("levels")
        if x["needs"] and lv:
            n = lambda v: f"${v:,.0f}"
            cond = {"Up": f"BTC above {n(lv['up_above'])}", "Down": f"BTC below {n(lv['down_below'])}", "Range": f"BTC between {n(lv['down_below'])} and {n(lv['up_above'])}"}[x["needs"]]
            x["cond"] = cond
            x["why"] = f"{x['needs']} market only: {cond} at {_hm(x['ts'] - 60)}" + ("" if x["state"] == "run" else f". It reads {x['market']} now")
        elif x["needs"]:
            x["why"] = f"{x['needs']} market only"
    return sorted(out, key=lambda x: (x["ts"], x["state"] != "run"))


async def _p0(te):
    """BTC's price 30 days before the check at te: the same candle the bot will use. Kept, because it never changes."""
    if te not in _P0:
        c = await mp._candles("BTCUSD", "1m", te - 60 - mp.DAY30, te - 60 - mp.DAY30 + 660)
        ks = [k for k in c if te - 60 - mp.DAY30 <= k <= te - 60 - mp.DAY30 + 600]
        if not ks:
            return None
        if len(_P0) > 60:
            _P0.clear()
        _P0[te] = c[min(ks)]
    return _P0[te]


def _line(side, typ, strike, price, lots):
    return {"side": side, "type": typ, "strike": strike, "price": round(price, 1) if price is not None else None, "lots": lots}


async def _plan_figures(x, btc, cfg, night=False):
    from datetime import date
    day = date.fromisoformat(x["expiry"])
    kw = {}
    if night:
        import nightrange as nr
        kw = {"take": nr.TAKE, "hold": False}
    sig = await mp.signal_legs(day, x["slot"], btc, cfg, **kw)
    if not sig["legs"]:
        return {"note": "Delta has not listed these options yet"}
    sold = [l for l in sig["legs"] if l["side"] == "SELL"]
    take = kw.get("take", mp.SLOTS[x["slot"]]["take"])
    sign = None if night else mp._signal_sign(day, x["slot"], x["needs"], sig, btc, time.time())
    return {"lines": [_line(l["side"], l["type"], l["strike"], l["premium"], l["lots"]) for l in sig["legs"]], "credit": sig.get("credit_usd"), "size": f"${cfg['capital']:,.0f} × {cfg['leverage']:g}x",
            "target": f"Buy back at ${(1 - take) * sum(l['premium'] for l in sold):,.1f} per BTC or less", "premium": {"level": sign["band"], "color": sign["color"]} if sign and sign.get("ok") else None}


async def _picks_figures(op_dash, expiry):
    import lotcalc
    import optpicks as op
    q = await lotcalc.live("picks")
    if q.get("expiry") != expiry:                                      # 17:10 to 17:30: the calculator still reads today's options
        return {"note": "Tomorrow's prices show here after today's options settle at 17:30"}
    if not q.get("ok"):
        return {"note": q.get("note")}
    key = op.ENABLED[0]
    sz = op.scaled(key, op_dash["sizing"], ((op_dash.get("live_stats") or {}).get(key) or {}).get("final_equity"))
    px = q.get("futures") or q["price"]
    lots = {t: int(round(op.leg_qty(t, px, sz) / 0.001)) for t in "PC"}
    pr = lotcalc.premium_levels(q["put"], q["call"], q["price"])
    early = (q.get("hours_to_entry") or 0) >= 0.25
    skip = q["put"] < op.PUT_MIN
    return {"lines": [_line("SELL", "PUT", q["strike"], q["put"], lots["P"]), _line("SELL", "CALL", q["strike"], q["call"], lots["C"])], "credit": round((q["put"] * lots["P"] + q["call"] * lots["C"]) * 0.001, 2),
            "size": op_dash.get("size_label"), "target": f"SL if sold at these prices: put ${2 * q['put']:,.1f}, call ${2 * q['call']:,.1f}", "premium": None if early else {"level": pr["level"], "color": "green" if pr["level"] == "High" else "slate"},
            "warn": f"The put is under ${op.PUT_MIN:.0f} now: the rule would skip" if skip else None, "note": "Prices now are higher than they will be at 17:10" if early else None}


async def _fly_figures(vol):
    import lotcalc
    import satpaper as sp
    cfg = await sp.settings()
    share = vol.get("share") or 1.0
    q = await lotcalc.live("saturday")
    out = {"size": f"${cfg['capital']:,.0f} × {cfg['leverage']:g}x, {cfg['keep_free_pct']:g}% kept free", "share": share}
    if not q.get("ok"):
        return {**out, "note": q.get("note")}
    legs = [(-1, "P", q["strike"]), (-1, "C", q["strike"]), (1, "P", q["put_wing_strike"]), (1, "C", q["call_wing_strike"])]
    pr = [q["put"], q["call"], q["put_wing"], q["call_wing"]]
    full, _ = sp.size(cfg, q["price"], legs, pr)
    lots = sp.lots_with(full, share)
    return {**out, "lines": [_line("SELL" if s < 0 else "BUY", "PUT" if t == "P" else "CALL", k, p, lots) for (s, t, k), p in zip(legs, pr)], "credit": round((pr[0] + pr[1] - pr[2] - pr[3]) * lots * 0.001, 2),
            "target": f"Makes money if BTC settles between ${q['strike'] - (pr[0] + pr[1] - pr[2] - pr[3]):,.0f} and ${q['strike'] + (pr[0] + pr[1] - pr[2] - pr[3]):,.0f}",
            "note": "Prices now are higher than they will be on Friday 21:30" if (q.get("hours_to_entry") or 0) >= 1 else None}


def picks_legs(t, live=None):
    """The open Option Picks trade's legs with their stop prices: sold at, stop (2x), price now. live: Delta's chain, else the last 1-minute mark."""
    out = []
    for l in t["legs"]:
        now = ((live or {}).get(l["sym"]) or {}).get("mark")
        out.append({"type": l["type"], "strike": l["k"], "sold": l["fill"], "stop": l.get("stop"), "now": now if now is not None else l.get("mark_now", l.get("mark")), "status": l.get("status"),
                    "stop_ist": l.get("stop_ist"), "exit": l.get("exit_price") if l.get("status") == "STOPPED" else None})
    return out


def _run_plan(d, name, now_ts):
    r = d.get("rule") or {}
    from datetime import date
    day = date.fromisoformat(d["expiry"])
    hold = mp.hold_of(d) and name == PLAN
    end, last = (mp.expiry_ts(day) if hold else mp.close_ts(day)), mp.close_ts(day)
    if r.get("settling"):
        do = "Expired: waiting for Delta's settlement price"
    elif hold and now_ts >= last:
        do = "Do nothing: no buy-back. It settles by itself at 17:30"
    elif r.get("take_at"):
        do = f"Buy back when the sold side costs ${r['take_at']:,.1f} per BTC or less (now ${r.get('cost_now') or 0:,.1f}). " + ("Not reached by 16:45: leave it, it settles at 17:30" if hold else "Not reached: buy back at 16:45")
    else:
        do = "Buy back at 16:45"
    prog = None
    if r.get("credit") and r.get("take_at") and r.get("cost_now") is not None:
        prog = max(0.0, min(1.0, (r["credit"] - r["cost_now"]) / (r["credit"] - r["take_at"])))
    return {"name": name, "to": LINK[name], "since_ts": r.get("entry_ts"), "end_ts": end, "title": " + ".join(f"{l[1]:,.0f} {'put' if l[2] == 'P' else 'call'}" for l in d["legs"]) + " sold", "do": do,
            "pnl": r.get("pnl_now"), "lots": int(round((d.get("qty") or 0) / mp.LOT)), "progress": prog, "expiry": d["expiry"], "market": d.get("market"), "end_word": "settles" if hold else "buy back"}


def time_bar(now_ts, upcoming, running, done, back=4, ahead=24):
    """Blocks for the time bar, from `back` hours ago to `ahead` hours from now: finished, running and expected trades."""
    a, b = now_ts - back * 3600, now_ts + ahead * 3600
    out = []
    for x, state in [(y, "done") for y in done] + [(y, "open") for y in running] + [(y, "next") for y in upcoming if y["state"] == "run"]:
        s, e = x.get("since_ts") or x.get("ts"), x["end_ts"]
        if s is None or e <= a or s >= b:
            continue
        out.append({"name": x["name"], "from": max(s, a), "to": min(e, b), "state": state, "label": f"{_hm(s)}–{_hm(e)}", "net": x.get("net")})
    return {"from": a, "to": b, "blocks": out}


def advice(mn, vol, up, held, now, skipped=None):
    """The board's sentences: which rule applies in this market, the Saturday size, and the margin when two trades meet. Plain facts from the rules."""
    out, mt, chg = [], mn.get("market"), mn.get("chg30")
    if mt and chg is not None:
        what = {"Up": "Market Plan trades its 10:30 slot. The Range and Down slots and Night Strangle wait.", "Range": "Market Plan trades its 12:30 slot (Monday to Friday) and Night Strangle its 23:30 slot. The Up and Down slots wait.",
                "Down": "Market Plan trades its 23:30 slot. The Up and Range slots and Night Strangle wait."}[mt]
        out.append({"tone": mt, "text": f"{mt} market (BTC {'+' if chg > 0 else '−'}{abs(chg):.1%} over 30 days): {what}"})
        x = next((x for x in up if x["name"] == PLAN and x["state"] == "run" and x.get("levels")), None)
        btc = mn.get("btc")
        if x and btc:
            lv = x["levels"]
            near = min((v for v in (lv["up_above"], lv["down_below"])), key=lambda v: abs(v - btc))
            gap = abs(near / btc - 1)
            if gap <= 0.03:
                out.append({"tone": "warn", "text": f"The market type is close to changing: BTC at ${near:,.0f} ({gap:.1%} away) at {_hm(x['ts'] - 60)} would switch it."})
    rv = vol.get("rv30")
    if rv is not None:
        half = (vol.get("share") or 1) < 1
        out.append({"tone": "warn" if half else "ok", "text": f"Saturday Fly: {'half' if half else 'full'} size. BTC's 30-day volatility is {rv:.0%}, {'above' if half else 'under'} the {vol['line']:.1%} line."})
    if skipped:
        out.append({"tone": "warn", "text": f"Option Picks did not trade today: {skipped}."})
    elif held and now.timestamp() < _at(now.astimezone(IST).date(), 17, 30):
        out.append({"tone": "warn", "text": "The Market Plan trade keeps its margin until 17:30 unless its target comes first. Option Picks enters at 17:10: keep free money for both, or skip Option Picks today."})
    return out


async def _build():
    import nightrange as nr
    import optpicks as op
    import satpaper as sp
    import solo
    from core import db
    now = datetime.now(IST)
    now_ts = now.timestamp()

    async def safe(c, what):
        try:
            return await c
        except Exception as e:
            log.warning("board: %s: %s", what, e)
            return None
    mn, cfg, ncfg, scfg, vol, opd, socfg = await asyncio.gather(safe(mp.market_now(), "market"), safe(mp.settings(), "plan settings"), safe(nr.settings(), "night settings"), safe(sp.settings(), "fly settings"),
                                                                safe(sp.vol_now(), "volatility"), safe(op.dashboard(), "option picks"), safe(solo.settings(), "solo settings"))
    mn, vol, opd, socfg = mn or {}, vol or {}, opd or {}, socfg or dict(solo.DEFAULTS)
    btc = mn.get("btc")
    d0 = now.date()
    checks = sorted({mp.entry_ts(d0 + timedelta(days=k), s) for k in range(0, 4) for s in mp.ORDER if mp.trades_on(d0 + timedelta(days=k), s) and now_ts < mp.entry_ts(d0 + timedelta(days=k), s) <= now_ts + 48 * 3600})
    p0s = dict(zip(checks, await asyncio.gather(*(safe(_p0(t), "price 30 days ago") for t in checks))))
    up = coming(now, p0s, btc)
    sdec = await safe(solo.decision(now, None, socfg, mn), "solo decision")          # the Solo Plan's own checks: which trade takes the seat
    if sdec:
        up = sorted(up + sdec["rows"], key=lambda x: (x["ts"], x["state"] != "run"))
    on = {PLAN: (cfg or {}).get("enabled", True), NIGHT: (ncfg or {}).get("enabled", True), PICKS: True, FLY: (scfg or {}).get("enabled", True), SOLO: True}      # a paused Solo Plan says so itself
    for x in up:
        if not on[x["name"]]:
            x.update(state="paused", why="The paper bot is paused")
        elif x["name"] == FLY and vol.get("rv30") is not None:
            x["why"] = f"Every Friday, in any market. {'Half' if (vol.get('share') or 1) < 1 else 'Full'} size at today's volatility"
    # open and finished paper trades
    running, done = [], []
    since = (d0 - timedelta(days=1)).isoformat()
    for name, coll in ((PLAN, mp.COLL), (NIGHT, nr.COLL)):
        for d in [x async for x in db[coll].find({"expiry": {"$gte": since}, "status": {"$in": ["open", "closed"]}})]:
            if d.get("status") == "open":
                running.append(_run_plan(d, name, now_ts))
            elif d["rule"].get("exit_ts"):
                done.append({"name": name, "since_ts": d["rule"]["entry_ts"], "end_ts": d["rule"]["exit_ts"], "net": d["rule"].get("net")})
    for d in [x async for x in db[solo.COLL].find({"expiry": {"$gte": since}, "status": {"$in": ["open", "closed"]}})]:
        if d.get("status") == "open" and d.get("legs"):
            running.append(solo.running_view(d, now_ts))
        elif (d.get("rule") or {}).get("exit_ts"):
            done.append({"name": SOLO, "since_ts": d["rule"]["entry_ts"], "end_ts": d["rule"]["exit_ts"], "net": d["rule"].get("net")})
    for t in opd.get("live") or []:
        if t.get("day") != d0.isoformat() or not t.get("legs") or t["status"] not in ("OPEN", "CLOSED"):
            continue
        s, e = _at(d0, 17, 10), _at(d0, 17, 30)
        if t["status"] == "OPEN":
            stopped = [("put" if l["type"] == "P" else "call") for l in t["legs"] if l.get("status") == "STOPPED"]
            running.append({"name": PICKS, "legs": picks_legs(t, await safe(op.chain(d0), "option prices")), "to": LINK[PICKS], "since_ts": s, "end_ts": e, "title": f"{t['legs'][0]['k']:,.0f} put + call sold", "pnl": t.get("pnl_now"), "lots": int(round((t.get("qty") or 0) / 0.001)), "end_word": "settles",
                            "do": ("Both legs were stopped. Nothing is left open" if len(stopped) == 2 else f"The {stopped[0]} hit its stop. Leave the other leg: it has its own stop and settles at 17:30" if stopped else "Buy a leg back when its price reaches its SL price. The rest settles at 17:30")})
        else:
            done.append({"name": PICKS, "since_ts": s, "end_ts": e, "net": t.get("net")})
    sat = await safe(db[sp.COLL].find_one({"_id": sp.week_of(now).isoformat()}), "fly trade")
    if sat and sat.get("legs"):
        et, st = sp.times(sp.week_of(now))
        r = sat.get("rule") or {}
        if sat.get("status") in ("open", "settling"):
            k, cr = sat["legs"][0][2], r.get("credit") or 0
            running.append({"name": FLY, "to": LINK[FLY], "since_ts": et, "end_ts": st, "title": f"{k:,.0f} put + call sold, wings {sat['legs'][2][2]:,.0f} / {sat['legs'][3][2]:,.0f}", "pnl": r.get("pnl_now"), "lots": sat.get("lots"), "end_word": "settles",
                            "do": f"Hold to Saturday 17:30: no stop, no target. Makes money if BTC settles between ${k - cr:,.0f} and ${k + cr:,.0f}", "share": sat.get("share", 1.0)})
        elif sat.get("status") == "closed":
            done.append({"name": FLY, "since_ts": et, "end_ts": st, "net": r.get("net")})
    # live figures for the next entry of each strategy that applies
    seen, jobs = set(), []
    for x in up:
        if x["state"] == "run" and x["name"] not in seen and (x["name"] != FLY or x["ts"] - now_ts < 72 * 3600) and (x["name"] == FLY or x["ts"] - now_ts < 30 * 3600):
            seen.add(x["name"])
            c = (_plan_figures(x, btc, cfg if x["name"] == PLAN else ncfg, x["name"] == NIGHT) if x["name"] in (PLAN, NIGHT) else _picks_figures(opd, x["expiry"]) if x["name"] == PICKS else
                 solo.figures(x, btc, socfg) if x["name"] == SOLO else _fly_figures(vol))
            jobs.append((x, asyncio.ensure_future(safe(c, x["name"] + " figures"))))
    for x, j in jobs:
        x["figures"] = await j
    held = next((r for r in running if r["name"] == PLAN and r["expiry"] == d0.isoformat() and r["end_word"] == "settles"), None)
    skipped = next((t.get("reason") or t["status"].lower() for t in opd.get("live") or [] if t.get("day") == d0.isoformat() and t.get("status") in ("SKIPPED", "MISSED")), None)
    return {"now_ts": round(now_ts, 1), "market": {"type": mn.get("market"), "chg30": mn.get("chg30"), "btc": btc}, "vol": vol, "running": running, "coming": up, "next": next((x for x in up if x["state"] == "run"), None),
            "bar": time_bar(now_ts, up, running, done), "advice": advice(mn, vol, up, held, now, skipped), "paper_only": True,
            "solo": {k: v for k, v in sdec.items() if k != "rows"} if sdec else None}


_LOCK = asyncio.Lock()


async def board():
    async with _LOCK:
        if _CACHE["v"] is None or time.monotonic() - _CACHE["at"] > (TTL_PICKS if any(r["name"] == PICKS for r in _CACHE["v"]["running"]) else TTL):
            _CACHE.update(v=await _build(), at=time.monotonic())
        return {**_CACHE["v"], "server_ts": round(time.time(), 1)}
