"""The skipped trades followed in the background (owner, 2 Jan 2027): the same answer as a real trade, and never counted as one. The Saturday Fly's are in test_satpaper.py, Option Picks' in test_skipdays.py."""
import asyncio
import json
import os
from datetime import datetime

import pytest

import solo
import soloskip
from test_solo import CFG, Market, T_CLOSE, T_LATE, T_NIGHT, T_RANGE, T_UP, THU, day_put_marks, engine, strangle_marks
from test_flush import fl  # noqa: F401  (the Flush Short fixture)

IST = solo.IST
at = lambda t: datetime.fromtimestamp(t, IST)


def both(monkeypatch, m, check, te, t_mid, t_end, off, docs=()):
    """The check as the bot decides it (skipped) and followed by soloskip; then the same check with the rule that said no taken away. Returns (skipped document, its shadow on the way, the real trade)."""
    fake = engine(monkeypatch, m)
    monkeypatch.setattr(solo, "settings", _cfg)

    async def skipped():
        m.now = te + 61
        d = await solo.check_step(THU, check, te + 61, list(docs), CFG)
        m.now = t_mid
        await soloskip.follow(at(t_mid))
        mid = await fake[solo.COLL].find_one({"_id": d["_id"]})
        m.now = t_end
        await soloskip.follow(at(t_end))
        return d, mid, await fake[solo.COLL].find_one({"_id": d["_id"]})
    d, mid, end = asyncio.run(skipped())
    with monkeypatch.context() as mk:
        fake2 = engine(mk, m)
        off(mk)

        async def real():
            for t in (te + 61, t_mid, t_end):
                m.now = t
                r = await solo.check_step(THU, check, t, [x async for x in fake2[solo.COLL].find({})], CFG)
            return r
        r = asyncio.run(real())
    return d, mid, end, r


async def _cfg():
    return CFG


def same(end, r):
    s = end["shadow"]
    assert end["status"] == "no trade" and "legs" not in end and "rule" not in end and "qty" not in end        # it stays a check without a trade
    assert r["status"] == "closed" and s["status"] == "closed"
    for k in ("legs", "qty", "wings", "jump", "part", "take", "hold", "close_at", "spot", "kind"):
        assert s[k] == r[k], k
    for k in ("net", "net_btc", "exit", "exit_ts", "credit", "fees_in", "wing_cost"):
        assert s["rule"][k] == r["rule"][k], k


def test_a_skipped_check_ends_like_the_real_trade(monkeypatch):
    # a wild night: the Night Strangle reaches its 50% target at 02:15
    m = Market(0.01); m.dvol = 75.0; strangle_marks(m, later=T_NIGHT + 9000)
    d, mid, end, r = both(monkeypatch, m, "night", T_NIGHT, T_NIGHT + 3600, T_NIGHT + 4 * 3600, lambda mk: mk.setattr(solo, "WILD", 999.0))
    assert d["reason"] == "wild" and mid["shadow"]["status"] == "open" and mid["shadow"]["rule"]["pnl_now_btc"] is not None
    v = soloskip.view(mid)
    assert v["net_btc"] is None and v["now_btc"] is not None and v["status"] == "open"
    same(end, r)
    v = soloskip.view(end)
    assert (v["reason"], v["name"], v["exit"], v["live"], v["status"]) == ("wild", "Night Strangle", "Take 50%", True, "closed") and v["net_btc"] == pytest.approx(r["rule"]["net_btc"], abs=1e-4) and v["entry_ist"] == "2026-12-23 23:30"
    # a strangle that pays too little
    m = Market(0.01); strangle_marks(m); m.set("P-BTC-43200", (0, 20.0))
    d, mid, end, r = both(monkeypatch, m, "night", T_NIGHT, T_UP, T_CLOSE + 120, lambda mk: mk.setattr(solo, "CHEAP", 0.0))
    assert d["reason"] == "cheap"; same(end, r)
    # an Up morning after a fall; BTC near its 3-day high: half the lots
    m = Market(0.08, p24=46200.0); m.high = 45100.0; day_put_marks(m)
    d, mid, end, r = both(monkeypatch, m, "up", T_UP, T_RANGE, T_CLOSE + 120, lambda mk: mk.setattr(solo, "FALL", -1.0))
    assert d["reason"] == "fall" and end["shadow"]["part"] == 0.5; same(end, r)


