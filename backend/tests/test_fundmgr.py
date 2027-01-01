"""Fund Manager: sizes from the allocation, the fund's risk rules (utilisation, strategy stop, fund stop, month stop, target),
decisions frozen once made, the monthly table, candle-gap check, and the paper fund's sync / controls (owner request 23 Nov 2026)."""
import asyncio
import importlib
import os
import sys
from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("mongomock_motor")
import motor.motor_asyncio as mm  # noqa: E402
from mongomock_motor import AsyncMongoMockClient  # noqa: E402

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "test_db")
import solo  # noqa: E402
IST = timezone(timedelta(hours=5, minutes=30))
# The rules engine is tested on round sizes, so its figures stay easy to check by hand: $4,000 shared by the three option strategies, $1,000 for Flush Short.
OLD = {"pool": 4000.0, "flush": 1000.0, "free": 1000.0, "strat_dd_pct": {"solo": 80.0}}
UNIT = {"solo": {"capital": 4000.0, "margin": 1000.0, "position": 10000.0}, "optpicks": {"capital": 4000.0, "margin": 4000.0, "position": 100000.0},
        "fly": {"capital": 1000.0, "margin": 900.0, "position": 9000.0}, "flush": {"capital": 1000.0, "margin": 1000.0, "position": 10000.0}}


def plan(fm, **kw):
    """The settings above with some of them changed."""
    return fm.clean_settings({**OLD, **kw})


run = lambda c: asyncio.new_event_loop().run_until_complete(c)


def ts(y, m, d, h=12, mi=0):
    return int(datetime(y, m, d, h, mi, tzinfo=IST).timestamp())


def tr(i, strat, t_in, t_out, net, status="CLOSED"):
    return {"id": f"{strat}:{i}", "strat": strat, "entry_t": t_in, "exit_t": t_out, "net": net, "status": status, "label": f"{strat} {i}"}


@pytest.fixture()
def fm(monkeypatch):
    monkeypatch.setattr(mm, "AsyncIOMotorClient", lambda *a, **k: AsyncMongoMockClient())
    for k in ("ELITE_DELTA_API_KEY", "ELITE_DELTA_API_SECRET", "DELTA_TRADE_API_KEY", "DELTA_TRADE_API_SECRET",
              "ELITE_DELTA_TESTNET_API_KEY", "ELITE_DELTA_TESTNET_API_SECRET", "DELTA_TESTNET_API_KEY", "DELTA_TESTNET_API_SECRET"):
        monkeypatch.delenv(k, raising=False)
    for m in ("core", "autotrade", "delta_broker", "daytype", "broker_keys", "flush", "runs", "trio", "elite", "regime", "plan_a", "support", "optpicks", "mtplan", "solo", "satfly", "satpaper",
              "board", "fundmgr"):
        sys.modules.pop(m, None)
    mod = importlib.import_module("fundmgr")

    async def board():                                 # the next entries; the real board asks Delta for prices
        return {"coming": [{"name": "One Trade Plan", "ts": ts(2026, 12, 24, 23, 30), "state": "run", "trade": "Down Strangle"}, {"name": "Saturday Fly", "ts": ts(2026, 12, 25, 21, 30), "state": "run"}]}
    monkeypatch.setattr(importlib.import_module("board"), "board", board)
    return mod


def test_settings_are_checked(fm):
    s = fm.clean_settings({})
    assert (s["capital"], s["pool"], s["flush"], s["free"]) == (10000, 9000, 500, 500) and s["target_pct"] == 10 and s["lock_at_target"] is False           # the owner's plan of 24 Dec 2026
    s = fm.clean_settings({"capital": 20000, "pool": 15000, "strat_dd_pct": {"flush": 40}, "lock_at_target": 1})
    assert s["capital"] == 20000 and s["pool"] == 15000 and s["flush"] == 500 and s["strat_dd_pct"]["flush"] == 40 and s["lock_at_target"] is True
    assert set(fm.ORDER) == {"solo", "optpicks", "fly", "flush"} == set(fm.INFO) and set(fm.ORDER) - set(fm.POOL) == {"flush"}
    with pytest.raises(ValueError, match="more than the fund's"):
        fm.clean_settings({"pool": 9500})
    with pytest.raises(ValueError):
        fm.clean_settings({"capital": 5})
    with pytest.raises(ValueError):
        fm.clean_settings({"strat_dd_pct": {"solo": 0}})


def test_the_money_rule_after_profits_and_losses(fm):
    """Owner, 24 Dec 2026: Flush Short $500, the three others up to $9,000, $500 always free; in a loss, what is left."""
    c = fm.clean_settings({})
    assert fm.money(c, 0) == (9000, 500) and fm.money(c, 2500) == (9000, 500)                        # a profit does not make it bigger
    assert fm.money(c, -1) == (8999, 500) and fm.money(c, -1000) == (8000, 500) and fm.money(c, -4000) == (5000, 500)
    assert fm.money(c, -9200) == (0, 300) and fm.money(c, -9500) == (0, 0) and fm.money(c, -12000) == (0, 0)
    big = {**UNIT, "solo": {"capital": 4000.0, "margin": 4000.0, "position": 48000.0}}
    rows = [tr(1, "solo", ts(2026, 1, 5), ts(2026, 1, 6), -400.0), tr(2, "optpicks", ts(2026, 1, 7, 17), ts(2026, 1, 7, 17, 30), 100.0), tr(3, "flush", ts(2026, 1, 8), ts(2026, 1, 8, 15), 20.0)]
    r = {x["id"]: x for x in fm.replay(rows, c, big)["rows"]}
    assert (r["solo:1"]["margin"], r["solo:1"]["net"]) == (9000, -900) and r["optpicks:2"]["margin"] == 8100 and r["optpicks:2"]["net"] == pytest.approx(202.5) and r["flush:3"]["margin"] == 500


