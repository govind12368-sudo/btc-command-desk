"""Capital & Lot Calculator (owner's spec, 1 Dec 2026). Both worked examples of the spec must reproduce exactly."""
from datetime import date, datetime

import lotcalc as lc

D = date(2026, 11, 20)
SAT = {"strategy": "saturday", "mode": "fixed", "capital": 4000, "leverage": 10, "price": 59105, "body_strike": 59200, "put_wing_strike": 57600, "call_wing_strike": 62000,
       "put_mark": 895.25833012, "call_mark": 799.78765345, "put_wing_mark": 380.90279815, "call_wing_mark": 72.38057343}      # the journal's marks, Fri 20 Nov 2026 21:30 IST
OP = {"strategy": "picks", "mode": "fixed", "capital": 4000, "leverage": 25, "price": 60951, "body_strike": 61000, "put_mark": 86.0252, "call_mark": 60.5135}   # journal, 22 Nov 2026 17:00


def test_saturday_worked_example():
    o = lc.calc(SAT, D)
    assert (o["btc"], o["lots"]) == (0.676, 676) and o["trade"] is True
    assert o["warnings"] == [{"level": "amber", "text": "Size large vs typical wing liquidity – use limit orders"}]      # the spec's rule: above 0.5 BTC per leg
    assert (o["credit_per_btc"], o["total"], o["stop_cost"], o["planned_loss"], o["max_loss"]) == (1220.28, 824.91, 1649.82, 824.91, 1067.89)
    assert round(o["max_loss_pct"], 4) == 0.267 and o["notional"] == round(0.676 * 59105, 2)
    assert [(l["leg"], l["side"], l["strike"], l["lots"]) for l in o["legs"]] == [("Put", "SELL", 59200, 676), ("Call", "SELL", 59200, 676), ("Put wing", "BUY", 57600, 676), ("Call wing", "BUY", 62000, 676)]
    assert o["legs"][0]["fill"] == round(895.25833012 * 0.99, 2) and o["legs"][3]["fill"] == round(72.38057343 * 1.01, 2)      # sell 1% below, buy 1% above
    assert "wings FIRST" in o["order_rule"]


def test_option_picks_worked_example():
    o = lc.calc(OP, D)
    assert (o["btc"], o["lots"], o["capital_per_leg"]) == (0.82, 820, 2000) and o["trade"] is True and o["warnings"] == []
    assert (o["legs"][0]["fill"], o["legs"][1]["fill"]) == (85.1, 59.9) and o["total"] == 118.90
    assert (o["put_stop"], o["call_stop"]) == (170.2, 119.8) and o["max_loss"] is None and o["max_loss_text"] == "Not capped (no wings)"
    assert [(l["lots"], l["used"]) for l in o["legs"][2:]] == [(0, False), (0, False)]                                           # no bought legs
    assert (o["planned_loss_put"], o["planned_loss_call"], o["planned_loss"]) == (69.78, 49.12, 118.90)


def test_size_rounds_down_and_other_capitals():
    assert lc.size_btc(4000, 10, 59105) == 0.676 and lc.size_btc(1000, 10, 59105) == 0.169 and lc.size_btc(2000, 25, 60951) == 0.82
    assert lc.size_btc(4000, 10, 40000) == 1.0 and lc.size_btc(3.5, 10, 70000) == 0.0 and lc.size_btc(0, 10, 59105) == 0.0
    o = lc.calc({**SAT, "capital": 1000}, D)
    assert (o["btc"], o["lots"], o["total"]) == (0.169, 169, round(1220.2793184385 * 0.169, 2))
    o = lc.calc({**SAT, "mode": "compounded", "balance": 19716.61}, D)                # compounded: the size comes from the balance, not the capital
    assert o["capital"] == 19716.61 and o["btc"] == lc.size_btc(19716.61, 10, 59105) == 3.335
    assert any("wing liquidity" in w["text"] for w in o["warnings"])                  # above 0.5 BTC per leg


