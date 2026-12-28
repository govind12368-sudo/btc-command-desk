import React, { useMemo, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { useSearchParams } from "react-router-dom";
import { Card, PageHead, Empty, RuleCard, usePaged, Tabs } from "@/components/desk/ui";
import SaturdayPaper from "@/pages/SaturdayPaper";
import { Btn } from "@/components/desk/forms";
import { n, signedUsd } from "@/lib/fmt";
import { Growth, TradeWall } from "@/components/desk/PageViz";
import TradeNow from "@/components/desk/TradeNow";
import SignalCheck from "@/components/desk/SignalCheck";
import { FlyRule } from "@/components/desk/RuleEasy";
import { useViewSize, ViewSizeBar } from "@/components/desk/ViewSize";
import { qtyFor, satflyAtSize } from "@/lib/sizing";

// Owner, 14 Dec 2026: the admin picks any capital and leverage at the top of the page and every figure (totals, tables, journal) is
// re-sized from the per-BTC backtest rows. View only; users keep the fixed $4,000 page.
const SAT_RULE = "Size per leg = capital × leverage ÷ BTC index at entry, rounded down to 0.001 BTC (the backtest's rule; the paper bot uses Delta's margin rule instead), half of that when BTC's 30-day volatility at entry is above 55.2%. Fixed: the same capital every week.";

// Saturday Fly, closed on Saturday at 17:04 since 25 Dec 2026 (owner, 30 Nov 2026 as "Saturday SL 2x"; the 2x stop was removed on 18 Dec 2026): the backtest journal at $4,000, fixed size, every entry listed. Read-only: nothing on
// this page places an order. Users get dates, P&L and capital only (server: viewer.satfly_view); the rule is shown to the admin.
// Worst trade and max drawdown are not on this page (owner, 30 Nov 2026): they are on Backtest Results (admin only).
const tone = (v) => (v > 0 ? "text-teal-300" : v < 0 ? "text-red-300" : "text-slate-300");
const pct = (v, d = 1) => (v == null ? "—" : `${(v * 100).toFixed(d)}%`);
const usd0 = (v) => (v == null ? "—" : `$${n(v, 0)}`);
const usd2 = (v) => (v == null ? "—" : `$${n(v, 2)}`);
const dmy = (iso) => (iso ? new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }) : "—");

function Stat({ label, value, sub, cls = "text-slate-50", testid }) {
  return (
    <div className="rounded-lg border border-line bg-panel2/60 px-3 py-2.5" data-testid={testid}>
      <div className="text-[11.5px] text-slate-400">{label}</div>
      <div className={`font-mono text-lg font-bold ${cls}`}>{value}</div>
      {sub && <div className="text-[11px] text-slate-500">{sub}</div>}
    </div>
  );
}

function Totals({ s, viewer }) {
  return (
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5" data-testid="sat-totals">
      <Stat testid="sat-net" label="Net profit, after fees" value={signedUsd(s.net)} cls={tone(s.net)} sub={`${signedUsd(s.net / Math.max(s.trades, 1))} a trade`} />
      <Stat testid="sat-capital" label="Capital at the end" value={usd2(s.final_equity)} sub={`from ${usd0(s.capital)} · ${s.return >= 0 ? "+" : ""}${pct(s.return, 0)}`} />
      <Stat label="Win ratio" value={pct(s.win_rate)} sub={`${s.wins} won · ${s.losses} lost`} />
      <Stat label="Trades" value={s.trades} sub={viewer || !s.stops ? viewer ? "one a week" : "one a week · closed at 17:04" : `one a week · ${s.stops} closed by the stop`} />
      <Stat label="Gross profit" value={signedUsd(s.gross)} cls={tone(s.gross)} sub={`before fees · fees + GST ${signedUsd(-s.fees)}`} />
      {!viewer && s.net_c != null && <>
        <Stat label="Net, compounded" value={signedUsd(s.net_c)} cls={tone(s.net_c)} sub={`size from the balance after each trade · end ${usd0(s.final_equity_c)}`} />
        <Stat label="Worst trade" value={signedUsd(s.worst)} cls="text-red-300" sub={`${pct(s.worst / Math.max(s.capital, 1), 1)} of the capital · best ${signedUsd(s.best)}`} />
        <Stat label="Max drawdown, fixed" value={usd0(s.max_dd)} cls="text-red-300" sub={`${pct(s.max_dd_pct, 1)} of the peak · lowest balance ${usd0(s.lowest_balance)}`} />
        <Stat label="Max drawdown, compounded" value={usd0(s.max_dd_c)} cls="text-red-300" sub={`${pct(s.max_dd_pct_c, 1)} of the peak balance`} />
      </>}
      {!viewer && <>
        <Stat label="Average win" value={signedUsd(s.avg_win)} cls="text-teal-300" sub={`${s.wins} winning trades`} />
        <Stat label="Average loss" value={signedUsd(s.avg_loss)} cls="text-red-300" sub={`${s.losses} losing trades`} />
        <Stat label="Reward ÷ risk" value={s.reward_risk == null ? "—" : s.reward_risk.toFixed(2)} sub="average win ÷ average loss" />
        <Stat label="Win ratio to break even" value={pct(s.breakeven_win_rate)} sub={`now ${pct(s.win_rate)}`} />
        <Stat label="Size" value={`${s.max_qty?.toFixed(3)} BTC`} sub="largest size per leg" />
      </>}
    </div>
  );
}

