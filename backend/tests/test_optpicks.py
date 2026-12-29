"""Option Picks (only pick 5 on the site). Since 29 Dec 2026 (owner, "17:03 secure with profit"): sell the ATM put and call at 17:03 when three price checks pass, with a put and a call about 1.5% away
bought on the same lots, no stop, held to 17:30. Trades are stored as facts and priced at the size settings; Delta fee record + GST on every option at the entry and at settlement (a worthless option
pays none). Pinned here: the backtest file against the Excel, the day's trade built from Delta's data, the practice engine, the one size of the page, and the old rule's list, which is kept."""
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
SZC = {**SZ, "compound": 1.0}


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
    assert st - op.live_entry_t("SSTR", DAY) == 1620                         # sold at 17:03 (owner, 29 Dec 2026)
    assert op.STRATS["SSTR"]["entry"] == (17, 2) and op.PUT_MIN == 10.0 and op.WING == 0.015 and op.STRATS["SSTR"]["code"] == "BTC-OP-ATM-1703-W15-3C"
    assert op.ENABLED == ["SSTR"] and op.SIZING_DEFAULT == SZ and op.RECOMMENDED["key"] == "SSTR"
    assert op.leg_qty("P", 61390.5, SZ) == pytest.approx(0.814)               # owner's example: $50,000 / 61,390.5 -> 0.814 BTC
    assert op.capital_for("SSTR", SZ) == 4000.0 and op.size_label(SZ) == "$4,000 × 25x · fixed"
    assert op.size_label(SZC).endswith("· compounded")
    assert op.leg_qty("P", 60000.0, {**SZ, "put_capital": 1e6}) == 10.0          # never more than 10,000 lots of one option


def test_one_capital_and_one_leverage(op, monkeypatch):
    """Owner, 29 Dec 2026: one capital and one leverage for the whole page. Half of the capital stands behind each sold option."""
    monkeypatch.setattr(op, "compute", lambda: asyncio.sleep(0))
    assert op.one_size(SZ) == {"capital": 4000.0, "leverage": 25.0}

    async def go():
        await op.set_one_size({"capital": 8000}, "owner")
        s = await op.get_sizing()
        assert (s["put_capital"], s["call_capital"], s["put_leverage"], s["call_leverage"]) == (4000.0, 4000.0, 25.0, 25.0) and op.one_size(s) == {"capital": 8000.0, "leverage": 25.0}
        await op.set_one_size({"leverage": 10}, "owner")
        assert op.one_size(await op.get_sizing()) == {"capital": 8000.0, "leverage": 10.0}
        for bad in ({"capital": 50}, {"leverage": 0}, {"leverage": 500}, {"capital": "x"}, {"capital": float("nan")}):
            with pytest.raises(ValueError):
                await op.set_one_size(bad, "owner")
        assert op.one_size(await op.get_sizing()) == {"capital": 8000.0, "leverage": 10.0}
    run(go())


def test_the_history_file_is_the_excel(op):
    """"Option Picks One Trade Plan and Saturday Fly together.xlsx", column Option Picks 17:03."""
    H = op.history()["trades"]
    s = op.stats(op.price_seq("SSTR", H["SSTR"], SZ), 4000.0)
    assert (s["trades"], s["wins"], round(s["net"]), round(s["max_dd"]), round(s["worst"])) == (494, 367, 12007, 329, -215)
    y = {x["year"]: round(x["net"]) for x in op.tables(op.price_seq("SSTR", H["SSTR"], SZ), 4000.0)["yearly"]}
    assert (y["2024"], y["2025"], y["2026"]) == (3060, 5300, 3647)
    assert round(op.stats(op.price_seq("SSTR", H["SSTR"], SZC), 4000.0, True)["final_equity"]) == 69680
    for t in H["SSTR"]:
        assert t["entry_ist"].endswith("17:03") and t["skip"] is None and op.skip_rule(t) is None                       # every row passes the three checks
        sp, sc, bp, bc = t["legs"]
        assert [l["side"] + l["type"] for l in t["legs"]] == ["SELLP", "SELLC", "BUYP", "BUYC"] and bp["k"] < sp["k"] and bc["k"] > sc["k"]
        assert abs(bp["k"] / t["price"] - 0.985) < 0.012 and abs(bc["k"] / t["price"] - 1.015) < 0.012 and all(l["exit"] == "Settle" and not l.get("stop") for l in t["legs"])
    old = [t for t in H["SSTR_1706"] if not t.get("skip")]                                                             # the list of the 17:06 rule is kept, untouched
    assert len(H["SSTR_1706"]) == 1057 and len(old) == 806 and round(op.stats(op.price_seq("SSTR", old, SZ), 4000.0)["net"]) == 18335


