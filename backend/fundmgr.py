"""Fund Manager: one PAPER fund over the owner's strategies (owner request 23 Nov 2026).

Since 24 Dec 2026 (owner): One Trade Plan, Option Picks (17:03 since 29 Dec), Saturday Fly and Flush Short v3. Elite 4 Edge left the fund that day; its own page and
its paper trading are not touched, and what the fund decided for it stays in db.fund_trades, it is only not counted any more. upgrade() makes the change once.

It never sends an order. It follows the paper trades of the four, sizes each one
from the fund's money, and applies the fund's risk rules to decide which trades the fund takes:

  money           (owner, 24 Dec 2026) One Trade Plan, Option Picks and Saturday Fly share one pool of $9,000 and never trade at the same time: the One Trade
                  Plan is closed by 16:55; the Saturday Fly is held to 17:30, and Option Picks (17:03) is skipped on such a Saturday. So whichever trade is open may use the whole pool. Flush Short has its
                  own $500. $500 always stays free. After losses the pool is what is left: the fund's value less Flush Short's money and the free money,
                  never more than $9,000, so a smaller fund trades smaller by itself. Profits do not make it bigger.
  size            the money a trade gets / the capital one "page-size" trade needs
                  (One Trade Plan and Saturday Fly: the paper capital set on their own page; Option Picks its two legs' capital;
                  Flush Short $1,000 margin for a $10,000 position at 10x).
  one at a time   a trade of the pool is not taken while another one of the pool is open; Flush Short never has more than its own money in use.
  strategy stop   a strategy whose closed P&L falls strat_dd_pct of its capital below its own peak is paused.
  fund stop       closed P&L falling fund_dd_pct of the fund below its peak stops every strategy.
  month stop      closed P&L of the calendar month (IST) at -month_loss_pct of the fund: no new trades until the next month.
  monthly target  tracked; with lock_at_target the fund stops opening trades for the rest of the month once it is reached.
Live: a strategy stop and the fund stop stay until an admin presses Resume. In the history table they are assumed to be
released on the 1st of the next month (there is no admin in a backtest).

Decisions are frozen when a trade is first seen (db.fund_trades), so later setting changes never rewrite the fund's past.
The history table replays the same rules over the strategies' backtest trades; it is a backtest, not a promise.

What is frozen is the money the fund put on the trade (its position and margin), not a multiple of the strategy's page (23 Dec 2026). A strategy
page can be re-sized by the owner at any time and its trades are then re-priced at the new size; the fund's own trade must not grow with it.
Before this the fund kept the multiple "k" and multiplied it by today's page-size result, so each change of the Option Picks page size
($4,000 -> $7,000 -> $35,000 in Dec 2026) multiplied the fund's past Option Picks results, up to 8.75 times: +$4,344 shown for about +$145, and a
fund stop and a strategy pause that never happened. frozen_k() below gives the size back; repair() removed what the false stop had left behind.
"""
import asyncio
import calendar
import logging
import statistics
import time
from datetime import date, datetime, timedelta, timezone

from core import db, iso, now_utc, parse_iso

log = logging.getLogger("fundmgr")
NAME = "Fund Manager"
IST = timezone(timedelta(hours=5, minutes=30))
ORDER = ["solo", "optpicks", "fly", "flush"]
OPT_KEY = "SSTR"
FLUSH_UNIT = 1000.0                               # margin for one $10,000 Flush Short position at 10x
INFO = {
    "solo": {"name": "One Trade Plan", "to": "/solo-plan", "what": "one trade at a time · 23:30, 09:30 or 12:30 IST, closed by 16:55"},
    "optpicks": {"name": "Option Picks 17:03", "to": "/option-picks", "what": "put and call sold for the last 27 minutes, with protection"},
    "fly": {"name": "Saturday Fly", "to": "/saturday-sl2x", "what": "Friday 21:30 to Saturday 17:30 · the wings cap the loss"},
    "flush": {"name": "Flush Short v3", "to": "/flush-short", "what": "SHORT breakdowns, only in a falling market"},
}
POOL = ("solo", "optpicks", "fly")                # they share one pool of money, one trade at a time; Flush Short has its own
DEFAULTS = {"capital": 10000.0, "pool": 9000.0, "flush": 500.0, "free": 500.0, "target_pct": 10.0, "month_loss_pct": 10.0, "fund_dd_pct": 25.0,
            "strat_dd_pct": {"solo": 22.0, "optpicks": 22.0, "fly": 22.0, "flush": 30.0}, "lock_at_target": False}
LIMITS = {"capital": (100.0, 10_000_000.0), "pool": (0.0, 10_000_000.0), "flush": (0.0, 10_000_000.0), "free": (0.0, 10_000_000.0), "target_pct": (0.5, 100.0), "month_loss_pct": (1.0, 100.0),
          "fund_dd_pct": (1.0, 100.0)}
WHY_DEFAULT = ("One pool of $9,000 for the One Trade Plan, Option Picks and the Saturday Fly: only one of them is open at a time, because the One Trade Plan is closed by 16:55, and Option Picks is skipped on a Saturday when the Fly is open. "
               "Flush Short has $500 of its own and $500 always stays free. After losses the pool is the money that is left, never more than $9,000. "
               "Strategy stops are about 1.5 x each strategy's worst backtest drawdown (One Trade Plan 7.6%, Saturday Fly 15.2% at their page sizes). At 25x one bad Saturday can lose more than that stop, because the Fly has no stop of its own. They were not tuned to make the history table look better.")
STATE = {"computed_at": None, "error": None, "data": None, "history": None, "history_at": 0.0, "integrity": None, "integrity_at": 0.0}


def ym(t):
    d = datetime.fromtimestamp(t, IST)
    return f"{d.year}-{d.month:02d}"


def _ist(t, fmt="%d %b %Y %H:%M"):
    return datetime.fromtimestamp(t, IST).strftime(fmt)


def month_range(a, b):
    """'2026-01' .. '2026-03' inclusive."""
    y, m = map(int, a.split("-"))
    out = []
    while f"{y}-{m:02d}" <= b:
        out.append(f"{y}-{m:02d}")
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


# ================================================================ settings
def clean_settings(doc):
    """Stored values -> a complete, valid settings dict. Raises ValueError with a plain reason."""
    s = {k: (dict(v) if isinstance(v, dict) else v) for k, v in DEFAULTS.items()}
    for k, (lo, hi) in LIMITS.items():
        if doc.get(k) is not None:
            v = float(doc[k])
            if not (lo <= v <= hi):
                raise ValueError(f"{k} must be between {lo:g} and {hi:g}")
            s[k] = v
    for k in ORDER:
        v = (doc.get("strat_dd_pct") or {}).get(k)
        if v is not None:
            if not (1 <= float(v) <= 100):
                raise ValueError(f"The loss limit for {INFO[k]['name']} must be between 1 and 100")
            s["strat_dd_pct"][k] = float(v)
    if s["pool"] + s["flush"] + s["free"] > s["capital"] + 0.01:
        raise ValueError(f"${s['pool']:,.0f} for the three strategies + ${s['flush']:,.0f} for Flush Short + ${s['free']:,.0f} free is more than the fund's ${s['capital']:,.0f}.")
    if doc.get("lock_at_target") is not None:
        s["lock_at_target"] = bool(doc["lock_at_target"])
    return s


async def settings():
    doc = await db.fund_settings.find_one({"_id": "cfg"})
    if not doc:
        doc = {"_id": "cfg", "start": iso(now_utc())}
        await db.fund_settings.insert_one(doc)
        await event("start", "Fund Manager started as a paper fund with the default plan. No order is sent to any exchange.")
    if doc.get("plan") != PLAN:
        doc = await upgrade(doc)
    try:
        s = clean_settings(doc)
    except ValueError:
        s = clean_settings({})
    s["start"] = doc.get("start") or iso(now_utc())
    s["joined"] = {k: v for k, v in (doc.get("joined") or {}).items() if k in ORDER}
    return s


PLAN = "2026-12-24-pool"                          # the fund's plan: a stored plan from before it is brought over once by upgrade()
FOUR = "2026-12-24-four"                          # the plan of 24 Dec 14:20 to the evening: the four strategies with a share each
UPGRADE = "upgrade-2026-12-24"


