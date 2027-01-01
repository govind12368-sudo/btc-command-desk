import React, { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, errText } from "@/lib/api";
import { Card, Empty, Note, PageHead } from "@/components/desk/ui";
import { Input } from "@/components/desk/forms";
import { ONE } from "@/lib/names";
import { dmy, n } from "@/lib/fmt";

// Capital Plan (owner, 31 Dec 2026; admin only): how big to trade. Capital and the most to lose in one trade in; leverage, lots and orders out.
// The server works it out from the tested trades and Delta's public order book (backend/capplan.py). It only calculates: no order, no setting changes.
const NAME = { solo: ONE, picks: "Option Picks", fly: "Saturday Fly" }, KEYS = ["solo", "picks", "fly"], KEEP = "capital-plan";
const usd = (v) => (v == null ? "–" : `$${n(Math.abs(v), 0)}`), lev = (v) => `${n(v, v % 1 ? 1 : 0)}x`, share = (v) => `${n(v * 100, 0)}%`;
const read = () => { try { const v = JSON.parse(localStorage.getItem(KEEP)) || {}; return { key: KEYS.includes(v.key) ? v.key : "solo", cap: v.cap || {}, lim: v.lim || {} }; } catch (e) { return { key: "solo", cap: {}, lim: {} }; } };
const LIMITS = { solo: [3, 5, 8, 10], picks: [5, 10, 15, 20, 25, 30], fly: [5, 10, 15, 20, 25, 30] }, FIRST = { solo: 10, picks: 20, fly: 20 };      // the One Trade Plan never risks more than its own loss limit, 10%
const FILL = { one: ["One order", "text-teal-300"], split: ["Split it", "text-amber-300"], big: ["Too big now", "text-red-300"], site: ["Over the site's limit", "text-red-300"], unknown: ["No price now", "text-slate-400"], none: ["Too small", "text-slate-400"] };
const chip = (on) => `rounded-sm border px-3 py-1.5 text-[14px] font-semibold ${on ? "border-amber-400 bg-amber-500/15 text-amber-200" : "border-line text-slate-300 hover:border-line2"}`;

function fillText(r, d) {
  if (r.status === "one") return "fills it";
  if (r.status === "split") return `in ${r.orders} orders of about ${n(r.each, 0)} lots, one after the other`;
  if (r.status === "site") return `more than ${n(d.site_limit, 0)} lots of one option: the site's bot stops there`;
  if (r.status === "big") return r.lots > d.pos_limit ? `more than Delta allows in one option (${n(d.pos_limit, 0)} lots)` : "not enough buyers or sellers for this size";
  if (r.status === "none") return "less than 1 lot";
  return "Delta's order book could not be read";
}

function Fact({ label, value, sub, cls = "text-slate-50", testid }) {
  return <div className="min-w-0" data-testid={testid}><p className="text-[13.5px] text-slate-400">{label}</p><p className={`font-mono text-[22px] font-bold leading-tight ${cls}`}>{value}</p><p className="text-[13px] leading-snug text-slate-400">{sub}</p></div>;
}

