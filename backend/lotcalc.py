"""Capital & Lot Calculator (admin only). Rebuilt 4 Dec 2026 from the owner's workbook sheet "Lot calculator"
(Lot_and_capital_calculator_Option_Picks_Saturday_SL2x.xlsx); tests/test_lotcalc.py checks this module against that sheet.

It sizes one trade of Option Picks (sell the ATM put and call) or Saturday SL 2x (sell the ATM put and call, buy a put and a call
about 5% away) for a capital, a capital to keep free, a leverage and the premium of each leg, and shows lots, capital per leg, the SL
and the target by the strategy rule, what each outcome pays, and the profit or loss for every BTC price at expiry (the chart).
It only calculates: nothing here places an order or touches an account.

Margin rule (read from seven of the owner's Delta order tickets on 4 Dec 2026, reproduced to the cent):
    funds to SELL 1 BTC of an option = BTC index / leverage + the fee for opening and closing (with GST)
    a bought option (the Saturday wings) is paid in full, plus the fee
Not known from those tickets: whether Delta lowers the margin of the sold legs once the wings are bought. This module assumes it does
not, so the Saturday lot count is on the safe side.

Rules:
  lots            Option Picks: half the usable capital on each leg, the same lots on both. Saturday: the same lots on all four legs.
                  usable capital = (capital - capital to keep free) x (1 - 0.2% buffer); lots are rounded DOWN (1 lot = 0.001 BTC).
  fee             per leg per side, per 1 BTC: min(rate x BTC index, cap x premium), + 18% GST.
  SL              Option Picks: each leg on its own, bought back at 2x its sell price (+1% slippage).
                  Saturday: ONE stop for the whole trade: close all four legs when put + call - wings costs 2x the net credit.
  target          no early exit in either rule: hold to expiry, every sold leg ends at $0 and the premium is kept.
"""
import math
import time
from datetime import date, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
LOT = 0.001
GST = 0.18
BUFFER = 0.002            # Delta's own 50% / 100% buttons leave about this much unused
SL_MULT = 2.0             # both strategies stop at 2x (the premium of the leg / the net credit)
SL_SLIP = 0.01            # the stop is filled 1% worse, as in the backtests
STRIKE_STEP = 200.0       # used only when no live strike is given
DEFAULT_LEVERAGE = {"saturday": 10, "picks": 25}
LEVERAGES = [1, 2, 3, 5, 10, 15, 20, 25]
NAMES = {"saturday": "Saturday SL 2x", "picks": "Option Picks"}
PUT_MIN = 20.0            # Option Picks: no trade when the put's mark is below this
WING_PCT = 0.05           # Saturday: wings nearest to 5% below / above the index
BID_GAP = 0.10            # price check (under test): bid more than 10% below the mark
LIVE_TTL = 10.0           # seconds a live answer is reused, so the page cannot hammer Delta
_LIVE = {}


def fee_rates(day=None):
    day = day or datetime.now(IST).date()
    return (0.00015, 0.05) if day < date(2025, 12, 11) else (0.0001, 0.035)


def _num(v):
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _strike(x):
    return math.floor(x / STRIKE_STEP + 0.5) * STRIKE_STEP          # half up, as MROUND in the workbook


def _lots(capital, need_per_btc):
    """Whole lots that fit, rounded down."""
    return int(math.floor(capital / need_per_btc / LOT + 1e-9)) if capital > 0 and need_per_btc > 0 else 0


def _moves(inp, span, n):
    """BTC moves from the strike for the chart; a caller can ask for its own list (the tests and the workbook rows do)."""
    own = inp.get("moves")
    if isinstance(own, (list, tuple)) and own:
        return [float(m) for m in own][:400]
    return [span * i / n for i in range(-n, n + 1)]


def _money(d):
    return {k: (round(v, 2) if isinstance(v, float) else v) for k, v in d.items()}


