import React, { useEffect, useRef, useState } from "react";
import { Check, X } from "lucide-react";
import { useFetch } from "@/hooks/useFetch";
import { api, errText } from "@/lib/api";
import { Card, Empty, Note, PageHead, RuleCard } from "@/components/desk/ui";
import { Field, Input, Btn } from "@/components/desk/forms";
import { Growth, MonthMap } from "@/components/desk/PageViz";
import SignalCheck from "@/components/desk/SignalCheck";
import { dmy, n, signedUsd } from "@/lib/fmt";

// Closing Bell (owner, 26 Dec 2026): the signal for the owner's own automation on Delta. Admin only; the server holds no keys and places no order (backend/closing.py).
// The page answers three questions in this order: trade or skip, how many lots, and what to type on Delta.
const usd = (v, d = 1) => (v == null ? "—" : `$${n(v, d)}`);
const pct = (v, d = 0) => (v == null ? "—" : `${n(v * 100, d)}%`);
const tone = (v) => (v > 0 ? "text-teal-300" : v < 0 ? "text-red-300" : "text-slate-200");
const SIZE = { 0.5: "Half size", 1: "Normal size", 1.5: "1.5 times size" };
const left = (s) => { const x = Math.max(0, Math.ceil(s)); return x >= 3600 ? `${Math.floor(x / 3600)} h ${Math.floor((x % 3600) / 60)} min` : `${Math.floor(x / 60)}:${String(x % 60).padStart(2, "0")}`; };

/** The server's clock, so a wrong clock on the phone cannot move the countdown. */
function useServerNow(now) {
  const off = useRef(0), [, tick] = useState(0);
  useEffect(() => { if (now) off.current = now - Date.now() / 1000; }, [now]);
  useEffect(() => { const i = setInterval(() => tick((x) => x + 1), 500); return () => clearInterval(i); }, []);
  return Date.now() / 1000 + off.current;
}

const STEPS = [["signal", "5:01", "Signal"], ["buy", "5:02", "Buy protection"], ["sell", "5:03", "Sell"], ["settle", "5:30", "Settles"]];
function Rail({ times, now }) {
  const next = STEPS.findIndex(([k]) => now < times[k]);
  return (
    <ol className="grid grid-cols-4" data-testid="cb-rail">{STEPS.map(([k, t, label], i) => { const done = next === -1 || i < next, on = i === next; return (
      <li key={k} className={`border-t-[3px] pt-2 ${done ? "border-teal-400" : on ? "border-amber-400" : "border-line2"}`}>
        <div className={`font-mono text-[15px] font-bold ${done ? "text-slate-300" : on ? "text-amber-300" : "text-slate-400"}`}>{t}</div>
        <div className="pr-2 text-[12px] leading-snug text-slate-400">{label}{on && <span className="block font-mono text-amber-200">in {left(times[k] - now)}</span>}</div>
      </li>); })}</ol>
  );
}

function Checks({ v }) {
  return (
    <ul className="space-y-1.5" data-testid="cb-checks">{(v.checks || []).map((c) => (
      <li key={c.key} className="flex items-center justify-between gap-3 text-[13px] text-slate-300"><span className="flex items-center gap-2">{c.ok ? <Check size={15} className="shrink-0 text-teal-300" aria-label="passed" /> : <X size={15} className="shrink-0 text-red-300" aria-label="failed" />}{c.label}</span>
        <b className={`font-mono ${c.ok ? "text-slate-100" : "text-red-300"}`}>{c.key === "put" ? usd(c.value) : pct(c.value)}</b></li>))}</ul>
  );
}

/** Where today's premium stands between half, normal and 1.5 times size. */
function PremiumBar({ v, limits }) {
  if (v.ratio == null) return null;
  const max = limits.rich * 1.6, at = Math.min(1, v.ratio / max), a = limits.poor / max, b = limits.rich / max;
  return (
    <div data-testid="cb-premium">
      <div className="flex items-baseline justify-between text-[13px] text-slate-300"><span>Both bids together</span><b className="font-mono text-slate-50">{usd(v.premium)} <span className="font-normal text-slate-400">({pct(v.ratio, 2)} of BTC)</span></b></div>
      <div className="relative mt-3 flex h-2.5 gap-[2px]"><span className="rounded-l-full bg-slate-600" style={{ width: pct(a, 2) }} /><span className="bg-sky-500/70" style={{ width: pct(b - a, 2) }} /><span className="flex-1 rounded-r-full bg-amber-400/80" />
        <span className="absolute -top-1.5 h-[22px] w-[3px] rounded bg-white" style={{ left: `calc(${pct(at, 2)} - 1px)` }} aria-hidden="true" /></div>
      <div className="mt-1.5 flex text-[11.5px] text-slate-400"><span style={{ width: pct(a, 2) }}>Half</span><span style={{ width: pct(b - a, 2) }}>Normal, from {usd(limits.poor * v.price, 0)}</span><span>1.5 times, from {usd(limits.rich * v.price, 0)}</span></div>
    </div>
  );
}

