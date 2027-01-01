"""Capital & Lot Calculator (admin only). Rebuilt 4 Dec 2026 from the owner's workbook sheet "Lot calculator"
(Lot_and_capital_calculator_Option_Picks_Saturday_SL2x.xlsx); tests/test_lotcalc.py checks this module against that sheet.

It sizes one trade of Option Picks (sell the ATM put and call) or the Saturday Fly (sell the ATM put and call, buy a put and a call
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
                  Saturday: none since 18 Dec 2026 (owner); held to the 17:30 settlement since 30 Dec 2026; the wings cap the loss.
  target          Option Picks and Saturday: no early exit, hold to expiry. Market Plan (owner, 19 Dec 2026): every slot takes profit when
                  the sold options cost 20% of the credit (80% kept), checked to 16:45 IST; otherwise held to the 17:30 settlement
                  (owner, 22 Dec 2026; before: bought back at 16:45).
  size            (owner, 22 Dec 2026) Option Picks: the 17:06 premium is graded cheap / medium / high against the 806 traded days of the backtest, and
                  the owner's own size table (100% / 100% / 100% = the rule) sets the share of the lots. Both legs always get the same lots: sizing
                  each leg by its own premium doubled the drawdown. Saturday: half the lots when BTC's 30-day volatility is above 55.2%.
"""
import logging
import math
import time
from datetime import date, datetime, timedelta, timezone

log = logging.getLogger("lotcalc")

IST = timezone(timedelta(hours=5, minutes=30))
LOT = 0.001
GST = 0.18
BUFFER = 0.002            # Delta's own 50% / 100% buttons leave about this much unused
SL_MULT = 2.0             # Option Picks: each leg stops at 2x its premium (the Saturday Fly has no stop since 18 Dec 2026)
MT_TAKE = 0.8             # Market Plan: profit target on every slot (owner, 19 Dec 2026)
SL_SLIP = 0.01            # the stop is filled 1% worse, as in the backtests
STRIKE_STEP = 200.0       # used only when no live strike is given
DEFAULT_LEVERAGE = {"saturday": 25, "picks": 25, "mtplan": 10}
LEVERAGES = [1, 2, 3, 5, 10, 15, 20, 25]
NAMES = {"saturday": "Saturday Fly", "picks": "Option Picks", "mtplan": "Market Plan"}
PUT_MIN = 18.0            # Option Picks: no trade when the put's mark is below this (owner, 25 Dec 2026: $18 at the 17:06 entry)
WING_PCT = 0.05           # Saturday: wings nearest to 5% below / above the index
# Option Picks premium levels: thirds of the 806 traded days of the 17:06 backtest (23 Jan 2024 - 24 Dec 2026), as a share of BTC's price, and how the
# days of each put + call level did at $4,000 x 25x (research2/t1706/prem.py: trades, win ratio, average per trade, worst trade, share of days with a stop).
PREM_CUTS = {"put": (0.000557, 0.00101), "call": (0.000456, 0.000939), "total": (0.001308, 0.001831)}
PREM_AVG = {"put": 0.000906, "call": 0.000809, "total": 0.001714}
PREM_BT = {"Cheap": (268, 0.649, 8.43, -62.39, 0.38), "Medium": (269, 0.729, 20.09, -76.75, 0.25), "High": (269, 0.777, 39.67, -132.26, 0.17)}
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


def _sized(full, share):
    return int(math.floor(full * share + 1e-9))


def premium_levels(put, call, price):
    """Cheap / Medium / High for the put, the call and the two together, against the backtest's days, with the dollar lines at this BTC price."""
    if not price or price <= 0 or put is None or call is None:
        return None
    out = {}
    for k, v in (("put", put), ("call", call), ("total", put + call)):
        lo, hi = PREM_CUTS[k]
        f = v / price
        out[k] = {"value": round(v, 2), "share": round(f, 6), "level": "Cheap" if f <= lo else "Medium" if f <= hi else "High", "cheap_below": round(lo * price, 1), "high_above": round(hi * price, 1),
                  "average": round(PREM_AVG[k] * price, 1)}
    t, w, a, worst, st = PREM_BT[out["total"]["level"]]
    return {**out, "level": out["total"]["level"], "bt": {"trades": t, "win": w, "avg": a, "worst": worst, "stopped": st, "size": "$4,000 x 25x, same size every day"}}


