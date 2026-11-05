"""Run every strategy/parameter combo; report in-sample (2007-07..2016), out-of-sample (2017..now) and full."""
from __future__ import annotations

import itertools
import warnings

import pandas as pd

from paperbot import strategies as S
from engine import SPLIT, START, load, run, stats

warnings.filterwarnings("ignore")
C, O = load()


def cands():
    yield "hold", "SPY", S.hold(C, "SPY")
    yield "hold", "QQQ", S.hold(C, "QQQ")
    yield "hold", "60/40 SPY/IEF", S.blend((S.hold(C, "SPY"), .6), (S.hold(C, "IEF"), .4))
    for asset, n, off, band in itertools.product(["SPY", "QQQ", "SSO", "QLD", "UPRO", "TQQQ"], [100, 150, 200],
                                                 ["SHY", "IEF"], [0.0, 0.02]):
        sig = {"SSO": "SPY", "UPRO": "SPY", "QLD": "QQQ", "TQQQ": "QQQ"}.get(asset, asset)
        yield "trend", f"{asset} sig {sig} sma{n} off {off} band {band}", S.trend(C, asset, n, sig, off, band)
    for asset, sig in [("SPY", "SPY"), ("QQQ", "QQQ"), ("QLD", "QQQ"), ("TQQQ", "QQQ"), ("UPRO", "SPY")]:
        yield "trend", f"{asset} sig {sig} sma200 monthly", S.trend(C, asset, 200, sig, "SHY", 0, "monthly")
    for lb, off in itertools.product([126, 189, 252], ["AGG", "SHY"]):
        yield "gem", f"lb {lb} off {off}", S.gem(C, lb, off)
    for k, lbs, af in itertools.product([2, 3, 4], [(63,), (126,), (252,), (21, 63, 126, 252)], [True, False]):
        yield "sector_rot", f"k{k} lbs {lbs} abs {af}", S.rotation(C, S.SECTORS, k, lbs, af)
    gt = ["SPY", "QQQ", "IWM", "EFA", "EEM", "TLT", "GLD", "DBC", "VNQ"]
    for k, lbs, af in itertools.product([1, 2, 3], [(63,), (126,), (21, 63, 126, 252)], [True, False]):
        yield "asset_rot", f"k{k} lbs {lbs} abs {af}", S.rotation(C, gt, k, lbs, af)
    for k, lbs in itertools.product([1, 2], [(63,), (126,), (21, 63, 126, 252)]):
        yield "lev_rot", f"QLD/SSO/TLT/GLD k{k} lbs {lbs}", S.rotation(C, ["QLD", "SSO", "TLT", "GLD"], k, lbs, True)
    yield "faber_gtaa", "5 assets 10m", S.faber_gtaa(C)
    yield "vaa", "G4", S.vaa(C)
    for asset, entry, trade in itertools.product(["SPY", "QQQ"], [5, 10, 20], [None, "lev"]):
        tr = {"SPY": "SSO", "QQQ": "QLD"}[asset] if trade else asset
        yield "rsi2", f"{asset} entry<{entry} trade {tr}", S.rsi2(C, asset, entry, trade=tr)
    for asset, lev2, tgt in [("SPY", "SSO", .10), ("SPY", "SSO", .15), ("SPY", "SSO", .20),
                             ("QQQ", "QLD", .15), ("QQQ", "QLD", .20), ("QQQ", "QLD", .25)]:
        yield "vol_target", f"{asset}/{lev2} {tgt:.0%}", S.vol_target(C, asset, lev2, tgt)
    for sig, on, mid, n, cap in itertools.product(["QQQ", "SPY"], ["lev3", "lev2"], ["base", "off"], [150, 200],
                                                  [0.20, 0.25, 0.30]):
        risk_on = {("QQQ", "lev3"): "TQQQ", ("QQQ", "lev2"): "QLD", ("SPY", "lev3"): "UPRO", ("SPY", "lev2"): "SSO"}[(sig, on)]
        m = sig if mid == "base" else "SHY"
        yield "trend_vol", f"{sig}->{risk_on} mid {m} sma{n} vol<{cap:.0%}", S.trend_vol(C, sig, risk_on, m, n, cap)
    for assets, tgt in [(("SPY", "TLT", "GLD"), None), (("SPY", "TLT", "GLD", "DBC"), None),
                        (("QQQ", "TLT", "GLD"), None), (("SSO", "TLT", "GLD"), None), (("QLD", "TLT", "GLD"), None)]:
        yield "risk_parity", f"{'/'.join(assets)}", S.risk_parity(C, assets, 63, tgt)
    for asset, ni, no in itertools.product(["SPY", "QQQ", "QLD"], [50, 100, 200], [20, 50]):
        yield "donchian", f"{asset} in{ni} out{no}", S.donchian(C, asset, ni, no)
    yield "turn_of_month", "SPY -1/+3", S.turn_of_month(C)


def main():
    spy = run(S.hold(C, "SPY"), C, O)
    rows = []
    for fam, name, w in cands():
        r = run(w, C, O)
        row = dict(family=fam, name=name)
        for tag, seg in (("IS", r.loc[:SPLIT].iloc[:-1]), ("OOS", r.loc[SPLIT:]), ("ALL", r)):
            for k, v in stats(seg, spy).items():
                row[f"{tag}_{k}"] = v
        rows.append(row)
    df = pd.DataFrame(rows)
    df.to_csv("results_sweep.csv", index=False)
    pd.set_option("display.width", 250, "display.max_rows", 400, "display.max_colwidth", 50)
    cols = ["family", "name", "IS_CAGR", "IS_Sharpe", "IS_MaxDD", "OOS_CAGR", "OOS_Sharpe", "OOS_MaxDD",
            "ALL_CAGR", "ALL_Sharpe", "ALL_MaxDD", "ALL_Calmar", "ALL_Yrs_beat_SPY"]
    fmt = df[cols].copy()
    for c in cols[2:]:
        fmt[c] = fmt[c].map(lambda x: f"{x:.2f}" if "Sharpe" in c or "Calmar" in c else f"{x:.1%}")
    print(f"{len(df)} strategies, {START}..{C.index[-1].date()}, split {SPLIT}\n")
    print("== benchmarks"); print(fmt[fmt.family == "hold"].to_string(index=False))
    print("\n== best per family by IN-SAMPLE Sharpe (params chosen without seeing 2017+)")
    best = df.loc[df.groupby("family")["IS_Sharpe"].idxmax()].sort_values("OOS_CAGR", ascending=False)
    print(fmt.loc[best.index].to_string(index=False))
    print("\n== top 25 overall by full-period CAGR (for reference; selection-biased)")
    print(fmt.loc[df.sort_values("ALL_CAGR", ascending=False).index[:25]].to_string(index=False))


if __name__ == "__main__":
    main()
