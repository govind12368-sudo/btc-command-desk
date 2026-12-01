"""Capital & Lot Calculator (owner's spec, 1 Dec 2026; admin only).

Sizes one trade of Saturday SL 2x (iron fly, 4 legs) or Option Picks (short straddle, 2 legs) for a capital and a leverage, and shows
lots, premium, stop level, planned loss, largest loss and a fee estimate. It only calculates: nothing here places an order or touches
an account. Margin is NOT calculated here: Delta has no public API that returns the margin for a position before it is placed, so the
owner types the figure from Delta's order ticket and the page only subtracts it from the free balance.

Rules (the same as the two journals):
  size          BTC per leg = capital x leverage / reference price, rounded DOWN to 0.001 BTC (1 lot). Option Picks gives half the
                capital to each leg.
  fills         sell = mark - max($0.10, 1% of mark); buy = mark + max($0.10, 1% of mark).
                Option Picks sell prices are rounded down to Delta's $0.10 tick, as in its journal (that is how $85.1 and $59.9 come out).
  fees          per leg per side: min(rate x BTC x reference price, cap x premium of the leg), + 18% GST.
"""
import math
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_DOWN

IST = timezone(timedelta(hours=5, minutes=30))
LOT = 0.001
GST = 0.18
DEFAULT_LEVERAGE = {"saturday": 10, "picks": 25}
LEVERAGES = [1, 2, 3, 5, 10, 15, 20, 25]
NAMES = {"saturday": "Saturday SL 2x", "picks": "Option Picks"}
PUT_MIN = 20.0            # Option Picks: no trade when the put's mark is below this
WING_PCT = 0.05           # Saturday: wings nearest to 5% below / above the index
BIG_SIZE = 0.5            # Saturday: above this size the wings are usually thinner than the order
BID_GAP = 0.10            # Option Picks price check (under test): bid more than 10% below the mark


def fee_rates(day=None):
    day = day or datetime.now(IST).date()
    return (0.00015, 0.05) if day < date(2025, 12, 11) else (0.0001, 0.035)


def size_btc(capital, leverage, price):
    """ROUNDDOWN(capital x leverage / price, 3). Decimal, so 0.676 never comes out as 0.675 through float error."""
    if not (capital > 0 and leverage > 0 and price > 0):
        return 0.0
    return float((Decimal(str(capital)) * Decimal(str(leverage)) / Decimal(str(price))).quantize(Decimal("0.001"), rounding=ROUND_DOWN))


def lots(btc):
    return int(round(btc / LOT))


def slip(mark):
    return max(0.10, 0.01 * mark)


def sell_price(mark, tick=False):
    p = max(mark - slip(mark), 0.0)
    return math.floor(p * 10 + 1e-7) / 10 if tick else p


def buy_price(mark):
    return mark + slip(mark)


def fee(btc, ref, premium_per_btc, rates):
    rate, cap = rates
    return min(rate * btc * ref, cap * max(premium_per_btc, 0.0) * btc) * (1 + GST)


def _num(v):
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def calc(inp, day=None):
    strategy = inp.get("strategy") if inp.get("strategy") in NAMES else "saturday"
    mode = "compounded" if inp.get("mode") == "compounded" else "fixed"
    lev = _num(inp.get("leverage")) or DEFAULT_LEVERAGE[strategy]
    capital = _num(inp.get("balance") if mode == "compounded" else inp.get("capital")) or 0.0
    price = _num(inp.get("price")) or 0.0
    rates = fee_rates(day)
    warn, missing = [], []
    out = {"strategy": strategy, "name": NAMES[strategy], "mode": mode, "capital": capital, "leverage": lev, "price": price, "default_leverage": DEFAULT_LEVERAGE[strategy],
           "fee_rate": rates[0], "fee_cap": rates[1], "trade": False, "warnings": warn, "legs": [], "missing": missing,
           "price_label": "Delta BTC index at Friday 21:30 IST" if strategy == "saturday" else "Delta BTC futures at 17:00 IST"}
    if lev > DEFAULT_LEVERAGE[strategy]:
        warn.append({"level": "red", "text": "Above the backtested leverage – not tested"})
    if capital <= 0:
        missing.append("the current account balance" if mode == "compounded" else "the capital")
    if price <= 0:
        missing.append("the BTC reference price")
    share = capital / 2 if strategy == "picks" else capital
    btc = size_btc(share, lev, price)
    out.update(btc=btc, lots=lots(btc), capital_per_leg=share, notional=round(btc * price, 2))
    if capital > 0 and price > 0 and btc <= 0:
        warn.append({"level": "red", "text": "Capital too small for 1 lot"})
        out["no_trade"] = "Capital too small for 1 lot"
    (saturday if strategy == "saturday" else picks)(inp, out, btc, price, rates, warn, missing)
    # margin: typed from Delta's order ticket, never computed here
    req, free = _num(inp.get("margin_required")), _num(inp.get("free_balance"))
    m = {"required": req, "free_balance": free, "free_after": None}
    if req is not None and free is not None:
        m["free_after"] = round(free - req, 2)
        if free - req < 2 * req:
            warn.append({"level": "red", "text": "Free margin after entry is less than 2 × the required margin"})
    out["margin"] = m
    rate = _num(inp.get("usd_inr"))
    out["usd_inr"] = rate if rate and rate > 0 else None
    out["trade"] = bool(btc > 0 and not missing and not out.get("no_trade"))
    return out


