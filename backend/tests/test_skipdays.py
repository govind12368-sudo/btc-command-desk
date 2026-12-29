"""Why a day is skipped (owner, 29 Dec 2026). Pinned here: every reason is the rule's own check with its real number, a missing price or a server that does not answer never gives a TRADE, the skipped days of the study are
the ones the rule skips, and nothing of it is for users."""
import asyncio
import json
import os
from datetime import date, datetime

import pytest

pytest.importorskip("mongomock_motor")
from mongomock_motor import AsyncMongoMockClient  # noqa: E402

import closing as cb  # noqa: E402
import skipdays as sd  # noqa: E402
import tradecall as tc  # noqa: E402

run = lambda c: asyncio.new_event_loop().run_until_complete(c)
HERE = os.path.dirname(os.path.abspath(__file__))
D = date(2026, 12, 30)
ts = lambda h, m, s=0: int(datetime(D.year, D.month, D.day, h, m, s, tzinfo=tc.IST).timestamp())


def book(pb=60.0, cbid=55.0, pm=62.0, cm=57.0):
    o = lambda k, b, a, m: {"k": float(k), "bid": b, "ask": a, "mark": m, "sym": f"X-{k}"}
    return {"put": o(48800, pb, 61, pm), "call": o(48800, cbid, 56, cm), "put_wing": o(48000, 1, 1.2, 1.1), "call_wing": o(49600, 1, 1.2, 1.1), "price": 48800.0}


def test_the_reasons_are_the_checks_of_the_rule():
    # 29 Dec 2026, 17:01:05, the real prices
    r = cb.explain(book(5.2, 121, 22.02, 122.13))
    assert [(x["key"], x["now"], x["ok"]) for x in r] == [("put", "$5.2", False), ("share", "87.5%", True), ("balance", "4.1%", False), ("money", "Yes", True)] and "put, $5.2 of $126.2" in r[2]["label"]
    assert cb.words(r) == "Buyers pay for the put: $5.2, the rule needs $10 or more. Smaller side: the put, $5.2 of $126.2: 4.1%, the rule needs 15% or more"
    for p in (0, 3, 9.9, 10, 14, 15, 60):
        for c in (0, 5, 12, 70):
            for s in (0.8, 0.8499, 0.85, 0.95):
                v = book(p, c, max(p, 1) / s, max(c, 1) / s); d = cb.decide(p, c, v["put"]["mark"], v["call"]["mark"], 48800.0); rows = cb.explain(v)
                assert [x["ok"] for x in rows[:3]] == [x["ok"] for x in d["checks"]] and all(x["ok"] for x in rows) == (d["action"] == "TRADE")
    assert cb.explain(book(100, 17.6, 101, 18))[2]["now"] == "14.9%"                    # 14.97%: cut, so a failed check never reads like the limit
    assert not cb.explain(book(), busy="The Saturday Fly still uses the money until 17:04")[3]["ok"]


def test_a_missing_price_is_never_a_trade():
    assert cb.decide(60, 55, None, 57, 48800)["action"] == "SKIP" and cb.decide(60, 55, 62, 0, 48800)["action"] == "SKIP"      # one mark missing made the second check too easy
    T = cb.times(D)
    ok = {**book(), "action": "TRADE", "why": "x", "step": 1.0, "lots": 9, "ratio": 0, "share": 1}
    for k, f in (("put", "bid"), ("call", "bid"), ("put", "mark"), ("call", "mark")):
        v = {**ok, "action": "SKIP", k: {**ok[k], f: None}}
        assert cb.gap(v) and cb.advance({}, v, T["signal"] + 1, T) == {} and cb.advance({}, ok, T["signal"] + 6, T)["signal"]["action"] == "TRADE"       # look again, then the call
        assert cb.advance({}, v, T["signal"] + cb.WAIT_CALL, T)["status"] == "skipped"                                                             # still missing: skip
        sig = {"signal": ok, "status": "signal", "wings": {}}
        assert cb.advance(sig, v, T["sell"] + 1, T) == {} and cb.advance(sig, ok, T["sell"] + 6, T)["status"] == "open" and cb.advance(sig, v, T["sell"] + cb.WAIT_SELL, T)["status"] == "kept"
    assert not cb.gap(ok) and cb.WAIT_CALL <= 40 and cb.WAIT_SELL + 5 < tc.SECOND


@pytest.fixture()
def db(monkeypatch):
    import optpicks
    x = AsyncMongoMockClient()["t"]
    monkeypatch.setattr(cb, "db", x); monkeypatch.setattr(optpicks, "db", x); monkeypatch.setitem(__import__("sys").modules, "closing", cb)
    cb.LIVE.clear(); tc._EARLY.clear()
    return x


