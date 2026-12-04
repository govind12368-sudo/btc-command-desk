"""Combined $10,000 25x journal (owner, 4 Dec 2026): totals equal the owner's workbook
(Option_Picks_and_Saturday_SL2x_fresh_audit_4Dec2026.xlsx, sheet "Combined $10,000 25x", column "Fixed capital", view 2 = real traded prices).
The page is admin only and costs the server nothing after the first call."""
import inspect
from datetime import date
from pathlib import Path

import combined
import ui_prefs


def test_totals_equal_the_workbook():
    s = combined.overview()["stats"]
    assert (s["trades"], s["wins"], s["losses"]) == (826, 493, 333)
    assert round(s["win_rate"], 4) == 0.5969
    assert (s["gross"], s["fees"], s["net"], s["final_equity"]) == (155703.09, 51640.25, 104062.84, 114062.84)
    assert (s["best"], s["worst"], s["avg_win"], s["avg_loss"]) == (4846.85, -5748.27, 446.99, -349.26)
    assert (s["max_dd"], s["lowest_balance"], s["max_qty"]) == (11090.02, 2088.16, 4.621)
    assert round(s["return"], 3) == 10.406 and round(s["max_dd_pct"], 3) == 1.109 and round(s["reward_risk"], 2) == 1.28


def test_by_year_and_by_strategy_add_up():
    o = combined.overview()
    years = {y["year"]: y for y in o["yearly"]}
    assert (years["2024"]["net"], years["2025"]["net"], years["2026"]["net"]) == (27624.18, 32732.81, 43705.85)
    assert (years["2024"]["trades"], years["2025"]["trades"], years["2026"]["trades"]) == (248, 329, 249)
    assert years["Total"]["net"] == 104062.84 and years["Total"]["equity"] == 114062.84
    parts = {p["strategy"]: p for p in o["by_strategy"]}
    assert (parts["Option Picks"]["trades"], parts["Saturday SL 2x"]["trades"]) == (691, 135)
    assert abs(parts["Option Picks"]["net"] + parts["Saturday SL 2x"]["net"] - 104062.84) < 0.02
    c = o["counts"]
    assert (c["picks_traded"], c["saturday_traded"]) == (691, 135)
    assert c["picks_days"] == c["picks_traded"] + c["picks_saturday_expiry_skipped"] + c["picks_no_real_trade"]
    assert c["saturday_weeks"] == c["saturday_traded"] + c["saturday_no_real_trade"]


def test_one_pot_fixed_size_and_no_overlap():
    rows = combined.overview()["trades"]
    assert [r["n"] for r in rows] == list(range(1, 827)) and rows == sorted(rows, key=lambda r: r["entry_ist"])
    for r in rows:
        if r["strategy"] == "Option Picks":
            assert abs(r["qty"] - combined.size("Picks", 10000, 25, r["price"])) < 1e-9          # half the pot on each leg, from $10,000 every time
            assert date.fromisoformat(r["day"]).weekday() != 5                                    # never on a Saturday expiry
            assert r["wing_put"] is None
        else:
            assert abs(r["qty"] - combined.size("Saturday", 10000, 25, r["price"])) < 1e-9       # the whole pot
            assert date.fromisoformat(r["day"]).weekday() == 5 and r["wing_put"] < r["strike"] < r["wing_call"]
    assert combined.size("Picks", 10000, 25, 50000) == 2.5 and combined.size("Saturday", 10000, 25, 50000) == 5.0
    assert rows[-1]["equity"] == 114062.84 and rows[-1]["cumulative"] == 104062.84
    assert sum(r["net"] <= 0 for r in rows) == 333                                                # losing trades are in the journal


def test_risk_reward_block():
    o = combined.overview()
    rr = o["risk_reward"]
    assert rr["planned"] == "1 : 1" and rr["stop_multiple"] == 2.0
    assert round(rr["realised"], 2) == 1.28 and round(rr["breakeven_win_rate"], 3) == 0.439 and rr["win_rate"] > rr["breakeven_win_rate"]
    # the honest part: at this size one Saturday beyond a wing costs most of the pot, and the worst case is more than the pot
    assert 0.85 < rr["saturday_wing_loss_pct"] < 1.0 and rr["saturday_wing_loss_max"] > combined.CAPITAL
    assert any(x["label"] == "Risk : reward" for x in o["rules"]) and any(x["label"] == "Combination rule" for x in o["rules"])


def test_admin_only_and_static():
    assert "/combined-10k" in ui_prefs.PAGES
    src = (Path(__file__).resolve().parents[1] / "server.py").read_text().split('@api.get("/combined-10k")')[1].split("@api.")[0]
    assert "Depends(admin_user)" in src and "combined.overview()" in src                          # users cannot fetch the journal or its rules
    assert combined.overview() is combined.overview()                                             # priced once, then served from memory
    body = inspect.getsource(combined)
    for w in ("httpx", "requests", "db.", "asyncio", "create_task"):                              # no database, no Delta call, no background work
        assert w not in body, w
