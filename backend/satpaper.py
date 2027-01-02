"""Saturday Fly paper trading, hold to settlement (owner, 5 Dec 2026: "make it live"; rule changed by the owner on 18 Dec 2026 from the 2x stop to
hold-to-settlement after the study "Saturday SL 2x - the best version": +22% net, lower drawdown, better every year). Admin only. PAPER ONLY.

Nothing here can place an order: it holds no keys, imports no broker, and only reads Delta Exchange India's public API.

Every week it runs the backtested rule on Delta's live data, with the same code path the backtest used (research/fresh4/sat_bt.py):
  entry    Friday 21:30 IST candle (prices of its 5-minute close, known at 21:35): BTC index (.DEXBTUSD) and the MARK price of each leg.
  legs     sell the put and the call at the strike nearest the index; buy the put nearest index x 0.95 and the call nearest index x 1.05.
           Only strikes already listed at 21:30 count (Delta lists new strikes as BTC moves; the backtest never uses one listed later).
           Ties go to the lower strike.
  fills    sold legs at mark - max($0.10, 1%), bought legs at mark + max($0.10, 1%)  (the backtest's slippage)
  stop     none since 18 Dec 2026: the wings cap the loss at about (5% of BTC - the credit) per BTC. Trades opened before the change keep the
           rule they opened with (a stop at 2x the credit on every completed 5-minute MARK candle; stored on the trade as "stop").
  expiry   every leg settles at Delta's settlement price of Saturday 17:30 IST.
  fees     Delta's fee of each product (rate x BTC index, capped at a share of the premium) + 18% GST, on entry and on exit or settlement.
  volatile (owner, 29 Dec 2026, "more secure") NO TRADE when BTC's 30-day realised volatility at the entry is above 55.2% (VOL_LINE); half the lots from
           22 to 28 Dec 2026. Measured on Delta's BTCUSD hourly closes: the standard deviation of the last 720 hourly returns, per year. When it
           cannot be read within an hour of the entry there is no trade either. Trades opened before keep their full size.
  close    (owner, 30 Dec 2026, "Safer 2") held to the 17:30 settlement: nothing to buy back, Delta settles the four options. It earned more in all three years of the
           backtest than the 17:04 close it replaced, with a smaller drop at the same size. From 24 to 29 Dec 2026 trades were closed at 17:04 ("close" on the trade).
  fair     (owner, 1 Jan 2027, "Fair Premium") NO TRADE when the premium is thin: the IV of the sold put and call at the entry must be at least 70% (FAIR_LINE) of the
           volatility index (Deribit DVOL, the hour that closed at 21:30). The IV comes from what buyers pay at that moment (the best bids); when the bot did not see the
           entry live, from Delta's 21:30 marks. Not readable within an hour: no trade. What was read stays on the trade (iv, dvol, prem). Open trades keep their own rule and size.
  size     capital x leverage / 2 / BTC index for each option (satfly.size: the leverage counts both sold options), whole lots, fixed when the trade opens;
           a changed size applies from the next Friday. The capital and the leverage are those of the page (one size for everything on it).

Beside that "rule" result it records a "market" view: the live best bid / ask at the moment the bot sees the entry (sold at the bid,
bought at the ask) and again when the stop fires (sold legs bought back at the ask, wings sold at the bid). This is the honest test the
backtest could not do: whether the rule's prices could really be traded. The market view is only there for weeks the bot saw live.

Because the rule is a replay of public history, a restart loses nothing: the trade is rebuilt from Delta's candles. A week whose entry
the bot did not see live (like the first week, 4 Dec 2026, started on 5 Dec) has the rule view only and is labelled so.
"""
import asyncio
import logging
import math
import statistics
import time
import urllib.parse
from datetime import date, datetime, timedelta, timezone

from core import db, iso, now_utc

log = logging.getLogger("satpaper")
IST = timezone(timedelta(hours=5, minutes=30))
GST = 0.18
STOP = None                     # no stop: hold to settlement (owner, 18 Dec 2026). Trades opened before carry stop=2.0 (LEGACY_STOP).
LEGACY_STOP = 2.0
LATE = 0                        # how long before the expiry the trade ends: 0 = held to the 17:30 settlement (owner, 30 Dec 2026, Safer 2; closed at 17:04 before). Option Picks is skipped on such a Saturday.
CLOSED = "Close 17:04"          # only for a trade that was opened with a "close" time (24-29 Dec 2026)
WING = 0.05
VOL_LINE, VOL_SHARE = 0.552, 0.0  # no trade when the 30-day realised volatility is above the line (owner, 29 Dec 2026; half size since 22 Dec)
VERSION, FAIR_LINE = "Fair Premium", 0.70      # owner, 1 Jan 2027: the entry IV against the volatility index
FULL = f"Saturday Fly: {VERSION}"
FAIR_LIVE = 180                 # the live bids count as the entry's premium for three minutes after its 21:35 price
STEP = 300                      # 5-minute candles, as the backtest
TICK = 60                       # the loop's pace inside the trading window
COLL, EVENTS, STATE = "satpaper_trades", "satpaper_events", "satpaper_state"
DEFAULTS = {"enabled": True, "capital": 4000.0, "leverage": 25.0, "keep_free_pct": 0.0}      # 25x since 1 Jan 2027 (Fair Premium), 13x before (Safer 2), 10x until 29 Dec 2026
SIZE_V = 4                      # 1 Jan 2027, Fair Premium: a leverage saved before is not used any more, the capital saved since 29 Dec stays. Older sizes (the bot's own $1,000, 10% kept free) are not used at all
FIRST_EXPIRY = date(2026, 12, 5)
NAME = "Saturday Fly · paper"

slip_sell = lambda m: max(m - max(0.10, 0.01 * m), 0.0)
slip_buy = lambda m: m + max(0.10, 0.01 * m)


