"""The sign-in page's public BTC price (owner, 24 Dec 2026): the only data given without a sign-in, so these tests pin what it may hold."""
import asyncio
import json
import time

import pubprice as pp


def fresh(monkeypatch, candles=None, ticker=None):
    import optpicks as op
    calls = {"n": 0}
    monkeypatch.setattr(pp, "_C", {"at": 0.0, "v": None, "cat": 0.0, "h": [], "d": []})
    monkeypatch.setattr(pp, "_LOCK", asyncio.Lock())

    async def c(sym, res, s, e):
        step = 3600 if res == "1h" else 86400
        now = int(time.time()) // step * step
        return {now - i * step: (100.0, 111.0, 89.0, 100.0 + (0 if i else 5), 9.0) for i in range(200 if res == "1h" else 34)}

    async def j(path):
        calls["n"] += 1
        if ticker == "down":
            raise RuntimeError("Delta did not answer")
        return {"result": {"close": 110.0, "mark_price": 109.0}}
    monkeypatch.setattr(op, "candles", candles or c)
    monkeypatch.setattr(op, "_json", j)
    return calls


def test_it_holds_public_market_facts_and_nothing_else(monkeypatch):
    calls = fresh(monkeypatch)

    async def go():
        a = await asyncio.gather(*(pp.view() for _ in range(30)))
        return a[0]
    v = asyncio.run(go())
    assert calls["n"] == 1                                                                        # 30 visitors, one question to Delta
    assert set(v) == {"price", "high24", "low24", "chg1", "chg7", "chg30", "candles", "event", "source", "server_ts"}
    assert v["price"] == 110.0 and (v["high24"], v["low24"]) == (111.0, 89.0) and v["chg1"] == v["chg7"] == v["chg30"] == 0.1 and len(v["candles"]) == 72 and len(v["candles"][0]) == 5
    text = json.dumps(v)
    for w in ("Strangle", "Fly", "Picks", "Plan", "market type", "Down", "paper", "fund", "admin", "@"):
        assert w not in text, w


def test_the_last_good_price_stays_when_delta_is_away(monkeypatch):
    fresh(monkeypatch, ticker="down")
    assert asyncio.run(pp.view()) is None                                                         # nothing yet: the page says so, the sign-in works
    monkeypatch.setitem(pp._C, "v", {"price": 1.0}); monkeypatch.setitem(pp._C, "at", 0.0)
    monkeypatch.setattr(pp, "_LOCK", asyncio.Lock())
    assert asyncio.run(pp.view())["price"] == 1.0


def test_changes_and_the_next_event():
    rows = [[i * 86400, 0, 0, 0, 100.0 + i] for i in range(40)]
    assert pp.change(280.0, rows, 30, 39 * 86400) == round(280 / 109 - 1, 5) and pp.change(280.0, rows, 60, 39 * 86400) is None and pp.change(None, rows, 1, 1) is None
    e = [{"title": "Old", "time": "2026-12-01T10:00:00Z", "impact": "HIGH"}, {"title": "Small", "time": "2026-12-25T10:00:00Z", "impact": "LOW"}, {"title": "Day only", "time": "2026-12-26T00:00:00Z", "impact": "HIGH", "date_only": True},
         {"title": "Later", "time": "2027-01-10T10:00:00Z", "impact": "CRITICAL"}, {"title": "FOMC Minutes", "time": "2026-12-30T19:00:00Z", "impact": "HIGH"}, {"title": "Broken", "time": "soon", "impact": "HIGH"}]
    now = 1798110000
    assert pp.next_event(e, now) == {"title": "FOMC Minutes", "ts": 1798657200} and pp.next_event([], now) is None


def test_it_is_the_only_new_open_door():
    """No sign-in needed for the price; the pages' data still refuse a visitor."""
    from test_access_control import load_server
    server = load_server()
    from fastapi.testclient import TestClient
    c = TestClient(server.app, raise_server_exceptions=False)
    assert c.get("/api/public/btc").status_code in (200, 503)
    for path in ("/api/fund", "/api/solo", "/api/board", "/api/home/charts", "/api/deskline", "/api/events", "/api/market"):
        assert c.get(path).status_code == 401, path