async def upgrade(doc):
    """Brings a stored plan over, once. Two steps, both of 24 Dec 2026 (owner): Elite 4 Edge leaves and the One Trade Plan and the Saturday Fly join; then the
    shares become one pool of money. Option Picks and Flush Short keep their trades and their results; the two new ones count from the moment they joined:
    their earlier paper trades are not added afterwards, because the fund never decided on them. Nothing is deleted: the old plan is kept in "before"
    and "before_pool", Elite's decisions stay in db.fund_trades."""
    now = iso(now_utc())
    old = {k: v for k, v in doc.items() if k in DEFAULTS or k in ("alloc", "max_use_pct")}
    first = doc.get("plan") is None and not old and not await db.fund_trades.find_one({}, {"_id": 1})          # a fund that has not begun yet: nothing to bring over
    new = {"plan": PLAN}
    if not first:
        cap = float(old.get("capital") or DEFAULTS["capital"])
        new.update({k: round(cap * DEFAULTS[k] / DEFAULTS["capital"], 2) for k in ("pool", "flush", "free")}, before_pool={**old, "at": now})
        new["strat_dd_pct"] = {**DEFAULTS["strat_dd_pct"], **{k: v for k, v in (old.get("strat_dd_pct") or {}).items() if k in ORDER and v is not None}}
        if doc.get("plan") != FOUR:
            new.update(joined={"solo": now, "fly": now}, before={**old, "at": now})
    await db.fund_settings.update_one({"_id": "cfg"}, {"$set": new})
    if not first and doc.get("plan") != FOUR:
        try:
            n, net = await elite_result(parse_iso(doc.get("start") or now).timestamp())
            was = f" Its result for the fund was {'+' if net >= 0 else '−'}${abs(net):,.2f} on {n} trade{'' if n == 1 else 's'}: kept in the records, no longer counted, so the fund's value changed today by that amount without a trade." if n else ""
        except Exception as e:
            log.warning("fund upgrade: elite result: %s", e)
            was = " Its earlier trades are kept in the records and no longer counted."
        await event("start", f"Elite 4 Edge left the fund.{was} One Trade Plan and Saturday Fly joined and count from now on.", "warn", key=UPGRADE)
    if not first:
        await event("settings", f"New money plan: One Trade Plan, Option Picks and Saturday Fly share ${new['pool']:,.0f}, one trade at a time. Flush Short has ${new['flush']:,.0f}, ${new['free']:,.0f} always stays free. "
                    "After losses the shared money is what is left. It applies to new trades; earlier trades keep their size.", "warn", key="pool-2026-12-24")
    return {**doc, **new}


async def elite_result(start_t):
    """(closed trades, their net) that Elite 4 Edge had brought the fund, at the sizes the fund took."""
    led = {d["_id"]: d async for d in db.fund_trades.find({"strat": "elite", "decision": "TAKEN"})}
    rows = [x for x in await live_trades(start_t, strats=("elite",)) if x["id"] in led and x["status"] == "CLOSED" and x.get("net") is not None]
    return len(rows), sum((led[x["id"]].get("k") or 0.0) * x["net"] for x in rows)


async def save_settings(values, by):
    await settings()                                  # a plan stored before the four strategies is brought over first
    cur = await db.fund_settings.find_one({"_id": "cfg"}) or {}
    merged = {**{k: cur.get(k) for k in DEFAULTS}, **{k: v for k, v in (values or {}).items() if k in DEFAULTS and v is not None}}
    merged["strat_dd_pct"] = {**(cur.get("strat_dd_pct") or {}), **((values or {}).get("strat_dd_pct") or {})}
    s = clean_settings(merged)
    await db.fund_settings.update_one({"_id": "cfg"}, {"$set": {**s, "by": by, "at": iso(now_utc())}, "$setOnInsert": {"start": iso(now_utc())}}, upsert=True)
    await event("settings", f"Plan saved by {by}: ${s['capital']:,.0f} · " + f"${s['pool']:,.0f} shared by the three option strategies · Flush Short ${s['flush']:,.0f} · ${s['free']:,.0f} free · "
                            f"target {s['target_pct']:g}% a month · month stop −{s['month_loss_pct']:g}% · fund stop −{s['fund_dd_pct']:g}%")
    return s


async def event(kind, text, level="info", at=None, key=None):
    doc = {"at": at or iso(now_utc()), "kind": kind, "level": level, "text": text}
    if key:
        await db.fund_events.update_one({"_id": key}, {"$setOnInsert": doc}, upsert=True)
    else:
        await db.fund_events.insert_one(doc)


# ================================================================ sizes
def units(sizing=None, solo_cfg=None, fly_cfg=None):
    """What one page-size trade of each strategy needs: capital (with its reserve), margin while open, position size (the largest it opens).
    "elite" is not in the fund any more; the BTC Dashboard still asks for its page size."""
    import elite
    import flush
    import optpicks
    import satpaper
    import solo
    sc, fc = solo_cfg or solo.DEFAULTS, fly_cfg or satpaper.DEFAULTS
    fm = fc["capital"] * (1 - fc["keep_free_pct"] / 100.0)
    s = sizing or optpicks.STATE.get("sizing") or dict(optpicks.SIZING_DEFAULT)
    oc = optpicks.capital_for(OPT_KEY, s)
    return {"elite": {"capital": elite.PAPER_CAPITAL, "margin": elite.NOTIONAL / elite.LEVERAGE, "position": elite.NOTIONAL},
            "optpicks": {"capital": oc, "margin": oc, "position": s["put_capital"] * s["put_leverage"] + s["call_capital"] * s["call_leverage"]},
            "solo": {"capital": sc["capital"], "margin": sc["capital"], "position": round(solo.most_position(sc), 2)},
            "fly": {"capital": fc["capital"], "margin": fm, "position": fm * fc["leverage"]},
            "flush": {"capital": FLUSH_UNIT, "margin": FLUSH_UNIT, "position": flush.NOTIONAL}}


# Strategies whose page prices its past trades again at today's page size (optpicks.price(trade, sizing)). Elite 4 Edge and Flush Short store each
# trade's result once, at the size it had, so for them the stored multiple stays right whatever happens to the page later.
# The One Trade Plan and the Saturday Fly store the size with the trade too: each of their trades brings its own "unit" (the page capital it opened with).
REPRICED = {"optpicks"}


def frozen_k(fr, u, default, repriced=True):
    """The size of a trade the fund already took, as a multiple of ONE page-size trade at TODAY's page size.
    fr: the frozen decision; u: the strategy's unit now. The position the fund opened is the fact that does not change (it carries capital and leverage);
    a record without it holds the margin, which is the capital at the leverage of that day. A record with neither keeps its stored multiple,
    and so does every trade of a strategy that is not priced again (repriced=False)."""
    if repriced and fr.get("position") and u.get("position"):
        return fr["position"] / u["position"]
    if repriced and fr.get("margin") and u.get("margin"):
        return fr["margin"] / u["margin"]
    return fr.get("k", default)


# ================================================================ the fund book (pure)
def money(cfg, closed):
    """(the pool for the three option strategies, Flush Short's money) at the fund's closed profit or loss. Profits never add to it. After losses the free
    money is kept back first, then Flush Short's, and the pool is what is left."""
    left = max(0.0, float(cfg["capital"]) + min(0.0, closed) - cfg["free"])
    fl = min(cfg["flush"], left)
    return min(cfg["pool"], max(0.0, left - fl)), fl


