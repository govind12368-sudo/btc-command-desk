import React, { Suspense, lazy, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { Card, Empty } from "@/components/desk/ui";
import { MtfStrip } from "@/components/desk/charts";
import { loadPage } from "@/components/desk/PageError";
import { timeLeft } from "@/components/desk/DeskTools";
import { useFetch } from "@/hooks/useFetch";
import { n, signedUsd } from "@/lib/fmt";
import { ONE } from "@/lib/names";

// The Dashboard's charts (owner, 23 Dec 2026: "smart, advanced, showing charts"). Server: backend/homeviz.py (admin only) and /candles, /home.
// They show what the bots and the pages already have: nothing here decides or places anything.
const DashPrice = lazy(loadPage(() => import("@/components/desk/DashPrice")));

// One colour per strategy, the same in every chart (checked for colour blindness, every pair). Money is always green or red with its sign.
export const S = {
  solo: { name: ONE, short: "Plan", color: "#f3e0b5", to: "/solo-plan" }, picks: { name: "Option Picks", short: "Picks", color: "#38bdf8", to: "/option-picks" },
  fly: { name: "Saturday Fly", short: "Fly", color: "#8b5cf6", to: "/saturday-sl2x" }, elite: { name: "Elite 4 Edge", short: "Elite", color: "#f7b21f", to: "/elite-4-edge" },
  flush: { name: "Flush Short", short: "Flush", color: "#c2703d", to: "/flush-short" },
};
const KEYS = Object.keys(S);
const UP = "#2fcb84", DOWN = "#ff5f6d", GRID = "#232933", AXIS = "#6c7581";
const MONO = "JetBrains Mono, monospace";
const tone = (v) => (v > 0 ? "text-teal-300" : v < 0 ? "text-red-300" : "text-slate-200");
const inIst = (ts, o) => new Date(ts * 1000).toLocaleString("en-GB", { timeZone: "Asia/Kolkata", ...o });
const hm = (ts) => inIst(ts, { hour: "2-digit", minute: "2-digit" });
const dayKey = (ts) => new Date((ts + 19800) * 1000).toISOString().slice(0, 10);
const TABS = "flex rounded-md border border-line p-0.5";
const tabCls = (on) => `rounded px-2 py-0.5 font-mono text-[12px] ${on ? "bg-amber-500/15 text-amber-200" : "text-slate-400 hover:text-slate-100"}`;

export function Tabs({ items, value, onChange, label }) {
  return <div className={TABS} role="tablist" aria-label={label}>{items.map(([k, l]) => <button key={k} type="button" role="tab" aria-selected={value === k} onClick={() => onChange(k)} className={tabCls(value === k)}>{l}</button>)}</div>;
}

export function useWidth(first = 600) {
  const ref = useRef(null);
  const [w, setW] = useState(first), seen = useRef({});
  useEffect(() => {                                     // every render on purpose: a chart that waited for its data gets its box later than the first render
    if (ref.current === seen.current.el) return;
    seen.current.o?.disconnect();
    seen.current = { el: ref.current };
    if (!ref.current) return;
    seen.current.o = new ResizeObserver(([e]) => setW(Math.max(240, Math.round(e.contentRect.width))));
    seen.current.o.observe(ref.current);
  });
  useEffect(() => () => seen.current.o?.disconnect(), []);
  return [ref, w];
}

export function useNow(skewFrom, every = 1000) {
  const skew = useRef(0);
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => { if (skewFrom) skew.current = skewFrom - Date.now() / 1000; }, [skewFrom]);
  useEffect(() => { const i = setInterval(() => setNow(Date.now() / 1000 + skew.current), every); return () => clearInterval(i); }, [every]);
  return now;
}

// ---------------------------------------------------------------- 1. price chart
const TFS = [["15m", "15m"], ["1h", "1h"], ["4h", "4h"], ["1d", "1D"]];
const STEP = { "15m": 900, "1h": 3600, "4h": 14400, "1d": 86400 };

