"""Closing Bell (owner, 26 Dec 2026: "17:02 MORE PROFIT (the Excel rule) update on site ... give proper signal on site so I will set the automation on Delta ... give proper name").
Admin only. PRACTICE ONLY: nothing here can place an order. It holds no keys, imports no broker and only reads Delta Exchange India's public API. It is a strategy of its own:
Option Picks and every other strategy keep their rules and records.

Since 29 Dec 2026 (owner) Closing Bell is the signal for ONE trade: Option Picks at 17:03, "secure with profit". The same rule, the same lots, the same capital and leverage (optpicks.SIZING), so the two can never
differ. Its first rule of its own (two checks and half, normal or 1.5 times size) ended that day; the practice days before RULE_FROM keep it and are marked.

The rule, for the BTC options that expire at 17:30 IST the same day:
  3 checks     the put bid is at least $10; both bids together are at least 85% of Delta's two mark prices; the cheaper option is at least 15% of both bids
  money        no trade while another trade still holds the money at 17:02: the Saturday Fly is held to 17:30. The One Trade Plan is always closed by 16:55 (owner, 29 Dec 2026)
  size         capital x leverage / 2 / BTC price for each option, whole lots, the same every day
  protection   the put nearest 1.5% below BTC and the call nearest 1.5% above, same lots
  sale         the put and the call at the strike nearest BTC. No stop: everything settles at 17:30

The clock. A person with Delta's Automations needs time, so the call is given at 17:01, two minutes before the sale; protection is bought at 17:02; at 17:03 the checks are read ONCE MORE and the sale is made only if
they still pass. If they do not, only the protection is left: it costs a few dollars. In the study ($4,000, 25x, 1 Apr 2024 - 28 Dec 2026): this order of work $10,265 (395 sales, 161 days with protection only);
decided at 17:01 without the second look $9,494; decided at 17:03 with everything done in that minute $12,007 (494 trades: kept here as "rule").

Prices of the practice trade are the live ones: sold at the best bid, bought at the best ask.
"""
import asyncio
import json
import logging
import math
import os
import time
from datetime import date, datetime, timedelta, timezone

from core import db, iso, now_utc

log = logging.getLogger("closing")
IST = timezone(timedelta(hours=5, minutes=30))
NAME, LINK = "Closing Bell", "/closing-bell"
SIGNAL, BUY, SELL, START = 1740, 1680, 1620, 3600     # seconds before the 17:30 expiry: 17:01, 17:02, 17:03; the live preview starts at 16:30
PUT_MIN, SHARE_MIN, BALANCE_MIN = 10.0, 0.85, 0.15    # the three checks
RULE_FROM = "2026-12-30"                              # first practice day of the 17:03 secure rule; days before it ran the old sizes
WING = 0.015
MAX_LOTS = 10000
OTM_MAX = 5                                           # Delta's Automations go up to 5 strikes away
DEFAULTS = {"enabled": True}                          # the capital and the leverage are Option Picks' own (optpicks.one_size)
COLL, CONF = "closing_trades", "closing_state"
FIRST_DAY = date(2026, 12, 27)                        # first day of the practice record
SIZE_WORD = {0.5: "Half size", 1.0: "Normal size", 1.5: "1.5 times size"}
HEARTBEAT = {"computed_at": None, "error": None}
LIVE = {}                                             # the last look at the order book (not stored)


# ================================================================ the rule (pure)
def times(d):
    st = int(datetime(d.year, d.month, d.day, 12, 0, tzinfo=timezone.utc).timestamp())
    return {"signal": st - SIGNAL, "buy": st - BUY, "sell": st - SELL, "settle": st, "start": st - START}


def decide(put_bid, call_bid, put_mark, call_mark, price):
    """The rule on one look at the order book."""
    pb, cb = put_bid or 0.0, call_bid or 0.0
    marks = (put_mark or 0.0) + (call_mark or 0.0)
    if not price or not put_mark or not call_mark:     # one missing price would make the second check too easy: no trade on half a picture
        return {"action": "SKIP", "step": None, "why": "Delta shows no price for these options", "premium": None, "share": None, "ratio": None, "checks": []}
    prem, share = pb + cb, (pb + cb) / marks
    bal = min(pb, cb) / prem if prem else 0.0
    checks = [{"key": "put", "label": "Put buyers pay at least $10", "value": round(pb, 1), "ok": pb >= PUT_MIN},
              {"key": "share", "label": "Both buyers pay at least 85% of Delta's price", "value": round(share, 4), "ok": share >= SHARE_MIN - 1e-9},
              {"key": "balance", "label": "The cheaper option is at least 15% of both", "value": round(bal, 4), "ok": bal >= BALANCE_MIN - 1e-9}]
    ok = all(c["ok"] for c in checks)
    step = 1.0 if ok else None
    why = "All three checks pass" if ok else next(w for c, w in zip(checks, ("The put is too cheap", "Buyers pay too little for these options", "One side is too small compared with the other")) if not c["ok"])
    return {"action": "TRADE" if ok else "SKIP", "step": step, "why": why, "premium": round(prem, 2), "share": round(share, 4), "ratio": round(prem / price, 6), "checks": checks}


