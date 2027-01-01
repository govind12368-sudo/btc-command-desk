"""The home page summary (owner, 14 Dec 2026): built from the strategies' own modules; users see only what their pages show."""
import asyncio

import home


def run(c):
    return asyncio.new_event_loop().run_until_complete(c)


def test_summary_for_users_has_no_paper_bots_and_no_hidden_pages(monkeypatch):
    import engine
    import mtplan
    import runs
    monkeypatch.setattr(engine, "STATE", {"mtf": {"rows": []}, "computed_at": "2026-12-14T09:00:00Z"})
    monkeypatch.setattr(engine, "quote", lambda: {"bid": 47000.0, "ask": 47001.0, "last": 47000.5})
    async def mn(): return {"market": "Down", "chg30": -0.3, "btc": 47000.0, "btc_30d": 67000.0}
    monkeypatch.setattr(mtplan, "market_now", mn)
    runs.STATE["data"] = {"totals": {"live": {"closed": 3, "wins": 2, "net": 120.0}, "full": {"closed": 50, "wins": 30, "win_rate": 0.6, "net": 900.0}}, "positions": [{"status": "OPEN", "side": "LONG", "entry": 46900.0, "net": 12.0}], "backtest": {"from_ist": "2024-01-01"}}
    import showing
    async def no_trades(): return 0, 0, 0.0
    async def paper(): return False
    monkeypatch.setattr(showing, "elite_record", no_trades); monkeypatch.setattr(showing, "_real_money", paper)
    showing.forget()                                                               # 2 wins of 3 is over 60%: Candle Runs has earned its card
    async def opt(admin):
        return {"key": "optpicks", "name": "Option Picks", "to": "/option-picks", "backtest": {"trades": 700, "win_rate": 0.66, "net": 15000.0}, **({"paper": {"net": 1.0}, "today": {"status": "OPEN"}} if admin else {})}
    async def none(*a, **k): return None
    monkeypatch.setattr(home, "_option_picks", opt)
    for f in ("_saturday", "_elite", "_flush"):
        monkeypatch.setattr(home, f, none)
    async def one():
        return {"key": "solo", "name": "One Trade Plan", "to": "/solo-plan", "kind": "options", "when": "Night 23:30 · Up 09:30 · Range 12:30 · one trade at a time", "backtest": {"trades": 1012, "win_rate": 0.858, "net": 11369.02},
                "paper": {"trades": 0, "wins": 0, "net": 0.0}, "today": {"status": "open", "net": 4.2, "note": "Down Strangle"}, "next_entry": "check Thu 24 Dec 09:30", "market": {"type": "Down"}, "bot": "paper"}
    async def plan(): return {"key": "mtplan", "name": "Market Plan", "to": "/market-plan", "kind": "options", "today": {"status": "not yet"}, "market": {"type": "Down"}}
    async def comb(): return {"key": "combined", "name": "3 Strategies Together", "to": "/combined", "kind": "options"}
    monkeypatch.setattr(home, "_one_trade", one)
    monkeypatch.setattr(home, "_market_plan", plan)
    monkeypatch.setattr(home, "_combined", comb)
    home._CACHE["user"] = (0.0, None); home._CACHE["admin"] = (0.0, None)
    u = run(home.summary(False, frozenset({"/flush-short"})))
    assert u["viewer"] and u["market"]["type"] == "Down" and u["market"]["day_type"] is None
    keys = [c["key"] for c in u["cards"]]
    assert "optpicks" in keys and "runs" in keys and "mtplan" not in keys and "combined" not in keys and "solo" not in keys      # the One Trade Plan is an admin page
    opt_card = next(c for c in u["cards"] if c["key"] == "optpicks")
    assert "paper" not in opt_card and "today" not in opt_card                       # users never see live paper trading (viewer.py's rule)
    assert next(c for c in u["cards"] if c["key"] == "runs")["today"]["status"] == "open"
    assert any(r["to"] == "/option-picks" for r in u["today"]["rows"])
    a = run(home.summary(True, frozenset()))
    assert not a["viewer"] and next(c for c in a["cards"] if c["key"] == "optpicks")["today"]["status"] == "OPEN"
    assert run(home.summary(True, frozenset())) is a                               # cached for 20 s
    # owner, 23 Dec 2026: the One Trade Plan's card leads; the Market Plan and "3 Strategies Together" are off the site
    keys = [c["key"] for c in a["cards"]]
    assert keys[0] == "solo" and "mtplan" not in keys and "combined" not in keys
    row = a["today"]["rows"][0]
    assert (row["time"], row["what"], row["status"], row["next"], row["to"]) == ("23:30 / 09:30 / 12:30", "One Trade Plan · Down market", "open", "check Thu 24 Dec 09:30", "/solo-plan")
    assert not any(r["to"] in ("/market-plan", "/combined") for r in a["today"]["rows"])
    import ui_prefs
    monkeypatch.setattr(ui_prefs, "RETIRED", [p for p in ui_prefs.RETIRED if p not in ("/market-plan", "/combined")])      # taking a path off the list brings its card back
    home._CACHE["admin"] = (0.0, None)
    back = [c["key"] for c in run(home.summary(True, frozenset()))["cards"]]
    assert back[:2] == ["solo", "mtplan"] and "combined" in back


def test_the_one_trade_plan_card(monkeypatch):
    import solo
    bt = home._one_trade_backtest(dict(solo.DEFAULTS))                              # the bot's own sizes: the figures of its page
    assert bt["trades"] == 723 and abs(bt["net"] - 4001.53) < 0.01 and abs(bt["win_rate"] - 631 / 723) < 1e-9 and bt["since"] == "2024-04-03" and bt["size"] == "$4,000, lots set by its loss limit · fixed"
    async def dash(light=False):
        assert light
        return {"summary": {"trades": 3, "wins": 2, "net": 41.5}, "market_now": {"market": "Down", "chg30": -0.23, "btc": 47000.0}, "settings": dict(solo.DEFAULTS),
                "open": [{"status": "open", "name": "Down Strangle", "pnl_now": -12.0, "legs": [1]}], "today": [{"status": "no trade"}, {"status": "open", "name": "Down Strangle", "legs": [1]}]}
    monkeypatch.setattr(solo, "dashboard", dash)
    c = run(home._one_trade())
    assert (c["key"], c["name"], c["to"], c["kind"], c["bot"]) == ("solo", "One Trade Plan", "/solo-plan", "options", "paper")
    assert c["today"] == {"status": "open", "net": -12.0, "note": "Down Strangle"} and c["paper"] == {"trades": 3, "wins": 2, "net": 41.5, "size": "$4,000, lots set by its loss limit"}
    assert c["next_entry"].startswith("check ") and c["market"]["type"] == "Down" and c["backtest"]["trades"] == 723
    async def paused(light=False):
        return {"summary": {}, "market_now": {}, "settings": {**solo.DEFAULTS, "enabled": False}, "open": [], "today": []}
    monkeypatch.setattr(solo, "dashboard", paused)
    c = run(home._one_trade())
    assert c["bot"] == "paused" and c["today"]["status"] == "not yet" and c["today"]["net"] is None
