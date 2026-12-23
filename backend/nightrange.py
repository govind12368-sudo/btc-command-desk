"""Night Strangle on Range nights: paper trading of the Market Plan's 23:30 strangle on the nights the Plan never takes it, when
BTC's 30-day move is between -5% and +5% (a Range market). Owner, 18 Dec 2026, from the study "A fourth strategy - candidates".

Rules (the Plan's own rule code, imported from mtplan.py; nothing there is changed):
  23:29 IST the evening before an expiry (Sunday to Friday expiries, never Saturday): BTC's 30-day change must be in [-5%, +5%].
  23:30: sell the put nearest 4% below the BTC futures price and the call nearest 4% above, next day's 17:30 IST expiry, at the mark less
  max($0.10, 1%); buy the insurance wing for each leg (nearest strike 1/2/3/5% further out costing at most 10% of the premium, lots cut to fit);
  buy the pair back when its marks fall to 50% of the credit (checked on each completed 15-minute candle), otherwise at 16:45 IST. No stop.
  One trade at a time. Sized at the capital and leverage below: floor(capital x leverage / 2 / BTC / 0.001) x 0.001 BTC per leg.

Paper only: no keys, no orders; reads Delta Exchange India's public API. The backtest (nightrange_history.json) is the Plan's replay code
run on every eligible night and kept to Range nights: 207 trades, 4 Mar 2024 - 17 Dec 2026."""
import asyncio
import json
import logging
import math
import os
from datetime import date, datetime, timedelta

from core import db, iso, now_utc
import mtplan as mp
from mtplan import (IST, STEP, LOT, SIGNAL_AHEAD, YEAR_S, expiry_ts, entry_ts, close_ts, trades_on, market, chg30, entry_mark, choose, candidates, size,
                    run, slip, wing_strikes, wing_cost, pick_wing, wing_lots, wing_text, premium_sign, opt_name, _exp_label, _ist, _r, _btc_1m, _products, _marks, _quotes)

log = logging.getLogger("nightrange")
NAME = "Night Strangle on Range nights · insurance wing · paper"
COLL, EVENTS, STATE = "nightrange_trades", "nightrange_events", "nightrange_state"
DEFAULTS = {"enabled": True, "capital": 15000.0, "leverage": 10.0}
FIRST_DAY = date(2026, 12, 20)                 # first expiry traded (Sunday): its check is Saturday 19 Dec 23:29 IST
SLOT = "down"                                  # the Plan's slot whose rule code this strategy runs (23:30, 4% strangle)
TAKE = 0.5                                     # Night Strangle keeps the 50% target (owner, 19 Dec 2026: the Plan moved to 80%; the Range-night study
                                               # found the early 50% target is what keeps the few big Range-night moves small)
MARKET = "Range"
LABEL = "Range night: BTC strangle 4% (put 4% below + call 4% above)"
TICK = 30
RETIRED = True                                 # owner, 23 Dec 2026: Night Strangle is off the site (the One Trade Plan sells this strangle itself). Its paper
                                               # bot opens no new trade; a trade that was open is carried to its exit and recorded. Its alerts went through
                                               # mtplan.alert, which is silent while the Market Plan is retired. False brings the bot back.
BACKTEST = {"period": "Delta India 4 Mar 2024 - 17 Dec 2026, Range nights only", "capital": 15000, "leverage": 10, "stop": "no stop, insurance wing",
            "trades": 207, "per_month": 6.7, "win_rate": 0.995, "net_fixed": 5030, "net_compounded": 5964, "max_dd_pct": 0.002, "worst_trade": -34, "losing_months": 0,
            "note": "The same trade on Up nights nets $628 with a worst trade of -$2,063; on Down nights it is the Plan's own slot. The clean record is the absence of a 4% "
                    "overnight move on a Range night in 34 months, not proof it cannot happen: one such night costs about $1,800 at $15,000 x 10x."}
