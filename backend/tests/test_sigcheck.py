"""Signal check (owner, 29 Dec 2026): compulsory for every option strategy, now and in future. Pinned here: the arithmetic on the owner's three example days, the moments it is
taken, that every option strategy has it and shows it, and that it can neither change a rule nor place an order."""
import asyncio
import os
import re
import sys
import time

import pytest

pytest.importorskip("mongomock_motor")
from mongomock_motor import AsyncMongoMockClient  # noqa: E402

import board  # noqa: E402
import closing as cb  # noqa: E402
import sigcheck as sc  # noqa: E402

run = lambda c: asyncio.new_event_loop().run_until_complete(c)
HERE = os.path.dirname(os.path.abspath(__file__))
PAGES = os.path.join(HERE, "..", "..", "frontend", "src", "pages")
SHOWN = {"picks": "OptionPicks.jsx", "solo": "SoloPlan.jsx", "fly": "SaturdaySL2x.jsx", "closing": "ClosingBell.jsx"}


def legs(put, call, marks, k=44000.0, kc=None):
    f = marks / (put + call)
    return [{"type": "P", "k": k, "bid": put, "mark": put * f}, {"type": "C", "k": kc or k, "bid": call, "mark": call * f}]


def test_the_three_example_days():
    """The days of "top 3 easy examples": 16 Dec trade, 5 Dec trade, 28 Dec skip."""
    v = lambda c, k: next(i for i in c["items"] if i["key"] == k)
    a, b, c = sc.check(legs(73.5, 54.8, 132.5), 43958.5), sc.check(legs(63.7, 147.8, 232.8), 44088.5), sc.check(legs(50.9, 17.8, 86.5), 48355.5)
    assert [round(v(x, "share")["value"], 2) for x in (a, b, c)] == [0.97, 0.91, 0.79]
    assert [round(v(x, "balance")["value"], 2) for x in (a, b, c)] == [0.43, 0.30, 0.26]
    assert [round(x["ratio"], 4) for x in (a, b, c)] == [0.0029, 0.0048, 0.0014]
    assert [x["ok"] for x in (a, b, c)] == [True, True, False] and c["passed"] == 2 and not v(c, "share")["ok"]
    assert [sc.own("closing", x)["action"] for x in (a, b, c)] == ["TRADE", "TRADE", "SKIP"]


def test_the_limits_are_closing_bells_own():
    assert (sc.PUT_MIN, sc.SHARE_MIN, sc.BALANCE_MIN) == (cb.PUT_MIN, cb.SHARE_MIN, cb.BALANCE_MIN)
    for put, call, marks in ((10, 80, 100), (9.9, 80, 90), (45, 45, 105.8), (45, 45, 105.9), (50, 7, 60)):
        c = sc.check(legs(put, call, marks), 50000)
        mine = [i["ok"] for i in c["items"]]
        l = c["legs"]
        assert mine == [x["ok"] for x in cb.decide(l[0]["bid"], l[1]["bid"], l[0]["mark"], l[1]["mark"], 50000)["checks"]]


def test_other_kinds_of_trades():
    one = sc.check([{"type": "P", "k": 48000.0, "bid": 300.0, "mark": 310.0}], 48500)                       # Day Put: one option sold, so nothing to balance
    assert [i["key"] for i in one["items"]] == ["put", "share"] and one["ok"]
    wide = sc.check(legs(60, 80, 145, 46000.0, 50000.0), 48000)
    assert next(i for i in wide["items"] if i["key"] == "balance")["q"] == "Are both sides about equal?"
    none = sc.check([{"type": "P", "k": 48000.0, "bid": None, "mark": 30.0}, {"type": "C", "k": 48000.0, "bid": None, "mark": 30.0}], 48500)
    assert none["passed"] == 0                                                                              # no buyers at all: every check fails, no crash
    assert sc.check([], 48000) is None and sc.check([{"type": "P", "k": 1.0, "bid": 5, "mark": None}], 48000) is None and sc.check(legs(5, 5, 10), None) is None


def test_two_minutes_before_and_at_the_entry():
    T = 1_800_000_000
    assert sc.BEFORE == 120
    assert [sc.due(T, T + x, {}) for x in (-121, -120, -61, -60, -1, 0, 59, 60)] == [None, "before", "before", None, None, "entry", "entry", None]
    assert sc.due(T, T - 100, {"before": 1}) is None and sc.due(T, T + 5, {"entry": 1}) is None
    for t in range(T - 1500, T + 100, 3):                                                                   # the loop never sleeps past one of the two moments
        for m in (T - 120, T):
            assert not (t < m and t + sc.pace(t, [T]) > m + 1)


