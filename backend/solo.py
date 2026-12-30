"""One Trade Plan: one trade at a time, chosen by the clock and the market type (owner, 23 Dec 2026). Paper trading, admin only.
First named "Solo Plan"; the owner renamed it the same day. Only the name changed: the file, the address (/solo-plan), the collections and
every rule below are as they were.

Which trade (India time; market type = BTC's change over the last 30 days at that minute: above +5% Up, below -5% Down, otherwise Range):
  23:30 the evening before an expiry    Range -> Night Strangle     Down -> Down Strangle      Up -> no trade
  09:30 on the expiry day               Up -> Day Put: Up           Range -> wait for 12:30    Down -> no trade
  12:30 on the expiry day               Range -> Day Put: Range     Up or Down -> no trade
The seat: only one trade is open at a time. A trade that is open keeps the seat until it closes; a check that finds the seat taken makes
no trade (nothing is delayed or queued). Never a Saturday expiry (that one belongs to the Saturday Fly).

The four trades:
  Night Strangle   the Market Plan's 23:30 strangle on a Range night: sell the put 4% below and the call 4% above, insurance wing by the Plan's
                   rule, buy back at 50% of the credit, otherwise at 16:45. The Plan's own rule code (mtplan.py: choose, pick_wing, run).
  Down Strangle    the same strangle on a Down night, as the Market Plan trades it: 80% target (checked to 16:45), otherwise bought back at
                   16:55 (owner, 29 Dec 2026: "One trade plan must be close before 16:57"; 17:04 before). So the plan never holds the money when Option
                   Picks buys its protection at 17:02. Tested at 16:45, 16:50, 16:55, 16:56 and 17:04: the plan earns the same ($11,748 to $11,773).
  Day Put: Up      sell the put nearest 0.5% below BTC's price (owner, 29 Dec 2026, "more secure"; at BTC's price before that), buy the put nearest 3% of BTC's price lower on ALL the lots, buy back at 16:45. Not sold
                   when BTC is more than 2% below its price 24 hours earlier. No target, no stop: the wing is the limit.
  Day Put: Range   sell the put nearest 1% below BTC's price, buy the put nearest 2% of BTC's price lower on ALL the lots (owner, 30 Dec 2026, "Safer 2"; 0.5% and 3%
                   before that). The most it can lose fell from 34% to 22% of the capital, for about $230 less in 33 months.
Sizes: BTC per sold leg = capital x that trade's leverage / sold legs / BTC price, rounded down to 0.001 BTC. Safer 2 (owner, 30 Dec 2026): Day Put: Up 8x, Day Put: Range 10x,
the two strangles 5x, because a big move at night can cost a strangle more than its wings cover. The page has ONE leverage (10x = Safer 2); every trade takes its share of
it (SHARES), so the balance between the trades stays the tested one at any size. Before that day: 10x on all four.

Backtest (solo_history.json): Delta Exchange India at real traded prices, 1 Apr 2024 - 28 Dec 2026, 977 trades, the Excel "One Trade Plan - Safer 2
report". tests/test_solo.py pins the figures quoted below to the file. (29 Dec 2026: 981 trades at 10x each, the Range put 0.5% below BTC.)

Paper only: no keys, no orders; reads Delta Exchange India's public API. Its trades are its own (collection solo_trades). The Market Plan's
and Night Strangle's own paper bots were stopped and their pages taken off the menu on 23 Dec 2026 (owner); this plan still runs on the
Market Plan's rule code (mtplan.py), which is not changed by that."""
import asyncio
import json
import logging
import math
import os
from datetime import date, datetime, timedelta

from core import db, iso, now_utc
import mtplan as mp
from mtplan import (IST, STEP, LOT, expiry_ts, entry_ts, close_ts, trades_on, market, chg30, entry_mark, choose, candidates, size, run, slip, wing_strikes, wing_cost,
                    pick_wing, wing_lots, wing_text, late_marks, opt_name, _exp_label, _ist, _r, _btc_1m, _products, _marks, _quotes)

log = logging.getLogger("solo")
SOLO = "One Trade Plan"                        # the name shown on the site (owner, 23 Dec 2026; first "Solo Plan")
NAME = "One Trade Plan · chosen by the clock and the market type · paper"
LINK = "/solo-plan"
COLL, EVENTS, STATE = "solo_trades", "solo_events", "solo_state"
SHARES = {"lev_up": 0.8, "lev_range": 1.0, "lev_night": 0.5, "lev_down": 0.5}      # Safer 2 (owner, 30 Dec 2026): each trade's part of the page's one leverage, so 10x = 8x / 10x / 5x / 5x
LEV_KEYS = tuple(SHARES)
SIZE_V = 2                                     # 30 Dec 2026: a leverage saved before Safer 2 is not used any more (it stood for all four trades); the saved capital stays


def with_levs(cfg):
    """The settings with the leverage of each trade worked out from the page's one leverage."""
    return {**cfg, **{k: round(cfg["leverage"] * v, 4) for k, v in SHARES.items()}}


def levs_text(cfg):
    """The leverages in a few words: Day Put Up / Day Put Range / the two strangles."""
    return f"{cfg['lev_up']:g}x / {cfg['lev_range']:g}x / {cfg['lev_night']:g}x"


DEFAULTS = with_levs({"enabled": True, "capital": 4000.0, "leverage": 10.0})
FIRST_DAY = date(2026, 12, 24)                 # first expiry traded (Thursday): its night check is Wednesday 23 Dec 23:30 IST
FALL = -0.02                                   # Day Put: Up is not sold when BTC is more than 2% below its price 24 hours earlier
NEAR = 0.006                                   # Day Put: the sold strike must be within 0.6% of BTC's price of its level, else no trade
WINGS = {"day_up": 0.03, "day_range": 0.02}    # Day Put: the bought put is the listed strike nearest 3% (Up) or 2% (Range, Safer 2) of BTC's price below the sold strike ...
WING_MIN = 0.004                               # ... and at least 0.4% of BTC's price below it
MAX_LOTS = 5000                                # the study's lot limit per sold leg; it only matters for the compounded backtest figure
TICK = 30

# The two Day Put entries, added to the Plan's slot table so its rule code (entry time, strike choice, run) serves them. The Plan only walks
# its own ORDER ("down", "up", "range"), so it never sees these two; its three slots are not touched (tests/test_solo.py).
mp.SLOTS.setdefault("solo_up", {"h": 8, "legs": (("P", -0.005),), "take": None, "market": "Up", "weekdays": (0, 1, 2, 3, 4, 6), "label": "Day Put: Up", "entry": "09:30 IST"})
mp.SLOTS.setdefault("solo_range", {"h": 5, "legs": (("P", -0.01),), "take": None, "market": "Range", "weekdays": (0, 1, 2, 3, 4, 6), "label": "Day Put: Range", "entry": "12:30 IST"})

LATE = 2100                                    # 16:55 IST = expiry - 35 minutes: the Down Strangle's last buy-back, and so the last close of the whole plan (owner, 29 Dec 2026: closed before 16:57; 17:04 before)
LAST, LATE_EXIT = "16:55", "Close 16:55"


def late_ts(day):
    return expiry_ts(day) - LATE


CHECKS = {"night": {"slot": "down", "time": "23:30", "label": "23:30 check", "when": "the evening before"},
          "up": {"slot": "solo_up", "time": "09:30", "label": "09:30 check", "when": "on the expiry day"},
          "range": {"slot": "solo_range", "time": "12:30", "label": "12:30 check", "when": "on the expiry day"}}
ORDER = ("night", "up", "range")               # in time order within one expiry
TABLE = {"night": {"Up": None, "Range": "night", "Down": "down"}, "up": {"Up": "day_up", "Range": None, "Down": None}, "range": {"Up": None, "Range": "day_range", "Down": None}}
NO_TRADE = {("night", "Up"): "Up market: no night trade. The 09:30 check can sell the Day Put", ("up", "Range"): "Range market: no trade at 09:30. The 12:30 check can sell the Day Put",
            ("up", "Down"): "Down market: no day trade", ("range", "Up"): "Up market: no trade at 12:30. The Up trade is only sold at 09:30", ("range", "Down"): "Down market: no day trade"}