RULES = [
    "Every evening except Friday, at 23:29 IST: BTC's change over the last 30 days must be between -5% and +5% (a Range market). Otherwise no trade.",
    "23:30 IST: sell the BTC put nearest 4% below the futures price and the call nearest 4% above, for the next day's 17:30 IST expiry, at the mark less $0.10 or 1%.",
    "For each sold option buy the insurance wing: the nearest listed strike 1/2/3/5% further out costing at most 10% of that leg's premium, in full lots; if none is that cheap, the nearest one with its lots cut to fit 10%.",
    "On each completed 15-minute candle: if the pair's marks have fallen to 50% of the credit, buy both legs back and sell the wings. Otherwise buy back at 16:45 IST.",
    "No stop-loss: the wing is the cap. No adding, no rolling, no second entry; one trade at a time. Never a Saturday expiry (that night belongs to the Saturday Fly).",
    "Size: floor(capital x leverage / 2 / BTC price / 0.001) x 0.001 BTC per leg, the same on both legs. Delta's margin for the strangle alongside the Plan's Range put (open 12:30-16:45 on the same days) is yours to check.",
]
PLAYBOOK = [
    {"when": "23:25 IST, Sat-Thu", "do": "Open the ticket. If it says Range (BTC within +/-5% over 30 days) prepare the two SELL orders and the wing(s) it lists.", "dont": "Trade an Up or Down night with these strikes: Up nights lose on rallies, Down nights are the Plan's trade."},
    {"when": "23:30 IST", "do": "Sell both legs at the mark (accept 1% worse), then buy the wing(s). Note the credit; your target is half of it.", "dont": "Chase a fill after 23:45, sell closer strikes for more premium, or skip the wing."},
    {"when": "Overnight to 16:45", "do": "Nothing. The bot checks the target every 15 minutes; most nights it is hit before 09:00.", "dont": "Add a stop on the option price (the backtest shows it loses more than it saves), or roll a leg that is under pressure."},
    {"when": "16:45 IST", "do": "If the target has not come, buy both legs back and sell the wings. Done for the day.", "dont": "Hold to settlement, or carry the position into the next night."},
]


# ---------------------------------------------------------------- settings and events (own collections)
async def settings():
    s = await db[STATE].find_one({"_id": "settings"}) or {}
    out = {k: s.get(k, v) for k, v in DEFAULTS.items()}
    if RETIRED:
        out["enabled"] = False                    # nothing new is opened: slot_step and the signal read this switch
    return out


async def save_settings(patch, who):
    clean = {}
    for k, v in (patch or {}).items():
        if k == "enabled":
            clean[k] = bool(v)
        elif k in ("capital", "leverage"):
            try:
                x = float(v)
            except (TypeError, ValueError):
                raise ValueError(f"{k} must be a number")
            if not math.isfinite(x) or x <= 0 or (k == "leverage" and x > 50) or (k == "capital" and x > 10_000_000):
                raise ValueError("Capital must be above 0 and leverage between 0 and 50")
            clean[k] = x
    if not clean:
        raise ValueError("Nothing to change")
    await db[STATE].update_one({"_id": "settings"}, {"$set": clean}, upsert=True)
    await event("Settings changed by " + who + ": " + ", ".join(f"{k} = {v:g}" if not isinstance(v, bool) else f"{k} = {'on' if v else 'off'}" for k, v in clean.items()), "info")


async def event(text, level="info", day=None):
    await db[EVENTS].insert_one({"at": iso(now_utc()), "text": text, "level": level, "day": day.isoformat() if day else None})


def busy(docs, te):
    return mp.busy(docs, te)


def sign_of(mt, legs, prems, spot, t_years, when):
    """The premium sign as the Plan computes it (IV and band), but this strategy's own colour: in its backtest the Rich band made the money
    (158 trades, $4,839 of $5,030) and no band lost, so the sign is information only, never red."""
    sg = premium_sign(mt, legs, prems, spot, t_years, when)
    if sg:
        sg = {**sg, "color": "green"}
    return sg


