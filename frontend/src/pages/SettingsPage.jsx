import React, { useEffect, useState } from "react";
import { ChevronDown } from "lucide-react";
import { toast } from "sonner";
import { api, errText } from "@/lib/api";
import { Card, PageHead, Empty, Note, Tabs } from "@/components/desk/ui";
import { Field, Input, Select, Btn } from "@/components/desk/forms";
import { AlertCenter } from "@/components/desk/Alerts";
import { PushCard } from "@/components/desk/Push";
import { SoundPicker } from "@/components/desk/SoundPicker";
import { FredKeyCard } from "@/components/desk/Intel2";

// Settings (owner, 25 Dec 2026). What the owner uses comes first: what he is told about, on which device and with which sound.
// The fifty numbers of the first signal model stay, behind their own tab, with a list of what changes before anything is saved.
const GROUPS = [
  ["Capital & risk", [["capital", "Capital (USD)"], ["risk_fraction", "Risk per trade (fraction of capital)"], ["max_order_notional", "Max order notional (USD)"], ["leverage_cap", "Leverage cap (×)"], ["daily_loss_limit", "Daily realized net-loss limit (USD)"], ["max_entries_per_day", "Max entries per IST day"], ["max_positions", "Max simultaneous positions"], ["journal_capacity", "Journal working capacity (open records)"]]],
  ["Costs & execution", [["fee_per_side", "Legacy flat fee per side for swing/planner (fraction, 0.00059 = 0.05% + GST)"], ["slippage_bps", "Slippage per side (bps)"], ["funding_bps", "Full-hold funding allowance (bps)"], ["max_spread_bps", "Max spread (bps)"], ["max_quote_age_sec", "Max retrieval/quote age (seconds)"]]],
  ["Strategies", [["scalp_stop", "Scalp stop distance (fraction)"], ["scalp_target_r", "Scalp gross target (R)"], ["swing_stop", "Swing stop distance (fraction)"], ["swing_target_r", "Swing gross target (R)"], ["min_scalp_volume_ratio", "Min scalp volume ratio"], ["swing_volume_ratio", "Min swing volume ratio"], ["close_extreme_atr", "Close-to-extreme tolerance (×ATR)"], ["min_candidate_checks", "Min candidate check count (of 12)"]]],
  ["Execution & fees (scalp limit plan)", [["fee_maker_per_side", "Maker fee per side incl. GST (0.000236 = 0.02% + 18%)"], ["fee_taker_per_side", "Taker fee per side incl. GST (0.00059 = 0.05% + 18%)"], ["scalp_entry_mode", "Scalp entry: 1 = post-only limit, 0 = market"], ["scalp_limit_offset_atr", "Limit price offset from close (×ATR, 0 = at close)"], ["scalp_limit_wait_bars", "Cancel limit if not filled after N completed 5m bars"], ["scalp_target_exit_limit", "Take-profit as limit order: 1 = yes, 0 = market"]]],
  ["Scalp V2 filters", [["scalp_min_net_r", "Scalp min net R after costs (F35)"], ["swing_min_net_r", "Swing min net R after costs (F35)"], ["scalp_confirm_signals", "Earlier same-direction setups required (0 = off)"], ["scalp_confirm_lookback_min", "Confirmation look-back (minutes)"], ["scalp_max_ext_atr", "Max close distance beyond EMA20 (×ATR, F36)"], ["max_open_model_signals", "Open model signals per strategy (0 = unlimited)"]]],
  ["Data pipeline", [["macro_score_max_age_h", "Macro series older than this scores neutral (h)"], ["snapshot_min_score", "Min |score| to record a validation snapshot"]]],
  ["News & events", [["critical_news_window_min", "Critical news block window (min)"], ["high_news_window_min", "High-impact review window (min)"], ["event_before_min", "Event block before (min)"], ["event_after_min", "Event block after (min)"]]],
  ["Source ages & macro", [["trades_book_age_min", "Trades/book max age (min)"], ["oi_funding_age_min", "OI/funding max age (min)"], ["tech_candle_age_min", "Technical candle max age (min)"], ["strict_macro_age_days", "Strict macro observation age (days)"], ["macro_meta_max_age_min", "Macro retrieval recency (min)"], ["usd_cap_h", "Broad USD age cap (h, max 264)"], ["y2_cap_h", "US 2Y age cap (h, max 120)"], ["brent_cap_h", "Brent age cap (h, max 240)"]]],
  ["Planner & requests", [["planner_hold_hours", "Planned hold (hours)"], ["planner_win_rate", "Assumed win rate"], ["upgrade_limit", "Max saved upgrade requests"], ["upgrade_chars", "Max prompt characters"]]],
];
GROUPS[8][1].push(["tranche_fractions.0", "Tranche 1 fraction"], ["tranche_fractions.1", "Tranche 2 fraction"], ["tranche_fractions.2", "Tranche 3 fraction"], ["atr_offsets.0", "ATR offset 1"], ["atr_offsets.1", "ATR offset 2"], ["atr_offsets.2", "ATR offset 3"]);
const LABEL = Object.fromEntries([...GROUPS.flatMap(([, f]) => f), ["macro_mode", "Macro freshness"], ["conviction_scaling", "Planner conviction scaling"]]);
const DRAFT = "vantage-settings-draft";
const readAt = (o, k) => { const [a, i] = k.split("."); return i === undefined ? o?.[a] : o?.[a]?.[Number(i)]; };
const same = (a, b) => (typeof a === "boolean" || typeof b === "boolean" ? !!a === !!b : a === b || (a !== "" && b !== "" && Number.isFinite(Number(a)) && Number(a) === Number(b)));
const KEYS = Object.keys(LABEL);
const show = (v) => (v === true ? "on" : v === false ? "off" : v === "" ? "empty" : String(v));

