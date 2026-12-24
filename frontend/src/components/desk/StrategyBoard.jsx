import React, { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useFetch } from "@/hooks/useFetch";
import { n, signedUsd } from "@/lib/fmt";
import { StopPrices } from "@/components/desk/StopPrices";
import { SoloDecision } from "@/components/desk/SoloDecision";
import { ONE } from "@/lib/names";
import { DayDial } from "@/components/desk/PageViz";

// The strategy board (owner, 22 Dec 2026; admin only): the time now, what is running, what comes next and which rule applies in today's market.
// Server: backend/board.py, from the strategies' own rules and paper trades. It reads only: nothing here places an order.
// Three strategies since 23 Dec 2026 (owner): the Market Plan and Night Strangle left the site; the One Trade Plan sells their strangles itself.
const STRATS = {
  [ONE]: { text: "text-pink-300", bar: "bg-pink-400", line: "border-pink-400", calc: "solo" },      // one trade at a time: its own block below says which trade takes the seat
  "Option Picks": { text: "text-sky-300", bar: "bg-sky-400", line: "border-sky-400", calc: "picks" },
  "Saturday Fly": { text: "text-violet-300", bar: "bg-violet-400", line: "border-violet-400", calc: "saturday" },
};
const LANES = Object.keys(STRATS);
const KEY = { [ONE]: "solo", "Option Picks": "picks", "Saturday Fly": "fly" };
const OTHER = { text: "text-slate-300", bar: "bg-slate-400", line: "border-slate-400" };              // a name this page does not know (an older or newer server): shown plainly, never a crash
const styleOf = (name) => STRATS[name] || OTHER;
const MKT = { Up: "text-teal-300 border-teal-500/40 bg-teal-500/10", Range: "text-amber-300 border-amber-500/40 bg-amber-500/10", Down: "text-red-300 border-red-500/40 bg-red-500/10" };
const TONE = { Up: "bg-teal-300", Range: "bg-amber-300", Down: "bg-red-300", warn: "bg-amber-300", ok: "bg-teal-300" };
const money = (v, d = 1) => (v == null ? "—" : `$${n(v, d)}`);
const pnlTone = (v) => (v > 0 ? "text-teal-300" : v < 0 ? "text-red-300" : "text-slate-200");
const inIst = (ts, opt) => new Date(ts * 1000).toLocaleString("en-GB", { timeZone: "Asia/Kolkata", ...opt });
const hm = (ts) => inIst(ts, { hour: "2-digit", minute: "2-digit" });
const two = (x) => String(x).padStart(2, "0");
const left = (s) => {
  const x = Math.max(0, Math.round(s));
  if (x >= 86400) return `${Math.floor(x / 86400)} d ${Math.floor((x % 86400) / 3600)} h`;
  return `${Math.floor(x / 3600)}:${two(Math.floor((x % 3600) / 60))}:${two(x % 60)}`;
};

/** Seconds of the server's clock, so a wrong clock on the computer does not move the countdowns. */
function useServerNow(serverTs) {
  const [off, setOff] = useState(0);
  const [t, setT] = useState(() => Date.now() / 1000);
  useEffect(() => { if (serverTs) setOff(serverTs - Date.now() / 1000); }, [serverTs]);
  useEffect(() => { const i = setInterval(() => setT(Date.now() / 1000), 1000); return () => clearInterval(i); }, []);
  return t + off;
}