def entry_sign(d):
    r = d.get("rule") or {}
    day = date.fromisoformat(d["expiry"])
    return sign_of(d.get("market"), [(l[1], l[2]) for l in d["legs"]], r.get("marks") or [], d.get("spot"), (expiry_ts(day) - entry_ts(day, SLOT)) / YEAR_S, "entry")


# ---------------------------------------------------------------- the paper engine: the Plan's slot_step with the Range check
async def slot_step(day, now_ts, docs, cfg):
    key = f"{day.isoformat()}-{SLOT}"
    doc = next((d for d in docs if d["_id"] == key), None) or {"_id": key, "expiry": day.isoformat(), "slot": SLOT}
    if doc.get("status") in ("closed", "skipped", "no trade"):
        return doc
    te = entry_ts(day, SLOT)
    if now_ts < te + 60:
        return doc
    if "legs" not in doc:
        if not cfg["enabled"]:
            return doc
        if busy([d for d in docs if d["_id"] != key], te):
            doc.update(status="no trade", why="the previous night's trade was still open (one trade at a time)", checked=iso(now_utc()))
            await db[COLL].replace_one({"_id": key}, doc, upsert=True)
            return doc
        c1 = await _btc_1m(te)
        chg, p1, p0 = chg30(c1, te)
        mt = market(chg)
        if mt is None:
            if now_ts > te + 6 * 3600:
                doc.update(status="skipped", why="no BTC price for the market-type check")
                await db[COLL].replace_one({"_id": key}, doc, upsert=True)
            return doc
        doc.update(market=mt, chg30=chg, btc_now=p1, btc_30d=p0)
        if mt != MARKET:
            doc.update(status="no trade", why=f"{mt} market (BTC {chg:+.1%} over 30 days): this strategy trades only in a {MARKET} market", checked=iso(now_utc()))
            await db[COLL].replace_one({"_id": key}, doc, upsert=True)
            return doc
        prods = await _products(day, now_ts)
        cand = candidates(prods, p1, te, SLOT)
        marks = await _marks(sorted(cand), te - 2 * STEP, te)
        legs = choose(prods, p1, te, SLOT, marks)
        if not legs:
            doc.update(status="skipped", why="no listed strike near 4% away at the entry", spot=p1)
            await db[COLL].replace_one({"_id": key}, doc, upsert=True)
            await event(f"{day.isoformat()}: skipped, no listed strike near 4% away", "warn", day)
            return doc
        qty = size(cfg["capital"], cfg["leverage"], p1, len(legs))
        m0 = [entry_mark(marks.get(s_) or {}, te) for s_, _, _ in legs]
        doc["sign"] = sign_of(mt, [(k, t) for _, k, t in legs], m0, p1, (expiry_ts(day) - te) / YEAR_S, "entry")
        wopts = {i: wing_strikes(prods, k_, t_, te) for i, (_, k_, t_) in enumerate(legs)}
        wsyms = sorted({s_ for o in wopts.values() for _, s_, _ in o})
        wmarks = await _marks(wsyms, te - 2 * STEP, te) if wsyms else {}
        wings, wnotes = [], []
        for i, (_, k_, t_) in enumerate(legs):
            opts = [(w_, s_, kk, wing_cost(entry_mark(wmarks.get(s_) or {}, te), p1, prods.get(s_), day)) for w_, s_, kk in wopts[i]]
            pk = pick_wing(opts, m0[i] - slip(m0[i]) if m0[i] else 0)
            wq = wing_lots(qty, pk["share"]) if pk else 0.0
            if pk and wq > 0:
                wings.append({"leg": i, "sym": pk["sym"], "k": pk["k"], "type": t_, "qty": wq, "share": pk["share"], "cost_pct": pk["cost_pct"], "cut": pk["cut"],
                              "taker": prods[pk["sym"]].get("taker"), "cap": prods[pk["sym"]].get("cap")})
            wnotes.append(wing_text(pk, t_) if pk and wq > 0 else "no wing: none listed with a price")
        doc.update(spot=p1, legs=[[s, k, t, prods[s].get("taker"), prods[s].get("cap")] for s, k, t in legs], qty=qty, settings=cfg, wings=wings, wing_notes=wnotes,
                   seen_live=now_ts < te + 600, created=iso(now_utc()))
        if doc["seen_live"]:
            try:
                doc["market_entry"] = await _quotes(day, [s for s, _, _ in legs])
            except Exception as e:
                doc["market_entry"] = None
                log.warning("nightrange quotes at entry: %s", e)
    legs = [(l[0], l[1], l[2]) for l in doc["legs"]]
    prods = {l[0]: {"k": l[1], "type": l[2], "taker": l[3], "cap": l[4]} for l in doc["legs"]}
    wings = doc.get("wings") or []
    series = await _marks([s for s, _, _ in legs] + [w["sym"] for w in wings], te - 2 * STEP, min(close_ts(day), now_ts))
    r = run(day, SLOT, legs, doc["spot"], series, prods, now_ts, doc.get("qty"), wings, take=TAKE)
    if r["status"] == "waiting":
        if now_ts > te + 3 * 3600:
            doc.update(status="skipped", why="no mark price at the entry")
            await db[COLL].replace_one({"_id": key}, doc, upsert=True)
        return doc
    was = doc.get("status")
    doc.update(status=r["status"], rule=r, checked=iso(now_utc()))
    if r["status"] == "skipped":
        doc["why"] = r["why"]
    if r["status"] == "closed" and doc.get("seen_live") and "market_exit" not in doc and now_ts <= r["exit_ts"] + 600:
        try:
            doc["market_exit"] = await _quotes(day, [s for s, _, _ in legs])
        except Exception:
            doc["market_exit"] = None
    await db[COLL].replace_one({"_id": key}, doc, upsert=True)
    strikes = " / ".join(f"{k:,.0f} {t}" for _, k, t in legs)
    if was is None and r["status"] in ("open", "closed"):
        live = "" if doc.get("seen_live") else " (rebuilt from Delta's history: the bot was not running at the entry)"
        await event(f"{day.isoformat()}: paper trade opened. Sold {strikes}, {doc['qty']:.3f} BTC per leg, credit ${r.get('credit_usd', 0):,.2f}{live}", "info", day)
        if doc.get("seen_live"):
            await mp.alert(f"nightrange-entry-{key}", f"Night Strangle: SELL {strikes} (paper)", [
                ("Market type", f"{doc['market']} (BTC {doc['chg30']:+.1%} over 30 days)"), ("Trade", LABEL), ("Sold", strikes + f" · expiry {_ist(expiry_ts(day), '%a %-d %b')} 17:30 IST"),
                ("Size", f"{doc['qty']:.3f} BTC per leg (${cfg['capital']:,.0f} x {cfg['leverage']:g}x)"), ("Credit", f"${r.get('credit_usd', 0):,.2f} at mark less 1%"),
                *[(f"Insurance wing {i + 1}", f"{n_} · {w['qty']:.3f} BTC" if (w := next((x for x in doc.get('wings') or [] if x['leg'] == i), None)) else n_) for i, n_ in enumerate(doc.get("wing_notes") or [])],
                ("Wing cost", f"${r.get('wing_cost_usd', 0):,.2f}"), ("Exit", "buy back when worth 50% of the credit, else at 16:45 IST")])
    if r["status"] == "closed" and was != "closed":
        await event(f"{day.isoformat()}: closed ({r['exit']}). Net ${r.get('net', 0):+,.2f}", "good" if r.get("net", 0) > 0 else "warn", day)
        if doc.get("seen_live") and now_ts <= r["exit_ts"] + 1800:
            await mp.alert(f"nightrange-exit-{key}", f"Night Strangle closed: {r['exit']} {'+' if r.get('net', 0) >= 0 else '-'}${abs(r.get('net', 0)):,.2f}", [
                ("Trade", LABEL), ("Sold", strikes), ("Exit", f"{r['exit']} at {_ist(r['exit_ts'])} IST"), ("Gross", f"${r.get('gross', 0):+,.2f}"),
                ("Wings", f"paid ${r.get('wing_cost_usd', 0):,.2f}, sold back ${r.get('wing_value_usd', 0):,.2f}" if doc.get("wings") else "none"),
                ("Costs (slippage + fees)", f"${r.get('costs', 0):,.2f}"), ("Net", f"${r.get('net', 0):+,.2f}")])
    return doc