def gap(v):
    """Delta did not send every price the three checks need (a bid or a mark price of the two sold options)."""
    return any(not (v.get(s) or {}).get(k) for s in ("put", "call") for k in ("bid", "mark"))


def _cut(x):
    """A share in percent, cut (never rounded up): 14.96% is 14.9%, so a failed check never looks like a passed one."""
    return f"{int(x * 1000 + 1e-6) / 10:g}%"


def explain(v, busy=None):
    """Every check in plain words with its real number: what it is now, what the rule needs, passed or not. The same numbers as decide(). [] without prices."""
    P, C = v.get("put") or {}, v.get("call") or {}
    d = decide(P.get("bid"), C.get("bid"), P.get("mark"), C.get("mark"), v.get("price"))
    if not d["checks"]:
        return []
    ok, (pb, cb) = {c["key"]: c["ok"] for c in d["checks"]}, (P.get("bid") or 0.0, C.get("bid") or 0.0)
    prem = pb + cb
    small = "put" if pb <= cb else "call"
    busy = busy or v.get("busy")
    return [{"key": "put", "label": "Buyers pay for the put", "now": f"${pb:g}", "need": f"${PUT_MIN:g} or more", "ok": ok["put"]},
            {"key": "share", "label": "Buyers pay, of Delta's price", "now": _cut(d["share"]), "need": f"{SHARE_MIN * 100:g}% or more", "ok": ok["share"]},
            {"key": "balance", "label": f"Smaller side: the {small}, ${min(pb, cb):g} of ${prem:g}", "now": _cut(min(pb, cb) / prem) if prem else "0%", "need": f"{BALANCE_MIN * 100:g}% or more", "ok": ok["balance"]},
            {"key": "money", "label": "Your money is free", "now": "No" if busy else "Yes", "need": "Yes", "ok": not busy}]


def words(rows):
    """The failed checks as one line for the email."""
    return ". ".join(f"{r['label']}: {r['now']}, the rule needs {r['need'][0].lower() + r['need'][1:]}" for r in rows if not r["ok"])


def lots_for(capital, leverage, step, price):
    if not step or not price:
        return 0
    return min(MAX_LOTS, int(max(capital, 0.0) / 2 * leverage * step / price * 1000 + 1e-6))


def delta_leverage(capital, lots, price):
    """The smallest leverage to type on Delta at which the margin of both sold options takes at most 90% of the capital."""
    need = 2 * lots / 1000 * price
    import satpaper
    return satpaper.type_leverage(need / capital) if lots and capital else None


def pick(chain, price):
    """The four options from the live chain: strikes nearest BTC and nearest 1.5% away, and how many strikes away the protection is (Delta calls that OTM 1, 2, ...)."""
    out = {}
    for typ, side in (("P", -1), ("C", 1)):
        ks = sorted((v["k"], s) for s, v in chain.items() if v["type"] == typ)
        if not ks:
            return None
        near = lambda x: min(range(len(ks)), key=lambda i: (abs(ks[i][0] - x), ks[i][0]))
        a, w = near(price), near(price * (1 + side * WING))
        if (w - a) * side <= 0:
            return None
        out[typ] = {"atm": {"sym": ks[a][1], **chain[ks[a][1]]}, "wing": {"sym": ks[w][1], **chain[ks[w][1]]}, "otm": abs(w - a)}
    return out


