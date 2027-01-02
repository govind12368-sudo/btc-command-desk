"""The Strategy Board page (owner, 22 Dec 2026): what is running now, what runs next and which rule applies, in IST.
Admin only (it shows the rules) and read-only: it places nothing and changes no bot.

Three strategies are on the board (owner, 23 Dec 2026): the One Trade Plan, Option Picks and the Saturday Fly. The One Trade Plan has its own block:
which of its trades takes the one seat at the next checks, and why (solo.decision). The Market Plan and Night Strangle were taken off the site that
day; the One Trade Plan sells their strangles itself.

Everything about a coming check is "if BTC stays where it is": the bot decides at the check itself. Built at most every 15 seconds."""
import asyncio
import logging
import time
from datetime import date, datetime, timedelta

import mtplan as mp
import solo

log = logging.getLogger("board")
IST = mp.IST
TTL, TTL_PICKS = 15, 6               # seconds; faster while Option Picks is open (17:03 to 17:30)
_CACHE = {"at": 0.0, "v": None}
PICKS, FLY, SOLO = "Option Picks", "Saturday Fly", solo.SOLO
LINK = {PICKS: "/option-picks", FLY: "/saturday-sl2x?tab=paper", SOLO: solo.LINK}
PICKS_AT = (17, 3)                  # Option Picks' sale (owner, 29 Dec 2026; 17:06 before); its protection is bought a minute earlier
PICKS_STEPS = ["17:01: TRADE only when all three price checks pass", "17:02: buy the put and the call about 1.5% away, same lots", "17:03: look again, then sell. No stop: it settles at 17:30"]
FLY_STEPS = ["No trade when BTC's 30-day volatility is above 55.2%", "No trade when the entry IV is under 70% of the volatility index", "Buy the put 5% below and the call 5% above at the same moment, same lots", "No stop, no target: hold to Saturday 17:30, Delta settles all four options. Option Picks is skipped that day"]


def _at(day, h, m):
    return int(datetime(day.year, day.month, day.day, h, m, tzinfo=IST).timestamp())


def _hm(ts):
    return datetime.fromtimestamp(ts, IST).strftime("%H:%M")


def _day_word(ts, now_ts):
    a, b = datetime.fromtimestamp(ts, IST).date(), datetime.fromtimestamp(now_ts, IST).date()
    return "today" if a == b else "tomorrow" if a == b + timedelta(days=1) else a.strftime("%a %-d %b")


def coming(now, hours=48):
    """Option Picks' entries of the next `hours` and the next Saturday Fly, in time order. Pure, for the tests.
    The One Trade Plan's checks are not made here: they come from solo.decision (the plan's own table, seat and fall rule).
    state: "run" (it trades). Option Picks trades every day, Saturday too: it is skipped when a price check fails or the money is in use (closing.py). (Until 23 Dec 2026 this board
    said it skipped Saturday for the Saturday Fly; that was the rule of the retired one-account page, never the bot's.)"""
    now_ts, out = now.timestamp(), []
    d0 = now.astimezone(IST).date()
    for k in range(0, 9):
        day = d0 + timedelta(days=k)
        tp = _at(day, *PICKS_AT)
        if now_ts < tp <= now_ts + hours * 3600:
            sat = day.weekday() == 5
            out.append({"ts": tp, "end_ts": _at(day, 17, 30), "expiry": day.isoformat(), "name": PICKS, "needs": None, "title": "Sell the put and the call at BTC's price", "steps": PICKS_STEPS,
                        "state": "run", "why": "Every day, in any market" + (". Skipped when the Saturday Fly is open: it uses the money until 17:30" if sat else "")})
        tf = _at(day, 21, 30)
        if day.weekday() == 4 and tf > now_ts and not any(x["name"] == FLY for x in out):
            sat = day + timedelta(days=1)
            out.append({"ts": tf, "end_ts": mp.expiry_ts(sat), "expiry": sat.isoformat(), "name": FLY, "needs": None, "title": "Sell the put and the call at BTC's price, with wings", "steps": FLY_STEPS, "state": "run",
                        "why": "Every Friday, in any market"})
    for x in out:
        x["to"], x["time"], x["day"] = LINK[x["name"]], _hm(x["ts"]), _day_word(x["ts"], now_ts)
    return sorted(out, key=lambda x: (x["ts"], x["state"] != "run"))


