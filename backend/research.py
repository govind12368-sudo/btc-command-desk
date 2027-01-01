"""Research & Edge page (owner, 28 Nov 2026): how the strategies on this site were found.

What data was loaded, how many strategy versions were backtested in each search, how many passed each check, which ones were
kept, and what the kept strategies made. The counts come from the research records (the strategy lab's REPORT.md, SCREENER.md,
EXPLORE.md, research/WORKBOOK_TOP10.md and journals, and the owner's workbooks; the December 2026 option research is listed count
by count in docs/RESEARCH_EDGE_COUNTS.md); the results of the kept strategies are read live from their own pages, so this page always
shows the same numbers as Elite 4 Edge, Option Picks, the Saturday Fly, the One Trade Plan and the Straddle Bot.
Read-only. No strategy rules are shown here; users do not get the admin-only pages' rows (server.py).

Updated 23 Dec 2026 (owner: "update Research & Edge page"): the Saturday Fly and the One Trade Plan, the searches that found them and
the data loaded for them. Only searches that kept a strategy are listed (owner, 28 Nov 2026). A funnel row with a "page" is the search
behind that page's strategy: a user who cannot open the page does not get the row either.
"""
import logging
from datetime import date

from core import now_utc, iso

log = logging.getLogger("research")

DATA = [
    {"what": "BTC price · Binance BTCUSDT perpetual, 5-minute candles", "from": "2023-01-01", "used": "Indicator strategies (owner's 3-year workbook)"},
    {"what": "BTC price · Delta Exchange BTCUSD, 5-minute candles", "from": "2024-02-01", "used": "Re-checks of the futures strategies on the exchange we trade"},
    {"what": "BTC price · Delta Exchange BTCUSD, 1-minute candles", "from": "2023-12-29", "used": "The market type at each entry and the exact entry minute of the option trades"},
    {"what": "BTC daily options · Delta Exchange India (every expiry: strikes, 15-minute and 1-minute mark prices, real trades, settlement index, fee record)", "from": "2024-01-01",
     "used": "The option strategies and the options bots"},
    {"what": "ETH daily options · Delta Exchange India", "from": "2024-02-08", "used": "Second sample: a rule found on BTC is run again on ETH, which was never used to choose it"},
    {"what": "BTC and ETH futures and options · Delta Exchange global (1-minute futures candles, option mark prices)", "from": "2020-09-01",
     "used": "Long-history checks of the option strategies on five to six years"},
    {"what": "Implied volatility · Deribit DVOL index for BTC and ETH, hourly", "from": "2023-12-01", "used": "Research on what makes an option trade win or lose"},
    {"what": "Futures market data · funding rate, perp premium, open interest, long/short ratios, Coinbase premium", "from": "2023-01-01",
     "used": "Research on crowding and flows"},
    {"what": "This site's own scalp signals, replayed", "from": "2024-09-01", "used": "Flush Short (26 months)"},
]

