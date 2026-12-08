"""Option pricing for the Lot Calculator's time-and-price chart (owner, 9 Dec 2026): "if I move the pointer on the chart, show the
premium price time-wise ... price decay ... Greek basis ... 2x stop price and 50% target price".

Black-Scholes on BTC with zero rates (Delta's options settle in USD against the BTC index). For each leg the implied volatility is
solved from Delta's live mark, so every curve passes through today's real prices; then the same volatility prices the leg at any BTC
price and any later time. Greeks per 1 BTC: delta, gamma, theta (per day), vega (per 1 vol point). Pure maths: no network, no orders.

The prediction is only as good as the volatility assumption: it is held constant, and real marks drift when volatility changes (on a
sharp fall puts get dearer than the formula says). Labelled "predicted" in the page."""
import math

SQRT2 = math.sqrt(2.0)


def _ncdf(x):
    return 0.5 * (1.0 + math.erf(x / SQRT2))


def _npdf(x):
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def price(typ, s, k, t_years, vol):
    """Option value per 1 BTC. typ 'P' or 'C'. At or past expiry: the intrinsic value."""
    if t_years <= 0 or vol <= 0 or s <= 0:
        return max(k - s, 0.0) if typ == "P" else max(s - k, 0.0)
    sq = vol * math.sqrt(t_years)
    d1 = (math.log(s / k) + 0.5 * vol * vol * t_years) / sq
    d2 = d1 - sq
    if typ == "C":
        return s * _ncdf(d1) - k * _ncdf(d2)
    return k * _ncdf(-d2) - s * _ncdf(-d1)


def greeks(typ, s, k, t_years, vol):
    """delta (per $1 of BTC), gamma, theta ($ per day, usually negative for a bought option), vega ($ per 1 volatility point)."""
    if t_years <= 0 or vol <= 0 or s <= 0:
        itm = (s < k) if typ == "P" else (s > k)
        return {"delta": (-1.0 if typ == "P" else 1.0) if itm else 0.0, "gamma": 0.0, "theta": 0.0, "vega": 0.0}
    sq = vol * math.sqrt(t_years)
    d1 = (math.log(s / k) + 0.5 * vol * vol * t_years) / sq
    pdf = _npdf(d1)
    delta = _ncdf(d1) if typ == "C" else _ncdf(d1) - 1.0
    gamma = pdf / (s * sq)
    theta = -(s * pdf * vol) / (2.0 * math.sqrt(t_years)) / 365.0
    vega = s * pdf * math.sqrt(t_years) / 100.0
    return {"delta": delta, "gamma": gamma, "theta": theta, "vega": vega}


def implied_vol(typ, s, k, t_years, mark, lo=0.05, hi=5.0):
    """Volatility that reproduces the mark (bisection). None when the mark is below intrinsic or time is up."""
    if t_years <= 0 or mark is None or mark <= 0 or s <= 0:
        return None
    intrinsic = max(k - s, 0.0) if typ == "P" else max(s - k, 0.0)
    if mark <= intrinsic + 1e-9:
        return None
    if price(typ, s, k, t_years, hi) < mark:
        return hi
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if price(typ, s, k, t_years, mid) < mark:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def surface(legs, spot, now_ts, exit_ts, lo=-0.12, hi=0.12, n_px=61, times=None, extra=None):
    """Predicted value of a position across BTC prices and times.
    legs: [{type, strike, qty(+bought/-sold), vol, expiry_ts}]. Returns rows per time: [{t, hours_left, label, points:[{btc, move, legs:[v..], cost}]}].
    cost = what it costs to buy the whole position back per 1 BTC per leg-unit (sum of sold legs' values minus bought legs' values).
    times: list of unix times; default: now, then every 2 hours, then the exit. extra: a function(btc, t, leg_values, cost) -> dict merged into each point."""
    if times is None:
        span = max(exit_ts - now_ts, 0)
        step = 7200 if span <= 24 * 7200 else span / 12.0              # every 2 hours, at most 13 times in all
        times = [now_ts]
        t = now_ts + step
        while t < exit_ts - 1800:
            times.append(int(t))
            t += step
        if exit_ts > now_ts:
            times.append(exit_ts)
    rows = []
    for t in times:
        pts = []
        for i in range(n_px):
            s = spot * (1.0 + lo + (hi - lo) * i / (n_px - 1))
            vals = []
            for L in legs:
                ty = max((L["expiry_ts"] - t) / 31_557_600.0, 0.0)
                vals.append(price(L["type"], s, L["strike"], ty, L["vol"] or 0.0))
            cost = sum(v * (-1.0 if L["qty"] < 0 else 1.0) * -1.0 for v, L in zip(vals, legs))   # sold legs add to the cost, bought legs reduce it
            pt = {"btc": round(s, 2), "move": round(s / spot - 1.0, 6), "legs": [round(v, 2) for v in vals], "cost": round(cost, 2)}
            if extra:
                pt.update(extra(s, t, vals, cost))
            pts.append(pt)
        rows.append({"t": int(t), "hours_left": round((exit_ts - t) / 3600.0, 2), "points": pts})
    return rows