def test_the_box_without_prices_and_with_reasons(db):
    key = D.isoformat()
    view = {**book(), "action": "TRADE", "why": "All three checks pass", "lots": 1024, "normal_lots": 1024, "delta_leverage": 30, "at": "17:01:00"}

    async def go():
        cb.LIVE.update(day=key, at=ts(17, 1), view=view)
        c = await tc.picks(ts(17, 1, 2)); assert c["action"] is None and "comes in a few seconds" in c["why"]                 # a look is not the call yet
        c = await tc.picks(ts(17, 3, 5)); assert c["action"] == "SKIP" and "no safe call" in c["why"]
        await db[cb.COLL].insert_one({"_id": key, "status": "signal", "signal": view})
        c = await tc.picks(ts(17, 1, 5)); assert c["action"] == "TRADE" and len(c["rows"]) == 4 and all(r["ok"] for r in c["rows"]) and c["read"] == "17:01:00" and "like" not in c
        c = await tc.picks(ts(17, 3, 3)); assert c["action"] is None and "Do not sell yet" in c["why"]
        c = await tc.picks(ts(17, 3, tc.SECOND)); assert c["action"] == "SKIP" and c["stop"] and c["do"][0]["x"].startswith("Do NOT sell")
        await db[cb.COLL].update_one({"_id": key}, {"$set": {"status": "kept", "why2": "The put is too cheap", "rule": {"action": "SKIP", "sold": {**book(6, 90, 7, 92), "at": "17:03:01"}}}})
        c = await tc.picks(ts(17, 3, 30)); assert c["stop"] and c["rows"][0]["now"] == "$6" and c["read"] == "17:03:01" and c["like"]["same"] and c["like"]["days"] == 121 and c["like"]["net"] < 0
        await db[cb.COLL].replace_one({"_id": key}, {"status": "skipped", "signal": {**view, "action": "SKIP", "why": "The Saturday Fly still uses the money until 17:04", "busy": "The Saturday Fly still uses the money until 17:04", "lots": 0}})
        c = await tc.picks(ts(17, 1, 30)); assert [r["key"] for r in c["rows"] if not r["ok"]] == ["money"] and c["like"] is None
    run(go())


def test_the_study_days():
    H = sd.history()
    op = json.load(open(os.path.join(HERE, "..", "optpicks_history.json")))
    traded = {t["day"] for t in op["trades"]["SSTR"]}
    s = sd.summary(4000, 25)
    assert (len(H), s["traded"]["days"], s["skipped"]["days"], s["small"]["days"], s["months"]) == (1001, 494, 507, 365, 33)
    assert abs(s["traded"]["net"] - 12007.15) < 1 and abs(s["skipped"]["net"] + 2977.16) < 1 and (s["fewest"], s["most"]) == (2, 29)
    assert {r["day"] for r in H if not r["fail"]} == traded                                               # the same days as the backtest on the page
    assert sd.like(["put"], 4000, 25)["same"] is False and sd.like(["money"], 4000, 25) is None
    assert abs(sd.like(["share"], 8000, 25)["net"] - 2 * sd.like(["share"], 4000, 25)["net"]) < 3


def test_the_list_of_the_last_days(db):
    b = book(6, 90, 7, 92)
    ru = {"action": "SKIP", "sold": {k: b[k] for k in ("put", "call", "price")}, "wings": {"put": b["put_wing"], "call": b["call_wing"]}}

    async def go():
        await db[cb.COLL].insert_many([{"_id": "2026-12-29", "status": "skipped", "signal": b}, {"_id": "2026-12-30", "status": "skipped", "signal": b, "rule": ru, "settle": 48800.0}, {"_id": "2026-12-31", "status": "missed", "why": "no answer"}])
        r = await sd.report()
        a, x, y = r["days"][:3]
        assert len(r["days"]) == sd.LAST and (a["call"], a["note"], a["net"]) == ("NO CALL", "no answer", None) and (x["day"], x["call"], len(x["why"])) == ("2026-12-30", "SKIP", 2)
        net = cb.result(ru["sold"], ru["wings"], 48800.0, 48800.0, D)["net"] * cb.lots_for(r["capital"], r["leverage"], 1.0, 48800.0) / 1000
        assert abs(x["net"] - net) < 0.01 and y["day"] == "2026-12-29" and y["put"] == 77.4                 # a day of the study is not counted twice
    run(go())


def test_for_the_owner_only_and_read_only():
    src = open(os.path.join(HERE, "..", "server.py")).read(); i = src.index('("/skip-days")')
    assert "u=Depends(admin_user)" in src[i:i + 120]
    mine = open(os.path.join(HERE, "..", "skipdays.py")).read()
    assert not any(w in mine for w in ("insert_", "update_one", "replace_one", "save_settings", ".post("))
    page = open(os.path.join(HERE, "..", "..", "frontend", "src", "pages", "OptionPicks.jsx")).read()
    assert page.index("<SkipDays />") > page.index("if (viewer) return")
    call = open(os.path.join(HERE, "..", "..", "frontend", "src", "components", "desk", "TradeCall.jsx")).read()
    assert "> 20000" in call and "Do not trade until TRADE or SKIP is here again" in call
