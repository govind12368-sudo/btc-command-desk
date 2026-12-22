"""Market Plan paper bot (secure version): the rule code is the backtest's. These tests pin its timing, strike choice,
fills, fees, take-profit, the 16:45 buy-back, sizing and the one-trade-at-a-time rule on small cases."""
from datetime import date, datetime

import mtplan as mp

D = date(2026, 12, 9)                                                    # a Wednesday expiry
at = lambda *a: int(datetime(*a, tzinfo=mp.IST).timestamp())


def test_times_in_ist():
    assert mp.entry_ts(D, "down") == at(2026, 12, 8, 23, 30)            # the evening before
    assert mp.entry_ts(D, "up") == at(2026, 12, 9, 10, 30) and mp.entry_ts(D, "range") == at(2026, 12, 9, 12, 30)
    assert mp.close_ts(D) == at(2026, 12, 9, 16, 45) and mp.expiry_ts(D) == at(2026, 12, 9, 17, 30)


def test_days_and_market_types():
    sat, sun = date(2026, 12, 12), date(2026, 12, 13)
    assert not any(mp.trades_on(sat, s) for s in mp.ORDER)              # never on Saturday
    assert mp.trades_on(sun, "down") and mp.trades_on(sun, "up") and not mp.trades_on(sun, "range")
    assert mp.market(0.0501) == "Up" and mp.market(0.05) == "Range" and mp.market(-0.05) == "Range" and mp.market(-0.0501) == "Down" and mp.market(None) is None


def test_30_day_change_uses_the_minute_that_ends_at_the_check():
    t = mp.entry_ts(D, "up")
    c = {t - 60: 105.0, t - 120: 999.0, t - 60 - mp.DAY30: 100.0, t - 60 - mp.DAY30 + 60: 1.0}
    chg, p1, p0 = mp.chg30(c, t)
    assert (p1, p0) == (105.0, 100.0) and abs(chg - 0.05) < 1e-12
    assert mp.chg30({t - 60: 105.0}, t) == (None, None, None)          # no price 30 days ago


def test_strike_choice():
    te = mp.entry_ts(D, "up")
    prods = {f"P-{k}": {"k": k, "type": "P", "launch": te - 3600} for k in range(96000, 100001, 200)}
    marks = {s: {te - 900: 50.0} for s in prods}
    assert mp.choose(prods, 100000.0, te, "up", marks) == [("P-98000", 98000, "P")]          # 2% below
    marks["P-98000"] = {}                                                                     # no mark at the entry: not usable
    assert mp.choose(prods, 100000.0, te, "up", marks) == [("P-97800", 97800, "P")]          # tie 97800 / 98200 goes to the lower strike
    prods["P-97800"]["launch"] = te + 60                                                      # listed after the entry: not usable
    assert mp.choose(prods, 100000.0, te, "up", marks)[0][1] == 98200
    far = {"P-90000": {"k": 90000, "type": "P"}}
    assert mp.choose(far, 100000.0, te, "up", {"P-90000": {te - 900: 5.0}}) is None          # more than 1% away: no trade
    legs = mp.choose({"P-96000": {"k": 96000, "type": "P"}, "C-104000": {"k": 104000, "type": "C"}}, 100000.0, te, "down",
                     {"P-96000": {te - 900: 30.0}, "C-104000": {te - 1800: 25.0}})            # the candle before also counts (forward fill)
    assert legs == [("P-96000", 96000, "P"), ("C-104000", 104000, "C")]


def test_up_trade_closes_at_1645_on_completed_candles_only():
    te, tc = mp.entry_ts(D, "up"), mp.close_ts(D)
    legs = [("P-98000", 98000, "P")]
    series = {"P-98000": {te - 900: 200.0, tc - 900: 20.0}}
    prods = {"P-98000": {"taker": 0.0001, "cap": 0.035}}
    mid = mp.run(D, "up", legs, 100000.0, series, prods, tc - 1, qty=0.4)
    assert mid["status"] == "open" and mid["cost_now"] == 200.0          # forward filled; the 16:45 candle is not complete
    r = mp.run(D, "up", legs, 100000.0, series, prods, tc, qty=0.4)
    fee = lambda px: min(0.0001 * 100000, 0.035 * px) * 1.18
    credit = 200 - 2.0
    assert r["status"] == "closed" and r["exit"] == "Close 16:45" and r["exit_ts"] == tc
    assert abs(r["credit"] - credit) < 1e-9 and abs(r["exits"][0] - 20.2) < 1e-9
    want = credit - 20.2 - fee(200) - fee(20)
    assert abs(r["net_btc"] - want) < 1e-9 and r["net"] == round(want * 0.4, 2) and abs(r["gross_btc"] - 180) < 1e-9