CELL = {("night", "Up"): "No trade", ("up", "Range"): "Wait for 12:30", ("up", "Down"): "No trade", ("range", "Up"): "No trade", ("range", "Down"): "No trade"}
KINDS = {
    "night": {"name": "Night Strangle", "check": "night", "market": "Range", "lev": "lev_night", "take": 0.5, "hold": False, "close": "16:45", "nlegs": 2, "when": "23:30, Range market",
              "sell": "Sell the put nearest 4% below BTC and the call nearest 4% above, for the next day's 17:30 expiry. Half the money on each.",
              "wing": "Buy the insurance wing for each side: the nearest strike 1, 2, 3 or 5% further out that costs at most 10% of that side's premium. If none is that cheap, the nearest one on fewer lots, so it costs 10%.",
              "exit": "Buy both sold options back when together they cost 50% of the credit (checked every 15 minutes). Not reached: buy back at 16:45.",
              "stop": "No stop. The wings often cover only part of the lots, so a very big move can lose more.",
              "steps": ["Buy the insurance wing right after selling", "Buy back when the sold side costs 50% of the credit", "Not reached: buy back at 16:45 the next day"]},
    "down": {"name": "Down Strangle", "check": "night", "market": "Down", "lev": "lev_down", "take": 0.8, "hold": False, "close": LAST, "nlegs": 2, "when": "23:30, Down market",
             "sell": "Sell the put nearest 4% below BTC and the call nearest 4% above, for the next day's 17:30 expiry. Half the money on each.",
             "wing": "Buy the insurance wing for each side: the nearest strike 1, 2, 3 or 5% further out that costs at most 10% of that side's premium. If none is that cheap, the nearest one on fewer lots, so it costs 10%.",
             "exit": "Buy both sold options back when together they cost 20% of the credit (80% kept), checked every 15 minutes to 16:45. Not reached: buy both back at 16:55 and sell the wings. The money is then free for Option Picks at 17:02.",
             "stop": "No stop. The wings often cover only part of the lots, so a very big move can lose more.",
             "steps": ["Buy the insurance wing right after selling", "Buy back when the sold side costs 20% of the credit (checked every 15 minutes to 16:45)", "Not reached: buy both back at 16:55 and sell the wings. The money is then free for Option Picks at 17:02"]},
    "day_up": {"name": "Day Put: Up", "check": "up", "market": "Up", "lev": "lev_up", "take": None, "hold": False, "close": "16:45", "nlegs": 1, "when": "09:30, Up market",
               "sell": "Sell the put whose strike is nearest 0.5% below BTC's price, today's 17:30 expiry. Not sold when BTC is more than 2% below its price 24 hours earlier.",
               "wing": "Buy the put nearest 3% lower on ALL the lots, at the same moment. The Day Put is never sold without it.",
               "exit": "Buy the sold put back at 16:45, whatever it costs, and sell the wing. No early target.",
               "stop": "No stop. The wing on every lot is the limit: the most it can lose is the gap between the two strikes less the credit.",
               "steps": ["Buy the put about 3% lower on all the lots at the same moment", "No target and no stop: the wing is the limit", "16:45: buy back the sold put and sell the wing"]},
    "day_range": {"name": "Day Put: Range", "check": "range", "market": "Range", "lev": "lev_range", "take": None, "hold": False, "close": "16:45", "nlegs": 1, "when": "12:30, Range market",
                  "sell": "Sell the put whose strike is nearest 1% below BTC's price, today's 17:30 expiry.",
                  "wing": "Buy the put nearest 2% lower on ALL the lots, at the same moment. The Day Put is never sold without it.",
                  "exit": "Buy the sold put back at 16:45, whatever it costs, and sell the wing. No early target.",
                  "stop": "No stop. The wing on every lot is the limit: the most it can lose is the gap between the two strikes less the credit.",
                  "steps": ["Buy the put about 2% lower on all the lots at the same moment", "No target and no stop: the wing is the limit", "16:45: buy back the sold put and sell the wing"]},
}
for _k, _v in KINDS.items():
    _v["slot"] = CHECKS[_v["check"]]["slot"]
# the same rules in a few words, for the table on the page
SHORT = {"night": {"sell": "Put 4% below BTC and call 4% above, next day's 17:30 expiry", "wing": "A cheap put and call further out: at most 10% of the premium"},
         "down": {"sell": "Put 4% below BTC and call 4% above, next day's 17:30 expiry", "wing": "A cheap put and call further out: at most 10% of the premium"},
         "day_up": {"sell": "Put 0.5% below BTC, today's 17:30 expiry. Skip it if BTC fell more than 2% in 24 hours", "wing": "Put 3% lower, on all the lots, at the same moment"},
         "day_range": {"sell": "Put 1% below BTC, today's 17:30 expiry", "wing": "Put 2% lower, on all the lots, at the same moment"}}
TITLE = {"night": "Sell the put 4% below and the call 4% above", "down": "Sell the put 4% below and the call 4% above", "day_up": "Sell the put 0.5% below BTC, buy the put 3% lower",
         "day_range": "Sell the put 1% below BTC, buy the put 2% lower"}

# The backtest at $4,000 and the page's 10x (8x / 10x / 5x / 5x): tests/test_solo.py recomputes every figure from solo_history.json with the site's own size rule. The prices are
# Delta's real traded prices (real_share = the entries at which every sold option had a real trade within 10 minutes; the rest at Delta's mark price, 3% worse).
BACKTEST = {"period": "Delta India 1 Apr 2024 - 28 Dec 2026", "capital": 4000, "leverage": 10, "lev_up": 8, "lev_range": 10, "lev_night": 5, "lev_down": 5, "trades": 977, "wins": 899, "losses": 78, "win_rate": 0.92,
            "net_fixed": 8013.75, "per_year": 0.729, "years": {"2024": 3257.08, "2025": 2577.92, "2026": 2178.74}, "max_dd": 566.89, "max_dd_pct": 0.142, "worst": -547.17,
            "worst_day": "2024-12-26", "per_month": 242.84, "months": 33, "months_in_profit": 30, "end_compounded": 27141.14, "max_lots": MAX_LOTS, "skipped_seat": 22, "skipped_fall": 27,
            "real_net": 8013.75, "real_share": 0.79,
            "by_kind": {"day_up": {"trades": 250, "win": 0.844, "net": 4445.99, "worst": -498.72}, "day_range": {"trades": 284, "win": 0.926, "net": 1604.71, "worst": -547.17},
                        "night": {"trades": 207, "win": 0.986, "net": 568.21, "worst": -5.44}, "down": {"trades": 236, "win": 0.936, "net": 1394.84, "worst": -270.29}},
            "note": "A backtest: it shows what the rules did, not what they will do. The version (Safer 2) was chosen by the owner on 30 Dec 2026 after all three years had been seen, "
                    "so no year here is a clean unseen test. On 182 of the 443 strangle nights Delta listed no option further out for one side, so that side had no protection."}
# Crash test: the average loss of the backtest's trades, as a share of the capital at 1x, if BTC ends this far from the entry price (the worse
# side for a strangle), from each trade's own strikes and wings, entry fees in. Times the trade's leverage = the share of the capital lost. Negative = still a profit.
STRESS = {"day_up": {0.03: 0.02284, 0.05: 0.02723, 0.08: 0.02723, 0.10: 0.02723}, "day_range": {0.03: 0.01837, 0.05: 0.01879, 0.08: 0.01879, 0.10: 0.01879},
          "night": {0.03: -0.00036, 0.05: 0.006, 0.08: 0.02014, 0.10: 0.0288}, "down": {0.03: -0.00079, 0.05: 0.00512, 0.08: 0.01905, 0.10: 0.02739}}