SP, SC, BP, BC = "P-BTC-60000-241126", "C-BTC-60000-241126", "P-BTC-59200-241126", "C-BTC-61000-241126"


def day17(op, put=100.0, call=80.0, wing=1.0, fut=60020.0, settle=59000.0, share=1.0):
    """The data of one expiry day as the server fetches it. put, call: Delta's marks; real trades at share x the mark, in the minute that opens at 17:03."""
    st = op.settle_t(DAY); et = op.entry_t("SSTR", DAY); e = et + 60
    m1 = {SP: flat(et - 960, st, 60, put), SC: flat(et - 960, st, 60, call), BP: flat(et - 960, st, 60, wing), BC: flat(et - 960, st, 60, wing)}
    tr = lambda px: {e: (px, px, px, px, 5.0)}
    return {"day": DAY, "prods": prods([59000, 59200, 59800, 60000, 60200, 60800, 61000], settle), "settle": settle, "index": {}, "fut": {et: (0, 0, 0, fut, 0)}, "futp": {}, "m5": {}, "t5": {},
            "m1": m1, "t1": {SP: tr(put * share), SC: tr(call * share), BP: tr(wing), BC: tr(wing)}}


def test_the_day_is_built_as_the_study_did(op):
    t, why = op.build_trade("SSTR", day17(op))
    assert why is None and t["skip"] is None and "net" not in t and "qty" not in t and t["entry_ist"].endswith("17:03")          # facts only
    assert [(l["side"], l["sym"]) for l in t["legs"]] == [("SELL", SP), ("SELL", SC), ("BUY", BP), ("BUY", BC)]                   # the strikes nearest 1.5% away
    assert [l["fill"] for l in t["legs"]] == [98.0, 78.4, 1.2, 1.2]                                                              # sold 2% lower, protection at least $0.20 or 10% higher
    assert [l["exit_price"] for l in t["legs"]] == [1000.0, 0.0, 200.0, 0.0] and all(l["exit"] == "Settle" for l in t["legs"])
    assert op.build_trade("SSTR", day17(op, put=10.0, call=12.0))[0]["skip"] == "The put is too cheap"
    assert op.build_trade("SSTR", day17(op, share=0.85))[0]["skip"] == "Buyers pay too little for these options"
    assert op.build_trade("SSTR", day17(op, put=300.0, call=40.0))[0]["skip"] == "One side is too small compared with the other"
    D = day17(op); D["t1"][SP] = {}                                                                                             # nobody traded the put
    assert op.build_trade("SSTR", D) == (None, "nobody traded these options")
    D["t1"][SP] = {op.entry_t("SSTR", DAY) - 60: (120.0, 120.0, 120.0, 120.0, 2.0)}                                             # an older trade never counts for more than Delta's mark
    assert op.build_trade("SSTR", D)[0]["legs"][0]["fill"] == 98.0
    D = day17(op); D["t1"][SP] = {op.entry_t("SSTR", DAY) + 60: (400.0, 400.0, 400.0, 400.0, 1.0), op.entry_t("SSTR", DAY) + 120: (99.0, 99.0, 99.0, 99.0, 1.0)}      # a freak print is left out
    assert op.build_trade("SSTR", D)[0]["legs"][0]["fill"] == 97.0


def test_the_stop_code_of_the_switched_off_pick_still_works(op):
    """Short ATM put 16:00 with a 2x stop (off since 2026): its code is kept, so its test is too."""
    st = op.settle_t(DAY); et = op.entry_t("SP16", DAY)
    m = flat(et, st, 60, 100.0); m[et + 600] = (100.0, 199.0, 99.0, 150.0, 0.0)
    D = {"day": DAY, "prods": prods([59800, 60000]), "settle": 59000.0, "index": {}, "fut": {et: (0, 0, 0, 60020.0, 0)}, "futp": {}, "m5": {}, "t5": {}, "m1": {SP: m}, "t1": {SP: {et: (100.0, 100.0, 99.0, 99.0, 5.0)}}}
    t, why = op.build_trade("SP16", D)
    l = t["legs"][0]
    assert why is None and l["fill"] == 99.0 and l["stop"] == 198.0 and l["exit"] == "Stop" and l["exit_price"] == pytest.approx(200.0) and l["real"] is True
    m[et] = (15.0, 15.0, 15.0, 15.0, 0.0)
    assert op.build_trade("SP16", D)[0]["skip"] == "put mark below $20"


