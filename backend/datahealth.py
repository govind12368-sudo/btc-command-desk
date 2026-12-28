"""Data Health: every feed and every calculation loop in one place (admin page).

Feeds: the source adapters (Delta REST, Binance, OKX, news, calendar, macro …) and the Delta websocket — status, age of the last good
update against the expected interval, failures, last error. Engines: each background loop's last run against its cycle.
Plus the database (ping), the live push stream and a quick server load reading.
"""
import asyncio
import time

from core import db, now_utc, parse_iso

ENGINES = [  # module, label, cycle in seconds, key holding the last run
    ("engine", "Signal engine (scalp / swing / pillars)", 2, "computed_at"),
    ("plan_a", "Plan A – Live", 120, "computed_at"),
    ("regime", "Regime journal", 120, "computed_at"),
    ("flush", "Flush Short", 120, "computed_at"),
    ("runs", "Candle Runs", 120, "computed_at"),
    ("elite", "Elite 4 Edge", 120, "computed_at"),
    ("optpicks", "Option Picks", 900, "computed_at"),
    ("satpaper", "Saturday Fly (paper bot)", 60, "computed_at"),
    ("solo", "One Trade Plan (paper bot)", 30, "computed_at"),
    ("closing", "Closing Bell (signal)", 60, "computed_at"),
    ("sigcheck", "Signal check (option strategies)", 60, "computed_at"),
    ("optbot", "Option Bot (One Trade Plan and Saturday Fly orders)", 30, "computed_at"),
    # "Strategy Observer" left this list on 23 Dec 2026: its loop has not run since 14 Dec (page retired), so it showed WAITING for ever and the page
    # could never read "all healthy". The Market Plan and Night Strangle bots are stopped (retired 23 Dec) and are not listed either.
    ("daytype", "12-hour price levels", 60, "updated"),
    ("fundmgr", "Fund Manager (paper fund, signal checks)", 60, "computed_at"),
]


# Plain words for the owner's page (25 Dec 2026): key -> (group, name, what it is for, what happens while it does not work).
GROUPS = (("strategies", "Your strategies and bots"), ("delta", "Delta prices"), ("signals", "What Flush Short is built on"), ("market", "Other markets"), ("economy", "US economy"), ("news", "News"), ("background", "Background"))
OWN = "The strategy opens and closes nothing until it runs again; an open trade is looked at again as soon as it does."
INFO = {
    "solo": ("strategies", "One Trade Plan", "opens and closes its practice trades", OWN),
    "optpicks": ("strategies", "Option Picks", "opens, stops and settles its practice trades", OWN),
    "satpaper": ("strategies", "Saturday Fly", "opens and closes its practice trades", OWN),
    "closing": ("strategies", "Closing Bell", "gives the 5:01 PM signal and keeps its practice record", "No signal and no email today: decide yourself on Delta, or skip the day."),
    "sigcheck": ("strategies", "Signal check", "the price checks 2 minutes before every option trade and at the entry", "The checks are missing for that signal. The strategies go on by their own rules."),
    "flush": ("strategies", "Flush Short", "takes the signals its rule allows", OWN),
    "optbot": ("strategies", "Option Bot", "sends the demo orders of the One Trade Plan and the Saturday Fly", "No demo order is sent, and that trade does not count for the practice."),
    "straddle_op": ("strategies", "Option Picks order bot", "its own practice copy of Option Picks", "Its own practice copy stops. The Option Picks page goes on."),
    "straddle_sb": ("strategies", "Straddle Bot", "its own practice trades", "Its practice trades stop."),
    "fundmgr": ("strategies", "Fund Manager", "shares the money and checks the strategies", "The fund's figures stand still. The strategies go on."),
    "delta_ws": ("delta", "Delta live price", "the BTC price on every page, as it moves", "The site changes to the slower price request below."),
    "delta_ticker": ("delta", "Delta price, second way", "takes over when the live price stops", "Only a problem when the live price is away too."),
    "delta_candles": ("delta", "Delta candles", "charts, market type and Flush Short", "Charts stand still and Flush Short gets no new signal. The option strategies ask Delta for their own prices and go on."),
    "delta_product": ("delta", "Delta contract facts", "tick size and contract size", "Nothing changes for days: these facts almost never change."),
    "engine": ("signals", "Signal engine", "finds the scalp signals", "No new signal, so no new Flush Short trade."),
    "plan_a": ("signals", "Signal list", "follows each signal to its end", "Flush Short sees no new signal."),
    "regime": ("signals", "Market measures", "RSI, ATR and trend at each signal", "Flush Short cannot check its rule, so it stands aside."),
    "daytype": ("signals", "5-minute candles", "fills and exits of Flush Short, 12-hour levels", "Flush Short results wait."),
    "okx": ("market", "OKX prices", "second exchange on Live Market", "That part of Live Market shows its last values."),
    "funding_multi": ("market", "Funding, five exchanges", "funding on Live Market", "Shows its last value."),
    "etf_bitbo": ("market", "Bitcoin ETF flows", "money into and out of the US funds", "Shows its last day."),
    "fng": ("market", "Fear and Greed", "mood of the market", "Shows its last value."),
    "fed_h10": ("economy", "US dollar index", "News & Events and the market score", "Shows its last value."),
    "fed_h10_meta": ("economy", "Dollar index, release date", "tells how old the value is", "Only the date is missing."),
    "fed_h15": ("economy", "US 2-year yield", "News & Events and the market score", "Shows its last value."),
    "fed_h15_meta": ("economy", "2-year yield, release date", "tells how old the value is", "Only the date is missing."),
    "eia_brent": ("economy", "Brent oil", "News & Events and the market score", "Shows its last value."),
    "eia_meta": ("economy", "Brent oil, release date", "tells how old the value is", "Only the date is missing."),
    "bls": ("economy", "US release calendar", "dates of the big releases, and Auto-Trade's news pause", "The dates already read stay; new ones are missing."),
    "runs": ("background", "Candle Runs", "keeps its practice record", "Its record waits."), "elite": ("background", "Elite 4 Edge", "keeps its practice record", "Its record waits."),
}
FAMILY = {"delta": "delta", "delta_ws": "delta", "okx": "market", "funding_all": "market", "etf": "market", "sentiment": "market", "macro_usd": "economy", "macro_y2": "economy", "macro_brent": "economy", "calendar": "economy", "news": "news"}
_HIST = {"at": 0.0, "v": None}


