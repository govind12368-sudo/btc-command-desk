import React, { useState } from "react";
import { toast } from "sonner";
import { useFetch } from "@/hooks/useFetch";
import { api, errText } from "@/lib/api";
import { Card, Chip, Note } from "./ui";
import { Btn } from "./forms";
import { Answer, Dial, GOOD, Sure, Switch, WATCH } from "./SysViz";
import { ist } from "@/lib/fmt";

const on = (s) => String(s || "").startsWith("configured");

function TelegramHelper() {
  const [chats, setChats] = useState(null);
  const find = async () => { try { setChats((await api.get("/alerts/telegram-chats")).data); } catch (e) { toast.error(errText(e)); } };
  return (
    <div className="mt-2">
      <Btn tone="ghost" data-testid="telegram-find-chat" onClick={find}>Find my Telegram chat ID</Btn>
      {chats && <p className="mt-1 font-mono text-[11px] text-slate-300">{Object.entries(chats.chats).map(([k, v]) => `${v}: ${k}`).join(" · ") || "No messages yet — send /start to your bot, then try again."}</p>}
    </div>
  );
}



const GROUPS = [
  { title: "Email (Gmail, free)", keys: ["SMTP_USER", "SMTP_PASSWORD", "ALERT_EMAIL"],
    help: <>Turn on 2-Step Verification in your Google account, then create an <a className="text-amber-300 underline" href="https://myaccount.google.com/apppasswords" target="_blank" rel="noreferrer">App Password</a> (16 letters) and paste it here — not your normal Gmail password.</> },
  { title: "Telegram (free)", keys: ["TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"],
    help: <>In Telegram, message <b>@BotFather</b> → /newbot → copy the token. Then send any message to your new bot, save the token, and press “Find my Telegram chat ID”.</> },
  { title: "Phone call via Telegram (free)", keys: ["CALLMEBOT_USER"],
    help: <>In Telegram, send /start to <b>@CallMeBot_txtbot</b>, then enter your Telegram @username. At most one call every 5 minutes.</> },
];
const PH = { SMTP_USER: "you@gmail.com", ALERT_EMAIL: "where alerts should go", TELEGRAM_CHAT_ID: "e.g. 123456789", CALLMEBOT_USER: "@yourname" };

function ChannelSetup({ onSaved }) {
  const { data, reload } = useFetch("/alerts/channels", 0);
  const [form, setForm] = useState({});
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false);
  if (!data) return null;
  const f = data.fields;
  const anySet = Object.values(f).some((x) => x.set);
  const val = (k) => (k in form ? form[k] : f[k].secret ? "" : f[k].value || "");
  const save = async () => {
    setBusy(true);
    try {
      await api.put("/alerts/channels", { values: form });
      setForm({}); reload(); onSaved();
      toast.success('Saved. Press "Send a test" to check it.');
    } catch (e) { toast.error(errText(e)); } finally { setBusy(false); }
  };
  return (
    <div className="desk-card" data-testid="channel-setup">
      <button className="flex w-full items-center justify-between px-4 py-3 text-left" onClick={() => setOpen(!open)} aria-expanded={open} data-testid="channel-setup-toggle">
        <span><span className="text-sm font-semibold text-slate-100">Where messages go</span>
          <span className="block text-[11.5px] text-slate-400">{anySet ? "Your email, Telegram and phone call. Open to change them." : "Add Gmail, Telegram or a phone call. Kept encrypted on your server."}</span></span>
        <span className="text-amber-300 text-sm">{open ? "Close" : "Open"}</span>
      </button>
      {open && (
        <div className="space-y-4 border-t border-line px-4 py-4">
          {GROUPS.map((g) => (
            <fieldset key={g.title}>
              <legend className="text-[13px] font-semibold text-slate-100">{g.title}</legend>
              <p className="mb-2 text-[11.5px] leading-relaxed text-slate-400">{g.help}</p>
              <div className="grid gap-2 sm:grid-cols-3">
                {g.keys.map((k) => (
                  <label key={k} className="block text-[11.5px] text-slate-400">
                    {f[k].label}{f[k].set && <span className="ml-1 text-teal-300">✓ saved{f[k].source === "server .env" ? " (server)" : ""}</span>}
                    <input data-testid={`ch-${k}`} type={f[k].secret ? "password" : "text"} autoComplete="off" value={val(k)}
                      placeholder={f[k].secret ? (f[k].set ? "saved — leave empty to keep" : "paste here") : PH[k] || ""}
                      onChange={(e) => setForm({ ...form, [k]: e.target.value })}
                      disabled={f[k].source === "server .env"}
                      className="mt-1 w-full rounded-md border border-line bg-chrome px-2.5 py-2 font-mono text-[12.5px] text-slate-100 outline-none focus:border-amber-400 disabled:opacity-50" />
                  </label>
                ))}
              </div>
              {g.keys.includes("TELEGRAM_CHAT_ID") && <TelegramHelper />}
            </fieldset>
          ))}
          <div className="flex flex-wrap items-center gap-2">
            <Btn data-testid="channel-save" disabled={busy || !Object.keys(form).length} onClick={save}>{busy ? "Saving…" : "Save channels"}</Btn>
            <span className="text-[11px] text-slate-500">Passwords and tokens are encrypted and never shown again.</span>
          </div>
        </div>
      )}
    </div>
  );
}

