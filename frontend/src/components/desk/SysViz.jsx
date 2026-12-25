import React, { useState } from "react";
import { AlertTriangle, CheckCircle2, Clock, XCircle } from "lucide-react";
import { toast } from "sonner";
import { useFetch } from "@/hooks/useFetch";
import { api, errText } from "@/lib/api";
import { Card, Chip, Empty, Note } from "@/components/desk/ui";
import { Btn } from "@/components/desk/forms";
import { ago, ist, n } from "@/lib/fmt";

// The parts that the System pages share: Data Health, Server, Settings, System Audit, Account Settings and User Management (owner, 25 Dec 2026).
// Each page answers its question first, in a sentence; the figures come under it and the technical words last.
const LOOK = { OK: [CheckCircle2, "text-teal-300", "works"], WARN: [AlertTriangle, "text-amber-300", "look at this"], FAIL: [XCircle, "text-red-300", "not working"], WAIT: [Clock, "text-slate-400", "waiting"] };
export const FEED = { OK: "#2fcb84", PARTIAL: "#2fcb84", "ON DEMAND": "#2fcb84", WAITING: "#6b7684", LATE: "#f0a000", "ACCESS NEEDED": "#f0a000", ERROR: "#ff5f6d", STALE: "#ff5f6d" };
export const GOOD = "#2fcb84", WATCH = "#f0a000", BAD = "#ff5f6d", QUIET = "#6b7684";
export const since = (s) => (s == null ? "never" : s < 90 ? `${Math.round(s)} s` : s < 5400 ? `${Math.round(s / 60)} min` : s < 172800 ? `${n(s / 3600, 1)} h` : `${Math.round(s / 86400)} days`);

export function Mark({ status, size = 16 }) {
  const [Icon, cls, word] = LOOK[status] || LOOK.WAIT;
  return <Icon size={size} className={`shrink-0 ${cls}`} role="img" aria-label={word} />;
}

export const RANK = { FAIL: 0, WARN: 1, WAIT: 3 };
export function Checks({ rows, testid, grid }) {                      // what needs a look comes first
  const list = [...rows].sort((a, b) => (RANK[a.status] ?? 2) - (RANK[b.status] ?? 2));
  return <ul className={grid ? "grid gap-x-6 gap-y-3 sm:grid-cols-2 xl:grid-cols-4" : "divide-y divide-line/60"} data-testid={testid}>{list.map((c) => (
    <li key={c.name} className={`flex gap-2.5 ${grid ? "" : "py-2 first:pt-0 last:pb-0"}`}><span className="mt-0.5"><Mark status={c.status} /></span>
      <div className="min-w-0"><div className="text-[13px] font-semibold text-slate-100">{c.name}</div><div className="text-[12.5px] leading-snug text-slate-400">{c.detail}</div></div></li>))}</ul>;
}

/** The ring in front of the answer: value of total, or any words. */
export function Dial({ value, total, color = GOOD, label, share }) {
  const r = 50, c = 2 * Math.PI * r, f = share ?? value / Math.max(1, total);
  return (
    <div className="relative h-[116px] w-[116px] shrink-0"><svg viewBox="0 0 116 116" aria-hidden="true"><circle cx="58" cy="58" r={r} fill="none" stroke="#232933" strokeWidth="9" />
      <circle cx="58" cy="58" r={r} fill="none" stroke={color} strokeWidth="9" strokeLinecap="round" strokeDasharray={`${Math.max(0.001, Math.min(1, f)) * c} ${c}`} transform="rotate(-90 58 58)" /></svg>
      <div className="absolute inset-0 grid place-content-center text-center"><div className="font-mono text-[25px] font-bold leading-none text-slate-50">{value}</div><div className="mt-1 text-[11.5px] text-slate-400">{label || `of ${total} OK`}</div></div></div>
  );
}

/** The answer: ring, one sentence, one line of why. */
export function Answer({ dial, head, sub, foot, children, testid }) {
  return (
    <Card testid={testid}><div className="flex items-center gap-5">{dial}<div className="min-w-0"><div className="text-[21px] font-bold leading-tight tracking-tight text-slate-50">{head}</div>{sub && <p className="mt-1 text-[13px] leading-snug text-slate-300">{sub}</p>}{foot && <p className="mt-2 text-[12px] text-slate-500">{foot}</p>}</div></div>
      {children && <div className="mt-4 border-t border-line pt-3">{children}</div>}</Card>
  );
}

export function Switch({ on, onChange, disabled, label, testid }) {
  return (
    <button type="button" role="switch" aria-checked={!!on} aria-label={label} disabled={disabled} data-testid={testid} onClick={() => onChange(!on)}
      className={`relative h-6 w-11 shrink-0 rounded-full border transition-colors disabled:cursor-not-allowed disabled:opacity-45 ${on ? "border-teal-400/70 bg-teal-500/70" : "border-line2 bg-raised"}`}>
      <span className={`absolute top-[3px] h-4 w-4 rounded-full bg-slate-50 transition-[left] ${on ? "left-[23px]" : "left-[3px]"}`} /></button>
  );
}

/** A list with a button that asks again in the page itself, never in a browser window. */
export function Sure({ label, ask, yes, onYes, tone = "red", testid, disabled }) {
  const [open, setOpen] = useState(false);
  if (!open) return <Btn tone={tone} data-testid={testid} disabled={disabled} onClick={() => setOpen(true)}>{label}</Btn>;
  return <span className="inline-flex flex-wrap items-center justify-end gap-2 rounded-sm border border-line2 bg-panel2 px-2 py-1.5 text-[12.5px] text-slate-200"><span>{ask}</span><Btn tone={tone} data-testid={`${testid}-yes`} onClick={() => { setOpen(false); onYes(); }}>{yes}</Btn><Btn tone="ghost" onClick={() => setOpen(false)}>Cancel</Btn></span>;
}