def test_the_shared_money_is_used_by_one_trade_at_a_time(fm):
    c, e, x = fm.clean_settings({}), ts(2026, 12, 25, 21, 30), ts(2026, 12, 26, 17, 4)
    fly = tr(1, "fly", e, x, 10.0)
    res = fm.replay([fly, tr(2, "optpicks", ts(2026, 12, 26, 17, 6), ts(2026, 12, 26, 17, 30), 5.0)], c, UNIT)
    assert [r["decision"] for r in res["rows"]] == ["TAKEN", "TAKEN"]                                                    # closed at 17:04: free at 17:06
    late = {**fly, "exit_t": ts(2026, 12, 26, 17, 30)}
    res = fm.replay([late, tr(2, "optpicks", ts(2026, 12, 26, 17, 6), ts(2026, 12, 26, 17, 30), 5.0), tr(3, "flush", ts(2026, 12, 26, 12), ts(2026, 12, 26, 13), 5.0)], c, UNIT)
    by = {r["id"]: r for r in res["rows"]}
    assert by["optpicks:2"]["decision"] == "SKIPPED" and "in use by Saturday Fly" in by["optpicks:2"]["reason"] and by["flush:3"]["decision"] == "TAKEN"      # Flush Short has its own money
    # its result is not in yet at 17:06, but its closing time has passed: the money counts as free
    waiting = {**fly, "exit_t": None, "status": "OPEN", "close_t": x}
    res = fm.replay([waiting, tr(2, "optpicks", ts(2026, 12, 26, 17, 6), None, 0.0, "OPEN")], c, UNIT)
    assert [r["decision"] for r in res["rows"]] == ["TAKEN", "TAKEN"]


def test_size_follows_the_money_and_pnl_scales(fm):
    cfg = plan(fm, **{"capital": 20000, "pool": 8000, "flush": 0})
    res = fm.replay([tr(1, "solo", ts(2026, 1, 5), ts(2026, 1, 6), 100.0), tr(2, "optpicks", ts(2026, 1, 7), ts(2026, 1, 7, 13), -40.0),
                     tr(3, "flush", ts(2026, 1, 8), ts(2026, 1, 8, 15), 50.0)], cfg, UNIT)
    by = {r["id"]: r for r in res["rows"]}
    assert by["solo:1"]["k"] == 2.0 and by["solo:1"]["net"] == 200.0 and by["solo:1"]["margin"] == 2000.0     # $8,000 = 2 x the $4,000 page size
    assert by["optpicks:2"]["k"] == 2.0 and by["optpicks:2"]["net"] == -80.0
    assert by["flush:3"]["decision"] == "SKIPPED" and "no money" in by["flush:3"]["reason"]
    assert res["state"]["closed"] == 120.0 and res["state"]["strategies"]["solo"]["pnl"] == 200.0 and res["state"]["in_use"] == 0


def test_a_strategy_cannot_use_more_than_its_capital(fm):
    cfg = plan(fm)
    a, b = ts(2026, 2, 3, 10), ts(2026, 2, 3, 11)
    res = fm.replay([tr(1, "flush", a, a + 6 * 3600, 57.0), tr(2, "flush", b, b + 6 * 3600, 57.0), tr(3, "flush", a + 7 * 3600, a + 9 * 3600, -58.0)], cfg, UNIT)
    d = [(r["decision"], r["reason"]) for r in res["rows"]]
    assert d[0][0] == "TAKEN" and d[1][0] == "SKIPPED" and "fully in use" in d[1][1] and d[2][0] == "TAKEN"   # the third starts after the first closed
    assert res["state"]["closed"] == -1.0
    t = ts(2026, 2, 4, 17)
    res = fm.replay([tr(1, "solo", t - 3600, t + 86400, 10.0), tr(2, "optpicks", t, t + 1800, 10.0)], cfg, UNIT)
    assert res["rows"][1]["decision"] == "SKIPPED" and "in use by One Trade Plan" in res["rows"][1]["reason"]


def test_month_stop_blocks_the_rest_of_the_month_only(fm):
    cfg = plan(fm)                               # -10% of 10,000 = -1,000
    rows = [tr(1, "solo", ts(2026, 3, 2), ts(2026, 3, 3), -600.0), tr(2, "solo", ts(2026, 3, 4), ts(2026, 3, 5), -450.0),
            tr(3, "solo", ts(2026, 3, 6), ts(2026, 3, 7), 900.0), tr(4, "optpicks", ts(2026, 3, 8, 17), ts(2026, 3, 8, 17, 30), 80.0),
            tr(5, "solo", ts(2026, 4, 1), ts(2026, 4, 2), 300.0)]
    res = fm.replay(rows, cfg, UNIT, monthly_resume=True)
    d = [r["decision"] for r in res["rows"]]
    assert d == ["TAKEN", "TAKEN", "SKIPPED", "SKIPPED", "TAKEN"] and "monthly loss limit" in res["rows"][2]["reason"]
    assert [e["kind"] for e in res["events"]] == ["month_stop"] and res["state"]["closed"] == -750.0
    plain = fm.replay(rows, cfg, UNIT, rules=False)
    assert all(r["decision"] == "TAKEN" for r in plain["rows"]) and plain["state"]["closed"] == 230.0
    s = fm.month_stats(res, "2026-02", "2026-05", cfg["target_pct"])
    assert [m["month"] for m in s["months"]] == ["2026-02", "2026-03", "2026-04", "2026-05"] and [m["pct"] for m in s["months"]] == [0.0, -10.5, 3.0, 0.0]
    assert s["summary"]["negative"] == 1 and s["summary"]["hit"] == 0 and s["summary"]["worst_month"] == "2026-03" and s["summary"]["max_dd"] == -1050.0
    assert s["months"][1]["skipped"] == 2 and len(s["months"][1]["stops"]) == 1


