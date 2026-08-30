import numpy as np
import pandas as pd
from backtest_fx_pairs import run_backtest, PAIRS

def main():
    print("=================== RESULTADOS DE BACKTESTING 2026 (CAPITAL INICIAL = $500.00 USD) ===================")

    total_net_pnl = 0.0
    total_trades = 0

    for p in PAIRS:
        df_t, bal, max_dd = run_backtest(p, use_dynamic_risk=True, risk_pct=0.01, initial_capital=500.0)

        if not df_t.empty and 'time' in df_t.columns:
            # Filter specifically for year 2026 trades
            df_2026 = df_t[df_t['time'] >= '2026-01-01']
            trades_count = len(df_2026)

            if trades_count > 0:
                pnl_sum = df_2026['pnl'].sum()
                win_rate = (df_2026['pnl'] > 0).mean() * 100
                wins = df_2026[df_2026['pnl'] > 0]['pnl'].sum()
                losses = abs(df_2026[df_2026['pnl'] < 0]['pnl'].sum())
                pf = wins / losses if losses > 0 else (0.0 if wins == 0 else 99.0)
                end_balance = 500.0 + pnl_sum

                total_net_pnl += pnl_sum
                total_trades += trades_count

                print(f"[{p} - 2026] Operaciones: {trades_count:3d} | PnL Neto: ${pnl_sum:+6.2f} USD | Balance Final: ${end_balance:6.2f} USD | Win Rate: {win_rate:5.1f}% | Profit Factor: {pf:4.2f}")
            else:
                print(f"[{p} - 2026] Sin operaciones ejecutadas en 2026.")
        else:
            print(f"[{p} - 2026] Sin datos o sin operaciones.")

    print("\n-----------------------------------------------------------------------------------------------------")
    print(f"RESUMEN GLOBAL 2026 (4 PARES COMBINADOS):")
    print(f"Operaciones Totales: {total_trades}")
    print(f"Beneficio Neto Total: ${total_net_pnl:+.2f} USD")
    print(f"Rendimiento del Capital ($500 por par -> $2,000 Total): {((total_net_pnl) / 2000.0) * 100:+.2f}%")
    print("-----------------------------------------------------------------------------------------------------\n")

if __name__ == '__main__':
    main()
