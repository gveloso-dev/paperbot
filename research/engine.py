"""Backtest engine: target weights decided at close t are traded at the open of t+1.

Return on day t+1 = overnight leg on the old weights (close t -> open t+1), then intraday leg on the new
weights (open t+1 -> close t+1). Costs: COST_BPS per unit of turnover. Weight drift between signal
changes is ignored (weights treated as rebalanced daily, cost charged only on target changes).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

COST_BPS = 5
START, SPLIT = "2007-07-01", "2017-01-01"
CASH = "SHY"
DATA = Path(__file__).resolve().parents[1] / "data"


def load():
    C = pd.read_parquet(DATA / "adj.parquet")
    O = pd.read_parquet(DATA / "adjopen.parquet")
    C, O = C.ffill(), O.fillna(C)
    # synthetic leveraged series before the real ETFs exist (and checked against them)
    rf = C["BIL"].pct_change().fillna(C["SHY"].pct_change()).fillna(0).clip(-0.002, 0.002)
    for lev, base, k, fee in (("TQQQ", "QQQ", 3, 0.0295), ("UPRO", "SPY", 3, 0.0291),
                              ("QLD", "QQQ", 2, 0.0215), ("SSO", "SPY", 2, 0.0209)):  # fee + calibrated borrow drag
        rb_c = C[base].pct_change().fillna(0)
        syn_ret = k * rb_c - (k - 1) * rf - fee / 252
        syn_c = (1 + syn_ret).cumprod() * 100
        # intraday leg: k x base intraday return; overnight implied by close series
        syn_o = syn_c.shift(1) * (1 + k * (C[base].shift(1).rdiv(O[base]) - 1))
        syn_o.iloc[0] = syn_c.iloc[0]
        first = C[lev].first_valid_index()
        if first is not None:
            scale = C[lev].loc[first] / syn_c.loc[first]
            C[lev] = C[lev].where(C.index >= first, syn_c * scale)
            O[lev] = O[lev].where(O.index >= first, syn_o * scale)
        else:
            C[lev], O[lev] = syn_c, syn_o
    return C, O


def add_lev(C, O, name, base, k, fee=0.02):
    """Synthetic k-x daily-reset ETF on `base` (fee incl. calibrated borrow drag); uses real ETF where it exists."""
    rf = C["BIL"].pct_change().fillna(C["SHY"].pct_change()).fillna(0).clip(-0.002, 0.002)
    ret = k * C[base].pct_change().fillna(0) - (k - 1) * rf - fee / 252
    syn_c = (1 + ret).cumprod() * 100
    syn_o = syn_c.shift(1) * (1 + k * (O[base] / C[base].shift(1) - 1))
    syn_o = syn_o.fillna(syn_c)
    C[name], O[name] = syn_c.where(C[base].notna()), syn_o.where(C[base].notna())
    return C, O


def run(weights: pd.DataFrame, C: pd.DataFrame, O: pd.DataFrame, start=START, end=None, cost_bps=COST_BPS):
    w = weights.reindex(C.index).ffill().fillna(0.0)
    cols = [c for c in w.columns if (w[c] != 0).any()]
    w = w[cols]
    night = (O[cols] / C[cols].shift(1) - 1).fillna(0)
    day = (C[cols] / O[cols] - 1).fillna(0)
    # Decided at close t, traded at open t+1. On day d: the intraday leg uses weights decided at close
    # d-1 (shift 1); the overnight leg uses weights still held from the open of d-1 (shift 2).
    w_new = w.shift(1).fillna(0)
    w_old = w.shift(2).fillna(0)
    r = (1 + (w_old * night).sum(1)) * (1 + (w_new * day).sum(1)) - 1
    turnover = (w_new - w_old).abs().sum(1)
    r = r - turnover * cost_bps / 1e4
    r = r.loc[start:end]
    return r


def stats(r: pd.Series, bench: pd.Series | None = None) -> dict:
    r = r.dropna()
    if len(r) < 50:
        return {}
    eq = (1 + r).cumprod()
    yrs = len(r) / 252
    cagr = eq.iloc[-1] ** (1 / yrs) - 1
    vol = r.std() * np.sqrt(252)
    sharpe = r.mean() / r.std() * np.sqrt(252) if r.std() else 0
    down = r[r < 0].std() * np.sqrt(252)
    dd = (eq / eq.cummax() - 1).min()
    yearly = (1 + r).groupby(r.index.year).prod() - 1
    out = dict(CAGR=cagr, Vol=vol, Sharpe=sharpe, Sortino=(r.mean() * 252 / down if down else 0),
               MaxDD=dd, Calmar=(cagr / -dd if dd else 0), Worst_Yr=yearly.min())
    if bench is not None:
        b = bench.reindex(r.index).fillna(0)
        by = (1 + b).groupby(b.index.year).prod() - 1
        out["Yrs_beat_SPY"] = (yearly > by).mean()
    return out
