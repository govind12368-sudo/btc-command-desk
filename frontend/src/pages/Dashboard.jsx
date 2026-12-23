import React from "react";
import { Link } from "react-router-dom";
import { DayTypeCard } from "@/components/desk/Books";
import { useDesk } from "@/context/DeskContext";
import { useFetch } from "@/hooks/useFetch";
import { Card, Chip, PageHead, Empty, Note } from "@/components/desk/ui";
import { PriceCard, MarketGauge, TradePanel, Timeline, ProfitCurve, PnlCalendar, useNow } from "@/components/desk/DashCharts";
import { n, ist, ago, signedUsd, dmy } from "@/lib/fmt";

// BTC Dashboard (owner, 14 Dec 2026): BTC now and every strategy's status on one screen, from each strategy's own page data
// (server: home.py). The old signal tiles (decision, readiness, pillars, six factor, flow, desk brief) are gone; the signal
// engine still runs behind Flush Short. Users see only the strategies their account can see, with their pages' figures.
const tone = (v) => (v > 0 ? "text-teal-300" : v < 0 ? "text-red-300" : "text-slate-300");
const pct = (v, d = 1) => (v == null || !Number.isFinite(v) ? "—" : `${(v * 100).toFixed(d)}%`);
const usd0 = (v) => (v == null ? "—" : `${v < 0 ? "−" : ""}$${n(Math.abs(v), 0)}`);
const STATUS = {
  open: ["OPEN", "border-amber-400/50 text-amber-300"], OPEN: ["OPEN", "border-amber-400/50 text-amber-300"], closed: ["CLOSED", "border-line2 text-slate-300"], CLOSED: ["CLOSED", "border-line2 text-slate-300"],
  settling: ["SETTLING", "border-sky-400/40 text-sky-300"], skipped: ["SKIPPED", "border-line2 text-slate-400"], SKIPPED: ["SKIPPED", "border-line2 text-slate-400"], MISSED: ["MISSED", "border-red-400/40 text-red-300"],
  waiting: ["WAITING", "border-line2 text-slate-400"], "not yet": ["NOT YET", "border-line2 text-slate-500"], "no trade": ["NO TRADE", "border-line2 text-slate-400"], watching: ["WATCHING", "border-sky-400/40 text-sky-300"],
};
const statusPill = (s) => { const [l, c] = STATUS[s] || [String(s || "—").toUpperCase(), "border-line2 text-slate-400"]; return <span className={`rounded-sm border px-1.5 py-0.5 font-mono text-[10.5px] ${c}`}>{l}</span>; };

function Today({ t }) {
  if (!t?.rows?.length) return null;
  return (
    <Card title={`Today · ${t.date}`} sub="what each strategy does today, IST · paper only, no orders are placed" testid="home-today" pad={false}>
      <ul className="divide-y divide-line">
        {t.rows.map((r, i) => (
          <li key={i} className="grid gap-x-3 gap-y-1 px-3 py-2 md:grid-cols-[10rem_minmax(0,1fr)_auto] md:items-center">
            <div className="flex items-baseline gap-3 md:contents">
              <span className="shrink-0 font-mono text-[12px] text-slate-400">{r.time}</span>
              <span className="min-w-0 text-[12.5px] text-slate-200">{r.what}</span>
            </div>
            <span className="flex flex-wrap items-center gap-2">{statusPill(r.status)}{r.next && <span className="text-[11.5px] text-slate-500">next {r.next}</span>}<Link to={r.to} className="text-[12px] text-amber-400">Open →</Link></span>
          </li>))}
      </ul>
    </Card>
  );
}

function StrategyTile({ c, viewer }) {
  const bt = c.backtest || {}, p = c.paper, t = c.today;
  return (
    <Link to={c.to} className="block rounded-lg border border-line bg-panel/60 p-3 transition-colors hover:border-amber-500/40" data-testid={`home-card-${c.key}`}>
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="truncate text-[14px] font-semibold text-slate-100">{c.name}</div>
          <div className="truncate text-[11px] text-slate-500">{c.when}</div>
        </div>
        {c.bot && <span className={`shrink-0 rounded-sm border px-1.5 py-0.5 font-mono text-[10px] ${c.bot === "paused" ? "border-line2 text-slate-500" : c.bot === "live" ? "border-red-400/50 text-red-300" : "border-teal-400/40 text-teal-300"}`}>{c.bot === "paused" ? "PAUSED" : c.bot === "live" ? "LIVE" : "PAPER"}</span>}
      </div>
      {t && (
        <div className="mt-2 flex flex-wrap items-center gap-2 text-[12px]">
          {statusPill(t.status)}
          {t.net != null && <span className={`font-mono font-semibold ${tone(t.net)}`}>{signedUsd(t.net)}</span>}
          {t.note && <span className="truncate text-slate-400">{t.note}</span>}
        </div>
      )}
      <div className={`mt-2 grid gap-2 ${p ? "grid-cols-2" : "grid-cols-1"}`}>
        {p && (
          <div className="rounded-md border border-line bg-panel2/60 px-2 py-1.5">
            <div className="text-[10.5px] text-slate-500">Paper trading{p.size ? ` · ${p.size}` : ""}</div>
            <div className={`font-mono text-[15px] font-bold ${tone(p.net)}`}>{p.net == null ? "—" : signedUsd(p.net, 0)}</div>
            <div className="text-[10.5px] text-slate-500">{p.trades ?? 0} closed{p.wins != null ? ` · ${p.wins} won` : ""}{p.balance != null ? ` · balance ${usd0(p.balance)}` : ""}</div>
          </div>
        )}
        <div className="rounded-md border border-line bg-panel2/60 px-2 py-1.5">
          <div className="text-[10.5px] text-slate-500">Backtest{bt.size ? ` · ${bt.size}` : ""}{bt.since ? ` · since ${dmy(bt.since)}` : ""}</div>
          <div className={`font-mono text-[15px] font-bold ${tone(bt.net)}`}>{bt.net == null ? "—" : signedUsd(bt.net, 0)}</div>
          <div className="text-[10.5px] text-slate-500">{bt.trades ?? "—"} trades · {pct(bt.win_rate, 0)} won</div>
        </div>
      </div>
      {c.market && c.key === "flush" && <div className="mt-1.5 text-[11px] text-slate-500">{c.market.active ? "BTC is down more than 5% over 30 days: the rule is active" : "Rule inactive: BTC is not down 5% over 30 days"}</div>}
    </Link>
  );
}

