"""Option Picks (only pick 5 on the site: short ATM BTC straddle 17:00 IST, Delta India, paper only).
Trades are stored as facts and priced at the size settings ($2,000 x 25 per leg by default): qty per leg, gross, Delta fee record +
GST at entry / stop buy-back / settlement (worthless legs pay no settlement fee), equity from put + call capital; rules unchanged;
paper engine (entry at the end of the 17:00 minute, stops, settlement, fill check); re-sizing from the admin settings."""
import asyncio
import importlib
import os
import sys
from datetime import date, datetime

import pytest

pytest.importorskip("mongomock_motor")
import motor.motor_asyncio as mm  # noqa: E402
from mongomock_motor import AsyncMongoMockClient  # noqa: E402

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "test_db")
DAY = date(2026, 11, 24)
SZ = {"put_capital": 2000.0, "put_leverage": 25.0, "call_capital": 2000.0, "call_leverage": 25.0, "compound": 0.0}       # fixed capital
SZC = {**SZ, "compound": 1.0}                                                                                                 # ★ Recommended: compounded


@pytest.fixture()
def op(monkeypatch):
    monkeypatch.setattr(mm, "AsyncIOMotorClient", lambda *a, **k: AsyncMongoMockClient())
    for m in ("core", "optpicks"):
        sys.modules.pop(m, None)
    return importlib.import_module("optpicks")


def run(c):
    return asyncio.get_event_loop_policy().new_event_loop().run_until_complete(c)


def prods(strikes, settle=60050.0):
    out = {}
    for k in strikes:
        for typ in "PC":
            out[f"{typ}-BTC-{k}-241126"] = {"k": float(k), "type": typ, "settle": settle, "taker": 0.0001, "cap": 0.035, "launch": 0}
    return out


def flat(t0, t1, step, px, vol=0.0):
    return {t: (px, px, px, px, vol) for t in range(t0, t1, step)}


def test_setup(op):
    st = op.settle_t(DAY)
    assert datetime.fromtimestamp(st, op.IST).strftime("%H:%M") == "17:30"
    assert st - op.live_entry_t("SSTR", DAY) == 1380                         # filled at 17:07 = close of the 17:06 minute (owner, 25 Dec 2026)
    assert op.STRATS["SSTR"]["entry"] == (17, 6) and op.PUT_MIN == 18.0 and op.STRATS["SSTR"]["code"] == "BTC-SSTR-ATM-1706-SL2X-F18"
    assert op.ENABLED == ["SSTR"] and op.SIZING_DEFAULT == SZC and op.RECOMMENDED["key"] == "SSTR" and op.RECOMMENDED["compound"] is True
    assert op.leg_qty("P", 61390.5, SZ) == pytest.approx(0.814)               # owner's example: $50,000 / 61,390.5 -> 0.814 BTC
    assert op.capital_for("SSTR", SZ) == 4000.0 and op.size_label(SZ) == "$2,000 × 25x per leg (put + call) · fixed"
    assert op.size_label(SZC).endswith("· compounded")


def straddle_day(op, call_high=None, put_mark=100.0, fut=60020.0, fut_prev=60500.0, settle=59000.0):
    st = op.settle_t(DAY); et = op.entry_t("SSTR", DAY)
    m1p = flat(et, st, 60, put_mark)
    m1c = flat(et, st, 60, 80.0)
    if call_high:
        m1c[et + 600] = (80.0, call_high, 79.0, 120.0, 0.0)
    t1 = {et: (100.0, 100.0, 99.0, 99.0, 5.0)}
    return {"day": DAY, "prods": prods([59800, 60000, 60200], settle), "settle": settle, "index": {}, "fut": {et: (0, 0, 0, fut, 0)},
            "futp": {st - 86400 + 60: (0, 0, 0, fut_prev, 0)}, "m5": {}, "t5": {},
            "m1": {"P-BTC-60000-241126": m1p, "C-BTC-60000-241126": m1c}, "t1": {"P-BTC-60000-241126": t1}}


