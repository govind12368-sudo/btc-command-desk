"""Strategies that work in the background and are not shown until their own paper record earns it (owner, 24 Dec 2026).

Candle Runs and Elite 4 Edge left the menu, the BTC Dashboard and the lists of the site. They go on trading on paper with the same rules and records.
One of them comes back to the BTC Dashboard (its card, today's plan, the charts, the status line, Research & Edge, Backtest Results) while its LIVE paper
record, after fees, is at +$1,000 or more, or its win ratio is 60% or more. Below both again, it is hidden again.
The backtest never counts. Read-only: nothing here changes a strategy, a trade or an order.
"""
import logging
import time

from core import db

log = logging.getLogger("showing")
MIN_NET, MIN_WIN = 1000.0, 0.60
PAGE = {"runs": "/candle-runs", "elite": "/elite-4-edge"}
NAME = {"runs": "Candle Runs", "elite": "Elite 4 Edge"}
TTL = 20
_CACHE = {"at": None, "v": frozenset()}


def earned(trades, wins, net):
    """The owner's rule. Pure."""
    return bool(trades) and ((net or 0) >= MIN_NET or (wins or 0) / trades >= MIN_WIN)


def runs_record():
    import runs
    x = (((runs.STATE.get("data") or {}).get("totals") or {}).get("live")) or {}
    return x.get("closed") or 0, x.get("wins") or 0, x.get("net") or 0.0


async def elite_record():
    nets = [t["net"] async for t in db.elite_trades.find({"status": "CLOSED", "mode": "PAPER"}, {"net": 1}) if t.get("net") is not None]
    return len(nets), sum(1 for x in nets if x > 0), sum(nets)


async def _real_money():
    """Elite 4 Edge is never hidden while it can send orders."""
    return ((await db.elite_state.find_one({"_id": "state"})) or {}).get("mode", "PAPER") != "PAPER"


async def shown():
    """Keys of the background strategies to show now."""
    if _CACHE["at"] is not None and time.monotonic() - _CACHE["at"] < TTL:
        return _CACHE["v"]
    out = set()
    try:
        if earned(*runs_record()):
            out.add("runs")
    except Exception as e:
        log.warning("showing: candle runs: %s", e)
    try:
        if earned(*await elite_record()) or await _real_money():
            out.add("elite")
    except Exception as e:
        log.warning("showing: elite: %s", e)
    _CACHE.update(at=time.monotonic(), v=frozenset(out))
    return _CACHE["v"]


async def hidden():
    return frozenset(PAGE) - await shown()


def forget():
    _CACHE["at"] = None
