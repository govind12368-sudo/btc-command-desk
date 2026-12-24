import React, { useEffect, useMemo, useRef, useState } from "react";
import { Card, Empty } from "@/components/desk/ui";
import { S, useWidth } from "@/components/desk/DashCharts";
import { timeLeft } from "@/components/desk/DeskTools";
import { n, signedUsd } from "@/lib/fmt";

// The pages' own charts (owner, 24 Dec 2026: "make these pages like the BTC Dashboard: smart, visual, easy"). One main picture per page, made from the
// data that page already has. They only show: nothing here decides, saves or places anything. Money is green or red with its sign; a strategy keeps its colour.
export const UP = "#2fcb84", DOWN = "#ff5f6d", AMBER = "#f0a000", INK = "#e8ebef", GRID = "#232933", AXIS = "#7b8490";
export const MONO = "JetBrains Mono, monospace";
export const tone = (v) => (v > 0 ? "text-teal-300" : v < 0 ? "text-red-300" : "text-slate-200");
export const inIst = (ts, o) => new Date(ts * 1000).toLocaleString("en-GB", { timeZone: "Asia/Kolkata", ...o });
export const hm = (ts) => inIst(ts, { hour: "2-digit", minute: "2-digit" });
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export const short = (v) => { const a = Math.abs(v), s = v < 0 ? "−" : "+"; return a < 0.5 ? "0" : a >= 10000 ? `${s}${Math.round(a / 1000)}k` : a >= 1000 ? `${s}${(a / 1000).toFixed(1)}k` : `${s}${n(a, 0)}`; };
const heat = (v, max) => `rgba(${v >= 0 ? "47,203,132" : "255,95,109"},${0.14 + 0.62 * Math.sqrt(Math.min(1, Math.abs(v) / (max || 1)))})`;
const dayText = (d) => new Date(`${d}T00:00:00Z`).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });

/** A big figure with a small label under or over it. */
export function Fig({ label, value, cls = "text-slate-50", sub }) {
  return <div className="min-w-0"><dt className="text-[11px] text-slate-500">{label}</dt><dd className={`truncate font-mono text-[18px] font-bold leading-tight ${cls}`}>{value}</dd>{sub && <dd className="text-[11px] leading-snug text-slate-500">{sub}</dd>}</div>;
}

// ---------------------------------------------------------------- payoff of option legs held to expiry (the same rule as backend homeviz.payoff)
/** legs: [{side, type: "P"|"C", k, price, qty}], price per BTC, qty in BTC. Before fees. */
export function payoffOf(legs, spot) {
  const L = (legs || []).filter((x) => x.k && x.price != null && x.qty);
  if (!L.length || !spot) return null;
  const at = (s) => L.reduce((v, x) => { const w = x.type === "P" ? Math.max(0, x.k - s) : Math.max(0, s - x.k); return v + (x.side === "SELL" ? x.price - w : w - x.price) * x.qty; }, 0);
  const ks = [...new Set(L.map((x) => x.k))].sort((a, b) => a - b), credit = L.reduce((a, x) => a + (x.side === "SELL" ? 1 : -1) * x.price, 0);
  const room = Math.max(3 * Math.abs(credit), 0.012 * spot), lo = Math.min(ks[0] - room, spot - 0.25 * room), hi = Math.max(ks[ks.length - 1] + room, spot + 0.25 * room);
  const points = [lo, ...ks, hi].map((s) => [s, at(s)]), breakeven = [];
  for (let i = 1; i < points.length; i += 1) { const [a, va] = points[i - 1], [b, vb] = points[i]; if (va < 0 !== vb < 0 && va !== vb) breakeven.push(Math.round(a + ((0 - va) * (b - a)) / (vb - va))); }
  return { at, points, breakeven, best: Math.max(...points.map((p) => p[1])), credit: L.reduce((a, x) => a + (x.side === "SELL" ? 1 : -1) * x.price * x.qty, 0) };
}

// ---------------------------------------------------------------- countdown ring
export function Countdown({ ts, now, span = 86400, color = AMBER, label, sub, size = 132 }) {
  const left = Math.max(0, ts - now), r = size / 2 - 7, c = 2 * Math.PI * r, f = Math.max(0, Math.min(1, 1 - left / span));
  return (
    <div className="relative shrink-0" style={{ width: size, height: size }} role="timer" aria-label={`${label || ""} in ${timeLeft(left)}`}>
      <svg width={size} height={size} aria-hidden="true"><circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={GRID} strokeWidth="7" />
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={color} strokeWidth="7" strokeLinecap="round" strokeDasharray={`${f * c} ${c}`} transform={`rotate(-90 ${size / 2} ${size / 2})`} /></svg>
      <div className="absolute inset-0 grid place-content-center text-center"><div className="font-mono text-[19px] font-bold leading-none text-slate-50">{timeLeft(left)}</div>{sub && <div className="mx-auto mt-1 max-w-[88px] text-[11px] leading-tight text-slate-400">{sub}</div>}</div>
    </div>
  );
}

