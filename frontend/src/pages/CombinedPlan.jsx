import React, { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useFetch } from "@/hooks/useFetch";
import { Card, PageHead, Empty, Note, RuleCard, usePaged } from "@/components/desk/ui";
import { Btn, Input } from "@/components/desk/forms";
import { n, signedUsd } from "@/lib/fmt";
import { LineChart, VIZ } from "@/components/desk/charts";

// Three strategies together (owner, 14 Dec 2026; admin only): Option Picks + Market Plan + Saturday Fly on one account, in time
// order, from the three strategies' own history files (server: combined3.py, per 1 BTC per leg, built once per process). Everything
// in dollars is worked out here from the settings bar (capital, leverage per strategy, the Saturday money split, the compounding cap),
// fixed and compounded, the same arithmetic as the owner's workbook of 14 Dec 2026. Read-only: nothing on this page places an order.
const tone = (v) => (v > 0 ? "text-teal-300" : v < 0 ? "text-red-300" : "text-slate-300");
const pct = (v, d = 1) => (v == null || !Number.isFinite(v) ? "—" : `${(v * 100).toFixed(d)}%`);
const usd0 = (v) => (v == null ? "—" : `${v < 0 ? "−" : ""}$${n(Math.abs(v), 0)}`);
const usd2 = (v) => (v == null ? "—" : `${v < 0 ? "−" : ""}$${n(Math.abs(v), 2)}`);
const dmy = (iso) => (iso ? new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }) : "—");
const STRATS = ["Option Picks", "Market Plan", "Saturday Fly"];
const SCOL = { "Option Picks": "text-sky-300", "Market Plan": "text-amber-300", "Saturday Fly": "text-violet-300" };
const KEY = "viewsize:combined3";
const FIELDS = [["capital", "Capital ($)", "w-28"], ["lev_op", "Option Picks (x)", "w-20"], ["lev_mtp", "Market Plan (x)", "w-20"], ["lev_sat", "Saturday Fly (x)", "w-20"], ["comp_cap", "Compound on at most ($)", "w-28"]];

function useSettings(defaults) {
  const [v, setV] = useState(null);
  useEffect(() => {
    if (!defaults) return;
    let saved = null;
    try { saved = JSON.parse(localStorage.getItem(KEY) || "null"); } catch { saved = null; }
    setV({ ...defaults, ...(saved || {}) });
  }, [defaults]);
  const set = (k, x) => setV((o) => { const nv = { ...o, [k]: x }; try { localStorage.setItem(KEY, JSON.stringify(nv)); } catch { /* storage may be unavailable */ } return nv; });
  const reset = () => { try { localStorage.removeItem(KEY); } catch { /* ignore */ } setV({ ...defaults }); };
  return { v, set, reset };
}

const LOT = 0.001;
const qty = (cap, lev, div, price) => (cap > 0 && lev > 0 && price > 0 && div > 0 ? Math.floor((cap * lev) / div / price / LOT + 1e-9) * LOT : 0);

