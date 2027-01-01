"""Solo Plan (owner, 23 Dec 2026): one trade at a time, chosen by the clock and the market type. These tests pin the decision table, the seat
rule, the Day Put's strike and wing rule, the paper engine's flow, the figures quoted on the page against the backtest file, the Lot
Calculator's arithmetic, and that the Market Plan's own slots are untouched by importing this module."""
import asyncio
import json
import math
import os
from datetime import date, datetime, timedelta

import pytest

import mtplan as mp
import nightrange as nr
import solo
import solocalc

at = lambda *a: int(datetime(*a, tzinfo=mp.IST).timestamp())
THU = date(2026, 12, 24)
HERE = os.path.dirname(os.path.abspath(__file__))


# ---------------------------------------------------------------- the Plan is untouched; times
def test_the_plans_own_slots_are_untouched():
    assert mp.ORDER == ("down", "up", "range")                                                    # the Plan walks only these: it never sees the Day Put entries
    assert mp.SLOTS["down"] == {"h": 18, "legs": (("P", -0.04), ("C", 0.04)), "take": 0.8, "market": "Down", "weekdays": (0, 1, 2, 3, 4, 6),
                                "label": "Down market: BTC strangle 4% (put 4% below + call 4% above)", "entry": "23:30 IST the evening before"}
    assert (mp.SLOTS["up"]["h"], mp.SLOTS["up"]["legs"], mp.SLOTS["up"]["take"]) == (7, (("P", -0.02),), 0.8)
    assert (mp.SLOTS["range"]["h"], mp.SLOTS["range"]["legs"], mp.SLOTS["range"]["weekdays"]) == (5, (("P", -0.01),), (0, 1, 2, 3, 4))
    assert set(mp.SLOTS) == {"down", "up", "range", "solo_up", "solo_range"}
    assert [s for _, s, _ in mp.next_slots(datetime(2026, 12, 23, 9, 0, tzinfo=mp.IST), 6)] == ["up", "range", "down", "up", "range", "down"]
    assert len({solo.COLL, mp.COLL, nr.COLL}) == 3 and len({solo.STATE, mp.STATE, nr.STATE}) == 3 and len({solo.EVENTS, mp.EVENTS, nr.EVENTS}) == 3      # its own paper book


def test_check_times_and_days():
    t = {c: mp.entry_ts(THU, solo.CHECKS[c]["slot"]) for c in solo.ORDER}
    assert t == {"night": at(2026, 12, 23, 23, 30), "up": at(2026, 12, 24, 9, 30), "range": at(2026, 12, 24, 12, 30)}
    sat, sun = date(2026, 12, 26), date(2026, 12, 27)
    assert not any(mp.trades_on(sat, solo.CHECKS[c]["slot"]) for c in solo.ORDER)                 # never a Saturday expiry
    assert all(mp.trades_on(sun, solo.CHECKS[c]["slot"]) for c in solo.ORDER)                     # Sunday trades, the Day Put: Range too
    assert solo.FIRST_DAY == THU and mp.close_ts(THU) == at(2026, 12, 24, 16, 45) and mp.expiry_ts(THU) == at(2026, 12, 24, 17, 30)


# ---------------------------------------------------------------- the decision
def test_decision_table():
    pick = lambda c, m: solo.decide(c, m)[0]
    assert [pick("night", m) for m in ("Up", "Range", "Down")] == [None, "night", "down"]
    assert [pick("up", m) for m in ("Up", "Range", "Down")] == ["day_up", None, None]
    assert [pick("range", m) for m in ("Up", "Range", "Down")] == [None, "day_range", None]
    assert solo.decide("up", "Range") == (None, "market", "Range market: no trade at 09:30. The 12:30 check can sell the Day Put")
    assert {k: (v["take"], v["hold"], v["lev"]) for k, v in solo.KINDS.items()} == {"night": (0.5, False, "lev_night"), "down": (0.8, False, "lev_down"), "day_up": (None, False, "lev_up"),
                                                                                       "day_range": (None, False, "lev_range")}
    assert {k: v["close"] for k, v in solo.KINDS.items()} == {"night": "16:45", "down": "16:55", "day_up": "16:45", "day_range": "16:45"}      # all before Option Picks at 17:06
    rows = solo.table_view()
    assert [(r["time"], r["Up"], r["Range"], r["Down"]) for r in rows] == [("23:30", "No trade", "Night Strangle", "Down Strangle"), ("09:30", "Day Put: Up", "Wait for 12:30", "No trade"),
                                                                             ("12:30", "No trade", "Day Put: Range", "No trade")]


def test_fall_rule_and_seat():
    assert solo.decide("up", "Up", ch24=-0.0201)[:2] == (None, "fall") and "2.0% below its price 24 hours earlier" in solo.decide("up", "Up", ch24=-0.0201)[2]
    assert solo.decide("up", "Up", ch24=-0.02)[0] == "day_up" and solo.decide("up", "Up", ch24=0.03)[0] == "day_up"      # exactly 2% lower still trades, as in the backtest
    assert solo.decide("range", "Range", ch24=-0.10)[0] == "day_range" and solo.decide("night", "Down", ch24=-0.10)[0] == "down"      # the fall rule is the Up put's only
    assert solo.decide("range", "Range", holder="Night Strangle") == (None, "seat", "Range market, but the seat is taken by Night Strangle")
    assert solo.decide("range", "Up", holder="Day Put: Up")[1] == "market"                         # no trade either way: the market reason comes first


def doc(kind, day, status, entry, exit_=None, **kw):
    K = solo.KINDS[kind]
    return {"_id": f"{day.isoformat()}-{K['check']}", "expiry": day.isoformat(), "check": K["check"], "slot": K["slot"], "kind": kind, "name": K["name"], "status": status, "take": K["take"], "hold": K["hold"], "close_at": solo.close_at(kind, day) if K["close"] == "16:55" else None,
            "legs": [["P-X", 44000.0, "P", None, None]], "qty": 0.4, "rule": {"status": status, "entry_ts": entry, **({"exit_ts": exit_} if exit_ else {})}, **kw}


def test_seat_is_held_from_entry_to_exit():
    night = doc("night", THU, "closed", at(2026, 12, 23, 23, 30), at(2026, 12, 24, 9, 30))
    assert solo.seat([night], at(2026, 12, 24, 9, 30)) is None                                      # closed exactly at the check: the seat is free (the backtest's rule)
    assert solo.seat([night], at(2026, 12, 24, 9, 15)) is night
    open_night = doc("night", THU, "open", at(2026, 12, 23, 23, 30))
    assert solo.seat([open_night], at(2026, 12, 24, 12, 30)) is open_night and solo.seat([open_night], at(2026, 12, 24, 16, 45)) is None      # it ends at 16:45 at the latest
    down = doc("down", THU, "open", at(2026, 12, 23, 23, 30))
    assert solo.seat([down], at(2026, 12, 24, 16, 54)) is down and solo.seat([down], at(2026, 12, 24, 16, 55)) is None        # closed at 16:55 at the latest
    old = {**down, "hold": True, "close_at": None}
    assert solo.seat([old], at(2026, 12, 24, 17, 20)) is old and solo.seat([old], at(2026, 12, 24, 23, 30)) is None        # one opened before 24 Dec 2026 keeps its rule: held to 17:30
    assert solo.seat([{"_id": "x", "status": "no trade"}, doc("day_up", THU, "closed", at(2026, 12, 24, 9, 30), at(2026, 12, 24, 16, 45))], at(2026, 12, 24, 12, 30))["kind"] == "day_up"
    assert solo.seat([doc("day_up", THU, "open", at(2026, 12, 24, 9, 30))], at(2026, 12, 24, 9, 30)) is None                # a trade never blocks its own minute


# ---------------------------------------------------------------- the next checks (the page and the Strategy Board)
NOW = datetime(2026, 12, 23, 18, 0, tzinfo=mp.IST)                                                 # Wednesday evening, before the first night check


def rows(chg=0.01, btc=45000.0, now=NOW, docs=(), p24=None, enabled=True, per_check=None, dvol=50.0, high=1.05, pays=None):
    tes = {c: mp.entry_ts(d, solo.CHECKS[c]["slot"]) for d in (THU, THU + timedelta(days=1)) for c in solo.ORDER}
    p0s = {mp.entry_ts(d, solo.CHECKS[c]["slot"]): btc / (1 + (per_check or {}).get(c, chg)) for d in (THU, THU + timedelta(days=1), THU + timedelta(days=3)) for c in solo.ORDER}
    p24s = {mp.entry_ts(THU, "solo_up"): p24} if p24 else {}
    return solo.coming(now, p0s, btc, docs, p24s, enabled, dvol=dvol, high=btc * high, pays=pays), tes


