"""Signal check (owner, 29 Dec 2026: "this feature add on option picks, show in every signal in options ... compulsory ... 2 min before entering the trade and at the signal").

The same three easy questions for EVERY option strategy of the site, now and in future, read from Delta's live order book:
  put       is the put worth selling?       its best bid is at least $10                       (only when a put is sold)
  share     do I get a fair price?          the bids are at least 85% of Delta's mark prices
  balance   are both sides about equal?     the cheaper sold option is at least 15% of both    (only when two options are sold)
and, as information, the premium as a part of BTC's price.

It is taken 2 minutes before the entry and again at the entry; both are kept (collection signal_checks) and shown beside the prices now.
IT CHANGES NO RULE AND STOPS NO TRADE: every strategy goes on following its own rule. Since 29 Dec 2026 all three are the rule of Option Picks and Closing Bell themselves (closing.decide), from the study of the
17:03 sale (research2/deep4). For the other strategies the limits are not tested, so the check is information there and never a reason to skip.

Every strategy on the Strategy Board is included by itself (board.LINK); a strategy that is not on the board is added in OTHERS. tests/test_sigcheck.py fails when an option strategy
has no check, or when its page does not show the card. Admin only: it shows strikes and clock times. Reads Delta's public API; no keys, no orders.
"""
import asyncio
import logging
import time
from datetime import date, datetime, timedelta, timezone

from core import db, iso, now_utc

log = logging.getLogger("sigcheck")
IST = timezone(timedelta(hours=5, minutes=30))
COLL = "signal_checks"
BEFORE, GRACE = 120, 60                               # seconds before the entry; how long after a moment its check may still be taken
PUT_MIN, SHARE_MIN, BALANCE_MIN = 10.0, 0.85, 0.15
NEAR, IDLE = 600, 600                                 # within NEAR seconds of an entry the board is read all the time, else every IDLE seconds
KEY = {"Option Picks": "picks", "One Trade Plan": "solo", "Saturday Fly": "fly", "Closing Bell": "closing"}
OTHERS = ("Closing Bell",)                            # option strategies that are not on the Strategy Board
_OWN = "These three checks are the rule itself: if one fails, skip the day. It is also skipped on a Saturday when the Saturday Fly still uses the money."
MEANS = {"closing": _OWN, "picks": _OWN}
MEANS_ELSE = "This strategy follows its own rule, not this check. These limits were tested for the 5:03 PM sale only, so read them here as information about the price you get."
HEARTBEAT = {"computed_at": None, "error": None}
_NEXT = {}                                            # key -> the next entry as last read
_READ = {"at": 0.0}
_CHAIN = {}


def key_of(name):
    return KEY.get(name) or "".join(c for c in name.lower() if c.isalnum())


def names():
    import board
    return tuple(board.LINK) + OTHERS


# ================================================================ the check (pure)
def check(sold, price):
    """sold: the options to sell, [{type: P or C, k, bid, mark}]. price: BTC."""
    if not sold or not price or any(not l.get("mark") for l in sold):
        return None
    usd = lambda x: f"${x:,.2f}"
    bids, marks = [l.get("bid") or 0.0 for l in sold], [l["mark"] for l in sold]
    prem, fair = sum(bids), sum(marks)
    word = lambda l: "put" if l["type"] == "P" else "call"
    items = []
    put = next((b for l, b in zip(sold, bids) if l["type"] == "P"), None)
    if put is not None:
        items.append({"key": "put", "q": "Is the put worth selling?", "label": "Put price", "value": round(put, 2), "unit": "usd", "need": PUT_MIN, "ok": put >= PUT_MIN, "calc": f"Buyers pay {usd(put)} for the put"})
    share = prem / fair
    items.append({"key": "share", "q": "Do I get a fair price?", "label": "Buyers pay", "value": round(share, 4), "unit": "pct", "need": SHARE_MIN, "ok": share >= SHARE_MIN - 1e-9,
                  "calc": f"Buyers pay {usd(prem)}. Delta's own price is {usd(fair)}"})
    if len(sold) == 2:
        i = 0 if bids[0] <= bids[1] else 1
        bal, same = (bids[i] / prem if prem else 0.0), sold[0]["k"] == sold[1]["k"]
        items.append({"key": "balance", "q": "Is BTC close to my strike?" if same else "Are both sides about equal?", "label": "Cheaper option", "value": round(bal, 4), "unit": "pct", "need": BALANCE_MIN,
                      "ok": bal >= BALANCE_MIN - 1e-9, "calc": f"The {word(sold[i])} is the cheaper one: {usd(bids[i])} of {usd(prem)}"})
    good = sum(x["ok"] for x in items)
    return {"items": items, "passed": good, "total": len(items), "ok": good == len(items), "premium": round(prem, 2), "ratio": round(prem / price, 6), "price": price,
            "legs": [{"type": l["type"], "k": l["k"], "bid": l.get("bid"), "mark": l["mark"]} for l in sold]}