def test_straddle_facts_stop_and_skips(op):
    t, why = op.build_trade("SSTR", straddle_day(op, call_high=160.0))
    assert why is None and t["skip"] is None and "net" not in t and "qty" not in t          # facts only
    put, call = t["legs"]
    assert put["fill"] == 99.0 and call["fill"] == 79.2 and call["stop"] == 158.4
    assert call["exit"] == "Stop" and call["exit_price"] == pytest.approx(160.0) and put["exit"] == "Settle" and put["exit_price"] == pytest.approx(1000.0)
    assert put["real"] is True and call["real"] is False
    assert op.build_trade("SSTR", straddle_day(op, put_mark=17.0))[0]["skip"] == "put mark below $18"
    up, _ = op.build_trade("SSTR", straddle_day(op, fut_prev=58500.0))                       # BTC up 2.6% since 17:31 IST yesterday
    assert up["skip"] is None and up["chg_1731"] == pytest.approx(60020 / 58500 - 1)            # traded: the +2% rule was removed (owner, 27 Nov 2026)


def test_the_plus_2pct_rule_is_gone_everywhere_and_the_history_holds_those_days(op):
    old = {**op.build_trade("SSTR", straddle_day(op, fut_prev=58500.0))[0], "skip": "BTC up more than 2% since 17:31 IST yesterday"}
    low = op.build_trade("SSTR", straddle_day(op, put_mark=17.0))[0]
    assert [r["skip"] for r in op.apply_rules("SSTR", [old, low])] == [None, "put mark below $18"]   # stored facts re-checked
    sstr = op.history()["trades"]["SSTR"]
    up = [t for t in sstr if not t.get("skip") and (t.get("chg_1731") or 0) > 0.02]
    assert len(up) == 124 and sum(1 for t in sstr if t.get("skip") == "put mark below $18") == 251
    assert all(op.skip_rule(t) == t.get("skip") for t in sstr)                                  # the file follows today's rule


def test_the_not_checked_note_follows_the_size_on_the_page(op):
    """23 Dec 2026: the page said "$100,000 of short options on $4,000" while it was sized at $17,500 a leg."""
    assert op.not_checked(op.SIZING_DEFAULT) == "Not checked: Delta's margin for $100,000 of short options on $4,000, and whether the order book has that size at the entry minute"
    big = {**op.SIZING_DEFAULT, "put_capital": 17500.0, "call_capital": 17500.0}
    assert "$875,000 of short options on $35,000" in op.not_checked(big)
    assert "$31,000 of short options on $3,000" in op.not_checked({"put_capital": 1000.0, "put_leverage": 25.0, "call_capital": 2000.0, "call_leverage": 3.0})


def test_price_at_size(op):
    t, _ = op.build_trade("SSTR", straddle_day(op, call_high=160.0))
    p = op.price(t, SZ)
    q = 0.833                                                                     # floor(50000 / 60020 / 0.001) x 0.001
    assert p["qty"] == q and all(l["qty"] == q for l in p["legs"])
    gross = (99.0 - 1000.0) * q + (79.2 - 160.0) * q
    fee = lambda px, npx: min(0.0001 * npx * q, 0.035 * px * q) * 1.18
    fees = fee(99.0, 60020) + fee(1000.0, 59000) + fee(79.2, 60020) + fee(160.0, 60020)  # put settles in the money: settlement fee; call: stop buy-back fee
    assert p["gross"] == pytest.approx(gross) and p["fees"] == pytest.approx(fees) and p["net"] == pytest.approx(gross - fees)
    # a worthless leg pays no settlement fee
    t2, _ = op.build_trade("SSTR", straddle_day(op, settle=60500.0))
    p2 = op.price(t2, SZ)
    put = p2["legs"][0]
    assert put["exit_price"] == 0 and put["fees"] == pytest.approx(fee(99.0, 60020), abs=1e-3)
    # put and call sized separately; P&L is linear in size
    p3 = op.price(t, {**SZ, "call_capital": 1000.0})
    assert p3["qty"] is None and p3["legs"][1]["qty"] == pytest.approx(0.416) and p3["legs"][0]["qty"] == q
    small = op.price(t, {k: (v / 2 if k.endswith("capital") else v) for k, v in SZ.items()})
    assert small["net"] == pytest.approx(p["net"] * 0.416 / 0.833, rel=1e-9)


