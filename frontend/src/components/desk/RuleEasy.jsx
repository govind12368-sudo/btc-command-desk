import React from "react";
import { n } from "@/lib/fmt";

// The rule of a strategy in plain words, first thing to read on its page (owner, 25 Dec 2026: "rule also to be show clear easy to understand"). Admin only: both
// pages draw it only for the admin. The One Trade Plan's rows come from the server (backend/solo.py trade_cards); the Saturday Fly's are written here and
// tests/test_sysaudit.py compares them with the code that trades.
const MKT = { Up: "text-teal-300", Range: "text-amber-300", Down: "text-red-300" };

function Frame({ title, sub, children, testid }) {
  return (
    <section className="rounded-lg border border-line bg-panel" data-testid={testid}>
      <header className="flex flex-wrap items-baseline justify-between gap-x-3 border-b border-line px-4 py-2.5">
        <h2 className="text-[15px] font-bold text-slate-50">{title}</h2><span className="text-[13px] text-slate-400">{sub}</span>
      </header>
      <div className="space-y-4 px-4 py-3.5">{children}</div>
    </section>
  );
}
const Always = ({ items }) => (
  <ul className="grid gap-x-6 gap-y-1.5 text-[13.5px] leading-snug text-slate-200 md:grid-cols-2">{items.map((t) => (
    <li key={t} className="flex gap-2"><span aria-hidden="true" className="mt-[7px] h-1.5 w-1.5 shrink-0 rounded-full bg-slate-500" />{t}</li>))}</ul>
);
const Row = ({ k, v, cls = "text-slate-400" }) => (
  <div className="grid grid-cols-[92px_minmax(0,1fr)] gap-x-2 py-1"><dt className={`text-[13px] ${cls}`}>{k}</dt><dd className="text-[13.5px] leading-snug text-slate-100">{v}</dd></div>
);

/** Option Picks and Closing Bell: the rule from the server (backend/optpicks.py rules_text, closing.py RULES), one line for each step, in letters you can read at a glance. */
export function StepsRule({ items, testid }) {
  return (
    <Frame title="The rule" sub="India time" testid={testid}>
      <dl className="divide-y divide-line/60">{(items || []).map((x) => (
        <div key={x.label} className="grid gap-x-5 gap-y-0.5 py-2 sm:grid-cols-[150px_minmax(0,1fr)]"><dt className="text-[14.5px] font-semibold text-amber-300">{x.label}</dt><dd className="max-w-[92ch] text-[14.5px] leading-relaxed text-slate-100">{x.text}</dd></div>))}</dl>
    </Frame>
  );
}