def calc(inp, day=None):
    strategy = inp.get("strategy") if inp.get("strategy") in NAMES else "picks"
    capital = max(_num(inp.get("capital")) or 0.0, 0.0)
    keep = min(max(_num(inp.get("keep_free")) or 0.0, 0.0), capital)
    lev = _num(inp.get("leverage")) or DEFAULT_LEVERAGE[strategy]
    price = _num(inp.get("price")) or 0.0
    rate, cap = fee_rates(day)
    fee1 = lambda px: min(rate * price, cap * max(px, 0.0)) * (1 + GST)         # one side, per 1 BTC
    warn, missing = [], []
    out = {"strategy": strategy, "name": NAMES[strategy], "capital": capital, "keep_free": keep, "leverage": lev, "price": price, "fee_rate": rate, "fee_cap": cap, "gst": GST,
           "sl_mult": SL_MULT, "ok": False, "warnings": warn, "missing": missing, "legs": [], "scenarios": [], "curve": []}
    if capital <= 0:
        missing.append("the capital")
    if price <= 0:
        missing.append("the BTC price")
    if not lev or lev <= 0:
        missing.append("the leverage")
    names = [("put", "the put premium"), ("call", "the call premium")] + ([("put_wing", "the put wing premium"), ("call_wing", "the call wing premium")] if strategy == "saturday" else [])
    prem = {k: _num(inp.get(k)) for k, _ in names}
    missing += [label for k, label in names if prem[k] is None or prem[k] <= 0]
    if missing:
        return out
    usable = (capital - keep) * (1 - BUFFER)
    k = _num(inp.get("strike")) or _strike(price)
    margin = price / lev
    out.update(strike=k, margin_per_btc=round(margin, 2), usable=round(usable, 2))
    (_saturday if strategy == "saturday" else _picks)(inp, out, prem, usable, k, margin, fee1, warn)
    if out["lots"] <= 0:
        warn.append({"level": "red", "text": "Capital too small for 1 lot"})
        return out
    out["ok"] = True
    out["capital_left"] = round(capital - out["capital_used"], 2)
    for sc in out["scenarios"]:
        sc["pct"] = sc["pnl"] / capital
    for p in out["curve"] + [out["now"]]:
        p["pct"] = round(p["pnl"] / capital, 5)
    return out