def _table_share(table, level):
    """The owner's size for a premium level, 0 to 1 (0 = no trade). More than 100% is not offered: 100% already uses all the usable capital."""
    v = _num((table or {}).get(level.lower())) if isinstance(table, dict) else None
    if v is None:
        return 1.0
    return min(max(v / 100 if v > 1 else v, 0.0), 1.0)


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
    if strategy == "mtplan":
        slot = inp.get("slot") if inp.get("slot") in MT_SLOTS else "up"
        names = [("put", "the put premium")] + ([("call", "the call premium")] if slot == "down" else [])
    else:
        names = [("put", "the put premium"), ("call", "the call premium")] + ([("put_wing", "the put wing premium"), ("call_wing", "the call wing premium")] if strategy == "saturday" else [])
    prem = {k: _num(inp.get(k)) for k, _ in names}
    missing += [label for k, label in names if prem[k] is None or prem[k] <= 0]
    if missing:
        return out
    usable = (capital - keep) * (1 - BUFFER)
    k = _num(inp.get("strike")) or _strike(price)
    margin = price / lev
    out.update(strike=k, margin_per_btc=round(margin, 2), usable=round(usable, 2))
    if strategy == "mtplan":
        _mtplan(inp, out, prem, usable, margin, fee1, warn)
    else:
        (_saturday if strategy == "saturday" else _picks)(inp, out, prem, usable, k, margin, fee1, warn)
    if out["lots"] <= 0:
        warn.append({"level": "red", "text": "Your size table says no trade at this premium level (0%)" if out.get("size_share") == 0 else "Capital too small for 1 lot"})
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
    full = min(_lots(usable / 2, need["put"]), _lots(usable / 2, need["call"]))
    prem_lv = premium_levels(p, c, out["price"])
    share = _table_share(inp.get("size_table"), prem_lv["level"]) if prem_lv else 1.0
    out.update(premium=prem_lv, size_share=share, lots_full=full, put_min=PUT_MIN, skip=p < PUT_MIN)
    lots = _sized(full, share)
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
    full = _lots(usable, sum(need.values()))
    sh = _num(inp.get("size_share"))
    sh = 1.0 if sh is None or sh <= 0 or sh > 1 else sh                # half in a volatile week (owner, 22 Dec 2026): the page sends the rule's share
    out.update(size_share=sh, lots_full=full)
    lots = _sized(full, sh)
    q = lots * LOT
    legs = []
    for key, label, side, strike, px in (("put", "Sell ATM put", "SELL", k, p), ("call", "Sell ATM call", "SELL", k, c), ("call_wing", "Buy call wing", "BUY", kc, wc), ("put_wing", "Buy put wing", "BUY", kp, wp)):
        sign = 1 if side == "SELL" else -1
        legs.append(_money({"key": key, "label": label, "side": side, "strike": strike, "premium": px, "lots": lots, "btc": round(q, 3), "capital": q * need[key], "cash": sign * q * px, "fees": q * 2 * fee1(px),
                            "sl_price": None, "sl_loss": None, "target_price": 0.0, "target_profit": sign * q * px - q * fee1(px)}))
    g = p + c - wp - wc                                           # net credit per 1 BTC
    credit = q * g
    fees = sum(q * 2 * fee1(x) for x in (p, c, wc, wp))
    best = credit - fees / 2
    wing = max(k - kp, kc - k)
    far = -((wing - g) * q + fees)
    out.update(lots=lots, btc=round(q, 3), legs=legs, put_wing_strike=kp, call_wing_strike=kc, capital_used=round(sum(l["capital"] for l in legs), 2), credit_per_btc=round(g, 2), credit=round(credit, 2), fees=round(fees, 2),
               notional=round(2 * q * price, 2), sl_price=None, sl_loss=None, sl_reachable=False, sl_zone=None,
               sl_note="No stop: the trade is held to Saturday 17:30 IST. The wings cap the loss: at most the wing width less the net credit, plus fees.",
               target_note="No target: hold all four options to Saturday 17:30 IST, Delta settles them by itself. The most it can make is the net credit, when BTC ends at the ATM strike; it makes money when BTC ends inside the breakeven range.",
               breakeven=[round(k - g, 2), round(k + g, 2)], best=round(best, 2), worst=round(far, 2), far_wing_loss=round(far, 2))
    if g <= 0:
        warn.append({"level": "red", "text": "No net credit: the wings cost more than the sold legs bring in"})
    out["scenarios"] = [{"key": "target", "label": "BTC ends at the ATM strike", "note": "All four legs expire at $0: the most this trade can make", "pnl": round(best, 2), "tone": "good"},
                        {"key": "even", "label": f"BTC ends at a breakeven ({k - g:,.0f} or {k + g:,.0f})", "note": "The cost to close equals the credit: about the fees lost", "pnl": round(-fees, 2), "tone": "bad"},
                        {"key": "far", "label": "BTC ends at or beyond a wing", "note": "The most one Saturday can lose: the wings cap it, there is no stop", "pnl": round(far, 2), "tone": "bad"}]

    def point(move):
        s = k * (1 + move)
        fv = max(k - s, 0.0) + max(s - k, 0.0) - max(s - kc, 0.0) - max(kp - s, 0.0)        # cost to close per 1 BTC at expiry
        pnl = (g - fv) * q - fees / 2 - (fees / 2 if fv > 0 else 0.0)
        what = "All four legs expire at $0" if fv == 0 else "Held to expiry with a profit" if fv < g else \
            "Beyond the wing: the loss is capped" if (s <= kp or s >= kc) else "Held to expiry with a loss"
        return {"move": round(move, 6), "btc": round(s, 2), "pnl": round(pnl, 2), "cost": round(fv, 2), "what": what, "sl": False}

    out["curve"] = [point(m) for m in _moves(inp, min(max(1.3 * wing / k, 0.03), 0.15), 70)]
    out["now"] = point(price / k - 1)                           # if BTC ends exactly where it is now
    cap = out["capital"]
    if cap > 0 and -far / cap >= 0.4:
        warn.append({"level": "red" if -far / cap >= 0.75 else "amber", "text": f"One Saturday beyond the far wing would cost {-far / cap:.0%} of the capital"})
    _bid_check(inp, {"put": p, "call": c}, warn)