const CH = { email: "Email", telegram: "Telegram", call: "Phone call", sms: "SMS", daily_recap: "Daily recap, 8 PM" };
// A line of the message log in plain words.
const KIND = { solo: "One Trade Plan", optpicks: "Option Picks", fly: "Saturday Fly", site: "Something stopped", accounts: "New account", mtplan: "Market Plan (old)", "runs-entry": "Candle Runs opened", "runs-exit": "Candle Runs closed", "elite-entry": "Elite 4 Edge opened",
  "elite-exit": "Elite 4 Edge closed", "flush-entry": "Flush Short opened", "flush-exit": "Flush Short closed", "flush-not_filled": "Flush Short not filled" };

/** Settings, Alerts: is it on, by which way, about what, and what was sent (owner, 25 Dec 2026). */
export function AlertCenter() {
  const { data, reload } = useFetch("/alerts", 30000);
  const { data: src, reload: again } = useFetch("/alerts/sources", 0);
  const [confirm, setConfirm] = useState(""), [busy, setBusy] = useState(false), [all, setAll] = useState(false);
  if (!data || !src) return <Card title="Alerts"><p className="text-[13px] text-slate-400">Reading…</p></Card>;
  const m = data.mode, armed = m.effective_armed, email = on(data.email) && !!data.email_to;
  const ready = { email, telegram: on(data.telegram), sms: on(data.sms), call: on(data.call), daily_recap: email || on(data.telegram) };
  const run = async (f, ok) => { setBusy(true); try { const r = await f(); toast.success(typeof ok === "function" ? ok(r.data) : ok); setConfirm(""); reload(); again(); } catch (e) { toast.error(errText(e)); } finally { setBusy(false); } };
  const mode = (arm, channels, say) => run(() => api.put("/alerts/mode", { armed: arm, version: m.version, channels: channels || m.channels, confirm }), say);
  const ways = Object.keys(CH).filter((c) => c !== "daily_recap" && ready[c] && m.channels[c]).map((c) => CH[c].toLowerCase());
  const log = (data.log || []).slice(0, all ? 30 : 6);
  return (
    <>
      <div className="grid items-start gap-4 lg:grid-cols-2">
        <div className="space-y-4"><Answer testid="alert-mode" dial={<Dial value={armed ? "ON" : "OFF"} label={armed ? "alerts" : "nothing sent"} share={armed ? 1 : 0.001} color={armed && ways.length ? GOOD : WATCH} />} head={<span data-testid="alert-mode-state">{!armed ? "No alert is sent" : ways.length ? "You get alerts" : "On, but no way to reach you"}</span>}
          sub={!armed ? "Turn it on below. Until then each message is only written in the list." : ways.length ? `By ${ways.join(" and ")}${email && m.channels.email ? `, to ${data.email_to}` : ""}.` : "Set up email or Telegram below."} foot={armed && m.armed_at ? `On since ${ist(m.armed_at)}` : m.kill_switch ? "Turned off in the server's own settings" : undefined}>
          <ul className="space-y-2.5">{Object.keys(CH).filter((c) => c !== "sms" || ready.sms).map((c) => <li key={c} className="flex items-center justify-between gap-3" data-testid={`alert-ch-${c}`}><span className="text-[13px] text-slate-200">{CH[c]} {!ready[c] && <span className="text-[12px] text-slate-500">not set up</span>}</span><Switch label={CH[c]} on={!!m.channels[c] && ready[c]} disabled={busy || !ready[c]} onChange={(v) => mode(m.armed, { ...m.channels, [c]: v }, v ? `${CH[c]} is on` : `${CH[c]} is off`)} /></li>)}</ul>
          <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-line pt-3"><Btn tone="ghost" data-testid="alert-test" disabled={busy} onClick={() => run(() => api.post("/alerts/test"), (r) => `Test: email ${r.result}, Telegram ${r.telegram}`)}>Send a test</Btn>
            {armed ? <Sure testid="alert-disarm" label="Turn all alerts off" ask="Turn every alert off?" yes="Yes, turn off" onYes={() => mode(false, null, "Alerts are off")} /> : <><input data-testid="alert-arm-confirm" aria-label={`Type ${data.confirm_word} to turn alerts on`} value={confirm} onChange={(e) => setConfirm(e.target.value)} placeholder={`type ${data.confirm_word}`} disabled={m.kill_switch} className="w-28 rounded-sm border border-line bg-panel2 px-2 py-1 font-mono text-[12.5px] text-slate-100 outline-none focus:border-amber-500/70" />
              <Btn data-testid="alert-arm" disabled={busy || m.kill_switch || confirm.trim().toUpperCase() !== data.confirm_word} onClick={() => mode(true, null, "Alerts are on")}>Turn alerts on</Btn></>}</div>
        </Answer><RecapCard /></div>
        <Card title="What do you want to hear about?" testid="alert-sources"><ul className="divide-y divide-line/60">{src.sources.map((x) => <li key={x.key} className="flex items-center justify-between gap-4 py-2.5 first:pt-0 last:pb-0"><span className="min-w-0"><span className="block text-[13.5px] font-semibold text-slate-100">{x.name}</span><span className="block text-[12.5px] leading-snug text-slate-400">{x.what}</span></span>
          <Switch label={x.name} testid={`source-${x.key}`} on={x.on} disabled={busy} onChange={(v) => run(() => api.put("/alerts/sources", { values: { [x.key]: v } }), v ? `${x.name}: on` : `${x.name}: off`)} /></li>)}</ul></Card>
      </div>
      <ChannelSetup onSaved={reload} />
      <Card title="Last messages" testid="alert-log" right={(data.log || []).length > 6 && <button type="button" onClick={() => setAll(!all)} className="text-[12px] text-amber-300 hover:underline">{all ? "Show fewer" : `Show all ${data.log.length}`}</button>}>
        {!log.length ? <p className="text-[13px] text-slate-400">No message yet.</p> : <ul className="divide-y divide-line/60">{log.map((l) => { const r = String(l.result || ""), good = /sent$/.test(r) && !/not sent/.test(r), bad = /fail/.test(r); return <li key={l.id || l.at} className="flex items-center gap-3 py-2 text-[12.5px]"><i className={`h-2 w-2 shrink-0 rounded-full ${good ? "bg-teal-400" : bad ? "bg-red-400" : "bg-slate-500"}`} /><span className="min-w-0 flex-1 truncate text-slate-200">{l.subject || (l.test ? "Test" : KIND[l.kind] || l.kind || l.signal_id)}</span><span className="hidden truncate text-slate-500 sm:inline">{good ? "sent" : r}</span><span className="shrink-0 whitespace-nowrap text-slate-400">{ist(l.at).replace(/:\d\d IST/, "")}</span></li>; })}</ul>}
      </Card>
    </>
  );
}

