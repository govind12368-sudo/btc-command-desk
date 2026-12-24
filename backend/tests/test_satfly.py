"""Saturday Fly journal, closed on Saturday at 17:09 since 24 Dec 2026 (owner; net $16,369.22; research2/close1709). The figures of the rule before it, held to settlement, are those of
satfly_history_hold.json (owner, 30 Nov 2026 as "Saturday SL 2x"; stop removed 18 Dec 2026): $4,000 fixed size. Since 22 Dec
2026 half size when BTC's 30-day volatility is above 55.2%: totals equal the workbook "Best tested versions - Plan and Fly.xlsx" (155 Saturdays, net
$17,484.43, worst -$928.47, max drawdown $1,318.81; at full size every week the same journal is $16,613.56 with a $2,481.37 drawdown). Its engine reproduced the previous 151-trade journal to the cent before the stop was removed. Users get no rules."""
import json
from datetime import date

import satfly
import viewer


def test_totals_equal_the_workbook():
    s = satfly.overview()["stats"]
    assert (s["trades"], s["wins"], s["losses"], s["stops"]) == (155, 113, 42, 0)                   # no stop: every trade is closed at 17:09
    assert round(s["win_rate"], 4) == 0.729
    assert (s["gross"], s["fees"], s["net"], s["final_equity"]) == (20772.3, 4403.07, 16369.22, 20369.22)
    assert (s["best"], s["worst"], s["avg_win"], s["avg_loss"]) == (745.63, -914.63, 248.88, -279.85)
    assert (s["max_dd"], s["lowest_balance"], s["max_qty"]) == (1485.04, 3269.8, 0.977)
    assert round(s["return"], 4) == 4.0923 and round(s["max_dd_pct"], 4) == 0.068 and round(s["reward_risk"], 2) == 0.89


def test_fixed_size_and_running_capital():
    o = satfly.overview()
    rows = o["trades"]
    assert rows[0]["qty"] == 0.918 and rows[1]["qty"] == 0.898 and rows[2]["qty"] == 0.977     # sized from $4,000 every time, never from the profit
    assert all(abs(r["qty"] - satfly.size(4000, 10, r["spot"], r["share"])) < 1e-9 for r in rows)
    assert sum(r["share"] == 0.5 for r in rows) == 34 and {r["share"] for r in rows} == {0.5, 1.0}
    assert all((r["share"] == 0.5) == (r["rv30"] is not None and r["rv30"] > 0.552) for r in rows)        # the size rule, on every row
    assert (rows[0]["net"], rows[0]["equity"]) == (257.56, 4257.56) and (rows[1]["net"], rows[1]["equity"]) == (-914.63, 3342.94)
    assert rows[-1]["equity"] == 20369.22 and rows[-1]["cumulative"] == 16369.22
    assert all(abs(r["equity"] - r["capital_before"] - r["net"]) < 0.011 for r in rows)
    assert all(date.fromisoformat(r["day"]).weekday() == 5 for r in rows)                      # every expiry is a Saturday
    assert [r["n"] for r in rows] == list(range(1, 156)) and rows == sorted(rows, key=lambda r: r["day"])
    assert all(r["exit"] == "Close 17:09" and r["exit_ist"] == f"{r['day']} 17:09" for r in rows)       # no stop
    assert sum(r["net"] <= 0 for r in rows) == 42                                               # losing trades are in the journal


def test_tables_add_up():
    o = satfly.overview()
    years = {y["year"]: y for y in o["yearly"]}
    assert (years["2024"]["net"], years["2025"]["net"], years["2026"]["net"]) == (6446.65, 4720.35, 5202.22)
    assert years["Total"]["net"] == 16369.22 and years["Total"]["trades"] == 155 == sum(m["trades"] for m in o["monthly"])
    assert o["monthly"][-1]["equity"] == 20369.22 and o["curve"][-1]["v"] == 20369.22 and len(o["curve"]) == 155


def test_users_get_no_rule():
    out = viewer.satfly_view({**satfly.overview(), "is_admin": False})
    text = json.dumps(out)
    for w in ("rule", "method", "caveats", "SL 2x", "2x", "wing", "body", "credit", "Stop", "exit", "entry_ist", "leverage", "qty", "worst", "max_dd", "drawdown", "21:30", "iron", "5%", "volatil", "share", "rv30", "half"):
        assert w not in text, w
    assert out["name"] == "Saturday Pick" and out["viewer"] is True
    assert out["stats"]["net"] == 16369.22 and len(out["trades"]) == 155 and set(out["trades"][0]) == set(viewer.SAT_TRADE_KEEP)


def held():
    import os
    with open(os.path.join(os.path.dirname(satfly.HISTORY_FILE), "satfly_history_hold.json")) as f:
        return json.load(f)["trades"]


def test_the_close_at_1709_is_the_same_trades_with_another_exit():
    """Owner, 24 Dec 2026: closed 21 minutes before the expiry so the money is free for Option Picks. It costs a little; nothing about the entry changed."""
    old, new = held(), satfly.history()["trades"]
    keep = ("day", "entry_ist", "spot", "body_put", "body_call", "wing_put", "wing_call", "credit", "settle", "rv30", "share")
    assert [{k: t[k] for k in keep} for t in old] == [{k: t[k] for k in keep} for t in new]
    net = lambda T: sum((t["gross_btc"] - t["fees_btc"]) * satfly.size(4000, 10, t["spot"], t["share"]) for t in T)
    assert round(net(old), 2) == 17484.43 and round(net(new), 2) == 16369.22 and "17:09" in satfly.history()["about"]
    assert all(abs(t["gross_btc"] - (t["credit"] - t["cost_close"])) < 0.001 and t["fees_btc"] > 0 for t in new)


def test_the_old_rule_file_is_kept_and_the_new_one_beats_it():
    """Owner, 18 Dec 2026: the 2x-stop journal stays on disk (satfly_history_sl2x.json) for the record; the hold-to-settlement rule
    earned more with a smaller drawdown over the same Saturdays, which is why it replaced the stop."""
    import os
    with open(os.path.join(os.path.dirname(satfly.HISTORY_FILE), "satfly_history_sl2x.json")) as f:
        old = json.load(f)
    assert len(old["trades"]) == 151 and sum(t["exit"] == "Stop" for t in old["trades"]) == 19
    new = held()                                                                                 # the comparison of 18 Dec 2026: held to settlement against the stop
    same = {t["day"] for t in old["trades"]} & {t["day"] for t in new}
    assert len(same) == 151
    o, nw = {t["day"]: t for t in old["trades"]}, {t["day"]: t for t in new}
    held_better = sum((nw[d]["gross_btc"] - nw[d]["fees_btc"]) > (o[d]["gross_btc"] - o[d]["fees_btc"]) + 0.01 for d in same if o[d]["exit"] == "Stop")
    assert held_better == 15                                                                      # 15 of the 19 stopped trades ended better held
    assert sum(nw[d]["gross_btc"] - nw[d]["fees_btc"] for d in same) > sum(o[d]["gross_btc"] - o[d]["fees_btc"] for d in same)
    assert all(abs((nw[d]["gross_btc"] - nw[d]["fees_btc"]) - (o[d]["gross_btc"] - o[d]["fees_btc"])) < 0.6 for d in same if o[d]["exit"] == "Settle")   # settled trades agree
