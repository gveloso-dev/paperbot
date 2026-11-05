"""The live signal code must reproduce the backtest's weights exactly on historical dates."""
from pathlib import Path

import pandas as pd
import pytest

from paperbot import strategies as S
from paperbot.live import P, target_weights

DATA = Path(__file__).resolve().parents[1] / "data" / "adj.parquet"


@pytest.mark.skipif(not DATA.exists(), reason="research data not downloaded")
def test_live_equals_backtest():
    C = pd.read_parquet(DATA)[["QQQ", "TLT", "GLD", "SHY"]].ffill().loc["2010":]
    rp = S.rp_trend(C, P["rp_assets"], lb=P["rp_lb"], n=P["rp_sma"], trade=P["lev"], off=P["off"])
    tv = S.trend_vol(C, P["tv_signal"], P["tv_on"], P["off"], P["tv_sma"], P["tv_cap"], off=P["off"])
    w = S.blend((rp, P["rp_share"]), (tv, 1 - P["rp_share"]))
    idx = C.index
    # month ends, days after month ends, and random mid-month days
    checks = [d for i, d in enumerate(idx[300:-1], 300) if idx[i + 1].month != d.month][-12:]
    checks += list(idx[400::97])
    for d in checks:
        i = idx.get_loc(d)
        target, _ = target_weights(C.iloc[: i + 1], today=idx[i + 1])
        expect = {k: round(float(v), 4) for k, v in w.loc[d].items() if v and abs(v) > 1e-6}
        assert target == expect, (d, target, expect)


def test_combine_and_crypto_signal():
    from paperbot.live import CRYPTO, combine, crypto_signal
    etf = {"TQQQ": 0.7, "SHY": 0.3}
    both = combine(etf, {"BTC/USD": True, "ETH/USD": True})
    assert both == {"TQQQ": 0.35, "SHY": 0.15, "BTC/USD": 0.25, "ETH/USD": 0.25}
    one = combine(etf, {"BTC/USD": True, "ETH/USD": False})
    assert one == {"TQQQ": 0.35, "SHY": 0.15, "BTC/USD": 0.25}          # ETH slice stays in cash
    assert abs(sum(both.values()) - 1) < 1e-9
    idx = pd.date_range("2025-01-01", periods=120)
    px = pd.DataFrame({"BTC/USD": range(1, 121), "ETH/USD": range(120, 0, -1)}, index=idx, dtype=float)
    on, _ = crypto_signal(px)
    assert on == {"BTC/USD": True, "ETH/USD": False}
    assert CRYPTO["sma"] == 50 and CRYPTO["share"] == 0.5
