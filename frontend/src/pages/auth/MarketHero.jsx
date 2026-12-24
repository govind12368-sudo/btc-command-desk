import React, { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";

// The live Bitcoin chart beside the sign-in form (owner, 24 Dec 2026). Public market data only (backend/pubprice.py): nothing here says what the site trades.
const UP = "#2fcb84", DOWN = "#ff5f6d", GOLD = "#f0a000", MONO = "JetBrains Mono, monospace";
const num = (v, d = 0) => Number(v).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
const ist = (ts, o) => new Date(ts * 1000).toLocaleString("en-GB", { timeZone: "Asia/Kolkata", ...o });
const pct = (v) => (v == null ? "—" : `${v >= 0 ? "+" : "−"}${Math.abs(v * 100).toFixed(2)}%`);

function useLive() {
  const [d, setD] = useState(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let on = true;
    const go = () => { if (!document.hidden) api.get("/public/btc").then((r) => { if (on) { setD(r.data); setFailed(false); } }).catch(() => on && setFailed(true)); };
    go();
    const i = setInterval(go, 10000);
    document.addEventListener("visibilitychange", go);
    return () => { on = false; clearInterval(i); document.removeEventListener("visibilitychange", go); };
  }, []);
  return [d, failed];
}

function useWidth() {
  const ref = useRef(null);
  const [w, setW] = useState(0);
  useEffect(() => {
    if (!ref.current) return undefined;
    const ro = new ResizeObserver((e) => setW(Math.round(e[0].contentRect.width)));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}

/** 72 hourly candles with the live price line. Drawn once from left to right; the pointer reads any hour. */
function Candles({ d, light, H }) {
  const [ref, W] = useWidth();
  const [at, setAt] = useState(null);
  const R = 74, T = 14, B = 24, rows = d.candles, n = rows.length;
  const hi = Math.max(d.price, ...rows.map((r) => r[2])), lo = Math.min(d.price, ...rows.map((r) => r[3])), pad = (hi - lo) * 0.06 || 1;
  const X = (i) => ((i + 0.5) / n) * (W - R), Y = (v) => T + ((hi + pad - v) / (hi - lo + 2 * pad)) * (H - T - B), bw = Math.max(1.5, ((W - R) / n) * 0.62);
  const ink = light ? "#64748b" : "#8b95a1", grid = light ? "#0f172a12" : "#ffffff10";
  const raw = (hi - lo) / 3, p10 = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 5, 10].map((k) => k * p10).find((x) => x >= raw), ticks = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) ticks.push(v);
  const days = rows.map((r, i) => [i, r[0]]).filter(([i, t], k) => k && ist(t, { day: "2-digit" }) !== ist(rows[i - 1][0], { day: "2-digit" }));
  const c = at == null ? null : rows[at], y = Y(d.price);
  const move = (e) => { const b = e.currentTarget.getBoundingClientRect(); setAt(Math.max(0, Math.min(n - 1, Math.floor(((e.clientX - b.left) / (W - R)) * n)))); };
  return (
    <div ref={ref} style={{ height: H }} className="relative">
      {W > 0 && (
        <svg width={W} height={H} className="block touch-pan-y" onPointerMove={move} onPointerLeave={() => setAt(null)} role="img" aria-label={`Bitcoin price, last ${n} hours, now ${num(d.price, 1)} dollars`} data-testid="auth-chart">
          {ticks.map((v) => <g key={v}><line x1="0" x2={W - R} y1={Y(v)} y2={Y(v)} stroke={grid} />{Math.abs(Y(v) - y) > 15 && <text x={W - R + 10} y={Y(v) + 4} fontSize="11.5" fill={ink} fontFamily={MONO}>{num(v)}</text>}</g>)}
          {days.map(([i, t]) => <text key={t} x={X(i)} y={H - 5} fontSize="11.5" fill={ink} fontFamily={MONO}>{ist(t, { day: "numeric", month: "short" })}</text>)}
          {rows.map((r, i) => { const up = r[4] >= r[1], col = up ? UP : DOWN; return (
            <g key={r[0]} className="auth-candle" style={{ animationDelay: `${i * 9}ms`, transformOrigin: `${X(i)}px ${Y((r[1] + r[4]) / 2)}px` }} opacity={at == null || at === i ? 1 : 0.4}>
              <line x1={X(i)} x2={X(i)} y1={Y(r[2])} y2={Y(r[3])} stroke={col} strokeWidth="1.2" />
              <rect x={X(i) - bw / 2} width={bw} y={Y(Math.max(r[1], r[4]))} height={Math.max(1.2, Math.abs(Y(r[1]) - Y(r[4])))} fill={col} rx="0.8" />
            </g>); })}
          <line x1="0" x2={W - R} y1={y} y2={y} stroke={GOLD} strokeDasharray="3 4" strokeOpacity="0.8" />
          <circle cx={X(n - 1)} cy={y} r="4" fill={GOLD} /><circle cx={X(n - 1)} cy={y} r="4" fill="none" stroke={GOLD} className="auth-pulse" style={{ transformOrigin: `${X(n - 1)}px ${y}px` }} />
          <rect x={W - R + 4} y={y - 11} width={R - 5} height="22" rx="3" fill={GOLD} /><text x={W - R + 10} y={y + 4} fontSize="12" fontWeight="700" fill="#080a0d" fontFamily={MONO}>{num(d.price)}</text>
        </svg>
      )}
      {c && <div className={`pointer-events-none absolute left-0 top-0 rounded px-2 py-1 font-mono text-[11.5px] ${light ? "bg-white/90 text-slate-700" : "bg-black/70 text-slate-200"}`}>{ist(c[0], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })} · open {num(c[1])} · high {num(c[2])} · low {num(c[3])} · close {num(c[4])}</div>}
    </div>
  );
}

