"""'Ultimate' search: maximise long-run growth across ETF leverage, leg weights and crypto share.
Daily returns on the stock-trading calendar. ETF part from engine.py (next-open fills, 5bps); crypto from
crypto.py (0.25% per side) compounded onto trading days. Sleeves rebalanced daily (constant mix)."""
import itertools, warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
from paperbot import strategies as S
from engine import add_lev, load, run as erun, stats as estats
import crypto as CR

C, O = load()
for name, base, k in (("UBT", "TLT", 2), ("UGL", "GLD", 2), ("TMF", "TLT", 3), ("UGL3", "GLD", 3)):
    C, O = add_lev(C, O, name, base, k, 0.02 if k == 2 else 0.03)
LEV = {2: {"QQQ": "QLD", "TLT": "UBT", "GLD": "UGL"}, 3: {"QQQ": "TQQQ", "TLT": "TMF", "GLD": "UGL3"}}

def etf_w(rp_lev, tv_on, a):
    return S.blend((S.rp_trend(C, ("QQQ", "TLT", "GLD"), trade=LEV[rp_lev]), a),
                   (S.trend_vol(C, "QQQ", tv_on, "SHY", 150, 0.30), 1 - a))

def to_trading_days(d):
    return (1 + d).groupby(d.index.map(lambda x: C.index[min(C.index.searchsorted(x), len(C.index) - 1)])).prod() - 1

crypto_rules = ["trend BTC sma100", "trend BTC sma50", "trend BTC+ETH sma50", "voltgt BTC sma50 80%"]
crypto = {n: to_trading_days(CR.run(CR.cands[n])).reindex(C.index).fillna(0) for n in crypto_rules}

rows = []
etfs = {}
for rp_lev, tv_on, a in itertools.product((2, 3), ("QLD", "TQQQ"), (0.3, 0.5, 0.7)):
    w = etf_w(rp_lev, tv_on, a)
    r_full = erun(w, C, O, start="2007-07-01")
    dot = estats(erun(S.trend_vol(C, "QQQ", tv_on, "SHY", 150, 0.30), C, O, start="1999-04-01", end="2007-06-30"))
    etfs[(rp_lev, tv_on, a)] = r_full
    e07 = estats(r_full)
    for cn, c in itertools.product(crypto_rules, (0.0, 0.2, 0.3, 0.4, 0.5, 0.7, 1.0)):
        if c == 0 and cn != crypto_rules[0]:
            continue
        r = ((1 - c) * r_full + c * crypto[cn]).loc["2015-01-01":]
        s15, s21 = estats(r), estats(r.loc["2021-01-01":])
        rows.append(dict(rp=f"{rp_lev}x", tv=tv_on, rp_share=a, crypto=cn if c else "-", c=c,
                         CAGR15=s15["CAGR"], DD15=s15["MaxDD"], Sh15=s15["Sharpe"], CAGR21=s21["CAGR"], DD21=s21["MaxDD"],
                         etf_CAGR07=e07["CAGR"], etf_DD07=e07["MaxDD"], qqq_leg_dotcom_DD=dot["MaxDD"]))
df = pd.DataFrame(rows)
df.to_csv("results_maxgrowth.csv", index=False)
pd.set_option("display.width", 250, "display.max_rows", 60)
show = lambda d: d.assign(**{c: d[c].map(lambda x: f"{x:.1%}") for c in ["c","CAGR15","DD15","CAGR21","DD21","etf_CAGR07","etf_DD07","qqq_leg_dotcom_DD"]}, Sh15=d.Sh15.round(2)).to_string(index=False)
print("== top 25 by 2015-26 growth"); print(show(df.sort_values("CAGR15", ascending=False).head(25)))
print("\n== top 15 by held-out 2021-26 growth"); print(show(df.sort_values("CAGR21", ascending=False).head(15)))
print("\n== current live bot"); print(show(df[(df.rp=="2x")&(df.tv=="QLD")&(df.rp_share==0.5)&(df.crypto=="trend BTC sma100")&(df.c==0.2)]))
