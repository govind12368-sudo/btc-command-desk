"""Option Bot (owner, 23 Dec 2026; Option Picks added 31 Dec 2026): carries out the One Trade Plan, Option Picks and the Saturday Fly as orders, and proves that it did it right.

It decides NOTHING. The paper bots (solo.py, closing.py, satpaper.py) stay the only place where the rules live; this module waits for their trade and copies it:
the same contracts, sides and lots, the insurance first and the sold options after it, and the same exit. So the rules cannot drift apart.

Three modes, the same code for all:
  CHECK     no order is sent. Every order is filled against Delta's REAL order book of that second, level by level, at the full size: what the trade
            would really have paid. Always on by default.
  TESTNET   real orders on Delta's practice exchange with practice money. Off until an admin starts it; needs a testnet API key (Auto-Trade page).
  LIVE      real orders with real money (owner's request, 23 Dec 2026), only for the strategies he has switched on. OFF by default and locked: see
            live_gates(). Only an admin can turn it on, with the word LIVE and a two-factor code; any trouble turns it off by itself; nothing in this file can turn it on.

Safety, in order of importance
  - an option is never sold before its insurance is filled, and a trade that cannot be filled whole is closed again at once (never a naked leg);
  - a late start never enters late: past the entry window the trade is written down as MISSED;
  - every order has an id made from the trade, the leg and the attempt, stored before it is sent, so a lost answer or a restart cannot send it twice;
  - after a restart the exchange's positions are read first: a half-finished entry is closed, a finished one is followed;
  - closing keeps trying until the exchange shows no position; positions are compared with the plan every 30 seconds.
"""
import asyncio
import hashlib
import logging
import math
import time
from datetime import date, datetime, timedelta

import closing as cb
import mtplan as mp
import satpaper as sp
import solo
import straddle_exec as sx
from core import db, iso, now_utc

log = logging.getLogger("optbot")
IST = mp.IST
NAME, LINK = "Option Bot", "/option-bot"
CHECK, TESTNET, LIVE = "CHECK", "TESTNET", "LIVE"
MODES = (CHECK, TESTNET, LIVE)
MODE_NAME = {CHECK: "Real order book check", TESTNET: "Practice exchange", LIVE: "Real money"}
STRATS = {"solo": solo.SOLO, "picks": "Option Picks", "fly": "Saturday Fly"}
COLL, EVENTS, STATE = "optbot_trades", "optbot_events", "optbot_state"
ACTIVE = ("ENTERING", "OPEN", "CLOSING", "SETTLING")
DEFAULTS = {"check": True, "max_lots": 2000, "slip_pct": 5.0, "practice_capital": 130.0}      # practice_capital: owner, 23 Dec 2026
# Real money. capital: what the plan is sized on; keep_free: money of the account the bot never counts as its own (the owner's own late-afternoon straddle);
# loss_pct: of the capital, open loss included: the trade is closed and the mode turns itself off. The worst trade of the backtest lost 19.3% at 10x.
LIVE_DEFAULTS = {"capital": 500.0, "max_lots": 100, "keep_free": 8300.0, "loss_pct": 20.0}
LIVE_BOUNDS = {"capital": (100, 10000), "max_lots": (1, 1000), "keep_free": (0, 1000000), "loss_pct": (5, 50)}
PRACTICE = {"solo": 10, "picks": 10, "fly": 3}               # perfect practice trades in a row before a strategy may use real money (the Fly trades once a week)
TEST_HOURS = 24
WINDOW = {"solo": 600, "picks": 75, "fly": 1200}            # seconds after the rule's entry time in which the bot may still enter (the Fly's 5-minute price is known at 21:35)
ENTRY_SEC, EXIT_SLIP = 45.0, 10.0              # how long one group of legs may take to fill; worst price accepted on the way out (%), then market orders
WING_SLIP = 15.0                               # % above the best offer the bot may pay for insurance: these options cost a few dollars and their book is thin
LOOK_SEC = 45                                  # Option Picks: how long after 17:03 the bot waits for the second look. None by then: nothing is sold
CV = 0.001                                     # BTC in one lot
PACE, RECON = 2.0, 30.0
WING_WORTHLESS = 0.5                           # the rule leaves a wing worth less than this to expire
WAKE = asyncio.Event()                         # set by the paper bots the moment they have made a decision: the bot does not wait for its next look
HEARTBEAT = {"computed_at": None, "error": None}
_WAIT = asyncio.sleep                          # tests replace it


# ---------------------------------------------------------------- brokers
class BookBroker:
    """CHECK: fills against the live order book of Delta's real exchange, read at that moment. Sends nothing."""
    name = CHECK

    def __init__(self):
        self.pos = {}

    async def info(self, sym):
        import optpicks as op
        p = (await op._json(f"/v2/products/{sym}")).get("result") or {}
        return {"symbol": sym, "product_id": p.get("id"), "tick": float(p.get("tick_size") or 0.1), "settle": float(p["settlement_price"]) if p.get("settlement_price") not in (None, "") else None}

    async def book(self, sym):
        import optpicks as op
        r = (await op._json(f"/v2/l2orderbook/{sym}?depth=50")).get("result") or {}
        lv = lambda rows: [(float(x["price"]), int(float(x["size"]))) for x in rows or [] if float(x.get("size") or 0) > 0]
        return {"buy": sorted(lv(r.get("buy")), reverse=True), "sell": sorted(lv(r.get("sell")))}

    async def balance(self):
        return None                                                     # no account: nothing to compare the size with

    async def set_leverage(self, leg, lev):
        return lev

    async def place(self, leg, side, size, price=None, tif="ioc", reduce_only=False, coid=None):
        b = await self.book(leg["symbol"])
        got, avg = sx.walk(b["sell"] if side == "buy" else b["buy"], int(size), price, side == "buy")
        self.pos[leg["symbol"]] = self.pos.get(leg["symbol"], 0) + (got if side == "buy" else -got)
        return {"id": coid, "filled": int(got), "avg": avg if got else None, "latency_ms": None, "open": False}

    async def positions(self, legs):
        return {x["symbol"]: self.pos.get(x["symbol"], 0) for x in legs}

    async def open_orders(self, legs):
        return []

    async def close(self):
        return None


class ExchangeBroker(sx.DeltaOptions):
    """What the practice exchange and the real one have in common."""

    async def info(self, sym):
        p, _ = await self._req("GET", f"/v2/products/{sym}")
        if not p or not p.get("id"):
            raise RuntimeError(f"{sym} is not listed on this exchange")
        return {"symbol": sym, "product_id": p["id"], "tick": float(p.get("tick_size") or 0.1), "settle": float(p["settlement_price"]) if p.get("settlement_price") not in (None, "") else None}

    async def listed(self, expiry):
        """{symbol: (type, strike)} of one expiry on this exchange."""
        d = date.fromisoformat(expiry)
        r, _ = await self._req("GET", "/v2/tickers", params={"contract_types": "call_options,put_options", "underlying_asset_symbols": "BTC", "expiry_date": d.strftime("%d-%m-%Y")})
        return {x["symbol"]: (x["symbol"][0], float(x["symbol"].split("-")[2])) for x in r or [] if x["symbol"][:6] in ("P-BTC-", "C-BTC-")}

    async def book(self, sym):
        r, _ = await self._req("GET", f"/v2/l2orderbook/{sym}")
        lv = lambda rows: [(float(x["price"]), int(float(x["size"]))) for x in rows or [] if float(x.get("size") or 0) > 0]
        return {"buy": sorted(lv((r or {}).get("buy")), reverse=True), "sell": sorted(lv((r or {}).get("sell")))}

    async def place(self, leg, side, size, price=None, tif="ioc", reduce_only=False, coid=None):
        o = await super().place(leg, side, size, price, tif, reduce_only, coid)
        if o["open"] or (o["filled"] and o["avg"] is None):             # the answer can come before the fill is written: read the final state
            await _WAIT(0.3)
            o = {**(await self.status(o)), "latency_ms": o["latency_ms"]}
        return o


class TestnetBroker(ExchangeBroker):
    """Delta's practice exchange. The mode is written here and nowhere else: this class cannot be pointed at the real exchange."""
    __test__ = False                                                    # not a pytest class

    def __init__(self, transport=None):
        super().__init__("TESTNET", transport=transport)


class LiveOff(RuntimeError):
    pass


class LiveBroker(ExchangeBroker):
    """The real exchange. Before EVERY order that opens something it reads the switch again; orders that only close are always allowed."""

    def __init__(self, transport=None):
        super().__init__("LIVE", transport=transport)

    async def place(self, leg, side, size, price=None, tif="ioc", reduce_only=False, coid=None):
        if not reduce_only and not (await live_state())["on"]:
            raise LiveOff("The real-money switch is off")
        return await super().place(leg, side, size, price, tif, reduce_only, coid)


_BROKERS = {}


def broker_for(t):
    """One broker per trade: the CHECK broker's positions come from the trade itself, so a restart does not lose them."""
    b = _BROKERS.get(t["_id"])
    if b is None:
        b = _BROKERS[t["_id"]] = {CHECK: BookBroker, TESTNET: TestnetBroker, LIVE: LiveBroker}[t["mode"]]()
        if t["mode"] == CHECK:
            b.pos = {x["sym"]: (x.get("filled", 0) - x.get("closed", 0)) * (1 if x["side"] == "BUY" else -1) for x in t["legs"]}
    return b