function TimeBar({ bar, now }) {
  const span = bar.to - bar.from, x = (ts) => `${Math.min(100, Math.max(0, ((ts - bar.from) / span) * 100))}%`;
  const ticks = useMemo(() => { const out = []; const step = 4 * 3600, shift = 5.5 * 3600; for (let t = Math.ceil((bar.from + shift) / step) * step - shift; t < bar.to - 0.02 * span; t += step) out.push(t); return out; }, [bar.from, bar.to, span]);
  return (
    <div className="mt-3" data-testid="board-bar">
      <div className="grid grid-cols-[88px_minmax(0,1fr)] gap-x-2 sm:grid-cols-[104px_minmax(0,1fr)]">
        <div>{LANES.map((k) => <div key={k} className={`flex h-[18px] items-center whitespace-nowrap text-[11px] ${STRATS[k].text}`}>{k}</div>)}<div className="h-4" /></div>
        <div className="relative">
          {LANES.map((k) => (
            <div key={k} className="relative h-[18px] border-b border-line/60">
              {bar.blocks.filter((b) => b.name === k).map((b, i) => (
                <div key={i} title={`${k} ${b.label}${b.state === "done" ? `, closed${b.net != null ? ` ${signedUsd(b.net)}` : ""}` : b.state === "open" ? ", running" : ", expected"}`}
                  className={`absolute top-1 h-[10px] min-w-[5px] rounded-[2px] ${b.state === "next" ? `border border-dashed ${STRATS[k].line}` : STRATS[k].bar} ${b.state === "done" ? "opacity-35" : ""}`}
                  style={{ left: x(b.from), width: `${((b.to - b.from) / span) * 100}%` }} />))}
            </div>))}
          <div className="relative h-4">{ticks.map((t, i) => <span key={t} className={`${i % 2 ? "hidden sm:inline" : ""} absolute top-0.5 -translate-x-1/2 font-mono text-[10px] text-slate-500`} style={{ left: x(t) }}>{hm(t)}</span>)}</div>
          <div className="pointer-events-none absolute bottom-4 top-0 w-px bg-slate-100" style={{ left: x(now) }} data-testid="board-now" />
        </div>
      </div>
      <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 pl-[96px] text-[10.5px] text-slate-500 sm:pl-[112px]">
        <span className="inline-flex items-center gap-1.5"><span className="h-3 w-px bg-slate-100" />now</span>
        <span className="inline-flex items-center gap-1.5"><span className="h-2 w-4 rounded-[2px] bg-slate-400 opacity-35" />closed</span>
        <span className="inline-flex items-center gap-1.5"><span className="h-2 w-4 rounded-[2px] bg-slate-400" />running</span>
        <span className="inline-flex items-center gap-1.5"><span className="h-2 w-4 rounded-[2px] border border-dashed border-slate-400" />expected if BTC stays here</span>
      </div>
    </div>
  );
}

function Running({ r, now }) {
  const s = styleOf(r.name);
  return (
    <div className={`border-l-2 pl-3 ${s.line}`} data-testid="board-running-row">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
        <Link to={r.to} className={`text-[14px] font-semibold ${s.text}`}>{r.name}</Link>
        <span className={`font-mono text-[17px] font-bold ${pnlTone(r.pnl)}`}>{r.pnl == null ? "—" : signedUsd(r.pnl)}</span>
      </div>
      <div className="text-[12.5px] text-slate-200">{r.title} <span className="text-slate-400">{r.lots ? `${n(r.lots, 0)} lots a leg` : ""}{r.share < 1 ? ", half size" : ""}</span></div>
      <p className="mt-1 max-w-[72ch] text-[12.5px] leading-snug text-slate-300">{r.do}.</p>
      {r.legs?.length > 0 && <StopPrices legs={r.legs} className="mt-2" />}
      {r.progress != null && (
        <div className="mt-1.5 flex items-center gap-2 text-[11px] text-slate-400"><span>To the target</span>
          <span className="h-1.5 w-28 overflow-hidden rounded-full bg-line"><span className={`block h-full ${s.bar}`} style={{ width: `${r.progress * 100}%` }} /></span><span className="font-mono">{n(r.progress * 100, 0)}%</span></div>)}
      <div className="mt-1 text-[11.5px] text-slate-500">Since {hm(r.since_ts)}, {r.end_word === "settles" ? "settles" : "buy-back"} at {hm(r.end_ts)}{r.end_ts > now ? <> in <span className="font-mono text-slate-300">{left(r.end_ts - now)}</span></> : null}</div>
    </div>
  );
}

