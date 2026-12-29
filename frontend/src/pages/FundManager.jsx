import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { api, errText } from "@/lib/api";
import { useFetch } from "@/hooks/useFetch";
import { Card, Chip, PageHead, Note, More, KpiStrip, Tabs, Empty, usePaged } from "@/components/desk/ui";
import { Field, Input, Btn } from "@/components/desk/forms";
import { LineChart, MonthBars, VIZ } from "@/components/desk/charts";
import { n, signedUsd, ist, ago } from "@/lib/fmt";
import { Fuel, MonthPath } from "@/components/desk/PageViz";
import { S } from "@/components/desk/DashCharts";

const tone = (v) => (v > 0 ? "text-teal-300" : v < 0 ? "text-red-300" : "text-slate-300");
const usd0 = (v) => (v == null ? "—" : `${v < 0 ? "−" : ""}$${n(Math.abs(v), 0)}`);
const pc = (v, d = 1) => (v == null ? "—" : `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(d)}%`);
// The fund's four strategies (owner, 24 Dec 2026), in the same colours as every other chart of the site.
const KEYS = ["solo", "optpicks", "fly", "flush"];
const COLOR = { solo: S.solo.color, optpicks: S.picks.color, fly: S.fly.color, flush: S.flush.color };
const namesOf = (d) => Object.fromEntries((d.strategies || []).map((s) => [s.key, s.name]));
const GROUPS = [["solo", "One Trade Plan"], ["optpicks", "Option Picks 17:03"], ["fly", "Saturday Fly"], ["flush", "Flush Short v3"], ["server", "Server and data feed"]];
const POOL = ["solo", "optpicks", "fly"];
// When each one can have money in a trade, in hours after 18:00 IST. Flush Short has no fixed hour.
const HOURS = { solo: [[5.5, 23.067, "Night trade 23:30 to 17:04 at the latest, or a day trade from 09:30 or 12:30 to 16:45"]], optpicks: [[23.05, 23.5, "17:03 to 17:30, when its three checks pass"]], fly: [[3.5, 23.067, "Friday 21:30 to Saturday 17:04"]], flush: [[0, 24, "Any time, only in a falling market, 6 hours at most"]] };

