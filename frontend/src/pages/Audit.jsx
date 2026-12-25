import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, ArrowRight, ChevronDown, Download, Info, XCircle } from "lucide-react";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api";
import { Card, PageHead, Empty, Note } from "@/components/desk/ui";
import { SecurityCard } from "@/components/desk/Security";
import { S, useWidth } from "@/components/desk/DashCharts";
import { Checks, Dial, FEED, Mark, RANK, Repair } from "@/components/desk/SysViz";
import { hm, tone } from "@/components/desk/PageViz";
import { n, pct, signedUsd } from "@/lib/fmt";

// System Audit (owner, 25 Dec 2026: old version out, new one in). One question: is everything working, is it safe, and what must I do?
// The old page was the study of the first scalp signals, the import from the first site and the Excel workbook check; they are gone from here.
const COLOR = { solo: S.solo.color, optpicks: S.picks.color, fly: S.fly.color, flush: S.flush.color };
const day = (d) => new Date(`${d}T00:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });

/* -------- the answer, first */
function Verdict({ a }) {
  const s = a.summary, bad = s.fail > 0, look = s.warn > 0, col = bad ? "#ff5f6d" : look ? "#f0a000" : "#2fcb84";
  const head = bad ? `${s.fail} ${s.fail === 1 ? "thing is" : "things are"} not working` : "Everything works";
  const part = (name, rows) => ({ name, ok: rows.filter((x) => x.status === "OK").length, n: rows.length, bad: rows.some((x) => x.status === "FAIL"), look: rows.some((x) => x.status === "WARN") });
  const parts = [part("Strategies", a.strategies.flatMap((x) => x.checks)), part("Same rule everywhere", a.same_rule), { name: "Price sources and programs", ok: a.health.ok, n: a.health.total, bad: a.health.problems.length > 0, look: a.health.late.length > 0 }, part("Server", a.server), part("Security", a.security)];
  const sub = [bad && "Look at the list first", look && `${s.warn} ${s.warn === 1 ? "check needs" : "checks need"} a look`, s.wait > 0 && `${s.wait} still waiting for ${s.wait === 1 ? "its" : "their"} first result`].filter(Boolean).join(". ");
  return (
    <Card testid="audit-verdict"><div className="flex items-center gap-5">
      <Dial value={s.ok} total={s.total} color={col} />
      <div className="min-w-0"><div className="text-[21px] font-bold leading-tight tracking-tight text-slate-50">{head}</div>{sub && <p className="mt-1 text-[13px] leading-snug text-slate-300">{sub}.</p>}
        <p className="mt-2 text-[12px] text-slate-500">Checked {hm(new Date(a.at).getTime() / 1000)} IST, again every 30 seconds</p></div>
    </div>
    <ul className="mt-4 space-y-2 border-t border-line pt-3" data-testid="audit-parts">{parts.map((p) => <li key={p.name} className="grid grid-cols-[minmax(0,170px)_minmax(0,1fr)_52px] items-center gap-3 text-[12.5px]"><span className="truncate text-slate-300">{p.name}</span>
      <span className="h-1.5 overflow-hidden rounded-full bg-line" aria-hidden="true"><span className="block h-full rounded-full" style={{ width: `${(p.ok / Math.max(1, p.n)) * 100}%`, background: p.bad ? "#ff5f6d" : p.look ? "#f0a000" : "#2fcb84" }} /></span><span className="text-right font-mono text-slate-200">{p.ok}/{p.n}</span></li>)}</ul>
    </Card>
  );
}

const LEVEL = { bad: [XCircle, "text-red-300"], warn: [AlertTriangle, "text-amber-300"], info: [Info, "text-sky-300"] };
function Todo({ rows, a }) {
  const more = [...a.strategies.flatMap((s) => s.checks.map((c) => ({ ...c, who: s.name }))), ...a.same_rule, ...a.server.filter((c) => c.status === "WAIT")].filter((c) => c.status === "WARN" || c.status === "WAIT").sort((x, y) => RANK[x.status] - RANK[y.status]);
  return (
    <Card title="What you should do" sub={rows.length ? "most important first" : undefined} testid="audit-todo">
      {!rows.length ? <div className="flex items-center gap-2.5 py-1 text-[13.5px] text-slate-200"><Mark status="OK" size={18} /> Nothing. Everything is as it should be.</div> : (
        <ul className="divide-y divide-line/60">{rows.map((x) => { const [Icon, cls] = LEVEL[x.level] || LEVEL.info; const body = <><Icon size={17} className={`mt-0.5 shrink-0 ${cls}`} aria-hidden="true" /><span className="min-w-0 flex-1 text-[13.5px] leading-snug text-slate-100">{x.text}</span>{x.to && <ArrowRight size={16} className="mt-0.5 shrink-0 text-slate-500 transition-colors group-hover:text-amber-300" aria-hidden="true" />}</>; const row = "group flex w-full items-start gap-2.5 py-2.5 text-left";
          return <li key={x.text}>{!x.to ? <div className={row}>{body}</div> : x.to.startsWith("#") ? <a href={x.to} className={row}>{body}</a> : <Link to={x.to} className={row}>{body}</Link>}</li>; })}</ul>)}
      {more.length > 0 && <div className="mt-3 border-t border-line pt-3" data-testid="audit-watch"><div className="mb-2 text-[12px] text-slate-500">Nothing to do, only good to know</div>
        <ul className="space-y-2">{more.slice(0, 6).map((c) => <li key={(c.who || "") + c.name} className="flex gap-2.5 text-[12.5px] leading-snug"><span className="mt-px"><Mark status={c.status} size={15} /></span><span className="min-w-0 text-slate-400"><b className="font-semibold text-slate-200">{c.who ? `${c.who}, ${c.name.toLowerCase()}` : c.name}</b>: {c.detail}</span></li>)}</ul></div>}
    </Card>
  );
}

/* -------- the hour in which the money changes hands */
function Afternoon({ t }) {
  const [ref, w] = useWidth(700), [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => { const id = setInterval(() => setNow(Date.now() / 1000), 15000); return () => clearInterval(id); }, []);
  const ev = t.events, last = ev.filter((e) => e.key !== "optpicks").pop(), fill = ev.find((e) => e.text.includes("filled")), settle = ev[ev.length - 1], small = w < 620;
  const X = (ts) => 8 + ((ts - t.from) / (t.to - t.from)) * (w - 16), Y0 = 34, H = small ? 86 : 78, soloEnd = ev.filter((e) => e.key === "solo").pop(), dayEnd = ev[0], fly = ev.find((e) => e.key === "fly");
  const bar = (a, b, y, col, dash) => <rect x={X(a)} y={y} width={Math.max(2, X(b) - X(a))} height="13" rx="2" fill={col} fillOpacity={dash ? 0.45 : 1} />;
  const gap = Math.round((fill.ts - last.ts) / 60);
  return (
    <Card title="Does the money get free in time?" sub="today, 16:35 to 17:35 IST" testid="audit-afternoon" right={<span className="whitespace-nowrap text-[12px] text-slate-400">{gap} minutes free</span>}>
      <div ref={ref}><svg width={w} height={H} className="block" role="img" aria-label={`The One Trade Plan${fly ? " and the Saturday Fly" : ""} close by ${hm(last.ts)}, Option Picks is filled at ${hm(fill.ts)} and settles at ${hm(settle.ts)}`}>
        <rect x={X(last.ts)} y={Y0 - 6} width={Math.max(1, X(fill.ts) - X(last.ts))} height="44" fill="#2fcb84" fillOpacity="0.16" />
        {bar(t.from, soloEnd.ts, Y0, COLOR.solo)}{fly && bar(t.from, fly.ts, Y0 + 18, COLOR.fly)}{bar(fill.ts, settle.ts, fly ? Y0 : Y0, COLOR.optpicks)}
        <line x1={X(dayEnd.ts)} x2={X(dayEnd.ts)} y1={Y0} y2={Y0 + 13} stroke="#0b0e12" strokeWidth="2" />
        {[[dayEnd.ts, "middle"], [last.ts, "end"], [fill.ts, "start"], [settle.ts, "middle"]].map(([ts, a]) => <text key={ts} x={X(ts) + (a === "end" ? -2 : a === "start" ? 2 : 0)} y="20" textAnchor={a} fontSize="12.5" fontWeight="600" fill="#e8ebef" fontFamily="JetBrains Mono, monospace">{hm(ts)}</text>)}
        <text x={X(t.from) + 6} y={H - 8} fontSize="12" fill="#9aa4b0">One Trade Plan{fly ? " · Saturday Fly" : ""}</text><text x={X(fill.ts) + 2} y={H - 8} fontSize="12" fill="#9aa4b0">Option Picks</text>
        {now > t.from && now < t.to && <><line x1={X(now)} x2={X(now)} y1="26" y2={H - 22} stroke="#e8ebef" strokeDasharray="3 3" /><circle cx={X(now)} cy="26" r="3" fill="#e8ebef" /></>}
      </svg></div>
      <p className="mt-1 text-[12.5px] leading-snug text-slate-400">Day trades close at {hm(dayEnd.ts)}. A Down Strangle{fly ? " and the Saturday Fly are" : " is"} closed by {hm(last.ts)}. The green gap is the time in which the shared $9,000 is free.</p>
    </Card>
  );
}

/* -------- the strategies you run */
function Strategy({ s }) {
  const [open, setOpen] = useState(false), b = s.backtest, ok = s.checks.filter((c) => c.status === "OK").length, f = s.fund;
  const cell = (label, value, cls = "text-slate-100") => <div className="min-w-0"><div className="text-[11px] text-slate-500">{label}</div><div className={`truncate font-mono text-[14px] font-semibold ${cls}`}>{value}</div></div>;
  return (
    <div className="border-t border-line py-3 first:border-t-0 first:pt-0 last:pb-0" data-testid={`audit-strategy-${s.key}`}>
      <div className="grid gap-x-6 gap-y-3 lg:grid-cols-[minmax(220px,1.1fr)_minmax(0,2fr)_172px]">
        <div className="flex min-w-0 gap-3"><i className="mt-1 h-9 w-1 shrink-0 rounded-full" style={{ background: COLOR[s.key] }} /><div className="min-w-0"><Link to={s.to} className="text-[14.5px] font-semibold text-slate-50 hover:text-amber-300">{s.name}</Link>
          <div className="text-[12.5px] leading-snug text-slate-400">{s.rule}{s.since ? <span className="text-slate-500"> · since {day(s.since)}</span> : null}</div></div></div>
        <div className="grid grid-cols-3 gap-3 sm:grid-cols-5" title={b.size}>
          {cell("Backtest net", b.net == null ? "—" : signedUsd(b.net, 0), tone(b.net))}{cell("Largest drop", b.dd == null ? "—" : `$${n(b.dd, 0)}`)}{cell("Worst trade", b.worst == null ? "—" : signedUsd(b.worst, 0), "text-red-300")}{cell("Trades won", b.win == null ? "—" : `${pct(b.win, 0)} of ${n(b.trades, 0)}`)}{cell("For the fund", f.net == null ? "—" : signedUsd(f.net, 0), tone(f.net))}
        </div>
        <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="flex items-center justify-between gap-2 self-start rounded-sm border border-line px-2.5 py-1.5 text-left hover:border-line2 lg:justify-end" data-testid={`audit-checks-${s.key}`}>
          <span className="flex gap-1" aria-hidden="true">{s.checks.map((c) => <i key={c.name} className="h-3 w-3 rounded-[3px]" style={{ background: c.status === "OK" ? "#2fcb84" : c.status === "WARN" ? "#f0a000" : c.status === "FAIL" ? "#ff5f6d" : "#4b5563" }} />)}</span>
          <span className="whitespace-nowrap text-[12px] text-slate-300">{s.checks.length ? `${ok} of ${s.checks.length}` : "loading"}</span><ChevronDown size={14} className={`text-slate-500 transition-transform ${open ? "rotate-180" : ""}`} aria-hidden="true" /></button>
      </div>
      {open && s.checks.length > 0 && <div className="mt-3 rounded-sm border border-line bg-panel2/50 p-3"><Checks rows={s.checks} /></div>}
    </div>
  );
}

/* -------- who can send an order */
const MODE = { PAPER: ["Practice only", "text-slate-300"], CHECK: ["Only compares, sends nothing", "text-slate-300"], TESTNET: ["Demo money", "text-sky-300"], LIVE: ["REAL MONEY", "text-red-300"] };
function Money({ m }) {
  const real = m.real.length > 0;
  return (
    <Card title="Can anything trade your real money?" testid="audit-money">
      <div className={`flex items-center gap-3 rounded-sm border px-3 py-2.5 ${real ? "border-red-500/50 bg-red-500/[0.08]" : "border-teal-500/40 bg-teal-500/[0.07]"}`}><Mark status={real ? "WARN" : "OK"} size={20} />
        <div><div className="text-[15px] font-bold text-slate-50">{real ? `Yes: ${m.real.join(", ")}` : "No. Real money is off everywhere"}</div><div className="text-[12.5px] text-slate-400">{m.keys.live ? "A real Delta key is saved" : "No real Delta key is saved on this site"}. Your own automations on Delta are not part of this site.</div></div></div>
      <dl className="mt-3 divide-y divide-line/60 text-[13px]">{m.modes.map((x) => <div key={x.name} className="flex justify-between gap-3 py-1.5"><dt className="text-slate-300">{x.name}</dt><dd className={`text-right ${(MODE[x.mode] || MODE.PAPER)[1]}`}>{(MODE[x.mode] || [x.mode])[0]}</dd></div>)}</dl>
      <div className="mt-3 space-y-2.5 border-t border-line pt-3"><div className="text-[12.5px] text-slate-400">Perfect demo trades in a row before real money can be switched on</div>
        {m.practice.map((p) => <div key={p.key} className="flex items-center gap-3"><span className="w-[112px] shrink-0 text-[13px] text-slate-200">{p.name}</span><span className="flex flex-1 flex-wrap gap-1" aria-hidden="true">{Array.from({ length: p.need }, (_, i) => <i key={i} className="h-3.5 w-3.5 rounded-[3px] border" style={{ borderColor: COLOR[p.key], background: i < p.done ? COLOR[p.key] : "transparent" }} />)}</span>
          <span className="whitespace-nowrap font-mono text-[12.5px] text-slate-200">{p.done} of {p.need}{!p.demo && <span className="ml-1.5 font-sans text-[11.5px] text-amber-300">demo off</span>}</span></div>)}</div>
    </Card>
  );
}

/* -------- data and loops: a square each */
function Health({ h, server }) {
  const [sel, setSel] = useState(null), bad = h.items.filter((x) => ["ERROR", "STALE", "LATE", "ACCESS NEEDED"].includes(x.status)), d = h.items.find((x) => x.name === sel) || bad[0];
  return (
    <Card title="Server and data" testid="audit-health" right={<Link to="/data-health" className="text-[12px] text-amber-300 hover:underline">All details</Link>}>
      <div className="flex items-baseline gap-2"><span className="font-mono text-[22px] font-bold text-slate-50">{h.ok}/{h.total}</span><span className="text-[13px] text-slate-300">price sources and programs work</span></div>
      <div className="mt-2.5 grid gap-1.5" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(26px, 1fr))" }}>{h.items.map((x) => <button key={x.kind + x.name} type="button" onMouseEnter={() => setSel(x.name)} onFocus={() => setSel(x.name)} onClick={() => setSel(x.name)} aria-label={`${x.name}: ${x.status}`} className={`h-6 rounded-[3px] ${d?.name === x.name ? "ring-2 ring-slate-200" : ""}`} style={{ background: FEED[x.status] || "#6b7684", opacity: ["OK", "PARTIAL", "ON DEMAND"].includes(x.status) ? 0.72 : 1 }} />)}</div>
      <p className="mt-2 min-h-[36px] text-[12.5px] leading-snug text-slate-400" aria-live="polite">{d ? <><b className="text-slate-200">{d.name}</b>: {d.status === "OK" ? "works" : d.status.toLowerCase()}{d.age_sec != null ? `, last update ${d.age_sec < 90 ? `${Math.round(d.age_sec)} seconds` : d.age_sec < 5400 ? `${Math.round(d.age_sec / 60)} minutes` : `${n(d.age_sec / 3600, 1)} hours`} ago` : ""}{d.error ? `. ${d.error}` : ""}</> : "Point at a square to see what it is."}</p>
      <div className="mt-2 border-t border-line pt-3"><Checks rows={server} testid="audit-server" /></div>
    </Card>
  );
}

export default function Audit() {
  const { data: a, error } = useFetch("/system-audit", 30000);
  const [all, setAll] = useState(false);
  if (!a) return error ? <Note tone="red">The audit could not be read: {String(error)}</Note> : <Empty>Checking everything…</Empty>;
  const rules = all ? a.rules : a.rules.slice(0, 5);
  return (
    <div className="space-y-4" data-testid="system-audit">
      <PageHead title="System Audit" sub="Is everything working, is it safe, and what must you do." right={<a href={`${API}/source-download`} data-testid="download-source" className="inline-flex items-center gap-1.5 rounded-sm border border-line px-2.5 py-1.5 text-[12px] text-slate-300 hover:border-line2 hover:text-slate-100"><Download size={14} /> Download the site's code</a>} />
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.35fr)]"><Verdict a={a} /><Todo rows={a.todo} a={a} /></div>
      <Card title="The strategies you run" sub="backtests at $4,000, same size every trade" testid="audit-strategies">{a.strategies.map((s) => <Strategy key={s.key} s={s} />)}
        <p className="mt-3 border-t border-line pt-2.5 text-[12px] leading-snug text-slate-500">Backtests on past prices after fees, not a promise. Flush Short shows its trades on this site at a $10,000 position. "For the fund" is the Fund Manager's own practice result.</p></Card>
      <Afternoon t={a.afternoon} />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Is the same rule used everywhere?" sub="pages, bots and backtests compared" testid="audit-same-rule"><Checks rows={a.same_rule} /></Card>
        <Money m={a.money} />
      </div>
      <div className="grid gap-4 lg:grid-cols-2"><Health h={a.health} server={a.server} />
        <div className="space-y-4"><Repair />
          <Card title="What changed in the rules" testid="audit-rules"><ol>{rules.map((r, i) => <li key={r.day + r.key + r.text} className="flex gap-3 pb-3 last:pb-0"><span className="w-[48px] shrink-0 pt-px font-mono text-[12px] text-slate-400">{i && rules[i - 1].day === r.day ? "" : day(r.day)}</span><i className="mt-1.5 h-2.5 w-2.5 shrink-0 rounded-[3px]" style={{ background: COLOR[r.key] }} /><span className="min-w-0 text-[13px] leading-snug text-slate-300"><b className="font-semibold text-slate-100">{r.name}</b>. {r.text}</span></li>)}</ol>
            {a.rules.length > 5 && <button type="button" onClick={() => setAll(!all)} className="mt-1 text-[12.5px] text-amber-300 hover:underline">{all ? "Show fewer" : `Show all ${a.rules.length}`}</button>}</Card></div></div>
      <div id="security" className="scroll-mt-24"><SecurityCard checks={<Checks rows={a.security} grid testid="audit-security" />} /></div>
    </div>
  );
}