def _picks(inp, out, prem, usable, k, margin, fee1, warn):
    p, c = prem["put"], prem["call"]
    need = {"put": margin + 2 * fee1(p), "call": margin + 2 * fee1(c)}
    lots = min(_lots(usable / 2, need["put"]), _lots(usable / 2, need["call"]))
    q = lots * LOT
    legs = []
    for key, label, px in (("put", "Sell ATM put", p), ("call", "Sell ATM call", c)):
        sl = SL_MULT * px
        legs.append({"key": key, "label": label, "side": "SELL", "strike": k, "premium": px, "lots": lots, "btc": round(q, 3), "capital": q * need[key], "cash": q * px,
                     "fees": q * 2 * fee1(px), "sl_price": sl, "sl_loss": -q * (sl * (1 + SL_SLIP) - px) - q * (fee1(px) + fee1(sl)), "target_price": 0.0, "target_profit": q * px - q * fee1(px)})
    put, call = legs                                            # unrounded here, so the totals agree with the workbook to the cent
    out.update(lots=lots, btc=round(q, 3), legs=[_money(l) for l in legs], capital_used=round(put["capital"] + call["capital"], 2), credit_per_btc=round(p + c, 2), credit=round(q * (p + c), 2),
               fees=round(put["fees"] + call["fees"], 2), notional=round(2 * q * out["price"], 2), sl_note="Each leg has its own SL: buy that leg back when its price reaches 2× the price it was sold at. The other leg stays open.",
               target_note="No early exit: hold to the 17:30 IST expiry. Each sold leg ends at $0 and its premium is kept.",
               breakeven=[round(k - (p + c), 2), round(k + (p + c), 2)], best=round(put["target_profit"] + call["target_profit"], 2), worst=round(put["sl_loss"] + call["sl_loss"], 2))
    out["scenarios"] = [
        {"key": "target", "label": "Target on both legs", "note": "BTC ends at the strike: both legs expire at $0", "pnl": out["best"], "tone": "good"},
        {"key": "sl_put", "label": "SL on the put, target on the call", "note": "BTC falls: the put is bought back at its SL, the call expires at $0", "pnl": round(put["sl_loss"] + call["target_profit"], 2), "tone": "bad"},
        {"key": "sl_call", "label": "SL on the call, target on the put", "note": "BTC rises: the call is bought back at its SL, the put expires at $0", "pnl": round(call["sl_loss"] + put["target_profit"], 2), "tone": "bad"},
        {"key": "sl_both", "label": "SL on both legs", "note": "BTC swings both ways before expiry: the worst case by rule", "pnl": out["worst"], "tone": "bad"}]

    def leg_at(leg, px, intrinsic):
        if intrinsic >= leg["sl_price"]:
            return leg["sl_loss"], True
        return q * (px - intrinsic) - q * (fee1(px) + fee1(intrinsic)), False

    def point(move):
        s = k * (1 + move)
        pv, ps = leg_at(put, p, max(k - s, 0.0))
        cv, cs = leg_at(call, c, max(s - k, 0.0))
        what = "SL on the put, call expires at $0" if ps else "SL on the call, put expires at $0" if cs else "Target on both legs" if abs(s - k) < 1e-9 else \
            f"No SL: the put ends worth ${k - s:,.0f}" if s < k else f"No SL: the call ends worth ${s - k:,.0f}"
        return {"move": round(move, 6), "btc": round(s, 2), "pnl": round(pv + cv, 2), "put": round(pv, 2), "call": round(cv, 2), "what": what, "sl": bool(ps or cs)}

    # the chart reaches a little past the further SL, so both stops are always in view
    out["curve"] = [point(m) for m in _moves(inp, min(max(1.6 * SL_MULT * max(p, c) / k, 0.004), 0.06), 60)]
    out["now"] = point(out["price"] / k - 1)                    # if BTC ends exactly where it is now
    if p < PUT_MIN:
        warn.append({"level": "red", "text": f"Rule: skip today, the put is under ${PUT_MIN:.0f}"})
    _bid_check(inp, {"put": p, "call": c}, warn)


