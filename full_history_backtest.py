import yfinance as yf
import pandas as pd
import numpy as np
import ta

def run_simulation():
    print("Fetching Daily and H1 gold history from 2020...")
    df_d = yf.download('GC=F', start='2020-01-01', end='2026-08-29')
    if isinstance(df_d.columns, pd.MultiIndex):
        df_d.columns = df_d.columns.get_level_values(0)
    if df_d.index.tz is not None:
        df_d.index = df_d.index.tz_convert('UTC').tz_localize(None)

    df_h1 = yf.download('GC=F', period='730d', interval='1h')
    if isinstance(df_h1.columns, pd.MultiIndex):
        df_h1.columns = df_h1.columns.get_level_values(0)
    if df_h1.index.tz is not None:
        df_h1.index = df_h1.index.tz_convert('UTC').tz_localize(None)

    # Calculate indicators
    df_h1['EMA_50'] = ta.trend.ema_indicator(df_h1['Close'], window=50)
    df_h1['EMA_200'] = ta.trend.ema_indicator(df_h1['Close'], window=200)
    df_h1['ATR'] = ta.volatility.average_true_range(df_h1['High'], df_h1['Low'], df_h1['Close'], window=14)
    df_h1['ADX'] = ta.trend.adx(df_h1['High'], df_h1['Low'], df_h1['Close'], window=14)
    df_h1['DI_Plus'] = ta.trend.adx_pos(df_h1['High'], df_h1['Low'], df_h1['Close'], window=14)
    df_h1['DI_Minus'] = ta.trend.adx_neg(df_h1['High'], df_h1['Low'], df_h1['Close'], window=14)

    # Donchian on H1
    df_h1['Donchian_High'] = df_h1['High'].shift(1).rolling(20).max()
    df_h1['Donchian_Low'] = df_h1['Low'].shift(1).rolling(20).min()

    # H1 Trend
    df_h1['H1_Trend'] = np.where(df_h1['EMA_50'] > df_h1['EMA_200'], 1,
                        np.where(df_h1['EMA_50'] < df_h1['EMA_200'], -1, 0))

    spread = 0.30 # 30 points = $0.30
    comm_per_oz = 0.07 # $7/lot = $0.07/oz
    lot_size = 0.01 # 1 oz

    print("\n--- Testing H1 Backtest with Multi-Strategy ---")

    # Test different parameter combinations
    for sl_mult in [1.5, 2.0, 2.5, 3.0]:
        for tp_mult in [1.5, 2.0, 2.5, 3.0]:
            trades = []
            open_pos = []

            for i in range(1, len(df_h1)):
                row = df_h1.iloc[i]
                prev_row = df_h1.iloc[i-1]
                t = df_h1.index[i]
                h, l, c = row['High'], row['Low'], row['Close']
                atr = row['ATR']

                if pd.isna(atr) or atr <= 0:
                    continue

                # Manage open positions
                still_open = []
                for pos in open_pos:
                    entry = pos['entry_price']
                    sl = pos['sl']
                    tp = pos['tp']
                    ptype = pos['type']
                    be = pos.get('be', False)

                    # Break-even move at 1:1 risk ratio
                    risk = abs(entry - sl)
                    if not be:
                        if ptype == 'BUY' and (h - entry) >= risk:
                            pos['sl'] = entry + spread
                            pos['be'] = True
                        elif ptype == 'SELL' and (entry - l) >= risk:
                            pos['sl'] = entry - spread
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
                    else:
                        if h + spread >= pos['sl']:
                            exit_p = pos['sl']
                            reason = 'SL'
                            closed = True
                        elif l + spread <= pos['tp']:
                            exit_p = pos['tp']
                            reason = 'TP'
                            closed = True

                    if closed:
                        pnl = (exit_p - entry)*1 if ptype=='BUY' else (entry - exit_p)*1
                        pnl -= comm_per_oz
                        trades.append({'time': t, 'strat': pos['strat'], 'pnl': pnl, 'type': ptype})
                    else:
                        still_open.append(pos)
                open_pos = still_open

                # Sub-strategy 1: Pullback in Trend (EMA 50 > EMA 200)
                if len([p for p in open_pos if p['strat']=='PULLBACK']) == 0:
                    ef = row['EMA_50']
                    es = row['EMA_200']
                    if ef > es and l <= ef and c > ef: # BUY
                        entry = c + spread
                        sl = entry - atr * sl_mult
                        tp = entry + (atr * sl_mult) * tp_mult
                        open_pos.append({'strat': 'PULLBACK', 'type': 'BUY', 'entry_price': entry, 'sl': sl, 'tp': tp})
                    elif ef < es and h >= ef and c < ef: # SELL
                        entry = c
                        sl = entry + atr * sl_mult
                        tp = entry - (atr * sl_mult) * tp_mult
                        open_pos.append({'strat': 'PULLBACK', 'type': 'SELL', 'entry_price': entry, 'sl': sl, 'tp': tp})

                # Sub-strategy 2: Momentum (ADX > 25 & DI direction)
                if len([p for p in open_pos if p['strat']=='MOMENTUM']) == 0:
                    adx = row['ADX']
                    pdi = row['DI_Plus']
                    mdi = row['DI_Minus']
                    h1_t = row['H1_Trend']
                    if adx > 25:
                        if pdi > mdi and h1_t == 1 and c > prev_row['Close']:
                            entry = c + spread
                            sl = entry - atr * sl_mult
                            tp = entry + (atr * sl_mult) * tp_mult
                            open_pos.append({'strat': 'MOMENTUM', 'type': 'BUY', 'entry_price': entry, 'sl': sl, 'tp': tp})
                        elif mdi > pdi and h1_t == -1 and c < prev_row['Close']:
                            entry = c
                            sl = entry + atr * sl_mult
                            tp = entry - (atr * sl_mult) * tp_mult
                            open_pos.append({'strat': 'MOMENTUM', 'type': 'SELL', 'entry_price': entry, 'sl': sl, 'tp': tp})

            df_tr = pd.DataFrame(trades)
            if not df_tr.empty:
                df_tr['month'] = df_tr['time'].dt.to_period('M')
                monthly = df_tr.groupby('month')['pnl'].sum()
                pos_months = (monthly > 0).sum()
                total_months = len(monthly)
                total_pnl = df_tr['pnl'].sum()
                win_rate = (df_tr['pnl'] > 0).mean() * 100
                print(f"SL={sl_mult}x, TP={tp_mult}x -> Total PnL: ${total_pnl:.2f}, Win Rate: {win_rate:.1f}%, Trades: {len(df_tr)}, Positive Months: {pos_months}/{total_months} ({pos_months/total_months*100:.1f}%)")

if __name__ == '__main__':
    run_simulation()
