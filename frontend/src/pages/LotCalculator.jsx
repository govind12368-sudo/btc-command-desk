import React, { useEffect, useMemo, useRef, useState } from "react";
import { Area, ComposedChart, ReferenceArea, ReferenceDot, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useFetch } from "@/hooks/useFetch";
import { api, errText } from "@/lib/api";
import { Card, PageHead, Note, Empty, Expand } from "@/components/desk/ui";
import { Field, Input, Select, Btn } from "@/components/desk/forms";
import { n, signedUsd } from "@/lib/fmt";
import { PremiumSign } from "@/components/desk/PremiumSign";
import { Link, useSearchParams } from "react-router-dom";
import { isRetired } from "@/lib/retired";
import { ONE } from "@/lib/names";
import ClosingCalc from "@/components/desk/ClosingCalc";

// Lot Calculator (admin only), rebuilt 4 Dec 2026 from the owner's workbook sheet "Lot calculator".
// The owner changes capital, capital to keep free, leverage and the premium of each leg; BTC price, strikes and premiums are filled
// live from Delta's public API. The server does the arithmetic (backend/lotcalc.py, tested against the workbook to the cent).
// It only calculates: nothing on this page places an order.
const usd = (v, d = 2) => (v == null ? "—" : `${v < 0 ? "−" : ""}$${n(Math.abs(v), d)}`);
const pct = (v, d = 1) => (v == null ? "—" : `${v < 0 ? "−" : ""}${Math.abs(v * 100).toFixed(d)}%`);
const tone = (v) => (v > 0 ? "text-teal-300" : v < 0 ? "text-red-300" : "text-slate-200");
const num = (v) => (v === "" || v == null || Number.isNaN(Number(v)) ? null : Number(v));
const r2 = (v) => (v == null ? "" : String(Math.round(v * 100) / 100));
const PLAN_ON = !isRetired("/market-plan");   // the Market Plan tab follows the menu: off the site since 23 Dec 2026 (owner); the One Trade Plan tab holds its strangles
const KEEP_PCT = 0.10;                       // the workbook's default: keep 10% of the capital free
const POLL_MS = 20000;                       // live prices from Delta while the page is open and in front
const STORE = "lotcalc.v2";
const BLANK = { capital: "4000", keep_free: "", leverage: "25", price: "", put: "", call: "", put_wing: "", call_wing: "" };
const LEGS = { picks: [["put", "ATM put (sell)"], ["call", "ATM call (sell)"]], saturday: [["put", "ATM put (sell)"], ["call", "ATM call (sell)"], ["call_wing", "Call wing +5% (buy)"], ["put_wing", "Put wing −5% (buy)"]], mtplan: [], solo: [] };   // the Market Plan and Solo Plan tabs have their own forms (MtPlanCalc, SoloCalc)
const TABLE = { cheap: "100", medium: "100", high: "100" };   // Option Picks: share of the lots by premium level; 100% every day is the rule
const TEAL = "#5eead4", RED = "#fca5a5", AMBER = "#fbbf24", GRID = "#273042", INK = "#94a3b8";

const load = () => { try { return JSON.parse(window.localStorage.getItem(STORE) || "{}"); } catch { return {}; } };
const save = (v) => { try { window.localStorage.setItem(STORE, JSON.stringify(v)); } catch { /* private mode: nothing to remember */ } };

/** Money / price box. Scrolling the page with the wheel must never change a typed number. */
const NumIn = (p) => <Input type="number" min="0" step="any" inputMode="decimal" onWheel={(e) => e.currentTarget.blur()} {...p} />;

