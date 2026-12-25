"""Saturday Fly journal: the iron fly closed on Saturday at 17:04 IST (owner, 25 Dec 2026: 26 minutes before the expiry, so its money is free for
Option Picks at 17:06; 17:09 for one day before that; the file that held it to the 17:30 settlement is satfly_history_hold.json). Before that: held to settlement (owner, 30 Nov 2026 as "Saturday SL 2x" with a stop at 2x the credit; rule changed by the owner on
18 Dec 2026 to hold-to-settlement after the study "Saturday SL 2x - the best version": +22% net, lower drawdown, better in every year; the
old file is satfly_history_sl2x.json).

A backtest journal only: no paper or live orders, no keys, nothing here trades. The trade facts (per 1 BTC per leg, from Delta
Exchange India mark prices, the official settlement index and Delta's fee record) are in satfly_history.json; this module
prices them at one fixed size and adds the totals, the yearly and monthly tables and the running capital.

Fixed size: every trade is sized from the starting capital, whatever the capital is after earlier trades:
    BTC per leg = floor(capital x leverage x share / BTC index at entry / 0.001) x 0.001      (Delta's lot is 0.001 BTC)
share (owner, 22 Dec 2026, the best tested version): 0.5 in a volatile week (BTC's 30-day realised volatility above 55.2% at the entry), else 1.
Same 155 weeks at $4,000 x 10x, held to settlement: $17,484 vs $16,614 at full size, max drawdown $1,319 vs $2,481, worst week -$928 vs -$1,183. Closed at 17:04: $16,559, $1,322, -$863 (at 17:09: $16,369, $1,485, -$915). It lowers risk; on
ETH Saturdays it also lowered profit a little, and 155 weeks do not prove it.
The reference is the study workbook "Saturday fly hold to settlement - backtest.xlsx" (research2/satbest, 18 Dec 2026), whose engine
reproduced the previous journal to the cent before the stop was removed: tests/test_satfly.py checks these totals against it.

Limits of this backtest (kept here; the owner took the note off the page on 30 Nov 2026):
  - no paper or live trade of this strategy has been placed;
  - the Saturday rule was seen in the whole-period results before it was written down, so it is not tested on unseen data;
  - the 17:04 prices are Delta's 1-minute mark prices plus 1% (bought back) or less 1% (sold): the real price gap can be wider in the last minutes;
  - there is no stop: the wings cap the loss at about (5% of BTC - the credit) per BTC, and the four legs can show 2-4x the credit as an
    unrealised loss overnight (3 of 154 nights did);
  - Delta's order-book depth at this size and the exact margin for the short legs were not checked.
"""
import json
import logging
import math
import os
from collections import defaultdict

log = logging.getLogger("satfly")

HISTORY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "satfly_history.json")
NAME = "Saturday Fly"
CAPITAL = 4000.0
LEVERAGE = 10.0
LOT = 0.001
_HIST = {}
# The rule as the page shows it. Sent to the admin only (viewer.satfly_view keeps a fixed list of keys).
RULES = [
    {"label": "Entry", "text": "Friday 21:30 IST, for the option expiry on Saturday 17:30 IST: sell the at-the-money put and call (same strike, nearest to the BTC index) "
                               "and buy a put and a call at the listed strikes nearest to 5% below and 5% above."},
    {"label": "Target and stop", "text": "No target: the trade is closed by the clock, not by a profit level. No stop: the wings are the cap: the most the trade can lose is about (5% of BTC minus the credit) per BTC. The previous rule's 2x stop "
                              "closed 19 trades in three years, 15 of which would have ended better held on (study of 18 Dec 2026)."},
    {"label": "Exit", "text": "Saturday 17:04 IST: buy back the two sold options and sell the two wings, so the money is free for Option Picks at 17:06 (owner, 25 Dec 2026). Nothing is closed before that, even when the four legs show 2-4x the credit overnight. "
                              "The previous rule held it to the 17:30 settlement: $17,484 instead of $16,559 in the backtest, because the close costs the price gap on four legs."},
    {"label": "Size", "text": f"${CAPITAL:,.0f} × {LEVERAGE:g}x ÷ BTC index at entry, rounded down to 0.001 BTC per leg. It does not grow with the profit."},
    {"label": "Half size in volatile weeks", "text": "Before the entry, look at BTC's 30-day realised volatility (hourly closes, per year). Above 55.2%: trade half the usual lots. At 55.2% or below: full size "
                              "(owner, 22 Dec 2026). In the backtest 34 of 155 weeks were half size, among them all three losses of December 2026; it lowered the largest drop by almost half for about the same profit."},
    {"label": "How it was tested", "text": "Backtest on Delta Exchange India: only strikes that were listed at the entry time, sold at the mark price less the larger of $0.10 or 1%, "
                                           "bought back at the 17:04 mark plus the same, Delta's option fee with its cap, plus 18% GST. Every Saturday expiry in the period is in the journal, "
                                           "winning or losing."},
]


def history():
    if "doc" not in _HIST:
        try:
            with open(HISTORY_FILE) as f:
                _HIST["doc"] = json.load(f)
        except Exception as e:
            log.warning("saturday history not loaded: %s", e)
            _HIST["doc"] = {"trades": [], "from": None, "to": None}
    return _HIST["doc"]


def size(capital, leverage, spot, share=1.0):
    return math.floor(capital * leverage * share / spot / LOT + 1e-9) * LOT


