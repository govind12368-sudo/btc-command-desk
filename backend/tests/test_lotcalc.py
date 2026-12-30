"""Capital & Lot Calculator, rebuilt 4 Dec 2026: every figure equals the owner's workbook sheet "Lot calculator"
(Lot_and_capital_calculator_Option_Picks_Saturday_SL2x.xlsx: $4,000 capital, $400 kept free, 25x, BTC 50,900),
and the margin rule reproduces the owner's seven Delta order tickets."""
import os
from datetime import date, datetime

import lotcalc as lc

D = date(2026, 12, 4)
PICKS = {"strategy": "picks", "capital": 4000, "keep_free": 400, "leverage": 25, "price": 50900, "put": 100, "call": 100, "moves": [-0.003, -0.0015, -0.00075, 0, 0.00075, 0.0015, 0.003, 0.015]}
SAT = {"strategy": "saturday", "capital": 4000, "keep_free": 400, "leverage": 25, "price": 50900, "put": 335, "call": 335, "put_wing": 25, "call_wing": 25,
       "moves": [-0.06, -0.03, -0.02, -0.01, 0, 0.01, 0.02, 0.03, 0.06]}
at = lambda o, move: next(p for p in o["curve"] if abs(p["move"] - move) < 1e-9)


def test_option_picks_equals_the_workbook():
    o = lc.calc(PICKS, D)
    assert o["ok"] and (o["lots"], o["btc"], o["strike"]) == (878, 0.878, 51000)
    assert (o["capital_used"], o["capital_left"], o["credit"], o["fees"]) == (3589.72, 410.28, 175.6, 14.5)
    put, call = o["legs"]
    assert (put["capital"], put["cash"], put["fees"], put["sl_price"], put["sl_loss"], put["target_price"], put["target_profit"]) == (1794.86, 87.8, 7.25, 200.0, -98.46, 0.0, 84.17)
    assert call["sl_loss"] == put["sl_loss"] and call["lots"] == put["lots"]
    assert {s["key"]: s["pnl"] for s in o["scenarios"]} == {"target": 168.35, "sl_put": -14.28, "sl_call": -14.28, "sl_both": -196.91}
    assert o["breakeven"] == [50800.0, 51200.0]
    # "Where BTC ends at 17:30": the same rows as the sheet
    assert (at(o, -0.003)["btc"], at(o, -0.003)["put"], at(o, -0.003)["call"], at(o, -0.003)["pnl"]) == (50847.0, -55.43, 84.17, 28.74)
    assert at(o, -0.0015)["pnl"] == 98.41 and at(o, 0.00075)["pnl"] == 133.38 and at(o, 0)["pnl"] == 168.35 and at(o, 0)["what"] == "Target on both legs"
    assert at(o, 0.015)["pnl"] == -14.28 and at(o, 0.015)["sl"] and "SL on the call" in at(o, 0.015)["what"]      # beyond the SL the loss is the SL loss, not more
    assert at(o, 0)["pct"] == round(168.35 / 4000, 5)
    # "if BTC ends where it is now": BTC 50,900 is $100 under the 51,000 strike, so the put ends worth $100 = its premium
    assert (o["now"]["btc"], o["now"]["put"], o["now"]["call"], o["now"]["pnl"]) == (50900.0, round(-0.878 * 2 * min(5.09, 3.5) * 1.18, 2), 84.17, round(84.17 - 0.878 * 2 * 3.5 * 1.18, 2))
    # the chart itself: 121 points, the strike in the middle, both SLs inside the picture
    g = lc.calc({**PICKS, "moves": None}, D)["curve"]
    assert len(g) == 121 and g[60]["btc"] == 51000 and g[60]["pnl"] == 168.35 and g[0]["sl"] and g[-1]["sl"] and not g[30]["sl"]