def test_every_slot_takes_80_percent_on_a_15_minute_close():
    """Owner, 19 Dec 2026: the best version - every slot buys back as soon as the sold legs cost 20% of the credit (80% kept)."""
    assert all(mp.SLOTS[s]["take"] == 0.8 for s in ("down", "up", "range")) and mp.LEGACY_TAKE == {"down": 0.5, "up": None, "range": None}
    te = mp.entry_ts(D, "down")
    legs = [("P-96000", 96000, "P"), ("C-104000", 104000, "C")]
    series = {"P-96000": {te - 900: 100.0, te: 80.0, te + 900: 40.0, te + 1800: 20.0}, "C-104000": {te - 900: 100.0, te: 70.0, te + 900: 50.0, te + 1800: 19.0}}
    credit = 200 - 2.0
    r = mp.run(D, "down", legs, 100000.0, series, {}, te + 4 * 900)
    assert r["status"] == "closed" and r["exit"] == "Take 80%" and r["exit_ts"] == te + 2700        # 20 + 19 = 39 <= 39.6; 40 + 50 = 90 is not enough now
    assert 0.2 * credit == 39.6 + 1e-12 or abs(0.2 * credit - 39.6) < 1e-9
    old = mp.run(D, "down", legs, 100000.0, series, {}, te + 4 * 900, take=0.5)                   # the old target (and Night Strangle's)
    assert old["exit"] == "Take 50%" and old["exit_ts"] == te + 1800
    tu = mp.entry_ts(D, "up")
    up = mp.run(D, "up", [("P-98000", 98000, "P")], 100000.0, {"P-98000": {tu - 900: 50.0, tu: 50.0, tu + 900: 9.0}}, {}, tu + 2 * 900)
    assert up["exit"] == "Take 80%" and up["exit_ts"] == tu + 1800                                  # 9 <= 0.2 x 49.5
    none = mp.run(D, "up", [("P-98000", 98000, "P")], 100000.0, {"P-98000": {tu - 900: 50.0, tu: 50.0, tu + 900: 9.0}}, {}, tu + 2 * 900, take=None)
    assert none["status"] == "open"                                                                  # an Up trade opened before 19 Dec: no target


def test_a_paper_trade_keeps_the_target_it_opened_with():
    assert mp.take_of("down") == 0.8 and mp.take_of("down", {"legs": [["P", 1, "P"]], "take": 0.8}) == 0.8
    assert mp.take_of("down", {"legs": [["P", 1, "P"]]}) == 0.5 and mp.take_of("up", {"legs": [["P", 1, "P"]]}) is None     # opened before 19 Dec 2026
    assert mp.take_of("range", {"status": "no trade"}) == 0.8 and mp.take_label(0.8) == "Take 80%" and mp.take_label(None) is None


def test_size_half_per_leg_for_the_strangle():
    assert mp.size(4000, 10, 50000, 1) == 0.8 and mp.size(4000, 10, 50000, 2) == 0.4 and mp.size(4000, 10, 47293, 1) == 0.845


def test_one_trade_at_a_time():
    te_up = mp.entry_ts(D, "up")
    down_open_late = {"status": "closed", "rule": {"entry_ts": mp.entry_ts(D, "down"), "status": "closed", "exit_ts": te_up + 900}}
    down_done = {"status": "closed", "rule": {"entry_ts": mp.entry_ts(D, "down"), "status": "closed", "exit_ts": te_up - 900}}
    assert mp.busy([down_open_late], te_up) and not mp.busy([down_done], te_up) and not mp.busy([{"status": "no trade"}], te_up)


def test_paper_only():
    import inspect
    src = inspect.getsource(mp)
    for w in ("delta_broker", "broker_keys", "place_order", "/v2/orders", "api-key", "DELTA_TRADE"):
        assert w not in src, w


def test_signal_texts_and_expiry_label():
    assert mp._exp_label(D) == "9 Dec 26"
    t = mp._texts("down", 135.5)
    assert "$135.5" in t["target_text"] and t["stop_text"].startswith("none") and "16:45" in t["exit_text"]
    assert "20% of the credit" in mp._texts("up")["target_text"] and "the sold put" in mp._texts("up")["target_text"]
    assert "about $0" in mp._texts("up", take=None)["target_text"] and "50% of the credit" in mp._texts("down", 99.0, take=0.5)["target_text"]