/** The workbook's arithmetic: fixed size from the capital, compounded from the balance after the previous trade (capped). */
function combine(rows, s) {
  const cap = Number(s.capital) || 0, cc = Number(s.comp_cap) || cap;
  const lev = { "Option Picks": Number(s.lev_op) || 0, "Market Plan": Number(s.lev_mtp) || 0, "Saturday Fly": Number(s.lev_sat) || 0 };
  const div = (r) => (r.s === "Saturday Fly" ? Number(s.sat_split) || 1 : r.div || 1);
  const run = (list, standalone) => {
    let bal = cap, peak = cap, dd = 0, ddp = 0, balC = cap, peakC = cap, ddC = 0, ddpC = 0, low = cap;
    const out = [];
    for (const r of list) {
      const k = r.share ?? 1;                       // Saturday Fly: half size in a volatile week
      const q = qty(cap * k, lev[r.s], div(r), r.price), qc = qty(Math.min(Math.max(balC, 0), cc) * k, lev[r.s], div(r), r.price);
      const net = r.net_btc * q, netC = r.net_btc * qc;
      bal += net; peak = Math.max(peak, bal); dd = Math.max(dd, peak - bal); ddp = peak > 0 ? Math.max(ddp, (peak - bal) / peak) : ddp; low = Math.min(low, bal);
      balC += netC; peakC = Math.max(peakC, balC); ddC = Math.max(ddC, peakC - balC); ddpC = peakC > 0 ? Math.max(ddpC, (peakC - balC) / peakC) : ddpC;
      out.push({ ...r, q, gross: r.gross_btc * q, costs: r.costs_btc * q, net, bal, dd: peak - bal, qc, netC, balC, ddC: peakC - balC });
    }
    const nets = out.map((r) => r.net), netsC = out.map((r) => r.netC);
    const wins = nets.filter((x) => x > 0).length;
    const sum = (xs) => xs.reduce((a, b) => a + b, 0);
    return { rows: out, trades: out.length, wins, losses: out.length - wins, win_rate: out.length ? wins / out.length : null, gross: sum(out.map((r) => r.gross)), costs: sum(out.map((r) => r.costs)),
      net: sum(nets), netC: sum(netsC), best: nets.length ? Math.max(...nets) : null, worst: nets.length ? Math.min(...nets) : null, bestC: netsC.length ? Math.max(...netsC) : null, worstC: netsC.length ? Math.min(...netsC) : null,
      dd, ddp, ddC, ddpC, low, end: cap + sum(nets), endC: cap + sum(netsC), standalone };
  };
  const all = run(rows, false);
  const per = Object.fromEntries(STRATS.map((k) => [k, run(rows.filter((r) => r.s === k), true)]));
  const years = [...new Set(rows.map((r) => r.day.slice(0, 4)))].sort();
  let startC = cap;
  const yearly = years.map((y) => {
    const sub = all.rows.filter((r) => r.day.startsWith(y));
    const by = Object.fromEntries(STRATS.map((k) => { const m = sub.filter((r) => r.s === k); return [k, { net: m.reduce((a, r) => a + r.net, 0), trades: m.length, wins: m.filter((r) => r.net > 0).length }]; }));
    const net = sub.reduce((a, r) => a + r.net, 0), netC = sub.reduce((a, r) => a + r.netC, 0), w = sub.filter((r) => r.net > 0).length;
    const row = { year: y, by, net, trades: sub.length, wins: w, win_rate: sub.length ? w / sub.length : null, ret: cap ? net / cap : null, netC, startC, retC: startC ? netC / startC : null, endC: startC + netC };
    startC += netC;
    return row;
  });
  const months = rows.length ? Math.max(1, (new Date(rows[rows.length - 1].day) - new Date(rows[0].day)) / (30.4375 * 86400000)) : 1;
  const worst = [...all.rows].sort((a, b) => a.net - b.net).slice(0, 8);
  return { all, per, yearly, months, worst, cap };
}

function Tile({ label, value, sub, cls = "text-slate-50", testid }) {
  return (
    <div className="min-w-0 rounded-lg border border-line bg-panel2/60 px-3 py-2" data-testid={testid}>
      <div className="truncate text-[11px] text-slate-400">{label}</div>
      <div className={`truncate font-mono text-[17px] font-bold leading-snug ${cls}`}>{value}</div>
      <div className="truncate text-[10.5px] text-slate-500">{sub || " "}</div>
    </div>
  );
}

