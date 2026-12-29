"""The home page (owner, 14 Dec 2026): BTC now and every strategy's status on one screen, built from the strategies' own modules.

Replaces the old dashboard's signal tiles (decision, readiness, pillars, six factor, flow, desk brief), which came from the scalp
signal engine and Market Intelligence. The engine itself keeps running (Flush Short v3 trades its captures). Users get only the
strategies their account can see, with the same figures their pages show (viewer.py's rules: no live paper trading for Option
Picks, no rules anywhere); admins get the paper bots' live status too. Built at most every 20 seconds, nothing here trades."""
import asyncio
import logging
import math
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from core import iso, now_utc

log = logging.getLogger("home")
IST = ZoneInfo("Asia/Kolkata")
_CACHE = {"admin": (0.0, None), "user": (0.0, None)}
TTL = 20


async def _safe(coro, what):
    try:
        return await coro
    except Exception as e:
        log.warning("home: %s unavailable: %s", what, e)
        return None


def _r(x, d=2):
    return round(x, d) if isinstance(x, (int, float)) and math.isfinite(x) else None


async def _option_picks(admin):
    import optpicks as op
    d = await _safe(op.dashboard(), "option picks")
    if not d:
        return None
    key = op.ENABLED[0]
    bt = ((d.get("backtest") or {}).get(key) or {}).get("stats") or {}
    card = {"key": "optpicks", "name": "Option Picks", "to": "/option-picks", "kind": "options", "when": "17:03 IST, expiry 17:30 · every day",
            "backtest": {"trades": bt.get("trades"), "win_rate": bt.get("win_rate"), "net": bt.get("net"), "since": "2024-04-01", "size": d.get("size_label")}}
    if admin:
        today = datetime.now(IST).date().isoformat()
        t = next((x for x in d.get("live") or [] if x.get("key") == key and x.get("day") == today), None)
        ls = (d.get("live_stats") or {}).get(key) or {}
        card.update(paper={"trades": ls.get("trades"), "wins": ls.get("wins"), "net": ls.get("net"), "balance": ls.get("final_equity"), "size": d.get("size_label")},
                    today={"status": t["status"] if t else "not yet", "net": t.get("net") if t else None, "note": (t or {}).get("reason")},
                    next_entry=(d.get("next_entry") or {}).get(key), bot="paper")
    return card


async def _saturday(admin, name):
    card = {"key": "saturday", "name": name, "to": "/saturday-sl2x", "kind": "options", "when": "Friday 21:30 IST → Saturday 17:04" + (" · no trade in volatile weeks" if admin else "")}
    import satfly
    o = await asyncio.to_thread(satfly.overview)
    st = (o or {}).get("stats") or {}
    card["backtest"] = {"trades": st.get("trades"), "win_rate": st.get("win_rate"), "net": st.get("net"), "since": o.get("first_day"), "size": o.get("size_label")}
    if admin:
        import satpaper
        d = await _safe(satpaper.dashboard(), "saturday paper")
        if d:
            c, s = d.get("current") or {}, d.get("summary") or {}
            card.update(paper={"trades": s.get("trades"), "wins": s.get("wins"), "net": s.get("net"), "size": f"${d['settings']['capital']:,.0f} × {d['settings']['leverage']:g}x" if d.get("settings") else None},
                        today={"status": c.get("status") or "not yet", "net": c.get("net") if c.get("status") == "closed" else c.get("pnl_now"), "note": c.get("why"), "expiry": c.get("expiry")},
                        next_entry=d.get("next_entry"), bot="paper" if (d.get("settings") or {}).get("enabled", True) else "paused")
    return card


