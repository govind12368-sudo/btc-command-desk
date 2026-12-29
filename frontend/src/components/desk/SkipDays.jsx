import React, { useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { Card } from "@/components/desk/ui";
import { Btn } from "@/components/desk/forms";
import { dmy, n, signedUsd } from "@/lib/fmt";

// Option Picks: why the last days were skipped, and what trading them would have made (owner, 29 Dec 2026). The server judges every day with the rule itself (backend/skipdays.py). Admin only.
const tone = (v) => (v > 0 ? "text-teal-300" : v < 0 ? "text-red-300" : "text-slate-300");
const CALL = { TRADE: ["Trade", "text-teal-300"], SKIP: ["Skip", "text-red-300"], STOPPED: ["Sale stopped at 17:03", "text-amber-300"], "NO CALL": ["No call", "text-amber-300"] };
const usd = (v) => (v == null ? "—" : `$${n(v, 1)}`);

export default function SkipDays() {
  const { data: d } = useFetch("/skip-days", 60000, { topic: null });
  const [all, setAll] = useState(false);
  if (!d?.summary) return null;
  const s = d.summary, days = all ? d.days : d.days.slice(0, 7);
  const rows = [["Traded", s.traded, `${n(s.traded.month, 0)} (${s.fewest} to ${s.most})`], ["Skipped", s.skipped, n(s.skipped.month, 0)], [`One side under $${n(s.small_usd, 0)}`, s.small, n(s.small.month, 0)]];
  return (
    <Card title="Skipped days: why, and what they would have made" sub={`at your size, $${n(d.capital, 0)} at ${n(d.leverage, 0)}x, after fees`} testid="skip-days">
      <div className="overflow-x-auto scroll-thin"><table className="desk-table"><thead><tr><th>Backtest, {n(s.all.days, 0)} days</th><th className="num">Days</th><th className="num">Share</th><th className="num">Days a month</th><th className="num">Won</th><th className="num">Result if traded</th></tr></thead>
        <tbody>{rows.map(([t, x, m]) => <tr key={t}><td className="font-semibold text-slate-100">{t}</td><td className="num">{n(x.days, 0)}</td><td className="num">{n(x.share * 100, 0)}%</td><td className="num">{m}</td><td className="num">{n(x.won * 100, 0)}%</td><td className={`num font-semibold ${tone(x.net)}`}>{signedUsd(x.net, 0)}</td></tr>)}</tbody></table></div>
      <div className="mt-4 overflow-x-auto scroll-thin"><table className="desk-table"><thead><tr><th>Last days</th><th>Decision</th><th className="num">Result if traded</th><th className="num">Put price</th><th className="num">Call price</th><th>Why skipped</th></tr></thead>
        <tbody>{days.map((r) => (
          <tr key={r.day}><td className="whitespace-nowrap font-mono">{dmy(r.day)}</td><td className={`whitespace-nowrap font-semibold ${CALL[r.call][1]}`}>{CALL[r.call][0]}</td><td className={`num font-semibold ${tone(r.net)}`}>{r.net == null ? "—" : signedUsd(r.net)}</td><td className="num">{usd(r.put)}</td><td className="num">{usd(r.call_price)}</td>
            <td className="min-w-[17rem] whitespace-normal text-[13.5px] text-slate-200">{r.why.length ? r.why.map((w) => <div key={w.key}>{w.label}: <b className="font-mono text-red-300">{w.now}</b> {w.need !== "Yes" && <span className="text-slate-400">needs {w.need}</span>}</div>) : r.note || "—"}</td>
          </tr>))}</tbody></table></div>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-3"><p className="text-[13.5px] text-slate-400">A single skipped day can win. Together they lose, that is why the rule skips them. Days up to {dmy(s.to)} are from the backtest, later days from the live prices.</p>
        <Btn tone="ghost" onClick={() => setAll(!all)}>{all ? "Show 7 days" : `Show ${d.days.length} days`}</Btn></div>
    </Card>
  );
}
