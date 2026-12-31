import React, { useState } from "react";
import { Check } from "lucide-react";
import { toast } from "sonner";
import { useFetch } from "@/hooks/useFetch";
import { api, errText } from "@/lib/api";
import { useDesk } from "@/context/DeskContext";
import { Card, PageHead, Empty, Note } from "@/components/desk/ui";
import { Btn, Input } from "@/components/desk/forms";
import { Answer, Dial, GOOD, Sure, WATCH } from "@/components/desk/SysViz";
import { ADMIN_ONLY, NAV_GROUPS } from "@/components/desk/Layout";
import { ago, ist } from "@/lib/fmt";
import { ONE } from "@/lib/names";

// User Management (owner, 25 Dec 2026): "who can come in, who waits for me, and what do they see?"
const MODES = [["approval", "I approve each one", "A new account waits until you say yes. Recommended."], ["closed", "Closed", "Nobody can ask for an account."], ["open", "Open", "Anyone who signs up is in at once."]];
const STATE = { active: ["can sign in", "bg-teal-400"], pending: ["waits for you", "bg-amber-400"], disabled: ["blocked", "bg-red-400"] };

function Door({ mode, reload }) {
  const [busy, setBusy] = useState(false);
  const set = async (v) => {
    setBusy(true);
    try { const { data } = await api.get("/settings"); await api.put("/settings", { version: data.version, values: { registration_mode: v } }); toast.success(v === "closed" ? "New accounts are closed" : v === "open" ? "Anyone can sign up now" : "You approve each new account"); reload(); } catch (e) { toast.error(errText(e)); } finally { setBusy(false); }
  };
  return (
    <Card title="Who may make an account?" testid="settings-registration-mode"><div className="space-y-1.5" role="radiogroup" aria-label="Who may make an account">{MODES.map(([k, name, what]) => (
      <button key={k} type="button" role="radio" aria-checked={mode === k} disabled={busy || mode === k} data-testid={`registration-${k}`} onClick={() => set(k)} className={`flex w-full items-start gap-3 rounded-sm border px-3 py-2 text-left transition-colors ${mode === k ? "border-amber-500/60 bg-amber-500/[0.07]" : "border-line hover:border-line2"}`}>
        <span className={`mt-0.5 grid h-4 w-4 shrink-0 place-content-center rounded-full border ${mode === k ? "border-amber-400 bg-amber-400 text-slate-950" : "border-line2"}`}>{mode === k && <Check size={11} strokeWidth={3.5} />}</span>
        <span><span className="block text-[13.5px] font-semibold text-slate-100">{name}</span><span className="block text-[13px] leading-snug text-slate-400">{what}</span></span></button>))}</div></Card>
  );
}

const SIG = [["solo", ONE], ["picks", "Option Picks"], ["fly", "Saturday Fly"]];

/** Which signals this person sees, and the capital his lots are worked out on (owner, 31 Dec 2026). Nothing ticked = no Signals page. */
function SignalsFor({ u, reload }) {
  const s = u.signals || { keys: [], capital: 4000 }, [busy, setBusy] = useState(false), id = u.username || u.id;
  const save = async (keys, capital) => {
    setBusy(true);
    try { await api.put(`/admin/users/${u.id}/signals`, { keys, capital }); toast.success(keys.length ? "Saved. The Signals page shows only what you ticked" : "Saved. This person sees no signals"); await reload(); } catch (e) { toast.error(errText(e)); } finally { setBusy(false); }
  };
  return (
    <fieldset disabled={busy} className="flex flex-wrap items-center gap-x-5 gap-y-2 rounded-sm border border-line/70 px-3 py-2 lg:col-span-3" data-testid={`user-signals-${id}`}>
      <legend className="sr-only">Signals {u.name || id} sees</legend><span className="text-[13px] text-slate-400">Signals</span>
      {SIG.map(([k, name]) => <label key={k} className="flex cursor-pointer items-center gap-2 text-[13.5px] text-slate-200"><input type="checkbox" className="h-4 w-4 accent-amber-500" checked={s.keys.includes(k)} onChange={(e) => save(e.target.checked ? [...s.keys, k] : s.keys.filter((x) => x !== k), s.capital)} data-testid={`user-signal-${id}-${k}`} />{name}</label>)}
      {s.keys.length > 0 && <label className="flex items-center gap-2 text-[13.5px] text-slate-300">Capital $<input type="number" min="100" max="1000000" key={s.capital} defaultValue={s.capital} onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }} onBlur={(e) => { const x = Number(e.target.value); if (x && x !== s.capital) save(s.keys, x); }} className="h-7 w-[92px] rounded-sm border border-line bg-base/60 px-2 font-mono text-[13.5px] text-slate-100" /></label>}
    </fieldset>
  );
}