// ---------------------------------------------------------------- growth curve
/** points: [[label, value]], oldest first. drop: also draw the fall from the last peak (never for users: owner's rule). */
export function Growth({ title, sub, points, start = 0, drop = false, color = "#38bdf8", height = 190, testid, right }) {
  const [ref, w] = useWidth(600), [ix, setIx] = useState(null);
  const g = useMemo(() => { let pk = start; return points.map(([t, v]) => { pk = Math.max(pk, v); return { t, v, d: v - pk }; }); }, [points, start]);
  if (g.length < 2) return <Card title={title} sub={sub} testid={testid}><Empty>The curve appears after two closed trades.</Empty></Card>;
  const R = 62, T = 8, DH = drop ? 46 : 0, B = 18, H = height + DH, vs = g.map((p) => p.v), hi0 = Math.max(start, ...vs), lo0 = Math.min(start, ...vs), pad = (hi0 - lo0 || 1) * 0.07, hi = hi0 + pad, lo = lo0 - (lo0 < start ? pad : 0);
  const X = (i) => (i / (g.length - 1)) * (w - R), Y = (v) => T + ((hi - v) / (hi - lo || 1)) * (height - T - B), worst = Math.min(-1e-9, ...g.map((p) => p.d)), DY = (d) => height + 4 + (d / worst) * (DH - 8);
  const path = g.map((p, i) => `${i ? "L" : "M"}${X(i).toFixed(1)} ${Y(p.v).toFixed(1)}`).join(""), p = g[ix ?? g.length - 1], id = `gr${testid || "x"}`;
  const step = (() => { const raw = (hi - lo) / 4, e = 10 ** Math.floor(Math.log10(raw || 1)), m = [1, 2, 2.5, 5, 10].find((k) => k * e >= raw) * e, o = []; for (let v = Math.ceil(lo / m) * m; v <= hi; v += m) o.push(v); return o; })();
  return (
    <Card title={title} sub={sub} testid={testid} right={right}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 text-[12px]"><span className="text-slate-400">{p.t}</span><span className="font-mono"><b className="text-[17px] text-slate-50">${n(p.v, 0)}</b> <span className={tone(p.v - start)}>{signedUsd(p.v - start, 0)}</span>{drop && p.d < -0.5 && <span className="ml-2 text-red-300">{signedUsd(p.d, 0)} from the peak</span>}</span></div>
      <div ref={ref} className="mt-1" onMouseLeave={() => setIx(null)} onMouseMove={(e) => { const r = ref.current.getBoundingClientRect(); setIx(Math.max(0, Math.min(g.length - 1, Math.round(((e.clientX - r.left) / (w - R)) * (g.length - 1))))); }}>
        <svg width={w} height={H} className="block" role="img" aria-label={`${title}: from ${n(start, 0)} to ${n(vs[vs.length - 1], 0)} dollars`}>
          <defs><linearGradient id={id} x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor={color} stopOpacity="0.3" /><stop offset="1" stopColor={color} stopOpacity="0" /></linearGradient></defs>
          {step.map((v) => <g key={v}><line x1="0" x2={w - R} y1={Y(v)} y2={Y(v)} stroke={GRID} /><text x={w - R + 6} y={Y(v) + 3.5} fontSize="10.5" fill={AXIS} fontFamily={MONO}>${Math.abs(v) >= 10000 ? `${n(v / 1000, 0)}k` : n(v, 0)}</text></g>)}
          <path d={`${path}V${height - B}H0Z`} fill={`url(#${id})`} /><path d={path} fill="none" stroke={color} strokeWidth="2" strokeLinejoin="round" />
          {start > lo && <line x1="0" x2={w - R} y1={Y(start)} y2={Y(start)} stroke="#5b6470" strokeDasharray="4 4" />}
          {drop && <><path d={`M0 ${height + 4}${g.map((q, i) => `L${X(i).toFixed(1)} ${DY(q.d).toFixed(1)}`).join("")}L${w - R} ${height + 4}Z`} fill={DOWN} fillOpacity="0.35" /><text x={w - R + 6} y={height + 14} fontSize="10.5" fill={AXIS}>drop</text><text x={w - R + 6} y={H - 4} fontSize="10.5" fill={DOWN} fontFamily={MONO}>{short(worst)}</text></>}
          {ix != null && <><line x1={X(ix)} x2={X(ix)} y1={T} y2={H} stroke="#9099a5" strokeDasharray="2 3" /><circle cx={X(ix)} cy={Y(p.v)} r="4" fill={color} stroke="#11151b" strokeWidth="2" /></>}
          <text x="0" y={height - 4} fontSize="10.5" fill={AXIS} fontFamily={MONO}>{g[0].t}</text><text x={w - R} y={height - 4} fontSize="10.5" fill={AXIS} fontFamily={MONO} textAnchor="end">{g[g.length - 1].t}</text>
        </svg>
      </div>
    </Card>
  );
}

// ---------------------------------------------------------------- month map: a row per year, a square per month
/** months: [{month: "2024-01", net, trades, win_rate}] */
export function MonthMap({ title = "Every month", sub, months, testid = "month-map" }) {
  const [sel, setSel] = useState(null);
  const by = Object.fromEntries(months.map((m) => [m.month, m])), years = [...new Set(months.map((m) => m.month.slice(0, 4)))].sort(), max = Math.max(1, ...months.map((m) => Math.abs(m.net)));
  const last = months.map((m) => m.month).sort().pop(), d = by[sel] || by[last], green = months.filter((m) => m.net > 0).length;
  return (
    <Card title={title} sub={sub} testid={testid} right={<span className="text-[11.5px] text-slate-400"><b className="text-slate-100">{green}</b> of {months.length} months in profit</span>}>
      <div className="overflow-x-auto scroll-thin"><div className="grid min-w-[500px] grid-cols-[34px_repeat(12,minmax(0,1fr))_46px] gap-1">
        <span />{MON.map((m) => <span key={m} className="text-center text-[10.5px] text-slate-500">{m}</span>)}<span className="text-right text-[10.5px] text-slate-500">Year</span>
        {years.map((y) => { const tot = months.filter((m) => m.month.startsWith(y)).reduce((a, m) => a + m.net, 0); return (
          <React.Fragment key={y}><span className="self-center font-mono text-[11px] text-slate-400">{y}</span>
            {MON.map((_, i) => { const k = `${y}-${String(i + 1).padStart(2, "0")}`, m = by[k]; return m ? (
              <button key={k} type="button" onMouseEnter={() => setSel(k)} onFocus={() => setSel(k)} onClick={() => setSel(k)} aria-label={`${MON[i]} ${y}: ${signedUsd(m.net, 0)}`} className={`h-9 rounded-sm font-mono text-[10.5px] font-semibold text-slate-50 outline-none ring-1 ${d === m ? "ring-slate-100" : "ring-transparent"}`} style={{ background: heat(m.net, max) }}>{short(m.net)}</button>) : <span key={k} className="h-9 rounded-sm bg-panel2/40" />; })}
            <span className={`self-center text-right font-mono text-[11.5px] font-semibold ${tone(tot)}`}>{short(tot)}</span></React.Fragment>); })}
      </div></div>
      {d && <div className="mt-2 border-t border-line pt-2 text-[12px] text-slate-400" aria-live="polite">{MON[Number(d.month.slice(5)) - 1]} {d.month.slice(0, 4)}: <b className={`font-mono ${tone(d.net)}`}>{signedUsd(d.net, 0)}</b>{d.trades != null && <>, {d.trades} trade{d.trades === 1 ? "" : "s"}</>}{d.win_rate != null && <>, {Math.round(d.win_rate * 100)}% won</>}</div>}
    </Card>
  );
}

