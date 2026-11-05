"""Weekly options strategies on a $5,000 account, 2007-07..2026-10.

Each week: open at the last close of the week, expire at the last close of the next week. Prices come
from the calibrated model (optmodel.py) with the WPUT-matched haircut: we sell at model*(1-H)-SLIP and
buy at model*(1+H)+SLIP per share; expiry settles at intrinsic. Stops and profit targets are checked at
each daily close during the week. Sizing: contracts = floor(risk% * equity / max loss per contract).
"""
from __future__ import annotations

import itertools
import warnings

import numpy as np
import pandas as pd

from optmodel import Model, market

warnings.filterwarnings("ignore")
MOD = Model(0.898, -0.114, 0.027)
H, SLIP = 0.06, 0.02
START_EQ = 5000.0
M = market()
IDX = M.index
LAST = [d for i, d in enumerate(IDX[:-1]) if IDX[i + 1].isocalendar().week != d.isocalendar().week]
LAST = [d for d in LAST if d >= pd.Timestamp("2007-06-25")]


def weeks(und):
    px, iv = ("S", "iv7") if und == "SPY" else ("Q", "iv7q")
    out = []
    for e0, e1 in zip(LAST[:-1], LAST[1:]):
        path = M.loc[e0:e1]
        out.append(dict(e0=e0, e1=e1, S=path[px].values, iv=path[iv].values, r=path["r"].values,
                        T=((e1 - path.index).days.values + 0.27) / 365 - np.r_[0, np.zeros(len(path) - 1)]))
    return out


def strike_for_delta(S, T, iv, r, target, cp):
    """Whole-dollar strike whose model |delta| is closest to target (puts below spot, calls above)."""
    ks = np.arange(np.floor(S * 0.75), np.floor(S) + 1) if cp == "P" else np.arange(np.ceil(S), np.ceil(S * 1.25) + 1)
    d = np.abs(MOD.delta(S, ks, T, iv, r, cp))
    return float(ks[np.argmin(np.abs(d - target))])


def vertical_path(w, Ks, Kl, cp):
    """Model mid value (per share) of short Ks / long Kl vertical each day of the week."""
    S, T, iv, r = w["S"], w["T"].copy(), w["iv"], w["r"]
    T[-1] = 0  # expiry close: intrinsic
    vs = np.where(T > 0, MOD.price(S, Ks, T, iv, r, cp), np.maximum((Ks - S) if cp == "P" else (S - Ks), 0))
    vl = np.where(T > 0, MOD.price(S, Kl, T, iv, r, cp), np.maximum((Kl - S) if cp == "P" else (S - Kl), 0))
    return vs, vl


def trade_credit(w, legs, stop, tp):
    """legs: list of (Ks, Kl, cp) credit verticals opened together. Returns per-contract P&L ($), max loss ($), credit."""
    paths = [vertical_path(w, *l) for l in legs]
    credit = sum(vs[0] * (1 - H) - SLIP - (vl[0] * (1 + H) + SLIP) for vs, vl in paths)
    width = max(abs(Ks - Kl) for Ks, Kl, _ in legs)
    if credit <= 0.01:
        return None
    maxloss = (width - credit) * 100
    n = len(w["S"])
    for t in range(1, n):
        mid = sum(vs[t] - vl[t] for vs, vl in paths)
        last = t == n - 1
        if last:
            cost = mid  # settle at intrinsic
        elif (stop and mid >= stop * credit) or (tp and mid <= (1 - tp) * credit):
            cost = sum(vs[t] * (1 + H) + SLIP - max(vl[t] * (1 - H) - SLIP, 0) for vs, vl in paths)
        else:
            continue
        return (credit - min(cost, width)) * 100, maxloss, credit
    return None


def trade_debit(w, Kl, Ks, cp, stop, tp):
    """Long Kl / short Ks debit vertical (bullish call spread when cp=='C' and Ks>Kl)."""
    vl, vs = vertical_path(w, Kl, Ks, cp)  # value of long-short as (vl - vs)
    debit = vl[0] * (1 + H) + SLIP - (vs[0] * (1 - H) - SLIP)
    width = abs(Ks - Kl)
    if debit <= 0.01 or debit >= width:
        return None
    n = len(w["S"])
    for t in range(1, n):
        mid = vl[t] - vs[t]
        if t == n - 1:
            val = mid
        elif (stop and mid <= (1 - stop) * debit) or (tp and mid >= (1 + tp) * debit):
            val = max(vl[t] * (1 - H) - SLIP, 0) - (vs[t] * (1 + H) + SLIP)
        else:
            continue
        return (min(max(val, 0), width) - debit) * 100, debit * 100, -debit
    return None


def filters(und):
    px = M["S"] if und == "SPY" else M["Q"]
    f = {"none": pd.Series(True, index=IDX), "sma20": px > px.rolling(20).mean(), "sma50": px > px.rolling(50).mean(),
         "sma200": px > px.rolling(200).mean(), "vix<25": M["vix"] < 25, "vix<30": M["vix"] < 30,
         "sma50&vix<30": (px > px.rolling(50).mean()) & (M["vix"] < 30)}
    return f


