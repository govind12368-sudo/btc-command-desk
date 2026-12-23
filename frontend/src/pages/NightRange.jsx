import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useFetch } from "@/hooks/useFetch";
import { api, errText } from "@/lib/api";
import { Card, Empty, Note, RuleCard } from "@/components/desk/ui";
import { Input, Btn } from "@/components/desk/forms";
import { n, signedUsd } from "@/lib/fmt";
import { SignPill, BandsTable } from "@/components/desk/PremiumSign";
import { LineChart, VIZ } from "@/components/desk/charts";
import { useViewSize, ViewSizeBar } from "@/components/desk/ViewSize";
import { qtyFor, sizeRows } from "@/lib/sizing";

// Times come as "2024-03-04 10:30" (backtest) or "Thu 17 Dec 23:30" (paper bot): show the day and time, or the time alone.
// (Cutting a fixed number of characters dropped a digit from the paper times, e.g. "7 Dec" for 17 Dec.)
const whenIst = (s) => (!s ? "" : /^\d{4}-/.test(s) ? s.slice(5) : s.replace(/^[A-Za-z]{3} /, ""));
const timeIst = (s) => (!s ? "" : s.split(" ").pop());

// Night Strangle on Range nights (owner, 18 Dec 2026), the Market Plan page with its own data: one simple order ticket (signal 5 minutes before, final strikes 1 minute before), paper trading,
// the insurance wing. Admin only, paper only:
// the server holds no keys and places no orders (backend/nightrange.py: the Plan's rule code, Range nights only).
const usd = (v, d = 2) => (v == null ? "—" : `${v < 0 ? "−" : ""}$${n(Math.abs(v), d)}`);
const pct = (v, d = 1) => (v == null ? "—" : `${v > 0 ? "+" : v < 0 ? "−" : ""}${n(Math.abs(v) * 100, d)}%`);
const tone = (v) => (v > 0 ? "text-teal-300" : v < 0 ? "text-red-300" : "text-slate-200");
const MKT = { Up: "text-teal-300", Range: "text-amber-300", Down: "text-red-300" };
const SLOT = { down: "Down · strangle 4%", up: "Up · put 2% below", range: "Range · put 1% below" };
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

const clock = (sec) => {
  if (sec == null) return "";
  const x = Math.max(0, Math.round(sec));
  if (x >= 3600) return `${Math.floor(x / 3600)} h ${Math.floor((x % 3600) / 60)} min`;
  return `${Math.floor(x / 60)}:${String(x % 60).padStart(2, "0")}`;
};
const lotsFor = (cap, lev, nlegs, price) => (cap > 0 && lev > 0 && price > 0 ? Math.floor((cap * lev) / nlegs / price / 0.001 + 1e-6) : 0);