def _row(leg, side, strike, mark, fill, btc, used=True):
    return {"leg": leg, "side": side, "strike": strike, "mark": mark, "fill": round(fill, 2) if fill is not None else None, "btc": btc if used else 0.0,
            "lots": lots(btc) if used else 0, "value": round(fill * btc, 2) if (used and fill is not None) else None, "used": used}


def saturday(inp, out, btc, index, rates, warn, missing):
    body, pw, cw = _num(inp.get("body_strike")), _num(inp.get("put_wing_strike")), _num(inp.get("call_wing_strike"))
    marks = [_num(inp.get(k)) for k in ("put_mark", "call_mark", "put_wing_mark", "call_wing_mark")]
    out["targets"] = {"body": index, "put_wing": index * (1 - WING_PCT), "call_wing": index * (1 + WING_PCT)} if index > 0 else None
    if None in (body, pw, cw):
        missing.append("the three strikes")
    if any(m is None or m < 0 for m in marks):
        missing.append("the four mark prices")
    f = [None if m is None else (sell_price(m) if i < 2 else buy_price(m)) for i, m in enumerate(marks)]
    out["legs"] = [_row("Put", "SELL", body, marks[0], f[0], btc), _row("Call", "SELL", body, marks[1], f[1], btc),
                   _row("Put wing", "BUY", pw, marks[2], f[2], btc), _row("Call wing", "BUY", cw, marks[3], f[3], btc)]
    out["order_rule"] = "Buy both wings FIRST, then sell the body. Never sell the body without the wings."
    out["stop_rule"] = "Close ALL FOUR legs when the cost to buy back the whole position reaches 2 × the total credit."
    if missing:
        return
    credit = f[0] + f[1] - f[2] - f[3]
    total = credit * btc
    out.update(credit_per_btc=round(credit, 2), total=round(total, 2), total_label="Total credit", stop_cost=round(2 * total, 2), planned_loss=round(total, 2))
    if credit <= 0:
        warn.append({"level": "red", "text": "No credit – do not trade"})
        out["no_trade"] = "No credit – do not trade"
        return
    width = max(body - pw, cw - body)
    out["max_loss"] = round((width - credit) * btc, 2)
    out["max_loss_pct"] = out["max_loss"] / out["capital"] if out["capital"] else None
    if btc > BIG_SIZE:
        warn.append({"level": "amber", "text": "Size large vs typical wing liquidity – use limit orders"})
    entry = sum(fee(btc, index, p, rates) for p in f)
    # a stop buys the body back and sells the wings; each leg's fee is at most rate x BTC x index
    out["fees"] = {"entry": round(entry, 2), "stop_max": round(4 * rates[0] * btc * index * (1 + GST), 2), "settle_max": round(rates[0] * btc * index * (1 + GST), 2),
                   "settle_note": "At settlement only a leg that ends in the money pays a fee (one body leg, unless BTC ends beyond a wing)."}


def picks(inp, out, btc, fut, rates, warn, missing):
    strike = _num(inp.get("body_strike"))
    pm, cm = _num(inp.get("put_mark")), _num(inp.get("call_mark"))
    out["targets"] = {"body": fut} if fut > 0 else None
    if strike is None:
        missing.append("the strike")
    if pm is None or cm is None or pm < 0 or cm < 0:
        missing.append("the put and call mark prices")
    ps = sell_price(pm, tick=True) if pm is not None else None
    cs = sell_price(cm, tick=True) if cm is not None else None
    out["legs"] = [_row("Put", "SELL", strike, pm, ps, btc), _row("Call", "SELL", strike, cm, cs, btc),
                   _row("Put wing", "BUY", None, None, None, btc, used=False), _row("Call wing", "BUY", None, None, None, btc, used=False)]
    out["stop_rule"] = "Each leg on its own: buy that leg back when its 1-minute mark reaches 2 × its sell price. The other leg stays open."
    out["max_loss"] = None
    out["max_loss_text"] = "Not capped (no wings)"
    if pm is not None and pm < PUT_MIN:
        warn.append({"level": "red", "text": "Skip today (put mark below $20)"})
        out["no_trade"] = "Skip today (put mark below $20)"
    for name, mark, bid in (("Put", pm, _num(inp.get("put_bid"))), ("Call", cm, _num(inp.get("call_bid")))):
        if mark and bid is not None and bid < mark * (1 - BID_GAP):
            warn.append({"level": "amber", "text": f"{name}: bid too far below mark – skip (under test)"})
    if missing:
        return
    total = (ps + cs) * btc
    out.update(credit_per_btc=round(ps + cs, 2), total=round(total, 2), total_label="Premium collected", put_stop=round(2 * ps, 2), call_stop=round(2 * cs, 2),
               planned_loss_put=round(ps * btc, 2), planned_loss_call=round(cs * btc, 2), planned_loss=round(total, 2))
    entry = fee(btc, fut, ps, rates) + fee(btc, fut, cs, rates)
    out["fees"] = {"entry": round(entry, 2), "stop_put": round(fee(btc, fut, buy_price(2 * ps), rates), 2), "stop_call": round(fee(btc, fut, buy_price(2 * cs), rates), 2),
                   "settle_max": round(rates[0] * btc * fut * (1 + GST), 2), "settle_note": "At settlement only the leg that ends in the money pays a fee."}