// One pool for three strategies, one trade at a time; Flush Short's own money; the part that always stays free (owner, 24 Dec 2026).
function Money({ d }) {
  const X = (h) => `${(h / 24) * 100}%`, f = d.fund, by = Object.fromEntries(d.strategies.map((s) => [s.key, s])), holder = d.strategies.find((s) => s.pool && s.open_trades), short = f.pool < f.pool_max - 0.5;
  const total = Math.max(1, f.pool + f.flush + f.keep_free), W = (v) => `${(v / total) * 100}%`;
  return (
    <Card title="Where the money is" sub="one trade of the three uses the shared money at a time" testid="fund-money" right={<span className="text-[12px] text-slate-400">now <b className={`font-mono ${holder ? "text-amber-300" : "text-teal-300"}`}>{holder ? holder.name : "free"}</b></span>}>
      <div className="flex h-14 gap-[3px] overflow-hidden rounded-sm" role="img" aria-label={`${usd0(f.pool)} shared by ${POOL.map((k) => by[k]?.name).join(", ")}; ${usd0(f.flush)} Flush Short; ${usd0(f.keep_free)} always free`}>
        <div className="grid min-w-0 place-items-center text-center" style={{ width: W(f.pool), background: holder ? COLOR[holder.key] : `linear-gradient(90deg, ${COLOR.solo} 0 33%, ${COLOR.optpicks} 33.4% 66.4%, ${COLOR.fly} 66.8%)` }}>
          <span className="rounded-sm bg-black/70 px-2 py-0.5 font-mono text-[15px] font-bold text-white">{usd0(f.pool)} <span className="text-[11px] font-normal">{holder ? "in use" : "for one of three"}</span></span></div>
        <div className="grid min-w-[38px] place-items-center font-mono text-[11.5px] font-bold text-black/80" style={{ width: W(f.flush), background: COLOR.flush }}>{usd0(f.flush)}</div>
        <div className="grid min-w-[38px] place-items-center border border-dashed border-line2 font-mono text-[11.5px] text-slate-300" style={{ width: W(f.keep_free) }}>{usd0(f.keep_free)}</div>
      </div>
      <div className="mt-1 flex justify-between gap-3 text-[11.5px] text-slate-400"><span>shared: {POOL.map((k) => by[k]?.name).join(", ")}</span><span className="shrink-0">Flush Short · always free</span></div>
      {short && <p className="mt-2 text-[12.5px] text-amber-300">After losses the shared money is {usd0(f.pool)} instead of {usd0(f.pool_max)}. It grows back as the fund recovers.</p>}
      <div className="mt-3 space-y-2">
        {d.strategies.map((s) => (
          <div key={s.key} className={`grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1 border-t border-line/60 pt-2 ${d.is_admin ? "lg:grid-cols-[190px_minmax(0,1fr)_200px]" : ""}`} data-testid={`fund-money-${s.key}`}>
            <div className="min-w-0"><div className="flex items-center gap-2 text-[13px] font-semibold text-slate-100"><i className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: COLOR[s.key] }} />{s.to ? <Link to={s.to} className="truncate hover:text-amber-300">{s.name}</Link> : <span className="truncate">{s.name}</span>}</div>
              <div className="pl-[18px] font-mono text-[11.5px] text-slate-400">{s.pool ? "up to " : ""}{usd0(s.capital)}{s.open_trades ? <span className="text-amber-300"> in a trade</span> : s.paused ? <span className="text-red-300"> paused</span> : null}</div></div>
            {d.is_admin && <div className="relative order-3 col-span-2 h-5 rounded-sm bg-panel2 lg:order-none lg:col-span-1">
              {HOURS[s.key].map(([a, b, t]) => <div key={a} title={t} className="absolute inset-y-0 rounded-sm" style={{ left: X(a), width: `max(4px, ${X(b - a)})`, ...(s.key === "flush" ? { background: `repeating-linear-gradient(135deg, ${COLOR.flush}66 0 5px, transparent 5px 10px)` } : { background: COLOR[s.key] }) }} />)}
              {s.pool && <i className="absolute inset-y-0 w-px bg-white/70" style={{ left: X(23.05) }} title="17:03" />}
            </div>}
            <div className="text-right"><div className={`font-mono text-[14px] font-semibold ${tone(s.net)}`}>{signedUsd(s.net, 0)}<span className="ml-1 text-[11px] font-normal text-slate-500">{s.joined ? "since it joined" : "since start"}</span></div>
              {s.next && <div className="truncate text-[11.5px] text-slate-400" title={s.next}>next {s.next.split(",")[0]}</div>}</div>
          </div>
        ))}
        {d.is_admin && <div className="hidden grid-cols-[190px_minmax(0,1fr)_200px] gap-x-4 lg:grid"><span /><div className="flex justify-between font-mono text-[10.5px] text-slate-500">{["18:00", "00:00", "06:00", "12:00", "18:00"].map((x, i) => <span key={i}>{x}</span>)}</div><span /></div>}
      </div>
      {d.is_admin && <p className="mt-2 text-[12px] text-slate-400">White line: 17:03, when Option Picks sells. It is skipped on a day the Saturday Fly or a Down Strangle runs to 17:04. The One Trade Plan never trades a Saturday expiry, so it never meets the Saturday Fly.</p>}
    </Card>
  );
}

/* -------- money in use, by strategy, against the fund */
function UseBar({ d }) {
  const cap = d.fund.capital || 1;
  return (
    <div data-testid="fund-use-bar">
      <div className="relative flex h-2.5 overflow-hidden rounded-sm border border-line bg-panel2">
        {d.strategies.filter((s) => s.in_use > 0).map((s) => <div key={s.key} title={`${s.name}: $${n(s.in_use, 0)}`} style={{ width: `${(s.in_use / cap) * 100}%`, background: COLOR[s.key], marginRight: 2 }} />)}
        <div className="absolute -inset-y-1 w-px bg-amber-400" style={{ left: `${d.fund.max_use_pct}%` }} title={`utilisation cap ${d.fund.max_use_pct}%`} />
      </div>
      <div className="mt-1 flex flex-wrap justify-between gap-x-4 font-mono text-[10.5px] text-slate-500">
        <span>in use {usd0(d.fund.in_use)} ({n(d.fund.in_use_pct, 1)}%)</span>
        <span className="flex flex-wrap gap-x-3">{d.strategies.map((s) => <span key={s.key}><span style={{ color: COLOR[s.key] }}>■</span> {s.name}</span>)}</span>
        <span>most {d.fund.max_use_pct}% · free {usd0(d.fund.free)}</span>
      </div>
    </div>
  );
}