def test_range_market_night_strangle_then_the_range_day_put_if_the_seat_is_free():
    r, _ = rows(0.01)
    assert [(x["time"], x["day"], x["check"]) for x in r[:3]] == [("23:30", "today", "night"), ("09:30", "tomorrow", "up"), ("12:30", "tomorrow", "range")]
    n, u, g = r[:3]
    assert (n["state"], n["pick"], n["trade"], n["needs"]) == ("run", "night", "Night Strangle", "Range") and n["why"] == "Range market and the seat is free: Night Strangle"
    assert n["cond"] == "BTC between $42,327 and $46,782" and n["end_ts"] == at(2026, 12, 24, 16, 45) and n["seat_note"] is None
    assert (u["state"], u["pick"], u["reason"]) == ("no", None, "market") and "12:30" in u["why"]
    assert (g["state"], g["pick"]) == ("run", "day_range") and g["seat_note"] == "The Night Strangle sold at 23:30 holds the seat until its target is reached, or 16:45 at the latest"      # it has a target: it may be gone by then
    assert g["why"] == "Range market: Day Put: Range, but only if the seat is free by 12:30"
    assert n["cells"] == {"Up": "No trade", "Range": "Night Strangle", "Down": "Down Strangle"} and n["lines"]["Range"] == "$42,327 to $46,782"
    for x in r:                                                                                    # the board's row shape
        assert x["name"] == "One Trade Plan" and x["to"] == "/solo-plan" and {"slot", "ts", "time", "day", "state", "why", "title", "steps", "end_ts", "expiry"} <= set(x)


def test_up_market_day_put_at_0930_holds_the_seat_all_day():
    r, _ = rows(0.08)
    n, u, g = r[:3]
    assert (n["state"], n["reason"]) == ("no", "market") and n["why"].startswith("Up market: no night trade")
    assert (u["state"], u["pick"], u["title"]) == ("run", "day_up", "Day Put: Up: Sell the put 0.5% below BTC, buy the put 3% lower") and u["cond"] == "BTC above $43,750"
    assert (g["state"], g["reason"]) == ("no", "market")                                           # Up at 12:30: nothing to sell
    r2, _ = rows(per_check={"night": 0.08, "up": 0.08, "range": 0.01})                              # the market reads Range again at 12:30: the Day Put: Up has no target, so the seat is surely taken
    assert (r2[2]["state"], r2[2]["reason"]) == ("no", "seat") and "Day Put: Up sold at 09:30, until 16:45" in r2[2]["why"]


def test_down_market_and_the_fall_rule_and_pause():
    r, _ = rows(-0.08)
    assert (r[0]["state"], r[0]["pick"], r[0]["end_ts"]) == ("run", "down", at(2026, 12, 24, 16, 55)) and [x["state"] for x in r[1:3]] == ["no", "no"]      # Down Strangle is closed at 16:55; no day trade
    f, _ = rows(0.08, p24=46200.0)                                                                 # 45,000 is 2.6% below 46,200
    assert (f[1]["state"], f[1]["reason"]) == ("no", "fall") and "2.6% below" in f[1]["why"] and f[1]["fall"]["line"] == 45276.0
    ok, _ = rows(0.08, p24=45500.0)
    assert ok[1]["state"] == "run" and ok[1]["cond"] == "BTC above $44,590"                         # the higher of the Up line (43,750) and 98% of the price 24 hours before (44,590)
    p, _ = rows(0.01, enabled=False)
    assert {x["state"] for x in p} == {"paused"} and p[0]["why"] == "The paper bot is paused"
    assert all(x["state"] == "unknown" for x in solo.coming(NOW, {}, None))                         # no price: it says so, never guesses


def test_an_open_trade_shows_in_the_next_checks():
    now = datetime(2026, 12, 24, 10, 0, tzinfo=mp.IST)
    day_put = doc("day_up", THU, "open", at(2026, 12, 24, 9, 30))
    r, _ = rows(0.01, now=now, docs=[day_put])
    assert (r[0]["check"], r[0]["state"], r[0]["reason"]) == ("range", "no", "seat") and "Day Put: Up until 16:45" in r[0]["why"]
    assert r[1]["check"] == "night" and r[1]["state"] == "run"                                      # tonight's check is after its 16:45 buy-back
    strangle = doc("night", THU, "open", at(2026, 12, 23, 23, 30))
    r, _ = rows(0.01, now=datetime(2026, 12, 24, 8, 0, tzinfo=mp.IST), docs=[strangle])
    assert (r[1]["check"], r[1]["state"]) == ("range", "run") and r[1]["seat_note"] == "Night Strangle is open now and holds the seat until its target is reached, or 16:45 at the latest"
    assert solo.seat_view([strangle], now.timestamp())["text"] == "Night Strangle holds the seat until its target is reached, or the 16:45 buy-back at the latest"
    assert solo.seat_view([day_put], now.timestamp())["until"] == "16:45" and solo.seat_view([], now.timestamp()) == {"taken": False}


# ---------------------------------------------------------------- the backtest file and the figures quoted on the page
def jump10(r):
    """What a row loses per 1 BTC if BTC jumps 10%, the worse side, written out again here: the options' value there, less premium + wings + entry fees."""
    def side(s):
        v = lambda k, t: max(k - s, 0.0) if t == "P" else max(s - k, 0.0)
        return sum(v(l[1], l[2]) for l in r["legs"]) - sum(w[3] * v(w[1], w[2]) for w in r["wings"]) - (r["credit"] - r["wing_cost"] - r["fees_in"])
    return max(side(r["spot"] * 0.9), side(r["spot"] * 1.1))


def lots5(r, cap, lev):
    """Five Shield: the smaller of capital x leverage x part / legs / price and capital x 10% x part / the loss in the jump, in whole lots."""
    a, j = cap * lev[r["kind"]] * r["part"] / len(r["legs"]) / r["spot"], jump10(r)
    return math.floor((min(a, cap * 0.10 * r["part"] / j) if j > 0 else a) / 0.001 + 1e-6) * 0.001


def book(rows_, cap, lev, max_lots=None):                                                          # part: half the lots of a Day Put near the 3-day high
    bal = peak = cap
    dd, nets = 0.0, []
    for r in rows_:
        q = lots5(r, max(bal if max_lots else cap, 0), lev)
        q = min(q, max_lots * 0.001) if max_lots else q
        p = r["net_btc"] * q
        nets.append(p)
        bal += p
        peak = max(peak, bal)
        dd = max(dd, peak - bal)
    return nets, bal, dd


def test_the_card_matches_the_backtest_file():
    h = json.load(open(os.path.join(HERE, "..", "solo_history.json")))
    T, B = h["trades"], solo.BACKTEST
    lev = {k: B[v["lev"]] for k, v in solo.KINDS.items()}
    assert lev == {"night": 12.5, "down": 12.5, "day_up": 20, "day_range": 17.5} and B["leverage"] == 25 and B["limit"] == solo.LIMIT == solo.JUMP == 0.10       # owner, 1 Jan 2027
    nets, bal, dd = book(T, B["capital"], lev)
    assert len(T) == B["trades"] == 723 and sum(p > 0 for p in nets) == B["wins"] and sum(p <= 0 for p in nets) == B["losses"]
    assert round(bal - B["capital"], 2) == B["net_fixed"] and round(dd, 2) == B["max_dd"] and round(min(nets), 2) == B["worst"] and T[nets.index(min(nets))]["day"] == B["worst_day"]
    assert round(B["wins"] / B["trades"], 3) == B["win_rate"] and round(dd / B["capital"], 3) == B["max_dd_pct"]
    assert {y: round(sum(p for r, p in zip(T, nets) if r["day"][:4] == y), 2) for y in ("2024", "2025", "2026")} == B["years"]
    months = {}
    for r, p in zip(T, nets):
        months[r["day"][:7]] = months.get(r["day"][:7], 0.0) + p
    assert len(months) == B["months"] and sum(v > 0 for v in months.values()) == B["months_in_profit"]
    assert round(B["net_fixed"] / B["months"], 2) == B["per_month"] and round(B["net_fixed"] / B["capital"] / B["months"] * 12, 3) == B["per_year"]
    for k, v in B["by_kind"].items():
        z = [p for r, p in zip(T, nets) if r["kind"] == k]
        assert (len(z), round(sum(p > 0 for p in z) / len(z), 3), round(sum(z), 2), round(min(z), 2)) == (v["trades"], v["win"], v["net"], v["worst"]), k
    assert round(book(T, B["capital"], lev, solo.MAX_LOTS)[1], 2) == B["end_compounded"]            # compounded, at most 5,000 lots a leg
    q = lambda r: lots5(r, B["capital"], lev)
    assert max(jump10(r) * q(r) for r in T) <= 400.0 and B["worst"] > -400.0                        # no trade can lose more than 10% of $4,000 in a 10% jump
    assert round(sum(r["net_real_btc"] * q(r) for r in T), 2) == B["real_net"] and round(sum(r["real_in"] for r in T) / len(T), 2) == B["real_share"]
    assert len(h["skipped_seat"]) == B["skipped_seat"] and len(h["skipped_fall"]) == B["skipped_fall"]
    assert len(h["skipped_wild"]) == B["skipped_wild"] and len(h["skipped_cheap"]) == B["skipped_cheap"] and sum(r["part"] == 0.5 for r in T) == B["half"]


def test_the_whole_plan_is_closed_before_1657():
    """Owner, 29 Dec 2026: "One trade plan must be close before 16:57". Every trade, every expiry day, in the bot, in the backtest and in the words; and the money is free when Option Picks needs it."""
    import closing
    for n in range(400):
        d = date(2026, 12, 24) + timedelta(days=n)
        lim = mp.expiry_ts(d) - 33 * 60
        assert all(solo.close_at(k, d) <= lim - 120 for k in solo.KINDS) and solo.late_ts(d) == mp.expiry_ts(d) - 35 * 60 and solo.late_ts(d) < closing.times(d)["signal"] < closing.times(d)["buy"]
    T = json.load(open(os.path.join(HERE, "..", "solo_history.json")))["trades"]
    assert all(r["exit_ts"] < mp.expiry_ts(date.fromisoformat(r["day"])) - 33 * 60 for r in T) and sum(r["exit"] == "Close 16:55" for r in T) == 10
    said = json.dumps([solo.KINDS, solo.RULES, solo.PLAYBOOK, solo.texts("down"), solo.SHORT])
    assert "16:55" in said and "17:04" not in said and "is skipped" not in said