async def _market_plan():
    import mtplan as mp
    d = await _safe(mp.dashboard(light=True), "market-type plan")
    if not d:
        return None
    s, m, nxt = d.get("summary") or {}, d.get("market_now") or {}, (d.get("next") or [None])[0]
    open_ = d.get("open") or []
    today = next((t for t in d.get("today") or [] if t.get("legs")), None)
    status = "open" if open_ else (today or {}).get("status") or "not yet"
    cur = open_[0] if open_ else today
    bt = _plan_backtest((d.get("settings") or {}).get("capital") or 4000.0, (d.get("settings") or {}).get("leverage") or 10.0)
    return {"key": "mtplan", "name": "Market Plan", "to": "/market-plan", "kind": "options", "when": "Up 10:30 · Range 12:30 · Down 23:30 · target 80%, else to 17:30", "backtest": bt,
            "paper": {"trades": s.get("trades"), "wins": s.get("wins"), "net": s.get("net"), "size": f"${d['settings']['capital']:,.0f} × {d['settings']['leverage']:g}x" if d.get("settings") else None},
            "today": {"status": status, "net": (cur or {}).get("net") if cur and cur.get("status") == "closed" else (cur or {}).get("pnl_now"), "note": (cur or {}).get("why") or ((cur or {}).get("label") if cur else None)},
            "next_entry": f"{nxt['label']} · {nxt['entry_ist']}" if nxt else None, "market": {"type": m.get("market"), "chg30": m.get("chg30"), "btc": m.get("btc")},
            "bot": "paper" if (d.get("settings") or {}).get("enabled", True) else "paused"}


async def _one_trade():
    """The One Trade Plan's card (admin only, as its page): its paper bot's status and its backtest at the bot's own sizes."""
    import solo
    d = await _safe(solo.dashboard(light=True), "one trade plan")
    if not d:
        return None
    s, m, cfg = d.get("summary") or {}, d.get("market_now") or {}, d.get("settings") or dict(solo.DEFAULTS)
    open_ = d.get("open") or []
    today = next((t for t in reversed(d.get("today") or []) if t.get("legs")), None)        # the latest check of today / tomorrow that traded
    status = "open" if open_ else (today or {}).get("status") or "not yet"
    cur = open_[0] if open_ else today
    nxt = solo.next_check(datetime.now(IST))
    return {"key": "solo", "name": solo.SOLO, "to": solo.LINK, "kind": "options", "when": "Night 23:30 · Up 09:30 · Range 12:30 · one trade at a time", "backtest": _one_trade_backtest(cfg),
            "paper": {"trades": s.get("trades"), "wins": s.get("wins"), "net": s.get("net"), "size": f"${cfg['capital']:,.0f} × {cfg['lev_day']:g}x / {cfg['lev_night']:g}x / {cfg['lev_down']:g}x"},
            "today": {"status": status, "net": (cur or {}).get("net") if cur and cur.get("status") == "closed" else (cur or {}).get("pnl_now"), "note": (cur or {}).get("name") if cur else None},
            "next_entry": f"check {nxt['entry_ist']}" if nxt else None, "market": {"type": m.get("market"), "chg30": m.get("chg30"), "btc": m.get("btc")},
            "bot": "paper" if cfg.get("enabled", True) else "paused"}


def _one_trade_backtest(cfg):
    """The One Trade Plan backtest at the bot's own sizes (per-BTC rows x the site's lot rule, each trade at its own leverage)."""
    import solo
    try:
        bt = solo.backtest_data()
    except Exception:
        return None
    rows = (bt or {}).get("trades") or []
    if not rows:
        return None
    cap, lev = cfg["capital"], {"day_up": cfg["lev_day"], "day_range": cfg["lev_day"], "night": cfg["lev_night"], "down": cfg["lev_down"]}
    net = sum(r["net_btc"] * (math.floor(cap * lev[r["kind"]] / (r.get("nlegs") or 1) / r["spot"] / 0.001 + 1e-6) * 0.001) for r in rows)
    wins = sum(1 for r in rows if r["net_btc"] > 0)
    return {"trades": len(rows), "win_rate": wins / len(rows), "net": round(net, 2), "since": rows[0].get("day") or bt.get("from"),
            "size": f"${cap:,.0f} × {cfg['lev_day']:g}x / {cfg['lev_night']:g}x / {cfg['lev_down']:g}x · fixed"}