def test_hold_kind_still_priced(op):
    st = op.settle_t(DAY); et = op.entry_t("IFLY", DAY)
    P = prods([58800, 60000, 61200])
    D = {"day": DAY, "prods": P, "settle": 60050.0, "index": {et: (0, 0, 0, 60010.0, 0)}, "fut": {}, "futp": {}, "m1": {}, "t1": {}, "t5": {},
         "m5": {s: {et: (0, 0, 0, m, 0)} for s, m in (("P-BTC-60000-241126", 40.0), ("C-BTC-60000-241126", 50.0), ("P-BTC-58800-241126", 0.1), ("C-BTC-61200-241126", 0.1))}}
    t, why = op.build_trade("IFLY", D)
    p = op.price(t, {"put_capital": 1000.0, "put_leverage": 10.0, "call_capital": 1000.0, "call_leverage": 10.0})
    q = 0.166
    assert why is None and p["qty"] == q
    assert p["gross"] == pytest.approx((39.6 - 0) * q + (49.5 - 50.0) * q + (0 - 0.2) * q * 2)


def test_stats_from_capital(op):
    r = lambda d, net: {"day": d, "entry_ist": d + " 17:00", "net": net, "gross": net + 1, "fees": 1, "net_v2": net - 1, "real": True}
    s = op.stats([r("2025-12-30", 100), r("2026-01-02", -300), r("2026-01-03", 50)], 4000.0)
    assert s["trades"] == 3 and s["max_dd"] == 300 and s["lowest_balance"] == 3800 and s["return"] == pytest.approx(-150 / 4000) and s["max_dd_pct"] == pytest.approx(300 / 4000)
    tb = op.tables([r("2025-12-30", 100), r("2026-01-02", -300)], 4000.0)
    assert [y["year"] for y in tb["yearly"]] == ["2025", "2026", "Total till date"]


def test_compounded_sizing_from_equity(op):
    """Compounded: each trade's leg capital = its share of the equity after the previous closed trade (the workbook's OP Compounded sheet)."""
    t, _ = op.build_trade("SSTR", straddle_day(op))                                  # both legs settle: a winner
    t2 = {**t, "day": "2026-11-25", "entry_ist": "2026-11-25 17:00"}
    fixed = op.price_seq("SSTR", [t, t2], SZ)
    comp = op.price_seq("SSTR", [t2, t], SZC)                                        # order of the input does not matter
    assert [r["day"] for r in comp] == [t["day"].isoformat() if hasattr(t["day"], "isoformat") else t["day"], "2026-11-25"]
    assert comp[0]["net"] == pytest.approx(fixed[0]["net"]) and comp[0]["capital"] == 4000.0      # the first trade uses the starting capital
    eq = 4000.0 + comp[0]["net"]
    assert comp[0]["equity"] == pytest.approx(eq, abs=0.01) and comp[1]["capital"] == pytest.approx(eq, abs=0.01)
    q2 = op.leg_qty("P", t["price"], {**SZ, "put_capital": eq / 2})
    assert comp[1]["legs"][0]["qty"] == pytest.approx(q2) and comp[1]["legs"][1]["qty"] == pytest.approx(q2)
    assert fixed[1]["capital"] == 4000.0 and fixed[1]["equity"] == pytest.approx(4000 + 2 * fixed[0]["net"], abs=0.02)
    # the worse-fills view compounds along its own balance (not the normal one)
    eq2 = 4000.0 + comp[0]["net_v2"]
    assert comp[1]["net_v2"] == pytest.approx(op.price(t2, op.scaled("SSTR", SZC, eq2))["net_v2"])
    assert fixed[1]["net_v2"] == pytest.approx(fixed[0]["net_v2"])
    # a loss shrinks the next size; equity at or below zero sizes nothing
    assert op.scaled("SSTR", SZC, 2000.0)["put_capital"] == 1000.0 and op.scaled("SSTR", SZC, -5.0)["call_capital"] == 0.0
    assert op.scaled("SSTR", SZ, 2000.0)["put_capital"] == 2000.0
    # yearly table: each year starts from the equity it began with
    r = lambda d, net, eq: {"day": d, "entry_ist": d + " 17:00", "net": net, "gross": net + 1, "fees": 1, "equity": eq}
    tb = op.tables([r("2025-12-30", 1000, 5000), r("2026-01-02", -500, 4500)], 4000.0, True)
    y25, y26, tot = tb["yearly"]
    assert y25["start_equity"] == 4000 and y26["start_equity"] == 5000 and y26["return"] == pytest.approx(-0.1) and tot["equity"] == 4500
    s = op.stats([r("2025-12-30", 1000, 5000), r("2026-01-02", -500, 4500)], 4000.0, True)
    assert s["max_dd_pct"] == pytest.approx(0.1) and s["final_equity"] == 4500