def _line(side, typ, strike, price, lots):
    return {"side": side, "type": typ, "strike": strike, "price": round(price, 1) if price is not None else None, "lots": lots}


async def _picks_figures(op_dash, expiry):
    """The four options of the next Option Picks trade at the prices now: Closing Bell's own look, so the board, the signal and the page can never differ."""
    import closing as cb
    v = await cb._look(date.fromisoformat(expiry), await cb.settings())
    if not v or v["put"]["bid"] is None or v["call"]["bid"] is None:
        return {"note": "Delta shows no prices for these options just now"}
    lots = v["normal_lots"]
    early = _at(date.fromisoformat(expiry), *PICKS_AT) - datetime.now(IST).timestamp() >= 900
    px = [v["put"]["bid"], v["call"]["bid"], v["put_wing"]["ask"], v["call_wing"]["ask"]]
    return {"lines": [_line("SELL", "PUT", v["put"]["k"], px[0], lots), _line("SELL", "CALL", v["call"]["k"], px[1], lots), _line("BUY", "PUT", v["put_wing"]["k"], px[2], lots), _line("BUY", "CALL", v["call_wing"]["k"], px[3], lots)],
            "credit": round((px[0] + px[1] - (px[2] or 0) - (px[3] or 0)) * lots * 0.001, 2), "size": f"${v['capital']:,.0f} × {v['leverage']:g}x", "target": "No stop: the bought put and call limit the loss",
            "warn": f"At these prices: skip. {v['why']}" if v["action"] == "SKIP" and not early else None, "note": "Prices now are higher than they will be at 17:03" if early else None}


async def _fly_figures(vol):
    import lotcalc
    import satpaper as sp
    cfg = await sp.settings()
    share = 1.0 if vol.get("share") is None else vol["share"]
    q = await lotcalc.live("saturday")
    out = {"size": f"${cfg['capital']:,.0f} × {cfg['leverage']:g}x", "share": share}
    if not q.get("ok"):
        return {**out, "note": q.get("note")}
    legs = [(-1, "P", q["strike"]), (-1, "C", q["strike"]), (1, "P", q["put_wing_strike"]), (1, "C", q["call_wing_strike"])]
    pr = [q["put"], q["call"], q["put_wing"], q["call_wing"]]
    full, _ = sp.size(cfg, q["price"], legs, pr)
    lots = full
    return {**out, "lines": [_line("SELL" if s < 0 else "BUY", "PUT" if t == "P" else "CALL", k, p, lots) for (s, t, k), p in zip(legs, pr)], "credit": round((pr[0] + pr[1] - pr[2] - pr[3]) * lots * 0.001, 2),
            "target": f"Makes money if BTC settles between ${q['strike'] - (pr[0] + pr[1] - pr[2] - pr[3]):,.0f} and ${q['strike'] + (pr[0] + pr[1] - pr[2] - pr[3]):,.0f}",
            "note": "Prices now are higher than they will be on Friday 21:30" if (q.get("hours_to_entry") or 0) >= 1 else None}


def picks_legs(t, live=None):
    """The open Option Picks trade's legs with their stop prices: sold at, stop (2x), price now. live: Delta's chain, else the last 1-minute mark."""
    out = []
    for l in t["legs"]:
        if l.get("side") == "BUY":
            continue                                                       # the protection has no price to act on
        now = ((live or {}).get(l["sym"]) or {}).get("mark")
        out.append({"type": l["type"], "strike": l["k"], "sold": l["fill"], "stop": l.get("stop"), "now": now if now is not None else l.get("mark_now", l.get("mark")), "status": l.get("status"),
                    "stop_ist": l.get("stop_ist"), "exit": l.get("exit_price") if l.get("status") == "STOPPED" else None})
    return out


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


def plan_says(mt):
    """What the One Trade Plan sells in this market type, read from its own table (solo.TABLE), so the sentence can never differ from the rule."""
    parts = [f"{solo.KINDS[solo.TABLE[c][mt]]['name']} at {solo.CHECKS[c]['time']}" for c in solo.ORDER if solo.TABLE[c].get(mt)]
    if not parts:
        return f"the {SOLO} makes no trade."
    fall = f" (not when BTC is more than {abs(solo.FALL):.0%} below its price 24 hours earlier)" if mt == "Up" else ""
    return f"the {SOLO} sells its " + " and its ".join(parts) + fall + (", one at a time." if len(parts) > 1 else ".") + " Nothing at its other checks."