def fee1(px, notional, taker, cap, day):
    taker = taker or (0.00015 if day < date(2025, 12, 11) else 0.0001)
    cap = cap or (0.05 if day < date(2025, 12, 11) else 0.035)
    return min(taker * notional, cap * max(px, 0.0)) * (1 + GST)


def times(sat):
    """(entry ts = Friday 21:30 IST, expiry ts = Saturday 17:30 IST) of the Saturday expiry `sat`."""
    st = int(datetime(sat.year, sat.month, sat.day, 12, 0, tzinfo=timezone.utc).timestamp())
    return st - 72000, st


def week_of(now):
    """The Saturday expiry the bot works on at `now`: from Friday 21:30 IST it is that Saturday, until the next Friday 21:30."""
    n = now.astimezone(IST)
    sat = (n + timedelta(days=(5 - n.weekday()) % 7)).date()
    et, _ = times(sat)
    return sat if n.timestamp() >= et else sat - timedelta(days=7)


def nearest(prods, typ, target, t):
    best = None
    for sym, p in prods.items():
        if p["type"] != typ or (p.get("launch") and p["launch"] > t):
            continue
        dd = abs(p["k"] - target)
        if best is None or dd < best[0] or (dd == best[0] and p["k"] < prods[best[1]]["k"]):
            best = (dd, sym)
    return best[1] if best else None


def choose(prods, spot, et):
    """The four legs by the rule, [(side, sym)] with side -1 = sell, +1 = buy; None when a strike is missing."""
    legs = [(-1, nearest(prods, "P", spot, et)), (-1, nearest(prods, "C", spot, et)), (1, nearest(prods, "P", spot * (1 - WING), et)), (1, nearest(prods, "C", spot * (1 + WING), et))]
    if any(s is None for _, s in legs) or legs[0][1] == legs[2][1] or legs[1][1] == legs[3][1]:
        return None
    return legs


def run(day, et, st, spot, legs, prods, series, now_ts, settle=None, lots=None, stop=STOP, close=None, late=None):
    """The rule's trade from public prices up to `now_ts`: pure, so the backtest and the bot are the same code.
    legs: [(side, sym)]; series: {sym: {candle start ts: close}}. Returns the state per 1 BTC per leg and, with lots, in dollars.
    close: only for a trade opened under the 17:04 rule (24-29 Dec 2026): closed at this time at the 1-minute marks `late` ({sym: mark}) instead of being held to the 17:30 settlement;
    five minutes later the last 5-minute marks are used when they never came."""
    marks = [series[sym].get(et) for _, sym in legs]
    if any(m is None for m in marks):
        return {"status": "waiting", "why": "no mark price at 21:30 yet"}
    sgn = [1 if side < 0 else -1 for side, _ in legs]
    fills = [slip_sell(m) if side < 0 else slip_buy(m) for (side, _), m in zip(legs, marks)]
    credit = sum(s * f for s, f in zip(sgn, fills))
    if credit <= 0:
        return {"status": "skipped", "why": "no net credit: the wings cost more than the sold legs bring in", "marks": marks, "fills": fills}
    last, kind, exits, xt, t, value_now, t_now = list(marks), None, None, None, et + STEP, None, et
    while t < st and t + STEP <= min(now_ts, close or now_ts):                    # only completed candles
        cur = [series[sym].get(t, last[i]) for i, (_, sym) in enumerate(legs)]
        last = cur
        value_now, t_now = sum(s * m for s, m in zip(sgn, cur)), t
        if stop and value_now >= stop * credit - 1e-9:
            kind, xt = "Stop", t + STEP
            exits = [slip_buy(m) if side < 0 else slip_sell(m) for (side, _), m in zip(legs, cur)]
            break
        t += STEP
    if kind is None and close and now_ts >= close:
        at = [late[sym] for _, sym in legs] if late and all(sym in late for _, sym in legs) else last if now_ts >= close + 300 else None
        if at:
            kind, xt, exits = CLOSED, close, [slip_buy(m) if side < 0 else slip_sell(m) for (side, _), m in zip(legs, at)]
    if kind is None and not close and now_ts >= st:
        if settle is None:
            return _money({"status": "settling", "why": "waiting for Delta's settlement price", "marks": marks, "fills": fills, "credit": credit, "value_now": value_now, "t_now": t_now, "stop": stop}, lots, spot)
        kind, xt = "Settle", st
        exits = [max(prods[sym]["k"] - settle, 0.0) if prods[sym]["type"] == "P" else max(settle - prods[sym]["k"], 0.0) for _, sym in legs]
    entry_fee = sum(fee1(f, spot, prods[sym].get("taker"), prods[sym].get("cap"), day) for (_, sym), f in zip(legs, fills))
    if kind is None:
        return _money({"status": "open", "marks": marks, "fills": fills, "credit": credit, "value_now": value_now if value_now is not None else sum(s * m for s, m in zip(sgn, marks)),
                       "t_now": t_now, "stop": stop, "stop_value": stop * credit if stop else None, "last_marks": last, "entry_fee_btc": entry_fee}, lots, spot, entry_fee=entry_fee)
    gross = sum(s * (f - x) for s, f, x in zip(sgn, fills, exits))
    fees = sum(fee1(f, spot, prods[sym].get("taker"), prods[sym].get("cap"), day) + fee1(x, spot if kind != "Settle" else settle, prods[sym].get("taker"), prods[sym].get("cap"), day)
               for (_, sym), f, x in zip(legs, fills, exits))
    return _money({"status": "closed", "exit": kind, "exit_ts": xt, "marks": marks, "fills": fills, "exits": exits, "credit": credit, "settle": settle, "gross_btc": gross, "fees_btc": fees,
                   "cost_close": sum(s * x for s, x in zip(sgn, exits)), "stop": stop, "stop_value": stop * credit if stop else None, "entry_fee_btc": entry_fee}, lots, spot, entry_fee=entry_fee)


