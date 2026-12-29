import React, { useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { useFetch } from "@/hooks/useFetch";
import { api, errText } from "@/lib/api";
import { Card, PageHead, Note } from "@/components/desk/ui";
import { StepsRule } from "@/components/desk/RuleEasy";
import { Btn } from "@/components/desk/forms";
import { n, signedUsd } from "@/lib/fmt";
import { Growth, MonthMap, TradeBars } from "@/components/desk/PageViz";
import TradeNow from "@/components/desk/TradeNow";
import SignalCheck from "@/components/desk/SignalCheck";
import TradeCall from "@/components/desk/TradeCall";
import SkipDays from "@/components/desk/SkipDays";
import { OneSizeBar, useOneSize } from "@/components/desk/OneSize";

// Option Picks at 17:03, secure with profit (owner, 29 Dec 2026). The owner's page: the call, one capital and one leverage, the rule, the results. Users see trades and results only.
const tone = (v) => (v > 0 ? "text-teal-300" : v < 0 ? "text-red-300" : "text-slate-300");
const pct = (v, d = 1) => (v == null ? "—" : `${(v * 100).toFixed(d)}%`);
const STATUS_TONE = { OPEN: "text-sky-300", CLOSED: "text-slate-200", SKIPPED: "text-slate-400", MISSED: "text-amber-300" };
const usd0 = (v) => `$${n(v, 0)}`;
const dmy = (iso) => (iso ? new Date(`${iso}T00:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "—");

function Stat({ label, value, sub, cls = "text-slate-50" }) {
  return (
    <div className="rounded-lg border border-line bg-panel2/60 px-3 py-2.5">
      <div className="text-[11.5px] text-slate-400">{label}</div>
      <div className={`font-mono text-lg font-bold ${cls}`}>{value}</div>
      {sub && <div className="text-[11px] text-slate-500">{sub}</div>}
    </div>
  );
}

// The same totals strip as Elite 4 Edge: trades, win ratio, gross, fees and net (no drawdown: owner, 27 Nov 2026).
function Totals({ s, viewer, testid = "opt-totals" }) {
  if (!s) return null;
  const per = s.trades ? s.net / s.trades : null;
  return (
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5" data-testid={testid}>
      <Stat label="Trades (closed)" value={s.trades} sub={`${s.wins} won · ${s.losses} lost`} />
      <Stat label="Win ratio" value={pct(s.win_rate, 0)} sub="net after fees > 0" />
      <Stat label="Gross P&L" value={signedUsd(s.gross)} cls={tone(s.gross)} sub="before fees" />
      <Stat label="Fees" value={signedUsd(-s.fees)} cls="text-slate-300" sub="Delta option fees + 18% GST" />
      <Stat label="Net P&L" value={signedUsd(s.net)} cls={tone(s.net)} sub={per != null ? `${signedUsd(per)} a trade` : null} />
    </div>
  );
}

function legsText(legs) {
  return (legs || []).map((l) => `${l.side} ${l.sym} ${l.qty != null ? `${l.qty.toFixed(3)} BTC ` : ""}@ ${n(l.fill, 1)}${l.exit ? ` → ${l.exit} ${n(l.exit_price, 1)}${l.stop_ist ? ` (${l.stop_ist})` : ""}` : ""}`).join("  ·  ");
}

function RealData({ rows, notChecked, viewer }) {
  return (
    <Card title={viewer ? "Backtest results" : "Real-data backtest on Delta Exchange India"} sub={viewer ? "Net after fees. Backtest, not live trades." : "Every trade rebuilt from Delta's own mark prices, official settlement index and fee record, including the settlement fee on options that expire in the money."} testid="opt-realdata">
      <div className="overflow-x-auto scroll-thin">
        <table className="desk-table">
          <thead><tr>{!viewer && <th>Size</th>}<th>Period</th><th className="num">Trades</th><th className="num">Win %</th><th className="num">Gross</th><th className="num">Fees</th><th className="num">Net</th><th className="num">Return</th><th className="num">Net 2024</th><th className="num">Net 2025</th><th className="num">Net 2026</th>{!viewer && <th>Verdict</th>}</tr></thead>
          <tbody>{rows.map((r) => (
            <tr key={r.period}>
              {!viewer && <td className="text-[12px]">{r.size}</td>}<td className="whitespace-nowrap text-[12px]">{r.period}</td>
              <td className="num">{r.trades}<div className="text-[11px] text-slate-500">{r.wins} won · {r.losses} lost</div></td><td className="num">{pct(r.win_rate)}</td>
              <td className={`num ${tone(r.gross)}`}>{signedUsd(r.gross, 0)}</td><td className="num">{signedUsd(-r.fees, 0)}</td>
              <td className={`num font-semibold ${tone(r.net)}`}>{signedUsd(r.net, 0)}</td><td className={`num ${tone(r.return)}`}>{r.return >= 0 ? "+" : ""}{pct(r.return, 0)}</td>
              {["2024", "2025", "2026"].map((y) => <td key={y} className={`num ${tone(r.years[y])}`}>{r.years[y] ? signedUsd(r.years[y], 0) : "—"}</td>)}
              {!viewer && <td className="max-w-[320px] text-[12px] text-slate-300">{r.verdict || "—"}</td>}
            </tr>))}</tbody>
        </table>
      </div>
      {!viewer && notChecked && <p className="mt-2 text-[11.5px] text-slate-500">{notChecked}</p>}
    </Card>
  );
}

/** The results at the page's size: the same money every trade, and beside it the balance when the profit stays in. */
function Results({ d, s, b }) {
  const st = b.stats, cv = d.compounded_view, pr = d.practical, z = d.one_size, months = b.monthly.length;
  const cy = Object.fromEntries((cv?.yearly || []).map((y) => [y.year, y]));
  const red = "text-red-300";
  return (
    <Card title="Backtest results" sub={`1 April 2024 to ${dmy(d.history_to)}, $${n(z.capital, 0)} at ${n(z.leverage, 1)}x, real traded prices, after fees and GST. Plan with about half.`} testid="opt-results">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <Stat label="Net profit" value={signedUsd(st.net, 0)} cls={tone(st.net)} sub={`${signedUsd(st.net / Math.max(months, 1), 0)} a month`} />
        <Stat label="Win ratio" value={pct(st.win_rate)} sub={`${st.trades} trades, ${st.wins} won, ${st.losses} lost`} />
        <Stat label="Max drawdown" value={usd0(st.max_dd)} cls={red} sub={`${pct(st.max_dd / z.capital)} of the capital`} />
        <Stat label="Worst trade" value={signedUsd(st.worst, 0)} cls={red} sub={`best ${signedUsd(st.best, 0)}`} />
      </div>
      <div className="mt-3 overflow-x-auto scroll-thin"><table className="desk-table" data-testid="opt-years">
        <thead><tr><th>Year</th><th className="num">Trades</th><th className="num">Won</th><th className="num">Net profit</th><th className="num">Per month</th><th className="num">Return on capital</th><th className="num">Drawdown</th><th className="num">Balance, profit kept in</th></tr></thead>
        <tbody>{b.yearly.map((y) => { const tot = y.year === "Total till date", m = tot ? months : b.monthly.filter((x) => x.month.startsWith(y.year)).length; return (
          <tr key={y.year} className={tot ? "border-t-2 border-line2 font-semibold" : ""}><td>{tot ? "All" : y.year === "2024" ? "2024, from April" : y.year}</td><td className="num">{y.trades}</td><td className="num">{pct(y.win_rate)}</td><td className={`num font-semibold ${tone(y.net)}`}>{signedUsd(y.net, 0)}</td>
            <td className="num">{signedUsd(y.net / Math.max(m, 1), 0)}</td><td className={`num ${tone(y.return)}`}>{pct(y.return, 0)}</td><td className={`num ${red}`}>{usd0(y.max_dd)}</td><td className="num">{cy[y.year] ? usd0(cy[y.year].equity) : "—"}</td></tr>); })}</tbody></table></div>
      {pr && <p className="mt-3 max-w-[100ch] text-[13.5px] leading-relaxed text-slate-200" data-testid="opt-practical"><b className="text-amber-300">If you follow the call at 17:01:</b> {signedUsd(pr.net, 0)} instead of {signedUsd(st.net, 0)}, with {usd0(pr.max_dd)} drawdown. {n(pr.trades, 0)} sales, and on {n(pr.protection_only, 0)} days only the protection was bought, because the second look at 17:03 said skip ({signedUsd(pr.protection_cost, 0)} in total). The table above decides at 17:03 and does everything in that minute.</p>}
      <p className="mt-2 text-[12.5px] text-slate-400">"Balance, profit kept in" is a ceiling, not a forecast: at most 10,000 lots a trade, filled at the test prices.</p>
    </Card>
  );
}

function StrategyBacktest({ s, b, historyTo, sizeLabel, viewer }) {
  const [limit, setLimit] = useState(viewer ? 60 : 20);
  if (!b) return <Note>Working out the backtest…</Note>;
  const st = b.stats;
  const total = b.trades_total ?? b.trades.length;
  let eq = s.capital;
  const curve = b.curve?.length ? b.curve : [...b.trades].filter((r) => r.net != null).reverse().map((r) => ({ t: r.day, v: (eq += r.net) }));
  const download = async () => {
    try {
      const r = await api.get(`/option-picks/trades.csv?key=${s.key}`, { responseType: "blob" });
      const u = URL.createObjectURL(r.data);
      const a = document.createElement("a");
      a.href = u; a.download = `option_picks_${s.key}_backtest.csv`; a.click();
      setTimeout(() => URL.revokeObjectURL(u), 2000);
    } catch (e) { toast.error(errText(e)); }
  };
  return (
    <div className="space-y-4">
      <div className="text-[12px] text-slate-400" data-testid="opt-balance-line">
        Balance {usd0(st.final_equity ?? s.capital + st.net)} from {usd0(s.capital)} ({st.return >= 0 ? "+" : ""}{pct(st.return, 0)})
        {!viewer && st.view2_net != null && <> · with 5% worse fills and 2× fees: <span className={tone(st.view2_net)}>{signedUsd(st.view2_net, 0)}</span> · real trades at the fill price on {pct(st.real_fill, 0)} of days</>}
      </div>
      {curve.length > 1 && <Growth title="Account balance" sub={viewer ? `From ${usd0(s.capital)}` : `From ${usd0(s.capital)} · ${sizeLabel} · backtest 1 Apr 2024 to ${historyTo}`} points={curve.map((c) => [c.t, c.v])} start={s.capital} drop={!viewer} testid="opt-growth" />}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <Card title="Yearly" sub="Net after fees">
          <div className="overflow-x-auto scroll-thin"><table className="desk-table">
            <thead><tr><th>Year</th><th className="num">Trades</th><th className="num">Win %</th><th className="num">Gross</th><th className="num">Fees</th><th className="num">Net</th>
              <th className="num" title={st.compounded ? "Net P&L of the year ÷ the balance at the start of that year" : "Net P&L of the year ÷ the capital"}>Return on capital</th><th className="num">Balance at end</th></tr></thead>
            <tbody>{b.yearly.map((y) => (
              <tr key={y.year} className={y.year === "Total till date" ? "border-t-2 border-line2 font-semibold" : ""}>
                <td>{y.year}</td><td className="num">{y.trades}</td><td className="num">{pct(y.win_rate)}</td><td className={`num ${tone(y.gross)}`}>{signedUsd(y.gross, 0)}</td>
                <td className="num">{signedUsd(-y.fees, 0)}</td><td className={`num font-semibold ${tone(y.net)}`}>{signedUsd(y.net, 0)}</td>
                <td className={`num font-semibold ${tone(y.return)}`}>{y.return == null ? "—" : `${y.return >= 0 ? "+" : "−"}${Math.abs(y.return * 100).toFixed(1)}%`}</td>
                <td className="num">{y.equity != null ? usd0(y.equity) : "—"}</td>
              </tr>))}</tbody>
          </table></div>
        </Card>
        <Card title="Monthly" sub="Newest first. Losing months are red.">
          <div className="max-h-[330px] overflow-auto scroll-thin">
            <table className="desk-table">
              <thead className="sticky top-0 bg-panel2"><tr><th>Month</th><th className="num">Trades</th><th className="num">Win %</th><th className="num">Net</th><th className="num">Cumulative</th></tr></thead>
              <tbody>{[...b.monthly].reverse().map((m) => (
                <tr key={m.month} className={m.net < 0 ? "bg-red-500/10" : ""}><td className={`font-mono ${m.net < 0 ? "text-red-300" : ""}`}>{m.month}</td><td className="num">{m.trades}</td>
                  <td className="num">{pct(m.win_rate)}</td><td className={`num font-semibold ${m.net < 0 ? "text-red-400" : tone(m.net)}`}>{signedUsd(m.net, 0)}</td><td className={`num ${tone(m.cumulative)}`}>{signedUsd(m.cumulative, 0)}</td></tr>))}</tbody>
            </table>
          </div>
        </Card>
      </div>
      <Card title="Backtest trades" sub={`Newest first · ${total} trades${viewer ? "" : ` · ${sizeLabel}`}`} right={viewer ? null : <Btn tone="ghost" onClick={download}>Download all (CSV)</Btn>}>
        <div className="overflow-x-auto scroll-thin">
          <table className="desk-table">
            <thead><tr><th>Expiry</th><th>Entry (IST)</th><th className="num">BTC futures</th><th className="num">Capital</th><th className="num">Qty per leg</th><th>Legs: sell fill → exit</th><th className="num">Settlement</th><th className="num">Gross</th><th className="num">Fees</th><th className="num">Net</th><th className="num">Balance after</th><th>Real fill</th></tr></thead>
            <tbody>{b.trades.filter((r) => r.net != null).slice(0, limit).map((r) => (
              <tr key={r.day + r.entry_ist}><td className="font-mono">{r.day}</td><td className="font-mono">{r.entry_ist.slice(11)}</td><td className="num">{n(r.price, 1)}</td><td className="num">{r.capital != null ? usd0(r.capital) : "—"}</td><td className="num">{r.qty != null ? r.qty.toFixed(3) : "—"}</td>
                <td className="min-w-[300px] text-[11.5px]">{(r.legs || []).map((l) => <div key={l.sym}>{legsText([l])}</div>)}</td><td className="num">{n(r.settle, 1)}</td><td className={`num ${tone(r.gross)}`}>{signedUsd(r.gross)}</td>
                <td className="num">{signedUsd(-r.fees)}</td><td className={`num font-semibold ${tone(r.net)}`}>{signedUsd(r.net)}</td><td className="num">{r.equity != null ? usd0(r.equity) : "—"}</td><td>{r.real ? "Yes" : "No"}</td></tr>))}</tbody>
          </table>
          {b.trades.length > limit && <div className="p-2 text-center"><Btn tone="ghost" onClick={() => setLimit(limit + 60)}>Show more</Btn></div>}
        </div>
      </Card>
    </div>
  );
}

function legLive(l, status) {
  if (status === "SKIPPED") return `${l.sym} · mark ${n(l.mark, 1)} · best bid ${l.bid ?? "—"} · best ask ${l.ask ?? "—"} · not traded`;   // prices at the check, nothing sold
  const fill = l.real === true ? "real trade at our price ✓" : l.real === false ? "no real trade at our price" : "fill check pending";
  const exit = l.exit ? ` → ${l.exit} ${n(l.exit_price, 1)}${l.stop_ist ? ` (${l.stop_ist})` : ""}` : l.stop ? ` · stop ${n(l.stop, 1)} · high so far ${n(l.high, 1)}` : "";
  return `${l.side} ${l.sym} ${l.qty != null ? `${l.qty.toFixed(3)} BTC ` : ""}· mark ${n(l.mark, 1)} · best bid ${l.bid ?? "—"} → sold ${n(l.fill, 1)}${exit} · ${fill}`;
}

function Live({ d, viewer }) {
  const live = d.live || [];
  const k0 = d.enabled[0];
  return (
    <div className="space-y-4">
      <Note>Practice trades on Delta's live prices at 17:03: sold at the best bid, protection bought at the best ask, settled at Delta's price at 17:30. No orders are sent. Trades before 30 Dec 2026 ran older rules: they are marked and left out of the totals.</Note>
      <Totals s={d.live_stats[k0]} viewer={viewer} testid="opt-live-totals" />
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        {d.enabled.map((k) => {
          const s = d.strategies.find((x) => x.key === k);
          const ls = d.live_stats[k] || {};
          return (
            <div key={k} className="rounded-lg border border-line bg-panel2/60 px-3 py-2.5 text-[12px]" data-testid="opt-live-status">
              <div className="font-semibold text-slate-100">{viewer ? s.name : `Pick ${s.pick} · ${s.name}`}</div>
              {!viewer && <div className="text-slate-400">Next practice trade: {d.next_entry?.[k] || "—"}</div>}
              <div className="text-slate-300">Practice: {ls.trades || 0} closed · {ls.wins || 0} won · net <span className={tone(ls.net)}>{signedUsd(ls.net || 0)}</span> · balance {usd0(ls.final_equity ?? s.capital + (ls.net || 0))} from {usd0(s.capital)}{d.compounded ? " · compounded" : ""}</div>
            </div>
          );
        })}
      </div>
      <Card title="Practice trades" sub={viewer ? "Practice trades: no orders are sent." : `Size: ${d.size_label} · about ${usd0(d.order_notional)} sold per order`} testid="opt-live">
        <div className="overflow-x-auto scroll-thin">
          <table className="desk-table">
            <thead><tr><th>Expiry</th><th>Status</th><th>Entry (IST)</th><th className="num">BTC futures</th><th className="num">Capital</th><th className="num">Qty per leg</th><th>Legs</th><th className="num">Gross</th><th className="num">Fees</th><th className="num">Net</th><th className="num">Balance after</th>{!viewer && <th>Note</th>}</tr></thead>
            <tbody>{live.map((t) => (
              <tr key={t.id} className={t.old_rule ? "opacity-60" : ""}><td className="font-mono">{t.day}</td><td className={STATUS_TONE[t.status] || ""}>{t.status}{t.old_rule && <span className="ml-1.5 whitespace-nowrap rounded-sm border border-slate-500/50 px-1 text-[10px] text-slate-400" data-testid="opt-old-rule">{t.rule ? t.rule.split(" ")[0] : "17:00"} rule</span>}</td><td className="font-mono">{t.entry_ist ? t.entry_ist.slice(11) : "—"}</td>
                <td className="num">{n(t.price, 1)}</td><td className="num">{t.capital != null ? usd0(t.capital) : "—"}</td><td className="num">{t.qty != null ? t.qty.toFixed(3) : "—"}</td>
                <td className="min-w-[300px] text-[11.5px]">{viewer ? (t.legs || []).map((l) => <div key={l.sym}>{legsText([l])}</div>) : (t.legs || []).map((l) => <div key={l.sym}>{legLive(l, t.status)}</div>)}</td>
                <td className={`num ${tone(t.gross)}`}>{t.gross != null ? signedUsd(t.gross) : "—"}</td><td className="num">{t.fees != null ? signedUsd(-t.fees) : "—"}</td>
                <td className={`num font-semibold ${tone(t.net)}`}>{t.net != null ? signedUsd(t.net) : t.status === "OPEN" ? "open" : "—"}</td>
                <td className="num">{t.equity != null ? usd0(t.equity) : "—"}</td>{!viewer && <td className="text-[12px] text-slate-400">{t.reason || ""}</td>}</tr>))}</tbody>
          </table>
          {!live.length && <div className="p-4 text-center text-xs text-slate-500">No practice trades yet.</div>}
        </div>
      </Card>
      <Card title="Practice against backtest" sub={viewer ? "Each paper day next to the backtest of the same day." : "Each paper day next to the server's own backtest of the same expiry (worked out about 10 minutes after the 17:30 settlement), the backtest priced at the paper trade's own size."} testid="opt-compare">
        <div className="overflow-x-auto scroll-thin">
          <table className="desk-table">
            <thead><tr><th>Expiry</th><th>Paper</th><th className="num">Paper net</th><th>Backtest</th><th className="num">Backtest net</th></tr></thead>
            <tbody>{d.compare.map((c) => (
              <tr key={c.day + c.key}><td className="font-mono">{c.day}</td><td title={c.live_reason || ""}>{c.live_status}</td><td className={`num ${tone(c.live_net)}`}>{c.live_net != null ? signedUsd(c.live_net) : "—"}</td>
                <td title={c.bt_reason || ""}>{c.bt_status}</td><td className={`num ${tone(c.bt_net)}`}>{c.bt_net != null ? signedUsd(c.bt_net) : "—"}</td></tr>))}</tbody>
          </table>
          {!d.compare.length && <div className="p-4 text-center text-xs text-slate-500">Nothing to compare yet.</div>}
        </div>
      </Card>
    </div>
  );
}

function JournalA({ d, s, viewer }) {
  const b = d.backtest[s.key];
  if (!b) return <Note>Working out the backtest…</Note>;
  return (
    <div className="space-y-4">
      <Note>{viewer ? "Backtest trades, not live trades. Net results are after fees."
        : `Real data: the site's own Option Picks code on Delta's mark prices, official settlement index and fee record from 1 Jan 2024 to ${dmy(d.history_to)}, then this server's own daily backtest. Backtest trades, not live trades.`}</Note>
      <Totals s={b.stats} viewer={viewer} testid="opt-a-totals" />
      <RealData rows={b.realdata} notChecked={d.not_checked} viewer={viewer} />
      <StrategyBacktest s={s} b={b} historyTo={d.history_to} sizeLabel={d.size_label} viewer={viewer} />
    </div>
  );
}

export default function OptionPicks() {
  const { data: d, error, reload } = useFetch("/option-picks", 30000);
  const [tab, setTab] = useState("A");
  const vs = useOneSize("picks", d?.one_size ? { cap: d.one_size.capital, lev: d.one_size.leverage } : null, reload);
  if (error && !d) return <Note tone="red">Could not load this page: {error}</Note>;
  if (!d) return <Note>Loading…</Note>;
  const s = d.strategies?.[0], b = s && d.backtest?.[s.key], viewer = !d.is_admin;   // users see trades and results only (the server also removes the rest from their data)
  const btn = (on) => `rounded px-3 py-1.5 text-[13px] font-semibold ${on ? "bg-amber-500 text-slate-950" : "border border-line text-slate-300 hover:text-white"}`;
  if (viewer) return (
    <div className="space-y-4" data-testid="option-picks-page">
      <PageHead title="Option Picks" sub="Backtest journal, net after fees" />
      {d.error && <Note tone="red">The latest update is delayed. It retries automatically.</Note>}
      {b?.monthly?.length > 0 && <MonthMap title="Every month since 2024" sub="backtest, after fees" months={b.monthly} testid="opt-months" />}
      {s && <JournalA d={d} s={s} viewer />}
    </div>
  );
  return (
    <div className="space-y-4" data-testid="option-picks-page">
      <PageHead title="Option Picks at 17:03" sub="Sell the last 27 minutes of the day, only when three price checks pass, always with protection. Practice only: this page places no order." right={<Link to="/closing-bell" className="rounded-sm border border-line2 px-2.5 py-1.5 text-[13px] text-amber-300 hover:text-amber-200">Closing Bell: what to type on Delta</Link>} />
      {d.error && <Note tone="red">Last update failed: {d.error}</Note>}
      <TradeCall s="picks" />
      <OneSizeBar s="picks" vs={vs} />
      <StepsRule items={d.rules} testid="opt-rule" />
      <SkipDays />
      <SignalCheck s="picks" />
      {b && <Results d={d} s={s} b={b} />}
      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)]">
        <TradeNow s="picks" />
        <div className="min-w-0 space-y-4">
          {b?.monthly?.length > 0 && <MonthMap title="Every month since April 2024" sub="backtest at your size, after fees" months={b.monthly} testid="opt-months" />}
          {(d.live || []).some((t) => t.net != null) && <Card title="Practice trades" sub="live prices, after fees, oldest on the left" testid="opt-paper-bars"><TradeBars height={110} fmt={(v) => signedUsd(v, 0)} items={[...d.live].filter((t) => t.net != null).slice(0, 30).reverse().map((t) => ({ key: t.id, net: t.net, text: `${t.day}${t.old_rule ? `, old ${t.rule ? t.rule.split(" ")[0] : "17:00"} rule` : ""}:` }))} /></Card>}
        </div>
      </div>
      <div className="flex flex-wrap gap-2">
        <button type="button" className={btn(tab === "A")} onClick={() => setTab("A")} data-testid="opt-tab-A">Backtest, every trade</button>
        <button type="button" className={btn(tab === "C")} onClick={() => setTab("C")} data-testid="opt-tab-C">Practice trades</button>
      </div>
      {b && tab === "A" && <StrategyBacktest s={s} b={b} historyTo={d.history_to} sizeLabel={d.size_label} viewer={false} />}
      {tab === "C" && <Live d={d} viewer={false} />}
    </div>
  );
}