async def preview(day, now_ts, docs, cfg):
    """Five minutes before the entry: if the market is Range now, mail the strikes (once)."""
    te = entry_ts(day, SLOT)
    if not (te - SIGNAL_AHEAD <= now_ts < te) or not cfg["enabled"] or not trades_on(day, SLOT) or day < FIRST_DAY:
        return None
    key = f"nightrange-signal-{day.isoformat()}"
    if busy(docs, te) or await db.alerts_log.find_one({"_id": key}, {"_id": 1}):
        return None
    c1 = await _btc_1m(int(now_ts) // 60 * 60)
    chg, p1, _ = chg30(c1, int(now_ts) // 60 * 60)
    if market(chg) != MARKET:
        return None
    sig = await mp.signal_legs(day, SLOT, p1, cfg, take=TAKE, hold=False)
    strikes = " + ".join(f"{l['type'].lower()} {l['strike']:,.0f}" for l in sig["legs"] if l["side"] == "SELL") or "put 4% below + call 4% above"
    lines = [("Market type now", f"Range (BTC {chg:+.1%} over 30 days)"), ("Entry", f"{_ist(te)} IST")]
    for l in sig["legs"]:
        if l["side"] == "SELL":
            lines.append((f"SELL BTC {l['type']} {l['expiry']}", f"strike {l['strike']:,.0f} · premium about ${l['premium']:,.1f} (bid) · {l['lots']:,} lots · target {l['target']}"))
        else:
            lines.append((f"BUY wing BTC {l['type']} {l['expiry']}", f"strike {l['strike']:,.0f} · about ${l['premium']:,.1f} (ask) · {l['lots']:,} lots ({l['share']:.0%} of the sold lots) · {l['note']}"))
    lines += [("Target", sig["target_text"]), ("Exit", sig["exit_text"])]
    res = await mp.alert(key, f"SIGNAL {_ist(te, '%H:%M')} IST: Range night, sell BTC {strikes}", lines)
    if res:
        await event(f"Signal: Range night, sell BTC {strikes}", "info", day)
    return res


def days_now(now):
    n = now.astimezone(IST).date()
    return [n, n + timedelta(days=1)]


async def step(now=None):
    now = now or datetime.now(IST)
    now_ts = now.timestamp()
    cfg = await settings()
    out = []
    for day in days_now(now):
        if day < FIRST_DAY or day.weekday() == 5 or not trades_on(day, SLOT):
            continue
        docs = [d async for d in db[COLL].find({"expiry": day.isoformat()})]
        try:
            await preview(day, now_ts, docs, cfg)
        except Exception:
            log.exception("nightrange preview failed")
        doc = await slot_step(day, now_ts, docs, cfg)
        out.append(doc)
    return out


async def loop():
    await asyncio.sleep(55)
    while True:
        try:
            await step()
        except Exception:
            log.exception("nightrange step failed")
        await asyncio.sleep(TICK)


# ---------------------------------------------------------------- the page
def _view(d):
    v = mp._view(d)
    v["label"] = LABEL
    if d.get("legs"):
        try:
            v["sign"] = entry_sign(d)
        except Exception:
            v["sign"] = None
    return v


_BT = {"at": 0, "v": None}


def backtest_data(path=None):
    """The backtest (nightrange_history.json: the Plan's replay code on every eligible night, kept to Range nights), per 1 BTC per leg,
    in the same shape as the Plan's, so the page sizes it at any capital and leverage. Cached; re-read when the file changes."""
    path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), "nightrange_history.json")
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return None
    if _BT["v"] is None or _BT["at"] != mt:
        with open(path) as f:
            h = json.load(f)
        rows = []
        for t in h.get("trades", []):
            rows.append({"day": t["day"], "slot": t["slot"], "market": t.get("market"), "chg30": t.get("chg30"), "spot": t.get("spot"), "nlegs": len(t["legs"]),
                         "entry_ist": t.get("entry_ist"), "exit": t.get("exit"), "exit_ist": t.get("exit_ist"), "strikes": [l[1] for l in t["legs"]],
                         "marks": [l[3] for l in t["legs"]], "exits": [l[5] for l in t["legs"]], "credit": t.get("credit"), "fees": round(t.get("fees_in", 0) + t.get("fees_out", 0), 4),
                         "wings": [{"strike": w[1], "type": w[2], "share": w[3], "mark": w[4], "exit": w[5]} for w in t.get("wings", [])], "wing_cost": t.get("wing_cost"), "wing_value": t.get("wing_value"),
                         "gross_btc": t.get("gross_btc"), "costs_btc": t.get("costs_btc"), "net_btc": t.get("net_btc"), "sign": {**t["sign"], "color": "green"} if t.get("sign") else None})
        days = h.get("days", [])
        _BT["v"] = {"about": h.get("about"), "from": h.get("from"), "to": h.get("to"), "trades": rows, "no_trade": sum(1 for d in days if d.get("status") == "no trade"),
                    "skipped": [{"day": d["day"], "slot": d["slot"], "why": d.get("why")} for d in days if d.get("status") in ("skipped", "error")]}
        _BT["at"] = mt
    return _BT["v"]


