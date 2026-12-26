import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { Command } from "cmdk";
import { Search, RefreshCw, SlidersHorizontal, PanelLeftClose, RotateCw, Menu, CornerDownLeft } from "lucide-react";
import { useFetch } from "@/hooks/useFetch";
import { signedUsd } from "@/lib/fmt";

// The desk's finishing tools (owner, 23 Dec 2026: "smart view, easy to operate, a proper terminal"):
//   DeskLine    one line of status under the top bar on every page: market type, the next entries with a countdown, what is open, system health
//   CommandBar  Ctrl+K (or "/"): type a few letters, press Enter, you are on that page
//   BottomBar   on a phone: the four main pages and the menu under the thumb
// None of them decides or changes anything: they read what the pages already show and they navigate.

const lsGet = (k, d) => { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch (e) { return d; } };
const lsSet = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* storage blocked */ } };
export const IS_MAC = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform || "");
export const KEY_HINT = IS_MAC ? "⌘K" : "Ctrl K";

/** Time left to a moment, the way a desk says it: "2h 46m", "12m 05s", "45s". */
export const timeLeft = (sec) => {
  const s = Math.max(0, Math.round(sec)), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  if (s >= 86400) return `${Math.floor(s / 86400)}d ${Math.floor((s % 86400) / 3600)}h`;
  if (s >= 3600) return `${h}h ${String(m).padStart(2, "0")}m`;
  if (s >= 60) return `${m}m ${String(s % 60).padStart(2, "0")}s`;
  return `${s}s`;
};

const MARKET_TONE = { Up: "text-teal-300", Down: "text-red-300", Range: "text-sky-300" };

function Seg({ label, to, title, children, className = "", testid }) {
  const body = <><span className="text-slate-500">{label}</span>{children}</>;
  const cls = `flex h-full shrink-0 items-center gap-1.5 border-r border-line/70 px-3 ${to ? "hover:bg-raised/70" : ""} ${className}`;
  return to ? <Link to={to} title={title} className={cls} data-testid={testid}>{body}</Link> : <div title={title} className={cls} data-testid={testid}>{body}</div>;
}