def _money(r, lots, spot, entry_fee=None):
    if lots:
        q = lots * 0.001
        r["lots"], r["btc"] = lots, round(q, 3)
        if "gross_btc" in r:
            r.update(gross=round(r["gross_btc"] * q, 2), fees=round(r["fees_btc"] * q, 2), net=round((r["gross_btc"] - r["fees_btc"]) * q, 2))
        if r.get("credit") is not None:
            r["credit_usd"] = round(r["credit"] * q, 2)
        if r["status"] == "open" and r.get("value_now") is not None:
            r["pnl_now"] = round((r["credit"] - r["value_now"]) * q - (entry_fee or 0.0) * q, 2)     # at marks, entry fees paid, before closing costs
        if r.get("credit") is not None and entry_fee is not None and r.get("stop"):
            # the loss if the stop fires: the four legs cost stop x the credit, plus 1% slippage on the way out, plus the entry fees twice over (exit fees about the same)
            r["stop_loss_usd"] = round(-(r["stop"] * 1.01 - 1) * r["credit"] * q - 2 * (entry_fee or 0.0) * q, 2)
    return r


def size(settings, spot, legs=None, fills=None):
    """Lots of each option: the backtest's own rule (satfly.size), so the page, the practice trade and the signal always say the same number."""
    import satfly
    lots = int(round(satfly.size(settings["capital"], settings["leverage"], spot) / 0.001)) if spot else 0
    return lots, {"lots": lots, "capital_used": round(2 * lots * 0.001 * spot / type_leverage(settings["leverage"]), 2) if spot else 0.0}


def type_leverage(total):
    """The leverage to type on Delta: the next step at which the margin of the sold options takes at most 90% of the capital, so the protection and the fees can still be paid."""
    return next((x for x in (5, 10, 12, 15, 20, 25, 30, 40, 50, 75, 100, 150, 200) if total / x <= 0.9 + 1e-9), 200)


# ---------------------------------------------------------------- the volatile week: no trade
def realised_vol(closes):
    """Yearly volatility from hourly closes in time order (the backtest's measure: population standard deviation of the log returns x sqrt(8760))."""
    xs = [c for c in closes if c and c > 0]
    if len(xs) < 700:
        return None
    return statistics.pstdev([math.log(b / a) for a, b in zip(xs, xs[1:])]) * math.sqrt(8760)


def share_of(rv):
    """1 = trade, 0 = no trade this week: above the line, or when the volatility could not be read (the careful side)."""
    return VOL_SHARE if rv is None or rv > VOL_LINE else 1.0


def entry_iv(put, call, spot, k_put, k_call, hours):
    """The one yearly volatility at which the put and the call together are worth put + call (Black-Scholes, no interest), or None. Pure."""
    if not (put and call and spot and k_put and k_call and hours and hours > 0) or put + call <= max(k_put - spot, 0.0) + max(spot - k_call, 0.0):
        return None
    root, cdf = math.sqrt(hours / 8760.0), lambda x: 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))

    def worth(v):
        s = v * root
        d = lambda k: (math.log(spot / k) + s * s / 2.0) / s
        a, b = d(k_call), d(k_put)
        return spot * cdf(a) - k_call * cdf(a - s) + k_put * cdf(s - b) - spot * cdf(-b)
    lo, hi = 0.005, 5.0
    if worth(hi) < put + call:
        return None
    for _ in range(60):
        mid = (lo + hi) / 2.0
        lo, hi = (mid, hi) if worth(mid) < put + call else (lo, mid)
    return (lo + hi) / 2.0


def fair_of(iv, dvol):
    """The entry IV as a share of the volatility index (dvol in points, as 57.9), or None."""
    return iv * 100.0 / dvol if iv and dvol else None


def gate(rv, iv, dvol):
    """Does the rule trade this week? (share, reason, why): 1 = trade, 0 = no trade. reason None, "wild", "thin" or "unread" (the careful side). Pure."""
    if rv is None:
        return 0.0, "unread", "BTC's 30-day volatility could not be read"
    if rv > VOL_LINE:
        return 0.0, "wild", f"Volatile week: BTC's 30-day volatility is {rv:.1%}, above {VOL_LINE:.1%}"
    f = fair_of(iv, dvol)
    if f is None:
        return 0.0, "unread", "The premium or the volatility index could not be read"
    if f < FAIR_LINE - 1e-9:
        return 0.0, "thin", f"Thin premium: the entry IV is {iv:.1%}, {f:.0%} of the volatility index ({dvol:.1f}), and it needs {FAIR_LINE:.0%}"
    return 1.0, None, f"Calm week and a fair premium: the entry IV is {iv:.1%}, {f:.0%} of the volatility index ({dvol:.1f})"


async def _premium(sat, et, st, spot, legs, prods, now_ts):
    """What the sold put and call bring at the entry: the best bids while the entry is fresh, else Delta's marks of the 21:30 candle. {put, call, spot, hours, src} or None."""
    (_, p), (_, c) = legs[0], legs[1]
    if now_ts <= et + STEP + FAIR_LIVE:
        import optpicks as op
        try:
            ch = await op.chain(sat)
            a, b = (ch.get(p) or {}), (ch.get(c) or {})
            if a.get("bid") and b.get("bid") and a.get("spot"):
                return {"put": a["bid"], "call": b["bid"], "spot": a["spot"], "hours": round((st - now_ts) / 3600.0, 4), "src": "bid"}
        except Exception as e:
            log.warning("satpaper bids at the entry: %s", e)
    m = [(await _candles("MARK:" + s, et, et)).get(et) for s in (p, c)]
    return {"put": m[0], "call": m[1], "spot": spot, "hours": (st - et - STEP) / 3600.0, "src": "mark"} if all(m) else None


async def _index_at(t):
    """The volatility index at time t: the close of the last full hour (the One Trade Plan's own reading)."""
    import solo
    return await solo._dvol(t)


def lots_with(lots, share):
    return int(math.floor((lots or 0) * (share if share is not None else 1.0) + 1e-9))