function Overview({ d, act, busy }) {
  const f = d.fund;
  const [yy, mm] = f.month.key.split("-").map(Number);
  const closed = (d.ledger || []).filter((x) => x.decision === "TAKEN" && x.status === "CLOSED" && x.net != null && x.exit_t && new Date((x.exit_t + 19800) * 1000).toISOString().slice(0, 7) === f.month.key).map((x) => ({ ts: x.exit_t, net: x.net })).sort((a, b) => a.ts - b.ts);
  return (
    <div className="space-y-3">
      <Money d={d} />
      <Card title="This month" sub={`Target ${f.month.target_pct}% of the fund · ${f.month.days_left} days left`} testid="fund-month">
        <div className="grid items-start gap-x-6 gap-y-4 xl:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
          <div><MonthPath year={yy} month={mm} rows={closed} target={f.month.target} loss={f.month.loss_limit} now={Date.now() / 1000} /><p className="mt-1 text-[11.5px] text-slate-500">Solid line: this month's closed trades. Dotted line: the steady way to the target. Green zone: target reached. Red zone: the month is stopped.</p></div>
          <div className="space-y-4">
            {d.is_admin && <Fuel label="Whole fund, loss from its peak" used={-f.dd} limit={f.dd_limit} text={`${usd0(-f.dd)} of ${usd0(f.dd_limit)}`} />}
            {d.is_admin && d.strategies.map((s) => <Fuel key={s.key} label={s.name} used={-s.dd} limit={s.dd_limit} text={`${usd0(-s.dd)} of ${usd0(s.dd_limit)}`} sub={s.paused ? `Paused: ${s.paused}` : null} />)}
            <Fuel label="Money in use" used={f.in_use_pct} limit={f.max_use_pct} text={`${n(f.in_use_pct, 0)}% of ${f.max_use_pct}%`} color="#38bdf8" />
            <p className="text-[11.5px] text-slate-500">Each bar fills as a limit is used up.{d.is_admin ? " When a loss bar is full, that strategy stops." : ""}</p>
          </div>
        </div>
      </Card>
      <Card title="Decisions now" sub="What the fund is doing with each strategy, from its rules" testid="fund-decisions" pad={false}>
        <div className="divide-y divide-line/60">
          {d.decisions.map((x) => (
            <div key={x.key} className="flex items-start gap-3 px-3 py-1.5">
              <span className="w-[92px] shrink-0 pt-0.5"><Chip status={x.status} /></span>
              <span className="min-w-0 text-[12.5px] leading-relaxed text-slate-200">{x.text}</span>
            </div>
          ))}
        </div>
      </Card>
      <Card title="Allocation and money in use" sub="the money each one gets for its next trade" testid="fund-allocation" pad={false}>
        <div className="overflow-x-auto scroll-thin">
          <table className="desk-table">
            <thead><tr><th>Strategy</th><th className="num">Money</th><th className="num">Largest position</th><th className="num">Margin in use</th>
              <th className="num">Open P&L</th><th className="num">This month</th><th className="num">Since start</th>{d.is_admin && <th className="num">From peak / stop</th>}<th>Status</th>{d.is_admin && <th />}</tr></thead>
            <tbody>
              {d.strategies.map((s) => (
                <tr key={s.key}>
                  <td>{s.to ? <Link to={s.to} className="font-semibold text-slate-100 hover:text-amber-300">{s.name}</Link> : <span className="font-semibold text-slate-100">{s.name}</span>}<div className="text-[11px] text-slate-500">{s.what}</div></td>
                  <td className="num whitespace-nowrap">{usd0(s.capital)}{s.pool && <span className="text-[10.5px] text-slate-500"> shared</span>}</td><td className="num">{usd0(s.position)}</td>
                  <td className="num">{usd0(s.in_use)}</td><td className={`num ${tone(s.open_net)}`}>{signedUsd(s.open_net)}</td><td className={`num ${tone(s.month_net)}`}>{signedUsd(s.month_net)}</td>
                  <td className={`num font-semibold ${tone(s.net)}`}>{signedUsd(s.net)}</td>{d.is_admin && <td className="num">{usd0(s.dd)} / {usd0(-s.dd_limit)}</td>}
                  <td><Chip status={s.paused ? "PAUSED" : s.capital <= 0 ? "OFF" : s.open_trades ? "IN TRADE" : "ACTIVE"} /></td>
                  {d.is_admin && <td className="text-right">{s.paused
                    ? <Btn tone="teal" disabled={busy} onClick={() => act({ action: "resume", strategy: s.key }, `${s.name} resumed`)} data-testid={`fund-resume-${s.key}`}>Resume</Btn>
                    : <Btn tone="ghost" disabled={busy || s.capital <= 0} onClick={() => act({ action: "pause", strategy: s.key }, `${s.name} paused`)} data-testid={`fund-pause-${s.key}`}>Pause</Btn>}</td>}
                </tr>
              ))}
              <tr className="border-t-2 border-line2 font-semibold">
                <td>Fund</td><td className="num">{usd0(f.value)}</td><td />
                <td className="num">{usd0(f.in_use)}</td><td className={`num ${tone(f.open)}`}>{signedUsd(f.open)}</td><td className={`num ${tone(f.month.net)}`}>{signedUsd(f.month.net)}</td>
                <td className={`num ${tone(f.closed)}`}>{signedUsd(f.closed)}</td>{d.is_admin && <td className="num">{usd0(f.dd)} / {usd0(-f.dd_limit)}</td>}
                <td><Chip status={f.stop_all ? "STOPPED" : f.month.stopped ? "STOPPED" : "ACTIVE"} /></td>{d.is_admin && <td />}
              </tr>
            </tbody>
          </table>
        </div>
        <div className="border-t border-line px-3 py-2"><UseBar d={d} /></div>
      </Card>
      {d.is_admin && d.exchange && !d.exchange.error && (
        <Card title="Delta account" sub="Read-only balance check. The paper fund does not use this money." testid="fund-exchange">
          <div className="grid gap-2 sm:grid-cols-2">
            {["TESTNET", "LIVE"].map((m) => { const x = d.exchange[m] || {}; return (
              <div key={m} className="flex items-center justify-between gap-3 rounded-sm border border-line bg-panel2 px-2.5 py-1.5">
                <div><div className="font-mono text-[10.5px] text-slate-500">{m === "LIVE" ? "Live key (real money)" : "Testnet key (practice)"}</div>
                  <div className="font-mono text-[14px] text-slate-100">{x.connected ? (x.balance_inr != null ? `₹${n(x.balance_inr, 0)} ≈ $${n(x.balance_usd, 0)}` : "connected") : "not connected"}</div>
                  {x.error && <div className="text-[11.5px] text-red-300">{x.error}</div>}</div>
                <span className="font-mono text-[10.5px] text-slate-500">{x.connected && x.checked_at ? `checked ${ago(x.checked_at)}` : ""}</span>
              </div>); })}
          </div>
        </Card>
      )}
    </div>
  );
}