def test_the_not_checked_note_follows_the_size_on_the_page(op):
    """23 Dec 2026: the page said "$100,000 of short options on $4,000" while it was sized at $17,500 a leg."""
    assert op.not_checked(op.SIZING_DEFAULT) == "Not checked: Delta's margin for $100,000 of short options on $4,000, and whether the order book has that size at the entry minute"
    big = {**op.SIZING_DEFAULT, "put_capital": 17500.0, "call_capital": 17500.0}
    assert "$875,000 of short options on $35,000" in op.not_checked(big)
    assert "$31,000 of short options on $3,000" in op.not_checked({"put_capital": 1000.0, "put_leverage": 25.0, "call_capital": 2000.0, "call_leverage": 3.0})


def test_price_at_size(op):
    t, _ = op.build_trade("SSTR", day17(op))
    p = op.price(t, SZ)
    q = 0.833                                                                     # floor(50000 / 60020 / 0.001) x 0.001
    assert p["qty"] == q and all(l["qty"] == q for l in p["legs"])                # the same lots on all four options
    gross = (98.0 - 1000.0 + 78.4 - 0.0 + 200.0 - 1.2 + 0.0 - 1.2) * q
    fee = lambda px, npx: min(0.0001 * npx * q, 0.035 * px * q) * 1.18
    fees = fee(98.0, 60020) + fee(78.4, 60020) + 2 * fee(1.2, 60020) + fee(1000.0, 59000) + fee(200.0, 59000)      # the two options that end in the money pay the settlement fee
    assert p["gross"] == pytest.approx(gross) and p["fees"] == pytest.approx(fees) and p["net"] == pytest.approx(gross - fees)
    assert p["net_v2"] < p["net"]                                                 # worse fills and double fees: sold lower, bought higher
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
    t, _ = op.build_trade("SSTR", day17(op, settle=60010.0))                                  # both legs settle: a winner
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
    t, _ = op.build_trade("SSTR", day17(op))
    skip, _ = op.build_trade("SSTR", day17(op, put=10.0, call=12.0))
    monkeypatch.setattr(op, "history", lambda: {"trades": {"SSTR": [t]}})

    async def go():
        await op.db.opt_backtest.insert_one({"_id": "2026-11-23", "trades": {"SSTR": {**skip, "day": "2026-11-23"}}, "skips": {}})
        await op.compute()
        d = await op.dashboard()
        assert d["backtest"]["SSTR"]["stats"]["trades"] == 1 and d["order_notional"] == 100000
        net25 = d["backtest"]["SSTR"]["stats"]["net"]
        rd = d["backtest"]["SSTR"]["realdata"][0]
        assert rd["size"].startswith("$4,000 × 25x") and rd["verdict"].startswith("Profitable in 2024, 2025 and 2026")
        with pytest.raises(ValueError):
            await op.set_sizing({"put_leverage": 500}, "owner")
        # a viewer's own size for one response (owner, 14 Dec 2026): the same figures as the stored size would give, nothing saved
        v = op.view_sizing(await op.get_sizing(), 1000, 25)
        dv = await op.dashboard(v)
        assert dv["viewing_own_size"] and dv["view_sizing"]["put_capital"] == 1000.0 and dv["sizing"]["put_capital"] == 2000.0
        assert dv["backtest"]["SSTR"]["stats"]["net"] == pytest.approx(net25 * 0.416 / 0.833, abs=0.02) and dv["size_label"].startswith("$2,000 × 25x")
        assert op.view_sizing(await op.get_sizing(), 1000, 500) is None and op.view_sizing(await op.get_sizing(), "x", 25) is None
        assert (await op.dashboard())["backtest"]["SSTR"]["stats"]["net"] == net25            # the stored size is untouched
        await op.set_sizing({"put_capital": 1000.0, "call_capital": 1000.0}, "owner")
        d = await op.dashboard()
        assert d["backtest"]["SSTR"]["stats"]["net"] == pytest.approx(net25 * 0.416 / 0.833, abs=0.02)
        assert d["backtest"]["SSTR"]["stats"]["capital"] == 2000.0 and "workbook" not in str(d).lower()
    run(go())


