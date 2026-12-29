"""Market Plan (secure version) · paper trading. Owner, 8 Dec 2026: "deploy on our site SECURE plan, give me signal before entry
trade and start paper trading and rule also". Admin only. PAPER ONLY.

Nothing here can place an order: it holds no keys, imports no broker, and only reads Delta Exchange India's public API.

The rule is the backtested one (Delta India Mar 2024 - 18 Dec 2026, 774 trades, 97.4% wins, $225 a month on $4,000 at 10x, max drawdown $581 = 14.5%):
  market   one minute before each entry, BTC's 30-day change on the Delta BTCUSD perpetual: the close of the 1-minute candle that ends at
           the entry, against the close of the same minute 30 days earlier. Up above +5%, Down below -5%, Range in between.
  down     checked at 23:29 IST the evening before an expiry (Sunday to Friday expiries): if Down, at 23:30 sell the put nearest 4% below
           and the call nearest 4% above, for the next day's 17:30 IST expiry.
  up       checked at 10:29 IST (Sunday to Friday): if Up, at 10:30 sell the put nearest 2% below, today's expiry.
  range    checked at 12:29 IST (Monday to Friday): if Range, at 12:30 sell the put nearest 1% below, today's expiry.
  target   every slot takes profit when the sold legs cost 20% of the credit or less (80% kept; owner, 19 Dec 2026), checked on each completed
           15-minute mark candle up to 16:45 IST.
  hold     (owner, 22 Dec 2026: the best tested version) a trade that has not reached the target by 16:45 is NOT bought back: it is held to the
           17:30 IST expiry and every leg and wing settles at Delta's settlement price. Before: bought back at 16:45. Same 774 trades at
           $4,000 x 10x: $7,643 vs $6,705, worst trade -$565 vs -$669, max drawdown $581 vs $669, more in both halves of the record
           (research2/deep2, research2/best). It leaves the position and its margin open while Option Picks enters at 17:06 (owner's decision).
           A paper trade keeps the target and the exit it opened with (doc["take"], doc["hold"]; older trades: LEGACY_TAKE, 16:45 buy-back).
           Night Strangle passes its own 50% target and keeps the 16:45 buy-back.
  one      only one trade at a time: a slot is skipped while an earlier trade is still open. Never on Saturday,
           never open Friday 23:30 - Saturday 17:30 (the owner's Option Picks and ETH Friday trades).
  prices   option marks are the closes of Delta's 15-minute MARK candles (the backtest's data): the entry uses the candle that ends at the
           entry. Strikes: the nearest listed strike (launched by the entry, with a mark), ties to the lower strike, at most 1% of the
           price away. Paper fills: mark less max($0.10, 1%) when selling, mark plus max($0.10, 1%) when buying back.
  fees     Delta's option fee (rate x BTC price, capped at a share of the premium) + 18% GST, on entry and on exit.
  size     capital x leverage / (sold legs x BTC price), rounded down to 0.001 BTC per leg: the strangle has half the money on each leg.
  wing     (owner, 9 Dec 2026) the insurance wing: for each sold option, at the entry, the nearest listed strike about 1/2/3/5% further out
           that costs at most 10% of the premium received is bought with the same lots; if none is that cheap, the nearest one is bought with
           its lots cut so it costs exactly 10% of the premium. Sold back when the target is hit (left to expire when worth under $0.50),
           otherwise settled at 17:30 with the sold legs.

Beside the rule's paper fills it records the live best bid / ask when the bot saw the entry and the exit (the honest check of whether
the rule's prices could be traded). The rule result is rebuilt from Delta's candles on every pass, so a restart loses nothing.
Signals: 5 minutes before an entry whose market type already matches (strikes final 1 minute before), and at entry, 16:45 (when the trade is held on) and exit, an alert goes
to the admin (email by the site's alert switches, and push to admin devices).
"""
import asyncio
import json
import logging
import math
from datetime import date, datetime, timedelta, timezone

from core import db, iso, now_utc

log = logging.getLogger("mtplan")
IST = timezone(timedelta(hours=5, minutes=30))
NAME = "Market Plan · insurance wing · paper"
COLL, EVENTS, STATE = "mtplan_trades", "mtplan_events", "mtplan_state"
DEFAULTS = {"enabled": True, "capital": 4000.0, "leverage": 10.0}
FIRST_DAY = date(2026, 12, 9)                 # first expiry traded: its down check is 8 Dec 23:29 IST
STEP = 900                                    # 15-minute mark candles, as the backtest
LATE = 1560                                   # 17:04 IST = expiry - 26 minutes: the Saturday Fly's close (owner, 25 Dec 2026). The One Trade Plan's own last close is solo.LATE (16:55 since 29 Dec 2026). The Market Plan itself does not use either.
LATE_EXIT = "Close 17:04"
late_exit = lambda close: f"Close {_ist(close, '%H:%M')}"      # the words of a timed close, from its own time
CLOSE = 2700                                  # 16:45 IST = expiry - 45 minutes: the last target check (older trades and Night Strangle: the buy-back)
HOLD = True                                   # no buy-back at 16:45: held to the 17:30 settlement (owner, 22 Dec 2026)
RETIRED = True                                # owner, 23 Dec 2026: the Market Plan is off the site (the One Trade Plan took its place). Its paper bot
                                              # opens no new trade and sends no email or push; a trade that was open is carried to its exit and recorded.
                                              # The rule code below stays: the One Trade Plan (solo.py) runs on it. False brings the bot back.
DAY30 = 30 * 86400
LOT = 0.001
TICK = 30
SIGNAL_AHEAD = 300                            # pre-entry signal 5 minutes before (owner, 9 Dec 2026); strikes final one minute before
SLOTS = {
    "down": {"h": 18, "legs": (("P", -0.04), ("C", 0.04)), "take": 0.8, "market": "Down", "weekdays": (0, 1, 2, 3, 4, 6),
             "label": "Down market: BTC strangle 4% (put 4% below + call 4% above)", "entry": "23:30 IST the evening before"},
    "up": {"h": 7, "legs": (("P", -0.02),), "take": 0.8, "market": "Up", "weekdays": (0, 1, 2, 3, 4, 6),
           "label": "Up market: BTC put 2% below", "entry": "10:30 IST"},
    "range": {"h": 5, "legs": (("P", -0.01),), "take": 0.8, "market": "Range", "weekdays": (0, 1, 2, 3, 4),
              "label": "Range market: BTC put 1% below", "entry": "12:30 IST"},
}
ORDER = ("down", "up", "range")
LEGACY_TAKE = {"down": 0.5, "up": None, "range": None}      # the targets before 19 Dec 2026: a paper trade opened then keeps them


def take_of(slot, doc=None):
    """The profit target a trade runs with: the one stored when it opened, the old one for a trade opened before 19 Dec 2026, else today's."""
    if doc is not None and doc.get("legs"):
        return doc["take"] if "take" in doc else LEGACY_TAKE[slot]
    return SLOTS[slot]["take"]


def hold_of(doc=None):
    """True when a trade is held to the 17:30 settlement: the exit stored when it opened; trades from before 22 Dec 2026 are bought back at 16:45."""
    if doc is not None and doc.get("legs"):
        return bool(doc.get("hold"))
    return HOLD


def take_label(take):
    return f"Take {round(take * 100)}%" if take else None


SETTLED = "Settle 17:30"
BACKTEST = {"period": "Delta India 15 Feb 2024 - 18 Dec 2026", "capital": 16000, "leverage": 10, "stop": "no stop, 80% profit target, held to the 17:30 settlement, with the insurance wing", "trades": 774,
            "per_month": 22.8, "win": 0.974, "net_fixed": 30598, "net_comp": 84705, "avg_month": 900, "max_dd_fixed": 0.146, "max_dd_comp": 0.146, "worst": -2262,
            "losing_months": "3 of 34", "years": {"2024": 11576, "2025": 6165, "2026": 12856},
            "without_wing": {"net_fixed": 34609, "net_comp": 112394, "worst": -2256, "max_dd_fixed": 0.141, "max_dd_comp": 0.142}}
# owner, 22 Dec 2026: recomputed for the hold to 17:30 from mtplan_history.json (research2/best/site_hist.py).
# owner, 9 Dec 2026: the plan with the insurance wing (reduced lots), $16,000 x 10x. Research: Delta India 2024-26 with 1-minute and 15-minute
# marks; 752 of 772 trades bought a wing (448 full lots, the rest cut to 10%). Delta global 2021-26: 87% of the profit, worst -$3,786 (plan -$4,910).

# ---------------------------------------------------------------- insurance wing (owner, 9 Dec 2026: "Reduced-lot wing: rule, else NEAREST wing cut to 10%")
# For each sold option, at the entry, look at the listed strikes about 1%, 2%, 3% and 5% further out (same expiry). Buy the NEAREST one that costs
# at most 10% of the premium received (mark + slippage + fee + GST), with the same lots. If none is that cheap, buy the nearest one anyway with its
# lots cut so it costs exactly 10% of the premium. Sold back at the exit with the sold legs (left to expire when worth under $0.50).
WING_BUDGET = 0.10
WING_STEPS = (0.01, 0.02, 0.03, 0.05)


def wing_strikes(prods, k, typ, te=None):
    """[(step, sym, strike)] nearest first: for each step the listed strike nearest k x (1 - step) for a put (1 + step for a call), strictly
    further out than k, launched by te. A strike already taken by a nearer step is not repeated."""
    out, seen = [], set()
    for w in WING_STEPS:
        tgt = k * (1 - w) if typ == "P" else k * (1 + w)
        c = sorted((abs(p["k"] - tgt), p["k"], s_) for s_, p in prods.items() if p.get("type") == typ and ((p["k"] < k) if typ == "P" else (p["k"] > k))
                   and not (te and p.get("launch") and p["launch"] > te))
        if c and c[0][2] not in seen:
            seen.add(c[0][2]); out.append((w, c[0][2], c[0][1]))
    return out


def wing_cost(mark, spot, p, day):
    """What a wing costs per 1 BTC: mark + slippage + Delta fee + GST. None without a price."""
    if mark is None or mark <= 0:
        return None
    return mark + slip(mark) + fee1(mark, spot, p or {}, day)


def pick_wing(options, fill, budget=WING_BUDGET):
    """options [(step, sym, strike, cost per BTC)] nearest first; fill = the premium received per BTC for the sold option.
    The nearest wing costing at most budget x fill, full lots (share 1); otherwise the nearest wing with its lots cut so it costs exactly
    budget x fill (share = budget x fill / cost). Returns {"sym", "k", "share", "cost", "cost_pct", "cut"} or None."""
    ok = [o for o in options if o[3] is not None and o[3] > 0]
    if not ok or not fill or fill <= 0:
        return None
    lim = budget * fill
    for o in ok:
        if o[3] <= lim + 1e-12:
            return {"sym": o[1], "k": o[2], "share": 1.0, "cost": o[3], "cost_pct": o[3] / fill, "cut": False}
    o = ok[0]
    return {"sym": o[1], "k": o[2], "share": lim / o[3], "cost": o[3], "cost_pct": o[3] / fill, "cut": True}


def wing_lots(qty, share):
    return math.floor(qty * share / LOT + 1e-6) * LOT if qty and share else 0.0


def wing_text(w, typ_sold):
    """One line for a ticket / alert: what to buy and why that many lots."""
    if not w:
        return "no wing (none listed with a price)"
    name = "put" if typ_sold == "P" else "call"
    if not w["cut"]:
        return f"BUY {w['k']:,.0f} {name}, ALL the lots (costs {w['cost_pct']:.0%} of the premium, within 10%)"
    return f"BUY {w['k']:,.0f} {name}, only {w['share']:.0%} of the lots (it costs {w['cost_pct']:.0%} of the premium; lots cut so it costs 10%)"