def test_saturday_equals_the_workbook():
    o = lc.calc(SAT, D)
    assert o["ok"] and (o["lots"], o["strike"], o["put_wing_strike"], o["call_wing_strike"]) == (865, 51000, 48400, 53400)
    assert [l["capital"] for l in o["legs"]] == [1771.53, 1771.53, 23.41, 23.41] and [l["cash"] for l in o["legs"]] == [289.77, 289.77, -21.62, -21.62]
    assert (o["capital_used"], o["capital_left"], o["credit_per_btc"], o["credit"], o["fees"]) == (3589.88, 410.12, 620, 536.3, 24.35)
    assert (o["sl_price"], o["sl_loss"], o["best"], o["far_wing_loss"]) == (None, None, 524.12, -1737.05)              # no stop since 18 Dec 2026: the wings cap the loss
    assert all(l["sl_price"] is None for l in o["legs"])                                                          # never a stop per leg: that is a different, untested strategy
    assert [l["target_profit"] for l in o["legs"]] == [284.58, 284.58, -22.52, -22.52]
    assert o["breakeven"] == [50380.0, 51620.0] and o["sl_zone"] is None and "No stop" in o["sl_note"]
    rows = {m: at(o, m) for m in (-0.06, -0.03, -0.02, -0.01, 0, 0.01, 0.02, 0.03, 0.06)}
    assert [rows[m]["cost"] for m in rows] == [2600, 1530, 1020, 510, 0, 510, 1020, 1530, 2400]
    assert [rows[m]["pnl"] for m in rows] == [-1737.05, -811.5, -370.35, 70.8, 524.12, 70.8, -370.35, -811.5, -1564.05]   # (620 - cost) x 0.865 - fees: held to settlement
    assert any("43% of the capital" in w["text"] and w["level"] == "amber" for w in o["warnings"])
    assert any(w["level"] == "red" for w in lc.calc({**SAT, "keep_free": 0, "leverage": 50}, D)["warnings"])            # 50x: one bad Saturday is most of the pot
    assert not o["sl_reachable"] and [s["key"] for s in o["scenarios"]] == ["target", "even", "far"] and not any(p["sl"] for p in o["curve"])
    assert o["now"]["cost"] == 100 and o["now"]["pnl"] == round((620 - 100) * 0.865 - 24.35, 2) and o["now"]["pct"] == round(o["now"]["pnl"] / 4000, 5)
    g = lc.calc({**SAT, "moves": None}, D)["curve"]
    assert len(g) == 141 and g[70]["pnl"] == 524.12 and g[0]["btc"] < 48400 and g[-1]["btc"] > 53400                    # the chart shows both wings


def test_saturday_the_wings_set_the_largest_loss():
    """Live premiums of 4 Dec 2026, 16:22 IST (net credit $1,744; wings $2,400 and $2,600 wide). No stop since 18 Dec 2026."""
    o = lc.calc({"strategy": "saturday", "capital": 4000, "keep_free": 400, "leverage": 25, "price": 51310.2, "strike": 51400, "put_wing_strike": 48800, "call_wing_strike": 53800,
                 "put": 1384.27, "call": 1305.97, "put_wing": 592.68, "call_wing": 353.2}, D)
    assert o["ok"] and o["lots"] == 704 and not o["sl_reachable"] and o["sl_loss"] is None and "No stop" in o["sl_note"]
    assert [s["key"] for s in o["scenarios"]] == ["target", "even", "far"] and not any(p["sl"] for p in o["curve"])
    assert o["worst"] == o["far_wing_loss"] == min(p["pnl"] for p in o["curve"])                                         # the wings, not the stop, set the largest loss


def test_margin_rule_reproduces_the_delta_tickets():
    """Funds req. on the owner's order tickets of 4 Dec 2026 = lots x 0.001 x (index / leverage + 2 x fee with GST)."""
    for lev, index, prem, lots, funds in ((25, 50909.1, 170, 242, 495.71), (25, 50904.3, 170, 485, 993.37), (10, 50928.4, 177, 195, 995.45), (25, 50916.7, 196, 242, 495.78),
                                          (25, 50922.1, 196, 485, 993.72), (10, 51103.4, 196, 194, 993.75), (10, 51138.4, 196, 97, 497.21)):
        need = index / lev + 2 * min(0.0001 * index, 0.035 * prem) * 1.18
        assert round(lots * 0.001 * need, 2) == funds
    # the 50% button on $997.37 at 25x gave 242 lots per leg: the calculator gives the same
    o = lc.calc({"strategy": "picks", "capital": 997.37, "keep_free": 0, "leverage": 25, "price": 50909.1, "put": 170, "call": 196}, D)
    assert o["lots"] == 242 and o["capital_used"] <= 997.37


