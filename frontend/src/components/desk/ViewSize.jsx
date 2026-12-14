import React, { useEffect, useState } from "react";
import { Input, Btn } from "@/components/desk/forms";
import { n } from "@/lib/fmt";

// "Your size": the capital and leverage every figure on a strategy page is shown at (owner, 14 Dec 2026). View only, kept in this
// browser: it re-sizes the backtest, the paper journal and the ticket's lots; the paper bot keeps trading at its own settings.
const KEY = (k) => `viewsize:${k}`;

export function useViewSize(key, defaults) {
  const [cap, setCap] = useState(""), [lev, setLev] = useState("");
  const [ready, setReady] = useState(false);
  useEffect(() => {
    if (!defaults) return;
    let saved = null;
    try { saved = JSON.parse(localStorage.getItem(KEY(key)) || "null"); } catch { saved = null; }
    setCap(String(saved?.cap ?? defaults.cap ?? "")); setLev(String(saved?.lev ?? defaults.lev ?? "")); setReady(true);
  }, [key, defaults?.cap, defaults?.lev]); // eslint-disable-line react-hooks/exhaustive-deps
  const save = (c, l) => { setCap(c); setLev(l); try { localStorage.setItem(KEY(key), JSON.stringify({ cap: Number(c), lev: Number(l) })); } catch { /* storage may be unavailable */ } };
  return { cap, lev, ready, setCap: (c) => save(c, lev), setLev: (l) => save(cap, l), reset: () => { try { localStorage.removeItem(KEY(key)); } catch { /* ignore */ } setCap(String(defaults?.cap ?? "")); setLev(String(defaults?.lev ?? "")); },
    size: { cap: Number(cap) || 0, lev: Number(lev) || 0 } };
}

/** The bar. `rule` = one line on how this strategy turns capital x leverage into lots; `bot` = the paper bot's own size, when it has one. */
export function ViewSizeBar({ vs, rule, bot, testid = "view-size" }) {
  const pos = vs.size.cap * vs.size.lev;
  return (
    <div className="rounded-lg border border-amber-400/40 bg-amber-500/[0.04] px-4 py-2.5" data-testid={testid}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-[13px] font-semibold text-amber-200">Your size for every figure on this page</span>
          <label className="flex items-center gap-2 whitespace-nowrap text-[12.5px] text-slate-300">Capital ($)
            <span className="w-28"><Input data-testid={`${testid}-capital`} type="number" min="0" step="any" value={vs.cap} onChange={(e) => vs.setCap(e.target.value)} onWheel={(e) => e.currentTarget.blur()} /></span></label>
          <label className="flex items-center gap-2 whitespace-nowrap text-[12.5px] text-slate-300">Leverage (x)
            <span className="w-20"><Input data-testid={`${testid}-leverage`} type="number" min="0" step="any" value={vs.lev} onChange={(e) => vs.setLev(e.target.value)} onWheel={(e) => e.currentTarget.blur()} /></span></label>
          <span className="text-[12.5px] text-slate-300">= position <b className="font-mono text-slate-50">${n(pos, 0)}</b></span>
          <Btn tone="ghost" onClick={vs.reset} data-testid={`${testid}-reset`}>Reset</Btn>
        </div>
        <div className="text-[11.5px] text-slate-400">{bot ? <>Paper bot trades at <b className="text-slate-200">${n(bot.cap, 0)} × {n(bot.lev, 0)}x</b>; this bar does not change it.</> : "View only: nothing on the server changes."}</div>
      </div>
      {rule && <div className="mt-1 text-[11.5px] text-slate-500">{rule}</div>}
    </div>
  );
}