function Checks({ integ }) {
  if (!integ) return <Empty>The first signal check runs a few minutes after a restart.</Empty>;
  return (
    <div className="space-y-3" data-testid="fund-checks">
      <Note tone="plain">Checked again every 4 minutes on this server: candle data without gaps, every candle close scanned, live signals against the rules run again, paper results against the backtest. Last check {ago(integ.summary?.at)}.</Note>
      {GROUPS.map(([g, title]) => (
        <Card key={g} title={title} right={<span className="font-mono text-[11px] text-slate-400">{(integ[g] || []).filter((c) => c.status === "OK").length} of {(integ[g] || []).length} pass</span>} pad={false} testid={`fund-checks-${g}`}>
          <div className="overflow-x-auto scroll-thin"><table className="desk-table">
            <tbody>{(integ[g] || []).map((c) => (
              <tr key={c.name} title={c.more || ""}><td className="w-[250px] text-slate-200">{c.name}</td><td className="w-[72px]"><Chip status={c.status === "WAIT" ? "PENDING" : c.status} label={c.status === "WAIT" ? "WAITING" : undefined} /></td>
                <td className="whitespace-normal text-[12px] text-slate-300">{c.detail}{c.more && <div className="text-[11px] text-slate-500">{c.more}</div>}</td></tr>))}
            </tbody>
          </table></div>
        </Card>
      ))}
    </div>
  );
}

