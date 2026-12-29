"""Three strategies together (owner, 14 Dec 2026): one account, per 1 BTC per leg, sized in the browser. The rows come from the three
strategies' own history files, so the page always agrees with those pages; the sizing arithmetic lives in frontend/src/lib/sizing.js."""
from datetime import date

import combined3 as c3


def test_rows_cover_the_shared_window_in_time_order_without_overlap():
    o = c3.overview()
    assert o["paper_only"] and o["overlaps"] == 0 and o["held_with_picks"] > 0 and o["from"] < o["to"]
    rows = o["rows"]
    assert len(rows) > 1000 and all(o["from"] <= r["day"] <= o["to"] for r in rows)
    assert [r["entry"] for r in rows] == sorted(r["entry"] for r in rows)
    assert {r["s"] for r in rows} == set(c3.STRATS) and all(o["counts"][s] > 0 for s in c3.STRATS)
    assert all(r["wd"] != "Sat" for r in rows if r["s"] == "Option Picks") and o["dropped"]["op_saturday"] > 0      # skip Saturday only
    assert all(date.fromisoformat(r["day"]).weekday() != 5 for r in rows if r["s"] == "Market Plan")           # the plan has no Saturday expiry
    assert all(r["wd"] == "Sat" for r in rows if r["s"] == "Saturday Fly")


def test_per_btc_figures_agree_with_the_strategies_own_pages():
    import json
    import os
    o = c3.overview()
    sat = {r["day"]: r for r in o["rows"] if r["s"] == "Saturday Fly"}
    here = os.path.dirname(c3.__file__)
    for t in json.load(open(os.path.join(here, "satfly_history_half.json")))["trades"]:                 # the retired page keeps the files as they were before 29 Dec 2026
        if t["day"] in sat:
            assert abs(sat[t["day"]]["net_btc"] - (t["gross_btc"] - t["fees_btc"])) < 1e-3
    mt = json.load(open(os.path.join(os.path.dirname(c3.__file__), "mtplan_history.json")))
    mine = {(r["day"], r["entry"]): r for r in o["rows"] if r["s"] == "Market Plan"}
    for t in mt["trades"]:
        k = (t["day"], t["entry_ist"])
        if k in mine:
            assert abs(mine[k]["net_btc"] - t["net_btc"]) < 1e-3 and mine[k]["nlegs"] == len(t["legs"]) and mine[k]["div"] == len(t["legs"])
    opt = [r for r in o["rows"] if r["s"] == "Option Picks"]
    assert all(r["div"] == 2 and r["nlegs"] == 2 and r["credit"] > 0 for r in opt)
    assert all(r["div"] is None and r["nlegs"] == 2 for r in o["rows"] if r["s"] == "Saturday Fly")             # the page applies the money split
    assert c3.DEFAULTS["capital"] == 5000 and c3.DEFAULTS["sat_split"] == 1


def test_days_the_plan_is_held_to_1730_are_marked_on_option_picks():
    """Owner, 22 Dec 2026: a plan trade held to the settlement is still open when Option Picks enters at 17:10."""
    rows = c3.overview()["rows"]
    held = {r["day"] for r in rows if r["s"] == "Market Plan" and r["exit_ist"].endswith("17:30")}
    assert all(bool(r.get("ovl")) == (r["day"] in held) for r in rows if r["s"] == "Option Picks") and not any(r.get("ovl") for r in rows if r["s"] != "Option Picks")
    assert {r["share"] for r in rows if r["s"] == "Saturday Fly"} == {0.5, 1.0}