# ---------------------------------------------------------------- Market Plan (owner, 8 Dec 2026: "add this market type plan strategy under lot
# calculator also and add how much will loss maximum and maximum profit, and what plan to avoid or minimize loss like buy wing")
MT_SLOTS = {"up": {"label": "Up market: sell the put 2% below (10:30 IST)", "legs": (("put", "P", -0.02),), "worst_bt": -2021.0},
            "range": {"label": "Range market: sell the put 1% below (12:30 IST, Mon-Fri)", "legs": (("put", "P", -0.01),), "worst_bt": -2262.0},
            "down": {"label": "Down market: sell the put 4% below and the call 4% above (23:30 IST the evening before)", "legs": (("put", "P", -0.04), ("call", "C", 0.04)), "worst_bt": -1936.0}}
MT_WING = 0.02                 # default wing: bought 2% of the BTC price beyond each sold strike
MT_BT_SIZE = 160000.0          # the backtest's worst days are for $16,000 x 10x with the insurance wing (owner, 9 Dec 2026)


def _mtplan(inp, out, prem, usable, margin, fee1, warn):
    """Sizes one trade of the plan, its best and worst outcomes, the loss if BTC moves, and the same trade with a bought wing."""
    slot = inp.get("slot") if inp.get("slot") in MT_SLOTS else "up"
    spec = MT_SLOTS[slot]
    price = out["price"]
    wing_pct = _num(inp.get("wing_pct"))
    wing_pct = MT_WING if wing_pct is None or wing_pct <= 0 else (wing_pct / 100 if wing_pct >= 0.2 else wing_pct)
    legs_in = []
    for key, typ, off in spec["legs"]:
        k = _num(inp.get(f"{key}_strike")) or _strike(price * (1 + off))
        kw = _num(inp.get(f"{key}_wing_strike")) or _strike(k * (1 - wing_pct) if typ == "P" else k * (1 + wing_pct))
        w = _num(inp.get(f"{key}_wing"))
        sh = _num(inp.get(f"{key}_wing_share"))
        sh = 1.0 if sh is None or sh <= 0 or sh > 1 else sh           # insurance wing rule: a share of the sold lots
        legs_in.append((key, typ, k, prem[key], kw, w if w and w > 0 else None, sh))
    hedged = all(w is not None for *_, w, _ in legs_in)
    full = hedged and all(sh >= 0.999 for *_, sh in legs_in)
    nshort = len(legs_in)
    need = sum(margin + 2 * fee1(px) + ((w + 2 * fee1(w)) * sh if hedged else 0.0) for _, _, _, px, _, w, sh in legs_in)
    lots = _lots(usable, need)
    q = lots * LOT
    legs = []
    for key, typ, k, px, kw, w, sh in legs_in:
        name = "put" if typ == "P" else "call"
        legs.append(_money({"key": key, "label": f"Sell {name} {k:,.0f}", "side": "SELL", "strike": k, "premium": px, "lots": lots, "btc": round(q, 3), "capital": q * (margin + 2 * fee1(px)),
                            "cash": q * px, "fees": q * 2 * fee1(px), "sl_price": None, "sl_loss": None, "target_price": 0.0, "target_profit": q * px - q * fee1(px)}))
        if hedged:
            wl = math.floor(lots * sh + 1e-6); wq = wl * LOT
            legs.append(_money({"key": f"{key}_wing", "label": f"Buy {name} wing {kw:,.0f}" + ("" if sh >= 0.999 else f" ({sh:.0%} of the lots)"), "side": "BUY", "strike": kw, "premium": w, "lots": wl, "btc": round(wq, 3),
                                "capital": wq * (w + 2 * fee1(w)), "cash": -wq * w, "fees": wq * 2 * fee1(w), "sl_price": None, "sl_loss": None, "target_price": 0.0, "target_profit": -wq * w - wq * fee1(w), "share": round(sh, 3)}))
    g = sum(px for *_, px, _, _, _ in legs_in) - (sum(w * sh for *_, w, sh in legs_in) if hedged else 0.0)          # net credit per 1 BTC
    fees_in = sum(fee1(px) + (fee1(w) * sh if hedged else 0.0) for _, _, _, px, _, w, sh in legs_in)
    credit = q * g

    def value_at(s, wings=True):
        """What the trade pays out per 1 BTC if BTC settles at s at 17:30 (owner, 22 Dec 2026: no buy-back at 16:45)."""
        v = 0.0
        for _, typ, k, _, kw, _, sh in legs_in:
            v += max(k - s, 0.0) if typ == "P" else max(s - k, 0.0)
            if wings and hedged:
                v -= sh * (max(kw - s, 0.0) if typ == "P" else max(s - kw, 0.0))
        return v

    def pnl_at(s, wings=True):
        fv = value_at(s, wings)
        exit_fee = sum(fee1(max(k - s, 0.0) if typ == "P" else max(s - k, 0.0)) for _, typ, k, *_ in legs_in)
        return (g - fv) * q - fees_in * q - exit_fee * q

    best = credit - fees_in * q
    k0 = legs_in[0][2]
    breakeven = [round(k0 - g, 2)] + ([round(legs_in[1][2] + g, 2)] if nshort == 2 else [])
    width = max(abs(k - kw) for _, _, k, _, kw, _, _ in legs_in)
    capped = -((width - g) * q + 2 * fees_in * q) if full else None
    zero = pnl_at(0.0)
    out.update(slot=slot, slot_label=spec["label"], lots=lots, btc=round(q, 3), legs=legs, strike=k0, call_strike=legs_in[1][2] if nshort == 2 else None, hedged=hedged, wing_pct=wing_pct,
               wing_strikes=[kw for *_, kw, _, _ in legs_in], wing_shares=[round(sh, 3) for *_, sh in legs_in], wing_full=full, capital_used=round(sum(l["capital"] for l in legs), 2), credit_per_btc=round(g, 2), credit=round(credit, 2), fees=round(2 * fees_in * q, 2),
               notional=round(nshort * q * price, 2), breakeven=breakeven, best=round(best, 2), max_profit=round(best, 2),
               max_loss=round(capped, 2) if full else round(zero, 2), max_loss_capped=full, worst=round(capped, 2) if full else round(pnl_at(price * 0.9), 2),
               sl_note="No stop: the backtested rule takes profit as soon as the sold options cost 20% of the credit (80% kept, checked every 15 minutes to 16:45 IST), otherwise it is left alone and settles at 17:30 IST.",
               target_note="The target keeps about 80% of the credit; the most it can make is the whole credit less fees, when the sold options settle at $0.",
               target_pnl=round(MT_TAKE * credit - fees_in * q - sum(fee1((1 - MT_TAKE) * px) for *_, px, _, _, _ in legs_in) * q, 2), take=MT_TAKE)
    scale = q * price * nshort / MT_BT_SIZE if q else 0.0
    moves = [-0.03, -0.05, -0.10, -0.20] if nshort == 1 else [-0.10, -0.05, 0.05, 0.10]
    sc = [{"key": "take", "label": "Target hit: 80% of the credit kept", "note": "The sold option(s) cost 20% of the credit at a 15-minute check: bought back early", "pnl": out["target_pnl"], "tone": "good"},
          {"key": "target", "label": "Options settle at $0 at 17:30", "note": "BTC stays above the put" + (" and below the call" if nshort == 2 else "") + ": the whole credit is kept", "pnl": round(best, 2), "tone": "good"}]
    for m in moves:
        sc.append({"key": f"m{int(m * 100)}", "label": f"BTC {'+' if m > 0 else '−'}{abs(m):.0%} by 17:30", "note": ("with the bought wing" if full else ("with the insurance wing (part of the lots)" if hedged else "no wing: the loss grows with the move")),
                   "pnl": round(pnl_at(price * (1 + m)), 2), "tone": "bad" if pnl_at(price * (1 + m)) < 0 else "good"})
    sc.append({"key": "bt_worst", "label": "Worst day in the backtest", "note": f"Delta India 2024-26 at this size ({money(spec['worst_bt'])} at $16,000 x 10x, with the insurance wing)", "pnl": round(spec["worst_bt"] * scale, 2), "tone": "bad"})
    sc.append({"key": "max", "label": "Largest possible loss" + (" (capped by the wing)" if full else (" (wing on part of the lots: BTC to $0)" if hedged else " (no wing: BTC to $0)")),
               "note": "beyond the wing every further fall is paid by the bought option" if full else ("the wing pays back part of every fall beyond its strike, the rest is not capped" if hedged else
               "theoretical: a naked sold option has no floor; a wing caps it"), "pnl": out["max_loss"], "tone": "bad"})
    out["scenarios"] = sc
    lo = -0.12 if nshort == 1 else -0.12
    hi = 0.04 if nshort == 1 else 0.12
    pts = []
    for i in range(0, 81):
        m = lo + (hi - lo) * i / 80
        s = price * (1 + m)
        v = pnl_at(s)
        what = "Kept the credit: the options end at $0" if value_at(s) == 0 else (("Loss capped by the wing" if full else "The wing pays back part of the loss") if hedged and any((s <= kw if typ == "P" else s >= kw) for _, typ, _, _, kw, _, _ in legs_in) else
                                                                            "Settled with a profit" if v > 0 else "Settled with a loss")
        pts.append({"move": round(s / k0 - 1, 6), "btc": round(s, 2), "pnl": round(v, 2), "what": what, "sl": False, **({"naked": round(pnl_at(s, False), 2)} if hedged else {})})
    out["curve"] = pts
    out["now"] = {"move": round(price / k0 - 1, 6), "btc": price, "pnl": round(pnl_at(price), 2), "what": "Kept the credit" if value_at(price) == 0 else "Settled in the money", "sl": False}
    cap = out["capital"]
    if not hedged and cap > 0:
        warn.append({"level": "amber", "text": f"No wing: a 10% fall by 17:30 would cost {signedpct(pnl_at(price * 0.9) / cap)} of the capital. Add a wing to cap the loss."})
    out["suggestions"] = [
        {"title": "Buy a wing (turns it into a spread)", "text": (f"Buy the {'put' if nshort == 1 else 'put and call'} {wing_pct:.0%} beyond the sold strike. "
         + (f"With the wing premiums typed, the largest loss is {money(capped)} instead of no floor." if full else ("The insurance wing covers only part of the lots: it pays back part of a big fall, the rest is not capped." if hedged else "Type the wing premium below to see the capped loss."))
         + " In the backtests wings cut most of the profit, because they cost a large part of the credit: use them on risky days, not every day.")},
        {"title": "Trade smaller", "text": f"Half the leverage halves the worst day. At this size the backtest's worst day was {money(spec['worst_bt'] * scale)}."},
        {"title": "Skip big-news days", "text": "Skip days with a US rate decision, CPI or a large scheduled event before 17:30 IST: most large falls come on such days. This was not part of the backtest."},
        {"title": "Mind the margin at 17:02", "text": "A trade held to 17:30 keeps its margin blocked while Option Picks (17:03) needs it. Keep free money for both, or skip Option Picks on that day."},
        {"title": "Keep money free", "text": "Keep at least the backtest's worst day free (about 20-25% of the capital) so one bad day never forces a smaller next trade."},
        {"title": "Follow the exits exactly", "text": "Take the profit as soon as the sold options cost 20% of the credit (every slot). If that has not happened by 16:45 IST, do nothing: they settle at 17:30. A stop on the option price lost money in the backtest (normal dips hit it, then the put recovered)."},
        {"title": "BTC-price stop (optional)", "text": "Closing if BTC falls 2% below the entry price limited the worst day in the backtest of the 2% put, but cost about a third of the profit and needs a 1-5 minute watch."},
    ]
    _bid_check(inp, {"put": prem["put"], "call": prem.get("call")}, warn) if nshort == 2 else _bid_check(inp, {"put": prem["put"], "call": None}, warn)


