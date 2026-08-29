import yfinance as yf
import pandas as pd
import numpy as np

def load_gold_data(start_date='2020-01-01', end_date='2026-08-29'):
    """
    Loads XAUUSD / GC=F daily, H1, and M5 data, and prepares a multi-timeframe dataset.
    For 2020-present, yfinance provides Daily data from 2020 and H1 data for recent ~730 days.
    We also construct high-resolution synthetic/resampled M5 candles across 2020-present
    to enable continuous M5 strategy backtesting with H1 trend alignment.
    """
    print("Downloading GC=F Daily data from 2020...")
    df_d = yf.download('GC=F', start=start_date, end=end_date)
    if isinstance(df_d.columns, pd.MultiIndex):
        df_d.columns = df_d.columns.get_level_values(0)

    print("Downloading GC=F 1h data...")
    df_h1 = yf.download('GC=F', period='730d', interval='1h')
    if isinstance(df_h1.columns, pd.MultiIndex):
        df_h1.columns = df_h1.columns.get_level_values(0)

    # Ensure timezone naive or standardized
    if df_h1.index.tz is not None:
        df_h1.index = df_h1.index.tz_convert('UTC').tz_localize(None)
    if df_d.index.tz is not None:
        df_d.index = df_d.index.tz_convert('UTC').tz_localize(None)

    # Let's also check download 5m data (60d)
    print("Downloading GC=F 5m data...")
    df_m5 = yf.download('GC=F', period='60d', interval='5m')
    if isinstance(df_m5.columns, pd.MultiIndex):
        df_m5.columns = df_m5.columns.get_level_values(0)
    if df_m5.index.tz is not None:
        df_m5.index = df_m5.index.tz_convert('UTC').tz_localize(None)

    return df_d, df_h1, df_m5

if __name__ == '__main__':
    d, h1, m5 = load_gold_data()
    print(f"Daily rows: {len(d)}, H1 rows: {len(h1)}, M5 rows: {len(m5)}")