/** The status line. Admin only (entry times and open trades are the admin's). Height 26 px, never wraps: on a narrow screen it scrolls sideways. */
export function DeskLine({ left }) {
  const { data: d, reload } = useFetch("/deskline", 30000, { topic: null });
  const skew = useRef(0);                       // server clock minus this device's clock, so a wrong device clock cannot make the countdown lie
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => { if (d?.server_ts) skew.current = d.server_ts - Date.now() / 1000; }, [d]);
  useEffect(() => { const i = setInterval(() => setNow(Date.now() / 1000 + skew.current), 1000); return () => clearInterval(i); }, []);
  const next = (d?.next || []).filter((x) => x.ts > now - 90);
  const due = next[0] && next[0].ts <= now;
  useEffect(() => { if (due) { const t = setTimeout(reload, 4000); return () => clearTimeout(t); } return undefined; }, [due, reload]);
  if (!d) return <div id="deskline" className="fixed right-0 top-[44px] z-30 h-[26px] border-b border-line bg-chrome/90" style={{ left: 0 }} />;
  const m = d.market || {}, h = d.health, open = d.open || [];
  const sick = h ? h.problems.length + h.late.length : 0;
  const entry = (x, first) => {
    const s = x.ts - now, soon = s <= 300;
    return (
      <Seg key={x.name + x.ts} label={first ? "Next" : "Then"} to={x.to} testid={first ? "deskline-next" : "deskline-then"} className={first ? "" : "hidden md:flex"}
        title={`${x.name}${x.what ? `: ${x.what}` : ""} · ${x.day} ${x.time} IST · paper`}>
        <span className="font-semibold text-slate-100">{x.name}</span>
        {x.what && <span className="hidden text-slate-400 xl:inline">{x.what}</span>}
        <span className="text-slate-300">{x.time}</span>
        <span className={`font-mono ${s <= 0 ? "text-amber-300" : soon ? "text-amber-300" : "text-slate-400"}`}>
          {s <= 0 ? "now" : `in ${timeLeft(s)}`}{first && soon && s > 0 && <span className="pulse-dot ml-1.5 inline-block h-1.5 w-1.5 rounded-full bg-amber-400 align-middle" />}
        </span>
      </Seg>
    );
  };
  return (
    <div id="deskline" data-testid="deskline" className="fixed right-0 top-[44px] z-30 flex h-[26px] items-stretch overflow-x-auto overflow-y-hidden whitespace-nowrap border-b border-line bg-chrome/95 text-[11.5px] backdrop-blur [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
      style={{ left: 0 }}>
      <style>{`@media (min-width:1024px){#deskline{left:${left}px !important}}`}</style>
      <Seg label="Market" to="/strategy-board" testid="deskline-market" title="BTC's move over the last 30 days decides the market type: Up above +5%, Down below −5%, Range between">
        <span className={`font-semibold ${MARKET_TONE[m.type] || "text-slate-300"}`}>{m.type || "—"}</span>
        {m.chg30 != null && <span className="font-mono text-slate-400">{m.chg30 >= 0 ? "+" : "−"}{Math.abs(m.chg30 * 100).toFixed(1)}%</span>}
      </Seg>
      {next.length ? next.slice(0, 2).map((x, i) => entry(x, i === 0)) : <Seg label="Next" to="/strategy-board"><span className="text-slate-400">nothing in the next 3 days</span></Seg>}
      <Seg label="Open" testid="deskline-open" title="Paper trades open now">
        {open.length ? open.map((o) => (
          <Link key={o.name} to={o.to} className="flex items-center gap-1 hover:underline">
            <span className="h-1.5 w-1.5 rounded-full bg-teal-400" /><span className="text-slate-100">{o.name}</span>
            {o.net != null && <span className={`font-mono ${o.net > 0 ? "text-teal-300" : o.net < 0 ? "text-red-300" : "text-slate-400"}`}>{signedUsd(o.net, 0)}</span>}
          </Link>
        )) : <span className="text-slate-400">no trade</span>}
      </Seg>
      {h && (
        <Seg label="System" to="/data-health" testid="deskline-system" className="border-r-0"
          title={sick ? `Look at: ${[...h.problems, ...h.late].join(", ")}` : h.waiting ? `${h.waiting} still starting after a restart` : "Every data feed and every bot loop is healthy"}>
          <span className={`h-1.5 w-1.5 rounded-full ${h.problems.length ? "bg-red-500" : sick || h.waiting ? "bg-amber-400" : "bg-teal-400"}`} />
          <span className={`font-mono ${h.problems.length ? "text-red-300" : sick ? "text-amber-300" : "text-slate-300"}`}>{h.ok}/{h.total}</span>
          <span className="hidden text-slate-400 sm:inline">{h.problems.length ? `${h.problems.length} down` : sick ? `${sick} late` : h.waiting ? "starting" : "healthy"}</span>
        </Seg>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- command bar
const RECENT = "vb-recent";
/** Remember the pages visited (latest first), for the command bar's "Recent" list. */
export function useRecent() {
  const loc = useLocation();
  useEffect(() => {
    const list = lsGet(RECENT, []).filter((p) => p !== loc.pathname);
    lsSet(RECENT, [loc.pathname, ...list].slice(0, 7));
  }, [loc.pathname]);
}

const typing = (el) => !!el && (["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName) || el.isContentEditable);

/** Opens with Ctrl+K / ⌘K anywhere, or "/" when not typing in a field. Returns [open, setOpen].
 *  Whatever had the keyboard before the bar opened gets it back when the bar closes without going anywhere. */
export function useCommandKey() {
  const [open, setRaw] = useState(false);
  const back = useRef(null);
  const setOpen = useCallback((v) => setRaw((cur) => {
    const nxt = typeof v === "function" ? v(cur) : v;
    if (nxt && !cur) back.current = document.activeElement;
    return nxt;
  }), []);
  useEffect(() => {
    if (open || !back.current) return;
    const el = back.current; back.current = null;
    if (el.isConnected && el !== document.body && el.focus) { try { el.focus(); } catch (e) { /* gone */ } }
  }, [open]);
  useEffect(() => {
    const onKey = (e) => {
      if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === "k") { e.preventDefault(); setOpen((v) => !v); }
      else if (e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey && !typing(document.activeElement)) { e.preventDefault(); setOpen(true); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [setOpen]);
  return [open, setOpen];
}

// Plain words people type for a page. Page names only: nothing here says how a strategy trades.
const WORDS = {
  "/": "home start overview today", "/strategy-board": "timetable next trade clock schedule", "/market": "price order book trades",
  "/news": "events calendar headlines", "/research": "tested ideas edge", "/option-picks": "options paper", "/saturday-sl2x": "saturday friday weekly options paper",
  "/solo-plan": "plan options paper", "/closing-bell": "signal options automation delta today", "/strategy-results": "backtest win ratio drawdown table", "/lot-calculator": "lots size contracts margin calculator",
  "/fund-manager": "fund capital allocation paper", "/auto-trade": "bot automation orders testnet", "/journal": "trades history log", "/data-health": "feeds status loops health",
  "/server": "cpu memory disk load", "/settings": "alerts email telegram sound", "/audit": "security two-factor 2fa checks", "/account": "password profile", "/users": "accounts people",
  "/real-account": "real fills tested", "/straddle-bot": "bot paper", "/option-bot": "bot automation orders testnet practice plan saturday fly", "/elite-4-edge": "futures paper", "/flush-short": "futures short paper",
};

/** How well a page or action answers what was typed: 0 = not at all. Plain rules a person can predict, no letter-skipping guesswork:
 *  the name starts with it (1) > a word of the name starts with it (0.9) > the name contains it (0.7) > one of its plain words does (0.5 / 0.3).
 *  Several words typed: every one must match. */
export const matchScore = (label, words, typed) => {
  const toks = String(typed || "").toLowerCase().trim().split(/\s+/).filter(Boolean);
  if (!toks.length) return 1;
  const l = label.toLowerCase(), lw = l.split(/[^a-z0-9]+/), kw = String(words || "").toLowerCase().split(/\s+/);
  let total = 0;
  for (const t of toks) {
    const s = l.startsWith(t) ? 1 : lw.some((w) => w.startsWith(t)) ? 0.9 : l.includes(t) ? 0.7 : kw.some((w) => w.startsWith(t)) ? 0.5 : kw.some((w) => w.includes(t)) ? 0.3 : 0;
    if (!s) return 0;
    total += s;
  }
  return total / toks.length;
};

const itemCls = "flex cursor-pointer items-center gap-2.5 rounded-sm px-2.5 py-[7px] text-[13px] text-slate-300 data-[selected=true]:bg-amber-500/[0.10] data-[selected=true]:text-amber-200";

/** groups: the viewer's own menu ([[group, [[path, label, Icon], ...]], ...]); actions: [{ label, hint, Icon, run }]. */
export function CommandBar({ open, onClose, groups, actions }) {
  const nav = useNavigate();
  const loc = useLocation();
  const [q, setQ] = useState("");
  useEffect(() => { if (open) setQ(""); }, [open]);
  const pages = useMemo(() => groups.flatMap(([g, items]) => items.map(([to, label, Icon]) => ({ to, label, Icon, group: g }))), [groups]);
  const recent = useMemo(() => (open ? lsGet(RECENT, []).filter((p) => p !== loc.pathname).map((p) => pages.find((x) => x.to === p)).filter(Boolean).slice(0, 4) : []), [open, pages, loc.pathname]);
  // What was typed decides the list, by matchScore: best first. (cmdk's own letter-skipping match put "Live Market" above "Lot Calculator" for "lot".)
  const found = useMemo(() => {
    if (!q.trim()) return null;
    const rows = [...pages.map((x) => ({ ...x, s: matchScore(x.label, `${x.group} ${WORDS[x.to] || ""}`, q) })), ...actions.map((a) => ({ ...a, s: matchScore(a.label, a.words, q) * 0.95 }))];
    return rows.filter((r) => r.s > 0).map((r, i) => ({ ...r, i })).sort((a, b) => b.s - a.s || a.i - b.i);
  }, [q, pages, actions]);
  if (!open) return null;
  const go = (to) => { onClose(); nav(to); };
  const page = (x, prefix = "") => (
    <Command.Item key={prefix + x.to} value={`${prefix}${x.to}`} onSelect={() => go(x.to)} className={itemCls}>
      <x.Icon size={15} className="shrink-0 text-slate-500" /><span className="truncate">{x.label}</span>
      {found && <span className="ml-2 hidden font-mono text-[10.5px] text-slate-600 sm:inline">{x.group}</span>}
      {x.to === loc.pathname && <span className="ml-auto font-mono text-[10.5px] text-slate-500">you are here</span>}
    </Command.Item>
  );
  const action = (a) => (
    <Command.Item key={a.label} value={`do ${a.label}`} onSelect={() => { onClose(); a.run(); }} className={itemCls}>
      <a.Icon size={15} className="shrink-0 text-slate-500" /><span className="truncate">{a.label}</span>
      {a.hint && <span className="ml-auto font-mono text-[10.5px] text-slate-500">{a.hint}</span>}
    </Command.Item>
  );
  const heading = "[&_[cmdk-group-heading]]:px-2.5 [&_[cmdk-group-heading]]:pb-1 [&_[cmdk-group-heading]]:pt-2 [&_[cmdk-group-heading]]:font-mono [&_[cmdk-group-heading]]:text-[10px] [&_[cmdk-group-heading]]:text-slate-500";
  return (
    <div className="fixed inset-0 z-[70] flex items-start justify-center px-3 pt-[9vh]" data-testid="command-bar" role="dialog" aria-modal="true" aria-label="Go to a page">
      <div className="absolute inset-0 bg-black/60" onClick={onClose} />
      <Command label="Go to a page" loop shouldFilter={false} className="menu-pop relative w-full max-w-[560px] overflow-hidden rounded-sm border border-line2 bg-chrome shadow-2xl"
        onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); onClose(); } }}>
        <div className="flex items-center gap-2 border-b border-line px-3">
          <Search size={15} className="shrink-0 text-slate-500" />
          <Command.Input autoFocus value={q} onValueChange={setQ} placeholder="Go to a page, or type what you want to do" data-testid="command-input"
            className="h-11 w-full bg-transparent text-[14px] text-slate-100 outline-none placeholder:text-slate-500" />
          <kbd className="hidden shrink-0 rounded-sm border border-line px-1.5 py-px font-mono text-[10px] text-slate-500 sm:inline">Esc</kbd>
        </div>
        <Command.List className="max-h-[58vh] overflow-y-auto scroll-thin p-1.5">
          {found ? (
            found.length ? found.map((r) => (r.to ? page(r) : action(r))) : <div className="px-3 py-6 text-center text-[13px] text-slate-500" data-testid="command-empty">No page or action matches “{q}”.</div>
          ) : (
            <>
              {recent.length > 0 && <Command.Group heading="Recent" className={heading}>{recent.map((x) => page(x, "recent "))}</Command.Group>}
              {groups.map(([g, items]) => (
                <Command.Group key={g} heading={g} className={heading}>{items.map(([to, label, Icon]) => page({ to, label, Icon, group: g }))}</Command.Group>
              ))}
              <Command.Group heading="Do" className={heading}>{actions.map(action)}</Command.Group>
            </>
          )}
        </Command.List>
        <div className="flex items-center justify-between border-t border-line px-3 py-1.5 font-mono text-[10.5px] text-slate-500">
          <span>↑ ↓ to move</span><span className="flex items-center gap-1"><CornerDownLeft size={11} /> to open</span><span>{KEY_HINT} or / opens this anywhere</span>
        </div>
      </Command>
    </div>
  );
}

/** The search field at the top of the side menu (and the icon in the top bar on a phone). */
export function CommandButton({ onClick, rail, compact }) {
  if (compact) return <button onClick={onClick} data-testid="command-open" aria-label="Go to a page" title={`Go to a page (${KEY_HINT})`} className="rounded-sm border border-line p-1 text-slate-400 hover:border-line2 hover:text-slate-100"><Search size={13} /></button>;
  if (rail) return <button onClick={onClick} data-testid="command-open" aria-label="Go to a page" title={`Go to a page (${KEY_HINT})`} className="mx-auto my-1.5 grid h-7 w-9 place-items-center rounded-sm border border-line text-slate-400 hover:border-line2 hover:text-slate-100"><Search size={14} /></button>;
  return (
    <button onClick={onClick} data-testid="command-open" className="mx-2 mb-0.5 mt-2 flex h-[28px] w-[calc(100%-16px)] items-center gap-2 rounded-sm border border-line bg-base/60 px-2 text-[12.5px] text-slate-500 hover:border-line2 hover:text-slate-300">
      <Search size={13} /><span>Go to…</span><kbd className="ml-auto font-mono text-[10px] text-slate-500">{KEY_HINT}</kbd>
    </button>
  );
}

export const COMMAND_ICONS = { RefreshCw, SlidersHorizontal, PanelLeftClose, RotateCw };

// ---------------------------------------------------------------- phone bottom bar
const SHORT = { "/": "Dashboard", "/strategy-board": "Board", "/option-picks": "Picks", "/solo-plan": "Plan", "/saturday-sl2x": "Saturday", "/market": "Market", "/fund-manager": "Fund", "/research": "Research" };
const WANT = ["/", "/strategy-board", "/option-picks", "/solo-plan", "/saturday-sl2x", "/market", "/fund-manager", "/research"];

/** Below 1024 px: the first four of the main pages this viewer can open, then the menu. Hidden pages never show here. */
export function BottomBar({ groups, onMenu }) {
  const pages = useMemo(() => {
    const all = new Map(groups.flatMap(([, items]) => items.map(([to, label, Icon]) => [to, { to, label, Icon }])));
    return WANT.filter((p) => all.has(p)).slice(0, 4).map((p) => all.get(p));
  }, [groups]);
  const tab = "flex h-full flex-col items-center justify-center gap-[3px] text-[10.5px]";
  return (
    <nav data-testid="bottom-bar" aria-label="Main pages" className="fixed inset-x-0 bottom-0 z-40 border-t border-line bg-chrome/95 backdrop-blur lg:hidden" style={{ paddingBottom: "env(safe-area-inset-bottom)" }}>
      <div className="grid h-[52px]" style={{ gridTemplateColumns: `repeat(${pages.length + 1}, minmax(0, 1fr))` }}>
        {pages.map(({ to, Icon }) => (
          <NavLink key={to} to={to} end={to === "/"} className={({ isActive }) => `${tab} ${isActive ? "border-t-2 border-amber-400 text-amber-300" : "border-t-2 border-transparent text-slate-400"}`}>
            <Icon size={18} /><span>{SHORT[to]}</span>
          </NavLink>
        ))}
        <button type="button" onClick={onMenu} data-testid="bottom-menu" className={`${tab} border-t-2 border-transparent text-slate-400`}><Menu size={18} /><span>Menu</span></button>
      </div>
    </nav>
  );
}