# ---------------------------------------------------------------- premium sign (owner, 9 Dec 2026). A sign only: no trade is skipped.
# How rich the premium is, as implied volatility to the 17:30 IST expiry: the premium, the BTC price, the strike and the time left together
# (the same $20 is cheap with many hours left and rich with few). The strangle has one volatility that prices both legs together.
# Bands = the lowest, middle and highest third of each market's trades on Delta India 2024-25 (research 9 Dec 2026, implied vol measured
# to the expiry at the entry; an earlier version measured it to the trade's exit, which leaked the exit time, and was withdrawn).
# Red where that market's big losses came from (owner's choice): up rich, range middle and rich, down cheap (a weak warning: the cheap
# down trades lost a little on Delta India but all won on Delta global).
YEAR_S = 31_557_600
BANDS = {"Up": (0.354, 0.454), "Range": (0.303, 0.390), "Down": (0.482, 0.584)}
RED = {("Up", "Rich"), ("Range", "Middle"), ("Range", "Rich"), ("Down", "Cheap")}
RED_WHEN = {"Up": "IV above 45.4%", "Range": "IV 30.3% or above", "Down": "IV below 48.2%"}
BT_SIZE = "Delta India 15 Feb 2024 - 18 Dec 2026, $16,000 at 10x, same size every trade, 80% target, held to 17:30, with the insurance wing"
BAND_BT = {("Up", "Cheap"): (107, 1.0, 572, 1, 0), ("Up", "Middle"): (117, 1.0, 1800, 6, 0), ("Up", "Rich"): (75, 0.987, 6746, -2021, 1),
           ("Range", "Cheap"): (102, 1.0, 1874, 1, 0), ("Range", "Middle"): (81, 0.938, 846, -2262, 5), ("Range", "Rich"): (64, 0.953, 6139, -1963, 3),
           ("Down", "Cheap"): (64, 0.984, 139, -1078, 1), ("Down", "Middle"): (75, 0.933, 855, -854, 5), ("Down", "Rich"): (89, 0.944, 11627, -1936, 5)}   # 80% target, held to 17:30, with the wing; sums to the card
BAND_NOTE = {("Up", "Cheap"): "Small premium on a calm morning: small profit, no loss in the backtest.",
             ("Up", "Middle"): "Normal premium: the up market's steadiest band, no loss in the backtest.",
             ("Up", "Rich"): "Rich premium: most of the up profit, but the up market's one big loss (-$2,021) came from here. The trade is still taken: keep the worst day free in cash and do not add lots.",
             ("Range", "Cheap"): "Small premium: small profit, no loss in the backtest.",
             ("Range", "Middle"): "Middle premium: the range market's worst loss (-$2,262) came from here and the profit was thin. The trade is still taken: do not add lots.",
             ("Range", "Rich"): "Rich premium: most of the range profit, but 3 losses. The trade is still taken: keep the worst day free in cash and do not add lots.",
             ("Down", "Cheap"): "Cheap strangle: the smallest down profit and one loss of $1,078, so only a weak warning. The trade is still taken.",
             ("Down", "Middle"): "Normal premium for the strangle.",
             ("Down", "Rich"): "Rich premium: most of the down profit (worst trade -$1,936 in the backtest)."}


def premium_iv(legs, prems, spot, t_years):
    """Implied volatility of the sold premium: legs [(strike, "P" | "C")], prems [$ per 1 BTC]. One number for the strangle (the volatility
    that prices both legs together). None when it cannot be worked out."""
    import optmodel as om
    if not spot or spot <= 0 or t_years is None or t_years <= 0 or not legs or len(prems) != len(legs) or any(p is None or p <= 0 for p in prems):
        return None
    if len(legs) == 1:
        return om.implied_vol(legs[0][1], spot, legs[0][0], t_years, prems[0])
    total = sum(prems)
    f = lambda v: sum(om.price(t, spot, k, t_years, v) for k, t in legs)
    lo, hi = 0.05, 5.0
    if f(hi) < total:
        return hi
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        lo, hi = (mid, hi) if f(mid) < total else (lo, mid)
    return 0.5 * (lo + hi)


def band(mt, iv):
    if mt not in BANDS or iv is None:
        return None
    cheap, rich = BANDS[mt]
    return "Cheap" if iv < cheap else "Middle" if iv < rich else "Rich"


def premium_sign(mt, legs, prems, spot, t_years, when):
    """The green / red sign for a premium: its implied vol, band, colour, the premium where the colour changes right now, and the band's
    backtest record. legs [(strike, type)], prems [$ per BTC]."""
    import optmodel as om
    base = {"market": mt, "when": when, "premium": round(sum(p or 0 for p in prems), 2), "premiums": [round(p, 2) if p else p for p in prems]}
    iv = premium_iv(legs, prems, spot, t_years)
    b = band(mt, iv)
    if b is None:
        return {**base, "ok": False, "why": "no premium or no time left to work out the implied vol" if mt in BANDS else "no market type"}
    cheap, rich = BANDS[mt]
    at = lambda v: round(sum(om.price(t, spot, k, t_years, v) for k, t in legs), 1)
    red = (mt, b) in RED
    n_, win, net, worst, losses = BAND_BT[(mt, b)]
    p_cheap, p_rich = at(cheap), at(rich)
    red_prem = {"Up": f"premium above ${p_rich:,.1f} per BTC", "Range": f"premium ${p_cheap:,.1f} per BTC or above", "Down": f"premium below ${p_cheap:,.1f} per BTC"}[mt]
    return {**base, "ok": True, "iv": round(iv, 4), "band": b, "color": "red" if red else "green", "levels": {"cheap": cheap, "rich": rich},
            "prem_levels": {"cheap": p_cheap, "rich": p_rich}, "red_when": f"{RED_WHEN[mt]} ({red_prem} right now)",
            "title": f"{'RED' if red else 'GREEN'} · {b} premium · IV {iv:.1%}", "text": BAND_NOTE[(mt, b)],
            "bt": {"trades": n_, "win": win, "net": net, "worst": worst, "losses": losses, "size": BT_SIZE}, "hours_left": round(t_years * YEAR_S / 3600, 2)}


def entry_sign(d):
    """The sign of a stored trade at its entry (from the entry marks), for trades with legs."""
    r = d.get("rule") or {}
    if d.get("sign"):
        return d["sign"]
    if not d.get("legs") or not r.get("marks") or not d.get("market") or not d.get("expiry"):
        return None
    day = date.fromisoformat(d["expiry"])
    te = entry_ts(day, d["slot"])
    return premium_sign(d["market"], [(l[1], l[2]) for l in d["legs"]], r["marks"], d.get("spot"), (expiry_ts(day) - te) / YEAR_S, "entry")


def _sign_line(sg):
    if not sg or not sg.get("ok"):
        return "not available"
    return f"{sg['title']} (premium ${sg['premium']:,.1f} per BTC). {sg['text']} Red when {sg['red_when']}."


# ---------------------------------------------------------------- the rule (pure: the backtest and the bot are the same code)
def expiry_ts(day):
    return int(datetime(day.year, day.month, day.day, 12, 0, tzinfo=timezone.utc).timestamp())


def entry_ts(day, slot):
    return expiry_ts(day) - SLOTS[slot]["h"] * 3600


def close_ts(day):
    return expiry_ts(day) - CLOSE


def trades_on(day, slot):
    return day.weekday() in SLOTS[slot]["weekdays"]


def market(chg):
    if chg is None or not math.isfinite(chg):
        return None
    return "Up" if chg > 0.05 else "Down" if chg < -0.05 else "Range"


def chg30(c1m, t):
    """BTC's 30-day change at time t from 1-minute closes {candle start: close}: the candle that ends at t against the first candle that
    starts at or after the same minute 30 days earlier (the backtest's searchsorted). None when the prices are missing or stale."""
    now_keys = [k for k in c1m if t - 60 - 600 <= k <= t - 60]
    then_keys = [k for k in c1m if t - 60 - DAY30 <= k <= t - 60 - DAY30 + 600]
    if not now_keys or not then_keys:
        return None, None, None
    k1, k0 = max(now_keys), min(then_keys)
    if k1 - k0 < 29 * 86400:
        return None, None, None
    p1, p0 = c1m[k1], c1m[k0]
    return p1 / p0 - 1, p1, p0


def entry_mark(series, te):
    """Mark at the entry: the close of the 15-minute candle that ends at te, or the one before (the backtest's forward fill)."""
    for k in (te - STEP, te - 2 * STEP):
        if k in series:
            return series[k]
    return None


def choose(prods, spot, te, slot, marks):
    """Strikes by the rule: [(sym, strike, type)] or None. prods {sym: {k, type, launch}}; marks {sym: {candle start: close}}."""
    out = []
    for typ, off in SLOTS[slot]["legs"]:
        target = spot * (1 + off)
        best = None
        for sym, p in prods.items():
            if p["type"] != typ or (p.get("launch") and p["launch"] > te) or entry_mark(marks.get(sym) or {}, te) is None:
                continue
            key = (abs(p["k"] - target), p["k"])
            if best is None or key < best[0]:
                best = (key, sym)
        if best is None or best[0][0] > 0.01 * spot:
            return None
        out.append((best[1], prods[best[1]]["k"], typ))
    return out


def candidates(prods, spot, te, slot, n=4):
    """The few strikes nearest each target (marks are fetched only for these)."""
    out = set()
    for typ, off in SLOTS[slot]["legs"]:
        target = spot * (1 + off)
        ks = sorted((abs(p["k"] - target), p["k"], s) for s, p in prods.items() if p["type"] == typ and not (p.get("launch") and p["launch"] > te))
        out.update(s for _, _, s in ks[:n])
    return out


slip = lambda m: max(0.10, 0.01 * m)


def fee1(px, spot, p, day):
    taker = p.get("taker") or (0.00015 if day < date(2025, 12, 11) else 0.0001)
    cap = p.get("cap") or (0.05 if day < date(2025, 12, 11) else 0.035)
    return min(taker * spot, cap * max(px, 0.0)) * 1.18


def size(capital, leverage, spot, nlegs):
    if not spot or spot <= 0:
        return 0.0
    return math.floor(capital * leverage / nlegs / spot / LOT + 1e-6) * LOT


def late_ts(day):
    return expiry_ts(day) - LATE


async def late_marks(syms, close, now_ts):
    """{sym: mark at `close`} from Delta's 1-minute mark candles: the candle that ends at `close`, else the newest one of the 5 minutes before it.
    {} until every one has it; two minutes after the close the older ones are taken (a mark that did not move has no new candle)."""
    if now_ts < close:
        return {}
    cs = await asyncio.gather(*(_candles("MARK:" + s, "1m", close - 360, close - 60) for s in syms))
    if now_ts < close + 120 and any(close - 60 not in c for c in cs):
        return {}
    out = {s: c[max(k for k in c if k <= close - 60)] for s, c in zip(syms, cs) if any(k <= close - 60 for k in c)}
    return out if len(out) == len(syms) else {}


