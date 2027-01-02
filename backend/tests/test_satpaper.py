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


def test_a_trade_opened_under_the_1704_rule_is_still_closed_at_1704():
    """Owner, 25 to 29 Dec 2026: the four legs were closed at Saturday 17:04, 26 minutes before the expiry. A trade keeps the rule it opened with."""
    late, close = {"P-50000": 210.0, "C-50000": 4.0, "P-47600": 1.0, "C-52400": 0.05}, ST - 1560
    assert datetime.fromtimestamp(close, sp.IST).strftime("%a %H:%M") == "Sat 17:04"
    go = lambda now, m=late: sp.run(D, ET, ST, 50010.0, LEGS, PRODS, series(), now, lots=100, close=close, late=m)
    assert go(close - 1)["status"] == "open" and go(close + 5, {})["status"] == "open" and go(close + 5, {"P-50000": 1.0})["status"] == "open"      # it waits for all four prices
    r = go(close + 5)
    assert (r["status"], r["exit"], r["exit_ts"], r["settle"]) == ("closed", "Close 17:04", close, None) and [round(x, 2) for x in r["exits"]] == [212.1, 4.1, 0.9, 0.0]
    credit = 594 + 613.8 - 60.6 - 50.5
    assert abs(r["gross_btc"] - (credit - 212.1 - 4.1 + 0.9)) < 1e-9 and r["net"] == round((r["gross_btc"] - r["fees_btc"]) * 0.1, 2)
    assert go(close + 300, {})["exit"] == "Close 17:04" and go(close + 300, {})["exits"][0] == 606.0           # the prices never came: the last 5-minute marks
    assert go(ST + 60)["exit"] == "Close 17:04"                                                                 # looked at later (the bot was down): still the 17:04 price
    assert sp.run(D, ET, ST, 50010.0, LEGS, PRODS, series(), ST + 1, settle=50300.0, lots=100)["exit"] == "Settle"      # the rule since 30 Dec 2026


def test_the_bot_holds_the_trade_to_the_settlement(monkeypatch):
    import asyncio
    import mtplan
    import pytest
    pytest.importorskip("mongomock_motor")
    from mongomock_motor import AsyncMongoMockClient
    monkeypatch.setattr(sp, "db", AsyncMongoMockClient()["ci"])
    S = series()

    async def candles(sym, s, e):
        return {ET: 50010.0} if sym == ".DEXBTUSD" else {k: v for k, v in S[sym.replace("MARK:", "")].items() if s <= k <= e}

    async def minute(sym, res, s, e):
        return {e: {"P-50000": 210.0, "C-50000": 4.0, "P-47600": 1.0, "C-52400": 0.5}[sym.replace("MARK:", "")]}

    async def products(sat, settled):
        return {k: {**v, "taker": None, "cap": None, "settle": 50300.0 if settled else None} for k, v in PRODS.items()}

    async def vol(t):
        return 0.4
    async def index(t):
        assert t == ET + 300                                                                                # the hour that closed at 21:30
        return 45.0
    for n, f in (("_candles", candles), ("_products", products), ("vol30", vol), ("_index_at", index)):
        monkeypatch.setattr(sp, n, f)
    monkeypatch.setattr(mtplan, "_candles", minute)
    at = lambda ts: datetime.fromtimestamp(ts, sp.IST)

    async def go():
        d = await sp.step(at(ET + 1500))
        assert d["status"] == "open" and d["close"] is None and d["share"] == 1.0 and sp.LATE == 0       # owner, 30 Dec 2026, Safer 2: held to 17:30
        assert sp._view(d)["rule_label"] == "held to the 17:30 settlement, no stop" and d["settings"]["leverage"] == 25.0
        assert (await sp.step(at(ST - 1560 + 60)))["status"] == "open" and (await sp.step(at(ST - 2)))["status"] == "open"      # nothing happens at 17:04 any more
        d = await sp.step(at(ST + 60))
        assert (d["status"], d["rule"]["exit"], d["rule"]["exit_ts"], d["rule"]["settle"]) == ("closed", "Settle", ST, 50300.0)
        await sp.db[sp.COLL].update_one({"_id": d["_id"]}, {"$set": {"status": "open", "close": ST - 1560}})                  # the same trade opened under the 17:04 rule keeps it
        d = await sp.step(at(ST - 1560 + 4))
        assert (d["rule"]["exit"], d["rule"]["exit_ts"]) == ("Close 17:04", ST - 1560) and "closed at 17:04" in sp._view(d)["rule_label"]
    asyncio.run(go())