/** viz: the admin's chart data, or null for a user (then no trade marks and no lines). */
export function PriceCard({ m, s, viz }) {
  const [tf, setTf] = useState("1h");
  const [showMarks, setShowMarks] = useState(true);
  const { data, error } = useFetch(`/candles?tf=${tf}`, 20000, { topic: null });
  const { data: h1 } = useFetch("/candles?tf=1h", 60000, { topic: null });
  const q = s?.quote?.last != null ? s.quote : m?.quote || {};
  const live = s?.price || q.last || m?.btc;
  const day = useMemo(() => {
    const b = (h1?.bars || []).slice(-24);
    return b.length ? { chg: live && b[0].o ? live / b[0].o - 1 : null, high: Math.max(live || 0, ...b.map((x) => x.h)), low: Math.min(live || Infinity, ...b.map((x) => x.l)) } : {};
  }, [h1, live]);
  const step = STEP[tf];
  const marks = useMemo(() => {
    if (!viz || !showMarks) return [];
    const out = [], bin = (t) => Math.floor((t + (tf === "1d" ? 0 : 19800 % step)) / step), same = new Map();
    for (const t of viz.trades) {
      if (bin(t.in) === bin(t.out)) {                                  // opened and closed inside one candle: one dot with the result
        const k = `${t.s}:${bin(t.in)}`, v = same.get(k) || { t: t.in, kind: "day", color: S[t.s].color, net: 0, s: t.s };
        v.net += t.net; same.set(k, v);
      } else {
        out.push({ t: t.in, kind: "in", color: S[t.s].color, text: "" }, { t: t.out, kind: "out", color: S[t.s].color, text: signedUsd(t.net, 0) });
      }
    }
    for (const v of same.values()) out.push({ ...v, text: signedUsd(v.net, 0) });
    for (const o of viz.open) if (o.in) out.push({ t: o.in, kind: "in", color: S[o.s]?.color || "#fff", text: `${S[o.s]?.short || ""} open` });
    return out;
  }, [viz, showMarks, tf, step]);
  const lines = useMemo(() => (viz?.open || []).flatMap((o) => {
    const c = S[o.s]?.color || "#fff";
    if (o.levels) return [["entry", "entry"], ["stop", "stop"], ["target", "target"]].filter(([k]) => o.levels[k]).map(([k, l]) => ({ price: o.levels[k], color: k === "stop" ? DOWN : k === "target" ? UP : c, title: l, dash: k !== "entry" }));
    if (!o.graph) return [];
    const sold = [...new Set((o.legs || []).filter((l) => l.side === "SELL").map((l) => l.k))];
    return [...sold.map((k) => ({ price: k, color: c, title: "sold" })), ...o.graph.breakeven.map((k) => ({ price: k, color: c, title: "B/E", dash: true }))];
  }), [viz]);
  return (
    <Card testid="dash-chart" className="dash-fill h-full" pad={false}>
      <div className="flex flex-wrap items-end gap-x-5 gap-y-2 px-3 pt-3">
        <div>
          <div className="font-mono text-[12px] text-slate-500">BTCUSD · Delta India</div>
          <div className="flex items-baseline gap-2.5"><span className="font-mono text-[28px] font-bold leading-none text-slate-50" data-testid="dash-last">{live ? n(live, 1) : "—"}</span>
            {day.chg != null && <span className={`font-mono text-[14px] font-semibold ${tone(day.chg)}`}>{day.chg >= 0 ? "▲ +" : "▼ −"}{Math.abs(day.chg * 100).toFixed(2)}%</span>}</div>
        </div>
        {day.high != null && live && (
          <div className="min-w-[150px] flex-1 sm:max-w-[230px]" title="Where the price is between the lowest and highest of the last 24 hours">
            <div className="flex justify-between font-mono text-[12px] text-slate-500"><span>{n(day.low, 0)}</span><span>24 h</span><span>{n(day.high, 0)}</span></div>
            <div className="relative mt-1 h-1 rounded-full bg-line2"><span className="absolute top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-panel bg-amber-400" style={{ left: `${Math.max(0, Math.min(1, (live - day.low) / (day.high - day.low || 1))) * 100}%` }} /></div>
          </div>
        )}
        <div className="hidden xl:block"><MtfStrip rows={m?.mtf?.rows || s?.mtf?.rows} /></div>
        <div className="ml-auto flex items-center gap-2">
          {viz && <button type="button" aria-pressed={showMarks} onClick={() => setShowMarks(!showMarks)} className={`rounded-md border px-2 py-1 text-[12px] ${showMarks ? "border-amber-500/40 text-amber-200" : "border-line text-slate-400"}`}>Trades</button>}
          <Tabs items={TFS} value={tf} onChange={setTf} label="Candle size" />
        </div>
      </div>
      <div className="relative min-h-[400px] flex-1 px-1 pt-2">
        {error && !data ? <div className="grid h-[400px] place-items-center text-[13.5px] text-slate-400">The chart could not load. It tries again by itself.</div> : !data?.bars?.length ? <div className="grid h-[400px] place-items-center text-[13px] text-slate-500">Loading candles…</div> : (
          <Suspense fallback={<div className="grid h-[400px] place-items-center text-[13px] text-slate-500">Loading the chart…</div>}><div className="absolute inset-x-1 bottom-0 top-2"><DashPrice bars={data.bars} tf={data.tf || tf} step={step} live={live} marks={marks} lines={lines} /></div></Suspense>
        )}
      </div>
      <div className="flex flex-wrap gap-x-3 gap-y-1 px-3 pb-2 text-[12px] text-slate-500">
        <span><i className="mr-1 inline-block h-0.5 w-3 align-middle" style={{ background: "#f7b21f" }} />EMA 20</span><span><i className="mr-1 inline-block h-0.5 w-3 align-middle" style={{ background: "#9099a5" }} />EMA 50</span>
        {viz && showMarks && KEYS.filter((k) => viz.trades.some((t) => t.s === k) || viz.open.some((o) => o.s === k)).map((k) => <span key={k}><i className="mr-1 inline-block h-2 w-2 rounded-full align-middle" style={{ background: S[k].color }} />{S[k].name}</span>)}
        {viz && showMarks && <span>arrow: entry, dot: result (practice)</span>}
      </div>
    </Card>
  );
}