def test_strategy_stop_needs_a_resume_and_fund_stop_stops_everything(fm):
    cfg = plan(fm, **{"month_loss_pct": 100})          # Option Picks: 22% of 4,000 = 880
    rows = [tr(1, "optpicks", ts(2026, 5, 1, 17), ts(2026, 5, 1, 17, 30), -500.0), tr(2, "optpicks", ts(2026, 5, 2, 17), ts(2026, 5, 2, 17, 30), -400.0),
            tr(3, "optpicks", ts(2026, 5, 3, 17), ts(2026, 5, 3, 17, 30), 100.0), tr(4, "solo", ts(2026, 5, 3), ts(2026, 5, 4), 50.0),
            tr(5, "optpicks", ts(2026, 5, 6, 17), ts(2026, 5, 6, 17, 30), 100.0)]
    res = fm.replay(rows, cfg, UNIT)
    by = {r["id"]: r for r in res["rows"]}
    assert by["optpicks:3"]["decision"] == "SKIPPED" and "paused" in by["optpicks:3"]["reason"] and by["solo:4"]["decision"] == "TAKEN"
    assert by["optpicks:5"]["decision"] == "SKIPPED" and res["state"]["strategies"]["optpicks"]["paused"]
    res = fm.replay(rows, cfg, UNIT, controls=[{"t": ts(2026, 5, 5), "action": "resume", "strat": "optpicks"}])
    by = {r["id"]: r for r in res["rows"]}
    assert by["optpicks:5"]["decision"] == "TAKEN" and res["state"]["strategies"]["optpicks"]["paused"] is None and res["state"]["strategies"]["optpicks"]["dd"] == 0.0
    cfg = plan(fm, **{"month_loss_pct": 100, "fund_dd_pct": 5})                # fund stop at -500
    rows = [tr(1, "solo", ts(2026, 6, 1), ts(2026, 6, 2), -520.0), tr(2, "optpicks", ts(2026, 6, 3, 17), ts(2026, 6, 3, 17, 30), 90.0),
            tr(3, "solo", ts(2026, 7, 2), ts(2026, 7, 3), 40.0)]
    res = fm.replay(rows, cfg, UNIT)
    assert [r["decision"] for r in res["rows"]] == ["TAKEN", "SKIPPED", "SKIPPED"] and "fund stopped" in res["rows"][1]["reason"] and res["state"]["stop_all"]
    assert [r["decision"] for r in fm.replay(rows, cfg, UNIT, monthly_resume=True)["rows"]] == ["TAKEN", "SKIPPED", "TAKEN"]      # history: released on the 1st
    res = fm.replay(rows, cfg, UNIT, controls=[{"t": ts(2026, 6, 2, 18), "action": "resume_all"}, {"t": ts(2026, 7, 1), "action": "pause", "strat": "solo"}])
    assert [r["decision"] for r in res["rows"]] == ["TAKEN", "TAKEN", "SKIPPED"] and "admin" in res["rows"][2]["reason"]


def test_target_is_tracked_and_can_lock_the_month(fm):
    rows = [tr(1, "solo", ts(2026, 8, 1), ts(2026, 8, 2), 1100.0), tr(2, "solo", ts(2026, 8, 5), ts(2026, 8, 6), -200.0), tr(3, "solo", ts(2026, 9, 5), ts(2026, 9, 6), 10.0)]
    res = fm.replay(rows, plan(fm), UNIT)
    assert [e["kind"] for e in res["events"]] == ["target"] and all(r["decision"] == "TAKEN" for r in res["rows"])
    res = fm.replay(rows, plan(fm, **{"lock_at_target": True}), UNIT)
    assert [r["decision"] for r in res["rows"]] == ["TAKEN", "SKIPPED", "TAKEN"] and "target reached" in res["rows"][1]["reason"]


def test_decisions_already_made_are_never_rewritten(fm):
    cfg = plan(fm, **{"pool": 1600.0})       # it would now be 0.4x
    rows = [tr(1, "solo", ts(2026, 10, 1), ts(2026, 10, 2), 100.0), tr(2, "solo", ts(2026, 10, 3), ts(2026, 10, 4), 100.0), tr(3, "solo", ts(2026, 10, 5), None, 30.0, "OPEN")]
    frozen = {"solo:1": {"decision": "TAKEN", "reason": None, "k": 1.0}, "solo:2": {"decision": "SKIPPED", "reason": "strategy paused (paused by an admin)", "k": 1.0}}
    res = fm.replay(rows, cfg, UNIT, frozen=frozen)
    by = {r["id"]: r for r in res["rows"]}
    assert by["solo:1"]["net"] == 100.0 and by["solo:2"]["decision"] == "SKIPPED" and by["solo:2"]["net"] is None
    assert by["solo:3"]["k"] == 0.4 and by["solo:3"]["net"] == 12.0 and res["state"]["open"] == 12.0 and res["state"]["in_use"] == 400.0 and res["state"]["closed"] == 100.0


def test_history_starts_when_option_picks_starts_and_gaps_are_counted(fm):
    cfg = plan(fm)
    trades = [tr(0, "solo", ts(2023, 6, 1), ts(2023, 6, 2), 999.0), tr(1, "optpicks", ts(2024, 1, 10, 17), ts(2024, 1, 10, 17, 30), 200.0),
              tr(2, "solo", ts(2024, 2, 1), ts(2024, 2, 3), 500.0), tr(3, "optpicks", ts(2024, 3, 2, 17), ts(2024, 3, 2, 17, 30), -100.0)]
    stress = [dict(x, net=x["net"] - 150 if x["strat"] == "optpicks" else x["net"]) for x in trades]
    h = fm.history(cfg, UNIT, trades=trades, stress_trades=stress, now_t=ts(2024, 3, 20))
    r = h["views"]["rules"]
    assert h["from"] == "2024-01" and [m["pct"] for m in r["months"]] == [2.0, 5.0, -1.0] and r["summary"]["net"] == 600.0 and h["counts"] == {"solo": 1, "optpicks": 2, "fly": 0, "flush": 0}
    assert h["views"]["stress"]["summary"]["net"] == 300.0 and [x["size"] for x in h["scale"]] == [0.25, 0.5, 0.75, 1.0] and h["scale"][1]["avg_pct"] == 1.0
    b = [{"t": 0}, {"t": 300}, {"t": 1500}, {"t": 1800}, {"t": 2400}]
    assert fm.candle_gaps(b) == (4, 3, 600) and fm.candle_gaps(b[:2]) == (0, 0, None)


