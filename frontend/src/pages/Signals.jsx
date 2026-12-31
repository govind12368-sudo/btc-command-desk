import React, { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useFetch } from "@/hooks/useFetch";
import { useDesk } from "@/context/DeskContext";
import { useNow } from "@/components/desk/DashCharts";
import { Empty, Note, PageHead } from "@/components/desk/ui";
import { ONE } from "@/lib/names";
import { dmy, n } from "@/lib/fmt";

// Signals (owner, 31 Dec 2026): only what to do now. TRADE or SKIP blinks first, from 2 minutes before the entry; then the contracts to buy and sell with their lots. No rules, no charts.
// Server: backend/signals.py. A user gets the strategies the admin ticked for him, and nothing that is hidden here is ever sent to him.
const NAME = { solo: ONE, picks: "Option Picks", fly: "Saturday Fly" }, KEEP = "signals-show";
const ist = (ts, o) => new Date(ts * 1000).toLocaleString("en-GB", { timeZone: "Asia/Kolkata", ...o });
const hm = (ts) => ist(ts, { hour: "2-digit", minute: "2-digit" }), day = (ts) => new Date(ts * 1000).toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
const when = (ts, now) => (day(ts) === day(now) ? "today" : day(ts) === day(now + 86400) ? "tomorrow" : ist(ts, { weekday: "short", day: "numeric", month: "short" }));
const left = (s) => { const x = Math.max(0, Math.ceil(s)), h = Math.floor(x / 3600), m = Math.floor((x % 3600) / 60); return h >= 24 ? `${Math.floor(h / 24)} d ${h % 24} h` : h ? `${h} h ${String(m).padStart(2, "0")} min` : `${m}:${String(x % 60).padStart(2, "0")}`; };
const read = () => { try { const v = JSON.parse(localStorage.getItem(KEEP)); return Array.isArray(v) ? v : []; } catch (e) { return []; } };

/** The orders in the order of work. flip: what closes them (buy the sold ones back first). */
function Orders({ legs, expiry, times, flip }) {
  const rows = flip ? [...legs].sort((a, b) => (a.side === "SELL" ? 0 : 1) - (b.side === "SELL" ? 0 : 1)) : legs, prices = !flip && rows.some((l) => l.price != null), time = (side) => (side === "BUY" ? times?.buy : times?.sell);
  return (
    <table className="mt-3 w-full text-[15px] sm:text-[17px]" data-testid="signal-orders">
      <thead><tr className="text-left text-[13px] text-slate-400"><th className="pb-1 font-normal">Contract{expiry ? `, expiry ${dmy(expiry)}` : ""}</th>{times && <th className="pb-1 text-right font-normal max-sm:hidden">Time</th>}<th className="pb-1 text-right font-normal">Lots</th>{prices && <th className="pb-1 text-right font-normal">Price</th>}</tr></thead>
      <tbody>{rows.map((l) => { const buy = (l.side === "BUY") !== !!flip; return (
        <tr key={l.side + l.type + l.k} className="border-t border-line/70"><td className="py-2 text-slate-50"><b className={`mr-2 inline-block w-[42px] ${buy ? "text-teal-300" : "text-red-300"}`}>{buy ? "Buy" : "Sell"}</b>BTC <span className="font-mono">{n(l.k, 0)}</span> {l.type}</td>
          {times && <td className="py-2 text-right font-mono text-amber-300 max-sm:hidden">{time(l.side)}</td>}<td className="py-2 text-right font-mono font-semibold text-slate-50">{n(l.lots, 0)}</td>{prices && <td className="py-2 text-right font-mono text-slate-300">{l.price == null ? "–" : `$${n(l.price, l.price < 10 ? 2 : 1)}`}</td>}</tr>); })}</tbody>
    </table>
  );
}