async def vol30(t):
    """BTC's 30-day realised volatility at time t: the 721 hourly BTCUSD closes known by then. None when Delta does not answer with enough of them."""
    import optpicks as op
    h = int(t) // 3600 * 3600
    c = await op.candles("BTCUSD", "1h", h - 721 * 3600, h - 3600)
    return realised_vol([c[k][3] for k in sorted(c) if h - 721 * 3600 <= k <= h - 3600])


_VOL = {"at": 0.0, "v": None}
_FAIR = {"at": 0.0, "v": None}


async def fair_now(now=None):
    """The next entry's IV and the volatility index at the prices of now, kept for 30 seconds: {iv, dvol, fair}, or {} when Delta has not listed those options yet. For the pages and the call; the bot reads its own at the entry."""
    if _FAIR["v"] is not None and time.monotonic() - _FAIR["at"] < 30:
        return _FAIR["v"]
    now = now or datetime.now(IST)
    sat = week_of(now - timedelta(minutes=10)) + timedelta(days=7)
    st, out = times(sat)[1], {}
    if st - now.timestamp() < 72 * 3600:
        import optpicks as op
        import solo
        try:
            ch = await op.chain(sat)
            spot = next((x["spot"] for x in ch.values() if x.get("spot")), None)
            k = min({x["k"] for x in ch.values()}, key=lambda z: (abs(z - spot), z)) if spot else None
            got = {x["type"]: x.get("bid") for x in ch.values() if x["k"] == k}
            iv, dv = entry_iv(got.get("P"), got.get("C"), spot, k, k, (st - now.timestamp()) / 3600.0), await solo._dvol_now(now.timestamp())
            out = {"iv": round(iv, 4) if iv else None, "dvol": dv, "fair": round(fair_of(iv, dv), 4) if fair_of(iv, dv) else None}
        except Exception as e:
            log.warning("satpaper premium now: %s", e)
    _FAIR.update(at=time.monotonic(), v=out)
    return out


async def vol_now():
    """Today's reading for the pages, re-read every 10 minutes: the volatility and the size the next Friday would get if it stayed there."""
    if time.monotonic() - _VOL["at"] > 600 or _VOL["v"] is None:
        try:
            rv = await vol30(datetime.now(IST).timestamp())
            if rv is not None:
                _VOL.update(at=time.monotonic(), v=round(rv, 4))
        except Exception as e:
            log.warning("satpaper volatility: %s", e)
    rv = _VOL["v"]
    f = await fair_now()
    share, reason, why = gate(rv, f.get("iv"), f.get("dvol"))
    pending = rv is not None and reason == "unread"                       # calm so far; the premium cannot be read yet
    return {"rv30": rv, "line": VOL_LINE, "iv": f.get("iv"), "dvol": f.get("dvol"), "fair": f.get("fair"), "fair_line": FAIR_LINE, "pending": pending, "reason": reason,
            "why": "BTC is calm enough. The premium is read when Delta lists the options" if pending else why, "share": None if rv is None else 1.0 if pending else share}


# ---------------------------------------------------------------- Delta's public API
async def _json(path):
    import optpicks as op
    return await op._json(path)


async def _candles(sym, s, e):
    r = (await _json(f"/v2/history/candles?resolution=5m&symbol={urllib.parse.quote(sym)}&start={int(s)}&end={int(e)}")).get("result") or []
    return {int(c["time"]): float(c["close"]) for c in r}


async def _products(sat, settled):
    import optpicks as op
    out = await op.products(sat, "expired" if settled else "live")
    if settled and not out:
        out = await op.products(sat, "live")
    return out


async def settings():
    s = await db[STATE].find_one({"_id": "settings"}) or {}
    if s.get("size_v") != SIZE_V:
        s = {"enabled": s.get("enabled", True), **({"capital": s["capital"]} if s.get("size_v") in (2, 3) and s.get("capital") else {})}
    return {k: s.get(k, v) for k, v in DEFAULTS.items()}


async def save_settings(patch, who):
    clean = {}
    for k, v in (patch or {}).items():
        if k == "enabled":
            clean[k] = bool(v)
        elif k in ("capital", "leverage", "keep_free_pct"):
            try:
                x = float(v)
            except (TypeError, ValueError):
                raise ValueError(f"{k.replace('_', ' ')} must be a number")
            if not math.isfinite(x) or x < 0 or (k != "keep_free_pct" and x <= 0) or (k == "keep_free_pct" and x >= 90) or (k == "leverage" and x > 200):
                raise ValueError("Capital and leverage must be above 0 (leverage at most 200), capital kept free between 0% and 90%")
            clean[k] = x
    if not clean:
        raise ValueError("Nothing to change")
    if set(clean) - {"enabled"}:
        cur = await settings()
        clean = {**{k: cur[k] for k in ("capital", "leverage", "keep_free_pct")}, **clean, "size_v": SIZE_V}
    await db[STATE].update_one({"_id": "settings"}, {"$set": clean}, upsert=True)
    await event(f"Settings changed by {who}: " + ", ".join(f"{k} = {v:g}" if not isinstance(v, bool) else f"{k} = {'on' if v else 'off'}" for k, v in clean.items() if k in ("enabled", "capital", "leverage")), "info")


async def event(text, level="info", sat=None):
    await db[EVENTS].insert_one({"at": iso(now_utc()), "text": text, "level": level, "expiry": sat.isoformat() if sat else None})


async def _market(sat, legs, side_open=True):
    """Live best bid / ask of the four legs: the price a market order would get now. None when a leg has no quote."""
    import optpicks as op
    ch = await op.chain(sat)
    out = []
    for side, sym in legs:
        x = ch.get(sym) or {}
        px = (x.get("bid") if side < 0 else x.get("ask")) if side_open else (x.get("ask") if side < 0 else x.get("bid"))
        if not px:
            return None
        out.append({"sym": sym, "bid": x.get("bid"), "ask": x.get("ask"), "mark": x.get("mark"), "px": px})
    return out


