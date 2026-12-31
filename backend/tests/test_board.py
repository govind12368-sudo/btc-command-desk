"""The strategy board (owner, 22 Dec 2026): which entries come next, and which apply in today's market type.
Since 23 Dec 2026 the board holds three strategies: the One Trade Plan (its rows come from solo.decision; the decision itself is tested in
test_solo.py), Option Picks and the Saturday Fly. The Market Plan and Night Strangle are off the site."""
from datetime import datetime

import board
import mtplan as mp
import solo

at = lambda *a: datetime(*a, tzinfo=mp.IST)
NOW = at(2026, 12, 22, 18, 0)                                                     # a Tuesday
WED = at(2026, 12, 23, 18, 0)                                                     # the evening of the One Trade Plan's first check


def plan_rows(btc=101000.0, p0=100000.0, now=WED):
    """The One Trade Plan's checks of the next two days, as the board merges them in beside its own rows."""
    p0s = {mp.entry_ts(at(2026, 12, d, 0, 0).date(), solo.CHECKS[c]["slot"]): p0 for d in range(19, 31) for c in solo.ORDER}
    return solo.coming(now, p0s, btc, dvol=50.0, high=btc * 1.05)


def merged(btc=101000.0, now=WED):
    return sorted(board.coming(now) + plan_rows(btc, now=now), key=lambda x: (x["ts"], x["state"] != "run"))


def key(r):
    return [(x["name"], x["time"], x["day"]) for x in r if x["state"] == "run"]


def test_three_strategies_are_on_the_board():
    assert board.SOLO == "One Trade Plan" and set(board.LINK) == {"One Trade Plan", "Option Picks", "Saturday Fly"} and board.LINK["One Trade Plan"] == "/solo-plan"
    own = board.coming(NOW)
    assert {x["name"] for x in own} == {"Option Picks", "Saturday Fly"}                           # the plan's checks are not made here
    assert key(own) == [("Option Picks", "17:03", "tomorrow"), ("Option Picks", "17:03", "Thu 24 Dec"), ("Saturday Fly", "21:30", "Fri 25 Dec")]
    assert all(x["to"] == board.LINK[x["name"]] and x["needs"] is None for x in own)
    names = {x["name"] for x in merged()}
    assert names == {"One Trade Plan", "Option Picks", "Saturday Fly"} and not names & {"Market Plan", "Night Strangle"}


def test_the_plans_rows_sit_in_time_order_with_the_others():
    r = merged()                                                                                  # a Range market: Night Strangle tonight, Day Put: Range tomorrow if the seat is free
    assert key(r)[:3] == [("One Trade Plan", "23:30", "today"), ("One Trade Plan", "12:30", "tomorrow"), ("Option Picks", "17:03", "tomorrow")]
    night = next(x for x in r if x["name"] == "One Trade Plan" and x["check"] == "night")
    assert (night["trade"], night["levels"]["up_above"], night["levels"]["down_below"], night["cond"]) == ("Night Strangle", 105000.0, 95000.0, "BTC between $95,000 and $105,000")
    assert key(merged(btc=94000.0))[0] == ("One Trade Plan", "23:30", "today") and next(x for x in merged(btc=94000.0) if x["state"] == "run")["trade"] == "Down Strangle"
    assert key(merged(btc=106000.0))[0] == ("One Trade Plan", "09:30", "tomorrow")              # an Up market: no night trade, the Day Put in the morning