# Every search, with what passed each check. Counts are versions backtested (one rule set on one timeframe with one exit style
# and direction = one version).
FUNNEL = [
    {"search": "Indicator strategies (owner's 3-year backtest workbook)", "data": "Binance BTCUSDT, 3 years", "tested": 31116,
     "passed": "Top 10 re-tested with our own code: 2 passed (also profitable on unseen 2023 data, and luck never did as well), 1 weaker one kept for its 60% win rate",
     "kept": 3, "kept_as": "On practice in the background. Shown when a practice record reaches +$1,000 or 60% wins"},
    {"search": "BTC option-selling strategies (owner's options workbook)", "data": "Delta options, Jan 2024 → Nov 2026", "tested": 2540,
     "passed": "5 picks rebuilt on Delta's own option prices: 1 confirmed, 2 profitable but sensitive to fills, 2 not confirmed. Dec 2026: 39 versions of "
               "the confirmed pick's entry time, stop and skip rule were tested again; the lower-risk one replaced it (about the same profit at real traded "
               "prices, a fifth of the drawdown) and a second engine matched every trade. 29 Dec 2026: about 100 more versions were tested on real traded prices; the owner chose the safer one that skips about half of the days (494 trades)",
     "kept": 1, "kept_as": "Option Picks (★ Recommended)"},
    {"search": "Weekend option selling: audit of the options workbook's top 10, then the best version", "data": "Delta options, Jan 2024 → Dec 2026; ETH and Delta global from 2020 as second samples",
     "tested": 179, "page": "/saturday-sl2x",
     "passed": "The top 10 showed a profit only because the workbook had left out the days it could not price; with every day traded the trade lost. Of 14 "
               "rule tests on unseen data only the Saturday expiry passed, at both entry times, and luck did as well 1 or 2 times in 1,000. Dec 2026: its exit and its "
               "size were tested again and changed once each (one change made more in every year, the other cut the largest drawdown by almost half). No skip "
               "rule held on both halves of the record",
     "kept": 1, "kept_as": "Saturday Fly"},
    {"search": "Rules built on this site's scalp signals", "data": "26 months of the site's signals", "tested": 10656,
     "passed": "40 passed both halves of the data; only the down-market rule beat a luck test", "kept": 1, "kept_as": "Flush Short (down markets)"},
    {"search": "Option selling at other hours of the day, by market type, then one trade at a time", "tested": 19833, "page": "/solo-plan",
     "data": "Delta options, Feb 2024 → Dec 2026: rules chosen on 2024 and 2025, then 2026 opened; ETH as the second sample; entries checked against Delta's recorded trades",
     "passed": "No single rule reached the return asked for on 2026 at an acceptable drawdown. The closest was joined with the night trades of the earlier "
               "market-type plan, one trade at a time: 6 versions, 1 chosen, and it held in 2026. 198 risk-reward rules (targets, stops, exit times, wider "
               "insurance) were then tested on it: none beat its present rules",
     "kept": 1, "kept_as": "One Trade Plan"},
]

# Shown to admins only (the pages named were admin-only): what left the site.
CHANGES = ["1 Jan 2027: the Saturday Fly runs in its Fair Premium version: it also skips the weeks in which buyers pay too little. Its row here is the new version, tested again from the first trade.",
           "1 Jan 2027: the One Trade Plan runs in its Five Shield version: a loss limit on every trade on top of the four safety rules, and a nearer put in a Range market. Its row here is the new version, tested again from the first trade.",
           "31 Dec 2026: the One Trade Plan ran in its Four Shield version: four safety rules on top of the plan.",
           "30 Dec 2026: the Saturday Fly ran in a safer version.",
           "23 Dec 2026: the Market Plan and Night Strangle left the site. The One Trade Plan trades their night trades itself, one trade at a time; "
           "their paper records and backtests are kept."]

STEPS = [
    ("Backtest on real exchange data", "Every version is run on 3–4 years of real prices with the exchange's fees and 18% GST."),
    ("Re-test with our own code", "A pick from a workbook is rebuilt from scratch and must give the same trades."),
    ("Unseen data", "It must also make money on a period it was not picked on."),
    ("Luck test", "Its result is compared with hundreds of runs of random trades in the same market; luck must not do as well."),
    ("Paper trading", "It runs on live prices for weeks with no money at risk; paper and backtest are compared day by day."),
    ("Real account, small size", "Only then a small real-money test (Real Account Tested)."),
]


def _years(d0, d1):
    a, b = date.fromisoformat(d0[:10]), date.fromisoformat(d1[:10])
    return round((b - a).days / 365.25, 1)


PROVEN_RULE = ("Proven = a profit after all fees on real exchange data, at least 50% winning trades, a profit in every calendar year tested, "
               "and at least 2 years and 100 trades. Profitable = a profit after all fees, but not every one of these yet.")


def _by_year(pairs):
    """[(date string, net)] -> {year: net}."""
    out = {}
    for d, v in pairs:
        if d and v is not None:
            out[d[:4]] = out.get(d[:4], 0.0) + v
    return {y: round(v, 2) for y, v in sorted(out.items())}


def verdict(net, win_rate, yrs, trades, yearly):
    """Proven / Profitable / Not profitable, with what is still missing (see PROVEN_RULE)."""
    if net is None or net <= 0:
        return "Not profitable", []
    why = []
    if win_rate is None or win_rate < 0.5:
        why.append("win rate below 50%")
    lost = [y for y, v in (yearly or {}).items() if v <= 0]
    if lost:
        why.append("loss in " + ", ".join(lost))
    if not yrs or yrs < 2:
        why.append("less than 2 years tested")
    elif (trades or 0) < 100:
        why.append("fewer than 100 trades")
    return ("Proven" if not why else "Profitable"), why