def run(day, slot, legs, spot, series, prods, now_ts, qty=None, wings=None, take="slot", hold=False, settle=None, close=None, late=None):
    """The trade from public 15-minute mark candles up to now_ts (only completed candles count). Per 1 BTC per leg, and in dollars with qty.
    wings: [{"sym", "k", "type", "qty", "taker", "cap"}] bought at the entry (insurance wing); their share of the sold lots is qty / the sold qty.
    hold: no buy-back at 16:45; a trade not at its target by then settles at 17:30 at Delta's settlement price (`settle`, None until it is known).
    close: a later buy-back than 16:45 (its own time), at the 1-minute marks `late` ({sym: mark}); the target is still checked every 15 minutes to 16:45.
    Until the marks are in, the trade stays open; five minutes after the close the last 15-minute marks are used."""
    te, tc, tx = entry_ts(day, slot), close_ts(day), expiry_ts(day)
    t_end = close or (tx if hold else tc)
    m0 = [entry_mark(series.get(s) or {}, te) for s, _, _ in legs]
    if any(m is None for m in m0):
        return {"status": "waiting", "why": "no mark price at the entry yet"}
    credit = sum(m0) - sum(slip(m) for m in m0)
    if credit <= 0:
        return {"status": "skipped", "why": "no credit left after slippage", "marks": m0}
    fees_in = sum(fee1(m, spot, prods.get(s, {}), day) for (s, _, _), m in zip(legs, m0))
    take = SLOTS[slot]["take"] if take == "slot" else take
    wings = wings or []
    wm0 = [entry_mark(series.get(w["sym"]) or {}, te) for w in wings]
    sh = [((w.get("qty") or 0) / qty if qty else w.get("share", 0.0)) if m is not None else 0.0 for w, m in zip(wings, wm0)]
    wcost = sum(s_ * (m + slip(m) + fee1(m, spot, w, day)) for w, m, s_ in zip(wings, wm0, sh) if m is not None)
    wlast = [m or 0.0 for m in wm0]
    last, t, kind, xt, xm, now_m, t_now = list(m0), te + STEP, None, None, None, list(m0), None
    while t <= t_end and t <= now_ts:
        cur = [(series.get(s) or {}).get(t - STEP, last[i]) for i, (s, _, _) in enumerate(legs)]
        last = cur
        wlast = [(series.get(w["sym"]) or {}).get(t - STEP, wlast[j]) for j, w in enumerate(wings)]
        now_m, t_now = cur, t
        cost = sum(cur)
        if t == tc and not hold and not close:
            kind, xt, xm = "Close 16:45", t, cur
            break
        if take and t <= tc and cost <= (1 - take) * credit + 1e-9:
            kind, xt, xm = take_label(take), t, cur
            break
        t += STEP
    intr = lambda typ, k: max(k - settle, 0.0) if typ == "P" else max(settle - k, 0.0)
    if kind is None and close and now_ts >= close:
        need = [s for s, _, _ in legs] + [w["sym"] for w in wings]
        if late and all(s in late for s in need):
            kind, xt, xm, wlast = late_exit(close), close, [late[s] for s, _, _ in legs], [late[w["sym"]] for w in wings]
        elif now_ts >= close + 300:
            kind, xt, xm = late_exit(close), close, last
    if kind is None and hold and now_ts >= tx and settle is not None:
        kind, xt, xm = SETTLED, tx, [intr(typ, k) for _, k, typ in legs]
    base = {"marks": m0, "fills": [m - slip(m) for m in m0], "credit": credit, "fees_in": fees_in, "entry_ts": te, "close_ts": t_end, "hold": hold,
            "wing_marks": wm0, "wing_share": sh, "wing_cost": wcost}
    wgross_in = sum(s_ * (m or 0.0) for s_, m in zip(sh, wm0))
    if kind is None:
        cost_now = sum(now_m)
        wnow = sum(s_ * x for s_, x in zip(sh, wlast))
        r = {**base, "status": "open", "last_marks": now_m, "t_now": t_now, "cost_now": cost_now, "take_at": (1 - take) * credit if take else None,
             "settling": bool(hold and now_ts >= tx), "wing_now": wlast, "pnl_now_btc": credit - cost_now - fees_in - wcost + wnow}
    else:
        settled = kind == SETTLED
        exits = list(xm) if settled else [m + slip(m) for m in xm]                    # a settled leg pays its value: no slippage
        fees_out = sum(fee1(m, settle if settled else spot, prods.get(s, {}), day) for (s, _, _), m in zip(legs, xm))
        wx = [intr(w["type"], w["k"]) if s_ > 0 else 0.0 for w, s_ in zip(wings, sh)] if settled else list(wlast)
        wval = sum(s_ * (x - fee1(x, settle, w, day)) for w, x, s_ in zip(wings, wx, sh) if s_ > 0) if settled else \
            sum(s_ * (max(x - slip(x), 0.0) - fee1(x, spot, w, day)) for w, x, s_ in zip(wings, wx, sh) if s_ > 0 and x >= 0.5)
        gross = sum(m0) - sum(xm) - wgross_in + sum(s_ * x for s_, x in zip(sh, wx))
        net = credit - sum(exits) - fees_in - fees_out - wcost + wval
        r = {**base, "status": "closed", "exit": kind, "exit_ts": xt, "exit_marks": xm, "exits": exits, "fees_out": fees_out, "gross_btc": gross,
             "costs_btc": gross - net, "net_btc": net, "wing_exit": wx, "wing_value": wval, "settle": settle if settled else None}
    if qty:
        r["qty"] = qty
        r["credit_usd"] = round(credit * qty, 2)
        r["wing_cost_usd"] = round(wcost * qty, 2)
        if r["status"] == "open":
            r["pnl_now"] = round(r["pnl_now_btc"] * qty, 2)
        else:
            r.update(gross=round(r["gross_btc"] * qty, 2), costs=round(r["costs_btc"] * qty, 2), net=round(r["net_btc"] * qty, 2), wing_value_usd=round(r["wing_value"] * qty, 2))
    return r


def busy(docs, te):
    """True when an earlier trade of the plan is still open at te (one trade at a time)."""
    for d in docs:
        r = d.get("rule") or {}
        if d.get("status") in ("open", "closed") and r.get("entry_ts", 0) < te and (r.get("status") == "open" or r.get("exit_ts", 0) > te):
            return True
    return False


# ---------------------------------------------------------------- Delta's public API
async def _candles(sym, res, s, e):
    import optpicks as op
    return {k: v[3] for k, v in (await op.candles(sym, res, s, e)).items()}


async def _btc_1m(t):
    """1-minute BTCUSD closes around t and around t - 30 days."""
    a = await _candles("BTCUSD", "1m", t - 60 - 660, t)
    b = await _candles("BTCUSD", "1m", t - 60 - DAY30, t - 60 - DAY30 + 660)
    return {**b, **a}


async def _products(day, now_ts):
    import optpicks as op
    out = await op.products(day, "live" if now_ts < expiry_ts(day) else "expired")
    if not out:
        out = await op.products(day, "expired" if now_ts < expiry_ts(day) else "live")
    return out


async def _marks(syms, s, e):
    out = {}
    for sym in syms:
        out[sym] = await _candles("MARK:" + sym, "15m", s, e)
    return out


async def _quotes(day, syms):
    """Live best bid / ask of the legs. None when a leg has no quote."""
    import optpicks as op
    ch = await op.chain(day)
    out = []
    for s in syms:
        x = ch.get(s) or {}
        if not x.get("bid") or not x.get("ask"):
            return None
        out.append({"sym": s, "bid": x["bid"], "ask": x["ask"], "mark": x.get("mark")})
    return out


# ---------------------------------------------------------------- state, settings, alerts
async def settings():
    s = await db[STATE].find_one({"_id": "settings"}) or {}
    out = {k: s.get(k, v) for k, v in DEFAULTS.items()}
    if RETIRED:
        out["enabled"] = False                    # nothing new is opened: slot_step and the signals read this switch
    return out


async def save_settings(patch, who):
    clean = {}
    for k, v in (patch or {}).items():
        if k == "enabled":
            clean[k] = bool(v)
        elif k in ("capital", "leverage"):
            try:
                x = float(v)
            except (TypeError, ValueError):
                raise ValueError(f"{k} must be a number")
            if not math.isfinite(x) or x <= 0 or (k == "leverage" and x > 50) or (k == "capital" and x > 10_000_000):
                raise ValueError("Capital must be above 0 and leverage between 0 and 50")
            clean[k] = x
    if not clean:
        raise ValueError("Nothing to change")
    await db[STATE].update_one({"_id": "settings"}, {"$set": clean}, upsert=True)
    await event("Settings changed by " + who + ": " + ", ".join(f"{k} = {v:g}" if not isinstance(v, bool) else f"{k} = {'on' if v else 'off'}" for k, v in clean.items()), "info")


async def event(text, level="info", day=None):
    await db[EVENTS].insert_one({"at": iso(now_utc()), "text": text, "level": level, "expiry": day.isoformat() if day else None})


def _email_html(subject, lines):
    from html import escape
    from channel_config import CFG
    app = CFG["FRONTEND_URL"].split(",")[0].rstrip("/")
    tr = "".join(f"<tr><td style='padding:4px 12px 4px 0;color:#555'>{escape(k)}</td><td style='padding:4px 0'><b>{escape(str(v))}</b></td></tr>" for k, v in lines)
    return (f"<table role='presentation' width='100%'><tr><td style='padding:24px;font-family:Arial,sans-serif;color:#111'><h2 style='margin:0 0 12px'>{escape(subject)}</h2>"
            f"<table role='presentation'>{tr}</table><p>Open the plan: <a href='{escape(app)}/market-plan'>{escape(app)}/market-plan</a></p>"
            f"<p style='font-size:12px;color:#888'>Paper trading signal: no order was placed. Check the price on Delta before trading.</p></td></tr></table>")


async def alert(key, subject, lines):
    """Send one alert once (dedupe by key): email by the site's alert switches, push to admin devices. Logged in alerts_log."""
    import alert_mode
    import alerts
    import webpush
    from channel_config import CFG
    from core import APP_NAME
    if RETIRED:                                   # off the site: no email, no push (Night Strangle's alerts come through here too)
        return None
    if await db.alerts_log.find_one({"_id": key}, {"_id": 1}):
        return None
    entry = {"_id": key, "at": iso(now_utc()), "channel": "email+push", "kind": "mtplan", "test": False, "subject": subject}
    mode = await alert_mode.get_mode()
    to = CFG.get("ALERT_EMAIL")
    if not mode["effective_armed"]:
        entry["result"] = "email not sent (" + ("kill switch on" if mode["kill_switch"] else "alert mode is OFF") + ")"
    elif not mode["channels"].get("email"):
        entry["result"] = "email not sent (email channel switched off)"
    elif not to:
        entry["result"] = "email not sent (ALERT_EMAIL not configured)"
    else:
        try:
            entry["provider_id"] = await alerts.send_email(to=to, subject=f"{APP_NAME}: {subject}", html=_email_html(subject, lines))
            entry["result"] = "email sent"
        except Exception as e:
            entry["result"] = f"email failed: {str(e)[:160]}"
    pr = await webpush.send(subject, " · ".join(f"{k}: {v}" for k, v in lines[:4]), "/market-plan", key)
    entry["push"] = pr
    try:
        await db.alerts_log.insert_one(entry)
    except Exception:
        pass
    return entry


def _f(x, d=0):
    return f"{x:,.{d}f}"


def _ist(ts, fmt="%a %-d %b %H:%M"):
    return datetime.fromtimestamp(ts, IST).strftime(fmt)