def test_lots_follow_capital_leverage_and_premium():
    base = lc.calc(PICKS, D)
    assert lc.calc({**PICKS, "capital": 8000, "keep_free": 800}, D)["lots"] in (2 * base["lots"], 2 * base["lots"] + 1)
    assert lc.calc({**PICKS, "leverage": 10}, D)["lots"] < base["lots"] * 0.41
    assert lc.calc({**PICKS, "keep_free": 0}, D)["lots"] > base["lots"] and lc.calc({**PICKS, "keep_free": 99999}, D)["keep_free"] == 4000
    o = lc.calc({**PICKS, "put": 250, "call": 60}, D)
    assert o["legs"][0]["lots"] == o["legs"][1]["lots"] and (o["legs"][0]["sl_price"], o["legs"][1]["sl_price"]) == (500, 120)      # SL follows the premium typed
    assert lc.calc({**PICKS, "strike": 50800}, D)["strike"] == 50800                                                              # a live strike from Delta wins over the rounded one


def test_missing_and_warnings():
    o = lc.calc({"strategy": "picks", "capital": 4000, "leverage": 25}, D)
    assert not o["ok"] and o["missing"] == ["the BTC price", "the put premium", "the call premium"] and o["curve"] == []
    assert lc.calc({**SAT, "put_wing": ""}, D)["missing"] == ["the put wing premium"]
    o = lc.calc({**PICKS, "capital": 50, "keep_free": 0, "leverage": 1}, D)
    assert not o["ok"] and o["lots"] == 0 and o["warnings"][-1] == {"level": "red", "text": "Capital too small for 1 lot"}
    assert any("skip today" in w["text"] for w in lc.calc({**PICKS, "put": 17.9}, D)["warnings"])            # $18 at 17:06 (owner, 25 Dec 2026)
    assert not any("skip today" in w["text"] for w in lc.calc({**PICKS, "put": 18.1}, D)["warnings"])
    assert any("Put: best bid" in w["text"] for w in lc.calc({**PICKS, "put_bid": 89}, D)["warnings"]) and not lc.calc({**PICKS, "put_bid": 91}, D)["warnings"]
    assert any("No net credit" in w["text"] for w in lc.calc({**SAT, "put_wing": 400, "call_wing": 400}, D)["warnings"])
    assert lc.fee_rates(date(2025, 12, 10)) == (0.00015, 0.05) and lc.fee_rates(date(2025, 12, 11)) == (0.0001, 0.035)


def test_live_pick_and_dates():
    ch = {}
    for k, pm, cm in ((57600, 380.9, 2300), (57800, 420, 2200), (59000, 800, 900), (59200, 895.3, 799.8), (59400, 1000, 700), (62000, 3000, 72.4), (62200, 3200, 60)):
        ch[f"P-{k}"] = {"k": float(k), "type": "P", "mark": pm, "bid": pm * 0.98}
        ch[f"C-{k}"] = {"k": float(k), "type": "C", "mark": cm, "bid": cm * 0.98}
    v = lc.pick_live("saturday", ch, 59105.0, 59120.0)
    assert (v["strike"], v["put_wing_strike"], v["call_wing_strike"]) == (59200, 57600, 62000)    # nearest to the index, to index x 0.95 = 56,150 and to index x 1.05 = 62,060
    assert (v["put"], v["call"], v["put_wing"], v["call_wing"], v["price"]) == (895.3, 799.8, 380.9, 72.4, 59105.0)
    v = lc.pick_live("picks", ch, 59105.0, 59080.0)
    assert (v["strike"], v["price"], v["put"]) == (59000, 59105.0, 800)                           # strike by the futures price (the rule), margin on the index (Delta's ticket)
    assert lc.pick_live("saturday", {}, 59105.0, 59120.0) is None
    tue = datetime(2026, 12, 1, 16, 50, tzinfo=lc.IST)
    assert lc.next_saturday(tue) == date(2026, 12, 5) and lc.picks_day(tue) == date(2026, 12, 1)
    assert lc.next_saturday(datetime(2026, 12, 5, 12, 0, tzinfo=lc.IST)) == date(2026, 12, 5) and lc.next_saturday(datetime(2026, 12, 5, 18, 0, tzinfo=lc.IST)) == date(2026, 12, 12)
    assert lc.picks_day(datetime(2026, 12, 1, 17, 31, tzinfo=lc.IST)) == date(2026, 12, 2)