def sold_of(lines, chain):
    """The sold options of a board row, with the live bid and mark of the same strike. None when one is not in the chain."""
    book = {(v["type"], float(v["k"])): v for v in chain.values()}
    out = []
    for l in lines or []:
        if l["side"] != "SELL":
            continue
        t = "P" if l["type"].upper().startswith("P") else "C"
        v = book.get((t, float(l["strike"])))
        if not v:
            return None
        out.append({"type": t, "k": v["k"], "bid": v.get("bid"), "mark": v.get("mark")})
    return out or None


def due(ts, now_ts, doc):
    """Which of the two checks is to be taken now. Pure. A moment that was missed by more than GRACE seconds is left empty, never filled in later."""
    if "before" not in doc and ts - BEFORE <= now_ts < ts - BEFORE + GRACE:
        return "before"
    if "entry" not in doc and ts <= now_ts < ts + GRACE:
        return "entry"
    return None


def pace(now_ts, entries):
    """Seconds to the next pass; never sleeps past a moment at which a check is due."""
    marks = [m for t in entries for m in (t - NEAR, t - BEFORE, t)]
    return max(0.3, min([20.0] + [m - now_ts + 0.2 for m in marks if m > now_ts]))


# ================================================================ what comes next
async def _chain(day):
    import optpicks as op
    c = _CHAIN.get(day)
    if not c or time.monotonic() - c[0] > 4:
        c = (time.monotonic(), await op.chain(date.fromisoformat(day)))
        for k in [k for k in _CHAIN if k < day]:
            _CHAIN.pop(k, None)
        _CHAIN[day] = c
    return c[1]


async def _closing_row(now_ts):
    import closing as cb
    d = datetime.fromtimestamp(now_ts, IST).date()
    if now_ts >= cb.times(d)["sell"]:
        d += timedelta(days=1)
    return {"key": "closing", "name": cb.NAME, "to": cb.LINK, "ts": cb.times(d)["sell"], "expiry": d.isoformat(), "title": "Sell the put and the call at BTC's price", "atm": True, "enabled": (await cb.settings())["enabled"]}


async def read(now_ts):
    """The next entry of every option strategy: from the Strategy Board (the strategies' own code chooses the strikes) and Closing Bell."""
    import board
    b = await board.board()
    out = {}
    for name in board.LINK:
        mine = [x for x in b.get("coming") or [] if x["name"] == name]
        x = next((x for x in mine if x["state"] == "run"), None)
        out[key_of(name)] = ({"key": key_of(name), "name": name, "to": board.LINK[name], "ts": x["ts"], "expiry": x["expiry"], "title": x.get("trade") or x["title"], "enabled": True, "atm": name == board.PICKS,
                              "lines": [l for l in (x.get("figures") or {}).get("lines") or [] if l.get("strike")]} if x
                             else {"key": key_of(name), "name": name, "to": board.LINK[name], "ts": None, "idle_ts": mine[0]["ts"] if mine else None, "enabled": True})
    out["closing"] = await _closing_row(now_ts)
    old = {k: v for k, v in _NEXT.items() if v.get("ts") and v["ts"] <= now_ts < v["ts"] + GRACE}     # an entry that is happening now: the board already shows the one after it
    _NEXT.clear()
    _NEXT.update({**out, **old})
    _READ["at"] = now_ts
    return b


