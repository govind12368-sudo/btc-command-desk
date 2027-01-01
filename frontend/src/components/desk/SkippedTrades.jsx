import React, { useState } from "react";
import { Card } from "@/components/desk/ui";
import { Btn } from "@/components/desk/forms";
import { n, signedUsd } from "@/lib/fmt";

// What the skipped trades of a strategy would have made (owner, 2 Jan 2027: "the site should still follow it in the background"). One card for every strategy; the page sizes the rows.
// A skipped trade is never a trade: it is in no total of this site. Admin only, because it shows why a trade was skipped.
//   rows   [{ key, reason, usd (final result or null), now (running result or null), cells: [...] }], newest first
//   heads  the titles of `cells`: [text, numeric?, title?]
//   groups [[reason, label]]; one tile each, and one for all of them
const tone = (v) => (v > 0 ? "text-teal-300" : v < 0 ? "text-red-300" : "text-slate-300");

function Tile({ label, value, sub, cls = "text-slate-50", testid }) {
  return (
    <div className="min-w-0 rounded-lg border border-line bg-panel2/60 px-3 py-2" data-testid={testid}>
      <div className="text-[13px] text-slate-300">{label}</div>
      <div className={`font-mono text-[17px] font-bold leading-snug ${cls}`}>{value}</div>
      <div className="text-[13px] text-slate-400">{sub}</div>
    </div>
  );
}

export default function SkippedTrades({ rows, heads, groups, sub, note, empty = "Nothing was skipped yet.", what = "trades", first = 10, testid = "skipped-trades" }) {
  const [all, setAll] = useState(false);
  const [only, setOnly] = useState("all");
  const sum = (xs) => xs.reduce((a, r) => a + r.usd, 0);
  const done = (rows || []).filter((r) => r.usd != null), net = sum(done);
  const tiles = groups.map(([k, label]) => { const g = done.filter((r) => r.reason === k); return { k, label, n: g.length, won: g.filter((r) => r.usd > 0).length, net: sum(g), worst: g.length ? Math.min(...g.map((r) => r.usd)) : 0 }; }).filter((g) => g.n);
  const list = (rows || []).filter((r) => only === "all" || r.reason === only), shown = all ? list : list.slice(0, first);
  const chip = (on) => `rounded border px-2 py-1 text-[13px] ${on ? "border-amber-400/60 bg-amber-500/15 text-amber-200" : "border-line2 text-slate-300 hover:text-white"}`;
  return (
    <Card title="Skipped trades: what they would have made" sub={sub} pad={false} testid={testid}>
      {!rows?.length ? <div className="p-4 text-[14px] text-slate-400">{empty}</div> : <>
        <div className="grid grid-cols-2 gap-2 p-3 sm:grid-cols-[repeat(auto-fit,minmax(165px,1fr))]">
          <Tile label={`All ${done.length} skipped ${what}`} value={signedUsd(net, 0)} cls={tone(net)} sub={net > 0 ? "missed by skipping" : net < 0 ? "loss avoided by skipping" : " "} testid={`${testid}-all`} />
          {tiles.map((g) => <Tile key={g.k} label={`${g.label}: ${g.n}`} value={signedUsd(g.net, 0)} cls={tone(g.net)} sub={`${g.won} would have won · worst ${signedUsd(g.worst, 0)}`} testid={`${testid}-${g.k}`} />)}
        </div>
        {tiles.length > 1 && <div className="flex flex-wrap gap-1.5 px-3 pb-2"><button type="button" className={chip(only === "all")} onClick={() => setOnly("all")}>All reasons</button>{tiles.map((g) => <button type="button" key={g.k} className={chip(only === g.k)} onClick={() => setOnly(g.k)}>{g.label}</button>)}</div>}
        <div className={`overflow-x-auto scroll-thin ${all ? "max-h-[520px] overflow-y-auto" : ""}`}><table className="desk-table">
          <thead><tr>{heads.map(([t, num, title], i) => <React.Fragment key={t}><th className={num ? "num" : ""} title={title}>{t}</th>{i === 0 && <th className="num">Would have made</th>}</React.Fragment>)}</tr></thead>
          <tbody>{shown.map((r) => <tr key={r.key} className={r.usd == null && r.now != null ? "bg-amber-500/5" : ""}>{r.cells.map((c, i) => <React.Fragment key={heads[i][0]}><td className={heads[i][1] ? "num whitespace-nowrap" : ""}>{c}</td>
            {i === 0 && <td className={`num whitespace-nowrap font-semibold ${tone(r.usd ?? r.now)}`}>{r.usd != null ? signedUsd(r.usd) : r.now != null ? <>{signedUsd(r.now)}<div className="text-[12px] font-normal text-amber-300">still running</div></> : "—"}</td>}</React.Fragment>)}</tr>)}</tbody>
        </table></div>
        <div className="flex flex-wrap items-center justify-between gap-3 p-3"><p className="max-w-[80ch] text-[13.5px] text-slate-400">{note}</p>
          {list.length > first && <Btn tone="ghost" onClick={() => setAll(!all)}>{all ? `Show the last ${first}` : `Show all ${n(list.length, 0)}`}</Btn>}</div></>}
    </Card>
  );
}
