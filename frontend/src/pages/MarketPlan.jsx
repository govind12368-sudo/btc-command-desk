import React, { useEffect, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { api, errText } from "@/lib/api";
import { Card, Empty, Note, RuleCard } from "@/components/desk/ui";
import { Input, Btn } from "@/components/desk/forms";
import { n, signedUsd } from "@/lib/fmt";
import { PremiumSign, SignPill, BandsTable } from "@/components/desk/PremiumSign";
import { useViewSize, ViewSizeBar } from "@/components/desk/ViewSize";
import { qtyFor, sizeRows } from "@/lib/sizing";

// Market-Type Plan (owner, 8-9 Dec 2026): one simple order ticket (signal 5 minutes before, final strikes 1 minute before), paper trading,
// the insurance wing. Admin only, paper only:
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


const clock = (sec) => {
  if (sec == null) return "";
  const x = Math.max(0, Math.round(sec));
  if (x >= 3600) return `${Math.floor(x / 3600)} h ${Math.floor((x % 3600) / 60)} min`;
  return `${Math.floor(x / 60)}:${String(x % 60).padStart(2, "0")}`;
};
const lotsFor = (cap, lev, nlegs, price) => (cap > 0 && lev > 0 && price > 0 ? Math.floor((cap * lev) / nlegs / price / 0.001 + 1e-6) : 0);

/** A collapsed section: the details the trader rarely needs. */
function Section({ title, sub, children, testid, open = false }) {
  return (
    <details className="group rounded-lg border border-line bg-panel/60" data-testid={testid} open={open}>
      <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-4 py-2.5 text-[13.5px] font-semibold text-slate-100">
        <span>{title}{sub ? <span className="ml-2 text-[12px] font-normal text-slate-400">{sub}</span> : null}</span>
        <span className="text-slate-500 transition-transform group-open:rotate-180">▾</span>
      </summary>
      <div className="border-t border-line p-3">{children}</div>
    </details>
  );
}

/** The paper bot's own capital and leverage (what it trades). Save applies them from the next entry. The view bar above does not touch these. */
function BotSettings({ s, cap, lev, setCap, setLev, tk, onSaved }) {
  const [msg, setMsg] = useState(null);
  const save = async (patch) => {
    setMsg(null);
    try { onSaved((await api.post("/mtplan/settings", patch)).data); setMsg({ ok: true, text: patch.enabled === undefined ? "Saved. Used from the next entry." : "" }); }
    catch (e) { setMsg({ ok: false, text: errText(e) }); }
  };
  const nl = tk?.nlegs || 1, price = tk?.size_price || tk?.btc;
  const lots = lotsFor(Number(cap), Number(lev), nl, price);
  const changed = Number(cap) !== s.capital || Number(lev) !== s.leverage;
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line bg-panel/60 px-4 py-2.5" data-testid="mp-size">
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-[12.5px] font-semibold text-slate-200">Paper bot</span>
        <label className="flex items-center gap-2 whitespace-nowrap text-[12.5px] text-slate-300">Capital ($)<span className="w-28"><Input data-testid="mp-capital" type="number" min="0" step="any" value={cap} onChange={(e) => setCap(e.target.value)} onWheel={(e) => e.currentTarget.blur()} /></span></label>
        <label className="flex items-center gap-2 whitespace-nowrap text-[12.5px] text-slate-300">Leverage (x)<span className="w-20"><Input data-testid="mp-leverage" type="number" min="0" step="any" value={lev} onChange={(e) => setLev(e.target.value)} onWheel={(e) => e.currentTarget.blur()} /></span></label>
        <Btn data-testid="mp-save" onClick={() => save({ capital: Number(cap), leverage: Number(lev) })}>{changed ? "Save" : "Saved"}</Btn>
        {msg?.text && <span className={`text-[12px] ${msg.ok ? "text-teal-300" : "text-red-300"}`}>{msg.text}</span>}
      </div>
      <div className="text-[12.5px] text-slate-300">
        The bot trades <b className="font-mono text-slate-100">{(lots / 1000).toFixed(3)} BTC</b> per sold leg <span className="text-slate-400">({n(lots, 0)} lots{nl > 1 ? ", half the money on each leg" : ""})</span>
        <button type="button" data-testid="mp-toggle" onClick={() => save({ enabled: !s.enabled })}
          className={`ml-3 rounded-sm border px-2 py-0.5 font-mono text-[11px] ${s.enabled ? "border-teal-400/50 bg-teal-500/10 text-teal-300" : "border-amber-400/50 bg-amber-500/10 text-amber-300"}`}>{s.enabled ? "Paper ON" : "Paper PAUSED · start"}</button>
      </div>
    </div>
  );
}

