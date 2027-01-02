"""The big TRADE / SKIP two minutes before a trade (owner, 29 Dec 2026). Pinned here: the moment it appears, that a skip is a skip in every strategy, that it repeats the strategies' own decision, that it shows on
every option page, that the leverage steps are the same on the page and on the server, and that it can place nothing."""
import asyncio
import os
import re
from datetime import date, datetime

import pytest

pytest.importorskip("mongomock_motor")
from mongomock_motor import AsyncMongoMockClient  # noqa: E402

import closing as cb  # noqa: E402
import satpaper as sp  # noqa: E402
import tradecall as tc  # noqa: E402

run = lambda c: asyncio.new_event_loop().run_until_complete(c)
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "..", "frontend", "src")
D = date(2026, 12, 30)
ts = lambda h, m, s=0: int(datetime(D.year, D.month, D.day, h, m, s, tzinfo=tc.IST).timestamp())


def test_the_two_minutes():
    T = 1_800_000_000
    assert tc.BEFORE == 120 and [tc.stage(x, T) for x in (T - 121, T - 120, T - 1, T, T + tc.SHOW - 1, T + tc.SHOW)] == ["wait", "call", "call", "now", "now", "over"]


@pytest.fixture()
def picks(monkeypatch):
    import optpicks
    db = AsyncMongoMockClient()["t"]
    monkeypatch.setattr(cb, "db", db); monkeypatch.setattr(optpicks, "db", db)
    monkeypatch.setitem(__import__("sys").modules, "closing", cb)
    cb.LIVE.clear()
    o = lambda k, b, a: {"k": float(k), "bid": b, "ask": a, "mark": b}
    view = {"action": "TRADE", "why": "All three checks pass", "lots": 1024, "normal_lots": 1024, "delta_leverage": 30, "price": 48800.0, "checks": [], "put": o(48800, 60, 61), "call": o(48800, 55, 56),
            "put_wing": o(48000, 1, 1.2), "call_wing": o(49600, 1, 1.2)}

    async def look(d, cfg):
        return view
    monkeypatch.setattr(cb, "_look", look); tc._EARLY.clear()
    return db, view


def test_option_picks_from_the_signal_to_the_second_look(picks):
    db, view = picks
    key = D.isoformat()

    async def go():
        c = await tc.picks(ts(12, 0))
        assert c["stage"] == "wait" and c["action"] is None and c["ts"] == ts(17, 3) and not c["final"]
        assert [(x["side"], x["k"], x["lots"]) for x in c["legs"]] == [("BUY", 48000.0, 1024), ("BUY", 49600.0, 1024), ("SELL", 48800.0, 1024), ("SELL", 48800.0, 1024)]      # hours before: the lots, but no TRADE or SKIP
        cb.LIVE.update(day=key, at=ts(16, 40), view=view)
        c = await tc.picks(ts(16, 40))
        assert (c["stage"], c["action"], c["final"]) == ("wait", "TRADE", False)
        await db[cb.COLL].insert_one({"_id": key, "status": "signal", "signal": view})
        c = await tc.picks(ts(17, 1, 1))
        assert (c["stage"], c["action"], c["final"]) == ("call", "TRADE", True)
        assert [x["t"] for x in c["do"]] == ["17:02", "17:03", "17:30"] and "the 48,000 put (1,024 lots) and the 49,600 call (1,024 lots)" in c["do"][0]["x"] and "Still TRADE: sell the 48,800 put" in c["do"][1]["x"]
        await db[cb.COLL].update_one({"_id": key}, {"$set": {"status": "kept", "why2": "The put is too cheap"}})      # 17:03: a check fails
        c = await tc.picks(ts(17, 3, 5))
        assert (c["stage"], c["action"], c["stop"], c["why"]) == ("now", "SKIP", True, "The put is too cheap") and c["do"][0]["x"].startswith("Do NOT sell")
        await db[cb.COLL].update_one({"_id": key}, {"$set": {"status": "open", "sold": {"put": {}, "call": {}}}})
        c = await tc.picks(ts(17, 3, 5))
        assert c["action"] == "TRADE" and c["do"][0]["t"] == "Now"
        await db[cb.COLL].replace_one({"_id": key}, {"status": "skipped", "signal": {**view, "action": "SKIP", "why": "The Saturday Fly still uses the money until 17:04", "lots": 0}})
        c = await tc.picks(ts(17, 1, 30))
        assert c["action"] == "SKIP" and "delete both before 17:02" in c["do"][0]["x"] and "17:04" in c["why"]
        assert (await tc.picks(ts(17, 10)))["ts"] == ts(17, 3) + 86400                                                   # seven minutes later: tomorrow
    run(go())