def test_resize_everything_and_skips_left_out(op, monkeypatch):
    t, _ = op.build_trade("SSTR", straddle_day(op, call_high=160.0))
    skip, _ = op.build_trade("SSTR", straddle_day(op, put_mark=17.0))
    monkeypatch.setattr(op, "history", lambda: {"trades": {"SSTR": [t]}})

    async def go():
        await op.db.opt_backtest.insert_one({"_id": "2026-11-23", "trades": {"SSTR": {**skip, "day": "2026-11-23"}}, "skips": {}})
        await op.compute()
        d = await op.dashboard()
        assert d["backtest"]["SSTR"]["stats"]["trades"] == 1 and d["order_notional"] == 100000
        net25 = d["backtest"]["SSTR"]["stats"]["net"]
        rd = d["backtest"]["SSTR"]["realdata"][0]
        assert rd["size"].startswith("$2,000 × 25x") and rd["verdict"].startswith("Profitable in 2024, 2025 and 2026")
        with pytest.raises(ValueError):
            await op.set_sizing({"put_leverage": 500}, "owner")
        # a viewer's own size for one response (owner, 14 Dec 2026): the same figures as the stored size would give, nothing saved
        v = op.view_sizing(await op.get_sizing(), 1000, 25)
        dv = await op.dashboard(v)
        assert dv["viewing_own_size"] and dv["view_sizing"]["put_capital"] == 1000.0 and dv["sizing"]["put_capital"] == 2000.0
        assert dv["backtest"]["SSTR"]["stats"]["net"] == pytest.approx(net25 * 0.416 / 0.833, abs=0.02) and dv["size_label"].startswith("$1,000 × 25x")
        assert op.view_sizing(await op.get_sizing(), 1000, 500) is None and op.view_sizing(await op.get_sizing(), "x", 25) is None
        assert (await op.dashboard())["backtest"]["SSTR"]["stats"]["net"] == net25            # the stored size is untouched
        await op.set_sizing({"put_capital": 1000.0, "call_capital": 1000.0}, "owner")
        d = await op.dashboard()
        assert d["backtest"]["SSTR"]["stats"]["net"] == pytest.approx(net25 * 0.416 / 0.833, abs=0.02)
        assert d["backtest"]["SSTR"]["stats"]["capital"] == 2000.0 and "workbook" not in str(d).lower()
    run(go())