def test_a_size_from_before_safer_2(monkeypatch):
    """Owner, 30 Dec 2026 and 1 Jan 2027: the capital saved since 29 Dec stays, its 10x or 13x becomes 25x; a size typed after that is used as it is."""
    import asyncio
    import pytest
    pytest.importorskip("mongomock_motor")
    from mongomock_motor import AsyncMongoMockClient
    monkeypatch.setattr(sp, "db", AsyncMongoMockClient()["ci"])

    async def go():
        await sp.db[sp.STATE].insert_one({"_id": "settings", "enabled": True, "capital": 5000.0, "leverage": 10.0, "size_v": 2})
        assert {k: v for k, v in (await sp.settings()).items() if k in ("capital", "leverage")} == {"capital": 5000.0, "leverage": 25.0}
        await sp.db[sp.STATE].update_one({"_id": "settings"}, {"$set": {"leverage": 13.0, "size_v": 3, "capital": 4000.0}})
        assert await sp.settings() == {"enabled": True, "capital": 4000.0, "leverage": 25.0, "keep_free_pct": 0.0}                # his own size of today
        await sp.save_settings({"leverage": 10}, "t")
        assert {k: v for k, v in (await sp.settings()).items() if k in ("capital", "leverage")} == {"capital": 4000.0, "leverage": 10.0}
    asyncio.run(go())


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
    assert v2["rule_stop"] is None and v2["stop_btc"] is None and v2["stop_loss"] is None and v2["stop_per_btc"] is None and "held to the 17:30 settlement" in v2["rule_label"]
    assert v2["far_loss"] == v["far_loss"] and v2["net"] == v["net"]
    # a trade document from before the change (no "stop" key) is read as the old rule
    assert sp._view({"expiry": D.isoformat(), "status": "closed", "rule": r, "legs": legs, "lots": 100, "spot": 50010.0, "settings": {"capital": 1000.0, "leverage": 10.0, "keep_free_pct": 10.0}})["rule_stop"] == 2.0
    assert abs(v["net_btc"] - (r["gross_btc"] - r["fees_btc"])) < 0.01 and abs(v["net"] - v["net_btc"] * 0.1) < 0.02
    assert abs(v["need_extra_btc"] - (60.6 + 50.5 + 2 * r["entry_fee_btc"])) < 0.01   # wings in full + fees on all four legs, per 1 BTC
    assert v["keep_free_pct"] == 10.0


# ---------------------------------------------------------------- no trade in a volatile week (owner, 29 Dec 2026; half size from 22 Dec)
def test_no_trade_above_the_volatility_line():
    import math
    assert (sp.VOL_LINE, sp.VOL_SHARE) == (0.552, 0.0)
    assert sp.share_of(0.552) == 1.0 and sp.share_of(0.5521) == 0 and sp.share_of(0.3) == 1.0 and sp.share_of(None) == 0       # unreadable: the careful side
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


def test_a_volatile_week_opens_nothing(monkeypatch):
    """The practice bot on a volatile Friday: the week is kept as skipped with its reason, no trade is opened, and nothing is asked again."""
    import pytest
    pytest.importorskip("mongomock_motor")
    import asyncio
    from datetime import datetime
    from mongomock_motor import AsyncMongoMockClient
    db = AsyncMongoMockClient()["t"]
    monkeypatch.setattr(sp, "db", db)
    vol = {"v": 0.78}

    async def candles(sym, s, e):
        return {ET: 50010.0} if sym == ".DEXBTUSD" else {t: v for t, v in series()[sym.replace("MARK:", "")].items()}

    async def products(sat, settled):
        return PRODS

    async def v30(t):
        return vol["v"]
    monkeypatch.setattr(sp, "_candles", candles); monkeypatch.setattr(sp, "_products", products); monkeypatch.setattr(sp, "vol30", v30)
    idx = {"v": 45.0}

    async def index(t):
        return idx["v"]
    monkeypatch.setattr(sp, "_index_at", index)
    now = datetime.fromtimestamp(ET + 400, sp.IST)

    async def go():
        await db[sp.STATE].insert_one({"_id": "settings", "enabled": True, "capital": 1000.0, "leverage": 10.0, "keep_free_pct": 10.0})      # a size from before 29 Dec 2026 is not used any more
        assert await sp.settings() == {"enabled": True, "capital": 4000.0, "leverage": 25.0, "keep_free_pct": 0.0}
        d = await sp.step(now)
        assert d["status"] == "skipped" and d["share"] == 0 and d["lots"] == 0 and "78.0%, above 55.2%" in d["why"] and "legs" not in d and len(d["legs_not_traded"]) == 4
        v = sp._view(d)
        assert v["status"] == "skipped" and v["legs"] == []
        await db[sp.COLL].delete_many({}); vol["v"] = 0.40
        d = await sp.step(now)
        assert d["status"] == "open" and d["share"] == 1.0 and d["lots"] == int(4000 * 25 / 2 / 50010 * 1000)            # capital x leverage / 2 sold options / BTC
        await sp.save_settings({"capital": 8000, "leverage": 5}, "t")
        assert await sp.settings() == {"enabled": True, "capital": 8000.0, "leverage": 5.0, "keep_free_pct": 0.0}
    asyncio.run(go())


