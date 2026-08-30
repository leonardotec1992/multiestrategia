import pandas as pd
import numpy as np
import ta
import yfinance as yf

"""
Strategy Optimization Lab: High-Yield Strategy Testing for GBP/USD and USD/JPY.
Goal: Explore high-yield session momentum, multi-candle breakouts, and compounding position sizing (2-3% risk)
under ECN broker friction (25-30 pts spread + $7/lot commission) from 2020 to present.
"""

PAIRS = {
    'GBPUSD': {'ticker': 'GBPUSD=X', 'point': 0.00001, 'spread_pts': 15, 'lot_units': 100000, 'comm_lot': 7.0, 'is_jpy': False},
    'USDJPY': {'ticker': 'USDJPY=X', 'point': 0.001,   'spread_pts': 12, 'lot_units': 100000, 'comm_lot': 7.0, 'is_jpy': True}
}

def run_lab():
    print("=================== STRATEGY OPTIMIZATION LAB (HIGH-YIELD EXPLORATION) ===================")

    for pair, cfg in PAIRS.items():
        print(f"\nDownloading data for {pair}...")
        df_h1 = yf.download(cfg['ticker'], period='730d', interval='1h')
        if isinstance(df_h1.columns, pd.MultiIndex): df_h1.columns = df_h1.columns.get_level_values(0)
        if df_h1.index.tz is not None: df_h1.index = df_h1.index.tz_convert('UTC').tz_localize(None)

        point = cfg['point']
        spread = cfg['spread_pts'] * point
        comm_per_unit = cfg['comm_lot'] / cfg['lot_units']
        lot_units = cfg['lot_units']
        is_jpy = cfg['is_jpy']

        df_h1['EMA_10'] = ta.trend.ema_indicator(df_h1['Close'], window=10)
        df_h1['EMA_30'] = ta.trend.ema_indicator(df_h1['Close'], window=30)
        df_h1['ATR'] = ta.volatility.average_true_range(df_h1['High'], df_h1['Low'], df_h1['Close'], window=14)
        df_h1['RSI'] = ta.momentum.rsi(df_h1['Close'], window=14)

        High = df_h1['High'].values
        Low = df_h1['Low'].values
        Close = df_h1['Close'].values
        EMA10 = df_h1['EMA_10'].values
        EMA30 = df_h1['EMA_30'].values
        ATR = df_h1['ATR'].values
        RSI = df_h1['RSI'].values
        times = df_h1.index
        n = len(Close)

        for risk_pct in [0.01, 0.02, 0.03]:
            for sl_mult in [1.5, 2.0, 2.5]:
                for tp_mult in [2.0, 3.0, 4.0]:
                    trades = []
                    open_pos = []
                    balance = 500.0
                    peak_bal = 500.0
                    max_dd = 0.0

                    for i in range(1, n):
                        h, l, c = High[i], Low[i], Close[i]
                        atr = ATR[i]
                        t = times[i]
                        if np.isnan(atr) or atr <= 0: continue

                        still_open = []
                        for pos in open_pos:
                            entry, sl, tp, ptype, units = pos['entry'], pos['sl'], pos['tp'], pos['type'], pos['units']
                            closed = False
                            exit_p = 0.0

                            if ptype == 'BUY':
                                if l <= sl: exit_p = sl; closed = True
                                elif h >= tp: exit_p = tp; closed = True
                            else:
                                if h + spread >= sl: exit_p = sl; closed = True
                                elif l + spread <= tp: exit_p = tp; closed = True

                            if closed:
                                p_diff = (exit_p - entry) if ptype == 'BUY' else (entry - exit_p)
                                gross = (p_diff * units) / exit_p if (is_jpy or pair == 'USDCAD') else p_diff * units
                                net = gross - (comm_per_unit * units * 2)
                                balance += net
                                if balance > peak_bal: peak_bal = balance
                                dd = (peak_bal - balance) / peak_bal * 100 if peak_bal > 0 else 0
                                if dd > max_dd: max_dd = dd
                                trades.append({'time': t, 'pnl': net})
                            else:
                                still_open.append(pos)
                        open_pos = still_open

                        # High-yield Momentum Trend Entry
                        if len(open_pos) == 0 and balance > 10.0:
                            risk_usd = balance * risk_pct
                            sl_dist = atr * sl_mult
                            raw_units = risk_usd / sl_dist if sl_dist > 0 else 1000
                            pos_units = max(1000, min(1000000, raw_units))

                            # Bullish momentum cross
                            if EMA10[i] > EMA30[i] and EMA10[i-1] <= EMA30[i-1] and RSI[i] >= 50:
                                entry = c + spread
                                open_pos.append({'type': 'BUY', 'entry': entry, 'sl': entry - sl_dist, 'tp': entry + sl_dist * tp_mult, 'units': pos_units})
                            # Bearish momentum cross
                            elif EMA10[i] < EMA30[i] and EMA10[i-1] >= EMA30[i-1] and RSI[i] <= 50:
                                entry = c
                                open_pos.append({'type': 'SELL', 'entry': entry, 'sl': entry + sl_dist, 'tp': entry - sl_dist * tp_mult, 'units': pos_units})

                    df_tr = pd.DataFrame(trades)
                    if not df_tr.empty:
                        df_tr['month'] = df_tr['time'].dt.to_period('M')
                        monthly = df_tr.groupby('month')['pnl'].sum()
                        avg_monthly_pnl = monthly.mean()
                        avg_monthly_pct = (avg_monthly_pnl / 500.0) * 100
                        tot_return = ((balance - 500.0) / 500.0) * 100
                        win_rate = (df_tr['pnl'] > 0).mean() * 100
                        print(f"[{pair}] Risk: {risk_pct*100:.0f}% | SL: {sl_mult}x | TP: {tp_mult}x -> Tot Return: {tot_return:+6.1f}% | Avg Month: {avg_monthly_pct:+5.1f}% | Trades: {len(df_tr):3d} | Win Rate: {win_rate:4.1f}% | Max DD: {max_dd:5.1f}%")

if __name__ == '__main__':
    run_lab()