def replay(trades, cfg, unit, controls=(), rules=True, frozen=None, monthly_resume=False, scale=1.0):
    """Walk the strategies' trades in time order and decide, with the fund's rules, which ones the fund takes.

    trades: [{id, strat, entry_t, exit_t, net, status ('OPEN'|'CLOSED'), label}] where net is the P&L of ONE page-size trade
            (for an open trade: its open P&L); "unit" (optional): the page size this trade was opened at, when it is not today's;
            "close_t" (optional): when it is closed at the latest: from then on it does not hold the shared money, also when its result is not in yet. controls: [{t, action: pause|resume|stop_all|resume_all, strat?}].
    frozen: {id: {decision, reason, k}} decisions already made (live book). scale multiplies every size (history what-if).
    """
    cap = float(cfg["capital"])
    scap = {k: cfg["pool"] if k in POOL else cfg["flush"] for k in ORDER}          # the most each can use; its loss limit is a share of this
    room = lambda k, eq: money(cfg, eq)[0 if k in POOL else 1]                     # what is there for its next trade, after the fund's closed profit or loss
    ev = []
    for tr in trades:
        ev.append((tr["entry_t"], 2, "in", tr))
        if tr.get("status") == "CLOSED" and tr.get("exit_t") is not None and tr.get("net") is not None:
            ev.append((max(tr["exit_t"], tr["entry_t"]), 0, "out", tr))
    for c in controls:
        ev.append((c["t"], 1, "ctl", c))
    ev.sort(key=lambda x: (x[0], x[1]))
    st = {"eq": 0.0, "peak": 0.0, "maxdd": 0.0, "stop_all": None, "mstop": None, "month": None, "mpnl": 0.0, "target_hit": False}
    S = {k: {"pnl": 0.0, "peak": 0.0, "paused": None, "open": {}, "taken": 0, "skipped": 0, "month": 0.0, "maxdd": 0.0} for k in ORDER}
    rows, months, events, curve = {}, {}, [], []

    def mrow(m):
        return months.setdefault(m, {"month": m, "net": 0.0, "by": {k: 0.0 for k in ORDER}, "taken": 0, "skipped": 0, "stops": []})

    def note(t, kind, text, level="info", strat=None):
        events.append({"t": t, "kind": kind, "text": text, "level": level, "strat": strat, "key": f"{kind}:{strat or 'fund'}:{t}"})
        if kind in ("pause", "fund_stop", "month_stop"):
            mrow(ym(t))["stops"].append(text)

    def roll(t):
        m = ym(t)
        if m == st["month"]:
            return
        first = st["month"] is None
        st.update(month=m, mpnl=0.0, mstop=None, target_hit=False)
        for k in ORDER:
            S[k]["month"] = 0.0
        if monthly_resume and not first:
            if st["stop_all"]:
                st.update(stop_all=None, peak=st["eq"])
            for k in ORDER:
                if S[k]["paused"]:
                    S[k].update(paused=None, peak=S[k]["pnl"])

    for t, _, kind, x in ev:
        roll(t)
        if kind == "ctl":
            a, k = x.get("action"), x.get("strat")
            if a == "pause" and k in S:
                S[k]["paused"] = "paused by an admin"
            elif a == "resume" and k in S:
                S[k].update(paused=None, peak=S[k]["pnl"])
            elif a == "stop_all":
                st["stop_all"] = "stopped by an admin"
            elif a == "resume_all":
                st.update(stop_all=None, mstop=None, peak=st["eq"])
            continue
        k = x["strat"]
        s = S[k]
        u = x.get("unit") or unit[k]
        if kind == "in":
            fr = (frozen or {}).get(x["id"])
            kk, why = (scale * room(k, st["eq"]) / u["capital"] if u["capital"] else 0.0), None
            if fr:
                kk, why = (frozen_k(fr, u, kk, k in REPRICED) if fr.get("decision") == "TAKEN" else fr.get("k", kk)), (fr.get("reason") if fr.get("decision") == "SKIPPED" else None)
            elif kk <= 0:
                why = "no money left for this strategy"
            elif rules:
                need = u["margin"] * kk
                busy = next((j for j in POOL for c in S[j]["open"].values() if c[1] is None or c[1] > t), None) if k in POOL else None
                if st["stop_all"]:
                    why = f"fund stopped ({st['stop_all']})"
                elif s["paused"]:
                    why = f"strategy paused ({s['paused']})"
                elif st["mstop"]:
                    why = "monthly loss limit reached: no new trades until next month"
                elif cfg.get("lock_at_target") and st["target_hit"]:
                    why = "monthly target reached and locked: no new trades until next month"
                elif busy:
                    why = f"the shared money is in use by {INFO[busy]['name']}"
                elif k not in POOL and sum(c[0] for c in s["open"].values()) + need > scap[k] * max(scale, 1.0) + 0.01:
                    why = "this strategy's money is fully in use"
            take = why is None
            rows[x["id"]] = {"id": x["id"], "strat": k, "label": x.get("label"), "entry_t": t, "k": round(kk, 4), "margin": round(u["margin"] * kk, 2) if take else 0.0,
                             "position": round(u["position"] * kk, 2) if take else 0.0,
                             "decision": "TAKEN" if take else "SKIPPED", "reason": why, "status": x.get("status"), "exit_t": x.get("exit_t"),
                             "unit_net": x.get("net"), "net": (kk * x["net"] if take and x.get("net") is not None else None)}
            mrow(ym(t))["taken" if take else "skipped"] += 1
            s["taken" if take else "skipped"] += 1
            if take:
                s["open"][x["id"]] = (u["margin"] * kk, x.get("close_t"))
            continue
        r = rows.get(x["id"])                                    # "out"
        if not r or r["decision"] != "TAKEN":
            continue
        net = r["net"] if r.get("net") is not None else r["k"] * x["net"]          # the entry's own (unrounded) size: r["k"] is rounded for display
        s["open"].pop(x["id"], None)
        st["eq"] += net; st["mpnl"] += net; s["pnl"] += net; s["month"] += net
        st["peak"] = max(st["peak"], st["eq"]); s["peak"] = max(s["peak"], s["pnl"])
        st["maxdd"] = min(st["maxdd"], st["eq"] - st["peak"]); s["maxdd"] = min(s["maxdd"], s["pnl"] - s["peak"])
        m = mrow(ym(t)); m["net"] += net; m["by"][k] += net
        curve.append((t, round(st["eq"], 2)))
        if rules:
            if not s["paused"] and scap[k] > 0 and s["pnl"] - s["peak"] <= -cfg["strat_dd_pct"][k] / 100.0 * scap[k]:
                s["paused"] = f"down ${s['peak'] - s['pnl']:,.0f} from its peak, limit ${cfg['strat_dd_pct'][k] / 100.0 * scap[k]:,.0f}"
                note(t, "pause", f"{INFO[k]['name']} paused: {s['paused']}.", "warn", k)
            if not st["stop_all"] and st["eq"] - st["peak"] <= -cfg["fund_dd_pct"] / 100.0 * cap:
                st["stop_all"] = f"fund down ${st['peak'] - st['eq']:,.0f} from its peak, limit ${cfg['fund_dd_pct'] / 100.0 * cap:,.0f}"
                note(t, "fund_stop", f"Fund stopped: {st['stop_all']}.", "error")
            if not st["mstop"] and st["mpnl"] <= -cfg["month_loss_pct"] / 100.0 * cap:
                st["mstop"] = True
                note(t, "month_stop", f"Month stop: {ym(t)} is down ${-st['mpnl']:,.0f}, the monthly loss limit is ${cfg['month_loss_pct'] / 100.0 * cap:,.0f}. No new trades until next month.", "warn")
        if not st["target_hit"] and st["mpnl"] >= cfg["target_pct"] / 100.0 * cap:
            st["target_hit"] = True
            note(t, "target", f"Monthly target reached: {ym(t)} is up ${st['mpnl']:,.0f} ({st['mpnl'] / cap:.1%}).")
    out_rows = sorted(rows.values(), key=lambda r: r["entry_t"])
    open_net = sum(r["net"] or 0.0 for r in out_rows if r["decision"] == "TAKEN" and r["status"] == "OPEN")
    return {"rows": out_rows, "events": events, "months": months, "curve": curve, "capital": cap, "scap": scap, "K": {k: (scale * room(k, st["eq"]) / unit[k]["capital"] if unit[k]["capital"] else 0.0) for k in ORDER}, "room": {k: room(k, st["eq"]) for k in ORDER},
            "state": {"closed": round(st["eq"], 2), "open": round(open_net, 2), "peak": round(st["peak"], 2), "dd": round(st["eq"] - st["peak"], 2), "maxdd": round(st["maxdd"], 2),
                      "stop_all": st["stop_all"], "month_stop": bool(st["mstop"]), "month": st["month"], "month_net": round(st["mpnl"], 2), "target_hit": st["target_hit"],
                      "in_use": round(sum(c[0] for k in ORDER for c in S[k]["open"].values()), 2),
                      "strategies": {k: {"pnl": round(S[k]["pnl"], 2), "peak": round(S[k]["peak"], 2), "dd": round(S[k]["pnl"] - S[k]["peak"], 2), "maxdd": round(S[k]["maxdd"], 2),
                                         "paused": S[k]["paused"], "in_use": round(sum(c[0] for c in S[k]["open"].values()), 2), "open_trades": len(S[k]["open"]),
                                         "taken": S[k]["taken"], "skipped": S[k]["skipped"], "month_net": round(S[k]["month"], 2)} for k in ORDER}}}


def month_stats(res, first, last, target_pct):
    """Monthly table (every month from first to last, in % of the fund) and its summary."""
    cap = res["capital"]
    ms = []
    for m in month_range(first, last):
        x = res["months"].get(m) or {"month": m, "net": 0.0, "by": {k: 0.0 for k in ORDER}, "taken": 0, "skipped": 0, "stops": []}
        ms.append({"month": m, "net": round(x["net"], 2), "pct": round(x["net"] / cap * 100, 2), "by": {k: round(v, 2) for k, v in x["by"].items()},
                   "taken": x["taken"], "skipped": x["skipped"], "stops": x["stops"]})
    p = [m["pct"] for m in ms]
    if not p:
        return {"months": [], "summary": None}
    return {"months": ms, "summary": {
        "months": len(p), "from": first, "to": last, "net": round(sum(m["net"] for m in ms), 2), "avg_pct": round(statistics.mean(p), 2), "median_pct": round(statistics.median(p), 2),
        "hit": sum(1 for v in p if v >= target_pct), "negative": sum(1 for v in p if v < 0), "worst_pct": min(p), "worst_month": ms[p.index(min(p))]["month"],
        "best_pct": max(p), "max_dd": res["state"]["maxdd"], "max_dd_pct": round(res["state"]["maxdd"] / cap * 100, 2),
        "last12_avg_pct": round(statistics.mean(p[-12:]), 2), "last12_hit": sum(1 for v in p[-12:] if v >= target_pct), "last12_n": len(p[-12:]),
        "taken": sum(m["taken"] for m in ms), "skipped": sum(m["skipped"] for m in ms),
        "stops": sum(len(m["stops"]) for m in ms)}}


# ================================================================ history (backtest of this plan)
FLY_WINGS = 0.004                                 # the two bought wings of the Saturday Fly, as a share of BTC's price: the average of its first three paper trades (0.2% to 0.8%)


def _worse(gross, turnover, costs):
    """A trade per 1 BTC with every option sold 5% cheaper and bought 5% dearer, and double fees."""
    return gross - 0.05 * turnover - 2 * costs


def solo_history(cfg=None, stress=False):
    """The One Trade Plan's backtest at its page size, with the page's own size rule."""
    import solo
    c = cfg or solo.DEFAULTS
    out = []
    for t in (solo.backtest_data() or {}).get("trades") or []:
        q = solo.row_qty(c, t)
        net = t["net_btc"]
        if stress:
            net = _worse(t["gross_btc"], t["credit"] + sum(t["exits"]) + (t["wing_cost"] or 0.0) + (t["wing_value"] or 0.0), t["costs_btc"])
        a = int(datetime.strptime(t["entry_ist"], "%Y-%m-%d %H:%M").replace(tzinfo=IST).timestamp())
        b = int(datetime.strptime(t["exit_ist"], "%Y-%m-%d %H:%M").replace(tzinfo=IST).timestamp())
        out.append({"id": f"solo:{t['day']}-{t['check']}", "strat": "solo", "entry_t": a, "exit_t": b, "net": round(net * q, 2), "status": "CLOSED", "label": t["name"]})
    return out


