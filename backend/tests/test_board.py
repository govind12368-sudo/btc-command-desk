"""The dashboard's strategy board (owner, 22 Dec 2026): which entries come next, and which apply in today's market type."""
from datetime import datetime

import board
import mtplan as mp

at = lambda *a: datetime(*a, tzinfo=mp.IST)
NOW = at(2026, 12, 22, 18, 0)                                                     # a Tuesday


def rows(p0=100000.0, btc=101000.0, now=NOW, hours=48):
    p0s = {mp.entry_ts(at(2026, 12, d, 0, 0).date(), s): p0 for d in range(19, 31) for s in mp.ORDER}
    return board.coming(now, p0s, btc, hours)


def key(r):
    return [(x["name"], x["time"], x["day"]) for x in r if x["state"] == "run"]


def test_range_market_runs_the_range_slot_and_night_strangle():
    r = rows()
    assert key(r)[:3] == [("Night Strangle", "23:30", "today"), ("Market Plan", "12:30", "tomorrow"), ("Option Picks", "17:10", "tomorrow")]
    off = [x for x in r if x["state"] == "no"]
    assert {x["slot"] for x in off} == {"up", "down"} and all("It reads Range now" in x["why"] for x in off)


def test_up_and_down_markets_run_their_own_slot():
    assert key(rows(btc=106000.0))[0] == ("Market Plan", "10:30", "tomorrow") and "Night Strangle" not in {k[0] for k in key(rows(btc=106000.0))}
    down = rows(btc=94000.0)
    assert key(down)[0] == ("Market Plan", "23:30", "today") and next(x for x in down if x["state"] == "run")["slot"] == "down"


def test_the_levels_say_where_the_market_type_flips():
    x = next(x for x in rows() if x["name"] == "Market Plan" and x["slot"] == "up")
    assert (x["levels"]["up_above"], x["levels"]["down_below"]) == (105000.0, 95000.0) and x["cond"] == "BTC above $105,000"
    assert mp.market(105001 / 100000 - 1) == "Up" and mp.market(104999 / 100000 - 1) == "Range"
    assert all(x["state"] == "unknown" for x in board.coming(NOW, {}, None) if x["needs"])                       # no price: it says so, never guesses


def test_saturday_belongs_to_the_fly():
    r = rows(now=at(2026, 12, 25, 12, 45), hours=48)                                                              # Friday
    fly = [x for x in r if x["name"] == "Saturday Fly"]
    assert len(fly) == 1 and fly[0]["time"] == "21:30" and fly[0]["day"] == "today" and fly[0]["end_ts"] == mp.expiry_ts(at(2026, 12, 26, 0, 0).date())
    sat = next(x for x in r if x["name"] == "Option Picks" and x["expiry"] == "2026-12-26")
    assert sat["state"] == "skip" and not [x for x in r if x["name"] == "Market Plan" and x["expiry"] == "2026-12-26"]
    assert [x for x in rows() if x["name"] == "Saturday Fly"]                                                     # shown days ahead too


def test_end_times():
    r = {(x["name"], x.get("slot")): x for x in rows()}
    assert datetime.fromtimestamp(r[("Market Plan", "range")]["end_ts"], mp.IST).strftime("%H:%M") == "17:30"      # held to the settlement
    assert datetime.fromtimestamp(r[("Night Strangle", "down")]["end_ts"], mp.IST).strftime("%H:%M") == "16:45"    # Night Strangle still buys back


def test_time_bar_window():
    up, t = rows(), NOW.timestamp()
    bar = board.time_bar(t, up, [], [{"name": "Option Picks", "since_ts": at(2026, 12, 22, 17, 10).timestamp(), "end_ts": at(2026, 12, 22, 17, 30).timestamp(), "net": 5.0},
                                     {"name": "Market Plan", "since_ts": t - 90000, "end_ts": t - 80000, "net": 1.0}])
    assert (bar["from"], bar["to"]) == (t - 4 * 3600, t + 24 * 3600)
    assert [(b["name"], b["state"]) for b in bar["blocks"]] == [("Option Picks", "done"), ("Night Strangle", "next"), ("Market Plan", "next"), ("Option Picks", "next")]
    assert all(bar["from"] <= b["from"] < b["to"] <= bar["to"] for b in bar["blocks"])


def test_advice_names_the_rule_that_applies():
    vol = {"rv30": 0.784, "line": 0.552, "share": 0.5}
    a = board.advice({"market": "Down", "chg30": -0.248, "btc": 94000.0}, vol, rows(btc=94000.0), None, NOW)
    assert a[0]["text"].startswith("Down market (BTC −24.8% over 30 days): Market Plan trades its 23:30 slot") and "half size" in a[-1]["text"] and "78%" in a[-1]["text"]
    assert any("close to changing" in x["text"] and "$95,000" in x["text"] for x in a)                              # 94,000 is 1.1% from the Down line
    b = board.advice({"market": "Up", "chg30": 0.2, "btc": 120000.0}, {"rv30": 0.4, "line": 0.552, "share": 1.0}, rows(btc=120000.0), {"name": "Market Plan"}, at(2026, 12, 22, 12, 0))
    assert "10:30 slot" in b[0]["text"] and "full size" in b[1]["text"] and "17:10" in b[2]["text"] and len(b) == 3
    assert len(board.advice({"market": "Up", "chg30": 0.2, "btc": 120000.0}, {}, rows(btc=120000.0), {"name": "Market Plan"}, NOW)) == 1      # after 17:30: no margin note
    c = board.advice({"market": "Up", "chg30": 0.2, "btc": 120000.0}, {}, rows(btc=120000.0), {"name": "Market Plan"}, at(2026, 12, 22, 17, 12), "put mark $3.44 below $16")
    assert c[-1]["text"] == "Option Picks did not trade today: put mark $3.44 below $16." and len(c) == 2                                    # no trade: nothing to share the margin with


def test_the_board_only_reads():
    import inspect
    src = inspect.getsource(board)
    for w in ("delta_broker", "broker_keys", "place_order", "/v2/orders", "api-key", "insert_one", "update_one", "replace_one"):
        assert w not in src, w


def test_option_picks_legs_carry_the_stop_price_and_the_price_now():
    t = {"legs": [{"type": "P", "sym": "P-1", "k": 45600.0, "fill": 60.0, "stop": 120.0, "mark": 61.0, "mark_now": 70.0, "status": "OPEN"},
                  {"type": "C", "sym": "C-1", "k": 45600.0, "fill": 50.0, "stop": 100.0, "mark": 51.0, "status": "STOPPED", "stop_ist": "17:18", "exit_price": 101.0}]}
    p, c = board.picks_legs(t, {"P-1": {"mark": 74.5}})
    assert (p["sold"], p["stop"], p["now"], p["exit"]) == (60.0, 120.0, 74.5, None)                              # Delta's price now
    assert (c["status"], c["stop_ist"], c["exit"]) == ("STOPPED", "17:18", 101.0)
    assert board.picks_legs(t)[0]["now"] == 70.0                                                                  # no answer: the last 1-minute mark


def test_tomorrows_option_picks_never_shows_todays_prices(monkeypatch):
    import asyncio
    import lotcalc

    async def live(strategy, *a, **k):
        return {"ok": True, "expiry": "2026-12-22", "put": 3.4, "call": 123.2, "price": 45508.0, "strike": 45400.0}
    monkeypatch.setattr(lotcalc, "live", live)
    f = asyncio.new_event_loop().run_until_complete(board._picks_figures({}, "2026-12-23"))
    assert "lines" not in f and "after today's options settle" in f["note"]
