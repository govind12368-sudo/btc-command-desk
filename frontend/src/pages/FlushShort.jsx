import React, { useState } from "react";
import { useSoften } from "@/lib/present";
import { useFetch } from "@/hooks/useFetch";
import { Card, PageHead, Note, usePaged, RuleCard } from "@/components/desk/ui";
import { n, signedUsd, ist } from "@/lib/fmt";
import SkippedTrades from "@/components/desk/SkippedTrades";
import { Fig, Ruler, TradeBars } from "@/components/desk/PageViz";

const pnlTone = (v) => (v > 0 ? "text-teal-300" : v < 0 ? "text-red-300" : "text-slate-300");
const pctTxt = (v) => (v == null ? "—" : `${Math.round(v * 100)}%`);
const RESULT_TONE = { Target: "text-teal-300", Stop: "text-red-300", "Time exit": "text-amber-300", Open: "text-sky-300" };

function Stat({ label, value, tone = "text-slate-50", sub }) {
  return (
    <div className="rounded-lg border border-line bg-panel2/60 px-3 py-2.5">
      <div className="text-[12px] text-slate-400">{label}</div>
      <div className={`font-mono text-lg font-bold ${tone}`}>{value}</div>
      {sub && <div className="text-[12px] text-slate-500">{sub}</div>}
    </div>
  );
}

function Totals({ s, viewer }) {
  if (!s) return null;
  return (
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6" data-testid="flush-totals">
      <Stat label="Total trades" value={s.trades} sub={`${s.targets} target · ${s.stops} stop · ${s.time_exits} ${viewer ? "time exit" : "6h"}`} />
      <Stat label="Closed" value={s.closed} />
      <Stat label="Open" value={s.open} tone="text-sky-300" sub={s.open ? `open P&L ${signedUsd(s.open_pnl)}` : null} />
      <Stat label="Win rate" value={pctTxt(s.win_rate)} sub={s.closed ? `${s.wins} of ${s.closed} closed · goal 50%+` : "goal 50%+"} />
      <Stat label="Net P&L after fees" value={signedUsd(s.net)} tone={pnlTone(s.net)} sub="closed trades" />
      <Stat label="Cumulative P&L" value={signedUsd(s.cumulative)} tone={pnlTone(s.cumulative)} sub="closed + open at live price" />
    </div>
  );
}

function Detail({ r, viewer }) {
  const all = [["Signal", `${r.signal_id} (${r.signal_side})`], ["Market (30 days)", r.chg30 == null ? "—" : `${r.market} · ${(r.chg30 * 100).toFixed(1)}%`], ["Day type", r.day_type], ["RSI 15m", n(r.rsi, 1)],
    ["Stop ÷ hourly ATR", r.stop_atr == null ? "—" : `${n(r.stop_atr, 2)}x`], ["Trends 15m / 1h / 4h", `${r.t15 || "—"} / ${r.t1h || "—"} / ${r.t4h || "—"}`],
    ["1R (stop distance)", `$${n(r.d, 1)}`], ["Size", r.size ? `${r.size} BTC ($10,000)` : "—"], ["Filled", r.fill_ist || "—"],
    ["Exit", r.exit_ist ? `${r.exit_ist} at ${n(r.exit_price, 1)}` : r.mark ? `open, marked at ${n(r.mark, 1)}` : "—"],
    ["Gross / fees", r.gross == null ? "—" : `${signedUsd(r.gross)} / ${signedUsd(-r.fees)}`], ["Result in R", r.r == null ? "—" : `${r.r > 0 ? "+" : ""}${r.r.toFixed(2)}R`],
    ["Best / worst move", r.mfe == null ? "—" : `+${r.mfe}R / −${r.mae}R`]];
  // Users see the trade's own facts only; the readings and the reason behind the decision stay with the admin.
  const SHOW = new Set(["Size", "Filled", "Exit", "Gross / fees", "Result in R"]);
  const kv = viewer ? all.filter(([k]) => SHOW.has(k)) : all;
  return (
    <div className="grid gap-x-6 gap-y-1 sm:grid-cols-2 lg:grid-cols-3">
      {kv.map(([k, v]) => <div key={k} className="flex justify-between gap-3 border-b border-line/60 py-1"><span className="text-slate-400">{k}</span><span className="font-mono text-slate-200">{v}</span></div>)}
      {!viewer && <div className="pt-1 text-slate-300 sm:col-span-2 lg:col-span-3">{r.reason}</div>}
    </div>
  );
}

