"""Option Bot (owner, 23 Dec 2026): it copies the two paper bots' trades as orders. No real-money path; never a naked leg; never twice; never late."""
import asyncio
import inspect
import time
from datetime import date

import pytest

pytest.importorskip("mongomock_motor")
from mongomock_motor import AsyncMongoMockClient  # noqa: E402

import closing as cb  # noqa: E402
import mtplan as mp  # noqa: E402
import optbot as ob  # noqa: E402
import satpaper as sp  # noqa: E402
import solo  # noqa: E402

DAY = "2026-12-24"
TE = mp.entry_ts(date(2026, 12, 24), "down")                    # Wed 23 Dec 23:30 IST
run = lambda c: asyncio.new_event_loop().run_until_complete(c)


class Fake:
    """An exchange in memory. fail: {sym: how}; how = "none" (no buyers), "half" (fills half), "refuse", "lost" (fills, then the answer is lost)."""
    books, menu = {}, None

    def __init__(self, fail=None, avail=None, pos=None):
        self.pos, self.fail, self.avail, self.orders, self.settle_px = dict(pos or {}), dict(fail or {}), avail, [], None

    async def info(self, sym):
        return {"symbol": sym, "product_id": len(sym), "tick": 0.1, "settle": self.settle_px}

    async def book(self, sym):
        if self.fail.get(sym) == "none":
            return {"buy": [], "sell": []}
        p = self.books.get(sym, 100.0)
        return {"buy": [(p - 1, 10 ** 6)], "sell": [(p + 1, 10 ** 6)]}

    async def listed(self, expiry):
        return self.menu or {"P1": ("P", 45000.0), "C1": ("C", 48600.0), "PW": ("P", 44000.0), "CW": ("C", 51000.0), "SP": ("P", 47000.0), "SC": ("C", 47000.0), "BP": ("P", 44600.0), "BC": ("C", 49400.0)}

    async def balance(self):
        return None if self.avail is None else {"equity": self.avail, "available": self.avail}

    async def set_leverage(self, leg, lev):
        return lev

    async def place(self, leg, side, size, price=None, tif="ioc", reduce_only=False, coid=None):
        how, sym = self.fail.get(leg["symbol"]), leg["symbol"]
        if how == "refuse" and not reduce_only:
            raise RuntimeError("Delta 400: insufficient_margin")
        assert coid not in [o[3] for o in self.orders], "the same order id was sent twice"
        got = size // 2 if how == "half" and not reduce_only and size > 1 else size
        if how == "half" and not reduce_only:
            self.fail[sym] = "none"
        self.orders.append((side, sym, got, coid, reduce_only))
        self.pos[sym] = self.pos.get(sym, 0) + (got if side == "buy" else -got)
        if how == "lost":
            self.fail.pop(sym)
            raise TimeoutError("no answer")
        b = await Fake.book(self, sym) if self.fail.get(sym) != "none" else {"buy": [(99.0, 1)], "sell": [(101.0, 1)]}
        return {"filled": got, "avg": b["sell"][0][0] if side == "buy" else b["buy"][0][0], "latency_ms": 5, "open": False}

    async def positions(self, legs):
        return {x["symbol"]: self.pos.get(x["symbol"], 0) for x in legs}

    async def open_orders(self, legs):
        return []

    async def close(self):
        return None


@pytest.fixture()
def env(monkeypatch):
    base = AsyncMongoMockClient()["ci"]
    for m in (ob, solo, sp, cb):
        monkeypatch.setattr(m, "db", base)

    async def nowait(*a):
        return None
    monkeypatch.setattr(ob, "_WAIT", nowait)
    monkeypatch.setattr(ob, "ENTRY_SEC", 0.2)
    monkeypatch.setattr(ob, "_BROKERS", {})
    monkeypatch.setattr(ob, "_LOCKS", {})

    async def strikes(expiry):
        return {"P": [44000.0, 44800.0, 45000.0, 45200.0], "C": [48400.0, 48600.0, 48800.0, 51000.0]}
    monkeypatch.setattr(ob, "listed", strikes)
    ex = Fake()
    monkeypatch.setattr(ob, "broker_for", lambda t: ob._BROKERS.setdefault("x", ex))
    Fake.books = {"P1": 110.0, "C1": 98.0, "PW": 12.0, "CW": 9.0}
    return base, ex


def paper(status="open", **rule):
    return {"_id": f"{DAY}-night", "expiry": DAY, "check": "night", "slot": "down", "status": status, "kind": "down", "name": "Down Strangle", "spot": 46800.0, "btc_now": 46800.0, "btc_30d": 61000.0, "qty": 0.512, "hold": True,
            "settings": {"capital": 4000.0, "leverage": 12.0}, "legs": [["P1", 45000.0, "P", None, None], ["C1", 48600.0, "C", None, None]],
            "wings": [{"sym": "PW", "k": 44000.0, "type": "P", "qty": 0.4}, {"sym": "CW", "k": 51000.0, "type": "C", "qty": 0.512}],
            "rule": {"status": status, "entry_ts": TE, "fills": [109.0, 97.0], "wing_marks": [12.0, 9.0], **rule}}


def only(base, tid=f"solo:{DAY}-night:CHECK"):
    return run(base[ob.COLL].find_one({"_id": tid}))


