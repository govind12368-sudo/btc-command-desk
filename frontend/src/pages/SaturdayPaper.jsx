import React, { useEffect, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { api, errText } from "@/lib/api";
import { Card, PageHead, Empty, Note, RuleCard } from "@/components/desk/ui";
import { Field, Input, Btn } from "@/components/desk/forms";
import { n, signedUsd } from "@/lib/fmt";
import { FlyRule } from "@/components/desk/RuleEasy";
import { useViewSize, ViewSizeBar } from "@/components/desk/ViewSize";
import { qtyMargin } from "@/lib/sizing";

// Owner, 14 Dec 2026: the bar at the top re-sizes every figure to any capital and leverage (Delta's margin rule, as the bot sizes
// itself); the bot's own settings and journal entries are untouched and shown as "as traded".
const SAT_RULE = "Lots by Delta's margin rule, the Lot Calculator's arithmetic: capital kept free comes off first, each sold leg needs BTC index ÷ leverage per BTC, the wings are paid in full, fees on all four legs; rounded down to whole lots. Half of that in a volatile week (30-day volatility above 55.2%).";
const lotsAt = (cap, lev, j) => (j?.spot && j.need_extra_btc != null ? Math.floor(Math.round(qtyMargin(cap, lev, j.spot, 2, j.need_extra_btc, j.keep_free_pct ?? 10) * 1000) * (j.share ?? 1) + 1e-9) : 0);   // half size in a volatile week
const p1 = (v) => (v == null ? "—" : `${(v * 100).toFixed(1)}%`);

// Saturday Fly paper trading (owner, 5 Dec 2026; the 2x stop was removed on 18 Dec 2026: held to settlement; since 25 Dec 2026 closed at 17:04, before Option Picks). Admin only, paper only:
// the server holds no keys and places no orders. The rule runs on Delta's live data with the backtest's own code (backend/satpaper.py). A trade
// that opened under the old rule keeps its stop (c.rule_stop is a number); new trades have none (c.rule_stop is null).
const usd = (v, d = 2) => (v == null ? "—" : `${v < 0 ? "−" : ""}$${n(Math.abs(v), d)}`);
const tone = (v) => (v > 0 ? "text-teal-300" : v < 0 ? "text-red-300" : "text-slate-200");
const STATUS = { open: ["OPEN", "text-amber-300 border-amber-400/40"], closed: ["CLOSED", "text-slate-300 border-line2"], settling: ["WAITING FOR SETTLEMENT", "text-sky-300 border-sky-400/40"],
  skipped: ["SKIPPED", "text-slate-400 border-line2"], waiting: ["WAITING FOR 21:35", "text-slate-300 border-line2"] };

function Tile({ label, value, sub, cls = "text-slate-50", testid, small = false }) {
  return (
    <div className="min-w-0 rounded-lg border border-line bg-panel2/60 px-3 py-2" data-testid={testid}>
      <div className="truncate text-[11px] text-slate-400">{label}</div>
      <div className={`truncate font-mono ${small ? "text-[14px]" : "text-[17px]"} font-bold leading-snug ${cls}`}>{value}</div>
      <div className="truncate text-[10.5px] text-slate-500">{sub || " "}</div>
    </div>
  );
}

function Current({ c, size }) {
  const [label, cls] = STATUS[c.status] || STATUS.waiting;
  const open = c.status === "open";
  const legacy = c.rule_stop != null;                                              // opened under the previous rule: a stop at 2x the credit
  const mine = size ? lotsAt(size.cap, size.lev, c) : 0, q = mine / 1000;          // lots at the viewer's size; the bot's own are c.lots
  const at = (perBtc) => (perBtc == null || !mine ? null : perBtc * q);
  const reach = !legacy || !(c.max_cost_per_btc && c.stop_per_btc && c.stop_per_btc > c.max_cost_per_btc);      // the wings cap the cost to close
  const used = legacy ? (reach && c.stop_per_btc && c.cost_now_per_btc != null ? Math.max(0, Math.min(1, c.cost_now_per_btc / c.stop_per_btc)) : null)
    : (c.max_cost_per_btc && c.cost_now_per_btc != null ? Math.max(0, Math.min(1, c.cost_now_per_btc / c.max_cost_per_btc)) : null);
  const k = c.legs?.[0]?.strike, kp = c.legs?.[2]?.strike, kc = c.legs?.[3]?.strike;
  const ratio = c.credit_per_btc && c.cost_now_per_btc != null ? c.cost_now_per_btc / c.credit_per_btc : null;   // 1x = breakeven at marks
  return (
    <Card title={`This week · expiry Sat ${c.expiry ? new Date(`${c.expiry}T00:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" }) : ""}, 17:30 IST`} testid="sp-current"
      right={<span className={`rounded-sm border px-1.5 py-0.5 font-mono text-[10.5px] ${cls}`} data-testid="sp-status">{label}</span>}>
      {c.why && <Note tone="slate" className="mb-3">{c.why}</Note>}
      {c.legs?.length ? (
        <>
          {legacy && <Note tone="amber" className="mb-3" data-testid="sp-legacy">This trade opened under the previous rule (stop at {c.rule_stop}× the credit) and keeps it. New trades have no stop: they are closed on Saturday at 17:04, and the wings cap the loss.</Note>}
          {legacy && !reach && <Note tone="slate" className="mb-3" data-testid="sp-unreachable">The stop cannot be reached this week: 2× the credit is ${n(c.stop_per_btc, 0)} per BTC, but the wings cap the cost to close at ${n(c.max_cost_per_btc, 0)}. The trade is held to expiry; the wings set the largest loss.</Note>}
          {!c.seen_live && <Note tone="slate" className="mb-3">Rebuilt from Delta's history: the bot was not running at this week's 21:30 entry, so there is no market-price view for it.</Note>}
          <div className="grid grid-cols-2 gap-2 md:grid-cols-4 2xl:grid-cols-8">
            <Tile label="Lots per leg, your size" value={mine ? n(mine, 0) : "—"} sub={`${c.share < 1 ? "half size · " : ""}${q.toFixed(3)} BTC · $${n(size?.cap, 0)} × ${n(size?.lev, 0)}x`} cls="text-amber-300" />
            <Tile label="Credit received" value={mine ? usd(at(c.credit_per_btc)) : usd(c.credit)} sub={`$${n(c.credit_per_btc, 0)} per BTC · bot ${usd(c.credit)}`} cls="text-teal-300" />
            <Tile label="BTC index at entry" value={`$${n(c.spot, 0)}`} sub={`sold strike ${n(k, 0)}`} />
            {open ? <Tile label="P&L now (marks)" value={mine && c.pnl_now_btc != null ? signedUsd(at(c.pnl_now_btc)) : signedUsd(c.pnl_now)} cls={tone(c.pnl_now)} sub={`${c.checked_ist ? `5-min candle to ${c.checked_ist}` : ""} · bot ${signedUsd(c.pnl_now)}`} testid="sp-pnl-now" />
              : <Tile label="Net result" value={c.net == null ? "—" : mine && c.net_btc != null ? signedUsd(at(c.net_btc)) : signedUsd(c.net)} cls={tone(c.net)} sub={`${c.exit === "Stop" ? `closed by the stop, ${c.exit_ist}` : c.exit === "Settle" ? `settled at ${n(c.settle, 1)}` : c.exit ? "closed at 17:04" : ""} · bot ${signedUsd(c.net)}`} />}
            {legacy ? <>
              <Tile label="Stop: cost to close at" value={usd(c.stop_per_btc, 0)} sub={`per BTC · ${c.rule_stop}× the credit`} />
              <Tile label="SL price (BTC, by expiry)" value={c.stop_btc ? `${n(c.stop_btc[0], 0)} · ${n(c.stop_btc[1], 0)}` : "—"} sub={!reach ? "not reachable: the wings cap the loss" : "below · above; earlier it fires nearer the strike"} cls="text-red-300" testid="sp-stop-price" small />
              <Tile label="Loss if the stop fires" value={c.stop_loss == null ? "—" : mine && c.credit_per_btc ? signedUsd(c.stop_loss / Math.max(c.btc || 0, 1e-9) * q) : signedUsd(c.stop_loss)} sub={`biggest possible (wing width) ${c.far_loss == null ? "—" : mine && c.btc ? signedUsd(c.far_loss / c.btc * q) : signedUsd(c.far_loss)}`} cls="text-red-300" />
              <Tile label="Cost to close now" value={c.cost_now_per_btc == null ? "—" : usd(c.cost_now_per_btc, 0)} sub={!reach ? `at most ${usd(c.max_cost_per_btc, 0)} (wing width)` : used == null ? "" : `${Math.round(used * 100)}% of the way to the stop`} cls={used >= 0.8 ? "text-red-300" : "text-slate-50"} />
            </> : <>
              <Tile label="Breakeven at expiry (BTC)" value={k && c.credit_per_btc ? `${n(k - c.credit_per_btc, 0)} · ${n(k + c.credit_per_btc, 0)}` : "—"} sub="ends inside: a win · outside: a loss" testid="sp-breakeven" small />
              <Tile label="Wings (loss capped)" value={kp && kc ? `${n(kp, 0)} · ${n(kc, 0)}` : "—"} sub={c.close_ts ? "no target, no stop: closed Saturday 17:04" : "no stop: held to 17:30 (opened under the old rule)"} cls="text-sky-300" testid="sp-wings" small />
              <Tile label="Largest possible loss" value={c.far_loss == null ? "—" : mine && c.btc ? signedUsd(c.far_loss / c.btc * q) : signedUsd(c.far_loss)} sub={`BTC at or past a wing · bot ${signedUsd(c.far_loss)}`} cls="text-red-300" testid="sp-far-loss" />
              <Tile label="Cost to close now" value={c.cost_now_per_btc == null ? "—" : usd(c.cost_now_per_btc, 0)} sub={ratio == null ? "" : `${ratio.toFixed(2)}× the credit · 1× is breakeven at marks`} cls={ratio >= 2 ? "text-red-300" : ratio >= 1 ? "text-amber-300" : "text-slate-50"} testid="sp-cost-now" />
            </>}
          </div>
          <p className="mt-2 text-[11.5px] text-slate-500">Paper bot as traded: {n(c.lots, 0)} lots per leg ({c.btc?.toFixed(3)} BTC) at ${n(c.capital, 0)} × {c.leverage}x, {c.keep_free_pct ?? 10}% kept free. {c.rv30 != null ? `BTC's 30-day volatility was ${p1(c.rv30)} at the entry: ${c.share < 1 ? "half" : "full"} size. ` : ""}Rule: {c.rule_label}.{legacy && c.stop_btc ? ` SL price: the stop fires when the four legs cost ${c.rule_stop}× the credit on a 5-minute mark; by expiry that is about BTC ${n(c.stop_btc[0], 0)} or ${n(c.stop_btc[1], 0)}, earlier it fires nearer the strike.` : ""}{!legacy ? " Overnight the four legs can show 2–4× the credit as an unrealised loss and still settle inside the breakeven: the backtest held every one (3 of 154 nights, to 12 Dec 2026, went past 3×, all three lost either way)." : ""}</p>
          {open && used != null && (
            <div className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-panel2" title={legacy ? "Cost to close against the stop level" : "Cost to close against the wing width (the largest possible cost)"}>
              <div className={`h-full ${legacy ? (used >= 0.8 ? "bg-red-400" : used >= 0.5 ? "bg-amber-400" : "bg-teal-400") : (ratio >= 2 ? "bg-red-400" : ratio >= 1 ? "bg-amber-400" : "bg-teal-400")}`} style={{ width: `${used * 100}%` }} />
            </div>)}
          <div className="mt-3 overflow-x-auto scroll-thin"><table className="desk-table" data-testid="sp-legs">
            <thead><tr><th>Leg</th><th>Symbol</th><th className="num">Mark at entry</th><th className="num" title="Mark less 1% for a sold leg, plus 1% for a bought leg">Paper fill</th>
              <th className="num" title="Best bid for a sold leg, best ask for a bought leg, when the bot saw the entry">Market price</th><th className="num">{open ? "Mark now" : "Exit / settle"}</th></tr></thead>
            <tbody>{c.legs.map((l) => (
              <tr key={l.symbol}><td className="whitespace-nowrap font-semibold"><span className={l.side === "SELL" ? "text-amber-300" : "text-sky-300"}>{l.side === "SELL" ? "Sell" : "Buy"}</span> {l.label.replace(/^(Sell|Buy) /, "")}</td>
                <td className="whitespace-nowrap font-mono text-[12px] text-slate-400">{l.symbol}</td><td className="num">{usd(l.mark_entry)}</td><td className="num font-semibold">{usd(l.fill)}</td>
                <td className="num">{l.market_in == null ? "—" : usd(l.market_in)}</td><td className="num">{usd(open ? l.mark_now : l.exit)}</td></tr>))}</tbody>
          </table></div>
          {c.market_credit != null && (
            <p className="mt-2 text-[12px] text-slate-400" data-testid="sp-market">At the live best bid / ask the credit would have been <span className="font-mono text-slate-200">{usd(c.market_credit)}</span>
              {c.market_vs_rule ? <> ({Math.round(c.market_vs_rule * 100)}% of the rule's)</> : null}{c.market_net != null ? <>; result at market prices <span className={`font-mono ${tone(c.market_net)}`}>{signedUsd(c.market_net)}</span></> : null}.</p>)}
        </>
      ) : <Empty>The trade opens at the first 5-minute candle after Friday 21:30 IST.</Empty>}
    </Card>
  );
}

function Settings({ s, onSaved }) {
  const [v, setV] = useState({ capital: String(s.capital), leverage: String(s.leverage), keep_free_pct: String(s.keep_free_pct) });
  const [msg, setMsg] = useState(null);
  useEffect(() => { setV({ capital: String(s.capital), leverage: String(s.leverage), keep_free_pct: String(s.keep_free_pct) }); }, [s.capital, s.leverage, s.keep_free_pct]);
  const save = async (patch) => {
    setMsg(null);
    try { onSaved((await api.post("/satpaper/settings", patch)).data); setMsg({ ok: true, text: "Saved. Applies from the next Friday entry." }); } catch (e) { setMsg({ ok: false, text: errText(e) }); }
  };
  const box = (k, label) => <Field label={label}><Input type="number" min="0" step="any" inputMode="decimal" value={v[k]} onWheel={(e) => e.currentTarget.blur()} onChange={(e) => setV((x) => ({ ...x, [k]: e.target.value }))} /></Field>;
  return (
    <Card title="Paper bot settings" sub="the bot's own size; the bar at the top only changes how figures are shown" testid="sp-settings" right={
      <button type="button" data-testid="sp-toggle" onClick={() => save({ enabled: !s.enabled })}
        className={`rounded-sm border px-2 py-1 font-mono text-[11px] ${s.enabled ? "border-teal-400/50 bg-teal-500/10 text-teal-300" : "border-line2 text-slate-400"}`}>{s.enabled ? "ON · click to pause" : "PAUSED · click to start"}</button>}>
      <div className="grid grid-cols-3 gap-3">{box("capital", "Capital ($)")}{box("leverage", "Leverage (x)")}{box("keep_free_pct", "Keep free (%)")}</div>
      <div className="mt-3 flex items-center gap-3">
        <Btn data-testid="sp-save" onClick={() => save({ capital: Number(v.capital), leverage: Number(v.leverage), keep_free_pct: Number(v.keep_free_pct) })}>Save</Btn>
        {msg && <span className={`text-[12px] ${msg.ok ? "text-teal-300" : "text-red-300"}`}>{msg.text}</span>}
      </div>
      <p className="mt-2 text-[11px] text-slate-500">Lots come from these by Delta's margin rule, as in the Lot Calculator. An open trade keeps the size it opened with.</p>
    </Card>
  );
}

export default function SaturdayPaper({ embedded = false }) {
  const { data, error, reload } = useFetch("/satpaper", 60000, { topic: null });
  const [d, setD] = useState(null);
  useEffect(() => { if (data) setD(data); }, [data]);
  const vs = useViewSize("satpaper", d?.settings ? { cap: d.settings.capital, lev: d.settings.leverage } : null);
  if (error && !d) return <Empty>Could not load this page: {error}</Empty>;
  if (!d) return <Empty>Loading…</Empty>;
  const s = d.summary;
  const h = Math.max(0, d.hours_to_next);
  // the journal at the viewer's size: per-BTC figures x the lots the margin rule gives at that capital and leverage
  const J = d.journal.map((j) => { const lots = lotsAt(vs.size.cap, vs.size.lev, j), q = lots / 1000; const ok = lots > 0 && j.net_btc != null;
    return { ...j, my_lots: lots, my_gross: ok ? j.gross_btc * q : null, my_fees: ok ? j.fees_btc * q : null, my_net: ok ? j.net_btc * q : null, my_credit: ok ? j.credit_per_btc * q : null, my_market: ok && j.market_net_btc != null ? j.market_net_btc * q : null }; });
  let cum = 0;
  for (let i = J.length - 1; i >= 0; i--) { cum += J[i].my_net || 0; J[i].my_cum = cum; }      // newest first in the journal
  const myNets = J.filter((j) => j.my_net != null).map((j) => j.my_net), myNet = myNets.reduce((a, b) => a + b, 0);
  // the live open trade as the journal's first row (owner, 18 Dec 2026), with the marks of the last 5-minute candle
  const c = d.current, live = c && c.legs?.length && (c.status === "open" || c.status === "settling") ? c : null;
  const liveLots = live ? lotsAt(vs.size.cap, vs.size.lev, live) : 0, liveQ = liveLots / 1000;
  const livePnl = live ? (liveLots && live.pnl_now_btc != null ? live.pnl_now_btc * liveQ : live.pnl_now) : null;
  return (
    <div className="space-y-3" data-testid="saturday-paper">
      <FlyRule practice half={d.vol?.rv30 != null ? d.vol.share < 1 : null} rv={d.vol?.rv30} />
      <ViewSizeBar vs={vs} rule={SAT_RULE} bot={{ cap: d.settings.capital, lev: d.settings.leverage }} testid="sp-view" />
      {embedded ? (
        <div className="flex flex-wrap items-center justify-between gap-2 text-[12.5px] text-slate-400" data-testid="sp-next">
          <span>Next entry <span className="text-slate-200">{d.next_entry}</span> (in {Math.floor(h / 24) ? `${Math.floor(h / 24)} d ` : ""}{Math.floor(h % 24)} h) · the backtest's own rule on Delta's live prices</span>
          <Btn tone="ghost" onClick={reload}>Refresh</Btn>
        </div>
      ) : (
        <PageHead title="Saturday Fly · Paper trading" sub={`Closed Saturday 17:04, no target, no stop, wings 5%, half size in volatile weeks · live on Delta's prices with the backtest's own rule · paper only, no orders are placed · next entry ${d.next_entry} (in ${Math.floor(h / 24) ? `${Math.floor(h / 24)} d ` : ""}${Math.floor(h % 24)} h)`}
          right={<Btn tone="ghost" onClick={reload}>Refresh</Btn>} />
      )}
      {d.vol?.rv30 != null && (
        <Note tone={d.vol.share < 1 ? "amber" : "slate"} data-testid="sp-vol">Size for the next Friday if nothing changes: <b>{d.vol.share < 1 ? "half" : "full"}</b>. BTC's 30-day volatility is {p1(d.vol.rv30)}; above {p1(d.vol.line)} the bot trades half the lots.</Note>)}
      {!d.settings.enabled && <Note tone="amber">Paper trading is paused: no new trade opens on Friday until you switch it on.</Note>}
      <div className="grid gap-3 xl:grid-cols-[minmax(0,1fr)_340px]">
        <div className="min-w-0 space-y-3">
          {d.current ? <Current c={d.current} size={vs.size} /> : <Card title="This week"><Empty>No paper trade yet. The first one opens on {d.next_entry}.</Empty></Card>}
          <Card title="Paper journal at your size" sub={`${s.trades} closed · ${s.wins} won · ${s.losses} lost · net ${signedUsd(myNet)} at $${n(vs.size.cap, 0)} × ${n(vs.size.lev, 0)}x · as traded by the bot ${signedUsd(s.net)}${s.market_weeks ? ` (at market prices ${signedUsd(s.market_net)}, ${s.market_weeks} weeks)` : ""}`} pad={false} testid="sp-journal">
            {d.journal.length || live ? (
              <div className="overflow-x-auto scroll-thin"><table className="desk-table">
                <thead><tr><th>Expiry</th><th className="num">BTC at entry</th><th className="num">Put wing · sold · call wing</th><th className="num" title="At your size">Lots</th><th className="num" title="At your size">Credit</th><th>How it ended</th>
                  <th className="num" title="At your size">Gross</th><th className="num" title="At your size">Fees</th><th className="num" title="At your size">Net</th><th className="num" title="At your size">Cumulative</th>
                  <th className="num" title="What the paper bot really did, at its own size">As traded (lots · net)</th><th className="num" title="Same trade at the live best bid / ask, at your size">Net at market</th></tr></thead>
                <tbody>{live && (
                  <tr key="live" className="bg-amber-500/5" data-testid="sp-open-row"><td className="whitespace-nowrap font-mono">{live.expiry} <span className="ml-1 rounded-sm border border-amber-400/40 px-1 py-0.5 text-[10px] text-amber-300">{live.status === "open" ? "OPEN" : "SETTLING"}</span></td><td className="num">{n(live.spot, 0)}</td>
                    <td className="num whitespace-nowrap">{n(live.legs[2].strike, 0)} · {n(live.legs[0].strike, 0)} · {n(live.legs[3].strike, 0)}</td><td className="num">{liveLots || "—"}{live.share < 1 ? <span className="ml-1 text-[10.5px] text-slate-500">half</span> : null}</td><td className="num">{liveLots ? usd(live.credit_per_btc * liveQ) : usd(live.credit)}</td>
                    <td className="whitespace-nowrap text-[12px] text-amber-200">{live.status === "open" ? `Open · cost to close ${usd(live.cost_now_per_btc, 0)} per BTC${live.checked_ist ? ` (to ${live.checked_ist})` : ""}` : "Waiting for Delta's settlement price"}</td>
                    <td className="num text-slate-500">—</td><td className="num text-slate-500">—</td><td className={`num font-semibold ${tone(livePnl)}`}>{livePnl == null ? "—" : `${signedUsd(livePnl)} now`}</td>
                    <td className="num text-slate-500">—</td><td className="num whitespace-nowrap text-[12px] text-slate-400">{live.lots} · <span className={tone(live.pnl_now)}>{live.pnl_now == null ? "—" : signedUsd(live.pnl_now)}</span></td><td className="num text-slate-500">—</td></tr>)}
                {J.map((j) => (
                  <tr key={j.expiry}><td className="whitespace-nowrap font-mono">{j.expiry}</td><td className="num">{n(j.spot, 0)}</td>
                    <td className="num whitespace-nowrap">{n(j.strikes[2], 0)} · {n(j.strikes[0], 0)} · {n(j.strikes[3], 0)}</td><td className="num">{j.my_lots || "—"}{j.share < 1 ? <span className="ml-1 text-[10.5px] text-slate-500">half</span> : null}</td><td className="num">{usd(j.my_credit)}</td>
                    <td className="whitespace-nowrap text-[12px] text-slate-400">{j.exit === "Stop" ? `Stop, ${j.exit_ist}` : j.exit === "Settle" ? `Settled at ${n(j.settle, 0)}` : "Closed at 17:04"}</td>
                    <td className={`num ${tone(j.my_gross)}`}>{signedUsd(j.my_gross)}</td><td className="num">{usd(j.my_fees)}</td><td className={`num font-semibold ${tone(j.my_net)}`}>{signedUsd(j.my_net)}</td>
                    <td className={`num ${tone(j.my_cum)}`}>{signedUsd(j.my_cum)}</td>
                    <td className="num whitespace-nowrap text-[12px] text-slate-400">{j.lots} · <span className={tone(j.net)}>{signedUsd(j.net)}</span></td>
                    <td className={`num ${tone(j.my_market)}`}>{j.market_net == null ? <span className="text-slate-500">{j.seen_live ? "—" : "not seen live"}</span> : signedUsd(j.my_market ?? j.market_net)}</td></tr>))}</tbody>
              </table></div>) : <div className="px-4 py-6 text-center text-[12.5px] text-slate-500">The first paper trade closes on Saturday at 17:04 IST.</div>}
          </Card>
        </div>
        <div className="space-y-3">
          <Settings s={d.settings} onSaved={setD} />
          <Card title="Event log" pad={false}>
            <ul className="max-h-[360px] divide-y divide-line overflow-y-auto scroll-thin text-[12px]">
              {d.events.length ? d.events.map((e, i) => (
                <li key={i} className="px-3 py-2"><div className="font-mono text-[10.5px] text-slate-500">{new Date(e.at).toLocaleString("en-GB", { timeZone: "Asia/Kolkata", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })} IST</div>
                  <div className={e.level === "warn" ? "text-amber-200" : e.level === "good" ? "text-teal-200" : "text-slate-300"}>{e.text}</div></li>)) : <li className="px-3 py-4 text-slate-500">Nothing yet.</li>}
            </ul>
          </Card>
        </div>
      </div>
      <RuleCard items={d.rules.map((t, i) => ({ label: `${i + 1}`, text: t }))} testid="sp-rule" />
    </div>
  );
}
