"""Capital Plan (owner, 31 Dec 2026; admin only): from the capital and the most the owner accepts to lose in one trade to the leverage, the lots and the
orders. It only calculates: no keys, no orders, nothing on a strategy page changes.

  per 1x     every tested trade of a strategy is worked out as a share of the capital at a leverage of 1x (fractions of a lot allowed), from the same
             history files the strategy pages use. "Crash" = what the trade loses when BTC jumps 10% up or down while it is open: its own strikes, its own
             protection, its credit and entry fees. The largest of all tested trades counts, not the average.
  leverage   the largest half step at which that crash loss stays inside the owner's limit, and never above the tested leverage of the strategy.
  One Trade Plan (Five Shield, 1 Jan 2027): its own loss limit already sets the lots of every trade, so nothing here goes above 10%. A smaller limit is the
             same share of every trade's lots: 5% = half. To use it, half the capital is typed on the plan's page. Its "leverage" here is the real size
             (everything sold / the capital) of the middle trade of the backtest, and "per 1x" is that size divided by it.
  lots       capital x leverage x the trade's part / sold options / BTC price, rounded down (1 lot = 0.001 BTC), as the strategies size themselves.
  orders     Delta's public order book now: the lots one order can sell at an average price at most 2% worse than its first 500 lots get (the backtests
             count 2% too), and buy as protection at most 10% worse (these options cost a few dollars). The smaller of the two counts,
             and only half of it, because offers can disappear in a fast market.
             More lots than that = several orders, one after the other. More than MAX_PARTS orders, or more lots than Delta allows in one option = too big."""
import asyncio
import logging
import math
import time
from datetime import date, datetime, timedelta

log = logging.getLogger("capplan")
KEYS = ("solo", "picks", "fly")
NAMES = {"picks": "Option Picks", "fly": "Saturday Fly"}
LINKS = {"solo": "/solo-plan", "picks": "/option-picks", "fly": "/saturday-sl2x"}
ON_DELTA = {"solo": 5, "picks": 25, "fly": 10}          # the leverage typed on Delta, only for the margin
TESTED = {"solo": 3.6, "picks": 25.0, "fly": 13.0}         # solo: the middle real size of the tested trades at its loss limit (tests/test_capplan.py)
JUMP = 0.10
LIMITS = {"solo": (3, 5, 8, 10), "picks": (5, 10, 15, 20, 25, 30), "fly": (5, 10, 15, 20, 25, 30)}
TOP = {"solo": 10.0}                                     # the loss limit the One Trade Plan itself keeps: solo.LIMIT
STEPS = ((4000, 25), (10000, 25), (25000, 20), (50000, 15), (100000, 10), (250000, 10))     # capital, the most to lose in one trade (% of the capital): smaller as the capital grows
STEPS_SOLO = ((4000, 10), (10000, 10), (25000, 10), (50000, 8), (100000, 6), (250000, 5))
WORSE, WORSE_WING, FIRST, COUNT, MAX_PARTS, POS_LIMIT = 0.02, 0.10, 500, 0.5, 5, 50000                                                # POS_LIMIT: Delta's position_size_limit of a BTC option (products API, 31 Dec 2026)
TTL = 30.0
_BASE, _BOOK, _LOCK = {}, {}, asyncio.Lock()


# ---------------------------------------------------------------- the tested trades, per 1x
def solo_rows(leverage=None):
    """The One Trade Plan's trades at its own size: (day, kind, result, crash loss, sold), as shares of the capital. leverage = the highest one of its page."""
    import solo
    c, out = solo.with_levs({**solo.DEFAULTS, "leverage": float(leverage or solo.DEFAULTS["leverage"])}), []
    for t in solo.backtest_data()["trades"]:
        part = t["part"] or 1.0
        q = c[solo.KINDS[t["kind"]]["lev"]] * part / t["nlegs"] / t["spot"]
        q = min(q, solo.LIMIT * part / t["jump"]) if t["jump"] > 0 else q
        out.append((t["day"], t["kind"], q * t["net_btc"], q * max(t["jump"], 0.0), q * t["nlegs"] * t["spot"] / part))
    return out


