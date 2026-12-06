# paperbot

A backtested trading bot that runs itself every day on GitHub Actions, trading a $10,000 Alpaca **paper** account
(simulated money) and keeping score against buying and holding SPY.

**What it shows:** a small end-to-end data project: pull 20+ years of market data, test hundreds of strategies
without fooling myself, pick one, and run it on a schedule with logs, guardrails and a test that keeps the live code
in sync with the research.

## How it works

```
GitHub Actions (daily 14:45 UTC)
  └─ paperbot bot-run
       ├─ pull recent prices from Alpaca
       ├─ compute target weights (same code path as the backtest)
       ├─ check risk limits, place orders (stocks, ETFs, crypto)
       └─ append to logs/ and commit them back to the repo
```

- **Strategy:** 50% ETFs (3x Nasdaq while the trend is up and volatility is calm, plus a trend-filtered 2x
  risk-parity mix; short-term Treasuries otherwise) and 50% crypto trend (BTC and ETH, each held only while above its
  50-day average). Details and every alternative tried: [STRATEGY.md](STRATEGY.md).
- **Live results:** [logs/scoreboard.md](logs/scoreboard.md), updated by the bot each day since 2026-11-05.
- **Guardrails:** the bot invests at most 99% of equity, never uses margin, and skips trades under 2% off target.
  Manual CLI orders go through `risk.py`: no short stock, no naked options, max 3% of equity at risk per options
  position.

## Research

All in `research/`. The rules I held myself to:

- **Out-of-sample testing.** Settings were picked on 2007-2016 only, then checked on 2017-2026. The finalist was
  also run through the 1999-2007 dot-com crash, which nothing was tuned on.
- **No lookahead.** Signals use the close; trades fill at the next day's open, with trading costs.
- **Rebuilt history.** Leveraged ETFs that didn't exist yet are simulated from their index, calibrated against the
  real funds (correlation above 0.995).
- **Scale:** about 245 ETF variants, 70 crypto rules and 10,040 weekly-options variants. Options were priced with a
  Black-Scholes model fitted to 4,581 real SPY option quotes and checked against Cboe's put-write index. None of the
  options strategies beat a simple trend rule.
- **Ranked by the worse era**, so one bubble can't win the contest.

Backtest 2021-2026: 36%/yr with a worst drop of -43%, vs SPY's 14%/yr. It's a backtest, not a promise; the paper
account is the real test.

## Tech

Python 3.12, pandas, alpaca-py, uv, pytest, GitHub Actions (cron + manual run with a dry-run switch). API keys live in
repo secrets or a local `.env`, never in the code.

```
src/paperbot/   live bot: signals (strategies.py), orders (broker.py), limits (risk.py), CLI (cli.py)
research/       data fetch, backtest engine, parameter sweeps, robustness checks
tests/          live signals must equal the backtest's; options spread math
logs/           daily scoreboard and order log, committed by the bot
```

## Run it

```sh
uv sync
uv run python research/fetch.py   # download price history into data/ (not committed)
uv run paperbot signal            # today's target weights and the indicators behind them
uv run paperbot bot-run --dry-run # what the bot would trade right now
uv run paperbot score             # bot vs SPY since the start date
uv run pytest -q
```

Trading needs Alpaca paper keys in `.env` (`BOT_API_KEY`, `BOT_API_SECRET`).