def look(chain, price, cfg, busy=None):
    """Everything the page and the signal need from one look at the order book. busy: why the money is not free, or None."""
    p = pick(chain, price)
    if not p:
        return None
    q = lambda o: {"sym": o["sym"], "k": o["k"], "bid": o.get("bid"), "ask": o.get("ask"), "mark": o.get("mark")}
    P, C = p["P"], p["C"]
    d = decide(P["atm"].get("bid"), C["atm"].get("bid"), P["atm"].get("mark"), C["atm"].get("mark"), price)
    lots = lots_for(cfg["capital"], cfg["leverage"], d["step"], price)
    if d["action"] == "TRADE" and not lots:
        d = {**d, "action": "SKIP", "why": "The capital does not buy 1 lot"}
    if busy and d["action"] == "TRADE":
        d = {**d, "action": "SKIP", "why": busy}
    return {**d, "price": price, "put": q(P["atm"]), "call": q(C["atm"]), "put_wing": q(P["wing"]), "call_wing": q(C["wing"]), "otm_put": P["otm"], "otm_call": C["otm"],
            "lots": lots if d["action"] == "TRADE" else 0, "normal_lots": lots_for(cfg["capital"], cfg["leverage"], 1.0, price),
            "delta_leverage": delta_leverage(cfg["capital"], lots, price) if d["action"] == "TRADE" else None, "capital": cfg["capital"], "leverage": cfg["leverage"], "busy": busy}


def result_wings(wings, price, settle, day):
    """Net per 1 BTC of each option when only the protection was bought (the second look said skip)."""
    import optpicks as op
    px = [wings["put"]["ask"], wings["call"]["ask"]]
    if any(x is None for x in px):
        return None
    pay = [max(wings["put"]["k"] - settle, 0.0), max(settle - wings["call"]["k"], 0.0)]
    fees = sum(op.fee(x, 1, price, {}, day) + op.fee(y, 1, settle, {}, day) for x, y in zip(px, pay))
    gross = sum(pay) - sum(px)
    return {"gross": round(gross, 4), "fees": round(fees, 4), "net": round(gross - fees, 4)}


def result(sold, wings, price, settle, day):
    """Net per 1 BTC of each option: sold at the bid, protection bought at the ask, everything settled. None when a price is missing."""
    import optpicks as op
    px = [sold["put"]["bid"], sold["call"]["bid"], wings["put"]["ask"], wings["call"]["ask"]]
    if any(x is None for x in px):
        return None
    k = [sold["put"]["k"], sold["call"]["k"], wings["put"]["k"], wings["call"]["k"]]
    pay = [max(k[0] - settle, 0.0), max(settle - k[1], 0.0), max(k[2] - settle, 0.0), max(settle - k[3], 0.0)]
    fees = sum(op.fee(x, 1, price, {}, day) + op.fee(y, 1, settle, {}, day) for x, y in zip(px, pay))
    gross = px[0] + px[1] - pay[0] - pay[1] - px[2] - px[3] + pay[2] + pay[3]
    return {"gross": round(gross, 4), "fees": round(fees, 4), "net": round(gross - fees, 4)}


# ================================================================ Lot Calculator tab (pure; nothing here places an order)
SL_PCT = 0.99                                         # the safety stop typed on Delta: both sold options together cost 1.99 times what they were sold for
CALC_NEED = (("capital", "the capital"), ("leverage", "the leverage"), ("price", "the BTC price"), ("strike", "the strike"), ("put", "the put bid"), ("call", "the call bid"), ("put_mark", "the put mark price"),
             ("call_mark", "the call mark price"), ("put_wing", "the price of the bought put"), ("call_wing", "the price of the bought call"), ("put_wing_strike", "the strike of the bought put"),
             ("call_wing_strike", "the strike of the bought call"))


