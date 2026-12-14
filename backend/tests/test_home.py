"""The home page summary (owner, 14 Dec 2026): built from the strategies' own modules; users see only what their pages show."""
import asyncio

import home


def run(c):
    return asyncio.new_event_loop().run_until_complete(c)


def test_summary_for_users_has_no_paper_bots_and_no_hidden_pages(monkeypatch):
    import engine
    import mtplan
    import runs
    import trio
    monkeypatch.setattr(engine, "STATE", {"mtf": {"rows": []}, "computed_at": "2026-12-14T09:00:00Z"})
    monkeypatch.setattr(engine, "quote", lambda: {"bid": 47000.0, "ask": 47001.0, "last": 47000.5})
    async def mn(): return {"market": "Down", "chg30": -0.3, "btc": 47000.0, "btc_30d": 67000.0}
    monkeypatch.setattr(mtplan, "market_now", mn)
    runs.STATE["data"] = {"totals": {"live": {"closed": 3, "wins": 2, "net": 120.0}, "full": {"closed": 50, "wins": 30, "win_rate": 0.6, "net": 900.0}}, "positions": [{"status": "OPEN", "side": "LONG", "entry": 46900.0, "net": 12.0}], "backtest": {"from_ist": "2024-01-01"}}
    trio.STATE["data"] = None
    async def opt(admin):
        return {"key": "optpicks", "name": "Option Picks", "to": "/option-picks", "backtest": {"trades": 700, "win_rate": 0.66, "net": 15000.0}, **({"paper": {"net": 1.0}, "today": {"status": "OPEN"}} if admin else {})}
    async def none(*a, **k): return None
    monkeypatch.setattr(home, "_option_picks", opt)
    for f in ("_saturday", "_elite", "_flush", "_market_plan", "_combined"):
        monkeypatch.setattr(home, f, none)
    home._CACHE["user"] = (0.0, None); home._CACHE["admin"] = (0.0, None)
    u = run(home.summary(False, frozenset({"/flush-short"})))
    assert u["viewer"] and u["market"]["type"] == "Down" and u["market"]["day_type"] is None
    keys = [c["key"] for c in u["cards"]]
    assert "optpicks" in keys and "runs" in keys and "mtplan" not in keys and "combined" not in keys
    opt_card = next(c for c in u["cards"] if c["key"] == "optpicks")
    assert "paper" not in opt_card and "today" not in opt_card                       # users never see live paper trading (viewer.py's rule)
    assert next(c for c in u["cards"] if c["key"] == "runs")["today"]["status"] == "open"
    assert any(r["to"] == "/option-picks" for r in u["today"]["rows"])
    a = run(home.summary(True, frozenset()))
    assert not a["viewer"] and next(c for c in a["cards"] if c["key"] == "optpicks")["today"]["status"] == "OPEN"
    assert run(home.summary(True, frozenset())) is a                               # cached for 20 s
