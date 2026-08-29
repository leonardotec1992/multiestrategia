import yfinance as yf
import pandas as pd
import numpy as np
import ta

def load_data():
    df_h1 = yf.download('GC=F', period='730d', interval='1h')
    if isinstance(df_h1.columns, pd.MultiIndex):
        df_h1.columns = df_h1.columns.get_level_values(0)
    if df_h1.index.tz is not None:
        df_h1.index = df_h1.index.tz_convert('UTC').tz_localize(None)

    # Calculate indicators on H1
    df_h1['EMA_20'] = ta.trend.ema_indicator(df_h1['Close'], window=20)
    df_h1['EMA_50'] = ta.trend.ema_indicator(df_h1['Close'], window=50)
    df_h1['EMA_100'] = ta.trend.ema_indicator(df_h1['Close'], window=100)
    df_h1['EMA_200'] = ta.trend.ema_indicator(df_h1['Close'], window=200)
    df_h1['ATR'] = ta.volatility.average_true_range(df_h1['High'], df_h1['Low'], df_h1['Close'], window=14)
    df_h1['ATR_SMA'] = df_h1['ATR'].rolling(50).mean()
    df_h1['RSI'] = ta.momentum.rsi(df_h1['Close'], window=14)
    df_h1['ADX'] = ta.trend.adx(df_h1['High'], df_h1['Low'], df_h1['Close'], window=14)
    df_h1['DI_Plus'] = ta.trend.adx_pos(df_h1['High'], df_h1['Low'], df_h1['Close'], window=14)
    df_h1['DI_Minus'] = ta.trend.adx_neg(df_h1['High'], df_h1['Low'], df_h1['Close'], window=14)

    # Donchian
    df_h1['Donchian_High'] = df_h1['High'].shift(1).rolling(20).max()
    df_h1['Donchian_Low'] = df_h1['Low'].shift(1).rolling(20).min()

    # Time filters
    df_h1['Hour'] = df_h1.index.hour
    df_h1['DayOfWeek'] = df_h1.index.dayofweek

    return df_h1