async def step(now=None):
    """One pass of the bot for the current week. Safe to call any number of times: everything is rebuilt from Delta's history."""
    now = now or datetime.now(IST)
    sat = week_of(now)
    if sat < FIRST_EXPIRY:
        return None
    et, st = times(sat)
    key = sat.isoformat()
    doc = await db[COLL].find_one({"_id": key}) or {"_id": key, "expiry": key}
    if doc.get("status") in ("closed", "skipped"):
        return doc
    cfg = await settings()
    if "legs" not in doc:
        if not cfg["enabled"]:
            return doc
        if now.timestamp() < et + STEP:
            return doc
        idx = await _candles(".DEXBTUSD", et, et)
        spot = idx.get(et)
        if spot is None:
            return doc
        prods = await _products(sat, now.timestamp() >= st)          # after the expiry Delta lists these options as expired
        legs = choose(prods, spot, et)
        if not legs:
            doc.update(status="skipped", why="the strikes the rule needs were not listed at 21:30", spot=spot)
            await db[COLL].replace_one({"_id": key}, doc, upsert=True)
            await event(f"{key}: skipped, the strikes the rule needs were not listed at 21:30", "warn", sat)
            return doc
        try:
            rv = await vol30(et)
        except Exception as e:
            log.warning("satpaper volatility at entry: %s", e)
            rv = None
        if rv is None and now.timestamp() < et + 3600:
            return doc                                                  # ask again on the next pass; the prices stay those of 21:30
        prem = dv = iv = None
        if rv is not None and rv <= VOL_LINE:                            # a volatile week needs no second look
            try:
                prem, dv = await _premium(sat, et, st, spot, legs, prods, now.timestamp()), await _index_at(et + STEP)
            except Exception as e:
                log.warning("satpaper premium at entry: %s", e)
            iv = entry_iv(prem["put"], prem["call"], prem["spot"], prods[legs[0][1]]["k"], prods[legs[1][1]]["k"], prem["hours"]) if prem else None
            if (iv is None or dv is None) and now.timestamp() < et + 3600:
                return doc
        share, reason, why = gate(rv, iv, dv)
        doc.update(version=VERSION, iv=iv, dvol=dv, fair=fair_of(iv, dv), prem=prem, reason=reason, spot=spot, entry_ts=et, legs=[[side, sym, prods[sym]["k"], prods[sym]["type"], prods[sym].get("taker"), prods[sym].get("cap")] for side, sym in legs],
                   seen_live=now.timestamp() < et + 3 * STEP, created=iso(now_utc()), settings=cfg, stop=STOP, close=st - LATE if LATE else None, rv30=rv, share=share)         # the rule the trade opens with stays with it
        if not doc["share"]:                                            # a volatile week (owner, 29 Dec 2026) or a thin premium (1 Jan 2027): no trade, and the reason is kept
            doc.update(status="skipped", why=why, legs_not_traded=doc.pop("legs"), lots=0)
            await db[COLL].replace_one({"_id": key}, doc, upsert=True)
            await event(f"{key}: no trade. {why}", "info", sat)
            return doc
    legs = [(l[0], l[1]) for l in doc["legs"]]
    prods = {l[1]: {"k": l[2], "type": l[3], "taker": l[4], "cap": l[5]} for l in doc["legs"]}
    series = {}
    for _, sym in legs:
        series[sym] = await _candles("MARK:" + sym, et, min(st, now.timestamp()))
    settle, close, late = None, doc.get("close"), None                  # no "close": the trade settles at 17:30
    if close and now.timestamp() >= close:
        import mtplan
        late = await mtplan.late_marks([s_ for _, s_ in legs], close, now.timestamp())
    if not close and now.timestamp() >= st:
        p = await _products(sat, True)
        settle = next((x["settle"] for x in p.values() if x.get("settle")), None)
    stop = doc["stop"] if "stop" in doc else LEGACY_STOP                 # trades from before 18 Dec 2026 were opened under the 2x stop
    r = run(sat, et, st, doc["spot"], legs, prods, series, now.timestamp(), settle, stop=stop, close=close, late=late)
    if r["status"] == "waiting":
        return doc
    if "lots" not in doc and r.get("fills"):
        lots, calc = size(doc.get("settings") or cfg, doc["spot"], [(s, sym, prods[sym]["k"]) for s, sym in legs], r["fills"])
        share = doc.get("share", 1.0)
        full, lots = lots, lots_with(lots, share)
        doc.update(lots=lots, lots_full=full, capital_used=round((calc.get("capital_used") or 0.0) * (lots / full if full else 0.0), 2), size_note=None if lots else "the capital does not buy 1 lot")
        if doc.get("seen_live"):                         # the price a market order would have got, at the moment the bot saw the entry
            try:
                doc["market_entry"] = await _market(sat, legs, True)
            except Exception as e:
                doc["market_entry"] = None
                log.warning("market quotes at entry: %s", e)
        how = "" if "share" not in doc else (f" (30-day volatility " + (f"{doc['rv30']:.1%}" if doc.get("rv30") is not None else "could not be read") + f", line {VOL_LINE:.1%}" + (f"; entry IV {doc['iv']:.1%}, {doc['fair']:.0%} of the volatility index" if doc.get("fair") else "") + ")")
        await event(f"{key}: paper trade opened, {lots} lots per leg{how}. Sold {prods[legs[0][1]]['k']:,.0f} put and call, bought {prods[legs[2][1]]['k']:,.0f} put and "
                    f"{prods[legs[3][1]]['k']:,.0f} call. Credit ${r['credit'] * lots * 0.001:,.2f}" + ("" if doc.get("seen_live") else " (rebuilt from Delta's history: the bot was not running at 21:30)"), "info", sat)
    r = run(sat, et, st, doc["spot"], legs, prods, series, now.timestamp(), settle, doc.get("lots"), stop=stop, close=close, late=late)
    was = doc.get("status")
    doc.update(status=r["status"], rule=r, checked=iso(now_utc()))
    if r["status"] == "closed" and r["exit"] in ("Stop", CLOSED) and doc.get("seen_live") and "market_exit" not in doc and now.timestamp() <= r["exit_ts"] + 2 * STEP:
        try:
            doc["market_exit"] = await _market(sat, legs, False)
        except Exception:
            doc["market_exit"] = None
    if r["status"] == "skipped":
        doc["why"] = r["why"]
    await db[COLL].replace_one({"_id": key}, doc, upsert=True)
    if r["status"] != was and r["status"] == "closed":
        how = "closed by the stop (the rule this trade opened with)" if r["exit"] == "Stop" else "closed at 17:04: the sold options bought back, the wings sold" if r["exit"] == CLOSED else f"settled at {r['settle']:,.1f}"
        await event(f"{key}: {how}. Net ${r.get('net', 0):+,.2f} on {doc.get('lots', 0)} lots", "good" if r.get("net", 0) > 0 else "warn", sat)
    elif r["status"] != was and r["status"] == "skipped":
        await event(f"{key}: skipped, {r['why']}", "warn", sat)
    return doc