export default function CapitalPlan() {
  const [s, setS] = useState(read), [d, setD] = useState(null), [err, setErr] = useState(null), turn = useRef(0);
  const set = (p) => setS((o) => { const v = { ...o, ...p }; try { localStorage.setItem(KEEP, JSON.stringify(v)); } catch (e) { /* storage blocked: kept until the page closes */ } return v; });
  const limit = LIMITS[s.key].includes(s.lim[s.key]) ? s.lim[s.key] : FIRST[s.key], solo = s.key === "solo";
  const typed = s.cap[s.key], cap = Number(typed ?? (d?.key === s.key ? d.now.capital : 4000)), ok = cap >= 100 && cap <= 10000000;
  useEffect(() => {
    if (typed != null && !ok) return undefined;
    const my = ++turn.current;
    const go = async (first) => {
      try {
        let r = (await api.get("/capital-plan", { params: { strategy: s.key, capital: typed ?? 4000, limit } })).data;
        if (typed == null && first && r.now.capital !== r.capital && r.now.capital >= 100) r = (await api.get("/capital-plan", { params: { strategy: s.key, capital: r.now.capital, limit } })).data;   // nothing typed yet: the size of the strategy's page
        if (turn.current === my) { setD(r); setErr(null); }
      } catch (e) { if (turn.current === my) setErr(errText(e)); }
    };
    const t = setTimeout(() => go(true), 250), i = setInterval(() => { if (!document.hidden) go(true); }, 60000);
    return () => { clearTimeout(t); clearInterval(i); };
  }, [s.key, limit, typed, ok]);
  const on = d?.key === s.key ? d : null, over = on && on.now.crash_pct > limit / 100 + 0.005;
  return (
    <div className="mx-auto max-w-[1080px] space-y-4" data-testid="capital-plan">
      <PageHead title="Capital Plan" sub="How big to trade: choose what one trade may cost you, and read the leverage and the lots." />
      <div className="flex flex-wrap gap-2" role="group" aria-label="Strategy">{KEYS.map((k) => <button key={k} type="button" aria-pressed={s.key === k} onClick={() => set({ key: k })} data-testid={`cap-${k}`} className={chip(s.key === k)}>{NAME[k]}</button>)}</div>
      <section className="grid gap-x-8 gap-y-4 rounded-lg border border-line bg-panel px-4 py-4 sm:grid-cols-[220px_1fr]">
        <label className="block"><span className="text-[14px] text-slate-300">My capital ($)</span>
          <Input type="number" min="100" step="any" inputMode="decimal" onWheel={(e) => e.currentTarget.blur()} value={typed ?? (on ? String(on.now.capital) : "")} onChange={(e) => set({ cap: { ...s.cap, [s.key]: e.target.value } })} className="mt-1 !py-2 !text-[18px]" data-testid="cap-capital" />
          {typed != null && !ok && <span className="mt-1 block text-[13px] text-red-300">Type at least $100.</span>}</label>
        <div><p className="text-[14px] text-slate-300">The most I accept to lose in one trade, if BTC jumps 10%</p>
          <div className="mt-1.5 flex flex-wrap gap-2" role="group" aria-label="The most to lose in one trade">{LIMITS[s.key].map((x) => <button key={x} type="button" aria-pressed={limit === x} onClick={() => set({ lim: { ...s.lim, [s.key]: x } })} data-testid={`cap-limit-${x}`} className={chip(limit === x)}>{x}% <span className="font-mono text-[13px] font-normal text-slate-400">{ok ? usd(cap * x / 100) : ""}</span></button>)}</div>
          {solo && <p className="mt-2 text-[13px] text-slate-400">10% is this plan's own loss limit, so there is no higher choice.</p>}</div>
      </section>
      {err && <Note tone="red">The plan could not be worked out: {err}</Note>}
      {!on ? !err && <Empty>Reading Delta's order book…</Empty> : <>
        <section className="rounded-lg border-2 border-amber-400/70 bg-amber-500/[0.05] px-4 py-4" data-testid="cap-answer">
          <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1"><p className="font-mono text-[46px] font-black leading-none text-amber-300">{lev(on.leverage)}</p>
            <p className="text-[16px] text-slate-100">{solo ? "your capital: the usual real size of" : "leverage for"} {NAME[on.key]} with {usd(on.capital)}</p></div>
          <p className="mt-1.5 text-[14px] text-slate-300">{solo ? "The lots change every day, because the loss limit sets them from the prices. This is the middle size of the tested trades; about 1 trade in 10 is a third bigger or more." : on.leverage <= 0 ? "This limit is too small for this strategy. Accept a little more, or do not trade it." : on.capped ? `This is the tested size. The page never goes above it, even when your limit would allow more.` : `Tested at ${lev(on.tested)}. Smaller here, so that the worst case stays inside your ${limit}%.`}</p>
          {solo && <p className="mt-2 text-[15px] text-slate-100" data-testid="cap-type">To trade this size, type <b className="font-mono text-amber-300">{usd(on.type_capital)}</b> as capital on the <Link to={on.link} className="font-semibold underline">{NAME.solo} page</Link> and leave the highest leverage at 25x.</p>}
          <div className="mt-4 grid grid-cols-2 gap-x-6 gap-y-4 md:grid-cols-4">
            <Fact testid="cap-crash" label="If BTC jumps 10%" value={`−${usd(on.crash)}`} sub={`${share(on.crash_pct)} of your capital, protection counted`} cls="text-red-300" />
            <Fact testid="cap-worst" label="Worst trade in the test" value={`−${usd(on.worst)}`} sub={`one of ${n(on.trades, 0)} trades`} cls="text-red-300" />
            <Fact testid="cap-month" label="Average month in the test" value={`+${usd(on.month)}`} sub="after fees. Plan with half of it" cls="text-teal-300" />
            <Fact testid="cap-delta" label="Keep on Delta" value={usd(on.on_delta)} sub={on.on_delta < on.capital ? `${usd(on.capital - on.on_delta)} can stay in your bank` : "all of it is needed there"} />
          </div>
          <p className="mt-4 border-t border-line pt-3 text-[14px] text-slate-300">One average loss (<b className="font-mono text-red-300">−{usd(on.avg_loss)}</b>) takes back about <b className="font-mono text-slate-50">{n(on.wins_per_loss, 1)}</b> normal wins (<b className="font-mono text-teal-300">+{usd(on.normal_win)}</b> each). This stays the same at every size. The size only decides how much it hurts.</p>
        </section>
        {over && <Note tone="red">On the {NAME[on.key]} page the practice size is now {usd(on.now.capital)}{solo ? "" : ` at ${lev(on.now.leverage)}`}. At that size one jump could take {share(on.now.crash_pct)} of the capital, more than your {limit}%. <Link to={on.link} className="font-semibold underline">Change it there</Link></Note>}
        <Card title="Can Delta fill this size?" sub={on.book ? `Delta's order book at ${on.book.at} IST, options that expire on ${dmy(on.book.expiry)}` : "Delta's order book could not be read"}>
          <table className="w-full text-[15px]" data-testid="cap-fill">
            <thead><tr className="text-left text-[13px] text-slate-400"><th className="pb-1 font-normal">Trade</th><th className="pb-1 text-right font-normal">{solo ? "Usual lots of each option" : "Lots of each option"}</th><th className="pb-1 text-right font-normal max-sm:hidden">One order can take</th><th className="pb-1 pl-6 font-normal">Answer</th></tr></thead>
            <tbody>{on.rows.map((r) => <tr key={r.name} className="border-t border-line/70 align-top"><td className="py-2 pr-2 text-slate-50">{r.name}</td><td className="py-2 text-right font-mono font-semibold text-slate-50">{r.status === "unknown" && !on.price ? "–" : n(r.lots, 0)}</td><td className="py-2 text-right font-mono text-slate-300 max-sm:hidden">{r.room == null ? "–" : n(r.room, 0)}</td>
              <td className="py-2 pl-6"><b className={FILL[r.status][1]}>{FILL[r.status][0]}</b> <span className="text-[14px] text-slate-400">{fillText(r, on)}</span></td></tr>)}</tbody>
          </table>
          <p className="mt-2 text-[13px] leading-snug text-slate-400">The page counts only half of the offers it sees, because they can disappear in a fast market. The book changes all day: look again just before a big trade.</p>
        </Card>
        <Card title="Growing step by step" sub="A bigger capital, a smaller share at risk">
          <div className="overflow-x-auto scroll-thin"><table className="desk-table" data-testid="cap-steps">
            <thead><tr><th className="num">Capital</th><th className="num">May lose</th><th className="num">{solo ? "Usual size" : "Leverage"}</th><th className="num">{solo ? "Usual lots" : "Most lots"}</th><th>Delta now</th><th className="num">If BTC jumps 10%</th><th className="num">Average month</th><th className="num">Keep on Delta</th></tr></thead>
            <tbody>{on.steps.map((x) => <tr key={x.capital}><td className="num font-semibold text-slate-50">{usd(x.capital)}</td><td className="num">{x.limit}%</td><td className="num font-semibold text-amber-300">{lev(x.leverage)}</td><td className="num">{on.price ? n(x.lots, 0) : "–"}</td><td className={`whitespace-nowrap ${FILL[x.status][1]}`}>{x.status === "split" ? `${x.orders} orders` : FILL[x.status][0]}</td><td className="num text-red-300">−{usd(x.crash)}</td><td className="num text-teal-300">+{usd(x.month)}</td><td className="num">{usd(x.on_delta)}</td></tr>)}</tbody>
          </table></div>
          <ul className="mt-3 list-disc space-y-1 pl-5 text-[14px] leading-snug text-slate-300">
            <li>Take the next step only after 2 months with real trades at this step that look like the test.</li>
            <li>If your money falls 15% from its top, go back one step.</li>
            <li>Add new money only on a day without an open trade.</li>
            <li>From $25,000, do not keep everything on one exchange.</li>
          </ul>
        </Card>
        <p className="text-[13px] leading-snug text-slate-500">All figures come from a backtest of {on.months} months. The real result can be worse, and a jump of more than 10% can cost more on trades with part protection. Education only, not financial advice. This page places no orders and changes no setting.</p>
      </>}
    </div>
  );
}
