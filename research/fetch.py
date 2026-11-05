"""Download daily OHLC (dividend-adjusted) for the research universe into data/."""
import yfinance as yf

TICK = ("SPY QQQ IWM DIA EFA EEM TLT IEF SHY BIL AGG LQD HYG GLD DBC VNQ "
        "XLK XLF XLE XLV XLY XLP XLI XLB XLU SSO QLD UPRO TQQQ ^VIX").split()

df = yf.download(TICK, start="1998-01-01", auto_adjust=False, progress=False)
adj, op, cl = df["Adj Close"], df["Open"], df["Close"]
adj.to_parquet("data/adj.parquet")
(op * adj / cl).to_parquet("data/adjopen.parquet")
print(adj.shape, adj.index.min().date(), adj.index.max().date())
print(adj.apply(lambda s: s.first_valid_index().date()).sort_values().to_string())
