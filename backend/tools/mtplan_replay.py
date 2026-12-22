"""Replay the Market Plan from Delta's history with the bot's own code (mtplan.py), per 1 BTC per leg, and write mtplan_history.json.

Owner, 14 Dec 2026: the backtest card and journal on the site must come from the bot's code and re-size to any capital and leverage,
so every trade is stored per 1 BTC per leg (credit, exits, fees, wing cost and value, gross, net) and sized at display time.

  python tools/mtplan_replay.py [--from 2024-02-15] [--to YYYY-MM-DD]      (resumable: keeps mtplan_replay.partial.json)

Paper only: reads Delta's public API, places nothing."""
import asyncio, os, sys, json, time, argparse
from datetime import date, timedelta, datetime
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for k, v in dict(MONGO_URL="mongodb://127.0.0.1:1", DB_NAME="ci", JWT_SECRET="ci-only-secret-0123456789abcdefghijklmnopqrstuvwxyz", ADMIN_EMAIL="a@example.com", ADMIN_PASSWORD="x", FRONTEND_URL="http://x").items():
    os.environ.setdefault(k, v)
import mtplan as mp

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PART = os.path.join(HERE, "mtplan_replay.partial.json")
OUT = os.path.join(HERE, "mtplan_history.json")


async def replay_slot(day, slot):
    """One slot of one expiry, exactly as slot_step() would have traded it, per 1 BTC per leg. Returns a row (trade, no trade or skipped)."""
    te, tc = mp.entry_ts(day, slot), mp.close_ts(day)
    row = {"day": day.isoformat(), "slot": slot, "entry_ist": mp._ist(te, "%Y-%m-%d %H:%M")}
    for attempt in range(3):                                      # Delta sometimes answers a burst with an empty result: ask again
        c1 = await mp._btc_1m(te)
        chg, p1, p0 = mp.chg30(c1, te)
        mt = mp.market(chg)
        if mt is not None:
            break
        await asyncio.sleep(2 + 3 * attempt)
    if mt is None:
        return {**row, "status": "skipped", "why": "no BTC price for the market-type check"}
    row.update(market=mt, chg30=round(chg, 5), btc=p1, btc_30d=p0)
    if mt != mp.SLOTS[slot]["market"]:
        return {**row, "status": "no trade", "why": f"{mt} market: this slot trades only in a {mp.SLOTS[slot]['market']} market"}
    prods = await mp._products(day, tc + 1)                      # the expiry is past: Delta's expired list
    cand = mp.candidates(prods, p1, te, slot)
    marks = await mp._marks(sorted(cand), te - 2 * mp.STEP, te)
    legs = mp.choose(prods, p1, te, slot, marks)
    if not legs:
        return {**row, "status": "skipped", "why": "no listed strike near the rule's price at the entry", "spot": p1}
    m0 = [mp.entry_mark(marks.get(s) or {}, te) for s, _, _ in legs]
    sign = mp.premium_sign(mt, [(k, t) for _, k, t in legs], m0, p1, (mp.expiry_ts(day) - te) / mp.YEAR_S, "entry")
    wopts = {i: mp.wing_strikes(prods, k, t, te) for i, (_, k, t) in enumerate(legs)}
    wsyms = sorted({s for o in wopts.values() for _, s, _ in o})
    wmarks = await mp._marks(wsyms, te - 2 * mp.STEP, te) if wsyms else {}
    wings, wnotes = [], []
    for i, (_, k, t) in enumerate(legs):
        opts = [(w, s, kk, mp.wing_cost(mp.entry_mark(wmarks.get(s) or {}, te), p1, prods.get(s), day)) for w, s, kk in wopts[i]]
        pk = mp.pick_wing(opts, m0[i] - mp.slip(m0[i]) if m0[i] else 0)
        if pk and pk["share"] > 0:
            wings.append({"leg": i, "sym": pk["sym"], "k": pk["k"], "type": t, "share": pk["share"], "cost_pct": pk["cost_pct"], "cut": pk["cut"],
                          "taker": prods[pk["sym"]].get("taker"), "cap": prods[pk["sym"]].get("cap")})
        wnotes.append(mp.wing_text(pk, t) if pk and pk["share"] > 0 else "no wing: none listed with a price")
    lp = {s: prods[s] for s, _, _ in legs}
    series = await mp._marks([s for s, _, _ in legs] + [w["sym"] for w in wings], te - 2 * mp.STEP, tc)
    settle = next((x["settle"] for x in prods.values() if x.get("settle")), None)
    r = mp.run(day, slot, legs, p1, series, lp, mp.expiry_ts(day) + 1, None, wings, hold=mp.HOLD, settle=settle)
    if r["status"] != "closed":
        return {**row, "status": "skipped", "why": r.get("why") or r["status"], "spot": p1}
    return {**row, "status": "closed", "spot": p1, "exit": r["exit"], "exit_ist": mp._ist(r["exit_ts"], "%Y-%m-%d %H:%M"),
            "legs": [[s, k, t, round(m, 4), round(f, 4), round(x, 4), round(e, 4)] for (s, k, t), m, f, x, e in zip(legs, r["marks"], r["fills"], r["exit_marks"], r["exits"])],
            "wings": [[w["sym"], w["k"], w["type"], round(w["share"], 4), round(m or 0, 4), round(x or 0, 4), w["cost_pct"], w["cut"]] for w, m, x in zip(wings, r["wing_marks"], r["wing_exit"])],
            "wing_notes": wnotes, "credit": round(r["credit"], 4), "fees_in": round(r["fees_in"], 4), "fees_out": round(r["fees_out"], 4),
            "wing_cost": round(r["wing_cost"], 4), "wing_value": round(r["wing_value"], 4), "gross_btc": round(r["gross_btc"], 4), "costs_btc": round(r["costs_btc"], 4), "net_btc": round(r["net_btc"], 4),
            "sign": {k: sign.get(k) for k in ("ok", "iv", "band", "color", "premium")} if sign else None, "entry_ts": te, "exit_ts": r["exit_ts"], "take": mp.SLOTS[slot]["take"], "hold": mp.HOLD, "settle": r.get("settle")}