def test_every_option_strategy_has_the_check_and_shows_it():
    """Compulsory: a new option strategy goes on the Strategy Board or into OTHERS, and its page shows the card."""
    keys = {sc.key_of(n) for n in sc.names()}
    assert set(board.LINK) <= set(sc.names()) and cb.NAME in sc.names()
    assert keys == set(SHOWN), "a new option strategy: add <SignalCheck s=...> to its page and the page to SHOWN"
    for key, page in SHOWN.items():
        assert f'<SignalCheck s="{key}"' in open(os.path.join(PAGES, page)).read(), page
    for f in os.listdir(PAGES):                                                                             # and any page that shows an option trade shows its check
        if f.endswith(".jsx"):
            t = open(os.path.join(PAGES, f)).read()
            assert set(re.findall(r'<TradeNow s="(\w+)"', t)) <= set(re.findall(r'<SignalCheck s="(\w+)"', t)), f
    import optbot
    assert "SignalCheckList" in open(os.path.join(PAGES, "StrategyBoardPage.jsx")).read() and optbot


def test_it_cannot_trade_or_change_a_rule():
    src = open(os.path.join(HERE, "..", "sigcheck.py")).read()
    assert not re.search(r"import (delta_broker|broker_keys|optbot|autotrade|real_account)|place_order|/v2/orders|save_settings", src)
    assert re.findall(r"db\[(\w+)\]", src) and set(re.findall(r"db\[(\w+)\]", src)) == {"COLL"}
    for mod in ("optpicks", "solo", "satpaper", "optbot", "mtplan"):                                        # no strategy reads the check
        assert "sigcheck" not in open(os.path.join(HERE, "..", mod + ".py")).read(), mod
    assert "sigcheck" not in open(os.path.join(HERE, "..", "closing.py")).read()


def _world(monkeypatch, T, share=0.95):
    d = AsyncMongoMockClient()["t"]
    monkeypatch.setattr(sc, "db", d)
    monkeypatch.setitem(sys.modules, "board", board)          # other tests load the modules again
    sc._NEXT.clear(); sc._CHAIN.clear(); sc._READ["at"] = 0.0
    box, sent = {"share": share, "reads": 0}, []

    async def fake_board():
        box["reads"] += 1
        row = lambda name, ts: {"name": name, "ts": ts, "state": "run", "expiry": "2026-12-29", "title": "Sell the put and the call", "figures": {"lines": [{"side": "SELL", "type": "PUT", "strike": 48000.0}, {"side": "SELL", "type": "CALL", "strike": 48000.0}, {"side": "BUY", "type": "PUT", "strike": 46000.0}]}}
        now = box["now"]
        return {"coming": [row("Option Picks", T if now < T else T + 86400), {"name": "One Trade Plan", "ts": T + 900, "state": "market"}]}

    async def chain(day):
        return {"a": {"type": "P", "k": 48000.0, "bid": 40.0, "mark": 40 / box["share"], "spot": 48010.0}, "b": {"type": "C", "k": 48000.0, "bid": 42.0, "mark": 42 / box["share"], "spot": 48010.0}}

    async def closing_row(now):
        return {"key": "closing", "name": "Closing Bell", "to": "/closing-bell", "ts": T + 7200, "expiry": "2026-12-29", "title": "x", "atm": True, "enabled": True}

    async def tell(x, c, o):
        sent.append(sc.message(x, c, o))
    monkeypatch.setattr(board, "board", fake_board)
    async def look(day, cfg):                                 # Option Picks and Closing Bell: the signal's own look at the order book
        c = await chain(day)
        o = lambda x: {"k": x["k"], "bid": x["bid"], "ask": x["mark"], "mark": x["mark"]}
        return {**cb.decide(c["a"]["bid"], c["b"]["bid"], c["a"]["mark"], c["b"]["mark"], 48010.0), "price": 48010.0, "put": o(c["a"]), "call": o(c["b"])}

    async def cfg():
        return {"enabled": True, "capital": 4000.0, "leverage": 25.0}
    monkeypatch.setitem(sys.modules, "closing", cb)
    monkeypatch.setattr(cb, "_look", look); monkeypatch.setattr(cb, "settings", cfg)
    monkeypatch.setattr(sc, "_chain", chain)
    monkeypatch.setattr(sc, "_closing_row", closing_row)
    monkeypatch.setattr(sc, "_tell", tell)
    return d, box, sent


def test_a_whole_signal(monkeypatch):
    T = int(time.time()) + 5000
    d, box, sent = _world(monkeypatch, T)

    async def go():
        async def at(t):
            box["now"] = t
            await sc.step(t)
        for t in (T - 1500, T - 1400, T - 1300):                                                            # far from an entry the board is not read again and again
            await at(t)
        assert box["reads"] == 1
        await at(T - 119)
        box["share"] = 0.8
        await at(T - 100); await at(T + 1); await at(T + 20)
        docs = [x async for x in d[sc.COLL].find({})]
        assert len(docs) == 1 and docs[0]["key"] == "picks" and docs[0]["ts"] == T
        assert docs[0]["before"]["ok"] and not docs[0]["entry"]["ok"]                                       # both looks are kept as they were
        await asyncio.sleep(0)
        assert len(sent) == 1 and sent[0][0] == "Option Picks: TRADE in 2 minutes"
        assert ("Buyers pay", "95% (pass, needs 85% or more)".replace(" or more", "")) in sent[0][1]
        box["now"] = T + 100
        c = await sc.card("picks", T + 100)
        assert c["recent"]["ts"] == T and c["entry_ts"] == T + 86400 and len(c["history"]) == 1
        assert "the rule itself" in c["means"]
        s = await sc.card("solo", T + 100)
        assert s["entry_ts"] is None and s["idle_ts"] == T + 900 and s["live"] is None
        with pytest.raises(KeyError):
            await sc.card("nothing", T + 100)
    run(go())


