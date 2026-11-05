# paperbot

A backtested trading bot running daily on an Alpaca paper account, alongside a Claude-managed account.
Both are scored against buying and holding SPY from 2026-11-05. Each account started with $100,000.

| Account | Alpaca paper | Who decides |
|---|---|---|
| `bot` | PA3DIC6IM | `live.py`: the backtest winner (see [STRATEGY.md](STRATEGY.md)), run automatically every weekday |
| `claude` | PA3PQ5LBB | Claude, by hand through the CLI; reasoning logged in `journal/claude.md` |

**Strategy in one line:** 50% trend-filtered 2x risk parity (QLD/UBT/UGL), plus 50% QLD only while QQQ
is in a calm uptrend, with SHY as the default. Backtest 2007-2026: 19.5%/yr, worst drop -28%, vs SPY's
10.6%/yr and -55%.

## Automation

`.github/workflows/bot.yml` runs on GitHub Actions at 14:45 UTC on weekdays (9:45 ET in winter, 10:45 in
summer). It runs `paperbot bot-run`, appends the scoreboard to `logs/scoreboard.md`, and commits the logs.
Holidays are skipped using Alpaca's market clock. To run it by hand, use Actions → daily-bot → Run workflow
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
