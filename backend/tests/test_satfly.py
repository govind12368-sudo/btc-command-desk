"""Saturday SL 2x journal (owner, 30 Nov 2026): $4,000 fixed size. Totals equal the owner's workbook
(BTC_iron_fly_audit_and_Saturday_rule.xlsx, sheet "Saturday SL 2x $4,000 journal", column "$4,000 · Fixed"), and users get no rules."""
import json
from datetime import date

import satfly
import viewer


def test_totals_equal_the_workbook():
    s = satfly.overview()["stats"]
    assert (s["trades"], s["wins"], s["losses"], s["stops"]) == (151, 110, 41, 19)
    assert round(s["win_rate"], 4) == 0.7285
    assert (s["gross"], s["fees"], s["net"], s["final_equity"]) == (20832.55, 5115.94, 15716.61, 19716.61)
    assert (s["best"], s["worst"], s["avg_win"], s["avg_loss"]) == (768.02, -969.13, 284.0, -378.61)
    assert (s["max_dd"], s["lowest_balance"], s["max_qty"]) == (1618.85, 2651.49, 0.977)
    assert round(s["return"], 4) == 3.9292 and round(s["max_dd_pct"], 4) == 0.3791 and round(s["reward_risk"], 2) == 0.75


def test_fixed_size_and_running_capital():
    o = satfly.overview()
    rows = o["trades"]
    assert rows[0]["qty"] == 0.918 and rows[1]["qty"] == 0.898 and rows[2]["qty"] == 0.977     # sized from $4,000 every time, never from the profit
    assert all(abs(r["qty"] - satfly.size(4000, 10, r["spot"])) < 1e-9 for r in rows)
    assert (rows[0]["net"], rows[0]["equity"]) == (270.34, 4270.34) and (rows[1]["net"], rows[1]["equity"]) == (-918.47, 3351.87)
    assert rows[-1]["equity"] == 19716.61 and rows[-1]["cumulative"] == 15716.61
    assert all(abs(r["equity"] - r["capital_before"] - r["net"]) < 0.011 for r in rows)
    assert all(date.fromisoformat(r["day"]).weekday() == 5 for r in rows)                      # every expiry is a Saturday
    assert [r["n"] for r in rows] == list(range(1, 152)) and rows == sorted(rows, key=lambda r: r["day"])
    assert sum(r["net"] <= 0 for r in rows) == 41                                               # losing trades are in the journal


def test_tables_add_up():
    o = satfly.overview()
    years = {y["year"]: y for y in o["yearly"]}
    assert (years["2024"]["net"], years["2025"]["net"], years["2026"]["net"]) == (5901.74, 3713.8, 6101.08)
    assert years["Total"]["net"] == 15716.61 and years["Total"]["trades"] == 151 == sum(m["trades"] for m in o["monthly"])
    assert o["monthly"][-1]["equity"] == 19716.61 and o["curve"][-1]["v"] == 19716.61 and len(o["curve"]) == 151


def test_users_get_no_rule():
    out = viewer.satfly_view({**satfly.overview(), "is_admin": False})
    text = json.dumps(out)
    for w in ("rule", "method", "caveats", "SL 2x", "2x", "wing", "body", "credit", "Stop", "exit", "entry_ist", "leverage", "qty", "worst", "max_dd", "drawdown", "21:30", "iron", "5%"):
        assert w not in text, w
    assert out["name"] == "Saturday Pick" and out["viewer"] is True
    assert out["stats"]["net"] == 15716.61 and len(out["trades"]) == 151 and set(out["trades"][0]) == set(viewer.SAT_TRADE_KEEP)
