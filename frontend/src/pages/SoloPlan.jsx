import React, { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useFetch } from "@/hooks/useFetch";
import { api, errText } from "@/lib/api";
import { Card, Empty, Note, RuleCard } from "@/components/desk/ui";
import { Input, Btn } from "@/components/desk/forms";
import { n, signedUsd } from "@/lib/fmt";
import { LineChart, VIZ } from "@/components/desk/charts";
import { Growth, MonthMap, Ruler } from "@/components/desk/PageViz";
import TradeNow from "@/components/desk/TradeNow";
import { qtyFor, sizeRows } from "@/lib/sizing";
import { SoloDecision } from "@/components/desk/SoloDecision";
import { ONE } from "@/lib/names";

// One Trade Plan (owner, 23 Dec 2026; first named Solo Plan): one trade at a time, chosen by the clock and the market type. A strangle by night (Night Strangle on a
// Range night, Down Strangle on a Down night), a Day Put by day (Up at 09:30, Range at 12:30), never two at once.
// Admin only, paper only: the server holds no keys and places no orders (backend/solo.py).
const usd = (v, d = 2) => (v == null ? "—" : `${v < 0 ? "−" : ""}$${n(Math.abs(v), d)}`);
const pct = (v, d = 1) => (v == null ? "—" : `${v > 0 ? "+" : v < 0 ? "−" : ""}${n(Math.abs(v) * 100, d)}%`);
const tone = (v) => (v > 0 ? "text-teal-300" : v < 0 ? "text-red-300" : "text-slate-200");
const MKT = { Up: "text-teal-300", Range: "text-amber-300", Down: "text-red-300" };
const KIND = { night: "Night Strangle", down: "Down Strangle", day_up: "Day Put: Up", day_range: "Day Put: Range" };
const KINDS = ["night", "down", "day_up", "day_range"];
const LEV_OF = { night: "night", down: "down", day_up: "day", day_range: "day" };
const whenIst = (s) => (!s ? "" : /^\d{4}-/.test(s) ? s.slice(5) : s.replace(/^[A-Za-z]{3} /, ""));
const timeIst = (s) => (!s ? "" : s.split(" ").pop());
const ExitCell = ({ exit, at }) => (<td className="whitespace-nowrap text-[11.5px] leading-tight text-slate-300">{exit}{at && exit && !exit.includes(timeIst(at)) ? <div className="font-mono text-[10.5px] text-slate-500">{timeIst(at)}</div> : null}</td>);
const clock = (sec) => {
  if (sec == null) return "";
  const x = Math.max(0, Math.round(sec));
  if (x >= 3600) return `${Math.floor(x / 3600)} h ${Math.floor((x % 3600) / 60)} min`;
  return `${Math.floor(x / 60)}:${String(x % 60).padStart(2, "0")}`;
};
const lotsFor = (cap, lev, nlegs, price) => (cap > 0 && lev > 0 && price > 0 ? Math.floor((cap * lev) / nlegs / price / 0.001 + 1e-6) : 0);

function Tile({ label, value, sub, cls = "text-slate-50", testid }) {
  return (
    <div className="min-w-0 rounded-lg border border-line bg-panel2/60 px-3 py-2" data-testid={testid}>
      <div className="truncate text-[11px] text-slate-400">{label}</div>
      <div className={`truncate font-mono text-[17px] font-bold leading-snug ${cls}`}>{value}</div>
      <div className="truncate text-[10.5px] text-slate-500">{sub || " "}</div>
    </div>
  );
}

// ---------------------------------------------------------------- "your size": one capital, a leverage for each kind of trade (kept in this browser)
const SIZE_KEY = "viewsize:solo";
function useSoloSize(defaults) {
  const [v, setV] = useState(null);
  useEffect(() => {
    if (!defaults) return;
    let saved = null;
    try { saved = JSON.parse(localStorage.getItem(SIZE_KEY) || "null"); } catch { saved = null; }
    setV({ cap: String(saved?.cap ?? defaults.cap), day: String(saved?.day ?? defaults.day), night: String(saved?.night ?? defaults.night), down: String(saved?.down ?? defaults.down) });
  }, [defaults?.cap, defaults?.day, defaults?.night, defaults?.down]); // eslint-disable-line react-hooks/exhaustive-deps
  const set = (k, x) => setV((s) => { const nx = { ...s, [k]: x }; try { localStorage.setItem(SIZE_KEY, JSON.stringify({ cap: Number(nx.cap), day: Number(nx.day), night: Number(nx.night), down: Number(nx.down) })); } catch { /* storage may be unavailable */ } return nx; });
  const reset = () => { try { localStorage.removeItem(SIZE_KEY); } catch { /* ignore */ } if (defaults) setV({ cap: String(defaults.cap), day: String(defaults.day), night: String(defaults.night), down: String(defaults.down) }); };
  const size = { cap: Number(v?.cap) || 0, day: Number(v?.day) || 0, night: Number(v?.night) || 0, down: Number(v?.down) || 0 };
  return { v, set, reset, size };
}
const levOf = (kind, size) => size[LEV_OF[kind]] || 0;

