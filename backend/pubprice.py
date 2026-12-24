"""The BTC price for the sign-in page (owner, 24 Dec 2026: "impressive visualization at login home page").

The only data this site gives without a sign-in, so it holds public facts and nothing else: Delta's BTCUSD price with its last 72 hourly candles, the change
over 24 hours, 7 and 30 days, and the next scheduled high-impact US release (BLS, BEA, Federal Reserve calendars). No strategy, no trade, no market type,
no account and no site status. One cached copy serves everybody, so visitors cannot make the server ask Delta more often than every few seconds."""
import asyncio
import logging
import time
from datetime import datetime, timezone

log = logging.getLogger("pubprice")
TTL, TTL_CANDLES = 8, 60                    # seconds
HOURS = 72
_C = {"at": 0.0, "v": None, "cat": 0.0, "h": [], "d": []}
_LOCK = asyncio.Lock()


def change(price, rows, days, now_ts):
    """The move against the close `days` days ago. rows: [[t, o, h, l, c]] daily or hourly, oldest first. None when that day is not there. Pure."""
    want = now_ts - days * 86400
    old = [r for r in rows if r[0] <= want]
    return round(price / old[-1][4] - 1, 5) if price and old and old[-1][4] and want - old[-1][0] < 2 * 86400 else None


def next_event(events, now_ts):
    """The next high-impact release with a known minute: {title, ts}. Pure."""
    best = None
    for e in events or []:
        try:
            t = datetime.fromisoformat(str(e.get("time")).replace("Z", "+00:00"))
            ts = (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).timestamp()
        except (TypeError, ValueError):
            continue
        if e.get("impact") in ("HIGH", "CRITICAL") and not e.get("date_only") and ts > now_ts and (best is None or ts < best["ts"]):
            best = {"title": str(e.get("title"))[:80], "ts": int(ts)}
    return best


async def _build():
    import optpicks as op
    now = time.time()
    if now - _C["cat"] > TTL_CANDLES or not _C["h"]:
        h, d = await asyncio.gather(op.candles("BTCUSD", "1h", now - (7 * 24 + 2) * 3600, now), op.candles("BTCUSD", "1d", now - 33 * 86400, now))
        _C.update(cat=now, h=[[t, *h[t][:4]] for t in sorted(h)], d=[[t, *d[t][:4]] for t in sorted(d)])
    t = (await op._json("/v2/tickers/BTCUSD")).get("result") or {}
    price = float(t.get("close") or t.get("mark_price") or _C["h"][-1][4])
    day = [r for r in _C["h"] if r[0] > now - 25 * 3600]
    try:
        from sources import REGISTRY
        ev = next_event((REGISTRY["bls"].data or {}).get("events"), now)
    except Exception as e:
        log.warning("pubprice: calendar: %s", e)
        ev = None
    return {"price": price, "high24": max([price] + [r[2] for r in day]), "low24": min([price] + [r[3] for r in day]), "chg1": change(price, _C["h"], 1, now), "chg7": change(price, _C["h"], 7, now),
            "chg30": change(price, _C["d"], 30, now), "candles": _C["h"][-HOURS:], "event": ev, "source": "Delta Exchange India BTCUSD"}


async def view():
    """The cached copy, at most TTL seconds old; the last good one when Delta does not answer. None when there never was one."""
    async with _LOCK:
        if _C["v"] is None or time.time() - _C["at"] > TTL:
            try:
                _C["v"] = await asyncio.wait_for(_build(), 8)
            except Exception as e:
                log.warning("pubprice: %s", e)
            _C["at"] = time.time()                          # also after a failure: Delta is not asked again before TTL
    return {**_C["v"], "server_ts": round(time.time(), 1)} if _C["v"] else None
