"""System Audit (owner, 25 Dec 2026): the same rule in every part of the site, the to-do list, the backup mark, and that the report only reads."""
import asyncio
import os
from datetime import date, datetime, timedelta, timezone

import pytest

pytest.importorskip("mongomock_motor")
from mongomock_motor import AsyncMongoMockClient  # noqa: E402

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "test_db")
run = lambda c: asyncio.new_event_loop().run_until_complete(c)
IST = timezone(timedelta(hours=5, minutes=30))


@pytest.fixture()
def sa(monkeypatch):
    import autotrade
    import datahealth
    import optbot
    import straddle
    import sysaudit
    db = AsyncMongoMockClient()["t"]
    for m in (sysaudit, optbot, straddle, autotrade, datahealth):
        monkeypatch.setattr(m, "db", db)
    sysaudit._BT.update(at=0.0, v=None)
    sysaudit.T_DB = db
    return sysaudit


def test_every_part_of_the_site_uses_the_same_rule(sa):
    c = sa.rule_checks()
    assert len(c) == 6 and all(x["status"] == "OK" for x in c), c
    t = sa.timetable(date(2026, 12, 26))
    assert [sa._hm(t[k]) for k in ("solo_day", "solo", "fly", "entry", "fill", "settle")] == ["16:45", "16:55", "17:30", "17:02", "17:03", "17:30"]


@pytest.mark.parametrize("mod,name,value,check", [("sigcheck", "PUT_MIN", 16.0, "Option Picks price checks"), ("closing", "BALANCE_MIN", 0.2, "Option Picks price checks"), ("optpicks", "WING", 0.02, "Option Picks price checks"),
                                                  ("board", "PICKS_AT", (17, 10), "Option Picks entry time"), ("closing", "SELL", 1440, "Option Picks entry time"), ("satpaper", "VOL_SHARE", 0.5, "When the Saturday Fly trades"), ("satpaper", "FAIR_LINE", 0.6, "When the Saturday Fly trades"), ("satpaper", "VERSION", "x", "When the Saturday Fly trades"),
                                                  ("solo", "LATE", 1260, "Last close of the two other strategies"), ("satpaper", "LATE", 1260, "Last close of the two other strategies")])
def test_a_rule_changed_in_one_place_only_is_found(sa, monkeypatch, mod, name, value, check):
    monkeypatch.setattr(__import__(mod), name, value)
    c = {x["name"]: x["status"] for x in sa.rule_checks()}
    assert c[check] == "FAIL"
    if name == "LATE":
        assert c["Backtests follow today's rules"] == "FAIL"


def test_the_newest_rule_change_is_the_rule_that_runs(sa):
    now = sa.rule_now()
    last = {k: next(x for d, s, x in sa.RULES if s == k) for k in ("solo", "optpicks", "fly")}
    assert "17:03" in last["optpicks"] and "three price checks" in last["optpicks"] and "17:03" in now["optpicks"] and "three price checks" in now["optpicks"] and "no stop" in now["optpicks"]
    four = [x for d, s, x in sa.RULES if (d, s) == ("2026-12-31", "solo")]
    assert len(four) == 4 and all(x.startswith(f"Four Shield, rule {i + 1}:") for i, x in enumerate(four)) and "70 or more" in now["solo"] and "0.10%" in now["solo"] and "3-day high" in now["solo"] and "16:55" in now["solo"] and any("8x Day Put: Up, 10x Day Put: Range, 5x both strangles" in x for d, s, x in sa.RULES if (d, s) == ("2026-12-30", "solo"))
    five = [x for d, s, x in sa.RULES if (d, s) == ("2027-01-01", "solo")]
    assert len(five) == 2 and all(x.startswith("Five Shield") for x in five) and any("0.6% below" in x for x in five) and any("10%" in x for x in five) and "10%" in now["solo"]
    assert "Fair Premium" in last["fly"] and "70% of the volatility index" in last["fly"] and "70% of the volatility index" in now["fly"] and any("25x instead of 13x" in x for d, s, x in sa.RULES if (d, s) == ("2027-01-01", "fly")) and "volatile week" in now["fly"] and "17:30" in now["fly"] and "17:04" not in now["fly"]
    assert [d for d, _, _ in sa.RULES] == sorted((d for d, _, _ in sa.RULES), reverse=True)


def test_an_open_trade_that_overlaps_is_found(sa):
    import solo
    late = lambda hm: int(datetime(2026, 12, 25, *hm, tzinfo=IST).timestamp())
    assert run(sa.open_trade_check(0))["status"] == "OK"

    async def go(end):
        await sa.db[solo.COLL].delete_many({})
        await sa.db[solo.COLL].insert_one({"status": "open", "name": "Down Strangle", "expiry": "2026-12-25", "end": end})
        return await sa.open_trade_check(0)
    import unittest.mock as um
    with um.patch.object(solo, "end_ts", lambda d: d["end"]):
        assert run(go(late((16, 55))))["status"] == "OK"
        assert run(go(late((17, 9))))["status"] == "FAIL"


def test_backup_mark(sa):
    now = datetime(2026, 12, 25, 12, tzinfo=timezone.utc)
    put = lambda **k: run(sa.db.ops_marks.update_one({"_id": "backup"}, {"$set": k}, upsert=True))
    assert run(sa.backup_check(now))["status"] == "WAIT"
    put(at="2026-12-25T02:30:05.000Z", bytes=4_200_000)
    c = run(sa.backup_check(now))
    assert c["status"] == "OK" and "4.2 MB" in c["detail"] and "08:00 IST" in c["detail"]
    put(at="2026-12-23T02:30:05.000Z")
    assert run(sa.backup_check(now))["status"] == "FAIL"
    put(at="2026-12-25T02:30:05.000Z", bytes=900)
    assert run(sa.backup_check(now))["status"] == "FAIL"