const untilEntry = (h, label) => {
  if (h == null) return null;
  if (h <= 0) return `entry time ${label} has passed`;
  const m = Math.round(h * 60);
  return `entry ${label} in ${m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m} min`}`;
};

function Seg({ value, onChange, options, testid }) {
  return (
    <div className="inline-flex overflow-hidden rounded-sm border border-line" data-testid={testid}>
      {options.map(([k, label]) => (
        <button key={k} type="button" onClick={() => onChange(k)} data-testid={`${testid}-${k}`} aria-pressed={value === k}
          className={`px-3 py-1.5 text-[13px] font-semibold transition-colors ${value === k ? "bg-amber-500 text-[#080a0d]" : "bg-panel2 text-slate-300 hover:bg-raised"}`}>{label}</button>
      ))}
    </div>
  );
}

function Tile({ label, value, sub, cls = "text-slate-50", testid }) {
  return (
    <div className="min-w-0 rounded-lg border border-line bg-panel2/60 px-3 py-2" data-testid={testid}>
      <div className="truncate text-[12px] text-slate-400">{label}</div>
      <div className={`truncate font-mono text-[17px] font-bold leading-snug ${cls}`}>{value}</div>
      <div className="truncate text-[12px] text-slate-500">{sub || " "}</div>
    </div>
  );
}

/** Hover card of the chart: where BTC ends, how far that is, and what the trade makes or loses there. */
function Tip({ active, payload, res }) {
  const p = active && payload?.[0]?.payload;
  if (!p) return null;
  const vsNow = res.price ? p.btc / res.price - 1 : null;
  const row = (k, v, cls = "text-slate-100") => <div className="flex justify-between gap-6"><span className="text-slate-400">{k}</span><span className={`font-mono ${cls}`}>{v}</span></div>;
  return (
    <div className="min-w-[230px] rounded-md border border-line2 bg-[#0d1118]/95 px-3 py-2 text-[13px] shadow-xl" data-testid="calc-tip">
      <div className="mb-1 flex items-baseline justify-between gap-4">
        <span className="font-mono text-[14px] font-bold text-slate-50">BTC ${n(p.btc, 0)}</span>
        <span className={`font-mono text-[14px] font-bold ${tone(p.pnl)}`}>{signedUsd(p.pnl)}</span>
      </div>
      {row("Result, % of capital", `${p.pct > 0 ? "+" : ""}${pct(p.pct, 2)}`, tone(p.pnl))}
      {row("Move from the strike", `${p.move > 0 ? "+" : ""}${pct(p.move, 2)}`)}
      {vsNow != null && row("Move from BTC now", `${vsNow > 0 ? "+" : ""}${pct(vsNow, 2)}`)}
      {p.put != null && row("Put leg", signedUsd(p.put), tone(p.put))}
      {p.call != null && row("Call leg", signedUsd(p.call), tone(p.call))}
      {p.cost != null && row("Cost to close, per BTC", usd(p.cost, 0))}
      <div className={`mt-1 border-t border-line pt-1 text-[12px] ${p.sl ? "text-red-300" : p.pnl > 0 ? "text-teal-300" : "text-slate-300"}`}>{p.what}</div>
    </div>
  );
}

function Payoff({ res }) {
  const d = res.curve;
  const { lo, hi, off, slL, slR } = useMemo(() => {
    const ys = d.map((p) => p.pnl); const mx = Math.max(...ys, 0), mn = Math.min(...ys, 0);
    let a = 0; while (a < d.length && d[a].sl) a += 1;
    let b = d.length - 1; while (b >= 0 && d[b].sl) b -= 1;
    return { lo: d[0].btc, hi: d[d.length - 1].btc, off: mx - mn > 0 ? mx / (mx - mn) : 0.5, slL: a > 0 ? d[a - 1].btc : null, slR: b < d.length - 1 ? d[b + 1].btc : null };
  }, [d]);
  const inside = (x) => x != null && x > lo && x < hi;
  const lab = (value, fill, position = "top") => ({ value, fill, fontSize: 10.5, position });
  const k = res.strike, w = (hi - k) / 3;
  const ticks = [-3, -2, -1, 0, 1, 2, 3].map((j) => Math.round(k + j * w));
  const key = (color, text, dash) => (
    <span className="inline-flex items-center gap-1.5"><svg width="16" height="8" aria-hidden="true"><line x1="0" y1="4" x2="16" y2="4" stroke={color} strokeWidth="2" strokeDasharray={dash} /></svg>{text}</span>);
  return (
    <>
    <div className="h-[280px] w-full" data-testid="calc-chart">
      <ResponsiveContainer>
        <ComposedChart data={d} margin={{ top: 18, right: 14, bottom: 2, left: 0 }}>
          <defs>
            <linearGradient id="pnlFill" x1="0" y1="0" x2="0" y2="1">
              <stop offset={0} stopColor={TEAL} stopOpacity={0.32} /><stop offset={off} stopColor={TEAL} stopOpacity={0.04} />
              <stop offset={off} stopColor={RED} stopOpacity={0.04} /><stop offset={1} stopColor={RED} stopOpacity={0.32} />
            </linearGradient>
            <linearGradient id="pnlLine" x1="0" y1="0" x2="0" y2="1">
              <stop offset={off} stopColor={TEAL} /><stop offset={off} stopColor={RED} />
            </linearGradient>
          </defs>
          <XAxis dataKey="btc" type="number" domain={[lo, hi]} ticks={ticks} tickFormatter={(v) => n(v, 0)} tick={{ fill: INK, fontSize: 10.5 }} stroke={GRID} tickLine={false} />
          <YAxis width={58} tickFormatter={(v) => `${v < 0 ? "−" : ""}$${n(Math.abs(v), 0)}`} tick={{ fill: INK, fontSize: 10.5 }} stroke={GRID} tickLine={false} />
          {slL != null && <ReferenceArea x1={lo} x2={slL} fill={RED} fillOpacity={0.07} stroke="none" />}
          {slR != null && <ReferenceArea x1={slR} x2={hi} fill={RED} fillOpacity={0.07} stroke="none" />}
          <ReferenceLine y={0} stroke={INK} strokeOpacity={0.6} />
          {res.breakeven?.filter(inside).map((x) => <ReferenceLine key={x} x={x} stroke={TEAL} strokeOpacity={0.55} strokeDasharray="2 4" />)}
          <ReferenceLine x={res.strike} stroke={INK} strokeDasharray="4 4" label={lab("Strike", INK)} />
          {inside(res.price) && <ReferenceLine x={res.price} stroke={AMBER} label={lab("BTC now", AMBER, res.price > k ? "insideBottomLeft" : "insideBottomRight")} />}
          <Tooltip content={<Tip res={res} />} cursor={{ stroke: "#e2e8f0", strokeOpacity: 0.5, strokeDasharray: "3 3" }} isAnimationActive={false} offset={18} />
          <Area type="linear" dataKey="pnl" stroke="url(#pnlLine)" strokeWidth={2} fill="url(#pnlFill)" baseValue={0} dot={false} activeDot={{ r: 4, stroke: "#0d1118", strokeWidth: 2, fill: "#e2e8f0" }} isAnimationActive={false} />
          {inside(res.price) && res.now && <ReferenceDot x={res.price} y={res.now.pnl} r={4.5} fill={AMBER} stroke="#0d1118" strokeWidth={2} />}
        </ComposedChart>
      </ResponsiveContainer>
    </div>
    <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 pl-[58px] text-[12px] text-slate-400" data-testid="calc-chart-key">
      <span>BTC price at expiry →</span>{key(INK, "Strike", "4 3")}{key(AMBER, "BTC now")}{key(TEAL, "No loss between", "2 3")}
      {(slL != null || slR != null) && <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-4 rounded-[2px] bg-red-300/20" />SL closes the trade</span>}
    </div>
    {res.now && (
      <div className="mt-2 flex flex-wrap items-baseline gap-x-2 gap-y-0.5 rounded-sm border border-line bg-panel2/50 px-2.5 py-1.5 text-[13px]" data-testid="calc-now">
        <span className="inline-block h-2 w-2 rounded-full bg-amber-400" /><span className="text-slate-400">If BTC ends where it is now (${n(res.price, 0)}):</span>
        <span className={`font-mono font-bold ${tone(res.now.pnl)}`}>{signedUsd(res.now.pnl)}</span>
        <span className={`font-mono ${tone(res.now.pnl)}`}>{res.now.pct > 0 ? "+" : ""}{pct(res.now.pct, 2)} of the capital</span>
        <span className="text-slate-500">· {res.now.what}</span>
      </div>)}
    </>
  );
}

/** Predicted premiums over time and BTC price (Black-Scholes at the marks' implied volatility), with a time slider, hover ticket, Greeks,
 *  the 2x stop and the 50% target lines. `req` is the body for /lot-calculator/predict; it changes when the legs or prices change. */
function TimeChart({ req, title = "Predicted premiums and result over time" }) {
  const [d, setD] = useState(null);
  const [err, setErr] = useState(null);
  const [ti, setTi] = useState(0);
  const key = JSON.stringify(req || {});
  const seq = useRef(0);
  useEffect(() => {
    if (!req) return undefined;
    const id = ++seq.current;
    const t = setTimeout(async () => {
      try { const r = (await api.post("/lot-calculator/predict", req)).data; if (id === seq.current) { setD(r); setErr(null); setTi((x) => Math.min(x, (r.rows?.length || 1) - 1)); } }
      catch (e) { if (id === seq.current) setErr(errText(e)); }
    }, 250);
    return () => clearTimeout(t);
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!req) return null;
  if (err) return <Card title={title}><Note tone="amber">Could not predict: {err}</Note></Card>;
  if (!d?.ok) return <Card title={title}><Empty>{d?.note || "Calculating…"}</Empty></Card>;
  const row = d.rows[Math.min(ti, d.rows.length - 1)];
  const pts = row.points; const lo = pts[0].btc, hi = pts[pts.length - 1].btc;
  const ys = pts.map((p) => p.pnl); const mx = Math.max(...ys, 0), mn = Math.min(...ys, 0); const off = mx - mn > 0 ? mx / (mx - mn) : 0.5;
  const inside = (x) => x != null && x > lo && x < hi;
  const lab = (value, fill, position = "top") => ({ value, fill, fontSize: 10.5, position });
  const nowRow = d.rows[0];
  const atNow = (r) => r.points.reduce((a, p) => (Math.abs(p.btc - d.price) < Math.abs(a.btc - d.price) ? p : a), r.points[0]);
  const Tip2 = ({ active, payload }) => {
    const p = active && payload?.[0]?.payload; if (!p) return null;
    const rowc = (k, v, cls = "text-slate-100") => <div className="flex justify-between gap-6"><span className="text-slate-400">{k}</span><span className={`font-mono ${cls}`}>{v}</span></div>;
    return (
      <div className="min-w-[250px] rounded-md border border-line2 bg-[#0d1118]/95 px-3 py-2 text-[13px] shadow-xl">
        <div className="mb-1 flex items-baseline justify-between gap-4"><span className="font-mono text-[14px] font-bold text-slate-50">BTC ${n(p.btc, 0)} · {row.label_ist}</span><span className={`font-mono text-[14px] font-bold ${tone(p.pnl)}`}>{signedUsd(p.pnl)}</span></div>
        {p.pct != null && rowc("Result, % of capital", `${p.pct > 0 ? "+" : ""}${pct(p.pct, 2)}`, tone(p.pnl))}
        {rowc("Move from BTC now", `${p.move > 0 ? "+" : ""}${pct(p.move, 2)}`)}
        {d.legs.map((l, i) => rowc(`${l.side} ${l.type} ${n(l.strike, 0)} premium`, usd(p.legs[i]), l.side === "SELL" ? (p.legs[i] > d.legs[i].value_now ? "text-red-300" : "text-teal-300") : "text-slate-100"))}
        {rowc("Cost to close, per BTC", usd(p.cost))}
        {p.stop_hit && <div className="mt-1 font-semibold text-red-300">2x stop would be hit here</div>}
        {p.target_hit && <div className="mt-1 font-semibold text-teal-300">{d.lines.credit ? `${Math.round((1 - d.lines.target_cost / d.lines.credit) * 100)}% ` : ""}target reached here</div>}
      </div>);
  };
  const g = d.greeks;
  return (
    <Card title={title} sub={`${d.hours_left.toFixed(1)} h to the exit at ${d.exit_ist} IST · drag the slider to move the time`}>
      <div className="mb-2 flex flex-wrap items-center gap-3 text-[13px]" data-testid="time-slider">
        <span className="text-slate-400">Time:</span>
        <input type="range" min={0} max={d.rows.length - 1} step={1} value={ti} onChange={(e) => setTi(Number(e.target.value))} className="w-56 accent-amber-400" aria-label="Time" />
        <span className="font-mono font-semibold text-amber-300">{row.label_ist} IST</span>
        <span className="text-slate-500">{row.hours_left > 0 ? `${row.hours_left.toFixed(1)} h left` : "at the exit"}</span>
        <span className="ml-auto text-slate-500">premiums at this time, by BTC price:</span>
        {d.legs.map((l, i) => { const p = atNow(row); return <span key={i} className="font-mono text-slate-200">{l.type} {n(l.strike, 0)} {usd(p.legs[i])}</span>; })}
      </div>
      <div className="h-[280px] w-full" data-testid="time-chart">
        <ResponsiveContainer>
          <ComposedChart data={pts} margin={{ top: 18, right: 14, bottom: 2, left: 0 }}>
            <defs>
              <linearGradient id="tFill" x1="0" y1="0" x2="0" y2="1"><stop offset={0} stopColor={TEAL} stopOpacity={0.3} /><stop offset={off} stopColor={TEAL} stopOpacity={0.04} /><stop offset={off} stopColor={RED} stopOpacity={0.04} /><stop offset={1} stopColor={RED} stopOpacity={0.3} /></linearGradient>
              <linearGradient id="tLine" x1="0" y1="0" x2="0" y2="1"><stop offset={off} stopColor={TEAL} /><stop offset={off} stopColor={RED} /></linearGradient>
            </defs>
            <XAxis dataKey="btc" type="number" domain={[lo, hi]} tickFormatter={(v) => n(v, 0)} tick={{ fill: INK, fontSize: 10.5 }} stroke={GRID} tickLine={false} />
            <YAxis width={58} tickFormatter={(v) => `${v < 0 ? "−" : ""}$${n(Math.abs(v), 0)}`} tick={{ fill: INK, fontSize: 10.5 }} stroke={GRID} tickLine={false} />
            {row.stop_down != null && <ReferenceArea x1={lo} x2={row.stop_down} fill={RED} fillOpacity={0.08} stroke="none" />}
            {row.stop_up != null && <ReferenceArea x1={row.stop_up} x2={hi} fill={RED} fillOpacity={0.08} stroke="none" />}
            {row.target_lo != null && <ReferenceArea x1={row.target_lo} x2={row.target_hi} fill={TEAL} fillOpacity={0.1} stroke="none" />}
            <ReferenceLine y={0} stroke={INK} strokeOpacity={0.6} />
            {d.legs.map((l) => inside(l.strike) && <ReferenceLine key={l.strike} x={l.strike} stroke={INK} strokeDasharray="4 4" label={lab(`${l.type} ${n(l.strike, 0)}`, INK)} />)}
            {inside(d.price) && <ReferenceLine x={d.price} stroke={AMBER} label={lab("BTC now", AMBER, "insideBottomRight")} />}
            {row.stop_down != null && <ReferenceLine x={row.stop_down} stroke={RED} strokeDasharray="2 3" label={lab("2x stop", RED, "insideTopLeft")} />}
            {row.stop_up != null && <ReferenceLine x={row.stop_up} stroke={RED} strokeDasharray="2 3" label={lab("2x stop", RED, "insideTopRight")} />}
            <Tooltip content={<Tip2 />} cursor={{ stroke: "#e2e8f0", strokeOpacity: 0.5, strokeDasharray: "3 3" }} isAnimationActive={false} offset={18} />
            {ti !== 0 && <Area type="linear" data={nowRow.points} dataKey="pnl" stroke={INK} strokeOpacity={0.5} strokeDasharray="3 3" fill="none" dot={false} isAnimationActive={false} />}
            <Area type="linear" dataKey="pnl" stroke="url(#tLine)" strokeWidth={2} fill="url(#tFill)" baseValue={0} dot={false} activeDot={{ r: 4, stroke: "#0d1118", strokeWidth: 2, fill: "#e2e8f0" }} isAnimationActive={false} />
            {inside(d.price) && <ReferenceDot x={d.price} y={atNow(nowRow).pnl} r={4.5} fill={AMBER} stroke="#0d1118" strokeWidth={2} />}
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 pl-[58px] text-[12px] text-slate-400">
        <span>BTC price →</span><span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-amber-400" />now (live marks)</span>
        {ti !== 0 && <span className="inline-flex items-center gap-1.5"><svg width="16" height="8"><line x1="0" y1="4" x2="16" y2="4" stroke={INK} strokeWidth="2" strokeDasharray="3 3" /></svg>curve now, for comparison</span>}
        {d.lines.stop_cost != null && <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-4 rounded-[2px] bg-red-300/25" />2x stop: all legs cost ${n(d.lines.stop_cost, 0)} per BTC</span>}
        {d.legs.some((l) => l.stop_price != null) && <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-4 rounded-[2px] bg-red-300/25" />2x stop per leg: {d.legs.filter((l) => l.stop_price != null).map((l) => `${l.type} $${n(l.stop_price, 0)}`).join(" · ")}</span>}
        {d.lines.target_cost != null && <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-4 rounded-[2px] bg-teal-300/25" />{d.lines.credit ? `${Math.round((1 - d.lines.target_cost / d.lines.credit) * 100)}% ` : ""}target: the sold legs cost ${n(d.lines.target_cost, 1)} per BTC</span>}
      </div>
      <div className="mt-3 overflow-x-auto scroll-thin"><table className="desk-table" data-testid="greeks">
        <thead><tr><th>Leg</th><th className="num" title="Volatility implied by Delta's mark now">Implied vol</th><th className="num">Value now</th><th className="num">Of which time value</th><th className="num" title="Change in the premium per $1 move in BTC">Delta</th><th className="num" title="Change in delta per $1 move">Gamma</th><th className="num" title="Premium lost per day by time decay (per 1 BTC)">Theta / day</th><th className="num" title="Premium change per 1 point of volatility">Vega</th><th className="num">2x stop at</th><th className="num">Target at</th></tr></thead>
        <tbody>
          {d.legs.map((l, i) => (
            <tr key={i}><td className="whitespace-nowrap font-semibold"><span className={l.side === "SELL" ? "text-amber-300" : "text-sky-300"}>{l.side}</span> {l.type} {n(l.strike, 0)}</td><td className="num">{l.iv}%{l.vol_src !== "marks" && <span className="text-slate-500" title="no mark: default volatility">*</span>}</td>
              <td className="num">{usd(l.value_now)}</td><td className="num">{usd(l.value_now - l.intrinsic)}</td><td className="num">{l.delta.toFixed(3)}</td><td className="num">{l.gamma.toExponential(2)}</td><td className="num text-slate-300">{usd(l.theta_day)}</td><td className="num">{usd(l.vega)}</td>
              <td className="num text-red-300">{l.stop_price == null ? "—" : usd(l.stop_price)}</td><td className="num text-teal-300">{l.target_price == null ? "—" : usd(l.target_price)}</td></tr>))}
          <tr className="border-t-2 border-line2 font-semibold"><td>Whole position ({d.qty.toFixed(3)} BTC / leg)</td><td /><td /><td /><td className={`num ${tone(g.delta)}`}>{g.delta.toFixed(3)} BTC</td><td className="num">{g.gamma.toExponential(2)}</td><td className={`num ${tone(g.theta)}`}>{signedUsd(g.theta)} / day</td><td className={`num ${tone(-g.vega)}`}>{signedUsd(g.vega)} / vol pt</td><td /><td /></tr>
        </tbody></table></div>
      <p className="mt-2 text-[12px] leading-snug text-slate-500">Read the position row as: delta {g.delta.toFixed(2)} BTC means a $1,000 rise in BTC changes the result by about {signedUsd(g.delta * 1000)}; theta {signedUsd(g.theta)} is what time decay adds per day if nothing else moves; vega {signedUsd(g.vega)} is the change if volatility rises 1 point. {d.note}</p>
    </Card>
  );
}

function LegsTable({ res }) {
  const sat = res.strategy !== "picks";
  return (
    <div className="overflow-x-auto scroll-thin"><table className="desk-table" data-testid="calc-legs">
      <thead><tr><th>Leg</th><th className="num">Strike</th><th className="num" title="Per 1 BTC">Premium</th><th className="num">Lots</th><th className="num" title="Margin Delta blocks for a sold leg; the full premium for a bought leg">Capital used</th>
        <th className="num" title="Received for a sold leg, paid for a bought leg">Premium $</th><th className="num" title="Open + close, with GST">Fees</th>{!sat && <th className="num">SL price</th>}{!sat && <th className="num">Loss if SL</th>}
        <th className="num" title="Target price is $0: the leg is held to expiry">{sat ? "At target ($0)" : "Profit at target ($0)"}</th></tr></thead>
      <tbody>
        {res.legs.map((l) => (
          <tr key={l.key}>
            <td className="whitespace-nowrap font-semibold"><span className={l.side === "SELL" ? "text-amber-300" : "text-sky-300"}>{l.side === "SELL" ? "Sell" : "Buy"}</span> {l.label.replace(/^(Sell|Buy) /, "")}</td>
            <td className="num">{n(l.strike, 0)}</td><td className="num">{usd(l.premium)}</td><td className="num font-semibold">{n(l.lots, 0)}</td><td className="num">{usd(l.capital)}</td>
            <td className={`num ${tone(l.cash)}`}>{signedUsd(l.cash)}</td><td className="num">{usd(l.fees)}</td>
            {!sat && <td className="num">{usd(l.sl_price)}</td>}{!sat && <td className="num text-red-300">{signedUsd(l.sl_loss)}</td>}
            <td className={`num font-semibold ${tone(l.target_profit)}`}>{signedUsd(l.target_profit)}</td>
          </tr>))}
        <tr className="border-t-2 border-line2 font-semibold">
          <td>{res.strategy === "mtplan" || res.strategy === "solo" ? "All legs" : sat ? "All four legs" : "Both legs"}</td><td /><td className="num">{usd(res.credit_per_btc)}</td><td /><td className="num">{usd(res.capital_used)}</td>
          <td className={`num ${tone(res.credit)}`}>{signedUsd(res.credit)}</td><td className="num">{usd(res.fees)}</td>
          {!sat && <td />}{!sat && <td className="num text-red-300">{signedUsd(res.worst)}</td>}
          <td className={`num ${tone(res.best)}`}>{signedUsd(res.best)}</td>
        </tr>
      </tbody>
    </table></div>
  );
}

function Scenarios({ res }) {
  return (
    <div className="overflow-x-auto scroll-thin"><table className="desk-table" data-testid="calc-scenarios">
      <thead><tr><th>What happens</th><th className="hidden sm:table-cell">How</th><th className="num">Profit / loss</th><th className="num">% of capital</th></tr></thead>
      <tbody>{res.scenarios.map((s) => (
        <tr key={s.key}><td className="font-semibold sm:whitespace-nowrap">{s.label}<div className="text-[12px] font-normal leading-snug text-slate-500 sm:hidden">{s.note}</div></td><td className="hidden text-[13px] text-slate-400 sm:table-cell">{s.note}</td>
          <td className={`num font-semibold ${tone(s.pnl)}`} data-testid={`calc-sc-${s.key}`}>{signedUsd(s.pnl)}</td><td className={`num ${tone(s.pnl)}`}>{s.pnl > 0 ? "+" : ""}{pct(s.pct)}</td></tr>))}
        <tr><td className="font-semibold sm:whitespace-nowrap">No loss at expiry between</td><td className="hidden text-[13px] text-slate-400 sm:table-cell">Strike − premium received and strike + premium received, before fees</td>
          <td className="num" colSpan={2}>{res.breakeven.length > 1 ? `$${n(res.breakeven[0], 0)} – $${n(res.breakeven[1], 0)}` : `above $${n(res.breakeven[0], 0)}`}</td></tr>
      </tbody>
    </table></div>
  );
}

const MT_SLOTS = [["up", "Up market"], ["range", "Range market"], ["down", "Down market"]];
const MT_HELP = { up: "10:30 IST: sell the BTC put nearest 2% below, today's expiry; buy it back when it costs 20% of the credit (80% kept), otherwise do nothing: it settles at 17:30 IST.",
  range: "12:30 IST (Mon–Fri): sell the BTC put nearest 1% below, today's expiry; buy it back when it costs 20% of the credit (80% kept), otherwise do nothing: it settles at 17:30 IST.",
  down: "23:30 IST the evening before: sell the put 4% below and the call 4% above (half the money on each); buy both back when together they cost 20% of the credit (80% kept), otherwise do nothing: it settles at 17:30 IST." };

/** The plan's open paper trade: live prices, result now, and the predicted result at the 17:30 settlement for each BTC price (a trade from before 22 Dec 2026: at its 16:45 buy-back). */
function MtOpenTrade() {
  const { data: t, error, reload } = useFetch("/mtplan/open", 20000, { topic: null });
  if (error && !t) return <Card><Empty>Could not load the open trade: {error}</Empty></Card>;
  if (!t) return <Card><Empty>Loading…</Empty></Card>;
  if (!t.active) {
    const l = t.last;
    return (
      <Card title="My open trade" testid="mt-open-none" right={<Btn tone="ghost" onClick={reload}>Refresh</Btn>}>
        <Empty>No Market Plan trade is open right now.</Empty>
        {l && <p className="mt-2 text-center text-[13px] text-slate-400">Last trade: {l.label} · expiry {l.expiry} · {l.exit}, {l.exit_ist} · net <span className={`font-mono ${tone(l.net)}`}>{signedUsd(l.net)}</span></p>}
      </Card>);
  }
  const h = t.hours_left, end = t.exit_word || "17:30 settlement", at = t.hold === false ? "16:45" : "17:30";
  return (
    <div className="space-y-3" data-testid="mt-open">
      <div className="rounded-lg border-2 border-amber-400/60 bg-amber-500/5 px-4 py-3">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <div className="font-mono text-[13.5px] font-bold text-amber-300">OPEN TRADE (practice) · {t.label} · entered {t.entry_ist} IST</div>
          <Btn tone="ghost" onClick={reload}>Refresh</Btn>
        </div>
        <div className="mt-1 text-[12px] text-slate-400">{t.market} market ({pct(t.chg30)} over 30 days) · expiry {t.expiry_label} · {t.hold === false ? "buy back" : "settles"} {t.close_ist} IST{h > 0 ? ` (in ${h >= 1 ? `${Math.floor(h)} h ${Math.round((h % 1) * 60)} min` : `${Math.round(h * 60)} min`})` : ""} · BTC now ${n(t.price, 0)}</div>
        <div className="mt-2 overflow-x-auto scroll-thin"><table className="desk-table">
          <thead><tr><th>Order</th><th>Expiry</th><th className="num">Strike</th><th className="num">Sold / bought at</th><th className="num">Price now (mark)</th><th className="num">Bid / ask now</th><th className="num">Lots</th><th className="num">Leg P&L now</th></tr></thead>
          <tbody>{t.legs.map((l) => (
            <tr key={l.symbol}><td className="whitespace-nowrap text-[14px] font-bold">{l.side === "BUY" ? <span className="text-teal-300">BUY wing</span> : <span className="text-amber-300">SELL</span>} BTC {l.type}
              {l.side === "BUY" && l.share < 0.999 ? <span className="ml-1 text-[12px] font-normal text-slate-400">({n(l.share * 100, 0)}% of the lots)</span> : null}</td><td className="font-mono">{l.expiry}</td><td className="num text-[14px] font-bold">{n(l.strike, 0)}</td>
              <td className="num">{usd(l.sold_at)}</td><td className="num">{usd(l.mark_now)}</td><td className="num">{l.bid_now == null ? "—" : `${usd(l.bid_now)} / ${usd(l.ask_now)}`}</td>
              <td className="num">{n(l.lots, 0)}</td><td className={`num font-semibold ${tone(l.pnl_now)}`}>{signedUsd(l.pnl_now)}</td></tr>))}</tbody>
        </table></div>
        {t.wing_text ? <p className="mt-2 text-[13px] text-teal-200">Insurance wing: {t.wing_text}{t.wing_cost_usd != null ? ` · paid ${usd(t.wing_cost_usd)}` : ""}. {t.hold === false ? "Sell it at 16:45 with the sold legs." : "Sell it when the target is hit; otherwise it settles at 17:30 with the sold legs."}</p> : null}
      </div>
      <div className="grid gap-2 lg:grid-cols-2" data-testid="mt-open-signs">
        <PremiumSign s={t.sign_entry} label="At entry (fixed)" />
        <PremiumSign s={t.sign_now} label="Now" />
      </div>
      <div className="grid grid-cols-2 gap-2 md:grid-cols-3 2xl:grid-cols-6">
        <Tile label="Credit received" value={usd(t.credit_usd)} sub={`$${n(t.credit_per_btc, 1)} per BTC after slippage`} cls="text-teal-300" />
        <Tile testid="mt-open-now" label="Result now (marks)" value={signedUsd(t.pnl_marks)} sub="if bought back at the mark now, after all fees" cls={tone(t.pnl_marks)} />
        <Tile label="Result now (market)" value={t.pnl_market == null ? "—" : signedUsd(t.pnl_market)} sub="if bought back at the best ask now" cls={tone(t.pnl_market)} />
        <Tile label="If the target is hit" value={signedUsd(t.target_pnl)} sub={t.take_at_per_btc != null ? `legs cost $${n(t.take_at_per_btc, 1)} per BTC · now $${n(t.cost_now_per_btc, 1)}` : "options worth $0"} cls="text-teal-300" />
        <Tile label={`If BTC stays here till ${at}`} value={signedUsd(t.now.pnl)} sub={`${pct(t.now.pct, 2)} of $${n(t.capital, 0)}`} cls={tone(t.now.pnl)} />
        <Tile label="Most it can make" value={signedUsd(t.max_profit)} sub={`options worth $0 at ${at}`} cls="text-teal-300" />
      </div>
      <Card title={`Predicted result at the ${end}, by BTC price`} sub="Move the pointer over the chart"><Payoff res={t} /></Card>
      <TimeChart title="Premiums and result over time (predicted)" req={{ strategy: "mtplan", price: t.price, capital: t.capital, leverage: 10, expiry: t.expiry, exit_ts: t.close_ts, qty: t.qty, take: t.take_at_per_btc != null && t.credit_per_btc ? 1 - t.take_at_per_btc / t.credit_per_btc : 0, stop_mult: 0, credit: t.credit_per_btc,
        legs: t.legs.map((l) => ({ key: `${l.side === "BUY" ? "wing_" : ""}${l.type.toLowerCase()}`, type: l.type[0], strike: l.strike, qty_sign: l.side === "BUY" ? (l.share || 1) : -1, mark: l.mark_now, entry: l.sold_at })) }} />
      <Note tone="slate">Target: {t.target_text}. Stop: {t.stop_text}. The chart uses the options' value at expiry for each BTC price; before that the result also moves with time and volatility.</Note>
    </div>
  );
}

/** Market Plan: size, largest profit and loss, the loss if BTC moves, and the same trade with a bought wing. Server does the arithmetic. */
function MtPlanCalc({ v, setV, levs }) {
  const [live, setLive] = useState(true);
  const [q, setQ] = useState(null);
  const [res, setRes] = useState(null);
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const down = v.slot === "down";
  const set = (k, manual = false) => (e) => { const x = e.target.value; setV((s) => ({ ...s, [k]: x })); if (manual) setLive(false); };
  const seq = useRef(0);
  const fetchLive = async () => {
    const id = ++seq.current; setBusy(true);
    try {
      const r = (await api.get("/lot-calculator/live", { params: { strategy: "mtplan", slot: v.slot, wing_pct: v.wing_pct === "rule" ? "rule" : num(v.wing_pct) || 2 } })).data;
      if (id !== seq.current) return;
      setQ(r);
      setV((s) => ({ ...s, ...(r.price ? { price: r2(r.price) } : {}), ...(r.ok ? { put: r2(r.put), call: r2(r.call), put_wing: r2(r.put_wing), call_wing: r2(r.call_wing) } : {}) }));
    } catch (e) { if (id === seq.current) setQ({ ok: false, note: `Delta did not answer: ${errText(e)}` }); }
    if (id === seq.current) setBusy(false);
  };
  useEffect(() => {
    if (!live) return undefined;
    fetchLive();
    const t = setInterval(() => { if (document.visibilityState === "visible") fetchLive(); }, POLL_MS);
    return () => { clearInterval(t); seq.current += 1; };
  }, [live, v.slot, v.wing_pct]); // eslint-disable-line react-hooks/exhaustive-deps
  const nearLive = !!(q?.ok && q.price && num(v.price) && Math.abs(num(v.price) / q.price - 1) < 0.005);
  const cseq = useRef(0);
  useEffect(() => {
    const id = ++cseq.current;
    const body = { strategy: "mtplan", slot: v.slot, capital: num(v.capital), keep_free: num(v.keep_free) || 0, leverage: num(v.leverage), price: num(v.price), put: num(v.put), call: down ? num(v.call) : null,
      wing_pct: v.wing_pct === "rule" ? "rule" : num(v.wing_pct) || 2, ...(v.wing ? { put_wing: num(v.put_wing), call_wing: down ? num(v.call_wing) : null } : {}),
      ...(v.wing && v.wing_pct === "rule" && q?.ok ? { put_wing_share: q.put_wing_share, call_wing_share: down ? q.call_wing_share : null } : {}),
      ...(nearLive ? { put_strike: q.put_strike, call_strike: q.call_strike, ...(v.wing ? { put_wing_strike: q.put_wing_strike, call_wing_strike: q.call_wing_strike } : {}) } : {}), ...(live && q?.ok ? { put_bid: q.put_bid, call_bid: q.call_bid } : {}) };
    const t = setTimeout(async () => {
      try { const r = (await api.post("/lot-calculator/calc", body)).data; if (id === cseq.current) { setRes(r); setErr(null); } } catch (e) { if (id === cseq.current) setErr(errText(e)); }
    }, 180);
    return () => clearTimeout(t);
  }, [v, live, q, nearLive, down]);
  const ok = res?.ok && res.strategy === "mtplan";
  const legsIn = [["put", "Put (sell)", q?.put_strike, q?.put_bid], ...(down ? [["call", "Call (sell)", q?.call_strike, q?.call_bid]] : [])];
  const wingsIn = [["put_wing", "Put wing (buy)", q?.put_wing_strike], ...(down ? [["call_wing", "Call wing (buy)", q?.call_wing_strike]] : [])];
  const sc = (k) => res?.scenarios?.find((s) => s.key === k);
  const bigMove = down ? [sc("m-10"), sc("m10")].filter(Boolean).sort((a, b) => a.pnl - b.pnl)[0] : sc("m-10");
  if (v.view === "open") return (
    <div className="space-y-3"><Seg testid="mt-view" value="open" onChange={(k) => setV((s) => ({ ...s, view: k }))} options={[["calc", "Calculator"], ["open", "My open trade"]]} /><MtOpenTrade /></div>);
  return (
    <div className="space-y-3"><Seg testid="mt-view" value="calc" onChange={(k) => setV((s) => ({ ...s, view: k }))} options={[["calc", "Calculator"], ["open", "My open trade"]]} />
    <div className="grid gap-3 xl:grid-cols-[330px_minmax(0,1fr)]" data-testid="calc-mtplan">
      <div className="space-y-3">
        <Card title="Market Plan" testid="mt-inputs" sub="pick today's market type">
          <Seg testid="mt-slot" value={v.slot} onChange={(k) => setV((s) => ({ ...s, slot: k }))} options={MT_SLOTS} />
          <p className="mt-2 text-[12px] leading-snug text-slate-400">{MT_HELP[v.slot]}</p>
          <div className="mt-3 grid grid-cols-2 gap-x-3 gap-y-2.5">
            <Field label="Capital ($)"><NumIn data-testid="mt-capital" value={v.capital} onChange={set("capital")} /></Field>
            <Field label="Keep free ($)"><NumIn data-testid="mt-keep" value={v.keep_free} onChange={set("keep_free")} /></Field>
            <Field label="Leverage"><Select data-testid="mt-leverage" value={String(v.leverage)} onChange={set("leverage")} options={levs} /></Field>
            <Field label="BTC price ($)" hint={live ? "live from Delta" : "typed by you"}><NumIn data-testid="mt-price" value={v.price} onChange={set("price", true)} /></Field>
          </div>
        </Card>
        <Card title="Premiums" sub="$ per 1 BTC" testid="mt-premiums" right={<span className={`font-mono text-[12px] ${live ? "text-teal-300" : "text-amber-300"}`}>{live ? `LIVE${q?.fetched_ist ? ` ${q.fetched_ist}` : ""}` : "MANUAL"}</span>}>
          <div className="grid grid-cols-2 gap-x-3 gap-y-2.5">
            {legsIn.map(([k, label, strike, bid]) => (
              <Field key={k} label={label} hint={[strike && nearLive ? `strike ${n(strike, 0)}` : null, bid != null && live ? `bid $${n(bid, 1)}` : null].filter(Boolean).join(" · ") || undefined}>
                <NumIn data-testid={`mt-${k}`} value={v[k]} onChange={set(k, true)} /></Field>))}
          </div>
          <label className="mt-3 flex items-center gap-2 text-[13px] text-slate-200" data-testid="mt-wing-toggle">
            <input type="checkbox" checked={!!v.wing} onChange={(e) => setV((s) => ({ ...s, wing: e.target.checked }))} /> Buy a wing
            <Select value={String(v.wing_pct)} onChange={set("wing_pct")} options={[{ value: "rule", label: "Insurance rule (plan)" }, ...[1, 2, 3, 4].map((x) => ({ value: String(x), label: `${x}% beyond, all lots` }))]} />
          </label>
          {v.wing && <div className="mt-2 grid grid-cols-2 gap-x-3 gap-y-2.5">
            {wingsIn.map(([k, label, strike]) => (
              <Field key={k} label={label} hint={[strike && nearLive ? `strike ${n(strike, 0)}` : null, v.wing_pct === "rule" && q?.[`${k}_share`] != null ? `${n(q[`${k}_share`] * 100, 0)}% of the lots` : null].filter(Boolean).join(" · ") || undefined}>
                <NumIn data-testid={`mt-${k}`} value={v[k]} onChange={set(k, true)} /></Field>))}
          </div>}
          {v.wing && v.wing_pct === "rule" && live && q?.ok && (q.put_wing_note || q.call_wing_note) && (
            <div className="mt-2 rounded-md border border-teal-400/40 bg-teal-500/5 px-2 py-1.5 text-[12px] leading-snug text-teal-100" data-testid="mt-wing-rule">
              {[q.put_wing_note, down ? q.call_wing_note : null].filter(Boolean).map((t) => <div key={t}>{t}</div>)}
              <div className="mt-1 text-slate-400">Rule: the nearest wing costing at most 10% of the premium, all lots; if none, the nearest wing with its lots cut so it costs 10%.</div>
            </div>)}
          <div className="mt-3 flex items-center justify-between gap-2">
            <span className="min-w-0 text-[12px] leading-snug text-slate-500">{live ? (q?.expiry_label ? `Expiry ${q.expiry_label} · ${untilEntry(q.hours_to_entry, q.entry_label) || ""}` : "Fetching from Delta…") : "You typed a price: live update is paused."}</span>
            {live ? <Btn tone="ghost" disabled={busy} onClick={fetchLive}>Refresh</Btn> : <Btn onClick={() => setLive(true)}>Back to live</Btn>}
          </div>
          {live && q && !q.ok && q.note && <Note tone="amber" className="mt-2">{q.note}</Note>}
          {live && q?.ok && q.hours_to_entry >= 1 && <p className="mt-2 text-[12px] leading-snug text-amber-200/80">Premiums now are higher than they will be at the entry time. Check again then.</p>}
        </Card>
        {live && q?.ok && q.sign && <PremiumSign s={q.sign} label="Premium sign now" testid="mt-sign" />}
      </div>
      <div className="min-w-0 space-y-3">
        {err && <Note tone="red">Could not calculate: {err}</Note>}
        {res?.warnings?.map((w) => <Note key={w.text} tone={w.level === "red" ? "red" : "amber"}>{w.text}</Note>)}
        {!ok ? <Card><Empty>{res?.missing?.length ? `Still needed: ${res.missing.join(", ")}.` : res && !res.ok ? "This capital does not buy 1 lot at this leverage." : "Calculating…"}</Empty></Card> : (
          <>
            <div className="grid grid-cols-2 gap-2 md:grid-cols-3 2xl:grid-cols-6" data-testid="mt-summary">
              <Tile label="Size per leg" value={`${res.btc.toFixed(3)} BTC`} sub={`${n(res.lots, 0)} lots on ${res.legs.length} leg${res.legs.length > 1 ? "s" : ""}`} cls="text-amber-300" />
              <Tile label={res.hedged ? "Net credit (after wings)" : "Credit received"} value={usd(res.credit)} sub={`${pct(res.credit / res.capital, 2)} of the capital`} cls="text-teal-300" />
              <Tile testid="mt-max-profit" label="Maximum profit" value={signedUsd(res.max_profit)} sub={`${pct(res.max_profit / res.capital)} · options settle at $0`} cls="text-teal-300" />
              <Tile testid="mt-max-loss" label={res.max_loss_capped ? "Maximum loss (capped by the wing)" : "Maximum loss (no wing)"} value={signedUsd(res.max_loss)} cls="text-red-300"
                sub={res.max_loss_capped ? `${pct(res.max_loss / res.capital)} of the capital` : "no floor: BTC to $0 · add a wing"} />
              <Tile label={down ? "Loss if BTC moves 10%" : "Loss if BTC falls 10%"} value={bigMove ? signedUsd(bigMove.pnl) : "—"} sub={bigMove ? `${pct(bigMove.pnl / res.capital)} of the capital · by 17:30` : ""} cls={bigMove && bigMove.pnl < 0 ? "text-red-300" : "text-slate-50"} />
              <Tile label="Worst day in the backtest" value={sc("bt_worst") ? signedUsd(sc("bt_worst").pnl) : "—"} sub="Delta India 2024-26, with the wing, this size" cls="text-red-300" />
            </div>
            <Card title="Profit or loss by where BTC settles at 17:30" sub="Move the pointer over the chart"><Payoff res={res} /></Card>
            {q?.ok && nearLive && <TimeChart title="Premiums and result over time (predicted, from the live marks)" req={{ strategy: "mtplan", price: num(v.price), capital: num(v.capital), leverage: num(v.leverage), expiry: q.expiry, exit_ts: q.close_ts, qty: res.btc,
              take: 0.8, stop_mult: 0, legs: res.legs.map((l) => ({ key: l.key, type: l.label.includes("put") ? "P" : "C", strike: l.strike, qty_sign: l.side === "SELL" ? -1 : 1, mark: l.premium, entry: l.premium })) }} />}
            <Card title="The legs" pad={false} sub={`${res.leverage}x · Delta blocks $${n(res.margin_per_btc, 0)} per 1 BTC sold${res.hedged ? " · wings paid in full" : ""}`}><LegsTable res={res} /></Card>
            <Card title="What can happen" pad={false}><Scenarios res={res} /></Card>
            <Card title="How to avoid or reduce a loss" testid="mt-suggestions">
              <ul className="space-y-2 text-[13px] leading-relaxed text-slate-300">
                {res.suggestions.map((s) => <li key={s.title}><span className="font-semibold text-slate-100">{s.title}.</span> {s.text}</li>)}
              </ul>
            </Card>
            <Expand label="How it is calculated">
              <ul className="list-disc space-y-1 pl-5 text-[13px] leading-relaxed text-slate-400">
                <li>Lots by Delta's margin rule: each sold leg needs BTC price ÷ leverage per 1 BTC plus the fee to open and close; a bought wing is paid in full. The down-market strangle splits the money over its two sold legs.</li>
                <li>Maximum profit: the credit less fees, when the sold options settle at $0. Losses use what the options pay out for where BTC settles at 17:30 IST. If the 80% target is hit earlier, the trade closes there.</li>
                <li>{res.sl_note}</li>
                <li>Fees: {pct(res.fee_rate, 2)} of position value per side, capped at {pct(res.fee_cap)} of the premium, plus {pct(res.gst, 0)} GST.</li>
              </ul>
            </Expand>
          </>
        )}
      </div>
    </div>
    </div>
  );
}

// ---------------------------------------------------------------- One Trade Plan (owner, 23 Dec 2026; first named Solo Plan): one of its four trades at a time
const SOLO_TRADES = [["night", "Night Strangle"], ["down", "Down Strangle"], ["day_up", "Day Put: Up"], ["day_range", "Day Put: Range"]];
const SOLO_WHEN = { night: "23:30 the evening before, in a Range market", down: "23:30 the evening before, in a Down market", day_up: "09:30, in an Up market", day_range: "12:30, in a Range market" };
const SOLO_LEV = { night: "12.5", down: "12.5", day_up: "20", day_range: "17.5" };      // the highest leverage of each trade at the page's 25x; the loss limit usually allows less

/** One Trade Plan: the rule of the chosen trade, its lots by Delta's margin rule, the credit and the largest loss. Server: backend/solocalc.py. */
function SoloCalc({ v, setV, asked, page }) {
  const [live, setLive] = useState(true);
  const [q, setQ] = useState(null);
  const [res, setRes] = useState(null);
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const trade = v.trade, two = trade === "night" || trade === "down";
  const lev = v.levs?.[trade] ?? SOLO_LEV[trade];
  const [half, setHalf] = useState(null);                 // Five Shield, rule 3: half the lots of a Day Put near the 3-day high; null = what the rule says now
  const set = (k, manual = false) => (e) => { const x = e.target.value; setV((s) => ({ ...s, [k]: x })); if (manual) setLive(false); };
  const seq = useRef(0), chosen = useRef(!!asked);
  const fetchLive = async () => {
    const id = ++seq.current; setBusy(true);
    try {
      const r = (await api.get("/solo/calc/live", { params: { trade } })).data;
      if (id !== seq.current) return;
      setQ(r);
      setV((s) => ({ ...s, ...(r.price ? { price: r2(r.price) } : {}), ...(r.ok ? { put: r2(r.put), call: r2(r.call), put_wing: r2(r.put_wing), call_wing: r2(r.call_wing) } : {}) }));
      const nx = (r.decision?.checks || []).find((c) => c.state === "run");
      if (!chosen.current && nx?.pick && nx.pick !== trade) setV((s) => ({ ...s, trade: nx.pick }));      // on arrival: open on the trade the next check is expected to take
      chosen.current = true;
    } catch (e) { if (id === seq.current) setQ({ ok: false, note: `Delta did not answer: ${errText(e)}` }); }
    if (id === seq.current) setBusy(false);
  };
  useEffect(() => {
    if (!live) return undefined;
    fetchLive();
    const t = setInterval(() => { if (document.visibilityState === "visible") fetchLive(); }, POLL_MS);
    return () => { clearInterval(t); seq.current += 1; };
  }, [live, trade]); // eslint-disable-line react-hooks/exhaustive-deps
  const same = q?.trade === trade, part = two ? 1 : half == null ? (same && q?.part) || 1 : half ? 0.5 : 1;
  const nearLive = !!(same && q?.ok && q.price && num(v.price) && Math.abs(num(v.price) / q.price - 1) < 0.005);
  const cseq = useRef(0);
  useEffect(() => {
    const id = ++cseq.current;
    const body = { trade, part, capital: num(v.capital), keep_free: num(v.keep_free) || 0, leverage: num(lev), price: num(v.price), put: num(v.put), call: two ? num(v.call) : null, put_wing: num(v.put_wing), call_wing: two ? num(v.call_wing) : null,
      ...(same && q?.ok ? { put_wing_share: q.put_wing_share, call_wing_share: two ? q.call_wing_share : null } : {}),
      ...(nearLive ? { put_strike: q.put_strike, call_strike: q.call_strike, put_wing_strike: q.put_wing_strike, call_wing_strike: q.call_wing_strike } : {}) };
    const t = setTimeout(async () => {
      try { const r = (await api.post("/solo/calc", body)).data; if (id === cseq.current) { setRes(r); setErr(null); } } catch (e) { if (id === cseq.current) setErr(errText(e)); }
    }, 180);
    return () => clearTimeout(t);
  }, [v, lev, live, q, nearLive, two, trade, same, part]);
  const ok = res?.ok && res.trade === trade;
  const pick = (k) => { chosen.current = true; if (k === trade) { if (live) fetchLive(); else setLive(true); return; } setQ(null); setRes(null); setHalf(null); setV((s) => ({ ...s, trade: k })); setLive(true); };
  const legsIn = [["put", "Put (sell)", q?.put_strike, q?.put_bid], ...(two ? [["call", "Call (sell)", q?.call_strike, q?.call_bid]] : [])];
  const wingsIn = [["put_wing", "Put wing (buy)", q?.put_wing_strike], ...(two ? [["call_wing", "Call wing (buy)", q?.call_wing_strike]] : [])];
  const sc = (k) => res?.scenarios?.find((x) => x.key === k);
  const big = two ? [sc("m-10"), sc("m10")].filter(Boolean).sort((a, b) => a.pnl - b.pnl)[0] : sc("m-5");
  const dec = q?.decision, nx = (dec?.checks || [])[0], rule = res?.rule;
  return (
    <div className="space-y-3" data-testid="calc-solo">
      <div className="rounded-lg border border-plan/40 bg-plan/[0.03] px-3 py-2.5 sm:px-4" data-testid="solo-calc-pick">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-[13.5px] font-semibold text-slate-50"><span className="text-plan">{ONE}</span> · one trade at a time: pick the trade</span>
          <Seg testid="solo-trade" value={trade} onChange={pick} options={SOLO_TRADES} />
        </div>
        <p className="mt-1.5 text-[13px] leading-snug text-slate-300"><b className="text-slate-100">{SOLO_TRADES.find(([k]) => k === trade)[1]}</b> is sold at {SOLO_WHEN[trade]}, only when no other trade of the plan is open.
          {nx ? <> The next check is <span className="font-mono text-slate-100">{nx.time}</span> {nx.day}: <b className={nx.state === "run" ? "text-teal-300" : "text-slate-200"}>{nx.state === "run" ? nx.trade : "no trade"}</b> ({nx.why}). </> : " "}
          {dec?.seat?.taken ? <span className="text-amber-200">Seat taken now: {dec.seat.name} since {dec.seat.since}. </span> : null}
          <Link to="/strategy-board" className="text-amber-400">See which trade takes the seat</Link></p>
      </div>
      <div className="grid gap-3 xl:grid-cols-[330px_minmax(0,1fr)]">
        <div className="space-y-3">
          <Card title="Your numbers" testid="solo-inputs">
            <div className="grid grid-cols-2 gap-x-3 gap-y-2.5">
              <Field label="Capital ($)"><NumIn data-testid="solo-capital" value={v.capital} onChange={set("capital")} /></Field>
              <Field label="Keep free ($)"><NumIn data-testid="solo-keep" value={v.keep_free} onChange={set("keep_free")} /></Field>
              <Field label="Highest leverage (x)" hint={`One Trade Plan page: ${page?.levs?.[trade] ?? SOLO_LEV[trade]}x`}><NumIn data-testid="solo-leverage" value={lev} onChange={(e) => { const x = e.target.value; setV((s) => ({ ...s, levs: { ...(s.levs || {}), [trade]: x } })); }} /></Field>
              <Field label="BTC price ($)" hint={live ? "live from Delta" : "typed by you"}><NumIn data-testid="solo-price" value={v.price} onChange={set("price", true)} /></Field>
            </div>
            {!two && <div className="mt-3 flex flex-wrap items-center justify-between gap-2" data-testid="solo-part"><span className="text-[13px] text-slate-300">{same && q?.part ? (q.part < 1 ? "BTC is within 1% of its 3-day high: the rule sells half" : "Not near the 3-day high: the rule sells all") : "Half the lots within 1% of the 3-day high"}</span>
              <Seg testid="solo-half" value={part < 1 ? "half" : "full"} onChange={(k) => setHalf(k === "half")} options={[["full", "All lots"], ["half", "Half"]]} /></div>}
            {same && q?.wild && <Note tone="red" className="mt-2">The rule skips this trade now: the volatility index is {n(q.dvol, 1)} (70 or more).</Note>}
          </Card>
          <Card title="Premiums" sub="$ per 1 BTC" testid="solo-premiums" right={<span className={`font-mono text-[12px] ${live ? "text-teal-300" : "text-amber-300"}`}>{live ? `LIVE${q?.fetched_ist ? ` ${q.fetched_ist}` : ""}` : "MANUAL"}</span>}>
            <div className="grid grid-cols-2 gap-x-3 gap-y-2.5">
              {legsIn.map(([k, label, strike, bid]) => (
                <Field key={k} label={label} hint={[strike && nearLive ? `strike ${n(strike, 0)}` : null, bid != null && live ? `bid $${n(bid, 1)}` : null].filter(Boolean).join(" · ") || undefined}>
                  <NumIn data-testid={`solo-${k}`} value={v[k]} onChange={set(k, true)} /></Field>))}
              {wingsIn.map(([k, label, strike]) => (
                <Field key={k} label={label} hint={[strike && nearLive ? `strike ${n(strike, 0)}` : null, same && q?.[`${k}_share`] != null ? `${n(q[`${k}_share`] * 100, 0)}% of the lots` : null].filter(Boolean).join(" · ") || undefined}>
                  <NumIn data-testid={`solo-${k}`} value={v[k]} onChange={set(k, true)} /></Field>))}
            </div>
            {live && same && q?.ok && (q.put_wing_note || q.call_wing_note) && (
              <div className="mt-2 rounded-md border border-teal-400/40 bg-teal-500/5 px-2 py-1.5 text-[12px] leading-snug text-teal-100" data-testid="solo-wing-rule">
                {[q.put_wing_note, two ? q.call_wing_note : null].filter(Boolean).map((t) => <div key={t}>{t}</div>)}</div>)}
            <div className="mt-3 flex items-center justify-between gap-2">
              <span className="min-w-0 text-[12px] leading-snug text-slate-500">{live ? (same && q?.expiry_label ? `Expiry ${q.expiry_label} · ${untilEntry(q.hours_to_entry, q.entry_label) || ""}` : "Fetching from Delta…") : "You typed a price: live update is paused."}</span>
              {live ? <Btn tone="ghost" disabled={busy} onClick={fetchLive}>Refresh</Btn> : <Btn onClick={() => setLive(true)}>Back to live</Btn>}
            </div>
            {live && same && q && !q.ok && q.note && <Note tone="amber" className="mt-2">{q.note}</Note>}
            {live && same && q?.ok && q.hours_to_entry >= 1 && <p className="mt-2 text-[12px] leading-snug text-amber-200/80">Premiums now are higher than they will be at the entry time. Check again then.</p>}
          </Card>
          {rule && (
            <Card title={`The rule: ${res.name}`} sub="admin only" testid="solo-calc-rule">
              <dl className="space-y-1.5 text-[13px] leading-snug">
                {[["When", SOLO_WHEN[trade].replace(/^./, (c) => c.toUpperCase()), "text-slate-200"], ["Sell", rule.sell, "text-amber-300"], ["Wing", rule.wing, "text-teal-300"], ["Exit", rule.exit, "text-sky-300"], ["Stop", rule.stop, "text-red-300"]].map(([k, t, c]) => (
                  <div key={k} className="grid grid-cols-[42px_minmax(0,1fr)] gap-x-2"><dt className={`font-semibold ${c}`}>{k}</dt><dd className="text-slate-300">{t}</dd></div>))}
              </dl>
            </Card>)}
        </div>
        <div className="min-w-0 space-y-3">
          {err && <Note tone="red">Could not calculate: {err}</Note>}
          {res?.trade === trade && res?.warnings?.map((w) => <Note key={w.text} tone={w.level === "red" ? "red" : "amber"}>{w.text}</Note>)}
          {!ok ? <Card><Empty>{res?.trade === trade && res?.missing?.length ? `Still needed: ${res.missing.join(", ")}.` : res?.trade === trade && res && !res.ok ? "This capital does not buy 1 lot at this leverage." : "Calculating…"}</Empty></Card> : (
            <>
              <div className="grid grid-cols-2 gap-2 md:grid-cols-3 2xl:grid-cols-6" data-testid="solo-summary">
                <Tile testid="solo-lots" label="Lots per sold leg" value={n(res.lots, 0)} sub={`${res.btc.toFixed(3)} BTC${two ? " on each of the two" : ""} · practice bot's rule: ${n(res.paper_lots, 0)}${res.part < 1 ? ", half the lots" : ""}`} cls="text-amber-300" />
                <Tile label={res.hedged ? "Net credit (after the wing)" : "Credit received"} value={usd(res.credit)} sub={`${pct(res.credit / res.capital, 2)} of the capital`} cls="text-teal-300" />
                <Tile testid="solo-max-profit" label="Most it can make" value={signedUsd(res.max_profit)} sub={`${pct(res.max_profit / res.capital)} · sold option${two ? "s" : ""} worth $0 at ${res.end}`} cls="text-teal-300" />
                <Tile testid="solo-max-loss" label={res.max_loss_capped ? "Most it can lose (the wing caps it)" : "Loss if BTC moves 20%"} value={signedUsd(res.max_loss)} cls="text-red-300" sub={`${pct(res.max_loss / res.capital)} of the capital${res.max_loss_capped ? "" : " · not capped"}`} />
                <Tile label={two ? "Loss if BTC moves 10%" : "Loss if BTC falls 5%"} value={big ? signedUsd(big.pnl) : "—"} sub={big ? `${pct(big.pnl / res.capital)} of the capital · by ${res.end}` : ""} cls={big && big.pnl < 0 ? "text-red-300" : "text-slate-50"} />
                <Tile label="Worst trade in the backtest" value={signedUsd(res.bt.worst)} sub={`${n(res.bt.trades, 0)} trades, ${n(res.bt.win * 100, 1)}% won · at this size`} cls="text-red-300" />
              </div>
              <p className="rounded-md border border-line bg-panel/60 px-3 py-2 text-[13.5px] text-slate-200" data-testid="solo-limit">{res.limit_lots == null ? "A 10% jump of BTC costs nothing here, so the leverage sets the lots." : <>Loss limit: a 10% jump of BTC may cost at most <b className="font-mono text-slate-50">{usd(res.capital * res.limit * (res.part || 1), 0)}</b>, so at most <b className="font-mono text-slate-50">{n(res.limit_lots, 0)} lots</b>. The leverage would allow {n(res.lev_lots, 0)}. The smaller one counts: about {n(res.real_leverage, 1)}x your capital.</>}</p>
              <WhatIf key={trade} res={res} />
              <Card title={`Profit or loss by where BTC is at ${res.end}`} sub="Move the pointer over the chart"><Payoff res={res} /></Card>
              <Card title="The legs" pad={false} sub={`${res.leverage}x · Delta blocks $${n(res.margin_per_btc, 0)} per 1 BTC sold${res.hedged ? " · the wing is paid in full" : ""}`}><LegsTable res={res} /></Card>
              <Card title="What can happen" pad={false}><Scenarios res={res} /></Card>
              <Expand label="How it is calculated">
                <ul className="list-disc space-y-1 pl-5 text-[13px] leading-relaxed text-slate-400">
                  <li>Lots by Delta's margin rule: each sold leg needs BTC price ÷ leverage per 1 BTC plus the fee to open and close; a bought wing is paid in full. A strangle splits the money over its two sold legs. Lots are rounded down (1 lot = 0.001 BTC).</li>
                  <li>The loss limit: the lots at which a 10% jump of BTC, up or down, costs at most 10% of the capital (half of that when the rule sells half the lots). It works out the value of all the options there, less the money you got.</li>
                  <li>The practice bot and the backtest use the smaller of the loss limit and capital × leverage ÷ sold legs ÷ BTC price ({n(res.paper_lots, 0)} lots here): a few lots more, because they do not set the wing and the fees aside first.</li>
                  <li>The chart and the losses use what the options are worth at expiry for each BTC price. {`This trade is bought back at ${res.end || "16:45"} at the latest, before expiry, so near the sold strike the real result is a little worse.`}</li>
                  <li>{res.target_note} {res.sl_note}</li>
                  <li>Fees: {pct(res.fee_rate, 2)} of position value per side, capped at {pct(res.fee_cap)} of the premium, plus {pct(res.gst, 0)} GST.</li>
                </ul>
              </Expand>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

