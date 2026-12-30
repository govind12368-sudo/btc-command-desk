"""Saturday Fly journal. Since 30 Dec 2026 (owner, "Safer 2"): held to the 17:30 settlement at 13x; no trade in a volatile week, and the leverage counts the put and the call together, as Delta's
margin does. The totals equal the workbook "Saturday Fly - Safer 2 report.xlsx" (real traded prices, 1 Apr 2024 - 28 Dec 2026): $10,922 at 13x and $8,397 at 10x.
The files of the earlier rules are kept: satfly_history_1704.json (closed at 17:04, 10x: $7,805), satfly_history_half.json (half size, closed at 17:04), satfly_history_hold.json (held to the settlement), satfly_history_sl2x.json (2x stop)."""
import json
from datetime import date

import satfly
import viewer


def test_totals_equal_the_workbook():
    s = satfly.overview()["stats"]
    assert (s["trades"], s["wins"], s["losses"], s["stops"]) == (112, 87, 25, 0)
    assert s["net"] == 10922.15 and s["worst"] == -589.63 and s["max_dd"] == 685.25 and round(s["win_rate"], 3) == 0.777
    x = satfly.stats(satfly.journal(4000, 10))
    assert (round(x["net"]), round(x["max_dd"])) == (8397, 526)
    before = {t["day"]: t for t in kept("1704")}                                                      # the rule until 29 Dec 2026: the same weeks, strikes and entry prices, closed at 17:04
    old = sum((t["gross_btc"] - t["fees_btc"]) * satfly.size(4000, 10, t["spot"]) for t in before.values())
    now = satfly.history()["trades"]
    assert round(old, 2) == 7804.83 and set(before) == {t["day"] for t in now} and all(t["credit"] == before[t["day"]]["credit"] and t["body_put"] == before[t["day"]]["body_put"] for t in now)


def test_fixed_size_and_running_capital():
    o = satfly.overview()
    rows = o["trades"]
    assert satfly.SOLD == 2 and satfly.size(4000, 10, 50000.0) == 0.4 and satfly.size(4000, 10, 50000.0, 0) == 0          # $40,000 of options in total: $20,000 on each side
    assert all(abs(r["qty"] - satfly.size(4000, 13, r["spot"])) < 1e-9 for r in rows)                  # sized from $4,000 every time, never from the profit
    assert all(r["share"] == 1.0 and r["rv30"] <= 0.552 + 1e-9 for r in rows)                          # no volatile week is traded
    skipped = satfly.history()["skipped"]
    assert len(skipped) == 31 and all(x["rv30"] > 0.552 for x in skipped) and not {x["day"] for x in skipped} & {r["day"] for r in rows}
    assert rows[-1]["cumulative"] == o["stats"]["net"] and all(abs(r["equity"] - r["capital_before"] - r["net"]) < 0.011 for r in rows)
    assert all(date.fromisoformat(r["day"]).weekday() == 5 for r in rows)                              # every expiry is a Saturday
    assert [r["n"] for r in rows] == list(range(1, 113)) and rows == sorted(rows, key=lambda r: r["day"])
    assert all(r["exit"] == "Settle" and r["exit_ist"] == f"{r['day']} 17:30" for r in rows)       # no stop
    assert sum(r["net"] <= 0 for r in rows) == 25                                                       # losing trades are in the journal


def test_tables_add_up():
    o = satfly.overview()
    years = {y["year"]: y for y in o["yearly"]}
    assert (years["2024"]["net"], years["2025"]["net"], years["2026"]["net"]) == (3535.91, 3298.26, 4087.98)
    assert years["Total"]["net"] == 10922.15 and years["Total"]["trades"] == 112 == sum(m["trades"] for m in o["monthly"])
    assert o["monthly"][-1]["equity"] == o["curve"][-1]["v"] == o["stats"]["final_equity"] and len(o["curve"]) == 112


def test_users_get_no_rule():
    out = viewer.satfly_view({**satfly.overview(), "is_admin": False})
    text = json.dumps(out)
    for w in ("rule", "method", "caveats", "SL 2x", "2x", "wing", "body", "credit", "Stop", "exit", "entry_ist", "leverage", "qty", "worst", "max_dd", "drawdown", "21:30", "iron", "5%", "volatil", "share", "rv30", "half"):
        assert w not in text, w
    assert out["name"] == "Saturday Pick" and out["viewer"] is True
    assert out["stats"]["net"] == 10922.15 and len(out["trades"]) == 112 and set(out["trades"][0]) == set(viewer.SAT_TRADE_KEEP)


def kept(name):
    import os
    with open(os.path.join(os.path.dirname(satfly.HISTORY_FILE), f"satfly_history_{name}.json")) as f:
        return json.load(f)["trades"]


def held():
    return kept("hold")


def test_the_file_of_the_half_size_rule_is_kept():
    """The rule of 22 to 28 Dec 2026, at Delta's mark prices and with the whole leverage on each side. Its record is not changed by the new rule."""
    old, half = held(), kept("half")
    keep = ("day", "entry_ist", "spot", "body_put", "body_call", "wing_put", "wing_call", "credit", "settle", "rv30", "share")
    assert [{k: t[k] for k in keep} for t in old] == [{k: t[k] for k in keep} for t in half]
    each = lambda t: int(4000 * 10 * t["share"] / t["spot"] * 1000 + 1e-6) / 1000                      # its own size rule: 10x on each side
    net = lambda T: sum((t["gross_btc"] - t["fees_btc"]) * each(t) for t in T)
    assert round(net(old), 2) == 17484.43 and round(net(half), 2) == 16558.63
    now = {t["day"]: t for t in satfly.history()["trades"]}
    same = [t for t in half if t["day"] in now]
    assert len(same) >= 105 and all(t["body_put"] == now[t["day"]]["body_put"] for t in same)          # the same weeks, the same sold strike: only the prices and the size rule differ
    assert all(t["share"] == 1.0 for t in same)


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