def fly_history(cfg=None, stress=False):
    """The Saturday Fly's backtest at its page size: one size for the page, the practice bot and the fund (satfly.size)."""
    import satfly
    import satpaper
    c = cfg or satpaper.DEFAULTS
    out = []
    for t in satfly.history().get("trades") or []:
        wings = FLY_WINGS * t["spot"]
        q = satfly.size(c["capital"], c["leverage"], t["spot"], t.get("share", 1.0))
        net = t["gross_btc"] - t["fees_btc"]
        if stress:                                    # both ways: the sold pair (credit + wings) and the wings at the entry; the settlement costs nothing extra, but the test keeps its cost in
            net = _worse(t["gross_btc"], t["credit"] + 2 * wings + abs(t["cost_close"]), t["fees_btc"])
        et, st = satpaper.times(date.fromisoformat(t["day"]))
        out.append({"id": f"fly:{t['day']}", "strat": "fly", "entry_t": et, "exit_t": st - satpaper.LATE, "net": round(net * q, 2), "status": "CLOSED", "label": "Saturday Fly"})
    return out


def history_trades(stress=False, solo_cfg=None, fly_cfg=None):
    """Backtest trades of the four strategies as page-size trades. 'stress' = every option filled 5% worse, with double fees."""
    import flush
    import optpicks
    out = solo_history(solo_cfg, stress) + fly_history(fly_cfg, stress)
    sizing = optpicks.STATE.get("sizing") or dict(optpicks.SIZING_DEFAULT)
    rows = (optpicks.STATE.get("rows") or {}).get(OPT_KEY) or []
    if optpicks.compounding(sizing) and (optpicks.STATE.get("raw") or {}).get(OPT_KEY):          # the fund's sizes do not compound: a compounded page is priced again at its fixed size
        rows = optpicks.price_seq(OPT_KEY, [r for r in optpicks.STATE["raw"][OPT_KEY] if not r.get("skip")], {**sizing, "compound": False})
    ends = sorted((x["entry_t"], x["exit_t"]) for x in out)
    for r in rows:
        v = r.get("net_v2") if stress else r.get("net")
        if v is None:
            continue
        d = date.fromisoformat(r["day"])
        t0 = optpicks.entry_t(OPT_KEY, d)
        if any(a < t0 < b for a, b in ends):                      # the money is still used by the Saturday Fly (until 17:30): Option Picks is skipped that day (closing.busy)
            continue
        out.append({"id": f"optpicks:{r['day']}", "strat": "optpicks", "entry_t": optpicks.entry_t(OPT_KEY, d), "exit_t": optpicks.settle_t(d), "net": v, "status": "CLOSED",
                    "label": "Put and call sold"})
    for r in (flush.STATE.get("data") or {}).get("rows") or []:
        if r.get("status") == "CLOSED" and r.get("fill_t") and r.get("exit_t"):
            out.append({"id": f"flush:{r['signal_id']}", "strat": "flush", "entry_t": r["fill_t"], "exit_t": r["exit_t"], "net": r["net"], "status": "CLOSED", "label": "Flush SHORT"})
    return sorted(out, key=lambda x: x["entry_t"])


def history(cfg, unit, trades=None, stress_trades=None, now_t=None, solo_cfg=None, fly_cfg=None):
    """The plan replayed over the backtests, from the first month Option Picks, the Saturday Fly and the One Trade Plan have data (Jan and Feb 2024)."""
    tr = history_trades(False, solo_cfg, fly_cfg) if trades is None else trades
    st = history_trades(True, solo_cfg, fly_cfg) if stress_trades is None else stress_trades
    opt = [x["entry_t"] for x in tr if x["strat"] == "optpicks"]
    if not tr:
        return None
    first = ym(min(opt)) if opt else ym(tr[0]["entry_t"])
    y, m = map(int, first.split("-"))
    t0 = int(datetime(y, m, 1, tzinfo=IST).timestamp())
    last = ym(now_t or time.time())
    keep = lambda rows: [x for x in rows if x["entry_t"] >= t0]
    tgt = cfg["target_pct"]
    views = {}
    for key, rows, rules in (("rules", keep(tr), True), ("plain", keep(tr), False), ("stress", keep(st), True)):
        res = replay(rows, cfg, unit, rules=rules, monthly_resume=True)
        views[key] = {**month_stats(res, first, last, tgt), "curve": _thin(res["curve"]),
                      "by": {k: {"net": res["state"]["strategies"][k]["pnl"], "max_dd": res["state"]["strategies"][k]["maxdd"], "taken": res["state"]["strategies"][k]["taken"],
                                 "skipped": res["state"]["strategies"][k]["skipped"]} for k in ORDER}}
    scale = []
    for f in (0.25, 0.5, 0.75, 1.0):
        s = month_stats(replay(keep(tr), cfg, unit, rules=True, monthly_resume=True, scale=f), first, last, tgt)["summary"]
        if s:
            scale.append({"size": f, "avg_pct": s["avg_pct"], "hit": s["hit"], "months": s["months"], "negative": s["negative"], "worst_pct": s["worst_pct"],
                      "max_dd_pct": s["max_dd_pct"], "stops": s["stops"]})
    fl = [x for x in tr if x["strat"] == "flush"]
    return {"from": first, "to": last, "views": views, "scale": scale, "target_pct": tgt, "stop_pct": cfg["month_loss_pct"],
            "counts": {k: sum(1 for x in keep(tr) if x["strat"] == k) for k in ORDER},
            "flush_note": _ends(tr) + (f"Flush Short is in this table only from {ym(fl[0]['entry_t'])} (the site has {len(fl)} of its trades). Its 26-month replay averaged about "
                           "1.7 trades and about $42 a month on a $10,000 position, only in falling markets.") if fl else
                          "Flush Short has no trades in this table yet. Its 26-month replay averaged about 1.7 trades and about $42 a month on a $10,000 position."}


def _ends(tr):
    """The One Trade Plan and the Saturday Fly are backtest files that end on a day; Option Picks and Flush Short go on by themselves."""
    last = {k: max((x["exit_t"] for x in tr if x["strat"] == k), default=None) for k in ("solo", "fly")}
    return "".join(f"The {INFO[k]['name']} part ends on {_ist(t, '%d %b %Y')}. " for k, t in last.items() if t)


def _thin(curve, n=400):
    if len(curve) <= n:
        return [{"t": iso(datetime.fromtimestamp(t, timezone.utc)), "v": v} for t, v in curve]
    step = len(curve) / n
    pts = [curve[int(i * step)] for i in range(n)] + [curve[-1]]
    return [{"t": iso(datetime.fromtimestamp(t, timezone.utc)), "v": v} for t, v in pts]


# ================================================================ live sources
def _ts(text):
    return parse_iso(text).timestamp() if text else 0.0


async def solo_live(start_t):
    """The One Trade Plan's paper trades. Each brings the capital it was opened with as its own unit: a later change on its page does not move it."""
    import solo
    out = []
    async for d in db[solo.COLL].find({"status": {"$in": ["open", "closed"]}}):
        r, cfg, q = d.get("rule") or {}, d.get("settings") or {}, d.get("qty") or 0.0
        if not d.get("legs") or not r.get("entry_ts") or not cfg.get("capital") or r["entry_ts"] < start_t:
            continue
        done = d["status"] == "closed" and r.get("net") is not None and r.get("exit_ts")
        out.append({"id": f"solo:{d['_id']}", "strat": "solo", "entry_t": int(r["entry_ts"]), "exit_t": int(r["exit_ts"]) if done else None, "status": "CLOSED" if done else "OPEN",
                    "net": r["net"] if done else r.get("pnl_now") or 0.0, "label": d.get("name") or solo.SOLO, "close_t": solo.end_ts(d),
                    "unit": {"capital": cfg["capital"], "margin": cfg["capital"], "position": round(q * (d.get("spot") or 0.0) * len(d["legs"]), 2)},
                    **({"orders": [{"what": f"{'put' if x[2] == 'P' else 'call'} {x[1]:,.0f}", "sold": r["fills"][i], "at": solo.order_price(r["fills"][i], d["take"])} for i, x in enumerate(d["legs"])],
                        "take": d["take"]} if not done and d.get("take") and r.get("fills") else {})})
    return out


async def fly_live(start_t):
    """The Saturday Fly's paper trades, with the capital and margin each was opened with."""
    import satpaper as sp
    out = []
    async for d in db[sp.COLL].find({"status": {"$in": ["open", "settling", "closed"]}}):
        r, cfg = d.get("rule") or {}, d.get("settings") or {}
        if not d.get("lots") or not cfg.get("capital"):
            continue
        et, st = sp.times(date.fromisoformat(d["expiry"]))
        if et < start_t:
            continue
        done = d["status"] == "closed" and r.get("net") is not None
        out.append({"id": f"fly:{d['_id']}", "strat": "fly", "entry_t": et, "exit_t": int(r.get("exit_ts") or st) if done else None, "status": "CLOSED" if done else "OPEN",
                    "net": r["net"] if done else r.get("pnl_now") or 0.0, "label": f"Iron fly {d['expiry']}" + (", half size" if d.get("share", 1.0) < 1 else ""), "close_t": d.get("close") or st,
                    "unit": {"capital": cfg["capital"], "margin": d.get("capital_used") or cfg["capital"], "position": round(d["lots"] * 0.001 * (d.get("spot") or 0.0) * 2, 2)}})
    return out