# ---------------------------------------------------------------- premium sign (owner, 9 Dec 2026): a sign only, nothing is skipped
def _iv_of(legs, vol, spot=100000.0, hours=7.0):
    import optmodel as om
    t = hours * 3600 / mp.YEAR_S
    prems = [om.price(typ, spot, k, t, vol) for k, typ in legs]
    return mp.premium_iv(legs, prems, spot, t), prems, t


def test_premium_iv_recovers_the_volatility_for_a_put_and_the_strangle():
    iv, _, _ = _iv_of([(98000, "P")], 0.42)
    assert abs(iv - 0.42) < 1e-4
    iv2, prems, t = _iv_of([(96000, "P"), (104000, "C")], 0.55, hours=18)
    assert abs(iv2 - 0.55) < 1e-4
    assert mp.premium_iv([(98000, "P")], [0.0], 100000.0, t) is None and mp.premium_iv([(98000, "P")], [50.0], 100000.0, 0) is None


def test_bands_and_colours_as_the_owner_chose():
    assert mp.band("Up", 0.30) == "Cheap" and mp.band("Up", 0.40) == "Middle" and mp.band("Up", 0.454) == "Rich" and mp.band("Up", None) is None
    assert mp.band("Range", 0.302) == "Cheap" and mp.band("Range", 0.303) == "Middle" and mp.band("Range", 0.39) == "Rich"
    assert mp.band("Down", 0.48) == "Cheap" and mp.band("Down", 0.55) == "Middle" and mp.band("Down", 0.60) == "Rich"
    assert mp.RED == {("Up", "Rich"), ("Range", "Middle"), ("Range", "Rich"), ("Down", "Cheap")}
    assert set(mp.BAND_BT) == {(m, b) for m in ("Up", "Range", "Down") for b in ("Cheap", "Middle", "Rich")}


def test_premium_sign_red_and_green_with_the_premium_where_it_turns():
    legs = [(98000, "P")]
    _, prems, t = _iv_of(legs, 0.50)
    s = mp.premium_sign("Up", legs, prems, 100000.0, t, "now")
    assert s["ok"] and s["band"] == "Rich" and s["color"] == "red" and s["title"].startswith("RED")
    assert s["prem_levels"]["rich"] < s["premium"] and "45.4%" in s["red_when"] and s["bt"]["trades"] == 75
    _, prems, t = _iv_of(legs, 0.40)
    g = mp.premium_sign("Up", legs, prems, 100000.0, t, "now")
    assert g["color"] == "green" and g["band"] == "Middle"
    r = mp.premium_sign("Range", [(99000, "P")], [mp.premium_sign("Range", [(99000, "P")], [1.0], 100000.0, 5 * 3600 / mp.YEAR_S, "now")["prem_levels"]["cheap"] + 0.5], 100000.0,
                        5 * 3600 / mp.YEAR_S, "now")
    assert r["band"] == "Middle" and r["color"] == "red"                      # range middle is red too
    strangle = [(96000, "P"), (104000, "C")]
    _, prems, t = _iv_of(strangle, 0.45, hours=18)
    d = mp.premium_sign("Down", strangle, prems, 100000.0, t, "entry")
    assert d["band"] == "Cheap" and d["color"] == "red" and "below" in d["red_when"]
    _, prems, t = _iv_of(strangle, 0.60, hours=18)
    assert mp.premium_sign("Down", strangle, prems, 100000.0, t, "entry")["color"] == "green"
    assert mp.premium_sign("Up", legs, [None], 100000.0, t, "now")["ok"] is False


def test_entry_sign_of_a_stored_trade_uses_the_entry_marks_and_time_to_expiry():
    import optmodel as om
    te = mp.entry_ts(D, "up")
    t = (mp.expiry_ts(D) - te) / mp.YEAR_S
    m = om.price("P", 100000.0, 98000, t, 0.5)
    d = {"expiry": D.isoformat(), "slot": "up", "market": "Up", "spot": 100000.0, "legs": [["P-98000", 98000, "P", 0.0001, 0.035]], "rule": {"marks": [m]}}
    s = mp.entry_sign(d)
    assert s["ok"] and abs(s["iv"] - 0.5) < 1e-3 and s["color"] == "red" and s["when"] == "entry"
    assert mp.entry_sign({"expiry": D.isoformat(), "slot": "up"}) is None


