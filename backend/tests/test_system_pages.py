"""Data Health, Server, Settings, Account Settings and User Management (owner, 25 Dec 2026): plain words for every source, alerts per strategy, the new recap,
where an account is signed in, and swap that does not move."""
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
ts = lambda *a: int(datetime(*a, tzinfo=IST).timestamp())


# ---------------------------------------------------------------- Data Health
def test_every_source_and_loop_has_plain_words():
    import datahealth as dh
    import sources
    import straddle
    keys = {"delta_ws", *sources.REGISTRY, *(m for m, _, _, _ in dh.ENGINES), *(f"straddle_{b}" for b in straddle.BOTS)}
    groups = {k for k, _ in dh.GROUPS}
    for k in keys:
        x = dh.explain({"key": k, "name": "raw name"})
        assert x["group"] in groups and x["plain"] != "raw name" or k.startswith("news_"), k
        assert x["what"] and x["down"], k
    assert {s.family for s in sources.REGISTRY.values()} <= set(dh.FAMILY)


def test_interruptions_by_day(monkeypatch):
    import datahealth as dh
    db = AsyncMongoMockClient()["t"]
    monkeypatch.setattr(dh, "db", db)
    dh._HIST.update(at=0.0, v=None)
    now = dh.now_utc()

    async def go():
        for fam, ago, manual in (("news", 0, False), ("news", 0, False), ("delta_ws", 2, False), ("all", 0, True), ("news", 30, False)):
            await db.repair_history.insert_one({"at": (now - timedelta(days=ago)).isoformat().replace("+00:00", "Z"), "family": fam, "manual": manual})
        return await dh.history()
    h = run(go())
    assert len(h["days"]) == 7 and h["groups"]["news"][-1] == 2 and sum(h["groups"]["news"]) == 2 and h["groups"]["delta"][4] == 1 and "all" not in h["groups"]
    dh._HIST.update(at=0.0, v=None)


# ---------------------------------------------------------------- alerts
@pytest.fixture()
def ma(monkeypatch):
    import alert_mode
    import alerts
    import channel_config
    import myalerts
    import webpush
    db = AsyncMongoMockClient()["t"]
    for m in (myalerts, alert_mode, webpush):
        monkeypatch.setattr(m, "db", db)
    monkeypatch.setattr(channel_config, "CFG", {"ALERT_EMAIL": "owner@example.com", "FRONTEND_URL": "https://mybtcpartner.in"})
    myalerts._BAD.clear()
    out = []

    async def mail(*, to, subject, html):
        alerts._assert_safe_email(subject, html)
        out.append((to, subject, html))
        return "id"

    async def push(*a, **k):
        return {"sent": 0}
    monkeypatch.setattr(alerts, "send_email", mail)
    monkeypatch.setattr(webpush, "send", push)
    myalerts.OUT, myalerts.TDB = out, db
    return myalerts


def tr(i, strat, t_in, t_out=None, net=None):
    return {"id": f"{strat}:{i}", "strat": strat, "entry_t": t_in, "exit_t": t_out, "status": "CLOSED" if t_out else "OPEN", "net": net, "label": "Down Strangle", "close_t": t_in + 7200}


def test_trade_events_are_fresh_only(ma):
    now = ts(2026, 12, 25, 17, 10)
    e = ma.trade_events([tr(1, "optpicks", now - 180), tr(2, "solo", now - 40000, now - 360, 16.78), tr(3, "fly", now - 90000, now - 9000, -5.0), tr(4, "solo", now - 3600), tr(5, "elite", now)], now)
    assert [x[0] for x in e] == ["mine-open-optpicks:1", "mine-close-solo:2"]
    assert e[0][2] == "Option Picks opened (practice)" and e[1][2] == "One Trade Plan closed: +$16.78 (practice)"