def row(**k):
    return {"name": "One Trade Plan", "to": "/solo-plan", "ts": ts(9, 30), "title": "Day Put: Up: Sell the put 0.5% below BTC, buy the put 3% lower", "trade": "Day Put: Up", "pick": "day_up", "state": "run", "why": "Up market and the seat is free: Day Put: Up",
            "figures": {"lines": [{"side": "SELL", "type": "PUT", "strike": 48600.0, "price": 200.0, "lots": 820}, {"side": "BUY", "type": "PUT", "strike": 47200.0, "price": 20.0, "lots": 820}]}, **k}


def test_one_trade_plan_and_the_fly():
    c = tc.from_row("solo", row(), ts(9, 28))
    assert (c["stage"], c["action"], c["clock"], c["lots"]) == ("call", "TRADE", "09:30", 820)
    assert c["pick"] == "day_up"                                                                                         # the page works out the lots with this trade's own part of the leverage
    assert [x["x"].split(" ")[0] for x in c["do"][:2]] == ["Buy", "Sell"]                                                # the protection first
    c = tc.from_row("solo", row(state="no", pick=None, trade=None, title="09:30 check", why="Down market: no day trade", figures=None), ts(9, 28))
    assert c["action"] == "SKIP" and c["why"] == "Down market: no day trade" and c["do"][0]["x"].startswith("Do not open a trade")
    assert tc.from_row("solo", row(), ts(9, 28), seat_open=True)["action"] == "SKIP"                                     # one trade at a time
    assert tc.from_row("solo", row(), ts(9, 0), seat_open=True)["action"] == "TRADE"                                     # half an hour earlier it can still close by its target
    assert tc.from_row("solo", row(state="unknown", why="No BTC price yet"), ts(9, 28))["action"] is None
    f = {"name": "Saturday Fly", "to": "/saturday-sl2x", "ts": ts(21, 30), "title": "Sell the put and the call at BTC's price, with wings", "why": "x"}
    assert tc.from_row("fly", {**f, "state": "no"}, ts(21, 28))["do"][0]["x"].startswith("Do not trade the Saturday Fly this week")
    assert any("17:30" in x["x"] and "nothing to close" in x["x"] and "Skip Option Picks" in x["x"] for x in tc.from_row("fly", {**f, "state": "run"}, ts(21, 28))["do"])


def test_it_is_on_every_option_page():
    for page, s in (("OptionPicks.jsx", "picks"), ("SoloPlan.jsx", "solo"), ("SaturdaySL2x.jsx", "fly"), ("ClosingBell.jsx", "closing"), ("StrategyBoardPage.jsx", "all")):
        t = open(os.path.join(SRC, "pages", page)).read()
        assert f'<TradeCall s="{s}"' in t, page
        if s != "all":
            assert f'<OneSizeBar s="{s}"' in t and "ViewSizeBar" not in t, page                                          # one capital and one leverage
    call = open(os.path.join(SRC, "components", "desk", "TradeCall.jsx")).read()
    css = open(os.path.join(SRC, "index.css")).read()
    assert "call-blink" in call and "border-red-500" in call and "c.ts - 120" in call and "@keyframes callBlink" in css
    assert re.search(r"prefers-reduced-motion[^\n]*\.call-blink", css)                                                   # no blinking for people who switched motion off


def test_the_leverage_steps_are_the_same_on_the_page():
    js = open(os.path.join(SRC, "lib", "sizing.js")).read()
    steps = [int(x) for x in re.search(r"TYPE_STEPS = \[([\d, ]+)\]", js).group(1).split(",")]
    for x in (4, 5, 9, 10, 12.5, 18, 20, 22, 25, 27, 30, 45, 50):
        assert sp.type_leverage(x) == next((s for s in steps if x / s <= 0.9 + 1e-9), 200), x


def test_it_only_reads():
    src = open(os.path.join(HERE, "..", "tradecall.py")).read()
    assert not re.search(r"import (delta_broker|broker_keys|optbot|autotrade|real_account)|insert_one|update_one|replace_one|save_settings|\.post\(", src)


def test_one_size_is_saved_for_admins_only(monkeypatch):
    import viewer  # noqa: F401
    src = open(os.path.join(HERE, "..", "server.py")).read()
    for path in ("/strategy-size", "/trade-call"):
        i = src.index(f'("{path}")')
        assert "u=Depends(admin_user)" in src[i:i + 260], path


