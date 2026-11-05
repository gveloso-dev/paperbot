"""paperbot CLI. Every opening order goes through risk.py; --dry-run prints without sending.

  paperbot status [bot|claude|all]
  paperbot bot-run [--dry-run] [--force]     (the backtested strategy, account 'bot')
  paperbot signal                             (today's target weights, no trading)
  paperbot chain SYM [--cp P] [--dte 20-45] [--otm 0-12]
  paperbot spread ACCT SYM EXPIRY SHORT LONG {P,C} QTY (--credit X | --debit X) [--dry-run]
  paperbot close ACCT SHORT_SYMBOL LONG_SYMBOL QTY --debit X [--dry-run]
  paperbot option ACCT OCC_SYMBOL {buy,sell} QTY --limit X {--open,--close} [--dry-run]
  paperbot stock ACCT SYM {buy,sell} QTY [--dry-run]
  paperbot cancel ACCT
  paperbot score
  paperbot journal "text"            (appends to journal/claude.md)
"""
from __future__ import annotations

import argparse
import sys
from datetime import date, datetime

from . import live
from .broker import Broker, parse_occ
from .config import ACCOUNTS, JOURNAL_DIR, START_DATE, account
from .risk import RiskError, check_long_option, check_naked_short, check_stock, check_vertical, options_risk


def occ(sym: str, exp: str, cp: str, strike: float) -> str:
    return f"{sym}{datetime.strptime(exp, '%Y-%m-%d'):%y%m%d}{cp}{round(strike * 1000):08d}"


def cmd_status(args):
    for name in (ACCOUNTS if args.account == "all" else [args.account]):
        b = Broker(account(name))
        a = b.account()
        print(f"== {name} ({a.account_number})  equity ${float(a.equity):,.2f}  cash ${float(a.cash):,.2f}  "
              f"options BP ${float(a.options_buying_power or 0):,.2f}  options max-loss ${options_risk(b):,.0f}")
        for p in b.positions():
            if p.asset_class.value == "us_option":
                continue
            print(f"   {p.asset_class.value.replace('us_equity', 'stock'):<6} {p.symbol} {float(p.qty):g} @ "
                  f"{float(p.avg_entry_price):,.2f}  value ${float(p.market_value):,.0f}  P/L ${float(p.unrealized_pl):,.0f}")
        for s in b.option_positions():
            print(f"   opt   {s.describe()}  dte {s.dte}  max loss ${s.max_loss:,.0f}")
        for o in b.open_orders():
            legs = " / ".join(f"{l.side.value} {l.symbol}" for l in (o.legs or [])) or f"{o.side.value} {o.symbol}"
            print(f"   order {o.status.value} {o.order_class.value if o.order_class else ''} {legs} "
                  f"qty {o.qty} limit {o.limit_price}")


def cmd_bot_run(args):
    live.run(Broker(account("bot")), dry=args.dry_run, force=args.force)


def cmd_signal(args):
    target, diag = live.target_weights(live.history(Broker(account("bot"))))
    print("target weights:", target)
    for k, v in diag.items():
        print(f"  {k}: {v}")


def cmd_chain(args):
    b = Broker(account("claude"))
    px = b.price(args.symbol)
    lo, hi = (float(x) for x in args.otm.split("-"))
    dmin, dmax = (int(x) for x in args.dte.split("-"))
    if args.cp == "P":
        rows = b.chain(args.symbol, "P", dmin, dmax, px * (1 - hi / 100), px * (1 - lo / 100))
    else:
        rows = b.chain(args.symbol, "C", dmin, dmax, px * (1 + lo / 100), px * (1 + hi / 100))
    print(f"{args.symbol} {px:.2f}")
    for r in rows:
        d = f"{r['delta']:+.2f}" if r["delta"] is not None else "  n/a"
        iv = f"{r['iv']:.0%}" if r["iv"] else "n/a"
        print(f"{r['expiry']} {r['strike']:>8g}{args.cp}  bid {r['bid']:6.2f} ask {r['ask']:6.2f}  "
              f"delta {d}  iv {iv}  ({(r['strike'] / px - 1):+.1%})")


def _send(args, desc, fn):
    print(("DRY RUN: " if args.dry_run else "SEND: ") + desc)
    if not args.dry_run:
        o = fn()
        print(f"-> order {o.id} {o.status.value}")


def cmd_spread(args):
    b = Broker(account(args.account))
    short_sym = occ(args.symbol, args.expiry, args.cp, args.short)
    long_sym = occ(args.symbol, args.expiry, args.cp, args.long)
    width = abs(args.short - args.long)
    limit = -args.credit if args.credit is not None else args.debit
    credit_shape = (args.cp == "P" and args.short > args.long) or (args.cp == "C" and args.short < args.long)
    if (limit < 0) != credit_shape:
        sys.exit(f"strikes describe a {'credit' if credit_shape else 'debit'} spread but you gave a "
                 f"{'credit' if limit < 0 else 'debit'} price")
    risk = check_vertical(b, width, limit, args.qty)
    desc = (f"[{args.account}] open {args.qty}x {args.symbol} {args.expiry} short {args.short:g}{args.cp} / "
            f"long {args.long:g}{args.cp}  {'credit' if limit < 0 else 'debit'} {abs(limit):.2f}  max loss ${risk:,.0f}")
    _send(args, desc, lambda: b.submit_vertical(short_sym, long_sym, args.qty, limit, opening=True))