def _saturday(inp, out, prem, usable, k, margin, fee1, warn):
    p, c, wp, wc = prem["put"], prem["call"], prem["put_wing"], prem["call_wing"]
    price = out["price"]
    kp = _num(inp.get("put_wing_strike")) or _strike(price * (1 - WING_PCT))
    kc = _num(inp.get("call_wing_strike")) or _strike(price * (1 + WING_PCT))
    need = {"put": margin + 2 * fee1(p), "call": margin + 2 * fee1(c), "call_wing": wc + 2 * fee1(wc), "put_wing": wp + 2 * fee1(wp)}
    lots = _lots(usable, sum(need.values()))
    q = lots * LOT
    legs = []
    for key, label, side, strike, px in (("put", "Sell ATM put", "SELL", k, p), ("call", "Sell ATM call", "SELL", k, c), ("call_wing", "Buy call wing", "BUY", kc, wc), ("put_wing", "Buy put wing", "BUY", kp, wp)):
        sign = 1 if side == "SELL" else -1
        legs.append(_money({"key": key, "label": label, "side": side, "strike": strike, "premium": px, "lots": lots, "btc": round(q, 3), "capital": q * need[key], "cash": sign * q * px, "fees": q * 2 * fee1(px),
                            "sl_price": None, "sl_loss": None, "target_price": 0.0, "target_profit": sign * q * px - q * fee1(px)}))
    g = p + c - wp - wc                                           # net credit per 1 BTC
    credit = q * g
    fees = sum(q * 2 * fee1(x) for x in (p, c, wc, wp))
    sl_price = SL_MULT * g
    sl_loss = -credit * (SL_MULT * (1 + SL_SLIP) - 1) - fees
    best = credit - fees / 2
    wing = max(k - kp, kc - k)
    far = -((wing - g) * q + fees)
    out.update(lots=lots, btc=round(q, 3), legs=legs, put_wing_strike=kp, call_wing_strike=kc, capital_used=round(sum(l["capital"] for l in legs), 2), credit_per_btc=round(g, 2), credit=round(credit, 2), fees=round(fees, 2),
               notional=round(2 * q * price, 2), sl_price=round(sl_price, 2), sl_loss=round(sl_loss, 2),
               sl_note="One SL for the whole trade, not one per leg: add the prices of the sold put and call, take away the two wings. When that reaches the SL price, close all four legs.",
               target_note="No early exit: hold to the Saturday 17:30 IST expiry. The most it can make is the net credit, when BTC ends at the ATM strike.",
               breakeven=[round(k - g, 2), round(k + g, 2)], sl_zone=[round(k - sl_price, 2), round(k + sl_price, 2)], best=round(best, 2), worst=round(far, 2), far_wing_loss=round(far, 2))
    if g <= 0:
        warn.append({"level": "red", "text": "No net credit: the wings cost more than the sold legs bring in"})
    # the four legs can never cost more to close than the wing is wide: an SL price above that is never reached
    reach = g > 0 and sl_price < wing
    out["sl_reachable"] = reach
    out["scenarios"] = [{"key": "target", "label": "Target: BTC ends at the ATM strike", "note": "All four legs expire at $0: the most this trade can make", "pnl": round(best, 2), "tone": "good"}]
    if reach:
        out["scenarios"].append({"key": "sl", "label": "SL is hit: all four legs are closed", "note": "One net credit lost, plus slippage and fees. A fast move can make it larger", "pnl": round(sl_loss, 2), "tone": "bad"})
    else:
        out["sl_loss"] = None
        out["sl_note"] = (f"With these premiums the SL cannot be reached: 2× the net credit is ${sl_price:,.0f} per BTC, but the four legs can never cost more than the wing is wide (${wing:,.0f}). "
                          "The wings cap the loss before the stop.")
    out["scenarios"].append({"key": "far", "label": "BTC ends beyond the far wing" + (", SL missed" if reach else ""), "note": "The most one Saturday can lose", "pnl": round(far, 2), "tone": "bad"})
    def point(move):
        s = k * (1 + move)
        fv = max(k - s, 0.0) + max(s - k, 0.0) - max(s - kc, 0.0) - max(kp - s, 0.0)        # cost to close per 1 BTC at expiry
        hit = g > 0 and fv >= sl_price
        pnl = sl_loss if hit else (g - fv) * q - fees / 2 - (fees / 2 if fv > 0 else 0.0)
        what = "SL: the cost to close passed the SL price" if hit else "Target: all four legs expire at $0" if fv == 0 else "No SL: held to expiry with a profit" if fv < g else \
            "No SL: beyond the wing, the loss is capped" if (s <= kp or s >= kc) else "No SL: held to expiry with a loss"
        return {"move": round(move, 6), "btc": round(s, 2), "pnl": round(pnl, 2), "cost": round(fv, 2), "what": what, "sl": bool(hit)}

    out["curve"] = [point(m) for m in _moves(inp, min(max(1.3 * wing / k, 0.03), 0.15), 70)]
    out["now"] = point(price / k - 1)                           # if BTC ends exactly where it is now
    cap = out["capital"]
    if cap > 0 and -far / cap >= 0.4:
        warn.append({"level": "red" if -far / cap >= 0.75 else "amber", "text": f"One Saturday beyond the far wing would cost {-far / cap:.0%} of the capital"})
    _bid_check(inp, {"put": p, "call": c}, warn)