function History({ h, names }) {
  const [view, setView] = useState("rules");
  if (!h) return <Empty>The history table is worked out a few minutes after a restart.</Empty>;
  const v = h.views[view], s = v.summary;
  if (!s) return <Empty>No backtest months yet.</Empty>;
  return (
    <div className="space-y-3" data-testid="fund-history">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Tabs testid="fund-view" value={view} onChange={setView} items={[["rules", "With the fund's rules"], ["plain", "Every trade, no rules"], ["stress", "Worse option fills"]]} />
        <span className="font-mono text-[11px] text-slate-500">backtest {h.from} → {h.to} · {s.months} months · not live results</span>
      </div>
      <KpiStrip testid="fund-history-kpi" items={[
        { label: "Average month", value: pc(s.avg_pct), cls: tone(s.avg_pct), sub: `median ${pc(s.median_pct)}` },
        { label: `Reached ${h.target_pct}%`, value: `${s.hit} of ${s.months}`, sub: `last 12 months: ${s.last12_hit} of ${s.last12_n}` },
        { label: "Losing months", value: `${s.negative} of ${s.months}`, cls: s.negative ? "text-red-300" : "text-slate-50" },
        { label: "Worst month", value: pc(s.worst_pct), cls: "text-red-300", sub: s.worst_month },
        { label: "Last 12 months", value: pc(s.last12_avg_pct), cls: tone(s.last12_avg_pct), sub: "average month" },
      ]} />
      <Card title="Return by month" sub="% of the fund, by the month a trade closed" testid="fund-months">
        <MonthBars months={v.months} target={h.target_pct} stop={h.stop_pct ?? 10} names={names} />
        <More label="Month by month" className="mt-2" testid="fund-months-more">
          <div className="max-h-[360px] overflow-auto scroll-thin">
            <table className="desk-table">
              <thead><tr><th>Month</th><th className="num">Fund</th><th className="num">Net</th>{KEYS.map((k) => <th key={k} className="num">{names[k]}</th>)}<th className="num">Taken</th><th className="num">Not taken</th><th>Stops</th></tr></thead>
              <tbody>{[...v.months].reverse().map((m) => (
                <tr key={m.month}><td className="font-mono">{m.month}</td><td className={`num font-semibold ${tone(m.pct)}`}>{pc(m.pct)}</td><td className={`num ${tone(m.net)}`}>{signedUsd(m.net, 0)}</td>
                  {KEYS.map((k) => <td key={k} className={`num ${tone(m.by[k])}`}>{signedUsd(m.by[k], 0)}</td>)}
                  <td className="num">{m.taken}</td><td className="num">{m.skipped || ""}</td><td className="whitespace-normal text-[11.5px] text-slate-400">{(m.stops || []).join(" ")}</td></tr>))}
              </tbody>
            </table>
          </div>
        </More>
      </Card>
      <div className="grid gap-3 lg:grid-cols-2">
        <Card title="Fund P&L" sub="Closed trades, after fees" testid="fund-curve">
          <LineChart series={[{ name: "Net P&L $", color: VIZ.s1, points: v.curve }]} xFmt={(t) => ist(t)} yFmt={(x) => n(x, 0)} unit=" $" height={170} />
        </Card>
        <Card title="At smaller sizes" sub="Same rules, less money on each trade" testid="fund-scale" pad={false}>
          <div className="overflow-x-auto scroll-thin">
            <table className="desk-table">
              <thead><tr><th>Size</th><th className="num">Avg month</th><th className="num">Hit {h.target_pct}%</th><th className="num">Losing</th><th className="num">Worst</th><th className="num">Stops</th></tr></thead>
              <tbody>{h.scale.map((x) => (
                <tr key={x.size} className={x.size === 1 ? "bg-amber-500/[0.06]" : ""}><td className="whitespace-nowrap font-mono">{n(x.size, 2)}×{x.size === 1 ? " plan" : ""}</td><td className={`num ${tone(x.avg_pct)}`}>{pc(x.avg_pct)}</td>
                  <td className="num whitespace-nowrap">{x.hit} of {x.months}</td><td className="num">{x.negative}</td><td className="num text-red-300">{pc(x.worst_pct)}</td><td className="num">{x.stops}</td></tr>))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>
      <Card title="By strategy in this view" pad={false} testid="fund-history-by">
        <div className="overflow-x-auto scroll-thin"><table className="desk-table">
          <thead><tr><th>Strategy</th><th className="num">Net for the fund</th><th className="num">Trades taken</th><th className="num">Not taken</th></tr></thead>
          <tbody>{KEYS.map((k) => (
            <tr key={k}><td>{names[k]}</td><td className={`num ${tone(v.by[k].net)}`}>{signedUsd(v.by[k].net, 0)}</td><td className="num">{v.by[k].taken}</td><td className="num">{v.by[k].skipped}</td></tr>))}
          </tbody>
        </table></div>
      </Card>
      <Note>This is a backtest of your plan, not live trading. Open trades run to their own exit after a stop, so a month can end below the month stop. {view === "stress" ? "Worse option fills = every option sold 5% cheaper and bought back 5% dearer, with double fees. " : ""}{h.flush_note}</Note>
    </div>
  );
}

function Journal({ d }) {
  const [rows, pager] = usePaged(d.ledger, 100);
  return (
    <div className="grid gap-3 2xl:grid-cols-[1.6fr_1fr]">
      <Card title="Fund journal" sub="Every strategy trade since the fund started, and what the fund decided" pad={false} testid="fund-ledger">
        <div className="overflow-x-auto scroll-thin">
          <table className="desk-table">
            <thead><tr><th>Entry (IST)</th><th>Strategy</th><th>Trade</th><th>Decision</th><th className="num">Size</th><th className="num">Margin</th><th>Exit (IST)</th><th className="num">Net for the fund</th></tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={r.id} title={r.reason || ""}><td className="font-mono">{r.entry_ist}</td><td className="whitespace-nowrap"><i className="mr-1.5 inline-block h-2 w-2 rounded-full" style={{ background: COLOR[r.strat] }} />{r.name}</td><td className="whitespace-nowrap">{r.label}</td>
                <td><Chip status={r.decision} />{r.reason && <div className="max-w-[260px] whitespace-normal text-[11px] text-slate-500">{r.reason}</div>}</td>
                <td className="num">{n(r.k, 2)}×</td><td className="num">{r.decision === "TAKEN" ? usd0(r.margin) : "—"}</td><td className="font-mono">{r.exit_ist || (r.status === "OPEN" ? "open" : "—")}</td>
                <td className={`num font-semibold ${tone(r.net)}`}>{r.net == null ? "—" : `${signedUsd(r.net)}${r.status === "OPEN" ? " open" : ""}`}</td></tr>))}
            </tbody>
          </table>
          {pager}
          {!d.ledger.length && <div className="p-4 text-center text-xs text-slate-500">No strategy has traded since the fund started on {ist(d.fund.start)}.</div>}
        </div>
      </Card>
      <Card title="Decision log" sub="Starts, trades taken or not, stops, resumes and setting changes" testid="fund-events">
        <div className="max-h-[460px] overflow-auto scroll-thin text-[12px]">
          {(d.events || []).map((e, i) => <div key={i} className={`border-b border-line/60 py-1 ${e.level === "error" ? "text-red-300" : e.level === "warn" ? "text-amber-300" : "text-slate-300"}`}><span className="font-mono text-slate-500">{ist(e.at)}</span> {e.text}</div>)}
        </div>
      </Card>
    </div>
  );
}

