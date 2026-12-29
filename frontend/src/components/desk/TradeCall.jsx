import React from "react";
import { Link } from "react-router-dom";
import { useNow } from "@/components/desk/DashCharts";
import { useFetch } from "@/hooks/useFetch";
import { dmy, n } from "@/lib/fmt";

// TRADE or SKIP in big letters, 2 minutes before the trade (owner, 29 Dec 2026). A skip is red and blinks. The words come from the strategies' own code (backend/tradecall.py); this file
// decides nothing. Admin only.
const day = (ts) => new Date(ts * 1000).toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
const hm = (ts) => new Date(ts * 1000).toLocaleTimeString("en-GB", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit" });
const left = (s) => { const x = Math.max(0, Math.ceil(s)), h = Math.floor(x / 3600), m = Math.floor((x % 3600) / 60); return h >= 24 ? `${Math.floor(h / 24)} d ${h % 24} h` : h ? `${h} h ${m} min` : `${m}:${String(x % 60).padStart(2, "0")}`; };

function Loud({ c, now, link }) {
  const skip = c.action === "SKIP", wait = c.ts - now;
  const word = c.stop ? "DO NOT SELL" : skip ? "SKIP, DO NOT TRADE" : c.action === "TRADE" ? "TRADE" : "WAIT";
  return (
    <section role="alert" className={`rounded-lg border-4 px-4 py-5 sm:px-6 ${skip ? "border-red-500 bg-red-500/[0.12]" : "border-teal-400 bg-teal-500/[0.10]"}`} data-testid={`call-${c.key}`}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <p className="text-[17px] font-semibold text-slate-50">{link ? <Link to={c.to} className="hover:underline">{c.name}</Link> : c.name}<span className="font-normal text-slate-300">, {c.trade}</span></p>
        <p className="font-mono text-[20px] font-bold text-amber-300" data-testid="call-count">{wait > 0 ? `${c.clock} in ${left(wait)}` : `${c.clock} now`}</p>
      </div>
      <p className={`call-blink mt-2 text-[44px] font-black leading-[1.02] tracking-tight sm:text-[72px] ${skip ? "text-red-500" : "text-teal-300"}`} data-testid="call-word">{word}</p>
      {c.why && <p className={`mt-2 text-[18px] font-semibold ${skip ? "text-red-200" : "text-slate-100"}`}>{c.why}.</p>}
      <ol className="mt-4 space-y-2">{c.do.map((d) => <li key={d.t + d.x} className="grid grid-cols-[64px_minmax(0,1fr)] gap-x-3 text-[17px] leading-snug text-slate-50"><b className="font-mono text-amber-300">{d.t}</b><span>{d.x}</span></li>)}</ol>
      {!skip && c.delta_leverage && <p className="mt-3 text-[15px] text-slate-300">Leverage to type on Delta: <b className="font-mono text-slate-50">{c.delta_leverage}x</b>. Buy the protection first, then sell.</p>}
    </section>
  );
}

function Quiet({ c, now, link }) {
  const today = day(c.ts) === day(now), skip = c.action === "SKIP";
  return (
    <section className="flex flex-wrap items-center justify-between gap-x-8 gap-y-2 rounded-lg border border-line bg-panel px-4 py-3" data-testid={`call-${c.key}`}>
      <div className="min-w-0"><p className="text-[13px] text-slate-400">{link ? <Link to={c.to} className="text-slate-200 hover:underline">{c.name}</Link> : "Next call"}</p>
        <p className="text-[17px] font-semibold text-slate-50">TRADE or SKIP comes at <span className="font-mono text-amber-300">{hm(c.ts - 120)}</span> {today ? "today" : `on ${dmy(day(c.ts))}`}, 2 minutes before {c.clock}</p>
        {c.why && <p className="mt-0.5 text-[13.5px] text-slate-300">{c.action ? <>If it came now: <b className={skip ? "text-red-300" : "text-teal-300"}>{c.action}</b>. {c.why}.</> : `${c.why}.`}{c.next ? ` Next trade that fits: ${c.next.trade}, ${hm(c.next.ts)} ${day(c.next.ts) === day(now) ? "today" : `on ${dmy(day(c.next.ts))}`}.` : ""}</p>}</div>
      <div className="text-right"><p className="text-[13px] text-slate-400">Call in</p><p className="font-mono text-[24px] font-bold text-amber-300" data-testid="call-count">{left(c.ts - 120 - now)}</p></div>
    </section>
  );
}

export default function TradeCall({ s = "all", link = false }) {
  const { data: d } = useFetch(`/trade-call?s=${s}`, 5000, { topic: null });
  const now = useNow(d?.now);
  if (!d?.calls?.length) return null;
  return <div className="space-y-3" data-testid="trade-call">{d.calls.map((c) => (now >= c.ts - 120 && now < c.ts + 420 ? <Loud key={c.key} c={c} now={now} link={link} /> : <Quiet key={c.key} c={c} now={now} link={link} />))}</div>;
}