# ---------------------------------------------------------------- the bot
async def slot_step(day, slot, now_ts, docs, cfg):
    """One slot of one expiry. Returns the slot's document (stored)."""
    key = f"{day.isoformat()}-{slot}"
    doc = next((d for d in docs if d["_id"] == key), None) or {"_id": key, "expiry": day.isoformat(), "slot": slot}
    if doc.get("status") in ("closed", "skipped", "no trade"):
        return doc
    te = entry_ts(day, slot)
    if now_ts < te + 60:
        return doc
    if "legs" not in doc:
        if not cfg["enabled"]:
            return doc
        if busy([d for d in docs if d["_id"] != key], te):
            doc.update(status="no trade", why="an earlier trade of the plan was still open (one trade at a time)", checked=iso(now_utc()))
            await db[COLL].replace_one({"_id": key}, doc, upsert=True)
            return doc
        c1 = await _btc_1m(te)
        chg, p1, p0 = chg30(c1, te)
        mt = market(chg)
        if mt is None:
            if now_ts > te + 6 * 3600:
                doc.update(status="skipped", why="no BTC price for the market-type check")
                await db[COLL].replace_one({"_id": key}, doc, upsert=True)
            return doc
        doc.update(market=mt, chg30=chg, btc_now=p1, btc_30d=p0)
        if mt != SLOTS[slot]["market"]:
            doc.update(status="no trade", why=f"{mt} market (BTC {chg:+.1%} over 30 days): this slot trades only in a {SLOTS[slot]['market']} market", checked=iso(now_utc()))
            await db[COLL].replace_one({"_id": key}, doc, upsert=True)
            return doc
        prods = await _products(day, now_ts)
        cand = candidates(prods, p1, te, slot)
        marks = await _marks(sorted(cand), te - 2 * STEP, te)
        legs = choose(prods, p1, te, slot, marks)
        if not legs:
            doc.update(status="skipped", why="no listed strike near the rule's price at the entry", spot=p1)
            await db[COLL].replace_one({"_id": key}, doc, upsert=True)
            await event(f"{day.isoformat()} {slot}: skipped, no listed strike near the rule's price", "warn", day)
            return doc
        qty = size(cfg["capital"], cfg["leverage"], p1, len(legs))
        m0 = [entry_mark(marks.get(s_) or {}, te) for s_, _, _ in legs]
        doc["sign"] = premium_sign(mt, [(k, t) for _, k, t in legs], m0, p1, (expiry_ts(day) - te) / YEAR_S, "entry")
        wopts = {i: wing_strikes(prods, k_, t_, te) for i, (_, k_, t_) in enumerate(legs)}
        wsyms = sorted({s_ for o in wopts.values() for _, s_, _ in o})
        wmarks = await _marks(wsyms, te - 2 * STEP, te) if wsyms else {}
        wings, wnotes = [], []
        for i, (_, k_, t_) in enumerate(legs):
            opts = [(w_, s_, kk, wing_cost(entry_mark(wmarks.get(s_) or {}, te), p1, prods.get(s_), day)) for w_, s_, kk in wopts[i]]
            pk = pick_wing(opts, m0[i] - slip(m0[i]) if m0[i] else 0)
            wq = wing_lots(qty, pk["share"]) if pk else 0.0
            if pk and wq > 0:
                wings.append({"leg": i, "sym": pk["sym"], "k": pk["k"], "type": t_, "qty": wq, "share": pk["share"], "cost_pct": pk["cost_pct"], "cut": pk["cut"],
                              "taker": prods[pk["sym"]].get("taker"), "cap": prods[pk["sym"]].get("cap")})
            wnotes.append(wing_text(pk, t_) if pk and wq > 0 else "no wing: none listed with a price")
        doc.update(spot=p1, legs=[[s, k, t, prods[s].get("taker"), prods[s].get("cap")] for s, k, t in legs], qty=qty, settings=cfg, wings=wings, wing_notes=wnotes, take=SLOTS[slot]["take"], hold=HOLD,
                   seen_live=now_ts < te + 600, created=iso(now_utc()))
        if doc["seen_live"]:
            try:
                doc["market_entry"] = await _quotes(day, [s for s, _, _ in legs])
            except Exception as e:
                doc["market_entry"] = None
                log.warning("mtplan quotes at entry: %s", e)
    legs = [(l[0], l[1], l[2]) for l in doc["legs"]]
    prods = {l[0]: {"k": l[1], "type": l[2], "taker": l[3], "cap": l[4]} for l in doc["legs"]}
    wings = doc.get("wings") or []
    hold = hold_of(doc)
    series = await _marks([s for s, _, _ in legs] + [w["sym"] for w in wings], te - 2 * STEP, min(expiry_ts(day) if hold else close_ts(day), now_ts))
    settle = None
    if hold and now_ts >= expiry_ts(day):
        settle = next((p["settle"] for p in (await _products(day, now_ts)).values() if p.get("settle")), None)
    r = run(day, slot, legs, doc["spot"], series, prods, now_ts, doc.get("qty"), wings, take=take_of(slot, doc), hold=hold, settle=settle)
    if r["status"] == "waiting":
        if now_ts > te + 3 * 3600:
            doc.update(status="skipped", why="no mark price at the entry")
            await db[COLL].replace_one({"_id": key}, doc, upsert=True)
        return doc
    was = doc.get("status")
    doc.update(status=r["status"], rule=r, checked=iso(now_utc()))
    if r["status"] == "skipped":
        doc["why"] = r["why"]
    if r["status"] == "closed" and r["exit"] != SETTLED and doc.get("seen_live") and "market_exit" not in doc and now_ts <= r["exit_ts"] + 600:
        try:
            doc["market_exit"] = await _quotes(day, [s for s, _, _ in legs])
        except Exception:
            doc["market_exit"] = None
    await db[COLL].replace_one({"_id": key}, doc, upsert=True)
    strikes = " / ".join(f"{k:,.0f} {t}" for _, k, t in legs)
    if was is None and r["status"] in ("open", "closed"):
        live = "" if doc.get("seen_live") else " (rebuilt from Delta's history: the bot was not running at the entry)"
        await event(f"{day.isoformat()} {slot}: paper trade opened. Sold {strikes}, {doc['qty']:.3f} BTC per leg, credit ${r.get('credit_usd', 0):,.2f}{live}", "info", day)
        if doc.get("seen_live"):
            await alert(f"mtplan-entry-{key}", f"Market Plan: SELL {strikes} (paper)", [
                ("Market type", f"{doc['market']} (BTC {doc['chg30']:+.1%} over 30 days)"), ("Trade", SLOTS[slot]["label"]), ("Sold", strikes + f" · expiry {_ist(expiry_ts(day), '%a %-d %b')} 17:30 IST"),
                ("Size", f"{doc['qty']:.3f} BTC per leg (${cfg['capital']:,.0f} x {cfg['leverage']:g}x)"), ("Credit", f"${r.get('credit_usd', 0):,.2f} at mark less 1%"),
                *[(f"Insurance wing {i + 1}", f"{n_} · {w['qty']:.3f} BTC" if (w := next((x for x in doc.get('wings') or [] if x['leg'] == i), None)) else n_) for i, n_ in enumerate(doc.get("wing_notes") or [])],
                ("Wing cost", f"${r.get('wing_cost_usd', 0):,.2f}"),
                ("Exit", (f"buy back as soon as the sold legs cost {1 - take_of(slot, doc):.0%} of the credit (checked to 16:45 IST); " if take_of(slot, doc) else "") + ("otherwise leave it: it settles at 17:30 IST" if hold else "otherwise buy back at 16:45 IST")), ("Premium sign", _sign_line(entry_sign(doc)))])
    if r["status"] == "closed" and was != "closed":
        await event(f"{day.isoformat()} {slot}: closed ({r['exit']}). Net ${r.get('net', 0):+,.2f}", "good" if r.get("net", 0) > 0 else "warn", day)
        if doc.get("seen_live") and now_ts <= r["exit_ts"] + (3 * 3600 if r["exit"] == SETTLED else 1800):
            await alert(f"mtplan-exit-{key}", f"Market Plan closed: {r['exit']} {'+' if r.get('net', 0) >= 0 else '-'}${abs(r.get('net', 0)):,.2f}", [
                ("Trade", SLOTS[slot]["label"]), ("Sold", strikes), ("Exit", f"{r['exit']} at {_ist(r['exit_ts'])} IST"), ("Gross", f"${r.get('gross', 0):+,.2f}"),
                ("Wings", f"paid ${r.get('wing_cost_usd', 0):,.2f}, got back ${r.get('wing_value_usd', 0):,.2f}" if doc.get("wings") else "none"),
                ("Costs (slippage + fees)", f"${r.get('costs', 0):,.2f}"), ("Net", f"${r.get('net', 0):+,.2f}")])
    return doc