RULES = [
    "One trade at a time. A trade that is open keeps the seat until it closes. A check that finds the seat taken makes no trade: nothing is delayed or queued.",
    "Market type, read at each check: BTC's change over the last 30 days. Above +5% is Up, below -5% is Down, in between is Range.",
    "23:30 check (every evening except Friday): Range market: Night Strangle. Down market: Down Strangle. Up market: no trade.",
    "09:30 check (every day except Saturday): Up market: Day Put: Up, unless BTC is more than 2% below its price 24 hours earlier. Range market: wait for 12:30. Down market: no trade.",
    "12:30 check (every day except Saturday): Range market: Day Put: Range. Up or Down market: no trade.",
    "Size of each trade, with the page at 10x: Day Put: Up 8x, Day Put: Range 10x, the two strangles 5x (owner, 30 Dec 2026, Safer 2). Another leverage on the page moves all four together. Lots = capital x leverage / sold legs / BTC price, rounded down to 0.001 BTC: a strangle has half on the put and half on the call. Because only one trade is open, each trade can use the whole capital.",
    "Target: Night Strangle 50% of the premium (buy back when both sold options together cost 50% of it), Down Strangle 80% (buy back when they cost 20% of it), checked every 15 minutes to 16:45. The two Day Puts have no target. "
    "No stop on any trade and no adding or rolling. The wings are the limit. Every trade is closed on the expiry day: a Down Strangle that missed its target is bought back at 16:55, the others at 16:45, so the plan is always over before 16:57 and Option Picks can trade the same day. Never a Saturday expiry: that one belongs to the Saturday Fly.",
]
PLAYBOOK = [
    {"when": "23:25 IST, every evening except Friday", "do": "Open the Strategy Board. If it says Night Strangle or Down Strangle, prepare the two SELL orders and the wings it lists. If it says no trade, do nothing.",
     "dont": "Sell a strangle on an Up night, or with any other trade still open."},
    {"when": "23:30 IST", "do": "Sell both legs, then buy the wings. Note the credit: the target is 50% of it left (Night Strangle) or 20% of it left (Down Strangle).", "dont": "Chase a fill after 23:45, or sell closer strikes for more premium."},
    {"when": "09:25 IST, every day except Saturday", "do": "Look at the board. Day Put: Up is sold only if the market reads Up, BTC is not more than 2% below its price 24 hours earlier, and the night trade has closed.",
     "dont": "Sell the Day Put while the strangle is still open: the seat is taken, so there is no day trade today."},
    {"when": "09:30 IST (Up) or 12:30 IST (Range)", "do": "Sell the put and buy the lower put (3% lower for Up, 2% lower for Range) on ALL the lots at the same moment.", "dont": "Sell the put first and wait for a better wing price: the Day Put is never open without its wing."},
    {"when": "During the day", "do": "Nothing. There is no target and no stop on the Day Put.", "dont": "Add a stop on the option price, add lots, or roll the put lower."},
    {"when": "16:45 IST", "do": "Buy back whatever is still sold and sell the wings. A Down Strangle is the one exception: it has until 16:55.", "dont": "Carry a Day Put or a Night Strangle past 16:45."},
    {"when": "16:55 IST, only with a Down Strangle still open", "do": "Buy back both sold options and sell the wings (leave a wing worth under $0.50). Be done before 16:57: Option Picks gives its call at 17:01 and needs the money at 17:02.", "dont": "Hold it any longer."},
]


# ---------------------------------------------------------------- settings and events (own collections)
async def settings():
    s = await db[STATE].find_one({"_id": "settings"}) or {}
    lev = s.get("leverage") if s.get("size_v") == SIZE_V else None
    return with_levs({"enabled": s.get("enabled", True), "capital": s.get("capital", DEFAULTS["capital"]), "leverage": lev or DEFAULTS["leverage"]})


async def save_settings(patch, who):
    """enabled, capital and the page's one leverage. The leverage of each trade follows from it (SHARES): it is never saved on its own."""
    clean = {}
    for k, v in dict(patch or {}).items():
        if v is None:
            continue
        if k == "enabled":
            clean[k] = bool(v)
        elif k in ("capital", "leverage"):
            try:
                x = float(v)
            except (TypeError, ValueError):
                raise ValueError(f"{k} must be a number")
            if not math.isfinite(x) or x <= 0 or (k == "leverage" and x > 50) or (k == "capital" and x > 10_000_000):
                raise ValueError("Capital must be above 0 and the leverage between 0 and 50")
            clean[k] = x
    if not clean:
        raise ValueError("Nothing to change")
    text = ", ".join(f"{k} = {v:g}" if not isinstance(v, bool) else f"{k} = {'on' if v else 'off'}" for k, v in clean.items())
    if "leverage" in clean:
        clean["size_v"] = SIZE_V
    await db[STATE].update_one({"_id": "settings"}, {"$set": clean}, upsert=True)
    await event("Settings changed by " + who + ": " + text, "info")


async def event(text, level="info", day=None):
    await db[EVENTS].insert_one({"at": iso(now_utc()), "text": text, "level": level, "day": day.isoformat() if day else None})


# ---------------------------------------------------------------- the decision (pure: the bot, the page and the Strategy Board share it)
def end_ts(d):
    """When a trade ends at the latest: its own close time (16:55 for the Down Strangle), else the 16:45 buy-back. A Down Strangle opened before 24 Dec 2026
    is held to the 17:30 settlement: a trade keeps the rule it opened with."""
    day = date.fromisoformat(d["expiry"])
    return expiry_ts(day) if d.get("hold") else d.get("close_at") or close_ts(day)


def order_price(sell, take):
    """The waiting buy order of one sold option: what is left of its own sell price at the target, rounded down to Delta's $0.10 step (owner, 25 Dec 2026). None without a target."""
    return max(0.1, math.floor(sell * (1 - take) * 10 + 1e-6) / 10) if take and sell else None


def close_at(kind, day):
    """The time of the last buy-back of a trade."""
    return late_ts(day) if KINDS[kind]["close"] == LAST else close_ts(day)


def seat(docs, te):
    """The trade that holds the seat at time te, or None: entered before te and not closed by te. An open trade past its own end (a held
    trade waiting for Delta's settlement price) no longer holds it. A trade that closed exactly at te has freed the seat, as in the backtest."""
    for d in docs:
        r = d.get("rule") or {}
        if d.get("status") not in ("open", "closed") or not r.get("entry_ts") or r["entry_ts"] >= te:
            continue
        if (end_ts(d) > te) if d["status"] == "open" else (r.get("exit_ts", 0) > te):
            return d
    return None


def decide(check, mt, ch24=None, holder=None):
    """What a check does: (trade key or None, reason, why). reason: "trade", "market" (this market type has no trade at this check),
    "fall" (BTC more than 2% below its price 24 hours earlier: no Day Put: Up) or "seat" (another trade is open)."""
    kind = TABLE[check].get(mt)
    if kind is None:
        return None, "market", NO_TRADE[(check, mt)]
    if kind == "day_up" and ch24 is not None and ch24 < FALL:
        return None, "fall", f"Up market, but BTC is {abs(ch24):.1%} below its price 24 hours earlier (more than 2%): no Day Put"
    if holder:
        return None, "seat", f"{mt} market, but the seat is taken by {holder}"
    return kind, "trade", f"{mt} market and the seat is free: {KINDS[kind]['name']}"


def levels(p0):
    """The BTC prices at which a check reads Up (above) and Down (below), from the price 30 days before it."""
    return {"p0": p0, "up_above": round(p0 * 1.05, 1), "down_below": round(p0 * 0.95, 1)} if p0 else None


def _hm(ts):
    return _ist(ts, "%H:%M")


def _day_word(ts, now_ts):
    a, b = datetime.fromtimestamp(ts, IST).date(), datetime.fromtimestamp(now_ts, IST).date()
    return "today" if a == b else "tomorrow" if a == b + timedelta(days=1) else "yesterday" if a == b - timedelta(days=1) else a.strftime("%a %-d %b")


