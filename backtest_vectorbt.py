import vectorbt as vbt
import yfinance as yf
import pandas as pd
import numpy as np

def run_vectorbt_backtest():
    print("Loading data for vectorbt backtest...")
    df_h1 = yf.download('GC=F', period='730d', interval='1h')
    if isinstance(df_h1.columns, pd.MultiIndex):
        df_h1.columns = df_h1.columns.get_level_values(0)
    if df_h1.index.tz is not None:
        df_h1.index = df_h1.index.tz_convert('UTC').tz_localize(None)

    close = df_h1['Close']
    high = df_h1['High']
    low = df_h1['Low']

    # Vectorized EMAs
    ema_fast = vbt.MA.run(close, window=20, ewm=True).ma
    ema_slow = vbt.MA.run(close, window=100, ewm=True).ma

    # Trend filter (H1 trend)
    trend_up = ema_fast > ema_slow
    trend_down = ema_fast < ema_slow

    # Donchian channel entries
    donchian_high = high.shift(1).rolling(20).max()
    donchian_low = low.shift(1).rolling(20).min()

    entries_buy = (close > donchian_high) & trend_up
    entries_sell = (close < donchian_low) & trend_down

    # Realistic broker costs: 30 pts spread ($0.30 per unit) + $7/lot commission ($0.07 per unit)
    # Total friction ~ 0.37 / price ~ 0.015% per trade
    fees = 0.00015 # 0.015% fee per side

    portfolio = vbt.Portfolio.from_signals(
        close,
        entries=entries_buy,
        exits=~trend_up,
        short_entries=entries_sell,
        short_exits=~trend_down,
        fees=fees,
        init_cash=10000.0,
        freq='1h'
    )

    print("\n--- Vectorbt Backtest Summary ---")
    print(portfolio.stats())

if __name__ == '__main__':
    run_vectorbt_backtest()
