"""System Audit: one report that answers "is everything working, is it safe, and what must I do?" (owner, 25 Dec 2026: old version out, new one in).

Before this the page was mostly the study of the old scalp signals (Follow / Plan A / day-type switch), the import from the first site and the check of the
Excel workbook. Those left the page; nothing was deleted from the database and the study files are in the code archive's history.

It only reads. It decides nothing, places nothing and asks Delta for nothing: the strategies' own checks come from the Fund Manager's signal check, feeds and
loops from Data Health, money and practice from the Option Bot. New here: rule_checks(), which compares the numbers of each rule in every part of the
site that uses them, and RULES, the list of the rule changes. tests/test_sysaudit.py pins the newest entry of RULES to the code.
A check is {"name", "status": OK | WARN | FAIL | WAIT, "detail"}.
"""
import logging
import time
from datetime import date, datetime, timedelta

from core import db, iso, now_utc, parse_iso
from mtplan import IST

log = logging.getLogger("sysaudit")
CAP = 4000.0                                      # the backtests on this page are all shown at this capital, fixed size
_BT = {"at": 0.0, "v": None}
KEYS = ("solo", "optpicks", "fly", "flush")
NAMES = {"solo": "One Trade Plan", "optpicks": "Option Picks", "fly": "Saturday Fly", "flush": "Flush Short v3"}
LINKS = {"solo": "/solo-plan", "optpicks": "/option-picks", "fly": "/saturday-sl2x?tab=paper", "flush": "/flush-short"}
RULES = [                                         # newest first: (day, strategy, what changed)
    ("2027-01-01", "fly", "Fair Premium: no trade when the entry IV is under 70% of the volatility index, on top of the volatile week. Strikes, protection and the 17:30 settlement are unchanged"),
    ("2027-01-01", "fly", "Fair Premium: 25x instead of 13x"),
    ("2027-01-01", "solo", "Five Shield, rule 5: the lots are set so that a 10% jump of BTC costs at most 10% of the capital. The page's leverage is now the highest a trade may use (25x, before 10x)"),
    ("2027-01-01", "solo", "Five Shield: Day Put: Range is sold 0.6% below BTC instead of 1%, with at most 0.7 of the page's leverage instead of all of it"),
    ("2026-12-31", "solo", "Four Shield, rule 1: no Day Put: Up and no strangle when the volatility index is 70 or more"),
    ("2026-12-31", "solo", "Four Shield, rule 2: the protection of the Day Put: Range is 3% lower instead of 2%"),
    ("2026-12-31", "solo", "Four Shield, rule 3: both Day Puts sell half the lots when BTC is within 1% of its 3-day high"),
    ("2026-12-31", "solo", "Four Shield, rule 4: no strangle when the put and the call together pay less than 0.10% of BTC's price"),
    ("2026-12-30", "solo", "Safer 2: Day Put: Range is sold 1% below BTC (0.5% before) with its protection 2% lower (3% before)"),
    ("2026-12-30", "solo", "Safer 2: sizes 8x Day Put: Up, 10x Day Put: Range, 5x both strangles, instead of 10x on all four. The page keeps one leverage; the trades follow it"),
    ("2026-12-30", "fly", "Safer 2: held to the 17:30 settlement instead of closed at 17:04, at 13x instead of 10x"),
    ("2026-12-29", "solo", "The Down Strangle's last close moved from 17:04 to 16:55. The plan is over before 16:57, so it no longer blocks Option Picks"),
    ("2026-12-29", "optpicks", "Entry 17:03 with three price checks and protection 1.5% away, no stop, held to 17:30. It replaced 17:06 with a 2x stop"),
    ("2026-12-29", "solo", "Day Put: Up is sold 0.5% below BTC instead of at BTC's price"),
    ("2026-12-29", "fly", "No trade when BTC's 30-day volatility is above 55.2%, instead of half size. The leverage counts the put and the call together"),
    ("2026-12-25", "solo", "Every trade at 10x instead of 5x / 15x / 12x. When, what, target and the 17:04 close are unchanged"),
    ("2026-12-25", "optpicks", "Entry 17:06 instead of 17:10; skipped when the put is under $18 instead of $16"),
    ("2026-12-25", "solo", "The Down Strangle's last close moved from 17:09 to 17:04"),
    ("2026-12-25", "fly", "Close moved from 17:09 to 17:04"),
    ("2026-12-24", "solo", "The Down Strangle is closed at 17:09 instead of settling at 17:30"),
    ("2026-12-24", "fly", "Closed at 17:09 on Saturday instead of settling at 17:30"),
    ("2026-12-23", "solo", "One Trade Plan started; Market Plan and Night Strangle stopped"),
    ("2026-12-22", "fly", "Half size when BTC's 30-day volatility is above 55.2%"),
    ("2026-12-19", "optpicks", "Entry 17:10 instead of 17:00; skip level $16 instead of $20"),
    ("2026-12-18", "fly", "The 2x stop was removed"),
]


