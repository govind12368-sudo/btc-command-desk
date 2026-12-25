import React, { useState } from "react";
import { ChevronDown } from "lucide-react";
import { useFetch } from "@/hooks/useFetch";
import { Card, PageHead, Note, Empty } from "@/components/desk/ui";
import { Answer, BAD, Dial, FEED, GOOD, Repair, WATCH, since } from "@/components/desk/SysViz";
import { ist, n } from "@/lib/fmt";

// Data Health (owner, 25 Dec 2026): "does everything work, and what happens to my trades if something stops?"
// One line per source in plain words; the technical name and the last error open under it.
const FINE = ["OK", "PARTIAL", "ON DEMAND"], RANK = { ERROR: 0, STALE: 1, "ACCESS NEEDED": 2, LATE: 3, WAITING: 4 };
const SAY = { OK: "works", PARTIAL: "works", "ON DEMAND": "when a page asks", WAITING: "starting", LATE: "late", "ACCESS NEEDED": "needs access", STALE: "too old", ERROR: "not working" };
const every = (s) => (!s ? "all the time" : s < 60 ? `every ${s} s` : s < 3600 ? `every ${Math.round(s / 60)} min` : `every ${Math.round(s / 3600)} h`);
const dayName = (d) => new Date(`${d}T00:00:00Z`).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" });

function Row({ x }) {
  const [open, setOpen] = useState(false), ok = FINE.includes(x.status), limit = Math.max(x.fresh_sec || 0, (x.every_sec || 10) * 3, 30), f = x.age_sec == null ? 0 : Math.min(1, x.age_sec / limit);
  return (
    <li>
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} data-testid={`dh-${x.key}`} className="grid w-full grid-cols-[12px_minmax(0,1fr)_auto_14px] items-center gap-x-3 py-2 text-left sm:grid-cols-[12px_minmax(0,1.25fr)_minmax(90px,.6fr)_78px_14px]">
        <i className="h-2.5 w-2.5 rounded-[3px]" style={{ background: FEED[x.status] || "#6b7684" }} />
        <span className="min-w-0"><span className="block truncate text-[13.5px] font-semibold text-slate-100">{x.plain}</span><span className={`block text-[12px] ${ok ? "truncate text-slate-500" : "leading-snug text-amber-200"}`}>{ok ? x.what : x.status === "WAITING" ? "starting after an update of the site: a few minutes" : `${SAY[x.status]}. ${x.down}`}</span></span>
        <span className="hidden sm:block" title={`Oldest age allowed: ${since(limit)}`}><span className="block h-1.5 overflow-hidden rounded-full bg-line"><span className="block h-full rounded-full" style={{ width: `${Math.max(3, f * 100)}%`, background: !ok ? BAD : f > 0.85 ? WATCH : GOOD }} /></span></span>
        <span className="whitespace-nowrap text-right font-mono text-[12.5px] text-slate-300">{since(x.age_sec)}</span>
        <ChevronDown size={14} className={`text-slate-600 transition-transform ${open ? "rotate-180" : ""}`} aria-hidden="true" />
      </button>
      {open && <dl className="mb-2 ml-6 grid gap-x-4 gap-y-1 rounded-sm border border-line bg-panel2/50 p-3 text-[12.5px] sm:grid-cols-[130px_minmax(0,1fr)]">
        {[["What it is for", x.what], ["If it stops", x.down], ["Asked", every(x.every_sec)], ["Last update", x.age_sec == null ? "not yet" : `${since(x.age_sec)} ago`], x.fails ? ["Failed in a row", x.fails] : null, x.error ? ["Last problem", x.error] : null, x.next_retry ? ["Tried again", ist(x.next_retry)] : null, ["Technical name", x.name]].filter(Boolean).map(([k, v]) => <React.Fragment key={k}><dt className="text-slate-500">{k}</dt><dd className="mb-1 break-words text-slate-300 sm:mb-0">{v}</dd></React.Fragment>)}
      </dl>}
    </li>
  );
}

function Group({ g, rows }) {
  const ok = rows.filter((x) => FINE.includes(x.status)).length, list = [...rows].sort((a, b) => (RANK[a.status] ?? 9) - (RANK[b.status] ?? 9));
  return <Card title={g.name} testid={`dh-group-${g.key}`} right={<span className={`font-mono text-[12.5px] ${ok === rows.length ? "text-teal-300" : "text-amber-300"}`}>{ok}/{rows.length}</span>}><ul className="-my-1.5 divide-y divide-line/60">{list.map((x) => <Row key={x.key} x={x} />)}</ul></Card>;
}