/** Type the real fills over the rule's legs (the site reads no account). Saved for this Saturday only. */
function FillsForm({ t, onSaved }) {
  const blank = () => ({ lots: String(t.lots), capital: String(t.capital), legs: Object.fromEntries(t.legs.map((l) => [l.key, { strike: String(l.strike), entry: String(l.entry) }])) });
  const [v, setV] = useState(blank);
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { setV(blank()); }, [t.expiry, t.source]); // eslint-disable-line react-hooks/exhaustive-deps
  const leg = (k, f) => (e) => setV((s) => ({ ...s, legs: { ...s.legs, [k]: { ...s.legs[k], [f]: e.target.value } } }));
  const run = async (fn) => { setBusy(true); setMsg(null); try { onSaved((await fn()).data); setMsg({ ok: true, text: "Saved" }); } catch (e) { setMsg({ ok: false, text: errText(e) }); } setBusy(false); };
  return (
    <div className="space-y-3" data-testid="open-fills">
      <div className="grid grid-cols-2 gap-x-3 gap-y-2.5 sm:grid-cols-4">
        <Field label="Lots per leg"><NumIn data-testid="open-lots" value={v.lots} onChange={(e) => setV((s) => ({ ...s, lots: e.target.value }))} /></Field>
        <Field label="Capital ($)" hint="for the % figures"><NumIn value={v.capital} onChange={(e) => setV((s) => ({ ...s, capital: e.target.value }))} /></Field>
      </div>
      <div className="grid grid-cols-2 gap-x-3 gap-y-2.5 sm:grid-cols-4">
        {t.legs.map((l) => (
          <div key={l.key} className="space-y-2 rounded-sm border border-line p-2">
            <div className="text-[12px] font-semibold"><span className={l.side === "SELL" ? "text-amber-300" : "text-sky-300"}>{l.side === "SELL" ? "Sell" : "Buy"}</span> {l.label.replace(/^(Sell|Buy) /, "")}</div>
            <Field label="Strike"><NumIn data-testid={`open-${l.key}-strike`} value={v.legs[l.key].strike} onChange={leg(l.key, "strike")} /></Field>
            <Field label="Entry price ($)"><NumIn data-testid={`open-${l.key}-entry`} value={v.legs[l.key].entry} onChange={leg(l.key, "entry")} /></Field>
          </div>))}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Btn data-testid="open-save" disabled={busy} onClick={() => run(() => api.put("/lot-calculator/open-trade", { lots: num(v.lots), capital: num(v.capital), legs: Object.fromEntries(Object.entries(v.legs).map(([k, x]) => [k, { strike: num(x.strike), entry: num(x.entry) }])) }))}>Save my fills</Btn>
        <Btn tone="ghost" data-testid="open-reset" disabled={busy} onClick={() => run(() => api.delete("/lot-calculator/open-trade"))}>Back to the rule's legs</Btn>
        {msg && <span className={`text-[13px] ${msg.ok ? "text-teal-300" : "text-red-300"}`}>{msg.text}</span>}
      </div>
    </div>
  );
}