def coming(now, p0s, btc, docs=(), p24s=None, enabled=True, hours=48):
    """The next checks in time order, each with what it does if BTC stays where it is. Pure, for the tests.
    p0s {check time: BTC 30 days before it}; p24s {09:30 check time: BTC 24 hours before it}; docs: the plan's trades of these days.
    state: "run" (a trade), "no" (no trade: reason market / fall / seat), "unknown" (no price yet), "paused". A trade with a target that is open
    now, or that an earlier check is expected to open, may or may not have closed by a later check: that check keeps its answer and says so
    in seat_note. A Day Put has no target, so while one is open (or expected) the later checks of that day read "seat"."""
    now_ts, out, planned = now.timestamp(), [], None
    d0 = now.astimezone(IST).date()
    n = lambda v: f"${v:,.0f}"
    for k in range(0, 5):
        day = d0 + timedelta(days=k)
        for check in ORDER:
            slot = CHECKS[check]["slot"]
            te = entry_ts(day, slot)
            if te <= now_ts or te > now_ts + hours * 3600 or day < FIRST_DAY or not trades_on(day, slot):
                continue
            p0 = p0s.get(te)
            chg = btc / p0 - 1 if p0 and btc else None
            mt = market(chg) if chg is not None else None
            lv = levels(p0)
            p24 = (p24s or {}).get(te) if check == "up" else None
            ch24 = btc / p24 - 1 if p24 and btc else None
            blocker, sure, note = None, False, None
            h = seat(docs, te)
            if h and h.get("kind") in KINDS:
                blocker, sure = KINDS[h["kind"]]["name"], h.get("take") is None
                note = f"{blocker} is open now and holds the seat until its target is reached, or {_hm(end_ts(h))} at the latest"
                held = f"{blocker} until {_hm(end_ts(h))}"
            elif planned and planned["end_ts"] > te:
                blocker, sure = planned["trade"], KINDS[planned["pick"]]["take"] is None
                note = f"The {blocker} sold at {planned['time']} holds the seat until its target is reached, or {_hm(planned['end_ts'])} at the latest"
                held = f"the {blocker} sold at {planned['time']}, until {_hm(planned['end_ts'])}"
            if mt is None:
                kind, reason, why = None, "unknown", "No BTC price yet"
            else:
                kind, reason, why = decide(check, mt, ch24, held if (blocker and sure) else None)
            K = KINDS.get(kind)
            if kind and blocker and not sure:           # the seat is taken now by a trade that may close first: say so, not "the seat is free"
                why = f"{mt} market: {K['name']}, but only if the seat is free by {_hm(te)}"
            row = {"name": SOLO, "to": LINK, "slot": check, "check": check, "label": CHECKS[check]["label"], "ts": te, "time": _hm(te), "day": _day_word(te, now_ts), "expiry": day.isoformat(),
                   "market": mt, "chg30": chg, "levels": lv, "pick": kind, "trade": K["name"] if K else None, "reason": reason, "why": why,
                   "state": "paused" if not enabled else "run" if kind else "unknown" if reason == "unknown" else "no",
                   "needs": K["market"] if K else None, "title": f"{K['name']}: {TITLE[kind]}" if K else CHECKS[check]["label"], "steps": K["steps"] if K else [],
                   "end_ts": close_at(kind, day) if K else close_ts(day), "seat_note": note if (kind and blocker and not sure) else None,
                   "cells": {m: (KINDS[TABLE[check][m]]["name"] if TABLE[check][m] else CELL[(check, m)]) for m in ("Up", "Range", "Down")}}
            if not enabled:
                row["why"] = "The paper bot is paused"
            if lv:
                row["lines"] = {"Up": f"above {n(lv['up_above'])}", "Range": f"{n(lv['down_below'])} to {n(lv['up_above'])}", "Down": f"below {n(lv['down_below'])}"}
                if kind:
                    row["cond"] = {"Up": f"BTC above {n(max(lv['up_above'], p24 * (1 + FALL)) if p24 else lv['up_above'])}", "Down": f"BTC below {n(lv['down_below'])}",
                                   "Range": f"BTC between {n(lv['down_below'])} and {n(lv['up_above'])}"}[K["market"]]
            if p24:
                row["fall"] = {"p24": p24, "line": round(p24 * (1 + FALL), 1), "ch24": ch24}
            out.append(row)
            if row["state"] == "run":
                planned = row
    return out


def next_check(now):
    """The plan's next check after `now`: {"check", "label", "ts", "entry_ist"}, or None. Pure; for the dashboard card."""
    now_ts, best = now.timestamp(), None
    d0 = now.astimezone(IST).date()
    for k in range(0, 9):
        day = d0 + timedelta(days=k)
        for check in ORDER:
            slot = CHECKS[check]["slot"]
            te = entry_ts(day, slot)
            if te > now_ts and day >= FIRST_DAY and trades_on(day, slot) and (best is None or te < best[0]):
                best = (te, check)
    return {"check": best[1], "label": CHECKS[best[1]]["label"], "ts": best[0], "entry_ist": _ist(best[0])} if best else None


# ---------------------------------------------------------------- Delta's public prices
async def _btc_at(t):
    """BTC's 1-minute close at time t (the candle that ends at t; up to 30 minutes older when that minute is missing), or None."""
    c = await mp._candles("BTCUSD", "1m", t - 60 - 1800, t)
    ks = [k for k in c if t - 60 - 1800 <= k <= t - 60]
    return c[max(ks)] if ks else None


_P0, _P24 = {}, {}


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


async def _p24(te, now_ts):
    """BTC's price 24 hours before the 09:30 check at te, once that minute has passed. Kept."""
    if te - 86400 > now_ts - 120:
        return None
    if te not in _P24:
        p = await _btc_at(te - 86400)
        if p is None:
            return None
        if len(_P24) > 60:
            _P24.clear()
        _P24[te] = p
    return _P24[te]


# ---------------------------------------------------------------- the paper engine
async def _save(doc):
    await db[COLL].replace_one({"_id": doc["_id"]}, doc, upsert=True)


async def _strangle(day, te, p1, prods, qty_of):
    """The Plan's 23:30 strangle with its insurance wing, exactly as mtplan.slot_step and nightrange.slot_step build it."""
    cand = candidates(prods, p1, te, "down")
    marks = await _marks(sorted(cand), te - 2 * STEP, te)
    legs = choose(prods, p1, te, "down", marks)
    if not legs:
        return None, "no listed strike near 4% away at the entry"
    qty = qty_of(len(legs))
    if qty <= 0:
        return None, "the capital is too small for one lot"
    m0 = [entry_mark(marks.get(s_) or {}, te) for s_, _, _ in legs]
    wopts = {i: wing_strikes(prods, k_, t_, te) for i, (_, k_, t_) in enumerate(legs)}
    wsyms = sorted({s_ for o in wopts.values() for _, s_, _ in o})
    wmarks = await _marks(wsyms, te - 2 * STEP, te) if wsyms else {}
    wings, notes = [], []
    for i, (_, k_, t_) in enumerate(legs):
        opts = [(w_, s_, kk, wing_cost(entry_mark(wmarks.get(s_) or {}, te), p1, prods.get(s_), day)) for w_, s_, kk in wopts[i]]
        pk = pick_wing(opts, m0[i] - slip(m0[i]) if m0[i] else 0)
        wq = wing_lots(qty, pk["share"]) if pk else 0.0
        if pk and wq > 0:
            wings.append({"leg": i, "sym": pk["sym"], "k": pk["k"], "type": t_, "qty": wq, "share": pk["share"], "cost_pct": pk["cost_pct"], "cut": pk["cut"],
                          "taker": prods[pk["sym"]].get("taker"), "cap": prods[pk["sym"]].get("cap")})
        notes.append(wing_text(pk, t_) if pk and wq > 0 else "no wing: none listed with a price")
    return {"legs": legs, "qty": qty, "wings": wings, "notes": notes}, None


async def _day_put(day, slot, te, p1, prods, qty_of):
    """The Day Put as the backtest traded it: the put nearest the level (of the two nearest listed strikes, the nearest one with a price), no
    trade when that is more than 0.6% of BTC's price away; the wing is the put nearest 3% (Up) or 2% (Range) of BTC's price below the sold strike, at least 0.4%
    below it, on all the lots; no trade without a wing or when the wing costs more than the put pays."""
    target, wing = p1 * (1 + mp.SLOTS[slot]["legs"][0][1]), WINGS["day_up" if slot == "solo_up" else "day_range"]
    cand = candidates(prods, p1, te, slot, n=2)
    marks = await _marks(sorted(cand), te - 2 * STEP, te)
    legs = choose(prods, p1, te, slot, marks)
    if not legs or abs(legs[0][1] - target) > NEAR * p1:
        return None, f"no listed put with a price within 0.6% of ${target:,.0f}"
    sym, k, _ = legs[0]
    ms = entry_mark(marks.get(sym) or {}, te)
    wc = sorted((abs(p["k"] - (k - wing * p1)), p["k"], s_) for s_, p in prods.items() if p["type"] == "P" and p["k"] < k - WING_MIN * p1 and not (p.get("launch") and p["launch"] > te))[:3]
    wmarks = await _marks([s_ for _, _, s_ in wc], te - 2 * STEP, te) if wc else {}
    pick = next(((kk, s_, m) for _, kk, s_ in wc for m in [entry_mark(wmarks.get(s_) or {}, te)] if m is not None and m > 0), None)
    if not pick:
        return None, "no lower put with a price for the wing: the Day Put is never sold without it"
    kw, ws, mw = pick
    fill = ms - slip(ms)
    if fill - (mw + slip(mw)) <= 0:
        return None, "the wing costs more than the put pays"
    qty = qty_of(1)
    if qty <= 0:
        return None, "the capital is too small for one lot"
    cost = wing_cost(mw, p1, prods.get(ws), day)
    wings = [{"leg": 0, "sym": ws, "k": kw, "type": "P", "qty": qty, "share": 1.0, "cost_pct": cost / fill, "cut": False, "taker": prods[ws].get("taker"), "cap": prods[ws].get("cap")}]
    return {"legs": legs, "qty": qty, "wings": wings, "notes": [f"BUY {kw:,.0f} put, ALL the lots (costs {cost / fill:.0%} of the premium; it caps the loss)"]}, None


