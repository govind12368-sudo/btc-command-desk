"""Closing Bell (owner, 26 Dec 2026): the signal for the owner's own automation. Pinned here: the rule's limits, the clock, the size, the backtest file against the figures of
the Excel, that a signal can never change after it is given, and that the module cannot place an order.
Since 29 Dec 2026 (owner) it is the signal of one trade, Option Picks at 17:03 "secure with profit": three checks, the same size every day, a second look before the sale."""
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
    assert f(9.9, 80)["action"] == "SKIP" and f(10, 50)["action"] == "TRADE"
    assert f(50, 50, 0.849)["action"] == "SKIP" and f(50, 50, 0.85)["action"] == "TRADE"
    assert [f(15, c)["action"] for c in (85, 85.1)] == ["TRADE", "SKIP"] and f(85.1, 15)["action"] == "SKIP"          # the cheaper option: 15% of both, on either side
    assert f(15, 85.1)["why"] == "One side is too small compared with the other" and len(f(50, 50)["checks"]) == 3
    assert {f(p, p)["step"] for p in (12, 32.4, 62.5, 300)} == {1.0}                          # the same size at every premium (half and 1.5 times size ended on 29 Dec 2026)
    assert cb.decide(None, 50, 50, 50, 50000)["action"] == "SKIP" and cb.decide(50, 50, None, None, 50000)["action"] == "SKIP"


def test_lots_and_leverage_for_8000():
    v = cb.look(chain(), 48800.0, {"capital": 8000.0, "leverage": 25.0})
    assert (v["action"], v["step"], v["lots"], v["normal_lots"], v["put"]["k"], v["otm_put"], v["otm_call"], v["put_wing"]["k"], v["call_wing"]["k"]) == ("TRADE", 1.0, 2049, 2049, 48800, 4, 4, 48000, 49600)
    rich = cb.look(chain(70, 70), 48800.0, {"capital": 8000.0, "leverage": 25.0})
    assert rich["step"] == 1.0 and rich["lots"] == 2049 and rich["delta_leverage"] == 30
    for x in (v, rich):                                                          # the margin of both sold options fits in 90% of the capital
        assert 2 * x["lots"] / 1000 * 48800 / x["delta_leverage"] <= 7200
    assert cb.look(chain(5, 80), 48800.0, {"capital": 8000.0, "leverage": 25.0})["lots"] == 0


def test_the_backtest_is_the_excel():
    """The Excel "Option Picks One Trade Plan and Saturday Fly together" (rule), and the order of work a person can follow on Delta (signal), both from the same real prices."""
    b = cb.backtest(4000.0, 25.0)
    r, s = b["rule"]["stats"], b["signal"]["stats"]
    assert (r["trades"], r["wins"]) == (494, 367) and round(r["net"]) == 12007 and round(r["max_dd"]) == 329 and round(r["worst"]) == -215 and round(r["compounded_end"]) == 69680
    assert (s["trades"], s["protection_only"], s["days"]) == (395, 161, 556) and round(s["net"]) == 10265 and s["max_dd"] == 267.5 and round(s["protection_cost"]) == -165
    assert [round(y["net"]) for y in b["rule"]["years"]] == [3060, 5300, 3647]
    for k in ("rule", "signal"):                                                 # every stored net can be worked out again from the row's own facts
        for x in cb.history()[k]:
            pay = max(x["kp"] - x["settle"], 0) + max(x["settle"] - x["kc"], 0) - max(x["wp"] - x["settle"], 0) - max(x["settle"] - x["wc"], 0)
            if not x["sold"]:                                                    # only the protection was bought
                pay, sale = -max(x["wp"] - x["settle"], 0) - max(x["settle"] - x["wc"], 0), 0
            else:
                sale = x["put"] + x["call"]
            assert abs(sale - pay - x["wing_cost"] - x["fees"] - x["net"]) < 0.03, x["day"]
    for x in cb.history()["rule"]:
        assert x["sold"] and x["put"] >= 10 and min(x["put"], x["call"]) / (x["put"] + x["call"]) >= 0.15 - 1e-9


@pytest.fixture()
def bot(monkeypatch):
    db = AsyncMongoMockClient()["t"]
    import optpicks
    monkeypatch.setattr(cb, "db", db)
    monkeypatch.setattr(optpicks, "db", db)
    monkeypatch.setattr(optpicks, "compute", lambda: asyncio.sleep(0))
    run(db.opt_settings.insert_one({"_id": "sizing", "put_capital": 4000.0, "call_capital": 4000.0, "put_leverage": 25.0, "call_leverage": 25.0, "compound": 0.0}))      # one size: Option Picks' own, $8,000 at 25x
    cb.LIVE.clear()
    box = {"chain": chain(), "told": []}

    async def look(d, cfg):
        return cb.look(box["chain"], 48800.0, cfg, await cb.busy(d, 0)) if box["chain"] else None

    async def tell(key, subject, lines):
        box["told"].append((key, subject))

    async def products(d, states="expired"):
        return {"x": {"settle": box.get("settle")}}
    monkeypatch.setattr(cb, "_look", look); monkeypatch.setattr(cb, "_tell", tell); monkeypatch.setattr(optpicks, "products", products)
    box["db"] = db
    return box