/** The open Saturday Fly trade on the same chart, every week from Friday 21:30 IST to Saturday 17:30 IST (owner, 4-5 Dec 2026). */
function OpenTrade({ t, onSaved }) {
  const res = { curve: t.curve, strike: t.strike, price: t.price, breakeven: t.breakeven, now: t.now };
  const h = Math.floor(t.hours_left), m = Math.round((t.hours_left - h) * 60);
  const typed = t.source === "typed";
  return (
    <div className="space-y-3" data-testid="open-trade">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-400/30 bg-amber-500/[0.06] px-3 py-2 text-[13px]">
        <span className="text-slate-200"><span className="font-semibold text-amber-300">{t.name}</span> · opened {t.opened} · {t.lots} lots ({t.btc.toFixed(3)} BTC) per leg · expires {t.expiry_label} (in {h} h {m} min)
          <span className={`ml-2 rounded-sm border px-1.5 py-0.5 font-mono text-[12px] ${typed ? "border-teal-400/40 text-teal-300" : "border-line2 text-slate-300"}`} data-testid="open-source">{typed ? "YOUR FILLS" : "BY THE RULE AT 21:30"}</span></span>
        <span className={`inline-flex items-center gap-1.5 font-mono text-[12px] ${t.live_ok ? "text-teal-300" : "text-amber-300"}`}><span className={`h-1.5 w-1.5 rounded-full ${t.live_ok ? "bg-teal-300" : "bg-amber-300"}`} />{t.live_ok ? `LIVE ${t.fetched_ist}` : "NO LIVE PRICE"}</span>
      </div>
      {t.note && <Note tone="amber">{t.note}</Note>}
      <div className="grid grid-cols-2 gap-2 md:grid-cols-3 2xl:grid-cols-6" data-testid="open-summary">
        <Tile label="BTC now" value={t.price ? `$${n(t.price, 0)}` : "—"} sub={`strike ${n(t.strike, 0)}`} cls="text-amber-300" />
        <Tile testid="open-close-now" label="If closed now" value={t.close_now == null ? "—" : signedUsd(t.close_now)} cls={tone(t.close_now)} sub="at Delta's mark prices, before closing costs" />
        <Tile testid="open-now" label="If BTC ends where it is now" value={t.now ? signedUsd(t.now.pnl) : "—"} cls={tone(t.now?.pnl)} sub={t.now ? `${pct(t.now.pct)} of $${n(t.capital, 0)} · held to expiry` : ""} />
        <Tile label="Best case" value={signedUsd(t.best)} cls="text-teal-300" sub={`BTC ends at ${n(t.strike, 0)}`} />
        <Tile label="Worst case" value={signedUsd(Math.min(t.worst_down, t.worst_up))} cls="text-red-300" sub={`down ${signedUsd(t.worst_down, 0)} · up ${signedUsd(t.worst_up, 0)}`} />
        <Tile label="No loss between" value={`${n(t.breakeven[0], 0)} – ${n(t.breakeven[1], 0)}`} sub={`net credit ${usd(t.credit)} received`} />
      </div>
      <Card title="Profit or loss of the open trade by where BTC ends at expiry" sub="Move the pointer over the chart" testid="open-chart-card"><Payoff res={res} /></Card>
      {t.live_ok && <TimeChart title="Premiums and result over time (predicted)" req={{ strategy: "saturday", price: t.price, capital: t.capital, leverage: t.leverage, expiry: t.expiry, qty: t.btc, stop_mult: 0, stop_scope: "all", take: 0,
        legs: t.legs.map((l) => ({ key: l.key, type: l.type, strike: l.strike, qty_sign: l.side === "SELL" ? -1 : 1, mark: l.mark, entry: l.entry })) }} />}
      <Card title="The four legs" pad={false} sub={typed ? "Entry prices typed by you · marks live from Delta" : "Strikes and entry prices by the rule: Delta's index and mark prices at Friday 21:30 IST · marks live from Delta"}>
        <div className="overflow-x-auto scroll-thin"><table className="desk-table" data-testid="open-legs">
          <thead><tr><th>Leg</th><th>Symbol</th><th className="num">Lots</th><th className="num">Entry price</th><th className="num">Mark now</th><th className="num" title="Received for a sold leg, paid for a bought leg">Premium $</th><th className="num">P&L now</th></tr></thead>
          <tbody>
            {t.legs.map((l) => (
              <tr key={l.key}><td className="whitespace-nowrap font-semibold"><span className={l.side === "SELL" ? "text-amber-300" : "text-sky-300"}>{l.side === "SELL" ? "Sell" : "Buy"}</span> {l.label.replace(/^(Sell|Buy) /, "")}</td>
                <td className="whitespace-nowrap font-mono text-[13px] text-slate-400">{l.symbol}</td><td className="num">{l.lots}</td><td className="num">{usd(l.entry)}</td><td className="num">{l.mark == null ? "—" : usd(l.mark)}</td>
                <td className={`num ${tone(l.cash)}`}>{signedUsd(l.cash)}</td><td className={`num font-semibold ${tone(l.pnl_now)}`}>{l.pnl_now == null ? "—" : signedUsd(l.pnl_now)}</td></tr>))}
            <tr className="border-t-2 border-line2 font-semibold"><td>All four legs</td><td /><td /><td className="num">{usd(t.credit_per_btc)}</td><td /><td className={`num ${tone(t.credit)}`}>{signedUsd(t.credit)}</td>
              <td className={`num ${tone(t.close_now)}`}>{t.close_now == null ? "—" : signedUsd(t.close_now)}</td></tr>
          </tbody>
        </table></div>
      </Card>
      <Expand label="Change to my real fills" testid="open-edit"><FillsForm t={t} onSaved={onSaved} /></Expand>
      <p className="text-[12px] leading-relaxed text-slate-500">This tab shows every week from Friday 21:30 IST to Saturday 17:30 IST, when Delta settles the trade. The site holds no keys and does not read your Delta account: the legs are {typed ? "the fills you typed" : "what the backtested rule takes at 21:30"},
        and a stop, a close or any change made on Delta does not show here. The chart is the trade held to expiry with all four legs open.</p>
    </div>
  );
}

