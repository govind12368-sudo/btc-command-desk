import React, { useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Card, Empty } from "@/components/desk/ui";
import { useFetch } from "@/hooks/useFetch";
import { api } from "@/lib/api";

// Which strategies the Option Bot trades, on the demo account and on the real account (owner, 23 Dec 2026: "names, and next to them on / off").
// Shown on the Auto-Trade page and on the Option Bot page. The server (backend/optbot.py) checks every switch again.
const LINKS = { solo: "/solo-plan", picks: "/option-picks", fly: "/saturday-sl2x" };

export function Toggle({ on, disabled, label, onClick, danger }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={label} title={label} disabled={disabled} onClick={onClick}
      className={`relative h-6 w-11 shrink-0 rounded-full border transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${on ? (danger ? "border-red-400 bg-red-500/40" : "border-teal-400 bg-teal-500/40") : "border-line2 bg-base"}`}>
      <span className={`absolute top-[3px] h-4 w-4 rounded-full transition-all ${on ? `left-[22px] ${danger ? "bg-red-200" : "bg-teal-200"}` : "left-[3px] bg-slate-400"}`} />
    </button>
  );
}

/** d, reload: from the page when it already has the bot's data; else the card reads it itself. */
export default function BotStrategies({ d: given, reload: again, onPage }) {
  const own = useFetch("/optbot", given ? 0 : 15000, { topic: null });
  const d = given || own.data, reload = again || own.reload;
  const [busy, setBusy] = useState(null);
  if (!d) return <Card title="Strategies" testid="bot-strategies"><Empty>{own.error ? `Could not load: ${own.error}` : "Loading the strategies…"}</Empty></Card>;
  const L = d.live;
  const flip = async (kind, k, name, on) => {
    setBusy(kind + k);
    try { await api.post("/optbot", { action: kind === "demo" ? "demo_strat" : "live_strat", strat: k, value: on ? 0 : 1 }); toast.success(`${name}: ${kind} account ${on ? "off" : "on"}`); await reload(); }
    catch (e) { toast.error(e?.response?.data?.detail || e.message); } finally { setBusy(null); }
  };
  return (
    <Card title="Strategies" testid="bot-strategies" right={onPage ? null : <Link to="/option-bot" className="text-xs text-amber-400">Option Bot →</Link>}>
      <div className="grid grid-cols-[minmax(0,1fr)_84px_84px] items-center gap-x-3 border-b border-line pb-1.5 text-[12px] text-slate-500 sm:grid-cols-[minmax(0,1fr)_120px_120px]"><span>Strategy</span><span className="text-center">Demo account</span><span className="text-center">Real account</span></div>
      {Object.entries(L.practice).map(([k, p]) => {
        const demo = d.settings.demo[k], real = L.strats[k], done = p.done >= p.need, can = real || (done && !L.on);
        const why = real ? (L.on ? "Trading real money" : "Chosen for real. The main switch is off") : !done ? `Real unlocks after ${p.need} perfect demo trades in a row: ${p.done} so far` : L.on ? "Turn the main switch off to add it" : "Ready for the real account";
        return (
          <div key={k} className="grid grid-cols-[minmax(0,1fr)_84px_84px] items-center gap-x-3 border-b border-line/60 py-3 last:border-0 sm:grid-cols-[minmax(0,1fr)_120px_120px]" data-testid={`bot-strat-${k}`}>
            <span className="min-w-0"><Link to={LINKS[k]} className="text-[14px] font-semibold text-slate-100 hover:underline">{p.name}</Link><span className="block text-[13px] leading-snug text-slate-400">{why}</span></span>
            <span className="flex flex-col items-center gap-1"><Toggle on={demo} disabled={!!busy || (!demo && !d.testnet_key)} label={`${p.name} on the demo account`} onClick={() => flip("demo", k, p.name, demo)} /><span className={`text-[12px] ${demo ? "text-teal-300" : "text-slate-500"}`}>{demo ? "On" : "Off"}</span></span>
            <span className="flex flex-col items-center gap-1"><Toggle danger on={real} disabled={!!busy || !can} label={`${p.name} on the real account`} onClick={() => flip("real", k, p.name, real)} /><span className={`text-[12px] ${real ? "text-red-300" : "text-slate-500"}`}>{real ? "On" : done ? "Off" : "Locked"}</span></span>
          </div>
        );
      })}
      <p className="mt-2 text-[13px] leading-snug text-slate-400">{d.testnet_key ? "" : "Add the Testnet key first to use the demo account. "}Real account main switch: <b className={L.on ? "text-red-300" : "text-slate-200"}>{L.on ? "ON" : "OFF"}</b>{onPage ? "." : <>, on the <Link to="/option-bot" className="text-amber-400">Option Bot</Link> page.</>}</p>
    </Card>
  );
}