def money(v):
    return f"{'-' if v < 0 else '+'}${abs(v):,.0f}"


def signedpct(v):
    return f"{abs(v):.0%}"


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


async def live(strategy, slot="up", wing_pct=None):
    """BTC index, strikes, marks and best bids from Delta's public API (no keys, read-only). Reused for a few seconds."""
    strategy = strategy if strategy in NAMES else "picks"
    slot = slot if slot in MT_SLOTS else "up"
    if str(wing_pct).lower() == "rule":
        w = "rule"
    else:
        w = _num(wing_pct)
        w = MT_WING if w is None or w <= 0 else (w / 100 if w >= 0.2 else w)
    key = (strategy, slot, w if w == "rule" else round(w, 4)) if strategy == "mtplan" else strategy
    hit = _LIVE.get(key)
    if hit and time.monotonic() - hit[0] < LIVE_TTL:
        return hit[1]
    out = await (_live_mtplan(slot, w) if strategy == "mtplan" else _live(strategy))
    _LIVE[key] = (time.monotonic(), out)
    return out


def mtplan_day(slot, now=None):
    """(expiry day, entry time) of the plan's next entry for this slot: up 10:30, range 12:30 the same day, down 23:30 the evening before.
    Never a Saturday expiry; the range slot also skips Sunday."""
    now = now or datetime.now(IST)
    hm = {"up": (10, 30), "range": (12, 30), "down": (23, 30)}[slot]
    d = now.date() + timedelta(days=1 if slot == "down" else 0)
    for _ in range(9):
        entry = datetime(d.year, d.month, d.day, *hm, tzinfo=IST) - (timedelta(days=1) if slot == "down" else timedelta(0))
        close = datetime(d.year, d.month, d.day, 16, 45, tzinfo=IST)
        ok = d.weekday() != 5 and not (slot == "range" and d.weekday() == 6)
        if ok and now < close:
            return d, entry
        d += timedelta(days=1)
    return d, entry


