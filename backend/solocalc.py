"""Lot Calculator for the One Trade Plan's four trades (owner, 23 Dec 2026; admin only; first named Solo Plan). It only calculates: nothing here places an order.

The same arithmetic and the same answer shape as lotcalc.py, so the page's result views (legs, scenarios, payoff chart) serve it:
  lots     Delta's margin rule: every sold leg needs BTC price / leverage per 1 BTC plus its fee to open and close; a bought wing is paid in full.
           usable capital = (capital - capital to keep free) x (1 - 0.2%); lots are rounded DOWN (1 lot = 0.001 BTC). A strangle splits the
           money over its two sold legs. The paper bot and the backtest size a trade as capital x leverage / sold legs / BTC price: a few lots
           more, because they do not set the wing and the fees aside. Both figures are shown.
  fee      per leg per side, per 1 BTC: min(rate x BTC price, cap x premium), + 18% GST.
  wing     Day Put: always the lower put (about 3% lower), on all the lots (the trade is never sized without it). Strangles: the Plan's insurance wing
           (its share of the lots comes with the live prices), or none when no wing price is typed.
  result   by where BTC ends, from what the options are worth at expiry. A Day Put and a Night Strangle are bought back at 16:45, 45 minutes
           before expiry, so near the sold strike the real result is a little worse than the chart."""
import logging
import math
from datetime import datetime, timedelta

import lotcalc as lc
import solo

log = logging.getLogger("solocalc")
IST, LOT = lc.IST, lc.LOT
TRADES = ("night", "down", "day_up", "day_range")
SPEC = {"day_up": {"legs": (("put", "P", -0.005),), "wing": True}, "day_range": {"legs": (("put", "P", -0.006),), "wing": True},
        "night": {"legs": (("put", "P", -0.04), ("call", "C", 0.04)), "wing": False}, "down": {"legs": (("put", "P", -0.04), ("call", "C", 0.04)), "wing": False}}
ENTRY = {"night": (23, 30), "down": (23, 30), "day_up": (9, 30), "day_range": (12, 30)}


def default_leverage(trade):
    return solo.DEFAULTS[solo.KINDS[trade]["lev"]]


