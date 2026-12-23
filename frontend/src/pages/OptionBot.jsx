import React, { useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Check, X, Minus } from "lucide-react";
import { Card, Empty, Note, PageHead } from "@/components/desk/ui";
import { useNow } from "@/components/desk/DashCharts";
import { timeLeft } from "@/components/desk/DeskTools";
import { useFetch } from "@/hooks/useFetch";
import { api } from "@/lib/api";
import { ist, n, signedUsd } from "@/lib/fmt";
import { ONE } from "@/lib/names";

// Option Bot (owner, 23 Dec 2026; admin only). Server: backend/optbot.py. It copies the One Trade Plan's and the Saturday Fly's paper trades as orders:
// always against Delta's real order book (nothing is sent), once started on the practice exchange, and, for the strategies switched on, with real money
// behind a switch that is off and locked until every condition of the server is met (optbot.live_gates).
const tone = (v) => (v > 0 ? "text-teal-300" : v < 0 ? "text-red-300" : "text-slate-200");
const errText = (e) => e?.response?.data?.detail || e?.message || "Something went wrong";
const STATUS = { NEW: ["Starting", "text-amber-300"], ENTERING: ["Entering", "text-amber-300"], OPEN: ["Open", "text-teal-300"], CLOSING: ["Closing", "text-amber-300"], SETTLING: ["Waiting for Delta's price", "text-sky-300"],
  CLOSED: ["Closed", "text-slate-200"], MISSED: ["Missed", "text-red-300"], SKIPPED: ["Skipped", "text-amber-300"], FAILED: ["Failed, closed flat", "text-red-300"] };
const btn = "rounded-sm border px-2.5 py-1.5 text-[12.5px] font-semibold disabled:opacity-40";
const Mark = ({ ok }) => (ok === true ? <Check size={14} className="mt-0.5 shrink-0 text-teal-400" aria-label="passed" /> : ok === false ? <X size={14} className="mt-0.5 shrink-0 text-red-400" aria-label="failed" /> : <Minus size={14} className="mt-0.5 shrink-0 text-slate-500" aria-label="for information" />);

function Trade({ t, start }) {
  const [open, setOpen] = useState(!!start);
  const [w, c] = STATUS[t.status] || [t.status, "text-slate-300"], judged = t.checks.filter((x) => x.ok != null), bad = judged.filter((x) => !x.ok).length;
  const money = t.net ?? t.pnl_now;
  return (
    <div className="border-b border-line last:border-0" data-testid="optbot-trade">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="flex w-full flex-wrap items-center gap-x-4 gap-y-1 px-3 py-2.5 text-left hover:bg-raised/50">
        <span className="min-w-[150px] flex-1"><b className="text-[13.5px] font-semibold text-slate-100">{t.name}</b><span className="block text-[11.5px] text-slate-500">{t.mode_name}, {t.opened_ist || t.entry_ist}</span></span>
        <span className={`w-[110px] text-[12.5px] font-semibold ${c}`}>{w}</span>
        <span className={`w-[110px] text-[12.5px] ${bad ? "text-red-300" : "text-slate-300"}`}>{judged.length ? (bad ? `${bad} of ${judged.length} checks failed` : `${judged.length} checks passed`) : ""}</span>
        <span className={`w-[90px] text-right font-mono text-[14px] font-bold ${tone(money)}`}>{money == null ? "—" : signedUsd(money)}</span>
      </button>
      {open && (
        <div className="space-y-3 px-3 pb-3">
          {(t.why || t.failed || t.cut) && <p className="text-[12.5px] text-amber-200">{t.failed || t.why || `Size ${(t.cut.share * 100).toFixed(0)}% of the paper trade: ${t.cut.why}`}.</p>}
          {t.legs.some((l) => l.filled) && (
            <div className="overflow-x-auto scroll-thin"><table className="desk-table min-w-[620px]"><thead><tr><th>Order</th><th>Lots</th><th>Rule price</th><th>Got</th><th>{t.status === "OPEN" ? "Now" : "Out"}</th><th>Tries</th></tr></thead>
              <tbody>{t.legs.map((l) => (
                <tr key={l.sym + l.side}><td><b className={l.side === "SELL" ? "text-red-300" : "text-teal-300"}>{l.side === "SELL" ? "Sell" : "Buy"}</b> {n(l.k, 0)} {l.type === "P" ? "put" : "call"}{l.side === "BUY" ? <span className="text-slate-500"> insurance</span> : null}{l.note && t.status !== "CLOSED" ? <span className="block text-[11px] text-amber-300">{l.note}</span> : null}</td>
                  <td className="font-mono">{n(l.filled || 0, 0)} / {n(l.lots, 0)}</td><td className="font-mono">{l.rule == null ? "—" : n(l.rule, 1)}</td><td className="font-mono">{l.in == null ? "—" : n(l.in, 1)}</td>
                  <td className="font-mono">{l.left ? "left to expire" : t.status === "OPEN" ? (l.now == null ? "—" : n(l.now, 1)) : l.out == null ? "—" : `${n(l.out, 1)}${l.settled ? " settled" : ""}`}</td><td className="font-mono">{l.tries || 0}{l.ms != null ? `, ${l.ms} ms` : ""}</td></tr>))}</tbody></table></div>
          )}
          <div className="flex flex-wrap gap-x-5 gap-y-1 text-[12px] text-slate-400">
            {t.credit != null && <span>Premium <b className="font-mono text-slate-100">${n(t.credit, 2)}</b> (rule ${n(t.credit_rule, 2)})</span>}
            {t.fees != null && <span>Fees <b className="font-mono text-slate-100">${n(t.fees, 2)}</b></span>}{t.exit && <span>Exit: <b className="text-slate-100">{t.exit}</b>{t.closed_ist ? `, ${t.closed_ist}` : ""}</span>}{t.work_in != null && !t.drill && <span>All legs filled <b className="font-mono text-slate-100">{t.work_in} s</b> after the decision</span>}{t.took != null && <span>Took {t.took} s</span>}
          </div>
          <ul className="space-y-1">{t.checks.map((c2) => <li key={c2.name} className="flex gap-2 text-[12.5px]"><Mark ok={c2.ok} /><span><b className="font-semibold text-slate-200">{c2.name}</b> <span className="text-slate-400">{c2.detail}</span></span></li>)}</ul>
        </div>
      )}
    </div>
  );
}