def explain(x):
    """The row with its group and plain words. A news feed has the same words as the others of its kind."""
    if x["key"].startswith("news_"):
        g, n, what, down = "news", x["name"].replace(" RSS", ""), "headlines on News & Events", "Its headlines are missing. No strategy reads the news."
    else:
        g, n, what, down = INFO.get(x["key"], ("background", x["name"], "", ""))
    return {**x, "group": g, "plain": n, "what": what, "down": down}


async def history(days=7):
    """Interruptions the site repaired by itself, by group and IST day, oldest day first; kept for a minute. A long one is counted each time it was tried again."""
    from datetime import timedelta
    if _HIST["v"] and time.time() - _HIST["at"] < 60:
        return _HIST["v"]
    ist = timedelta(hours=5, minutes=30)
    today = (now_utc() + ist).date()
    lab = [(today - timedelta(days=i)).isoformat() for i in range(days - 1, -1, -1)]
    out = {}
    since = (now_utc() - timedelta(days=days + 1)).isoformat()
    async for r in db.repair_history.find({"at": {"$gte": since}, "manual": {"$ne": True}}, {"at": 1, "family": 1}):
        g, d = FAMILY.get(r.get("family")), (parse_iso(r["at"]) + ist).date().isoformat()
        if g and d in lab:
            out.setdefault(g, [0] * days)[lab.index(d)] += 1
    _HIST.update(at=time.time(), v={"days": lab, "groups": out})
    return _HIST["v"]


def _age(ts):
    try:
        return max(0.0, (now_utc() - parse_iso(ts)).total_seconds()) if ts else None
    except Exception:
        return None


def _grade(age, every, status_ok=True, err=None):
    if not status_ok or (age is None):
        return "ERROR" if err else "WAITING"
    if age <= max(every * 3, 30):
        return "OK"
    if age <= max(every * 10, 300):
        return "LATE"
    return "STALE"


