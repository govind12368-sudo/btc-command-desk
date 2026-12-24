import React from "react";
import { Activity, BookOpen, FlaskConical, Newspaper } from "lucide-react";
import { Link } from "react-router-dom";
import { APP_NAME } from "@/config/brand";

// Plain words about the site, under the sign-in form: for a first-time visitor, and the only text a search engine can read about us (owner, 24 Dec 2026:
// people who search mybtcpartner.in must find the site). Public page: no strategy name, rule or result here.
const PARTS = [[Activity, "Live Bitcoin market", "BTC price, trend and market mood on one screen, updated through the day."],
  [Newspaper, "News and events", "The news and economic dates that can move Bitcoin, such as US inflation data and central bank meetings."],
  [FlaskConical, "Tested strategies", "Ideas are checked on years of real Bitcoin prices with all costs. Wins and losses are both shown."],
  [BookOpen, "Trade journal", "See how each idea does day after day, and learn from the results."]];
const ASK = [["Is it free?", "Yes. There is no fee, no subscription and nothing to buy."],
  ["Does it give investment advice?", "No. It is for learning only. We are not registered with SEBI, and trading involves risk of loss."],
  ["How do I join?", "Create an account with your email. A new account may need approval before the first sign-in."],
  ["Who made it?", "My BTC Partner is designed and developed by Govind Bhendegawe."]];

export default function About({ light }) {
  const strong = light ? "text-slate-900" : "text-slate-50", soft = light ? "text-slate-600" : "text-slate-400", line = light ? "border-slate-200" : "border-line", gold = light ? "text-amber-700" : "text-amber-300";
  return (
    <section data-testid="about-site" className={`relative z-10 mx-auto mt-10 max-w-[1560px] border-t px-4 pt-10 sm:px-8 lg:mt-14 xl:px-12 ${line}`}>
      <h2 className={`text-[24px] font-bold tracking-tight sm:text-[30px] ${strong}`}>What is {APP_NAME}?</h2>
      <p className={`mt-3 max-w-[72ch] text-[15px] leading-relaxed sm:text-[16.5px] ${soft}`}>
        {APP_NAME} (<span className={gold}>mybtcpartner.in</span>) is a free website for studying Bitcoin. It brings the live BTC market, the news and tested strategies together in one place, in simple words.
      </p>
      <div className="mt-7 grid gap-x-10 gap-y-6 sm:grid-cols-2 lg:grid-cols-4">
        {PARTS.map(([Icon, t, s]) => (
          <div key={t}><Icon size={20} className={gold} aria-hidden="true" /><h3 className={`mt-2 text-[16px] font-semibold ${strong}`}>{t}</h3><p className={`mt-1 text-[14px] leading-relaxed ${soft}`}>{s}</p></div>))}
      </div>
      <h2 className={`mt-10 text-[20px] font-bold tracking-tight ${strong}`}>Common questions</h2>
      <dl className="mt-4 grid gap-x-10 gap-y-5 sm:grid-cols-2">
        {ASK.map(([q, a]) => <div key={q}><dt className={`text-[15px] font-semibold ${strong}`}>{q}</dt><dd className={`mt-1 text-[14px] leading-relaxed ${soft}`}>{a}</dd></div>)}
      </dl>
      <p className="mt-7 text-[14px]"><Link to="/register" data-testid="about-register" className={`font-semibold underline-offset-4 hover:underline ${gold}`}>Create a free account</Link></p>
    </section>
  );
}
