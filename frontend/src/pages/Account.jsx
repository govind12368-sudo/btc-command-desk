import React, { useState } from "react";
import { Laptop, Smartphone } from "lucide-react";
import { toast } from "sonner";
import { useDesk } from "@/context/DeskContext";
import { useFetch } from "@/hooks/useFetch";
import { api, errText, setToken } from "@/lib/api";
import { Card, KV, PageHead, Note } from "@/components/desk/ui";
import { Btn, Input } from "@/components/desk/forms";
import { PasswordInput, StrengthMeter, strongEnough } from "@/components/brand/PasswordInput";
import { TwoFactor } from "@/components/desk/Security";
import { Answer, Checks, Dial, GOOD, Sure, WATCH } from "@/components/desk/SysViz";
import { ago, ist } from "@/lib/fmt";

// Account Settings (owner, 25 Dec 2026): "is my account safe, and where am I signed in?"
function ChangePassword() {
  const empty = { current_password: "", new_password: "", confirm_password: "" };
  const [f, setF] = useState(empty), [busy, setBusy] = useState(false), [err, setErr] = useState(""), [open, setOpen] = useState(false);
  const set = (k) => (v) => setF((o) => ({ ...o, [k]: v }));
  const save = async (e) => {
    e.preventDefault(); setErr("");
    if (!strongEnough(f.new_password)) return setErr("The new password is not strong enough.");
    if (f.new_password !== f.confirm_password) return setErr("The two new passwords are not the same.");
    setBusy(true);
    try { const { data } = await api.post("/auth/change-password", f); setToken(data.token); toast.success("Password changed. Your other devices were signed out."); setF(empty); setOpen(false); } catch (x) { setErr(errText(x)); } finally { setBusy(false); }
  };
  return (
    <Card title="Password" testid="change-password-card" right={!open && <Btn tone="ghost" data-testid="cp-open" onClick={() => setOpen(true)}>Change password</Btn>}>
      {!open ? <p className="text-[13px] leading-snug text-slate-400">Use a password that you use nowhere else. Changing it signs out your other devices. If you forget it, press "Forgot password?" on the sign-in page: you get a link by email that works for 30 minutes.</p> : (
        <form onSubmit={save} className="max-w-md space-y-3">
          <div><label className="mb-1 block text-xs text-slate-400">Current password</label><PasswordInput value={f.current_password} onChange={set("current_password")} testid="cp-current" /></div>
          <div><label className="mb-1 block text-xs text-slate-400">New password</label><PasswordInput value={f.new_password} onChange={set("new_password")} testid="cp-new" autoComplete="new-password" /><StrengthMeter value={f.new_password} /></div>
          <div><label className="mb-1 block text-xs text-slate-400">New password again</label><PasswordInput value={f.confirm_password} onChange={set("confirm_password")} testid="cp-confirm" autoComplete="new-password" /></div>
          {err && <p className="text-[12.5px] text-red-300" data-testid="cp-error">{err}</p>}
          <div className="flex gap-2"><Btn type="submit" disabled={busy} data-testid="cp-save">{busy ? "Saving…" : "Save new password"}</Btn><Btn type="button" tone="ghost" onClick={() => { setOpen(false); setF(empty); setErr(""); }}>Cancel</Btn></div>
        </form>)}
    </Card>
  );
}

function Profile() {
  const { user, setUser } = useDesk();
  const [name, setName] = useState(user.name || "");
  const save = async () => { try { const { data } = await api.put("/auth/profile", { name }); setUser((u) => ({ ...u, ...data })); toast.success("Name saved"); } catch (x) { toast.error(errText(x)); } };
  const resend = async () => { try { toast.success((await api.post("/auth/resend-verification")).data.message); } catch (x) { toast.error(errText(x)); } };
  return (
    <Card title="Your details" testid="profile-card">
      <div className="mb-2 flex items-end gap-2"><label className="block flex-1 text-[12px] text-slate-400">Name<Input value={name} onChange={(e) => setName(e.target.value)} data-testid="profile-name" className="mt-1 !py-1.5" /></label><Btn data-testid="profile-save" disabled={name.trim().length < 2 || name.trim() === (user.name || "")} onClick={save}>Save</Btn></div>
      <KV k="Username" v={user.username || "—"} testid="profile-username" /><KV k="Email" v={user.email} testid="profile-email" /><KV k="Role" v={user.role === "admin" ? "Administrator" : "User"} testid="profile-role" /><KV k="Member since" v={ist(user.created_at)} />
      {!user.email_verified && <div className="mt-2"><Btn tone="ghost" data-testid="resend-verification" onClick={resend}>Send the email check again</Btn></div>}
    </Card>
  );
}