def _c(name, status, detail):
    return {"name": name, "status": status, "detail": detail}


def _hm(ts):
    return datetime.fromtimestamp(ts, IST).strftime("%H:%M")


# ---------------------------------------------------------------- the same rule in every part of the site (pure)
def timetable(day):
    """The afternoon of one expiry day, from the code that trades it."""
    import mtplan as mp
    import optpicks as op
    import satpaper as sp
    import solo
    st = mp.expiry_ts(day)
    return {"solo_day": mp.close_ts(day), "solo": solo.late_ts(day), "fly": sp.times(day)[1] - sp.LATE, "entry": op.entry_t("SSTR", day), "fill": op.live_entry_t("SSTR", day), "settle": st}


def rule_checks(day=None):
    """Every number of a rule that more than one part of the site holds, compared."""
    import board
    import closing
    import mtplan as mp
    import optpicks as op
    import satfly
    import satpaper as sp
    import sigcheck
    import solo
    day = day or datetime.now(IST).date()
    t, out = timetable(day), []
    bell = _hm(closing.times(day)["sell"])
    same = bell == _hm(t["fill"]) == f"{board.PICKS_AT[0]}:{board.PICKS_AT[1]:02d}"
    out.append(_c("Option Picks entry time", "OK" if same else "FAIL", f"practice trading, Closing Bell and the Strategy Board all sell at {bell}" if same else
                  f"practice {_hm(t['fill'])}, Closing Bell {bell}, Strategy Board {board.PICKS_AT[0]}:{board.PICKS_AT[1]:02d}"))
    ps = {"Option Picks": (op.PUT_MIN, op.WING), "Closing Bell": (closing.PUT_MIN, closing.WING), "signal check": (sigcheck.PUT_MIN, op.WING)}
    lim = (closing.SHARE_MIN, closing.BALANCE_MIN) == (sigcheck.SHARE_MIN, sigcheck.BALANCE_MIN)
    out.append(_c("Option Picks price checks", "OK" if len(set(ps.values())) == 1 and lim else "FAIL", f"put ${op.PUT_MIN:g} or more, buyers {closing.SHARE_MIN:.0%}, cheaper option {closing.BALANCE_MIN:.0%}: the same in Option Picks, Closing Bell and the signal check"
                  if len(set(ps.values())) == 1 and lim else ", ".join(f"{k} ${v[0]:g}" for k, v in ps.items()) + f"; limits {'equal' if lim else 'differ'}"))
    out.append(_c("When the Saturday Fly trades", "OK" if sp.VOL_SHARE == 0 and satfly.VERSION == sp.VERSION and not any(sp.gate(x["rv30"], x.get("iv"), x.get("dvol"))[0] != 1 for x in satfly.history().get("trades") or []) and not any(sp.gate(x["rv30"], x.get("iv"), x.get("dvol"))[0] for x in satfly.history().get("skipped") or []) else "FAIL", f"no trade above {sp.VOL_LINE:.1%} volatility or with an IV under {sp.FAIR_LINE:.0%} of the index, in the practice bot and in the backtest"))
    ends = [{_hm(t["solo"]), solo.LAST, solo.LATE_EXIT.split()[-1]}, {_hm(t["fly"]), _hm(t["settle"])}]
    good = all(len(x) == 1 for x in ends)
    out.append(_c("Last close of the two other strategies", "OK" if good else "FAIL", f"One Trade Plan by {_hm(t['solo'])}, Saturday Fly settles at {_hm(t['fly'])}" if good else f"different times are in use: {', '.join(sorted(set().union(*ends)))}"))
    first = closing.times(day)["signal"] - 240                          # 16:57: the owner's limit for the One Trade Plan (29 Dec 2026)
    free = t["solo"] < first and all(solo.close_at(k, day) <= t["solo"] for k in solo.KINDS)
    out.append(_c("No two trades at the same time", "OK" if free and callable(getattr(closing, "busy", None)) else "FAIL", f"One Trade Plan is closed by {_hm(t['solo'])}, before {_hm(first)}. On a Saturday with the Saturday Fly open, Option Picks is skipped" if free else
                  f"One Trade Plan can still be open at {_hm(first)}"))
    F, S, P = satfly.history().get("trades") or [], (solo.backtest_data() or {}).get("trades") or [], op.history().get("trades", {}).get("SSTR") or []
    bad = []
    if not F or any(x["exit_ist"][-5:] != _hm(t["fly"]) for x in F):
        bad.append("Saturday Fly")
    last = [x["exit_ist"][-5:] for x in S if x["kind"] == "down" and x["exit_ist"][:10] == x["day"]]      # a stop or target can end it earlier, never later
    if not last or max(last) != _hm(t["solo"]):
        bad.append("One Trade Plan")
    cheap = lambda x: x["kind"] in ("night", "down") and x["credit"] / x["spot"] < solo.CHEAP
    if any(solo.part_of(x["kind"], x["off_high"]) != x["part"] or cheap(x) or (x["kind"] != "day_range" and x["dvol"] >= solo.WILD) or solo.row_qty(solo.DEFAULTS, x) * x["jump"] > solo.DEFAULTS["capital"] * solo.LIMIT * x["part"] + 0.01 for x in S):      # the five shields, on every row
        bad.append("One Trade Plan's safety rules")
    if not P or any(x["entry_ist"][-5:] != _hm(t["fill"]) for x in P) or any(op.skip_rule(x) != x.get("skip") for x in P):
        bad.append("Option Picks")
    out.append(_c("Backtests follow today's rules", "OK" if not bad else "FAIL", f"{len(P) + len(S) + len(F):,} rows of the three files use the times and the checks above" if not bad else f"built with other rules: {', '.join(bad)}"))
    return out