def calc(inp, day=None):
    trade = inp.get("trade") if inp.get("trade") in SPEC else "day_up"
    K, spec = solo.KINDS[trade], SPEC[trade]
    capital = max(lc._num(inp.get("capital")) or 0.0, 0.0)
    keep = min(max(lc._num(inp.get("keep_free")) or 0.0, 0.0), capital)
    lev = lc._num(inp.get("leverage")) or default_leverage(trade)
    part = solo.HALF if spec["wing"] and lc._num(inp.get("part")) == solo.HALF else 1.0            # Four Shield (owner, 31 Dec 2026): half the lots of a Day Put near the 3-day high
    price = lc._num(inp.get("price")) or 0.0
    rate, cap = lc.fee_rates(day)
    fee1 = lambda px: min(rate * price, cap * max(px, 0.0)) * (1 + lc.GST)          # one side, per 1 BTC
    warn, missing = [], []
    out = {"strategy": "solo", "trade": trade, "name": K["name"], "when": K["when"], "capital": capital, "keep_free": keep, "leverage": lev, "part": part, "price": price, "fee_rate": rate, "fee_cap": cap, "gst": lc.GST,
           "take": K["take"], "hold": K["hold"], "ok": False, "warnings": warn, "missing": missing, "legs": [], "scenarios": [], "curve": [], "rule": {k: K[k] for k in ("sell", "wing", "exit", "stop")}}
    if capital <= 0:
        missing.append("the capital")
    if price <= 0:
        missing.append("the BTC price")
    if not lev or lev <= 0:
        missing.append("the leverage")
    prem = {key: lc._num(inp.get(key)) for key, _, _ in spec["legs"]}
    missing += [f"the {key} premium" for key, _, _ in spec["legs"] if prem[key] is None or prem[key] <= 0]
    wprem = {key: lc._num(inp.get(f"{key}_wing")) for key, _, _ in spec["legs"]}
    if spec["wing"]:
        missing += [f"the {key} wing premium (the Day Put is never sold without its wing)" for key, _, _ in spec["legs"] if wprem[key] is None or wprem[key] <= 0]
    if missing:
        return out
    legs_in = []
    for key, typ, off in spec["legs"]:
        k = lc._num(inp.get(f"{key}_strike")) or lc._strike(price * (1 + off))
        w = wprem[key] if wprem[key] and wprem[key] > 0 else None
        kw = lc._num(inp.get(f"{key}_wing_strike")) or lc._strike(k - solo.WINGS[trade] * price if spec["wing"] else (k * 0.98 if typ == "P" else k * 1.02))
        sh = 1.0 if spec["wing"] else lc._num(inp.get(f"{key}_wing_share"))
        sh = 1.0 if sh is None or sh <= 0 or sh > 1 else sh
        legs_in.append((key, typ, k, prem[key], kw, w, sh))
    hedged = all(w is not None for *_, w, _ in legs_in)
    full = hedged and all(sh >= 0.999 for *_, sh in legs_in)
    nshort = len(legs_in)
    usable = (capital - keep) * (1 - lc.BUFFER)
    margin = price / lev
    need = sum(margin + 2 * fee1(px) + ((w + 2 * fee1(w)) * sh if hedged else 0.0) for _, _, _, px, _, w, sh in legs_in)
    cash = sum(px - fee1(px) for _, _, _, px, *_ in legs_in) - (sum((w + fee1(w)) * sh for *_, w, sh in legs_in) if hedged else 0.0)
    jump = solo.jump_loss(price, [(typ, k) for _, typ, k, *_ in legs_in], [(typ, kw, sh) for _, typ, _, _, kw, _, sh in legs_in] if hedged else (), cash)
    limit_lots = int(math.floor(capital * solo.LIMIT * part / jump / LOT + 1e-6)) if jump > 0 else None      # Five Shield (owner, 1 Jan 2027): a 10% jump of BTC may cost at most 10% of the capital
    lev_lots = lc._lots(usable * part, need)
    lots = min(lev_lots, limit_lots) if limit_lots is not None else lev_lots
    q = lots * LOT
    paper_lots = int(round(solo.trade_qty(capital, lev, price, nshort, part, jump) / LOT))
    out.update(strike=legs_in[0][2], call_strike=legs_in[1][2] if nshort == 2 else None, margin_per_btc=round(margin, 2), usable=round(usable, 2), lots=lots, btc=round(q, 3), paper_lots=paper_lots, lev_lots=lev_lots, limit_lots=limit_lots, limit=solo.LIMIT, jump=solo.JUMP, jump_loss=round(max(jump, 0.0) * q, 2), real_leverage=solo.real_lev(capital, q, nshort, price),
               hedged=hedged, wing_full=full, wing_strikes=[kw for *_, kw, _, _ in legs_in], wing_shares=[round(sh, 3) for *_, sh in legs_in])
    if lots <= 0:
        warn.append({"level": "red", "text": "Capital too small for 1 lot"})
        return out
    legs = []
    for key, typ, k, px, kw, w, sh in legs_in:
        name = "put" if typ == "P" else "call"
        legs.append(lc._money({"key": key, "label": f"Sell {name} {k:,.0f}", "side": "SELL", "strike": k, "premium": px, "lots": lots, "btc": round(q, 3), "capital": q * (margin + 2 * fee1(px)),
                               "cash": q * px, "fees": q * 2 * fee1(px), "sl_price": None, "sl_loss": None, "target_price": 0.0, "target_profit": q * px - q * fee1(px)}))
        if hedged:
            wl = math.floor(lots * sh + 1e-6)
            wq = wl * LOT
            legs.append(lc._money({"key": f"{key}_wing", "label": f"Buy {name} wing {kw:,.0f}" + ("" if sh >= 0.999 else f" ({sh:.0%} of the lots)"), "side": "BUY", "strike": kw, "premium": w, "lots": wl, "btc": round(wq, 3),
                                   "capital": wq * (w + 2 * fee1(w)), "cash": -wq * w, "fees": wq * 2 * fee1(w), "sl_price": None, "sl_loss": None, "target_price": 0.0, "target_profit": -wq * w - wq * fee1(w), "share": round(sh, 3)}))
    sold = sum(px for _, _, _, px, *_ in legs_in)                                             # premium received per 1 BTC
    wpaid = sum(w * sh for *_, w, sh in legs_in) if hedged else 0.0                           # wings paid per 1 BTC of the sold size
    g = sold - wpaid
    fees_in = sum(fee1(px) + (fee1(w) * sh if hedged else 0.0) for _, _, _, px, _, w, sh in legs_in)
    intr = lambda typ, k, s: max(k - s, 0.0) if typ == "P" else max(s - k, 0.0)

    def value_at(s, wings=True):
        """What the position costs to close per 1 BTC if BTC ends at s (the options' value at expiry)."""
        v = sum(intr(typ, k, s) for _, typ, k, *_ in legs_in)
        if wings and hedged:
            v -= sum(sh * intr(typ, kw, s) for _, typ, _, _, kw, _, sh in legs_in)
        return v

    def pnl_at(s, wings=True):
        fee_out = sum(fee1(intr(typ, k, s)) for _, typ, k, *_ in legs_in) + (sum(sh * fee1(intr(typ, kw, s)) for _, typ, _, _, kw, _, sh in legs_in) if wings and hedged else 0.0)
        return ((sold - (wpaid if wings else 0.0)) - value_at(s, wings) - (fees_in if wings else sum(fee1(px) for _, _, _, px, *_ in legs_in)) - fee_out) * q

    best = (g - fees_in) * q
    k0 = legs_in[0][2]
    breakeven = [round(k0 - g, 2)] + ([round(legs_in[1][2] + g, 2)] if nshort == 2 else [])
    grid = [price * (0.5 + 0.005 * i) for i in range(0, 201)] + [kw for *_, kw, _, _ in legs_in] + [k for _, _, k, *_ in legs_in]
    worst_grid = min(pnl_at(s) for s in grid)
    capped = worst_grid if full else None
    target_pnl = None
    if K["take"]:
        left = 1 - K["take"]                                                                  # the sold side is bought back at this share of the premium; the wings are counted at $0
        target_pnl = (sold * K["take"] - wpaid - fees_in - sum(fee1(left * px) for _, _, _, px, *_ in legs_in)) * q
    bt = solo.BACKTEST["by_kind"][trade]
    scale = capital / solo.BACKTEST["capital"] * (min(1.0, lots / limit_lots) if limit_lots else 1.0)      # this size against the backtest's own: both are made from the loss limit
    end = K["close"]
    wing_note = "with the wing on every lot" if full else ("with the insurance wing (part of the lots)" if hedged else "no wing: the loss grows with the move")
    sc = []
    if K["take"]:
        sc.append({"key": "take", "label": f"Target reached: {K['take']:.0%} of the premium kept", "note": f"The two sold options together cost {1 - K['take']:.0%} of the premium at a 15-minute check: bought back early (wings counted at $0)",
                   "pnl": round(target_pnl, 2), "tone": "good"})
    sc.append({"key": "target", "label": f"The sold option{'s' if nshort > 1 else ''} worth $0 at {end}", "note": "BTC above the put" + (" and below the call" if nshort == 2 else "") + ": the whole credit is kept",
               "pnl": round(best, 2), "tone": "good"})
    for m in ([-0.01, -0.02, -0.03, -0.05, -0.10] if nshort == 1 else [-0.10, -0.05, 0.05, 0.10]):
        v = pnl_at(price * (1 + m))
        sc.append({"key": f"m{int(round(m * 100))}", "label": f"BTC {'+' if m > 0 else '−'}{abs(m):.0%} by {end}", "note": wing_note, "pnl": round(v, 2), "tone": "bad" if v < 0 else "good"})
    sc.append({"key": "bt_worst", "label": "Worst trade in the backtest", "note": f"{K['name']}, Delta India 2024-26, at this size ({lc.money(bt['worst'])} at $4,000 with the same loss limit)",
               "pnl": round(bt["worst"] * scale, 2), "tone": "bad"})
    sc.append({"key": "max", "label": "Largest possible loss" + (" (capped by the wing)" if full else " (wing on part of the lots: BTC −20%)" if hedged else " (no wing: BTC −20%)"),
               "note": "beyond the wing every further move is paid by the bought option" if full else "the insurance wing pays back part of a big move; the rest is not capped" if hedged else "a sold option without a wing has no floor",
               "pnl": round(capped if full else min(pnl_at(price * 0.8), pnl_at(price * 1.2)), 2), "tone": "bad"})
    lo, hi = (-0.08, 0.03) if nshort == 1 else (-0.12, 0.12)
    pts = []
    for i in range(0, 81):
        s = price * (1 + lo + (hi - lo) * i / 80)
        v = pnl_at(s)
        beyond = hedged and any((s <= kw if typ == "P" else s >= kw) for _, typ, _, _, kw, _, _ in legs_in)
        what = "Kept the credit: the options end at $0" if value_at(s, False) == 0 else (("Loss capped by the wing" if full else "The wing pays back part of the loss") if beyond else "Ends with a profit" if v > 0 else "Ends with a loss")
        pts.append({"move": round(s / k0 - 1, 6), "btc": round(s, 2), "pnl": round(v, 2), "what": what, "sl": False, **({"naked": round(pnl_at(s, False), 2)} if hedged else {})})
    out.update(ok=True, legs=legs, capital_used=round(sum(l["capital"] for l in legs), 2), credit_per_btc=round(g, 2), credit=round(q * g, 2), fees=round(2 * fees_in * q, 2), notional=round(nshort * q * price, 2),
               breakeven=breakeven, best=round(best, 2), max_profit=round(best, 2), max_loss=round(capped if full else min(pnl_at(price * 0.8), pnl_at(price * 1.2)), 2), max_loss_capped=full,
               worst=round(worst_grid if full else min(pnl_at(price * 0.9), pnl_at(price * 1.1)), 2), target_pnl=round(target_pnl, 2) if target_pnl is not None else None,
               scenarios=sc, curve=pts, now={"move": round(price / k0 - 1, 6), "btc": price, "pnl": round(pnl_at(price), 2), "what": "Kept the credit" if value_at(price, False) == 0 else "Ends in the money", "sl": False},
               bt={"trades": bt["trades"], "win": bt["win"], "worst": round(bt["worst"] * scale, 2), "net": round(bt["net"] * scale, 2)},
               sl_note=K["stop"], target_note=K["exit"], end=end)
    out["capital_left"] = round(capital - out["capital_used"], 2)
    for s_ in out["scenarios"]:
        s_["pct"] = s_["pnl"] / capital
    for p in out["curve"] + [out["now"]]:
        p["pct"] = round(p["pnl"] / capital, 5)
    if nshort == 2:                                                                            # Four Shield: a strangle that pays too little is not sold
        pay = solo.pay_of([px for _, _, _, px, *_ in legs_in], price)
        out["pay"] = pay
        if pay is not None and pay < solo.CHEAP:
            warn.append({"level": "red", "text": f"The rule skips this trade: the put and the call together pay {pay:.3%} of BTC's price, less than {solo.CHEAP:.2%}."})
    if not hedged:
        warn.append({"level": "amber", "text": f"No wing price typed: a 10% move by {end} would cost {lc.signedpct(min(pnl_at(price * 0.9), pnl_at(price * 1.1)) / capital)} of the capital. The rule always buys the insurance wing."})
    if hedged and not full:
        warn.append({"level": "amber", "text": f"The insurance wing covers part of the lots, so the loss is not capped: a 10% move by {end} would cost {lc.signedpct(min(pnl_at(price * 0.9), pnl_at(price * 1.1)) / capital)} "
                                               f"of the capital, a 20% move {lc.signedpct(out['max_loss'] / capital)}."})
    elif full and out["max_loss"] < -0.5 * capital:
        warn.append({"level": "amber", "text": f"At this leverage the largest loss is {lc.signedpct(out['max_loss'] / capital)} of the capital."})
    return out


