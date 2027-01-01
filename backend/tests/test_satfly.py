"""Saturday Fly journal. Since 1 Jan 2027 (owner, "Fair Premium"): only the weeks whose entry IV is at least 70% of the volatility index, at 25x; held to the 17:30 settlement and no trade in a volatile week as before.
The totals equal the workbook "Saturday Fly - best version.xlsx" (real traded prices, 1 Apr 2024 - 28 Dec 2026): $20,073 at 25x and $10,431 at 13x.
The files of the earlier rules are kept: satfly_history_safer2.json (every calm week, 13x: $10,922), satfly_history_1704.json (closed at 17:04, 10x: $7,805), satfly_history_half.json (half size, closed at 17:04), satfly_history_hold.json (held to the settlement), satfly_history_sl2x.json (2x stop)."""
import json
from datetime import date

import satfly
import viewer


def test_totals_equal_the_workbook():
    s = satfly.overview()["stats"]
    assert (s["trades"], s["wins"], s["losses"], s["stops"]) == (72, 62, 10, 0)
    assert s["net"] == 20072.6 and s["worst"] == -606.98 and s["max_dd"] == 606.98 and round(s["win_rate"], 3) == 0.861
    x = satfly.stats(satfly.journal(4000, 13))
    assert (round(x["net"]), round(x["max_dd"])) == (10431, 315)
    before = {t["day"]: t for t in kept("1704")}                                                      # the rule until 29 Dec 2026: the same weeks, strikes and entry prices, closed at 17:04
    old = sum((t["gross_btc"] - t["fees_btc"]) * satfly.size(4000, 10, t["spot"]) for t in before.values())
    now = kept("safer2")
    assert round(old, 2) == 7804.83 and set(before) == {t["day"] for t in now} and all(t["credit"] == before[t["day"]]["credit"] and t["body_put"] == before[t["day"]]["body_put"] for t in now)


def test_fair_premium_only_takes_weeks_out_of_the_version_before():
    """Owner, 1 Jan 2027: nothing of a trade is changed. Every kept week has an entry IV of 70% of the index or more, every other calm week is listed as thin, and the IV is worked out here once more with the short formula."""
    import satpaper as sp
    old, now, sk = {t["day"]: t for t in kept("safer2")}, {t["day"]: t for t in satfly.history()["trades"]}, satfly.history()["skipped"]
    assert len(old) == 112 and round(sum((t["gross_btc"] - t["fees_btc"]) * satfly.size(4000, 13, t["spot"]) for t in old.values()), 2) == 10922.15
    assert all({k: v for k, v in t.items() if k not in ("iv", "dvol")} == old[d] for d, t in now.items())
    thin = {x["day"]: x for x in sk if x["reason"] == "thin"}
    assert len(thin) == 40 and sum(x["reason"] == "wild" for x in sk) == 31 and set(thin) | set(now) == set(old) and not set(thin) & set(now)
    assert all(t["iv"] * 100 / t["dvol"] >= 0.70 for t in now.values()) and all(x["iv"] * 100 / x["dvol"] < 0.70 for x in thin.values())
    assert all(sp.gate(t["rv30"], t["iv"], t["dvol"])[:2] == (1.0, None) for t in now.values()) and all(sp.gate(x["rv30"], x.get("iv"), x.get("dvol"))[:2] == (0.0, x["reason"]) for x in sk)
    for t in now.values():                                                                            # the premium is the credit + the two wings, 2% under the traded price
        assert 0.25 < t["iv"] < 0.9 and t["credit"] < 0.797885 * t["spot"] * t["iv"] * (((19 + 55 / 60) / 8760) ** 0.5) * 1.02
    assert satfly.overview()["skipped"] == {"wild": 31, "thin": 40} and satfly.VERSION == sp.VERSION == "Fair Premium"


def test_fixed_size_and_running_capital():
    o = satfly.overview()
    rows = o["trades"]
    assert satfly.SOLD == 2 and satfly.size(4000, 10, 50000.0) == 0.4 and satfly.size(4000, 10, 50000.0, 0) == 0          # $40,000 of options in total: $20,000 on each side
    assert all(abs(r["qty"] - satfly.size(4000, 25, r["spot"])) < 1e-9 for r in rows)                  # sized from $4,000 every time, never from the profit
    assert all(r["share"] == 1.0 and r["rv30"] <= 0.552 + 1e-9 for r in rows)                          # no volatile week is traded
    skipped = [x for x in satfly.history()["skipped"] if x["reason"] == "wild"]
    assert len(skipped) == 31 and all(x["rv30"] > 0.552 for x in skipped) and not {x["day"] for x in skipped} & {r["day"] for r in rows}
    assert rows[-1]["cumulative"] == o["stats"]["net"] and all(abs(r["equity"] - r["capital_before"] - r["net"]) < 0.011 for r in rows)
    assert all(date.fromisoformat(r["day"]).weekday() == 5 for r in rows)                              # every expiry is a Saturday
    assert [r["n"] for r in rows] == list(range(1, 73)) and rows == sorted(rows, key=lambda r: r["day"])
    assert all(r["exit"] == "Settle" and r["exit_ist"] == f"{r['day']} 17:30" for r in rows)       # no stop
    assert sum(r["net"] <= 0 for r in rows) == 10                                                       # losing trades are in the journal


def test_tables_add_up():
    o = satfly.overview()
    years = {y["year"]: y for y in o["yearly"]}
    assert (years["2024"]["net"], years["2025"]["net"], years["2026"]["net"]) == (5721.92, 7928.56, 6422.12)
    assert years["Total"]["net"] == 20072.6 and years["Total"]["trades"] == 72 == sum(m["trades"] for m in o["monthly"])
    assert o["monthly"][-1]["equity"] == o["curve"][-1]["v"] == o["stats"]["final_equity"] and len(o["curve"]) == 72


def test_users_get_no_rule():
    out = viewer.satfly_view({**satfly.overview(), "is_admin": False})
    text = json.dumps(out)
    for w in ("rule", "method", "caveats", "SL 2x", "2x", "wing", "body", "credit", "Stop", "exit", "entry_ist", "leverage", "qty", "worst", "max_dd", "drawdown", "21:30", "iron", "5%", "volatil", "share", "rv30", "half", '"iv"', "dvol", "Fair", "thin", "wild", "skipped"):
        assert w not in text, w
    assert out["name"] == "Saturday Pick" and out["viewer"] is True
    assert out["stats"]["net"] == 20072.6 and len(out["trades"]) == 72 and set(out["trades"][0]) == set(viewer.SAT_TRADE_KEEP)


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
    now = {t["day"]: t for t in kept("safer2")}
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