async def preview(day, slot, now_ts, docs, cfg):
    """The pre-entry signal: 5 minutes before an entry, the market type from the latest price. Alert when it already matches."""
    te = entry_ts(day, slot)
    if not (te - SIGNAL_AHEAD <= now_ts < te) or not cfg["enabled"] or not trades_on(day, slot) or day < FIRST_DAY:
        return None
    key = f"mtplan-signal-{day.isoformat()}-{slot}"
    if busy(docs, te) or await db.alerts_log.find_one({"_id": key}, {"_id": 1}):
        return None
    c1 = await _btc_1m(int(now_ts) // 60 * 60)
    chg, p1, _ = chg30(c1, int(now_ts) // 60 * 60)
    mt = market(chg)
    if mt != SLOTS[slot]["market"]:
        return None
    sig = await signal_legs(day, slot, p1, cfg)
    if sig["legs"]:
        strikes = " + ".join(f"{l['type'].lower()} {l['strike']:,.0f}" for l in sig["legs"] if l["side"] == "SELL")
    else:
        strikes = " + ".join(f"{'put' if t == 'P' else 'call'} near {p1 * (1 + off):,.0f}" for t, off in SLOTS[slot]["legs"])
    sg = _signal_sign(day, slot, mt, sig, p1, now_ts)
    sub = f"SIGNAL {_ist(te, '%H:%M')} IST: {mt} market, sell BTC {strikes}" + (f" · {sg['color'].upper()} premium (IV {sg['iv']:.1%})" if sg and sg.get("ok") else "")
    lines = [("Market type now", f"{mt} (BTC {chg:+.1%} over 30 days; final check at {_ist(te - 60, '%H:%M')} IST)"), ("Entry", f"{_ist(te)} IST")]
    for l in sig["legs"]:
        if l["side"] == "SELL":
            lines.append((f"SELL BTC {l['type']} {l['expiry']}", f"strike {l['strike']:,.0f} · premium about ${l['premium']:,.1f} (bid) · {l['lots']:,} lots · target {l['target']}"))
        else:
            lines.append((f"BUY wing BTC {l['type']} {l['expiry']}", f"strike {l['strike']:,.0f} · about ${l['premium']:,.1f} (ask) · {l['lots']:,} lots ({l['share']:.0%} of the sold lots) · {l['note']}"))
    lines += [("Premium sign", _sign_line(sg)), ("Target", sig["target_text"]), ("Stop", sig["stop_text"]), ("Exit", sig["exit_text"])]
    res = await alert(key, sub, lines)
    if res:
        await event(f"Signal: {sub}", "info", day)
        await db[STATE].update_one({"_id": f"sig-{day.isoformat()}-{slot}"}, {"$set": {"strikes": [l["strike"] for l in sig["legs"]], "at": iso(now_utc())}}, upsert=True)
    return res


async def final_check(day, slot, now_ts, docs, cfg):
    """One minute before the entry: if BTC moved enough to change a strike since the 5-minute signal, send the final strikes."""
    te = entry_ts(day, slot)
    if not (te - 60 <= now_ts < te) or not cfg["enabled"] or busy(docs, te):
        return None
    sent = await db[STATE].find_one({"_id": f"sig-{day.isoformat()}-{slot}"})
    if not sent or await db.alerts_log.find_one({"_id": f"mtplan-final-{day.isoformat()}-{slot}"}, {"_id": 1}):
        return None
    mn = await market_now()
    if not mn or mn.get("market") != SLOTS[slot]["market"]:
        return None
    sig = await signal_legs(day, slot, mn["btc"], cfg)
    now_k = [l["strike"] for l in sig["legs"]]
    if not now_k or now_k == sent.get("strikes"):
        return None
    lines = [("BTC now", f"${mn['btc']:,.0f}"), ("Entry", f"{_ist(te)} IST")] + [
        (f"{l['side']} {'wing ' if l['side'] == 'BUY' else ''}{opt_name(day, l['strike'], l['type'])}", f"about ${l['premium']:,.1f} · {l['lots']:,} lots") for l in sig["legs"]]
    return await alert(f"mtplan-final-{day.isoformat()}-{slot}", f"FINAL strikes changed for {_ist(te, '%H:%M')} IST: " + " + ".join(f"{l['side'].lower()} {l['strike']:,.0f} {l['type'].lower()}" for l in sig["legs"]), lines)


def _signal_sign(day, slot, mt, sig, price, now_ts):
    """The sign for a signal's legs: their live marks, BTC now, time left to the 17:30 expiry."""
    sold = [l for l in sig.get("legs") or [] if l["side"] == "SELL"]
    if not sold:
        return None
    return premium_sign(mt, [(l["strike"], l["type"][0]) for l in sold], [l["mark"] for l in sold], price, (expiry_ts(day) - now_ts) / YEAR_S, "now")


_CH = {}


async def _chain(day):
    """Delta's live option chain for one expiry, reused for 30 seconds (the page asks every 30 seconds)."""
    import optpicks as op
    import time
    hit = _CH.get(day)
    if hit and time.monotonic() - hit[0] < 8:
        return hit[1]
    ch = await op.chain(day)
    _CH.clear() if len(_CH) > 6 else None
    _CH[day] = (time.monotonic(), ch)
    return ch


def opt_name(day, k, typ):
    """Delta's option in words: BTC 10 Dec 26 · 46,000 PUT."""
    return f"BTC {day.day} {day.strftime('%b')} {day.strftime('%y')} · {k:,.0f} {'PUT' if str(typ).upper().startswith('P') else 'CALL'}"


def _exp_label(day):
    return f"{day.day} {day.strftime('%b')} {day.strftime('%y')}"


def _texts(slot, take_combined=None, take="slot", hold=HOLD):
    take = SLOTS[slot]["take"] if take == "slot" else take
    what = "BOTH sold legs" if len(SLOTS[slot]["legs"]) > 1 else "the sold put"
    if take:
        tgt = (f"buy back {what} as soon as {'together they cost' if len(SLOTS[slot]['legs']) > 1 else 'it costs'} ${take_combined:,.1f} per BTC or less "
               f"({1 - take:.0%} of the credit: {take:.0%} kept)" if take_combined is not None
               else f"buy back {what} as soon as they cost {1 - take:.0%} of the credit received or less ({take:.0%} kept)")
    else:
        tgt = "keep the premium: the put is worth about $0 at 16:45 if BTC stays above the strike (no early target in the rule)"
    if hold:
        return {"target_text": tgt, "stop_text": "none in the rule (tested stops lost money); the insurance wing limits the trade",
                "exit_text": "if the target is not hit by 16:45 IST, do nothing: no buy-back. Delta settles the sold option(s) and the wing at 17:30 IST by itself"}
    return {"target_text": tgt, "stop_text": "none in the rule (tested stops lost money); the insurance wing and the 16:45 IST exit limit the trade",
            "exit_text": "if the target is not hit, buy back at 16:45 IST on the expiry day, whatever the price; sell the wing at the same time (or let it expire if worth under $0.50)"}


async def signal_legs(day, slot, price, cfg, take="slot", hold=HOLD):
    """What to sell for this slot right now: the nearest listed strikes to the rule's targets, live mark / bid / ask, lots, target per leg."""
    try:
        ch = await _chain(day)
    except Exception as e:
        log.warning("mtplan chain: %s", e)
        ch = {}
    n = len(SLOTS[slot]["legs"])
    qty = size(cfg["capital"], cfg["leverage"], price, n)
    take = SLOTS[slot]["take"] if take == "slot" else take
    legs = []
    for typ, off in SLOTS[slot]["legs"]:
        tgt = price * (1 + off)
        c = sorted((abs(v["k"] - tgt), v["k"], s_) for s_, v in ch.items() if v.get("type") == typ and v.get("mark"))
        if not c or c[0][0] > 0.01 * price:
            return {"legs": [], "qty": qty, **_texts(slot, take=take, hold=hold)}
        sym = c[0][2]; v = ch[sym]
        prem = v.get("bid") or v.get("mark")
        legs.append({"side": "SELL", "type": "PUT" if typ == "P" else "CALL", "expiry": _exp_label(day), "symbol": sym, "strike": v["k"], "premium": round(prem, 1), "mark": round(v["mark"], 1),
                     "bid": v.get("bid"), "ask": v.get("ask"), "lots": int(round(qty / LOT)), "btc": qty,
                     "target": (f"${prem * (1 - take):,.1f}" if take else "$0 (expires)"), "target_px": round(prem * (1 - take), 1) if take else 0.0, "stop": None})
    comb = sum(l["premium"] for l in legs)
    wings = []
    for l in list(legs):
        typ = l["type"][0]
        opts = [(w_, s_, kk, wing_cost((ch.get(s_) or {}).get("mark"), price, {}, day)) for w_, s_, kk in wing_strikes({k_: v_ for k_, v_ in ch.items() if v_.get("mark")}, l["strike"], typ)]
        pk = pick_wing(opts, l["mark"] - slip(l["mark"]))
        wq = wing_lots(qty, pk["share"]) if pk else 0.0
        if pk and wq > 0:
            v = ch.get(pk["sym"]) or {}
            wings.append({"side": "BUY", "type": l["type"], "expiry": l["expiry"], "symbol": pk["sym"], "strike": pk["k"], "premium": round(v.get("ask") or v.get("mark"), 1), "mark": round(v.get("mark"), 1),
                          "bid": v.get("bid"), "ask": v.get("ask"), "lots": int(round(wq / LOT)), "btc": wq, "share": round(pk["share"], 3), "cost_pct": round(pk["cost_pct"], 3), "cut": pk["cut"],
                          "wing_for": l["strike"], "note": wing_text(pk, typ), "target": "sell with the target, or let it settle at 17:30" if hold else "sell back at 16:45 (or let it expire)", "stop": None})
    wcost = sum((w["mark"] + slip(w["mark"])) * w["btc"] for w in wings)
    return {"legs": legs + wings, "qty": qty, "credit_per_btc": round(comb, 1), "credit_usd": round(comb * qty, 2), "wing_cost_usd": round(wcost, 2),
            "wing_text": " · ".join(w["note"] for w in wings) if wings else "no wing listed with a price", **_texts(slot, comb * (1 - take) if take else None, take=take, hold=hold)}


async def close_reminder(day, slot, doc, now_ts):
    """Held trades: one message at 16:45 that the target was not reached and the trade now runs to the 17:30 settlement (no buy-back).
    Trades from before 22 Dec 2026: the old reminder 10 minutes before their 16:45 buy-back."""
    tc = close_ts(day)
    if hold_of(doc):
        if doc.get("legs") and doc.get("status") == "open" and doc.get("seen_live") and tc + 60 <= now_ts < tc + 900:
            strikes = " / ".join(f"{l[1]:,.0f} {l[2]}" for l in doc["legs"])
            await alert(f"mtplan-hold-{doc['_id']}", f"Market Plan: target not reached, hold {strikes} to 17:30 IST", [("Trade", SLOTS[slot]["label"]),
                        ("Action", "none: do not buy back. Delta settles it at 17:30 IST"), ("Margin", "stays blocked until 17:30, also while Option Picks enters at 17:06")])
        return
    if doc.get("status") == "open" and doc.get("seen_live") and tc - 600 <= now_ts < tc:
        strikes = " / ".join(f"{l[1]:,.0f} {l[2]}" for l in doc["legs"])
        wl = " / ".join(f"{w['k']:,.0f} {w['type']}" for w in doc.get("wings") or [])
        await alert(f"mtplan-close-{doc['_id']}", f"Market Plan: buy back {strikes} at 16:45 IST", [("Trade", SLOTS[slot]["label"]),
                    ("Action", "buy back all sold legs at 16:45 IST (paper closes on the 16:45 mark)"), ("Wing", f"sell {wl} at the same time (or let it expire if worth under $0.50)" if wl else "none")])


def days_now(now):
    n = now.astimezone(IST).date()
    return [n, n + timedelta(days=1)]


async def step(now=None):
    now = now or datetime.now(IST)
    now_ts = now.timestamp()
    cfg = await settings()
    out = []
    for day in days_now(now):
        if day < FIRST_DAY or day.weekday() == 5:
            continue
        docs = [d async for d in db[COLL].find({"expiry": day.isoformat()})]
        for slot in ORDER:
            if not trades_on(day, slot):
                continue
            try:
                await preview(day, slot, now_ts, docs, cfg)
                await final_check(day, slot, now_ts, docs, cfg)
            except Exception:
                log.exception("mtplan preview failed")
            doc = await slot_step(day, slot, now_ts, docs, cfg)
            docs = [d for d in docs if d["_id"] != doc["_id"]] + [doc]
            try:
                await close_reminder(day, slot, doc, now_ts)
            except Exception:
                log.exception("mtplan close reminder failed")
            out.append(doc)
    # a held trade whose settlement price was not there before midnight (or the server was down): finish it from Delta's history
    async for doc in db[COLL].find({"status": "open", "expiry": {"$lt": now.astimezone(IST).date().isoformat()}}):
        out.append(await slot_step(date.fromisoformat(doc["expiry"]), doc["slot"], now_ts, [doc], cfg))
    return out


async def loop():
    await asyncio.sleep(40)
    while True:
        try:
            await step()
        except Exception:
            log.exception("mtplan step failed")
        await asyncio.sleep(TICK)


# ---------------------------------------------------------------- the page
_MKT = {"at": 0, "v": None}


async def market_now():
    t = int(datetime.now(IST).timestamp()) // 60 * 60
    if _MKT["v"] and t - _MKT["at"] < 120:
        return _MKT["v"]
    try:
        c1 = await _btc_1m(t)
        chg, p1, p0 = chg30(c1, t)
        _MKT.update(at=t, v={"chg30": chg, "btc": p1, "btc_30d": p0, "market": market(chg), "at_ist": _ist(t, "%H:%M")})
    except Exception as e:
        log.warning("mtplan market now: %s", e)
    return _MKT["v"]


def _view(d):
    r = d.get("rule") or {}
    slot = d.get("slot")
    out = {"id": d["_id"], "expiry": d.get("expiry"), "slot": slot, "label": SLOTS.get(slot, {}).get("label"), "status": d.get("status") or "waiting", "why": d.get("why") or r.get("why"),
           "market": d.get("market"), "chg30": d.get("chg30"), "spot": d.get("spot"), "qty": d.get("qty"), "seen_live": d.get("seen_live"), "hold": hold_of(d) if d.get("legs") else None, "settling": bool(r.get("settling")),
           "entry_ist": _ist(entry_ts(date.fromisoformat(d["expiry"]), slot)) if d.get("expiry") and slot else None}
    if d.get("legs"):
        try:
            out["sign"] = entry_sign(d)
        except Exception:
            out["sign"] = None
        legs = []
        for i, l in enumerate(d["legs"]):
            me = (d.get("market_entry") or [None] * 3)[i] if d.get("market_entry") else None
            mx = (d.get("market_exit") or [None] * 3)[i] if d.get("market_exit") else None
            legs.append({"symbol": l[0], "strike": l[1], "type": l[2], "mark_entry": _r((r.get("marks") or [None] * 3)[i]), "fill": _r((r.get("fills") or [None] * 3)[i]),
                         "mark_now": _r((r.get("last_marks") or [None] * 3)[i]) if r.get("status") == "open" else None, "exit": _r((r.get("exits") or [None] * 3)[i]) if r.get("exits") else None,
                         "market_in": me and me["bid"], "market_out": mx and mx["ask"]})
        wl = []
        for j, w in enumerate(d.get("wings") or []):
            wm = (r.get("wing_marks") or [None] * 9)[j]
            wl.append({"symbol": w["sym"], "strike": w["k"], "type": w["type"], "qty": w["qty"], "share": round((w["qty"] / d["qty"]) if d.get("qty") else w.get("share", 0), 3), "cut": w.get("cut"),
                       "cost_pct": w.get("cost_pct"), "mark_entry": _r(wm), "paid": _r(wm + slip(wm)) if wm else None, "mark_now": _r((r.get("wing_now") or [None] * 9)[j]) if r.get("status") == "open" else None,
                       "mark_exit": _r((r.get("wing_exit") or [None] * 9)[j]) if r.get("wing_exit") else None})
        out.update(wings=wl, wing_notes=d.get("wing_notes") or [], wing_cost=r.get("wing_cost_usd"), wing_value=r.get("wing_value_usd"))
        out.update(legs=legs, credit=r.get("credit_usd"), credit_per_btc=_r(r.get("credit")), take_at_per_btc=_r(r.get("take_at")), cost_now_per_btc=_r(r.get("cost_now")),
                   pnl_now=r.get("pnl_now"), checked_ist=_ist(r["t_now"], "%H:%M") if r.get("t_now") else None, exit=r.get("exit"),
                   exit_ist=_ist(r["exit_ts"]) if r.get("exit_ts") else None, gross=r.get("gross"), costs=r.get("costs"), net=r.get("net"),
                   # per 1 BTC per leg, so the page can show the trade at any capital and leverage (owner, 14 Dec 2026)
                   nlegs=len(d["legs"]), gross_btc=_r(r.get("gross_btc"), 4), costs_btc=_r(r.get("costs_btc"), 4), net_btc=_r(r.get("net_btc"), 4),
                   pnl_now_btc=_r(r.get("pnl_now_btc"), 4), wing_cost_btc=_r(r.get("wing_cost"), 4), wing_value_btc=_r(r.get("wing_value"), 4))
        q = d.get("qty") or 0
        if d.get("market_entry") and q and r.get("credit"):
            cr = sum(m["bid"] for m in d["market_entry"])
            out["market_credit"] = round(cr * q, 2)
            if r.get("status") == "closed" and r.get("exit") == SETTLED:
                day = date.fromisoformat(d["expiry"])
                fees = sum(fee1(m["bid"], d["spot"], {"taker": l[3], "cap": l[4]}, day) + fee1(x, r["settle"], {"taker": l[3], "cap": l[4]}, day) for l, m, x in zip(d["legs"], d["market_entry"], r["exits"]))
                out["market_net_btc"] = round(cr - sum(r["exits"]) - fees, 4)
                out["market_net"] = round((cr - sum(r["exits"]) - fees) * q, 2)
            elif r.get("status") == "closed" and d.get("market_exit"):
                day = date.fromisoformat(d["expiry"])
                fees = sum(fee1(m["bid"], d["spot"], {"taker": l[3], "cap": l[4]}, day) + fee1(x["ask"], d["spot"], {"taker": l[3], "cap": l[4]}, day)
                           for l, m, x in zip(d["legs"], d["market_entry"], d["market_exit"]))
                out["market_net"] = round((cr - sum(x["ask"] for x in d["market_exit"]) - fees) * q, 2)
                out["market_net_btc"] = round(cr - sum(x["ask"] for x in d["market_exit"]) - fees, 4)
    return out


def _r(x, d=2):
    return round(x, d) if isinstance(x, (int, float)) else x


_BT = {"at": 0, "v": None}


def backtest_data(path=None):
    """The replayed backtest (tools/mtplan_replay.py -> mtplan_history.json), per 1 BTC per leg, for the page to size at any capital and
    leverage. Cached; re-read when the file changes."""
    import os
    path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), "mtplan_history.json")
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return None
    if _BT["v"] is None or _BT["at"] != mt:
        with open(path) as f:
            h = json.load(f)
        rows = []
        for t in h.get("trades", []):
            rows.append({"day": t["day"], "slot": t["slot"], "market": t.get("market"), "chg30": t.get("chg30"), "spot": t.get("spot"), "nlegs": len(t["legs"]),
                         "entry_ist": t.get("entry_ist"), "exit": t.get("exit"), "exit_ist": t.get("exit_ist"), "strikes": [l[1] for l in t["legs"]],
                         "marks": [l[3] for l in t["legs"]], "exits": [l[5] for l in t["legs"]], "credit": t.get("credit"), "fees": round(t.get("fees_in", 0) + t.get("fees_out", 0), 4),
                         "wings": [{"strike": w[1], "type": w[2], "share": w[3], "mark": w[4], "exit": w[5]} for w in t.get("wings", [])], "wing_cost": t.get("wing_cost"), "wing_value": t.get("wing_value"),
                         "gross_btc": t.get("gross_btc"), "costs_btc": t.get("costs_btc"), "net_btc": t.get("net_btc"), "sign": t.get("sign")})
        days = h.get("days", [])
        _BT["v"] = {"about": h.get("about"), "from": h.get("from"), "to": h.get("to"), "trades": rows, "no_trade": sum(1 for d in days if d.get("status") == "no trade"),
                    "skipped": [{"day": d["day"], "slot": d["slot"], "why": d.get("why")} for d in days if d.get("status") in ("skipped", "error")]}
        _BT["at"] = mt
    return _BT["v"]