def solo_doc(i, t_in, t_out, net, capital=4000.0, status="closed", **kw):
    """One paper trade as the One Trade Plan's bot stores it."""
    return {"_id": i, "status": status, "check": "night", "kind": "down", "name": "Down Strangle", "expiry": i[:10], "qty": 0.5, "spot": 48000.0, "legs": [["P", 46000, "P"], ["C", 50000, "C"]], "seen_live": True,
            "settings": {"capital": capital, "leverage": 12.0}, "rule": {"entry_ts": t_in, "exit_ts": t_out, "net": net, "status": status, **kw}}


def fly_doc(i, net, lots=98, share=1.0, status="closed", **kw):
    return {"_id": i, "expiry": i, "status": status, "lots": lots, "share": share, "rv30": 0.4 if share == 1 else 0.8, "capital_used": 892.47 * share, "spot": 45152.4, "settings": {"capital": 1000.0, "leverage": 10.0, "keep_free_pct": 10.0},
            "legs": [[-1, "a"]], "rule": {"net": net, **kw}}


def test_paper_fund_sync_controls_and_checks(fm):
    async def go():
        from core import db
        d = await fm.dashboard(True)
        assert d["loading"] is True
        d = await fm.sync()
        assert d["paper_only"] and d["fund"]["value"] == 10000.0 and d["fund"]["in_use"] == 0 and [s["key"] for s in d["strategies"]] == ["solo", "optpicks", "fly", "flush"]
        assert d["strategies"][0]["position"] == round(solo.most_position({**solo.DEFAULTS, "capital": 9000.0}), 2) == 117820.66 and [s["capital"] for s in d["strategies"]] == [9000.0, 9000.0, 9000.0, 500.0] and d["fund"]["max_use_pct"] == 95.0 and d["fund"]["month"]["target"] == 1000.0
        assert any(x["key"] == "real" and "no order is sent" in x["text"] for x in d["decisions"])
        start = (await db.fund_settings.find_one({"_id": "cfg"}))["start"]
        t = int(datetime.now(timezone.utc).timestamp())
        await db.solo_trades.insert_one(solo_doc("2026-12-28-night", t + 5, t + 50, -200.0))
        await db.solo_trades.insert_one(solo_doc("2026-12-23-night", t - 9000, t - 100, 999.0))
        d = await fm.sync()
        assert d["fund"]["closed"] == -450.0 and len(d["ledger"]) == 1 and d["ledger"][0]["decision"] == "TAKEN"       # trades from before the fund started are not counted
        assert await db.fund_trades.count_documents({}) == 1
        await fm.save_settings({"pool": 2000}, "me")                   # a later change does not resize the trade already taken
        d = await fm.sync()
        assert d["fund"]["closed"] == -450.0 and d["strategies"][0]["k"] == 0.5 and d["strategies"][0]["next"] == "24 Dec 23:30 IST, Down Strangle if BTC stays here" and d["strategies"][2]["next"] == "25 Dec 21:30 IST"
        with pytest.raises(ValueError):
            await fm.save_settings({"pool": 9900}, "me")
        d = await fm.control("pause", "solo", "me")
        assert d["strategies"][0]["paused"] and any(x["key"] == "solo" and x["status"] == "PAUSED" for x in d["decisions"])
        await db.solo_trades.insert_one(solo_doc("2026-12-29-night", t + 3600, t + 7200, 300.0))
        d = await fm.sync()
        assert d["fund"]["closed"] == -450.0 and d["ledger"][0]["decision"] == "SKIPPED"
        out = await fm.dashboard(True)
        assert out["integrity"]["summary"]["total"] >= 4 and any(e["kind"] == "skipped" for e in out["events"]) and "exchange" in out
        assert "exchange" not in await fm.dashboard(False)
        with pytest.raises(ValueError):
            await fm.control("pause", "nope", "me")
        await db.solo_trades.delete_many({})                                    # (the test trades are dated a little in the future)
        d = await fm.control("restart", None, "me")
        assert await db.fund_trades.count_documents({}) == 0 and await db.fund_controls.count_documents({}) == 0
        assert d["fund"]["closed"] == 0.0 and d["ledger"] == [] and (await db.fund_settings.find_one({"_id": "cfg"}))["start"] >= start
    run(go())


