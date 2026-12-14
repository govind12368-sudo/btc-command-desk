"""Three strategies together on one account (owner, 14 Dec 2026): Option Picks (17:00 IST, no Saturday), the Market-Type Plan
(its slot each day; its rules never take a Saturday expiry) and Saturday SL 2x (Friday 21:30 -> Saturday 17:30), in time order.

A backtest journal only: no paper or live orders, no keys, nothing here trades. Every trade is stored per 1 BTC per leg from the
three strategies' own history files (optpicks_history.json, mtplan_history.json, satfly_history.json) and sized in the browser
from the capital and leverage the admin chooses (fixed and compounded), the same arithmetic as the owner's workbook
"Three strategies together on 5000 USD.xlsx" of 14 Dec 2026.

Light on the server on purpose: the rows are built once per process from the files, nothing reads the database or calls Delta.
The window is the dates all three histories share, so the strategies are compared on the same days.
No two trades are ever open at the same time (checked when the rows are built), so the whole balance serves every trade.
"""
import json
import logging
import os
from datetime import date

log = logging.getLogger("combined3")
HERE = os.path.dirname(os.path.abspath(__file__))
NAME = "Three strategies together"
STRATS = ("Option Picks", "Market-Type Plan", "Saturday SL 2x")
DEFAULTS = {"capital": 5000.0, "lev_op": 25.0, "lev_mtp": 10.0, "lev_sat": 10.0, "sat_split": 1, "comp_cap": 50000.0}
SLOT = {"up": "Up · put 2% below (10:30)", "range": "Range · put 1% below (12:30)", "down": "Down · strangle 4% (23:30 the evening before)"}
_CACHE = {}

RULES = [
    {"label": "One account", "text": "One balance for all three. No two trades are ever open at the same time, so each trade is sized from the whole balance: "
                                     "fixed = from the starting capital every time; compounded = from the balance after the previous trade, but on no more than the cap (Delta's option books cannot fill very large orders at the mark)."},
    {"label": "Option Picks", "text": "17:00 IST every day except Saturday: sell the ATM put and the ATM call for the 17:30 expiry (fills at mark − max($0.10, 1%)). Each leg is bought back when its 1-minute mark high reaches 2× its sell price; "
                                      "the rest settles at 17:30. No trade when the ATM put is under $20. Size per leg = half the capital × leverage ÷ BTC futures price, rounded down to 0.001 BTC."},
    {"label": "Market-Type Plan", "text": "Market type from BTC's 30-day change (±5%). Up: sell a put 2% below at 10:30. Range: put 1% below at 12:30 (Monday–Friday). Down: strangle 4% below / above at 23:30 the evening before, "
                                          "target 50% of the credit on 15-minute checks. Everything else is bought back at 16:45 on the expiry day; the insurance wing is bought with every trade. One trade at a time; never a Saturday expiry "
                                          "(so nothing runs on Friday night or Saturday). Size = capital × leverage ÷ sold legs ÷ BTC price."},
    {"label": "Saturday SL 2x", "text": "Friday 21:30 IST: sell the put and the call at the strike nearest the BTC index, buy the put nearest 5% below and the call nearest 5% above (expiry Saturday 17:30). On every 5-minute mark, when the four legs "
                                        "cost 2× the credit to close, all four are closed; otherwise settled at 17:30. Size = capital × leverage ÷ money split ÷ BTC index (split 1 = the site's backtest rule; 2 = about Delta's margin rule)."},
    {"label": "Why the skips", "text": "Option Picks is skipped on Saturday because the Saturday trade is open until that same 17:30 expiry. The plan's own rules already have no Saturday expiry, so its Friday 23:30 slot and the Saturday 10:30 / 12:30 slots never fire."},
    {"label": "Costs", "text": "Delta taker fees with 18% GST on every leg in and out (rates by date), settlement fees on options expiring in the money, the paper slippage each page uses, and the Market-Type Plan's wing cost."},
    {"label": "What it is", "text": "A backtest on Delta Exchange India history, not live trading. No order has been placed with this combination."},
]

UP = "Sell put 2% below BTC (expiry 17:30 today) if Up market; buy the wing"
RG = "Sell put 1% below BTC (expiry 17:30 today) if Range market; buy the wing"
EX = "Buy back the sold option(s), sell the wing (unless the Down strangle already took its 50% target)"
OP = "Sell the ATM put + call at 17:00 for the 17:30 expiry; each leg stopped at 2× its sell price"
DN = "Sell strangle 4% below / above (expiry 17:30 tomorrow) if Down market; target 50% of the credit, else out at 16:45 tomorrow"
CYCLE = {"columns": ["Day", "10:30 · Plan Up slot", "12:30 · Plan Range slot", "16:45 · Plan exit", "17:00–17:30 · Option Picks", "21:30 · Saturday SL 2x", "23:30 · Plan Down slot"],
         "rows": [["Monday", UP, RG, EX, OP, "—", DN], ["Tuesday", UP, RG, EX, OP, "—", DN], ["Wednesday", UP, RG, EX, OP, "—", DN], ["Thursday", UP, RG, EX, OP, "—", DN],
                  ["Friday", UP, RG, EX, OP, "SELL ATM put + call, BUY wings 5% below / above (expiry Saturday 17:30); one combined stop at 2× the credit", "SKIPPED: the Saturday trade is open (the plan has no Saturday expiry)"],
                  ["Saturday", "SKIPPED (Saturday trade open)", "SKIPPED (Saturday trade open)", "—", "SKIPPED: the Saturday trade settles at 17:30", "Settles at 17:30 (or stopped earlier)", DN + " (expiry Sunday)"],
                  ["Sunday", UP, "no Range slot on Sunday (the plan's rule)", EX, OP, "—", DN]],
         "note": "Only one plan slot fires on a given expiry day: the one whose market type matches. Times are IST."}


