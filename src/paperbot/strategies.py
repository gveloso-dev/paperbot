"""Strategy library. Each function returns a DataFrame of target weights indexed by date, decided with
data up to and including that day's close (the engine trades them at the next open)."""
from __future__ import annotations

import numpy as np
import pandas as pd

SECTORS = "XLK XLF XLE XLV XLY XLP XLI XLB XLU".split()


# ---------- helpers ----------
def month_end(idx: pd.DatetimeIndex) -> pd.Series:
    s = pd.Series(idx, index=idx)
    return s.groupby([idx.year, idx.month]).transform("max") == s


def sma(C, n):
    return C.rolling(n).mean()


def mom(C, n):
    return C / C.shift(n) - 1


def rsi(s: pd.Series, n=2):
    d = s.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn)


def W(C, cols):
    return pd.DataFrame(np.nan, index=C.index, columns=cols)


def monthly(C, fn, cols):
    """Call fn(date) -> {ticker: weight} on month ends; hold in between."""
    w = W(C, cols)
    for d in C.index[month_end(C.index)]:
        row = fn(d)
        if row is not None:
            w.loc[d] = 0.0
            for k, v in row.items():
                w.loc[d, k] = w.loc[d, k] + v
    return w.ffill()


# ---------- strategies ----------
def hold(C, asset="SPY"):
    w = W(C, [asset]); w[asset] = 1.0
    return w


def trend(C, asset="SPY", n=200, signal=None, off="SHY", band=0.0, freq="daily"):
    """Hold `asset` while `signal` closes above its n-day SMA (with hysteresis band), else `off`."""
    sig = C[signal or asset]
    up, dn = sig > sma(sig, n) * (1 + band), sig < sma(sig, n) * (1 - band)
    state = pd.Series(np.where(up, 1.0, np.where(dn, 0.0, np.nan)), index=C.index).ffill().fillna(0)
    if freq == "monthly":
        state = state.where(month_end(C.index)).ffill().fillna(0)
    w = W(C, [asset, off]); w[asset] = state; w[off] = 1 - state
    return w


def gem(C, lb=252, off="AGG"):
    """Antonacci dual momentum: US vs intl relative momentum, T-bill absolute filter."""
    m = mom(C, lb)
    def f(d):
        if m.loc[d, ["SPY", "SHY"]].isna().any():
            return None
        if m.loc[d, "SPY"] > m.loc[d, "SHY"]:
            return {"SPY" if m.loc[d, "SPY"] >= m.loc[d, "EFA"] else "EFA": 1.0}
        return {off: 1.0}
    return monthly(C, f, ["SPY", "EFA", off])


def rotation(C, universe, k=3, lbs=(21, 63, 126, 252), abs_filter=True, off="SHY"):
    """Top-k by average momentum over several lookbacks, monthly; slots failing absolute momentum go to `off`."""
    score = sum(mom(C[universe], n) for n in lbs) / len(lbs)
    cash_score = sum(mom(C[[off]], n) for n in lbs)[off] / len(lbs)
    def f(d):
        s = score.loc[d].dropna()
        if len(s) < k:
            return None
        out = {}
        for t in s.nlargest(k).index:
            dest = t if (not abs_filter or s[t] > cash_score.loc[d]) else off
            out[dest] = out.get(dest, 0) + 1 / k
        return out
    return monthly(C, f, list(universe) + [off])


def faber_gtaa(C, assets=("SPY", "EFA", "IEF", "DBC", "VNQ"), n=210, off="SHY"):
    """Faber GTAA: equal weight; each asset held only above its 10-month SMA."""
    ma = sma(C[list(assets)], n)
    def f(d):
        out = {}
        for a in assets:
            dest = a if C.loc[d, a] > ma.loc[d, a] else off
            out[dest] = out.get(dest, 0) + 1 / len(assets)
        return out
    return monthly(C, f, list(assets) + [off])


def vaa(C, offensive=("SPY", "EFA", "EEM", "AGG"), defensive=("LQD", "IEF", "SHY")):
    """Keller's Vigilant Asset Allocation (G4): 13612W momentum, all-or-nothing breadth."""
    s = 12 * mom(C, 21) + 4 * mom(C, 63) + 2 * mom(C, 126) + mom(C, 252)
    def f(d):
        o, de = s.loc[d, list(offensive)], s.loc[d, list(defensive)]
        if o.isna().any() or de.isna().any():
            return None
        return {o.idxmax(): 1.0} if (o > 0).all() else {de.idxmax(): 1.0}
    return monthly(C, f, list(offensive) + list(defensive))