const LEVEL_CLS = { Cheap: "text-slate-200", Medium: "text-sky-300", High: "text-teal-300" };

/** Option Picks: how today's premium compares with the 806 days of the backtest, and the owner's own size for each level. */
function PremiumLevels({ pr, skip, putMin, early, table, setTable, reset }) {
  const changed = Object.entries(TABLE).some(([k, v]) => String(table[k]) !== v);
  return (
    <Card title="Premium level and size" testid="calc-levels">
      {pr ? (
        <>
          <table className="w-full text-[13px]"><thead><tr className="text-left text-[12px] text-slate-500"><th className="font-normal">$ per BTC</th><th className="text-right font-normal">Now</th><th className="text-right font-normal">Cheap to</th><th className="text-right font-normal">High from</th></tr></thead>
            <tbody>{[["put", "Put"], ["call", "Call"], ["total", "Put + call"]].map(([k, l]) => (
              <tr key={k} className={`border-t border-line/60 ${k === "total" ? "font-semibold" : ""}`}><td className="py-1 text-slate-300">{l} <span className={LEVEL_CLS[pr[k].level]}>{pr[k].level.toLowerCase()}</span></td>
                <td className="py-1 text-right font-mono text-slate-100">{n(pr[k].value, 1)}</td><td className="py-1 text-right font-mono text-slate-400">{n(pr[k].cheap_below, 0)}</td><td className="py-1 text-right font-mono text-slate-400">{n(pr[k].high_above, 0)}</td></tr>))}</tbody></table>
          {early && <p className="mt-1.5 text-[12px] leading-snug text-amber-200/80">Before 17:06 the premium still holds more time value, so it reads higher than it will at the entry.</p>}
          {skip && <p className="mt-1.5 text-[13px] font-semibold text-red-300">The put is under ${n(putMin, 0)}: the rule skips this day.</p>}
          <p className="mt-1.5 text-[12px] leading-snug text-slate-400">On {pr.level.toLowerCase()} days the backtest won {pct(pr.bt.win, 0)}, averaged {signedUsd(pr.bt.avg)} a trade, and hit a stop on {pct(pr.bt.stopped, 0)} of days (at {pr.bt.size}).</p>
        </>) : <p className="text-[13px] text-slate-500">Waiting for the premiums.</p>}
      <div className="mt-2.5 grid grid-cols-3 gap-2">{[["cheap", "Cheap"], ["medium", "Medium"], ["high", "High"]].map(([k, l]) => (
        <Field key={k} label={`${l} (%)`}><NumIn data-testid={`calc-size-${k}`} max="100" value={table[k]} onChange={(e) => setTable(k, e.target.value)} /></Field>))}</div>
      <p className="mt-1.5 text-[12px] leading-snug text-slate-500">Share of the lots to use at each level, always the same on both legs. 100 everywhere is the tested rule and earned the most; a lower number on cheap days only trades less.{changed ? <> <button type="button" className="text-amber-400" onClick={reset}>Back to 100</button></> : null}</p>
    </Card>
  );
}

