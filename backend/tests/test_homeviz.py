"""The Dashboard's charts (owner, 23 Dec 2026): read-only, admin only, and the same money as the strategies' own pages."""
import asyncio
import importlib
import inspect
import os
import sys
import time

import pytest

pytest.importorskip("mongomock_motor")
import motor.motor_asyncio as mm  # noqa: E402
from mongomock_motor import AsyncMongoMockClient  # noqa: E402

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "test_db")
run = lambda c: asyncio.new_event_loop().run_until_complete(c)


@pytest.fixture()
def hv(monkeypatch):
    monkeypatch.setattr(mm, "AsyncIOMotorClient", lambda *a, **k: AsyncMongoMockClient())
    m = importlib.import_module("homeviz")
    base = AsyncMongoMockClient()["ci"]                                  # one fresh book for every module that reads it
    import board, elite, fundmgr, optpicks, satpaper, solo  # noqa: E401
    for x in (m, board, elite, fundmgr, optpicks, satpaper, solo):
        if hasattr(x, "db"):
            monkeypatch.setattr(x, "db", base)
    m._CACHE.update(at=0.0, v=None)
    return m


S = lambda typ, k, px, q=1.0: {"side": "SELL", "type": typ, "k": k, "price": px, "qty": q}
B = lambda typ, k, px, q=1.0: {"side": "BUY", "type": typ, "k": k, "price": px, "qty": q}


def test_payoff_of_a_short_straddle(hv):
    g = hv.payoff([S("P", 47200, 30, 2.0), S("C", 47200, 40, 2.0)], 47250)
    assert g["breakeven"] == [47130.0, 47270.0] and g["best"] == 140.0 and g["strikes"] == [47200]     # 70 a BTC, 2 BTC
    by = dict(map(tuple, g["points"]))
    assert by[47200] == 140.0 and g["points"][0][1] < 0 > g["points"][-1][1] and g["points"][0][0] < 47250 < g["points"][-1][0]


def test_payoff_with_wings_is_capped_and_a_stopped_leg_is_locked_in(hv):
    g = hv.payoff([S("P", 47000, 500), S("C", 47000, 500), B("P", 44650, 50), B("C", 49350, 50)], 47000)
    by = dict(map(tuple, g["points"]))
    assert by[47000] == 900.0 and by[44650] == by[49350] == g["points"][0][1] == g["points"][-1][1] == -1450.0 and g["breakeven"] == [46100.0, 47900.0]
    # Option Picks: the call was bought back at 2x (a loss of 40), the put is still open: it can earn at most 30 - 40
    g = hv.payoff([S("P", 47200, 30)], 47400, fixed=-40.0)
    assert g["best"] == -10.0 and g["breakeven"] == []
    assert hv.payoff([], 47000) is None and hv.payoff([S("P", 1, 1)], None) is None


def test_open_option_picks_legs_at_the_page_size(hv):
    sizing = {"put_capital": 2000.0, "put_leverage": 25.0, "call_capital": 2000.0, "call_leverage": 25.0}
    t = {"price": 50000.0, "legs": [{"side": "SELL", "type": "P", "sym": "P-1", "k": 50000, "fill": 30.0, "stop": 60.0}, {"side": "SELL", "type": "C", "sym": "C-1", "k": 50000, "fill": 20.0, "exit_price": 40.0, "exit": "Stop"}]}
    legs, fixed = hv.picks_shape(t, sizing)
    assert len(legs) == 1 and legs[0]["qty"] == 1.0 and legs[0]["type"] == "P" and fixed == -20.0


def test_a_missing_wing_price_gives_no_graph(hv):
    d = {"qty": 1.0, "legs": [["P-1", 46000, "P"]], "wings": [{"k": 44000, "type": "P", "qty": 1.0}], "rule": {"fills": [100.0], "wing_marks": [None]}}
    assert hv.solo_shape(d) is None and hv.solo_shape({"legs": [], "rule": {}}) is None
    d["rule"]["wing_marks"] = [10.0]
    legs = hv.solo_shape(d)
    assert [x["side"] for x in legs] == ["SELL", "BUY"] and legs[1]["price"] > 10.0
    assert hv.fly_shape({"lots": 100, "rule": {"fills": [1, None, 1, 1]}, "legs": [[-1, "a", 1, "P"]] * 4}) is None


