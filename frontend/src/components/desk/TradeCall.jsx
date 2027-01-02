import React, { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useNow } from "@/components/desk/DashCharts";
import { useFetch } from "@/hooks/useFetch";
import { dmy, n, signedUsd } from "@/lib/fmt";

// TRADE or SKIP in big letters, 2 minutes before the trade (owner, 29 Dec 2026). A skip is red and blinks. The words come from the strategies' own code (backend/tradecall.py); this file
// decides nothing. Admin only.
const day = (ts) => new Date(ts * 1000).toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
const hm = (ts) => new Date(ts * 1000).toLocaleTimeString("en-GB", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit" });
const left = (s) => { const x = Math.max(0, Math.ceil(s)), h = Math.floor(x / 3600), m = Math.floor((x % 3600) / 60); return h >= 24 ? `${Math.floor(h / 24)} d ${h % 24} h` : h ? `${h} h ${m} min` : `${m}:${String(x % 60).padStart(2, "0")}`; };

// Every check with its real number (owner, 29 Dec 2026: "properly observe on site why skip ... without mistake").
export function Checks({ rows, small }) {
  if (!rows?.length) return null;
  return (
    <ul className={`divide-y divide-line/70 rounded-md border border-line bg-ink/40 ${small ? "mt-2" : "mt-4"}`} data-testid="call-checks">{rows.map((r) => (
      <li key={r.key} className={`grid grid-cols-[22px_minmax(0,1fr)_auto] items-baseline gap-x-2.5 px-3 ${small ? "py-1.5 text-[13.5px]" : "py-2 text-[16px]"}`}>
        <b className={r.ok ? "text-teal-300" : r.ok == null ? "text-slate-400" : "text-red-400"} aria-label={r.ok ? "passed" : r.ok == null ? "not known yet" : "failed"}>{r.ok ? "✓" : r.ok == null ? "…" : "✗"}</b>
        <span className="text-slate-100">{r.label}</span>
        <span className="text-right"><b className={`font-mono ${r.ok ? "text-teal-300" : r.ok == null ? "text-slate-300" : "text-red-300"}`}>{r.now}</b>{r.need !== "Yes" && <span className="ml-2 text-[13.5px] text-slate-400 max-sm:ml-0 max-sm:block">needs {r.need}</span>}</span>
      </li>))}</ul>
  );
}

function Loud({ c, now, link }) {
  const skip = c.action === "SKIP", wait = c.ts - now;
  const word = c.stop ? "DO NOT SELL" : skip ? "SKIP, DO NOT TRADE" : c.action === "TRADE" ? "TRADE" : "WAIT", idle = !c.action;
  return (
    <section role="alert" className={`rounded-lg border-4 px-4 py-5 sm:px-6 ${idle ? "border-amber-400 bg-amber-500/[0.10]" : skip ? "border-red-500 bg-red-500/[0.12]" : "border-teal-400 bg-teal-500/[0.10]"}`} data-testid={`call-${c.key}`}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <p className="text-[17px] font-semibold text-slate-50">{link ? <Link to={c.to} className="hover:underline">{c.name}</Link> : c.name}<span className="font-normal text-slate-300">, {c.trade}</span></p>
        <p className="font-mono text-[20px] font-bold text-amber-300" data-testid="call-count">{wait > 0 ? `${c.clock} in ${left(wait)}` : `${c.clock} now`}</p>
      </div>
      <p className={`call-blink mt-2 text-[44px] font-black leading-[1.02] tracking-tight sm:text-[72px] ${idle ? "text-amber-300" : skip ? "text-red-500" : "text-teal-300"}`} data-testid="call-word">{word}</p>
      {c.why && <p className={`mt-2 text-[18px] font-semibold ${skip ? "text-red-200" : "text-slate-100"}`}>{c.why}.</p>}
      <Checks rows={c.rows} />
      {c.read && <p className="mt-1.5 text-[13.5px] text-slate-400">Prices read on Delta at <span className="font-mono">{c.read}</span></p>}
      {c.like && <p className="mt-3 text-[15px] text-slate-200" data-testid="call-like">{c.like.same ? "In the backtest, this happened on" : "The backtest skipped"} {n(c.like.days, 0)} days{c.like.same ? " for the same reason" : ""}. Trading them all: <b className={`font-mono ${c.like.net < 0 ? "text-red-300" : "text-teal-300"}`}>{signedUsd(c.like.net, 0)}</b> at your size, {n(c.like.won * 100, 0)}% won.</p>}
      <ol className="mt-4 space-y-2">{c.do.map((d) => <li key={d.t + d.x} className="grid grid-cols-[64px_minmax(0,1fr)] gap-x-3 text-[17px] leading-snug text-slate-50"><b className="font-mono text-amber-300">{d.t}</b><span>{d.x}</span></li>)}</ol>
      {!skip && c.delta_leverage && <p className="mt-3 text-[15px] text-slate-300">Leverage to type on Delta: <b className="font-mono text-slate-50">{c.delta_leverage}x</b>. Buy the protection first, then sell.</p>}
    </section>
  );
}

function Quiet({ c, now, link }) {
  const today = day(c.ts) === day(now), skip = c.action === "SKIP";
  return (
    <section className="flex flex-wrap items-center justify-between gap-x-8 gap-y-2 rounded-lg border border-line bg-panel px-4 py-3" data-testid={`call-${c.key}`}>
      <div className="min-w-0"><p className="text-[13.5px] text-slate-400">{link ? <Link to={c.to} className="text-slate-200 hover:underline">{c.name}</Link> : "Next call"}</p>
        <p className="text-[17px] font-semibold text-slate-50">TRADE or SKIP comes at <span className="font-mono text-amber-300">{hm(c.ts - 120)}</span> {today ? "today" : `on ${dmy(day(c.ts))}`}, 2 minutes before {c.clock}</p>
        {c.why && <p className="mt-0.5 text-[13.5px] text-slate-300">{c.action ? <>If it came now: <b className={skip ? "text-red-300" : "text-teal-300"}>{c.action}</b>. {c.why}.</> : `${c.why}.`}{c.next ? ` Next trade that fits: ${c.next.trade}, ${hm(c.next.ts)} ${day(c.next.ts) === day(now) ? "today" : `on ${dmy(day(c.next.ts))}`}.` : ""}</p>}<Checks rows={c.rows} small /></div>
      <div className="flex items-baseline gap-3 sm:block sm:text-right"><p className="text-[13.5px] text-slate-400">Call in</p><p className="font-mono text-[24px] font-bold text-amber-300" data-testid="call-count">{left(c.ts - 120 - now)}</p></div>
    </section>
  );
}

/** The same call on every other page (owner, 2 Jan 2027: "before 2 min warn red blinking warning"): a bar under the top line from 2 minutes before a trade to 2 minutes after it. Not on the pages that already
 *  show the big one, and not when the market type simply has no trade. Far from a trade it asks the server once a minute only. */
const SHOWN = new Set(["/", "/strategy-board"]);
export function CallBar({ path }) {
  const [near, setNear] = useState(false);
  const { data: d, reload } = useFetch("/trade-call?s=all", near ? 5000 : 60000, { topic: null });
  useEffect(() => { const f = () => { if (!document.hidden) reload(); }; document.addEventListener("visibilitychange", f); return () => document.removeEventListener("visibilitychange", f); }, [reload]);   // a phone that was locked reads the call at once
  const now = useNow(d?.now), [got, setGot] = useState(0);
  useEffect(() => { if (d) setGot(Date.now()); }, [d]);
  const close = (d?.calls || []).some((c) => now >= c.ts - 200 && now < c.ts + 120);
  useEffect(() => { setNear(close); }, [close]);
  if (SHOWN.has(path)) return null;
  const old = Date.now() - got > 20000;                             // never show an old TRADE or SKIP as the call of now
  const list = (d?.calls || []).filter((c) => now >= c.ts - 120 && now < c.ts + 120 && c.reason !== "market" && c.to.split("?")[0] !== path && !(c.key === "picks" && path === "/closing-bell"));
  if (!list.length) return null;
  return <div className="sticky top-[70px] z-30">{list.map((c) => {
    const a = old ? null : c.action, skip = a === "SKIP" || (a && c.stop), wait = c.ts - now;
    return (
      <Link key={c.key} to={c.to} role="alert" data-testid={`call-bar-${c.key}`} className={`flex flex-wrap items-center gap-x-5 gap-y-0.5 border-b-4 px-4 py-2.5 ${skip ? "border-red-500 bg-[#3a0b10]" : a ? "border-teal-400 bg-[#06302b]" : "border-amber-400 bg-[#33260a]"}`}>
        <b className={`call-blink text-[23px] font-black leading-none tracking-tight sm:text-[34px] ${skip ? "text-red-400" : a ? "text-teal-300" : "text-amber-300"}`}>{a && c.stop ? "DO NOT SELL" : skip ? "SKIP, DO NOT TRADE" : a || "WAIT"}</b>
        <span className="order-last min-w-0 basis-full text-[15px] leading-snug text-slate-50 sm:order-none sm:flex-1 sm:basis-0"><b>{c.name}</b>. {a ? `${c.why || c.trade}.` : old ? "No new prices for 20 seconds. Do not trade until TRADE or SKIP is here again." : "Prices are being read. Do not trade yet."}</span>
        <span className="ml-auto font-mono text-[18px] font-bold text-amber-300">{wait > 0 ? `${c.clock} in ${left(wait)}` : `${c.clock} now`}</span>
      </Link>);
  })}</div>;
}

/** Two or more calls still to come: one short list, the next one first and bigger. Used on the Dashboard and the Strategy Board. */
function Coming({ calls, now }) {
  const list = [...calls].sort((a, b) => a.ts - b.ts);
  return (
    <section className="rounded-lg border border-line2 bg-panel" data-testid="call-list">
      <h2 className="px-4 pb-1 pt-3 text-[15px] font-semibold text-slate-50">What comes next<span className="ml-2 font-normal text-slate-400">TRADE or SKIP comes 2 minutes before each trade</span></h2>
      <ul className="divide-y divide-line">{list.map((c, i) => { const today = day(c.ts) === day(now), skip = c.action === "SKIP"; return (
        <li key={c.key} data-testid={`call-${c.key}`}>
          <Link to={c.to} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1 px-4 py-3 hover:bg-raised/60 md:grid-cols-[minmax(0,1fr)_200px_170px]">
            <span className="min-w-0"><b className={`font-semibold text-slate-50 ${i ? "text-[15px]" : "text-[18px]"}`}>{c.name}</b>
              <span className="block text-[13.5px] text-slate-300">{c.action ? <>Now it would be <b className={skip ? "text-red-300" : "text-teal-300"}>{c.action}</b>. {c.why}.</> : c.why ? `${c.why}.` : c.trade}</span></span>
            <span className="text-[14px] text-slate-300 max-md:col-start-1">Call at <b className="font-mono text-slate-50">{hm(c.ts - 120)}</b> {today ? "today" : dmy(day(c.ts))}</span>
            <span className={`whitespace-nowrap text-right font-mono font-bold text-amber-300 max-md:col-start-2 max-md:row-span-2 max-md:row-start-1 ${i ? "text-[16px]" : "text-[22px]"}`} data-testid="call-count">{left(c.ts - 120 - now)}</span>
          </Link>
        </li>); })}</ul>
    </section>
  );
}

export default function TradeCall({ s = "all", link = false }) {
  const { data: d } = useFetch(`/trade-call?s=${s}`, 5000, { topic: null });
  const now = useNow(d?.now), got = useRef(0);
  useEffect(() => { if (d) got.current = Date.now(); }, [d]);
  const old = got.current && Date.now() - got.current > 20000;      // the internet or the server is away: an old call is never shown as the call of now
  if (!d?.calls?.length) return null;
  const loud = (c) => now >= c.ts - 120 && now < c.ts + 420, soon = d.calls.filter((c) => !loud(c)), list = soon.length > 1;
  return <div className="space-y-3" data-testid="trade-call">{d.calls.map((c) => (list && !loud(c) ? null : loud(c) ? <Loud key={c.key} c={old ? { ...c, action: null, rows: [], like: null, read: null, why: "No new prices for 20 seconds. Check your internet. Do not trade until TRADE or SKIP is here again", do: [] } : c} now={now} link={link} /> : <Quiet key={c.key} c={c} now={now} link={link} />))}{list && <Coming calls={soon} now={now} />}</div>;
}