function Devices({ rows, reload }) {
  const [all, setAll] = useState(false), others = rows.filter((d) => !d.current), list = all ? rows : rows.slice(0, 6);
  const end = async () => { try { const { data } = await api.post("/auth/sessions/end-others"); setToken(data.token); toast.success(data.message); reload(); } catch (x) { toast.error(errText(x)); } };
  return (
    <Card title="Where you are signed in" testid="devices-card" right={others.length > 0 && <Sure testid="end-others" label="Sign out the others" ask="Sign out every other device?" yes="Yes, sign out" onYes={end} />}>
      <ul className="divide-y divide-line/60">{list.map((d) => { const Icon = /iPhone|iPad|Android/.test(d.device) ? Smartphone : Laptop; return (
        <li key={d.device + d.ip} className="flex items-center gap-3 py-2.5 first:pt-0 last:pb-0"><Icon size={20} className={d.current ? "text-teal-300" : "text-slate-500"} aria-hidden="true" />
          <div className="min-w-0 flex-1"><div className="text-[13.5px] font-semibold text-slate-100">{d.device}{d.current && <span className="ml-2 text-[12px] font-normal text-teal-300">this device</span>}</div><div className="text-[12px] text-slate-500">address {d.ip || "unknown"}{d.sessions > 1 ? `, signed in ${d.sessions} times` : ""}</div></div><span className="shrink-0 text-right text-[12px] text-slate-400">{d.current ? "now" : ago(d.last)}</span></li>); })}</ul>
      {rows.length > 6 && <button type="button" onClick={() => setAll(!all)} className="mt-2 text-[12.5px] text-amber-300 hover:underline">{all ? "Show fewer" : `Show all ${rows.length}`}</button>}
      <p className="mt-3 border-t border-line pt-2.5 text-[12px] leading-snug text-slate-500">You do not know one of them? Sign out the others and then change your password. A device that is not used is signed out by itself after 7 days.</p>
    </Card>
  );
}

export default function Account() {
  const { data: a, reload } = useFetch("/auth/sessions", 60000);
  if (!a) return <div className="space-y-4"><PageHead title="Account Settings" /><div className="grid gap-4 lg:grid-cols-2"><Profile /><ChangePassword /></div></div>;
  const other = a.devices.filter((d) => !d.current).length, age = a.password_changed_at ? (Date.now() - Date.parse(a.password_changed_at)) / 86400e3 : null;
  const checks = [
    { name: "Two-factor sign-in", status: a.totp_enabled ? "OK" : "WARN", detail: a.totp_enabled ? `on, ${a.recovery_codes_left} recovery codes left` : "off: anyone with your password can come in" },
    { name: "Email address", status: a.email_verified ? "OK" : "WARN", detail: a.email_verified ? "checked: you can get a new password by email" : "not checked yet" },
    { name: "Password", status: age != null && age > 365 ? "WARN" : "OK", detail: age == null ? "never changed since the account was made" : `changed ${ago(a.password_changed_at)}` },
    { name: "Other devices", status: other > 5 ? "WARN" : "OK", detail: other ? `${other} signed in` : "none" }];
  const ok = checks.filter((c) => c.status === "OK").length, col = ok === 4 ? GOOD : WATCH;
  return (
    <div className="space-y-4" data-testid="account-page">
      <PageHead title="Account Settings" sub="Is your account safe, and where are you signed in." />
      <div className="grid items-start gap-4 lg:grid-cols-2">
        <div className="space-y-4"><Answer testid="account-answer" dial={<Dial value={ok} total={4} color={col} />} head={ok === 4 ? "Your account is well protected" : a.totp_enabled ? "One more look is worth it" : "Turn on two-factor sign-in"} sub={a.totp_enabled ? "Password and phone code are both needed to come in." : "Then a stolen password is not enough: your phone must give a code too. Real money stays locked without it."}><Checks rows={checks} /></Answer><Profile /></div>
        <div className="space-y-4"><Card title="Two-factor sign-in" testid="account-2fa"><TwoFactor bare />{!a.totp_enabled && <ol className="mt-3 list-decimal space-y-1 pl-5 text-[12.5px] leading-snug text-slate-400"><li>Install Google Authenticator or Microsoft Authenticator on your phone.</li><li>Press the button here and scan the square picture with that app.</li><li>Type the 6-digit code. Then write down the 8 recovery codes and keep them away from your phone.</li></ol>}</Card><Devices rows={a.devices} reload={reload} /><ChangePassword /></div>
      </div>
      {!a.devices.length && <Note>Devices appear after your next sign-in.</Note>}
    </div>
  );
}