def _engine(op, monkeypatch, ch, settle=59900.0):
    import closing
    now = [op.live_entry_t("SSTR", DAY) + 5]
    eng = op.Engine(clock=lambda: now[0])
    eng.started = now[0] - 3600

    async def fake_chain(d):
        return ch

    async def fake_candles(sym, res, s, e):                                      # real trades for the fill check
        et = int(s) + 180
        return {et: (98.5, 98.5, 97.0, 98.0, 3.0)} if sym == SP else {et: (77.0, 77.5, 76.0, 77.0, 2.0)} if sym == SC else {et: (1.0, 1.2, 1.0, 1.0, 2.0)}

    async def fake_products(d, states="expired"):
        return {SP: {"k": 60000.0, "type": "P", "settle": settle}}

    async def fake_fee(sym):
        return 0.0001, 0.035

    async def fake_fut(self=None):
        return 60020.0
    monkeypatch.setattr(op, "chain", fake_chain); monkeypatch.setattr(op, "candles", fake_candles); monkeypatch.setattr(op, "products", fake_products)
    monkeypatch.setattr(eng, "fee_info", fake_fee); monkeypatch.setattr(eng, "futures_price", fake_fut)
    monkeypatch.setitem(sys.modules, "closing", closing); monkeypatch.setattr(closing, "db", op.db)
    return eng, now


def book(put=(98.0, 100.0), call=(78.0, 80.0), wing=(1.0, 1.2)):
    row = lambda k, t, bid, ask, mark: {"k": float(k), "type": t, "mark": mark, "bid": bid, "ask": ask, "spot": 60010.0}
    return {SP: row(60000, "P", put[0], put[1] + 2, put[1]), SC: row(60000, "C", call[0], call[1] + 2, call[1]), BP: row(59200, "P", *wing, 1.1), BC: row(61000, "C", *wing, 1.1)}


def test_live_paper_engine(op, monkeypatch):
    ch = book()
    eng, now = _engine(op, monkeypatch, ch)
    key = f"SSTR-{DAY.isoformat()}"

    async def go():
        await eng.tick()
        t = await op.db.opt_live.find_one({"_id": key})
        assert t["status"] == "OPEN" and t["price"] == 60020.0 and t["rule"] == op.SSTR_RULE and [c["ok"] for c in t["checks"]] == [True] * 3
        assert [(l["side"], l["sym"], l["fill"]) for l in t["legs"]] == [("SELL", SP, 98.0), ("SELL", SC, 78.0), ("BUY", BP, 1.2), ("BUY", BC, 1.2)]      # sold at the best bid, bought at the best ask
        ch[SP]["mark"], now[0] = 400.0, now[0] + 600                                      # four times the price: there is no stop, only the P&L now moves
        await eng.tick()
        t = await op.db.opt_live.find_one({"_id": key})
        assert all(l["status"] == "OPEN" for l in t["legs"]) and t["legs"][0]["mark_now"] == 400.0 and t["marks_at"] and t["fill_checked"]
        assert t["legs"][0]["real"] is True and t["legs"][1]["real"] is False             # a print at 98.5 >= 98.0 only for the put
        now[0] = op.settle_t(DAY) + 120                                                   # settled at 59,900
        await eng.tick()
        t = await op.db.opt_live.find_one({"_id": key})
        assert t["status"] == "CLOSED" and [l["exit_price"] for l in t["legs"]] == pytest.approx([100.0, 0, 0, 0])
        await op.compute()
        d = await op.dashboard()
        lt, q = d["live"][0], 0.833
        assert lt["qty"] == q and lt["gross"] == pytest.approx((98.0 - 100.0 + 78.0 - 1.2 - 1.2) * q)
        assert d["live_stats"]["SSTR"]["trades"] == 1 and d["live_stats"]["SSTR"]["capital"] == 4000.0
    run(go())


@pytest.mark.parametrize("ch,busy,called,why", [
    (book(put=(9.0, 10.0), call=(20.0, 21.0)), None, None, "The put is too cheap"),
    (book(put=(60.0, 100.0)), None, None, "Buyers pay too little for these options"),
    (book(put=(98.0, 100.0), call=(12.0, 12.5)), None, None, "One side is too small compared with the other"),
    (book(), "The Saturday Fly still uses the money until 17:04", None, "The Saturday Fly still uses the money until 17:04"),
    (book(), None, {"action": "SKIP", "why": "The put is too cheap"}, "skipped at 17:01: The put is too cheap"),
    (book(wing=(1.0, None)), None, None, "Delta shows no seller for the protection")])