async def check_step(day, check, now_ts, docs, cfg):
    """One check of one expiry: decide once (market type, the fall rule, the seat), open the paper trade, then follow it to its exit.
    docs: the plan's trades of this expiry and the one before. Returns the check's document (stored once it is decided)."""
    key = f"{day.isoformat()}-{check}"
    slot = CHECKS[check]["slot"]
    doc = next((d for d in docs if d["_id"] == key), None) or {"_id": key, "expiry": day.isoformat(), "check": check, "slot": slot}
    if doc.get("status") in ("closed", "skipped", "no trade"):
        return doc
    te = entry_ts(day, slot)
    if now_ts < te + 60:
        return doc
    at = _ist(te, "%a %-d %b %H:%M")                    # the check's own day and time (a night check is the evening before the expiry)

    async def stop(why, status="no trade", level="info"):
        doc.update(status=status, why=why, checked=iso(now_utc()))
        await _save(doc)
        await event(f"{at} check: {'no trade' if status == 'no trade' else 'skipped'}. {why}", level, day)
        return doc

    if "legs" not in doc:
        if not cfg["enabled"]:
            return doc
        c1 = await _btc_1m(te)
        chg, p1, p0 = chg30(c1, te)
        mt = market(chg)
        if mt is None:
            return await stop("no BTC price for the market-type check", "skipped", "warn") if now_ts > te + 6 * 3600 else doc
        doc.update(market=mt, chg30=chg, btc_now=p1, btc_30d=p0)
        ch24 = None
        if TABLE[check].get(mt) == "day_up":
            p24 = await _btc_at(te - 86400)
            if p24 is None:
                return await stop("no BTC price 24 hours earlier for the fall check", "skipped", "warn") if now_ts > te + 300 else doc
            ch24 = p1 / p24 - 1
            doc.update(ch24=ch24, btc_24h=p24)
        kind, reason, why = decide(check, mt, ch24)                     # the market type and the fall rule first: they need no seat
        if kind is not None:
            holder = seat([d for d in docs if d["_id"] != key], te)
            if holder and holder.get("status") == "open" and holder.get("take") is not None and holder.get("marks_to", 0) < te and now_ts < te + 300:
                return doc                              # an open trade with a target, and its price for this minute is not in yet: decide on the next tick
            if holder:
                kind, reason, why = decide(check, mt, ch24, f"{holder.get('name') or 'another trade'} (open since {_ist(holder['rule']['entry_ts'], '%-d %b %H:%M')})")
        if kind is None:
            return await stop(f"{why} (BTC {chg:+.1%} over 30 days)" if reason != "fall" else why)
        K = KINDS[kind]
        prods = await _products(day, now_ts)
        qty_of = lambda nlegs: size(cfg["capital"], cfg[K["lev"]], p1, nlegs)
        b, bad = await (_strangle(day, te, p1, prods, qty_of) if K["check"] == "night" else _day_put(day, slot, te, p1, prods, qty_of))
        if b is None:
            doc.update(spot=p1, kind=kind, name=K["name"])
            return await stop(f"{K['name']}: {bad}", "skipped", "warn")
        doc.update(kind=kind, name=K["name"], spot=p1, legs=[[s, k, t, prods[s].get("taker"), prods[s].get("cap")] for s, k, t in b["legs"]], qty=b["qty"],
                   settings={"capital": cfg["capital"], "leverage": cfg[K["lev"]]}, wings=b["wings"], wing_notes=b["notes"], take=K["take"], hold=K["hold"], close_at=close_at(kind, day) if K["close"] == LAST else None,
                   seen_live=now_ts < te + 600, created=iso(now_utc()))
        if doc["seen_live"]:
            try:
                doc["market_entry"] = await _quotes(day, [s for s, _, _ in b["legs"]])
            except Exception as e:
                doc["market_entry"] = None
                log.warning("solo quotes at entry: %s", e)
    legs = [(l[0], l[1], l[2]) for l in doc["legs"]]
    prods = {l[0]: {"k": l[1], "type": l[2], "taker": l[3], "cap": l[4]} for l in doc["legs"]}
    wings = doc.get("wings") or []
    if doc.get("status") == "open" and (doc.get("close_at") or 0) > late_ts(day) > now_ts:
        # owner, 29 Dec 2026: the plan must be closed before 16:57, so a trade opened under the 17:04 close is closed at 16:55 as well.
        # Only the time of its last buy-back moves, and only before that time has come; its strikes, size and target stay.
        was_at, doc["close_at"] = _ist(doc["close_at"], "%H:%M"), late_ts(day)
        await event(f"{doc['name']}: its last buy-back moves from {was_at} to {LAST}, before Option Picks (owner, 29 Dec 2026)", "info", day)
    hold = bool(doc.get("hold"))
    series = await _marks([s for s, _, _ in legs] + [w["sym"] for w in wings], te - 2 * STEP, min(end_ts(doc), now_ts))
    settle, close, late = None, doc.get("close_at"), None
    if close and now_ts >= close:
        late = await late_marks([s for s, _, _ in legs] + [w["sym"] for w in wings], close, now_ts)
    if hold and now_ts >= expiry_ts(day):
        settle = next((p["settle"] for p in (await _products(day, now_ts)).values() if p.get("settle")), None)
    r = run(day, slot, legs, doc["spot"], series, prods, now_ts, doc.get("qty"), wings, take=doc.get("take"), hold=hold, settle=settle, close=close, late=late)
    if r["status"] == "waiting":
        return await stop(f"{doc['name']}: no mark price at the entry", "skipped", "warn") if now_ts > te + 3 * 3600 else doc
    was = doc.get("status")
    doc.update(status=r["status"], rule=r, checked=iso(now_utc()), marks_to=min((max(series.get(s) or {0: 0}) + STEP for s, _, _ in legs), default=0))
    if r["status"] == "skipped":
        return await stop(f"{doc['name']}: {r['why']}", "skipped", "warn")
    if r["status"] == "closed" and r["exit"] != mp.SETTLED and doc.get("seen_live") and "market_exit" not in doc and now_ts <= r["exit_ts"] + 600:
        try:
            doc["market_exit"] = await _quotes(day, [s for s, _, _ in legs])
        except Exception:
            doc["market_exit"] = None
    await _save(doc)
    strikes = " / ".join(f"{k:,.0f} {t}" for _, k, t in legs)
    if was is None and r["status"] in ("open", "closed"):
        live = "" if doc.get("seen_live") else " (rebuilt from Delta's history: the bot was not running at the entry)"
        wl = ", ".join(f"wing {w['k']:,.0f} {w['type']} on {w['qty'] / doc['qty']:.0%} of the lots" for w in wings) or "no wing"
        await event(f"{at} check: {doc['market']} market (BTC {doc['chg30']:+.1%} over 30 days), the seat is free: {doc['name']}. Sold {strikes} (expiry {_ist(expiry_ts(day), '%-d %b')}), {doc['qty']:.3f} BTC per leg "
                    f"(${doc['settings']['capital']:,.0f} x {doc['settings']['leverage']:g}x), {wl}, credit ${r.get('credit_usd', 0):,.2f}{live}", "info", day)
    if r["status"] == "closed" and was != "closed":
        await event(f"{_ist(r['exit_ts'], '%a %-d %b %H:%M')}: {doc['name']} closed ({r['exit']}). Net ${r.get('net', 0):+,.2f}. The seat is free", "good" if r.get("net", 0) > 0 else "warn", day)
    return doc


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
        docs = [d async for d in db[COLL].find({"expiry": {"$in": [(day - timedelta(days=1)).isoformat(), day.isoformat()]}})]
        for check in ORDER:
            if not trades_on(day, CHECKS[check]["slot"]):
                continue
            try:
                doc = await check_step(day, check, now_ts, docs, cfg)
            except Exception:                           # one check that cannot reach Delta must not stop the others (an open trade is followed first)
                log.exception("solo check %s %s failed", day, check)
                continue
            docs = [d for d in docs if d["_id"] != doc["_id"]] + [doc]
            out.append(doc)
    # a held trade whose settlement price was not there before midnight (or the server was down): finish it from Delta's history
    async for doc in db[COLL].find({"status": "open", "expiry": {"$lt": now.astimezone(IST).date().isoformat()}}):
        out.append(await check_step(date.fromisoformat(doc["expiry"]), doc["check"], now_ts, [doc], cfg))
    return out