def _plan_backtest(cap, lev):
    """The replayed Market Plan backtest at the bot's own size (per-BTC rows x the site's lot rule)."""
    import mtplan as mp
    try:
        bt = mp.backtest_data()
    except Exception:
        return None
    rows = (bt or {}).get("trades") or []
    if not rows:
        return None
    net = sum(r["net_btc"] * (math.floor(cap * lev / (r.get("nlegs") or 1) / r["spot"] / 0.001 + 1e-9) * 0.001) for r in rows)
    wins = sum(1 for r in rows if r["net_btc"] > 0)
    return {"trades": len(rows), "win_rate": wins / len(rows), "net": round(net, 2), "since": rows[0].get("day") or bt.get("from"), "size": f"${cap:,.0f} × {lev:g}x · fixed"}


async def _elite(admin):
    import elite
    d = await _safe(elite.dashboard(journals=True), "elite")
    if not d:
        return None
    a = ((d.get("A") or {}).get("combined") or {})
    card = {"key": "elite", "name": "Elite 4 Edge", "to": "/elite-4-edge", "kind": "futures", "when": "4 futures rules on completed candles · one trade at a time",
            "backtest": {"trades": a.get("trades"), "win_rate": a.get("win_rate"), "net": a.get("net"), "since": "2023-01-01", "size": f"${elite.NOTIONAL:,.0f} a position"}}
    if admin:
        lv = d.get("live") or {}
        ps, ot = lv.get("paper_stats") or {}, lv.get("open_trade")
        card.update(paper={"trades": ps.get("trades"), "wins": ps.get("wins"), "net": ps.get("net"), "balance": lv.get("paper_balance"), "size": f"${elite.NOTIONAL:,.0f} at {elite.LEVERAGE:g}x"},
                    today={"status": "open" if ot else "no open trade", "net": (lv.get("book") or {}).get("unrealized") if ot else None,
                           "note": f"{ot.get('wb')} {ot.get('side')} at {ot.get('entry')}" if ot else None},
                    bot=(lv.get("mode") or "PAPER").lower())
    return card


async def _flush(admin):
    import flush
    d = (flush.STATE or {}).get("data") or {}
    if not d:
        return None
    al, lv, mn = d.get("all") or {}, d.get("live") or {}, d.get("market_now") or {}
    opens = [r for r in d.get("rows") or [] if r.get("status") == "OPEN"]
    card = {"key": "flush", "name": "Flush Short", "to": "/flush-short", "kind": "futures", "when": "SHORT breakdowns only while BTC is down more than 5% over 30 days",
            "backtest": {"trades": al.get("closed"), "win_rate": (al.get("targets") or 0) / al["closed"] if al.get("closed") else None, "net": al.get("net"), "since": "3 Nov 2026"},
            "market": {"active": bool(mn.get("active"))}}
    if admin:
        card.update(paper={"trades": lv.get("closed"), "wins": lv.get("targets"), "net": lv.get("net"), "size": None},
                    today={"status": "open" if opens else ("watching" if mn.get("active") else "waiting: BTC not down 5% over 30 days"), "net": opens[0].get("net") if opens else None,
                           "note": f"{opens[0].get('trade_side')} at {opens[0].get('entry')}" if opens else None}, bot="paper")
    return card