async def _live_mtplan(slot, wing):
    import optpicks as op
    now = datetime.now(IST)
    d, entry = mtplan_day(slot, now)
    t = (await op._json("/v2/tickers/BTCUSD")).get("result") or {}
    index, fut = _num(t.get("spot_price")), _num(t.get("close")) or _num(t.get("mark_price"))
    price = fut or index
    chain = await op.chain(d)
    base = {"strategy": "mtplan", "slot": slot, "expiry": d.isoformat(), "expiry_label": d.strftime("%a %-d %b %Y") + " 17:30 IST", "fetched_ist": now.strftime("%H:%M:%S"), "index": index, "futures": fut,
            "price": price, "entry_label": entry.strftime("%a %H:%M IST"), "hours_to_entry": round((entry - now).total_seconds() / 3600, 2), "wing_pct": wing, "close_ts": _texp(d)}
    vals = {}
    for key, typ, off in MT_SLOTS[slot]["legs"]:
        leg = nearest(chain, typ, price * (1 + off)) if price else None
        if not leg:
            return {**base, "ok": False, "note": f"Delta has not listed the options for {d.strftime('%a %-d %b')} yet. The BTC price is live; type the premiums."}
        vals.update({key: leg["mark"], f"{key}_strike": leg["k"], f"{key}_bid": leg.get("bid")})
        if wing == "rule":
            import mtplan
            pr = {s_: v_ for s_, v_ in chain.items() if v_.get("mark")}
            opts = [(w_, s_, kk, mtplan.wing_cost(pr[s_]["mark"], price, {}, d)) for w_, s_, kk in mtplan.wing_strikes(pr, leg["k"], typ)]
            pk = mtplan.pick_wing(opts, leg["mark"] - mtplan.slip(leg["mark"]))
            if pk:
                vals.update({f"{key}_wing": pr[pk["sym"]]["mark"], f"{key}_wing_strike": pk["k"], f"{key}_wing_share": round(pk["share"], 4), f"{key}_wing_note": mtplan.wing_text(pk, typ)})
            continue
        wl = nearest(chain, typ, leg["k"] * (1 - wing) if typ == "P" else leg["k"] * (1 + wing))
        if wl and wl["k"] != leg["k"]:
            vals.update({f"{key}_wing": wl["mark"], f"{key}_wing_strike": wl["k"]})
    early = base["hours_to_entry"]
    sign = None
    try:
        import mtplan
        keys = [key for key, _, _ in MT_SLOTS[slot]["legs"]]
        sign = mtplan.premium_sign(mtplan.SLOTS[slot]["market"], [(vals[f"{k}_strike"], t) for k, (_, t, _) in zip(keys, MT_SLOTS[slot]["legs"])], [vals[k] for k in keys], price,
                                   (_texp(d) - now.timestamp()) / mtplan.YEAR_S, "now")
    except Exception as e:
        log.warning("lotcalc mtplan sign: %s", e)
    return {**base, "ok": True, **vals, "sign": sign, "note": (f"Entry is about {early:.0f} h away: premiums now are higher than they will be at the entry." if early >= 1 else "")}