# ---------------------------------------------------------------- the rule's trade, as orders
def plan_of(strat, d):
    """The paper bot's open trade as a list of orders: insurance first. Pure. None while the paper trade has no size yet."""
    r = d.get("rule") or {}
    if strat == "picks":                                                # closing.py's record of the day: the call of 17:01, the protection of 17:02, the second look of 17:03
        s, w, z = d.get("signal") or {}, d.get("wings"), d.get("sold") or {}
        if s.get("action") != "TRADE" or not w or not s.get("lots"):
            return None
        T = cb.times(date.fromisoformat(d["day"]))
        leg = lambda side, ty, o, px: {"sym": o["sym"], "side": side, "type": ty, "k": o["k"], "lots": int(s["lots"]), "rule": o.get(px), "taker": None, "cap": None}
        legs = [leg("BUY", "P", w["put"], "ask"), leg("BUY", "C", w["call"], "ask"), leg("SELL", "P", z.get("put") or s["put"], "bid"), leg("SELL", "C", z.get("call") or s["call"], "bid")]
        return {"strat": strat, "paper_id": d["_id"], "name": STRATS["picks"], "kind": "picks", "expiry": d["day"], "entry_ts": T["buy"], "sell_ts": T["sell"], "lev": float(s.get("delta_leverage") or sp.type_leverage(s.get("leverage") or 25)),
                "hold": True, "close_ts": None, "spot": z.get("price") or w.get("price") or s["price"], "spot_buy": w.get("price") or s["price"], "legs": legs, "paper_capital": s.get("capital")}
    if strat == "solo":
        q = int(round((d.get("qty") or 0) / CV))
        f, wm = r.get("fills") or [], r.get("wing_marks") or []
        legs = [{"sym": w["sym"], "side": "BUY", "type": w["type"], "k": w["k"], "lots": int(round(w["qty"] / CV)), "rule": wm[j] + mp.slip(wm[j]) if j < len(wm) and wm[j] is not None else None,
                 "taker": w.get("taker"), "cap": w.get("cap")}
                for j, w in enumerate(d.get("wings") or [])]
        legs += [{"sym": x[0], "side": "SELL", "type": x[2], "k": x[1], "lots": q, "rule": f[i] if i < len(f) else None, "taker": x[3] if len(x) > 3 else None, "cap": x[4] if len(x) > 4 else None}
                 for i, x in enumerate(d["legs"])]
        name, hold, close = d.get("name"), bool(d.get("hold")), d.get("close_at")
        te = mp.entry_ts(date.fromisoformat(d["expiry"]), d["slot"])
    else:
        q, f = int(d.get("lots") or 0), r.get("fills") or []
        legs = [{"sym": x[1], "side": "SELL" if x[0] < 0 else "BUY", "type": x[3], "k": x[2], "lots": q, "rule": f[i] if i < len(f) else None, "taker": x[4] if len(x) > 4 else None,
                 "cap": x[5] if len(x) > 5 else None} for i, x in enumerate(d["legs"])]
        legs.sort(key=lambda x: x["side"] != "BUY")
        name, hold, close = "Saturday Fly", not d.get("close"), d.get("close")
        te = sp.times(date.fromisoformat(d["expiry"]))[0]
    legs = [x for x in legs if x["lots"] > 0]
    if not any(x["side"] == "SELL" for x in legs):
        return None
    # the leverage typed on Delta is one step above the size's own, so the margin of the sold options leaves room for the protection and the fees (owner, 29 Dec 2026). The lots do not change.
    z = d.get("settings") or {}
    lev = sp.type_leverage(z.get("real") or z.get("leverage") or 1)      # the One Trade Plan: the leverage its lots really are (the loss limit, owner, 1 Jan 2027)
    return {"strat": strat, "paper_id": d["_id"], "name": name, "kind": d.get("kind") or strat, "expiry": d["expiry"], "entry_ts": te, "lev": float(lev or 1), "hold": hold, "close_ts": close, "spot": d.get("spot"), "legs": legs,
            "paper_capital": (d.get("settings") or {}).get("capital")}


def worst_jump(t, p):
    """What the trade would lose, in dollars at the practice bot's lots, if BTC jumped 10% up or down: each option's value there, less the premium. Written apart from solo.py on purpose."""
    S, B, q = [x for x in t["legs"] if x["side"] == "SELL"], [x for x in t["legs"] if x["side"] == "BUY"], p.get("qty")
    if not S or not q or not t.get("spot") or any(x.get("rule") is None for x in S):
        return None
    full, loss = max(x["lots"] for x in S), []
    for s in (t["spot"] * 0.9, t["spot"] * 1.1):
        worth = lambda x: max(x["k"] - s, 0.0) if x["type"] == "P" else max(s - x["k"], 0.0)
        loss.append(sum(worth(x) - x["rule"] for x in S) - sum((worth(x) - (x.get("rule") or 0.0)) * x["lots"] / full for x in B))
    return max(max(loss), 0.0) * q


def pick(kind, spot, strikes):
    """The strikes the written rule asks for, found again from the list of strikes: {"P": [...], "C": [...]}. Written apart from the paper bots' own code
    on purpose, so the two can check each other. Returns [(side, type, strike)]; the strangles' wings depend on prices and are not repeated here."""
    near = lambda typ, x: min(strikes[typ], key=lambda k: (abs(k - x), k)) if strikes.get(typ) else None
    if kind in ("night", "down"):
        return [("SELL", "P", near("P", spot * 0.96)), ("SELL", "C", near("C", spot * 1.04))]
    if kind in ("day_up", "day_range"):
        k = near("P", spot * (0.995 if kind == "day_up" else 0.994))     # Range: 0.6% below since 1 Jan 2027
        low = {"P": [x for x in strikes.get("P") or [] if k is not None and x < k - 0.004 * spot]}
        w = min(low["P"], key=lambda x: (abs(x - (k - 0.03 * spot)), x)) if low["P"] else None
        return [("SELL", "P", k), ("BUY", "P", w)]
    if kind == "picks":
        return [("SELL", "P", near("P", spot)), ("SELL", "C", near("C", spot)), ("BUY", "P", near("P", spot * 0.985)), ("BUY", "C", near("C", spot * 1.015))]
    return [("SELL", "P", near("P", spot)), ("SELL", "C", near("C", spot)), ("BUY", "P", near("P", spot * 0.95)), ("BUY", "C", near("C", spot * 1.05))]


def live_size(t, live, available):
    """The share of the paper trade that the owner's real-money capital buys: (share, note), or (None, why) for no trade. Pure."""
    share = live["capital"] / t["paper_capital"] if t.get("paper_capital") else 0.0
    top = max(x["lots"] for x in t["legs"])
    note = f"sized on ${live['capital']:,.0f} of real money"
    if top * share > live["max_lots"]:
        share, note = live["max_lots"] / top, f"the real-money limit is {live['max_lots']:,} lots a leg"
    if any(int(math.floor(x["lots"] * share + 1e-9)) < 1 for x in t["legs"] if x["side"] == "SELL"):
        return None, "The real-money capital does not buy one lot"
    need = (sum(t["spot"] * CV * x["lots"] / t["lev"] for x in t["legs"] if x["side"] == "SELL") + sum((x["rule"] or 0) * CV * x["lots"] for x in t["legs"] if x["side"] == "BUY")) * share * 1.05
    if available - live["keep_free"] < need:
        return None, f"The account has ${available:,.0f} free, ${live['keep_free']:,.0f} of it is kept for your other trades, and this trade needs about ${need:,.0f}"
    return share, note


def fit(legs, spot, lev, available, max_lots, want=None):
    """The share of the paper size the practice account can carry: (share, why). Every leg is cut by the same share, so the shape stays the rule's.
    want: (share, reason) asked for by the practice capital."""
    top = max(x["lots"] for x in legs)
    need = sum(spot * CV * x["lots"] / lev for x in legs if x["side"] == "SELL") + sum((x["rule"] or 0) * CV * x["lots"] for x in legs if x["side"] == "BUY")
    share, why = want or (1.0, None)
    if top * share > max_lots:
        share, why = max_lots / top, f"the bot's limit is {max_lots:,.0f} lots a leg"
    if available is not None and need * 1.05 * share > available:
        share, why = available / (need * 1.05), f"the account has ${available:,.0f} free and the full size needs about ${need * 1.05:,.0f}"
    return share, why


# ---------------------------------------------------------------- storage
async def settings():
    s = await db[STATE].find_one({"_id": "settings"}) or {}
    return {**{k: s.get(k, v) for k, v in DEFAULTS.items()}, "demo": {k: bool((s.get("demo") or {}).get(k)) for k in STRATS}}


async def demo_strat(strat, on, by):
    """One strategy on the practice exchange, on or off."""
    if strat not in STRATS:
        raise ValueError("Unknown strategy")
    if on:
        import delta_broker
        if not delta_broker.keys("TESTNET"):
            raise ValueError("No practice (testnet) API key is connected yet. Add it on the Auto-Trade page first")
    await db[STATE].update_one({"_id": "settings"}, {"$set": {f"demo.{strat}": bool(on)}}, upsert=True)
    await event(f"Demo account, {STRATS[strat]}: switched {'on' if on else 'off'} by {by}", "info", False, TESTNET)