async def live_trades(start_t, sizing=None, strats=None, joined=None):
    """Paper (or real) trades of the strategies since the fund started, as page-size trades.
    sizing: the Option Picks page size these trades are priced at; sync() passes the one it sized the fund's units with, so the two always agree.
    strats: which ones (the fund's own four when not given; the BTC Dashboard also asks for "elite"). joined: {strategy: when it joined the fund}."""
    want = tuple(strats or ORDER)
    since = {k: max(start_t, _ts((joined or {}).get(k))) for k in want}
    out = []
    if "solo" in want:
        out += await solo_live(since["solo"])
    if "fly" in want:
        out += await fly_live(since["fly"])
    if {"elite", "optpicks", "flush"} & set(want):
        out += await _older(start_t, sizing, want)
    return sorted(out, key=lambda x: x["entry_t"])


async def _older(start_t, sizing, want):
    import elite
    import flush
    import optpicks
    out = []
    async for t in db.elite_trades.find({"status": {"$in": ["OPEN", "CLOSED"] if "elite" in want else []}}):
        if (t.get("entry_t") or 0) < start_t:
            continue
        opened = t["status"] == "OPEN"
        out.append({"id": f"elite:{t['_id']}", "strat": "elite", "entry_t": t["entry_t"], "exit_t": t.get("exit_t"), "status": t["status"],
                    "net": elite.Engine.unrealized(t, elite.ENGINE.last_price) if opened else t.get("net"),
                    "label": f"{t.get('wb')} {t.get('side')}" + ("" if t.get("mode") == "PAPER" else f" · {t.get('mode')}")})
    sizing = sizing or optpicks.STATE.get("sizing") or dict(optpicks.SIZING_DEFAULT)
    async for t in db.opt_live.find({"key": OPT_KEY, "status": {"$in": ["OPEN", "CLOSED"] if "optpicks" in want else []}}):
        if not (t.get("legs") and t.get("price") and t.get("entry_ist")):
            continue
        et = int(datetime.fromisoformat(t["entry_ist"]).replace(tzinfo=IST).timestamp())
        if et < start_t:
            continue
        p = optpicks.price(t, sizing)
        d = date.fromisoformat(t["day"])
        closed = t["status"] == "CLOSED" and p.get("net") is not None
        out.append({"id": f"optpicks:{t['_id']}", "strat": "optpicks", "entry_t": et, "exit_t": optpicks.settle_t(d) if closed else None,
                    "status": "CLOSED" if closed else "OPEN", "net": p.get("net") if closed else 0.0, "label": f"Short straddle {t['day']}"})
    for r in ((flush.STATE.get("data") or {}).get("rows") or []) if "flush" in want else []:
        if r.get("status") in ("OPEN", "CLOSED") and (r.get("fill_t") or 0) >= start_t:
            out.append({"id": f"flush:{r['signal_id']}", "strat": "flush", "entry_t": r["fill_t"], "exit_t": r.get("exit_t"), "status": r["status"], "net": r.get("net"),
                        "label": "Flush SHORT"})
    return sorted(out, key=lambda x: x["entry_t"])


# ================================================================ signal checks
def _chk(name, status, detail, more=None):
    return {"name": name, "status": status, "detail": detail, "more": more}


def candle_gaps(b5, step=300):
    """(missing candles, longest gap in candles, where it starts)."""
    missing, worst, at = 0, 0, None
    for a, b in zip(b5, b5[1:]):
        g = (b["t"] - a["t"]) // step - 1
        if g > 0:
            missing += g
            if g > worst:
                worst, at = g, a["t"] + step
    return missing, worst, at


def _bot_alive(beat, now_t, limit=600):
    """A paper bot writes a heartbeat after every pass."""
    if beat.get("error"):
        return _chk("Paper bot", "FAIL", str(beat["error"])[:160])
    if not beat.get("computed_at"):
        return _chk("Paper bot", "WAIT", "The first pass is due a few minutes after a restart.")
    age = now_t - parse_iso(beat["computed_at"]).timestamp()
    return _chk("Paper bot", "OK" if age <= limit else "FAIL", f"last pass {int(age)} s ago, no error")


async def check_solo(now_t):
    import solo
    cfg = await solo.settings()
    docs = {d["_id"]: d async for d in db[solo.COLL].find({})}
    today = datetime.fromtimestamp(now_t, IST).date()
    due, d = [], solo.FIRST_DAY
    while d <= today + timedelta(days=1):
        for c in solo.ORDER:
            slot = solo.CHECKS[c]["slot"]
            if solo.trades_on(d, slot) and now_t > solo.entry_ts(d, slot) + 900:
                due.append(f"{d.isoformat()}-{c}")
        d += timedelta(days=1)
    norec = [x for x in due if x not in docs]
    took = [x for x in due if (docs.get(x) or {}).get("status") in ("open", "closed")]
    bad = [x for x in due if (docs.get(x) or {}).get("status") == "skipped"]
    out = [_chk("Every check made", ("OK" if not norec else "FAIL") if cfg["enabled"] else "WARN",
                "its paper bot is switched off on its own page" if not cfg["enabled"] else
                f"{len(due)} checks since {solo.FIRST_DAY.strftime('%d %b')}: {len(took)} traded, {len(due) - len(took) - len(bad) - len(norec)} no trade by the rules, {len(bad)} skipped" + (f"; no record: {', '.join(norec[-3:])}" if norec else ""),
                "The plan looks at 23:30, 09:30 and 12:30 IST, never for a Saturday expiry.")]
    out.append(_chk("No trade lost to missing prices", "OK" if not bad else "WARN", "none" if not bad else f"{len(bad)} skipped, last {bad[-1]}: {docs[bad[-1]].get('why')}"))
    tr = sorted((d for d in docs.values() if (d.get("rule") or {}).get("entry_ts") and d.get("status") in ("open", "closed")), key=lambda d: d["rule"]["entry_ts"])
    over = [b["_id"] for a, b in zip(tr, tr[1:]) if b["rule"]["entry_ts"] < (a["rule"].get("exit_ts") or now_t)]
    out.append(_chk("Only one trade at a time", "OK" if not over else "FAIL", f"{len(tr)} trades, none overlap" if not over else f"overlapping: {', '.join(over[-3:])}"))
    late = [d["_id"] for d in tr if not d.get("seen_live")]
    out.append(_chk("Entries seen live", "OK" if not late else "WARN", f"{len(tr)} of {len(tr)} trades" if not late else f"{len(late)} rebuilt from Delta's history after the entry: {', '.join(late[-3:])}"))
    out.append(_bot_alive(solo.HEARTBEAT, now_t))
    return out


async def check_fly(now_t):
    import satpaper as sp
    cfg = await sp.settings()
    docs = {d["_id"]: d async for d in db[sp.COLL].find({})}
    due, d = [], sp.FIRST_EXPIRY
    while sp.times(d)[0] + 3900 < now_t:
        due.append(d.isoformat())
        d += timedelta(days=7)
    norec = [x for x in due if x not in docs or not docs[x].get("status")]
    calm = [x for x in due if (docs.get(x) or {}).get("status") == "skipped" and docs[x].get("share") == 0]     # a volatile week: the rule itself says no trade
    skip = [x for x in due if (docs.get(x) or {}).get("status") == "skipped" and x not in calm]
    out = [_chk("Every Friday 21:30 entry", ("OK" if not norec and not skip else "FAIL" if norec else "WARN") if cfg["enabled"] else "WARN",
                "its paper bot is switched off on its own page" if not cfg["enabled"] else
                f"{len(due)} weeks since {sp.FIRST_EXPIRY.strftime('%d %b')}: {len(due) - len(norec) - len(skip) - len(calm)} traded" + (f", {len(calm)} volatile or thin weeks without a trade" if calm else "") + (f", skipped {', '.join(skip[-3:])}" if skip else "") + (f", no record {', '.join(norec[-3:])}" if norec else ""))]
    unset = [x for x in due if (docs.get(x) or {}).get("status") in ("open", "settling") and now_t > sp.times(date.fromisoformat(x))[1] + 6 * 3600]
    out.append(_chk("Settled at Delta's price", "OK" if not unset else "FAIL", "every finished week has its settlement" if not unset else f"no settlement yet for {', '.join(unset)}"))
    sized = [x for x in due if x >= "2027-01-01" and "share" in (docs.get(x) or {})]
    wrong = [x for x in sized if docs[x]["share"] != (sp.gate(docs[x].get("rv30"), docs[x].get("iv"), docs[x].get("dvol"))[0] if docs[x].get("version") else sp.share_of(docs[x].get("rv30")))]
    out.append(_chk("Only calm weeks with a fair premium", "WAIT" if not sized else "OK" if not wrong else "FAIL",
                    "no week has come under this rule yet (calm weeks only since 29 Dec 2026, a fair premium since 1 Jan 2027)" if not sized else f"{len(sized)} weeks read by the rule" + (f"; {len(wrong)} do not match" if wrong else "")))
    out.append(_bot_alive(sp.HEARTBEAT, now_t))
    return out


