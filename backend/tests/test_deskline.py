"""The desk line under the top bar (owner, 23 Dec 2026): the next entries that will trade, what is open, system health.
It reads what the site already holds and decides nothing; users get the market type only."""
import asyncio
import importlib
import os
import sys

import pytest

pytest.importorskip("mongomock_motor")
import motor.motor_asyncio as mm  # noqa: E402
from mongomock_motor import AsyncMongoMockClient  # noqa: E402

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "test_db")
run = lambda c: asyncio.new_event_loop().run_until_complete(c)


@pytest.fixture()
def dl(monkeypatch):
    monkeypatch.setattr(mm, "AsyncIOMotorClient", lambda *a, **k: AsyncMongoMockClient())
    sys.modules.pop("deskline", None)
    return importlib.import_module("deskline")


def test_the_next_entries_are_the_ones_that_will_trade(dl):
    rows = [{"name": "Option Picks", "ts": 1000, "time": "17:10", "day": "today", "state": "run"},
            {"name": "One Trade Plan", "ts": 500, "time": "12:30", "day": "today", "state": "no", "trade": None},            # this market type has no trade at that check
            {"name": "One Trade Plan", "ts": 2000, "time": "23:30", "day": "today", "state": "run", "trade": "Down Strangle"},
            {"name": "Saturday Fly", "ts": 3000, "time": "21:30", "day": "Fri 25 Dec", "state": "paused"},
            {"name": "Option Picks", "ts": 90, "time": "17:10", "day": "yesterday", "state": "run"},                          # already past
            {"name": "Option Picks", "ts": 5000, "time": "17:10", "day": "tomorrow", "state": "run"}]
    nx = dl.upcoming(rows, now_ts=100)
    assert [(x["name"], x["time"], x["what"]) for x in nx] == [("Option Picks", "17:10", None), ("One Trade Plan", "23:30", "Down Strangle")]
    assert nx[0]["to"] == "/option-picks" and nx[1]["to"] == "/solo-plan" and nx[0]["ts"] == 1000
    assert dl.upcoming(rows, now_ts=100, n=1)[0]["name"] == "Option Picks" and dl.upcoming([], 0) == [] and dl.upcoming(rows, now_ts=9999) == []


def test_open_trades_and_health_counts(dl):
    cards = [{"name": "Option Picks", "to": "/option-picks", "today": {"status": "OPEN", "net": 12.5}}, {"name": "Elite 4 Edge", "to": "/elite-4-edge", "today": {"status": "open", "net": -3.0}},
             {"name": "Saturday Fly", "to": "/saturday-sl2x", "today": {"status": "closed", "net": -59.51}}, {"name": "One Trade Plan", "to": "/solo-plan", "today": {"status": "not yet"}}, {"name": "x", "to": "/x"}]
    assert dl.open_now(cards) == [{"name": "Option Picks", "to": "/option-picks", "net": 12.5}, {"name": "Elite 4 Edge", "to": "/elite-4-edge", "net": -3.0}] and dl.open_now(None) == []
    h = dl.health([{"name": "Delta", "status": "OK"}, {"name": "News", "status": "PARTIAL"}, {"name": "OKX", "status": "STALE"}, {"name": "Macro", "status": "LATE"}],
                  [{"name": "Signal engine", "status": "OK"}, {"name": "Fund Manager", "status": "WAITING"}, {"name": "Flush Short", "status": "ERROR"}])
    assert h == {"ok": 3, "total": 7, "problems": ["OKX", "Flush Short"], "late": ["Macro"], "waiting": 1}


def test_users_get_the_market_type_only(dl, monkeypatch):
    async def summary(admin, hidden=frozenset()):
        return {"market": {"type": "Down", "chg30": -0.231, "btc": 46000.0}, "cards": [{"name": "Option Picks", "to": "/option-picks", "today": {"status": "OPEN", "net": 5.0}}]}

    async def decision(now=None, *a, **k):
        return {"rows": [{"name": "One Trade Plan", "ts": now.timestamp() + 600, "time": "23:30", "day": "today", "state": "run", "trade": "Down Strangle"}]}
    monkeypatch.setattr(dl.home, "summary", summary)
    monkeypatch.setattr(dl.solo, "decision", decision)
    monkeypatch.setattr(dl.datahealth, "feeds", lambda admin: [{"name": "Delta", "status": "OK"}])
    monkeypatch.setattr(dl.datahealth, "engines", lambda hidden=frozenset(): [{"name": "Option Picks", "status": "OK"}])
    async def nothing():
        return frozenset()
    monkeypatch.setattr(dl.showing, "hidden", nothing)
    u = run(dl.line(False))
    assert set(u) == {"market", "paper_only", "server_ts"} and u["market"] == {"type": "Down", "chg30": -0.231}          # no entry times, no open trades, no system names
    a = run(dl.line(True))
    assert a["market"]["type"] == "Down" and a["open"] == [{"name": "Option Picks", "to": "/option-picks", "net": 5.0}] and a["health"]["ok"] == 2 and a["health"]["total"] == 2
    assert a["next"][0]["name"] == "One Trade Plan" and a["next"][0]["what"] == "Down Strangle" and all(x["ts"] > a["server_ts"] for x in a["next"])
    assert len(a["next"]) == 2 and a["next"][1]["name"] in ("Option Picks", "Saturday Fly")                              # the board's own timetable follows
    # cached: a second call within the TTL does not read again

    async def boom(*a, **k):
        raise AssertionError("read again inside the TTL")
    monkeypatch.setattr(dl.home, "summary", boom)
    assert run(dl.line(True))["open"] == a["open"] and run(dl.line(False))["market"] == u["market"]

    # the plan's decision failing (no market type yet after a restart) does not take the line away
    async def fail(*a, **k):
        raise RuntimeError("no market yet")
    monkeypatch.setattr(dl.home, "summary", summary)
    monkeypatch.setattr(dl.solo, "decision", fail)
    dl._CACHE["admin"] = (0.0, None)
    b = run(dl.line(True))
    assert b["open"] and b["health"]["total"] == 2 and all(x["name"] != "One Trade Plan" for x in b["next"])
