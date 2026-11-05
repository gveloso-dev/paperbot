"""Thin wrapper over alpaca-py: account state, quotes, option chains, spread grouping and orders."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from alpaca.data.historical.option import OptionHistoricalDataClient
from alpaca.data.historical.stock import StockHistoricalDataClient
from alpaca.data.requests import (OptionChainRequest, OptionLatestQuoteRequest, StockBarsRequest,
                                  StockLatestTradeRequest)
from alpaca.data.timeframe import TimeFrame
from alpaca.trading.client import TradingClient
from alpaca.trading.enums import (ContractType, OrderClass, OrderSide, OrderType, PositionIntent,
                                  QueryOrderStatus, TimeInForce)
from alpaca.trading.requests import (GetOrdersRequest, GetPortfolioHistoryRequest, LimitOrderRequest,
                                     MarketOrderRequest, OptionLegRequest)

from .config import AccountCfg

OCC = re.compile(r"^([A-Z]{1,6})(\d{6})([CP])(\d{8})$")


def parse_occ(sym: str):
    """'SPY261127P00650000' -> ('SPY', date(2026,11,27), 'P', 650.0)"""
    m = OCC.match(sym)
    if not m:
        return None
    root, ymd, cp, strike = m.groups()
    return root, datetime.strptime(ymd, "%y%m%d").date(), cp, int(strike) / 1000


@dataclass
class Leg:
    symbol: str
    qty: int            # signed: + long, - short
    entry: float        # avg entry price per share
    expiry: date
    cp: str
    strike: float
    underlying: str
    bid: float = 0.0
    ask: float = 0.0

    @property
    def mid(self):
        return (self.bid + self.ask) / 2


@dataclass
class Spread:
    """A vertical spread (one short + one long leg, same expiry/type) or a lone option."""
    legs: list[Leg] = field(default_factory=list)

    @property
    def short(self):
        return next((l for l in self.legs if l.qty < 0), None)

    @property
    def long(self):
        return next((l for l in self.legs if l.qty > 0), None)

    @property
    def qty(self):
        return abs(self.legs[0].qty)

    @property
    def is_credit_vertical(self):
        s, l = self.short, self.long
        if not (s and l) or s.cp != l.cp:
            return False
        return (s.cp == "P" and s.strike > l.strike) or (s.cp == "C" and s.strike < l.strike)

    @property
    def width(self):
        return abs(self.short.strike - self.long.strike) if self.short and self.long else 0

    @property
    def entry_credit(self):  # per share
        return (self.short.entry - self.long.entry) if self.short and self.long else 0

    @property
    def mark(self):  # cost to close per share (mid)
        return (self.short.mid - self.long.mid) if self.short and self.long else 0

    @property
    def max_loss(self):  # dollars
        if self.is_credit_vertical:
            return (self.width - self.entry_credit) * 100 * self.qty
        if self.short and self.long:  # debit vertical
            return (self.long.entry - self.short.entry) * 100 * self.qty
        l = self.legs[0]
        return l.entry * 100 * abs(l.qty) if l.qty > 0 else float("inf")  # naked short = unlimited

    @property
    def dte(self):
        return (self.legs[0].expiry - date.today()).days

    def describe(self):
        if self.short and self.long:
            s, l = self.short, self.long
            return (f"{s.underlying} {s.expiry} {s.strike:g}/{l.strike:g}{s.cp} x{self.qty} "
                    f"credit {self.entry_credit:.2f} mark {self.mark:.2f}")
        l = self.legs[0]
        return f"{l.underlying} {l.expiry} {l.strike:g}{l.cp} qty {l.qty} entry {l.entry:.2f} mid {l.mid:.2f}"


class Broker:
    def __init__(self, acct: AccountCfg):
        self.acct = acct
        self.trading = TradingClient(acct.key, acct.secret, paper=True)
        self.stocks = StockHistoricalDataClient(acct.key, acct.secret)
        self.options = OptionHistoricalDataClient(acct.key, acct.secret)

    # ---- account ----
    def account(self):
        return self.trading.get_account()

    def equity(self) -> float:
        return float(self.account().equity)

    def clock(self):
        return self.trading.get_clock()

    def positions(self):
        return self.trading.get_all_positions()

    def stock_positions(self):
        return {p.symbol: p for p in self.positions() if p.asset_class.value == "us_equity"}

    def open_orders(self):
        return self.trading.get_orders(GetOrdersRequest(status=QueryOrderStatus.OPEN, nested=True))

    def orders_since(self, after: datetime):
        return self.trading.get_orders(GetOrdersRequest(status=QueryOrderStatus.ALL, after=after,
                                                        nested=True, limit=500))

    def cancel_all(self):
        return self.trading.cancel_orders()

    def portfolio_history(self, start: str):
        return self.trading.get_portfolio_history(GetPortfolioHistoryRequest(
            start=datetime.fromisoformat(start), timeframe="1D"))

    # ---- market data ----
    def price(self, sym: str) -> float:
        return float(self.stocks.get_stock_latest_trade(StockLatestTradeRequest(symbol_or_symbols=sym))[sym].price)

    def daily_closes(self, sym: str, start: str):
        bars = self.stocks.get_stock_bars(StockBarsRequest(symbol_or_symbols=sym, timeframe=TimeFrame.Day,
                                                           start=datetime.fromisoformat(start)))
        return [(b.timestamp.date(), float(b.close)) for b in bars[sym]]

    def chain(self, underlying: str, cp: str, dte_min: int, dte_max: int,
              strike_lo: float | None = None, strike_hi: float | None = None):
        """Snapshot rows: dict(symbol, expiry, strike, bid, ask, mid, delta, iv)."""
        req = OptionChainRequest(
            underlying_symbol=underlying, type=ContractType.PUT if cp == "P" else ContractType.CALL,
            expiration_date_gte=date.today() + timedelta(days=dte_min),
            expiration_date_lte=date.today() + timedelta(days=dte_max),
            strike_price_gte=strike_lo, strike_price_lte=strike_hi)
        rows = []
        for sym, snap in self.options.get_option_chain(req).items():
            occ = parse_occ(sym)
            q, g = snap.latest_quote, snap.greeks
            if not occ or not q or not q.bid_price or not q.ask_price:
                continue
            rows.append(dict(symbol=sym, expiry=occ[1], strike=occ[3], bid=float(q.bid_price),
                             ask=float(q.ask_price), mid=(q.bid_price + q.ask_price) / 2,
                             delta=g.delta if g else None, iv=snap.implied_volatility))
        return sorted(rows, key=lambda r: (r["expiry"], r["strike"]))

    def option_quotes(self, symbols: list[str]):
        if not symbols:
            return {}
        q = self.options.get_option_latest_quote(OptionLatestQuoteRequest(symbol_or_symbols=symbols))
        return {s: (float(v.bid_price or 0), float(v.ask_price or 0)) for s, v in q.items()}

    def option_positions(self) -> list[Spread]:
        """Group option positions into verticals (pairs short/long by underlying+expiry+type+qty)."""
        legs = []
        for p in self.positions():
            if p.asset_class.value != "us_option":
                continue
            root, exp, cp, strike = parse_occ(p.symbol)
            legs.append(Leg(p.symbol, int(float(p.qty)), float(p.avg_entry_price), exp, cp, strike, root))
        quotes = self.option_quotes([l.symbol for l in legs])
        for l in legs:
            l.bid, l.ask = quotes.get(l.symbol, (0.0, 0.0))
        spreads, used = [], set()
        for s in sorted((l for l in legs if l.qty < 0), key=lambda l: l.strike):
            match = next((l for l in legs if l.qty > 0 and id(l) not in used and l.underlying == s.underlying
                          and l.expiry == s.expiry and l.cp == s.cp and l.qty == -s.qty), None)
            if match:
                used.add(id(match))
            used.add(id(s))
            spreads.append(Spread([s] + ([match] if match else [])))
        spreads += [Spread([l]) for l in legs if id(l) not in used]
        return spreads

    # ---- orders ----
    def submit_vertical(self, short_sym: str, long_sym: str, qty: int, limit: float, opening: bool,
                        client_id: str | None = None):
        """limit: positive = debit paid, negative = credit received (Alpaca mleg convention)."""
        legs = [
            OptionLegRequest(symbol=short_sym, ratio_qty=1,
                             side=OrderSide.SELL if opening else OrderSide.BUY,
                             position_intent=PositionIntent.SELL_TO_OPEN if opening else PositionIntent.BUY_TO_CLOSE),
            OptionLegRequest(symbol=long_sym, ratio_qty=1,
                             side=OrderSide.BUY if opening else OrderSide.SELL,
                             position_intent=PositionIntent.BUY_TO_OPEN if opening else PositionIntent.SELL_TO_CLOSE),
        ]
        return self.trading.submit_order(LimitOrderRequest(
            qty=qty, order_class=OrderClass.MLEG, type=OrderType.LIMIT, limit_price=round(limit, 2),
            time_in_force=TimeInForce.DAY, legs=legs, client_order_id=client_id))

    def submit_option(self, sym: str, qty: int, side: str, limit: float, opening: bool):
        intent = {("buy", True): PositionIntent.BUY_TO_OPEN, ("sell", False): PositionIntent.SELL_TO_CLOSE,
                  ("sell", True): PositionIntent.SELL_TO_OPEN, ("buy", False): PositionIntent.BUY_TO_CLOSE}[(side, opening)]
        return self.trading.submit_order(LimitOrderRequest(
            symbol=sym, qty=qty, side=OrderSide(side), type=OrderType.LIMIT, limit_price=round(limit, 2),
            time_in_force=TimeInForce.DAY, position_intent=intent))

    def submit_stock(self, sym: str, qty: float, side: str):
        return self.trading.submit_order(MarketOrderRequest(
            symbol=sym, qty=qty, side=OrderSide(side), time_in_force=TimeInForce.DAY))
