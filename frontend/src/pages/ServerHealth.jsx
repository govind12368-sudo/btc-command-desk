import React, { useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { Card, PageHead, Note, Empty, Tabs } from "@/components/desk/ui";
import { Answer, BAD, Dial, GOOD, Mark, WATCH } from "@/components/desk/SysViz";
import { useWidth } from "@/components/desk/DashCharts";
import { ago, ist, n } from "@/lib/fmt";

// Server (owner, 25 Dec 2026): "is this server big enough, and when must I do something?" The answer first, the pictures under it, the database last.
const GB = 1024 ** 3, MB = 1024 ** 2;
const size = (b) => (b == null ? "—" : b < 0 ? `−${size(-b)}` : b >= GB ? `${(b / GB).toFixed(b >= 10 * GB ? 0 : 1)} GB` : b >= MB ? `${(b / MB).toFixed(0)} MB` : `${(b / 1024).toFixed(0)} KB`);
const pct = (v, d = 0) => (v == null ? "—" : `${Number(v).toFixed(d)}%`);
const up = (s) => { const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600); return d ? `${d} days` : `${h} h ${Math.floor((s % 3600) / 60)} min`; };
const C1 = "#38bdf8", C2 = "#f3e0b5", REST = "#4b5563";
const level = (p, warn, bad) => (p >= bad ? BAD : p >= warn ? WATCH : GOOD);
const word = (p, warn, bad) => (p >= bad ? "Nearly full" : p >= warn ? "Getting full" : "Plenty of room");

/* a line over time with its limit; point at it to read a value */
function Trend({ rows, get, max, warn, fmt, color = C1, label, height = 92 }) {
  const [ref, w] = useWidth(320), [ix, setIx] = useState(null), pts = rows.map((r) => [Date.parse(r.at), get(r)]).filter((p) => p[1] != null);
  if (pts.length < 3) return <div ref={ref}><Empty>The line appears after a few samples.</Empty></div>;
  const t0 = pts[0][0], t1 = pts[pts.length - 1][0], X = (t) => ((t - t0) / (t1 - t0 || 1)) * w, Y = (v) => 6 + (1 - Math.min(1, v / max)) * (height - 24), p = pts[ix ?? pts.length - 1];
  const step = Math.max(1, Math.floor(pts.length / w)), line = []; for (let i = 0; i < pts.length; i += step) { const part = pts.slice(i, i + step); line.push(part.reduce((a, b) => (b[1] > a[1] ? b : a))); }
  const path = line.map(([t, v], i) => `${i ? "L" : "M"}${X(t).toFixed(1)} ${Y(v).toFixed(1)}`).join("");
  return (
    <div ref={ref} onMouseLeave={() => setIx(null)} onMouseMove={(e) => { const r = ref.current.getBoundingClientRect(), t = t0 + ((e.clientX - r.left) / w) * (t1 - t0); let b = 0; pts.forEach((q, i) => { if (Math.abs(q[0] - t) < Math.abs(pts[b][0] - t)) b = i; }); setIx(b); }}>
      <svg width={w} height={height} className="block" role="img" aria-label={`${label}: now ${fmt(pts[pts.length - 1][1])}, most ${fmt(Math.max(...pts.map((q) => q[1])))}`}>
        <line x1="0" x2={w} y1={Y(0)} y2={Y(0)} stroke="#232933" />{warn && <><line x1="0" x2={w} y1={Y(warn)} y2={Y(warn)} stroke={WATCH} strokeDasharray="3 4" strokeOpacity=".65" /><text x={w} y={Y(warn) - 4} textAnchor="end" fontSize="10.5" fill="#c89b3c">too much</text></>}
        <path d={`${path}V${Y(0)}H${X(line[0][0]).toFixed(1)}Z`} fill={color} fillOpacity=".14" /><path d={path} fill="none" stroke={color} strokeWidth="1.8" strokeLinejoin="round" />
        {ix != null && <><line x1={X(p[0])} x2={X(p[0])} y1="4" y2={Y(0)} stroke="#9099a5" strokeDasharray="2 3" /><circle cx={X(p[0])} cy={Y(p[1])} r="3.5" fill={color} stroke="#11151b" strokeWidth="2" /></>}
        <text x="0" y={height - 3} fontSize="10.5" fill="#7b8490">{ist(new Date(t0).toISOString()).replace(/:\d\d IST/, "")}</text><text x={w} y={height - 3} textAnchor="end" fontSize="10.5" fill={ix == null ? "#7b8490" : "#e8ebef"}>{ix == null ? "now" : `${ist(new Date(p[0]).toISOString()).replace(/:\d\d IST/, "")}: ${fmt(p[1])}`}</text>
      </svg></div>
  );
}

function Part({ title, value, share, warn, bad, text, children, testid }) {
  return (
    <Card title={title} testid={testid} right={<span className="text-[12px] font-semibold" style={{ color: level(share, warn, bad) }}>{word(share, warn, bad)}</span>}>
      <div className="flex items-baseline gap-2"><span className="font-mono text-[24px] font-bold leading-none text-slate-50">{pct(share)}</span><span className="text-[12.5px] text-slate-400">{value}</span></div>
      <p className="mb-2 mt-1 min-h-[34px] text-[12.5px] leading-snug text-slate-400">{text}</p>{children}
    </Card>
  );
}