def next_entry(trade, now=None):
    """(expiry day, entry time) of this trade's next entry: 23:30 the evening before for the strangles, 09:30 / 12:30 on the day for the Day
    Puts. Never a Saturday expiry. While today's trade could still be open (before 16:45) a Day Put shows today's expiry."""
    now = now or datetime.now(IST)
    h, m = ENTRY[trade]
    night = solo.KINDS[trade]["check"] == "night"
    d = now.date() + timedelta(days=1 if night else 0)
    for _ in range(9):
        entry = datetime(d.year, d.month, d.day, h, m, tzinfo=IST) - (timedelta(days=1) if night else timedelta(0))
        if d.weekday() != 5 and now < datetime(d.year, d.month, d.day, 16, 45, tzinfo=IST):
            return d, entry
        d += timedelta(days=1)
    return d, entry


_LIVE = {}


async def live(trade):
    """BTC price, the rule's strikes, marks and best bids from Delta's public API (no keys, read-only). Reused for a few seconds."""
    import time
    trade = trade if trade in SPEC else "day_up"
    hit = _LIVE.get(trade)
    if hit and time.monotonic() - hit[0] < lc.LIVE_TTL:
        return hit[1]
    out = await _live(trade)
    _LIVE[trade] = (time.monotonic(), out)
    return out