def _runs_card(mod, key, name, to, when):
    d = (mod.STATE or {}).get("data") or {}
    if not d:
        return None
    tot = d.get("totals") or {}
    live, full = tot.get("live") or {}, tot.get("full") or {}
    opens = [p for p in d.get("positions") or [] if p.get("status") == "OPEN"]
    return {"key": key, "name": name, "to": to, "kind": "futures", "when": when,
            "backtest": {"trades": full.get("closed"), "win_rate": full.get("win_rate"), "net": full.get("net"), "since": str((d.get("backtest") or {}).get("from_ist") or "")[:10] or None},
            "paper": {"trades": live.get("closed"), "wins": live.get("wins"), "net": live.get("net"), "size": "$10,000 a position"},
            "today": {"status": "open" if opens else "no open position", "net": opens[0].get("net") if opens else None, "note": f"{opens[0].get('side')} at {opens[0].get('entry')}" if opens else None}, "bot": "paper"}


async def _combined():
    import combined3 as c3
    o = c3.overview()
    rows = o.get("rows") or []
    if not rows:
        return None
    lev = {"Option Picks": 25.0, "Market Plan": 10.0, "Saturday Fly": 10.0}
    net = 0.0
    for r in rows:
        div = (1 / (r.get("share") or 1)) if r["s"] == "Saturday Fly" else (r.get("div") or 1)        # half size in a volatile week
        q = math.floor(5000.0 * lev[r["s"]] / div / r["price"] / 0.001 + 1e-9) * 0.001
        net += r["net_btc"] * q
    wins = sum(1 for r in rows if r["net_btc"] > 0)
    return {"key": "combined", "name": "3 Strategies Together", "to": "/combined", "kind": "options", "when": "Option Picks + Market Plan + Saturday Fly on one account",
            "backtest": {"trades": len(rows), "win_rate": wins / len(rows), "net": round(net, 2), "since": o.get("from"), "size": "$5,000 · 25x / 10x / 10x · fixed"}}


def _today_plan(cards, admin):
    """The day's timetable in IST: what each strategy does today and its status."""
    now = datetime.now(IST)
    wd = now.strftime("%A")
    by = {c["key"]: c for c in cards if c}
    rows = []
    if "solo" in by:
        o = by["solo"]
        rows.append({"time": "23:30 / 09:30 / 12:30", "what": f"{o['name']} · " + (f"{o['market']['type']} market" if o.get("market", {}).get("type") else "market type pending"),
                     "status": o["today"]["status"], "next": o.get("next_entry"), "to": o["to"]})
    if "mtplan" in by:
        m = by["mtplan"]
        rows.append({"time": "10:30 / 12:30 / 23:30", "what": "Market Plan · " + (f"{m['market']['type']} market" if m.get("market", {}).get("type") else "market type pending"),
                     "status": m["today"]["status"], "next": m.get("next_entry"), "to": "/market-plan"})
    if "optpicks" in by:
        o = by["optpicks"]
        # every day, Saturday too: the paper bot's only skip rule is the put's price (the card used to say "skipped on Saturday", which the bot never did)
        rows.append({"time": "17:03 → 17:30", "what": "Option Picks · put and call with protection", "status": (o.get("today") or {}).get("status", "—"), "next": o.get("next_entry"), "to": "/option-picks"})
    if "saturday" in by:
        s = by["saturday"]
        rows.append({"time": "Fri 21:30 → Sat 17:04", "what": f"{s['name']} · iron fly", "status": (s.get("today") or {}).get("status", "—") if admin else "—", "next": s.get("next_entry"), "to": "/saturday-sl2x"})
    for k in ("elite", "flush", "runs"):
        if k in by:
            c = by[k]
            rows.append({"time": "all day", "what": f"{c['name']} · futures, on completed candles", "status": (c.get("today") or {}).get("status", "—"), "next": None, "to": c["to"]})
    return {"weekday": wd, "date": now.strftime("%a %-d %b %Y"), "rows": rows}


# What a user may read about the clock and the structure of a strategy: nothing but how often it trades (owner: users do not see strategy rules).
USER_WHEN = {"optpicks": "about once a day", "saturday": "at most once a week"}


