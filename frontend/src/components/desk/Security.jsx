import React, { useState } from "react";
import { toast } from "sonner";
import { useFetch } from "@/hooks/useFetch";
import { api, errText } from "@/lib/api";
import { useDesk } from "@/context/DeskContext";
import { Card, Chip, Note } from "./ui";
import { Btn, Input } from "./forms";
import { ist } from "@/lib/fmt";

export function TwoFactor({ bare }) {
  const { data, reload } = useFetch("/auth/2fa", 0);
  const { refreshUser } = useDesk();
  const [setup, setSetup] = useState(null);
  const [code, setCode] = useState("");
  const [codes, setCodes] = useState(null);
  const [off, setOff] = useState({ password: "", code: "" });
  const start = async () => { try { setSetup((await api.post("/auth/2fa/setup")).data); setCodes(null); } catch (e) { toast.error(errText(e)); } };
  const enable = async () => {
    try { const { data: r } = await api.post("/auth/2fa/enable", { code }); setCodes(r.recovery_codes); setSetup(null); setCode(""); toast.success("Two-factor sign-in is on"); reload(); refreshUser && refreshUser(); }
    catch (e) { toast.error(errText(e)); }
  };
  const disable = async () => {
    if (!window.confirm("Turn off two-factor sign-in for the admin account?")) return;
    try { await api.post("/auth/2fa/disable", off); setOff({ password: "", code: "" }); toast("Two-factor sign-in is off"); reload(); refreshUser && refreshUser(); }
    catch (e) { toast.error(errText(e)); }
  };
  if (!data) return null;
  return (
    <div data-testid="twofa-card">
      <div className="flex items-center gap-2">{bare ? <span className="text-[13px] text-slate-300">Now</span> : <span className="font-semibold">Two-factor sign-in</span>}<Chip status={data.enabled ? "PASS" : "FAIL"} label={data.enabled ? "ON" : "OFF"} testid="twofa-status" /></div>
      {codes && (
        <div className="mt-3 rounded border border-amber-500/40 bg-amber-500/10 p-3" data-testid="twofa-recovery-codes">
          <p className="text-sm text-amber-200">Save these 8 recovery codes somewhere safe and offline. Each works once if you lose your phone. They will not be shown again.</p>
          <div className="mt-2 grid grid-cols-2 gap-1 font-mono text-sm sm:grid-cols-4">{codes.map((c) => <span key={c}>{c}</span>)}</div>
        </div>
      )}
      {!data.enabled && !setup && <div className="mt-3"><Btn data-testid="twofa-start" onClick={start}>Set up two-factor sign-in</Btn></div>}
      {!data.enabled && setup && (
        <div className="mt-3 grid gap-4 md:grid-cols-[220px_1fr]">
          <div className="rounded bg-white p-2" data-testid="twofa-qr" dangerouslySetInnerHTML={{ __html: setup.qr_svg }} />
          <div className="space-y-2 text-sm">
            <p>{setup.note}</p>
            <p className="font-mono text-xs break-all">Secret: {setup.secret}</p>
            <div className="flex gap-2 items-end"><div className="w-40"><Input data-testid="twofa-code" value={code} onChange={(e) => setCode(e.target.value)} placeholder="6-digit code" /></div><Btn data-testid="twofa-enable" onClick={enable}>Turn on</Btn></div>
          </div>
        </div>
      )}
      {data.enabled && (
        <div className="mt-3 space-y-2 text-sm">
          <p className="text-slate-400">Recovery codes left: {data.recovery_codes_left}</p>
          <div className="flex flex-wrap gap-2 items-end">
            <div className="w-48"><Input type="password" placeholder="Admin password" value={off.password} onChange={(e) => setOff({ ...off, password: e.target.value })} /></div>
            <div className="w-40"><Input placeholder="Current code" value={off.code} onChange={(e) => setOff({ ...off, code: e.target.value })} /></div>
            <Btn tone="red" data-testid="twofa-disable" onClick={disable}>Turn off</Btn>
          </div>
        </div>
      )}
    </div>
  );
}