def advice(mn, vol, up, held, now, skipped=None):
    """The board's sentences: which trade the One Trade Plan sells in this market, the Saturday size, and the margin when two trades meet. Plain facts from the rules."""
    out, mt, chg = [], mn.get("market"), mn.get("chg30")
    if mt and chg is not None:
        out.append({"tone": mt, "text": f"{mt} market (BTC {'+' if chg > 0 else '−'}{abs(chg):.1%} over 30 days): {plan_says(mt)}"})
        x = next((x for x in up if x["name"] == SOLO and x.get("levels")), None)
        btc = mn.get("btc")
        if x and btc:
            lv = x["levels"]
            near = min((v for v in (lv["up_above"], lv["down_below"])), key=lambda v: abs(v - btc))
            gap = abs(near / btc - 1)
            if gap <= 0.03:
                out.append({"tone": "warn", "text": f"The market type is close to changing: BTC at ${near:,.0f} ({gap:.1%} away) at {_hm(x['ts'] - 60)} would switch it."})
    rv = vol.get("rv30")
    if rv is not None:
        skip = vol.get("share") == 0
        why = vol.get("why") or f"BTC's 30-day volatility is {rv:.0%}, {'above' if skip else 'under'} the {vol['line']:.1%} line"
        out.append({"tone": "warn" if skip else "ok", "text": f"Saturday Fly: {'SKIP this week' if skip else 'it can trade on Friday'}. {why[:1].upper() + why[1:]}."})
    today = now.astimezone(IST).date()
    if today.weekday() == 5 and now.timestamp() < _at(today, 17, 30) and not skipped:
        out.append({"tone": "warn", "text": "Saturday: when the Saturday Fly is open, leave it: Delta settles it at 17:30. Skip Option Picks today: it needs the same money at 17:02."})
    if skipped:
        out.append({"tone": "warn", "text": f"Option Picks did not trade today: {skipped}."})
    elif held and now.timestamp() < _at(now.astimezone(IST).date(), 17, 30):
        out.append({"tone": "warn", "text": f"The {SOLO}'s {held.get('trade') or 'Down Strangle'} uses the money until {_hm(held['end_ts'])} unless its target comes first. If it is still open at 17:01, Option Picks is skipped today."})
    return out