function Model() {
  const [srv, setSrv] = useState(null), [edit, setEdit] = useState({}), [err, setErr] = useState(null), [saving, setSaving] = useState(false), [q, setQ] = useState(""), [open, setOpen] = useState(null);
  const load = async () => { const { data } = await api.get("/settings"); setSrv(data); return data; };
  useEffect(() => { load().then(() => { try { const d = JSON.parse(localStorage.getItem(DRAFT) || "{}"); setEdit(Object.fromEntries(Object.entries(d).filter(([k]) => KEYS.includes(k)))); } catch (e) { /* no draft kept */ } }).catch((e) => setErr(errText(e))); }, []);
  if (!srv) return <Empty>{err || "Reading the settings…"}</Empty>;
  const val = (k) => (k in edit ? edit[k] : readAt(srv.values, k)), keep = (d) => { setEdit(d); try { localStorage.setItem(DRAFT, JSON.stringify(d)); } catch (e) { /* storage blocked: kept in memory */ } };
  const set = (k, v) => keep({ ...edit, [k]: v }), changed = KEYS.filter((k) => k in edit && !same(edit[k], readAt(srv.values, k))), own = KEYS.filter((k) => !same(readAt(srv.values, k), readAt(srv.defaults, k)));
  const save = async () => {
    const values = {};
    changed.forEach((k) => { const [a, i] = k.split("."); if (i === undefined) values[a] = edit[k]; else { values[a] = values[a] || [...srv.values[a]]; values[a][Number(i)] = edit[k]; } });
    setSaving(true); setErr(null);
    try { const { data } = await api.put("/settings", { version: srv.version, values }); setSrv({ ...srv, values: data.values, version: data.version }); keep({}); toast.success("Saved"); } catch (e) { setErr(errText(e)); } finally { setSaving(false); }
  };
  const find = q.trim().toLowerCase(), hit = ([k, l]) => !find || l.toLowerCase().includes(find) || k.includes(find);
  return (
    <div className="space-y-4">
      <Note tone="amber"><b>Leave these as they are unless you know why.</b> They belong to the first signal model. Flush Short is built on its signals, so a change here changes Flush Short's trades. One Trade Plan, Option Picks and Saturday Fly do not use them.</Note>
      <div className="flex flex-wrap items-center gap-3"><Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a setting" aria-label="Find a setting" className="!w-56 !py-1.5" /><span className="text-[12.5px] text-slate-400">{own.length ? `${own.length} differ from the standard value` : "All have their standard value"}</span></div>
      {err && <Note tone="red">Not saved: {err} <button type="button" className="ml-2 underline" data-testid="settings-reload" onClick={() => load().then(() => setErr(null))}>Read them again and keep my changes</button></Note>}
      {changed.length > 0 && <Card title={`${changed.length} ${changed.length === 1 ? "change" : "changes"}, not saved yet`} testid="settings-changes" right={<><Btn tone="ghost" onClick={() => keep({})}>Undo all</Btn><Btn data-testid="settings-save" disabled={saving} onClick={save}>{saving ? "Saving…" : "Save these changes"}</Btn></>}>
        <ul className="divide-y divide-line/60">{changed.map((k) => <li key={k} className="flex flex-wrap items-baseline justify-between gap-x-4 py-1.5 text-[12.5px]"><span className="text-slate-300">{LABEL[k]}</span><span className="font-mono text-slate-400">{show(readAt(srv.values, k))} to <b className="text-amber-300">{show(edit[k])}</b><button type="button" className="ml-3 font-sans text-[12px] text-slate-500 underline hover:text-slate-200" onClick={() => { const d = { ...edit }; delete d[k]; keep(d); }}>undo</button></span></li>)}</ul></Card>}
      <div className="space-y-2">{GROUPS.map(([g, fields]) => { const list = fields.filter(hit), isOpen = !!find || open === g, diff = fields.filter(([k]) => !same(val(k), readAt(srv.defaults, k))).length; if (!list.length) return null; return (
        <section key={g} className="desk-card"><button type="button" onClick={() => setOpen(open === g ? null : g)} aria-expanded={isOpen} className="flex w-full items-center justify-between gap-3 px-3 py-2.5 text-left"><span className="text-[13.5px] font-semibold text-slate-100">{g}</span><span className="flex items-center gap-3 text-[12px] text-slate-500">{diff ? <span className="text-amber-300">{diff} changed</span> : `${fields.length} settings`}<ChevronDown size={15} className={`transition-transform ${isOpen ? "rotate-180" : ""}`} aria-hidden="true" /></span></button>
          {isOpen && <div className="grid gap-3 border-t border-line p-3 sm:grid-cols-2 lg:grid-cols-3">{list.map(([k, label]) => <Field key={k} label={label} hint={!same(val(k), readAt(srv.defaults, k)) ? `standard ${show(readAt(srv.defaults, k))}` : null}><Input data-testid={`setting-${k}`} type="number" step="any" value={val(k) ?? ""} onChange={(e) => set(k, e.target.value)} /></Field>)}
            {g.startsWith("Source ages") && <Field label="How the age of US data is judged"><Select data-testid="setting-macro_mode" value={val("macro_mode")} onChange={(e) => set("macro_mode", e.target.value)} options={[{ value: "publication", label: "By its release dates" }, { value: "strict", label: "By its age only" }]} /></Field>}
            {g.startsWith("Planner") && <label className="flex items-center gap-2 self-end pb-1 text-[12.5px] text-slate-300"><input type="checkbox" className="accent-amber-500" data-testid="setting-conviction_scaling" checked={!!val("conviction_scaling")} onChange={(e) => set("conviction_scaling", e.target.checked)} /> Planner conviction scaling</label>}</div>}</section>); })}
        {find && !GROUPS.some(([, f]) => f.some(hit)) && <Empty>No setting has "{q}" in its name.</Empty>}</div>
      {own.length > 0 && <Btn tone="ghost" data-testid="settings-defaults" onClick={() => keep(Object.fromEntries(own.map((k) => [k, readAt(srv.defaults, k)])))}>Put all back to the standard values</Btn>}
    </div>
  );
}

export default function SettingsPage() {
  const [tab, setTab] = useState(window.location.hash === "#model" ? "model" : "alerts");
  return (
    <div className="space-y-4" data-testid="settings-page">
      <PageHead title="Settings" sub="What the site tells you, and how." right={<Tabs value={tab} onChange={setTab} testid="settings-tab" items={[["alerts", "Alerts"], ["phone", "Phone and sound"], ["key", "Data key"], ["model", "Old signal model"]]} />} />
      {tab === "alerts" && <AlertCenter />}
      {tab === "phone" && <><PushCard /><SoundPicker /></>}
      {tab === "key" && <FredKeyCard />}
      {tab === "model" && <Model />}
    </div>
  );
}
