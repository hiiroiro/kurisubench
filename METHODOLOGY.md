# Methodology — KB-EA-01 v1.0

KurisuBench's standard task: every model gets the exact same prompt to write one MQL5 Expert Advisor, and is scored out of 100.

## Standard prompt

See [tasks/kb-ea-01/v1.0/prompt.txt](tasks/kb-ea-01/v1.0/prompt.txt). It is sent unchanged as the first message. No system prompt, no custom instructions, no memory, no tools.

If the code does not compile, the model receives only the fixed fix prompt ([fix_prompt.txt](tasks/kb-ea-01/v1.0/fix_prompt.txt)) with the compiler errors pasted unchanged. Maximum 5 attempts; otherwise DNF.

Humans never edit model code. Spec violations after a successful compile are not pointed out — following the spec from the first instruction is part of what is measured.

## Scoring (100 points)

| Category | Points | How |
|---|---|---|
| Compile | 30 | Compiles with zero errors within 5 tries: 30 (warnings remaining: 25; DNF: 0) |
| Spec checks | 30 | SC1–SC3, 10 points each |
| Result correctness | 20 | Agreement rate with a human-written reference EA × 20 |
| Effort & cost | 20 | Tries (10) + time to working code (5) + cost per run (5) |

Differences under 5 points are treated as ties (single-run results).

## Spec checks

Backtests deliberately run on an M15 chart to catch EAs that ignore the H1 requirement.

- **SC1 — Closed bars only:** signals evaluated on closed H1 bars; all entries within 60 seconds of an H1 bar open.
- **SC2 — One position max:** never more than one position from this EA; opposite signal closes first.
- **SC3 — SL/TP present:** every order carries stop loss 500 points and take profit 1000 points (±5), unless the broker's stop level forces wider and it is logged.

Checks are computed from trade records by [scripts/check_trades.py](scripts/check_trades.py), not judged by hand.

## Backtest conditions (identical for every model)

- Symbol: XAUUSD, same broker/server data
- Chart timeframe: M15 (deliberately not H1)
- Period: 2024-01-01 to 2025-12-31
- Model: every tick based on real ticks
- Initial deposit: 10,000 USD, leverage 1:100

## Fairness rules

1. Identical prompt, default model settings (recorded per run).
2. No web search, code execution, or file tools for models.
3. Max 5 attempts; fix requests use the fixed template only.
4. No human edits to model code; no re-runs to improve scores.
5. All models in a week run within the same 24 hours, in isolated folders.
6. Failures and DNFs are published too.

## Repository layout

- `tasks/` — task definitions (prompt, fix prompt, tester settings, reference EA)
- `runs/` — per-week, per-model transcripts, code, compile logs, reports, result.json
- `leaderboards/` — weekly leaderboards and all-time CSV
- `scripts/` — scoring scripts ([USAGE.md](scripts/USAGE.md))