// ---------------------------------------------------------------- wall of trades: a square per trade, a row per year
/** items: [{day: "2024-01-06", net, text}] oldest first */
export function TradeWall({ title, sub, items, testid = "trade-wall" }) {
  const [sel, setSel] = useState(null);
  const years = [...new Set(items.map((x) => x.day.slice(0, 4)))], max = Math.max(1, ...items.map((x) => Math.abs(x.net))), d = items[sel ?? items.length - 1];
  let streak = 0; for (let i = items.length - 1; i >= 0 && items[i].net > 0 === items[items.length - 1].net > 0; i -= 1) streak += 1;
  return (
    <Card title={title} sub={sub} testid={testid} right={<span className="text-[11.5px] text-slate-400">last {streak} in a row {items[items.length - 1]?.net > 0 ? "won" : "lost"}</span>}>
      <div className="space-y-2">{years.map((y) => { const row = items.map((x, i) => [x, i]).filter(([x]) => x.day.startsWith(y)), won = row.filter(([x]) => x.net > 0).length; return (
        <div key={y} className="grid grid-cols-[34px_minmax(0,1fr)_40px] items-center gap-2">
          <span className="font-mono text-[11px] text-slate-400">{y}</span>
          <div className="grid gap-[3px]" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(13px, 1fr))" }}>{row.map(([x, i]) => <button key={x.day} type="button" onMouseEnter={() => setSel(i)} onFocus={() => setSel(i)} onClick={() => setSel(i)} aria-label={`${x.day}: ${signedUsd(x.net, 0)}`} className={`aspect-square w-full max-w-[22px] rounded-[3px] outline-none ring-1 ${d === x ? "ring-slate-100" : "ring-transparent"}`} style={{ background: heat(x.net, max) }} />)}</div>
          <span className="text-right font-mono text-[11.5px] text-slate-200">{Math.round((won / row.length) * 100)}%</span>
        </div>); })}</div>
      {d && <div className="mt-2 flex flex-wrap justify-between gap-x-4 border-t border-line pt-2 text-[12px] text-slate-400" aria-live="polite"><span>{dayText(d.day)}: <b className={`font-mono ${tone(d.net)}`}>{signedUsd(d.net, 0)}</b>{d.text ? `. ${d.text}` : ""}</span><span className="text-slate-500">% = won that year</span></div>}
    </Card>
  );
}

// ---------------------------------------------------------------- bars, one per trade
/** items: [{key, net, text}] oldest first */
export function TradeBars({ items, height = 120, fmt = (v) => signedUsd(v, 2), testid = "trade-bars" }) {
  const [ref, w] = useWidth(400), [ix, setIx] = useState(null);
  if (!items.length) return <Empty>No closed trade yet.</Empty>;
  const hi = Math.max(0, ...items.map((x) => x.net)), lo = Math.min(0, ...items.map((x) => x.net)), H = height, Y = (v) => 6 + ((hi - v) / (hi - lo || 1)) * (H - 12), bw = Math.min(34, w / items.length), d = items[ix ?? items.length - 1];
  return (
    <div ref={ref} data-testid={testid}>
      <svg width={w} height={H} className="block" role="img" aria-label="Result of each trade" onMouseLeave={() => setIx(null)}>
        <line x1="0" x2={w} y1={Y(0)} y2={Y(0)} stroke="#4d555f" />
        {items.map((x, i) => <g key={x.key} onMouseEnter={() => setIx(i)}><rect x={i * bw} y="0" width={bw} height={H} fill={d === x ? "#ffffff" : "transparent"} fillOpacity="0.05" /><rect x={i * bw + bw * 0.16} y={Math.min(Y(0), Y(x.net))} width={bw * 0.68} height={Math.max(2, Math.abs(Y(x.net) - Y(0)))} rx="2" fill={x.net >= 0 ? UP : DOWN} fillOpacity={d === x ? 1 : 0.75} /></g>)}
      </svg>
      <div className="mt-1 text-[12px] leading-snug text-slate-400" aria-live="polite">{d.text} <b className={`font-mono ${tone(d.net)}`}>{fmt(d.net)}</b></div>
    </div>
  );
}

