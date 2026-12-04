"""Combined $10,000 25x journal (owner, 4 Dec 2026): Option Picks and Saturday SL 2x from one pot, fixed size.

A backtest journal only: no paper or live orders, no keys, nothing here trades. The owner chose this setup in his workbook
(Option_Picks_and_Saturday_SL2x_fresh_audit_4Dec2026.xlsx, sheet "Combined $10,000 25x", column "Fixed capital", view 2 =
real traded prices); tests/test_combined.py checks these totals against that sheet.

The page is light on the server on purpose (owner: "not other data consume site server or load server"): the trade facts are
a static file (combined_history.json, per 1 BTC, made once from Delta Exchange India's public history), the journal is priced
once per process and kept in memory, and nothing here reads the database, calls Delta or runs in the background.

The combination rule: both strategies share one capital and never overlap. Option Picks trades whose expiry is a Saturday are
left out, because the Saturday iron fly (entered Friday 21:30 IST) already holds that expiry.
    Option Picks size per leg = floor(capital / 2 x leverage / BTC price / 0.001) x 0.001
    Saturday SL 2x size       = floor(capital x leverage / BTC index / 0.001) x 0.001
Fixed size: every trade is sized from the starting capital, whatever the balance is after earlier trades.

Limits of this backtest (the numbers behind them are on the page, for the admin):
  - no paper or live trade of this setup has been placed;
  - "real traded price" is the last trade Delta printed around the entry; how much could be sold at that price is not known;
  - at 25x the Saturday fly risks most of the pot in one week: the drawdown in this journal is larger than the starting capital.
"""
import json
import logging
import math
import os
from collections import defaultdict
from statistics import median

log = logging.getLogger("combined")

HISTORY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "combined_history.json")
NAME = "Combined $10,000 25x"
CAPITAL = 10000.0
LEVERAGE = 25.0
LOT = 0.001
STOP_MULTIPLE = 2.0                    # both strategies: stop at 2x the credit = risk one credit to keep one credit
_CACHE = {}
# Sent to the admin only (the endpoint is admin only).
RULES = [
    {"label": "Capital", "text": f"One pot of ${CAPITAL:,.0f} at {LEVERAGE:g}x for both strategies. Fixed capital: every trade is sized from ${CAPITAL:,.0f}; the size does not grow with the profit."},
    {"label": "Option Picks", "text": "Every day at 17:00 IST for the 17:30 IST expiry: sell the at-the-money put and call. Half the capital on each leg "
                                      f"(${CAPITAL / 2:,.0f} × {LEVERAGE:g} ÷ BTC price, rounded down to 0.001 BTC). No trade when the put is worth less than $20. "
                                      "Each leg is bought back when its price reaches 2x its sell price; otherwise it is held to expiry."},
    {"label": "Saturday SL 2x", "text": "Friday 21:30 IST for the Saturday 17:30 IST expiry: sell the at-the-money put and call and buy a put and a call about 5% away. "
                                        f"Full capital (${CAPITAL:,.0f} × {LEVERAGE:g} ÷ BTC index, rounded down to 0.001 BTC). All four legs are closed when buying them back would cost 2x the credit; "
                                        "otherwise held to expiry."},
    {"label": "Combination rule", "text": "No Option Picks trade on a Saturday expiry: the Saturday trade already holds that expiry. So the two never run at the same time and the capital "
                                          "passes from one trade to the next."},
    {"label": "Risk : reward", "text": "1 : 1 by rule in both strategies. A stop at 2x the credit risks one credit to keep one credit."},
    {"label": "Prices in this journal", "text": "Real traded prices on Delta Exchange India: a day is in the journal only when every leg really traded at the entry time. "
                                                "Delta's option fee with its cap, plus 18% GST. Winning and losing trades are all listed."},
    {"label": "What it is", "text": "A backtest, not live trading. No order has been placed with these rules."},
]


def history():
    if "doc" not in _CACHE:
        try:
            with open(HISTORY_FILE) as f:
                _CACHE["doc"] = json.load(f)
        except Exception as e:
            log.warning("combined history not loaded: %s", e)
            _CACHE["doc"] = {"trades": [], "from": None, "to": None, "counts": {}}
    return _CACHE["doc"]


def size(strategy, capital, leverage, price):
    """BTC per leg. Option Picks puts half the capital on each leg; the Saturday trade uses all of it."""
    base = capital / 2 if strategy == "Picks" else capital
    return math.floor(base * leverage / price / LOT + 1e-9) * LOT


def journal(capital=CAPITAL, leverage=LEVERAGE):
    """Every trade at the fixed size, in entry order, with the running capital and drawdown."""
    rows, eq = [], capital
    for i, t in enumerate(sorted(history().get("trades") or [], key=lambda t: t["entry_ist"]), 1):
        q = size(t["s"], capital, leverage, t["price"])
        gross, fees = t["gross_btc"] * q, t["fees_btc"] * q
        net = gross - fees
        eq += net
        wing = max(t["strike"] - t["wing_put"], t["wing_call"] - t["strike"]) if t["s"] == "Saturday" else None
        rows.append({"n": i, "strategy": "Option Picks" if t["s"] == "Picks" else "Saturday SL 2x", "day": t["day"], "entry_ist": t["entry_ist"], "price": t["price"],
                     "strike": t["strike"], "wing_put": t.get("wing_put"), "wing_call": t.get("wing_call"), "exit": t["exit"], "qty": round(q, 3),
                     "credit_usd": round(t["credit"] * q, 2), "gross": round(gross, 2), "fees": round(fees, 2), "net": round(net, 2),
                     "result": "Win" if net > 0 else "Loss", "cumulative": round(eq - capital, 2), "equity": round(eq, 2),
                     "_net": net, "_gross": gross, "_fees": fees, "_wing_loss": (wing - t["credit"]) * q if wing is not None else None})
    return rows


