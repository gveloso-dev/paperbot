import warnings; warnings.filterwarnings("ignore")
import pandas as pd, itertools
import maxgrowth as MG   # re-runs the search (prints suppressed below)
from engine import stats as estats
rows = []
for (rp_lev, tv_on, a), r_full in MG.etfs.items():
    for cn, c in itertools.product(MG.crypto_rules, (0.0, 0.2, 0.3, 0.4, 0.5, 0.7, 1.0)):
        if c == 0 and cn != MG.crypto_rules[0]:
            continue
        r = ((1 - c) * r_full + c * MG.crypto[cn]).loc["2015-01-01":]
        a1, a2, al = estats(r.loc[:"2020-12-31"]), estats(r.loc["2021-01-01":]), estats(r)
        rows.append(dict(rp=f"{rp_lev}x", tv=tv_on, rp_share=a, crypto=cn if c else "-", c=c,
                         y15_20=a1["CAGR"], y21_26=a2["CAGR"], worst_era=min(a1["CAGR"], a2["CAGR"]),
                         all=al["CAGR"], maxDD=al["MaxDD"], sharpe=al["Sharpe"]))
df = pd.DataFrame(rows).sort_values("worst_era", ascending=False)
pd.set_option("display.width", 250)
fmt = df.copy()
for c in ["c", "y15_20", "y21_26", "worst_era", "all", "maxDD"]:
    fmt[c] = df[c].map(lambda x: f"{x:.1%}")
fmt["sharpe"] = df.sharpe.round(2)
print("== ranked by the WORSE of the two eras (consistent growth)")
print(fmt.head(20).to_string(index=False))
df.to_csv("results_maxgrowth_rank.csv", index=False)