async def _live(trade):
    import mtplan as mp
    import optpicks as op
    now = datetime.now(IST)
    d, entry = next_entry(trade, now)
    t = (await op._json("/v2/tickers/BTCUSD")).get("result") or {}
    index, fut = lc._num(t.get("spot_price")), lc._num(t.get("close")) or lc._num(t.get("mark_price"))
    price = fut or index
    chain = await op.chain(d)
    K = solo.KINDS[trade]
    early = round((entry - now).total_seconds() / 3600, 2)
    base = {"strategy": "solo", "trade": trade, "name": K["name"], "expiry": d.isoformat(), "expiry_label": d.strftime("%a %-d %b %Y") + " 17:30 IST", "fetched_ist": now.strftime("%H:%M:%S"), "index": index,
            "futures": fut, "price": price, "entry_label": entry.strftime("%a %H:%M IST"), "hours_to_entry": early, "close_ts": solo.close_at(trade, d),
            "default_leverage": default_leverage(trade)}
    none = {**base, "ok": False, "note": f"Delta has not listed the options for {d.strftime('%a %-d %b')} yet, or no strike is near the rule's price. The BTC price is live; type the premiums."}
    vals = {}
    if SPEC[trade]["wing"]:
        pk = solo.day_put_pick(chain, trade, price) if price else None
        if not pk or not pk[1]:
            return none
        p, w = chain[pk[0]], chain[pk[1]]
        vals = {"put": p["mark"], "put_strike": p["k"], "put_bid": p.get("bid"), "put_wing": w["mark"], "put_wing_strike": w["k"], "put_wing_share": 1.0, "put_wing_ask": w.get("ask"),
                "put_wing_note": f"BUY {w['k']:,.0f} put, ALL the lots"}
    else:
        pr = {s_: v_ for s_, v_ in chain.items() if v_.get("mark")}
        for key, typ, off in SPEC[trade]["legs"]:
            leg = lc.nearest(chain, typ, price * (1 + off)) if price else None
            if not leg or abs(leg["k"] - price * (1 + off)) > 0.01 * price:
                return none
            vals.update({key: leg["mark"], f"{key}_strike": leg["k"], f"{key}_bid": leg.get("bid")})
            opts = [(w_, s_, kk, mp.wing_cost(pr[s_]["mark"], price, {}, d)) for w_, s_, kk in mp.wing_strikes(pr, leg["k"], typ)]
            pk = mp.pick_wing(opts, leg["mark"] - mp.slip(leg["mark"]))
            if pk:
                vals.update({f"{key}_wing": pr[pk["sym"]]["mark"], f"{key}_wing_strike": pk["k"], f"{key}_wing_share": round(pk["share"], 4), f"{key}_wing_note": mp.wing_text(pk, typ)})
    return {**base, "ok": True, **vals, "note": (f"Entry is about {early:.0f} h away: premiums now are higher than they will be at the entry." if early >= 1 else "")}