// ---------------------------------------------------------------- horizontal price or percent ruler with coloured zones
/** zones: [{to, color, name, sub}] from the left; the last one has no `to`. value: the marker. */
export function Ruler({ zones, value, min, max, fmt = (v) => n(v, 0), label = "BTC now", active }) {
  const P = (v) => Math.max(0, Math.min(100, ((v - min) / (max - min)) * 100));
  let from = min;
  return (
    <div className="pt-7">
      <div className="relative">
        <div className="flex h-11 overflow-hidden rounded-md">{zones.map((z, i) => { const a = from, b = z.to ?? max; from = b; const on = active ? active === z.name : value >= a && (value < b || i === zones.length - 1); return (
          <div key={z.name} className="grid min-w-0 place-content-center border-r border-chrome px-1 text-center last:border-0" style={{ width: `${P(b) - P(a)}%`, background: `${z.color}${on ? "40" : "14"}`, boxShadow: on ? `inset 0 -3px 0 ${z.color}` : undefined }}>
            <span className="truncate text-[12.5px] font-semibold leading-tight" style={{ color: on ? z.color : "#7b8490" }}>{z.name}</span>{z.sub && <span className={`truncate text-[11px] leading-tight ${on ? "text-slate-100" : "text-slate-500"}`}>{z.sub}</span>}
          </div>); })}</div>
        <span className="pointer-events-none absolute -top-6 bottom-0 w-0.5 bg-slate-50" style={{ left: `${P(value)}%`, transition: "left .6s ease-out" }}><b className={`absolute top-0 whitespace-nowrap rounded-sm bg-slate-50 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-black ${P(value) > 60 ? "right-0" : "left-0"}`}>{label} {fmt(value)}</b></span>
      </div>
      <div className="relative h-5">{zones.filter((z) => z.to != null).map((z) => <span key={z.to} className="absolute top-1 -translate-x-1/2 font-mono text-[11px] text-slate-400" style={{ left: `${Math.max(7, Math.min(93, P(z.to)))}%` }}>{fmt(z.to)}</span>)}</div>
    </div>
  );
}

// ---------------------------------------------------------------- fuel gauge: how much of a limit is used
export function Fuel({ label, used, limit, text, color, sub }) {
  const f = limit ? Math.max(0, Math.min(1, used / limit)) : 0, c = color || (f > 0.8 ? DOWN : f > 0.5 ? AMBER : UP), N = 20;
  return (
    <div><div className="mb-1 flex items-baseline justify-between gap-2 text-[12px]"><span className="truncate text-slate-200">{label}</span><span className="shrink-0 font-mono text-slate-300">{text}</span></div>
      <div className="flex gap-[3px]" role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(f * 100)}>{Array.from({ length: N }, (_, i) => <i key={i} className="h-3 flex-1 rounded-[2px]" style={{ background: i < Math.ceil(f * N - 1e-9) ? c : GRID }} />)}</div>
      {sub && <div className="mt-1 text-[11px] text-slate-500">{sub}</div>}</div>
  );
}

// ---------------------------------------------------------------- half-circle meter from a loss limit to a target
export function DayMeter({ value, loss, target, size = 230 }) {
  const cx = size / 2, cy = size / 2 + 4, r = size / 2 - 16, zero = loss / (loss + target), pos = Math.max(0, Math.min(1, (value + loss) / (loss + target)));
  const pt = (f, rr = r) => { const a = Math.PI * (1 - f); return [cx + rr * Math.cos(a), cy - rr * Math.sin(a)]; }, arc = (a, b) => { const [x0, y0] = pt(a), [x1, y1] = pt(b); return `M${x0} ${y0}A${r} ${r} 0 0 1 ${x1} ${y1}`; }, [nx, ny] = pt(pos, r - 14), [zx, zy] = pt(zero, r + 12);
  return (
    <svg viewBox={`0 0 ${size} ${cy + 22}`} className="mx-auto block w-full max-w-[260px]" role="img" aria-label={`Today ${signedUsd(value, 0)}, loss limit ${signedUsd(-loss, 0)}, target ${signedUsd(target, 0)}`}>
      <path d={arc(0, zero - 0.006)} fill="none" stroke={DOWN} strokeOpacity="0.25" strokeWidth="13" /><path d={arc(zero + 0.006, 1)} fill="none" stroke={UP} strokeOpacity="0.25" strokeWidth="13" />
      {Math.abs(pos - zero) > 0.004 && <path d={arc(Math.min(zero, pos), Math.max(zero, pos))} fill="none" stroke={value < 0 ? DOWN : UP} strokeWidth="13" />}
      <text x={zx} y={zy + 3} textAnchor="middle" fontSize="11" fill={AXIS} fontFamily={MONO}>0</text>
      <text x="2" y={cy + 17} textAnchor="start" fontSize="11" fill={DOWN} fontFamily={MONO}>{signedUsd(-loss, 0)}</text><text x={size - 2} y={cy + 17} textAnchor="end" fontSize="11" fill={UP} fontFamily={MONO}>{signedUsd(target, 0)}</text>
      <line x1={cx} y1={cy} x2={nx} y2={ny} stroke={INK} strokeWidth="2.5" strokeLinecap="round" /><circle cx={cx} cy={cy} r="5" fill={INK} />
    </svg>
  );
}