# ---------------------------------------------------------------- the skipped weeks, followed in the background (owner, 2 Jan 2027: "keep back working for skipped trade also ... helpful for future decision")
SHADOW_EVERY = 300
_SHADOW = {"at": 0.0}


async def shadow(now=None):
    """What a skipped week would have made: the same strikes, prices, fees and settlement as a real week, kept on the skipped document as "shadow". It is never a trade: the week stays "skipped", so no
    record, no fund and no bot counts it. Safe to call any number of times; a restart loses nothing."""
    now = now or datetime.now(IST)
    async for d in db[COLL].find({"status": "skipped", "legs_not_traded": {"$exists": True}, "shadow.status": {"$nin": ["closed", "skipped"]}}).sort("_id", -1).limit(4):
        sat = date.fromisoformat(d["expiry"])
        et, st = times(sat)
        raw = d["legs_not_traded"]
        legs, prods = [(l[0], l[1]) for l in raw], {l[1]: {"k": l[2], "type": l[3], "taker": l[4], "cap": l[5]} for l in raw}
        series = {s: await _candles("MARK:" + s, et, min(st, now.timestamp())) for _, s in legs}
        settle = None
        if now.timestamp() >= st:
            settle = next((x["settle"] for x in (await _products(sat, True)).values() if x.get("settle")), None)
        lots = size(d.get("settings") or await settings(), d["spot"])[0]
        r = run(sat, et, st, d["spot"], legs, prods, series, now.timestamp(), settle, lots)
        if r["status"] == "waiting":
            continue
        new = {"shadow": r, "shadow_lots": lots}
        if d.get("iv") is None:                                         # a volatile week was skipped before its premium was read: kept here only to learn from it
            try:
                iv, dv = entry_iv(r["marks"][0], r["marks"][1], d["spot"], raw[0][2], raw[1][2], (st - et - STEP) / 3600.0), d.get("dvol") or await _index_at(et + STEP)
                new.update(iv=iv, dvol=dv, fair=fair_of(iv, dv))
            except Exception as e:
                log.warning("satpaper skipped week, premium: %s", e)
        await db[COLL].update_one({"_id": d["_id"], "status": "skipped"}, {"$set": new})


def skipped_view(d):
    """One skipped week for the page, per 1 BTC per leg, or None when its strikes are not known. Pure."""
    r, legs = d.get("shadow") or {}, d.get("legs_not_traded") or []
    if not legs:
        return None
    done = r.get("gross_btc") is not None
    now_btc = r["credit"] - r["value_now"] - (r.get("entry_fee_btc") or 0.0) if r.get("status") == "open" and r.get("value_now") is not None else None
    return {"day": d["expiry"], "reason": d.get("reason") or ("wild" if d.get("rv30") is not None else "unread"), "spot": d.get("spot"), "body": legs[0][2], "wing_put": legs[2][2], "wing_call": legs[3][2], "credit": _r(r.get("credit")),
            "settle": r.get("settle"), "rv30": d.get("rv30"), "iv": d.get("iv"), "dvol": d.get("dvol"), "status": r.get("status") or "waiting", "net_btc": _r(r["gross_btc"] - r["fees_btc"]) if done else None, "now_btc": _r(now_btc),
            "checked_ist": datetime.fromtimestamp(r["t_now"] + STEP, IST).strftime("%a %H:%M") if now_btc is not None and r.get("t_now") else None, "live": True}


def in_window(now):
    sat = week_of(now)
    et, st = times(sat)
    return et <= now.timestamp() <= st + 2 * 86400         # trading window plus time to get the settlement price


HEARTBEAT = {"computed_at": None, "error": None}  # for Data Health: when the bot last finished a pass (23 Dec 2026). No rule reads it. (STATE is the settings collection.)


def _wake():
    """Tell the Option Bot that a pass is done, so it does not wait for its own next look. Never an error here."""
    try:
        import optbot
        optbot.WAKE.set()
    except Exception:
        pass


def pace(now_ts):
    """Seconds to the next pass: every 5 seconds from 21:34:30 to 21:39 on Friday, when the entry's 5-minute price comes in, else every minute. Only how soon
    the bot looks, never what it decides (23 Dec 2026, so the Option Bot is not kept waiting)."""
    et, st = times(week_of(datetime.fromtimestamp(now_ts, IST) + timedelta(minutes=10)))
    return 5 if et + 270 <= now_ts < et + 540 else TICK


async def loop():
    await asyncio.sleep(30)
    while True:
        now = datetime.now(IST)
        try:
            doc = await db[COLL].find_one({"_id": week_of(now).isoformat()}) or {}
            if in_window(now) and doc.get("status") not in ("closed", "skipped"):
                await step(now)
            _wake()
            if time.monotonic() - _SHADOW["at"] > SHADOW_EVERY:
                _SHADOW["at"] = time.monotonic()
                try:
                    await shadow(now)
                except Exception:
                    log.exception("satpaper skipped week")              # only for information: it never stops the bot
            HEARTBEAT.update(computed_at=iso(now_utc()), error=None)      # outside its trading window the bot has nothing to do: the pass still counts as alive
        except Exception as e:
            HEARTBEAT["error"] = str(e)[:160]
            log.exception("satpaper step failed")
        await asyncio.sleep(pace(time.time()))


