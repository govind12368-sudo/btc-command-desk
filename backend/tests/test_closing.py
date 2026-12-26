"""Closing Bell (owner, 26 Dec 2026): the signal for the owner's own automation. Pinned here: the rule's limits, the clock, the size, the backtest file against the figures of
the Excel, that a signal can never change after it is given, and that the module cannot place an order."""
import asyncio
import os
import re
from datetime import date, datetime

import pytest

pytest.importorskip("mongomock_motor")
from mongomock_motor import AsyncMongoMockClient  # noqa: E402

import closing as cb  # noqa: E402

run = lambda c: asyncio.new_event_loop().run_until_complete(c)
D = date(2026, 12, 28)
ts = lambda h, m, s=0, d=D: int(datetime(d.year, d.month, d.day, h, m, s, tzinfo=cb.IST).timestamp())


def chain(put=50.0, call=55.0, share=0.95, price=48800):
    out = {}
    for k in range(47000, 50801, 200):
        for t in "PC":
            m = {("P", 48800): put / share, ("C", 48800): call / share}.get((t, k), 2.0)
            out[f"{t}-BTC-{k}-281226"] = {"k": float(k), "type": t, "mark": m, "bid": {("P", 48800): put, ("C", 48800): call}.get((t, k), 1.0), "ask": m * 1.05}
    return out


def test_the_clock():
    T = cb.times(D)
    assert (T["start"], T["signal"], T["buy"], T["sell"], T["settle"]) == (ts(16, 30), ts(17, 1), ts(17, 2), ts(17, 3), ts(17, 30))
    for t in range(ts(16, 0), ts(17, 40), 7):                                   # the loop never sleeps past the signal, the protection or the sale
        for k in ("signal", "buy", "sell"):
            assert not (t < T[k] and t + cb.pace(t) > T[k] + 1)


def test_the_rule_limits():
    f = lambda p, c, s=0.95, price=50000: cb.decide(p, c, p / s, c / s, price)
    assert f(9.9, 80)["action"] == "SKIP" and f(10, 80)["action"] == "TRADE"
    assert f(50, 50, 0.849)["action"] == "SKIP" and f(50, 50, 0.85)["action"] == "TRADE"
    assert [f(p, p)["step"] for p in (32.4, 32.5, 62.4, 62.5)] == [0.5, 1.0, 1.0, 1.5]      # 0.13% and 0.25% of 50,000
    assert cb.decide(None, 50, 50, 50, 50000)["action"] == "SKIP" and cb.decide(50, 50, None, None, 50000)["action"] == "SKIP"


def test_lots_and_leverage_for_8000():
    v = cb.look(chain(), 48800.0, {"capital": 8000.0, "leverage": 25.0})
    assert (v["action"], v["step"], v["lots"], v["normal_lots"], v["put"]["k"], v["otm_put"], v["otm_call"], v["put_wing"]["k"], v["call_wing"]["k"]) == ("TRADE", 1.0, 2049, 2049, 48800, 4, 4, 48000, 49600)
    rich = cb.look(chain(70, 70), 48800.0, {"capital": 8000.0, "leverage": 25.0})
    assert rich["step"] == 1.5 and rich["lots"] == 3073 and rich["delta_leverage"] == 50
    for x in (v, rich):                                                          # the margin of both sold options fits in 90% of the capital
        assert 2 * x["lots"] / 1000 * 48800 / x["delta_leverage"] <= 7200
    assert cb.look(chain(5, 80), 48800.0, {"capital": 8000.0, "leverage": 25.0})["lots"] == 0


def test_the_backtest_is_the_excel():
    b = cb.backtest(4000.0, 25.0)
    r, s = b["rule"]["stats"], b["signal"]["stats"]
    assert (r["trades"], r["wins"]) == (607, 430) and round(r["net"]) == 14038 and round(r["max_dd"]) == 388 and round(r["worst"]) == -322 and round(r["compounded"]) == 84078
    assert s["trades"] == 654 and round(s["net"]) == 12469 and round(s["max_dd"]) == 579
    assert [round(y["net"]) for y in b["rule"]["years"]] == [3314, 6528, 4195]
    for k in ("rule", "signal"):                                                 # every stored net can be worked out again from the row's own facts
        for x in cb.history()[k]:
            pay = max(x["kp"] - x["settle"], 0) + max(x["settle"] - x["kc"], 0) - max(x["wp"] - x["settle"], 0) - max(x["settle"] - x["wc"], 0)
            assert abs(x["put"] + x["call"] - pay - x["wing_cost"] - x["fees"] - x["net"]) < 0.03, x["day"]
    for x in cb.history()["rule"]:
        assert x["step"] == cb.size_step(x["put"] + x["call"], x["price"]) and x["put"] >= 10


