// Sizing at display time (owner, 14 Dec 2026): every backtest and paper figure on a strategy page is stored per 1 BTC per leg and
// sized here from the capital and leverage the viewer chooses. View only: the paper bots keep their own settings.
const LOT = 0.001;

/** BTC per leg for a position of capital x leverage, split over `nlegs` sold legs, rounded down to a whole lot (the site's rule). */
export const qtyFor = (cap, lev, nlegs, price) => {
  const c = Number(cap), l = Number(lev), p = Number(price), k = Math.max(1, Number(nlegs) || 1);
  if (!(c > 0) || !(l > 0) || !(p > 0)) return 0;
  return Math.floor((c * l) / k / p / LOT + 1e-6) * LOT;
};

/** One Trade Plan (owner, 30 Dec 2026 and 1 Jan 2027): each trade's part of the page's one leverage, which is the highest a trade may use.
 *  The same numbers as backend/solo.py SHARES, LIMIT and JUMP (tests/test_solo.py compares them). */
export const SOLO_SHARE = { day_up: 0.8, day_range: 0.7, night: 0.5, down: 0.5 };
export const SOLO_LIMIT = 0.1, SOLO_JUMP = 0.1;
/** Five Shield: BTC per sold leg, the smaller of the leverage's size and the loss limit's. r.jump = what the trade loses per 1 BTC if BTC jumps 10% (from the server);
 *  a trade without it (before 1 Jan 2027) has no limit. The same rule as backend/solo.py trade_qty. */
export const soloQty = (cap, lev, r) => {
  const part = r.part || 1, q = qtyFor(cap * part, soloLev(r.kind, lev), r.nlegs || 1, r.spot);
  return r.jump > 0 ? Math.min(q, Math.floor((cap * SOLO_LIMIT * part) / r.jump / LOT + 1e-6) * LOT) : q;
};
export const soloLev = (kind, lev) => Math.round((Number(lev) || 0) * (SOLO_SHARE[kind] ?? 1) * 1e4) / 1e4;

/** Delta's margin rule for sold options, the Lot Calculator's own arithmetic (backend/lotcalc.py): capital kept free comes off first and
 *  0.2% is left unused as Delta's own buttons do; each sold leg needs BTC price / leverage per BTC; `extraPerBtc` is everything else per
 *  1 BTC (wings paid in full and the fees of all legs). Used by the Saturday Fly paper page. */
export const qtyMargin = (cap, lev, price, soldLegs, extraPerBtc = 0, keepPct = 0) => {
  const c = Number(cap), l = Number(lev), p = Number(price);
  if (!(c > 0) || !(l > 0) || !(p > 0)) return 0;
  const usable = (c - Math.min(Math.max(c * (Number(keepPct) || 0) / 100, 0), c)) * (1 - 0.002);
  const need = soldLegs * (p / l) + (Number(extraPerBtc) || 0);
  return need > 0 && usable > 0 ? Math.floor(usable / need / LOT + 1e-9) * LOT : 0;
};

/** Size every row (per 1 BTC per leg: gross_btc, costs_btc, net_btc) and sum up: fixed size from `qtyOf(row)` and compounded size from
 *  `qtyOf(row, balance)`. Returns the card's figures, the year and market tables and the sized rows. Drawdown % is of the peak balance
 *  at the time (as the research card and the Saturday page); max_dd_pct_cap is the same fall against the starting capital. */