export default function MarketHero({ light }) {
  const [d, failed] = useLive();
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => { const i = setInterval(() => setNow(Date.now() / 1000), 1000); return () => clearInterval(i); }, []);
  const hour = Number(ist(now, { hour: "2-digit", hour12: false })) % 24, hello = hour < 5 ? "Good night" : hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
  const soft = light ? "text-slate-600" : "text-slate-400", strong = light ? "text-slate-900" : "text-slate-50", col = (v) => (v == null ? soft : v >= 0 ? (light ? "text-teal-600" : "text-teal-300") : light ? "text-red-600" : "text-red-300");
  const left = d?.event ? Math.max(0, d.event.ts - now) : 0, count = left >= 86400 ? `${Math.floor(left / 86400)} d ${Math.floor((left % 86400) / 3600)} h` : `${Math.floor(left / 3600)} h ${Math.floor((left % 3600) / 60)} min`;
  const pos = d ? Math.max(0, Math.min(1, (d.price - d.low24) / (d.high24 - d.low24 || 1))) : 0.5;
  return (
    <section data-testid="auth-hero" className="min-w-0 lg:pt-4">
      <div className={`flex flex-wrap items-baseline justify-between gap-x-4 text-[13px] sm:text-[15px] ${soft}`}>
        <span><b className={`font-semibold ${strong}`}>{hello}.</b> <span className="hidden sm:inline">{ist(now, { weekday: "long", day: "numeric", month: "long" })}</span><span className="sm:hidden">{ist(now, { weekday: "short", day: "numeric", month: "short" })}</span></span>
        <span className="font-mono tabular-nums">{ist(now, { hour: "2-digit", minute: "2-digit", second: "2-digit" })}<span className="hidden sm:inline"> India time</span><span className="sm:hidden"> IST</span></span>
      </div>
      {d ? (
        <>
          <div className="mt-2 flex flex-wrap items-end gap-x-4 gap-y-1 lg:mt-6">
            <span className={`hidden text-[15px] sm:inline lg:w-full ${soft}`}>Bitcoin now</span>
            <span data-testid="auth-price" className={`font-mono text-[34px] font-bold leading-none tracking-tight tabular-nums sm:text-[52px] xl:text-[68px] ${strong}`}>${num(d.price, 1)}</span>
            <span className={`pb-0.5 font-mono text-[15px] font-semibold sm:text-[20px] xl:pb-2 ${col(d.chg1)}`}>{d.chg1 >= 0 ? "▲" : "▼"} {pct(d.chg1)}<span className={`ml-1.5 text-[12px] font-normal ${soft}`}>24 h</span></span>
          </div>
          <div className="mt-3 hidden lg:mt-6 lg:block"><Candles d={d} light={light} H={330} /></div>
          <div className="mt-2 lg:hidden"><Candles d={d} light={light} H={130} /></div>
          <div className="mt-5 hidden gap-x-8 gap-y-4 sm:grid sm:grid-cols-[1.5fr_auto_auto_1.7fr]">
            <div><div className={`text-[12.5px] ${soft}`}>Where it is in the last 24 hours</div>
              <div className="relative mt-2.5 h-1.5 rounded-full" style={{ background: `linear-gradient(90deg, ${DOWN}, ${light ? "#cbd5e1" : "#39414c"} 50%, ${UP})` }}><i className="absolute -top-1 h-3.5 w-1 rounded-full" style={{ left: `calc(${pos * 100}% - 2px)`, background: GOLD }} /></div>
              <div className={`mt-1.5 flex justify-between font-mono text-[11.5px] ${soft}`}><span>{num(d.low24)}</span><span>{num(d.high24)}</span></div></div>
            {[["7 days", d.chg7], ["30 days", d.chg30]].map(([k, v]) => <div key={k}><div className={`text-[12.5px] ${soft}`}>{k}</div><div className={`mt-1 font-mono text-[20px] font-semibold ${col(v)}`}>{pct(v)}</div></div>)}
            {d.event && <div data-testid="auth-event" className="min-w-0"><div className={`text-[12.5px] ${soft}`}>Next big US release</div><div className={`mt-1 truncate text-[14px] font-semibold ${strong}`} title={d.event.title}>{d.event.title}</div>
              <div className={`whitespace-nowrap font-mono text-[12px] ${soft}`}>in {count}, {ist(d.event.ts, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}</div></div>}
          </div>
        </>
      ) : <div className={`mt-6 hidden h-[330px] items-center text-[14px] lg:flex ${soft}`}>{failed ? "The live price is not available right now. You can still sign in." : "Loading the live Bitcoin price…"}</div>}
    </section>
  );
}