def test_the_two_checks_of_the_saturday_fly():
    """Owner, 1 Jan 2027, Fair Premium: a calm BTC and a fair premium, each with its value now."""
    g = {"rv30": 0.41, "line": 0.552, "iv": 0.30, "dvol": 50.0, "fair": 0.60, "fair_line": 0.70, "pending": False}
    a, b = tc.fly_rows(g)
    assert (a["now"], a["need"], a["ok"]) == ("41.0%", "at most 55.2%", True) and (b["now"], b["need"], b["ok"]) == ("60%", "IV at least 70% of the index", False)
    assert tc.fly_rows({**g, "fair": None})[1]["ok"] is None and tc.fly_rows({**g, "rv30": 0.78})[0]["ok"] is False and tc.fly_rows(None) == []
    row = {"name": "Saturday Fly", "to": "/x", "ts": 1000.0, "state": "no", "why": "thin premium", "title": "t", "gate": g}
    c = tc.from_row("fly", row, 950.0)
    assert c["action"] == "SKIP" and len(c["rows"]) == 2 and tc.from_row("fly", {**row, "state": "unknown"}, 950.0)["action"] is None


def test_a_skip_shows_what_the_earlier_skips_made_and_warns_about_own_automations():
    """Owner, 2 Jan 2027."""
    import solo
    cfg = solo.with_levs({"enabled": True, "capital": 4000.0, "leverage": 10.0})
    x = tc.like("solo", "fall", cfg)
    assert x["days"] == 27 and round(x["net"]) == -727 and x["won"] == round(20 / 27, 4) and x["same"]
    x = tc.like("fly", "wild", {"capital": 4000.0, "leverage": 25.0})
    assert x["days"] == 31 and round(x["net"]) == -2790
    assert tc.like("solo", "market", cfg) is None and tc.like("fly", None, cfg) is None
    f = {"name": "Saturday Fly", "to": "/saturday-sl2x", "ts": ts(21, 30), "title": "t", "why": "x", "state": "no", "reason": "wild"}
    assert "switch it off" in tc.from_row("fly", f, ts(21, 28))["do"][-1]["x"]
    assert not any("switch it off" in d["x"] for d in tc.from_row("solo", {**f, "reason": "market"}, ts(21, 28))["do"])


def test_the_warning_is_on_every_page_of_the_admin():
    """Owner, 2 Jan 2027: a red blinking bar 2 minutes before, whatever page is open."""
    lay = open(os.path.join(SRC, "components", "desk", "Layout.jsx")).read()
    call = open(os.path.join(SRC, "components", "desk", "TradeCall.jsx")).read()
    assert "{isAdmin && <Suspense fallback={null}><CallBar path={loc.pathname} /></Suspense>}" in lay
    bar = call[call.index("export function CallBar"):call.index("/** Two or more calls still to come")]
    assert "call-blink" in bar and "border-red-500" in bar and "SKIP, DO NOT TRADE" in bar and "c.ts - 120" in bar and 'c.reason !== "market"' in bar
    assert "const a = old ? null : c.action" in bar and "visibilitychange" in bar                                        # an old call is never shown as the call of now


def test_the_call_is_what_the_bot_does(monkeypatch):
    """The page's call two minutes before and the practice bot's own decision at the entry, on the same made-up markets: always the same answer for the same reason."""
    import asyncio
    import itertools
    from datetime import datetime
    from test_solo import solo                                                                                           # the very module engine() prepares (other tests load a fresh one)
    from test_solo import CFG, Market, T_NIGHT, T_RANGE, T_UP, THU, day_put_marks, engine, strangle_marks
    for (check, te), chg, p24, dvol, cheap, held in itertools.product((("night", T_NIGHT), ("up", T_UP), ("range", T_RANGE)), (-0.0501, 0.0, 0.0501), (45000.0, 46200.0), (69.99, 70.0), (False, True), (False, True)):
        m = Market(chg, p24=p24)
        m.dvol = dvol
        if check == "night":
            strangle_marks(m)
            if cheap:
                m.set("P-BTC-43200", (0, 15.0))
        else:
            day_put_marks(m)
            m.set("P-BTC-44800", (0, 300.0))
        engine(monkeypatch, m)
        docs = [{"_id": "h", "expiry": THU.isoformat(), "check": "night", "slot": "down", "status": "open", "kind": "day_up", "name": "Day Put: Up", "take": None, "close_at": te + 3600, "rule": {"entry_ts": te - 3600}}] if held else []
        m.now = te + 61
        d = asyncio.run(solo.check_step(THU, check, te + 61, docs, CFG))
        pays = {te: solo.pay_of([15.0 if cheap else 30.0, 25.0], 45000.0)} if check == "night" else {}
        row = next(r for r in solo.coming(datetime.fromtimestamp(te - 119, solo.IST), {te: 45000 / (1 + chg)}, 45000.0, docs=docs, p24s={te: p24}, dvol=dvol, pays=pays) if r["ts"] == te)
        c = tc.from_row("solo", row, te - 119)
        assert c["stage"] == "call" and (c["action"] == "TRADE") == (d["status"] == "open"), (check, chg, p24, dvol, cheap, held)
        assert c["action"] == "TRADE" or c["reason"] == d["reason"]