def test_check_and_practice_cannot_reach_the_real_exchange():
    assert ob.TestnetBroker().mode == "TESTNET" and "testnet" in ob.TestnetBroker()._client().base_url.host
    assert "place" in ob.BookBroker.__dict__ and "_req" not in inspect.getsource(ob.BookBroker) and "post" not in inspect.getsource(ob.BookBroker).lower()
    assert "demo" not in ob.DEFAULTS and "testnet" not in ob.DEFAULTS


def test_it_copies_the_paper_trade_insurance_first_and_only_once(env):
    base, ex = env
    run(base[solo.COLL].insert_one(paper()))
    run(ob.step(TE + 70))
    t = only(base)
    assert t["status"] == "OPEN" and [(s, y, n) for s, y, n, *_ in ex.orders] == [("buy", "PW", 400), ("buy", "CW", 512), ("sell", "P1", 512), ("sell", "C1", 512)]
    n = len(ex.orders)
    run(ob.step(TE + 80)); run(ob.step(TE + 90))
    assert len(ex.orders) == n and run(base[ob.COLL].count_documents({})) == 1
    checks = {c["name"]: c["ok"] for c in ob.verify(only(base), paper())}
    assert checks["Right trade for the market"] and checks["Strikes are the rule's"] and checks["Every leg filled"] and checks["Insurance bought before selling"] and checks["Positions match"] and checks["One trade at a time"]


def test_it_leaves_when_the_paper_trade_leaves(env):
    base, ex = env
    run(base[solo.COLL].insert_one(paper()))
    run(ob.step(TE + 70))
    run(base[solo.COLL].replace_one({"_id": f"{DAY}-night"}, paper("closed", exit="Take 80%", exit_ts=TE + 5000, net=60.0)))
    Fake.books = {"P1": 20.0, "C1": 15.0, "PW": 3.0, "CW": 0.3}                 # the call wing is worth less than $0.50: left to expire
    ex.orders.clear()
    run(ob.step(TE + 5040))
    t = only(base)
    assert [(s, y, r) for s, y, _, _, r in ex.orders] == [("buy", "P1", True), ("buy", "C1", True), ("sell", "PW", True)]
    assert t["status"] == "CLOSED" and t["exit"] == "Take 80%" and ex.pos == {"PW": 0, "CW": 512, "P1": 0, "C1": 0}
    gross = (109 - 21) * .512 + (97 - 16) * .512 + (2 - 13) * .4 + (0 - 10) * .512
    assert abs(t["gross"] - gross) < 0.01 and t["net"] < t["gross"]


def test_settlement_pays_each_option_its_value(env):
    base, ex = env
    run(base[solo.COLL].insert_one(paper()))
    run(ob.step(TE + 70))
    tx = mp.expiry_ts(date(2026, 12, 24))
    run(ob.step(tx + 10))
    assert only(base)["status"] == "SETTLING"                                    # Delta has not published the price yet
    ex.settle_px = 44500.0
    run(ob.step(tx + 60))
    t = only(base)
    assert t["status"] == "CLOSED" and abs(t["gross"] - ((109 - 500) * .512 + 97 * .512 - 13 * .4 - 10 * .512)) < 0.01


@pytest.mark.parametrize("sym,how", [("C1", "none"), ("C1", "half"), ("P1", "refuse"), ("CW", "none"), ("PW", "half")])
def test_an_entry_that_cannot_be_filled_whole_is_closed_never_a_naked_leg(env, sym, how):
    base, ex = env
    ex.fail[sym] = how
    run(base[solo.COLL].insert_one(paper()))
    run(ob.step(TE + 70))
    if sym in ("CW", "PW"):
        assert not [o for o in ex.orders if o[0] == "sell" and not o[4]], "an option was sold without its insurance"
    ex.fail.clear()
    for k in range(3):
        run(ob.step(TE + 80 + k))
    t = only(base)
    assert t["status"] == "FAILED" and t["failed"] and min(ex.pos.values()) == 0               # nothing sold is left open
    assert not any(ex.pos.values()) or (sym, how) == ("PW", "half")                # a bought option nobody bids for can only expire: it cannot lose more


def test_a_lost_answer_does_not_send_the_order_twice(env):
    base, ex = env
    ex.fail["P1"] = "lost"
    run(base[solo.COLL].insert_one(paper()))
    run(ob.step(TE + 70))
    t = only(base)
    assert t["status"] == "OPEN" and ex.pos["P1"] == -512 and len([o for o in ex.orders if o[1] == "P1"]) == 1 and next(x for x in t["legs"] if x["sym"] == "P1")["estimated"]


def test_never_late_and_never_on_top_of_another_position(env):
    base, ex = env
    run(base[solo.COLL].insert_one(paper()))
    run(ob.step(TE + 700))
    assert only(base)["status"] == "MISSED" and ex.orders == []
    run(base[ob.COLL].delete_many({}))
    ex.pos["P1"] = -10                                                             # the owner's own trade
    run(ob.step(TE + 70))
    assert only(base)["status"] == "SKIPPED" and ex.orders == [] and ex.pos["P1"] == -10


def test_a_restart_in_the_middle_of_the_entry_ends_flat(env):
    base, ex = env
    run(base[solo.COLL].insert_one(paper()))
    run(ob.step(TE + 70))
    ex.pos.update(P1=-512, C1=-100)                                                # the server died while the call was being sold
    run(base[ob.COLL].update_one({}, {"$set": {"status": "ENTERING"}}))
    run(ob.step(TE + 80))
    assert only(base)["status"] == "FAILED" and not any(ex.pos.values())


