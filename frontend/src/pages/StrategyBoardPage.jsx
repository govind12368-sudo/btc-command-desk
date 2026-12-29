import React from "react";
import { PageHead } from "@/components/desk/ui";
import { StrategyBoard } from "@/components/desk/StrategyBoard";
import { SignalCheckList } from "@/components/desk/SignalCheck";
import TradeCall from "@/components/desk/TradeCall";

// Its own page under Market, below BTC Dashboard (owner, 22 Dec 2026: not on the dashboard itself). Admin only: it shows the strategies' rules.
export default function StrategyBoardPage() {
  return (
    <div className="space-y-3" data-testid="strategy-board-page">
      <PageHead title="Strategy Board" sub="What is running now, what comes next, and which rule applies in today's market." />
      <TradeCall s="all" link />
      <SignalCheckList />
      <StrategyBoard />
    </div>
  );
}