def test_a_taken_seat_and_the_1655_close(monkeypatch):
    m = Market(0.01); day_put_marks(m); m.set("P-BTC-44800", (0, 300.0), (T_RANGE + 3600, 150.0))
    holder = {"_id": "x", "expiry": THU.isoformat(), "check": "up", "slot": "solo_up", "status": "open", "kind": "day_up", "name": "Day Put: Up", "rule": {"entry_ts": T_UP}, "close_at": T_CLOSE}
    d, mid, end, r = both(monkeypatch, m, "range", T_RANGE, T_RANGE + 1800, T_CLOSE + 120, lambda mk: None, docs=[holder])
    assert d["reason"] == "seat"; same(end, r)
    m = Market(-0.08); m.dvol = 80.0; strangle_marks(m)                                     # a Down Strangle not at its target is bought back at 16:55, at the 1-minute prices

    async def late(syms, close, now_ts):
        return {s: {"P-BTC-43200": 20.0, "C-BTC-46800": 8.0}.get(s, 1.0) for s in syms}
    monkeypatch.setattr(solo, "late_marks", late)
    d, mid, end, r = both(monkeypatch, m, "night", T_NIGHT, T_CLOSE + 60, T_LATE + 60, lambda mk: mk.setattr(solo, "WILD", 999.0))
    assert mid["shadow"]["status"] == "open" and end["shadow"]["rule"]["exit"] == "Close 16:55"; same(end, r)


def test_no_trade_in_this_market_is_not_a_skip_and_nothing_counts_one(monkeypatch):
    m = Market(0.08); m.dvol = 75.0; strangle_marks(m); day_put_marks(m)
    fake = engine(monkeypatch, m)
    monkeypatch.setattr(solo, "settings", _cfg)

    async def go():
        m.now = T_RANGE + 61
        a = await solo.check_step(THU, "night", T_RANGE + 61, [], CFG)                         # an Up night has no trade: nothing was skipped
        b = await solo.check_step(THU, "up", T_RANGE + 61, [], CFG)                            # wild: skipped
        m.now = T_CLOSE + 120
        await soloskip.follow(at(T_CLOSE + 120))
        docs = [x async for x in fake[solo.COLL].find({})]
        by = {x["check"]: x for x in docs}
        assert a["reason"] == "market" and "shadow" not in by["night"] and soloskip.view(by["night"]) is None
        assert b["reason"] == "wild" and by["up"]["shadow"]["status"] == "closed"
        assert solo.seat(docs, T_RANGE + 7200) is None                                         # it never holds the seat
        before = dict(by["up"])

        async def boom(*a):
            raise AssertionError("a finished check is not read again")
        monkeypatch.setattr(solo, "_marks", boom)
        await soloskip.follow(at(T_CLOSE + 9000))
        assert await fake[solo.COLL].find_one({"_id": before["_id"]}) == before
    asyncio.run(go())
    gone = {"_id": "y", "expiry": "2026-12-24", "check": "up", "slot": "solo_up", "status": "skipped", "market": "Up", "btc_now": 45000.0, "why": "x"}
    assert soloskip.kind_of(gone) == "day_up" and soloskip.view(gone)["reason"] == "unread" and soloskip.view(gone)["net_btc"] is None
    here = os.path.dirname(solo.__file__)
    for name in ("fundmgr", "optbot", "signals", "sysaudit", "homeviz", "myalerts", "board", "capplan", "results"):
        assert "shadow" not in open(os.path.join(here, f"{name}.py")).read() and "skipped_trades" not in open(os.path.join(here, f"{name}.py")).read(), name