async def look(x):
    """The check of one coming entry at the prices now, and what the strategy's own rule says."""
    if not x.get("ts"):
        return None, None
    v = None
    if x.get("atm"):                                  # Option Picks and Closing Bell: the signal's own look at the order book, so the strikes and the decision are the signal's
        import closing as cb
        v = await cb._look(date.fromisoformat(x["expiry"]), await cb.settings())
        price = v and v["price"]
        sold = [{"type": t, "k": v[s]["k"], "bid": v[s]["bid"], "mark": v[s]["mark"]} for t, s in (("P", "put"), ("C", "call"))] if v else None
    else:
        ch = await _chain(x["expiry"])
        price = next((v["spot"] for v in ch.values() if v.get("spot")), None)
        sold = sold_of(x.get("lines"), ch)
    c = check(sold, price)
    return c, own(x["key"], c, v)


def own(key, c, v=None):
    """What the strategy's own rule does at these prices. v: Closing Bell's look, whose decision is the rule of Option Picks and Closing Bell."""
    if not c:
        return None
    if key in ("closing", "picks"):
        import closing as cb
        l = {x["type"]: x for x in c["legs"]}
        d = v or cb.decide(l["P"]["bid"], l["C"]["bid"], l["P"]["mark"], l["C"]["mark"], c["price"])
        return {"action": d["action"], "why": d["why"]}
    return {"action": "TRADE", "why": "Its market type and time fit"}


# ================================================================ the daily run
def message(x, c, o):
    val = lambda i: f"${i['value']:,.2f}" if i["unit"] == "usd" else f"{i['value']:.0%}"
    need = lambda i: f"${i['need']:,.0f}" if i["unit"] == "usd" else f"{i['need']:.0%}"
    return (f"{x['name']}: {o['action']} in 2 minutes",
            [("Trade", x["title"]), ("Entry", datetime.fromtimestamp(x["ts"], IST).strftime("%H:%M IST"))] + [(i["label"], f"{val(i)} ({'pass' if i['ok'] else 'fail'}, needs {need(i)})") for i in c["items"]]
            + [("Its own rule says", f"{o['action']}. {o['why']}")])


async def _tell(x, c, o):
    try:
        import myalerts
        if x["key"] == "solo" and x["ts"] in _SKIPPED:       # the page says SKIP (another trade is still open): never a TRADE message beside it
            return
        if x["key"] not in ("closing", "picks") and await myalerts.on("sigcheck"):       # Closing Bell sends the message of this trade at the same minute
            await myalerts.send(f"sigcheck-{x['key']}-{x['ts']}", "sigcheck", *message(x, c, o), x["to"])
    except Exception:
        log.exception("signal check alert")


async def fly_skip(now_ts):
    """Friday 21:28 in a volatile week or with a thin premium: say SKIP, once. A week without a trade has no price check, so nothing else would say it."""
    n = datetime.fromtimestamp(now_ts, IST)
    if n.weekday() != 4 or not (n.hour, n.minute) in ((21, 28), (21, 29)):
        return None
    import satpaper as sp
    v = await sp.vol_now()
    if v.get("share") != 0 or not (await sp.settings())["enabled"]:
        return None
    import myalerts
    if await myalerts.on("sigcheck"):
        await myalerts.send(f"sigcheck-flyskip-{n:%Y-%m-%d}", "sigcheck", "Saturday Fly: SKIP this week", [("Why", v.get("why") or f"BTC's 30-day volatility is {v['rv30']:.1%}, above {v['line']:.1%}"), ("Do now", "No trade tonight")], "/saturday-sl2x?tab=paper")
    return v


_SKIPPED = set()                                      # the entries of the One Trade Plan whose SKIP was said


