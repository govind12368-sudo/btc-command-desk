import React, { useEffect, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { api, errText } from "@/lib/api";
import { Card, Empty, Note, RuleCard } from "@/components/desk/ui";
import { Input, Btn } from "@/components/desk/forms";
import { n, signedUsd } from "@/lib/fmt";
import { PremiumSign, SignPill, BandsTable } from "@/components/desk/PremiumSign";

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

/** Capital and leverage for the paper bot and the ticket's lots. Typing updates the lots at once; Save applies them from the next entry. */
function SizeBar({ s, cap, lev, setCap, setLev, tk, onSaved }) {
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
        <label className="flex items-center gap-2 whitespace-nowrap text-[12.5px] text-slate-300">Capital ($)<span className="w-28"><Input data-testid="mp-capital" type="number" min="0" step="any" value={cap} onChange={(e) => setCap(e.target.value)} onWheel={(e) => e.currentTarget.blur()} /></span></label>
        <label className="flex items-center gap-2 whitespace-nowrap text-[12.5px] text-slate-300">Leverage (x)<span className="w-20"><Input data-testid="mp-leverage" type="number" min="0" step="any" value={lev} onChange={(e) => setLev(e.target.value)} onWheel={(e) => e.currentTarget.blur()} /></span></label>
        <Btn data-testid="mp-save" onClick={() => save({ capital: Number(cap), leverage: Number(lev) })}>{changed ? "Save" : "Saved"}</Btn>
        {msg?.text && <span className={`text-[12px] ${msg.ok ? "text-teal-300" : "text-red-300"}`}>{msg.text}</span>}
      </div>
      <div className="text-[13px] text-slate-200">
        Size: <b className="font-mono text-amber-300">{(lots / 1000).toFixed(3)} BTC</b> per sold leg <span className="text-slate-400">({n(lots, 0)} lots{nl > 1 ? ", half the money on each leg" : ""})</span>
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
  const lots = open ? null : lotsFor(Number(cap), Number(lev), tk.nlegs || 1, tk.size_price);
  const lines = (tk.lines || []).map((l) => {
    if (open || !lots) return l;
    const lt = l.side === "BUY" && l.share != null && l.share < 0.999 ? Math.floor(lots * l.share + 1e-6) : lots;
    return { ...l, lots: lt, btc: lt / 1000, amount: (l.side === "SELL" ? 1 : -1) * (l.price || 0) * lt / 1000 };
  });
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
        {open ? <>Credit {usd(tk.credit_usd)}{tk.wing_cost_usd ? ` · wings ${usd(tk.wing_cost_usd)}` : ""} · <b className={tone(tk.pnl_now)}>P&L now {signedUsd(tk.pnl_now)}</b></>
          : <>Sell at the bid, buy at the ask · 1 lot = 0.001 BTC · net credit about <b className="text-slate-300">{usd(net, 0)}</b></>}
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
  useEffect(() => { if (data) setD(data); }, [data]);
  useEffect(() => { if (d?.settings) { setCap(String(d.settings.capital)); setLev(String(d.settings.leverage)); } }, [d?.settings?.capital, d?.settings?.leverage]); // eslint-disable-line react-hooks/exhaustive-deps
  const tk = d?.ticket;
  const fast = !!tk && (tk.state === "signal" || (tk.state === "next" && tk.matches && tk.seconds_left < 900));
  useEffect(() => { if (!fast) return undefined; const t = setInterval(() => { if (document.visibilityState === "visible") reload(); }, 10000); return () => clearInterval(t); }, [fast]); // eslint-disable-line react-hooks/exhaustive-deps
  if (error && !d) return <Empty>Could not load this page: {error}</Empty>;
  if (!d) return <Empty>Loading…</Empty>;
  const s = d.summary, m = d.market_now, b = d.backtest;
  const trades = [...(d.open || []), ...(d.today || []).filter((t) => t.legs && !(d.open || []).some((o) => o.id === t.id))];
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
      <SizeBar s={d.settings} cap={cap} lev={lev} setCap={setCap} setLev={setLev} tk={tk} onSaved={setD} />
      <Ticket tk={tk} cap={cap} lev={lev} />
      <div className="grid gap-3 md:grid-cols-2">
        <TodayCard d={d} />
        <Card title="Paper results" testid="mp-results">
          <div className={`font-mono text-[22px] font-bold ${tone(s.net)}`}>{signedUsd(s.net)}</div>
          <div className="text-[12px] text-slate-400">{s.trades} closed · {s.wins} won · {s.losses} lost{s.worst != null ? ` · worst ${signedUsd(s.worst)}` : ""} · backtest ${n(b.avg_month, 0)} a month at ${n(b.capital, 0)} × {b.leverage}x</div>
        </Card>
      </div>
      <Section title="How to trade it, step by step" sub="what to do and what not to do" testid="mp-playbook">
        <div className="overflow-x-auto scroll-thin"><table className="desk-table">
          <thead><tr><th>When</th><th>Do</th><th>Do not</th></tr></thead>
          <tbody>{(d.playbook || []).map((p) => (
            <tr key={p.when}><td className="whitespace-nowrap align-top font-semibold text-slate-100">{p.when}</td><td className="align-top text-[12.5px] text-teal-100">{p.do}</td><td className="align-top text-[12.5px] text-red-200">{p.dont}</td></tr>))}</tbody>
        </table></div>
      </Section>
      {trades.length > 0 && <Section title="Trade details" sub="every leg, paper fills and market prices" testid="mp-details"><div className="space-y-3">{trades.map((t) => <Trade key={t.id} t={t} />)}</div></Section>}
      <Section title="Journal" sub={`${s.trades} closed · net ${signedUsd(s.net)}`} testid="mp-journal-sec">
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
      </Section>
      {d.bands && (
        <Section title="Premium sign: the bands" sub="green / red by implied volatility" testid="mp-bands">
          <BandsTable t={d.bands} />
          <p className="px-1 py-2 text-[11.5px] text-slate-500">Red: up {d.bands.red_when.Up} · range {d.bands.red_when.Range} · down {d.bands.red_when.Down}. {d.bands.size}.</p>
        </Section>)}
      <Section title="Rules and backtest" testid="mp-rules">
        <div className="space-y-3">
          <Card title="Backtest reference" testid="mp-backtest">
            <div className="space-y-1 text-[12.5px] text-slate-300">
              <div>{b.period}: {b.trades} trades ({n(b.per_month, 1)} a month), {n(b.win * 100, 1)}% wins.</div>
              <div>{usd(b.capital, 0)} at {b.leverage}x, {b.stop}: net {usd(b.net_fixed, 0)} fixed ({usd(b.avg_month, 0)} a month), {usd(b.net_comp, 0)} compounded (end balance {usd(b.capital + b.net_comp, 0)}).</div>
              <div>Max drawdown {n(b.max_dd_fixed * 100, 1)}% fixed, {n(b.max_dd_comp * 100, 1)}% compounded; worst trade {usd(b.worst, 0)}; losing months {b.losing_months}.</div>
              <div>Years: {Object.entries(b.years).map(([y, v]) => `${y} ${usd(v, 0)}`).join(" · ")}.</div>
              {b.without_wing && <div className="text-slate-400">Without the wing: net {usd(b.without_wing.net_fixed, 0)} fixed, {usd(b.without_wing.net_comp, 0)} compounded, worst trade {usd(b.without_wing.worst, 0)}, drawdown {n(b.without_wing.max_dd_fixed * 100, 1)}% / {n(b.without_wing.max_dd_comp * 100, 1)}%.</div>}
            </div>
          </Card>
          <RuleCard items={d.rules.map((t, i) => ({ label: `${i + 1}`, text: t }))} testid="mp-rule" />
        </div>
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