def journal(capital=CAPITAL, leverage=LEVERAGE):
    """Every trade at the fixed size, oldest first, with the running capital, peak and drawdown."""
    rows, eq, pk = [], capital, capital
    for i, t in enumerate(sorted(history().get("trades") or [], key=lambda t: t["entry_ist"]), 1):
        share = t.get("share", 1.0)
        q = size(capital, leverage, t["spot"], share)
        gross, fees = t["gross_btc"] * q, t["fees_btc"] * q
        net = gross - fees
        before, eq = eq, eq + net
        pk = max(pk, eq)
        rows.append({"n": i, "day": t["day"], "entry_ist": t["entry_ist"], "spot": t["spot"], "body": t["body_put"], "wing_put": t["wing_put"],
                     "wing_call": t["wing_call"], "credit": round(t["credit"], 2), "exit": t["exit"], "exit_ist": t["exit_ist"], "settle": round(t["settle"], 1),
                     "cost_close": round(t["cost_close"], 2), "qty": round(q, 3), "credit_usd": round(t["credit"] * q, 2), "capital_before": round(before, 2),
                     "gross": round(gross, 2), "fees": round(fees, 2), "net": round(net, 2), "result": "Win" if net > 0 else "Loss",
                     "cumulative": round(eq - capital, 2), "equity": round(eq, 2), "drawdown": round(pk - eq, 2), "_net": net, "_gross": gross, "_fees": fees,
                     # per 1 BTC per leg (owner, 14 Dec 2026): the page re-sizes every figure to the viewer's capital and leverage
                     "gross_btc": round(t["gross_btc"], 4), "costs_btc": round(t["fees_btc"], 4), "net_btc": round(t["gross_btc"] - t["fees_btc"], 4),
                     "share": share, "rv30": t.get("rv30")})
    return rows


def stats(rows, capital=CAPITAL):
    n = len(rows)
    if not n:
        return {"trades": 0, "wins": 0, "losses": 0, "win_rate": None, "stops": 0, "gross": 0.0, "fees": 0.0, "net": 0.0, "return": None, "capital": capital,
                "final_equity": capital, "best": None, "worst": None, "avg_win": None, "avg_loss": None, "reward_risk": None, "breakeven_win_rate": None,
                "max_dd": 0.0, "max_dd_pct": None, "lowest_balance": capital, "max_qty": None}
    eq = pk = low = capital
    dd = ddp = 0.0
    for r in rows:
        eq += r["_net"]; pk = max(pk, eq); low = min(low, eq)
        if pk - eq > dd:
            dd, ddp = pk - eq, (pk - eq) / pk
    wins = [r["_net"] for r in rows if r["_net"] > 0]
    losses = [r["_net"] for r in rows if r["_net"] <= 0]
    aw = sum(wins) / len(wins) if wins else None
    al = sum(losses) / len(losses) if losses else None
    net = sum(r["_net"] for r in rows)
    return {"trades": n, "wins": len(wins), "losses": len(losses), "win_rate": len(wins) / n, "stops": sum(r["exit"] == "Stop" for r in rows),
            "gross": round(sum(r["_gross"] for r in rows), 2), "fees": round(sum(r["_fees"] for r in rows), 2), "net": round(net, 2),
            "return": net / capital if capital else None, "capital": capital, "final_equity": round(capital + net, 2),
            "best": round(max(r["_net"] for r in rows), 2), "worst": round(min(r["_net"] for r in rows), 2),
            "avg_win": round(aw, 2) if aw is not None else None, "avg_loss": round(al, 2) if al is not None else None,
            "reward_risk": (aw / -al) if aw and al else None, "breakeven_win_rate": (-al / (aw - al)) if aw and al else None,
            "max_dd": round(dd, 2), "max_dd_pct": ddp, "lowest_balance": round(low, 2), "max_qty": max(r["qty"] for r in rows)}


def tables(rows, capital=CAPITAL):
    """Yearly and monthly tables. Fixed size: return = net of the period / the starting capital."""
    by_y, by_m = defaultdict(list), defaultdict(list)
    for r in rows:
        by_y[r["day"][:4]].append(r); by_m[r["day"][:7]].append(r)

    def line(sub):
        w = sum(r["_net"] > 0 for r in sub)
        return {"trades": len(sub), "wins": w, "win_rate": w / len(sub), "gross": round(sum(r["_gross"] for r in sub), 2),
                "fees": round(sum(r["_fees"] for r in sub), 2), "net": round(sum(r["_net"] for r in sub), 2), "_net": sum(r["_net"] for r in sub)}
    cum, years = 0.0, []
    for y in sorted(by_y):
        s = line(by_y[y]); cum += s.pop("_net")
        years.append({"year": y, **s, "return": s["net"] / capital if capital else None, "worst": round(min(r["_net"] for r in by_y[y]), 2),
                      "cumulative": round(cum, 2), "equity": round(capital + cum, 2)})
    if years:
        t = line(rows); t.pop("_net")
        years.append({"year": "Total", **t, "return": cum / capital if capital else None, "worst": round(min(r["_net"] for r in rows), 2),
                      "cumulative": t["net"], "equity": round(capital + cum, 2)})
    cum, months = 0.0, []
    for m in sorted(by_m):
        s = line(by_m[m]); cum += s.pop("_net")
        months.append({"month": m, **s, "cumulative": round(cum, 2), "equity": round(capital + cum, 2)})
    return years, months


def overview():
    h = history()
    rows = journal()
    st = stats(rows)
    years, months = tables(rows)
    pub = [{k: v for k, v in r.items() if not k.startswith("_")} for r in rows]
    return {"name": NAME, "size_label": f"${CAPITAL:,.0f} · Fixed capital", "capital": CAPITAL, "leverage": LEVERAGE,
            "from": h.get("from"), "to": h.get("to"), "first_day": rows[0]["day"] if rows else None, "last_day": rows[-1]["day"] if rows else None,
            "stats": st, "yearly": years, "monthly": months, "trades": pub,
            "curve": [{"t": r["day"], "v": r["equity"]} for r in rows],
            "rules": RULES,
            "paper_only": True}