def test_the_leverage_to_type_leaves_room_for_the_protection():
    assert [sp.type_leverage(x) for x in (5, 10, 12.5, 20, 25, 27, 50)] == [10, 12, 15, 25, 30, 30, 75]
    assert all(x / sp.type_leverage(x) <= 0.9 for x in range(1, 100))


# ---------------------------------------------------------------- Fair Premium (owner, 1 Jan 2027)
def test_entry_iv_and_the_gate():
    import math
    import pytest
    # a straddle at BTC's price is worth about 0.7979 x price x IV x root of the time: the exact answer must agree
    for S, iv, h in ((50000.0, 0.30, 19.9167), (112000.0, 0.55, 19.9167), (48971.2, 0.43, 20.5)):
        px = 0.797885 * S * iv * math.sqrt(h / 8760)
        assert sp.entry_iv(px / 2, px / 2, S, S, S, h) == pytest.approx(iv, abs=0.0005)
    assert sp.entry_iv(419.0, 395.0, 48971.2, 49000.0, 49000.0, 20.5) == pytest.approx(0.4305, abs=0.001)              # Delta's own prices of 1 Jan 2027, 20:59; its own IVs of the two bids were 43%
    assert sp.entry_iv(None, 395.0, 48971.2, 49000.0, 49000.0, 20.5) is None and sp.entry_iv(5.0, 5.0, 50000.0, 51000.0, 51000.0, 20.0) is None and sp.entry_iv(1.0, 1.0, 50000.0, 50000.0, 50000.0, 0) is None
    assert (sp.VERSION, sp.FULL, sp.FAIR_LINE, sp.DEFAULTS["leverage"]) == ("Fair Premium", "Saturday Fly: Fair Premium", 0.70, 25.0)
    assert sp.gate(0.40, 0.35, 50.0)[:2] == (1.0, None) and sp.gate(0.40, 0.3499, 50.0)[:2] == (0.0, "thin") and sp.gate(0.5521, 0.60, 50.0)[:2] == (0.0, "wild")
    assert sp.gate(None, 0.5, 50.0)[:2] == sp.gate(0.4, None, 50.0)[:2] == sp.gate(0.4, 0.5, None)[:2] == (0.0, "unread")                  # not readable: the careful side
    assert "24.0%, 58% of the volatility index (41.4), and it needs 70%" in sp.gate(0.4, 0.24, 41.4)[2]


def test_the_bot_and_the_fair_premium(monkeypatch):
    """Thin: skipped with its reason. Fair: opened, with what was read kept on it. The live bids count first, Delta's marks when the bot came late, and a silent Deribit is asked again, for one hour."""
    import asyncio
    import pytest
    pytest.importorskip("mongomock_motor")
    from mongomock_motor import AsyncMongoMockClient
    import optpicks as op
    db = AsyncMongoMockClient()["fair"]
    monkeypatch.setattr(sp, "db", db)
    st = {"dv": 60.0, "bids": (600.0, 620.0)}

    async def candles(sym, s, e):
        return {ET: 50010.0} if sym == ".DEXBTUSD" else dict(series()[sym.replace("MARK:", "")])

    async def products(sat, settled):
        return PRODS

    async def v30(t):
        return 0.40

    async def index(t):
        return st["dv"]

    async def chain(d):
        p, c = st["bids"]
        return {"P-50000": {"bid": p, "ask": 1e3, "spot": 50010.0, "k": 50000, "type": "P"}, "C-50000": {"bid": c, "ask": 1e3, "spot": 50010.0, "k": 50000, "type": "C"}, "P-47600": {"bid": 1, "ask": 61.0}, "C-52400": {"bid": 1, "ask": 51.0}}
    for n, f in (("_candles", candles), ("_products", products), ("vol30", v30), ("_index_at", index)):
        monkeypatch.setattr(sp, n, f)
    monkeypatch.setattr(op, "chain", chain)
    at = lambda s: datetime.fromtimestamp(ET + s, sp.IST)

    async def go(secs):
        await db[sp.COLL].delete_many({})
        return await sp.step(at(secs))

    async def main():
        d = await go(310)                                                 # $1,220 of bids: an IV of 64%
        assert d["status"] == "open" and d["prem"]["src"] == "bid" and d["version"] == "Fair Premium" and d["iv"] == pytest.approx(0.641, abs=0.003) and d["fair"] == pytest.approx(1.07, abs=0.01) and d["lots"] == 999
        v = sp._view(d)
        assert (v["iv"], v["dvol"], v["version"]) == (d["iv"], 60.0, "Fair Premium")
        st["bids"] = (380.0, 400.0)                                       # $780: 41%, 68% of the index
        d = await go(310)
        assert d["status"] == "skipped" and d["reason"] == "thin" and d["share"] == 0 and d["lots"] == 0 and "legs" not in d and "it needs 70%" in d["why"]
        assert (await go(1500))["prem"]["src"] == "mark" and (await go(1500))["status"] == "open"         # came late: Delta's 21:30 marks, $1,220 again
        st["dv"] = None
        assert "status" not in await go(400)                              # Deribit is silent: wait
        d = await go(3700)
        assert d["status"] == "skipped" and d["reason"] == "unread" and "could not be read" in d["why"]
    asyncio.run(main())