def test_the_backtest_rows_follow_the_rules():
    T = json.load(open(os.path.join(HERE, "..", "solo_history.json")))["trades"]
    assert all(a["exit_ts"] <= b["entry_ts"] for a, b in zip(T, T[1:]))                             # never two trades at once
    hm = lambda ts: datetime.fromtimestamp(ts, mp.IST).strftime("%H:%M")
    for r in T:
        d = date.fromisoformat(r["day"])
        assert d.weekday() != 5 and r["exit_ts"] <= mp.expiry_ts(d) and (r["dvol"] < 70 or r["kind"] == "day_range")      # rule 1
        if r["kind"] in ("day_up", "day_range"):
            assert len(r["legs"]) == 1 and r["legs"][0][2] == "P" and len(r["wings"]) == 1 and r["wings"][0][3] == 1.0 and r["exit"] == "Close 16:45" and hm(r["exit_ts"]) == "16:45"
            off, wing = (-0.005, 0.03) if r["kind"] == "day_up" else (-0.006, 0.03)                   # the Range put 0.6% below (owner, 1 Jan 2027), its wing 3% lower
            assert solo.WINGS[r["kind"]] == wing and mp.SLOTS[solo.KINDS[r["kind"]]["slot"]]["legs"] == (("P", off),)
            assert abs(r["legs"][0][1] - r["spot"] * (1 + off)) <= solo.NEAR * r["spot"] + 1e-6 and r["wings"][0][1] < r["legs"][0][1] - solo.WING_MIN * r["spot"]
            assert (r["market"], hm(r["entry_ts"])) == (("Up", "09:30") if r["kind"] == "day_up" else ("Range", "12:30"))
            assert r["kind"] != "day_up" or r["ch24"] >= solo.FALL
            assert r["part"] == (0.5 if r["high3"] > -0.01 else 1.0) == solo.part_of(r["kind"], r["high3"]) and r["high3"] <= 0      # rule 3
        else:
            assert r["part"] == 1.0 and r["credit"] / r["spot"] >= 0.001                          # rule 4
            assert len(r["legs"]) == 2 and hm(r["entry_ts"]) == "23:30" and r["market"] == ("Range" if r["kind"] == "night" else "Down")
            assert r["exit"] in (("Take 50%", "Close 16:45") if r["kind"] == "night" else ("Take 80%", "Close 16:55"))
            assert r["exit"] != "Close 16:55" or hm(r["exit_ts"]) == "16:55"
    for k, w in solo.WINGS.items():                                                                # the protection sits at its distance (the first months had few listed strikes)
        gap = sorted(abs((r["legs"][0][1] - r["wings"][0][1]) / r["spot"] - w) for r in T if r["kind"] == k)
        assert gap[len(gap) // 2] < 0.002 and gap[int(len(gap) * 0.85)] < 0.01 and gap[-1] < 0.026, k      # on some 12:30 mornings Delta listed no put that far: then the nearest one with a price
    bt = solo.backtest_data()
    assert len(bt["trades"]) == 723 and bt["trades"][0]["nlegs"] in (1, 2) and bt["summary"] is solo.BACKTEST and bt["max_lots"] == 5000
    assert {t["kind"] for t in solo.trade_cards()} == set(solo.KINDS) and [t["name"] for t in solo.trade_cards()] == ["Night Strangle", "Down Strangle", "Day Put: Up", "Day Put: Range"]


# ---------------------------------------------------------------- the paper engine on a made-up market
class Market:
    """Strikes every 200 from 41,000 to 49,000; BTC 45,000. Marks are step functions of time; candles are 15 minutes."""

    def __init__(self, chg, btc=45000.0, p24=45000.0, settle=None):
        self.chg, self.btc, self.p24, self.settle, self.now = chg, btc, p24, settle, 0
        self.dvol, self.high = 50.0, btc * 1.05                                                    # quiet, and 5% below the 3-day high: full lots
        self.prods = {f"{t}-BTC-{k}": {"k": float(k), "type": t, "taker": None, "cap": None, "launch": None, "settle": None} for t in "PC" for k in range(41000, 49001, 200)}
        self.steps = {}

    def set(self, sym, *steps):                                                                   # (from time, mark), ...
        self.steps[sym] = sorted(steps)

    def mark(self, sym, t):
        v = None
        for t0, x in self.steps.get(sym, []):
            if t0 <= t:
                v = x
        return v

    async def btc_1m(self, te):
        c = self.chg(te) if callable(self.chg) else self.chg
        return {te - 60: self.btc, te - 60 - mp.DAY30: self.btc / (1 + c)}

    async def btc_at(self, t):
        return self.p24

    async def products(self, day, now_ts):
        return {s: {**p, "settle": self.settle if now_ts >= mp.expiry_ts(day) else None} for s, p in self.prods.items()}

    async def marks(self, syms, s, e):
        out = {}
        for sym in syms:
            out[sym] = {k: m for k in range(int(s) - int(s) % 900, int(min(e, self.now)) + 1, 900) if k + 900 <= self.now for m in [self.mark(sym, k + 899)] if m is not None}
        return out

    async def quotes(self, day, syms):
        return None


def engine(monkeypatch, m):
    pytest.importorskip("mongomock_motor")
    from mongomock_motor import AsyncMongoMockClient
    fake = AsyncMongoMockClient()["ci"]
    monkeypatch.setattr(solo, "db", fake)
    monkeypatch.setattr(solo, "FIRST_DAY", date(2026, 1, 1))

    async def dvol(te):
        return m.dvol

    async def high(te):
        return m.high
    monkeypatch.setattr(solo, "_dvol", dvol)
    monkeypatch.setattr(solo, "_high", high)
    for name, f in (("_btc_1m", m.btc_1m), ("_btc_at", m.btc_at), ("_products", m.products), ("_marks", m.marks), ("_quotes", m.quotes)):
        monkeypatch.setattr(solo, name, f)
    return fake


CFG = dict(solo.DEFAULTS)
T_NIGHT, T_UP, T_RANGE, T_CLOSE, T_LATE, T_EXP = at(2026, 12, 23, 23, 30), at(2026, 12, 24, 9, 30), at(2026, 12, 24, 12, 30), at(2026, 12, 24, 16, 45), at(2026, 12, 24, 16, 55), at(2026, 12, 24, 17, 30)


def strangle_marks(m, later=None):
    m.set("P-BTC-43200", (0, 30.0), *([(later, 14.0)] if later else []))
    m.set("C-BTC-46800", (0, 25.0), *([(later, 12.0)] if later else []))
    for s in ("P-BTC-42800", "P-BTC-42400", "P-BTC-42000", "P-BTC-41000", "C-BTC-47200", "C-BTC-47800", "C-BTC-48200", "C-BTC-49000"):
        m.set(s, (0, 2.0))


def day_put_marks(m):
    m.set("P-BTC-45000", (0, 390.0), (T_UP + 3600, 200.0))
    m.set("P-BTC-44800", (0, 300.0), (T_UP + 3600, 150.0))                                         # 0.5% below 45,000: the put the Day Put: Up sells
    m.set("P-BTC-44600", (0, 200.0))
    for k, v in ((43800, 50.0), (43600, 45.0), (43400, 40.0)):                                   # the wing's candidates (43,200 is the strangle's put: left alone)
        m.set(f"P-BTC-{k}", (0, v), (T_UP + 3600, 9.0))


def test_engine_night_strangle_target_then_the_day_put_takes_the_free_seat(monkeypatch):
    m = Market(lambda te: 0.08 if te == T_UP else 0.01)                                           # Range at 23:30 and 12:30, Up at 09:30
    strangle_marks(m, later=at(2026, 12, 24, 2, 0))
    day_put_marks(m)
    fake = engine(monkeypatch, m)

    async def go():
        docs = []

        async def tick(check, now_ts):
            m.now = now_ts
            d = await solo.check_step(THU, check, now_ts, docs, CFG)
            docs[:] = [x for x in docs if x["_id"] != d["_id"]] + [d]
            return d
        assert "status" not in await tick("night", T_NIGHT + 30)                                   # not before one minute after the check
        n = await tick("night", T_NIGHT + 61)
        assert (n["status"], n["kind"], n["take"], n["hold"], n["market"]) == ("open", "night", 0.5, False, "Range")
        assert [l[1] for l in n["legs"]] == [43200.0, 46800.0] and n["qty"] == pytest.approx(0.555) and n["settings"] == {"capital": 4000.0, "leverage": 12.5, "real": 12.49}      # half the page's 25x: both wings are 400 away on all the lots, so the loss limit would allow more
        assert [(w["k"], w["share"]) for w in n["wings"]] == [(42800.0, 1.0), (47200.0, 1.0)]       # the Plan's insurance wing: the nearest one within 10% of the premium
        n = await tick("night", at(2026, 12, 24, 2, 31))
        assert (n["status"], n["rule"]["exit"], n["rule"]["exit_ts"]) == ("closed", "Take 50%", at(2026, 12, 24, 2, 15)) and n["rule"]["net"] > 0
        u = await tick("up", T_UP + 61)                                                            # Up market, BTC flat over 24 hours, seat free
        assert (u["status"], u["kind"], u["take"], u["hold"]) == ("open", "day_up", None, False) and u["legs"][0][1] == 44800.0 and u["qty"] == pytest.approx(0.347) and u["jump"] * u["qty"] <= 400 < u["jump"] * (u["qty"] + 0.001)      # the loss limit: 400 / (44,800 - 43,400 - the premium after the wing and the fees, about 250)
        assert [(w["k"], w["qty"], w["share"]) for w in u["wings"]] == [(43400.0, u["qty"], 1.0)]   # 3% of 45,000 below the sold strike (44,800), on all the lots
        g = await tick("range", T_RANGE + 61)
        assert g["status"] == "no trade" and "the seat is taken by Day Put: Up (open since 24 Dec 09:30)" in g["why"]
        u = await tick("up", T_CLOSE + 61)
        r = u["rule"]
        assert (u["status"], r["exit"], r["exit_ts"]) == ("closed", "Close 16:45", T_CLOSE)
        fee = lambda px: min(0.0001 * 45000, 0.035 * px) * 1.18
        want = (300 - 3.0) - (150 + 1.5) - fee(300) - fee(150) - (40 + 0.4 + fee(40)) + (9 - 0.1 - fee(9))      # sold at the mark less 1%, bought back plus 1%, the wing bought and sold back
        assert r["net_btc"] == pytest.approx(want) and r["net"] == pytest.approx(want * 0.347, abs=0.01)
        ev = [e["text"] async for e in fake[solo.EVENTS].find({})]
        assert any(t.startswith("Wed 23 Dec 23:30 check: Range market") and "Night Strangle. Sold 43,200 P / 46,800 C (expiry 24 Dec)" in t for t in ev)      # the evening before the expiry
        assert any(t.startswith("Thu 24 Dec 12:30 check: no trade") for t in ev) and any(t.startswith("Thu 24 Dec 16:45: Day Put: Up closed (Close 16:45)") and "The seat is free" in t for t in ev)
        assert await fake[mp.COLL].count_documents({}) == 0 and await fake[nr.COLL].count_documents({}) == 0      # nothing is written to the other bots' books
    asyncio.run(go())


def test_engine_open_strangle_keeps_the_seat_and_the_fall_rule(monkeypatch):
    m = Market(lambda te: 0.08 if te in (T_UP, T_UP + 86400) else 0.01)                           # Up at every 09:30 check
    strangle_marks(m)                                                                              # never reaches its target
    day_put_marks(m)
    engine(monkeypatch, m)

    async def go():
        docs = []

        async def tick(check, now_ts, day=THU):
            m.now = now_ts
            d = await solo.check_step(day, check, now_ts, docs, CFG)
            docs[:] = [x for x in docs if x["_id"] != d["_id"]] + [d]
            return d
        await tick("night", T_NIGHT + 61)
        n = await tick("night", T_UP - 900 + 30)                                                   # its last price is the 09:15 one
        assert n["status"] == "open" and n["marks_to"] == T_UP - 900
        m.now = T_UP + 61
        u = await solo.check_step(THU, "up", T_UP + 61, docs, CFG)
        assert "status" not in u                                                                   # the open trade's 09:30 price is not in yet: wait, do not decide on an old price
        await tick("night", T_UP + 70)
        u = await tick("up", T_UP + 75)
        assert u["status"] == "no trade" and "Up market, but the seat is taken by Night Strangle (open since 23 Dec 23:30)" in u["why"] and u["ch24"] == pytest.approx(0.0)
        n = await tick("night", T_CLOSE + 61)
        assert (n["status"], n["rule"]["exit"]) == ("closed", "Close 16:45")
        # the next day: Up at 09:30 after a fall of more than 2% in 24 hours: no Day Put
        m.p24 = 46200.0
        fri = THU + timedelta(days=1)
        f = await tick("up", at(2026, 12, 25, 9, 31) + 5, fri)
        assert f["status"] == "no trade" and "2.6% below its price 24 hours earlier" in f["why"] and "legs" not in f
    asyncio.run(go())


def test_engine_down_strangle_is_closed_at_1655_and_day_put_needs_its_wing(monkeypatch):
    """Owner, 29 Dec 2026 (closed before 16:57): not at its target by 16:45 = bought back at 16:55, so the seat and the money are free for Option Picks at 17:02."""
    m = Market(-0.08, settle=45100.0)
    strangle_marks(m)
    engine(monkeypatch, m)
    slow = {"on": True}

    async def one_minute(sym, res, s, e):                                                         # Delta's 1-minute mark candles; the last one can come a moment late
        assert res == "1m"
        s_ = sym.replace("MARK:", "")
        return {k: {"P-BTC-43200": 20.0, "C-BTC-46800": 8.0}.get(s_, 1.0) for k in range(int(s), int(e) + 1, 60) if not (slow["on"] and k == e)}
    monkeypatch.setattr(mp, "_candles", one_minute)

    async def go():
        docs = []

        async def tick(check, now_ts):
            m.now = now_ts
            d = await solo.check_step(THU, check, now_ts, docs, CFG)
            docs[:] = [x for x in docs if x["_id"] != d["_id"]] + [d]
            return d
        d = await tick("night", T_NIGHT + 61)
        assert (d["status"], d["kind"], d["take"], d["hold"], d["qty"]) == ("open", "down", 0.8, False, pytest.approx(0.555)) and d["close_at"] == T_LATE      # $4,000 x 12.5 / 2 / 45,000
        assert (await tick("up", T_UP + 61))["why"].startswith("Down market: no day trade") and (await tick("range", T_RANGE + 61))["status"] == "no trade"
        d = await tick("night", T_CLOSE + 120)
        assert d["status"] == "open" and solo.seat(docs, T_CLOSE + 60) is d                         # no buy-back at 16:45
        assert (await tick("night", T_LATE - 1))["status"] == "open" and (await tick("night", T_LATE + 3))["status"] == "open"      # the 17:03 candle is not in yet: wait for it
        slow["on"] = False
        d = await tick("night", T_LATE + 6)
        assert (d["status"], d["rule"]["exit"], d["rule"]["exit_ts"], d["rule"]["settle"]) == ("closed", "Close 16:55", T_LATE, None)
        assert d["rule"]["exits"] == pytest.approx([20.2, 8.1]) and d["rule"]["wing_exit"] == [1.0, 1.0] and solo.seat(docs, T_LATE + 60) is None      # bought back at the mark +1% (at least $0.10); the wings sold
        want = d["rule"]["credit"] - 28.3 - d["rule"]["fees_in"] - d["rule"]["fees_out"] - d["rule"]["wing_cost"] + d["rule"]["wing_value"]
        assert d["rule"]["net_btc"] == pytest.approx(want)
        # owner, 29 Dec 2026: one that was opened under a later close (17:04, 17:09) moves to 16:55 while it is still open: same strikes, size and target
        moved = {**d, "close_at": mp.expiry_ts(THU) - 1560, "status": "open"}
        docs[:] = [moved]
        d = await tick("night", T_CLOSE + 300)
        assert d["status"] == "open" and d["close_at"] == T_LATE == solo.end_ts(d) and all(d[k] == moved[k] for k in ("legs", "wings", "qty", "take", "spot"))
        assert solo.seat(docs, T_LATE + 180) is None                                              # the seat is free when Option Picks is filled at 17:07
        d = await tick("night", T_LATE + 6)
        assert (d["status"], d["rule"]["exit"], d["rule"]["exit_ts"]) == ("closed", "Close 16:55", T_LATE)
        # seen only after 16:55 (the bot was down): the time it opened with stays, nothing is closed at a time that has passed
        docs[:] = [{**moved, "status": "open", "close_at": mp.expiry_ts(THU) - 1560}]
        assert (await tick("night", T_LATE + 60))["close_at"] == mp.expiry_ts(THU) - 1560
        # one that was opened before 24 Dec keeps its rule: held to the settlement
        old = {**d, "hold": True, "close_at": None, "status": "open"}
        docs[:] = [old]
        d = await tick("night", T_LATE + 60)
        assert d["status"] == "open"
        d = await tick("night", T_EXP + 120)
        assert (d["status"], d["rule"]["exit"], d["rule"]["settle"]) == ("closed", "Settle 17:30", 45100.0) and d["rule"]["exits"] == [0.0, 0.0]
    asyncio.run(go())
    # the Day Put's own rule, offline
    m2 = Market(0.08)
    m2.now = T_UP + 61
    monkeypatch.setattr(solo, "_marks", m2.marks)
    size = lambda n, jump=None: 0.444

    async def build():
        b, bad = await solo._day_put(THU, "solo_up", T_UP, 45000.0, m2.prods, size)                # 0.5% below 45,000 = 44,775: neither of the two nearest strikes (44,800, 44,600) has a price
        assert b is None and bad == "no listed put with a price within 0.6% of $44,775"
        m2.set("P-BTC-44800", (0, 240.0))
        assert (await solo._day_put(THU, "solo_up", T_UP, 45000.0, m2.prods, size))[1].startswith("no lower put with a price for the wing")      # never without the wing
        m2.set("P-BTC-43400", (0, 260.0))
        assert (await solo._day_put(THU, "solo_up", T_UP, 45000.0, m2.prods, size))[1] == "the wing costs more than the put pays"
        m2.set("P-BTC-43400", (0, 40.0))
        b, bad = await solo._day_put(THU, "solo_up", T_UP, 45000.0, m2.prods, size)
        assert bad is None and b["legs"] == [("P-BTC-44800", 44800.0, "P")] and b["wings"][0]["k"] == 43400.0 and b["wings"][0]["qty"] == 0.444
        m2.now = T_RANGE + 61
        m2.set("P-BTC-44600", (0, 190.0)); m2.set("P-BTC-43600", (0, 45.0)); m2.set("P-BTC-43800", (0, 50.0))
        b, _ = await solo._day_put(THU, "solo_range", T_RANGE, 45000.0, m2.prods, size)             # 0.6% below 45,000 = 44,730 -> 44,800 (70 away; 44,600 is 130 away); the wing 3% of 45,000 lower = 43,450 -> 43,400
        assert b["legs"][0][1] == 44800.0 and b["wings"][0]["k"] == 43400.0 and b["wings"][0]["qty"] == 0.444
        far = {s: p for s, p in m2.prods.items() if p["k"] not in (44400.0, 44600.0, 44800.0, 45000.0)}      # nothing within 0.6% of 45,000 from 44,775
        assert (await solo._day_put(THU, "solo_up", T_UP, 45000.0, far, size))[1].startswith("no listed put with a price within 0.6%")
    asyncio.run(build())


def test_live_chain_pick_and_texts():
    ch = {f"P-BTC-{k}": {"k": float(k), "type": "P", "mark": v, "bid": v - 1, "ask": v + 1} for k, v in ((45200, 400.0), (45000, 300.0), (44800, 240.0), (43800, 46.0), (43600, 40.0), (43400, 35.0))}
    ch["C-BTC-45000"] = {"k": 45000.0, "type": "C", "mark": 280.0}
    assert solo.day_put_pick(ch, "day_up", 45060.0) == ("P-BTC-44800", "P-BTC-43400")               # 0.5% below 45,060 = 44,835; wing 44,800 - 1,352 = 43,448
    assert solo.day_put_pick(ch, "day_range", 45060.0) == ("P-BTC-44800", "P-BTC-43400")            # 0.6% below = 44,790, nearest listed 44,800; wing 44,800 - 1,352 = 43,448
    assert solo.day_put_pick(ch, "day_up", 46000.0) is None                                         # no put within 0.6%
    assert solo.day_put_pick({k: v for k, v in ch.items() if v["k"] > 44700}, "day_up", 45300.0) == ("P-BTC-45000", "P-BTC-44800")      # nothing 3% lower listed: the lowest one, if at least 0.4% lower
    assert solo.day_put_pick({k: v for k, v in ch.items() if v["k"] > 44900}, "day_up", 45300.0) == ("P-BTC-45000", None)
    t = solo.texts("night", 55.0)
    assert "$27.5 per BTC or less (50% of the premium: 50% kept)" in t["target_text"] and "16:45" in t["exit_text"]
    assert "$11.0 per BTC or less (20% of the premium: 80% kept)" in solo.texts("down", 55.0)["target_text"] and "buy back both at 16:55 IST" in solo.texts("down")["exit_text"]
    assert solo.texts("day_up")["target_text"].startswith("None") and "wing on every lot" in solo.texts("day_range")["stop_text"]


def test_settings_validation(monkeypatch):
    pytest.importorskip("mongomock_motor")
    from mongomock_motor import AsyncMongoMockClient
    fake = AsyncMongoMockClient()["ci"]
    monkeypatch.setattr(solo, "db", fake)
    monkeypatch.setattr(mp, "db", fake)

    async def go():
        assert await solo.settings() == {"enabled": True, "capital": 4000.0, "leverage": 25.0, "lev_up": 20.0, "lev_range": 17.5, "lev_night": 12.5, "lev_down": 12.5}
        # a size saved before 30 Dec 2026: the capital stays, the old leverage of all four trades is not used any more
        await fake[solo.STATE].insert_one({"_id": "settings", "enabled": True, "capital": 8000.0, "lev_day": 12.0, "lev_night": 12.0, "lev_down": 12.0})
        assert await solo.settings() == {"enabled": True, "capital": 8000.0, "leverage": 25.0, "lev_up": 20.0, "lev_range": 17.5, "lev_night": 12.5, "lev_down": 12.5}
        for bad in ({"lev_up": 5}, {"capital": 0}, {"lev_night": "x"}, {}, {"leverage": 51}, {"leverage": "x"}):
            with pytest.raises(ValueError):
                await solo.save_settings(bad, "t")
        await solo.save_settings({"capital": 6000, "enabled": False}, "t")
        assert await solo.settings() == {"enabled": False, "capital": 6000.0, "leverage": 25.0, "lev_up": 20.0, "lev_range": 17.5, "lev_night": 12.5, "lev_down": 12.5}
        await solo.save_settings({"capital": 8000, "leverage": 6}, "t")                             # the page's one leverage: every trade keeps its part of it
        assert await solo.settings() == {"enabled": False, "capital": 8000.0, "leverage": 6.0, "lev_up": 4.8, "lev_range": 4.2, "lev_night": 3.0, "lev_down": 3.0}
        assert (await mp.settings())["capital"] == mp.DEFAULTS["capital"]                           # the Plan's settings are separate
        d = await solo.dashboard(light=True)
        assert d["settings"]["enabled"] is False and d["ticket"] is None and d["journal"] == [] and len(d["trades"]) == 4 and len(d["rules"]) == 7
    asyncio.run(go())


def test_running_view_for_the_board():
    d = doc("day_up", THU, "open", T_UP, wings=[{"k": 43600.0, "type": "P", "qty": 0.4}])
    d["rule"].update(pnl_now=12.5)
    v = solo.running_view(d, T_UP + 600)
    assert (v["name"], v["trade"], v["to"], v["end_ts"], v["end_word"], v["lots"], v["pnl"]) == ("One Trade Plan", "Day Put: Up", "/solo-plan", T_CLOSE, "buy back", 400, 12.5)
    assert v["title"] == "Day Put: Up: 44,000 put sold, wing 43,600" and "It holds the seat" in v["do"] and v["progress"] is None
    s = doc("down", THU, "open", T_NIGHT)
    s["rule"].update(credit=50.0, take_at=10.0, cost_now=30.0)
    v = solo.running_view(s, T_NIGHT + 600)
    assert v["end_ts"] == T_LATE and v["end_word"] == "buy back" and "buy back at 16:55" in v["do"] and v["progress"] == pytest.approx(0.5) and "$10.0 per BTC or less (now $30.0)" in v["do"]


def test_the_board_and_the_menu_know_the_solo_plan():
    import inspect
    import board
    import ui_prefs
    assert board.LINK[board.SOLO] == solo.LINK == "/solo-plan" and "/solo-plan" in ui_prefs.PAGES
    src = inspect.getsource(board._build)
    for w in ("solo.decision(", "solo.running_view(", "solo.figures(", '"solo":'):
        assert w in src, w
    assert board.coming.__code__.co_names.count("solo") == 0                                      # the board's own list of entries is untouched: the plan's rows are merged in beside it


def test_the_name_changed_and_nothing_else():
    """Owner, 23 Dec 2026: "Solo Plan" became "One Trade Plan". The address, the collections, the checks and the table stay. Sizes: owner, 1 Jan 2027; the version is Five Shield (1 Jan 2027)."""
    assert solo.SOLO == "One Trade Plan" and solo.NAME.startswith("One Trade Plan") and solo.LINK == "/solo-plan"
    assert (solo.COLL, solo.EVENTS, solo.STATE) == ("solo_trades", "solo_events", "solo_state")
    assert solo.DEFAULTS == {"enabled": True, "capital": 4000.0, "leverage": 25.0, "lev_up": 20.0, "lev_range": 17.5, "lev_night": 12.5, "lev_down": 12.5}
    assert solo.TABLE == {"night": {"Up": None, "Range": "night", "Down": "down"}, "up": {"Up": "day_up", "Range": None, "Down": None}, "range": {"Up": None, "Range": "day_range", "Down": None}}
    assert {k: (v["take"], v["hold"]) for k, v in solo.KINDS.items()} == {"night": (0.5, False), "down": (0.8, False), "day_up": (None, False), "day_range": (None, False)}
    assert (solo.FALL, solo.NEAR, solo.WINGS, solo.WING_MIN) == (-0.02, 0.006, {"day_up": 0.03, "day_range": 0.03}, 0.004)
    assert (solo.VERSION, solo.FULL, solo.WILD, solo.HIGH, solo.HIGH_H, solo.HALF, solo.CHEAP, solo.LIMIT, solo.JUMP) == ("Five Shield", "One Trade Plan: Five Shield", 70.0, -0.01, 72, 0.5, 0.001, 0.10, 0.10)
    for text in solo.RULES + [p["do"] + p["dont"] for p in solo.PLAYBOOK]:
        assert "Solo" not in text and "Market Plan" not in text                                   # the rules never named the plan or the retired strategies


at_dt = lambda *a: datetime(*a, tzinfo=mp.IST)


def test_next_check_for_the_dashboard():
    n = solo.next_check(at_dt(2026, 12, 23, 18, 0))                                               # Wednesday evening: tonight's 23:30 check
    assert (n["check"], n["label"], n["ts"]) == ("night", "23:30 check", T_NIGHT) and n["entry_ist"].endswith("23:30")
    assert solo.next_check(at_dt(2026, 12, 24, 10, 0))["check"] == "range"                         # Thursday 10:00: the 12:30 check is next
    fri = solo.next_check(at_dt(2026, 12, 25, 13, 0))                                              # Friday after 12:30: no Saturday expiry, so the next check is Saturday 23:30
    assert fri["check"] == "night" and fri["entry_ist"].startswith("Sat")


def test_paper_only():
    import inspect
    for mod in (solo, solocalc):
        src = inspect.getsource(mod)
        for word in ("place_order", "api_key", "api-key", "private_key", "/v2/orders", "broker_keys", "delta_broker"):
            assert word not in src, (mod.__name__, word)


# ---------------------------------------------------------------- the Lot Calculator's Solo Plan tab
def test_calculator_day_put():
    r = solocalc.calc({"trade": "day_up", "capital": 4000, "leverage": 5, "price": 45000, "put": 300, "put_strike": 45000, "put_wing": 40, "put_wing_strike": 43600}, date(2026, 12, 23))
    fee = lambda px: min(0.0001 * 45000, 0.035 * px) * 1.18
    need = 45000 / 5 + 2 * fee(300) + 40 + 2 * fee(40)
    jump = 1400 - 260 + fee(300) + fee(40)                                                       # a 10% fall ends below the wing: the gap less the credit, entry fees in
    assert r["ok"] and r["name"] == "Day Put: Up" and r["lev_lots"] == math.floor(4000 * 0.998 / need / 0.001) == 440
    assert r["lots"] == r["paper_lots"] == r["limit_lots"] == math.floor(400 / jump / 0.001) == 348 and r["jump_loss"] == pytest.approx(jump * 0.348, abs=0.01) and r["jump_loss"] <= 400
    assert [(l["side"], l["strike"], l["lots"]) for l in r["legs"]] == [("SELL", 45000.0, 348), ("BUY", 43600.0, 348)] and r["wing_full"] and r["max_loss_capped"]
    assert r["credit"] == pytest.approx(260 * 0.348) and r["best"] == pytest.approx((260 - fee(300) - fee(40)) * 0.348, abs=0.01)
    worst = (260 - 1400 - fee(300) - fee(40) - 2 * fee(5000)) * 0.348                              # below the wing: the gap between the strikes less the credit, and the fees
    assert r["max_loss"] == pytest.approx(worst, abs=0.01) and -0.11 < r["max_loss"] / 4000 < -0.10      # the two fees of closing come on top of the limit
    sc = {s["key"]: s for s in r["scenarios"]}
    assert sc["m-10"]["pnl"] == sc["max"]["pnl"] == r["max_loss"] and sc["m-1"]["pnl"] == pytest.approx((260 - 450 - fee(300) - fee(40) - fee(450)) * 0.348, abs=0.01)
    assert "take" not in sc and sc["bt_worst"]["pnl"] == pytest.approx(-292.53, abs=0.01)      # the backtest's worst Day Put: Up: the same $4,000 and the same limit
    assert r["curve"][0]["pnl"] == pytest.approx(r["max_loss"], abs=0.01) and r["curve"][-1]["pnl"] == r["best"] and r["breakeven"] == [44740.0]
    miss = solocalc.calc({"trade": "day_range", "capital": 4000, "price": 45000, "put": 240})
    assert not miss["ok"] and miss["leverage"] == 17.5 and any("never sold without its wing" in x for x in miss["missing"])


def test_calculator_strangles():
    base = {"capital": 4000, "price": 45000, "put": 30, "call": 25, "put_strike": 43200, "call_strike": 46800, "put_wing": 2, "put_wing_strike": 42800, "put_wing_share": 1.0,
            "call_wing": 2, "call_wing_strike": 47200, "call_wing_share": 0.5}
    n = solocalc.calc({"trade": "night", **base}, date(2026, 12, 23))
    fee = lambda px: min(0.0001 * 45000, 0.035 * px) * 1.18
    up = 2700 - 0.5 * 2300 - (55 - 3) + fee(30) + fee(25) + fee(2) * 1.5                            # the call side: its wing covers half the lots, so it loses more than the put side
    assert n["ok"] and n["leverage"] == 12.5 and n["take"] == 0.5 and n["end"] == "16:45" and not n["wing_full"] and not n["max_loss_capped"]
    assert n["lots"] == n["paper_lots"] == n["limit_lots"] == math.floor(400 / up / 0.001) == 266 and n["lev_lots"] > 500
    assert [l["lots"] for l in n["legs"]] == [n["lots"], n["lots"], n["lots"], n["lots"] // 2]
    q = n["lots"] * 0.001
    sc = {s["key"]: s for s in n["scenarios"]}
    assert sc["take"]["pnl"] == pytest.approx((55 * 0.5 - 3 - (fee(30) + fee(25) + fee(2) * 1.5) - fee(15) - fee(12.5)) * q, abs=0.01)      # half the premium kept, the wings counted at $0
    assert sc["m-10"]["pnl"] == pytest.approx((52 - (2700 - 2300) - (fee(30) + fee(25) + fee(2) * 1.5) - fee(2700) - fee(2300)) * q, abs=0.01)      # the put side has a full wing
    assert sc["m10"]["pnl"] < sc["m-10"]["pnl"] and n["breakeven"] == [43148.0, 46852.0]            # the call wing covers half the lots only
    d = solocalc.calc({"trade": "down", **base, "call_wing_share": 1.0}, date(2026, 12, 23))
    assert d["leverage"] == 12.5 and d["take"] == 0.8 and d["end"] == "16:55" and d["wing_full"] and d["max_loss_capped"] and d["lots"] == d["lev_lots"] < d["limit_lots"]      # both wings on all the lots: now the leverage is the smaller one
    assert {s["key"]: s for s in d["scenarios"]}["take"]["label"] == "Target reached: 80% of the premium kept"
    bare = solocalc.calc({"trade": "night", "capital": 4000, "price": 45000, "put": 30, "call": 25})
    assert bare["ok"] and not bare["hedged"] and any("No wing price typed" in w["text"] for w in bare["warnings"])
    assert not solocalc.calc({"trade": "night", "capital": 50, "leverage": 1, "price": 45000, "put": 30, "call": 25})["ok"]      # too small for one lot


def test_calculator_next_entry():
    wed = datetime(2026, 12, 23, 11, 0, tzinfo=mp.IST)
    assert solocalc.next_entry("night", wed) == (THU, datetime(2026, 12, 23, 23, 30, tzinfo=mp.IST)) and solocalc.next_entry("down", wed)[0] == THU
    assert solocalc.next_entry("day_up", wed) == (date(2026, 12, 23), datetime(2026, 12, 23, 9, 30, tzinfo=mp.IST))      # today's expiry until 16:45
    assert solocalc.next_entry("day_range", datetime(2026, 12, 23, 17, 0, tzinfo=mp.IST))[0] == THU
    fri = datetime(2026, 12, 25, 18, 0, tzinfo=mp.IST)
    assert solocalc.next_entry("night", fri)[0] == date(2026, 12, 27) and solocalc.next_entry("day_range", fri)[0] == date(2026, 12, 27)      # never a Saturday expiry; Sunday trades
    assert [solocalc.default_leverage(k) for k in ("day_up", "day_range", "night", "down")] == [20.0, 17.5, 12.5, 12.5]


def test_the_sizes_and_the_easy_rule():
    """Owner, 1 Jan 2027: the page's one leverage is the highest a trade may use, each takes its part of it; the loss limit sets the lots. Owner, 25 Dec 2026: "rule also to be show clear easy to understand"."""
    assert [solo.DEFAULTS[k] for k in solo.LEV_KEYS] == [solo.BACKTEST[k] for k in solo.LEV_KEYS] == [20, 17.5, 12.5, 12.5] and solo.size_text(solo.DEFAULTS) == "$4,000, lots set by its loss limit"
    from pathlib import Path
    import re
    src = Path(__file__).resolve().parents[2] / "frontend/src/lib/sizing.js"
    if src.exists():                                                                              # the page works the same parts out by itself
        js = {k: float(v) for k, v in re.findall(r"(\w+): ([\d.]+)", re.search(r"SOLO_SHARE = \{(.*?)\}", src.read_text()).group(1))}
        assert js == {k: solo.SHARES[v["lev"]] for k, v in solo.KINDS.items()} and f"SOLO_LIMIT = {solo.LIMIT:g}, SOLO_JUMP = {solo.JUMP:g};" in src.read_text()
    cards = {t["kind"]: t for t in solo.trade_cards()}
    assert {k: (t["time"], t["close"], t["take"]) for k, t in cards.items()} == {"night": ("23:30", "16:45", 0.5), "down": ("23:30", "16:55", 0.8), "day_up": ("09:30", "16:45", None), "day_range": ("12:30", "16:45", None)}
    for k, t in cards.items():                                                                   # the short text says the same strikes as the full rule
        assert set(t["short"]) == {"sell", "wing"} and ("4%" in t["short"]["sell"] if t["nlegs"] == 2 else "3%" in t["short"]["wing"]) and t["lev"] in solo.LEV_KEYS
    assert "0.6% below" in cards["day_range"]["short"]["sell"] and "0.5% below" in cards["day_up"]["short"]["sell"] and "more than 2%" in cards["day_up"]["short"]["sell"]


def test_the_target_as_a_waiting_buy_order(monkeypatch):
    """Owner, 25 Dec 2026: the target price of each sold option, to place on Delta right after selling."""
    assert (solo.order_price(55.74, 0.8), solo.order_price(76.08, 0.8), solo.order_price(48.0, 0.5), solo.order_price(0.3, 0.8), solo.order_price(50.0, None)) == (11.1, 15.2, 24.0, 0.1, None)
    pytest.importorskip("mongomock_motor")
    from mongomock_motor import AsyncMongoMockClient
    import fundmgr
    import myalerts
    fake = AsyncMongoMockClient()["ci"]
    monkeypatch.setattr(fundmgr, "db", fake)
    s = {**doc("down", THU, "open", T_NIGHT), "legs": [["P-X", 47600.0, "P", None, None], ["C-X", 51400.0, "C", None, None]], "settings": {"capital": 4000.0, "leverage": 10.0}, "spot": 49500.0}
    s["rule"].update(fills=[55.74, 76.08])

    async def go():
        await fake[solo.COLL].insert_one(s)
        a = await fundmgr.solo_live(0)
        await fake[solo.COLL].update_one({"_id": s["_id"]}, {"$set": {"take": None}})
        return a[0], (await fundmgr.solo_live(0))[0]
    t, day_put = asyncio.run(go())
    lines = dict(myalerts.trade_events([t], T_NIGHT + 60)[0][3])
    assert lines["Buy-back order, put 47,600"] == "$11.1 (sold at $55.7)" and lines["Buy-back order, call 51,400"] == "$15.2 (sold at $76.1)" and lines["How"].endswith("your price / 5")
    assert not any("order" in k for k, _ in myalerts.trade_events([day_put], T_NIGHT + 60)[0][3])      # a Day Put has no target: no order


# ---------------------------------------------------------------- Five Shield (owner, 1 Jan 2027; its first four rules are Four Shield, 31 Dec 2026)
def test_four_shield_decisions():
    D = solo.decide
    assert D("night", "Down", dvol=70.0)[:2] == (None, "wild") and D("up", "Up", dvol=70.0)[:2] == (None, "wild") and "70.0 (70 or more)" in D("night", "Range", dvol=70.0)[2]      # rule 1
    assert D("night", "Down", dvol=69.99)[0] == "down" and D("range", "Range", dvol=95.0)[0] == "day_range"                      # the Range put may trade in a wild market
    assert D("night", "Down", dvol=50, pay=0.00099)[:2] == (None, "cheap") and "0.099%" in D("night", "Down", pay=0.00099)[2] and D("night", "Down", pay=0.001)[0] == "down"      # rule 4
    assert D("up", "Up", pay=0.0)[0] == "day_up"                                                  # a Day Put has no such line
    P = solo.part_of
    assert [P("day_up", x) for x in (0.0, -0.0099, -0.01, -0.05, None)] == [0.5, 0.5, 1.0, 1.0, 0.5] and P("day_range", 0.0) == 0.5 and P("night", 0.0) == P("down", None) == 1.0      # rule 3
    assert solo.pay_of([30.0, 25.0], 45000.0) == pytest.approx((30 - 0.3 + 25 - 0.25) / 45000) and solo.pay_of([30.0, None], 45000.0) is None and solo.pay_of([], 45000.0) is None
    c = {**solo.DEFAULTS}
    full = {"kind": "day_up", "spot": 45000.0, "nlegs": 1}
    assert solo.row_qty(c, full) == pytest.approx(1.777) and solo.row_qty(c, {**full, "part": 0.5}) == pytest.approx(0.888) and solo.row_qty(c, {"kind": "down", "spot": 45000.0, "nlegs": 2, "part": 1.0}) == pytest.approx(0.555)      # no loss known: the leverage
    assert solo.row_qty(c, {**full, "jump": 1250.0}) == pytest.approx(0.32) and solo.row_qty(c, {**full, "jump": 1250.0, "part": 0.5}) == pytest.approx(0.16) and solo.row_qty(c, {**full, "jump": -5.0}) == pytest.approx(1.777)      # rule 5


def test_four_shield_in_the_next_checks():
    r, _ = rows(-0.08, dvol=71.2)                                                                  # wild: no strangle tonight
    assert (r[0]["state"], r[0]["reason"], r[0]["pick"]) == ("no", "wild", None) and "71.2" in r[0]["why"]
    r, _ = rows(0.01, dvol=71.2)
    assert r[0]["reason"] == "wild" and (r[2]["state"], r[2]["pick"], r[2]["seat_note"]) == ("run", "day_range", None)            # nobody took the seat at night, so the Range put is certain
    r, _ = rows(0.01, pays={T_NIGHT: 0.0007})
    assert (r[0]["state"], r[0]["reason"]) == ("no", "cheap") and r[2]["seat_note"] is None and r[0]["pay"] == 0.0007
    r, _ = rows(0.08, high=1.005)                                                                  # 0.5% below the 3-day high
    assert r[1]["part"] == 0.5 and r[1]["half_note"] == solo.HALF_NOTE and r[1]["why"].endswith(solo.HALF_NOTE) and rows(0.08)[0][1]["part"] == 1.0
    r, _ = rows(-0.08, dvol=None)                                                                  # no index: the bot will not trade, so the page never says TRADE
    assert r[0]["state"] == "unknown" and "cannot be read" in r[0]["why"] and rows(0.01, dvol=None)[0][2]["state"] == "run"
    now = {x["key"]: x for x in solo.shields_now(58.2, 45200.0, 45000.0, 0.0008)}
    assert list(now) == ["wild", "cover", "high", "cheap", "limit"] and now["limit"]["ok"] and (now["wild"]["ok"], now["high"]["ok"], now["cheap"]["ok"]) == (True, False, False) and "half the lots" in now["high"]["now"]
    assert [x["ok"] for x in solo.shields_now(None, None, 45000.0)] == [None, True, None, None, True] and solo.shields_now(70.0, 50000.0, 45000.0)[0]["ok"] is False


def test_four_shield_engine(monkeypatch):
    """The practice bot itself: wild and cheap nights are skipped, a Day Put near the high sells half, and a missing index means no trade."""
    async def one(m, check, now_ts, cfg=CFG):
        m.now = now_ts
        return await solo.check_step(THU, check, now_ts, [], cfg)
    for dvol, status in ((70.0, "no trade"), (69.9, "open")):
        m = Market(-0.08); m.dvol = dvol
        strangle_marks(m); engine(monkeypatch, m)
        d = asyncio.run(one(m, "night", T_NIGHT + 61))
        assert d["status"] == status and d["dvol"] == dvol and (status == "open" or d["reason"] == "wild")
    assert d["pay"] == pytest.approx((30 - 0.3 + 25 - 0.25) / 45000) and d["version"] == "Five Shield" and d["part"] == 1.0
    m = Market(-0.08); strangle_marks(m); m.set("P-BTC-43200", (0, 20.0)); engine(monkeypatch, m)      # 20 + 25 less 1% = 44.55 = 0.099% of 45,000
    d = asyncio.run(one(m, "night", T_NIGHT + 61))
    assert (d["status"], d["reason"]) == ("no trade", "cheap") and "legs" not in d and d["pay"] == pytest.approx(44.55 / 45000)
    for high, qty in ((45400.0, 0.173), (45500.0, 0.347), (None, 0.173)):
        m = Market(0.08); m.high = high; day_put_marks(m); engine(monkeypatch, m)
        if high is None:                                                                          # the 3-day high cannot be read: wait five minutes, then half
            assert "status" not in asyncio.run(one(m, "up", T_UP + 61))
        d = asyncio.run(one(m, "up", T_UP + (301 if high is None else 61)))
        assert d["status"] == "open" and d["qty"] == pytest.approx(qty) and d["wings"][0]["qty"] == d["qty"] and d["part"] == (0.5 if qty < 0.2 else 1.0) and d["jump"] * d["qty"] <= 400 * d["part"], high
    m = Market(-0.08); m.dvol = None; strangle_marks(m); engine(monkeypatch, m)
    assert "status" not in asyncio.run(one(m, "night", T_NIGHT + 61))
    d = asyncio.run(one(m, "night", T_NIGHT + 301))
    assert d["status"] == "skipped" and "volatility index" in d["why"]


def test_four_shield_prices(monkeypatch):
    """The index at a check is the last full hour, never the running one; the 3-day high is the hourly closes of 72 hours."""
    import sources

    class R:
        def json(self):
            return {"result": {"data": [[(T_NIGHT - 7200) * 1000, 60, 61, 59, 60.5], [(T_NIGHT - 3600) * 1000, 60, 62, 60, 61.5], [T_NIGHT * 1000, 61, 80, 61, 79.0]]}}

    async def get(url, headers=None, params=None):
        assert url.startswith("https://www.deribit.com/api/v2/public/")
        return R()

    async def candles(sym, res, s, e):
        assert (sym, res) == ("BTCUSD", "1h")
        return {k: (99999.0 if k in (T_NIGHT, T_NIGHT - 73 * 3600) else 47000.0 if k == T_NIGHT - 3600 * 50 else 45000.0) for k in range(T_NIGHT - 75 * 3600, T_NIGHT + 1, 3600)}
    monkeypatch.setattr(sources, "http_get", get)
    monkeypatch.setattr(mp, "_candles", candles)
    solo._DV.clear()
    assert asyncio.run(solo._dvol(T_NIGHT)) == 61.5 and asyncio.run(solo._high(T_NIGHT)) == 47000.0
    solo._DV.clear()
    assert asyncio.run(solo._dvol(T_NIGHT + 9 * 3600)) is None                                    # older than six hours: not used
    solo._DV.clear()


def test_four_shield_is_the_same_word_on_the_page():
    from pathlib import Path
    src = Path(__file__).resolve().parents[2] / "frontend/src"
    if src.exists():
        assert f'ONE_V = "{solo.VERSION}"' in (src / "lib/names.js").read_text()
        for f in ("pages/SoloPlan.jsx", "components/desk/OneSize.jsx", "components/desk/RuleEasy.jsx", "pages/LotCalculator.jsx"):
            assert "Safer 2" not in (src / f).read_text(), f
    assert len(solo.SHIELDS) == 5 and "Four Shield" not in json.dumps([solo.KINDS, solo.RULES, solo.PLAYBOOK, solo.SHIELDS, solo.BACKTEST, solo.NAME]) and len(solo.RULES) == 7 and "Safer 2" not in json.dumps([solo.KINDS, solo.RULES, solo.PLAYBOOK, solo.SHORT, solo.TITLE, solo.SHIELDS, solo.BACKTEST])


def test_four_shield_calculator():
    base = {"trade": "day_up", "capital": 4000, "leverage": 8, "price": 45000, "put": 300, "put_strike": 44800, "put_wing": 40, "put_wing_strike": 43400}
    a, b = solocalc.calc(base, date(2026, 12, 31)), solocalc.calc({**base, "part": 0.5}, date(2026, 12, 31))
    assert a["part"] == 1.0 and b["part"] == 0.5 and b["lots"] == a["lots"] // 2 and b["max_loss"] == pytest.approx(a["max_loss"] / 2, rel=0.01) and b["paper_lots"] == b["limit_lots"] and b["jump_loss"] <= 200 and a["jump_loss"] <= 400
    s = {"trade": "down", "capital": 4000, "price": 45000, "put": 20, "call": 15, "put_strike": 43200, "call_strike": 46800, "part": 0.5}
    c = solocalc.calc(s, date(2026, 12, 31))
    assert c["part"] == 1.0 and any("The rule skips this trade" in w["text"] for w in c["warnings"]) and not any("skips" in w["text"] for w in solocalc.calc({**s, "put": 40}, date(2026, 12, 31))["warnings"])


def test_five_shield_loss_limit(monkeypatch):
    """Rule 5: the lots at which a 10% jump costs at most 10% of the capital, from the trade's own strikes, protection, premium and entry fees."""
    J = solo.jump_loss
    assert J(45000.0, [("P", 44800.0)], [("P", 43400.0, 1.0)], 150.0) == 1250.0                    # 40,500: 4,300 - 2,900 - 150; the gap is all it can lose
    assert J(45000.0, [("P", 44800.0)], [("P", 43400.0, 1.0)], 150.0, 0.30) == 1250.0               # a deeper fall costs the same
    assert J(45000.0, [("P", 43200.0), ("C", 46800.0)], [("P", 42800.0, 1.0)], 50.0) == pytest.approx(2650.0)      # no call wing: 49,500 - 46,800 - 50
    assert J(45000.0, [("P", 43200.0), ("C", 46800.0)], [("C", 47200.0, 0.25)], 50.0) == pytest.approx(2650.0) and J(45000.0, [("C", 60000.0)], (), 20.0) == -20.0
    Q = solo.trade_qty
    assert Q(4000.0, 25.0, 45000.0, 1, 1.0, 1250.0) == pytest.approx(0.32) and Q(4000.0, 2.0, 45000.0, 1, 1.0, 1250.0) == pytest.approx(0.177)      # the smaller one counts
    assert Q(4000.0, 25.0, 45000.0, 2, 1.0, 2650.0) == pytest.approx(0.15) and Q(100000.0, 25.0, 45000.0, 2, 1.0, 2650.0) == pytest.approx(3.773) and Q(100.0, 25.0, 45000.0, 1, 1.0, 1e6) == 0.0
    for t in solo.backtest_data()["trades"]:
        for lev in (3.0, 10.0, 25.0, 50.0):
            c = solo.with_levs({"capital": 10000.0, "leverage": lev})
            assert solo.row_qty(c, t) * t["jump"] <= 1000.0 * t["part"] + 1e-6, t["day"]
        assert t["moves"][3] == t["jump"] and t["moves"] == sorted(t["moves"])
    m = Market(-0.08); strangle_marks(m)                                                            # tonight's shape without wings on the market: both sides open, so few lots
    for k in range(41000, 49001, 200):
        if k not in (43200, 46800):
            m.steps.pop(f"P-BTC-{k}", None); m.steps.pop(f"C-BTC-{k}", None)
    engine(monkeypatch, m)
    m.now = T_NIGHT + 61
    d = asyncio.run(solo.check_step(THU, "night", m.now, [], CFG))
    assert d["status"] == "open" and not d["wings"] and d["qty"] == pytest.approx(0.151) and 380 < d["jump"] * d["qty"] <= 400 and d["settings"]["real"] == 3.4


def test_five_shield_in_the_bot_check():
    """The Option Bot's own second look: a trade with more lots than the loss limit allows is flagged, written apart from solo.py."""
    import optbot as ob
    legs = [{"side": "BUY", "type": "P", "k": 43400.0, "lots": 320, "rule": 41.0}, {"side": "SELL", "type": "P", "k": 44800.0, "lots": 320, "rule": 198.0}]
    t = {"legs": legs, "spot": 45000.0}
    assert ob.worst_jump(t, {"qty": 0.32}) == pytest.approx((1400 - 198 + 41) * 0.32) and ob.worst_jump(t, {"qty": None}) is None
    half = [{**legs[0], "lots": 160}, legs[1]]
    assert ob.worst_jump({"legs": half, "spot": 45000.0}, {"qty": 0.32}) == pytest.approx((4300 - 0.5 * 2900 - 198 + 20.5) * 0.32)


def test_records_follow_the_loss_limit():
    """Bug found on 1 Jan 2027: the Records tab got no jump figure, so it showed finished trades at the full 12.5x. Every finished trade now carries it, also the ones made before."""
    row = lambda spot, credit, wing, legs, wings: {"expiry": "2026-12-31", "spot": spot, "jump": None, "credit_per_btc": credit, "wing_cost_btc": wing, "part": 1, "kind": "down", "nlegs": 2,
                                                   "legs": [dict(type=t, strike=k, fill=f) for t, k, f in legs], "wings": [dict(type=t, strike=k, share=s) for t, k, s in wings]}
    # the trade of 30 Dec 23:30: BTC 48,388 + 10% = 53,226.8; the 50,400 call costs 2,826.8, the 50,800 call on 11.7% of the lots gives 283.9 back; $47.53 in, $4.67 for the wings, $1.96 fees
    a = row(48388.0, 47.53, 4.6655, [("P", 46400.0, 27.9), ("C", 50400.0, 19.63)], [("P", 46000.0, 0.136), ("C", 50800.0, 0.117)])
    fee = 1.18 * 0.035 * (27.9 + 19.63)
    want = 2826.8 - 0.117 * 2426.8 - 47.53 + 4.6655 + fee
    assert solo.shown_jump(a) == pytest.approx(want, abs=0.01)
    q = solo.row_qty({**solo.DEFAULTS, "capital": 8000.0}, {**a, "jump": solo.shown_jump(a)})
    assert q * want <= 800 < (q + 0.001) * want and q == pytest.approx(0.320, abs=0.002) and -206 < -635.8792 * q < -200
    assert solo.shown_jump({**a, "jump": 5.0}) == 5.0 and solo.shown_jump({"jump": None, "legs": []}) is None                 # what the trade stored itself is never replaced


def test_the_records_tab_gets_the_jump(monkeypatch):
    from mongomock_motor import AsyncMongoMockClient
    fake = AsyncMongoMockClient()["cj"]
    monkeypatch.setattr(solo, "db", fake); monkeypatch.setattr(mp, "db", fake)

    async def go():
        base = dict(market="Up", chg30=0.08, spot=45000.0, wings=[{"k": 43400.0, "type": "P", "qty": 0.4, "sym": "P-W", "share": 1.0}])
        new = doc("day_up", THU, "closed", at(2026, 12, 24, 9, 30), at(2026, 12, 24, 16, 45), **base, jump=1111.0)
        old = {**doc("day_up", date(2026, 12, 25), "closed", at(2026, 12, 25, 9, 30), at(2026, 12, 25, 16, 45), **base)}
        for d in (new, old):
            d["rule"].update(fills=[200.0], credit=200.0, credit_usd=80.0, wing_cost=40.0, net_usd=10.0)
            await fake[solo.COLL].insert_one(d)
        j = {x["id"]: x for x in (await solo.dashboard(light=True))["journal"]}
        assert len(j) == 2 and j[new["_id"]]["jump"] == 1111.0
        assert j[old["_id"]]["jump"] > 0 and j[old["_id"]]["qty"] == 0.4                                                       # the stored size is untouched
    asyncio.run(go())