def calc(inp, day=None):
    """TRADE or SKIP, the lots, the margin and every result, from the numbers in the boxes. The decision and the lots come from decide() and lots_for(), the signal's own code."""
    import optpicks as op

    def num(k):
        try:
            x = float(inp.get(k))
        except (TypeError, ValueError):
            return None
        return x if math.isfinite(x) and x >= 0 else None
    v = {k: num(k) for k, _ in CALC_NEED}
    missing = [t for k, t in CALC_NEED if v[k] is None or (k not in ("put", "call", "put_wing", "call_wing") and v[k] <= 0)]
    out = {"ok": False, "missing": missing, "warnings": [], "capital": v["capital"], "price": v["price"], "strike": v["strike"]}
    if missing:
        return out
    if not v["put_wing_strike"] < v["strike"] < v["call_wing_strike"]:
        out["warnings"].append({"level": "red", "text": "The bought put must be below the sold strike and the bought call above it"})
        return out
    price, k, kp, kc, cap = v["price"], v["strike"], v["put_wing_strike"], v["call_wing_strike"], v["capital"]
    d = decide(v["put"], v["call"], v["put_mark"], v["call_mark"], price)
    signal_lots = lots_for(cap, v["leverage"], d["step"], price)
    normal = lots_for(cap, v["leverage"], 1.0, price)
    own = num("lots")
    lots = min(MAX_LOTS, int(own)) if own is not None else signal_lots
    lev = num("delta_leverage") or delta_leverage(cap, lots, price) or 25
    out.update(decision=d, signal_lots=signal_lots, normal_lots=normal, lots=lots,
               own=own is not None, delta_leverage=lev)
    if lots <= 0:
        return out
    day = day or datetime.now(IST).date()
    q, prem, paid = lots / 1000, v["put"] + v["call"], v["put_wing"] + v["call_wing"]
    fee = lambda px, at: op.fee(px, 1, at, {}, day)
    fee_in = sum(fee(v[x], price) for x in ("put", "call", "put_wing", "call_wing"))

    def pnl(s):
        """Held to 17:30 with BTC settling at s, after all fees."""
        pay = (max(k - s, 0.0), max(s - k, 0.0), max(kp - s, 0.0), max(s - kc, 0.0))
        return (prem - paid - pay[0] - pay[1] + pay[2] + pay[3] - fee_in - sum(fee(x, s) for x in pay)) * q
    hw = prem * (1 + SL_PCT) * 1.02                                               # bought back 2% above the stop, one option carrying nearly all of it
    stop = (prem - hw - paid - fee_in - fee(hw, price)) * q
    margin = 2 * q * price / lev
    used = margin + (paid + fee_in) * q
    span = max(0.02, 1.25 * max(k - kp, kc - k) / price)
    xs = sorted({round(price * (1 - span + 2 * span * i / 120), 1) for i in range(121)} | {k, kp, kc})
    what = lambda s, x: "The protection stops the loss" if s <= kp or s >= kc else "Profit" if x > 0 else "Loss"
    curve = [{"btc": s, "pnl": round(pnl(s), 2), "pct": round(pnl(s) / cap, 5), "move": round(s / k - 1, 6), "what": what(s, pnl(s)), "sl": False} for s in xs]

    def edge(side):
        """Where the result is zero, found on the straight part between the strike and the protection."""
        a, b = k, kp if side < 0 else kc
        if pnl(a) <= 0 or pnl(b) >= 0:
            return None
        for _ in range(50):
            m = (a + b) / 2
            a, b = (m, b) if pnl(m) > 0 else (a, m)
        return round(a, 1)
    best, worst = pnl(k), min(p["pnl"] for p in curve)
    stop = max(stop, worst)                                                       # the protection can already be reached before the stop
    sc = [("best", f"BTC settles at {k:,.0f}", "The most you can win", best)]
    sc += [(f"m{m}", f"BTC moves ${m}", "Up or down from the strike, the worse side", min(pnl(k - m), pnl(k + m))) for m in (100, 200, 300)]
    sc += [("stop", "The 99% stop is hit", "Both sold options bought back at about twice the premium", stop), ("worst", "A big jump and the stop fails", "The protection stops the loss here", worst)]
    out.update(ok=True, btc=round(q, 3), premium=round(prem * q, 2), protection=round(paid * q, 2), fees_in=round(fee_in * q, 2), margin=round(margin, 2), capital_used=round(used, 2), capital_left=round(cap - used, 2),
               best=round(best, 2), worst=round(worst, 2), stop_loss=round(stop, 2), breakeven=[x for x in (edge(-1), edge(1)) if x is not None], curve=curve,
               now={"btc": price, "pnl": round(pnl(price), 2), "pct": round(pnl(price) / cap, 5), "move": round(price / k - 1, 6), "what": what(price, pnl(price)), "sl": False},
               scenarios=[{"key": a, "label": b, "note": c, "pnl": round(x, 2), "pct": round(x / cap, 5)} for a, b, c, x in sc])
    if used > cap:
        out["warnings"].append({"level": "red", "text": f"The margin does not fit: about ${used:,.0f} is needed and the capital is ${cap:,.0f}. Use at least {delta_leverage(cap, lots, price)}x on Delta, or fewer lots."})
    if lev >= 40:
        out["warnings"].append({"level": "amber", "text": f"{lev:g}x on Delta brings the liquidation price closer. Keep the 99% stop."})
    if -worst > 0.25 * cap:
        out["warnings"].append({"level": "amber", "text": f"If BTC jumps and the stop fails, this size loses {-worst / cap:.0%} of the capital."})
    return out


_CALC = {}