async def open_trade_check(now_ts):
    """An open paper trade must end at its strategy's own last close: the One Trade Plan by 16:55, the Saturday Fly at 17:30."""
    import satpaper as sp
    import solo
    rows, late = [], []
    async for d in db[solo.COLL].find({"status": "open"}):
        rows.append((d.get("name") or solo.SOLO, d["expiry"], solo.end_ts(d), "solo"))
    async for d in db[sp.COLL].find({"status": {"$in": ["open", "settling"]}}):
        rows.append((NAMES["fly"], d["expiry"], d.get("close") or sp.times(date.fromisoformat(d["expiry"]))[1], "fly"))
    for n, exp, end, k in rows:
        if end > timetable(date.fromisoformat(exp))[k]:
            late.append(f"{n} ends {_hm(end)}")
    if not rows:
        return _c("Open trades end in time", "OK", "no trade is open now")
    return _c("Open trades end in time", "FAIL" if late else "OK", f"{', '.join(late)}: later than its rule" if late else ", ".join(f"{n} ends {_hm(e)} on {date.fromisoformat(x):%-d %b}" for n, x, e, _ in rows))


# ---------------------------------------------------------------- the four strategies
def backtests():
    """Trades, win ratio, net, largest drop and worst trade of each strategy at $4,000, same size every trade. Counted again from the files every 10 minutes."""
    if _BT["v"] and time.time() - _BT["at"] < 600:
        return _BT["v"]
    import flush
    import optpicks as op
    import satfly
    import solo
    out = {}
    raw = (op.STATE.get("raw") or {}).get("SSTR") or [r for r in op.history().get("trades", {}).get("SSTR", [])]
    s = op.stats(op.price_seq("SSTR", [r for r in raw if not r.get("skip")], {**op.SIZING_DEFAULT, "compound": 0.0}), CAP)
    out["optpicks"] = {"trades": s["trades"], "win": s["win_rate"], "net": s["net"], "dd": s["max_dd"], "worst": s["worst"], "size": "$4,000 at 25x"}
    s = satfly.overview()["stats"]
    out["fly"] = {"trades": s["trades"], "win": s["win_rate"], "net": s["net"], "dd": s["max_dd"], "worst": s["worst"], "size": f"$4,000 at {satfly.LEVERAGE:g}x"}
    s = solo.BACKTEST
    out["solo"] = {"trades": s["trades"], "win": s["win_rate"], "net": s["net_fixed"], "dd": s["max_dd"], "worst": s["worst"], "size": f"${s['capital']:,}, at most {solo.LIMIT:.0%} lost in a {solo.JUMP:.0%} jump"}
    r = [x for x in (flush.STATE.get("data") or {}).get("rows") or [] if x.get("status") == "CLOSED" and x.get("net") is not None]
    out["flush"] = {"trades": len(r), "win": sum(x["net"] > 0 for x in r) / len(r) if r else None, "net": round(sum(x["net"] for x in r), 2) if r else None, "dd": None, "worst": round(min(x["net"] for x in r), 2) if r else None,
                    "size": "$10,000 position, trades on this site"}
    _BT.update(at=time.time(), v=out)
    return out