def test_the_skipped_checks_of_the_backtest():
    with open(os.path.join(os.path.dirname(solo.__file__), "solo_history.json")) as f:
        h = json.load(f)
    T = h["skipped_trades"]
    assert len(T) == 298 and {k: sum(t["reason"] == k for t in T) for k in ("cheap", "wild", "fall", "seat")} == {k: len(h[f"skipped_{k}"]) for k in ("cheap", "wild", "fall", "seat")}
    assert {(t["day"], t["kind"], t["why"]) for t in T} == {(s["day"], s["kind"], s["why"]) for k in ("cheap", "wild", "fall", "seat") for s in h[f"skipped_{k}"]}
    taken = {(t["day"], t["kind"]) for t in h["trades"]}
    for t in T:
        assert (t["day"], t["kind"]) not in taken and t["part"] in (0.5, 1.0) and (t["wings"] or t["kind"] in ("night", "down"))                  # a Day Put is never without its wing; for a few cheap strangles of 2024 none was listed with a price
        if t["reason"] == "cheap":
            assert t["credit"] / t["spot"] < solo.CHEAP
        if t["reason"] == "wild":
            assert t["dvol"] >= solo.WILD
    R = soloskip.table([])
    assert len(R) == 298 and R[0]["entry_ist"] >= R[-1]["entry_ist"] and all(r["jump"] is not None and r["net_btc"] is not None and not r["live"] for r in R)
    assert len(solo.backtest_data()["trades"]) == 723                                           # the record itself is as it was
    # a check of the bot after the backtest's last day is added, one before it is not listed twice
    d = {"_id": "a", "check": "night", "slot": "down", "status": "no trade", "reason": "wild", "market": "Down", "btc_now": 48000.0, "why": "w"}
    assert len(soloskip.table([{**d, "expiry": "2027-01-04"}, {**d, "expiry": "2026-12-27"}])) == 299 and soloskip.table([{**d, "expiry": "2027-01-04"}])[0]["live"]


def test_flush_short_reasons_and_shadow(fl, monkeypatch):  # noqa: F811
    import plan_a
    import regime
    from core import db
    ok = {"rsi": 25.0, "stop_atr": 1.0, "t15": "Down", "t1h": "Down", "t4h": "Down"}
    cap = 1_790_000_000 - 1_790_000_000 % 86400 + 4 * 3600                                     # 09:30 IST
    for f, chg, hour, want in ((ok, -0.08, 0, []), (ok, 0.0, 0, ["market"]), ({**ok, "rsi": 30.0}, -0.08, 0, ["rsi"]), ({**ok, "t1h": "Up"}, 0.08, 0, ["market", "trend"]), ({**ok, "stop_atr": 0.5}, -0.08, 0, ["stop"]), (ok, -0.08, -9 * 3600, ["night"])):
        assert fl.missing(cap + hour, f, chg) == want and fl.decide("SHORT", cap + hour, f, chg)[0] == (not want)      # the short words and the rule itself always agree
    assert fl.missing(cap, None, -0.08) is None and fl.missing(cap, ok, None) is None
    rows = [{"signal_id": f"s{i}", "cap_t": cap + i, "captured_ist": regime._ist(cap + i), "model_dir": side, "entry": 50000.0, "model_stop": 50000.0 + (200 if side == "SHORT" else -200), "fill_t": cap + 60, "fill_status": fs, "day_type": "NA"}
            for i, (side, fs) in enumerate((("SHORT", "FILLED"), ("LONG", "FILLED"), ("SHORT", "NOT FILLED")))]
    bars = [{"t": cap + 60 * k, "o": 50000.0, "h": 50010.0, "l": 50000.0 - 20 * k, "c": 50000.0 - 20 * k} for k in range(0, 30)]

    async def candles(a, b):
        return bars

    async def chg(*a):
        return 0.01

    async def none(*a):
        return None
    monkeypatch.setitem(plan_a.STATE, "rows", rows); monkeypatch.setitem(plan_a.STATE, "live_price", 49500.0)
    monkeypatch.setattr(plan_a, "candles", candles); monkeypatch.setattr(fl, "chg30_for", chg); monkeypatch.setattr(fl, "market_now", none)

    async def go():
        for r in rows:
            await db.regime_feat.update_one({"_id": r["signal_id"]}, {"$set": {**ok, "close": 50000.0, "v": regime.FEAT_V}}, upsert=True)
        return (await fl.compute())["data"]
    d = asyncio.run(go())
    by = {r["signal_id"]: r for r in d["rows"]}
    s = by["s0"]["shadow"]
    real = fl.simulate(50000.0, 200.0, cap + 60, bars, 49500.0)
    assert s["missing"] == ["market"] and (s["status"], s["result"], s["net"]) == ("CLOSED", "Target", real["net"]) and "status" not in by["s0"] and "net" not in by["s0"]
    assert "shadow" not in by["s1"] and "shadow" not in by["s2"]                               # a LONG is not its trade, and an entry that never filled made nothing
    assert d["all"]["trades"] == 0 and d["daily"] == []
    import viewer
    assert "shadow" not in json.dumps(viewer.flush_view(d)) and viewer.flush_view(d)["rows"] == []      # users never see it
