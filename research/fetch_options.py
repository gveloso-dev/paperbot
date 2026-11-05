"""Real daily bars for SPY weekly options (Feb 2024 -> now) from Alpaca, used to calibrate the pricing model."""
from datetime import timedelta
import pandas as pd
from alpaca.data.requests import OptionBarsRequest
from alpaca.data.timeframe import TimeFrame
from paperbot.broker import Broker
from paperbot.config import account

raw = pd.read_parquet("data/raw_ohlc.parquet")
b = Broker(account("bot"))
closes = raw["Close"]
days = closes.index[closes.index >= "2024-02-05"]
wk_last = [d for i, d in enumerate(days[:-1]) if days[i + 1].isocalendar().week != d.isocalendar().week]
syms, meta = [], {}
for e0, e1 in zip(wk_last[:-1], wk_last[1:]):
    S = closes.loc[e0, "SPY"]
    for cp, ms in (("P", [0.94, 0.96, 0.97, 0.98, 0.99, 1.00]), ("C", [1.00, 1.02])):
        for m in ms:
            K = round(S * m)
            sym = f"SPY{e1:%y%m%d}{cp}{K * 1000:08d}"
            syms.append(sym); meta[sym] = (e0, e1, cp, K)
syms = list(dict.fromkeys(syms))
rows = []
for i in range(0, len(syms), 100):
    chunk = syms[i:i + 100]
    start = min(meta[s][0] for s in chunk); end = max(meta[s][1] for s in chunk) + timedelta(days=1)
    df = b.options.get_option_bars(OptionBarsRequest(symbol_or_symbols=chunk, timeframe=TimeFrame.Day, start=start, end=end)).df
    for r in df.reset_index().itertuples():
        e0, e1, cp, K = meta[r.symbol]
        d = pd.Timestamp(r.timestamp).tz_convert("America/New_York").tz_localize(None).normalize()
        if e0 <= d <= e1:
            rows.append(dict(entry=e0, expiry=e1, date=d, cp=cp, K=K, close=r.close, volume=r.volume))
    print(f"{i + len(chunk)}/{len(syms)} symbols, {len(rows)} rows", flush=True)
out = pd.DataFrame(rows); out.to_parquet("data/opt_bars.parquet")
print(out.shape, out.date.min(), out.date.max())