def test_the_safety_close_does_not_wait_for_a_silent_paper_bot(env):
    base, ex = env
    d = {**paper(), "kind": "night", "name": "Night Strangle", "hold": False}
    run(base[solo.COLL].insert_one(d))
    run(ob.step(TE + 70))
    tc = mp.close_ts(date(2026, 12, 24))
    run(ob.step(tc + 100)); assert only(base)["status"] == "OPEN"
    run(ob.step(tc + 300)); assert only(base)["status"] == "CLOSED" and "safety" in only(base)["exit"]


def test_the_1655_close_does_not_wait_for_the_paper_bot(env):
    """The money must be free when Option Picks enters at 17:06: the bot closes at 16:55:00 by its own clock (owner, 29 Dec 2026), the paper bot a few seconds later on Delta's price."""
    base, ex = env
    late = solo.late_ts(date(2026, 12, 24))
    run(base[solo.COLL].insert_one({**paper(), "hold": False, "close_at": late}))
    run(ob.step(TE + 70))
    run(ob.step(late - 2)); assert only(base)["status"] == "OPEN"
    n = len(ex.orders)
    run(ob.step(late + 1))
    t = only(base)
    assert t["status"] == "CLOSED" and t["exit"] == "Close 16:55" and t["exit_rule_ts"] == late and not any(ex.pos.values())
    assert [o[0] for o in ex.orders[n:]] == ["buy", "buy", "sell", "sell"]                          # the sold options first, then the wings
    done = {**paper("closed", exit="Close 16:55", exit_ts=late, net=10.0), "hold": False, "close_at": late}
    assert {c["name"]: c["ok"] for c in ob.verify(t, done)}["Closed for the rule's reason"]
    fly = {"_id": "2026-12-26", "expiry": "2026-12-26", "status": "open", "spot": 47000.0, "lots": 100, "settings": {"leverage": 10.0}, "rule": {"fills": [500.0, 480.0, 40.0, 30.0]}, "close": 123,
           "legs": [[-1, "SP", 47000.0, "P", None, None], [-1, "SC", 47000.0, "C", None, None], [1, "BP", 44600.0, "P", None, None], [1, "BC", 49400.0, "C", None, None]]}
    p = ob.plan_of("fly", fly)
    assert p["close_ts"] == 123 and p["hold"] is False


def test_a_close_that_moves_earlier_is_followed_while_the_trade_is_open(env):
    """Owner, 29 Dec 2026: a trade opened under the 17:04 close is closed at 16:55 too, by the bot as by the paper trade. It never moves later."""
    base, ex = env
    late, was = solo.late_ts(date(2026, 12, 24)), mp.expiry_ts(date(2026, 12, 24)) - 1560
    run(base[solo.COLL].insert_one({**paper(), "hold": False, "close_at": was}))
    run(ob.step(TE + 70))
    assert only(base)["close_ts"] == was
    run(base[solo.COLL].update_one({"_id": paper()["_id"]}, {"$set": {"close_at": late}}))
    run(ob.step(late - 20)); assert only(base)["status"] == "OPEN" and only(base)["close_ts"] == late
    run(base[solo.COLL].update_one({"_id": paper()["_id"]}, {"$set": {"close_at": was}}))
    run(ob.step(late - 5)); assert only(base)["close_ts"] == late
    run(ob.step(late + 1))
    t = only(base)
    assert t["status"] == "CLOSED" and t["exit_rule_ts"] == late and not any(ex.pos.values())


def test_size_is_cut_to_the_account_and_the_limit(env):
    legs = ob.plan_of("solo", paper())["legs"]
    assert ob.fit(legs, 46800.0, 12.0, None, 2000) == (1.0, None)
    s, why = ob.fit(legs, 46800.0, 12.0, 1000.0, 2000)
    assert 0.2 < s < 0.26 and "$1,000" in why and ob.fit(legs, 46800.0, 12.0, None, 256)[0] == 0.5


def test_the_saturday_fly_becomes_four_orders():
    d = {"_id": "2026-12-26", "expiry": "2026-12-26", "status": "open", "spot": 47000.0, "lots": 100, "settings": {"leverage": 10.0}, "rule": {"fills": [500.0, 480.0, 40.0, 30.0]},
         "legs": [[-1, "SP", 47000.0, "P", None, None], [-1, "SC", 47000.0, "C", None, None], [1, "BP", 44600.0, "P", None, None], [1, "BC", 49400.0, "C", None, None]]}
    p = ob.plan_of("fly", d)
    assert [(x["side"], x["sym"], x["lots"], x["rule"]) for x in p["legs"]] == [("BUY", "BP", 100, 40.0), ("BUY", "BC", 100, 30.0), ("SELL", "SP", 100, 500.0), ("SELL", "SC", 100, 480.0)]
    assert p["hold"] and p["entry_ts"] == sp.times(date(2026, 12, 26))[0] and ob.plan_of("fly", {**d, "lots": 0}) is None


