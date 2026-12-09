import React from "react";
import { n } from "@/lib/fmt";

// Market-Type Plan premium sign (owner, 9 Dec 2026). The server works it out (backend/mtplan.py premium_sign): the premium's implied
// volatility to the 17:30 IST expiry, its band in that market, and GREEN or RED. A sign only: the plan still takes every trade.
const usd = (v, d = 0) => (v == null ? "—" : `${v < 0 ? "−" : ""}$${n(Math.abs(v), d)}`);
const STYLE = {
  red: { box: "border-red-400/70 bg-red-500/10", text: "text-red-300", dot: "bg-red-400", pill: "border-red-400/60 bg-red-500/15 text-red-200" },
  green: { box: "border-teal-400/70 bg-teal-500/10", text: "text-teal-300", dot: "bg-teal-400", pill: "border-teal-400/60 bg-teal-500/15 text-teal-200" },
};

/** Small pill for tables: dot, band and IV. */
export function SignPill({ s }) {
  if (!s || !s.ok) return <span className="text-slate-500">—</span>;
  const st = STYLE[s.color] || STYLE.green;
  return (
    <span className={`inline-flex items-center gap-1 whitespace-nowrap rounded-sm border px-1.5 py-0.5 font-mono text-[10.5px] ${st.pill}`} title={`${s.title}. ${s.text}`}>
      <span className={`h-2 w-2 rounded-full ${st.dot}`} />{s.color === "red" ? "RED" : "GREEN"} · {s.band} {n(s.iv * 100, 1)}%
    </span>
  );
}

/** The full sign: colour, band, premium and IV together, where it turns red right now, and the band's backtest record. */
export function PremiumSign({ s, label, testid }) {
  if (!s) return null;
  if (!s.ok) return <div className="rounded-lg border border-line2 px-3 py-2 text-[12px] text-slate-400" data-testid={testid}>{label ? `${label}: ` : ""}premium sign not available ({s.why}).</div>;
  const st = STYLE[s.color] || STYLE.green;
  const b = s.bt || {};
  const legs = (s.premiums || []).length > 1 ? ` (put ${usd(s.premiums[0], 1)} + call ${usd(s.premiums[1], 1)})` : "";
  return (
    <div className={`rounded-lg border-2 px-3 py-2 ${st.box}`} data-testid={testid}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className={`flex items-center gap-2 font-mono text-[13px] font-bold ${st.text}`}>
          <span className={`h-3 w-3 rounded-full ${st.dot}`} />{label ? `${label} · ` : ""}{s.title}
        </div>
        <div className="font-mono text-[12px] text-slate-200">premium {usd(s.premium, 1)} per BTC{legs} · IV {n(s.iv * 100, 1)}%{s.hours_left != null ? ` · ${n(s.hours_left, 1)} h to expiry` : ""}</div>
      </div>
      <div className="mt-1 text-[12px] leading-snug text-slate-300">{s.text}</div>
      <div className="mt-1 text-[11.5px] leading-snug text-slate-400">
        {s.market} market · <b className="text-red-300">RED</b> when {s.red_when} · bands: cheap below {n(s.levels.cheap * 100, 1)}% (${n(s.prem_levels.cheap, 1)}), rich above {n(s.levels.rich * 100, 1)}% (${n(s.prem_levels.rich, 1)}).
      </div>
      <div className="mt-0.5 text-[11px] text-slate-500">
        Backtest of this band: {b.trades} trades, {n(b.win * 100, 1)}% wins, net {usd(b.net)}, worst {usd(b.worst)}, {b.losses} losses ({b.size}).
      </div>
    </div>
  );
}

/** The nine bands as in the owner's table: market, band, IV range, sign, backtest. */
export function BandsTable({ t }) {
  if (!t?.rows) return null;
  return (
    <div className="overflow-x-auto scroll-thin"><table className="desk-table">
      <thead><tr><th>Market</th><th>Premium</th><th>Implied vol</th><th>Sign</th><th className="num">Trades</th><th className="num">Win %</th><th className="num">Net $</th><th className="num">Worst $</th><th className="num">Losses</th></tr></thead>
      <tbody>{t.rows.map((r) => {
        const st = STYLE[r.color];
        return (
          <tr key={`${r.market}-${r.band}`}><td className="font-semibold">{r.market}</td><td className="font-semibold">{r.band}</td><td className="whitespace-nowrap">{r.iv}</td>
            <td><span className={`inline-flex items-center gap-1 rounded-sm border px-1.5 py-0.5 font-mono text-[10.5px] ${st.pill}`}><span className={`h-2 w-2 rounded-full ${st.dot}`} />{r.color === "red" ? "RED" : "GREEN"}</span></td>
            <td className="num">{r.trades}</td><td className="num">{n(r.win * 100, 1)}%</td><td className={`num ${r.net < 0 ? "text-red-300" : "text-teal-300"}`}>{usd(r.net)}</td>
            <td className={`num ${r.worst < 0 ? "text-red-300" : ""}`}>{usd(r.worst)}</td><td className="num">{r.losses}</td></tr>);
      })}</tbody>
    </table></div>
  );
}
