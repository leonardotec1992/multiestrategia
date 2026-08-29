import pandas as pd
import numpy as np
from strategy_optimization_lab import load_data, simulate_advanced_strategy

df_h1 = load_data()

df_tr = simulate_advanced_strategy(
    df_h1, trend_ema_fast=20, trend_ema_slow=100,
    sl_atr_mult=2.5, tp_r_mult=2.5,
    use_rsi_filter=True, use_session_filter=True, trailing_be=True
)

print("\n=== PERFORMANCE BY SUB-STRATEGY ===")
if not df_tr.empty:
    print(df_tr.groupby('strat')['pnl'].agg(['count', 'sum', 'mean']))
    df_tr['month'] = df_tr['time'].dt.to_period('M')

    print("\n=== MONTHLY PnL BREAKDOWN ===")
    monthly = df_tr.groupby('month')['pnl'].sum()
    print(monthly)
    print("\nTotal Months:", len(monthly))
    print("Positive Months:", (monthly > 0).sum())
    print("Negative Months:", (monthly < 0).sum())