// ---------------------------------------------------------------- 2. market type gauge
const ZONES = [["Down", -0.3, -0.05, DOWN], ["Range", -0.05, 0.05, "#f7b21f"], ["Up", 0.05, 0.3, UP]];
const polar = (v, r, cx, cy) => { const f = Math.max(0, Math.min(1, (v + 0.3) / 0.6)), t = Math.PI * (1 - f); return [cx + r * Math.cos(t), cy - r * Math.sin(t)]; };
const arc = (a, b, r, cx, cy) => { const [x1, y1] = polar(a, r, cx, cy), [x2, y2] = polar(b, r, cx, cy); return `M${x1} ${y1}A${r} ${r} 0 0 1 ${x2} ${y2}`; };

export function MarketGauge({ m }) {
  const chg = m?.chg30, type = m?.type, base = m?.btc_30d, btc = m?.btc;
  const color = (ZONES.find(([z]) => z === type) || [])[3] || AXIS;
  const cx = 130, cy = 118, r = 96;
  const [nx, ny] = polar(chg ?? 0, 74, cx, cy);
  // the price at which the type changes, against BTC's price 30 days ago (that price moves on every day, so the line moves a little too)
  const next = !base || !btc || !type ? null : type === "Down" ? [["Range", base * 0.95, "above"]] : type === "Up" ? [["Range", base * 1.05, "below"]] : [["Up", base * 1.05, "above"], ["Down", base * 0.95, "below"]];
  return (
    <Card title="Market type" sub="BTC over 30 days" testid="dash-gauge">
      <svg viewBox="0 0 260 140" className="mx-auto block w-full max-w-[300px]" role="img" aria-label={`Market type ${type || "unknown"}, BTC ${chg == null ? "" : `${(chg * 100).toFixed(1)}% over 30 days`}`}>
        {ZONES.map(([z, a, b, c]) => <path key={z} d={arc(a + 0.004, b - 0.004, r, cx, cy)} fill="none" stroke={c} strokeOpacity={z === type ? 1 : 0.22} strokeWidth="13" />)}
        {[[-0.05, "−5%"], [0.05, "+5%"]].map(([v, l]) => { const [x, y] = polar(v, r + 15, cx, cy); return <text key={l} x={x} y={y + 3} textAnchor="middle" fontSize="10" fill={AXIS} fontFamily={MONO}>{l}</text>; })}
        <text x={cx - r} y={cy + 16} textAnchor="middle" fontSize="11" fill={type === "Down" ? DOWN : AXIS}>Down</text>
        <text x={cx + r} y={cy + 16} textAnchor="middle" fontSize="11" fill={type === "Up" ? UP : AXIS}>Up</text>
        {chg != null && <><line x1={cx} y1={cy} x2={nx} y2={ny} stroke="#e8ebef" strokeWidth="2.5" strokeLinecap="round" style={{ transition: "all .6s ease-out" }} /><circle cx={cx} cy={cy} r="5" fill="#e8ebef" /></>}
      </svg>
      <div className="-mt-1 text-center"><span className="text-[20px] font-bold" style={{ color }}>{type || "Waiting"}</span>{chg != null && <span className="ml-2 font-mono text-[16px] text-slate-200">{chg >= 0 ? "+" : "−"}{Math.abs(chg * 100).toFixed(1)}%</span>}</div>
      {next && <div className="mt-2 space-y-0.5 border-t border-line pt-2 text-center text-[13px] text-slate-400">{next.map(([z, p, w]) => <div key={z}>{z} {w} <b className="font-mono font-semibold text-slate-200">${n(p, 0)}</b> <span className="font-mono text-slate-500">({p >= btc ? "+" : "−"}{Math.abs((p / btc - 1) * 100).toFixed(1)}%)</span></div>)}</div>}
    </Card>
  );
}