def test_bands_table_for_the_page():
    t = mp.bands_table()
    assert len(t["rows"]) == 9 and [r["color"] for r in t["rows"]] == ["green", "green", "red", "green", "red", "red", "red", "green", "green"]


def test_backtest_card_is_16000_at_10x_with_the_insurance_wing():
    b = mp.BACKTEST
    assert (b["capital"], b["leverage"]) == (16000, 10) and "insurance wing" in b["stop"]
    assert (b["net_fixed"], b["net_comp"], b["worst"], b["max_dd_fixed"], b["max_dd_comp"]) == (30598, 84705, -2262, 0.146, 0.146) and b["trades"] == 774
    assert abs(sum(b["years"].values()) - 30598) <= 1 and b["without_wing"]["net_fixed"] == 34609 and "80% profit target" in b["stop"] and "17:30 settlement" in b["stop"]
    assert sum(v[0] for v in mp.BAND_BT.values()) == 774 and abs(sum(v[2] for v in mp.BAND_BT.values()) - 30598) <= 5    # the band table sums to the card


def test_band_numbers_match_the_backtest_card():
    assert sum(v[0] for v in mp.BAND_BT.values()) == mp.BACKTEST["trades"]
    assert abs(sum(v[2] for v in mp.BAND_BT.values()) - mp.BACKTEST["net_fixed"]) <= 5      # rounding of nine bands
    assert min(v[3] for v in mp.BAND_BT.values()) == mp.BACKTEST["worst"] and "10x" in mp.BT_SIZE



# ---------------------------------------------------------------- insurance wing (owner, 9 Dec 2026): rule, else the nearest wing cut to 10%
WP = {"P-98000": {"k": 98000, "type": "P"}, "P-97000": {"k": 97000, "type": "P"}, "P-96000": {"k": 96000, "type": "P"}, "P-94000": {"k": 94000, "type": "P"}, "P-90000": {"k": 90000, "type": "P"},
      "P-99000": {"k": 99000, "type": "P"}, "C-104000": {"k": 104000, "type": "C"}, "C-105000": {"k": 105000, "type": "C"}, "C-107000": {"k": 107000, "type": "C"}}


def test_wing_strikes_are_further_out_nearest_first():
    w = mp.wing_strikes(WP, 98000, "P")
    assert [x[2] for x in w] == [97000, 96000, 94000] and all(k < 98000 for *_, k in w)     # 3% lands on 96,000 again: listed once
    c = mp.wing_strikes(WP, 104000, "C")
    assert [x[2] for x in c][0] == 105000 and all(k > 104000 for *_, k in c)
    late = {**WP, "P-97000": {"k": 97000, "type": "P", "launch": 200}}
    assert mp.wing_strikes(late, 98000, "P", te=100)[0][2] == 96000                    # not listed yet at the entry


def test_pick_wing_full_lots_when_cheap_else_nearest_cut_to_10_percent():
    opts = [(0.01, "P-97000", 97000, 30.0), (0.02, "P-96000", 96000, 12.0), (0.03, "P-94000", 94000, 6.0)]
    w = mp.pick_wing(opts, 100.0)                       # budget $10: the 3% wing ($6) is the nearest within budget
    assert w["k"] == 94000 and w["share"] == 1.0 and not w["cut"]
    w = mp.pick_wing(opts, 40.0)                        # budget $4: none within -> the NEAREST ($30) with 4/30 of the lots
    assert w["k"] == 97000 and w["cut"] and abs(w["share"] - 4 / 30) < 1e-9 and abs(w["cost_pct"] - 0.75) < 1e-9
    assert mp.pick_wing([(0.01, "x", 1, None)], 40.0) is None and mp.pick_wing(opts, 0) is None
    assert mp.wing_lots(2.446, 0.236) == 0.577 and mp.wing_lots(1.0, 0) == 0.0
    assert "ALL the lots" in mp.wing_text({"k": 94000, "share": 1.0, "cost_pct": 0.06, "cut": False}, "P")
    assert "only 24% of the lots" in mp.wing_text({"k": 97000, "share": 0.236, "cost_pct": 0.42, "cut": True}, "P")