def stats(rows, capital=CAPITAL):
    n = len(rows)
    if not n:
        return {"trades": 0, "wins": 0, "losses": 0, "win_rate": None, "gross": 0.0, "fees": 0.0, "net": 0.0, "return": None, "capital": capital, "final_equity": capital,
                "best": None, "worst": None, "avg_win": None, "avg_loss": None, "reward_risk": None, "breakeven_win_rate": None, "max_dd": 0.0, "max_dd_pct": None,
                "lowest_balance": capital, "max_qty": None}
    eq = pk = low = capital
    dd = 0.0
    for r in rows:
        eq += r["_net"]; pk = max(pk, eq); low = min(low, eq); dd = max(dd, pk - eq)
    wins = [r["_net"] for r in rows if r["_net"] > 0]
    losses = [r["_net"] for r in rows if r["_net"] <= 0]
    aw = sum(wins) / len(wins) if wins else None
    al = sum(losses) / len(losses) if losses else None
    net = sum(r["_net"] for r in rows)
    return {"trades": n, "wins": len(wins), "losses": len(losses), "win_rate": len(wins) / n,
            "gross": round(sum(r["_gross"] for r in rows), 2), "fees": round(sum(r["_fees"] for r in rows), 2), "net": round(net, 2),
            "return": net / capital if capital else None, "capital": capital, "final_equity": round(capital + net, 2),
            "best": round(max(r["_net"] for r in rows), 2), "worst": round(min(r["_net"] for r in rows), 2),
            "avg_win": round(aw, 2) if aw is not None else None, "avg_loss": round(al, 2) if al is not None else None,
            "reward_risk": (aw / -al) if aw and al else None, "breakeven_win_rate": (-al / (aw - al)) if aw and al else None,
            # fixed size: the drawdown is measured against the starting capital, the money actually put in
            "max_dd": round(dd, 2), "max_dd_pct": dd / capital if capital else None, "lowest_balance": round(low, 2), "max_qty": max(r["qty"] for r in rows)}


def _line(sub):
    w = sum(r["_net"] > 0 for r in sub)
    return {"trades": len(sub), "wins": w, "losses": len(sub) - w, "win_rate": w / len(sub), "gross": round(sum(r["_gross"] for r in sub), 2),
            "fees": round(sum(r["_fees"] for r in sub), 2), "net": round(sum(r["_net"] for r in sub), 2), "worst": round(min(r["_net"] for r in sub), 2)}


def yearly(rows, capital=CAPITAL):
    by = defaultdict(list)
    for r in rows:
        by[r["day"][:4]].append(r)
    out, cum = [], 0.0
    for y in sorted(by):
        s = _line(by[y]); cum += sum(r["_net"] for r in by[y])
        out.append({"year": y, **s, "return": s["net"] / capital if capital else None, "equity": round(capital + cum, 2)})
    if out:
        out.append({"year": "Total", **_line(rows), "return": cum / capital if capital else None, "equity": round(capital + cum, 2)})
    return out


def by_strategy(rows):
    out = []
    for name in ("Option Picks", "Saturday SL 2x"):
        sub = [r for r in rows if r["strategy"] == name]
        if not sub:
            continue
        wins = [r["_net"] for r in sub if r["_net"] > 0]
        losses = [r["_net"] for r in sub if r["_net"] <= 0]
        aw, al = (sum(wins) / len(wins) if wins else None), (sum(losses) / len(losses) if losses else None)
        out.append({"strategy": name, **_line(sub), "avg_win": round(aw, 2) if aw is not None else None, "avg_loss": round(al, 2) if al is not None else None,
                    "reward_risk": (aw / -al) if aw and al else None, "breakeven_win_rate": (-al / (aw - al)) if aw and al else None, "max_qty": max(r["qty"] for r in sub)})
    return out


def risk_reward(st, rows, capital=CAPITAL):
    """The planned ratio (from the stop rule), what the journal actually gave, and the Saturday worst case at this size."""
    wl = [r["_wing_loss"] for r in rows if r["_wing_loss"] is not None]
    return {"planned": "1 : 1", "stop_multiple": STOP_MULTIPLE, "realised": st["reward_risk"], "win_rate": st["win_rate"], "breakeven_win_rate": st["breakeven_win_rate"],
            "avg_win": st["avg_win"], "avg_loss": st["avg_loss"],
            "saturday_wing_loss": round(median(wl), 2) if wl else None, "saturday_wing_loss_pct": (median(wl) / capital) if wl and capital else None,
            "saturday_wing_loss_max": round(max(wl), 2) if wl else None}


def overview():
    """Priced once per process: the history file never changes while the server runs."""
    if "overview" not in _CACHE:
        h = history()
        rows = journal()
        st = stats(rows)
        _CACHE["overview"] = {
            "name": NAME, "size_label": f"${CAPITAL:,.0f} · {LEVERAGE:g}x · fixed capital", "capital": CAPITAL, "leverage": LEVERAGE, "from": h.get("from"), "to": h.get("to"),
            "first_day": rows[0]["day"] if rows else None, "last_day": max(r["day"] for r in rows) if rows else None, "counts": h.get("counts") or {},
            "stats": st, "risk_reward": risk_reward(st, rows), "yearly": yearly(rows), "by_strategy": by_strategy(rows),
            "trades": [{k: v for k, v in r.items() if not k.startswith("_")} for r in rows], "rules": RULES, "paper_only": True}
    return _CACHE["overview"]