// What the log's words mean, for the list below. An unknown word is shown as it is.
export const WORD = { login_ok: "Signed in", login_failed: "Wrong password or name", logout: "Signed out", register: "New account asked for", user_approved: "Account approved", option_picks_sizing: "Option Picks size changed", satpaper_settings: "Saturday Fly settings changed",
  autotrade_mode: "Auto-Trade mode changed", optbot: "Option Bot button", source_download: "Site code downloaded", refresh_token_reuse: "Old session used again: all sessions ended", password_changed: "Password changed", "2fa_enabled": "Two-factor turned on", "2fa_disabled": "Two-factor turned off", "2fa_enable_failed": "Wrong code while turning two-factor on", "2fa_disable_failed": "Wrong code while turning two-factor off",
  login_2fa_failed: "Wrong two-factor code", login_blocked_ip: "Sign-in blocked: too many tries", recovery_code_used: "Recovery code used", password_reset: "Password reset", broker_key_saved: "Delta key saved", broker_key_removed: "Delta key removed", autotrade_settings: "Auto-Trade settings changed",
  fund_control: "Fund Manager button", fund_settings: "Fund Manager settings changed", solo_settings: "One Trade Plan settings changed", settings_changed: "Settings changed", straddle_mode: "Order bot mode changed", straddle_settings: "Order bot settings changed", straddle_control: "Order bot button", straddle_check: "Order bot test",
  push_subscribe: "Phone alerts turned on", alerts_armed: "Alerts turned on", alert_channels_updated: "Alert channels changed", export: "Data exported", ui_hidden_global: "Menu changed",
  alert_sources: "Alert switches changed", sessions_ended: "Other devices signed out", user_signed_out: "User signed out", user_disabled: "Account deactivated", user_active: "Account activated again", alerts_disarmed: "Alerts turned off" };

function Events() {
  const [all, setAll] = useState(false), [other, setOther] = useState(false);
  const { data } = useFetch("/security/events?limit=200", 30000);
  const every = data?.events || [], list = other ? every.filter((e) => e.kind !== "login_ok") : every, rows = all ? list : list.slice(0, 8);
  return (
    <div data-testid="security-events">
      <div className="flex flex-wrap items-center justify-between gap-2"><span className="font-semibold">What happened <span className="text-xs font-normal text-slate-500">kept {data?.retention_days ?? 90} days</span></span>
        <label className="flex cursor-pointer items-center gap-2 text-[12.5px] text-slate-400"><input type="checkbox" checked={other} onChange={(e) => setOther(e.target.checked)} className="accent-amber-500" /> without normal sign-ins</label></div>
      {(data?.config_warnings || []).map((w, i) => <div key={i} className="mt-2"><Note tone="amber">{w}</Note></div>)}
      <div className={`mt-2 overflow-x-auto scroll-thin ${all ? "max-h-96 overflow-y-auto" : ""}`}><table className="desk-table">
        <thead><tr><th>Time (IST)</th><th>What</th><th>Who</th><th>Address</th><th>Detail</th></tr></thead>
        <tbody>{rows.map((e) => (
          <tr key={e.id}><td className="whitespace-nowrap font-mono text-[11px]">{ist(e.at)}</td><td className={`whitespace-nowrap text-[12.5px] ${e.ok ? "text-slate-200" : "font-semibold text-amber-300"}`}>{WORD[e.kind] || e.kind}</td><td className="font-mono text-[11px]">{e.user || "—"}</td><td className="font-mono text-[11px]">{e.ip || "—"}</td><td className="text-[11px] text-slate-400">{e.detail || ""}</td></tr>
        ))}</tbody>
      </table></div>
      {list.length > 8 && <button type="button" onClick={() => setAll(!all)} className="mt-2 text-[12.5px] text-amber-300 hover:underline">{all ? "Show fewer" : `Show all ${list.length}`}</button>}
    </div>
  );
}

export function SecurityCard({ checks }) {
  return (
    <Card title="Security" testid="security-card">
      <div className="space-y-6">{checks}<TwoFactor /><Events /></div>
    </Card>
  );
}