function RecapCard() {
  const { data, reload } = useFetch("/summary", 60000);
  const [open, setOpen] = useState(false);
  const send = async () => { try { const { data: r } = await api.post("/summary/send-now"); toast.success(`Recap: email ${r.result.email}, Telegram ${r.result.telegram}`); reload(); } catch (e) { toast.error(errText(e)); } };
  return (
    <Card title="Daily recap" testid="daily-summary-card" right={<><Btn tone="ghost" onClick={() => setOpen(!open)}>{open ? "Hide" : "Look at today's"}</Btn><Btn tone="ghost" data-testid="summary-send-now" onClick={send}>Send now</Btn></>}>
      <p className="text-[13px] leading-snug text-slate-400">One message at 8 PM: what closed today, what is open, the month so far, and whether everything works. It goes out only when "Daily recap, 8 PM" is on.</p>
      {open && <pre className="mt-3 max-h-80 overflow-auto scroll-thin whitespace-pre-wrap rounded-sm border border-line bg-panel2 p-3 font-sans text-[12.5px] leading-relaxed text-slate-300" data-testid="summary-preview">{data?.preview || "Reading…"}</pre>}
    </Card>
  );
}

export function DeltaSyncCard({ isAdmin, onDone }) {
  const { data, reload } = useFetch("/delta-sync", 30000);
  const run = async () => {
    try { const { data: r } = await api.post("/delta-sync/run"); toast(r.status === "ok" ? `Delta sync ok: ${r.imported} new, ${r.updated} updated` : `Delta sync: ${r.error}`); reload(); onDone && onDone(); } catch (e) { toast.error(errText(e)); }
  };
  if (!data) return null;
  return (
    <Card title="Delta read-only fill import" sub={data.mode} testid="delta-sync-card" right={isAdmin && data.configured && <Btn data-testid="delta-sync-run" onClick={run}>Sync now</Btn>}>
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <Chip status={data.status === "ok" ? "PASS" : data.configured ? (data.status === "error" ? "BLOCKED" : "WAIT") : "UNAVAILABLE"} label={String(data.status).toUpperCase()} testid="delta-sync-status" />
        <span className="font-mono text-slate-400">last success {ist(data.last_success)} · raw fills {data.raw_fills} · new trades {data.imported} · updated {data.updated}</span>
      </div>
      {data.error && <Note tone="amber">{data.error}</Note>}
      <Note tone="plain">Runs every 5 minutes while the server runs. {data.server_ip_note} Imported trades keep their Delta fill IDs (no duplicates); once you edit an imported trade, sync stops overwriting it.</Note>
    </Card>
  );
}
