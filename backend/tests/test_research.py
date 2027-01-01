"""Research & Edge page (owner, 28 Nov 2026): counts add up, results come from the strategies' own data, and no rules are shown."""
import asyncio
import json

import pytest

import research


@pytest.fixture(autouse=True)
def nothing_earned(monkeypatch):
    import showing

    async def away():
        return frozenset(showing.PAGE)
    monkeypatch.setattr(showing, "hidden", away)


def test_overview_totals_add_up_and_show_no_rules(monkeypatch):
    async def no_kept():
        return []
    monkeypatch.setattr(research, "kept", no_kept)
    out = asyncio.run(research.overview())
    assert out["totals"]["tested"] == sum(f["tested"] for f in out["funnel"]) == 44312 + 179 + 19833      # docs/RESEARCH_EDGE_COUNTS.md
    assert out["totals"]["kept"] == sum(f["kept"] for f in out["funnel"]) == 7 and out["totals"]["searches"] == 5
    assert out["totals"]["years"] >= 6.2 and out["totals"]["since"] == "2020-09-01" and all(d["years"] > 0 for d in out["data"])
    shown = {**{k: out[k] for k in ("data", "steps", "note")}, "funnel": [{k: v for k, v in f.items() if k != "page"} for f in out["funnel"]]}
    text = json.dumps(shown)          # every text of the page; not "page" (an address, never shown) nor "changes" (admins only, names a retired page)
    for w in ("RSI", "ATR", "SMA"):
        assert w not in text, w
    for w in ("straddle", "strangle", "candles in a row", "17:00", "17:10", "17:06", "17:04", "23:30", "09:30", "12:30", "5%", "4%", "3%", "2x", "$16", "$18"):      # no rule: no structure, clock time, distance or stop
        assert w not in text.lower(), w


def test_row_return_is_net_over_capital_and_per_year():
    r = research._row("X", "src", "2024-01-01", "2026-01-01", 100, 55, 2000.0, 4000.0, "Paper trading")
    assert r["win_rate"] == 0.55 and r["return"] == 0.5 and r["years"] == 2.0 and abs(r["per_year"] - 0.25) < 1e-9
    r = research._row("Z", "src", "2024-01-01", "2026-01-01", 100, 55, 12000.0, 4000.0, "Paper trading", compound=True)
    assert abs(r["per_year"] - 1.0) < 1e-9                       # 4x in 2 years compounded = doubling each year
    r = research._row("Y", "src", None, None, 0, 0, None, 4000.0, "Paper trading")
    assert r["win_rate"] is None and r["return"] is None and r["per_year"] is None


def test_kept_reads_option_picks_from_its_own_rows(monkeypatch):
    import optpicks as op
    import straddle

    async def no_backtest(bot="sb"):
        raise RuntimeError("no workbook")
    monkeypatch.setattr(straddle, "backtest", no_backtest)
    rows = op.STATE.get("rows")
    op.STATE["rows"] = None
    try:
        out = asyncio.run(research.kept())
        assert not any(r["strategy"].startswith("Option Picks") for r in out)
    finally:
        op.STATE["rows"] = rows


def test_verdict_proven_only_when_every_bar_is_met():
    good = {"2024": 100.0, "2025": 50.0, "2026": 10.0}
    assert research.verdict(160.0, 0.66, 2.9, 860, good) == ("Proven", [])
    assert research.verdict(160.0, 0.41, 3.9, 498, good) == ("Profitable", ["win rate below 50%"])
    assert research.verdict(160.0, 0.6, 2.9, 860, {**good, "2025": -5.0}) == ("Profitable", ["loss in 2025"])
    assert research.verdict(288.0, 0.86, 0.1, 7, {"2026": 288.0}) == ("Profitable", ["less than 2 years tested"])
    assert research.verdict(50.0, 0.6, 2.5, 40, good) == ("Profitable", ["fewer than 100 trades"])
    assert research.verdict(-10.0, 0.6, 3.0, 300, good)[0] == "Not profitable"


