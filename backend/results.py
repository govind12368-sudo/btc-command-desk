"""Backtest Results page (owner, 30 Nov 2026; admin only).

One table: each strategy's backtest with trades, winning and losing trades, win ratio, gross and net P&L, worst trade and max
drawdown. Every number is read from the strategy's own module (the same figures as its page); nothing is computed twice or tuned here.
Max drawdown %: fixed size = drawdown ÷ the capital; compounded = drawdown ÷ the peak balance (the size grows with the balance).
"""
import logging
from datetime import datetime

from core import iso, now_utc

log = logging.getLogger("results")


def row(strategy, page, basis, size, d0, d1, capital, trades, wins, losses, gross, fees, net, worst, max_dd, max_dd_pct=None, compound=False, main=True, note=""):
    dd = abs(max_dd) if max_dd is not None else None
    if max_dd_pct is None and dd is not None and capital and not compound:
        max_dd_pct = dd / capital
    r2 = lambda v: round(v, 2) if v is not None else None
    return {"strategy": strategy, "page": page, "basis": basis, "size": size, "from": d0, "to": d1, "capital": capital, "trades": trades, "wins": wins,
            "losses": losses, "win_rate": wins / trades if trades and wins is not None else None, "gross": r2(gross), "fees": r2(fees), "net": r2(net),
            "return": net / capital if capital and net is not None else None, "worst": r2(worst), "max_dd": r2(dd),
            "max_dd_pct": abs(max_dd_pct) if max_dd_pct is not None else None, "dd_of": "peak" if compound else "capital", "compound": bool(compound),
            "main": bool(main), "note": note}


def flush_rows():
    import flush
    ev = flush.FLUSH_EVIDENCE
    n = ev["all"]["n"]
    wins = round(ev["all"]["win"] * n)
    out = [row("Flush Short", "/flush-short", "26-month replay of the site's signals on Delta BTCUSD 5-minute candles", "$10,000 position", "2024-10-21", "2026-11-13",
               flush.NOTIONAL, n, wins, n - wins, None, None, ev["all"]["usd"] * n, None, None,
               note="The replay kept its totals only (trades, win ratio, average net a trade), so gross, worst trade and max drawdown are not available. "
                    "Net = 45 trades × $24.14 a trade.")]
    d = flush.STATE.get("data") or {}
    c = sorted([r for r in d.get("rows") or [] if r.get("status") == "CLOSED"], key=lambda r: r.get("exit_t") or 0)
    if c:
        eq = pk = dd = 0.0
        for r in c:
            eq += r["net"]; pk = max(pk, eq); dd = max(dd, pk - eq)
        w = sum(r["net"] > 0 for r in c)
        out.append(row("Flush Short", "/flush-short", "Site journal (replay before " + datetime.strptime(flush.LIVE_IST[:10], "%Y-%m-%d").strftime("%-d %b %Y") + ", paper trades after)", "$10,000 position",
                       min(r["time_ist"] for r in c)[:10], max(r["time_ist"] for r in c)[:10], flush.NOTIONAL, len(c), w, len(c) - w,
                       sum(r["gross"] for r in c), sum(r["fees"] for r in c), sum(r["net"] for r in c), min(r["net"] for r in c), dd, main=False))
    return out


def elite_rows():
    import elite
    d = elite.STATE.get("data") or {}
    a = d.get("A") or {}
    c = a.get("combined") or {}
    if not c.get("trades"):
        return []
    closed = [t for t in a.get("trades") or [] if t.get("status") == "CLOSED"]
    cap = a.get("capital") or elite.PAPER_CAPITAL
    return [row("Elite 4 Edge", "/elite-4-edge", "The site's own code on Binance (to 31 Jan 2024) and Delta BTCUSD 5-minute candles",
                f"${elite.NOTIONAL:,.0f} position at {elite.LEVERAGE}x, one trade at a time, ${cap:,.0f} account", a.get("from_ist", "2023-01-01"),
                (d.get("last_candle_ist") or iso(now_utc()))[:10], cap, c["trades"], c["wins"], c["losses"], c["gross"], c["fees"], c["net"],
                min((t["net"] for t in closed), default=None), c.get("max_dd"))]


def optpicks_rows():
    import optpicks as op
    raw = (op.STATE.get("rows") or {}).get("SSTR") or []
    if not raw:
        return []
    sizing = (op.STATE.get("data") or {}).get("sizing") or dict(op.SIZING_DEFAULT)
    cap = op.capital_for("SSTR", sizing)
    now_comp = op.compounding(sizing)
    d0 = "2024-04-01"                                                      # the rule's own test starts here, not with the history file (its first trade was on 9 April)
    d1 = max([op.STATE.get("period_to") or op.SSTR_HISTORY_TO.isoformat()] + [r["day"] for r in raw])     # the last day looked at, a skipped day too
    lab = f"${sizing['put_capital']:,.0f} put + ${sizing['call_capital']:,.0f} call at {sizing['put_leverage']:g}x"
    out = []
    for comp in (False, True):
        s = op.stats(op.price_seq("SSTR", raw, {**sizing, "compound": 1.0 if comp else 0.0}), cap, comp)
        out.append(row("Option Picks", "/option-picks", "Delta Exchange India: real trades, official settlement and fee record",
                       lab + (", compounded" if comp else ", fixed size") + (" (the page's setting now)" if comp == now_comp else ""), d0, d1, cap,
                       s["trades"], s["wins"], s["losses"], s["gross"], s["fees"], s["net"], s["worst"], s["max_dd"], s["max_dd_pct"] if comp else None,
                       compound=comp, main=not comp))
    return out


