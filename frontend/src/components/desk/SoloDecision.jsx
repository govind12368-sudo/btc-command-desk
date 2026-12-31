import React from "react";
import { Link } from "react-router-dom";
import { n } from "@/lib/fmt";
import { ONE, ONE_V } from "@/lib/names";
import { Shields } from "@/components/desk/RuleEasy";

// One Trade Plan (owner, 23 Dec 2026; first named Solo Plan): which trade takes the one seat. One row per check (23:30, 09:30, 12:30), one column per market type; the
// cell of the market BTC shows now is marked ("Market now"), and the last column says in words what the check will do and why. Server: backend/solo.py decision().
// Used on the One Trade Plan page and on the Strategy Board. Admin only: it shows the rule.
const MKTS = ["Up", "Range", "Down"];
const MKT_TXT = { Up: "text-teal-300", Range: "text-amber-300", Down: "text-red-300" };
const QUIET = new Set(["No trade", "Wait for 12:30"]);
const pctTxt = (v) => (v == null ? "" : `${v > 0 ? "+" : "−"}${Math.abs(v * 100).toFixed(1)}%`);

function verdict(x) {
  if (x.state === "paused") return { head: "Paused", cls: "text-amber-300" };
  if (x.state === "unknown") return { head: "No price yet", cls: "text-slate-400" };
  if (x.state === "run") return x.seat_note ? { head: `${x.trade}, if the seat is free by ${x.time}`, cls: "text-amber-300" } : { head: x.trade, cls: "text-teal-300" };
  return { head: "No trade", cls: x.reason === "market" ? "text-slate-300" : "text-amber-300" };
}

function Cell({ x, m }) {
  const here = x.market === m, name = x.cells?.[m], quiet = QUIET.has(name);
  const blocked = here && !quiet && x.state !== "run", maybe = here && !quiet && x.state === "run" && !!x.seat_note;
  const box = !here ? "border-line/70" : quiet ? "border-slate-400/70 bg-slate-400/10" : blocked || maybe ? "border-amber-400/70 bg-amber-500/10" : "border-teal-400/80 bg-teal-500/10";
  return (
    <div className={`min-w-0 rounded-md border px-2 py-1.5 ${box}`} data-testid={here ? "solo-cell-here" : undefined}>
      <div className={`text-[12px] md:hidden ${MKT_TXT[m]}`}>{m}</div>
      <div className={`text-[13px] font-semibold leading-tight ${quiet ? "text-slate-500" : here ? "text-slate-50" : "text-slate-300"}`}>{name}</div>
      {x.lines?.[m] && <div className="mt-0.5 font-mono text-[12px] leading-tight text-slate-500">BTC {x.lines[m]}</div>}
      {here && <div className={`mt-0.5 text-[12px] font-semibold ${quiet ? "text-slate-300" : blocked || maybe ? "text-amber-300" : "text-teal-300"}`}>Market now{blocked ? " · blocked" : maybe ? " · if the seat is free" : ""}</div>}
    </div>
  );
}

export function SoloDecision({ s, title = "Which trade takes the seat", links = false, testid = "solo-decision" }) {
  if (!s) return null;
  const rows = s.checks || [], seat = s.seat || {};
  return (
    <section className="rounded-lg border border-plan/40 bg-plan/[0.03] px-3 py-2.5 sm:px-4" data-testid={testid}>
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
        <h3 className="text-[14px] font-semibold text-slate-50"><span className="text-plan">{ONE}: {ONE_V}</span> · {title}</h3>
        <div className="flex flex-wrap items-center gap-2 text-[13px]">
          {s.btc != null && <span className="text-slate-400">BTC <span className="font-mono text-slate-200">${n(s.btc, 0)}</span>{s.chg30 != null ? <>, <span className="font-mono text-slate-200">{pctTxt(s.chg30)}</span> in 30 days: <b className={MKT_TXT[s.market]}>{s.market}</b></> : null}</span>}
          <span className={`rounded-full border px-2 py-0.5 font-semibold ${seat.taken ? "border-amber-400/60 bg-amber-500/10 text-amber-200" : "border-teal-400/60 bg-teal-500/10 text-teal-200"}`} data-testid="solo-seat">
            {seat.taken ? `Seat taken: ${seat.name} since ${seat.since}` : "Seat free"}</span>
        </div>
      </div>
      {seat.taken && <p className="mt-1 text-[13px] text-amber-200/90">{seat.text}. No other trade of the plan opens before it closes.</p>}
      {!s.enabled && <p className="mt-1 text-[13px] text-amber-300">The practice bot is paused: the checks below are not traded until it is started again.</p>}
      <div className="mt-2 hidden grid-cols-[104px_repeat(3,minmax(0,1fr))_minmax(0,1.7fr)] gap-1.5 px-0.5 text-[12px] text-slate-400 md:grid">
        <div>Check, India time</div>{MKTS.map((m) => <div key={m} className={MKT_TXT[m]}>{m} market</div>)}<div>What happens if BTC stays here</div>
      </div>
      <div className="mt-1 space-y-2 md:space-y-1.5">
        {rows.map((x) => { const v = verdict(x); return (
          <div key={x.ts} className="grid grid-cols-3 gap-1.5 md:grid-cols-[104px_repeat(3,minmax(0,1fr))_minmax(0,1.7fr)]" data-testid={`solo-check-${x.check}`}>
            <div className="col-span-3 flex items-baseline gap-2 md:col-span-1 md:block">
              <div className="font-mono text-[15px] font-bold leading-tight text-slate-50">{x.time}</div>
              <div className="text-[12px] text-slate-400">{x.day}</div>
            </div>
            {MKTS.map((m) => <Cell key={m} x={x} m={m} />)}
            <div className="col-span-3 min-w-0 md:col-span-1">
              <div className={`text-[13.5px] font-semibold leading-tight ${v.cls}`}><span className="text-slate-500">→ </span>{v.head}</div>
              <div className="text-[12px] leading-snug text-slate-400">{x.why}{x.state === "run" && x.cond ? `. Needs ${x.cond} at ${x.time}` : ""}.</div>
              {x.seat_note && <div className="text-[12px] leading-snug text-amber-200/90">{x.seat_note}.</div>}
              {x.fall && x.state !== "paused" && (x.market === "Up" || x.reason === "fall") && <div className="font-mono text-[12px] leading-snug text-slate-500">24 hours before: ${n(x.fall.p24, 0)}. No Day Put below ${n(x.fall.line, 0)}</div>}
            </div>
          </div>); })}
        {!rows.length && <p className="text-[13px] text-slate-400">No check in the next two days.</p>}
      </div>
      {links && s.shields && <div className="mt-3"><Shields rows={s.shields} testid="board-shields" /></div>}
      <p className="mt-2 max-w-[120ch] text-[12px] leading-snug text-slate-500">
        Market type is BTC's change over 30 days, read one minute before each check: above +5% Up, below −5% Down, in between Range. Only one trade is open at a time: an open trade keeps the seat until it closes, and a check that finds the seat taken makes no trade.
        {links && <> <Link to="/solo-plan" className="text-amber-400">Open the {ONE}</Link> · <Link to="/lot-calculator?s=solo" className="text-amber-400">Work out your lots</Link></>}
      </p>
    </section>
  );
}