async def check_flush(now_t):
    import engine
    import flush
    d = flush.STATE.get("data")
    if not d:
        return [_chk("Signals", "WAIT", "The journal is still loading (a few minutes after a restart).")]
    rows = d.get("rows") or []
    out = [_chk("Scalp signals read", "OK" if rows else "WAIT", f"{len(rows)} signals checked" + (f", {rows[-1]['time_ist']} to {rows[0]['time_ist']} IST" if rows else ""))]
    nodata = [r for r in rows if "not available" in (r.get("reason") or "")]
    out.append(_chk("Market data for every signal", "OK" if not nodata else "WARN",
                    "RSI, ATR, trends and the 30-day change are present for every signal" if not nodata else
                    f"{len(nodata)} signals without data, last {nodata[0]['time_ist']} IST ({nodata[0]['reason']})"))
    tr = [r for r in rows if r.get("status") in ("OPEN", "CLOSED")]
    wrong = [r for r in tr if abs(r["sl"] - (r["entry"] + r["d"])) > 0.01 or abs(r["tp"] - (r["entry"] - flush.RR * r["d"])) > 0.01]
    out.append(_chk("Stop and target follow the rule", "OK" if not wrong else "FAIL",
                    f"{len(tr)} trades: stop = entry + 1R, target = entry − {flush.RR:g}R" + (f"; {len(wrong)} do not match" if wrong else "")))
    mk = d.get("market_now") or {}
    out.append(_chk("Market type now", "OK" if mk else "WARN",
                    f"{mk.get('type')} (BTC {mk.get('chg30', 0):+.1%} over 30 days): " + ("signals are being taken" if mk.get("active") else "standing aside, it trades only in a Down market")
                    if mk else "the 30-day change could not be read"))
    try:
        age = now_t - parse_iso(engine.STATE.get("computed_at")).timestamp()
    except Exception:
        age = None
    out.append(_chk("Signal engine running", "OK" if age is not None and age <= 60 else "FAIL", "no reading" if age is None else f"last calculation {int(age)} s ago"))
    out.append(_chk("Journal", "OK" if not d.get("error") and not flush.STATE.get("error") else "FAIL", flush.STATE.get("error") or "running, no error"))
    return out


async def check_optpicks(now_t):
    import optpicks
    out = []
    docs = [d async for d in db.opt_live.find({"key": OPT_KEY})]
    by_day = {d["day"]: d for d in docs}
    if not docs:
        out.append(_chk("Daily entry", "WAIT", "No live day yet."))
    else:
        d0, today = date.fromisoformat(min(by_day)), datetime.fromtimestamp(now_t, IST).date()
        due, d = [], d0
        while d <= today:
            if now_t > optpicks.live_entry_t(OPT_KEY, d) + 240:
                due.append(d.isoformat())
            d += timedelta(days=1)
        norec = [x for x in due if x not in by_day]
        missed = [x for x in due if (by_day.get(x) or {}).get("status") == "MISSED"]
        took = [x for x in due if (by_day.get(x) or {}).get("status") in ("OPEN", "CLOSED")]
        rule = [x for x in due if (by_day.get(x) or {}).get("status") == "SKIPPED"]
        out.append(_chk("Daily entry at 17:03 IST", "OK" if not norec and not missed else "FAIL",
                        f"{len(due)} days since {d0.strftime('%d %b')}: {len(took)} traded, {len(rule)} skipped by its rules" +
                        (f", {len(missed)} MISSED ({', '.join(missed[-3:])}: {by_day[missed[-1]].get('reason')})" if missed else "") +
                        (f", {len(norec)} with no record ({', '.join(norec[-3:])})" if norec else ""),
                        "Its rule skips a day when one of the three price checks fails, or when the Saturday Fly or a Down Strangle still uses the money."))
        chk = [d for d in docs if d.get("fill_checked") and d.get("legs")]
        legs = [l for d in chk for l in d["legs"]]
        unreal = sum(1 for l in legs if not l.get("real"))
        out.append(_chk("Paper fills against real trades", "OK" if legs and not unreal else "WAIT" if not legs else "WARN",
                        "no checked trade yet" if not legs else f"{len(legs) - unreal} of {len(legs)} legs had a real Delta trade at our price or better within 2 minutes"))
        sizing = optpicks.STATE.get("sizing") or dict(optpicks.SIZING_DEFAULT)
        bt = {r["day"]: r for r in (optpicks.STATE.get("rows") or {}).get(OPT_KEY) or []}
        skips = optpicks.STATE.get("skips") or {}
        diffs, clash = [], []
        older = sum(1 for d in docs if d.get("rule") != optpicks.SSTR_RULE and d.get("status") == "CLOSED")
        for d in docs:
            if d.get("rule") != optpicks.SSTR_RULE:                       # traded under an earlier rule: the backtest of the 17:03 rule is another trade
                continue
            b, live_took = bt.get(d["day"]), d.get("status") == "CLOSED" and d.get("legs")
            if live_took and b and b.get("net") is not None:
                ln = optpicks.price(d, sizing).get("net")
                if ln is not None:
                    diffs.append((abs(ln - b["net"]), d["day"], ln, b["net"]))
            elif (live_took and (OPT_KEY, d["day"]) in skips) or (d.get("status") == "SKIPPED" and b):
                clash.append(d["day"])
        big = [x for x in diffs if x[0] > max(15.0, 0.25 * abs(x[3]))]
        if clash:
            out.append(_chk("Paper result matches the backtest", "WARN", f"paper and backtest disagree on taking the trade on {', '.join(clash[-3:])}"))
        elif not diffs:
            out.append(_chk("Paper result matches the backtest", "WAIT", "no closed day under the 17:03 rule yet" + (f" ({older} earlier trades ran older rules)" if older else "")))
        else:
            w = max(diffs)
            out.append(_chk("Paper result matches the backtest", "WARN" if big else "OK",
                            f"{len(diffs)} days compared, largest difference ${w[0]:,.2f} on {w[1]} (paper {w[2]:+,.2f}, backtest {w[3]:+,.2f})",
                            "The practice trade is sold at the best bid at 17:03; the backtest uses the first real trade after 17:03, 2% lower, so small differences are normal."))
    last_bt = None
    async for x in db.opt_backtest.find({}, {"_id": 1}).sort("_id", -1).limit(1):
        last_bt = x["_id"]
    last_bt = max(last_bt or "", optpicks.HISTORY_TO.isoformat())
    today = datetime.fromtimestamp(now_t, IST).date()
    want = today if now_t >= optpicks.settle_t(today) + 2400 else today - timedelta(days=1)
    out.append(_chk("Backtest up to date", "OK" if last_bt >= want.isoformat() else "WARN", f"real Delta prices checked up to the {last_bt} expiry"))
    out.append(_chk("Engine", "OK" if not optpicks.STATE.get("error") else "FAIL", optpicks.STATE.get("error") or "running, no error"))
    return out


async def check_server(now_t):
    import elite
    out = []
    b5 = elite.STATE.get("bars5") or []                # the site's 5-minute candle store (it is filled by the Elite 4 Edge loop)
    if not b5:
        out.append(_chk("5-minute candles", "WAIT", "The candle store is still loading (a few minutes after a restart)."))
    else:
        missing, worst, at = candle_gaps(b5)
        out.append(_chk("5-minute candles, no gaps", "OK" if missing == 0 else "FAIL" if worst >= 12 else "WARN",
                        f"{len(b5):,} candles since {_ist(b5[0]['t'], '%d %b %Y')}, {missing} missing" + (f" (longest gap {worst * 5} min from {_ist(at)} IST)" if missing else "")))
        age = now_t - (b5[-1]["t"] + 300)
        out.append(_chk("Latest candle on time", "OK" if age <= 720 else "FAIL", f"last candle closed {_ist(b5[-1]['t'] + 300, '%d %b %H:%M')} IST, {int(age // 60)} min ago"))
    try:
        ts = [r["at_dt"] async for r in db.server_stats.find({}, {"at_dt": 1}).sort("at_dt", 1)]
    except Exception:
        ts = []
    ts = [x.replace(tzinfo=timezone.utc).timestamp() if x.tzinfo is None else x.timestamp() for x in ts]
    if len(ts) >= 2:
        gaps = [(a, b - a) for a, b in zip(ts, ts[1:]) if b - a > 660]
        out.append(_chk("Server running without a break", "OK" if not gaps else "WARN",
                        f"heartbeat every 5 minutes since {_ist(ts[0], '%d %b %H:%M')} IST, " + ("no break" if not gaps else
                        f"{len(gaps)} breaks, longest {max(g for _, g in gaps) / 60:.0f} min (from {_ist(max(gaps, key=lambda x: x[1])[0], '%d %b %H:%M')} IST)"),
                        "An update of the site restarts the server for about a minute. An entry that falls in a longer break can be late; the strategies record that as skipped, missed or rebuilt."))
    else:
        out.append(_chk("Server running without a break", "WAIT", "The heartbeat history is still short."))
    try:
        from sources import REGISTRY, WS
        ok = WS.get("status") == "connected"
        c = REGISTRY.get("delta_candles")
        cs = c.public()["status"] if c else None
        out.append(_chk("Delta price feed", "OK" if ok and cs in (None, "ok") else "FAIL", f"websocket {WS.get('status')}" + (f", candles {cs}" if cs else "")))
    except Exception as e:
        out.append(_chk("Delta price feed", "WARN", f"could not be read ({str(e)[:80]})"))
    return out