def _bid_check(inp, marks, warn):
    for key, name in (("put", "Put"), ("call", "Call")):
        bid = _num(inp.get(f"{key}_bid"))
        if bid is not None and marks[key] and bid < marks[key] * (1 - BID_GAP):
            warn.append({"level": "amber", "text": f"{name}: best bid is more than 10% under the premium typed (price check, under test)"})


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
        return {"price": index, "strike": body, "put_wing_strike": pw["k"], "call_wing_strike": cw["k"], "put": p["mark"], "call": c["mark"],
                "put_wing": pw["mark"], "call_wing": cw["mark"], "put_bid": p.get("bid"), "call_bid": c.get("bid")}
    both = sorted({c["k"] for c in chain.values() if c["type"] == "P" and c.get("mark") is not None} & {c["k"] for c in chain.values() if c["type"] == "C" and c.get("mark") is not None})
    if not both or not fut:
        return None
    k = min(both, key=lambda s: (abs(s - fut), s))
    p, c = next(x for x in chain.values() if x["type"] == "P" and x["k"] == k), next(x for x in chain.values() if x["type"] == "C" and x["k"] == k)
    # the strike is the one nearest the futures price (the Option Picks rule); the margin is on the index (Delta's order ticket)
    return {"price": index or fut, "strike": k, "put": p["mark"], "call": c["mark"], "put_bid": p.get("bid"), "call_bid": c.get("bid")}


async def live(strategy):
    """BTC index, strikes, marks and best bids from Delta's public API (no keys, read-only). Reused for a few seconds."""
    strategy = strategy if strategy in NAMES else "picks"
    hit = _LIVE.get(strategy)
    if hit and time.monotonic() - hit[0] < LIVE_TTL:
        return hit[1]
    out = await _live(strategy)
    _LIVE[strategy] = (time.monotonic(), out)
    return out


async def _live(strategy):
    import optpicks as op
    now = datetime.now(IST)
    d = next_saturday(now) if strategy == "saturday" else picks_day(now)
    t = (await op._json("/v2/tickers/BTCUSD")).get("result") or {}
    index, fut = _num(t.get("spot_price")), _num(t.get("close")) or _num(t.get("mark_price"))
    chain = await op.chain(d)
    vals = pick_live(strategy, chain, index, fut)
    base = {"strategy": strategy, "expiry": d.isoformat(), "expiry_label": d.strftime("%a %-d %b %Y"), "fetched_ist": now.strftime("%H:%M:%S"), "index": index, "futures": fut, "strikes_listed": len(chain)}
    if not vals:
        return {**base, "ok": False, "price": index or fut, "note": f"Delta has not listed the options for {d.strftime('%a %-d %b')} yet. The BTC price is live; type the premiums."}
    entry = datetime(d.year, d.month, d.day, 17, 0, tzinfo=IST) - (timedelta(hours=19, minutes=30) if strategy == "saturday" else timedelta(0))
    early = (entry - now).total_seconds() / 3600
    return {**base, "ok": True, **vals, "hours_to_entry": round(early, 2), "entry_label": "Friday 21:30 IST" if strategy == "saturday" else "17:00 IST",
            "note": (f"Entry is about {early:.0f} h away: premiums now are higher than they will be at the entry." if early >= 1 else "")}


