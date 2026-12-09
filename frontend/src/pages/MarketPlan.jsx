import React, { useEffect, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { api, errText } from "@/lib/api";
import { Card, PageHead, Empty, Note, RuleCard } from "@/components/desk/ui";
import { Field, Input, Btn } from "@/components/desk/forms";
import { n, signedUsd } from "@/lib/fmt";
import { PremiumSign, SignPill, BandsTable } from "@/components/desk/PremiumSign";

// Market-Type Plan, secure version (owner, 8 Dec 2026): signals before each entry and paper trading. Admin only, paper only:
// the server holds no keys and places no orders (backend/mtplan.py, the backtest's own rule code).
const usd = (v, d = 2) => (v == null ? "—" : `${v < 0 ? "−" : ""}$${n(Math.abs(v), d)}`);
const pct = (v, d = 1) => (v == null ? "—" : `${v > 0 ? "+" : v < 0 ? "−" : ""}${n(Math.abs(v) * 100, d)}%`);
const tone = (v) => (v > 0 ? "text-teal-300" : v < 0 ? "text-red-300" : "text-slate-200");
const MKT = { Up: "text-teal-300", Range: "text-amber-300", Down: "text-red-300" };
const SLOT = { down: "Down · strangle 4%", up: "Up · put 2% below", range: "Range · put 1% below" };
const STATUS = { open: ["OPEN", "text-amber-300 border-amber-400/40"], closed: ["CLOSED", "text-slate-300 border-line2"], "no trade": ["NO TRADE", "text-slate-400 border-line2"],
  skipped: ["SKIPPED", "text-slate-400 border-line2"], waiting: ["WAITING", "text-slate-300 border-line2"] };
const until = (h) => (h == null ? "" : h >= 24 ? `${Math.floor(h / 24)} d ${Math.floor(h % 24)} h` : h >= 1 ? `${Math.floor(h)} h ${Math.round((h % 1) * 60)} min` : `${Math.max(0, Math.round(h * 60))} min`);

function Tile({ label, value, sub, cls = "text-slate-50", testid }) {
  return (
    <div className="min-w-0 rounded-lg border border-line bg-panel2/60 px-3 py-2" data-testid={testid}>
      <div className="truncate text-[11px] text-slate-400">{label}</div>
      <div className={`truncate font-mono text-[17px] font-bold leading-snug ${cls}`}>{value}</div>
      <div className="truncate text-[10.5px] text-slate-500">{sub || " "}</div>
    </div>
  );
}

function Badge({ status }) {
  const [label, cls] = STATUS[status] || STATUS.waiting;
  return <span className={`rounded-sm border px-1.5 py-0.5 font-mono text-[10.5px] ${cls}`}>{label}</span>;
}

function Trade({ t }) {
  const open = t.status === "open";
  return (
    <Card title={`${SLOT[t.slot] || t.slot} · expiry ${t.expiry} 17:30 IST`} testid={`mp-trade-${t.slot}`} right={<Badge status={t.status} />}>
      {t.why && <Note tone="slate" className="mb-3">{t.why}</Note>}
      {!t.seen_live && t.legs && <Note tone="slate" className="mb-3">Rebuilt from Delta's history: the bot was not running at this entry, so there is no market-price view.</Note>}
      {t.legs ? (
        <>
          <div className="grid grid-cols-2 gap-2 md:grid-cols-3 2xl:grid-cols-5">
            <Tile label="Market at the check" value={t.market || "—"} sub={`BTC ${pct(t.chg30)} over 30 days`} cls={MKT[t.market]} />
            <Tile label="Size per leg" value={`${t.qty?.toFixed(3)} BTC`} sub={`entry ${t.entry_ist} IST · BTC $${n(t.spot, 0)}`} cls="text-amber-300" />
            <Tile label="Credit received" value={usd(t.credit)} sub={`$${n(t.credit_per_btc, 1)} per BTC after slippage`} cls="text-teal-300" />
            {open ? <Tile label="P&L now (marks, after entry fees)" value={signedUsd(t.pnl_now)} cls={tone(t.pnl_now)} sub={t.checked_ist ? `15-min candle to ${t.checked_ist}` : ""} />
              : <Tile label="Net result" value={t.net == null ? "—" : signedUsd(t.net)} cls={tone(t.net)} sub={t.exit ? `${t.exit}, ${t.exit_ist}` : ""} />}
            {t.take_at_per_btc != null ? <Tile label="Take profit when legs cost" value={usd(t.take_at_per_btc, 1)} sub={`per BTC · now ${usd(t.cost_now_per_btc, 1)}`} />
              : <Tile label="Buy back" value="16:45 IST" sub="no stop (the backtested rule)" />}
          </div>
          <div className="mt-3 overflow-x-auto scroll-thin"><table className="desk-table">
            <thead><tr><th>Leg</th><th>Symbol</th><th className="num">Mark at entry</th><th className="num" title="Mark less 1% (at least $0.10)">Paper fill</th>
              <th className="num" title="Live best bid when the bot saw the entry">Market bid</th><th className="num">{open ? "Mark now" : "Bought back"}</th>
              {!open && <th className="num" title="Live best ask when the bot saw the exit">Market ask</th>}</tr></thead>
            <tbody>{t.legs.map((l) => (
              <tr key={l.symbol}><td className="whitespace-nowrap font-semibold"><span className="text-amber-300">Sell</span> {l.type === "P" ? "put" : "call"} {n(l.strike, 0)}</td>
                <td className="whitespace-nowrap font-mono text-[12px] text-slate-400">{l.symbol}</td><td className="num">{usd(l.mark_entry)}</td><td className="num font-semibold">{usd(l.fill)}</td>
                <td className="num">{l.market_in == null ? "—" : usd(l.market_in)}</td><td className="num">{usd(open ? l.mark_now : l.exit)}</td>
                {!open && <td className="num">{l.market_out == null ? "—" : usd(l.market_out)}</td>}</tr>))}
              {(t.wings || []).map((w) => (
                <tr key={w.symbol} className="bg-teal-500/5"><td className="whitespace-nowrap font-semibold"><span className="text-teal-300">Buy wing</span> {w.type === "P" ? "put" : "call"} {n(w.strike, 0)}
                  <span className="ml-1 text-[11px] font-normal text-slate-400">{w.share < 0.999 ? `${n(w.share * 100, 0)}% of the lots` : "all the lots"}</span></td>
                  <td className="whitespace-nowrap font-mono text-[12px] text-slate-400">{w.symbol}</td><td className="num">{usd(w.mark_entry)}</td><td className="num font-semibold">{usd(w.paid)}</td>
                  <td className="num">—</td><td className="num">{usd(open ? w.mark_now : w.mark_exit)}</td>{!open && <td className="num">—</td>}</tr>))}</tbody>
          </table></div>
          {(t.wing_notes || []).length > 0 && <p className="mt-2 text-[12px] text-teal-200">Insurance wing: {t.wing_notes.join(" · ")}{t.wing_cost != null ? ` · paid ${usd(t.wing_cost)}` : ""}{t.wing_value != null ? ` · sold back ${usd(t.wing_value)}` : ""}.</p>}
          {t.sign && <div className="mt-3"><PremiumSign s={t.sign} label="Premium at entry" /></div>}
          {t.market_credit != null && <p className="mt-2 text-[12px] text-slate-400">At the live best bid the credit was <span className="font-mono text-slate-200">{usd(t.market_credit)}</span>
            {t.market_net != null ? <>; result at market prices <span className={`font-mono ${tone(t.market_net)}`}>{signedUsd(t.market_net)}</span></> : null}.</p>}
        </>
      ) : null}
    </Card>
  );
}

/** The signal or the open trade, written as an order ticket: what to sell, premium, lots, target, stop, exit. */
function Action({ a }) {
  const open = a.kind === "open";
  return (
    <div className={`rounded-lg border-2 px-4 py-3 ${open ? "border-amber-400/60 bg-amber-500/5" : "border-teal-400/60 bg-teal-500/5"}`} data-testid="mp-action">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div className={`font-mono text-[13px] font-bold ${open ? "text-amber-300" : "text-teal-300"}`}>
          {open ? `OPEN TRADE (paper) · entered ${a.entry_ist} IST` : `SIGNAL · entry ${a.entry_ist} IST`} · {a.market} market ({pct(a.chg30)} over 30 days)
        </div>
        <div className="text-[11.5px] text-slate-400">{open ? `credit ${usd(a.credit_usd)}${a.pnl_now != null ? ` · P&L now ${signedUsd(a.pnl_now)}` : ""}` : `final check ${a.check_ist} IST · prices live, the rule takes the nearest strike at entry`}</div>
      </div>
      {open ? (
        <div className="mt-2 grid gap-2 lg:grid-cols-2">
          <PremiumSign s={a.sign_entry} label="At entry (fixed)" testid="mp-sign-entry" />
          <PremiumSign s={a.sign_now} label="Now" testid="mp-sign-now" />
        </div>) : a.sign ? <div className="mt-2"><PremiumSign s={a.sign} label="Before entry" testid="mp-sign" /></div> : null}
      {a.legs?.length ? (
        <div className="mt-2 overflow-x-auto scroll-thin"><table className="desk-table">
          <thead><tr><th>Order</th><th>Expiry</th><th className="num">Strike</th><th className="num">{open ? "Sold / bought at (paper)" : "Price (sell at bid · buy at ask)"}</th>{open && <th className="num">Price now</th>}
            <th className="num">Lots</th><th className="num">Target (buy back at)</th><th>Stop</th></tr></thead>
          <tbody>{a.legs.map((l) => (
            <tr key={l.symbol} className={l.side === "BUY" ? "bg-teal-500/5" : ""}><td className="whitespace-nowrap text-[14px] font-bold">{l.side === "BUY" ? <span className="text-teal-300">BUY wing</span> : <span className="text-amber-300">SELL</span>} BTC {l.type}</td><td className="whitespace-nowrap font-mono">{l.expiry}</td>
              <td className="num text-[14px] font-bold">{n(l.strike, 0)}</td><td className="num text-[14px] font-semibold">{usd(l.premium, 1)}</td>{open && <td className="num">{usd(l.mark_now, 1)}</td>}
              <td className="num">{n(l.lots, 0)} <span className="text-[11px] text-slate-500">({l.btc?.toFixed(3)} BTC{l.side === "BUY" && l.share < 0.999 ? `, ${n(l.share * 100, 0)}% of the sold lots` : ""})</span></td>
              <td className="num text-teal-300">{l.target}</td><td className="text-slate-400">none</td></tr>))}</tbody>
        </table></div>) : <p className="mt-2 text-[12.5px] text-slate-400">Delta has not listed a strike near the rule's price yet.</p>}
      {a.wing_text && <p className="mt-2 rounded-md border border-teal-400/40 bg-teal-500/5 px-2 py-1.5 text-[12.5px] text-teal-100" data-testid="mp-wing">
        <b>Insurance wing:</b> {a.wing_text}{a.wing_cost_usd != null ? ` · cost about ${usd(a.wing_cost_usd)}` : ""}. Buy it right after selling; sell it back at 16:45 with the sold legs (or let it expire if worth under $0.50).</p>}
      <ul className="mt-2 space-y-0.5 text-[12.5px] text-slate-300">
        <li><b className="text-teal-300">Target:</b> {a.target_text}{!open && a.credit_per_btc ? ` (credit about $${n(a.credit_per_btc, 1)} per BTC, ${usd(a.credit_usd)} in total)` : ""}.</li>
        <li><b className="text-red-300">Stop:</b> {a.stop_text}.</li>
        <li><b className="text-amber-300">Exit:</b> {a.exit_text}. 1 lot = 0.001 BTC.</li>
      </ul>
    </div>
  );
}

function Settings({ s, onSaved }) {
  const [v, setV] = useState({ capital: String(s.capital), leverage: String(s.leverage) });
  const [msg, setMsg] = useState(null);
  useEffect(() => { setV({ capital: String(s.capital), leverage: String(s.leverage) }); }, [s.capital, s.leverage]);
  const save = async (patch) => {
    setMsg(null);
    try { onSaved((await api.post("/mtplan/settings", patch)).data); setMsg({ ok: true, text: "Saved. Applies from the next entry." }); } catch (e) { setMsg({ ok: false, text: errText(e) }); }
  };
  const box = (k, label) => <Field label={label}><Input type="number" min="0" step="any" inputMode="decimal" value={v[k]} onWheel={(e) => e.currentTarget.blur()} onChange={(e) => setV((x) => ({ ...x, [k]: e.target.value }))} /></Field>;
  return (
    <Card title="Paper settings" testid="mp-settings" right={
      <button type="button" data-testid="mp-toggle" onClick={() => save({ enabled: !s.enabled })}
        className={`rounded-sm border px-2 py-1 font-mono text-[11px] ${s.enabled ? "border-teal-400/50 bg-teal-500/10 text-teal-300" : "border-line2 text-slate-400"}`}>{s.enabled ? "ON · click to pause" : "PAUSED · click to start"}</button>}>
      <div className="grid grid-cols-2 gap-3">{box("capital", "Capital ($)")}{box("leverage", "Leverage (x)")}</div>
      <div className="mt-3 flex items-center gap-3">
        <Btn data-testid="mp-save" onClick={() => save({ capital: Number(v.capital), leverage: Number(v.leverage) })}>Save</Btn>
        {msg && <span className={`text-[12px] ${msg.ok ? "text-teal-300" : "text-red-300"}`}>{msg.text}</span>}
      </div>
      <p className="mt-2 text-[11px] text-slate-500">Size per leg = capital × leverage ÷ (sold legs × BTC price), rounded down to 0.001 BTC. The strangle has half on each leg.</p>
    </Card>
  );
}

export default function MarketPlan() {
  const { data, error, reload } = useFetch("/mtplan", 30000, { topic: null });
  const [d, setD] = useState(null);
  useEffect(() => { if (data) setD(data); }, [data]);
  if (error && !d) return <Empty>Could not load this page: {error}</Empty>;
  if (!d) return <Empty>Loading…</Empty>;
  const s = d.summary, m = d.market_now, nx = d.next?.[0], b = d.backtest;
  const shown = new Set((d.open || []).map((t) => t.id));
  const today = (d.today || []).filter((t) => !shown.has(t.id));
  return (
    <div className="space-y-3" data-testid="market-plan">
      <PageHead title="Market-Type Plan · Signals & paper trading" sub={`Secure plan: up → BTC put 2% below at 10:30 · range → put 1% below at 12:30 · down → 4% strangle at 23:30 · all closed by 16:45 IST · paper only, no orders are placed`}
        right={<Btn tone="ghost" onClick={reload}>Refresh</Btn>} />
      {!d.settings.enabled && <Note tone="amber">Paper trading is paused: no new trade or signal until you switch it on.</Note>}
      {d.action && <Action a={d.action} />}
      <div className="grid grid-cols-2 gap-2 md:grid-cols-4" data-testid="mp-top">
        <Tile testid="mp-market" label={`Market type now (${m?.at_ist || "—"} IST)`} value={m?.market || "—"} cls={MKT[m?.market]} sub={m ? `BTC $${n(m.btc, 0)} · ${pct(m.chg30)} vs 30 days ago ($${n(m.btc_30d, 0)})` : "no price"} />
        <Tile testid="mp-next" label="Next check" value={nx ? `${nx.check_ist} IST` : "—"} sub={nx ? `${SLOT[nx.slot]} · needs ${nx.needs} · in ${until(nx.hours)}` : ""} cls={nx && m?.market === nx.needs ? "text-teal-300" : "text-slate-50"} />
        <Tile label="Paper result" value={signedUsd(s.net)} cls={tone(s.net)} sub={`${s.trades} closed · ${s.wins} won · ${s.losses} lost`} />
        <Tile label={`Backtest (Delta India, $${n(b.capital, 0)} at ${b.leverage}x)`} value={`$${n(b.avg_month, 0)} / month`} sub={`${n(b.win * 100, 1)}% wins · max DD ${n(b.max_dd_fixed * 100, 1)}% · worst ${usd(b.worst, 0)}`} />
      </div>
      {nx && m?.market === nx.needs && <Note tone="teal" data-testid="mp-signal">Signal ahead: the market is <b>{m.market}</b> now, so if it is still {nx.needs} at {nx.check_ist} IST the plan sells {SLOT[nx.slot].split(" · ")[1]} at {nx.entry_ist} IST. You get an alert about 15 minutes before.</Note>}
      {!d.action && d.next_sign?.sign && (
        <Card title={`Premium now for the next entry · ${SLOT[d.next_sign.slot]} · ${d.next_sign.entry_ist} IST`} testid="mp-next-sign"
          sub={`if the market is ${d.next_sign.needs} at the check (now ${d.next_sign.market_now || "—"}) · premiums move until the entry`}>
          <PremiumSign s={d.next_sign.sign} label="Before entry" />
          {d.next_sign.legs?.length ? <p className="mt-2 text-[12px] text-slate-400">Nearest strikes now: {d.next_sign.legs.map((l) => `${l.side === "BUY" ? "buy wing " : "sell "}${l.type} ${n(l.strike, 0)} (${l.expiry}) mark $${n(l.mark, 1)}${l.side === "BUY" && l.share < 0.999 ? ` · ${n(l.share * 100, 0)}% of the lots` : ""}`).join(" + ")}.</p> : null}
        </Card>)}
      <div className="grid gap-3 xl:grid-cols-[minmax(0,1fr)_340px]">
        <div className="min-w-0 space-y-3">
          {(d.open || []).map((t) => <Trade key={t.id} t={t} />)}
          <Card title="Today and tomorrow" sub="each check and what the plan did" pad={false} testid="mp-today">
            {today.length || (d.next || []).length ? (
              <div className="overflow-x-auto scroll-thin"><table className="desk-table">
                <thead><tr><th>Expiry</th><th>Slot</th><th>Entry (IST)</th><th>Status</th><th>Market at check</th><th>Premium at entry</th><th>Detail</th></tr></thead>
                <tbody>
                  {today.map((t) => (
                    <tr key={t.id}><td className="font-mono">{t.expiry}</td><td>{SLOT[t.slot]}</td><td className="whitespace-nowrap">{t.entry_ist}</td><td><Badge status={t.status} /></td>
                      <td className={MKT[t.market] || ""}>{t.market ? `${t.market} (${pct(t.chg30)})` : "—"}</td><td><SignPill s={t.sign} /></td>
                      <td className="text-[12px] text-slate-400">{t.status === "closed" ? <span className={tone(t.net)}>{t.exit}, net {signedUsd(t.net)}</span> : t.why || ""}</td></tr>))}
                  {(d.next || []).filter((x) => !today.some((t) => t.expiry === x.expiry && t.slot === x.slot)).map((x) => (
                    <tr key={`${x.expiry}-${x.slot}`}><td className="font-mono">{x.expiry}</td><td>{SLOT[x.slot]}</td><td className="whitespace-nowrap">{x.entry_ist}</td><td><Badge status="waiting" /></td>
                      <td className="text-slate-500">needs {x.needs}</td><td className="text-slate-500">—</td><td className="text-[12px] text-slate-500">check at {x.check_ist} IST, in {until(x.hours)}</td></tr>))}
                </tbody></table></div>) : <div className="px-4 py-6 text-center text-[12.5px] text-slate-500">Nothing scheduled.</div>}
          </Card>
          <Card title="Paper journal" sub={`${s.trades} closed · net ${signedUsd(s.net)}${s.market_net ? ` · at market prices ${signedUsd(s.market_net)}` : ""}`} pad={false} testid="mp-journal">
            {d.journal.length ? (
              <div className="overflow-x-auto scroll-thin"><table className="desk-table">
                <thead><tr><th>Expiry</th><th>Slot</th><th>Market</th><th className="num">BTC at entry</th><th className="num">Strike(s)</th><th className="num">Size / leg</th><th>Premium at entry</th><th className="num">Credit</th><th>Insurance wing</th>
                  <th>How it ended</th><th className="num">Gross</th><th className="num">Costs</th><th className="num">Net</th><th className="num" title="Same trade at the live best bid / ask">Net at market</th><th className="num">Cumulative</th></tr></thead>
                <tbody>{d.journal.map((j) => (
                  <tr key={j.id}><td className="whitespace-nowrap font-mono">{j.expiry}</td><td className="whitespace-nowrap">{SLOT[j.slot]}</td><td className={MKT[j.market]}>{j.market} {pct(j.chg30)}</td>
                    <td className="num">{n(j.spot, 0)}</td><td className="num whitespace-nowrap">{j.strikes.map((k) => n(k, 0)).join(" / ")}</td><td className="num">{j.qty?.toFixed(3)}</td><td><SignPill s={j.sign} /></td><td className="num">{usd(j.credit)}</td>
                    <td className="whitespace-nowrap text-[12px] text-slate-300">{(j.wings || []).length ? j.wings.map((w) => `${n(w.strike, 0)} ${w.type === "P" ? "put" : "call"}${w.share < 0.999 ? ` (${n(w.share * 100, 0)}%)` : ""}`).join(" + ") + ` · ${usd(j.wing_cost)} → ${usd(j.wing_value)}` : <span className="text-slate-500">none</span>}</td>
                    <td className="whitespace-nowrap text-[12px] text-slate-400">{j.exit}, {j.exit_ist}</td><td className={`num ${tone(j.gross)}`}>{signedUsd(j.gross)}</td><td className="num">{usd(j.costs)}</td>
                    <td className={`num font-semibold ${tone(j.net)}`}>{signedUsd(j.net)}</td>
                    <td className={`num ${tone(j.market_net)}`}>{j.market_net == null ? <span className="text-slate-500">{j.seen_live ? "—" : "not seen live"}</span> : signedUsd(j.market_net)}</td>
                    <td className={`num ${tone(j.cumulative)}`}>{signedUsd(j.cumulative)}</td></tr>))}</tbody>
              </table></div>) : <div className="px-4 py-6 text-center text-[12.5px] text-slate-500">No closed paper trade yet. The first check is the down-market check at 23:29 IST on 8 Dec.</div>}
          </Card>
          {Object.keys(s.by_market || {}).length > 0 && (
            <Card title="By market type" testid="mp-by-market"><div className="grid grid-cols-3 gap-2">
              {["Up", "Range", "Down"].map((k) => { const x = s.by_market[k]; return <Tile key={k} label={k} value={x ? signedUsd(x.net) : "—"} cls={x ? tone(x.net) : "text-slate-500"} sub={x ? `${x.trades} trades · ${x.wins} won` : "no trade yet"} />; })}
            </div></Card>)}
        </div>
        <div className="space-y-3">
          <Settings s={d.settings} onSaved={setD} />
          <Card title="Backtest reference" testid="mp-backtest">
            <div className="space-y-1 text-[12.5px] text-slate-300">
              <div>{b.period}: {b.trades} trades ({n(b.per_month, 1)} a month), {n(b.win * 100, 1)}% wins.</div>
              <div>{usd(b.capital, 0)} at {b.leverage}x, {b.stop}: net {usd(b.net_fixed, 0)} fixed ({usd(b.avg_month, 0)} a month), {usd(b.net_comp, 0)} compounded (end balance {usd(b.capital + b.net_comp, 0)}).</div>
              <div>Max drawdown {n(b.max_dd_fixed * 100, 1)}% fixed, {n(b.max_dd_comp * 100, 1)}% compounded; worst trade {usd(b.worst, 0)}; losing months {b.losing_months}.</div>
              <div>Years: {Object.entries(b.years).map(([y, v]) => `${y} ${usd(v, 0)}`).join(" · ")}.</div>
              {b.without_wing && <div className="text-slate-400">Without the wing: net {usd(b.without_wing.net_fixed, 0)} fixed, {usd(b.without_wing.net_comp, 0)} compounded, worst trade {usd(b.without_wing.worst, 0)}, drawdown {n(b.without_wing.max_dd_fixed * 100, 1)}% / {n(b.without_wing.max_dd_comp * 100, 1)}%.</div>}
            </div>
          </Card>
          <Card title="Event log" pad={false}>
            <ul className="max-h-[420px] divide-y divide-line overflow-y-auto scroll-thin text-[12px]">
              {d.events.length ? d.events.map((e, i) => (
                <li key={i} className="px-3 py-2"><div className="font-mono text-[10.5px] text-slate-500">{new Date(e.at).toLocaleString("en-GB", { timeZone: "Asia/Kolkata", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })} IST</div>
                  <div className={e.level === "warn" ? "text-amber-200" : e.level === "good" ? "text-teal-200" : "text-slate-300"}>{e.text}</div></li>)) : <li className="px-3 py-4 text-slate-500">Nothing yet.</li>}
            </ul>
          </Card>
        </div>
      </div>
      {d.playbook && (
        <Card title="How to trade it, step by step" testid="mp-playbook" sub="what to do and what not to do" pad={false}>
          <div className="overflow-x-auto scroll-thin"><table className="desk-table">
            <thead><tr><th>When</th><th>Do</th><th>Do not</th></tr></thead>
            <tbody>{d.playbook.map((p) => (
              <tr key={p.when}><td className="whitespace-nowrap align-top font-semibold text-slate-100">{p.when}</td><td className="align-top text-[12.5px] text-teal-100">{p.do}</td><td className="align-top text-[12.5px] text-red-200">{p.dont}</td></tr>))}</tbody>
          </table></div>
        </Card>)}
      {d.bands && (
        <Card title="Premium sign: the bands" testid="mp-bands" sub={`a sign only, every trade is still taken · ${d.bands.size}`} pad={false}>
          <BandsTable t={d.bands} />
          <p className="px-4 py-2 text-[11.5px] text-slate-500">Implied vol = how rich the premium is, worked out from the premium, the BTC price, the strike and the hours left to the 17:30 IST expiry (the strangle: one IV for both legs).
            Red: up {d.bands.red_when.Up} · range {d.bands.red_when.Range} · down {d.bands.red_when.Down}.</p>
        </Card>)}
      <RuleCard items={d.rules.map((t, i) => ({ label: `${i + 1}`, text: t }))} testid="mp-rule" />
    </div>
  );
}