HEARTBEAT = {"computed_at": None, "error": None}  # for Data Health: when the bot last finished a pass (23 Dec 2026). No rule reads it. (STATE is the settings collection.)


def _wake():
    """Tell the Option Bot that a pass is done, so it does not wait for its own next look. Never an error here."""
    try:
        import optbot
        optbot.WAKE.set()
    except Exception:
        pass


def pace(now_ts):
    """Seconds to the next pass: every 5 seconds in the minutes when a price the rules wait for has just come in (after each quarter hour, when every check
    and every buy-back is decided), every 3 around the 16:55 close, else every 30. Only how soon the bot looks, never what it decides (23 Dec 2026, so the Option Bot is not kept waiting)."""
    return 3 if -65 <= now_ts % 86400 - (43200 - LATE) < 180 else 5 if 0 <= now_ts % 900 < 150 else TICK


async def loop():
    await asyncio.sleep(70)
    while True:
        try:
            await step()
            _wake()
            HEARTBEAT.update(computed_at=iso(now_utc()), error=None)
        except Exception as e:
            HEARTBEAT["error"] = str(e)[:160]
            log.exception("solo step failed")
        await asyncio.sleep(pace(datetime.now(IST).timestamp()))


# ---------------------------------------------------------------- what to trade right now (live chain), for the ticket, the board and the calculator
def texts(kind, sold=None):
    K = KINDS[kind]
    if K["take"]:
        left = 1 - K["take"]
        tgt = (f"Buy back both sold options when together they cost ${left * sold:,.1f} per BTC or less ({left:.0%} of the premium: {K['take']:.0%} kept)" if sold
               else f"Buy back both sold options when together they cost {left:.0%} of the premium or less ({K['take']:.0%} kept)")
        ex = f"Not reached: buy back both at {K['close']} IST and sell the wings at the same time"
        return {"target_text": tgt, "exit_text": ex, "stop_text": "None. The bought options often cover only part of the lots"}
    return {"target_text": "None. The put is bought back at 16:45, whatever it costs", "exit_text": "16:45 IST: buy back the sold put and sell the wing (leave the wing if it is worth under $0.50)",
            "stop_text": "None. The wing on every lot is the limit: the most this trade can lose is the gap between the two strikes less the credit"}


def day_put_pick(chain, kind, price):
    """The Day Put's two strikes from a live chain {sym: {k, type, mark, bid, ask}}: (sold sym, wing sym or None), or None when no put with a
    price is within 0.6% of the level. Pure."""
    tgt = price * (1 + mp.SLOTS[KINDS[kind]["slot"]]["legs"][0][1])
    puts = sorted((abs(v["k"] - tgt), v["k"], s_) for s_, v in chain.items() if v.get("type") == "P" and v.get("mark"))
    if not puts or puts[0][0] > NEAR * price:
        return None
    k = puts[0][1]
    wl = sorted((abs(v["k"] - (k - WINGS[kind] * price)), v["k"], s_) for s_, v in chain.items() if v.get("type") == "P" and v.get("mark") and v["k"] < k - WING_MIN * price)
    return puts[0][2], (wl[0][2] if wl else None)


async def legs_now(day, kind, price, cfg):
    """What this trade would sell and buy right now: strikes by the rule from Delta's live chain, bid / ask, lots at the bot's size."""
    K = KINDS[kind]
    c = {"capital": cfg["capital"], "leverage": cfg[K["lev"]]}
    if K["check"] == "night":
        sig = await mp.signal_legs(day, "down", price, c, take=K["take"], hold=K["hold"])
        for l in sig["legs"]:                                          # the shared code speaks of 16:45: this trade's own last buy-back
            l["target"] = l["target"].replace("16:45", K["close"])
        sold = sum(l["premium"] for l in sig["legs"] if l["side"] == "SELL")
        return {**sig, **texts(kind, sold or None), "max_loss_usd": None}
    try:
        ch = await mp._chain(day)
    except Exception as e:
        log.warning("solo chain: %s", e)
        ch = {}
    qty = size(c["capital"], c["leverage"], price, 1)
    pk = day_put_pick(ch, kind, price) if price else None
    if not pk:
        return {"legs": [], "qty": qty, **texts(kind)}
    v, lots = ch[pk[0]], int(round(qty / LOT))
    prem = v.get("bid") or v["mark"]
    legs = [{"side": "SELL", "type": "PUT", "expiry": _exp_label(day), "symbol": pk[0], "strike": v["k"], "premium": round(prem, 1), "mark": round(v["mark"], 1), "bid": v.get("bid"), "ask": v.get("ask"),
             "lots": lots, "btc": qty, "target": "bought back at 16:45", "stop": None}]
    wp, kw = 0.0, None
    if pk[1]:
        w = ch[pk[1]]
        wp, kw = (w.get("ask") or w["mark"]), w["k"]
        legs.append({"side": "BUY", "type": "PUT", "expiry": _exp_label(day), "symbol": pk[1], "strike": kw, "premium": round(wp, 1), "mark": round(w["mark"], 1), "bid": w.get("bid"), "ask": w.get("ask"),
                     "lots": lots, "btc": qty, "share": 1.0, "wing_for": v["k"], "note": f"BUY {kw:,.0f} put, ALL the lots", "target": "sold back at 16:45", "stop": None})
    return {"legs": legs, "qty": qty, "credit_per_btc": round(prem, 1), "credit_usd": round(prem * qty, 2), "wing_cost_usd": round(wp * qty, 2),
            "wing_text": f"BUY {kw:,.0f} put, ALL the lots" if kw else "no lower put listed with a price: no trade without the wing",
            "max_loss_usd": round((v["k"] - kw - (prem - wp)) * qty, 2) if kw else None, **texts(kind)}


# ---------------------------------------------------------------- the page
def _view(d):
    v = mp._view(d)
    K = KINDS.get(d.get("kind") or "")
    v.update(kind=d.get("kind"), check=d.get("check"), name=K["name"] if K else None, label=K["name"] if K else CHECKS[d["check"]]["label"], sign=None, ch24=d.get("ch24"),
             check_ist=CHECKS[d["check"]]["time"], lev=(d.get("settings") or {}).get("leverage"))
    if d.get("legs"):
        v.update(end_ist=_ist(end_ts(d)), end_word="settles" if d.get("hold") else "buy back", take=d.get("take"))

    return v


_BT = {"at": 0, "v": None}