async def save_settings(patch, by):
    clean = {}
    for k, v in (patch or {}).items():
        if k == "check":
            clean[k] = bool(v)
        elif k == "max_lots":
            n = int(v)
            if not 1 <= n <= 10000:
                raise ValueError("Largest size per leg: between 1 and 10,000 lots")
            clean[k] = n
        elif k == "practice_capital":
            x = float(v)
            if not (math.isfinite(x) and 100 <= x <= 10000):
                raise ValueError("Practice capital: between $100 and $10,000")
            clean[k] = x
        else:
            raise ValueError(f"Unknown setting: {k}")
    if clean:
        await db[STATE].update_one({"_id": "settings"}, {"$set": clean}, upsert=True)
        await event("Settings changed by " + by + ": " + ", ".join(f"{k} {'on' if v is True else 'off' if v is False else v}" for k, v in clean.items()))


# ---------------------------------------------------------------- the real-money switch
async def live_state():
    s = await db[STATE].find_one({"_id": "live"}) or {}
    return {"on": False, "by": None, "at": None, "off_why": None, "test_at": None, "test": None, **s, "strats": {k: bool((s.get("strats") or {}).get(k)) for k in STRATS}, "limits": {k: s.get(k, v) for k, v in LIVE_DEFAULTS.items()}}


async def practice_run(strat):
    """The latest practice trades of a strategy in a row that were perfect: closed, and every judged check passed. One fault starts the count again."""
    n = 0
    docs = [t async for t in db[COLL].find({"mode": TESTNET, "strat": strat}).sort("entry_ts", -1).limit(200)]
    for t in docs:
        if t.get("drill") or t.get("no_strike") or t["status"] in ("NEW", *ACTIVE):      # no_strike: never sent, the demo exchange lacks the option. Not a pass, not a fault
            continue
        ch = verify(t, await paper_of(t), docs) if t["status"] == "CLOSED" else []
        if t["status"] != "CLOSED" or not ch or any(c["ok"] is False for c in ch):
            break
        if t.get("kept"):                                               # Option Picks: the second look stopped the sale. Done right, but it proves no sale: it neither counts nor breaks the row
            continue
        n += 1
        if n >= PRACTICE[strat]:
            break
    return n


async def others_live():
    """Other bots of this site that are set to real money: they would trade the same account."""
    import autotrade
    import elite
    import straddle
    rows = [("Auto-Trade", (await autotrade.get_state())["mode"]), ("Elite 4 Edge", (await elite.get_state())["mode"])]
    rows += [(straddle.BOTS[k]["name"], (await straddle.get_state(k))["mode"]) for k in straddle.BOTS]
    return [n for n, m in rows if m == "LIVE"]


async def live_gates(user):
    """Everything that must be true before the switch can be turned on. Read again at the moment it is turned on."""
    import delta_broker
    s = await live_state()
    on = [k for k, v in s["strats"].items() if v]
    try:
        busy = await others_live()
    except Exception as e:
        busy = [f"could not be read ({str(e)[:60]})"]
    fresh = bool(s["test"] and s["test"].get("ok") and s["test_at"] and time.time() - s["test_at"] < TEST_HOURS * 3600)
    short = [STRATS[k] for k in on if await practice_run(k) < PRACTICE[k]]
    return [{"key": "strats", "name": "At least one strategy switched on, with its practice done", "ok": bool(on) and not short,
             "detail": ("Practice not finished: " + ", ".join(short)) if short else ", ".join(STRATS[k] for k in on) or "Switch a strategy on once its practice trades are done"},
            {"key": "2fa", "name": "Two-factor sign-in on your account", "ok": bool((user or {}).get("totp_enabled")), "detail": "Turn it on in System Audit, Security"},
            {"key": "key", "name": "Your real Delta key saved", "ok": bool(delta_broker.keys("LIVE")), "detail": "Auto-Trade page, Live box. Trading on, withdrawal off, best from a sub-account"},
            {"key": "test", "name": "Connection test passed in the last 24 hours", "ok": fresh, "detail": (s["test"] or {}).get("text") or "Reads your account and prices, sends no order"},
            {"key": "alone", "name": "No other bot of this site on real money", "ok": not busy, "detail": ", ".join(busy) if busy else "Checked now"}]


async def live_strat(strat, on, by):
    """Switch one strategy of the real-money mode. Off is always allowed; on needs its practice trades, and the main switch off."""
    if strat not in STRATS:
        raise ValueError("Unknown strategy")
    if on:
        if (await live_state())["on"]:
            raise ValueError("Turn real money off before adding a strategy")
        n = await practice_run(strat)
        if n < PRACTICE[strat]:
            raise ValueError(f"{STRATS[strat]}: {n} of {PRACTICE[strat]} perfect practice trades so far. It can be switched on after that")
    await db[STATE].update_one({"_id": "live"}, {"$set": {f"strats.{strat}": bool(on)}}, upsert=True)
    await event(f"Real money, {STRATS[strat]}: switched {'on' if on else 'off'} by {by}", "warn", False, LIVE)
    s = await live_state()
    if s["on"] and not any(s["strats"].values()):
        await live_off("no strategy is switched on")


async def live_on(user, confirm, code_ok, by):
    if (confirm or "").strip() != "LIVE":
        raise ValueError("Type LIVE to confirm")
    bad = [g["name"] for g in await live_gates(user) if not g["ok"]]
    if bad:
        raise ValueError("Still locked: " + "; ".join(bad))
    if not code_ok:
        raise ValueError("The two-factor code is not right. Enter the newest one")
    await db[STATE].update_one({"_id": "live"}, {"$set": {"on": True, "by": by, "at": iso(now_utc()), "off_why": None}}, upsert=True)
    s = await live_state()
    L = s["limits"]
    await event(f"REAL MONEY ON, turned on by {by}: {' and '.join(STRATS[k] for k, v in s['strats'].items() if v)}, ${L['capital']:,.0f} capital, at most {L['max_lots']} lots a leg, closes and turns off at a loss of ${L['capital'] * L['loss_pct'] / 100:,.0f}", "warn", True, LIVE)


async def live_off(why):
    """Off is always allowed and never needs a condition. An open real trade is still followed to its end by the rule."""
    if (await live_state())["on"]:
        await db[STATE].update_one({"_id": "live"}, {"$set": {"on": False, "off_why": why, "at": iso(now_utc())}}, upsert=True)
        await event(f"REAL MONEY OFF: {why}", "warn", True, LIVE)


async def live_limits(patch, by):
    if (await live_state())["on"]:
        raise ValueError("Turn real money off before changing its limits")
    clean = {}
    for k, v in (patch or {}).items():
        if k not in LIVE_BOUNDS:
            raise ValueError(f"Unknown limit: {k}")
        lo, hi = LIVE_BOUNDS[k]
        x = float(v)
        if not (math.isfinite(x) and lo <= x <= hi):
            raise ValueError(f"{k.replace('_', ' ')} must be between {lo:,} and {hi:,}")
        clean[k] = int(x) if k == "max_lots" else x
    if clean:
        await db[STATE].update_one({"_id": "live"}, {"$set": clean}, upsert=True)
        await event(f"Real-money limits changed by {by}: " + ", ".join(f"{k.replace('_', ' ')} {v:g}" for k, v in clean.items()), "info", False, LIVE)


async def live_test(by):
    """Reads only: the key, the balance, the plan's contracts and the time one request takes. No order is sent."""
    import delta_broker
    import optpicks as op
    out = {"ok": False}
    try:
        if not delta_broker.keys("LIVE"):
            raise RuntimeError("no real Delta key is saved")
        b = LiveBroker()
        try:
            bal = await b.balance()
            day = datetime.now(IST).date() + timedelta(days=1)
            ch = await op.chain(day)
            sym = min(ch, key=lambda s: abs(ch[s]["k"] - (ch[s].get("spot") or 0)))
            ref = await b.info(sym)
            await b.positions([ref])
            ms = []
            for _ in range(5):
                t0 = time.perf_counter()
                await b.book(sym)
                ms.append((time.perf_counter() - t0) * 1000)
            mid = sorted(ms)[2]
            out = {"ok": True, "available": round(bal["available"], 2), "ms": round(mid), "text": f"Passed. ${bal['available']:,.0f} free, one request takes about {mid:.0f} ms from this server"}
        finally:
            await b.close()
    except Exception as e:
        out["text"] = f"Failed: {str(e)[:160]}"
    await db[STATE].update_one({"_id": "live"}, {"$set": {"test": out, "test_at": time.time()}}, upsert=True)
    await event(f"Real account connection test by {by}: {out['text']}", "info" if out["ok"] else "warn", False, LIVE)
    return out


async def event(text, level="info", alert=False, mode=None):
    (log.warning if level != "info" else log.info)("optbot: %s", text)
    await db[EVENTS].insert_one({"at": iso(now_utc()), "text": text, "level": level, "mode": mode})
    if alert:
        try:
            import straddle
            straddle._dispatch(mode if mode in (TESTNET, LIVE) else "PAPER", "check it" if level != "info" else "update", text, NAME)
        except Exception as e:
            log.warning("optbot alert: %s", e)


async def save(t):
    t["updated"] = iso(now_utc())
    await db[COLL].replace_one({"_id": t["_id"]}, t, upsert=True)


# ---------------------------------------------------------------- orders
def coid(t, i, n, out=False):
    """At most 32 characters, the same for the same trade, leg and attempt."""
    return f"OB{hashlib.sha1(t['_id'].encode()).hexdigest()[:14]}{'X' if out else 'E'}{i}{n:03d}"


