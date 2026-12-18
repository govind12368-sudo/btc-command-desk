"""Saturday Fly journal, hold to settlement (owner, 30 Nov 2026 as "Saturday SL 2x"; stop removed 18 Dec 2026): $4,000 fixed size. Totals equal the
study workbook "Saturday fly hold to settlement - backtest.xlsx" (research2/satbest: 154 Saturdays, net $17,688.33, worst -$1,182.89, max drawdown
$1,407.84), whose engine reproduced the previous 151-trade journal to the cent before the stop was removed. Users get no rules."""
import json
from datetime import date

import satfly
import viewer


def test_totals_equal_the_workbook():
    s = satfly.overview()["stats"]
    assert (s["trades"], s["wins"], s["losses"], s["stops"]) == (154, 112, 42, 0)                   # no stop: every trade settles
    assert round(s["win_rate"], 4) == 0.7273
    assert (s["gross"], s["fees"], s["net"], s["final_equity"]) == (22765.56, 5077.23, 17688.33, 21688.33)
    assert (s["best"], s["worst"], s["avg_win"], s["avg_loss"]) == (768.02, -1182.89, 280.51, -326.89)
    assert (s["max_dd"], s["lowest_balance"], s["max_qty"]) == (1407.84, 3258.8, 0.977)
    assert round(s["return"], 4) == 4.4221 and round(s["max_dd_pct"], 4) == 0.1826 and round(s["reward_risk"], 2) == 0.86


def test_fixed_size_and_running_capital():
    o = satfly.overview()
    rows = o["trades"]
    assert rows[0]["qty"] == 0.918 and rows[1]["qty"] == 0.898 and rows[2]["qty"] == 0.977     # sized from $4,000 every time, never from the profit
    assert all(abs(r["qty"] - satfly.size(4000, 10, r["spot"])) < 1e-9 for r in rows)
    assert (rows[0]["net"], rows[0]["equity"]) == (270.34, 4270.34) and (rows[1]["net"], rows[1]["equity"]) == (-928.47, 3341.87)
    assert rows[-1]["equity"] == 21688.33 and rows[-1]["cumulative"] == 17688.33
    assert all(abs(r["equity"] - r["capital_before"] - r["net"]) < 0.011 for r in rows)
    assert all(date.fromisoformat(r["day"]).weekday() == 5 for r in rows)                      # every expiry is a Saturday
    assert [r["n"] for r in rows] == list(range(1, 155)) and rows == sorted(rows, key=lambda r: r["day"])
    assert all(r["exit"] == "Settle" for r in rows)                                                # held to settlement, no stop
    assert sum(r["net"] <= 0 for r in rows) == 42                                               # losing trades are in the journal


def test_tables_add_up():
    o = satfly.overview()
    years = {y["year"]: y for y in o["yearly"]}
    assert (years["2024"]["net"], years["2025"]["net"], years["2026"]["net"]) == (7276.06, 5268.71, 5143.56)
    assert years["Total"]["net"] == 17688.33 and years["Total"]["trades"] == 154 == sum(m["trades"] for m in o["monthly"])
    assert o["monthly"][-1]["equity"] == 21688.33 and o["curve"][-1]["v"] == 21688.33 and len(o["curve"]) == 154


def test_users_get_no_rule():
    out = viewer.satfly_view({**satfly.overview(), "is_admin": False})
    text = json.dumps(out)
    for w in ("rule", "method", "caveats", "SL 2x", "2x", "wing", "body", "credit", "Stop", "exit", "entry_ist", "leverage", "qty", "worst", "max_dd", "drawdown", "21:30", "iron", "5%"):
        assert w not in text, w
    assert out["name"] == "Saturday Pick" and out["viewer"] is True
    assert out["stats"]["net"] == 17688.33 and len(out["trades"]) == 154 and set(out["trades"][0]) == set(viewer.SAT_TRADE_KEEP)


def test_the_old_rule_file_is_kept_and_the_new_one_beats_it():
    """Owner, 18 Dec 2026: the 2x-stop journal stays on disk (satfly_history_sl2x.json) for the record; the hold-to-settlement rule
    earned more with a smaller drawdown over the same Saturdays, which is why it replaced the stop."""
    import os
    with open(os.path.join(os.path.dirname(satfly.HISTORY_FILE), "satfly_history_sl2x.json")) as f:
        old = json.load(f)
    assert len(old["trades"]) == 151 and sum(t["exit"] == "Stop" for t in old["trades"]) == 19
    new = satfly.history()["trades"]
    assert "stop" not in satfly.history()["about"].lower().split("no stop")[0][-5:]      # the file says it is the no-stop rule
    same = {t["day"] for t in old["trades"]} & {t["day"] for t in new}
    assert len(same) == 151
    o, nw = {t["day"]: t for t in old["trades"]}, {t["day"]: t for t in new}
    held_better = sum((nw[d]["gross_btc"] - nw[d]["fees_btc"]) > (o[d]["gross_btc"] - o[d]["fees_btc"]) + 0.01 for d in same if o[d]["exit"] == "Stop")
    assert held_better == 15                                                                      # 15 of the 19 stopped trades ended better held
    assert sum(nw[d]["gross_btc"] - nw[d]["fees_btc"] for d in same) > sum(o[d]["gross_btc"] - o[d]["fees_btc"] for d in same)
    assert all(abs((nw[d]["gross_btc"] - nw[d]["fees_btc"]) - (o[d]["gross_btc"] - o[d]["fees_btc"])) < 0.6 for d in same if o[d]["exit"] == "Settle")   # settled trades agree