// ---------------------------------------------------------------- Strategy Board: the 24-hour dial
/** arcs: [{s, name, from, to, state: "open"|"next"}] on India's clock. */
export function DayDial({ arcs, now, next }) {
  const Z = 290, c = Z / 2, lanes = ["solo", "picks", "fly"], R = (k) => 116 - lanes.indexOf(k) * 17;
  const ang = (ts) => (((ts + 19800) % 86400) / 86400) * 2 * Math.PI - Math.PI / 2, pt = (a, r) => [c + r * Math.cos(a), c + r * Math.sin(a)];
  const arc = (x) => { const r = R(x.s), len = Math.max(600, Math.min(86000, x.to - x.from)), a = ang(x.from), b = a + (len / 86400) * 2 * Math.PI, [x0, y0] = pt(a, r), [x1, y1] = pt(b, r); return `M${x0} ${y0}A${r} ${r} 0 ${len > 43200 ? 1 : 0} 1 ${x1} ${y1}`; };
  const [hx, hy] = pt(ang(now), 124), [ix, iy] = pt(ang(now), 68);
  return (
    <svg viewBox={`0 0 ${Z} ${Z}`} className="mx-auto block w-full max-w-[290px]" role="img" aria-label="When each strategy trades on a 24-hour clock, India time">
      {lanes.map((k) => <circle key={k} cx={c} cy={c} r={R(k)} fill="none" stroke={GRID} strokeWidth="11" />)}
      {[0, 3, 6, 9, 12, 15, 18, 21].map((h) => { const a = (h / 24) * 2 * Math.PI - Math.PI / 2, [x, y] = pt(a, 134); return h % 6 ? null : <text key={h} x={x} y={y + 3.5} textAnchor="middle" fontSize="10.5" fill={AXIS} fontFamily={MONO}>{String(h).padStart(2, "0")}</text>; })}
      {arcs.map((x, i) => <path key={i} d={arc(x)} fill="none" stroke={S[x.s].color} strokeWidth="11" strokeOpacity={x.state === "open" ? 1 : 0.5} strokeLinecap="butt"><title>{`${x.name}: ${hm(x.from)} to ${hm(x.to)}${x.state === "open" ? ", running" : ", expected"}`}</title></path>)}
      <line x1={ix} y1={iy} x2={hx} y2={hy} stroke={AMBER} strokeWidth="2.5" strokeLinecap="round" /><circle cx={hx} cy={hy} r="4" fill={AMBER} />
      <text x={c} y={c - 12} textAnchor="middle" fontSize="25" fontWeight="700" fill={INK} fontFamily={MONO}>{hm(now)}</text>
      {next && <><text x={c} y={c + 8} textAnchor="middle" fontSize="11" fill={S[next.s]?.color || AXIS}>{next.name}</text><text x={c} y={c + 26} textAnchor="middle" fontSize="13" fontWeight="600" fill={INK} fontFamily={MONO}>in {timeLeft(next.ts - now)}</text></>}
    </svg>
  );
}

// ---------------------------------------------------------------- Live Market
export function Depth({ book, last }) {
  const [ref, w] = useWidth(560), [hx, setHx] = useState(null);
  if (!book?.bids?.length || !book?.asks?.length) return <Empty>The order book is not available right now.</Empty>;
  const cum = (rows) => { let q = 0; return rows.map(([p, x]) => [p, (q += x)]); }, B = cum([...book.bids].sort((a, b) => b[0] - a[0])), A = cum([...book.asks].sort((a, b) => a[0] - b[0]));
  const lo = B[B.length - 1][0], hi = A[A.length - 1][0], max = Math.max(B[B.length - 1][1], A[A.length - 1][1]), H = 262, T = 10, F = 20, X = (p) => ((p - lo) / (hi - lo || 1)) * w, Y = (q) => T + (1 - q / max) * (H - T - F);
  const wall = (rows) => `M${X(rows[0][0])} ${H - F}${rows.map(([p, q], i) => `${i ? `H${X(p)}` : ""}V${Y(q)}`).join("")}V${H - F}Z`, mid = (B[0][0] + A[0][0]) / 2, hp = hx == null ? null : lo + (hx / w) * (hi - lo);
  const at = hp == null ? null : hp <= mid ? B.filter(([p]) => p >= hp).pop() || B[0] : A.filter(([p]) => p <= hp).pop() || A[0];
  return (
    <div ref={ref} onMouseLeave={() => setHx(null)} onMouseMove={(e) => setHx(e.clientX - ref.current.getBoundingClientRect().left)}>
      <div className="flex justify-between text-[12px]"><span className="text-teal-300">Buyers waiting <b className="font-mono">{n(B[B.length - 1][1] / 1000, 2)} BTC</b></span><span className="font-mono text-slate-400">{at ? <>down to {n(at[0], 1)}: <b className="text-slate-100">{n(at[1] / 1000, 2)} BTC</b></> : <>gap ${n(A[0][0] - B[0][0], 1)}</>}</span><span className="text-red-300">Sellers waiting <b className="font-mono">{n(A[A.length - 1][1] / 1000, 2)} BTC</b></span></div>
      <svg width={w} height={H} className="mt-1 block" role="img" aria-label="Order book depth: buyers on the left, sellers on the right">
        <path d={wall(B)} fill={UP} fillOpacity="0.2" stroke={UP} strokeWidth="1.5" /><path d={wall(A)} fill={DOWN} fillOpacity="0.2" stroke={DOWN} strokeWidth="1.5" />
        <line x1={X(last && last > lo && last < hi ? last : mid)} x2={X(last && last > lo && last < hi ? last : mid)} y1={T} y2={H - F} stroke={AMBER} strokeWidth="1.5" />
        {hx != null && <line x1={hx} x2={hx} y1={T} y2={H - F} stroke="#9099a5" strokeDasharray="2 3" />}
        <text x="0" y={H - 5} fontSize="11" fill={AXIS} fontFamily={MONO}>{n(lo, 1)}</text><text x={X(mid)} y={H - 5} fontSize="11" fill={INK} fontFamily={MONO} textAnchor="middle">{n(mid, 1)}</text><text x={w} y={H - 5} fontSize="11" fill={AXIS} fontFamily={MONO} textAnchor="end">{n(hi, 1)}</text>
      </svg>
    </div>
  );
}