def feeds(is_admin):
    from sources import DELTA_WS, REGISTRY, WS
    out = []
    for s in REGISTRY.values():
        p = s.public()
        age = _age(p.get("last_success"))
        st = p["status"]
        grade = {"ok": "OK", "partial": "PARTIAL", "checking": "WAITING", "rate_limited": "LATE", "access_needed": "ACCESS NEEDED"}.get(st, "ERROR")
        if st == "ok" and age is not None and p.get("freshness_sec") and age > p["freshness_sec"]:
            grade = "STALE"
        if getattr(s, "page_only", False) and st == "checking":
            grade = "ON DEMAND"
        out.append({"key": p["key"], "family": p["family"], "name": p["name"], "status": grade, "age_sec": age, "every_sec": p.get("interval_sec"),
                    "fresh_sec": p.get("freshness_sec"), "fails": p.get("fail_count"), "error": p.get("error") if is_admin else (p.get("error") and "error"),
                    "next_retry": p.get("next_retry")})
    age = _age(WS.get("last_msg"))
    out.insert(0, {"key": "delta_ws", "family": "delta", "name": "Delta websocket (ticker, order book, trades)", "status": "OK" if WS.get("status") == "connected" and (age or 0) < 30 else "ERROR",
                   "age_sec": age, "every_sec": 0, "fresh_sec": 30, "fails": WS.get("reconnects", 0), "error": WS.get("error") if is_admin else None,
                   "next_retry": None, "url": DELTA_WS if is_admin else None})
    return out


def engines(hidden=frozenset()):
    """hidden: strategies that work in the background (showing.py). They are listed only when something is wrong with them."""
    out = []
    for mod, label, every, key in ENGINES:
        try:
            m = __import__(mod)
            st = getattr(m, "HEARTBEAT", None)          # the paper bots: their STATE is the name of a settings collection, so the heartbeat has its own name
            st = st if isinstance(st, dict) else m.STATE
        except Exception:
            continue
        ts = st.get(key)
        err = st.get("error") or st.get("compute_error")
        age = _age(ts)
        out.append({"key": mod, "name": label, "every_sec": every, "last_run": ts, "age_sec": age, "error": err, "status": _grade(age, every, err is None, err)})
    try:                                                # the two straddle bots run in their own thread: their heartbeat is the time of the last finished pass
        import straddle
        for b, e in straddle.ENGINES.items():
            age = max(0.0, time.time() - e.ok_at) if e.ok_at else None
            out.append({"key": f"straddle_{b}", "name": f"{straddle.BOTS[b]['name']} (own thread)", "every_sec": 30, "last_run": None, "age_sec": age, "error": None,
                        "status": "WAITING" if age is None else "OK" if age < 120 else "STALE"})       # the same two-minute rule as /api/health (straddle.alive)
    except Exception:
        pass
    return [x for x in out if x["key"] not in hidden or x["status"] not in ("OK", "WAITING")]


async def database():
    t0 = time.perf_counter()
    try:
        await asyncio.wait_for(db.command("ping"), 5)
    except Exception as e:
        return {"status": "ERROR", "error": str(e)[:160]}
    ms = round((time.perf_counter() - t0) * 1000, 1)
    out = {"status": "OK" if ms < 200 else "LATE", "ping_ms": ms}
    try:
        ds = await asyncio.wait_for(db.command("dbStats"), 5)
        out.update(collections=ds.get("collections"), objects=ds.get("objects"), size_mb=round(((ds.get("storageSize") or 0) + (ds.get("indexSize") or 0)) / 1048576, 1))
    except Exception:
        pass
    return out


def server():
    import os
    import shutil

    import sysmon
    mi = sysmon.meminfo()
    du = shutil.disk_usage("/")
    total, avail = mi.get("MemTotal"), mi.get("MemAvailable")
    return {"cpus": os.cpu_count(), "load": [round(x, 2) for x in os.getloadavg()], "mem_pct": round((total - avail) / total * 100, 1) if total and avail else None,
            "swap_mb": round((mi.get("SwapTotal", 0) - mi.get("SwapFree", 0)) / 1048576) if "SwapTotal" in mi else None,
            "disk_pct": round(du.used / (du.used + du.free) * 100, 1)}


async def report(is_admin=True):
    import stream
    import showing
    f, e = [explain(x) for x in feeds(is_admin)], [explain(x) for x in engines(await showing.hidden())]
    bad = [x["name"] for x in f + e if x["status"] in ("ERROR", "STALE")]
    late = [x["name"] for x in f + e if x["status"] in ("LATE", "ACCESS NEEDED")]
    return {"at": now_utc().isoformat(), "feeds": f, "engines": e, "database": await database(), "stream": stream.public_stats(), "server": server(),
            "groups": [{"key": k, "name": n} for k, n in GROUPS], "history": await history(),
            "summary": {"feeds": len(f), "engines": len(e), "ok": sum(1 for x in f + e if x["status"] in ("OK", "PARTIAL", "ON DEMAND")), "problems": bad, "late": late}}