// ---------------------------------------------------------------- 5. open trade, or the next one
let payoffNo = 0;
/** Profit at expiry against BTC's price. lines: extra marks [{x, label, color}]. H: height. */
export function Payoff({ g, btc, lines = [], H = 150 }) {
  const [id] = useState(() => `po${(payoffNo += 1)}`);
  const [ref, w] = useWidth(330);
  const [hx, setHx] = useState(null);
  const T = lines.length ? 22 : 12, B = 20;
  const xs = g.points.map((p) => p[0]), ys = g.points.map((p) => p[1]);
  const x0 = xs[0], x1 = xs[xs.length - 1], hi = Math.max(...ys, 0), lo = Math.max(Math.min(...ys, 0), -2.2 * Math.max(hi, 1));   // a very deep loss side is cut so the profit side stays readable
  const X = (v) => ((v - x0) / (x1 - x0)) * w, Y = (v) => T + ((hi - v) / (hi - lo || 1)) * (H - T - B);
  const at = (v) => { for (let i = 1; i < g.points.length; i++) { const [a, va] = g.points[i - 1], [b, vb] = g.points[i]; if (v <= b) return va + ((v - a) * (vb - va)) / (b - a || 1); } return ys[ys.length - 1]; };
  const path = g.points.map(([a, v], i) => `${i ? "L" : "M"}${X(a)} ${Y(v)}`).join("");
  const area = `${path}L${w} ${Y(0)}L0 ${Y(0)}Z`;
  const p = hx ?? Math.max(x0, Math.min(x1, btc || x0)), v = at(p);
  return (
    <div ref={ref} onMouseLeave={() => setHx(null)} onMouseMove={(e) => { const r = ref.current.getBoundingClientRect(); setHx(x0 + ((e.clientX - r.left) / r.width) * (x1 - x0)); }}>
      <div className="flex justify-between font-mono text-[12px]"><span className="text-slate-400">{hx == null ? "If BTC settles where it is now" : `If BTC settles at ${n(p, 0)}`}</span><b className={tone(v)}>{signedUsd(v, 0)}</b></div>
      <svg width={w} height={H} className="block overflow-hidden" role="img" aria-label="Profit at expiry against BTC's price, before fees">
        <defs><clipPath id={`${id}u`}><rect x="0" y="0" width={w} height={Y(0)} /></clipPath><clipPath id={`${id}d`}><rect x="0" y={Y(0)} width={w} height={Math.max(0, H - B - Y(0))} /></clipPath></defs>
        <path d={area} fill={UP} fillOpacity="0.16" clipPath={`url(#${id}u)`} /><path d={area} fill={DOWN} fillOpacity="0.16" clipPath={`url(#${id}d)`} />
        <line x1="0" x2={w} y1={Y(0)} y2={Y(0)} stroke="#4d555f" />
        <path d={path} fill="none" stroke={UP} strokeWidth="2" clipPath={`url(#${id}u)`} /><path d={path} fill="none" stroke={DOWN} strokeWidth="2" clipPath={`url(#${id}d)`} />
        {g.breakeven.map((b) => <g key={b}><line x1={X(b)} x2={X(b)} y1={Y(0) - 4} y2={H - B} stroke={AXIS} strokeDasharray="2 3" /><text x={Math.max(20, Math.min(w - 20, X(b)))} y={H - 6} textAnchor="middle" fontSize="10.5" fill="#9099a5" fontFamily={MONO}>{n(b, 0)}</text></g>)}
        {lines.filter((l) => l.x > x0 && l.x < x1).map((l) => <g key={l.label + l.x}><line x1={X(l.x)} x2={X(l.x)} y1={T - 8} y2={H - B} stroke={l.color} strokeWidth="1" strokeDasharray="5 3" /><text x={Math.max(24, Math.min(w - 24, X(l.x)))} y={10} textAnchor="middle" fontSize="10.5" fill={l.color} fontFamily={MONO}>{l.label}</text></g>)}
        <line x1={X(p)} x2={X(p)} y1={T - 6} y2={H - B} stroke="#f0a000" strokeWidth="1.5" /><circle cx={X(p)} cy={Math.min(H - B, Y(v))} r="4.5" fill="#f0a000" stroke="#11151b" strokeWidth="2" />
      </svg>
    </div>
  );
}