function Yearly({ rows, capital }) {
  return (
    <Card title="Yearly" sub={`Net after fees. Return = net of the year ÷ the $${n(capital, 0)} capital.`}>
      <div className="overflow-x-auto scroll-thin"><table className="desk-table" data-testid="sat-yearly">
        <thead><tr><th>Year</th><th className="num">Trades</th><th className="num">Win %</th><th className="num">Gross</th><th className="num">Fees</th><th className="num">Net</th>
          <th className="num" title="Net of the year ÷ the starting capital">Return</th><th className="num" title="Capital at the end of the year">Capital</th></tr></thead>
        <tbody>{rows.map((y) => (
          <tr key={y.year} className={y.year === "Total" ? "border-t-2 border-line2 font-semibold" : ""}>
            <td>{y.year}</td><td className="num">{y.trades}</td><td className="num">{pct(y.win_rate)}</td><td className={`num ${tone(y.gross)}`}>{signedUsd(y.gross, 0)}</td>
            <td className="num">{signedUsd(-y.fees, 0)}</td><td className={`num font-semibold ${tone(y.net)}`}>{signedUsd(y.net, 0)}</td>
            <td className={`num font-semibold ${tone(y.return)}`}>{y.return == null ? "—" : `${y.return >= 0 ? "+" : "−"}${Math.abs(y.return * 100).toFixed(1)}%`}</td>
            <td className="num">{usd0(y.equity)}</td>
          </tr>))}</tbody>
      </table></div>
    </Card>
  );
}

function Monthly({ rows }) {
  return (
    <Card title="Monthly" sub="Newest first. Losing months are red.">
      <div className="max-h-[330px] overflow-auto scroll-thin">
        <table className="desk-table" data-testid="sat-monthly">
          <thead className="sticky top-0 bg-panel2"><tr><th>Month</th><th className="num">Trades</th><th className="num">Win %</th><th className="num">Net</th><th className="num">Cumulative</th><th className="num">Capital</th></tr></thead>
          <tbody>{[...rows].reverse().map((m) => (
            <tr key={m.month} className={m.net < 0 ? "bg-red-500/10" : ""}><td className={`font-mono ${m.net < 0 ? "text-red-300" : ""}`}>{m.month}</td><td className="num">{m.trades}</td>
              <td className="num">{pct(m.win_rate, 0)}</td><td className={`num font-semibold ${m.net < 0 ? "text-red-400" : tone(m.net)}`}>{signedUsd(m.net, 0)}</td>
              <td className={`num ${tone(m.cumulative)}`}>{signedUsd(m.cumulative, 0)}</td><td className="num">{usd0(m.equity)}</td></tr>))}</tbody>
        </table>
      </div>
    </Card>
  );
}

const CSV_COLS = [["n", "#"], ["entry_ist", "Entry (IST)"], ["day", "Expiry day"], ["spot", "BTC index at entry"], ["body", "Body strike (sold put + call)"], ["wing_put", "Put wing (bought)"],
  ["wing_call", "Call wing (bought)"], ["qty", "Size (BTC per leg)"], ["rv30", "BTC 30-day volatility at entry"], ["share", "Share of the full size"], ["credit_usd", "Credit received ($)"], ["exit", "Exit"], ["exit_ist", "Exit time (IST)"], ["settle", "Settlement price"],
  ["capital_before", "Capital before trade ($)"], ["gross", "Gross P&L ($)"], ["fees", "Fees + GST ($)"], ["net", "Net P&L ($)"], ["result", "Result"], ["cumulative", "Cumulative net profit ($)"],
  ["equity", "Capital after trade ($)"]];