def test_an_open_trade_keeps_the_rule_and_the_size_it_opened_with(monkeypatch):
    """Owner, 1 Jan 2027: "don't cancel open trade". A trade opened at 13x before the change is never looked at by the new check."""
    import asyncio
    import pytest
    pytest.importorskip("mongomock_motor")
    from mongomock_motor import AsyncMongoMockClient
    db = AsyncMongoMockClient()["keep"]
    monkeypatch.setattr(sp, "db", db)

    async def candles(sym, s, e):
        return dict(series()[sym.replace("MARK:", "")])

    async def boom(*a):
        raise AssertionError("an open trade must not be judged again")
    for n in ("vol30", "_premium", "_index_at"):
        monkeypatch.setattr(sp, n, boom)
    monkeypatch.setattr(sp, "_candles", candles)
    old = {"_id": D.isoformat(), "expiry": D.isoformat(), "status": "open", "spot": 50010.0, "entry_ts": ET, "stop": None, "close": None, "rv30": 0.5, "share": 1.0, "lots": 519, "seen_live": False, "settings": {"capital": 4000.0, "leverage": 13.0},
           "legs": [[s, sym, PRODS[sym]["k"], PRODS[sym]["type"], None, None] for s, sym in LEGS]}

    async def go():
        await db[sp.COLL].insert_one(old)
        d = await sp.step(datetime.fromtimestamp(ET + 7200, sp.IST))
        assert d["status"] == "open" and d["lots"] == 519 and d["settings"]["leverage"] == 13.0 and "version" not in d
    asyncio.run(go())


def test_the_reading_for_the_pages(monkeypatch):
    import asyncio
    async def go(rv, f):
        monkeypatch.setattr(sp, "_VOL", {"at": 1e18, "v": rv})
        async def fair():
            return f
        monkeypatch.setattr(sp, "fair_now", fair)
        return await sp.vol_now()
    a = asyncio.run(go(0.40, {"iv": 0.44, "dvol": 50.0, "fair": 0.88}))
    assert a["share"] == 1.0 and not a["pending"] and a["reason"] is None
    b = asyncio.run(go(0.40, {"iv": 0.30, "dvol": 50.0, "fair": 0.60}))
    assert b["share"] == 0 and b["reason"] == "thin" and "it needs 70%" in b["why"]
    c = asyncio.run(go(0.40, {}))
    assert c["share"] == 1.0 and c["pending"] and "when Delta lists" in c["why"]                                  # days ahead: calm so far
    w = asyncio.run(go(0.78, {}))
    assert w["share"] == 0 and w["reason"] == "wild" and not w["pending"]


def test_the_page_says_the_same_version():
    from pathlib import Path
    js = Path(__file__).resolve().parents[2] / "frontend" / "src" / "lib" / "names.js"
    assert not js.exists() or f'FLY_V = "{sp.VERSION}"' in js.read_text()


