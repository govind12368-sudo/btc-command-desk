"""Option Picks, the skipped days: why each day was skipped, with the real prices, and what it would have made if it had been traded (owner, 29 Dec 2026: "why skipped good shown in report, and in future properly
observe on site why skip"). Shown by components/desk/SkipDays.jsx on Option Picks; the big call uses like() for its one line about days of the same kind. Admin only.

It decides nothing. Every day is judged by the rule itself (closing.decide). Up to 29 Dec 2026 the prices come from skipdays_history.json (the study's file: every day since April 2024, traded or not); later days come
from Closing Bell's own record: the prices of the call at 17:01 and of the second look at 17:03. It only reads.
"""
import json
import os
from collections import defaultdict
from datetime import date

import closing as cb

FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "skipdays_history.json")
SMALL, LAST, ENOUGH = 15.0, 15, 30                    # one side under $15; days in the list; days of the same kind needed before they are quoted
_H = {}


def history():
    """[{day, price, put, call, share, small, fail (keys of the failed checks), rows, net_btc}] oldest first."""
    if not _H:
        with open(FILE) as f:
            box = json.load(f)
        out = []
        for d, price, p, c, pm, cm, net in box["rows"]:
            rows = cb.explain({"price": price, "put": {"bid": round(p, 1), "mark": pm}, "call": {"bid": round(c, 1), "mark": cm}})
            fail = tuple(x["key"] for x in cb.decide(p, c, pm, cm, price)["checks"] if not x["ok"])
            out.append({"day": d, "price": price, "put": round(p, 1), "call": round(c, 1), "fail": fail, "rows": rows, "net_btc": net})
        _H.update(rows=out, to=box["to"])
    return _H["rows"]


def _q(capital, leverage, price):
    return cb.lots_for(capital, leverage, 1.0, price) / 1000


def _sum(rows, capital, leverage):
    net = [r["net_btc"] * _q(capital, leverage, r["price"]) for r in rows]
    return {"days": len(rows), "net": round(sum(net), 2), "won": round(sum(x > 0 for x in net) / len(net), 4) if net else None}


def like(fail, capital, leverage):
    """The skipped days of the backtest for the same reason, had they been traded. Fewer than ENOUGH such days: all skipped days. None when no price check failed (the money is not free)."""
    fail = tuple(k for k in ("put", "share", "balance") if k in fail)
    if not fail:
        return None
    skipped = [r for r in history() if r["fail"]]
    same = [r for r in skipped if r["fail"] == fail]
    use = same if len(same) >= ENOUGH else skipped
    return {**_sum(use, capital, leverage), "same": use is same}


def _live(doc, capital, leverage):
    """One day of Closing Bell's record as a row of the list."""
    s, ru, st = doc.get("signal") or {}, doc.get("rule") or {}, doc.get("status")
    traded = bool(doc.get("sold"))
    seen = ru.get("sold") if st in ("kept", "protection only") or traded else s
    busy = next((w for w in (doc.get("why2"), s.get("why")) if w and "still uses the money" in w), None) if not traded else None
    out = {"day": doc["_id"], "call": "TRADE" if traded else "STOPPED" if st in ("kept", "protection only") else "SKIP" if s else "NO CALL", "put": ((seen or {}).get("put") or {}).get("bid"), "call_price": ((seen or {}).get("call") or {}).get("bid"),
           "why": [r for r in cb.explain(seen, busy=busy) if not r["ok"]] if seen and not traded else [], "note": None if s else doc.get("why"), "net": None}
    if doc.get("settle") and ru.get("sold") and ru.get("wings"):
        r = cb.result(ru["sold"], ru["wings"], ru["sold"]["price"], doc["settle"], date.fromisoformat(doc["_id"]))
        out["net"] = round(r["net"] * _q(capital, leverage, ru["sold"]["price"]), 2) if r else None
    return out


def table(docs, capital, leverage):
    """The last days, newest first: the record of this site after the study's last day, the study before it."""
    H = history()
    new = [_live(x, capital, leverage) for x in docs if x["_id"] > _H["to"]]
    old = [{"day": r["day"], "call": "SKIP" if r["fail"] else "TRADE", "put": r["put"], "call_price": r["call"], "why": [x for x in r["rows"] if x["key"] in r["fail"]], "note": None,
            "net": round(r["net_btc"] * _q(capital, leverage, r["price"]), 2)} for r in H[-LAST:]]
    return sorted(new + old, key=lambda r: r["day"], reverse=True)[:LAST]


def summary(capital, leverage):
    H = history()
    by = defaultdict(int)
    for r in H:
        by[r["day"][:7]] += not r["fail"]
    m = len(by)
    out = {"from": H[0]["day"], "to": _H["to"], "months": m, "all": _sum(H, capital, leverage), "traded": _sum([r for r in H if not r["fail"]], capital, leverage), "skipped": _sum([r for r in H if r["fail"]], capital, leverage),
           "small": _sum([r for r in H if min(r["put"], r["call"]) < SMALL], capital, leverage), "small_usd": SMALL, "fewest": min(by.values()), "most": max(by.values())}
    for k in ("traded", "skipped", "small"):
        out[k].update(share=round(out[k]["days"] / len(H), 4), month=round(out[k]["days"] / m, 1))
    return out


async def report():
    cfg = await cb.settings()
    docs = [x async for x in cb.db[cb.COLL].find({}).sort("_id", -1).limit(LAST + 5)]
    a = (cfg["capital"], cfg["leverage"])
    return {"capital": a[0], "leverage": a[1], "days": table(docs, *a), "summary": summary(*a)}