def _row(name, source, d0, d1, trades, wins, net, capital, stage, note="", page=None, compound=False, yearly=None, months=None):
    """One kept strategy. Return = net ÷ capital. A year: fixed size = return ÷ years; compounded = the yearly growth rate.
    months: the strategy's own page counts its period in calendar months (the One Trade Plan); its yearly figure is then return ÷ (months ÷ 12),
    so this page and that page show the same number."""
    yrs = _years(d0, d1) if d0 and d1 else None
    ret = net / capital if capital and net is not None else None
    per_year = None
    if ret is not None and months and months >= 6 and not compound:
        per_year = ret / (months / 12)
    elif ret is not None and yrs and yrs >= 0.5:
        per_year = ((1 + ret) ** (1 / yrs) - 1 if ret > -1 else -1.0) if compound else ret / yrs
    wr = wins / trades if trades else None
    status, why = verdict(net, wr, yrs, trades, yearly)
    return {"strategy": name, "page": page, "source": source, "from": d0, "to": d1, "years": yrs, "trades": trades,
            "wins": wins, "win_rate": wr, "net": round(net, 2) if net is not None else None, "capital": capital,
            "return": ret, "per_year": per_year, "compound": bool(compound), "status": status, "status_why": why, "yearly": yearly or {},
            "stage": stage, "note": note}


FLY = "Saturday Fly"


async def one_trade(cfg=None):
    """The One Trade Plan's row: its backtest file sized by the site's lot rule at the paper bot's own capital and leverages (the figures of its page)."""
    import solo
    bt = solo.backtest_data()
    rows = (bt or {}).get("trades") or []
    if not rows:
        return None
    if cfg is None:
        try:
            cfg = await solo.settings()
        except Exception:
            cfg = dict(solo.DEFAULTS)
    cap = cfg["capital"]
    nets = [(r["day"], r["net_btc"] * solo.row_qty(cfg, r)) for r in rows]
    return _row(solo.SOLO, "Option selling by the clock and the market type", rows[0]["day"], rows[-1]["day"], len(rows), sum(1 for _, v in nets if v > 0), sum(v for _, v in nets), cap,
                "Paper trading", f"${cap:,.0f}, fixed size, one trade open at a time. Its parts were chosen on 2024 and 2025; 2026 was read more than once while it was built, "
                "so 2026 is not a clean unseen year", solo.LINK, yearly=_by_year(nets), months=(bt.get("summary") or {}).get("months"))