def test_one_message_once_and_only_when_armed(ma):
    import alert_mode
    go = lambda k: run(ma.send(k, "solo", "One Trade Plan opened (practice)", [("Trade", "x")], "/solo-plan"))
    assert go("a")["result"].startswith("not sent") and ma.OUT == []
    run(ma.TDB.settings.update_one({"_id": alert_mode.DOC_ID}, {"$set": {"armed": True, "channels": {"email": True}}}, upsert=True))
    assert go("b")["result"] == "sent" and go("b") is None and len(ma.OUT) == 1
    assert ma.OUT[0][0] == "owner@example.com" and "https://mybtcpartner.in/solo-plan" in ma.OUT[0][2]
    run(ma.TDB.settings.update_one({"_id": alert_mode.DOC_ID}, {"$set": {"channels": {"email": False}}}))
    assert "switched off" in go("c")["result"] and len(ma.OUT) == 1


def test_switches(ma):
    assert all(run(ma.switches()).values()) and set(run(ma.switches())) == set(ma.KEYS)
    assert run(ma.save({"elite": False}, "me"))["elite"] is False and run(ma.on("elite")) is False and run(ma.on("solo")) is True
    for bad in ({"nope": True}, {"solo": "yes"}):
        with pytest.raises(ValueError):
            run(ma.save(bad, "me"))


def test_a_switched_off_strategy_sends_nothing(ma, monkeypatch):
    import elite
    import fundmgr
    seen = []

    async def live(start, strats=None, **k):
        seen.append(strats)
        return []

    async def none():
        return {}
    monkeypatch.setattr(fundmgr, "live_trades", live)
    monkeypatch.setattr(ma, "problems", none)
    monkeypatch.setattr(elite, "db", ma.TDB)
    run(ma.save({"optpicks": False, "elite": False}, "me"))
    run(ma.step(ts(2026, 12, 25, 12)))
    assert seen == [("solo", "fly")]
    run(elite.notify("entry", {"_id": "x", "mode": "PAPER"}))
    assert run(ma.TDB.alerts_log.count_documents({})) == 0


def test_a_problem_must_last_ten_minutes(ma, monkeypatch):
    import alert_mode
    import fundmgr
    run(ma.TDB.settings.update_one({"_id": alert_mode.DOC_ID}, {"$set": {"armed": True, "channels": {"email": True}}}, upsert=True))
    bad = {"delta_ws": ("Delta live price", "HTTP 503")}

    async def none(*a, **k):
        return []

    async def prob():
        return dict(bad)
    monkeypatch.setattr(fundmgr, "live_trades", none)
    monkeypatch.setattr(ma, "problems", prob)
    t = ts(2026, 12, 25, 12)
    assert run(ma.step(t)) == [] and run(ma.step(t + 540)) == []
    assert len(run(ma.step(t + 660))) == 1 and run(ma.step(t + 720)) == [] and "Delta live price is not working" in ma.OUT[0][1]
    held = bad.pop("delta_ws")
    run(ma.step(t + 780))
    bad["delta_ws"] = held                                  # it broke again: the ten minutes start again
    assert run(ma.step(t + 840)) == [] and ma._BAD["delta_ws"] == t + 840


# ---------------------------------------------------------------- recap
def test_the_recap_is_about_the_strategies():
    import daily_summary as ds
    L = dict(decision="TAKEN", strat="solo", entry_t=ts(2026, 12, 24, 23, 31))
    fund = {"strategies": [{"key": "solo", "name": "One Trade Plan", "next": "25 Dec 23:30 IST"}, {"key": "optpicks", "name": "Option Picks", "next": None}],
            "fund": {"value": 10653.79, "month": {"net": 742.12}},
            "ledger": [{**L, "status": "CLOSED", "exit_t": ts(2026, 12, 25, 17, 4), "net": 37.5}, {**L, "strat": "optpicks", "status": "OPEN", "exit_t": None, "net": 0}, {**L, "status": "CLOSED", "exit_t": ts(2026, 12, 24, 17, 4), "net": 9},
                       {**L, "decision": "SKIPPED", "status": "CLOSED", "exit_t": ts(2026, 12, 25, 12, 0), "net": 99}]}
    d = ds.collect(fund, date(2026, 12, 25), ["Delta candles"])
    assert d["net"] == 37.5 and len(d["closed"]) == 1 and [x["name"] for x in d["open"]] == ["Option Picks"]
    text, html = ds.render(d)
    assert "Closed today: +$37.50" in text and "$10,653.79" in text and "+$742.12" in text and "Not working: Delta candles" in text and "SIX_FACTOR" not in text
    import alerts
    alerts._assert_safe_email("x", html)
    text, _ = ds.render(ds.collect({}, date(2026, 12, 25)))
    assert "no trade" in text and "Yes" in text