async def _live(strategy):
    import optpicks as op
    now = datetime.now(IST)
    d = next_saturday(now) if strategy == "saturday" else picks_day(now)
    t = (await op._json("/v2/tickers/BTCUSD")).get("result") or {}
    index, fut = _num(t.get("spot_price")), _num(t.get("close")) or _num(t.get("mark_price"))
    chain = await op.chain(d)
    vals = pick_live(strategy, chain, index, fut)
    base = {"strategy": strategy, "expiry": d.isoformat(), "expiry_label": d.strftime("%a %-d %b %Y"), "fetched_ist": now.strftime("%H:%M:%S"), "index": index, "futures": fut, "strikes_listed": len(chain)}
    if strategy == "saturday":                                                                # does the rule trade this week: a calm BTC and a fair premium
        import satpaper
        base["vol"] = await satpaper.vol_now()
    if not vals:
        return {**base, "ok": False, "price": index or fut, "note": f"Delta has not listed the options for {d.strftime('%a %-d %b')} yet. The BTC price is live; type the premiums."}
    entry = (datetime(d.year, d.month, d.day, 17, 0, tzinfo=IST) - timedelta(hours=19, minutes=30) if strategy == "saturday"
             else datetime(d.year, d.month, d.day, 17, 6, tzinfo=IST))                        # Option Picks enters at 17:06 (owner, 25 Dec 2026)
    early = (entry - now).total_seconds() / 3600
    return {**base, "ok": True, **vals, "hours_to_entry": round(early, 2), "entry_label": "Friday 21:30 IST" if strategy == "saturday" else "17:06 IST",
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
    """(entry, expiry) of the Saturday trade that is open now, else None. Open = Friday 21:30 IST up to the 17:30 settlement on Saturday."""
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
    return {"active": True, "name": "Saturday Fly", "source": trade.get("source", "rule"), "opened": entry.strftime("%a %-d %b %Y, %H:%M IST"), "expiry": d.isoformat(),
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
    import satpaper
    try:
        rv = await satpaper.vol30(et)
    except Exception:
        rv = None
    share = satpaper.share_of(rv)
    if not share:
        return None                                                     # a volatile week: the rule makes no trade (owner, 29 Dec 2026)
    for _ in range(16):
        v = pick_live("saturday", chain, spot, spot) if spot else None
        if not v:
            return None
        legs = {"put_wing": [v["put_wing_strike"], v["put_wing"]], "put": [v["strike"], v["put"]], "call": [v["strike"], v["call"]], "call_wing": [v["call_wing_strike"], v["call_wing"]]}
        try:                                                            # Fair Premium (owner, 1 Jan 2027): a thin premium makes no trade either
            import solo
            hours = (expiry - entry).total_seconds() / 3600 - 1 / 12
            ok = satpaper.gate(rv, satpaper.entry_iv(v["put"], v["call"], spot, v["strike"], v["strike"], hours), await solo._dvol(et + 300))[0]
        except Exception:
            ok = 0
        if not ok:
            return None
        trade = {"source": "rule", "capital": base["capital"], "leverage": base["leverage"], "lots": max(1, _sized(base["lots"], share)), "share": share, "entry_index": spot, "legs": legs, "_settled": final}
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
        base = {k: last.get(k, v) for k, v in OPEN_DEFAULTS.items()}
        if last.get("source") == "rule" and last.get("share") and last["share"] < 1:              # last week was half size: start again from the full size
            base["lots"] = int(round(base["lots"] / last["share"]))
        trade = await rule_trade(entry, expiry, base)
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


# ---------------------------------------------------------------- predicted premiums over time and price (owner, 9 Dec 2026)
def _texp(d):
    return int(datetime(d.year, d.month, d.day, 17, 30, tzinfo=IST).timestamp())


def predict(body):
    """Predicted value of a position for every BTC price and a set of times, from Black-Scholes with the volatility implied by the marks given.
    body: strategy, price (BTC now), capital, leverage, expiry (YYYY-MM-DD), legs [{type P/C, strike, qty_sign -1 sold / +1 bought, mark, entry (the fill, per 1 BTC)}],
          qty (BTC per leg), exit_ts (optional, default expiry 17:30 IST), stop_mult (2 for Option Picks, 0 for none: the Saturday Fly and the plan),
          take (0.5 for the plan's strangle, 0 none), credit (net credit per BTC after slippage), fees_in (per BTC), stop_scope 'leg' | 'all'.
    Returns rows per time (every 2 hours to the exit) with each leg's premium, cost to close and P&L; Greeks of the position now; stop and target lines."""
    import optmodel as om
    import time as _time
    strategy = body.get("strategy") if body.get("strategy") in NAMES else "picks"
    spot = _num(body.get("price")) or 0.0
    d = date.fromisoformat(body["expiry"])
    exp_ts = _texp(d)
    exit_ts = int(_num(body.get("exit_ts")) or exp_ts)
    now_ts = int(_time.time())
    q = _num(body.get("qty")) or 0.0
    capital = _num(body.get("capital")) or 0.0
    rate, cap = fee_rates(d)
    fee1 = lambda px: min(rate * spot, cap * max(px, 0.0)) * (1 + GST)
    legs = []
    for L in body.get("legs") or []:
        typ = "P" if str(L.get("type", "P")).upper().startswith("P") else "C"
        k = _num(L.get("strike")); mark = _num(L.get("mark")); qs = _num(L.get("qty_sign")); sign = -1.0 if not qs else max(-1.0, min(1.0, qs))      # a bought wing on part of the lots: +share
        if not k or spot <= 0:
            continue
        ty = max((exp_ts - now_ts) / 31_557_600.0, 0.0)
        vol = om.implied_vol(typ, spot, k, ty, mark) if mark else None
        legs.append({"type": typ, "strike": k, "qty": sign, "vol": vol or 0.6, "vol_src": "marks" if vol else "default 60%", "expiry_ts": exp_ts, "entry": _num(L.get("entry")) or mark or 0.0, "mark": mark, "key": L.get("key")})
    if not legs:
        return {"ok": False, "note": "No legs to price."}
    credit = _num(body.get("credit"))
    if credit is None:
        credit = sum(-L["qty"] * L["entry"] for L in legs)               # sold legs received, bought legs paid, per 1 BTC
    fees_in = _num(body.get("fees_in"))
    if fees_in is None:
        fees_in = sum(fee1(L["entry"]) for L in legs)
    stop_mult = _num(body.get("stop_mult")) or 0.0
    take = _num(body.get("take")) or 0.0
    scope = body.get("stop_scope") or ("all" if strategy != "picks" else "leg")

    def pnl_from(vals):
        """P&L in $ when the position is closed at these leg values (buy back sold legs at value + slippage, sell bought legs at value - slippage), with exit fees."""
        cost = 0.0; fee_out = 0.0
        for v, L in zip(vals, legs):
            if L["qty"] < 0:
                cost += v + max(0.0, SL_SLIP * v); fee_out += fee1(v)
            else:
                cost -= max(v - SL_SLIP * v, 0.0); fee_out += fee1(v)
        return (credit - cost - fees_in - fee_out) * q

    def extra(s, t, vals, cost):
        out = {"pnl": round(pnl_from(vals), 2)}
        if capital > 0:
            out["pct"] = round(out["pnl"] / capital, 5)
        if stop_mult:
            if scope == "leg":
                hit = [L["qty"] < 0 and v >= stop_mult * L["entry"] for v, L in zip(vals, legs)]
            else:
                hit = [sum(-L["qty"] * v for v, L in zip(vals, legs)) >= stop_mult * credit]
            out["stop_hit"] = bool(any(hit))
        if take:
            out["target_hit"] = bool(sum(-L["qty"] * v for v, L in zip(vals, legs)) <= (1 - take) * credit)
        return out
    rows = om.surface(legs, spot, now_ts, exit_ts, extra=extra)
    for r in rows:
        r["label_ist"] = datetime.fromtimestamp(r["t"], IST).strftime("%a %H:%M")
    # Greeks of the whole position now (per 1 BTC per leg, then x qty), and per leg
    ty_now = max((exp_ts - now_ts) / 31_557_600.0, 0.0)
    g_tot = {"delta": 0.0, "gamma": 0.0, "theta": 0.0, "vega": 0.0}; per_leg = []
    for L in legs:
        g = om.greeks(L["type"], spot, L["strike"], ty_now, L["vol"])
        for k_ in g_tot: g_tot[k_] += L["qty"] * g[k_] * q
        per_leg.append({"key": L.get("key"), "type": "PUT" if L["type"] == "P" else "CALL", "strike": L["strike"], "side": "SELL" if L["qty"] < 0 else "BUY", "iv": round(L["vol"] * 100, 1), "vol_src": L["vol_src"],
                        "value_now": round(om.price(L["type"], spot, L["strike"], ty_now, L["vol"]), 2), "intrinsic": round(max(L["strike"] - spot, 0.0) if L["type"] == "P" else max(spot - L["strike"], 0.0), 2),
                        "delta": round(g["delta"], 4), "gamma": round(g["gamma"], 7), "theta_day": round(g["theta"], 2), "vega": round(g["vega"], 2),
                        "stop_price": round(stop_mult * L["entry"], 2) if (stop_mult and scope == "leg" and L["qty"] < 0) else None,
                        "target_price": round((1 - take) * L["entry"], 2) if (take and L["qty"] < 0) else (0.0 if L["qty"] < 0 else None)})
    lines = {"stop_cost": round(stop_mult * credit, 2) if (stop_mult and scope == "all") else None, "target_cost": round((1 - take) * credit, 2) if take else None, "credit": round(credit, 2)}
    # BTC prices where the stop / target is first hit at each time (for the chart's vertical lines)
    for r in rows:
        pts = r["points"]; mid = len(pts) // 2
        def first(flag, direction):
            rng_ = range(mid, -1, -1) if direction < 0 else range(mid, len(pts))
            for i in rng_:
                if pts[i].get(flag):
                    return pts[i]["btc"]
            return None
        r["stop_down"] = first("stop_hit", -1) if stop_mult else None; r["stop_up"] = first("stop_hit", 1) if stop_mult else None
        r["target_lo"] = None; r["target_hi"] = None
        if take:
            on = [p["btc"] for p in pts if p.get("target_hit")]
            if on: r["target_lo"], r["target_hi"] = on[0], on[-1]
    return {"ok": True, "strategy": strategy, "price": spot, "now_ts": now_ts, "exit_ts": exit_ts, "exit_ist": datetime.fromtimestamp(exit_ts, IST).strftime("%a %-d %b %H:%M"),
            "hours_left": round((exit_ts - now_ts) / 3600.0, 2), "qty": q, "rows": rows, "greeks": {k_: round(v, 4) for k_, v in g_tot.items()}, "legs": per_leg, "lines": lines,
            "note": "Predicted with Black-Scholes at the volatility implied by Delta's marks now, held constant. Real marks move when volatility changes, most on sharp falls."}