def test_the_checks_are_a_rule_only_where_they_are_the_rule():
    """Option Picks and Closing Bell skip when a check fails: it is their rule. For every other strategy the check is information, and nothing says skip."""
    assert "rule itself" in sc.MEANS["picks"] and sc.MEANS["picks"] == sc.MEANS["closing"] and "SKIP" not in sc.MEANS_ELSE and "own rule, not this check" in sc.MEANS_ELSE
    c = sc.check(legs(50, 50, 200), 48000)
    assert not c["ok"] and sc.own("solo", c)["action"] == "TRADE" and sc.own("fly", c)["action"] == "TRADE"
    for k in ("picks", "closing"):
        assert sc.own(k, c) == {"action": "SKIP", "why": "Buyers pay too little for these options"}
        assert sc.own(k, sc.check(legs(50, 50, 105), 48000))["action"] == "TRADE"
        assert sc.own(k, c, {"action": "SKIP", "why": "The Saturday Fly still uses the money until 17:04"})["why"].startswith("The Saturday Fly")      # the signal's own words win


def test_a_volatile_friday_says_skip_once(monkeypatch):
    import types
    sent = []

    async def vol():
        return box

    async def cfg():
        return {"enabled": True}

    async def on(k):
        return True

    async def send(key, kind, subject, lines, link):
        sent.append((key, subject))
    box = {"rv30": 0.61, "line": 0.552, "share": 0.0}
    monkeypatch.setitem(sys.modules, "satpaper", types.SimpleNamespace(vol_now=vol, settings=cfg))
    monkeypatch.setitem(sys.modules, "myalerts", types.SimpleNamespace(on=on, send=send))
    ts = lambda d, h, m: __import__("datetime").datetime(2027, 1, d, h, m, tzinfo=sc.IST).timestamp()
    for t in (ts(1, 21, 27), ts(1, 21, 30), ts(2, 21, 28)):                                                  # another minute, another day: nothing
        assert run(sc.fly_skip(t)) is None
    run(sc.fly_skip(ts(1, 21, 28)))
    assert sent == [("sigcheck-flyskip-2027-01-01", "Saturday Fly: SKIP this week")]
    box["share"] = 1.0
    assert run(sc.fly_skip(ts(1, 21, 28))) is None and len(sent) == 1


def test_plan_skip_is_said_two_minutes_before(monkeypatch):
    import types
    import solo
    import tradecall
    sent, box = [], {"action": "SKIP", "reason": "wild"}
    ts = lambda h, m, s=0: __import__("datetime").datetime(2027, 1, 2, h, m, s, tzinfo=sc.IST).timestamp()
    entry = ts(23, 30)

    async def cfg():
        return {"enabled": box.get("enabled", True)}

    async def calls(now_ts):
        return {"solo": {"name": "One Trade Plan", "to": "/solo-plan", "ts": entry, "clock": "23:30", "why": "BTC is wild", **box}}

    async def on(k):
        return True

    async def send(key, source, subject, lines, link):
        sent.append((key, subject, dict(lines)["Why"]))
    monkeypatch.setattr(solo, "settings", cfg); monkeypatch.setattr(tradecall, "board_calls", calls)
    monkeypatch.setattr(solo, "next_check", lambda now: {"ts": entry})
    monkeypatch.setitem(sys.modules, "myalerts", types.SimpleNamespace(on=on, send=send))
    monkeypatch.setattr(sc, "_SKIPPED", set())
    assert run(sc.plan_skip(ts(23, 27, 50))) is None                                                       # too early
    for k, v in (("reason", "market"), ("action", "TRADE"), ("action", None), ("enabled", False)):           # no trade in this market, a trade, no price yet, paused: not a skip
        old = dict(box); box[k] = v
        assert run(sc.plan_skip(ts(23, 28, 1))) is None and not sent
        box.clear(); box.update(old)
    run(sc.plan_skip(ts(23, 28, 1))); run(sc.plan_skip(ts(23, 29)))
    assert sent == [(f"sigcheck-soloskip-{entry}", "One Trade Plan: SKIP in 2 minutes", "BTC is wild")]      # once
    run(sc._tell({"key": "solo", "ts": entry}, None, None))
    assert len(sent) == 1                                                                                    # and never TRADE beside it


def test_a_call_says_which_rule_skipped_it():
    import tradecall
    row = {"name": "One Trade Plan", "to": "/solo-plan", "ts": 1000.0, "state": "no", "reason": "cheap", "why": "w", "title": "t", "trade": None}
    assert tradecall.from_row("solo", row, 950.0)["reason"] == "cheap"
    c = tradecall.from_row("solo", {**row, "state": "run", "reason": "trade", "trade": "Night Strangle"}, 950.0, seat_open=True)
    assert c["action"] == "SKIP" and c["reason"] == "seat"
