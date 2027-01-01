import React, { Suspense, lazy, useEffect } from "react";
import { installAlertSound } from "@/lib/sound";
import { BrowserRouter, Routes, Route, Navigate, useLocation } from "react-router-dom";
import { Toaster } from "sonner";
import { DeskProvider, useDesk } from "@/context/DeskContext";
import Layout from "@/components/desk/Layout";
import PageError, { loadPage } from "@/components/desk/PageError";
import Login from "@/pages/Login";
import Disclaimer from "@/pages/Disclaimer";
import { Forgot, Reset, VerifyEmail } from "@/pages/auth/Recovery";
// Every page is loaded only when it is opened (smaller first download, faster start).
const Register = lazy(loadPage(() => import("@/pages/auth/Register")));
const Account = lazy(loadPage(() => import("@/pages/Account")));
const AdminUsers = lazy(loadPage(() => import("@/pages/AdminUsers")));
const Dashboard = lazy(loadPage(() => import("@/pages/Dashboard")));
const StrategyBoardPage = lazy(loadPage(() => import("@/pages/StrategyBoardPage")));
const Market = lazy(loadPage(() => import("@/pages/Market")));
const StrategyPage = lazy(loadPage(() => import("@/pages/StrategyPage")));
const Pillars = lazy(loadPage(() => import("@/pages/Pillars")));
const Intel = lazy(loadPage(() => import("@/pages/Intel")));
const News = lazy(loadPage(() => import("@/pages/News")));
const Journal = lazy(loadPage(() => import("@/pages/Journal")));
const Validation = lazy(loadPage(() => import("@/pages/Validation")));
const SettingsPage = lazy(loadPage(() => import("@/pages/SettingsPage")));
const Audit = lazy(loadPage(() => import("@/pages/Audit")));
const Upgrades = lazy(loadPage(() => import("@/pages/Upgrades")));
const PlanA = lazy(loadPage(() => import("@/pages/PlanA")));
const RegimeJournal = lazy(loadPage(() => import("@/pages/RegimeJournal")));
const FlushShort = lazy(loadPage(() => import("@/pages/FlushShort")));
const CandleRuns = lazy(loadPage(() => import("@/pages/CandleRuns")));
const EliteEdge = lazy(loadPage(() => import("@/pages/EliteEdge")));
const ServerHealth = lazy(loadPage(() => import("@/pages/ServerHealth")));
const OptionPicks = lazy(loadPage(() => import("@/pages/OptionPicks")));
const Research = lazy(loadPage(() => import("@/pages/Research")));
const SaturdaySL2x = lazy(loadPage(() => import("@/pages/SaturdaySL2x")));
const MarketPlan = lazy(loadPage(() => import("@/pages/MarketPlan")));
const NightRange = lazy(loadPage(() => import("@/pages/NightRange")));
const Signals = lazy(loadPage(() => import("@/pages/Signals")));
const SoloPlan = lazy(loadPage(() => import("@/pages/SoloPlan")));
const ClosingBell = lazy(loadPage(() => import("@/pages/ClosingBell")));
const Combined10k = lazy(loadPage(() => import("@/pages/Combined10k")));
const CombinedPlan = lazy(loadPage(() => import("@/pages/CombinedPlan")));
const StrategyResults = lazy(loadPage(() => import("@/pages/StrategyResults")));
const LotCalculator = lazy(loadPage(() => import("@/pages/LotCalculator")));
const CapitalPlan = lazy(loadPage(() => import("@/pages/CapitalPlan")));
const FundManager = lazy(loadPage(() => import("@/pages/FundManager")));
const RealAccount = lazy(loadPage(() => import("@/pages/RealAccount")));
const OptionBot = lazy(loadPage(() => import("@/pages/OptionBot")));
const StraddleBot = lazy(loadPage(() => import("@/pages/StraddleBot")));
const StrategyObserver = lazy(loadPage(() => import("@/pages/StrategyObserver")));
const AutoTrade = lazy(loadPage(() => import("@/pages/AutoTrade")));
const DataHealth = lazy(loadPage(() => import("@/pages/DataHealth")));

function Public() {
  const loc = useLocation();
  return (
    <Suspense fallback={<PageLoading />}>
    <Routes>
      {/* The front page itself, not a jump to /login: it is the address people type and search engines keep. */}
      <Route path="/" element={<Login />} />
      <Route path="/login" element={<Login />} />
      <Route path="/register" element={<Register />} />
      <Route path="/forgot-password" element={<Forgot />} />
      <Route path="/reset-password" element={<Reset />} />
      <Route path="/verify-email" element={<VerifyEmail />} />
      <Route path="/disclaimer" element={<Disclaimer />} />
      <Route path="*" element={<Navigate to="/login" replace state={{ from: loc.pathname }} />} />
    </Routes>
    </Suspense>
  );
}