function SettingsBar({ st, dropped }) {
  const { v, set, reset } = st;
  if (!v) return null;
  const f = ([k, label, w]) => (
    <label key={k} className="flex items-center gap-2 whitespace-nowrap text-[12.5px] text-slate-300">{label}
      <span className={w}><Input data-testid={`cmb3-${k}`} type="number" min="0" step="any" value={v[k]} onWheel={(e) => e.currentTarget.blur()} onChange={(e) => set(k, e.target.value)} /></span></label>);
  return (
    <div className="rounded-lg border border-amber-400/40 bg-amber-500/[0.04] px-4 py-2.5" data-testid="cmb3-settings">
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-[13px] font-semibold text-amber-200">Your size for every figure on this page</span>
        {FIELDS.slice(0, 4).map(f)}
        <label className="flex items-center gap-2 whitespace-nowrap text-[12.5px] text-slate-300">Saturday money split
          <select value={String(v.sat_split)} onChange={(e) => set("sat_split", Number(e.target.value))} data-testid="cmb3-sat_split" className="h-9 rounded-md border border-line bg-panel2 px-2 text-[13px] text-slate-100">
            <option value="1">1 · the site's backtest rule</option><option value="2">2 · about Delta's margin rule</option>
          </select></label>
        {FIELDS.slice(4).map(f)}
        <Btn tone="ghost" onClick={reset} data-testid="cmb3-reset">Reset</Btn>
      </div>
      <div className="mt-1 text-[11.5px] text-slate-500">View only, kept in this browser; nothing on the server changes and no bot is touched. Size per leg = capital × leverage ÷ money split ÷ BTC price, rounded down to 0.001 BTC (Option Picks splits over its 2 legs, the plan over its sold legs).
        Compounded = the same rule on the balance after the previous trade, but never on more than the cap, because Delta's option books cannot fill very large orders at the mark.{dropped?.op_saturday ? ` Option Picks skipped on ${dropped.op_saturday} Saturdays (the Saturday trade holds that expiry).` : ""}</div>
    </div>
  );
}

function Headline({ R }) {
  const a = R.all;
  return (
    <div className="grid grid-cols-2 gap-2 md:grid-cols-4 2xl:grid-cols-8" data-testid="cmb3-headline">
      <Tile label="Trades" value={n(a.trades, 0)} sub={`${n(a.trades / R.months, 1)} a month · ${a.wins} won · ${a.losses} lost`} />
      <Tile label="Win ratio, all three" value={pct(a.win_rate)} sub="net after all costs above zero" cls="text-teal-300" />
      <Tile label="Net, fixed size" value={signedUsd(a.net, 0)} sub={`gross ${usd0(a.gross)} · costs ${usd0(a.costs)} · ${pct(R.cap ? a.net / R.cap : null, 0)} of the capital`} cls={tone(a.net)} testid="cmb3-net" />
      <Tile label="Net, compounded" value={signedUsd(a.netC, 0)} sub={`end balance ${usd0(a.endC)} · sizing capped`} cls={tone(a.netC)} />
      <Tile label="Per month (fixed)" value={signedUsd(a.net / R.months, 0)} sub={`${pct(R.cap ? a.net / R.months / R.cap : null)} of the capital a month`} cls={tone(a.net)} />
      <Tile label="Worst trade" value={signedUsd(a.worst, 0)} sub={`${pct(R.cap && a.worst != null ? a.worst / R.cap : null)} of the capital · best ${signedUsd(a.best, 0)}`} cls="text-red-300" />
      <Tile label="Max drawdown, fixed" value={usd0(a.dd)} sub={`${pct(a.ddp)} of the peak · ${pct(R.cap ? a.dd / R.cap : null)} of the capital`} cls="text-red-300" />
      <Tile label="Max drawdown, compounded" value={usd0(a.ddC)} sub={`${pct(a.ddpC)} of the peak balance · worst trade ${signedUsd(a.worstC, 0)}`} cls="text-red-300" />
    </div>
  );
}

