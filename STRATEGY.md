# How the bot's strategy was chosen

Backtests run 2007-07 to 2026-11, so every strategy goes through 2008, 2020 and 2022. Signals use the
close and trades fill at the next day's open. Costs are 5 bps per dollar traded. Leveraged ETFs that
didn't exist yet are simulated from their index, with fees and borrowing drag calibrated against the
real funds (correlation above 0.995).

Settings were chosen on **2007-2016 only (in-sample)**, then checked on **2017-2026 (out-of-sample)**.
The finalist was also stress-tested on **1999-2007**, the dot-com crash, a period nothing was tuned on.

Reproduce: `uv run python research/fetch.py && cd research && uv run python sweep.py && uv run python sweep2.py && uv run python robust.py`

## What was tested (about 245 variants across 15 families)

| Family | Idea | Best result (full period) | Verdict |
|---|---|---|---|
| Buy and hold | SPY, QQQ, 60/40 | SPY 10.6%/yr, worst drop -55% | the benchmark |
| Trend (SMA filter) | hold an ETF above its 100/150/200-day average, else bonds | TQQQ 27.5%/yr, worst drop -61% | the leveraged versions lost 92-98% in the dot-com crash. Rejected |
| Trend + volatility filter | leveraged only in an uptrend **and** calm market | QLD 22.7%/yr, worst drop -43% | survived the dot-com crash (+8.8%/yr vs SPY +3.5%). **Used** |
| Volatility targeting | scale exposure to hit a fixed volatility | 17-20%/yr, worst drop -37% to -45% | lost 56% in the dot-com crash |
| Dual momentum (GEM) | US vs international vs bonds | 6.7%/yr | worse than SPY |
| Sector rotation | top 2-4 of 9 sectors by momentum | 10.4%/yr | about equal to SPY |
| Asset-class rotation | top 1-3 of 9 asset classes | 9.0%/yr | worse than SPY |
| Leveraged rotation | QLD/SSO/TLT/GLD momentum | 17%/yr, worst drop -43% | unstable across settings |
| Faber GTAA, VAA | tactical allocation classics | 4.8-9.1%/yr | worse than SPY |
| RSI(2) mean reversion | buy short-term dips in an uptrend | 3.6%/yr | in cash too often |
| Donchian breakout | channel breakouts | 6.8%/yr | worse than SPY |
| Turn of month | hold around month ends | 0.8%/yr | doesn't work |
| Risk parity | QQQ/TLT/GLD weighted by inverse volatility | 10.5%/yr, worst drop -25%, Sharpe 1.05 | most consistent family |
| Risk parity + trend, 2x | the above, 2x ETFs, each sleeve to cash below its 200-day average | 14.3%/yr, worst drop -23% | **Used** |

## The chosen strategy: 50% "RP-trend 2x" + 50% "QQQ trend/vol"

- **Leg 1 (50%), rebalanced monthly:** risk parity across QQQ, TLT and GLD using 63-day inverse
  volatility. Each sleeve holds its 2x ETF (QLD, UBT, UGL) while that asset is above its 200-day
  average; otherwise the sleeve goes to SHY.
- **Leg 2 (50%), checked daily:** hold QLD (2x QQQ) while QQQ is above its 150-day average **and**
  20-day realized volatility is under 30%; otherwise SHY.

| 2007-07 to 2026-11 | Bot | SPY |
|---|---|---|
| Annual return (CAGR) | **19.5%** | 10.6% |
| Sharpe | **1.00** | 0.61 |
| Worst drop (max drawdown) | **-28%** | -55% |
| Worst year | -17.6% (2022) | -36.8% (2008) |
| 2007-2016 (settings chosen here) | 14.2% | 6.5% |
| 2017-2026 (held out) | 24.9% | 14.6% |
| Rolling 3-year windows beating SPY | 85% | |

**Robustness checks:**
- **Neighboring settings:** all 54 tried (200-day average 150/200/250, lookback 63/126, 150-day average 100/150/200, volatility cap 25/30/35%) beat SPY with a smaller worst drop. 94% beat SPY both before and after 2017. Median 16.8%/yr; worst variant 12.8%.
- **Trading costs:** 10 bps gives 18.9%; 20 bps gives 17.9%.
- **Execution delay:** trading one day late gives 19.2%.
- **Turnover:** about 9x a year, all in very liquid ETFs except UBT.

## Honest caveats

- **Losing years:** the bot lags SPY in strong, calm bull years (2012: -2% vs +16%; 2016: -1% vs +12%;
  2026 so far: +0.6% vs +8.8%). It earns its edge by avoiding crashes and running about 2x in calm uptrends.
- **Hindsight in using QQQ:** QQQ was the best-performing index of this period. The dot-com test, where
  QQQ fell 83%, is the check against that. The volatility-filtered leg still beat SPY there, but by less.
- **Leveraged ETFs** decay in choppy markets. The volatility filter exists for this, but a long sideways
  high-volatility market would hurt.
- **Backtests aren't live results.** Paper trading from 2026-11-05 is the real test.
- **Before real money:** UBT trades only about $1.3M a day. For size, replace it with TMF (3x) at
  two-thirds of the weight.
