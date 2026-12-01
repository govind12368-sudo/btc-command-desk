import React, { useEffect, useMemo, useRef, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { api, errText } from "@/lib/api";
import { Card, PageHead, Note, Empty } from "@/components/desk/ui";
import { Field, Input, Select, Btn } from "@/components/desk/forms";
import { n } from "@/lib/fmt";

// Capital & Lot Calculator (owner's spec, 1 Dec 2026; admin only). Capital, leverage, strategy and capital mode are changeable;
// the server does the arithmetic (backend/lotcalc.py, tested against both worked examples). The page places no orders.
const usd = (v, d = 2) => (v == null ? "—" : `${v < 0 ? "−" : ""}$${n(Math.abs(v), d)}`);
const pct = (v, d = 1) => (v == null ? "—" : `${(v * 100).toFixed(d)}%`);
const num = (v) => (v === "" || v == null ? null : Number(v));
const BLANK = { price: "", body_strike: "", put_wing_strike: "", call_wing_strike: "", put_mark: "", call_mark: "", put_wing_mark: "", call_wing_mark: "", put_bid: "", call_bid: "" };
const EXAMPLE = {
  saturday: { capital: "4000", leverage: "10", price: "59105", body_strike: "59200", put_wing_strike: "57600", call_wing_strike: "62000", put_mark: "895.25833012", call_mark: "799.78765345",
    put_wing_mark: "380.90279815", call_wing_mark: "72.38057343", put_bid: "", call_bid: "" },
  picks: { capital: "4000", leverage: "25", price: "60951", body_strike: "61000", put_mark: "86.0252", call_mark: "60.5135", put_wing_strike: "", call_wing_strike: "", put_wing_mark: "", call_wing_mark: "", put_bid: "", call_bid: "" },
};

function Seg({ value, onChange, options, testid }) {
  return (
    <div className="inline-flex overflow-hidden rounded-sm border border-line" data-testid={testid}>
      {options.map(([k, label]) => (
        <button key={k} type="button" onClick={() => onChange(k)} data-testid={`${testid}-${k}`}
          className={`px-3 py-1.5 text-[12.5px] font-semibold transition-colors ${value === k ? "bg-amber-500 text-[#080a0d]" : "bg-panel2 text-slate-300 hover:bg-raised"}`}>{label}</button>
      ))}
    </div>
  );
}

function Summary({ items }) {
  return (
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4 2xl:grid-cols-6" data-testid="calc-summary">
      {items.map((it) => (
        <div key={it.label} className="rounded-lg border border-line bg-panel2/60 px-3 py-2.5">
          <div className="text-[11.5px] text-slate-400">{it.label}</div>
          <div className={`font-mono text-[17px] font-bold leading-snug ${it.cls || "text-slate-50"}`}>{it.value}</div>
          {it.sub && <div className="text-[11px] text-slate-500">{it.sub}</div>}
        </div>
      ))}
    </div>
  );
}

function Num({ label, hint, value, onChange, testid, step = "any", placeholder }) {
  return (
    <Field label={label} hint={hint}>
      <Input type="number" inputMode="decimal" step={step} min="0" value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} data-testid={testid} />
    </Field>
  );
}