# ---------------------------------------------------------------- the open Saturday trade: every week, Friday 21:30 IST to Saturday 17:30 IST
# Owner, 4-5 Dec 2026: first asked to see his open trade on the calculator's chart until its expiry, then "this work every Friday from 9:30 pm to
# Saturday 5:30 pm same like my open trade". So while a Saturday trade is open the calculator has a tab for it; outside that window it does not.
# This site holds no keys and reads no account. The four legs are built by the backtested rule at the entry (Delta's public index and mark
# prices at Friday 21:30 IST), and the owner can type his real fills over them. One small record per Saturday; no background job.
OPEN_COLL = "lotcalc_open_trades"
OPEN_DEFAULTS = {"capital": 1000.0, "leverage": 10, "lots": 83}
OPEN_LEGS = (("put_wing", "Buy put wing", "BUY", "P"), ("put", "Sell ATM put", "SELL", "P"), ("call", "Sell ATM call", "SELL", "C"), ("call_wing", "Buy call wing", "BUY", "C"))
# the owner's own fills of Fri 4 Dec 2026 (his Delta Positions screen, 21:36 IST)
OPEN_SEED = {"2026-12-05": {"source": "typed", "capital": 1000.0, "leverage": 10, "lots": 83, "entry_index": 51200.0,
                            "legs": {"put_wing": [48800.0, 275.0], "put": [51200.0, 944.0], "call": [51200.0, 864.0], "call_wing": [53800.0, 90.0]}}}


def open_window(now=None):
    """(entry, expiry) of the Saturday trade that is open now, else None. Open = Friday 21:30 IST up to Saturday 17:30 IST."""
    now = now or datetime.now(IST)
    sat = (now + timedelta(days=(5 - now.weekday()) % 7)).date()
    expiry = datetime(sat.year, sat.month, sat.day, 17, 30, tzinfo=IST)
    entry = expiry - timedelta(hours=20)
    return (entry, expiry) if entry <= now < expiry else None


def clean_trade(body, base=None):
    """The owner's typed fills, checked. ValueError with a plain reason when something does not fit an iron fly."""
    base = base or {}
    try:
        lots = int(float(body.get("lots")))
        capital = float(body.get("capital") or base.get("capital") or OPEN_DEFAULTS["capital"])
        leverage = float(body.get("leverage") or base.get("leverage") or OPEN_DEFAULTS["leverage"])
        legs = {k: [float(body["legs"][k]["strike"]), float(body["legs"][k]["entry"])] for k, *_ in OPEN_LEGS}
    except (KeyError, TypeError, ValueError):
        raise ValueError("Fill in the lots and, for each of the four legs, the strike and the entry price")
    if not (1 <= lots <= 100000) or capital <= 0 or leverage <= 0:
        raise ValueError("Lots, capital and leverage must be above 0")
    if any(not math.isfinite(v) or v <= 0 for leg in legs.values() for v in leg):
        raise ValueError("Every strike and entry price must be above 0")
    if legs["put"][0] != legs["call"][0]:
        raise ValueError("The sold put and the sold call must have the same strike")
    if not legs["put_wing"][0] < legs["put"][0] < legs["call_wing"][0]:
        raise ValueError("The put wing must be below the sold strike and the call wing above it")
    return {"source": "typed", "capital": capital, "leverage": leverage, "lots": lots, "entry_index": legs["put"][0], "legs": legs}


