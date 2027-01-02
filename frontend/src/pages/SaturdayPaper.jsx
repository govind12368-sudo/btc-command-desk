import SkippedTrades from "@/components/desk/SkippedTrades";
import React, { useEffect, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { api, errText } from "@/lib/api";
import { Card, PageHead, Empty, Note, RuleCard } from "@/components/desk/ui";
import { Btn } from "@/components/desk/forms";
import { n, signedUsd } from "@/lib/fmt";
import { FLY_V } from "@/lib/names";
import { FlyRule } from "@/components/desk/RuleEasy";
import { qtyFor } from "@/lib/sizing";

// One size (owner, 29 Dec 2026): the page's capital and leverage are also the practice trades' own. Lots = capital x leverage / 2 / BTC price, the backtest's rule.
const lotsAt = (cap, lev, j) => (j?.spot ? Math.round(qtyFor(cap, lev, 2, j.spot) * 1000 * (j.share || 1)) : 0);
const p1 = (v) => (v == null ? "—" : `${(v * 100).toFixed(1)}%`);

// Saturday Fly paper trading (owner, 5 Dec 2026; the 2x stop was removed on 18 Dec 2026: held to settlement; held to the 17:30 settlement; 25-29 Dec 2026 closed at 17:04). Admin only, paper only:
// the server holds no keys and places no orders. The rule runs on Delta's live data with the backtest's own code (backend/satpaper.py). A trade
// that opened under the old rule keeps its stop (c.rule_stop is a number); new trades have none (c.rule_stop is null).
const usd = (v, d = 2) => (v == null ? "—" : `${v < 0 ? "−" : ""}$${n(Math.abs(v), d)}`);
const tone = (v) => (v > 0 ? "text-teal-300" : v < 0 ? "text-red-300" : "text-slate-200");
const STATUS = { open: ["OPEN", "text-amber-300 border-amber-400/40"], closed: ["CLOSED", "text-slate-300 border-line2"], settling: ["WAITING FOR SETTLEMENT", "text-sky-300 border-sky-400/40"],
  skipped: ["SKIPPED", "text-slate-400 border-line2"], waiting: ["WAITING FOR 21:35", "text-slate-300 border-line2"] };

function Tile({ label, value, sub, cls = "text-slate-50", testid, small = false }) {
  return (
    <div className="min-w-0 rounded-lg border border-line bg-panel2/60 px-3 py-2" data-testid={testid}>
      <div className="truncate text-[12px] text-slate-400">{label}</div>
      <div className={`truncate font-mono ${small ? "text-[14px]" : "text-[17px]"} font-bold leading-snug ${cls}`}>{value}</div>
      <div className="truncate text-[12px] text-slate-500">{sub || " "}</div>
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
      right={<span className={`rounded-sm border px-1.5 py-0.5 font-mono text-[12px] ${cls}`} data-testid="sp-status">{label}</span>}>
      {c.why && <Note tone="slate" className="mb-3">{c.why}</Note>}
      {c.legs?.length ? (
        <>
          {legacy && <Note tone="amber" className="mb-3" data-testid="sp-legacy">This trade opened under the previous rule (stop at {c.rule_stop}× the credit) and keeps it. New trades have no stop: they are held to Saturday 17:30, and the wings cap the loss.</Note>}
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
              <Tile label="Wings (loss capped)" value={kp && kc ? `${n(kp, 0)} · ${n(kc, 0)}` : "—"} sub={c.close_ts ? "no stop: closed Saturday 17:04 (opened under the old rule)" : "no target, no stop: settles Saturday 17:30"} cls="text-sky-300" testid="sp-wings" small />
              <Tile label="Largest possible loss" value={c.far_loss == null ? "—" : mine && c.btc ? signedUsd(c.far_loss / c.btc * q) : signedUsd(c.far_loss)} sub={`BTC at or past a wing · bot ${signedUsd(c.far_loss)}`} cls="text-red-300" testid="sp-far-loss" />
              <Tile label="Cost to close now" value={c.cost_now_per_btc == null ? "—" : usd(c.cost_now_per_btc, 0)} sub={ratio == null ? "" : `${ratio.toFixed(2)}× the credit · 1× is breakeven at marks`} cls={ratio >= 2 ? "text-red-300" : ratio >= 1 ? "text-amber-300" : "text-slate-50"} testid="sp-cost-now" />
            </>}
          </div>
          <p className="mt-2 text-[12px] text-slate-500">Practice bot as traded: {n(c.lots, 0)} lots per leg ({c.btc?.toFixed(3)} BTC) at ${n(c.capital, 0)} × {c.leverage}x. {c.rv30 != null ? `BTC's 30-day volatility was ${p1(c.rv30)} at the entry${c.fair != null ? `, the entry IV ${p1(c.iv)}, ${Math.round(c.fair * 100)}% of the volatility index` : ""}. ` : ""}Rule: {c.rule_label}.{legacy && c.stop_btc ? ` SL price: the stop fires when the four legs cost ${c.rule_stop}× the credit on a 5-minute mark; by expiry that is about BTC ${n(c.stop_btc[0], 0)} or ${n(c.stop_btc[1], 0)}, earlier it fires nearer the strike.` : ""}{!legacy ? " Overnight the four legs can show 2–4× the credit as an unrealised loss and still settle inside the breakeven: the backtest held every one (3 of 154 nights, to 12 Dec 2026, went past 3×, all three lost either way)." : ""}</p>
          {open && used != null && (
            <div className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-panel2" title={legacy ? "Cost to close against the stop level" : "Cost to close against the wing width (the largest possible cost)"}>
              <div className={`h-full ${legacy ? (used >= 0.8 ? "bg-red-400" : used >= 0.5 ? "bg-amber-400" : "bg-teal-400") : (ratio >= 2 ? "bg-red-400" : ratio >= 1 ? "bg-amber-400" : "bg-teal-400")}`} style={{ width: `${used * 100}%` }} />
            </div>)}
          <div className="mt-3 overflow-x-auto scroll-thin"><table className="desk-table" data-testid="sp-legs">
            <thead><tr><th>Leg</th><th>Symbol</th><th className="num">Mark at entry</th><th className="num" title="Mark less 1% for a sold leg, plus 1% for a bought leg">Practice fill</th>
              <th className="num" title="Best bid for a sold leg, best ask for a bought leg, when the bot saw the entry">Market price</th><th className="num">{open ? "Mark now" : "Exit / settle"}</th></tr></thead>
            <tbody>{c.legs.map((l) => (
              <tr key={l.symbol}><td className="whitespace-nowrap font-semibold"><span className={l.side === "SELL" ? "text-amber-300" : "text-sky-300"}>{l.side === "SELL" ? "Sell" : "Buy"}</span> {l.label.replace(/^(Sell|Buy) /, "")}</td>
                <td className="whitespace-nowrap font-mono text-[13px] text-slate-400">{l.symbol}</td><td className="num">{usd(l.mark_entry)}</td><td className="num font-semibold">{usd(l.fill)}</td>
                <td className="num">{l.market_in == null ? "—" : usd(l.market_in)}</td><td className="num">{usd(open ? l.mark_now : l.exit)}</td></tr>))}</tbody>
          </table></div>
          {c.market_credit != null && (
            <p className="mt-2 text-[13px] text-slate-400" data-testid="sp-market">At the live best bid / ask the credit would have been <span className="font-mono text-slate-200">{usd(c.market_credit)}</span>
              {c.market_vs_rule ? <> ({Math.round(c.market_vs_rule * 100)}% of the rule's)</> : null}{c.market_net != null ? <>; result at market prices <span className={`font-mono ${tone(c.market_net)}`}>{signedUsd(c.market_net)}</span></> : null}.</p>)}
        </>
      ) : <Empty>{c.status === "skipped" ? "No trade was opened this week. What it would have made is in \"Skipped weeks\" below." : "The trade opens at the first 5-minute candle after Friday 21:30 IST."}</Empty>}
    </Card>
  );
}

// The skipped weeks, followed in the background (owner, 2 Jan 2027): what each would have made at the size of the page.
const WHY = { wild: "Volatile week", thin: "Thin premium", unread: "Price not readable" };
function SkippedWeeks({ rows, size }) {
  const R = (rows || []).map((r) => {
    const q = lotsAt(size.cap, size.lev, { spot: r.spot }) / 1000;
    return { key: r.day, reason: r.reason, usd: r.net_btc == null ? null : r.net_btc * q, now: r.now_btc == null ? null : r.now_btc * q,
      cells: [<span className="whitespace-nowrap font-mono">{r.day}</span>, <span className="whitespace-nowrap">{WHY[r.reason] || r.reason}{r.traded && <span className="block text-[12px] text-slate-400">traded under the older rule</span>}</span>, p1(r.rv30), r.iv && r.dvol ? `${Math.round((r.iv * 1e4) / r.dvol)}%` : "—", `${n(r.wing_put, 0)} · ${n(r.body, 0)} · ${n(r.wing_call, 0)}`, r.settle ? n(r.settle, 0) : "—"] };
  });
  return <SkippedTrades testid="sp-skipped" what="weeks" rows={R} groups={Object.entries(WHY)} sub={`followed in the background at $${n(size.cap, 0)} × ${n(size.lev, 0)}x, after fees · not traded, in no total of this site`}
    heads={[["Saturday"], ["Why skipped"], ["Volatility", true, "BTC's 30-day volatility at the entry; above 55.2% there is no trade"], ["IV / index", true, "Entry IV as a share of the volatility index; under 70% there is no trade"], ["Put wing · sold · call wing", true], ["BTC at 17:30", true]]}
    note="Every skipped Saturday since April 2024, at the same strikes, prices and fees as a real trade. Weeks up to December 2026 are from the backtest, later weeks from the live prices. A few weeks were traded in practice before this rule existed: today it would skip them, so they count here too." />;
}

function Switch({ s, onSaved }) {
  const [msg, setMsg] = useState(null);
  const save = async () => { setMsg(null); try { onSaved((await api.post("/satpaper/settings", { enabled: !s.enabled })).data); } catch (e) { setMsg(errText(e)); } };
  return (
    <Card title="Practice trading" testid="sp-settings" right={
      <button type="button" data-testid="sp-toggle" onClick={save} className={`rounded-sm border px-2.5 py-1 text-[13px] font-semibold ${s.enabled ? "border-teal-400/50 bg-teal-500/10 text-teal-300" : "border-amber-400/50 bg-amber-500/10 text-amber-300"}`}>{s.enabled ? "On, click to pause" : "Paused, click to start"}</button>}>
      <p className="text-[13px] text-slate-300">It uses the capital and the leverage at the top of this page from the next Friday. An open trade keeps its size.</p>
      {msg && <p className="mt-1 text-[13px] text-red-300">{msg}</p>}
    </Card>
  );
}

export default function SaturdayPaper({ embedded = false, size = null }) {
  const { data, error, reload } = useFetch("/satpaper", 60000, { topic: null });
  const [d, setD] = useState(null);
  useEffect(() => { if (data) setD(data); }, [data]);
  if (error && !d) return <Empty>Could not load this page: {error}</Empty>;
  if (!d) return <Empty>Loading…</Empty>;
  const s = d.summary, vs = { size: size?.cap ? size : { cap: d.settings.capital, lev: d.settings.leverage } };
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
      {!embedded && <FlyRule lev={vs.size.lev} vol={d.vol} />}
      {embedded ? (
        <div className="flex flex-wrap items-center justify-between gap-2 text-[13px] text-slate-400" data-testid="sp-next">
          <span>Next entry <span className="text-slate-200">{d.next_entry}</span> (in {Math.floor(h / 24) ? `${Math.floor(h / 24)} d ` : ""}{Math.floor(h % 24)} h) · the backtest's own rule on Delta's live prices</span>
          <Btn tone="ghost" onClick={reload}>Refresh</Btn>
        </div>
      ) : (
        <PageHead title={`Saturday Fly: ${FLY_V} · Practice trading`} sub={`Held to Saturday 17:30, no target, no stop, wings 5%, only calm weeks with a fair premium · live on Delta's prices with the backtest's own rule · practice only, no orders are placed · next entry ${d.next_entry} (in ${Math.floor(h / 24) ? `${Math.floor(h / 24)} d ` : ""}${Math.floor(h % 24)} h)`}
          right={<Btn tone="ghost" onClick={reload}>Refresh</Btn>} />
      )}
      {d.vol?.rv30 != null && (
        <Note tone={d.vol.share < 1 ? "amber" : "slate"} data-testid="sp-vol">Next Friday if nothing changes: <b>{d.vol.share < 1 ? "SKIP" : "TRADE"}</b>. BTC's 30-day volatility is {p1(d.vol.rv30)}; above {p1(d.vol.line)} there is no trade. {d.vol.fair != null ? <>The IV of next Saturday's options is {p1(d.vol.iv)}, {Math.round(d.vol.fair * 100)}% of the volatility index; under {Math.round(d.vol.fair_line * 100)}% there is no trade.</> : "The premium is checked when Delta lists the options."}</Note>)}
      {!d.settings.enabled && <Note tone="amber">Practice trading is paused: no new trade opens on Friday until you switch it on.</Note>}
      <div className="grid gap-3 xl:grid-cols-[minmax(0,1fr)_340px]">
        <div className="min-w-0 space-y-3">
          {d.current ? <Current c={d.current} size={vs.size} /> : <Card title="This week"><Empty>No practice trade yet. The first one opens on {d.next_entry}.</Empty></Card>}
          <Card title="Practice journal at your size" sub={`${s.trades} closed · ${s.wins} won · ${s.losses} lost · net ${signedUsd(myNet)} at $${n(vs.size.cap, 0)} × ${n(vs.size.lev, 0)}x · as traded by the bot ${signedUsd(s.net)}${s.market_weeks ? ` (at market prices ${signedUsd(s.market_net)}, ${s.market_weeks} weeks)` : ""}`} pad={false} testid="sp-journal">
            {d.journal.length || live ? (
              <div className="overflow-x-auto scroll-thin"><table className="desk-table">
                <thead><tr><th>Expiry</th><th className="num">BTC at entry</th><th className="num">Put wing · sold · call wing</th><th className="num" title="At your size">Lots</th><th className="num" title="At your size">Credit</th><th>How it ended</th>
                  <th className="num" title="At your size">Gross</th><th className="num" title="At your size">Fees</th><th className="num" title="At your size">Net</th><th className="num" title="At your size">Cumulative</th>
                  <th className="num" title="What the practice bot really did, at its own size">As traded (lots · net)</th><th className="num" title="Same trade at the live best bid / ask, at your size">Net at market</th></tr></thead>
                <tbody>{live && (
                  <tr key="live" className="bg-amber-500/5" data-testid="sp-open-row"><td className="whitespace-nowrap font-mono">{live.expiry} <span className="ml-1 rounded-sm border border-amber-400/40 px-1 py-0.5 text-[12px] text-amber-300">{live.status === "open" ? "OPEN" : "SETTLING"}</span></td><td className="num">{n(live.spot, 0)}</td>
                    <td className="num whitespace-nowrap">{n(live.legs[2].strike, 0)} · {n(live.legs[0].strike, 0)} · {n(live.legs[3].strike, 0)}</td><td className="num">{liveLots || "—"}{live.share < 1 ? <span className="ml-1 text-[12px] text-slate-500">half</span> : null}</td><td className="num">{liveLots ? usd(live.credit_per_btc * liveQ) : usd(live.credit)}</td>
                    <td className="whitespace-nowrap text-[13px] text-amber-200">{live.status === "open" ? `Open · cost to close ${usd(live.cost_now_per_btc, 0)} per BTC${live.checked_ist ? ` (to ${live.checked_ist})` : ""}` : "Waiting for Delta's settlement price"}</td>
                    <td className="num text-slate-500">—</td><td className="num text-slate-500">—</td><td className={`num font-semibold ${tone(livePnl)}`}>{livePnl == null ? "—" : `${signedUsd(livePnl)} now`}</td>
                    <td className="num text-slate-500">—</td><td className="num whitespace-nowrap text-[13px] text-slate-400">{live.lots} · <span className={tone(live.pnl_now)}>{live.pnl_now == null ? "—" : signedUsd(live.pnl_now)}</span></td><td className="num text-slate-500">—</td></tr>)}
                {J.map((j) => (
                  <tr key={j.expiry}><td className="whitespace-nowrap font-mono">{j.expiry}</td><td className="num">{n(j.spot, 0)}</td>
                    <td className="num whitespace-nowrap">{n(j.strikes[2], 0)} · {n(j.strikes[0], 0)} · {n(j.strikes[3], 0)}</td><td className="num">{j.my_lots || "—"}{j.share < 1 ? <span className="ml-1 text-[12px] text-slate-500">half</span> : null}</td><td className="num">{usd(j.my_credit)}</td>
                    <td className="whitespace-nowrap text-[13px] text-slate-400">{j.exit === "Stop" ? `Stop, ${j.exit_ist}` : j.exit === "Settle" ? `Settled at ${n(j.settle, 0)}` : "Closed at 17:04"}</td>
                    <td className={`num ${tone(j.my_gross)}`}>{signedUsd(j.my_gross)}</td><td className="num">{usd(j.my_fees)}</td><td className={`num font-semibold ${tone(j.my_net)}`}>{signedUsd(j.my_net)}</td>
                    <td className={`num ${tone(j.my_cum)}`}>{signedUsd(j.my_cum)}</td>
                    <td className="num whitespace-nowrap text-[13px] text-slate-400">{j.lots} · <span className={tone(j.net)}>{signedUsd(j.net)}</span></td>
                    <td className={`num ${tone(j.my_market)}`}>{j.market_net == null ? <span className="text-slate-500">{j.seen_live ? "—" : "not seen live"}</span> : signedUsd(j.my_market ?? j.market_net)}</td></tr>))}</tbody>
              </table></div>) : <div className="px-4 py-6 text-center text-[13px] text-slate-500">The first practice trade settles on Saturday at 17:30 IST.</div>}
          </Card>
          <SkippedWeeks rows={d.skipped_weeks} size={vs.size} />
        </div>
        <div className="space-y-3">
          <Switch s={d.settings} onSaved={setD} />
          <Card title="Event log" pad={false}>
            <ul className="max-h-[360px] divide-y divide-line overflow-y-auto scroll-thin text-[13px]">
              {d.events.length ? d.events.map((e, i) => (
                <li key={i} className="px-3 py-2"><div className="font-mono text-[12px] text-slate-500">{new Date(e.at).toLocaleString("en-GB", { timeZone: "Asia/Kolkata", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })} IST</div>
                  <div className={e.level === "warn" ? "text-amber-200" : e.level === "good" ? "text-teal-200" : "text-slate-300"}>{e.text}</div></li>)) : <li className="px-3 py-4 text-slate-500">Nothing yet.</li>}
            </ul>
          </Card>
        </div>
      </div>
      {!embedded && <RuleCard items={d.rules.map((t, i) => ({ label: `${i + 1}`, text: t }))} testid="sp-rule" />}
    </div>
  );
}
