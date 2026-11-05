"""Weekly option pricing model: Black-Scholes with ATM vol from the VIX9D/VIX indexes plus a fitted skew.

sigma(K) = atm * (1 + a*x + b*x^2), x = ln(K/S) / (atm*sqrt(T)), atm = k * IV7, where IV7 is VIX9D
(or VIX scaled by a fitted ratio before 2011). Parameters are fitted on real SPY weekly option bars
(Alpaca, Feb 2024 onward) and checked against Cboe's WPUT index (2006 onward)."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import norm

DATA = Path(__file__).resolve().parents[1] / "data"


def bs(S, K, T, sig, r, cp):
    S, K, T, sig = map(np.asarray, (S, K, T, sig))
    T = np.maximum(T, 1e-6)
    d1 = (np.log(S / K) + (r + sig ** 2 / 2) * T) / (sig * np.sqrt(T))
    d2 = d1 - sig * np.sqrt(T)
    call = S * norm.cdf(d1) - K * np.exp(-r * T) * norm.cdf(d2)
    put = K * np.exp(-r * T) * norm.cdf(-d2) - S * norm.cdf(-d1)
    return np.where(np.asarray(cp) == "C", call, put)


def bs_delta(S, K, T, sig, r, cp):
    T = np.maximum(T, 1e-6)
    d1 = (np.log(S / K) + (r + sig ** 2 / 2) * T) / (sig * np.sqrt(T))
    return np.where(np.asarray(cp) == "C", norm.cdf(d1), norm.cdf(d1) - 1)


def market():
    """Daily unadjusted SPY/QQQ OHLC, rates, IV7 series (VIX9D, back-filled from VIX by fitted ratio)."""
    raw = pd.read_parquet(DATA / "raw_ohlc.parquet")
    vol = pd.read_parquet(DATA / "vol_indexes.parquet")
    df = pd.DataFrame({"S": raw["Close"]["SPY"], "Q": raw["Close"]["QQQ"], "SO": raw["Open"]["SPY"],
                       "QO": raw["Open"]["QQQ"], "r": raw["Close"]["^IRX"] / 100}).dropna(subset=["S"])
    v = vol.reindex(df.index).ffill()
    both = v[["^VIX9D", "^VIX"]].dropna()
    # ratio VIX9D/VIX depends on the VIX level (inverted term structure when VIX is high): fit log-linear
    coef = np.polyfit(np.log(both["^VIX"]), np.log(both["^VIX9D"] / both["^VIX"]), 1)
    ratio = np.exp(np.polyval(coef, np.log(v["^VIX"])))
    df["iv7"] = (v["^VIX9D"].fillna(v["^VIX"] * ratio)) / 100
    # QQQ: VXN (30d) scaled by the same short-term ratio
    df["iv7q"] = (v["^VXN"] * (df["iv7"] * 100 / v["^VIX"])) / 100
    df["vix"] = v["^VIX"]
    df["r"] = df["r"].ffill().fillna(0.02)
    return df


class Model:
    def __init__(self, k=1.0, a=-0.15, b=0.05):
        self.k, self.a, self.b = k, a, b

    def sigma(self, S, K, T, iv7):
        atm = self.k * np.asarray(iv7)
        x = np.log(np.asarray(K) / np.asarray(S)) / (atm * np.sqrt(np.maximum(T, 1e-6)))
        return np.clip(atm * (1 + self.a * x + self.b * x ** 2), 0.03, 3.0)

    def price(self, S, K, T, iv7, r, cp):
        return bs(S, K, T, self.sigma(S, K, T, iv7), r, cp)

    def delta(self, S, K, T, iv7, r, cp):
        return bs_delta(S, K, T, self.sigma(S, K, T, iv7), r, cp)


def calib_frame():
    bars = pd.read_parquet(DATA / "opt_bars.parquet")
    m = market()
    bars = bars.join(m[["S", "iv7", "r"]], on="date")
    bars["T"] = ((bars["expiry"] - bars["date"]).dt.days + 0.27) / 365  # close -> expiry close (6.5h of a day)
    return bars[(bars["date"] < bars["expiry"]) & (bars["volume"] >= 50) & (bars["close"] >= 0.05)].dropna()


def fit():
    f = calib_frame()
    def loss(p):
        mod = Model(*p)
        pred = mod.price(f.S, f.K, f["T"], f.iv7, f.r, f.cp)
        return np.mean(np.log((pred + 0.02) / (f.close + 0.02)) ** 2)
    res = minimize(loss, [1.0, -0.15, 0.05], method="Nelder-Mead", options=dict(maxiter=2000, xatol=1e-4, fatol=1e-7))
    return Model(*res.x), f


if __name__ == "__main__":
    mod, f = fit()
    print(f"fitted: k={mod.k:.3f} a={mod.a:.3f} b={mod.b:.3f} on {len(f)} real option prices")
    f["pred"] = mod.price(f.S, f.K, f["T"], f.iv7, f.r, f.cp)
    f["mny"] = (f.K / f.S - 1).round(2)
    f["dte"] = (f.expiry - f.date).dt.days
    g = f.groupby(["cp", "mny"]).apply(lambda d: pd.Series(dict(n=len(d), real=d.close.median(), model=d.pred.median(),
                                                                med_err=((d.pred - d.close) / d.close).median())))
    print(g.round(3).to_string())
    # what matters most: credit of put spreads (sell K1, buy K1-$5) at entry (dte >= 6)
    e = f[f.dte >= 6]
    pairs = []
    for (d, exp), grp in e[e.cp == "P"].groupby(["date", "expiry"]):
        gg = grp.set_index("K")
        for K1 in gg.index:
            for w in (2, 5, 10):
                if K1 - w in gg.index:
                    pairs.append(dict(w=w, mny=round(K1 / gg.loc[K1, "S"] - 1, 2), real=gg.loc[K1, "close"] - gg.loc[K1 - w, "close"],
                                      model=gg.loc[K1, "pred"] - gg.loc[K1 - w, "pred"]))
    p = pd.DataFrame(pairs)
    if len(p):
        print("\nentry-day put credit spreads, real vs model (median):")
        print(p.groupby(["mny"]).agg(n=("real", "size"), real=("real", "median"), model=("model", "median")).round(3).to_string())