def test_run_with_a_wing_pays_for_it_and_gets_paid_back():
    day = D; te = mp.entry_ts(day, "up"); tc = mp.close_ts(day)
    legs = [("P-98000", 98000, "P")]
    wing = [{"sym": "P-97000", "k": 97000, "type": "P", "qty": 0.5, "taker": None, "cap": None}]
    t_all = range(te - mp.STEP, tc, mp.STEP)
    series = {"P-98000": {t: (100.0 if t < te else 1500.0) for t in t_all}, "P-97000": {t: (20.0 if t < te else 600.0) for t in t_all}}
    no = mp.run(day, "up", legs, 100000.0, series, {}, tc + 10, qty=1.0)
    yes = mp.run(day, "up", legs, 100000.0, series, {}, tc + 10, qty=1.0, wings=wing)
    assert no["status"] == yes["status"] == "closed"
    paid = 0.5 * (20.0 + mp.slip(20.0) + mp.fee1(20.0, 100000.0, {}, day)); back = 0.5 * (600.0 - mp.slip(600.0) - mp.fee1(600.0, 100000.0, {}, day))
    assert abs((yes["net_btc"] - no["net_btc"]) - (back - paid)) < 1e-9 and yes["net"] > no["net"]
    assert abs(yes["wing_cost"] - paid) < 1e-9 and yes["wing_share"] == [0.5]
    quiet = {"P-98000": {t: (100.0 if t < te else 0.5) for t in t_all}, "P-97000": {t: (20.0 if t < te else 0.1) for t in t_all}}
    q = mp.run(day, "up", legs, 100000.0, quiet, {}, tc + 10, qty=1.0, wings=wing)
    q0 = mp.run(day, "up", legs, 100000.0, quiet, {}, tc + 10, qty=1.0)
    assert abs((q0["net_btc"] - q["net_btc"]) - paid) < 1e-9                       # a quiet day: the wing just costs its price (expires)


def test_playbook_and_rules_explain_the_wing():
    assert any("INSURANCE WING" in r for r in mp.RULES) and len(mp.PLAYBOOK) == 5 and all({"when", "do", "dont"} <= set(p) for p in mp.PLAYBOOK)


def test_signal_five_minutes_before_and_option_names():
    assert mp.SIGNAL_AHEAD == 300
    assert mp.opt_name(date(2026, 12, 10), 46000, "P") == "BTC 10 Dec 26 · 46,000 PUT"
    assert mp.opt_name(date(2026, 12, 10), 49800.0, "CALL") == "BTC 10 Dec 26 · 49,800 CALL"
    assert "$65.8" in mp._target_text("down", [172.0, 157.0]) and "$8.0" in mp._target_text("up", [40.0]) and "the sold put" in mp._target_text("up", [40.0])
    assert "No early target" in mp._target_text("up", [40.0], take=None) and "$164.5" in mp._target_text("down", [172.0, 157.0], take=0.5)


def test_backtest_data_per_btc_and_view_per_btc_fields(tmp_path, monkeypatch):
    """Owner, 14 Dec 2026: the replayed backtest and every paper trade carry per-1-BTC figures, so the page can size them at any capital and leverage."""
    import json, os
    import mtplan as mp
    h = {"about": "test", "from": "2026-12-09", "to": "2026-12-13", "trades": [
        {"day": "2026-12-10", "slot": "down", "market": "Down", "chg30": -0.3, "spot": 50774.0, "entry_ist": "2026-12-09 23:30", "exit": "Take 50%", "exit_ist": "2026-12-10 05:00",
         "legs": [["P-BTC-48800-101226", 48800.0, "P", 218.2, 216.0, 151.97, 153.5], ["C-BTC-52800-101226", 52800.0, "C", 186.3, 184.4, 47.1, 47.6]],
         "wings": [["P-BTC-48400-101226", 48400.0, "P", 0.12, 176.0, 95.0, 0.84, True]], "credit": 400.5, "fees_in": 10.0, "fees_out": 9.9, "wing_cost": 22.0, "wing_value": 9.0,
         "gross_btc": 187.6, "costs_btc": 28.9, "net_btc": 158.7, "sign": {"ok": True, "band": "Rich", "color": "green"}}],
        "days": [{"day": "2026-12-10", "slot": "up", "status": "no trade", "why": "Down market"}, {"day": "2026-12-11", "slot": "range", "status": "skipped", "why": "no strike"}]}
    path = tmp_path / "mtplan_history.json"; path.write_text(json.dumps(h))
    mp._BT.update(at=0, v=None)
    bt = mp.backtest_data(str(path))
    assert bt["trades"][0]["net_btc"] == 158.7 and bt["trades"][0]["nlegs"] == 2 and bt["trades"][0]["strikes"] == [48800.0, 52800.0]
    assert bt["no_trade"] == 1 and bt["skipped"][0]["slot"] == "range"
    # a sized trade's view carries the per-BTC figures beside the dollars
    d = {"_id": "2026-12-10-down", "expiry": "2026-12-10", "slot": "down", "status": "closed", "market": "Down", "spot": 50774.0, "qty": 0.393,
         "legs": [["P-BTC-48800-101226", 48800.0, "P", 0.0001, 0.035], ["C-BTC-52800-101226", 52800.0, "C", 0.0001, 0.035]], "wings": [],
         "rule": {"status": "closed", "marks": [218.2, 186.3], "fills": [216.0, 184.4], "exits": [153.5, 47.6], "credit": 400.5, "credit_usd": 157.4, "gross_btc": 187.6, "costs_btc": 28.9, "net_btc": 158.7,
                  "gross": 73.7, "costs": 11.3, "net": 62.4, "exit": "Take 50%", "exit_ts": 1765754100, "wing_cost": 0.0, "wing_value": 0.0}}
    v = mp._view(d)
    assert v["nlegs"] == 2 and v["net_btc"] == 158.7 and v["gross_btc"] == 187.6 and v["net"] == 62.4