def test_elite_leaves_and_the_two_new_strategies_join_once(fm):
    """24 Dec 2026, with the live book's shape: Elite 4 Edge had lost $891 for the fund; Option Picks and Flush Short keep what they made."""
    async def go():
        from core import db
        now = int(datetime.now(timezone.utc).timestamp())
        start = datetime.fromtimestamp(now - 30 * 86400, timezone.utc).isoformat()
        await db.fund_events.insert_one({"_id": fm.REPAIR, "kind": "correction", "text": "done"})
        await db.fund_settings.insert_one({"_id": "cfg", "start": start, "capital": 10000.0, "alloc": {"elite": 50.0, "optpicks": 40.0, "flush": 10.0}, "strat_dd_pct": {"elite": 80.0, "optpicks": 22.0, "flush": 30.0},
                                           "max_use_pct": 70.0, "month_loss_pct": 12.0})
        assert fm.PLAN != fm.FOUR
        await db.elite_trades.insert_many([{"_id": "a", "status": "CLOSED", "mode": "PAPER", "wb": "P&L #1", "side": "LONG", "entry_t": now - 9000, "exit_t": now - 8000, "net": -991.25},
                                           {"_id": "b", "status": "CLOSED", "mode": "PAPER", "wb": "P&L #1", "side": "LONG", "entry_t": now - 7000, "exit_t": now - 6000, "net": 100.0}])
        await db.fund_trades.insert_many([{"_id": f"elite:{x}", "strat": "elite", "decision": "TAKEN", "k": 1.0, "margin": 1000.0} for x in "ab"])
        # paper trades the two made before they joined: they do not count afterwards, whether they won or lost
        await db.solo_trades.insert_one(solo_doc("2026-12-24-night", now - 5000, now - 4000, 28.76))
        await db.satpaper_trades.insert_one(fly_doc("2026-12-19", -99.88))
        d = await fm.sync()
        cfg = await db.fund_settings.find_one({"_id": "cfg"})
        assert (cfg["pool"], cfg["flush"], cfg["free"]) == (9000.0, 500.0, 500.0) and cfg["month_loss_pct"] == 12.0 and cfg["before"]["alloc"]["elite"] == 50.0 and d["settings"]["strat_dd_pct"]["optpicks"] == 22.0
        assert [s["key"] for s in d["strategies"]] == ["solo", "optpicks", "fly", "flush"] and d["fund"]["closed"] == 0.0 and d["ledger"] == []
        ev = await db.fund_events.find_one({"_id": fm.UPGRADE})
        assert "−$891.25 on 2 trades" in ev["text"] and "changed today by that amount without a trade" in ev["text"] and "One Trade Plan and Saturday Fly joined" in ev["text"]
        assert await db.fund_trades.count_documents({"strat": "elite"}) == 2 and await db.elite_trades.count_documents({}) == 2          # nothing is deleted
        await fm.save_settings({"pool": 2000}, "me")                    # the owner's own later change stays: the move runs once
        await db.solo_trades.insert_one(solo_doc("2026-12-25-night", now + 60, now + 90, 40.0))
        d = await fm.sync()
        assert (await db.fund_settings.find_one({"_id": "cfg"}))["pool"] == 2000 and d["fund"]["closed"] == 20.0 and [r["id"] for r in d["ledger"]] == ["solo:2026-12-25-night"]
        assert await db.fund_events.count_documents({"kind": "start"}) == 1
    run(go())


def test_the_shares_of_24_dec_become_one_pool_once(fm):
    """The live fund of 24 Dec 2026, 14:20: four shares. The same evening: one pool. The results so far and the day the two new ones joined stay."""
    async def go():
        from core import db
        now = int(datetime.now(timezone.utc).timestamp())
        joined = datetime.fromtimestamp(now - 3600, timezone.utc).isoformat()
        await db.fund_events.insert_one({"_id": fm.REPAIR, "kind": "correction", "text": "done"})
        await db.fund_settings.insert_one({"_id": "cfg", "plan": fm.FOUR, "start": datetime.fromtimestamp(now - 30 * 86400, timezone.utc).isoformat(), "capital": 10000.0, "joined": {"solo": joined, "fly": joined},
                                           "alloc": {"solo": 30.0, "optpicks": 40.0, "fly": 20.0, "flush": 10.0}, "strat_dd_pct": {"solo": 22.0, "optpicks": 22.0, "fly": 22.0, "flush": 30.0}, "max_use_pct": 80.0})
        await db.solo_trades.insert_one(solo_doc("2026-12-25-night", now - 1800, now - 900, 40.0))
        await db.fund_trades.insert_one({"_id": "solo:2026-12-25-night", "strat": "solo", "decision": "TAKEN", "k": 0.75, "margin": 3000.0, "position": 36000.0})
        d = await fm.sync()
        cfg = await db.fund_settings.find_one({"_id": "cfg"})
        assert cfg["plan"] == fm.PLAN and (cfg["pool"], cfg["flush"], cfg["free"]) == (9000.0, 500.0, 500.0) and cfg["joined"] == {"solo": joined, "fly": joined} and cfg["before_pool"]["alloc"]["solo"] == 30.0
        assert d["fund"]["closed"] == 30.0 and d["strategies"][0]["capital"] == 9000.0                                   # the earlier trade keeps its size
        assert await db.fund_events.count_documents({"_id": "pool-2026-12-24"}) == 1 and await db.fund_events.count_documents({"_id": fm.UPGRADE}) == 0
        await fm.save_settings({"pool": 5000}, "me")
        assert (await fm.sync())["strategies"][0]["capital"] == 5000.0                                                  # once: the owner's later change stays
    run(go())


def test_new_strategies_trades_carry_the_size_they_opened_with(fm):
    """The page's capital can be changed at any time; a trade that is already open or closed keeps the money it was opened with."""
    async def go():
        from core import db
        await db.solo_trades.insert_many([solo_doc("2026-12-28-night", ts(2026, 12, 27, 23, 30), ts(2026, 12, 28, 9), 80.0), solo_doc("2026-12-29-night", ts(2026, 12, 28, 23, 30), None, None, 8000.0, "open", pnl_now=30.0)])
        await db.satpaper_trades.insert_many([fly_doc("2027-01-02", 60.0), fly_doc("2027-01-09", None, 49, 0.5, "open", pnl_now=-10.0), {"_id": "2027-01-16", "expiry": "2027-01-16", "status": "skipped"}])
        rows = await fm.live_trades(0)
        by = {r["id"]: r for r in rows}
        assert set(by) == {"solo:2026-12-28-night", "solo:2026-12-29-night", "fly:2027-01-02", "fly:2027-01-09"} and [r["entry_t"] for r in rows] == sorted(r["entry_t"] for r in rows)
        by["solo:2026-12-28-night"]["close_t"] = None
        cfg = fm.clean_settings({"pool": 3000.0})
        r = {x["id"]: x for q in rows for x in fm.replay([q], cfg, fm.units())["rows"]}                  # each on its own: together they would wait for each other
        assert (r["solo:2026-12-28-night"]["k"], r["solo:2026-12-28-night"]["net"], r["solo:2026-12-28-night"]["margin"]) == (0.75, 60.0, 3000.0)       # $3,000 of the fund on a $4,000 page
        assert (r["solo:2026-12-29-night"]["k"], r["solo:2026-12-29-night"]["net"], r["solo:2026-12-29-night"]["margin"]) == (0.375, 11.25, 3000.0)     # opened on an $8,000 page: still $3,000 of the fund
        assert (r["fly:2027-01-02"]["k"], r["fly:2027-01-02"]["net"]) == (3.0, 180.0) and r["fly:2027-01-02"]["position"] == round(98 * .001 * 45152.4 * 2, 2) * 3
        assert r["fly:2027-01-09"]["margin"] == round(892.47 / 2 * 3, 2) and r["fly:2027-01-09"]["net"] == -30.0 and "half size" in by["fly:2027-01-09"]["label"] and by["fly:2027-01-09"]["status"] == "OPEN"
        assert await fm.live_trades(0, strats=("elite",)) == [] and [x["strat"] for x in await fm.live_trades(0, strats=("fly",))] == ["fly", "fly"]
        assert "fly:2027-01-02" not in {x["id"] for x in await fm.live_trades(0, joined={"fly": "2027-01-05T00:00:00+00:00"})}
    run(go())