function SizeBar({ vs, bot, stress }) {
  if (!vs.v) return null;
  const hit = (k, m) => (stress?.[k]?.[m] ?? null) == null ? null : stress[k][m] * levOf(k, vs.size);
  const day = stress ? Math.max(hit("day_up", "0.1") || 0, hit("day_range", "0.1") || 0) : null;
  const box = (k, label, w = "w-20") => (
    <label className="flex items-center gap-2 whitespace-nowrap text-[12.5px] text-slate-300">{label}
      <span className={w}><Input data-testid={`solo-size-${k}`} type="number" min="0" step="any" value={vs.v[k]} onChange={(e) => vs.set(k, e.target.value)} onWheel={(e) => e.currentTarget.blur()} /></span></label>);
  return (
    <div className="rounded-lg border border-amber-400/40 bg-amber-500/[0.04] px-4 py-2.5" data-testid="solo-size">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-[13px] font-semibold text-amber-200">Your size for every figure on this page</span>
          {box("cap", "Capital ($)", "w-28")}{box("day", "Day Put (x)")}{box("night", "Night Strangle (x)")}{box("down", "Down Strangle (x)")}
          <Btn tone="ghost" onClick={vs.reset} data-testid="solo-size-reset">Reset</Btn>
        </div>
        <div className="text-[11.5px] text-slate-400">Paper bot trades at <b className="text-slate-200">${n(bot.cap, 0)} · {n(bot.day, 0)}x / {n(bot.night, 0)}x / {n(bot.down, 0)}x</b>; this bar does not change it.</div>
      </div>
      <div className="mt-1 text-[11.5px] text-slate-500">Lots per sold leg = capital × that trade's leverage ÷ sold legs ÷ BTC price at entry, rounded down to 0.001 BTC. Only one trade is open at a time, so each trade can use the whole capital at its own leverage. Compounded: the balance after the previous trade.</div>
      {stress && <div className="mt-1 text-[11.5px] text-slate-400" data-testid="solo-size-crash">Crash test at these sizes (average of the backtest's trades): BTC 10% lower in the day costs a Day Put about <b className="text-red-300">{n(day * 100, 0)}%</b> of the capital; BTC 10% away overnight costs a Night Strangle about <b className="text-red-300">{n(hit("night", "0.1") * 100, 0)}%</b> and a Down Strangle about <b className="text-red-300">{n(hit("down", "0.1") * 100, 0)}%</b>. More in tab B.</div>}
    </div>
  );
}

// ---------------------------------------------------------------- the four trades, in plain words (a table; cards on a phone)
// A table needs about 1,050px: on a narrower screen (a phone, a tablet, a side pane) the same four rules are cards, so nothing scrolls sideways.
function TradesTable({ trades, size, next, openKind }) {
  const chip = "ml-1.5 rounded-sm border px-1 py-px text-[10.5px] font-semibold";
  const mark = (t) => (openKind === t.kind ? <span className={`${chip} border-amber-400/60 bg-amber-500/10 text-amber-200`}>open now</span>
    : next?.kind === t.kind ? <span className={`${chip} ${next.sure ? "border-teal-400/60 bg-teal-500/10 text-teal-200" : "border-amber-400/50 bg-amber-500/5 text-amber-200"}`}>{next.sure ? "expected next" : "next, if the seat is free"}</span> : null);
  const row = (t) => (openKind === t.kind ? "bg-amber-500/[0.05]" : next?.kind === t.kind ? "bg-teal-500/[0.05]" : "");
  const goal = (t) => (t.take ? <><b className="font-mono text-teal-300">{Math.round(t.take * 100)}%</b> <span className="text-slate-400">of the premium</span></> : <span className="text-slate-400">none</span>);
  const sizeTxt = (t) => <b className="font-mono text-slate-100">{n(levOf(t.kind, size), 0)}x</b>;
  return (
    <Card title="The four trades" sub="what each one sells, its wing and its exit · full text in tab C" pad={false} testid="solo-trades">
      <div className="hidden overflow-x-auto scroll-thin xl:block"><table className="desk-table">
        <thead><tr><th>Trade</th><th>When</th><th>Sell</th><th>Wing (bought at the same time)</th><th>Target</th><th>Exit</th><th className="num">Size</th><th className="num">Backtest</th></tr></thead>
        <tbody>{trades.map((t) => (
          <tr key={t.kind} className={row(t)} data-testid={`solo-trade-${t.kind}`}>
            <td className="whitespace-nowrap align-top text-[13px] font-semibold text-slate-50">{t.name}{mark(t)}</td>
            <td className="whitespace-nowrap align-top"><span className="font-mono text-slate-100">{t.time}</span> <span className={MKT[t.market]}>{t.market}</span></td>
            <td className="min-w-[210px] align-top text-[12.5px] text-slate-200">{t.short.sell}{t.nlegs > 1 ? <span className="text-slate-400"> (half the money on each)</span> : null}</td>
            <td className="min-w-[190px] align-top text-[12.5px] text-slate-200">{t.short.wing}</td><td className="whitespace-nowrap align-top text-[12.5px]">{goal(t)}</td><td className="min-w-[190px] align-top text-[12.5px] text-slate-200">{t.short.exit}</td>
            <td className="num whitespace-nowrap align-top text-[12px]">{sizeTxt(t)}</td>
            <td className="num whitespace-nowrap align-top text-[12px] text-slate-300">{n(t.bt.trades, 0)} trades · {n(t.bt.win * 100, 1)}% won</td>
          </tr>))}</tbody>
      </table></div>
      <div className="grid md:grid-cols-2 xl:hidden">{trades.map((t) => (
        <div key={t.kind} className={`border-b border-line px-3 py-2 md:odd:border-r ${row(t)}`}>
          <div className="flex flex-wrap items-baseline justify-between gap-x-2"><span className="text-[13.5px] font-semibold text-slate-50">{t.name}{mark(t)}</span><span className="text-[12px]"><span className="font-mono text-slate-100">{t.time}</span> <span className={MKT[t.market]}>{t.market}</span></span></div>
          <dl className="mt-1 space-y-0.5 text-[12px] leading-snug">
            {[["Sell", t.short.sell, "text-amber-300"], ["Wing", t.short.wing, "text-teal-300"], ["Target", goal(t), "text-teal-300"], ["Exit", t.short.exit, "text-sky-300"]].map(([k, v, c]) => (
              <div key={k} className="grid grid-cols-[44px_minmax(0,1fr)] gap-x-2"><dt className={`font-semibold ${c}`}>{k}</dt><dd className="text-slate-300">{v}</dd></div>))}
          </dl>
          <div className="mt-1 text-[11.5px] text-slate-400">Size {sizeTxt(t)}{t.nlegs > 1 ? ", half on each sold leg" : ""} · backtest {n(t.bt.trades, 0)} trades, {n(t.bt.win * 100, 1)}% won</div>
        </div>))}</div>
      <p className="border-t border-line px-3 py-1.5 text-[11.5px] leading-snug text-slate-500">No stop on any trade: the wing is the limit. Only one of the four is open at a time. Never on a Saturday expiry.</p>
    </Card>
  );
}

// ---------------------------------------------------------------- the ticket: the open trade, or the next check that is expected to trade
function Ticket({ tk, size }) {
  const open = tk?.state === "open";
  const [left, setLeft] = useState(null);
  useEffect(() => { setLeft(open ? tk?.seconds_to_close : tk?.seconds_left); }, [tk?.seconds_left, tk?.seconds_to_close, open]);
  useEffect(() => { const t = setInterval(() => setLeft((x) => (x == null ? x : x - 1)), 1000); return () => clearInterval(t); }, []);
  if (!tk || tk.state === "none") return <Card><Empty>No check is scheduled.</Empty></Card>;
  const lev = tk.kind ? levOf(tk.kind, size) : 0;
  const lots = lotsFor(size.cap, lev, tk.nlegs || 1, tk.size_price);
  const lines = (tk.lines || []).map((l) => {
    if (!lots || lots === (tk.lines || [])[0]?.lots) return l;                 // the bot's own size: its own lots, to the lot
    const lt = l.side === "BUY" && l.share != null && l.share < 0.999 ? Math.floor(lots * l.share + 1e-6) : lots;
    return { ...l, lots: lt, btc: lt / 1000, amount: (l.side === "SELL" ? 1 : -1) * (l.price || 0) * lt / 1000 };
  });
  const botLots = (tk.lines || [])[0]?.lots;
  const net = lines.reduce((a, l) => a + (l.amount || 0), 0);
  const box = open ? "border-amber-400/70 bg-amber-500/5" : tk.matches ? "border-teal-400/60 bg-teal-500/[0.04]" : "border-line bg-panel/40";
  const title = open ? `Open trade (paper) · ${tk.name} · entered ${tk.entry_ist} IST` : tk.matches ? `Next trade · ${tk.name} · ${tk.entry_ist} IST` : `Next check · ${tk.entry_ist} IST · no trade expected`;
  return (
    <div className={`rounded-lg border-2 px-4 py-3 ${box}`} data-testid="solo-ticket">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div className={`text-[15px] font-bold ${open ? "text-amber-300" : tk.matches ? "text-teal-300" : "text-slate-100"}`}>{title}</div>
        <div className="font-mono text-[20px] font-bold text-slate-50">{clock(left)} <span className="text-[11.5px] font-normal text-slate-400">{open ? `to the ${tk.close_ist} ${tk.end_word}` : "to the check"}</span></div>
      </div>
      <div className="mt-1 text-[12.5px] text-slate-400">
        {open ? <>It holds the seat: no other trade of the plan opens before it closes · </> : <>{tk.why}{tk.matches && tk.cond ? `. Needs ${tk.cond} at ${timeIst(tk.entry_ist)}` : ""} · </>}
        expiry {tk.expiry_label} · BTC now <b className="font-mono text-slate-100">${n(tk.btc, 0)}</b>{open && tk.market ? <> · entered in a <b className={MKT[tk.market]}>{tk.market}</b> market ({pct(tk.chg30)} in 30 days at the entry)</> : null}
      </div>
      {tk.seat_note && <div className="mt-1 text-[12px] text-amber-200/90">{tk.seat_note}.</div>}
      {lines.length > 0 && (
        <ul className="mt-3 space-y-1.5 md:hidden" data-testid="solo-lines-mobile">{lines.map((l) => (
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
          <thead><tr><th>Action</th><th>Option</th><th className="num">{open ? "Sold / bought at" : "Price now"}</th>{open && <th className="num">Price now</th>}<th className="num">Lots</th><th className="num">Amount</th></tr></thead>
          <tbody>{lines.map((l) => (
            <tr key={l.symbol} className={l.side === "BUY" ? "bg-teal-500/5" : ""}>
              <td className={`whitespace-nowrap text-[14px] font-bold ${l.side === "BUY" ? "text-teal-300" : "text-amber-300"}`}>{l.side === "BUY" ? "BUY wing" : "SELL"}</td>
              <td className="whitespace-nowrap text-[14px] font-semibold text-slate-50">{l.name}{l.side === "BUY" && l.share != null && l.share < 0.999 ? <span className="ml-1.5 text-[11.5px] font-normal text-slate-400">{n(l.share * 100, 0)}% of the lots</span> : null}</td>
              <td className="num text-[14px] font-semibold">{usd(l.price, 1)}</td>{open && <td className="num">{usd(l.now, 1)}</td>}
              <td className="num">{n(l.lots, 0)} <span className="text-[11px] text-slate-500">({(l.btc ?? 0).toFixed(3)} BTC)</span></td>
              <td className={`num ${l.amount >= 0 ? "text-teal-300" : "text-slate-300"}`}>{signedUsd(l.amount)}</td></tr>))}</tbody>
        </table></div>) : tk.matches ? <p className="mt-3 text-[12.5px] text-slate-400">Delta has not listed the options for this expiry yet, or no strike is near the rule's price right now.</p> : null}
      {lines.length > 0 && (
        <div className="mt-1.5 text-[11.5px] text-slate-500">
          {open ? <>At your size ({n(lev, 0)}x): net credit, wings paid, about <b className="text-slate-300">{usd(net, 0)}</b> · <b className={tone(tk.pnl_now_btc)}>P&L now {signedUsd(tk.pnl_now_btc != null && lots ? tk.pnl_now_btc * lots / 1000 : tk.pnl_now)}</b>
              {botLots != null && botLots !== lots ? <span className="ml-2 text-slate-600">· the paper bot holds {n(botLots, 0)} lots, P&L now {signedUsd(tk.pnl_now)}</span> : null}</>
            : <>A preview at prices now, at your size ({n(lev, 0)}x): sell at the bid, buy at the ask · 1 lot = 0.001 BTC · net credit, wings paid, about <b className="text-slate-300">{usd(net, 0)}</b>{botLots != null && botLots !== lots ? <span className="ml-2 text-slate-600">· the paper bot will trade {n(botLots, 0)} lots</span> : null}. The strikes are final one minute before the check.</>}
        </div>)}
      {tk.target_text && (
        <div className="mt-3 grid gap-2 md:grid-cols-3">
          {[["Target", tk.target_text, "text-teal-300"], ["Exit", tk.exit_text, "text-amber-300"], ["Stop", tk.stop_text, "text-red-300"]].map(([k, t, c]) => (
            <div key={k} className="rounded-md border border-line bg-panel2/50 px-3 py-2"><div className={`text-[11px] font-semibold ${c}`}>{k}</div><div className="text-[12.5px] leading-snug text-slate-200">{t}</div></div>))}
        </div>)}
    </div>
  );
}

// ---------------------------------------------------------------- shared pieces of the tabs
function Strip({ R, cap, extra, testid }) {
  return (
    <div className="grid grid-cols-2 gap-2 md:grid-cols-4 2xl:grid-cols-8" data-testid={testid}>
      <Tile label="Trades (closed)" value={n(R.trades, 0)} sub={`${R.wins} won · ${R.losses} lost`} />
      <Tile label="Win ratio" value={R.trades ? `${n(R.win_rate * 100, 1)}%` : "—"} sub="net after costs > 0" cls="text-teal-300" />
      <Tile label="Gross P&L" value={signedUsd(R.gross)} sub="before fees, GST and wings" cls={tone(R.gross)} />
      <Tile label="Costs" value={signedUsd(-R.costs)} sub="Delta fees + 18% GST + the wings" cls="text-slate-300" />
      <Tile label="Net P&L" value={signedUsd(R.net)} sub={R.trades ? `${signedUsd(R.net / R.trades)} a trade · ${n((R.net / Math.max(cap, 1)) * 100, 1)}% of the capital` : ""} cls={tone(R.net)} />
      <Tile label="Best · worst trade" value={R.trades ? `${signedUsd(R.best, 0)} · ${signedUsd(R.worst, 0)}` : "—"} sub="closed trades" cls={tone(R.worst)} />
      <Tile label="Max drawdown" value={R.trades ? usd(R.max_dd, 0) : "—"} sub={R.trades ? `${n(R.max_dd_pct_cap * 100, 1)}% of the starting capital` : ""} cls="text-red-300" />
      {extra}
    </div>
  );
}
const legName = (type) => (type === "P" ? "put" : "call");
const legLine = (l, open) => `SELL ${n(l.strike, 0)} ${legName(l.type)} @ ${usd(l.fill, 1)}${open ? (l.mark_now != null ? ` → now ${usd(l.mark_now, 1)}` : "") : l.exit != null ? ` → ${usd(l.exit, 1)}` : ""}`;
const wingLine = (w, open) => `BUY wing ${n(w.strike, 0)} ${legName(w.type)}${w.share != null && w.share < 0.999 ? ` (${n(w.share * 100, 0)}% of lots)` : ""}${w.paid != null ? ` @ ${usd(w.paid, 1)}` : ""}${open ? (w.mark_now != null ? ` → now ${usd(w.mark_now, 1)}` : "") : w.mark_exit != null ? ` → ${usd(w.mark_exit, 1)}` : ""}`;
const byKind = (rows) => KINDS.map((k) => { const z = rows.filter((r) => r.kind === k); const nets = z.map((r) => r.net);
  return { kind: k, trades: z.length, wins: nets.filter((x) => x > 0).length, net: nets.reduce((a, b) => a + b, 0), worst: nets.length ? Math.min(...nets) : 0, best: nets.length ? Math.max(...nets) : 0 }; });

function KindTable({ rows, cap, title = "By trade", sub }) {
  return (
    <Card title={title} sub={sub} pad={false} testid="solo-by-kind">
      <div className="overflow-x-auto scroll-thin"><table className="desk-table">
        <thead><tr><th>Trade</th><th className="num">Trades</th><th className="num">Win %</th><th className="num">Net</th><th className="num">% of capital</th><th className="num">Worst trade</th><th className="num">Best trade</th></tr></thead>
        <tbody>{byKind(rows).map((m) => (<tr key={m.kind}><td className="whitespace-nowrap font-semibold text-slate-100">{KIND[m.kind]}</td><td className="num">{m.trades}</td><td className="num">{m.trades ? `${n((m.wins / m.trades) * 100, 1)}%` : "—"}</td>
          <td className={`num ${tone(m.net)}`}>{signedUsd(m.net, 0)}</td><td className="num">{n((m.net / Math.max(cap, 1)) * 100, 1)}%</td><td className={`num ${tone(m.worst)}`}>{m.trades ? signedUsd(m.worst, 0) : "—"}</td><td className={`num ${tone(m.best)}`}>{m.trades ? signedUsd(m.best, 0) : "—"}</td></tr>))}</tbody>
      </table></div>
    </Card>
  );
}

function TodayCard({ d }) {
  const rows = [...(d.today || []).map((t) => ({ k: t.id, at: `${whenIst(t.entry_ist)} check`, what: t.name || "",
    txt: t.status === "closed" ? `closed · ${t.exit} · net ${signedUsd(t.net)}` : t.status === "open" ? "open now: it holds the seat" : t.status === "no trade" ? `no trade: ${t.why || ""}` : t.status === "skipped" ? `skipped: ${t.why || ""}` : "waiting",
    cls: t.status === "closed" ? tone(t.net) : t.status === "open" ? "text-amber-300" : "text-slate-400" })),
  ...((d.decision?.rows) || []).slice(0, 4).map((x) => ({ k: `n-${x.ts}`, at: `${x.day} ${x.time} check`, what: x.trade || "", txt: x.state === "run" && !x.seat_note ? `expected: ${x.why}` : x.why, cls: x.state === "run" ? (x.seat_note ? "text-amber-300" : "text-teal-300") : "text-slate-500" }))];
  return (
    <Card title="Checks: done and next" testid="solo-today">
      <ul className="space-y-1 text-[12.5px]">{rows.length ? rows.map((r) => (
        <li key={r.k} className="grid gap-x-3 sm:grid-cols-[minmax(170px,auto)_minmax(0,1fr)]"><span className="whitespace-nowrap text-slate-200">{r.at}{r.what ? <span className="text-slate-400"> · {r.what}</span> : null}</span><span className={`sm:text-right ${r.cls}`}>{r.txt}</span></li>)) : <li className="text-slate-500">Nothing yet.</li>}</ul>
    </Card>
  );
}

/** Tab A: paper trading at the viewer's size. */
function PaperTab({ d, P, openRows, openPnl, size, sameSize }) {
  const atSize = new Map(P.rows.map((r) => [r.id, r]));
  const closed = [...d.journal];
  return (
    <div className="space-y-3">
      <Strip R={P} cap={size.cap} testid="solo-results" extra={<Tile label="Open now" value={openRows.length ? signedUsd(openPnl) : "none"} sub={openRows.length ? `${openRows[0].name} · P&L at the marks` : "the seat is free"} cls={openRows.length ? tone(openPnl) : "text-slate-400"} />} />
      <TodayCard d={d} />
      {P.trades > 0 && <KindTable rows={P.rows} cap={size.cap} title="Paper trades by trade" />}
      <Card title="Paper trades" sub={`Newest first · your size · Delta's live marks, the wing bought with every trade · no orders are sent${sameSize ? "" : " · the bot itself trades its own size (tab C)"}`} pad={false} testid="solo-journal">
        {closed.length || openRows.length ? (
          <div className="overflow-x-auto scroll-thin"><table className="desk-table">
            <thead><tr><th>Expiry</th><th>Status</th><th>Trade</th><th>Entry (IST)</th><th className="num">BTC</th><th className="num">Qty per leg</th><th>Legs: sell @ fill → exit</th>
              <th className="num">Gross</th><th className="num">Costs</th><th className="num">Net</th><th className="num">Balance</th><th>Exit</th></tr></thead>
            <tbody>
              {openRows.map((o) => (
                <tr key={o.id} className="bg-sky-500/[0.05]" data-testid="solo-journal-open">
                  <td className="whitespace-nowrap font-mono">{o.expiry}</td><td className="text-sky-300">OPEN</td>
                  <td className="whitespace-nowrap font-semibold">{o.name} <span className={`text-[11px] font-normal ${MKT[o.market]}`}>{o.market}</span></td>
                  <td className="whitespace-nowrap font-mono">{whenIst(o.entry_ist)}</td><td className="num">{n(o.spot, 0)}</td><td className="num">{o.my_qty.toFixed(3)}</td>
                  <td className="min-w-[230px] text-[11.5px]">{(o.legs || []).map((l) => <div key={l.symbol || l.strike}>{legLine(l, true)}</div>)}{(o.wings || []).map((w) => <div key={w.symbol || w.strike} className="text-teal-200">{wingLine(w, true)}</div>)}</td>
                  <td className="num text-slate-500">—</td><td className="num text-slate-500">—</td>
                  <td className={`num font-semibold ${tone(o.my_pnl)}`}>{o.my_pnl == null ? "open" : signedUsd(o.my_pnl)}<span className="ml-1 text-[10px] font-normal text-slate-500">now</span></td>
                  <td className="num">{usd(size.cap + P.net + (o.my_pnl || 0), 0)}</td>
                  <td className="whitespace-nowrap text-[11.5px] text-sky-200">{o.take_at_per_btc != null ? `target ${usd(o.take_at_per_btc, 1)}/BTC · now ${usd(o.cost_now_per_btc, 1)}` : `${o.end_word} ${timeIst(o.end_ist)}`}</td>
                </tr>))}
              {closed.map((j) => { const r = atSize.get(j.id) || {}; return (
                <tr key={j.id}>
                  <td className="whitespace-nowrap font-mono">{j.expiry}</td><td className="text-slate-200">CLOSED</td>
                  <td className="whitespace-nowrap font-semibold">{j.name} <span className={`text-[11px] font-normal ${MKT[j.market]}`}>{j.market}</span></td>
                  <td className="whitespace-nowrap font-mono">{whenIst(j.entry_ist)}</td><td className="num">{n(j.spot, 0)}</td><td className="num">{r.qty?.toFixed(3)}</td>
                  <td className="min-w-[230px] text-[11.5px]">{(j.legs || []).map((l, i) => <div key={i}>{legLine(l, false)}</div>)}{(j.wings || []).map((w, i) => <div key={i} className="text-teal-200">{wingLine(w, false)}</div>)}</td>
                  <td className={`num ${tone(r.gross)}`}>{signedUsd(r.gross)}</td><td className="num">{signedUsd(-(r.costs || 0))}</td>
                  <td className={`num font-semibold ${tone(r.net)}`}>{signedUsd(r.net)}</td><td className="num">{r.balance != null ? usd(r.balance, 0) : "—"}</td>
                  <ExitCell exit={j.exit} at={j.exit_ist} />
                </tr>); })}
            </tbody>
          </table></div>) : <div className="px-4 py-6 text-center text-[12.5px] text-slate-500">No paper trade yet. The first check is {d.first_check_ist} IST.</div>}
      </Card>
    </div>
  );
}

/** Tab B: the backtest at the viewer's size. */
function BacktestTab({ bt, size }) {
  const [year, setYear] = useState("all");
  const [kind, setKind] = useState("all");
  const [showAll, setShowAll] = useState(false);
  const maxQty = (bt?.max_lots || 5000) * 0.001;
  const R = useMemo(() => (bt ? sizeRows(bt.trades, (r, c) => Math.min(qtyFor(c, levOf(r.kind, size), r.nlegs || 1, r.spot), maxQty), size.cap) : null), [bt, size.cap, size.day, size.night, size.down, maxQty]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!bt || !R) return <Empty>The backtest is not on this server yet.</Empty>;
  const years = R.years.map((y) => y.year);
  const rows = R.rows.filter((r) => (year === "all" || r.day.startsWith(year)) && (kind === "all" || r.kind === kind)).reverse();
  const shown = showAll ? rows : rows.slice(0, 60);
  const months = bt.summary?.months || 35, realNet = R.rows.reduce((a, r) => a + (r.net_real_btc ?? r.net_btc) * r.qty, 0), realShare = bt.trades.filter((r) => r.real_in).length / Math.max(bt.trades.length, 1);
  const mo = {}; R.rows.forEach((r) => { const k = r.day.slice(0, 7); mo[k] = (mo[k] || 0) + r.net; });
  const moVals = Object.values(mo), moWin = moVals.filter((x) => x > 0).length, moWorst = moVals.length ? Math.min(...moVals) : 0;
  const chip = (on) => `rounded-sm border px-1.5 py-0.5 font-mono text-[10.5px] ${on ? "border-amber-400/60 bg-amber-500/15 text-amber-200" : "border-line2 text-slate-400"}`;
  const stress = bt.stress || {};
  return (
    <div className="space-y-3">
      <Strip R={R} cap={size.cap} testid="solo-backtest" extra={<Tile label="Net, compounded" value={signedUsd(R.net_c, 0)} sub={`end balance ${usd(R.end_c, 0)} · at most ${n(bt.max_lots, 0)} lots a leg`} cls={tone(R.net_c)} />} />
      <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
        <Tile label="A year, on the capital" value={`${n((R.net / Math.max(size.cap, 1) / months) * 12 * 100, 1)}%`} sub={`${signedUsd(R.net / months, 0)} a month on average`} cls={tone(R.net)} testid="solo-bt-year" />
        <Tile label="Months in profit" value={`${moWin} of ${moVals.length}`} sub={`worst month ${signedUsd(moWorst, 0)}`} />
        <Tile label="At Delta's real traded prices" value={signedUsd(realNet, 0)} sub={`${n(realShare * 100, 0)}% of the entries had a real trade; the rest at the backtest price`} cls={tone(realNet)} />
        <Tile label="Checks that made no trade" value={`${n(bt.skipped_seat.length, 0)} + ${n(bt.skipped_fall.length, 0)}`} sub="seat taken + after a 2% fall in 24 hours" />
      </div>
      <Note tone="slate">Delta Exchange India, 1 Feb 2024 to 21 Dec 2026 (first trade {bt.from}, last {bt.to}). Delta's fees, 18% GST and slippage are included.</Note>
      {bt.summary?.note && <Note tone="amber">{bt.summary.note}</Note>}
      <Card title="Account balance" sub={`From $${n(size.cap, 0)} · fixed size (the starting capital sizes every trade) and compounded (the running balance sizes the next trade)`} testid="solo-bt-chart">
        <LineChart series={[{ name: "Fixed $", color: VIZ.s1, points: R.rows.map((r) => ({ t: r.day, v: Math.round(r.balance) })) }, { name: "Compounded $", color: VIZ.s2, points: R.rows.map((r) => ({ t: r.day, v: Math.round(r.balance_c) })) }]} xFmt={(v) => v} yFmt={(v) => n(v, 0)} unit=" $" height={160} />
      </Card>
      <div className="grid gap-3 xl:grid-cols-2">
        <Card title="Yearly" sub="Net after costs, fixed size" pad={false}>
          <div className="overflow-x-auto scroll-thin"><table className="desk-table">
            <thead><tr><th>Year</th><th className="num">Trades</th><th className="num">Win %</th><th className="num">Net</th><th className="num">Return on capital</th><th className="num">Net compounded</th></tr></thead>
            <tbody>{R.years.map((y) => (<tr key={y.year}><td className="font-semibold">{y.year}</td><td className="num">{y.trades}</td><td className="num">{n((y.wins / Math.max(y.trades, 1)) * 100, 1)}%</td>
              <td className={`num ${tone(y.net)}`}>{signedUsd(y.net, 0)}</td><td className="num">{n((y.net / Math.max(size.cap, 1)) * 100, 1)}%</td><td className={`num ${tone(y.netC)}`}>{signedUsd(y.netC, 0)}</td></tr>))}</tbody>
          </table></div>
        </Card>
        <KindTable rows={R.rows} cap={size.cap} sub="at your size, fixed" />
      </div>
      <Card title="Crash test at your size" sub="The average loss of the backtest's trades if BTC ends this far from the entry price, from each trade's own strikes and wings" pad={false} testid="solo-stress">
        <div className="overflow-x-auto scroll-thin"><table className="desk-table">
          <thead><tr><th>Trade</th><th className="num">Leverage</th>{["3%", "5%", "8%", "10%"].map((m) => <th key={m} className="num">BTC ends {m} away</th>)}</tr></thead>
          <tbody>{KINDS.map((k) => { const lev = levOf(k, size); return (
            <tr key={k}><td className="whitespace-nowrap font-semibold text-slate-100">{KIND[k]}</td><td className="num">{n(lev, 0)}x</td>
              {["0.03", "0.05", "0.08", "0.1"].map((m) => { const v = -(stress[k]?.[m] ?? 0) * lev; return <td key={m} className={`num ${tone(v)}`}>{signedUsd(v * size.cap, 0)} <span className="text-[11px] text-slate-500">({n(v * 100, 1)}%)</span></td>; })}</tr>); })}</tbody>
        </table></div>
        <p className="px-3 py-2 text-[11.5px] leading-snug text-slate-500">A Day Put has its wing on every lot, so a fall of 5% or 10% in the day costs about the same. A strangle's wing covers part of the lots: a big move overnight costs more the further it goes. Down for a Day Put; the worse side for a strangle.</p>
      </Card>
      <Card title="Backtest trades" sub={`Newest first · ${rows.length} trades · backtest, not live trades`} pad={false} testid="solo-bt-journal"
        right={<div className="flex flex-wrap items-center gap-1">{["all", ...years].map((y) => (<button key={y} type="button" onClick={() => { setYear(y); setShowAll(false); }} className={chip(year === y)}>{y}</button>))}
          <span className="mx-1 text-slate-600">|</span>{["all", ...KINDS].map((k) => (<button key={k} type="button" onClick={() => { setKind(k); setShowAll(false); }} className={chip(kind === k)}>{k === "all" ? "all trades" : KIND[k]}</button>))}</div>}>
        <div className="overflow-x-auto scroll-thin"><table className="desk-table">
          <thead><tr><th>Expiry</th><th>Trade</th><th>Entry (IST)</th><th className="num">BTC</th><th className="num">Qty per leg</th><th>Legs: sell @ mark → exit</th><th className="num">Gross</th><th className="num">Costs</th><th className="num">Net</th><th className="num">Balance</th><th>Exit</th></tr></thead>
          <tbody>{shown.map((r) => (
            <tr key={`${r.day}-${r.kind}`}><td className="whitespace-nowrap font-mono">{r.day}</td><td className="whitespace-nowrap font-semibold">{r.name} <span className={`text-[11px] font-normal ${MKT[r.market]}`}>{r.market}</span></td>
              <td className="whitespace-nowrap font-mono">{whenIst(r.entry_ist)}</td><td className="num">{n(r.spot, 0)}</td><td className="num">{r.qty.toFixed(3)}</td>
              <td className="min-w-[210px] whitespace-nowrap text-[11.5px]">{r.strikes.map((k, i) => <div key={i}>SELL {n(k, 0)} {legName(r.types[i])} @ {usd(r.marks[i], 1)}{r.exits?.[i] != null ? ` → ${usd(r.exits[i], 1)}` : ""}</div>)}
                {r.wings.map((w, i) => <div key={i} className="text-teal-200">BUY wing {n(w.strike, 0)} {legName(w.type)}{w.share < 0.999 ? ` (${n(w.share * 100, 0)}% of lots)` : ""} @ {usd(w.mark, 1)}{w.exit != null ? ` → ${usd(w.exit, 1)}` : ""}</div>)}</td>
              <td className={`num ${tone(r.gross)}`}>{signedUsd(r.gross)}</td><td className="num">{signedUsd(-r.costs)}</td><td className={`num font-semibold ${tone(r.net)}`}>{signedUsd(r.net)}</td>
              <td className="num">{usd(r.balance, 0)}</td><ExitCell exit={r.exit} at={r.exit_ist} /></tr>))}</tbody>
        </table></div>
        {rows.length > shown.length && <div className="px-3 py-2 text-center"><Btn tone="ghost" onClick={() => setShowAll(true)}>Show all {rows.length} trades</Btn></div>}
      </Card>
      <Card title="Checks that made no trade" sub={`${bt.skipped_seat.length} because the seat was taken · ${bt.skipped_fall.length} Up mornings after a fall of more than 2% in 24 hours`} pad={false} testid="solo-skipped">
        <div className="max-h-[320px] overflow-auto scroll-thin"><table className="desk-table">
          <thead><tr><th>Expiry</th><th>Check (IST)</th><th>Trade not taken</th><th>Why</th></tr></thead>
          <tbody>{[...bt.skipped_seat, ...bt.skipped_fall].sort((a, b) => (a.entry_ist < b.entry_ist ? 1 : -1)).map((s) => (
            <tr key={`${s.day}-${s.kind}-${s.why.length}`}><td className="whitespace-nowrap font-mono">{s.day}</td><td className="whitespace-nowrap font-mono">{whenIst(s.entry_ist)}</td><td className="whitespace-nowrap">{s.name}</td><td className="text-[12px] text-slate-400">{s.why}</td></tr>))}</tbody>
        </table></div>
      </Card>
    </div>
  );
}

/** The backtest by month at the viewer's size (fixed capital): the same quantity rule as tab B. */
function monthsOf(rows, size, maxLots) {
  const by = {}, curve = []; let bal = size.cap;
  for (const r of rows || []) {
    const q = Math.min(qtyFor(size.cap, levOf(r.kind, size), r.nlegs || 1, r.spot), (maxLots || 5000) / 1000), k = r.day.slice(0, 7), net = r.net_btc * q, x = (by[k] = by[k] || { month: k, net: 0, trades: 0, wins: 0 });
    bal += net; curve.push([r.day, bal]); x.net += net; x.trades += 1; x.wins += net > 0 ? 1 : 0;
  }
  return { months: Object.values(by).map((x) => ({ ...x, win_rate: x.wins / x.trades })).sort((a, b) => (a.month < b.month ? -1 : 1)), curve };
}

/** Where BTC stands for the next check: the three market zones on one price line. */
function Zones({ d, now }) {
  const x = (d.decision?.checks || [])[0], L = x?.levels, btc = d.decision?.btc || now?.btc;
  if (!L?.down_below || !btc) return null;
  const min = Math.min(btc, L.down_below) * 0.95, max = Math.max(btc, L.up_above) * 1.05, near = btc < L.down_below ? L.down_below : btc > L.up_above ? L.up_above : Math.abs(btc - L.down_below) < Math.abs(btc - L.up_above) ? L.down_below : L.up_above;
  return (
    <Card title={`Which trade at ${x.time} ${x.day}?`} sub="decided by BTC's price against 30 days ago" testid="solo-zones">
      <Ruler min={min} max={max} value={btc} zones={[{ name: "Down", sub: x.cells?.Down, to: L.down_below, color: "#ff5f6d" }, { name: "Range", sub: x.cells?.Range, to: L.up_above, color: "#f0a000" }, { name: "Up", sub: x.cells?.Up, color: "#2fcb84" }]} />
      <p className="mt-1 text-[12.5px] text-slate-400">BTC must move <b className="font-mono text-slate-100">{near > btc ? "+" : "−"}{(Math.abs(near / btc - 1) * 100).toFixed(1)}%</b> to change the zone. The price one minute before the check decides.</p>
    </Card>
  );
}

function BotSettings({ s, onSaved }) {
  const [v, setV] = useState({ capital: String(s.capital), lev_day: String(s.lev_day), lev_night: String(s.lev_night), lev_down: String(s.lev_down) });
  const [msg, setMsg] = useState(null);
  useEffect(() => { setV({ capital: String(s.capital), lev_day: String(s.lev_day), lev_night: String(s.lev_night), lev_down: String(s.lev_down) }); }, [s.capital, s.lev_day, s.lev_night, s.lev_down]);
  const save = async (patch) => {
    setMsg(null);
    try { onSaved((await api.post("/solo/settings", patch)).data); setMsg({ ok: true, text: patch.enabled === undefined ? "Saved. Used from the next check." : "" }); }
    catch (e) { setMsg({ ok: false, text: errText(e) }); }
  };
  const changed = ["capital", "lev_day", "lev_night", "lev_down"].some((k) => Number(v[k]) !== s[k]);
  const box = (k, label, w = "w-20") => (
    <label className="flex items-center gap-2 whitespace-nowrap text-[12.5px] text-slate-300">{label}
      <span className={w}><Input data-testid={`solo-bot-${k}`} type="number" min="0" step="any" value={v[k]} onChange={(e) => setV((x) => ({ ...x, [k]: e.target.value }))} onWheel={(e) => e.currentTarget.blur()} /></span></label>);
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line bg-panel/60 px-4 py-2.5" data-testid="solo-bot">
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-[12.5px] font-semibold text-slate-200">Paper bot</span>
        {box("capital", "Capital ($)", "w-28")}{box("lev_day", "Day Put (x)")}{box("lev_night", "Night Strangle (x)")}{box("lev_down", "Down Strangle (x)")}
        <Btn data-testid="solo-bot-save" onClick={() => save({ capital: Number(v.capital), lev_day: Number(v.lev_day), lev_night: Number(v.lev_night), lev_down: Number(v.lev_down) })}>{changed ? "Save" : "Saved"}</Btn>
        {msg?.text && <span className={`text-[12px] ${msg.ok ? "text-teal-300" : "text-red-300"}`}>{msg.text}</span>}
      </div>
      <button type="button" data-testid="solo-bot-toggle" onClick={() => save({ enabled: !s.enabled })}
        className={`rounded-sm border px-2 py-0.5 font-mono text-[11px] ${s.enabled ? "border-teal-400/50 bg-teal-500/10 text-teal-300" : "border-amber-400/50 bg-amber-500/10 text-amber-300"}`}>{s.enabled ? "Paper ON" : "Paper PAUSED · start"}</button>
    </div>
  );
}

/** Tab C: the rules in full, the step-by-step, the paper bot's own settings and its decision log. */
function RulesTab({ d, onSaved }) {
  return (
    <div className="space-y-3">
      <RuleCard title="The rules, in full" items={d.rules.map((t, i) => ({ label: `${i + 1}`, text: t }))} testid="solo-rule" />
      <div className="grid gap-2 lg:grid-cols-2" data-testid="solo-trades-full">
        {d.trades.map((t) => (
          <div key={t.kind} className="rounded-lg border border-line bg-panel/60 px-3 py-2.5">
            <div className="flex flex-wrap items-baseline justify-between gap-x-2">
              <h3 className="text-[14px] font-semibold text-slate-50">{t.name}</h3>
              <span className="text-[12px]"><span className="font-mono text-slate-100">{t.time}</span> · <span className={MKT[t.market]}>{t.market} market</span></span>
            </div>
            <dl className="mt-1.5 space-y-1 text-[12.5px] leading-snug">
              {[["Sell", t.sell, "text-amber-300"], ["Wing", t.wing, "text-teal-300"], ["Exit", t.exit, "text-sky-300"], ["Stop", t.stop, "text-red-300"]].map(([k, v, c]) => (
                <div key={k} className="grid grid-cols-[40px_minmax(0,1fr)] gap-x-2"><dt className={`font-semibold ${c}`}>{k}</dt><dd className="text-slate-300">{v}</dd></div>))}
            </dl>
          </div>))}
      </div>
      <Card title="How to trade it, step by step" sub="what to do and what not to do" pad={false} testid="solo-playbook">
        <div className="overflow-x-auto scroll-thin"><table className="desk-table">
          <thead><tr><th>When</th><th>Do</th><th>Do not</th></tr></thead>
          <tbody>{(d.playbook || []).map((p) => (
            <tr key={p.when}><td className="align-top font-semibold text-slate-100 sm:whitespace-nowrap">{p.when}</td><td className="align-top text-[12.5px] text-teal-100">{p.do}</td><td className="align-top text-[12.5px] text-red-200">{p.dont}</td></tr>))}</tbody>
        </table></div>
      </Card>
      <BotSettings s={d.settings} onSaved={onSaved} />
      <p className="text-[11.5px] text-slate-500">These are the paper bot's own numbers: what it trades on paper, from its next check. The "Your size" bar at the top only changes how the figures on this page are shown.</p>
      <Card title="Decision log" sub="every check: which trade, or why none" pad={false} testid="solo-events">
        <ul className="max-h-[360px] divide-y divide-line overflow-y-auto scroll-thin text-[12px]">
          {d.events.length ? d.events.map((e, i) => (
            <li key={i} className="px-3 py-2"><div className="font-mono text-[10.5px] text-slate-500">{new Date(e.at).toLocaleString("en-GB", { timeZone: "Asia/Kolkata", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })} IST</div>
              <div className={e.level === "warn" ? "text-amber-200" : e.level === "good" ? "text-teal-200" : "text-slate-300"}>{e.text}</div></li>)) : <li className="px-3 py-4 text-slate-500">Nothing yet. The first check is {d.first_check_ist} IST.</li>}
        </ul>
      </Card>
    </div>
  );
}

export default function SoloPlan() {
  const { data, error, reload } = useFetch("/solo", 30000, { topic: null });
  const [d, setD] = useState(null);
  const [tab, setTab] = useState("A");
  const { data: bt } = useFetch("/solo/backtest", 0, { topic: null });
  useEffect(() => { if (data) setD(data); }, [data]);
  const st = d?.settings;
  const vs = useSoloSize(st ? { cap: st.capital, day: st.lev_day, night: st.lev_night, down: st.lev_down } : null);
  const tk = d?.ticket;
  const fast = !!tk && tk.state === "next" && tk.matches && tk.seconds_left < 900;
  useEffect(() => { if (!fast) return undefined; const t = setInterval(() => { if (document.visibilityState === "visible") reload(); }, 10000); return () => clearInterval(t); }, [fast]); // eslint-disable-line react-hooks/exhaustive-deps
  if (error && !d) return <Empty>Could not load this page: {error}</Empty>;
  if (!d) return <Empty>Loading…</Empty>;
  const s = d.summary, m = d.market_now, size = vs.size;
  const { months, curve } = monthsOf(bt?.trades, size, bt?.max_lots);
  const qty = (r, c) => qtyFor(c, levOf(r.kind, size), r.nlegs || 1, r.spot);
  const P = sizeRows([...d.journal].reverse().map((j) => ({ ...j, day: j.expiry })), qty, size.cap);
  const openRows = (d.open || []).map((o) => { const q = qty({ kind: o.kind, nlegs: o.nlegs, spot: o.spot }, size.cap); return { ...o, my_qty: q, my_pnl: o.pnl_now_btc != null ? o.pnl_now_btc * q : null }; });
  const openPnl = openRows.reduce((a, o) => a + (o.my_pnl || 0), 0);
  const btn = (on) => `rounded px-3 py-1.5 text-xs font-semibold ${on ? "bg-amber-500 text-slate-950" : "border border-line text-slate-300 hover:text-white"}`;
  const sameSize = st.capital === size.cap && st.lev_day === size.day && st.lev_night === size.night && st.lev_down === size.down;
  const openKind = (d.open || [])[0]?.kind || null;
  const nextRow = (d.decision?.rows || []).find((x) => x.state === "run");
  const next = nextRow ? { kind: nextRow.pick, sure: !nextRow.seat_note } : null;
  return (
    <div className="space-y-3" data-testid="solo-plan">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div><h1 className="text-[20px] font-bold text-slate-50">{ONE}</h1>
          <div className="max-w-[100ch] text-[12px] text-slate-400">One trade at a time, chosen by the clock and the market type: a strangle by night, a Day Put by day, never two at once. Paper trading; no real orders are placed.</div></div>
        <div className="flex items-center gap-2">
          <span className={`rounded-md border border-line2 px-2.5 py-1 text-[12.5px] ${MKT[m?.market] || "text-slate-300"}`} data-testid="solo-market">Market now: <b>{m?.market || "—"}</b> · BTC {pct(m?.chg30)} in 30 days · ${n(m?.btc, 0)}</span>
          <Link to="/lot-calculator?s=solo" className="rounded-sm border border-line2 px-2.5 py-1 text-[12px] text-amber-300 hover:text-amber-200">Lot Calculator</Link>
          <Btn tone="ghost" onClick={reload}>Refresh</Btn>
        </div>
      </div>
      {!st.enabled && <Note tone="amber">Paper trading is paused: no check is traded until you start it again (tab C).</Note>}
      <Zones d={d} now={m} />
      <div className="grid items-start gap-3 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)]">
        <TradeNow s="solo" />
        {months.length > 0 && <div className="min-w-0 space-y-3"><MonthMap title="Every month since 2024" sub={`backtest at your size, $${n(size.cap, 0)}, after costs`} months={months} testid="solo-months" />
          <Growth title="Balance" sub="same backtest, same size every trade" points={curve} start={size.cap} drop color="#f3e0b5" height={150} testid="solo-growth" /></div>}
      </div>
      <SoloDecision s={d.decision} />
      <SizeBar vs={vs} bot={{ cap: st.capital, day: st.lev_day, night: st.lev_night, down: st.lev_down }} stress={bt?.stress} />
      <Ticket tk={tk} size={size} />
      <TradesTable trades={d.trades} size={size} next={next} openKind={openKind} />
      <div className="flex flex-wrap gap-2" data-testid="solo-tabs">
        <button className={btn(tab === "A")} onClick={() => setTab("A")} data-testid="solo-tab-A">A · Paper trading{s.trades ? ` · ${s.trades} closed` : ""}</button>
        <button className={btn(tab === "B")} onClick={() => setTab("B")} data-testid="solo-tab-B">B · Backtest 2024 → today</button>
        <button className={btn(tab === "C")} onClick={() => setTab("C")} data-testid="solo-tab-C">C · Rules & bot{st.enabled ? "" : " · PAUSED"}</button>
      </div>
      {tab === "A" && <PaperTab d={d} P={P} openRows={openRows} openPnl={openPnl} size={size} sameSize={sameSize} />}
      {tab === "B" && <BacktestTab bt={bt} size={size} />}
      {tab === "C" && <RulesTab d={d} onSaved={setD} />}
    </div>
  );
}