def test_the_second_opinion_on_the_strikes():
    ks = [float(k) for k in range(44000, 50001, 200)]
    L = {"P": ks, "C": ks}
    assert ob.pick("down", 46846.0, L) == [("SELL", "P", 45000.0), ("SELL", "C", 48800.0)]
    assert ob.pick("day_up", 46846.0, L) == [("SELL", "P", 46600.0), ("BUY", "P", 45200.0)]
    assert ob.pick("day_range", 46846.0, L) == [("SELL", "P", 46600.0), ("BUY", "P", 45200.0)]      # 0.6% below (owner, 1 Jan 2027), the protection 3% lower
    assert ob.pick("fly", 46846.0, L) == [("SELL", "P", 46800.0), ("SELL", "C", 46800.0), ("BUY", "P", 44600.0), ("BUY", "C", 49200.0)]


def test_order_ids_are_short_and_unique():
    t = {"_id": "solo:2026-12-24-night:TESTNET"}
    ids = {ob.coid(t, i, n, o) for i in range(4) for n in range(40) for o in (True, False)}
    assert len(ids) == 320 and max(map(len, ids)) <= 32


def test_the_paper_bots_only_look_sooner():
    q = 1_800_000_000 // 900 * 900
    assert solo.pace(q + 10) == 5 and solo.pace(q + 400) == solo.TICK
    et, _ = sp.times(date(2026, 12, 26))
    assert solo.pace(solo.late_ts(date(2026, 12, 26)) + 2) == 3 and sp.pace(et + 72000 + 2) == sp.TICK and sp.LATE == 0
    assert sp.pace(et + 300) == 5 and sp.pace(et + 900) == sp.TICK and sp.pace(et - 86400) == sp.TICK


def test_testnet_needs_a_key(env, monkeypatch):
    import delta_broker
    monkeypatch.setattr(delta_broker, "keys", lambda m: None)
    with pytest.raises(ValueError, match="No practice"):
        run(ob.demo_strat("solo", True, "me"))


# ---------------------------------------------------------------- real money
USER = {"totp_enabled": True}


def unlock(base, monkeypatch, n=10, strats=None):
    import delta_broker
    monkeypatch.setattr(delta_broker, "keys", lambda m: ("k", "s"))

    async def go():
        await base[ob.STATE].update_one({"_id": "live"}, {"$set": {"test": {"ok": True}, "test_at": time.time(), "keep_free": 1000.0, "strats": strats if strats is not None else {"solo": True}}}, upsert=True)
    run(go())

    async def none():
        return []

    async def perfect(strat):
        return n
    monkeypatch.setattr(ob, "others_live", none)
    monkeypatch.setattr(ob, "practice_run", perfect)


def test_real_money_is_off_and_locked_by_default(env, monkeypatch):
    base, ex = env
    ex.avail = 9000.0
    assert run(ob.live_state())["on"] is False
    with pytest.raises(ValueError, match="Still locked"):
        run(ob.live_on(USER, "LIVE", True, "me"))
    run(base[solo.COLL].insert_one(paper()))
    run(ob.step(TE + 70))
    assert only(base, f"solo:{DAY}-night:LIVE") is None                             # nothing real happens while it is off
    unlock(base, monkeypatch, n=9)
    for args, why in (((USER, "LIVE", True), "practice done"), ((USER, "live", True), "Type LIVE")):
        with pytest.raises(ValueError, match=why):
            run(ob.live_on(*args, "me"))
    unlock(base, monkeypatch)
    for args, why in ((({}, "LIVE", True), "Two-factor"), ((USER, "LIVE", False), "code is not right")):
        with pytest.raises(ValueError, match=why):
            run(ob.live_on(*args, "me"))
    assert run(ob.live_state())["on"] is False
    run(ob.live_on(USER, "LIVE", True, "me"))
    assert run(ob.live_state())["on"] is True


def test_only_one_place_turns_it_on():
    src = inspect.getsource(ob)
    assert src.count('"on": True') == 1 and '"on": True' in inspect.getsource(ob.live_on) and '"on": False' in inspect.getsource(ob.live_off)
    assert "live" not in ob.DEFAULTS and "(CHECK, TESTNET)" in inspect.getsource(ob.rehearse)


def _live(base, ex, monkeypatch, **lim):
    unlock(base, monkeypatch)
    ex.avail = 9015.0
    if lim:
        run(ob.live_limits(lim, "me"))
    run(ob.live_on(USER, "LIVE", True, "me"))
    run(ob.save_settings({"check": False}, "me"))
    run(base[solo.COLL].insert_one(paper()))
    run(ob.step(TE + 70))
    return only(base, f"solo:{DAY}-night:LIVE")


def test_a_real_trade_has_the_owners_size_and_the_rules_shape(env, monkeypatch):
    base, ex = env
    t = _live(base, ex, monkeypatch)
    assert t["status"] == "OPEN" and [(x["side"], x["sym"], x["filled"]) for x in t["legs"]] == [("BUY", "PW", 50), ("BUY", "CW", 64), ("SELL", "P1", 64), ("SELL", "C1", 64)]     # $500 of $4,000


def test_it_never_uses_the_money_kept_for_other_trades(env, monkeypatch):
    base, ex = env
    t = _live(base, ex, monkeypatch, keep_free=8800.0)
    assert t["status"] == "SKIPPED" and "kept for your other trades" in t["why"] and ex.orders == []