/** The one card: the next trade, the live signal (5 minutes before, final strikes 1 minute before) or the open trade. */
function Ticket({ tk, cap, lev }) {
  const open = tk?.state === "open", sig = tk?.state === "signal";
  const [left, setLeft] = useState(null);
  useEffect(() => { setLeft(open ? tk?.seconds_to_close : tk?.seconds_left); }, [tk?.seconds_left, tk?.seconds_to_close, open]);
  useEffect(() => { const t = setInterval(() => setLeft((x) => (x == null ? x : x - 1)), 1000); return () => clearInterval(t); }, []);
  if (!tk || tk.state === "none") return <Card><Empty>No entry is scheduled.</Empty></Card>;
  const lots = lotsFor(Number(cap), Number(lev), tk.nlegs || 1, tk.size_price);
  const lines = (tk.lines || []).map((l) => {
    if (!lots) return l;
    const lt = l.side === "BUY" && l.share != null && l.share < 0.999 ? Math.floor(lots * l.share + 1e-6) : lots;
    return { ...l, lots: lt, btc: lt / 1000, amount: (l.side === "SELL" ? 1 : -1) * (l.price || 0) * lt / 1000 };
  });
  const botLots = (tk.lines || [])[0]?.lots;
  const net = lines.reduce((a, l) => a + (l.amount || 0), 0);
  const tone_ = open ? "border-amber-400/70 bg-amber-500/5" : sig ? "border-teal-400/80 bg-teal-500/5" : tk.matches ? "border-line2 bg-panel/60" : "border-line bg-panel/40";
  const title = open ? `Open trade (paper) · entered ${tk.entry_ist} IST` : sig ? (tk.final ? `Final strikes · place the orders at ${tk.entry_ist.split(" ").pop()} IST` : `Signal · trade at ${tk.entry_ist.split(" ").pop()} IST`)
    : tk.matches ? `Next trade · ${tk.entry_ist} IST` : `Next check · ${tk.entry_ist} IST · no trade expected`;
  return (
    <div className={`rounded-lg border-2 px-4 py-3 ${tone_}`} data-testid="mp-ticket">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div className={`text-[15px] font-bold ${open ? "text-amber-300" : sig ? "text-teal-300" : "text-slate-100"}`}>{title}</div>
        <div className="font-mono text-[20px] font-bold text-slate-50">{clock(left)} <span className="text-[11.5px] font-normal text-slate-400">{open ? `to the ${tk.close_ist} buy-back` : "to the entry"}</span></div>
      </div>
      <div className="mt-1 text-[12.5px] text-slate-400">
        {tk.label} · expiry {tk.expiry_label} · BTC now <b className="font-mono text-slate-100">${n(tk.btc, 0)}</b> · market now <b className={MKT[tk.market_now]}>{tk.market_now || "—"}</b> ({pct(tk.chg30)} in 30 days)
      </div>
      {!open && (
        <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[11.5px]">
          {[[`${tk.signal_ist} signal`, sig && !tk.final], [`${tk.final_ist} final strikes`, sig && tk.final], [`${tk.entry_ist.split(" ").pop()} place orders`, false], ["buy back by 16:45", false]].map(([t, on], i) => (
            <React.Fragment key={t}>{i > 0 && <span className="text-slate-600">→</span>}<span className={`rounded-sm border px-1.5 py-0.5 ${on ? "border-teal-400/60 bg-teal-500/15 text-teal-200" : "border-line2 text-slate-400"}`}>{t}</span></React.Fragment>))}
        </div>)}
      {lines.length > 0 && (
        <ul className="mt-3 space-y-1.5 md:hidden" data-testid="mp-lines-mobile">{lines.map((l) => (
          <li key={l.symbol} className={`rounded-md border px-3 py-2 ${l.side === "BUY" ? "border-teal-500/30 bg-teal-500/5" : "border-amber-500/30 bg-amber-500/5"}`}>
            <div className="flex items-baseline justify-between gap-2">
              <span className={`text-[13px] font-bold ${l.side === "BUY" ? "text-teal-300" : "text-amber-300"}`}>{l.side === "BUY" ? "BUY wing" : "SELL"}</span>
              <span className="font-mono text-[15px] font-bold text-slate-50">{usd(l.price, 1)}{open && <span className="ml-1.5 text-[11px] font-normal text-slate-400">now {usd(l.now, 1)}</span>}</span>
            </div>
            <div className="text-[14px] font-semibold text-slate-50">{l.name}</div>
            <div className="flex items-baseline justify-between gap-2 text-[12px] text-slate-400">
              <span>{n(l.lots, 0)} lots ({(l.btc ?? 0).toFixed(3)} BTC){l.side === "BUY" && l.share != null && l.share < 0.999 ? ` · ${n(l.share * 100, 0)}% of the lots` : ""}</span>
              <span className={`font-mono ${l.amount >= 0 ? "text-teal-300" : "text-slate-300"}`}>{signedUsd(l.amount)}</span>
            </div>
          </li>))}</ul>)}
      {lines.length ? (
        <div className="mt-3 hidden overflow-x-auto scroll-thin md:block"><table className="desk-table">
          <thead><tr><th>Action</th><th>Option</th><th className="num">{open ? "Sold / bought at" : "Price"}</th>{open && <th className="num">Price now</th>}<th className="num">Lots</th><th className="num">Amount</th></tr></thead>
          <tbody>{lines.map((l) => (
            <tr key={l.symbol} className={l.side === "BUY" ? "bg-teal-500/5" : ""}>
              <td className={`whitespace-nowrap text-[14px] font-bold ${l.side === "BUY" ? "text-teal-300" : "text-amber-300"}`}>{l.side === "BUY" ? "BUY wing" : "SELL"}</td>
              <td className="whitespace-nowrap text-[14px] font-semibold text-slate-50">{l.name}{l.side === "BUY" && l.share != null && l.share < 0.999 ? <span className="ml-1.5 text-[11.5px] font-normal text-slate-400">{n(l.share * 100, 0)}% of the lots</span> : null}</td>
              <td className="num text-[14px] font-semibold">{usd(l.price, 1)}</td>{open && <td className="num">{usd(l.now, 1)}</td>}
              <td className="num">{n(l.lots, 0)} <span className="text-[11px] text-slate-500">({(l.btc ?? 0).toFixed(3)} BTC)</span></td>
              <td className={`num ${l.amount >= 0 ? "text-teal-300" : "text-slate-300"}`}>{signedUsd(l.amount)}</td></tr>))}</tbody>
        </table></div>) : <p className="mt-3 text-[12.5px] text-slate-400">Delta has not listed the options for this expiry yet.</p>}
      <div className="mt-1.5 text-[11.5px] text-slate-500">
        {open ? <>At your size: credit about <b className="text-slate-300">{usd(net, 0)}</b> · <b className={tone(tk.pnl_now_btc != null ? tk.pnl_now_btc : tk.pnl_now)}>P&L now {signedUsd(tk.pnl_now_btc != null && lots ? tk.pnl_now_btc * lots / 1000 : tk.pnl_now)}</b>
            <span className="ml-2 text-slate-600">· paper bot: {n(botLots, 0)} lots, credit {usd(tk.credit_usd)}, P&L now {signedUsd(tk.pnl_now)}</span></>
          : <>Sell at the bid, buy at the ask · 1 lot = 0.001 BTC · net credit about <b className="text-slate-300">{usd(net, 0)}</b>{botLots != null && botLots !== lots ? <span className="ml-2 text-slate-600">· paper bot will trade {n(botLots, 0)} lots</span> : null}</>}
      </div>
      <div className="mt-3 grid gap-2 md:grid-cols-3">
        {[["Target", tk.target_text, "text-teal-300"], ["Exit", tk.exit_text, "text-amber-300"], ["Stop", tk.stop_text, "text-red-300"]].map(([k, t, c]) => (
          <div key={k} className="rounded-md border border-line bg-panel2/50 px-3 py-2"><div className={`text-[11px] font-semibold ${c}`}>{k}</div><div className="text-[12.5px] leading-snug text-slate-200">{t}</div></div>))}
      </div>
      <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[12px] text-slate-400">
        <span>{tk.sign ? <SignPill s={tk.sign} /> : null} <span className="ml-1">premium sign: a warning only</span></span>
        {tk.note && <span className={tk.final ? "text-teal-200" : ""}>{tk.note}</span>}
      </div>
    </div>
  );
}