def simulate(trades, mask, risk):
    """trades: list per week of (pnl, maxloss, credit) or None. Compounds a $5k account."""
    eq, curve, wk = START_EQ, [], []
    for t, ok in zip(trades, mask):
        pnl = 0.0
        if t is not None and ok:
            n = int(risk * eq // t[1])
            pnl = n * t[0]
        eq = max(eq + pnl, 0)
        curve.append(eq); wk.append(pnl)
    return np.array(curve), np.array(wk)


def summarize(curve, e1s):
    s = pd.Series(curve, index=e1s)
    rets = s.pct_change().fillna(s.iloc[0] / START_EQ - 1)
    yrs = len(s) / 52.18
    def seg(a, b):
        x = s.loc[a:b]
        if len(x) < 10 or x.iloc[0] <= 0:
            return np.nan
        base = s.loc[:a].iloc[-1] if len(s.loc[:a]) else START_EQ
        return (x.iloc[-1] / base) ** (52.18 / len(x)) - 1 if base > 0 else -1
    cagr = (s.iloc[-1] / START_EQ) ** (1 / yrs) - 1 if s.iloc[-1] > 0 else -1
    dd = (s / np.maximum.accumulate(np.r_[START_EQ, s.values])[1:] - 1).min()
    return dict(CAGR=cagr, MaxDD=dd, IS=seg("2007", "2016"), OOS=seg("2017", "2026"),
                win=(rets > 0).mean(), worst_wk=rets.min(), final=s.iloc[-1])


def main():
    rows = []
    for und in ("SPY", "QQQ"):
        W = weeks(und)
        e0s = [w["e0"] for w in W]; e1s = [w["e1"] for w in W]
        F = {k: v.reindex(e0s).fillna(False).values for k, v in filters(und).items()}
        structs = {}
        # put credit spreads
        for d, wd, stop, tp in itertools.product((0.10, 0.16, 0.20, 0.25, 0.30, 0.40, 0.50), (1, 2, 5, 10), (None, 2, 3), (None, 0.5)):
            tr = []
            for w in W:
                Ks = strike_for_delta(w["S"][0], w["T"][0], w["iv"][0], w["r"][0], d, "P")
                tr.append(trade_credit(w, [(Ks, Ks - wd, "P")], stop, tp))
            structs[("PCS", d, wd, stop, tp)] = tr
        # iron condors
        for d, wd, stop in itertools.product((0.10, 0.16, 0.25), (2, 5), (None, 2)):
            tr = []
            for w in W:
                a = (w["S"][0], w["T"][0], w["iv"][0], w["r"][0])
                Kp, Kc = strike_for_delta(*a, d, "P"), strike_for_delta(*a, d, "C")
                tr.append(trade_credit(w, [(Kp, Kp - wd, "P"), (Kc, Kc + wd, "C")], stop, None))
            structs[("IC", d, wd, stop, None)] = tr
        # bull call debit spreads (aggressive directional)
        for d, wd, stop, tp in itertools.product((0.50, 0.40), (5, 10), (None, 0.5), (None, 1.0)):
            tr = []
            for w in W:
                Kl = strike_for_delta(w["S"][0], w["T"][0], w["iv"][0], w["r"][0], d, "C")
                tr.append(trade_debit(w, Kl, Kl + wd, "C", stop, tp))
            structs[("BCS", d, wd, stop, tp)] = tr
        # trend switch: bull put spread above SMA50, bear call spread below
        px = (M["S"] if und == "SPY" else M["Q"])
        upt = (px > px.rolling(50).mean()).reindex(e0s).values
        for d, wd, stop in itertools.product((0.16, 0.25, 0.30), (2, 5), (None, 2)):
            tr = []
            for w, up in zip(W, upt):
                a = (w["S"][0], w["T"][0], w["iv"][0], w["r"][0])
                if up:
                    K = strike_for_delta(*a, d, "P"); tr.append(trade_credit(w, [(K, K - wd, "P")], stop, None))
                else:
                    K = strike_for_delta(*a, d, "C"); tr.append(trade_credit(w, [(K, K + wd, "C")], stop, None))
            structs[("SWITCH", d, wd, stop, None)] = tr
        print(f"{und}: {len(structs)} structures x {len(W)} weeks priced", flush=True)
        for (kind, d, wd, stop, tp), tr in structs.items():
            fl = ("none", "sma50", "sma200", "vix<30", "sma50&vix<30") if kind != "SWITCH" else ("none", "vix<30")
            for flt, risk in itertools.product(fl, (0.05, 0.10, 0.20, 0.30, 0.50)):
                curve, _ = simulate(tr, F[flt], risk)
                rows.append(dict(und=und, kind=kind, delta=d, width=wd, stop=stop, tp=tp, filter=flt, risk=risk,
                                 **summarize(curve, e1s)))
    df = pd.DataFrame(rows)
    df.to_csv("results_options.csv", index=False)
    print(f"{len(df)} options strategy variants")


if __name__ == "__main__":
    main()
