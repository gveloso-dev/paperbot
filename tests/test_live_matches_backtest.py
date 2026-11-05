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
    w = S.blend((rp, .5), (tv, .5))
    idx = C.index
    # month ends, days after month ends, and random mid-month days
    checks = [d for i, d in enumerate(idx[300:-1], 300) if idx[i + 1].month != d.month][-12:]
    checks += list(idx[400::97])
    for d in checks:
        i = idx.get_loc(d)
        target, _ = target_weights(C.iloc[: i + 1], today=idx[i + 1])
        expect = {k: round(float(v), 4) for k, v in w.loc[d].items() if v and abs(v) > 1e-6}
        assert target == expect, (d, target, expect)


def test_combine_and_btc_signal():
    from paperbot.live import CRYPTO, btc_signal, combine
    etf = {"QLD": 0.25, "SHY": 0.75}
    on = combine(etf, True)
    assert on == {"QLD": 0.2, "SHY": 0.6, "BTC/USD": 0.2}
    off = combine(etf, False)
    assert off == {"QLD": 0.2, "SHY": 0.8}
    assert abs(sum(on.values()) - 1) < 1e-9 and abs(sum(off.values()) - 1) < 1e-9
    up = pd.Series(range(1, 151), dtype=float, index=pd.date_range("2025-01-01", periods=150))
    assert btc_signal(up)[0] is True
    assert btc_signal(up[::-1].set_axis(up.index))[0] is False
    assert CRYPTO["sma"] == 100 and CRYPTO["share"] == 0.20