function NewsRadar() {
  const { data } = useFetch("/news?size=8", 30000);
  return (
    <Card title="Global News Radar" sub="Information only · news does not change any strategy" testid="news-radar" right={<Link to="/news" className="text-xs text-amber-400" data-testid="open-news">All news →</Link>}>
      {!data ? <Empty>Loading…</Empty> : (data.items || []).map((x) => (
        <a key={x.id} href={x.link} target="_blank" rel="noreferrer" className="block border-b border-line/50 py-2 transition-colors hover:bg-line2/40">
          <div className="flex flex-wrap items-center gap-2"><Chip status={x.impact} /><span className="font-mono text-[10.5px] text-slate-500">{x.publisher} · {x.published_at ? ist(x.published_at) : x.time_error}</span></div>
          <div className="mt-1 text-[13px] text-slate-200">{x.title}</div>
        </a>
      ))}
    </Card>
  );
}

function SourceHealth({ sources, recovery }) {
  return (
    <Card title="Data sources" testid="source-health" right={<Link to="/audit" className="text-xs text-amber-400" data-testid="open-audit">Audit →</Link>}>
      <div className="grid grid-cols-1 gap-x-4 sm:grid-cols-2">
        {(sources || []).map((s) => (
          <div key={s.key} className="flex min-w-0 items-center justify-between gap-2 border-b border-line/40 py-1" data-testid={`src-${s.key}`}>
            <span className="min-w-0 flex-1 truncate text-[11.5px] text-slate-300" title={s.error || s.name}>{s.name}</span>
            <span className="flex shrink-0 items-center gap-1.5"><span className="hidden font-mono text-[10px] text-slate-500 sm:inline">{ago(s.last_success)}</span><Chip status={s.status} /></span>
          </div>
        ))}
      </div>
      <p className="mt-2 font-mono text-[10.5px] text-slate-500">Recovery: {recovery?.state} · last {recovery?.last_result?.result || "—"} {recovery?.last_result?.family ? `(${recovery.last_result.family})` : ""}</p>
    </Card>
  );
}

/** The admin's top half (23 Dec 2026): chart, market gauge, open trade, timeline, profit curve, calendar. If their data fails, the Today table shows instead. */
function AdminCharts({ h, s }) {
  const { data: v, error } = useFetch("/home/charts", 15000, { topic: null });
  const now = useNow(v?.server_ts);
  const btc = s?.price || h.market?.btc;
  return (
    <>
      <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_320px]">
        <PriceCard m={h.market} s={s} viz={v} />
        <div className="grid content-start gap-3 sm:grid-cols-2 lg:grid-cols-1"><MarketGauge m={h.market} />{v && <TradePanel viz={v} btc={btc} now={now} />}</div>
      </div>
      {v ? (
        <>
          <Timeline t={v.timeline} now={now} />
          <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_360px]"><ProfitCurve trades={v.trades} capital={v.capital} now={now} /><PnlCalendar trades={v.trades} now={now} /></div>
        </>
      ) : error ? <><Empty>The strategy charts could not load: {error}</Empty><Today t={h.today} /></> : <Empty>Loading the charts…</Empty>}
    </>
  );
}

export default function Dashboard() {
  const { state: s, isAdmin } = useDesk();
  const { data: h, error } = useFetch("/home", 30000, { topic: null });
  if (!h && error) return <Empty>Could not load the dashboard: {error}</Empty>;
  if (!h) return <Empty>Loading the strategies…</Empty>;
  const cards = h.cards || [];
  const options = cards.filter((c) => c.kind === "options"), futures = cards.filter((c) => c.kind === "futures");
  return (
    <div className="space-y-4" data-testid="home">
      <PageHead title="BTC Dashboard" sub={`${h.ist} IST · paper trading and backtests on Delta Exchange India · no orders are placed from this site`} />
      {isAdmin ? <AdminCharts h={h} s={s} /> : (
        <>
          <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_320px]"><PriceCard m={h.market} s={s} viz={null} /><MarketGauge m={h.market} /></div>
          <Today t={h.today} />
        </>
      )}
      {cards.length > 0 && (
        <section>
          <div className="mb-2 text-[13px] font-semibold text-slate-200">Strategies <span className="font-normal text-slate-500">· paper trading and backtest</span></div>
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">{[...options, ...futures].map((c) => <StrategyTile key={c.key} c={c} viewer={h.viewer} />)}</div>
        </section>
      )}
      {!cards.length && <Empty>No strategy is available on this account yet.</Empty>}
      {s?.day_type && <DayTypeCard day={s.day_type} compact />}
      <div className={`grid gap-4 ${isAdmin ? "xl:grid-cols-2" : ""}`}>
        <NewsRadar />
        {isAdmin && <SourceHealth sources={s?.sources} recovery={s?.recovery} />}
      </div>
      <Note>Paper only. Every figure here is a backtest or a paper trade on exchange prices; nothing on this site places an order.</Note>
    </div>
  );
}
