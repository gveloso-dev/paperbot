"""Crypto bot backtests (spot, no leverage). Signal at the daily close, trade at the next open
(= that close, crypto trades 24/7). Costs per side: 0.25% (Alpaca crypto taker), also tested at 0.6%
(Coinbase Advanced low tier). Cash earns 0%. Split: 2015-2020 in-sample, 2021-2026 out-of-sample."""
import itertools
import warnings

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
D = pd.read_parquet("../data/crypto.parquet")
C = D["Close"].rename(columns=lambda c: c.replace("-USD", "")).ffill()
START, SPLIT = "2015-01-01", "2021-01-01"


def run(w, cost=0.0025):
    w = w.reindex(C.index).ffill().fillna(0)
    r = C[w.columns].pct_change().fillna(0)
    held = w.shift(1).fillna(0)
    ret = (held * r).sum(1) - held.diff().abs().sum(1).fillna(0) * cost
    return ret.loc[START:]


def stats(r):
    r = r.dropna()
    first = r.ne(0).idxmax()
    r = r.loc[first:]
    eq = (1 + r).cumprod(); yrs = len(r) / 365
    cagr = eq.iloc[-1] ** (1 / yrs) - 1; dd = (eq / eq.cummax() - 1).min()
    sh = r.mean() / r.std() * np.sqrt(365) if r.std() else 0
    return dict(CAGR=cagr, Sharpe=sh, MaxDD=dd, Calmar=cagr / -dd if dd else 0)


def W(cols):
    return pd.DataFrame(0.0, index=C.index, columns=cols)


def hold(*assets):
    w = W(list(assets)); w[:] = 1 / len(assets); return w


def trend(assets, n, fast=None):
    """Each asset gets an equal slice, held while above its n-day SMA (or fast SMA above slow)."""
    w = W(list(assets))
    for a in assets:
        on = (C[a].rolling(fast).mean() > C[a].rolling(n).mean()) if fast else (C[a] > C[a].rolling(n).mean())
        w[a] = on.astype(float) / len(assets)
    return w


def rotation(assets, k, lb, sma=None):
    """Every day hold the top-k by lb-day return, only if positive (and above sma if given)."""
    m = C[assets] / C[assets].shift(lb) - 1
    w = W(assets)
    ok = m > 0
    if sma:
        ok &= C[assets] > C[assets].rolling(sma).mean()
    rank = m.where(ok).rank(axis=1, ascending=False)
    w[:] = ((rank <= k) & ok).astype(float) / k
    return w.where(m.notna().sum(1) >= k, 0)


def vol_target(asset, n_trend, target, lb=30):
    rv = C[asset].pct_change().rolling(lb).std() * np.sqrt(365)
    on = C[asset] > C[asset].rolling(n_trend).mean()
    w = W([asset]); w[asset] = (target / rv).clip(upper=1).where(on, 0).fillna(0)
    return w


cands = {"hold BTC": hold("BTC"), "hold ETH": hold("ETH"), "hold BTC+ETH": hold("BTC", "ETH")}
for n in (10, 20, 50, 100, 150, 200):
    cands[f"trend BTC sma{n}"] = trend(["BTC"], n)
    cands[f"trend ETH sma{n}"] = trend(["ETH"], n)
    cands[f"trend BTC+ETH sma{n}"] = trend(["BTC", "ETH"], n)
for f, s in ((10, 50), (20, 100), (50, 200), (10, 30), (5, 20)):
    cands[f"cross BTC {f}/{s}"] = trend(["BTC"], s, f)
    cands[f"cross BTC+ETH {f}/{s}"] = trend(["BTC", "ETH"], s, f)
for k, lb, sma in itertools.product((1, 2), (7, 14, 30, 60, 90), (None, 50)):
    cands[f"rot BTC/ETH k{k} lb{lb} sma{sma}"] = rotation(["BTC", "ETH"], k, lb, sma)
alts = ["BTC", "ETH", "XRP", "LTC", "ADA", "BNB", "DOGE", "LINK"]
for k, lb in itertools.product((1, 2, 3), (14, 30, 60)):
    cands[f"rot ALTS k{k} lb{lb} sma50 (survivor-biased)"] = rotation(alts, k, lb, 50)
for n, tgt in itertools.product((50, 100), (0.5, 0.8)):
    cands[f"voltgt BTC sma{n} {tgt:.0%}"] = vol_target("BTC", n, tgt)

rows = []
for name, w in cands.items():
    r = run(w)
    row = dict(name=name)
    for tag, seg in (("IS", r.loc[:SPLIT]), ("OOS", r.loc[SPLIT:]), ("ALL", r)):
        for k, v in stats(seg).items():
            row[f"{tag}_{k}"] = v
    row["ALL_CAGR_cost0.6%"] = stats(run(w, 0.006))["CAGR"]
    rows.append(row)
df = pd.DataFrame(rows)
df.to_csv("results_crypto.csv", index=False)
pd.set_option("display.width", 250, "display.max_rows", 200)
cols = ["name", "IS_CAGR", "IS_MaxDD", "OOS_CAGR", "OOS_Sharpe", "OOS_MaxDD", "ALL_CAGR", "ALL_Sharpe", "ALL_MaxDD", "ALL_CAGR_cost0.6%"]
print(df.sort_values("ALL_Sharpe", ascending=False)[cols].head(30).round(3).to_string(index=False))
print(df[df.name.str.startswith("hold")][cols].round(3).to_string(index=False))