async def calc_live(now_ts=None):
    """BTC, the four options and their prices from Delta's public API for the boxes of the calculator. After 17:30 it shows tomorrow's options."""
    now_ts = now_ts or time.time()
    if _CALC and now_ts - _CALC["at"] < 4:
        return _CALC["v"]
    cfg, d = await settings(), datetime.fromtimestamp(now_ts, IST).date()
    if now_ts >= times(d)["settle"]:
        d += timedelta(days=1)
    v, T = await _look(d, cfg), times(d)
    base = {"settings": {"capital": cfg["capital"], "leverage": cfg["leverage"]}, "expiry": d.isoformat(), "signal_ts": T["signal"], "now": now_ts, "fetched_ist": _hm(now_ts)}
    if not v or any(v[x][y] is None for x, y in (("put", "bid"), ("call", "bid"), ("put", "mark"), ("call", "mark"), ("put_wing", "ask"), ("call_wing", "ask"))):
        return {**base, "ok": False, "price": v and v["price"], "note": "Delta shows no full set of prices for these options just now. Type the prices in, or try again."}
    out = {**base, "ok": True, "price": v["price"], "strike": v["put"]["k"], "put": v["put"]["bid"], "call": v["call"]["bid"], "put_mark": v["put"]["mark"], "call_mark": v["call"]["mark"], "put_wing": v["put_wing"]["ask"],
           "call_wing": v["call_wing"]["ask"], "put_wing_strike": v["put_wing"]["k"], "call_wing_strike": v["call_wing"]["k"], "otm_put": v["otm_put"], "otm_call": v["otm_call"], "early": now_ts < T["signal"] - 900}
    _CALC.update(at=now_ts, v=out)
    return out


# ================================================================ backtest
_BT = {}


def history():
    if "doc" not in _BT:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "closing_history.json")) as f:
            d = json.load(f)
        for k in ("rule", "signal"):
            d[k] = [dict(zip(d["cols"], r)) for r in d[k]]
        _BT["doc"] = d
    return _BT["doc"]


MONTHS = 33                                           # 1 Apr 2024 - 28 Dec 2026, as the Excel


def sized(rows, capital, leverage):
    """Rows at a size, with fixed and compounded results; the same arithmetic as the Excel."""
    years = MONTHS / 12
    out, eq, pk, dd, bal, bpk, bdd = [], 0.0, 0.0, 0.0, capital, capital, 0.0
    y, m = {}, {}
    for r in rows:
        lots = lots_for(capital, leverage, 1.0, r["price"])
        net = r["net"] * lots / 1000
        eq += net; pk = max(pk, eq); dd = max(dd, pk - eq)
        bal += r["net"] * lots_for(bal, leverage, 1.0, r["price"]) / 1000
        bpk = max(bpk, bal); bdd = max(bdd, 1 - bal / bpk if bpk > 0 else 0.0)
        for box, key in ((y, r["day"][:4]), (m, r["day"][:7])):
            b = box.setdefault(key, {"trades": 0, "wins": 0, "net": 0.0}); b["trades"] += r["sold"]; b["wins"] += bool(r["sold"] and net > 0); b["net"] += net
        out.append({"day": r["day"], "price": r["price"], "kp": r["kp"], "kc": r["kc"], "premium": round(r["put"] + r["call"], 1), "settle": r["settle"], "sold": bool(r["sold"]), "lots": lots, "net": round(net, 2), "total": round(eq, 2)})
    nets = [x["net"] for x in out]
    n, w = sum(x["sold"] for x in out), sum(x["sold"] and x["net"] > 0 for x in out)
    kept = [x["net"] for x in out if not x["sold"]]
    tab = lambda box, k: [{k: a, "trades": b["trades"], "wins": b["wins"], "net": round(b["net"], 2)} for a, b in sorted(box.items())]
    return {"stats": {"trades": n, "wins": w, "losses": n - w, "win_rate": w / n if n else None, "net": round(eq, 2), "monthly": round(eq / years / 12, 2), "yearly_return": eq / years / capital if capital else None,
                      "max_dd": round(dd, 2), "max_dd_pct": dd / capital if capital else None, "worst": min(nets, default=None), "best": max(nets, default=None), "compounded": round(bal - capital, 2), "compounded_end": round(bal, 2), "compounded_dd": bdd,
                      "days": len(out), "protection_only": len(kept), "protection_cost": round(sum(kept), 2)}, "years": tab(y, "year"), "months": tab(m, "month"), "trades": out}


def backtest(capital, leverage):
    h = history()
    return {"from": h["from"], "to": h["to"], "source": h["source"], "capital": capital, "leverage": leverage, "signal": sized(h["signal"], capital, leverage), "rule": sized(h["rule"], capital, leverage)}


# ================================================================ settings
async def settings():
    """On or off is Closing Bell's own; the capital and the leverage are those of Option Picks: one size for one trade."""
    import optpicks as op
    s = await db[CONF].find_one({"_id": "settings"}) or {}
    return {"enabled": s.get("enabled", DEFAULTS["enabled"]), **op.one_size(await op.get_sizing())}