async def kept():
    """The kept strategies' results, read from their own pages (same numbers as those pages)."""
    out, today = [], now_utc().date().isoformat()
    import showing
    away = await showing.hidden()                       # strategies that work in the background are not listed (showing.py)
    try:
        import elite
        d = {} if "elite" in away else elite.STATE.get("data") or {}
        a = d.get("A") or {}
        c = a.get("combined") or {}
        if c.get("trades"):
            cap = a.get("capital") or elite.PAPER_CAPITAL
            out.append(_row("Elite 4 Edge", "Indicator workbook + Delta top-20", a.get("from_ist", "2023-01-01"), (d.get("last_candle_ist") or today)[:10],
                            c["trades"], c["wins"], c["net"], cap, "Paper trading", f"$10,000 position at 10x, one trade at a time; return on a ${cap:,.0f} account", "/elite-4-edge",
                            yearly={y["year"]: y["net"] for y in a.get("yearly") or [] if y["year"][:1].isdigit()}))
    except Exception as e:
        log.warning("research elite: %s", e)
    try:
        import optpicks as op
        raw = (op.STATE.get("rows") or {}).get("SSTR") or []
        if raw:
            sizing = (op.STATE.get("data") or {}).get("sizing") or dict(op.SIZING_DEFAULT)
            cap = op.capital_for("SSTR", sizing)
            d0 = min([op.history().get("from") or "2024-01-01"] + [r["day"] for r in raw])
            d1 = max(r["day"] for r in raw)
            for comp, label in ((1.0, "Option Picks · compounded ★ Recommended"), (0.0, "Option Picks · fixed size")):
                priced = op.price_seq("SSTR", raw, {**sizing, "compound": comp})
                s = op.stats(priced, cap, bool(comp))
                out.append(_row(label, "Options workbook (2,540 strategies)", d0, d1, s["trades"], s["wins"], s["net"], cap, "Paper trading · bot on paper",
                                f"${sizing['put_capital']:,.0f} put + ${sizing['call_capital']:,.0f} call at {sizing['put_leverage']:g}x"
                                + ("; each trade sized from the balance" if comp else "; same size every trade"), "/option-picks", bool(comp),
                                _by_year((r["day"], r.get("net")) for r in priced)))
    except Exception as e:
        log.warning("research option picks: %s", e)
    try:
        import straddle
        bt = await straddle.backtest("sb")
        v = (bt.get("variants") or {}).get("mark_fixed")
        if v and v.get("rows"):
            m, rows, inp = v["metrics"], v["rows"], bt["inputs"]
            out.append(_row("Straddle Bot", "Owner's own straddle rules", rows[0]["date"], rows[-1]["date"], m["trades"], m["wins"], m["net"],
                            inp["starting_capital"], "Paper trading", f"${inp['starting_capital']:,.0f} at {inp['leverage']:g}x, fixed size", "/straddle-bot",
                            yearly=_by_year((r["date"], (r.get("net") if r.get("lots") else 0.0) + (r.get("skip_net") or 0.0)) for r in rows)))
    except Exception as e:
        log.warning("research straddle: %s", e)
    try:
        import satfly
        o = satfly.overview()
        s = o["stats"]
        if s.get("trades"):
            out.append(_row(FLY, "Audit of the options workbook's top 10", o["first_day"], o["last_day"], s["trades"], s["wins"], s["net"], satfly.CAPITAL, "Paper trading",
                            f"${satfly.CAPITAL:,.0f} at {satfly.LEVERAGE:g}x, fixed size. At most one trade a week: few trades for three years", "/saturday-sl2x",
                            yearly={y["year"]: y["net"] for y in o.get("yearly") or [] if str(y.get("year"))[:1].isdigit()}))
    except Exception as e:
        log.warning("research saturday fly: %s", e)
    try:
        r = await one_trade()
        if r:
            out.append(r)
    except Exception as e:
        log.warning("research one trade plan: %s", e)
    for mod, name, src, pg in (("runs", "Candle Runs", "Indicator workbook (31,116 backtests)", "/candle-runs"),):
        if mod in away:
            continue
        try:
            m = __import__(mod)
            d = m.STATE.get("data") or {}
            t = (d.get("totals") or {}).get("full") or {}
            if t.get("closed"):
                out.append(_row(name, src, ((d.get("backtest") or {}).get("from_ist") or "")[:10] or None, (d.get("last_candle_ist") or today)[:10],
                                t["closed"], t["wins"], t["net"], 10000.0, "Paper trading", "Return on the $10,000 position (leverage not counted)", pg,
                                yearly=_by_year((p["entry_ist"], p["net"]) for p in d.get("positions") or [] if p.get("status") == "CLOSED")))
        except Exception as e:
            log.warning("research %s: %s", mod, e)
    try:
        import flush
        d = flush.STATE.get("data") or {}
        t = d.get("all") or {}
        rows = d.get("rows") or []
        if t.get("closed") and rows:
            out.append(_row("Flush Short (down markets only)", "Site scalp-signal search (10,656 rules)", rows[-1]["time_ist"][:10], rows[0]["time_ist"][:10],
                            t["closed"], t["wins"], t["net"], 10000.0, "Paper trading", "Trades only in down markets; return on the $10,000 position", "/flush-short",
                            yearly=_by_year((r["time_ist"], r.get("net")) for r in rows if r.get("status") == "CLOSED")))
    except Exception as e:
        log.warning("research flush: %s", e)
    return out


# Same idea counted once (owner, 28 Nov 2026): rows that repeat trades already counted are shown as variants, not added to the total.
IDEAS = [("straddle", "Short ATM straddle into Delta's 17:30 daily expiry"), ("fly", "Iron fly into Delta's Saturday expiry"),
         ("one", "One option sale at a time, chosen by the clock and the market type"), ("trend", "Indicator trades on BTC futures"),
         ("down", "Short breakdowns in down markets")]