def test_the_practice_trade_is_skipped(op, monkeypatch, ch, busy, called, why):
    import closing
    eng, now = _engine(op, monkeypatch, ch)

    async def b(d, t):
        return busy

    async def c(d):
        return called
    monkeypatch.setattr(closing, "busy", b); monkeypatch.setattr(closing, "called", c)

    async def go():
        await eng.tick()
        t = await op.db.opt_live.find_one({"_id": f"SSTR-{DAY.isoformat()}"})
        assert t["status"] == "SKIPPED" and t["reason"] == why
    run(go())


def test_paper_trades_compound_and_the_comparison_is_like_for_like(op, monkeypatch):
    """★ Recommended (compounded): each paper trade is sized from the paper balance after the previous one, and 'Paper vs backtest'
    prices the backtest trade of that day at the paper trade's own size (the compounded backtest has grown far larger)."""
    t, _ = op.build_trade("SSTR", day17(op, settle=60010.0))                     # both legs settle near the strike: a winner
    days = ["2026-11-20", "2026-11-21", "2026-11-22", "2026-11-23", "2026-11-24", "2026-11-25"]
    monkeypatch.setattr(op, "history", lambda: {"trades": {"SSTR": [{**t, "day": d, "entry_ist": f"{d} 17:00"} for d in days]}})

    async def go():
        for d in days[-2:]:
            await op.db.opt_live.insert_one({**t, "_id": f"SSTR-{d}", "key": "SSTR", "day": d, "status": "CLOSED", "created": f"{d}T11:41:00+00:00",
                                             "entry_ist": f"{d} 17:11:00", "rule": op.SSTR_RULE})
        await op.set_sizing({"compound": True}, "owner")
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
    t, _ = op.build_trade("SSTR", day17(op, settle=60010.0))
    hist = ["2026-09-30", "2026-10-01", "2026-10-02", "2026-12-28"]
    monkeypatch.setattr(op, "history", lambda: {"trades": {"SSTR": [{**t, "day": d, "entry_ist": f"{d} 17:00"} for d in hist]}})
    day = lambda d, **kw: {**t, "day": d, "entry_ist": f"{d} 17:00", **kw}  # noqa: E731

    async def go():
        await op.db.opt_backtest.insert_many([
            {"_id": "2026-10-01", "trades": {"SSTR": day("2026-10-01")}, "skips": {}},          # a server doc inside the history period: not used
            {"_id": "2026-11-23", "trades": {"SSTR": day("2026-11-23")}, "skips": {}},          # old 17:00 rule, inside the pick-5 history: not used
            {"_id": "2026-12-29", "trades": {"SSTR": day("2026-12-29")}, "skips": {}, "sstr_rule": op.SSTR_RULE},
            {"_id": "2026-12-30", "trades": {"SSTR": day("2026-12-30")}, "skips": {}, "sstr_rule": "17:06 put>=18"}])          # stored by the old code after the history: not used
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