def test_the_loss_limit_closes_and_turns_it_off(env, monkeypatch):
    base, ex = env
    _live(base, ex, monkeypatch)
    Fake.books = {"P1": 2000.0, "C1": 1.5, "PW": 60.0, "CW": 1.0}
    run(ob.step(TE + 200))
    run(base[ob.COLL].update_many({}, {"$set": {"recon_ts": 0}}))
    run(ob.step(TE + 240))
    t = only(base, f"solo:{DAY}-night:LIVE")
    assert t["status"] == "CLOSED" and "Loss limit $100" in t["exit"] and run(ob.live_state())["on"] is False and not any(v < 0 for v in ex.pos.values())


def test_any_failed_real_entry_turns_it_off(env, monkeypatch):
    base, ex = env
    ex.fail["C1"] = "refuse"
    t = _live(base, ex, monkeypatch)
    assert t["status"] == "FAILED" and not any(ex.pos.values()) and run(ob.live_state())["on"] is False


def test_switched_off_the_open_trade_still_follows_the_rule(env, monkeypatch):
    base, ex = env
    _live(base, ex, monkeypatch)
    run(ob.live_off("me"))
    run(base[solo.COLL].replace_one({"_id": f"{DAY}-night"}, paper("closed", exit="Take 80%", exit_ts=TE + 5000, net=60.0)))
    run(ob.step(TE + 5040))
    assert only(base, f"solo:{DAY}-night:LIVE")["status"] == "CLOSED" and not any(ex.pos.values())


def test_the_owners_own_trade_on_the_same_option_is_never_closed(env, monkeypatch):
    base, ex = env
    _live(base, ex, monkeypatch)
    ex.pos["P1"] -= 2190                                                            # his 5:10 pm straddle landed on the same strike
    assert run(ob.close_all("me", ob.LIVE)) == []
    assert ex.pos["P1"] == -2190 and ex.pos["C1"] == 0


def test_the_real_broker_reads_the_switch_before_every_opening_order(env):
    b = ob.LiveBroker()
    with pytest.raises(ob.LiveOff):
        run(b.place({"symbol": "P1", "product_id": 1}, "sell", 1, 1.0))


FLY = {"_id": "2026-12-26", "expiry": "2026-12-26", "status": "open", "spot": 47000.0, "lots": 48, "settings": {"leverage": 10.0, "capital": 1000.0}, "rule": {"fills": [500.0, 480.0, 40.0, 30.0]},
       "legs": [[-1, "SP", 47000.0, "P", None, None], [-1, "SC", 47000.0, "C", None, None], [1, "BP", 44600.0, "P", None, None], [1, "BC", 49400.0, "C", None, None]]}


@pytest.mark.parametrize("strats", [{"solo": True}, {"fly": True}, {"solo": True, "fly": True}])
def test_only_the_strategies_switched_on_use_real_money(env, monkeypatch, strats):
    base, ex = env
    unlock(base, monkeypatch, strats=strats)
    ex.avail = 9000.0
    run(ob.live_on(USER, "LIVE", True, "me"))
    run(base[solo.COLL].insert_one(paper()))
    run(ob.step(TE + 70))
    run(base[sp.COLL].insert_one(dict(FLY)))
    run(ob.step(sp.times(date(2026, 12, 26))[0] + 330))
    real = {t["strat"]: t for t in run(base[ob.COLL].find({"mode": "LIVE"}).to_list(9))}
    assert set(real) == set(strats)
    if "fly" in strats:
        assert [(x["side"], x["filled"]) for x in real["fly"]["legs"]] == [("BUY", 24), ("BUY", 24), ("SELL", 24), ("SELL", 24)]           # $500 of the paper $1,000


def test_a_strategy_needs_its_own_practice_and_off_is_always_allowed(env, monkeypatch):
    base, ex = env
    unlock(base, monkeypatch, n=3, strats={})
    with pytest.raises(ValueError, match="Still locked"):
        run(ob.live_on(USER, "LIVE", True, "me"))
    with pytest.raises(ValueError, match="3 of 10"):
        run(ob.live_strat("solo", True, "me"))
    run(ob.live_strat("fly", True, "me"))
    run(ob.live_on(USER, "LIVE", True, "me"))
    with pytest.raises(ValueError, match="Turn real money off"):
        run(ob.live_strat("solo", True, "me"))
    run(ob.live_strat("fly", False, "me"))
    assert run(ob.live_state())["on"] is False                                       # nothing left switched on: the main switch goes off too


def test_limits_cannot_change_while_it_is_on(env, monkeypatch):
    base, ex = env
    unlock(base, monkeypatch)
    with pytest.raises(ValueError):
        run(ob.live_limits({"capital": 50}, "me"))
    run(ob.live_on(USER, "LIVE", True, "me"))
    with pytest.raises(ValueError, match="Turn real money off"):
        run(ob.live_limits({"capital": 1000}, "me"))


def test_one_fault_starts_the_practice_count_again(env, monkeypatch):
    base, ex = env
    for i, st in enumerate(["CLOSED", "CLOSED", "FAILED", "CLOSED"]):
        run(base[ob.COLL].insert_one({"_id": str(i), "mode": "TESTNET", "strat": "solo", "paper_id": "x", "status": st, "entry_ts": 1000 - i, "legs": []}))
    monkeypatch.setattr(ob, "verify", lambda *a: [{"ok": True}])
    assert run(ob.practice_run("solo")) == 2
    monkeypatch.setattr(ob, "verify", lambda *a: [{"ok": True}, {"ok": False}])
    assert run(ob.practice_run("solo")) == 0