def test_warnings():
    texts = lambda o: [w["text"] for w in o["warnings"]]
    assert "Above the backtested leverage – not tested" in texts(lc.calc({**SAT, "leverage": 15}, D)) and "Above the backtested leverage – not tested" not in texts(lc.calc({**OP, "leverage": 25}, D))
    assert "Above the backtested leverage – not tested" in texts(lc.calc({**OP, "leverage": 30}, D))
    o = lc.calc({**SAT, "capital": 3}, D)
    assert o["trade"] is False and o["no_trade"] == "Capital too small for 1 lot" and o["lots"] == 0
    o = lc.calc({**SAT, "put_wing_mark": 900, "call_wing_mark": 900}, D)
    assert o["trade"] is False and "No credit – do not trade" in texts(o)
    o = lc.calc({**OP, "put_mark": 19.9}, D)
    assert o["trade"] is False and o["no_trade"] == "Skip today (put mark below $20)"
    o = lc.calc({**OP, "put_bid": 77.0, "call_bid": 58.0}, D)                           # put bid 10.5% below its mark; call bid 4% below
    assert texts(o) == ["Put: bid too far below mark – skip (under test)"] and o["trade"] is True
    o = lc.calc({**SAT, "put_mark": None}, D)
    assert o["trade"] is False and o["missing"] == ["the four mark prices"] and "total" not in o


def test_fees_and_margin():
    o = lc.calc(SAT, D)                                                                # after 11 Dec 2025: 0.01% of the BTC value, capped at 3.5% of the premium, + 18% GST
    assert (o["fee_rate"], o["fee_cap"]) == (0.0001, 0.035)
    per_leg = 0.0001 * 0.676 * 59105 * 1.18
    cap_call_wing = 0.035 * (72.38057343 * 1.01) * 0.676 * 1.18
    assert o["fees"]["entry"] == round(3 * per_leg + min(per_leg, cap_call_wing), 2) and o["fees"]["stop_max"] == round(4 * per_leg, 2)
    assert lc.fee_rates(date(2025, 12, 10)) == (0.00015, 0.05) and lc.fee_rates(date(2025, 12, 11)) == (0.0001, 0.035)
    assert o["margin"] == {"required": None, "free_balance": None, "free_after": None}        # never computed here
    o = lc.calc({**SAT, "margin_required": 1500, "free_balance": 4000}, D)
    assert o["margin"]["free_after"] == 2500 and any("less than 2 ×" in w["text"] for w in o["warnings"])
    o = lc.calc({**SAT, "margin_required": 1000, "free_balance": 4000}, D)
    assert o["margin"]["free_after"] == 3000 and not any("less than 2 ×" in w["text"] for w in o["warnings"])
    assert lc.calc({**SAT, "usd_inr": 89.5}, D)["usd_inr"] == 89.5 and lc.calc(SAT, D)["usd_inr"] is None


def test_live_pick_and_dates():
    ch = {}
    for k, pm, cm in ((57600, 380.9, 2300), (57800, 420, 2200), (59000, 800, 900), (59200, 895.3, 799.8), (59400, 1000, 700), (62000, 3000, 72.4), (62200, 3200, 60)):
        ch[f"P-{k}"] = {"k": float(k), "type": "P", "mark": pm, "bid": pm * 0.98}
        ch[f"C-{k}"] = {"k": float(k), "type": "C", "mark": cm, "bid": cm * 0.98}
    v = lc.pick_live("saturday", ch, 59105.0, 59120.0)
    assert (v["body_strike"], v["put_wing_strike"], v["call_wing_strike"]) == (59200, 57600, 62000)    # nearest to the index, to index x 0.95 = 56,150 and to index x 1.05 = 62,060
    assert (v["put_mark"], v["call_mark"], v["put_wing_mark"], v["call_wing_mark"], v["price"]) == (895.3, 799.8, 380.9, 72.4, 59105.0)
    v = lc.pick_live("picks", ch, 59105.0, 59080.0)
    assert (v["body_strike"], v["price"], v["put_mark"]) == (59000, 59080.0, 800)
    assert lc.pick_live("saturday", {}, 59105.0, 59120.0) is None
    tue = datetime(2026, 12, 1, 16, 50, tzinfo=lc.IST)
    assert lc.next_saturday(tue) == date(2026, 12, 5) and lc.picks_day(tue) == date(2026, 12, 1)
    assert lc.next_saturday(datetime(2026, 12, 5, 12, 0, tzinfo=lc.IST)) == date(2026, 12, 5) and lc.next_saturday(datetime(2026, 12, 5, 18, 0, tzinfo=lc.IST)) == date(2026, 12, 12)
    assert lc.picks_day(datetime(2026, 12, 1, 17, 31, tzinfo=lc.IST)) == date(2026, 12, 2)
