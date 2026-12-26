import React, { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, errText } from "@/lib/api";
import { Card, Empty, Note } from "@/components/desk/ui";
import { Btn, Field, Input } from "@/components/desk/forms";
import { n, signedUsd } from "@/lib/fmt";

// Lot Calculator, Closing Bell tab (owner, 26 Dec 2026). The decision and the lots come from the signal's own code on the server (backend/closing.py calc), so this tab and the
// Closing Bell page can never disagree on the same prices. It only calculates: no order is placed.
const usd = (v, d = 0) => (v == null ? "—" : `${v < 0 ? "−" : ""}$${n(Math.abs(v), d)}`);
const pct = (v, d = 0) => (v == null ? "—" : `${v < 0 && Number((Math.abs(v) * 100).toFixed(d)) ? "−" : ""}${n(Math.abs(v) * 100, d)}%`);
const tone = (v) => (v > 0 ? "text-teal-300" : v < 0 ? "text-red-300" : "text-slate-200");
const num = (v) => (v === "" || v == null || Number.isNaN(Number(v)) ? null : Number(v));
const SIZE = { 0.5: "Half size", 1: "Normal size", 1.5: "1.5 times size" };
const STORE = "lotcalc.closing.v1", POLL = 10000;
const PRICES = ["price", "strike", "put", "call", "put_mark", "call_mark", "put_wing", "call_wing", "put_wing_strike", "call_wing_strike"];
const load = () => { try { return JSON.parse(window.localStorage.getItem(STORE) || "{}"); } catch { return {}; } };
const Box = ({ label, hint, ...p }) => <Field label={label} hint={hint}><Input type="number" min="0" step="any" inputMode="decimal" onWheel={(e) => e.currentTarget.blur()} {...p} /></Field>;

function Tile({ label, value, sub, cls = "text-slate-50", testid }) {
  return (
    <div className="min-w-0 rounded-lg border border-line bg-panel2/60 px-3 py-2.5" data-testid={testid}>
      <div className="text-[12px] leading-snug text-slate-400">{label}</div>
      <div className={`mt-0.5 font-mono text-[20px] font-bold leading-snug ${cls}`}>{value}</div>
      <div className="text-[11.5px] leading-snug text-slate-400">{sub}</div>
    </div>
  );
}