# ---------------------------------------------------------------- the page
def _view(doc):
    r = doc.get("rule") or {}
    legs = doc.get("legs") or []
    names = ("Sell ATM put", "Sell ATM call", "Buy put wing", "Buy call wing")
    q = (doc.get("lots") or 0) * 0.001
    rows = []
    for i, l in enumerate(legs):
        side = "SELL" if l[0] < 0 else "BUY"
        m_in = (doc.get("market_entry") or [None] * 4)[i] if doc.get("market_entry") else None
        m_out = (doc.get("market_exit") or [None] * 4)[i] if doc.get("market_exit") else None
        rows.append({"label": names[i], "side": side, "symbol": l[1], "strike": l[2], "mark_entry": _r(r.get("marks", [None] * 4)[i]), "fill": _r(r.get("fills", [None] * 4)[i]),
                     "mark_now": _r((r.get("last_marks") or [None] * 4)[i]) if r.get("status") == "open" else None,
                     "exit": _r((r.get("exits") or [None] * 4)[i]) if r.get("exits") else None, "market_in": m_in and m_in["px"], "market_out": m_out and m_out["px"]})
    out = {"expiry": doc.get("expiry"), "status": doc.get("status") or "waiting", "why": doc.get("why") or r.get("why"), "spot": doc.get("spot"), "lots": doc.get("lots"), "btc": round(q, 3),
           "capital": (doc.get("settings") or {}).get("capital"), "leverage": (doc.get("settings") or {}).get("leverage"), "capital_used": doc.get("capital_used"), "seen_live": doc.get("seen_live"),
           "legs": rows, "credit_per_btc": _r(r.get("credit")), "credit": r.get("credit_usd"), "stop_per_btc": _r(r.get("stop_value")),
           "max_cost_per_btc": max(legs[0][2] - legs[2][2], legs[3][2] - legs[0][2]) if legs else None,      # the wings cap the cost to close at the wider wing
           "cost_now_per_btc": _r(r.get("value_now")), "checked_ist": datetime.fromtimestamp(r["t_now"] + STEP, IST).strftime("%a %H:%M") if r.get("t_now") else None,
           "pnl_now": r.get("pnl_now"), "exit": r.get("exit"), "exit_ist": datetime.fromtimestamp(r["exit_ts"], IST).strftime("%a %-d %b %H:%M") if r.get("exit_ts") else None,
           "settle": r.get("settle"), "gross": r.get("gross"), "fees": r.get("fees"), "net": r.get("net"),
           "keep_free_pct": (doc.get("settings") or {}).get("keep_free_pct"), "share": doc.get("share", 1.0), "rv30": doc.get("rv30"), "lots_full": doc.get("lots_full"), "iv": doc.get("iv"), "dvol": doc.get("dvol"), "fair": doc.get("fair"), "version": doc.get("version")}
    out["rule_stop"] = doc["stop"] if "stop" in doc else (LEGACY_STOP if legs else STOP)
    out["close_ts"] = doc.get("close")
    timed = bool(doc.get("close"))
    out["rule_label"] = ("closed at 17:04, no stop (the rule this trade opened with)" if timed else "held to the 17:30 settlement, no stop") if out["rule_stop"] is None else f"stop at {out['rule_stop']:g}x the credit (the rule this trade opened with)"
    if legs and r.get("credit"):
        k, kp, kc = legs[0][2], legs[2][2], legs[3][2]
        stop = r.get("stop_value")
        # where BTC would be at the stop if it got there in a straight line at expiry: a guide, the real trigger is the cost to close on the
        # 5-minute marks, which also moves with time and volatility. Only for trades that have a stop.
        out["stop_loss"] = r.get("stop_loss_usd") if stop else None
        out["stop_btc"] = [round(max(k - stop, kp), 0), round(min(k + stop, kc), 0)] if stop else None
        out["far_loss"] = round(-((max(k - kp, kc - k) - r["credit"]) * q + 2 * (r.get("entry_fee_btc") or 0.0) * q), 2) if q else None
        # per 1 BTC per leg, for display-time sizing (owner, 14 Dec 2026): the page re-sizes to any capital and leverage, the bot keeps its own
        fills = r.get("fills") or [None] * 4
        day = date.fromisoformat(doc["expiry"]) if doc.get("expiry") else datetime.now(IST).date()
        try:
            fees4 = sum(2 * fee1(f, doc.get("spot") or 0.0, l[4] if len(l) > 4 else None, l[5] if len(l) > 5 else None, day) for l, f in zip(legs, fills))
        except Exception:
            fees4 = 2 * (r.get("entry_fee_btc") or 0.0)
        out["need_extra_btc"] = round((fills[2] or 0.0) + (fills[3] or 0.0) + fees4, 4)       # wings paid in full + fees on all four legs, per 1 BTC
        out["gross_btc"] = _r(r.get("gross_btc")); out["fees_btc"] = _r(r.get("fees_btc"))
        out["net_btc"] = _r(r["gross_btc"] - r["fees_btc"]) if r.get("gross_btc") is not None else None
        out["pnl_now_btc"] = _r(r["credit"] - r["value_now"] - (r.get("entry_fee_btc") or 0.0)) if r.get("status") == "open" and r.get("value_now") is not None else None
    if doc.get("market_entry") and q:
        sgn = [1 if l[0] < 0 else -1 for l in legs]
        cr = sum(s * m["px"] for s, m in zip(sgn, doc["market_entry"]))
        out["market_credit"] = round(cr * q, 2)
        out["market_vs_rule"] = round(cr / r["credit"], 4) if r.get("credit") else None
        if r.get("status") == "closed" and (r["exit"] == "Settle" or doc.get("market_exit")):
            exits = r["exits"] if r["exit"] == "Settle" else [m["px"] for m in doc["market_exit"]]
            day = date.fromisoformat(doc["expiry"])
            fees = sum(fee1(m["px"], doc["spot"], l[4], l[5], day) + fee1(x, doc["spot"] if r["exit"] != "Settle" else r["settle"], l[4], l[5], day) for l, m, x in zip(legs, doc["market_entry"], exits))
            out["market_net"] = round((sum(s * (m["px"] - x) for s, m, x in zip(sgn, doc["market_entry"], exits)) - fees) * q, 2)
            out["market_net_btc"] = round(sum(s * (m["px"] - x) for s, m, x in zip(sgn, doc["market_entry"], exits)) - fees, 4)
    return out


