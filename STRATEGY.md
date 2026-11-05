# How the bot's strategy was chosen

**Live strategy, "Ultimate Bot" (since 2026-11-05, $10,000 paper account PA3F4R2AN). Goal: the most long-run growth
that history shows survives every crash; no drawdown cap.**
- **50% ETF strategy:** 30% trend-filtered 2x risk parity (QLD/UBT/UGL, monthly) + 70% TQQQ (3x QQQ) while QQQ is
  above its 150-day average and 20-day volatility is under 30%; SHY otherwise.
- **50% crypto trend:** 25% BTC and 25% ETH, each held while it closes above its 50-day average; cash otherwise.

| $10k backtest (as a single account) | Per year | Worst drop | $10,000 became |
|---|---|---|---|
| 2015-2026 | 47.2% | -42.7% | $968,000 (mostly bitcoin's 2015-17 and 2020-21 booms) |
| 2021-2026 (closest to today's markets) | 36.1% | -42.7% | $60,500 |
| SPY 2015-2026 | 13.2% | -33.7% | |

Year by year, bot vs SPY: 2015 +20%/+1%, 2016 +18%/+12%, 2017 +139%/+22%, 2018 -4%/-5%, 2019 +55%/+31%,
2020 +216%/+18%, 2021 +113%/+29%, **2022 -33%/-18%**, 2023 +94%/+26%, 2024 +39%/+25%, 2025 +41%/+18%, 2026 +12%/+9%.

How it was picked (`research/maxgrowth.py`, `maxgrowth_rank.py`):
- **Search:** 2x vs 3x leverage, leg weights 30/50/70%, four crypto rules, crypto share 0-100%.
- **Ranking:** by the worse of the two eras' annual growth (2015-20 and 2021-26), so one era's bubble can't win it.
- **Result:** a plateau of mixes made 35-38%/yr in both eras. The pick has the best Sharpe on that plateau (1.50),
  giving up 1-2 points of return to cut the worst drop from -49% to -43%.
- **Robustness:** all seven crypto rules gave 30-36%/yr in 2021-26, and crypto shares from 30% to 70% change
  returns smoothly.
- **Ruled out:** 100% crypto (bigger backtest number, but -57% to -59% drops and all of it riding on crypto), plain
  3x QQQ trend (-98% in the dot-com crash), and survivor-biased alt-coin rotation.

**Risks to accept:**
- **Big drops:** expect -40% to -50%. The TQQQ leg fell 56% in the dot-com test, and crypto can halve in months.
- **Crypto history is short:** about two cycles. Its early-years returns won't repeat; the 2021-26 numbers are the
  realistic guide.

---

# Earlier steps

## Final comparison across markets (as $5k accounts, same years)

| Strategy | 2015-2026 /yr | Worst drop | 2021-2026 /yr (held out) | Worst drop |
|---|---|---|---|---|
| **ETF strategy + 20% BTC trend (chosen)** | **30.0%** | **-23%** | **20.4%** | **-23%** |
| ETF strategy alone | 20.5% | -20% | 16.9% | -20% |
| ETF strategy with TQQQ (3x) leg | 27.0% | -25% (-38% since 2007, -56% in the dot-com crash) | 21.9% | -25% |
| BTC trend alone (best crypto by 2015-2020 Sharpe) | 55.7% | -54% | 24.0% | -54% |
| Best weekly options strategy within a 30% drop | about 5% (up to 13% with optimistic pricing) | -21% to -28% | | |
| SPY buy and hold | 13.2% | -34% | 13.8% | -25% |

- **Crypto** (`research/crypto.py`, about 70 variants: trend, crossovers, BTC/ETH rotation, volatility targeting,
  alt-coin rotation): high returns, but even the best rules fell 45-60%. As a 20% slice of the ETF bot it raised returns
  and its Sharpe from 1.0 to about 1.4, because the two tend to fall at different times. All seven crypto rules tried
  as that slice, at 0.25% and 0.6% fees, gave 25-32%/yr (2015-26) with worst drops of 23-29%. The simplest
  (BTC above its 100-day average) was picked for its low turnover.
- **Weekly options** (`research/options_bt.py`, 10,040 variants: put credit spreads, iron condors, trend-switching
  spreads, call debit spreads on SPY/QQQ, with stops, profit targets, filters and 5-50% risk per week): priced with a
  Black-Scholes model fitted to 4,581 real SPY weekly option prices (Alpaca, 2024-26) and corrected to match Cboe's real
  weekly put-write index (WPUT) for 2006-26. Results:
  - About 25% of variants wiped out most of the $5k.
  - The best variant that stayed within a 30% drop made about 5%/yr, or up to 13% with optimistic pricing.
  - Weekly call debit spreads lost about 7%/yr.
  - Selling weekly premium earns small, steady gains and occasional large losses, and doesn't beat a good trend strategy.

---

# ETF strategy research (2007-2026)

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