def test_practice_trades_use_the_practice_capital(env, monkeypatch):
    base, ex = env
    import delta_broker
    monkeypatch.setattr(delta_broker, "keys", lambda m: ("k", "s"))
    ex.avail = 5000.0
    run(ob.demo_strat("solo", True, "me")); run(ob.save_settings({"check": False}, "me"))
    assert run(ob.settings())["practice_capital"] == 130.0
    run(base[solo.COLL].insert_one(paper()))
    run(ob.step(TE + 70))
    t = only(base, f"solo:{DAY}-night:TESTNET")
    assert t["status"] == "OPEN" and [x["filled"] for x in t["legs"]] == [13, 16, 16, 16] and "$130" in t["cut"]["why"]      # 130 / 4,000 of 400 and 512 lots
    for bad in (50, 20000):
        with pytest.raises(ValueError):
            run(ob.save_settings({"practice_capital": bad}, "me"))


def test_each_strategy_has_its_own_demo_switch(env, monkeypatch):
    base, ex = env
    import delta_broker
    monkeypatch.setattr(delta_broker, "keys", lambda m: ("k", "s"))
    ex.avail = 5000.0
    run(ob.demo_strat("fly", True, "me")); run(ob.save_settings({"check": False}, "me"))
    run(base[solo.COLL].insert_one(paper())); run(ob.step(TE + 70))
    assert run(base[ob.COLL].count_documents({})) == 0                                 # the plan is off on the demo
    run(base[sp.COLL].insert_one(dict(FLY))); run(ob.step(sp.times(date(2026, 12, 26))[0] + 330))
    assert [(t["strat"], t["mode"], t["status"]) for t in run(base[ob.COLL].find({}).to_list(9))] == [("fly", "TESTNET", "OPEN")]
    run(ob.close_all("me"))
    assert run(ob.settings())["demo"] == {"solo": False, "picks": False, "fly": False}


def test_a_strike_the_demo_does_not_have_gets_a_marked_stand_in(env, monkeypatch):
    base, ex = env
    import delta_broker
    monkeypatch.setattr(delta_broker, "keys", lambda m: ("k", "s"))
    ex.avail, ex.menu = 5000.0, {"P1": ("P", 45000.0), "C1": ("C", 48600.0), "PW": ("P", 44000.0), "C2": ("C", 48800.0), "C0": ("C", 47000.0)}      # no 51,000 call
    run(ob.demo_strat("solo", True, "me"))
    run(base[solo.COLL].insert_one(paper())); run(ob.step(TE + 70))
    t = only(base, f"solo:{DAY}-night:TESTNET")
    w = next(x for x in t["legs"] if x["side"] == "BUY" and x["type"] == "C")
    assert t["status"] == "OPEN" and (w["sym"], w["k"], w["instead_of"]) == ("C2", 48800.0, 51000.0)
    c = {x["name"]: x["ok"] for x in ob.verify(t, paper())}
    assert c["Strikes are the rule's"] is True and c["Stand-in strikes"] is None
    assert only(base)["legs"][1]["sym"] == "CW"                                        # the real order book check keeps the rule's own strike
    ex.menu = {"P1": ("P", 45000.0), "PW": ("P", 44000.0)}                             # no calls at all: no trade, nothing sent
    t2 = {**t, "legs": [dict(x) for x in ob.plan_of("solo", paper())["legs"]]}
    with pytest.raises(RuntimeError, match="does not have"):
        run(ob.stand_in(t2, ex))


def test_a_sold_option_on_the_demos_last_strike_makes_room_for_its_insurance():
    """23 Dec 2026: the rule sold the 48,800 call, the highest strike the demo exchange lists, so there was nothing to insure it with."""
    class B:
        async def listed(self, expiry):
            return {**{f"P{k}": ("P", float(k)) for k in range(42000, 49000, 200)}, **{f"C{k}": ("C", float(k)) for k in range(42000, 49000, 200)}}
    L = lambda side, ty, k: {"side": side, "type": ty, "k": float(k), "sym": f"{ty}{k}"}
    t = {"expiry": "2026-12-24", "spot": 46850.0, "legs": [L("BUY", "P", 42800), L("BUY", "C", 51200), L("SELL", "P", 45000), L("SELL", "C", 48800)]}
    run(ob.stand_in(t, B()))
    assert [(x["side"], x["sym"], x.get("instead_of")) for x in t["legs"]] == [("BUY", "P42800", None), ("BUY", "C48800", 51200.0), ("SELL", "P45000", None), ("SELL", "C48600", 48800.0)]
    t["legs"] = [L("BUY", "C", 51600), L("SELL", "C", 49200)]                          # more than 1% away: still no trade
    with pytest.raises(RuntimeError, match="does not have"):
        run(ob.stand_in(t, B()))