def for_users(out):
    """The home page for a user: no entry or exit times, no trade structure, no condition of a rule, no leverage. Pure; the admin's copy is not changed."""
    def card(c):
        x = {k: v for k, v in c.items() if k not in ("market", "next_entry")}
        x["when"] = f"BTC {c.get('kind') or 'options'}, {USER_WHEN.get(c['key'], 'when its signal comes')}"
        x["backtest"] = {k: v for k, v in (c.get("backtest") or {}).items() if k != "size"}
        if isinstance(x.get("today"), dict):
            x["today"] = {"status": str(x["today"].get("status") or "").split(":")[0], "net": x["today"].get("net"), "note": None}
        return x
    names = {c["to"]: c for c in out["cards"]}
    rows = [{**r, "time": USER_WHEN.get(names.get(r["to"], {}).get("key"), "all day").replace("about ", "").replace("at most ", ""), "what": f"{r['what'].split(' · ')[0]} · BTC {names.get(r['to'], {}).get('kind') or 'options'}", "status": str(r.get("status") or "—").split(":")[0], "next": None} for r in out["today"]["rows"]]
    return {**out, "cards": [card(c) for c in out["cards"]], "today": {**out["today"], "rows": rows}}


async def summary(admin, hidden=frozenset()):
    """One payload for the home page. `hidden` = pages hidden for users (viewer.hidden_for_users)."""
    k = "admin" if admin else "user"
    at, val = _CACHE[k]
    if val and time.time() - at < TTL:
        return val
    import engine
    import daytype
    import mtplan as mp
    import runs
    import showing
    back = {showing.PAGE[k3] for k3 in await showing.hidden()}          # Candle Runs and Elite 4 Edge, until their paper record earns the place
    allowed = lambda path: path not in back and (admin or path not in hidden)
    tasks = {}
    if allowed("/option-picks"):
        tasks["optpicks"] = _option_picks(admin)
    if allowed("/saturday-sl2x"):
        tasks["saturday"] = _saturday(admin, "Saturday Fly" if admin else "Saturday Pick")
    if admin:
        import ui_prefs
        tasks["solo"] = _one_trade()
        if "/market-plan" not in ui_prefs.RETIRED:                  # off the site since 23 Dec 2026 (owner); taking the path off that list brings the card back
            tasks["mtplan"] = _market_plan()
        if "/combined" not in ui_prefs.RETIRED:
            tasks["combined"] = _combined()
    if allowed("/elite-4-edge"):
        tasks["elite"] = _elite(admin)
    if allowed("/flush-short"):
        tasks["flush"] = _flush(admin)
    results = dict(zip(tasks.keys(), await asyncio.gather(*tasks.values(), return_exceptions=True)))
    cards = []
    for key in ("solo", "mtplan", "optpicks", "saturday", "combined", "elite", "flush"):
        c = results.get(key)
        if isinstance(c, Exception):
            log.warning("home card %s failed: %s", key, c)
        elif c:
            cards.append(c)
    if allowed("/candle-runs"):
        c = _runs_card(runs, "runs", "Candle Runs", "/candle-runs", "5 paper strategies from the owner's workbook · one $10,000 position per entry time")
        if c: cards.append(c)
    st = engine.STATE or {}
    mkt = await _safe(mp.market_now(), "market now") or {}
    dt = daytype.public() if admin else None
    out = {"at": iso(now_utc()), "ist": datetime.now(IST).strftime("%a %-d %b %H:%M"), "paper_only": True,
           "market": {"quote": engine.quote(), "mtf": st.get("mtf"), "computed_at": st.get("computed_at"), "type": mkt.get("market"), "chg30": _r(mkt.get("chg30"), 4), "btc": mkt.get("btc"),
                      "btc_30d": mkt.get("btc_30d"), "day_type": {k2: dt.get(k2) for k2 in ("type", "label", "updated")} if dt else None},
           "today": _today_plan(cards, admin), "cards": cards, "viewer": not admin}
    if not admin:
        out = for_users(out)
    _CACHE[k] = (time.time(), out)
    return out
