"""The two indicator rules of Elite 4 Edge that came from the owner's Top20 sheet (22 Nov 2026): Row 9 (SMA 9/21 cross, 1h, 1:3) and
Row 18 (CCI 50 back from -100/+100, 4h, 1:2, Reverse). Rules only: no journal, no loop, no page.

They were part of "Delta Top 3", a paper strategy the owner took off the site on 24 Dec 2026 with its journal and records. Its third rule
(Row 8, RSI 2) went with it. The two rules below are unchanged, so Elite 4 Edge trades exactly as before.
"""
import runs

STRATS = [
    {"key": "sma", "rank": 1, "wb": "Row 9", "name": "SMA 9/21 cross · 1h · 1:3", "tf": "1h", "kind": "sma", "rr": 3.0, "hold_h": 72, "reverse": False,
     "rule": ("Check every 1h candle close. When the 9-candle simple average of the close crosses ABOVE the 21-candle average, BUY at the next open; "
              "when it crosses BELOW, SELL. Stop = 2 x ATR(14) of the 1h candles. Target = 3 x the stop distance. If neither is hit, close after 72 hours."),
     "how": "Trend following: the fast average crossing the slow one marks a new short-term trend; the 1:3 target lets the few big trends pay for many small losses.",
     "evidence": {"delta_trades": 574, "delta_win": 0.350, "delta_net": 11280, "binance_net": 10677, "replicates": "Yes", "same_trades": 0.956}},
    {"key": "cci", "rank": 2, "wb": "Row 18", "name": "CCI 50 back from ±100 · 4h · 1:2 · Reverse", "tf": "4h", "kind": "cci", "rr": 2.0, "hold_h": 168, "reverse": True,
     "rule": ("Check every 4h candle close (01:30, 05:30, 09:30, 13:30, 17:30, 21:30 IST). CCI(50) = (typical price - its 50-candle average) / (0.015 x mean deviation). "
              "When CCI climbs back ABOVE -100 (it was below), SELL at the next open; when it falls back BELOW +100 (it was above), BUY. "
              "Stop = 2 x ATR(14), target = 2 x the stop distance, close after 7 days."),
     "how": ("'Reverse' of the usual CCI rule: instead of betting on the bounce out of an extreme, it bets that the move which pushed CCI to the extreme continues "
             "after a small pause."),
     "evidence": {"delta_trades": 188, "delta_win": 0.441, "delta_net": 10179, "binance_net": 10150, "replicates": "Yes", "same_trades": 0.947}},
]


def _sma(x, n):
    out, s = [None] * len(x), 0.0
    for i, v in enumerate(x):
        s += v
        if i >= n:
            s -= x[i - n]
        if i >= n - 1:
            out[i] = s / n
    return out


def _cci(bs, n=50):
    tp = [(b["h"] + b["l"] + b["c"]) / 3 for b in bs]
    out = [None] * len(bs)
    for i in range(n - 1, len(bs)):
        w = tp[i - n + 1:i + 1]; m = sum(w) / n; md = sum(abs(x - m) for x in w) / n
        out[i] = (tp[i] - m) / (0.015 * md) if md else None
    return out


def signals(s, bs, at, ch):
    """[(signal time, side, stop distance, reason, chg30)] - Normal direction first, flipped for Reverse."""
    c = [b["c"] for b in bs]
    raw = []
    if s["kind"] == "sma":
        a, z = _sma(c, 9), _sma(c, 21)
        for i in range(1, len(bs)):
            if None in (a[i], z[i], a[i - 1], z[i - 1]):
                continue
            if a[i] > z[i] and a[i - 1] <= z[i - 1]:
                raw.append((i, 1, f"SMA 9 ({a[i]:,.0f}) crossed above SMA 21 ({z[i]:,.0f})"))
            elif a[i] < z[i] and a[i - 1] >= z[i - 1]:
                raw.append((i, -1, f"SMA 9 ({a[i]:,.0f}) crossed below SMA 21 ({z[i]:,.0f})"))
    elif s["kind"] == "cci":
        x = _cci(bs)
        for i in range(1, len(bs)):
            if x[i] is None or x[i - 1] is None:
                continue
            if x[i - 1] < -100 <= x[i]:
                raw.append((i, 1, f"CCI(50) climbed back above -100 ({x[i - 1]:.0f} -> {x[i]:.0f})"))
            elif x[i - 1] > 100 >= x[i]:
                raw.append((i, -1, f"CCI(50) fell back below +100 ({x[i - 1]:.0f} -> {x[i]:.0f})"))
    out = []
    for i, side, why in raw:
        if s["reverse"]:
            side = -side
            why += f": Reverse rule, so {'BUY' if side > 0 else 'SELL'}"
        else:
            why += f": {'BUY' if side > 0 else 'SELL'}"
        out.append((bs[i]["tc"], side, runs.STOP_ATR * at[i], why, ch[i]))
    return out