def rsi2(C, asset="SPY", entry=10, exit_sma=5, trend_n=200, trade=None, off="SHY"):
    """Connors RSI(2) pullback: buy when RSI2 < entry in an uptrend; exit on close above the 5-day SMA."""
    px = C[asset]; trade = trade or asset
    r, ma_t, ma_x = rsi(px, 2), sma(px, trend_n), sma(px, exit_sma)
    pos, state = [], 0.0
    for i in range(len(px)):
        if state == 0 and r.iloc[i] < entry and px.iloc[i] > ma_t.iloc[i]:
            state = 1.0
        elif state == 1 and px.iloc[i] > ma_x.iloc[i]:
            state = 0.0
        pos.append(state)
    pos = pd.Series(pos, index=C.index)
    w = W(C, [trade, off]); w[trade] = pos; w[off] = 1 - pos
    return w


def vol_target(C, asset="SPY", lev2="SSO", target=0.15, lb=20, max_exp=2.0, off="SHY"):
    """Scale exposure to target volatility; above 1x, mix in the 2x ETF."""
    rv = C[asset].pct_change().rolling(lb).std() * np.sqrt(252)
    e = (target / rv).clip(upper=max_exp).fillna(0)
    w = W(C, [asset, lev2, off])
    w[lev2] = (e - 1).clip(lower=0)
    w[asset] = np.where(e <= 1, e, 2 - e)
    w[off] = (1 - e).clip(lower=0)
    return w


def trend_vol(C, signal="QQQ", risk_on="TQQQ", mid="QQQ", n=200, vol_cap=0.25, lb=20, off="SHY"):
    """Leveraged when in an uptrend AND calm; unlevered when uptrend but volatile; else off."""
    px = C[signal]
    rv = px.pct_change().rolling(lb).std() * np.sqrt(252)
    upt = px > sma(px, n)
    w = W(C, list(dict.fromkeys([risk_on, mid, off]))).fillna(0)
    calm = upt & (rv < vol_cap)
    w[risk_on] = calm.astype(float)
    if mid != risk_on:
        w[mid] = (upt & ~calm).astype(float)
    w[off] = (~upt).astype(float)
    return w


def risk_parity(C, assets=("SPY", "TLT", "GLD"), lb=63, target=None, lev_map=None):
    """Inverse-volatility weights, monthly. Optional vol target scales total exposure (<=1)."""
    rv = C[list(assets)].pct_change().rolling(lb).std() * np.sqrt(252)
    def f(d):
        v = rv.loc[d]
        if v.isna().any():
            return None
        iw = (1 / v) / (1 / v).sum()
        if target:
            port = np.sqrt((iw ** 2 * v ** 2).sum())  # ignores correlation (conservative-ish)
            scale = min(1.0, target / port)
            out = (iw * scale).to_dict(); out["SHY"] = 1 - scale
            return out
        return iw.to_dict()
    return monthly(C, f, list(assets) + ["SHY"])


def donchian(C, asset="SPY", n_in=100, n_out=50, off="SHY"):
    px = C[asset]
    hi, lo = px.rolling(n_in).max(), px.rolling(n_out).min()
    state = pd.Series(np.where(px >= hi, 1.0, np.where(px <= lo, 0.0, np.nan)), index=C.index).ffill().fillna(0)
    w = W(C, [asset, off]); w[asset] = state; w[off] = 1 - state
    return w


def turn_of_month(C, asset="SPY", before=1, after=3, off="SHY"):
    idx = C.index
    pos_in_month = pd.Series(1, index=idx).groupby([idx.year, idx.month]).cumcount()
    from_end = pd.Series(1, index=idx).groupby([idx.year, idx.month]).cumcount(ascending=False)
    # decided at close t for day t+1: in-window if t+1 is among last `before` or first `after` days
    nxt_pos, nxt_end = pos_in_month.shift(-1), from_end.shift(-1)
    on = ((nxt_end < before) | (nxt_pos < after)).astype(float).fillna(0)
    w = W(C, [asset, off]); w[asset] = on; w[off] = 1 - on
    return w


def blend(*ws_and_weights):
    """Combine strategies: blend((w1, 0.5), (w2, 0.5))."""
    cols = sorted(set().union(*[w.columns for w, _ in ws_and_weights]))
    out = None
    for w, a in ws_and_weights:
        x = w.reindex(columns=cols).fillna(0) * a
        out = x if out is None else out.add(x, fill_value=0)
    return out


def rp_trend(C, assets=("QQQ", "TLT", "GLD"), lb=63, n=200, trade=None, off="SHY"):
    """Risk parity on `assets`, but each sleeve sits in `off` while its asset is below its n-day SMA.
    `trade` maps signal asset -> instrument actually held (e.g. leveraged versions)."""
    trade = trade or {}
    rv = C[list(assets)].pct_change().rolling(lb).std() * np.sqrt(252)
    ma = sma(C[list(assets)], n)
    def f(d):
        v = rv.loc[d]
        if v.isna().any() or ma.loc[d].isna().any():
            return None
        iw = (1 / v) / (1 / v).sum()
        out = {}
        for a in assets:
            dest = trade.get(a, a) if C.loc[d, a] > ma.loc[d, a] else off
            out[dest] = out.get(dest, 0) + iw[a]
        return out
    cols = list(dict.fromkeys([trade.get(a, a) for a in assets] + [off]))
    return monthly(C, f, cols)
