"""Robustness of the finalist: parameter grid, costs, execution delay, rolling windows, year-by-year."""
import itertools, warnings
import numpy as np, pandas as pd
from paperbot import strategies as S
from engine import SPLIT, add_lev, load, run, stats
warnings.filterwarnings("ignore")
C, O = load()
for name, base in (("UBT", "TLT"), ("UGL", "GLD")):
    C, O = add_lev(C, O, name, base, 2, 0.02)
L2 = {"QQQ": "QLD", "TLT": "UBT", "GLD": "UGL"}
spy = run(S.hold(C, "SPY"), C, O); s_spy = stats(spy)

def finalist(n_rp=200, lb=63, n_tv=150, cap=0.30, a=0.5, on="QLD"):
    return S.blend((S.rp_trend(C, ("QQQ", "TLT", "GLD"), lb=lb, n=n_rp, trade=L2), a),
                   (S.trend_vol(C, "QQQ", on, "SHY", n_tv, cap), 1 - a))

print("== parameter grid (108 variants) vs SPY CAGR {:.1%}, MaxDD {:.1%}".format(s_spy["CAGR"], s_spy["MaxDD"]))
res = []
for n_rp, lb, n_tv, cap, a in itertools.product([150, 200, 250], [63, 126], [100, 150, 200], [0.25, 0.30, 0.35], [0.5]):
    r = run(finalist(n_rp, lb, n_tv, cap, a), C, O)
    s, si, so = stats(r), stats(r.loc[:SPLIT]), stats(r.loc[SPLIT:])
    res.append(dict(n_rp=n_rp, lb=lb, n_tv=n_tv, cap=cap, CAGR=s["CAGR"], Sharpe=s["Sharpe"], MaxDD=s["MaxDD"],
                    IS=si["CAGR"], OOS=so["CAGR"]))
g = pd.DataFrame(res)
print(g[["CAGR", "Sharpe", "MaxDD", "IS", "OOS"]].describe(percentiles=[.1, .5, .9]).round(3).to_string())
print(f"variants beating SPY on CAGR: {(g.CAGR > s_spy['CAGR']).mean():.0%}; with smaller MaxDD: "
      f"{((g.CAGR > s_spy['CAGR']) & (g.MaxDD > s_spy['MaxDD'])).mean():.0%}; IS and OOS both beat SPY: "
      f"{((g.IS > stats(spy.loc[:SPLIT])['CAGR']) & (g.OOS > stats(spy.loc[SPLIT:])['CAGR'])).mean():.0%}")

for a in (0.3, 0.5, 0.7):
    s = stats(run(finalist(a=a), C, O)); print(f"blend {a:.0%} RP / {1-a:.0%} TV: CAGR {s['CAGR']:.1%} Sharpe {s['Sharpe']:.2f} MaxDD {s['MaxDD']:.1%}")
s = stats(run(finalist(on="TQQQ"), C, O)); print(f"TV leg on TQQQ: CAGR {s['CAGR']:.1%} Sharpe {s['Sharpe']:.2f} MaxDD {s['MaxDD']:.1%}")

w = finalist()
print("\n== costs / delay")
for bps in (5, 10, 20):
    s = stats(run(w, C, O, cost_bps=bps)); print(f"  cost {bps:>2} bps: CAGR {s['CAGR']:.1%} Sharpe {s['Sharpe']:.2f}")
s = stats(run(w.shift(1), C, O)); print(f"  +1 day execution delay: CAGR {s['CAGR']:.1%} Sharpe {s['Sharpe']:.2f} MaxDD {s['MaxDD']:.1%}")
r = run(w, C, O)
wd = w.reindex(C.index).ffill().fillna(0)
print(f"  avg annual turnover: {wd.diff().abs().sum(1).loc['2007-07':].sum() / (len(r)/252):.1f}x")

print("\n== rolling 3-year CAGR minus SPY")
eq, eqs = (1 + r).cumprod(), (1 + spy).cumprod()
ex = (eq / eq.shift(756)) ** (1/3) - (eqs / eqs.shift(756)) ** (1/3)
print(f"  windows beating SPY: {(ex.dropna() > 0).mean():.0%}; worst {ex.min():.1%}; median {ex.median():.1%}")

print("\n== year by year")
y = pd.DataFrame({"bot": (1 + r).groupby(r.index.year).prod() - 1, "SPY": (1 + spy).groupby(spy.index.year).prod() - 1})
y["diff"] = y.bot - y.SPY
print((y * 100).round(1).to_string())

print("\n== dot-com check of the TV leg with TQQQ (QQQ only; 1999-04..2007-06)")
spy_e = run(S.hold(C, "SPY"), C, O, start="1999-04-01", end="2007-06-30")
for on in ("QLD", "TQQQ"):
    s = stats(run(S.trend_vol(C, "QQQ", on, "SHY", 150, 0.30), C, O, start="1999-04-01", end="2007-06-30"))
    print(f"  TV QQQ->{on}: CAGR {s['CAGR']:.1%} MaxDD {s['MaxDD']:.1%}")