function Next({ x, now }) {
  const s = styleOf(x.name), g = x.figures || {};
  return (
    <div className={`border-l-2 border-dashed pl-3 ${s.line}`} data-testid="board-next">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
        <span className="text-[14px] font-semibold"><Link to={x.to} className={s.text}>{x.name}</Link> <span className="font-normal text-slate-300">{x.time} {x.day}</span></span>
        <span className="font-mono text-[17px] font-bold text-slate-50">{left(x.ts - now)}</span>
      </div>
      <div className="text-[12.5px] text-slate-200">{x.title}{g.share < 1 ? <span className="text-amber-300"> at half size</span> : null}</div>
      {g.lines?.length ? (
        <table className="mt-1.5 w-full max-w-[460px] text-[12.5px]"><tbody>{g.lines.map((l, i) => (
          <tr key={i} className="border-b border-line/50">
            <td className={`py-1 pr-2 font-semibold ${l.side === "SELL" ? "text-amber-300" : "text-teal-300"}`}>{l.side === "SELL" ? "Sell" : "Buy"}</td>
            <td className="whitespace-nowrap py-1 pr-2 text-slate-100"><span className="font-mono">{n(l.strike, 0)}</span> {l.type.toLowerCase()}</td>
            <td className="py-1 pr-2 text-right font-mono text-slate-100">{money(l.price)}</td>
            <td className="whitespace-nowrap py-1 text-right font-mono text-slate-300">{n(l.lots, 0)} lots</td></tr>))}</tbody></table>) : null}
      {g.credit != null && <div className="mt-1 text-[12px] text-slate-300">Credit about <span className="font-mono text-teal-300">{money(g.credit, 2)}</span>{g.premium ? <>, premium is <span className={g.premium.color === "green" ? "text-teal-300" : g.premium.color === "red" ? "text-red-300" : "text-slate-100"}>{g.premium.level.toLowerCase()}</span></> : null}. {g.target}.</div>}
      {g.warn && <div className="mt-1 text-[12px] text-red-300">{g.warn}.</div>}
      {x.cond && <div className="mt-1 text-[12px] text-slate-400">Trades only with {x.cond} at {hm(x.ts - 60)}.</div>}
      {x.seat_note && <div className="mt-1 text-[12px] text-amber-200/90">{x.seat_note}.</div>}
      {g.note && <div className="mt-1 text-[11.5px] text-slate-500">{g.note}.</div>}
      <ol className="mt-1.5 list-decimal space-y-0.5 pl-4 text-[12px] leading-snug text-slate-400">{x.steps.map((t) => <li key={t}>{t}</li>)}</ol>
      {g.size && <div className="mt-1.5 text-[11.5px] text-slate-500">Paper bot size {g.size}.{s.calc ? <> <Link to={`/lot-calculator?s=${s.calc}${x.name === ONE && x.pick ? `&trade=${x.pick}` : ""}`} className="text-amber-400">Work out your own lots</Link></> : null}</div>}
    </div>
  );
}

const STATE = { run: ["Will trade", "text-teal-300"], no: ["Waits", "text-slate-500"], skip: ["Skips", "text-slate-500"], unknown: ["No price yet", "text-slate-500"], paused: ["Paused", "text-amber-300"] };

/** One line per rule: its next entry, and whether today's market lets it trade. */
function Rules({ rows, now }) {
  return (
    <ul className="divide-y divide-line/70 border-y border-line/70" data-testid="board-rules">{rows.map((x) => { const [w0, c] = STATE[x.state] || STATE.unknown, w = x.name === ONE && x.state === "no" ? "No trade" : w0; return (
      <li key={x.name + x.ts + (x.slot || "")} className={`grid grid-cols-[76px_minmax(0,1fr)_auto] gap-x-3 py-1.5 ${x.state === "run" ? "" : "opacity-75"}`}>
        <div><div className="font-mono text-[13px] text-slate-100">{x.time}</div><div className="text-[11px] text-slate-500">{x.day}</div></div>
        <div className="min-w-0">
          <div className="text-[13px]"><Link to={x.to} className={`font-semibold ${styleOf(x.name).text}`}>{x.name}</Link>{x.name === ONE ? <span className="ml-1.5 text-[11.5px] text-slate-400">{x.label}</span> : null}</div>
          <div className="text-[11.5px] leading-snug text-slate-400">{x.why}</div>
        </div>
        <div className="text-right"><div className={`whitespace-nowrap text-[12.5px] font-semibold ${c}`}>{w}</div><div className="font-mono text-[11px] text-slate-500">{left(x.ts - now)}</div></div>
      </li>); })}</ul>
  );
}

