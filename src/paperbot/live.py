"""The live bot: the backtested winner from research/ ("RP-trend 2x + QQQ trend/vol", see STRATEGY.md).

Runs once per trading day after the open. Signals use completed daily closes only (yesterday and earlier),
matching the backtest's "decide at close, trade next open". It computes target weights with the same
functions the backtest used (paperbot.strategies), then rebalances the account toward them.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas as pd
from alpaca.data.enums import Adjustment, DataFeed
from alpaca.data.requests import StockBarsRequest
from alpaca.data.timeframe import TimeFrame

from . import strategies as S
from .broker import Broker
from .config import LOG_DIR

ET = ZoneInfo("America/New_York")

# Chosen in research/robust.py; every neighbouring setting also beat SPY (see STRATEGY.md).
P = dict(rp_assets=("QQQ", "TLT", "GLD"), rp_lb=63, rp_sma=200, lev={"QQQ": "QLD", "TLT": "UBT", "GLD": "UGL"},
         tv_signal="QQQ", tv_on="QLD", tv_sma=150, tv_cap=0.30, rp_share=0.5, off="SHY")
SIGNALS = ["QQQ", "TLT", "GLD", "SHY"]
CASH_BUFFER = 0.01          # keep 1% uninvested for fees/rounding
DRIFT = 0.02                # rebalance a holding only when it is >2% of equity off target


def log(event: str, **kw):
    LOG_DIR.mkdir(exist_ok=True)
    rec = dict(ts=datetime.now(timezone.utc).isoformat(timespec="seconds"), event=event, **kw)
    with open(LOG_DIR / "bot.jsonl", "a") as f:
        f.write(json.dumps(rec, default=str) + "\n")
    print(f"[{event}] " + ", ".join(f"{k}={v}" for k, v in kw.items()))


def history(b: Broker, years: int = 2) -> pd.DataFrame:
    """Dividend-adjusted daily closes for the signal ETFs, completed sessions only (before today, ET)."""
    start = datetime.now(ET) - timedelta(days=365 * years)
    req = dict(symbol_or_symbols=SIGNALS, timeframe=TimeFrame.Day, start=start, adjustment=Adjustment.ALL)
    try:
        bars = b.stocks.get_stock_bars(StockBarsRequest(feed=DataFeed.SIP, **req))
    except Exception:  # free plans may refuse recent SIP data; IEX closes are fine for daily signals
        bars = b.stocks.get_stock_bars(StockBarsRequest(feed=DataFeed.IEX, **req))
    df = bars.df.reset_index()
    df["date"] = pd.to_datetime(df["timestamp"]).dt.tz_convert(ET).dt.tz_localize(None).dt.normalize()
    C = df.pivot(index="date", columns="symbol", values="close").sort_index()
    today = pd.Timestamp(datetime.now(ET).date())
    return C[C.index < today].ffill()


def target_weights(C: pd.DataFrame, today: pd.Timestamp | None = None) -> tuple[dict, dict]:
    """Weights decided at the last completed close. A placeholder row for `today` lets the monthly
    leg recognise whether that close was a month end (exactly as in the backtest)."""
    today = today or pd.Timestamp(datetime.now(ET).date())
    C2 = pd.concat([C, pd.DataFrame(index=[today], columns=C.columns, dtype=float)]).ffill()
    rp = S.rp_trend(C2, P["rp_assets"], lb=P["rp_lb"], n=P["rp_sma"], trade=P["lev"], off=P["off"])
    tv = S.trend_vol(C2, P["tv_signal"], P["tv_on"], P["off"], P["tv_sma"], P["tv_cap"], off=P["off"])
    w = S.blend((rp, P["rp_share"]), (tv, 1 - P["rp_share"]))
    last = C.index[-1]
    target = {k: round(float(v), 4) for k, v in w.loc[last].items() if v and abs(v) > 1e-6}
    px = C[P["tv_signal"]]
    diag = dict(as_of=str(last.date()), qqq=round(float(px.iloc[-1]), 2),
                qqq_sma150=round(float(px.rolling(P["tv_sma"]).mean().iloc[-1]), 2),
                qqq_vol20=round(float(px.pct_change().rolling(20).std().iloc[-1] * 252 ** 0.5), 3),
                rp_leg={k: round(float(v), 3) for k, v in rp.loc[last].items() if v},
                tv_leg={k: round(float(v), 3) for k, v in tv.loc[last].items() if v})
    return target, diag


def rebalance(b: Broker, target: dict, dry: bool):
    eq = b.equity()
    held = {s: float(p.market_value) for s, p in b.stock_positions().items()}
    plan = []
    for sym in sorted(set(target) | set(held)):
        want = target.get(sym, 0.0) * eq * (1 - CASH_BUFFER)
        have = held.get(sym, 0.0)
        diff = want - have
        full_exit, new_entry = want == 0 and have != 0, have == 0 and want > 0
        if abs(diff) > DRIFT * eq or full_exit or new_entry:
            plan.append((sym, diff, full_exit))
    if not plan:
        return log("no_trades", equity=round(eq, 2), reason=f"all holdings within {DRIFT:.0%} of target")
    for sym, diff, full_exit in sorted(plan, key=lambda x: x[1]):  # sells first, freeing cash for buys
        side = "sell" if diff < 0 else "buy"
        log("order", symbol=sym, side=side, notional=round(abs(diff), 2), full_exit=full_exit, dry=dry)
        if dry:
            continue
        if full_exit:
            b.trading.close_position(sym)
        elif side == "sell":
            qty = round(abs(diff) / b.price(sym), 4)
            b.submit_stock(sym, qty, "sell")
        else:
            b.trading.submit_order(_notional_buy(sym, abs(diff)))


def _notional_buy(sym, notional):
    from alpaca.trading.enums import OrderSide, TimeInForce
    from alpaca.trading.requests import MarketOrderRequest
    return MarketOrderRequest(symbol=sym, notional=round(notional, 2), side=OrderSide.BUY, time_in_force=TimeInForce.DAY)


def run(b: Broker, dry: bool = False, force: bool = False):
    clock = b.clock()
    if not clock.is_open and not force:
        return log("market_closed", next_open=clock.next_open)
    if b.open_orders() and not dry:
        b.cancel_all()
        log("cancelled_stale_orders")
    C = history(b)
    target, diag = target_weights(C)
    log("signal", target=target, **diag)
    rebalance(b, target, dry)
    if not dry:
        import time
        time.sleep(5)
    log("done", equity=round(b.equity(), 2), positions={s: round(float(p.market_value), 2)
                                                       for s, p in b.stock_positions().items()})