def test_open_trade_window_every_friday_to_saturday():
    at = lambda *a: datetime(*a, tzinfo=lc.IST)
    assert lc.open_window(at(2026, 12, 4, 21, 29)) is None                                        # Friday before the entry
    assert lc.open_window(at(2026, 12, 4, 21, 30)) == (at(2026, 12, 4, 21, 30), at(2026, 12, 5, 17, 30))
    assert lc.open_window(at(2026, 12, 5, 17, 29))[1] == at(2026, 12, 5, 17, 30) and lc.open_window(at(2026, 12, 5, 17, 30)) is None      # held to the settlement (owner, 30 Dec 2026)
    assert all(lc.open_window(at(2026, 12, d, 12, 0)) is None for d in (6, 7, 8, 9, 10))           # Sunday to Thursday: the regular calculator
    assert lc.open_window(at(2026, 12, 11, 23, 0)) == (at(2026, 12, 11, 21, 30), at(2026, 12, 12, 17, 30))      # and again the next Friday
    assert lc.open_window(at(2027, 1, 2, 9, 0)) == (at(2027, 1, 1, 21, 30), at(2027, 1, 2, 17, 30))             # across a month and a year end


def test_open_trade_of_4_dec_until_its_expiry():
    """The owner's four fills of 4 Dec 2026 (his Delta Positions screen): cash flows 78.35 + 71.71 - 22.82 - 7.47 = 119.77."""
    entry, expiry = lc.open_window(datetime(2026, 12, 4, 21, 40, tzinfo=lc.IST))
    o = lc.open_trade_static(lc.OPEN_SEED["2026-12-05"], entry, expiry, datetime(2026, 12, 4, 21, 40, tzinfo=lc.IST))
    assert o["active"] and o["source"] == "typed" and (o["lots"], o["strike"], o["put_wing_strike"], o["call_wing_strike"]) == (83, 51200, 48800, 53800)
    assert all(abs(l["cash"] - x) <= 0.011 for l, x in zip(o["legs"], (-22.82, 78.35, 71.71, -7.47))) and (o["credit_per_btc"], o["credit"]) == (1443, 119.77)
    assert [l["symbol"] for l in o["legs"]] == ["P-BTC-48800-051226", "P-BTC-51200-051226", "C-BTC-51200-051226", "C-BTC-53800-051226"]
    assert o["breakeven"] == [49757.0, 52643.0] and round(o["best"] + o["entry_fees"], 2) == 119.77 and o["opened"] == "Fri 4 Dec 2026, 21:30 IST"
    assert -83 < o["worst_down"] < -79.4 and -99.5 < o["worst_up"] < -96.0                     # (2,400 - 1,443) x 0.083 and (2,600 - 1,443) x 0.083, plus fees
    c = o["curve"]
    assert len(c) == 141 and c[70]["btc"] == 51200 and c[70]["pnl"] == o["best"] == max(p["pnl"] for p in c) and min(p["pnl"] for p in c) == c[-1]["pnl"]
    assert c[0]["pnl"] == o["worst_down"] and c[-1]["pnl"] == o["worst_up"] and c[0]["btc"] < 48800 and c[-1]["btc"] > 53800
    assert o["_point"](50200)["pnl"] > 0 > o["_point"](49500)["pnl"] and o["hours_left"] == 19.83