function PageLoading() {
  return <div className="grid min-h-[40vh] place-items-center font-mono text-[13px] text-slate-500">Loading…</div>;
}

function Gate() {
  const { user, isAdmin } = useDesk();
  if (user === null) return <div className="grid min-h-screen place-items-center font-mono text-[13px] text-slate-500">Checking session…</div>;
  if (!user) return <Public />;
  return (
    <Routes>
      <Route path="/verify-email" element={<VerifyEmail />} />
      <Route path="/reset-password" element={<Reset />} />
      <Route element={<Layout />}>
        <Route path="/" element={<Dashboard />} />
        <Route path="/signals" element={isAdmin || user?.signals?.keys?.length ? <Signals /> : <Navigate to="/" replace />} />
        <Route path="/strategy-board" element={isAdmin ? <StrategyBoardPage /> : <Navigate to="/" replace />} />
        <Route path="/market" element={<Market />} />
        <Route path="/scalping" element={<StrategyPage strat="scalp" key="scalp" />} />
        <Route path="/swing" element={<StrategyPage strat="swing" key="swing" />} />
        <Route path="/pillars" element={<Pillars />} />
        <Route path="/intel" element={<Intel />} />
        <Route path="/news" element={<News />} />
        <Route path="/journal" element={<Journal />} />
        <Route path="/plan-a" element={<PlanA />} />
        <Route path="/regime" element={<RegimeJournal />} />
        <Route path="/flush-short" element={<FlushShort />} />
        <Route path="/candle-runs" element={<CandleRuns />} />
        <Route path="/elite-4-edge" element={<EliteEdge />} />
        <Route path="/option-picks" element={<OptionPicks />} />
        <Route path="/saturday-sl2x" element={<SaturdaySL2x />} />
        <Route path="/market-plan" element={isAdmin ? <MarketPlan /> : <Navigate to="/" replace />} />
        <Route path="/night-range" element={isAdmin ? <NightRange /> : <Navigate to="/" replace />} />
        <Route path="/solo-plan" element={isAdmin ? <SoloPlan /> : <Navigate to="/" replace />} />
        <Route path="/closing-bell" element={isAdmin ? <ClosingBell /> : <Navigate to="/" replace />} />
        <Route path="/saturday-paper" element={<Navigate to={isAdmin ? "/saturday-sl2x?tab=paper" : "/"} replace />} />
        <Route path="/combined" element={isAdmin ? <CombinedPlan /> : <Navigate to="/" replace />} />
        <Route path="/combined-10k" element={isAdmin ? <Combined10k /> : <Navigate to="/" replace />} />
        <Route path="/strategy-results" element={isAdmin ? <StrategyResults /> : <Navigate to="/" replace />} />
        <Route path="/lot-calculator" element={isAdmin ? <LotCalculator /> : <Navigate to="/" replace />} />
        <Route path="/capital-plan" element={isAdmin ? <CapitalPlan /> : <Navigate to="/" replace />} />
        <Route path="/research" element={<Research />} />
        <Route path="/fund-manager" element={<FundManager />} />
        <Route path="/observer" element={<StrategyObserver />} />
        <Route path="/auto-trade" element={isAdmin ? <AutoTrade /> : <Navigate to="/" replace />} />
        <Route path="/real-account" element={isAdmin ? <RealAccount /> : <Navigate to="/" replace />} />
        <Route path="/option-bot" element={isAdmin ? <OptionBot /> : <Navigate to="/" replace />} />
        <Route path="/straddle-bot" element={isAdmin ? <StraddleBot /> : <Navigate to="/" replace />} />
        <Route path="/validation" element={<Validation />} />
        <Route path="/settings" element={isAdmin ? <SettingsPage /> : <Navigate to="/" replace />} />
        <Route path="/audit" element={isAdmin ? <Audit /> : <Navigate to="/" replace />} />
        <Route path="/upgrades" element={isAdmin ? <Upgrades /> : <Navigate to="/" replace />} />
        <Route path="/account" element={isAdmin ? <Account /> : <Navigate to="/" replace />} />
        <Route path="/disclaimer" element={<Disclaimer />} />
        <Route path="/users" element={isAdmin ? <AdminUsers /> : <Navigate to="/" replace />} />
        <Route path="/server" element={isAdmin ? <ServerHealth /> : <Navigate to="/" replace />} />
        <Route path="/data-health" element={isAdmin ? <DataHealth /> : <Navigate to="/" replace />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}

export default function App() {
  useEffect(() => {
    if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
    installAlertSound();
  }, []);
  return (
    <DeskProvider>
      <PageError full><BrowserRouter><Gate /></BrowserRouter></PageError>
      <Toaster theme="dark" position="bottom-right" mobileOffset={{ bottom: 64 }} toastOptions={{ style: { background: "#11151b", border: "1px solid #313945", color: "#e8ebef", borderRadius: 4, fontFamily: "IBM Plex Sans" } }} />
    </DeskProvider>
  );
}