def next_slots(now, n=4):
    out = []
    d0 = now.astimezone(IST).date()
    for k in range(0, 9):
        day = d0 + timedelta(days=k)
        if day.weekday() == 5 or day < FIRST_DAY or not trades_on(day, SLOT):
            continue
        te = entry_ts(day, SLOT)
        if te > now.timestamp():
            out.append((day, SLOT, te))
    return out[:n]


def _target_text(sold_px):
    if sold_px:
        return f"Buy back both sold legs when together they cost ${0.5 * sum(sold_px):,.1f} or less (50% of the premium)"
    return "Buy back both sold legs when together they cost 50% of the premium or less"


async def ticket(now, cfg, docs, nxt):
    now_ts = now.timestamp()
    mn = await mp.market_now() or {}
    od = next((d for d in docs if d.get("status") == "open"), None)
    exit_text = "If the target is not hit, buy back both sold legs at 16:45 IST and sell the wing(s) at the same time"
    stop_text = "None. The insurance wing limits a crash"
    if od:
        r, day = od["rule"], date.fromisoformat(od["expiry"])
        q = od.get("qty") or 0.0
        lines = [{"side": "SELL", "name": opt_name(day, l[1], l[2]), "symbol": l[0], "price": _r(r["fills"][i]), "now": _r((r.get("last_marks") or r["marks"])[i]), "lots": int(round(q / LOT)), "btc": q,
                  "amount": round(r["fills"][i] * q, 2), "share": None} for i, l in enumerate(od["legs"])]
        for j, w in enumerate(od.get("wings") or []):
            wm = (r.get("wing_marks") or [None] * 9)[j]
            paid = wm + slip(wm) if wm else None
            lines.append({"side": "BUY", "name": opt_name(day, w["k"], w["type"]), "symbol": w["sym"], "price": _r(paid), "now": _r((r.get("wing_now") or [None] * 9)[j]), "lots": int(round(w["qty"] / LOT)),
                          "btc": w["qty"], "amount": round(-(paid or 0) * w["qty"], 2), "share": round(w["qty"] / q, 3) if q else None})
        te = entry_ts(day, SLOT)
        return {"state": "open", "slot": SLOT, "label": LABEL, "needs": MARKET, "market_now": mn.get("market"), "chg30": od.get("chg30"), "btc": mn.get("btc"),
                "entry_ist": _ist(te), "expiry_label": f"{_ist(expiry_ts(day), '%a %-d %b')} 17:30 IST", "close_ist": _ist(close_ts(day)), "seconds_to_close": round(close_ts(day) - now_ts),
                "lines": lines, "credit_usd": r.get("credit_usd"), "wing_cost_usd": r.get("wing_cost_usd"), "pnl_now": r.get("pnl_now"), "pnl_now_btc": _r(r.get("pnl_now_btc"), 4), "qty": q, "nlegs": len(od["legs"]),
                "size_price": od.get("spot"),
                "target_text": (f"Buy back both sold legs when together they cost ${r['take_at']:,.1f} per BTC or less (now ${r.get('cost_now', 0):,.1f})" if r.get("take_at") else _target_text([])),
                "exit_text": exit_text, "stop_text": stop_text, "sign": entry_sign(od)}
    if not nxt:
        return {"state": "none"}
    day, slot, te = nxt[0]
    secs = te - now_ts
    matches = mn.get("market") == MARKET
    state = "signal" if (matches and te - SIGNAL_AHEAD <= now_ts < te + 300 and cfg["enabled"]) else "next"
    lines, sign, tgt = [], None, _target_text([])
    price = mn.get("btc")
    if price and secs <= 26 * 3600:
        try:
            sig = await mp.signal_legs(day, SLOT, price, cfg, take=TAKE, hold=False)
            for l in sig["legs"]:
                amt = (l["premium"] or 0) * l["btc"] * (1 if l["side"] == "SELL" else -1)
                lines.append({"side": l["side"], "name": opt_name(day, l["strike"], l["type"]), "symbol": l["symbol"], "price": l["premium"], "mark": l["mark"], "bid": l.get("bid"), "ask": l.get("ask"),
                              "lots": l["lots"], "btc": l["btc"], "amount": round(amt, 2), "share": l.get("share"), "note": l.get("note")})
            sold = [l for l in sig["legs"] if l["side"] == "SELL"]
            if sold:
                sign = sign_of(MARKET, [(l["strike"], l["type"][0]) for l in sold], [l["mark"] for l in sold], price, (expiry_ts(day) - now_ts) / YEAR_S, "now")
            tgt = _target_text([l["premium"] for l in sold])
        except Exception as e:
            log.warning("nightrange ticket: %s", e)
    note = ("Strikes follow BTC live" + (" · FINAL strikes (BTC one minute before the entry)" if now_ts >= te - 60 else f" · final at {_ist(te - 60, '%H:%M')} IST")) if state == "signal" else (
        f"The signal opens at {_ist(te - SIGNAL_AHEAD, '%H:%M')} IST if the market is still Range. Prices now are a preview: they move until then." if matches else
        f"This strategy trades only in a Range market (BTC within 5% of where it was 30 days ago); the market is {mn.get('market') or '—'} now, so no trade is expected unless it changes by {_ist(te - 60, '%H:%M')} IST.")
    return {"state": state, "slot": SLOT, "label": LABEL, "needs": MARKET, "market_now": mn.get("market"), "chg30": mn.get("chg30"), "btc": price, "matches": matches,
            "entry_ist": _ist(te), "signal_ist": _ist(te - SIGNAL_AHEAD, "%H:%M"), "final_ist": _ist(te - 60, "%H:%M"), "seconds_left": round(secs), "final": now_ts >= te - 60,
            "expiry_label": f"{_ist(expiry_ts(day), '%a %-d %b')} 17:30 IST", "lines": lines, "nlegs": 2, "size_price": price,
            "target_text": tgt, "exit_text": exit_text, "stop_text": stop_text, "sign": sign, "note": note}