def test_row_carries_verdict_and_stage():
    r = research._row("X", "src", "2024-01-01", "2026-06-01", 300, 180, 900.0, 1000.0, "Paper trading", yearly={"2024": 300.0, "2025": 400.0, "2026": 200.0})
    assert r["status"] == "Proven" and r["stage"] == "Paper trading" and r["status_why"] == []


def test_merge_counts_each_trade_once():
    R = research._row
    rows = [R("Elite 4 Edge", "s", "2023-01-01", "2026-11-28", 500, 205, 23000.0, 5000.0, "Paper trading", page="/elite-4-edge", yearly={"2023": 1.0}),
            R("Option Picks · compounded ★ Recommended", "s", "2024-01-01", "2026-11-26", 860, 568, 153000.0, 4000.0, "Paper trading", page="/option-picks", compound=True),
            R("Option Picks · fixed size", "s", "2024-01-01", "2026-11-26", 860, 568, 15000.0, 4000.0, "Paper trading", page="/option-picks", yearly={"2024": 3.0, "2025": 8.0, "2026": 3.0}),
            R("Straddle Bot", "s", "2024-07-01", "2026-11-25", 878, 562, 4362.0, 1000.0, "Paper trading", page="/straddle-bot"),
            R("Candle Runs", "s", "2023-01-02", "2026-11-28", 492, 256, 25900.0, 10000.0, "Paper trading", page="/candle-runs", yearly={"2023": 6.0, "2024": 2.0})]
    out, comb = research.merge(rows)
    counted = [r["strategy"] for r in out if r["counted"]]
    assert counted == ["Option Picks · fixed size", "Elite 4 Edge"]
    assert comb["trades"] == 860 + 500 and comb["net"] == 15000.0 + 23000.0 and comb["capital"] == 9000.0
    assert comb["yearly"] == {"2023": 1.0, "2024": 3.0, "2025": 8.0, "2026": 3.0} and comb["ideas"] == 2
    assert out[0]["strategy"] == "Option Picks · fixed size" and all(r["same_as"] for r in out if not r["counted"])
    _, none = research.merge([])
    assert none is None


def test_merge_counts_elite_when_its_parts_are_not_shown():
    R = research._row
    rows = [R("Elite 4 Edge", "s", "2023-01-01", "2026-11-28", 500, 205, 23000.0, 5000.0, "Paper trading", page="/elite-4-edge"),
            R("Option Picks · fixed size", "s", "2024-01-01", "2026-11-26", 860, 568, 15000.0, 4000.0, "Paper trading", page="/option-picks")]
    out, comb = research.merge(rows)
    assert [r["strategy"] for r in out if r["counted"]] == ["Option Picks · fixed size", "Elite 4 Edge"]
    assert comb["net"] == 38000.0 and comb["ideas"] == 2
    out, _ = research.merge(rows + [R("Candle Runs", "s", "2023-01-02", "2026-11-28", 492, 256, 25900.0, 10000.0, "Paper trading", page="/candle-runs")])
    assert next(r for r in out if r["strategy"] == "Candle Runs")["counted"] is False


def test_december_counts_are_the_sum_of_their_records():
    """docs/RESEARCH_EDGE_COUNTS.md lists each count with its record: the rows on the page are those sums."""
    f = {x["kept_as"]: x for x in research.FUNNEL}
    assert f["Saturday Fly"]["tested"] == 10 + 14 + 12 + 27 + 5 + 111
    assert f["One Trade Plan"]["tested"] == 4338 + 1632 + 264 + 3525 + 4725 + 4725 + 156 + 95 + 6 + 198 + 45 + 124
    assert f["Saturday Fly"]["page"] == "/saturday-sl2x" and f["One Trade Plan"]["page"] == "/solo-plan"
    assert all(x["kept"] >= 1 for x in research.FUNNEL)                      # owner, 28 Nov 2026: searches that kept nothing are not listed
    assert not any("Market Plan" in x["kept_as"] or "Night Strangle" in x["kept_as"] for x in research.FUNNEL)