/** From 2 minutes before the entry until 7 minutes after it. */
function Loud({ x, now }) {
  const skip = x.action === "SKIP", idle = !x.action, wait = x.ts - now, times = x.buy_at && x.buy_at !== x.sell_at ? { buy: x.buy_at, sell: x.sell_at } : null;
  return (
    <section role="alert" className={`rounded-lg border-4 px-4 py-5 sm:px-6 ${idle ? "border-amber-400 bg-amber-500/[0.10]" : skip ? "border-red-500 bg-red-500/[0.12]" : "border-teal-400 bg-teal-500/[0.10]"}`} data-testid={`signal-${x.key}`}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1"><p className="text-[17px] font-semibold text-slate-50">{NAME[x.key]}</p>
        <p className="font-mono text-[20px] font-bold text-amber-300">{wait > 0 ? `${x.clock} in ${left(wait)}` : `${x.clock} now`}</p></div>
      <p className={`call-blink mt-2 text-[52px] font-black leading-[1.02] tracking-tight sm:text-[84px] ${idle ? "text-amber-300" : skip ? "text-red-500" : "text-teal-300"}`} data-testid="signal-word">{x.stop ? "DO NOT SELL" : skip ? "SKIP" : idle ? "WAIT" : "TRADE"}</p>
      {x.note ? <p className="mt-2 text-[17px] font-semibold text-slate-100">{x.note}.</p> : skip ? <p className="mt-2 text-[17px] font-semibold text-red-200">No order now. Do not open this trade.</p> : null}
      {x.action === "TRADE" && x.legs.length > 0 && <><Orders legs={x.legs} expiry={x.expiry} times={times} />
        <p className="mt-3 text-[15px] text-slate-200">{times ? <>Buy at <b className="font-mono text-amber-300">{times.buy}</b>. Look here again, and sell at <b className="font-mono text-amber-300">{times.sell}</b> only if it still says TRADE.</> : <>At <b className="font-mono text-amber-300">{x.buy_at}</b>: buy first, then sell.</>}{x.leverage ? <> Leverage on Delta: <b className="font-mono text-slate-50">{x.leverage}x</b>.</> : null}</p></>}
    </section>
  );
}

function CloseNow({ x, now }) {
  const o = x.open, wait = o.end_ts - now;
  return (
    <section role="alert" className="rounded-lg border-4 border-amber-400 bg-amber-500/[0.10] px-4 py-5 sm:px-6" data-testid={`signal-close-${x.key}`}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1"><p className="text-[17px] font-semibold text-slate-50">{NAME[x.key]}, open trade</p><p className="font-mono text-[20px] font-bold text-amber-300">{wait > 0 ? `${hm(o.end_ts)} in ${left(wait)}` : `since ${hm(o.end_ts)}`}</p></div>
      <p className="call-blink mt-2 text-[52px] font-black leading-[1.02] tracking-tight text-amber-300 sm:text-[84px]">{wait > 0 ? `CLOSE AT ${hm(o.end_ts)}` : "CLOSE NOW"}</p>
      <Orders legs={o.legs} expiry={o.expiry} flip />
      <p className="mt-3 text-[15px] text-slate-200">First buy back what you sold, then sell the rest. A bought option worth almost nothing can stay.</p>
    </section>
  );
}

function Open({ x, now }) {
  const o = x.open, sold = o.legs.some((l) => l.side === "SELL");
  return (
    <section className="rounded-lg border border-teal-500/50 bg-panel px-4 py-3.5" data-testid={`signal-open-${x.key}`}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1"><p className="text-[16px] font-semibold text-slate-50">{NAME[x.key]}: <span className="text-teal-300">trade is open, hold</span></p><p className="text-[14px] text-slate-400">{o.hold ? "Settles" : "Closes by"} <b className="font-mono text-slate-200">{hm(o.end_ts)}</b> {when(o.end_ts, now)}</p></div>
      <Orders legs={o.legs} expiry={o.expiry} />
      <p className="mt-2 text-[14px] text-slate-300">{o.hold ? `${sold ? "Nothing" : "Only the protection was bought. Nothing"} to close: Delta settles it by itself at ${hm(o.end_ts)}.` : `This page blinks CLOSE when it is time, at ${hm(o.end_ts)} at the latest. Keep it open.`}</p>
    </section>
  );
}

