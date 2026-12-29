import React, { useCallback, useRef } from "react";
import { useSearchParams } from "react-router-dom";

// The same four tabs on every strategy page (owner's review, 29 Dec 2026): Today = what to do now, Rule = how it works, Results = the backtest, Records = the practice trades.
// The tab is in the address (?tab=results), so the browser's back button, a bookmark and an email link open the right one. The TRADE / SKIP call stays above the tabs on every tab.
export const FOUR = [["today", "Today"], ["rule", "Rule"], ["results", "Results"], ["records", "Records"]];
const ALIAS = { paper: "records", backtest: "results" };           // the names used in older links and emails

export function usePageTab(items = FOUR) {
  const [params, setParams] = useSearchParams();
  const raw = params.get("tab"), want = ALIAS[raw] || raw, tab = items.some(([k]) => k === want) ? want : items[0][0];
  const go = useCallback((k) => setParams((p) => { const x = new URLSearchParams(p); if (k === items[0][0]) x.delete("tab"); else x.set("tab", k); return x; }, { replace: false }), [setParams, items]);
  return [tab, go];
}

export default function PageTabs({ items = FOUR, value, onChange, note }) {
  const top = useRef(null), row = useRef(null);
  const pick = (k) => {
    onChange(k);
    const y = top.current?.getBoundingClientRect().top ?? 0;       // already scrolled into the page: the new tab starts at its own beginning
    if (y < 70) window.scrollTo({ top: window.scrollY + y - 74 });
  };
  const key = (e) => {
    const i = items.findIndex(([k]) => k === value), j = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: items.length - 1 }[e.key];
    if (j == null) return;
    e.preventDefault();
    const x = items[(j + items.length) % items.length][0];
    pick(x); row.current?.querySelector(`[data-key="${x}"]`)?.focus();
  };
  return (
    <>
      <div ref={top} aria-hidden="true" />
      <div className="sticky top-[70px] z-20 -mx-3 flex items-end justify-between gap-4 border-b border-line bg-base/95 px-3 backdrop-blur sm:-mx-4 sm:px-4" data-testid="page-tabs">
        <div ref={row} role="tablist" onKeyDown={key} className="grid w-full auto-cols-fr grid-flow-col sm:flex sm:w-auto sm:gap-1">
          {items.map(([k, label]) => (
            <button key={k} type="button" role="tab" data-key={k} data-testid={`page-tab-${k}`} aria-selected={value === k} tabIndex={value === k ? 0 : -1} onClick={() => pick(k)}
              className={`-mb-px border-b-2 px-2 py-2.5 text-[15px] font-semibold transition-colors sm:px-4 ${value === k ? "border-amber-400 text-amber-300" : "border-transparent text-slate-300 hover:text-white"}`}>{label}</button>))}
        </div>
        {note && <p className="hidden pb-2.5 text-[13px] text-slate-400 md:block">{note}</p>}
      </div>
    </>
  );
}
