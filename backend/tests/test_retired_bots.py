"""Owner, 23 Dec 2026: the Market Plan and Night Strangle are off the site (the One Trade Plan took their place, and "3 Strategies Together",
which is built on the Market Plan, left the menu with them). Their paper bots open nothing new and send nothing; a trade that was open is carried
to its exit and recorded. The Market Plan's rule code stays as it is: the One Trade Plan runs on it."""
import asyncio
import os
import re
from datetime import date

import pytest

import mtplan as mp
import nightrange as nr
import ui_prefs
from test_solo import Market, strangle_marks, at, T_NIGHT, T_EXP, THU

OFF = {"/market-plan", "/night-range", "/combined"}


def bots(monkeypatch, m):
    pytest.importorskip("mongomock_motor")
    from mongomock_motor import AsyncMongoMockClient
    fake = AsyncMongoMockClient()["ci"]
    for mod in (mp, nr):
        monkeypatch.setattr(mod, "db", fake)
        monkeypatch.setattr(mod, "FIRST_DAY", date(2026, 1, 1))
        for name, f in (("_btc_1m", m.btc_1m), ("_products", m.products), ("_marks", m.marks), ("_quotes", m.quotes)):
            monkeypatch.setattr(mod, name, f)
    return fake


def test_the_pages_are_off_the_menu_on_both_sides():
    assert OFF <= set(ui_prefs.RETIRED) <= set(ui_prefs.PAGES) and "/solo-plan" not in ui_prefs.RETIRED and "/option-picks" not in ui_prefs.RETIRED
    js = os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "src", "lib", "retired.js")
    if not os.path.exists(js):
        pytest.skip("frontend sources are not in this checkout")
    listed = set(re.findall(r'"(/[a-z0-9-]+)"', open(js).read().split("new Set(")[1].split(")")[0]))
    assert listed == set(ui_prefs.RETIRED)                                                        # the same list on the server and in the menu


def test_both_bots_are_retired_and_the_rule_code_is_not():
    assert mp.RETIRED is True and nr.RETIRED is True
    assert {k: (v["h"], v["legs"], v["take"], v["market"]) for k, v in mp.SLOTS.items() if k in mp.ORDER} == {
        "down": (18, (("P", -0.04), ("C", 0.04)), 0.8, "Down"), "up": (7, (("P", -0.02),), 0.8, "Up"), "range": (5, (("P", -0.01),), 0.8, "Range")}
    assert mp.HOLD is True and mp.WING_BUDGET == 0.10 and nr.TAKE == 0.5                         # what the One Trade Plan's strangles run on


def test_the_switch_reads_off_and_no_alert_goes_out(monkeypatch):
    fake = bots(monkeypatch, Market(-0.10))

    async def go():
        await mp.save_settings({"enabled": True, "capital": 4000, "leverage": 10}, "t")
        assert await mp.settings() == {"enabled": False, "capital": 4000.0, "leverage": 10.0}      # whatever is stored, a retired bot is off
        assert await mp.alert("mtplan-entry-x", "Market Plan: SELL (paper)", [("Trade", "x")]) is None
        assert await fake.alerts_log.count_documents({}) == 0                                     # nothing sent, nothing logged as sent
        monkeypatch.setattr(mp, "RETIRED", False)
        assert (await mp.settings())["enabled"] is True                                           # bringing the bot back is one flag
    asyncio.run(go())


def test_market_plan_opens_nothing_new_but_finishes_its_open_trade(monkeypatch):
    m = Market(-0.10, settle=45000.0)                                                             # a Down market: the 23:30 slot would trade
    strangle_marks(m)                                                                              # never reaches the 80% target: held to the settlement
    fake = bots(monkeypatch, m)
    sent = []

    async def quiet(key, subject, lines):
        sent.append(key)
    real_alert = mp.alert

    async def go():
        m.now = T_NIGHT + 61
        d = await mp.slot_step(THU, "down", T_NIGHT + 61, [], await mp.settings())
        assert "legs" not in d and "status" not in d and await fake[mp.COLL].count_documents({}) == 0      # retired: the entry is not taken, nothing is stored
        # a trade that was opened before the bot was retired ...
        monkeypatch.setattr(mp, "RETIRED", False)
        monkeypatch.setattr(mp, "alert", quiet)
        d = await mp.slot_step(THU, "down", T_NIGHT + 61, [], await mp.settings())
        assert d["status"] == "open" and [l[1] for l in d["legs"]] == [43200.0, 46800.0] and sent == [f"mtplan-entry-{THU.isoformat()}-down"]
        # ... is still carried to its exit after it, in silence
        monkeypatch.setattr(mp, "RETIRED", True)
        monkeypatch.setattr(mp, "alert", real_alert)
        m.now = T_EXP + 120
        d = await mp.slot_step(THU, "down", T_EXP + 120, [d], await mp.settings())
        assert (d["status"], d["rule"]["exit"], d["rule"]["exit_ts"]) == ("closed", "Settle 17:30", T_EXP) and d["rule"]["net"] > 0
        assert await fake.alerts_log.count_documents({}) == 0 and len(sent) == 1                   # no email or push for the exit
        ev = [e["text"] async for e in fake[mp.EVENTS].find({})]
        assert any("closed (Settle 17:30)" in t for t in ev)                                       # but the record is kept
    asyncio.run(go())


def test_night_strangle_opens_nothing_new_but_finishes_its_open_trade(monkeypatch):
    m = Market(0.01)                                                                              # a Range night: Night Strangle would trade
    strangle_marks(m, later=at(2026, 12, 24, 2, 0))                                               # half the credit is earned at 02:00
    fake = bots(monkeypatch, m)

    async def quiet(key, subject, lines):
        return None

    async def go():
        m.now = T_NIGHT + 61
        d = await nr.slot_step(THU, T_NIGHT + 61, [], await nr.settings())
        assert "legs" not in d and await fake[nr.COLL].count_documents({}) == 0
        monkeypatch.setattr(nr, "RETIRED", False)
        monkeypatch.setattr(mp, "alert", quiet)
        d = await nr.slot_step(THU, T_NIGHT + 61, [], await nr.settings())
        assert d["status"] == "open"
        monkeypatch.setattr(nr, "RETIRED", True)
        m.now = at(2026, 12, 24, 2, 31)
        d = await nr.slot_step(THU, m.now, [d], await nr.settings())
        assert (d["status"], d["rule"]["exit"]) == ("closed", "Take 50%") and d["rule"]["net"] > 0
    asyncio.run(go())


def test_the_loops_still_run_so_an_open_trade_can_finish():
    import inspect
    import server
    src = inspect.getsource(server)
    assert "mtplan.loop()" in src and "nightrange.loop()" in src and "solo.loop()" in src
