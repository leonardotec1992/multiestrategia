import pandas as pd
from portfolio_combinations import run_portfolio
from strategy_optimization_lab import load_data

df_h1 = load_data()
top_combo = ['PULLBACK', 'TREND', 'ORB']

pnl, trades, wr, pos_m, tot_m = run_portfolio(df_h1, top_combo)

print(f"\n=== TOP WINNING PORTFOLIO BREAKDOWN: {top_combo} ===")
print(f"Total Net Profit: ${pnl:.2f}")
print(f"Total Trades: {trades}")
print(f"Win Rate: {wr:.1f}%")
print(f"Positive Months: {pos_m}/{tot_m} ({pos_m/tot_m*100:.1f}%)\n")

# Detailed monthly table for top combo
from portfolio_combinations import run_portfolio
# Let's get the trades DataFrame for top combo
def get_trades_df(df_h1, active_strats):
    spread = 0.30
    comm_per_oz = 0.07
    oz = 1.0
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
        t = df_h1.index[i]
        date_key = t.strftime('%Y-%m-%d')
        if date_key not in daily_pnl: daily_pnl[date_key] = 0.0
        if daily_pnl[date_key] < - (balance * 0.015): continue
        h, l, c = row['High'], row['Low'], row['Close']
        atr = row['ATR']
        if pd.isna(atr) or atr <= 0: continue

        still_open = []
        for pos in open_pos:
            entry, sl, tp, ptype, be = pos['entry_price'], pos['sl'], pos['tp'], pos['type'], pos.get('be', False)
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
            if ptype == 'BUY':
                if l <= pos['sl']: exit_p, closed = pos['sl'], True
                elif h >= pos['tp']: exit_p, closed = pos['tp'], True
            else:
                if h + spread >= pos['sl']: exit_p, closed = pos['sl'], True
                elif l + spread <= pos['tp']: exit_p, closed = pos['tp'], True
            if closed:
                pnl = (exit_p - entry)*oz if ptype=='BUY' else (entry - exit_p)*oz
                pnl -= comm_per_oz
                balance += pnl
                daily_pnl[date_key] += pnl
                trades.append({'time': t, 'pnl': pnl, 'strat': pos.get('strat')})
            else: still_open.append(pos)
        open_pos = still_open

        ef, es = row['EMA_20'], row['EMA_100']
        trend_dir = 1 if ef > es else (-1 if ef < es else 0)

        if 'ORB' in active_strats:
            if date_key != current_day:
                current_day, orb_high, orb_low, orb_traded = date_key, None, None, False
            mins = t.hour * 60 + t.minute
            if 8*60 <= mins < 8*60+30:
                if orb_high is None or h > orb_high: orb_high = h
                if orb_low is None or l < orb_low: orb_low = l
            if mins >= 8*60+30 and orb_high is not None and not orb_traded and len([p for p in open_pos if p.get('strat')=='ORB']) == 0:
                if c > orb_high and trend_dir == 1:
                    entry = c + spread
                    open_pos.append({'entry_price': entry, 'sl': entry - atr * 2.5, 'tp': entry + (atr * 2.5) * 2.5, 'type': 'BUY', 'strat': 'ORB'})
                    orb_traded = True
                elif c < orb_low and trend_dir == -1:
                    entry = c
                    open_pos.append({'entry_price': entry, 'sl': entry + atr * 2.5, 'tp': entry - (atr * 2.5) * 2.5, 'type': 'SELL', 'strat': 'ORB'})
                    orb_traded = True

        if row['Hour'] not in allow_hours: continue
        rsi = row['RSI']

        if 'PULLBACK' in active_strats and len([p for p in open_pos if p.get('strat')=='PULLBACK']) == 0:
            if trend_dir == 1 and l <= ef and c > ef and rsi < 65:
                entry = c + spread
                open_pos.append({'entry_price': entry, 'sl': entry - atr * 2.5, 'tp': entry + (atr * 2.5) * 2.5, 'type': 'BUY', 'strat': 'PULLBACK'})
            elif trend_dir == -1 and h >= ef and c < ef and rsi > 35:
                entry = c
                open_pos.append({'entry_price': entry, 'sl': entry + atr * 2.5, 'tp': entry - (atr * 2.5) * 2.5, 'type': 'SELL', 'strat': 'PULLBACK'})

        if 'TREND' in active_strats and len([p for p in open_pos if p.get('strat')=='TREND']) == 0:
            if c > row['Donchian_High'] and trend_dir == 1:
                entry = c + spread
                open_pos.append({'entry_price': entry, 'sl': entry - atr * 2.5, 'tp': entry + (atr * 2.5) * 2.5, 'type': 'BUY', 'strat': 'TREND'})
            elif c < row['Donchian_Low'] and trend_dir == -1:
                entry = c
                open_pos.append({'entry_price': entry, 'sl': entry + atr * 2.5, 'tp': entry - (atr * 2.5) * 2.5, 'type': 'SELL', 'strat': 'TREND'})

    return pd.DataFrame(trades)

df_tr = get_trades_df(df_h1, top_combo)
df_tr['month'] = df_tr['time'].dt.to_period('M')
monthly = df_tr.groupby('month').agg(
    trades=('pnl', 'count'),
    wins=('pnl', lambda x: (x > 0).sum()),
    losses=('pnl', lambda x: (x <= 0).sum()),
    pnl=('pnl', 'sum')
)
monthly['win_rate_%'] = (monthly['wins'] / monthly['trades'] * 100).round(1)
monthly['pnl'] = monthly['pnl'].round(2)
print(monthly.to_string())
