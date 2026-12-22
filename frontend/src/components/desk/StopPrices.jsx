import React, { useState } from "react";
import { Input } from "@/components/desk/forms";
import { n } from "@/lib/fmt";

// Option Picks' stop-loss prices for the open trade (owner, 22 Dec 2026): each sold leg is bought back on its own when its price reaches 2x what it
// was sold for. The site's paper trade has its own sell prices; the owner types his real ones to get the stop for his own order. Kept in this
// browser for the day only. It calculates: nothing here places an order.
const LEGS = [["P", "Put"], ["C", "Call"]];
const money = (v) => (v == null ? "—" : `$${n(v, 1)}`);
const slOf = (sold) => (Number(sold) > 0 ? Math.round(Number(sold) * 20) / 10 : null);          // 2x, on Delta's 0.1 price step
const today = () => new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
const KEY = "optpicks:my-sell-prices";
const load = () => { try { const x = JSON.parse(localStorage.getItem(KEY) || "{}"); return x.day === today() ? x : {}; } catch { return {}; } };

/** Room left before the stop: how far the price now is on the way from the sell price to the stop. */
function Room({ sold, now, sl }) {
  if (now == null || !sold || !sl) return <span className="text-slate-500">—</span>;
  if (now >= sl) return <span className="font-semibold text-red-300">at the stop</span>;
  const used = Math.max(0, Math.min(1, (now - sold) / (sl - sold))), near = used >= 0.6;
  return (
    <span className="inline-flex items-center gap-2 whitespace-nowrap"><span className="h-1.5 w-16 overflow-hidden rounded-full bg-line"><span className={`block h-full ${near ? "bg-red-400" : "bg-teal-400"}`} style={{ width: `${used * 100}%` }} /></span>
      <span className={near ? "text-red-300" : "text-slate-300"}>{money(sl - now)} left</span></span>);
}

/** legs: [{type, strike, sold, stop, now, status, stop_ist, exit}] of the paper trade, or null before the entry. */
export function StopPrices({ legs, className = "" }) {
  const [mine, setMine] = useState(load);
  const set = (k) => (e) => { const v = { ...mine, day: today(), [k]: e.target.value }; setMine(v); try { localStorage.setItem(KEY, JSON.stringify(v)); } catch { /* storage may be unavailable */ } };
  const by = Object.fromEntries((legs || []).map((l) => [l.type, l]));
  return (
    <div className={className} data-testid="stop-prices">
      {legs?.length > 0 && (
        <div className="grid gap-2 sm:grid-cols-2">{LEGS.map(([k, name]) => { const l = by[k]; if (!l) return null; const hit = l.status === "STOPPED"; return (
          <div key={k} className={`rounded-md border px-3 py-2 ${hit ? "border-red-500/60 bg-red-500/10" : "border-line2 bg-panel2/60"}`} data-testid={`sl-${k}`}>
            <div className="text-[12.5px] text-slate-200">{name} <span className="font-mono">{n(l.strike, 0)}</span> <span className="text-slate-400">sold at {money(l.sold)}</span></div>
            {hit ? <div className="mt-0.5 text-[14px] font-semibold text-red-300">Stop hit{l.stop_ist ? ` at ${l.stop_ist}` : ""}, bought back at {money(l.exit)}</div> : <>
              <div className="mt-0.5 flex items-baseline gap-2"><span className="text-[12px] text-slate-400">SL price</span><span className="font-mono text-[20px] font-bold text-red-300" data-testid={`sl-price-${k}`}>{money(l.stop)}</span></div>
              <div className="flex flex-wrap items-center justify-between gap-x-3 text-[12px] text-slate-400"><span>Price now <span className="font-mono text-slate-100">{money(l.now)}</span></span><Room sold={l.sold} now={l.now} sl={l.stop} /></div></>}
          </div>); })}</div>)}
      <div className="mt-2 rounded-md border border-line bg-panel2/40 px-3 py-2">
        <div className="text-[12px] text-slate-300">Your own trade: type the price you sold at, and set the SL shown</div>
        <div className="mt-1.5 grid gap-x-6 gap-y-2 sm:grid-cols-2">{LEGS.map(([k, name]) => { const sl = slOf(mine[k]), l = by[k]; return (
          <div key={k} className="flex flex-wrap items-center gap-2 text-[12.5px] text-slate-300"><label className="flex items-center gap-2">{name} sold at<span className="w-20"><Input type="number" min="0" step="any" inputMode="decimal" data-testid={`sl-mine-${k}`} value={mine[k] || ""} onWheel={(e) => e.currentTarget.blur()} onChange={set(k)} /></span></label>
            <span>SL <span className="font-mono text-[15px] font-bold text-red-300" data-testid={`sl-mine-price-${k}`}>{money(sl)}</span></span>{sl && l?.now != null && l.status !== "STOPPED" ? <Room sold={Number(mine[k])} now={l.now} sl={sl} /> : null}</div>); })}</div>
        <p className="mt-1.5 text-[11.5px] leading-snug text-slate-500">On Delta, set one stop for each option: buy, stop-market, trigger on mark price, reduce-only, the same lots you sold. Set the two separately; if one is hit, leave the other running to 17:30.</p>
      </div>
    </div>
  );
}