def _add(leg, key, avg_key, got, avg):
    n = leg.get(key, 0)
    if got:
        leg[avg_key] = ((leg.get(avg_key) or 0.0) * n + (avg if avg is not None else leg.get(avg_key) or 0.0) * got) / (n + got)
        leg[key] = n + got


async def _sync(t, b, leg, out):
    """After an order whose result is not known: what the exchange really holds. The average price is then the last quote (marked as estimated)."""
    held = abs((await b.positions([leg["ref"]])).get(leg["sym"], 0))
    have = leg.get("filled", 0) - leg.get("closed", 0)
    d = (have - held) if out else (held - have)
    if d > 0:
        _add(leg, "closed" if out else "filled", "out" if out else "in", d, leg.get("last_px"))
        leg["estimated"] = True


async def _work(t, b, i, slip, until, out=False):
    """Fill one leg (or close it) with immediate-or-cancel orders at the touch plus an allowance, re-priced from a fresh book each time."""
    leg = t["legs"][i]
    buy = (leg["side"] == "BUY") != out
    want = (lambda: leg.get("filled", 0) - leg.get("closed", 0)) if out else (lambda: leg["lots"] - leg.get("filled", 0))
    same, tries = 0, 0
    while want() > 0:
        if until is not None and time.monotonic() > until and tries:
            return False
        tries += 1
        n = leg["tries"] = leg.get("tries", 0) + 1
        try:
            bk = await b.book(leg["sym"])
            side = bk["sell"] if buy else bk["buy"]
            best = side[0][0] if side else None
            leg["last_px"] = best if best is not None else leg.get("last_px")
            if out and not buy and (best < WING_WORTHLESS if best is not None else tries > 3):
                leg["left"] = True                                      # the rule leaves a worthless wing to expire (and so must one that nobody bids for)
                return True
            if best is None and not (out and buy and tries > 5):
                raise RuntimeError("nobody is " + ("selling" if buy else "buying") + " this option now")
            px = None if out and buy and tries > 5 else sx.tick_round(best * (1 + slip / 100) if buy else best * (1 - slip / 100), leg["ref"]["tick"], "up" if buy else "down")
            if px is not None:
                px = max(px, leg["ref"]["tick"])
            leg["coid"] = coid(t, i, n, out)
            await save(t)                                               # the id is stored before the order leaves
            leg.setdefault("sent_ts", time.time())
            o = await b.place(leg["ref"], "buy" if buy else "sell", want(), px, "ioc", reduce_only=out, coid=leg["coid"])
            _add(leg, "closed" if out else "filled", "out" if out else "in", o["filled"], o["avg"])
            if o["filled"]:
                leg["out_ts" if out else "in_ts"] = time.time()
                if o.get("latency_ms") is not None:
                    leg["ms"] = round(o["latency_ms"])
            same = 0
        except Exception as e:
            msg = str(e)[:160]
            same = same + 1 if msg == leg.get("note") else 1
            leg["note"] = msg
            try:
                await _sync(t, b, leg, out)
            except Exception as e2:
                log.warning("optbot sync %s: %s", leg["sym"], e2)
            if same >= 4 and not out:                                   # the exchange keeps refusing the entry: stop asking
                await save(t)
                return False
        await save(t)
        if want() > 0:
            await _WAIT(min(5.0, 0.5 * tries))
        if out and until is not None and time.monotonic() > until:
            return False
    leg.pop("note", None)
    return True


class NoStrike(RuntimeError):
    """The demo exchange does not list the option, or a near stand-in. Nothing was sent."""


async def stand_in(t, b):
    """The practice exchange lists fewer strikes than the real one. A contract it does not have is replaced by the nearest it has: for insurance always one
    further out than the sold option. A sold option on the demo's last strike moves one strike in, so its insurance has a place. Practice only, and written on the leg. A sold option without a near stand-in stops the entry."""
    have = await b.listed(t["expiry"])
    names = set(have)
    sold = {x["type"]: x["k"] for x in t["legs"] if x["side"] == "SELL"}
    cover = {x["type"] for x in t["legs"] if x["side"] == "BUY"}
    beyond = lambda ty, k: any(ty == u and (j < k if ty == "P" else j > k) for u, j in have.values())      # is there a strike left for the insurance?
    for x in sorted(t["legs"], key=lambda x: x["side"] != "SELL"):      # the sold options first: the insurance is placed around them
        room = x["side"] == "BUY" or x["type"] not in cover or beyond(x["type"], x["k"])
        if x["sym"] in names and room:
            continue
        ks = [(k, s) for s, (ty, k) in have.items() if ty == x["type"] and (x["side"] == "BUY" or ty not in cover or beyond(ty, k))]
        if x["side"] == "BUY":
            ks = [(k, s) for k, s in ks if (k < sold[x["type"]] if x["type"] == "P" else k > sold[x["type"]])]
        best = min(ks, key=lambda c: abs(c[0] - x["k"])) if ks else None
        if best is None or (x["side"] == "SELL" and abs(best[0] - x["k"]) > 0.01 * t["spot"]):
            raise NoStrike(f"the demo exchange does not have {x['sym']} or anything near it")
        x["instead_of"] = x["k"]
        x["sym"], x["k"] = best[1], best[0]
        if x["side"] == "SELL":
            sold[x["type"]] = x["k"]


async def second_look(t, b):
    """Option Picks between 17:02 and 17:03: the protection is bought, now wait for the rule's second look. True: sell (the sold legs are the rule's of 17:03). False: sell nothing, keep the protection."""
    while True:
        d = await db[cb.COLL].find_one({"_id": t["paper_id"]}) or {}
        z = d.get("sold")
        if z or d.get("rule") or d.get("status") == "kept" or time.time() > t["sell_ts"] + LOOK_SEC:
            break
        await _WAIT(0.3)
    why = None if z else d.get("why2") or "no second look at the prices came at 17:03"
    if z:
        for x in t["legs"]:
            o = z["put" if x["type"] == "P" else "call"]
            if x["side"] == "SELL" and x["sym"] != o["sym"] and x.get("instead_of") != o["k"]:       # BTC moved: another strike is the nearest now
                x.pop("instead_of", None)
                x.update(sym=o["sym"], k=o["k"], moved=True)
            if x["side"] == "SELL":
                x["rule"] = o.get("bid")
        t["spot"] = z["price"]
        wing = {x["type"]: x["k"] for x in t["legs"] if x["side"] == "BUY"}
        new = [x for x in t["legs"] if x.pop("moved", None)]
        if new and t["mode"] == TESTNET:
            have = await b.listed(t["expiry"])
            for x in new:
                if x["sym"] not in have:
                    ks = [(abs(k - x["k"]), k, s) for s, (ty, k) in have.items() if ty == x["type"] and (k > wing["P"] if ty == "P" else k < wing["C"]) and abs(k - x["k"]) <= 0.01 * t["spot"]]
                    if not ks:
                        why, t["no_strike"] = f"the demo exchange does not have {x['sym']} or anything near it", True
                        break
                    x["instead_of"], (_, x["k"], x["sym"]) = x["k"], min(ks)
        if why:
            pass
        elif any(not (x["k"] > wing["P"] if x["type"] == "P" else x["k"] < wing["C"]) for x in t["legs"] if x["side"] == "SELL"):
            why = "BTC moved past the protection before the sale"
        elif new:
            for x, ref in zip(new, await asyncio.gather(*(b.info(x["sym"]) for x in new))):
                x["ref"] = ref
            if any((await b.positions([x["ref"] for x in new])).values()):
                why = "another position is already open on the option to sell"
            await asyncio.gather(*(b.set_leverage(x["ref"], t["lev"]) for x in new))
    await save(t)
    if why is None:
        return True
    t["legs"] = [x for x in t["legs"] if x["side"] == "BUY"]
    done = max(x.get("in_ts") or 0 for x in t["legs"])
    t.update(status="OPEN", kept=True, why=f"Nothing sold: {why[0].lower()}{why[1:]}. The protection stays until 17:30", opened_ts=time.time(), delay_in=round(done - t["entry_ts"], 1), work_in=round(done - t["seen_ts"], 2))
    await save(t)
    await event(f"{t['name']} {t['expiry']}: {t['why'][0].lower()}{t['why'][1:]}", "info", True, t["mode"])
    return False