def test_typed_fills_are_checked():
    ok = {"lots": 83, "legs": {"put_wing": {"strike": 48400, "entry": 230}, "put": {"strike": 51200, "entry": 944}, "call": {"strike": 51200, "entry": 864}, "call_wing": {"strike": 53600, "entry": 105}}}
    t = lc.clean_trade(ok)
    assert t["source"] == "typed" and t["lots"] == 83 and t["capital"] == 1000 and t["legs"]["put_wing"] == [48400.0, 230.0] and t["entry_index"] == 51200
    assert lc.clean_trade({**ok, "capital": 4000, "leverage": 25})["capital"] == 4000
    bad = lambda **kw: {**ok, "legs": {**ok["legs"], **kw}}
    for body, word in (({"lots": 83}, "Fill in"), ({**ok, "lots": 0}, "above 0"), (bad(call={"strike": 51400, "entry": 864}), "same strike"), (bad(put_wing={"strike": 51400, "entry": 230}), "below the sold strike"),
                       (bad(call_wing={"strike": 51000, "entry": 105}), "above it"), (bad(put={"strike": 51200, "entry": 0}), "above 0"), (bad(put={"strike": 51200, "entry": "x"}), "Fill in")):
        try:
            lc.clean_trade(body); raise AssertionError(word)
        except ValueError as e:
            assert word in str(e), (word, str(e))


def test_market_type_plan_mode():
    """Market Plan: size per leg by Delta's margin rule, best = credit less fees, the loss if BTC falls, a wing caps the loss."""
    base = {"strategy": "mtplan", "slot": "up", "capital": 4000, "keep_free": 0, "leverage": 10, "price": 50000, "put": 300.0}
    r = lc.calc(base, day=date(2026, 12, 9))
    assert r["ok"] and r["strike"] == 49000 and r["lots"] == 796 and r["hedged"] is False
    fee = lambda px: min(0.0001 * 50000, 0.035 * px) * 1.18
    assert abs(r["max_profit"] - round(0.796 * (300 - fee(300)), 2)) < 0.01
    down10 = next(s for s in r["scenarios"] if s["key"] == "m-10")
    assert abs(down10["pnl"] - round(0.796 * (300 - (49000 - 45000)) - 0.796 * (fee(300) + fee(4000)), 2)) < 0.02
    w = lc.calc({**base, "put_wing": 120.0, "put_wing_strike": 48000}, day=date(2026, 12, 9))
    assert w["hedged"] and w["max_loss_capped"] and w["lots"] < r["lots"]
    q = w["lots"] * 0.001
    assert abs(w["max_loss"] - round(-((1000 - 180) * q + 2 * (fee(300) + fee(120)) * q), 2)) < 0.02
    d = lc.calc({**base, "slot": "down", "call": 250.0}, day=date(2026, 12, 9))
    assert d["ok"] and d["call_strike"] == 52000 and d["strike"] == 48000 and abs(d["btc"] - r["btc"] / 2) < 0.002       # half the money on each leg
    assert lc.calc({**base, "slot": "down"}, day=date(2026, 12, 9))["missing"] == ["the call premium"]


def test_market_type_plan_entry_days():
    from datetime import datetime
    at = lambda *a: datetime(*a, tzinfo=lc.IST)
    assert lc.mtplan_day("up", at(2026, 12, 8, 17, 0))[0] == date(2026, 12, 9)              # after 16:45: tomorrow
    assert lc.mtplan_day("up", at(2026, 12, 9, 9, 0))[0] == date(2026, 12, 9)
    assert lc.mtplan_day("up", at(2026, 12, 11, 18, 0))[0] == date(2026, 12, 13)            # never a Saturday expiry
    assert lc.mtplan_day("range", at(2026, 12, 11, 18, 0))[0] == date(2026, 12, 14)         # range: Monday to Friday
    d, e = lc.mtplan_day("down", at(2026, 12, 8, 18, 0))
    assert d == date(2026, 12, 9) and e == at(2026, 12, 8, 23, 30)


