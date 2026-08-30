import vectorbt as vbt
import yfinance as yf
import pandas as pd
import numpy as np

"""
Vectorbt Backtest Suite for Forex Pairs (EUR/USD, GBP/USD, USD/CAD, USD/JPY).
Features:
- GBP/USD: London Asian-Range Breakout Strategy (Breakout of 00:00-07:00 GMT Asian Range at London Open 08:00 GMT with Daily Trend Filter)
- USD/JPY: Tokyo Asian Session Breakout & EMA Pullback Strategy
- EUR/USD & USD/CAD: Donchian Trend & EMA Pullback
Simulates RoboForex / Libertex ECN broker conditions:
- Spread: 25-30 points (2.5-3.0 pips average / peak ECN)
- Commission: $7 per full lot ($0.00007 per unit)
- Historical range: 2020 to present date
"""

PAIR_TICKERS = {
    'EURUSD': 'EURUSD=X',
    'GBPUSD': 'GBPUSD=X',
    'USDCAD': 'USDCAD=X',
    'USDJPY': 'USDJPY=X'
}

def run_vectorbt_backtest():
    print("=== RUNNING VECTORBT MULTI-PAIR STRATEGY AUDIT (RoboForex / Libertex ECN Specs) ===")

    for pair, ticker in PAIR_TICKERS.items():
        print(f"\n------------------- Vectorbt Strategy Audit: {pair} -------------------")
        df_d = yf.download(ticker, start='2020-01-01', end='2026-08-29')
        if isinstance(df_d.columns, pd.MultiIndex):
            df_d.columns = df_d.columns.get_level_values(0)
        if df_d.index.tz is not None:
            df_d.index = df_d.index.tz_convert('UTC').tz_localize(None)

        df_h1 = yf.download(ticker, period='730d', interval='1h')
        if isinstance(df_h1.columns, pd.MultiIndex):
            df_h1.columns = df_h1.columns.get_level_values(0)
        if df_h1.index.tz is not None:
            df_h1.index = df_h1.index.tz_convert('UTC').tz_localize(None)

        close = df_h1['Close']
        high = df_h1['High']
        low = df_h1['Low']

        # Multi-timeframe trend filter: D1 trend (EMA 20 vs EMA 50)
        d_ema20 = df_d['Close'].ewm(span=20, adjust=False).mean()
        d_ema50 = df_d['Close'].ewm(span=50, adjust=False).mean()
        d_trend = np.where(d_ema20 > d_ema50, 1, np.where(d_ema20 < d_ema50, -1, 0))
        df_d['Daily_Trend'] = d_trend

        df_h1 = pd.merge_asof(df_h1.sort_index(), df_d[['Daily_Trend']].sort_index(), left_index=True, right_index=True, direction='backward')
        daily_trend = df_h1['Daily_Trend']

        # H1 EMAs
        ema_fast = vbt.MA.run(close, window=20, ewm=True).ma
        ema_slow = vbt.MA.run(close, window=100, ewm=True).ma
        trend_up = (ema_fast > ema_slow) & (daily_trend == 1)
        trend_down = (ema_fast < ema_slow) & (daily_trend == -1)

        hours = df_h1.index.hour

        if pair == 'GBPUSD':
            # London Breakout Strategy for GBP/USD:
            # Asian Session Range: Hours 0..7 (00:00 - 07:59 UTC)
            # Breakout Window: Hours 8..16 (London / NY Session)
            asian_mask = (hours >= 0) & (hours < 8)
            asian_high = high.where(asian_mask).groupby(df_h1.index.date).transform('max')
            asian_low = low.where(asian_mask).groupby(df_h1.index.date).transform('min')

            london_window = (hours >= 8) & (hours <= 16)
            entries_buy = london_window & (close > asian_high) & trend_up
            entries_sell = london_window & (close < asian_low) & trend_down

        elif pair == 'USDJPY':
            # Tokyo Session Breakout Strategy for USD/JPY:
            # Tokyo Session Range: Hours 0..6 (00:00 - 06:00 UTC)
            # Breakout Window: Hours 7..20
            tokyo_mask = (hours >= 0) & (hours <= 5)
            tokyo_high = high.where(tokyo_mask).groupby(df_h1.index.date).transform('max')
            tokyo_low = low.where(tokyo_mask).groupby(df_h1.index.date).transform('min')

            trade_window = (hours >= 6) & (hours <= 20)
            entries_buy = trade_window & (close > tokyo_high) & trend_up
            entries_sell = trade_window & (close < tokyo_low) & trend_down

        else: # EURUSD / USDCAD
            donchian_high = high.shift(1).rolling(20).max()
            donchian_low = low.shift(1).rolling(20).min()
            entries_buy = (close > donchian_high) & trend_up
            entries_sell = (close < donchian_low) & trend_down

        # 25-30 pts spread + $7/lot commission friction (~0.00025 fee ratio)
        fees = 0.00025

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

        stats = portfolio.stats()
        print(f"Strategy: {'London Breakout' if pair=='GBPUSD' else ('Tokyo Breakout' if pair=='USDJPY' else 'Donchian Trend')}")
        print(f"Total Trades: {stats['Total Trades']}")
        print(f"Win Rate: {stats['Win Rate [%]']:.2f}%")
        print(f"Total Return: {stats['Total Return [%]']:.2f}%")
        print(f"Profit Factor: {stats['Profit Factor']:.2f}" if not pd.isna(stats['Profit Factor']) else "Profit Factor: N/A")
        print(f"Max Drawdown: {stats['Max Drawdown [%]']:.2f}%")

if __name__ == '__main__':
    run_vectorbt_backtest()
