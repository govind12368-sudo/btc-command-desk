import React from "react";
import { Link } from "react-router-dom";
import { Check, X } from "lucide-react";
import { Card, Empty } from "@/components/desk/ui";
import { useNow } from "@/components/desk/DashCharts";
import { useFetch } from "@/hooks/useFetch";
import { dmy, n } from "@/lib/fmt";

// Signal check (owner, 29 Dec 2026: compulsory on every option signal, now and in future). Three easy questions about the price, 2 minutes before the entry and at the entry.
// Server: backend/sigcheck.py. It changes no rule and stops no trade, so the card always shows the strategy's own decision beside it. Admin only.
// Every page of an option strategy must show this card: backend/tests/test_sigcheck.py checks it.
const val = (i) => (!i ? "—" : i.unit === "usd" ? `$${n(i.value, 2)}` : `${n(i.value * 100, 0)}%`);
const need = (i) => (i.unit === "usd" ? `$${n(i.need, 0)} or more` : `${n(i.need * 100, 0)}% or more`);
const hm = (ts) => new Date(ts * 1000).toLocaleTimeString("en-GB", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit" });
const day = (ts) => new Date(ts * 1000).toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
const left = (s) => { const x = Math.max(0, Math.ceil(s)), h = Math.floor(x / 3600), m = Math.floor((x % 3600) / 60); return h >= 24 ? `${Math.floor(h / 24)} d ${h % 24} h` : h ? `${h} h ${m} min` : `${m}:${String(x % 60).padStart(2, "0")}`; };

function Mark({ i, big }) {
  if (!i) return <span className="text-slate-500">—</span>;
  return (
    <span className={`inline-flex items-center gap-1.5 whitespace-nowrap font-mono ${big ? "text-[19px] font-bold" : "text-[14px] font-semibold"} ${i.ok ? "text-teal-300" : "text-red-300"}`}>
      {i.ok ? <Check size={big ? 18 : 14} className="shrink-0" aria-label="pass" /> : <X size={big ? 18 : 14} className="shrink-0" aria-label="fail" />}{val(i)}</span>
  );
}

/** Which look counts: the entry's, else the one 2 minutes before, else the prices now. */
function phase(d, now) {
  const r = d.recent;
  if (r && (r.entry || r.before)) return { ts: r.ts, title: r.title, before: r.before, entry: r.entry, main: r.entry || r.before, live: null, word: r.entry ? "At the entry" : "2 minutes before the entry", over: true };
  return { ts: d.entry_ts, title: d.title, before: d.before, entry: null, main: d.before && now < d.entry_ts ? d.before : d.live, live: d.live, word: d.before ? "2 minutes before the entry" : "At the prices now", own: d.before ? d.before.own : d.own };
}

export default function SignalCheck({ s, className = "" }) {
  const { data: d, error } = useFetch(`/signal-check?s=${s}`, 5000, { topic: null });
  const now = useNow(d?.now);
  if (!d) return <Card title="Signal check" className={className} testid="signal-check"><Empty>{error ? `Could not load: ${error}` : "Reading Delta's prices…"}</Empty></Card>;
  const p = phase(d, now), c = p.main, own = p.over ? c?.own : p.own;
  const final = !!(p.before || p.entry), at = p.ts && p.ts - d.before_s;
  const cols = [["2 min before", p.before], ["At the entry", p.entry]].filter(([, x]) => x);       // an empty column says nothing
  return (
    <Card title={`Signal check: ${d.name}`} className={className} testid="signal-check"
      sub={p.ts ? `Entry ${hm(p.ts)} on ${dmy(day(p.ts))}. Checked at ${hm(at)} and again at ${hm(p.ts)}` : undefined}
      right={p.ts && !p.over ? <span className="whitespace-nowrap text-[13.5px] text-slate-300">{now < at ? "Check in" : "Entry in"} <b className="font-mono text-amber-300" data-testid="sc-count">{left((now < at ? at : p.ts) - now)}</b></span> : null}>
      {!p.ts ? <p className="text-[13.5px] text-slate-300">No trade is planned now, so there are no prices to check{d.idle_ts ? `. The next time it looks is ${hm(d.idle_ts)} on ${dmy(day(d.idle_ts))}` : ""}.</p>
        : !c ? <p className="text-[13.5px] text-slate-300">Delta shows no prices for these options just now. The check comes by itself at {hm(at)}.</p> : <>
          <div className={`flex flex-wrap items-center justify-between gap-x-6 gap-y-2 rounded-md border-2 px-4 py-3 ${!final ? "border-amber-400/50 bg-amber-500/[0.05]" : c.ok ? "border-teal-400/70 bg-teal-500/[0.08]" : own?.action === "SKIP" ? "border-red-400/70 bg-red-500/[0.08]" : "border-amber-400/70 bg-amber-500/[0.08]"}`}>
            <div><p className="text-[13px] text-slate-400">{p.word}{!final && ", not final yet"}</p>
              <p className={`text-[24px] font-bold leading-tight ${c.ok ? "text-teal-300" : own?.action === "SKIP" ? "text-red-300" : "text-amber-300"}`} data-testid="sc-verdict">{c.ok ? `All ${c.total} checks pass` : `${c.total - c.passed} of ${c.total} checks ${c.total - c.passed === 1 ? "fails" : "fail"}`}</p></div>
            {own && <div className="sm:text-right"><p className="text-[13px] text-slate-400">Its own rule says</p>
              <p className={`font-mono text-[20px] font-bold leading-tight ${own.action === "TRADE" ? "text-teal-300" : "text-red-300"}`} data-testid="sc-own">{own.action}</p><p className="text-[13px] text-slate-400">{own.why}</p></div>}
          </div>
          <ul className="mt-1 divide-y divide-line">{c.items.map((i) => (
            <li key={i.key} className={`grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-5 gap-y-1 py-3 ${["", "sm:grid-cols-[minmax(0,1fr)_104px_96px]", "sm:grid-cols-[minmax(0,1fr)_104px_repeat(2,96px)]"][cols.length]}`} data-testid={`sc-${i.key}`}>
              <div className="min-w-0"><p className="text-[14.5px] font-semibold text-slate-50">{i.q}</p><p className="text-[13px] leading-snug text-slate-400">{i.calc}</p><p className="text-[13px] text-slate-500">{i.label}: needs {need(i)}</p></div>
              <div className="text-right"><Mark i={i} big /></div>
              {cols.map(([t, x]) => <div key={t} className="col-span-2 flex justify-between text-[13px] text-slate-500 sm:col-span-1 sm:block sm:text-right"><span className="sm:block">{t}</span><Mark i={x?.items.find((y) => y.key === i.key)} /></div>)}
            </li>))}</ul>
          <p className="border-t border-line pt-3 text-[13.5px] text-slate-300">You receive <b className="font-mono text-slate-50">${n(c.premium, 2)}</b> for 1 BTC of options, <b className="font-mono text-slate-50">{n(c.ratio * 100, 2)}%</b> of BTC's price (${n(c.price, 0)}). {c.legs.map((l) => `${l.type === "P" ? "Put" : "Call"} ${n(l.k, 0)}`).join(", ")}.</p>
        </>}
      <p className="mt-2 max-w-[96ch] text-[13px] leading-relaxed text-slate-400" data-testid="sc-means">{d.means}</p>
      {d.history.length > 0 && (
        <details className="mt-3"><summary className="cursor-pointer text-[13.5px] font-semibold text-slate-200">Earlier signals ({d.history.length})</summary>
          <div className="mt-2 overflow-x-auto scroll-thin"><table className="desk-table"><thead><tr><th>Entry</th><th>2 min before</th><th>At the entry</th><th>Its own rule</th><th className="num">Buyers paid</th><th className="num">Cheaper option</th></tr></thead>
            <tbody>{d.history.map((h) => { const m = h.entry || h.before, f = (k) => m?.items.find((y) => y.key === k), w = (x) => (x ? <span className={x.ok ? "text-teal-300" : "text-red-300"}>{x.passed} of {x.total} pass</span> : "—"); return (
              <tr key={h.ts}><td className="whitespace-nowrap font-mono">{dmy(day(h.ts))} {hm(h.ts)}</td><td>{w(h.before)}</td><td>{w(h.entry)}</td><td>{m?.own?.action || "—"}</td><td className="num">{val(f("share"))}</td><td className="num">{val(f("balance"))}</td></tr>); })}</tbody></table></div></details>)}
    </Card>
  );
}

/** One line per option strategy, for the Strategy Board. */
export function SignalCheckList() {
  const { data: d } = useFetch("/signal-check?s=all", 10000, { topic: null });
  const now = useNow(d?.now);
  if (!d) return null;
  return (
    <Card title="Signal check of every option strategy" sub="The price checks 2 minutes before each entry, and now" testid="signal-check-list">
      <ul className="divide-y divide-line">{d.cards.map((x) => { const p = phase(x, now), c = p.main; return (
        <li key={x.key}><Link to={x.to} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1 py-2.5 hover:bg-white/[0.02] md:grid-cols-[180px_170px_minmax(0,1fr)_150px]">
          <b className="text-[14px] text-slate-50">{x.name}</b>
          <span className="text-right text-[13px] text-slate-400 md:text-left">{p.ts ? <>{hm(p.ts)} {p.over ? "today" : <>in <span className="font-mono text-amber-300">{left(p.ts - now)}</span></>}</> : "no trade planned"}</span>
          <span className="col-span-2 flex flex-wrap gap-x-5 gap-y-1 md:col-span-1">{c ? c.items.map((i) => <span key={i.key} className="inline-flex items-center gap-1.5 text-[13px] text-slate-400">{i.label} <Mark i={i} /></span>) : <span className="text-[13px] text-slate-500">{p.ts ? "Prices come closer to the entry" : ""}</span>}</span>
          <span className={`text-[13.5px] font-semibold md:text-right ${!c ? "text-slate-500" : c.ok ? "text-teal-300" : "text-red-300"}`}>{c ? `${c.passed} of ${c.total} pass` : ""}</span>
        </Link></li>); })}</ul>
    </Card>
  );
}
