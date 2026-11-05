"""The live bot: the backtested winner from research/ (see STRATEGY.md).

50% "ETF strategy": 30% trend-filtered 2x risk parity (QLD/UBT/UGL, monthly) + 70% TQQQ while QQQ is in a
           calm uptrend (daily); SHY otherwise.
50% "crypto trend": half BTC, half ETH, each held while it closes above its 50-day average; cash otherwise.

Runs once a day. Signals use completed daily closes only, matching the backtest's "decide at close, trade
next open". On days the stock market is closed (weekends, holidays) only the crypto sleeve is managed.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas as pd
from alpaca.data.enums import Adjustment, DataFeed
from alpaca.data.historical.crypto import CryptoHistoricalDataClient
from alpaca.data.requests import CryptoBarsRequest, StockBarsRequest
from alpaca.data.timeframe import TimeFrame
from alpaca.trading.enums import OrderSide, TimeInForce
from alpaca.trading.requests import MarketOrderRequest

from . import strategies as S
from .broker import Broker
from .config import LOG_DIR

ET = ZoneInfo("America/New_York")

# Chosen in research/maxgrowth.py + maxgrowth_rank.py (highest growth that held up in both 2015-20 and 2021-26).
P = dict(rp_assets=("QQQ", "TLT", "GLD"), rp_lb=63, rp_sma=200, lev={"QQQ": "QLD", "TLT": "UBT", "GLD": "UGL"},
         tv_signal="QQQ", tv_on="TQQQ", tv_sma=150, tv_cap=0.30, rp_share=0.3, off="SHY")
CRYPTO = dict(share=0.50, coins=("BTC/USD", "ETH/USD"), sma=50)  # each coin gets share/len(coins); off = cash
SIGNALS = ["QQQ", "TLT", "GLD", "SHY"]
CASH_BUFFER = 0.01          # keep 1% uninvested for fees/rounding
DRIFT = 0.02                # trade a holding only when it is >2% of equity off target


def log(event: str, **kw):
    LOG_DIR.mkdir(exist_ok=True)
    rec = dict(ts=datetime.now(timezone.utc).isoformat(timespec="seconds"), event=event, **kw)
    with open(LOG_DIR / "bot.jsonl", "a") as f:
        f.write(json.dumps(rec, default=str) + "\n")
    print(f"[{event}] " + ", ".join(f"{k}={v}" for k, v in kw.items()))


# ---------------- signals ----------------
def history(b: Broker, years: int = 2) -> pd.DataFrame:
    """Dividend-adjusted daily closes for the ETF signals, completed sessions only (before today, ET)."""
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


def crypto_history(days: int = 400) -> pd.DataFrame:
    """Daily closes (UTC days) for the crypto sleeve, completed days only."""
    bars = CryptoHistoricalDataClient().get_crypto_bars(CryptoBarsRequest(
        symbol_or_symbols=list(CRYPTO["coins"]), timeframe=TimeFrame.Day,
        start=datetime.now(timezone.utc) - timedelta(days=days))).df.reset_index()
    bars["date"] = pd.to_datetime(bars["timestamp"]).dt.tz_localize(None).dt.normalize()
    px = bars.pivot(index="date", columns="symbol", values="close").sort_index()
    return px[px.index < pd.Timestamp(datetime.now(timezone.utc).date())]


def target_weights(C: pd.DataFrame, today: pd.Timestamp | None = None) -> tuple[dict, dict]:
    """ETF-strategy weights decided at the last completed close (sums to 1). A placeholder row for `today`
    lets the monthly leg recognise whether that close was a month end (exactly as in the backtest)."""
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


def crypto_signal(px: pd.DataFrame) -> tuple[dict, dict]:
    """{coin: True/False} — held while the last completed close is above its n-day average."""
    sma = px.rolling(CRYPTO["sma"]).mean()
    on = {c: bool(px[c].iloc[-1] > sma[c].iloc[-1]) for c in CRYPTO["coins"]}
    diag = {c: f"{px[c].iloc[-1]:,.2f} vs sma{CRYPTO['sma']} {sma[c].iloc[-1]:,.2f} -> {'ON' if on[c] else 'off'}"
            for c in CRYPTO["coins"]}
    return on, dict(crypto_as_of=str(px.index[-1].date()), crypto=diag)


def combine(etf: dict, crypto_on: dict) -> dict:
    """ETF weights scaled to (1 - crypto share); each 'on' coin gets an equal slice; 'off' slices stay cash."""
    out = {k: v * (1 - CRYPTO["share"]) for k, v in etf.items()}
    for coin, on in crypto_on.items():
        if on:
            out[coin] = out.get(coin, 0) + CRYPTO["share"] / len(CRYPTO["coins"])
    return {k: round(v, 4) for k, v in out.items()}


# ---------------- trading ----------------
def _holdings(b: Broker) -> dict:
    """symbol -> market value for stocks and crypto (crypto keyed as 'BTC/USD')."""
    out = {}
    for p in b.positions():
        ac = p.asset_class.value
        if ac == "us_equity":
            out[p.symbol] = float(p.market_value)
        elif ac == "crypto":
            sym = p.symbol if "/" in p.symbol else f"{p.symbol[:-3]}/{p.symbol[-3:]}"
            out[sym] = float(p.market_value)
    return out


def rebalance(b: Broker, target: dict, dry: bool, crypto_only: bool = False):
    eq = b.equity()
    held = _holdings(b)
    plan = []
    for sym in sorted(set(target) | set(held)):
        is_crypto = "/" in sym
        if crypto_only and not is_crypto:
            continue
        want = target.get(sym, 0.0) * eq * (1 - CASH_BUFFER)
        have = held.get(sym, 0.0)
        diff = want - have
        full_exit, new_entry = want == 0 and abs(have) > 1, have == 0 and want > 0
        if abs(diff) > DRIFT * eq or full_exit or new_entry:
            plan.append((sym, diff, full_exit, is_crypto))
    if not plan:
        return log("no_trades", equity=round(eq, 2), reason=f"all holdings within {DRIFT:.0%} of target")
    for sym, diff, full_exit, is_crypto in sorted(plan, key=lambda x: x[1]):  # sells first, then buys
        side = OrderSide.SELL if diff < 0 else OrderSide.BUY
        if is_crypto and side == OrderSide.BUY:
            diff = min(diff, float(b.account().cash) * 0.995)  # crypto buys need settled cash
            if diff < 10:
                log("skip", symbol=sym, reason="not enough cash yet for crypto buy"); continue
        log("order", symbol=sym, side=side.value, notional=round(abs(diff), 2), full_exit=full_exit, dry=dry)
        if dry:
            continue
        try:
            if full_exit:
                b.trading.close_position(sym.replace("/", ""))
            else:
                b.trading.submit_order(MarketOrderRequest(
                    symbol=sym, notional=round(abs(diff), 2), side=side,
                    time_in_force=TimeInForce.GTC if is_crypto else TimeInForce.DAY))
        except Exception as e:
            log("order_error", symbol=sym, error=str(e)[:300])
        if side == OrderSide.SELL:
            time.sleep(2)  # let sells fill before buys spend the cash


def run(b: Broker, dry: bool = False, force: bool = False):
    clock = b.clock()
    market_open = clock.is_open or force
    if b.open_orders() and not dry:
        b.cancel_all()
        log("cancelled_stale_orders")
    etf, diag = target_weights(history(b))
    crypto_on, bdiag = crypto_signal(crypto_history())
    target = combine(etf, crypto_on)
    log("signal", target=target, market_open=market_open, **diag, **bdiag)
    rebalance(b, target, dry, crypto_only=not market_open)
    if not dry:
        time.sleep(5)
    log("done", equity=round(b.equity(), 2), positions={k: round(v, 2) for k, v in _holdings(b).items()})