def test_a_trade_the_demo_exchange_cannot_offer_neither_adds_to_the_count_nor_resets_it(env, monkeypatch):
    base, ex = env
    import delta_broker
    monkeypatch.setattr(delta_broker, "keys", lambda m: ("k", "s"))
    ex.avail, ex.menu = 5000.0, {"P1": ("P", 45000.0), "PW": ("P", 44000.0)}          # no calls at all
    run(ob.demo_strat("solo", True, "me")); run(ob.save_settings({"check": False}, "me"))
    run(base[solo.COLL].insert_one(paper())); run(ob.step(TE + 70))
    t = only(base, f"solo:{DAY}-night:TESTNET")
    assert t["status"] == "SKIPPED" and t["no_strike"] and not any(x.get("filled") for x in t["legs"])
    good = {"mode": "TESTNET", "strat": "solo", "status": "CLOSED", "paper_id": "x", "legs": []}
    monkeypatch.setattr(ob, "verify", lambda t, p, o=(): [{"name": "a", "ok": True}])
    run(base[ob.COLL].insert_one({**good, "_id": "g1", "entry_ts": TE - 86400}))
    assert run(ob.practice_run("solo")) == 1                                           # kept, and not 2
    run(base[ob.COLL].insert_one({**good, "_id": "f1", "entry_ts": TE + 86400, "status": "FAILED"}))
    assert run(ob.practice_run("solo")) == 0                                           # a real fault still starts it again


# ---------------------------------------------------------------- Option Picks (owner, 31 Dec 2026)
PDAY = "2026-12-24"
PT = cb.times(date(2026, 12, 24))


def picks_doc(stage="sold", **kw):
    """Closing Bell's record: the call of 17:01, the protection of 17:02, and with stage "sold" or "kept" the second look of 17:03."""
    o = lambda s, k, bid, ask, mark: {"sym": s, "k": k, "bid": bid, "ask": ask, "mark": mark}
    d = {"_id": PDAY, "day": PDAY, "status": "signal", "signal": {"action": "TRADE", "lots": 400, "price": 47010.0, "capital": 8000.0, "leverage": 25.0, "delta_leverage": 30, "put": o("SP", 47000.0, 109.0, 111.0, 110.0), "call": o("SC", 47000.0, 97.0, 99.0, 98.0)},
         "wings": {"put": o("BP", 46400.0, 11.0, 13.0, 12.0), "call": o("BC", 47800.0, 8.0, 10.0, 9.0), "price": 47010.0}}
    if stage == "sold":
        d.update(status="open", rule={"action": "TRADE"}, sold={"price": 47020.0, "put": o("SP", 47000.0, 109.0, 111.0, 110.0), "call": o("SC", 47000.0, 97.0, 99.0, 98.0)})
    if stage == "kept":
        d.update(status="kept", why2="The put is too cheap", rule={"action": "SKIP"})
    return {**d, **kw}


@pytest.fixture()
def picks(env, monkeypatch):
    base, ex = env
    Fake.books = {"SP": 110.0, "SC": 98.0, "BP": 12.0, "BC": 9.0, "SP2": 90.0, "SC2": 120.0}

    async def strikes(expiry):
        return {"P": [46200.0, 46400.0, 46800.0, 47000.0, 47200.0], "C": [46800.0, 47000.0, 47200.0, 47800.0, 48000.0]}
    monkeypatch.setattr(ob, "listed", strikes)
    return base, ex, f"picks:{PDAY}:CHECK"


def test_option_picks_buys_first_and_sells_only_after_the_second_look(picks):
    base, ex, tid = picks
    run(base[cb.COLL].insert_one(picks_doc()))
    run(ob.step(PT["buy"] + 1))
    t = only(base, tid)
    assert t["status"] == "OPEN" and [(s, y, n) for s, y, n, *_ in ex.orders] == [("buy", "BP", 400), ("buy", "BC", 400), ("sell", "SP", 400), ("sell", "SC", 400)]
    assert t["lev"] == 30 and t["hold"] and t["sell_ts"] - t["entry_ts"] == 60 and t["paper_capital"] == 8000.0
    ch = {c["name"]: c["ok"] for c in ob.verify(t, run(ob.paper_of(t)))}
    assert ch["TRADE was right at 17:01"] and ch["Second look at 17:03 passed"] and ch["Strikes are the rule's"] and ch["Every leg filled"] and ch["Insurance bought before selling"] and ch["One trade at a time"]
    n = len(ex.orders)
    run(ob.step(PT["sell"] + 40)); assert len(ex.orders) == n and only(base, tid)["status"] == "OPEN"
    ex.settle_px = 47100.0
    run(base[cb.COLL].update_one({"_id": PDAY}, {"$set": {"settle": 47100.0, "status": "closed", "net": 60.0}}))
    run(ob.step(PT["settle"] + 60))
    t = only(base, tid)
    assert t["status"] == "CLOSED" and t["exit"] == "Settled 17:30" and abs(t["gross"] - ((109 + 97 - 13 - 10 - 100) * .4)) < 0.01 and len(ex.orders) == n                                    # nothing is bought back
    assert {c["name"]: c["ok"] for c in ob.verify(t, run(ob.paper_of(t)))}["Closed for the rule's reason"]


