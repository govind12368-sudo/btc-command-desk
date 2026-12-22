"""Saturday Fly paper bot: the rule code is the backtest's (research/fresh4/sat_bt.py; the hold-to-settlement replay in research2/satbest reproduced
all 151 earlier Saturdays to the cent before the stop was removed on 18 Dec 2026). Since then new trades have no stop (sp.STOP is None); a trade
opened under the old rule keeps its 2x stop (doc["stop"], sp.LEGACY_STOP). These tests pin the same arithmetic on small cases."""
from datetime import date, datetime

import satpaper as sp

D = date(2026, 12, 5)
ET, ST = sp.times(D)
LEGS = [(-1, "P-50000"), (-1, "C-50000"), (1, "P-47600"), (1, "C-52400")]
PRODS = {"P-50000": {"k": 50000, "type": "P"}, "C-50000": {"k": 50000, "type": "C"}, "P-47600": {"k": 47600, "type": "P"}, "C-52400": {"k": 52400, "type": "C"}}


def series(**path):
    """Marks per leg: the entry candle plus later 5-minute closes."""
    base = {"P-50000": [600.0], "C-50000": [620.0], "P-47600": [60.0], "C-52400": [50.0]}
    for sym, xs in path.items():
        base[sym.replace("_", "-")] += xs
    return {sym: {ET + i * 300: x for i, x in enumerate(xs)} for sym, xs in base.items()}


def test_times_and_week():
    at = lambda *a: datetime(*a, tzinfo=sp.IST)
    assert datetime.fromtimestamp(ET, sp.IST) == at(2026, 12, 4, 21, 30) and datetime.fromtimestamp(ST, sp.IST) == at(2026, 12, 5, 17, 30)
    assert sp.week_of(at(2026, 12, 4, 21, 29)) == date(2026, 11, 28) and sp.week_of(at(2026, 12, 4, 21, 30)) == D
    assert sp.week_of(at(2026, 12, 9, 12, 0)) == D and sp.week_of(at(2026, 12, 11, 22, 0)) == date(2026, 12, 12)


def test_entry_fills_and_settle_like_the_backtest():
    r = sp.run(D, ET, ST, 50010.0, LEGS, PRODS, series(), ST + 1, settle=50300.0, lots=100)
    fills = [594.0, 613.8, 60.6, 50.5]                                     # mark -/+ max($0.10, 1%)
    assert r["status"] == "closed" and r["exit"] == "Settle" and [round(x, 2) for x in r["fills"]] == fills
    credit = 594 + 613.8 - 60.6 - 50.5
    assert abs(r["credit"] - credit) < 1e-9 and r["exits"] == [0.0, 300.0, 0.0, 0.0]
    assert abs(r["gross_btc"] - (credit - 300)) < 1e-9
    fee = lambda px, nt: min(0.0001 * nt, 0.035 * px) * 1.18
    want = sum(fee(f, 50010) for f in fills) + fee(300, 50300) + 3 * fee(0, 50300)
    assert abs(r["fees_btc"] - want) < 1e-9 and r["net"] == round((credit - 300 - want) * 0.1, 2) and r["lots"] == 100


def test_legacy_stop_on_a_completed_candle_only():
    # a trade opened under the old rule (stop=2.0): at the second candle the cost to close (put + call - wings) passes 2x the credit
    path = dict(P_50000=[700.0, 2600.0], C_50000=[500.0, 30.0], P_47600=[70.0, 400.0], C_52400=[40.0, 5.0])
    s = series(**path)
    credit = 594 + 613.8 - 60.6 - 50.5
    assert 2600 + 30 - 400 - 5 >= 2 * credit > 700 + 500 - 70 - 40
    mid = sp.run(D, ET, ST, 50010.0, LEGS, PRODS, s, ET + 600 + 299, lots=100, stop=sp.LEGACY_STOP)       # the 21:40 candle is not complete yet
    assert mid["status"] == "open" and mid["t_now"] == ET + 300 and mid["pnl_now"] < mid["credit_usd"] and mid["stop_value"] == 2 * mid["credit"]
    r = sp.run(D, ET, ST, 50010.0, LEGS, PRODS, s, ET + 900, lots=100, stop=sp.LEGACY_STOP)
    assert r["status"] == "closed" and r["exit"] == "Stop" and r["exit_ts"] == ET + 900
    assert [round(x, 2) for x in r["exits"]] == [2626.0, 30.3, 396.0, 4.9]             # bought back +1%, wings sold -1% (at least $0.10)


