"""One Trade Plan: what a skipped trade would have made (owner, 2 Jan 2027: "when a trade is skipped, the site should still follow it in the background and show what it would have made").

A check whose market type has a trade, but that made none (wild market, thin premium, a fall, the seat taken, or a price that could not be read), is followed here with the plan's own code: the same
strikes, protection, lots, prices, fees, target and closing time as a real trade (solo._strangle, solo._day_put, mtplan.run). The result is kept inside the check's own document as "shadow". The check
stays "no trade" / "skipped": no record, no fund, no signal and no bot counts it, and it never holds the seat. Checks up to the backtest's last day come from solo_history.json (skipped_trades).
Each skipped trade is worked out on its own: had it been traded, it would have held the seat, so a later trade could have been missed. Admin only."""
import logging
from datetime import date, datetime, timedelta

import mtplan as mp
import solo

log = logging.getLogger("soloskip")
EVERY = 300
DAYS = 10                                     # a check older than this is not tried again
DONE = ("closed", "none")


def kind_of(d):
    """The trade a check would have made, or None: a check whose market type has no trade skipped nothing."""
    if d.get("status") not in ("no trade", "skipped") or d.get("legs") or d.get("reason") == "market" or not d.get("market"):
        return None
    return d.get("kind") or solo.TABLE[d["check"]].get(d["market"])


async def _build(d, kind, day, te, now_ts, cfg):
    """The trade as solo.check_step builds it, without the rule that said no. None: try again later."""
    K, p1 = solo.KINDS[kind], d["btc_now"]
    part, off = 1.0, None
    if kind in solo.WINGS:
        hi = await solo._try(solo._high(te), "3-day high")
        if hi is None and now_ts <= te + 300:
            return None
        off = p1 / max(hi, p1) - 1 if hi else None
        part = solo.part_of(kind, off)
    prods = await solo._products(day, now_ts)
    qty_of = lambda nlegs, jump: solo.trade_qty(cfg["capital"], cfg[K["lev"]], p1, nlegs, part, jump)
    b, bad = await (solo._strangle(day, te, p1, prods, qty_of) if K["check"] == "night" else solo._day_put(day, d["slot"], te, p1, prods, qty_of))
    if b is None:
        return {"status": "none", "why": bad} if now_ts > te + 1800 else None
    return {"kind": kind, "name": K["name"], "spot": p1, "part": part, "off_high": off, "qty": b["qty"], "jump": round(b["jump"], 4), "wings": b["wings"], "take": K["take"], "hold": K["hold"],
            "close_at": solo.close_at(kind, day) if K["close"] == solo.LAST else None, "legs": [[s, k, t, prods[s].get("taker"), prods[s].get("cap")] for s, k, t in b["legs"]]}


async def follow_one(d, now_ts, cfg):
    """One skipped check followed to now. Returns its shadow (None: nothing known yet)."""
    kind, day = kind_of(d), date.fromisoformat(d["expiry"])
    te = solo.entry_ts(day, d["slot"])
    sh = dict(d.get("shadow") or {}) if (d.get("shadow") or {}).get("legs") else await _build(d, kind, day, te, now_ts, cfg)
    if not sh or sh.get("status") == "none":
        return sh
    legs, prods, syms = [(l[0], l[1], l[2]) for l in sh["legs"]], {l[0]: {"k": l[1], "type": l[2], "taker": l[3], "cap": l[4]} for l in sh["legs"]}, [l[0] for l in sh["legs"]] + [w["sym"] for w in sh["wings"]]
    close = sh["close_at"]
    series = await solo._marks(syms, te - 2 * solo.STEP, min(close or solo.close_ts(day), now_ts))
    late = await solo.late_marks(syms, close, now_ts) if close and now_ts >= close else None
    r = mp.run(day, d["slot"], legs, sh["spot"], series, prods, now_ts, sh["qty"], sh["wings"], take=sh["take"], hold=sh["hold"], close=close, late=late)
    if r["status"] == "waiting":
        return sh if now_ts <= te + 3 * 3600 else {"status": "none", "why": "no mark price at the entry"}
    if r["status"] == "skipped":
        return {"status": "none", "why": r["why"]}
    sh.update(status=r["status"], rule=r)
    return sh


async def follow(now=None):
    """Follow every skipped check of the last days that has not ended yet. Safe to call any number of times; a restart loses nothing."""
    now = now or datetime.now(solo.IST)
    cfg = await solo.settings()
    since = max((now.astimezone(solo.IST).date() - timedelta(days=DAYS)).isoformat(), solo.FIRST_DAY.isoformat())
    async for d in solo.db[solo.COLL].find({"status": {"$in": ["no trade", "skipped"]}, "expiry": {"$gte": since}, "shadow.status": {"$nin": list(DONE)}}):
        if kind_of(d) is None:
            continue
        try:
            sh = await follow_one(d, now.timestamp(), cfg)
        except Exception:                     # Delta could not be read: the next pass tries again
            log.exception("solo skipped check %s", d["_id"])
            continue
        if sh:
            await solo.db[solo.COLL].update_one({"_id": d["_id"], "status": d["status"]}, {"$set": {"shadow": sh}})


def view(d):
    """One skipped check of the practice bot for the page, per 1 BTC per sold leg. None when it skipped nothing. Pure."""
    kind, sh = kind_of(d), d.get("shadow") or {}
    if kind is None:
        return None
    day, r = date.fromisoformat(d["expiry"]), sh.get("rule") or {}
    num = lambda x: round(x, 4) if isinstance(x, (int, float)) else None
    return {"day": d["expiry"], "check": d["check"], "kind": kind, "name": solo.KINDS[kind]["name"], "reason": d.get("reason") or "unread", "entry_ist": solo._ist(solo.entry_ts(day, d["slot"]), "%Y-%m-%d %H:%M"),
            "why": d.get("why"), "spot": sh.get("spot") or d.get("btc_now"), "nlegs": len(sh.get("legs") or []) or 1, "strikes": [l[1] for l in sh.get("legs") or []], "types": [l[2] for l in sh.get("legs") or []],
            "wings": [w["k"] for w in sh.get("wings") or []], "part": sh.get("part") or 1.0, "jump": sh.get("jump"), "dvol": d.get("dvol"), "status": sh.get("status") or "waiting", "note": sh.get("why"),
            "net_btc": num(r.get("net_btc")) if sh.get("status") == "closed" else None, "now_btc": num(r.get("pnl_now_btc")) if sh.get("status") == "open" else None,
            "exit": r.get("exit") if sh.get("status") == "closed" else None, "exit_ist": solo._ist(r["exit_ts"], "%Y-%m-%d %H:%M") if r.get("exit_ts") and sh.get("status") == "closed" else None, "live": True}


def table(docs):
    """Every skipped trade since April 2024, newest first: the backtest to its last day, the practice bot's own checks after it."""
    bt = solo.backtest_data() or {}
    new = [v for v in (view(d) for d in docs if d["expiry"] > (bt.get("to") or "")) if v]
    return sorted([*(bt.get("skipped_trades") or []), *new], key=lambda r: r["entry_ist"], reverse=True)


async def report():
    docs = [d async for d in solo.db[solo.COLL].find({"status": {"$in": ["no trade", "skipped"]}}).sort("_id", -1).limit(2000)]
    return {"rows": table(docs), "max_lots": solo.MAX_LOTS}