# ---------------------------------------------------------------- the skipped weeks in the background (owner, 2 Jan 2027)
def test_a_skipped_week_is_followed_but_never_traded(monkeypatch):
    import asyncio
    import pytest
    pytest.importorskip("mongomock_motor")
    from mongomock_motor import AsyncMongoMockClient
    db = AsyncMongoMockClient()["shadow"]
    monkeypatch.setattr(sp, "db", db)
    S = series(P_50000=[500.0], C_50000=[520.0], P_47600=[40.0], C_52400=[30.0])

    async def candles(sym, s, e):
        return {ET: 50010.0} if sym == ".DEXBTUSD" else {k: v for k, v in S[sym.replace("MARK:", "")].items() if s <= k <= e}

    async def products(sat, settled):
        return {k: {**v, "taker": None, "cap": None, "settle": 50300.0 if settled else None} for k, v in PRODS.items()}

    async def v30(t):
        return 0.78

    async def index(t):
        return 60.0

    async def nofair(now=None):
        return {}
    for n, f in (("_candles", candles), ("_products", products), ("vol30", v30), ("_index_at", index), ("fair_now", nofair)):
        monkeypatch.setattr(sp, n, f)
    at = lambda s: datetime.fromtimestamp(s, sp.IST)

    async def go():
        d = await sp.step(at(ET + 400))
        assert d["status"] == "skipped" and "shadow" not in d
        await sp.shadow(at(ET + 700))
        d = await db[sp.COLL].find_one({"_id": D.isoformat()})
        assert d["status"] == "skipped" and d["lots"] == 0 and "rule" not in d and "legs" not in d                  # it stays a skipped week
        assert d["shadow"]["status"] == "open" and d["shadow_lots"] == int(4000 * 25 / 2 / 50010 * 1000) and d["iv"] == pytest.approx(0.64, abs=0.005) and d["fair"] > 1       # its premium was fair: only BTC was too wild
        v = sp.skipped_view(d)
        assert v["status"] == "open" and v["reason"] == "wild" and v["net_btc"] is None and v["now_btc"] == pytest.approx((594 + 613.8 - 60.6 - 50.5) - (500 + 520 - 40 - 30) - d["shadow"]["entry_fee_btc"], abs=0.01)
        await sp.shadow(at(ST + 60))
        d = await db[sp.COLL].find_one({"_id": D.isoformat()})
        want = sp.run(D, ET, ST, 50010.0, LEGS, {k: {**x, "taker": None, "cap": None} for k, x in PRODS.items()}, S, ST + 60, 50300.0, d["shadow_lots"])
        assert d["status"] == "skipped" and d["shadow"]["status"] == "closed" and d["shadow"]["net"] == want["net"]              # the same answer as the rule's own code
        real = await sp.dashboard()
        assert real["summary"]["trades"] == 0 and real["summary"]["net"] == 0 and real["journal"] == []                            # in no total
        top = next(x for x in real["skipped_weeks"] if x["day"] == D.isoformat())
        assert top["live"] and top["net_btc"] == pytest.approx(want["gross_btc"] - want["fees_btc"], abs=0.01)

        async def boom(*a):
            raise AssertionError("a finished week is not read again")
        monkeypatch.setattr(sp, "_candles", boom)
        await sp.shadow(at(ST + 9000))
    asyncio.run(go())


def test_the_skipped_weeks_of_the_backtest():
    import json
    import os
    import satfly
    w = sp.skipped_weeks([])
    assert len(w) == 71 and w[0]["day"] > w[-1]["day"] and all(x["status"] == "closed" and not x["live"] for x in w)
    q = lambda x: satfly.size(4000, 25, x["spot"])
    by = {k: [x["net_btc"] * q(x) for x in w if x["reason"] == k] for k in ("wild", "thin")}
    assert [(len(v), sum(a > 0 for a in v), round(sum(v)), round(min(v))) for v in by.values()] == [(31, 18, -2790, -1475), (40, 25, 948, -1134)]
    with open(os.path.join(os.path.dirname(satfly.HISTORY_FILE), "satfly_history_safer2.json")) as f:                               # the thin weeks are the trades of the version before, unchanged
        old = {t["day"]: round(t["gross_btc"] - t["fees_btc"], 4) for t in json.load(f)["trades"]}
    assert all(x["net_btc"] == old[x["day"]] for x in w if x["reason"] == "thin")
    x = sp.skipped_weeks([{"expiry": w[0]["day"], "status": "closed"}])                                                             # a week the bot traded under an earlier rule stays in the list once, and says so
    assert len(x) == 71 and x[0]["traded"] and not any(y["traded"] for y in x[1:]) and not w[0]["traded"]


def test_no_other_part_counts_a_skipped_week():
    """The Fund Manager, the Option Bot, the signals and the audit read open and closed weeks only."""
    from pathlib import Path
    root = Path(sp.__file__).parent
    for name in ("fundmgr", "optbot", "signals", "sysaudit", "homeviz", "myalerts", "board"):
        assert "shadow" not in (root / f"{name}.py").read_text(), name