# ---------------------------------------------------------------- devices
def test_devices():
    import accounts as A
    win = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0 Safari/537.36"
    ph = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1"
    assert A.device_name(win) == "Chrome on Windows" and A.device_name(win + " Edg/143.0") == "Edge on Windows" and A.device_name(ph) == "Safari on iPhone" and A.device_name(None) == "Unknown device"
    s = lambda i, ua, at, ip="1.1.1.1": {"_id": i, "user_agent": ua, "ip": ip, "created_at": f"2026-12-25T0{at}:00:00Z"}
    g = A.group_sessions([s("a", win, 1), s("b", win, 3), s("c", ph, 5), s("d", win, 4, "2.2.2.2")], "a")
    assert [(x["device"], x["sessions"], x["current"]) for x in g] == [("Chrome on Windows", 2, True), ("Safari on iPhone", 1, False), ("Chrome on Windows", 1, False)] and g[0]["last"].startswith("2026-12-25T03")


@pytest.mark.skipif(not os.path.exists("/proc/vmstat"), reason="Linux only")
def test_swap_moves():
    import sysmon
    assert sysmon.swap_moves() is None or sysmon.swap_moves() >= 0
    s = run(sysmon.sample(0.1))
    assert "swap_io" in s and "swap_io" in sysmon._slim(s)


def test_signing_out_the_other_devices(monkeypatch):
    """The old device's session and its short-lived token stop working at once; the device that asked goes on."""
    import accounts as A
    import auth_core
    import jwt
    import security
    from bson import ObjectId
    from fastapi import HTTPException, Response
    from starlette.requests import Request
    monkeypatch.setenv("JWT_SECRET", "x" * 40)
    db = AsyncMongoMockClient()["t"]
    for m in (A, auth_core, security):
        monkeypatch.setattr(m, "db", db)
    uid = ObjectId()

    def req(cookies):
        return Request({"type": "http", "method": "POST", "path": "/", "headers": [(b"cookie", "; ".join(f"{k}={v}" for k, v in cookies.items()).encode()), (b"user-agent", b"Chrome Windows")], "client": ("1.1.1.1", 1), "query_string": b""})

    def jar(resp):
        return {c.split("=", 1)[0]: c.split("=", 1)[1].split(";")[0] for k, v in resp.raw_headers if k == b"set-cookie" for c in [v.decode()]}

    async def go():
        await db.users.insert_one({"_id": uid, "email": "o@x.co", "role": "admin", "status": "active", "pv": 0, "password_hash": "x"})
        u, old, mine = await db.users.find_one({"_id": uid}), Response(), Response()
        await A.start_session(old, u, True, req({})); await A.start_session(mine, u, True, req({}))
        old, mine = jar(old), jar(mine)
        s = await A.my_sessions(req(mine), {"id": str(uid)})
        assert s["devices"][0]["sessions"] == 2 and s["devices"][0]["current"]
        new = Response()
        r = await A.end_others(req(mine), new, {"id": str(uid)})
        assert jwt.decode(r["token"], "x" * 40, algorithms=[A.JWT_ALG])["pv"] == 1
        with pytest.raises(HTTPException):
            await A.refresh(req(old), Response())
        assert (await A.refresh(req(jar(new)), Response()))["ok"] and (await db.users.find_one({"_id": uid}))["pv"] == 1
    run(go())