def test_old_server_days_without_a_leg_type_do_not_stop_the_page(op, monkeypatch):
    """29 Dec 2026, live: days stored in November hold the switched-off picks with legs that have no "type". The page's calculation stopped on them."""
    old = lambda *syms: {"day": "2026-11-23", "entry_ist": "2026-11-23 16:00", "price": 60000.0, "settle": 60000.0, "skip": None, "legs": [{"side": "SELL", "sym": x, "k": 60000.0, "mark": 50.0, "fill": 49.0, "exit": "Settle", "exit_price": 0.0} for x in syms]}

    async def go():
        await op.db.opt_backtest.insert_many([{"_id": "2026-11-23", "trades": {"SP16": old("P-BTC-60000-231126"), "IFLY": old("P-BTC-60000-231126", "C-BTC-60000-231126"), "SSTR": old("P-BTC-60000-231126", "C-BTC-60000-231126")}, "skips": {}},
                                              {"_id": "2026-12-29", "trades": {"SSTR": {**old("P-BTC-60000-291226", "C-BTC-60000-291226"), "day": "2026-12-29", "entry_ist": "2026-12-29 17:03"}}, "skips": {}, "sstr_rule": op.SSTR_RULE}])
        await op.compute()
        d = await op.dashboard()
        assert d["error"] is None and d["backtest"]["SSTR"]["stats"]["trades"] == 495 and len(op.beside(dict(op.SIZING_DEFAULT))["compounded_view"]["yearly"]) == 4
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
    t, _ = op.build_trade("SSTR", day17(op, settle=60010.0))

    async def fake_fetch(d, keys):
        calls.append((d, tuple(keys)))
        return {"settle": 60010.0}
    monkeypatch.setattr(op, "fetch_day", fake_fetch)
    monkeypatch.setattr(op, "build_trade", lambda key, D: ({**t, "day": "2026-12-30", "entry_ist": "2026-12-30 17:03"}, None))

    async def go():
        await op.db.opt_backtest.insert_one({"_id": "2026-12-30", "trades": {"SSTR": {"old": True}, "BPS": {"keep": True}}, "skips": {}, "sstr_rule": "17:06 put>=18"})
        assert await op.backtest_day(date(2026, 12, 30)) is True and calls == [(date(2026, 12, 30), ("SSTR",))]
        doc = await op.db.opt_backtest.find_one({"_id": "2026-12-30"})
        assert doc["sstr_rule"] == op.SSTR_RULE and doc["trades"]["BPS"] == {"keep": True} and doc["trades"]["SSTR"]["entry_ist"] == "2026-12-30 17:03"
        assert await op.backtest_day(date(2026, 12, 30)) is False                                   # done once
        await op.db.opt_backtest.insert_one({"_id": "2026-12-22", "trades": {"SSTR": {"old": True}}, "skips": {}})
        assert await op.backtest_day(date(2026, 12, 22)) is False and len(calls) == 1               # an old day inside the pick-5 history: not re-run
    run(go())


def test_old_rule_paper_trades_are_marked_and_the_open_trade_shows_pnl_now(op, monkeypatch):
    """Practice trades from before 30 Dec 2026 ran older rules (17:06, 17:10, 17:00): shown as 'old rule', not in the paper stats or the comparison.
    An open trade carries the last 1-minute marks and its P&L now."""
    t, _ = op.build_trade("SSTR", day17(op, settle=60010.0))
    monkeypatch.setattr(op, "history", lambda: {"trades": {"SSTR": []}})

    async def go():
        await op.db.opt_live.insert_one({**t, "_id": "SSTR-2026-12-18", "key": "SSTR", "day": "2026-12-18", "status": "CLOSED", "created": "2026-12-18T11:31:00+00:00",
                                         "entry_ist": "2026-12-18 17:01:00"})                         # no rule tag: the old 17:00 rule
        await op.db.opt_live.insert_one({**t, "_id": "SSTR-2026-12-28", "key": "SSTR", "day": "2026-12-28", "status": "CLOSED", "created": "2026-12-28T11:41:00+00:00",
                                         "entry_ist": "2026-12-28 17:11:00", "rule": "17:06 put>=18"})
        legs = [{**l, "status": "OPEN", "mark_now": (l["mark"] or 1.0) * 0.5} for l in t["legs"]]
        await op.db.opt_live.insert_one({**t, "legs": legs, "_id": "SSTR-2026-12-31", "key": "SSTR", "day": "2026-12-31", "status": "OPEN",
                                         "created": "2026-12-31T11:37:00+00:00", "entry_ist": "2026-12-31 17:03:05", "rule": op.SSTR_RULE, "marks_at": "17:20"})
        await op.compute()
        d = await op.dashboard()
        assert all(next(x for x in d["live"] if x["day"] == y)["old_rule"] is True for y in ("2026-12-18", "2026-12-28")) and d["live_stats"]["SSTR"]["trades"] == 0
        assert all(c["day"] not in ("2026-12-18", "2026-12-28") for c in d["compare"])
        o = d["open"]
        assert o["day"] == "2026-12-31" and o["old_rule"] is False and o["marks_at"] == "17:20"
        q = o["qty"]
        assert o["pnl_now"] == pytest.approx(sum((1 if l["side"] == "SELL" else -1) * (l["fill"] - m * 0.5) * q for l, m in zip(t["legs"], (100, 80, 1, 1))) - o["fees"], abs=0.01)
        assert d["put_min"] == 10.0 and any(r["label"] == "Changed" for r in d["rules"])
    run(go())