def skipped_weeks(docs):
    """Every skipped week since April 2024, newest first: the backtest's, and the practice bot's own in their place once it ran."""
    import satfly
    own = {v["day"]: v for v in (skipped_view(d) for d in docs if d.get("status") == "skipped") if v}
    traded = {d["expiry"] for d in docs if d.get("status") != "skipped"}                       # weeks the bot traded under an earlier rule: they are in its journal, and today's rule would skip them, so they count here and say so
    old = {x["day"]: {**{k: x.get(k) for k in ("day", "reason", "spot", "body", "wing_put", "wing_call", "credit", "settle", "rv30", "iv", "dvol", "net_btc")}, "status": "closed", "live": False, "traded": x["day"] in traded} for x in satfly.history().get("skipped") or [] if x.get("net_btc") is not None}
    return [v for _, v in sorted({**old, **own}.items(), reverse=True)]


def _r(x):
    return round(x, 2) if isinstance(x, (int, float)) else x


async def dashboard():
    now = datetime.now(IST)
    cfg = await settings()
    cur = week_of(now)                                          # its entry has passed
    nxt = cur + timedelta(days=7)
    docs = [d async for d in db[COLL].find({}).sort("_id", -1).limit(200)]
    current = next((d for d in docs if d["_id"] == cur.isoformat()), None)
    closed = [d for d in reversed(docs) if d.get("status") == "closed"]
    journal, cum, cum_m = [], 0.0, 0.0
    for d in closed:
        v = _view(d)
        cum += v.get("net") or 0.0
        cum_m += v.get("market_net") or 0.0
        journal.append({**{k: v[k] for k in ("expiry", "spot", "lots", "credit", "exit", "exit_ist", "settle", "gross", "fees", "net", "seen_live")}, "strikes": [l["strike"] for l in v["legs"]],
                        "market_net": v.get("market_net"), "cumulative": round(cum, 2),
                        **{k: v.get(k) for k in ("credit_per_btc", "gross_btc", "fees_btc", "net_btc", "need_extra_btc", "market_net_btc", "capital", "leverage", "keep_free_pct", "share", "rv30", "iv", "dvol", "fair", "version")}})
    nets = [j["net"] for j in journal if j["net"] is not None]
    entry_next = datetime.fromtimestamp(times(nxt)[0], IST)
    events = [{k: e.get(k) for k in ("at", "text", "level")} async for e in db[EVENTS].find({}).sort("at", -1).limit(30)]
    return {"name": NAME, "version": VERSION, "full_name": FULL, "paper_only": True, "settings": cfg, "now_ist": now.strftime("%a %-d %b %H:%M"), "current": _view(current) if current and current.get("legs") else
            ({"expiry": current["_id"], "status": current.get("status"), "why": current.get("why")} if current else None),
            "vol": await vol_now(), "next_entry": entry_next.strftime("%a %-d %b %Y, 21:30 IST"), "hours_to_next": round((entry_next - now).total_seconds() / 3600, 2),
            "summary": {"trades": len(nets), "wins": sum(1 for x in nets if x > 0), "losses": sum(1 for x in nets if x <= 0), "net": round(sum(nets), 2), "best": max(nets) if nets else None,
                        "worst": min(nets) if nets else None, "market_net": round(cum_m, 2), "market_weeks": sum(1 for j in journal if j["market_net"] is not None)},
            "journal": list(reversed(journal)), "events": events, "skipped_weeks": skipped_weeks(docs),
            "rules": ["Target: none. Stop: none. The trade is held to Saturday 17:30 IST: Delta settles the four options by itself, there is nothing to buy back. The wings limit the loss.", "Every Friday 21:30 IST (prices of the 5-minute candle, known at 21:35): sell the put and the call at the strike nearest Delta's BTC index; buy the put nearest 5% below and the call nearest 5% above. Only strikes listed at 21:30.",
                      "Paper fills: sold legs at the mark less 1% (at least $0.10), bought legs at the mark plus 1%, as in the backtest.",
                      "HELD TO 17:30 (owner, 30 Dec 2026, Safer 2): no stop and no target; Delta settles at its own price on Saturday 17:30 IST. Option Picks (17:03) is skipped that Saturday. The wings cap the loss at about (5% of BTC - the credit) per BTC. Delta's fees with 18% GST on entry and settlement.",
                      "Lots = capital × leverage ÷ 2 ÷ BTC price × 1,000 on each option, fixed when the trade opens. The leverage counts the put and the call together.",
                      f"NO TRADE IN VOLATILE WEEKS (owner, 29 Dec 2026): when BTC's 30-day realised volatility at the entry is above {VOL_LINE:.1%} (Delta's BTCUSD hourly closes, per year). In the backtest 31 of 143 weeks were skipped.",
                      f"NO TRADE WITH A THIN PREMIUM (owner, 1 Jan 2027, {VERSION}): the IV of the sold put and call at the entry must be at least {FAIR_LINE:.0%} of the volatility index (Deribit DVOL). Read from the best bids at 21:35. In the backtest 40 more weeks were skipped.",
                      "Market view: the live best bid and ask when the bot saw the entry, to check whether the rule's prices could be traded.",
                      "Paper only: no keys, no orders."]}