def test_a_day_from_signal_to_settlement(bot):
    async def go():
        await cb.step(ts(16, 45))
        assert await bot["db"][cb.COLL].count_documents({}) == 0 and (await cb.dashboard(ts(16, 45)))["live"]["action"] == "TRADE"      # a preview is not a signal
        await cb.step(ts(17, 1))
        d = await cb.dashboard(ts(17, 1, 5)); assert d["today"]["signal"]["lots"] == 2049 and d["phase"] == "signal"
        bot["chain"] = chain(40, 60)                                              # prices move after the signal: the signal stays, and the second look still says trade
        await cb.step(ts(17, 1, 30)); await cb.step(ts(17, 2)); await cb.step(ts(17, 3))
        doc = await bot["db"][cb.COLL].find_one({"_id": D.isoformat()})
        assert doc["signal"]["action"] == "TRADE" and doc["rule"]["action"] == "TRADE" and doc["status"] == "open" and doc["sold"]["put"]["bid"] == 40
        await cb.step(ts(17, 31, 5)); assert "settle" not in await bot["db"][cb.COLL].find_one({"_id": D.isoformat()})                  # no price yet: ask again
        bot["settle"] = 48900.0
        await cb.step(ts(17, 32)); await asyncio.sleep(0)
        j = (await cb.dashboard(ts(17, 33)))["journal"][0]
        assert j["status"] == "closed" and j["rule_net"] == j["net"]
        fees = (0.035 * 40 + 0.035 * 60 + 2 * 0.035 * 2.1 + min(0.0001 * 48900, 0.035 * 100)) * 1.18
        assert abs(j["net"] - (40 + 60 - 100 - 2 * 2.1 - fees) * 2.049) < 0.02
        assert [k for k, _ in bot["told"]] == [f"closing-{D}-signal", f"closing-{D}-closed"]
    run(go())


def test_the_second_look_stops_the_sale(bot):
    """17:03: a check fails after the protection was bought. Nothing is sold; the protection alone is the result, and the owner is told not to sell."""
    async def go():
        await cb.step(ts(17, 1)); await cb.step(ts(17, 2))
        bot["chain"] = chain(9, 60)
        await cb.step(ts(17, 3)); await asyncio.sleep(0)
        doc = await bot["db"][cb.COLL].find_one({"_id": D.isoformat()})
        assert doc["status"] == "kept" and "sold" not in doc and doc["why2"] == "The put is too cheap" and doc["rule"]["action"] == "SKIP"
        assert [s for _, s in bot["told"]][-1] == "Closing Bell: do NOT sell now"
        bot["settle"] = 48900.0
        await cb.step(ts(17, 32)); await asyncio.sleep(0)
        j = (await cb.dashboard(ts(17, 33)))["journal"][0]
        q, ask = 2.049, 2.0 * 1.05
        assert j["status"] == "protection only" and abs(j["net"] + (2 * ask + 2 * 0.035 * ask * 1.18) * q) < 0.02 and j["rule_net"] == 0
    run(go())


def test_no_trade_while_the_money_is_used(bot):
    """One account: the Saturday Fly is held to 17:30 (30 Dec 2026), long after the protection has to be bought. The One Trade Plan is over by 16:55."""
    async def go():
        T = cb.times(D)
        await bot["db"].satpaper_trades.insert_one({"_id": D.isoformat(), "status": "open", "close": None})
        assert await cb.busy(D, 0) == "The Saturday Fly still uses the money until 17:30"
        await bot["db"].satpaper_trades.update_one({"_id": D.isoformat()}, {"$set": {"close": T["settle"] - 1560}})     # a trade kept under the older close: its own time
        await cb.step(ts(17, 1)); doc = await bot["db"][cb.COLL].find_one({"_id": D.isoformat()})
        assert doc["status"] == "skipped" and "17:04" in doc["signal"]["why"]
        await bot["db"].satpaper_trades.update_one({"_id": D.isoformat()}, {"$set": {"status": "closed"}})
        assert await cb.busy(D, 0) is None
        await bot["db"].solo_trades.insert_one({"_id": "a", "expiry": D.isoformat(), "status": "open", "name": "Down Strangle", "close_at": T["settle"] - 1560})
        assert await cb.busy(D, 0) == "The Down Strangle still uses the money until 17:04"                          # a trade kept under an older close: the words name its own time
        import solo
        await bot["db"].solo_trades.update_one({"_id": "a"}, {"$set": {"close_at": solo.close_at("down", D)}})      # the plan's last close since 29 Dec 2026: 16:55, never in the way
        assert await cb.busy(D, 0) is None
        await bot["db"].solo_trades.update_one({"_id": "a"}, {"$set": {"close_at": T["settle"] - 1560}})
        await bot["db"].solo_trades.update_one({"_id": "a"}, {"$set": {"close_at": T["settle"] - 2700}})          # a trade that ends at 16:45 does not block
        assert await cb.busy(D, 0) is None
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
        import optpicks
        assert optpicks.one_size(await optpicks.get_sizing()) == {"capital": 5000.0, "leverage": 25.0}                  # one size for the trade: the same two numbers as Option Picks
        await cb.step(ts(17, 1)); assert (await cb.settings())["capital"] == 5000 and await bot["db"][cb.COLL].count_documents({}) == 0
    run(go())