async def plan_skip(now_ts):
    """Two minutes before a check of the One Trade Plan that its rules skip: say SKIP, once (owner, 2 Jan 2027: "2 min before of trade trade or skip like option picks"). The call is the page's own (tradecall.py).
    A check whose market type has no trade at all is not a skip and is not announced, and a price that cannot be read yet is no answer: it looks again until the entry."""
    import solo
    n = solo.next_check(datetime.fromtimestamp(now_ts, IST))
    if not n or n["ts"] - now_ts > BEFORE or n["ts"] in _SKIPPED or not (await solo.settings())["enabled"]:
        return None
    import tradecall
    c = (await tradecall.board_calls(now_ts)).get("solo")
    if not c or c["ts"] != n["ts"] or c["action"] != "SKIP" or c.get("reason") == "market":
        return None
    import myalerts
    if await myalerts.on("sigcheck"):
        await myalerts.send(f"sigcheck-soloskip-{n['ts']}", "sigcheck", f"{c['name']}: SKIP in 2 minutes", [("Check", f"{c['clock']} IST"), ("Why", c["why"]), ("Do now", "Do not open a trade at this time")], c["to"])
    _SKIPPED.add(n["ts"])
    return c


async def step(now_ts=None):
    now_ts = now_ts or time.time()
    try:
        await plan_skip(now_ts)
    except Exception:
        log.exception("plan skip message")
    try:
        await fly_skip(now_ts)
    except Exception:
        log.exception("fly skip message")
    near = any(v.get("ts") and v["ts"] - NEAR <= now_ts < v["ts"] + GRACE for v in _NEXT.values())
    if not _NEXT or near or now_ts - _READ["at"] >= IDLE:
        await read(now_ts)
    for x in list(_NEXT.values()):
        if not x.get("ts") or not x["enabled"] or not x["ts"] - BEFORE <= now_ts < x["ts"] + GRACE:
            continue
        _id = f"{x['key']}-{x['ts']}"
        doc = await db[COLL].find_one({"_id": _id}) or {}
        slot = due(x["ts"], now_ts, doc)
        if not slot:
            continue
        c, o = await look(x)
        if not c:
            continue
        await db[COLL].update_one({"_id": _id}, {"$set": {"key": x["key"], "name": x["name"], "ts": x["ts"], "expiry": x["expiry"], "title": x["title"], slot: {**c, "own": o, "at": now_ts}, "updated_at": iso(now_utc())}}, upsert=True)
        if slot == "before":
            asyncio.create_task(_tell(x, c, o))


async def loop():
    await asyncio.sleep(25)
    while True:
        try:
            await step()
            HEARTBEAT.update(computed_at=iso(now_utc()), error=None)
        except Exception as e:
            HEARTBEAT["error"] = str(e)[:160]
            log.exception("signal check pass failed")
        await asyncio.sleep(pace(time.time(), [v["ts"] for v in _NEXT.values() if v.get("ts")]))


# ================================================================ the card
async def card(key, now_ts=None):
    """One strategy's card: the next entry at the prices now, the two kept checks of the last or running signal, and the signals before it."""
    now_ts = now_ts or time.time()
    if now_ts - _READ["at"] > 30 or key not in _NEXT:
        await read(now_ts)
    x = _NEXT.get(key)
    if not x:
        raise KeyError(key)
    try:
        c, o = await look(x)
    except Exception as e:
        log.warning("signal check %s: %s", key, e)
        c, o = None, None
    docs = [{k: v for k, v in d.items() if k != "_id"} async for d in db[COLL].find({"key": key}).sort("ts", -1).limit(12)]
    here = next((d for d in docs if d["ts"] == x.get("ts")), None)             # the 2-minute check of the entry that is coming
    done = [d for d in docs if d["ts"] <= now_ts]
    recent = done[0] if done and now_ts - done[0]["ts"] < 1800 else None       # for half an hour after the entry the card stays on that signal
    return {"key": key, "name": x["name"], "now": now_ts, "to": x["to"], "entry_ts": x.get("ts"), "idle_ts": x.get("idle_ts"), "title": x.get("title"), "enabled": x["enabled"], "live": c, "own": o,
            "before": (here or {}).get("before"), "recent": recent, "history": done[:10], "means": MEANS.get(key, MEANS_ELSE), "before_s": BEFORE}


async def every():
    """All option strategies on one list, for the Strategy Board."""
    cards = [{k: v for k, v in (await card(key_of(n))).items() if k not in ("history", "means")} for n in names()]
    return {"now": time.time(), "cards": sorted(cards, key=lambda c: (c["recent"] is None, c["entry_ts"] or 9e12))}