/* -------- repair */
function RecoveryResult({ result }) {
  if (!result) return <Empty>No recovery pass recorded yet.</Empty>;
  const counts = result.counts;
  return <div className="mt-3 space-y-3" data-testid="recovery-result">
    <div className="flex flex-wrap items-center gap-2"><Chip status={result.result} label={String(result.result || "—").toUpperCase()} /><span className="font-mono text-[11px] text-slate-400">{result.run_id ? `Run ${result.run_id}` : result.last_run_id ? `Last run ${result.last_run_id}` : ""}</span></div>
    {result.retry_in_sec && <Note tone="amber">Recovery is cooling down. Try again in {result.retry_in_sec} seconds; provider retry windows still apply.</Note>}
    {result.result === "already running" && <Note tone="amber">A recovery pass is running. This page refreshes its audit status every 15 seconds.</Note>}
    {counts && <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6 font-mono text-xs">
      {[["Checked", counts.checked], ["Attempted", counts.attempted], ["Fixed", counts.fixed], ["Still failing", counts.still_failing], ["Access / input needed", counts.configuration_required], ["Deferred", counts.deferred]].map(([label, value]) => <div key={label} className="rounded border border-line p-2"><div className="text-slate-500 text-[10px]">{label}</div><div className="mt-1 text-slate-200">{value ?? 0}</div></div>)}
    </div>}
    {result.at && <p className="font-mono text-[10.5px] text-slate-500">Started {ist(result.at)}{result.finished_at ? ` · finished ${ist(result.finished_at)}` : ""}{result.duration_sec != null ? ` · ${result.duration_sec}s` : ""}{result.recomputed ? " · dashboard recalculated" : ""}</p>}
    {(result.recompute_error || result.history_saved === false) && <Note tone="amber">{result.recompute_error ? `Dashboard recalculation needs attention: ${result.recompute_error}. ` : ""}{result.history_saved === false ? `This result is visible here, but storing its history failed: ${result.history_error || "storage unavailable"}.` : ""}</Note>}
    {result.actions?.length > 0 && <div className="overflow-x-auto scroll-thin"><table className="desk-table"><thead><tr><th>Source / action</th><th>Before</th><th>After</th><th>Outcome</th></tr></thead>
      <tbody>{result.actions.map((action) => <tr key={action.source} data-testid={`recovery-action-${action.source}`}>
        <td><span className="font-mono text-xs">{action.source}</span><span className="block text-[10.5px] text-slate-500">{action.action}{action.attempted ? "" : " · not retried"}</span></td>
        <td><Chip status={action.before?.status} /><span className="block font-mono text-[10px] text-slate-500">Last success {ist(action.before?.last_success || action.before?.last_msg)}</span>{action.before?.error && <span className="block text-[10.5px] text-slate-400">{action.before.error}</span>}</td>
        <td><Chip status={action.after?.status} /><span className="block font-mono text-[10px] text-slate-500">Last success {ist(action.after?.last_success || action.after?.last_msg)}</span>{action.after?.error && <span className="block text-[10.5px] text-slate-400">{action.after.error}</span>}</td>
        <td><span className="font-mono text-[11px]">{String(action.outcome || "—").replaceAll("_", " ")}</span>{action.reason && <span className="block text-[10.5px] text-slate-400">{action.reason}</span>}</td>
      </tr>)}</tbody></table></div>}
  </div>;
}


export function Repair() {
  const { data: r, reload } = useFetch("/recovery", 15000);
  const [busy, setBusy] = useState(false), [latest, setLatest] = useState(null), [err, setErr] = useState("");
  const checking = busy || r?.recovery?.state === "checking";
  const run = async () => {
    if (busy) return;
    setBusy(true); setErr("");
    try { const { data } = await api.post("/recovery/run", null, { timeout: 180000 }); setLatest(data); toast(`Repair: ${data.result}${data.retry_in_sec ? ` (wait ${data.retry_in_sec} s)` : ""}`); await reload(); } catch (e) { const m = errText(e); setErr(m); toast.error(m); } finally { setBusy(false); }
  };
  const lastDone = r?.recovery?.last_result, shown = latest?.result === "already running" && lastDone?.run_id === latest.run_id ? lastDone : latest || lastDone, h = r?.history || [];
  return (
    <Card title="Check and repair" testid="recovery-card" sub="Asks every price and news source again that has stopped or is late. The site also does this by itself, one source at a time. It never invents a value and never changes a trade." right={<Btn data-testid="run-recovery" disabled={checking} onClick={run}>{checking ? "Checking…" : "Check and repair now"}</Btn>}>
      {err && <Note tone="red">The request failed: {err}</Note>}
      {shown && <RecoveryResult result={shown} />}
      {!h.length ? <Empty>No repair so far.</Empty> : <ul className="mt-1 divide-y divide-line/60" data-testid="repair-history">{h.slice(0, 5).map((x) => <li key={x.id || x.run_id} className="flex items-center justify-between gap-3 py-1.5 text-[12.5px]"><span className="text-slate-300">{x.family === "all" ? "All sources" : x.family}</span><span className="text-slate-500">{ago(x.at)}</span><Chip status={x.result} label={String(x.result).toUpperCase()} /></li>)}</ul>}
    </Card>
  );
}