def test_it_cannot_place_an_order():
    src = open(os.path.join(os.path.dirname(os.path.abspath(cb.__file__)), "closing.py")).read()
    assert not re.search(r"import (delta_broker|broker_keys|autotrade|straddle|optbot|real_account)", src) and "api_key" not in src and ".post(" not in src
    import optpicks as op
    assert op.PUT_MIN == cb.PUT_MIN and op.WING == cb.WING and op.live_entry_t("SSTR", D) == cb.times(D)["sell"]          # one rule in both


# ---------------------------------------------------------------- Lot Calculator tab
BOX = {"capital": 8000, "leverage": 25, "price": 48800, "strike": 48800, "put": 50, "call": 55, "put_mark": 52, "call_mark": 57, "put_wing": 1, "call_wing": 1, "put_wing_strike": 48000, "call_wing_strike": 49600}


def test_the_calculator_agrees_with_the_signal():
    for put, call, share, price in ((50, 55, 0.95, 48800.0), (70, 74, 0.95, 48812.0), (12, 30, 0.9, 48790.0), (7, 60, 0.95, 48800.0), (60, 60, 0.8, 48800.0)):
        c = chain(put, call, share); s = cb.look(c, price, {"capital": 8000.0, "leverage": 25.0})
        r = cb.calc({**BOX, "price": price, "put": put, "call": call, "put_mark": s["put"]["mark"], "call_mark": s["call"]["mark"]}, D)
        assert (r["decision"]["action"], r["decision"]["step"], r["signal_lots"]) == (s["action"], s["step"], s["lots"]) and (r["ok"] == (s["action"] == "TRADE"))
        if r["ok"]:
            assert r["delta_leverage"] == s["delta_leverage"]


def test_the_calculator_agrees_with_the_practice_result():
    r = cb.calc({**BOX, "lots": 1900}, D)
    sold = {"put": {"k": 48800, "bid": 50}, "call": {"k": 48800, "bid": 55}}; wings = {"put": {"k": 48000, "ask": 1}, "call": {"k": 49600, "ask": 1}}
    at = {p["btc"]: p["pnl"] for p in r["curve"]}
    for s in (48000, 48800, 49600):
        assert abs(at[s] - cb.result(sold, wings, 48800, s, D)["net"] * 1.9) < 0.02
    assert round(r["best"]) == 187 and -1360 < r["worst"] < -1330 and -240 < r["stop_loss"] < -215 and r["worst"] == min(p["pnl"] for p in r["curve"])
    lo, hi = r["breakeven"]; assert 48700 < lo < 48710 and 48890 < hi < 48900
    assert abs(r["capital_used"] - (2 * 1.9 * 48800 / r["delta_leverage"] + 1.9 * 2 + r["fees_in"])) < 0.02 and r["own"] and r["signal_lots"] == 2049


def test_the_calculator_says_what_is_wrong():
    assert cb.calc({})["missing"][0] == "the capital" and not cb.calc({})["ok"]
    assert cb.calc({**BOX, "put": None})["missing"] == ["the put bid"] and cb.calc({**BOX, "price": "x"})["missing"] == ["the BTC price"]
    assert cb.calc({**BOX, "put_wing_strike": 49000})["warnings"][0]["level"] == "red"
    skip = cb.calc({**BOX, "put": 5}, D); assert skip["decision"]["action"] == "SKIP" and not skip["ok"] and cb.calc({**BOX, "put": 5, "lots": 200}, D)["ok"]
    assert (cb.calc(BOX, D)["normal_lots"], cb.calc(BOX, D)["delta_leverage"]) == (2049, 30)
    far = cb.calc({**BOX, "put": 365, "call": 445, "put_mark": 367, "call_mark": 447, "put_wing": 160, "call_wing": 156}, D); assert far["stop_loss"] >= far["worst"]
    tight = cb.calc({**BOX, "lots": 2049, "delta_leverage": 25}, D); assert "does not fit" in tight["warnings"][0]["text"]
    assert not cb.calc({**BOX, "lots": 0}, D)["ok"]


def test_the_calculator_shows_tomorrow_after_the_settlement(bot):
    async def go():
        cb._CALC.clear()
        a = await cb.calc_live(ts(12, 0)); assert a["ok"] and a["expiry"] == "2026-12-28" and a["early"] and (a["put"], a["strike"], a["otm_put"]) == (50, 48800, 4)
        cb._CALC.clear(); assert not (await cb.calc_live(ts(16, 50)))["early"]
        cb._CALC.clear(); assert (await cb.calc_live(ts(17, 30)))["expiry"] == "2026-12-29"
        cb._CALC.clear(); bot["chain"] = None; assert not (await cb.calc_live(ts(12, 0)))["ok"]; cb._CALC.clear()
    run(go())