function Stack({ title, rows, total, fmt }) {
  const used = rows.reduce((a, r) => a + (r.v || 0), 0), all = [...rows, { name: "Free", v: Math.max(0, total - used), color: "#1b2129" }];
  return (
    <div><div className="mb-1.5 text-[12.5px] font-semibold text-slate-200">{title}</div>
      <div className="flex h-5 gap-[2px] overflow-hidden rounded-[3px]" aria-hidden="true">{all.map((r) => <span key={r.name} style={{ width: `${((r.v || 0) / total) * 100}%`, background: r.color }} />)}</div>
      <ul className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1.5 sm:grid-cols-4">{all.map((r) => <li key={r.name} className="min-w-0"><span className="flex items-center gap-1.5 text-[12px] text-slate-400"><i className="h-2.5 w-2.5 shrink-0 rounded-[3px] border border-line2" style={{ background: r.color }} />{r.name}</span><span className="font-mono text-[13.5px] font-semibold text-slate-100">{fmt(r.v)}</span></li>)}</ul></div>
  );
}

export default function ServerHealth() {
  const { data: d, error } = useFetch("/admin/server", 30000);
  const [range, setRange] = useState("24h"), [more, setMore] = useState(false);
  if (error && !d) return <Note tone="red">The server could not be read: {String(error)}</Note>;
  if (!d) return <Empty>Reading the server…</Empty>;
  const s = d.now, be = s.backend, mg = s.mongo, sm = d.summary[range], wk = d.summary["7d"], g = d.disk_growth_per_day;
  const mem = (s.mem_used / s.mem_total) * 100, disk = (s.disk_used / s.disk_total) * 100, cpu = sm.host_cpu.avg ?? s.host_cpu, memPeak = ((wk.mem_used.max || s.mem_used) / s.mem_total) * 100, lag = sm.lag.avg ?? be.loop_delay_ms;
  const swapBusy = (wk.swap_io?.avg ?? s.swap_io ?? 0) > 2 * MB, daysLeft = g && g.disk > 0 ? s.disk_free / g.disk : null;
  const problems = [mem >= 90 && "the memory is nearly full", disk >= 80 && "the disk is getting full", (wk.host_cpu.avg ?? 0) >= 70 && "the processor is busy most of the time", swapBusy && "memory pages move to and from the disk all the time", (wk.steal.avg ?? 0) >= 10 && "the hosting company takes processor time away", d.backup?.status === "FAIL" && "the last backup is missing"].filter(Boolean);
  const bigger = [["Processor", wk.host_cpu.avg, 60, "average of 7 days", pct], ["Memory", memPeak, 90, "highest of 7 days", pct], ["Disk", disk, 80, "used now", pct]];
  const hist = d.history.filter((r) => Date.parse(r.at) >= Date.now() - (range === "24h" ? 1 : 7) * 86400e3), other = Math.max(0, s.mem_used - (be.rss || 0) - (mg.resident || 0));
  return (
    <div className="space-y-4" data-testid="server-page">
      <PageHead title="Server" sub="Is the server big enough, and when must you do something." right={<Tabs value={range} onChange={setRange} testid="range" items={[["24h", "24 hours"], ["7d", "7 days"]]} />} />
      <div className="grid gap-4 lg:grid-cols-2">
        <Answer testid="server-answer" dial={<Dial value={up(s.uptime_sec).split(" ")[0]} label={s.uptime_sec >= 86400 ? "days up" : "hours up"} share={problems.length ? 0.35 : 1} color={problems.length ? WATCH : GOOD} />} head={problems.length ? "Something needs attention" : "The server is fine"}
          sub={problems.length ? `Now ${problems.join("; ")}.` : "Processor, memory and disk all have room. You need no bigger server."} foot={`Read ${ago(s.at)}, again every 30 seconds`}>
          <ul className="space-y-2 text-[13px]"><li className="flex gap-2.5"><span className="mt-0.5"><Mark status={d.backup?.status || "WAIT"} /></span><span className="text-slate-400"><b className="font-semibold text-slate-200">Backup</b>: {d.backup?.detail}</span></li>
            <li className="flex gap-2.5"><span className="mt-0.5"><Mark status="OK" /></span><span className="text-slate-400"><b className="font-semibold text-slate-200">Last update of the site</b>: {ist(d.started_at)}</span></li></ul>
        </Answer>
        <Card title="When do you need a bigger server?" sub="only when one of these passes its line" testid="server-limits">
          <ul className="space-y-4 py-1">{bigger.map(([name, v, lim, what, f]) => <li key={name}><div className="flex justify-between gap-3 text-[13px]"><span className="text-slate-200">{name} <span className="text-slate-500">{what}</span></span><span className="font-mono text-slate-100">{f(v)} <span className="text-slate-500">of {lim}%</span></span></div>
            <div className="relative mt-1.5 h-2.5 rounded-full bg-line"><span className="absolute inset-y-0 left-0 rounded-full" style={{ width: `${Math.min(100, v || 0)}%`, background: v >= lim ? BAD : v >= lim * 0.88 ? WATCH : GOOD }} /><span className="absolute -inset-y-1 w-[2px] bg-slate-300" style={{ left: `${lim}%` }} /></div></li>)}</ul>
          <p className="mt-3 border-t border-line pt-2.5 text-[12.5px] leading-snug text-slate-400">{bigger.some(([, v, lim]) => v >= lim) ? "One of them passed its line. Think of a larger plan at your hosting company." : "All three are under their line, so a larger plan would change nothing."}</p>
        </Card>
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <Part testid="meter-cpu" title="Processor" share={cpu} warn={60} bad={80} value={`average of ${range === "24h" ? "24 hours" : "7 days"}`} text={`Now ${pct(s.host_cpu)}, highest ${pct(sm.host_cpu.max)} for a moment. ${s.cpus} core${s.cpus === 1 ? "" : "s"}.`}><Trend rows={hist} get={(r) => r.host_cpu} max={100} warn={80} fmt={(v) => pct(v)} label="Processor use" /></Part>
        <Part testid="meter-mem" title="Memory" share={mem} warn={82} bad={92} value={`${size(s.mem_used)} of ${size(s.mem_total)}`} text={s.swap_used > 64 * MB ? (swapBusy ? `${size(s.swap_used)} moved to the disk, and it moves all the time: this slows the site.` : `${size(s.swap_used)} that nothing uses is parked on the disk. That is normal and costs no speed.`) : "Nothing had to move to the disk."}><Trend rows={hist} get={(r) => (r.mem_used / r.mem_total) * 100} max={100} warn={92} fmt={(v) => pct(v)} label="Memory use" /></Part>
        <Part testid="meter-disk" title="Disk" share={disk} warn={70} bad={85} value={`${size(s.disk_used)} of ${size(s.disk_total)}`} text={!g ? "How fast it fills shows after a day of samples." : daysLeft && daysLeft < 3650 ? `At this pace it is full in about ${daysLeft > 730 ? `${n(daysLeft / 365, 0)} years` : `${n(daysLeft, 0)} days`}. The database grows ${size(g.database)} a day.` : `It is not filling up. The database grows only ${size(g.database)} a day.`}><Trend rows={hist} get={(r) => (r.disk_used / r.disk_total) * 100} max={100} warn={85} fmt={(v) => pct(v, 1)} label="Disk use" /></Part>
      </div>
      <Card title="Who uses it" testid="mem-share" right={<span className="text-[12px] text-slate-400">the site answers in <b className="font-mono text-slate-100">{n(lag, 1)} ms</b></span>}>
        <div className="grid gap-6 lg:grid-cols-2">
          <Stack title="Memory" total={s.mem_total} fmt={size} rows={[{ name: "Site and bots", v: be.rss, color: C1 }, { name: "Database", v: mg.resident, color: C2 }, { name: "Linux and the rest", v: other, color: REST }]} />
          <Stack title={`Processor, average of ${range === "24h" ? "24 hours" : "7 days"}`} total={100} fmt={(v) => pct(v, 1)} rows={[{ name: "Site and bots", v: sm.be_cpu.avg, color: C1 }, { name: "Database", v: sm.mg_cpu.avg, color: C2 }, { name: "Linux and the rest", v: Math.max(0, (sm.host_cpu.avg || 0) - (sm.be_cpu.avg || 0) - (sm.mg_cpu.avg || 0)), color: REST }]} />
        </div></Card>
      <Card title="Database" testid="db-collections" sub={`${n(mg.objects, 0)} records, ${size((mg.storage_size || 0) + (mg.index_size || 0))} on the disk`} right={<button type="button" onClick={() => setMore(!more)} className="text-[12px] text-amber-300 hover:underline">{more ? "Hide the tables" : "Show the largest tables"}</button>}>
        {more ? <div className="overflow-x-auto scroll-thin"><table className="desk-table"><thead><tr><th>Table</th><th className="num">Records</th><th className="num">On the disk</th></tr></thead><tbody>{d.collections.map((c) => <tr key={c.name}><td className="font-mono">{c.name}</td><td className="num">{n(c.count, 0)}</td><td className="num">{size(c.disk)}</td></tr>)}</tbody></table>
          <p className="mt-3 text-[12px] text-slate-500">MongoDB {mg.version || "—"}, Linux {d.os.kernel}, {be.tasks} tasks, {be.open_files} open files. Load {s.load.join(" / ")}. Old prices, news and logs are cleaned up by the site every 6 hours; your trades never are.</p></div>
          : <p className="text-[12.5px] text-slate-400">Old prices, news and logs are cleaned up by the site every 6 hours. Your trades are never deleted.</p>}
        {mg.error && <div className="mt-2 text-[12px] text-amber-300">Part of the database figures are missing: {mg.error}</div>}
      </Card>
    </div>
  );
}