async def integrity():
    now_t = time.time()
    res = {}
    for key, fn in (("solo", check_solo), ("optpicks", check_optpicks), ("fly", check_fly), ("flush", check_flush), ("server", check_server)):
        try:
            res[key] = await fn(now_t)
        except Exception as e:
            log.exception("integrity %s", key)
            res[key] = [_chk("Check", "FAIL", f"the check itself failed: {str(e)[:160]}")]
    allc = [c for v in res.values() for c in v]
    res["summary"] = {"ok": sum(c["status"] == "OK" for c in allc), "total": len(allc), "warn": sum(c["status"] == "WARN" for c in allc),
                      "fail": sum(c["status"] == "FAIL" for c in allc), "wait": sum(c["status"] == "WAIT" for c in allc), "at": iso(now_utc())}
    return res


# ================================================================ decisions
def decisions(cfg, unit, res, integ, flush_market, nexts, hist):
    """nexts: {strategy: "24 Dec 23:30 IST, Down Strangle"}: the next entry, if it is known."""
    st, cap = res["state"], cfg["capital"]
    out = []
    tgt, lim = cfg["target_pct"] / 100 * cap, cfg["month_loss_pct"] / 100 * cap
    if st["stop_all"]:
        out.append({"key": "fund", "status": "STOPPED", "text": f"Fund stopped: {st['stop_all']}. No strategy opens a trade until an admin presses Resume all."})
    elif st["month_stop"]:
        out.append({"key": "fund", "status": "STOPPED", "text": f"Month stop: this month is down ${-st['month_net']:,.0f} (limit ${lim:,.0f}). New trades start again next month."})
    elif st["target_hit"]:
        out.append({"key": "fund", "status": "TARGET", "text": f"Monthly target reached: +${st['month_net']:,.0f} of ${tgt:,.0f}. " +
                    ("Locked: no new trades until next month." if cfg["lock_at_target"] else "Trading continues (lock at target is off).")})
    else:
        out.append({"key": "fund", "status": "TRADE", "text": f"Fund active. This month {'+' if st['month_net'] >= 0 else '−'}${abs(st['month_net']):,.0f} of the ${tgt:,.0f} target; "
                    f"room to the month stop ${lim + st['month_net']:,.0f}."})
    for k in ORDER:
        s, sc = st["strategies"][k], res["scap"][k]
        nm = INFO[k]["name"]
        if sc <= 0 or res["room"][k] <= 0:
            out.append({"key": k, "status": "OFF", "text": f"{nm}: no money for it."}); continue
        size = f"${res['room'][k]:,.0f} (position {'up to ' if k in ("solo", "fly") else ''}${unit[k]['position'] * res['K'][k]:,.0f})"
        room = cfg["strat_dd_pct"][k] / 100 * sc + s["dd"]
        if s["paused"]:
            out.append({"key": k, "status": "PAUSED", "text": f"{nm}: paused, {s['paused']}. Press Resume to let it trade again."})
        elif k == "flush" and flush_market and not flush_market.get("active"):
            out.append({"key": k, "status": "STAND ASIDE", "text": f"{nm}: standing aside. BTC is {flush_market.get('chg30', 0):+.1%} over 30 days ({flush_market.get('type')} market); it trades only below −5%."})
        elif s["open_trades"]:
            out.append({"key": k, "status": "IN TRADE", "text": f"{nm}: in a trade, ${s['in_use']:,.0f} in use. Room to its stop ${room:,.0f}."})
        else:
            extra = f" Next entry {nexts[k]}." if (nexts or {}).get(k) else ""
            out.append({"key": k, "status": "TRADE", "text": f"{nm}: waiting for its next {'signal' if k == 'flush' else 'entry'} with {size}. Room to its stop ${room:,.0f}.{extra}"})
    if integ:
        sm = integ.get("summary") or {}
        bad = [f"{INFO.get(g, {'name': 'Server'})['name']}: {c['name']}" for g in (*ORDER, "server") for c in integ.get(g, []) if c["status"] in ("FAIL", "WARN")]
        out.append({"key": "signals", "status": "OK" if not bad else "CHECK", "text": f"Signal check: {sm.get('ok')} of {sm.get('total')} checks pass." +
                    (f" Look at: {'; '.join(bad[:4])}." if bad else "")})
    h = ((hist or {}).get("views") or {}).get("rules", {}).get("summary")
    if h:
        out.append({"key": "target", "status": "INFO", "text": f"Target check: in the backtest this plan reached {cfg['target_pct']:g}% in {h['hit']} of {h['months']} months "
                    f"(average {h['avg_pct']:+.1f}%, worst {h['worst_pct']:+.1f}%). A target cannot be forced; the fund never raises size to chase it."})
    out.append({"key": "real", "status": "PAPER", "text": "Paper fund: no order is sent. Orders for the One Trade Plan and the Saturday Fly are made only by the Option Bot, on its own page and with its own switches."})
    return out


# ================================================================ sync and dashboard
REPAIR = "repair-2026-12-23-page-size"
FALSE_STOP = r"^(fund stopped \(fund down|strategy paused \(down) "


async def repair(unit):
    """Once (23 Dec 2026): take away what the multiplied Option Picks results had left in the book. The sizes themselves are put right by frozen_k().
    - trades the fund skipped because of the fund stop or the strategy pause that the multiplied figures caused are decided again by the rules;
    - the log lines of those stops, of the monthly target and of the multiplied Option Picks results are removed: the pass that follows writes the
      Option Picks results again at their true amounts, and a stop or a target that is real is written again too; one line says what was corrected;
    - every Option Picks trade the fund took gets its position written down (margin x the page's leverage, 25x on that day and since the fund began),
      so that a later change of leverage on the page cannot move it either.
    Returns the number of trades to decide again, or None when the repair was done before."""
    if await db.fund_events.find_one({"_id": REPAIR}, {"_id": 1}):
        return None
    n = (await db.fund_trades.delete_many({"decision": "SKIPPED", "reason": {"$regex": FALSE_STOP}})).deleted_count
    await db.fund_events.delete_many({"kind": {"$in": ["pause", "fund_stop", "month_stop", "target"]}})
    await db.fund_events.delete_many({"kind": "skipped", "text": {"$regex": r"(fund stopped \(fund down|strategy paused \(down) "}})
    await db.fund_events.delete_many({"_id": {"$regex": "^closed:optpicks:"}})
    u = unit["optpicks"]
    if u.get("margin") and u.get("position"):
        async for d in db.fund_trades.find({"strat": "optpicks", "decision": "TAKEN", "position": {"$exists": False}}):
            if d.get("margin"):
                await db.fund_trades.update_one({"_id": d["_id"]}, {"$set": {"position": round(d["margin"] * u["position"] / u["margin"], 2), "position_from": "margin x page leverage, written by the repair of 23 Dec 2026"}})
    await event("correction", "Correction, 23 Dec 2026: the fund's Option Picks results had been multiplied each time the Option Picks page size was changed. "
                "Every trade is now counted at the size the fund really took. The fund stop and the Option Picks pause that the multiplied figures caused "
                f"never happened and are removed; {n} trade{'' if n == 1 else 's'} skipped because of them {'is' if n == 1 else 'are'} decided again by the rules.", "warn", key=REPAIR)
    return n