def bands_table():
    rows = [{"market": "Range", "band": b, "iv": iv, "color": "green", "trades": n_, "win": w, "net": net, "worst": worst, "losses": l}
            for b, iv, n_, w, net, worst, l in (("Cheap", "below 30.3%", 6, 1.0, 9, 0, 0), ("Middle", "30.3% to 39.0%", 43, 1.0, 181, 0, 0), ("Rich", "above 39.0%", 158, 0.994, 4839, -34, 1))]
    return {"rows": rows, "size": "Delta India 4 Mar 2024 - 17 Dec 2026, $15,000 at 10x, same size every trade, with the insurance wing",
            "red_when": {"Up": "never (this strategy does not trade Up nights)", "Range": "never: no band lost in the backtest", "Down": "never (the Plan's slot)"}}


async def dashboard(light=False):
    now = datetime.now(IST)
    cfg = await settings()
    docs = [d async for d in db[COLL].find({}).sort("_id", -1).limit(1500)]
    today = [d for d in docs if d.get("expiry") in {x.isoformat() for x in days_now(now)}]
    open_ = [_view(d) for d in docs if d.get("status") == "open"]
    closed = sorted([d for d in docs if d.get("status") == "closed"], key=lambda d: (d["rule"].get("exit_ts", 0)))
    journal, cum, cum_m = [], 0.0, 0.0
    for d in closed:
        v = _view(d)
        cum += v.get("net") or 0.0
        cum_m += v.get("market_net") or 0.0
        journal.append({k: v.get(k) for k in ("id", "expiry", "slot", "label", "market", "chg30", "spot", "qty", "credit", "exit", "exit_ist", "gross", "costs", "net", "market_net", "seen_live", "entry_ist", "sign",
                                               "wings", "wing_cost", "wing_value", "nlegs", "credit_per_btc", "gross_btc", "costs_btc", "net_btc", "market_net_btc", "wing_cost_btc", "wing_value_btc")}
                       | {"strikes": [l["strike"] for l in v["legs"]], "legs": [{k: l.get(k) for k in ("strike", "type", "fill", "exit")} for l in v["legs"]], "cumulative": round(cum, 2)})
    nets = [j["net"] for j in journal if j["net"] is not None]
    by = {}
    for j in journal:
        b = by.setdefault(j["market"] or "?", {"trades": 0, "net": 0.0, "wins": 0})
        b["trades"] += 1; b["net"] = round(b["net"] + (j["net"] or 0), 2); b["wins"] += int((j["net"] or 0) > 0)
    nxt = next_slots(now)
    events = [{k: e.get(k) for k in ("at", "text", "level")} async for e in db[EVENTS].find({}).sort("at", -1).limit(40)]
    return {"name": NAME, "paper_only": True, "retired": RETIRED, "settings": cfg, "now_ist": now.strftime("%a %-d %b %H:%M"), "market_now": await mp.market_now(), "action": None,
            "next": [{"expiry": d.isoformat(), "slot": s, "label": LABEL, "needs": MARKET, "entry_ist": _ist(te), "check_ist": _ist(te - 60, "%H:%M"),
                      "signal_ist": _ist(te - SIGNAL_AHEAD, "%H:%M"), "hours": round((te - now.timestamp()) / 3600, 2)} for d, s, te in nxt],
            "today": sorted([_view(d) for d in today], key=lambda v: v["expiry"]), "open": open_,
            "summary": {"trades": len(nets), "wins": sum(1 for x in nets if x > 0), "losses": sum(1 for x in nets if x <= 0), "net": round(sum(nets), 2),
                        "best": max(nets) if nets else None, "worst": min(nets) if nets else None, "market_net": round(cum_m, 2), "by_market": by},
            "journal": list(reversed(journal)), "events": events, "backtest": BACKTEST, "rules": RULES, "playbook": PLAYBOOK, "next_sign": None, "bands": bands_table(),
            "ticket": None if light else await ticket(now, cfg, docs, nxt)}