export default function ClosingCalc({ Chart, WhatIf }) {
  const saved = useRef(load()).current;
  const [v, setV] = useState({ capital: saved.capital ?? "", leverage: saved.leverage ?? "", lots: saved.lots ?? "" });
  const [mode, setMode] = useState(saved.mode === "own" ? "own" : "signal"), [live, setLive] = useState(true), [q, setQ] = useState(null), [busy, setBusy] = useState(false), [res, setRes] = useState(null), [err, setErr] = useState(null);
  const set = (k, typed) => (e) => { const x = e.target.value; setV((s) => ({ ...s, [k]: x })); if (typed) setLive(false); };
  useEffect(() => { try { window.localStorage.setItem(STORE, JSON.stringify({ capital: v.capital, leverage: v.leverage, lots: v.lots, mode })); } catch { /* private mode */ } }, [v.capital, v.leverage, v.lots, mode]);

  const seq = useRef(0);
  const pull = async () => {
    const id = ++seq.current; setBusy(true);
    try {
      const r = (await api.get("/closing/calc/live")).data;
      if (id !== seq.current) return;
      setQ(r);
      setV((s) => ({ ...s, capital: s.capital === "" ? String(r.settings.capital) : s.capital, leverage: s.leverage === "" ? String(r.settings.leverage) : s.leverage,
        ...(r.ok ? Object.fromEntries(PRICES.map((k) => [k, String(Math.round(r[k] * 100) / 100)])) : r.price ? { price: String(r.price) } : {}) }));
    } catch (e) { if (id === seq.current) setQ({ ok: false, note: `Delta did not answer: ${errText(e)}` }); }
    if (id === seq.current) setBusy(false);
  };
  useEffect(() => {
    if (!live) return undefined;
    pull();
    const t = setInterval(() => { if (document.visibilityState === "visible") pull(); }, POLL);
    return () => { clearInterval(t); seq.current += 1; };
  }, [live]);

  const body = JSON.stringify({ ...Object.fromEntries(["capital", "leverage", ...PRICES].map((k) => [k, num(v[k])])), ...(mode === "own" ? { lots: num(v.lots) ?? 0 } : {}) });
  const cs = useRef(0);
  useEffect(() => {
    const id = ++cs.current;
    const t = setTimeout(async () => { try { const r = (await api.post("/closing/calc", JSON.parse(body))).data; if (id === cs.current) { setRes(r); setErr(null); } } catch (e) { if (id === cs.current) setErr(errText(e)); } }, 180);
    return () => clearTimeout(t);
  }, [body]);

  const early = live && !!q?.early;
  /** A normal day at 5:01 PM: each option about 0.11% of BTC's price. */
  const example = () => { const p = num(v.price), k = num(v.strike), one = Math.round(p * 0.0011); setLive(false); setV((s) => ({ ...s, put: String(one), call: String(one + 5), put_mark: String(one + 2), call_mark: String(one + 7), put_wing: "1", call_wing: "1", put_wing_strike: String(k - 800), call_wing_strike: String(k + 800) })); };
  const d = res?.decision, skip = d?.action === "SKIP";
  const until = q?.signal_ts ? new Date(q.signal_ts * 1000).toLocaleString("en-GB", { timeZone: "Asia/Kolkata", weekday: "short", day: "numeric", month: "short" }) : null;
  return (
    <div className="grid gap-3 xl:grid-cols-[340px_minmax(0,1fr)]" data-testid="closing-calc">
      <div className="space-y-3">
        <Card title="Your numbers" testid="cc-inputs">
          <div className="grid grid-cols-2 gap-x-3 gap-y-2.5">
            <Box label="Capital ($)" data-testid="cc-capital" value={v.capital} onChange={set("capital")} />
            <Box label="Size leverage (x)" data-testid="cc-leverage" value={v.leverage} onChange={set("leverage")} />
          </div>
          <div className="mt-3" role="group" aria-label="Lots"><div className="mb-1 text-[12px] text-slate-400">Lots</div>
            <div className="flex rounded-md border border-line2 p-0.5">{[["signal", "By the signal"], ["own", "My own lots"]].map(([k, t]) => <button key={k} type="button" aria-pressed={mode === k} data-testid={`cc-mode-${k}`} onClick={() => { setMode(k); if (k === "own" && !v.lots) setV((s) => ({ ...s, lots: "200" })); }} className={`flex-1 rounded px-2 py-1.5 text-[13px] font-semibold ${mode === k ? "bg-amber-400 text-[#080a0d]" : "text-slate-300 hover:text-white"}`}>{t}</button>)}</div>
            {mode === "own" && <div className="mt-2"><Box label="Lots in both automations" data-testid="cc-lots" value={v.lots} onChange={set("lots")} /></div>}</div>
        </Card>
        <Card title="Prices, $ for 1 BTC" testid="cc-prices" right={<span className={`text-[12px] ${live ? "text-teal-300" : "text-amber-300"}`}>{live ? `Live${q?.fetched_ist ? ` ${q.fetched_ist}` : ""}` : "Typed by you"}</span>}>
          <div className="grid grid-cols-2 gap-x-3 gap-y-2.5">
            <Box label="BTC price" data-testid="cc-price" value={v.price ?? ""} onChange={set("price", true)} /><Box label="Strike you sell" value={v.strike ?? ""} onChange={set("strike", true)} />
            <Box label="Put bid" data-testid="cc-put" value={v.put ?? ""} onChange={set("put", true)} /><Box label="Call bid" data-testid="cc-call" value={v.call ?? ""} onChange={set("call", true)} />
            <Box label="Put mark price" value={v.put_mark ?? ""} onChange={set("put_mark", true)} /><Box label="Call mark price" value={v.call_mark ?? ""} onChange={set("call_mark", true)} />
            <Box label="Protection: put strike" value={v.put_wing_strike ?? ""} onChange={set("put_wing_strike", true)} /><Box label="Protection: call strike" value={v.call_wing_strike ?? ""} onChange={set("call_wing_strike", true)} />
            <Box label="Protection: put ask" value={v.put_wing ?? ""} onChange={set("put_wing", true)} /><Box label="Protection: call ask" value={v.call_wing ?? ""} onChange={set("call_wing", true)} />
          </div>
          <div className="mt-3">{live ? <Btn tone="ghost" disabled={busy} onClick={pull}>Refresh</Btn> : <Btn data-testid="cc-live" onClick={() => setLive(true)}>Back to live prices</Btn>}</div>
          {live && q && !q.ok && <Note tone="amber" className="mt-2">{q.note}</Note>}
        </Card>
      </div>
      <div className="min-w-0 space-y-3">
        {err && <Note tone="red">Could not calculate: {err}</Note>}
        {early && d ? (
          <section className="rounded-lg border-2 border-amber-400/50 bg-amber-500/[0.05] px-4 py-4" data-testid="cc-early">
            <p className="font-mono text-[34px] font-bold leading-none text-amber-300">NOT YET</p>
            <p className="mt-2 max-w-[70ch] text-[14px] leading-relaxed text-slate-200">The signal for {until} comes at 5:01 PM on the <Link to="/closing-bell" className="text-amber-300 underline">Closing Bell page</Link>. The prices on the left are from now, hours before the trade, and will be much lower then. So a result from them would be wrong.</p>
            <div className="mt-4 overflow-x-auto"><table className="desk-table" data-testid="cc-sizes"><thead><tr><th>Size at 5:01 PM</th><th className="num">Both bids together</th><th className="num">Lots in both automations</th><th className="num">Leverage on Delta</th></tr></thead>
              <tbody>{res.sizes.map((x, i) => <tr key={x.step}><td className="font-semibold text-slate-100">{SIZE[x.step]}</td><td className="num">{i === 2 ? `${usd(x.from)} or more` : i === 1 ? `${usd(x.from)} to ${usd(res.sizes[2].from)}` : `under ${usd(res.sizes[1].from)}`}</td><td className="num text-[15px] font-bold text-amber-300">{n(x.lots, 0)}</td><td className="num">{x.delta_leverage}x</td></tr>)}</tbody></table></div>
            <div className="mt-4 flex flex-wrap items-center gap-3"><Btn data-testid="cc-example" onClick={example}>Try with example prices</Btn><span className="text-[13px] text-slate-400">or type your own prices on the left</span></div>
          </section>
        ) : !d ? <Card><Empty>{res?.missing?.length ? `Still needed: ${res.missing.join(", ")}.` : res?.warnings?.[0]?.text || "Calculating…"}</Empty></Card> : (
          <>
            <section className={`flex flex-wrap items-center justify-between gap-x-6 gap-y-3 rounded-lg border-2 px-4 py-3.5 ${skip ? "border-red-400/70 bg-red-500/[0.08]" : "border-teal-400/70 bg-teal-500/[0.08]"}`} data-testid="cc-decision" aria-live="polite">
              <div><p className={`font-mono text-[40px] font-bold leading-none ${skip ? "text-red-300" : "text-teal-300"}`}>{d.action}</p><p className="mt-1.5 text-[14px] text-slate-200">{d.why}.</p></div>
              {!skip && <div><p className="text-[13px] text-slate-400">{SIZE[d.step]} by the rule</p><p className="font-mono text-[28px] font-bold leading-tight text-slate-50" data-testid="cc-signal-lots">{n(res.signal_lots, 0)} lots</p></div>}
              <ul className="space-y-1 text-[13px] text-slate-300">{d.checks.map((c) => <li key={c.key} className="flex justify-between gap-5"><span>{c.label}</span><b className={`font-mono ${c.ok ? "text-teal-300" : "text-red-300"}`}>{c.key === "put" ? usd(c.value, 1) : pct(c.value)}</b></li>)}
                <li className="flex justify-between gap-5"><span>Both bids together</span><b className="font-mono text-slate-50">{usd(d.premium, 1)} ({pct(d.ratio, 2)} of BTC)</b></li></ul>
            </section>
            {res.warnings.map((w) => <Note key={w.text} tone={w.level === "red" ? "red" : "amber"}>{w.text}</Note>)}
            {!res.ok ? <Card><Empty>{skip ? "The rule skips this day, so there are no lots. To see the figures anyway, choose My own lots." : "Type the number of lots."}</Empty></Card> : (
              <>
                {skip && res.own && <Note tone="amber">The rule skips this day. The figures below are only for your own {n(res.lots, 0)} lots.</Note>}
                <div className="grid grid-cols-2 gap-2 lg:grid-cols-3 2xl:grid-cols-6" data-testid="cc-tiles">
                  <Tile testid="cc-used" label="Lots in both automations" value={n(res.lots, 0)} sub={`${res.btc.toFixed(3)} BTC on each option`} cls="text-amber-300" />
                  <Tile testid="cc-margin" label="Money blocked on Delta" value={usd(res.capital_used)} sub={`at ${n(res.delta_leverage, 0)}x, ${usd(res.capital_left)} stays free`} />
                  <Tile label="Premium you receive" value={usd(res.premium, 2)} sub={`protection ${usd(res.protection, 2)}, fees ${usd(res.fees_in, 2)}`} />
                  <Tile testid="cc-best" label="Most you can win" value={signedUsd(res.best, 0)} sub={`${pct(res.best / res.capital, 1)} of the capital`} cls={tone(res.best)} />
                  <Tile testid="cc-stop" label="Loss at the 99% stop" value={signedUsd(res.stop_loss, 0)} sub={`${pct(res.stop_loss / res.capital, 1)}, about`} cls="text-red-300" />
                  <Tile testid="cc-worst" label="Most you can lose" value={signedUsd(res.worst, 0)} sub={`${pct(res.worst / res.capital, 1)}, if the stop fails`} cls="text-red-300" />
                </div>
                <WhatIf res={res} />
                <Card title="Profit or loss by where BTC settles at 5:30 PM" sub="held to the end, without the stop"><Chart res={res} /></Card>
                <Card title="What can happen" pad={false}><div className="overflow-x-auto scroll-thin"><table className="desk-table" data-testid="cc-scenarios"><thead><tr><th>What happens</th><th className="num">Profit / loss</th><th className="num">Of the capital</th></tr></thead>
                  <tbody>{res.scenarios.map((s) => <tr key={s.key}><td><b className="font-semibold text-slate-100">{s.label}</b><div className="text-[12px] text-slate-400">{s.note}</div></td><td className={`num font-semibold ${tone(s.pnl)}`}>{signedUsd(s.pnl, 0)}</td><td className={`num ${tone(s.pnl)}`}>{pct(s.pct, 1)}</td></tr>)}
                    {res.breakeven.length === 2 && <tr><td><b className="font-semibold text-slate-100">No loss between</b></td><td className="num" colSpan={2}>${n(res.breakeven[0], 0)} and ${n(res.breakeven[1], 0)}</td></tr>}</tbody></table></div></Card>
                <p className="text-[12.5px] leading-relaxed text-slate-400">Lots = half the capital × leverage ÷ BTC price for each option, times 0.5, 1 or 1.5 by the premium. The blocked money is an estimate: both sold options at BTC price ÷ leverage, plus the protection and fees. Delta shows the real figure. Results are after fees and GST.</p>
              </>)}
          </>)}
      </div>
    </div>
  );
}