@pytest.fixture()
def bot(monkeypatch):
    db = AsyncMongoMockClient()["t"]
    monkeypatch.setattr(cb, "db", db)
    cb.LIVE.clear()
    box = {"chain": chain(), "told": []}

    async def look(d, cfg):
        return cb.look(box["chain"], 48800.0, cfg) if box["chain"] else None

    async def tell(key, subject, lines):
        box["told"].append((key, subject))

    async def products(d, states="expired"):
        return {"x": {"settle": box.get("settle")}}
    import optpicks
    monkeypatch.setattr(cb, "_look", look); monkeypatch.setattr(cb, "_tell", tell); monkeypatch.setattr(optpicks, "products", products)
    box["db"] = db
    return box


def test_a_day_from_signal_to_settlement(bot):
    async def go():
        await cb.step(ts(16, 45))
        assert await bot["db"][cb.COLL].count_documents({}) == 0 and (await cb.dashboard(ts(16, 45)))["live"]["action"] == "TRADE"      # a preview is not a signal
        await cb.step(ts(17, 1))
        d = await cb.dashboard(ts(17, 1, 5)); assert d["today"]["signal"]["lots"] == 2049 and d["phase"] == "signal"
        bot["chain"] = chain(9, 60)                                               # prices fall apart after the signal: the signal stays, the Excel rule skips
        await cb.step(ts(17, 1, 30)); await cb.step(ts(17, 2)); await cb.step(ts(17, 3))
        doc = await bot["db"][cb.COLL].find_one({"_id": D.isoformat()})
        assert doc["signal"]["action"] == "TRADE" and doc["rule"]["action"] == "SKIP" and doc["status"] == "open" and doc["sold"]["put"]["bid"] == 9
        await cb.step(ts(17, 31, 5)); assert "settle" not in await bot["db"][cb.COLL].find_one({"_id": D.isoformat()})                  # no price yet: ask again
        bot["settle"] = 48900.0
        await cb.step(ts(17, 32)); await asyncio.sleep(0)
        j = (await cb.dashboard(ts(17, 33)))["journal"][0]
        assert j["status"] == "closed" and j["rule_net"] == 0
        fees = (0.035 * 9 + 0.0001 * 48800 * 0 + 0.035 * 60 + 2 * 0.035 * 2.1 + min(0.0001 * 48900, 0.035 * 100)) * 1.18
        assert abs(j["net"] - (9 + 60 - 100 - 2 * 2.1 - fees) * 2.049) < 0.02
        assert [k for k, _ in bot["told"]] == [f"closing-{D}-signal", f"closing-{D}-closed"]
    run(go())


def test_a_skipped_day_and_a_missed_day(bot):
    async def go():
        bot["chain"] = chain(6, 60)
        for t in (ts(17, 1), ts(17, 2), ts(17, 3)):
            await cb.step(t); await asyncio.sleep(0)
        doc = await bot["db"][cb.COLL].find_one({"_id": D.isoformat()})
        assert doc["status"] == "skipped" and "sold" not in doc and "wings" not in doc and bot["told"][0][1].endswith("SKIP today")
        e = date(2026, 12, 29); bot["chain"] = None
        await cb.step(ts(17, 1, 0, e)); await cb.step(ts(17, 3, 0, e))
        bot["chain"] = chain(); await cb.step(ts(17, 3, 30, e))                    # Delta is back after the sale: no signal is made up afterwards
        doc = await bot["db"][cb.COLL].find_one({"_id": e.isoformat()})
        assert doc["status"] == "missed" and "signal" not in doc
    run(go())


def test_nothing_before_the_first_day_and_settings(bot):
    async def go():
        f = date(2026, 12, 26)
        await cb.step(ts(17, 1, 0, f)); assert await bot["db"][cb.COLL].count_documents({}) == 0
        for bad in ({"capital": 10}, {"leverage": 500}, {"capital": "x"}, {"enabled": 1}, {}, {"put_min": 1}):
            with pytest.raises(ValueError):
                await cb.save_settings(bad, "t")
        await cb.save_settings({"capital": 5000, "enabled": False}, "t")
        await cb.step(ts(17, 1)); assert (await cb.settings())["capital"] == 5000 and await bot["db"][cb.COLL].count_documents({}) == 0
    run(go())


def test_it_cannot_place_an_order():
    src = open(os.path.join(os.path.dirname(os.path.abspath(cb.__file__)), "closing.py")).read()
    assert not re.search(r"import (delta_broker|broker_keys|autotrade|straddle|optbot|real_account)", src) and "api_key" not in src and ".post(" not in src
    import optpicks as op
    assert op.PUT_MIN == 18.0 and op.STRATS["SSTR"]["entry"] == (17, 6)          # Option Picks is untouched
