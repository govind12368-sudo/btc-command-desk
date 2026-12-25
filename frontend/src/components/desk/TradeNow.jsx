import React from "react";
import { Card, Empty } from "@/components/desk/ui";
import { Payoff, S, useNow } from "@/components/desk/DashCharts";
import TargetOrders from "@/components/desk/TargetOrders";
import { Countdown, Fig, payoffOf, tone } from "@/components/desk/PageViz";
import { useFetch } from "@/hooks/useFetch";
import { n, signedUsd } from "@/lib/fmt";

// The strategy's trade as one picture: the open one, or the next one at prices now (owner, 24 Dec 2026). Same figures as the Dashboard and the
// Strategy Board (admin only, both). It reads only.
const SPAN = { picks: 86400, solo: 86400, fly: 7 * 86400 };
// Target, stop and close of each trade, always shown with it (owner, 25 Dec 2026: "the target is not showing"). tests/test_sysaudit.py compares them with the rules.
const PLAN = {
  picks: ["none", "each leg at 2x its sell price", "settles at 17:30"], fly: ["none", "none, the wings limit the loss", "Saturday 17:04"],
  night: ["50% of the premium", "none, the wings limit the loss", "16:45"], down: ["80% of the premium", "none, the wings limit the loss", "17:04"], day: ["none", "none, the wing limits the loss", "16:45"],
};
const planOf = (s, title = "") => PLAN[s !== "solo" ? s : /Night Strangle/.test(title) ? "night" : /Down Strangle/.test(title) ? "down" : /Day Put/.test(title) ? "day" : ""];
const money = (v) => (v == null ? "—" : `$${n(v, 0)}`);

export default function TradeNow({ s, className = "" }) {
  const { data: v, error } = useFetch("/home/charts", 10000, { topic: null });
  const { data: b } = useFetch("/board", 20000, { topic: null });
  const now = useNow(b?.server_ts), me = S[s], open = (v?.open || []).find((x) => x.s === s), btc = b?.market?.btc;
  const next = (b?.coming || []).find((x) => x.name === me.name && x.state === "run" && x.ts > now - 60), idle = (b?.coming || []).find((x) => x.name === me.name);
  if (!v || !b) return <Card title="Trade" className={className} testid="trade-now"><Empty>{error ? `Could not load: ${error}` : "Loading the trade…"}</Empty></Card>;
  const lines = open ? null : next?.figures?.lines;
  const legs = open ? open.legs : (lines || []).map((l) => ({ side: l.side, type: l.type === "PUT" ? "P" : "C", k: l.strike, price: l.price, qty: l.lots / 1000 }));
  const g = open ? open.graph : payoffOf(legs, btc), end = open ? open.end : next?.ts;
  const own = payoffOf(legs, btc), far = own && btc ? Math.min(own.at(btc * 0.9), own.at(btc * 1.1)) : null;
  const plan = planOf(s, open ? open.title : next?.trade || next?.title);
  const credit = open ? open.credit : g?.credit, be = g?.breakeven || [], sold = (legs || []).filter((l) => l.side === "SELL");
  return (
    <Card title={open ? "Open trade" : "Next trade"} sub={open ? "paper, live prices" : "at prices now, paper size"} className={className} testid="trade-now">
      {!open && !next ? (
        <p className="text-[13px] text-slate-400">No entry applies at today's market type.{idle ? ` The next check is ${idle.time} ${idle.day}.` : ""}</p>
      ) : <>
        <div className="flex flex-wrap items-center gap-x-5 gap-y-3">
          {end && <Countdown ts={end} now={now} span={open ? Math.max(3600, open.end - open.in) : SPAN[s]} color={me.color} size={124} label={open ? "Ends" : "Entry"} sub={open ? (open.end_word === "buy back" ? "to buy-back" : "to settlement") : `to ${next.time} ${next.day}`} />}
          <div className="min-w-[180px] flex-1">
            <div className="text-[15px] font-semibold leading-snug" style={{ color: me.color }}>{open ? open.title : next.trade || next.title}</div>
            {open && <div className={`font-mono text-[28px] font-bold leading-tight ${tone(open.pnl)}`}>{open.pnl == null ? "—" : signedUsd(open.pnl, 0)}<span className="ml-2 font-sans text-[12px] font-normal text-slate-500">now</span></div>}
            <ul className="mt-1.5 space-y-0.5 text-[12.5px]">{(legs || []).map((l, i) => <li key={i} className="flex gap-2"><b className={`w-8 ${l.side === "SELL" ? "text-amber-300" : "text-teal-300"}`}>{l.side === "SELL" ? "Sell" : "Buy"}</b><span className="w-[88px] text-slate-200"><span className="font-mono">{n(l.k, 0)}</span> {l.type === "P" ? "put" : "call"}</span><span className="font-mono text-slate-400">${n(l.price, 1)}</span>{l.stop ? <span className="font-mono text-red-300">stop ${n(l.stop, 1)}</span> : null}</li>)}</ul>
          </div>
        </div>
        {plan && <dl className="mt-3 grid gap-x-4 gap-y-1.5 rounded-sm border border-line bg-panel2/50 px-3 py-2 text-[12.5px] sm:grid-cols-3" data-testid="trade-plan">{[["Target", plan[0], "text-teal-300"], ["Stop", plan[1], "text-red-300"], ["Closes at the latest", plan[2], "text-amber-300"]].map(([k, v, c]) => <div key={k}><dt className={`text-[11.5px] ${c}`}>{k}</dt><dd className="font-semibold leading-snug text-slate-100">{v}</dd></div>)}</dl>}
        <TargetOrders sold={sold} take={open ? open.take : next?.figures?.take} close={plan?.[2]} open={!!open} />
        {g ? <div className="mt-3"><Payoff g={g} btc={btc} H={170} lines={[...new Set(sold.map((l) => l.k))].map((k) => ({ x: k, label: `sold ${n(k / 1000, 1)}k`, color: me.color }))} /></div> : <p className="mt-3 text-[12.5px] text-slate-500">The profit graph appears when Delta shows prices for these options.</p>}
        {g && <dl className="mt-2 grid grid-cols-2 gap-x-2 gap-y-2 border-t border-line pt-2 sm:grid-cols-3"><Fig label="Premium" value={money(credit)} /><Fig label="Most it can make" value={money(g.best)} cls="text-teal-300" /><Fig label="If BTC jumps 10%" value={far == null ? "—" : signedUsd(far, 0)} cls={tone(far)} sub={s === "picks" ? "the worse side, if the 2x stops did not fill" : "the worse side"} /></dl>}
        {be.length > 0 && <p className="mt-2 text-[12.5px] text-slate-300">{be.length > 1 ? <>No loss if BTC ends between <b className="font-mono text-slate-50">{n(be[0], 0)}</b> and <b className="font-mono text-slate-50">{n(be[be.length - 1], 0)}</b>.</> : <>Break-even at <b className="font-mono text-slate-50">{n(be[0], 0)}</b>.</>}{btc ? <> BTC is at <span className="font-mono">{n(btc, 0)}</span>.</> : null}</p>}
        <p className="mt-1 text-[11px] text-slate-500">Move along the graph to see the result at any BTC price. Held to expiry, before fees{open ? "" : "; prices change until the entry"}.</p>
      </>}
    </Card>
  );
}