// The SHORT signals it skipped, followed in the background (owner, 2 Jan 2027) with its own stop, target and time limit. Admin only: users never get these rows.
const NEED = { market: "market not down", rsi: "RSI not under 30", trend: "trends not all down", night: "night hours", stop: "stop too close" };
function SkippedSignals({ rows }) {
  const R = rows.filter((r) => r.shadow).map((r) => {
    const s = r.shadow, done = s.status === "CLOSED";
    return { key: r.signal_id, reason: s.missing.includes("market") ? "market" : "rule", usd: done ? s.net : null, now: done ? null : s.net,
      cells: [<span className="whitespace-nowrap font-mono">{r.time_ist.slice(0, 16)}</span>, `${r.market} ${((r.chg30 || 0) * 100).toFixed(1)}%`, <span className="inline-block min-w-[13rem] text-[13.5px]">{s.missing.map((k) => NEED[k]).join(", ")}</span>, n(r.entry, 1), s.exit_price ? n(s.exit_price, 1) : "—", s.result] };
  });
  return <SkippedTrades testid="flush-skipped" what="SHORT signals" rows={R} groups={[["market", "Market not down"], ["rule", "Another rule said no"]]} sub="followed in the background at $10,000 a trade, after fees · not traded, in no total of this site"
    heads={[["Signal (IST)"], ["BTC, 30 days"], ["Why skipped"], ["Entry", true], ["Exit", true], ["Result"]]} empty="No skipped SHORT signal has been filled yet."
    note="Only SHORT signals whose entry price was reached: Flush Short never takes a LONG signal. Same stop, target and 6-hour limit as a real trade." />;
}

