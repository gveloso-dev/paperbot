"""Replicate Cboe WPUT (sell 1-week ATM puts every Friday, fully T-bill collateralized) with the model."""
import numpy as np, pandas as pd
from optmodel import Model, market, DATA
mod = Model(0.898, -0.114, 0.027)
m = market()
idx = m.index
wk_last = [d for i, d in enumerate(idx[:-1]) if idx[i + 1].isocalendar().week != d.isocalendar().week]
rets = []
for e0, e1 in zip(wk_last[:-1], wk_last[1:]):
    S0, S1, r, iv = m.loc[e0, "S"], m.loc[e1, "S"], m.loc[e0, "r"], m.loc[e0, "iv7"]
    T = ((e1 - e0).days + 0.0) / 365
    K = S0
    prem = float(mod.price(S0, K, T, iv, r, "P"))
    pnl = prem - max(K - S1, 0)
    rets.append((e1, (pnl + K * (np.exp(r * T) - 1)) / K))
mine = pd.Series(dict(rets))
w = pd.read_csv(DATA / "cboe_WPUT.csv"); w["DATE"] = pd.to_datetime(w["DATE"]); w = w.set_index("DATE")["WPUT"]
wr = w.reindex(mine.index, method="ffill").pct_change()
both = pd.DataFrame({"model": mine, "WPUT": wr}).dropna().loc["2006-03":]
print(f"weekly corr {both.corr().iloc[0,1]:.3f}")
yr = (1 + both).groupby(both.index.year).prod() - 1
print((yr * 100).round(1).T.to_string())
ann = (1 + both).prod() ** (52 / len(both)) - 1
print("CAGR:", ann.round(4).to_dict())

print("\n== haircut search: sell at model*(1-h) - slip, buy back/settle at intrinsic")
for h in (0.0, 0.04, 0.06, 0.08, 0.10, 0.12):
    rr = []
    for e0, e1 in zip(wk_last[:-1], wk_last[1:]):
        S0, S1, r, iv = m.loc[e0, "S"], m.loc[e1, "S"], m.loc[e0, "r"], m.loc[e0, "iv7"]
        T = (e1 - e0).days / 365
        prem = float(mod.price(S0, S0, T, iv, r, "P")) * (1 - h) - 0.02
        rr.append((e1, (prem - max(S0 - S1, 0) + S0 * (np.exp(r * T) - 1)) / S0))
    s = pd.Series(dict(rr)).loc["2006-03":]
    print(f"h={h:.2f}: CAGR {(1 + s).prod() ** (52 / len(s)) - 1:.2%} (WPUT {ann['WPUT']:.2%})")