function Person({ u, act, reload }) {
  const [say, dot] = STATE[u.status] || STATE.disabled, admin = u.role === "admin", quiet = u.status === "active" && !admin && u.last_seen && Date.now() - Date.parse(u.last_seen) > 30 * 86400e3;
  return (
    <li className="grid gap-x-5 gap-y-2.5 py-3 first:pt-0 last:pb-0 lg:grid-cols-[minmax(210px,1.2fr)_minmax(0,1.6fr)_190px] lg:items-center" data-testid={`user-row-${u.username || u.id}`}>
      <div className="flex min-w-0 items-center gap-3"><span className="grid h-9 w-9 shrink-0 place-content-center rounded-full border border-line2 bg-raised text-[13.5px] font-bold text-slate-100">{(u.name || u.username || u.email).slice(0, 1).toUpperCase()}</span>
        <div className="min-w-0"><div className="truncate text-[14px] font-semibold text-slate-50">{u.name || u.username}{admin && <span className="ml-2 text-[13px] font-normal text-amber-300">you, administrator</span>}</div><div className="truncate text-[13px] text-slate-500">{u.email}</div></div></div>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-1.5 text-[13px] sm:grid-cols-4">
        <div><dt className="text-[12px] text-slate-500">Account</dt><dd className="flex items-center gap-1.5 text-slate-200" data-testid={`user-status-${u.username || u.id}`}><i className={`h-2 w-2 rounded-full ${dot}`} />{say}</dd></div>
        <div><dt className="text-[12px] text-slate-500">Last here</dt><dd className={quiet ? "text-amber-300" : "text-slate-200"} title={u.last_seen ? ist(u.last_seen) : undefined}>{u.last_seen ? ago(u.last_seen) : "never"}</dd></div>
        <div><dt className="text-[12px] text-slate-500">Signed in, 30 days</dt><dd className="font-mono text-slate-200">{u.signins_30}</dd></div>
        <div><dt className="text-[12px] text-slate-500">Email checked</dt><dd className="text-slate-200">{u.email_verified ? "yes" : "not yet"}</dd></div>
      </dl>
      <div className="flex flex-wrap items-center gap-2 lg:justify-end">{!admin && <>
        {u.status === "active" && u.devices.length > 0 && <Sure tone="ghost" testid={`user-signout-${u.username || u.id}`} label="Sign out" ask="End this person's sign-ins? They can sign in again." yes="Yes, sign out" onYes={() => act(u, "signout")} />}
        {u.status === "active" ? <Sure testid={`user-toggle-${u.username || u.id}`} label="Block" ask="Block this account? The person is signed out at once." yes="Yes, block" onYes={() => act(u, "disabled")} /> : <Btn tone="teal" data-testid={`user-toggle-${u.username || u.id}`} onClick={() => act(u, "active")}>{u.status === "pending" ? "Approve" : "Let back in"}</Btn>}
        {u.status === "pending" && <Sure testid={`user-refuse-${u.username || u.id}`} label="Refuse" ask="Refuse this account?" yes="Yes, refuse" onYes={() => act(u, "disabled")} />}</>}</div>
      {!admin && u.status === "active" && <SignalsFor u={u} reload={reload} />}
    </li>
  );
}

export default function AdminUsers() {
  const [q, setQ] = useState("");
  const { ui } = useDesk();
  const { data, error, reload } = useFetch(`/admin/users${q ? `?q=${encodeURIComponent(q)}` : ""}`, 30000);
  const act = async (u, what) => {
    try {
      if (what === "signout") await api.post(`/admin/users/${u.id}/signout`); else await api.put(`/admin/users/${u.id}/status`, { status: what });
      toast.success(what === "signout" ? "Signed out" : what === "active" ? (u.status === "pending" ? "Approved" : "Let back in") : "Blocked"); reload();
    } catch (x) { toast.error(errText(x)); }
  };
  if (!data) return error ? <Note tone="red">The accounts could not be read: {String(error)}</Note> : <Empty>Reading the accounts…</Empty>;
  const rank = { pending: 0, active: 1, disabled: 2 }, users = [...data.users].sort((a, b) => (a.role === "admin") - (b.role === "admin") || rank[a.status] - rank[b.status]), inn = users.filter((u) => u.status === "active").length;
  const hid = new Set(ui?.hidden_global || []), see = NAV_GROUPS.flatMap(([, items]) => items).filter(([to]) => !ADMIN_ONLY.has(to) && !hid.has(to) && to !== "/signals").map(([to, label]) => (to === "/saturday-sl2x" ? "Saturday Pick" : label));
  return (
    <div className="space-y-4" data-testid="users-page">
      <PageHead title="User Management" sub="Who can come in, who waits for you, and what they see." />
      <div className="grid items-start gap-4 lg:grid-cols-2">
        <Answer testid="users-answer" dial={<Dial value={data.pending || inn} label={data.pending ? "waiting" : "can sign in"} share={data.pending ? 0.35 : inn / Math.max(1, data.total)} color={data.pending ? WATCH : GOOD} />} head={data.pending ? `${data.pending} ${data.pending === 1 ? "person waits" : "people wait"} for you` : "Nobody waits for you"} sub={data.pending ? "Approve or refuse in the list below." : `${data.total} accounts in all. You are the only administrator, and signing up never gives that right.`}>
          <div className="text-[13px] text-slate-400"><b className="font-semibold text-slate-200">What a user sees</b><div className="mt-2 flex flex-wrap gap-1.5">{see.map((x) => <span key={x} className="rounded-sm border border-line bg-panel2 px-2 py-0.5 text-[13px] text-slate-300">{x}</span>)}</div>
            <p className="mt-2.5 leading-snug">Signals only for the strategies you tick at each person below. Never the strategy rules, the largest drop, your bots, your money or these System pages.</p></div>
        </Answer>
        <Door mode={data.registration_mode} reload={reload} />
      </div>
      <Card title="Accounts" testid="users-table" right={<Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a name or email" data-testid="users-search" className="!w-44" />}>
        {users.length ? <ul className="divide-y divide-line/60">{users.map((u) => <Person key={u.id} u={u} act={act} reload={reload} />)}</ul> : <Empty>No account has "{q}" in it.</Empty>}</Card>
      <p className="text-[13px] text-slate-500">Passwords are stored scrambled. Nobody can read them, not even you.</p>
    </div>
  );
}