const SIZE_RULE = "Lots per sold leg = capital × leverage ÷ sold legs ÷ BTC price at entry, rounded down to 0.001 BTC (a strangle splits the money over its two legs). Fixed: the same capital every trade. Compounded: the balance after the previous trade.";
const mtQty = (r, cap, lev) => qtyFor(cap, lev, r.nlegs || 1, r.spot);

/** The replayed backtest (the bot's own code on Delta's history), sized at the viewer's capital and leverage. */
function BacktestAtSize({ bt, size, fallback }) {
  const [year, setYear] = useState("all");
  const [showAll, setShowAll] = useState(false);
  if (!bt) {
    if (!fallback) return <Empty>The replayed backtest is not on this server yet.</Empty>;
    const b = fallback;
    return (
      <Card title="Backtest reference (research card)" testid="mp-backtest">
        <div className="space-y-1 text-[12.5px] text-slate-300">
          <div>{b.period}: {b.trades} trades ({n(b.per_month, 1)} a month), {n(b.win * 100, 1)}% wins.</div>
          <div>{usd(b.capital, 0)} at {b.leverage}x, {b.stop}: net {usd(b.net_fixed, 0)} fixed ({usd(b.avg_month, 0)} a month), {usd(b.net_comp, 0)} compounded.</div>
        </div>
      </Card>);
  }
  const R = sizeRows(bt.trades, (r, c) => mtQty(r, c, size.lev), size.cap);
  const years = R.years.map((y) => y.year);
  const rows = R.rows.filter((r) => year === "all" || r.day.startsWith(year));
  const shown = showAll ? rows : rows.slice(-60);
  return (
    <div className="space-y-3">
      <Card title="Backtest at your size" sub={`${bt.from} to ${bt.to} · the bot's own code replayed on Delta's history · per-BTC figures sized at $${n(size.cap, 0)} × ${n(size.lev, 0)}x`} testid="mp-backtest">
        <div className="grid grid-cols-2 gap-2 md:grid-cols-4 2xl:grid-cols-8">
          <Tile label="Trades" value={n(R.trades, 0)} sub={`${n(R.trades / Math.max(R.months, 1), 1)} a month · ${n(bt.no_trade, 0)} slots with no trade (market did not match)`} />
          <Tile label="Win rate" value={`${n(R.win_rate * 100, 1)}%`} sub={`${R.wins} won · ${R.losses} lost`} cls="text-teal-300" />
          <Tile label="Net, fixed size" value={signedUsd(R.net, 0)} sub={`gross ${usd(R.gross, 0)} · costs ${usd(R.costs, 0)}`} cls={tone(R.net)} />
          <Tile label="Net, compounded" value={signedUsd(R.net_c, 0)} sub={`end balance ${usd(R.end_c, 0)}`} cls={tone(R.net_c)} />
          <Tile label="Per month (fixed)" value={signedUsd(R.per_month, 0)} sub={`${n((R.per_month / Math.max(size.cap, 1)) * 100, 1)}% of the capital`} cls={tone(R.per_month)} />
          <Tile label="Worst trade" value={signedUsd(R.worst, 0)} sub={`${n((R.worst / Math.max(size.cap, 1)) * 100, 1)}% of the capital · best ${signedUsd(R.best, 0)}`} cls="text-red-300" />
          <Tile label="Max drawdown, fixed" value={usd(R.max_dd, 0)} sub={`${n(R.max_dd_pct * 100, 1)}% of peak · ${n(R.max_dd_pct_cap * 100, 1)}% of capital`} cls="text-red-300" />
          <Tile label="Max drawdown, compounded" value={usd(R.max_dd_c, 0)} sub={`${n(R.max_dd_pct_c * 100, 1)}% of the peak balance`} cls="text-red-300" />
        </div>
        <div className="mt-3 grid gap-3 md:grid-cols-2">
          <div className="overflow-x-auto scroll-thin"><table className="desk-table">
            <thead><tr><th>Year</th><th className="num">Trades</th><th className="num">Win rate</th><th className="num">Net fixed</th><th className="num">Return</th><th className="num">Net compounded</th></tr></thead>
            <tbody>{R.years.map((y) => (<tr key={y.year}><td className="font-semibold">{y.year}</td><td className="num">{y.trades}</td><td className="num">{n((y.wins / Math.max(y.trades, 1)) * 100, 1)}%</td>
              <td className={`num ${tone(y.net)}`}>{signedUsd(y.net, 0)}</td><td className="num">{n((y.net / Math.max(size.cap, 1)) * 100, 0)}%</td><td className={`num ${tone(y.netC)}`}>{signedUsd(y.netC, 0)}</td></tr>))}</tbody>
          </table></div>
          <div className="overflow-x-auto scroll-thin"><table className="desk-table">
            <thead><tr><th>Market</th><th className="num">Trades</th><th className="num">Win rate</th><th className="num">Net fixed</th><th className="num">Worst trade</th></tr></thead>
            <tbody>{R.markets.map((m) => (<tr key={m.market}><td className={`font-semibold ${MKT[m.market] || ""}`}>{m.market}</td><td className="num">{m.trades}</td><td className="num">{n((m.wins / Math.max(m.trades, 1)) * 100, 1)}%</td>
              <td className={`num ${tone(m.net)}`}>{signedUsd(m.net, 0)}</td><td className="num text-red-300">{signedUsd(m.worst, 0)}</td></tr>))}</tbody>
          </table></div>
        </div>
        {bt.skipped?.length > 0 && <p className="mt-2 text-[11.5px] text-slate-500">{bt.skipped.length} slot(s) skipped in the replay (no listed strike or no price): {bt.skipped.slice(0, 6).map((x) => `${x.day} ${x.slot}`).join(", ")}{bt.skipped.length > 6 ? ", …" : ""}.</p>}
      </Card>
      <Card title="Backtest journal at your size" sub={`${rows.length} trades${year === "all" ? "" : ` in ${year}`}`} pad={false} testid="mp-bt-journal"
        right={<div className="flex items-center gap-1">{["all", ...years].map((y) => (<button key={y} type="button" onClick={() => setYear(y)} className={`rounded-sm border px-1.5 py-0.5 font-mono text-[10.5px] ${year === y ? "border-amber-400/60 bg-amber-500/15 text-amber-200" : "border-line2 text-slate-400"}`}>{y}</button>))}</div>}>
        <div className="overflow-x-auto scroll-thin"><table className="desk-table">
          <thead><tr><th>Expiry</th><th>Slot</th><th>Market</th><th className="num">BTC at entry</th><th className="num">Strike(s)</th><th className="num">Size / leg</th><th>Premium</th><th className="num">Credit / BTC</th><th>Wing</th><th>How it ended</th>
            <th className="num">Gross</th><th className="num">Costs</th><th className="num">Net</th><th className="num">Balance (fixed)</th><th className="num">Net compounded</th></tr></thead>
          <tbody>{shown.map((r) => (
            <tr key={`${r.day}-${r.slot}`}><td className="whitespace-nowrap font-mono">{r.day}</td><td className="whitespace-nowrap">{SLOT[r.slot]}</td><td className={MKT[r.market]}>{r.market} {pct(r.chg30)}</td>
              <td className="num">{n(r.spot, 0)}</td><td className="num whitespace-nowrap">{r.strikes.map((k) => n(k, 0)).join(" / ")}</td><td className="num">{r.qty.toFixed(3)}</td>
              <td className="whitespace-nowrap">{r.sign?.ok ? <span className={`rounded-sm border px-1 py-0.5 font-mono text-[10.5px] ${r.sign.color === "red" ? "border-red-400/40 text-red-300" : "border-teal-400/40 text-teal-300"}`}>{r.sign.band} · IV {n(r.sign.iv * 100, 0)}%</span> : "—"}</td>
              <td className="num">{usd(r.credit, 1)}</td>
              <td className="whitespace-nowrap text-[12px] text-slate-300">{r.wings.length ? r.wings.map((w) => `${n(w.strike, 0)} ${w.type === "P" ? "put" : "call"}${w.share < 0.999 ? ` (${n(w.share * 100, 0)}%)` : ""}`).join(" + ") : <span className="text-slate-500">none</span>}</td>
              <td className="whitespace-nowrap text-[12px] text-slate-400">{r.exit}, {r.exit_ist?.slice(11)}</td>
              <td className={`num ${tone(r.gross)}`}>{signedUsd(r.gross)}</td><td className="num">{usd(r.costs)}</td><td className={`num font-semibold ${tone(r.net)}`}>{signedUsd(r.net)}</td>
              <td className="num">{usd(r.balance, 0)}</td><td className={`num ${tone(r.net_c)}`}>{signedUsd(r.net_c)}</td></tr>))}</tbody>
        </table></div>
        {rows.length > shown.length && <div className="px-3 py-2 text-center"><Btn tone="ghost" onClick={() => setShowAll(true)}>Show all {rows.length} trades</Btn></div>}
      </Card>
    </div>
  );
}