async def enter(t, b, cfg):
    """Insurance first, then the sold options together. All of it, or none of it. Everything that can be asked at the same moment is."""
    if t["mode"] == TESTNET:
        try:
            await stand_in(t, b)
        except NoStrike as e:
            t.update(status="SKIPPED", no_strike=True, why=f"{str(e)[0].upper()}{str(e)[1:]}. It does not change the count of demo trades")
            await save(t)
            await event(f"{t['name']} {t['expiry']} ({MODE_NAME[TESTNET].lower()}): skipped. {t['why']}", "warn", True, TESTNET)
            return
    for x, ref in zip(t["legs"], await asyncio.gather(*(b.info(x["sym"]) for x in t["legs"]))):
        x["ref"] = ref
    refs = [x["ref"] for x in t["legs"]]
    held, bal, resting = await asyncio.gather(b.positions(refs), b.balance(), b.open_orders(refs))
    if any(held.values()) or resting:
        t.update(status="SKIPPED", why="Another position or order is already open on these contracts in this account: the bot never mixes with it")
        await save(t)
        await event(f"{t['name']} {t['expiry']}: skipped. {t['why']}", "warn", True, t["mode"])
        return
    if t["mode"] == LIVE:                                               # real money: the owner's size, or no trade at all. It is never squeezed into what happens to be free
        share, why = live_size(t, cfg["live"], bal["available"])
        if share is None:
            t.update(status="SKIPPED", why=why)
            await save(t)
            await event(f"{t['name']} {t['expiry']}: skipped. {why}", "warn", True, LIVE)
            return
    else:
        share, why = fit(t["legs"], t["spot"], t["lev"], bal["available"] if bal else None, cfg["max_lots"],
                         (cfg["practice_capital"] / t["paper_capital"], f"${cfg['practice_capital']:,.0f} of practice capital") if t["mode"] == TESTNET and t.get("paper_capital") and not t.get("drill") else None)
    if share != 1:
        for x in t["legs"]:
            x["lots"] = max(1 if x["side"] == "BUY" else 0, int(math.floor(x["lots"] * share + 1e-9)))
        t["cut"] = {"share": round(share, 4), "why": why}
    if any(x["lots"] < 1 for x in t["legs"]):
        t.update(status="SKIPPED", why=f"Too small for one lot: {why}")
        await save(t)
        await event(f"{t['name']} {t['expiry']}: skipped. {t['why']}", "warn", True, t["mode"])
        return
    await asyncio.gather(*(b.set_leverage(x["ref"], t["lev"]) for x in t["legs"] if x["side"] == "SELL"))
    t["status"] = "ENTERING"
    await save(t)
    for side in ("BUY", "SELL"):
        idx = [i for i, x in enumerate(t["legs"]) if x["side"] == side]
        if not idx:
            continue
        if side == "SELL" and t.get("sell_ts") and not await second_look(t, b):
            return
        ok = await asyncio.gather(*(_work(t, b, i, max(cfg["slip_pct"], WING_SLIP) if side == "BUY" else cfg["slip_pct"], time.monotonic() + ENTRY_SEC) for i in idx))
        if not all(ok):
            bad = "; ".join(f"{t['legs'][i]['side']} {t['legs'][i]['sym']}: {t['legs'][i].get('filled', 0)} of {t['legs'][i]['lots']} lots" + (f" ({t['legs'][i]['note']})" if t["legs"][i].get("note") else "")
                            for i, k in zip(idx, ok) if not k)
            await event(f"{t['name']} {t['expiry']}: the entry could not be filled whole. {bad}. Closing what was filled", "warn", True, t["mode"])
            await leave(t, b, "Entry not filled", failed=f"Entry not filled whole: {bad}")
            return
    done = max(x.get("in_ts") or 0 for x in t["legs"])
    t.update(status="OPEN", opened_ts=time.time(), delay_in=round(done - (t.get("sell_ts") or t["entry_ts"]), 1), work_in=round(done - t["seen_ts"], 2))
    await save(t)
    await event(f"{t['name']} {t['expiry']}: opened, {max(x['lots'] for x in t['legs']):,} lots, all {len(t['legs'])} legs filled {_dur(t['delay_in'])} after the rule's entry time. "
                f"Premium ${credit(t, 'in'):,.2f} against ${credit(t, 'rule'):,.2f} by the rule", "info", True, t["mode"])


async def leave(t, b, reason, failed=None, exit_ts=None):
    """Close everything: buy the sold options back first, then sell the insurance. Keeps trying until nothing is held."""
    entry_cut = t["status"] in ("NEW", "ENTERING")
    t.update(status="CLOSING", exit=reason, exit_rule_ts=exit_ts)
    if failed:
        t["failed"] = failed
    await save(t)
    for x in t["legs"]:                                                 # start from what the exchange holds, not from what we think
        if x.get("ref"):
            held = (await b.positions([x["ref"]])).get(x["sym"], 0)
            want = 1 if x["side"] == "BUY" else -1
            real = max(0, held * want)
            have = x.get("filled", 0) - x.get("closed", 0)
            if real > have:                                             # more than the bot opened: a lost fill of a cut-off entry, else someone else's trade, which is never touched
                real = min(real, x["lots"] - x.get("closed", 0)) if entry_cut else have
            if real != have:
                x["note"] = f"the exchange holds {real} lots, the bot expected {x.get('filled', 0) - x.get('closed', 0)}"
                if real > x.get("filled", 0) - x.get("closed", 0):
                    x["filled"], x["in"] = real + x.get("closed", 0), x.get("in") if x.get("in") is not None else x.get("last_px")
                else:
                    x["closed"], x["out"] = x.get("filled", 0) - real, x.get("out") if x.get("out") is not None else x.get("last_px")
    for side in ("SELL", "BUY"):
        idx = [i for i, x in enumerate(t["legs"]) if x["side"] == side and x.get("filled", 0) > x.get("closed", 0)]
        if idx and not all(await asyncio.gather(*(_work(t, b, i, EXIT_SLIP, time.monotonic() + 60, out=True) for i in idx))):
            t["stuck"] = t.get("stuck", 0) + 1
            await save(t)
            if t["stuck"] in (1, 5, 20):
                await event(f"{t['name']} {t['expiry']}: closing is not finished yet, still trying", "warn", True, t["mode"])
            return False                                                # stays CLOSING: the next pass goes on
    t["closed_ts"] = time.time()
    if exit_ts:
        t["delay_out"] = round(max([x.get("out_ts") or 0 for x in t["legs"] if x["side"] == "SELL"] or [0]) - exit_ts, 1)
    if any(x.get("left") for x in t["legs"]):
        for x in t["legs"]:
            if x.get("left"):
                x["out"] = ((x.get("out") or 0.0) * x.get("closed", 0)) / (x.get("filled") or 1)
    finish(t)
    t["status"] = "FAILED" if t.get("failed") else "CLOSED"
    await save(t)
    _BROKERS.pop(t["_id"], None)
    await b.close()
    if t["mode"] == LIVE and t.get("failed"):
        await live_off(f"{t['name']} {t['expiry']}: {t['failed']}")
    await event(f"{t['name']} {t['expiry']}: closed ({reason}). Net {'−' if t['net'] < 0 else '+'}${abs(t['net']):,.2f}", "warn" if t.get("failed") else "info", True, t["mode"])
    return True


async def settle(t, b):
    """After the expiry: the exchange has settled every option by itself. Read its price and write the result."""
    px = None
    for x in t["legs"]:
        px = (await b.info(x["sym"])).get("settle") or px
    if px is None:
        if t["status"] != "SETTLING":
            t["status"] = "SETTLING"
            await save(t)
        return
    for x in t["legs"]:
        open_ = x.get("filled", 0) - x.get("closed", 0)
        if open_ > 0:
            worth = max(x["k"] - px, 0.0) if x["type"] == "P" else max(px - x["k"], 0.0)
            _add(x, "closed", "out", open_, worth)
            x["settled"] = True
    t.update(settle=px, exit="Settled 17:30", closed_ts=time.time())
    finish(t)
    t["status"] = "FAILED" if t.get("failed") else "CLOSED"
    await save(t)
    _BROKERS.pop(t["_id"], None)
    await b.close()
    await event(f"{t['name']} {t['expiry']}: settled at {px:,.1f}. Net {'−' if t['net'] < 0 else '+'}${abs(t['net']):,.2f}", "info", True, t["mode"])


# ---------------------------------------------------------------- money
def credit(t, key):
    """Premium taken less premium paid, in dollars, at the bot's fills ("in") or at the rule's prices ("rule"), on the bot's lots."""
    return sum((1 if x["side"] == "SELL" else -1) * (x.get(key) or 0.0) * (x.get("filled", 0) or x["lots"]) * CV for x in t["legs"])


def finish(t):
    """Gross, fees and net from the bot's own fills, with Delta's fee rule and GST."""
    day, gross, fees = date.fromisoformat(t["expiry"]), 0.0, 0.0
    for x in t["legs"]:
        q = x.get("filled", 0) * CV
        if not q:
            continue
        i, o = x.get("in") or 0.0, x.get("out") or 0.0
        gross += (i - o if x["side"] == "SELL" else o - i) * q
        fees += sp.fee1(i, t["spot"], x.get("taker"), x.get("cap"), day) * q
        if not x.get("left"):
            fees += sp.fee1(o, t["settle"] if x.get("settled") else t["spot"], x.get("taker"), x.get("cap"), day) * q
    t.update(gross=round(gross, 2), fees=round(fees, 2), net=round(gross - fees, 2))


async def mark_now(t, b):
    """What closing would bring now, from the same exchange's book: the P&L while the trade is open (entry fees paid)."""
    v = 0.0
    for x in t["legs"]:
        bk = await b.book(x["sym"])
        side = bk["sell"] if x["side"] == "SELL" else bk["buy"]
        px = side[0][0] if side else 0.0
        x["now"] = px
        v += (1 if x["side"] == "SELL" else -1) * ((x.get("in") or 0.0) - px) * x.get("filled", 0) * CV
    day = date.fromisoformat(t["expiry"])
    return round(v - sum(sp.fee1(x.get("in") or 0.0, t["spot"], x.get("taker"), x.get("cap"), day) * x.get("filled", 0) * CV for x in t["legs"]), 2)


def _dur(s):
    s = int(round(s or 0))
    return f"{s} s" if s < 90 else f"{s // 60} min {s % 60:02d} s"