export default function LotCalculator() {
  const { data: meta, error } = useFetch("/lot-calculator");
  const [strategy, setStrategy] = useState("saturday");
  const [mode, setMode] = useState("fixed");
  const [v, setV] = useState({ capital: "4000", balance: "", leverage: "10", custom: "", usd_inr: "", margin_required: "", free_balance: "", ...BLANK });
  const [out, setOut] = useState(null);
  const [calcErr, setCalcErr] = useState("");
  const [live, setLive] = useState(null);
  const [busy, setBusy] = useState(false);
  const seq = useRef(0);
  const set = (k) => (val) => setV((s) => ({ ...s, [k]: val }));
  const sat = strategy === "saturday";
  const lev = v.leverage === "custom" ? v.custom : v.leverage;

  const pickStrategy = (k) => {
    if (k === strategy) return;
    const d = (meta?.strategies || []).find((s) => s.key === k)?.default_leverage || (k === "picks" ? 25 : 10);
    setStrategy(k); setLive(null);
    setV((s) => ({ ...s, ...BLANK, leverage: String(d), custom: "" }));      // prices belong to one strategy: clear them, keep capital
  };

  const body = useMemo(() => {
    const b = { strategy, mode, leverage: num(lev) };
    ["capital", "balance", "usd_inr", "margin_required", "free_balance", ...Object.keys(BLANK)].forEach((k) => { b[k] = num(v[k]); });
    return b;
  }, [strategy, mode, lev, v]);

  useEffect(() => {
    const id = ++seq.current;
    const t = setTimeout(async () => {
      try {
        const r = await api.post("/lot-calculator/calc", body);
        if (id === seq.current) { setOut(r.data); setCalcErr(""); }
      } catch (e) { if (id === seq.current) setCalcErr(errText(e)); }
    }, 180);
    return () => clearTimeout(t);
  }, [body]);

  // Live prices from Delta. Runs by itself when the page opens and when the strategy changes, so the figures are never blank;
  // the button fetches again. A reply for an older request (or after the example was loaded) is ignored.
  const liveSeq = useRef(0);
  const fetchLive = async (strat = strategy) => {
    const id = ++liveSeq.current;
    setBusy(true);
    try {
      const r = (await api.get("/lot-calculator/live", { params: { strategy: strat } })).data;
      if (id !== liveSeq.current) return;
      setLive(r);
      const s = (x) => (x == null ? "" : String(x));
      const upd = r.price != null ? { price: s(r.price) } : {};
      if (r.ok) ["body_strike", "put_wing_strike", "call_wing_strike", "put_mark", "call_mark", "put_wing_mark", "call_wing_mark", "put_bid", "call_bid"].forEach((k) => { upd[k] = s(r[k]); });
      setV((st) => ({ ...st, ...upd }));
    } catch (e) { if (id === liveSeq.current) setLive({ ok: false, note: `Could not fetch from Delta: ${errText(e)}. Type the prices in, or try again.` }); }
    if (id === liveSeq.current) setBusy(false);
  };
  useEffect(() => { fetchLive(strategy); }, [strategy]); // eslint-disable-line react-hooks/exhaustive-deps
  const loadExample = () => { liveSeq.current += 1; setBusy(false); setMode("fixed"); setLive(null); setV((s) => ({ ...s, ...EXAMPLE[strategy], custom: "" })); };

  if (error && !meta) return <Empty>Could not load this page: {error}</Empty>;
  if (!meta) return <Empty>Loading…</Empty>;
  const o = out || {};
  const inr = (x) => (o.usd_inr && x != null ? `₹${n(Math.abs(x) * o.usd_inr, 0)}` : null);
  const both = (x, d = 2) => (x == null ? "—" : inr(x) ? `${usd(x, d)} · ${inr(x)}` : usd(x, d));
  const reds = (o.warnings || []).filter((w) => w.level === "red");
  const ambers = (o.warnings || []).filter((w) => w.level !== "red");
  const levOptions = [...(meta.leverages || []).map((x) => ({ value: String(x), label: `${x}x${x === o.default_leverage ? " (backtested)" : ""}` })), { value: "custom", label: "Custom…" }];
  const stopText = !o.total ? "—" : sat ? usd(o.stop_cost) : `Put $${n(o.put_stop, 1)} · Call $${n(o.call_stop, 1)}`;
  const maxLoss = sat ? (o.max_loss == null ? "—" : usd(o.max_loss)) : "Not capped";
  const fees = o.fees;
  const m = o.margin || {};
  const sized = o.price > 0 && o.capital > 0 && o.btc != null;      // a size needs only the capital, the leverage and the BTC price

  return (
    <div className="space-y-4" data-testid="lot-calculator">
      <PageHead title="Capital & Lot Calculator" sub="Size, lots and money figures for one trade · admin only · this page only calculates, it places no orders" />

      <Card title="Inputs" testid="calc-inputs">
        <div className="flex flex-wrap items-end gap-x-6 gap-y-3">
          <Field label="Strategy"><Seg value={strategy} onChange={pickStrategy} testid="calc-strategy" options={(meta.strategies || []).map((s) => [s.key, s.name])} /></Field>
          <Field label="Capital mode"><Seg value={mode} onChange={setMode} testid="calc-mode" options={[["fixed", "Fixed"], ["compounded", "Compounded"]]} /></Field>
          <div className="w-40">
            {mode === "fixed"
              ? <Num label="Capital ($)" value={v.capital} onChange={set("capital")} testid="calc-capital" hint="The same capital every trade" />
              : <Num label="Current account balance ($)" value={v.balance} onChange={set("balance")} testid="calc-balance" hint="Compounded: size from the balance now" />}
          </div>
          <div className="w-44">
            <Field label="Leverage" hint={`Backtested: ${o.default_leverage || (sat ? 10 : 25)}x`}>
              <Select value={v.leverage} onChange={(e) => set("leverage")(e.target.value)} options={levOptions} data-testid="calc-leverage" />
            </Field>
          </div>
          {v.leverage === "custom" && <div className="w-28"><Num label="Custom leverage (x)" value={v.custom} onChange={set("custom")} testid="calc-leverage-custom" /></div>}
          <div className="w-32"><Num label="USD/INR rate (optional)" value={v.usd_inr} onChange={set("usd_inr")} testid="calc-inr" placeholder="e.g. 89.5" /></div>
        </div>

        <div className="mt-4 border-t border-line pt-3">
          <div className="mb-2 flex flex-wrap items-center gap-2">
            <span className="text-[12.5px] font-semibold text-slate-200">{sat ? "Friday 21:30 IST prices (expiry Saturday 17:30 IST)" : "17:00 IST prices (expiry 17:30 IST the same day)"}</span>
            <Btn tone="teal" onClick={() => fetchLive()} disabled={busy} data-testid="calc-fetch">{busy ? "Fetching…" : "Fetch live from Delta"}</Btn>
            <Btn tone="ghost" onClick={loadExample} data-testid="calc-example">Load the journal example</Btn>
          </div>
          {live?.note && <div className={`mb-2 text-[12px] ${live.ok ? "text-teal-300" : "text-amber-300"}`} data-testid="calc-live-note">{live.note}</div>}
          <div className="grid grid-cols-2 gap-x-4 gap-y-3 lg:grid-cols-4">
            <Num label={sat ? "BTC index price" : "BTC futures price"} value={v.price} onChange={set("price")} testid="calc-price" hint={o.price_label} />
            <Num label={sat ? "Body strike (sell put + call)" : "Strike (sell put + call)"} value={v.body_strike} onChange={set("body_strike")} testid="calc-body"
              hint={o.targets ? `Listed strike nearest ${n(o.targets.body, 0)}` : "Nearest listed strike"} />
            <Num label="Put mark ($)" value={v.put_mark} onChange={set("put_mark")} testid="calc-put-mark" />
            <Num label="Call mark ($)" value={v.call_mark} onChange={set("call_mark")} testid="calc-call-mark" />
            {sat ? <>
              <Num label="Put wing strike (buy)" value={v.put_wing_strike} onChange={set("put_wing_strike")} testid="calc-pw" hint={o.targets ? `Nearest index × 0.95 = ${n(o.targets.put_wing, 0)}` : ""} />
              <Num label="Put wing mark ($)" value={v.put_wing_mark} onChange={set("put_wing_mark")} testid="calc-pw-mark" />
              <Num label="Call wing strike (buy)" value={v.call_wing_strike} onChange={set("call_wing_strike")} testid="calc-cw" hint={o.targets ? `Nearest index × 1.05 = ${n(o.targets.call_wing, 0)}` : ""} />
              <Num label="Call wing mark ($)" value={v.call_wing_mark} onChange={set("call_wing_mark")} testid="calc-cw-mark" />
            </> : <>
              <Num label="Put best bid ($, optional)" value={v.put_bid} onChange={set("put_bid")} testid="calc-put-bid" hint="Price check, under test" />
              <Num label="Call best bid ($, optional)" value={v.call_bid} onChange={set("call_bid")} testid="calc-call-bid" hint="Price check, under test" />
            </>}
          </div>
        </div>
      </Card>

      {calcErr && <Note tone="red">Could not calculate: {calcErr}</Note>}
      {reds.map((w) => <Note key={w.text} tone="red"><b data-testid="calc-warn-red">{w.text}</b></Note>)}
      {ambers.map((w) => <Note key={w.text} tone="amber"><span data-testid="calc-warn-amber">{w.text}</span></Note>)}
      {busy && !sized && <Note>Fetching the live prices from Delta…</Note>}
      {!busy && !!o.missing?.length && !o.no_trade && <Note>Enter {o.missing.join(", ")} to see {sized ? "the money figures" : "the size and the money figures"}.</Note>}

      <Summary items={[
        { label: "Strategy", value: o.name || "—", sub: mode === "fixed" ? "Fixed capital" : "Compounded" },
        { label: mode === "fixed" ? "Capital" : "Account balance", value: usd(o.capital, 0), sub: sat ? inr(o.capital) : `${usd(o.capital_per_leg, 0)} to each leg` },
        { label: "Leverage", value: o.leverage ? `${n(o.leverage, 0)}x` : "—", cls: o.leverage > o.default_leverage ? "text-red-300" : "text-slate-50", sub: sized ? `notional ${usd(o.notional, 0)} a leg` : null },
        { label: "BTC per leg", value: sized ? o.btc.toFixed(3) : "—", cls: !sized ? "text-slate-400" : o.btc > 0 ? "text-amber-300" : "text-red-300" },
        { label: "Lots per leg", value: sized ? n(o.lots, 0) : "—", cls: !sized ? "text-slate-400" : o.lots > 0 ? "text-amber-300" : "text-red-300", sub: "1 lot = 0.001 BTC" },
        { label: sat ? "Total credit" : "Premium collected", value: usd(o.total), cls: o.total > 0 ? "text-teal-300" : "text-slate-50", sub: inr(o.total) || (o.credit_per_btc != null ? `$${n(o.credit_per_btc, 2)} a BTC` : null) },
        { label: sat ? "Stop: cost to close" : "Stop levels (mark)", value: stopText, sub: sat ? "2 × the total credit" : "2 × each sell price" },
        { label: "Planned loss", value: o.total ? usd(-o.planned_loss) : "—", cls: "text-red-300", sub: sat ? "about 1 × the credit" : "if both legs are stopped" },
        { label: sat ? "Max loss, no stop" : "Max loss", value: maxLoss, cls: "text-red-300", sub: sat ? (o.max_loss_pct != null ? `${pct(o.max_loss_pct)} of the capital` : null) : "no wings" },
        { label: "Fees, entry", value: fees ? usd(fees.entry) : "—", sub: "estimate, with GST" },
        { label: "Margin required", value: m.required != null ? usd(m.required) : "From Delta", sub: m.free_after != null ? `free after: ${usd(m.free_after)}` : "type it below" },
      ]} />

      <Card title="Legs" sub={sat ? "Sell the body, buy both wings: the same size on all four legs" : "Sell the put and the call: half the capital to each leg. No bought legs."} pad={false} testid="calc-legs">
        <div className="overflow-x-auto scroll-thin">
          <table className="desk-table">
            <thead><tr><th>Leg</th><th>Side</th><th className="num">Strike</th><th className="num">Mark</th><th className="num">{sat ? "Fill price" : "Sell price"}</th><th className="num">BTC</th><th className="num">Lots</th>
              <th className="num">{sat ? "$ value" : "Premium $"}</th>{o.usd_inr && <th className="num">₹ value</th>}</tr></thead>
            <tbody>{(o.legs || []).map((l) => (
              <tr key={l.leg} className={l.used ? "" : "text-slate-500"}>
                <td className="font-semibold">{l.leg}</td>
                <td className={l.used ? (l.side === "SELL" ? "font-semibold text-red-300" : "font-semibold text-teal-300") : ""}>{l.used ? l.side : "not used"}</td>
                <td className="num">{l.strike != null ? n(l.strike, 0) : "—"}</td><td className="num">{l.mark != null ? `$${n(l.mark, 2)}` : "—"}</td>
                <td className="num">{l.fill != null ? `$${n(l.fill, 2)}` : "—"}</td><td className="num">{!l.used ? "0" : sized ? l.btc.toFixed(3) : "—"}</td><td className="num font-semibold">{!l.used ? "0" : sized ? n(l.lots, 0) : "—"}</td>
                <td className="num">{l.value != null ? usd(l.value) : "—"}</td>{o.usd_inr && <td className="num">{l.value != null ? inr(l.value) : "—"}</td>}
              </tr>))}</tbody>
          </table>
        </div>
      </Card>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <Card title="Stop, loss and order of entry" testid="calc-risk">
          <div className="space-y-2 text-[12.5px] leading-relaxed text-slate-300">
            {sat ? <>
              <p><b className="text-slate-100">Order: </b><span className="text-amber-300">{o.order_rule}</span></p>
              <p><b className="text-slate-100">Stop: </b>{o.total ? <>Stop when cost to close reaches <b className="text-slate-100" data-testid="calc-stop">{both(o.stop_cost)}</b>. </> : null}{o.stop_rule}</p>
              <p><b className="text-slate-100">Planned loss at the stop: </b>about {both(o.total ? o.planned_loss : null)} (1 × the total credit). A fast move can cost more.</p>
              <p><b className="text-slate-100">Max loss without the stop: </b>{both(o.max_loss)}{o.max_loss_pct != null ? `, ${pct(o.max_loss_pct)} of the capital` : ""}. This is the wider wing distance less the credit.</p>
            </> : <>
              <p><b className="text-slate-100">Stop: </b>{o.total ? <><b className="text-slate-100" data-testid="calc-stop">Put stop at ${n(o.put_stop, 1)}, call stop at ${n(o.call_stop, 1)}</b>. </> : null}{o.stop_rule}</p>
              <p><b className="text-slate-100">Planned loss: </b>if the put is stopped about {both(o.total ? o.planned_loss_put : null)}; if the call is stopped about {both(o.total ? o.planned_loss_call : null)}; if both are stopped about {both(o.total ? o.planned_loss : null)}.</p>
              <p><b className="text-slate-100">Max loss without the stop: </b><b className="text-red-300">Not capped (no wings)</b></p>
              <p><b className="text-slate-100">Skip rule: </b>no trade when the put's mark is below $20.</p>
            </>}
            <p className="text-slate-500">Assumed fills: sell at the mark less the larger of $0.10 or 1%{sat ? "; buy at the mark plus the same." : ", rounded down to Delta's $0.10 tick, as in the journal."}</p>
          </div>
        </Card>

        <Card title="Fees and margin" testid="calc-fees">
          <div className="space-y-2 text-[12.5px] leading-relaxed text-slate-300">
            {fees ? <>
              <p><b className="text-slate-100">Entry: </b>{both(fees.entry)} for {sat ? "the four legs" : "the two legs"}.</p>
              {sat ? <p><b className="text-slate-100">If stopped: </b>up to {both(fees.stop_max)} more to close the four legs.</p>
                : <p><b className="text-slate-100">If stopped: </b>about {both(fees.stop_put)} more for the put, {both(fees.stop_call)} for the call.</p>}
              <p><b className="text-slate-100">At settlement: </b>up to {both(fees.settle_max)} a leg. {fees.settle_note}</p>
            </> : <p className="text-slate-500">Enter the prices to see the fee estimate.</p>}
            <p className="text-slate-500">Per leg per side: the smaller of {(o.fee_rate * 100 || 0).toFixed(3)}% of the BTC value and {(o.fee_cap * 100 || 0).toFixed(1)}% of the leg's premium, plus 18% GST (Delta's rates from 11 Dec 2025).</p>
            <div className="border-t border-line pt-2">
              <p className="mb-2">Margin is not calculated here: Delta has no API that gives the margin for a position before it is placed. Read it from Delta's order ticket and type it in.</p>
              <div className="grid grid-cols-2 gap-3 sm:max-w-md">
                <Num label="Margin required, from Delta ($)" value={v.margin_required} onChange={set("margin_required")} testid="calc-margin" />
                <Num label="Free balance on Delta ($)" value={v.free_balance} onChange={set("free_balance")} testid="calc-free" />
              </div>
              {m.free_after != null && <p className="mt-2"><b className="text-slate-100">Free margin after entry: </b><span className={m.free_after < 2 * m.required ? "font-semibold text-red-300" : "font-semibold text-teal-300"} data-testid="calc-free-after">{both(m.free_after)}</span></p>}
            </div>
          </div>
        </Card>
      </div>
    </div>
  );
}