function Settings({ d, reload, act, busy }) {
  const s = d.settings;
  const [v, setV] = useState(null);
  const [saving, setSaving] = useState(false);
  const [word, setWord] = useState("");
  useEffect(() => { setV({ capital: s.capital, target_pct: s.target_pct, month_loss_pct: s.month_loss_pct, fund_dd_pct: s.fund_dd_pct, pool: s.pool, flush: s.flush, free: s.free, lock_at_target: s.lock_at_target, strat_dd_pct: { ...s.strat_dd_pct } }); }, [JSON.stringify(s)]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!v) return null;
  const num = (x) => (x === "" || x == null ? null : Number(x));
  const sum = ["pool", "flush", "free"].reduce((a, k) => a + (Number(v[k]) || 0), 0), over = sum > (Number(v.capital) || 0);
  const save = async () => {
    setSaving(true);
    try {
      await api.put("/fund/settings", { capital: num(v.capital), target_pct: num(v.target_pct), month_loss_pct: num(v.month_loss_pct), fund_dd_pct: num(v.fund_dd_pct), pool: num(v.pool), flush: num(v.flush), free: num(v.free),
        lock_at_target: !!v.lock_at_target, strat_dd_pct: Object.fromEntries(Object.entries(v.strat_dd_pct).map(([k, x]) => [k, Number(x) || 0])) });
      toast.success("Plan saved. It applies to new trades."); reload();
    } catch (e) { toast.error(errText(e)); }
    setSaving(false);
  };
  const F = ({ k, label, hint }) => <Field label={label} hint={hint}><Input type="number" value={v[k] ?? ""} onChange={(e) => setV({ ...v, [k]: e.target.value })} data-testid={`fund-set-${k}`} /></Field>;
  return (
    <div className="space-y-3" data-testid="fund-settings">
      <Card title="Plan" sub="Paper fund. A change applies to new trades; trades already decided keep their size.">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {F({ k: "capital", label: "Fund capital ($)" })}
          {F({ k: "pool", label: "Shared by the three ($)", hint: "one trade at a time" })}
          {F({ k: "flush", label: "Flush Short ($)" })}
          {F({ k: "free", label: "Always free ($)", hint: "kept back first after losses" })}
          {F({ k: "target_pct", label: "Monthly target (%)" })}
          {F({ k: "month_loss_pct", label: "Month stop (% loss)", hint: "no new trades until next month" })}
          {F({ k: "fund_dd_pct", label: "Fund stop (% from peak)", hint: "needs Resume all" })}
        </div>
        <div className="mt-3 overflow-x-auto scroll-thin">
          <table className="desk-table">
            <thead><tr><th>Strategy</th><th className="num">Money</th><th className="num">Pause after falling (%)</th><th className="num">= in $</th></tr></thead>
            <tbody>{d.strategies.map((x) => { const capS = Number(v[x.pool ? "pool" : "flush"]) || 0; return (
              <tr key={x.key}><td>{x.name}</td><td className="num">{x.pool ? "up to " : ""}{usd0(capS)}</td>
                <td className="num"><Input type="number" className="!w-24 text-right" value={v.strat_dd_pct[x.key] ?? ""} onChange={(e) => setV({ ...v, strat_dd_pct: { ...v.strat_dd_pct, [x.key]: e.target.value } })} data-testid={`fund-dd-${x.key}`} /></td>
                <td className="num">{usd0(capS * (Number(v.strat_dd_pct[x.key]) || 0) / 100)}</td></tr>); })}
            </tbody>
          </table>
        </div>
        <label className="mt-3 flex items-center gap-2 text-[12.5px] text-slate-300"><input type="checkbox" checked={!!v.lock_at_target} onChange={(e) => setV({ ...v, lock_at_target: e.target.checked })} data-testid="fund-set-lock" /> When the monthly target is reached, take no new trades until next month</label>
        <div className="mt-3 flex flex-wrap items-center gap-2"><Btn disabled={saving || over} onClick={save} data-testid="fund-save">{saving ? "Saving…" : "Save plan"}</Btn>{over && <span className="text-[12px] text-red-300">Shared + Flush Short + free is {usd0(sum)}: more than the fund.</span>}</div>
        <Note tone="plain" className="mt-2">{d.why_defaults}</Note>
      </Card>
      <Card title="Controls">
        <div className="flex flex-wrap items-center gap-2">
          {d.fund.stop_all || d.fund.month.stopped
            ? <Btn tone="teal" disabled={busy} onClick={() => act({ action: "resume_all" }, "Fund resumed")} data-testid="fund-resume-all">Resume all</Btn>
            : <Btn tone="red" disabled={busy} onClick={() => act({ action: "stop_all" }, "Fund stopped")} data-testid="fund-stop-all">Stop all</Btn>}
          <span className="mx-2 h-5 w-px bg-line" />
          <Input className="!w-36" placeholder="type RESTART" value={word} onChange={(e) => setWord(e.target.value)} data-testid="fund-restart-word" />
          <Btn tone="ghost" disabled={busy || word.trim().toUpperCase() !== "RESTART"} onClick={() => { act({ action: "restart", confirm: word }, "New fund book started"); setWord(""); }} data-testid="fund-restart">Start a new fund book</Btn>
        </div>
        <Note tone="plain" className="mt-2">Stop all and Pause only stop the fund from taking new trades; the strategy pages keep their own paper journals. A new fund book sets P&L, peaks and stops back to zero from now and keeps the plan.</Note>
      </Card>
    </div>
  );
}

