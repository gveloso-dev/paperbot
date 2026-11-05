"""Head-to-head on common windows: ETF bot (+ aggressive variants), crypto trend, ETF+crypto blends, SPY."""
import warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
from paperbot import strategies as S
from engine import add_lev, load, run as erun, stats as estats
import crypto as CR

C, O = load()
for name, base in (("UBT", "TLT"), ("UGL", "GLD")):
    C, O = add_lev(C, O, name, base, 2, 0.02)
L2 = {"QQQ": "QLD", "TLT": "UBT", "GLD": "UGL"}
def etf(on="QLD", a=0.5):
    return S.blend((S.rp_trend(C, ("QQQ", "TLT", "GLD"), trade=L2), a), (S.trend_vol(C, "QQQ", on, "SHY", 150, 0.30), 1 - a))
etf_r = {"ETF bot (current)": erun(etf(), C, O, start="2014-12-01"),
         "ETF bot, TQQQ leg (aggr.)": erun(etf("TQQQ"), C, O, start="2014-12-01"),
         "ETF bot 30/70 (aggr.)": erun(etf(a=0.3), C, O, start="2014-12-01"),
         "SPY": erun(S.hold(C, "SPY"), C, O, start="2014-12-01")}

# crypto: choose by IN-SAMPLE (2015-2020) Sharpe among BTC/ETH strategies (no survivor-biased alt rotation)
res = pd.read_csv("results_crypto.csv")
res = res[~res.name.str.contains("ALTS")]
pick = res.sort_values("IS_Sharpe", ascending=False).name.iloc[0]
print("crypto pick by in-sample Sharpe:", pick)
cr_daily = CR.run(CR.cands[pick])           # calendar-day returns
crypto_r = (1 + cr_daily).groupby(cr_daily.index.map(lambda d: C.index[C.index.searchsorted(d)] if d <= C.index[-1] else C.index[-1])).prod() - 1
series = dict(etf_r)
series[f"Crypto: {pick}"] = crypto_r.reindex(C.index).fillna(0).loc["2014-12-01":]
for wcr in (0.1, 0.2, 0.3):
    series[f"ETF bot + {wcr:.0%} crypto"] = (1 - wcr) * etf_r["ETF bot (current)"] + wcr * series[f"Crypto: {pick}"]
rows = []
for name, r in series.items():
    row = {"strategy": name}
    for tag, a in (("2015-26", "2015-01-01"), ("2021-26", "2021-01-01")):
        s = estats(r.loc[a:])
        row[f"{tag} CAGR"], row[f"{tag} MaxDD"], row[f"{tag} Sharpe"] = s["CAGR"], s["MaxDD"], s["Sharpe"]
    rows.append(row)
df = pd.DataFrame(rows)
fmt = df.copy()
for c in df.columns[1:]:
    fmt[c] = df[c].map(lambda x: f"{x:.2f}" if "Sharpe" in c else f"{x:.1%}")
pd.set_option("display.width", 250)
print(fmt.to_string(index=False))

print("\n== robustness: ETF bot + 20% of other crypto rules, and at 0.6% crypto fees")
for name in ["voltgt BTC sma50 50%", "voltgt BTC sma100 50%", "trend BTC sma50", "trend BTC sma100", "trend BTC sma150",
             "trend BTC+ETH sma50", "voltgt BTC sma50 80%"]:
    for cost in (0.0025, 0.006):
        d = CR.run(CR.cands[name], cost)
        cr = (1 + d).groupby(d.index.map(lambda x: C.index[C.index.searchsorted(x)] if x <= C.index[-1] else C.index[-1])).prod() - 1
        cr = cr.reindex(C.index).fillna(0).loc["2014-12-01":]
        b = 0.8 * etf_r["ETF bot (current)"] + 0.2 * cr
        s1, s2 = estats(b.loc["2015":]), estats(b.loc["2021":])
        print(f"  {name:<24} fee {cost:.2%}: 2015-26 {s1['CAGR']:.1%} DD {s1['MaxDD']:.1%} | 2021-26 {s2['CAGR']:.1%} DD {s2['MaxDD']:.1%}")