/** Every trade seen since the page was opened, up to 400: right = now, up = higher price, bigger = more contracts. */
export function useTape(trades) {
  const seen = useRef(new Map()), [rows, setRows] = useState([]);
  useEffect(() => { let add = false; for (const t of trades || []) { const k = `${t.ts}|${t.price}|${t.size}|${t.side}|${t.time}`; if (!seen.current.has(k)) { seen.current.set(k, t); add = true; } } if (add) { const v = [...seen.current.entries()].sort((a, b) => a[1].ts - b[1].ts).slice(-400); seen.current = new Map(v); setRows(v.map((x) => x[1])); } }, [trades]);
  return rows;
}
export function Bubbles({ rows }) {
  const [ref, w] = useWidth(560), [hot, setHot] = useState(null);
  if (rows.length < 2) return <Empty>Waiting for trades…</Empty>;
  const ts = (t) => Date.parse(t.time) / 1000 || t.ts, t0 = ts(rows[0]), t1 = Math.max(ts(rows[rows.length - 1]), t0 + 1), ps = rows.map((x) => x.price), a = Math.min(...ps), b = Math.max(...ps), pad = Math.max(1, (b - a) * 0.12), lo = a - pad, hi = b + pad, H = 190, R = 58, max = Math.max(...rows.map((x) => x.size));
  const X = (t) => 10 + ((ts(t) - t0) / (t1 - t0)) * (w - R - 20), Y = (p) => 6 + ((hi - p) / (hi - lo)) * (H - 26), last = rows[rows.length - 1], d = hot || last;
  return (
    <div ref={ref}><svg width={w} height={H} className="block" role="img" aria-label="Recent trades by time, price and size">
      {[lo + pad, (lo + hi) / 2, hi - pad].map((p) => <g key={p}><line x1="0" x2={w - R} y1={Y(p)} y2={Y(p)} stroke={GRID} /><text x={w - R + 6} y={Y(p) + 3.5} fontSize="11" fill={AXIS} fontFamily={MONO}>{n(p, 1)}</text></g>)}
      {rows.map((t, i) => <circle key={i} cx={X(t)} cy={Y(t.price)} r={2.5 + 15 * Math.sqrt(t.size / max)} fill={t.side === "buy" ? UP : DOWN} fillOpacity="0.32" stroke={t.side === "buy" ? UP : DOWN} strokeOpacity={d === t ? 1 : 0.55} strokeWidth={d === t ? 2 : 1} onMouseEnter={() => setHot(t)} onMouseLeave={() => setHot(null)} />)}
      <text x="0" y={H - 4} fontSize="11" fill={AXIS} fontFamily={MONO}>{inIst(t0, { hour: "2-digit", minute: "2-digit", second: "2-digit" })}</text><text x={w - R} y={H - 4} fontSize="11" fill={AXIS} fontFamily={MONO} textAnchor="end">now</text>
    </svg><div className="text-[12px] text-slate-400" aria-live="off">{hot ? "This trade" : "Last trade"}: <b className={d.side === "buy" ? "text-teal-300" : "text-red-300"}>{d.side}</b> <b className="font-mono text-slate-100">{n(d.size / 1000, 3)} BTC</b> at <span className="font-mono text-slate-100">{n(d.price, 1)}</span></div></div>
  );
}

/** Two sides pulling: share of the left (green) against the right (red). */
export function Tug({ label, a, b, sub }) {
  const t = a + b, f = t ? a / t : 0.5;
  return (
    <div><div className="mb-1 flex justify-between text-[12px]"><span className="font-mono font-semibold text-teal-300">{Math.round(f * 100)}%</span><span className="text-slate-300">{label}</span><span className="font-mono font-semibold text-red-300">{Math.round((1 - f) * 100)}%</span></div>
      <div className="relative flex h-3.5 overflow-hidden rounded-sm" role="img" aria-label={`${label}: buyers ${Math.round(f * 100)}%`}><i className="block h-full" style={{ width: `${f * 100}%`, background: UP, transition: "width .5s" }} /><i className="block h-full flex-1" style={{ background: DOWN }} /><b className="absolute inset-y-0 left-1/2 w-0.5 bg-chrome" /></div>
      {sub && <div className="mt-1 text-[11px] text-slate-500">{sub}</div>}</div>
  );
}

// ---------------------------------------------------------------- News: what is coming, on one line
export const IMPACT = { CRITICAL: "#ff5f6d", HIGH: "#f0a000", MEDIUM: "#38bdf8", LOW: "#7b8490" };
/** events: [{ts, title, impact, publisher}] soonest first */
export function EventLine({ events, now, days = 14 }) {
  const [ref, w] = useWidth(700), [sel, setSel] = useState(null);
  const to = now + days * 86400, rows = events.filter((e) => e.ts > now && e.ts < to), X = (t) => 14 + ((t - now) / (to - now)) * (w - 28), d = rows[sel ?? 0], ticks = [];
  for (let k = Math.ceil((now + 19800) / 86400) * 86400 - 19800; k < to; k += 86400) ticks.push(k);
  return (
    <div ref={ref}><svg width={w} height="86" className="block" role="group" aria-label={`Events in the next ${days} days`}>
      <line x1="14" x2={w - 14} y1="44" y2="44" stroke="#3a424d" strokeWidth="2" />
      {ticks.map((k, i) => <g key={k}><line x1={X(k)} x2={X(k)} y1="40" y2="48" stroke="#3a424d" />{(w > 620 || i % 3 === 0) && <text x={Math.min(w - 26, X(k) + (w - 28) / days / 2)} y="76" textAnchor="middle" fontSize="10.5" fill={AXIS} fontFamily={MONO}>{inIst(k + 3600, { day: "numeric", month: "short" })}</text>}</g>)}
      {rows.map((e, i) => { const r = { CRITICAL: 13, HIGH: 11, MEDIUM: 8, LOW: 6 }[e.impact] || 6, c = IMPACT[e.impact] || AXIS; return <circle key={e.ts + e.title} cx={X(e.ts)} cy={44} r={r} fill={c} fillOpacity={d === e ? 1 : 0.55} stroke={d === e ? INK : c} strokeWidth="2" tabIndex="0" role="button" aria-label={`${e.title}, ${inIst(e.ts, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}`} style={{ cursor: "pointer", outline: "none" }} onMouseEnter={() => setSel(i)} onFocus={() => setSel(i)} onClick={() => setSel(i)} />; })}
      <circle cx="14" cy="44" r="4" fill={AMBER} /><text x="6" y="26" fontSize="11" fill={AMBER}>now</text>
    </svg>
      {d ? <div className="text-[12.5px] text-slate-300" aria-live="polite"><i className="mr-1.5 inline-block h-2.5 w-2.5 rounded-full" style={{ background: IMPACT[d.impact] }} /><b className="text-slate-50">{d.title}</b>, {inIst(d.ts, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })} IST <span className="text-slate-500">{d.publisher}</span></div> : <div className="text-[12.5px] text-slate-400">No scheduled release in the next {days} days in the calendar.</div>}
    </div>
  );
}