export function TradePanel({ viz, btc, now }) {
  const [i, setI] = useState(0);
  const open = viz.open, o = open[Math.min(i, open.length - 1)], nx = viz.coming.find((x) => x.ts > now);
  if (!o) {
    return (
      <Card title="Open trade" sub="practice" testid="dash-trade">
        <p className="text-[13.5px] text-slate-400">No trade is open.</p>
        {nx && (
          <Link to={nx.to || "/strategy-board"} className="mt-3 block border-l-2 pl-3" style={{ borderColor: S[nx.s]?.color }}>
            <div className="text-[13px] text-slate-400">Next entry</div>
            <div className="text-[15px] font-semibold text-slate-100">{nx.name}</div>
            <div className="font-mono text-[30px] font-bold leading-tight text-slate-50">{timeLeft(nx.ts - now)}</div>
            <div className="text-[13px] text-slate-400">{nx.day} {nx.time}{nx.trade ? `, ${nx.trade} if BTC stays here` : ""}</div>
          </Link>
        )}
      </Card>
    );
  }
  const legs = o.legs || [], g = o.graph;
  const nearest = g?.breakeven?.length && btc ? g.breakeven.reduce((a, b) => (Math.abs(b - btc) < Math.abs(a - btc) ? b : a)) : null;
  return (
    <Card title="Open trade" sub="practice" testid="dash-trade" right={open.length > 1 ? <Tabs items={open.map((x, k) => [k, S[x.s]?.short || x.name])} value={Math.min(i, open.length - 1)} onChange={setI} label="Open trades" /> : null}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0"><Link to={o.to} className="text-[14px] font-semibold" style={{ color: S[o.s]?.color }}>{o.name}</Link><div className="text-[13px] leading-snug text-slate-400">{o.title}</div></div>
        <div className="shrink-0 text-right"><div className={`font-mono text-[22px] font-bold leading-none ${tone(o.pnl)}`}>{o.pnl == null ? "—" : signedUsd(o.pnl, 0)}</div><div className="mt-1 text-[12px] text-slate-500">now</div></div>
      </div>
      {g && <div className="mt-2"><Payoff g={g} btc={btc} /></div>}
      <dl className="mt-2 grid grid-cols-3 gap-2 border-t border-line pt-2 text-[12px] text-slate-500">
        <div><dt>{o.levels ? "Entry" : "Premium"}</dt><dd className="font-mono text-[13.5px] text-slate-100">{o.levels ? n(o.levels.entry, 1) : o.credit == null ? "—" : `$${n(o.credit, 0)}`}</dd></div>
        <div><dt>{o.levels ? "Stop" : "To break-even"}</dt><dd className="font-mono text-[13.5px] text-slate-100">{o.levels ? n(o.levels.stop, 1) : nearest == null ? "—" : `$${n(Math.abs(nearest - btc), 0)}`}</dd></div>
        <div><dt>{o.levels ? "Target" : o.end_word === "buy back" ? "Buy back in" : "Settles in"}</dt><dd className="font-mono text-[13.5px] text-slate-100">{o.levels ? n(o.levels.target, 1) : o.end ? timeLeft(o.end - now) : "—"}</dd></div>
      </dl>
      {legs.some((l) => l.stop) && <div className="mt-2 text-[12px] text-slate-400">{legs.filter((l) => l.stop).map((l) => `${l.type === "P" ? "Put" : "Call"} stop $${n(l.stop, 1)}`).join(", ")}</div>}
      {g && <div className="mt-1 text-[12px] text-slate-500">Graph: held to expiry, before fees.</div>}
    </Card>
  );
}

// ---------------------------------------------------------------- 3. timeline
export function Timeline({ t, now }) {
  const [hot, setHot] = useState(null);
  const pos = (v) => ((v - t.from) / (t.to - t.from)) * 100;
  const lanes = ["solo", "picks", "fly", ...["elite", "flush"].filter((k) => t.blocks.some((b) => b.s === k))];
  const ticks = [];
  for (let k = Math.ceil((t.from + 19800) / 10800) * 10800 - 19800; k < t.to; k += 10800) ticks.push(k);
  const WORD = { done: "closed", open: "open now", next: "expected" };
  return (
    <Card title="Strategy timeline" sub="12 hours back, 24 hours ahead · India time · practice" testid="dash-timeline"
      right={<span className="hidden items-center gap-3 text-[12px] text-slate-400 sm:flex"><span><i className="mr-1 inline-block h-2 w-4 rounded-sm bg-slate-600 align-middle" />closed</span><span><i className="mr-1 inline-block h-2 w-4 rounded-sm bg-slate-200 align-middle" />open</span><span><i className="mr-1 inline-block h-2 w-4 rounded-sm border border-dashed border-slate-300 align-middle" />expected</span></span>}>
      <div className="grid grid-cols-[84px_minmax(0,1fr)] gap-x-2 sm:grid-cols-[120px_minmax(0,1fr)]">
        <div>{lanes.map((k) => <Link key={k} to={S[k].to} className="flex h-8 items-center gap-1.5 truncate text-[13px] text-slate-200"><i className="h-2 w-2 shrink-0 rounded-full" style={{ background: S[k].color }} /><span className="truncate">{S[k].name}</span></Link>)}</div>
        <div className="relative">
          {ticks.map((k) => <span key={k} className={`absolute bottom-5 top-0 w-px ${hm(k) === "00:00" ? "bg-line2" : "bg-line/60"}`} style={{ left: `${pos(k)}%` }} />)}
          {lanes.map((k) => (
            <div key={k} className="relative h-8 border-b border-line/60">
              {t.blocks.filter((b) => b.s === k).map((b, i) => {
                const c = S[k].color, w = Math.max(0, pos(b.b) - pos(b.a));
                return <button type="button" key={i} aria-label={`${S[k].name} ${WORD[b.state]} ${hm(b.from)} to ${hm(b.to)}`} onMouseEnter={() => setHot({ ...b, i })} onMouseLeave={() => setHot(null)} onFocus={() => setHot({ ...b, i })} onBlur={() => setHot(null)}
                  className={`absolute top-1.5 h-5 rounded-sm ${b.state === "next" ? "border border-dashed" : ""}`} style={{ left: `${pos(b.a)}%`, width: `max(7px, ${w}%)`, background: b.state === "next" ? `${c}22` : b.state === "done" ? `${c}66` : c, borderColor: c }} />;
              })}
            </div>
          ))}
          <div className="relative h-5">{ticks.map((k) => <span key={k} className={`absolute top-1 -translate-x-1/2 font-mono text-[12px] text-slate-500 ${(k + 19800) % 21600 ? "hidden md:inline" : ""}`} style={{ left: `${Math.max(2, Math.min(97, pos(k)))}%` }}>{hm(k) === "00:00" ? inIst(k, { day: "numeric", month: "short" }) : hm(k)}</span>)}</div>
          <span className="pointer-events-none absolute bottom-5 top-0 w-0.5 bg-amber-400" style={{ left: `${Math.min(100, pos(now))}%` }}><b className="absolute -top-0 left-1 rounded-sm bg-amber-400 px-1 font-mono text-[12px] font-semibold text-black">{hm(now)}</b></span>
        </div>
      </div>
      <div className="mt-1 min-h-[20px] text-[13px] text-slate-400" aria-live="polite">
        {hot ? <><b style={{ color: S[hot.s].color }}>{S[hot.s].name}</b> {hot.label !== S[hot.s].name ? `${hot.label}, ` : ""}{WORD[hot.state]}, {inIst(hot.from, { weekday: "short" })} {hm(hot.from)} to {hm(hot.to)}{hot.net != null && <b className={`ml-2 font-mono ${tone(hot.net)}`}>{signedUsd(hot.net)}</b>}</>
          : (() => { const nx = t.blocks.filter((b) => b.state === "next" && b.from > now).sort((a, b) => a.from - b.from)[0]; return nx ? <>Next: <b className="text-slate-200">{S[nx.s].name}</b> at {hm(nx.from)}, in <span className="font-mono text-slate-200">{timeLeft(nx.from - now)}</span></> : "Nothing expected in the next 24 hours."; })()}
      </div>
    </Card>
  );
}

