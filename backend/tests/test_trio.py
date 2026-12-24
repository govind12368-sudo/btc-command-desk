"""Elite 4 Edge's two indicator rules: SMA 9/21 cross and CCI 50 (Reverse). (Delta Top 3, which held them first, was removed on 24 Dec 2026.)"""
import importlib
import os
import sys

import pytest

pytest.importorskip("mongomock_motor")
import motor.motor_asyncio as mm  # noqa: E402
from mongomock_motor import AsyncMongoMockClient  # noqa: E402

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "test_db")
T0 = 1_800_000_000 - 1_800_000_000 % 14400


@pytest.fixture()
def tq(monkeypatch):
    monkeypatch.setattr(mm, "AsyncIOMotorClient", lambda *a, **k: AsyncMongoMockClient())
    for m in ("core", "runs", "trio"):
        sys.modules.pop(m, None)
    return importlib.import_module("trio")


def bars(closes, sec=3600):
    return [{"t": T0 + sec * i, "o": c, "h": c + 1, "l": c - 1, "c": c, "tc": T0 + sec * (i + 1)} for i, c in enumerate(closes)]


def test_indicators(tq):
    assert tq._sma([1, 2, 3, 4], 2) == [None, 1.5, 2.5, 3.5]
    flat = tq._cci(bars([100.0] * 60))
    assert flat[48] is None and flat[59] is None                                   # no deviation -> no value


def test_sma_cross_normal(tq):
    s = next(x for x in tq.STRATS if x["key"] == "sma")
    closes = [100.0] * 25 + [110.0] * 5
    bs = bars(closes)
    sig = tq.signals(s, bs, [2.0] * len(bs), [0.0] * len(bs))
    assert len(sig) == 1 and sig[0][1] == 1 and sig[0][2] == 4.0 and "crossed above" in sig[0][3]


def test_cci_reverse_flips_side(tq):
    s = next(x for x in tq.STRATS if x["key"] == "cci")
    closes = [100.0 + (k % 2) for k in range(55)] + [90.0, 84.0, 100.0, 100.0]          # a deep fall, then CCI climbs back above -100
    bs = bars(closes, 14400)
    x = tq._cci(bs)
    i = next(k for k in range(1, len(x)) if x[k - 1] is not None and x[k] is not None and x[k - 1] < -100 <= x[k])
    sig = [z for z in tq.signals(s, bs, [5.0] * len(bs), [0.0] * len(bs)) if z[0] == bs[i]["tc"]]
    assert sig[0][1] == -1 and "Reverse rule, so SELL" in sig[0][3]


def test_only_the_rules_are_left(tq):
    assert [(x["key"], x["wb"], x["tf"], x["rr"], x["hold_h"], x["reverse"]) for x in tq.STRATS] == [("sma", "Row 9", "1h", 3.0, 72, False), ("cci", "Row 18", "4h", 2.0, 168, True)]
    assert not any(hasattr(tq, n) for n in ("STATE", "loop", "build", "history"))