def next_slots(now, n=4):
    """The next entry checks from now: [(day, slot, entry ts)]."""
    out = []
    d0 = now.astimezone(IST).date()
    for k in range(0, 9):
        day = d0 + timedelta(days=k)
        if day.weekday() == 5 or day < FIRST_DAY:
            continue
        for slot in ORDER:
            te = entry_ts(day, slot)
            if trades_on(day, slot) and te > now.timestamp():
                out.append((day, slot, te))
    out.sort(key=lambda x: x[2])
    return out[:n]


async def dashboard(light=False):
    """`light` (the home page): no signal / next-sign / ticket option-chain look-ups, only what is in the database."""
    now = datetime.now(IST)
    cfg = await settings()
    docs = [d async for d in db[COLL].find({}).sort("_id", -1).limit(1500)]
    today = [d for d in docs if d.get("expiry") in {x.isoformat() for x in days_now(now)}]
    open_ = [_view(d) for d in docs if d.get("status") == "open"]
    closed = sorted([d for d in docs if d.get("status") == "closed"], key=lambda d: (d["rule"].get("exit_ts", 0)))
    journal, cum, cum_m = [], 0.0, 0.0
    for d in closed:
        v = _view(d)
        cum += v.get("net") or 0.0
        cum_m += v.get("market_net") or 0.0
        journal.append({k: v.get(k) for k in ("id", "expiry", "slot", "label", "market", "chg30", "spot", "qty", "credit", "exit", "exit_ist", "gross", "costs", "net", "market_net", "seen_live", "entry_ist", "sign",
                                               "wings", "wing_cost", "wing_value", "nlegs", "credit_per_btc", "gross_btc", "costs_btc", "net_btc", "market_net_btc", "wing_cost_btc", "wing_value_btc")}
                       | {"strikes": [l["strike"] for l in v["legs"]], "legs": [{k: l.get(k) for k in ("strike", "type", "fill", "exit")} for l in v["legs"]], "cumulative": round(cum, 2)})
    nets = [j["net"] for j in journal if j["net"] is not None]
    by = {}
    for j in journal:
        b = by.setdefault(j["market"] or "?", {"trades": 0, "net": 0.0, "wins": 0})
        b["trades"] += 1; b["net"] = round(b["net"] + (j["net"] or 0), 2); b["wins"] += int((j["net"] or 0) > 0)
    nxt = next_slots(now)
    action = None
    if open_:
        d0 = next(d for d in docs if d.get("status") == "open"); r0 = d0["rule"]; day0 = date.fromisoformat(d0["expiry"]); sl0 = d0["slot"]
        legs = [{"side": "SELL", "type": "PUT" if l[2] == "P" else "CALL", "expiry": _exp_label(day0), "symbol": l[0], "strike": l[1], "premium": _r(r0["fills"][i]), "mark": _r(r0["marks"][i]),
                 "mark_now": _r((r0.get("last_marks") or r0["marks"])[i]), "lots": int(round((d0.get("qty") or 0) / LOT)), "btc": d0.get("qty"),
                 "target": (f"${r0['fills'][i] * (1 - take_of(sl0, d0)):,.1f}" if take_of(sl0, d0) else "$0 (expires)"), "stop": None} for i, l in enumerate(d0["legs"])]
        for j, w in enumerate(d0.get("wings") or []):
            wm = (r0.get("wing_marks") or [None] * 9)[j]; wn = (r0.get("wing_now") or [None] * 9)[j]
            legs.append({"side": "BUY", "type": "PUT" if w["type"] == "P" else "CALL", "expiry": _exp_label(day0), "symbol": w["sym"], "strike": w["k"], "premium": _r(wm + slip(wm)) if wm else None,
                         "mark": _r(wm), "mark_now": _r(wn), "lots": int(round(w["qty"] / LOT)), "btc": w["qty"], "share": round((w["qty"] / d0["qty"]) if d0.get("qty") else w.get("share", 0), 3),
                         "note": (d0.get("wing_notes") or [""] * 3)[w["leg"]], "target": "settles at 17:30, or sold with the target" if hold_of(d0) else "sell at 16:45 with the sold legs", "stop": None})
        action = {"kind": "open", "slot": sl0, "label": SLOTS[sl0]["label"], "entry_ist": _ist(entry_ts(day0, sl0)), "market": d0.get("market"), "chg30": d0.get("chg30"), "legs": legs,
                  "credit_per_btc": _r(r0.get("credit")), "credit_usd": r0.get("credit_usd"), "pnl_now": r0.get("pnl_now"), "cost_now_per_btc": _r(r0.get("cost_now")),
                  "wing_cost_usd": r0.get("wing_cost_usd"), "wing_text": " · ".join(d0.get("wing_notes") or []) or None,
                  "sign_entry": entry_sign(d0), "sign_now": None if light else await _live_sign(d0), **_texts(sl0, r0.get("take_at"), take=take_of(sl0, d0), hold=hold_of(d0))}
    elif nxt and cfg["enabled"] and not light:
        dN, sN, teN = nxt[0]
        if teN - SIGNAL_AHEAD <= now.timestamp() < teN + 300:
            mn = await market_now()
            if mn and mn.get("market") == SLOTS[sN]["market"]:
                sig = await signal_legs(dN, sN, mn["btc"], cfg)
                action = {"kind": "signal", "slot": sN, "label": SLOTS[sN]["label"], "entry_ist": _ist(teN), "check_ist": _ist(teN - 60, "%H:%M"), "market": mn["market"], "chg30": mn["chg30"],
                          "sign": _signal_sign(dN, sN, mn["market"], sig, mn["btc"], now.timestamp()), **sig}
    next_sign = None
    if nxt and not open_ and not light and nxt[0][2] - now.timestamp() <= 16 * 3600:
        dN, sN, teN = nxt[0]
        try:
            mn = await market_now()
            if mn and mn.get("btc"):
                sig = await signal_legs(dN, sN, mn["btc"], cfg)
                next_sign = {"slot": sN, "label": SLOTS[sN]["label"], "needs": SLOTS[sN]["market"], "entry_ist": _ist(teN), "expiry": _exp_label(dN), "market_now": mn.get("market"),
                             "legs": [{k: l.get(k) for k in ("side", "type", "strike", "mark", "bid", "ask", "expiry", "lots", "share", "note")} for l in sig["legs"]], "wing_text": sig.get("wing_text"),
                             "sign": _signal_sign(dN, sN, SLOTS[sN]["market"], sig, mn["btc"], now.timestamp())}
        except Exception as e:
            log.warning("mtplan next sign: %s", e)
    events = [{k: e.get(k) for k in ("at", "text", "level")} async for e in db[EVENTS].find({}).sort("at", -1).limit(40)]
    return {"name": NAME, "paper_only": True, "retired": RETIRED, "settings": cfg, "now_ist": now.strftime("%a %-d %b %H:%M"), "market_now": await market_now(), "action": action,
            "next": [{"expiry": d.isoformat(), "slot": s, "label": SLOTS[s]["label"], "needs": SLOTS[s]["market"], "entry_ist": _ist(te), "check_ist": _ist(te - 60, "%H:%M"),
                      "signal_ist": _ist(te - SIGNAL_AHEAD, "%H:%M"), "hours": round((te - now.timestamp()) / 3600, 2)} for d, s, te in nxt],
            "today": sorted([_view(d) for d in today], key=lambda v: entry_ts(date.fromisoformat(v["expiry"]), v["slot"])), "open": open_,
            "summary": {"trades": len(nets), "wins": sum(1 for x in nets if x > 0), "losses": sum(1 for x in nets if x <= 0), "net": round(sum(nets), 2),
                        "best": max(nets) if nets else None, "worst": min(nets) if nets else None, "market_net": round(cum_m, 2), "by_market": by},
            "journal": list(reversed(journal)), "events": events, "backtest": BACKTEST, "rules": RULES, "playbook": PLAYBOOK, "next_sign": next_sign, "bands": bands_table(),
            "ticket": None if light else await ticket(now, cfg, docs, nxt)}