# ---------------------------------------------------------------- the checks shown on the page
def verify(t, paper=None, others=()):
    """The cross-check of one bot trade against the written rule and against the paper trade. Pure. ok: True, False, or None (not known yet)."""
    out = []
    add = lambda name, ok, detail: out.append({"name": name, "ok": ok, "detail": detail})
    p, r = paper or {}, (paper or {}).get("rule") or {}
    practice = t["mode"] == TESTNET                                     # that exchange makes its own option prices: they are shown, not judged
    own = ". The practice exchange has its own prices, so this is for information" if practice else ""
    if t["strat"] == "solo" and p.get("btc_now") and p.get("btc_30d"):
        chg = p["btc_now"] / p["btc_30d"] - 1
        mt = "Up" if chg > 0.05 else "Down" if chg < -0.05 else "Range"
        want = solo.TABLE[p["check"]].get(mt)
        add("Right trade for the market", want == t["kind"], f"BTC {chg:+.1%} over 30 days = {mt}: the table says {solo.KINDS[want]['name'] if want else 'no trade'}")
        if p.get("version") == solo.VERSION and not t.get("drill"):     # the five safety rules, worked out again here (owner, 31 Dec 2026 and 1 Jan 2027)
            k, bad = t["kind"], []
            if k != "day_range" and not (p.get("dvol") is not None and p["dvol"] < 70):
                bad.append("the volatility index is not under 70")
            if k in ("night", "down") and p.get("pay") is not None and p["pay"] < 0.001:
                bad.append("the strangle pays under 0.10%")
            if k.startswith("day_"):
                half = p.get("off_high") is None or p["off_high"] > -0.01
                if (p.get("part") == 0.5) != half:
                    bad.append("the lots should be " + ("half" if half else "full"))
                b, s_ = next((x["k"] for x in t["legs"] if x["side"] == "BUY"), None), next((x["k"] for x in t["legs"] if x["side"] == "SELL"), None)
                if b and s_ and s_ - b < 0.004 * t["spot"]:
                    bad.append("the protection is too close")
            lost = worst_jump(t, p)
            cap = (p.get("settings") or {}).get("capital")
            if lost is not None and cap and lost > cap * 0.10 * (p.get("part") or 1.0) * 1.03:      # 3%: the prices of the orders are not the prices the lots were made from
                bad.append(f"a 10% jump could cost ${lost:,.0f}, more than the loss limit")
            add("Safety rules kept", not bad, "; ".join(bad) if bad else "volatility, premium, lots and the loss limit are inside the five rules")
    elif t["strat"] == "picks" and not t.get("drill"):                  # the three price checks, worked out again here from the stored prices, at 17:01 and at 17:03 (owner, 31 Dec 2026)
        def fails(v):
            P, C = (v or {}).get("put") or {}, (v or {}).get("call") or {}
            pb, cbid, m = P.get("bid") or 0.0, C.get("bid") or 0.0, (P.get("mark") or 0.0) + (C.get("mark") or 0.0)
            return [w for w, ok in (("put under $10", pb >= 10), ("buyers under 85%", m > 0 and (pb + cbid) / m >= 0.85 - 1e-9), ("cheaper side under 15%", pb + cbid > 0 and min(pb, cbid) / (pb + cbid) >= 0.15 - 1e-9)) if not ok]
        first = fails(p.get("signal"))
        add("TRADE was right at 17:01", not first, ", ".join(first) or "the three price checks passed")
        if t.get("kept"):
            add("Nothing sold after the second look", not any(x["side"] == "SELL" for x in t["legs"]), t.get("why") or "")
        elif t.get("opened_ts") or t["status"] in ("OPEN", "CLOSED"):
            second = fails(p.get("sold"))
            add("Second look at 17:03 passed", not second, ", ".join(second) or "the three price checks passed again")
    elif t["strat"] == "fly" and not t.get("drill"):
        e = datetime.fromtimestamp(t["entry_ts"], IST)
        add("Right day and time", e.weekday() == 4 and (e.hour, e.minute) == (21, 30), e.strftime("%A %H:%M IST"))
        if p.get("version") == sp.VERSION:                              # the two checks, worked out again here in another way (owner, 1 Jan 2027)
            z, bad = p.get("prem") or {}, []
            if p.get("rv30") is None or p["rv30"] > 0.552:
                bad.append("the week is volatile")
            iv = (z["put"] + z["call"]) / (0.797885 * z["spot"] * math.sqrt(z["hours"] / 8760.0)) if z.get("put") and z.get("call") and z.get("spot") and z.get("hours") else None      # the short formula for options at BTC's price
            if iv is None or not p.get("dvol") or iv * 100 / p["dvol"] < 0.695:
                bad.append("the premium is thin")
            add("Safety rules kept", not bad, "; ".join(bad) if bad else f"calm week, and the IV is {iv * 100 / p['dvol']:.0%} of the volatility index")
    if t.get("listed"):
        want = pick(t["kind"], t["spot"], t["listed"])
        if t["kind"] == "picks":                                        # the protection was chosen a minute before the sale, at BTC's price of that moment
            want = [x for x in want if x[0] == "SELL" and not t.get("kept")] + [x for x in pick("picks", t.get("spot_buy") or t["spot"], t["listed"]) if x[0] == "BUY"]
        got = {(x["side"], x["type"]): x.get("instead_of") or x["k"] for x in t["legs"]}         # what the bot was told to trade
        miss = [f"{s} {ty} {k:,.0f}, sent {got.get((s, ty)) or 0:,.0f}" for s, ty, k in want if k is not None and got.get((s, ty)) != k]
        add("Strikes are the rule's", not miss, "found again from Delta's strike list: same" if not miss else "the rule's nearest strike: " + "; ".join(miss))
    swapped = [f"{x['k']:,.0f} for {x['instead_of']:,.0f} {'put' if x['type'] == 'P' else 'call'}" for x in t["legs"] if x.get("instead_of")]
    if swapped:
        add("Stand-in strikes", None, "the demo exchange does not list every strike: " + ", ".join(swapped))
    if t["strat"] in ("solo", "picks") and not t.get("drill"):
        both = [o for o in others if o["_id"] != t["_id"] and (o["strat"] == "solo" or t["strat"] == "picks") and o["mode"] == t["mode"] and o.get("opened_ts") and o["opened_ts"] < (t.get("closed_ts") or 9e18) and (o.get("closed_ts") or 9e18) > (t.get("opened_ts") or 9e18)]
        add("One trade at a time", not both, ("no other trade of the plan was open" if t["strat"] == "solo" else "no other strategy was in a trade") if not both else f"{both[0]['name']} was open at the same time")
    buys, sells = [x for x in t["legs"] if x["side"] == "BUY"], [x for x in t["legs"] if x["side"] == "SELL"]
    full = all(x.get("filled", 0) == x["lots"] for x in t["legs"])
    if t["status"] not in ("MISSED", "SKIPPED"):
        add("Every leg filled", full, ", ".join(f"{x['side'].lower()} {x['k']:,.0f} {'put' if x['type'] == 'P' else 'call'} {x.get('filled', 0):,}/{x['lots']:,}" for x in t["legs"]))
        if buys and sells and all(x.get("in_ts") for x in buys) and all(x.get("sent_ts") for x in sells):
            add("Insurance bought before selling", max(x["in_ts"] for x in buys) <= min(x["sent_ts"] for x in sells), "the wings were filled before the first sell order was sent")
    if t.get("delay_in") is not None and not t.get("drill"):
        lim = {"fly": 420, "picks": 60}.get(t["strat"], 180)
        add("Entered on time", t["delay_in"] <= lim, f"{_dur(t['delay_in'])} after the rule's time (limit {_dur(lim)}" + ("; the rule's own 5-minute price is known at 21:35)" if t["strat"] == "fly" else ")"))
    if full and all(x.get("rule") is not None for x in t["legs"]):
        a, z = credit(t, "in"), credit(t, "rule")
        add("Entry price against the rule", None if practice else a >= z - 0.10 * abs(z), f"${a:,.2f} got, ${z:,.2f} by the rule ({(a / z - 1) * 100 if z else 0:+.1f}%)" + own)
    if t.get("recon"):
        add("Positions match", t["recon"]["ok"], t["recon"]["text"])
    if t["status"] == "CLOSED" and not t.get("drill"):
        if r.get("exit") or p.get("status") == "closed":
            same = ("Settle" in str(t.get("exit"))) == ("Settle" in str(r.get("exit")))
            add("Closed for the rule's reason", same, f"bot: {t.get('exit')}; rule: {r.get('exit')}" + (f", {_dur(t['delay_out'])} later" if t.get("delay_out") is not None else ""))
        if r.get("net") is not None:
            pl = max([x["lots"] for x in (plan_of(t["strat"], p) or {"legs": [{"lots": 0}]})["legs"]])
            mine = max(x["lots"] for x in t["legs"])
            ref = r["net"] * mine / pl if pl else None
            if ref is not None:
                gap, room = t["net"] - ref, max(5.0, 0.15 * abs(credit(t, "rule")))
                add("Result against the paper trade", None if practice else abs(gap) <= room, f"${t['net']:+,.2f} by the bot, ${ref:+,.2f} on paper at the same lots (difference ${gap:+,.2f})" + own)
    return out


# ---------------------------------------------------------------- the loop
async def listed(expiry):
    """Delta's strike list of an expiry, for the independent strike check."""
    import optpicks as op
    out = {"P": [], "C": []}
    for x in (await op.chain(date.fromisoformat(expiry))).values():
        out[x["type"]].append(x["k"])
    return {k: sorted(v) for k, v in out.items()}


