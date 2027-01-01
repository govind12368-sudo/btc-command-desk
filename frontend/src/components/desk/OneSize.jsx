import React, { useEffect, useRef, useState } from "react";
import { api, errText } from "@/lib/api";
import { Input } from "@/components/desk/forms";
import { n, signedUsd } from "@/lib/fmt";
import { useFetch } from "@/hooks/useFetch";
import { qtyFor, soloLev, soloQty, typeLeverage } from "@/lib/sizing";

// One capital and one leverage for a whole strategy page (owner, 29 Dec 2026: "only one capital and leverage option ... change every figure of this page"). Typing changes the
// figures at once; a second later it is saved on the server, so the signal, the lots in the email and the next practice trade use the same two numbers. An open trade keeps its size.
const MIN = 100, MAX = 1000000, LMAX = 50;

export function useOneSize(s, server, onSaved) {
  const [v, setV] = useState(null), [msg, setMsg] = useState(null), timer = useRef(null), dirty = useRef(false);
  useEffect(() => { if (server?.cap != null && !dirty.current) setV({ cap: String(server.cap), lev: String(server.lev) }); }, [server?.cap, server?.lev]);
  useEffect(() => () => clearTimeout(timer.current), []);
  const size = { cap: Number(v?.cap) || 0, lev: Number(v?.lev) || 0 };
  const set = (k, x) => {
    const nx = { ...v, [k]: x }; setV(nx); dirty.current = true; clearTimeout(timer.current);
    const c = Number(nx.cap), l = Number(nx.lev);
    if (!(c >= MIN && c <= MAX)) { setMsg({ bad: true, text: `Capital: $${n(MIN, 0)} to $${n(MAX, 0)}` }); return; }
    if (!(l >= 1 && l <= LMAX)) { setMsg({ bad: true, text: `Leverage: 1x to ${LMAX}x` }); return; }
    setMsg({ text: "Saving…" });
    timer.current = setTimeout(async () => {
      try { await api.post("/strategy-size", { s, capital: c, leverage: l }); dirty.current = false; await onSaved?.(); setMsg({ ok: true, text: "Saved. The signal and the next trade use it" }); } catch (e) { setMsg({ bad: true, text: errText(e) }); }
    }, 1100);
  };
  return { v, set, size, msg, ready: !!v };
}

const Box = ({ label, pre, post, value, onChange, testid, w }) => (
  <label className="block"><span className="block text-[13.5px] text-slate-300">{label}</span>
    <span className="mt-1 flex items-center gap-1.5 font-mono text-[22px] font-bold text-amber-300">{pre}<span className={w}><Input type="number" min="0" step="any" inputMode="decimal" value={value} data-testid={testid} style={{ fontSize: 22, height: 46, fontWeight: 700 }} onWheel={(e) => e.currentTarget.blur()} onChange={(e) => onChange(e.target.value)} /></span>{post}</span></label>
);

