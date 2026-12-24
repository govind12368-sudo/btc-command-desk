"""Candle Runs and Elite 4 Edge are shown only while their own live paper record earns it (owner, 24 Dec 2026)."""
import asyncio
import os

import pytest

pytest.importorskip("mongomock_motor")
from mongomock_motor import AsyncMongoMockClient  # noqa: E402

import showing  # noqa: E402

BACK = os.path.dirname(os.path.dirname(__file__))


def set_runs(monkeypatch, **kv):
    import runs                     # at the moment of the test: other tests load the module again
    for k, v in kv.items():
        monkeypatch.setitem(runs.STATE, k, v)


def run(c):
    return asyncio.new_event_loop().run_until_complete(c)


@pytest.fixture()
def db(monkeypatch):
    base = AsyncMongoMockClient()["t"]
    monkeypatch.setattr(showing, "db", base)
    set_runs(monkeypatch, data=None)
    showing.forget()
    yield base
    showing.forget()


def test_the_rule():
    assert not showing.earned(0, 0, 0.0) and not showing.earned(11, 4, -665.51) and not showing.earned(7, 2, -1424.47)
    assert showing.earned(30, 10, 1000.0) and not showing.earned(30, 10, 999.99)              # +$1,000 after fees
    assert showing.earned(10, 6, -50.0) and not showing.earned(10, 5, 900.0)                   # or 60% wins


def test_hidden_until_earned_and_hidden_again(db, monkeypatch):
    assert run(showing.hidden()) == {"runs", "elite"}
    set_runs(monkeypatch, data={"totals": {"live": {"closed": 20, "wins": 9, "net": 1200.0}, "full": {"closed": 500, "wins": 480, "net": 9e9}}})
    run(db.elite_trades.insert_many([{"_id": str(i), "status": "CLOSED", "mode": "PAPER", "net": n} for i, n in enumerate((900.0, -400.0, 300.0))]
                                    + [{"_id": "t", "status": "CLOSED", "mode": "TESTNET", "net": 5000.0}, {"_id": "o", "status": "OPEN", "mode": "PAPER", "net": None}]))
    showing.forget()
    assert run(showing.shown()) == {"runs", "elite"}                                           # Elite: 2 of 3 won
    run(db.elite_trades.insert_one({"_id": "x", "status": "CLOSED", "mode": "PAPER", "net": -100.0}))
    set_runs(monkeypatch, data={"totals": {"live": {"closed": 21, "wins": 9, "net": 700.0}}})
    showing.forget()
    assert run(showing.hidden()) == {"runs", "elite"}                                          # 50% wins and +$700; the backtest's own totals never count


def test_never_hidden_while_it_can_send_orders(db):
    run(db.elite_state.insert_one({"_id": "state", "mode": "TESTNET"}))
    assert run(showing.shown()) == {"elite"}


def test_health_lists_a_background_strategy_only_when_it_is_broken(monkeypatch):
    import datahealth
    from core import iso, now_utc
    set_runs(monkeypatch, computed_at=iso(now_utc()), error=None)
    assert "runs" not in {x["key"] for x in datahealth.engines({"runs", "elite"})} and "runs" in {x["key"] for x in datahealth.engines()}
    set_runs(monkeypatch, error="no candles")
    assert "runs" in {x["key"] for x in datahealth.engines({"runs", "elite"})}


def test_the_paper_loops_still_run_and_delta_top_3_is_gone():
    src = open(os.path.join(BACK, "server.py")).read()
    assert "runs.loop()" in src and "elite.loop()" in src and "trio" not in src and "delta-top3" not in src
    assert not os.path.exists(os.path.join(BACK, "trio_history.json"))