def backtest_data(path=None):
    """The backtest (solo_history.json), per 1 BTC per sold leg, in the shape of the Plan's, so the page sizes it at any capital and leverages.
    Cached; re-read when the file changes."""
    path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), "solo_history.json")
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return None
    if _BT["v"] is None or _BT["at"] != mt:
        with open(path) as f:
            h = json.load(f)
        rows = []
        for t in h.get("trades", []):
            rows.append({"day": t["day"], "kind": t["kind"], "name": t["name"], "check": t["check"], "market": t.get("market"), "chg30": t.get("chg30"), "spot": t.get("spot"), "nlegs": len(t["legs"]),
                         "entry_ist": t.get("entry_ist"), "exit": t.get("exit"), "exit_ist": t.get("exit_ist"), "strikes": [l[1] for l in t["legs"]], "types": [l[2] for l in t["legs"]],
                         "marks": [l[3] for l in t["legs"]], "exits": [l[5] for l in t["legs"]], "credit": t.get("credit"), "fees": round(t.get("fees_in", 0) + t.get("fees_out", 0), 4),
                         "wings": [{"strike": w[1], "type": w[2], "share": w[3], "mark": w[4], "exit": w[5]} for w in t.get("wings", [])], "wing_cost": t.get("wing_cost"), "wing_value": t.get("wing_value"),
                         "gross_btc": t.get("gross_btc"), "costs_btc": t.get("costs_btc"), "net_btc": t.get("net_btc"), "net_real_btc": t.get("net_real_btc"), "real_in": t.get("real_in"), "ch24": t.get("ch24")})
        _BT["v"] = {"about": h.get("about"), "from": h.get("from"), "to": h.get("to"), "trades": rows, "skipped_seat": h.get("skipped_seat", []), "skipped_fall": h.get("skipped_fall", []),
                    "max_lots": MAX_LOTS, "summary": BACKTEST, "stress": {k: {str(m): v for m, v in s.items()} for k, s in STRESS.items()}}
        _BT["at"] = mt
    return _BT["v"]


def trade_cards():
    """The four trades in plain words, in clock order from the evening, with their backtest record at the opening sizes."""
    return [{"kind": k, **{f: v[f] for f in ("name", "when", "market", "sell", "wing", "exit", "stop", "lev", "nlegs", "take", "hold", "check", "close")}, "time": CHECKS[v["check"]]["time"],
             "title": TITLE[k], "short": SHORT[k], "bt": BACKTEST["by_kind"][k]} for k, v in KINDS.items()]


def table_view():
    return [{"check": c, "time": CHECKS[c]["time"], "when": CHECKS[c]["when"], **{m: (KINDS[TABLE[c][m]]["name"] if TABLE[c][m] else CELL[(c, m)]) for m in ("Up", "Range", "Down")},
             "trades": {m: TABLE[c][m] for m in ("Up", "Range", "Down")}} for c in ORDER]


def seat_view(docs, now_ts):
    """Who holds the seat right now, for the page and the board."""
    d = next((x for x in docs if x.get("status") == "open" and x.get("legs") and end_ts(x) > now_ts), None)
    if not d:
        return {"taken": False}
    r = d.get("rule") or {}
    return {"taken": True, "kind": d.get("kind"), "name": d.get("name"), "since_ts": r.get("entry_ts"), "since": _ist(r["entry_ts"], "%H:%M") if r.get("entry_ts") else None, "until_ts": end_ts(d),
            "until": _hm(end_ts(d)), "target": d.get("take") is not None,
            "text": (f"{d.get('name')} holds the seat until its target is reached, or {'the 17:30 settlement' if d.get('hold') else f'the {_hm(end_ts(d))} buy-back'} at the latest" if d.get("take") is not None
                     else f"{d.get('name')} holds the seat until the 16:45 buy-back")}


async def decision(now=None, docs=None, cfg=None, mn=None):
    """Which trade takes the seat at the next checks, as far as it can be known now. For the page and the Strategy Board."""
    now = now or datetime.now(IST)
    now_ts = now.timestamp()
    cfg = cfg or await settings()
    mn = mn if mn is not None else (await mp.market_now() or {})
    d0 = now.astimezone(IST).date()
    if docs is None:
        docs = [d async for d in db[COLL].find({"expiry": {"$in": [(d0 + timedelta(days=k)).isoformat() for k in (-1, 0, 1)]}})]
    tes = []
    for k in range(0, 5):
        day = d0 + timedelta(days=k)
        for check in ORDER:
            te = entry_ts(day, CHECKS[check]["slot"])
            if now_ts < te <= now_ts + 48 * 3600 and day >= FIRST_DAY and trades_on(day, CHECKS[check]["slot"]):
                tes.append((te, check))

    async def safe(c):
        try:
            return await c
        except Exception as e:
            log.warning("solo decision price: %s", e)
            return None
    p0 = await asyncio.gather(*(safe(_p0(te)) for te, _ in tes))
    p24 = await asyncio.gather(*(safe(_p24(te, now_ts)) for te, c in tes if c == "up"))
    rows = coming(now, {te: v for (te, _), v in zip(tes, p0)}, mn.get("btc"), docs, dict(zip([te for te, c in tes if c == "up"], p24)), cfg["enabled"])
    seen, nxt = set(), []
    for x in rows:                                     # the next time each of the three checks comes up
        if x["check"] not in seen:
            seen.add(x["check"])
            nxt.append(x)
    return {"market": mn.get("market"), "chg30": mn.get("chg30"), "btc": mn.get("btc"), "enabled": cfg["enabled"], "seat": seat_view(docs, now_ts), "checks": nxt, "rows": rows, "table": table_view(),
            "first_day": FIRST_DAY.isoformat()}


async def ticket(now, cfg, docs, dec):
    """The one card the page leads with: the open trade, or the next check that is expected to trade, with its strikes and lots right now."""
    now_ts = now.timestamp()
    od = next((d for d in docs if d.get("status") == "open" and d.get("legs")), None)
    if od:
        r, day, K = od["rule"], date.fromisoformat(od["expiry"]), KINDS[od["kind"]]
        q = od.get("qty") or 0.0
        lines = [{"side": "SELL", "name": opt_name(day, l[1], l[2]), "symbol": l[0], "price": _r(r["fills"][i]), "now": _r((r.get("last_marks") or r["marks"])[i]), "lots": int(round(q / LOT)), "btc": q,
                  "amount": round(r["fills"][i] * q, 2), "share": None, "order": order_price(r["fills"][i], od.get("take"))} for i, l in enumerate(od["legs"])]
        for j, w in enumerate(od.get("wings") or []):
            wm = (r.get("wing_marks") or [None] * 9)[j]
            paid = wm + slip(wm) if wm else None
            lines.append({"side": "BUY", "name": opt_name(day, w["k"], w["type"]), "symbol": w["sym"], "price": _r(paid), "now": _r((r.get("wing_now") or [None] * 9)[j]), "lots": int(round(w["qty"] / LOT)),
                          "btc": w["qty"], "amount": round(-(paid or 0) * w["qty"], 2), "share": round(w["qty"] / q, 3) if q else None})
        t = texts(od["kind"])
        end, late = end_ts(od), bool(od.get("hold")) and now_ts >= close_ts(day)
        if r.get("take_at") and not late:
            t["target_text"] = f"Buy back both sold options when together they cost ${r['take_at']:,.1f} per BTC or less (now ${r.get('cost_now', 0):,.1f})"
        elif late:
            t["target_text"] = "Not reached by 16:45: no more checks, the trade runs to the 17:30 settlement"
        return {"state": "open", "kind": od["kind"], "name": K["name"], "check": od["check"], "lev_key": K["lev"], "market": od.get("market"), "chg30": od.get("chg30"), "btc": (dec or {}).get("btc"),
                "entry_ist": _ist(r["entry_ts"]), "expiry_label": f"{_ist(expiry_ts(day), '%a %-d %b')} 17:30 IST", "close_ist": _hm(end), "seconds_to_close": round(end - now_ts),
                "end_word": "settlement" if od.get("hold") else "buy-back", "settling": bool(r.get("settling")), "lines": lines, "credit_usd": r.get("credit_usd"), "wing_cost_usd": r.get("wing_cost_usd"),
                "pnl_now": r.get("pnl_now"), "pnl_now_btc": _r(r.get("pnl_now_btc"), 4), "qty": q, "nlegs": len(od["legs"]), "size_price": od.get("spot"), **t}
    rows = (dec or {}).get("rows") or []
    x = next((y for y in rows if y["state"] == "run" and y["ts"] - now_ts <= 26 * 3600), None) or (rows[0] if rows else None)
    if not x:
        return {"state": "none"}
    day, price, out = date.fromisoformat(x["expiry"]), (dec or {}).get("btc"), {}
    if x["pick"] and price:
        try:
            sig = await legs_now(day, x["pick"], price, cfg)
            out = {"lines": [{"side": l["side"], "name": opt_name(day, l["strike"], l["type"]), "symbol": l["symbol"], "price": l["premium"], "mark": l["mark"], "bid": l.get("bid"), "ask": l.get("ask"),
                              "lots": l["lots"], "btc": l["btc"], "amount": round((l["premium"] or 0) * l["btc"] * (1 if l["side"] == "SELL" else -1), 2), "share": l.get("share"), "note": l.get("note"),
                              "order": order_price(l["premium"], KINDS[x["pick"]]["take"]) if l["side"] == "SELL" else None}
                             for l in sig["legs"]], **{k: sig[k] for k in ("target_text", "exit_text", "stop_text")}}
        except Exception as e:
            log.warning("solo ticket: %s", e)
    K = KINDS.get(x["pick"])
    return {"state": "next", "kind": x["pick"], "name": K["name"] if K else None, "check": x["check"], "lev_key": K["lev"] if K else None, "matches": x["state"] == "run", "why": x["why"], "seat_note": x.get("seat_note"),
            "cond": x.get("cond"), "market": x["market"], "chg30": x["chg30"], "btc": price, "entry_ist": _ist(x["ts"]), "final_ist": _hm(x["ts"] - 60), "seconds_left": round(x["ts"] - now_ts),
            "expiry_label": f"{_ist(expiry_ts(day), '%a %-d %b')} 17:30 IST", "lines": out.get("lines") or [], "nlegs": K["nlegs"] if K else 1, "size_price": price,
            **({k: out[k] for k in ("target_text", "exit_text", "stop_text")} if out else texts(x["pick"]) if x["pick"] else {})}


