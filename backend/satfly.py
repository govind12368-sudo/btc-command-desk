"""Saturday Fly: Fair Premium journal (owner, 1 Jan 2027): the iron fly held to the Saturday 17:30 settlement at 25x; no trade in a volatile week, and no trade when the premium is thin (the entry IV under 70% of the
volatility index). Before that: every calm week at 13x (30 Dec 2026, "Safer 2"; satfly_history_safer2.json), closed at 17:04 at 10x
(25 Dec; satfly_history_1704.json), half size in a volatile week (22 Dec 2026), held every week (18 Dec; satfly_history_hold.json), a stop at 2x the credit (30 Nov, "Saturday SL 2x"; satfly_history_sl2x.json).

A backtest journal only: nothing here trades. The trade facts (per 1 BTC per leg, at Delta Exchange India's REAL traded prices, the first real trade within 10 minutes and 2% worse) are in
satfly_history.json; this module prices them at one fixed size and adds the totals, the yearly and monthly tables and the running capital.

Fixed size: every trade is sized from the starting capital, whatever the capital is after earlier trades:
    BTC per leg = floor(capital x leverage / 2 sold options / BTC index at entry / 0.001) x 0.001      (Delta's lot is 0.001 BTC)
The leverage counts BOTH sold options, as Delta's margin does and as the other two strategies do (owner, 29 Dec 2026: "capital properly manage per leg ... practical with Delta Exchange"). Until that day the
backtest put the whole leverage on each side, so its "10x" was 20x in total: Delta asks twice the capital for that.
Fair Premium: $20,073 at 25x and $4,000. 72 trades 1 Apr 2024 - 28 Dec 2026; 31 volatile weeks (BTC's 30-day realised volatility above 55.2% at the entry) and 40 weeks with a thin premium skipped.
The reference is the workbook "Saturday Fly - best version.xlsx": tests/test_satfly.py checks these totals against it.

Limits of this backtest (kept here; the owner took the note off the page on 30 Nov 2026):
  - no paper or live trade of this strategy has been placed;
  - the Saturday rule was seen in the whole-period results before it was written down, so it is not tested on unseen data;
  - the real price gap can be wider in the last minutes than the 2% used;
  - the 70% line was found on these same trades. Weeks close to it can fall on either side: with Delta's mark price instead of the real trades the same rule takes 73 weeks and makes $18,777, its worst
    trade is -$1,134;
  - on 11 Oct 2025 BTC fell 5.5% and the loss was small only because no put lower than 1.7% below BTC was listed. With a put 5% away it would have been about -$1,830 at 25x and $4,000;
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
LEVERAGE = 25.0
VERSION = "Fair Premium"                                # the same word as satpaper.VERSION
LOT = 0.001
_HIST = {}
# The rule as the page shows it. Sent to the admin only (viewer.satfly_view keeps a fixed list of keys).
RULES = [
    {"label": "Look first", "text": "Friday 21:28 IST: BTC's 30-day volatility (hourly closes, per year). Above 55.2%: SKIP this week. "
                                    "Then the premium: the IV of the put and the call you will sell, from what buyers pay. Under 70% of the volatility index (DVOL): SKIP this week. Example: index 50, so the IV must be 35% or more. "
                                    "The practice bot looks again at 21:35, with the prices of its entry, and that look decides."},
    {"label": "Entry", "text": "Friday 21:30 IST, for the options that expire on Saturday 17:30: sell the put and the call at the same strike, nearest to the BTC index, "
                               "and buy a put about 5% below and a call about 5% above, with the same lots."},
    {"label": "Target and stop", "text": "No target and no stop. The two bought options limit the loss."},
    {"label": "Exit", "text": "Hold to Saturday 17:30 IST: Delta settles the four options by itself, nothing to buy back. Option Picks (17:03) is skipped that Saturday, because the Fly still uses the money."},
    {"label": "Lots", "text": "Capital × leverage ÷ 2 ÷ BTC price × 1,000 on each of the four options. The leverage counts the put and the call together, as Delta's margin does. It does not grow with the profit."},
    {"label": "How it was tested", "text": "Real traded prices on Delta Exchange India: the first real trade within 10 minutes of the entry, 2% worse, Delta's own settlement price at 17:30, Delta's option fee with its cap, plus 18% GST. "
                                           "72 weeks traded, 31 volatile weeks and 40 weeks with a thin premium skipped, 1 April 2024 to 28 December 2026. Every traded week is in the journal, winning or losing. "
                                           "The 70% line was found on these same trades, so the future can be weaker. One trade can lose about half of the capital at 25x when BTC moves 5% or more: on 11 October 2025 the loss was small only because "
                                           "Delta had listed no put further away than 1.7%. With a put 5% away it would have been about $1,830 on $4,000."},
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


SOLD = 2                                                # the sold put and the sold call share the money


def size(capital, leverage, spot, share=1.0):
    return math.floor(capital * leverage * share / SOLD / spot / LOT + 1e-9) * LOT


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
                     "share": share, "rv30": t.get("rv30"), "iv": t.get("iv"), "dvol": t.get("dvol")})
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
    sk = h.get("skipped") or []
    return {"name": NAME, "version": VERSION, "skipped": {"wild": sum(x.get("reason") == "wild" for x in sk), "thin": sum(x.get("reason") == "thin" for x in sk)}, "size_label": f"${CAPITAL:,.0f} · Fixed capital", "capital": CAPITAL, "leverage": LEVERAGE,
            "from": h.get("from"), "to": h.get("to"), "first_day": rows[0]["day"] if rows else None, "last_day": rows[-1]["day"] if rows else None,
            "stats": st, "yearly": years, "monthly": months, "trades": pub,
            "curve": [{"t": r["day"], "v": r["equity"]} for r in rows],
            "rules": RULES,
            "paper_only": True}