const LIMITS = [["capital", "Real capital", "$"], ["max_lots", "Most lots on one option", ""], ["keep_free", "Kept free for your other trades", "$"], ["loss_pct", "Close and switch off at a loss of", "%"]];

/** Real money, strategy by strategy. Everything here is checked again by the server. */
function RealMoney({ d, act, busy }) {
  const L = d.live, open = L.gates.filter((g) => !g.ok).length, ready = open === 0;
  const [form, setForm] = useState(null), [confirm, setConfirm] = useState(""), [code, setCode] = useState(""), [sure, setSure] = useState(false);
  const v = form || L.limits, field = "h-8 w-full rounded-sm border border-line bg-base/60 px-2 font-mono text-[13px] text-slate-100 disabled:opacity-50";
  const s = d.summary.LIVE;
  return (
    <Card title="3. Real money" testid="optbot-live" className={L.on ? "!border-red-500/60" : ""}
      right={<span className={`rounded-sm border px-2 py-0.5 text-[12px] font-bold ${L.on ? "border-red-500/60 bg-red-500/15 text-red-200" : "border-line text-slate-300"}`} data-testid="live-state">{L.on ? "REAL MONEY ON" : "OFF"}</span>}>
      <h4 className="text-[13px] font-semibold text-slate-100">Strategies on real money</h4>
      <div className="mb-5 mt-2 grid gap-2 sm:grid-cols-2">{Object.entries(L.practice).map(([k, p]) => {
        const on = L.strats[k], can = on || (p.done >= p.need && !L.on);
        return (
          <div key={k} className="flex items-center justify-between gap-3 rounded-sm border border-line px-3 py-2.5" data-testid={`live-strat-${k}`}>
            <span className="text-[13px] font-semibold text-slate-100">{p.name}<span className="block text-[11.5px] font-normal text-slate-500">{on ? "Uses real money when the main switch is on" : p.done >= p.need ? (L.on ? "Turn the main switch off to add it" : "Practice done, ready to switch on") : `Practice trades: ${p.done} of ${p.need} perfect`}</span></span>
            <button type="button" role="switch" aria-checked={on} aria-label={`${p.name} on real money`} disabled={!!busy || !can} onClick={() => act(`ls${k}`, { action: "live_strat", strat: k, value: on ? 0 : 1 }, `${p.name}: ${on ? "off" : "on"}`)}
              className={`relative h-6 w-11 shrink-0 rounded-full border transition-colors disabled:opacity-40 ${on ? "border-teal-400 bg-teal-500/40" : "border-line2 bg-base"}`}><span className={`absolute top-[3px] h-4 w-4 rounded-full transition-all ${on ? "left-[22px] bg-teal-200" : "left-[3px] bg-slate-400"}`} /></button>
          </div>);
      })}</div>
      <div className="grid gap-5 lg:grid-cols-3">
        <div>
          <h4 className="text-[13px] font-semibold text-slate-100">Conditions{ready ? "" : `, ${open} left`}</h4>
          <ul className="mt-2 space-y-2">{L.gates.map((g) => <li key={g.key} className="flex gap-2 text-[12.5px]"><Mark ok={g.ok} /><span><span className="text-slate-200">{g.name}</span><span className="block text-[11.5px] text-slate-500">{g.detail}</span></span></li>)}</ul>
          <button type="button" disabled={!!busy} onClick={() => act("ltest", { action: "live_test" }, "Connection test finished")} className={`${btn} mt-3 border-line text-slate-200`}>{busy === "ltest" ? "Testing…" : "Run the connection test"}</button>
        </div>
        <form onSubmit={(e) => { e.preventDefault(); act("limits", { action: "live_limits", limits: Object.fromEntries(LIMITS.map(([k]) => [k, Number(v[k])])) }, "Limits saved").then(() => setForm(null)); }}>
          <h4 className="text-[13px] font-semibold text-slate-100">Your limits</h4>
          <div className="mt-2 space-y-2">{LIMITS.map(([k, l, u]) => <label key={k} className="grid grid-cols-[minmax(0,1fr)_110px] items-center gap-2 text-[12.5px] text-slate-300"><span>{l}{u ? <span className="text-slate-500"> ({u})</span> : null}</span><input type="number" step="any" min={L.bounds[k][0]} max={L.bounds[k][1]} disabled={L.on} value={v[k]} onChange={(e) => setForm({ ...v, [k]: e.target.value })} className={field} /></label>)}</div>
          <p className="mt-2 text-[11.5px] leading-snug text-slate-500">Loss limit now: ${n((v.capital * v.loss_pct) / 100, 0)}, open loss included. A fast market can pass it before the orders fill.</p>
          {form && <button type="submit" disabled={!!busy} className={`${btn} mt-2 border-amber-500/50 text-amber-200`}>Save limits</button>}
        </form>
        <div>
          <h4 className="text-[13px] font-semibold text-slate-100">Switch</h4>
          {L.on ? (
            <div className="mt-2 space-y-2">
              <p className="text-[12.5px] leading-snug text-slate-300">Turned on by {L.by}, {ist(L.at)}. The bot sends real orders at the next trade of the strategies switched on.</p>
              <button type="button" disabled={!!busy} onClick={() => act("loff", { action: "live_off" }, "Real money is off. An open trade still follows its rule")} className={`${btn} w-full border-line text-slate-100`}>Turn off (an open trade follows its rule)</button>
              <button type="button" disabled={!!busy} onClick={() => (sure ? act("lstop", { action: "live_stop" }, "Off, and open real trades closed").then(() => setSure(false)) : setSure(true))} className={`${btn} w-full border-red-500/60 text-red-200`}>{busy === "lstop" ? "Closing…" : sure ? "Press again: close real trades now" : "Turn off and close everything now"}</button>
            </div>
          ) : (
            <form className="mt-2 space-y-2" onSubmit={(e) => { e.preventDefault(); act("lon", { action: "live_on", confirm, code }, "REAL MONEY IS ON").finally(() => { setConfirm(""); setCode(""); }); }}>
              <label className="block text-[12.5px] text-slate-300">Type LIVE<input value={confirm} disabled={!ready} onChange={(e) => setConfirm(e.target.value)} autoComplete="off" className={field} /></label>
              <label className="block text-[12.5px] text-slate-300">Two-factor code<input value={code} disabled={!ready} onChange={(e) => setCode(e.target.value)} inputMode="numeric" autoComplete="one-time-code" maxLength={6} className={field} /></label>
              <button type="submit" disabled={!!busy || !ready || confirm !== "LIVE" || code.length !== 6} className={`${btn} w-full border-red-500/60 text-red-200`}>{ready ? "Turn real money on" : `Locked: ${open} condition${open === 1 ? "" : "s"} left`}</button>
              {L.off_why && <p className="text-[12px] text-amber-200">Last turned off: {L.off_why}.</p>}
            </form>
          )}
          <p className="mt-3 text-[11.5px] leading-snug text-slate-500">It turns itself off after a failed entry, at the loss limit, or when Delta's positions differ from the bot's.{s.trades ? ` ${s.trades} real trades, ${signedUsd(s.net, 2)}.` : ""}</p>
        </div>
      </div>
    </Card>
  );
}