def rule_now():
    import optpicks as op
    import satpaper as sp
    import solo
    d = date(2026, 12, 25)
    return {"solo": f"{solo.VERSION}: 23:30, 09:30 or 12:30 · volatility index {solo.WILD:.0f} or more: only the Range put · half the lots of a Day Put near the 3-day high · no strangle that pays under {solo.CHEAP:.2%} · at most {solo.LIMIT:.0%} of the capital lost if BTC jumps {solo.JUMP:.0%} · target: Night Strangle {solo.KINDS['night']['take']:.0%}, Down Strangle {solo.KINDS['down']['take']:.0%}, Day Put none · no stop · closed by {_hm(solo.late_ts(d))}", "optpicks": f"17:03 every day when three price checks pass · protection {op.WING:.1%} away · no target, no stop, settles at 17:30",
            "fly": f"{sp.VERSION}: Friday 21:30 to Saturday {_hm(sp.times(d)[1] - sp.LATE)} · not in a volatile week · entry IV at least {sp.FAIR_LINE:.0%} of the volatility index · no target, no stop, the wings limit the loss", "flush": "SHORT breakdowns, only in a Down market · target 1.25R, stop 1R"}


def strategies(fund, integ):
    """One row per strategy: its rule, since when, the backtest, what it did for the fund and its own checks."""
    bt, now = backtests(), rule_now()
    fs = {s["key"]: s for s in (fund or {}).get("strategies") or []}
    rows = []
    for k in KEYS:
        ch = [_c(c["name"], c["status"], c["detail"]) for c in (integ or {}).get(k) or []]
        f = fs.get(k) or {}
        rows.append({"key": k, "name": NAMES[k], "to": LINKS[k], "rule": now[k], "since": next((d for d, s, _ in RULES if s == k), None), "backtest": bt[k], "checks": ch,
                     "fund": {"taken": f.get("taken"), "net": f.get("net"), "open": f.get("open_trades"), "paused": f.get("paused"), "next": f.get("next")}})
    return rows


# ---------------------------------------------------------------- money, server, security
async def money():
    """Who could send an order, and to where."""
    import autotrade
    import delta_broker
    import optbot
    import straddle
    live = await optbot.live_state()
    modes = [("Auto-Trade", (await autotrade.get_state())["mode"])] + [(straddle.BOTS[b]["name"], (await straddle.get_state(b))["mode"]) for b in straddle.BOTS]
    real = [n for n, m in modes if m == "LIVE"] + (["Option Bot"] if live["on"] else [])
    demo = (await optbot.settings()).get("demo") or {}
    pr = [{"key": k, "name": optbot.STRATS[k], "done": await optbot.practice_run(k), "need": optbot.PRACTICE[k], "demo": bool(demo.get(k))} for k in optbot.STRATS]
    return {"real": real, "modes": [{"name": n, "mode": m} for n, m in modes] + [{"name": "Option Bot", "mode": "LIVE" if live["on"] else "TESTNET" if any(demo.values()) else "CHECK"}],
            "practice": pr, "keys": {"testnet": bool(delta_broker.keys("TESTNET")), "live": bool(delta_broker.keys("LIVE"))}}