def test_option_picks_sells_nothing_when_the_second_look_fails_or_never_comes(picks, monkeypatch):
    base, ex, tid = picks
    import delta_broker
    monkeypatch.setattr(delta_broker, "keys", lambda m: ("k", "s"))
    ex.menu = {"SP": ("P", 47000.0), "SC": ("C", 47000.0), "BP": ("P", 46400.0), "BC": ("C", 47800.0)}
    run(ob.demo_strat("picks", True, "me")); run(ob.save_settings({"check": False}, "me"))
    tid = f"picks:{PDAY}:TESTNET"
    for doc in (picks_doc("kept"), picks_doc("signal")):                                          # "signal": Closing Bell went silent after 17:02
        run(base[cb.COLL].delete_many({})); run(base[ob.COLL].delete_many({})); ex.orders.clear(); ex.pos.clear(); ob._BROKERS.pop("x", None)
        monkeypatch.setattr(ob, "broker_for", lambda t: ex)
        run(base[cb.COLL].insert_one(doc)); run(ob.step(PT["buy"] + 1))
        t = only(base, tid)
        assert [o[0] for o in ex.orders] == ["buy", "buy"] and t["status"] == "OPEN" and t["kept"] and len(t["legs"]) == 2 and "Nothing sold" in t["why"]
        ex.settle_px = 47100.0
        run(base[cb.COLL].update_one({"_id": PDAY}, {"$set": {"settle": 47100.0}})); run(ob.step(PT["settle"] + 60)); ex.settle_px = None
        t = only(base, tid)
        assert t["status"] == "CLOSED" and t["net"] < 0 and {c["name"]: c["ok"] for c in ob.verify(t, run(ob.paper_of(t)))}["Nothing sold after the second look"]
        assert run(ob.practice_run("picks")) == 0                                                  # done right, but no sale was proved


def test_option_picks_follows_the_strike_of_the_second_look(picks):
    base, ex, tid = picks
    d = picks_doc()
    d["sold"] = {"price": 47130.0, "put": {"sym": "SP2", "k": 47200.0, "bid": 89.0, "mark": 90.0}, "call": {"sym": "SC2", "k": 47200.0, "bid": 119.0, "mark": 120.0}}
    d["signal"]["price"] = d["wings"]["price"] = 47010.0
    run(base[cb.COLL].insert_one(d)); run(ob.step(PT["buy"] + 1))
    t = only(base, tid)
    assert [(o[0], o[1]) for o in ex.orders] == [("buy", "BP"), ("buy", "BC"), ("sell", "SP2"), ("sell", "SC2")] and t["spot"] == 47130.0 and t["spot_buy"] == 47010.0
    assert {c["name"]: c["ok"] for c in ob.verify(t, run(ob.paper_of(t)))}["Strikes are the rule's"]


@pytest.mark.parametrize("sym", ["SC", "BC"])
def test_option_picks_is_never_left_half_open(picks, sym):
    base, ex, tid = picks
    ex.fail[sym] = "none"
    run(base[cb.COLL].insert_one(picks_doc())); run(ob.step(PT["buy"] + 1)); ex.fail.clear()
    for k in range(3):
        run(ob.step(PT["buy"] + 5 + k))
    t = only(base, tid)
    assert t["status"] == "FAILED" and not any(ex.pos.values())
    if sym == "BC":
        assert not [o for o in ex.orders if o[0] == "sell" and not o[4]]


def test_option_picks_skip_days_and_late_starts_send_nothing(picks):
    base, ex, tid = picks
    skip = {"_id": PDAY, "day": PDAY, "status": "skipped", "signal": {"action": "SKIP", "lots": 0}, "rule": {"action": "SKIP"}}
    run(base[cb.COLL].insert_one(skip)); run(ob.step(PT["buy"] + 1))
    assert ex.orders == [] and run(base[ob.COLL].count_documents({})) == 0 and ob.plan_of("picks", skip) is None
    run(base[cb.COLL].replace_one({"_id": PDAY}, picks_doc())); run(ob.step(PT["sell"] + 60))
    assert ex.orders == [] and only(base, tid)["status"] == "MISSED"


def test_option_picks_needs_ten_and_is_locked_for_real_money(env):
    assert ob.PRACTICE["picks"] == 10 and ob.STRATS["picks"] == "Option Picks" and not run(ob.live_state())["strats"]["picks"]
    with pytest.raises(ValueError, match="0 of 10"):
        run(ob.live_strat("picks", True, "me"))
    assert ob.pace(PT["buy"] + 1) == 0.5 and ob.pace(PT["buy"] - 600) == ob.PACE


def test_the_second_look_at_the_saturday_fly():
    """Owner, 1 Jan 2027: the bot works the two checks out again from what the practice bot stored, in another way (the short formula)."""
    import optbot as ob
    from datetime import datetime
    et = datetime(2027, 1, 8, 21, 30, tzinfo=ob.sp.IST).timestamp()
    legs = [{"side": s, "type": t, "k": k, "lots": 10, "filled": 10} for s, t, k in (("BUY", "P", 46600.0), ("BUY", "C", 51400.0), ("SELL", "P", 49000.0), ("SELL", "C", 49000.0))]
    t = {"_id": "x", "strat": "fly", "kind": "fly", "mode": "CHECK", "status": "OPEN", "entry_ts": et, "spot": 49000.0, "expiry": "2027-01-09", "legs": legs}
    p = {"version": ob.sp.VERSION, "rv30": 0.45, "dvol": 50.0, "prem": {"put": 420.0, "call": 400.0, "spot": 49000.0, "hours": 19.9}}
    look = lambda q: next((c for c in ob.verify(t, q) if c["name"] == "Safety rules kept"), None)
    assert look(p)["ok"] is True and "88%" in look(p)["detail"]
    assert look({**p, "dvol": 70.0})["ok"] is False and look({**p, "rv30": 0.56})["ok"] is False and look({**p, "prem": None})["ok"] is False
    assert look({**p, "version": None}) is None                                                       # a trade from before the change is not judged by it