async def _build():
    import optpicks as op
    import satpaper as sp
    from core import db
    now = datetime.now(IST)
    now_ts = now.timestamp()

    async def safe(c, what):
        try:
            return await c
        except Exception as e:
            log.warning("board: %s: %s", what, e)
            return None
    mn, scfg, vol, opd, socfg = await asyncio.gather(safe(mp.market_now(), "market"), safe(sp.settings(), "fly settings"), safe(sp.vol_now(), "volatility"), safe(op.dashboard(), "option picks"),
                                                    safe(solo.settings(), "one trade plan settings"))
    mn, vol, opd, socfg = mn or {}, vol or {}, opd or {}, socfg or dict(solo.DEFAULTS)
    btc = mn.get("btc")
    d0 = now.date()
    up = coming(now)
    sdec = await safe(solo.decision(now, None, socfg, mn), "one trade plan decision")          # the One Trade Plan's own checks: which trade takes the seat
    if sdec:
        up = sorted(up + sdec["rows"], key=lambda x: (x["ts"], x["state"] != "run"))
    on = {PICKS: True, FLY: (scfg or {}).get("enabled", True), SOLO: True}      # a paused One Trade Plan says so itself
    for x in up:
        if not on[x["name"]]:
            x.update(state="paused", why="The paper bot is paused")
        elif x["name"] == FLY and vol.get("rv30") is not None:
            skip = vol.get("share") == 0
            late = vol.get("pending") and x["ts"] - now_ts < 3 * 3600            # the premium must be readable by now: never a TRADE without it
            x.update(state="no" if skip else "unknown" if late else "run", why=(vol.get("why") or "") + (". No trade this week" if skip else ""), gate={k: vol.get(k) for k in ("rv30", "line", "iv", "dvol", "fair", "fair_line", "pending", "reason")})
    # open and finished paper trades
    running, done = [], []
    since = (d0 - timedelta(days=1)).isoformat()
    for d in [x async for x in db[solo.COLL].find({"expiry": {"$gte": since}, "status": {"$in": ["open", "closed"]}})]:
        if d.get("status") == "open" and d.get("legs"):
            running.append(solo.running_view(d, now_ts))
        elif (d.get("rule") or {}).get("exit_ts"):
            done.append({"name": SOLO, "since_ts": d["rule"]["entry_ts"], "end_ts": d["rule"]["exit_ts"], "net": d["rule"].get("net")})
    for t in opd.get("live") or []:
        if t.get("day") != d0.isoformat() or not t.get("legs") or t["status"] not in ("OPEN", "CLOSED"):
            continue
        s, e = _at(d0, *PICKS_AT), _at(d0, 17, 30)
        if t["status"] == "OPEN":
            stopped = [("put" if l["type"] == "P" else "call") for l in t["legs"] if l.get("status") == "STOPPED"]
            running.append({"name": PICKS, "legs": picks_legs(t, await safe(op.chain(d0), "option prices")), "to": LINK[PICKS], "since_ts": s, "end_ts": e, "title": f"{t['legs'][0]['k']:,.0f} put + call sold", "pnl": t.get("pnl_now"), "lots": int(round((t.get("qty") or 0) / 0.001)), "end_word": "settles",
                            "do": "Nothing. No stop: Delta settles all four options at 17:30, and the bought put and call limit the loss" if all(l.get("stop") is None for l in t["legs"]) else ("Both legs were stopped. Nothing is left open" if len(stopped) == 2 else f"The {stopped[0]} hit its stop. Leave the other leg: it has its own stop and settles at 17:30" if stopped else "Buy a leg back when its price reaches its SL price. The rest settles at 17:30")})
        else:
            done.append({"name": PICKS, "since_ts": s, "end_ts": e, "net": t.get("net")})
    sat = await safe(db[sp.COLL].find_one({"_id": sp.week_of(now).isoformat()}), "fly trade")
    if sat and sat.get("legs"):
        et, st = sp.times(sp.week_of(now))
        r = sat.get("rule") or {}
        if sat.get("status") in ("open", "settling"):
            k, cr = sat["legs"][0][2], r.get("credit") or 0
            running.append({"name": FLY, "to": LINK[FLY], "since_ts": et, "end_ts": sat.get("close") or st, "title": f"{k:,.0f} put + call sold, wings {sat['legs'][2][2]:,.0f} / {sat['legs'][3][2]:,.0f}", "pnl": r.get("pnl_now"), "lots": sat.get("lots"), "end_word": "buy back" if sat.get("close") else "settles",
                            "do": ("Close all four legs on Saturday at 17:04" if sat.get("close") else "Hold to Saturday 17:30") + f": no stop, no target. Makes money if BTC ends between ${k - cr:,.0f} and ${k + cr:,.0f}", "share": sat.get("share", 1.0)})
        elif sat.get("status") == "closed":
            done.append({"name": FLY, "since_ts": et, "end_ts": r.get("exit_ts") or st, "net": r.get("net")})
    # live figures for the next entry of each strategy that applies
    seen, jobs = set(), []
    for x in up:
        if x["state"] == "run" and x["name"] not in seen and (x["name"] != FLY or x["ts"] - now_ts < 72 * 3600) and (x["name"] == FLY or x["ts"] - now_ts < 30 * 3600):
            seen.add(x["name"])
            c = _picks_figures(opd, x["expiry"]) if x["name"] == PICKS else solo.figures(x, btc, socfg) if x["name"] == SOLO else _fly_figures(vol)
            jobs.append((x, asyncio.ensure_future(safe(c, x["name"] + " figures"))))
    for x, j in jobs:
        x["figures"] = await j
    # the One Trade Plan is closed by 16:55 (owner, 29 Dec 2026), so this is only true for a trade that kept an older, later close
    held = next((r for r in running if r["name"] == SOLO and r["expiry"] == d0.isoformat() and r["end_ts"] > _at(d0, 17, 2)), None)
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