function downloadCsv(rows, cap) {
  const esc = (v) => (v == null ? "" : /[",\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : String(v));
  const text = [CSV_COLS.map(([, h]) => esc(h)).join(","), ...rows.map((r) => CSV_COLS.map(([k]) => esc(r[k])).join(","))].join("\n");
  const u = URL.createObjectURL(new Blob([text], { type: "text/csv" }));
  const a = document.createElement("a");
  a.href = u; a.download = `saturday_fly_${Math.round(cap)}_fixed_journal.csv`; a.click();
  setTimeout(() => URL.revokeObjectURL(u), 2000);
}

function Journal({ trades, viewer, capital }) {
  const [order, setOrder] = useState("new");
  const [only, setOnly] = useState("all");
  const list = useMemo(() => {
    const f = trades.filter((r) => (only === "all" ? true : only === "loss" ? r.net <= 0 : only === "stop" ? r.exit === "Stop" : r.net > 0));
    return order === "new" ? [...f].reverse() : f;
  }, [trades, order, only]);
  const [shown, footer] = usePaged(list, 60, order + only);
  const pill = (on) => `rounded-sm border px-2 py-1 text-[11.5px] ${on ? "border-amber-400/60 bg-amber-500/15 text-amber-300" : "border-line text-slate-400 hover:text-slate-100"}`;
  const filters = [["all", "All"], ["win", "Wins"], ["loss", "Losses"], ...(viewer || !trades.some((r) => r.exit === "Stop") ? [] : [["stop", "Closed by the stop"]])];
  return (
    <Card title="Journal: every entry" sub={`${list.length} of ${trades.length} trades · ${order === "new" ? "newest first" : "oldest first"}`} testid="sat-journal" pad={false}
      right={<div className="flex flex-wrap items-center gap-1.5">
        {filters.map(([k, label]) => <button key={k} type="button" className={pill(only === k)} onClick={() => setOnly(k)} data-testid={`sat-filter-${k}`}>{label}</button>)}
        <button type="button" className={pill(false)} onClick={() => setOrder(order === "new" ? "old" : "new")}>{order === "new" ? "Oldest first" : "Newest first"}</button>
        {!viewer && <Btn tone="ghost" onClick={() => downloadCsv(trades, capital)}>Download (CSV)</Btn>}
      </div>}>
      <div className="overflow-x-auto scroll-thin">
        <table className="desk-table">
          <thead><tr><th className="num">#</th>{!viewer && <th title="Friday, 21:30 IST">Entry</th>}<th title="Saturday, 17:30 IST">Expiry</th>
            {!viewer && <><th className="num" title="BTC index at entry">BTC</th><th className="num" title="Strike of the put and call sold">Sold</th><th className="num" title="Strikes of the put and call bought">Wings put / call</th><th className="num" title="BTC per leg">Size</th><th className="num" title="BTC's 30-day volatility at the entry; above 55.2% the trade is half size">Vol</th><th className="num">Credit</th><th>Exit</th></>}
            <th className="num">Gross</th><th className="num">Fees</th><th className="num">Net</th>{viewer && <th>Result</th>}<th className="num" title="Cumulative net profit">Cumulative</th><th className="num" title="Capital after the trade">Capital</th></tr></thead>
          <tbody>{shown.map((r) => (
            <tr key={r.n} className={r.net <= 0 ? "bg-red-500/[0.06]" : ""}>
              <td className="num text-slate-500">{r.n}</td>
              {!viewer && <td className="whitespace-nowrap font-mono">{r.entry_ist.slice(2, 10)}</td>}
              <td className="whitespace-nowrap font-mono">{viewer ? dmy(r.day) : r.day.slice(2)}</td>
              {!viewer && <>
                <td className="num">{n(r.spot, 0)}</td><td className="num">{n(r.body, 0)}</td><td className="num whitespace-nowrap">{n(r.wing_put, 0)} / {n(r.wing_call, 0)}</td>
                <td className="num whitespace-nowrap">{r.qty.toFixed(3)}{r.share < 1 ? <span className="ml-1 text-[10.5px] text-slate-500">half</span> : null}</td><td className="num" title="At or above 55.2% the trade is half size">{r.rv30 == null ? "—" : pct(r.rv30, 0)}</td><td className="num">{usd2(r.credit_usd)}</td>
                <td className="whitespace-nowrap text-[12px]">{r.exit === "Stop" ? <span className="text-amber-300">Stop {r.exit_ist.slice(5)}</span> : <span className="text-slate-400">{r.exit === "Settle" ? `Settled ${n(r.settle, 0)}` : `Closed 17:04, cost ${n(r.cost_close, 0)}`}</span>}</td>
              </>}
              <td className={`num ${tone(r.gross)}`}>{signedUsd(r.gross)}</td><td className="num">{signedUsd(-r.fees)}</td>
              <td className={`num font-semibold ${tone(r.net)}`}>{signedUsd(r.net)}</td>
              {viewer && <td className={r.net > 0 ? "text-teal-300" : "text-red-300"}>{r.result}</td>}
              <td className={`num ${tone(r.cumulative)}`}>{signedUsd(r.cumulative)}</td><td className="num">{usd2(r.equity)}</td>
            </tr>))}</tbody>
        </table>
      </div>
      {footer}
    </Card>
  );
}

export default function SaturdaySL2x() {
  const { data: d, error } = useFetch("/saturday-sl2x");
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "paper" ? "paper" : "backtest";
  const vs = useViewSize("satfly", d?.capital ? { cap: d.capital, lev: d.leverage } : null);
  // the admin's figures at the chosen size, from the per-BTC rows; users get the server's fixed $4,000 figures unchanged
  const sized = useMemo(() => (d && !d.viewer && d.trades?.[0]?.net_btc != null && vs.ready ? satflyAtSize(d.trades, (t, bal) => qtyFor((bal ?? vs.size.cap) * (t.share ?? 1), vs.size.lev, 1, t.spot), vs.size.cap) : null), [d, vs.ready, vs.size.cap, vs.size.lev]);
  if (error && !d) return <Empty>Could not load this page: {error}</Empty>;
  if (!d) return <Empty>Loading…</Empty>;
  const viewer = !!d.viewer;
  const s = sized ? sized.stats : d.stats;
  const yearly = sized ? sized.yearly : d.yearly, monthly = sized ? sized.monthly : d.monthly, trades = sized ? sized.rows : d.trades, curve = sized ? sized.curve : d.curve;
  const capital = sized ? vs.size.cap : d.capital;
  const sizeLabel = sized ? `$${n(vs.size.cap, 0)} × ${n(vs.size.lev, 0)}x · Fixed capital · half size in volatile weeks` : d.size_label;
  // Paper trading sits under this page as an admin-only tab (owner, 5 Dec 2026). Users see the backtest page only, as before.
  const tabs = !viewer && <Tabs testid="sat-tabs" value={tab} onChange={(k) => setParams(k === "paper" ? { tab: "paper" } : {}, { replace: true })} items={[["backtest", "Backtest"], ["paper", "Paper trading"]]} />;
  if (!viewer && tab === "paper") {
    return (
      <div className="space-y-4" data-testid="saturday-sl2x">
        <PageHead title={d.name} sub="Paper trading · live on Delta's prices · paper only, no orders are placed" right={tabs} />
        <SignalCheck s="fly" />
        <TradeNow s="fly" />
        <SaturdayPaper embedded />
      </div>
    );
  }
  if (!s?.trades) return <Empty>No trades to show yet.</Empty>;
  return (
    <div className="space-y-4" data-testid="saturday-sl2x">
      <PageHead title={d.name} sub={`${sizeLabel} · backtest ${dmy(d.first_day)} → ${dmy(d.last_day)}`} right={tabs || undefined} />
      {!viewer && <FlyRule />}
      {!viewer && <SignalCheck s="fly" />}
      <div className={`grid items-start gap-4 ${viewer ? "" : "xl:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)]"}`}>
        {!viewer && <TradeNow s="fly" />}
        <div className="min-w-0 space-y-4"><TradeWall title="Every Saturday since 2024" sub="backtest, one square a week" testid="sat-wall" items={trades.map((t) => ({ day: t.day, net: t.net, text: viewer ? "" : `BTC ${n(t.spot, 0)} to ${n(t.settle, 0)}, profit zone ${n(t.wing_put, 0)} to ${n(t.wing_call, 0)} around ${n(t.body, 0)}` }))} />
          {curve?.length > 1 && <Growth title="Capital after each trade" sub={viewer ? `From ${usd0(capital)}, fixed capital` : `From ${usd0(capital)}, fixed capital, half size in volatile weeks`} points={curve.map((c) => [c.t, c.v])} start={capital} drop={!viewer} color="#8b5cf6" testid="sat-curve" />}</div>
      </div>
      {!viewer && <ViewSizeBar vs={vs} rule={SAT_RULE} testid="sat-view" />}
      <Totals s={s} viewer={viewer} />
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <Yearly rows={yearly} capital={capital} />
        <Monthly rows={monthly} />
      </div>
      <Journal trades={trades} viewer={viewer} capital={capital} />
      {/* The strategy rule sits at the bottom of the page (owner, 1 Dec 2026). Admin only. */}
      {!viewer && <RuleCard items={d.rules} testid="sat-rule" />}
    </div>
  );
}