/** Saturday Fly: a calm BTC and a fair premium, or no trade. The same reading as the practice bot. */
function VolSize({ vol }) {
  const skip = vol?.share === 0;
  return (
    <Card title="This week" sub="only a calm week with a fair premium" testid="calc-vol">
      {vol?.rv30 != null ? <><p className={`font-mono text-[28px] font-bold leading-none ${skip ? "text-red-300" : "text-teal-300"}`}>{skip ? "SKIP" : "TRADE"}</p><p className="mt-2 text-[13px] leading-snug text-slate-300">BTC's 30-day volatility is <b>{pct(vol.rv30)}</b>, {vol.rv30 > vol.line ? "above" : "not above"} {pct(vol.line)}.{vol.fair != null ? ` The entry IV is ${pct(vol.fair)} of the volatility index, and it needs ${pct(vol.fair_line)}.` : " The premium is checked when Delta lists the options."}{skip ? " The lots below are only for information." : ""}</p></>
        : <p className="text-[13px] text-slate-300">Reading BTC's 30-day volatility.</p>}
    </Card>
  );
}

/** The capital of this trade as one bar, and a slider for "what if BTC ends there?". Read from the server's own answer; it changes nothing. */
function WhatIf({ res }) {
  const c = res.curve || [], now = res.price;
  const [at, setAt] = useState(null);
  if (!c.length) return null;
  const lo = c[0].btc, hi = c[c.length - 1].btc, x = Math.min(hi, Math.max(lo, at ?? now ?? res.strike)), cap = res.capital || 1, k = Math.max(1, c.findIndex((q) => q.btc >= x)), a = c[k - 1], b = c[k] || a, p = { btc: x, pnl: a.pnl + (b.btc > a.btc ? ((x - a.btc) / (b.btc - a.btc)) * (b.pnl - a.pnl) : 0) };
  const used = res.capital_used, w = (v) => `${Math.max(0, Math.min(100, (v / cap) * 100))}%`, move = now ? p.btc / now - 1 : 0, set = (f) => setAt(now * (1 + f));
  return (
    <Card title="What if BTC ends here?" sub="drag the slider" testid="calc-whatif">
      <div className="grid items-center gap-x-6 gap-y-3 md:grid-cols-[minmax(0,1fr)_auto]">
        <div>
          <input type="range" min={lo} max={hi} step={(hi - lo) / 400} value={x} onChange={(e) => setAt(Number(e.target.value))} aria-label="BTC price at expiry" aria-valuetext={`BTC ${n(p.btc, 0)}: ${signedUsd(p.pnl, 0)}`} className="h-7 w-full cursor-pointer accent-amber-400" />
          <div className="mt-1 flex flex-wrap gap-1.5">{[-0.1, -0.05, -0.03, -0.02, -0.01, -0.005, 0, 0.005, 0.01, 0.02, 0.03, 0.05, 0.1].filter((f) => now && now * (1 + f) >= lo && now * (1 + f) <= hi && (f === 0 || Math.abs(f) >= (hi - lo) / now / 12)).map((f) => <button key={f} type="button" onClick={() => set(f)} className={`rounded-sm border px-2 py-0.5 font-mono text-[12px] ${Math.abs(move - f) < 0.0004 ? "border-amber-400/70 text-amber-200" : "border-line text-slate-300 hover:border-line2"}`}>{f === 0 ? "BTC now" : `${f > 0 ? "+" : "−"}${+Math.abs(f * 100).toFixed(1)}%`}</button>)}</div>
        </div>
        <div className="min-w-[190px] md:text-right"><div className="text-[13px] text-slate-400">BTC <b className="font-mono text-slate-100">{n(p.btc, 0)}</b> ({move >= 0 ? "+" : "−"}{Math.abs(move * 100).toFixed(1)}%)</div><div className={`font-mono text-[32px] font-bold leading-tight ${tone(p.pnl)}`}>{signedUsd(p.pnl, 0)}</div><div className="text-[13px] text-slate-400">{signedPct(p.pnl / cap)} of the capital</div></div>
      </div>
      {used != null && <div className="mt-3 border-t border-line pt-3"><div className="relative flex h-5 overflow-hidden rounded-sm bg-panel2"><i className="block h-full bg-sky-400/60" style={{ width: w(used) }} /><i className="block h-full flex-1 bg-teal-500/20" />{p.pnl < 0 && <i className="absolute inset-y-0 right-0 bg-red-500/70" style={{ width: w(-p.pnl) }} />}</div>
        <div className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-[13px] text-slate-300"><span><i className="mr-1.5 inline-block h-2.5 w-2.5 rounded-sm bg-sky-400/60" />Blocked for the trade <b className="font-mono">{usd(used, 0)}</b></span><span><i className="mr-1.5 inline-block h-2.5 w-2.5 rounded-sm bg-teal-500/30" />Free <b className="font-mono">{usd(cap - used, 0)}</b></span>{p.pnl < 0 && <span><i className="mr-1.5 inline-block h-2.5 w-2.5 rounded-sm bg-red-500/70" />Lost at this price <b className="font-mono">{usd(-p.pnl, 0)}</b></span>}</div></div>}
    </Card>
  );
}
const signedPct = (v) => `${v >= 0 ? "+" : "−"}${Math.abs(v * 100).toFixed(1)}%`;

export default function LotCalculator() {
  const { data: meta } = useFetch("/lot-calculator");
  const saved = useRef(load()).current;
  const [params] = useSearchParams();
  const asked = ["picks", "saturday", ...(PLAN_ON ? ["mtplan"] : []), "solo", "closing"].includes(params.get("s")) ? (params.get("s") === "closing" ? "picks" : params.get("s")) : null, askedSlot = ["up", "range", "down"].includes(params.get("slot")) ? params.get("slot") : null;   // a link from the Strategy Board
  const askedTrade = SOLO_TRADES.some(([k]) => k === params.get("trade")) ? params.get("trade") : null;
  const [strategy, setStrategy] = useState(asked || (saved.strategy === "saturday" || (PLAN_ON && saved.strategy === "mtplan") || saved.strategy === "solo" ? saved.strategy : "picks"));
  const [open, setOpen] = useState(null);                 // the owner's open trade, while one is on (temporary)
  const calcKey = strategy === "open" ? "saturday" : strategy;      // Option Picks has its own form (ClosingCalc): the 17:03 trade, the same as Closing Bell
  const [forms, setForms] = useState(() => ({ picks: { ...BLANK, table: TABLE, ...saved.picks }, saturday: { ...BLANK, size_mode: "auto", ...saved.saturday }, mtplan: { ...BLANK, leverage: "10", keep_free: "0", slot: "up", wing: true, wing_pct: "rule", ...saved.mtplan, ...(saved.mtplan?.wing_rule_v1 ? {} : { wing: true, wing_pct: "rule" }), wing_rule_v1: true, ...(asked === "mtplan" && askedSlot ? { slot: askedSlot } : {}) },
    solo: { ...BLANK, keep_free: "0", trade: "day_up", ...saved.solo, levs: { ...SOLO_LEV, ...saved.solo?.levs2 }, ...(askedTrade ? { trade: askedTrade } : {}) } }));
  const [live, setLive] = useState(true);
  const [quote, setQuote] = useState({});                 // the last answer from Delta, per strategy
  const [res, setRes] = useState(null);
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const f = forms[calcKey];
  const q = quote[calcKey];
  const set = (k, manual = false) => (e) => { const v = e.target.value; setForms((s) => ({ ...s, [calcKey]: { ...s[calcKey], [k]: v } })); if (manual) setLive(false); };
  const keep = f.keep_free === "" ? (num(f.capital) || 0) * KEEP_PCT : num(f.keep_free) || 0;
  // Delta's listed strikes stay in use while the BTC price in the box is still the live one (within 0.5%); a "what if" price gets rounded strikes
  const nearLive = !!(q?.ok && q.price && num(f.price) && Math.abs(num(f.price) / q.price - 1) < 0.005);

  // the capital and the leverage of each strategy's own page (owner, 29 Dec 2026: one size everywhere). Taken when they are new; a number typed here stays until then
  const page = useRef(saved.page);
  useEffect(() => {
    if (!meta?.sizes || page.current === JSON.stringify(meta.sizes)) return;
    page.current = JSON.stringify(meta.sizes);
    const { solo: a, saturday: b } = meta.sizes, str = String;
    setForms((s) => ({ ...s, saturday: { ...s.saturday, capital: str(b.capital), leverage: str(b.leverage), keep_free: "0" }, solo: { ...s.solo, capital: str(a.capital), keep_free: "0", levs: Object.fromEntries(Object.entries(a.levs).map(([k, x]) => [k, str(x)])) } }));
  }, [meta]);
  // remember only the owner's own choices; prices always come fresh
  useEffect(() => {
    const own = (x) => ({ capital: x.capital, keep_free: x.keep_free, leverage: x.leverage });
    save({ strategy: calcKey, picks: { ...own(forms.picks), table: forms.picks.table }, saturday: { ...own(forms.saturday), size_mode: forms.saturday.size_mode }, mtplan: { ...own(forms.mtplan), slot: forms.mtplan.slot, wing: forms.mtplan.wing, wing_pct: forms.mtplan.wing_pct, wing_rule_v1: true },
      solo: { capital: forms.solo.capital, keep_free: forms.solo.keep_free, trade: forms.solo.trade, levs2: forms.solo.levs }, page: page.current });
  }, [strategy, calcKey, forms]);

  // the open trade: asked once on arrival (it opens on that tab), then refreshed while that tab is in front
  const openFirst = useRef(true);
  useEffect(() => {
    let dead = false;
    const get = async () => {
      try {
        const r = (await api.get("/lot-calculator/open-trade")).data;
        if (dead) return;
        setOpen(r);
        if (openFirst.current && r.active && !asked) setStrategy("open");
        if (!r.active) setStrategy((x) => (x === "open" ? "saturday" : x));
        openFirst.current = false;
      } catch { /* the regular calculator still works */ }
    };
    get();
    const t = setInterval(() => { if (strategy === "open" && document.visibilityState === "visible") get(); }, POLL_MS);
    return () => { dead = true; clearInterval(t); };
  }, [strategy]); // eslint-disable-line react-hooks/exhaustive-deps

  // live BTC price, strikes and premiums from Delta
  const liveSeq = useRef(0);
  const fetchLive = async (strat) => {
    const id = ++liveSeq.current; setBusy(true);
    try {
      const r = (await api.get("/lot-calculator/live", { params: { strategy: strat } })).data;
      if (id !== liveSeq.current) return;
      setQuote((s) => ({ ...s, [strat]: r }));
      setForms((s) => ({ ...s, [strat]: { ...s[strat], ...(r.price ? { price: r2(r.price) } : {}),
        ...(r.ok ? { put: r2(r.put), call: r2(r.call), ...(strat === "saturday" ? { put_wing: r2(r.put_wing), call_wing: r2(r.call_wing) } : {}) } : {}) } }));
    } catch (e) { if (id === liveSeq.current) setQuote((s) => ({ ...s, [strat]: { ok: false, note: `Delta did not answer: ${errText(e)}` } })); }
    if (id === liveSeq.current) setBusy(false);
  };
  useEffect(() => {
    if (!live || strategy === "open" || strategy === "mtplan" || strategy === "solo" || strategy === "closing") return undefined;
    fetchLive(strategy);
    const t = setInterval(() => { if (document.visibilityState === "visible") fetchLive(strategy); }, POLL_MS);
    return () => { clearInterval(t); liveSeq.current += 1; };
  }, [live, strategy]); // eslint-disable-line react-hooks/exhaustive-deps

  // Saturday Fly: no trade in a volatile week (the practice bot's own reading)
  const vol = quote.saturday?.vol;
  const sizeBody = calcKey === "picks" ? { size_table: Object.fromEntries(Object.entries(f.table || TABLE).map(([k, v]) => [k, num(v) ?? 100])) } : {};
  const sizeKey = JSON.stringify(sizeBody);
  // the arithmetic is the server's (one tested implementation); typing is debounced
  const calcSeq = useRef(0);
  useEffect(() => {
    if (strategy === "open" || strategy === "mtplan" || strategy === "solo" || strategy === "closing") return undefined;
    const id = ++calcSeq.current;
    const body = { strategy, capital: num(f.capital), keep_free: keep, leverage: num(f.leverage), price: num(f.price), put: num(f.put), call: num(f.call), put_wing: num(f.put_wing), call_wing: num(f.call_wing), ...sizeBody,
      ...(nearLive ? { strike: q.strike, put_wing_strike: q.put_wing_strike, call_wing_strike: q.call_wing_strike } : {}), ...(live && q?.ok ? { put_bid: q.put_bid, call_bid: q.call_bid } : {}) };
    const t = setTimeout(async () => {
      try { const r = (await api.post("/lot-calculator/calc", body)).data; if (id === calcSeq.current) { setRes(r); setErr(null); } }
      catch (e) { if (id === calcSeq.current) setErr(errText(e)); }
    }, 180);
    return () => clearTimeout(t);
  }, [strategy, f, keep, live, q, nearLive, sizeKey]); // eslint-disable-line react-hooks/exhaustive-deps

  const sat = calcKey === "saturday";
  const levs = [...new Set([...(meta?.leverages || [1, 2, 3, 5, 10, 15, 20, 25]), ...(num(f.leverage) ? [num(f.leverage)] : [])])].sort((a, b) => a - b).map((x) => ({ value: String(x), label: `${x}x` }));
  const ok = res?.ok && res.strategy === calcKey;
  const strikeOf = { put: q?.strike, call: q?.strike, put_wing: q?.put_wing_strike, call_wing: q?.call_wing_strike };
  const bidOf = { put: q?.put_bid, call: q?.call_bid };
  return (
    <div className="space-y-3" data-testid="lot-calculator">
      <PageHead title="Lot Calculator" sub="Lots, capital, SL and target for one trade, by Delta's margin rule. It only calculates: no order is placed."
        right={<Seg testid="calc-strategy" value={strategy} onChange={setStrategy} options={[...(open?.active ? [["open", "My open trade"]] : []), ["picks", "Option Picks"], ["saturday", "Saturday Fly"], ...(PLAN_ON ? [["mtplan", "Market Plan"]] : []), ["solo", ONE]]} />} />
      {strategy === "open" && open?.active && <OpenTrade t={open} onSaved={setOpen} />}
      {PLAN_ON && strategy === "mtplan" && <MtPlanCalc v={forms.mtplan} setV={(fn) => setForms((s) => ({ ...s, mtplan: fn(s.mtplan) }))} levs={levs} />}
      {strategy === "solo" && <SoloCalc v={forms.solo} setV={(fn) => setForms((s) => ({ ...s, solo: fn(s.solo) }))} asked={askedTrade} page={meta?.sizes?.solo} />}
      {strategy === "picks" && <ClosingCalc Chart={Payoff} WhatIf={WhatIf} />}
      <div className={`grid gap-3 xl:grid-cols-[330px_minmax(0,1fr)] ${strategy === "open" || strategy === "mtplan" || strategy === "solo" || strategy === "picks" ? "hidden" : ""}`}>
        {/* ---------------- left: the few numbers the owner changes */}
        <div className="space-y-3">
          <Card title="Your numbers" testid="calc-inputs">
            <div className="grid grid-cols-2 gap-x-3 gap-y-2.5">
              <Field label="Capital ($)"><NumIn data-testid="calc-capital" value={f.capital} onChange={set("capital")} /></Field>
              <Field label="Keep free ($)">
                <NumIn data-testid="calc-keep" value={f.keep_free} placeholder={r2(keep)} onChange={set("keep_free")} />
                <div className="mt-1 flex gap-1" data-testid="calc-keep-quick">
                  {[0, 10, 20].map((x) => { const v = x === 10 ? "" : r2((num(f.capital) || 0) * x / 100); const on = f.keep_free === v || (x !== 10 && f.keep_free !== "" && num(f.keep_free) === num(v));
                    return <button key={x} type="button" onClick={() => setForms((s) => ({ ...s, [calcKey]: { ...s[calcKey], keep_free: v } }))}
                      className={`rounded-sm border px-1.5 py-0.5 font-mono text-[12px] ${on ? "border-amber-400/60 bg-amber-500/15 text-amber-300" : "border-line text-slate-400 hover:text-slate-100"}`}>{x}%</button>; })}
                </div></Field>
              <Field label="Leverage"><Select data-testid="calc-leverage" value={String(f.leverage)} onChange={set("leverage")} options={levs} /></Field>
              <Field label="BTC price ($)" hint={live ? "live from Delta" : "typed by you"}><NumIn data-testid="calc-price" value={f.price} onChange={set("price", true)} /></Field>
            </div>
          </Card>
          <Card title="Premium of each leg" sub="$ per 1 BTC" testid="calc-premiums"
            right={<span className={`inline-flex items-center gap-1.5 font-mono text-[12px] ${live ? "text-teal-300" : "text-amber-300"}`} data-testid="calc-live-state">
              <span className={`h-1.5 w-1.5 rounded-full ${live ? (busy ? "animate-pulse bg-teal-300" : "bg-teal-300") : "bg-amber-300"}`} />{live ? `LIVE${q?.fetched_ist ? ` ${q.fetched_ist}` : ""}` : "MANUAL"}</span>}>
            <div className="grid grid-cols-2 gap-x-3 gap-y-2.5">
              {LEGS[calcKey].map(([k, label]) => (
                <Field key={k} label={label} hint={[strikeOf[k] && nearLive ? `strike ${n(strikeOf[k], 0)}` : null, bidOf[k] != null && live ? `bid $${n(bidOf[k], 1)}` : null].filter(Boolean).join(" · ") || undefined}>
                  <NumIn data-testid={`calc-${k}`} value={f[k]} onChange={set(k, true)} /></Field>))}
            </div>
            <div className="mt-3 flex items-center justify-between gap-2">
              <span className="min-w-0 text-[12px] leading-snug text-slate-500" data-testid="calc-expiry">{live ? (q?.expiry_label ? [`Expiry ${q.expiry_label}`, untilEntry(q.hours_to_entry, q.entry_label)].filter(Boolean).join(" · ") : "Fetching from Delta…") : "You typed a price: live update is paused."}</span>
              {live ? <Btn tone="ghost" data-testid="calc-refresh" disabled={busy} onClick={() => fetchLive(calcKey)}>Refresh</Btn> : <Btn data-testid="calc-go-live" onClick={() => setLive(true)}>Back to live</Btn>}
            </div>
            {live && q && !q.ok && q.note && <Note tone="amber" className="mt-2">{q.note}</Note>}
            {live && q?.ok && q.hours_to_entry >= 1 && <p className="mt-2 text-[12px] leading-snug text-amber-200/80" data-testid="calc-early">Premiums now are higher than they will be at the entry time. Check again then.</p>}
          </Card>
          {calcKey === "picks" && <PremiumLevels pr={res?.strategy === "picks" ? res.premium : null} skip={res?.strategy === "picks" && res.skip} putMin={res?.put_min} early={live && q?.ok && q.hours_to_entry > 0.25} table={f.table || TABLE}
            setTable={(k, v) => setForms((s) => ({ ...s, picks: { ...s.picks, table: { ...(s.picks.table || TABLE), [k]: v } } }))} reset={() => setForms((s) => ({ ...s, picks: { ...s.picks, table: TABLE } }))} />}
          {calcKey === "saturday" && <VolSize vol={vol} />}
        </div>
        {/* ---------------- right: the answer */}
        <div className="min-w-0 space-y-3">
          {err && <Note tone="red">Could not calculate: {err}</Note>}
          {res?.warnings?.map((w) => <Note key={w.text} tone={w.level === "red" ? "red" : "amber"}>{w.text}</Note>)}
          {!ok ? (
            <Card><Empty>{live && !q ? "Getting the BTC price and the premiums from Delta…" : res?.missing?.length ? `Still needed: ${res.missing.join(", ")}.` : res && !res.ok ? "This capital does not buy 1 lot at this leverage." : "Calculating…"}</Empty></Card>
          ) : (
            <>
              <div className="grid grid-cols-2 gap-2 md:grid-cols-3 2xl:grid-cols-6" data-testid="calc-summary">
                <Tile testid="calc-lots" label="Lots per leg" value={n(res.lots, 0)} sub={res.size_share < 1 ? `${n(res.size_share * 100, 0)}% of ${n(res.lots_full, 0)} · ${res.btc.toFixed(3)} BTC a leg` : `${res.btc.toFixed(3)} BTC on each of ${res.legs.length} legs`} cls="text-amber-300" />
                <Tile label="Capital used" value={usd(res.capital_used)} sub={`${usd(res.capital_left)} left free`} />
                <Tile label={sat ? "Net credit" : "Premium received"} value={usd(res.credit)} sub={`${pct(res.credit / res.capital, 2)} of the capital`} cls="text-teal-300" />
                {sat
                  ? <Tile testid="calc-sl" label="Breakeven at expiry (BTC)" value={`${n(res.breakeven[0], 0)} · ${n(res.breakeven[1], 0)}`} sub="ends inside: a profit · outside: a loss" />
                  : <Tile testid="calc-sl" label="SL price (2× premium)" value={`${usd(res.legs[0].sl_price, 0)} · ${usd(res.legs[1].sl_price, 0)}`} sub="put · call, each on its own" />}
                {sat
                  ? <Tile testid="calc-loss" label="Largest loss (at or beyond a wing)" value={signedUsd(res.far_wing_loss)} sub={`${pct(res.far_wing_loss / res.capital)} of the capital · no stop: the wings cap it`} cls="text-red-300" />
                  : <Tile testid="calc-loss" label="Loss if SL is hit" value={signedUsd(res.worst)} cls="text-red-300"
                      sub={`both legs · put ${signedUsd(res.legs[0].sl_loss, 0)} · call ${signedUsd(res.legs[1].sl_loss, 0)}`} />}
                <Tile testid="calc-target" label="Profit at target" value={signedUsd(res.best)} sub={`${pct(res.best / res.capital)} · hold to expiry`} cls="text-teal-300" />
              </div>
              <WhatIf key={calcKey} res={res} />
              {sat && <Note tone="slate">{res.sl_note}</Note>}
              <Card title="Profit or loss by where BTC ends at expiry" testid="calc-chart-card"
                sub="Move the pointer over the chart">
                <Payoff res={res} />
              </Card>
              {live && q?.ok && <TimeChart title="Premiums and result over time (predicted, from the live marks)" req={{ strategy: calcKey, price: num(f.price), capital: num(f.capital), leverage: num(f.leverage), expiry: q.expiry, qty: res.btc, stop_mult: calcKey === "saturday" ? 0 : 2, stop_scope: calcKey === "saturday" ? "all" : "leg", take: 0,
                legs: res.legs.map((l) => ({ key: l.key, type: l.label.toLowerCase().includes("put") ? "P" : "C", strike: l.strike, qty_sign: l.side === "SELL" ? -1 : 1, mark: l.premium, entry: l.premium })) }} />}
              <Card title={sat ? "The four legs" : "The two legs"} pad={false} sub={`${res.leverage}x · Delta blocks $${n(res.margin_per_btc, 0)} per 1 BTC sold${sat ? " · no stop: held to Saturday 17:30" : ""}`}><LegsTable res={res} /></Card>
              <Card title={sat ? "What can happen at expiry" : "If SL or target is hit"} pad={false}><Scenarios res={res} /></Card>
              <Expand label="How it is calculated" testid="calc-how">
                <ul className="list-disc space-y-1 pl-5 text-[13px] leading-relaxed text-slate-400">
                  <li>Capital that can be used = capital − capital kept free. {sat ? "All four legs get the same number of lots; the wings are paid in full." : "Half goes to each leg, with the same number of lots on both."} Lots are rounded down (1 lot = 0.001 BTC).</li>
                  <li>A sold leg needs BTC price ÷ leverage for every 1 BTC, plus the fee for opening and closing. This matched the “Funds req.” on seven Delta order tickets of 4 Dec 2026 to the cent.</li>
                  <li>{res.sl_note}</li>
                  <li>{res.target_note}</li>
                  {sat && <li>Not known from the tickets: whether Delta lowers the margin of the sold legs once the wings are bought. The calculator assumes it does not, so the lot count is on the safe side.</li>}
                  <li>{sat ? "Fees" : "The SL loss includes 1% slippage and fees"} ({pct(res.fee_rate, 2)} of position value per side, capped at {pct(res.fee_cap)} of the premium, plus {pct(res.gst, 0)} GST).{sat ? " Paid on entry and at the 17:30 settlement." : " A fast move can fill a real stop worse."}</li>
                </ul>
              </Expand>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