def _target_text(slot, sold_px, take="slot"):
    take = SLOTS[slot]["take"] if take == "slot" else take
    if take:
        if not sold_px:
            return f"Buy back as soon as the sold option(s) cost {1 - take:.0%} of the premium or less ({take:.0%} kept), checked every 15 minutes to 16:45 IST"
        what = "both sold legs when together they cost" if len(sold_px) > 1 else "the sold put when it costs"
        return f"Buy back {what} ${(1 - take) * sum(sold_px):,.1f} or less ({1 - take:.0%} of the premium: {take:.0%} kept)"
    return "No early target: the put is worth about $0 at 16:45 if BTC stays above the strike, so you keep the premium"


async def ticket(now, cfg, docs, nxt):
    """The one card the page leads with: the open trade, the live signal (from 5 minutes before the entry, strikes final 1 minute before),
    or the next entry with a preview of its strikes. Lines: SELL / BUY wing, option name, price, lots, dollar amount."""
    now_ts = now.timestamp()
    mn = await market_now() or {}
    od = next((d for d in docs if d.get("status") == "open"), None)
    old_exit = "If the target is not hit, buy back the sold option(s) at 16:45 IST and sell the wing(s) at the same time"
    hold_exit = "If the target is not hit by 16:45 IST, do nothing: everything settles by itself at 17:30 IST"
    stop_text = "None. The insurance wing limits a crash"
    if od:
        r, day, slot, hold = od["rule"], date.fromisoformat(od["expiry"]), od["slot"], hold_of(od)
        end_ts, held_on = expiry_ts(day) if hold else close_ts(day), hold and now_ts >= close_ts(day)
        q = od.get("qty") or 0.0
        lines = [{"side": "SELL", "name": opt_name(day, l[1], l[2]), "symbol": l[0], "price": _r(r["fills"][i]), "now": _r((r.get("last_marks") or r["marks"])[i]), "lots": int(round(q / LOT)), "btc": q,
                  "amount": round(r["fills"][i] * q, 2), "share": None} for i, l in enumerate(od["legs"])]
        for j, w in enumerate(od.get("wings") or []):
            wm = (r.get("wing_marks") or [None] * 9)[j]
            paid = wm + slip(wm) if wm else None
            lines.append({"side": "BUY", "name": opt_name(day, w["k"], w["type"]), "symbol": w["sym"], "price": _r(paid), "now": _r((r.get("wing_now") or [None] * 9)[j]), "lots": int(round(w["qty"] / LOT)),
                          "btc": w["qty"], "amount": round(-(paid or 0) * w["qty"], 2), "share": round(w["qty"] / q, 3) if q else None})
        te = entry_ts(day, slot)
        return {"state": "open", "slot": slot, "label": SLOTS[slot]["label"], "needs": SLOTS[slot]["market"], "market_now": mn.get("market"), "chg30": od.get("chg30"), "btc": mn.get("btc"),
                "entry_ist": _ist(te), "expiry_label": f"{_ist(expiry_ts(day), '%a %-d %b')} 17:30 IST", "close_ist": _ist(end_ts), "seconds_to_close": round(end_ts - now_ts), "hold": hold, "held_on": held_on, "settling": bool(r.get("settling")),
                "last_check_ist": _ist(close_ts(day), "%H:%M"),
                "lines": lines, "credit_usd": r.get("credit_usd"), "wing_cost_usd": r.get("wing_cost_usd"), "pnl_now": r.get("pnl_now"), "pnl_now_btc": _r(r.get("pnl_now_btc"), 4), "qty": q, "nlegs": len(od["legs"]),
                "size_price": od.get("spot"),
                "target_text": "Not reached by 16:45: no more checks, the trade runs to the 17:30 settlement" if held_on else (f"Buy back {'both sold legs when together they cost' if len(od['legs']) > 1 else 'the sold put when it costs'} ${r['take_at']:,.1f} per BTC or less "
                                f"(now ${r.get('cost_now', 0):,.1f})" if r.get("take_at") else _target_text(slot, [], take=take_of(slot, od))),
                "exit_text": hold_exit if hold else old_exit, "stop_text": stop_text, "sign": entry_sign(od)}
    if not nxt:
        return {"state": "none"}
    pick = next(((d_, s_, t_) for d_, s_, t_ in nxt if SLOTS[s_]["market"] == mn.get("market") and t_ - now_ts <= 26 * 3600), nxt[0])
    day, slot, te = pick
    secs = te - now_ts
    matches = mn.get("market") == SLOTS[slot]["market"]
    state = "signal" if (matches and te - SIGNAL_AHEAD <= now_ts < te + 300 and cfg["enabled"]) else "next"
    lines, sign, tgt = [], None, _target_text(slot, [])
    price = mn.get("btc")
    if price and secs <= 26 * 3600:
        try:
            sig = await signal_legs(day, slot, price, cfg)
            for l in sig["legs"]:
                amt = (l["premium"] or 0) * l["btc"] * (1 if l["side"] == "SELL" else -1)
                lines.append({"side": l["side"], "name": opt_name(day, l["strike"], l["type"]), "symbol": l["symbol"], "price": l["premium"], "mark": l["mark"], "bid": l.get("bid"), "ask": l.get("ask"),
                              "lots": l["lots"], "btc": l["btc"], "amount": round(amt, 2), "share": l.get("share"), "note": l.get("note")})
            sign = _signal_sign(day, slot, SLOTS[slot]["market"], sig, price, now_ts)
            tgt = _target_text(slot, [l["premium"] for l in sig["legs"] if l["side"] == "SELL"])
        except Exception as e:
            log.warning("mtplan ticket: %s", e)
    note = ("Strikes follow BTC live" + (" · FINAL strikes (BTC one minute before the entry)" if now_ts >= te - 60 else f" · final at {_ist(te - 60, '%H:%M')} IST")) if state == "signal" else (
        f"The signal opens at {_ist(te - SIGNAL_AHEAD, '%H:%M')} IST if the market is still {SLOTS[slot]['market']}. Prices now are a preview: they move until then." if matches else
        f"This slot trades only in a {SLOTS[slot]['market']} market; the market is {mn.get('market') or '—'} now, so no trade is expected unless it changes by {_ist(te - 60, '%H:%M')} IST.")
    return {"state": state, "slot": slot, "label": SLOTS[slot]["label"], "needs": SLOTS[slot]["market"], "market_now": mn.get("market"), "chg30": mn.get("chg30"), "btc": price, "matches": matches,
            "entry_ist": _ist(te), "signal_ist": _ist(te - SIGNAL_AHEAD, "%H:%M"), "final_ist": _ist(te - 60, "%H:%M"), "seconds_left": round(secs), "final": now_ts >= te - 60,
            "expiry_label": f"{_ist(expiry_ts(day), '%a %-d %b')} 17:30 IST", "lines": lines, "nlegs": len(SLOTS[slot]["legs"]), "size_price": price,
            "target_text": tgt, "exit_text": hold_exit if HOLD else old_exit, "hold": HOLD, "stop_text": stop_text, "sign": sign, "note": note}


def bands_table():
    out = []
    for mt in ("Up", "Range", "Down"):
        cheap, rich = BANDS[mt]
        for b, rng in (("Cheap", f"below {cheap:.1%}"), ("Middle", f"{cheap:.1%} to {rich:.1%}"), ("Rich", f"above {rich:.1%}")):
            n_, win, net, worst, losses = BAND_BT[(mt, b)]
            out.append({"market": mt, "band": b, "iv": rng, "color": "red" if (mt, b) in RED else "green", "trades": n_, "win": win, "net": net, "worst": worst, "losses": losses})
    return {"rows": out, "size": BT_SIZE, "red_when": RED_WHEN}


async def _live_sign(d, ch=None, price=None):
    """The sign of an open trade's legs now: Delta's live marks, BTC now, time left to the expiry."""
    try:
        day = date.fromisoformat(d["expiry"])
        if ch is None:
            ch = await _chain(day)
        if price is None:
            mn = await market_now()
            price = mn and mn.get("btc")
        marks = [(ch.get(l[0]) or {}).get("mark") for l in d["legs"]]
        return premium_sign(d.get("market"), [(l[1], l[2]) for l in d["legs"]], marks, price, (expiry_ts(day) - datetime.now(IST).timestamp()) / YEAR_S, "now")
    except Exception as e:
        log.warning("mtplan live sign: %s", e)
        return None


