"""Hard guardrails checked before every opening order, for both accounts. Raise RiskError to block."""
from .broker import Broker, parse_occ
from .config import RISK


class RiskError(Exception):
    pass


def options_risk(b: Broker) -> float:
    """Total max loss (dollars) of open option positions plus working opening option orders."""
    total = sum(s.max_loss for s in b.option_positions())
    for o in b.open_orders():
        legs = o.legs or []
        opening = any(l.position_intent and l.position_intent.value.endswith("to_open") for l in legs)
        if o.order_class and o.order_class.value == "mleg" and o.limit_price is not None and opening:
            qty = float(o.qty)
            limit = float(o.limit_price)
            strikes = []
            for l in legs:
                occ = parse_occ(l.symbol)
                if occ:
                    strikes.append(occ[3])
            width = (max(strikes) - min(strikes)) if len(strikes) == 2 else 0
            # credit order (negative limit): risk = width - credit; debit order: risk = debit
            total += ((width + limit) if limit < 0 else limit) * 100 * qty
    return total


def check_vertical(b: Broker, width: float, limit: float, qty: int):
    """limit < 0 = credit spread. Blocks if the new spread breaks per-trade or total limits."""
    eq = b.equity()
    risk = ((width + limit) if limit < 0 else limit) * 100 * qty
    if risk <= 0:
        raise RiskError(f"nonsensical spread risk {risk:.2f} (width {width}, limit {limit})")
    if risk > RISK["max_trade_risk_pct"] * eq:
        raise RiskError(f"trade max loss ${risk:,.0f} > {RISK['max_trade_risk_pct']:.0%} of equity ${eq:,.0f}")
    total = options_risk(b) + risk
    if total > RISK["max_options_risk_pct"] * eq:
        raise RiskError(f"total options max loss ${total:,.0f} > {RISK['max_options_risk_pct']:.0%} of equity")
    return risk


def check_long_option(b: Broker, price: float, qty: int):
    return check_vertical(b, 0, price, qty)  # max loss = premium paid


def check_naked_short():
    if not RISK["allow_naked_short"]:
        raise RiskError("naked short options are not allowed; use a spread")


def check_stock(b: Broker, sym: str, qty: float, side: str):
    if side == "sell":
        held = float(b.stock_positions().get(sym).qty) if sym in b.stock_positions() else 0
        if qty > held and not RISK["allow_short_stock"]:
            raise RiskError(f"would short {sym}: selling {qty} but hold {held}")
        return
    cost = b.price(sym) * qty
    cash = float(b.account().cash)
    if cost > cash and not RISK["allow_margin"]:
        raise RiskError(f"buy ${cost:,.0f} exceeds cash ${cash:,.0f} (no margin)")