def test_history_uses_the_pages_own_backtests_at_the_paper_bots_sizes(fm, monkeypatch):
    import solo
    s, f = fm.solo_history(), fm.fly_history()
    assert len(s) == 723 and abs(sum(x["net"] for x in s) - solo.BACKTEST["net_fixed"]) < 3 and min(x["net"] for x in s) == solo.BACKTEST["worst"]     # the One Trade Plan page's own figure
    assert len(f) == 72 and abs(sum(x["net"] for x in f) - 20072.6) < 1                         # one size for the page, the practice bot and the fund: $4,000 at 25x, the put and the call together
    worse = fm.solo_history(stress=True)                                                           # every row has its exit prices, so the "worse prices" test runs (it stopped on 29 Dec 2026)
    assert len(worse) == len(s) and sum(x["net"] for x in worse) < sum(x["net"] for x in s) and all(None not in t["exits"] for t in solo.backtest_data()["trades"])
    twice = fm.solo_history({**solo.DEFAULTS, "capital": 8000.0})
    assert abs(sum(x["net"] for x in twice) / sum(x["net"] for x in s) - 2) < 0.02
    # the money rule behind the pool: no two trades of the three strategies are ever open at the same time, and each is over by 17:30 (the One Trade Plan by 16:55) on its expiry day
    from datetime import date as _d
    import optpicks
    monkeypatch.setitem(optpicks.STATE, "rows", {"SSTR": optpicks.price_seq("SSTR", optpicks.history()["trades"]["SSTR"], dict(optpicks.SIZING_DEFAULT))})
    monkeypatch.setitem(optpicks.STATE, "sizing", dict(optpicks.SIZING_DEFAULT))
    picks = [x for x in fm.history_trades() if x["strat"] == "optpicks"]
    assert len(picks) == 494 - 19 and round(sum(x["net"] for x in picks)) == 11628       # "All trades together" in the Excel, with the One Trade Plan closed by 16:55 (owner, 29 Dec 2026): only the 19 Saturdays on which both would trade are skipped (25 before Fair Premium)
    al = sorted(s + f + picks, key=lambda x: x["entry_t"])
    assert all(a["exit_t"] <= b["entry_t"] for a, b in zip(al, al[1:]))
    assert {datetime.fromtimestamp(x["exit_t"], IST).strftime("%H:%M") for x in f} == {"17:30"} and max(datetime.fromtimestamp(x["exit_t"], IST).strftime("%H:%M") for x in s if x["label"] != "Night Strangle" and datetime.fromtimestamp(x["exit_t"], IST).hour < 20) == "16:55"


def test_signal_checks_of_the_two_new_strategies(fm):
    async def go():
        import satpaper as sp
        import solo
        from core import db, iso, now_utc
        now = ts(2026, 12, 25, 13, 0)
        solo.HEARTBEAT.update(computed_at=iso(datetime.fromtimestamp(now - 20, timezone.utc)), error=None)
        sp.HEARTBEAT.update(computed_at=iso(datetime.fromtimestamp(now - 20, timezone.utc)), error=None)
        await db.solo_trades.insert_one(solo_doc("2026-12-24-night", ts(2026, 12, 23, 23, 30), ts(2026, 12, 24, 8, 45), 28.76))
        for i in ("2026-12-24-up", "2026-12-24-range", "2026-12-25-night", "2026-12-25-up", "2026-12-25-range"):
            await db.solo_trades.insert_one({"_id": i, "status": "no trade", "why": "Down market"})
        for i in ("2026-12-05", "2026-12-12", "2026-12-19"):
            await db.satpaper_trades.insert_one({k: v for k, v in fly_doc(i, -20.0).items() if k not in ("share", "rv30")})
        a, b = await fm.check_solo(now), await fm.check_fly(now)
        assert [c["status"] for c in a] == ["OK"] * 5 and a[0]["detail"].startswith("6 checks since 24 Dec: 1 traded, 5 no trade by the rules, 0 skipped"), a
        assert [c["status"] for c in b] == ["OK", "OK", "WAIT", "OK"] and "3 weeks since 05 Dec: 3 traded" in b[0]["detail"], b
        await db.solo_trades.delete_one({"_id": "2026-12-25-night"})                       # a check with no record, two trades at once, a wrong size: each is seen
        await db.solo_trades.insert_one(solo_doc("2026-12-24-x", ts(2026, 12, 24, 5), ts(2026, 12, 24, 10), 1.0))
        await db.satpaper_trades.replace_one({"_id": "2027-01-02"}, {**fly_doc("2027-01-02", -20.0), "share": 1.0, "rv30": 0.8}, upsert=True)      # a trade in a volatile week, under the rule of 29 Dec 2026
        a, b = await fm.check_solo(now), await fm.check_fly(ts(2027, 1, 3, 13, 0))
        assert a[0]["status"] == "FAIL" and "2026-12-25-night" in a[0]["detail"] and a[2]["status"] == "FAIL" and b[2]["status"] == "FAIL"
    run(go())


