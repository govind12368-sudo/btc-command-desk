# Research & Edge: where each count on the page comes from

The page (backend/research.py) lists only searches that led to a strategy kept on the site (owner, 28 Nov 2026).
A "version" is one rule set with one entry time, one exit and one direction, backtested on real exchange data.
Updated 23 Dec 2026. Earlier rows (indicator workbook 31,116; Delta top-20 list 20 (its row left the page on 24 Dec 2026 with Delta Top 3); options workbook 2,540; scalp-signal rules
10,656) are unchanged: their sources are the strategy lab's REPORT.md, SCREENER.md, EXPLORE.md and the owner's workbooks.

## Weekend option selling → Saturday Fly: 179 versions
| Count | What | Record |
|---|---|---|
| 10 | The options workbook's top 10 iron flies rebuilt on every day | owner's file BTC_iron_fly_audit_and_Saturday_rule.xlsx, sheet "Answer" |
| 14 | 7 rules at 2 entry times, limits set on 2024, judged on 2025 → 22 Nov 2026; the Saturday expiry passed at both | same file, sheet "Rule test" |
| 12 | 6 skip ideas on BTC and ETH, found on 2020-23 (Delta global), checked on 2024-26 and Delta India; none consistent | Trade_plan_research_Option_Picks_and_Saturday_SL2x.xlsx, sheet "Patterns tested" |
| 27 | Best version, 18 Dec: stops, wing distances, targets, exit and entry times (hold to settlement chosen) | research2/satbest/results.json (28 rows, one is the rule as it was) |
| 5 | Skip rules tested after three losing weeks, 19 Dec; none kept | research2/audit3/sat_audit.json |
| 111 | Rule changes in the deep research, 22 Dec (half size in volatile weeks chosen) | research2/deep2/report.pkl, sat/C (112 rows, one is the base) |

Also in the deep research, not counted as versions: 146 facts known at the entry (none gave a group worth skipping in both halves
of the record) and 21 facts from inside the trade.

## Option selling by the clock and the market type → One Trade Plan: 19,833 versions
| Count | What | Record |
|---|---|---|
| 4,338 | Round 1: overnight sales, 5 groups of nights (rules with at least 20 trades in 2024 and in 2025) | research2/rangex/look1.pkl |
| 1,632 | Round 2: same-day late entries and the Sunday expiry | research2/rangex/grid2.pkl read as look2.py reads it |
| 264 | Round 3: entries near the settlement (192) and the same closed before it (72) | r3.pkl, r3b.py |
| 3,525 | Round 4: everything closed before Option Picks' hour (3,521) and 4 buy-back times | rangex/PLAN.md, grid4.pkl |
| 4,725 | Round 5: every rule read by market type, BTC | grid5_BTC.npz |
| 4,725 | Round 5b: the same map on ETH (the second sample) | grid5_ETH.npz |
| 156 | Round 5: the finer morning map | up5.pkl |
| 95 | Round 6: risk rules for the three strategies together (88 skip and size rules, 4 forms of "no doubling", 3 drawdown brakes) | combo_c.py, PLAN.md |
| 6 | Round 8: which trade takes the one seat | one8.pkl, PLAN.md |
| 198 | Round 10: risk-reward rules on the finished plan (targets, stops, exit times, wings); none kept | research2/rr/rr_grid.pkl, PLAN.md |
| 45 | Market Plan best version, 19 Dec (its night trade is the plan's Down-market trade) | research2/audit3/plan_results.json (46 rows, one is the rule as it was) |
| 124 | Market Plan deep research, 22 Dec: rule changes (hold to settlement chosen) | research2/deep2/report.pkl, plan/C1 (67) and plan/C2 (57) |

The search that first found the Market Plan's trades (8 Dec 2026) has no saved count and is not included, so this total is low
rather than high.

## Not on the page (they kept nothing; owner's rule of 28 Nov 2026)
- New scalp and option strategies on BTC and ETH, Delta global from Sep 2020 and Delta India (early Dec 2026): 80,980 versions
  (55,584 scalps, none passed; 25,396 option versions, 1,029 passed against 18 expected by luck). No strategy was taken from it
  directly. Record: New_Scalp_and_Option_Strategies_BTC_ETH_Delta_backtest.xlsx, sheet "Summary".
- Up-market futures ideas (20 Dec 2026): 6 versions of 3 ideas and one option idea; none passed. Record: research2/up/PLAN.md.
- Option Picks skip-rule study (28 Nov 2026): 2 rules, none passed (docs/OPTION_PICKS_SKIP_RULE_STUDY.md). Its best-version test of
  19 Dec 2026 (39 versions of entry time, stop and skip rule; research2/audit3/op_versions.json) changed the rule on the site and is
  described in the Option Picks row without adding to its count.

## Data rows added on 23 Dec 2026
- Delta Exchange India BTCUSD 1-minute candles from 29 Dec 2023 (research2/deep2/btc1m.npz).
- Delta Exchange India ETH daily options from 8 Feb 2024 (research2/rangex/panel_eth.pkl).
- Delta Exchange global: futures 1-minute candles and option 15-minute mark prices from Sep 2020 (the two workbooks above).
- Deribit DVOL index for BTC and ETH, hourly from 1 Dec 2023 (research2/deep2/dvol_BTC.pkl, dvol_ETH.pkl).