export function StrategyBoard() {
  const [fast, setFast] = useState(false);                     // every 7 seconds while Option Picks is open, so the prices next to the stops stay fresh
  const { data: d, error } = useFetch("/board", fast ? 7000 : 20000, { topic: null });
  useEffect(() => { setFast((d?.running || []).some((r) => r.name === "Option Picks")); }, [d]);
  const now = useServerNow(d?.server_ts);
  const { up, rules } = useMemo(() => {
    const coming = (d?.coming || []);
    const pick = {};                                         // per rule: its next entry that trades, else its next entry
    coming.forEach((x) => { const k = `${x.name}-${x.slot || ""}`; if (!pick[k] || (pick[k].state !== "run" && x.state === "run" && x.name !== ONE)) pick[k] = x; });
    const seen = new Set();
    return { up: coming.filter((x) => x.state === "run" && x.figures && !seen.has(x.name) && seen.add(x.name)), rules: Object.values(pick).sort((a, b) => a.ts - b.ts) };
  }, [d]);
  if (!d) return <section className="rounded-lg border border-line2 bg-panel/70 px-4 py-6 text-center text-[13px] text-slate-400" data-testid="strategy-board">{error ? `The strategy board could not load: ${error}` : "Loading the strategy board…"}</section>;
  const m = d.market || {}, nx = up.find((x) => x.ts > now) || d.next;
  const run = d.running || [], names = run.map((r) => r.name);
  const arcs = [...run.filter((r) => KEY[r.name]).map((r) => ({ s: KEY[r.name], name: r.name, from: Math.max(r.since_ts, now - 43200), to: Math.min(r.end_ts, now + 43200), state: "open" })),
    ...(d.coming || []).filter((x) => x.state === "run" && KEY[x.name] && x.ts > now && x.ts < now + 86400).map((x) => ({ s: KEY[x.name], name: x.name, from: x.ts, to: Math.min(x.end_ts, now + 86400), state: "next" }))];
  return (
    <section className="rounded-lg border border-line2 bg-panel/70 px-3 py-3 sm:px-4" data-testid="strategy-board">
      <div className="grid items-center gap-x-8 gap-y-3 lg:grid-cols-[290px_minmax(0,1fr)]">
        <div><DayDial arcs={arcs} now={now} next={nx ? { s: KEY[nx.name], name: nx.name, ts: nx.ts } : null} />
          <div className="mt-1 flex justify-center gap-3 text-[11.5px]">{LANES.map((k) => <span key={k} className={STRATS[k].text}><i className={`mr-1 inline-block h-2 w-2 rounded-full ${STRATS[k].bar}`} />{k}</span>)}</div></div>
        <div className="min-w-0">
      <div>
        <div className="min-w-0">
          <div className="text-[12.5px] text-slate-400">{inIst(now, { weekday: "long", day: "numeric", month: "long" })}, India time</div>
          <div className="mt-0.5 text-[21px] font-semibold text-slate-50" data-testid="board-headline">{names.length ? `${names.join(" and ")} ${names.length > 1 ? "are" : "is"} running` : "No strategy is running now"}</div>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-[12.5px] text-slate-300">
            <span className={`rounded-full border px-2 py-0.5 text-[12px] font-semibold ${MKT[m.type] || "border-line2 text-slate-400"}`}>{m.type ? `${m.type} market` : "Market type not known"}</span>
            {m.btc != null && <span>BTC <span className="font-mono text-slate-100">{money(m.btc, 0)}</span></span>}
            {m.chg30 != null && <span className={`font-mono ${pnlTone(m.chg30)}`}>{m.chg30 > 0 ? "+" : "−"}{Math.abs(m.chg30 * 100).toFixed(1)}% <span className="font-sans text-slate-400">in 30 days</span></span>}
          </div>
        </div>
      </div>
      {d.advice?.length > 0 && (
        <ul className="mt-3 space-y-1 border-t border-line pt-2.5" data-testid="board-advice">{d.advice.map((a) => (
          <li key={a.text} className="flex gap-2 text-[12.5px] leading-snug text-slate-200"><span className={`mt-[6px] h-1.5 w-1.5 shrink-0 rounded-full ${TONE[a.tone] || "bg-slate-400"}`} /><span className="max-w-[110ch]">{a.text}</span></li>))}</ul>)}
      {d.bar && <TimeBar bar={d.bar} now={now} />}
        </div>
      </div>
      {d.solo && <div className="mt-4"><SoloDecision s={d.solo} links testid="board-solo" /></div>}
      <div className="mt-4 grid gap-x-8 gap-y-4 lg:grid-cols-2 lg:grid-rows-[auto_1fr]">
        <div>
          <h3 className="mb-2 text-[13px] font-semibold text-slate-100">Running now</h3>
          <div className="space-y-3">{run.length ? run.map((r) => <Running key={r.name + r.since_ts} r={r} now={now} />) : <p className="text-[12.5px] text-slate-400">No paper trade is open.{nx ? ` The next one is ${nx.name} at ${nx.time} ${nx.day}.` : ""}</p>}</div>
        </div>
        <div className="lg:col-start-2 lg:row-span-2 lg:row-start-1">
          <h3 className="mb-2 text-[13px] font-semibold text-slate-100">Coming next</h3>
          <div className="space-y-4">{up.length ? up.slice(0, 4).map((x) => <Next key={x.name + x.ts} x={x} now={now} />) : <p className="text-[12.5px] text-slate-400">No entry applies in the next hours at today's market type.</p>}</div>
        </div>
        <div>
          <h3 className="mb-2 text-[13px] font-semibold text-slate-100">Which rule applies</h3>
          <Rules rows={rules} now={now} />
        </div>
      </div>
      <p className="mt-3 text-[11.5px] text-slate-500">Paper trades and live Delta prices, updated every {fast ? "7" : "20"} seconds. The market type is decided one minute before each entry, so a coming trade can still change. Nothing here places an order.</p>
    </section>
  );
}