async def save_settings(patch, who):
    import optpicks as op
    patch = patch or {}
    size = {k: patch[k] for k in ("capital", "leverage") if patch.get(k) is not None}
    if "enabled" in patch and patch["enabled"] is not None:
        if not isinstance(patch["enabled"], bool):
            raise ValueError("On or off")
        await db[CONF].update_one({"_id": "settings"}, {"$set": {"enabled": patch["enabled"], "by": who, "at": iso(now_utc())}}, upsert=True)
    elif not size:
        raise ValueError("Nothing to change")
    if size:
        await op.set_one_size(size, who)
    LIVE.clear()


async def called(d):
    """The call given at 17:01 on day d, or None (switched off, or the server did not run)."""
    return ((await db[COLL].find_one({"_id": d.isoformat()})) or {}).get("signal")


async def busy(d, now_ts):
    """Why the money of Option Picks is not free at 17:02 on day d, or None. One account, one trade at a time (owner, 29 Dec 2026). The Saturday Fly is held to 17:30 (30 Dec 2026); the One Trade Plan is over by 16:55, so only a trade kept under an older rule could block here."""
    T = times(d)
    try:
        fly = await db.satpaper_trades.find_one({"_id": d.isoformat(), "status": "open"})
        if fly and (fly.get("close") or T["settle"]) > T["buy"]:
            return f"The Saturday Fly still uses the money until {_hm(fly.get('close') or T['settle'])[:5]}"
        async for x in db.solo_trades.find({"expiry": d.isoformat(), "status": "open"}):
            end = T["settle"] if x.get("hold") else x.get("close_at") or 0
            if end > T["buy"]:
                return f"The {x.get('name') or 'Down Strangle'} still uses the money until {_hm(end)[:5]}"
    except Exception as e:
        log.warning("closing busy: %s", e)
    return None


# ================================================================ the daily run
async def _look(d, cfg):
    import optpicks as op
    chain, tick = await asyncio.gather(op.chain(d), op._json("/v2/tickers/BTCUSD"))
    t = tick.get("result") or {}
    price = float(t.get("close") or t.get("mark_price") or 0) or None
    return look(chain, price, cfg, await busy(d, time.time())) if price and chain else None


def _hm(ts):
    return datetime.fromtimestamp(ts, IST).strftime("%H:%M:%S")


WAIT_CALL, WAIT_SELL = 40, 12                         # a price is missing on Delta: look again for this many seconds before the call, and before the second look, is made without it


def advance(doc, v, now_ts, T):
    """What the present look at the order book adds to today's record. Pure: returns the new fields ({} = nothing yet)."""
    new = {}
    if v and gap(v) and (T["signal"] <= now_ts < T["signal"] + WAIT_CALL or T["sell"] <= now_ts < T["sell"] + WAIT_SELL):
        return {}
    if "signal" not in doc:
        if T["signal"] <= now_ts < T["sell"] and v:
            new["signal"] = {**v, "at": _hm(now_ts), "late": now_ts > T["signal"] + 40}
            new["status"] = "signal" if v["action"] == "TRADE" else "skipped"
        elif now_ts >= T["sell"]:
            return {"status": "missed", "why": "The server or Delta did not answer between 17:01 and 17:03"}
        else:
            return {}
    sig = new.get("signal") or doc["signal"]
    if not v:
        return new
    if sig["action"] == "TRADE" and "wings" not in doc and T["buy"] <= now_ts < T["sell"] + 60:
        new["wings"] = {"at": _hm(now_ts), "put": v["put_wing"], "call": v["call_wing"], "price": v["price"]}
    if "rule" not in doc and T["sell"] <= now_ts < T["sell"] + 60:
        sold = {"at": _hm(now_ts), "put": v["put"], "call": v["call"], "price": v["price"]}
        new["rule"] = {"action": v["action"], "step": v["step"], "lots": v["lots"], "why": v["why"], "ratio": v["ratio"], "share": v["share"],
                       "sold": sold, "wings": {"put": v["put_wing"], "call": v["call_wing"]}}
        if sig["action"] == "TRADE":                       # the second look: sell only if the checks still pass
            if v["action"] == "TRADE":
                new["sold"] = sold
                new["status"] = "open"
            else:
                new["status"] = "kept"
                new["why2"] = v["why"]
    return new