# ---------------------------------------------------------------- live values from Delta's public API (no keys)
def next_saturday(now=None):
    """The Saturday expiry (17:30 IST) the next Friday-21:30 entry is for; on a Saturday before 17:30 it is today."""
    now = now or datetime.now(IST)
    d = now.date()
    ahead = (5 - d.weekday()) % 7
    if ahead == 0 and (now.hour, now.minute) >= (17, 30):
        ahead = 7
    return d + timedelta(days=ahead)


def picks_day(now=None):
    now = now or datetime.now(IST)
    return now.date() + timedelta(days=1 if (now.hour, now.minute) >= (17, 30) else 0)


def nearest(chain, typ, target):
    best = None
    for sym, c in chain.items():
        if c["type"] != typ or c.get("mark") is None:
            continue
        d = abs(c["k"] - target)
        if best is None or d < best[0] or (d == best[0] and c["k"] < chain[best[1]]["k"]):
            best = (d, sym)
    return chain[best[1]] if best else None


def pick_live(strategy, chain, index, fut):
    """Strikes and marks for the calculator from a live chain. Returns None for a strategy whose strikes are not listed."""
    if strategy == "saturday":
        both = sorted({c["k"] for c in chain.values() if c["type"] == "P" and c.get("mark") is not None} & {c["k"] for c in chain.values() if c["type"] == "C" and c.get("mark") is not None})
        if not both or not index:
            return None
        body = min(both, key=lambda k: (abs(k - index), k))
        p, c = next(x for x in chain.values() if x["type"] == "P" and x["k"] == body), next(x for x in chain.values() if x["type"] == "C" and x["k"] == body)
        pw, cw = nearest(chain, "P", index * (1 - WING_PCT)), nearest(chain, "C", index * (1 + WING_PCT))
        if not pw or not cw:
            return None
        return {"price": index, "body_strike": body, "put_wing_strike": pw["k"], "call_wing_strike": cw["k"], "put_mark": p["mark"], "call_mark": c["mark"],
                "put_wing_mark": pw["mark"], "call_wing_mark": cw["mark"], "put_bid": p.get("bid"), "call_bid": c.get("bid")}
    both = sorted({c["k"] for c in chain.values() if c["type"] == "P" and c.get("mark") is not None} & {c["k"] for c in chain.values() if c["type"] == "C" and c.get("mark") is not None})
    if not both or not fut:
        return None
    k = min(both, key=lambda s: (abs(s - fut), s))
    p, c = next(x for x in chain.values() if x["type"] == "P" and x["k"] == k), next(x for x in chain.values() if x["type"] == "C" and x["k"] == k)
    return {"price": fut, "body_strike": k, "put_mark": p["mark"], "call_mark": c["mark"], "put_bid": p.get("bid"), "call_bid": c.get("bid")}


async def live(strategy):
    import optpicks as op
    strategy = strategy if strategy in NAMES else "saturday"
    now = datetime.now(IST)
    d = next_saturday(now) if strategy == "saturday" else picks_day(now)
    t = (await op._json("/v2/tickers/BTCUSD")).get("result") or {}
    index, fut = _num(t.get("spot_price")), _num(t.get("close")) or _num(t.get("mark_price"))
    chain = await op.chain(d)
    vals = pick_live(strategy, chain, index, fut)
    base = {"strategy": strategy, "expiry": d.isoformat(), "fetched_ist": now.strftime("%Y-%m-%d %H:%M:%S"), "index": index, "futures": fut, "strikes_listed": len(chain)}
    if not vals:
        return {**base, "ok": False, "price": index if strategy == "saturday" else fut,
                "note": f"Delta has not listed the options for {d.strftime('%a %-d %b %Y')} yet. The BTC price is filled in; type the strikes and marks when they are listed."}
    entry = datetime(d.year, d.month, d.day, 17, 0, tzinfo=IST) - (timedelta(hours=19, minutes=30) if strategy == "saturday" else timedelta(0))
    early = (entry - now).total_seconds() / 3600
    when = "Friday 21:30 IST" if strategy == "saturday" else "the close of the 17:00 IST minute"
    return {**base, "ok": True, **vals, "hours_to_entry": round(early, 2),
            "note": f"Live from Delta at {now.strftime('%H:%M:%S')} IST for the expiry on {d.strftime('%a %-d %b %Y')}. The trade is entered at {when}: fetch again then."
            + (f" That is about {early:.0f} hours away, so the premium shown now is larger than it will be at the entry." if early >= 1 else "")}
