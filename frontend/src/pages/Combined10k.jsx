import React, { useMemo, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { Card, PageHead, Empty, Note, RuleCard, usePaged } from "@/components/desk/ui";
import { Btn } from "@/components/desk/forms";
import { n, signedUsd } from "@/lib/fmt";

// Combined $10,000 25x (owner, 4 Dec 2026; admin only): Option Picks + Saturday SL 2x from one pot, fixed capital.
// Summary on top, then risk : reward, then every trade, then the rule. Read-only: nothing on this page places an order.
// One request for a static journal (server: combined.py); no live prices, no polling.
const tone = (v) => (v > 0 ? "text-teal-300" : v < 0 ? "text-red-300" : "text-slate-300");
const pct = (v, d = 1) => (v == null ? "—" : `${(v * 100).toFixed(d)}%`);
const usd0 = (v) => (v == null ? "—" : `$${n(v, 0)}`);
const usd2 = (v) => (v == null ? "—" : `$${n(v, 2)}`);
const ratio = (v) => (v == null ? "—" : `1 : ${v.toFixed(2)}`);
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

function Summary({ s, rr }) {
  return (
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6" data-testid="cmb-summary">
      <Stat testid="cmb-net" label="Net profit = cumulative profit" value={signedUsd(s.net)} cls={tone(s.net)} sub={`after fees · ${signedUsd(s.net / Math.max(s.trades, 1))} a trade`} />
      <Stat testid="cmb-capital" label="Capital at the end" value={usd2(s.final_equity)} sub={`from ${usd0(s.capital)} · fixed size`} />
      <Stat testid="cmb-trades" label="Total trades" value={n(s.trades, 0)} sub={`${s.wins} won · ${s.losses} lost`} />
      <Stat label="Win ratio" value={pct(s.win_rate)} sub={`needs ${pct(s.breakeven_win_rate)} to break even`} />
      <Stat label="Gross profit" value={signedUsd(s.gross)} cls={tone(s.gross)} sub="before fees" />
      <Stat label="Fees + GST" value={signedUsd(-s.fees)} cls="text-slate-200" sub={`${pct(s.fees / Math.max(s.gross, 1), 0)} of the gross`} />
      <Stat testid="cmb-rr" label="Risk : reward by rule" value={rr.planned} sub={`stop at ${rr.stop_multiple}x the credit`} cls="text-amber-300" />
      <Stat label="Risk : reward in the journal" value={ratio(rr.realised)} sub="average loss : average win" cls="text-amber-300" />
      <Stat label="Average win / loss" value={<span><span className="text-teal-300">{signedUsd(s.avg_win, 0)}</span> <span className="text-slate-500">/</span> <span className="text-red-300">{signedUsd(s.avg_loss, 0)}</span></span>} sub="per trade" />
      <Stat testid="cmb-worst" label="Worst trade" value={signedUsd(s.worst)} cls="text-red-300" sub={`${pct(-s.worst / s.capital, 0)} of the capital`} />
      <Stat testid="cmb-dd" label="Max drawdown" value={usd2(s.max_dd)} cls="text-red-300" sub={`${pct(s.max_dd_pct, 0)} of the starting capital`} />
      <Stat label="Lowest capital" value={usd2(s.lowest_balance)} sub={`largest size ${s.max_qty?.toFixed(3)} BTC`} />
    </div>
  );
}

function RiskReward({ rr, parts, s }) {
  return (
    <Card title="Risk : reward" sub="By rule both strategies risk one credit to keep one credit (stop at 2x). The table shows what the journal actually gave." testid="cmb-riskreward">
      <div className="overflow-x-auto scroll-thin"><table className="desk-table">
        <thead><tr><th>Strategy</th><th className="num">By rule</th><th className="num" title="Average loss : average win">In the journal</th><th className="num">Average win</th><th className="num">Average loss</th>
          <th className="num">Win ratio</th><th className="num" title="Win ratio at which average wins and losses cancel out">Needed to break even</th><th className="num">Trades</th><th className="num">Net</th><th className="num">Worst trade</th></tr></thead>
        <tbody>
          {parts.map((p) => (
            <tr key={p.strategy}><td className="font-semibold">{p.strategy}</td><td className="num">{rr.planned}</td><td className="num font-semibold text-amber-300">{ratio(p.reward_risk)}</td>
              <td className="num text-teal-300">{signedUsd(p.avg_win, 0)}</td><td className="num text-red-300">{signedUsd(p.avg_loss, 0)}</td><td className="num font-semibold">{pct(p.win_rate)}</td>
              <td className="num">{pct(p.breakeven_win_rate)}</td><td className="num">{n(p.trades, 0)}</td><td className={`num font-semibold ${tone(p.net)}`}>{signedUsd(p.net, 0)}</td><td className="num text-red-300">{signedUsd(p.worst, 0)}</td></tr>))}
          <tr className="border-t-2 border-line2 font-semibold"><td>Combined</td><td className="num">{rr.planned}</td><td className="num text-amber-300">{ratio(rr.realised)}</td>
            <td className="num text-teal-300">{signedUsd(rr.avg_win, 0)}</td><td className="num text-red-300">{signedUsd(rr.avg_loss, 0)}</td><td className="num">{pct(rr.win_rate)}</td>
            <td className="num">{pct(rr.breakeven_win_rate)}</td><td className="num">{n(s.trades, 0)}</td><td className={`num ${tone(s.net)}`}>{signedUsd(s.net, 0)}</td><td className="num text-red-300">{signedUsd(s.worst, 0)}</td></tr>
        </tbody>
      </table></div>
      {rr.saturday_wing_loss != null && (
        <Note tone="amber" className="mt-3">
          Risk at this size: if BTC ends a Saturday beyond a wing, that one trade loses about {usd0(rr.saturday_wing_loss)} ({pct(rr.saturday_wing_loss_pct, 0)} of the {usd0(s.capital)});
          the largest such loss in these weeks would have been {usd0(rr.saturday_wing_loss_max)}. The drawdown in this journal reached {usd0(s.max_dd)}, more than the starting capital.
        </Note>
      )}
    </Card>
  );
}

function Yearly({ rows, capital }) {
  return (
    <Card title="By year" sub={`Net after fees. Return = net of the year ÷ the ${usd0(capital)} capital.`}>
      <div className="overflow-x-auto scroll-thin"><table className="desk-table" data-testid="cmb-yearly">
        <thead><tr><th>Year</th><th className="num">Trades</th><th className="num">Win trades</th><th className="num">Loss trades</th><th className="num">Win ratio</th><th className="num">Gross</th><th className="num">Fees</th>
          <th className="num">Net</th><th className="num">Return</th><th className="num">Worst trade</th><th className="num" title="Capital at the end of the year">Capital</th></tr></thead>
        <tbody>{rows.map((y) => (
          <tr key={y.year} className={y.year === "Total" ? "border-t-2 border-line2 font-semibold" : ""}>
            <td>{y.year}</td><td className="num">{y.trades}</td><td className="num text-teal-300">{y.wins}</td><td className="num text-red-300">{y.losses}</td><td className="num">{pct(y.win_rate)}</td>
            <td className={`num ${tone(y.gross)}`}>{signedUsd(y.gross, 0)}</td><td className="num">{signedUsd(-y.fees, 0)}</td><td className={`num font-semibold ${tone(y.net)}`}>{signedUsd(y.net, 0)}</td>
            <td className={`num ${tone(y.return)}`}>{y.return == null ? "—" : `${y.return >= 0 ? "+" : "−"}${Math.abs(y.return * 100).toFixed(0)}%`}</td>
            <td className="num text-red-300">{signedUsd(y.worst, 0)}</td><td className="num">{usd0(y.equity)}</td>
          </tr>))}</tbody>
      </table></div>
    </Card>
  );
}

const CSV_COLS = [["n", "#"], ["strategy", "Strategy"], ["entry_ist", "Entry (IST)"], ["day", "Expiry day"], ["price", "BTC price at entry"], ["strike", "Strike sold (put + call)"], ["wing_put", "Put wing (bought)"],
  ["wing_call", "Call wing (bought)"], ["qty", "Size (BTC per leg)"], ["credit_usd", "Credit received ($)"], ["exit", "How it ended"], ["gross", "Gross P&L ($)"], ["fees", "Fees + GST ($)"], ["net", "Net P&L ($)"],
  ["result", "Result"], ["cumulative", "Cumulative profit ($)"], ["equity", "Capital after trade ($)"]];

function downloadCsv(rows) {
  const esc = (v) => (v == null ? "" : /[",\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : String(v));
  const text = [CSV_COLS.map(([, h]) => esc(h)).join(","), ...rows.map((r) => CSV_COLS.map(([k]) => esc(r[k])).join(","))].join("\n");
  const u = URL.createObjectURL(new Blob([text], { type: "text/csv" }));
  const a = document.createElement("a");
  a.href = u; a.download = "combined_10000_25x_fixed_journal.csv"; a.click();
  setTimeout(() => URL.revokeObjectURL(u), 2000);
}

// "Stop/Settle" = put leg stopped, call leg held to expiry (Option Picks); "Stop" or "Settle" for the Saturday trade.
const ended = (r) => {
  const word = (x) => (x === "Stop" ? "stopped" : "settled");
  if (r.strategy === "Option Picks" && r.exit.includes("/")) { const [p, c] = r.exit.split("/"); return `Put ${word(p)} · call ${word(c)}`; }
  return r.exit === "Stop" ? "Closed by the stop" : "Held to expiry";
};

function Journal({ trades }) {
  const [order, setOrder] = useState("new");
  const [only, setOnly] = useState("all");
  const list = useMemo(() => {
    const f = trades.filter((r) => (only === "all" ? true : only === "loss" ? r.net <= 0 : only === "win" ? r.net > 0 : only === "picks" ? r.strategy === "Option Picks" : r.strategy === "Saturday SL 2x"));
    return order === "new" ? [...f].reverse() : f;
  }, [trades, order, only]);
  const [shown, footer] = usePaged(list, 50, order + only);
  const pill = (on) => `rounded-sm border px-2 py-1 text-[11.5px] ${on ? "border-amber-400/60 bg-amber-500/15 text-amber-300" : "border-line text-slate-400 hover:text-slate-100"}`;
  const filters = [["all", "All"], ["picks", "Option Picks"], ["sat", "Saturday SL 2x"], ["win", "Wins"], ["loss", "Losses"]];
  return (
    <Card title="Journal: every trade" sub={`${list.length} of ${trades.length} trades · ${order === "new" ? "newest first" : "oldest first"}`} testid="cmb-journal" pad={false}
      right={<div className="flex flex-wrap items-center gap-1.5">
        {filters.map(([k, label]) => <button key={k} type="button" className={pill(only === k)} onClick={() => setOnly(k)} data-testid={`cmb-filter-${k}`}>{label}</button>)}
        <button type="button" className={pill(false)} onClick={() => setOrder(order === "new" ? "old" : "new")}>{order === "new" ? "Oldest first" : "Newest first"}</button>
        <Btn tone="ghost" onClick={() => downloadCsv(trades)}>Download (CSV)</Btn>
      </div>}>
      <div className="overflow-x-auto scroll-thin">
        <table className="desk-table">
          <thead><tr><th className="num">#</th><th>Strategy</th><th title="Option Picks expires the same day at 17:30 IST; the Saturday trade expires on Saturday at 17:30 IST">Entry (IST)</th><th className="num" title="BTC price at entry">BTC</th><th className="num" title="Strike of the put and call sold">Sold</th>
            <th className="num" title="BTC per leg">Size</th><th className="num">Credit</th><th>How it ended</th><th className="num">Gross</th><th className="num">Fees</th><th className="num">Net</th><th>Result</th>
            <th className="num" title="Cumulative net profit">Cumulative</th><th className="num" title="Capital after the trade">Capital</th></tr></thead>
          <tbody>{shown.map((r) => (
            <tr key={r.n} className={r.net <= 0 ? "bg-red-500/[0.06]" : ""}>
              <td className="num text-slate-500">{r.n}</td>
              <td className={`whitespace-nowrap text-[12px] ${r.strategy === "Saturday SL 2x" ? "text-amber-300" : "text-slate-300"}`}>{r.strategy}</td>
              <td className="whitespace-nowrap font-mono" title={`Expiry ${r.day} 17:30 IST`}>{r.entry_ist.slice(2)}</td>
              <td className="num">{n(r.price, 0)}</td><td className="num" title={r.wing_put ? `Wings bought: ${n(r.wing_put, 0)} / ${n(r.wing_call, 0)}` : undefined}>{n(r.strike, 0)}</td>
              <td className="num">{r.qty.toFixed(3)}</td><td className="num">{usd2(r.credit_usd)}</td><td className="whitespace-nowrap text-[12px] text-slate-400">{ended(r)}</td>
              <td className={`num ${tone(r.gross)}`}>{signedUsd(r.gross)}</td><td className="num">{signedUsd(-r.fees)}</td><td className={`num font-semibold ${tone(r.net)}`}>{signedUsd(r.net)}</td>
              <td className={r.net > 0 ? "text-teal-300" : "text-red-300"}>{r.result}</td>
              <td className={`num ${tone(r.cumulative)}`}>{signedUsd(r.cumulative, 0)}</td><td className="num">{usd0(r.equity)}</td>
            </tr>))}</tbody>
        </table>
      </div>
      {footer}
    </Card>
  );
}

export default function Combined10k() {
  const { data: d, error } = useFetch("/combined-10k");
  if (error && !d) return <Empty>Could not load this page: {error}</Empty>;
  if (!d) return <Empty>Loading…</Empty>;
  const s = d.stats;
  if (!s?.trades) return <Empty>No trades to show yet.</Empty>;
  const c = d.counts || {};
  return (
    <div className="space-y-4" data-testid="combined-10k">
      <PageHead title={d.name} sub={`Option Picks + Saturday SL 2x from one pot · ${d.size_label} · backtest at real traded prices, ${dmy(d.first_day)} → ${dmy(d.last_day)} · not live trading`} />
      <Summary s={s} rr={d.risk_reward} />
      <RiskReward rr={d.risk_reward} parts={d.by_strategy} s={s} />
      <Yearly rows={d.yearly} capital={d.capital} />
      <Journal trades={d.trades} />
      <p className="text-[11.5px] text-slate-500" data-testid="cmb-counts">
        In the journal: {c.picks_traded} Option Picks days and {c.saturday_traded} Saturdays. Left out: {c.picks_saturday_expiry_skipped} Option Picks days that expire on a Saturday (combination rule),
        and {c.picks_no_real_trade} Option Picks days and {c.saturday_no_real_trade} Saturdays on which a leg did not really trade on Delta.
      </p>
      <RuleCard items={d.rules} testid="cmb-rule" />
    </div>
  );
}