def open_trade_static(trade, entry, expiry, now=None):
    """The open trade held to expiry: credit, best and worst case, and the profit or loss for every BTC price at expiry."""
    now = now or datetime.now(IST)
    d = expiry.date()
    rate, cap = fee_rates(d)
    q = trade["lots"] * LOT
    L = [{"key": key, "label": label, "side": side, "type": typ, "strike": trade["legs"][key][0], "entry": trade["legs"][key][1]} for key, label, side, typ in OPEN_LEGS]
    fee1 = lambda idx, px: min(rate * idx, cap * max(px, 0.0)) * (1 + GST)
    sign = lambda l: 1 if l["side"] == "SELL" else -1
    intrinsic = lambda l, s: max(l["strike"] - s, 0.0) if l["type"] == "P" else max(s - l["strike"], 0.0)
    entry_fees = sum(q * fee1(trade["entry_index"], l["entry"]) for l in L)
    g = sum(sign(l) * l["entry"] for l in L)                                          # net credit per 1 BTC
    kp, k, _, kc = (l["strike"] for l in L)
    capital = trade["capital"]

    def point(s):
        fees = entry_fees + sum(q * fee1(s, intrinsic(l, s)) for l in L)              # a leg that ends in the money pays the fee again at settlement
        pnl = sum(sign(l) * q * (l["entry"] - intrinsic(l, s)) for l in L) - fees
        what = "Largest loss on the down side: BTC at or under the put wing" if s <= kp else "Largest loss on the up side: BTC at or over the call wing" if s >= kc else \
            "Best case: BTC at the strike" if abs(s - k) < 1e-9 else "Profit: BTC inside the no-loss range" if pnl > 0 else "Loss: BTC outside the no-loss range, inside the wings"
        return {"move": round(s / k - 1, 6), "btc": round(s, 2), "pnl": round(pnl, 2), "pct": round(pnl / capital, 5), "cost": round(sum(sign(l) * intrinsic(l, s) for l in L), 2), "what": what, "sl": False}

    span = max(1.3 * max(k - kp, kc - k) / k, 0.03)
    curve = [point(k * (1 + span * i / 70)) for i in range(-70, 71)]
    legs = [{"key": l["key"], "label": l["label"], "side": l["side"], "type": l["type"], "symbol": f"{l['type']}-BTC-{l['strike']:.0f}-{d.strftime('%d%m%y')}", "strike": l["strike"], "lots": trade["lots"],
             "btc": round(q, 3), "entry": l["entry"], "cash": round(sign(l) * q * l["entry"], 2)} for l in L]
    return {"active": True, "name": "Saturday SL 2x", "source": trade.get("source", "rule"), "opened": entry.strftime("%a %-d %b %Y, %H:%M IST"), "expiry": d.isoformat(),
            "expiry_label": d.strftime("%a %-d %b %Y") + ", 17:30 IST", "hours_left": round((expiry - now).total_seconds() / 3600, 2),
            "capital": capital, "leverage": trade["leverage"], "lots": trade["lots"], "btc": round(q, 3), "strike": k, "put_wing_strike": kp, "call_wing_strike": kc, "legs": legs,
            "credit_per_btc": round(g, 2), "credit": round(q * g, 2), "entry_fees": round(entry_fees, 2), "best": point(k)["pnl"],
            "worst_down": curve[0]["pnl"], "worst_up": curve[-1]["pnl"],              # beyond a wing the loss is flat (a settlement fee on the wing is the only change)
            "breakeven": [round(k - g, 2), round(k + g, 2)], "curve": curve, "_point": point}


async def rule_trade(entry, expiry, base):
    """The four legs by the backtested rule: sold strike nearest Delta's index of the 21:30 candle, wings nearest 5% away, mark prices of that candle.
    Only strikes that already had a mark at the entry count: Delta lists new strikes when BTC moves, and the backtest never uses one listed later."""
    import optpicks as op
    et, d = int(entry.timestamp()), expiry.date()
    idx = await op.candles(".DEXBTUSD", "5m", et, et)
    final = et in idx                                                                 # the 21:30 candle is complete from 21:35
    spot = idx[et][3] if final else _num(((await op._json("/v2/tickers/BTCUSD")).get("result") or {}).get("spot_price"))
    chain = dict(await op.chain(d))
    for _ in range(16):
        v = pick_live("saturday", chain, spot, spot) if spot else None
        if not v:
            return None
        legs = {"put_wing": [v["put_wing_strike"], v["put_wing"]], "put": [v["strike"], v["put"]], "call": [v["strike"], v["call"]], "call_wing": [v["call_wing_strike"], v["call_wing"]]}
        trade = {"source": "rule", "capital": base["capital"], "leverage": base["leverage"], "lots": base["lots"], "entry_index": spot, "legs": legs, "_settled": final}
        if not final:
            return trade                                                              # first five minutes: live marks, rebuilt on the next request
        late = None
        for key, _, _, typ in OPEN_LEGS:
            c = await op.candles(f"MARK:{typ}-BTC-{legs[key][0]:.0f}-{d.strftime('%d%m%y')}", "5m", et, et)
            if et not in c:
                late = (typ, legs[key][0])
                break
            legs[key][1] = round(c[et][3], 2)
        if late is None:
            return trade
        chain = {sym: x for sym, x in chain.items() if (x["type"], x["k"]) != late}  # listed after the entry: not part of the rule's choice
    return None


