// Taken off the menu for everyone, admin too (owner, 28 Nov 2026): pages built on the scalp signals and the Plan A / Day-type
// switch, which did not show an edge. Nothing is deleted: the routes, Auto-Trade, alerts and background jobs keep running, and
// removing a path here brings the page back. Users also get 403 from their data (backend ui_prefs.RETIRED).
// Market Intelligence joined the list on 14 Dec 2026 (owner: server load; its liquidation feeds, Binance candles and forecasts fed
// no strategy). Its background workers no longer run; the route still answers with what is in memory.
export const RETIRED = new Set(["/scalping", "/swing", "/pillars", "/validation", "/plan-a", "/observer", "/journal", "/regime", "/intel"]);
export const isRetired = (to) => RETIRED.has(String(to || "").split(/[?#]/)[0]);