def test_predict_time_and_price_surface():
    """Black-Scholes at the implied volatility of the marks: the 'now' row reprices the marks, later rows decay, the exit row is intrinsic, stop and target lines exist."""
    import optmodel as om
    from datetime import date as _d
    iv = om.implied_vol("P", 50000, 48000, 0.002, 200.0)
    assert len(om.surface([{"type": "P", "strike": 48000, "qty": -1, "vol": iv, "expiry_ts": 4102444800}], 50000, 1700000000, 4102444800)) <= 13   # far expiry: grid capped
    assert abs(om.price("P", 50000, 48000, 0.002, iv) - 200.0) < 1e-6
    from datetime import datetime as _dt, timedelta as _td
    exp = (_dt.now(lc.IST) + _td(days=1)).date().isoformat()                                         # tomorrow's 17:30 IST expiry
    body = {"strategy": "mtplan", "price": 50000, "capital": 4000, "leverage": 10, "expiry": exp, "qty": 0.8, "take": 0.5, "stop_mult": 0,
            "legs": [{"type": "P", "strike": 49000, "qty_sign": -1, "mark": 300.0, "entry": 297.0, "key": "put"}]}
    r = lc.predict(body)
    assert r["ok"] and r["legs"][0]["vol_src"] == "marks" and r["legs"][0]["target_price"] == 148.5 and r["lines"]["target_cost"] == 148.5
    now = r["rows"][0]["points"]; mid = next(p for p in now if abs(p["move"]) < 1e-9)
    assert abs(mid["legs"][0] - 300.0) < 0.5                                                    # passes through the mark now
    last = r["rows"][-1]["points"]; low = next(p for p in last if p["btc"] < 45000)
    assert abs(low["legs"][0] - (49000 - low["btc"])) < 0.01                                      # intrinsic at the exit
    assert r["greeks"]["theta"] > 0 and r["greeks"]["delta"] > 0                                  # a sold put: time decay earns, price up earns
    r2 = lc.predict({**body, "strategy": "picks", "take": 0, "stop_mult": 2, "stop_scope": "leg"})
    assert r2["legs"][0]["stop_price"] == 594.0 and r2["rows"][-1]["stop_down"] is not None


def test_market_type_plan_insurance_wing_share():
    """The insurance wing rule: the wing is bought on a share of the sold lots; the loss is then not fully capped."""
    base = {"strategy": "mtplan", "slot": "up", "capital": 16000, "keep_free": 0, "leverage": 10, "price": 50000, "put": 50.0, "put_strike": 49000, "put_wing": 40.0, "put_wing_strike": 48500}
    full = lc.calc(base, day=date(2026, 12, 9))
    part = lc.calc({**base, "put_wing_share": 0.25}, day=date(2026, 12, 9))
    assert full["ok"] and part["ok"] and full["max_loss_capped"] and not part["max_loss_capped"]
    wl = [l for l in part["legs"] if l["side"] == "BUY"][0]
    assert wl["lots"] == int(part["lots"] * 0.25) and "25% of the lots" in wl["label"]
    assert part["credit"] > full["credit"]                    # a quarter of the wing costs a quarter as much


def test_market_type_plan_target_is_80_percent_on_every_slot():
    """Owner, 19 Dec 2026: the calculator shows the Plan's 80% target (every slot) next to the hold-to-17:30 outcome."""
    for slot, legs in (("up", {"put": 40.0}), ("down", {"put": 60.0, "call": 50.0})):
        o = lc.calc({"strategy": "mtplan", "slot": slot, "capital": 4000, "keep_free": 0, "leverage": 10, "price": 100000.0, **legs}, D)
        assert o["ok"] and o["take"] == 0.8 and "20% of the credit" in o["sl_note"] and o["scenarios"][0]["key"] == "take"
        assert 0 < o["target_pnl"] < o["best"] and abs(o["target_pnl"] - 0.8 * o["credit"]) < 0.25 * o["credit"]