def cmd_close(args):
    b = Broker(account(args.account))
    desc = f"[{args.account}] close {args.qty}x {args.short_symbol}/{args.long_symbol} debit {args.debit:.2f}"
    _send(args, desc, lambda: b.submit_vertical(args.short_symbol, args.long_symbol, args.qty, args.debit, opening=False))


def cmd_option(args):
    b = Broker(account(args.account))
    if not parse_occ(args.symbol):
        sys.exit("symbol must be an OCC option symbol like SPY261127P00650000")
    if args.open and args.side == "sell":
        check_naked_short()
    if args.open and args.side == "buy":
        check_long_option(b, args.limit, args.qty)
    desc = f"[{args.account}] {args.side} {'to open' if args.open else 'to close'} {args.qty} {args.symbol} @ {args.limit:.2f}"
    _send(args, desc, lambda: b.submit_option(args.symbol, args.qty, args.side, args.limit, args.open))


def cmd_stock(args):
    b = Broker(account(args.account))
    check_stock(b, args.symbol, args.qty, args.side)
    _send(args, f"[{args.account}] {args.side} {args.qty:g} {args.symbol} at market",
          lambda: b.submit_stock(args.symbol, args.qty, args.side))


def cmd_cancel(args):
    Broker(account(args.account)).cancel_all()
    print(f"cancelled open orders in {args.account}")


def cmd_score(args):
    b = Broker(account("bot"))
    spy = b.daily_closes("SPY", START_DATE)
    spy0 = spy[0][1] if spy else None
    print(f"Since {START_DATE}:")
    if spy0:
        print(f"  SPY buy-and-hold   {spy[-1][1] / spy0 - 1:+.2%}  ({spy0:.2f} -> {spy[-1][1]:.2f})")
    for name in ["bot"]:
        bb = Broker(account(name))
        h = bb.portfolio_history(START_DATE)
        eq = [e for e in (h.equity or []) if e]
        start = eq[0] if eq else 100000
        now = bb.equity()
        print(f"  {name:<18} {now / start - 1:+.2%}  (${start:,.0f} -> ${now:,.0f})")


def cmd_journal(args):
    JOURNAL_DIR.mkdir(exist_ok=True)
    with open(JOURNAL_DIR / "claude.md", "a") as f:
        f.write(f"\n## {datetime.now():%Y-%m-%d %H:%M}\n\n{args.text.strip()}\n")
    print("journal updated")


def main(argv=None):
    p = argparse.ArgumentParser(prog="paperbot")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("status"); s.add_argument("account", nargs="?", default="bot", choices=[*ACCOUNTS, "all"])
    s = sub.add_parser("bot-run"); s.add_argument("--dry-run", action="store_true"); s.add_argument("--force", action="store_true")
    sub.add_parser("signal")
    s = sub.add_parser("chain"); s.add_argument("symbol"); s.add_argument("--cp", default="P", choices=["P", "C"])
    s.add_argument("--dte", default="20-45"); s.add_argument("--otm", default="0-12", help="percent OTM range")
    s = sub.add_parser("spread")
    for a in ("account", "symbol", "expiry"):
        s.add_argument(a)
    s.add_argument("short", type=float); s.add_argument("long", type=float)
    s.add_argument("cp", choices=["P", "C"]); s.add_argument("qty", type=int)
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--credit", type=float); g.add_argument("--debit", type=float)
    s.add_argument("--dry-run", action="store_true")
    s = sub.add_parser("close")
    for a in ("account", "short_symbol", "long_symbol"):
        s.add_argument(a)
    s.add_argument("qty", type=int); s.add_argument("--debit", type=float, required=True); s.add_argument("--dry-run", action="store_true")
    s = sub.add_parser("option")
    for a in ("account", "symbol"):
        s.add_argument(a)
    s.add_argument("side", choices=["buy", "sell"]); s.add_argument("qty", type=int)
    s.add_argument("--limit", type=float, required=True)
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--open", action="store_true"); g.add_argument("--close", action="store_true")
    s.add_argument("--dry-run", action="store_true")
    s = sub.add_parser("stock")
    for a in ("account", "symbol"):
        s.add_argument(a)
    s.add_argument("side", choices=["buy", "sell"]); s.add_argument("qty", type=float); s.add_argument("--dry-run", action="store_true")
    s = sub.add_parser("cancel"); s.add_argument("account", choices=ACCOUNTS)
    sub.add_parser("score")
    s = sub.add_parser("journal"); s.add_argument("text")
    args = p.parse_args(argv)
    try:
        {"status": cmd_status, "bot-run": cmd_bot_run, "signal": cmd_signal, "chain": cmd_chain, "spread": cmd_spread,
         "close": cmd_close, "option": cmd_option, "stock": cmd_stock, "cancel": cmd_cancel,
         "score": cmd_score, "journal": cmd_journal}[args.cmd](args)
    except RiskError as e:
        sys.exit(f"BLOCKED by risk limits: {e}")


if __name__ == "__main__":
    main()