# ---------------------------------------------------------------- held to the 17:30 settlement (owner, 22 Dec 2026)
def test_a_trade_not_at_its_target_is_held_to_the_1730_settlement():
    te, tc, tx = mp.entry_ts(D, "up"), mp.close_ts(D), mp.expiry_ts(D)
    legs, prods = [("P-98000", 98000, "P")], {"P-98000": {"taker": 0.0001, "cap": 0.035}}
    series = {"P-98000": {te - 900: 200.0, tc - 900: 120.0, tc: 10.0}}                     # 120 at 16:45: no target; 10 at 17:00 is not checked any more
    fee = lambda px: min(0.0001 * 100000, 0.035 * px) * 1.18
    go = lambda now, settle=None: mp.run(D, "up", legs, 100000.0, series, prods, now, qty=0.4, hold=True, settle=settle)
    assert mp.HOLD is True and tx - tc == 45 * 60
    assert go(tc + 60)["status"] == "open" and go(tx - 1)["status"] == "open"                # no buy-back at 16:45, and no target after it
    wait = go(tx + 60)
    assert wait["status"] == "open" and wait["settling"] is True                             # Delta's settlement price is not there yet
    win = go(tx + 60, 99000.0)
    assert (win["status"], win["exit"], win["exit_ts"]) == ("closed", "Settle 17:30", tx)
    assert abs(win["net_btc"] - (198.0 - fee(200))) < 1e-9                                   # worthless: no exit fee, no slippage
    loss = go(tx + 60, 97500.0)
    fee_x = min(0.0001 * 97500, 0.035 * 500) * 1.18
    assert abs(loss["net_btc"] - (198.0 - 500 - fee(200) - fee_x)) < 1e-9
    early = mp.run(D, "up", legs, 100000.0, {"P-98000": {te - 900: 200.0, te: 30.0}}, prods, tx, hold=True, settle=90000.0)
    assert early["exit"] == "Take 80%"                                                       # the target still comes first


def test_a_paper_trade_keeps_the_exit_it_opened_with():
    assert mp.hold_of({"legs": [["P", 1, "P"]], "hold": True}) is True
    assert mp.hold_of({"legs": [["P", 1, "P"]], "take": 0.8}) is False                       # opened before 22 Dec 2026: bought back at 16:45


def test_the_wing_settles_too():
    te, tx = mp.entry_ts(D, "up"), mp.expiry_ts(D)
    wing = [{"sym": "P-97000", "k": 97000, "type": "P", "qty": 0.4, "taker": 0.0001, "cap": 0.035}]
    series = {"P-98000": {te - 900: 200.0}, "P-97000": {te - 900: 20.0}}
    r = mp.run(D, "up", [("P-98000", 98000, "P")], 100000.0, series, {"P-98000": {"taker": 0.0001, "cap": 0.035}}, tx + 60, qty=0.4, wings=wing, hold=True, settle=95000.0)
    assert r["exit_marks"] == [3000.0] and r["wing_exit"] == [2000.0]
    assert -1000 < r["net_btc"] < -800                                                       # the 1,000 between the strikes less the premium kept


def test_stored_history_is_the_hold_rule():
    import json
    import os
    h = json.load(open(os.path.join(os.path.dirname(mp.__file__), "mtplan_history.json")))["trades"]
    assert len(h) == 774 and {t["exit"] for t in h} == {"Take 80%", "Settle 17:30"} and sum(t["exit"] == "Settle 17:30" for t in h) == 78