function Next({ x, now, first }) {
  const early = x.action;                    // only an admin gets this: what the call would be at the prices of now
  return (
    <section className={`rounded-lg border bg-panel px-4 py-3.5 ${first ? "border-line2" : "border-line"}`} data-testid={`signal-${x.key}`}>
      <div className="flex flex-wrap items-center justify-between gap-x-8 gap-y-2">
        <div className="min-w-0"><p className={`font-semibold text-slate-50 ${first ? "text-[20px]" : "text-[17px]"}`}>{NAME[x.key]}</p>
          {x.ts ? <p className="mt-0.5 text-[14.5px] text-slate-300">TRADE or SKIP comes at <b className="font-mono text-amber-300">{hm(x.call_ts)}</b> {when(x.call_ts, now)}</p> : <p className="mt-0.5 text-[14.5px] text-slate-300">No trade time is known yet.</p>}
          {early && <p className="mt-0.5 text-[14px] text-slate-400">If it came now: <b className={early === "SKIP" ? "text-red-300" : "text-teal-300"}>{early}</b>, not final</p>}</div>
        {x.ts && <div className="flex items-baseline gap-3 sm:block sm:text-right"><p className="text-[13px] text-slate-400">Call in</p><p className={`font-mono font-bold text-amber-300 ${first ? "text-[30px]" : "text-[22px]"}`}>{left(x.call_ts - now)}</p></div>}
      </div>
      {x.legs.length > 0 && early !== "SKIP" && <details className="mt-2"><summary className="cursor-pointer text-[13.5px] text-slate-400 hover:text-slate-200">Contracts at the prices of now</summary><Orders legs={x.legs} expiry={x.expiry} /><p className="mt-2 text-[13px] text-slate-400">They change until the call. Do not trade from this preview.</p></details>}
    </section>
  );
}

export default function Signals() {
  const { isAdmin } = useDesk();
  const { data: d, error } = useFetch("/option-signals", 4000, { topic: null });
  const now = useNow(d?.now), got = useRef(0), [show, setShow] = useState(read);
  useEffect(() => { if (d) got.current = Date.now(); }, [d]);
  if (!d) return <Empty>{error ? `The signals could not be read: ${error}` : "Reading the signals…"}</Empty>;
  const old = got.current && Date.now() - got.current > 20000;      // the internet or the server is away: an old signal is never shown as the signal of now
  const on = show.filter((k) => d.keys.includes(k)), all = !on.length, list = d.items.filter((x) => all || on.includes(x.key));
  const pick = (k) => { const v = k == null ? [] : on.includes(k) ? on.filter((x) => x !== k) : [...on, k], w = v.length === d.keys.length ? [] : v; setShow(w); try { localStorage.setItem(KEEP, JSON.stringify(w)); } catch (e) { /* storage blocked: kept until the page closes */ } };
  const isLoud = (x) => x.phase === "call" && now < x.ts + 420, loud = list.filter(isLoud), close = list.filter((x) => x.open?.phase === "close"), open = list.filter((x) => x.open?.phase === "open"), next = list.filter((x) => !isLoud(x));
  const chip = (act) => `rounded-sm border px-3 py-1.5 text-[14px] font-semibold ${act ? "border-amber-400 bg-amber-500/15 text-amber-200" : "border-line text-slate-300 hover:border-line2"}`;
  return (
    <div className="mx-auto max-w-[980px] space-y-4" data-testid="signals-page">
      <PageHead title="Signals" sub="What to buy, what to sell, and when. TRADE or SKIP comes 2 minutes before each entry." right={isAdmin ? <Link to="/users" className="text-[13.5px] text-amber-300 hover:underline">Choose who sees what</Link> : null} />
      {d.keys.length > 1 && <div className="flex flex-wrap gap-2" role="group" aria-label="Strategies to show"><button type="button" aria-pressed={all} onClick={() => pick(null)} className={chip(all)}>All</button>{d.keys.map((k) => <button key={k} type="button" aria-pressed={on.includes(k)} onClick={() => pick(k)} data-testid={`signal-filter-${k}`} className={chip(on.includes(k))}>{NAME[k]}</button>)}</div>}
      {old ? <Note tone="red">No new prices for 20 seconds. Check your internet. Do not trade until the signals are here again.</Note> : <>
        {close.map((x) => <CloseNow key={`c${x.key}`} x={x} now={now} />)}
        {loud.map((x) => <Loud key={x.key} x={x} now={now} />)}
        {open.map((x) => <Open key={`o${x.key}`} x={x} now={now} />)}
        {next.map((x, i) => <Next key={x.key} x={x} now={now} first={!i && !loud.length && !close.length} />)}</>}
      <p className="text-[13px] leading-snug text-slate-500">{d.capital ? `Lots are worked out on $${n(d.capital, 0)}. ` : "Lots follow the size on each strategy's page. "}1 lot = 0.001 BTC. Education only, not investment advice. Options can lose more than the premium.</p>
    </div>
  );
}