export default function FundManager() {
  const { data: d, reload } = useFetch("/fund", 30000);
  const [tab, setTab] = useState("now");
  const [busy, setBusy] = useState(false);
  if (!d) return <Empty>Loading the fund…</Empty>;
  if (d.loading) return <div className="space-y-3"><PageHead title="Fund Manager" /><Note>The fund is being worked out. This takes about four minutes after a restart, once Option Picks has finished its own calculation.{d.error ? ` Last error: ${d.error}` : ""}</Note></div>;
  const act = async (body, ok) => {
    setBusy(true);
    try { await api.post("/fund/control", body); toast.success(ok); reload(); } catch (e) { toast.error(errText(e)); }
    setBusy(false);
  };
  const f = d.fund, sm = d.integrity?.summary;
  const tabs = [["now", "Now"], ["checks", `Signal check${sm ? ` · ${sm.ok}/${sm.total}` : ""}`], ["history", "History"], ["journal", "Journal"]];
  if (d.is_admin) tabs.push(["settings", "Plan and controls"]);
  return (
    <div className="space-y-3" data-testid="fund-page">
      <PageHead title="Fund Manager"
        sub={`One paper fund over One Trade Plan, Option Picks 17:03, Saturday Fly and Flush Short v3: the first three share one pool and trade one at a time, Flush Short has its own money, a part always stays free; it stops a strategy or the whole fund at its loss limits and tracks the monthly target. It follows the strategies' paper trades and never sends an order. Started ${ist(f.start)} · updated ${ist(d.computed_at)}.`}
        right={<span className="flex items-center gap-2"><Chip status="PAPER" testid="fund-mode" /><Chip status={f.stop_all || f.month.stopped ? "STOPPED" : "ACTIVE"} testid="fund-status" /></span>} />
      {d.error && <Note tone="red">Last update failed: {d.error}</Note>}
      <KpiStrip testid="fund-kpi" items={[
        { label: "Fund value", value: usd0(f.value), sub: `capital ${usd0(f.capital)} · open ${signedUsd(f.open, 0)}` },
        { label: `This month (${f.month.key})`, value: signedUsd(f.month.net, 0), cls: tone(f.month.net), sub: `${pc(f.month.pct, 2)} of the fund` },
        { label: `To the ${f.month.target_pct}% target`, value: f.month.target_hit ? "reached" : usd0(f.month.gap), cls: f.month.target_hit ? "text-teal-300" : "text-slate-50", sub: f.month.target_hit ? `target ${usd0(f.month.target)}` : `${usd0(f.month.per_day)} a day for ${f.month.days_left} days` },
        { label: "Money in use", value: `${n(f.in_use_pct, 0)}%`, sub: `${usd0(f.in_use)} · most ${usd0(f.pool + f.flush)}` },
        ...(d.is_admin ? [{ label: "From the peak", value: usd0(f.dd), cls: f.dd < 0 ? "text-red-300" : "text-slate-50", sub: `fund stop at ${usd0(-f.dd_limit)}` }] : []),
        { label: "Signal check", value: sm ? `${sm.ok} / ${sm.total}` : "—", cls: sm && (sm.fail || sm.warn) ? "text-amber-300" : "text-teal-300", sub: sm ? (sm.fail || sm.warn ? `${sm.fail + sm.warn} to look at` : sm.wait ? `${sm.wait} waiting for data` : "all pass") : "running" },
      ]} />
      <Tabs testid="fund-tab" value={tab} onChange={setTab} items={tabs} />
      {tab === "now" && <Overview d={d} act={act} busy={busy} />}
      {tab === "checks" && <Checks integ={d.integrity} />}
      {tab === "history" && <History h={d.history} names={namesOf(d)} />}
      {tab === "journal" && <Journal d={d} />}
      {tab === "settings" && d.is_admin && <Settings d={d} reload={reload} act={act} busy={busy} />}
    </div>
  );
}