def test_live_paper_engine(op, monkeypatch):
    st = op.settle_t(DAY)
    le = op.live_entry_t("SSTR", DAY)
    now = [le + 5]
    eng = op.Engine(clock=lambda: now[0])
    eng.started = now[0] - 3600
    ch = {"P-BTC-60000-241126": {"k": 60000.0, "type": "P", "mark": 100.0, "bid": 98.0, "ask": 102.0, "spot": 60010.0},
          "C-BTC-60000-241126": {"k": 60000.0, "type": "C", "mark": 80.0, "bid": 78.0, "ask": 82.0, "spot": 60010.0}}

    async def fake_chain(d):
        return ch

    async def fake_candles(sym, res, s, e):
        if sym == "BTCUSD":
            return {st - 86400 + 60: (0, 0, 0, 60000.0, 0)}
        if sym.startswith("MARK:C"):
            hi = 170.0 if now[0] > le + 300 else 90.0
            return {le: (80.0, hi, 79.0, 85.0, 0)}
        if sym.startswith("MARK:P"):
            return {le: (100.0, 110.0, 99.0, 100.0, 0)}
        et = int(s) + 180                                             # real-trade candles for the fill check
        return {et: (99.5, 99.5, 98.0, 99.0, 3.0)} if sym.startswith("P-") else {et: (78.0, 78.5, 77.0, 78.0, 2.0)}

    async def fake_products(d, states="expired"):
        return {"P-BTC-60000-241126": {"k": 60000.0, "type": "P", "settle": 59900.0}}

    async def fake_fee(sym):
        return 0.0001, 0.035

    async def fake_fut(self=None):
        return 60020.0
    monkeypatch.setattr(op, "chain", fake_chain); monkeypatch.setattr(op, "candles", fake_candles); monkeypatch.setattr(op, "products", fake_products)
    monkeypatch.setattr(eng, "fee_info", fake_fee); monkeypatch.setattr(eng, "futures_price", fake_fut)

    async def go():
        await eng.tick()
        t = await op.db.opt_live.find_one({"_id": f"SSTR-{DAY.isoformat()}"})
        assert t["status"] == "OPEN" and [l["fill"] for l in t["legs"]] == [99.0, 79.2] and t["legs"][0]["bid"] == 98.0 and t["price"] == 60020.0
        now[0] += 600                                                 # call mark high 170 >= 2 x 79.2: call bought back, put stays open
        await eng.tick()
        t = await op.db.opt_live.find_one({"_id": t["_id"]})
        assert t["legs"][1]["status"] == "STOPPED" and t["legs"][1]["exit_price"] == 160.0 and t["legs"][0]["status"] == "OPEN"
        assert t["fill_checked"] and t["legs"][0]["real"] is True and t["legs"][1]["real"] is False      # bid-side print at 99.5 >= 99.0 only for the put
        now[0] = st + 120                                             # after 17:30: the put settles at 100 (60000 - 59900)
        await eng.tick()
        t = await op.db.opt_live.find_one({"_id": t["_id"]})
        assert t["status"] == "CLOSED" and t["legs"][0]["exit_price"] == pytest.approx(100.0)
        await op.compute()
        d = await op.dashboard()
        lt = d["live"][0]
        q = 0.833
        assert lt["qty"] == q and lt["gross"] == pytest.approx((99.0 - 100.0) * q + (79.2 - 160.0) * q)
        assert d["live_stats"]["SSTR"]["trades"] == 1 and d["live_stats"]["SSTR"]["capital"] == 4000.0
    run(go())


def test_paper_trades_compound_and_the_comparison_is_like_for_like(op, monkeypatch):
    """★ Recommended (compounded): each paper trade is sized from the paper balance after the previous one, and 'Paper vs backtest'
    prices the backtest trade of that day at the paper trade's own size (the compounded backtest has grown far larger)."""
    t, _ = op.build_trade("SSTR", straddle_day(op, settle=60010.0))                     # both legs settle near the strike: a winner
    days = ["2026-11-20", "2026-11-21", "2026-11-22", "2026-11-23", "2026-11-24", "2026-11-25"]
    monkeypatch.setattr(op, "history", lambda: {"trades": {"SSTR": [{**t, "day": d, "entry_ist": f"{d} 17:00"} for d in days]}})

    async def go():
        for d in days[-2:]:
            await op.db.opt_live.insert_one({**t, "_id": f"SSTR-{d}", "key": "SSTR", "day": d, "status": "CLOSED", "created": f"{d}T11:41:00+00:00",
                                             "entry_ist": f"{d} 17:11:00", "rule": op.SSTR_RULE})
        await op.compute()
        d = await op.dashboard()
        assert d["compounded"] and d["size_label"].endswith("· compounded")
        live = sorted(d["live"], key=lambda r: r["day"])
        assert live[0]["capital"] == 4000.0 and live[1]["capital"] == pytest.approx(4000 + live[0]["net"], abs=0.01)
        assert live[1]["equity"] == pytest.approx(4000 + live[0]["net"] + live[1]["net"], abs=0.02)
        assert d["live_stats"]["SSTR"]["final_equity"] == pytest.approx(live[1]["equity"], abs=0.01)
        bt = {r["day"]: r for r in d["backtest"]["SSTR"]["trades"]}
        assert bt["2026-11-25"]["capital"] > live[1]["capital"] and bt["2026-11-25"]["net"] > live[1]["net"]
        c = next(c for c in d["compare"] if c["day"] == "2026-11-25")
        assert c["bt_status"] == "TAKEN" and c["bt_net"] == pytest.approx(live[1]["net"])     # same facts, same size
        csv_text = op.trades_csv("SSTR")
        assert "Capital used ($)" in csv_text.splitlines()[0] and "Equity after ($)" in csv_text.splitlines()[0]
        await op.set_sizing({"compound": False}, "owner")
        d = await op.dashboard()
        assert not d["compounded"] and all(r["capital"] == 4000.0 for r in d["backtest"]["SSTR"]["trades"])
    run(go())


