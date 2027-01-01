"""Capital Plan (owner, 31 Dec 2026; admin only): leverage from the most to lose, lots, orders. The shares come from the tested trades; nothing is ordered."""
import asyncio
import inspect

import pytest

pytest.importorskip("mongomock_motor")
from fastapi.routing import APIRoute  # noqa: E402

import capplan as cp  # noqa: E402
import closing  # noqa: E402
import satfly  # noqa: E402
import server  # noqa: E402
import solo  # noqa: E402
import ui_prefs  # noqa: E402

BOOK = {"price": 50000.0, "expiry": "2027-01-02", "at": "10:00",
        "legs": {(side, *x): {"k": 1.0, "room": 20000} for k in cp.KEYS for _, _, sold, bought in cp.sizes(k) for side, legs in (("sell", sold), ("buy", bought)) for x in legs}}


def test_the_shares_are_those_of_the_strategy_pages():
    b = solo.BACKTEST
    m = cp.money("solo", b["capital"], cp.TESTED["solo"])
    assert cp.leverage_for("solo", 10) == cp.leverage_for("solo", 30) == cp.TESTED["solo"] and cp.TOP["solo"] == solo.LIMIT * 100
    mid = sorted(solo.row_qty(solo.DEFAULTS, t) * t["nlegs"] * t["spot"] / 4000 / t["part"] for t in solo.backtest_data()["trades"])[361]
    assert mid == pytest.approx(cp.TESTED["solo"], abs=0.06)                                                    # the middle real size of the 723 trades
    assert m["worst"] == pytest.approx(-b["worst"], rel=0.01) and m["fall"] == pytest.approx(b["max_dd"], rel=0.01) and m["month"] == pytest.approx(b["per_month"], rel=0.01)
    p = closing.backtest(8000, 25)["signal"]["stats"]
    m = cp.money("picks", 8000, 25)
    assert m["worst"] == pytest.approx(-p["worst"], rel=0.01) and m["fall"] == pytest.approx(p["max_dd"], rel=0.01) and m["month"] == pytest.approx(p["net"] / 33, rel=0.01) and cp.base("picks")["trades"] == p["trades"]
    f = satfly.overview()["stats"]
    m = cp.money("fly", 4000, 25)
    assert m["worst"] == pytest.approx(-f["worst"], rel=0.01) and m["fall"] == pytest.approx(f["max_dd"], rel=0.01)


def test_crash_by_hand():
    # sold put 99,000 with a put at 96,000 on all the lots: BTC at 90,000 costs 3,000 less the $100 taken in
    assert cp._crash(100000, [("P", 99000)], [("P", 96000, 1.0)], 100) == 2900
    # no protection: the full 9,000; protection on half the lots pays half of 6,000 back
    assert cp._crash(100000, [("P", 99000)], [], 0) == 9000 and cp._crash(100000, [("P", 99000)], [("P", 96000, 0.5)], 0) == 6000
    assert cp._crash(100000, [("C", 120000)], [], 50) == 0                                                      # still earns: no loss
    for k in cp.KEYS:
        assert cp.base(k)["crash"] >= cp.base(k)["worst"] > 0                                                   # no tested trade lost more than the crash test


@pytest.mark.parametrize("key", cp.KEYS)
def test_the_leverage_keeps_the_crash_inside_the_limit(key):
    last = 0
    for lim in range(1, 51):
        x = cp.leverage_for(key, lim)
        assert last <= x <= cp.TESTED[key] and x * cp.base(key)["crash"] <= lim / 100 + 1e-6
        if key == "solo":                                                                                       # its own loss limit, or the same share of every trade's lots
            assert x == pytest.approx(cp.TESTED[key] * min(lim, 10) / 10); last = x
            continue
        assert x * 2 == int(x * 2)
        assert x == cp.TESTED[key] or (x + 0.5) * cp.base(key)["crash"] > lim / 100                             # the largest half step
        last = x


def brute(rows, worse):
    rows = [p for p, q in rows for _ in range(int(q))]
    ref = sum(rows[:cp.FIRST]) / len(rows[:cp.FIRST]); s, best = 0.0, 0
    for i, p in enumerate(rows, 1):
        s += p
        if abs(s / i / ref - 1) <= worse + 1e-12 or i <= cp.FIRST:
            best = i
    return best


@pytest.mark.parametrize("rows,worse", [([(10, 1000), (9.9, 1000), (9, 1000)], .02), ([(31, 72), (29.5, 3000), (29.4, 5000), (20, 9999)], .02), ([(5, 600), (5.2, 1000), (9, 1000)], .1), ([(100, 700)], .02), ([(5, 100), (6, 9000)], .1)])
def test_lots_one_order_can_take(rows, worse):
    assert cp.takes(rows, worse) == pytest.approx(brute(rows, worse), abs=1)
    assert cp.takes([]) == 0