async def start_trade(plan, mode, cfg, now_ts, drill=False):
    t = {"_id": f"{plan['strat']}:{plan['paper_id']}:{mode}", "mode": mode, **plan, "legs": [dict(x) for x in plan["legs"]], "status": "NEW", "seen_ts": now_ts, "created": iso(now_utc()), "drill": drill}
    late = now_ts - plan["entry_ts"]
    if not drill and late > WINDOW[plan["strat"]]:
        t.update(status="MISSED", why=f"The bot saw this trade {_dur(late)} after its entry time. It never enters late")
        await db[COLL].insert_one(t)
        await event(f"{t['name']} {t['expiry']} ({MODE_NAME[mode].lower()}): missed. {t['why']}", "warn", mode != CHECK, mode)
        return t
    await db[COLL].insert_one(t)                                        # written first: a second pass can never open it again
    strikes = asyncio.ensure_future(listed(t["expiry"]))                # only for the check afterwards: the orders do not wait for it
    try:
        await enter(t, broker_for(t), cfg)
    except Exception as e:
        log.exception("optbot entry failed")
        if any(x.get("filled") for x in t["legs"]) or t["status"] in ("ENTERING", "CLOSING"):
            await leave(t, broker_for(t), "Error at the entry", failed=str(e)[:200])
        else:
            t.update(status="FAILED", failed=str(e)[:200], why=str(e)[:200])
            await save(t)
            if mode == LIVE:
                await live_off(f"{t['name']} {t['expiry']}: {t['why']}")
            await event(f"{t['name']} {t['expiry']} ({MODE_NAME[mode].lower()}): not opened. {t['why']}", "warn", mode != CHECK, mode)
    try:
        t["listed"] = await strikes
        await save(t)
    except Exception as e:
        log.warning("optbot strike list: %s", e)
    return t


async def paper_of(t):
    if t["strat"] == "picks":                                           # Closing Bell's record, in the words of the two other paper bots: open until Delta has settled
        d = await db[cb.COLL].find_one({"_id": t["paper_id"]})
        over = d and d.get("settle") is not None
        return d and {**d, "status": "closed" if over else "open", "rule": {"exit": "Settled 17:30" if over else None, "net": d.get("net")}}
    return await db[solo.COLL if t["strat"] == "solo" else sp.COLL].find_one({"_id": t["paper_id"]})


async def follow(t, now_ts, cfg):
    """One pass over a trade that is not finished."""
    b = broker_for(t)
    day = date.fromisoformat(t["expiry"])
    tx, tc = mp.expiry_ts(day), mp.close_ts(day)
    if t["status"] in ("NEW", "ENTERING"):                              # only seen here after a restart in the middle of an entry
        if any(not x.get("ref") for x in t["legs"]):
            t.update(status="FAILED", failed="The server restarted before the first order", why="The server restarted before the first order")
            return await save(t)
        return await leave(t, b, "Restart during the entry", failed="The server restarted in the middle of the entry")
    if now_ts >= tx + 5:
        return await settle(t, b)
    if t["status"] == "CLOSING":
        return await leave(t, b, t.get("exit") or "Close", t.get("failed"), t.get("exit_rule_ts"))
    if t["status"] == "OPEN":
        if t.get("drill"):                                              # a rehearsal is closed by its own code: here only after a restart in the middle of it
            return await leave(t, b, "Rehearsal over", failed="The server restarted during the rehearsal")
        p = await paper_of(t) or {}
        r = p.get("rule") or {}
        if p.get("status") == "closed" and "Settle" not in str(r.get("exit")):
            return await leave(t, b, str(r.get("exit")), exit_ts=r.get("exit_ts"))
        ends = p.get("close_at") or p.get("close")
        if t.get("close_ts") and ends and ends < t["close_ts"]:         # the rule's last buy-back was moved earlier while the trade is open (29 Dec 2026: 17:04 -> 16:55): the bot follows it
            t["close_ts"] = ends
            await save(t)
        if t.get("close_ts") and now_ts >= t["close_ts"]:               # the last close (16:55; a Saturday Fly from before 30 Dec 2026: 17:04) is a time, not a price: the bot does not wait for the paper bot, as the rule says
            return await leave(t, b, mp.late_exit(t["close_ts"]), exit_ts=t["close_ts"])
        if not t["hold"] and not t.get("close_ts") and now_ts > tc + 240:                         # the paper bot should have closed it at 16:45: do not wait for it
            return await leave(t, b, "Close 16:45 (safety: the paper bot was late)", exit_ts=tc)
        if time.time() - t.get("recon_ts", 0) >= RECON:
            t["recon_ts"] = time.time()
            held = await b.positions([x["ref"] for x in t["legs"]])
            bad = [f"{x['sym']}: {held.get(x['sym'], 0):+,} held, {(1 if x['side'] == 'BUY' else -1) * x['filled']:+,} expected" for x in t["legs"] if held.get(x["sym"], 0) != (1 if x["side"] == "BUY" else -1) * x["filled"]]
            t["bad_n"] = t.get("bad_n", 0) + 1 if bad else 0
            t["recon"] = {"ok": not bad, "text": "; ".join(bad) if bad else "the exchange holds exactly what the bot opened", "at": iso(now_utc())}
            if t["bad_n"] == 2:
                await event(f"{t['name']} {t['expiry']}: positions differ. {t['recon']['text']}. Someone may have traded these contracts by hand", "warn", True, t["mode"])
            if t["bad_n"] == 2 and t["mode"] == LIVE:
                await live_off("the positions on Delta differ from the bot's: check the account")
            t["pnl_now"] = await mark_now(t, b)
            if t["mode"] == LIVE:
                L = (await live_state())["limits"]
                lim = L["capital"] * L["loss_pct"] / 100
                t["loss_n"] = t.get("loss_n", 0) + 1 if t["pnl_now"] <= -lim else 0
                if t["loss_n"] >= 2:                                    # twice in a row: one empty order book must not close a good trade
                    await live_off(f"loss limit of ${lim:,.0f} reached")
                    return await leave(t, b, f"Loss limit ${lim:,.0f}")
            await save(t)
    return None


_LOCKS = {}


async def _one(key, coro_fn):
    lk = _LOCKS.setdefault(key, asyncio.Lock())
    if lk.locked():
        return                                                          # the previous pass is still working on this trade
    async with lk:
        try:
            await coro_fn()
            HEARTBEAT["error"] = None
        except Exception as e:
            log.warning("optbot %s: %s", key, e)
            HEARTBEAT["error"] = f"{key}: {str(e)[:120]}"


async def _follow(tid, now_ts, cfg):
    t = await db[COLL].find_one({"_id": tid})                           # read again inside the lock: another pass or the stop button may have finished it
    if t and t["status"] in ("NEW", *ACTIVE):
        await follow(t, now_ts, cfg)


_TASKS = set()


async def step(now_ts=None, wait=True):
    """One pass. wait=False (the loop): each trade works in its own task, so a slow entry of one never delays the exit of another."""
    now_ts = now_ts or time.time()
    cfg = await settings()
    live = await live_state()
    cfg["live"] = live["limits"]
    jobs = []
    async for t in db[COLL].find({"status": {"$in": ["NEW", *ACTIVE]}}, {"_id": 1}):
        jobs.append(_one(t["_id"], lambda i=t["_id"]: _follow(i, now_ts, cfg)))
    today = datetime.fromtimestamp(now_ts, IST).date().isoformat()
    for strat, coll, q in (("solo", solo.COLL, {"status": "open"}), ("picks", cb.COLL, {"_id": today, "wings": {"$exists": True}, "settle": {"$exists": False}}), ("fly", sp.COLL, {"status": "open"})):
        async for d in db[coll].find(q):
            plan = plan_of(strat, d) if strat == "picks" or (d.get("legs") and (d.get("rule") or {}).get("fills")) else None
            if not plan:
                continue
            for m in [m for m, on in ((CHECK, cfg["check"]), (TESTNET, cfg["demo"][strat]), (LIVE, live["on"] and live["strats"][strat])) if on]:
                tid = f"{strat}:{d['_id']}:{m}"
                if not await db[COLL].find_one({"_id": tid}, {"_id": 1}):
                    jobs.append(_one(tid, lambda plan=plan, m=m: start_trade(plan, m, cfg, now_ts)))
    if wait:
        await asyncio.gather(*jobs)
    else:
        for j in jobs:
            k = asyncio.ensure_future(j)
            _TASKS.add(k)
            k.add_done_callback(_TASKS.discard)


def pace(now_ts):
    """Seconds to the next look. Closing Bell never touches the order code (it cannot wake this bot), so from 17:02 to 17:03:20 the bot looks twice a second by itself."""
    T = cb.times(datetime.fromtimestamp(now_ts, IST).date())
    return 0.5 if T["buy"] - 3 <= now_ts <= T["sell"] + 20 else PACE


async def loop():
    await asyncio.sleep(20)
    while True:
        try:
            await step(wait=False)
            HEARTBEAT["computed_at"] = iso(now_utc())
        except Exception as e:
            HEARTBEAT["error"] = str(e)[:160]
            log.exception("optbot step failed")
        try:
            await asyncio.wait_for(WAKE.wait(), pace(time.time()))
        except asyncio.TimeoutError:
            pass
        WAKE.clear()