def test_option_picks_premium_levels_and_size_table():
    """Owner, 22 Dec 2026: the 17:06 premium is graded against the backtest's days, and the owner's size table changes the lots."""
    lv = lc.premium_levels(65.6, 52.0, 75850.0)
    assert (lv["put"]["level"], lv["call"]["level"], lv["level"]) == ("Medium", "Medium", "Medium")
    assert lc.premium_levels(20.0, 20.0, 75850.0)["level"] == "Cheap" and lc.premium_levels(90.0, 70.0, 75850.0)["level"] == "High" and lc.premium_levels(None, 1, 1) is None
    assert sum(v[0] for v in lc.PREM_BT.values()) == 806
    base = {"strategy": "picks", "capital": 4000, "keep_free": 0, "leverage": 25, "price": 75850.0, "put": 20.0, "call": 20.0}
    full = lc.calc(base, D)
    assert full["premium"]["level"] == "Cheap" and full["size_share"] == 1.0 and full["lots"] == full["lots_full"] and full["skip"] is False       # the default is the rule: same size every day
    half = lc.calc({**base, "size_table": {"cheap": 50, "medium": 100, "high": 100}}, D)
    assert half["size_share"] == 0.5 and half["lots"] == full["lots"] // 2 and {l["lots"] for l in half["legs"]} == {half["lots"]}                  # both legs the same lots
    none = lc.calc({**base, "size_table": {"cheap": 0, "medium": 100, "high": 100}}, D)
    assert none["lots"] == 0 and "size table" in none["warnings"][0]["text"]
    assert lc.calc({**base, "size_table": {"cheap": 250}}, D)["lots"] == full["lots"]                                                              # never more than the margin allows
    assert lc.calc({**base, "put": 12.0}, D)["skip"] is True                                                                                       # under $18: the rule skips the day


def test_saturday_half_size_in_a_volatile_week():
    base = {"strategy": "saturday", "capital": 4000, "keep_free": 0, "leverage": 10, "price": 50000, "put": 600.0, "call": 600.0, "put_wing": 60.0, "call_wing": 50.0}
    full, half = lc.calc(base, D), lc.calc({**base, "size_share": 0.5}, D)
    assert full["size_share"] == 1.0 and half["lots"] == full["lots"] // 2 and half["lots_full"] == full["lots"]
    assert abs(half["far_wing_loss"] - full["far_wing_loss"] / 2) < 2.0


def test_market_plan_is_held_to_the_settlement():
    o = lc.calc({"strategy": "mtplan", "slot": "up", "capital": 4000, "keep_free": 0, "leverage": 10, "price": 100000.0, "put": 40.0}, D)
    text = str(o["scenarios"]) + o["sl_note"]
    assert "17:30" in text and "at 16:45 IST." not in text and "by 16:45" not in str([s["label"] for s in o["scenarios"]])


def test_the_calculator_opens_with_the_size_of_each_page():
    """Owner, 29 Dec 2026: one capital and one leverage per strategy. The calculator takes them from the strategy's own page; it kept old numbers in the browser before."""
    here = os.path.dirname(os.path.abspath(__file__))
    srv = open(os.path.join(here, "..", "server.py")).read(); i = srv.index("async def lot_calculator_meta")
    assert '"sizes": sizes' in srv[i:i + 1600] and all(w in srv[i:i + 1600] for w in ("closing.settings()", "solo.settings()", "satpaper.settings()"))
    src = os.path.join(here, "..", "..", "frontend", "src")
    page, calc = open(os.path.join(src, "pages", "LotCalculator.jsx")).read(), open(os.path.join(src, "components", "desk", "ClosingCalc.jsx")).read()
    assert "meta.sizes" in page and "page.current = JSON.stringify(meta.sizes)" in page and "r.settings.capital}x${r.settings.leverage}" in calc