// ---------------------------------------------------------------- Research: tested -> kept
export function Funnel({ rows, tested, kept, shown }) {
  const lg = (v) => Math.log10(Math.max(1, v)), max = lg(Math.max(...rows.map((r) => r.tested)));
  return (
    <div><div className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-1"><b className="font-mono text-[34px] font-bold leading-none text-slate-50">{n(tested, 0)}</b><span className="text-[13px] text-slate-400">rules tested</span><span className="text-[22px] leading-none text-slate-600">→</span><b className="font-mono text-[34px] font-bold leading-none text-teal-300">{kept}</b><span className="text-[13px] text-slate-400">kept, 1 in {n(tested / Math.max(1, kept), 0)}{shown != null ? `. ${shown} result rows on this page` : ""}</span></div>
      <ul className="space-y-2">{rows.map((r) => <li key={r.search} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-0.5">
        <span className="truncate text-[12px] text-slate-300" title={r.search}>{r.search}</span><span className="flex items-center gap-1" aria-label={`${r.kept} kept`}>{Array.from({ length: r.kept }, (_, i) => <i key={i} className="h-2.5 w-2.5 rounded-full bg-teal-300" />)}</span>
        <span className="relative block h-5 overflow-hidden rounded-sm bg-panel2/60"><i className="absolute inset-y-0 left-0 rounded-sm" style={{ width: `${(lg(r.tested) / max) * 100}%`, background: "linear-gradient(90deg,#38bdf826,#38bdf873)" }} /><b className="absolute inset-y-0 left-2 flex items-center font-mono text-[11.5px] font-semibold text-slate-100">{n(r.tested, 0)}</b></span><span className="w-[46px] text-right text-[11px] text-slate-500">{r.kept} kept</span></li>)}</ul>
      <p className="mt-2 text-[11px] text-slate-500">Bar lengths are on a logarithmic scale, so the small searches stay visible.</p></div>
  );
}

/** Return of each kept strategy on its own capital, by year. rows: [{name, to, yearly: {2024: net}, capital}] */
export function YearHeat({ rows }) {
  const years = [...new Set(rows.flatMap((r) => Object.keys(r.yearly || {})))].sort(), v = (r, y) => (r.yearly?.[y] == null || !r.capital ? null : r.yearly[y] / r.capital), max = Math.max(0.01, ...rows.flatMap((r) => years.map((y) => Math.abs(v(r, y) || 0))));
  return (
    <div className="overflow-x-auto scroll-thin"><div className="grid min-w-[290px] gap-1" style={{ gridTemplateColumns: `minmax(84px,1.4fr) repeat(${years.length},minmax(56px,1fr))` }}>
      <span />{years.map((y) => <span key={y} className="text-center font-mono text-[11px] text-slate-400">{y}</span>)}
      {rows.map((r) => <React.Fragment key={r.name}><span className="self-center text-[12px] leading-tight text-slate-200">{r.name}</span>{years.map((y) => { const x = v(r, y); return x == null ? <span key={y} className="grid h-9 place-content-center rounded-sm bg-panel2/40 text-[11px] text-slate-600">no trades</span> : <span key={y} title={`${r.name} ${y}: ${signedUsd(r.yearly[y], 0)} on $${n(r.capital, 0)}`} className="grid h-9 place-content-center rounded-sm font-mono text-[12px] font-semibold text-slate-50" style={{ background: heat(x, max) }}>{x >= 0 ? "+" : "−"}{Math.abs(x * 100).toFixed(0)}%</span>; })}</React.Fragment>)}
    </div></div>
  );
}

// ---------------------------------------------------------------- Auto-Trade: the way of an order
/** steps: [{name, text, state: "done"|"now"|"wait"|"bad"}] */
export function Flow({ steps }) {
  const C = { done: UP, now: AMBER, wait: "#4d555f", bad: DOWN };
  return (
    <ol className="grid gap-x-2 gap-y-3 sm:grid-cols-5">{steps.map((s, i) => <li key={s.name} className="relative flex gap-2.5 sm:block">
      {i < steps.length - 1 && <span className="absolute left-[11px] top-6 h-[calc(100%-12px)] w-0.5 sm:left-6 sm:top-[11px] sm:h-0.5 sm:w-[calc(100%-16px)]" style={{ background: s.state === "done" ? `${UP}80` : GRID }} />}
      <i className={`relative grid h-6 w-6 shrink-0 place-items-center rounded-full border-2 bg-panel text-[11px] font-bold not-italic ${s.state === "now" ? "animate-pulse" : ""}`} style={{ borderColor: C[s.state], color: C[s.state], boxShadow: s.state === "now" ? `0 0 14px ${AMBER}66` : undefined }}>{s.state === "done" ? "✓" : s.state === "bad" ? "!" : i + 1}</i>
      <div className="min-w-0 sm:mt-1.5"><div className="text-[12.5px] font-semibold text-slate-100">{s.name}</div><div className="text-[11.5px] leading-snug text-slate-400">{s.text}</div></div></li>)}</ol>
  );
}