def test_orders_and_limits():
    assert cp.orders(0, 100) == (0, "none") and cp.orders(100, 100) == (1, "one") and cp.orders(101, 100) == (2, "split") and cp.orders(501, 100) == (6, "big")
    assert cp.orders(60000, 10 ** 6) == (None, "big") and cp.orders(5, None) == (None, "unknown") and cp.orders(5, 0)[1] == "big" and cp.orders(11, 100, 10) == (None, "site")
    assert cp.site_limit("picks") == closing.MAX_LOTS and cp.site_limit("solo") is None


def test_the_plan():
    p = cp.plan("solo", 100000, 10, BOOK, {"capital": 8000.0, "leverage": 25.0})
    assert p["crash_pct"] == pytest.approx(0.10) and [r["leverage"] for r in p["rows"]] == [pytest.approx(x, abs=0.01) for x in (3.57, 3.49, 3.78)] and p["type_capital"] == 100000
    assert [r["lots"] for r in p["rows"]] == [pytest.approx(r["leverage"] * 100000 / r["options"] / 50, rel=0.01) for r in p["rows"]]
    assert all(r["room"] == 10000 and r["status"] == "one" for r in p["rows"]) and p["now"]["crash_pct"] == pytest.approx(0.10) and 0 < p["on_delta"] < 100000
    assert [s["leverage"] for s in p["steps"]] == sorted((s["leverage"] for s in p["steps"]), reverse=True)
    h, low = cp.plan("solo", 8000, 5, BOOK, {"capital": 8000.0, "leverage": 2.0}), cp.plan("solo", 8000, 10, BOOK)
    assert h["type_capital"] == 4000 and h["crash"] == 400 and low["crash"] == 800 and h["month"] == pytest.approx(low["month"] / 2, abs=1) and h["now"]["crash_pct"] < 0.10      # 5% = half the lots = half the capital typed there
    # and that is what the plan's own bot would do with half the capital
    t = solo.backtest_data()["trades"][-1]
    assert solo.row_qty({**solo.DEFAULTS, "capital": 4000.0}, t) * t["jump"] <= 400
    assert "type_capital" not in cp.plan("picks", 8000, 20, BOOK)
    none = cp.plan("fly", 4000, 20, None)                                                                       # Delta does not answer: the leverage stays, no lots are invented
    assert none["leverage"] > 0 and {r["status"] for r in none["rows"]} == {"unknown"} and {s["status"] for s in none["steps"]} == {"unknown"}
    assert {r["status"] for r in cp.plan("picks", 250000, 30, BOOK)["rows"]} == {"site"}


def test_admin_only_and_no_order_code():
    r = next(r for r in server.app.routes if isinstance(r, APIRoute) and r.path == "/api/capital-plan")
    assert any(d.call is server.admin_user for d in r.dependant.dependencies) and "/capital-plan" in ui_prefs.PAGES
    src = inspect.getsource(cp)
    assert not any(w in src for w in ("delta_broker", "optbot", "broker_keys", "api-key", "insert_one", "update_one"))


def test_the_book_is_read_once_and_a_silent_delta_is_no_error(monkeypatch):
    import optpicks as op
    n = {"c": 0}

    async def chain(d):
        n["c"] += 1
        return {f"{t}-BTC-{k}-x": {"k": float(k), "type": t, "spot": 50000.0} for t in "PC" for k in range(44000, 57000, 200)}

    async def js(path):
        return {"result": {"buy": [{"price": "10", "size": 30000}], "sell": [{"price": "11", "size": 8000}]}}
    monkeypatch.setattr(op, "chain", chain); monkeypatch.setattr(op, "_json", js); cp._BOOK.clear()
    loop = asyncio.new_event_loop()
    b = loop.run_until_complete(cp.book()); loop.run_until_complete(cp.book())
    assert n["c"] == 1 and b["legs"][("sell", "P", -0.005)] == {"k": 49800.0, "room": 30000} and b["legs"][("buy", "P", -0.05)] == {"k": 47600.0, "room": 8000}

    async def off(d):
        raise RuntimeError("away")
    monkeypatch.setattr(op, "chain", off); cp._BOOK.clear()

    async def cur(key):
        return {"capital": 4000.0, "leverage": 10.0}
    monkeypatch.setattr(cp, "current", cur)
    v = loop.run_until_complete(cp.view("solo", 4000, 20))
    assert v["price"] is None and v["book"] is None and v["leverage"] > 0
    cp._BOOK.clear()