/** One Trade Plan. trades: the four trades; size: the practice bot's own capital and leverages; next: {kind, sure}; openKind: the trade that is open. */
export function PlanRule({ trades, size, next, openKind }) {
  const lev = (t) => size[t.lev] || 0;
  const same = new Set(trades.map(lev)).size === 1;
  const tag = (t) => (openKind === t.kind ? ["open now", "bg-amber-400 text-slate-950"] : next?.kind === t.kind ? [next.sure ? "expected next" : "next, if no trade is open", "bg-teal-400 text-slate-950"] : null);
  return (
    <Frame title="The rule" sub="four trades, only one open at a time · India time" testid="solo-easy">
      <div>
        <p className="text-[13.5px] text-slate-200"><b className="text-slate-50">First look at BTC's price today and 30 days ago.</b> That gives the market, and the market gives the trade.</p>
        <div className="mt-2 grid gap-2 text-[13.5px] sm:grid-cols-3">
          {[["Up", "more than 5% higher"], ["Range", "between −5% and +5%"], ["Down", "more than 5% lower"]].map(([m, t]) => (
            <div key={m} className="rounded-md bg-panel2 px-3 py-1.5"><b className={MKT[m]}>{m} market</b> <span className="text-slate-300">{t}</span></div>))}
        </div>
      </div>
      <div className="grid gap-3 md:grid-cols-2 2xl:grid-cols-4">{trades.map((t) => { const g = tag(t); return (
        <div key={t.kind} className={`rounded-md border px-3 py-2.5 ${g ? "border-plan/60" : "border-line"}`} data-testid={`solo-trade-${t.kind}`}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-[14.5px] font-semibold text-slate-50">{t.name}</h3>
            {g && <span className={`rounded-sm px-1.5 py-0.5 text-[12px] font-semibold ${g[1]}`}>{g[0]}</span>}
          </div>
          <dl className="mt-1 divide-y divide-line/60">
            <Row k="When" v={<><b className="font-mono">{t.time}</b>, <span className={MKT[t.market]}>{t.market} market</span></>} />
            <Row k="Sell" cls="text-amber-300" v={t.short.sell} />
            <Row k="Buy to protect" cls="text-teal-300" v={t.short.wing} />
            <Row k="Target" v={t.take ? <>Buy back at <b className="text-teal-300">{Math.round(t.take * 100)}% profit</b> of the premium</> : "None"} />
            <Row k="Close" v={<>{t.take ? "Target not reached: close at " : "Always close at "}<b className="font-mono">{t.close}</b></>} />
            <Row k="Size" v={<><b className="font-mono">{n(lev(t), 0)}x</b>{t.nlegs > 1 ? ` (${n(lev(t) / 2, lev(t) % 2 ? 1 : 0)}x on the put, ${n(lev(t) / 2, lev(t) % 2 ? 1 : 0)}x on the call)` : " on the put"}</>} />
          </dl>
          <p className="mt-1.5 text-[12px] text-slate-400">Backtest: {n(t.bt.trades, 0)} trades, {n(t.bt.win * 100, 1)}% won</p>
        </div>); })}</div>
      <Always items={["One trade at a time. If a trade is still open, the next check is skipped.", "No stop. On a Day Put the option you buy limits the loss fully. On a strangle it covers only part of the lots on many nights, so a very big BTC move can lose more. Never sell without it.",
        "Every trade is closed before 16:57, so the money is free for Option Picks at 17:02.",
        `Size: ${same ? `${n(lev(trades[0]), 0)}x the capital on every trade` : "the capital times the leverage of the trade"}. With $${n(size.capital, 0)} at ${n(lev(trades[0]), 0)}x you sell options on $${n(size.capital * lev(trades[0]), 0)} of BTC.`,
        "Never on a Saturday expiry: that day belongs to the Saturday Fly."]} />
    </Frame>
  );
}

// Saturday Fly, in the order you do it. Checked against satpaper.py and satfly.py by tests/test_sysaudit.py.
const FLY = { open: "Friday 21:30", close: "Saturday 17:04", wing: "5%", vol: "55.2%" };
export function FlyRule({ lev = 10, rv = null }) {
  const skip = rv != null && rv > 0.552;
  return (
    <Frame title="The rule" sub="one trade a week · India time" testid="fly-easy">
      <dl className="grid gap-x-8 divide-y divide-line/60 md:grid-cols-2 md:divide-y-0">
        <Row k="Look first" v={<>BTC's 30-day volatility. Above {FLY.vol}: <b className="text-red-300">SKIP</b> the week{rv != null ? <>. Now {n(rv * 100, 1)}%: <b className={skip ? "text-red-300" : "text-teal-300"}>{skip ? "SKIP" : "TRADE"}</b></> : null}</>} />
        <Row k="Open" v={<b className="font-mono">{FLY.open}</b>} />
        <Row k="Close" v={<><b className="font-mono">{FLY.close}</b>, always, in profit or in loss</>} />
        <Row k="Sell" cls="text-amber-300" v="1 put and 1 call at BTC's price (the same strike), Saturday 17:30 expiry" />
        <Row k="Target" v="None" />
        <Row k="Buy to protect" cls="text-teal-300" v={`1 put ${FLY.wing} below and 1 call ${FLY.wing} above, on all the lots`} />
        <Row k="Stop" v="None. The two bought options limit the loss" />
        <Row k="Size" v={<><b className="font-mono">{n(lev, lev % 1 ? 1 : 0)}x</b> ({n(lev / 2, lev % 2 ? 1 : 0)}x on the put, {n(lev / 2, lev % 2 ? 1 : 0)}x on the call)</>} />
      </dl>
      <Always items={["It wins when BTC stays near the price at which you opened. It loses when BTC moves far, up or down.", "Option Picks is skipped on a Saturday when the Fly is open: both need the same money at 17:02."]} />
    </Frame>
  );
}