async def open_trade_view():
    """For the Lot Calculator's "My open trade" view: the plan's open paper trade with live prices, its result now, and the predicted result
    at the 17:30 settlement for each BTC price (a trade from before 22 Dec 2026: at its 16:45 buy-back). Last closed trade when none is open."""
    import optpicks as op
    docs = [d async for d in db[COLL].find({"status": {"$in": ["open", "closed"]}}).sort("_id", -1).limit(30)]
    open_d = next((d for d in docs if d.get("status") == "open"), None)
    closed = sorted([d for d in docs if d.get("status") == "closed"], key=lambda d: d["rule"].get("exit_ts", 0))
    last = _view(closed[-1]) if closed else None
    if not open_d:
        return {"active": False, "last": last}
    r, day, slot = open_d["rule"], date.fromisoformat(open_d["expiry"]), open_d["slot"]
    q = open_d.get("qty") or 0.0
    cap = (open_d.get("settings") or {}).get("capital") or DEFAULTS["capital"]
    legs = [(l[0], l[1], l[2], {"taker": l[3], "cap": l[4]}) for l in open_d["legs"]]
    spot0 = open_d["spot"]
    t = (await op._json("/v2/tickers/BTCUSD")).get("result") or {}
    price = float(t.get("close") or t.get("mark_price") or spot0)
    try:
        ch = await _chain(day)
    except Exception:
        ch = {}
    credit, fees_in = r["credit"], r["fees_in"]
    rows, marks_now, asks = [], [], []
    for i, (sym, k, typ, pr) in enumerate(legs):
        c = ch.get(sym) or {}
        m = c.get("mark") if c.get("mark") is not None else (r.get("last_marks") or r["marks"])[i]
        marks_now.append(m); asks.append(c.get("ask"))
        rows.append({"side": "SELL", "symbol": sym, "type": "PUT" if typ == "P" else "CALL", "strike": k, "expiry": _exp_label(day), "sold_at": _r(r["fills"][i]), "mark_entry": _r(r["marks"][i]),
                     "mark_now": _r(m), "bid_now": c.get("bid"), "ask_now": c.get("ask"), "lots": int(round(q / LOT)), "btc": q,
                     "pnl_now": round((r["fills"][i] - m - fee1(r["marks"][i], spot0, pr, day) - fee1(m, spot0, pr, day)) * q, 2)})
    wings = open_d.get("wings") or []
    wm0 = list(r.get("wing_marks") or [None] * len(wings))
    wsh = [((w["qty"] / q) if q else 0.0) if wm0[j] is not None else 0.0 for j, w in enumerate(wings)]
    wcost = r.get("wing_cost") or 0.0
    wnow = []
    for j, w in enumerate(wings):
        c = ch.get(w["sym"]) or {}
        m = c.get("mark") if c.get("mark") is not None else ((r.get("wing_now") or wm0)[j] or 0.0)
        wnow.append(m)
        paid = (wm0[j] + slip(wm0[j])) if wm0[j] else None
        rows.append({"side": "BUY", "symbol": w["sym"], "type": "PUT" if w["type"] == "P" else "CALL", "strike": w["k"], "expiry": _exp_label(day), "sold_at": _r(paid), "mark_entry": _r(wm0[j]),
                     "mark_now": _r(m), "bid_now": c.get("bid"), "ask_now": c.get("ask"), "lots": int(round(w["qty"] / LOT)), "btc": w["qty"], "share": round(wsh[j], 3),
                     "pnl_now": round((m - paid - fee1(wm0[j], spot0, w, day) - fee1(m, spot0, w, day)) * w["qty"], 2) if paid else None})

    def wpart(vals):
        return sum(s_ * (max(v - slip(v), 0.0) - fee1(v, spot0, w, day)) for w, v, s_ in zip(wings, vals, wsh) if s_ > 0 and v >= 0.5) - wcost

    def result(costs, wvals=None):
        wv = wpart(wvals if wvals is not None else [0.0] * len(wings)) if wings else 0.0
        return round((credit - sum(x + slip(x) for x in costs) - fees_in - sum(fee1(x, spot0, pr, day) for x, (_, _, _, pr) in zip(costs, legs)) + wv) * q, 2)
    pnl_marks = result(marks_now, wnow)
    pnl_market = result([a - slip(a) for a in asks], wnow) if all(a for a in asks) else None        # bought at the ask, no extra slippage
    take, hold = take_of(slot, open_d), hold_of(open_d)

    def settled(sx):
        """Held to 17:30: every leg and wing pays its value at the settlement price, with Delta's settlement fee and no slippage."""
        iv, wv = intrinsic(sx), wing_intrinsic(sx)
        w_ = sum(s_ * (v - fee1(v, sx, w, day)) for w, v, s_ in zip(wings, wv, wsh) if s_ > 0)
        return round((credit - sum(iv) - fees_in - sum(fee1(x, sx, pr, day) for x, (_, _, _, pr) in zip(iv, legs)) - wcost + w_) * q, 2)
    target_pnl = result([r["take_at"] / len(legs)] * len(legs)) if take else result([0.0] * len(legs))

    def intrinsic(sx):
        return [max(k - sx, 0.0) if typ == "P" else max(sx - k, 0.0) for _, k, typ, _ in legs]

    def wing_intrinsic(sx):
        return [max(w["k"] - sx, 0.0) if w["type"] == "P" else max(sx - w["k"], 0.0) for w in wings]

    def at(sx):
        return settled(sx) if hold else result(intrinsic(sx), wing_intrinsic(sx))
    lo, hi = (-0.10, 0.10) if len(legs) == 2 else (-0.10, 0.04)
    curve = []
    k0 = legs[0][1]
    for j in range(0, 81):
        sx = price * (1 + lo + (hi - lo) * j / 80)
        v = at(sx); iv = intrinsic(sx)
        what = "Both legs worth $0: keep the credit" if sum(iv) == 0 else ("Put in the money" if iv[0] > 0 else "Call in the money")
        pt = {"btc": round(sx, 2), "move": round(sx / k0 - 1, 6), "pnl": v, "pct": round(v / cap, 5), "what": what, "sl": False, "cost": round(sum(iv), 2)}
        curve.append(pt)
    g = credit - fees_in
    be = [round(legs[0][1] - g, 2)] + ([round(legs[1][1] + g, 2)] if len(legs) == 2 else [])
    now_v = at(price)
    tc = expiry_ts(day) if hold else close_ts(day)
    return {"active": True, "id": open_d["_id"], "slot": slot, "label": SLOTS[slot]["label"], "market": open_d.get("market"), "chg30": open_d.get("chg30"), "expiry_label": _exp_label(day) + " 17:30 IST", "expiry": day.isoformat(), "close_ts": tc,
            "entry_ist": _ist(entry_ts(day, slot)), "close_ist": _ist(tc), "hours_left": round((tc - datetime.now(IST).timestamp()) / 3600, 2), "capital": cap, "qty": q, "lots": int(round(q / LOT)),
            "spot_entry": spot0, "price": price, "strike": k0, "breakeven": be, "legs": rows, "credit_usd": round(credit * q, 2), "credit_per_btc": _r(credit),
            "take_at_per_btc": _r(r.get("take_at")), "cost_now_per_btc": _r(sum(marks_now)), "pnl_marks": pnl_marks, "pnl_market": pnl_market, "pnl_rule": r.get("pnl_now"),
            "target_pnl": target_pnl, "hold": hold, "exit_word": "17:30 settlement" if hold else "16:45 buy-back", "max_profit": at(legs[0][1]) if hold else result([0.0] * len(legs)), "curve": curve, "now": {"pnl": now_v, "pct": round(now_v / cap, 5), "what": f"if BTC is here at {'17:30' if hold else '16:45'}"},
            **{k: v for k, v in _texts(slot, r.get("take_at"), take=take, hold=hold).items()}, "last": last,
            "wings": [{"strike": w["k"], "type": w["type"], "qty": w["qty"], "share": round(sh_, 3)} for w, sh_ in zip(wings, wsh)], "wing_cost_usd": r.get("wing_cost_usd"),
            "wing_text": " · ".join(open_d.get("wing_notes") or []) or None,
            "sign_entry": entry_sign(open_d), "sign_now": await _live_sign(open_d, ch, price)}


RULES = [
    "Market type, one minute before each entry: BTC's 30-day change on Delta's BTCUSD perpetual (the 1-minute close at the entry against the same minute 30 days earlier). Up = above +5%, Down = below -5%, Range = in between.",
    "DOWN market, checked 23:29 IST the evening before (expiries Sunday to Friday): at 23:30 sell the BTC put nearest 4% below and the call nearest 4% above, next day's 17:30 IST expiry, half the money on each leg.",
    "UP market, checked 10:29 IST (Sunday to Friday): at 10:30 sell the BTC put nearest 2% below, today's 17:30 IST expiry.",
    "RANGE market, checked 12:29 IST (Monday to Friday): at 12:30 sell the BTC put nearest 1% below, today's expiry.",
    "TARGET on every slot (owner, 19 Dec 2026): buy back as soon as the sold option(s) cost 20% of the credit or less, so 80% of the credit is kept (checked on every 15-minute mark). "
    "The last check is at 16:45 IST. No stop.",
    "HOLD TO 17:30 (owner, 22 Dec 2026): a trade that has not reached the target by 16:45 is not bought back. It settles at 17:30 IST at Delta's settlement price, the wings too. "
    "In the backtest 78 of 774 trades were held on: 55 expired worthless and 23 settled in the money. $7,643 against $6,705 with the old 16:45 buy-back ($4,000 at 10x), worst trade -$565 against -$669.",
    "MARGIN: a held trade keeps its margin blocked until 17:30, so on those days it is open together with Option Picks (17:06 to 17:30). Keep free money for both, or skip Option Picks that day.",
    "One trade at a time: a slot is skipped while an earlier trade is still open. Never on Saturday: nothing open Friday 17:30 - Saturday 17:30 IST.",
    "Strikes: the nearest strike listed at the entry (ties to the lower one), at most 1% of the BTC price away, otherwise no trade.",
    "Size: capital x leverage / (sold legs x BTC price), rounded down to 0.001 BTC per leg. Defaults $4,000 at 10x. An open trade keeps its size.",
    "Paper prices: Delta's 15-minute mark candles; sold at the mark less 1% (at least $0.10), bought back at the mark plus 1%; settled legs at their value, no slippage. Delta's option fees with 18% GST on entry and on exit or settlement.",
    "Market view: the live best bid when the bot saw the entry and the best ask at the target (or the settlement price), to check whether the rule's prices could be traded.",
    "Signals: 5 minutes before an entry whose market type already matches (a second alert 1 minute before if BTC moved the strikes), at the entry, at 16:45 when the trade is held on, and at the exit: email (by the site's alert switches) and push to admin devices.",
    "Premium sign (a sign only, no trade is skipped): the premium's implied volatility to the 17:30 IST expiry, from the premium, the BTC price, the strike and the hours left. "
    "Up: RED when IV is above 45.4%. Range: RED when IV is 30.3% or above. Down strangle (one IV for both legs): RED when IV is below 48.2%. Otherwise GREEN. "
    "Bands are the lowest, middle and highest third of each market's trades on Delta India 2024-25. Shown before the entry (signal) and after it (at the entry, fixed, and now).",
    "INSURANCE WING (owner, 9 Dec 2026): at the entry, for each sold option look at the listed strikes about 1%, 2%, 3% and 5% further out, same expiry. "
    "Buy the NEAREST one that costs at most 10% of the premium received (mark + slippage + fee + GST) with the same lots. If none is that cheap, buy the nearest one "
    "anyway with its lots cut so it costs exactly 10% of the premium. Sell it back when the target is hit (let it expire if worth under $0.50); otherwise it settles at 17:30 with the sold legs.",
    "Paper only: no keys, no orders.",
]

PLAYBOOK = [
    {"when": "Every day", "do": "Open this page 5 minutes before each entry (10:25 for up, 12:25 for range, 23:25 for down). If the market type matches, the green SIGNAL ticket shows what to sell and which wing to buy, with lots. At 1 minute before (10:29, 12:29, 23:29) the strikes are FINAL: use those.",
     "dont": "Do not trade a slot whose market type does not match, and do not open a second trade while one is open."},
    {"when": "At the entry (10:30 up · 12:30 range · 23:30 down)", "do": "1) SELL the option(s) on the ticket, the lots shown. 2) Right after, BUY the wing on the ticket: its strike and its lots "
     "(all the lots when it costs 10% of the premium or less, otherwise only the share shown).", "dont": "Do not buy a nearer, more expensive wing or more wing lots than shown: that is what costs the profit. Do not skip the sold leg because the sign is red."},
    {"when": "While it is open", "do": "Nothing, unless the target is reached: buy the sold option(s) back as soon as they cost 20% of the credit (shown on the ticket; 80% kept), and sell the wing(s) at the same time.",
     "dont": "No stop loss: do not buy back early because the price jumps (stops lost money in every test). Do not add lots on a red sign."},
    {"when": "16:45 to 17:30 IST on the expiry day", "do": "If the target was not reached at the 16:45 check: do nothing. Delta settles the sold option(s) and the wing(s) by itself at 17:30.",
     "dont": "Do not buy back at 16:45: 55 of the 78 trades held on in the backtest expired worthless 45 minutes later. Do not use the blocked margin for Option Picks at 17:06."},
    {"when": "Money", "do": "Keep at least the worst backtest day free in cash (about $2,260 at $16,000 x 10x). Size = capital x leverage / (sold legs x BTC price).",
     "dont": "Do not compound or raise the leverage until several months of paper results match the backtest."},
]