async def dashboard(light=False):
    now = datetime.now(IST)
    cfg = await settings()
    docs = [d async for d in db[COLL].find({}).sort("_id", -1).limit(2000)]
    days = {x.isoformat() for x in days_now(now)}
    today = sorted([d for d in docs if d.get("expiry") in days], key=lambda d: entry_ts(date.fromisoformat(d["expiry"]), d["slot"]))
    open_ = [_view(d) for d in docs if d.get("status") == "open" and d.get("legs")]
    closed = sorted([d for d in docs if d.get("status") == "closed"], key=lambda d: d["rule"].get("exit_ts", 0))
    journal, cum = [], 0.0
    for d in closed:
        v = _view(d)
        cum += v.get("net") or 0.0
        journal.append({k: v.get(k) for k in ("id", "expiry", "kind", "name", "check", "market", "chg30", "spot", "qty", "lev", "credit", "exit", "exit_ist", "gross", "costs", "net", "seen_live", "entry_ist",
                                               "wings", "wing_cost", "wing_value", "nlegs", "credit_per_btc", "gross_btc", "costs_btc", "net_btc", "wing_cost_btc", "wing_value_btc")}
                       | {"strikes": [l["strike"] for l in v["legs"]], "legs": [{k: l.get(k) for k in ("strike", "type", "fill", "exit")} for l in v["legs"]], "cumulative": round(cum, 2)})
    nets = [j["net"] for j in journal if j["net"] is not None]
    by = {}
    for j in journal:
        b = by.setdefault(j["kind"] or "?", {"trades": 0, "net": 0.0, "wins": 0})
        b["trades"] += 1; b["net"] = round(b["net"] + (j["net"] or 0), 2); b["wins"] += int((j["net"] or 0) > 0)
    mn = await mp.market_now() or {}
    recent = [d for d in docs if d.get("expiry") in {(now.date() + timedelta(days=k)).isoformat() for k in (-1, 0, 1)}]
    dec = None
    if not light:
        try:
            dec = await decision(now, recent, cfg, mn)
        except Exception:
            log.exception("solo decision failed")
    events = [{k: e.get(k) for k in ("at", "text", "level")} async for e in db[EVENTS].find({}).sort("at", -1).limit(60)]
    return {"name": NAME, "paper_only": True, "settings": cfg, "now_ist": now.strftime("%a %-d %b %H:%M"), "market_now": mn, "decision": dec, "trades": trade_cards(), "table": table_view(),
            "today": [_view(d) for d in today], "open": open_, "first_day": FIRST_DAY.isoformat(), "first_check_ist": _ist(entry_ts(FIRST_DAY, "down")),
            "summary": {"trades": len(nets), "wins": sum(1 for x in nets if x > 0), "losses": sum(1 for x in nets if x <= 0), "net": round(sum(nets), 2),
                        "best": max(nets) if nets else None, "worst": min(nets) if nets else None, "by_kind": by},
            "journal": list(reversed(journal)), "events": events, "backtest": BACKTEST, "rules": RULES, "playbook": PLAYBOOK,
            "ticket": None if light or dec is None else await ticket(now, cfg, docs, dec)}


# ---------------------------------------------------------------- the Strategy Board
def running_view(d, now_ts):
    """The open trade as the board's "Running now" row."""
    r, day, K = d.get("rule") or {}, date.fromisoformat(d["expiry"]), KINDS[d["kind"]]
    hold, last = bool(d.get("hold")), close_ts(day)
    if r.get("settling"):
        do = "Expired: waiting for Delta's settlement price"
    elif hold and now_ts >= last:
        do = "Do nothing: no buy-back. It settles by itself at 17:30"
    elif r.get("take_at"):
        do = f"Buy back when the sold side costs ${r['take_at']:,.1f} per BTC or less (now ${r.get('cost_now') or 0:,.1f}). " + ("Not reached by 16:45: leave it, it settles at 17:30" if hold else f"Not reached: buy back at {_hm(end_ts(d))}")
    else:
        do = "No target and no stop. Buy back the sold put and sell the wing at 16:45"
    prog = None
    if r.get("credit") and r.get("take_at") and r.get("cost_now") is not None:
        prog = max(0.0, min(1.0, (r["credit"] - r["cost_now"]) / (r["credit"] - r["take_at"])))
    sold = " + ".join(f"{l[1]:,.0f} {'put' if l[2] == 'P' else 'call'}" for l in d["legs"])
    wl = ", wing " + " / ".join(f"{w['k']:,.0f}" for w in d.get("wings") or []) if d.get("wings") else ""
    return {"name": SOLO, "trade": K["name"], "to": LINK, "since_ts": r.get("entry_ts"), "end_ts": end_ts(d), "title": f"{K['name']}: {sold} sold{wl}", "do": do + ". It holds the seat: no other trade of the plan opens before it closes",
            "pnl": r.get("pnl_now"), "lots": int(round((d.get("qty") or 0) / LOT)), "progress": prog, "expiry": d["expiry"], "market": d.get("market"), "end_word": "settles" if hold else "buy back"}


async def figures(x, btc, cfg):
    """Live strikes, prices and lots for a coming check's trade, in the board's shape."""
    day, K = date.fromisoformat(x["expiry"]), KINDS[x["pick"]]
    sig = await legs_now(day, x["pick"], btc, cfg)
    size_txt = f"${cfg['capital']:,.0f} × {cfg[K['lev']]:g}x"
    if not sig["legs"]:
        return {"note": "Delta has not listed these options yet, or no strike is near the rule's price", "size": size_txt}
    line = lambda l: {"side": l["side"], "type": l["type"], "strike": l["strike"], "price": round(l["premium"], 1) if l.get("premium") is not None else None, "lots": l["lots"]}
    sold = [l for l in sig["legs"] if l["side"] == "SELL"]
    wing_paid = sum((l["premium"] or 0) * l["btc"] for l in sig["legs"] if l["side"] == "BUY")
    tgt = (f"Buy back at ${(1 - K['take']) * sum(l['premium'] for l in sold):,.1f} per BTC or less" if K["take"] else
           (f"Most it can lose: ${sig['max_loss_usd']:,.0f} (the wing caps it)" if sig.get("max_loss_usd") is not None else "No target: bought back at 16:45"))
    return {"lines": [line(l) for l in sig["legs"]], "credit": round(sum(l["premium"] * l["btc"] for l in sold) - wing_paid, 2), "size": size_txt, "target": tgt, "take": K["take"], "close": K["close"], "premium": None,
            "note": "Prices now are higher than they will be at the entry" if x["ts"] - datetime.now(IST).timestamp() >= 3600 else None}