function TodayCard({ d }) {
  const rows = [...(d.today || []).map((t) => ({ k: t.id, at: t.entry_ist, what: SLOT[t.slot],
    txt: t.status === "closed" ? `closed · ${t.exit} · net ${signedUsd(t.net)}` : t.status === "open" ? "open now" : t.status === "no trade" ? `no trade (${t.market || "—"} market)` : t.status === "skipped" ? "skipped" : "waiting",
    cls: t.status === "closed" ? tone(t.net) : t.status === "open" ? "text-amber-300" : "text-slate-400" })),
  ...(d.next || []).filter((x) => !(d.today || []).some((t) => t.expiry === x.expiry && t.slot === x.slot)).slice(0, 3).map((x) => ({ k: `${x.expiry}-${x.slot}`, at: x.entry_ist, what: SLOT[x.slot],
    txt: d.market_now?.market === x.needs ? `signal ${x.signal_ist || x.check_ist} · final strikes ${x.check_ist}` : `trades only in ${x.needs} (now ${d.market_now?.market || "—"})`, cls: d.market_now?.market === x.needs ? "text-teal-300" : "text-slate-500" }))];
  return (
    <Card title="Today and next" testid="mp-today">
      <ul className="space-y-1 text-[12.5px]">{rows.length ? rows.map((r) => (
        <li key={r.k} className="flex items-baseline justify-between gap-3"><span className="whitespace-nowrap text-slate-200">{r.at} · {r.what}</span><span className={`text-right ${r.cls}`}>{r.txt}</span></li>)) : <li className="text-slate-500">Nothing scheduled.</li>}</ul>
    </Card>
  );
}

