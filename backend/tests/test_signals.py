"""Signals (owner, 31 Dec 2026): only what to do, only for whom the admin ticked it, never the rules. A user's lots follow his own capital."""
import asyncio
import json
from datetime import date

import pytest

pytest.importorskip("mongomock_motor")
from bson import ObjectId  # noqa: E402
from fastapi import HTTPException  # noqa: E402
from mongomock_motor import AsyncMongoMockClient  # noqa: E402

import accounts  # noqa: E402
import closing as cb  # noqa: E402
import mtplan as mp  # noqa: E402
import satpaper as sp  # noqa: E402
import server  # noqa: E402
import signals as sg  # noqa: E402
import solo  # noqa: E402
import tradecall as tc  # noqa: E402
from auth_core import public_user  # noqa: E402

run = lambda c: asyncio.new_event_loop().run_until_complete(c)
TE = mp.entry_ts(date(2027, 1, 1), "down")                       # Thu 31 Dec 2026, 23:30 IST
ADMIN, USER = {"id": "a", "role": "admin", "email": "a@x"}, lambda *k, cap=4000.0: {"id": "u", "role": "user", "email": "u@x", "signals": {"keys": list(k), "capital": cap}}
LEGS = [{"side": "BUY", "type": "put", "k": 46000.0, "lots": 10, "price": 4.6}, {"side": "BUY", "type": "call", "k": 55000.0, "lots": 200, "price": 5.0}, {"side": "SELL", "type": "put", "k": 48200.0, "lots": 200, "price": 50.0}, {"side": "SELL", "type": "call", "k": 52200.0, "lots": 200, "price": 77.0}]
SECRET = ("why", "rows", "like", "trade", "read", "volatil", "market", "checks", "0.10%", "Strangle", "target", "20%", "pick", "do")


def call(stage="call", action="TRADE", key="solo", **kw):
    return {"key": key, "ts": TE, "stage": stage, "clock": "23:30", "action": action, "why": "Down market and the volatility index is fine", "trade": "Down Strangle", "legs": LEGS, "lots": 200, "capital": 8000.0, "leverage": 12.5, "delta_leverage": 15,
            "rows": [{"key": "wild"}], "do": [{"t": "Then", "x": "Buy back at 20%"}], "day_iso": "2027-01-01", "market": "Down", "pick": "down", **kw}


def test_a_user_gets_the_orders_and_nothing_of_the_rule():
    x = sg.item("solo", call(), None, TE - 60, False, 4000.0)
    assert (x["phase"], x["action"], x["lots"], x["leverage"], x["buy_at"]) == ("call", "TRADE", 100, 15, "23:30") and [l["lots"] for l in x["legs"]] == [5, 100, 100, 100]
    assert not any(k in x for k in SECRET) and not any(w in json.dumps(x) for w in ("Down", "volatil", "20%", "Strangle"))
    for early in (sg.item("solo", call("wait"), None, TE - 9000, False, 4000.0), sg.item("solo", call("call", "SKIP"), None, TE - 60, False, 4000.0)):
        assert early["legs"] == [] and early["lots"] == 0                                          # no preview for users, no contracts on a SKIP
    assert sg.item("solo", call("wait"), None, TE - 9000, False, 4000.0)["action"] is None and sg.item("solo", call("wait"), None, TE - 9000, True)["action"] == "TRADE"
    assert sg.item("solo", call(), None, TE - 60, True)["lots"] == 200                             # the admin sees the size of the page


def test_small_capital_no_call_yet_and_do_not_sell():
    x = sg.item("solo", call(), None, TE - 60, False, 30.0)
    assert x["action"] == "SKIP" and x["legs"] == [] and "one lot" in x["note"]
    x = sg.item("picks", call(key="picks", action=None, clock="17:03"), None, TE - 60, False, 4000.0)
    assert x["action"] is None and x["legs"] == [] and "Wait" in x["note"]
    x = sg.item("picks", call(key="picks", action="SKIP", stop=True, clock="17:03", stage="now"), None, TE + 5, False, 4000.0)
    assert x["stop"] and "Do not sell" in x["note"]
    x = sg.item("picks", call(key="picks", clock="17:03"), None, TE - 60, False, 4000.0)
    assert (x["buy_at"], x["sell_at"]) == ("17:02", "17:03")


def solo_doc(status="open", **rule):
    return {"_id": "2027-01-01-night", "expiry": "2027-01-01", "kind": "down", "status": status, "hold": False, "close_at": solo.late_ts(date(2027, 1, 1)), "qty": 0.2, "settings": {"capital": 8000.0}, "legs": [["P1", 48200.0, "P"], ["C1", 52200.0, "C"]],
            "wings": [{"type": "P", "k": 46000.0, "qty": 0.01}, {"type": "C", "k": 55000.0, "qty": 0.2}], "rule": {"entry_ts": TE, **rule}}