export default function OptionBot() {
  const { data: d, error, reload } = useFetch("/optbot", 8000, { topic: null });
  const [busy, setBusy] = useState(null), [sure, setSure] = useState(false), [reh, setReh] = useState(null);
  const now = useNow(d?.server_ts);
  if (!d) return <Empty>{error ? `Could not load the bot: ${error}` : "Loading the bot…"}</Empty>;
  const act = async (key, body, done) => {
    setBusy(key);
    try { const r = await api.post("/optbot", body, { timeout: 240000 }); if (r.data.rehearsal) setReh(r.data.rehearsal); toast.success(done); await reload(); } catch (e) { toast.error(errText(e)); } finally { setBusy(null); setSure(false); }
  };
  const cfg = d.settings, stale = !d.alive?.computed_at || Date.now() - new Date(d.alive.computed_at).getTime() > 90000;
  const Mode = ({ k, title, text, children }) => {
    const s = d.summary[k];
    return (
      <Card title={title} testid={`optbot-${k}`}>
        <p className="min-h-[54px] text-[12.5px] leading-snug text-slate-400">{text}</p>
        <dl className="mt-2 grid grid-cols-3 gap-2 border-t border-line pt-2 text-[11px] text-slate-500">
          <div><dt>Trades</dt><dd className="font-mono text-[16px] font-bold text-slate-100">{s.trades}</dd></div><div><dt>Result</dt><dd className={`font-mono text-[16px] font-bold ${tone(s.net)}`}>{signedUsd(s.net, 0)}</dd></div>
          <div><dt>Checks passed</dt><dd className="font-mono text-[16px] font-bold text-slate-100">{s.checks ? `${s.checks_ok}/${s.checks}` : "—"}</dd></div>
        </dl>
        <div className="mt-3 flex flex-wrap gap-2">{children}</div>
      </Card>
    );
  };
  const R = ({ mode, strat, label }) => <button type="button" disabled={!!busy || (mode === "TESTNET" && !d.testnet_key)} onClick={() => act(mode + strat, { action: "rehearse", mode, strat }, "Rehearsal finished")} className={`${btn} border-line text-slate-200 hover:border-line2`}>{busy === mode + strat ? "Running, up to 2 minutes…" : label}</button>;
  return (
    <div className="space-y-4" data-testid="optbot">
      <PageHead title="Option Bot" sub={`Carries out the ${ONE} and the Saturday Fly as orders, and checks every step.`} />
      {stale && <Note>The bot has not reported for over a minute. After a site update it needs about a minute to start{d.alive?.error ? `. Last error: ${d.alive.error}` : ""}.</Note>}
      <div className="grid gap-3 lg:grid-cols-3">
        <Card title="Next" testid="optbot-next">
          <ul className="space-y-3">{d.next.map((x) => <li key={x.name} className="flex items-baseline justify-between gap-3"><span><b className="text-[13.5px] font-semibold text-slate-100">{x.name}</b><span className="block text-[12px] text-slate-400">{ist(x.ts)}, {x.text}</span></span><span className="shrink-0 font-mono text-[18px] font-bold text-slate-50">{timeLeft(x.ts - now)}</span></li>)}</ul>
          <p className="mt-3 border-t border-line pt-2 text-[12px] leading-snug text-slate-400">The strategies' own paper bots decide. This bot copies their trade within seconds: insurance first, then the sold options. If any order cannot be filled, it closes the whole trade.</p>
        </Card>
        <Mode k="CHECK" title="1. Real order book check" text="Fills every order against Delta's real buyers and sellers at that second, at the full paper size. Nothing is sent. It shows what the trade would really have paid.">
          <button type="button" disabled={!!busy} onClick={() => act("check", { action: cfg.check ? "check_off" : "check_on" }, cfg.check ? "Check stopped" : "Check started")} className={`${btn} ${cfg.check ? "border-teal-500/50 text-teal-200" : "border-line text-slate-300"}`}>{cfg.check ? "Running. Stop" : "Start"}</button>
          <R mode="CHECK" strat="solo" label={`Rehearse ${ONE}`} /><R mode="CHECK" strat="fly" label="Rehearse Saturday Fly" />
        </Mode>
        <Mode k="TESTNET" title="2. Practice exchange" text={d.testnet_key ? "Real orders on Delta's practice exchange (testnet) with practice money. Rehearsals use 1 lot." : "Needs a key from Delta's practice exchange (demo.delta.exchange), a separate free account, with trading on and withdrawal off."}>
          {!d.testnet_key ? <Link to="/auto-trade" className={`${btn} border-amber-500/50 text-amber-200`}>Add the practice key</Link> : (
            <button type="button" disabled={!!busy} onClick={() => act("testnet", { action: cfg.testnet ? "testnet_off" : "testnet_on" }, cfg.testnet ? "New practice trades are off. Open ones are still followed" : "Practice trading started")} className={`${btn} ${cfg.testnet ? "border-teal-500/50 text-teal-200" : "border-amber-500/50 text-amber-200"}`}>{cfg.testnet ? "Running. Stop new trades" : "Start practice trading"}</button>)}
          <label className="flex items-center gap-2 text-[12.5px] text-slate-300">Capital $<input type="number" min="100" max="10000" defaultValue={cfg.practice_capital} key={cfg.practice_capital} disabled={!!busy} aria-label="Practice capital in dollars"
            onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }} onBlur={(e) => { const x = Math.round(Number(e.target.value)); if (x && x !== cfg.practice_capital) act("pcap", { action: "practice_capital", value: x }, `Practice capital: $${x}`); }}
            className="h-8 w-[84px] rounded-sm border border-line bg-base/60 px-2 font-mono text-[13px] text-slate-100" /></label>
          <R mode="TESTNET" strat="solo" label="Rehearse plan" /><R mode="TESTNET" strat="fly" label="Rehearse Fly" />
          {cfg.testnet && <button type="button" disabled={!!busy} onClick={() => (sure ? act("stop", { action: "stop_all" }, "Stopped, and open practice trades closed") : setSure(true))} className={`${btn} border-red-500/50 text-red-300`}>{busy === "stop" ? "Closing…" : sure ? "Press again to close everything" : "Stop and close all"}</button>}
        </Mode>
      </div>
      <RealMoney d={d} act={act} busy={busy} />
      {reh && <Card title="Last rehearsal" sub="opened and closed at once: the small loss is the bid/ask gap and fees" pad={false} testid="optbot-rehearsal"><Trade key={reh.id} t={reh} start /></Card>}
      <Card title="Open now" pad={false} testid="optbot-open">{d.open.length ? d.open.map((t) => <Trade key={t.id} t={t} start />) : <p className="px-3 py-3 text-[13px] text-slate-400">No bot trade is open.</p>}</Card>
      <Card title="Finished trades and rehearsals" pad={false} testid="optbot-trades">{d.trades.length ? d.trades.map((t) => <Trade key={t.id} t={t} />) : <p className="px-3 py-3 text-[13px] text-slate-400">None yet. Press a rehearsal button to see the bot work now.</p>}</Card>
      <Card title="Log" testid="optbot-log">{d.events.length ? <ul className="space-y-1.5">{d.events.map((e, i) => <li key={i} className="grid gap-x-3 text-[12.5px] sm:grid-cols-[9.5rem_minmax(0,1fr)]"><span className="font-mono text-[11.5px] text-slate-500">{ist(e.at)}</span><span className={e.level === "warn" ? "text-amber-200" : "text-slate-300"}>{e.text}</span></li>)}</ul> : <p className="text-[13px] text-slate-400">Nothing yet.</p>}</Card>
      <Note>A good practice record does not promise a real one. Real money can be lost, and options sold without a stop can lose many times their premium.</Note>
    </div>
  );
}