def test_journal_a_is_the_history_file_then_the_servers_own_days_and_there_is_no_journal_b(op, monkeypatch):
    """Owner, 27 Nov 2026: journal B (the server's re-run from 1 Oct 2026) was removed; journal A = history file, then server days."""
    t, _ = op.build_trade("SSTR", straddle_day(op, settle=60010.0))
    hist = ["2026-09-30", "2026-10-01", "2026-10-02", "2026-12-24"]
    monkeypatch.setattr(op, "history", lambda: {"trades": {"SSTR": [{**t, "day": d, "entry_ist": f"{d} 17:00"} for d in hist]}})
    day = lambda d, **kw: {**t, "day": d, "entry_ist": f"{d} 17:00", **kw}  # noqa: E731

    async def go():
        await op.db.opt_backtest.insert_many([
            {"_id": "2026-10-01", "trades": {"SSTR": day("2026-10-01")}, "skips": {}},          # a server doc inside the history period: not used
            {"_id": "2026-11-23", "trades": {"SSTR": day("2026-11-23")}, "skips": {}},          # old 17:00 rule, inside the pick-5 history: not used
            {"_id": "2026-12-25", "trades": {"SSTR": day("2026-12-25")}, "skips": {}, "sstr_rule": op.SSTR_RULE},
            {"_id": "2026-12-26", "trades": {"SSTR": day("2026-12-26")}, "skips": {}, "sstr_rule": "17:10 put>=16"}])          # stored by the old code after the history: not used
        await op.compute()
        d = await op.dashboard()
        a = d["backtest"]["SSTR"]
        assert a["stats"]["trades"] == 5 and "B" not in a and "b_from" not in d and "b_fill" not in d
        assert len(a["curve"]) == 5 and a["curve"][-1]["v"] == a["stats"]["final_equity"]             # the whole balance path, not only the trades sent
        assert len(op.trades_csv("SSTR").splitlines()) == 6
        import viewer
        v = viewer.optpicks_view({**d, "is_admin": False})
        assert v["backtest"]["SSTR"]["stats"]["trades"] == 5 and "max_dd" not in v["backtest"]["SSTR"]["stats"]
    run(go())


def test_server_backfill_runs_only_the_enabled_pick_on_history_days(op, monkeypatch):
    calls = []

    async def fake_fetch(d, keys):
        calls.append((d, tuple(keys)))
        return {"settle": None}
    monkeypatch.setattr(op, "fetch_day", fake_fetch)

    async def go():
        assert await op.backtest_day(date(2026, 10, 5)) is False and await op.backtest_day(date(2026, 11, 24)) is False      # not settled: tried again later
        assert calls == [(date(2026, 10, 5), ("SSTR",)), (date(2026, 11, 24), tuple(op.ORDER))]
    run(go())