function Week({ h, groups }) {
  const [sel, setSel] = useState(null);
  const rows = groups.filter((g) => ["delta", "market", "economy", "news"].includes(g.key)), of = (k) => h.groups[k] || h.days.map(() => 0), total = rows.reduce((a, g) => a + of(g.key).reduce((x, y) => x + y, 0), 0);
  const tint = (v) => (!v ? "rgba(47,203,132,.55)" : `rgba(240,160,0,${Math.min(1, 0.42 + v * 0.12)})`);
  return (
    <Card title="The last 7 days" sub="how often a source stopped and the site repaired it" testid="dh-week">
      <div className="grid grid-cols-[96px_repeat(7,minmax(0,1fr))] items-center gap-1.5">
        <span />{h.days.map((d) => <span key={d} className="text-center text-[11px] text-slate-500">{dayName(d).slice(0, 3)}</span>)}
        {rows.map((g) => <React.Fragment key={g.key}><span className="truncate text-[12.5px] text-slate-300">{g.name}</span>{of(g.key).map((v, i) => <button key={h.days[i]} type="button" onMouseEnter={() => setSel([g, i, v])} onFocus={() => setSel([g, i, v])} onClick={() => setSel([g, i, v])} aria-label={`${g.name}, ${dayName(h.days[i])}: ${v} interruptions`} className="grid h-7 place-content-center rounded-[3px] font-mono text-[11.5px] font-semibold text-slate-50" style={{ background: tint(v) }}>{v || ""}</button>)}</React.Fragment>)}
      </div>
      <p className="mt-2.5 text-[12.5px] leading-snug text-slate-400" aria-live="polite">{sel ? <><b className="text-slate-200">{sel[0].name}</b>, {dayName(h.days[sel[1]])}: {sel[2] ? `${sel[2]} short interruption${sel[2] === 1 ? "" : "s"}, repaired by the site` : "no interruption"}.</> : total ? `${total} short interruptions in 7 days, each repaired by the site itself. A long one is counted every time the site tries again.` : "No interruption in 7 days."}</p>
    </Card>
  );
}

export default function DataHealth() {
  const { data: d, error } = useFetch("/data-health", 15000, { topic: null });
  if (error && !d) return <Note tone="red">The sources could not be read: {String(error)}</Note>;
  if (!d) return <Empty>Asking every source…</Empty>;
  const s = d.summary, all = [...d.feeds, ...d.engines], total = all.length, bad = all.filter((x) => ["ERROR", "STALE"].includes(x.status)), late = all.filter((x) => ["LATE", "ACCESS NEEDED"].includes(x.status)), wait = all.filter((x) => x.status === "WAITING");
  const mine = [...bad, ...late].filter((x) => ["strategies", "delta", "signals"].includes(x.group)), db = d.database;
  const head = !bad.length && !late.length ? "Everything works" : mine.length ? `${mine.length} ${mine.length === 1 ? "thing" : "things"} your strategies need ${mine.length === 1 ? "is" : "are"} not right` : "Your strategies have all they need";
  const sub = !bad.length && !late.length ? (wait.length ? `${wait.length} still starting. ` : "") + "Prices, bots and news are all up to date." : mine.length ? `${mine.map((x) => x.plain).join(", ")}: ${mine.length === 1 ? mine[0].down : "read below what each one means."}` : `Only this is late: ${[...bad, ...late].map((x) => x.plain).join(", ")}. No strategy waits for it.`;
  const groups = d.groups.filter((g) => all.some((x) => x.group === g.key)), G = (k) => { const g = groups.find((x) => x.key === k); return g ? <Group key={k} g={g} rows={all.filter((x) => x.group === k)} /> : null; };
  return (
    <div className="space-y-4" data-testid="data-health-page">
      <PageHead title="Data Health" sub="Does every price source and bot work, and what happens if one stops." />
      <div className="grid gap-4 lg:grid-cols-2">
        <Answer testid="dh-answer" dial={<Dial value={s.ok} total={total} color={mine.length ? BAD : bad.length || late.length ? WATCH : GOOD} />} head={head} sub={sub} foot={`Checked ${ist(d.at)}, again every 15 seconds`}>
          <dl className="grid grid-cols-3 gap-3 text-[12px]"><div><dt className="text-slate-500">Database</dt><dd className={`font-mono text-[14px] font-semibold ${db.status === "OK" ? "text-slate-100" : "text-red-300"}`}>{db.status === "OK" ? `${n(db.ping_ms, 1)} ms` : "not working"}</dd></div>
            <div><dt className="text-slate-500">Pages open now</dt><dd className="font-mono text-[14px] font-semibold text-slate-100">{d.stream.clients}</dd></div><div><dt className="text-slate-500">Slowest strategy bot</dt><dd className="font-mono text-[14px] font-semibold text-slate-100">{since(Math.max(0, ...all.filter((x) => x.group === "strategies").map((x) => x.age_sec || 0)))}</dd></div></dl>
        </Answer>
        <Week h={d.history} groups={d.groups} />
      </div>
      <div className="grid items-start gap-4 lg:grid-cols-2"><div className="space-y-4">{G("strategies")}{G("signals")}{G("news")}{G("background")}</div><div className="space-y-4">{G("delta")}{G("market")}{G("economy")}</div></div>
      <Repair />
    </div>
  );
}