const STAND = "If they already have about these lots, change nothing.";
function todo(v) {
  if (v.action === "SKIP") return "Delete both automations for today, before 5:02. Make them again after 5:30.";
  if (v.step === 1) return `Both automations need ${n(v.lots, 0)} lots. ${STAND}`;
  if (v.step === 1.5) return `Add a second pair with ${n(v.lots - v.normal_lots, 0)} lots for today only, or make both again with ${n(v.lots, 0)} lots.`;
  return `Make both automations again with ${n(v.lots, 0)} lots for today.`;
}

function Signal({ d, now }) {
  const s = d.today?.signal, v = s || d.live, T = d.times, first = d.day < d.first_day;
  const over = now >= T.settle, missed = d.today?.status === "missed";
  const skip = v?.action === "SKIP";
  const state = over || (!v && now >= T.signal) ? "rest" : s ? (skip ? "skip" : "trade") : v ? "preview" : "rest";
  const box = { trade: "border-teal-400/70 bg-teal-500/[0.08]", skip: "border-red-400/70 bg-red-500/[0.08]", preview: "border-amber-400/50 bg-amber-500/[0.05]", rest: "border-line bg-panel" }[state];
  const nextTs = now < T.signal ? T.signal : T.signal + 86400;
  return (
    <section className={`rounded-lg border-2 p-4 sm:p-5 ${box}`} data-testid="cb-signal" aria-live="polite">
      {state === "rest" ? (
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div><p className="text-[13px] text-slate-400">{missed && !over ? "No signal today" : "Next signal"}</p>
            <p className="font-mono text-[34px] font-bold leading-tight text-slate-50" data-testid="cb-next">{missed && !over ? "Do it yourself or skip" : `in ${left(nextTs - now)}`}</p>
            <p className="mt-1 max-w-[62ch] text-[13.5px] leading-relaxed text-slate-300">{missed && !over ? d.today.why : "Every day at 5:01 PM. From 4:30 PM this page shows the live prices and what the signal would be, so you can prepare."}</p></div>
          {d.today?.net != null && <div className="text-right"><p className="text-[13px] text-slate-400">Today's practice result</p><p className={`font-mono text-[26px] font-bold ${tone(d.today.net)}`}>{signedUsd(d.today.net)}</p></div>}
        </div>
      ) : (
        <div className="grid gap-5 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
          <div>
            <p className="text-[13px] text-slate-400">{s ? `Signal given at ${s.at} IST${s.late ? ", later than planned" : ""}` : `Not the signal yet. If it came now:`}</p>
            <p className={`mt-0.5 font-mono text-[44px] font-bold leading-none tracking-tight sm:text-[56px] ${skip ? "text-red-300" : s ? "text-teal-300" : "text-amber-300"}`} data-testid="cb-action">{v.action}</p>
            {!skip && <p className="mt-2 text-[19px] font-semibold text-slate-50" data-testid="cb-lots">{SIZE[v.step]}: <span className="font-mono">{n(v.lots, 0)}</span> lots</p>}
            <p className="mt-1 text-[14px] text-slate-300">{v.why}.</p>
            <p className="mt-3 max-w-[56ch] rounded-md border border-line2 bg-panel2 px-3 py-2 text-[14px] leading-relaxed text-slate-100" data-testid="cb-todo">{s ? todo(v) : `The signal comes in ${left(T.signal - now)}. Prices can still change it.`}</p>
            {first && <p className="mt-2 text-[12.5px] text-amber-200">Today is a preview only. The practice record starts on {dmy(d.first_day)}.</p>}
          </div>
          <div className="space-y-4"><Checks v={v} /><PremiumBar v={v} limits={d.limits} />
            <p className="font-mono text-[12.5px] text-slate-400">BTC {usd(v.price, 0)} · strike {n(v.put.k, 0)} · put bid {usd(v.put.bid)} · call bid {usd(v.call.bid)}</p></div>
        </div>
      )}
      <div className="mt-5"><Rail times={T} now={now} /></div>
    </section>
  );
}

function Order({ title, when, side, rows, off }) {
  return (
    <section className={`rounded-lg border bg-panel ${off ? "border-line opacity-60" : side === "Buy" ? "border-teal-400/40" : "border-red-400/40"}`}>
      <header className="flex items-baseline justify-between gap-3 border-b border-line px-4 py-2.5"><h3 className="text-[15px] font-semibold text-slate-50">{title}</h3><span className="font-mono text-[13px] text-slate-300">{when}</span></header>
      <dl className="divide-y divide-line/70 px-4">{rows.map(([k, val, note]) => (
        <div key={k} className="flex items-baseline justify-between gap-4 py-2"><dt className="text-[13px] text-slate-400">{k}</dt><dd className="text-right font-mono text-[15px] font-semibold text-slate-50">{val}{note && <span className="block font-sans text-[11.5px] font-normal text-slate-400">{note}</span>}</dd></div>))}</dl>
    </section>
  );
}

function OnDelta({ d }) {
  const v = d.today?.signal || d.live;
  const skip = v?.action === "SKIP", far = v && Math.max(v.otm_put, v.otm_call) > d.otm_max;
  const lots = !v ? "from the signal" : skip ? "none today" : n(v.lots, 0);
  const otm = (x) => (v ? `OTM ${Math.min(x, d.otm_max)}` : "from the signal");
  return (
    <section data-testid="cb-delta">
      <h2 className="text-[16px] font-semibold text-slate-50">What to type on Delta</h2>
      <p className="mb-3 mt-0.5 text-[13px] text-slate-400">Options, then New, then Automate. Make the protection first.</p>
      <div className="grid gap-3 md:grid-cols-2">
        <Order title="1. Protection" side="Buy" when="enters 17:02" off={skip} rows={[["Type", "Strangle, Buy"], ["Call", otm(v?.otm_call), v && usd(v.call_wing.k, 0)], ["Put", otm(v?.otm_put), v && usd(v.put_wing.k, 0)], ["Lots", lots], ["TP and SL", "Empty"], ["Exits at", "Expiry"]]} />
        <Order title="2. Sale" side="Sell" when="enters 17:03" off={skip} rows={[["Type", "Straddle, Sell"], ["Strike", "ATM", v && usd(v.put.k, 0)], ["Leverage", v?.delta_leverage ? `${v.delta_leverage}x` : skip ? "none today" : "from the signal", "so the margin of both options fits your capital"], ["Lots", lots], ["SL", "99%", "safety stop, not part of the rule. TP empty"], ["Exits at", "Expiry"]]} />
      </div>
      {far && <Note tone="amber" className="mt-3">Delta's automation goes up to 5 strikes away. The rule wants the protection a little further out today; OTM 5 is closer and costs a little more.</Note>}
      <p className="mt-3 text-[13px] leading-relaxed text-slate-300">After 5:02, look at Positions on Delta. If one of the two bought options is missing, delete the sale before 5:03.</p>
    </section>
  );
}

function Settings({ s, onSaved }) {
  const [v, setV] = useState({ capital: String(s.capital), leverage: String(s.leverage) }), [msg, setMsg] = useState(null);
  useEffect(() => { setV({ capital: String(s.capital), leverage: String(s.leverage) }); }, [s.capital, s.leverage]);
  const save = async (patch) => { setMsg(null); try { await api.post("/closing/settings", patch); await onSaved(); setMsg({ ok: true, text: "Saved" }); } catch (e) { setMsg({ ok: false, text: errText(e) }); } };
  return (
    <Card title="Your size" testid="cb-settings" right={<button type="button" data-testid="cb-toggle" onClick={() => save({ enabled: !s.enabled })} className={`rounded-sm border px-2 py-1 text-[12px] ${s.enabled ? "border-teal-400/50 bg-teal-500/10 text-teal-300" : "border-line2 text-slate-400"}`}>{s.enabled ? "Signal is on" : "Signal is off"}</button>}>
      <div className="grid grid-cols-2 gap-3"><Field label="Capital ($)"><Input type="number" min="100" step="any" value={v.capital} onWheel={(e) => e.currentTarget.blur()} onChange={(e) => setV((x) => ({ ...x, capital: e.target.value }))} /></Field>
        <Field label="Size leverage (x)"><Input type="number" min="1" step="any" value={v.leverage} onWheel={(e) => e.currentTarget.blur()} onChange={(e) => setV((x) => ({ ...x, leverage: e.target.value }))} /></Field></div>
      <div className="mt-3 flex items-center gap-3"><Btn data-testid="cb-save" onClick={() => save({ capital: Number(v.capital), leverage: Number(v.leverage) })}>Save size</Btn>{msg && <span role="status" className={`text-[12.5px] ${msg.ok ? "text-teal-300" : "text-red-300"}`}>{msg.text}</span>}</div>
      <p className="mt-2 text-[12px] leading-relaxed text-slate-400">The lots of the signal and the backtest below follow these two numbers. 25x is the size of the study.</p>
    </Card>
  );
}

const STATUS = { signal: "Waiting for the sale", open: "Open until 5:30", skipped: "Skipped", missed: "No signal", closed: "Closed", "no price": "No price" };
function Journal({ d }) {
  const s = d.summary;
  return (
    <Card title="Practice record" sub={d.journal.length ? `${s.trades} trades, ${s.wins} won, ${s.skipped} skipped` : undefined} testid="cb-journal"
      right={d.journal.length ? <span className="text-[12.5px] text-slate-400">Signal <b className={`font-mono ${tone(s.net)}`}>{signedUsd(s.net)}</b> · Excel rule <b className={`font-mono ${tone(s.rule_net)}`}>{signedUsd(s.rule_net)}</b></span> : null}>
      {d.journal.length ? (
        <div className="overflow-x-auto scroll-thin"><table className="desk-table"><thead><tr><th>Day</th><th>Signal</th><th className="num">Lots</th><th className="num">Strike</th><th className="num">Sold put + call</th><th className="num">Settled</th><th className="num">Net</th><th className="num">Total</th><th className="num">Excel rule, net</th></tr></thead>
          <tbody>{d.journal.map((j) => (
            <tr key={j.day}><td className="whitespace-nowrap font-mono">{dmy(j.day)}</td><td className="whitespace-nowrap">{j.action === "TRADE" ? SIZE[j.step] : STATUS[j.status]}{j.status !== "closed" && j.action === "TRADE" && <span className="ml-2 text-[12px] text-amber-200">{STATUS[j.status]}</span>}{j.action !== "TRADE" && <span className="ml-2 text-[12px] text-slate-500">{j.why}</span>}</td>
              <td className="num">{j.lots ? n(j.lots, 0) : "—"}</td><td className="num">{j.strike ? n(j.strike, 0) : "—"}</td><td className="num">{j.sold ? `${usd(j.sold[0])} + ${usd(j.sold[1])}` : "—"}</td><td className="num">{j.settle ? n(j.settle, 1) : "—"}</td>
              <td className={`num font-semibold ${tone(j.net)}`}>{j.net == null ? "—" : signedUsd(j.net)}</td><td className={`num ${tone(j.total)}`}>{signedUsd(j.total)}</td><td className={`num ${tone(j.rule_net)}`}>{j.rule_net == null ? "—" : j.rule_action === "SKIP" ? "skip" : signedUsd(j.rule_net)}</td></tr>))}</tbody></table></div>
      ) : <Empty>The first practice trade is on {dmy(d.first_day)}. It uses the live prices buyers pay at 5:03 PM.</Empty>}
    </Card>
  );
}

const ROWS = [["Trades", (s) => n(s.trades, 0)], ["Win ratio", (s) => pct(s.win_rate, 1)], ["Net profit, fixed capital", (s) => signedUsd(s.net, 0), true], ["Per month", (s) => signedUsd(s.monthly, 0)], ["Per year", (s) => pct(s.yearly_return, 1)], ["Net profit, compounded", (s) => signedUsd(s.compounded, 0)],
  ["Worst day", (s) => signedUsd(s.worst, 0)], ["Max drawdown", (s) => `${usd(s.max_dd, 0)} (${pct(s.max_dd_pct, 1)})`]];
function Backtest({ b }) {
  const [set, setSet] = useState("signal"), [all, setAll] = useState(false), x = b[set], trades = x.trades.slice().reverse();
  return (
    <section className="space-y-3" data-testid="cb-backtest">
      <div className="flex flex-wrap items-end justify-between gap-3"><div><h2 className="text-[16px] font-semibold text-slate-50">Backtest</h2><p className="mt-0.5 text-[13px] text-slate-400">{dmy(b.from)} to {dmy(b.to)}, ${n(b.capital, 0)} at {n(b.leverage, 0)}x, real traded prices, after fees and GST. Plan with about half.</p></div>
        <div role="tablist" className="flex rounded-md border border-line2 p-0.5">{[["signal", "Signal at 5:01"], ["rule", "Excel rule at 5:03"]].map(([k, t]) => <button key={k} role="tab" aria-selected={set === k} type="button" onClick={() => setSet(k)} data-testid={`cb-set-${k}`} className={`rounded px-3 py-1.5 text-[13px] font-semibold ${set === k ? "bg-amber-400 text-[#080a0d]" : "text-slate-300 hover:text-white"}`}>{t}</button>)}</div></div>
      <div className="grid gap-3 xl:grid-cols-[minmax(0,460px)_minmax(0,1fr)]">
        <Card title="Both side by side" pad={false}><div className="overflow-x-auto"><table className="desk-table"><thead><tr><th /><th className="num">Signal at 5:01<div className="font-normal normal-case text-slate-500">you can follow it</div></th><th className="num">Excel rule at 5:03<div className="font-normal normal-case text-slate-500">no time to change</div></th></tr></thead>
          <tbody>{ROWS.map(([t, f, strong]) => <tr key={t}><td>{t}</td><td className={`num ${strong ? "font-bold text-slate-50" : ""}`}>{f(b.signal.stats)}</td><td className={`num ${strong ? "font-bold text-slate-50" : ""}`}>{f(b.rule.stats)}</td></tr>)}
            {b.signal.years.map((y, i) => <tr key={y.year}><td>{y.year === "2024" ? "2024, from April" : y.year}</td><td className={`num ${tone(y.net)}`}>{signedUsd(y.net, 0)}</td><td className={`num ${tone(b.rule.years[i].net)}`}>{signedUsd(b.rule.years[i].net, 0)}</td></tr>)}</tbody></table></div></Card>
        <Growth title="Running net profit, fixed capital" points={x.trades.map((t) => [t.day, t.total])} drop color="#f0a000" testid="cb-growth" />
      </div>
      <MonthMap months={x.months.map((m) => ({ ...m, win_rate: m.wins / m.trades }))} testid="cb-months" />
      <Card title={`Trades, newest first (${n(trades.length, 0)})`} pad={false}><div className="overflow-x-auto scroll-thin"><table className="desk-table"><thead><tr><th>Day</th><th className="num">BTC</th><th className="num">Strike</th><th className="num">Premium</th><th>Size</th><th className="num">Lots</th><th className="num">Settled</th><th className="num">Net</th><th className="num">Total</th></tr></thead>
        <tbody>{(all ? trades : trades.slice(0, 15)).map((t) => <tr key={t.day}><td className="whitespace-nowrap font-mono">{dmy(t.day)}</td><td className="num">{n(t.price, 0)}</td><td className="num">{t.kp === t.kc ? n(t.kp, 0) : `${n(t.kp, 0)} / ${n(t.kc, 0)}`}</td><td className="num">{usd(t.premium)}</td><td className="whitespace-nowrap">{SIZE[t.step]}</td><td className="num">{n(t.lots, 0)}</td><td className="num">{n(t.settle, 0)}</td><td className={`num font-semibold ${tone(t.net)}`}>{signedUsd(t.net)}</td><td className="num">{signedUsd(t.total, 0)}</td></tr>)}</tbody></table></div>
        <div className="p-3"><Btn tone="ghost" onClick={() => setAll(!all)}>{all ? "Show 15" : "Show all trades"}</Btn></div></Card>
    </section>
  );
}

export default function ClosingBell() {
  const [fast, setFast] = useState(false);
  const { data: d, error, reload } = useFetch("/closing", fast ? 4000 : 30000, { topic: null });
  const { data: b, reload: reloadB } = useFetch("/closing/backtest");
  const now = useServerNow(d?.now);
  useEffect(() => { if (d) setFast(["preview", "signal", "open"].includes(d.phase)); }, [d]);
  if (error && !d) return <Empty>Could not load this page: {error}</Empty>;
  if (!d) return <Empty>Loading…</Empty>;
  return (
    <div className="space-y-6" data-testid="closing-bell">
      <PageHead title="Closing Bell" sub="Today's signal for your automation on Delta. The site only shows it: no order is placed." />
      {!d.settings.enabled && <Note tone="amber">The signal is off. Switch it on under Your size.</Note>}
      <Signal d={d} now={now} />
      <SignalCheck s="closing" />
      <OnDelta d={d} />
      <div className="grid items-start gap-3 xl:grid-cols-[minmax(0,1fr)_340px]"><Journal d={d} /><Settings s={d.settings} onSaved={() => Promise.all([reload(), reloadB()])} /></div>
      {b && <Backtest b={b} />}
      <RuleCard title="The rule" items={d.rules} testid="cb-rule" />
    </div>
  );
}
