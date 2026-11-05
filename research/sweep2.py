"""Second round: leveraged / trend-filtered risk parity, blends, and the dot-com stress test (1999-2007)."""
import warnings
import pandas as pd
from paperbot import strategies as S
from engine import SPLIT, START, add_lev, load, run, stats
warnings.filterwarnings("ignore")
C, O = load()
for name, base in (("UBT", "TLT"), ("UGL", "GLD"), ("UST", "IEF")):
    C, O = add_lev(C, O, name, base, 2, 0.02)
spy = run(S.hold(C, "SPY"), C, O)

L2 = {"QQQ": "QLD", "SPY": "SSO", "TLT": "UBT", "GLD": "UGL", "IEF": "UST"}
cands = {
    "SPY buy&hold": S.hold(C, "SPY"),
    "QQQ buy&hold": S.hold(C, "QQQ"),
    "RP QQQ/TLT/GLD": S.risk_parity(C, ("QQQ", "TLT", "GLD")),
    "RP 2x QLD/UBT/UGL": S.risk_parity(C, ("QLD", "UBT", "UGL")),
    "RP 2x SSO/UBT/UGL": S.risk_parity(C, ("SSO", "UBT", "UGL")),
    "RP-trend QQQ/TLT/GLD": S.rp_trend(C, ("QQQ", "TLT", "GLD")),
    "RP-trend 2x QQQ/TLT/GLD": S.rp_trend(C, ("QQQ", "TLT", "GLD"), trade=L2),
    "RP-trend 2x SPY/TLT/GLD": S.rp_trend(C, ("SPY", "TLT", "GLD"), trade=L2),
    "RP-trend 2x QQQ/IEF/GLD": S.rp_trend(C, ("QQQ", "IEF", "GLD"), trade=L2),
    "RP-trend 2x QQQ/SPY/TLT/GLD": S.rp_trend(C, ("QQQ", "SPY", "TLT", "GLD"), trade=L2),
    "RP-trend 2x sma150": S.rp_trend(C, ("QQQ", "TLT", "GLD"), n=150, trade=L2),
    "RP-trend 2x sma100": S.rp_trend(C, ("QQQ", "TLT", "GLD"), n=100, trade=L2),
    "RP-trend 2x lb126": S.rp_trend(C, ("QQQ", "TLT", "GLD"), lb=126, trade=L2),
    "TV QQQ->QLD sma150 v<30%": S.trend_vol(C, "QQQ", "QLD", "SHY", 150, 0.30),
    "VT QQQ/QLD 20%": S.vol_target(C, "QQQ", "QLD", 0.20),
}
cands["Blend 50 RP-trend2x + 50 TV-QLD"] = S.blend((cands["RP-trend 2x QQQ/TLT/GLD"], .5), (cands["TV QQQ->QLD sma150 v<30%"], .5))
cands["Blend 50 RP2x + 50 TV-QLD"] = S.blend((cands["RP 2x QLD/UBT/UGL"], .5), (cands["TV QQQ->QLD sma150 v<30%"], .5))

rows = []
for name, w in cands.items():
    r = run(w, C, O)
    row = {"name": name}
    for tag, seg in (("IS", r.loc[:SPLIT].iloc[:-1]), ("OOS", r.loc[SPLIT:]), ("ALL", r)):
        for k, v in stats(seg, spy).items():
            row[f"{tag}_{k}"] = v
    rows.append(row)
df = pd.DataFrame(rows)
cols = ["name", "IS_CAGR", "IS_Sharpe", "IS_MaxDD", "OOS_CAGR", "OOS_Sharpe", "OOS_MaxDD", "ALL_CAGR", "ALL_Vol",
        "ALL_Sharpe", "ALL_MaxDD", "ALL_Calmar", "ALL_Worst_Yr", "ALL_Yrs_beat_SPY"]
pd.set_option("display.width", 250)
print(df[cols].round(3).to_string(index=False))

print("\n== dot-com stress test 1999-04..2007-06 (no params were chosen on this period; SHY=0% before 2002-07, TLT/GLD absent)")
spy_e = run(S.hold(C, "SPY"), C, O, start="1999-04-01", end="2007-06-30")
early = {
    "SPY": S.hold(C, "SPY"), "QQQ": S.hold(C, "QQQ"),
    "TV QQQ->QLD sma150 v<30%": cands["TV QQQ->QLD sma150 v<30%"],
    "VT QQQ/QLD 20%": cands["VT QQQ/QLD 20%"],
    "trend QLD sma150": S.trend(C, "QLD", 150, "QQQ"),
    "trend TQQQ sma150": S.trend(C, "TQQQ", 150, "QQQ"),
}
for n, w in early.items():
    s = stats(run(w, C, O, start="1999-04-01", end="2007-06-30"), spy_e)
    print(f"  {n:<28} CAGR {s['CAGR']:6.1%}  Sharpe {s['Sharpe']:5.2f}  MaxDD {s['MaxDD']:6.1%}  worst yr {s['Worst_Yr']:6.1%}")