def test_on_saturday_option_picks_trades_too_while_the_fly_is_open():
    r = board.coming(at(2026, 12, 25, 12, 45), hours=48)                                           # Friday
    fly = [x for x in r if x["name"] == "Saturday Fly"]
    assert len(fly) == 1 and fly[0]["time"] == "21:30" and fly[0]["day"] == "today" and fly[0]["end_ts"] == mp.expiry_ts(at(2026, 12, 26, 0, 0).date()) == at(2026, 12, 26, 17, 30).timestamp()
    sat = next(x for x in r if x["name"] == "Option Picks" and x["expiry"] == "2026-12-26")
    assert sat["state"] == "run" and sat["why"] == "Every day, in any market. Skipped when the Saturday Fly is open: it uses the money until 17:30"
    assert all(x["state"] == "run" and x["why"].startswith("Every day, in any market") for x in r if x["name"] == "Option Picks")
    assert [x for x in board.coming(NOW) if x["name"] == "Saturday Fly"]                           # shown days ahead too
    assert not [x for x in plan_rows(now=at(2026, 12, 25, 12, 45)) if x["expiry"] == "2026-12-26"]  # the One Trade Plan never takes a Saturday expiry
    import optpicks as op
    import inspect
    assert "weekday" not in inspect.getsource(op.Engine.tick) + inspect.getsource(op.Engine.open_trade) + inspect.getsource(op.skip_rule)   # the bot has no weekday rule: the board must not claim one
    sat_noon, mn = at(2026, 12, 26, 12, 0), {"market": "Down", "chg30": -0.2, "btc": 47000.0}
    texts = [x["text"] for x in board.advice(mn, {}, [], None, sat_noon)]
    assert any("Saturday: when the Saturday Fly is open, leave it: Delta settles it at 17:30. Skip Option Picks" in t for t in texts)
    assert not any("Saturday:" in x["text"] for x in board.advice(mn, {}, [], None, at(2026, 12, 26, 17, 31)))         # the Fly has settled
    assert not any("Saturday:" in x["text"] for x in board.advice(mn, {}, [], None, at(2026, 12, 25, 12, 0)))


def test_end_times():
    r = {(x["name"], x.get("check")): x for x in merged()}
    hm = lambda ts: datetime.fromtimestamp(ts, mp.IST).strftime("%H:%M")
    assert hm(r[("Option Picks", None)]["end_ts"]) == "17:30"
    assert hm(r[("One Trade Plan", "night")]["end_ts"]) == "16:45"                                 # Night Strangle is bought back
    assert hm(next(x for x in merged(btc=94000.0) if x.get("check") == "night")["end_ts"]) == "16:55"      # a Down Strangle runs to 16:55 at the latest (owner, 29 Dec 2026)


def test_time_bar_window():
    up, t = merged(), WED.timestamp()
    bar = board.time_bar(t, up, [], [{"name": "Option Picks", "since_ts": at(2026, 12, 23, 17, 3).timestamp(), "end_ts": at(2026, 12, 23, 17, 30).timestamp(), "net": 5.0},
                                     {"name": "One Trade Plan", "since_ts": t - 90000, "end_ts": t - 80000, "net": 1.0}])
    assert (bar["from"], bar["to"]) == (t - 4 * 3600, t + 24 * 3600)
    assert [(b["name"], b["state"]) for b in bar["blocks"]] == [("Option Picks", "done"), ("One Trade Plan", "next"), ("One Trade Plan", "next"), ("Option Picks", "next")]
    assert all(bar["from"] <= b["from"] < b["to"] <= bar["to"] for b in bar["blocks"])


def test_advice_names_the_trade_the_plan_sells_in_this_market():
    vol = {"rv30": 0.784, "line": 0.552, "share": 0.0}
    a = board.advice({"market": "Down", "chg30": -0.248, "btc": 94000.0}, vol, merged(btc=94000.0), None, WED)
    assert a[0]["text"] == "Down market (BTC −24.8% over 30 days): the One Trade Plan sells its Down Strangle at 23:30. Nothing at its other checks."
    assert "SKIP this week" in a[-1]["text"] and "78%" in a[-1]["text"]
    assert any("close to changing" in x["text"] and "$95,000" in x["text"] for x in a)                              # 94,000 is 1.1% from the Down line
    held = {"name": "One Trade Plan", "trade": "Down Strangle", "end_ts": at(2026, 12, 23, 17, 4).timestamp()}
    b = board.advice({"market": "Up", "chg30": 0.2, "btc": 120000.0}, {"rv30": 0.4, "line": 0.552, "share": 1.0}, merged(btc=120000.0), held, at(2026, 12, 23, 12, 0))
    assert b[0]["text"] == "Up market (BTC +20.0% over 30 days): the One Trade Plan sells its Day Put: Up at 09:30 (not when BTC is more than 2% below its price 24 hours earlier). Nothing at its other checks."
    assert "can trade on Friday" in b[1]["text"] and "One Trade Plan's Down Strangle uses the money until 17:04" in b[2]["text"] and "Option Picks is skipped" in b[2]["text"] and len(b) == 3
    assert len(board.advice({"market": "Up", "chg30": 0.2, "btc": 120000.0}, {}, merged(btc=120000.0), held, WED)) == 1                         # after 17:30: no margin note
    c = board.advice({"market": "Up", "chg30": 0.2, "btc": 120000.0}, {}, merged(btc=120000.0), held, at(2026, 12, 23, 17, 12), "put mark $3.44 below $16")
    assert c[-1]["text"] == "Option Picks did not trade today: put mark $3.44 below $16." and len(c) == 2                                    # no trade: nothing to share the margin with
    r = board.advice({"market": "Range", "chg30": 0.01, "btc": 101000.0}, {}, merged(), None, WED)
    assert r[0]["text"] == "Range market (BTC +1.0% over 30 days): the One Trade Plan sells its Night Strangle at 23:30 and its Day Put: Range at 12:30, one at a time. Nothing at its other checks."
    for x in a + b + c + r:
        assert "Market Plan" not in x["text"] and "slot" not in x["text"]