/** What Delta blocks and what is paid for each option, at the typed size. legs: [{side, type, k, price, lots}] from the call; nSold: options sold. */
function plan(size, btc, legs, nSold, trade) {
  const lots = Math.round((trade ? soloQty(size.cap, size.page, { ...trade, nlegs: nSold, spot: btc }) : qtyFor(size.cap, size.lev, nSold, btc)) * 1000), real = trade ? (lots * nSold * btc) / 1000 / Math.max(size.cap, 1) : size.lev, type = typeLeverage(real), full = legs.find((l) => l.side === "SELL")?.lots || 0;
  const fee = (px) => 1.18 * Math.min(0.0001 * btc, 0.035 * Math.max(px || 0, 0));
  const rows = legs.map((l) => { const x = l.side === "SELL" || !full ? lots : Math.floor(lots * Math.min(1, l.lots / full) + 1e-6), q = x / 1000;
    return { ...l, lots: x, block: l.side === "SELL" ? (q * btc) / type : 0, cash: l.price == null ? null : (l.side === "SELL" ? 1 : -1) * l.price * q, fee: fee(l.price) * q }; });
  const sold = rows.filter((r) => r.side === "SELL"), bought = rows.filter((r) => r.side === "BUY"), block = sold.reduce((a, r) => a + r.block, 0), pay = -bought.reduce((a, r) => a + (r.cash || 0), 0), fees = rows.reduce((a, r) => a + r.fee, 0), get = sold.reduce((a, r) => a + (r.cash || 0), 0);
  const open = sold.filter((r) => !bought.some((b) => b.type === r.type && b.lots >= r.lots));
  const side = (t) => { const s0 = sold.find((r) => r.type === t), b = bought.find((r) => r.type === t); return s0 && b ? (Math.abs(s0.k - b.k) * s0.lots) / 1000 : 0; };
  return { rows, lots, type, real, block, pay, fees, get, used: block + pay + fees, left: size.cap - block - pay - fees, worst: rows.length && !open.length ? get - pay - 2 * fees - Math.max(side("put"), side("call")) : null, open };
}