function ByStrategy({ R }) {
  return (
    <Card title="Strategy by strategy" sub="fixed size · the drawdown column is each strategy run alone from the same capital; the combined row is the one account" testid="cmb3-by">
      <div className="overflow-x-auto scroll-thin"><table className="desk-table">
        <thead><tr><th>Strategy</th><th className="num">Trades</th><th className="num">Won</th><th className="num">Lost</th><th className="num">Win ratio</th><th className="num">Gross</th><th className="num">Costs</th><th className="num">Net</th><th className="num">Share</th>
          <th className="num">Per trade</th><th className="num">Best</th><th className="num">Worst</th><th className="num">Max DD alone</th><th className="num">Net compounded alone</th></tr></thead>
        <tbody>
          {STRATS.map((k) => { const p = R.per[k]; return (
            <tr key={k}><td className={`whitespace-nowrap font-semibold ${SCOL[k]}`}>{k}</td><td className="num">{p.trades}</td><td className="num">{p.wins}</td><td className="num">{p.losses}</td><td className="num">{pct(p.win_rate)}</td>
              <td className={`num ${tone(p.gross)}`}>{signedUsd(p.gross, 0)}</td><td className="num">{usd0(p.costs)}</td><td className={`num font-semibold ${tone(p.net)}`}>{signedUsd(p.net, 0)}</td><td className="num">{pct(R.all.net ? p.net / R.all.net : null, 0)}</td>
              <td className={`num ${tone(p.net)}`}>{p.trades ? signedUsd(p.net / p.trades) : "—"}</td><td className="num text-teal-300">{signedUsd(p.best, 0)}</td><td className="num text-red-300">{signedUsd(p.worst, 0)}</td>
              <td className="num text-red-300">{usd0(p.dd)} <span className="text-slate-500">({pct(p.ddp)})</span></td><td className={`num ${tone(p.netC)}`}>{signedUsd(p.netC, 0)}</td></tr>); })}
          <tr className="border-t-2 border-line2 font-semibold"><td className="whitespace-nowrap">All three together</td><td className="num">{R.all.trades}</td><td className="num">{R.all.wins}</td><td className="num">{R.all.losses}</td><td className="num">{pct(R.all.win_rate)}</td>
            <td className={`num ${tone(R.all.gross)}`}>{signedUsd(R.all.gross, 0)}</td><td className="num">{usd0(R.all.costs)}</td><td className={`num ${tone(R.all.net)}`}>{signedUsd(R.all.net, 0)}</td><td className="num">100%</td>
            <td className={`num ${tone(R.all.net)}`}>{signedUsd(R.all.net / Math.max(R.all.trades, 1))}</td><td className="num text-teal-300">{signedUsd(R.all.best, 0)}</td><td className="num text-red-300">{signedUsd(R.all.worst, 0)}</td>
            <td className="num text-red-300">{usd0(R.all.dd)} <span className="text-slate-500">({pct(R.all.ddp)})</span></td><td className={`num ${tone(R.all.netC)}`}>{signedUsd(R.all.netC, 0)}</td></tr>
        </tbody>
      </table></div>
    </Card>
  );
}

function Yearly({ R }) {
  return (
    <Card title="Year by year" sub="net after costs · fixed return = net ÷ starting capital · compounded return = net ÷ the balance at the start of that year" testid="cmb3-yearly">
      <div className="overflow-x-auto scroll-thin"><table className="desk-table">
        <thead><tr><th>Year</th>{STRATS.map((k) => <th key={k} className="num">{k}</th>)}<th className="num">Combined, fixed</th><th className="num">Return</th><th className="num">Trades</th><th className="num">Win ratio</th>
          {STRATS.map((k) => <th key={k + "w"} className="num" title={`${k} win ratio`}>{k.split(" ")[0]} win %</th>)}<th className="num">Combined, compounded</th><th className="num">Balance at start</th><th className="num">Return</th><th className="num">Balance at end</th></tr></thead>
        <tbody>{R.yearly.map((y) => (
          <tr key={y.year}><td className="font-semibold">{y.year}</td>{STRATS.map((k) => <td key={k} className={`num ${tone(y.by[k].net)}`}>{signedUsd(y.by[k].net, 0)}</td>)}
            <td className={`num font-semibold ${tone(y.net)}`}>{signedUsd(y.net, 0)}</td><td className={`num ${tone(y.ret)}`}>{pct(y.ret, 0)}</td><td className="num">{y.trades}</td><td className="num">{pct(y.win_rate)}</td>
            {STRATS.map((k) => <td key={k + "w"} className="num">{y.by[k].trades ? pct(y.by[k].wins / y.by[k].trades) : "—"}</td>)}
            <td className={`num ${tone(y.netC)}`}>{signedUsd(y.netC, 0)}</td><td className="num">{usd0(y.startC)}</td><td className={`num ${tone(y.retC)}`}>{pct(y.retC, 0)}</td><td className="num">{usd0(y.endC)}</td></tr>))}
          <tr className="border-t-2 border-line2 font-semibold"><td>Total</td>{STRATS.map((k) => <td key={k} className={`num ${tone(R.per[k].net)}`}>{signedUsd(R.per[k].net, 0)}</td>)}
            <td className={`num ${tone(R.all.net)}`}>{signedUsd(R.all.net, 0)}</td><td className={`num ${tone(R.all.net)}`}>{pct(R.cap ? R.all.net / R.cap : null, 0)}</td><td className="num">{R.all.trades}</td><td className="num">{pct(R.all.win_rate)}</td>
            {STRATS.map((k) => <td key={k + "w"} className="num">{pct(R.per[k].win_rate)}</td>)}
            <td className={`num ${tone(R.all.netC)}`}>{signedUsd(R.all.netC, 0)}</td><td className="num">{usd0(R.cap)}</td><td className={`num ${tone(R.all.netC)}`}>{pct(R.cap ? R.all.netC / R.cap : null, 0)}</td><td className="num">{usd0(R.all.endC)}</td></tr>
        </tbody>
      </table></div>
    </Card>
  );
}