def simulate_high_prob_24h(df_h1,
                           sl_atr_mult=2.5,
                           tp_r_mult=2.5,
                           max_consecutive_sl_day=2,
                           use_24h=True,
                           adx_min=28.0,
                           lot_size=0.01):

    spread = 0.30 # 30 points = $0.30
    comm_per_oz = 0.07 # $7/lot = $0.07/oz
    oz = lot_size * 100 # 1 oz for 0.01 lot
    initial_cap = 10000.0
    balance = initial_cap

    trades = []
    open_pos = []
    daily_pnl = {}
    daily_consecutive_sl = {}

    for i in range(1, len(df_h1)):
        row = df_h1.iloc[i]
        prev_row = df_h1.iloc[i-1]
        t = df_h1.index[i]
        date_key = t.strftime('%Y-%m-%d')

        if date_key not in daily_pnl:
            daily_pnl[date_key] = 0.0
            daily_consecutive_sl[date_key] = 0

        # Circuit Breaker 1: Stop for the day if 2 consecutive SLs reached
        if max_consecutive_sl_day > 0 and daily_consecutive_sl[date_key] >= max_consecutive_sl_day:
            continue

        # Circuit Breaker 2: Max daily loss limit (1.5%)
        if daily_pnl[date_key] < - (balance * 0.015):
            continue

        h, l, c = row['High'], row['Low'], row['Close']
        atr = row['ATR']
        atr_sma = row['ATR_SMA']

        if pd.isna(atr) or atr <= 0:
            continue

        # Volatility Filter: Avoid dead low volatility periods (< 0.8 * SMA_ATR)
        if not pd.isna(atr_sma) and atr < 0.8 * atr_sma:
            continue

        # 1. Manage open positions
        still_open = []
        for pos in open_pos:
            entry = pos['entry_price']
            sl = pos['sl']
            tp = pos['tp']
            ptype = pos['type']
            be = pos.get('be', False)

            risk = abs(entry - sl)

            # Trailing stop to Break-Even + Lock Profit when trade hits 1.2x Risk
            if not be:
                if ptype == 'BUY' and (h - entry) >= risk * 1.2:
                    pos['sl'] = entry + spread + 0.15
                    pos['be'] = True
                elif ptype == 'SELL' and (entry - l) >= risk * 1.2:
                    pos['sl'] = entry - (spread + 0.15)
                    pos['be'] = True

            closed = False
            exit_p = 0.0
            reason = ''

            if ptype == 'BUY':
                if l <= pos['sl']:
                    exit_p = pos['sl']
                    reason = 'SL'
                    closed = True
                elif h >= pos['tp']:
                    exit_p = pos['tp']
                    reason = 'TP'
                    closed = True
            else: # SELL
                if h + spread >= pos['sl']:
                    exit_p = pos['sl']
                    reason = 'SL'
                    closed = True
                elif l + spread <= pos['tp']:
                    exit_p = pos['tp']
                    reason = 'TP'
                    closed = True

            if closed:
                pnl = (exit_p - entry)*oz if ptype=='BUY' else (entry - exit_p)*oz
                pnl -= (comm_per_oz * oz)
                balance += pnl
                daily_pnl[date_key] += pnl

                if reason == 'SL':
                    daily_consecutive_sl[date_key] += 1
                else:
                    daily_consecutive_sl[date_key] = 0

                trades.append({
                    'time': t, 'strat': pos['strat'], 'type': ptype,
                    'entry': entry, 'exit': exit_p, 'pnl': pnl,
                    'reason': reason, 'balance': balance
                })
            else:
                still_open.append(pos)

        open_pos = still_open

        # Strong Trend filter: EMA 20 > EMA 100 > EMA 200 for strong alignment
        ef = row['EMA_20']
        em = row['EMA_50']
        es = row['EMA_100']

        trend_dir = 0
        if ef > em > es:
            trend_dir = 1
        elif ef < em < es:
            trend_dir = -1

        if trend_dir == 0:
            continue

        rsi = row['RSI']
        adx = row['ADX']
        pdi = row['DI_Plus']
        mdi = row['DI_Minus']

        # --- High-Probability Sub-strategy 1: Pullback to EMA 20 with RSI Confirmation ---
        if len([p for p in open_pos if p['strat']=='PULLBACK']) == 0:
            if trend_dir == 1 and l <= ef and c > ef and (40 <= rsi <= 62):
                entry = c + spread
                sl_dist = atr * sl_atr_mult
                sl = entry - sl_dist
                tp = entry + sl_dist * tp_r_mult
                open_pos.append({'strat': 'PULLBACK', 'type': 'BUY', 'entry_price': entry, 'sl': sl, 'tp': tp})
            elif trend_dir == -1 and h >= ef and c < ef and (38 <= rsi <= 60):
                entry = c
                sl_dist = atr * sl_atr_mult
                sl = entry + sl_dist
                tp = entry - sl_dist * tp_r_mult
                open_pos.append({'strat': 'PULLBACK', 'type': 'SELL', 'entry_price': entry, 'sl': sl, 'tp': tp})

        # --- High-Probability Sub-strategy 2: Strong Momentum ADX Breakout ---
        if len([p for p in open_pos if p['strat']=='MOMENTUM']) == 0:
            if adx >= adx_min:
                if pdi > mdi and trend_dir == 1 and c > prev_row['Close'] and (48 <= rsi <= 65):
                    entry = c + spread
                    sl_dist = atr * sl_atr_mult
                    sl = entry - sl_dist
                    tp = entry + sl_dist * tp_r_mult
                    open_pos.append({'strat': 'MOMENTUM', 'type': 'BUY', 'entry_price': entry, 'sl': sl, 'tp': tp})
                elif mdi > pdi and trend_dir == -1 and c < prev_row['Close'] and (35 <= rsi <= 52):
                    entry = c
                    sl_dist = atr * sl_atr_mult
                    sl = entry + sl_dist
                    tp = entry - sl_dist * tp_r_mult
                    open_pos.append({'strat': 'MOMENTUM', 'type': 'SELL', 'entry_price': entry, 'sl': sl, 'tp': tp})

        # --- High-Probability Sub-strategy 3: Donchian Trend Breakout ---
        if len([p for p in open_pos if p['strat']=='TREND']) == 0:
            if c > row['Donchian_High'] and trend_dir == 1 and adx >= 22.0:
                entry = c + spread
                sl_dist = atr * sl_atr_mult
                sl = entry - sl_dist
                tp = entry + sl_dist * tp_r_mult
                open_pos.append({'strat': 'TREND', 'type': 'BUY', 'entry_price': entry, 'sl': sl, 'tp': tp})
            elif c < row['Donchian_Low'] and trend_dir == -1 and adx >= 22.0:
                entry = c
                sl_dist = atr * sl_atr_mult
                sl = entry + sl_dist
                tp = entry - sl_dist * tp_r_mult
                open_pos.append({'strat': 'TREND', 'type': 'SELL', 'entry_price': entry, 'sl': sl, 'tp': tp})

    return pd.DataFrame(trades)

if __name__ == '__main__':
    df_h1 = load_data()
    df_trades = simulate_high_prob_24h(df_h1)
    if not df_trades.empty:
        df_trades['month'] = df_trades['time'].dt.to_period('M')
        monthly = df_trades.groupby('month')['pnl'].sum()
        print("=== HIGH-PROBABILITY 24H AUDIT METRICS ===")
        print("Net Profit ($):", df_trades['pnl'].sum())
        print("Win Rate (%):", (df_trades['pnl'] > 0).mean() * 100)
        print("Total Trades:", len(df_trades))
        print("Positive Months:", (monthly > 0).sum(), "/", len(monthly), f"({(monthly > 0).mean()*100:.1f}%)")