def test_saturday_fly_and_one_trade_plan_rows_are_their_pages_numbers():
    import satfly
    import solo
    out = asyncio.run(research.kept())
    by = {r["strategy"]: r for r in out}
    o = satfly.overview()
    fly = by["Saturday Fly"]
    assert (fly["trades"], fly["wins"], fly["net"], fly["capital"], fly["page"]) == (o["stats"]["trades"], o["stats"]["wins"], o["stats"]["net"], satfly.CAPITAL, "/saturday-sl2x")
    assert fly["yearly"] == {y["year"]: y["net"] for y in o["yearly"] if y["year"] != "Total"} and "Total" not in fly["yearly"]
    one = by[solo.SOLO]
    s = solo.backtest_data()["summary"]
    assert (one["trades"], one["wins"], one["net"], one["capital"], one["page"]) == (723, 631, 4001.53, 4000.0, "/solo-plan")
    assert abs(one["per_year"] - s["per_year"]) < 0.0006 and one["yearly"] == s["years"]          # the same yearly figure as its own page
    assert one["status"] == "Proven" and fly["status"] == "Profitable" and one["stage"] == fly["stage"] == "Paper trading"
    assert "not a clean unseen year" in one["note"] and "few trades" in fly["note"]                # the limits are said on the row
    for r in (one, fly):                                                                             # no rule in the row either
        for w in ("strangle", "put", "call", "23:30", "09:30", "wing", " 5x"):
            assert w not in (r["note"] + r["source"]).lower(), w


def test_one_trade_plan_row_follows_the_bots_own_sizes():
    import solo
    a = asyncio.run(research.one_trade(dict(solo.DEFAULTS)))
    b = asyncio.run(research.one_trade({**solo.DEFAULTS, "capital": 8000.0}))
    assert abs(b["net"] - 2 * a["net"]) < 0.01 * a["net"] and b["capital"] == 8000.0 and abs(b["return"] - a["return"]) < 0.02      # lots round down
    assert a["trades"] == b["trades"] == 723


def test_two_new_ideas_are_counted_once_each():
    R = research._row
    rows = [R("Option Picks · fixed size", "s", "2024-01-01", "2026-12-18", 735, 553, 13000.0, 4000.0, "Paper trading", page="/option-picks"),
            R("Saturday Fly", "s", "2024-01-06", "2026-12-19", 155, 112, 16369.22, 4000.0, "Paper trading", page="/saturday-sl2x"),
            R("One Trade Plan", "s", "2024-02-02", "2026-12-18", 1012, 864, 11277.42, 4000.0, "Paper trading", page="/solo-plan", months=35)]
    out, comb = research.merge(rows)
    assert [(r["idea"], r["counted"]) for r in out] == [("straddle", True), ("fly", True), ("one", True)]
    assert comb["ideas"] == 3 and comb["trades"] == 735 + 155 + 1012 and comb["capital"] == 12000.0
    assert abs(out[2]["per_year"] - 11277.42 / 4000 / (35 / 12)) < 1e-9


def test_a_user_gets_no_row_of_a_page_he_cannot_open(monkeypatch):
    out = asyncio.run(research.overview({"/straddle-bot", "/real-account", "/solo-plan"}, admin=False))
    assert out["changes"] == [] and not any(f.get("page") == "/solo-plan" for f in out["funnel"])
    assert not any(r["strategy"] == "One Trade Plan" for r in out["kept"]) and any(r["strategy"] == "Saturday Fly" for r in out["kept"])
    assert out["totals"]["tested"] == sum(f["tested"] for f in out["funnel"]) == 44312 + 179 and out["totals"]["kept"] == 6 and out["totals"]["searches"] == 4
    assert "One Trade Plan" not in json.dumps({k: out[k] for k in ("data", "funnel", "kept", "combined", "changes", "steps", "note")})
    full = asyncio.run(research.overview())
    assert full["changes"] and any(f.get("page") == "/solo-plan" for f in full["funnel"]) and any(r["strategy"] == "One Trade Plan" for r in full["kept"])


def test_the_research_endpoint_hides_the_admin_only_plan_from_users():
    import inspect
    import server
    src = inspect.getsource(server.research_get)
    assert '"/solo-plan"' in src and "admin=viewer.is_admin(u)" in src
