"""Backtest Results page (owner, 30 Nov 2026; admin only) and the rule cards: figures come from the strategies' own data, and users get no rules."""
import asyncio
import json

import flush
import optpicks as op
import results
import satfly
import viewer


def test_row_drawdown_is_positive_and_percent_by_size_kind():
    r = results.row("X", "/x", "data", "size", "2024-01-01", "2025-01-01", 1000.0, 10, 6, 4, 500.0, 100.0, 400.0, -80.0, -250.0)
    assert (r["max_dd"], r["max_dd_pct"], r["dd_of"], r["win_rate"], r["return"]) == (250.0, 0.25, "capital", 0.6, 0.4)
    r = results.row("X", "/x", "data", "size", "2024-01-01", "2025-01-01", 1000.0, 10, 6, 4, 500.0, 100.0, 400.0, -80.0, -250.0, -0.12, compound=True, main=False)
    assert (r["max_dd"], r["max_dd_pct"], r["dd_of"], r["main"]) == (250.0, 0.12, "peak", False)
    r = results.row("X", "/x", "data", "size", None, None, 1000.0, 45, 32, 13, None, None, 1086.3, None, None)
    assert r["gross"] is None and r["worst"] is None and r["max_dd"] is None and r["max_dd_pct"] is None


def test_saturday_row_equals_its_page():
    r = results.saturday_rows()[0]
    s = satfly.overview()["stats"]
    assert (r["trades"], r["wins"], r["losses"], r["gross"], r["net"], r["worst"], r["max_dd"]) == (112, 87, 25, s["gross"], 10922.15, -589.63, s["max_dd"])
    assert round(r["max_dd_pct"], 4) == round(s["max_dd"] / 4000, 4) and r["page"] == "/saturday-sl2x"


def test_flush_replay_row_and_journal_row(monkeypatch):
    import flush                                   # the module results.py will import now (another test may have reloaded it)
    rows = [{"status": "CLOSED", "time_ist": "2026-11-05 10:00", "exit_t": 1, "gross": 60.0, "fees": 10.0, "net": 50.0},
            {"status": "CLOSED", "time_ist": "2026-11-09 10:00", "exit_t": 2, "gross": -70.0, "fees": 10.0, "net": -80.0},
            {"status": "CLOSED", "time_ist": "2026-11-12 10:00", "exit_t": 3, "gross": 40.0, "fees": 10.0, "net": 30.0},
            {"status": "OPEN", "time_ist": "2026-11-29 10:00", "gross": 5.0, "fees": 1.0, "net": 4.0}]
    monkeypatch.setitem(flush.STATE, "data", {"rows": rows[::-1]})
    replay, site = results.flush_rows()
    assert (replay["trades"], replay["wins"], replay["losses"], replay["net"]) == (45, 32, 13, 1086.3) and replay["worst"] is None and replay["note"]
    assert (site["trades"], site["wins"], site["losses"], site["gross"], site["fees"], site["net"], site["worst"], site["max_dd"]) == (3, 2, 1, 30.0, 30.0, 0.0, -80.0, 80.0)
    assert site["main"] is False


def test_overview_survives_strategies_that_are_not_loaded(monkeypatch):
    import straddle

    async def no_backtest(bot="sb"):
        raise RuntimeError("no workbook")
    monkeypatch.setattr(straddle, "backtest", no_backtest)
    out = asyncio.run(results.overview())
    names = {r["strategy"] for r in out["rows"]}
    assert {"Flush Short", satfly.NAME} <= names and out["strategies"] == len(names)


def test_rules_never_reach_users():
    f = viewer.flush_view({"rules": flush.RULES, "rows": [], "all": {"net": 1.0, "max_drawdown": -5.0}})
    assert "rules" not in f and "RSI" not in json.dumps(f)
    o = viewer.optpicks_view({"name": "Option Picks", "rules": op.rules_text(dict(op.SIZING_DEFAULT)), "strategies": [], "backtest": {}})
    assert "rules" not in o and "17:00" not in json.dumps(o)
    s = viewer.satfly_view({**satfly.overview(), "is_admin": False})
    assert "rules" not in s
    assert len(flush.RULES) == 4 and len(op.rules_text(dict(op.SIZING_DEFAULT))) == 6 and len(satfly.RULES) == 6


def test_one_trade_plan_row_equals_its_page(monkeypatch):
    """It joined this table on 23 Dec 2026: the page says every strategy and it was not there."""
    import asyncio
    import solo

    async def cfg():
        return dict(solo.DEFAULTS)
    monkeypatch.setattr(solo, "settings", cfg)
    r = asyncio.run(results.one_trade_rows())[0]
    s = solo.backtest_data()["summary"]
    assert (r["strategy"], r["page"], r["trades"], r["wins"], r["losses"]) == (solo.SOLO, "/solo-plan", 977, s["wins"], s["losses"])
    assert r["net"] == s["net_fixed"] == 8013.75 and r["max_dd"] == s["max_dd"] == 566.89 and r["worst"] == s["worst"] and round(r["max_dd_pct"], 3) == s["max_dd_pct"]
    assert abs(r["gross"] - r["fees"] - r["net"]) < 0.02 and r["capital"] == 4000.0 and r["compound"] is False

    async def none():
        return []
    monkeypatch.setattr(results, "straddle_rows", none)
    out = asyncio.run(results.overview())
    names = [x["strategy"] for x in out["rows"]]
    assert solo.SOLO in names and names.index(solo.SOLO) == names.index("Saturday Fly") + 1          # next to the other option strategies
