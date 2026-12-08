"""Market-type plan paper bot (secure version): the rule code is the backtest's. These tests pin its timing, strike choice,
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


def test_down_strangle_takes_50_percent_on_a_15_minute_close():
    te = mp.entry_ts(D, "down")
    legs = [("P-96000", 96000, "P"), ("C-104000", 104000, "C")]
    series = {"P-96000": {te - 900: 100.0, te: 80.0, te + 900: 40.0}, "C-104000": {te - 900: 100.0, te: 70.0, te + 900: 50.0}}
    r = mp.run(D, "down", legs, 100000.0, series, {}, te + 3 * 900)
    credit = 200 - 2.0
    assert r["status"] == "closed" and r["exit"] == "Take 50%" and r["exit_ts"] == te + 1800       # 40 + 50 = 90 <= 99
    assert 80 + 70 > 0.5 * credit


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
    assert "about $0" in mp._texts("up")["target_text"]
