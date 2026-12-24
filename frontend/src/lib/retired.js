// Taken off the menu for everyone, admin too (owner, 28 Nov 2026): pages built on the scalp signals and the Plan A / Day-type
// switch, which did not show an edge. Nothing is deleted: the routes, Auto-Trade, alerts and background jobs keep running, and
// removing a path here brings the page back. Users also get 403 from their data (backend ui_prefs.RETIRED).
// Market Intelligence joined the list on 14 Dec 2026 (owner: server load; its liquidation feeds, Binance candles and forecasts fed
// no strategy). Its background workers no longer run; the route still answers with what is in memory.
// 23 Dec 2026 (owner): the Market Plan, Night Strangle and "3 Strategies Together" (built on the Market Plan) left the menu; the
// One Trade Plan (/solo-plan) took their place. Their paper bots are stopped on the server (mtplan.RETIRED, nightrange.RETIRED).
// 24 Dec 2026 (owner): Candle Runs and Elite 4 Edge left the menu too. They go on trading on paper, and their cards come back to the BTC
// Dashboard while their live paper record is at +$1,000 or 60% wins (backend showing.py). Delta Top 3 was removed.
// The Strategy Board, the Lot Calculator and the BTC Dashboard follow this list.
export const RETIRED = new Set(["/scalping", "/swing", "/pillars", "/validation", "/plan-a", "/observer", "/journal", "/regime", "/intel",
  "/market-plan", "/night-range", "/combined", "/candle-runs", "/elite-4-edge"]);
export const isRetired = (to) => RETIRED.has(String(to || "").split(/[?#]/)[0]);