def saturday_rows():
    import satfly
    o = satfly.overview()
    s = o["stats"]
    if not s["trades"]:
        return []
    return [row(satfly.NAME, "/saturday-sl2x", "Delta Exchange India: real trades, official settlement and fee record",
                f"${satfly.CAPITAL:,.0f} at {satfly.LEVERAGE:g}x, no trade in volatile weeks", o["first_day"], o["last_day"], satfly.CAPITAL, s["trades"], s["wins"], s["losses"],
                s["gross"], s["fees"], s["net"], s["worst"], s["max_dd"])]


async def one_trade_rows():
    """The One Trade Plan (it joined this table on 23 Dec 2026): its backtest file sized by the site's lot rule at the paper bot's own capital and leverages,
    the figures of its page. One trade is open at a time, so the drawdown is the plain running one."""
    import math

    import solo
    bt = solo.backtest_data()
    trades = (bt or {}).get("trades") or []
    if not trades:
        return []
    try:
        cfg = await solo.settings()
    except Exception:
        cfg = dict(solo.DEFAULTS)
    cap = cfg["capital"]
    lev = {"day_up": cfg["lev_day"], "day_range": cfg["lev_day"], "night": cfg["lev_night"], "down": cfg["lev_down"]}
    gross = fees = net = peak = dd = 0.0
    wins, worst = 0, 0.0
    for t in trades:
        q = math.floor(cap * lev[t["kind"]] / (t.get("nlegs") or 1) / t["spot"] / 0.001 + 1e-6) * 0.001
        v = t["net_btc"] * q
        gross += t["gross_btc"] * q; fees += t["costs_btc"] * q; net += v
        wins += v > 0; worst = min(worst, v)
        peak = max(peak, net); dd = max(dd, peak - net)
    return [row(solo.SOLO, solo.LINK, "Delta Exchange India: real trades, official settlement and fee record",
                f"${cap:,.0f} at {cfg['lev_day']:g}x / {cfg['lev_night']:g}x / {cfg['lev_down']:g}x by trade, fixed size, one trade at a time", trades[0]["day"], trades[-1]["day"],
                cap, len(trades), wins, len(trades) - wins, gross, fees, net, worst, dd,
                note="The amount shown under Gross P&L is fees and GST plus the net cost of the insurance wings (what they cost less what they paid back).")]


async def straddle_rows():
    import straddle
    bt = await straddle.backtest("sb")
    inp = bt["inputs"]
    out = []
    for key, comp in (("mark_fixed", False), ("mark_compound", True)):
        v = (bt.get("variants") or {}).get(key)
        if not v or not v.get("rows"):
            continue
        m, rows = v["metrics"], v["rows"]
        out.append(row("Straddle Bot", "/straddle-bot", "Owner's straddle workbook, Delta mark prices",
                       f"${inp['starting_capital']:,.0f} at {inp['leverage']:g}x, " + ("compounded" if comp else "fixed size"), rows[0]["date"], rows[-1]["date"],
                       inp["starting_capital"], m["trades"], m["wins"], m["losses"], m["gross"], m["fees"], m["net"], m["worst"], m["max_dd"],
                       m["max_dd_pct"] if comp else None, compound=comp, main=not comp))
    return out


async def overview():
    import showing
    away, rows = await showing.hidden(), []
    for name, fn in (("flush", flush_rows), ("elite", (lambda: []) if "elite" in away else elite_rows), ("option picks", optpicks_rows), ("saturday", saturday_rows)):
        try:
            rows += fn()
        except Exception as e:
            log.warning("results %s: %s", name, e)
    try:
        sat = next((i for i, r in enumerate(rows) if r["page"] == "/saturday-sl2x"), len(rows) - 1)
        rows[sat + 1:sat + 1] = await one_trade_rows()             # next to the other option strategies
    except Exception as e:
        log.warning("results one trade plan: %s", e)
    try:
        rows += await straddle_rows()
    except Exception as e:
        log.warning("results straddle: %s", e)
    return {"computed_at": iso(now_utc()), "rows": rows, "strategies": len({r["strategy"] for r in rows}),
            "note": "Backtests, not live trading. Net P&L is after fees and GST. Each strategy is shown at its own size, so the dollar figures are not comparable "
                    "across rows; use the win ratio and the drawdown % for that."}
