"""Night Strangle on Range nights: the Plan's rule code on Range nights only. These tests pin the market filter, the days, the sizing,
the backtest file and the page shape, and that nothing in the Plan's module was changed by importing this one."""
import asyncio
from datetime import date, datetime

import pytest

import mtplan as mp
import nightrange as nr

at = lambda *a: int(datetime(*a, tzinfo=mp.IST).timestamp())


def test_runs_the_plans_down_slot_rule_unchanged():
    assert nr.SLOT == "down" and nr.MARKET == "Range"
    assert mp.SLOTS["down"]["legs"] == (("P", -0.04), ("C", 0.04)) and mp.SLOTS["down"]["market"] == "Down"
    assert nr.TAKE == 0.5 and mp.SLOTS["down"]["take"] == 0.8          # owner, 19 Dec 2026: the Plan moved to 80%; Night Strangle keeps 50%
    import inspect
    src = inspect.getsource(nr)
    assert "take=TAKE" in src and src.count("signal_legs(") == src.count("take=TAKE, hold=False)") == 2 and src.count("take=TAKE)") == 1     # its own target, and still bought back at 16:45
    assert mp.SLOTS["range"]["legs"] == (("P", -0.01),) and mp.SLOTS["up"]["legs"] == (("P", -0.02),)      # the Plan is untouched
    assert nr.COLL != mp.COLL and nr.STATE != mp.STATE and nr.EVENTS != mp.EVENTS                            # own data


def test_days_and_times():
    sun, mon, sat = date(2026, 12, 20), date(2026, 12, 21), date(2026, 12, 26)
    assert nr.entry_ts(sun, nr.SLOT) == at(2026, 12, 19, 23, 30) and nr.close_ts(sun) == at(2026, 12, 20, 16, 45)
    assert nr.trades_on(sun, nr.SLOT) and nr.trades_on(mon, nr.SLOT) and not nr.trades_on(sat, nr.SLOT)
    nxt = nr.next_slots(datetime(2026, 12, 18, 15, 0, tzinfo=mp.IST), 3)
    assert [d.isoformat() for d, _, _ in nxt] == ["2026-12-20", "2026-12-21", "2026-12-22"]                  # Saturday 19 Dec is never an expiry


def test_size_is_half_per_leg_at_15000_x_10():
    assert nr.size(15000, 10, 80831.5, 2) == pytest.approx(0.927, abs=1e-9)


def test_backtest_file_is_range_nights_only():
    bt = nr.backtest_data()
    assert bt and len(bt["trades"]) == 207 and all(t["market"] == "Range" and t["slot"] == "down" and t["nlegs"] == 2 for t in bt["trades"])
    assert bt["from"] == "2024-03-04" and bt["no_trade"] == 443
    nets = [t["net_btc"] for t in bt["trades"]]
    assert sum(1 for x in nets if x > 0) == 206 and min(nets) > -40
    assert all(t["sign"]["color"] == "green" for t in bt["trades"] if t.get("sign"))


def test_sign_is_never_red():
    sg = nr.sign_of("Range", [(77600.0, "P"), (83600.0, "C")], [28.2, 20.9], 80831.5, 18 / 24 / 365.25, "entry")
    assert sg and sg["color"] == "green" and sg["band"] in ("Cheap", "Middle", "Rich")


def test_settings_validation(monkeypatch):
    pytest.importorskip("mongomock_motor")
    from mongomock_motor import AsyncMongoMockClient
    fake = AsyncMongoMockClient()["ci"]
    monkeypatch.setattr(nr, "db", fake)
    monkeypatch.setattr(mp, "db", fake)

    async def go():
        with pytest.raises(ValueError):
            await nr.save_settings({"leverage": 51}, "t")
        with pytest.raises(ValueError):
            await nr.save_settings({}, "t")
        await nr.save_settings({"capital": 15000, "leverage": 10, "enabled": True}, "t")
        s = await nr.settings()
        assert nr.RETIRED and s == {"enabled": False, "capital": 15000.0, "leverage": 10.0}                    # off the site (owner, 23 Dec 2026): the switch reads off whatever is stored
        monkeypatch.setattr(nr, "RETIRED", False)
        assert await nr.settings() == {"enabled": True, "capital": 15000.0, "leverage": 10.0}                   # brought back: the stored switch counts again
        assert (await mp.settings())["capital"] == mp.DEFAULTS["capital"]                                       # the Plan's settings are separate
    asyncio.run(go())


def test_retired_bot_opens_nothing_new_but_finishes_an_open_trade(monkeypatch):
    """Owner, 23 Dec 2026: Night Strangle is off the site. slot_step with the retired settings opens nothing; a trade that is open still runs to its exit."""
    import inspect
    src = inspect.getsource(nr.slot_step)
    assert src.index('if "legs" not in doc:') < src.index('if not cfg["enabled"]:') < src.index("_btc_1m(")       # the switch stops a new entry before any price is read
    assert 'cfg["enabled"]' not in src.split("legs = [(l[0], l[1], l[2]) for l in doc[\"legs\"]]")[-1]            # nothing after the entry part looks at the switch: an open trade is managed to its exit


def test_paper_only():
    import inspect
    src = inspect.getsource(nr)
    for word in ("place_order", "api_key", "api-key", "private_key", "/v2/orders"):
        assert word not in src