async def sync():
    import flush
    import optpicks
    cfg = await settings()
    import satpaper
    import solo
    sizing = await optpicks.get_sizing()                  # read once: the fund's units and the trades' prices below must use the same page size
    solo_cfg, fly_cfg = await solo.settings(), await satpaper.settings()
    unit = units(sizing, solo_cfg, fly_cfg)
    fixed = await repair(unit)                            # None except on the one pass that repairs (23 Dec 2026)
    again = " (decided again after the correction of 23 Dec 2026)" if fixed is not None else ""
    start_t = parse_iso(cfg["start"]).timestamp()
    src = await live_trades(start_t, sizing, joined=cfg.get("joined"))
    led = {d["_id"]: d async for d in db.fund_trades.find({})}
    ctl = [{"t": c["t"], "action": c["action"], "strat": c.get("strat")} async for c in db.fund_controls.find({"t": {"$gte": start_t}}).sort("t", 1)]
    res = replay(src, cfg, unit, controls=ctl, rules=True, frozen=led)
    for r in res["rows"]:
        if r["id"] in led:
            continue
        doc = {"_id": r["id"], "strat": r["strat"], "label": r["label"], "entry_t": r["entry_t"], "decision": r["decision"], "reason": r["reason"], "k": r["k"],
               "margin": r["margin"], "position": r["position"], "decided_at": iso(now_utc())}
        try:
            await db.fund_trades.insert_one(doc)
        except Exception:
            continue
        nm = INFO[r["strat"]]["name"]
        if r["decision"] == "TAKEN":
            await event("taken", f"{nm} · {r['label']}: taken with ${r['margin']:,.0f}{again}.", key=f"taken:{r['id']}")
        else:
            await event("skipped", f"{nm} · {r['label']}: not taken by the fund ({r['reason']}){again}.", "warn", key=f"skipped:{r['id']}")
    for e in res["events"]:
        await event(e["kind"], e["text"], e["level"], at=iso(datetime.fromtimestamp(e["t"], timezone.utc)), key=e["key"])
    for r in res["rows"]:
        recent = (r.get("exit_t") or 0) > time.time() - 2 * 86400
        if r["status"] == "CLOSED" and r["decision"] == "TAKEN" and r.get("net") is not None and (recent or (fixed is not None and r["strat"] in REPRICED)):   # the repair pass writes every Option Picks result again
            await event("closed", f"{INFO[r['strat']]['name']} · {r['label']}: closed {'+' if r['net'] >= 0 else '−'}${abs(r['net']):,.2f} for the fund.",
                        at=iso(datetime.fromtimestamp(r["exit_t"], timezone.utc)) if r.get("exit_t") else None, key=f"closed:{r['id']}")
    now = time.time()
    if STATE["history"] is None or now - STATE["history_at"] > 600 or STATE.get("history_cfg") != _cfg_key(cfg, unit):
        try:
            ready = bool((optpicks.STATE.get("rows") or {}).get(OPT_KEY))      # Option Picks' backtest is loaded a little after a restart; the other two are files
            STATE.update(history=history(cfg, unit, solo_cfg=solo_cfg, fly_cfg=fly_cfg) if ready else None, history_at=now if ready else 0.0, history_cfg=_cfg_key(cfg, unit))
        except Exception as e:
            log.exception("fund history")
            STATE["error"] = f"history: {str(e)[:160]}"
    if STATE["integrity"] is None or now - STATE["integrity_at"] > 240:
        STATE.update(integrity=await integrity(), integrity_at=now)
    st, cap = res["state"], cfg["capital"]
    today = datetime.fromtimestamp(now, IST)
    dim = calendar.monthrange(today.year, today.month)[1]
    mnet = st["month_net"] if st["month"] == ym(now) else 0.0
    tgt = cfg["target_pct"] / 100 * cap
    fmk = (flush.STATE.get("data") or {}).get("market_now")
    nexts = {}
    try:
        import board
        name = {board.SOLO: "solo", board.FLY: "fly"}
        for x in (await board.board()).get("coming") or []:
            k = name.get(x["name"])
            if k and k not in nexts and x["state"] == "run":
                nexts[k] = _ist(x["ts"], "%d %b %H:%M IST") + (f", {x['trade']} if BTC stays here" if x.get("trade") else "")
    except Exception as e:
        log.warning("fund: next entries: %s", e)
    for d in (today.date(), today.date() + timedelta(days=1), today.date() + timedelta(days=2)):
        if optpicks.live_entry_t(OPT_KEY, d) > now:
            nexts["optpicks"] = datetime.fromtimestamp(optpicks.live_entry_t(OPT_KEY, d), IST).strftime("%d %b %H:%M IST"); break
    stv = dict(st, month=ym(now), month_net=mnet, month_stop=st["month_stop"] and st["month"] == ym(now), target_hit=st["target_hit"] and st["month"] == ym(now))
    view = dict(res, state=stv)
    strategies = []
    for k in ORDER:
        s, sc = st["strategies"][k], res["scap"][k]
        open_net = sum(r["net"] or 0.0 for r in res["rows"] if r["strat"] == k and r["decision"] == "TAKEN" and r["status"] == "OPEN")
        strategies.append({"key": k, **INFO[k], "pool": k in POOL, "alloc_pct": round(sc / cap * 100, 2) if cap else 0.0, "limit": round(sc, 2), "capital": round(res["room"][k], 2), "k": round(res["K"][k], 4), "position": round(unit[k]["position"] * res["K"][k], 2),
                           "margin_per_trade": round(unit[k]["margin"] * res["K"][k], 2), "unit_capital": unit[k]["capital"], "in_use": s["in_use"], "open_trades": s["open_trades"],
                           "open_net": round(open_net, 2), "month_net": s["month_net"] if st["month"] == ym(now) else 0.0, "net": s["pnl"], "dd": s["dd"],
                           "dd_limit": round(cfg["strat_dd_pct"][k] / 100 * sc, 2), "dd_limit_pct": cfg["strat_dd_pct"][k], "paused": s["paused"], "taken": s["taken"], "skipped": s["skipped"],
                           "next": nexts.get(k), "joined": (cfg.get("joined") or {}).get(k)})
    data = {"name": NAME, "paper_only": True, "computed_at": iso(now_utc()), "settings": cfg, "defaults": DEFAULTS, "why_defaults": WHY_DEFAULT, "strategies": strategies,
            "fund": {"capital": cap, "value": round(cap + st["closed"] + st["open"], 2), "closed": st["closed"], "open": st["open"], "peak": st["peak"],
                     "dd": round(min(0.0, st["closed"] + st["open"] - st["peak"]), 2), "dd_limit": round(cfg["fund_dd_pct"] / 100 * cap, 2), "in_use": st["in_use"],
                     "in_use_pct": round(st["in_use"] / cap * 100, 2) if cap else 0.0, "pool": round(res["room"]["solo"], 2), "pool_max": cfg["pool"], "flush": round(res["room"]["flush"], 2), "keep_free": cfg["free"],
                     "max_use_pct": round((cfg["pool"] + cfg["flush"]) / cap * 100, 2) if cap else 0.0, "free": round(cap + st["closed"] - st["in_use"], 2), "stop_all": st["stop_all"], "start": cfg["start"],
                     "month": {"key": ym(now), "net": round(mnet, 2), "pct": round(mnet / cap * 100, 2) if cap else 0.0, "target_pct": cfg["target_pct"], "target": round(tgt, 2),
                               "loss_limit": round(cfg["month_loss_pct"] / 100 * cap, 2), "gap": round(max(0.0, tgt - mnet), 2), "days_left": dim - today.day + 1,
                               "per_day": round(max(0.0, tgt - mnet) / (dim - today.day + 1), 2), "stopped": stv["month_stop"], "target_hit": stv["target_hit"]}},
            "decisions": decisions(cfg, unit, view, STATE.get("integrity"), fmk, nexts, STATE.get("history")),
            "ledger": [dict(r, entry_ist=_ist(r["entry_t"], "%Y-%m-%d %H:%M"), exit_ist=_ist(r["exit_t"], "%Y-%m-%d %H:%M") if r.get("exit_t") else None,
                            name=INFO[r["strat"]]["name"]) for r in res["rows"][::-1][:300]]}
    STATE.update(computed_at=data["computed_at"], data=data, error=None)
    return data


def _cfg_key(cfg, unit):
    return repr(sorted((k, repr(v)) for k, v in cfg.items() if k not in ("start", "joined"))) + repr(sorted((k, v["capital"], v["position"]) for k, v in unit.items()))


async def dashboard(is_admin=False):
    d = STATE.get("data")
    if not d:
        return {"name": NAME, "paper_only": True, "loading": True, "error": STATE.get("error"), "is_admin": is_admin}
    events = [{k: v for k, v in e.items() if k != "_id"} async for e in db.fund_events.find({}).sort("at", -1).limit(120)]
    out = {**d, "events": events, "history": STATE.get("history"), "integrity": STATE.get("integrity"), "error": STATE.get("error"), "is_admin": is_admin}
    if is_admin:
        try:
            import autotrade
            import broker_keys
            ks, rate = await broker_keys.status(), float((await autotrade.settings()).get("usd_inr") or 85.0)
            out["exchange"] = {m: {"connected": bool(ks[m].get("active")), "balance_inr": ks[m].get("checked_balance_inr"),
                                   "balance_usd": round(ks[m]["checked_balance_inr"] / rate, 2) if ks[m].get("checked_balance_inr") is not None else None,
                                   "checked_at": ks[m].get("checked_at"), "error": ks[m].get("check_error")} for m in ("TESTNET", "LIVE")}
        except Exception as e:
            out["exchange"] = {"error": str(e)[:120]}
    return out


async def control(action, strat, by):
    """pause / resume one strategy, stop_all / resume_all, restart (new empty fund book from now)."""
    if action in ("pause", "resume"):
        if strat not in ORDER:
            raise ValueError("Unknown strategy")
        text = f"{INFO[strat]['name']} {'paused' if action == 'pause' else 'resumed'} by {by}." + (" Its drawdown is measured afresh from now." if action == "resume" else "")
    elif action == "stop_all":
        text = f"STOP ALL by {by}: the fund takes no new trade until Resume all."
    elif action == "resume_all":
        text = f"Resume all by {by}: the fund trades again; its drawdown is measured afresh from now."
    elif action == "restart":
        await db.fund_trades.delete_many({})
        await db.fund_controls.delete_many({})
        await db.fund_settings.update_one({"_id": "cfg"}, {"$set": {"start": iso(now_utc()), "plan": PLAN}, "$unset": {"joined": ""}}, upsert=True)
        await event("start", f"Fund book restarted by {by}: P&L, peaks and stops begin again from now. Settings are kept.", "warn")
        return await sync()
    else:
        raise ValueError("Unknown action")
    await db.fund_controls.insert_one({"t": time.time(), "action": action, "strat": strat if action in ("pause", "resume") else None, "by": by, "at": iso(now_utc())})
    await event("control", text, "warn")
    return await sync()


async def loop():
    await asyncio.sleep(200)                          # after the strategies' first calculations
    while True:
        try:
            await sync()
        except Exception as e:
            STATE["error"] = str(e)[:200]
            log.exception("fund manager")
        await asyncio.sleep(60)
