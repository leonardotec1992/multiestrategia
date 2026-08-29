import pandas as pd
import numpy as np
from itertools import combinations
from strategy_optimization_lab import load_data

df_h1 = load_data()

def run_portfolio(df_h1, active_strats, sl_mult=2.5, tp_mult=2.5):
    spread = 0.30
    comm_per_oz = 0.07
    oz = 1.0 # 0.01 lot
    balance = 10000.0

    trades = []
    open_pos = []
    daily_pnl = {}

    current_day = None
    orb_high = None
    orb_low = None
    orb_traded = False

    allow_hours = [8,9,10,11,12,13,14,15,16,17,18,19,20]

    for i in range(1, len(df_h1)):
        row = df_h1.iloc[i]
        prev_row = df_h1.iloc[i-1]
        t = df_h1.index[i]
        date_key = t.strftime('%Y-%m-%d')

        if date_key not in daily_pnl:
            daily_pnl[date_key] = 0.0

        if daily_pnl[date_key] < - (balance * 0.015):
            continue

        h, l, c = row['High'], row['Low'], row['Close']
        atr = row['ATR']
        if pd.isna(atr) or atr <= 0:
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
                pnl = (exit_p - entry)*oz if ptype=='BUY' else (entry - exit_p)*oz
                pnl -= comm_per_oz
                balance += pnl
                daily_pnl[date_key] += pnl
                trades.append({'time': t, 'pnl': pnl, 'reason': reason})
            else:
                still_open.append(pos)

        open_pos = still_open

        ef = row['EMA_20']
        es = row['EMA_100']
        trend_dir = 1 if ef > es else (-1 if ef < es else 0)

        # 2. ORB
        if 'ORB' in active_strats:
            if date_key != current_day:
                current_day = date_key
                orb_high = None
                orb_low = None
                orb_traded = False
            mins = t.hour * 60 + t.minute
            if 8*60 <= mins < 8*60+30:
                if orb_high is None or h > orb_high: orb_high = h
                if orb_low is None or l < orb_low: orb_low = l
            if mins >= 8*60+30 and orb_high is not None and not orb_traded and len([p for p in open_pos if p.get('strat')=='ORB']) == 0:
                if c > orb_high and trend_dir == 1:
                    entry = c + spread
                    sl = entry - atr * sl_mult
                    tp = entry + (atr * sl_mult) * tp_mult
                    open_pos.append({'entry_price': entry, 'sl': sl, 'tp': tp, 'type': 'BUY', 'strat': 'ORB'})
                    orb_traded = True
                elif c < orb_low and trend_dir == -1:
                    entry = c
                    sl = entry + atr * sl_mult
                    tp = entry - (atr * sl_mult) * tp_mult
                    open_pos.append({'entry_price': entry, 'sl': sl, 'tp': tp, 'type': 'SELL', 'strat': 'ORB'})
                    orb_traded = True

        # 3. Time filter for other strategies
        if row['Hour'] not in allow_hours:
            continue

        rsi = row['RSI']
        adx = row['ADX']
        pdi = row['DI_Plus']
        mdi = row['DI_Minus']

        # PULLBACK
        if 'PULLBACK' in active_strats and len([p for p in open_pos if p.get('strat')=='PULLBACK']) == 0:
            if trend_dir == 1 and l <= ef and c > ef and rsi < 65:
                entry = c + spread
                sl = entry - atr * sl_mult
                tp = entry + (atr * sl_mult) * tp_mult
                open_pos.append({'entry_price': entry, 'sl': sl, 'tp': tp, 'type': 'BUY', 'strat': 'PULLBACK'})
            elif trend_dir == -1 and h >= ef and c < ef and rsi > 35:
                entry = c
                sl = entry + atr * sl_mult
                tp = entry - (atr * sl_mult) * tp_mult
                open_pos.append({'entry_price': entry, 'sl': sl, 'tp': tp, 'type': 'SELL', 'strat': 'PULLBACK'})

        # MOMENTUM
        if 'MOMENTUM' in active_strats and len([p for p in open_pos if p.get('strat')=='MOMENTUM']) == 0:
            if adx >= 25.0:
                if pdi > mdi and trend_dir == 1 and c > prev_row['Close'] and (45 <= rsi <= 65):
                    entry = c + spread
                    sl = entry - atr * sl_mult
                    tp = entry + (atr * sl_mult) * tp_mult
                    open_pos.append({'entry_price': entry, 'sl': sl, 'tp': tp, 'type': 'BUY', 'strat': 'MOMENTUM'})
                elif mdi > pdi and trend_dir == -1 and c < prev_row['Close'] and (35 <= rsi <= 55):
                    entry = c
                    sl = entry + atr * sl_mult
                    tp = entry - (atr * sl_mult) * tp_mult
                    open_pos.append({'entry_price': entry, 'sl': sl, 'tp': tp, 'type': 'SELL', 'strat': 'MOMENTUM'})

        # TREND (Donchian)
        if 'TREND' in active_strats and len([p for p in open_pos if p.get('strat')=='TREND']) == 0:
            if c > row['Donchian_High'] and trend_dir == 1:
                entry = c + spread
                sl = entry - atr * sl_mult
                tp = entry + (atr * sl_mult) * tp_mult
                open_pos.append({'entry_price': entry, 'sl': sl, 'tp': tp, 'type': 'BUY', 'strat': 'TREND'})
            elif c < row['Donchian_Low'] and trend_dir == -1:
                entry = c
                sl = entry + atr * sl_mult
                tp = entry - (atr * sl_mult) * tp_mult
                open_pos.append({'entry_price': entry, 'sl': sl, 'tp': tp, 'type': 'SELL', 'strat': 'TREND'})

    df_tr = pd.DataFrame(trades)
    if df_tr.empty:
        return 0.0, 0, 0.0, 0, 0
    df_tr['month'] = df_tr['time'].dt.to_period('M')
    monthly = df_tr.groupby('month')['pnl'].sum()
    pnl = df_tr['pnl'].sum()
    n_trades = len(df_tr)
    wr = (df_tr['pnl'] > 0).mean() * 100
    pos_m = (monthly > 0).sum()
    tot_m = len(monthly)
    return pnl, n_trades, wr, pos_m, tot_m

all_strats = ['PULLBACK', 'TREND', 'MOMENTUM', 'ORB']
print("=== COMBINATORIAL PORTFOLIO EVALUATION ===")

for r in range(2, 5):
    for combo in combinations(all_strats, r):
        pnl, trades, wr, pos_m, tot_m = run_portfolio(df_h1, list(combo))
        print(f"Combo: {str(list(combo)):35s} | PnL: ${pnl:8.2f} | Trades: {trades:3d} | WR: {wr:4.1f}% | Pos Months: {pos_m}/{tot_m} ({pos_m/tot_m*100:.1f}%)")