export default function FlushShort() {
  const soften = useSoften();
  const { data } = useFetch("/flush-short", 60000);
  const [period, setPeriod] = useState("all");
  const [showAll, setShowAll] = useState(false);
  const [open, setOpen] = useState(null);
  const d = data || {};
  const viewer = !d.is_admin;   // users see trades and results only (the server also removes the rest from their data)
  const rowsAll = d.rows || [];
  const rows0 = period === "live" ? rowsAll.filter((r) => r.period === "Live") : rowsAll;
  const rows = showAll ? rows0 : rows0.filter((r) => r.rule !== "No trade");
  const [pageRows, pager] = usePaged(rows, 100, `${period}-${showAll}`);
  const s = period === "live" ? d.live : d.all;
  let eq = 0;
  const curve = [...rows0].reverse().filter((r) => r.status === "CLOSED").map((r) => ({ t: r.exit_ist, v: (eq += r.net) }));
  const ev = d.evidence;
  const btn = (on) => `rounded px-3 py-1.5 text-xs font-semibold ${on ? "bg-amber-500 text-slate-950" : "border border-line text-slate-300 hover:text-white"}`;
  return (
    <div className="space-y-4" data-testid="flush-page">
      <PageHead title="Flush Short v3 – Journal" sub={`Practice trades only (no real orders). ${viewer ? "" : "Takes a SHORT breakdown signal only in a down market, when all six rules agree. "}Updated ${ist(d.computed_at)} · BTC ${n(d.live_price, 1)}`} />
      {d.error && <Note tone="red">{viewer ? "The latest update is delayed. It retries automatically." : `Last update failed: ${d.error}. It retries every 2 minutes.`}</Note>}
      {!d.rows && !d.error && <Note>Working out the journal… this takes a couple of minutes after a restart.</Note>}
      {viewer ? <div className="font-mono text-[12px] text-slate-400">All trades since 3 Nov</div> : (
        <div className="flex flex-wrap items-center gap-2">
          <button className={btn(period === "all")} onClick={() => setPeriod("all")}>All since 3 Nov</button>
          <button className={btn(period === "live")} onClick={() => setPeriod("live")}>Live from {d.live_start_ist?.slice(5) || "start"}</button>
        </div>
      )}
      {d.market_now && viewer && (
        <div className={`rounded-lg border px-4 py-3 ${d.market_now.active ? "border-teal-500/40 bg-teal-950/20" : "border-slate-600 bg-panel2/60"}`} data-testid="flush-market">
          <div className="text-[13.5px] font-semibold text-slate-50">{d.market_now.active ? "Flush Short is active: it is watching for its next trade." : "Flush Short is standing aside: market conditions do not suit it right now."}</div>
        </div>
      )}
      <div className={`grid items-start gap-4 ${viewer ? "" : "xl:grid-cols-2"}`}>
        {!viewer && d.market_now && (
          <Card title="Is it switched on?" sub="BTC over 30 days: it trades only in the red zone" testid="flush-thermo">
            <Ruler min={-0.3} max={0.3} value={Math.max(-0.3, Math.min(0.3, d.market_now.chg30))} fmt={(v) => `${v > 0 ? "+" : "−"}${Math.abs(v * 100).toFixed(1)}%`} label="now" zones={[{ name: "Down", sub: "it trades", to: -0.05, color: "#ff5f6d" }, { name: "Range", sub: "waits", to: 0.05, color: "#7b8490" }, { name: "Up", sub: "waits", color: "#7b8490" }]} />
            <p className="mt-1 text-[13.5px] text-slate-200" data-testid="flush-market">{d.market_now.active ? <><b className="text-red-300">On.</b> It takes the next SHORT breakdown signal that meets its rules.</> : <><b className="text-slate-50">Off.</b> It trades only when BTC is down more than 5% over 30 days.</>}</p>
            {ev?.by_market && <div className="mt-3 border-t border-line pt-3"><div className="mb-2 text-[13px] text-slate-400">Why only in a down market: share of winning trades in the 26-month replay</div>
              <div className="space-y-1.5">{["Down", "Range", "Up"].filter((k) => ev.by_market[k]).map((k) => { const x = ev.by_market[k]; return <div key={k} className="grid grid-cols-[48px_minmax(0,1fr)_128px] items-center gap-2 text-[13px]"><span className="text-slate-300">{k}</span><span className="relative block h-4 rounded-sm bg-panel2/70"><i className="absolute inset-y-0 left-0 rounded-sm" style={{ width: `${x.win * 100}%`, background: Math.abs(x.usd) < 1 ? "#7b8490b3" : x.usd > 0 ? "#2fcb84b3" : "#ff5f6db3" }} /></span><span className="text-right font-mono text-slate-200">{Math.round(x.win * 100)}% <span className={pnlTone(x.usd)}>{Math.abs(x.usd) < 1 ? "$0" : signedUsd(x.usd, 0)}</span><span className="text-slate-500"> ×{x.n}</span></span></div>; })}</div></div>}
          </Card>)}
        <Card title="Every trade" sub="after fees, oldest on the left" testid="flush-bars" right={<span className={`font-mono text-[15px] font-bold ${pnlTone(s?.net)}`}>{signedUsd(s?.net, 0)}</span>}>
          <TradeBars height={viewer ? 130 : 150} items={[...rows0].reverse().filter((r) => r.status === "CLOSED").map((r) => ({ key: r.signal_id, net: r.net, text: `${r.time_ist.slice(0, 16)}, sold at ${n(r.entry, 0)}, ${r.result === "Target" ? "target reached" : r.result === "Stop" ? "stopped" : "closed by time"}:` }))} />
          {curve.length > 0 && <dl className="mt-3 grid grid-cols-3 gap-2 border-t border-line pt-2"><Fig label="Won" value={`${s?.wins ?? 0} of ${s?.closed ?? 0}`} /><Fig label="Average trade" value={signedUsd(s?.closed ? s.net / s.closed : null, 0)} cls={pnlTone(s?.net)} /><Fig label="Trades open" value={s?.open ?? 0} /></dl>}
        </Card>
      </div>
      <Totals s={s} viewer={viewer} />
      {ev && (
        <Note>
          26-month replay ({ev.period}): {ev.all.n} trades, {pctTxt(ev.all.win)} wins, {signedUsd(ev.all.usd)} a trade after fees.
          First half {pctTxt(ev.first_half.win)} / {signedUsd(ev.first_half.usd)}, second half {pctTxt(ev.second_half.win)} / {signedUsd(ev.second_half.usd)}.
          {ev.by_market && ` Same rules by market: ${Object.entries(ev.by_market).map(([k, v]) => `${k} ${v.n} trades, ${pctTxt(v.win)}, ${signedUsd(v.usd)}`).join(" · ")}.`} {ev.note}
        </Note>
      )}
      <Card title="Journal" sub={viewer ? "Newest first. Click a row for the fill, exit and fees." : "Newest first. Click a row for RSI, ATR, trends, fees and the reason."}
        right={viewer ? null : <label className="flex items-center gap-1.5 text-xs text-slate-300"><input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} /> Show skipped signals ({d.signals_checked ?? 0} checked)</label>}
        testid="flush-table">
        <div className="overflow-x-auto scroll-thin">
          <table className="desk-table">
            <thead><tr><th>Date</th><th>Time</th><th>Decision</th><th>Side</th><th className="num">Entry</th><th className="num">SL</th><th className="num">TP</th><th>Result</th><th className="num">Exit</th><th className="num">P&L</th><th className="num">Running</th></tr></thead>
            <tbody>
              {pageRows.map((r) => {
                const traded = r.status === "OPEN" || r.status === "CLOSED";
                return (
                  <React.Fragment key={r.signal_id}>
                    <tr className={`cursor-pointer ${traded ? "" : "opacity-60"}`} onClick={() => setOpen(open === r.signal_id ? null : r.signal_id)}>
                      <td className="font-mono">{r.time_ist.slice(0, 10)}</td><td className="font-mono">{r.time_ist.slice(11, 16)}</td>
                      <td>{r.rule}<div className="text-[12px] text-slate-500">{viewer ? "" : <>{r.market ? `${r.market} market` : "market ?"}{r.chg30 != null ? ` (${(r.chg30 * 100).toFixed(1)}%)` : ""}{r.period === "Before live" ? " · before live" : ""}</>}</div></td>
                      <td className={r.trade_side ? "text-red-300" : "text-slate-500"}>{r.trade_side || "—"}</td>
                      <td className="num">{n(r.entry, 1)}</td><td className="num">{r.sl ? n(r.sl, 1) : "—"}</td><td className="num">{r.tp ? n(r.tp, 2) : "—"}</td>
                      <td className={RESULT_TONE[r.result] || "text-slate-400"}>{r.result || (r.rule === "Not filled" ? "Not filled" : "Skipped")}</td>
                      <td className="num">{r.exit_price != null ? n(r.exit_price, 1) : r.mark != null ? n(r.mark, 1) : "—"}</td>
                      <td className={`num font-semibold ${pnlTone(r.net)}`}>{r.net == null ? "—" : signedUsd(r.net)}</td>
                      <td className={`num ${pnlTone(r.running_total)}`}>{r.running_total == null ? "" : signedUsd(r.running_total)}</td>
                    </tr>
                    {open === r.signal_id && <tr><td colSpan={11} className="bg-panel2 text-xs"><Detail r={r} viewer={viewer} /></td></tr>}
                  </React.Fragment>
                );
              })}
            </tbody>
          </table>
          {pager}
          {!rows.length && <div className="p-4 text-center text-xs text-slate-500">{viewer ? "No Flush Short trades yet." : "No Flush Short trades yet. It is rare by design: about 1–2 trades a month, and only while BTC is in a down market."}</div>}
        </div>
      </Card>
      {!viewer && d.rows && <SkippedSignals rows={rows0} />}
      {d.daily?.length > 0 && (
        <Card title="Daily summary" sub="Days with a Flush Short trade">
          <div className="overflow-x-auto scroll-thin">
            <table className="desk-table">
              <thead><tr><th>Date</th><th className="num">Trades</th><th className="num">Target</th><th className="num">Stop</th><th className="num">{viewer ? "Time exit" : "6h"}</th><th className="num">Open</th><th className="num">Win rate</th><th className="num">Net P&L</th><th className="num">Cumulative</th></tr></thead>
              <tbody>{d.daily.map((x) => (
                <tr key={x.date}><td className="font-mono">{x.date}</td><td className="num">{x.trades}</td><td className="num">{x.targets}</td><td className="num">{x.stops}</td><td className="num">{x.time_exits}</td><td className="num">{x.open}</td>
                  <td className="num">{pctTxt(x.win_rate)}</td><td className={`num ${pnlTone(x.net)}`}>{signedUsd(x.net)}</td><td className={`num ${pnlTone(x.cumulative)}`}>{signedUsd(x.cumulative)}</td></tr>
              ))}</tbody>
            </table>
          </div>
        </Card>
      )}
      {/* The strategy rule sits at the bottom of the page (owner, 1 Dec 2026). Admin only. */}
      {!viewer && d.rules && <RuleCard items={d.rules.map((r) => ({ ...r, text: soften(r.text) })).filter((r) => r.text)} />}
    </div>
  );
}
