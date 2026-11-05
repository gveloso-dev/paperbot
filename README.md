# paperbot

One backtested trading bot, "Ultimate Bot", running daily on an Alpaca paper account that started with $10,000
(PA3F4R2AN). It's scored against buying and holding SPY from 2026-11-05.


**Strategy:** 50% aggressive ETF strategy (TQQQ in calm QQQ uptrends plus trend-filtered 2x risk parity) and 50%
crypto trend (BTC and ETH, each held while above its 50-day average). Backtest 2021-2026: 36%/yr with a worst drop of
-43%, vs SPY's 14%/yr. Picked as the highest growth that held up in every era tested (see STRATEGY.md).

## Automation

`.github/workflows/bot.yml` runs on GitHub Actions every day at 14:45 UTC (9:45 ET in winter, 10:45 in summer).
On weekends and holidays it only manages the crypto. It runs `paperbot bot-run`, appends the scoreboard to `logs/scoreboard.md`, and commits the logs.
Alpaca's market clock tells it when stocks can trade. To run it by hand, use Actions → daily-bot → Run workflow
(it has a dry-run option). API keys are stored as repo secrets.

## Commands

```sh
uv run paperbot signal            # today's target weights and the indicators behind them
uv run paperbot bot-run --dry-run # what the bot would trade now (drop --dry-run to trade)
uv run paperbot status            # positions and orders for both accounts
uv run paperbot score             # each account vs SPY since the start date
uv run paperbot chain QQQ --dte 20-45 --otm 0-10
uv run paperbot spread claude QQQ 2026-11-20 620 610 P 2 --credit 1.50 --dry-run
uv run pytest -q                  # includes a test that live signals equal the backtest's
```

Research: `research/` (engine, sweeps, robustness). Data: `uv run python research/fetch.py` (into `data/`, not committed).

## Guardrails (`config.RISK`, enforced in `risk.py` for CLI orders)

- Any single options position: max loss <= 3% of equity. All options together: <= 25%.
- No naked short options, no short stock, no margin for stock buys.
- The bot invests at most 99% of equity and only trades a holding that is more than 2% off target.