def close(doc, settle, d):
    """The results once Delta's settlement price is known. Pure."""
    out = {"settle": settle, "closed_at": iso(now_utc())}
    if doc.get("sold") and doc.get("wings"):
        r = result(doc["sold"], doc["wings"], doc["sold"]["price"], settle, d)
        q = doc["signal"]["lots"] / 1000
        out.update(status="closed" if r else "no price", net_btc=r and r["net"], net=round(r["net"] * q, 2) if r else None, fees=round(r["fees"] * q, 2) if r else None)
    elif doc.get("status") == "kept" and doc.get("wings"):
        r = result_wings(doc["wings"], doc["wings"]["price"], settle, d)
        q = doc["signal"]["lots"] / 1000
        out.update(status="protection only" if r else "no price", net_btc=r and r["net"], net=round(r["net"] * q, 2) if r else None, fees=round(r["fees"] * q, 2) if r else None)
    elif doc.get("status") in ("open", "signal", "kept"):
        out.update(status="no price", why="An option had no price at the trade")
    ru = doc.get("rule")
    if ru and ru["action"] == "TRADE":
        r = result(ru["sold"], ru["wings"], ru["sold"]["price"], settle, d)
        out["rule_net"] = round(r["net"] * ru["lots"] / 1000, 2) if r else None
    elif ru:
        out["rule_net"] = 0.0
    return out


def message(sig):
    """The signal in words, for the email and the phone."""
    if sig["action"] == "SKIP":
        return f"{NAME}: SKIP today", [("Do now", "Do not trade Option Picks today. Delete both automations before 5:02 PM"), ("Why", words(explain(sig)) or sig["why"])]
    return f"{NAME}: TRADE, {sig['lots']:,} lots", [
        ("Lots of each option", f"{sig['lots']:,}"), ("Leverage to type on Delta", f"{sig['delta_leverage']}x"), ("5:02 PM", f"Buy strangle: call OTM {sig['otm_call']}, put OTM {sig['otm_put']}"),
        ("5:03 PM", "Look at the page once more. Still TRADE: sell straddle, ATM. SKIP: do not sell, delete the sale"), ("Why", sig["why"])]


async def _tell(key, subject, lines):
    try:
        import myalerts
        if await myalerts.on("closing"):
            await myalerts.send(key, "closing", subject, lines, LINK)
    except Exception:
        log.exception("closing alert")


async def step(now_ts=None):
    now_ts = now_ts or time.time()
    cfg, d = await settings(), datetime.fromtimestamp(now_ts, IST).date()
    T = times(d)
    if T["start"] <= now_ts < T["settle"]:
        v = None
        try:
            v = await _look(d, cfg)
        except Exception as e:
            log.warning("closing look: %s", e)
        if v:
            LIVE.update(day=d.isoformat(), at=now_ts, view=v)
        if d >= FIRST_DAY and cfg["enabled"] and now_ts >= T["signal"]:
            key = d.isoformat()
            doc = await db[COLL].find_one({"_id": key}) or {}
            if doc.get("status") not in ("missed",):
                new = advance(doc, v, now_ts, T)
                if new:
                    await db[COLL].update_one({"_id": key}, {"$set": {"day": key, **new}}, upsert=True)
                    if "signal" in new:
                        asyncio.create_task(_tell(f"closing-{key}-signal", *message(new["signal"])))
                    if new.get("status") == "kept":
                        asyncio.create_task(_tell(f"closing-{key}-kept", f"{NAME}: do NOT sell now", [("Do now", "Delete the sale. Keep the two bought options, they settle by themselves at 5:30 PM"), ("Why", new["why2"])]))
    async for doc in db[COLL].find({"settle": {"$exists": False}, "rule": {"$exists": True}}):
        day = date.fromisoformat(doc["day"])
        if now_ts < times(day)["settle"] + 60 or now_ts > times(day)["settle"] + 5 * 86400:
            continue
        import optpicks as op
        settle = next((p["settle"] for p in (await op.products(day)).values() if p.get("settle")), None)
        if not settle:
            continue
        out = close(doc, settle, day)
        await db[COLL].update_one({"_id": doc["_id"]}, {"$set": out})
        if out.get("net") is not None:
            asyncio.create_task(_tell(f"closing-{doc['day']}-closed", f"{NAME}: closed {'+' if out['net'] >= 0 else '−'}${abs(out['net']):,.2f} (practice)", [("Settlement", f"{settle:,.1f}"), ("Lots", f"{doc['signal']['lots']:,}"), ("Result after fees", f"{'+' if out['net'] >= 0 else '−'}${abs(out['net']):,.2f}")]))