def test_the_sentence_is_read_from_the_plans_own_table():
    for mt in ("Up", "Range", "Down"):
        said = board.plan_says(mt)
        for check in solo.ORDER:
            k = solo.TABLE[check][mt]
            for kind, v in solo.KINDS.items():
                assert ((f"{v['name']} at") in said) == (kind in [solo.TABLE[c][mt] for c in solo.ORDER]), (mt, kind)
            if k:
                assert f"{solo.KINDS[k]['name']} at {solo.CHECKS[check]['time']}" in said


def test_the_board_only_reads():
    import inspect
    src = inspect.getsource(board)
    for w in ("delta_broker", "broker_keys", "place_order", "/v2/orders", "api-key", "insert_one", "update_one", "replace_one"):
        assert w not in src, w


def test_the_retired_bots_are_not_read():
    import inspect
    src = inspect.getsource(board)
    for w in ("nightrange", "mp.COLL", "mp.settings", "_plan_figures", '"/market-plan"', '"/night-range"'):
        assert w not in src, w


def test_option_picks_legs_carry_the_stop_price_and_the_price_now():
    t = {"legs": [{"type": "P", "sym": "P-1", "k": 45600.0, "fill": 60.0, "stop": 120.0, "mark": 61.0, "mark_now": 70.0, "status": "OPEN"},
                  {"type": "C", "sym": "C-1", "k": 45600.0, "fill": 50.0, "stop": 100.0, "mark": 51.0, "status": "STOPPED", "stop_ist": "17:18", "exit_price": 101.0}]}
    p, c = board.picks_legs(t, {"P-1": {"mark": 74.5}})
    assert (p["sold"], p["stop"], p["now"], p["exit"]) == (60.0, 120.0, 74.5, None)                              # Delta's price now
    assert (c["status"], c["stop_ist"], c["exit"]) == ("STOPPED", "17:18", 101.0)
    assert board.picks_legs(t)[0]["now"] == 70.0                                                                  # no answer: the last 1-minute mark


def test_tomorrows_option_picks_never_shows_todays_prices(monkeypatch):
    """The row asks Closing Bell's own look for the options of its own expiry day, so today's prices can never stand under tomorrow's trade."""
    import asyncio
    import closing
    asked = []

    async def look(d, cfg):
        asked.append(d.isoformat())
        o = lambda k, b, a: {"k": k, "bid": b, "ask": a, "mark": b}
        return None if box["empty"] else {"put": o(48000.0, 60.0, 61.0), "call": o(48000.0, 55.0, 56.0), "put_wing": o(47200.0, 1.0, 1.2), "call_wing": o(48800.0, 1.0, 1.2), "normal_lots": 1041, "capital": 4000.0, "leverage": 25.0,
                                         "action": "TRADE", "why": "All three checks pass"}

    async def cfg():
        return {"enabled": True, "capital": 4000.0, "leverage": 25.0}
    box = {"empty": False}
    monkeypatch.setattr(closing, "_look", look); monkeypatch.setattr(closing, "settings", cfg)
    f = asyncio.new_event_loop().run_until_complete(board._picks_figures({}, "2026-12-23"))
    assert asked == ["2026-12-23"] and [(l["side"], l["type"], l["strike"], l["lots"]) for l in f["lines"]] == [("SELL", "PUT", 48000.0, 1041), ("SELL", "CALL", 48000.0, 1041), ("BUY", "PUT", 47200.0, 1041), ("BUY", "CALL", 48800.0, 1041)]
    box["empty"] = True
    f = asyncio.new_event_loop().run_until_complete(board._picks_figures({}, "2026-12-24"))
    assert "lines" not in f and "no prices" in f["note"]
