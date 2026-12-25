import React, { useEffect, useState } from "react";
import { Input } from "@/components/desk/forms";
import { n } from "@/lib/fmt";

// The buy-back order of each sold option, so the owner can place them on Delta right after selling and does not have to watch (owner, 25 Dec 2026).
// The price is what is left of the option's own sell price at the target: 80% target = sell price / 5, 50% = sell price / 2, rounded down to Delta's
// $0.10 step. Same arithmetic as backend/solo.py order_price(). It shows prices only: nothing is sent to Delta.
export const orderPrice = (sell, take) => (sell > 0 && take ? Math.max(0.1, Math.floor(sell * (1 - take) * 10 + 1e-6) / 10) : null);

/** sold: [{type: "P"/"C", k, price}] · take: 0.8 or 0.5 · close: "17:04" · open: the trade is running (else prices now) */
export default function TargetOrders({ sold, take, close, open }) {
  const key = (sold || []).map((l) => `${l.type}${l.k}`).join("-");
  const [mine, setMine] = useState({});
  useEffect(() => { setMine({}); }, [key]);
  if (!take || !sold?.length || sold.some((l) => l.price == null)) return null;
  const div = Math.round(1 / (1 - take));
  return (
    <section className="mt-3 rounded-md border border-teal-400/50 bg-teal-500/[0.06] px-3 py-2.5" data-testid="target-orders">
      <h3 className="text-[14px] font-semibold text-slate-50">Target orders: {Math.round(take * 100)}% profit</h3>
      <p className="mt-0.5 text-[12.5px] leading-snug text-slate-300">{open ? "If you sold these options, place these two buy orders on Delta now. They wait there, so you do not have to watch." : "At prices now. The final prices show here when the trade opens."}</p>
      <ul className="mt-2 grid gap-2 sm:grid-cols-2">{sold.map((l) => { const id = `${l.type}${l.k}`, typed = mine[id], sell = typed === undefined || typed === "" ? l.price : Number(typed); const name = l.type === "P" ? "put" : "call"; return (
        <li key={id} className="rounded-md bg-panel2 px-3 py-2" data-testid={`target-${l.type}`}>
          <div className="text-[12.5px] text-slate-300">Buy back <b className="font-mono text-slate-50">{n(l.k, 0)}</b> {name} at</div>
          <div className="font-mono text-[24px] font-bold leading-tight text-teal-300">{orderPrice(sell, take) == null ? "—" : `$${n(orderPrice(sell, take), 1)}`}</div>
          <label className="mt-1 flex items-center gap-2 whitespace-nowrap text-[12px] text-slate-400">You sold at $
            <span className="w-24"><Input type="number" min="0" step="any" inputMode="decimal" aria-label={`Your sell price of the ${name}`} placeholder={n(l.price, 1)} value={typed ?? ""} onWheel={(e) => e.currentTarget.blur()} onChange={(e) => setMine((m) => ({ ...m, [id]: e.target.value }))} /></span></label>
        </li>); })}</ul>
      <p className="mt-2 text-[12.5px] leading-snug text-slate-300">Order type <b className="text-slate-100">Limit</b>, with <b className="text-slate-100">Reduce only</b>, same lots as you sold. If your own sell price is different, type it: the order is your price ÷ {div}. Not filled by <b className="font-mono text-slate-100">{close}</b>: buy it back then.</p>
    </section>
  );
}