def pace(now_ts):
    """Seconds to the next pass; never sleeps past 17:01, 17:02 or 17:03."""
    T = times(datetime.fromtimestamp(now_ts, IST).date())
    base = 5 if T["signal"] - 60 <= now_ts < T["sell"] + 60 else 15 if T["start"] - 60 <= now_ts < T["settle"] + 900 else 60
    nxt = min((T[k] - now_ts for k in ("start", "signal", "buy", "sell") if T[k] > now_ts), default=base)
    return max(0.3, min(base, nxt + 0.2))


async def loop():
    await asyncio.sleep(20)
    while True:
        try:
            await step()
            HEARTBEAT.update(computed_at=iso(now_utc()), error=None)
        except Exception as e:
            HEARTBEAT["error"] = str(e)[:160]
            log.exception("closing pass failed")
        await asyncio.sleep(pace(time.time()))


# ================================================================ the page
RULES = [
    {"label": "Which trade", "text": "Option Picks at 17:03, nothing else. BTC options of Delta Exchange India that expire at 17:30 the same day. One Trade Plan and Saturday Fly have their own clocks."},
    {"label": "17:01, the call", "text": "TRADE only when all three checks pass: put buyers pay $10 or more; both buyers pay 85% or more of Delta's price; the cheaper option is 15% or more of both. If one fails: SKIP the day."},
    {"label": "Money", "text": "SKIP also on a Saturday when the Saturday Fly is open: it uses the money until 17:30. One Trade Plan is always closed by 16:55, so it never blocks this trade."},
    {"label": "17:02, protection", "text": "Buy one put about 1.5% below BTC and one call about 1.5% above, with the same lots."},
    {"label": "17:03, look again", "text": "The three checks are read once more. Still TRADE: sell the put and the call at the strike nearest BTC. Now SKIP: do not sell; the protection alone costs a few dollars."},
    {"label": "Exit", "text": "No stop. Everything settles at 17:30 at Delta's settlement price. The protection limits the loss."},
    {"label": "Lots", "text": "Capital × leverage ÷ 2 ÷ BTC price × 1,000 for each option. The same size every day."},
]


async def dashboard(now_ts=None):
    now_ts = now_ts or time.time()
    cfg, d = await settings(), datetime.fromtimestamp(now_ts, IST).date()
    T = times(d)
    phase = "before" if now_ts < T["start"] else "preview" if now_ts < T["signal"] else "signal" if now_ts < T["sell"] else "open" if now_ts < T["settle"] else "done"
    docs = [x async for x in db[COLL].find({}).sort("_id", -1).limit(400)]
    today = next((x for x in docs if x["_id"] == d.isoformat()), None)
    journal, tot, rt = [], 0.0, 0.0
    for x in reversed(docs):
        s = x.get("signal") or {}
        tot += x.get("net") or 0.0; rt += x.get("rule_net") or 0.0
        journal.append({"day": x["_id"], "status": x.get("status"), "why": x.get("why") or s.get("why"), "action": s.get("action"), "step": s.get("step"), "lots": s.get("lots"), "premium": s.get("premium"),
                        "strike": (x.get("sold") or {}).get("put", {}).get("k"), "sold": [x["sold"][k]["bid"] for k in ("put", "call")] if x.get("sold") else None, "settle": x.get("settle"),
                        "net": x.get("net"), "total": round(tot, 2), "rule_action": (x.get("rule") or {}).get("action"), "rule_step": (x.get("rule") or {}).get("step"), "rule_net": x.get("rule_net"), "rule_total": round(rt, 2), "why2": x.get("why2"), "old_rule": x["_id"] < RULE_FROM})
    done = [j for j in journal if j["net"] is not None]
    fresh = LIVE.get("day") == d.isoformat() and now_ts - LIVE.get("at", 0) < 90
    if today:
        today = {k: v for k, v in today.items() if k != "_id"}
    return {"name": NAME, "now": now_ts, "day": d.isoformat(), "times": T, "phase": phase, "next_signal": T["signal"] if now_ts < T["signal"] else T["signal"] + 86400, "first_day": FIRST_DAY.isoformat(),
            "live": LIVE.get("view") if fresh else None, "live_at": LIVE.get("at") if fresh else None, "today": today, "settings": cfg, "journal": journal[::-1],
            "summary": {"days": len(journal), "trades": len(done), "wins": sum(j["net"] > 0 for j in done), "net": round(tot, 2), "rule_net": round(rt, 2), "skipped": sum(j["status"] == "skipped" for j in journal)},
            "rules": RULES, "limits": {"put_min": PUT_MIN, "share_min": SHARE_MIN, "balance_min": BALANCE_MIN}, "rule_from": RULE_FROM, "otm_max": OTM_MAX}