def test_old_rule_server_days_are_rerun_for_pick_5_only(op, monkeypatch):
    """Owner, 19 and 25 Dec 2026: a day stored by the code of an older rule after the pick-5 history is run again with today's rule; the other picks stay."""
    calls = []
    t, _ = op.build_trade("SSTR", straddle_day(op, settle=60010.0))

    async def fake_fetch(d, keys):
        calls.append((d, tuple(keys)))
        return {"settle": 60010.0}
    monkeypatch.setattr(op, "fetch_day", fake_fetch)
    monkeypatch.setattr(op, "build_trade", lambda key, D: ({**t, "day": "2026-12-26", "entry_ist": "2026-12-26 17:06"}, None))

    async def go():
        await op.db.opt_backtest.insert_one({"_id": "2026-12-26", "trades": {"SSTR": {"old": True}, "BPS": {"keep": True}}, "skips": {}, "sstr_rule": "17:10 put>=16"})
        assert await op.backtest_day(date(2026, 12, 26)) is True and calls == [(date(2026, 12, 26), ("SSTR",))]
        doc = await op.db.opt_backtest.find_one({"_id": "2026-12-26"})
        assert doc["sstr_rule"] == op.SSTR_RULE and doc["trades"]["BPS"] == {"keep": True} and doc["trades"]["SSTR"]["entry_ist"] == "2026-12-26 17:06"
        assert await op.backtest_day(date(2026, 12, 26)) is False                                   # done once
        await op.db.opt_backtest.insert_one({"_id": "2026-12-22", "trades": {"SSTR": {"old": True}}, "skips": {}})
        assert await op.backtest_day(date(2026, 12, 22)) is False and len(calls) == 1               # an old day inside the pick-5 history: not re-run
    run(go())


def test_old_rule_paper_trades_are_marked_and_the_open_trade_shows_pnl_now(op, monkeypatch):
    """Paper trades from before 25 Dec 2026 ran the 17:10 or the 17:00 rule: shown as 'old rule', not in the paper stats or the comparison.
    An open trade carries the last 1-minute marks and its P&L now."""
    t, _ = op.build_trade("SSTR", straddle_day(op, settle=60010.0))
    monkeypatch.setattr(op, "history", lambda: {"trades": {"SSTR": []}})

    async def go():
        await op.db.opt_live.insert_one({**t, "_id": "SSTR-2026-12-18", "key": "SSTR", "day": "2026-12-18", "status": "CLOSED", "created": "2026-12-18T11:31:00+00:00",
                                         "entry_ist": "2026-12-18 17:01:00"})                         # no rule tag: the old 17:00 rule
        await op.db.opt_live.insert_one({**t, "_id": "SSTR-2026-12-24", "key": "SSTR", "day": "2026-12-24", "status": "CLOSED", "created": "2026-12-24T11:41:00+00:00",
                                         "entry_ist": "2026-12-24 17:11:00", "rule": "17:10 put>=16"})
        legs = [{**l, "status": "OPEN", "mark_now": l["mark"] * 0.5} for l in t["legs"]]
        await op.db.opt_live.insert_one({**t, "legs": legs, "_id": "SSTR-2026-12-25", "key": "SSTR", "day": "2026-12-25", "status": "OPEN",
                                         "created": "2026-12-25T11:37:00+00:00", "entry_ist": "2026-12-25 17:07:00", "rule": op.SSTR_RULE, "marks_at": "17:20"})
        await op.compute()
        d = await op.dashboard()
        assert all(next(x for x in d["live"] if x["day"] == y)["old_rule"] is True for y in ("2026-12-18", "2026-12-24")) and d["live_stats"]["SSTR"]["trades"] == 0
        assert all(c["day"] not in ("2026-12-18", "2026-12-24") for c in d["compare"])
        o = d["open"]
        assert o["day"] == "2026-12-25" and o["old_rule"] is False and o["marks_at"] == "17:20"
        q = o["qty"]
        assert o["pnl_now"] == pytest.approx(sum((l["fill"] - l["mark"] * 0.5) * q for l in t["legs"]) - o["fees"], abs=0.01)
        assert d["put_min"] == 18.0 and any(r["label"] == "Changed" for r in d["rules"])
    run(go())
