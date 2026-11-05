from datetime import date, timedelta

from paperbot.broker import Leg, Spread, parse_occ

EXP = date.today() + timedelta(days=30)


def leg(qty, entry, strike, bid, ask, cp="P"):
    return Leg(f"SPY{EXP:%y%m%d}{cp}{int(strike*1000):08d}", qty, entry, EXP, cp, strike, "SPY", bid, ask)


def test_parse_occ():
    assert parse_occ("SPY261127P00650000") == ("SPY", date(2026, 11, 27), "P", 650.0)
    assert parse_occ("junk") is None


def test_put_credit_spread_math():
    s = Spread([leg(-2, 3.00, 700, 1.9, 2.1), leg(2, 1.50, 690, 0.9, 1.1)])
    assert s.is_credit_vertical
    assert s.width == 10 and s.qty == 2
    assert round(s.entry_credit, 2) == 1.50
    assert round(s.mark, 2) == 1.00          # 2.00 - 1.00
    assert round(s.max_loss) == 1700         # (10 - 1.5) * 100 * 2


def test_debit_spread_and_naked():
    debit = Spread([leg(-1, 1.00, 690, 0.9, 1.1), leg(1, 3.00, 700, 2.9, 3.1)])
    assert not debit.is_credit_vertical
    assert round(debit.max_loss) == 200
    assert Spread([leg(-1, 2.0, 700, 1.9, 2.1)]).max_loss == float("inf")
    assert Spread([leg(1, 2.0, 700, 1.9, 2.1)]).max_loss == 200