function Cycle({ c }) {
  return (
    <Card title="The weekly cycle: what trades when, on one account" sub={c.note} testid="cmb3-cycle">
      <div className="overflow-x-auto scroll-thin"><table className="desk-table">
        <thead><tr>{c.columns.map((h) => <th key={h}>{h}</th>)}</tr></thead>
        <tbody>{c.rows.map((row) => (
          <tr key={row[0]}>{row.map((cell, i) => (
            <td key={i} className={`align-top text-[12px] ${i === 0 ? "font-semibold text-slate-100 whitespace-nowrap" : String(cell).startsWith("SKIPPED") ? "bg-red-500/10 text-red-200" : i === 5 && cell !== "—" ? "bg-teal-500/10 text-teal-100" : "text-slate-300"}`} style={{ minWidth: i ? 170 : undefined }}>{cell}</td>))}</tr>))}</tbody>
      </table></div>
    </Card>
  );
}

function Journal({ R }) {
  const [only, setOnly] = useState("all");
  const [year, setYear] = useState("all");
  const [res, setRes] = useState("all");
  const years = R.yearly.map((y) => y.year);
  const list = useMemo(() => [...R.all.rows].reverse().filter((r) => (only === "all" || r.s === only) && (year === "all" || r.day.startsWith(year)) && (res === "all" || (res === "win" ? r.net > 0 : r.net <= 0))), [R, only, year, res]);
  const [shown, footer] = usePaged(list, 80, only + year + res);
  const pill = (on) => `rounded-sm border px-2 py-1 text-[11.5px] ${on ? "border-amber-400/60 bg-amber-500/15 text-amber-300" : "border-line text-slate-400 hover:text-slate-100"}`;
  return (
    <Card title="Journal: every trade, newest first" sub={`${list.length} of ${R.all.trades} trades · one account in time order`} pad={false} testid="cmb3-journal">
      <div className="flex flex-wrap items-center gap-1.5 border-b border-line px-3 py-2">
        {[["all", "All"], ...STRATS.map((k) => [k, k])].map(([k, l]) => <button key={k} type="button" className={pill(only === k)} onClick={() => setOnly(k)}>{l}</button>)}
        <span className="mx-1 text-slate-600">|</span>
        {["all", ...years].map((y) => <button key={y} type="button" className={pill(year === y)} onClick={() => setYear(y)}>{y}</button>)}
        <span className="mx-1 text-slate-600">|</span>
        {[["all", "Wins + losses"], ["win", "Wins"], ["loss", "Losses"]].map(([k, l]) => <button key={k} type="button" className={pill(res === k)} onClick={() => setRes(k)}>{l}</button>)}
      </div>
      <div className="overflow-x-auto scroll-thin"><table className="desk-table">
        <thead><tr><th>Entry (IST)</th><th>Exit (IST)</th><th>Day</th><th>Strategy</th><th>Trade</th><th className="num">BTC at entry</th><th className="num">Size / leg</th><th className="num">Credit</th>
          <th className="num">Gross</th><th className="num">Costs</th><th className="num">Net</th><th className="num">Balance (fixed)</th><th className="num">Drawdown</th><th className="num">Size compounded</th><th className="num">Net compounded</th><th className="num">Balance (compounded)</th></tr></thead>
        <tbody>{shown.map((r) => (
          <tr key={r.entry + r.s} className={r.net <= 0 ? "bg-red-500/[0.06]" : ""}>
            <td className="whitespace-nowrap font-mono">{r.entry}</td><td className="whitespace-nowrap font-mono text-slate-400">{r.exit_ist.slice(5)}</td><td className="text-slate-400">{r.wd}</td><td className={`whitespace-nowrap ${SCOL[r.s]}`}>{r.s}</td>
            <td className="min-w-[320px] text-[11.5px] text-slate-300">{r.detail}</td><td className="num">{n(r.price, 0)}</td><td className="num">{r.q.toFixed(3)}</td><td className="num">{usd2(r.credit * r.q)}</td>
            <td className={`num ${tone(r.gross)}`}>{signedUsd(r.gross)}</td><td className="num">{usd2(r.costs)}</td><td className={`num font-semibold ${tone(r.net)}`}>{signedUsd(r.net)}</td><td className="num">{usd0(r.bal)}</td>
            <td className="num text-red-300">{r.dd > 0 ? usd0(-r.dd) : "—"}</td><td className="num">{r.qc.toFixed(3)}</td><td className={`num ${tone(r.netC)}`}>{signedUsd(r.netC)}</td><td className="num">{usd0(r.balC)}</td></tr>))}</tbody>
      </table></div>
      {footer}
    </Card>
  );
}