/** A collapsed section: the details the trader rarely needs. */
function BotSettings({ s, cap, lev, setCap, setLev, tk, onSaved, retired }) {
  const [msg, setMsg] = useState(null);
  const save = async (patch) => {
    setMsg(null);
    try { onSaved((await api.post("/nightrange/settings", patch)).data); setMsg({ ok: true, text: patch.enabled === undefined ? "Saved. Used from the next entry." : "" }); }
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
        {retired ? <span className="ml-3 rounded-sm border border-line2 px-2 py-0.5 font-mono text-[11px] text-slate-400" data-testid="mp-stopped">Stopped 23 Dec 2026</span>
          : <button type="button" data-testid="mp-toggle" onClick={() => save({ enabled: !s.enabled })}
            className={`ml-3 rounded-sm border px-2 py-0.5 font-mono text-[11px] ${s.enabled ? "border-teal-400/50 bg-teal-500/10 text-teal-300" : "border-amber-400/50 bg-amber-500/10 text-amber-300"}`}>{s.enabled ? "Paper ON" : "Paper PAUSED · start"}</button>}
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

// ---------------------------------------------------------------- the page (owner, 15 Dec 2026): the ticket, then three tabs like Option Picks
const STATUS_TONE = { OPEN: "text-sky-300", CLOSED: "text-slate-200" };
const legLine = (l, open) => `SELL ${n(l.strike, 0)} ${l.type === "P" ? "put" : "call"} @ ${usd(l.fill, 1)}${open ? (l.mark_now != null ? ` → now ${usd(l.mark_now, 1)}` : "") : l.exit != null ? ` → ${usd(l.exit, 1)}` : ""}`;
const wingLine = (w, open) => `BUY wing ${n(w.strike, 0)} ${w.type === "P" ? "put" : "call"}${w.share != null && w.share < 0.999 ? ` (${n(w.share * 100, 0)}% of lots)` : ""}${w.paid != null ? ` @ ${usd(w.paid, 1)}` : ""}${open ? (w.mark_now != null ? ` → now ${usd(w.mark_now, 1)}` : "") : w.mark_exit != null ? ` → ${usd(w.mark_exit, 1)}` : ""}`;

/** The totals strip: the same shape on the paper tab and the backtest tab. */
function Strip({ R, cap, extra, testid }) {
  return (
    <div className="grid grid-cols-2 gap-2 md:grid-cols-4 2xl:grid-cols-8" data-testid={testid}>
      <Tile label="Trades (closed)" value={n(R.trades, 0)} sub={`${R.wins} won · ${R.losses} lost`} />
      <Tile label="Win ratio" value={R.trades ? `${n(R.win_rate * 100, 0)}%` : "—"} sub="net after costs > 0" cls="text-teal-300" />
      <Tile label="Gross P&L" value={signedUsd(R.gross)} sub="before fees, GST and wings" cls={tone(R.gross)} />
      <Tile label="Costs" value={signedUsd(-R.costs)} sub="Delta fees + 18% GST + the wings" cls="text-slate-300" />
      <Tile label="Net P&L" value={signedUsd(R.net)} sub={R.trades ? `${signedUsd(R.net / R.trades)} a trade · ${n((R.net / Math.max(cap, 1)) * 100, 1)}% of the capital` : ""} cls={tone(R.net)} />
      <Tile label="Best · worst trade" value={R.trades ? `${signedUsd(R.best, 0)} · ${signedUsd(R.worst, 0)}` : "—"} sub="closed trades" cls={tone(R.worst)} />
      <Tile label="Max drawdown" value={R.trades ? usd(R.max_dd, 0) : "—"} sub={R.trades ? `${n(R.max_dd_pct * 100, 1)}% of the peak balance` : ""} cls="text-red-300" />
      {extra}
    </div>
  );
}

function NoteCell({ exit, exit_ist, sign }) {
  return (
    <div className="flex items-center gap-1.5 whitespace-nowrap text-[11.5px] text-slate-400">
      {exit ? <span>{exit}{exit_ist ? ` · ${timeIst(exit_ist)}` : ""}</span> : null}
      {sign?.ok ? <SignPill s={sign} /> : null}
    </div>
  );
}

/** Tab A: paper trading at the viewer's size, the Option Picks table shape (expiry, status, entry, size, legs, gross, costs, net, balance). */
function PaperTab({ d, P, openRows, openPnl, cap, lev, botSize }) {
  const atSize = new Map(P.rows.map((r) => [r.id, r]));
  const closed = [...d.journal];   // newest first (the server's order)
  return (
    <div className="space-y-3">
      <Strip R={P} cap={cap} testid="mp-results" extra={<Tile label="Open now" value={openRows.length ? signedUsd(openPnl) : "none"} sub={openRows.length ? `${openRows.length} open · P&L at the marks` : "no open trade"} cls={openRows.length ? tone(openPnl) : "text-slate-400"} />} />
      <TodayCard d={d} />
      <Card title="Paper trades" sub={`Newest first · $${n(cap, 0)} × ${n(lev, 0)}x per sold leg · Delta's live marks, the insurance wing bought with every trade · no orders are sent${botSize ? ` · the bot itself trades $${n(botSize.cap, 0)} × ${n(botSize.lev, 0)}x` : ""}`} pad={false} testid="mp-journal">
        {closed.length || openRows.length ? (
          <div className="overflow-x-auto scroll-thin"><table className="desk-table">
            <thead><tr><th>Expiry</th><th>Status</th><th>Slot</th><th>Entry (IST)</th><th className="num">BTC</th><th className="num">Qty per leg</th><th>Legs: sell @ fill → exit</th>
              <th className="num">Gross</th><th className="num">Costs</th><th className="num">Net</th><th className="num">Balance</th><th>Note</th></tr></thead>
            <tbody>
              {openRows.map((o) => (
                <tr key={o.id} className="bg-sky-500/[0.05]" data-testid="mp-journal-open">
                  <td className="whitespace-nowrap font-mono">{o.expiry}</td><td className={STATUS_TONE.OPEN}>OPEN</td>
                  <td className="whitespace-nowrap">{SLOT[o.slot]} <span className={`text-[11px] ${MKT[o.market]}`}>{o.market}</span></td>
                  <td className="whitespace-nowrap font-mono">{whenIst(o.entry_ist)}</td><td className="num">{n(o.spot, 0)}</td><td className="num">{o.my_qty.toFixed(3)}</td>
                  <td className="min-w-[230px] text-[11.5px]">{(o.legs || []).map((l) => <div key={l.symbol || l.strike}>{legLine(l, true)}</div>)}{(o.wings || []).map((w) => <div key={w.symbol || w.strike} className="text-teal-200">{wingLine(w, true)}</div>)}</td>
                  <td className="num text-slate-500">—</td><td className="num text-slate-500">—</td>
                  <td className={`num font-semibold ${tone(o.my_pnl)}`}>{o.my_pnl == null ? "open" : signedUsd(o.my_pnl)}<span className="ml-1 text-[10px] font-normal text-slate-500">now</span></td>
                  <td className="num">{usd(cap + P.net + (o.my_pnl || 0), 0)}</td>
                  <td><div className="whitespace-nowrap text-[11.5px] text-sky-200">{o.take_at_per_btc != null ? `target ${usd(o.take_at_per_btc, 1)}/BTC · now ${usd(o.cost_now_per_btc, 1)}` : "buy back 16:45"}</div>{o.sign?.ok ? <SignPill s={o.sign} /> : null}</td>
                </tr>))}
              {closed.map((j) => { const r = atSize.get(j.id) || {}; return (
                <tr key={j.id}>
                  <td className="whitespace-nowrap font-mono">{j.expiry}</td><td className={STATUS_TONE.CLOSED}>CLOSED</td>
                  <td className="whitespace-nowrap">{SLOT[j.slot]} <span className={`text-[11px] ${MKT[j.market]}`}>{j.market}</span></td>
                  <td className="whitespace-nowrap font-mono">{whenIst(j.entry_ist)}</td><td className="num">{n(j.spot, 0)}</td><td className="num">{r.qty?.toFixed(3)}</td>
                  <td className="min-w-[230px] text-[11.5px]">{(j.legs || []).length ? j.legs.map((l, i) => <div key={i}>{legLine(l, false)}</div>) : <div>{j.strikes.map((k) => n(k, 0)).join(" / ")}</div>}
                    {(j.wings || []).map((w, i) => <div key={i} className="text-teal-200">{wingLine(w, false)}</div>)}</td>
                  <td className={`num ${tone(r.gross)}`}>{signedUsd(r.gross)}</td><td className="num">{signedUsd(-(r.costs || 0))}</td>
                  <td className={`num font-semibold ${tone(r.net)}`}>{signedUsd(r.net)}</td><td className="num">{r.balance != null ? usd(r.balance, 0) : "—"}</td>
                  <td><NoteCell exit={j.exit} exit_ist={j.exit_ist} sign={j.sign} /></td>
                </tr>); })}
            </tbody>
          </table></div>) : <div className="px-4 py-6 text-center text-[12.5px] text-slate-500">No paper trade yet.</div>}
      </Card>
    </div>
  );
}

/** Tab B: the replayed backtest (the bot's own code on Delta's history) at the viewer's size. */
function BacktestTab({ bt, size }) {
  const [year, setYear] = useState("all");
  const [showAll, setShowAll] = useState(false);
  if (!bt) return <Empty>The replayed backtest is not on this server yet.</Empty>;
  const R = sizeRows(bt.trades, (r, c) => mtQty(r, c, size.lev), size.cap);
  const years = R.years.map((y) => y.year);
  const rows = R.rows.filter((r) => year === "all" || r.day.startsWith(year)).reverse();   // newest first
  const shown = showAll ? rows : rows.slice(0, 60);
  const months = Math.max(R.months, 1);
  return (
    <div className="space-y-3">
      <Strip R={R} cap={size.cap} testid="mp-backtest" extra={<Tile label="Net, compounded" value={signedUsd(R.net_c, 0)} sub={`end balance ${usd(R.end_c, 0)} · drawdown ${n(R.max_dd_pct_c * 100, 1)}%`} cls={tone(R.net_c)} />} />
      <div className="text-[12px] text-slate-400">{bt.from} to {bt.to} · {n(R.trades / months, 1)} trades a month · {signedUsd(R.per_month, 0)} a month at fixed size ({n((R.per_month / Math.max(size.cap, 1)) * 100, 1)}% of the capital) · {n(bt.no_trade, 0)} nights with no trade because the market was Up or Down.</div>
      <Card title="Account balance" sub={`From $${n(size.cap, 0)} · fixed size (same lots every trade) and compounded (lots from the running balance)`} testid="mp-bt-chart">
        <LineChart series={[{ name: "Fixed $", color: VIZ.s1, points: R.rows.map((r) => ({ t: r.day, v: Math.round(r.balance) })) }, { name: "Compounded $", color: VIZ.s2, points: R.rows.map((r) => ({ t: r.day, v: Math.round(r.balance_c) })) }]} xFmt={(v) => v} yFmt={(v) => n(v, 0)} unit=" $" height={160} />
      </Card>
      <div className="grid gap-3 md:grid-cols-2">
        <Card title="Yearly" sub="Net after costs, fixed size" pad={false}>
          <div className="overflow-x-auto scroll-thin"><table className="desk-table">
            <thead><tr><th>Year</th><th className="num">Trades</th><th className="num">Win %</th><th className="num">Net</th><th className="num">Return on capital</th><th className="num">Net compounded</th></tr></thead>
            <tbody>{R.years.map((y) => (<tr key={y.year}><td className="font-semibold">{y.year}</td><td className="num">{y.trades}</td><td className="num">{n((y.wins / Math.max(y.trades, 1)) * 100, 1)}%</td>
              <td className={`num ${tone(y.net)}`}>{signedUsd(y.net, 0)}</td><td className="num">{n((y.net / Math.max(size.cap, 1)) * 100, 0)}%</td><td className={`num ${tone(y.netC)}`}>{signedUsd(y.netC, 0)}</td></tr>))}</tbody>
          </table></div>
        </Card>
        <Card title="By market type" sub="This strategy trades only Range nights" pad={false}>
          <div className="overflow-x-auto scroll-thin"><table className="desk-table">
            <thead><tr><th>Market</th><th className="num">Trades</th><th className="num">Win %</th><th className="num">Net</th><th className="num">Worst trade</th></tr></thead>
            <tbody>{R.markets.map((m) => (<tr key={m.market}><td className={`font-semibold ${MKT[m.market] || ""}`}>{m.market}</td><td className="num">{m.trades}</td><td className="num">{n((m.wins / Math.max(m.trades, 1)) * 100, 1)}%</td>
              <td className={`num ${tone(m.net)}`}>{signedUsd(m.net, 0)}</td><td className="num text-red-300">{signedUsd(m.worst, 0)}</td></tr>))}</tbody>
          </table></div>
        </Card>
      </div>
      <Card title="Backtest trades" sub={`Newest first · ${rows.length} trades${year === "all" ? "" : ` in ${year}`} · Range nights only · backtest, not live trades`} pad={false} testid="mp-bt-journal"
        right={<div className="flex items-center gap-1">{["all", ...years].map((y) => (<button key={y} type="button" onClick={() => { setYear(y); setShowAll(false); }} className={`rounded-sm border px-1.5 py-0.5 font-mono text-[10.5px] ${year === y ? "border-amber-400/60 bg-amber-500/15 text-amber-200" : "border-line2 text-slate-400"}`}>{y}</button>))}</div>}>
        <div className="overflow-x-auto scroll-thin"><table className="desk-table">
          <thead><tr><th>Expiry</th><th>Slot</th><th>Entry (IST)</th><th className="num">BTC</th><th className="num">Qty per leg</th><th>Legs: sell @ mark → exit</th><th className="num">Gross</th><th className="num">Costs</th><th className="num">Net</th><th className="num">Balance</th><th>Note</th></tr></thead>
          <tbody>{shown.map((r) => (
            <tr key={`${r.day}-${r.slot}`}><td className="whitespace-nowrap font-mono">{r.day}</td><td className="whitespace-nowrap">{SLOT[r.slot]} <span className={`text-[11px] ${MKT[r.market]}`}>{r.market}</span></td>
              <td className="whitespace-nowrap font-mono">{whenIst(r.entry_ist)}</td><td className="num">{n(r.spot, 0)}</td><td className="num">{r.qty.toFixed(3)}</td>
              <td className="min-w-[230px] whitespace-nowrap text-[11.5px]">{r.strikes.map((k, i) => <div key={i}>SELL {n(k, 0)} {r.slot === "down" && i === 1 ? "call" : "put"} @ {usd(r.marks[i], 1)}{r.exits?.[i] != null ? ` → ${usd(r.exits[i], 1)}` : ""}</div>)}
                {r.wings.map((w, i) => <div key={i} className="text-teal-200">BUY wing {n(w.strike, 0)} {w.type === "P" ? "put" : "call"}{w.share < 0.999 ? ` (${n(w.share * 100, 0)}% of lots)` : ""} @ {usd(w.mark, 1)}{w.exit != null ? ` → ${usd(w.exit, 1)}` : ""}</div>)}</td>
              <td className={`num ${tone(r.gross)}`}>{signedUsd(r.gross)}</td><td className="num">{signedUsd(-r.costs)}</td><td className={`num font-semibold ${tone(r.net)}`}>{signedUsd(r.net)}</td>
              <td className="num">{usd(r.balance, 0)}</td><td><NoteCell exit={r.exit} exit_ist={r.exit_ist} sign={r.sign} /></td></tr>))}</tbody>
        </table></div>
        {rows.length > shown.length && <div className="px-3 py-2 text-center"><Btn tone="ghost" onClick={() => setShowAll(true)}>Show all {rows.length} trades</Btn></div>}
      </Card>
    </div>
  );
}

/** Tab C: the paper bot's own settings (management), the rules, the playbook, the premium-sign bands and the event log. */
function BotTab({ d, cap, lev, setCap, setLev, tk, onSaved }) {
  return (
    <div className="space-y-3">
      <BotSettings s={d.settings} cap={cap} lev={lev} setCap={setCap} setLev={setLev} tk={tk} onSaved={onSaved} retired={d.retired} />
      <p className="text-[11.5px] text-slate-500">These are the bot's own numbers: what it trades on paper. Changing them applies from the next entry. The "Your size" bar at the top only changes how the figures are shown.</p>
      <RuleCard items={d.rules.map((t, i) => ({ label: `${i + 1}`, text: t }))} testid="mp-rule" />
      <Card title="How to trade it, step by step" sub="what to do and what not to do" pad={false} testid="mp-playbook">
        <div className="overflow-x-auto scroll-thin"><table className="desk-table">
          <thead><tr><th>When</th><th>Do</th><th>Do not</th></tr></thead>
          <tbody>{(d.playbook || []).map((p) => (
            <tr key={p.when}><td className="whitespace-nowrap align-top font-semibold text-slate-100">{p.when}</td><td className="align-top text-[12.5px] text-teal-100">{p.do}</td><td className="align-top text-[12.5px] text-red-200">{p.dont}</td></tr>))}</tbody>
        </table></div>
      </Card>
      {d.bands && (
        <Card title="Premium sign: the bands" sub="information only · in this strategy's backtest no band lost, so the sign is never red" testid="mp-bands">
          <BandsTable t={d.bands} />
          <p className="px-1 py-2 text-[11.5px] text-slate-500">Red: up {d.bands.red_when.Up} · range {d.bands.red_when.Range} · down {d.bands.red_when.Down}. {d.bands.size}.</p>
        </Card>)}
      <Card title="Event log" pad={false} testid="mp-events">
        <ul className="max-h-[360px] divide-y divide-line overflow-y-auto scroll-thin text-[12px]">
          {d.events.length ? d.events.map((e, i) => (
            <li key={i} className="px-3 py-2"><div className="font-mono text-[10.5px] text-slate-500">{new Date(e.at).toLocaleString("en-GB", { timeZone: "Asia/Kolkata", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })} IST</div>
              <div className={e.level === "warn" ? "text-amber-200" : e.level === "good" ? "text-teal-200" : "text-slate-300"}>{e.text}</div></li>)) : <li className="px-3 py-4 text-slate-500">Nothing yet.</li>}
        </ul>
      </Card>
    </div>
  );
}

export default function MarketPlan() {
  const { data, error, reload } = useFetch("/nightrange", 30000, { topic: null });
  const [d, setD] = useState(null);
  const [cap, setCap] = useState(""), [lev, setLev] = useState("");
  const [tab, setTab] = useState("A");
  const { data: bt } = useFetch("/nightrange/backtest", 0, { topic: null });
  useEffect(() => { if (data) setD(data); }, [data]);
  useEffect(() => { if (d?.settings) { setCap(String(d.settings.capital)); setLev(String(d.settings.leverage)); } }, [d?.settings?.capital, d?.settings?.leverage]); // eslint-disable-line react-hooks/exhaustive-deps
  const vs = useViewSize("nightrange", d?.settings ? { cap: d.settings.capital, lev: d.settings.leverage } : null);
  const tk = d?.ticket;
  const fast = !!tk && (tk.state === "signal" || (tk.state === "next" && tk.matches && tk.seconds_left < 900));
  useEffect(() => { if (!fast) return undefined; const t = setInterval(() => { if (document.visibilityState === "visible") reload(); }, 10000); return () => clearInterval(t); }, [fast]); // eslint-disable-line react-hooks/exhaustive-deps
  if (error && !d) return <Empty>Could not load this page: {error}</Empty>;
  if (!d) return <Empty>Loading…</Empty>;
  const s = d.summary, m = d.market_now;
  // the paper journal at the viewer's size (per-BTC figures x lots at that size)
  const P = sizeRows([...d.journal].reverse().map((j) => ({ ...j, day: j.expiry })), (r, c) => mtQty(r, c, vs.size.lev), vs.size.cap);
  // the open trade(s) at the view size: lots from the entry price, P&L now from the per-BTC figure (marks, entry fees paid)
  const openRows = (d.open || []).map((o) => { const q = mtQty({ nlegs: o.nlegs, spot: o.spot }, vs.size.cap, vs.size.lev); return { ...o, my_qty: q, my_pnl: o.pnl_now_btc != null ? o.pnl_now_btc * q : null }; });
  const openPnl = openRows.reduce((a, o) => a + (o.my_pnl || 0), 0);
  const btn = (on) => `rounded px-3 py-1.5 text-xs font-semibold ${on ? "bg-amber-500 text-slate-950" : "border border-line text-slate-300 hover:text-white"}`;
  const sameSize = Number(d.settings.capital) === vs.size.cap && Number(d.settings.leverage) === vs.size.lev;
  return (
    <div className="space-y-3" data-testid="night-range">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div><h1 className="text-[20px] font-bold text-slate-50">Night Strangle on Range nights</h1><div className="text-[12px] text-slate-400">paper trading · the 23:30 strangle 4% away, only when BTC is within ±5% of 30 days ago · the insurance wing · no real orders are placed</div></div>
        <div className="flex items-center gap-2">
          <span className={`rounded-md border border-line2 px-2.5 py-1 text-[12.5px] ${MKT[m?.market] || "text-slate-300"}`} data-testid="mp-market">Market now: <b>{m?.market || "—"}</b> · BTC {pct(m?.chg30)} in 30 days · ${n(m?.btc, 0)}</span>
          <Btn tone="ghost" onClick={reload}>Refresh</Btn>
        </div>
      </div>
      {d.retired ? <Note tone="amber">Taken off the site on 23 Dec 2026: Night Strangle is no longer on the menu and its paper bot is stopped. It opens no new paper trade and sends no email or alert; this page is kept as a record of its paper trades and backtest. The One Trade Plan sells this strangle now. <Link to="/solo-plan" className="text-amber-300 underline hover:text-amber-200">Open the One Trade Plan</Link></Note>
        : !d.settings.enabled && <Note tone="amber">Paper trading is paused: no new trade or signal until you start it (tab C).</Note>}
      <ViewSizeBar vs={vs} rule={SIZE_RULE} bot={{ cap: d.settings.capital, lev: d.settings.leverage }} testid="mp-view" />
      {!d.retired && <Ticket tk={tk} cap={vs.cap} lev={vs.lev} />}
      <div className="flex flex-wrap gap-2" data-testid="mp-tabs">
        <button className={btn(tab === "A")} onClick={() => setTab("A")} data-testid="mp-tab-A">A · Paper trading{s.trades ? ` · ${s.trades} closed` : ""}</button>
        <button className={btn(tab === "B")} onClick={() => setTab("B")} data-testid="mp-tab-B">B · Backtest 2024 → today</button>
        <button className={btn(tab === "C")} onClick={() => setTab("C")} data-testid="mp-tab-C">C · Bot & rules{d.retired ? " · STOPPED" : d.settings.enabled ? "" : " · PAUSED"}</button>
      </div>
      {tab === "A" && <PaperTab d={d} P={P} openRows={openRows} openPnl={openPnl} cap={vs.size.cap} lev={vs.size.lev} botSize={sameSize ? null : { cap: d.settings.capital, lev: d.settings.leverage }} />}
      {tab === "B" && <BacktestTab bt={bt} size={vs.size} />}
      {tab === "C" && <BotTab d={d} cap={cap} lev={lev} setCap={setCap} setLev={setLev} tk={tk} onSaved={setD} />}
    </div>
  );
}