def test_a_page_size_change_does_not_multiply_the_funds_past(fm):
    """23 Dec 2026: the owner re-sized the Option Picks page ($4,000 -> $7,000 -> $35,000) and each time every past Option Picks trade of the fund grew with it,
    up to 8.75 times: a -$298 day became -$2,608, more than the fund stop."""
    cfg = plan(fm)
    frozen = {"optpicks:1": {"decision": "TAKEN", "reason": None, "k": 1.0, "margin": 4000.0}}                     # taken when one page-size trade needed $4,000
    then = fm.replay([tr(1, "optpicks", ts(2026, 12, 5, 17), ts(2026, 12, 5, 17, 30), -298.10)], cfg, UNIT, frozen=frozen)
    big = {**UNIT, "optpicks": {"capital": 35000.0, "margin": 35000.0, "position": 875000.0}}                        # the page re-sized: the same trade is re-priced 8.75 times larger
    now = fm.replay([tr(1, "optpicks", ts(2026, 12, 5, 17), ts(2026, 12, 5, 17, 30), -2608.39)], cfg, big, frozen=frozen)
    a, b = then["rows"][0], now["rows"][0]
    assert a["net"] == -298.10 and abs(b["net"] - a["net"]) < 0.01 and abs(now["state"]["closed"] - then["state"]["closed"]) < 0.01
    assert b["margin"] == 4000.0 and b["position"] == 100000.0 and b["k"] == round(4000 / 35000, 4)                 # the fund's own money, unchanged
    assert now["state"]["stop_all"] is None and now["state"]["strategies"]["optpicks"]["paused"] is None             # -$298 trips nothing
    # what the old arithmetic did: the stored multiple times today's page-size result
    bad = fm.replay([tr(1, "optpicks", ts(2026, 12, 5, 17), ts(2026, 12, 5, 17, 30), -2608.39)], cfg, big, frozen={"optpicks:1": {"decision": "TAKEN", "reason": None, "k": 1.0}})
    assert bad["rows"][0]["net"] == -2608.39 and bad["state"]["stop_all"] and bad["state"]["strategies"]["optpicks"]["paused"]
    # a change of leverage alone (same capital): the position the fund opened is what is kept
    lev = {**UNIT, "optpicks": {"capital": 4000.0, "margin": 4000.0, "position": 40000.0}}                           # 25x -> 10x: one page-size trade is 2.5 times smaller
    fz = {"optpicks:1": {"decision": "TAKEN", "reason": None, "k": 1.0, "margin": 4000.0, "position": 100000.0}}
    r = fm.replay([tr(1, "optpicks", ts(2026, 12, 5, 17), ts(2026, 12, 5, 17, 30), -298.10 / 2.5)], cfg, lev, frozen=fz)["rows"][0]
    assert abs(r["net"] - (-298.10)) < 0.01 and r["position"] == 100000.0
    assert fm.frozen_k({"k": 0.5}, UNIT["solo"], 1.0) == 0.5 and fm.frozen_k({}, UNIT["solo"], 0.7) == 0.7           # an old record with no money figures keeps its multiple
    # Elite 4 Edge and Flush Short store each trade's result once: for them the stored multiple is the size, whatever the page's unit becomes later
    assert fm.REPRICED == {"optpicks"} and fm.frozen_k({"k": 1.0, "margin": 1000.0, "position": 10000.0}, {"margin": 2000.0, "position": 20000.0}, 1.0, False) == 1.0
    twice = {**UNIT, "solo": {"capital": 10000.0, "margin": 2000.0, "position": 20000.0}}
    e = fm.replay([tr(1, "solo", ts(2026, 12, 5, 9), ts(2026, 12, 5, 11), -200.0)], cfg, twice, frozen={"solo:1": {"decision": "TAKEN", "reason": None, "k": 1.0, "margin": 1000.0, "position": 10000.0}})
    assert e["rows"][0]["net"] == -200.0
    # a skipped trade stays skipped whatever the sizes say
    sk = fm.replay([tr(1, "optpicks", ts(2026, 12, 5, 17), ts(2026, 12, 5, 17, 30), 500.0)], cfg, big, frozen={"optpicks:1": {"decision": "SKIPPED", "reason": "strategy paused (paused by an admin)", "k": 1.0, "margin": 0.0}})
    assert sk["rows"][0]["decision"] == "SKIPPED" and sk["rows"][0]["net"] is None and sk["state"]["closed"] == 0.0