function Suggestions({ R, d }) {
  const a = R.all, p = R.per;
  const sat = p["Saturday Fly"], mtp = p["Market Plan"], op = p["Option Picks"];
  const reds = a.rows.filter((r) => r.s === "Market Plan" && r.sign === "red");
  const redLoss = reds.filter((r) => r.net < 0).length, mtpLoss = a.rows.filter((r) => r.s === "Market Plan" && r.net < 0).length;
  const w0 = R.worst[0];
  const ovl = a.rows.filter((r) => r.ovl);                     // Option Picks days with the plan's trade still open (held to 17:30)
  const items = [
    `Together: ${signedUsd(a.net, 0)} net at fixed size on ${usd0(R.cap)} (${pct(R.cap ? a.net / R.cap : null, 0)} over ${n(R.months, 0)} months, about ${signedUsd(a.net / R.months, 0)} a month); ${signedUsd(a.netC, 0)} compounded with the sizing cap. ${a.wins} of ${a.trades} trades won (${pct(a.win_rate)}).`,
    `Who earns what: Option Picks ${signedUsd(op.net, 0)} on ${op.trades} trades (${pct(op.win_rate)} wins), Market Plan ${signedUsd(mtp.net, 0)} on ${mtp.trades} (${pct(mtp.win_rate)}), Saturday Fly ${signedUsd(sat.net, 0)} on ${sat.trades} (${pct(sat.win_rate)}).`,
    w0 ? `Risk: the worst single trade was ${signedUsd(w0.net, 0)} (${w0.s}, ${w0.day}), ${pct(R.cap ? -w0.net / R.cap : null)} of the capital; max drawdown ${usd0(a.dd)} (${pct(a.ddp)} of the peak). The eight worst days: ${R.worst.map((r) => `${r.day} ${r.s.replace("Market Plan", "plan").replace("Option Picks", "picks").replace("Saturday Fly", "Saturday")} ${signedUsd(r.net, 0)}`).join("; ")}.` : "",
    ovl.length ? `One thing to plan for: a Market Plan trade that misses its target is held to 17:30, so on ${ovl.length} days of the backtest it was still open when Option Picks entered at 17:10. This page counts both at full size; one account may not have the margin for both. Option Picks made ${signedUsd(ovl.reduce((x, r) => x + r.net, 0), 0)} on those ${ovl.length} days, so skipping it then would change the total from ${signedUsd(a.net, 0)} to ${signedUsd(a.net - ovl.reduce((x, r) => x + r.net, 0), 0)}. On every other day only one trade is open at a time.` : "",
    reds.length ? `The plan's red premium sign still matters: ${redLoss} of its ${mtpLoss} losing days were red-sign days (red days net ${signedUsd(reds.reduce((x, r) => x + r.net, 0), 0)} in total). Half size on red-sign days is the cleanest risk cut if one big loss is what you cannot afford.` : "",
    `Saturday Fly is the biggest earner and the biggest single risk here (worst day ${signedUsd(sat.worst, 0)}, ${pct(R.cap && sat.worst != null ? -sat.worst / R.cap : null)} of the capital), because the site's backtest rule sizes it on capital × leverage ÷ BTC index with no margin for the second sold leg. Set the Saturday money split to 2 to see it at about Delta's margin size (about half the profit and half the worst day). It is already cut to half size in the weeks BTC's 30-day volatility is above 55.2%. Decide its size by the worst day you can afford, not by the profit.`,
    "Leverage is the main risk dial: at half the leverage every strategy's worst day and drawdown roughly halve and so does the net. Compound only once a few months of paper results match the backtest, and keep the compounding cap at what you believe Delta's books can fill.",
    "Suggested running order: keep the three as they are on one account, full balance per trade; never size on more than the balance less the worst backtest day; keep Option Picks off on Saturday; review the plan's red-sign days monthly.",
  ].filter(Boolean);
  return (
    <Card title="What the numbers say, and suggestions" sub="written from the figures at the size set above; they change with the settings" testid="cmb3-notes">
      <ol className="list-decimal space-y-1.5 pl-5 text-[12.5px] text-slate-300">{items.map((t, i) => <li key={i}>{t}</li>)}</ol>
    </Card>
  );
}