async def main(d0, d1, retry=False):
    done = json.load(open(PART)) if os.path.exists(PART) else {}
    if retry:                                                 # redo the rows that may have failed on a transient fetch problem
        redo = [k for k, v in done.items() if v.get("status") == "error" or (v.get("status") == "skipped" and "no BTC price" in (v.get("why") or ""))]
        for k in redo:
            del done[k]
        print(f"retrying {len(redo)} rows", flush=True)
    days = []
    d = d0
    while d <= d1:
        days.append(d); d += timedelta(days=1)
    todo = [(d, s) for d in days for s in mp.ORDER if mp.trades_on(d, s) and f"{d.isoformat()}-{s}" not in done]
    print(f"{len(todo)} slots to replay, {len(done)} done", flush=True)
    sem = asyncio.Semaphore(4); t0 = time.time()

    async def one(d, s):
        async with sem:
            for a in range(4):
                try:
                    done[f"{d.isoformat()}-{s}"] = await replay_slot(d, s); return
                except Exception as e:
                    err = e; await asyncio.sleep(2 * (a + 1))
            done[f"{d.isoformat()}-{s}"] = {"day": d.isoformat(), "slot": s, "status": "error", "why": str(err)[:120]}
    for b in range(0, len(todo), 45):
        await asyncio.gather(*(one(d, s) for d, s in todo[b:b + 45]))
        json.dump(done, open(PART, "w"))
        n = sum(1 for v in done.values() if v.get("status") == "closed")
        print(f"{min(b + 45, len(todo))}/{len(todo)} slots, {round(time.time() - t0)} s, trades {n}", flush=True)
    # one trade at a time, as the bot: a slot whose entry falls inside an open trade is 'no trade'
    rows = sorted(done.values(), key=lambda r: (r["day"], mp.ORDER.index(r["slot"])))
    open_until = 0
    for r in rows:
        if r.get("status") != "closed":
            continue
        if r["entry_ts"] < open_until:
            r.update(status="no trade", why="an earlier trade of the plan was still open (one trade at a time)", busy=True)
            continue
        open_until = r["exit_ts"]
    trades = [r for r in rows if r.get("status") == "closed"]
    out = {"about": "Market Plan replayed with the site's bot code (mtplan.py: choose, pick_wing, run) on Delta Exchange India 15-minute mark prices. "
                    "Per 1 BTC per leg: sized at display time from the capital and leverage chosen on the page. Fees with GST, slippage, the insurance wing. Built " + date.today().isoformat() + ".",
           "from": d0.isoformat(), "to": d1.isoformat(), "trades": trades, "days": [r for r in rows if r.get("status") != "closed"]}
    json.dump(out, open(OUT, "w"))
    n = len(trades); wins = sum(1 for t in trades if t["net_btc"] > 0)
    print(f"written {OUT}: {n} trades, {wins} wins ({wins / max(n, 1):.1%}), {len(out['days'])} other rows; errors {sum(1 for r in rows if r.get('status') == 'error')}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--from", dest="d0", default="2024-02-15"); ap.add_argument("--to", dest="d1", default=(date.today() - timedelta(days=1)).isoformat())
    ap.add_argument("--retry", action="store_true", help="redo rows that were skipped for a missing price or errored")
    a = ap.parse_args()
    asyncio.run(main(date.fromisoformat(a.d0), date.fromisoformat(a.d1), a.retry))