async def backup_check(now=None):
    """deploy/backup.sh writes a mark into the database after each nightly copy (since 25 Dec 2026). Before the first mark this page cannot know."""
    m = await db.ops_marks.find_one({"_id": "backup"})
    if not m or not m.get("at"):
        return _c("Database backup", "WAIT", "made every night on the server and kept 14 days; it reports here from its next run")
    at = parse_iso(m["at"])
    age = ((now or now_utc()) - at).total_seconds() / 3600
    mb = f", {m['bytes'] / 1e6:.1f} MB" if m.get("bytes") else ""
    if m.get("bytes") is not None and m["bytes"] < 100_000:
        return _c("Database backup", "FAIL", f"the copy of {at.astimezone(IST):%-d %b %H:%M} IST is only {m['bytes']:,} bytes: it is not complete")
    return _c("Database backup", "OK" if age <= 30 else "FAIL", f"last copy {at.astimezone(IST):%-d %b %H:%M} IST{mb}" + ("" if age <= 30 else f": {age:.0f} hours ago, one is due every night"))


async def security(user):
    """Two-factor, failed sign-ins and who signed in, from the security log."""
    week = iso(now_utc() - timedelta(days=7))
    fails = [e async for e in db.security_events.find({"kind": "login_failed", "at": {"$gte": week}}).sort("at", -1).limit(500)]
    good = [e async for e in db.security_events.find({"kind": "login_ok", "at": {"$gte": week}}).sort("at", -1).limit(1000)]
    mine = [e for e in good if e.get("user") == user.get("email")]
    burst = 0                                                                 # most failed tries within one hour
    ts = sorted(parse_iso(e["at"]).timestamp() for e in fails)
    for i, a in enumerate(ts):
        burst = max(burst, sum(1 for b in ts[i:] if b - a <= 3600))
    pend = await db.users.count_documents({"status": "pending"})
    two = bool(user.get("totp_enabled"))
    out = [_c("Two-factor sign-in", "OK" if two else "WARN", "on" if two else "off: your password alone opens the admin account"),
           _c("Failed sign-ins, 7 days", "OK" if burst < 5 else "WARN", f"{len(fails)}" + (f", at most {burst} within an hour" if fails else "")),
           _c("Your sign-ins, 7 days", "OK", f"{len(mine)} from {len({e.get('ip') for e in mine})} network address{'' if len({e.get('ip') for e in mine}) == 1 else 'es'}"),
           _c("New accounts waiting", "OK" if not pend else "WARN", "none" if not pend else f"{pend} to approve or refuse")]
    return out, two, pend


def todo(rep, now=None):
    """What the owner should do, most important first, in plain words. Pure."""
    now = now or datetime.now(IST)
    out = []
    for c in rep["same_rule"]:
        if c["status"] == "FAIL":
            out.append({"level": "bad", "text": f"{c['name']}: {c['detail']}", "to": None})
    for s in rep["strategies"]:
        for c in s["checks"]:
            if c["status"] == "FAIL":
                out.append({"level": "bad", "text": f"{s['name']}: {c['name']}. {c['detail']}", "to": s["to"]})
        if s["fund"].get("paused"):
            out.append({"level": "warn", "text": f"{s['name']} is paused in the Fund Manager: {s['fund']['paused']}", "to": "/fund-manager"})
    if rep["money"]["real"]:
        out.append({"level": "warn", "text": f"Real money is ON: {', '.join(rep['money']['real'])}. Check that this is what you want", "to": "/option-bot"})
    if rep["health"]["problems"]:
        out.append({"level": "bad", "text": f"Not working now: {', '.join(rep['health']['problems'][:4])}. Press Check and repair", "to": None})
    for c in rep["server"]:
        if c["status"] in ("FAIL", "WARN"):
            out.append({"level": "bad" if c["status"] == "FAIL" else "warn", "text": f"{c['name']}: {c['detail']}", "to": "/server"})
    if not rep["two_factor"]:
        out.append({"level": "warn", "text": "Turn on two-factor sign-in. Real money stays locked without it", "to": "#security"})
    fly = next((p for p in rep["money"]["practice"] if p["key"] == "fly"), None)
    if fly and not fly["demo"] and fly["done"] < fly["need"]:
        fri = (4 - now.weekday()) % 7
        when = "tonight" if fri == 0 and now.hour * 60 + now.minute < 21 * 60 + 30 else "on Friday"
        out.append({"level": "info", "text": f"Saturday Fly practice is off. To count this week, switch its demo on before 21:30 {when}", "to": "/auto-trade"})
    if rep["pending_users"]:
        out.append({"level": "info", "text": f"{rep['pending_users']} new account{'' if rep['pending_users'] == 1 else 's'} waiting for your approval", "to": "/users"})
    return out