def test_no_stop_holds_the_same_path_to_settlement():
    """Owner, 18 Dec 2026: the current rule has no stop. The same path that fired the old stop stays open and settles."""
    assert sp.STOP is None
    path = dict(P_50000=[700.0, 2600.0], C_50000=[500.0, 30.0], P_47600=[70.0, 400.0], C_52400=[40.0, 5.0])
    s = series(**path)
    mid = sp.run(D, ET, ST, 50010.0, LEGS, PRODS, s, ET + 900, lots=100)                 # default stop=None
    assert mid["status"] == "open" and mid["stop_value"] is None and mid["stop"] is None and "stop_loss_usd" not in mid
    assert mid["value_now"] == 2600 + 30 - 400 - 5 and mid["pnl_now"] < 0                   # deep under water, still open
    r = sp.run(D, ET, ST, 50010.0, LEGS, PRODS, s, ST + 1, settle=49800.0, lots=100)
    assert r["status"] == "closed" and r["exit"] == "Settle" and r["exits"] == [200.0, 0.0, 0.0, 0.0] and r["net"] > 0
    # the same path with the old rule loses: the stop would have closed it at the 21:40 marks
    old = sp.run(D, ET, ST, 50010.0, LEGS, PRODS, s, ST + 1, settle=49800.0, lots=100, stop=2.0)
    assert old["exit"] == "Stop" and old["net"] < 0 < r["net"]


def test_waiting_settling_and_no_credit():
    assert sp.run(D, ET, ST, 50010.0, LEGS, PRODS, {k: {} for k in PRODS}, ET + 300)["status"] == "waiting"
    assert sp.run(D, ET, ST, 50010.0, LEGS, PRODS, series(), ST + 60)["status"] == "settling"           # expiry passed, no settlement price yet
    cheap = series(); cheap["P-47600"][ET] = 700.0; cheap["C-52400"][ET] = 700.0
    assert sp.run(D, ET, ST, 50010.0, LEGS, PRODS, cheap, ST + 1, 50000.0)["status"] == "skipped"


def test_strike_choice_uses_only_strikes_listed_at_the_entry():
    prods = {f"{t}-{k}": {"k": k, "type": t, "launch": ET - 3600} for t in "PC" for k in range(46000, 54001, 200)}
    prods["P-47600"]["launch"] = ET + 60                                    # listed a minute after 21:30: not usable
    legs = sp.choose(prods, 50110.0, ET)
    assert legs == [(-1, "P-50200"), (-1, "C-50200"), (1, "P-47800"), (1, "C-52600")]   # 50110 x 0.95 = 47604.5: 47600 not listed yet, 47800 (195.5 away) beats 47400 (204.5)
    prods["P-47600"]["launch"] = ET - 60
    assert sp.choose(prods, 50110.0, ET)[2] == (1, "P-47600")
    tie = {f"{t}-{k}": {"k": k, "type": t} for t in "PC" for k in (49800, 50000, 50200, 47400, 47600, 52400, 52600)}
    assert sp.choose(tie, 50100.0, ET)[0] == (-1, "P-50000")                            # a tie goes to the lower strike, as in the backtest
    assert sp.choose({}, 50110.0, ET) is None


def test_lots_by_the_calculators_margin_rule():
    lots, calc = sp.size({"capital": 1000.0, "leverage": 10.0, "keep_free_pct": 10.0}, 50010.0, [(-1, "P", 50000), (-1, "C", 50000), (1, "P", 47600), (1, "C", 52400)], [594.0, 613.8, 60.6, 50.5])
    assert lots == calc["lots"] > 0 and calc["capital_used"] <= 900


def test_paper_only():
    import inspect
    src = inspect.getsource(sp)
    for w in ("delta_broker", "broker_keys", "place_order", "/v2/orders", "api-key", "DELTA_TRADE"):
        assert w not in src, w