def test_open_trades_and_the_close_signal():
    end = solo.late_ts(date(2027, 1, 1))
    r = sg.running("solo", solo_doc(), TE + 600)
    assert r["phase"] == "open" and r["end_ts"] == end and [l["lots"] for l in r["legs"]] == [10, 200, 200, 200]
    assert sg.running("solo", solo_doc(), end - 119)["phase"] == "close"                            # announced two minutes ahead
    done = solo_doc("closed", exit="Take 80%", exit_ts=TE + 5000)
    assert sg.running("solo", done, TE + 5060)["phase"] == "close" and sg.running("solo", done, TE + 5601) is None and sg.running("solo", solo_doc("no trade") | {"legs": None}, TE) is None
    x = sg.item("solo", None, r, TE + 600, False, 4000.0)
    assert [l["lots"] for l in x["open"]["legs"]] == [5, 100, 100, 100] and x["open"]["phase"] == "open" and not any(w in json.dumps(x) for w in ("Take", "Down", "20%"))
    fly = {"expiry": "2027-01-02", "status": "open", "lots": 100, "settings": {"capital": 4000.0}, "rule": {}, "legs": [[-1, "a", 50000.0, "P"], [-1, "b", 50000.0, "C"], [1, "c", 47500.0, "P"], [1, "d", 52500.0, "C"]]}
    f = sg.running("fly", fly, TE + 86400)
    assert f["phase"] == "open" and f["hold"] and f["end_ts"] == mp.expiry_ts(date(2027, 1, 2)) and [l["side"] for l in f["legs"]] == ["BUY", "BUY", "SELL", "SELL"]


def test_only_what_the_admin_ticked_is_sent(monkeypatch):
    base = AsyncMongoMockClient()["ci"]
    for m in (sg, solo, sp, cb):
        monkeypatch.setattr(m, "db", base)

    async def calls(now_ts=None, only=None):
        return {"calls": [call(), call(key="picks", clock="17:03"), call(key="fly", action="SKIP")]}
    monkeypatch.setattr(tc, "calls", calls)
    keys = lambda u: [x["key"] for x in run(sg.view(u, TE - 60))["items"]]
    assert sorted(keys(ADMIN)) == ["fly", "picks", "solo"] and keys(USER("picks")) == ["picks"] and keys(USER()) == [] and sg.mine({"role": "user"})[0] == [] and keys(USER("solo", "nonsense")) == ["solo"]
    with pytest.raises(HTTPException) as e:
        run(server.option_signals_get(USER()))
    assert e.value.status_code == 403
    assert sg._expiry("solo", {"ts": TE}) == "2027-01-01" and sg._expiry("picks", {"ts": cb.times(date(2027, 1, 1))["sell"]}) == "2027-01-01"


def test_the_admin_ticks_strategies_for_a_person(monkeypatch):
    base = AsyncMongoMockClient()["ci"]
    monkeypatch.setattr(accounts, "db", base)

    async def nolog(*a, **k):
        return None
    monkeypatch.setattr(accounts.SEC, "log_event", nolog)
    u, a = ObjectId(), ObjectId()
    run(base.users.insert_many([{"_id": u, "email": "u@x", "role": "user"}, {"_id": a, "email": "a@x", "role": "admin"}]))
    assert public_user(run(base.users.find_one({"_id": u})))["signals"]["keys"] == []               # nobody sees anything until it is ticked
    v = run(accounts.set_signals(str(u), accounts.SignalsIn(keys=["fly", "picks"], capital=2500), ADMIN))
    assert v["signals"] == {"keys": ["picks", "fly"], "capital": 2500.0}
    for uid, body, code in ((str(u), {"keys": ["flush"]}, 422), (str(u), {"keys": ["fly"], "capital": 5}, 422), (str(a), {"keys": ["fly"]}, 400), (str(ObjectId()), {"keys": []}, 404)):
        with pytest.raises(HTTPException) as e:
            run(accounts.set_signals(uid, accounts.SignalsIn(**body), ADMIN))
        assert e.value.status_code == code
    dep = next(r for r in accounts.router.routes if r.path.endswith("/admin/users/{uid}/signals")).dependant.dependencies
    assert any(d.call.__name__ == "admin_user" for d in dep)


def test_it_cannot_place_an_order():
    src = open(sg.__file__).read()
    assert "optbot" not in src and "broker" not in src and ".insert" not in src and ".update_one" not in src


def test_its_address_is_its_own():
    """The older feed of the scalp signals lives at /signals: two routes on one address would answer each other's page."""
    paths = [(r.path, m) for r in server.app.routes for m in getattr(r, "methods", None) or []]
    assert sum(p == ("/api/option-signals", "GET") for p in paths) == 1