export function sizeRows(rows, qtyOf, capital) {
  const cap = Number(capital) || 0;
  let bal = cap, peak = cap, dd = 0, ddp = 0, balC = cap, peakC = cap, ddC = 0, ddpC = 0, gross = 0, costs = 0, net = 0, netC = 0;
  const out = [], years = {}, markets = {};
  for (const r of rows) {
    const q = qtyOf(r, cap), qc = qtyOf(r, Math.max(balC, 0));
    const g = (r.gross_btc || 0) * q, c = (r.costs_btc || 0) * q, p = (r.net_btc || 0) * q, pc = (r.net_btc || 0) * qc;
    gross += g; costs += c; net += p; netC += pc; bal += p; balC += pc;
    peak = Math.max(peak, bal); dd = Math.max(dd, peak - bal); ddp = peak > 0 ? Math.max(ddp, (peak - bal) / peak) : ddp;
    peakC = Math.max(peakC, balC); ddC = Math.max(ddC, peakC - balC); ddpC = peakC > 0 ? Math.max(ddpC, (peakC - balC) / peakC) : ddpC;
    const y = String(r.day || r.expiry || "").slice(0, 4), m = r.market || "—";
    const Y = (years[y] = years[y] || { year: y, trades: 0, wins: 0, net: 0, netC: 0, gross: 0 });
    Y.trades += 1; Y.wins += p > 0 ? 1 : 0; Y.net += p; Y.netC += pc; Y.gross += g;
    const M = (markets[m] = markets[m] || { market: m, trades: 0, wins: 0, net: 0, worst: 0 });
    M.trades += 1; M.wins += p > 0 ? 1 : 0; M.net += p; M.worst = Math.min(M.worst, p);
    out.push({ ...r, qty: q, gross: g, costs: c, net: p, balance: bal, drawdown: peak - bal, qty_c: qc, net_c: pc, balance_c: balC });
  }
  const nets = out.map((r) => r.net);
  const wins = nets.filter((x) => x > 0).length;
  const months = rows.length ? Math.max(1, monthsBetween(rows[0].day || rows[0].expiry, rows[rows.length - 1].day || rows[rows.length - 1].expiry)) : 1;
  return {
    rows: out, trades: rows.length, wins, losses: rows.length - wins, win_rate: rows.length ? wins / rows.length : 0, gross, costs, net, net_c: netC,
    best: nets.length ? Math.max(...nets) : 0, worst: nets.length ? Math.min(...nets) : 0, max_dd: dd, max_dd_pct: ddp, max_dd_pct_cap: cap > 0 ? dd / cap : 0, max_dd_c: ddC, max_dd_pct_c: ddpC,
    end: cap + net, end_c: cap + netC, per_month: net / months, months, years: Object.values(years), markets: Object.values(markets),
  };
}

const monthsBetween = (a, b) => {
  const d0 = new Date(a), d1 = new Date(b);
  return (d1 - d0) / (30.4375 * 86400000);
};

/** Compounded only: never more lots on one option than this, as on the One Trade Plan page (Delta's book does not fill more at one price). */
export const SATFLY_MAX = 5000;

/** The Saturday Fly backtest at any size, the shapes backend/satfly.py builds (journal rows, stats, yearly and monthly tables), so the
 *  page re-renders unchanged. qtyOf(row) gives the BTC per leg of a trade. */