def test_the_book_survives_a_page_resize_and_the_repair_of_23_dec_runs_once(fm, monkeypatch):
    """The live case end to end: the fund takes an Option Picks trade at the $4,000 page size, the owner re-sizes the page to $35,000, and the fund's
    result must stay what it was. Then the repair: a book left by the old arithmetic (a false stop, two false skips, multiplied log lines) is put right once."""
    async def go():
        from core import db
        await fm.sync()
        await fm.save_settings({"pool": 4000.0}, "me")                      # a pool of one $4,000 page, so the figures stay those of 23 Dec
        t = int(datetime.now(timezone.utc).timestamp())
        picks = [("optpicks:SSTR-A", t + 5, t + 50, -298.10)]

        async def live(start_t, sizing=None, strats=None, joined=None):                               # Option Picks prices its past trades at the page size of the moment
            f = (sizing["put_capital"] + sizing["call_capital"]) / 4000.0
            return [{"id": i, "strat": "optpicks", "entry_t": a, "exit_t": b, "status": "CLOSED", "net": round(n * f, 2), "label": "Short straddle"} for i, a, b, n in picks]
        monkeypatch.setattr(fm, "live_trades", live)
        d = await fm.sync()
        doc = await db.fund_trades.find_one({"_id": "optpicks:SSTR-A"})
        assert (doc["decision"], doc["k"], doc["margin"], doc["position"]) == ("TAKEN", 1.0, 4000.0, 100000.0) and d["fund"]["closed"] == -298.10
        await db.opt_settings.update_one({"_id": "sizing"}, {"$set": {"put_capital": 17500.0, "call_capital": 17500.0}}, upsert=True)      # the owner re-sizes the page
        d = await fm.sync()
        row = d["ledger"][0]
        assert abs(d["fund"]["closed"] - (-298.10)) < 0.01 and d["fund"]["stop_all"] is None and not d["strategies"][1]["paused"]     # the old arithmetic: -$2,608.39 and a fund stop
        assert (row["margin"], row["position"], row["k"], row["unit_net"]) == (4000.0, 100000.0, round(4000 / 35000, 4), -2608.38) and d["strategies"][1]["unit_capital"] == 35000.0
        assert await db.fund_events.count_documents({"_id": fm.REPAIR}) == 1 and await fm.repair(fm.units()) is None       # the repair ran on the first pass; never again

        # ---- the book as the old arithmetic left it on 23 Dec 2026
        picks.append(("optpicks:SSTR-B", t + 100, t + 150, -67.63))        # the trade of 22 Dec: skipped for a fund stop that never happened
        await db.fund_events.delete_one({"_id": fm.REPAIR})
        await db.fund_trades.update_one({"_id": "optpicks:SSTR-A"}, {"$unset": {"position": ""}})                         # records of that time hold the margin only
        await db.fund_trades.insert_many([
            {"_id": "optpicks:SSTR-B", "strat": "optpicks", "decision": "SKIPPED", "reason": "fund stopped (fund down $2,608 from its peak, limit $2,500)", "k": 0.1143, "margin": 0.0, "entry_t": t + 100},
            {"_id": "solo:x", "strat": "solo", "decision": "SKIPPED", "reason": "strategy paused (down $1,682 from its peak, limit $880)", "k": 1.0, "margin": 0.0, "entry_t": t + 60},
            {"_id": "solo:z", "strat": "solo", "decision": "SKIPPED", "reason": "strategy paused (paused by an admin)", "k": 1.0, "margin": 0.0, "entry_t": t + 80}])
        await db.fund_events.delete_many({"_id": {"$regex": "^(closed|taken|skipped):"}})
        await db.fund_events.insert_many([{"_id": "fund_stop:fund:1", "kind": "fund_stop", "text": "Fund stopped: fund down $2,608 from its peak, limit $2,500."},
                                          {"_id": "pause:optpicks:1", "kind": "pause", "text": "Option Picks · pick 5 paused: down $1,682 from its peak, limit $880."},
                                          {"_id": "target:fund:1", "kind": "target", "text": "Monthly target reached: 2026-12 is up $4,891 (48.9%)."},
                                          {"_id": "skipped:optpicks:SSTR-B", "kind": "skipped", "text": "Option Picks · pick 5 · Short straddle: not taken by the fund (fund stopped (fund down $2,608 from its peak, limit $2,500))."},
                                          {"_id": "closed:optpicks:SSTR-A", "kind": "closed", "text": "Option Picks · pick 5 · Short straddle: closed −$2,608.39 for the fund."},
                                          {"_id": "closed:solo:pl1-0", "kind": "closed", "text": "Elite 4 Edge · P&L #1 LONG: closed +$351.27 for the fund."},
                                          {"_id": "control:1", "kind": "control", "text": "Elite 4 Edge paused by me."}])
        d = await fm.sync()
        led = {x["_id"]: x async for x in db.fund_trades.find({})}
        assert set(led) == {"optpicks:SSTR-A", "optpicks:SSTR-B", "solo:z"}                        # a skip the owner's own pause caused is the owner's decision: kept
        assert led["optpicks:SSTR-A"]["position"] == 100000.0 and "repair" in led["optpicks:SSTR-A"]["position_from"]      # margin x the page's 25x, written down
        assert (led["optpicks:SSTR-B"]["decision"], led["optpicks:SSTR-B"]["margin"], led["optpicks:SSTR-B"]["position"]) == ("TAKEN", 4000.0, 100000.0)   # decided again by the rules
        assert abs(d["fund"]["closed"] - (-298.10 - 67.63)) < 0.02 and d["fund"]["stop_all"] is None
        ev = {x["_id"]: x async for x in db.fund_events.find({})}
        assert not {"fund_stop:fund:1", "pause:optpicks:1", "target:fund:1", "skipped:optpicks:SSTR-B"} & set(ev)
        assert "closed −$298.10 for the fund" in ev["closed:optpicks:SSTR-A"]["text"]                 # the multiplied line is written again at the true amount
        assert ev["taken:optpicks:SSTR-B"]["text"].endswith("$4,000 (decided again after the correction of 23 Dec 2026).")
        assert {"closed:solo:pl1-0", "control:1"} <= set(ev) and ev[fm.REPAIR]["kind"] == "correction" and "2 trades skipped because of them are decided again" in ev[fm.REPAIR]["text"]
        n = len(ev)
        await fm.sync()
        assert await fm.repair(fm.units()) is None and await db.fund_events.count_documents({}) == n and await db.fund_trades.count_documents({}) == 3     # once only
    run(go())


def test_only_an_admin_can_change_the_plan_or_press_a_control():
    from test_access_control import load_server
    server = load_server()
    from fastapi.testclient import TestClient
    from auth_core import current_user
    server.app.dependency_overrides[current_user] = lambda: {"id": "u1", "email": "viewer@example.com", "role": "user"}
    try:
        c = TestClient(server.app, raise_server_exceptions=False)
        assert c.put("/api/fund/settings", json={"capital": 5000}).status_code == 403
        assert c.post("/api/fund/control", json={"action": "stop_all"}).status_code == 403
    finally:
        server.app.dependency_overrides.clear()