export default function MarketPlan() {
  const { data, error, reload } = useFetch("/mtplan", 30000, { topic: null });
  const [d, setD] = useState(null);
  const [cap, setCap] = useState(""), [lev, setLev] = useState("");
  const { data: bt } = useFetch("/mtplan/backtest", 0, { topic: null });
  useEffect(() => { if (data) setD(data); }, [data]);
  useEffect(() => { if (d?.settings) { setCap(String(d.settings.capital)); setLev(String(d.settings.leverage)); } }, [d?.settings?.capital, d?.settings?.leverage]); // eslint-disable-line react-hooks/exhaustive-deps
  const vs = useViewSize("mtplan", d?.settings ? { cap: d.settings.capital, lev: d.settings.leverage } : null);
  const tk = d?.ticket;
  const fast = !!tk && (tk.state === "signal" || (tk.state === "next" && tk.matches && tk.seconds_left < 900));
  useEffect(() => { if (!fast) return undefined; const t = setInterval(() => { if (document.visibilityState === "visible") reload(); }, 10000); return () => clearInterval(t); }, [fast]); // eslint-disable-line react-hooks/exhaustive-deps
  if (error && !d) return <Empty>Could not load this page: {error}</Empty>;
  if (!d) return <Empty>Loading…</Empty>;
  const s = d.summary, m = d.market_now, b = d.backtest;
  const trades = [...(d.open || []), ...(d.today || []).filter((t) => t.legs && !(d.open || []).some((o) => o.id === t.id))];
  // the paper journal at the viewer's size (per-BTC figures x lots at that size); 'as traded' keeps what the bot really did
  const P = sizeRows([...d.journal].reverse().map((j) => ({ ...j, day: j.expiry })), (r, c) => mtQty(r, c, vs.size.lev), vs.size.cap);
  const atSize = new Map(P.rows.map((r) => [r.id, r]));
  // the open trade(s) at the view size: lots from the entry price, P&L now from the per-BTC figure (marks, entry fees paid)
  const openRows = (d.open || []).map((o) => { const q = mtQty({ nlegs: o.nlegs, spot: o.spot }, vs.size.cap, vs.size.lev); return { ...o, my_qty: q, my_pnl: o.pnl_now_btc != null ? o.pnl_now_btc * q : null, my_credit: o.credit_per_btc != null ? o.credit_per_btc * q : null }; });
  const openPnl = openRows.reduce((a, o) => a + (o.my_pnl || 0), 0);
  const asTraded = { gross: d.journal.reduce((a, j) => a + (j.gross || 0), 0), costs: d.journal.reduce((a, j) => a + (j.costs || 0), 0) };
  return (
    <div className="space-y-3" data-testid="market-plan">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div><h1 className="text-[20px] font-bold text-slate-50">Market-Type Plan</h1><div className="text-[12px] text-slate-400">paper trading · signals · the insurance wing · no real orders are placed</div></div>
        <div className="flex items-center gap-2">
          <span className={`rounded-md border border-line2 px-2.5 py-1 text-[12.5px] ${MKT[m?.market] || "text-slate-300"}`} data-testid="mp-market">Market now: <b>{m?.market || "—"}</b> · BTC {pct(m?.chg30)} in 30 days · ${n(m?.btc, 0)}</span>
          <Btn tone="ghost" onClick={reload}>Refresh</Btn>
        </div>
      </div>
      {!d.settings.enabled && <Note tone="amber">Paper trading is paused: no new trade or signal until you start it.</Note>}
      <ViewSizeBar vs={vs} rule={SIZE_RULE} bot={{ cap: d.settings.capital, lev: d.settings.leverage }} testid="mp-view" />
      <Ticket tk={tk} cap={vs.cap} lev={vs.lev} />
      <div className="grid gap-3 md:grid-cols-2">
        <TodayCard d={d} />
      </div>
      <Card title="Paper trading at your size" testid="mp-results" sub={`$${n(vs.size.cap, 0)} × ${n(vs.size.lev, 0)}x · paper trades on Delta's live marks, the insurance wing bought with every trade · as traded by the bot: ${signedUsd(s.net)} on ${s.trades} closed (gross ${usd(asTraded.gross)}, costs ${usd(asTraded.costs)}${s.worst != null ? `, worst ${signedUsd(s.worst)}` : ""})`}>
        <div className="grid grid-cols-2 gap-2 md:grid-cols-4 2xl:grid-cols-8">
          <Tile label="Trades (closed)" value={n(P.trades, 0)} sub={`${P.wins} won · ${P.losses} lost`} />
          <Tile label="Win ratio" value={P.trades ? `${n(P.win_rate * 100, 0)}%` : "—"} sub="net after costs > 0" cls="text-teal-300" />
          <Tile label="Gross P&L" value={signedUsd(P.gross)} sub="before fees, GST and wings" cls={tone(P.gross)} />
          <Tile label="Costs" value={signedUsd(-P.costs)} sub="Delta fees + 18% GST + the wings" cls="text-slate-300" />
          <Tile label="Net P&L" value={signedUsd(P.net)} sub={P.trades ? `${signedUsd(P.net / P.trades)} a trade · ${n((P.net / Math.max(vs.size.cap, 1)) * 100, 1)}% of the capital` : ""} cls={tone(P.net)} />
          <Tile label="Best · worst trade" value={P.trades ? `${signedUsd(P.best, 0)} · ${signedUsd(P.worst, 0)}` : "—"} sub="closed trades" cls={tone(P.worst)} />
          <Tile label="Max drawdown" value={P.trades ? usd(P.max_dd) : "—"} sub={P.trades ? `${n(P.max_dd_pct * 100, 1)}% of the peak balance` : ""} cls="text-red-300" />
          <Tile label="Open now" value={openRows.length ? signedUsd(openPnl) : "none"} sub={openRows.length ? `${openRows.length} open · P&L at the marks` : "no open trade"} cls={openRows.length ? tone(openPnl) : "text-slate-400"} />
        </div>
      </Card>
      <Section title="How to trade it, step by step" sub="what to do and what not to do" testid="mp-playbook">
        <div className="overflow-x-auto scroll-thin"><table className="desk-table">
          <thead><tr><th>When</th><th>Do</th><th>Do not</th></tr></thead>
          <tbody>{(d.playbook || []).map((p) => (
            <tr key={p.when}><td className="whitespace-nowrap align-top font-semibold text-slate-100">{p.when}</td><td className="align-top text-[12.5px] text-teal-100">{p.do}</td><td className="align-top text-[12.5px] text-red-200">{p.dont}</td></tr>))}</tbody>
        </table></div>
      </Section>
      {trades.length > 0 && <Section title="Trade details" sub="every leg, paper fills and market prices" testid="mp-details"><div className="space-y-3">{trades.map((t) => <Trade key={t.id} t={t} />)}</div></Section>}
      <Section title="Journal" sub={`${s.trades} closed · net ${signedUsd(s.net)}`} testid="mp-journal-sec">
          <Card title="Paper journal at your size" sub={`${openRows.length ? `${openRows.length} open · ` : ""}${P.trades} closed · net ${signedUsd(P.net)} at $${n(vs.size.cap, 0)} × ${n(vs.size.lev, 0)}x · as traded ${signedUsd(s.net)}`} pad={false} testid="mp-journal">
            {d.journal.length || openRows.length ? (
              <div className="overflow-x-auto scroll-thin"><table className="desk-table">
                <thead><tr><th>Expiry</th><th>Status</th><th>Slot</th><th>Market</th><th className="num">BTC at entry</th><th className="num">Strike(s)</th><th className="num" title="At your size">Size / leg</th><th>Premium at entry</th><th className="num" title="Per 1 BTC per leg, after slippage">Credit / BTC</th><th>Insurance wing</th>
                  <th>How it ended</th><th className="num" title="At your size">Gross</th><th className="num" title="At your size">Costs</th><th className="num" title="At your size">Net</th><th className="num" title="At your size, cumulative">Cumulative</th>
                  <th className="num" title="What the paper bot really did, at its own size">As traded (lots · net)</th><th className="num" title="Same trade at the live best bid / ask, at your size">Net at market</th></tr></thead>
                <tbody>{openRows.map((o) => (
                  <tr key={o.id} className="bg-amber-500/[0.06]" data-testid="mp-journal-open"><td className="whitespace-nowrap font-mono">{o.expiry}</td><td><span className="rounded-sm border border-amber-400/50 px-1.5 py-0.5 font-mono text-[10.5px] text-amber-300">OPEN</span></td><td className="whitespace-nowrap">{SLOT[o.slot]}</td><td className={MKT[o.market]}>{o.market} {pct(o.chg30)}</td>
                    <td className="num">{n(o.spot, 0)}</td><td className="num whitespace-nowrap">{(o.legs || []).map((l) => n(l.strike, 0)).join(" / ")}</td><td className="num">{o.my_qty.toFixed(3)}</td><td><SignPill s={o.sign} /></td><td className="num">{usd(o.credit_per_btc, 1)}</td>
                    <td className="whitespace-nowrap text-[12px] text-slate-300">{(o.wings || []).length ? o.wings.map((w) => `${n(w.strike, 0)} ${w.type === "P" ? "put" : "call"}${w.share < 0.999 ? ` (${n(w.share * 100, 0)}%)` : ""}`).join(" + ") : <span className="text-slate-500">none</span>}</td>
                    <td className="whitespace-nowrap text-[12px] text-amber-200">open · entered {o.entry_ist}{o.checked_ist ? ` · marks ${o.checked_ist}` : ""} · target {usd(o.take_at_per_btc, 1)} / BTC (now {usd(o.cost_now_per_btc, 1)})</td>
                    <td className="num text-slate-500">—</td><td className="num text-slate-500">—</td><td className={`num font-semibold ${tone(o.my_pnl)}`}>{o.my_pnl == null ? "—" : signedUsd(o.my_pnl)}<span className="ml-1 text-[10px] font-normal text-slate-500">now</span></td>
                    <td className={`num ${tone(P.net + (o.my_pnl || 0))}`}>{signedUsd(P.net + (o.my_pnl || 0))}</td>
                    <td className="num whitespace-nowrap text-[12px] text-slate-400">{n((o.qty || 0) * 1000, 0)} · <span className={tone(o.pnl_now)}>{signedUsd(o.pnl_now)}</span></td><td className="num text-slate-500">—</td></tr>))}
                {d.journal.map((j) => { const r = atSize.get(j.id) || {}; return (
                  <tr key={j.id}><td className="whitespace-nowrap font-mono">{j.expiry}</td><td><span className="rounded-sm border border-line2 px-1.5 py-0.5 font-mono text-[10.5px] text-slate-300">CLOSED</span></td><td className="whitespace-nowrap">{SLOT[j.slot]}</td><td className={MKT[j.market]}>{j.market} {pct(j.chg30)}</td>
                    <td className="num">{n(j.spot, 0)}</td><td className="num whitespace-nowrap">{j.strikes.map((k) => n(k, 0)).join(" / ")}</td><td className="num">{r.qty?.toFixed(3)}</td><td><SignPill s={j.sign} /></td><td className="num">{usd(j.credit_per_btc, 1)}</td>
                    <td className="whitespace-nowrap text-[12px] text-slate-300">{(j.wings || []).length ? j.wings.map((w) => `${n(w.strike, 0)} ${w.type === "P" ? "put" : "call"}${w.share < 0.999 ? ` (${n(w.share * 100, 0)}%)` : ""}`).join(" + ") + (j.wing_cost_btc != null ? ` · $${n(j.wing_cost_btc, 1)} → $${n(j.wing_value_btc, 1)} per BTC` : "") : <span className="text-slate-500">none</span>}</td>
                    <td className="whitespace-nowrap text-[12px] text-slate-400">{j.exit}, {j.exit_ist}</td><td className={`num ${tone(r.gross)}`}>{signedUsd(r.gross)}</td><td className="num">{usd(r.costs)}</td>
                    <td className={`num font-semibold ${tone(r.net)}`}>{signedUsd(r.net)}</td><td className={`num ${tone(r.balance - vs.size.cap)}`}>{signedUsd(r.balance != null ? r.balance - vs.size.cap : null)}</td>
                    <td className="num whitespace-nowrap text-[12px] text-slate-400">{n((j.qty || 0) * 1000, 0)} · <span className={tone(j.net)}>{signedUsd(j.net)}</span></td>
                    <td className={`num ${tone(j.market_net_btc)}`}>{j.market_net_btc == null ? <span className="text-slate-500">{j.seen_live ? "—" : "not seen live"}</span> : signedUsd(j.market_net_btc * (r.qty || 0))}</td></tr>); })}</tbody>
              </table></div>) : <div className="px-4 py-6 text-center text-[12.5px] text-slate-500">No closed paper trade yet. The first check is the down-market check at 23:29 IST on 8 Dec.</div>}
          </Card>
      </Section>
      {d.bands && (
        <Section title="Premium sign: the bands" sub="green / red by implied volatility" testid="mp-bands">
          <BandsTable t={d.bands} />
          <p className="px-1 py-2 text-[11.5px] text-slate-500">Red: up {d.bands.red_when.Up} · range {d.bands.red_when.Range} · down {d.bands.red_when.Down}. {d.bands.size}.</p>
        </Section>)}
      <Section title="Backtest at your size" sub={bt ? `${bt.trades.length} trades, ${bt.from} to ${bt.to}` : "loading"} testid="mp-bt-sec" open>
        <BacktestAtSize bt={bt} size={vs.size} fallback={b} />
      </Section>
      <Section title="Rules" testid="mp-rules">
        <div className="space-y-3">
          <RuleCard items={d.rules.map((t, i) => ({ label: `${i + 1}`, text: t }))} testid="mp-rule" />
          <Card title="Research card (16 Nov – 7 Dec 2026 study, $16,000 × 10x)" testid="mp-backtest-ref">
            <div className="space-y-1 text-[12.5px] text-slate-400">
              <div>{b.period}: {b.trades} trades ({n(b.per_month, 1)} a month), {n(b.win * 100, 1)}% wins; net {usd(b.net_fixed, 0)} fixed, {usd(b.net_comp, 0)} compounded; max drawdown {n(b.max_dd_fixed * 100, 1)}% / {n(b.max_dd_comp * 100, 1)}%; worst trade {usd(b.worst, 0)}.</div>
              <div>The "Backtest at your size" section above is the same plan replayed with the bot's own code and is the figure to use; this card is the earlier research study kept for reference.</div>
            </div>
          </Card>
        </div>
      </Section>
      <Section title="Paper bot settings" sub={`${d.settings.enabled ? "ON" : "PAUSED"} · $${n(d.settings.capital, 0)} × ${n(d.settings.leverage, 0)}x`} testid="mp-bot">
        <BotSettings s={d.settings} cap={cap} lev={lev} setCap={setCap} setLev={setLev} tk={tk} onSaved={setD} />
        <p className="mt-2 text-[11.5px] text-slate-500">These are the bot's own numbers: what it records in the journal as "as traded". Changing them applies from the next entry. The "Your size" bar at the top only changes how the figures are shown.</p>
      </Section>
      <Section title="Event log" testid="mp-events">
          <Card title="Event log" pad={false}>
            <ul className="max-h-[420px] divide-y divide-line overflow-y-auto scroll-thin text-[12px]">
              {d.events.length ? d.events.map((e, i) => (
                <li key={i} className="px-3 py-2"><div className="font-mono text-[10.5px] text-slate-500">{new Date(e.at).toLocaleString("en-GB", { timeZone: "Asia/Kolkata", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })} IST</div>
                  <div className={e.level === "warn" ? "text-amber-200" : e.level === "good" ? "text-teal-200" : "text-slate-300"}>{e.text}</div></li>)) : <li className="px-3 py-4 text-slate-500">Nothing yet.</li>}
            </ul>
          </Card>
      </Section>
    </div>
  );
}