def _mid(v):
    v = sorted(v)
    return v[len(v) // 2]


def _rows(key):
    """(day, result, crash loss, part of the leverage on ONE sold option, sold), the figures as shares of the capital at 1x. sold is False on the days
    Option Picks only bought its protection: their small cost counts in the result, not in the number of trades."""
    out = []
    if key == "solo":
        x = TESTED["solo"]
        out = [(d, net / x, crash / x, sold / x, True) for d, _, net, crash, sold in solo_rows()]
    elif key == "picks":
        import closing
        for r in closing.history()["signal"]:
            u = 0.5 / r["price"]
            sold = [("P", r["kp"]), ("C", r["kc"])] if r["sold"] else []
            cash = (r["put"] + r["call"] if r["sold"] else 0.0) - (r["wing_cost"] or 0.0) - (r["fees"] or 0.0)
            out.append((r["day"], u * r["net"], u * _crash(r["price"], sold, [("P", r["wp"], 1.0), ("C", r["wc"], 1.0)], cash), 0.5, bool(r["sold"])))
    else:
        import satfly
        for t in satfly.history()["trades"]:
            u = 0.5 * (t.get("share") or 1.0) / t["spot"]
            sold, wings = [("P", t["body_put"]), ("C", t["body_call"])], [("P", t["wing_put"], 1.0), ("C", t["wing_call"], 1.0)]
            out.append((t["day"], u * (t["gross_btc"] - t["fees_btc"]), u * _crash(t["spot"], sold, wings, t["credit"] - t["fees_btc"]), u * t["spot"], True))
    return sorted(out)


def _crash(spot, sold, wings, cash):
    """Loss per 1 BTC (positive) if BTC jumps 10% up or down, the worse side; 0 when it still earns."""
    def side(s):
        pay = lambda typ, k: max(k - s, 0.0) if typ == "P" else max(s - k, 0.0)
        return sum(pay(a, k) for a, k in sold) - sum(sh * pay(a, k) for a, k, sh in wings) - cash
    return max(side(spot * (1 - JUMP)), side(spot * (1 + JUMP)), 0.0)


def base(key):
    """What one strategy did at a leverage of 1x, as shares of the capital."""
    if key not in _BASE:
        r = _rows(key)
        nets = [x[1] for x in r]
        eq = pk = dd = 0.0
        for v in nets:
            eq += v; pk = max(pk, eq); dd = max(dd, pk - eq)
        a, b = date.fromisoformat(r[0][0]), date.fromisoformat(r[-1][0])
        months = (b.year - a.year) * 12 + b.month - a.month + 1
        won, lost = sorted(x[1] for x in r if x[4] and x[1] > 0), [x[1] for x in r if x[4] and x[1] < 0]
        _BASE[key] = {"trades": sum(x[4] for x in r), "months": months, "month": sum(nets) / months, "worst": -min(nets), "fall": dd, "crash": max(x[2] for x in r), "part": max(x[3] for x in r),
                      "normal_win": won[len(won) // 2], "avg_loss": -sum(lost) / len(lost)}
    return _BASE[key]


def leverage_for(key, limit_pct):
    """The largest half step whose crash loss stays inside the limit; never above the tested leverage. 0 = the limit is too small."""
    if key in TOP:
        return round(TESTED[key] * min(limit_pct / TOP[key], 1.0), 4)
    x = math.floor(limit_pct / 100 / base(key)["crash"] * 2 + 1e-9) / 2
    return min(max(x, 0.0), TESTED[key])


def lots_for(capital, leverage, part, price):
    return int(math.floor(capital * leverage * part / price * 1000 + 1e-6)) if price and capital > 0 and leverage > 0 else 0


def sizes(key):
    """The positions of a strategy: (name, part of the leverage on one sold option, sold options, options bought on all the lots). The largest ones;
    for the One Trade Plan the middle size of each trade, because its loss limit gives other lots every day."""
    if key == "solo":
        import solo
        rows, x = solo_rows(), TESTED["solo"]
        S = {k: _mid([r[4] for r in rows if r[1] in kinds]) / x for k, kinds in (("up", ("day_up",)), ("range", ("day_range",)), ("two", ("night", "down")))}
        up, rng = solo.KINDS["day_up"]["name"], solo.KINDS["day_range"]["name"]
        from solocalc import SPEC
        a, b = SPEC["day_up"]["legs"][0][2], SPEC["day_range"]["legs"][0][2]
        return [(up, S["up"], [("P", a)], [("P", round(a - solo.WINGS["day_up"], 4))]), (rng, S["range"], [("P", b)], [("P", round(b - solo.WINGS["day_range"], 4))]),
                ("Night Strangle, Down Strangle", S["two"] / 2, [("P", -0.04), ("C", 0.04)], [])]
    if key == "picks":
        return [(NAMES[key], 0.5, [("P", 0.0), ("C", 0.0)], [("P", -0.015), ("C", 0.015)])]
    return [(NAMES[key], 0.5, [("P", 0.0), ("C", 0.0)], [("P", -0.05), ("C", 0.05)])]


# ---------------------------------------------------------------- Delta's order book (public, read-only)
def takes(rows, worse=WORSE):
    """Lots one order can trade at an average price at most `worse` away from what its first 500 lots get (one tiny best offer does not count).
    rows = [(price, lots)], best first; for a buy and for a sale."""
    rows = [(p, q) for p, q in rows if p > 0 and q > 0]
    if not rows:
        return 0
    got = cash = 0.0
    for p, q in rows:
        x = min(q, FIRST - got)
        got += x; cash += x * p
        if got >= FIRST:
            break
    ref = cash / got
    sign = 1 if len(rows) < 2 or rows[-1][0] < rows[0][0] else -1                                  # +1 a sale (prices fall), -1 a purchase (prices rise)
    edge = ref * (1 - sign * worse)
    lots = cash = 0.0
    for p, q in rows:
        if sign * (p - edge) >= 0:
            lots += q; cash += p * q
            continue
        x = min(q, max((cash - edge * lots) / (edge - p), 0.0))                    # the part of this price that brings the average to the edge
        lots += x
        if x < q:
            break
        cash += p * q
    return int(lots + 1e-6)


def site_limit(key):
    """The most lots of one option the strategy's own page and bot count with; None = no limit."""
    if key == "picks":
        import closing
        return closing.MAX_LOTS
    return None


def orders(lots, room, cap=None):
    """(how many orders, status) for a number of lots and the lots one order can trade."""
    if lots <= 0:
        return 0, "none"
    if cap and lots > cap:
        return None, "site"
    if lots > POS_LIMIT:
        return None, "big"
    if room is None:
        return None, "unknown"
    n = math.ceil(lots / room) if room else None
    return (n, "one" if n == 1 else "split") if n and n <= MAX_PARTS else (n, "big")


def next_expiry(now):
    """Today's options until 16:30 IST, tomorrow's after that."""
    d = now.date()
    return d if now.hour * 60 + now.minute < 16 * 60 + 30 else d + timedelta(days=1)


async def book():
    """{(side, type, distance): {strike, lots one order can trade}} for the strikes nearest to each distance, for the next expiry. Kept for 30 seconds."""
    async with _LOCK:
        if _BOOK.get("v") and time.monotonic() - _BOOK["at"] < TTL:
            return _BOOK["v"]
        import optpicks as op
        from core import IST
        now = datetime.now(IST)
        d = next_expiry(now)
        ch = await op.chain(d)
        spot = next((v["spot"] for v in ch.values() if v.get("spot")), None)
        want = sorted({(side, *x) for k in KEYS for _, _, sold, bought in sizes(k) for side, legs in (("sell", sold), ("buy", bought)) for x in legs})
        near = {}
        for side, typ, off in want:
            c = [(abs(v["k"] / spot - 1 - off), s) for s, v in ch.items() if v["type"] == typ] if spot else []
            if c and min(c)[0] < 0.01:
                near[(side, typ, off)] = min(c)[1]

        async def one(sym):
            try:
                r = (await op._json(f"/v2/l2orderbook/{sym}?depth=200")).get("result") or {}
                f = lambda side: [(float(x["price"]), float(x["size"])) for x in r.get(side) or []]
                return sym, {"sell": takes(f("buy")), "buy": takes(f("sell"), WORSE_WING)}                  # to sell: the buyers' side of the book; to buy: the sellers' side
            except Exception as e:
                log.warning("order book %s: %s", sym, e)
                return sym, None
        room = dict(await asyncio.gather(*(one(s) for s in sorted(set(near.values())))))
        v = {"price": spot, "expiry": d.isoformat(), "at": now.strftime("%H:%M"), "legs": {k: {"k": ch[s]["k"], "room": (room.get(s) or {}).get(k[0])} for k, s in near.items()}}
        _BOOK.update(at=time.monotonic(), v=v)
        return v


# ---------------------------------------------------------------- the page
def table(key, capital, leverage, bk):
    out = []
    for name, part, legs, wings in sizes(key):
        lots = lots_for(capital, leverage, part, (bk or {}).get("price"))
        book_ = (bk or {}).get("legs") or {}
        seen = [book_.get((side, *x)) for side, xs in (("sell", legs), ("buy", wings)) for x in xs]
        room = None if any(s is None or s["room"] is None for s in seen) else int(min(s["room"] for s in seen) * COUNT)
        n, st = orders(lots, room, site_limit(key)) if (bk or {}).get("price") else (None, "unknown")
        out.append({"name": name, "lots": lots, "options": len(legs), "leverage": round(leverage * part * len(legs), 2), "room": room, "orders": n, "status": st, "each": math.ceil(lots / n) if n else None})
    return out


def money(key, capital, leverage):
    b = base(key)
    return {"month": round(capital * leverage * b["month"]), "worst": round(capital * leverage * b["worst"]), "fall": round(capital * leverage * b["fall"]), "crash": round(capital * leverage * b["crash"]),
            "crash_pct": leverage * b["crash"]}


def on_delta(key, capital, leverage):
    """How much of the capital has to be on Delta: the margin of the largest position at the leverage typed on Delta (ON_DELTA), plus one and a half crash losses. The rest can stay in the bank."""
    big = max(part * len(legs) for _, part, legs, _ in sizes(key)) * leverage
    need = capital * min(1.0, big / ON_DELTA[key] + 1.5 * leverage * base(key)["crash"])
    return int(min(capital, math.ceil(need / 100) * 100))


def plan(key, capital, limit_pct, bk, now=None):
    b, lev = base(key), leverage_for(key, limit_pct)
    steps = []
    for cap, lim in STEPS_SOLO if key == "solo" else STEPS:
        l2 = leverage_for(key, lim)
        rows = table(key, cap, l2, bk)
        big = max(rows, key=lambda r: r["lots"])
        parts = [r["orders"] for r in rows]
        steps.append({"capital": cap, "limit": lim, "leverage": l2, "lots": big["lots"], "orders": None if any(p is None for p in parts) else max(parts), "status": next((s for s in ("big", "site", "unknown", "split", "one", "none") if any(r["status"] == s for r in rows)), "none"),
                      "month": round(cap * l2 * b["month"]), "crash": round(cap * l2 * b["crash"]), "on_delta": on_delta(key, cap, l2)})
    out = {"key": key, "capital": capital, "limit": limit_pct, "leverage": lev, "capped": lev >= TESTED[key], "tested": TESTED[key], "link": LINKS[key], **money(key, capital, lev), "on_delta": on_delta(key, capital, lev),
           "normal_win": round(capital * lev * b["normal_win"], 1), "avg_loss": round(capital * lev * b["avg_loss"], 1), "wins_per_loss": round(b["avg_loss"] / b["normal_win"], 1), "trades": b["trades"], "months": b["months"],
           "rows": table(key, capital, lev, bk), "steps": steps}
    if now:
        out["now"] = {**now, "crash_pct": max(r[3] for r in solo_rows(now["leverage"]))} if key == "solo" else {**now, **money(key, now["capital"], now["leverage"])}
    if key in TOP:
        out.update(top=TOP[key], type_capital=int(round(capital * lev / TESTED[key])))      # the capital to type on the strategy's page: its bot then takes this share of the lots
    return out


async def current(key):
    """The practice size of the strategy as it is set on its page."""
    if key == "solo":
        import solo
        s = await solo.settings()
    elif key == "picks":
        import closing
        s = await closing.settings()
    else:
        import satpaper
        s = await satpaper.settings()
    return {"capital": s["capital"], "leverage": s["leverage"]}


async def view(key, capital, limit_pct):
    if key not in KEYS:
        raise ValueError("Choose a strategy")
    try:
        bk = await book()
    except Exception as e:
        log.warning("Delta's order book: %s", e)
        bk = None
    if not (bk or {}).get("price"):
        bk = None
    return {**plan(key, capital, limit_pct, bk, await current(key)), "price": (bk or {}).get("price"), "book": {k: bk[k] for k in ("expiry", "at")} if bk else None, "limits": LIMITS[key], "worse": WORSE, "max_parts": MAX_PARTS, "pos_limit": POS_LIMIT, "site_limit": site_limit(key)}