export default function CombinedPlan() {
  const { data: d, error } = useFetch("/combined", 0, { topic: null });
  const st = useSettings(d?.defaults || null);
  const R = useMemo(() => (d?.rows?.length && st.v ? combine(d.rows, st.v) : null), [d, st.v]);
  if (error && !d) return <Empty>Could not load this page: {error}</Empty>;
  if (!d) return <Empty>Loading…</Empty>;
  if (!d.rows?.length) return <Empty>{d.error ? `The combined journal is not on this server: ${d.error}` : "No trades to show yet."}</Empty>;
  const sub = `Option Picks (17:10, no Saturday) + Market Plan (its slot each day) + Saturday Fly (Friday 21:30 → Saturday 17:30) · one account · ${dmy(d.from)} → ${dmy(d.to)} · backtest on Delta Exchange India history, paper only`;
  return (
    <div className="space-y-3" data-testid="combined-plan">
      <PageHead title={d.name} sub={sub} />
      <SettingsBar st={st} dropped={d.dropped} />
      {!R ? <Empty>Loading…</Empty> : (<>
        <Headline R={R} />
        <div className="grid gap-3 xl:grid-cols-2">
          <Card title="Balance after each trade, fixed size" sub={`from ${usd0(R.cap)} · the same size every trade`} testid="cmb3-chart">
            <LineChart series={[{ name: "Balance $", color: VIZ.s1, points: R.all.rows.map((r) => ({ t: r.day, v: Math.round(r.bal) })) }]} xFmt={(v) => v} yFmt={(v) => n(v, 0)} unit=" $" height={170} testid="cmb3-curve" />
          </Card>
          <Card title="Balance after each trade, compounded" sub={`from ${usd0(R.cap)} · sized on the balance, at most ${usd0(Number(st.v.comp_cap))}`} testid="cmb3-chart-c">
            <LineChart series={[{ name: "Balance $", color: VIZ.s2, points: R.all.rows.map((r) => ({ t: r.day, v: Math.round(r.balC) })) }]} xFmt={(v) => v} yFmt={(v) => n(v, 0)} unit=" $" height={170} testid="cmb3-curve-c" />
          </Card>
        </div>
        <ByStrategy R={R} />
        <Yearly R={R} />
        <Suggestions R={R} d={d} />
        <Cycle c={d.cycle} />
        <Journal R={R} />
      </>)}
      <RuleCard items={d.rules} testid="cmb3-rule" />
      <Note tone="slate">Sources: each strategy's own history on this site (Option Picks to {dmy(d.to)}, the Market Plan replayed with the bot's code, Saturday Fly's backtest). The earlier two-strategy page (Option Picks + Saturday at real traded prices, $10,000 × 25x) is still at <Link to="/combined-10k" className="text-amber-300 underline">Combined $10,000 25x</Link>.</Note>
    </div>
  );
}