def test_view_shows_stop_price_stop_loss_and_per_btc_figures():
    """Owner, 14 Dec 2026: the page shows the stop as a price and a loss (for a trade that has one), and re-sizes every figure from per-BTC
    values (the bot keeps its own size). Owner, 18 Dec 2026: a trade without a stop shows no stop figures, only the wing-width loss."""
    r = sp.run(D, ET, ST, 50010.0, LEGS, PRODS, series(), ST + 1, settle=50300.0, lots=100, stop=2.0)
    legs = [[-1, "P-50000", 50000, "P", None, None], [-1, "C-50000", 50000, "C", None, None], [1, "P-47600", 47600, "P", None, None], [1, "C-52400", 52400, "C", None, None]]
    v = sp._view({"expiry": D.isoformat(), "status": "closed", "rule": r, "legs": legs, "lots": 100, "spot": 50010.0, "stop": 2.0, "settings": {"capital": 1000.0, "leverage": 10.0, "keep_free_pct": 10.0}})
    credit = 594 + 613.8 - 60.6 - 50.5
    assert v["rule_stop"] == 2.0 and "2x" in v["rule_label"]
    assert v["stop_btc"] == [round(max(50000 - 2 * credit, 47600)), round(min(50000 + 2 * credit, 52400))]
    assert v["stop_loss"] < 0 and abs(v["stop_loss"] - (-(2 * 1.01 - 1) * credit * 0.1 - 2 * r["entry_fee_btc"] * 0.1)) < 0.02
    assert v["far_loss"] < v["stop_loss"]                                   # the wing-width loss is the biggest possible
    # the current rule: no stop on the trade, no stop figures on the page
    r2 = sp.run(D, ET, ST, 50010.0, LEGS, PRODS, series(), ST + 1, settle=50300.0, lots=100)
    v2 = sp._view({"expiry": D.isoformat(), "status": "closed", "rule": r2, "legs": legs, "lots": 100, "spot": 50010.0, "stop": None, "settings": {"capital": 1000.0, "leverage": 10.0, "keep_free_pct": 10.0}})
    assert v2["rule_stop"] is None and v2["stop_btc"] is None and v2["stop_loss"] is None and v2["stop_per_btc"] is None and "hold to settlement" in v2["rule_label"]
    assert v2["far_loss"] == v["far_loss"] and v2["net"] == v["net"]
    # a trade document from before the change (no "stop" key) is read as the old rule
    assert sp._view({"expiry": D.isoformat(), "status": "closed", "rule": r, "legs": legs, "lots": 100, "spot": 50010.0, "settings": {"capital": 1000.0, "leverage": 10.0, "keep_free_pct": 10.0}})["rule_stop"] == 2.0
    assert abs(v["net_btc"] - (r["gross_btc"] - r["fees_btc"])) < 0.01 and abs(v["net"] - v["net_btc"] * 0.1) < 0.02
    assert abs(v["need_extra_btc"] - (60.6 + 50.5 + 2 * r["entry_fee_btc"])) < 0.01   # wings in full + fees on all four legs, per 1 BTC
    assert v["keep_free_pct"] == 10.0


# ---------------------------------------------------------------- half size in a volatile week (owner, 22 Dec 2026)
def test_half_size_above_the_volatility_line():
    import math
    assert (sp.VOL_LINE, sp.VOL_SHARE) == (0.552, 0.5)
    assert sp.share_of(0.552) == 1.0 and sp.share_of(0.5521) == 0.5 and sp.share_of(0.3) == 1.0 and sp.share_of(None) == 0.5       # unreadable: the careful side
    assert sp.lots_with(101, 0.5) == 50 and sp.lots_with(101, 1.0) == 101 and sp.lots_with(None, 0.5) == 0
    up = [100.0 * math.exp(0.01 * (i % 2)) for i in range(721)]                                                                  # +1%, -1%, ... every hour
    assert abs(sp.realised_vol(up) - 0.01 * math.sqrt(8760)) < 1e-6 and sp.realised_vol(up[:100]) is None


def test_view_shows_the_size_rule():
    r = sp.run(D, ET, ST, 50010.0, LEGS, PRODS, series(), ST + 1, settle=50300.0, lots=50)
    legs = [[-1, "P-50000", 50000, "P", None, None], [-1, "C-50000", 50000, "C", None, None], [1, "P-47600", 47600, "P", None, None], [1, "C-52400", 52400, "C", None, None]]
    d = {"expiry": D.isoformat(), "status": "closed", "rule": r, "legs": legs, "lots": 50, "lots_full": 100, "spot": 50010.0, "stop": None, "settings": {"capital": 1000.0, "leverage": 10.0, "keep_free_pct": 10.0}}
    v = sp._view({**d, "share": 0.5, "rv30": 0.61})
    assert (v["share"], v["rv30"], v["lots_full"]) == (0.5, 0.61, 100)
    assert sp._view(d)["share"] == 1.0                                                       # a trade from before the change