# ---------------------------------------------------------------- rehearsal and controls
async def rehearse(mode, by, strat="solo", lots=None):
    """The bot's own entry and exit, now, with the strikes the rule would take now. CHECK: at the paper size on the real order book. TESTNET: 1 lot."""
    import optpicks as op
    if mode not in (CHECK, TESTNET) or strat not in STRATS:             # never with real money
        raise ValueError("Unknown rehearsal")
    if mode == TESTNET:
        import delta_broker
        if not delta_broker.keys("TESTNET"):
            raise ValueError("No practice (testnet) API key is connected yet. Add it on the Auto-Trade page first")
    now = datetime.now(IST)
    mn = await mp.market_now()
    if strat == "solo":
        kind = {"Up": "day_up", "Range": "night", "Down": "down"}.get(mn.get("market"))
        if not kind:
            raise ValueError("The market type is not known yet, try again in a minute")
        day = now.date() + timedelta(days=1 if now.hour >= 16 or kind in ("night", "down") else 0)
        cfg = await solo.settings()
        lev = cfg[solo.KINDS[kind]["lev"]]
        cap = cfg["capital"]
        name = solo.KINDS[kind]["name"]
    elif strat == "picks":
        kind, day = "picks", now.date() + timedelta(days=1 if now.hour >= 16 else 0)
        cfg = await cb.settings()
        lev, cap, name = cfg["leverage"], cfg["capital"], STRATS["picks"]
    else:
        kind, day = "fly", now.date() + timedelta(days=1 if now.hour >= 16 else 0)      # tomorrow's options: next week's are not listed on both exchanges
        cfg = await sp.settings()
        lev, cap, name = cfg["leverage"], cfg["capital"], "Saturday Fly"
    chain = await op.chain(day)
    spot = mn.get("btc") or next((x["spot"] for x in chain.values() if x.get("spot")), None)
    strikes = {ty: sorted(x["k"] for x in chain.values() if x["type"] == ty) for ty in "PC"}
    want = pick(kind, spot, strikes)
    if kind in ("night", "down"):                                       # the usual insurance: the next strike 5% further out
        want += [("BUY", "P", min(strikes["P"], key=lambda k: abs(k - spot * 0.91))), ("BUY", "C", min(strikes["C"], key=lambda k: abs(k - spot * 1.09)))]
    if any(k is None for _, _, k in want):
        raise ValueError("Delta has not listed the strikes this rehearsal needs")
    sym = {(x["type"], x["k"]): s for s, x in chain.items()}
    rule = lambda s, ty, k: (lambda m: None if m is None else (sp.slip_buy(m) if s == "BUY" else sp.slip_sell(m)))(chain[sym[(ty, k)]].get("mark"))
    n = max(1, int(cap * lev / max(1, sum(1 for s, _, _ in want if s == "SELL")) / spot / CV))
    if strat == "solo":                                                 # its loss limit, as in the practice bot
        cash = sum((1 if s == "SELL" else -1) * (rule(s, ty, k) or 0.0) for s, ty, k in want)
        n = max(1, round(solo.trade_qty(cap, lev, spot, sum(1 for s, _, _ in want if s == "SELL"), 1.0,
                                        solo.jump_loss(spot, [(ty, k) for s, ty, k in want if s == "SELL"], [(ty, k, 1.0) for s, ty, k in want if s == "BUY"], cash)) / CV))
    n = lots or (1 if mode == TESTNET else n)
    legs = [{"sym": sym[(ty, k)], "side": s, "type": ty, "k": k, "lots": n, "rule": rule(s, ty, k)} for s, ty, k in sorted(want, key=lambda x: x[0] != "BUY")]
    plan = {"strat": strat, "paper_id": f"drill-{int(time.time())}", "name": f"{name} rehearsal", "kind": kind, "expiry": day.isoformat(), "entry_ts": time.time(), "lev": float(sp.type_leverage(lev)), "hold": False, "spot": spot, "legs": legs}
    cfg0 = await settings()
    await event(f"Rehearsal started by {by}: {name}, {MODE_NAME[mode].lower()}, {n} lots", "info", False, mode)
    t0 = time.monotonic()
    async with _LOCKS.setdefault(f"{strat}:{plan['paper_id']}:{mode}", asyncio.Lock()):          # the loop keeps its hands off while this runs
        t = await start_trade(plan, mode, cfg0, time.time(), drill=True)
        if t["status"] == "OPEN":
            held = await broker_for(t).positions([x["ref"] for x in t["legs"]])
            ok = all(held.get(x["sym"], 0) == (1 if x["side"] == "BUY" else -1) * x["filled"] for x in t["legs"])
            t["recon"] = {"ok": ok, "text": "the exchange holds exactly what the bot opened" if ok else str(held), "at": iso(now_utc())}
            for _ in range(5):
                if await leave(t, broker_for(t), "Rehearsal over"):
                    break
    t["took"] = round(time.monotonic() - t0, 1)
    await save(t)
    return view(t, None, ())


async def close_all(by, mode=TESTNET):
    """The stop button: that mode off, and every open trade of it closed now."""
    if mode == LIVE:
        await live_off(f"stop button, {by}")
    else:
        await db[STATE].update_one({"_id": "settings"}, {"$set": {"demo": {k: False for k in STRATS}}}, upsert=True)
    await event(f"Stopped by {by}: {MODE_NAME[mode].lower()} is off, its open trades are being closed", "warn", True, mode)
    left = []
    async for t in db[COLL].find({"mode": mode, "status": {"$in": list(ACTIVE)}}):
        lk = _LOCKS.setdefault(t["_id"], asyncio.Lock())
        async with lk:
            t = await db[COLL].find_one({"_id": t["_id"]})
            if t["status"] in ACTIVE and not await leave(t, broker_for(t), "Closed by the stop button"):
                left.append(t["name"])
    return left


# ---------------------------------------------------------------- the page
def view(t, paper, others):
    f = lambda ts: datetime.fromtimestamp(ts, IST).strftime("%a %-d %b %H:%M:%S") if ts else None
    return {**{k: t.get(k) for k in ("mode", "strat", "name", "expiry", "status", "why", "failed", "exit", "settle", "gross", "fees", "net", "pnl_now", "cut", "delay_in", "work_in", "delay_out", "drill", "took", "spot", "lev", "updated")},
            "id": t["_id"], "mode_name": MODE_NAME[t["mode"]], "entry_ist": f(t["entry_ts"]), "opened_ist": f(t.get("opened_ts")), "closed_ist": f(t.get("closed_ts")),
            "credit": round(credit(t, "in"), 2) if any(x.get("filled") for x in t["legs"]) else None, "credit_rule": round(credit(t, "rule"), 2),
            "legs": [{k: x.get(k) for k in ("side", "type", "k", "sym", "lots", "filled", "rule", "in", "now", "out", "ms", "tries", "note", "left", "settled", "estimated", "instead_of")} for x in t["legs"]],
            "checks": verify(t, paper, others)}


async def dashboard(user=None):
    import delta_broker
    cfg = await settings()
    docs = [t async for t in db[COLL].find({}).sort("created", -1).limit(120)]
    rows = [view(t, None if t.get("drill") else await paper_of(t), docs) for t in docs[:60]]
    now = datetime.now(IST)
    nxt = []
    try:
        d = await solo.decision(now)
        x = next((y for y in d["rows"] if y["state"] == "run"), None)
        if x:
            nxt.append({"name": STRATS["solo"], "ts": x["ts"], "text": f"{x.get('trade') or solo.KINDS[x['pick']]['name']} if BTC stays here"})
    except Exception as e:
        log.warning("optbot next: %s", e)
    et = sp.times(sp.week_of(now) + timedelta(days=7))[0]
    nxt.append({"name": STRATS["fly"], "ts": et, "text": "every Friday, only in a calm week with a fair premium"})
    T = cb.times(now.date())
    nxt.append({"name": STRATS["picks"], "ts": T["buy"] if now.timestamp() < T["buy"] else cb.times(now.date() + timedelta(days=1))["buy"], "text": "every day, if the three price checks pass"})
    summ = {}
    for m in MODES:
        done = [r for r in rows if r["mode"] == m and not r["drill"] and r["status"] == "CLOSED"]
        ch = [c for r in rows if r["mode"] == m and not r["drill"] for c in r["checks"]]
        summ[m] = {"trades": len(done), "net": round(sum(r["net"] or 0 for r in done), 2), "wins": sum(1 for r in done if (r["net"] or 0) > 0), "missed": sum(1 for r in rows if r["mode"] == m and not r["drill"] and r["status"] in ("MISSED", "FAILED", "SKIPPED")),
                   "checks_ok": sum(1 for c in ch if c["ok"]), "checks": sum(1 for c in ch if c["ok"] is not None)}
    return {"name": NAME, "settings": cfg, "live": {**{k: v for k, v in (await live_state()).items() if k != "_id" and k not in LIVE_DEFAULTS}, "gates": await live_gates(user), "bounds": LIVE_BOUNDS,
                                      "practice": {k: {"name": STRATS[k], "done": await practice_run(k), "need": PRACTICE[k]} for k in STRATS}}, "testnet_key": bool(delta_broker.keys("TESTNET")), "live_key": bool(delta_broker.keys("LIVE")), "server_ts": round(time.time(), 1), "alive": HEARTBEAT, "next": sorted(nxt, key=lambda x: x["ts"]),
            "open": [r for r in rows if r["status"] in ("NEW", *ACTIVE)], "trades": [r for r in rows if r["status"] not in ("NEW", *ACTIVE)], "summary": summ,
            "events": [{k: e.get(k) for k in ("at", "text", "level", "mode")} async for e in db[EVENTS].find({}).sort("at", -1).limit(30)]}