export function satflyAtSize(trades, qtyOf, capital) {
  const cap = Number(capital) || 0;
  const rows = [];
  let eq = cap, pk = cap, low = cap, dd = 0, ddp = 0;
  trades.forEach((t, i) => {
    const q = qtyOf(t), gross = t.gross_btc * q, fees = t.costs_btc * q, net = gross - fees, before = eq;
    eq += net; pk = Math.max(pk, eq); low = Math.min(low, eq);
    if (pk - eq > dd) { dd = pk - eq; ddp = pk > 0 ? (pk - eq) / pk : 0; }
    rows.push({ ...t, n: i + 1, qty: Math.round(q * 1000) / 1000, credit_usd: Math.round(t.credit * q * 100) / 100, capital_before: Math.round(before * 100) / 100,
      gross: Math.round(gross * 100) / 100, fees: Math.round(fees * 100) / 100, net: Math.round(net * 100) / 100, result: net > 0 ? "Win" : "Loss",
      cumulative: Math.round((eq - cap) * 100) / 100, equity: Math.round(eq * 100) / 100, drawdown: Math.round((pk - eq) * 100) / 100, _net: net, _gross: gross, _fees: fees });
  });
  const n = rows.length;
  const wins = rows.filter((r) => r._net > 0).map((r) => r._net), losses = rows.filter((r) => r._net <= 0).map((r) => r._net);
  const sum = (xs) => xs.reduce((a, b) => a + b, 0);
  const aw = wins.length ? sum(wins) / wins.length : null, al = losses.length ? sum(losses) / losses.length : null;
  const net = sum(rows.map((r) => r._net));
  const stats = !n ? { trades: 0, wins: 0, losses: 0, win_rate: null, stops: 0, gross: 0, fees: 0, net: 0, return: null, capital: cap, final_equity: cap, best: null, worst: null,
    avg_win: null, avg_loss: null, reward_risk: null, breakeven_win_rate: null, max_dd: 0, max_dd_pct: null, lowest_balance: cap, max_qty: null } : {
    trades: n, wins: wins.length, losses: losses.length, win_rate: wins.length / n, stops: rows.filter((r) => r.exit === "Stop").length,
    gross: sum(rows.map((r) => r._gross)), fees: sum(rows.map((r) => r._fees)), net, return: cap ? net / cap : null, capital: cap, final_equity: cap + net,
    best: Math.max(...rows.map((r) => r._net)), worst: Math.min(...rows.map((r) => r._net)), avg_win: aw, avg_loss: al,
    reward_risk: aw && al ? aw / -al : null, breakeven_win_rate: aw && al ? -al / (aw - al) : null, max_dd: dd, max_dd_pct: ddp, lowest_balance: low, max_qty: Math.max(...rows.map((r) => r.qty)) };
  const line = (sub) => { const w = sub.filter((r) => r._net > 0).length; return { trades: sub.length, wins: w, win_rate: w / sub.length, gross: sum(sub.map((r) => r._gross)), fees: sum(sub.map((r) => r._fees)), net: sum(sub.map((r) => r._net)) }; };
  const group = (key) => { const m = {}; rows.forEach((r) => { (m[r.day.slice(0, key)] = m[r.day.slice(0, key)] || []).push(r); }); return Object.keys(m).sort().map((k) => [k, m[k]]); };
  let cum = 0;
  const yearly = group(4).map(([y, sub]) => { const l = line(sub); cum += l.net; return { year: y, ...l, return: cap ? l.net / cap : null, worst: Math.min(...sub.map((r) => r._net)), cumulative: cum, equity: cap + cum }; });
  if (n) { const t = line(rows); yearly.push({ year: "Total", ...t, return: cap ? net / cap : null, worst: stats.worst, cumulative: net, equity: cap + net }); }
  cum = 0;
  const monthly = group(7).map(([m, sub]) => { const l = line(sub); cum += l.net; return { month: m, ...l, cumulative: cum, equity: cap + cum }; });
  // compounded: the same rule on the balance after the previous trade
  let balC = cap, peakC = cap, ddC = 0, ddpC = 0;
  trades.forEach((t) => { const q = Math.min(qtyOf(t, Math.max(balC, 0)), SATFLY_MAX / 1000); balC += (t.gross_btc - t.costs_btc) * q; peakC = Math.max(peakC, balC); ddC = Math.max(ddC, peakC - balC); ddpC = peakC > 0 ? Math.max(ddpC, (peakC - balC) / peakC) : ddpC; });
  stats.net_c = balC - cap; stats.final_equity_c = balC; stats.max_dd_c = ddC; stats.max_dd_pct_c = ddpC;
  return { rows, stats, yearly, monthly, curve: rows.map((r) => ({ t: r.day, v: r.equity })) };
}

/** The leverage to type on Delta for a position of `total` times the capital: the next step at which the margin of the sold options takes at most 90% of the
 *  capital, so the protection and the fees can still be paid. The same steps as backend/satpaper.py type_leverage (tests/test_tradecall.py compares them). */
export const TYPE_STEPS = [5, 10, 12, 15, 20, 25, 30, 40, 50, 75, 100, 150, 200];
export const typeLeverage = (total) => TYPE_STEPS.find((x) => Number(total) / x <= 0.9 + 1e-9) || 200;
