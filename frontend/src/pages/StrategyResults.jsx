import React from "react";
import { Link } from "react-router-dom";
import { useFetch } from "@/hooks/useFetch";
import { Card, PageHead, Note, Empty } from "@/components/desk/ui";
import { n, signedUsd, ist } from "@/lib/fmt";

// Backtest Results (owner, 30 Nov 2026; admin only): each strategy's backtest in one table, with worst trade and max drawdown.
// The numbers come from the strategies' own modules (server: results.py), the same figures as their pages.
const tone = (v) => (v > 0 ? "text-teal-300" : v < 0 ? "text-red-300" : "text-slate-300");
const pct = (v, d = 1) => (v == null ? "—" : `${(v * 100).toFixed(d)}%`);
const int = (v) => (v == null ? "—" : Number(v).toLocaleString("en-US"));
const day = (s) => {
  if (!s) return "—";
  const d = new Date(`${s.slice(0, 10)}T00:00:00Z`);
  return Number.isNaN(d.getTime()) ? s : d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
};
const money = (v, cls) => (v == null ? <span className="text-slate-500">—</span> : <span className={cls || tone(v)}>{signedUsd(v)}</span>);

function Table({ rows }) {
  return (
    <div className="overflow-x-auto scroll-thin">
      <table className="desk-table" data-testid="results-table">
        <thead><tr><th>Strategy</th><th>Backtest data</th><th className="num">Trades</th><th className="num">Win trades</th><th className="num">Loss trades</th><th className="num">Win ratio</th>
          <th className="num">Gross P&L</th><th className="num">Net P&L</th><th className="num">Worst trade</th><th className="num">Max drawdown</th></tr></thead>
        <tbody>{rows.map((r, i) => {
          const first = i === 0 || rows[i - 1].strategy !== r.strategy;
          return (
            <tr key={`${r.strategy}-${r.size}-${r.basis}`} className={`align-top ${first ? "border-t-2 border-line2" : ""} ${r.main ? "" : "text-slate-400"}`}>
              <td className="max-w-[230px] whitespace-normal">
                {first ? <Link to={r.page} className="font-semibold text-amber-300 hover:underline">{r.strategy}</Link> : <span className="text-slate-500">same strategy</span>}
                <div className="text-[11px] text-slate-500">{r.size}</div>
              </td>
              <td className="max-w-[300px] whitespace-normal text-[12px]">
                <div>{day(r.from)} → {day(r.to)}</div>
                <div className="text-[11px] text-slate-500">{r.basis}</div>
              </td>
              <td className="num">{int(r.trades)}</td>
              <td className="num text-teal-300">{int(r.wins)}</td>
              <td className="num text-red-300">{int(r.losses)}</td>
              <td className="num font-semibold">{pct(r.win_rate)}</td>
              <td className="num">{money(r.gross)}{r.fees != null && <div className="text-[11px] text-slate-500">fees {signedUsd(-r.fees)}</div>}</td>
              <td className="num font-semibold">{money(r.net)}{r.return != null && <div className="text-[11px] font-normal text-slate-500">{r.return >= 0 ? "+" : "−"}{n(Math.abs(r.return) * 100, 0)}% on ${n(r.capital, 0)}</div>}</td>
              <td className="num">{money(r.worst, "text-red-300")}</td>
              <td className="num">{r.max_dd == null ? <span className="text-slate-500">—</span> : <span className="text-red-300">−${n(r.max_dd, 2)}</span>}
                {r.max_dd_pct != null && <div className="text-[11px] text-slate-500">{pct(r.max_dd_pct)} of {r.dd_of === "peak" ? "peak balance" : "capital"}</div>}</td>
            </tr>
          );
        })}</tbody>
      </table>
    </div>
  );
}

export default function StrategyResults() {
  const { data: d, error } = useFetch("/strategy-results", 120000);
  if (error && !d) return <Empty>Could not load this page: {error}</Empty>;
  if (!d) return <Empty>Loading…</Empty>;
  const rows = d.rows || [];
  const notes = rows.filter((r) => r.note);
  return (
    <div className="space-y-4" data-testid="strategy-results">
      <PageHead title="Backtest Results" sub={`Each strategy's backtest in one table · admin only · updated ${ist(d.computed_at)}`} />
      {!rows.length ? <Empty>The strategies are still loading their backtests. This page fills in a couple of minutes after a restart.</Empty> : (
        <Card title={`${d.strategies} strategies`} sub="Net P&L is after fees and GST" pad={false} testid="results-card">
          <Table rows={rows} />
        </Card>
      )}
      <Note>{d.note} Max drawdown %: fixed size = drawdown ÷ the capital; compounded = drawdown ÷ the peak balance.</Note>
      {notes.map((r) => <Note key={r.strategy + r.basis}><b className="text-slate-200">{r.strategy}, {r.basis.charAt(0).toLowerCase() + r.basis.slice(1)}:</b> {r.note}</Note>)}
    </div>
  );
}