async def _open_doc(entry, expiry):
    from core import db
    key = expiry.date().isoformat()
    doc = await db[OPEN_COLL].find_one({"_id": key})
    if doc:
        return doc
    if key in OPEN_SEED:
        trade = dict(OPEN_SEED[key])
    else:
        last = await db[OPEN_COLL].find_one({}, sort=[("_id", -1)]) or {}
        trade = await rule_trade(entry, expiry, {k: last.get(k, v) for k, v in OPEN_DEFAULTS.items()})
        if not trade:
            return None
    if trade.pop("_settled", True):                                                   # stored once the 21:30 candle is final, so the legs do not move afterwards
        await db[OPEN_COLL].update_one({"_id": key}, {"$set": trade}, upsert=True)
    return trade


async def open_trade():
    """The open Saturday trade plus Delta's live BTC index and the mark of each leg (public API, no keys): what it is worth if closed now."""
    w = open_window()
    if not w:
        return {"active": False}
    entry, expiry = w
    hit = _LIVE.get("open")
    if hit and hit[2] == expiry and time.monotonic() - hit[0] < LIVE_TTL:
        return hit[1]
    try:
        trade = await _open_doc(entry, expiry)
    except Exception as e:
        return {"active": False, "note": f"Could not build the open trade: {type(e).__name__}"}
    if not trade:
        return {"active": False, "note": "Delta has not listed this Saturday's options"}
    out = open_trade_static(trade, entry, expiry)
    point = out.pop("_point")
    try:
        import optpicks as op
        t = (await op._json("/v2/tickers/BTCUSD")).get("result") or {}
        index = _num(t.get("spot_price")) or _num(t.get("mark_price"))
        marks = {(v["type"], v["k"]): v for v in (await op.chain(expiry.date())).values()}
        q, upnl, ok = out["btc"], 0.0, True
        for leg in out["legs"]:
            m = (marks.get((leg["type"], leg["strike"])) or {}).get("mark")
            leg["mark"] = round(m, 2) if m is not None else None
            leg["pnl_now"] = round((1 if leg["side"] == "SELL" else -1) * q * (leg["entry"] - m), 2) if m is not None else None
            ok = ok and m is not None
            upnl += leg["pnl_now"] or 0.0
        out.update(price=index, fetched_ist=datetime.now(IST).strftime("%H:%M:%S"), now=point(index) if index else None, close_now=round(upnl - out["entry_fees"], 2) if ok else None, live_ok=bool(ok and index))
    except Exception as e:
        out.update(price=None, now=None, close_now=None, live_ok=False, note=f"Delta did not answer: {type(e).__name__}")
    _LIVE["open"] = (time.monotonic(), out, expiry)
    return out


async def save_open_trade(body):
    """The owner types his real fills over the rule's legs for the Saturday that is open now."""
    from core import db
    w = open_window()
    if not w:
        raise ValueError("No Saturday trade is open right now (Friday 21:30 IST to Saturday 17:30 IST)")
    key = w[1].date().isoformat()
    trade = clean_trade(body, await db[OPEN_COLL].find_one({"_id": key}) or {})
    await db[OPEN_COLL].update_one({"_id": key}, {"$set": trade}, upsert=True)
    _LIVE.pop("open", None)
    return await open_trade()


async def reset_open_trade():
    """Back to the legs the rule gives (or, for 5 Dec 2026, to the owner's own fills of that day)."""
    from core import db
    w = open_window()
    if w:
        await db[OPEN_COLL].delete_one({"_id": w[1].date().isoformat()})
    _LIVE.pop("open", None)
    return await open_trade()