def _load(name):
    with open(os.path.join(HERE, name)) as f:
        return json.load(f)


def build_rows():
    """Every trade of the three strategies in the shared window, per 1 BTC per leg, in time order."""
    import optpicks as op
    opt, mtp, sat = _load("optpicks_history.json"), _load("mtplan_history.json"), _load("satfly_history.json")
    mtp_days = [t["day"] for t in mtp["trades"]]
    d0 = max(opt.get("from") or "2024-01-01", min(mtp_days), sat.get("from") or "2024-01-01")
    d1 = min(opt.get("to") or "2099-01-01", max(mtp_days), sat.get("to") or "2099-01-01")
    rows, dropped = [], {"op_saturday": 0, "op_rule_skips": 0}
    for t in opt["trades"].get("SSTR", []):
        if not (d0 <= t["day"] <= d1):
            continue
        if t.get("skip"):
            dropped["op_rule_skips"] += 1
            continue
        wd = date.fromisoformat(t["day"]).strftime("%A")
        if wd == "Saturday":
            dropped["op_saturday"] += 1
            continue
        p = op.price(t, {"put_capital": t["price"], "put_leverage": 1, "call_capital": t["price"], "call_leverage": 1, "compound": 0})      # 1 BTC per leg
        rows.append({"s": "Option Picks", "entry": t["entry_ist"], "exit_ist": t["day"] + " 17:30", "day": t["day"], "wd": wd[:3],
                     "detail": f"ATM straddle {t['legs'][0]['k']:,.0f} · " + " / ".join(f"{l['type']} {l['fill']:.1f} → {l['exit']} {l['exit_price']:.1f}" for l in t["legs"]),
                     "price": t["price"], "nlegs": 2, "div": 2, "credit": round(sum(l["fill"] for l in t["legs"]), 4), "gross_btc": round(p["gross"], 4), "costs_btc": round(p["fees"], 4),
                     "net_btc": round(p["net"], 4), "exit": t["exit"]})
    for t in mtp["trades"]:
        if not (d0 <= t["day"] <= d1):
            continue
        wing = " + ".join(f"wing {w[1]:,.0f}{w[2]}" + (f" ({w[3]:.0%})" if w[3] < 0.999 else "") for w in t["wings"]) or "no wing"
        sign = t.get("sign") or {}
        rows.append({"s": "Market-Type Plan", "entry": t["entry_ist"], "exit_ist": t["exit_ist"], "day": t["day"], "wd": date.fromisoformat(t["day"]).strftime("%a"),
                     "detail": f"{SLOT[t['slot']]} · strikes " + " / ".join(f"{l[1]:,.0f}" for l in t["legs"]) + f" · {wing} · {t['exit']}" + (f" · sign {sign['color']}" if sign.get("ok") else ""),
                     "price": t["spot"], "nlegs": len(t["legs"]), "div": len(t["legs"]), "credit": round(t["credit"], 4), "gross_btc": round(t["gross_btc"], 4), "costs_btc": round(t["costs_btc"], 4),
                     "net_btc": round(t["net_btc"], 4), "exit": t["exit"], "market": t["market"], "sign": sign.get("color") if sign.get("ok") else None})
    for t in sat["trades"]:
        if not (d0 <= t["day"] <= d1):
            continue
        rows.append({"s": "Saturday SL 2x", "entry": t["entry_ist"], "exit_ist": t["exit_ist"], "day": t["day"], "wd": "Sat",
                     "detail": f"iron fly {t['body_put']:,.0f} · wings {t['wing_put']:,.0f} / {t['wing_call']:,.0f} · " + (f"stop {t['exit_ist'][11:]}" if t["exit"] == "Stop" else f"settled {t['settle']:,.0f}"),
                     "price": t["spot"], "nlegs": 2, "div": None, "credit": round(t["credit"], 4), "gross_btc": round(t["gross_btc"], 4), "costs_btc": round(t["fees_btc"], 4),
                     "net_btc": round(t["gross_btc"] - t["fees_btc"], 4), "exit": t["exit"]})
    rows.sort(key=lambda r: r["entry"])
    overlaps = [(a["s"], a["entry"], b["s"], b["entry"]) for a, b in zip(rows, rows[1:]) if b["entry"] < a["exit_ist"]]
    if overlaps:
        log.warning("combined3: %d overlapping trades, e.g. %s", len(overlaps), overlaps[:2])
    return {"from": d0, "to": d1, "rows": rows, "dropped": dropped, "overlaps": len(overlaps)}


def overview():
    """Built once per process: the history files never change while the server runs."""
    if "overview" not in _CACHE:
        try:
            b = build_rows()
        except Exception as e:                   # a missing file must not take the page down
            log.warning("combined3 not built: %s", e)
            b = {"from": None, "to": None, "rows": [], "dropped": {}, "overlaps": 0, "error": str(e)[:200]}
        _CACHE["overview"] = {"name": NAME, "paper_only": True, "defaults": DEFAULTS, "rules": RULES, "cycle": CYCLE,
                              "counts": {s: sum(1 for r in b["rows"] if r["s"] == s) for s in STRATS}, **b}
    return _CACHE["overview"]