// ---------------------------------------------------------------- 4. profit curve
/** Running results of the trades closed since `from`. Pure. */
export function runCurve(trades, from, to) {
  let v = 0, peak = 0, drop = 0, wins = 0;
  const pts = [[from, 0]];
  const rows = trades.filter((t) => t.out >= from);
  for (const t of rows) { v += t.net; wins += t.net > 0 ? 1 : 0; peak = Math.max(peak, v); drop = Math.max(drop, peak - v); pts.push([t.out, v]); }
  pts.push([to, v]);
  return { pts, net: v, drop, wins, trades: rows.length };
}

export function ProfitCurve({ trades, capital, now }) {
  const [range, setRange] = useState("30"), [unit, setUnit] = useState("usd"), [off, setOff] = useState({}), [hx, setHx] = useState(null);
  const [ref, w] = useWidth(600);
  const to = Math.floor(now / 60) * 60;
  const keys = KEYS.filter((k) => trades.some((t) => t.s === k));
  const g = useMemo(() => {
    const on = keys.filter((k) => !off[k]);
    const from = range === "all" ? Math.min(...trades.map((t) => t.out), to) - 43200 : to - Number(range) * 86400;
    const one = (list, cap) => runCurve(unit === "pct" ? list.map((t) => ({ ...t, net: cap ? (t.net / cap) * 100 : 0 })) : list, from, to);
    const capAll = on.reduce((a, k) => a + (capital?.[k] || 0), 0);
    return { from, total: one(trades.filter((t) => on.includes(t.s)), capAll), each: on.map((k) => ({ k, ...one(trades.filter((t) => t.s === k), capital?.[k]) })) };
  }, [trades, capital, range, unit, off, to]); // eslint-disable-line react-hooks/exhaustive-deps
  const fmt = (v, d = 0) => (unit === "pct" ? `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(1)}%` : signedUsd(v, d));
  const H = 230, R = 58, T = 10, B = 20, all = [g.total, ...g.each].flatMap((c) => c.pts.map((p) => p[1]));
  let lo = Math.min(0, ...all), hi = Math.max(0, ...all); const pad = (hi - lo || 1) * 0.08; hi += pad; lo -= lo < 0 ? pad : 0;
  const X = (t) => ((t - g.from) / (to - g.from)) * (w - R), Y = (v) => T + ((hi - v) / (hi - lo || 1)) * (H - T - B);
  const step = (pts) => pts.map(([t, v], i) => (i ? `H${X(t).toFixed(1)}V${Y(v).toFixed(1)}` : `M${X(t).toFixed(1)} ${Y(v).toFixed(1)}`)).join("");
  const at = (pts, t) => { let v = 0; for (const p of pts) { if (p[0] > t) break; v = p[1]; } return v; };
  const today = trades.filter((t) => dayKey(t.out) === dayKey(now) && !off[t.s]).reduce((a, t) => a + t.net, 0);
  const tick = (() => { const raw = (hi - lo) / 5, p = 10 ** Math.floor(Math.log10(raw || 1)), m = [1, 2, 5, 10].find((k) => k * p >= raw) * p; const o = []; for (let v = Math.ceil(lo / m) * m; v <= hi; v += m) o.push(v); return o; })();
  const line = step(g.total.pts);
  return (
    <Card title="Practice profit" sub="closed trades, after fees" testid="dash-curve"
      right={<><Tabs items={[["usd", "$"], ["pct", "%"]]} value={unit} onChange={setUnit} label="Unit" /><Tabs items={[["7", "7d"], ["30", "30d"], ["all", "All"]]} value={range} onChange={setRange} label="Period" /></>}>
      {!trades.length ? <Empty>No practice trade has closed yet.</Empty> : <>
        <dl className="grid grid-cols-2 gap-x-3 gap-y-2 sm:grid-cols-4">
          {[["Total", fmt(g.total.net), tone(g.total.net)], ["Today", signedUsd(today, 0), tone(today)], ["Won", g.total.trades ? `${Math.round((g.total.wins / g.total.trades) * 100)}%` : "—", "text-slate-100", `${g.total.wins} of ${g.total.trades}`], ["Largest drop", g.total.drop ? fmt(-g.total.drop) : "0", "text-slate-100", "from a peak"]].map(([l, v, c, s]) => (
            <div key={l}><dt className="text-[12px] text-slate-500">{l}</dt><dd className={`font-mono text-[18px] font-bold leading-tight ${c}`}>{v}</dd>{s && <dd className="text-[12px] text-slate-500">{s}</dd>}</div>))}
        </dl>
        <div ref={ref} className="relative mt-2" onMouseLeave={() => setHx(null)} onMouseMove={(e) => { const r = ref.current.getBoundingClientRect(); const x = e.clientX - r.left; setHx(x <= w - R ? g.from + (x / (w - R)) * (to - g.from) : null); }}>
          <svg width={w} height={H} className="block" role="img" aria-label="Practice profit by strategy over time">
            <defs><linearGradient id="pc-fill" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="#e8ebef" stopOpacity="0.14" /><stop offset="1" stopColor="#e8ebef" stopOpacity="0" /></linearGradient></defs>
            {tick.map((v) => <g key={v}><line x1="0" x2={w - R} y1={Y(v)} y2={Y(v)} stroke={Math.abs(v) < 1e-9 ? "#4d555f" : GRID} /><text x={w - R + 6} y={Y(v) + 3.5} fontSize="10.5" fill={AXIS} fontFamily={MONO}>{fmt(v)}</text></g>)}
            <path d={`${line}V${Y(0)}H0Z`} fill="url(#pc-fill)" />
            {g.each.map((c) => <path key={c.k} d={step(c.pts)} fill="none" stroke={S[c.k].color} strokeWidth="1.5" strokeLinejoin="round" />)}
            <path d={line} fill="none" stroke="#e8ebef" strokeWidth="2.5" strokeLinejoin="round" />
            {hx && <line x1={X(hx)} x2={X(hx)} y1={T} y2={H - B} stroke="#9099a5" strokeDasharray="2 3" />}
            {[0, 0.5, 1].map((f) => <text key={f} x={f * (w - R)} y={H - 5} textAnchor={f === 0 ? "start" : f === 1 ? "end" : "middle"} fontSize="10.5" fill={AXIS} fontFamily={MONO}>{inIst(g.from + f * (to - g.from), { day: "numeric", month: "short" })}</text>)}
          </svg>
          {hx && <div className="pointer-events-none absolute top-1 z-10 rounded-md border border-line2 bg-chrome/95 px-2.5 py-1.5 text-[12px] leading-snug shadow-xl" style={{ left: X(hx), transform: X(hx) > w * 0.55 ? "translateX(calc(-100% - 10px))" : "translateX(10px)" }}>
            <div className="text-slate-400">{inIst(hx, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}</div>
            <div className="flex justify-between gap-4 text-slate-100"><span>Total</span><b className="font-mono">{fmt(at(g.total.pts, hx))}</b></div>
            {g.each.map((c) => <div key={c.k} className="flex justify-between gap-4 text-slate-300"><span><i className="mr-1.5 inline-block h-2 w-2 rounded-full" style={{ background: S[c.k].color }} />{S[c.k].name}</span><span className="font-mono">{fmt(at(c.pts, hx))}</span></div>)}
          </div>}
        </div>
        <div className="mt-1 flex flex-wrap gap-1.5" role="group" aria-label="Strategies in the chart">
          <span className="flex items-center gap-1.5 px-1 text-[12px] text-slate-100"><i className="h-0.5 w-3.5 bg-slate-100" />Total</span>
          {keys.map((k) => { const c = g.each.find((x) => x.k === k); return <button key={k} type="button" aria-pressed={!off[k]} onClick={() => setOff({ ...off, [k]: !off[k] })} className={`flex items-center gap-1.5 rounded-sm border border-line px-1.5 py-0.5 text-[12px] ${off[k] ? "text-slate-500 line-through" : "text-slate-300 hover:border-line2"}`}><i className="h-2 w-2 rounded-full" style={{ background: off[k] ? "#373d46" : S[k].color }} />{S[k].name}{c && <span className={`font-mono ${tone(c.net)}`}>{fmt(c.net)}</span>}</button>; })}
        </div>
        <p className="mt-2 text-[12px] leading-snug text-slate-500">Practice sizes differ: {keys.map((k) => `${S[k].name} $${n(capital?.[k] || 0, 0)}`).join(", ")}. Use % to compare them on their own capital.</p>
      </>}
    </Card>
  );
}

// ---------------------------------------------------------------- 6. calendar
export function PnlCalendar({ trades, now }) {
  const byDay = useMemo(() => { const m = {}; for (const t of trades) { const k = dayKey(t.out); (m[k] = m[k] || { net: 0, rows: [] }).net += t.net; m[k].rows.push(t); } return m; }, [trades]);
  const today = dayKey(now), first = Object.keys(byDay).sort()[0]?.slice(0, 7) || today.slice(0, 7);
  const [ym, setYm] = useState(today.slice(0, 7)), [sel, setSel] = useState(null);
  const [y, mo] = ym.split("-").map(Number);
  const move = (d) => { const x = new Date(Date.UTC(y, mo - 1 + d, 1)); setYm(x.toISOString().slice(0, 7)); setSel(null); };
  const lead = (new Date(Date.UTC(y, mo - 1, 1)).getUTCDay() + 6) % 7, days = new Date(Date.UTC(y, mo, 0)).getUTCDate();
  const cells = Array.from({ length: days }, (_, i) => `${ym}-${String(i + 1).padStart(2, "0")}`);
  const inMonth = cells.map((c) => byDay[c]).filter(Boolean), max = Math.max(1, ...inMonth.map((d) => Math.abs(d.net)));
  const total = inMonth.reduce((a, d) => a + d.net, 0), green = inMonth.filter((d) => d.net > 0).length;
  const lastDay = cells.filter((c) => byDay[c]).pop(), show = sel || lastDay, d = byDay[show];
  const short = (v) => (Math.abs(v) < 0.5 ? "0" : Math.abs(v) >= 1000 ? `${v < 0 ? "−" : "+"}${(Math.abs(v) / 1000).toFixed(1)}k` : `${v < 0 ? "−" : "+"}${n(Math.abs(v), 0)}`);
  const nav = "grid h-6 w-6 place-items-center rounded-sm border border-line text-slate-400 hover:text-slate-100 disabled:opacity-30";
  return (
    <Card title="Profit calendar" sub="practice, $" testid="dash-calendar" right={<><button type="button" aria-label="Previous month" disabled={ym <= first} onClick={() => move(-1)} className={nav}><ChevronLeft size={14} /></button><span className="min-w-[74px] text-center text-[13px] text-slate-200">{new Date(Date.UTC(y, mo - 1, 1)).toLocaleString("en-GB", { month: "short", year: "numeric", timeZone: "UTC" })}</span><button type="button" aria-label="Next month" disabled={ym >= today.slice(0, 7)} onClick={() => move(1)} className={nav}><ChevronRight size={14} /></button></>}>
      <div className="grid grid-cols-7 gap-1">
        {["M", "T", "W", "T", "F", "S", "S"].map((x, i) => <span key={i} className="text-center text-[12px] text-slate-500">{x}</span>)}
        {Array.from({ length: lead }, (_, i) => <span key={`e${i}`} />)}
        {cells.map((c) => { const v = byDay[c], a = v ? 0.14 + 0.5 * Math.sqrt(Math.abs(v.net) / max) : 0; return (
          <button key={c} type="button" disabled={!v} onClick={() => setSel(c)} aria-label={v ? `${c}: ${signedUsd(v.net)}, ${v.rows.length} trades` : `${c}: no trade closed`}
            className={`flex h-[38px] flex-col items-center justify-center rounded-sm border ${show === c && v ? "border-slate-200" : c === today ? "border-amber-400/70" : "border-transparent"} ${v ? "" : "bg-panel2/50"}`}
            style={v ? { background: `rgba(${v.net >= 0 ? "47,203,132" : "255,95,109"},${a})` } : undefined}>
            <span className={`text-[12px] leading-none ${v ? "text-slate-200" : "text-slate-500"}`}>{Number(c.slice(8))}</span>{v && <span className="mt-0.5 font-mono text-[12px] font-semibold leading-none text-slate-50">{short(v.net)}</span>}
          </button>); })}
      </div>
      <div className="mt-2 flex justify-between border-t border-line pt-2 text-[13px] text-slate-400"><span>Month <b className={`font-mono ${tone(total)}`}>{signedUsd(total, 0)}</b></span><span>{green} green, {inMonth.length - green} red days</span></div>
      {d && <div className="mt-2" data-testid="dash-calendar-day"><div className="text-[12px] text-slate-400">{new Date(`${show}T00:00:00Z`).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" })}</div>
        <ul className="mt-1 max-h-[92px] space-y-0.5 overflow-y-auto scroll-thin">{d.rows.map((t, i) => <li key={i} className="flex items-center justify-between gap-2 text-[13px]"><span className="truncate text-slate-300"><i className="mr-1.5 inline-block h-2 w-2 rounded-full" style={{ background: S[t.s].color }} />{S[t.s].name} <span className="text-slate-500">{hm(t.in)} to {hm(t.out)}</span></span><b className={`font-mono ${tone(t.net)}`}>{signedUsd(t.net)}</b></li>)}</ul></div>}
    </Card>
  );
}