def _count(checks):
    return {s: sum(1 for c in checks if c["status"] == s) for s in ("OK", "WARN", "FAIL", "WAIT")}


async def report(user):
    import datahealth
    import fundmgr
    now_ts, day = time.time(), datetime.now(IST).date()
    fund, integ = fundmgr.STATE.get("data"), fundmgr.STATE.get("integrity")
    dh = await datahealth.report(True)
    sec, two, pend = await security(user)
    t = timetable(day)
    disk, mem, dbs = dh["server"].get("disk_pct"), dh["server"].get("mem_pct"), dh["database"]
    server = [_c(c["name"], c["status"], c["detail"]) for c in (integ or {}).get("server") or []]
    server += [_c("Database", "OK" if dbs["status"] == "OK" else "WARN" if dbs["status"] == "LATE" else "FAIL", dbs.get("error") or f"answers in {dbs.get('ping_ms')} ms, {dbs.get('size_mb')} MB"),
               _c("Disk space", "OK" if (disk or 0) < 80 else "WARN" if disk < 90 else "FAIL", f"{disk}% used"), _c("Memory", "OK" if (mem or 0) < 92 else "WARN", f"{mem}% used"), await backup_check()]
    s = dh["summary"]
    rep = {"at": iso(now_utc()), "strategies": strategies(fund, integ), "same_rule": rule_checks(day) + [await open_trade_check(now_ts)], "money": await money(), "server": server, "security": sec, "two_factor": two,
           "pending_users": pend, "health": {"ok": s["ok"], "total": s["feeds"] + s["engines"], "problems": s["problems"], "late": s["late"],
                                             "items": [{"name": x["name"], "status": x["status"], "age_sec": x["age_sec"], "error": x.get("error"), "kind": k} for k, L in (("Data", dh["feeds"]), ("Loop", dh["engines"])) for x in L]},
           "afternoon": {"now": round(now_ts, 1), "from": t["solo_day"] - 600, "to": t["settle"] + 300, "events": sorted([
               {"ts": t["solo_day"], "key": "solo", "text": "One Trade Plan: day trades close"}, {"ts": t["solo"], "key": "solo", "text": "One Trade Plan: last close"},
               *([{"ts": t["fly"], "key": "fly", "text": "Saturday Fly settles"}] if day.weekday() == 5 else []),
               {"ts": t["fill"], "key": "optpicks", "text": "Option Picks sells (skipped when another trade is still open)"}, {"ts": t["settle"], "key": "optpicks", "text": "Option Picks settles"}], key=lambda e: e["ts"])},
           "rules": [{"day": d, "key": k, "name": NAMES[k], "text": x} for d, k, x in RULES], "loading": not integ}
    allc = [c for x in rep["strategies"] for c in x["checks"]] + rep["same_rule"] + server + sec
    n = _count(allc)
    rep["summary"] = {"ok": n["OK"] + s["ok"], "total": len(allc) + rep["health"]["total"], "warn": n["WARN"] + len(s["late"]), "fail": n["FAIL"] + len(s["problems"]), "wait": n["WAIT"]}
    rep["todo"] = todo(rep)
    return rep