def base(**k):
    r = {"same_rule": [], "strategies": [], "money": {"real": [], "practice": [{"key": "fly", "done": 0, "need": 3, "demo": False}]}, "health": {"problems": []}, "server": [], "two_factor": False, "pending_users": 0}
    return {**r, **k}


def test_the_to_do_list(sa):
    fri = datetime(2026, 12, 25, 10, tzinfo=IST)
    t = sa.todo(base(), fri)
    assert [x["to"] for x in t] == ["#security", "/auto-trade"] and "tonight" in t[1]["text"]
    assert "on Friday" in sa.todo(base(), fri + timedelta(days=1))[1]["text"]
    ok = base(two_factor=True, money={"real": [], "practice": [{"key": "fly", "done": 0, "need": 3, "demo": True}]})
    assert sa.todo(ok, fri) == []
    t = sa.todo({**ok, "same_rule": [{"name": "A", "status": "FAIL", "detail": "b"}], "money": {**ok["money"], "real": ["Option Bot"]}, "health": {"problems": ["Delta"]}}, fri)
    assert [x["level"] for x in t] == ["bad", "warn", "bad"] and "Real money is ON" in t[1]["text"]


def test_the_whole_report_reads_only(sa):
    async def go():
        before = {n: await sa.db[n].count_documents({}) for n in await sa.db.list_collection_names()}
        r = await sa.report({"email": "a@b.c", "role": "admin"})
        return before, r
    _, r = run(go())
    assert {s["key"] for s in r["strategies"]} == set(sa.KEYS) and r["money"]["real"] == [] and r["two_factor"] is False
    assert r["summary"]["total"] >= r["summary"]["ok"] > 0
    bt = {s["key"]: s["backtest"] for s in r["strategies"]}
    assert bt["optpicks"]["trades"] == 494 and round(bt["optpicks"]["net"]) == 12007 and round(bt["fly"]["net"]) == 20073 and bt["fly"]["size"] == "$4,000 at 25x" and round(bt["solo"]["net"]) == 4002 and bt["solo"]["size"] == "$4,000, at most 10% lost in a 10% jump"
    e = r["afternoon"]["events"]
    assert [x["ts"] for x in e] == sorted(x["ts"] for x in e) and r["afternoon"]["from"] < e[0]["ts"] < e[-1]["ts"] < r["afternoon"]["to"]
    txt = repr(r).lower()
    assert "api_key" not in txt and "secret" not in txt and "mongodb://" not in txt


def test_the_targets_are_written_in_every_rule_and_match_the_code(sa):
    """Owner, 25 Dec 2026: the target was not shown in the rules of the Saturday Fly and the One Trade Plan."""
    import satfly
    import satpaper as sp
    import solo
    at = lambda ts: datetime.fromtimestamp(ts, IST).strftime("%H:%M")
    now, line = sa.rule_now(), next(r for r in solo.RULES if r.startswith("Target:"))
    assert (solo.KINDS["night"]["take"], solo.KINDS["down"]["take"], solo.KINDS["day_up"]["take"], solo.KINDS["day_range"]["take"]) == (0.5, 0.8, None, None)
    assert "Night Strangle 50%" in line and "Down Strangle 80%" in line and "Day Puts have no target" in line
    assert "Night Strangle 50%" in now["solo"] and "Down Strangle 80%" in now["solo"] and "no target, no stop" in now["fly"]
    assert next(r for r in satfly.RULES if r["label"] == "Target and stop")["text"].startswith("No target")
    import re
    from pathlib import Path
    src = Path(__file__).resolve().parents[2] / "frontend/src/components/desk/TradeNow.jsx"
    if src.exists():                                            # the server's image holds the backend only
        js, end = dict(re.findall(r'(night|down|day|fly|picks): \["([^"]*)"', src.read_text())), dict(re.findall(r'(night|down|day|fly|picks): \["[^"]*", "[^"]*", "([^"]*)"', src.read_text()))
        assert js == {"picks": "none", "fly": "none", "night": "50% of the premium", "down": "80% of the premium", "day": "none"}
        assert end["down"] == solo.LAST and end["fly"].endswith(at(sp.times(date(2026, 12, 26))[1] - sp.LATE)) and end["night"] == solo.KINDS["night"]["close"] == end["day"] == solo.KINDS["day_up"]["close"]


def test_the_easy_rule_of_the_fly_matches_the_code():
    """Owner, 25 Dec 2026: the rule in plain words on the page. Its numbers are compared with the code that trades."""
    import re
    from datetime import date
    from pathlib import Path
    import satfly
    import satpaper as sp
    src = Path(__file__).resolve().parents[2] / "frontend/src/components/desk/RuleEasy.jsx"
    if not src.exists():                                        # the server's image holds the backend only
        return
    fly = dict(re.findall(r'(\w+): "([^"]*)"', re.search(r"const FLY = \{(.*?)\};", src.read_text()).group(1)))
    et, st = sp.times(date(2026, 12, 26))
    at = lambda ts: datetime.fromtimestamp(ts, IST).strftime("%A %H:%M")
    assert fly == {"open": at(et), "close": at(st - sp.LATE), "wing": "5%", "vol": f"{sp.VOL_LINE:.1%}", "fair": f"{sp.FAIR_LINE:.0%}"} and satfly.LEVERAGE == sp.DEFAULTS["leverage"]