// ---------------------------------------------------------------- Option Bot: way to real money, and how fast the orders filled
export function Unlock({ name, done, need, color, on }) {
  const f = Math.min(done, need);
  return (
    <div><div className="mb-1.5 flex items-baseline justify-between gap-2"><span className="text-[13px] font-semibold" style={{ color }}>{name}</span><span className="text-[12px] text-slate-300"><b className="font-mono text-slate-50">{f}</b> of {need} perfect demo trades</span></div>
      <div className="flex gap-1" role="img" aria-label={`${name}: ${f} of ${need}`}>{Array.from({ length: need }, (_, i) => <i key={i} className="grid h-7 flex-1 place-items-center rounded-[4px] text-[11px] not-italic" style={i < f ? { background: color, color: "#0b0e13", fontWeight: 700 } : { background: GRID, color: "#7b8490" }}>{i < f ? "✓" : i + 1}</i>)}<i className="grid h-7 w-[74px] shrink-0 place-items-center rounded-[4px] border text-[11px] not-italic" style={{ borderColor: f >= need ? UP : "#4d555f", color: f >= need ? UP : "#9099a5" }}>{f >= need ? "unlocked" : "real locked"}</i></div>
      {!on && <div className="mt-1 text-[11.5px] text-amber-300">Demo switch is off: no trade is counted.</div>}</div>
  );
}

/** legs: [{side, type, k, ms, tries, in, rule, filled, lots}] of one trade, insurance first */
export function FillTimes({ legs }) {
  const max = Math.max(1, ...legs.map((l) => l.ms || 0));
  return (
    <ul className="space-y-1.5">{legs.map((l) => <li key={l.sym || `${l.side}${l.type}`} className="grid grid-cols-[112px_minmax(0,1fr)_62px] items-center gap-2 text-[12px]"><span className="truncate"><b className={l.side === "SELL" ? "text-amber-300" : "text-teal-300"}>{l.side === "SELL" ? "Sell" : "Buy"}</b> <span className="font-mono text-slate-200">{n(l.k, 0)}</span> {l.type === "P" ? "put" : "call"}</span>
      <span className="block h-4 rounded-sm bg-panel2/60"><i className="block h-full rounded-sm" style={{ width: `${Math.max(3, ((l.ms || 0) / max) * 100)}%`, background: l.side === "SELL" ? "#f0a000b3" : "#2fcb84b3" }} /></span><span className="text-right font-mono text-slate-200">{l.ms == null ? "checked" : `${(l.ms / 1000).toFixed(2)} s`}</span></li>)}</ul>
  );
}

// ---------------------------------------------------------------- Fund Manager: the month's way to the target
/** rows: [{ts, net}] closed this month, oldest first */
export function MonthPath({ rows, target, loss, now, year, month }) {
  const [ref, w] = useWidth(560), days = new Date(Date.UTC(year, month, 0)).getUTCDate(), t0 = Date.UTC(year, month - 1, 1) / 1000 - 19800, t1 = t0 + days * 86400, H = 220, R = 62, B = 20;
  let v = 0; const pts = [[t0, 0], ...rows.map((r) => [r.ts, (v += r.net)]), [Math.min(now, t1), v]], hi = Math.max(target, ...pts.map((p) => p[1])) * 1.08, lo = Math.min(-loss, ...pts.map((p) => p[1])) * 1.08;
  const X = (t) => ((t - t0) / (t1 - t0)) * (w - R), Y = (x) => 6 + ((hi - x) / (hi - lo)) * (H - 6 - B), d = pts.map(([t, x], i) => (i ? `H${X(t).toFixed(1)}V${Y(x).toFixed(1)}` : `M${X(t)} ${Y(x)}`)).join(""), c = v >= 0 ? UP : DOWN;
  return (
    <div ref={ref}><svg width={w} height={H} className="block" role="img" aria-label={`This month ${signedUsd(v, 0)}; target ${signedUsd(target, 0)}; loss stop ${signedUsd(-loss, 0)}`}>
      <rect x="0" y={Y(hi)} width={w - R} height={Y(target) - Y(hi)} fill={UP} fillOpacity="0.08" /><rect x="0" y={Y(-loss)} width={w - R} height={Math.max(0, H - B - Y(-loss))} fill={DOWN} fillOpacity="0.1" />
      <line x1="0" x2={w - R} y1={Y(target)} y2={Y(target)} stroke={UP} strokeDasharray="5 4" /><line x1="0" x2={w - R} y1={Y(-loss)} y2={Y(-loss)} stroke={DOWN} strokeDasharray="5 4" /><line x1="0" x2={w - R} y1={Y(0)} y2={Y(0)} stroke="#4d555f" />
      <line x1={X(t0)} y1={Y(0)} x2={X(t1)} y2={Y(target)} stroke={AXIS} strokeDasharray="2 4" />
      <path d={d} fill="none" stroke={c} strokeWidth="2.5" strokeLinejoin="round" /><circle cx={X(pts[pts.length - 1][0])} cy={Y(v)} r="5" fill={c} stroke="#11151b" strokeWidth="2" />
      {[[target, "target", UP], [0, "0", AXIS], [-loss, "stop", DOWN]].map(([x, l, k]) => <text key={l} x={w - R + 6} y={Y(x) + 4} fontSize="11" fill={k} fontFamily={MONO}>{l === "0" ? "$0" : `${short(x)}`}</text>)}
      {[1, 8, 15, 22, days].map((q) => <text key={q} x={Math.min(w - R - 8, Math.max(6, X(t0 + (q - 0.5) * 86400)))} y={H - 5} fontSize="11" fill={AXIS} fontFamily={MONO} textAnchor="middle">{q}</text>)}
    </svg></div>
  );
}