ROLES = {
    "Option Picks · fixed size": ("straddle", None),
    "Option Picks · compounded ★ Recommended": ("straddle", "Same trades as Option Picks · fixed size, each sized from the balance"),
    "Straddle Bot": ("straddle", "Same trade on the same days as Option Picks (your own rules)"),
    "Saturday Fly": ("fly", None),                 # Saturday's expiry: the one day Option Picks never trades
    "One Trade Plan": ("one", None),               # its own options at its own hours: no trade of another row
    "Candle Runs": ("trend", None),
    "Elite 4 Edge": ("trend", None),               # it holds the two main Candle Runs rules: when both are listed, Candle Runs is the variant
    "Flush Short (down markets only)": ("down", None),
}


def merge(rows):
    """Tag each row with its idea; counted rows first within an idea. Returns (rows, combined row of counted rows only)."""
    order = {k: i for i, (k, _) in enumerate(IDEAS)}
    names = dict(IDEAS)
    out, names_in = [], {r["strategy"] for r in rows}
    for r in rows:
        idea, same = ROLES.get(r["strategy"], ("other", None))
        if r["strategy"] == "Candle Runs" and "Elite 4 Edge" in names_in:
            same = "Shares rules with Elite 4 Edge, which is counted instead"
        out.append({**r, "idea": idea, "idea_name": names.get(idea, "Other"), "counted": same is None, "same_as": same})
    out.sort(key=lambda r: (order.get(r["idea"], 99), not r["counted"]))
    c = [r for r in out if r["counted"] and r.get("trades")]
    if not c:
        return out, None
    trades, wins = sum(r["trades"] for r in c), sum(r.get("wins") or 0 for r in c)
    net, cap = sum(r["net"] or 0.0 for r in c), sum(r["capital"] or 0.0 for r in c)
    yearly = {}
    for r in c:
        for y, v in (r.get("yearly") or {}).items():
            yearly[y] = round(yearly.get(y, 0.0) + v, 2)
    yrs = max(r["years"] or 0 for r in c)
    per_year = sum(r["net"] / r["years"] for r in c if r["years"] and r["years"] >= 0.5) / cap if cap else None
    status, why = verdict(net, wins / trades if trades else None, yrs, trades, dict(sorted(yearly.items())))
    comb = {"strategy": "All ideas together, each trade counted once", "includes": [r["strategy"] for r in c], "from": min(r["from"] for r in c if r["from"]),
            "to": max(r["to"] for r in c if r["to"]), "years": yrs, "trades": trades, "wins": wins, "win_rate": wins / trades if trades else None,
            "net": round(net, 2), "capital": cap, "return": net / cap if cap else None, "per_year": per_year, "yearly": dict(sorted(yearly.items())),
            "status": status, "status_why": why, "ideas": len({r["idea"] for r in c})}
    return out, comb


async def overview(hidden=None, admin=True):
    """hidden: pages this viewer cannot open (their strategies' rows and searches are left out, and the totals count only what is shown).
    admin: also gets the notes about what left the site (the pages named there were admin-only)."""
    today = now_utc().date().isoformat()
    data = [{**d, "to": today, "years": _years(d["from"], today)} for d in DATA]
    funnel = [f for f in FUNNEL if not (hidden and f.get("page") in hidden)]
    tested = sum(f["tested"] for f in funnel)
    k = await kept()
    if hidden:
        k = [r for r in k if r.get("page") not in hidden]
    k, combined = merge(k)
    return {"computed_at": iso(now_utc()), "data": data, "funnel": funnel, "steps": [{"title": a, "text": b} for a, b in STEPS], "kept": k, "combined": combined,
            "changes": list(CHANGES) if admin else [],
            "totals": {"tested": tested, "searches": len(funnel), "kept": sum(f["kept"] for f in funnel), "years": max(d["years"] for d in data),
                       "since": min(d["from"] for d in data), "pass_rate": sum(f["kept"] for f in funnel) / tested},
            "proven_rule": PROVEN_RULE, "note": "Backtests and paper trading, not a promise of future results. Each strategy's page shows its paper trading next to its backtest."}