/** The bar with the two boxes, and under it the money of each option. */
export function OneSizeBar({ s, vs, forms }) {
  const { data } = useFetch(`/trade-call?s=${s}`, 10000, { topic: null });
  if (!vs.ready) return null;
  const c = data?.calls?.[0], btc = c?.btc, legs = c?.legs || [], sold = legs.filter((l) => l.side === "SELL").length;
  const solo = s === "solo", kind = solo ? c?.pick : null, lev = kind ? soloLev(kind, vs.size.lev) : vs.size.lev;      // One Trade Plan: the coming trade's own part of the page's leverage
  const part = solo ? c?.part || 1 : 1;                 // Five Shield, rule 3: half the lots of a Day Put near the 3-day high
  const p = btc && sold ? plan({ ...vs.size, lev, page: vs.size.lev }, btc, legs, sold, kind ? { kind, part, jump: c?.jump } : null) : null, type = p?.type || typeLeverage(solo ? 4 : lev), x = (v) => n(v, v % 1 ? 1 : 0);
  const word = (l) => `${l.side === "SELL" ? "Sell" : "Buy"} ${n(l.k, 0)} ${l.type}`;
  return (
    <section className="rounded-lg border-2 border-amber-400/60 bg-amber-500/[0.05]" data-testid="one-size">
      <div className="grid grid-cols-2 items-end gap-x-5 gap-y-3 px-4 py-4 sm:flex sm:flex-wrap sm:gap-x-7 sm:gap-y-4">
        <Box label="Capital" pre="$" value={vs.v.cap} onChange={(x) => vs.set("cap", x)} testid="size-capital" w="w-full max-w-40" />
        <Box label={solo ? "Highest leverage" : "Leverage"} post="x" value={vs.v.lev} onChange={(x) => vs.set("lev", x)} testid="size-leverage" w="w-24" />
        <div className="sm:min-w-[190px]"><p className="text-[13.5px] text-slate-300">Options you sell, in total</p><p className="mt-1 font-mono text-[22px] font-bold leading-[46px] text-slate-50">{p && solo ? `$${n(p.real * vs.size.cap, 0)}` : solo ? "—" : `$${n(vs.size.cap * lev, 0)}`}</p></div>
        <div><p className="text-[13.5px] text-slate-300">Type this leverage on Delta</p><p className="mt-1 font-mono text-[22px] font-bold leading-[46px] text-slate-50" data-testid="size-type">{type}x</p></div>
        <p className={`col-span-2 text-[13.5px] sm:min-w-[200px] sm:flex-1 sm:pb-3 ${vs.msg?.bad ? "font-semibold text-red-300" : vs.msg?.ok ? "text-teal-300" : "text-slate-400"}`} role="status" data-testid="size-msg">{vs.msg?.text || "Every figure on this page follows these two numbers"}</p>
      </div>
      {solo && <p className="border-t border-line px-4 py-2.5 text-[14px] text-slate-200" data-testid="size-solo">Loss limit: a 10% jump of BTC costs at most <b className="font-mono text-slate-50">${n(vs.size.cap / 10, 0)}</b> (10% of your capital). The lots follow from it{p ? <>, now <b className="font-mono text-slate-50">{n(p.real, 1)}x</b> your capital</> : null}. The leverage above is only the highest a trade may use.{part < 1 ? <b className="text-amber-300"> Half the lots now: BTC is within 1% of its 3-day high.</b> : null}</p>}
      <div className="border-t border-line px-4 py-3" data-testid="size-legs">
        {p ? <>
          <div className="overflow-x-auto scroll-thin"><table className="desk-table"><thead><tr><th>Option</th><th className="num">Lots</th><th className="num">BTC</th><th className="num">Money blocked</th><th className="num">You get / pay</th></tr></thead>
            <tbody>{p.rows.map((l) => <tr key={`${l.side}${l.type}${l.k}`}><td className={`whitespace-nowrap text-[14px] font-semibold ${l.side === "SELL" ? "text-amber-300" : "text-teal-300"}`}>{word(l)}</td><td className="num text-[16px] font-bold text-slate-50">{n(l.lots, 0)}</td><td className="num">{(l.lots / 1000).toFixed(3)}</td><td className="num">{l.block ? `$${n(l.block, 0)}` : "none"}</td><td className={`num ${l.cash > 0 ? "text-teal-300" : "text-slate-300"}`}>{l.cash == null ? "—" : signedUsd(l.cash)}</td></tr>)}</tbody></table></div>
          <dl className="mt-3 flex flex-wrap gap-x-8 gap-y-2 text-[13.5px]">
            {[["Capital used", `$${n(p.used, 0)}`, "text-slate-50"], ["Stays free", `$${n(p.left, 0)}`, p.left < 0 ? "text-red-300" : "text-teal-300"], ["Most you can lose", p.worst == null ? "no limit" : `${signedUsd(p.worst, 0)} (${n((Math.abs(p.worst) / Math.max(vs.size.cap, 1)) * 100, 0)}%)`, "text-red-300"]].map(([k, x, cl]) => <div key={k}><dt className="text-slate-400">{k}</dt><dd className={`font-mono text-[17px] font-bold ${cl}`}>{x}</dd></div>)}
          </dl>
          {p.open.length > 0 && <p className="mt-2 text-[13.5px] font-semibold text-red-300">Delta lists no full protection for the {p.open.map((l) => l.type).join(" and the ")} now, so that side has no limit.</p>}
          {s === "fly" && vs.size.lev > 18 && <p className="mt-2 text-[13.5px] font-semibold text-red-300">Above 18x Delta can close a sold option by itself before the protection 5% away starts to help.</p>}
          <p className="mt-2 text-[13px] text-slate-400">At the prices now, with BTC at ${n(btc, 0)}. An estimate: Delta shows the real margin.</p>
        </> : solo ? <p className="text-[14px] text-slate-200">The lots come from the prices of the day: in total usually 3x to 4x your capital. They show here on the day of the trade.</p> : <ul className="grid gap-x-8 gap-y-1.5 text-[14px] text-slate-200 sm:grid-cols-2">{(forms || []).map(([t, k]) => <li key={t}>{t}: <b className="font-mono text-slate-50">{btc ? `${n(Math.round(qtyFor(vs.size.cap, vs.size.lev, k, btc) * 1000), 0)} lots` : "—"}</b>{s === "fly" ? "" : k > 1 ? " on the put and the same on the call" : " on the put"}</li>)}{!forms && <li className="text-slate-400">The lots of each option show here when Delta lists the prices.</li>}</ul>}
      </div>
    </section>
  );
}