def test_timeline_blocks_are_cut_to_the_window(hv):
    now = 1_000_000
    tr = [{"s": "picks", "in": now - 3600, "out": now - 2400, "net": 5.0, "label": "x"}, {"s": "fly", "in": now - 90 * 3600, "out": now - 80 * 3600, "net": 1.0, "label": "old"}]
    op = [{"s": "solo", "in": now - 50 * 3600, "end": now + 3600, "pnl": 2.0, "title": "t"}]
    co = [{"s": "picks", "ts": now + 7200, "end_ts": now + 8400, "name": "Option Picks"}, {"s": "fly", "ts": now + 40 * 3600, "end_ts": now + 60 * 3600, "name": "Saturday Fly"}]
    b = hv.blocks(now, tr, op, co)
    assert [(x["s"], x["state"]) for x in b["blocks"]] == [("picks", "done"), ("solo", "open"), ("picks", "next")]
    assert b["blocks"][1]["a"] == b["from"] == now - 12 * 3600 and b["blocks"][1]["b"] == now + 3600


def test_the_whole_answer_from_the_stored_paper_trades(hv, monkeypatch):
    async def go():
        import board
        import satpaper as sp
        import solo
        db = hv.db
        t = int(time.time())
        await db[solo.COLL].insert_one({"_id": "a", "status": "closed", "name": "Down Strangle", "expiry": "2026-12-24", "rule": {"entry_ts": t - 9000, "exit_ts": t - 8000, "net": 31.239}})
        await db[solo.COLL].insert_one({"_id": "b", "status": "open", "name": "Down Strangle", "expiry": "2026-12-25", "rule": {"entry_ts": t - 60}})
        await db[sp.COLL].insert_one({"_id": "2026-12-19", "status": "closed", "expiry": "2026-12-19", "rule": {"net": -59.51, "exit_ts": 1797681600}})
        await db.elite_trades.insert_one({"_id": "e1", "status": "CLOSED", "mode": "PAPER", "wb": "P&L #1", "side": "LONG", "entry_t": t - 500, "exit_t": t - 400, "net": -20.0})
        await db.elite_trades.insert_one({"_id": "e2", "status": "CLOSED", "mode": "TESTNET", "wb": "P&L #1", "side": "LONG", "entry_t": t - 300, "exit_t": t - 200, "net": 999.0})

        async def fake():
            return {"market": {"btc": 47000.0}, "running": [], "coming": [{"name": "Option Picks", "to": "/option-picks", "ts": t + 600, "end_ts": t + 1800, "time": "17:10", "day": "today", "state": "run"},
                                                                         {"name": "One Trade Plan", "to": "/solo-plan", "ts": t + 900, "end_ts": t + 9000, "state": "no"}]}
        monkeypatch.setattr(board, "board", fake)
        import showing
        monkeypatch.setattr(showing, "db", db); showing.forget()
        v = await hv.view()
        assert {(x["s"], x["net"]) for x in v["trades"]} == {("solo", 31.24), ("fly", -59.51)}                        # Elite 4 Edge works in the background: not shown
        await db.elite_trades.insert_one({"_id": "e0", "status": "CLOSED", "mode": "PAPER", "wb": "Row 9", "side": "LONG", "entry_t": t - 700, "exit_t": t - 600, "net": 1020.0})
        showing.forget(); hv._CACHE.update(at=0.0, v=None)                                                                  # +$1,000 after fees: it is back
        v = await hv.view()
        assert {(x["s"], x["net"]) for x in v["trades"]} == {("solo", 31.24), ("fly", -59.51), ("elite", -20.0), ("elite", 1020.0)}      # an open trade has no result yet; a testnet trade is not paper
        assert [x["out"] for x in v["trades"]] == sorted(x["out"] for x in v["trades"])
        assert [x["s"] for x in v["coming"]] == ["picks"] and v["open"] == [] and v["paper_only"] is True            # a check that will not trade is not "coming"
        assert set(v["capital"]) == set(hv.KEYS) and all(c > 0 for c in v["capital"].values())
        assert any(x["state"] == "next" for x in v["timeline"]["blocks"])
    run(go())


def test_it_only_reads(hv):
    src = inspect.getsource(hv)
    assert not [w for w in ("insert_", "update_", "delete_", "replace_one", "place_order", ".post(") if w in src]


def test_the_endpoint_is_admin_only():
    src = open(os.path.join(os.path.dirname(os.path.dirname(__file__)), "server.py")).read()
    assert '@api.get("/home/charts")\nasync def home_charts(u=Depends(admin_user)):' in src
